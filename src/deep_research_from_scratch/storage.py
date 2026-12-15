"""Persistence helpers for completed research reports."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from deep_research_from_scratch import config

_INVALID_FILENAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def slugify(text: str, max_length: int = 48) -> str:
    """Turn a research question into a safe, readable filename fragment."""
    text = _INVALID_FILENAME.sub(" ", text or "research")
    text = re.sub(r"\s+", "-", text.strip()).strip(".-")
    return (text[:max_length].rstrip(".-") or "research")


def save_report(
    report: str,
    *,
    query: str,
    research_brief: str = "",
    metadata: dict[str, Any] | None = None,
) -> Path:
    """Write a Markdown report and a JSON sidecar; return the Markdown path."""
    output_dir = config.settings.output_dir
    if not output_dir.is_absolute():
        output_dir = Path.cwd() / output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    stem = f"{stamp}-{slugify(query)}"
    markdown_path = output_dir / f"{stem}.md"
    suffix = 2
    while markdown_path.exists():
        markdown_path = output_dir / f"{stem}-{suffix}.md"
        suffix += 1

    markdown_path.write_text(report, encoding="utf-8")
    sidecar = {
        "query": query,
        "research_brief": research_brief,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "model": config.settings.model_for("writer"),
        "search_provider": config.settings.resolved_search_provider,
        "characters": len(report),
        **(metadata or {}),
    }
    markdown_path.with_suffix(".json").write_text(
        json.dumps(sidecar, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return markdown_path


def list_reports(limit: int = 20) -> list[dict[str, Any]]:
    """Return metadata for the newest saved reports."""
    output_dir = config.settings.output_dir
    if not output_dir.is_absolute():
        output_dir = Path.cwd() / output_dir
    if not output_dir.exists():
        return []
    entries: list[dict[str, Any]] = []
    for path in sorted(output_dir.glob("*.json"), reverse=True)[:limit]:
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        entry["markdown_file"] = path.with_suffix(".md").name
        entry["json_file"] = path.name
        entries.append(entry)
    return entries
