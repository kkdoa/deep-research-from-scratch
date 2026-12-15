"""Unit tests for configuration, search helpers and report storage."""

from __future__ import annotations

import dataclasses

from deep_research_from_scratch import config
from deep_research_from_scratch.search import set_search_provider_override
from deep_research_from_scratch.storage import list_reports, save_report, slugify
from deep_research_from_scratch.utils import (
    deduplicate_search_results,
    format_search_output,
    get_today_str,
    tavily_search,
)


def test_today_string_is_windows_compatible():
    value = get_today_str()
    assert "%" not in value
    assert "," in value
    assert len(value) > 8


def test_search_results_are_deduplicated_and_formatted():
    payload = [
        {
            "results": [
                {"title": "A", "url": "https://a.example", "content": "one"},
                {"title": "A again", "url": "https://a.example", "content": "dup"},
            ]
        },
        {"results": [{"title": "B", "url": "https://b.example", "content": "two"}]},
    ]
    unique = deduplicate_search_results(payload)
    assert list(unique) == ["https://a.example", "https://b.example"]
    formatted = format_search_output(
        {
            "https://a.example": {"title": "A", "content": "summary"},
        }
    )
    assert "SOURCE 1" in formatted
    assert "https://a.example" in formatted


def test_empty_search_output_has_actionable_message():
    assert "No valid search results" in format_search_output({})


def test_search_tool_uses_override(fake_models, fake_search):
    result = tavily_search.invoke({"query": "test query"})
    assert "Example Source" in result
    assert "https://example.com" in result
    assert "summary" in result.lower() or "concise" in result.lower()
    assert fake_search.calls == ["test query"]


def test_settings_role_fallbacks(monkeypatch):
    monkeypatch.setenv("DEEP_RESEARCH_MODEL", "openai:gpt-4.1-mini")
    monkeypatch.setenv("DEEP_RESEARCH_FAST_MODEL", "openai:gpt-4.1-nano")
    monkeypatch.delenv("DEEP_RESEARCH_WRITER_MODEL", raising=False)
    settings = config.Settings.from_env()
    assert settings.model_for("writer") == "openai:gpt-4.1-mini"
    assert settings.model_for("summarizer") == "openai:gpt-4.1-nano"
    assert settings.model_for("supervisor") == "openai:gpt-4.1-mini"


def test_deepseek_spec_uses_suggested_max_tokens(monkeypatch):
    monkeypatch.setenv("DEEP_RESEARCH_MODEL", "openai:deepseek-chat")
    monkeypatch.setenv("DEEP_RESEARCH_FAST_MODEL", "openai:deepseek-chat")
    monkeypatch.delenv("DEEP_RESEARCH_MAX_TOKENS", raising=False)
    monkeypatch.delenv("DEEP_RESEARCH_WRITER_MAX_TOKENS", raising=False)
    settings = config.Settings.from_env()
    assert settings.max_tokens_for("writer") is None


def test_search_provider_auto_selection(monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.setenv("DEEP_RESEARCH_SEARCH_PROVIDER", "auto")
    assert config.Settings.from_env().resolved_search_provider == "duckduckgo"
    monkeypatch.setenv("TAVILY_API_KEY", "not-a-real-key")
    assert config.Settings.from_env().resolved_search_provider == "tavily"


def test_storage_writes_markdown_and_sidecar(report_dir, monkeypatch):
    settings = dataclasses.replace(config.settings, output_dir=report_dir)
    monkeypatch.setattr(config, "settings", settings)

    path = save_report(
        "# Report\n\nBody",
        query='A/B: "test" report?',
        research_brief="Research this.",
        metadata={"duration_seconds": 1.5},
    )
    assert path.exists()
    assert path.suffix == ".md"
    assert path.with_suffix(".json").exists()
    reports = list_reports()
    assert reports[0]["query"] == 'A/B: "test" report?'
    assert reports[0]["markdown_file"] == path.name
    assert slugify('A/B: "test"') == "A-B-test"


def test_search_provider_override_can_be_cleared(fake_search):
    assert fake_search.name == "fake"
    set_search_provider_override(None)
