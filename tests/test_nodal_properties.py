"""Property-based checks of the operating points: "ok" only where the two sides agree."""

from __future__ import annotations

import math
import re
import sys
import warnings
from typing import Any
from unittest import mock

import numpy as np
import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st

import rodlift.nodal
from rodlift import units
from rodlift.exceptions import ConvergenceWarning, InvalidInputError, SimulationWarning
from rodlift.inflow import FetkovichIPR, LinearIPR, VogelIPR
from rodlift.nodal import operating_point, rod_pump_operating_point
from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    Pump,
    RodPumpResult,
    RodPumpStatus,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
)

PSI = units.PSI
BPD = units.BBL / 86_400.0


@settings(max_examples=100, deadline=None)
@given(
    reservoir=st.floats(500.0, 8000.0),  # psi
    pi=st.floats(0.05, 20.0),  # bbl/d/psi
    fraction=st.floats(0.0, 0.95),  # outflow pressure at zero rate / reservoir pressure
    resistance=st.floats(0.0, 10.0),  # psi per bbl/d
)
def test_linear_curves_meet_at_the_analytical_intersection(
    reservoir: float, pi: float, fraction: float, resistance: float
) -> None:
    # p_wf = p_r - q/J against p_out = p0 + R q: q = (p_r - p0) / (1/J + R).
    ipr = LinearIPR(reservoir * PSI, pi * BPD / PSI)
    p0, r = fraction * reservoir * PSI, resistance * PSI / BPD
    q = (ipr.reservoir_pressure - p0) / (1.0 / ipr.productivity_index + r)
    result = operating_point(ipr, lambda q: p0 + r * q, tolerance=1e-9)
    assert result.status == "ok"
    assert result.rate == pytest.approx(q, rel=1e-8)
    assert result.pressure == pytest.approx(p0 + r * q, abs=1e-8 * ipr.reservoir_pressure)


def test_crossing_below_the_first_scanned_rate() -> None:
    # Inflow above outflow at q = 0; the curves cross at 62.5/6 bbl/d, below the first of
    # the 40 scanned rates (500/40 = 12.5 bbl/d).
    ipr = LinearIPR(500.0 * PSI, 1.0 * BPD / PSI)
    p0, r = 437.5 * PSI, 5.0 * PSI / BPD
    result = operating_point(ipr, lambda q: p0 + r * q)
    assert result.status == "ok"
    assert result.rate == pytest.approx(62.5 / 6.0 * BPD, rel=1e-6)


@settings(max_examples=200, deadline=None)
@given(
    reservoir=st.floats(500.0, 5000.0),
    pi=st.floats(0.1, 10.0),
    crossing=st.floats(0.0, 1.0),  # the outflow curve is above the inflow curve below this
    slope=st.floats(0.01, 10.0),  # psi per bbl/d
    points=st.integers(2, 100),
)
def test_a_well_above_its_outflow_curve_at_the_maximum_rate_produces_that_rate(
    reservoir: float, pi: float, crossing: float, slope: float, points: int
) -> None:
    """Above it from a rate up to the maximum rate: never "no_flow" (#269)."""
    ipr = LinearIPR(reservoir * PSI, pi * BPD / PSI)
    q_max, q_c, k = ipr.max_rate, crossing * ipr.max_rate, slope * PSI / BPD

    def outflow(q: float) -> float:
        return float(ipr.pressure(q)) - k * (q - q_c)

    result = operating_point(ipr, outflow, points=points)
    agreement = 100.0 * 1e-6 * ipr.reservoir_pressure
    assert result.last_rate == q_max
    if k * (q_max - q_c) > agreement:
        assert result.status == "inflow_above_outflow"
        assert math.isnan(result.rate)
    else:  # the curves meet at the maximum rate
        assert result.status == "ok"
        assert result.rate == q_max


@settings(max_examples=300, deadline=None)
@given(
    reservoir=st.floats(500.0, 8000.0),  # psi
    pi=st.floats(0.05, 20.0),  # bbl/d/psi
    fraction=st.floats(0.0, 1.2),  # outflow pressure at zero rate / reservoir pressure
    resistance=st.floats(0.0, 10.0),  # psi per bbl/d
    cutoff=st.one_of(st.none(), st.floats(0.01, 1.0)),  # outflow is NaN above this x max rate
    jump=st.one_of(st.none(), st.tuples(st.floats(0.01, 1.0), st.floats(0.0, 0.5))),
)
# A flat outflow curve at the reservoir pressure touches the inflow curve at zero rate.
@example(reservoir=500.0, pi=1.0, fraction=1.0, resistance=0.0, cutoff=None, jump=None)
def test_ok_means_the_curves_meet(
    reservoir: float,
    pi: float,
    fraction: float,
    resistance: float,
    cutoff: float | None,
    jump: tuple[float, float] | None,
) -> None:
    """Whatever the outflow curve does (stop, jump), each status says what was found."""
    ipr = LinearIPR(reservoir * PSI, pi * BPD / PSI)
    p0, r = fraction * reservoir * PSI, resistance * PSI / BPD
    q_max, p_r = ipr.max_rate, ipr.reservoir_pressure

    def outflow(q: float) -> float:
        if cutoff is not None and q > cutoff * q_max:
            return math.nan
        step = jump[1] * p_r if jump is not None and q >= jump[0] * q_max else 0.0
        return p0 + r * q + step

    tolerance = 1e-6
    result = operating_point(ipr, outflow, tolerance=tolerance)
    agreement = 100.0 * tolerance * p_r
    last = result.last_rate
    assert 0.0 <= last <= q_max
    assert result.ok == (result.status == "ok")
    # A rate and a pressure only where the well has them; the search always ended somewhere.
    found = result.status in ("ok", "no_flow")
    assert (result.rate == last) if found else math.isnan(result.rate)
    assert math.isnan(result.pressure) != found
    if result.status == "ok":
        assert abs(float(ipr.pressure(result.rate)) - outflow(result.rate)) <= agreement
        assert result.pressure == pytest.approx(float(ipr.pressure(result.rate)))
    elif result.status == "outflow_undefined":
        assert cutoff is not None
        assert last == pytest.approx(cutoff * q_max, rel=2 * tolerance)
        assert float(ipr.pressure(last)) >= outflow(last)  # defined, and below
        assert math.isnan(outflow(last * (1.0 + 2 * tolerance)))
    elif result.status == "discontinuous":
        assert jump is not None
        assert last == pytest.approx(jump[0] * q_max, rel=2 * tolerance)
        assert jump[1] * p_r > agreement
    elif result.status == "inflow_above_outflow":
        assert last == q_max
        assert outflow(q_max) < -agreement
    else:
        assert result.status == "no_flow"
        assert result.rate == 0.0
        low = 1e-6 * q_max  # outflow above inflow even at a millionth of the maximum rate
        assert outflow(low) > float(ipr.pressure(low))


EPSILON = sys.float_info.epsilon
TINY = 5e-324  # the distance between two of the smallest floats
BETWEEN = re.compile(r": the bisection ends at (\S+) and (\S+) m³/s, two rates next to each ")


@settings(max_examples=300, deadline=None)
@given(
    kind=st.sampled_from(("linear", "vogel", "fetkovich")),
    reservoir=st.floats(1.0e5, 1.0e8),  # Pa
    size=st.one_of(st.integers(-1074, 900), st.integers(-1074, -1010), st.just(-10)),
    digits=st.floats(1.0, 2.0, exclude_max=True),  # the maximum rate is digits × 2^size m³/s
    start=st.floats(0.0, 1.0),  # outflow pressure at zero rate / reservoir pressure
    rise=st.floats(0.0, 10.0),  # its rise up to the maximum rate / reservoir pressure
    points=st.integers(2, 60),
    tolerance=st.one_of(
        st.sampled_from((EPSILON, 1e-15, 1e-6, 1.0, 1e300)),
        st.floats(-15.65, 0.0).map(lambda x: 10.0**x),
    ),
)
@example("vogel", 20e6, -1054, 1.0, 0.3, 0.0, 40, 1e-6)  # ends at two floats 28 Pa apart
@example("vogel", 20e6, -1061, 1.0, 0.3, 0.0, 40, 1e-6)  # and 3.6 kPa apart: not "ok"
@example("fetkovich", 20e6, -1074, 1.0, 0.3, 0.0, 40, EPSILON)  # zero and the smallest float
@example("linear", 1.0, -1040, 1.5, 0.0, 0.0, 2, 0.5)
@example("linear", 1058660.5, -1030, 1.0, 0.0, 0.0, 2, EPSILON)  # above a zero outflow
@example("linear", 20e6, -11, 1.0, 0.3, 0.1, 40, EPSILON)
def test_a_search_of_smooth_curves_ends_within_its_bound_and_says_what_it_found(
    kind: str,
    reservoir: float,
    size: int,
    digits: float,
    start: float,
    rise: float,
    points: int,
    tolerance: float,
) -> None:
    """At any size of the rates and with any tolerance that is taken (#534).

    The search computes the outflow at no more than 75 rates beyond its scan. It is
    ``"ok"`` only where the curves agree as the tolerance asks, and it ends at two rates
    next to each other only where they are further apart than the tolerance, which it
    says.
    """
    largest = math.ldexp(digits, size)
    assume(largest > 0.0)
    ipr: LinearIPR | VogelIPR | FetkovichIPR
    if kind == "linear":
        assume(largest / reservoir > 0.0)
        ipr = LinearIPR(reservoir, largest / reservoir)
    elif kind == "vogel":
        ipr = VogelIPR(reservoir, largest)
    else:
        ipr = FetkovichIPR(reservoir, largest)
    rates: list[float] = []

    def curve(rate: float) -> float:
        return (start + rise * (rate / ipr.max_rate)) * reservoir

    def outflow(rate: float) -> float:
        rates.append(rate)
        assert len(rates) <= points + 75, "the search asks for more rates than its bound"
        return curve(rate)

    def gap(rate: float) -> float:
        return float(ipr.pressure(rate)) - curve(rate)

    found = operating_point(ipr, outflow, points=points, tolerance=tolerance)
    agreement = 100.0 * tolerance * reservoir
    assert found.status in ("ok", "no_flow", "discontinuous", "inflow_above_outflow")
    assert 0.0 <= found.last_rate <= ipr.max_rate
    assert all(0.0 <= rate <= ipr.max_rate for rate in rates)
    said = [note for note in found.diagnostics if note.category is ConvergenceWarning]
    assert list(found.diagnostics) == said
    assert len(said) <= 1
    if found.status == "ok":
        assert found.rate == found.last_rate
        assert abs(gap(found.rate)) <= agreement
    if found.status == "inflow_above_outflow":  # an outflow of next to nothing at that rate
        assert found.last_rate == ipr.max_rate
        assert gap(ipr.max_rate) > agreement
        assert not said
    if not said:
        return
    # Two floats next to each other, a distance apart that the tolerance of the rate,
    # which rounds to zero, is below: only the smallest floats are that.
    named = BETWEEN.search(said[0].message)
    assert named is not None
    below, above = (float(each) for each in named.groups())
    assert math.nextafter(below, math.inf) == above
    assert above - below == TINY
    assert tolerance * above == 0.0
    assert gap(below) >= 0.0 > gap(above)
    assert found.status in ("ok", "discontinuous")
    assert found.last_rate in (below, above)
    assert (found.status == "ok") == (max(gap(below), -gap(above)) <= agreement)


IN = units.INCH
RODS = RodString(
    (RodSection(length=600.0, diameter=0.875 * IN), RodSection(length=700.0, diameter=0.75 * IN)),
    polished_rod_diameter=1.25 * IN,
)
TUBING = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True)
PUMP = Pump(plunger_diameter=1.75 * IN, dead_space=0.5)
MOTION = SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0)
WATER = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.99)
DISCHARGE = 1.2e7
#: What the stand-in of the simulator says of a fillage that it refuses.
NO_RUN = "the tubing traverse from the wellhead stopped before the pump"


@settings(max_examples=150, deadline=None)
@given(
    reservoir=st.floats(2.0e6, 3.0e7),  # Pa
    max_rate=st.floats(5.0, 200.0),  # m³/d at zero bottomhole pressure
    base=st.floats(0.0, 100.0),  # pump delivery at zero intake pressure, m³/d
    slope=st.floats(0.0, 10.0),  # m³/d per MPa of intake pressure
    tagging_below=st.one_of(st.none(), st.floats(0.0, 1.0)),  # x reservoir pressure
    jump=st.one_of(st.none(), st.tuples(st.floats(0.0, 1.0), st.floats(0.0, 100.0))),
    locks_below=st.one_of(st.none(), st.floats(0.0, 1.0)),  # a fillage
    flows_below=st.one_of(st.none(), st.floats(0.0, 1.0)),  # a fillage
    # The lowest intake pressure, x reservoir pressure (none: the standard pressure). At
    # one within a thousandth of the reservoir pressure the supply counts as none.
    lowest=st.one_of(st.none(), st.floats(0.0, 0.999), st.floats(0.999, 0.999999)),
    refuses_below=st.one_of(st.none(), st.floats(0.0, 1.0)),  # a fillage
)
# A pump that delivers nothing balances the reservoir at its static pressure.
@example(
    reservoir=2.0e6, max_rate=5.0, base=0.0, slope=0.0, tagging_below=None, jump=None,
    locks_below=None, flows_below=None, lowest=None, refuses_below=None,
)  # fmt: skip
# The delivery jumps past the supply where the pump tags: no balance, of either pump.
@example(
    reservoir=2.0e6, max_rate=5.0, base=0.0, slope=0.0, tagging_below=1.0, jump=(0.5, 3.0),
    locks_below=None, flows_below=None, lowest=None, refuses_below=None,
)  # fmt: skip
# A pumped-off pump fills partly, to what the reservoir supplies; and one that is gas
# locked at the fillage it would need has no fillage, whether it tags or not.
@example(
    reservoir=2.0e6, max_rate=5.0, base=100.0, slope=0.0, tagging_below=None, jump=None,
    locks_below=None, flows_below=None, lowest=None, refuses_below=None,
)  # fmt: skip
@example(
    reservoir=2.0e6, max_rate=5.0, base=100.0, slope=0.0, tagging_below=None, jump=None,
    locks_below=0.5, flows_below=None, lowest=None, refuses_below=None,
)  # fmt: skip
@example(
    reservoir=2.0e6, max_rate=5.0, base=100.0, slope=0.0, tagging_below=1.0, jump=None,
    locks_below=0.5, flows_below=None, lowest=None, refuses_below=None,
)  # fmt: skip
# A pumped-off pump whose gas has made the tubing light at the fillage it would need: the
# well would flow through it, and the point has no fillage. With a tubing that is light
# only below that fillage, it has one.
@example(
    reservoir=2.0e6, max_rate=5.0, base=100.0, slope=0.0, tagging_below=None, jump=None,
    locks_below=None, flows_below=0.5, lowest=None, refuses_below=None,
)  # fmt: skip
@example(
    reservoir=2.0e6, max_rate=5.0, base=100.0, slope=0.0, tagging_below=None, jump=None,
    locks_below=None, flows_below=0.01, lowest=None, refuses_below=None,
)  # fmt: skip
# A reservoir that supplies next to nothing at the lowest intake pressure, and a pump
# that is gas locked below a fillage: no fluid goes through its valves there, where it
# delivers as little, and that is no fillage of the well, whether the pump tags or not.
@example(
    reservoir=2.0e6, max_rate=5.0, base=100.0, slope=0.0, tagging_below=None, jump=None,
    locks_below=0.5, flows_below=None, lowest=0.9999, refuses_below=None,
)  # fmt: skip
@example(
    reservoir=2.0e6, max_rate=5.0, base=100.0, slope=0.0, tagging_below=1.0, jump=None,
    locks_below=0.5, flows_below=None, lowest=0.9999, refuses_below=None,
)  # fmt: skip
# A pump that the simulator refuses below a fillage: the search goes on above it, and
# finds the fillage of the well there (0.0475, past the fillage 0.03125, refused), or,
# where the pump delivers more than the supply down to the fillages refused, none.
@example(
    reservoir=2.0e6, max_rate=5.0, base=100.0, slope=0.0, tagging_below=None, jump=None,
    locks_below=None, flows_below=None, lowest=None, refuses_below=0.04,
)  # fmt: skip
@example(
    reservoir=2.0e6, max_rate=5.0, base=100.0, slope=0.0, tagging_below=None, jump=None,
    locks_below=None, flows_below=None, lowest=None, refuses_below=0.5,
)  # fmt: skip
@example(
    reservoir=2.0e6, max_rate=5.0, base=100.0, slope=0.0, tagging_below=None, jump=None,
    locks_below=None, flows_below=None, lowest=None, refuses_below=1.0,
)  # fmt: skip
def test_rod_pump_ok_means_delivery_equals_inflow(
    reservoir: float,
    max_rate: float,
    base: float,
    slope: float,
    tagging_below: float | None,
    jump: tuple[float, float] | None,
    locks_below: float | None,
    flows_below: float | None,
    lowest: float | None,
    refuses_below: float | None,
) -> None:
    """With any pump behaviour (tagging range, jump in delivery, a fillage below which
    the pump is gas locked, one below which the well would flow through it, one below
    which the simulator refuses the pump) and any lowest intake pressure, "ok" is a
    true balance, a pumped-off pump is filled to what the reservoir supplies as a pump
    at work, and the search ends within its bound of simulations, whatever the
    simulator refuses."""
    ipr = LinearIPR(reservoir, max_rate / 86_400 / reservoir)
    minimum = units.P_STANDARD if lowest is None else max(units.P_STANDARD, lowest * reservoir)
    zeros = np.zeros(4)
    fillages: list[float] = []

    def delivery(p: float) -> float:  # liquid delivered, m³/s, rising with the intake pressure
        step = jump[1] if jump is not None and p >= jump[0] * reservoir else 0.0
        return (base + slope * p / 1e6 + step) / 86_400

    def fake(*args: Any, intake_pressure: float, fillage: float, **kwargs: Any) -> RodPumpResult:
        fillages.append(fillage)
        if refuses_below is not None and fillage < refuses_below:
            raise InvalidInputError(NO_RUN)
        tagging = tagging_below is not None and intake_pressure < tagging_below * reservoir
        # The liquid of a pump that fills partly is in proportion to its fillage, down to
        # the fillage at which it is gas locked, if it has one.
        locked = locks_below is not None and fillage < locks_below
        # A tagging pump has no delivery of its own: that of the pump with the spacing it
        # lacks goes on below the tagging limit as above it.
        delivered = 0.0 if locked else fillage * delivery(intake_pressure)
        own = math.nan if tagging else delivered
        status: RodPumpStatus = "pump_tagging" if tagging else "not_pumping" if locked else "ok"
        # The gas of a pump that fills little enough has made the tubing light.
        light = flows_below is not None and fillage < flows_below
        return RodPumpResult(
            surface_position=zeros, surface_load=zeros, pump_position=zeros, pump_load=zeros,
            depth=zeros, min_load=zeros, max_load=zeros, min_stress=zeros, max_stress=zeros,
            min_valve_spacing=-0.01 if tagging else 0.0, pump_displacement=own, liquid_rate=own,
            discharge_pressure=0.5 * intake_pressure if light else DISCHARGE,
            status=status, respaced_liquid_rate=delivered,
            respaced_effective_pump_stroke=delivered * MOTION.period / PUMP.area,
            fillage=fillage, liquid_fraction=fillage,
        )  # fmt: skip

    tolerance = 1e-3
    with (
        mock.patch.object(rodlift.nodal, "simulate", fake),
        warnings.catch_warnings(record=True) as caught,
    ):
        warnings.simplefilter("always")
        op = rod_pump_operating_point(
            ipr, RODS, TUBING, PUMP, MOTION, WATER, wellhead_pressure=1.0e6,
            pump_temperature=340.0, surface_temperature=300.0, damping_viscosity=0.01,
            tolerance=tolerance, minimum_intake_pressure=minimum,
        )  # fmt: skip
    # The first simulation, and thirty that halve an interval: of the intake pressure,
    # or of the fillage at the lowest one, and never both.
    assert len(fillages) <= 31
    searched_the_fillage = any(fillage != 1.0 for fillage in fillages)
    without_a_fillage = [
        note
        for note in caught
        if str(note.message).startswith("the search found no fillage that balances")
    ]
    assert all(note.category is ConvergenceWarning for note in without_a_fillage)
    refused = [note for note in without_a_fillage if f": {NO_RUN}. " in str(note.message)]
    not_at_work = [
        note
        for note in caught
        if str(note.message).startswith("the fillage of the pumped-off pump was not found")
    ]
    assert all(note.category is SimulationWarning for note in not_at_work)
    idle = [note for note in not_at_work if "supplies next to nothing" in str(note.message)]
    assert op.ok == (op.status == "ok")
    if op.status == "not_converged":
        assert jump is not None  # the delivery jumps past the inflow
        assert op.last_intake_pressure == pytest.approx(jump[0] * reservoir, rel=1e-6)
        point = (op.rate, op.intake_pressure, op.bottomhole_pressure)
        assert all(math.isnan(value) for value in point)
        return
    assert op.last_intake_pressure == op.intake_pressure
    supplied = float(ipr.rate(op.intake_pressure))
    delivered = op.pump.respaced_liquid_rate  # no plunger clearance given: no slippage
    assert op.rate == pytest.approx(supplied)
    assert minimum <= op.intake_pressure <= reservoir
    # The pump tags at the point returned, or it does not: the status says which.
    assert (op.status == "pump_tagging") == (op.pump.status == "pump_tagging")
    if op.status == "pump_tagging":
        assert tagging_below is not None
        assert op.intake_pressure < tagging_below * reservoir
        assert math.isnan(op.pump.liquid_rate)
    else:
        assert delivered == op.pump.liquid_rate
    negligible = 1.01 * tolerance * ipr.max_rate  # a well that does not produce
    if op.intake_pressure == minimum:
        # Pumped off: the pump could lift more than the reservoir supplies there.
        assert op.status in ("pumped_off", "pump_tagging")
        assert delivery(minimum) >= supplied
        if math.isnan(op.fillage):
            assert math.isnan(op.liquid_fraction)
            assert len(without_a_fillage) + len(not_at_work) == 1
            if refused:
                # No fillage at which the pump delivers the supply among those that the
                # simulator accepts: the pump of the point is the one at the lowest of
                # them, where it delivers more, and the search says so once.
                assert refuses_below is not None
                assert len(fillages) == 31
                assert 0.0 <= op.pump.fillage - refuses_below <= 1e-9
                assert op.pump.fillage == min(f for f in fillages if f >= refuses_below)
                assert delivered > supplied
                return
            if without_a_fillage:
                # No fillage at which the pump delivers the supply: it jumps past it
                # where the pump locks, and the search says so once.
                assert locks_below is not None
                assert len(fillages) == 31
                assert op.pump.fillage == pytest.approx(locks_below, abs=2e-9)
                return
            if idle:
                # The reservoir supplies next to nothing, and so does a pump through
                # whose valves no fluid goes: at any fillage below the one at which it
                # locks, none of which is the fillage of the well.
                assert locks_below is not None
                assert op.pump.fillage == fillages[-1] < locks_below
                assert op.pump.respaced_effective_pump_stroke == delivered == 0.0
                assert supplied <= negligible
                return
            # The pump delivers the supply at a fillage at which the well would flow
            # through it: that is not the fillage of a pump, and the search says so once.
            # Its gas has made the tubing that light, or the lowest intake pressure is
            # not below the discharge pressure of any pump.
            assert op.pump.fillage == fillages[-1]
            assert minimum >= DISCHARGE or (
                flows_below is not None and op.pump.fillage < flows_below
            )
            assert op.pump.discharge_pressure <= op.intake_pressure
            assert op.pump.respaced_effective_pump_stroke > 0.0
            assert (
                abs(delivered - supplied) <= 1.01 * tolerance * max(delivered, supplied)
                or max(delivered, supplied) <= negligible
            )
            return
        # The pump is filled to what the reservoir supplies, and it is a pump at work:
        # fluid goes through its valves, against a pressure above that of its intake.
        # (The pump that fills is the pump of the point where it delivers the supply,
        # as it is for the search of the intake pressure, whatever it pumps against.)
        assert not without_a_fillage
        assert not not_at_work
        assert 0.0 < op.fillage <= 1.0
        assert op.fillage == op.liquid_fraction == op.pump.fillage == fillages[-1]
        assert op.pump.respaced_effective_pump_stroke > 0.0
        assert op.pump.discharge_pressure > op.intake_pressure or (
            op.fillage == 1.0 and minimum >= DISCHARGE
        )
        assert (
            abs(delivered - supplied) <= 1.01 * tolerance * max(delivered, supplied)
            or max(delivered, supplied) <= negligible
        )
        return
    # Above the lowest pressure no fillage is tried: the pump fills.
    assert not searched_the_fillage
    assert not without_a_fillage
    assert not not_at_work
    assert op.fillage == op.liquid_fraction == 1.0
    # A balance, of the pump as it is or of the pump with the spacing it lacks.
    assert op.status in ("ok", "flowing", "pump_tagging")
    assert (
        abs(delivered - supplied) <= 1.01 * tolerance * max(delivered, supplied)
        or max(delivered, supplied) <= negligible
    )
    if op.status != "pump_tagging":
        assert (op.status == "flowing") == (op.intake_pressure >= DISCHARGE)
