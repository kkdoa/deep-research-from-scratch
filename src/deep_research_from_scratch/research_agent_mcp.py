"""Research agent that uses a local MCP filesystem server as its tool set."""

from __future__ import annotations

import os
from typing import Literal

from langchain_core.messages import (
    HumanMessage,
    SystemMessage,
    ToolMessage,
    filter_messages,
)
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.graph import END, START, StateGraph

from deep_research_from_scratch.llm import get_chat_model
from deep_research_from_scratch.prompts import (
    compress_research_human_message,
    compress_research_system_prompt,
    research_agent_prompt_with_mcp,
)
from deep_research_from_scratch.state_research import (
    ResearcherOutputState,
    ResearcherState,
)
from deep_research_from_scratch.utils import get_current_dir, get_today_str, think_tool

_npx = "npx.cmd" if os.name == "nt" else "npx"
mcp_config = {
    "filesystem": {
        "command": _npx,
        "args": [
            "-y",
            "@modelcontextprotocol/server-filesystem",
            str(get_current_dir() / "files"),
        ],
        "transport": "stdio",
    }
}

_client: MultiServerMCPClient | None = None


def get_mcp_client() -> MultiServerMCPClient:
    """Lazily create the MCP client so imports stay lightweight."""
    global _client
    if _client is None:
        _client = MultiServerMCPClient(mcp_config)
    return _client


async def llm_call(state: ResearcherState) -> dict:
    """Ask the model to use an MCP filesystem tool or finish."""
    client = get_mcp_client()
    mcp_tools = await client.get_tools()
    tools = mcp_tools + [think_tool]
    model = get_chat_model("mcp").bind_tools(tools)
    response = await model.ainvoke(
        [
            SystemMessage(
                content=research_agent_prompt_with_mcp.format(date=get_today_str())
            )
        ]
        + state["researcher_messages"]
    )
    return {"researcher_messages": [response]}


async def tool_node(state: ResearcherState) -> dict:
    """Execute pending MCP tool calls asynchronously."""
    tool_calls = state["researcher_messages"][-1].tool_calls
    client = get_mcp_client()
    mcp_tools = await client.get_tools()
    tools_by_name = {tool.name: tool for tool in mcp_tools + [think_tool]}

    observations: list[str] = []
    for tool_call in tool_calls:
        tool = tools_by_name.get(tool_call["name"])
        if tool is None:
            observation = f"Unknown tool: {tool_call['name']}"
        elif tool_call["name"] == "think_tool":
            observation = tool.invoke(tool_call["args"])
        else:
            try:
                observation = await tool.ainvoke(tool_call["args"])
            except Exception as exc:
                observation = f"Tool {tool_call['name']} failed: {exc}"
        observations.append(str(observation))

    return {
        "researcher_messages": [
            ToolMessage(
                content=observation,
                name=tool_call["name"],
                tool_call_id=tool_call["id"],
            )
            for observation, tool_call in zip(observations, tool_calls)
        ]
    }


def compress_research(state: ResearcherState) -> dict:
    """Compress file-based findings into notes for a supervisor."""
    model = get_chat_model("compressor")
    messages = (
        [
            SystemMessage(
                content=compress_research_system_prompt.format(date=get_today_str())
            )
        ]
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
) -> Literal["tool_node", "compress_research"]:
    """Continue the loop while the model requests tools."""
    last_message = state["researcher_messages"][-1]
    return "tool_node" if last_message.tool_calls else "compress_research"


agent_builder_mcp = StateGraph(ResearcherState, output_schema=ResearcherOutputState)
agent_builder_mcp.add_node("llm_call", llm_call)
agent_builder_mcp.add_node("tool_node", tool_node)
agent_builder_mcp.add_node("compress_research", compress_research)
agent_builder_mcp.add_edge(START, "llm_call")
agent_builder_mcp.add_conditional_edges(
    "llm_call",
    should_continue,
    {
        "tool_node": "tool_node",
        "compress_research": "compress_research",
    },
)
agent_builder_mcp.add_edge("tool_node", "llm_call")
agent_builder_mcp.add_edge("compress_research", END)

agent_mcp = agent_builder_mcp.compile()
