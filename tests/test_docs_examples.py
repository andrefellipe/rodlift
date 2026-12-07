"""Run the Python examples of the README and the documentation.

Every fenced ``python`` block of a page (including blocks indented inside admonitions)
runs in order in one namespace, so later blocks reuse earlier variables. A block preceded
by a ``<!-- skip-test -->`` line is not run. A line whose comment gives an approximate
value, such as ``op.rate / units.M3_PER_DAY  # m³/d (about 37.5)``, is evaluated after
its block and compared with the value to half a unit in its last digit (a trailing ``%``
means the expression is a fraction). None of the examples needs network access.

A translated page (``page.pt-BR.md``) is not run again: its code must be the code of the
English page, with only the comments translated and every number in them kept.
"""

from __future__ import annotations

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
SLOW_PAGES = {"docs/getting-started.md", "docs/well-design.md"}  # rod-pump simulations
# A source distribution holds the tests without the documentation.
pytestmark = pytest.mark.skipif(not (ROOT / "docs").is_dir(), reason="no docs folder")

_FENCE = re.compile(r"^(?P<indent>[ \t]*)```python[ \t]*$")
_SKIP = "<!-- skip-test -->"
_COMMENT = re.compile(r"\s*#(?P<text>.*)$")
_NUMBER = re.compile(r"\d[\d.,_]*")
_HEADING = re.compile(r"^#+(?= )", re.MULTILINE)
_ABOUT = re.compile(
    r"^(?P<expr>[^#]+?)\s*#.*\(about (?P<value>[-+]?\d+(?:\.(?P<dec>\d+))?)\s*(?P<pct>%)?\)"
)


@dataclass(frozen=True)
class Block:
    line: int  # 1-based line of the opening fence
    source: str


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
            blocks.append(Block(start + 1, source))
        i += 1
    return blocks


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
def test_page_examples_run(page: Path) -> None:
    namespace: dict[str, object] = {"__name__": "__docs__"}
    with warnings.catch_warnings():  # examples may change the warning filters
        for block in _blocks(page):
            where = f"{page.relative_to(ROOT)}:{block.line}"
            code = compile(block.source, where, "exec")
            exec(code, namespace)
            for line in block.source.splitlines():
                m = _ABOUT.match(line)
                if m is None:
                    continue
                value = float(m["value"])
                half_unit = 0.5 * 10.0 ** -len(m["dec"] or "")
                actual = eval(m["expr"], namespace)
                if m["pct"]:
                    actual *= 100.0
                assert actual == pytest.approx(value, abs=half_unit), f"{where}: {line.strip()}"


def test_examples_are_found() -> None:
    blocks = {p.relative_to(ROOT).as_posix(): _blocks(p) for p in PAGES}
    assert len(blocks["README.md"]) >= 2
    assert len(blocks["docs/getting-started.md"]) >= 10
    checked = [
        line
        for page in blocks.values()
        for b in page
        for line in b.source.splitlines()
        if _ABOUT.match(line)
    ]
    assert len(checked) >= 3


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
    for ours, theirs in zip(translated, original, strict=True):
        where = f"{page.relative_to(ROOT)}:{ours.line}"
        for mine, source in zip(_code_and_numbers(ours), _code_and_numbers(theirs), strict=True):
            assert mine == source, f"{where}: differs from {english.name}:{theirs.line}"


def test_translations_are_found() -> None:
    assert len(TRANSLATIONS) >= 7
    assert "(cerca de 183.2)" in (ROOT / "docs/well-design.pt-BR.md").read_text(encoding="utf-8")
