"""Nodal analysis: operating points of flowing and rod-pumped wells."""

from __future__ import annotations

import math
import re
import warnings
from typing import Any

import numpy as np
import pytest

import rodlift.nodal
from rodlift import units
from rodlift._report import report
from rodlift.exceptions import (
    ConvergenceWarning,
    CorrelationRangeWarning,
    Diagnostic,
    InvalidInputError,
    RodliftWarning,
    SimulationWarning,
    UnitsWarning,
)
from rodlift.inflow import LinearIPR, VogelIPR
from rodlift.nodal import operating_point, rod_pump_operating_point, tubing_outflow
from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    Pump,
    RodPumpResult,
    RodPumpStatus,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
    default_points_per_cycle,
    plunger_slippage,
    simulate,
    surface_liquid_rate,
)
from rodlift.traverse import Pipe, Rates, pressure_traverse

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
    # The curves meet exactly at the maximum rate, where the inflow pressure is zero.
    free = operating_point(ipr, lambda q: 0.0)
    assert free.status == "ok"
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
        bottomhole_temperature=360.0,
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
        bottomhole_temperature=360.0,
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
    assert r.status == "ok"
    assert r.rate == pytest.approx(1000 * BPD, rel=1e-6)

    def short(q: float) -> float:  # cannot be computed beyond 900 BPD
        return math.nan if q > 900 * BPD else 500 * PSI + 0.5 * PSI / BPD * q

    # The outflow curve ends below the inflow curve: the end is not an intersection.
    r = operating_point(ipr, short)
    assert r.status == "outflow_undefined"
    assert not r.ok
    assert math.isnan(r.rate)
    assert math.isnan(r.pressure)
    assert r.last_rate == pytest.approx(900 * BPD, rel=1e-5)
    assert r.last_rate <= 900 * BPD  # the last rate with an outflow pressure
    assert float(ipr.pressure(r.last_rate)) - short(r.last_rate) > 100 * PSI


def test_end_of_the_outflow_curve_is_not_an_operating_point() -> None:
    """The reported case: "ok" at 100 m³/d with the curves 3.7 MPa apart."""
    ipr = LinearIPR.from_test(20e6, 100 / 86_400, pressure=12e6)  # 250 m³/d at zero pressure
    limit = 100 / 86_400

    def outflow(q: float) -> float:
        return 6e6 + 2e9 * q if q <= limit else math.nan

    r = operating_point(ipr, outflow)
    assert r.status == "outflow_undefined"
    assert math.isnan(r.rate)  # no operating point: only where the search ended
    assert math.isnan(r.pressure)
    assert r.last_rate == pytest.approx(limit, rel=1e-6)
    assert r.last_rate <= limit
    at_the_end = float(ipr.pressure(r.last_rate))
    assert at_the_end == pytest.approx(12e6, rel=1e-5)
    assert at_the_end - outflow(r.last_rate) == pytest.approx(12e6 - (6e6 + 2e9 * limit), rel=1e-4)
    # With the whole curve the two meet at 135.7 m³/d.
    whole = operating_point(ipr, lambda q: 6e6 + 2e9 * q)
    assert whole.status == "ok"
    assert whole.rate * 86_400 == pytest.approx(135.7, abs=0.05)
    # An outflow curve that has a value at no rate: nothing says that the well does not flow.
    nowhere = operating_point(ipr, lambda q: math.nan)
    assert nowhere.status == "outflow_undefined"
    assert math.isnan(nowhere.rate)
    assert math.isnan(nowhere.pressure)
    assert math.isnan(nowhere.last_rate)


def test_an_outflow_curve_that_a_cold_heavy_oil_cannot_climb_is_undefined() -> None:
    """The case of #269: every traverse of an oil of 11 °API at 283 K stops on the way."""
    heavy = BlackOil(api=11.0, gas_sg=0.75, gor=10.0)
    cold = tubing_outflow(
        Pipe.vertical_well(depth=1000.0, diameter=0.062), heavy, wellhead_pressure=1.0e6,
        bottomhole_temperature=283.0, surface_temperature=283.0, method="mukherjee_brill",
    )  # fmt: skip
    r = operating_point(LinearIPR(15e6, 50 / 86_400 / 5e6), cold)
    assert r.status == "outflow_undefined"
    assert math.isnan(r.last_rate)
    assert r.diagnostics  # what the traverses said, kept and not warned


#: The search of issue #427: the inflow is far above what the tubing carries.
TOO_PROLIFIC = LinearIPR(40.0e6, 50.0 * units.M3_PER_DAY / 1.0e3)
FLOWING_WELL = Pipe.vertical_well(depth=1500.0, diameter=2.441 * units.INCH)
LIGHT = BlackOil(api=30.0, gas_sg=0.7, gor=60.0, water_cut=0.10)
ABOUT_THE_INFLOW = (
    "the maximum rate of the inflow, 23.15 m³/s, is a liquid velocity of 7.67e+03 m/s in the "
    "widest section of the pipe, and the search goes through the rates up to it; rodlift "
    "expects rates in m³/s (was the inflow given in m³/d or bbl/d?)"
)


@pytest.mark.parametrize("points", [2, 40])
@pytest.mark.parametrize("own", [False, True])
def test_a_search_says_once_that_the_inflow_looks_like_one_in_another_unit(
    points: int, own: bool
) -> None:
    """And not once for each of its rates, which the caller did not give (issue #427)."""

    def of_the_user(rate: float) -> float:
        """An outflow curve of the user's own, on the streams of oil and water."""
        return pressure_traverse(
            FLOWING_WELL, LIGHT, rates=Rates.from_liquid(rate, 0.1), pressure=0.5e6, start="outlet",
            inlet_temperature=343.15, outlet_temperature=298.15,
        ).end_pressure  # fmt: skip

    outflow = tubing_outflow(
        FLOWING_WELL, LIGHT, wellhead_pressure=0.5e6, bottomhole_temperature=343.15,
        surface_temperature=298.15,
    )  # fmt: skip
    r = operating_point(TOO_PROLIFIC, of_the_user if own else outflow, points=points)
    assert r.status == "outflow_undefined"
    said = [each.message for each in r.diagnostics if each.category is UnitsWarning]
    assert said == [ABOUT_THE_INFLOW]
    assert len(r.diagnostics) <= 4
    assert {type(each) for each in r.diagnostics} == {Diagnostic}


def test_a_search_says_of_a_chart_once_with_the_range_of_its_rates() -> None:
    outflow = tubing_outflow(
        FLOWING_WELL, LIGHT, wellhead_pressure=0.5e6, bottomhole_temperature=343.15,
        surface_temperature=298.15, method="poettmann_carpenter",
    )  # fmt: skip
    r = operating_point(LinearIPR(15.0e6, 2.0e-10), outflow)
    assert r.ok
    (said,) = r.diagnostics
    found = re.fullmatch(
        r"log10\(d v rho\) = (\S+) to (\S+) is below the end of the correlation chart, 0.2946; "
        "extrapolating",
        said.message,
    )
    assert found is not None
    assert float(found[1]) < float(found[2]) < 0.2946


def test_inflow_above_outflow_everywhere() -> None:
    # No rate up to the maximum inflow rate needs as much pressure as the reservoir
    # gives (an outflow "curve" below zero pressure): reported, not "ok".
    ipr = LinearIPR(2000 * PSI, 1.0 * BPD / PSI)
    r = operating_point(ipr, lambda q: -50 * PSI)
    assert r.status == "inflow_above_outflow"
    assert math.isnan(r.rate)
    assert math.isnan(r.pressure)
    assert r.last_rate == ipr.max_rate


@pytest.mark.parametrize("points", [10, 20, 40, 80])
def test_an_outflow_curve_that_starts_above_the_inflow_curve_and_ends_below_it(
    points: int,
) -> None:
    """Below 500 bbl/d the outflow curve is above the inflow curve, above it below (#269).

    Once it flows, the well produces the maximum rate of the inflow, whatever the number of
    rates scanned; where the curves meet exactly there, that rate is the operating point.
    """
    ipr = LinearIPR(2000 * PSI, 1.0 * BPD / PSI)

    def outflow(q: float) -> float:
        return float(ipr.pressure(q)) - (q - 500 * BPD) * PSI / BPD

    r = operating_point(ipr, outflow, points=points)
    assert outflow(ipr.max_rate / points) > float(ipr.pressure(ipr.max_rate / points))
    assert r.status == "inflow_above_outflow"
    assert math.isnan(r.rate)
    assert r.last_rate == ipr.max_rate
    assert r.diagnostics == ()

    def meets_at_the_end(q: float) -> float:
        return float(ipr.pressure(q)) - (q - ipr.max_rate) * PSI / BPD

    end = operating_point(ipr, meets_at_the_end, points=points)
    assert end.status == "ok"
    assert end.rate == ipr.max_rate
    assert end.pressure == float(ipr.pressure(ipr.max_rate))


@pytest.mark.parametrize("points", [10, 40])
def test_a_well_that_has_to_be_unloaded_produces_the_maximum_rate(points: int) -> None:
    """The well of #269: Standing's curve for a flow efficiency of 2.5 ends at 5.1 MPa.

    The outflow curve is above it at 3.675 m³/d, the first rate of a scan of 40, and below
    it from 7.35 m³/d up to the maximum rate; 40 points gave "no_flow", and 10 the answer.
    With a flow efficiency of 1 the curves meet at 98.5 m³/d. The outflow curve is that of
    ``hagedorn_brown_modified``, the default method of the issue (#338 changed it).
    """
    well = Pipe.vertical_well(depth=1650.0, diameter=0.062)
    oil = BlackOil(api=44.0, gas_sg=0.76, gor=106.0)
    outflow = tubing_outflow(
        well, oil, wellhead_pressure=0.79e6, bottomhole_temperature=354.0,
        surface_temperature=299.0, method="hagedorn_brown_modified",
    )  # fmt: skip
    inflow = VogelIPR(8.5e6, 147 / 86_400, flow_efficiency=2.5)
    for q, above in ((inflow.max_rate / 40, True), (2 * inflow.max_rate / 40, False)):
        assert (outflow(q) > float(inflow.pressure(q))) is above
    assert float(inflow.pressure(inflow.max_rate)) == pytest.approx(5.1e6)
    assert float(inflow.pressure(inflow.max_rate)) > outflow(inflow.max_rate)
    r = operating_point(inflow, outflow, points=points)
    assert r.status == "inflow_above_outflow"
    assert r.last_rate == inflow.max_rate
    unit = operating_point(VogelIPR(8.5e6, 147 / 86_400), outflow, points=points)
    assert unit.status == "ok"
    assert unit.rate * 86_400 == pytest.approx(98.5, abs=0.05)


def test_two_stable_states_the_crossing_and_a_diagnostic_that_names_the_second() -> None:
    """The curves meet at 4.73 m³/d, and the inflow is above the outflow again from 6.9.

    A well that starts from rest reaches the first state. The second, at the maximum rate
    of the inflow (100 m³/d), is named in the diagnostics, and not warned.
    """
    day = 86_400.0
    inflow = VogelIPR(20e6, 100 / day, flow_efficiency=2.0)

    def outflow(q: float) -> float:
        q_d = q * day
        if q_d < 5.0:
            return 15e6 + 1e6 * q_d  # below the inflow curve up to 4.73 m³/d
        return 8e6 + 14e6 * math.exp(-(q_d - 5.0) / 10.0)  # above it up to 6.9 m³/d

    r = operating_point(inflow, outflow)
    assert r.status == "ok"
    assert r.rate * day == pytest.approx(4.734, abs=0.001)
    q_max = inflow.max_rate
    assert q_max * day == pytest.approx(100.0)
    # On the scan of 40 rates, 2.5 m³/d apart: above the outflow again at 7.5 and not at 5.
    second = rodlift.nodal._second_state(2 * q_max / 40, 3 * q_max / 40, q_max)
    assert r.diagnostics == (Diagnostic(RodliftWarning, second),)
    assert outflow(7.5 / day) < float(inflow.pressure(7.5 / day))
    assert outflow(5.0 / day) > float(inflow.pressure(5.0 / day))


def test_curves_that_jump_past_each_other() -> None:
    # The outflow pressure jumps from below to above the inflow curve at 800 bbl/d (as at
    # a flow-regime boundary): a sign change without an intersection.
    ipr = LinearIPR(2000 * PSI, 1.0 * BPD / PSI)

    def outflow(q: float) -> float:
        return 600 * PSI if q < 800 * BPD else 1700 * PSI

    r = operating_point(ipr, outflow)
    assert r.status == "discontinuous"
    assert math.isnan(r.rate)
    assert math.isnan(r.pressure)
    assert r.last_rate == pytest.approx(800 * BPD, rel=1e-6)
    # A jump smaller than the tolerance on the pressure is an intersection.
    small = 0.5 * 100 * 1e-6 * ipr.reservoir_pressure  # half the agreement required

    def nearly(q: float) -> float:
        return float(ipr.pressure(800 * BPD)) + (-0.4 * small if q < 800 * BPD else 0.4 * small)

    assert operating_point(ipr, nearly).status == "ok"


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
# What the searches below check does not depend on the rod-string grid: a coarse one (the
# default is 1,500 points per cycle at 8 strokes/min) keeps their simulations short.
COARSE = 300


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
        points_per_cycle=COARSE,
        **CONDITIONS,
    )
    assert r.status == "ok"
    assert r.bottomhole_pressure == pytest.approx(r.intake_pressure + 1.0e5)
    assert r.rate == pytest.approx(ipr.rate(r.bottomhole_pressure))
    # An independent run at the operating intake pressure delivers the same rate.
    run = simulate(
        RODS, TUBING, PUMP, MOTION, FLUID, intake_pressure=r.intake_pressure,
        points_per_cycle=COARSE, **CONDITIONS,
    )  # fmt: skip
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
    # The pump takes in fluid over its effective stroke only; the slippage comes off
    # that volume.
    assert run.effective_pump_stroke < run.pump_stroke
    taken_in = run.effective_pump_stroke * PUMP.area / MOTION.period
    delivered = surface_liquid_rate(FLUID, r.intake_pressure, 340.0, taken_in - slip)
    assert delivered == pytest.approx(r.rate, rel=2e-3)
    assert delivered == pytest.approx(run.liquid_rate * (1.0 - slip / taken_in), rel=1e-12)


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


DEEP = RodString(
    (RodSection(length=1000.0, diameter=0.875 * IN), RodSection(length=1500.0, diameter=0.75 * IN)),
    polished_rod_diameter=1.25 * IN,
)
DEAD_OIL = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.4)


@pytest.mark.slow
def test_rod_pump_tagging_at_the_balance_is_not_ok() -> None:
    """The reported case: the pump tags where it would balance the inflow (#129).

    Below about 1.36 MPa of intake pressure the plunger reaches the standing valve in the
    periodic cycle, and the pump delivers more than the reservoir supplies above it. The
    search used to end on that limit and call it "ok", and later returned the limit,
    where the plunger passes the valve by next to nothing. It now goes on below the
    limit with the delivery of the pump that the simulator runs there, the same pump
    with the valve spacing that it lacks, and returns the balance of that pump. The pump
    of the report had 50 cm between the valves; since #124, which compresses its
    gas-free oil as a dead oil, the plunger clears the valve with 50 cm, and tags with 44.
    """
    ipr = VogelIPR(20e6, 41.7 / 86_400)
    # 600 points per cycle (the default is 1,200 at 10 strokes/min) keep the test short.
    conditions = {**CONDITIONS, "damping_viscosity": 0.001, "points_per_cycle": 600}
    pump = Pump(plunger_diameter=1.5 * IN, dead_space=0.44)
    motion = SurfaceMotion(stroke_length=3.0, strokes_per_minute=10.0)
    with pytest.warns(SimulationWarning, match="the plunger reaches the standing valve") as caught:
        r = rod_pump_operating_point(ipr, DEEP, TUBING, pump, motion, DEAD_OIL, **conditions)
    # One warning, of the search: neither those of its simulations nor that of the
    # simulation returned, which says less.
    assert len(caught) == 1
    message = str(caught[0].message)
    lacking = -r.pump.min_valve_spacing
    assert f"at the intake pressure of the point returned, {r.intake_pressure:.6g} Pa" in message
    assert f"would pass it by {lacking:.3g} m" in message
    assert "which balances the reservoir there" in message
    assert caught[0].filename == __file__
    assert r.status == r.pump.status == "pump_tagging"
    assert not r.ok
    assert 0.3e6 < r.intake_pressure < 1.3e6  # below the tagging limit
    assert r.last_intake_pressure == r.intake_pressure
    assert 0.01 < lacking < 0.03
    # The pump as it is spaced has no delivery; the pump with the spacing it lacks
    # delivers what the reservoir supplies at the point.
    own = (r.pump.liquid_rate, r.pump.pump_displacement, r.pump.pump_stroke)
    assert all(math.isnan(value) for value in own)
    assert r.rate == pytest.approx(ipr.rate(r.intake_pressure))
    assert r.pump.respaced_liquid_rate == pytest.approx(r.rate, rel=2e-3)
    # That pump, simulated: a millimetre more than it lacks, and the plunger clears the
    # valve by that millimetre and delivers the same.
    respaced = Pump(plunger_diameter=1.5 * IN, dead_space=0.44 + lacking + 1e-3)
    with warnings.catch_warnings():
        warnings.simplefilter("error", RodliftWarning)
        again = simulate(
            DEEP, TUBING, respaced, motion, DEAD_OIL, intake_pressure=r.intake_pressure,
            **conditions,
        )  # fmt: skip
    assert again.ok
    assert again.min_valve_spacing == pytest.approx(1e-3, abs=1e-4)
    assert again.liquid_rate == pytest.approx(r.pump.respaced_liquid_rate, rel=1e-4)
    assert again.respaced_liquid_rate == again.liquid_rate


def test_rod_pump_that_tags_and_would_be_pumped_off() -> None:
    """A weaker reservoir: with the spacing it lacks, the pump of the case above could
    lift more than the reservoir supplies at the lowest intake pressure allowed."""
    ipr = VogelIPR(20e6, 40 / 86_400)
    conditions = {**CONDITIONS, "damping_viscosity": 0.001, "points_per_cycle": 600}
    pump = Pump(plunger_diameter=1.5 * IN, dead_space=0.44)
    motion = SurfaceMotion(stroke_length=3.0, strokes_per_minute=10.0)
    with pytest.warns(SimulationWarning, match="the plunger reaches the standing valve") as caught:
        r = rod_pump_operating_point(ipr, DEEP, TUBING, pump, motion, DEAD_OIL, **conditions)
    assert len(caught) == 1
    assert "which could lift more than the reservoir supplies there" in str(caught[0].message)
    assert r.status == r.pump.status == "pump_tagging"
    assert r.intake_pressure == units.P_STANDARD  # the default minimum
    assert r.rate == pytest.approx(ipr.rate(r.intake_pressure))
    assert r.pump.respaced_liquid_rate > r.rate
    assert -r.pump.min_valve_spacing == pytest.approx(0.027, abs=0.002)


def test_rod_pump_that_would_flow_is_not_ok() -> None:
    # A strong reservoir: delivery and inflow balance at an intake pressure above the
    # discharge pressure, where the well flows through the pump.
    ipr = LinearIPR(20e6, 40 / 86_400 / 5.0e6)
    with pytest.warns(SimulationWarning, match="the well would flow without the pump"):
        r = rod_pump_operating_point(
            ipr, RODS, TUBING, PUMP, MOTION, FLUID, points_per_cycle=COARSE, **CONDITIONS
        )
    assert r.status == "flowing"
    assert r.pump.status == "ok"
    assert r.intake_pressure > r.pump.discharge_pressure
    assert r.pump.liquid_rate == pytest.approx(r.rate, rel=1e-3)


@pytest.mark.slow
def test_rod_pump_operating_point_with_a_short_rod_section() -> None:
    """100 m of sinker bars and the default grid: a search like any other.

    The earlier grid needed 770 points per cycle for this string and the search refused
    to start with fewer.
    """
    sinker_bars = RodString(
        (*RODS.sections, RodSection(length=100.0, diameter=1.5 * IN)),
        polished_rod_diameter=1.25 * IN,
    )
    ipr = LinearIPR(6.0e6, 40 / 86_400 / 2.0e6)
    r = rod_pump_operating_point(ipr, sinker_bars, TUBING, PUMP, MOTION, DEAD_OIL, **CONDITIONS)
    assert r.status == "ok"
    assert r.pump.status == "ok"
    assert len(r.pump.surface_load) == default_points_per_cycle(sinker_bars, MOTION) == 1500
    assert r.rate == pytest.approx(ipr.rate(r.intake_pressure))
    assert r.pump.liquid_rate == pytest.approx(r.rate, rel=2e-3)  # the search's tolerance
    # The 200 points per cycle that used to be refused (seven cells, each longer than the
    # sinker bars) find the same balance: here the two searches end at the same intake
    # pressure, with deliveries 0.06 % apart. The peak load there is 0.65 % lower.
    coarse = rod_pump_operating_point(
        ipr, sinker_bars, TUBING, PUMP, MOTION, DEAD_OIL, points_per_cycle=200, **CONDITIONS
    )
    assert coarse.status == "ok"
    assert coarse.rate == pytest.approx(r.rate, rel=3e-3)
    assert coarse.pump.liquid_rate == pytest.approx(coarse.rate, rel=2e-3)
    assert coarse.pump.peak_polished_rod_load == pytest.approx(
        r.pump.peak_polished_rod_load, rel=0.013
    )


def test_rod_pump_grid_too_coarse_for_any_intake_pressure() -> None:
    # Fewer than two cells along the rod string: the error of the first simulation.
    ipr = LinearIPR(6.0e6, 40 / 86_400 / 2.0e6)
    with pytest.raises(InvalidInputError, match=r"points_per_cycle = 50 is too small"):
        rod_pump_operating_point(
            ipr, RODS, TUBING, PUMP, MOTION, FLUID, points_per_cycle=50, **CONDITIONS
        )


def test_slippage_shares_the_barrel_with_the_fluid_from_the_well() -> None:
    """Takacs (2015), Example 4.14 (Eq. 4.91): 500 STB/d of oil, 100 of water, 58 bpd leak.

    The pump displaces the oil (Bo = 1.05), the water (Bw = 1.00) and the leaked liquid:
    683 bpd. Without the leak that volume would hold 655.7 STB/d (his "negligible
    leakage" case, 96 %); with it the well's fluid is left 625 bpd of the barrel and
    600 STB/d are delivered (88 %).
    """
    from rodlift.nodal import _delivered_rate  # noqa: PLC0415

    displacement = 500 * 1.05 + 100 * 1.00 + 58
    liquid_fvf = 1.05 * (500 / 600) + 1.00 * (100 / 600)
    assert liquid_fvf == pytest.approx(1.04, abs=0.005)
    without_leak = displacement / liquid_fvf
    assert without_leak == pytest.approx(655.7, abs=0.05)
    assert without_leak / displacement == pytest.approx(0.96, abs=0.005)
    delivered = _delivered_rate(without_leak, displacement, 58.0)
    assert delivered == pytest.approx(600.0, rel=1e-12)
    assert delivered / displacement == pytest.approx(0.88, abs=0.005)
    # Free gas at the intake: half of what the pump takes in is gas. A tenth of the
    # barrel filled with slippage displaces a tenth of the mixture, so the liquid
    # delivered falls by a tenth, not by the slippage (half of the liquid's own volume
    # would be twice as much).
    gassy = 0.5 * 100.0  # stock-tank liquid of 100 units of barrel volume
    assert _delivered_rate(gassy, 100.0, 10.0) == pytest.approx(45.0)
    # Nothing leaks: the rate itself. Everything leaks, or the pump takes nothing in:
    # nothing is delivered.
    assert _delivered_rate(gassy, 100.0, 0.0) == gassy
    assert _delivered_rate(gassy, 100.0, 100.0) == 0.0
    assert _delivered_rate(gassy, 100.0, 250.0) == 0.0
    assert _delivered_rate(0.0, 0.0, 10.0) == 0.0


def _result(displacement: float, status: RodPumpStatus = "ok") -> RodPumpResult:
    zeros = np.zeros(4)
    return RodPumpResult(
        surface_position=zeros, surface_load=zeros, pump_position=zeros, pump_load=zeros,
        depth=zeros, min_load=zeros, max_load=zeros, min_stress=zeros, max_stress=zeros,
        min_valve_spacing=0.0, pump_displacement=displacement, liquid_rate=displacement,
        discharge_pressure=1.2e7, status=status, respaced_liquid_rate=displacement,
        respaced_effective_pump_stroke=displacement * MOTION.period / PUMP.area,
    )  # fmt: skip


WATER = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.99)


def _search(
    monkeypatch: pytest.MonkeyPatch, pump_model: Any, ipr: LinearIPR, **kw: Any
) -> tuple[Any, list[warnings.WarningMessage], list[float]]:
    """rod_pump_operating_point with ``pump_model(intake_pressure)`` in place of simulate."""
    tried: list[float] = []

    def fake(*args: Any, intake_pressure: float, **kwargs: Any) -> RodPumpResult:
        tried.append(intake_pressure)
        result: RodPumpResult = pump_model(intake_pressure)
        return result

    monkeypatch.setattr(rodlift.nodal, "simulate", fake)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        r = rod_pump_operating_point(ipr, RODS, TUBING, PUMP, MOTION, WATER, **CONDITIONS, **kw)
    return r, caught, tried


def test_rod_pump_search_that_ends_on_a_jump(monkeypatch: pytest.MonkeyPatch) -> None:
    ipr = LinearIPR(10e6, 50 / 86_400 / 10e6)  # 50 m³/d at zero pressure, 25 at 5 MPa
    q = 1 / 86_400  # m³/s per m³/d

    # The displacement jumps from 10 to 40 m³/d at 4 MPa, where the inflow is 30 m³/d.
    def jump(p: float) -> RodPumpResult:
        return _result(10 * q if p < 4e6 else 40 * q)

    r, caught, _ = _search(monkeypatch, jump, ipr)
    assert r.status == "not_converged"
    assert not r.ok
    # No balance: no rate and no pressures, only where the delivery jumps past the supply.
    assert all(math.isnan(v) for v in (r.rate, r.intake_pressure, r.bottomhole_pressure))
    assert r.last_intake_pressure == pytest.approx(4e6, rel=1e-6)
    assert [w.category for w in caught] == [ConvergenceWarning]
    assert "no pump intake pressure balances" in str(caught[0].message)


def test_rod_pump_that_delivers_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    # No delivery at any intake pressure: the balance is the static well, at no rate.
    ipr = LinearIPR(10e6, 50 / 86_400 / 10e6)
    r, caught, tried = _search(monkeypatch, lambda p: _result(0.0), ipr)
    assert r.status == "ok"
    assert r.rate <= 1e-3 * ipr.max_rate
    assert r.intake_pressure == pytest.approx(ipr.reservoir_pressure, rel=2e-3)
    assert not caught
    assert len(tried) < 15


def test_rod_pump_that_never_pumps(monkeypatch: pytest.MonkeyPatch) -> None:
    # No fluid through the valves at any intake pressure: the static well, and it says so.
    ipr = LinearIPR(10e6, 50 / 86_400 / 10e6)
    r, caught, tried = _search(monkeypatch, lambda p: _result(0.0, "not_pumping"), ipr)
    assert r.status == "not_pumping"
    assert r.pump.status == "not_pumping"
    assert r.rate <= 1e-3 * ipr.max_rate
    assert r.intake_pressure == pytest.approx(ipr.reservoir_pressure, rel=2e-3)
    assert not caught
    assert len(tried) < 15


def test_rod_pump_locked_at_low_intake_pressures(monkeypatch: pytest.MonkeyPatch) -> None:
    ipr = LinearIPR(10e6, 50 / 86_400 / 10e6)  # 50 m³/d at zero pressure, 30 at 4 MPa
    q = 1 / 86_400

    # Gas-locked below 4 MPa; above it the delivery rises from zero, 20 m³/d per MPa:
    # pump and reservoir balance at 5.2 MPa, where both are 24 m³/d.
    def unlocking(p: float) -> RodPumpResult:
        return _result(0.0, "not_pumping") if p < 4e6 else _result(20 * q * (p - 4e6) / 1e6)

    r, caught, _ = _search(monkeypatch, unlocking, ipr)
    assert r.status == "ok"
    assert r.pump.status == "ok"
    assert r.intake_pressure == pytest.approx(5.2e6, rel=2e-3)
    assert r.rate == pytest.approx(24 * q, rel=2e-3)
    assert not caught

    # A delivery that jumps past the supply where the pump unlocks: the well draws down
    # into the lock, and the point returned is the highest locked pressure found.
    def jumping(p: float) -> RodPumpResult:
        return _result(0.0, "not_pumping") if p < 4e6 else _result(40 * q)

    r, caught, _ = _search(monkeypatch, jumping, ipr)
    assert r.status == "not_pumping"
    assert r.pump.status == "not_pumping"
    assert r.intake_pressure < 4e6
    assert r.intake_pressure == pytest.approx(4e6, rel=1e-6)
    assert not caught


@pytest.mark.slow
def test_rod_pump_operating_point_above_the_gas_lock() -> None:
    """A gassy well with 1.5 m between the valves: locked at low intake pressures.

    At 1.5 MPa and below (77 % of free gas and more) no fluid goes through the valves.
    A weak reservoir is drawn down towards that pressure, and the search ends above it, at
    2.26 MPa, where the pump takes in fluid over 28 % of its stroke and delivers what the
    reservoir supplies.
    """
    gassy = BlackOil(api=30.0, gas_sg=0.7, gor=50.0, water_cut=0.0)
    wide = Pump(plunger_diameter=1.75 * IN, dead_space=1.5)
    ipr = LinearIPR(3.0e6, 10 / 86_400 / 2.0e6)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        low = simulate(
            RODS, TUBING, wide, MOTION, gassy, intake_pressure=1.5e6,
            points_per_cycle=COARSE, **CONDITIONS,
        )  # fmt: skip
        r = rod_pump_operating_point(
            ipr, RODS, TUBING, wide, MOTION, gassy, points_per_cycle=COARSE, **CONDITIONS
        )
    assert low.status == "not_pumping"
    assert r.status == "ok"
    assert r.pump.status == "ok"
    assert r.intake_pressure == pytest.approx(2.26e6, rel=0.02)
    assert r.pump.liquid_rate == pytest.approx(r.rate, rel=2e-3)
    assert r.rate == pytest.approx(ipr.rate(r.intake_pressure))
    assert r.pump.effective_pump_stroke == pytest.approx(0.28 * r.pump.pump_stroke, rel=0.05)


def test_rod_pump_warnings_of_the_returned_simulation_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ipr = LinearIPR(10e6, 50 / 86_400 / 10e6)
    q = 1 / 86_400

    def model(p: float) -> RodPumpResult:
        # Displacement rising with the intake pressure: 30 m³/d at 4 MPa, like the inflow.
        for _ in range(3):
            report(f"trial at {p:.9g} Pa", SimulationWarning)
        report("range", CorrelationRangeWarning)
        report("units", UnitsWarning)
        return _result((10 + 5 * p / 1e6) * q)

    r, caught, tried = _search(monkeypatch, model, ipr)
    assert r.status == "ok"
    assert r.intake_pressure == pytest.approx(4e6, rel=0.05)  # less the water's shrinkage
    assert len(tried) > 2
    # Once each, for the simulation returned; unit mistakes are reported by the caller.
    assert [(w.category, str(w.message)) for w in caught] == [
        (SimulationWarning, f"trial at {r.intake_pressure:.9g} Pa"),
        (CorrelationRangeWarning, "range"),
    ]
    assert caught[0].filename == __file__  # attributed to the call, not to rodlift
    # What every simulation of the search reported is kept, each distinct thing once, in
    # the order of the search: the lowest intake pressure first.
    assert r.diagnostics == (
        *((SimulationWarning, f"trial at {p:.9g} Pa") for p in tried[:1]),
        (CorrelationRangeWarning, "range"),
        *((SimulationWarning, f"trial at {p:.9g} Pa") for p in tried[1:]),
    )
    assert all(isinstance(d, Diagnostic) for d in r.diagnostics)
    assert r.diagnostics[1].message == "range"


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
