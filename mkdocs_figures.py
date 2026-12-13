"""Figures of the guides, drawn when the documentation is built (``hooks`` in ``mkdocs.yml``).

A guide shows code, and a figure of a guide is a plot of what that code computed. A line

    <!-- figure: cards -->

in a page stands for the figure ``cards``. When the site is built, the Python blocks of
the page are run in order, as ``tests/test_docs_examples.py`` runs them, and at each such
line the figure is drawn from the variables that the page has defined by then. So a
figure cannot show another well than the text beside it, and a change of the library
changes the figure with the next build.

Each figure is drawn four times: for the light and the dark colour scheme of the site,
and with the labels of each language. The files are SVG, written to a temporary folder
that MkDocs copies into the site; nothing is written into ``docs/``. The line in the page
is replaced by the two images of its language, of which the site shows the one of its
colour scheme.

The colours are a categorical palette whose order was checked for readers with a colour
vision deficiency, in both schemes. In the light scheme three of them have little contrast
with the page, so every line also carries its name at its end, besides the legend.
"""

from __future__ import annotations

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

if TYPE_CHECKING:
    from mkdocs.config.defaults import MkDocsConfig
    from mkdocs.structure.files import Files
    from mkdocs.structure.pages import Page

MARKER = re.compile(
    r"^(?P<indent>[ \t]*)<!-- figure: (?P<name>[a-z_0-9]+) -->[ \t]*$", re.MULTILINE
)
_FENCE = re.compile(r"^(?P<indent>[ \t]*)```python[ \t]*$")
_SKIP = "<!-- skip-test -->"

IN, LBF = 0.0254, 4.4482216152605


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

# The words of the figures, in the two languages of the guides.
WORDS: dict[str, dict[str, str]] = {
    "en": {
        "decimal_mark": ".",
        "pressure_mpa": "Pressure, MPa",
        "depth_m": "Depth, m",
        "position_m": "Position, m",
        "load_kn": "Load, kN",
        "surface": "Surface card",
        "pump": "Pump card",
        "crank": "Crank angle, degrees",
        "torque_knm": "Torque, kN·m",
        "net": "Net",
        "rod": "Rod load",
        "counterbalance": "Counterbalance",
        "rate": "Liquid rate, m³/d",
        "bottomhole_mpa": "Flowing bottomhole pressure, MPa",
        "inflow": "Inflow",
        "outflow": "Outflow",
        "operating_point": "operating point",
        "position_in": "Position, in",
        "load_lbf": "Load, lbf",
        "published_peak": "published peak load",
        "published_minimum": "published minimum load",
        "alt_traverse": "Pressure against depth in the well, for four correlations",
        "alt_cards": "Surface and pump dynamometer cards of the example",
        "alt_torque": "Gearbox torque over one turn of the crank",
        "alt_simulation_cards": "Surface and pump dynamometer cards of the simulation",
        "alt_simulation_torque": "Gearbox torque of the simulation over one turn of the crank",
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
        "rate": "Vazão de líquido, m³/d",
        "bottomhole_mpa": "Pressão de fluxo no fundo, MPa",
        "inflow": "Reservatório (IPR)",
        "outflow": "Coluna",
        "operating_point": "ponto de operação",
        "position_in": "Posição, in",
        "load_lbf": "Carga, lbf",
        "published_peak": "carga máxima publicada",
        "published_minimum": "carga mínima publicada",
        "alt_traverse": "Pressão ao longo da profundidade do poço, para quatro correlações",
        "alt_cards": "Cartas dinamométricas de superfície e de fundo do exemplo",
        "alt_torque": "Torque no redutor ao longo de uma volta da manivela",
        "alt_simulation_cards": "Cartas dinamométricas de superfície e de fundo da simulação",
        "alt_simulation_torque": "Torque no redutor da simulação ao longo de uma volta da manivela",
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
    examples are those that the page explains, and are not shown again.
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
        with warnings.catch_warnings():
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


def axes(theme: Theme, xlabel: str, ylabel: str, *, decimal_mark: str = ".") -> tuple[Figure, Axes]:
    """A figure with one plot in the colours of a theme: thin axes, a quiet grid."""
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
    plot.set_xlabel(xlabel, color=theme.text, fontsize=10)
    plot.set_ylabel(ylabel, color=theme.text, fontsize=10)
    return figure, plot


def legend(plot: Axes, theme: Theme, **where: Any) -> None:
    """The legend: the names in the colour of the text, beside a piece of each line."""
    box = plot.legend(frameon=False, fontsize=9, **where)
    for text in box.get_texts():
        text.set_color(theme.text)


def traverse(variables: dict[str, Any], words: dict[str, str], theme: Theme) -> Figure:
    """Pressure against depth for the correlations of ``profiles``."""
    profiles = variables["profiles"]
    figure, plot = axes(
        theme, words["pressure_mpa"], words["depth_m"], decimal_mark=words["decimal_mark"]
    )
    ends = []
    for colour, (method, result) in zip(theme.series, profiles.items(), strict=True):
        depth = result.elevation.max() - result.elevation
        plot.plot(result.pressure / 1e6, depth, color=colour, linewidth=2, label=method)
        ends.append((float(result.pressure[np.argmax(depth)]) / 1e6, method))
    plot.invert_yaxis()
    deepest = plot.get_ylim()[0]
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
    result: Any, words: dict[str, str], theme: Theme, *, length: float, force: float,
    xlabel: str, ylabel: str,
) -> tuple[Figure, Axes]:  # fmt: skip
    figure, plot = axes(theme, xlabel, ylabel, decimal_mark=words["decimal_mark"])
    for colour, name, position, load in (
        (theme.series[0], "surface", result.surface_position, result.surface_load),
        (theme.series[1], "pump", result.pump_position, result.pump_load),
    ):
        x = np.append(position, position[0]) / length
        y = np.append(load, load[0]) / force
        plot.plot(x, y, color=colour, linewidth=2, label=words[name])
        if name == "surface":  # above its highest point
            top = int(np.argmax(y))
            where, offset, side = (x[top], y[top]), (0, 6), "bottom"
        else:  # inside the card, under the middle of its top
            where, offset, side = (0.5 * (x.min() + x.max()), y.max()), (0, -6), "top"
        plot.annotate(
            words[name], where, xytext=offset, textcoords="offset points",
            ha="center", va=side, fontsize=9, color=theme.text,
        )  # fmt: skip
    legend(plot, theme, loc="lower left", ncols=2, bbox_to_anchor=(0.0, 1.04))
    figure.subplots_adjust(top=0.86, bottom=0.13)
    return figure, plot


def cards(variables: dict[str, Any], words: dict[str, str], theme: Theme) -> Figure:
    """The surface card and the pump card of ``result``."""
    figure, _ = _cards(
        variables["result"], words, theme, length=1.0, force=1.0e3,
        xlabel=words["position_m"], ylabel=words["load_kn"],
    )  # fmt: skip
    return figure


def handbook(variables: dict[str, Any], words: dict[str, str], theme: Theme) -> Figure:
    """The cards of ``example``, in the units of the handbook, with its published loads."""
    figure, plot = _cards(
        variables["example"], words, theme, length=IN, force=LBF,
        xlabel=words["position_in"], ylabel=words["load_lbf"],
    )  # fmt: skip
    # The name of each load on the side of its line that is inside the surface card.
    for load, name, offset, side in (
        (variables["published_peak"], "published_peak", -4, "top"),
        (variables["published_minimum"], "published_minimum", 4, "bottom"),
    ):
        plot.axhline(load, color=theme.secondary, linewidth=1.0, linestyle=(0, (4, 3)))
        plot.annotate(
            f"{words[name]}: {number(load, ',.0f', words)} lbf", (1.0, load),
            xycoords=("axes fraction", "data"),
            xytext=(-4, offset), textcoords="offset points", ha="right", va=side, fontsize=8,
            color=theme.secondary,
        )  # fmt: skip
    return figure


def torque(variables: dict[str, Any], words: dict[str, str], theme: Theme) -> Figure:
    """The net torque at the gearbox over the cycle, with its two parts."""
    analysis = variables["torque"]
    figure, plot = axes(
        theme, words["crank"], words["torque_knm"], decimal_mark=words["decimal_mark"]
    )
    order = np.argsort(analysis.theta)
    angle = np.degrees(analysis.theta)[order]
    late = angle > 240.0
    # Each line has its name where the other two leave room: the rod load above its peak,
    # the counterbalance under its trough, the net torque above its last crest.
    net, rod, balance = analysis.net[order], analysis.rod[order], analysis.counterbalance[order]
    for colour, name, values, at, above in (
        (theme.series[0], "net", net, int(np.argmax(np.where(late, net, -np.inf))), True),
        (theme.series[1], "rod", rod, int(np.argmax(rod)), True),
        (theme.series[2], "counterbalance", balance, int(np.argmin(balance)), False),
    ):
        y = values / 1.0e3
        plot.plot(angle, y, color=colour, linewidth=2, label=words[name])
        plot.annotate(
            words[name], (angle[at], y[at]), xytext=(0, 6 if above else -6),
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


def nodal(variables: dict[str, Any], words: dict[str, str], theme: Theme) -> Figure:
    """The inflow curve, the outflow curve and the operating point ``r``."""
    inflow, outflow, point = variables["inflow"], variables["outflow"], variables["r"]
    figure, plot = axes(
        theme, words["rate"], words["bottomhole_mpa"], decimal_mark=words["decimal_mark"]
    )
    rates = np.linspace(0.02, 1.0, 120) * min(inflow.max_rate, 2.2 * point.rate)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        needed = np.array([outflow(float(rate)) for rate in rates])
    delivered = np.asarray(inflow.pressure(rates))
    for colour, name, values in (
        (theme.series[0], "inflow", delivered),
        (theme.series[1], "outflow", needed),
    ):
        plot.plot(rates * 86400, values / 1e6, color=colour, linewidth=2, label=words[name])
        plot.annotate(
            words[name], (rates[-1] * 86400, values[-1] / 1e6), xytext=(5, 0),
            textcoords="offset points", ha="left", va="center", fontsize=9, color=theme.text,
        )  # fmt: skip
    x, y = point.rate * 86400, point.pressure / 1e6
    plot.plot([x], [y], "o", markersize=8, color=theme.text, markeredgecolor="none")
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


# The files of the figures are in one folder, so a name belongs to one page. The cards and
# the torque are drawn in two guides, under a name for each.
FIGURES: dict[str, Callable[[dict[str, Any], dict[str, str], Theme], Figure]] = {
    "traverse": traverse,
    "cards": cards,
    "torque": torque,
    "nodal": nodal,
    "handbook": handbook,
    "simulation_cards": cards,
    "simulation_torque": torque,
}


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


def render(markdown: str, language: str) -> dict[str, str]:
    """The figures of a page as SVG, by file name (``cards-en-light.svg``)."""
    files: dict[str, str] = {}
    with plt.rc_context({"font.family": "sans-serif"}):
        for name, variables in run_page(markdown).items():
            for theme in THEMES:
                figure = FIGURES[name](variables, WORDS[language], theme)
                files[f"{name}-{language}-{theme.name}.svg"] = svg(figure)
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
                (folder / "figures" / name).write_text(content, encoding="utf-8")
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
