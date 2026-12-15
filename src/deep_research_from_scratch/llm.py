"""Lazy, configurable chat-model access for every graph node."""

from __future__ import annotations

import os
from typing import Any

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from deep_research_from_scratch import config

_MODEL_CACHE: dict[tuple[Any, ...], BaseChatModel] = {}
_MODEL_OVERRIDES: dict[str, BaseChatModel] = {}

VALID_STRUCTURED_MODES = {
    "function_calling",
    "json_mode",
    "json_schema",
    "auto",
}


def get_chat_model(role: str = "main", **overrides: Any) -> BaseChatModel:
    """Return a cached model for a logical role.

    Models are created lazily so importing the package (and running tests that
    do not need a provider) never requires credentials.

    Args:
        role: Logical role such as ``scope``, ``researcher`` or ``writer``.
        overrides: Keyword arguments forwarded to ``init_chat_model``.

    Returns:
        A LangChain chat model.
    """
    role = role.lower()
    if role in _MODEL_OVERRIDES:
        return _MODEL_OVERRIDES[role]

    model_spec = config.settings.model_for(role)
    kwargs: dict[str, Any] = {"temperature": config.settings.temperature}

    max_tokens = config.settings.max_tokens_for(role)
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens

    # Convenience: an OpenAI-compatible DeepSeek endpoint can be configured with
    # only DEEPSEEK_API_KEY, without duplicating it as OPENAI_API_KEY.
    provider, _, model_name = model_spec.partition(":")
    if (
        provider == "openai"
        and model_name.startswith("deepseek")
        and not os.getenv("OPENAI_API_KEY")
        and os.getenv("DEEPSEEK_API_KEY")
    ):
        kwargs.setdefault("api_key", os.getenv("DEEPSEEK_API_KEY"))
        kwargs.setdefault(
            "base_url", os.getenv("OPENAI_BASE_URL", "https://api.deepseek.com")
        )

    base_url = os.getenv("DEEP_RESEARCH_BASE_URL")
    if provider in {"openai", "azure_openai"} and base_url:
        kwargs.setdefault("base_url", base_url)
    api_key = os.getenv("DEEP_RESEARCH_API_KEY")
    if provider in {"openai", "azure_openai"} and api_key:
        kwargs.setdefault("api_key", api_key)

    kwargs.update(overrides)
    cache_key = (
        role,
        model_spec,
        tuple(sorted((key, str(value)) for key, value in kwargs.items())),
    )
    if cache_key not in _MODEL_CACHE:
        _MODEL_CACHE[cache_key] = init_chat_model(model_spec, **kwargs)
    return _MODEL_CACHE[cache_key]


def get_structured_model(role: str, schema: Any, **overrides: Any) -> Any:
    """Return a model configured for structured output.

    ``function_calling`` is the default because it works across OpenAI,
    Anthropic, DeepSeek and most OpenAI-compatible gateways.  It can be changed
    with ``DEEP_RESEARCH_STRUCTURED_OUTPUT_MODE``.
    """
    model = get_chat_model(role, **overrides)
    mode = config.settings.structured_output_mode
    if mode == "auto" or mode not in VALID_STRUCTURED_MODES:
        return model.with_structured_output(schema)
    return model.with_structured_output(schema, method=mode)


def set_model_override(role: str, model: BaseChatModel) -> None:
    """Replace a role with an explicit model (used by tests and embeddings)."""
    _MODEL_OVERRIDES[role.lower()] = model


def clear_model_overrides() -> None:
    """Remove all explicit role overrides."""
    _MODEL_OVERRIDES.clear()


def clear_model_cache() -> None:
    """Clear cached model instances after changing configuration."""
    _MODEL_CACHE.clear()


def missing_credentials() -> list[str]:
    """Return human-readable warnings for obvious missing provider keys."""
    warnings: list[str] = []
    checked: set[tuple[str, str]] = set()
    for role in ("scope", "supervisor", "researcher", "writer", "summarizer"):
        spec = config.settings.model_for(role)
        provider, _, model_name = spec.partition(":")
        key = (provider, model_name.split("-")[0])
        if key in checked:
            continue
        checked.add(key)

        if provider in {"openai", "azure_openai"}:
            if provider == "azure_openai":
                ok = bool(
                    os.getenv("AZURE_OPENAI_API_KEY")
                    or os.getenv("DEEP_RESEARCH_API_KEY")
                )
            else:
                deepseek = model_name.startswith("deepseek") and bool(
                    os.getenv("DEEPSEEK_API_KEY")
                )
                ok = bool(
                    os.getenv("OPENAI_API_KEY")
                    or os.getenv("DEEP_RESEARCH_API_KEY")
                    or deepseek
                )
            if not ok:
                warnings.append(
                    f"{spec}: set OPENAI_API_KEY (or DEEPSEEK_API_KEY for DeepSeek)."
                )
        elif provider == "anthropic" and not os.getenv("ANTHROPIC_API_KEY"):
            warnings.append(f"{spec}: set ANTHROPIC_API_KEY.")
        elif provider in {"google_genai", "google_vertexai"} and not (
            os.getenv("GOOGLE_API_KEY") or os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
        ):
            warnings.append(f"{spec}: set GOOGLE_API_KEY.")
        elif provider == "groq" and not os.getenv("GROQ_API_KEY"):
            warnings.append(f"{spec}: set GROQ_API_KEY.")
        elif provider == "mistralai" and not os.getenv("MISTRAL_API_KEY"):
            warnings.append(f"{spec}: set MISTRAL_API_KEY.")

    if not os.getenv("TAVILY_API_KEY") and config.settings.search_provider == "tavily":
        warnings.append(
            "DEEP_RESEARCH_SEARCH_PROVIDER=tavily requires TAVILY_API_KEY."
        )
    return warnings
