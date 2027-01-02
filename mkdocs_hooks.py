"""Checks that run with the documentation build (``hooks`` in ``mkdocs.yml``).

Five things are checked: the lists of the guide pages, the citations and cross-references
of the API pages, the names that the package exports, the files that a page takes from
another site, and the formatter of the signatures (the last four at the end of this text).

The site is rendered by Python-Markdown, which reads lists more strictly than GitHub
does: a nested list wants four spaces, and the blank lines around it decide where it
ends. A list written in another form is still rendered, as something else, and nothing
says so: its items come out one level up, or as text with a dash in front, or they take
the items that follow into their own list.

So each page is compared with its source. Every list item that is written must come out
as one, at the level at which it is written, no wrapped line of a paragraph may begin
with a list marker or with ``#``, which makes it a heading, and no item may begin in a line
after other text. A difference is a warning, which fails ``mkdocs build --strict``.
``CONTRIBUTING.md`` gives the forms that work.

The comparison counts items, so it does not know a list inside an admonition or a block
quote, which is indented in the source and at the outer level on the page. No page has
one; the first that does will have to teach it.

The API pages cite their sources, and ``mkdocs_citations.py`` turns each citation into a
link to its reference. Here every such page is read for a citation that was left as it is
written or that set text in italics, and every link is given the page of its reference: a
link whose reference is on no page is a warning. The same extension turns each
cross-reference of Sphinx (``:func:`simulate```) into a link to the entry of its object;
here a page is read for one that is still text, and for a directive (``.. deprecated::``)
that is still text.

Every name that a public module lists in its ``__all__`` is public, and must have an
entry on a page: when all pages are built, a name whose entry is on none is a warning.

The fourth check is on the files that every page takes from another site, the style sheet
and the scripts of KaTeX. Each gets its integrity hash on the page, and a browser then
refuses a file that is not the one that was published. A file from another site that has
no hash here is a warning too.

The fifth check is on the signatures of the API pages. mkdocstrings formats a signature
that does not fit its line with a formatter that it finds installed: Black, or ruff, which
is the one of this project. Where it finds neither it leaves the signature on one line,
and says so in a message that is not a warning. Here a build without ruff gets a warning:
the pages are not built in two forms, by what else is installed.

Two things are done here for a search engine. Every page has a description: the one in the
front matter of the page, or its first sentences. And the addresses of the sitemap keep the
slash after the version, which the build of a version leaves out for the pages of the other
language.

The changelog is a page too. Its links to a page are written from the root of the repository,
where GitHub follows them, and are turned here into links between pages.
"""

from __future__ import annotations

import itertools
import logging
import re
from html import escape, unescape
from html.parser import HTMLParser
from importlib.util import find_spec
from pathlib import Path
from posixpath import relpath
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from mkdocs.config.defaults import MkDocsConfig
    from mkdocs.structure.files import Files
    from mkdocs.structure.nav import Navigation
    from mkdocs.structure.pages import Page

log = logging.getLogger("mkdocs.hooks.checks")

_ITEM = re.compile(r"(?P<indent> *)(?:[-*+]|\d+\.) ")
_ITEM_AFTER_TEXT = re.compile(r"\S +[-*+] \*\*")
_HEADING = re.compile(r"(?: {4})*#")
_SNIPPET = re.compile(r'^--8<-- "(?P<path>[^"]+)"$', re.MULTILINE)
_GENERATED = re.compile(r"^:::", re.MULTILINE)
_LOADED = re.compile(r'<(?:link|script)\b[^>]*?\b(?:href|src)="(?P<address>https?://[^"]+)"[^>]*>')

INTEGRITY: Final = {
    "https://unpkg.com/katex@0.16.47/dist/katex.min.css": (
        "sha384-nH0MfJ44wi1dd7w6jinlyBgljjS8EJAh2JBoRad8a3VDw2K69vfaaqm4WnR+gXtA"
    ),
    "https://unpkg.com/katex@0.16.47/dist/katex.min.js": (
        "sha384-CwjPRVHTvLiMBFjEoij+QZViMV5rhTOIp7CJzl24JEqpRDA1sJFHVXXLURktbYYp"
    ),
    "https://unpkg.com/katex@0.16.47/dist/contrib/auto-render.min.js": (
        "sha384-bjyGPfbij8/NDKJhSGZNP/khQVgtHUE5exjm4Ydllo42FwIgYsdLO2lXGmRBf5Mz"
    ),
}
"""Integrity hashes of the files of ``extra_css`` and ``extra_javascript`` in ``mkdocs.yml``.

They are the hashes that KaTeX publishes for the release (its README at the tag), and
those of the files as the site serves them. A new version of KaTeX needs its three hashes
here: ``openssl dgst -sha384 -binary FILE | openssl base64 -A``.
"""


_PARAGRAPH = re.compile(r"<p>(.*?)</p>", re.DOTALL)
_TAG = re.compile(r"<[^>]+>")
_BETWEEN_SENTENCES = re.compile(r"(?<!\bal\.)(?<!\bEq\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<=[.!?]) ")
DESCRIPTION: Final = (60, 300)
"""The shortest and the longest description of a guide page, in characters."""


def first_sentences(html: str, limit: int = 160) -> str:
    """The first sentence of a rendered page, and those after it up to ``limit`` characters."""
    paragraph = _PARAGRAPH.search(html)
    if paragraph is None:
        return ""
    text = " ".join(unescape(_TAG.sub("", paragraph[1])).split())
    description, *others = _BETWEEN_SENTENCES.split(text)
    for sentence in others:
        if len(description) + 1 + len(sentence) > limit:
            break
        description = f"{description} {sentence}"
    return description


def with_slash(sitemap: str, site: str) -> str:
    """The sitemap, with a slash after the address of the site wherever it stands.

    ``mike`` builds a version at an address without a slash at its end, and the template of
    the sitemap joins the path of a page in another language to it: ``/1.1pt-BR/units/``.
    """
    address = site.rstrip("/")
    return re.sub(rf"{re.escape(address)}(?!/)", f"{address}/", sitemap)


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
    """List items written at the left margin, and list items written with an indentation.

    Those of a quotation too, whose margin is after its ``> ``.
    """
    outer = nested = 0
    for line in _prose(markdown):
        item = _ITEM.match(line.removeprefix("> "))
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


def wrapped_headings(markdown: str) -> list[int]:
    """Numbers of the lines that are a heading because a paragraph was wrapped there.

    ``(#81,`` at the end of a line and ``#85).`` at the start of the next one end the
    paragraph and make a heading of the rest: the renderer takes a line that begins with
    ``#`` for one, with or without a space after it, where GitHub wants a space. A heading
    that is meant has an empty line above it, or another heading.
    """
    lines = [line.removeprefix("> ") for line in _prose(markdown)]
    return [
        number
        for number, (above, line) in enumerate(itertools.pairwise(lines), start=2)
        if _HEADING.match(line) and above.strip() and not _HEADING.match(above)
    ]


def items_after_text(markdown: str) -> list[int]:
    """Numbers of the lines in which a list item begins after other text.

    ``for six days. - **The next entry.**`` is not a new item: it comes out as a dash in
    the middle of the one before it, and no count of items sees that. Only an item that
    begins in bold is known from a dash in a sentence.
    """
    return [
        number
        for number, line in enumerate(_prose(markdown), start=1)
        if _ITEM_AFTER_TEXT.search(line.removeprefix("> "))
    ]


_MARKER = re.compile(r"\[[A-Za-z][A-Za-z0-9]*\]_")
_EMPHASIS = re.compile(r"\[[A-Za-z][A-Za-z0-9]*\]</?em>")
_LINK = re.compile(r'href="#([^"]*ref-[^"]+)"')
_REFERENCES: dict[str, str] = {}
"""The page of each reference of the API pages: anchor and URL (of the language being built)."""
_ANCHOR = re.compile(r'<a id="(ref-[^"]+)"')
_CODE = re.compile(r"<(pre|code)\b.*?</\1>", re.DOTALL)
_ROLE = re.compile(r":(?:func|class|meth|attr|data|mod|exc|obj|const):")
_DIRECTIVE = re.compile(r"\.\. [a-z][a-z-]*::")
_ENTRY = re.compile(r'\bid="(rodlift(?:\.[^"]+)?)"')
_ENTRIES: set[str] = set()
"""The ids of the pages of the language being built that name an object of the package."""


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


def cross_reference_problems(html: str) -> list[str]:
    """Cross-references and directives of Sphinx that a rendered API page shows as text."""
    text = _CODE.sub("", html)
    problems = [f"the cross-reference {role} was left as text" for role in _ROLE.findall(text)]
    problems += [f"the directive {found} was left as text" for found in _DIRECTIVE.findall(text)]
    return problems


def missing_entries(exported: Mapping[str, str | None], entries: set[str]) -> list[str]:
    """The exported names whose entry is on no page.

    ``exported`` gives the path of the entry of each name (``mkdocs_citations.exports``),
    or None for a name that no page can show, and ``entries`` the ids of the pages.
    """
    return [name for name, path in exported.items() if path is None or path not in entries]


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


def on_page_markdown(markdown: str, page: Page, config: MkDocsConfig, files: Files) -> str:
    """Put in the file of the repository that a page shows, with the links of a page.

    The changelog links to a page as GitHub follows it, from the root of the repository:
    ``docs/upgrading.md``. From a page of the site it is ``upgrading.md``, and the build checks
    that the page and the heading exist.
    """
    root = Path(config.config_file_path).parent

    def shown(file: re.Match[str]) -> str:
        return (root / file["path"]).read_text(encoding="utf-8").replace("](docs/", "](")

    return _SNIPPET.sub(shown, markdown)


def on_page_content(html: str, page: Page, config: MkDocsConfig, files: Files) -> str:
    """Warn when the lists or the citations of a page do not come out as they are written."""
    source = page.markdown or ""
    name = page.file.src_uri
    description = page.meta.get("description") or first_sentences(html)
    page.meta["description"] = escape(description)  # the theme writes it as it is
    _ENTRIES.update(_ENTRY.findall(html))
    if _GENERATED.search(source):  # API pages: their lists come from the docstrings
        for problem in citation_problems(html) + cross_reference_problems(html):
            log.warning("%s: %s. See mkdocs_citations.py.", name, problem)
        for anchor in _ANCHOR.findall(html):
            _REFERENCES.setdefault(anchor, page.url)
        return html
    if not DESCRIPTION[0] <= len(description) <= DESCRIPTION[1]:
        log.warning(
            "%s: the description of the page has %d characters, and %d to %d are wanted: "
            "write one in the front matter of the page. It is now: %s",
            name, len(description), *DESCRIPTION, description,
        )  # fmt: skip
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
    for number in wrapped_headings(source):
        log.warning(
            "%s: line %d begins with '#' right after a line of text, which makes it a heading: "
            "wrap the paragraph elsewhere, or put an empty line before the heading.",
            name, number,
        )  # fmt: skip
    for number in items_after_text(source):
        log.warning(
            "%s: in line %d a list item begins after other text: begin it on a line of its own.",
            name, number,
        )  # fmt: skip
    return html


def on_nav(nav: Navigation, config: MkDocsConfig, files: Files) -> Navigation:
    """Forget the references and entries of the language that was built before this one."""
    _REFERENCES.clear()
    _ENTRIES.clear()
    return nav


def _exported(root: Path) -> dict[str, str | None]:
    """The path of the entry of each name of an ``__all__`` (``mkdocs_citations.exports``)."""
    import importlib.util  # noqa: PLC0415 - only the build needs them

    import griffe  # noqa: PLC0415

    spec = importlib.util.spec_from_file_location("mkdocs_citations", root / "mkdocs_citations.py")
    assert spec is not None
    assert spec.loader is not None
    citations = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(citations)
    package = griffe.load("rodlift", search_paths=[root / "src"])
    exported: dict[str, str | None] = citations.exports(package)
    return exported


def on_post_build(config: MkDocsConfig) -> None:
    """Warn of a name of an ``__all__`` whose entry is on no page."""
    exported = _exported(Path(config.config_file_path).parent)
    for name in missing_entries(exported, _ENTRIES):
        log.warning(
            "%s is in the __all__ of its module, and no page has its entry: give it a "
            "docstring, or a page if it is a module. See mkdocs_citations.py.",
            name,
        )


def external_files(config: MkDocsConfig) -> list[str]:
    """Style sheets and scripts of the configuration that come from another site."""
    listed = [str(item) for item in (*config.extra_css, *config.extra_javascript)]
    return [address for address in listed if address.startswith(("http://", "https://"))]


def with_integrity(html: str, hashes: Mapping[str, str]) -> str:
    """The page, with its hash on every tag that loads one of the files."""

    def hashed(tag: re.Match[str]) -> str:
        digest = hashes.get(tag["address"])
        if digest is None or " integrity=" in tag[0]:
            return tag[0]
        address = f'"{tag["address"]}"'
        return tag[0].replace(address, f'{address} integrity="{digest}" crossorigin="anonymous"')

    return _LOADED.sub(hashed, html)


def loaded_without_integrity(html: str, addresses: Iterable[str]) -> list[str]:
    """Those of the files that a page does not load with an integrity hash."""
    hashed = {tag["address"] for tag in _LOADED.finditer(html) if " integrity=" in tag[0]}
    return [address for address in addresses if address not in hashed]


def on_config(config: MkDocsConfig) -> MkDocsConfig:
    """Warn of a file from another site that has no integrity hash."""
    for address in external_files(config):
        if address not in INTEGRITY:
            log.warning(
                "%s is loaded from another site without an integrity hash: "
                "add its hash to INTEGRITY in mkdocs_hooks.py.",
                address,
            )
    return config


def on_pre_build(config: MkDocsConfig) -> None:
    """Warn where ruff, which formats the signatures of the API pages, is not installed."""
    if find_spec("ruff") is None:
        log.warning(
            "ruff is not installed: the signatures of the API pages are left on one line. "
            "ruff is in the dependency group docs, which uv sync installs."
        )


def _hashed(output: str, name: str, config: MkDocsConfig) -> str:
    """A page or a template with its hashes; a warning where a tag was not found."""
    output = with_integrity(output, INTEGRITY)
    known = [address for address in external_files(config) if address in INTEGRITY]
    for address in loaded_without_integrity(output, known):
        log.warning("%s: no <link> or <script> loads %s with its integrity hash.", name, address)
    return output


def on_post_page(output: str, page: Page, config: MkDocsConfig) -> str:
    """Send each citation to the page of its reference, and hash the files of other sites.

    A citation whose reference is on no page is a warning.
    """
    if _GENERATED.search(page.markdown or ""):
        output, missing = resolve_citations(output, page.url, _REFERENCES)
        for target in missing:
            log.warning(
                "%s: a citation links to #%s, which is on no page. See mkdocs_citations.py.",
                page.file.src_uri, target,
            )  # fmt: skip
    return _hashed(output, page.file.src_uri, config)


def on_post_template(output_content: str, template_name: str, config: MkDocsConfig) -> str:
    """The same for the pages of the theme that have no source, such as ``404.html``.

    And the addresses of the sitemap (:func:`with_slash`).
    """
    if template_name == "sitemap.xml" and config.site_url:
        return with_slash(output_content, config.site_url)
    if not template_name.endswith(".html"):
        return output_content
    return _hashed(output_content, template_name, config)
