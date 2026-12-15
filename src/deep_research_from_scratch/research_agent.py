"""Iterative research agent with web search and reflection tools."""

from __future__ import annotations

from typing import Literal

from langchain_core.messages import (
    HumanMessage,
    SystemMessage,
    ToolMessage,
    filter_messages,
)
from langgraph.graph import END, START, StateGraph

from deep_research_from_scratch import config
from deep_research_from_scratch.llm import get_chat_model
from deep_research_from_scratch.prompts import (
    compress_research_human_message,
    compress_research_system_prompt,
    research_agent_prompt,
)
from deep_research_from_scratch.state_research import (
    ResearcherOutputState,
    ResearcherState,
)
from deep_research_from_scratch.utils import get_today_str, tavily_search, think_tool

tools = [tavily_search, think_tool]
tools_by_name = {tool.name: tool for tool in tools}


def llm_call(state: ResearcherState) -> dict:
    """Ask the researcher model to search, reflect or finish."""
    model = get_chat_model("researcher").bind_tools(tools)
    response = model.invoke(
        [SystemMessage(content=research_agent_prompt.format(date=get_today_str()))]
        + state["researcher_messages"]
    )
    return {
        "researcher_messages": [response],
        "tool_call_iterations": state.get("tool_call_iterations", 0) + 1,
    }


def tool_node(state: ResearcherState) -> dict:
    """Execute every tool call from the latest model message."""
    tool_calls = state["researcher_messages"][-1].tool_calls
    outputs: list[ToolMessage] = []
    for tool_call in tool_calls:
        tool = tools_by_name.get(tool_call["name"])
        if tool is None:
            observation = f"Unknown tool: {tool_call['name']}"
        else:
            try:
                observation = tool.invoke(tool_call["args"])
            except Exception as exc:  # keep the research loop alive
                observation = f"Tool {tool_call['name']} failed: {exc}"
        outputs.append(
            ToolMessage(
                content=str(observation),
                name=tool_call["name"],
                tool_call_id=tool_call["id"],
            )
        )
    return {"researcher_messages": outputs}


def budget_notice(state: ResearcherState) -> dict:
    """Close outstanding tool calls when the research budget is exhausted."""
    tool_calls = state["researcher_messages"][-1].tool_calls
    return {
        "researcher_messages": [
            ToolMessage(
                content=(
                    "Research tool-call budget reached. Stop searching and "
                    "synthesize the findings already collected."
                ),
                name=tool_call["name"],
                tool_call_id=tool_call["id"],
            )
            for tool_call in tool_calls
        ]
    }


def compress_research(state: ResearcherState) -> dict:
    """Compress findings while preserving facts, figures and source URLs."""
    model = get_chat_model("compressor")
    system_message = compress_research_system_prompt.format(date=get_today_str())
    messages = (
        [SystemMessage(content=system_message)]
        + state.get("researcher_messages", [])
        + [
            HumanMessage(
                content=compress_research_human_message.format(
                    research_topic=state.get("research_topic", "")
                )
            )
        ]
    )
    response = model.invoke(messages)
    raw_notes = [
        str(message.content)
        for message in filter_messages(
            state["researcher_messages"], include_types=["tool", "ai"]
        )
    ]
    return {
        "compressed_research": str(response.content),
        "raw_notes": ["\n".join(raw_notes)],
    }


def should_continue(
    state: ResearcherState,
) -> Literal["tool_node", "budget_notice", "compress_research"]:
    """Route to tools, budget closure, or final compression."""
    messages = state["researcher_messages"]
    last_message = messages[-1]
    if not last_message.tool_calls:
        return "compress_research"
    if state.get("tool_call_iterations", 0) >= config.settings.max_researcher_tool_calls:
        return "budget_notice"
    return "tool_node"


agent_builder = StateGraph(ResearcherState, output_schema=ResearcherOutputState)
agent_builder.add_node("llm_call", llm_call)
agent_builder.add_node("tool_node", tool_node)
agent_builder.add_node("budget_notice", budget_notice)
agent_builder.add_node("compress_research", compress_research)
agent_builder.add_edge(START, "llm_call")
agent_builder.add_conditional_edges(
    "llm_call",
    should_continue,
    {
        "tool_node": "tool_node",
        "budget_notice": "budget_notice",
        "compress_research": "compress_research",
    },
)
agent_builder.add_edge("tool_node", "llm_call")
agent_builder.add_edge("budget_notice", "compress_research")
agent_builder.add_edge("compress_research", END)

researcher_agent = agent_builder.compile()
