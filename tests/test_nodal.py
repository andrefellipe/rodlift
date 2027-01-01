"""Nodal analysis: operating points of flowing and rod-pumped wells."""

from __future__ import annotations

import dataclasses
import gc
import math
import re
import sys
import warnings
import weakref
from collections.abc import Callable
from typing import Any, Final, get_args

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import rodlift.nodal
from rodlift import units
from rodlift._report import report
from rodlift.exceptions import (
    ConvergenceWarning,
    CorrelationDomainError,
    CorrelationRangeWarning,
    Diagnostic,
    InvalidInputError,
    RodliftError,
    RodliftWarning,
    SimulationWarning,
    UnitsWarning,
)
from rodlift.inflow import FetkovichIPR, LinearIPR, VogelIPR
from rodlift.nodal import operating_point, rod_pump_operating_point, tubing_outflow
from rodlift.pvt import BlackOil, PVTTable
from rodlift.rodpump import (
    Pump,
    RodPumpResult,
    RodPumpStatus,
    RodSection,
    RodString,
    SimulationOptions,
    SlippageMethod,
    SurfaceMotion,
    Tubing,
    default_points_per_cycle,
    free_gas_fraction,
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


def test_a_table_without_a_temperature_is_said_once_by_the_search() -> None:
    """#532: the table is the oil at one temperature, and the tubing is at many of them."""
    table = PVTTable(pressure=(0.1e6, 15e6), rs=(0.0, 80.0), bo=(1.05, 1.25), bubble_point=15e6)
    fluid = BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3, pvt_table=table)
    outflow = tubing_outflow(
        Pipe.vertical_well(depth=2000.0, diameter=0.062), fluid, wellhead_pressure=1.5e6,
        bottomhole_temperature=353.15, surface_temperature=303.15, segments=10,
    )  # fmt: skip
    r = operating_point(LinearIPR(20e6, 300 / 86400 / 12e6), outflow, points=10)
    assert r.status == "ok"
    (said,) = [each for each in r.diagnostics if "PVT table" in each.message]
    assert said.category is RodliftWarning
    assert "along a pipe whose temperature changes by 50 K" in said.message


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


class Counted:
    """An outflow curve that keeps the rates asked of it, and fails a search without an end."""

    def __init__(self, curve: Callable[[float], float], *, points: int = 40) -> None:
        self.curve = curve
        self.most = points + BEYOND_THE_SCAN
        self.rates: list[float] = []

    def __call__(self, rate: float) -> float:
        self.rates.append(rate)
        assert len(self.rates) <= self.most, "the search asks for more rates than its bound"
        return self.curve(rate)


#: The rates beyond its scan at which a search computes the outflow curve, at most: the
#: 20 halvings below the first scanned rate, and the steps of a bisection from two rates
#: of which one is twice the other down to two floats next to each other.
BEYOND_THE_SCAN: Final = 75
EPSILON: Final = sys.float_info.epsilon
TINY: Final = 5e-324  # the distance between two of the smallest floats


def of_the_issue(rate: float) -> float:
    """The outflow curve of issue #534, a straight line, Pa."""
    return 6e6 + 2e9 * rate


def flat(height: float) -> Callable[[float], float]:
    """An outflow curve that needs one pressure, Pa, at every rate."""
    return lambda rate: height


@pytest.mark.parametrize(
    "tolerance", [math.nextafter(EPSILON, 0.0), 2.2e-16, 1.2e-16, 1e-17, 1e-300, TINY]
)
def test_a_tolerance_below_the_distance_between_two_floats_is_refused(tolerance: float) -> None:
    """Until 1.2 a search with such a tolerance did not end: its bracket cannot close."""
    with pytest.raises(InvalidInputError) as refused:
        operating_point(LinearIPR(20e6, 5e-11), Counted(of_the_issue), tolerance=tolerance)
    assert str(refused.value) == (
        "tolerance must be at least 2.220446049250313e-16 (sys.float_info.epsilon), got "
        f"{tolerance!r}: two rates that double precision tells apart are 1.1e-16 to 2.2e-16 "
        "of their size from each other, and the search cannot enclose a rate more closely "
        "than that"
    )


@pytest.mark.parametrize("tolerance", [EPSILON, 2.3e-16, 1e-15, 1e-12])
def test_the_smallest_tolerance_gives_the_rate_to_its_last_digits(tolerance: float) -> None:
    # p_r - q/J = 6e6 + 2e9 q, with p_r = 20e6 Pa and 1/J = 2e10 Pa s/m³: q = 7/11000 m³/s.
    outflow = Counted(of_the_issue)
    found = operating_point(LinearIPR(20e6, 5e-11), outflow, tolerance=tolerance)
    assert found.status == "ok"
    assert found.diagnostics == ()
    exact = 7.0 / 11000.0
    assert abs(found.rate - exact) <= max(tolerance * exact, 2.0 * math.ulp(exact))
    # At that rate the inflow curve falls by 1.75 % of its pressure for 1 % of the rate.
    assert found.pressure == pytest.approx(6e6 + 2e9 * exact, rel=max(2.0 * tolerance, 1e-15))
    if tolerance == EPSILON:  # no bracket is closer than the two of the last step
        below, above = sorted(outflow.rates[-2:])
        assert math.nextafter(below, math.inf) in (above, math.nextafter(above, math.inf))


def neighbours(below: float, above: float, tolerance: float) -> Diagnostic:
    return Diagnostic(
        ConvergenceWarning,
        f"operating_point: the bisection ends at {below!r} and {above!r} m³/s, two rates next "
        "to each other among the smallest numbers that double precision holds: they are "
        f"further apart than the tolerance ({tolerance:g} of the rate), and there is no rate "
        "between them",
    )


@pytest.mark.parametrize(
    ("max_rate", "status"),
    [(2e-318, "ok"), (1e-318, "ok"), (1e-320, "discontinuous"), (1e-322, "discontinuous")],
)
@pytest.mark.parametrize("tolerance", [1e-6, EPSILON])
def test_a_search_among_the_smallest_floats_ends_at_two_of_them(
    max_rate: float, status: str, tolerance: float
) -> None:
    """Two rates next to each other are 5e-324 m³/s apart, whatever the tolerance asks.

    Until 1.2 the bisection went on between them. The curves meet where Vogel's curve is at
    6 MPa of 20 MPa, at 1 − 0.2 × 0.3 − 0.8 × 0.3² = 0.868 of its maximum rate: between
    two floats, at which the curve is 145 Pa apart for a maximum rate of 1e-318 m³/s, 2e5
    of those distances, and 14.5 kPa apart for 1e-320 m³/s. The status is ``"ok"`` where
    that is within 100 times the tolerance of the reservoir pressure, 2 kPa by default.
    """
    ipr = VogelIPR(20e6, max_rate)
    outflow = Counted(of_the_issue)
    found = operating_point(ipr, outflow, tolerance=tolerance)
    below = math.floor(0.868 * round(ipr.max_rate / TINY)) * TINY
    above = below + TINY
    assert math.nextafter(below, math.inf) == above
    assert float(ipr.pressure(below)) > 6e6 > float(ipr.pressure(above))
    assert found.diagnostics == (neighbours(below, above, tolerance),)
    if tolerance == EPSILON:  # 2.2e-14 of the reservoir pressure: less than any of them
        status = "discontinuous"
    assert found.status == status
    assert found.last_rate in (below, above)
    if status == "ok":
        assert found.rate == found.last_rate
        assert found.pressure == float(ipr.pressure(found.rate))
        assert abs(found.pressure - 6e6) <= 100.0 * tolerance * 20e6
    else:
        assert math.isnan(found.rate)
        assert math.isnan(found.pressure)
        assert float(ipr.pressure(below)) - 6e6 > 100.0 * tolerance * 20e6


def test_a_search_up_to_the_smallest_float_ends() -> None:
    """The only rates up to that maximum rate are zero and the maximum rate itself."""
    ipr = VogelIPR(20e6, TINY)
    outflow = Counted(of_the_issue)
    found = operating_point(ipr, outflow)
    assert set(outflow.rates) <= {0.0, TINY}
    assert found.status == "discontinuous"  # 20 MPa at one, and no pressure at the other
    assert found.last_rate == 0.0
    assert found.diagnostics == (neighbours(0.0, TINY, 1e-6),)


def test_an_outflow_curve_that_ends_between_two_of_the_smallest_floats() -> None:
    """The status is the one of a curve that ends, at the last rate where it has a value."""
    ipr = VogelIPR(20e6, 1e-320)
    last = 500 * TINY
    outflow = Counted(lambda rate: 6e6 if rate <= last else math.nan)
    found = operating_point(ipr, outflow)
    assert found.status == "outflow_undefined"
    assert found.last_rate == last
    assert math.isnan(found.rate)
    assert found.diagnostics == (neighbours(last, last + TINY, 1e-6),)


@pytest.mark.parametrize("tolerance", [EPSILON, 1e-9, 1e-6, 1e-3, 0.5, 1e300])
@pytest.mark.parametrize("points", [2, 5, 40])
def test_a_search_computes_the_outflow_at_no_more_than_75_rates_beyond_its_scan(
    tolerance: float, points: int
) -> None:
    """The rates asked are most where the curves cross just above a rate of the halving."""
    most = 0
    for size in (1.0, 2.0**-1000, 2.0**900, 1.7e-308, 3e-310):
        for halvings in (1, 7, 20):
            first = size / points
            crossing = math.nextafter(first * 0.5**halvings, math.inf)
            # An inflow curve that is above the outflow up to the crossing, and below beyond.
            ipr = LinearIPR(1.0, size)
            height = float(ipr.pressure(crossing))
            outflow = Counted(flat(height), points=points)
            found = operating_point(ipr, outflow, points=points, tolerance=tolerance)
            assert found.status in ("ok", "discontinuous")
            assert found.last_rate == pytest.approx(crossing, rel=max(2.0 * tolerance, 1e-3))
            most = max(most, len(outflow.rates) - points)
    assert most <= BEYOND_THE_SCAN
    if tolerance == EPSILON:
        assert most >= 70  # the 20 halvings and 50 steps at the least


@pytest.mark.parametrize("size", [-900, -300, 300, 900])  # a power of two
@pytest.mark.parametrize("tolerance", [EPSILON, 1e-6])
@pytest.mark.parametrize("kind", ["linear", "vogel", "fetkovich"])
def test_a_search_is_the_same_at_every_size_of_its_rates(
    kind: str, tolerance: float, size: int
) -> None:
    """A power of two changes no digit of a rate, so the search asks the same of the curves.

    That holds between the floats with all their digits: the smallest floats are a fixed
    distance apart, and the search there is the one of the tests above.
    """

    def search(factor: float) -> tuple[Any, ...]:
        build = {"linear": LinearIPR, "vogel": VogelIPR, "fetkovich": FetkovichIPR}[kind]
        rate = 1.0e-3 * factor
        ipr = build(20e6, rate / 20e6 if kind == "linear" else rate)
        outflow = Counted(lambda q: 6e6 + (2e9 / factor) * q)
        found = operating_point(ipr, outflow, tolerance=tolerance)
        asked = [each / factor for each in outflow.rates]
        return found.status, found.rate / factor, found.pressure, found.diagnostics, asked

    assert search(2.0**size) == search(1.0)
    assert search(1.0)[0] == "ok"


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


SLIPPAGE_METHODS: Final[tuple[SlippageMethod, ...]] = get_args(SlippageMethod)
#: The plunger of the report of #508: a diametral clearance of 0.004 in over 48 in.
FIT: Final[dict[str, Any]] = {"plunger_clearance": 0.004 * IN, "plunger_length": 48 * IN}
#: What each method takes besides the plunger, the pressure across it and the viscosity.
TAKES: Final[dict[str, tuple[str, ...]]] = {
    "patterson_2007": ("strokes_per_minute",),
    "patterson_2000": (),
    "robinson_reekstin": (),
    "laminar": ("strokes_per_minute", "stroke_length"),
}


def _slippage_at(point: Any, method: SlippageMethod, **more: Any) -> float:
    """The slippage of the plunger of the report, in the pump at a point, by its function."""
    of_the_pump = {
        "strokes_per_minute": MOTION.strokes_per_minute,
        "stroke_length": point.pump.respaced_pump_stroke,
    }
    return float(
        plunger_slippage(
            plunger_diameter=PUMP.plunger_diameter,
            clearance=FIT["plunger_clearance"],
            plunger_length=FIT["plunger_length"],
            pressure_difference=point.pump.discharge_pressure - point.intake_pressure,
            viscosity=CONDITIONS["damping_viscosity"],
            method=method,
            **{**{name: of_the_pump[name] for name in TAKES[method]}, **more},
        )
    )


def _point_of_the_report(method: SlippageMethod) -> Any:
    """The operating point of the well of #508, on the coarse grid of these tests."""
    ipr = LinearIPR(8.0e6, 30 / 86_400 / 6.0e6)
    return rod_pump_operating_point(
        ipr, RODS, TUBING, PUMP, MOTION, DEAD_OIL, slippage_method=method,
        points_per_cycle=COARSE, **FIT, **CONDITIONS,
    )  # fmt: skip


def test_these_tests_name_every_slippage_method() -> None:
    assert set(TAKES) == set(SLIPPAGE_METHODS)


@pytest.mark.parametrize("method", SLIPPAGE_METHODS)
def test_rod_pump_operating_point_gives_each_slippage_method_what_it_takes(
    method: SlippageMethod,
) -> None:
    """Every method of the slippage, with the well of the report (#508).

    The search has the pumping speed of the motion and, from each of its simulations,
    the stroke of the plunger in its barrel. ``"laminar"`` takes the two together, for
    the drag of the moving plunger, or neither. It was given the speed alone, and the
    search ended in an error at its first simulation: "the 'laminar' method needs both
    stroke_length and strokes_per_minute, or neither".
    """
    r = _point_of_the_report(method)
    assert r.status == r.pump.status == "ok"
    assert r.rate * 86_400 == pytest.approx(38.5, abs=0.2)
    # The slippage of the point is that of the pump at the point, to the last digit.
    assert r.slippage == _slippage_at(r, method)
    # A fit this tight lets little by: 0.2 to 0.6 % of the rate, by the method.
    assert 0.001 * r.rate < r.slippage < 0.01 * r.rate
    # A pump that does not tag: the stroke of the simulated pump is its own.
    assert r.pump.respaced_pump_stroke == r.pump.pump_stroke


def test_rod_pump_laminar_slippage_has_the_drag_of_the_stroke_of_the_plunger() -> None:
    """The laminar method at an operating point, in the form of its source (#508).

    Rowlan, McCoy & Lea (2012), the equation of their introduction and the summary of
    their Appendix I: ``q = 0.11655 SL SPM D C + 83745 D C³ Δp / (μ L)`` in bbl/d, with
    the stroke SL, the diameter D (the mean of the barrel's and the plunger's) and the
    diametral clearance C in inches, Δp in psi, μ in cP and the length L of the plunger
    in ft. The first term is "due to plunger velocity", with the velocity of the plunger
    on its upstroke, ``U = SL SPM / 360`` ft/s: the stroke is that of the plunger. The
    package has its own constants, within 0.03 % of these two (*Verification*).
    """
    r = _point_of_the_report("laminar")
    stroke = r.pump.pump_stroke
    assert stroke == pytest.approx(2.24, abs=0.01)  # of a polished-rod stroke of 2.5 m
    diameter = (PUMP.plunger_diameter + 0.5 * FIT["plunger_clearance"]) / IN
    clearance = FIT["plunger_clearance"] / IN
    across = (r.pump.discharge_pressure - r.intake_pressure) / PSI
    viscosity = CONDITIONS["damping_viscosity"] / units.CP  # 10 cP
    length = FIT["plunger_length"] / units.FT  # 4 ft
    drag = 0.11655 * (stroke / IN) * MOTION.strokes_per_minute * diameter * clearance
    viscous = 83745 * diameter * clearance**3 * across / (viscosity * length)
    assert r.slippage == pytest.approx((drag + viscous) * BPD, rel=5e-4)
    # More than half of it is the drag here. The stroke of the polished rod, which is
    # longer by the stretch of the rods, would overstate the drag by 11 %.
    assert drag / (drag + viscous) == pytest.approx(0.57, abs=0.005)
    by_the_polished_rod = _slippage_at(r, "laminar", stroke_length=MOTION.stroke_length)
    assert by_the_polished_rod / r.slippage == pytest.approx(1.065, abs=0.002)
    # Without the stroke and the speed, the viscous term alone.
    still = plunger_slippage(
        plunger_diameter=PUMP.plunger_diameter,
        clearance=FIT["plunger_clearance"],
        plunger_length=FIT["plunger_length"],
        pressure_difference=r.pump.discharge_pressure - r.intake_pressure,
        viscosity=CONDITIONS["damping_viscosity"],
        method="laminar",
    )
    assert float(still) == pytest.approx(viscous * BPD, rel=5e-4)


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
    # The pump fills partly, and so delivers what the reservoir supplies, 6 m³/d, where
    # the pump that fills delivers 39 (issue #110). Its fillage is 0.26 and not the
    # ratio of the two rates, 0.15: the gas left between the valves at the bottom of the
    # stroke expands before the standing valve opens, and takes 40 % of the effective
    # stroke of the pump that fills.
    assert r.pump.status == "ok"
    assert r.pump.liquid_rate == pytest.approx(r.rate, rel=1e-3)  # the default tolerance
    assert r.fillage == r.pump.fillage == pytest.approx(0.258, abs=0.002)
    assert r.liquid_fraction == r.pump.liquid_fraction == r.fillage  # no gas of its own
    full = simulate(RODS, TUBING, PUMP, MOTION, water, intake_pressure=1.0e6, **CONDITIONS)
    assert full.fillage == full.liquid_fraction == 1.0
    assert r.rate / full.liquid_rate == pytest.approx(0.154, abs=0.002)
    shorter = r.pump.effective_pump_stroke / full.effective_pump_stroke
    assert shorter == pytest.approx(0.597, abs=0.005)
    assert r.pump.liquid_rate / full.liquid_rate == pytest.approx(r.fillage * shorter, rel=1e-12)


def test_rod_pump_pumped_off_balances_within_the_tolerance_asked() -> None:
    water = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.98)
    ipr = LinearIPR(4.0e6, 2 / 86_400 / 1.0e6)
    well = (ipr, RODS, TUBING, PUMP, MOTION, water)
    at = {"minimum_intake_pressure": 1.0e6, "points_per_cycle": COARSE, **CONDITIONS}
    coarse = rod_pump_operating_point(*well, tolerance=1e-2, **at)
    fine = rod_pump_operating_point(*well, tolerance=1e-5, **at)
    assert coarse.status == fine.status == "pumped_off"
    assert coarse.rate == fine.rate == pytest.approx(ipr.rate(1.0e6))
    assert fine.pump.liquid_rate == pytest.approx(fine.rate, rel=1e-5)
    assert coarse.pump.liquid_rate == pytest.approx(coarse.rate, rel=1e-2)
    assert coarse.pump.liquid_rate != pytest.approx(coarse.rate, rel=1e-5)
    assert coarse.fillage == pytest.approx(fine.fillage, rel=1e-2)


def test_rod_pump_pumped_off_with_gas_of_the_fluid_and_slippage() -> None:
    # A weak well of a gassy oil: 75 % of what the pump takes in at 1.5 MPa is gas of the
    # fluid itself when it fills, and more when it is pumped off.
    gassy = BlackOil(api=30.0, gas_sg=0.7, gor=60.0, water_cut=0.3)
    ipr = LinearIPR(6.0e6, 1.0 / 86_400 / 1.0e6)
    r = rod_pump_operating_point(
        ipr, RODS, TUBING, PUMP, MOTION, gassy, minimum_intake_pressure=1.5e6,
        plunger_clearance=0.006 * IN, plunger_length=48 * IN, points_per_cycle=COARSE,
        **CONDITIONS,
    )  # fmt: skip
    assert r.status == "pumped_off"
    assert r.pump.status == "ok"
    assert r.rate == pytest.approx(ipr.rate(1.5e6))
    assert 0.5 < r.fillage == r.pump.fillage < 1.0
    # Of what the pump takes in, the fillage is the fluid of the well, and of that fluid
    # the liquid is what its free gas leaves.
    free = free_gas_fraction(gassy, 1.5e6, 340.0)
    assert free == pytest.approx(0.75, abs=0.02)
    assert r.liquid_fraction == pytest.approx(r.fillage * (1.0 - free), rel=1e-12)
    assert r.liquid_fraction == r.pump.liquid_fraction
    # The liquid of the simulation is that of the fluid in its share of the volume
    # taken in, and the slippage comes off as it does from a pump that fills.
    taken_in = r.pump.effective_pump_stroke * PUMP.area / MOTION.period
    assert r.pump.liquid_rate == pytest.approx(
        r.fillage * surface_liquid_rate(gassy, 1.5e6, 340.0, taken_in), rel=1e-12
    )
    assert 0.0 < r.slippage < 0.2 * taken_in
    assert r.pump.liquid_rate * (1.0 - r.slippage / taken_in) == pytest.approx(r.rate, rel=1e-3)


def test_rod_pump_pumped_off_with_gas_that_would_make_the_well_flow() -> None:
    """A lowest intake pressure of 7 MPa, and a pump that would be nine tenths gas at it.

    The gas of the fillage is taken at the intake pressure, in any amount, and goes up
    the tubing with the oil. Here it lightens the tubing from 12 MPa at the pump to 6:
    below the intake pressure, where the well would flow through the pump. The count of
    what the plunger displaces is no model of that, and the point has no fillage.
    """
    dead_oil = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.0)
    ipr = LinearIPR(11.5e6, 1.0 / 86_400 / 1.0e6)
    at = {"points_per_cycle": COARSE, **CONDITIONS}
    full = simulate(RODS, TUBING, PUMP, MOTION, dead_oil, intake_pressure=7.0e6, **at)
    assert full.discharge_pressure == pytest.approx(12.1e6, abs=0.1e6)
    assert full.liquid_rate > 5.0 * ipr.rate(7.0e6)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        r = rod_pump_operating_point(
            ipr, RODS, TUBING, PUMP, MOTION, dead_oil, minimum_intake_pressure=7.0e6, **at
        )
    assert r.status == "pumped_off"
    assert r.rate == pytest.approx(ipr.rate(7.0e6))
    assert r.intake_pressure == r.last_intake_pressure == 7.0e6
    assert math.isnan(r.fillage)
    assert math.isnan(r.liquid_fraction)
    # The simulation returned is the one whose count of the liquid is the supply.
    assert r.pump.status == "ok"
    assert r.pump.fillage == r.pump.liquid_fraction == pytest.approx(0.102, abs=0.003)
    assert r.pump.liquid_rate == pytest.approx(r.rate, rel=1e-3)
    assert r.pump.discharge_pressure == pytest.approx(6.0e6, abs=0.1e6)
    assert r.pump.discharge_pressure < r.intake_pressure
    # The search says why the point has no fillage, and the simulation what it found.
    assert [w.category for w in caught] == [SimulationWarning, SimulationWarning]
    assert [w.filename for w in caught] == [__file__, __file__]
    of_the_search, of_the_simulation = (str(w.message) for w in caught)
    assert of_the_search == (
        f"the fillage of the pumped-off pump was not found: at {r.pump.fillage:.10g}, where "
        "the liquid that the plunger displaces is what the reservoir supplies, the pump "
        f"intake pressure (7e+06 Pa) is not below the discharge pressure "
        f"({r.pump.discharge_pressure:.6g} Pa; {full.discharge_pressure:.6g} Pa for the pump "
        "that fills), and the well would flow through the pump, which the simulator does "
        "not model. The gas of the fillage goes up the tubing and makes it lighter, and "
        "where so little of what flows there is liquid that the traverse takes it as gas, "
        "the simulation says so. The simulation returned is that one, and the fillage of "
        "the point has no value (NaN)"
    )
    assert of_the_simulation.startswith("pump intake pressure (7e+06 Pa) is not below the")
    assert of_the_simulation.endswith("the well would flow without the pump")


def test_rod_pump_that_fills_and_delivers_the_supply_at_the_lowest_pressure_is_not_searched(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The pump that fills delivers what the reservoir supplies there, within the
    tolerance: it is the pump of the point, and no fillage is tried."""
    water = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.98)
    at = {"points_per_cycle": COARSE, **CONDITIONS}
    full = simulate(RODS, TUBING, PUMP, MOTION, water, intake_pressure=1.0e6, **at)
    # A reservoir that supplies 0.05 % less at 1 MPa than the pump delivers.
    ipr = LinearIPR(4.0e6, full.liquid_rate * (1.0 - 5e-4) / 3.0e6)
    tried: list[float] = []

    def counted(*args: Any, **kwargs: Any) -> RodPumpResult:
        tried.append(kwargs["fillage"])
        return simulate(*args, **kwargs)

    monkeypatch.setattr(rodlift.nodal, "simulate", counted)
    r = rod_pump_operating_point(
        ipr, RODS, TUBING, PUMP, MOTION, water, minimum_intake_pressure=1.0e6, **at
    )
    assert tried == [1.0]
    assert r.status == "pumped_off"
    assert r.fillage == r.liquid_fraction == r.pump.fillage == 1.0
    assert r.pump.liquid_rate == full.liquid_rate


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
    lift more than the reservoir supplies at the lowest intake pressure allowed.

    The pump is then simulated as it fills there, partly (issue #110). The load stays on
    its rods until the gas of the barrel is compressed, and its release late in the
    downstroke sets the string swinging: the plunger passes the standing valve by 36 cm,
    where that of the pump that fills passes it by 3 cm.
    """
    ipr = VogelIPR(20e6, 40 / 86_400)
    conditions = {**CONDITIONS, "damping_viscosity": 0.001, "points_per_cycle": 600}
    pump = Pump(plunger_diameter=1.5 * IN, dead_space=0.44)
    motion = SurfaceMotion(stroke_length=3.0, strokes_per_minute=10.0)
    with pytest.warns(SimulationWarning, match="the plunger reaches the standing valve") as caught:
        r = rod_pump_operating_point(ipr, DEEP, TUBING, pump, motion, DEAD_OIL, **conditions)
    assert len(caught) == 1
    message = str(caught[0].message)
    assert (
        "which could lift more than the reservoir supplies there and fills partly "
        f"(simulated at a fillage of {r.fillage:.3g}); as it is spaced" in message
    )
    assert r.status == r.pump.status == "pump_tagging"
    assert r.intake_pressure == units.P_STANDARD  # the default minimum
    assert r.rate == pytest.approx(ipr.rate(r.intake_pressure))
    # The pump with the spacing it lacks, filled so, delivers what the reservoir supplies.
    assert r.fillage == r.pump.fillage == pytest.approx(0.83, abs=0.005)
    assert r.liquid_fraction == r.pump.liquid_fraction == r.fillage  # a dead oil: no gas of its own
    assert r.pump.respaced_liquid_rate == pytest.approx(r.rate, rel=1e-3)
    assert -r.pump.min_valve_spacing == pytest.approx(0.361, abs=0.005)
    assert f"would pass it by {-r.pump.min_valve_spacing:.3g} m" in message
    # The pump that fills, at the same pressure: it delivers more, and tags by less.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        full = simulate(
            DEEP, TUBING, pump, motion, DEAD_OIL, intake_pressure=r.intake_pressure,
            **conditions,
        )  # fmt: skip
    assert full.fillage == full.liquid_fraction == 1.0
    assert full.respaced_liquid_rate > 1.02 * r.rate
    assert -full.min_valve_spacing == pytest.approx(0.027, abs=0.002)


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
    r, caught, tried = _search_at_fillages(monkeypatch, lambda p, fillage: pump_model(p), ipr, **kw)
    return r, caught, [p for p, _ in tried]


def _search_at_fillages(
    monkeypatch: pytest.MonkeyPatch, pump_model: Any, ipr: LinearIPR, **kw: Any
) -> tuple[Any, list[warnings.WarningMessage], list[tuple[float, float]]]:
    """rod_pump_operating_point with ``pump_model(intake_pressure, fillage)`` in place of
    simulate. Also returns the intake pressure and the fillage of every simulation."""
    tried: list[tuple[float, float]] = []

    def fake(*args: Any, intake_pressure: float, fillage: float, **kwargs: Any) -> RodPumpResult:
        tried.append((intake_pressure, fillage))
        result: RodPumpResult = pump_model(intake_pressure, fillage)
        return result

    monkeypatch.setattr(rodlift.nodal, "simulate", fake)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        r = rod_pump_operating_point(ipr, RODS, TUBING, PUMP, MOTION, WATER, **CONDITIONS, **kw)
    return r, caught, tried


def _filled(displacement: float, fillage: float, status: RodPumpStatus = "ok") -> RodPumpResult:
    """The result of a pump at a fillage, which delivers ``displacement``."""
    return dataclasses.replace(
        _result(displacement, status), fillage=fillage, liquid_fraction=fillage
    )


#: A reservoir that supplies 50 m³/d at zero pressure and 40 at 2 MPa, and that pressure
#: as the lowest of the pump intake.
WEAK: Final = LinearIPR(10e6, 50 / 86_400 / 10e6)
AT_2_MPA: Final[dict[str, Any]] = {"minimum_intake_pressure": 2.0e6}
PER_DAY: Final = 1 / 86_400  # m³/s per m³/d


def test_rod_pump_pumped_off_is_filled_to_what_the_reservoir_supplies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A pump that delivers 100 m³/d when it fills, and in proportion to its fillage.
    def pump(p: float, fillage: float) -> RodPumpResult:
        return _filled(100 * PER_DAY * fillage, fillage)

    r, caught, tried = _search_at_fillages(monkeypatch, pump, WEAK, **AT_2_MPA)
    assert r.status == "pumped_off"
    assert r.intake_pressure == r.last_intake_pressure == 2.0e6
    assert r.rate == pytest.approx(40 * PER_DAY)
    assert r.fillage == r.pump.fillage == pytest.approx(0.4, rel=1e-3)
    assert r.liquid_fraction == r.fillage
    assert r.pump.liquid_rate == pytest.approx(r.rate, rel=1e-3)
    assert not caught
    # The pump that fills first, then one fillage after the other at that pressure: each
    # halves the interval, which starts as the fillages from 0 to 1.
    assert tried[0] == (2.0e6, 1.0)
    assert [p for p, _ in tried] == [2.0e6] * len(tried)
    assert [fillage for _, fillage in tried[1:4]] == [0.5, 0.25, 0.375]
    assert len(tried) <= 12
    assert tried[-1][1] == r.fillage


def test_rod_pump_pumped_off_without_a_fillage_that_balances(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The same pump, gas locked below a fillage of 0.5: its delivery jumps from nothing
    # to 50 m³/d there, past the 40 m³/d that the reservoir supplies.
    def locking(p: float, fillage: float) -> RodPumpResult:
        if fillage < 0.5:
            return _filled(0.0, fillage, "not_pumping")
        return _filled(100 * PER_DAY * fillage, fillage)

    r, caught, tried = _search_at_fillages(monkeypatch, locking, WEAK, **AT_2_MPA)
    # The well is pumped off all the same, and produces what the reservoir supplies at
    # the lowest pressure; the fillage of its pump is not known.
    assert r.status == "pumped_off"
    assert r.intake_pressure == r.last_intake_pressure == 2.0e6
    assert r.rate == pytest.approx(40 * PER_DAY)
    assert math.isnan(r.fillage)
    assert math.isnan(r.liquid_fraction)
    # The simulation returned is the last one tried, next to the jump.
    last = tried[-1][1]
    assert r.pump.fillage == last == pytest.approx(0.5, abs=1e-9)
    assert [w.category for w in caught] == [ConvergenceWarning]
    said = str(caught[0].message)
    assert said.startswith(
        "the search found no fillage that balances the pumped-off pump and the reservoir at "
        "2e+06 Pa: at a "
        f"fillage of {last:.10g} the pump delivers "
    )
    assert said.endswith(
        "and the reservoir supplies 0.000463 m³/s. The simulation returned is that one, "
        "and the fillage of the point has no value (NaN)"
    )
    assert caught[0].filename == __file__
    # The first simulation and thirty more: the bound on the work of the search.
    assert len(tried) == 31


@pytest.mark.parametrize(
    ("light", "found"),
    [(2.0e6 + 1.0, True), (2.0e6, False), (1.5e6, False)],
    ids=["a pump at work", "nothing to pump against", "a well that flows"],
)
def test_rod_pump_pumped_off_is_a_pump_at_work_at_its_fillage(
    monkeypatch: pytest.MonkeyPatch, light: float, found: bool
) -> None:
    """The gas of the fillage lightens the tubing: below a fillage of 0.45 the discharge
    pressure of this pump is ``light``. A fillage at which the intake pressure, 2 MPa,
    is not below the discharge pressure is not one of the point."""

    def lightened(p: float, fillage: float) -> RodPumpResult:
        return dataclasses.replace(
            _filled(100 * PER_DAY * fillage, fillage),
            discharge_pressure=light if fillage < 0.45 else 1.2e7,
        )

    r, caught, tried = _search_at_fillages(monkeypatch, lightened, WEAK, **AT_2_MPA)
    assert r.status == "pumped_off"
    assert r.rate == pytest.approx(40 * PER_DAY)
    # The fillage at which the pump delivers the supply, 0.4, is found all the same.
    balance = tried[-1][1]
    assert r.pump.fillage == balance == pytest.approx(0.4, rel=1e-3)
    assert r.pump.discharge_pressure == light
    assert len(tried) <= 12
    if found:
        assert r.fillage == r.liquid_fraction == balance
        assert not caught
        return
    assert math.isnan(r.fillage)
    assert math.isnan(r.liquid_fraction)
    assert [w.category for w in caught] == [SimulationWarning]
    assert str(caught[0].message) == (
        f"the fillage of the pumped-off pump was not found: at {balance:.10g}, where the "
        "liquid that the plunger displaces is what the reservoir supplies, the pump intake "
        f"pressure (2e+06 Pa) is not below the discharge pressure ({light:.6g} Pa; 1.2e+07 "
        "Pa for the pump that fills), and the well would flow through the pump, which the "
        "simulator does not model. The gas of the fillage goes up the tubing and makes it "
        "lighter, and where so little of what flows there is liquid that the traverse "
        "takes it as gas, the simulation says so. The simulation returned is that one, and "
        "the fillage of the point has no value (NaN)"
    )
    assert caught[0].filename == __file__


def test_rod_pump_pumped_off_whose_simulator_does_not_answer_to_the_fillage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stand-in that delivers the same at any fillage, and does not say the fillage
    of its result: the search keeps its own fillages, and ends."""
    r, caught, tried = _search_at_fillages(
        monkeypatch, lambda p, fillage: _result(100 * PER_DAY), WEAK, **AT_2_MPA
    )
    assert r.status == "pumped_off"
    assert math.isnan(r.fillage)
    assert [w.category for w in caught] == [ConvergenceWarning]
    assert len(tried) == 31
    fillages = [fillage for _, fillage in tried]
    assert fillages[0] == 1.0
    assert fillages[1:] == [0.5**k for k in range(1, 31)]
    assert f"at a fillage of {0.5**30:.10g} the pump delivers" in str(caught[0].message)


#: What the simulator says of a tubing whose traverse has no value for the gas of a fillage.
NO_RUN: Final = (
    "the tubing traverse from the wellhead stopped before the pump (status "
    "'out_of_correlation_domain', 0 m of 1300 m, at 1e+06 Pa)"
)


def _refused(low: float, high: float, error: type[Exception] = InvalidInputError) -> Any:
    """A pump that delivers 100 m³/d when it fills, and in proportion to its fillage, and
    that the simulator refuses at the fillages from ``low`` to below ``high``."""

    def pump(p: float, fillage: float) -> RodPumpResult:
        if low <= fillage < high:
            raise error(NO_RUN)
        return _filled(100 * PER_DAY * fillage, fillage)

    return pump


@pytest.mark.parametrize("error", [InvalidInputError, CorrelationDomainError])
def test_rod_pump_pumped_off_goes_on_above_a_fillage_that_the_simulator_refuses(
    monkeypatch: pytest.MonkeyPatch, error: type[Exception]
) -> None:
    """The simulator has no run of this pump below a fillage of 0.3, as where the
    correlation of the tubing has no value for that much gas. A fillage refused counts
    as one at which the pump delivers less than the supply: the fillage of the well,
    0.4, is above it, and is found (the review of the pull request of issue #110)."""
    r, caught, tried = _search_at_fillages(monkeypatch, _refused(0.0, 0.3, error), WEAK, **AT_2_MPA)
    assert r.status == "pumped_off"
    assert r.rate == pytest.approx(40 * PER_DAY)
    assert r.fillage == r.liquid_fraction == r.pump.fillage == pytest.approx(0.4, rel=1e-3)
    assert r.pump.liquid_rate == pytest.approx(r.rate, rel=1e-3)
    assert not caught
    # The third simulation, at 0.25, is refused, and the search goes on between it and 0.5.
    assert [fillage for _, fillage in tried[:4]] == [1.0, 0.5, 0.25, 0.375]
    assert tried[-1][1] == r.fillage
    assert len(tried) <= 12


@pytest.mark.parametrize("error", [InvalidInputError, CorrelationDomainError])
def test_rod_pump_pumped_off_whose_fillage_is_one_that_the_simulator_refuses(
    monkeypatch: pytest.MonkeyPatch, error: type[Exception]
) -> None:
    """At the lowest fillage that the simulator accepts, 0.45, the pump delivers 45 m³/d
    and the reservoir supplies 40: the two agree at no fillage with a run."""
    r, caught, tried = _search_at_fillages(
        monkeypatch, _refused(0.0, 0.45, error), WEAK, **AT_2_MPA
    )
    assert r.status == "pumped_off"
    assert r.intake_pressure == r.last_intake_pressure == 2.0e6
    assert r.rate == pytest.approx(40 * PER_DAY)
    assert math.isnan(r.fillage)
    assert math.isnan(r.liquid_fraction)
    # The simulation returned is one that exists: at the lowest fillage that ran.
    ran = [fillage for _, fillage in tried if fillage >= 0.45]
    lower = max(fillage for _, fillage in tried if fillage < 0.45)
    assert r.pump.fillage == min(ran)
    assert 0.0 <= r.pump.fillage - 0.45 <= 1e-9
    assert r.pump.status == "ok"
    assert r.pump.liquid_rate == pytest.approx(45 * PER_DAY, rel=1e-8)
    assert [w.category for w in caught] == [ConvergenceWarning]
    assert str(caught[0].message) == (
        "the search found no fillage that balances the pumped-off pump and the reservoir at "
        "2e+06 Pa: at a "
        f"fillage of {r.pump.fillage:.10g} the pump delivers {r.pump.liquid_rate:.4g} m³/s "
        "and the reservoir supplies 0.000463 m³/s, and at the fillage tried next below it, "
        f"{r.pump.fillage - lower:.2g} lower, the simulator has no run of the pump: {NO_RUN}. "
        "What it reported at that fillage comes with the warnings of the simulation "
        f"returned, which is that at {r.pump.fillage:.10g}, and the fillage of the point "
        "has no value (NaN)"
    )
    # Ten digits, which tell the fillage from the one refused next below it.
    assert f"{r.pump.fillage:.10g}" != f"{lower:.10g}"
    assert 0.0 < r.pump.fillage - lower <= 1e-9
    assert caught[0].filename == __file__
    # The first simulation and thirty more: the bound on the work of the search.
    assert len(tried) == 31


def test_rod_pump_pumped_off_returns_the_run_next_to_the_fillages_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The simulator refuses this pump from a fillage of 0.3 to below 0.5, and not under
    it. The last fillage that ran, 0.25, is far from where the search ends, between
    fillages refused and 0.5: the pump of the point is the one at 0.5, which the message
    of the search names."""
    r, caught, tried = _search_at_fillages(monkeypatch, _refused(0.3, 0.5), WEAK, **AT_2_MPA)
    fillages = [fillage for _, fillage in tried]
    assert fillages[:4] == [1.0, 0.5, 0.25, 0.375]
    assert all(0.375 <= fillage < 0.5 for fillage in fillages[3:])  # refused, every one
    assert len(tried) == 31
    assert r.status == "pumped_off"
    assert math.isnan(r.fillage)
    assert r.pump.fillage == 0.5
    assert r.pump.liquid_rate == 50 * PER_DAY
    assert [w.category for w in caught] == [ConvergenceWarning]
    assert str(caught[0].message) == (
        "the search found no fillage that balances the pumped-off pump and the reservoir at "
        "2e+06 Pa: at a "
        "fillage of 0.5 the pump delivers 0.0005787 m³/s and the reservoir supplies "
        "0.000463 m³/s, and at the fillage tried next below it, 9.3e-10 lower, the "
        f"simulator has no run of the pump: {NO_RUN}. What it reported at that fillage "
        "comes with the warnings of the simulation returned, which is that at 0.5, and the "
        "fillage of the point has no value (NaN)"
    )


def test_rod_pump_pumped_off_that_ends_on_a_jump_above_a_fillage_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A fillage that was refused is forgotten once a higher one ran and delivered less.

    This pump is refused from a fillage of 0.2 to below 0.3, delivers 10 m³/d below
    0.45 and in proportion to its fillage from there on, 45 m³/d or more, where the
    reservoir supplies 40 m³/d. The search meets the refusal at 0.25, goes on above it
    and ends on the jump at 0.45, where every fillage ran: the message is that of a jump,
    and the pump is the last one tried.
    """

    def pump(p: float, fillage: float) -> RodPumpResult:
        if 0.2 <= fillage < 0.3:
            raise InvalidInputError(NO_RUN)
        return _filled(100 * PER_DAY * fillage if fillage >= 0.45 else 10 * PER_DAY, fillage)

    r, caught, tried = _search_at_fillages(monkeypatch, pump, WEAK, **AT_2_MPA)
    fillages = [fillage for _, fillage in tried]
    assert fillages[:5] == [1.0, 0.5, 0.25, 0.375, 0.4375]
    assert all(0.4375 <= fillage < 0.5 for fillage in fillages[4:])
    assert len(tried) == 31
    assert r.status == "pumped_off"
    assert math.isnan(r.fillage)
    assert r.pump.fillage == fillages[-1]
    assert abs(r.pump.fillage - 0.45) <= 1e-9
    assert [w.category for w in caught] == [ConvergenceWarning]
    assert str(caught[0].message) == (
        "the search found no fillage that balances the pumped-off pump and the reservoir at "
        "2e+06 Pa: at a "
        f"fillage of {r.pump.fillage:.10g} the pump delivers {r.pump.liquid_rate:.4g} m³/s "
        "and the reservoir supplies 0.000463 m³/s. The simulation returned is that one, "
        "and the fillage of the point has no value (NaN)"
    )


def test_rod_pump_pumped_off_whose_simulator_refuses_every_fillage_below_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The pump of the point is then the pump that fills, the one run of the search."""
    r, caught, tried = _search_at_fillages(monkeypatch, _refused(0.0, 1.0), WEAK, **AT_2_MPA)
    assert [fillage for _, fillage in tried] == [1.0, *(1.0 - 0.5**k for k in range(1, 31))]
    assert r.status == "pumped_off"
    assert r.rate == pytest.approx(40 * PER_DAY)
    assert math.isnan(r.fillage)
    assert math.isnan(r.liquid_fraction)
    assert r.pump.fillage == r.pump.liquid_fraction == 1.0
    assert r.pump.liquid_rate == 100 * PER_DAY
    assert [w.category for w in caught] == [ConvergenceWarning]
    assert str(caught[0].message).startswith(
        "the search found no fillage that balances the pumped-off pump and the reservoir at "
        "2e+06 Pa: at a "
        "fillage of 1 the pump delivers 0.001157 m³/s and the reservoir supplies 0.000463 "
        "m³/s, and at the fillage tried next below it, 9.3e-10 lower, the simulator has no "
        "run of the pump: the tubing traverse from the wellhead stopped before the pump "
    )
    assert str(caught[0].message).endswith(
        "What it reported at that fillage comes with the warnings of the simulation "
        "returned, which is that at 1, and the fillage of the point has no value (NaN)"
    )


def test_rod_pump_pumped_off_keeps_what_a_refused_fillage_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """What the simulator reported before it refused a fillage says why it did. It stays
    with the reports of the search, unit mistakes left out as for the other simulations,
    and is no warning of the point, whose pump is another."""

    def pump(p: float, fillage: float) -> RodPumpResult:
        if fillage < 0.3:
            report(f"the correlation has no value at a fillage of {fillage:g}", RodliftWarning)
            report("units", UnitsWarning)
            raise InvalidInputError(NO_RUN)
        return _filled(100 * PER_DAY * fillage, fillage)

    r, caught, tried = _search_at_fillages(monkeypatch, pump, WEAK, **AT_2_MPA)
    assert r.fillage == pytest.approx(0.4, rel=1e-3)
    assert [fillage for _, fillage in tried if fillage < 0.3] == [0.25]
    assert not caught
    assert r.diagnostics == ((RodliftWarning, "the correlation has no value at a fillage of 0.25"),)


def test_rod_pump_pumped_off_next_to_a_refused_fillage_warns_of_what_was_reported_there(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Where the search ends next to a fillage that the simulator refuses, what it
    reported there says why. It is a warning of the point then, after those of the
    simulation returned: each thing once, and no unit mistake. The command and the tool
    give the warnings of a point and not its diagnostics, and the message of the search
    sent them to the diagnostics (the second review of the pull request of issue #110)."""

    def pump(p: float, fillage: float) -> RodPumpResult:
        report("of every simulation", RodliftWarning)
        if fillage < 0.45:
            report(f"the correlation has no value at a fillage of {fillage:.10g}", RodliftWarning)
            report("units", UnitsWarning)
            raise InvalidInputError(NO_RUN)
        report("of a simulation that ran", SimulationWarning)
        return _filled(100 * PER_DAY * fillage, fillage)

    r, caught, tried = _search_at_fillages(monkeypatch, pump, WEAK, **AT_2_MPA)
    lower = max(fillage for _, fillage in tried if fillage < 0.45)
    assert math.isnan(r.fillage)
    assert 0.0 < r.pump.fillage - lower <= 1e-9
    assert caught[0].category is ConvergenceWarning
    assert [(w.category, str(w.message)) for w in caught[1:]] == [
        (RodliftWarning, "of every simulation"),
        (SimulationWarning, "of a simulation that ran"),
        (RodliftWarning, f"the correlation has no value at a fillage of {lower:.10g}"),
    ]
    assert [w.filename for w in caught] == [__file__] * 4
    # The fillages refused before that one are with the reports of the search only.
    refused = [fillage for _, fillage in tried if fillage < 0.45]
    assert (len(tried), len(refused)) == (31, 15)
    assert [d.message for d in r.diagnostics if "has no value" in d.message] == [
        f"the correlation has no value at a fillage of {fillage:.10g}" for fillage in refused
    ]


def test_rod_pump_pumped_off_remembers_a_refusal_that_has_no_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A refusal that has no text is remembered by the class of its error, and the pump
    returned is the one next to it, as for any other. The search took such a refusal for
    none, and ended on the last simulation that ran (the second review of the pull
    request of issue #110)."""

    def pump(p: float, fillage: float) -> RodPumpResult:
        if fillage < 0.45:
            raise InvalidInputError("")
        return _filled(100 * PER_DAY * fillage, fillage)

    r, caught, tried = _search_at_fillages(monkeypatch, pump, WEAK, **AT_2_MPA)
    assert math.isnan(r.fillage)
    assert r.pump.fillage == min(fillage for _, fillage in tried if fillage >= 0.45)
    assert [w.category for w in caught] == [ConvergenceWarning]
    said = str(caught[0].message)
    assert f"at a fillage of {r.pump.fillage:.10g} the pump delivers" in said
    assert "the simulator has no run of the pump: InvalidInputError. What it reported " in said


@pytest.mark.parametrize(
    ("supplied_at", "found"),
    [(None, False), (0.375, True)],
    ids=["ends next to the refusal", "finds its fillage above the refusal"],
)
def test_rod_pump_pumped_off_frees_a_refused_simulation_without_the_collector(
    monkeypatch: pytest.MonkeyPatch, supplied_at: float | None, found: bool
) -> None:
    """The search remembers what a refusal said, and not the error. An error holds the
    frames of the simulation that it ended, with all that they computed, and they hold
    the frame of the search: kept there, the error and the search would hold each other,
    and the refused simulation would stay in memory until the collector of cycles ran.
    Here it does not run, and what each simulation made is gone when the point is
    returned: where the search ends next to the refusal, and where it finds its fillage
    above it (the third pass of the review of the pull request of issue #110)."""

    class Made:
        """What a simulation holds while it runs."""

    made: list[weakref.ref[Made]] = []

    def pump(p: float, fillage: float) -> RodPumpResult:
        held = Made()
        made.append(weakref.ref(held))
        if fillage < 0.3:
            raise InvalidInputError("the correlation has no value")
        return _filled((40 if fillage == supplied_at else 100) * PER_DAY, fillage)

    collecting = gc.isenabled()
    gc.disable()
    try:
        r, caught, tried = _search_at_fillages(monkeypatch, pump, WEAK, **AT_2_MPA)
        alive = [reference() is not None for reference in made]
    finally:
        if collecting:
            gc.enable()
    assert [w.category for w in caught] == ([] if found else [ConvergenceWarning])
    assert (r.fillage == 0.375) if found else math.isnan(r.fillage)
    refused = [fillage for _, fillage in tried if fillage < 0.3]
    assert refused[0] == 0.25
    assert len(refused) == (1 if found else 15)
    assert len(alive) == len(tried)
    assert not any(alive)


def test_rod_pump_pumped_off_next_to_the_pump_that_fills_has_its_fillage_in_ten_digits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The simulator refuses this pump below a fillage of 0.9999999. The pump returned is
    at the next fillage tried above it, which six digits print as 1, the fillage of the
    pump that fills: the message has ten (the second review of the pull request of issue
    #110)."""
    r, caught, _ = _search_at_fillages(monkeypatch, _refused(0.0, 0.9999999), WEAK, **AT_2_MPA)
    assert math.isnan(r.fillage)
    assert 0.9999999 <= r.pump.fillage < 1.0
    assert f"{r.pump.fillage:.6g}" == "1"
    fillage = f"{r.pump.fillage:.10g}"
    assert fillage.startswith("0.9999999")
    assert len(fillage) == 12
    said = str(caught[0].message)
    assert f"at a fillage of {fillage} the pump delivers" in said
    assert said.endswith(
        f"returned, which is that at {fillage}, and the fillage of the point has no value (NaN)"
    )


@pytest.mark.parametrize("error", [RodliftError, ZeroDivisionError])
def test_rod_pump_pumped_off_does_not_take_another_error_for_a_refusal(
    monkeypatch: pytest.MonkeyPatch, error: type[Exception]
) -> None:
    """Only what the simulator raises where it has no run of the pump is a refusal. A
    run that is not finite is a defect of the package (a bare ``RodliftError``), and
    ends the search, as any other error does."""

    def broken(p: float, fillage: float) -> RodPumpResult:
        if fillage < 1.0:
            raise error("not a refusal")
        return _filled(100 * PER_DAY, 1.0)

    with pytest.raises(error) as raised:
        _search_at_fillages(monkeypatch, broken, WEAK, **AT_2_MPA)
    assert type(raised.value) is error
    assert str(raised.value) == "not a refusal"


#: A reservoir whose pressure is 0.05 % above the lowest intake pressure of the pump, 2
#: MPa: what it supplies there is half of what the default tolerance counts as nothing.
ALL_BUT_STATIC: Final = LinearIPR(2.0e6 * 1.0005, 50 / 86_400 / 10e6)


def test_rod_pump_pumped_off_with_next_to_no_supply_names_its_fillage_in_ten_digits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pump that is gas locked below a fillage of 0.001: the first fillage that the
    search tries there is 2⁻¹⁰, and the message has all of it, where six digits cut it."""

    def locking(p: float, fillage: float) -> RodPumpResult:
        if fillage < 0.001:
            return _filled(0.0, fillage, "not_pumping")
        return _filled(100 * PER_DAY * fillage, fillage)

    r, caught, tried = _search_at_fillages(monkeypatch, locking, ALL_BUT_STATIC, **AT_2_MPA)
    assert [fillage for _, fillage in tried] == [0.5**k for k in range(11)]
    assert math.isnan(r.fillage)
    assert r.pump.fillage == 0.5**10
    assert (f"{0.5**10:.10g}", f"{0.5**10:.6g}") == ("0.0009765625", "0.000976562")
    assert [w.category for w in caught] == [SimulationWarning]
    assert "), and at a fillage of 0.0009765625 no fluid goes through the valves of " in str(
        caught[0].message
    )


@pytest.mark.parametrize("status", ["not_pumping", "pump_tagging"])
def test_rod_pump_pumped_off_with_next_to_no_supply_has_no_fillage(
    monkeypatch: pytest.MonkeyPatch, status: RodPumpStatus
) -> None:
    """A pump that is gas locked below a fillage of 0.3 delivers nothing there, which is
    what this reservoir supplies, within the tolerance. So it is at every fillage below
    0.3: the first one tried is not the fillage of the well (the review of the pull
    request of issue #110, which had it as the fillage found)."""

    def locking(p: float, fillage: float) -> RodPumpResult:
        if fillage < 0.3:
            return _filled(0.0, fillage, status)
        return _filled(100 * PER_DAY * fillage, fillage)

    r, caught, tried = _search_at_fillages(monkeypatch, locking, ALL_BUT_STATIC, **AT_2_MPA)
    supply = float(ALL_BUT_STATIC.rate(2.0e6))
    assert 0.0 < supply < 1e-3 * ALL_BUT_STATIC.max_rate
    assert r.rate == supply
    assert r.intake_pressure == r.last_intake_pressure == 2.0e6
    assert math.isnan(r.fillage)
    assert math.isnan(r.liquid_fraction)
    assert [fillage for _, fillage in tried] == [1.0, 0.5, 0.25]
    assert r.pump.fillage == 0.25
    assert r.pump.status == status
    assert r.pump.respaced_effective_pump_stroke == r.pump.respaced_liquid_rate == 0.0
    assert all(w.category is SimulationWarning for w in caught)
    assert [w.filename for w in caught] == [__file__] * len(caught)
    assert str(caught[0].message) == (
        "the fillage of the pumped-off pump was not found: the reservoir supplies next to "
        f"nothing at 2e+06 Pa ({supply:.4g} m³/s, which counts as none within the "
        "tolerance), and at a fillage of 0.25 no fluid goes through the valves of the "
        "pump. It delivers nothing there, as at every fillage at which it does not pump, "
        "and none of them is the fillage of the well. The simulation returned is that one, "
        "and the fillage of the point has no value (NaN)"
    )
    if status == "not_pumping":
        assert r.status == "pumped_off"
        assert len(caught) == 1
    else:
        # The run of a pump that tags is that of the pump with the spacing it lacks.
        assert r.status == "pump_tagging"
        assert len(caught) == 2
        assert "the pump lacks that much valve spacing" in str(caught[1].message)


def _counted(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """The fillages of the simulations of a search, which are those of the simulator."""
    tried: list[float] = []

    def counted(*args: Any, **kwargs: Any) -> RodPumpResult:
        tried.append(kwargs["fillage"])
        return simulate(*args, **kwargs)

    monkeypatch.setattr(rodlift.nodal, "simulate", counted)
    return tried


#: A well of 98 % water with its tubing by the correlation of Guzhov et al., which has no
#: value where more than 81.7 % of what flows is gas: at the fillages below 0.165 of
#: this pump, at an intake pressure of 1 MPa.
NEARLY_WATER: Final = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.98)
BY_GUZHOV: Final[dict[str, Any]] = {
    "minimum_intake_pressure": 1.0e6,
    "options": SimulationOptions(points_per_cycle=COARSE, tubing_correlation="guzhov"),
}
OUTSIDE_GUZHOV: Final = (
    "guzhov was developed for pipelines within 9° of the horizontal and is used here "
    "outside its range of pipe inclinations, 0° to 9° from the horizontal in the "
    "direction of flow"
)


def test_rod_pump_pumped_off_above_the_fillages_that_the_tubing_correlation_refuses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The reservoir supplies 3 m³/d at 1 MPa, where the pump that fills delivers 39.

    The fourth simulation of the search, at a fillage of 0.125, has no discharge
    pressure: 86 % of what would flow in the tubing is gas. The search ended there with
    the error of that simulation, for a well that has a pumped-off point without a
    fillage (the review of the pull request of issue #110, in whose grid of 750 wells
    ten such ones were refused). It goes on above that fillage, and finds 0.194.
    """
    ipr = LinearIPR(5.0e6, 3.0 / 86_400 / 4.0e6)
    tried = _counted(monkeypatch)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        r = rod_pump_operating_point(
            ipr, RODS, TUBING, PUMP, MOTION, NEARLY_WATER, **CONDITIONS, **BY_GUZHOV
        )
    assert tried[:5] == [1.0, 0.5, 0.25, 0.125, 0.1875]
    assert min(tried[4:]) > 0.125
    assert len(tried) == 13
    assert r.status == "pumped_off"
    assert r.rate == pytest.approx(3.0 / 86_400)
    assert r.fillage == r.liquid_fraction == r.pump.fillage == pytest.approx(0.1936, abs=5e-4)
    assert r.pump.status == "ok"
    assert r.pump.liquid_rate == pytest.approx(r.rate, rel=1e-3)
    # The warnings are those of the pump of the point; what the simulator said of the
    # fillage that it refused is with the reports of the search.
    assert [(w.category, str(w.message)) for w in caught] == [
        (CorrelationRangeWarning, OUTSIDE_GUZHOV)
    ]
    assert caught[0].filename == __file__
    assert r.diagnostics == (
        (CorrelationRangeWarning, OUTSIDE_GUZHOV),
        (
            RodliftWarning,
            "traverse stopped 0 m from its start: Guzhov correlation has no solution for "
            "no-slip gas fraction 0.861 > 0.817 with Froude number 0.08051 < 4",
        ),
    )


def test_rod_pump_pumped_off_at_a_fillage_that_the_tubing_correlation_refuses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The reservoir of the same well supplies 1 m³/d, and the pump delivers 1.5 m³/d at
    the lowest fillage at which the correlation has a value, 0.165: no run of the pump
    delivers the supply, and the point has no fillage."""
    ipr = LinearIPR(5.0e6, 1.0 / 86_400 / 4.0e6)
    tried = _counted(monkeypatch)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        r = rod_pump_operating_point(
            ipr, RODS, TUBING, PUMP, MOTION, NEARLY_WATER, **CONDITIONS, **BY_GUZHOV
        )
    assert len(tried) == 31
    assert r.status == "pumped_off"
    assert r.rate == pytest.approx(1.0 / 86_400)
    assert math.isnan(r.fillage)
    assert math.isnan(r.liquid_fraction)
    # The pump of the point is a run that exists: the one next to the fillages refused.
    assert r.pump.status == "ok"
    assert r.pump.fillage == pytest.approx(0.16515, abs=2e-5)
    assert r.pump.liquid_rate == pytest.approx(1.526 / 86_400, rel=2e-3)
    # The warnings of the pump returned, and then what the simulator reported at the
    # fillage refused next below it: the warning of the traverse that the message of the
    # search speaks of, which says that the correlation of Guzhov has no value there.
    assert [w.category for w in caught] == [
        ConvergenceWarning, CorrelationRangeWarning, RodliftWarning,
    ]  # fmt: skip
    assert [w.filename for w in caught] == [__file__] * 3
    assert str(caught[1].message) == OUTSIDE_GUZHOV
    assert str(caught[2].message).startswith(
        "traverse stopped 0 m from its start: Guzhov correlation has no solution for "
        "no-slip gas fraction 0.8"
    )
    assert (RodliftWarning, str(caught[2].message)) in r.diagnostics
    said = str(caught[0].message)
    assert said.startswith(
        "the search found no fillage that balances the pumped-off pump and the reservoir at "
        "1e+06 Pa: at a "
        f"fillage of {r.pump.fillage:.10g} the pump delivers {r.pump.liquid_rate:.4g} m³/s and "
        "the reservoir supplies 1.157e-05 m³/s, and at the fillage tried next below it, "
        f"9.3e-10 lower, the simulator has no run of the pump: {NO_RUN}: there is no "
        "discharge pressure for this rate and wellhead pressure; "
    )
    assert said.endswith(
        "(the warning of the traverse says which), as when a very viscous oil needs more "
        "pressure than any pump gives. What it reported at that fillage comes with the "
        f"warnings of the simulation returned, which is that at {r.pump.fillage:.10g}, and "
        "the fillage of the point has no value (NaN)"
    )
    # The warning of the traverse that the message speaks of, for each fillage refused.
    of_the_traverse = [d.message for d in r.diagnostics if d.category is RodliftWarning]
    assert len(of_the_traverse) >= 3
    assert all(
        text.startswith(
            "traverse stopped 0 m from its start: Guzhov correlation has no solution for "
            "no-slip gas fraction 0.8"
        )
        for text in of_the_traverse
    )


def test_rod_pump_pumped_off_whose_reservoir_supplies_next_to_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A reservoir of water 0.05 % above the lowest intake pressure of the pump, 0.3 MPa.

    It supplies there 0.003 m³/d, half of what the default tolerance counts as nothing.
    The pump delivers 4 m³/d at a fillage of 0.25 and is gas locked at 0.125, where it
    delivers nothing: that agrees with the supply, and is no fillage of the well.
    """
    water = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=1.0)
    ipr = LinearIPR(1.0005 * 0.3e6, 20 / 86_400 / 1.0e6)
    assert 0.0 < float(ipr.rate(0.3e6)) < 1e-3 * ipr.max_rate
    tried = _counted(monkeypatch)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        r = rod_pump_operating_point(
            ipr, RODS, TUBING, PUMP, MOTION, water, minimum_intake_pressure=0.3e6,
            points_per_cycle=COARSE, **CONDITIONS,
        )  # fmt: skip
    assert tried == [1.0, 0.5, 0.25, 0.125]
    assert r.status == "pumped_off"
    assert r.rate == pytest.approx(0.003 / 86_400, rel=1e-6)
    assert math.isnan(r.fillage)
    assert math.isnan(r.liquid_fraction)
    assert r.pump.status == "not_pumping"
    assert r.pump.fillage == r.pump.liquid_fraction == 0.125
    assert r.pump.liquid_rate == r.pump.effective_pump_stroke == 0.0
    assert [w.category for w in caught] == [SimulationWarning, SimulationWarning]
    assert [w.filename for w in caught] == [__file__, __file__]
    of_the_search, of_the_simulation = (str(w.message) for w in caught)
    assert of_the_search == (
        "the fillage of the pumped-off pump was not found: the reservoir supplies next to "
        "nothing at 300000 Pa (3.472e-08 m³/s, which counts as none within the tolerance), "
        "and at a fillage of 0.125 no fluid goes through the valves of the pump. It "
        "delivers nothing there, as at every fillage at which it does not pump, and none "
        "of them is the fillage of the well. The simulation returned is that one, and the "
        "fillage of the point has no value (NaN)"
    )
    assert of_the_simulation.startswith("the pump does not pump: no fluid came in through its ")
    # With twice the tolerance in the supply, the pump has a fillage: the one at which it
    # starts to pump, between the two.
    more = LinearIPR(1.002 * 0.3e6, 20 / 86_400 / 1.0e6)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        found = rod_pump_operating_point(
            more, RODS, TUBING, PUMP, MOTION, water, minimum_intake_pressure=0.3e6,
            points_per_cycle=COARSE, **CONDITIONS,
        )  # fmt: skip
    assert found.status == "pumped_off"
    assert found.pump.status == "ok"
    assert 0.125 < found.fillage == found.pump.fillage < 0.25
    assert found.pump.liquid_rate == pytest.approx(found.rate, rel=1e-3)


def test_rod_pump_pumped_off_whose_slippage_is_all_that_the_pump_takes_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The same reservoir, and a worn pump: 0.33 mm of clearance on a plunger of 48 in.

    At a fillage of 0.5 fluid goes through the valves of this pump, 31.3 m³/d over its
    effective stroke, and 36.4 m³/d of water slip past its plunger and come back into the
    barrel: the pump delivers nothing, which agrees with a supply that counts as none.
    So it does wherever it takes in no more than slips, and the first such fillage that
    the search tries is not the fillage of the well (the second review of the pull
    request of issue #110, which had it as the fillage found: the search looked only for
    a pump through whose valves no fluid goes).
    """
    water = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=1.0)
    worn: dict[str, Any] = {
        "plunger_clearance": 0.3273e-3, "plunger_length": 48 * IN,
        "slippage_viscosity": 0.00042,
    }  # fmt: skip
    ipr = LinearIPR(1.0005 * 0.3e6, 20 / 86_400 / 1.0e6)
    tried = _counted(monkeypatch)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        r = rod_pump_operating_point(
            ipr, RODS, TUBING, PUMP, MOTION, water, minimum_intake_pressure=0.3e6,
            points_per_cycle=COARSE, **CONDITIONS, **worn,
        )  # fmt: skip
    assert tried == [1.0, 0.5]
    assert r.status == "pumped_off"
    assert r.rate == pytest.approx(0.003 / 86_400, rel=1e-6)
    assert math.isnan(r.fillage)
    assert math.isnan(r.liquid_fraction)
    assert r.pump.status == "ok"
    assert r.pump.fillage == 0.5
    taken_in = r.pump.effective_pump_stroke * PUMP.area / MOTION.period
    assert taken_in == pytest.approx(31.32 * PER_DAY, rel=1e-3)
    assert r.slippage == pytest.approx(36.38 * PER_DAY, rel=1e-3)
    assert r.pump.liquid_rate == pytest.approx(15.36 * PER_DAY, rel=1e-3)
    assert [(w.category, w.filename) for w in caught] == [(SimulationWarning, __file__)]
    assert f"{r.slippage:.4g}" == "0.000421"
    assert str(caught[0].message) == (
        "the fillage of the pumped-off pump was not found: the reservoir supplies next to "
        "nothing at 300000 Pa (3.472e-08 m³/s, which counts as none within the tolerance), "
        "and at a fillage of 0.5 the liquid that slips past the plunger (0.000421 m³/s) "
        "fills the whole volume that the pump takes in. It delivers nothing there, as at "
        "every fillage at which it takes in no more than slips, and none of them is the "
        "fillage of the well. The simulation returned is that one, and the fillage of the "
        "point has no value (NaN)"
    )
    # With four times the supply, twice what counts as none, the pump has a fillage: the
    # one at which it takes in that much more than slips.
    more = LinearIPR(1.002 * 0.3e6, 20 / 86_400 / 1.0e6)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        found = rod_pump_operating_point(
            more, RODS, TUBING, PUMP, MOTION, water, minimum_intake_pressure=0.3e6,
            points_per_cycle=COARSE, **CONDITIONS, **worn,
        )  # fmt: skip
    assert found.status == "pumped_off"
    assert found.rate == pytest.approx(0.012 / 86_400, rel=1e-6)
    assert found.fillage == found.pump.fillage == pytest.approx(0.8646, abs=5e-4)
    taken_in = found.pump.effective_pump_stroke * PUMP.area / MOTION.period
    assert 0.0 < taken_in - found.slippage < 1e-3 * taken_in


def test_rod_pump_pumped_off_whose_tubing_is_taken_as_gas_would_flow() -> None:
    """Nearly water, 4 MPa at the lowest under a wellhead at 1 MPa, and a weak reservoir.

    The pump that fills delivers 40 m³/d there. A reservoir that supplies 0.12 m³/d,
    0.30 % of it, has a fillage, 0.0040, with 9.0 MPa above the pump. One that supplies
    0.10 m³/d has none. At the fillage at which the pump delivers that, 0.0022, no more
    than 0.1 % of the volume that flows in the tubing is liquid: its traverse takes it
    as gas that carries its liquid over its 1,300 m, and the discharge pressure is
    1.1 MPa, below the intake pressure. The point says that the well would flow, and by
    which rule: the warning of the simulation is with it (the review of the pull request
    of issue #110).
    """
    lowest = 4.0e6
    at = {"minimum_intake_pressure": lowest, "points_per_cycle": COARSE, **CONDITIONS}
    full = simulate(
        RODS, TUBING, PUMP, MOTION, NEARLY_WATER, intake_pressure=lowest,
        points_per_cycle=COARSE, **CONDITIONS,
    )  # fmt: skip
    assert full.liquid_rate * 86_400 == pytest.approx(40.0, abs=0.05)

    def point(supply: float) -> tuple[Any, list[str]]:
        ipr = LinearIPR(lowest + 0.4e6, supply / 86_400 / 0.4e6)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            op = rod_pump_operating_point(ipr, RODS, TUBING, PUMP, MOTION, NEARLY_WATER, **at)
        assert [w.category for w in caught] == [SimulationWarning] * len(caught)
        assert [w.filename for w in caught] == [__file__] * len(caught)
        assert op.status == "pumped_off"
        assert op.rate * 86_400 == pytest.approx(supply, rel=1e-12)
        return op, [str(w.message) for w in caught]

    found, said = point(0.12)
    assert said == []
    assert found.fillage == found.pump.fillage == pytest.approx(0.0040, abs=0.00005)
    assert found.pump.discharge_pressure == pytest.approx(8.97e6, rel=2e-3)
    assert found.pump.liquid_rate * 86_400 == pytest.approx(0.12, rel=1e-3)

    none, said = point(0.10)
    assert math.isnan(none.fillage)
    assert math.isnan(none.liquid_fraction)
    assert none.pump.status == "ok"
    assert none.pump.fillage == pytest.approx(0.00223, abs=0.00002)
    assert none.pump.liquid_rate * 86_400 == pytest.approx(0.10, rel=1e-3)
    assert none.pump.discharge_pressure == pytest.approx(1.115e6, rel=2e-3)
    of_the_search, of_the_tubing, of_the_pump = said
    assert of_the_search.startswith(
        f"the fillage of the pumped-off pump was not found: at {none.pump.fillage:.10g}, "
    )
    assert (
        f"is not below the discharge pressure ({none.pump.discharge_pressure:.6g} Pa; "
        f"{full.discharge_pressure:.6g} Pa for the pump that fills), and the well would flow "
        "through the pump, which the simulator does not model. The gas of the fillage goes "
        "up the tubing and makes it lighter, and where so little of what flows there is "
        "liquid that the traverse takes it as gas, the simulation says so."
    ) in of_the_search
    assert of_the_tubing.startswith(
        "the tubing above the pump was computed as gas over 1300 m of its 1300 m: no more "
        "than 0.1 % of the volume that flows there is liquid"
    )
    assert of_the_pump == (
        f"pump intake pressure (4e+06 Pa) is not below the discharge pressure "
        f"({none.pump.discharge_pressure:.4g} Pa): the well would flow without the pump"
    )


def test_rod_pump_point_of_a_fluid_that_is_nearly_all_gas_says_how_its_tubing_was_computed() -> (
    None
):
    """An oil with 12,000 m³/m³ of gas and a weak reservoir, under a wellhead at 1 MPa.

    The pump fills, and the point is ``ok``: 1.0 MPa at the intake and 1.1 MPa above the
    pump, which is the pressure of a column of gas. The traverse took the whole tubing
    as gas that carries its liquid, and the point said nothing of it (issue #510). The
    warning of its simulation is now with it.
    """
    oil = BlackOil(api=30.0, gas_sg=0.7, gor=12_000.0, water_cut=0.0)
    ipr = LinearIPR(3.0e6, 0.05 / 86_400 / 3.0e6)  # 0.05 m³/d at zero pressure
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        found = rod_pump_operating_point(
            ipr, RODS, TUBING, PUMP, MOTION, oil, points_per_cycle=COARSE, **CONDITIONS
        )
    assert found.status == "ok"
    assert found.fillage == 1.0
    assert found.rate * 86_400 == pytest.approx(0.0328, rel=1e-2)
    assert found.intake_pressure == pytest.approx(1.03e6, rel=1e-2)
    assert found.pump.discharge_pressure == pytest.approx(1.114e6, rel=2e-3)
    assert [(w.category, w.filename) for w in caught] == [(SimulationWarning, __file__)]
    said = str(caught[0].message)
    assert said.startswith(
        "the tubing above the pump was computed as gas over 1300 m of its 1300 m: no more "
        "than 0.1 % of the volume that flows there is liquid"
    )
    assert said.endswith(
        f"the discharge pressure, {found.pump.discharge_pressure:.4g} Pa, holds only if the "
        "gas does carry the liquid"
    )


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


def _with_stroke(result: RodPumpResult, stroke: float) -> RodPumpResult:
    """A result of ``_result`` whose simulated pump has a plunger stroke, m."""
    return dataclasses.replace(result, respaced_pump_stroke=stroke)


def test_rod_pump_laminar_slippage_of_a_tagging_pump_is_that_of_the_pump_simulated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pump that tags has no stroke of its own: ``pump_stroke`` is NaN (#508).

    The delivery that the search takes for it is that of the pump that was simulated,
    the same pump with the valve spacing that it lacks, and so is the stroke that the
    laminar method gets for the drag of the plunger.
    """
    ipr = LinearIPR(10e6, 50 / 86_400 / 10e6)  # 50 m³/d at zero pressure, 40 at 2 MPa
    q = 1 / 86_400

    # 20 m³/d per MPa of intake pressure, and the plunger passes the valve by 1 cm.
    def tagging(p: float) -> RodPumpResult:
        respaced = _with_stroke(_result(20 * q * p / 1e6, "pump_tagging"), 2.0)
        return dataclasses.replace(respaced, min_valve_spacing=-0.01)

    r, caught, _ = _search(monkeypatch, tagging, ipr, slippage_method="laminar", **FIT)
    assert r.status == r.pump.status == "pump_tagging"
    assert [w.category for w in caught] == [SimulationWarning]
    assert math.isnan(r.pump.pump_stroke)
    assert r.intake_pressure == pytest.approx(2.0e6, rel=5e-3)  # what slips comes off
    assert r.slippage == _slippage_at(r, "laminar") > 0.0
    # The drag of a stroke of 2 m at 8 strokes/min, added to the viscous term. On the
    # upstroke the liquid in the gap passes the plunger at half the speed of the plunger,
    # which makes its stroke in half a period; over the cycle, half of that flow.
    width = 0.5 * FIT["plunger_clearance"]
    gap = math.pi * (PUMP.plunger_diameter + width) * width
    speed = 2.0 / (0.5 * MOTION.period)
    without = _slippage_at(r, "laminar", stroke_length=None, strokes_per_minute=None)
    assert r.slippage - without == pytest.approx(0.5 * gap * 0.5 * speed, rel=1e-9)

    # A plunger that does not move in its barrel drags nothing.
    def still(p: float) -> RodPumpResult:
        return _with_stroke(_result(0.0, "not_pumping"), 0.0)

    r, caught, _ = _search(monkeypatch, still, ipr, slippage_method="laminar", **FIT)
    assert r.status == "not_pumping"
    assert not caught
    assert r.slippage == _slippage_at(r, "laminar", stroke_length=None, strokes_per_minute=None)


@settings(max_examples=25, deadline=None)
@given(
    method=st.sampled_from(SLIPPAGE_METHODS),
    clearance=st.floats(0.001 * IN, 0.02 * IN),
    length=st.floats(6 * IN, 120 * IN),
    thin=st.floats(1e-4, 1.0),
    stroke=st.floats(0.0, 8.0),
    at_no_pressure=st.floats(0.0, 100.0),
    per_megapascal=st.floats(0.0, 100.0),
)
def test_rod_pump_slippage_of_any_method_is_that_of_the_pump_at_the_point(
    method: SlippageMethod,
    clearance: float,
    length: float,
    thin: float,
    stroke: float,
    at_no_pressure: float,
    per_megapascal: float,
) -> None:
    """Whatever the method and the plunger, the search ends, with the slippage of its point.

    A pump whose delivery rises with the intake pressure, in m³/d, and whose plunger
    has a stroke of its own. The stroke moves the slippage of the laminar method alone,
    by its drag.
    """
    fit = {"plunger_clearance": clearance, "plunger_length": length, "slippage_viscosity": thin}

    def point(plunger_stroke: float) -> Any:
        def pump_model(p: float) -> RodPumpResult:
            delivery = (at_no_pressure + per_megapascal * p / 1e6) * PER_DAY
            return _with_stroke(_result(delivery), plunger_stroke)

        with pytest.MonkeyPatch.context() as patch:
            r, _, _ = _search(patch, pump_model, WEAK, slippage_method=method, **fit)
        return r

    r = point(stroke)
    assert r.status in ("ok", "pumped_off")

    def slippage(**taken: float) -> float:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", CorrelationRangeWarning)  # of patterson_2007
            return float(
                plunger_slippage(
                    plunger_diameter=PUMP.plunger_diameter,
                    clearance=clearance,
                    plunger_length=length,
                    pressure_difference=r.pump.discharge_pressure - r.intake_pressure,
                    viscosity=thin,
                    method=method,
                    **taken,
                )
            )

    takes = {"strokes_per_minute": MOTION.strokes_per_minute, "stroke_length": stroke}
    assert r.slippage == slippage(**{name: takes[name] for name in TAKES[method]}) >= 0.0
    if method == "laminar":
        # The drag, as in the test above: half of the flow of the upstroke, on which the
        # liquid in the gap passes the plunger at half the speed of the plunger.
        width = 0.5 * clearance
        gap = math.pi * (PUMP.plunger_diameter + width) * width
        drag = 0.5 * gap * 0.5 * stroke / (0.5 * MOTION.period)
        assert r.slippage - slippage() == pytest.approx(drag, rel=1e-9, abs=1e-12 * r.slippage)
    else:
        # The stroke of the plunger is nothing to the other methods: the same point.
        at_rest = point(0.0)
        assert (at_rest.intake_pressure, at_rest.slippage) == (r.intake_pressure, r.slippage)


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
