"""Run the examples of the README, of the documentation and of the skill for coding agents.

Every fenced ``python`` block of a page (including blocks indented inside admonitions)
runs in order in one namespace, so later blocks reuse earlier variables. A block preceded
by a ``<!-- skip-test -->`` line is not run. A line whose comment gives an approximate
value, such as ``op.rate / units.M3_PER_DAY  # m³/d (about 37.5)``, is evaluated after
its block and compared with the value to half a unit in its last digit (a trailing ``%``
means the expression is a fraction; ``3.01e6`` is held to half a unit of its last digit,
5,000). A comment that says ``(about`` in another form fails the test, so that no number
goes unchecked without a word. A ``text`` block after a paragraph that begins with "which
prints" is what the block before it prints, to the character, and such a paragraph without
a ``text`` block fails the test. None of the examples needs network access.

A comment can state the value itself, as in ``op.status  # "ok": the two curves meet``. The
value is a literal of Python, which ends the comment or has a colon, a semicolon or a comma
after it. It is compared with the expression before it, and one that stands after anything
else than an expression fails the test.

A number in the text that an example of the page gives is named in a comment of the page,
with the expression that gives it::

    <!-- numbers:
    43 % = free_gas_fraction(fluid, pressure=last.intake_pressure, temperature=330.0)
    447 psi = last.intake_pressure / PSI
    -->

The expression is evaluated after the examples above the comment, and compared as the value
of an ``(about ...)`` is. The text of the section has to have the number as it is written
there. A line that begins with spaces goes on with the one before it. ``shown("bo")`` is the
first number after that word in what the page shows of a command or in a file of the page:
the nearest above the comment that has the word, or else the first below it.
``shown("loading_percent", 2)`` is the second number, and ``shown("rate", of="nodal")`` takes
only a command, or a file whose name, has that text.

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
must its files. Its sessions at a terminal are those of the English page, to the letter. The
numbers of its text are those of the English page, paragraph by paragraph and in their
order, each in the notation of its language, and so they need no comment of their own.
"""

from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import itertools
import json
import math
import re
import shlex
import sys
import textwrap
import tokenize
import warnings
from collections.abc import Callable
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
    "docs/index.md",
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
# A browser ends a comment at `-->` and at `--!>`, and shows what follows either.
_NUMBERS = re.compile(r"^<!-- numbers:\n(?P<lines>.*?)^--!?>$", re.MULTILINE | re.DOTALL)
_IN_THE_TEXT = re.compile(
    r"(?P<value>[-−]?\d+(?:,\d{3})*(?:\.(?P<dec>\d+))?(?:e(?P<exp>[-+]?\d+))?)(?P<pct> %)?"
    r"(?: [^\d=]+)?"
)
_CODE_OR_COMMENT = re.compile(
    r"^(?P<indent>[ \t]*)```.*?^(?P=indent)```[ \t]*$|<!--.*?--!?>", re.MULTILINE | re.DOTALL
)
_WRITTEN_NUMBER = re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?:e[-+]?\d+)?(?![\w.])")
_PRINTS = "which prints"
_CONSOLE = re.compile(r"^(?P<indent>[ \t]*)```console[ \t]*$")
#: Any block of a page: its first line, with the language and the title, and its text.
_ANY_BLOCK = re.compile(
    r"^(?P<indent>[ \t]*)```(?P<first>\S[^\n]*)\n(?P<text>.*?)^(?P=indent)```[ \t]*$",
    re.MULTILINE | re.DOTALL,
)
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


@dataclass(frozen=True)
class Number:
    """A number of the text of a page, with the expression of the examples that gives it."""

    line: int  # 1-based line of the comment that names it
    shown: str  # the number as the text has it, with its unit
    expression: str


def _output_after(lines: list[str], end: int, indent: str) -> str | None:
    """The body of the ``text`` block after the paragraph "which prints ..." after ``end``."""
    rest = [(i, s) for i, s in enumerate(lines) if i > end and s.strip()]
    if not rest or not rest[0][1].strip().startswith(_PRINTS):
        return None
    empty = next((i for i in range(rest[0][0], len(lines)) if not lines[i].strip()), len(lines))
    first, fence = next(((i, s) for i, s in rest if i > empty), (empty, ""))
    assert fence == f"{indent}```text", f"line {first + 1}: no text block after {_PRINTS!r}"
    body: list[str] = []
    for s in lines[first + 1 :]:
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


def _numbers(path: Path) -> list[Number]:
    """The numbers of the text that the comments ``numbers:`` of a page name."""
    text = path.read_text(encoding="utf-8")
    numbers: list[Number] = []
    found = list(_NUMBERS.finditer(text))
    assert len(found) == text.count("<!-- number"), f"{path}: the test cannot read a comment"
    for m in found:
        first = text.count("\n", 0, m.start("lines")) + 1
        for line, entry in enumerate(m["lines"].splitlines(), first):
            if entry.startswith(" "):  # goes on with the entry before it
                assert numbers, f"{path}:{line}: nothing to go on with"
                before = numbers.pop()
                numbers.append(
                    Number(before.line, before.shown, f"{before.expression} {entry.strip()}")
                )
                continue
            shown, equals, expression = entry.partition(" = ")
            assert equals, f"{path}:{line}: the test cannot read {entry!r}"
            numbers.append(Number(line, shown, expression))
    return numbers


def _text(path: Path) -> list[str]:
    """The lines of a page with nothing in the place of its code blocks and its comments."""
    text = path.read_text(encoding="utf-8")
    return _CODE_OR_COMMENT.sub(lambda m: "\n" * m[0].count("\n"), text).split("\n")


def _section(path: Path, line: int) -> str:
    """The text of the section that a line of a page is in, as one line."""
    lines = _text(path)
    headings = [i for i, s in enumerate(lines, 1) if _HEADING.match(s)]
    start = max((i for i in headings if i <= line), default=1)
    end = min((i for i in headings if i > line), default=len(lines) + 1)
    return " ".join(" ".join(lines[start - 1 : end - 1]).split())


def _shown(path: Path, line: int) -> Callable[..., float]:
    """The function ``shown`` of an expression at a line of a page (see the top of the file)."""
    texts = [(c.line, c.text, "\n".join(c.output)) for c in _commands(path)]
    texts += [(file.line, name, file.source) for name, file in _files(path).items()]
    texts.sort(key=lambda text: (text[0] > line, abs(text[0] - line)))  # above, then below

    def shown(word: str, which: int = 1, *, of: str = "") -> float:
        for _, name, text in texts:
            m = re.search(rf"(?<![\w.]){re.escape(word)}(?![\w.])", text)
            if m is not None and of in name:
                return float(_WRITTEN_NUMBER.findall(text, m.end())[which - 1])
        raise AssertionError(f"line {line}: the page shows no {word!r} of {of!r}")

    return shown


def _stated(comment: str) -> tuple[object] | None:
    """The value that a comment states, in a tuple, or None for a comment in words."""
    text = comment.removeprefix("#").strip()
    for end in range(len(text), 0, -1):
        if text[end : end + 1] in {"", ":", ";", ","}:
            with contextlib.suppress(ValueError, SyntaxError):
                return (ast.literal_eval(text[:end]),)
    return None


def _stated_values(source: str) -> list[tuple[int, ast.expr | None, object]]:
    """The values that the comments of a block state after its code.

    Each with its line and with the expression before it, or None where that is no
    expression by itself.
    """
    statements = ast.parse(source).body
    expressions = {s.end_lineno: s.value for s in statements if isinstance(s, ast.Expr)}
    found: list[tuple[int, ast.expr | None, object]] = []
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        line, column = token.start
        if token.type != tokenize.COMMENT or not token.line[:column].strip():
            continue
        value = _stated(token.string)
        if value is not None:
            found.append((line, expressions.get(line), value[0]))
    return found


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


def _other_blocks(path: Path) -> list[tuple[str, str]]:
    """The blocks that are neither Python nor a file: what an example prints, a session at a
    terminal, a query, a command. The first line of each, and its text."""
    text = path.read_text(encoding="utf-8")
    blocks = list(_ANY_BLOCK.finditer(text))
    fences = re.findall(r"^[ \t]*```", text, re.MULTILINE)
    assert len(fences) == 2 * len(blocks), f"{path}: the test cannot read a block"
    return [
        (block["first"], block["text"])
        for block in blocks
        if not any(kind.match(block[0].partition("\n")[0]) for kind in (_FENCE, _FILE))
    ]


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
        if not _blocks(page) and not _numbers(page):
            continue
        name = page.relative_to(ROOT).as_posix()
        marks = [pytest.mark.slow] if name in SLOW_PAGES else []
        if name in NEEDS and importlib.util.find_spec(NEEDS[name]) is None:
            marks.append(pytest.mark.skip(reason=f"the examples need {NEEDS[name]}"))
        params.append(pytest.param(page, id=name, marks=marks))
    return params


def _is_about(actual: float, shown: re.Match[str]) -> bool:
    """Whether a value is the number that a page shows, to half a unit in its last digit."""
    value = float(shown["value"].replace(",", "").replace("−", "-"))
    half_unit = 0.5 * 10.0 ** (int(shown["exp"] or 0) - len(shown["dec"] or ""))
    return bool((100.0 * actual if shown["pct"] else actual) == pytest.approx(value, abs=half_unit))


def _run_block(block: Block, where: str, namespace: dict[str, object]) -> None:
    """Run an example, and compare what it prints and what its comments say of its values."""
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        exec(compile(block.source, where, "exec"), namespace)
    if block.output is not None:
        assert printed.getvalue().rstrip("\n") == block.output, f"{where}: {_PRINTS}"
    for line in block.source.splitlines():
        m = _ABOUT.match(line)
        if m is None:
            assert "(about" not in line, f"{where}: the test cannot read {line.strip()}"
            continue
        actual = eval(m["expr"], namespace)
        assert _is_about(actual, m), f"{where}: {line.strip()} is {actual!r}"
    for line_of_block, expression, value in _stated_values(block.source):
        said = f"{where}: line {line_of_block} of the example states {value!r}"
        assert expression is not None, f"{said} after something else than an expression"
        actual = eval(compile(ast.Expression(expression), where, "eval"), namespace)
        assert actual == value, f"{said} and has {actual!r}"


def _compare(number: Number, page: Path, where: str, namespace: dict[str, object]) -> None:
    """Compare a number of the text with the expression that gives it."""
    m = _IN_THE_TEXT.fullmatch(number.shown)
    assert m is not None, f"{where}: the test cannot read {number.shown!r}"
    here = rf"(?<![\d.,]){re.escape(number.shown)}(?![.,]?\d)"
    assert re.search(here, _section(page, number.line)), (
        f"{where}: the text of the section does not have {number.shown!r}"
    )
    actual = eval(number.expression, {**namespace, "shown": _shown(page, number.line)})
    assert _is_about(actual, m), f"{where}: {number.shown} = {number.expression} is {actual!r}"


def _run_page(page: Path, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run the examples of a page in ``folder``, which gets the files of the page."""
    files = _files(page)
    for name, file in files.items():
        (folder / name).write_text(file.source, encoding="utf-8")
    if files:
        monkeypatch.chdir(folder)
    namespace: dict[str, object] = {"__name__": "__docs__"}
    shown = page.relative_to(ROOT) if page.is_relative_to(ROOT) else page.name
    steps: list[Block | Number] = [*_blocks(page), *_numbers(page)]
    with warnings.catch_warnings():  # examples may change the warning filters
        for step in sorted(steps, key=lambda step: step.line):
            where = f"{shown}:{step.line}"
            if isinstance(step, Block):
                _run_block(step, where, namespace)
            else:
                _compare(step, page, where, namespace)


@pytest.mark.stored_output
@pytest.mark.parametrize("page", _pages())
def test_page_examples_run(page: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _run_page(page, tmp_path, monkeypatch)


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
    said = {int(status): meaning.replace('`"ok"`', "ok") for status, meaning in rows}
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


@pytest.mark.parametrize(
    ("comment", "stated"),
    [
        ('# "ok"', ("ok",)),
        ('# "ok"; or "pumped_off", "flowing"...', ("ok",)),
        ("# True: the stroke may pass its nominal value by 5 %", (True,)),
        ("# (False, False): no taper goes into compression", ((False, False),)),
        ("# 0.4: a fraction, the unit of the field", (0.4,)),
        ('# ["length", "diameter"]', (["length", "diameter"],)),
        ('# {"length": 900.0}', ({"length": 900.0},)),
        ("# m, at 1 rad after the bottom of the stroke", None),
        ("# load on the bottom rod over the cycle, N", None),
        ("# 2 m below the surface", None),
        ("#", None),
    ],
)
def test_the_value_that_a_comment_states(comment: str, stated: tuple[object] | None) -> None:
    assert _stated(comment) == stated


#: A page whose text has numbers that its example gives and that one of its files shows.
_NUMBERS_IN_THE_TEXT = """\
# A page

The rate of 2 m³/d here is of no example.

## The reservoir

The well makes at most
1,250 m³/d, which is 25 % more than today, and −0.5 m³/d is the
loss.

```python
rate = 1250.4
rate / 1000                   # thousands (about 1.25)
"ok" if rate > 0 else "dead"  # "ok": it flows
```

<!-- numbers:
1,250 m³/d = rate
25 % more = rate / max(
    1.0, 1000.0) - 1
−0.5 m³/d = -rate / 2500
-->

### The rods

The second section is at 56 % of its stress, the first at 64.

<!-- numbers:
56 % = shown("percent", 2) / 100
64 = shown("percent", of="rods")
-->

```json title="rods.json"
{"percent": [64.43, 56.14], "sections": 2}
```
"""


def test_the_numbers_of_a_page_are_those_of_its_examples(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = tmp_path / "page.md"
    page.write_text(_NUMBERS_IN_THE_TEXT, encoding="utf-8")
    assert [(number.line, number.shown) for number in _numbers(page)] == [
        (18, "1,250 m³/d"),
        (19, "25 % more"),
        (21, "−0.5 m³/d"),
        (29, "56 %"),
        (30, "64"),
    ]
    assert _numbers(page)[1].expression == "rate / max( 1.0, 1000.0) - 1"
    _run_page(page, tmp_path, monkeypatch)


@pytest.mark.parametrize("end", ["-->", "--!>"])
def test_a_comment_of_a_page_ends_where_a_browser_ends_it(end: str, tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    text = f"<!-- numbers:\n1 = 1\n{end}\none <!-- two {end} three <!-- four --> five"
    page.write_text(text, encoding="utf-8")
    assert [number.shown for number in _numbers(page)] == ["1"]
    assert _text(page) == ["", "", "", "one  three  five"]


@pytest.mark.parametrize(
    ("right", "wrong", "said"),
    [
        (
            "\n1,250 m³/d, which",
            "\n1,251 m³/d, which",
            ":18: the text of the section does not have",
        ),
        ("is 25 % more", "is 125 % more", ":19: the text of the section does not have"),
        ("25 % more than", "1.25 % more than", ":19: the text of the section does not have"),
        ("first at 64.", "first at 64.4.", ":30: the text of the section does not have '64'"),
        ("rate = 1250.4", "rate = 1250.6", ":18: 1,250 m³/d = rate is 1250.6"),
        ("-rate / 2500", "rate / 2500", ":21: −0.5 m³/d = rate / 2500 is 0.50016"),
        ("56.14", "56.64", r":29: 56 % = shown\("),
        ('shown("percent", 2)', 'shown("per", 2)', "line 29: the page shows no 'per'"),
        ('of="rods"', 'of="cards"', "line 30: the page shows no 'percent' of 'cards'"),
        ("(about 1.25)", "(about 1.26)", "is 1.2504"),
        ('# "ok": it', '# "dead": it', "line 3 of the example states 'dead' and has 'ok'"),
        ("1250.4\n", "1250.4  # 1250.4\n", "states 1250.4 after something else than an expression"),
        ("<!-- numbers:\n1,250", "<!-- number:\n1,250", "the test cannot read a comment"),
        ("<!-- numbers:\n56 %", " <!-- numbers:\n56 %", "the test cannot read a comment"),
        ("1,250 m³/d = rate", "1,250 m³/d: rate", ":18: the test cannot read '1,250 m³/d: rate'"),
        ("1,250 m³/d = rate", "some m³/d = rate", ":18: the test cannot read 'some m³/d'"),
    ],
)
def test_a_page_fails_where_a_number_of_it_is_not_that_of_its_examples(
    right: str, wrong: str, said: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _NUMBERS_IN_THE_TEXT.count(right) == 1
    page = tmp_path / "page.md"
    page.write_text(_NUMBERS_IN_THE_TEXT.replace(right, wrong), encoding="utf-8")
    with pytest.raises(AssertionError, match=said):
        _run_page(page, tmp_path, monkeypatch)


_PRINTED = """\
```python
print(2 + 2)
```

{words}

{after}
"""


@pytest.mark.parametrize("words", ["which prints", "which prints the sum of the two\nnumbers:"])
def test_what_a_block_prints_is_compared(words: str, tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    for shown, right in (("4", True), ("5", False)):
        text = _PRINTED.format(words=words, after=f"```text\n{shown}\n```")
        page.write_text(text, encoding="utf-8")
        (block,) = _blocks(page)
        assert block.output == shown
        with contextlib.nullcontext() if right else pytest.raises(AssertionError):
            _run_block(block, "page.md", {})


@pytest.mark.parametrize("after", ["", "The next paragraph.", "```console\n4\n```"])
def test_a_page_fails_that_says_which_prints_and_shows_nothing(after: str, tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    page.write_text(_PRINTED.format(words="which prints", after=after), encoding="utf-8")
    with pytest.raises(AssertionError, match="which prints"):
        _blocks(page)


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


#: What a page has between its words that is not a number of its text.
#: The id of a heading is one of them.
_NOT_OF_THE_TEXT = re.compile(r"(?<=\])\([^)]*\)|<[^>]+>|https?://\S+|\{ #[^ }]+ \}$")
#: What a translation has in the notation of the English page: code, formulas, the number of
#: an equation, and a title or another text that it quotes.
_AS_IN_ENGLISH = re.compile(
    r"(`[^`]*`|\$\$.*?\$\$|\$[^$]*\$|\bEqs?\. [\d.]+(?:(?:,| e|, e| a) [\d.]+)*|\"[^\"]*\")"
)
_DIGITS = re.compile(r"\d+(?:[.,]\d+)*")
_DATE = re.compile(r"\b(\d\d)/(\d\d)/(\d{4})\b")
_ITEM_OR_ROW = re.compile(r"[ \t]*(?:[-*+] |\d+\. |\|)")
#: The paragraphs that only a translation has, by their first words: each says in Portuguese
#: what the question after it asks in English.
_OF_THE_TRANSLATION_ALONE = {
    "docs/conversations.pt-BR.md": (
        "A pergunta é sobre um poço vertical",
        "A pergunta é sobre uma bomba",
    )
}


def _paragraphs(path: Path) -> list[tuple[int, str]]:
    """The paragraphs, list items and table rows of a page, each with its first line."""
    paragraphs: list[tuple[int, str]] = []
    new = True
    for line, text in enumerate(_text(path), 1):
        if not text.strip():
            new = True
        elif new or _ITEM_OR_ROW.match(text):
            paragraphs.append((line, text))
            new = False
        else:
            first, before = paragraphs.pop()
            paragraphs.append((first, f"{before} {text.strip()}"))
    return paragraphs


def _plain(number: str, *, thousands: str, point: str) -> str:
    """A number as Python writes it: without separators, and with a point."""
    groups = rf"\d{{1,3}}(?:{re.escape(thousands)}\d{{3}})+(?:{re.escape(point)}\d+)?"
    if re.fullmatch(groups, number):
        number = number.replace(thousands, "")
    return number.replace(point, ".")


def _numbers_of_a_paragraph(text: str, *, portuguese: bool) -> list[str]:
    """The numbers of a paragraph in their order, the same for both languages."""
    text = _NOT_OF_THE_TEXT.sub(" ", text)
    if not portuguese or text.lstrip().startswith(">"):  # a quotation is as it was written
        text = text.replace("{,}", ",")
        return [_plain(n, thousands=",", point=".") for n in _DIGITS.findall(text)]
    numbers: list[str] = []
    for i, part in enumerate(_AS_IN_ENGLISH.split(_DATE.sub(r"\3-\2-\1", text))):
        if i % 2:  # what the expression has found, between what it has not
            numbers += _numbers_of_a_paragraph(part, portuguese=False)
        else:
            numbers += [_plain(n, thousands=".", point=",") for n in _DIGITS.findall(part)]
    return numbers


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
    for ours, theirs in zip(translated, original, strict=True):
        stated = [value for _, _, value in _stated_values(ours.source)]
        assert stated == [value for _, _, value in _stated_values(theirs.source)], (
            f"{page.relative_to(ROOT)}:{ours.line}: a comment states another value"
        )
    ours_files, their_files = _files(page), _files(english)
    assert list(ours_files) == list(their_files), "the files differ from the English page"
    translated += ours_files.values()
    original += their_files.values()
    for ours, theirs in zip(translated, original, strict=True):
        where = f"{page.relative_to(ROOT)}:{ours.line}"
        for mine, source in zip(_code_and_numbers(ours), _code_and_numbers(theirs), strict=True):
            assert mine == source, f"{where}: differs from {english.name}:{theirs.line}"
    blocks = zip(_other_blocks(page), _other_blocks(english), strict=True)
    for ours_block, their_block in blocks:
        assert ours_block == their_block, f"a block differs from that of {english.name}"


@pytest.mark.parametrize("page", TRANSLATIONS, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_a_translation_has_the_numbers_of_the_english_page(page: Path) -> None:
    """The text of the two pages, paragraph by paragraph: the examples have their own test."""
    name = page.relative_to(ROOT).as_posix()
    english = page.with_name(page.name.replace(".pt-BR.md", ".md"))
    assert _numbers(page) == [], "the numbers of a translation are held by those of its page"
    alone = _OF_THE_TRANSLATION_ALONE.get(name, ())
    left_out = [text for _, text in _paragraphs(page) if text.startswith(alone)] if alone else []
    assert len(left_out) == len(alone), "a paragraph that is left out is not in the page"
    ours = [
        (line, numbers)
        for line, text in _paragraphs(page)
        if text not in left_out and (numbers := _numbers_of_a_paragraph(text, portuguese=True))
    ]
    theirs = [
        (line, numbers)
        for line, text in _paragraphs(english)
        if (numbers := _numbers_of_a_paragraph(text, portuguese=False))
    ]
    nothing: tuple[int, list[str]] = (0, [])
    for mine, source in itertools.zip_longest(ours, theirs, fillvalue=nothing):
        assert mine[1] == source[1], f"{name}:{mine[0]} has other numbers than line {source[0]}"


@pytest.mark.parametrize(
    ("text", "portuguese", "numbers"),
    [
        ("43 % of the volume at 1,200.5 psi", False, ["43", "1200.5"]),
        ("43 % do volume a 1.200,5 psi", True, ["43", "1200.5"]),
        ("a pressure of 0.065 Pa, by 12,345,678", False, ["0.065", "12345678"]),
        ("uma pressão de 0.065 Pa", True, ["0065"]),  # the notation of English left in the text
        ("um poço de 1,500 m", True, ["1.500"]),  # and here
        (
            "a fração `0.065` de $1.5 \\times 10^{-3}$, 2,5",
            True,
            ["0.065", "1.5", "10", "3", "2.5"],
        ),
        ("$60{,}000 / S$", True, ["60000"]),
        ("$$N = \\frac{60{,}000}{S} + 0.967$$ e 1,5", True, ["60000", "0.967", "1.5"]),
        ("$60{,}000 / S$", False, ["60000"]),
        ("as Eqs. 4.129 e 4.130, e 4.131 de 1.500 m", True, ["4.129", "4.130", "4.131", "1500"]),
        ('"Methane in water to 10,000 psia." *Trans.*, 1.500', True, ["10000", "1500"]),
        ("> The tubing runs to 2,000 m, at 62.5 mm", True, ["2000", "62.5"]),
        ("read on 2026-12-06 and on 2026-12-09", False, ["2026", "12", "06", "2026", "12", "09"]),
        ("lidos em 06/12/2026 e em 09/12/2026", True, ["2026", "12", "06", "2026", "12", "09"]),
        ("[the page 5](scope.md#8-plots) https://doi.org/10.1000/182", False, ["5"]),
        ("from release 1.2.0 on", False, ["1.2.0"]),
        ("## Da 1.1.0 para a 1.2.0 { #from-110-to-120 }", True, ["1.1.0", "1.2.0"]),
        ("desde a versão 1.2.0", True, ["1.2.0"]),
        ("101 325 Pa", True, ["101", "325"]),
    ],
)
def test_the_numbers_of_a_paragraph(text: str, portuguese: bool, numbers: list[str]) -> None:
    assert _numbers_of_a_paragraph(text, portuguese=portuguese) == numbers


def test_translations_are_found() -> None:
    assert len(TRANSLATIONS) >= 7
    assert "(cerca de 179.5)" in (ROOT / "docs/well-design.pt-BR.md").read_text(encoding="utf-8")
