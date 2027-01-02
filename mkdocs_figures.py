"""Figures of the guides, drawn when the documentation is built (``hooks`` in ``mkdocs.yml``).

A guide shows code, and a figure of a guide is a plot of what that code computed. A line

    <!-- figure: cards -->

in a page stands for the figure ``cards``. When the site is built, the Python blocks of
the page are run in order, as ``tests/test_docs_examples.py`` runs them, and at each such
line the figure is drawn from the variables that the page has defined by then. So a
figure cannot show another well than the text beside it, and a change of the library
changes the figure with the next build.

A figure is a plot of ``rodlift.plot``: the lines that a reader gets from the same call,
on the same axes. What this file adds is the look of the site: its colours, the name of
every line written at the line, and the Portuguese texts of the pages in that language
(the English pages show the texts of the package).

Each figure is drawn four times: for the light and the dark colour scheme of the site,
and with the labels of each language. The files are SVG, written to a temporary folder
that MkDocs copies into the site; nothing is written into ``docs/``. The line in the page
is replaced by the two images of its language, of which the site shows the one of its
colour scheme.

The home page's figure is also the picture that a chat or a social network shows beside a
link to any page, as a PNG with the name of the package (``preview``), and the tags that name
it are given here to the template ``overrides/main.html``.

The colours are a categorical palette whose order was checked for readers with a colour
vision deficiency, in both schemes. In the light scheme three of them have little contrast
with the page, so every line also carries its name at its end, besides the legend.
"""

from __future__ import annotations

import contextlib
import html
import io
import re
import tempfile
import textwrap
import warnings
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import matplotlib

matplotlib.use("svg")

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.ticker import ScalarFormatter
from mkdocs.structure.files import File

import rodlift.plot
from rodlift.units import from_si

if TYPE_CHECKING:
    from matplotlib.lines import Line2D
    from mkdocs.config.defaults import MkDocsConfig
    from mkdocs.structure.files import Files
    from mkdocs.structure.nav import Navigation
    from mkdocs.structure.pages import Page
    from mkdocs.utils.templates import TemplateContext

MARKER = re.compile(
    r"^(?P<indent>[ \t]*)<!-- figure: (?P<name>[a-z_0-9]+) -->[ \t]*$", re.MULTILINE
)
_FENCE = re.compile(r"^(?P<indent>[ \t]*)```python[ \t]*$")
_SKIP = "<!-- skip-test -->"


@dataclass(frozen=True)
class Theme:
    """The colours of one colour scheme of the site."""

    name: str
    text: str
    secondary: str
    grid: str
    series: tuple[str, str, str, str]


THEMES = (
    Theme("light", "#191919", "#666666", "#d9d9d9", ("#257de0", "#f47230", "#00b894", "#f2a600")),
    Theme("dark", "#efefef", "#9c9c9c", "#4a4a4a", ("#338ced", "#e76624", "#00a888", "#d28e05")),
)

# The words of the figures, in the two languages of the guides. The English pages show a
# plot with the texts of the package, so English has only the words that a figure adds to
# its plot. Portuguese has those, and a text of its own for every text of a plot.
WORDS: dict[str, dict[str, str]] = {
    "en": {
        "decimal_mark": ".",
        "operating_point": "operating point",
        "published_peak": "published peak load",
        "published_minimum": "published minimum load",
        "rating": "rating of the gearbox",
        "alt_traverse": "Pressure against depth in the well, for four correlations",
        "alt_cards": "Surface and pump dynamometer cards of the example",
        "alt_torque": "Gearbox torque over one turn of the crank",
        "alt_rod_loading": "Highest and lowest stress along the rod string, with its limits",
        "alt_simulation_cards": "Surface and pump dynamometer cards of the simulation",
        "alt_simulation_torque": "Gearbox torque of the simulation, and the rating of the gearbox",
        "alt_home_cards": "Surface and pump dynamometer cards of a rod pump",
        "alt_nodal": "Inflow and outflow curves and their intersection",
        "alt_handbook": "Cards of Example 4.12 of the handbook, with its published loads",
    },
    "pt": {
        "pressure_mpa": "Pressão, MPa",
        "depth_m": "Profundidade, m",
        "decimal_mark": ",",
        "position_m": "Posição, m",
        "load_kn": "Carga, kN",
        "surface": "Carta de superfície",
        "pump": "Carta de fundo",
        "crank": "Ângulo da manivela, graus",
        "torque_knm": "Torque, kN·m",
        "net": "Líquido",
        "rod": "Carga das hastes",
        "counterbalance": "Contrabalanceio",
        "stress_mpa": "Tensão, MPa",
        "maximum_stress": "Tensão máxima",
        "minimum_stress": "Tensão mínima",
        "allowable_stress": "Tensão admissível",
        "rate": "Vazão de líquido, m³/d",
        "bottomhole_mpa": "Pressão de fluxo no fundo, MPa",
        "inflow": "Reservatório (IPR)",
        "outflow": "Coluna",
        "operating_point": "ponto de operação",
        "position_in": "Posição, in",
        "load_lbf": "Carga, lbf",
        "published_peak": "carga máxima publicada",
        "published_minimum": "carga mínima publicada",
        "rating": "capacidade do redutor",
        "alt_traverse": "Pressão ao longo da profundidade do poço, para quatro correlações",
        "alt_cards": "Cartas dinamométricas de superfície e de fundo do exemplo",
        "alt_torque": "Torque no redutor ao longo de uma volta da manivela",
        "alt_rod_loading": "Tensões máxima e mínima ao longo da coluna de hastes, com seus limites",
        "alt_simulation_cards": "Cartas dinamométricas de superfície e de fundo da simulação",
        "alt_simulation_torque": "Torque no redutor da simulação, e a capacidade do redutor",
        "alt_home_cards": "Cartas dinamométricas de superfície e de fundo de um bombeio mecânico",
        "alt_nodal": "Curvas do reservatório e da coluna e o ponto em que se cruzam",
        "alt_handbook": "Cartas do Exemplo 4.12 do manual, com as cargas publicadas",
    },
}


# --------------------------------------------------------------------------- #
# The code of a page
# --------------------------------------------------------------------------- #
def run_page(markdown: str) -> dict[str, dict[str, Any]]:
    """Run the Python blocks of a page, and return its variables at each figure line.

    The blocks run in order in one namespace, and a block after a ``<!-- skip-test -->``
    line is not run: the rules of ``tests/test_docs_examples.py``. The warnings of the
    examples are those that the page explains, and what they print is on the page: the build
    shows neither again.
    """
    lines = markdown.splitlines()
    namespace: dict[str, Any] = {"__name__": "__guide__"}
    snapshots: dict[str, dict[str, Any]] = {}
    index = 0
    while index < len(lines):
        marker = MARKER.match(lines[index])
        if marker is not None:
            assert marker["name"] not in snapshots, f"the figure {marker['name']} is there twice"
            snapshots[marker["name"]] = dict(namespace)
            index += 1
            continue
        fence = _FENCE.match(lines[index])
        if fence is None:
            index += 1
            continue
        start = index
        index += 1
        body = []
        while index < len(lines) and lines[index].strip() != "```":
            body.append(lines[index])
            index += 1
        index += 1
        before = [line.strip() for line in lines[:start] if line.strip()]
        if before and before[-1] == _SKIP:
            continue
        with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
            warnings.simplefilter("ignore")
            exec(
                compile(textwrap.dedent("\n".join(body)), f"<block at line {start + 1}>", "exec"),
                namespace,
            )
    return snapshots


# --------------------------------------------------------------------------- #
# Drawing
# --------------------------------------------------------------------------- #
def number(value: float, spec: str, words: dict[str, str]) -> str:
    """``value`` formatted by ``spec`` with the marks of the language: 18,263.5 or 18.263,5."""
    text = format(value, spec)
    return text if words["decimal_mark"] == "." else text.translate(str.maketrans(",.", ".,"))


class _DecimalComma(ScalarFormatter):
    """The numbers of an axis with a decimal comma, as the Portuguese pages write them."""

    def __call__(self, x: float, pos: int | None = None) -> str:
        return str(super().__call__(x, pos)).replace(".", ",")


def texts(words: dict[str, str], **names: str) -> dict[str, str]:
    """The texts of a plot that a language has words for, by the names that the plot takes.

    ``position="position_m"`` gives the text ``position`` of the plot the words
    ``position_m``. English has no words for the texts of a plot, and shows it with those
    of the package.
    """
    return {name: words[word] for name, word in names.items() if word in words}


def axes(theme: Theme, *, decimal_mark: str = ".") -> tuple[Figure, Axes]:
    """A figure with one empty plot in the colours of a theme: thin axes, a quiet grid."""
    figure, plot = plt.subplots(figsize=(6.6, 4.0))
    if decimal_mark == ",":
        plot.xaxis.set_major_formatter(_DecimalComma())
        plot.yaxis.set_major_formatter(_DecimalComma())
    figure.patch.set_alpha(0.0)
    plot.patch.set_alpha(0.0)
    for side in ("top", "right"):
        plot.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        plot.spines[side].set_color(theme.secondary)
        plot.spines[side].set_linewidth(0.8)
    plot.grid(True, color=theme.grid, linewidth=0.6)
    plot.set_axisbelow(True)
    plot.tick_params(colors=theme.secondary, labelsize=9, width=0.8)
    for label in (plot.xaxis.label, plot.yaxis.label):  # the plot writes their texts
        label.set_color(theme.text)
        label.set_fontsize(10)
    return figure, plot


def painted(line: Line2D, colour: str) -> tuple[Any, Any]:
    """Give a line of a plot a colour of the theme and the width of the figures.

    Returns the points of the line, in the units of the axes.
    """
    line.set_color(colour)
    line.set_linewidth(2)
    return line.get_xdata(), line.get_ydata()


def level(plot: Axes, theme: Theme, value: float, text: str, **where: Any) -> None:
    """A dashed line across the plot at a value that the page gives, and its name."""
    plot.axhline(value, color=theme.secondary, linewidth=1.0, linestyle=(0, (4, 3)))
    plot.annotate(
        text, (1.0, value), xycoords=("axes fraction", "data"), textcoords="offset points",
        ha="right", fontsize=8, color=theme.secondary, **where,
    )  # fmt: skip


def legend(plot: Axes, theme: Theme, **where: Any) -> None:
    """The legend: the names in the colour of the text, beside a piece of each line."""
    box = plot.legend(frameon=False, fontsize=9, **where)
    for text in box.get_texts():
        text.set_color(theme.text)


def traverse(variables: dict[str, Any], words: dict[str, str], theme: Theme) -> Figure:
    """Pressure against depth for the correlations of ``profiles``."""
    profiles = variables["profiles"]
    figure, plot = axes(theme, decimal_mark=words["decimal_mark"])
    named = texts(words, pressure="pressure_mpa", depth="depth_m")
    ends = []
    for colour, (method, result) in zip(theme.series, profiles.items(), strict=True):
        rodlift.plot.traverse(
            result, ax=plot, units={"pressure": "MPa"}, labels=named | {"traverse": method}
        )
        pressure, depth = painted(plot.get_lines()[-1], colour)
        ends.append((float(pressure[np.argmax(depth)]), method))
    deepest = plot.get_ylim()[0]  # the plot has the depth downwards
    # The names under the ends of the lines, in the order of their pressures, each one
    # line lower than the one before, so that two ends close together stay apart.
    for place, (pressure, method) in enumerate(sorted(ends)):
        plot.annotate(
            method, (pressure, deepest), xytext=(3, -6 - 12 * place), textcoords="offset points",
            ha="right", va="top", fontsize=8, color=theme.text,
            arrowprops={"arrowstyle": "-", "color": theme.secondary, "linewidth": 0.6,
                        "shrinkA": 0, "shrinkB": 0, "relpos": (1.0, 0.5)},
        )  # fmt: skip
    plot.xaxis.set_label_position("top")
    plot.xaxis.tick_top()
    plot.spines["top"].set_visible(True)
    plot.spines["top"].set_color(theme.secondary)
    plot.spines["top"].set_linewidth(0.8)
    plot.spines["bottom"].set_visible(False)
    legend(plot, theme, loc="upper right")
    figure.subplots_adjust(bottom=0.19, top=0.88)
    return figure


def _cards(
    result: Any, words: dict[str, str], theme: Theme, *, length: str, force: str
) -> tuple[Figure, Axes]:
    """The two cards of a simulation in the units named, each with its name at the card."""
    figure, plot = axes(theme, decimal_mark=words["decimal_mark"])
    named = texts(
        words, position=f"position_{length}", load=f"load_{force.lower()}",
        surface="surface", pump="pump",
    )  # fmt: skip
    rodlift.plot.cards(result, ax=plot, units={"length": length, "force": force}, labels=named)
    surface, pump = plot.get_lines()
    for colour, card in ((theme.series[0], surface), (theme.series[1], pump)):
        x, y = painted(card, colour)
        if card is surface:  # above its highest point
            top = int(np.argmax(y))
            where, offset, side = (x[top], y[top]), (0, 6), "bottom"
        else:  # inside the card, under the middle of its top
            where, offset, side = (0.5 * (x.min() + x.max()), y.max()), (0, -6), "top"
        plot.annotate(
            card.get_label(), where, xytext=offset, textcoords="offset points",
            ha="center", va=side, fontsize=9, color=theme.text,
        )  # fmt: skip
    legend(plot, theme, loc="lower left", ncols=2, bbox_to_anchor=(0.0, 1.04))
    figure.subplots_adjust(top=0.86, bottom=0.13)
    return figure, plot


def cards(variables: dict[str, Any], words: dict[str, str], theme: Theme) -> Figure:
    """The surface card and the pump card of ``result``."""
    figure, _ = _cards(variables["result"], words, theme, length="m", force="kN")
    return figure


def preview(variables: dict[str, Any], words: dict[str, str]) -> Figure:
    """The picture of a link: the name of the package above the two cards of ``result``.

    It is shown small and on any ground, so the figure is small for its text, and white.
    """
    figure, plot = _cards(variables["result"], words, THEMES[0], length="m", force="kN")
    figure.set_size_inches(PREVIEW_WIDTH / PREVIEW_DPI, PREVIEW_HEIGHT / PREVIEW_DPI)
    figure.patch.set(facecolor="white", alpha=1.0)
    figure.subplots_adjust(left=0.1, right=0.96, bottom=0.17, top=0.76)
    plot.get_legend().remove()  # each card has its name
    figure.text(0.1, 0.84, "rodlift", fontsize=24, fontweight="bold", color=THEMES[0].text)
    return figure


def handbook(variables: dict[str, Any], words: dict[str, str], theme: Theme) -> Figure:
    """The cards of ``example``, in the units of the handbook, with its published loads."""
    figure, plot = _cards(variables["example"], words, theme, length="in", force="lbf")
    # The name of each load on the side of its line that is inside the surface card.
    for load, name, offset, side in (
        (variables["published_peak"], "published_peak", -4, "top"),
        (variables["published_minimum"], "published_minimum", 4, "bottom"),
    ):
        text = f"{words[name]}: {number(load, ',.0f', words)} lbf"
        level(plot, theme, load, text, xytext=(-4, offset), va=side)
    return figure


def torque(variables: dict[str, Any], words: dict[str, str], theme: Theme) -> Figure:
    """The net torque at the gearbox over the cycle, with its two parts."""
    figure, plot = axes(theme, decimal_mark=words["decimal_mark"])
    named = texts(
        words, angle="crank", torque="torque_knm",
        net="net", rod="rod", counterbalance="counterbalance",
    )  # fmt: skip
    rodlift.plot.torque(
        variables["torque"], ax=plot, units={"angle": "deg", "torque": "kN.m"}, labels=named
    )
    lines = plot.get_lines()
    assert len(lines) == 3, "the figure has no place for the torque of an articulating inertia"
    # Each line has its name where the other two leave room: the net torque above its last
    # crest, the rod load above its peak, the counterbalance under its trough.
    places = ("last crest", "peak", "trough")
    for colour, part, place in zip(theme.series[:3], lines, places, strict=True):
        angle, y = painted(part, colour)
        if place == "last crest":
            at = int(np.argmax(np.where(angle > 240.0, y, -np.inf)))
        else:
            at = int(np.argmax(y) if place == "peak" else np.argmin(y))
        above = place != "trough"
        plot.annotate(
            part.get_label(), (angle[at], y[at]), xytext=(0, 6 if above else -6),
            textcoords="offset points", ha="center", va="bottom" if above else "top",
            fontsize=9, color=theme.text,
        )  # fmt: skip
    plot.axhline(0.0, color=theme.secondary, linewidth=0.8)
    plot.set_xlim(0.0, 360.0)
    plot.set_xticks(range(0, 361, 60))
    plot.margins(y=0.12)
    legend(plot, theme, loc="lower left", ncols=3, bbox_to_anchor=(0.0, 1.04))
    figure.subplots_adjust(top=0.86, bottom=0.13)
    return figure


def simulation_torque(variables: dict[str, Any], words: dict[str, str], theme: Theme) -> Figure:
    """The figure ``torque``, with the torque that the gearbox of ``rating`` is rated at."""
    figure = torque(variables, words, theme)
    (plot,) = figure.axes
    limit = from_si(variables["rating"].torque_rating, "kN.m")
    text = f"{words['rating']}: {number(limit, '.1f', words)} kN·m"
    level(plot, theme, limit, text, xytext=(-4, 9), va="bottom")
    return figure


def rod_loading(variables: dict[str, Any], words: dict[str, str], theme: Theme) -> Figure:
    """The stresses along the rods of ``result``, with the allowable ones of ``rods_check``."""
    figure, plot = axes(theme, decimal_mark=words["decimal_mark"])
    named = texts(
        words, stress="stress_mpa", depth="depth_m",
        maximum="maximum_stress", minimum="minimum_stress", allowable="allowable_stress",
    )  # fmt: skip
    rodlift.plot.rod_loading(
        variables["result"], variables["rods_check"], ax=plot, units={"stress": "MPa"},
        labels=named,
    )  # fmt: skip
    highest, lowest, allowable = plot.get_lines()
    ends = allowable.get_ydata()  # of each section, top first
    top, bottom = 0.5 * (ends[0] + ends[1]), 0.5 * (ends[-2] + ends[-1])
    # Each name beside its line, on the side where the other lines leave room: the highest
    # stress on the right at the middle of the bottom section, where its limit is furthest;
    # the lowest stress and the allowable one on the left at the middle of the top section.
    for colour, line, depth, right in (
        (theme.series[0], highest, bottom, True),
        (theme.series[1], lowest, top, False),
        (theme.series[2], allowable, top, False),
    ):
        stress, depths = painted(line, colour)
        plot.annotate(
            line.get_label(), (float(np.interp(depth, depths, stress)), depth),
            xytext=(6 if right else -6, 0), textcoords="offset points",
            ha="left" if right else "right", va="center", fontsize=9, color=theme.text,
        )  # fmt: skip
    legend(plot, theme, loc="lower left", ncols=3, bbox_to_anchor=(0.0, 1.04))
    figure.subplots_adjust(top=0.86, bottom=0.13)
    return figure


def nodal(variables: dict[str, Any], words: dict[str, str], theme: Theme) -> Figure:
    """The inflow curve, the outflow curve and the operating point ``r``."""
    inflow, outflow, point = variables["inflow"], variables["outflow"], variables["r"]
    figure, plot = axes(theme, decimal_mark=words["decimal_mark"])
    named = texts(words, rate="rate", pressure="bottomhole_mpa", inflow="inflow", outflow="outflow")
    # The curves up to a little more than twice the rate of the point, where they meet.
    rates = np.linspace(0.02, 1.0, 120) * min(inflow.max_rate, 2.2 * point.rate)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        rodlift.plot.nodal(
            inflow, outflow, point, rates=rates, ax=plot,
            units={"liquid_rate": "m3/d", "pressure": "MPa"}, labels=named,
        )  # fmt: skip
    delivered, needed, marker = plot.get_lines()  # a page shows a point that was found
    for colour, curve in ((theme.series[0], delivered), (theme.series[1], needed)):
        rate, pressure = painted(curve, colour)
        plot.annotate(
            curve.get_label(), (rate[-1], pressure[-1]), xytext=(5, 0),
            textcoords="offset points", ha="left", va="center", fontsize=9, color=theme.text,
        )  # fmt: skip
    # The point in the colour of the text, with its numbers beside it and not in the legend.
    marker.set(markersize=8, color=theme.text, markeredgecolor="none", label="_nolegend_")
    (x,), (y,) = marker.get_xdata(), marker.get_ydata()
    plot.annotate(
        f"{words['operating_point']}\n{number(x, '.0f', words)} m³/d, "
        f"{number(y, '.1f', words)} MPa", (x, y), xytext=(8, 12),
        textcoords="offset points", ha="left", va="bottom", fontsize=9, color=theme.text,
    )  # fmt: skip
    plot.set_xlim(left=0.0)
    plot.set_xlim(right=1.22 * float(rates[-1]) * 86400)
    legend(plot, theme, loc="upper right")
    figure.subplots_adjust(bottom=0.13)
    return figure


# The files of the figures are in one folder, so a name belongs to one page. The cards are
# drawn in two guides and on the home page, under a name for each.
FIGURES: dict[str, Callable[[dict[str, Any], dict[str, str], Theme], Figure]] = {
    "traverse": traverse,
    "cards": cards,
    "torque": torque,
    "rod_loading": rod_loading,
    "nodal": nodal,
    "handbook": handbook,
    "home_cards": cards,
    "simulation_cards": cards,
    "simulation_torque": simulation_torque,
}


PREVIEW_WIDTH, PREVIEW_HEIGHT, PREVIEW_DPI = 1200, 630, 200
"""The size of the picture of a link in pixels, and its dots per inch."""


def png(figure: Figure) -> bytes:
    """A figure as a PNG that is the same in every build."""
    buffer = io.BytesIO()
    figure.savefig(buffer, format="png", dpi=PREVIEW_DPI, metadata={"Software": None})
    plt.close(figure)
    return buffer.getvalue()


def svg(figure: Figure) -> str:
    """A figure as SVG text that is the same in every build."""
    buffer = io.StringIO()
    with plt.rc_context({"svg.hashsalt": "rodlift", "svg.fonttype": "path"}):
        figure.savefig(buffer, format="svg", metadata={"Date": None, "Creator": None})
    plt.close(figure)
    return buffer.getvalue()


def language_of(name: str) -> str:
    """The language of a page, from its file name."""
    return "pt" if ".pt-BR." in name else "en"


def render(markdown: str, language: str) -> dict[str, bytes]:
    """The figures of a page as SVG, by file name (``cards-en-light.svg``).

    The home page has the picture of a link besides, ``preview-en.png``.
    """
    files: dict[str, bytes] = {}
    with plt.rc_context({"font.family": "sans-serif"}):
        for name, variables in run_page(markdown).items():
            for theme in THEMES:
                figure = FIGURES[name](variables, WORDS[language], theme)
                files[f"{name}-{language}-{theme.name}.svg"] = svg(figure).encode("utf-8")
            if name == "home_cards":
                files[f"preview-{language}.png"] = png(preview(variables, WORDS[language]))
    return files


def images(markdown: str, language: str) -> str:
    """A page with each figure line replaced by its two images, light and dark."""

    def replace(match: re.Match[str]) -> str:
        name, indent = match["name"], match["indent"]
        alt = WORDS[language][f"alt_{name}"]
        return "\n".join(
            f"{indent}![{alt}](figures/{name}-{language}-{theme.name}.svg#only-{theme.name})"
            for theme in THEMES
        )

    return MARKER.sub(replace, markdown)


# --------------------------------------------------------------------------- #
# The build
# --------------------------------------------------------------------------- #
_DRAWN: dict[str, list[str]] = {}
_FOLDER: list[tempfile.TemporaryDirectory[str]] = []


def on_files(files: Files, config: MkDocsConfig) -> Files:
    """Draw the figures of every page that has a figure line, and add them to the site.

    The files are in a folder of their own beside ``docs/``, as those of a theme are: the
    plugin of the translations reads every file of ``docs/`` as a page or its translation.
    """
    if not _FOLDER:
        _FOLDER.append(tempfile.TemporaryDirectory(prefix="rodlift-figures-"))
    folder = Path(_FOLDER[0].name)
    for path in sorted(Path(config.docs_dir).glob("*.md")):
        markdown = path.read_text(encoding="utf-8")
        if MARKER.search(markdown) is None:
            continue
        if path.name not in _DRAWN:  # the site is built once for each language
            drawn = render(markdown, language_of(path.name))
            (folder / "figures").mkdir(exist_ok=True)
            for name, content in drawn.items():
                (folder / "figures" / name).write_bytes(content)
            _DRAWN[path.name] = sorted(drawn)
        for name in _DRAWN[path.name]:
            uri = f"figures/{name}"
            if files.get_file_from_path(uri) is None:
                files.append(File(uri, str(folder), config.site_dir, config.use_directory_urls))
    return files


def on_shutdown() -> None:
    """Remove the folder of the figures, once the site of every language is written."""
    while _FOLDER:
        _FOLDER.pop().cleanup()
    _DRAWN.clear()


def on_page_markdown(markdown: str, page: Page, config: MkDocsConfig, files: Files) -> str:
    """Put the images in the place of the figure lines."""
    return images(markdown, language_of(page.file.src_uri))


def link_tags(page: Page, config: MkDocsConfig) -> dict[str, str]:
    """What a chat or a social network shows of a link to a page (https://ogp.me)."""
    language = language_of(page.file.src_uri)
    home = page.file.src_uri.partition(".")[0] == "index"
    return {
        "og:type": "website",
        "og:site_name": config.site_name,
        "og:title": config.site_name if home else html.unescape(str(page.title)),
        "og:description": html.unescape(page.meta["description"]),
        "og:url": str(page.canonical_url),
        "og:image": f"{str(config.site_url).rstrip('/')}/figures/preview-{language}.png",
        "og:image:width": str(PREVIEW_WIDTH),
        "og:image:height": str(PREVIEW_HEIGHT),
        "og:image:alt": WORDS[language]["alt_home_cards"],
    }


def on_page_context(
    context: TemplateContext, page: Page, config: MkDocsConfig, nav: Navigation
) -> TemplateContext:
    """Give the template the tags of a link to the page."""
    return {**context, "link_tags": link_tags(page, config)}
