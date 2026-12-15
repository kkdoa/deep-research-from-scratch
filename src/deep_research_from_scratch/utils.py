"""Research utilities, web-search tool and content summarisation."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from langchain_core.messages import HumanMessage
from langchain_core.tools import InjectedToolArg, tool

from deep_research_from_scratch.llm import get_structured_model
from deep_research_from_scratch.prompts import summarize_webpage_prompt
from deep_research_from_scratch.search import SearchError, search_multiple
from deep_research_from_scratch.state_research import Summary

logger = logging.getLogger(__name__)


def get_today_str() -> str:
    """Return the current date in a portable, human-readable format."""
    now = datetime.now()
    return f"{now:%a %b} {now.day}, {now.year}"


def get_current_dir() -> Path:
    """Return this module's directory, compatible with notebooks and scripts."""
    try:
        return Path(__file__).resolve().parent
    except NameError:  # pragma: no cover - defensive for odd exec contexts
        return Path.cwd()


def tavily_search_multiple(
    search_queries: list[str],
    max_results: int = 3,
    topic: Literal["general", "news", "finance"] = "general",
    include_raw_content: bool = True,
) -> list[dict[str, Any]]:
    """Search the web for several queries.

    Uses Tavily when configured and DuckDuckGo otherwise.  The returned shape
    matches Tavily's response so downstream code is provider-agnostic.
    """
    return search_multiple(
        search_queries,
        max_results=max_results,
        topic=topic,
        include_raw_content=include_raw_content,
    )


def summarize_webpage_content(webpage_content: str) -> str:
    """Summarise webpage content with the configured fast model."""
    try:
        structured_model = get_structured_model("summarizer", Summary)
        summary = structured_model.invoke(
            [
                HumanMessage(
                    content=summarize_webpage_prompt.format(
                        webpage_content=webpage_content,
                        date=get_today_str(),
                    )
                )
            ]
        )
        return (
            f"<summary>\n{summary.summary}\n</summary>\n\n"
            f"<key_excerpts>\n{summary.key_excerpts}\n</key_excerpts>"
        )
    except Exception as exc:
        logger.warning("Failed to summarize webpage: %s", exc)
        return webpage_content[:1000] + "..." if len(webpage_content) > 1000 else webpage_content


def deduplicate_search_results(search_results: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Deduplicate search results by URL, preserving first-seen order."""
    unique_results: dict[str, dict[str, Any]] = {}
    for response in search_results:
        for result in response.get("results", []):
            url = result.get("url")
            if url and url not in unique_results:
                unique_results[url] = result
    return unique_results


def _process_single_result(result: dict[str, Any]) -> dict[str, Any]:
    raw_content = result.get("raw_content")
    if raw_content:
        content = summarize_webpage_content(raw_content)
    else:
        content = result.get("content", "")
    return {"title": result.get("title") or result.get("url", "Untitled"), "content": content}


def process_search_results(unique_results: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Summarise each unique result, preserving the input order."""
    if not unique_results:
        return {}
    items = list(unique_results.items())
    if len(items) == 1:
        processed = [_process_single_result(items[0][1])]
    else:
        with ThreadPoolExecutor(max_workers=min(4, len(items))) as pool:
            processed = list(pool.map(_process_single_result, [item[1] for item in items]))
    return {url: result for (url, _), result in zip(items, processed)}


def format_search_output(summarized_results: dict[str, dict[str, Any]]) -> str:
    """Format search results into clearly separated source blocks."""
    if not summarized_results:
        return (
            "No valid search results found. Please try different search queries "
            "or use a different search API."
        )

    parts = ["Search results:"]
    for i, (url, result) in enumerate(summarized_results.items(), 1):
        parts.append(f"\n--- SOURCE {i}: {result['title']} ---")
        parts.append(f"URL: {url}\n\nSUMMARY:\n{result['content']}\n")
        parts.append("-" * 80)
    return "\n".join(parts)


@tool(parse_docstring=True)
def tavily_search(
    query: str,
    max_results: Annotated[int, InjectedToolArg] = 3,
    topic: Annotated[Literal["general", "news", "finance"], InjectedToolArg] = "general",
) -> str:
    """Fetch web search results with content summarisation.

    Args:
        query: A single search query to execute.
        max_results: Maximum number of results to return.
        topic: Topic filter for results ('general', 'news', 'finance').

    Returns:
        A formatted string of search results with summaries.
    """
    try:
        search_results = tavily_search_multiple(
            [query],
            max_results=max_results,
            topic=topic,
            include_raw_content=True,
        )
        unique_results = deduplicate_search_results(search_results)
        summarized_results = process_search_results(unique_results)
        return format_search_output(summarized_results)
    except SearchError as exc:
        return f"Search failed: {exc}"
    except Exception as exc:
        return f"Search failed with an unexpected error: {exc}"


@tool(parse_docstring=True)
def think_tool(reflection: str) -> str:
    """Record a strategic reflection on research progress and next steps.

    Use this tool after each search to analyse results, assess gaps and decide
    whether more research is needed.

    Args:
        reflection: Detailed reflection on findings, gaps and next steps.

    Returns:
        Confirmation that the reflection was recorded.
    """
    return f"Reflection recorded: {reflection}"
