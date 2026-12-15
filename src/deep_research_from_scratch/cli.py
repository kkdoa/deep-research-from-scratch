"""Command-line interface for the deep research system."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import uuid

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Prompt
from rich.rule import Rule

from deep_research_from_scratch import config
from deep_research_from_scratch.llm import missing_credentials
from deep_research_from_scratch.research_agent_full import build_full_agent
from deep_research_from_scratch.storage import save_report

console = Console()


def _message_text(message: AIMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            str(block.get("text", "")) if isinstance(block, dict) else str(block)
            for block in content
        )
    return str(content)


async def _run_topic(
    agent: object,
    query: str,
    *,
    save: bool,
    console: Console,
) -> bool:
    """Run one topic, handling clarification turns. Return True on success."""
    thread_id = str(uuid.uuid4())
    config_ = {
        "configurable": {"thread_id": thread_id},
        "recursion_limit": 120,
    }
    current = query

    while True:
        with console.status(
            "[bold green]正在研究…[/bold green] 范围澄清、检索、阅读与综合可能需要几分钟",
            spinner="dots",
        ):
            try:
                result = await agent.ainvoke(
                    {"messages": [HumanMessage(content=current)]},
                    config=config_,
                )
            except Exception as exc:
                console.print(f"[bold red]研究失败：[/bold red]{exc}")
                console.print(
                    "[dim]请检查模型凭据、模型名称和网络。"
                    " 运行 `deep-research --help` 查看支持的配置。[/dim]"
                )
                return False

        report = result.get("final_report") or ""
        if report:
            console.print(Rule("[bold]最终研究报告[/bold]", style="green"))
            console.print(Markdown(report))
            if save:
                try:
                    path = save_report(
                        report,
                        query=query,
                        research_brief=result.get("research_brief") or "",
                    )
                    console.print(
                        Panel(
                            f"[green]报告已保存[/green]\n{path}",
                            border_style="green",
                        )
                    )
                except Exception as exc:
                    console.print(f"[yellow]报告保存失败：[/yellow]{exc}")
            return True

        messages = result.get("messages") or []
        clarification = next(
            (
                _message_text(message).strip()
                for message in reversed(messages)
                if isinstance(message, AIMessage) and _message_text(message).strip()
            ),
            "",
        )
        if not clarification:
            console.print("[bold red]研究未生成报告，也没有返回澄清问题。[/bold red]")
            return False

        console.print(Rule("[bold]需要补充信息[/bold]", style="yellow"))
        console.print(Markdown(clarification))
        try:
            current = Prompt.ask("[bold]你的回答[/bold]").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\n[dim]已取消。[/dim]")
            return False
        if not current or current.lower() in {"q", "quit", "exit"}:
            return False


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="deep-research",
        description="从零构建的深度研究智能体：界定范围、并行研究、撰写带引用的报告。",
    )
    parser.add_argument("query", nargs="*", help="研究问题；不提供时进入交互模式")
    parser.add_argument(
        "--model",
        help="覆盖 DEEP_RESEARCH_MODEL，例如 openai:gpt-4.1-mini",
    )
    parser.add_argument(
        "--fast-model",
        help="覆盖 DEEP_RESEARCH_FAST_MODEL，用于摘要与压缩",
    )
    parser.add_argument("--no-save", action="store_true", help="不把报告写入 reports/")
    return parser


async def _async_main(args: argparse.Namespace) -> int:
    if args.model:
        os.environ["DEEP_RESEARCH_MODEL"] = args.model
    if args.fast_model:
        os.environ["DEEP_RESEARCH_FAST_MODEL"] = args.fast_model
    if args.model or args.fast_model:
        config.reload_settings()

    warnings = missing_credentials()
    for warning in warnings:
        console.print(f"[yellow]配置提醒：[/yellow]{warning}")

    agent = build_full_agent(checkpointer=InMemorySaver())
    query = " ".join(args.query).strip()

    if query:
        return 0 if await _run_topic(agent, query, save=not args.no_save, console=console) else 1

    console.print(
        Panel.fit(
            "[bold]Deep Research From Scratch[/bold]\n"
            "[dim]输入研究问题开始；输入 q 退出。[/dim]",
            border_style="green",
        )
    )
    while True:
        try:
            query = Prompt.ask("\n[bold]研究问题[/bold]").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\n[dim]再见。[/dim]")
            return 0
        if not query or query.lower() in {"q", "quit", "exit"}:
            return 0
        await _run_topic(agent, query, save=not args.no_save, console=console)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        return asyncio.run(_async_main(args))
    except KeyboardInterrupt:
        console.print("\n[dim]已中断。[/dim]")
        return 130


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
