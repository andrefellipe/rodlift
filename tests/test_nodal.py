"""Nodal analysis: operating points of flowing and rod-pumped wells."""

from __future__ import annotations

import math
from typing import Any

import pytest

from rodlift import units
from rodlift.inflow import LinearIPR, VogelIPR
from rodlift.nodal import operating_point, rod_pump_operating_point, tubing_outflow
from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    Pump,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
    plunger_slippage,
    simulate,
    surface_liquid_rate,
)
from rodlift.traverse import Pipe

PSI = units.PSI
BPD = units.BBL / 86_400.0
IN = units.INCH


def test_linear_curves_intersect_exactly() -> None:
    # p_wf = p_r - q/J against p_out = p0 + R q: q = (p_r - p0) / (1/J + R).
    ipr = LinearIPR(2500 * PSI, 1.0 * BPD / PSI)
    p0, resistance = 800 * PSI, 0.6 * PSI / BPD
    r = operating_point(ipr, lambda q: p0 + resistance * q)
    expected = (2500 * PSI - p0) / (1 / ipr.productivity_index + resistance)
    assert r.status == "ok"
    assert r.rate == pytest.approx(expected, rel=1e-6)
    assert r.pressure == pytest.approx(p0 + resistance * expected, rel=1e-6)


def test_highest_crossing_of_a_u_shaped_outflow_curve() -> None:
    # An outflow curve that falls (heading) then rises (friction) cuts the inflow curve
    # twice; the stable operating point is the higher rate.
    ipr = LinearIPR(2000 * PSI, 1.0 * BPD / PSI)
    q1, q2 = 400 * BPD, 1400 * BPD

    def outflow(q: float) -> float:
        # Equal to the inflow pressure exactly at q1 and q2, below it in between.
        return float(ipr.pressure(q)) + 1e-3 * (q - q1) * (q - q2) * PSI / BPD**2

    r = operating_point(ipr, outflow)
    assert r.rate == pytest.approx(q2, rel=1e-6)


def test_no_flow_and_unrestricted_flow() -> None:
    ipr = VogelIPR(2000 * PSI, 900 * BPD)
    dead = operating_point(ipr, lambda q: 2500 * PSI + q * PSI / BPD)
    assert dead.status == "no_flow"
    assert dead.rate == 0.0
    assert dead.pressure == ipr.reservoir_pressure
    free = operating_point(ipr, lambda q: 0.0)
    assert free.rate == pytest.approx(ipr.max_rate)
    with pytest.raises(ValueError, match="points"):
        operating_point(ipr, lambda q: 0.0, points=1)


@pytest.mark.slow
def test_flowing_well_with_tubing_traverse() -> None:
    well = Pipe.vertical_well(depth=2000.0, diameter=2.441 * IN)
    fluid = BlackOil(api=35.0, gas_sg=0.7, gor=150.0, water_cut=0.2)
    outflow = tubing_outflow(
        well,
        fluid,
        wellhead_pressure=1.0e6,
        bottom_temperature=360.0,
        surface_temperature=300.0,
        segments=15,
    )
    ipr = VogelIPR(22e6, 250 / 86_400)
    r = operating_point(ipr, outflow, points=12)
    assert r.status == "ok"
    assert 0.0 < r.rate < ipr.max_rate
    assert outflow(r.rate) == pytest.approx(r.pressure, rel=2e-4)
    # A higher wellhead pressure lowers the rate.
    back = tubing_outflow(
        well,
        fluid,
        wellhead_pressure=3.0e6,
        bottom_temperature=360.0,
        surface_temperature=300.0,
        segments=15,
    )
    assert operating_point(ipr, back, points=12).rate < r.rate


def test_outflow_that_cannot_be_computed_counts_as_too_high() -> None:
    # NaN (e.g. a traverse that stopped) above some rate bounds the search from above.
    ipr = LinearIPR(2000 * PSI, 1.0 * BPD / PSI)

    def outflow(q: float) -> float:
        return math.nan if q > 1500 * BPD else 500 * PSI + 0.5 * PSI / BPD * q

    r = operating_point(ipr, outflow)
    assert r.rate == pytest.approx(1000 * BPD, rel=1e-6)

    def short(q: float) -> float:  # cannot be computed beyond 900 BPD
        return math.nan if q > 900 * BPD else 500 * PSI + 0.5 * PSI / BPD * q

    assert operating_point(ipr, short).rate == pytest.approx(900 * BPD, rel=1e-5)


RODS = RodString(
    (RodSection(length=600.0, diameter=0.875 * IN), RodSection(length=700.0, diameter=0.75 * IN)),
    polished_rod_diameter=1.25 * IN,
)
TUBING = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True)
PUMP = Pump(plunger_diameter=1.75 * IN, dead_space=0.5)
MOTION = SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0)
FLUID = BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.4)
CONDITIONS: dict[str, Any] = {
    "wellhead_pressure": 1.0e6,
    "pump_temperature": 340.0,
    "surface_temperature": 300.0,
    "damping_viscosity": 0.01,
}


@pytest.mark.slow
def test_rod_pump_operating_point_balances_pump_and_reservoir() -> None:
    ipr = LinearIPR(6.0e6, 40 / 86_400 / 2.0e6)  # 40 m³/d per 20 bar of drawdown
    r = rod_pump_operating_point(
        ipr,
        RODS,
        TUBING,
        PUMP,
        MOTION,
        FLUID,
        pressure_below_pump=1.0e5,
        plunger_clearance=0.006 * IN,
        plunger_length=48 * IN,
        **CONDITIONS,
    )
    assert r.status == "ok"
    assert r.bottomhole_pressure == pytest.approx(r.intake_pressure + 1.0e5)
    assert r.rate == pytest.approx(ipr.rate(r.bottomhole_pressure))
    # An independent run at the operating intake pressure delivers the same rate.
    run = simulate(
        RODS, TUBING, PUMP, MOTION, FLUID, intake_pressure=r.intake_pressure, **CONDITIONS
    )
    slip = float(
        plunger_slippage(
            plunger_diameter=PUMP.plunger_diameter,
            clearance=0.006 * IN,
            plunger_length=48 * IN,
            pressure_difference=run.discharge_pressure - r.intake_pressure,
            viscosity=0.01,
            strokes_per_minute=8.0,
        )
    )
    assert r.slippage == pytest.approx(slip, rel=1e-9)
    delivered = surface_liquid_rate(FLUID, r.intake_pressure, 340.0, run.pump_displacement - slip)
    assert delivered == pytest.approx(r.rate, rel=2e-3)


def test_rod_pump_pumped_off() -> None:
    # A weak water well: the pump could lift more than the reservoir gives even at a
    # high minimum intake pressure.
    water = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.98)
    ipr = LinearIPR(4.0e6, 2 / 86_400 / 1.0e6)
    r = rod_pump_operating_point(
        ipr,
        RODS,
        TUBING,
        PUMP,
        MOTION,
        water,
        minimum_intake_pressure=1.0e6,
        **CONDITIONS,
    )
    assert r.status == "pumped_off"
    assert r.intake_pressure == 1.0e6
    assert r.rate == pytest.approx(ipr.rate(1.0e6))
    assert r.slippage == 0.0


def test_rod_pump_invalid_inputs() -> None:
    ipr = LinearIPR(2.0e6, 1e-9)
    with pytest.raises(ValueError, match="cannot produce"):
        rod_pump_operating_point(
            ipr, RODS, TUBING, PUMP, MOTION, FLUID, pressure_below_pump=1.95e6, **CONDITIONS
        )
    with pytest.raises(ValueError, match="or neither"):
        rod_pump_operating_point(
            ipr, RODS, TUBING, PUMP, MOTION, FLUID, plunger_clearance=1e-4, **CONDITIONS
        )
