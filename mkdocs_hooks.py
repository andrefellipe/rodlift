"""Checks that run with the documentation build (``hooks`` in ``mkdocs.yml``).

The site is rendered by Python-Markdown, which reads lists more strictly than GitHub
does: a nested list wants four spaces, and the blank lines around it decide where it
ends. A list written in another form is still rendered, as something else, and nothing
says so: its items come out one level up, or as text with a dash in front, or they take
the items that follow into their own list.

So each page is compared with its source. Every list item that is written must come out
as one, at the level at which it is written, and no wrapped line of a paragraph may begin
with a list marker. A difference is a warning, which fails ``mkdocs build --strict``.
``CONTRIBUTING.md`` gives the forms that work.

The comparison counts items, so it does not know a list inside an admonition or a block
quote, which is indented in the source and at the outer level on the page. No page has
one; the first that does will have to teach it.
"""

from __future__ import annotations

import itertools
import logging
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mkdocs.config.defaults import MkDocsConfig
    from mkdocs.structure.files import Files
    from mkdocs.structure.pages import Page

log = logging.getLogger("mkdocs.hooks.lists")

_ITEM = re.compile(r"(?P<indent> *)(?:[-*+]|\d+\.) ")
_SNIPPET = re.compile(r'^--8<-- "(?P<path>[^"]+)"$', re.MULTILINE)
_GENERATED = re.compile(r"^:::", re.MULTILINE)


def _prose(markdown: str) -> list[str]:
    """Lines of a page, with those of fenced code blocks emptied."""
    lines = []
    fenced = False
    for line in markdown.split("\n"):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            lines.append("")
        else:
            lines.append("" if fenced else line)
    return lines


def written_items(markdown: str) -> tuple[int, int]:
    """List items written at the left margin, and list items written with an indentation."""
    outer = nested = 0
    for line in _prose(markdown):
        item = _ITEM.match(line)
        if item is None:
            continue
        if item["indent"]:
            nested += 1
        else:
            outer += 1
    return outer, nested


class _Lists(HTMLParser):
    """Counts the items of the outermost lists of a page and those of lists inside lists."""

    def __init__(self) -> None:
        super().__init__()
        self.depth = 0
        self.outer = 0
        self.nested = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("ul", "ol"):
            self.depth += 1
        elif tag == "li":
            if self.depth > 1:
                self.nested += 1
            else:
                self.outer += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in ("ul", "ol"):
            self.depth -= 1


def rendered_items(html: str) -> tuple[int, int]:
    """Items of the outermost lists of a rendered page, and items of lists inside lists."""
    lists = _Lists()
    lists.feed(html)
    return lists.outer, lists.nested


def wrapped_markers(markdown: str) -> list[int]:
    """Numbers of the lines of a paragraph that begin with a list marker after a wrap.

    ``from 0 to`` at the end of a line and ``1. It was held`` at the start of the next one
    make a numbered list in the middle of a sentence. Such a line is indented, and starts
    in the column where the text of the line above it starts.
    """
    lines = _prose(markdown)
    found = []
    for number, (above, line) in enumerate(itertools.pairwise(lines), start=2):
        item = _ITEM.match(line)
        if item is None or not item["indent"] or not above.strip():
            continue
        start = _ITEM.match(above)
        text_column = start.end() if start else len(above) - len(above.lstrip())
        if text_column == len(item["indent"]):
            found.append(number)
    return found


def on_page_content(html: str, page: Page, config: MkDocsConfig, files: Files) -> str:
    """Warn when the lists of a page do not come out as they are written."""
    source = page.markdown or ""
    if _GENERATED.search(source):  # API pages: their lists come from the docstrings
        return html
    root = Path(config.config_file_path).parent
    source = _SNIPPET.sub(lambda m: (root / m["path"]).read_text(encoding="utf-8"), source)
    name = page.file.src_uri
    written, rendered = written_items(source), rendered_items(html)
    if written != rendered:
        log.warning(
            "%s: %d list items and %d nested ones are written, and %d and %d come out. "
            "See 'Lists in the documentation' in CONTRIBUTING.md.",
            name, *written, *rendered,
        )  # fmt: skip
    for number in wrapped_markers(source):
        log.warning(
            "%s: line %d begins with a list marker in the column of the text above it: "
            "wrap the paragraph elsewhere, or indent the nested list by four spaces.",
            name, number,
        )  # fmt: skip
    return html
