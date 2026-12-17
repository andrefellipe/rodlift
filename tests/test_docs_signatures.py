"""The signatures of the API pages are formatted wherever the documentation is built.

mkdocstrings formats a signature that does not fit its line with ruff. Where ruff is not
installed it leaves the signature on one line, and its message about that is not a
warning: ``mkdocs build --strict`` passes, and the pages come out in another form. The
dependency group of the documentation did not name ruff, and the workflows built the
pages with it only because a ``uv run`` installs every development tool before it runs.
These tests hold that the group names ruff, and that the build warns where it is missing.
"""

from __future__ import annotations

import importlib.util
import logging
import tomllib
from importlib.machinery import ModuleSpec
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
HOOKS = ROOT / "mkdocs_hooks.py"


def _hooks() -> ModuleType:
    spec = importlib.util.spec_from_file_location("mkdocs_hooks", HOOKS)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_group_of_the_documentation_names_the_formatter() -> None:
    """With the bound of the group ``lint``: the two groups ask for one ruff."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    groups = project["dependency-groups"]
    (formatter,) = [
        requirement
        for requirement in groups["docs"]
        if isinstance(requirement, str) and requirement.startswith("ruff")
    ]
    assert formatter in groups["lint"]


# A source distribution holds the tests without the documentation and its tools.
@pytest.mark.skipif(not HOOKS.is_file(), reason="no documentation hooks")
def test_the_build_warns_where_ruff_is_not_installed(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    hooks = _hooks()
    asked: list[str] = []

    def installed(name: str) -> ModuleSpec:
        asked.append(name)
        return ModuleSpec(name, None)

    def missing(name: str) -> None:
        asked.append(name)

    with caplog.at_level(logging.WARNING, logger="mkdocs"):
        monkeypatch.setattr(hooks, "find_spec", installed)
        hooks.on_pre_build(SimpleNamespace())
        assert caplog.messages == []
        monkeypatch.setattr(hooks, "find_spec", missing)
        hooks.on_pre_build(SimpleNamespace())
    (message,) = caplog.messages
    assert message.startswith("ruff is not installed: the signatures of the API pages")
    assert asked == ["ruff", "ruff"]
