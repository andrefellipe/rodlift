"""Checks that run with the documentation build (``hooks`` in ``mkdocs.yml``).

Two things are checked: the lists of the guide pages, and the citations of the API pages
(at the end of this text).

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

The API pages cite their sources, and ``mkdocs_citations.py`` turns each citation into a
link to its reference. Here every such page is read for a citation that was left as it is
written or that set text in italics, and every link is given the page of its reference: a
link whose reference is on no page is a warning.
"""

from __future__ import annotations

import itertools
import logging
import re
from html.parser import HTMLParser
from pathlib import Path
from posixpath import relpath
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mkdocs.config.defaults import MkDocsConfig
    from mkdocs.structure.files import Files
    from mkdocs.structure.nav import Navigation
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


_MARKER = re.compile(r"\[[A-Za-z][A-Za-z0-9]*\]_")
_EMPHASIS = re.compile(r"\[[A-Za-z][A-Za-z0-9]*\]</?em>")
_LINK = re.compile(r'href="#([^"]*ref-[^"]+)"')
_REFERENCES: dict[str, str] = {}
"""The page of each reference of the API pages: anchor and URL (of the language being built)."""
_ANCHOR = re.compile(r'<a id="(ref-[^"]+)"')
_CODE = re.compile(r"<(pre|code)\b.*?</\1>", re.DOTALL)


def get_relative_url(target: str, page: str) -> str:
    """The URL of a page of the site as seen from another one (both end with a slash)."""
    return relpath(target or ".", page or ".") + "/"


def citation_problems(html: str) -> list[str]:
    """What is wrong with the citations of a rendered API page; nothing when all is well.

    A citation is a link to the entry of its reference (``mkdocs_citations.py``). On the
    page itself two things can go wrong: a marker ``[Name2000]_`` that was left as it is
    written, and a marker whose underscore opened or closed emphasis. And two entries may
    not have the same anchor. Whether every link has its entry is seen when all pages are
    there (:func:`resolve_citations`).
    """
    text = _CODE.sub("", html)
    problems = [
        f"the citation marker {marker} was not turned into a link"
        for marker in _MARKER.findall(text)
    ]
    problems += [
        f"a citation marker opened or closed emphasis: {found}" for found in _EMPHASIS.findall(text)
    ]
    anchors = _ANCHOR.findall(html)
    problems += [
        f"two references of the page have the anchor {anchor}"
        for anchor in sorted({a for a in anchors if anchors.count(a) > 1})
    ]
    return problems


def resolve_citations(html: str, url: str, references: dict[str, str]) -> tuple[str, list[str]]:
    """Point the citations of a page at references that are on another page.

    A function that a package re-exports is shown on the page of the package, and its
    references are on the page of the module that defines it. ``references`` gives the URL
    of the page of each anchor, and ``url`` is that of this page. Returns the page, and
    the targets that are on no page.
    """
    own = set(_ANCHOR.findall(html))
    missing: list[str] = []

    def link(match: re.Match[str]) -> str:
        target = match[1]
        if target in own:
            return match[0]
        if target not in references:
            missing.append(target)
            return match[0]
        return f'href="{get_relative_url(references[target], url)}#{target}"'

    return _LINK.sub(link, html), sorted(set(missing))


def on_page_content(html: str, page: Page, config: MkDocsConfig, files: Files) -> str:
    """Warn when the lists or the citations of a page do not come out as they are written."""
    source = page.markdown or ""
    name = page.file.src_uri
    if _GENERATED.search(source):  # API pages: their lists come from the docstrings
        for problem in citation_problems(html):
            log.warning("%s: %s. See mkdocs_citations.py.", name, problem)
        for anchor in _ANCHOR.findall(html):
            _REFERENCES.setdefault(anchor, page.url)
        return html
    root = Path(config.config_file_path).parent
    source = _SNIPPET.sub(lambda m: (root / m["path"]).read_text(encoding="utf-8"), source)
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


def on_nav(nav: Navigation, config: MkDocsConfig, files: Files) -> Navigation:
    """Forget the references of the language that was built before this one."""
    _REFERENCES.clear()
    return nav


def on_post_page(output: str, page: Page, config: MkDocsConfig) -> str:
    """Send each citation to the page that has its reference, and warn when none has."""
    if not _GENERATED.search(page.markdown or ""):
        return output
    output, missing = resolve_citations(output, page.url, _REFERENCES)
    for target in missing:
        log.warning(
            "%s: a citation links to #%s, which is on no page. See mkdocs_citations.py.",
            page.file.src_uri, target,
        )  # fmt: skip
    return output
