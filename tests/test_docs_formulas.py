"""The formulas of the documentation and the pages that state the equations.

The theory pages write their formulas in LaTeX, which KaTeX renders in the browser. A
test cannot run the browser; these hold what a formula needs to reach it: the renderer is
loaded before the script that calls it, a formula is written in the syntax that the
Markdown extension reads, and every theory page is in the navigation and names its
sources.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
THEORY = ROOT / "docs" / "theory"
# A source distribution holds the tests without the documentation.
pytestmark = pytest.mark.skipif(not THEORY.is_dir(), reason="no docs folder")

_CODE = re.compile(r"^```.*?^```[ \t]*$|`[^`\n]*`", re.MULTILINE | re.DOTALL)
_DISPLAY = re.compile(r"\$\$(.+?)\$\$", re.DOTALL)
_INLINE = re.compile(r"(?<![\\$])\$(?!\$)(.+?)(?<![\\$])\$(?!\$)", re.DOTALL)


def _pages() -> list[Path]:
    return sorted(THEORY.glob("*.md"))


def _formulas(text: str) -> tuple[list[str], str]:
    """The formulas of a page, and what is left of it without them and without code."""
    prose = _CODE.sub("", text)
    display = _DISPLAY.findall(prose)
    prose = _DISPLAY.sub("", prose)
    inline = _INLINE.findall(prose)
    return [*display, *inline], _INLINE.sub("", prose)


_WORDS = re.compile(r"\\(?:text|mathrm|operatorname)\{[^{}]*\}|\s+")


@pytest.mark.parametrize(
    "page", sorted(THEORY.glob("*.pt-BR.md")), ids=lambda page: page.name.removesuffix(".md")
)
def test_a_translation_has_the_formulas_of_its_page(page: Path) -> None:
    """All but their words, and in the notation of the English page: a point in a number."""
    english = page.with_name(page.name.replace(".pt-BR.md", ".md"))
    ours, theirs = (
        sorted(_WORDS.sub("", formula) for formula in _formulas(p.read_text(encoding="utf-8"))[0])
        for p in (page, english)
    )
    assert ours == theirs


def test_the_renderer_is_loaded_before_the_script_that_calls_it() -> None:
    config = (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    block = config[config.index("extra_javascript:") : config.index("extra_css:")]
    scripts = re.findall(r"^  - (\S+)", block, re.MULTILINE)
    assert [script.rsplit("/", 1)[-1] for script in scripts] == [
        "katex.min.js",
        "auto-render.min.js",
        "katex.js",
    ]
    assert (ROOT / "docs" / scripts[-1]).is_file()
    # The three files of one release of the renderer.
    versions = set(re.findall(r"katex@([0-9.]+)/", config))
    assert len(versions) == 1
    assert "pymdownx.arithmatex" in config


def test_the_script_renders_the_formulas_of_the_extension_only() -> None:
    script = (ROOT / "docs" / "javascripts" / "katex.js").read_text(encoding="utf-8")
    assert 'querySelectorAll(".arithmatex")' in script
    assert "renderMathInElement(element" in script
    assert "document$.subscribe" in script  # again after each page of instant navigation


def test_there_are_theory_pages() -> None:
    assert _pages()


@pytest.mark.parametrize("page", _pages(), ids=lambda path: path.stem)
def test_a_theory_page_is_in_the_navigation_and_names_its_sources(page: Path) -> None:
    config = (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    # A translation is the page of the navigation in another language, with its own menu
    # title under ``nav_translations``.
    translated = page.name.endswith(".pt-BR.md")
    assert f": theory/{page.name.replace('.pt-BR.md', '.md')}\n" in config
    text = page.read_text(encoding="utf-8")
    assert text.startswith("# ")
    references, limits = (
        ("Referências", "O que o modelo não faz")
        if translated
        else ("References", "What the model does not do")
    )
    assert f"\n## {references}\n" in text
    assert f"\n## {limits}\n" in text
    assert "```python\n" in text  # an equation checked against a result


@pytest.mark.parametrize("page", _pages(), ids=lambda path: path.stem)
def test_the_formulas_of_a_page_are_written_for_the_renderer(page: Path) -> None:
    formulas, prose = _formulas(page.read_text(encoding="utf-8"))
    assert formulas
    # Nothing of a formula is left outside the dollar signs.
    assert "$" not in prose, prose[max(prose.index("$") - 60, 0) : prose.index("$") + 60]
    assert re.search(r"\\(frac|left|right|rho|gamma|lambda)\b", prose) is None
    for formula in formulas:
        assert formula.strip(), "an empty formula"
        assert formula.count("{") == formula.count("}"), formula
        lefts = re.findall(r"\\left(?![a-zA-Z])", formula)
        rights = re.findall(r"\\right(?![a-zA-Z])", formula)
        assert len(lefts) == len(rights), formula
        # What KaTeX does not read: the environments and macros of a LaTeX document.
        assert re.search(r"\\(begin\{(equation|align|eqnarray)|label|ref|eqref)\b", formula) is None
        # A blank line ends a paragraph, and with it the formula.
        assert "\n\n" not in formula, formula
        # A line that begins with a sign and a space is a list item to Markdown, and to
        # the check of the lists that the build makes.
        assert re.search(r"\n *[-+*] ", formula) is None, formula


def test_the_reader_of_formulas_reads_what_it_should() -> None:
    text = 'A $x_1$ and `$not$`.\n\n$$\\frac{a}{b}$$\n\n```python\ncost = "$5"\n```\n'
    formulas, prose = _formulas(text)
    assert formulas == ["\\frac{a}{b}", "x_1"]
    assert "$" not in prose
