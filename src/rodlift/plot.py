"""Plots of what the library returned, drawn with Matplotlib.

Five plots that the analysis of a well ends in: the dynamometer cards (:func:`cards`),
the stresses along the rod string with their Goodman limits (:func:`rod_loading`), the
pressure along a well (:func:`traverse`), the inflow and outflow curves with the
operating point (:func:`nodal`) and the torque at the gearbox over a turn of the crank
(:func:`torque`).

Matplotlib is not a requirement of rodlift, and nothing else in the package imports this
module. ``pip install "rodlift[plot]"`` installs Matplotlib, 3.8 or later, with the
library. Without it ``import rodlift.plot`` raises an ``ImportError`` that says so.

Every function follows the same rules:

- **It draws what a result holds.** It takes the result as the library returned it and
  draws its arrays. Nothing is computed again, but the two curves of :func:`nodal`.
- **It draws on the** ``Axes`` **given** as ``ax``, and returns it. Without one it makes
  a figure of its own, without ``matplotlib.pyplot``: no window opens and no figure is
  left open. The figure is the ``figure`` of the ``Axes`` that is returned, and
  ``ax.figure.savefig("cards.png")`` writes it. To see a plot in a window, or to put
  several in one figure, give the ``Axes`` of a figure of ``pyplot``.
- **SI units**, those of the results, unless ``units`` names another unit for a kind of
  quantity, by the names of :data:`~rodlift.units.UNITS_BY_KIND`:
  ``units={"length": "in", "force": "lbf"}`` draws the cards in inches and pounds-force.
  A kind that a plot does not have is not used, so one mapping serves several plots.
- **Texts in English**, unless ``labels`` gives another for some of them, by the names
  that each function lists: ``labels={"surface": "Measured card"}``. The text of an axis
  is replaced whole, with its unit.
- **No style is set.** The colours, the widths of the lines and the fonts are those of
  Matplotlib, or of the style of the caller. ``ax.get_lines()`` has the lines in the
  order in which each function lists them, to be changed afterwards.

Examples
--------
The curves of a well with a constant productivity index, in m³/d and MPa:

>>> from rodlift import plot
>>> from rodlift.inflow import LinearIPR
>>> from rodlift.nodal import operating_point
>>> inflow = LinearIPR.from_test(20e6, 100 / 86400, pressure=12e6)
>>> def outflow(rate):
...     return 6e6 + 2e9 * rate
>>> point = operating_point(inflow, outflow)
>>> ax = plot.nodal(inflow, outflow, point, units={"liquid_rate": "m3/d", "pressure": "MPa"})
>>> ax.get_xlabel(), ax.get_ylabel()
('Liquid rate, m³/d', 'Flowing bottomhole pressure, MPa')
>>> [line.get_label() for line in ax.get_lines()]
['Inflow', 'Outflow', 'Operating point']
>>> rate, pressure = ax.get_lines()[2].get_data()
>>> round(float(rate[0]), 1), round(float(pressure[0]), 2)
(135.7, 9.14)
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Final

import numpy as np

from rodlift._data import listed, nearest
from rodlift._echo import short
from rodlift._typing import ArrayLike, FloatArray, as_array
from rodlift._validate import require_finite, require_instance, require_number
from rodlift.exceptions import InvalidInputError
from rodlift.inflow import InflowPerformance
from rodlift.nodal import NodalResult, _check_inflow
from rodlift.rodpump.design import RodStringLoading
from rodlift.rodpump.diagnose import DiagnosticResult
from rodlift.rodpump.simulate import RodPumpResult
from rodlift.rodpump.torque import TorqueAnalysis
from rodlift.traverse.march import TraverseResult
from rodlift.units import UNITS_BY_KIND, _find_unit, _spellings, from_si

_NEEDS_MATPLOTLIB: Final = (
    'the plots need Matplotlib, which rodlift installs with its extra "plot": '
    'pip install "rodlift[plot]"'
)
try:
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure
except ImportError as error:  # not installed, or one that cannot be imported
    raise ImportError(f"{_NEEDS_MATPLOTLIB} ({error})") from error

__all__ = ["cards", "nodal", "rod_loading", "torque", "traverse"]

# The texts of each plot by the names that ``labels`` takes: the English text, and for the
# text of an axis the kind of quantity whose unit is written after it.
_Texts = Mapping[str, tuple[str, str | None]]
_CARDS: Final[_Texts] = {
    "position": ("Position", "length"),
    "load": ("Load", "force"),
    "surface": ("Surface card", None),
    "pump": ("Pump card", None),
}
_ROD_LOADING: Final[_Texts] = {
    "stress": ("Stress", "stress"),
    "depth": ("Depth", "length"),
    "maximum": ("Maximum stress", None),
    "minimum": ("Minimum stress", None),
    "allowable": ("Allowable stress", None),
}
_TRAVERSE: Final[_Texts] = {
    "pressure": ("Pressure", "pressure"),
    "depth": ("Depth", "length"),
    "traverse": ("", None),  # one line needs no name: it has one when the caller gives it
}
_NODAL: Final[_Texts] = {
    "rate": ("Liquid rate", "liquid_rate"),
    "pressure": ("Flowing bottomhole pressure", "pressure"),
    "inflow": ("Inflow", None),
    "outflow": ("Outflow", None),
    "operating_point": ("Operating point", None),
}
_TORQUE: Final[_Texts] = {
    "angle": ("Crank angle", "angle"),
    "torque": ("Torque", "torque"),
    "net": ("Net", None),
    "rod": ("Rod load", None),
    "counterbalance": ("Counterbalance", None),
    "articulating": ("Articulating inertia", None),
}

_RATES: Final = 40
"""The rates at which :func:`nodal` draws its curves when it is given none.

Those that :func:`~rodlift.nodal.operating_point` scans by default, so that a curve is
drawn where the search compared the two.
"""
_TYPED: Final = str.maketrans("³²·", "32.")
"""From the spelling of a unit with ``³``, ``²`` and ``·`` to its name."""


# --------------------------------------------------------------------------- #
# What every plot does
# --------------------------------------------------------------------------- #
def _units_of(units: Mapping[str, str] | None, *kinds: str) -> dict[str, str]:
    """The unit of each of ``kinds``, by its name: the one of ``units``, or the SI one.

    Every entry of ``units`` is checked, also one of a kind that the plot does not have.
    """
    given: object = {} if units is None else units
    if not isinstance(given, Mapping):
        msg = (
            "units must be a mapping from a kind of quantity to the name of a unit, such as "
            f"{{'length': 'in', 'force': 'lbf'}}, got {short(given)}"
        )
        raise InvalidInputError(msg)
    named: dict[str, str] = {}
    for kind, unit in given.items():
        if not isinstance(kind, str) or kind not in UNITS_BY_KIND:
            known = list(UNITS_BY_KIND)
            close = nearest(kind, known) if isinstance(kind, str) else ""
            msg = (
                f"units names {short(kind)}, which is not a kind of quantity: {close}this "
                f"plot has {listed(kinds)}, and the kinds are {', '.join(known)}"
            )
            raise InvalidInputError(msg)
        found = _find_unit(unit, kind)  # refuses what is not a unit of the kind
        named[kind] = next(name for name in UNITS_BY_KIND[kind] if _find_unit(name, kind) is found)
    return {kind: named.get(kind, UNITS_BY_KIND[kind][0]) for kind in kinds}


def _spelled(kind: str, name: str) -> str:
    """The name of a unit as an axis writes it: ``m³/d`` for ``m3/d``, ``kN·m`` for ``kN.m``.

    The spelling with ``³``, ``²`` or ``·`` where the unit has one, which
    :func:`~rodlift.units.to_si` reads as the same unit.
    """
    return next((other for other in _spellings(kind) if other.translate(_TYPED) == name), name)


def _texts(
    labels: Mapping[str, str] | None, texts: _Texts, units: Mapping[str, str]
) -> dict[str, str]:
    """The texts of a plot: those of ``labels``, and the English ones for the others."""
    given: object = {} if labels is None else labels
    if not isinstance(given, Mapping):
        msg = (
            "labels must be a mapping from the name of a text of the plot to the text, such "
            f"as {{{next(iter(texts))!r}: 'Another text'}}, got {short(given)}"
        )
        raise InvalidInputError(msg)
    for key, text in given.items():
        if key not in texts:
            close = nearest(key, list(texts)) if isinstance(key, str) else ""
            msg = (
                f"labels names {short(key)}, which is not a text of this plot: {close}its "
                f"texts are {listed(list(texts))}"
            )
            raise InvalidInputError(msg)
        if not isinstance(text, str):
            msg = f"labels[{key!r}] must be text, got {short(text)}"
            raise InvalidInputError(msg)
    return {
        key: given[key]
        if key in given
        else (english if kind is None else f"{english}, {_spelled(kind, units[kind])}")
        for key, (english, kind) in texts.items()
    }


def _axes(ax: Axes | None) -> Axes:
    """The ``Axes`` to draw on: the one given, or that of a new figure.

    The figure is made without ``pyplot``, which would keep it open until it is closed
    and would show it in a session that shows figures.
    """
    given: object = ax
    if given is None:
        return Figure().add_subplot()
    if not isinstance(given, Axes):
        msg = f"ax must be the Axes of Matplotlib to draw on, got {short(given)}"
        raise InvalidInputError(msg)
    return given


def _require_card(result: object) -> None:
    """Refuse what is neither a simulated nor a diagnosed card."""
    if not isinstance(result, RodPumpResult | DiagnosticResult):
        msg = f"result must be a RodPumpResult or a DiagnosticResult, got {short(result)}"
        raise InvalidInputError(msg)


def _closed(values: FloatArray) -> FloatArray:
    """The points of a card with the first one after the last: a closed line."""
    return np.append(values, values[:1])


# --------------------------------------------------------------------------- #
# The rod pump
# --------------------------------------------------------------------------- #
def _surface_card(
    result: RodPumpResult | DiagnosticResult,
    surface_position: ArrayLike | None,
    surface_load: ArrayLike | None,
) -> tuple[FloatArray, FloatArray] | None:
    """The surface card to draw with a result, m and N; None for a diagnosis without one."""
    given = [
        name
        for name, value in (("surface_position", surface_position), ("surface_load", surface_load))
        if value is not None
    ]
    if isinstance(result, RodPumpResult):
        if given:
            msg = (
                f"{listed(given)} {'is' if len(given) == 1 else 'are'} for a card of "
                "diagnose, which does not keep the surface card that it was computed from: a "
                "result of simulate has its own, which is the one drawn"
            )
            raise InvalidInputError(msg)
        return result.surface_position, result.surface_load
    if surface_position is None or surface_load is None:
        if given:
            msg = f"a surface card is surface_position and surface_load: got {given[0]} alone"
            raise InvalidInputError(msg)
        return None
    position = as_array(surface_position, "surface_position")
    load = as_array(surface_load, "surface_load")
    points = result.pump_position.shape
    if position.shape != points or load.shape != points:
        msg = (
            "surface_position and surface_load must be the card that was diagnosed, one "
            f"point for each of the {result.pump_position.size} of the pump card: got arrays "
            f"of shape {position.shape} and {load.shape}"
        )
        raise InvalidInputError(msg)
    return position, load


def cards(
    result: RodPumpResult | DiagnosticResult,
    *,
    surface_position: ArrayLike | None = None,
    surface_load: ArrayLike | None = None,
    ax: Axes | None = None,
    units: Mapping[str, str] | None = None,
    labels: Mapping[str, str] | None = None,
) -> Axes:
    """Dynamometer cards: the load against the position, at the surface and at the pump.

    A result of :func:`~rodlift.rodpump.simulate` has the two cards. A result of
    :func:`~rodlift.rodpump.diagnose` has the pump card alone: the surface card that it
    was computed from is an input of ``diagnose`` and is not kept, so it is drawn when
    it is given here again, as ``surface_position`` and ``surface_load``.

    Each card is drawn closed, its first point repeated after its last.

    Parameters
    ----------
    result
        The cards, in m and N: a :class:`~rodlift.rodpump.RodPumpResult` or a
        :class:`~rodlift.rodpump.DiagnosticResult`.
    surface_position, surface_load
        The surface card of a diagnosis, as :func:`~rodlift.rodpump.diagnose` took it:
        the polished-rod position (m, upward) and load (N) at the points of the pump
        card. Both, or neither; not with a simulated result, which has its own.
    ax
        The ``matplotlib.axes.Axes`` to draw on. Default: that of a new figure.
    units
        Unit of each axis, by kind of quantity: ``"length"`` for the position (default
        ``"m"``) and ``"force"`` for the load (default ``"N"``).
    labels
        Texts that replace the English ones: ``"position"`` and ``"load"`` for the axes,
        ``"surface"`` and ``"pump"`` for the cards.

    Returns
    -------
    matplotlib.axes.Axes
        The axes that were drawn on. Their lines are the surface card, where there is
        one, and the pump card, in this order, each in the units of the axes; a legend
        names them.

    Raises
    ------
    InvalidInputError
        If ``result`` is neither of the two results; if a surface card is given with a
        simulated result, or one of its two arrays without the other, or if they are
        not numbers, one for each point of the pump card; if ``ax`` is not an ``Axes``;
        if ``units`` names what is not a kind of quantity, or a unit that is not of its
        kind; or if ``labels`` names what is not a text of this plot.

    Examples
    --------
    The cards of the pump that the example of :func:`~rodlift.rodpump.simulate` runs, in
    inches and pounds-force:

    >>> from rodlift import plot
    >>> from rodlift.pvt import BlackOil
    >>> from rodlift.rodpump import Pump, RodSection, RodString, SurfaceMotion, Tubing, simulate
    >>> IN = 0.0254
    >>> rods = RodString(
    ...     (RodSection(length=800.0, diameter=0.875 * IN),), polished_rod_diameter=1.25 * IN
    ... )
    >>> result = simulate(
    ...     rods,
    ...     Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN),
    ...     Pump(plunger_diameter=1.75 * IN, dead_space=0.5),
    ...     SurfaceMotion(stroke_length=2.5, strokes_per_minute=5.0),
    ...     BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.4),
    ...     intake_pressure=1.5e6, wellhead_pressure=1.0e6,
    ...     pump_temperature=340.0, surface_temperature=300.0,
    ...     damping_viscosity=0.01,
    ... )
    >>> ax = plot.cards(result, units={"length": "in", "force": "lbf"})
    >>> ax.get_xlabel(), ax.get_ylabel()
    ('Position, in', 'Load, lbf')
    >>> [line.get_label() for line in ax.get_lines()]
    ['Surface card', 'Pump card']
    >>> ax.figure.savefig("cards.png")  # doctest: +SKIP
    """
    _require_card(result)
    surface = _surface_card(result, surface_position, surface_load)
    unit = _units_of(units, "length", "force")
    text = _texts(labels, _CARDS, unit)
    ax = _axes(ax)
    if surface is not None:
        ax.plot(
            _closed(from_si(surface[0], unit["length"], kind="length")),
            _closed(from_si(surface[1], unit["force"], kind="force")),
            label=text["surface"],
        )
    ax.plot(
        _closed(from_si(result.pump_position, unit["length"], kind="length")),
        _closed(from_si(result.pump_load, unit["force"], kind="force")),
        label=text["pump"],
    )
    ax.set_xlabel(text["position"])
    ax.set_ylabel(text["load"])
    ax.legend()
    return ax


def rod_loading(
    result: RodPumpResult | DiagnosticResult,
    loading: RodStringLoading,
    *,
    ax: Axes | None = None,
    units: Mapping[str, str] | None = None,
    labels: Mapping[str, str] | None = None,
) -> Axes:
    """Stresses along the rod string, with the allowable stress of each section.

    The highest and the lowest stress of the cycle at each depth, which the result of
    :func:`~rodlift.rodpump.simulate` or of :func:`~rodlift.rodpump.diagnose` holds, and
    the allowable stress of the modified Goodman diagram that
    :func:`~rodlift.rodpump.rod_string_loading` computed for each section of the string.
    The depth grows downwards.

    The allowable stress changes along a section with the lowest stress. The one drawn is
    that of the most heavily loaded point of the section, where the highest stress is the
    largest part of the allowable one, as one value over the depths of the section. How
    much of it the section uses is ``loading.loading_percent``.

    The stresses are true stresses. Near the pump the lowest one is usually below zero: on
    the downstroke the pressure in the tubing pushes on the end of the rods. That is not
    the compression that ``loading.in_compression`` reports, which is judged on the
    effective load (:class:`~rodlift.rodpump.RodStringLoading`).

    Parameters
    ----------
    result
        The stresses along the string, Pa, at their depths, m: a
        :class:`~rodlift.rodpump.RodPumpResult` or a
        :class:`~rodlift.rodpump.DiagnosticResult`.
    loading
        The :class:`~rodlift.rodpump.RodStringLoading` of that result: the allowable
        stress of each section, Pa, and the depth of its top, m.
    ax
        The ``matplotlib.axes.Axes`` to draw on. Default: that of a new figure.
    units
        Unit of each axis, by kind of quantity: ``"stress"`` (default ``"Pa"``) and
        ``"length"`` for the depth (default ``"m"``).
    labels
        Texts that replace the English ones: ``"stress"`` and ``"depth"`` for the axes,
        ``"maximum"``, ``"minimum"`` and ``"allowable"`` for the lines.

    Returns
    -------
    matplotlib.axes.Axes
        The axes that were drawn on. Their lines are the highest stress, the lowest
        stress and the allowable stress, in this order, against the depth. The line of
        the allowable stress has two points for each section, at its top and at its
        bottom. A legend names the lines.

    Raises
    ------
    InvalidInputError
        If ``result`` is neither of the two results or ``loading`` is not a
        ``RodStringLoading``; if the loading is not of this result, a section of it
        beginning at the deepest point of the result or below it; if ``ax`` is not an
        ``Axes``; if ``units`` names what is not a kind of quantity, or a unit that is
        not of its kind; or if ``labels`` names what is not a text of this plot.

    Examples
    --------
    The guide "Getting started" (section "Can the unit and the rods carry it?") draws
    the figure of its well: ``plot.rod_loading(result, rods_check, units={"stress":
    "MPa"})``, with ``rods_check`` the result of ``rod_string_loading(result, ...)``.
    """
    _require_card(result)
    require_instance("loading", loading, RodStringLoading)
    tops = loading.top_depth
    finite = result.depth[np.isfinite(result.depth)]
    bottom = float(np.max(finite)) if finite.size else 0.0
    if not (tops.size and float(np.max(tops)) < bottom):
        last = f"{float(np.max(tops)):g} m" if tops.size else "no depth"
        msg = (
            f"loading is not that of this result: a section of it begins at {last}, and "
            f"the deepest point of the result is at {bottom:g} m"
        )
        raise InvalidInputError(msg)
    unit = _units_of(units, "stress", "length")
    text = _texts(labels, _ROD_LOADING, unit)
    ax = _axes(ax)
    depth = from_si(result.depth, unit["length"], kind="length")
    ax.plot(from_si(result.max_stress, unit["stress"], kind="stress"), depth, label=text["maximum"])
    ax.plot(from_si(result.min_stress, unit["stress"], kind="stress"), depth, label=text["minimum"])
    # Each section from its top to the top of the next one, and the last to the pump.
    ends = np.column_stack((tops, np.append(tops[1:], bottom))).ravel()
    ax.plot(
        np.repeat(from_si(loading.allowable_stress, unit["stress"], kind="stress"), 2),
        from_si(ends, unit["length"], kind="length"),
        label=text["allowable"],
    )
    ax.set_xlabel(text["stress"])
    ax.set_ylabel(text["depth"])
    ax.yaxis.set_inverted(True)
    ax.legend()
    return ax


def torque(
    analysis: TorqueAnalysis,
    *,
    ax: Axes | None = None,
    units: Mapping[str, str] | None = None,
    labels: Mapping[str, str] | None = None,
) -> Axes:
    """Torque at the gearbox over a turn of the crank: the net torque and its parts.

    The net torque of :func:`~rodlift.rodpump.torque_analysis` with the torque of the rod
    load and that of the counterbalance, against the crank angle from the bottom of the
    stroke. The torque of the articulating inertia is drawn where the analysis has one:
    it is zero at every angle unless the analysis was given the inertia of the beam.

    The points are drawn in the order of their angles. A card begins where its motion
    does, which need not be the bottom of the stroke.

    Parameters
    ----------
    analysis
        The :class:`~rodlift.rodpump.TorqueAnalysis`: torques, N·m, at crank angles, rad.
    ax
        The ``matplotlib.axes.Axes`` to draw on. Default: that of a new figure.
    units
        Unit of each axis, by kind of quantity: ``"angle"`` (default ``"rad"``) and
        ``"torque"`` (default ``"N.m"``).
    labels
        Texts that replace the English ones: ``"angle"`` and ``"torque"`` for the axes,
        ``"net"``, ``"rod"``, ``"counterbalance"`` and ``"articulating"`` for the lines.

    Returns
    -------
    matplotlib.axes.Axes
        The axes that were drawn on. Their lines are the net torque, the torque of the
        rod load, that of the counterbalance and, where it is not zero at every angle,
        that of the articulating inertia, in this order. A legend names them.

    Raises
    ------
    InvalidInputError
        If ``analysis`` is not a ``TorqueAnalysis``; if ``ax`` is not an ``Axes``; if
        ``units`` names what is not a kind of quantity, or a unit that is not of its
        kind; or if ``labels`` names what is not a text of this plot.

    Examples
    --------
    The guide "Getting started" (section "Can the unit and the rods carry it?") draws
    the figure of its well: ``plot.torque(torque, units={"angle": "deg", "torque":
    "kN.m"})``, with ``torque`` the result of ``torque_analysis(result, unit, ...)``.
    """
    require_instance("analysis", analysis, TorqueAnalysis)
    unit = _units_of(units, "angle", "torque")
    text = _texts(labels, _TORQUE, unit)
    ax = _axes(ax)
    order = np.argsort(analysis.theta, kind="stable")
    angle = from_si(analysis.theta[order], unit["angle"], kind="angle")
    parts = [("net", analysis.net), ("rod", analysis.rod)]
    parts.append(("counterbalance", analysis.counterbalance))
    if np.any(analysis.articulating):
        parts.append(("articulating", analysis.articulating))
    for name, part in parts:
        ax.plot(angle, from_si(part[order], unit["torque"], kind="torque"), label=text[name])
    ax.set_xlabel(text["angle"])
    ax.set_ylabel(text["torque"])
    ax.legend()
    return ax


# --------------------------------------------------------------------------- #
# The flow in a well
# --------------------------------------------------------------------------- #
def traverse(
    result: TraverseResult,
    *,
    ax: Axes | None = None,
    units: Mapping[str, str] | None = None,
    labels: Mapping[str, str] | None = None,
) -> Axes:
    """Pressure against depth along a well: the nodes of a pressure traverse.

    The depth grows downwards from the highest node of the result, which is the wellhead
    of a traverse that reached it. A traverse that began at the bottom of the well and
    stopped on its way (``result.complete`` is false) has its depths from the node where
    it stopped.

    A second traverse drawn on the same ``Axes`` is one more line: give each its name,
    as ``labels={"traverse": "beggs_brill"}``, and the plot has a legend.

    Parameters
    ----------
    result
        The :class:`~rodlift.traverse.TraverseResult`: pressures, Pa (absolute), at
        nodes of elevations in m.
    ax
        The ``matplotlib.axes.Axes`` to draw on. Default: that of a new figure.
    units
        Unit of each axis, by kind of quantity: ``"pressure"`` (default ``"Pa"``) and
        ``"length"`` for the depth (default ``"m"``).
    labels
        Texts that replace the English ones: ``"pressure"`` and ``"depth"`` for the axes,
        and ``"traverse"`` for the line, which has no name otherwise.

    Returns
    -------
    matplotlib.axes.Axes
        The axes that were drawn on. The traverse is the last of their lines: the
        pressure of each node against its depth, in the units of the axes. A legend
        names the lines that have a name, when this one has.

    Raises
    ------
    InvalidInputError
        If ``result`` is not a ``TraverseResult``; if ``ax`` is not an ``Axes``; if
        ``units`` names what is not a kind of quantity, or a unit that is not of its
        kind; or if ``labels`` names what is not a text of this plot.

    Examples
    --------
    The pressure along a 2000 m vertical well, in psi against feet:

    >>> from rodlift import plot, units
    >>> from rodlift.pvt import BlackOil
    >>> from rodlift.traverse import Pipe, pressure_traverse
    >>> result = pressure_traverse(
    ...     Pipe.vertical_well(depth=2000.0, diameter=0.062),
    ...     BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3),
    ...     liquid_rate=300 / 86400, pressure=1.5e6, start="outlet",
    ...     inlet_temperature=units.degc_to_k(80), outlet_temperature=units.degc_to_k(30),
    ...     segments=40,
    ... )
    >>> ax = plot.traverse(result, units={"pressure": "psi", "length": "ft"})
    >>> ax.get_xlabel(), ax.get_ylabel()
    ('Pressure, psi', 'Depth, ft')
    >>> pressure, depth = ax.get_lines()[0].get_data()
    >>> round(float(depth.min()), 1), round(float(depth.max()), 1)  # wellhead and bottom, ft
    (0.0, 6561.7)
    """
    require_instance("result", result, TraverseResult)
    unit = _units_of(units, "pressure", "length")
    text = _texts(labels, _TRAVERSE, unit)
    ax = _axes(ax)
    elevation = result.elevation
    depth = (np.max(elevation) if elevation.size else 0.0) - elevation
    ax.plot(
        from_si(result.pressure, unit["pressure"], kind="pressure"),
        from_si(depth, unit["length"], kind="length"),
        label=text["traverse"],
    )
    ax.set_xlabel(text["pressure"])
    ax.set_ylabel(text["depth"])
    ax.yaxis.set_inverted(True)
    if text["traverse"]:
        ax.legend()
    return ax


def nodal(
    inflow: InflowPerformance,
    outflow: Callable[[float], float],
    result: NodalResult,
    *,
    rates: ArrayLike | None = None,
    ax: Axes | None = None,
    units: Mapping[str, str] | None = None,
    labels: Mapping[str, str] | None = None,
) -> Axes:
    """Inflow and outflow curves of a well, with its operating point.

    The two curves that :func:`~rodlift.nodal.operating_point` compared, each computed
    again at ``rates``: the pressure at the node that the reservoir delivers at a rate,
    and the one that the well needs to carry it. The point is that of ``result``, drawn
    when its status is ``"ok"``: with another status the curves did not meet at a point
    that the search could give, and the plot shows the two curves alone.

    Each function is called with one rate at a time, as the search calls them. A rate at
    which one of them has no value (NaN) leaves a gap in its curve.

    Parameters
    ----------
    inflow
        Inflow performance relationship (:mod:`rodlift.inflow`).
    outflow
        Node pressure needed at a rate, Pa, as a function of the stock-tank liquid rate,
        m³/s: for example a curve of :func:`~rodlift.nodal.tubing_outflow`.
    result
        The :class:`~rodlift.nodal.NodalResult` of
        ``operating_point(inflow, outflow)``: a rate, m³/s, and a pressure, Pa.
    rates
        Stock-tank liquid rates at which the curves are drawn, m³/s: an array of one
        dimension, of positive rates. Default: forty rates in equal steps up to the
        maximum rate of the inflow, those that ``operating_point`` scans by default.
    ax
        The ``matplotlib.axes.Axes`` to draw on. Default: that of a new figure.
    units
        Unit of each axis, by kind of quantity: ``"liquid_rate"`` (default ``"m3/s"``)
        and ``"pressure"`` (default ``"Pa"``).
    labels
        Texts that replace the English ones: ``"rate"`` and ``"pressure"`` for the axes,
        ``"inflow"``, ``"outflow"`` and ``"operating_point"`` for the curves and the
        point.

    Returns
    -------
    matplotlib.axes.Axes
        The axes that were drawn on. Their lines are the inflow curve, the outflow curve
        and, for a result that is ``"ok"``, the operating point as one marker, in this
        order, each in the units of the axes. A legend names them.

    Raises
    ------
    InvalidInputError
        If ``inflow`` lacks ``rate``, ``pressure``, ``max_rate`` or
        ``reservoir_pressure``, or its maximum rate is not a positive finite number
        where ``rates`` is not given; if ``outflow`` cannot be called; if ``result`` is
        not a ``NodalResult``; if ``rates`` is not an array of one dimension of positive
        finite numbers; if ``ax`` is not an ``Axes``; if ``units`` names what is not a
        kind of quantity, or a unit that is not of its kind; or if ``labels`` names what
        is not a text of this plot. Also what ``inflow`` or ``outflow`` raises at one of
        the rates.

    Examples
    --------
    The description of the module draws the curves of a well with a constant
    productivity index. To look at the curves around the operating point, give the
    rates: ``rates=np.linspace(0.02, 2.0, 100) * point.rate``.
    """
    _check_inflow(inflow)
    needed: object = outflow  # checked at run time, whatever its type
    if not callable(needed):
        msg = (
            "outflow must be a function of the rate that returns the pressure the well "
            f"needs at the node, such as tubing_outflow(...); got {type(outflow).__name__}"
        )
        raise InvalidInputError(msg)
    require_instance("result", result, NodalResult)
    if rates is None:
        most = require_number("the maximum rate of the inflow", inflow.max_rate, positive=True)
        at = most * np.arange(1, _RATES + 1) / _RATES
    else:
        at = as_array(rates, "rates")
        if at.ndim != 1:
            msg = f"rates must be an array of one dimension, got one of shape {at.shape}"
            raise InvalidInputError(msg)
        require_finite("rates", at, positive=True)
    unit = _units_of(units, "liquid_rate", "pressure")
    text = _texts(labels, _NODAL, unit)
    delivered = np.array([float(inflow.pressure(float(rate))) for rate in at])
    required = np.array([float(outflow(float(rate))) for rate in at])
    ax = _axes(ax)
    shown = from_si(at, unit["liquid_rate"], kind="liquid_rate")
    ax.plot(shown, from_si(delivered, unit["pressure"], kind="pressure"), label=text["inflow"])
    ax.plot(shown, from_si(required, unit["pressure"], kind="pressure"), label=text["outflow"])
    if result.status == "ok":
        ax.plot(
            [from_si(result.rate, unit["liquid_rate"], kind="liquid_rate")],
            [from_si(result.pressure, unit["pressure"], kind="pressure")],
            marker="o",
            linestyle="none",
            label=text["operating_point"],
        )
    ax.set_xlabel(text["rate"])
    ax.set_ylabel(text["pressure"])
    ax.legend()
    return ax
