"""Run the examples of the README, of the documentation and of the skill for coding agents.

Every fenced ``python`` block of a page (including blocks indented inside admonitions)
runs in order in one namespace, so later blocks reuse earlier variables. A block preceded
by a ``<!-- skip-test -->`` line is not run. A line whose comment gives an approximate
value, such as ``op.rate / units.M3_PER_DAY  # m³/d (about 37.5)``, is evaluated after
its block and compared with the value to half a unit in its last digit (a trailing ``%``
means the expression is a fraction; ``3.01e6`` is held to half a unit of its last digit,
5,000). A comment that says ``(about`` in another form fails the test, so that no number
goes unchecked without a word. A ``text`` block after the line "which prints" is what the
block before it prints, to the character. None of the examples needs network access.

A block of TOML or of JSON that has a title, as in ```` ```toml title="well.toml" ````, is
a file of the page: the examples of the page run in a new folder that holds it under that
name, so that they read it as a reader would.

A ``console`` block is a session at a terminal with the command-line program. Each line
that begins with ``$ rodlift`` is run, in the process of the tests, in the folder that
holds the files of the page, and the lines after it are what the command writes: its
standard output and then its standard error, as a terminal shows them. They are compared
word by word. A number may differ by one unit of its last digit, or of its sixth figure
where it shows more, because the last figure of a table changes with the platform (the
allowance is one and a half units, and fifteen parts in a million of the number at most).
A line that is ``...`` stands for any lines. Five
forms of a command line are read, and any other fails the test, so that no command goes
unchecked without a word:

- ``$ rodlift ARGUMENTS``;
- the same with ``< FILE`` at its end, for a file of the page on the standard input;
- the same with ``| python -m json.tool`` at its end, which writes the JSON of the
  command on several lines;
- ``$ echo $?``, which writes the exit status of the command before it;
- ``$ head -n COUNT FILE``, which writes the first lines of a file that a command before
  it wrote in the folder: values between commas, with every digit. They are compared
  field by field, a number to nine figures, as an answer of the guide of the server is
  (``tests/test_docs_tools.py``), because its last digits change with the platform.

The examples of a page of ``NEEDS`` import a package that rodlift does not require, and
are skipped where it is not installed. The job ``crosscheck`` of the CI has pandas, and
every job that runs the tests has Matplotlib, which the group of the tests names.

A translated page (``page.pt-BR.md``) is not run again: its code must be the code of the
English page, with only the comments translated and every number in them kept, and so
must its files. Its sessions at a terminal are those of the English page, to the letter.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import math
import re
import shlex
import sys
import textwrap
import warnings
from dataclasses import dataclass
from pathlib import Path
from unittest import mock

import pytest

from rodlift._cli import EXIT_STATUSES, main

ROOT = Path(__file__).resolve().parents[1]
TRANSLATIONS = sorted((ROOT / "docs").rglob("*.pt-BR.md"))
PAGES = [
    ROOT / "README.md",
    *sorted(p for p in (ROOT / "docs").rglob("*.md") if p not in TRANSLATIONS),
    *sorted((ROOT / "skills").rglob("*.md")),
]
# Pages with rod-pump simulations.
SLOW_PAGES = {
    "docs/case.md",
    "docs/getting-started.md",
    "docs/rod-pump-simulation.md",
    "docs/well-design.md",
    "skills/rodlift/references/python.md",
}
# Pages whose examples import a package that rodlift does not require.
NEEDS = {
    "docs/getting-started.md": "matplotlib",  # its last step draws with rodlift.plot
    "docs/mcp.md": "mcp",
    "docs/tables.md": "pandas",
}
# A source distribution holds the tests without the documentation.
pytestmark = pytest.mark.skipif(not (ROOT / "docs").is_dir(), reason="no docs folder")

_FENCE = re.compile(r"^(?P<indent>[ \t]*)```python[ \t]*$")
_FILE = re.compile(r'^(?P<indent>[ \t]*)```(?:toml|json)[ \t]+title="(?P<name>[\w.-]+)"[ \t]*$')
_SKIP = "<!-- skip-test -->"
_COMMENT = re.compile(r"\s*#(?P<text>.*)$")
_NUMBER = re.compile(r"\d[\d.,_]*")
_HEADING = re.compile(r"^#+(?= )", re.MULTILINE)
_ABOUT = re.compile(
    r"^(?P<expr>[^#]+?)\s*#.*\(about "
    r"(?P<value>[-+]?\d+(?:\.(?P<dec>\d+))?(?:e(?P<exp>[-+]?\d+))?)\s*(?P<pct>%)?\)"
)
_PRINTS = "which prints"
_CONSOLE = re.compile(r"^(?P<indent>[ \t]*)```console[ \t]*$")
_PROMPT = "$ "
_STATUS = "echo $?"
_FORMATTED = " | python -m json.tool"
_FROM_A_FILE = re.compile(r" < (?P<name>[\w.-]+)$")
_FIRST_LINES = re.compile(r"head -n (?P<count>[1-9]\d*) (?P<name>[\w.-]+)")
_ANY_LINES = "..."
_SHOWN_NUMBER = re.compile(
    r"(?P<number>[-+]?\d+(?:\.(?P<decimals>\d+))?(?:[eE](?P<exponent>[-+]?\d+))?),?"
)


@dataclass(frozen=True)
class Block:
    line: int  # 1-based line of the opening fence
    source: str
    output: str | None = None  # the text block after "which prints", if there is one


def _output_after(lines: list[str], end: int, indent: str) -> str | None:
    """The body of a ``text`` block that follows the line "which prints" after ``end``."""
    rest = [(i, s) for i, s in enumerate(lines) if i > end and s.strip()]
    if len(rest) < 2 or rest[0][1].strip() != _PRINTS or rest[1][1] != f"{indent}```text":
        return None
    body: list[str] = []
    for s in lines[rest[1][0] + 1 :]:
        if s.strip() == "```":
            return textwrap.dedent("\n".join(body))
        body.append(s)
    raise AssertionError(f"the text block after line {end + 1} is not closed")


def _blocks(path: Path) -> list[Block]:
    lines = path.read_text(encoding="utf-8").splitlines()
    blocks: list[Block] = []
    i = 0
    while i < len(lines):
        m = _FENCE.match(lines[i])
        if not m:
            i += 1
            continue
        start, indent = i, m["indent"]
        i += 1
        body: list[str] = []
        while i < len(lines) and lines[i].strip() != "```":
            body.append(lines[i])
            i += 1
        previous = next((s.strip() for s in reversed(lines[:start]) if s.strip()), "")
        if previous != _SKIP:
            source = textwrap.dedent("\n".join(body))
            assert all(not s or s.startswith(indent) for s in body), f"{path}:{start + 1}"
            blocks.append(Block(start + 1, source, _output_after(lines, i, indent)))
        i += 1
    return blocks


def _files(path: Path) -> dict[str, Block]:
    """The files of a page: its blocks of TOML or of JSON that have a title, by that name."""
    lines = path.read_text(encoding="utf-8").splitlines()
    files: dict[str, Block] = {}
    for start, line in enumerate(lines):
        m = _FILE.match(line)
        if not m:
            continue
        end = next((i for i in range(start + 1, len(lines)) if lines[i].strip() == "```"), None)
        assert end is not None, f"{path}:{start + 1}: the block is not closed"
        body = lines[start + 1 : end]
        assert all(not s or s.startswith(m["indent"]) for s in body), f"{path}:{start + 1}"
        assert m["name"] not in files, f"{path}:{start + 1}: a second file {m['name']}"
        files[m["name"]] = Block(start + 1, textwrap.dedent("\n".join(body)) + "\n")
    return files


@dataclass(frozen=True)
class Command:
    """One command of a session at a terminal, with what the page says that it writes."""

    line: int  # 1-based line of the command
    text: str  # the command as the page has it, after the prompt
    arguments: tuple[str, ...] | None  # of rodlift; None for a command that is not of rodlift
    stdin: str | None  # the file of the page that the command reads from its standard input
    formatted: bool  # whether the JSON of the command goes through python -m json.tool
    output: tuple[str, ...]
    first_lines: tuple[int, str] | None = None  # of head: how many lines, and of which file


def _command(line: int, text: str, output: list[str], where: str) -> Command:
    if text == _STATUS:
        return Command(line, text, None, None, False, tuple(output))
    head = _FIRST_LINES.fullmatch(text)
    if head:
        first_lines = (int(head["count"]), head["name"])
        return Command(line, text, None, None, False, tuple(output), first_lines)
    rest = text.removesuffix(_FORMATTED)
    from_a_file = _FROM_A_FILE.search(rest)
    if from_a_file:
        rest = rest[: from_a_file.start()]
    words = shlex.split(rest)
    assert words[:1] == ["rodlift"], f"{where}: the test cannot run {text!r}"
    assert not {"|", "<", ">", "&&", ";"} & set(words), f"{where}: the test cannot run {text!r}"
    return Command(
        line,
        text,
        tuple(words[1:]),
        from_a_file["name"] if from_a_file else None,
        text.endswith(_FORMATTED),
        tuple(output),
    )


def _commands(path: Path) -> list[Command]:
    """The commands of the ``console`` blocks of a page, each with the lines after it."""
    lines = path.read_text(encoding="utf-8").splitlines()
    commands: list[Command] = []
    i = 0
    while i < len(lines):
        m = _CONSOLE.match(lines[i])
        i += 1
        if not m:
            continue
        indent = m["indent"]
        body: list[str] = []
        start = i
        while i < len(lines) and lines[i].strip() != "```":
            body.append(lines[i])
            i += 1
        assert i < len(lines), f"{path}:{start}: the block is not closed"
        assert all(not s or s.startswith(indent) for s in body), f"{path}:{start}"
        body = [s[len(indent) :] for s in body]
        assert body, f"{path}:{start}: the block is empty"
        assert body[0].startswith(_PROMPT), f"{path}:{start + 1}: a session begins with a command"
        starts = [n for n, s in enumerate(body) if s.startswith(_PROMPT)]
        for n, end in zip(starts, [*starts[1:], len(body)], strict=True):
            where = f"{path.name}:{start + n + 1}"
            text = body[n].removeprefix(_PROMPT)
            commands.append(_command(start + n + 1, text, body[n + 1 : end], where))
    return commands


def _allowed(shown: re.Match[str]) -> float:
    """How far a number may be from the one that the page shows."""
    unit = 10.0 ** (int(shown["exponent"] or 0) - len(shown["decimals"] or ""))
    return float(min(1.5 * unit, 1.5e-5 * abs(float(shown["number"]))))


def _same_line(expected: str, actual: str) -> bool:
    """Whether a line is the one of the page, with its numbers as near as :func:`_allowed`."""
    if expected == actual:
        return True
    ours, theirs = expected.split(), actual.split()
    indent = len(expected) - len(expected.lstrip())
    if len(ours) != len(theirs) or indent != len(actual) - len(actual.lstrip()):
        return False
    for mine, other in zip(ours, theirs, strict=True):
        if mine == other:
            continue
        shown, written = _SHOWN_NUMBER.fullmatch(mine), _SHOWN_NUMBER.fullmatch(other)
        if shown is None or written is None or mine.endswith(",") != other.endswith(","):
            return False
        if abs(float(shown["number"]) - float(written["number"])) > _allowed(shown):
            return False
    return True


def _same_output(expected: tuple[str, ...], actual: list[str]) -> bool:
    """Whether the lines are those of the page, where ``...`` stands for any lines."""
    if _ANY_LINES not in expected:
        return len(expected) == len(actual) and all(map(_same_line, expected, actual))
    cut = expected.index(_ANY_LINES)
    head, rest = expected[:cut], expected[cut + 1 :]
    if len(actual) < len(head) or not all(map(_same_line, head, actual)):
        return False
    return any(_same_output(rest, actual[n:]) for n in range(len(head), len(actual) + 1))


def _same_fields(expected: str, actual: str) -> bool:
    """Whether a line of values between commas is the one of the page, a number to nine figures."""
    ours, theirs = expected.split(","), actual.split(",")
    if len(ours) != len(theirs):
        return False
    for mine, other in zip(ours, theirs, strict=True):
        if mine == other:
            continue
        if _SHOWN_NUMBER.fullmatch(mine) is None or _SHOWN_NUMBER.fullmatch(other) is None:
            return False
        if not math.isclose(float(mine), float(other), rel_tol=1.0e-9, abs_tol=0.0):
            return False
    return True


def _written(command: Command, folder: Path) -> tuple[int, list[str]]:
    """The exit status of a command of rodlift and the lines that it writes."""
    assert command.arguments is not None
    stdin = (folder / command.stdin).read_text(encoding="utf-8") if command.stdin else ""
    out, err = io.StringIO(), io.StringIO()
    with (
        contextlib.redirect_stdout(out),
        contextlib.redirect_stderr(err),
        mock.patch.object(sys, "stdin", io.StringIO(stdin)),
    ):
        status = main(command.arguments)
    text = out.getvalue()
    if command.formatted:  # what python -m json.tool writes
        text = json.dumps(json.loads(text), indent=4) + "\n"
    return status, (text + err.getvalue()).splitlines()


def _pages() -> list[object]:
    params: list[object] = []
    for page in PAGES:
        if not _blocks(page):
            continue
        name = page.relative_to(ROOT).as_posix()
        marks = [pytest.mark.slow] if name in SLOW_PAGES else []
        if name in NEEDS and importlib.util.find_spec(NEEDS[name]) is None:
            marks.append(pytest.mark.skip(reason=f"the examples need {NEEDS[name]}"))
        params.append(pytest.param(page, id=name, marks=marks))
    return params


@pytest.mark.stored_output
@pytest.mark.parametrize("page", _pages())
def test_page_examples_run(page: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    files = _files(page)
    for name, file in files.items():
        (tmp_path / name).write_text(file.source, encoding="utf-8")
    if files:
        monkeypatch.chdir(tmp_path)
    namespace: dict[str, object] = {"__name__": "__docs__"}
    with warnings.catch_warnings():  # examples may change the warning filters
        for block in _blocks(page):
            where = f"{page.relative_to(ROOT)}:{block.line}"
            code = compile(block.source, where, "exec")
            printed = io.StringIO()
            with contextlib.redirect_stdout(printed):
                exec(code, namespace)
            if block.output is not None:
                assert printed.getvalue().rstrip("\n") == block.output, f"{where}: {_PRINTS}"
            for line in block.source.splitlines():
                m = _ABOUT.match(line)
                if m is None:
                    assert "(about" not in line, f"{where}: the test cannot read {line.strip()}"
                    continue
                value = float(m["value"])
                half_unit = 0.5 * 10.0 ** (int(m["exp"] or 0) - len(m["dec"] or ""))
                actual = eval(m["expr"], namespace)
                if m["pct"]:
                    actual *= 100.0
                assert actual == pytest.approx(value, abs=half_unit), f"{where}: {line.strip()}"


def _sessions() -> list[object]:
    return [
        pytest.param(page, id=page.relative_to(ROOT).as_posix())
        for page in PAGES
        if _commands(page)
    ]


def _run_sessions(page: Path, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run the sessions of a page in ``folder``, which gets the files of the page."""
    for name, file in _files(page).items():
        (folder / name).write_text(file.source, encoding="utf-8")
    monkeypatch.chdir(folder)
    monkeypatch.setenv("PYTHON_COLORS", "0")  # the help of argparse as plain text
    shown = page.relative_to(ROOT) if page.is_relative_to(ROOT) else page.name
    status: int | None = None
    for command in _commands(page):
        where = f"{shown}:{command.line}"
        if command.first_lines is not None:
            count, name = command.first_lines
            assert (folder / name).is_file(), f"{where}: no command before this one wrote {name}"
            first = (folder / name).read_text(encoding="utf-8").splitlines()[:count]
            assert len(command.output) == len(first), f"{where}: the file has\n" + "\n".join(first)
            assert all(map(_same_fields, command.output, first)), (
                f"{where}: the file has\n" + "\n".join(first)
            )
            status = 0  # that of head, as a terminal has it
            continue
        if command.arguments is None:
            assert status is not None, f"{where}: no command before this one"
            assert command.output == (str(status),), f"{where}: the exit status is {status}"
            continue
        status, actual = _written(command, folder)
        assert _same_output(command.output, actual), (
            f"{where}: {command.text} writes\n" + "\n".join(actual)
        )


@pytest.mark.stored_output
@pytest.mark.parametrize("page", _sessions())
def test_page_commands_run(page: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _run_sessions(page, tmp_path, monkeypatch)


def test_examples_are_found() -> None:
    blocks = {p.relative_to(ROOT).as_posix(): _blocks(p) for p in PAGES}
    assert len(blocks["README.md"]) >= 3
    # The README shows the rod pump, which its first line names first, and not the fluid alone.
    assert any("simulate(" in b.source for b in blocks["README.md"])
    assert len(blocks["docs/getting-started.md"]) >= 10
    checked = [
        line
        for page in blocks.values()
        for b in page
        for line in b.source.splitlines()
        if _ABOUT.match(line)
    ]
    assert len(checked) >= 3
    outputs = [b.output for page in blocks.values() for b in page if b.output is not None]
    assert any("179.5 bbl/d" in output for output in outputs)  # the table of well-design
    commands = _commands(ROOT / "docs/cli.md")
    assert len(commands) >= 12
    assert sum(command.arguments is None for command in commands) >= 2
    assert any(command.formatted for command in commands)
    assert any(command.stdin for command in commands)
    assert any(_ANY_LINES in command.output for command in commands)
    assert any(command.first_lines for command in commands)


@pytest.mark.parametrize("language", ["", ".pt-BR"])
def test_the_guide_of_the_command_line_has_the_well_of_the_page_on_a_case(language: str) -> None:
    """One well in the two pages: a number of one is a number of the other."""
    assert _files(ROOT / f"docs/cli{language}.md")["well.toml"].source == (
        _files(ROOT / f"docs/case{language}.md")["well.toml"].source
    )


_STATUS_ROW = re.compile(r"^\| (?P<status>\d) \| (?P<meaning>.+) \|$", re.MULTILINE)


def test_the_guide_of_the_command_line_has_the_exit_statuses_of_the_program() -> None:
    """The table of the guide has the words of the program, which its reference page has too."""
    rows = _STATUS_ROW.findall((ROOT / "docs/cli.md").read_text(encoding="utf-8"))
    said = {int(status): re.sub(r'`"?([^`"]*)"?`', r"\1", meaning) for status, meaning in rows}
    assert said == dict(EXIT_STATUSES)
    translated = _STATUS_ROW.findall((ROOT / "docs/cli.pt-BR.md").read_text(encoding="utf-8"))
    assert [int(status) for status, _ in translated] == list(EXIT_STATUSES)


def test_a_console_block_is_a_session_at_a_terminal(tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    page.write_text(
        "\n".join(
            [
                "# A page",
                "",
                "```console",
                '$ rodlift convert "2500 psi" --to MPa',
                "17.23689323 MPa",
                "$ echo $?",
                "0",
                "```",
                "",
                "- In a list:",
                "",
                "    ```console",
                "    $ rodlift case check - < well.json",
                "    valid: the case has no part",
                '    $ rodlift convert "1 in" --to mm --json | python -m json.tool',
                "    {",
                "    ...",
                "    }",
                "    ```",
                "",
                "```bash",
                "$ not a session",
                "```",
            ]
        ),
        encoding="utf-8",
    )
    commands = _commands(page)
    assert [command.line for command in commands] == [4, 6, 13, 15]
    assert commands[0] == Command(
        4,
        'rodlift convert "2500 psi" --to MPa',
        ("convert", "2500 psi", "--to", "MPa"),
        None,
        False,
        ("17.23689323 MPa",),
    )
    assert commands[1] == Command(6, "echo $?", None, None, False, ("0",))
    assert (commands[2].arguments, commands[2].stdin) == (("case", "check", "-"), "well.json")
    assert (commands[3].formatted, commands[3].output) == (True, ("{", "...", "}"))
    (tmp_path / "well.json").write_text('{"format_version": 1}', encoding="utf-8")
    assert _written(commands[0], tmp_path) == (0, ["17.23689323 MPa"])
    assert _written(commands[2], tmp_path) == (0, ["valid: the case has no part"])
    status, lines = _written(commands[3], tmp_path)
    assert (status, lines[0], lines[1], lines[-1]) == (
        0,
        "{",
        '    "rodlift": ' + lines[1][15:],
        "}",
    )
    assert _same_output(commands[3].output, lines)
    for text in (
        "$ pip install rodlift",
        "$ rodlift methods | head -1",
        "$ rodlift case schema > schema.json",
        "$ rodlift methods && echo done",
    ):
        page.write_text(f"```console\n{text}\n```\n", encoding="utf-8")
        with pytest.raises(AssertionError, match="the test cannot run"):
            _commands(page)
    page.write_text("```console\noutput first\n```\n", encoding="utf-8")
    with pytest.raises(AssertionError, match="a session begins with a command"):
        _commands(page)
    page.write_text("```console\n$ rodlift methods\n", encoding="utf-8")
    with pytest.raises(AssertionError, match="the block is not closed"):
        _commands(page)


def test_a_session_shows_the_first_lines_of_a_file_that_a_command_wrote(tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    page.write_text(
        "```console\n$ head -n 2 profile.csv\ndistance (m),regime\n0.0,slug\n```\n",
        encoding="utf-8",
    )
    assert _commands(page) == [
        Command(
            2,
            "head -n 2 profile.csv",
            None,
            None,
            False,
            ("distance (m),regime", "0.0,slug"),
            (2, "profile.csv"),
        )
    ]
    for text in (
        "$ head profile.csv",
        "$ head -n 0 profile.csv",
        "$ head -2 profile.csv",
        "$ head -n 2 ../profile.csv",
        "$ head -n 2 profile.csv curves.csv",
        "$ cat profile.csv",
    ):
        page.write_text(f"```console\n{text}\n```\n", encoding="utf-8")
        with pytest.raises(AssertionError, match="the test cannot run"):
            _commands(page)


#: A page whose session writes the inflow curve of a reservoir to a file and shows the
#: first lines of the file, as the guide of the command line does with a profile.
_A_CURVE_IN_A_FILE = """\
```toml title="well.toml"
format_version = 1

[inflow]
type = "LinearIPR"
reservoir_pressure = "20 MPa"
productivity_index = "0.003 m3/d/kPa"
```

```console
$ rodlift inflow well.toml --curve-points 3 --curve-csv curve.csv
...
$ head -n 3 curve.csv
pressure (Pa),rate (m3/s)
20000000.0,0.0
10000000.0,0.0003472222222222222
```
"""


@pytest.mark.parametrize(
    ("shown", "right"),
    [
        ("10000000.0,0.0003472222222222222", True),
        ("10000000.0,0.0003472222222222219", True),  # in its last digits, as another platform
        ("10000000.0,0.00034722223", False),  # in its eighth figure
        ("10000000.0,0.0003472222222222222,", False),  # with a field more
        (None, False),  # a line less
    ],
)
def test_a_session_fails_where_the_file_has_other_first_lines(
    shown: str | None, right: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    last = "10000000.0,0.0003472222222222222\n"
    assert _A_CURVE_IN_A_FILE.count(last) == 1
    page = tmp_path / "page.md"
    if shown is None:
        text = _A_CURVE_IN_A_FILE.replace(last, "")
    else:
        text = _A_CURVE_IN_A_FILE.replace(last, shown + "\n")
    page.write_text(text, encoding="utf-8")
    folder = tmp_path / "run"
    folder.mkdir()
    if right:
        _run_sessions(page, folder, monkeypatch)
    else:
        with pytest.raises(AssertionError) as failed:
            _run_sessions(page, folder, monkeypatch)
        said = str(failed.value)
        assert said.startswith("page.md:13: the file has\n"), said
        assert "pressure (Pa),rate (m3/s)" in said
    assert (
        (folder / "curve.csv")
        .read_text(encoding="utf-8")
        .endswith(last + "0.0,0.0006944444444444444\n")
    )


@pytest.mark.parametrize(
    ("expected", "actual", "same"),
    [
        ("distance (m),pressure (MPa),regime", "distance (m),pressure (MPa),regime", True),
        ("distance (m),pressure (MPa),regime", "distance (m),pressure (Pa),regime", False),
        ("0.0,8.105740185095604,slug", "0.0,8.105740185095604,slug", True),
        ("0.0,8.105740185095604,slug", "0.0,8.105740185095611,slug", True),  # on another platform
        ("0.0,8.105740185095604,slug", "0.0,8.105740191,slug", True),  # the ninth figure
        ("0.0,8.105740185095604,slug", "0.0,8.10574027,slug", False),  # the eighth
        ("0.0,8.105740185095604,slug", "0.0,8.105740185095604,liquid", False),
        ("0.0,8.105740185095604,slug", "0.0,8.105740185095604", False),
        ("1500.0,250.0,,", "1500.0,250.0,,", True),
        ("1500.0,250.0,,", "1500.0,250.0,", False),  # a field less
        ("1500.0,250.0,,", "1500.0,250.0,0.5,", False),  # a value where the page has none
        ("0.0,1.0", "1e-300,1.0", False),  # no number is near zero but zero
    ],
)
def test_a_line_of_a_file_is_compared_field_by_field(
    expected: str, actual: str, same: bool
) -> None:
    assert _same_fields(expected, actual) is same


@pytest.mark.parametrize(
    ("expected", "actual", "same"),
    [
        ("  bo  1.18327", "  bo  1.18327", True),
        ("  bo  1.18327", "  bo  1.18328", True),  # the last digit, on another platform
        ("  bo  1.18327", "  bo  1.18329", False),
        ("  bo  1.18327", "  bo  1.1833", False),
        ("  rs  60 m3/m3", "  rs  60.0001 m3/m3", True),  # six figures, of which the page shows two
        ("  rs  60 m3/m3", "  rs  60.01 m3/m3", False),
        ("definitions  81", "definitions  82", False),
        ("  rw  0 m3/m3", "  rw  1e-12 m3/m3", False),
        ("  bo  1.18327", "   bo  1.18327", False),
        ("  bo  1.18327", "  bo  1.18327 1", False),
        ("  pressure  1.5e+07 Pa", "  pressure  1.5e+07 Pa", True),
        ("  pressure  1.22334e+07 Pa", "  pressure  1.22335e+07 Pa", True),
        ("  pressure  1.22334e+07 Pa", "  pressure  1.22434e+07 Pa", False),
        ("  pressure  1.22334e+07 Pa", "  pressure  1.22334e+07 psi", False),
        ('    "value": 17.236893232920902,', '    "value": 17.236893232920903,', True),
        ('    "value": 17.236893232920902,', '    "value": 17.236893232920902', False),
        ('    "value": 17.236893232920902,', '    "value": 17.2369,', False),
        ("valid: the case has fluid", "valid: the case has well", False),
        ("0", "1", False),
    ],
)
def test_a_line_of_a_session_is_compared_word_by_word(
    expected: str, actual: str, same: bool
) -> None:
    assert _same_line(expected, actual) is same


def test_the_lines_of_a_session_are_compared_with_what_stands_for_any_lines() -> None:
    actual = ["inputs", "  a  1", "result", "  b  2", "  c  3"]
    assert _same_output(tuple(actual), actual)
    assert not _same_output(tuple(actual[:-1]), actual)
    assert not _same_output((*actual, "more"), actual)
    assert _same_output(("inputs", "...", "  c  3"), actual)
    assert _same_output(("inputs", "...", "result", "...", "  c  3"), actual)
    assert _same_output(("...",), actual)
    assert _same_output((*actual, "..."), actual)
    assert _same_output(("...", *actual), actual)
    assert not _same_output(("inputs", "...", "  b  2"), actual)
    assert not _same_output(("result", "...", "  c  3"), actual)
    assert not _same_output(("inputs", "...", "nothing", "...", "  c  3"), actual)
    assert _same_output((), [])
    assert not _same_output((), ["a"])


@pytest.mark.parametrize(
    ("comment", "value", "half_unit"),
    [
        ("(about 37.5)", 37.5, 0.05),
        ("(about 3.01e6)", 3.01e6, 5e3),
        ("(about -0.041)", -0.041, 5e-4),
    ],
)
def test_the_value_of_a_comment(comment: str, value: float, half_unit: float) -> None:
    m = _ABOUT.match(f"x  # m {comment}")
    assert m is not None
    assert float(m["value"]) == value
    assert 0.5 * 10.0 ** (int(m["exp"] or 0) - len(m["dec"] or "")) == pytest.approx(half_unit)


def test_a_block_with_a_title_is_a_file_of_the_page(tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    page.write_text(
        "\n".join(
            [
                "# A page",
                "",
                '```toml title="well.toml"',
                "format_version = 1  # the first",
                "",
                "[fluid]",
                "api = 30.0",
                "```",
                "",
                "- In a list:",
                "",
                '    ```json title="well.json"',
                '    {"format_version": 1}',
                "    ```",
                "",
                "```toml",
                'not = "a file"',
                "```",
                "",
                "```python",
                "x = 1",
                "```",
            ]
        ),
        encoding="utf-8",
    )
    files = _files(page)
    assert list(files) == ["well.toml", "well.json"]
    assert files["well.toml"] == Block(
        3, "format_version = 1  # the first\n\n[fluid]\napi = 30.0\n"
    )
    assert files["well.json"] == Block(12, '{"format_version": 1}\n')
    assert [block.source for block in _blocks(page)] == ["x = 1"]
    assert _code_and_numbers(files["well.toml"])[0] == ("format_version = 1", [])
    assert _code_and_numbers(files["well.toml"])[3] == ("api = 30.0", [])
    twice = tmp_path / "twice.md"
    twice.write_text(
        '```toml title="a.toml"\nx = 1\n```\n\n```toml title="a.toml"\nx = 2\n```\n',
        encoding="utf-8",
    )
    with pytest.raises(AssertionError, match=r"twice\.md:5: a second file a\.toml"):
        _files(twice)
    open_block = tmp_path / "open.md"
    open_block.write_text('```toml title="a.toml"\nx = 1\n', encoding="utf-8")
    with pytest.raises(AssertionError, match=r"open\.md:1: the block is not closed"):
        _files(open_block)


def _code_and_numbers(block: Block) -> list[tuple[str, list[str]]]:
    """Each line of a block as its code and the numbers in its comment."""
    out = []
    for line in block.source.splitlines():
        m = _COMMENT.search(line)
        comment = m["text"] if m else ""
        out.append((_COMMENT.sub("", line), _NUMBER.findall(comment)))
    return out


def _outline(path: Path) -> list[str]:
    """The heading levels of a page, outside its code blocks."""
    text = re.sub(r"```.*?```", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)
    return _HEADING.findall(text)


@pytest.mark.parametrize("page", TRANSLATIONS, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_translation_matches_the_english_page(page: Path) -> None:
    english = page.with_name(page.name.replace(".pt-BR.md", ".md"))
    assert english.exists(), f"{page.name} translates a page that does not exist"
    assert _outline(page) == _outline(english), "the sections differ from the English page"
    translated, original = _blocks(page), _blocks(english)
    assert len(translated) == len(original), "the number of examples differs"
    ours_files, their_files = _files(page), _files(english)
    assert list(ours_files) == list(their_files), "the files differ from the English page"
    translated += ours_files.values()
    original += their_files.values()
    for ours, theirs in zip(translated, original, strict=True):
        where = f"{page.relative_to(ROOT)}:{ours.line}"
        for mine, source in zip(_code_and_numbers(ours), _code_and_numbers(theirs), strict=True):
            assert mine == source, f"{where}: differs from {english.name}:{theirs.line}"
    sessions = [(command.text, command.output) for command in _commands(page)]
    assert sessions == [(command.text, command.output) for command in _commands(english)], (
        "the sessions at a terminal differ from the English page"
    )


def test_translations_are_found() -> None:
    assert len(TRANSLATIONS) >= 7
    assert "(cerca de 179.5)" in (ROOT / "docs/well-design.pt-BR.md").read_text(encoding="utf-8")
