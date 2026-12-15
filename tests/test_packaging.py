"""Checks for the split dependency profile and release metadata."""

from __future__ import annotations

import tomllib
from pathlib import Path

import deep_research_from_scratch


def _project() -> dict:
    root = Path(__file__).resolve().parents[1]
    return tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def test_optional_dependency_profile_is_split():
    project = _project()
    base = project["dependencies"]
    extras = project["optional-dependencies"]

    base_joined = "\n".join(base).lower()
    assert "fastapi" not in base_joined
    assert "jupyter" not in base_joined
    assert "langchain-anthropic" not in base_joined
    assert "langchain-mcp-adapters" not in base_joined
    assert "langchain-community" not in base_joined
    assert "langchain-tavily" not in base_joined

    assert {"web", "notebooks", "mcp", "anthropic", "all", "dev"} <= set(extras)
    assert any(dependency.startswith("fastapi") for dependency in extras["web"])
    assert any(dependency.startswith("jupyter") for dependency in extras["notebooks"])
    assert any(
        dependency.startswith("langchain-anthropic")
        for dependency in extras["anthropic"]
    )
    assert any(
        dependency.startswith("langchain-mcp-adapters") for dependency in extras["mcp"]
    )
    assert any(dependency.startswith("pytest") for dependency in extras["dev"])
    assert any(dependency.startswith("fastapi") for dependency in extras["dev"])


def test_package_version_matches_project_metadata():
    assert deep_research_from_scratch.__version__ == _project()["version"]
