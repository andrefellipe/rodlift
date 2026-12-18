"""Run the Python examples of the README and the documentation.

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

A translated page (``page.pt-BR.md``) is not run again: its code must be the code of the
English page, with only the comments translated and every number in them kept, and so
must its files.
"""

from __future__ import annotations

import contextlib
import io
import re
import textwrap
import warnings
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TRANSLATIONS = sorted((ROOT / "docs").rglob("*.pt-BR.md"))
PAGES = [
    ROOT / "README.md",
    *sorted(p for p in (ROOT / "docs").rglob("*.md") if p not in TRANSLATIONS),
]
# Pages with rod-pump simulations.
SLOW_PAGES = {
    "docs/case.md",
    "docs/getting-started.md",
    "docs/rod-pump-simulation.md",
    "docs/well-design.md",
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


def _pages() -> list[object]:
    params: list[object] = []
    for page in PAGES:
        if not _blocks(page):
            continue
        name = page.relative_to(ROOT).as_posix()
        marks = [pytest.mark.slow] if name in SLOW_PAGES else []
        params.append(pytest.param(page, id=name, marks=marks))
    return params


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


def test_translations_are_found() -> None:
    assert len(TRANSLATIONS) >= 7
    assert "(cerca de 179.5)" in (ROOT / "docs/well-design.pt-BR.md").read_text(encoding="utf-8")
