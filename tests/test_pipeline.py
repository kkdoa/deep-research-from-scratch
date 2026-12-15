"""Offline end-to-end tests for the recreated research graphs."""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from deep_research_from_scratch.research_agent_full import build_full_agent


async def test_full_agent_completes_without_network(fake_models, fake_search):
    graph = build_full_agent(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "happy-path"}, "recursion_limit": 120}

    result = await graph.ainvoke(
        {"messages": [HumanMessage(content="Research the test topic")]},
        config=config,
    )

    assert "Test Research Report" in result["final_report"]
    assert "Research the test topic with primary sources." in result["research_brief"]
    assert result["notes"]
    assert fake_search.calls == ["test topic evidence"]
    assert any(
        isinstance(message, AIMessage)
        and "Here is the final report:" in str(message.content)
        for message in result["messages"]
    )


async def test_full_agent_clarifies_then_resumes(fake_models, fake_search):
    fake_models["scope"].clarify_once = True
    graph = build_full_agent(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "clarify-path"}, "recursion_limit": 120}

    first = await graph.ainvoke(
        {"messages": [HumanMessage(content="I want to research something")]},
        config=config,
    )
    assert not first.get("final_report")
    assert "clarify" in str(first["messages"][-1].content).lower()
    assert fake_models["scope"].clarify_count == 1

    second = await graph.ainvoke(
        {"messages": [HumanMessage(content="Focus on primary sources")]},
        config=config,
    )
    assert "Test Research Report" in second["final_report"]
    assert fake_models["scope"].clarify_count == 2
    assert fake_search.calls


async def test_full_agent_handles_two_sessions_independently(fake_models, fake_search):
    graph = build_full_agent(checkpointer=InMemorySaver())
    first = await graph.ainvoke(
        {"messages": [HumanMessage(content="First topic")]},
        config={"configurable": {"thread_id": "session-a"}, "recursion_limit": 120},
    )
    second = await graph.ainvoke(
        {"messages": [HumanMessage(content="Second topic")]},
        config={"configurable": {"thread_id": "session-b"}, "recursion_limit": 120},
    )
    assert "Test Research Report" in first["final_report"]
    assert "Test Research Report" in second["final_report"]
    assert len(fake_search.calls) == 2
