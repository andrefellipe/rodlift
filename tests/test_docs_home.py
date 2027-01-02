"""The front door of the documentation: the home page, the menu and the README.

The examples and the figure of the home page are in ``test_docs_examples.py`` and in
``test_docs_figures.py``, as those of every page.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from rodlift.flow import available_correlations

ROOT = Path(__file__).resolve().parents[1]
# A source distribution holds the tests without the documentation.
pytestmark = pytest.mark.skipif(not (ROOT / "docs").is_dir(), reason="no docs folder")

_TITLE = re.compile(
    r'^(?P<indent> *)- "?(?P<title>[^":]+)"?:(?: (?P<page>\S+\.md))?$', re.MULTILINE
)
_TRANSLATED = re.compile(r"^ {12}(?P<title>[^:]+): (?P<translation>.+)$", re.MULTILINE)
_COUNTED = re.compile(
    r"\b(\d\d) (?:pressure-gradient )?(?:correlations|methods|correlações|métodos)\b"
)


def _menu() -> list[re.Match[str]]:
    """The entries of the menu, groups and pages, in their order."""
    text = (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    return list(_TITLE.finditer(text.partition("\nnav:\n")[2]))


def test_every_page_is_in_the_menu_once() -> None:
    pages = [entry["page"] for entry in _menu() if entry["page"]]
    docs = ROOT / "docs"
    found = {path.relative_to(docs).as_posix() for path in docs.rglob("*.md")}
    assert sorted(pages) == sorted(page for page in found if ".pt-BR." not in page)


def test_the_menu_of_the_portuguese_pages_is_in_portuguese() -> None:
    """Each title of the menu has its translation but those of the API pages, which are in
    English, and no translation is of a title that is gone."""
    text = (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    block = text.partition("nav_translations:\n")[2].partition("\n  - ")[0]
    translations = {entry["title"]: entry["translation"] for entry in _TRANSLATED.finditer(block)}
    assert len(translations) == len(block.splitlines())
    menu = _menu()
    groups = [i for i, entry in enumerate(menu) if entry["indent"] == "  "]
    api = next(i for i in groups if menu[i]["title"] == "API reference")
    after = next(i for i in groups if i > api)
    guides = {entry["title"] for entry in [*menu[: api + 1], *menu[after:]]}
    assert guides <= set(translations)
    assert set(translations) <= {entry["title"] for entry in menu}


@pytest.mark.parametrize(
    "page", ["README.md", *(f"docs/{name}.md" for name in ("index", "why", "scope", "validation"))]
)
def test_a_page_counts_the_correlations_that_there_are(page: str) -> None:
    """A smaller number is of some of them, such as the 13 methods of one row of a table."""
    total = len(available_correlations())
    pages = [ROOT / page, (ROOT / page).with_suffix(".pt-BR.md")]
    for path in pages[: 1 if page == "README.md" else 2]:
        counted = {int(number) for number in _COUNTED.findall(path.read_text(encoding="utf-8"))}
        assert {number for number in counted if number > 20} == {total}, path.name
