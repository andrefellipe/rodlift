"""The reference of the command-line program, which is written when the documentation is built.

``mkdocs_commands.py`` puts the commands of ``rodlift``, with their arguments, their
examples and the exit statuses, in the place of one line of ``docs/api/cli.md``. It reads
them from the parser of the program (``rodlift._cli.reference``), so the page cannot
disagree with the program. The build itself writes the real page (``uv run mkdocs build
--strict``); these tests hold the parts: what the line is, the form of a command, what a
text of the parser becomes in a table, and that nothing of the program is left out.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from rodlift._cli import EXIT_STATUSES, reference

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "mkdocs_commands.py"
# A source distribution holds the tests without the documentation.
pytestmark = pytest.mark.skipif(not HOOK.is_file(), reason="no documentation")


@pytest.fixture(scope="module")
def commands() -> ModuleType:
    spec = importlib.util.spec_from_file_location("mkdocs_commands", HOOK)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        del sys.modules[spec.name]
    return module


def _page(uri: str) -> Any:
    return SimpleNamespace(file=SimpleNamespace(src_uri=uri))


def test_the_page_has_the_line_and_the_site_has_the_page(commands: ModuleType) -> None:
    page = (ROOT / "docs" / commands.PAGE).read_text(encoding="utf-8")
    assert len(commands.MARKER.findall(page)) == 1
    site = (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    assert f"\n  - {HOOK.name}" in site
    assert f": {commands.PAGE}\n" in site
    assert not (ROOT / "docs" / commands.PAGE.replace(".md", ".pt-BR.md")).exists()


def test_the_line_is_alone_on_its_line(commands: ModuleType) -> None:
    line = "<!-- commands of rodlift -->"
    assert commands.MARKER.findall(f"text\n\n{line}\n") == [line]
    assert commands.MARKER.findall(f"text\n\n{line}  \nmore") == [f"{line}  "]
    assert commands.MARKER.findall(f"text {line}\n") == []
    assert commands.MARKER.findall(f"    {line}\n") == []
    assert commands.MARKER.findall("<!-- commands -->\n") == []


def test_the_form_of_a_command_has_what_is_given_by_its_place_first(commands: ModuleType) -> None:
    arguments = [
        {"name": "--to", "value": "UNIT", "required": True},
        {"name": "FILE", "value": None, "required": True},
        {"name": "--json", "value": None, "required": False},
        {"name": "MORE", "value": None, "required": False},
        {"name": "--kind", "value": "KIND", "required": False},
    ]
    assert commands.usage("a command", arguments) == (
        "rodlift a command FILE [MORE] --to UNIT [--json] [--kind KIND]"
    )
    assert commands.usage("alone", []) == "rodlift alone"
    described = reference()
    assert commands.usage("fluid", described["fluid"]["arguments"]) == (
        "rodlift fluid CASE --pressure QUANTITY --temperature QUANTITY "
        "[--units UNITS] [--json] [--traceback]"
    )
    assert commands.usage("methods", described["methods"]["arguments"]).startswith(
        "rodlift methods [KIND] [METHOD] ["
    )


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("the case: a file", "the case: a file"),
        ("one  line\n   of text", "one line of text"),
        ("a|b", "a\\|b"),
        ("pressure_gradient or *any*", "pressure\\_gradient or \\*any\\*"),
        ("`code` [key] {x}", "\\`code\\` \\[key\\] \\{x\\}"),
        ("a <b> c", "a &lt;b&gt; c"),
        ("back\\slash", "back\\\\slash"),
        ('as in "150 bar", or - for the input', 'as in "150 bar", or - for the input'),
    ],
)
def test_a_text_of_the_parser_is_shown_to_the_letter(
    text: str, shown: str, commands: ModuleType
) -> None:
    assert commands.plain(text) == shown


def test_the_reference_has_every_command_with_its_arguments(commands: ModuleType) -> None:
    written = commands.written()
    lines = written.splitlines()
    described = reference()
    headings = [line for line in lines if line.startswith("#")]
    assert headings == [*(f"## `rodlift {name}`" for name in described), "## Exit statuses"]
    for name, command in described.items():
        start = lines.index(f"## `rodlift {name}`")
        section = lines[start : lines.index(next(h for h in headings if lines.index(h) > start))]
        assert section[2] == commands.plain(command["summary"])
        assert section[4:7] == ["```text", commands.usage(name, command["arguments"]), "```"]
        rows = [line for line in section if line.startswith("| `")]
        assert len(rows) == len(command["arguments"])
        for row, argument in zip(rows, command["arguments"], strict=True):
            cells = [cell.strip() for cell in re.split(r"(?<!\\)\|", row)[1:-1]]
            shown = argument["name"] + (f" {argument['value']}" if argument["value"] else "")
            assert cells[:2] == [f"`{shown}`", "yes" if argument["required"] else "no"]
            words = " ".join(argument["help"].split())
            assert cells[2].lower().rstrip(".") == commands.plain(words).lower().rstrip(".")
            assert cells[2][0].isupper()
            assert cells[2].endswith(".")
        assert section[-6:] == ["Example:", "", "```bash", command["example"], "```", ""]
    statuses = lines[lines.index("## Exit statuses") + 2 :]
    assert statuses[:2] == ["| Status | Meaning |", "|---|---|"]
    assert statuses[2:] == [
        f"| {status} | {commands.plain(meaning)} |" for status, meaning in EXIT_STATUSES.items()
    ]


def test_the_reference_has_no_list_and_no_line_of_its_own(commands: ModuleType) -> None:
    """The build compares the lists of a page with those of its Markdown."""
    written = commands.written()
    assert not re.search(r"^\s*(?:[-*+]|\d+[.)])\s", written, re.MULTILINE)
    assert commands.MARKER.search(written) is None
    assert written.count("```") % 2 == 0


def test_the_reference_goes_in_the_place_of_its_line(commands: ModuleType) -> None:
    page = "# Title\n\nSome text.\n\n<!-- commands of rodlift -->\n\nAfter.\n"
    built = commands.on_page_markdown(page, _page(commands.PAGE), None, None)
    assert built == page.replace("<!-- commands of rodlift -->", commands.written())
    assert built.startswith("# Title\n\nSome text.\n\n## `rodlift fluid`\n")
    assert built.endswith("|\n\nAfter.\n")
    other = "# Another page\n\nWithout the line.\n"
    assert commands.on_page_markdown(other, _page("cli.md"), None, None) == other
    elsewhere = commands.on_page_markdown(page, _page("another.md"), None, None)
    assert elsewhere == built


@pytest.mark.parametrize("times", [0, 2])
def test_the_page_of_the_reference_has_the_line_once(times: int, commands: ModuleType) -> None:
    page = "# Title\n\n" + "<!-- commands of rodlift -->\n\n" * times
    with pytest.raises(ValueError, match=f"has the line of the commands {times} times"):
        commands.on_page_markdown(page, _page(commands.PAGE), None, None)
