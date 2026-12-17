"""The files that carry the version say the same thing.

The version is defined in ``pyproject.toml``. A release pull request also changes
``CITATION.cff``, ``uv.lock`` (checked by every ``--locked`` job of CI) and
``CHANGELOG.md``; the release workflow refuses a tag that does not match them. The guides
of the command-line program and of the server for AI assistants show the JSON of an
answer, which begins with the version. These tests catch a file left behind when the pull
request is opened, not when the release is published.

They also hold what the package installs beside the library: its commands, and the SDK
of the Model Context Protocol, which the extra ``mcp`` and the environment of the tests
ask for in the same words.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
CITATION = ROOT / "CITATION.cff"
CHANGELOG = ROOT / "CHANGELOG.md"
GUIDES = [ROOT / "docs" / name for name in ("cli.md", "cli.pt-BR.md", "mcp.md", "mcp.pt-BR.md")]
# A source distribution holds the tests without these files.
pytestmark = pytest.mark.skipif(
    not (CITATION.exists() and (ROOT / "uv.lock").exists()), reason="not a checkout"
)


def _pyproject() -> dict[str, Any]:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def _version() -> str:
    return str(_pyproject()["project"]["version"])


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


@pytest.mark.parametrize("guide", GUIDES, ids=lambda path: path.name)
def test_a_guide_that_shows_the_json_of_an_answer_shows_the_package_version(guide: Path) -> None:
    """The JSON that the guide shows is what this version writes: ``"rodlift": "X.Y.Z"``."""
    shown = re.findall(r'^\s*"rodlift": "([^"]+)",$', guide.read_text(encoding="utf-8"), re.M)
    assert shown, f"{guide.name} shows no JSON of an answer"
    assert set(shown) == {_version()}, f"set the version in the JSON that {guide.name} shows"


def test_the_package_installs_its_two_commands() -> None:
    assert _pyproject()["project"]["scripts"] == {
        "rodlift": "rodlift._cli:main",
        "rodlift-mcp": "rodlift.mcp:main",
    }


def test_the_tests_install_the_sdk_that_the_extra_of_the_server_installs() -> None:
    """One requirement, written twice: an extra cannot be named in a dependency group.

    Every job of CI that runs the tests installs the group ``test``, and so none of them
    skips the tests of the server. The job with the lowest versions then runs them with
    the oldest SDK that the extra allows.
    """
    project = _pyproject()
    extras = project["project"]["optional-dependencies"]
    assert list(extras) == ["mcp"]
    (requirement,) = extras["mcp"]
    assert re.fullmatch(r"mcp>=2\.\d+,<3", requirement)
    assert requirement in project["dependency-groups"]["test"]
    (needed,) = project["project"]["dependencies"]  # the library alone needs NumPy
    assert needed.startswith("numpy>=")
