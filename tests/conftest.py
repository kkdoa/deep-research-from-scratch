"""Shared deterministic fakes for offline tests."""

from __future__ import annotations

import asyncio
import shutil
import uuid
from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from deep_research_from_scratch import llm
from deep_research_from_scratch.search import set_search_provider_override
from deep_research_from_scratch.state_research import Summary
from deep_research_from_scratch.state_scope import ClarifyWithUser, ResearchQuestion


class FakeStructured:
    """Structured-output adapter for the scripted test model."""

    def __init__(self, model: "FakeChatModel", schema: Any) -> None:
        self.model = model
        self.schema = schema

    def invoke(self, input: Any, config: Any = None, **kwargs: Any) -> Any:
        return self.model.structured_result(self.schema, input)

    async def ainvoke(self, input: Any, config: Any = None, **kwargs: Any) -> Any:
        return self.invoke(input, config=config, **kwargs)


class FakeChatModel(BaseChatModel):
    """A tiny scripted chat model that can drive the research graphs."""

    role: str = "main"
    clarify_once: bool = False
    clarify_count: int = 0
    bound_tools: list[str] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "fake-deep-research"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "FakeChatModel":
        names = [getattr(tool, "name", str(tool)) for tool in tools]
        return self.model_copy(update={"bound_tools": names})

    def with_structured_output(
        self,
        schema: Any,
        *,
        method: str | None = None,
        include_raw: bool = False,
        **kwargs: Any,
    ) -> FakeStructured:
        return FakeStructured(self, schema)

    def structured_result(self, schema: Any, input: Any) -> Any:
        if schema is ClarifyWithUser:
            self.clarify_count += 1
            if self.clarify_once and self.clarify_count == 1:
                return ClarifyWithUser(
                    need_clarification=True,
                    question="Please clarify the scope of the research.",
                    verification="",
                )
            return ClarifyWithUser(
                need_clarification=False,
                question="",
                verification="The scope is clear. Starting research.",
            )
        if schema is ResearchQuestion:
            return ResearchQuestion(
                research_brief="Research the test topic with primary sources."
            )
        if schema is Summary:
            return Summary(
                summary="A concise summary of the example source.",
                key_excerpts="Example excerpt from the source.",
            )
        raise AssertionError(f"Unexpected structured schema: {schema!r}")

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        response = self._response(messages)
        return ChatResult(generations=[ChatGeneration(message=response)])

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        return self._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

    def _response(self, messages: list[BaseMessage]) -> AIMessage:
        if self.role == "supervisor":
            completed = any(
                isinstance(message, ToolMessage) and message.name == "ConductResearch"
                for message in messages
            )
            if not completed:
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "ConductResearch",
                            "args": {"research_topic": "Research the test topic"},
                            "id": "call_research_1",
                        }
                    ],
                )
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "ResearchComplete",
                        "args": {},
                        "id": "call_complete_1",
                    }
                ],
            )

        if self.role == "researcher":
            tool_messages = [
                message for message in messages if isinstance(message, ToolMessage)
            ]
            if not tool_messages:
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "tavily_search",
                            "args": {"query": "test topic evidence"},
                            "id": "call_search_1",
                        }
                    ],
                )
            if tool_messages[-1].name == "tavily_search":
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "think_tool",
                            "args": {"reflection": "The source is relevant."},
                            "id": "call_think_1",
                        }
                    ],
                )
            return AIMessage(content="I have enough evidence to answer.")

        if self.role == "compressor":
            return AIMessage(
                content=(
                    "Compressed findings: the example source supports the claim. "
                    "[1] Example Source: https://example.com"
                )
            )

        if self.role == "writer":
            return AIMessage(
                content=(
                    "# Test Research Report\n\n"
                    "## Key Findings\n\n"
                    "The example source supports the conclusion "
                    "[Example Source](https://example.com).\n\n"
                    "### Sources\n\n"
                    "[1] Example Source: https://example.com\n"
                )
            )

        return AIMessage(content="OK")


class SlowSupervisor(FakeChatModel):
    """Supervisor that pauses at the model call so cancellation can be tested."""

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        await asyncio.sleep(1.5)
        return self._generate(messages, stop=stop, run_manager=run_manager, **kwargs)


class FakeSearchProvider:
    """Search provider returning one deterministic result."""

    name = "fake"
    calls: list[str] = []

    def search(
        self,
        query: str,
        max_results: int,
        topic: str,
        include_raw_content: bool,
    ) -> dict[str, Any]:
        self.calls.append(query)
        return {
            "query": query,
            "provider": "fake",
            "results": [
                {
                    "title": "Example Source",
                    "url": "https://example.com",
                    "content": "A snippet about the test topic.",
                    "raw_content": "A full example page about the test topic.",
                    "score": 0.99,
                }
            ],
        }


@pytest.fixture
def fake_models():
    """Install scripted models for every role and clear overrides afterwards."""
    models = {
        "scope": FakeChatModel(role="scope"),
        "supervisor": FakeChatModel(role="supervisor"),
        "researcher": FakeChatModel(role="researcher"),
        "compressor": FakeChatModel(role="compressor"),
        "summarizer": FakeChatModel(role="summarizer"),
        "writer": FakeChatModel(role="writer"),
        "main": FakeChatModel(role="main"),
    }
    for role, model in models.items():
        llm.set_model_override(role, model)
    yield models
    llm.clear_model_overrides()


@pytest.fixture
def fake_search():
    """Install deterministic search for tests."""
    provider = FakeSearchProvider()
    provider.calls = []
    set_search_provider_override(provider)
    yield provider
    set_search_provider_override(None)


@pytest.fixture
def slow_supervisor(fake_models):
    """Replace the supervisor with a model that pauses long enough to cancel."""
    model = SlowSupervisor(role="supervisor")
    llm.set_model_override("supervisor", model)
    yield model


@pytest.fixture
def report_dir():
    """Provide a fresh writable directory without relying on OS temp handling."""
    root = Path(__file__).resolve().parent / "_artifacts" / "reports"
    root.mkdir(parents=True, exist_ok=True)
    directory = root / f"run-{uuid.uuid4().hex[:12]}"
    directory.mkdir(parents=True, exist_ok=True)
    try:
        yield directory
    finally:
        shutil.rmtree(directory, ignore_errors=True)
