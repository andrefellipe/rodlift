"""Nodal (systems) analysis: the rate at which the reservoir and the well work together.

The production system is split at a node, here the bottom of the well (flowing wells) or
the pump intake (rod-pumped wells). Upstream of the node the reservoir delivers the rate
given by its inflow performance relationship; downstream the well needs a certain
pressure at the node to carry a rate to the surface. The operating point is where the
two agree [Mach1979]_ [Brown1985]_; Takacs [Takacs2015]_ §2.5 and §5.3 describes the same
procedure for flowing and rod-pumped wells.

* :func:`operating_point` — intersection of an inflow relationship with any outflow curve
  ``p_node(q)``; :func:`tubing_outflow` builds that curve for a flowing well from a
  pressure traverse down the tubing.
* :func:`rod_pump_operating_point` — the rate of a rod-pumped well: the pump intake
  pressure at which the liquid the pump delivers (from :func:`rodlift.rodpump.simulate`,
  less plunger slippage) equals what the reservoir supplies, with the node at the pump
  intake as in Schmidt & Doty [Schmidt1989]_. The liquid that slips past the plunger
  fills part of the barrel in place of fluid from the well, so the slippage comes off
  the volume that the pump takes in (Takacs, Eq. 4.91).

References
----------
.. [Mach1979] Mach, J., Proaño, E., Brown, K.E. (1979). "A nodal approach for applying
   systems analysis to the flowing and artificial lift oil or gas well." Paper SPE 8025.
.. [Brown1985] Brown, K.E., Lea, J.F. (1985). "Nodal systems analysis of oil and gas
   wells." *J. Pet. Technol.*, 37(10), 1751-1763.
.. [Schmidt1989] Schmidt, Z., Doty, D.R. (1989). "System analysis for sucker-rod
   pumping." *SPE Production Engineering*, 4(2), 125-130.
.. [Takacs2015] Takacs, G. (2015). *Sucker-Rod Pumping Handbook*. Gulf Professional
   Publishing, Waltham, MA.
"""

from __future__ import annotations

import math
import sys
from collections.abc import Callable
from dataclasses import KW_ONLY, dataclass, field, replace
from typing import Final, Literal, TypeAlias, get_args, overload

from rodlift import units
from rodlift._deprecate import keyword_only_fields, renamed_arguments
from rodlift._kinds import of_kind
from rodlift._report import Reading, collect, distinct, plain, relay, repeat, report
from rodlift._results import Result
from rodlift._status import raise_for_status, require_status
from rodlift._validate import (
    check_pressure,
    check_temperature,
    require_count,
    require_finite,
    require_number,
    require_numbers,
)
from rodlift.exceptions import (
    ConvergenceWarning,
    CorrelationDomainError,
    Diagnostic,
    InvalidInputError,
    RodliftWarning,
    SimulationWarning,
    UnitsWarning,
)
from rodlift.flow import CorrelationMethod
from rodlift.inflow import InflowPerformance
from rodlift.pvt import BlackOil
from rodlift.rodpump.kinematics import PolishedRodMotion
from rodlift.rodpump.model import Pump, RodString, Tubing
from rodlift.rodpump.simulate import RodPumpResult, simulate
from rodlift.rodpump.slippage import SlippageMethod, plunger_slippage
from rodlift.rodpump.system import RodPumpSystem, SimulationOptions, _as_options, _as_system
from rodlift.traverse import Pipe, pressure_traverse
from rodlift.traverse.march import _EXPECTS_RATES, _check_segments

__all__ = [
    "NodalResult",
    "NodalStatus",
    "OperatingPointStatus",
    "RodPumpOperatingPoint",
    "operating_point",
    "rod_pump_operating_point",
    "tubing_outflow",
]

NodalStatus: TypeAlias = Literal[
    "ok", "no_flow", "inflow_above_outflow", "outflow_undefined", "discontinuous"
]
"""How :func:`operating_point` ended: the values of :attr:`NodalResult.status`."""
OperatingPointStatus: TypeAlias = Literal[
    "ok",
    "pumped_off",
    "flowing",
    "pump_tagging",
    "not_pumping",
    "not_converged",
]
"""How :func:`rod_pump_operating_point` ended: the values of
:attr:`RodPumpOperatingPoint.status`."""


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True)
class NodalResult(Result):
    """Operating point of a flowing well.

    Attributes
    ----------
    rate
        Stock-tank liquid rate at which the well produces, m³/s: 0 if the well does not
        flow, and NaN if the curves were not found to meet (see ``status``).
    pressure
        Pressure at the node (flowing bottomhole pressure), Pa: the pressure of the
        inflow curve at ``rate``; the reservoir pressure if the well does not flow, and
        NaN if the curves were not found to meet.
    status
        ``"ok"`` if the inflow and outflow curves meet at ``rate``, and ``"no_flow"`` if
        the outflow curve lies above the inflow curve at every rate (``rate`` is 0).
        Otherwise no intersection of the curves was found, ``rate`` and ``pressure`` are
        NaN, and ``last_rate`` is where the search ended:

        * ``"inflow_above_outflow"``: the inflow curve lies above the outflow curve at the
          maximum inflow rate (``last_rate``), and the outflow curve does not pass above
          it on the way there: once it flows, the well produces all that the reservoir
          gives. At lower rates the outflow curve may be above the inflow curve, as for a
          well that has to be unloaded before it flows;
        * ``"outflow_undefined"``: the outflow curve stops (NaN) while still below the
          inflow curve; ``last_rate`` is the highest rate at which it could be computed.
          Also an outflow curve that has a value at no rate of the search: nothing was
          computed, and ``last_rate`` is NaN;
        * ``"discontinuous"``: one curve jumps past the other at ``last_rate`` (for
          example at a flow-regime boundary of the outflow curve), so they pass each
          other without meeting. Also curves that pass each other between two rates
          next to each other among the smallest numbers that a float holds, and differ
          at one of them by more than the tolerance allows (:func:`operating_point`).
    last_rate
        Rate at which the search ended, m³/s: ``rate`` when the curves meet or the well
        does not flow, and what ``status`` says otherwise. The pressure of the inflow
        curve there is ``inflow.pressure(last_rate)``. NaN for a result built without
        it.
    diagnostics
        What the outflow curve reported at the rates of the search, each distinct
        :class:`~rodlift.exceptions.Diagnostic` once, in the order of the search: for a
        curve of :func:`tubing_outflow`, what its pressure traverses reported (a
        traverse that stopped, an input outside the range of a correlation). A number
        that was read at many states, as the abscissa of a chart, is given as the range.
        A maximum rate of the inflow at which the liquid alone would flow at 100 m/s or
        more in the pipe, as when it was given in m³/d, is one
        :class:`~rodlift.exceptions.UnitsWarning` about the inflow. And, where
        the curves meet but the inflow curve is above the outflow curve again at the
        maximum inflow rate, a :class:`~rodlift.exceptions.RodliftWarning` that names
        that second stable state. And, where the bisection ended at two rates next to
        each other among the smallest numbers that a float holds, a
        :class:`~rodlift.exceptions.ConvergenceWarning` that names them. None of it is
        issued as a warning.

    Notes
    -----
    ``ok`` and ``raise_for_status()`` are the same in every result of rodlift that has
    a ``status``; "Results that did not succeed" in *Scope* has the list of the status
    names and says which values are NaN for each.
    """

    _: KW_ONLY
    rate: float = field(metadata=of_kind("liquid_rate"))
    pressure: float = field(metadata=of_kind("pressure"))
    status: NodalStatus = "ok"
    last_rate: float = field(default=math.nan, metadata=of_kind("liquid_rate"))
    diagnostics: tuple[Diagnostic, ...] = ()

    def __post_init__(self) -> None:
        require_status(self, get_args(NodalStatus))

    @property
    def ok(self) -> bool:
        """Whether the curves meet: ``status`` is ``"ok"``."""
        return self.status == "ok"

    def raise_for_status(self) -> None:
        """Raise :class:`~rodlift.exceptions.StatusError` unless ``status`` is ``"ok"``."""
        raise_for_status(self)


@renamed_arguments(since="0.6.0", removal="2.0", bottom_temperature="bottomhole_temperature")
def tubing_outflow(
    pipe: Pipe,
    fluid: BlackOil,
    *,
    wellhead_pressure: float,
    bottomhole_temperature: float,
    surface_temperature: float,
    method: CorrelationMethod = "aziz_govier_fogarasi",
    segments: int | None = None,
) -> Callable[[float], float]:
    """Outflow curve of a flowing well: bottomhole pressure needed for a liquid rate.

    Each call marches :func:`rodlift.traverse.pressure_traverse` from the wellhead down to
    the bottom of ``pipe`` (sections ordered from the bottom up) and returns the pressure
    there, Pa; NaN if the traverse cannot reach the bottom.

    Parameters
    ----------
    pipe
        Tubing geometry, sections ordered from the bottom of the well (inlet) to the
        wellhead (outlet).
    fluid
        Produced black-oil fluid (GOR and water cut define the stream).
    wellhead_pressure
        Flowing wellhead pressure, Pa (absolute).
    bottomhole_temperature, surface_temperature
        Surrounding (geothermal) temperatures at the bottom of the well and at the
        wellhead, K.
    method
        Pressure-gradient correlation (see :func:`rodlift.flow.available_correlations`).
        Default ``"aziz_govier_fogarasi"``, the closest of the methods for wells to
        measured slow wells. Its paper tests it in bubble and slug flow: where its map
        has mist flow, as in a fast well or in one with much gas at a low pressure, its
        pressure drop was too low in most of the measured wells that have it, and it
        reports a :class:`~rodlift.exceptions.CorrelationRangeWarning`, which
        :func:`operating_point` keeps in its ``diagnostics`` (*Scope and limitations*,
        *Mist flow of Aziz, Govier & Fogarasi*).
    segments
        Number of segments of each traverse, as in
        :func:`~rodlift.traverse.pressure_traverse`: at least the number of sections of
        the pipe. Default: steps chosen by the
        traverse for its error tolerance, which keeps the curve free of the steps that
        a change of flow pattern leaves in a march with equal segments.

    Returns
    -------
    Callable[[float], float]
        Function ``outflow(rate)``: the absolute pressure at the bottom of ``pipe``, Pa,
        needed to carry the stock-tank liquid rate ``rate`` (oil + water, m³/s, positive)
        to the wellhead; NaN if the traverse cannot reach the bottom.

    Raises
    ------
    InvalidInputError
        If ``wellhead_pressure`` is not positive, a temperature is not a number, or
        ``segments`` is fewer than the sections of the pipe. ``outflow(rate)`` raises
        what :func:`~rodlift.traverse.pressure_traverse` refuses: a rate that is not
        positive, an unknown ``method``, a temperature that is not positive.

    Warns
    -----
    UnitsWarning
        If ``wellhead_pressure`` is outside 5 kPa to 1 GPa, or a temperature outside 200
        to 700 K: a value in other units than Pa and K. ``outflow(rate)`` issues no
        warning: what its traverses report goes to :func:`operating_point`, which keeps
        it in its result, and is dropped otherwise.

    Examples
    --------
    >>> from rodlift import units
    >>> from rodlift.nodal import tubing_outflow
    >>> from rodlift.pvt import BlackOil
    >>> from rodlift.traverse import Pipe
    >>> well = Pipe.vertical_well(depth=2000.0, diameter=0.062)
    >>> fluid = BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3)
    >>> outflow = tubing_outflow(
    ...     well, fluid, wellhead_pressure=1.5e6,
    ...     bottomhole_temperature=units.degc_to_k(80), surface_temperature=units.degc_to_k(30),
    ...     segments=40,
    ... )
    >>> round(float(outflow(300 / 86400)) / 1e6, 2)  # MPa at 300 m³/d
    14.99
    """
    wellhead_pressure = require_number("wellhead_pressure", wellhead_pressure, positive=True)
    bottomhole_temperature, surface_temperature = require_numbers(
        ("bottomhole_temperature", "surface_temperature"),
        bottomhole_temperature,
        surface_temperature,
    )
    if segments is not None:
        _check_segments(segments, pipe)
    # Unit mistakes are reported once here. What the traverses report is not a warning of
    # the curve: it goes to a function that collects it (operating_point), if there is one.
    check_pressure("wellhead_pressure", wellhead_pressure)
    check_temperature("bottomhole_temperature", bottomhole_temperature)
    check_temperature("surface_temperature", surface_temperature)

    def outflow(rate: float) -> float:
        with collect() as said:
            r = pressure_traverse(
                pipe,
                fluid,
                liquid_rate=rate,
                pressure=wellhead_pressure,
                start="outlet",
                inlet_temperature=bottomhole_temperature,
                outlet_temperature=surface_temperature,
                method=method,
                segments=segments,
            )
        relay(said)
        return r.end_pressure if r.complete else math.nan

    return outflow


_LOW_RATE_HALVINGS = 20  # below the first scanned rate, down to about 1e-6 of it
# The curves count as meeting when they differ by less than this many times ``tolerance``
# (relative, on the rate) times the reservoir pressure. Across the last bracket of the
# bisection a smooth pair of curves changes by |d(gap)/d ln q| x tolerance, and that
# logarithmic slope is a few reservoir pressures at most (5 for Vogel's curve at its
# maximum rate, twice the node pressure for a friction-dominated outflow curve).
_AGREEMENT_FACTOR = 100.0
_SMALLEST_TOLERANCE: Final = sys.float_info.epsilon
"""The distance from 1 to the next float, 2.2e-16. Two rates that a float tells apart are
1.1e-16 to 2.2e-16 of their size from each other, and a bracket of the bisection cannot
close below that: with a smaller tolerance the search did not end (issue #534)."""
_OPERATING_POINT_NUMBERS = (
    "wellhead_pressure", "pump_temperature", "surface_temperature", "damping_viscosity",
    "pressure_below_pump", "minimum_intake_pressure", "tolerance",
)  # fmt: skip


def operating_point(
    inflow: InflowPerformance,
    outflow: Callable[[float], float],
    *,
    points: int = 40,
    tolerance: float = 1e-6,
) -> NodalResult:
    """Rate at which the inflow and outflow curves intersect.

    ``outflow(q)`` is the pressure the well needs at the node to carry the stock-tank
    liquid rate ``q`` (m³/s), for example :func:`tubing_outflow`. The difference between
    the two curves is scanned at ``points`` rates up to the maximum inflow rate, and the
    highest-rate crossing at which the outflow curve passes above the inflow curve is
    refined by bisection: an outflow curve that first falls and then rises with the rate
    can cut the inflow curve twice, and only the higher rate is a stable operating point.
    If the inflow curve is above the outflow curve again at the maximum rate, that is a
    second stable state: the crossing is returned, and a diagnostic names the second.
    Without such a crossing, a well whose inflow curve is above its outflow curve at the
    maximum rate is ``"inflow_above_outflow"``. If the outflow curve is above the inflow
    curve at every scanned rate, rates below the first one are tried by halving it (down
    to about a millionth of it) before reporting ``"no_flow"``.

    The result is ``"ok"`` only if the two curves agree to within ``100 × tolerance``
    times the reservoir pressure (0.01 % of it by default) at both ends of the last
    bisection interval, which encloses the returned rate. A sign change of their
    difference that is not an intersection is reported by its own ``status`` (see
    :class:`NodalResult`): the outflow curve ending (NaN) below the inflow curve, or a
    jump of one of the curves.

    The smallest numbers that a float holds are 5e-324 apart. The tolerance of a rate
    below about ``2.5e-324 / tolerance`` (2.5e-318 m³/s by default) is less than half of
    that, which a float holds as zero, and a bisection among such rates ends at two of
    them that are next to each other. A :class:`~rodlift.exceptions.ConvergenceWarning`
    among the ``diagnostics`` names the two, and the status follows from the same rule:
    ``"ok"`` if the curves agree at both that closely, and ``"discontinuous"`` if they do
    not, no rate that a float holds being one at which they meet.

    Parameters
    ----------
    inflow
        Inflow performance relationship (:mod:`rodlift.inflow`).
    outflow
        Node pressure needed at a rate, Pa (NaN where it cannot be computed).
    points
        Number of rates scanned.
    tolerance
        Relative tolerance on the rate, at least 2.2e-16 (``sys.float_info.epsilon``):
        two rates that a float tells apart are 1.1e-16 to 2.2e-16 of their size from
        each other. It also sets how closely the curves must agree in pressure for the
        status ``"ok"``. Whatever the tolerance, the outflow curve is computed at the
        ``points`` rates of the scan and at no more than 75 others.

    Returns
    -------
    NodalResult
        Stock-tank liquid rate (m³/s) and node pressure (Pa, absolute) at the operating
        point, with ``status`` ``"ok"``; ``"ok"`` at the maximum inflow rate if the
        curves meet exactly there. If the outflow curve is above the inflow curve at
        every rate (``"no_flow"``), a rate of 0 and the reservoir pressure. Otherwise
        (``"inflow_above_outflow"``, ``"outflow_undefined"``, ``"discontinuous"``)
        ``rate`` and ``pressure`` are NaN, and ``last_rate`` says where the search ended
        (:class:`NodalResult`).

    Raises
    ------
    InvalidInputError
        If ``inflow`` lacks ``rate``, ``pressure``, ``max_rate`` or
        ``reservoir_pressure``; if ``outflow`` cannot be called; if ``points`` is not an
        integer of at least 2; or if ``tolerance`` is not a finite number of at least
        ``sys.float_info.epsilon``. Also what
        ``outflow`` raises at a rate of the search: a curve of :func:`tubing_outflow`
        with an unknown ``method``, for example.

    Examples
    --------
    A well with a constant productivity index and an outflow curve that rises linearly
    with the rate:

    >>> from rodlift.inflow import LinearIPR
    >>> from rodlift.nodal import operating_point
    >>> inflow = LinearIPR.from_test(20e6, 100 / 86400, pressure=12e6)
    >>> point = operating_point(inflow, lambda q: 6e6 + 2e9 * q)
    >>> point.status
    'ok'
    >>> round(float(point.rate) * 86400, 1)  # m³/d
    135.7
    >>> round(float(point.pressure) / 1e6, 2)  # MPa
    9.14
    """
    _check_inflow(inflow)
    given: object = outflow  # checked at run time, whatever its type
    if not callable(given):
        msg = (
            "outflow must be a function of the rate that returns the pressure the well "
            f"needs at the node, such as tubing_outflow(...); got {type(outflow).__name__}"
        )
        raise InvalidInputError(msg)
    tolerance = require_number("tolerance", tolerance, positive=True)
    if tolerance < _SMALLEST_TOLERANCE:
        msg = (
            f"tolerance must be at least {_SMALLEST_TOLERANCE!r} (sys.float_info.epsilon), "
            f"got {tolerance!r}: two rates that double precision tells apart are 1.1e-16 to "
            "2.2e-16 of their size from each other, and the search cannot enclose a rate "
            "more closely than that"
        )
        raise InvalidInputError(msg)
    require_count("points", points, minimum=2)
    # What the outflow curve reports at the rates of the search is kept, not warned.
    with collect() as said:
        found = _intersection(inflow, outflow, points, tolerance)
    kept = distinct(_of_the_inflow(each, inflow.max_rate) for each in said)
    return replace(found, diagnostics=plain(kept))


def _of_the_inflow(said: Diagnostic, max_rate: float) -> Diagnostic:
    """What a search says where a traverse says that its rate looks like one in another unit.

    The rates are those of the search, up to the maximum rate of the inflow, and not the
    caller's: what the caller gave is the inflow. Another report stays as it is.
    """
    if not isinstance(said, Reading) or _EXPECTS_RATES not in said.message:
        return said
    rate, velocity = (each.high for each in said.values)
    return Diagnostic(
        said.category,
        f"the maximum rate of the inflow, {max_rate:.4g} m³/s, is a liquid velocity of "
        f"{velocity * (max_rate / rate):.3g} m/s in the widest section of the pipe, and the "
        "search goes through the rates up to it; rodlift expects rates in m³/s (was the "
        "inflow given in m³/d or bbl/d?)",
    )


def _check_inflow(inflow: object) -> None:
    """Refuse an inflow curve that lacks what a search of the operating point reads."""
    missing = [name for name in ("rate", "pressure") if not callable(getattr(inflow, name, None))]
    missing += [name for name in ("max_rate", "reservoir_pressure") if not hasattr(inflow, name)]
    if missing:
        msg = (
            "inflow must be an inflow performance relationship (rodlift.inflow), with the "
            "methods rate and pressure and the properties max_rate and reservoir_pressure; "
            f"{type(inflow).__name__} has no {' and no '.join(missing)}"
        )
        raise InvalidInputError(msg)


def _intersection(
    inflow: InflowPerformance, outflow: Callable[[float], float], points: int, tolerance: float
) -> NodalResult:
    """The search of :func:`operating_point`, with its arguments checked."""
    q_max = inflow.max_rate
    agreement = _AGREEMENT_FACTOR * tolerance * inflow.reservoir_pressure
    computed = False  # whether the outflow curve had a value at a rate of the search

    def gap(q: float) -> float:
        nonlocal computed
        g = float(inflow.pressure(q)) - outflow(q)
        if math.isnan(g):
            return -math.inf  # no outflow value: too high
        computed = True
        return g

    def refine(lo_q: float, hi_q: float, lo_gap: float, hi_gap: float) -> NodalResult:
        # Bisection with inflow above outflow at lo_q and below at hi_q.
        while hi_q - lo_q > tolerance * hi_q:
            mid = 0.5 * (lo_q + hi_q)
            if mid in (lo_q, hi_q):  # no rate between them, near the smallest that there are
                report(_neighbours(lo_q, hi_q, tolerance), ConvergenceWarning)
                break
            mid_gap = gap(mid)
            if mid_gap < 0.0:
                hi_q, hi_gap = mid, mid_gap
            else:
                lo_q, lo_gap = mid, mid_gap
        q = 0.5 * (lo_q + hi_q)
        # A sign change is an intersection only if the difference closes with the
        # bracket: it does not where the outflow curve ends or where a curve jumps.
        if hi_gap == -math.inf:
            return _no_intersection("outflow_undefined", lo_q)  # the last rate with a value
        if max(lo_gap, -hi_gap) > agreement:
            return _no_intersection("discontinuous", q)
        return NodalResult(rate=q, pressure=float(inflow.pressure(q)), last_rate=q)

    rates = [q_max * (i + 1) / points for i in range(points)]
    rates[-1] = q_max
    gaps = [gap(q) for q in rates]
    for i in range(points - 1, 0, -1):
        if gaps[i - 1] >= 0.0 > gaps[i]:  # inflow above outflow at i - 1, below at i
            found = refine(rates[i - 1], rates[i], gaps[i - 1], gaps[i])
            if gaps[-1] >= 0.0:  # and not below it again at the maximum rate
                j = next(j for j in range(i + 1, points) if gaps[j] >= 0.0)
                report(_second_state(rates[j - 1], rates[j], q_max), RodliftWarning)
            return found
    # No crossing from above to below: the gaps that are not negative come last.
    if gaps[-1] >= 0.0:  # inflow above outflow at the maximum rate
        if gaps[-1] > agreement:
            return _no_intersection("inflow_above_outflow", q_max)
        return NodalResult(rate=q_max, pressure=float(inflow.pressure(q_max)), last_rate=q_max)
    # Outflow above inflow at every scanned rate: the curves may still cross below the
    # first one (the outflow curve may not be defined at zero rate), so halve it.
    hi_q, hi_gap = rates[0], gaps[0]
    for _ in range(_LOW_RATE_HALVINGS):
        lo_q = 0.5 * hi_q
        lo_gap = gap(lo_q)
        if lo_gap >= 0.0:
            return refine(lo_q, hi_q, lo_gap, hi_gap)
        hi_q, hi_gap = lo_q, lo_gap
    if not computed:  # no outflow pressure at any rate: nothing says that it does not flow
        return _no_intersection("outflow_undefined", math.nan)
    return NodalResult(
        rate=0.0, pressure=inflow.reservoir_pressure, status="no_flow", last_rate=0.0
    )


def _second_state(below: float, above: float, max_rate: float) -> str:
    """What is said of a well that is above its outflow curve again at the maximum rate."""
    return (
        "operating_point: the inflow curve is at or above the outflow curve again from a "
        f"rate between {below:.4g} and {above:.4g} m³/s up to the maximum inflow rate, "
        f"{max_rate:.4g} m³/s: a second stable state, at the maximum rate, which a well "
        "reaches if it is brought above that rate. The crossing at the lower rate is "
        "returned"
    )


def _neighbours(below: float, above: float, tolerance: float) -> str:
    """What is said of a bisection that ends at two rates with no float between them."""
    return (
        f"operating_point: the bisection ends at {below!r} and {above!r} m³/s, two rates "
        "next to each other among the smallest numbers that double precision holds: they "
        f"are further apart than the tolerance ({tolerance:g} of the rate), and there is "
        "no rate between them"
    )


def _no_intersection(status: NodalStatus, last_rate: float) -> NodalResult:
    """The result of a search that found no rate at which the curves meet."""
    return NodalResult(rate=math.nan, pressure=math.nan, status=status, last_rate=last_rate)


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True)
class RodPumpOperatingPoint(Result):
    """Operating point of a rod-pumped well.

    Attributes
    ----------
    rate
        Stock-tank liquid rate, m³/s. NaN if no balance was found (``"not_converged"``).
    intake_pressure
        Pump intake pressure, Pa. NaN if no balance was found.
    bottomhole_pressure
        Flowing bottomhole pressure, Pa. NaN if no balance was found.
    slippage
        Plunger slippage at the operating point, m³/s at pump conditions (0 if not
        requested).
    pump
        The :func:`~rodlift.rodpump.simulate` result at ``last_intake_pressure``: at
        the operating point, when there is one.
    status
        ``"ok"`` if, at ``intake_pressure``, the simulation ran normally and the pump's
        delivery less slippage equals the reservoir's supply within the tolerance.
        Otherwise the point is not a balance of pump and reservoir, and ``rate`` is only
        what the reservoir supplies at ``intake_pressure``:

        * ``"pumped_off"``: the pump could lift more than the reservoir supplies even
          at the lowest intake pressure allowed: the well then produces what the
          reservoir delivers at that pressure, and the pump fills partly (a fluid
          pound). ``pump`` is the simulation at the ``fillage`` at which the pump
          delivers that supply, or, where none was found, the one at which the search
          for it ended (see ``fillage``);
        * ``"flowing"``: delivery and supply balance at an intake pressure that is not
          below the pump discharge pressure, where both valves stay open and the well
          flows through the pump, which the simulator does not model (it counts the
          plunger displacement only, so ``rate`` is a lower bound);
        * ``"pump_tagging"``: the plunger reaches the standing valve at the intake
          pressure where delivery balances supply. The pump as it is spaced cannot run
          there. The point returned is the balance of the same pump with the valve
          spacing that it lacks, which is ``-pump.min_valve_spacing``: with that much
          more ``dead_space`` the well produces ``rate`` at ``intake_pressure`` (the
          delivery is ``pump.respaced_liquid_rate``, less slippage). If that pump
          would be pumped off, or the well would flow through it, the point is the
          one that those statuses describe, and the status still says that the pump
          tags there;
        * ``"not_pumping"``: no fluid goes through the valves of the pump (a gas-locked
          pump, or a plunger whose travel the stretch of the rods and of the tubing takes
          up; see :class:`~rodlift.rodpump.RodPumpResult`) at any intake pressure up to the
          static pressure of the reservoir, where the point is returned: the well does
          not produce;
        * ``"not_converged"``: no intake pressure was found at which delivery and
          supply agree within the tolerance (the delivery jumps past the supply at
          ``last_intake_pressure``). ``rate``, ``intake_pressure`` and
          ``bottomhole_pressure`` are NaN.
    last_intake_pressure
        Intake pressure at which the search ended, Pa: ``intake_pressure`` when a point
        was found, and the pressure at which the delivery jumps past the supply when
        none was. NaN for a result built without it.
    fillage
        The part of the volume that the pump takes in, at the intake pressure, that is
        the fluid of the well, as a fraction 0-1 (``fillage`` of
        :func:`~rodlift.rodpump.simulate`): 1 for a pump that fills with it. For a
        pumped-off well, the fillage at which the pump delivers what the reservoir
        supplies, the rest of what it takes in being gas at the intake pressure. NaN if
        no such fillage was found, and for a result built without it. A warning says
        which of four it is, and ``pump`` is then the simulation at the last fillage
        tried: the delivery jumps past the supply; the pump delivers the supply only
        with the well flowing through it; the reservoir supplies next to nothing, and
        the pump as little wherever it delivers nothing; or the simulator refuses the
        pump at the fillages below those at which it delivers more than the supply,
        and ``pump`` is the simulation at the lowest of these.
    liquid_fraction
        Liquid part of the volume that the pump takes in, at the intake pressure, as a
        fraction 0-1 (``liquid_fraction`` of ``pump``): below the fillage where the
        fluid of the well has free gas of its own at the intake. NaN where the fillage
        is, and for a result built without it.
    diagnostics
        What the simulations of the search reported, each distinct
        :class:`~rodlift.exceptions.Diagnostic` once, in the order of the search. Only
        what the simulation returned (``pump``) reported is issued as warnings, and
        with it, for a pumped-off pump whose search ends next to a fillage that the
        simulator refuses, what it reported at that fillage; the rest is here alone. A
        search tries intake pressures far from the operating point, so most of it says
        nothing about the point.

    Notes
    -----
    ``ok`` and ``raise_for_status()`` are the same in every result of rodlift that has
    a ``status``; "Results that did not succeed" in *Scope* has the list of the status
    names and says which values are NaN for each.
    """

    _: KW_ONLY
    rate: float = field(metadata=of_kind("liquid_rate"))
    intake_pressure: float = field(metadata=of_kind("pressure"))
    bottomhole_pressure: float = field(metadata=of_kind("pressure"))
    slippage: float = field(metadata=of_kind("liquid_rate"))
    pump: RodPumpResult
    status: OperatingPointStatus = "ok"
    last_intake_pressure: float = field(default=math.nan, metadata=of_kind("pressure"))
    diagnostics: tuple[Diagnostic, ...] = ()
    fillage: float = field(default=math.nan, metadata=of_kind("fraction"))
    liquid_fraction: float = field(default=math.nan, metadata=of_kind("fraction"))

    def __post_init__(self) -> None:
        require_status(self, get_args(OperatingPointStatus))

    @property
    def ok(self) -> bool:
        """Whether pump and reservoir balance in a normal pumping cycle: ``status`` is ``"ok"``."""
        return self.status == "ok"

    def raise_for_status(self) -> None:
        """Raise :class:`~rodlift.exceptions.StatusError` unless ``status`` is ``"ok"``."""
        raise_for_status(self)


@overload
def rod_pump_operating_point(
    inflow: InflowPerformance,
    system: RodPumpSystem,
    /,
    *,
    wellhead_pressure: float,
    pump_temperature: float,
    surface_temperature: float,
    damping_viscosity: float,
    pressure_below_pump: float = 0.0,
    minimum_intake_pressure: float = units.P_STANDARD,
    plunger_clearance: float | None = None,
    plunger_length: float | None = None,
    slippage_method: SlippageMethod = "patterson_2007",
    slippage_viscosity: float | None = None,
    points_per_cycle: int | None = None,
    tolerance: float = 1e-3,
    options: SimulationOptions | None = None,
) -> RodPumpOperatingPoint: ...
@overload
def rod_pump_operating_point(
    inflow: InflowPerformance,
    rods: RodString,
    tubing: Tubing,
    pump: Pump,
    motion: PolishedRodMotion,
    fluid: BlackOil,
    *,
    wellhead_pressure: float,
    pump_temperature: float,
    surface_temperature: float,
    damping_viscosity: float,
    pressure_below_pump: float = 0.0,
    minimum_intake_pressure: float = units.P_STANDARD,
    plunger_clearance: float | None = None,
    plunger_length: float | None = None,
    slippage_method: SlippageMethod = "patterson_2007",
    slippage_viscosity: float | None = None,
    points_per_cycle: int | None = None,
    tolerance: float = 1e-3,
    options: SimulationOptions | None = None,
) -> RodPumpOperatingPoint: ...
def rod_pump_operating_point(
    inflow: InflowPerformance,
    rods: RodString | RodPumpSystem,
    tubing: Tubing | None = None,
    pump: Pump | None = None,
    motion: PolishedRodMotion | None = None,
    fluid: BlackOil | None = None,
    *,
    wellhead_pressure: float,
    pump_temperature: float,
    surface_temperature: float,
    damping_viscosity: float,
    pressure_below_pump: float = 0.0,
    minimum_intake_pressure: float = units.P_STANDARD,
    plunger_clearance: float | None = None,
    plunger_length: float | None = None,
    slippage_method: SlippageMethod = "patterson_2007",
    slippage_viscosity: float | None = None,
    points_per_cycle: int | None = None,
    tolerance: float = 1e-3,
    options: SimulationOptions | None = None,
) -> RodPumpOperatingPoint:
    """Rate and pump intake pressure at which a rod pump matches the well's inflow.

    The bottomhole pressure is the pump intake pressure plus ``pressure_below_pump``
    (the static pressure of the fluid between the pump intake and the mid-perforations;
    0 when the pump is set there). At an intake pressure ``p`` the reservoir supplies
    ``inflow.rate(p + pressure_below_pump)`` and the pump delivers the stock-tank liquid
    of the fluid it takes in (``liquid_rate`` of the simulation, from the effective
    plunger stroke) less the plunger slippage (when a clearance is given); the delivered
    rate rises with ``p`` while the supply falls, and the intake pressure where they
    agree is found by bisection.

    A pump that could lift more than the reservoir supplies at
    ``minimum_intake_pressure`` has no such pressure: the well is pumped off. It
    produces what the reservoir supplies there, and the pump fills partly: the rest of
    what it takes in is gas at the intake pressure (``fillage`` of
    :func:`~rodlift.rodpump.simulate`). The pump that fills delivers that supply or
    more, and a pump with none of the well's fluid in what it takes in delivers nothing:
    a fillage between the two at which the delivery equals the supply is found by
    bisection too, at that intake pressure. The delivery need not fall with the fillage
    all the way (the load that stays on the rods moves the bottom of the plunger's
    stroke), so more than one fillage can balance the reservoir, and the search returns
    one of them. The simulation returned is that of the pump filled so, with the late
    drop of the load on its downstroke, and every fillage tried is a whole simulation.

    The gas that fills the rest of the pump is there in any amount, at the intake
    pressure: the search has no gas balance of the annulus. It goes up the tubing with
    the fluid and lightens it. At a lowest intake pressure of several megapascals that
    is much gas, and the discharge pressure can fall to the intake pressure: the well
    would then flow through the pump, which the simulator does not model. So it can
    where the reservoir supplies very little, at a fillage of the order of a thousandth
    of the ratio of the intake pressure to the wellhead pressure (0.0013 with 1.5 MPa
    and 1 MPa): so little of what then flows in the tubing is liquid that its traverse
    takes it as gas that carries its liquid, and the discharge pressure falls to that
    of a column of gas (:func:`~rodlift.rodpump.discharge_pressure`, whose warning the
    point then has). A fillage found with the intake pressure not below the discharge
    pressure is not one of a pump at work, and the point has none (NaN), which a
    :class:`~rodlift.exceptions.SimulationWarning` says.

    The point has no fillage in two more cases. A reservoir that supplies next to
    nothing at the lowest intake pressure, within ``tolerance`` of none, is balanced by
    a pump that delivers nothing, at whatever fillage it does: one through whose
    valves no fluid goes, or one that takes in no more than the liquid that slips
    past its plunger. None of these fillages is that of the well, and a
    :class:`~rodlift.exceptions.SimulationWarning` says so. And the simulator can
    refuse the pump at a fillage, as where the correlation of the tubing has no value
    for that much gas. Such a fillage is taken as one at which the pump delivers less
    than the supply, and the search goes on above it; where the pump still delivers
    more than the supply next to the fillages refused, there is no balance, and a
    :class:`~rodlift.exceptions.ConvergenceWarning` has what the simulator said. What
    it reported before, at the fillage refused, comes with the warnings of the
    simulation returned: the warning of the traverse that says which correlation has
    no value, and where.

    The liquid that slips past the plunger on the upstroke comes back into the barrel
    and fills part of it in place of fluid from the well. The volume that the pump takes
    in is therefore shared between the two, as in Takacs' Eq. 4.91 [Takacs2015]_, and
    the liquid delivered falls in proportion to the volume left for the well's fluid.
    With free gas at the intake, a volume of slippage displaces that volume of gas and
    liquid together, so the liquid delivered falls by less than the slippage.

    The result is ``"ok"`` only if the simulation at the returned intake pressure ran
    normally (``pump.status`` ``"ok"``) and its delivery matches the supply within
    ``tolerance``; any other outcome has its own ``status`` (see
    :class:`RodPumpOperatingPoint`). Warnings from the intermediate simulations (for
    example correlation-range warnings at low intake pressures) are not repeated; those
    of the simulation that is returned are. ``diagnostics`` has them all, also what a
    simulation reported before it refused a fillage.

    Parameters
    ----------
    inflow
        Inflow performance relationship of the well (liquid rate).
    rods, tubing, pump, motion, fluid, wellhead_pressure, pump_temperature, \
surface_temperature, damping_viscosity, points_per_cycle
        As in :func:`~rodlift.rodpump.simulate`. In place of the five parts of the
        well, the second argument may be a :class:`~rodlift.rodpump.RodPumpSystem`
        that holds them: ``rod_pump_operating_point(inflow, system, ...)``.
    options
        Numerical choices of every simulation of the search
        (:class:`~rodlift.rodpump.SimulationOptions`): the number of cycles, the damping
        factor, the correlation and the roughness of the tubing traverse, and the
        points of a cycle, in place of ``points_per_cycle``.
    pressure_below_pump
        Bottomhole pressure minus pump intake pressure, Pa: negative for a pump set
        below the perforations.
    minimum_intake_pressure
        Lowest pump intake pressure considered, Pa (absolute). With a pump below the
        perforations the search starts higher if the bottomhole pressure would be
        negative here: at ``-pressure_below_pump``, where it is zero, and the reservoir
        supplies ``inflow.max_rate``.
    plunger_clearance, plunger_length
        Diametral plunger-barrel clearance and plunger length, m. When both are given,
        the slippage of :func:`~rodlift.rodpump.plunger_slippage` is subtracted from the
        volume that the pump takes in over its effective stroke.
    slippage_method
        Slippage method (default ``"patterson_2007"``). A method that takes the pumping
        speed is given that of the motion. ``"laminar"`` is also given the stroke of the
        plunger in its barrel at each intake pressure tried (``pump_stroke`` of the
        simulation; ``respaced_pump_stroke`` for a pump that tags), so that its slippage
        has the drag of the moving plunger. Its plunger is on the axis of the barrel
        (an ``eccentricity`` of 0).
    slippage_viscosity
        Viscosity of the leaking liquid at pump conditions, Pa·s (default:
        ``damping_viscosity``).
    tolerance
        Relative tolerance on the rate: the largest difference between the pump's
        delivery and the reservoir's supply, as a fraction of the larger of the two.
        Positive and finite.
        Rates below this fraction of the maximum inflow rate count as zero (a pump that
        delivers nothing balances the reservoir at its static pressure).

    Returns
    -------
    RodPumpOperatingPoint
        Stock-tank liquid rate (m³/s), pump intake and flowing bottomhole pressures (Pa,
        absolute), plunger slippage (m³/s at pump conditions) and the pump simulation at
        the operating point. ``status`` is ``"ok"`` only for a balance of pump and
        reservoir; for example it is ``"pumped_off"`` when the pump could lift more
        than the reservoir supplies at ``minimum_intake_pressure``, and the result
        then has the ``fillage`` of the pump.

    Raises
    ------
    InvalidInputError
        If ``inflow`` lacks ``rate``, ``pressure``, ``max_rate`` or
        ``reservoir_pressure``; if ``tolerance`` is not positive and finite; if the
        reservoir pressure is too low for the well to produce above the minimum
        intake pressure; if ``points_per_cycle`` is too small to divide the rod string
        into two grid cells; if a stress wave takes longer than one pumping cycle to
        travel the rod string, or the pumping speed is 400 strokes/min or more and the
        ``options`` do not give the cycles (:func:`~rodlift.rodpump.simulate`); if the
        tubing traverse for the discharge pressure of the pump that fills cannot reach
        the pump; or if the inflow curve was made for another water cut than that of
        the fluid (a curve that has a ``water_cut``, as
        :class:`~rodlift.inflow.CompositeIPR`).
    CorrelationDomainError
        From :func:`~rodlift.rodpump.simulate`, if the fluid model has no value at a
        pressure of the chamber of the pump that fills. Neither error ends the search
        for the fillage of a pumped-off pump: a fillage at which the simulator refuses
        the pump is one without a run (see above).

    Warns
    -----
    RodliftWarning
        The warnings of the simulation that is returned (for example a
        :class:`~rodlift.exceptions.SimulationWarning` when the well would flow without
        the pump). With them, for a pumped-off well whose search ends next to a
        fillage that the simulator refuses, what it reported at that fillage.
    SimulationWarning
        If the plunger reaches the standing valve where the pump would balance the
        reservoir (``status`` ``"pump_tagging"``); if a pumped-off pump delivers what
        the reservoir supplies only with the well flowing through it; or if the
        reservoir supplies next to nothing and the pump delivers nothing at the
        fillage tried (``fillage`` is NaN in both).
    ConvergenceWarning
        If no balance was found (``status`` ``"not_converged"``), or, for a pumped-off
        well, no fillage at which the pump delivers what the reservoir supplies: the
        delivery jumps past the supply, or the simulator refuses the fillages below
        those at which the pump delivers more (``fillage`` is NaN).
    UnitsWarning
        If a pressure or temperature looks like psi/bar or °C/°F.

    Notes
    -----
    The "Designing a rod-pumped well" guide of the documentation works through a
    complete example, from the inflow relationship to the operating point.
    """
    _check_inflow(inflow)
    well = _as_system(rods, tubing, pump, motion, fluid)
    pump, motion = well.pump, well.motion
    options = _as_options(options, points_per_cycle=points_per_cycle)
    _check_water_cut(inflow, well.fluid)
    (
        wellhead_pressure, pump_temperature, surface_temperature, damping_viscosity,
        pressure_below_pump, minimum_intake_pressure, tolerance,
    ) = require_numbers(
        _OPERATING_POINT_NUMBERS, wellhead_pressure, pump_temperature, surface_temperature,
        damping_viscosity, pressure_below_pump, minimum_intake_pressure, tolerance,
    )  # fmt: skip
    plunger_clearance, plunger_length, slippage_viscosity = (
        None if value is None else require_number(name, value, finite=False)
        for name, value in (
            ("plunger_clearance", plunger_clearance),
            ("plunger_length", plunger_length),
            ("slippage_viscosity", slippage_viscosity),
        )
    )
    lowest, p_top = _search_range(
        inflow,
        pressure_below_pump=pressure_below_pump,
        minimum_intake_pressure=minimum_intake_pressure,
        wellhead_pressure=wellhead_pressure,
        pump_temperature=pump_temperature,
        surface_temperature=surface_temperature,
        plunger=(plunger_clearance, plunger_length),
        tolerance=tolerance,
    )
    viscosity = damping_viscosity if slippage_viscosity is None else slippage_viscosity

    searched: list[Diagnostic] = []  # what the simulations of the search reported

    def pumped(p: float, fillage: float = 1.0) -> _Trial:
        with collect() as said:
            result = _run_or_keep(
                lambda: simulate(
                    well,
                    intake_pressure=p,
                    wellhead_pressure=wellhead_pressure,
                    pump_temperature=pump_temperature,
                    surface_temperature=surface_temperature,
                    damping_viscosity=damping_viscosity,
                    fillage=fillage,
                    options=options,
                ),
                said,
                searched,
            )
            slip = 0.0
            if plunger_clearance is not None and plunger_length is not None:
                # The laminar method takes the stroke of the plunger too, for the drag
                # of its motion: the stroke in the barrel of the simulated pump.
                laminar = slippage_method == "laminar"
                slip = float(
                    plunger_slippage(
                        plunger_diameter=pump.plunger_diameter,
                        clearance=plunger_clearance,
                        plunger_length=plunger_length,
                        pressure_difference=max(result.discharge_pressure - p, 0.0),
                        viscosity=viscosity,
                        method=slippage_method,
                        strokes_per_minute=motion.strokes_per_minute,
                        stroke_length=result.respaced_pump_stroke if laminar else None,
                    )
                )
            # Volume taken in per unit time over the effective stroke, at the intake.
            # Those of the simulated pump: for a pump that tags, of the same pump with
            # the valve spacing that it lacks.
            taken_in = result.respaced_effective_pump_stroke * pump.area / motion.period
            rate = _delivered_rate(result.respaced_liquid_rate, taken_in, slip)
        # Unit mistakes are left out: they were reported above, for the arguments given.
        ours = tuple(d for d in said if not issubclass(d.category, UnitsWarning))
        searched.extend(ours)
        return _Trial(p, rate, slip, result, ours)

    def supplied(p: float) -> float:
        return float(inflow.rate(min(p + pressure_below_pump, inflow.reservoir_pressure)))

    def point(
        trial: _Trial, status: OperatingPointStatus, *, filled: bool = True
    ) -> RodPumpOperatingPoint:
        # ``filled``: the fillage of the trial, and its liquid fraction, are those of the
        # point (they are not where no fillage was found at which a pumped-off pump
        # delivers the supply).
        messages = trial.warnings
        if trial.result.status == "pump_tagging" and status != "not_converged":
            # Whatever point the search found, it is of the pump with the spacing it lacks.
            status, messages = "pump_tagging", _warn_about_tagging(trial, status)
        repeat(messages)  # of the simulation returned
        # Without a balance there is no point: only the pressure where the search ended.
        intake = math.nan if status == "not_converged" else trial.pressure
        return RodPumpOperatingPoint(
            rate=math.nan if math.isnan(intake) else supplied(intake),
            intake_pressure=intake,
            bottomhole_pressure=intake + pressure_below_pump,
            slippage=trial.slippage,
            pump=trial.result,
            status=status,
            last_intake_pressure=trial.pressure,
            diagnostics=plain(distinct(searched)),
            fillage=trial.result.fillage if filled else math.nan,
            liquid_fraction=trial.result.liquid_fraction if filled else math.nan,
        )

    def balanced(trial: _Trial) -> bool:
        s = supplied(trial.pressure)
        # Also when both are negligible: a pump that delivers nothing balances the
        # reservoir at its static pressure, where the relative difference never closes.
        negligible = tolerance * inflow.max_rate
        return (
            abs(trial.rate - s) <= tolerance * max(s, trial.rate)
            or max(s, trial.rate) <= negligible
        )

    lo = pumped(lowest)
    if lo.rate >= supplied(lo.pressure):
        partly, found = _partly_filled(lo, pumped, supplied(lo.pressure), balanced, searched)
        return point(partly, "pumped_off", filled=found)
    # Bisection on the intake pressure: at ``lo`` the pump delivers less than the
    # reservoir supplies, or the simulation failed there (no delivery); at ``hi_p`` it
    # delivers more (at the top pressure the reservoir supplies nothing).
    hi_p = p_top
    best = lo
    for _ in range(60):
        best = pumped(0.5 * (lo.pressure + hi_p))
        if balanced(best):
            if best.result.status == "not_pumping":
                # Nothing delivered up to the static pressure, where nothing is supplied.
                return point(best, "not_pumping")
            flowing = best.pressure >= best.result.discharge_pressure
            return point(best, "flowing" if flowing else "ok")
        if best.rate < supplied(best.pressure):
            lo = best
        else:
            hi_p = best.pressure
        if hi_p - lo.pressure <= 1e-9 * p_top:
            break
    # The interval closed on a jump of the delivery instead of a balance.
    if lo.result.status == "not_pumping":
        return point(lo, "not_pumping")
    report(
        f"no pump intake pressure balances the pump and the reservoir: at {best.pressure:.6g} "
        f"Pa the pump delivers {best.rate:.4g} m³/s and the reservoir supplies "
        f"{supplied(best.pressure):.4g} m³/s (status 'not_converged')",
        ConvergenceWarning,
    )
    return point(best, "not_converged")


_REFUSED: Final = (InvalidInputError, CorrelationDomainError)
"""What :func:`~rodlift.rodpump.simulate` raises where it has no run of a pump: a tubing
traverse that stops before the pump, and a fluid model without a value. Not the error of
a run that is not finite, which is a defect of the package."""


def _run_or_keep(
    run: Callable[[], RodPumpResult], said: list[Diagnostic], searched: list[Diagnostic]
) -> RodPumpResult:
    """The result of ``run``, a simulation of a search inside a block of ``collect``.

    Where the simulator refuses the pump (``_REFUSED``), what it reported before, the
    list ``said`` of the block, says why: which correlation has no value, and where. It
    goes to the reports of the search, ``searched``, unit mistakes left out as for the
    other simulations, and the error goes on: a fillage that is refused is not the
    point, and the search for the fillage of a pumped-off pump goes on without it.
    """
    try:
        return run()
    except _REFUSED:
        searched.extend(d for d in said if not issubclass(d.category, UnitsWarning))
        raise


def _partly_filled(
    full: _Trial,
    pumped: Callable[[float, float], _Trial],
    supply: float,
    balanced: Callable[[_Trial], bool],
    searched: list[Diagnostic],
) -> tuple[_Trial, bool]:
    """The pumped-off pump at the fillage at which it delivers the supply.

    ``full`` is the pump that fills, at the lowest intake pressure of the search: it
    delivers ``supply``, what the reservoir gives there, or more. With no fluid of the
    well in what it takes in, the pump delivers nothing. The fillage between the two at
    which the delivery and the supply agree is found by bisection, each fillage a
    simulation (``pumped``, of the intake pressure and the fillage). Returns the trial
    at which the search ended, and whether that is the pump of the point: the two agree
    there (``balanced``), with a pump that delivers something and the intake pressure
    below the discharge pressure. Where it is not, a warning says why:

    * a :class:`~rodlift.exceptions.ConvergenceWarning` where the two agree at no
      fillage tried. The delivery jumps past the supply, or the simulator refuses the
      pump (``_REFUSED``) at the fillages below those at which it delivers more than
      the supply. The pump that fills ran with the same inputs, so what is refused is
      the gas of the fillage, as by a correlation of the tubing that has no value for
      that much gas. A fillage that is refused counts as one at which the pump delivers
      less than the supply, and the search goes on above it; if it ends there, the
      trial returned is the one next to the fillages refused, at the lowest fillage
      tried at which the pump delivers more than the supply. Its warnings have, after
      its own, what the simulator reported at the fillage refused next below it: what
      ``searched``, the reports of the search, got from that simulation;
    * a :class:`~rodlift.exceptions.SimulationWarning` where they agree only because the
      supply is next to nothing and the pump delivers nothing: no fluid goes through
      its valves, as at every fillage at which it does not pump, or the liquid that
      slips past its plunger fills the whole volume that it takes in;
    * a :class:`~rodlift.exceptions.SimulationWarning` where they agree only with the
      well flowing through the pump: the gas of the fillage has made the tubing that
      light, or so little of what flows in it is liquid that its traverse took it as
      gas (:func:`~rodlift.rodpump.discharge_pressure`).
    """
    if balanced(full):
        return full, True
    less, more = 0.0, 1.0  # the fillages between which the delivery passes the supply
    best, fillage = full, 1.0
    above = full  # the trial at ``more``
    # What the simulator said when it refused the fillage ``less``, if it did (the name
    # of its error where that says nothing), and what it reported there before. Not the
    # error itself: it holds the frames of the simulation that it ended, and they the
    # frame of this search, which would hold the error in turn, so that nothing of the
    # refused simulation would be freed before the collector of cycles ran.
    refusal: str | None = None
    reported: tuple[Diagnostic, ...] = ()
    while more - less > 1e-9:  # thirty halvings
        fillage = 0.5 * (less + more)
        said = len(searched)
        try:
            best = pumped(full.pressure, fillage)
        except _REFUSED as error:
            less, refusal = fillage, str(error) or type(error).__name__
            reported = tuple(searched[said:])
            continue
        if balanced(best):
            if best.rate <= 0.0:
                if best.result.respaced_effective_pump_stroke <= 0.0:
                    why = (
                        "no fluid goes through the valves of the pump. It delivers nothing "
                        "there, as at every fillage at which it does not pump"
                    )
                else:
                    why = (
                        f"the liquid that slips past the plunger ({best.slippage:.4g} m³/s) "
                        "fills the whole volume that the pump takes in. It delivers nothing "
                        "there, as at every fillage at which it takes in no more than slips"
                    )
                report(
                    "the fillage of the pumped-off pump was not found: the reservoir "
                    f"supplies next to nothing at {best.pressure:.6g} Pa ({supply:.4g} "
                    "m³/s, which counts as none within the tolerance), and at a fillage "
                    f"of {fillage:.10g} {why}, and none of them is the fillage of the "
                    "well. The simulation returned is that one, and the fillage of the "
                    "point has no value (NaN)",
                    SimulationWarning,
                )
                return best, False
            discharge = best.result.discharge_pressure
            if best.pressure < discharge:
                return best, True
            report(
                f"the fillage of the pumped-off pump was not found: at {fillage:.10g}, "
                "where the liquid that the plunger displaces is what the reservoir "
                f"supplies, the pump intake pressure ({best.pressure:.6g} Pa) is not below "
                f"the discharge pressure ({discharge:.6g} Pa; "
                f"{full.result.discharge_pressure:.6g} Pa for the pump that fills), and "
                "the well would flow through the pump, which the simulator does not "
                "model. The gas of the fillage goes up the tubing and makes it lighter, "
                "and where so little of what flows there is liquid that the traverse "
                "takes it as gas, the simulation says so. The simulation returned is "
                "that one, and the fillage of the point has no value (NaN)",
                SimulationWarning,
            )
            return best, False
        if best.rate < supply:
            less, refusal, reported = fillage, None, ()
        else:
            more, above = fillage, best
    if refusal is not None:
        report(
            "the search found no fillage that balances the pumped-off pump and the reservoir at "
            f"{above.pressure:.6g} Pa: at a fillage of {more:.10g} the pump delivers "
            f"{above.rate:.4g} m³/s and the reservoir supplies {supply:.4g} m³/s, and at "
            f"the fillage tried next below it, {more - less:.2g} lower, the simulator has "
            f"no run of the pump: {refusal}. What it "
            "reported at that fillage comes with the warnings of the simulation "
            f"returned, which is that at {more:.10g}, and the fillage of the point has "
            "no value (NaN)",
            ConvergenceWarning,
        )
        return replace(above, warnings=above.warnings + reported), False
    report(
        "the search found no fillage that balances the pumped-off pump and the reservoir at "
        f"{best.pressure:.6g} Pa: at a fillage of {fillage:.10g} the pump "
        f"delivers {best.rate:.4g} m³/s and the reservoir supplies {supply:.4g} m³/s. "
        "The simulation returned is that one, and the fillage of the point has no "
        "value (NaN)",
        ConvergenceWarning,
    )
    return best, False


def _check_water_cut(inflow: InflowPerformance, fluid: BlackOil) -> None:
    """Refuse an inflow curve that was made for another water cut than the fluid's."""
    of_curve = getattr(inflow, "water_cut", None)
    if of_curve is None:
        return
    if not math.isclose(float(of_curve), fluid.water_cut, rel_tol=1e-9, abs_tol=1e-9):
        msg = (
            f"the inflow curve has a water cut of {float(of_curve)!r} and the fluid one of "
            f"{fluid.water_cut!r}: the two describe different wells. Give both the same"
        )
        raise InvalidInputError(msg)


def _search_range(
    inflow: InflowPerformance,
    *,
    pressure_below_pump: float,
    minimum_intake_pressure: float,
    wellhead_pressure: float,
    pump_temperature: float,
    surface_temperature: float,
    plunger: tuple[float | None, float | None],
    tolerance: float,
) -> tuple[float, float]:
    """Check the arguments of :func:`rod_pump_operating_point`.

    Returns the lowest and the highest intake pressure of the search, Pa: the minimum
    intake pressure, or the one at which the bottomhole pressure is zero if that is
    higher (a pump below the perforations), and that of the static well.
    """
    require_finite("tolerance", tolerance, positive=True)
    require_finite("pressure_below_pump", pressure_below_pump)
    # Unit mistakes are reported once here, and left out of what the simulations report.
    check_pressure("wellhead_pressure", wellhead_pressure)
    check_pressure("minimum_intake_pressure", minimum_intake_pressure)
    check_temperature("pump_temperature", pump_temperature)
    check_temperature("surface_temperature", surface_temperature)
    require_finite("minimum_intake_pressure", minimum_intake_pressure, positive=True)
    if (plunger[0] is None) != (plunger[1] is None):
        msg = "give both plunger_clearance and plunger_length, or neither"
        raise InvalidInputError(msg)
    p_top = inflow.reservoir_pressure - pressure_below_pump
    if p_top <= minimum_intake_pressure:
        msg = (
            "the reservoir pressure less pressure_below_pump is not above the minimum "
            "intake pressure: the well cannot produce"
        )
        raise InvalidInputError(msg)
    # Below the perforations the intake carries the liquid between them: its pressure
    # is never below -pressure_below_pump, where the bottomhole pressure is zero.
    return max(minimum_intake_pressure, -pressure_below_pump), p_top


def _delivered_rate(liquid_rate: float, taken_in: float, slippage: float) -> float:
    """Stock-tank liquid delivered when slippage fills part of the barrel, m³/s.

    ``liquid_rate`` is the stock-tank liquid of the fluid that fills the volume
    ``taken_in`` (m³/s at the intake) when nothing leaks, and ``slippage`` the liquid
    that slips past the plunger (m³/s). That liquid comes back into the barrel on the
    upstroke and fills part of it in place of fluid from the well: the barrel is shared
    between the two, ``taken_in = well fluid + slippage`` (Takacs 2015, Eq. 4.91: the
    pump displacement is the volume of the oil and the water plus the slippage; with
    free gas, plus its volume too, Eq. 4.92). The liquid delivered is the liquid of the
    well fluid, which falls in proportion to the volume left for it. It is zero when
    the slippage takes the whole volume.
    """
    if slippage <= 0.0:
        return liquid_rate
    if taken_in <= 0.0:
        return 0.0
    return liquid_rate * max(1.0 - slippage / taken_in, 0.0)


@dataclass(frozen=True, slots=True)
class _Trial:
    """One simulation of the search: what the pump delivers at an intake pressure."""

    pressure: float
    rate: float  # stock-tank liquid delivered, less slippage, m³/s
    slippage: float
    result: RodPumpResult
    warnings: tuple[Diagnostic, ...]  # what the simulation reported, unit mistakes left out


_TAGGING: Final = "the plunger reaches the standing valve"
"""Start of the simulator's warning for a tagging pump, and of the one given here."""


def _warn_about_tagging(trial: _Trial, found: OperatingPointStatus) -> tuple[Diagnostic, ...]:
    """Say that the point returned is that of the pump with the valve spacing it lacks.

    ``found`` is the status that the point would have if the pump did not tag. Returns
    the warnings of the simulation without the simulator's own warning about the
    tagging, which this one replaces.
    """
    what = {
        "pumped_off": "which could lift more than the reservoir supplies there",
        "flowing": "through which the well would flow",
    }.get(found, "which balances the reservoir there")
    if found == "pumped_off" and trial.result.fillage < 1.0:
        # The pumped-off pump was simulated as it fills: partly.
        what += f" and fills partly (simulated at a fillage of {trial.result.fillage:.3g})"
    report(
        f"{_TAGGING} at the intake pressure of the point returned, {trial.pressure:.6g} Pa "
        f"(status 'pump_tagging'), and would pass it by {-trial.result.min_valve_spacing:.3g} "
        "m: the pump lacks that much valve spacing (dead_space). The point is that of the "
        f"same pump with the standing valve lower by that distance, {what}; as it is spaced, "
        "the pump cannot run there",
        SimulationWarning,
    )
    return tuple(d for d in trial.warnings if _TAGGING not in d.message)
