"""End-to-end deep research system: scope → research → write."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END, START, StateGraph

from deep_research_from_scratch.llm import get_chat_model
from deep_research_from_scratch.multi_agent_supervisor import supervisor_agent
from deep_research_from_scratch.prompts import final_report_generation_prompt
from deep_research_from_scratch.research_agent_scope import (
    clarify_with_user,
    write_research_brief,
)
from deep_research_from_scratch.state_scope import AgentInputState, AgentState
from deep_research_from_scratch.utils import get_today_str


async def final_report_generation(state: AgentState) -> dict:
    """Synthesize the gathered findings into the final research report."""
    notes = state.get("notes", [])
    findings = "\n".join(notes) if notes else "No research notes were collected."
    prompt = final_report_generation_prompt.format(
        research_brief=state.get("research_brief", ""),
        findings=findings,
        date=get_today_str(),
    )
    model = get_chat_model("writer")
    response = await model.ainvoke([HumanMessage(content=prompt)])
    report = str(response.content)
    return {
        "final_report": report,
        "messages": [AIMessage(content="Here is the final report: " + report)],
    }


def build_full_agent(checkpointer: Any | None = None) -> Any:
    """Build and compile the complete workflow.

    Args:
        checkpointer: Optional LangGraph checkpointer for threaded sessions.
    """
    builder = StateGraph(AgentState, input_schema=AgentInputState)
    builder.add_node("clarify_with_user", clarify_with_user)
    builder.add_node("write_research_brief", write_research_brief)
    builder.add_node("supervisor_subgraph", supervisor_agent)
    builder.add_node("final_report_generation", final_report_generation)
    builder.add_edge(START, "clarify_with_user")
    builder.add_edge("write_research_brief", "supervisor_subgraph")
    builder.add_edge("supervisor_subgraph", "final_report_generation")
    builder.add_edge("final_report_generation", END)
    return builder.compile(checkpointer=checkpointer)


agent = build_full_agent()
