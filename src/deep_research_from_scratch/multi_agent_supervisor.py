"""Research supervisor that coordinates parallel researcher sub-agents."""

from __future__ import annotations

import asyncio
from typing import Literal

from langchain_core.messages import (
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
    filter_messages,
)
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from deep_research_from_scratch import config
from deep_research_from_scratch.llm import get_chat_model
from deep_research_from_scratch.prompts import lead_researcher_prompt
from deep_research_from_scratch.research_agent import researcher_agent
from deep_research_from_scratch.state_multi_agent_supervisor import (
    ConductResearch,
    ResearchComplete,
    SupervisorState,
)
from deep_research_from_scratch.utils import get_today_str, think_tool

SUPERVISOR_TOOLS = [ConductResearch, ResearchComplete, think_tool]


def get_notes_from_tool_calls(messages: list[BaseMessage]) -> list[str]:
    """Extract researcher findings from supervisor tool messages.

    ``think_tool`` messages are internal planning notes and are intentionally
    excluded; only delegated-research results become report notes.
    """
    notes: list[str] = []
    for tool_msg in filter_messages(messages, include_types="tool"):
        if tool_msg.name == "think_tool":
            continue
        content = str(tool_msg.content).strip()
        if content:
            notes.append(content)
    return notes


async def supervisor(state: SupervisorState) -> Command[Literal["supervisor_tools"]]:
    """Plan the next round of research and delegate it to sub-agents."""
    supervisor_messages = state.get("supervisor_messages", [])
    system_message = lead_researcher_prompt.format(
        date=get_today_str(),
        max_concurrent_research_units=config.settings.max_concurrent_researchers,
        max_researcher_iterations=config.settings.max_supervisor_iterations,
    )
    model = get_chat_model("supervisor").bind_tools(SUPERVISOR_TOOLS)
    response = await model.ainvoke(
        [SystemMessage(content=system_message)] + supervisor_messages
    )
    return Command(
        goto="supervisor_tools",
        update={
            "supervisor_messages": [response],
            "research_iterations": state.get("research_iterations", 0) + 1,
        },
    )


async def supervisor_tools(
    state: SupervisorState,
) -> Command[Literal["supervisor", "__end__"]]:
    """Execute the supervisor's latest tool calls or end the phase."""
    supervisor_messages = state.get("supervisor_messages", [])
    research_iterations = state.get("research_iterations", 0)
    most_recent_message = supervisor_messages[-1]

    tool_messages: list[ToolMessage] = []
    all_raw_notes: list[str] = []
    should_end = research_iterations >= config.settings.max_supervisor_iterations
    research_complete = any(
        tool_call["name"] == "ResearchComplete"
        for tool_call in most_recent_message.tool_calls
    )

    if not most_recent_message.tool_calls or research_complete:
        should_end = True

    if not should_end:
        think_tool_calls = [
            tool_call
            for tool_call in most_recent_message.tool_calls
            if tool_call["name"] == "think_tool"
        ]
        conduct_research_calls = [
            tool_call
            for tool_call in most_recent_message.tool_calls
            if tool_call["name"] == "ConductResearch"
        ]

        for tool_call in think_tool_calls:
            observation = think_tool.invoke(tool_call["args"])
            tool_messages.append(
                ToolMessage(
                    content=observation,
                    name=tool_call["name"],
                    tool_call_id=tool_call["id"],
                )
            )

        if conduct_research_calls:
            coros = [
                researcher_agent.ainvoke(
                    {
                        "researcher_messages": [
                            HumanMessage(content=tool_call["args"]["research_topic"])
                        ],
                        "research_topic": tool_call["args"]["research_topic"],
                    }
                )
                for tool_call in conduct_research_calls
            ]
            results = await asyncio.gather(*coros, return_exceptions=True)

            for result, tool_call in zip(results, conduct_research_calls):
                if isinstance(result, BaseException):
                    content = f"Research sub-agent failed: {result}"
                else:
                    content = result.get(
                        "compressed_research", "Error synthesizing research report"
                    )
                    all_raw_notes.append("\n".join(result.get("raw_notes", [])))
                tool_messages.append(
                    ToolMessage(
                        content=content,
                        name=tool_call["name"],
                        tool_call_id=tool_call["id"],
                    )
                )

    if should_end:
        return Command(
            goto=END,
            update={
                "notes": get_notes_from_tool_calls(supervisor_messages),
                "research_brief": state.get("research_brief", ""),
            },
        )
    return Command(
        goto="supervisor",
        update={
            "supervisor_messages": tool_messages,
            "raw_notes": all_raw_notes,
        },
    )


supervisor_builder = StateGraph(SupervisorState)
supervisor_builder.add_node("supervisor", supervisor)
supervisor_builder.add_node("supervisor_tools", supervisor_tools)
supervisor_builder.add_edge(START, "supervisor")
supervisor_agent = supervisor_builder.compile()
