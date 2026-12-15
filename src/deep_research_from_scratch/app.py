"""Local web workbench for Deep Research From Scratch."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from deep_research_from_scratch import config
from deep_research_from_scratch.llm import missing_credentials
from deep_research_from_scratch.research_agent_full import build_full_agent
from deep_research_from_scratch.storage import list_reports, save_report

LOGGER = logging.getLogger(__name__)
PACKAGE_DIR = Path(__file__).resolve().parent
STATIC_DIR = PACKAGE_DIR / "static"
UUID_PATTERN = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
SESSION_LOCKS: dict[str, asyncio.Lock] = {}


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Compile one in-memory, thread-aware graph for the process."""
    application.state.graph = build_full_agent(checkpointer=InMemorySaver())
    yield


app = FastAPI(
    title="Deep Research From Scratch",
    description="A local deep-research workbench recreated from LangChain's tutorial.",
    version="0.3.0",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def public_config() -> dict[str, Any]:
    """Return non-secret runtime information for the UI."""
    settings = config.settings
    return {
        "main_model": settings.model_for("main"),
        "fast_model": settings.model_for("fast"),
        "writer_model": settings.model_for("writer"),
        "supervisor_model": settings.model_for("supervisor"),
        "researcher_model": settings.model_for("researcher"),
        "structured_output_mode": settings.structured_output_mode,
        "search_provider": settings.resolved_search_provider,
        "warnings": missing_credentials(),
        "max_concurrent_researchers": settings.max_concurrent_researchers,
        "max_supervisor_iterations": settings.max_supervisor_iterations,
    }


def _text_content(message: BaseMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        return "\n".join(parts)
    return str(content)


def _last_message(update: dict[str, Any], key: str) -> BaseMessage | None:
    messages = update.get(key) or []
    if isinstance(messages, list) and messages:
        candidate = messages[-1]
        if isinstance(candidate, BaseMessage):
            return candidate
    return None


def _first_user_query(values: dict[str, Any], fallback: str) -> str:
    """Return the original question, not the latest clarification answer."""
    for message in values.get("messages", []):
        if isinstance(message, HumanMessage):
            content = _text_content(message).strip()
            if content:
                return content
    return fallback


def _describe_update(
    node_name: str, update: dict[str, Any]
) -> tuple[str, str, str | None] | None:
    """Translate a LangGraph update into a user-facing progress event."""
    if node_name == "clarify_with_user":
        return ("scope", "正在检查研究问题是否足够清晰", None)
    if node_name == "write_research_brief":
        detail = "将对话整理为一份可执行的研究简报"
        if update.get("research_brief"):
            detail = "研究简报已生成，准备启动研究小组"
        return ("scope", "正在生成研究简报", detail)
    if node_name == "supervisor":
        message = _last_message(update, "supervisor_messages")
        detail = None
        if message is not None:
            calls = message.tool_calls
            research_calls = [c for c in calls if c.get("name") == "ConductResearch"]
            if research_calls:
                detail = f"规划了 {len(research_calls)} 项并行研究任务"
            elif any(c.get("name") == "ResearchComplete" for c in calls):
                detail = "判断现有证据已足够"
            elif any(c.get("name") == "think_tool" for c in calls):
                detail = "正在权衡研究路径与证据缺口"
        return ("research", "研究主管正在规划下一步", detail)
    if node_name == "supervisor_tools":
        if "notes" in update:
            return ("research", "研究阶段完成，移交报告撰写", None)
        raw_notes = update.get("raw_notes") or []
        detail = f"已汇总 {len(raw_notes)} 份研究记录" if raw_notes else None
        return ("research", "研究主管正在调度与整合子任务", detail)
    if node_name == "llm_call":
        message = _last_message(update, "researcher_messages")
        detail = None
        if message is not None:
            tool_calls = message.tool_calls
            search_calls = [c for c in tool_calls if c.get("name") == "tavily_search"]
            if search_calls:
                query = str(search_calls[0].get("args", {}).get("query", "")).strip()
                if query:
                    detail = f"检索：{query}"
            elif any(c.get("name") == "think_tool" for c in tool_calls):
                detail = "正在梳理证据缺口与下一步方向"
            elif not tool_calls:
                detail = "本轮资料已足够，开始整理发现"
        return ("research", "研究员正在分析资料", detail)
    if node_name == "tool_node":
        return ("research", "研究员正在检索与阅读来源", None)
    if node_name == "budget_notice":
        return ("research", "检索预算已用尽，开始收敛研究发现", None)
    if node_name == "compress_research":
        return ("research", "正在保留事实、数字与来源，压缩研究发现", None)
    if node_name == "supervisor_subgraph":
        return ("research", "研究资料已汇总", None)
    if node_name == "final_report_generation":
        return ("write", "正在撰写最终研究报告", None)
    if node_name == "researcher_agent":
        return ("research", "研究员正在推进子任务", None)
    return None


async def _send_json(websocket: WebSocket, event: dict[str, Any]) -> None:
    """Send one event, serialised with a per-connection lock when present."""
    payload = json.dumps(event, ensure_ascii=False)
    lock = getattr(websocket.state, "send_lock", None)
    if lock is None:
        await websocket.send_text(payload)
        return
    async with lock:
        await websocket.send_text(payload)


async def _restore_session(
    websocket: WebSocket, graph: Any, thread_config: dict[str, Any]
) -> None:
    """Replay user-visible state after a page reload or reconnect."""
    snapshot = await graph.aget_state(thread_config)
    values = snapshot.values or {}
    if not values:
        return

    messages: list[dict[str, str]] = []
    for message in values.get("messages", []):
        if not isinstance(message, HumanMessage | AIMessage):
            continue
        content = _text_content(message).strip()
        if not content:
            continue
        if content.startswith("Here is the final report:"):
            continue
        role = "user" if isinstance(message, HumanMessage) else "assistant"
        messages.append({"role": role, "content": content})

    report = values.get("final_report") or ""
    await _send_json(
        websocket,
        {
            "type": "restore",
            "messages": messages,
            "research_brief": values.get("research_brief") or "",
            "report": report,
            "complete": bool(report),
        },
    )


async def _run_research(
    websocket: WebSocket,
    graph: Any,
    session_id: str,
    text: str,
) -> None:
    """Run one graph turn and stream progress + final output to the client."""
    thread_config = {
        "configurable": {"thread_id": session_id},
        "recursion_limit": 120,
    }
    before = await graph.aget_state(thread_config)
    if before.values and before.values.get("final_report"):
        await _send_json(
            websocket,
            {
                "type": "error",
                "message": "本轮研究已经完成。请点击“新建研究”开始一个新问题。",
            },
        )
        return
    if before.values and before.values.get("research_brief"):
        await _send_json(
            websocket,
            {
                "type": "error",
                "message": "上一轮研究尚未完成。请点击“新建研究”重新开始。",
            },
        )
        return

    started = time.monotonic()
    last_status_key: str | None = None
    lock = SESSION_LOCKS.setdefault(session_id, asyncio.Lock())

    await _send_json(
        websocket,
        {
            "type": "status",
            "stage": "scope",
            "label": "收到研究问题，开始梳理范围",
            "detail": None,
        },
    )

    async with lock:
        try:
            async for chunk in graph.astream(
                {"messages": [HumanMessage(content=text)]},
                config=thread_config,
                stream_mode="updates",
                subgraphs=True,
            ):
                namespace: Any = ()
                update: Any = chunk
                if isinstance(chunk, tuple) and len(chunk) == 2:
                    namespace, update = chunk
                if not isinstance(update, dict):
                    continue

                for node_name, payload in update.items():
                    if not isinstance(payload, dict):
                        continue
                    described = _describe_update(node_name, payload)
                    if described is None:
                        continue
                    stage, label, detail = described
                    status_key = f"{label}|{detail}"
                    if status_key != last_status_key:
                        last_status_key = status_key
                        await _send_json(
                            websocket,
                            {
                                "type": "status",
                                "stage": stage,
                                "label": label,
                                "detail": detail,
                                "depth": len(namespace) if namespace else 0,
                            },
                        )
                    if node_name == "write_research_brief" and payload.get(
                        "research_brief"
                    ):
                        await _send_json(
                            websocket,
                            {
                                "type": "brief",
                                "research_brief": payload["research_brief"],
                            },
                        )
        except (WebSocketDisconnect, asyncio.CancelledError):
            raise
        except Exception as exc:
            LOGGER.exception("Research run failed for session %s", session_id)
            await _send_json(
                websocket,
                {
                    "type": "error",
                    "message": (
                        f"研究运行失败：{exc}\n\n"
                        "请检查提供商凭据、模型名称和网络后重试。"
                    ),
                },
            )
            return

    after = await graph.aget_state(thread_config)
    values = after.values or {}
    report = values.get("final_report") or ""
    elapsed = round(time.monotonic() - started, 1)

    if report:
        original_query = _first_user_query(values, text)
        try:
            path = save_report(
                report,
                query=original_query,
                research_brief=values.get("research_brief") or "",
                metadata={
                    "duration_seconds": elapsed,
                    "session_id": session_id,
                    "search_provider": config.settings.resolved_search_provider,
                },
            )
            saved_file = path.name
        except Exception:
            LOGGER.exception("Could not save report to disk")
            saved_file = None
        await _send_json(
            websocket,
            {
                "type": "report",
                "report": report,
                "query": original_query,
                "research_brief": values.get("research_brief") or "",
                "duration_seconds": elapsed,
                "saved_file": saved_file,
            },
        )
        await _send_json(websocket, {"type": "done", "outcome": "completed"})
        return

    before_count = len(before.values.get("messages", [])) if before.values else 0
    new_messages = (values.get("messages") or [])[before_count:]
    clarification = next(
        (
            _text_content(message).strip()
            for message in reversed(new_messages)
            if isinstance(message, AIMessage) and _text_content(message).strip()
        ),
        "",
    )
    if clarification and not values.get("research_brief"):
        await _send_json(
            websocket,
            {
                "type": "clarification",
                "message": clarification,
                "duration_seconds": elapsed,
            },
        )
        await _send_json(websocket, {"type": "done", "outcome": "clarification"})
        return

    await _send_json(
        websocket,
        {
            "type": "error",
            "message": "研究流程在没有生成报告的情况下结束，请开始一个新研究重试。",
        },
    )


async def _run_research_task(
    websocket: WebSocket,
    graph: Any,
    session_id: str,
    text: str,
) -> None:
    """Run research and turn cancellation into an explicit client event."""
    started = time.monotonic()
    try:
        await _run_research(websocket, graph, session_id, text)
    except asyncio.CancelledError:
        try:
            await _send_json(
                websocket,
                {
                    "type": "cancelled",
                    "message": "本轮研究已停止。",
                    "duration_seconds": round(time.monotonic() - started, 1),
                },
            )
        except Exception:
            pass
        raise


def _consume_task_result(task: asyncio.Task[Any]) -> None:
    """Log unexpected background research failures without leaking task warnings."""
    if task.cancelled():
        return
    exc = task.exception()
    if isinstance(exc, WebSocketDisconnect):
        return
    if exc is not None:
        LOGGER.error("Research task failed", exc_info=exc)


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    """Serve the single-page workbench."""
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/api/health")
async def health() -> dict[str, Any]:
    """Liveness and runtime configuration."""
    return {"status": "ok", "config": public_config()}


@app.get("/api/reports")
async def reports() -> dict[str, Any]:
    """List recently saved reports."""
    return {"reports": list_reports(limit=12)}


@app.get("/api/reports/{filename}")
async def report_file(filename: str) -> FileResponse:
    """Download one saved Markdown report."""
    if Path(filename).name != filename or not filename.endswith(".md"):
        raise HTTPException(status_code=400, detail="Invalid report filename")
    output_dir = config.settings.output_dir
    if not output_dir.is_absolute():
        output_dir = Path.cwd() / output_dir
    path = output_dir / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Report not found")
    return FileResponse(path, media_type="text/markdown; charset=utf-8", filename=filename)


@app.websocket("/ws/research")
async def research_socket(websocket: WebSocket) -> None:
    """Bidirectional session: accept messages/cancels while research runs."""
    await websocket.accept()
    websocket.state.send_lock = asyncio.Lock()
    session_id = websocket.query_params.get("session_id", "")
    if not UUID_PATTERN.match(session_id):
        session_id = str(uuid.uuid4())
    graph = websocket.app.state.graph
    thread_config = {"configurable": {"thread_id": session_id}}

    await _send_json(
        websocket,
        {
            "type": "session",
            "session_id": session_id,
            "config": public_config(),
        },
    )
    await _restore_session(websocket, graph, thread_config)

    run_task: asyncio.Task[Any] | None = None
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                await _send_json(
                    websocket, {"type": "error", "message": "消息格式无效。"}
                )
                continue

            message_type = payload.get("type")
            if message_type == "cancel":
                if run_task is not None and not run_task.done():
                    LOGGER.info("Cancelling research for session %s", session_id)
                    run_task.cancel()
                continue
            if message_type != "message":
                continue

            if run_task is not None and not run_task.done():
                await _send_json(
                    websocket,
                    {
                        "type": "error",
                        "message": "已有研究正在进行，请等待完成或先停止当前研究。",
                    },
                )
                continue

            text = str(payload.get("content", "")).strip()
            if not text:
                continue
            if len(text) > 8000:
                await _send_json(
                    websocket,
                    {"type": "error", "message": "请把问题控制在 8000 个字符以内。"},
                )
                continue

            run_task = asyncio.create_task(
                _run_research_task(websocket, graph, session_id, text)
            )
            run_task.add_done_callback(_consume_task_result)
    except WebSocketDisconnect:
        LOGGER.info("WebSocket disconnected for session %s", session_id)
    finally:
        if run_task is not None and not run_task.done():
            run_task.cancel()


def main() -> None:
    """Run the local web workbench with uvicorn."""
    import uvicorn

    settings = config.settings
    uvicorn.run(
        "deep_research_from_scratch.app:app",
        host=settings.host,
        port=settings.port,
        log_level="info",
    )


if __name__ == "__main__":  # pragma: no cover
    main()
