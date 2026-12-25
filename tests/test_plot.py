"""The plots of ``rodlift.plot``: what each one draws, in which units, and what it refuses.

The module implements no method, so no test here has a published number. The tests hold
identities: the data of each line are the arrays of the result, in the units that were
asked for; a plot draws on the ``Axes`` that it is given and returns it; the operating
point lies on both curves. And they hold properties: a result of each kind, of any size
and with any numbers, is drawn without a warning and with finite limits of the axes.

No image is compared. The lines of a plot are read from its ``Axes``, and a figure is
rendered by the Agg backend only to see that it can be (issue #118).
"""

from __future__ import annotations

import dataclasses
import functools
import importlib.util
import io
import math
import subprocess
import sys
from collections.abc import Callable
from typing import Any, Final, get_args

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

# Matplotlib comes with the extra: pip install "rodlift[plot]". The group of the tests
# names it, and in CI a step of the jobs ``test`` imports it, so that these tests cannot
# skip themselves there unseen (tests/test_ci_configuration.py).
pytest.importorskip("matplotlib")

import matplotlib

matplotlib.use("Agg")  # no window: the figures of pyplot are drawn in memory

import matplotlib.pyplot as plt
from cycler import cycler
from matplotlib.axes import Axes
from matplotlib.figure import Figure

from rodlift import plot, units
from rodlift._kinds import kind_of
from rodlift.exceptions import InvalidInputError
from rodlift.inflow import LinearIPR, VogelIPR
from rodlift.nodal import NodalResult, NodalStatus, operating_point, tubing_outflow
from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    CrankCounterbalance,
    DiagnosticResult,
    Pump,
    PumpingUnit,
    RodPumpResult,
    RodSection,
    RodString,
    RodStringLoading,
    TorqueAnalysis,
    Tubing,
    diagnose,
    rod_string_loading,
    simulate,
    torque_analysis,
)
from rodlift.traverse import Pipe, TraverseResult, pressure_traverse
from rodlift.typing import FloatArray
from rodlift.units import UNITS_BY_KIND

IN: Final = 0.0254
RODS: Final = RodString(
    (RodSection(length=600.0, diameter=0.875 * IN), RodSection(length=400.0, diameter=0.75 * IN)),
    polished_rod_diameter=1.25 * IN,
)
UNIT: Final = PumpingUnit(
    geometry="class_i",
    a=111.0 * IN,
    c=96.05 * IN,
    p=114.0 * IN,
    r=37.0 * IN,
    k=151.34 * IN,
    i=96.0 * IN,
    strokes_per_minute=8.0,
)
FLUID: Final = BlackOil(api=30.0, gas_sg=0.75, gor=20.0, water_cut=0.3)
WELL: Final = Pipe.vertical_well(depth=1500.0, diameter=0.062)
RESULT: Final = simulate(
    RODS,
    Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True),
    Pump(plunger_diameter=1.5 * IN, dead_space=0.5),
    UNIT,
    FLUID,
    intake_pressure=1.5e6,
    wellhead_pressure=1.0e6,
    pump_temperature=330.0,
    surface_temperature=300.0,
    damping_viscosity=0.01,
    points_per_cycle=240,
)
LOADING: Final = rod_string_loading(RESULT)
DIAGNOSED: Final = diagnose(
    RODS,
    RESULT.surface_position,
    RESULT.surface_load,
    strokes_per_minute=8.0,
    discharge_pressure=RESULT.discharge_pressure,
    wellhead_pressure=1.0e6,
)
TORQUE: Final = torque_analysis(RESULT, UNIT, CrankCounterbalance(max_moment=3.0e4))
TRAVERSE: Final = pressure_traverse(
    WELL,
    FLUID,
    liquid_rate=100 / 86400,
    pressure=1.0e6,
    start="outlet",
    inlet_temperature=340.0,
    outlet_temperature=300.0,
)
INFLOW: Final = VogelIPR(reservoir_pressure=1.6e7, max_rate_undamaged=300 / 86400)


def outflow(rate: float) -> float:
    """The pressure that a well needs at its bottom, Pa: it rises with the rate, m³/s."""
    return 6.0e6 + 2.0e9 * rate


POINT: Final = operating_point(INFLOW, outflow)

# Each plot of what was computed above, to be given the other arguments.
PLOTS: Final[dict[str, Callable[..., Axes]]] = {
    "cards": functools.partial(plot.cards, RESULT),
    "rod_loading": functools.partial(plot.rod_loading, RESULT, LOADING),
    "traverse": functools.partial(plot.traverse, TRAVERSE),
    "nodal": functools.partial(plot.nodal, INFLOW, outflow, POINT),
    "torque": functools.partial(plot.torque, TORQUE),
}
NAMES: Final = list(PLOTS)
# The two axes of each plot, horizontal first: the name of its text, its English text
# and the kind of quantity whose units it takes.
AXES: Final[dict[str, tuple[tuple[str, str, str], tuple[str, str, str]]]] = {
    "cards": (("position", "Position", "length"), ("load", "Load", "force")),
    "rod_loading": (("stress", "Stress", "stress"), ("depth", "Depth", "length")),
    "traverse": (("pressure", "Pressure", "pressure"), ("depth", "Depth", "length")),
    "nodal": (
        ("rate", "Liquid rate", "liquid_rate"),
        ("pressure", "Flowing bottomhole pressure", "pressure"),
    ),
    "torque": (("angle", "Crank angle", "angle"), ("torque", "Torque", "torque")),
}
# The lines of each plot, in their order: the name of the text of each and the text.
LINES: Final[dict[str, dict[str, str]]] = {
    "cards": {"surface": "Surface card", "pump": "Pump card"},
    "rod_loading": {
        "maximum": "Maximum stress",
        "minimum": "Minimum stress",
        "allowable": "Allowable stress",
    },
    "traverse": {},
    "nodal": {"inflow": "Inflow", "outflow": "Outflow", "operating_point": "Operating point"},
    "torque": {"net": "Net", "rod": "Rod load", "counterbalance": "Counterbalance"},
}
SI: Final = {
    "length": "m",
    "force": "N",
    "stress": "Pa",
    "pressure": "Pa",
    "liquid_rate": "m³/s",
    "angle": "rad",
    "torque": "N·m",
}
PNG: Final = b"\x89PNG\r\n\x1a\n"


def _data(ax: Axes, index: int) -> tuple[FloatArray, FloatArray]:
    """The points of one line of a plot."""
    line = ax.get_lines()[index]
    return np.asarray(line.get_xdata(), dtype=float), np.asarray(line.get_ydata(), dtype=float)


def _names(ax: Axes) -> list[str]:
    return [str(line.get_label()) for line in ax.get_lines()]


def _legend(ax: Axes) -> list[str]:
    legend = ax.get_legend()
    return [] if legend is None else [text.get_text() for text in legend.get_texts()]


def _closed(values: FloatArray) -> FloatArray:
    return np.append(values, values[0])


# --------------------------------------------------------------------------- #
# The Axes
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("name", NAMES)
def test_a_plot_draws_on_the_axes_given_and_returns_it(name: str) -> None:
    ax = Figure().add_subplot()
    assert PLOTS[name](ax=ax) is ax
    assert len(ax.get_lines()) == max(len(LINES[name]), 1)
    # A second plot on the same axes adds its lines to those that are there.
    assert PLOTS[name](ax=ax) is ax
    assert len(ax.get_lines()) == 2 * max(len(LINES[name]), 1)


@pytest.mark.parametrize("name", NAMES)
def test_a_plot_draws_on_the_axes_of_pyplot(name: str) -> None:
    figure, (left, right) = plt.subplots(1, 2)
    try:
        assert PLOTS[name](ax=right) is right
        assert not left.get_lines()
        assert right.get_lines()
        assert plt.get_fignums() == [figure.number]
    finally:
        plt.close(figure)


@pytest.mark.parametrize("name", NAMES)
def test_without_axes_a_plot_makes_a_figure_and_leaves_none_open(name: str) -> None:
    open_before = plt.get_fignums()
    ax = PLOTS[name]()
    assert isinstance(ax, Axes)
    assert ax.figure.axes == [ax]
    assert PLOTS[name]().figure is not ax.figure  # a figure for each call
    assert plt.get_fignums() == open_before  # pyplot knows of none of them
    written = io.BytesIO()
    figure = ax.figure
    assert isinstance(figure, Figure)
    figure.savefig(written, format="png")  # the Agg backend draws it
    assert written.getvalue().startswith(PNG)


@pytest.mark.parametrize("name", NAMES)
def test_the_axes_are_in_si_units_and_their_texts_in_english(name: str) -> None:
    ax = PLOTS[name]()
    (_, horizontal, kind_x), (_, vertical, kind_y) = AXES[name]
    assert ax.get_xlabel() == f"{horizontal}, {SI[kind_x]}"
    assert ax.get_ylabel() == f"{vertical}, {SI[kind_y]}"
    assert _names(ax)[: len(LINES[name])] == list(LINES[name].values())
    assert _legend(ax) == list(LINES[name].values())


def test_a_plot_sets_no_style() -> None:
    """The colours and the widths are those of Matplotlib, or of the style of the caller."""
    colours = matplotlib.rcParams["axes.prop_cycle"].by_key()["color"]
    for name in NAMES:
        lines = PLOTS[name]().get_lines()
        assert [line.get_color() for line in lines] == colours[: len(lines)], name
        assert {line.get_linewidth() for line in lines} == {matplotlib.rcParams["lines.linewidth"]}
    style: Any = {"axes.prop_cycle": cycler(color=["#111111", "#222222", "#333333"])}
    with matplotlib.rc_context({**style, "lines.linewidth": 3.0, "font.size": 7.0}):
        for name in NAMES:
            ax = PLOTS[name]()
            lines = ax.get_lines()
            assert [line.get_color() for line in lines] == style["axes.prop_cycle"].by_key()[
                "color"
            ][: len(lines)]
            assert {line.get_linewidth() for line in lines} == {3.0}
            assert ax.xaxis.label.get_fontsize() == 7.0


# --------------------------------------------------------------------------- #
# The data of the lines
# --------------------------------------------------------------------------- #
def test_the_cards_are_the_two_cards_of_a_simulation_each_closed() -> None:
    ax = plot.cards(RESULT)
    assert _names(ax) == ["Surface card", "Pump card"]
    for index, (position, load) in enumerate(
        ((RESULT.surface_position, RESULT.surface_load), (RESULT.pump_position, RESULT.pump_load))
    ):
        x, y = _data(ax, index)
        assert np.array_equal(x, _closed(position))
        assert np.array_equal(y, _closed(load))
        assert (x[0], y[0]) == (x[-1], y[-1])
    assert not ax.yaxis_inverted()


def test_the_cards_of_a_diagnosis_are_its_pump_card_and_the_surface_card_given() -> None:
    alone = plot.cards(DIAGNOSED)
    assert _names(alone) == _legend(alone) == ["Pump card"]
    x, y = _data(alone, 0)
    assert np.array_equal(x, _closed(DIAGNOSED.pump_position))
    assert np.array_equal(y, _closed(DIAGNOSED.pump_load))
    # The card that was diagnosed is not kept in the result: it is given again, as lists
    # or as arrays, and drawn first.
    both = plot.cards(
        DIAGNOSED,
        surface_position=RESULT.surface_position.tolist(),
        surface_load=RESULT.surface_load,
    )
    assert _names(both) == _legend(both) == ["Surface card", "Pump card"]
    x, y = _data(both, 0)
    assert np.array_equal(x, _closed(RESULT.surface_position))
    assert np.array_equal(y, _closed(RESULT.surface_load))
    assert np.array_equal(_data(both, 1)[0], _closed(DIAGNOSED.pump_position))


def test_the_rod_loading_is_the_stresses_of_the_result_and_the_limit_of_each_section() -> None:
    ax = plot.rod_loading(RESULT, LOADING)
    assert _names(ax) == ["Maximum stress", "Minimum stress", "Allowable stress"]
    for index, stress in enumerate((RESULT.max_stress, RESULT.min_stress)):
        x, y = _data(ax, index)
        assert np.array_equal(x, stress)
        assert np.array_equal(y, RESULT.depth)
    # Two sections: each from its top to the top of the next, the last to the pump.
    assert LOADING.top_depth.tolist() == [0.0, 600.0]
    first, second = LOADING.allowable_stress.tolist()
    x, y = _data(ax, 2)
    assert x.tolist() == [first, first, second, second]
    assert y.tolist() == [0.0, 600.0, 600.0, 1000.0]
    assert ax.yaxis_inverted()  # the depth grows downwards
    assert float(np.max(RESULT.max_stress)) < min(first, second)  # a string within its limits


def test_the_rod_loading_of_a_diagnosis() -> None:
    loading = rod_string_loading(DIAGNOSED, RODS)
    ax = plot.rod_loading(DIAGNOSED, loading)
    assert np.array_equal(_data(ax, 0)[0], DIAGNOSED.max_stress)
    assert np.array_equal(_data(ax, 1)[1], DIAGNOSED.depth)
    assert _data(ax, 2)[1].tolist() == [0.0, 600.0, 600.0, 1000.0]


def test_the_traverse_is_the_pressure_of_each_node_against_its_depth() -> None:
    ax = plot.traverse(TRAVERSE)
    x, y = _data(ax, 0)
    assert np.array_equal(x, TRAVERSE.pressure)
    assert np.array_equal(y, 1500.0 - TRAVERSE.elevation)
    assert (float(np.min(y)), float(np.max(y))) == (0.0, 1500.0)
    assert float(x[np.argmin(y)]) == 1.0e6  # the wellhead, where the pressure was given
    assert ax.yaxis_inverted()
    assert _legend(ax) == []  # one line needs no name


def test_traverses_drawn_on_the_same_axes_line_up_and_are_named_in_a_legend() -> None:
    upward = pressure_traverse(
        WELL,
        FLUID,
        liquid_rate=100 / 86400,
        pressure=TRAVERSE.pressure[0],  # from the bottom, with the pressure found there
        inlet_temperature=340.0,
        outlet_temperature=300.0,
    )
    assert (TRAVERSE.start, upward.start) == ("outlet", "inlet")
    ax = plot.traverse(TRAVERSE, labels={"traverse": "from the wellhead"})
    assert plot.traverse(upward, ax=ax, labels={"traverse": "from the bottom"}) is ax
    assert _legend(ax) == ["from the wellhead", "from the bottom"]
    assert ax.yaxis_inverted()  # still: the second plot did not turn the axis back
    for index in (0, 1):
        _, depth = _data(ax, index)
        assert (float(np.min(depth)), float(np.max(depth))) == (0.0, 1500.0)
    # A third one without a name is not in the legend, and leaves it as it is.
    plot.traverse(TRAVERSE, ax=ax)
    assert len(ax.get_lines()) == 3
    assert _legend(ax) == ["from the wellhead", "from the bottom"]


def test_the_depth_of_a_traverse_is_below_its_highest_node() -> None:
    """Of a traverse that stopped on its way up, that node is where it stopped."""
    stopped = pressure_traverse_that_stops()
    assert not stopped.complete
    assert stopped.start == "inlet"
    reached = float(np.max(stopped.elevation))
    assert 0.0 < reached < 1500.0
    _, depth = _data(plot.traverse(stopped), 0)
    assert np.array_equal(depth, reached - stopped.elevation)


def pressure_traverse_that_stops() -> TraverseResult:
    """A traverse from the bottom of the well whose pressure falls to that of the air."""
    with pytest.warns(Warning, match="atmospher"):
        return pressure_traverse(
            WELL,
            FLUID,
            liquid_rate=100 / 86400,
            pressure=5.0e6,
            inlet_temperature=340.0,
            outlet_temperature=300.0,
        )


def test_the_nodal_curves_are_the_two_functions_at_the_rates_of_the_search() -> None:
    ax = plot.nodal(INFLOW, outflow, POINT)
    assert _names(ax) == ["Inflow", "Outflow", "Operating point"]
    rates = [INFLOW.max_rate * (i + 1) / 40 for i in range(40)]  # as operating_point scans
    for index, curve in enumerate((INFLOW.pressure, outflow)):
        x, y = _data(ax, index)
        assert x.tolist() == rates  # to the last bit
        assert y.tolist() == [float(curve(float(rate))) for rate in x]
    # The last one is the maximum rate of the inflow, as the search rounds it.
    assert _data(ax, 0)[0][-1] == pytest.approx(INFLOW.max_rate, rel=1e-15)
    assert not ax.yaxis_inverted()


def test_the_operating_point_lies_on_both_curves() -> None:
    assert POINT.status == "ok"
    marker = plot.nodal(INFLOW, outflow, POINT).get_lines()[2]
    (rate,), (pressure,) = (np.asarray(values, dtype=float) for values in marker.get_data())
    assert (rate, pressure) == (POINT.rate, POINT.pressure)
    assert (marker.get_marker(), marker.get_linestyle()) == ("o", "None")
    assert float(INFLOW.pressure(float(rate))) == pressure
    # Within what operating_point calls a meeting of the curves: 100 times its tolerance.
    assert abs(outflow(float(rate)) - pressure) <= 100 * 1e-6 * INFLOW.reservoir_pressure
    # In other units the point is still on the curves that are drawn: between their two
    # points on either side of it.
    ax = plot.nodal(INFLOW, outflow, POINT, units={"liquid_rate": "bbl/d", "pressure": "psig"})
    (x,), (y,) = (np.asarray(values, dtype=float) for values in ax.get_lines()[2].get_data())
    for index in (0, 1):
        rates, pressures = _data(ax, index)
        assert float(np.interp(x, rates, pressures)) == pytest.approx(y, rel=2e-3)


@pytest.mark.parametrize("status", [each for each in get_args(NodalStatus) if each != "ok"])
def test_a_result_that_is_not_ok_has_the_curves_and_no_point(status: NodalStatus) -> None:
    flows = status == "no_flow"
    result = NodalResult(
        rate=0.0 if flows else math.nan,
        pressure=INFLOW.reservoir_pressure if flows else math.nan,
        status=status,
    )
    ax = plot.nodal(INFLOW, outflow, result)
    assert _names(ax) == _legend(ax) == ["Inflow", "Outflow"]


def test_the_nodal_curves_are_drawn_at_the_rates_given_once_each() -> None:
    asked: dict[str, list[float]] = {"inflow": [], "outflow": []}

    class Counted:
        """An inflow relationship of a user's own, which takes one rate at a time."""

        reservoir_pressure = INFLOW.reservoir_pressure
        max_rate = INFLOW.max_rate

        def rate(self, pressure: float) -> float:
            return float(INFLOW.rate(pressure))

        def pressure(self, rate: float) -> float:
            assert type(rate) is float
            asked["inflow"].append(rate)
            return float(INFLOW.pressure(rate))

    def needed(rate: float) -> float:
        assert type(rate) is float
        asked["outflow"].append(rate)
        return math.nan if rate > 2.0e-3 else outflow(rate)  # no value at the high rates

    rates = [2.5e-3, 5.0e-4, 1.0e-3]  # as they are given: not sorted
    ax = plot.nodal(Counted(), needed, POINT, rates=rates)  # type: ignore[arg-type]
    assert asked == {"inflow": rates, "outflow": rates}
    x, y = _data(ax, 1)
    assert x.tolist() == rates
    assert math.isnan(y[0])  # a gap in the curve
    assert y[1:].tolist() == [outflow(5.0e-4), outflow(1.0e-3)]
    asked["inflow"].clear()
    asked["outflow"].clear()
    plot.nodal(Counted(), needed, POINT)  # type: ignore[arg-type]
    assert len(asked["inflow"]) == len(asked["outflow"]) == 40


def test_the_curve_of_a_tubing_is_drawn_without_a_warning() -> None:
    """What its traverses report is the search's to keep, and no warning of a plot."""
    tubing = tubing_outflow(
        WELL,
        FLUID,
        wellhead_pressure=1.0e6,
        bottomhole_temperature=340.0,
        surface_temperature=300.0,
        segments=20,
    )
    point = operating_point(INFLOW, tubing, points=10)
    assert point.status == "ok"
    ax = plot.nodal(INFLOW, tubing, point, rates=np.linspace(0.2, 1.0, 5) * INFLOW.max_rate)
    assert np.all(np.isfinite(_data(ax, 1)[1]))
    assert len(ax.get_lines()) == 3


def test_the_torque_is_the_net_torque_and_its_parts_in_the_order_of_the_angle() -> None:
    ax = plot.torque(TORQUE)
    assert _names(ax) == ["Net", "Rod load", "Counterbalance"]  # no inertia was given
    assert not np.any(TORQUE.articulating)
    for index, part in enumerate((TORQUE.net, TORQUE.rod, TORQUE.counterbalance)):
        x, y = _data(ax, index)
        assert np.array_equal(x, TORQUE.theta)  # a card of a unit begins after its bottom
        assert np.array_equal(y, part)
    # A cycle whose points begin elsewhere is drawn from the smallest angle on.
    turned = TorqueAnalysis(
        **{
            f.name: np.roll(getattr(TORQUE, f.name), 57)
            if isinstance(getattr(TORQUE, f.name), np.ndarray)
            else getattr(TORQUE, f.name)
            for f in dataclasses.fields(TORQUE)
        }
    )
    assert float(turned.theta[0]) > float(turned.theta[-1])
    again = plot.torque(turned)
    for index in range(3):
        assert np.array_equal(_data(again, index)[0], TORQUE.theta)
        assert np.array_equal(_data(again, index)[1], _data(ax, index)[1])


def test_the_torque_of_the_articulating_inertia_is_drawn_where_there_is_one() -> None:
    analysis = torque_analysis(
        RESULT, UNIT, CrankCounterbalance(max_moment=3.0e4), beam_inertia=5.0e3
    )
    ax = plot.torque(analysis)
    assert (
        _names(ax) == _legend(ax) == ["Net", "Rod load", "Counterbalance", "Articulating inertia"]
    )
    assert np.array_equal(_data(ax, 3)[1], analysis.articulating)
    assert np.any(analysis.articulating)
    named = plot.torque(analysis, labels={"articulating": "Inertia of the beam"})
    assert _names(named)[3] == "Inertia of the beam"


# --------------------------------------------------------------------------- #
# The units
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("name", NAMES)
def test_a_unit_named_for_a_kind_is_the_unit_of_its_axis(name: str) -> None:
    """Every unit of the two kinds of a plot, one at a time: its data and its text."""
    plain = PLOTS[name]()
    count = len(plain.get_lines())
    for axis, (_, english, kind) in enumerate(AXES[name]):
        for unit in UNITS_BY_KIND[kind]:
            ax = PLOTS[name](units={kind: unit})
            text = (ax.get_xlabel(), ax.get_ylabel())[axis]
            assert text.startswith(f"{english}, ")
            written = text.removeprefix(f"{english}, ")
            assert units.to_si(1.0, written, kind=kind) == units.to_si(1.0, unit, kind=kind)
            other = 1 - axis
            assert (ax.get_xlabel(), ax.get_ylabel())[other] == (
                plain.get_xlabel(),
                plain.get_ylabel(),
            )[other]
            for index in range(count):
                si, shown = _data(plain, index), _data(ax, index)
                assert np.array_equal(shown[other], si[other])
                back = np.asarray(units.to_si(shown[axis], unit, kind=kind))
                scale = float(np.max(np.abs(si[axis]))) + units.P_STANDARD
                np.testing.assert_allclose(back, si[axis], rtol=1e-12, atol=1e-12 * scale)


def test_the_units_of_the_field_with_their_numbers() -> None:
    """The conversions written out, so that the test above is not all that holds them."""
    lbf, psi, foot = 4.4482216152605, 6894.757293168361, 0.3048
    both = {"length": "in", "force": "lbf", "stress": "psi", "pressure": "psig"}
    both |= {"liquid_rate": "bbl/d", "angle": "deg", "torque": "in.lbf"}
    ax = plot.cards(RESULT, units=both)
    assert (ax.get_xlabel(), ax.get_ylabel()) == ("Position, in", "Load, lbf")
    x, y = _data(ax, 0)
    assert x[:-1] == pytest.approx(RESULT.surface_position / IN, rel=1e-12)
    assert y[:-1] == pytest.approx(RESULT.surface_load / lbf, rel=1e-12)
    ax = plot.rod_loading(RESULT, LOADING, units=both | {"length": "ft"})
    assert (ax.get_xlabel(), ax.get_ylabel()) == ("Stress, psi", "Depth, ft")
    assert _data(ax, 0)[0] == pytest.approx(RESULT.max_stress / psi, rel=1e-12)
    assert _data(ax, 0)[1] == pytest.approx(RESULT.depth / foot, rel=1e-12)
    assert _data(ax, 2)[0] == pytest.approx(np.repeat(LOADING.allowable_stress, 2) / psi, rel=1e-12)
    assert _data(ax, 2)[1].tolist() == pytest.approx([0.0, 600 / foot, 600 / foot, 1000 / foot])
    ax = plot.traverse(TRAVERSE, units=both | {"length": "ft"})
    assert (ax.get_xlabel(), ax.get_ylabel()) == ("Pressure, psig", "Depth, ft")
    gauge = (TRAVERSE.pressure - 101_325.0) / psi  # above one standard atmosphere
    assert _data(ax, 0)[0] == pytest.approx(gauge, rel=1e-12)
    assert _data(ax, 0)[1] == pytest.approx((1500.0 - TRAVERSE.elevation) / foot, rel=1e-12)
    ax = plot.nodal(INFLOW, outflow, POINT, units=both)
    assert (ax.get_xlabel(), ax.get_ylabel()) == (
        "Liquid rate, bbl/d",
        "Flowing bottomhole pressure, psig",
    )
    barrel = 42 * 231 * IN**3
    assert _data(ax, 2)[0][0] == pytest.approx(POINT.rate * 86400 / barrel, rel=1e-12)
    assert _data(ax, 2)[1][0] == pytest.approx((POINT.pressure - 101_325.0) / psi, rel=1e-12)
    ax = plot.torque(TORQUE, units=both)
    assert (ax.get_xlabel(), ax.get_ylabel()) == ("Crank angle, deg", "Torque, in·lbf")
    assert _data(ax, 0)[0] == pytest.approx(np.degrees(TORQUE.theta), rel=1e-12)
    assert _data(ax, 0)[1] == pytest.approx(TORQUE.net / (IN * lbf), rel=1e-12)
    assert float(_data(ax, 0)[0][-1]) == pytest.approx(360.0)


def test_a_unit_is_written_with_the_signs_that_the_units_page_reads() -> None:
    written = {
        (kind, unit): plot._spelled(kind, unit) for kind in SI for unit in UNITS_BY_KIND[kind]
    }
    for (kind, unit), text in written.items():
        assert units._find_unit(text, kind) is units._find_unit(unit, kind), (kind, unit)
    changed = {key: text for key, text in written.items() if text != key[1]}
    assert changed == {
        ("pressure", "kgf/cm2"): "kgf/cm²",
        ("pressure", "kgf/cm2g"): "kgf/cm²g",
        ("liquid_rate", "m3/s"): "m³/s",
        ("liquid_rate", "m3/d"): "m³/d",
        ("torque", "N.m"): "N·m",
        ("torque", "kN.m"): "kN·m",
        ("torque", "in.lbf"): "in·lbf",
    }
    assert {kind: plot._spelled(kind, UNITS_BY_KIND[kind][0]) for kind in SI} == SI


def test_another_spelling_of_a_unit_is_the_same_unit() -> None:
    named = plot.nodal(INFLOW, outflow, POINT, units={"liquid_rate": "m3/d", "pressure": "psi"})
    for spelled in ({"liquid_rate": "m³/d", "pressure": "psia"}, {"liquid_rate": " m3/d "}):
        ax = plot.nodal(INFLOW, outflow, POINT, units={"pressure": "psi"} | spelled)
        assert (ax.get_xlabel(), ax.get_ylabel()) == (
            "Liquid rate, m³/d",
            "Flowing bottomhole pressure, psi",
        )
        for index in range(3):
            assert np.array_equal(_data(ax, index), _data(named, index))


def test_a_kind_that_a_plot_does_not_have_is_not_used_and_is_checked() -> None:
    every = {
        "length": "ft",
        "force": "kN",
        "stress": "MPa",
        "pressure": "bar",
        "liquid_rate": "m3/d",
        "angle": "deg",
        "torque": "kN.m",
        "temperature": "degC",
    }
    for name in NAMES:  # one mapping for the five plots
        ax = PLOTS[name](units=every)
        (_, horizontal, kind_x), (_, vertical, kind_y) = AXES[name]
        assert ax.get_xlabel() == f"{horizontal}, {plot._spelled(kind_x, every[kind_x])}"
        assert ax.get_ylabel() == f"{vertical}, {plot._spelled(kind_y, every[kind_y])}"
    with pytest.raises(InvalidInputError, match=r"unit must be a unit of torque, one of N\.m"):
        plot.cards(RESULT, units={"length": "in", "torque": "lbf"})


@pytest.mark.parametrize("name", NAMES)
def test_the_units_of_a_plot_are_refused_with_what_they_can_be(name: str) -> None:
    function = PLOTS[name]
    (_, _, kind_x), (_, _, kind_y) = AXES[name]
    with pytest.raises(InvalidInputError, match=r"units must be a mapping .* got 'field'"):
        function(units="field")
    said = (
        rf"units names 'lenght', which is not a kind of quantity: did you mean 'length'\? this "
        rf"plot has {kind_x} and {kind_y}, and the kinds are pressure, pressure_difference, "
    )
    with pytest.raises(InvalidInputError, match=said):
        function(units={"lenght": "in"})
    with pytest.raises(InvalidInputError, match=r"units names 3, which is not a kind of quantity"):
        function(units={3: "in"})
    with pytest.raises(InvalidInputError, match=rf"unit must be a unit of {kind_x}, one of "):
        function(units={kind_x: "furlong"})
    with pytest.raises(InvalidInputError, match="unit must be the name of a unit, as text, got 1"):
        function(units={kind_y: 1})


def test_the_unit_of_an_axis_is_of_the_kind_that_its_field_declares() -> None:
    """The kinds above are those of the fields that the plots read (``rodlift._kinds``)."""

    def declared(cls: type, *names: str) -> list[object]:
        kinds = {f.name: kind_of(f) for f in dataclasses.fields(cls)}
        return [kinds[name] for name in names]

    for cls in (RodPumpResult, DiagnosticResult):
        assert declared(cls, "pump_position", "pump_load") == ["length", "force"]
        assert declared(cls, "max_stress", "min_stress", "depth") == ["stress", "stress", "length"]
    assert declared(RodPumpResult, "surface_position", "surface_load") == ["length", "force"]
    assert declared(RodStringLoading, "allowable_stress", "top_depth") == ["stress", "length"]
    assert declared(TraverseResult, "pressure", "elevation") == ["pressure", "length"]
    assert declared(NodalResult, "rate", "pressure") == ["liquid_rate", "pressure"]
    parts = ("net", "rod", "counterbalance", "articulating")
    assert declared(TorqueAnalysis, "theta", *parts) == ["angle", *["torque"] * 4]


# --------------------------------------------------------------------------- #
# The texts
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("name", NAMES)
def test_labels_replace_the_texts_of_a_plot_one_by_one(name: str) -> None:
    plain = PLOTS[name]()
    (key_x, _, _), (key_y, _, _) = AXES[name]
    for key in (key_x, key_y, *LINES[name]):
        ax = PLOTS[name](labels={key: f"another {key}"})
        texts = {key_x: ax.get_xlabel(), key_y: ax.get_ylabel()}
        texts |= dict(zip(LINES[name], _names(ax)[: len(LINES[name])], strict=True))
        expected = {key_x: plain.get_xlabel(), key_y: plain.get_ylabel()}
        expected |= LINES[name]
        assert texts == expected | {key: f"another {key}"}
        assert _legend(ax) == [texts[line] for line in LINES[name]]
    # All at once, and the text of an axis whole: its unit is the caller's to write.
    every = {key: f"texto {index}" for index, key in enumerate((key_x, key_y, *LINES[name]))}
    ax = PLOTS[name](labels=every, units={AXES[name][0][2]: UNITS_BY_KIND[AXES[name][0][2]][1]})
    assert (ax.get_xlabel(), ax.get_ylabel()) == ("texto 0", "texto 1")
    assert _legend(ax) == [f"texto {index}" for index in range(2, len(every))]


@pytest.mark.parametrize("name", NAMES)
def test_the_labels_of_a_plot_are_refused_with_what_they_can_be(name: str) -> None:
    function = PLOTS[name]
    (key_x, _, _), (key_y, _, _) = AXES[name]
    with pytest.raises(InvalidInputError, match=rf"labels must be a mapping .*{key_x}.* got 'a'"):
        function(labels="a")
    known = [key_x, key_y, *plot_texts(name)]
    listed = f"{', '.join(known[:-1])} and {known[-1]}"
    said = (
        rf"labels names '{key_y}s', which is not a text of this plot: did you mean "
        rf"'{key_y}'\? its texts are {listed}$"
    )
    with pytest.raises(InvalidInputError, match=said):
        function(labels={f"{key_y}s": "a text"})
    with pytest.raises(InvalidInputError, match=r"labels names 7, which is not a text of this"):
        function(labels={7: "a text"})
    with pytest.raises(InvalidInputError, match=rf"labels\['{key_x}'\] must be text, got 2\.5"):
        function(labels={key_x: 2.5})


def plot_texts(name: str) -> list[str]:
    """The names of the lines of a plot that ``labels`` takes, drawn or not."""
    more = {"traverse": ["traverse"], "torque": ["articulating"]}
    return [*LINES[name], *more.get(name, [])]


# --------------------------------------------------------------------------- #
# What is refused
# --------------------------------------------------------------------------- #
REFUSED: Final[dict[str, tuple[Callable[[], object], str]]] = {
    "cards of a traverse": (
        lambda: plot.cards(TRAVERSE),  # type: ignore[arg-type]
        r"result must be a RodPumpResult or a DiagnosticResult, got TraverseResult\(",
    ),
    "cards of nothing": (
        lambda: plot.cards(None),  # type: ignore[arg-type]
        r"result must be a RodPumpResult or a DiagnosticResult, got None",
    ),
    "a surface card with a simulation": (
        lambda: plot.cards(RESULT, surface_position=RESULT.surface_position),
        r"surface_position is for a card of diagnose, which does not keep the surface card "
        r"that it was computed from: a result of simulate has its own, which is the one drawn",
    ),
    "the two arrays with a simulation": (
        lambda: plot.cards(
            RESULT, surface_position=RESULT.surface_position, surface_load=RESULT.surface_load
        ),
        r"^surface_position and surface_load are for a card of diagnose, which does not",
    ),
    "a position without its load": (
        lambda: plot.cards(DIAGNOSED, surface_position=RESULT.surface_position),
        r"a surface card is surface_position and surface_load: got surface_position alone",
    ),
    "a load without its position": (
        lambda: plot.cards(DIAGNOSED, surface_load=RESULT.surface_load),
        r"a surface card is surface_position and surface_load: got surface_load alone",
    ),
    "a card of other points": (
        lambda: plot.cards(
            DIAGNOSED,
            surface_position=RESULT.surface_position[:-1],
            surface_load=RESULT.surface_load,
        ),
        r"one point for each of the 240 of the pump card: got arrays of shape \(239,\) and "
        r"\(240,\)",
    ),
    "a card of two dimensions": (
        lambda: plot.cards(
            DIAGNOSED,
            surface_position=RESULT.surface_position,
            surface_load=RESULT.surface_load.reshape(2, 120),
        ),
        r"got arrays of shape \(240,\) and \(2, 120\)",
    ),
    "a card of text": (
        lambda: plot.cards(
            DIAGNOSED, surface_position=RESULT.surface_position, surface_load="heavy"
        ),
        r"surface_load must be a number or an array of numbers, got 'heavy'",
    ),
    "the loading of a torque": (
        lambda: plot.rod_loading(TORQUE, LOADING),  # type: ignore[arg-type]
        r"result must be a RodPumpResult or a DiagnosticResult, got TorqueAnalysis\(",
    ),
    "a result in the place of its loading": (
        lambda: plot.rod_loading(RESULT, RESULT),  # type: ignore[arg-type]
        r"loading must be a RodStringLoading, got RodPumpResult\(",
    ),
    "the traverse of a card": (
        lambda: plot.traverse(RESULT),  # type: ignore[arg-type]
        r"result must be a TraverseResult, got RodPumpResult\(",
    ),
    "the torque of a card": (
        lambda: plot.torque(RESULT),  # type: ignore[arg-type]
        r"analysis must be a TorqueAnalysis, got RodPumpResult\(",
    ),
    "an inflow that is a number": (
        lambda: plot.nodal(3.0, outflow, POINT),  # type: ignore[arg-type]
        r"inflow must be an inflow performance relationship \(rodlift.inflow\)",
    ),
    "an outflow that is a number": (
        lambda: plot.nodal(INFLOW, 3.0, POINT),  # type: ignore[arg-type]
        r"outflow must be a function of the rate that returns the pressure the well needs "
        r"at the node, such as tubing_outflow\(...\); got float",
    ),
    "a point that is a traverse": (
        lambda: plot.nodal(INFLOW, outflow, TRAVERSE),  # type: ignore[arg-type]
        r"result must be a NodalResult, got TraverseResult\(",
    ),
    "rates of two dimensions": (
        lambda: plot.nodal(INFLOW, outflow, POINT, rates=[[1e-3, 2e-3]]),
        r"rates must be an array of one dimension, got one of shape \(1, 2\)",
    ),
    "one rate that is not in an array": (
        lambda: plot.nodal(INFLOW, outflow, POINT, rates=1e-3),
        r"rates must be an array of one dimension, got one of shape \(\)",
    ),
    "a rate of zero": (
        lambda: plot.nodal(INFLOW, outflow, POINT, rates=[0.0, 1e-3]),
        r"rates must be positive, got 0.0",
    ),
    "a rate without a value": (
        lambda: plot.nodal(INFLOW, outflow, POINT, rates=[1e-3, math.nan]),
        r"rates must be finite",
    ),
    "rates of text": (
        lambda: plot.nodal(INFLOW, outflow, POINT, rates=["1e-3"]),
        r"rates must be a number or an array of numbers, got '1e-3' among its values",
    ),
}


@pytest.mark.parametrize("case", list(REFUSED))
def test_what_a_plot_cannot_draw_is_refused(case: str) -> None:
    call, said = REFUSED[case]
    with pytest.raises(InvalidInputError, match=said):
        call()


def test_a_loading_of_another_string_is_refused() -> None:
    longer = dataclasses.replace(LOADING, top_depth=np.array([0.0, 1000.0]))
    said = (
        r"loading is not that of this result: a section of it begins at 1000 m, and the "
        r"deepest point of the result is at 1000 m"
    )
    with pytest.raises(InvalidInputError, match=said):
        plot.rod_loading(RESULT, longer)
    empty: dict[str, Any] = {
        f.name: () if f.name == "in_compression" else np.zeros(0)
        for f in dataclasses.fields(LOADING)
    }
    none = RodStringLoading(**empty)
    with pytest.raises(InvalidInputError, match=r"a section of it begins at no depth"):
        plot.rod_loading(RESULT, none)


def test_an_inflow_without_a_maximum_rate_needs_the_rates() -> None:
    class Endless:
        reservoir_pressure = 2.0e7
        max_rate = math.inf

        def rate(self, pressure: float) -> float:
            return 1.0e-10 * (self.reservoir_pressure - pressure)

        def pressure(self, rate: float) -> float:
            return self.reservoir_pressure - 1.0e10 * rate

    endless: Any = Endless()  # one rate or one pressure at a time, which is what a plot asks
    with pytest.raises(InvalidInputError, match="the maximum rate of the inflow must be finite"):
        plot.nodal(endless, outflow, POINT)
    ax = plot.nodal(endless, outflow, POINT, rates=[1.0e-4, 1.0e-3])
    assert _data(ax, 0)[1].tolist() == [1.9e7, 1.0e7]


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize(
    "other", [Figure(), "ax", 1, Figure().add_subplot().xaxis], ids=["figure", "text", "1", "axis"]
)
def test_what_is_not_an_axes_is_refused(name: str, other: object) -> None:
    with pytest.raises(InvalidInputError, match="ax must be the Axes of Matplotlib to draw on"):
        PLOTS[name](ax=other)


@pytest.mark.parametrize("name", NAMES)
def test_a_call_that_is_refused_draws_nothing(name: str) -> None:
    ax = Figure().add_subplot()
    for wrong in ({"units": {"length": "Pa"}}, {"labels": {"title": "a title"}}):
        with pytest.raises(InvalidInputError):
            PLOTS[name](ax=ax, **wrong)
    assert not ax.get_lines()
    assert (ax.get_xlabel(), ax.get_ylabel(), ax.get_legend()) == ("", "", None)
    assert not ax.yaxis_inverted()


# --------------------------------------------------------------------------- #
# Matplotlib is an extra
# --------------------------------------------------------------------------- #
NEEDS: Final = (
    'the plots need Matplotlib, which rodlift installs with its extra "plot": '
    'pip install "rodlift[plot]" ('
)


def _python(code: str) -> subprocess.CompletedProcess[str]:
    """Run code in a new Python, as a user does: what it warns of is in its ``stderr``."""
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)


def test_rodlift_is_imported_without_matplotlib_and_the_plots_without_pyplot() -> None:
    code = (
        "import sys\n"
        "import rodlift\n"
        "from rodlift._cli import main\n"
        "assert 'rodlift.plot' not in sys.modules\n"
        "print(sorted(name for name in sys.modules if name.partition('.')[0] == 'matplotlib'))\n"
        "from rodlift import plot\n"
        "from rodlift.inflow import LinearIPR\n"
        "from rodlift.nodal import operating_point\n"
        "inflow = LinearIPR.from_test(20e6, 100 / 86400, pressure=12e6)\n"
        "outflow = lambda rate: 6e6 + 2e9 * rate\n"
        "ax = plot.nodal(inflow, outflow, operating_point(inflow, outflow))\n"
        "loaded = ['matplotlib' in sys.modules, 'matplotlib.pyplot' in sys.modules]\n"
        "print(len(ax.get_lines()), *loaded)\n"
    )
    done = _python(code)
    assert (done.returncode, done.stdout.splitlines(), done.stderr) == (
        0,
        ["[]", "3 True False"],
        "",
    )


def test_without_matplotlib_the_import_of_the_plots_names_the_extra() -> None:
    code = (
        "import sys\n"
        "sys.modules['matplotlib'] = None  # as where Matplotlib is not installed\n"
        "import rodlift\n"
        "try:\n"
        "    import rodlift.plot\n"
        "except ImportError as error:\n"
        "    print(error)\n"
        "print(rodlift.units.from_si(0.0254, 'in', kind='length'), 'rodlift.plot' in sys.modules)\n"
    )
    done = _python(code)
    assert (done.returncode, done.stderr) == (0, "")
    said, rest = done.stdout.splitlines()
    assert said.startswith(NEEDS)
    assert "matplotlib" in said.removeprefix(NEEDS)  # what Python said, in brackets
    assert said.endswith(")")
    assert rest == "1.0 False"


def test_the_error_without_matplotlib_keeps_what_python_said(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The module run again in this process, where Matplotlib cannot be imported."""
    for name in list(sys.modules):
        if name.partition(".")[0] == "matplotlib":
            monkeypatch.setitem(sys.modules, name, None)
    spec = importlib.util.spec_from_file_location("rodlift_plot_without_matplotlib", plot.__file__)
    assert spec is not None
    assert spec.loader is not None
    with pytest.raises(ImportError) as error:
        spec.loader.exec_module(importlib.util.module_from_spec(spec))
    assert str(error.value).startswith(NEEDS)
    assert isinstance(error.value.__cause__, ImportError)
    assert str(error.value.__cause__) in str(error.value)


# --------------------------------------------------------------------------- #
# Any result
# --------------------------------------------------------------------------- #
# A number of a result is a float of any size that the rod pump or a pipe takes
# (``rodlift._validate.LARGEST_SCALE``), or NaN for a number that has no value.
NUMBERS: Final = st.one_of(
    st.floats(min_value=-1.0e30, max_value=1.0e30, allow_nan=False), st.just(math.nan)
)
KINDS: Final = sorted(SI)


def arrays(size: int, elements: st.SearchStrategy[float] = NUMBERS) -> st.SearchStrategy[Any]:
    return st.lists(elements, min_size=size, max_size=size).map(lambda v: np.array(v, dtype=float))


@st.composite
def named_units(draw: st.DrawFn) -> dict[str, str]:
    """A unit for some of the kinds of quantity that the plots have."""
    kinds = draw(st.lists(st.sampled_from(KINDS), unique=True))
    return {kind: draw(st.sampled_from(UNITS_BY_KIND[kind])) for kind in kinds}


@st.composite
def cards(draw: st.DrawFn, *, diagnosed: bool) -> RodPumpResult | DiagnosticResult:
    """A simulated or a diagnosed card built by hand, of any points and any envelope."""
    points = draw(st.integers(min_value=1, max_value=30))
    nodes = draw(st.integers(min_value=1, max_value=12))
    deepest = draw(st.floats(min_value=1.0e-3, max_value=1.0e5))
    fractions = draw(st.lists(st.floats(0.0, 1.0), min_size=nodes, max_size=nodes))
    card: dict[str, Any] = {
        "pump_position": draw(arrays(points)),
        "pump_load": draw(arrays(points)),
        "depth": np.sort(np.array([*fractions[:-1], 1.0])) * deepest,
        "min_load": draw(arrays(nodes)),
        "max_load": draw(arrays(nodes)),
        "min_stress": draw(arrays(nodes)),
        "max_stress": draw(arrays(nodes)),
    }
    if diagnosed:
        return DiagnosticResult(
            **card, damping_coefficient=0.1, polished_rod_power=1.0e3, pump_power=5.0e2
        )
    return RodPumpResult(
        **card,
        surface_position=draw(arrays(points)),
        surface_load=draw(arrays(points)),
        min_valve_spacing=0.1,
        pump_displacement=1.0e-3,
        liquid_rate=1.0e-3,
        discharge_pressure=1.0e7,
    )


@st.composite
def loadings(draw: st.DrawFn, result: RodPumpResult | DiagnosticResult) -> RodStringLoading:
    """A loading of the sections of a string that ends at the deepest point of a result."""
    deepest = float(np.max(result.depth))
    below = st.floats(min_value=0.0, max_value=1.0, exclude_max=True)
    tops = np.sort(np.array([0.0, *draw(st.lists(below, max_size=4, unique=True))]))
    tops = np.unique(tops * deepest)
    sections = tops.size
    return RodStringLoading(
        top_depth=tops,
        max_stress=draw(arrays(sections)),
        min_stress=draw(arrays(sections)),
        allowable_stress=draw(arrays(sections)),
        loading_percent=draw(arrays(sections)),
        actual_service_factor=draw(arrays(sections)),
        in_compression=tuple(draw(st.lists(st.booleans(), min_size=sections, max_size=sections))),
    )


@st.composite
def traverses(draw: st.DrawFn) -> TraverseResult:
    """A traverse built by hand: any nodes, and segments of which a plot reads nothing."""
    nodes = draw(st.integers(min_value=1, max_value=30))
    none = np.zeros(nodes - 1)
    return TraverseResult(
        distance=np.arange(float(nodes)),
        elevation=draw(arrays(nodes)),
        pressure=draw(arrays(nodes)),
        temperature=np.full(nodes, 300.0),
        holdup=none,
        regime=(),
        friction=none,
        elevation_gradient=none,
        acceleration=none,
        vsl=none,
        vsg=none,
        rho_l=none,
        rho_g=none,
        iterations=(),
        status=draw(st.sampled_from(["ok", "below_atmospheric", "not_converged"])),
        start=draw(st.sampled_from(["inlet", "outlet"])),
    )


@st.composite
def torques(draw: st.DrawFn) -> TorqueAnalysis:
    """An analysis built by hand: any angles in any order, and any torques."""
    points = draw(st.integers(min_value=1, max_value=30))
    inertia = draw(st.booleans())
    return TorqueAnalysis(
        theta=draw(arrays(points)),
        rod=draw(arrays(points)),
        counterbalance=draw(arrays(points)),
        articulating=draw(arrays(points)) if inertia else np.zeros(points),
        net=draw(arrays(points)),
        peak=1.0,
        minimum=0.0,
        cyclic_load_factor=1.0,
    )


def _is_drawn(ax: Axes) -> None:
    """The figure of a plot is laid out and drawn, and its axes have limits."""
    figure = ax.figure
    assert isinstance(figure, Figure)
    figure.draw_without_rendering()
    for low, high in (ax.get_xlim(), ax.get_ylim()):
        assert math.isfinite(low)
        assert math.isfinite(high)
        assert low != high


def _same(drawn: FloatArray, values: FloatArray) -> bool:
    return np.array_equal(drawn, values, equal_nan=True)


@settings(max_examples=40, deadline=None)
@given(st.data(), st.booleans(), named_units())
def test_any_cards_are_drawn(data: st.DataObject, diagnosed: bool, named: dict[str, str]) -> None:
    result = data.draw(cards(diagnosed=diagnosed))
    measured: dict[str, Any] = {}
    if diagnosed and data.draw(st.booleans()):
        points = result.pump_position.size
        measured = {
            "surface_position": data.draw(arrays(points)),
            "surface_load": data.draw(arrays(points)),
        }
    ax = plot.cards(result, units=named, **measured)
    _is_drawn(ax)
    if isinstance(result, RodPumpResult):
        measured = {
            "surface_position": result.surface_position,
            "surface_load": result.surface_load,
        }
    assert len(ax.get_lines()) == (2 if measured else 1)
    length, force = named.get("length", "m"), named.get("force", "N")
    x, y = _data(ax, -1)
    assert _same(x[:-1], np.asarray(units.from_si(result.pump_position, length, kind="length")))
    assert _same(y[:-1], np.asarray(units.from_si(result.pump_load, force, kind="force")))
    for index in range(len(ax.get_lines())):
        x, y = _data(ax, index)
        assert _same(x[-1:], x[:1])  # closed
        assert _same(y[-1:], y[:1])


@settings(max_examples=40, deadline=None)
@given(st.data(), st.booleans(), named_units())
def test_any_rod_loading_is_drawn(
    data: st.DataObject, diagnosed: bool, named: dict[str, str]
) -> None:
    result = data.draw(cards(diagnosed=diagnosed))
    loading = data.draw(loadings(result))
    ax = plot.rod_loading(result, loading, units=named)
    _is_drawn(ax)
    assert ax.yaxis_inverted()
    assert len(ax.get_lines()) == 3
    stress, length = named.get("stress", "Pa"), named.get("length", "m")
    depth = np.asarray(units.from_si(result.depth, length, kind="length"))
    for index, values in enumerate((result.max_stress, result.min_stress)):
        x, y = _data(ax, index)
        assert _same(x, np.asarray(units.from_si(values, stress, kind="stress")))
        assert _same(y, depth)
    x, y = _data(ax, 2)
    allowable = np.asarray(units.from_si(loading.allowable_stress, stress, kind="stress"))
    assert _same(x[::2], allowable)
    assert _same(x[1::2], allowable)
    assert _same(y[::2], np.asarray(units.from_si(loading.top_depth, length, kind="length")))
    assert _same(y[1:-1:2], y[2::2])  # a section ends where the next one begins
    assert y[-1] == np.max(depth)  # and the last one at the deepest point


@settings(max_examples=40, deadline=None)
@given(traverses(), named_units(), st.sampled_from([None, "", "a traverse"]))
def test_any_traverse_is_drawn(
    result: TraverseResult, named: dict[str, str], line: str | None
) -> None:
    labels = None if line is None else {"traverse": line}
    ax = plot.traverse(result, units=named, labels=labels)
    _is_drawn(ax)
    assert ax.yaxis_inverted()
    assert (ax.get_legend() is not None) == bool(line)
    x, y = _data(ax, 0)
    assert _same(x, np.asarray(units.from_si(result.pressure, named.get("pressure", "Pa"))))
    assert x.shape == y.shape == result.pressure.shape
    if np.all(np.isfinite(result.elevation)):
        assert float(np.min(y)) == 0.0  # the highest node
        assert np.all(y >= 0.0)
    else:
        assert np.all(np.isnan(y))  # no node is known to be the highest


@settings(max_examples=40, deadline=None)
@given(torques(), named_units())
def test_any_torque_is_drawn(analysis: TorqueAnalysis, named: dict[str, str]) -> None:
    ax = plot.torque(analysis, units=named)
    _is_drawn(ax)
    assert len(ax.get_lines()) == (4 if np.any(analysis.articulating) else 3)
    torque, angle = named.get("torque", "N.m"), named.get("angle", "rad")
    order = np.argsort(analysis.theta, kind="stable")
    shown = np.asarray(units.from_si(analysis.theta[order], angle, kind="angle"))
    known = shown[np.isfinite(shown)]
    assert np.all(np.diff(known) >= 0.0)  # in the order of the angle
    for index, part in enumerate((analysis.net, analysis.rod, analysis.counterbalance)):
        x, y = _data(ax, index)
        assert _same(x, shown)
        assert _same(y, np.asarray(units.from_si(part[order], torque, kind="torque")))


@settings(max_examples=40, deadline=None)
@given(
    reservoir_pressure=st.floats(min_value=1.0e5, max_value=1.0e9),
    rate=st.floats(min_value=1.0e-9, max_value=1.0e3),
    drawdown=st.floats(min_value=1.0e-3, max_value=1.0),
    needed=st.floats(min_value=0.0, max_value=2.0),
    slope=st.floats(min_value=0.0, max_value=1.0e3),
    undefined_above=st.floats(min_value=0.0, max_value=1.5),
    count=st.integers(min_value=0, max_value=12),
    named=named_units(),
)
def test_any_nodal_curves_are_drawn(
    reservoir_pressure: float,
    rate: float,
    drawdown: float,
    needed: float,
    slope: float,
    undefined_above: float,
    count: int,
    named: dict[str, str],
) -> None:
    """A well with a constant productivity index and an outflow curve that is a line.

    The line begins anywhere up to twice the reservoir pressure and has no value above
    a rate, so that the search ends with any of its statuses.
    """
    inflow = LinearIPR.from_test(
        reservoir_pressure, rate, pressure=reservoir_pressure * (1.0 - drawdown)
    )
    most = inflow.max_rate

    def line(rate: float) -> float:
        if rate > undefined_above * most:
            return math.nan
        return reservoir_pressure * (needed + slope * rate / most)

    result = operating_point(inflow, line, points=8)
    rates = None if count == 0 else np.linspace(0.05, 1.0, count) * most
    ax = plot.nodal(inflow, line, result, rates=rates, units=named)
    _is_drawn(ax)
    assert len(ax.get_lines()) == (3 if result.status == "ok" else 2)
    x, y = _data(ax, 0)
    assert x.size == y.size == (40 if count == 0 else count)
    if result.status == "ok":
        (at,), (pressure,) = _data(ax, 2)
        liquid_rate, unit = named.get("liquid_rate", "m3/s"), named.get("pressure", "Pa")
        assert at == units.from_si(result.rate, liquid_rate, kind="liquid_rate")
        assert pressure == units.from_si(result.pressure, unit, kind="pressure")
