"""Web-search providers with an API-key-free fallback.

The upstream tutorial uses Tavily.  This recreated project keeps Tavily as the
preferred provider and falls back to DuckDuckGo plus direct page extraction
when no Tavily key is configured, so the research agent works out of the box.
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Literal, Protocol

import httpx
from bs4 import BeautifulSoup

from deep_research_from_scratch import config

Topic = Literal["general", "news", "finance"]
MAX_RAW_CONTENT = 30_000


class SearchError(RuntimeError):
    """Raised when a configured search provider cannot complete a query."""


class SearchProvider(Protocol):
    """Minimal interface shared by search backends."""

    name: str

    def search(
        self,
        query: str,
        max_results: int,
        topic: Topic,
        include_raw_content: bool,
    ) -> dict[str, Any]:
        """Execute one query and return a Tavily-shaped response."""


class TavilySearchProvider:
    """Thin wrapper around the official Tavily client."""

    name = "tavily"

    def __init__(self) -> None:
        """Create a Tavily client from the environment."""
        api_key = os.getenv("TAVILY_API_KEY")
        if not api_key:
            raise SearchError(
                "Tavily is selected but TAVILY_API_KEY is not set. "
                "Set the key or use DEEP_RESEARCH_SEARCH_PROVIDER=duckduckgo."
            )
        try:
            from tavily import TavilyClient
        except ImportError as exc:  # pragma: no cover - dependency is declared
            raise SearchError("Install tavily-python to use Tavily search.") from exc
        self._client = TavilyClient(api_key=api_key)

    def search(
        self,
        query: str,
        max_results: int,
        topic: Topic,
        include_raw_content: bool,
    ) -> dict[str, Any]:
        """Run a Tavily query and normalise failures."""
        try:
            return self._client.search(
                query,
                max_results=max_results,
                include_raw_content=include_raw_content,
                topic=topic,
            )
        except Exception as exc:
            raise SearchError(f"Tavily search failed: {exc}") from exc


def _clean_text(text: str) -> str:
    return " ".join(text.split())


def _extract_from_html(html: str, url: str) -> str:
    """Extract the main readable text from an HTML document."""
    try:
        import trafilatura

        extracted = trafilatura.extract(
            html,
            url=url,
            include_comments=False,
            include_tables=True,
            favor_precision=True,
        )
        if extracted and extracted.strip():
            return _clean_text(extracted)
    except Exception:
        pass

    soup = BeautifulSoup(html, "html.parser")
    for element in soup(["script", "style", "noscript", "svg", "nav", "footer"]):
        element.decompose()
    text = soup.get_text(" ", strip=True)
    return _clean_text(text)


def _fetch_page_text(client: httpx.Client, url: str) -> str | None:
    """Fetch a URL and return extracted text, or ``None`` on failure."""
    if not url.startswith(("http://", "https://")):
        return None
    try:
        response = client.get(url, follow_redirects=True)
        response.raise_for_status()
    except Exception:
        return None

    content_type = response.headers.get("content-type", "").lower()
    if "text/plain" in content_type:
        text = response.text
    elif "html" in content_type or "xml" in content_type or not content_type:
        text = _extract_from_html(response.text, url)
    else:
        return None
    return _clean_text(text)[:MAX_RAW_CONTENT] if text.strip() else None


class DuckDuckGoSearchProvider:
    """Keyless search using DuckDuckGo results and direct page extraction."""

    name = "duckduckgo"

    def __init__(self) -> None:
        """Create the keyless search provider."""
        try:
            from ddgs import DDGS
        except ImportError as exc:  # pragma: no cover - dependency is declared
            raise SearchError("Install ddgs to use the DuckDuckGo search fallback.") from exc
        self._ddgs_cls = DDGS
        self._region = os.getenv("DEEP_RESEARCH_SEARCH_REGION", "wt-wt")
        self._timeout = float(os.getenv("DEEP_RESEARCH_FETCH_TIMEOUT", "12"))
        self._backend = os.getenv("DEEP_RESEARCH_DDGS_BACKEND", "auto")

    def _search(self, query: str, max_results: int) -> list[dict[str, Any]]:
        """Run DDGS with a fallback that excludes the fragile Bing scraper."""
        backends = [self._backend]
        if self._backend == "auto":
            backends.append("google,yahoo,duckduckgo,brave,startpage,mojeek")
        errors: list[str] = []
        for backend in backends:
            try:
                with self._ddgs_cls(timeout=max(5, int(self._timeout))) as ddgs:
                    raw_results = list(
                        ddgs.text(
                            query,
                            region=self._region,
                            safesearch="moderate",
                            max_results=max(1, max_results),
                            backend=backend,
                        )
                    )
            except Exception as exc:
                errors.append(str(exc))
                continue
            valid = [
                item
                for item in raw_results
                if str(item.get("href") or item.get("url") or "").startswith(
                    ("http://", "https://")
                )
            ]
            if valid:
                return valid
        if not errors:
            errors.append("no valid results returned")
        raise SearchError(f"DuckDuckGo search failed: {'; '.join(errors)}")

    def search(
        self,
        query: str,
        max_results: int,
        topic: Topic,
        include_raw_content: bool,
    ) -> dict[str, Any]:
        """Search, fetch top pages and return Tavily-shaped results."""
        raw_results = self._search(query, max_results)
        results: list[dict[str, Any]] = []
        seen_urls: set[str] = set()
        for item in raw_results:
            url = item.get("href") or item.get("url") or ""
            if not url.startswith(("http://", "https://")) or url in seen_urls:
                continue
            seen_urls.add(url)
            results.append(
                {
                    "title": item.get("title") or url,
                    "url": url,
                    "content": item.get("body") or "",
                    "raw_content": None,
                    "score": item.get("score"),
                }
            )
        results = results[:max_results]

        if include_raw_content and results:
            urls = [result["url"] for result in results]
            extracted: dict[str, str | None] = {}
            try:
                with httpx.Client(
                    timeout=httpx.Timeout(self._timeout),
                    follow_redirects=True,
                    headers={
                        "User-Agent": (
                            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                            "AppleWebKit/537.36 (KHTML, like Gecko) "
                            "Chrome/121.0 Safari/537.36 DeepResearch/0.2"
                        )
                    },
                ) as client:
                    with ThreadPoolExecutor(max_workers=min(4, len(urls))) as pool:
                        futures = {
                            pool.submit(_fetch_page_text, client, url): url
                            for url in urls
                        }
                        for future in as_completed(futures):
                            url = futures[future]
                            try:
                                extracted[url] = future.result()
                            except Exception:
                                extracted[url] = None
            except Exception:
                extracted = {}

            for result in results:
                result["raw_content"] = extracted.get(result["url"])

        return {"query": query, "results": results, "provider": self.name}


_SEARCH_PROVIDER_OVERRIDE: SearchProvider | None = None


def set_search_provider_override(provider: SearchProvider | None) -> None:
    """Override provider selection (primarily for tests and custom integrations)."""
    global _SEARCH_PROVIDER_OVERRIDE
    _SEARCH_PROVIDER_OVERRIDE = provider


def get_search_provider() -> SearchProvider:
    """Return the configured search provider."""
    if _SEARCH_PROVIDER_OVERRIDE is not None:
        return _SEARCH_PROVIDER_OVERRIDE
    if config.settings.resolved_search_provider == "tavily":
        return TavilySearchProvider()
    return DuckDuckGoSearchProvider()


def search_multiple(
    search_queries: list[str],
    max_results: int = 3,
    topic: Topic = "general",
    include_raw_content: bool = True,
) -> list[dict[str, Any]]:
    """Run one query per entry and return Tavily-shaped responses."""
    provider = get_search_provider()
    responses: list[dict[str, Any]] = []
    for query in search_queries:
        responses.append(
            provider.search(
                query,
                max_results=max_results,
                topic=topic,
                include_raw_content=include_raw_content,
            )
        )
    return responses
