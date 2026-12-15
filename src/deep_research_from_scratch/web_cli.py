"""Entry point for the web workbench with an actionable missing-extra message."""

from __future__ import annotations

_MISSING_WEB_PACKAGES = {"fastapi", "uvicorn", "starlette", "websockets", "wsproto"}


def main() -> None:
    """Start the web UI, explaining how to install the web extra if needed."""
    try:
        from deep_research_from_scratch.app import main as web_main

        web_main()
    except ModuleNotFoundError as exc:
        if (exc.name or "") not in _MISSING_WEB_PACKAGES:
            raise
        raise SystemExit(
            "Could not start the web workbench because "
            f"'{exc.name}' is not installed.\n"
            "Install the web dependencies first:\n"
            "  uv sync --extra web\n"
            "  uv run --extra web deep-research-web\n"
            "  pip install 'deep_research_from_scratch[web]'"
        ) from exc


if __name__ == "__main__":  # pragma: no cover
    main()
