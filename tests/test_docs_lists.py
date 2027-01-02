"""The lists of the documentation come out as they are written.

The site is rendered by Python-Markdown, which is stricter about lists than GitHub is.
``mkdocs_hooks.py`` compares each page with its source when the documentation is built;
these tests check that comparison, and apply it to the pages where the renderer is
installed (it comes with the documentation tools, not with the test ones).
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]
HOOKS = ROOT / "mkdocs_hooks.py"
# A source distribution holds the tests without the documentation and its tools.
pytestmark = pytest.mark.skipif(not HOOKS.is_file(), reason="no documentation hooks")

EXTENSIONS = ["admonition", "pymdownx.superfences", "tables", "toc"]

TIGHT = """\
- **One.** Text of one
  goes on:
    - *nested a*, a line
      and another;
    - *nested b*.
- **Two.** Text of two.
"""
"""A nested list right after the text of its item, and the next item right after it."""

WITH_PARAGRAPHS = """\
- **One.** Text of one
  goes on:
    - nested a;
    - nested b.

    A paragraph of the same item,
    of two lines:

    - nested c;
    - nested d.

- **Two.** Text of two.
"""
"""Paragraphs and lists after the first list: four spaces, and blank lines around them."""

TWO_SPACES = """\
- **One.** Text of one
  goes on:
  - nested a;
  - nested b.
- **Two.** Text of two.
"""
LIST_TAKES_THE_NEXT_ITEMS = """\
- **One.** Text of one
  goes on:

    - nested a;
    - nested b.
- **Two.** Text of two.
"""
PARAGRAPH_TAKES_THE_NEXT_ITEMS = """\
- **One.** Text of one
  goes on:
    - nested a;
    - nested b.

    A paragraph of the same item.
- **Two.** Text of two.
"""


def _hooks() -> ModuleType:
    spec = importlib.util.spec_from_file_location("mkdocs_hooks", HOOKS)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _pages() -> list[Path]:
    """Pages written by hand: those of the guide and of the theory, and the changelog, which
    one of them includes."""
    docs = ROOT / "docs"
    return [ROOT / "CHANGELOG.md", *sorted([*docs.glob("*.md"), *docs.glob("theory/*.md")])]


def test_written_items_are_counted_by_level_outside_code() -> None:
    hooks = _hooks()
    assert hooks.written_items(TIGHT) == (2, 2)
    assert hooks.written_items(WITH_PARAGRAPHS) == (2, 4)
    numbered = "1. first\n2. second\n   - inside\n\n```text\n- not an item\n```\n* third\n"
    assert hooks.written_items(numbered) == (3, 1)
    assert hooks.written_items("A sentence - with a dash.\n-no space\n") == (0, 0)
    assert hooks.written_items("> Quoted:\n>\n> - one\n>     - inside\n> - two\n") == (2, 1)


def test_rendered_items_are_counted_by_level() -> None:
    hooks = _hooks()
    html = "<ul><li>a<ul><li>b</li><li>c</li></ul></li><li>d</li></ul><ol><li>e</li></ol>"
    assert hooks.rendered_items(html) == (3, 2)
    assert hooks.rendered_items("<p>- not a list</p>") == (0, 0)


def test_wrapped_line_that_begins_with_a_marker_is_found() -> None:
    hooks = _hooks()
    wrapped = (
        "- **One.** Text:\n"
        "    - an equation for any pipeline, with holdups from 0 to\n"
        "      1. It was held at the end of a chart, and the friction fell by 2 to\n"
        "      5 %, and the holdup by\n"
        "      - 3 % at most.\n"
    )
    assert hooks.wrapped_markers(wrapped) == [3, 5]
    assert hooks.wrapped_markers("- A step that ends at 0 to\n  1. Then more.\n") == [2]
    assert hooks.wrapped_markers("1. Step one\n   - inside it, three spaces\n") == [2]
    assert hooks.wrapped_markers(TIGHT) == []
    assert hooks.wrapped_markers(WITH_PARAGRAPHS) == []
    assert hooks.wrapped_markers("1. Step one\n   goes on\n2. Step two\n") == []
    assert hooks.wrapped_markers("```text\n  a\n  - b\n```\n") == []


@pytest.mark.parametrize("page", _pages(), ids=lambda p: p.name)
def test_no_page_has_a_wrapped_line_that_begins_with_a_marker(page: Path) -> None:
    assert _hooks().wrapped_markers(page.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    ("text", "found", "headings"),
    [
        pytest.param("Removed in 2.0 (#81,\n#85).\n", [2], 1, id="paragraph"),
        pytest.param("- An item (#81,\n#85), at the margin.\n", [2], 1, id="item at the margin"),
        pytest.param("- One.\n\n    Of it (#81,\n    #85).\n", [4], 1, id="paragraph of an item"),
        pytest.param("> Quoted (#81,\n> #85).\n", [2], 1, id="quotation"),
        pytest.param("Text.\n## A section\n", [2], 1, id="no empty line"),
        pytest.param("# Page\n\nText.\n\n## One\n### Of it\n\nMore.\n", [], 3, id="meant"),
        pytest.param("- An item (#81,\n  #85), in its column.\n", [], 0, id="column of the item"),
        pytest.param("Removed in 2.0 (#81,\n\\#85).\n", [], 0, id="sign as text"),
    ],
)
def test_wrapped_line_that_becomes_a_heading_is_found(
    text: str, found: list[int], headings: int
) -> None:
    """Each line found is one that the renderer makes a heading of, where it is installed."""
    assert _hooks().wrapped_headings(text) == found
    markdown = pytest.importorskip("markdown")
    html = markdown.markdown(text, extensions=EXTENSIONS)
    assert len(re.findall(r"<h[1-6]", html)) == headings


def test_a_comment_in_a_block_of_code_is_no_heading() -> None:
    hooks = _hooks()
    assert hooks.wrapped_headings("```python\nx = 1\n# a comment\n```\n") == []


@pytest.mark.parametrize("page", _pages(), ids=lambda p: p.name)
def test_no_page_has_a_wrapped_line_that_becomes_a_heading(page: Path) -> None:
    assert _hooks().wrapped_headings(page.read_text(encoding="utf-8")) == []


def test_item_that_begins_after_other_text_in_a_line_is_found() -> None:
    hooks = _hooks()
    joined = (
        "- **One.** Text of one\n"
        "  goes on. - **Two.** Text of two.\n"
        "    - nested, and its end; * **Three** in the same line.\n"
        "> - **Four.** Quoted. - **Five.** Quoted too.\n"
    )
    assert hooks.items_after_text(joined) == [2, 3, 4]
    assert hooks.items_after_text(TIGHT) == []
    assert hooks.items_after_text(WITH_PARAGRAPHS) == []
    assert hooks.items_after_text("> - **Quoted.** Text\n>     - **nested**\n") == []
    assert hooks.items_after_text("A dash - in a sentence with **bold** text.\n") == []
    assert hooks.items_after_text("```text\na. - **b**\n```\n") == []


@pytest.mark.parametrize("page", _pages(), ids=lambda p: p.name)
def test_no_page_has_an_item_that_begins_after_other_text(page: Path) -> None:
    assert _hooks().items_after_text(page.read_text(encoding="utf-8")) == []


def test_forms_that_the_renderer_takes_and_forms_that_it_does_not() -> None:
    """The forms of ``CONTRIBUTING.md`` come out as written; four others do not."""
    markdown = pytest.importorskip("markdown")
    hooks = _hooks()

    def comes_out_as_written(text: str) -> bool:
        html = markdown.markdown(text, extensions=EXTENSIONS)
        return bool(hooks.written_items(text) == hooks.rendered_items(html))

    assert comes_out_as_written(TIGHT)
    assert comes_out_as_written(WITH_PARAGRAPHS)
    assert not comes_out_as_written(TWO_SPACES)
    assert not comes_out_as_written(LIST_TAKES_THE_NEXT_ITEMS)
    assert not comes_out_as_written(PARAGRAPH_TAKES_THE_NEXT_ITEMS)
    assert comes_out_as_written("> Quoted:\n>\n> - one\n> - two\n")
    assert not comes_out_as_written("> Quoted, without an empty line:\n> - one\n> - two\n")


@pytest.mark.parametrize("page", _pages(), ids=lambda p: p.name)
def test_lists_of_each_page_come_out_as_written(page: Path) -> None:
    markdown = pytest.importorskip("markdown")
    hooks = _hooks()
    text = page.read_text(encoding="utf-8")
    html = markdown.markdown(text, extensions=EXTENSIONS)
    assert hooks.rendered_items(html) == hooks.written_items(text)
