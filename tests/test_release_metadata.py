"""The files that carry the version say the same thing.

The version is defined in ``pyproject.toml``. A release pull request also changes
``CITATION.cff``, ``uv.lock`` (checked by every ``--locked`` job of CI) and
``CHANGELOG.md``; the release workflow refuses a tag that does not match them. These
tests catch a file left behind when the pull request is opened, not when the release is
published.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CITATION = ROOT / "CITATION.cff"
CHANGELOG = ROOT / "CHANGELOG.md"
# A source distribution holds the tests without these files.
pytestmark = pytest.mark.skipif(
    not (CITATION.exists() and (ROOT / "uv.lock").exists()), reason="not a checkout"
)


def _version() -> str:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    return str(project["version"])


def test_citation_file_has_the_package_version() -> None:
    text = CITATION.read_text(encoding="utf-8")
    assert re.findall(r"^version: (.+)$", text, re.MULTILINE) == [_version()]
    assert re.search(r'^date-released: "\d{4}-\d{2}-\d{2}"$', text, re.MULTILINE)


def test_lock_file_has_the_package_version() -> None:
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    (package,) = [p for p in lock["package"] if p["name"] == "rodlift"]
    assert package["version"] == _version()


def test_changelog_has_a_dated_section_and_a_link_for_the_version() -> None:
    """The released version is in the changelog, below the section of unreleased changes."""
    text = CHANGELOG.read_text(encoding="utf-8")
    version = re.escape(_version())
    headings = re.findall(r"^## \[([^\]]+)\]", text, re.MULTILINE)
    assert headings[0] == "Unreleased" or headings[0] == _version()
    assert re.search(rf"^## \[{version}\] - \d{{4}}-\d{{2}}-\d{{2}}$", text, re.MULTILINE)
    assert re.search(rf"^\[{version}\]: https://", text, re.MULTILINE)
    assert re.search(r"^\[Unreleased\]: https://.+\.\.\.HEAD$", text, re.MULTILINE)
