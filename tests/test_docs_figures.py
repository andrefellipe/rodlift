"""The figures of the guides, which are drawn when the documentation is built.

``mkdocs_figures.py`` runs the examples of a page and draws each figure from their
variables, in two colour schemes and two languages. The build itself draws the figures of
the real pages (``uv run mkdocs build --strict``); these tests hold the parts: what a
figure line is, which variables a figure sees, what a figure shows, and that the two
languages of a page ask for the same figures.

A figure is a plot of ``rodlift.plot`` in the colours of the site, with the name of every
line written at the line: the tests hold that its lines are those of the package, and
its texts those of the package in English and the words of the hook in Portuguese.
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

from rodlift import units
from rodlift.inflow import LinearIPR
from rodlift.nodal import NodalResult
from rodlift.rodpump import RodPumpResult, RodStringLoading, TorqueAnalysis, UnitRating
from rodlift.traverse import TraverseResult

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "mkdocs_figures.py"
# A source distribution holds the tests without the documentation, and the environment of
# the tests alone has Matplotlib, for the plots of the package, and not MkDocs.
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


METHODS = ("hagedorn_brown_modified", "beggs_brill", "duns_ros", "orkiszewski")


def _traverse(depth: Any, pressure: Any) -> TraverseResult:
    """A traverse of a vertical well with these nodes; no figure reads its segments."""
    none = np.zeros(depth.size - 1)
    return TraverseResult(
        distance=depth, elevation=-depth, pressure=pressure,
        temperature=np.full(depth.size, 320.0), holdup=none, regime=(), friction=none,
        elevation_gradient=none, acceleration=none, vsl=none, vsg=none, rho_l=none,
        rho_g=none, iterations=(), start="outlet",
    )  # fmt: skip


def _variables() -> dict[str, Any]:
    """Small results of the kinds that the figures draw, built by hand."""
    angle = np.linspace(0.0, 2.0 * np.pi, 73)[:-1]
    depth = np.linspace(0.0, 1000.0, 11)
    card = RodPumpResult(
        surface_position=1.0 - np.cos(angle),
        surface_load=3.0e4 + 1.0e4 * np.sin(angle),
        pump_position=0.9 * (1.0 - np.cos(angle)),
        pump_load=np.where(np.sin(angle) > 0.0, 5.0e3, 0.0),
        depth=depth,
        min_load=2.0e4 - 15.0 * depth,
        max_load=4.0e4 - 30.0 * depth,
        min_stress=5.0e7 - 4.0e4 * depth,
        max_stress=1.0e8 - 8.0e4 * depth,
        min_valve_spacing=0.1,
        pump_displacement=1.0e-3,
        liquid_rate=1.0e-3,
        discharge_pressure=1.0e7,
    )
    return {
        "profiles": {
            method: _traverse(depth, 1.0e6 + (9.0e3 + 500.0 * k) * depth)
            for k, method in enumerate(METHODS)
        },
        "result": card,
        "example": card,
        "published_peak": 9_000,
        "published_minimum": 4_500,
        "torque": TorqueAnalysis(
            theta=np.roll(angle, 5),
            net=np.roll(2.0e4 * np.sin(angle) + 5.0e3 * np.sin(3 * angle), 5),
            rod=np.roll(5.0e4 * np.sin(angle), 5),
            counterbalance=np.roll(-3.0e4 * np.sin(angle), 5),
            articulating=np.zeros(angle.size),
            peak=2.4e4,
            minimum=-2.4e4,
            cyclic_load_factor=1.2,
        ),
        "rating": UnitRating(torque_rating=1.25e4, structure_capacity=9.0e4, max_stroke=2.2),
        "rods_check": RodStringLoading(
            top_depth=np.array([0.0, 600.0]),
            max_stress=np.array([1.0e8, 5.2e7]),
            min_stress=np.array([5.0e7, 2.6e7]),
            allowable_stress=np.array([2.0e8, 1.8e8]),
            loading_percent=np.array([33.0, 17.0]),
            actual_service_factor=np.array([0.3, 0.15]),
            in_compression=(False, False),
        ),
        # The two curves meet at 0.0025 m³/s and 7.5 MPa.
        "inflow": LinearIPR(reservoir_pressure=2.0e7, productivity_index=2.0e-10),
        "outflow": lambda q: 5.0e6 + 1.0e9 * q,
        "r": NodalResult(rate=0.0025, pressure=7.5e6),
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


def test_the_two_languages_have_the_words_of_the_figures(figures: ModuleType) -> None:
    """English has the words that a figure adds to its plot, and Portuguese those and more."""
    english, portuguese = figures.WORDS["en"], figures.WORDS["pt"]
    assert set(english) < set(portuguese)  # the texts of the plots are the others
    for words in figures.WORDS.values():
        assert {f"alt_{name}" for name in figures.FIGURES} <= set(words)
        assert all(words.values())
    assert figures.texts(english, position="position_m", surface="surface") == {}
    assert figures.texts(portuguese, position="position_m", surface="surface") == {
        "position": "Posição, m",
        "surface": "Carta de superfície",
    }


def test_the_colours_are_the_checked_palette_in_its_order(figures: ModuleType) -> None:
    light, dark = figures.THEMES
    assert (light.name, dark.name) == ("light", "dark")
    assert light.series == ("#257de0", "#f47230", "#00b894", "#f2a600")
    assert dark.series == ("#338ced", "#e76624", "#00a888", "#d28e05")


NAMES = [
    "traverse",
    "cards",
    "torque",
    "rod_loading",
    "nodal",
    "handbook",
    "home_cards",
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
    assert float(np.max(surface.get_ydata())) == pytest.approx(4.0e4 / units.LBF)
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


def test_the_torque_of_the_second_guide_has_the_rating_of_the_gearbox(
    figures: ModuleType,
) -> None:
    variables, theme = _variables(), figures.THEMES[0]
    for language, written in (
        ("en", "rating of the gearbox: 12.5 kN·m"),
        ("pt", "capacidade do redutor: 12,5 kN·m"),
    ):
        words = figures.WORDS[language]
        without, figure = (
            figures.FIGURES[name](variables, words, theme)
            for name in ("torque", "simulation_torque")
        )
        rating = figure.axes[0].get_lines()[len(without.axes[0].get_lines()) :]
        assert [list(line.get_ydata()) for line in rating] == [[12.5, 12.5]]
        assert written in [text.get_text() for text in _texts(figure)]
        figures.plt.close(without)
        figures.plt.close(figure)


def test_the_rod_loading_has_depth_downwards_and_a_limit_for_each_section(
    figures: ModuleType,
) -> None:
    plt = figures.plt
    figure = figures.rod_loading(_variables(), figures.WORDS["en"], figures.THEMES[0])
    plot = figure.axes[0]
    low, high = plot.get_ylim()
    assert low > high  # the surface at the top
    highest, lowest, allowable = plot.get_lines()
    assert (plot.get_xlabel(), plot.get_ylabel()) == ("Stress, MPa", "Depth, m")
    assert float(highest.get_xdata()[0]) == pytest.approx(100.0)  # MPa
    assert float(lowest.get_xdata()[0]) == pytest.approx(50.0)
    assert list(allowable.get_xdata()) == pytest.approx([200.0, 200.0, 180.0, 180.0])
    assert list(allowable.get_ydata()) == [0.0, 600.0, 600.0, 1000.0]
    # The name of each line is at the line: at a depth of its own section, on the line.
    places = {text.get_text(): text.xy for text in _texts(figure)}
    assert places["Allowable stress"] == pytest.approx((200.0, 300.0))
    assert places["Minimum stress"] == pytest.approx((50.0 - 0.04 * 300.0, 300.0))
    assert places["Maximum stress"] == pytest.approx((100.0 - 0.08 * 800.0, 800.0))
    plt.close(figure)


def _same_lines(ours: Any, theirs: Any) -> bool:
    """Two lines have the same points, to the last bit."""
    return bool(
        np.array_equal(ours.get_xdata(), theirs.get_xdata())
        and np.array_equal(ours.get_ydata(), theirs.get_ydata())
    )


def test_a_figure_is_a_plot_of_the_package(figures: ModuleType) -> None:
    """Its lines, their names and the texts of its axes are what ``rodlift.plot`` draws.

    The call beside each figure is the one that a reader makes with the result of the
    page. The figure of the site has other colours, the names at the lines, and the lines
    that a page adds: the published loads of the handbook, the zero of the torque and the
    rating of the gearbox.
    """
    plot, plt = figures.rodlift.plot, figures.plt
    variables, words, theme = _variables(), figures.WORDS["en"], figures.THEMES[0]
    inflow, point = variables["inflow"], variables["r"]
    rates = np.linspace(0.02, 1.0, 120) * min(inflow.max_rate, 2.2 * point.rate)
    traverses = plot.traverse(
        variables["profiles"][METHODS[0]],
        units={"pressure": "MPa"},
        labels={"traverse": METHODS[0]},
    )
    for method in METHODS[1:]:
        plot.traverse(
            variables["profiles"][method],
            ax=traverses,
            units={"pressure": "MPa"},
            labels={"traverse": method},
        )
    calls = {
        "traverse": traverses,
        "cards": plot.cards(variables["result"], units={"force": "kN"}),
        "handbook": plot.cards(variables["example"], units={"length": "in", "force": "lbf"}),
        "torque": plot.torque(variables["torque"], units={"angle": "deg", "torque": "kN.m"}),
        "simulation_torque": plot.torque(
            variables["torque"], units={"angle": "deg", "torque": "kN.m"}
        ),
        "rod_loading": plot.rod_loading(
            variables["result"], variables["rods_check"], units={"stress": "MPa"}
        ),
        "nodal": plot.nodal(
            inflow,
            variables["outflow"],
            point,
            rates=rates,
            units={"liquid_rate": "m3/d", "pressure": "MPa"},
        ),
    }
    assert set(calls) == set(NAMES) - {"home_cards", "simulation_cards"}  # ``cards`` again
    for name, ax in calls.items():
        figure = figures.FIGURES[name](variables, words, theme)
        site = figure.axes[0]
        assert (site.get_xlabel(), site.get_ylabel()) == (ax.get_xlabel(), ax.get_ylabel()), name
        assert site.yaxis_inverted() == ax.yaxis_inverted(), name
        drawn = ax.get_lines()
        assert len(site.get_lines()) >= len(drawn) >= 2, name
        for ours, theirs in zip(site.get_lines(), drawn, strict=False):
            assert _same_lines(ours, theirs), name
        named = [str(line.get_label()) for line in drawn if line.get_marker() == "None"]
        legend = [text.get_text() for text in site.get_legend().get_texts()]
        assert legend == named, name  # the curves; the point has its numbers beside it
        plt.close(figure)


def test_the_portuguese_figures_have_a_text_of_their_own_for_every_text_of_a_plot(
    figures: ModuleType,
) -> None:
    plt = figures.plt
    same = {"Torque, kN·m", *METHODS}  # written alike in the two languages
    for name in NAMES:
        texts = []
        for language in ("en", "pt"):
            figure = figures.FIGURES[name](_variables(), figures.WORDS[language], figures.THEMES[0])
            plot = figure.axes[0]
            legend = [text.get_text() for text in plot.get_legend().get_texts()]
            texts.append([plot.get_xlabel(), plot.get_ylabel(), *legend])
            plt.close(figure)
        english, portuguese = texts
        assert len(english) == len(portuguese) >= 4, name
        for ours, theirs in zip(english, portuguese, strict=True):
            assert (ours == theirs) == (ours in same), (name, ours, theirs)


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
        "from rodlift.rodpump import RodPumpResult\n"
        "angle, none = np.linspace(0.0, 6.0, 30), np.zeros(1)\n"
        "result = RodPumpResult(\n"
        "    surface_position=np.cos(angle), surface_load=1.0e4 * np.sin(angle),\n"
        "    pump_position=np.cos(angle), pump_load=5.0e3 * np.sin(angle),\n"
        "    depth=none, min_load=none, max_load=none, min_stress=none, max_stress=none,\n"
        "    min_valve_spacing=0.1, pump_displacement=1.0e-3, liquid_rate=1.0e-3,\n"
        "    discharge_pressure=1.0e7,\n"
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
    # The second guide of the rod pump and the home page draw the cards as the first does.
    for name in ("home_cards", "simulation_cards"):
        assert figures.FIGURES[name] is figures.FIGURES["cards"]
