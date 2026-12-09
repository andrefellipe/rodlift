"""Citations and pages of the API reference (``mkdocs_citations.py``, ``mkdocs_hooks.py``).

A docstring cites a source as ``[Name2000]_`` and lists it under *References*. When the
documentation is built, each citation becomes a link to its reference, and the build
fails when one cannot. These tests hold the same for the docstrings as they are, without
a build, and that every public module has a page.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).parent.parent
API = ROOT / "docs" / "api"

# A source distribution holds the tests without the documentation and its tools.
if not (ROOT / "mkdocs_hooks.py").is_file():
    pytest.skip("no documentation hooks", allow_module_level=True)


def load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, ROOT / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HOOKS = load("mkdocs_hooks")


# --------------------------------------------------------------------------- #
# The pages
# --------------------------------------------------------------------------- #
def public_modules() -> list[str]:
    """The public modules of the package, as ``rodlift.pvt.gas``."""
    source = ROOT / "src" / "rodlift"
    names = []
    for path in sorted(source.rglob("*.py")):
        parts = path.relative_to(source).with_suffix("").parts
        if any(part.startswith("_") for part in parts):
            continue
        names.append(".".join(("rodlift", *parts)))
    return names


def shown() -> dict[str, str]:
    """Each object that an API page shows, with the name of its page."""
    found: dict[str, str] = {}
    for page in sorted(API.glob("*.md")):
        for name in re.findall(r"^::: (\S+)$", page.read_text(encoding="utf-8"), re.MULTILINE):
            assert name not in found, f"{name} is on {found[name]} and on {page.name}"
            found[name] = page.name
    return found


def test_every_public_module_has_a_page() -> None:
    pages = shown()
    assert [name for name in public_modules() if name not in pages] == []


def test_a_page_shows_one_module() -> None:
    # One page for each module, so that a page is not a hundred headings long. The page of
    # a package may show the package besides.
    by_page: dict[str, list[str]] = {}
    for name, page in shown().items():
        by_page.setdefault(page, []).append(name)
    assert {page: names for page, names in by_page.items() if len(names) > 1} == {}


def test_every_page_is_in_the_navigation() -> None:
    navigation = (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    pages = sorted(page.name for page in API.glob("*.md"))
    assert [page for page in pages if f": api/{page}\n" not in navigation] == []


def test_the_overview_pages_link_every_page_of_their_package() -> None:
    for overview in ("rodpump", "traverse", "flow_correlations"):
        text = (API / f"{overview}.md").read_text(encoding="utf-8")
        pages = sorted(page.name for page in API.glob(f"{overview}_*.md"))
        assert len(pages) >= 4
        assert [page for page in pages if f"]({page})" not in text] == []


# --------------------------------------------------------------------------- #
# The check of the built pages
# --------------------------------------------------------------------------- #
ENTRY = '<li><a id="ref-rodlift.pvt.gas-Lee1966"></a><strong>[Lee1966]</strong> Lee (1966).</li>'
LINK = '<a href="#ref-rodlift.pvt.gas-Lee1966">[Lee1966]</a>'


def test_a_page_with_linked_citations_has_no_problem() -> None:
    assert HOOKS.citation_problems(f"<p>Lee et al. {LINK}, and {LINK}.</p><ul>{ENTRY}</ul>") == []


def test_a_marker_that_was_left_is_a_problem() -> None:
    problems = HOOKS.citation_problems("<p>Lee et al. [Lee1966]_ give it.</p>")
    assert problems == ["the citation marker [Lee1966]_ was not turned into a link"]


def test_a_marker_in_code_is_not_a_citation() -> None:
    html = "<p>Write <code>[Lee1966]_</code>.</p><pre><span>x = [Lee1966]_</span></pre>"
    assert HOOKS.citation_problems(html) == []


def test_a_marker_that_set_text_in_italics_is_a_problem() -> None:
    # What the pages had: two markers that are each followed by punctuation pair up.
    html = (
        "<p>Brill [BrillMukherjee1999]<em>, Secs. B.3, and Beggs [BrillBeggs1991]</em>, Sec. 2</p>"
    )
    assert HOOKS.citation_problems(html) == [
        "a citation marker opened or closed emphasis: [BrillMukherjee1999]<em>",
        "a citation marker opened or closed emphasis: [BrillBeggs1991]</em>",
    ]


def test_two_entries_with_one_anchor_are_a_problem() -> None:
    problems = HOOKS.citation_problems(f"<ul>{ENTRY}{ENTRY}</ul>")
    assert problems == ["two references of the page have the anchor ref-rodlift.pvt.gas-Lee1966"]


def test_a_citation_of_the_page_keeps_its_link() -> None:
    html = f"<p>{LINK}</p><ul>{ENTRY}</ul>"
    assert HOOKS.resolve_citations(html, "api/gas/", {}) == (html, [])


def test_a_citation_goes_to_the_page_of_its_reference() -> None:
    references = {"ref-rodlift.pvt.gas-Lee1966": "api/gas/"}
    html, missing = HOOKS.resolve_citations(f"<p>{LINK}</p>", "api/black_oil/", references)
    assert html == '<p><a href="../gas/#ref-rodlift.pvt.gas-Lee1966">[Lee1966]</a></p>'
    assert missing == []
    # The pages of the other language are one folder further down.
    references = {"ref-rodlift.pvt.gas-Lee1966": "pt-BR/api/gas/"}
    html, missing = HOOKS.resolve_citations(f"<p>{LINK}</p>", "pt-BR/api/black_oil/", references)
    assert 'href="../gas/#ref-rodlift.pvt.gas-Lee1966"' in html


def test_a_citation_without_a_reference_on_any_page_is_reported() -> None:
    html = f"<p>{LINK} and {LINK}</p>"
    assert HOOKS.resolve_citations(html, "api/black_oil/", {}) == (
        html,
        ["ref-rodlift.pvt.gas-Lee1966"],
    )


def test_a_link_that_was_given_the_name_of_its_object_is_reported() -> None:
    # A Markdown link in a docstring gets the name of the object in front of its target,
    # which is why the citations are written as HTML.
    html = '<a href="#rodlift.pvt.gas.z_factor--ref-rodlift.pvt.gas-Lee1966">[Lee1966]</a>'
    assert HOOKS.resolve_citations(html + ENTRY, "api/gas/", {})[1] == [
        "rodlift.pvt.gas.z_factor--ref-rodlift.pvt.gas-Lee1966"
    ]


@pytest.mark.parametrize(
    ("target", "page", "relative"),
    [
        ("api/gas/", "api/black_oil/", "../gas/"),
        ("api/gas/", "", "api/gas/"),
        ("api/gas/", "pt-BR/api/gas/", "../../../api/gas/"),
    ],
)
def test_the_way_from_one_page_to_another(target: str, page: str, relative: str) -> None:
    assert HOOKS.get_relative_url(target, page) == relative


# --------------------------------------------------------------------------- #
# The docstrings, rewritten as they are for the pages
# --------------------------------------------------------------------------- #
def test_a_citation_becomes_a_link_and_a_reference_an_entry() -> None:
    pytest.importorskip("griffe")
    citations = load("mkdocs_citations")
    text = """Viscosity from Lee et al. [Lee1966]_, as in [Other2000]_.

    References
    ----------
    .. [Lee1966] Lee, A.L. (1966). "The viscosity
       of natural gases."
    """
    linked, missing = citations.link_citations(
        text, lambda key: "rodlift.pvt.gas" if key == "Lee1966" else None
    )
    assert missing == ["Other2000"]
    assert 'Lee et al. <a href="#ref-rodlift.pvt.gas-Lee1966">[Lee1966]</a>, as in' in linked
    assert "as in \\[Other2000\\]." in linked
    listed = citations.list_references(linked, "rodlift.pvt.gas")
    assert '    - <a id="ref-rodlift.pvt.gas-Lee1966"></a>**\\[Lee1966\\]** Lee, A.L.' in listed
    assert '\n       of natural gases."\n' in listed
    assert citations.defined(text) == {"Lee1966"}
    assert citations.defined(listed) == set()


def test_every_citation_of_the_package_has_its_reference() -> None:
    griffe = pytest.importorskip("griffe")
    citations = load("mkdocs_citations")
    package = griffe.load("rodlift", search_paths=[ROOT / "src"])
    assert citations.rewrite(package) == []

    anchors: dict[str, set[str]] = {}
    links: list[tuple[str, str]] = []
    count = 0

    def read(item: object) -> None:
        nonlocal count
        docstring = getattr(item, "docstring", None)
        if docstring is not None:
            text = docstring.value
            assert citations.CITATION.search(text) is None, item
            assert citations.DEFINITION.search(text) is None, item
            found = re.findall(r'<a id="(ref-[^"]+)"', text)
            for anchor in found:
                module = anchor.removeprefix("ref-").rsplit("-", 1)[0]
                anchors.setdefault(module, set()).add(anchor)
            for target in re.findall(r'<a href="#(ref-[^"]+)"', text):
                links.append((item.path, target))  # type: ignore[attr-defined]
                count += 1
        for member in item.members.values():  # type: ignore[attr-defined]
            if not member.is_alias:
                read(member)

    read(package)
    every = set().union(*anchors.values())
    assert count > 250
    assert len(every) > 150
    assert [(path, target) for path, target in links if target not in every] == []

    # Rewriting again changes nothing: the pages are built once for each language.
    before = package["pvt.gas"].docstring.value
    assert citations.rewrite(package) == []
    assert package["pvt.gas"].docstring.value == before
