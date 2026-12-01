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
  intake as in Schmidt & Doty [Schmidt1989]_.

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
import warnings
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, TypeAlias

from rodlift import units
from rodlift._deprecate import renamed_arguments
from rodlift._validate import check_pressure, check_temperature, require_finite
from rodlift.exceptions import InvalidInputError, RodliftWarning
from rodlift.flow import CorrelationName
from rodlift.inflow import InflowPerformance
from rodlift.pvt import BlackOil
from rodlift.rodpump.intake import surface_liquid_rate
from rodlift.rodpump.kinematics import PolishedRodMotion
from rodlift.rodpump.model import Pump, RodString, Tubing
from rodlift.rodpump.simulate import RodPumpResult, simulate
from rodlift.rodpump.slippage import SlippageMethod, plunger_slippage
from rodlift.traverse import Pipe, pressure_traverse

__all__ = [
    "NodalResult",
    "NodalStatus",
    "OperatingPointStatus",
    "RodPumpOperatingPoint",
    "operating_point",
    "rod_pump_operating_point",
    "tubing_outflow",
]

NodalStatus: TypeAlias = Literal["ok", "no_flow"]
OperatingPointStatus: TypeAlias = Literal["ok", "pumped_off"]


@dataclass(frozen=True, slots=True)
class NodalResult:
    """Operating point of a flowing well.

    Attributes
    ----------
    rate
        Stock-tank liquid rate, m³/s (0 if the well does not flow).
    pressure
        Pressure at the node (flowing bottomhole pressure), Pa; the reservoir pressure
        if the well does not flow.
    status
        ``"ok"``, or ``"no_flow"`` if the outflow curve lies above the inflow curve at
        every rate.
    """

    rate: float
    pressure: float
    status: NodalStatus = "ok"


def tubing_outflow(
    pipe: Pipe,
    fluid: BlackOil,
    *,
    wellhead_pressure: float,
    bottom_temperature: float,
    surface_temperature: float,
    method: CorrelationName = "hagedorn_brown_modified",
    segments: int = 50,
) -> Callable[[float], float]:
    """Outflow curve of a flowing well: bottomhole pressure needed for a liquid rate.

    Each call marches :func:`rodlift.traverse.pressure_traverse` from the wellhead down to
    the bottom of ``pipe`` (sections ordered from the bottom up) and returns the pressure
    there, Pa; NaN if the traverse cannot reach the bottom.
    """
    require_finite("wellhead_pressure", wellhead_pressure, positive=True)
    # Unit mistakes are reported once here; the traverses' own warnings are silenced.
    check_pressure("wellhead_pressure", wellhead_pressure)
    check_temperature("bottom_temperature", bottom_temperature)
    check_temperature("surface_temperature", surface_temperature)

    def outflow(rate: float) -> float:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RodliftWarning)
            r = pressure_traverse(
                pipe,
                fluid,
                liquid_rate=rate,
                pressure=wellhead_pressure,
                start="outlet",
                inlet_temperature=bottom_temperature,
                outlet_temperature=surface_temperature,
                method=method,
                segments=segments,
            )
        return r.end_pressure if r.complete else math.nan

    return outflow


_LOW_RATE_HALVINGS = 20  # below the first scanned rate, down to about 1e-6 of it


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
    the two curves is scanned at ``points`` rates up to the maximum inflow rate and the
    highest-rate crossing is refined by bisection: an outflow curve that first falls and
    then rises with the rate can cut the inflow curve twice, and only the higher rate is
    a stable operating point. If the outflow curve is above the inflow curve at every
    scanned rate, rates below the first one are tried by halving it (down to about a
    millionth of it) before reporting ``"no_flow"``.

    Parameters
    ----------
    inflow
        Inflow performance relationship (:mod:`rodlift.inflow`).
    outflow
        Node pressure needed at a rate, Pa (NaN where it cannot be computed).
    points
        Number of rates scanned.
    tolerance
        Relative tolerance on the rate (positive).
    """
    require_finite("tolerance", tolerance, positive=True)
    if points < 2:
        msg = "points must be at least 2"
        raise InvalidInputError(msg)
    q_max = inflow.max_rate

    def gap(q: float) -> float:
        g = float(inflow.pressure(q)) - outflow(q)
        return -math.inf if math.isnan(g) else g  # no outflow value: too high

    def refine(lo_q: float, hi_q: float) -> NodalResult:
        # Bisection with inflow above outflow at lo_q and below at hi_q.
        while hi_q - lo_q > tolerance * hi_q:
            mid = 0.5 * (lo_q + hi_q)
            if gap(mid) < 0.0:
                hi_q = mid
            else:
                lo_q = mid
        q = 0.5 * (lo_q + hi_q)
        return NodalResult(rate=q, pressure=float(inflow.pressure(q)))

    rates = [q_max * (i + 1) / points for i in range(points)]
    rates[-1] = q_max
    gaps = [gap(q) for q in rates]
    for i in range(points - 1, 0, -1):
        if gaps[i - 1] >= 0.0 > gaps[i]:  # inflow above outflow at i - 1, below at i
            return refine(rates[i - 1], rates[i])
    if gaps[0] >= 0.0:  # inflow above outflow over the whole range scanned
        return NodalResult(rate=q_max, pressure=float(inflow.pressure(q_max)))
    # Outflow above inflow at every scanned rate: the curves may still cross below the
    # first one (the outflow curve may not be defined at zero rate), so halve it.
    hi_q = rates[0]
    for _ in range(_LOW_RATE_HALVINGS):
        lo_q = 0.5 * hi_q
        if gap(lo_q) >= 0.0:
            return refine(lo_q, hi_q)
        hi_q = lo_q
    return NodalResult(rate=0.0, pressure=inflow.reservoir_pressure, status="no_flow")


@dataclass(frozen=True, slots=True)
class RodPumpOperatingPoint:
    """Operating point of a rod-pumped well.

    Attributes
    ----------
    rate
        Stock-tank liquid rate, m³/s.
    intake_pressure
        Pump intake pressure, Pa.
    bottomhole_pressure
        Flowing bottomhole pressure, Pa.
    slippage
        Plunger slippage at the operating point, m³/s at pump conditions (0 if not
        requested).
    pump
        The :func:`~rodlift.rodpump.simulate` result at the operating point.
    status
        ``"ok"``; ``"pumped_off"`` if the pump could lift more than the reservoir
        supplies even at the lowest intake pressure allowed: the well then produces what
        the reservoir delivers at that pressure and the pump runs partly empty (fluid
        pound), which the simulator does not model.
    """

    rate: float
    intake_pressure: float
    bottomhole_pressure: float
    slippage: float
    pump: RodPumpResult
    status: OperatingPointStatus = "ok"


@renamed_arguments(fluid_viscosity="damping_viscosity", liquid_viscosity="slippage_viscosity")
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
    points_per_cycle: int = 200,
    tolerance: float = 1e-3,
) -> RodPumpOperatingPoint:
    """Rate and pump intake pressure at which a rod pump matches the well's inflow.

    The bottomhole pressure is the pump intake pressure plus ``pressure_below_pump``
    (the static pressure of the fluid between the pump intake and the mid-perforations;
    0 when the pump is set there). At an intake pressure ``p`` the reservoir supplies
    ``inflow.rate(p + pressure_below_pump)`` and the pump delivers the stock-tank liquid
    of its displacement less the plunger slippage (when a clearance is given); the
    delivered rate rises with ``p`` while the supply falls, and the intake pressure where
    they agree is found by bisection. Warnings from the intermediate simulations (for
    example correlation-range warnings at low intake pressures) are not repeated; check
    ``pump.status`` of the result.

    Parameters
    ----------
    inflow
        Inflow performance relationship of the well (liquid rate).
    rods, tubing, pump, motion, fluid, wellhead_pressure, pump_temperature, \
surface_temperature, damping_viscosity, points_per_cycle
        As in :func:`~rodlift.rodpump.simulate`.
    pressure_below_pump
        Bottomhole pressure minus pump intake pressure, Pa.
    minimum_intake_pressure
        Lowest pump intake pressure considered, Pa (absolute).
    plunger_clearance, plunger_length
        Diametral plunger-barrel clearance and plunger length, m. When both are given,
        the slippage of :func:`~rodlift.rodpump.plunger_slippage` is subtracted from the
        displacement.
    slippage_method
        Slippage method (default ``"patterson_2007"``).
    slippage_viscosity
        Viscosity of the leaking liquid at pump conditions, Pa·s (default:
        ``damping_viscosity``).
    tolerance
        Relative tolerance on the rate.

    Raises
    ------
    InvalidInputError
        If the reservoir pressure is too low for the well to produce above the minimum
        intake pressure.
    """
    require_finite("pressure_below_pump", pressure_below_pump)
    # Unit mistakes are reported once here; the simulations' own warnings are silenced.
    check_pressure("wellhead_pressure", wellhead_pressure)
    check_pressure("minimum_intake_pressure", minimum_intake_pressure)
    check_temperature("pump_temperature", pump_temperature)
    check_temperature("surface_temperature", surface_temperature)
    require_finite("minimum_intake_pressure", minimum_intake_pressure, positive=True)
    if (plunger_clearance is None) != (plunger_length is None):
        msg = "give both plunger_clearance and plunger_length, or neither"
        raise InvalidInputError(msg)
    p_top = inflow.reservoir_pressure - pressure_below_pump
    if p_top <= minimum_intake_pressure:
        msg = (
            "the reservoir pressure less pressure_below_pump is not above the minimum "
            "intake pressure: the well cannot produce"
        )
        raise InvalidInputError(msg)
    viscosity = damping_viscosity if slippage_viscosity is None else slippage_viscosity

    def pumped(p: float) -> tuple[float, float, RodPumpResult]:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RodliftWarning)
            result = simulate(
                rods,
                tubing,
                pump,
                motion,
                fluid,
                intake_pressure=p,
                wellhead_pressure=wellhead_pressure,
                pump_temperature=pump_temperature,
                surface_temperature=surface_temperature,
                damping_viscosity=damping_viscosity,
                points_per_cycle=points_per_cycle,
            )
            slip = 0.0
            if plunger_clearance is not None and plunger_length is not None:
                slip = float(
                    plunger_slippage(
                        plunger_diameter=pump.plunger_diameter,
                        clearance=plunger_clearance,
                        plunger_length=plunger_length,
                        pressure_difference=max(result.discharge_pressure - p, 0.0),
                        viscosity=viscosity,
                        method=slippage_method,
                        strokes_per_minute=motion.strokes_per_minute,
                    )
                )
            net = max(result.pump_displacement - slip, 0.0)
            rate = surface_liquid_rate(
                fluid,
                p,
                pump_temperature,
                net,
                gas_separation_efficiency=pump.gas_separation_efficiency,
            )
        return rate, slip, result

    def supplied(p: float) -> float:
        return float(inflow.rate(min(p + pressure_below_pump, inflow.reservoir_pressure)))

    lo = minimum_intake_pressure
    q_lo, slip_lo, res_lo = pumped(lo)
    if q_lo >= supplied(lo):
        return RodPumpOperatingPoint(
            rate=supplied(lo),
            intake_pressure=lo,
            bottomhole_pressure=lo + pressure_below_pump,
            slippage=slip_lo,
            pump=res_lo,
            status="pumped_off",
        )
    hi = p_top
    best = (q_lo, slip_lo, res_lo, lo)
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        q, slip, res = pumped(mid)
        best = (q, slip, res, mid)
        s = supplied(mid)
        if q < s:
            lo = mid
        else:
            hi = mid
        if abs(q - s) <= tolerance * max(s, q) or hi - lo <= 1e-9 * p_top:
            break
    q, slip, res, p = best
    return RodPumpOperatingPoint(
        rate=supplied(p),
        intake_pressure=p,
        bottomhole_pressure=p + pressure_below_pump,
        slippage=slip,
        pump=res,
    )
