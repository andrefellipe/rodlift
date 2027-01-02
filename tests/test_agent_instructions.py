"""The summaries of the contributing guide say what the guide says.

``AGENTS.md`` is a summary of ``CONTRIBUTING.md`` for a reader that follows it to the
letter. These tests fail when the summary stops matching the guide: a command that the
guide or the CI does not run, a link to a section that is gone, a file that is not there.
The checklist in the template of a pull request is a shorter one of the same list, and the
forms of an issue ask for what ``SUPPORT.md`` and the guide ask (#560).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / "AGENTS.md"
GUIDE = ROOT / "CONTRIBUTING.md"
# A source distribution holds the tests without the instructions of the repository.
pytestmark = pytest.mark.skipif(not AGENTS.is_file(), reason="not a checkout")


def _commands(page: Path) -> list[str]:
    """The ``uv`` commands of the first ``bash`` block of a page, without their comments."""
    block = re.search(r"```bash\n(.*?)```", page.read_text(encoding="utf-8"), re.DOTALL)
    assert block is not None, page
    lines = [line.partition("#")[0].strip() for line in block.group(1).splitlines()]
    return [line for line in lines if line.startswith("uv ")]


def _anchors(page: Path) -> set[str]:
    """The anchors that GitHub gives to the headings of a page."""
    prose = re.sub(r"```.*?```", "", page.read_text(encoding="utf-8"), flags=re.DOTALL)
    titles = re.findall(r"^#+ (.+)$", prose, re.MULTILINE)
    return {re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-") for title in titles}


def test_the_commands_are_those_of_the_guide() -> None:
    commands = _commands(AGENTS)
    assert commands == _commands(GUIDE)
    assert len(commands) == 6  # the environment and the five checks


def test_the_checks_are_those_of_the_ci() -> None:
    """A job that installs less than every development tool passes ``--no-sync``.

    Without it ``uv run`` installs the rest before it runs. The option changes what is
    installed and not what is run, so the command is the one of the guide. What a job
    writes after the command of the tests shares them out among processes, and in one job
    measures the coverage: the tests are the same ones, and
    ``tests/test_ci_configuration.py`` holds those options.
    """
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    ci = ci.replace("- run: uv run --no-sync ", "- run: uv run ")
    for command in _commands(AGENTS)[1:]:
        assert f"- run: {command}" in ci, command


def test_the_links_lead_to_sections_of_the_guide() -> None:
    links = re.findall(r"\(CONTRIBUTING\.md#([^)]+)\)", AGENTS.read_text(encoding="utf-8"))
    assert len(links) >= 8
    assert set(links) <= _anchors(GUIDE)
    own = re.findall(r"\(#([^)]+)\)", GUIDE.read_text(encoding="utf-8"))
    assert set(own) <= _anchors(GUIDE)


@pytest.mark.parametrize("page", ["AGENTS.md", "CLAUDE.md"])
def test_the_files_that_the_instructions_name_are_there(page: str) -> None:
    text = (ROOT / page).read_text(encoding="utf-8")
    named = re.findall(r"`([\w./-]+(?:/|\.md|\.json|\.py))`", text)
    assert named, page
    local = {".claude/settings.local.json", "CLAUDE.local.md"}  # one's own, ignored by git
    for name in set(named) - local:
        assert (ROOT / name).exists(), name
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert local <= set(ignored)


def test_claude_code_is_given_the_same_instructions() -> None:
    assert (ROOT / "CLAUDE.md").read_text(encoding="utf-8").splitlines()[0] == "@AGENTS.md"


MAINTAINER_ONLY = (
    "pull request",
    "`main`",
    "a tag",
    "release",
    "deployment",
    "settings of the repository",
    "credentials",
)


def test_what_only_a_maintainer_does_is_said_in_both() -> None:
    agents = AGENTS.read_text(encoding="utf-8")
    listed = agents.partition("An agent does not\n\n")[2].partition("\n\n")[0]
    assert len(re.findall(r"^- ", listed, re.MULTILINE)) == len(MAINTAINER_ONLY)
    guide = " ".join(GUIDE.read_text(encoding="utf-8").partition("## AI assistance")[2].split())
    sentence = guide.partition("Some actions are a maintainer's alone")[2].partition(".")[0]
    for words in MAINTAINER_ONLY:
        assert words in " ".join(listed.split()), words
        assert words in sentence, words


# --------------------------------------------------------------------------- #
# The files that a contributor fills in
# --------------------------------------------------------------------------- #
TEMPLATE = ROOT / ".github" / "pull_request_template.md"
FORMS = ROOT / ".github" / "ISSUE_TEMPLATE"


def test_the_checklist_of_a_pull_request_is_that_of_the_instructions() -> None:
    """It names the five checks, and every file that *Before a change is ready* names."""
    template = TEMPLATE.read_text(encoding="utf-8")
    checklist = template.partition("## Checklist\n")[2]
    for command in _commands(AGENTS)[1:]:
        assert f"`{command}`" in checklist, command
    agents = AGENTS.read_text(encoding="utf-8")
    before = agents.partition("## Before a change is ready\n")[2].partition("\n## ")[0]
    files = re.compile(r"`((?:tests|docs)/[\w./]+)[^`]*`")
    assert len(set(files.findall(before))) >= 7
    assert set(files.findall(checklist)) == set(files.findall(before))
    assert "`CHANGELOG.md`" in checklist


def test_the_template_of_a_pull_request_asks_what_the_guide_asks() -> None:
    template = TEMPLATE.read_text(encoding="utf-8")
    sections = ["What and why", "Sources", "Verification", "AI assistance", "Checklist"]
    assert re.findall(r"^## (.+)$", template, re.MULTILINE) == sections
    assert "Closes #" in template


def _form(name: str) -> dict[str, Any]:
    """A form of ``.github/ISSUE_TEMPLATE``, as GitHub reads it."""
    yaml = pytest.importorskip("yaml")
    read: dict[str, Any] = yaml.safe_load((FORMS / name).read_text(encoding="utf-8"))
    return read


def test_a_form_has_fields_with_names_of_their_own() -> None:
    forms = sorted(path.name for path in FORMS.glob("*.yml") if path.name != "config.yml")
    assert forms == ["bug_report.yml", "feature_request.yml"]
    for name in forms:
        form = _form(name)
        assert {"name", "description", "labels", "body"} == set(form), name
        fields = [field["id"] for field in form["body"]]
        assert len(fields) == len(set(fields)) >= 2, name
        for field in form["body"]:
            assert field["type"] in {"textarea", "input", "dropdown"}, name
            assert field["attributes"]["label"], name


def test_the_form_of_a_bug_asks_what_was_run() -> None:
    fields = {field["id"]: field for field in _form("bug_report.yml")["body"]}
    assert all(field["validations"]["required"] for field in fields.values())
    options = fields["ran"]["attributes"]["options"]
    assert [option.rpartition(" ")[2] for option in options] == ["Python", "rodlift", "rodlift-mcp"]
    # The line that gives the versions is the one of the page that says where to ask.
    support = (ROOT / "SUPPORT.md").read_text(encoding="utf-8")
    command = re.search(r"`(python -c .+?)`", support)
    assert command is not None
    assert command[1] in fields["version"]["attributes"]["description"]


def test_a_new_issue_offers_the_places_that_support_names() -> None:
    links = {link["name"]: link["url"] for link in _form("config.yml")["contact_links"]}
    assert set(links) == {"Question", "Security vulnerability", "Documentation"}
    support = (ROOT / "SUPPORT.md").read_text(encoding="utf-8")
    assert f"]({links['Question']})" in support
    security = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
    assert links["Security vulnerability"] in security
