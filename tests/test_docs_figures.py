"""The figures of the guides, which are drawn when the documentation is built.

``mkdocs_figures.py`` runs the examples of a page and draws each figure from their
variables, in two colour schemes and two languages. The build itself draws the figures of
the real pages (``uv run mkdocs build --strict``); these tests hold the parts: what a
figure line is, which variables a figure sees, what a figure shows, and that the two
languages of a page ask for the same figures.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "mkdocs_figures.py"
# A source distribution holds the tests without the documentation, and the environment of
# the tests alone has neither Matplotlib nor MkDocs.
pytestmark = pytest.mark.skipif(not HOOK.is_file(), reason="no documentation")

PAGE = """\
# A page

```python
a = 1
```

<!-- figure: cards -->

<!-- skip-test -->
```python
a = "not run"
```

!!! note
    ```python
    b = a + 1
    ```

    <!-- figure: torque -->

```python
a = 3
```
"""


@pytest.fixture(scope="module")
def figures() -> ModuleType:
    pytest.importorskip("matplotlib")
    pytest.importorskip("mkdocs")
    spec = importlib.util.spec_from_file_location("mkdocs_figures", HOOK)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["mkdocs_figures"] = module  # the dataclass of the module looks itself up
    spec.loader.exec_module(module)
    return module


def _variables() -> dict[str, Any]:
    """Small results with the fields that the figures read."""
    angle = np.linspace(0.0, 2.0 * np.pi, 73)
    depth = np.linspace(0.0, 1000.0, 11)
    card = SimpleNamespace(
        surface_position=1.0 - np.cos(angle[:-1]),
        surface_load=3.0e4 + 1.0e4 * np.sin(angle[:-1]),
        pump_position=0.9 * (1.0 - np.cos(angle[:-1])),
        pump_load=5.0e3 * (np.sin(angle[:-1]) > 0.0),
    )
    methods = ("hagedorn_brown_modified", "beggs_brill", "duns_ros", "orkiszewski")
    return {
        "profiles": {
            method: SimpleNamespace(elevation=-depth, pressure=1.0e6 + (9.0e3 + 500.0 * k) * depth)
            for k, method in enumerate(methods)
        },
        "result": card,
        "example": card,
        "published_peak": 9_000,
        "published_minimum": 4_500,
        "torque": SimpleNamespace(
            theta=np.roll(angle[:-1], 5),
            net=np.roll(2.0e4 * np.sin(angle[:-1]) + 5.0e3 * np.sin(3 * angle[:-1]), 5),
            rod=np.roll(5.0e4 * np.sin(angle[:-1]), 5),
            counterbalance=np.roll(-3.0e4 * np.sin(angle[:-1]), 5),
        ),
        "inflow": SimpleNamespace(max_rate=0.003, pressure=lambda q: 2.0e7 * (1.0 - q / 0.003)),
        "outflow": lambda q: 5.0e6 + 1.0e9 * q,
        "r": SimpleNamespace(rate=0.0025, pressure=7.5e6),
    }


def _texts(figure: Any) -> list[Any]:
    """The texts written at the lines of a figure."""
    annotation = pytest.importorskip("matplotlib.text").Annotation
    return [child for child in figure.axes[0].get_children() if isinstance(child, annotation)]


def test_a_figure_sees_the_variables_of_the_blocks_above_it(figures: ModuleType) -> None:
    snapshots = figures.run_page(PAGE)
    assert list(snapshots) == ["cards", "torque"]
    assert snapshots["cards"]["a"] == 1
    assert "b" not in snapshots["cards"]
    assert (snapshots["torque"]["a"], snapshots["torque"]["b"]) == (1, 2)  # the skipped block


def test_a_figure_is_in_a_page_once(figures: ModuleType) -> None:
    with pytest.raises(AssertionError, match="cards is there twice"):
        figures.run_page("<!-- figure: cards -->\n\ntext\n\n<!-- figure: cards -->\n")


def test_a_figure_line_becomes_two_images_with_its_indentation(figures: ModuleType) -> None:
    page = figures.images(PAGE, "pt")
    assert "<!-- figure:" not in page
    alt = figures.WORDS["pt"]["alt_torque"]
    assert f"    ![{alt}](figures/torque-pt-light.svg#only-light)\n" in page
    assert f"    ![{alt}](figures/torque-pt-dark.svg#only-dark)\n" in page
    assert "\n![" + figures.WORDS["pt"]["alt_cards"] + "](figures/cards-pt-light.svg" in page
    assert figures.images("no figure here\n", "en") == "no figure here\n"


def test_the_language_of_a_page_is_in_its_name(figures: ModuleType) -> None:
    assert figures.language_of("getting-started.md") == "en"
    assert figures.language_of("getting-started.pt-BR.md") == "pt"


def test_the_two_languages_have_the_same_words(figures: ModuleType) -> None:
    assert set(figures.WORDS["en"]) == set(figures.WORDS["pt"])
    for words in figures.WORDS.values():
        assert {f"alt_{name}" for name in figures.FIGURES} <= set(words)
        assert all(words.values())


def test_the_colours_are_the_checked_palette_in_its_order(figures: ModuleType) -> None:
    light, dark = figures.THEMES
    assert (light.name, dark.name) == ("light", "dark")
    assert light.series == ("#257de0", "#f47230", "#00b894", "#f2a600")
    assert dark.series == ("#338ced", "#e76624", "#00a888", "#d28e05")


NAMES = [
    "traverse",
    "cards",
    "torque",
    "nodal",
    "handbook",
    "simulation_cards",
    "simulation_torque",
]


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("language", ["en", "pt"])
def test_every_line_has_its_colour_a_legend_and_its_name(
    figures: ModuleType, name: str, language: str
) -> None:
    plt = figures.plt
    to_hex = pytest.importorskip("matplotlib.colors").to_hex
    words = figures.WORDS[language]
    for theme in figures.THEMES:
        figure = figures.FIGURES[name](_variables(), words, theme)
        plot = figure.axes[0]
        legend = plot.get_legend()
        named = [text.get_text() for text in legend.get_texts()]
        series = [line for line in plot.get_lines() if line.get_label() in named]
        assert len(named) == len(series) >= 2
        # The colours in their fixed order, on lines of 2 points.
        assert [to_hex(line.get_color()) for line in series] == list(theme.series[: len(series)])
        assert all(line.get_linewidth() == 2 for line in series)
        # Every name is also written at its line, and no text has the colour of a line.
        written = [text.get_text() for text in _texts(figure)]
        assert all(any(label in text for text in written) for label in named), (named, written)
        inks = {to_hex(text.get_color()) for text in [*_texts(figure), *legend.get_texts()]}
        assert inks <= {theme.text, theme.secondary}
        assert len(figure.axes) == 1  # one plot with one pair of axes
        plt.close(figure)


def test_the_cards_are_closed_and_in_the_units_of_their_page(figures: ModuleType) -> None:
    plt = figures.plt
    variables, words, theme = _variables(), figures.WORDS["en"], figures.THEMES[0]
    figure = figures.cards(variables, words, theme)
    surface = figure.axes[0].get_lines()[0]
    x, y = surface.get_data()
    assert (x[0], y[0]) == (x[-1], y[-1])
    assert float(np.max(y)) == pytest.approx(40.0)  # kN
    assert figure.axes[0].get_xlabel() == "Position, m"
    plt.close(figure)

    figure = figures.handbook(variables, words, theme)
    surface = figure.axes[0].get_lines()[0]
    assert float(np.max(surface.get_ydata())) == pytest.approx(4.0e4 / figures.LBF)
    assert figure.axes[0].get_xlabel() == "Position, in"
    written = [text.get_text() for text in _texts(figure)]
    assert "published peak load: 9,000 lbf" in written
    assert "published minimum load: 4,500 lbf" in written
    plt.close(figure)


def test_the_traverse_has_depth_downwards_and_the_torque_in_the_order_of_the_angle(
    figures: ModuleType,
) -> None:
    plt = figures.plt
    variables, words, theme = _variables(), figures.WORDS["en"], figures.THEMES[1]
    figure = figures.traverse(variables, words, theme)
    low, high = figure.axes[0].get_ylim()
    assert low > high  # the wellhead at the top
    assert float(np.max(figure.axes[0].get_lines()[0].get_ydata())) == pytest.approx(1000.0)
    plt.close(figure)

    figure = figures.torque(variables, words, theme)
    angle = figure.axes[0].get_lines()[0].get_xdata()
    assert np.all(np.diff(angle) > 0.0)
    assert figure.axes[0].get_xlim() == (0.0, 360.0)
    plt.close(figure)


def test_the_operating_point_is_drawn_where_the_result_has_it(figures: ModuleType) -> None:
    plt = figures.plt
    figure = figures.nodal(_variables(), figures.WORDS["en"], figures.THEMES[0])
    point = figure.axes[0].get_lines()[2]
    assert point.get_xdata()[0] == pytest.approx(0.0025 * 86400)
    assert point.get_ydata()[0] == pytest.approx(7.5)
    assert any("216 m³/d, 7.5 MPa" in text.get_text() for text in _texts(figure))
    plt.close(figure)


def test_the_portuguese_figures_write_numbers_as_their_pages_do(figures: ModuleType) -> None:
    """A decimal comma and a full stop between thousands, in the notes and on the axes."""
    plt = figures.plt
    variables, words, theme = _variables(), figures.WORDS["pt"], figures.THEMES[0]
    figure = figures.nodal(variables, words, theme)
    assert any("216 m³/d, 7,5 MPa" in text.get_text() for text in _texts(figure))
    plt.close(figure)

    figure = figures.handbook(variables, words, theme)
    written = [text.get_text() for text in _texts(figure)]
    assert "carga máxima publicada: 9.000 lbf" in written
    assert "carga mínima publicada: 4.500 lbf" in written
    plt.close(figure)

    figure = figures.cards(variables, words, theme)
    figure.canvas.draw()
    ticks = [label.get_text() for label in figure.axes[0].get_xticklabels()]
    assert "0,50" in ticks
    assert not any("." in tick for tick in ticks)
    plt.close(figure)

    assert figures.number(18263.5, ",.1f", figures.WORDS["en"]) == "18,263.5"
    assert figures.number(18263.5, ",.1f", words) == "18.263,5"


def test_a_figure_is_the_same_file_in_every_build(figures: ModuleType) -> None:
    words, theme = figures.WORDS["en"], figures.THEMES[0]
    first = figures.svg(figures.cards(_variables(), words, theme))
    second = figures.svg(figures.cards(_variables(), words, theme))
    assert first == second
    assert first.lstrip().startswith("<?xml")
    assert "<svg" in first
    assert re.search(r"<dc:date>|<dc:creator>", first) is None


def test_the_build_gets_four_files_for_each_figure_of_a_page(
    figures: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files_of = pytest.importorskip("mkdocs.structure.files").Files
    docs = tmp_path / "docs"
    docs.mkdir()
    code = (
        "```python\n"
        "import numpy as np\n"
        "from types import SimpleNamespace\n"
        "angle = np.linspace(0.0, 6.0, 30)\n"
        "result = SimpleNamespace(\n"
        "    surface_position=np.cos(angle), surface_load=1.0e4 * np.sin(angle),\n"
        "    pump_position=np.cos(angle), pump_load=5.0e3 * np.sin(angle),\n"
        ")\n"
        "```\n\n<!-- figure: cards -->\n"
    )
    (docs / "guide.md").write_text(code, encoding="utf-8")
    (docs / "guide.pt-BR.md").write_text(code, encoding="utf-8")
    (docs / "other.md").write_text("# No figure\n", encoding="utf-8")
    monkeypatch.setattr(figures, "_DRAWN", {})
    monkeypatch.setattr(figures, "_FOLDER", [])
    config = SimpleNamespace(
        docs_dir=str(docs), site_dir=str(tmp_path / "site"), use_directory_urls=True
    )
    files = figures.on_files(files_of([]), config)
    expected = {
        f"figures/cards-{language}-{theme}.svg"
        for language in ("en", "pt")
        for theme in ("light", "dark")
    }
    assert {file.src_uri for file in files} == expected
    for file in files:
        assert Path(file.abs_src_path).read_text(encoding="utf-8").lstrip().startswith("<?xml")
        assert not Path(file.abs_src_path).is_relative_to(docs)
    # The second language of the site asks again, and nothing is drawn or added twice.
    again = figures.on_files(files, config)
    assert len(list(again)) == 4
    assert not (docs / "figures").exists()

    page = SimpleNamespace(file=SimpleNamespace(src_uri="guide.pt-BR.md"))
    markdown = figures.on_page_markdown(code, page, config, files)
    assert "(figures/cards-pt-dark.svg#only-dark)" in markdown

    folder = Path(next(iter(files)).abs_src_path).parents[1]
    figures.on_shutdown()
    assert not folder.exists()
    assert figures._DRAWN == {}


def _figure_lines(path: Path) -> list[str]:
    marker = re.compile(r"^[ \t]*<!-- figure: ([a-z_0-9]+) -->[ \t]*$", re.MULTILINE)
    return marker.findall(path.read_text(encoding="utf-8"))


def test_the_pages_ask_for_figures_that_exist_and_the_translations_for_the_same() -> None:
    known = set(NAMES)
    asked: set[str] = set()
    pages: dict[str, str] = {}
    for path in sorted((ROOT / "docs").glob("*.md")):
        lines = _figure_lines(path)
        assert set(lines) <= known, path.name
        asked |= set(lines)
        if ".pt-BR." in path.name:
            english = path.with_name(path.name.replace(".pt-BR.", "."))
            assert lines == _figure_lines(english), path.name
            continue
        # The files of the figures are in one folder: a name is asked for by one page.
        for name in lines:
            assert pages.setdefault(name, path.name) == path.name, name
    assert asked == known


def test_the_figures_of_the_pages_are_those_of_the_hook(figures: ModuleType) -> None:
    assert set(figures.FIGURES) == set(NAMES)
    # The second guide of the rod pump draws the cards and the torque as the first does.
    assert figures.FIGURES["simulation_cards"] is figures.FIGURES["cards"]
    assert figures.FIGURES["simulation_torque"] is figures.FIGURES["torque"]
