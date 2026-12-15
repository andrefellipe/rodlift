"""The files of the repository link to the documentation with its version.

An address of the site without a version (``/scope/`` and not ``/latest/scope/``) is a
page that does not exist. Only a script of the "Page not found" page sends a browser on
to ``/latest/``: a reader without JavaScript, and a link checker, stop there.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://rodlift.andrefellipelabs.com/"
# The changelog keeps the links of each release as they were written, and a file of
# one's own notes (``CLAUDE.local.md``) is not a file of the repository.
FILES = sorted(
    p for p in ROOT.glob("*.md") if p.name != "CHANGELOG.md" and not p.name.endswith(".local.md")
)
_ADDRESS = re.compile(re.escape(SITE) + r"([^\s)>\"']*)")
_VERSION = re.compile(r"(latest|\d+\.\d+)/")


def _without_a_version(text: str) -> list[str]:
    """The paths of the addresses of the site in ``text`` that name no version."""
    return [path for path in _ADDRESS.findall(text) if path and not _VERSION.match(path)]


def test_an_address_without_a_version_is_found() -> None:
    text = (
        f"[a]({SITE}scope/#use-of-results) [b]({SITE}latest/scope/) [c]({SITE}1.0/scope/) "
        f"[the home page]({SITE}) <{SITE}verification/> [d]({SITE}latest/pt-BR/)"
    )
    assert _without_a_version(text) == ["scope/#use-of-results", "verification/"]


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_links_to_the_documentation_have_a_version(path: Path) -> None:
    assert _without_a_version(path.read_text(encoding="utf-8")) == []


def test_the_files_are_found() -> None:
    assert "README.md" in {p.name for p in FILES}
