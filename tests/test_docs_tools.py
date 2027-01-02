"""The pages of the server for AI assistants: its reference and the examples of its guide.

``mkdocs_tools.py`` puts the tools of ``rodlift-mcp``, with their descriptions, their
arguments and the statuses of their answers, in the place of one line of
``docs/api/mcp.md``. It reads them from ``rodlift._tools``, which is what the server
publishes, so the page cannot disagree with the server. The build itself writes the real
page (``uv run mkdocs build --strict``); these tests hold the parts, as
``tests/test_docs_commands.py`` does for the command-line program.

The guide (``docs/mcp.md`` and its translation) shows calls of a tool with what comes
back. A call is a file of the page whose name ends in ``call.json``: the name of the tool
and its arguments, as the protocol sends them. The file with the same beginning and
``answer.json`` is the answer of that call, and one with ``error.json`` is the result of
a call that is refused. These tests make each call and compare. Nothing here needs the
SDK of the protocol.
"""

from __future__ import annotations

import importlib.util
import json
import math
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from rodlift import mcp as server_module
from rodlift._cli import reference as commands
from rodlift._status import MEANINGS
from rodlift._tools import (
    _GAUGE,
    MOST_CARD_POINTS,
    MOST_CYCLES,
    MOST_POINTS,
    MOST_SECTIONS,
    MOST_VALUES,
    TOOLS,
    call,
    reference,
)
from rodlift.exceptions import InvalidInputError
from rodlift.rodpump import RodSection, RodString
from rodlift.rodpump.model import _LONGEST_TRAVEL
from test_docs_examples import _files

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "mkdocs_tools.py"
GUIDES = [ROOT / "docs" / name for name in ("mcp.md", "mcp.pt-BR.md")]
# A source distribution holds the tests without the documentation.
pytestmark = pytest.mark.skipif(not HOOK.is_file(), reason="no documentation")


@pytest.fixture(scope="module")
def tools() -> ModuleType:
    spec = importlib.util.spec_from_file_location("mkdocs_tools", HOOK)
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


# --------------------------------------------------------------------------- #
# The reference of the tools
# --------------------------------------------------------------------------- #
def test_the_page_has_the_line_and_the_site_has_the_page(tools: ModuleType) -> None:
    page = (ROOT / "docs" / tools.PAGE).read_text(encoding="utf-8")
    assert len(tools.MARKER.findall(page)) == 1
    assert "\n::: rodlift.mcp\n" in page
    site = (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    assert f"\n  - {HOOK.name}" in site
    assert f": {tools.PAGE}\n" in site
    assert not (ROOT / "docs" / tools.PAGE.replace(".md", ".pt-BR.md")).exists()


def test_the_line_is_alone_on_its_line(tools: ModuleType) -> None:
    line = "<!-- tools of rodlift -->"
    assert tools.MARKER.findall(f"text\n\n{line}\n") == [line]
    assert tools.MARKER.findall(f"text\n\n{line}  \nmore") == [f"{line}  "]
    assert tools.MARKER.findall(f"text {line}\n") == []
    assert tools.MARKER.findall(f"    {line}\n") == []
    assert tools.MARKER.findall("<!-- commands of rodlift -->\n") == []


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("the fluid: a part", "the fluid: a part"),
        ("one  line\n   of text", "one line of text"),
        ("a|b", "a\\|b"),
        ("gas_oil_ratio or *any*", "gas\\_oil\\_ratio or \\*any\\*"),
        ('{"value": 150, "unit": "psi"}', '\\{"value": 150, "unit": "psi"\\}'),
        ("`code` [key]", "\\`code\\` \\[key\\]"),
        ("a <b> c", "a &lt;b&gt; c"),
        ("back\\slash", "back\\\\slash"),
    ],
)
def test_a_text_of_a_tool_is_shown_to_the_letter(text: str, shown: str, tools: ModuleType) -> None:
    assert tools.plain(text) == shown


def test_the_reference_has_every_tool_with_its_arguments_and_its_statuses(
    tools: ModuleType,
) -> None:
    lines = tools.written().splitlines()
    described = reference()
    headings = [line for line in lines if line.startswith("#")]
    assert headings == [*(f"## `{name}`" for name in TOOLS), "## The size of a call"]
    for name, said in described.items():
        start = lines.index(f"## `{name}`")
        section = lines[start : lines.index(next(h for h in headings if lines.index(h) > start))]
        assert section[2] == f"**{tools.plain(said['title'])}.** What a model reads of the tool:"
        assert section[4] == "> " + tools.plain(said["description"])
        rows = [line for line in section if line.startswith("| `")]
        arguments = rows[: len(said["arguments"])]
        for row, argument in zip(arguments, said["arguments"], strict=True):
            cells = [cell.strip() for cell in re.split(r"(?<!\\)\|", row)[1:-1]]
            assert cells[:2] == [f"`{argument['name']}`", "yes" if argument["required"] else "no"]
            assert cells[2].startswith(tools.plain(argument["description"]))
            assert cells[2][0].isupper()
            assert cells[2].endswith(".")
            is_a_part = "of a [case](../case.md)." in cells[2]
            assert is_a_part == (argument["name"] in tools.PARTS)
        statuses = rows[len(said["arguments"]) :]
        assert statuses == [
            f"| `{status}` | {tools.plain(tools._sentence(MEANINGS[status]))} |"
            for status in TOOLS[name].statuses
        ]
        command = f"The answer is that of the command `rodlift {TOOLS[name].command}`"
        has_the_command = TOOLS[name].command in commands()
        assert sum(line.startswith(command) for line in section) == has_the_command
        assert ("The statuses that its answer may have:" in section) == (not has_the_command)
    assert lines[-1] == (
        "The arguments of one call hold 10,000 values at most: every number, text, list and "
        "object counts for one. The pipe of a well has 50 sections at most, and so does the "
        "rod string of a pump. A measured card has 2,000 points at most. A simulation of a rod "
        "pump runs 100 cycles at most, and the rod string of a simulation or of a diagnosis is "
        "one that a stress wave travels within a cycle of the pump. A profile, a curve, a card "
        "or a cycle of an answer has 100 points at most. A call beyond one of these is refused."
    )
    assert (MOST_VALUES, MOST_SECTIONS, MOST_CARD_POINTS) == (10_000, 50, 2_000)
    assert (MOST_CYCLES, MOST_POINTS, _LONGEST_TRAVEL) == (100, 100, 1.0)
    assert tools.PARTS == ("fluid", "well", "inflow", "rod_pump", "options")


_COMMANDS_OF_THE_GUIDE = re.compile(r"^\| `command` \| .*?: (?P<said>.*) \|$", re.MULTILINE)


@pytest.mark.parametrize("guide", GUIDES, ids=lambda path: path.name)
def test_the_guide_names_the_commands_that_the_program_has(guide: Path) -> None:
    """The row of the key ``command`` lists the tools whose command the program has."""
    said = _COMMANDS_OF_THE_GUIDE.search(guide.read_text(encoding="utf-8"))
    assert said is not None
    named = re.findall(r"`(\w+)`", said["said"].split(", and ")[0].split(", e ")[0])
    program = commands()
    has = [tool.command for tool in TOOLS.values() if tool.command in program]
    assert named == has


def test_the_page_names_the_command_of_every_tool(tools: ModuleType) -> None:
    """Since the commands of the rod pump (#384), the program has the command of each tool.

    The page of a tool without its command would say so, as those of the rod pump did
    before their commands came.
    """
    assert [tool.command for tool in TOOLS.values() if tool.command not in commands()] == []
    assert frozenset(commands()) == tools.COMMANDS
    written = tools.written()
    assert written.count("The answer is that of the command") == len(TOOLS)
    assert "The statuses that its answer may have:" not in written


def test_the_reference_has_no_list_and_no_line_of_its_own(tools: ModuleType) -> None:
    """The build compares the lists of a page with those of its Markdown."""
    written = tools.written()
    assert not re.search(r"^\s*(?:[-*+]|\d+[.)])\s", written, re.MULTILINE)
    assert tools.MARKER.search(written) is None
    assert written.count("```") % 2 == 0


def test_the_reference_goes_in_the_place_of_its_line(tools: ModuleType) -> None:
    page = "# Title\n\nSome text.\n\n<!-- tools of rodlift -->\n\nAfter.\n"
    built = tools.on_page_markdown(page, _page(tools.PAGE), None, None)
    assert built == page.replace("<!-- tools of rodlift -->", tools.written())
    assert built.startswith("# Title\n\nSome text.\n\n## `fluid_properties`\n")
    assert built.endswith("is refused.\n\nAfter.\n")
    other = "# Another page\n\nWithout the line.\n"
    assert tools.on_page_markdown(other, _page("mcp.md"), None, None) == other
    elsewhere = tools.on_page_markdown(page, _page("another.md"), None, None)
    assert elsewhere == built


@pytest.mark.parametrize("times", [0, 2])
def test_the_page_of_the_reference_has_the_line_once(times: int, tools: ModuleType) -> None:
    page = "# Title\n\n" + "<!-- tools of rodlift -->\n\n" * times
    with pytest.raises(ValueError, match=f"has the line of the tools {times} times"):
        tools.on_page_markdown(page, _page(tools.PAGE), None, None)


def test_the_reference_is_written_where_the_sdk_is_not_installed() -> None:
    """The environment that builds the documentation has rodlift and no SDK."""
    code = (
        "import importlib.util, sys\n"
        "sys.modules['mcp'] = None  # as where the SDK is not installed\n"
        f"spec = importlib.util.spec_from_file_location('mkdocs_tools', {str(HOOK)!r})\n"
        "module = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(module)\n"
        "print(module.written().splitlines()[0])\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert (done.returncode, done.stdout.strip(), done.stderr) == (0, "## `fluid_properties`", "")


def test_the_addresses_that_the_server_gives_are_those_of_the_project() -> None:
    """The guide that the command names at a terminal is a page of the documentation."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    site, _, page = server_module._GUIDE.partition("/latest/")
    assert site == server_module._SITE == project["urls"]["Documentation"]
    assert f"site_url: {site}/\n" in (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    assert page == "mcp/"
    assert GUIDES[0].name == "mcp.md"
    assert GUIDES[0].is_file()
    assert project["urls"]["Issues"] == server_module._ISSUES


# --------------------------------------------------------------------------- #
# The examples of the guide
# --------------------------------------------------------------------------- #
def same(shown: Any, computed: Any) -> bool:
    """Whether what a page shows is what was computed: a number to nine figures."""
    if isinstance(shown, dict) and isinstance(computed, dict):
        return list(shown) == list(computed) and all(
            same(shown[key], computed[key]) for key in shown
        )
    if isinstance(shown, list) and isinstance(computed, list):
        return len(shown) == len(computed) and all(map(same, shown, computed))
    if isinstance(shown, bool) or isinstance(computed, bool) or shown is None or computed is None:
        return shown is computed
    if isinstance(shown, int | float) and isinstance(computed, int | float):
        return math.isclose(shown, computed, rel_tol=1.0e-9, abs_tol=0.0)
    return bool(shown == computed)


def calls_of(guide: Path) -> dict[str, tuple[dict[str, Any], str, Any]]:
    """The calls of a page: what is called, and the kind and the content of what comes back."""
    files = {name: json.loads(block.source) for name, block in _files(guide).items()}
    found: dict[str, tuple[dict[str, Any], str, Any]] = {}
    for name, asked in files.items():
        if not name.endswith("call.json"):
            continue
        start = name.removesuffix("call.json")
        (kind,) = [kind for kind in ("answer", "error") if f"{start}{kind}.json" in files]
        found[name] = (asked, kind, files[f"{start}{kind}.json"])
    return found


@pytest.mark.stored_output
@pytest.mark.parametrize("guide", GUIDES, ids=lambda path: path.name)
def test_a_call_of_the_guide_gives_what_the_guide_shows(guide: Path) -> None:
    calls = calls_of(guide)
    assert list(calls) == [
        "call.json",
        "well-call.json",
        "pump-call.json",
        "cold-call.json",
        "wrong-call.json",
    ]
    kinds = []
    for name, (asked, kind, shown) in calls.items():
        assert list(asked) == ["name", "arguments"], name
        kinds.append(kind)
        if kind == "answer":
            assert same(shown, call(asked["name"], asked["arguments"])), name
            continue
        with pytest.raises(InvalidInputError) as refusal:
            call(asked["name"], asked["arguments"])
        text = {"type": "text", "text": str(refusal.value)}
        assert shown == {"isError": True, "content": [text]}, name
    assert kinds == ["answer", "answer", "answer", "answer", "error"]
    statuses = [shown["status"] for _, kind, shown in calls.values() if kind == "answer"]
    assert statuses == ["ok", "ok", "ok", "out_of_correlation_domain"]
    assert [asked["name"] for asked, _, _ in calls.values()] == [
        "fluid_properties",
        "operating_point",
        "rod_pump_operating_point",
        "fluid_properties",
        "fluid_properties",
    ]


def test_the_comparison_of_an_answer_is_to_nine_figures_and_of_everything_else_exact() -> None:
    assert same({"a": [1.0, {"b": None}], "c": "x"}, {"a": [1.0, {"b": None}], "c": "x"})
    assert same(12.233358803417365, 12.233358803417367)
    assert same(15, 15.0)
    assert not same(12.2333588, 12.2333589)
    assert not same({"a": 1.0, "b": 2.0}, {"b": 2.0, "a": 1.0})  # the keys in their order
    assert not same({"a": 1.0}, {"a": 1.0, "b": 2.0})
    assert not same([1.0], [1.0, 1.0])
    assert not same(None, 0.0)
    assert not same(True, 1)
    assert not same("MPa", "Pa")
    assert not same(0.0, 1.0e-300)


@pytest.mark.parametrize("guide", GUIDES, ids=lambda path: path.name)
def test_the_guide_lists_the_tools_of_the_server_and_its_bounds(guide: Path) -> None:
    text = guide.read_text(encoding="utf-8")
    assert re.findall(r"^\| `(\w+)` \| [A-Z]", text, re.MULTILINE)[: len(TOOLS)] == list(TOOLS)
    thousands = "," if guide.name == "mcp.md" else "."
    most = f"{MOST_VALUES:,}".replace(",", thousands)
    assert re.search(rf"\s{re.escape(most)}\s", text), most
    english = guide.name == "mcp.md"
    sections, points = ("sections", "points") if english else ("trechos", "pontos")
    assert f" {MOST_SECTIONS} {sections}" in text
    assert f" {MOST_POINTS} {points}" in text
    # The rod string of a pump, a measured card and the cycles of a simulation.
    of_the_rods = (
        f"the rod string of its pump {MOST_SECTIONS}" if english else f"{MOST_SECTIONS} seções"
    )
    assert " ".join(of_the_rods.split()) in " ".join(text.split())
    card = f"{MOST_CARD_POINTS:,}".replace(",", thousands)
    assert f" {card} {points}" in text
    whole = " ".join(text.split())
    runs, travels = (
        ("A simulation runs 100 cycles at most", "a stress wave travels within a cycle of the pump")
        if english
        else (
            "Uma simulação roda 100 ciclos no máximo",
            "uma onda de tensão percorre dentro de um ciclo da bomba",
        )
    )
    assert runs.replace("100", str(MOST_CYCLES)) in whole
    assert travels in whole
    # The longest rod string at the 8 strokes/min of the page, by the speed of a wave in steel.
    wave = RodString(
        (RodSection(length=1.0, diameter=0.02),), polished_rod_diameter=0.03
    ).sound_speed
    assert _LONGEST_TRAVEL * wave * 60.0 / 8.0 == pytest.approx(38_498.7, abs=0.1)
    assert f"{'a string of' if english else 'uma coluna de'} 38 km" in whole
    assert ", ".join(f"`{unit}`" for unit in _GAUGE[:-1]) + " " in text
    assert f"`{_GAUGE[-1]}`" in text


@pytest.mark.parametrize("guide", GUIDES, ids=lambda path: path.name)
def test_the_guide_gives_an_assistant_the_command_that_the_package_installs(guide: Path) -> None:
    """The command of the distribution ``rodlift-mcp``, which the extra ``mcp`` installs, by
    each of the ways of the guide: installed, from uv, from the program, in the bundle."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    server = ROOT / "packages" / "rodlift-mcp" / "pyproject.toml"
    distribution = tomllib.loads(server.read_text(encoding="utf-8"))["project"]
    assert distribution["scripts"]["rodlift-mcp"] == "rodlift.mcp:main"
    version = distribution["version"]
    assert project["optional-dependencies"]["mcp"] == [f"rodlift-mcp=={version}"]
    configuration = json.loads(_files(guide)["claude_desktop_config.json"].source)
    assert configuration == {"mcpServers": {"rodlift": {"command": "rodlift-mcp"}}}
    text = guide.read_text(encoding="utf-8")
    assert '\npip install "rodlift[mcp]"\nrodlift-mcp --version\n' in text
    assert "\nclaude mcp add rodlift -- rodlift-mcp\n" in text
    words = " ".join(text.split())
    english = guide.name == "mcp.md"
    for said in (
        "`pip install rodlift-mcp`",
        f"`uvx`, {'with the argument' if english else 'com o argumento'} `rodlift-mcp`.",
        "**`rodlift mcp`**",
        "`rodlift-X.Y.Z.mcpb`",
        "*Settings > Extensions > Advanced settings > Install Extension…*",
    ):
        assert said in words, said
    assert "--from" not in words  # the form of the extra alone, before rodlift-mcp


def test_the_guides_say_when_the_command_of_an_assistant_was_tried() -> None:
    """The day and the version of the assistant with which a command of the guide was
    tried, the same in both languages: a release updates them (CONTRIBUTING.md)."""
    said = [
        re.findall(
            r"(?:tried on|testado em) (\d{1,2}) (?:de )?\w+ (?:de )?(20\d\d) "
            r"(?:with|com o) (Claude \w+ \d+\.\d+\.\d+)",
            " ".join(guide.read_text(encoding="utf-8").split()),
        )
        for guide in GUIDES
    ]
    english, portuguese = said
    assert english
    assert english == portuguese
