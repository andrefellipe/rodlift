"""Property-based checks: marching down a well and back up recovers the starting pressure."""

from __future__ import annotations

import math
import warnings
from typing import Any, Literal

import numpy as np
import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st

import rodlift.traverse.march as march
from rodlift.exceptions import ConvergenceWarning, CorrelationRangeWarning, RodliftWarning
from rodlift.flow import CorrelationName, FlowRegime, available_correlations
from rodlift.pvt import BlackOil
from rodlift.traverse import Pipe, PipeSection, TraverseResult, pressure_traverse

REGIMES = tuple(FlowRegime)

wells = st.builds(
    Pipe.straight,
    length=st.floats(300.0, 2500.0),
    inclination=st.floats(math.radians(30.0), math.pi / 2),
    diameter=st.floats(0.05, 0.1),
)
fluids = st.builds(
    BlackOil,
    api=st.floats(20.0, 45.0),
    gas_sg=st.floats(0.6, 1.0),
    gor=st.floats(10.0, 300.0),
    water_cut=st.just(0.0) | st.floats(0.01, 0.9),  # tiny cuts tested below
)


SEGMENTS = 30


@pytest.mark.slow
@pytest.mark.parametrize("method", ["beggs_brill", "hagedorn_brown_modified", "duns_ros"])
@settings(max_examples=15, deadline=None)
@given(
    pipe=wells,
    fluid=fluids,
    rate=st.floats(20.0 / 86400, 500.0 / 86400),
    wellhead=st.floats(0.5e6, 3.0e6),
)
@example(  # hagedorn_brown_modified: critical flow in the first segment from the wellhead
    pipe=Pipe.straight(300.0, 1.0, 0.0546875),
    fluid=BlackOil(api=23.0, gas_sg=0.625, gor=243.0, water_cut=0.0),
    rate=0.005787037037037037,
    wellhead=500_000.0,
)
@example(  # duns_ros: a change of flow pattern with a holdup jump of only 0.009
    pipe=Pipe.straight(838.0, 1.05078125, 0.078125),
    fluid=BlackOil(api=20.0, gas_sg=0.921875, gor=187.0, water_cut=0.75),
    rate=6.93e-4,
    wellhead=998_751.0,
)
# The segment that holds a change of flow pattern has two solutions, and the two marches
# find one each: 627 Pa/m apart over 47 m in the first example (hagedorn_brown_modified,
# the segment at the wellhead), 204 Pa/m over 52 m in the second (duns_ros).
@example(
    pipe=Pipe.straight(1422.0, 1.5, 0.0703125),
    fluid=BlackOil(api=20.0, gas_sg=0.6875, gor=12.75, water_cut=0.640625),
    rate=500.0 / 86400,
    wellhead=1_444_802.0,
)
@example(
    pipe=Pipe.straight(1561.0, 1.1875, 0.099609375),
    fluid=BlackOil(api=37.0, gas_sg=0.71875, gor=39.25, water_cut=0.2421875),
    rate=0.0034853639980282677,
    wellhead=1_094_430.0,
)
# beggs_brill: the segment at the wellhead holds the Reynolds number of 2000 at which the
# friction factor of the method jumps. Slug flow in both marches, a holdup of 0.3324 down
# and 0.3315 up, and a friction of 843 Pa/m down (laminar) and 1,298 Pa/m up: the way up
# ends 4,535 Pa below the 500 kPa that the way down started from.
@example(
    pipe=Pipe.straight(300.0, 1.0, 0.095703125),
    fluid=BlackOil(api=21.0, gas_sg=1.0, gor=25.3125, water_cut=0.0, water_sg=1.07),
    rate=0.005787037037037036,
    wellhead=500_000.0,
)
def test_down_then_up_recovers_the_wellhead_pressure(
    method: CorrelationName, pipe: Pipe, fluid: BlackOil, rate: float, wellhead: float
) -> None:
    def march(pressure: float, start: Literal["inlet", "outlet"]) -> TraverseResult:
        return pressure_traverse(
            pipe, fluid, liquid_rate=rate, pressure=pressure, start=start, method=method,
            inlet_temperature=360.0, outlet_temperature=300.0, segments=SEGMENTS,
        )  # fmt: skip

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        warnings.simplefilter("ignore", ConvergenceWarning)  # reported in the status
        # So is a march that stops, at critical flow at the wellhead for example.
        warnings.filterwarnings("ignore", "traverse stopped", RodliftWarning)
        down = march(wellhead, "outlet")
        assume(down.status == "ok")
        # Near critical flow at the wellhead the gradient grows without bound and the
        # round trip is ill-conditioned: keep to segments that change the pressure by
        # less than half and whose gradient is not dominated by the acceleration term
        # (E_k = acceleration / total < 0.5; at E_k -> 1 the flow is critical).
        p = np.asarray(down.pressure)
        assume(bool(np.all(-np.diff(p) < 0.5 * p[1:])))  # listed from the bottom up
        acceleration = np.asarray(down.acceleration)
        total = np.asarray(down.friction) + np.asarray(down.elevation_gradient) + acceleration
        assume(bool(np.all(acceleration < 0.5 * total)))
        up = march(down.end_pressure, "inlet")
    assume(up.status == "ok")
    # Where the holdup jumps (free gas appearing at the bubble point, a change of flow
    # pattern), the segment holding the jump is resolved from opposite sides marching down
    # and up: allow the change in liquid head over one segment at each jump.
    # A change of flow pattern can also change the gradient with hardly any change in
    # holdup (friction, for example): allow that change over one segment too.
    section = pipe.sections[0]
    step = section.length / SEGMENTS
    head = 1100.0 * 9.81 * step * math.sin(section.inclination)
    jumps = np.abs(np.diff(np.asarray(down.holdup)))
    gradient = total  # down: friction + elevation + acceleration, Pa/m
    regimes = np.asarray([REGIMES.index(r) for r in down.regime])
    switches = np.abs(np.diff(gradient))[np.diff(regimes) != 0]
    # The gradient is discontinuous in the pressure at a change of flow pattern, so the
    # equation of the segment that holds one can have two solutions, one with each
    # pattern at its mean pressure; marching down finds one and marching up the other.
    # Allow the difference between the two in the segments where the marches report
    # different patterns (the arrays of both marches run from the bottom). There is at
    # most one such segment for each change of pattern along the well, and one more for a
    # change at its end.
    up_gradient = (
        np.asarray(up.friction) + np.asarray(up.elevation_gradient) + np.asarray(up.acceleration)
    )
    up_regimes = np.asarray([REGIMES.index(r) for r in up.regime])
    two_solutions = regimes != up_regimes
    assert int(np.count_nonzero(two_solutions)) <= int(np.count_nonzero(np.diff(regimes))) + 1
    # The friction factor jumps where the flow turns turbulent, with the same pattern and
    # hardly any change of holdup: that of Beggs and Brill is 64/Re up to a Reynolds number
    # of 2000 and the factor of a smooth pipe above it, 0.032 and 0.049 there. The segment
    # that holds this jump has two solutions as well. It is known by a friction gradient
    # that differs between the marches by more than a quarter with the same pattern, and
    # there is at most one for each such jump along the well, and one more for a jump at
    # its end.
    friction, up_friction = np.asarray(down.friction), np.asarray(up.friction)
    turning = ~two_solutions & (
        np.abs(friction - up_friction) > 0.25 * np.minimum(friction, up_friction)
    )
    along = np.abs(np.diff(friction)) > 0.25 * np.minimum(friction[1:], friction[:-1])
    assert int(np.count_nonzero(turning)) <= int(np.count_nonzero(along)) + 1
    tolerance = (
        1e-3 * wellhead
        + head * float(np.sum(jumps[jumps > 0.05]))
        + step * float(switches.sum())
        + step * float(np.sum(np.abs(gradient - up_gradient)[two_solutions | turning]))
    )
    assert up.end_pressure == pytest.approx(wellhead, abs=tolerance)


@pytest.mark.parametrize("method", ["hagedorn_brown", "beggs_brill", "mukherjee_brill"])
@settings(max_examples=30, deadline=None)
@given(
    length=st.floats(50.0, 1000.0),
    inclination=st.sampled_from([0.0, math.pi / 2]),
    diameter=st.floats(0.03, 0.08),
    gor=st.floats(300.0, 3000.0),
    rate=st.floats(20.0 / 86400, 400.0 / 86400),
    pressure=st.floats(0.12e6, 3.0e6),
    start=st.sampled_from(["inlet", "outlet"]),
)
def test_no_reported_segment_is_computed_at_the_kinetic_cap(
    method: CorrelationName,
    length: float,
    inclination: float,
    diameter: float,
    gor: float,
    rate: float,
    pressure: float,
    start: Literal["inlet", "outlet"],
) -> None:
    """Gas-rich streams at low pressure: a traverse never reports a capped segment.

    These methods use ``dp/dL = (elevation + friction)/(1 - E_k)``, so that
    ``E_k = acceleration/total``; at the cap (0.95) the traverse stops with status
    ``"critical_flow"`` instead of reporting the segment.
    """
    pipe = Pipe.straight(length, inclination, diameter)
    fluid = BlackOil(api=38.0, gas_sg=0.75, gor=gor, water_cut=0.0)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        r = pressure_traverse(
            pipe, fluid, liquid_rate=rate, pressure=pressure, start=start, method=method,
            inlet_temperature=320.0, outlet_temperature=300.0, segments=12,
        )  # fmt: skip
    total = np.asarray(r.friction) + np.asarray(r.elevation_gradient) + np.asarray(r.acceleration)
    assert np.all(np.asarray(r.acceleration) < 0.95 * (1.0 - 1e-12) * total)
    stopped = [w for w in caught if "critical (choked) flow" in str(w.message)]
    assert (r.status == "critical_flow") == (len(stopped) == 1)
    if r.status == "critical_flow":
        assert not r.complete
        assert len(r.pressure) < 13
        assert len(r.holdup) == len(r.pressure) - 1


@pytest.mark.parametrize("method", ["hagedorn_brown", "beggs_brill"])
@settings(max_examples=30, deadline=None)
@example(
    length=372.7002816705896, inclination=0.0, gor=2.0, rate=0.0002516119975157936,
    pressure=120000.0, start="inlet", segments=None,
)  # fmt: skip
@given(
    length=st.floats(50.0, 1000.0),
    inclination=st.sampled_from([0.0, math.pi / 6, math.pi / 2]),
    gor=st.floats(0.0, 300.0),
    rate=st.floats(20.0 / 86400, 400.0 / 86400),
    pressure=st.floats(0.12e6, 2.0e7),
    start=st.sampled_from(["inlet", "outlet"]),
    segments=st.sampled_from([None, 7]),
)
def test_arrays_run_from_the_inlet_whichever_end_the_march_starts_at(
    method: CorrelationName,
    length: float,
    inclination: float,
    gor: float,
    rate: float,
    pressure: float,
    start: Literal["inlet", "outlet"],
    segments: int | None,
) -> None:
    """The given pressure sits at the start, the end pressure at the other end.

    Also for a traverse that stops early: it holds the part of the pipe next to its start.
    """
    pipe = Pipe.straight(length, inclination, 0.062)
    fluid = BlackOil(api=32.0, gas_sg=0.75, gor=gor, water_cut=0.2)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        r = pressure_traverse(
            pipe, fluid, liquid_rate=rate, pressure=pressure, start=start, method=method,
            inlet_temperature=330.0, outlet_temperature=300.0, segments=segments,
        )  # fmt: skip
    assert r.start == start
    assert r.end == ("outlet" if start == "inlet" else "inlet")
    # Every segment has a length (the example above ended with two that had none).
    assert np.all(np.diff(r.distance) > 0.0)
    assert r.distance[-1] > r.distance[0] or len(r.distance) == 1  # stopped at its start
    assert np.all(np.diff(r.elevation) >= 0.0)
    at_start, at_end = (0, -1) if start == "inlet" else (-1, 0)
    assert r.distance[at_start] == pytest.approx(0.0 if start == "inlet" else length, abs=1e-9)
    assert r.pressure[at_start] == pressure
    assert r.last_pressure == r.pressure[at_end]
    assert r.ok == (r.status == "ok")
    # A pressure at the end of the pipe only for a traverse that reached it.
    assert (r.end_pressure == r.last_pressure) if r.complete else math.isnan(r.end_pressure)
    if r.complete:
        assert r.distance[at_end] == pytest.approx(length if start == "inlet" else 0.0, abs=1e-9)
    # Segment arrays lie between the nodes: the temperature falls toward the outlet.
    assert len(r.holdup) == len(r.regime) == len(r.iterations) == len(r.distance) - 1
    assert np.all(np.diff(r.temperature) <= 0.0)


SLOPES = (0.0, math.pi / 6, 1.2, math.pi / 2)


@settings(max_examples=40, deadline=None)
@given(
    lengths=st.lists(st.floats(20.0, 900.0), min_size=1, max_size=4),
    slopes=st.lists(st.sampled_from(SLOPES), min_size=4, max_size=4),
    gor=st.floats(0.0, 300.0),
    rate=st.floats(20.0 / 86400, 400.0 / 86400),
    pressure=st.floats(0.12e6, 2.0e7),
    start=st.sampled_from(["inlet", "outlet"]),
    method=st.sampled_from(["hagedorn_brown", "beggs_brill", "duns_ros"]),
)
@example(  # one section, from the inlet: the example of the test above
    lengths=[372.7002816705896], slopes=[0.0] * 4, gor=2.0, rate=0.0002516119975157936,
    pressure=120000.0, start="inlet", method="hagedorn_brown",
)  # fmt: skip
@example(  # three sections, from the outlet
    lengths=[745.5374406632867, 20.0, 215.0], slopes=[math.pi / 6, 1.2, 1.2, 0.0], gor=1.0,
    rate=0.001953125, pressure=4934852.0, start="outlet", method="duns_ros",
)  # fmt: skip
@example(  # two sections: the end of the one marched first was a node to 6e-14 m only
    lengths=[20.44945294037487, 236.0], slopes=[math.pi / 6, 0.0, 0.0, 0.0], gor=0.0,
    rate=0.00390625, pressure=120000.0, start="outlet", method="hagedorn_brown",
)  # fmt: skip
def test_every_step_that_a_traverse_chooses_has_a_length(
    lengths: list[float],
    slopes: list[float],
    gor: float,
    rate: float,
    pressure: float,
    start: Literal["inlet", "outlet"],
    method: CorrelationName,
) -> None:
    """The nodes move on at every step, and every end of a pipe section is one of them.

    The steps of a section were added up, and their sum can miss the length of the
    section by its rounding: what was left, 6e-14 m in the first example, was marched as
    one more step. Two segments of no length at the end of a section, in 37 of 1,500
    traverses drawn at random.
    """
    pipe = Pipe(
        tuple(
            PipeSection(length=length, inclination=slope, diameter=0.062)
            for length, slope in zip(lengths, slopes, strict=False)
        )
    )
    fluid = BlackOil(api=32.0, gas_sg=0.75, gor=gor, water_cut=0.2)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        r = pressure_traverse(
            pipe, fluid, liquid_rate=rate, pressure=pressure, start=start, method=method,
            inlet_temperature=330.0, outlet_temperature=300.0,
        )  # fmt: skip
    distance = np.asarray(r.distance)
    assert np.all(np.diff(distance) > 0.0)
    ends = [0.0]
    for length in lengths:
        ends.append(ends[-1] + length)
    # To the last bit, also where the march went on into the next section.
    assert {end for end in ends if distance[0] <= end <= distance[-1]} <= set(distance.tolist())
    assert distance[0 if start == "inlet" else -1] == ends[0 if start == "inlet" else -1]
    if r.complete:
        assert (distance[0], distance[-1]) == (ends[0], ends[-1])
        assert len(distance) >= 2 * len(lengths) + 1  # each step is solved as two halves


def test_two_traverses_of_one_well_line_up() -> None:
    """Down from the wellhead and back up from the bottom: the same nodes in the same order."""
    pipe = Pipe.vertical_well(1500.0, 0.062)
    fluid = BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3)
    kw: dict[str, Any] = {
        "liquid_rate": 100.0 / 86400.0,
        "inlet_temperature": 340.0,
        "outlet_temperature": 300.0,
        "segments": 30,
    }
    down = pressure_traverse(pipe, fluid, pressure=1.0e6, start="outlet", **kw)
    up = pressure_traverse(pipe, fluid, pressure=down.end_pressure, start="inlet", **kw)
    assert down.status == up.status == "ok"
    np.testing.assert_allclose(down.distance, up.distance, rtol=0, atol=1e-9)
    np.testing.assert_allclose(down.temperature, up.temperature, rtol=1e-12)
    np.testing.assert_allclose(down.pressure, up.pressure, rtol=1e-4)
    np.testing.assert_allclose(down.holdup, up.holdup, atol=1e-3)
    assert down.regime == up.regime
    # The bottom of the well is the first node of both, the wellhead the last.
    assert down.pressure[0] == down.end_pressure == up.pressure[0]
    assert down.pressure[-1] == 1.0e6
    assert up.end_pressure == up.pressure[-1]


def test_tiny_water_cut_does_not_overflow() -> None:
    fluid = BlackOil(api=20.0, gas_sg=1.0, gor=10.0, water_cut=1e-308)
    props = fluid.properties(1.0e6, 330.0)
    assert math.isfinite(float(props.bo))


@settings(max_examples=25, deadline=None)
@given(
    method=st.sampled_from(sorted(available_correlations())),
    depth=st.floats(800.0, 3000.0),
    diameter=st.sampled_from([0.0506, 0.062, 0.0759]),
    rate=st.floats(20.0, 500.0),
    gor=st.sampled_from([0.0, 30.0, 100.0, 300.0]),
    water_cut=st.sampled_from([0.0, 0.3, 0.8]),
    wellhead=st.floats(5.0e5, 3.0e6),
)
def test_error_estimate_of_the_step_control_bounds_the_error(
    method: CorrelationName,
    depth: float,
    diameter: float,
    rate: float,
    gor: float,
    water_cut: float,
    wellhead: float,
) -> None:
    """Any correlation, any well: the end pressure is within twice its error estimate.

    The comparison is with a run at a tolerance a hundred times smaller, whose own
    estimate is allowed for. The estimate is not a bound: in 887 random wells the error
    was above it in two, by up to 18 % (0.18 of it at the median).
    """
    kw: dict[str, Any] = {
        "liquid_rate": rate / 86400.0, "pressure": wellhead, "start": "outlet",
        "inlet_temperature": 360.0, "outlet_temperature": 300.0, "method": method,
    }  # fmt: skip
    pipe = Pipe.vertical_well(depth, diameter)
    fluid = BlackOil(api=32.0, gas_sg=0.7, gor=gor, water_cut=water_cut)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        loose = pressure_traverse(pipe, fluid, **kw)
        tight = pressure_traverse(pipe, fluid, error_tolerance=1e-6, **kw)
    assume(loose.status == tight.status == "ok")
    assert tight.pressure_error < loose.pressure_error
    difference = abs(loose.end_pressure - tight.end_pressure)
    assert difference <= 2.0 * (loose.pressure_error + tight.pressure_error)
    assert loose.pressure_error < 2.0e-3 * loose.end_pressure


@settings(max_examples=30, deadline=None)
@example(rate=17.1, gor=632.0, api=21.4, depth=400.0, pressure=1.84e6)  # #268, well A
@example(rate=29.0, gor=860.0, api=18.0, depth=420.0, pressure=1.4e6)  # above the estimates
@example(rate=30.0, gor=487.0, api=18.0, depth=600.0, pressure=1.4e6)  # above the estimates
@example(rate=12.8, gor=874.0, api=18.0, depth=300.0, pressure=1.4e6)  # leaves the jump
@example(rate=12.5, gor=860.0, api=18.0, depth=300.0, pressure=1.4e6)  # leaves the jump
@example(rate=12.847018961699295, gor=883.0, api=18.0, depth=300.0, pressure=1.4e6)
@given(
    rate=st.floats(10.0, 30.0),
    gor=st.floats(400.0, 900.0),
    api=st.floats(18.0, 30.0),
    depth=st.floats(300.0, 600.0),
    pressure=st.floats(1.4e6, 2.4e6),
)
@pytest.mark.filterwarnings("ignore::rodlift.exceptions.CorrelationRangeWarning")
@pytest.mark.filterwarnings("ignore:traverse stopped .* critical:rodlift.exceptions.RodliftWarning")
def test_a_traverse_along_a_change_of_regime_takes_long_steps_within_its_estimate(
    rate: float,
    gor: float,
    api: float,
    depth: float,
    pressure: float,
) -> None:
    """Gassy oil up 2 3/8 in. tubing, where Beggs & Brill go from segregated to intermittent flow.

    In some of these wells the pressure stays at the boundary for hundreds of metres. The
    traverse then took thousands of steps of centimetres (125,000 evaluations of the
    gradient in the well of the first example); it keeps to some thousands of evaluations,
    and its end pressure is within twice its estimate and that of a run with a tolerance a
    hundred times smaller. The estimate is not a bound: in the wells of the second and
    third examples, whose pressure nears atmospheric at the top, where the gradient
    steepens, the two end pressures differ by 1.34 and 1.52 times the sum of the two
    estimates. In the wells of the last three the pressure leaves the boundary inside a
    step; until issue 326 the traverse did not see it, and their end pressures differed by
    20.8, 6.3 and 2.2 times the sum. A well whose flow chokes before it reaches the top is
    not a case of this test.
    """
    evaluations = 0
    gradient = march._Marcher.gradient

    def counted(self: Any, *args: Any) -> Any:  # a bound method
        nonlocal evaluations
        evaluations += 1
        return gradient(self, *args)

    pipe = Pipe.vertical_well(depth, 0.0506)
    oil = BlackOil(api=api, gas_sg=0.71, gor=gor)
    kw: dict[str, Any] = {
        "liquid_rate": rate / 86400.0, "pressure": pressure, "inlet_temperature": 398.0,
        "outlet_temperature": 294.0,
    }  # fmt: skip
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(march._Marcher, "gradient", counted)
        loose = pressure_traverse(pipe, oil, **kw)  # a ConvergenceWarning is an error here
    work = evaluations
    tight = pressure_traverse(pipe, oil, error_tolerance=1e-6, **kw)
    assume("critical_flow" not in (loose.status, tight.status))
    assert loose.status == tight.status == "ok"
    assert work <= 10_000
    difference = abs(loose.end_pressure - tight.end_pressure)
    assert difference <= 2.0 * (loose.pressure_error + tight.pressure_error)
