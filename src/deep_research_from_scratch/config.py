"""Runtime configuration for the deep research system.

The upstream project hard-codes OpenAI and Anthropic model names in each
module.  This module keeps those defaults but makes every model role
configurable so the same graphs can run with OpenAI, Anthropic, DeepSeek,
OpenRouter, Ollama, or any other provider supported by LangChain.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PACKAGE_DIR = Path(__file__).resolve().parent
_SOURCE_ROOT = PACKAGE_DIR.parents[1] if len(PACKAGE_DIR.parents) > 1 else PACKAGE_DIR
# In a source checkout this points at the project root; in a normal wheel
# installation it falls back to the current directory so we never read a random
# .env from a virtual environment's parent folder.
PROJECT_ROOT = _SOURCE_ROOT if (_SOURCE_ROOT / "pyproject.toml").is_file() else Path.cwd()


def load_environment() -> None:
    """Load `.env` files without overriding variables set by the host process."""
    candidates = [Path.cwd() / ".env", PROJECT_ROOT / ".env"]
    seen: set[Path] = set()
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if resolved.is_file():
            load_dotenv(resolved, override=False)


load_environment()


def _int_env(name: str, default: int, minimum: int = 1) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Resolved settings for one process invocation."""

    model: str = "openai:gpt-4.1"
    fast_model: str = "openai:gpt-4.1-mini"
    writer_model: str | None = None
    supervisor_model: str | None = None
    researcher_model: str | None = None
    scope_model: str | None = None
    structured_output_mode: str = "function_calling"
    temperature: float = 0.0
    search_provider: str = "auto"
    max_concurrent_researchers: int = 3
    max_supervisor_iterations: int = 6
    max_researcher_tool_calls: int = 8
    output_dir: Path = Path("reports")
    host: str = "127.0.0.1"
    port: int = 8000

    @classmethod
    def from_env(cls) -> Settings:
        """Build settings from environment variables."""
        return cls(
            model=os.getenv("DEEP_RESEARCH_MODEL", "openai:gpt-4.1"),
            fast_model=os.getenv("DEEP_RESEARCH_FAST_MODEL", "openai:gpt-4.1-mini"),
            writer_model=os.getenv("DEEP_RESEARCH_WRITER_MODEL") or None,
            supervisor_model=os.getenv("DEEP_RESEARCH_SUPERVISOR_MODEL") or None,
            researcher_model=os.getenv("DEEP_RESEARCH_RESEARCHER_MODEL") or None,
            scope_model=os.getenv("DEEP_RESEARCH_SCOPE_MODEL") or None,
            structured_output_mode=os.getenv(
                "DEEP_RESEARCH_STRUCTURED_OUTPUT_MODE", "function_calling"
            ),
            temperature=_float_env("DEEP_RESEARCH_TEMPERATURE", 0.0),
            search_provider=os.getenv("DEEP_RESEARCH_SEARCH_PROVIDER", "auto").lower(),
            max_concurrent_researchers=_int_env(
                "DEEP_RESEARCH_MAX_CONCURRENT_RESEARCHERS", 3
            ),
            max_supervisor_iterations=_int_env(
                "DEEP_RESEARCH_MAX_SUPERVISOR_ITERATIONS", 6
            ),
            max_researcher_tool_calls=_int_env(
                "DEEP_RESEARCH_MAX_RESEARCHER_TOOL_CALLS", 8
            ),
            output_dir=Path(os.getenv("DEEP_RESEARCH_OUTPUT_DIR", "reports")),
            host=os.getenv("DEEP_RESEARCH_HOST", "127.0.0.1"),
            port=_int_env("DEEP_RESEARCH_PORT", 8000),
        )

    def model_for(self, role: str) -> str:
        """Return the full model spec for a logical role.

        Roles fall back to `DEEP_RESEARCH_MODEL`; summarisation and compression
        use the cheaper `DEEP_RESEARCH_FAST_MODEL`.
        """
        role = role.lower()
        if role in {"scope", "clarify"}:
            return self.scope_model or self.model
        if role in {"supervisor", "lead"}:
            return self.supervisor_model or self.model
        if role in {"researcher", "research"}:
            return self.researcher_model or self.model
        if role in {"writer", "report"}:
            return self.writer_model or self.model
        if role in {"summarizer", "compressor", "fast"}:
            return self.fast_model or self.model
        return self.model

    def max_tokens_for(self, role: str) -> int | None:
        """Resolve an optional max-token cap for a role.

        Anthropic requires `max_tokens`, so a generous default is supplied.
        For OpenAI-compatible providers the model default is preserved unless
        the user explicitly sets a cap.
        """
        role = role.lower()
        raw = os.getenv(f"DEEP_RESEARCH_{role.upper()}_MAX_TOKENS")
        if raw is None:
            raw = os.getenv("DEEP_RESEARCH_MAX_TOKENS")
        if raw:
            try:
                return max(256, int(raw))
            except ValueError:
                pass
        if self.model_for(role).startswith("anthropic:"):
            return 16000
        return None

    @property
    def resolved_search_provider(self) -> str:
        """Return the search backend that will actually be used."""
        if self.search_provider in {"tavily", "ddg", "duckduckgo"}:
            return "tavily" if self.search_provider == "tavily" else "duckduckgo"
        return "tavily" if os.getenv("TAVILY_API_KEY") else "duckduckgo"


settings = Settings.from_env()


def reload_settings() -> Settings:
    """Reload `.env` and rebuild the process-wide settings object."""
    global settings
    load_environment()
    settings = Settings.from_env()
    return settings
