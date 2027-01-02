"""The lowest pressure of a traverse: one standard atmosphere, or a start that is lower (#302)."""

from __future__ import annotations

import dataclasses
import math
import warnings
from types import SimpleNamespace
from typing import Any, Literal

import numpy as np
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

import rodlift.traverse.march as march
from rodlift import units as u
from rodlift.exceptions import ConvergenceWarning
from rodlift.flow import CorrelationName, available_correlations
from rodlift.nodal import tubing_outflow
from rodlift.pvt import BlackOil
from rodlift.traverse import Pipe, PipeSection, TraverseResult, pressure_traverse

OIL = BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3)
WELL = Pipe.vertical_well(depth=1000.0, diameter=0.062)
DESCENT = Pipe.straight(500.0, -math.pi / 2, 0.062)
LEVEL = Pipe.straight(1000.0, 0.0, 0.062)
BELOW_START = r"below that of the start of the traverse, {} Pa, which is below one standard"


def _run(pipe: Pipe, fluid: BlackOil = OIL, **kw: Any) -> tuple[TraverseResult, list[str]]:
    """The traverse, and what it said of a stop."""
    args: dict[str, Any] = {
        "liquid_rate": 50.0 / 86400.0,
        "inlet_temperature": 300.0,
        "outlet_temperature": 300.0,
        **kw,
    }
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = pressure_traverse(pipe, fluid, **args)
    return result, [str(w.message) for w in caught if "traverse stopped" in str(w.message)]


# --------------------------------------------------------------------------- #
# No pressure of a result is below the limit


def test_the_case_of_the_issue_does_not_end_below_one_atmosphere() -> None:
    """2,607 m³/d in a tubing of 50.6 mm, which cannot carry it.

    The smallest step ran out of iterations, and the trial that came next, which nothing
    had evaluated, became the last node: 38,591 Pa, 14 µm after one at 345,456 Pa. That was
    with Dukler's holdup chart as it was read until 1.1. As it is read now (#530) the march
    stops 0.45 m earlier and meets no segment of that kind: the tests below hold those.
    """
    r, said = _run(
        Pipe.vertical_well(depth=2869.16, diameter=0.0506),
        BlackOil(
            api=33.97345274853885,
            gas_sg=0.6600574062522456,
            gor=6.060788387348495,
            water_cut=0.15023041805333448,
        ),
        liquid_rate=0.03017146715941403,
        pressure=2085135.8518438214,
        start="inlet",
        inlet_temperature=397.0071784653649,
        outlet_temperature=289.5360964534947,
        method="dukler",
        temperature_model="shiu_beggs",
    )
    assert r.status == "below_atmospheric"
    assert len(said) == 1
    assert "the pressure would fall below atmospheric" in said[0]
    assert r.distance[-1] == pytest.approx(31.58, abs=0.01)
    assert r.last_pressure == pytest.approx(333_889.0, rel=0.01)
    assert np.min(r.pressure) >= u.P_STANDARD


@pytest.mark.parametrize("max_iterations", [1, 2, 3, 5])
@pytest.mark.parametrize("segments", [None, 2, 10])
def test_few_iterations_do_not_end_below_one_atmosphere(
    max_iterations: int, segments: int | None
) -> None:
    few: dict[str, Any] = {"max_iterations": max_iterations, "segments": segments}
    # A well that cannot lift its fluid, and against the flow down to the inlet of a line.
    up, _ = _run(WELL, start="inlet", pressure=2.0e6, **few)
    down, _ = _run(
        Pipe.straight(3000.0, -math.pi / 6, 0.1), start="outlet", pressure=1.5e6,
        liquid_rate=300.0 / 86400.0, method="hagedorn_brown_modified", **few,
    )  # fmt: skip
    for r in (up, down):
        assert r.status == "below_atmospheric"
        assert np.min(r.pressure) >= u.P_STANDARD


@settings(max_examples=60, deadline=None)
@given(
    method=st.sampled_from(available_correlations()),
    length=st.floats(200.0, 4000.0),
    inclination=st.floats(-math.pi / 2, math.pi / 2),
    diameter=st.floats(0.04, 0.12),
    fluid=st.builds(
        BlackOil,
        api=st.floats(15.0, 45.0),
        gas_sg=st.floats(0.6, 1.0),
        gor=st.just(0.0) | st.floats(1.0, 400.0),
        water_cut=st.just(0.0) | st.floats(0.01, 0.95),
    ),
    rate=st.floats(5.0 / 86400.0, 5000.0 / 86400.0),
    pressure=st.floats(5.0e4, 3.0e6),
    start=st.sampled_from(["inlet", "outlet"]),
    segments=st.none() | st.integers(1, 40),
    max_iterations=st.sampled_from([1, 2, 3, 5, 20, 200]),
)
@example(  # on the code before #302: a last pressure of −5.8 MPa
    method="dukler_minami",
    length=888.0,
    inclination=math.pi / 2,
    diameter=0.05,
    fluid=BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3),
    rate=4000.0 / 86400.0,
    pressure=2.4e6,
    start="inlet",
    segments=19,
    max_iterations=3,
)
def test_no_pressure_of_a_result_is_below_the_limit(
    method: CorrelationName,
    length: float,
    inclination: float,
    diameter: float,
    fluid: BlackOil,
    rate: float,
    pressure: float,
    start: Literal["inlet", "outlet"],
    segments: int | None,
    max_iterations: int,
) -> None:
    r, said = _run(
        Pipe.straight(length, inclination, diameter),
        fluid,
        method=method,
        liquid_rate=rate,
        pressure=pressure,
        start=start,
        segments=segments,
        max_iterations=max_iterations,
        inlet_temperature=340.0,
    )
    assert np.min(r.pressure) >= min(u.P_STANDARD, pressure)
    assert bool(said) == (r.status not in ("ok", "not_converged"))


# --------------------------------------------------------------------------- #
# A start below one atmosphere

STARTS = (85.0e3, 95.0e3, 100.0e3, 101_325.0, 101.4e3)


@pytest.mark.parametrize(
    ("pipe", "start", "method"),
    [
        (WELL, "outlet", "beggs_brill"),
        (WELL, "outlet", "aziz_govier_fogarasi"),
        (LEVEL, "outlet", "beggs_brill"),
        # Made for wells: in a descent the pressure rises from the inlet with it.
        (DESCENT, "inlet", "hagedorn_brown_modified"),
    ],
    ids=["well", "well, default of wells", "level line", "descent"],
)
def test_a_start_below_one_atmosphere_is_marched_where_the_pressure_rises(
    pipe: Pipe, start: Literal["inlet", "outlet"], method: CorrelationName
) -> None:
    """Whether it was depended on the size of the first step: 85 kPa stopped, 100 did not."""
    ends = []
    for pressure in STARTS:
        for segments in (20, None):
            r, said = _run(pipe, start=start, method=method, pressure=pressure, segments=segments)
            assert r.status in ("ok", "not_converged")  # the second: a jump in a segment
            assert said == []
            assert np.min(r.pressure) == pressure
        ends.append(r.end_pressure)  # with the steps that the traverse chose
    assert ends == sorted(ends)
    # No step at one atmosphere: the end moves by as much for each Pa below it as above.
    below = (ends[2] - ends[1]) / (STARTS[2] - STARTS[1])
    across = (ends[4] - ends[2]) / (STARTS[4] - STARTS[2])
    assert across == pytest.approx(below, rel=0.5)


def test_a_start_below_one_atmosphere_stops_where_the_pressure_falls() -> None:
    for pipe, start in ((WELL, "inlet"), (DESCENT, "inlet")):
        for segments in (None, 20):
            r, said = _run(pipe, start=start, pressure=85.0e3, segments=segments)
            assert r.status == "below_atmospheric"
            assert r.pressure.tolist() == [85.0e3]
            assert len(said) == 1
            assert BELOW_START.format("85000") in said[0]
    # From one atmosphere and above, the message is that of one atmosphere.
    for pressure in (101_325.0, 101.4e3):
        r, said = _run(DESCENT, start="inlet", pressure=pressure)
        assert r.status == "below_atmospheric"
        assert len(said) == 1
        assert "the pressure would fall below atmospheric; the result ends" in said[0]


def test_a_start_below_one_atmosphere_is_the_limit_of_the_whole_pipe() -> None:
    """Down 100 m and up 300 m: the pressure rises to 0.94 MPa and falls back to the start."""
    pipe = Pipe(
        (
            PipeSection(length=100.0, inclination=-math.pi / 2, diameter=0.062),
            PipeSection(length=300.0, inclination=math.pi / 2, diameter=0.062),
        )
    )
    dead = BlackOil(api=30.0, gas_sg=0.7, gor=0.0)
    r, said = _run(pipe, dead, start="inlet", pressure=90.0e3)
    assert r.status == "below_atmospheric"
    assert BELOW_START.format("90000") in said[0]
    assert np.max(r.pressure) > 0.9e6
    assert r.last_pressure == pytest.approx(90.0e3, rel=1e-4)
    assert np.min(r.pressure) >= 90.0e3
    assert r.distance[-1] == pytest.approx(200.0, rel=0.02)


def test_the_outflow_of_a_well_from_a_wellhead_below_one_atmosphere() -> None:
    """A wellhead 1,500 m above sea level, open to the air at 85 kPa."""

    def outflow(wellhead_pressure: float) -> float:
        curve = tubing_outflow(
            WELL,
            OIL,
            wellhead_pressure=wellhead_pressure,
            bottomhole_temperature=330.0,
            surface_temperature=300.0,
        )
        return curve(50.0 / 86400.0)

    assert 4.0e6 < outflow(85.0e3) < outflow(101_325.0) < 5.0e6


# --------------------------------------------------------------------------- #
# The end of the iterations of a segment, with a gradient of one's own

SECTION = PipeSection(length=100.0, inclination=math.pi / 2, diameter=0.06)
START, FLOOR = 301_325.0, 101_325.0  # 0.2 MPa between them


def _solve(
    monkeypatch: pytest.MonkeyPatch,
    asked: Any,
    *,
    with_flow: bool,
    dp: float,
    max_iterations: int = 1,
    critical: bool = False,
    floor: float = FLOOR,
) -> tuple[Any, list[float]]:
    """Solve a segment whose trial end pressure ``p`` asks for the change ``asked(p)``, Pa.

    Returns the solution and the end pressures of the trials.
    """
    trials: list[float] = []

    def gradient(
        marcher: Any, p0: float, p1: float, t0: float, t1: float, sec: Any, dl: float
    ) -> Any:
        trials.append(p1)
        return SimpleNamespace(total=asked(p1) / dl, critical_flow=critical), object()

    monkeypatch.setattr(march._Marcher, "gradient", gradient)
    parts: dict[str, Any] = dict.fromkeys(
        ("fluid", "rates", "correlation", "liquid_viscosity_method", "liquid_density_method")
    )
    marcher = march._Marcher(
        **parts,
        with_flow=with_flow,
        pipe_length=100.0,
        flanigan_rise=0.0,
        tolerance=1e-6,
        max_iterations=max_iterations,
        floor=floor,
    )
    return marcher.solve(START, 300.0, 300.0, SECTION, 100.0, dp), trials


# With the flow a fall of the pressure is positive, and against it negative.
DIRECTIONS = pytest.mark.parametrize(("with_flow", "sign"), [(True, 1.0), (False, -1.0)])


@DIRECTIONS
def test_the_last_estimate_above_the_limit_is_returned(
    monkeypatch: pytest.MonkeyPatch, with_flow: bool, sign: float
) -> None:
    solution, trials = _solve(
        monkeypatch, lambda p: sign * 1.5e5, with_flow=with_flow, dp=sign * 1.0e5
    )
    assert trials == [START - 1.0e5]
    assert solution.status == "not_converged"
    assert solution.p_end == START - 1.5e5
    assert solution.dp == sign * 1.5e5
    assert solution.residual == pytest.approx(0.5e5)


@DIRECTIONS
def test_an_estimate_below_the_limit_is_held_at_it(
    monkeypatch: pytest.MonkeyPatch, with_flow: bool, sign: float
) -> None:
    """The trial at the limit asks for less than the limit allows: a solution is above it."""

    def asked(p: float) -> float:
        return sign * (5.0e5 if p > 1.5e5 else 0.5e5)

    solution, trials = _solve(monkeypatch, asked, with_flow=with_flow, dp=sign * 1.0e5)
    held = START - (START - FLOOR) * (1.0 - 1e-6)
    assert trials == [START - 1.0e5, pytest.approx(held, rel=1e-12)]
    assert solution.status == "not_converged"
    assert solution.p_end == trials[-1] >= FLOOR
    assert solution.dp == pytest.approx(sign * 2.0e5, rel=1e-5)
    # What is left is that of the trial returned, with the gradient of that trial.
    assert solution.residual == pytest.approx(1.5e5, rel=1e-5)
    assert solution.gradient.total * 100.0 == pytest.approx(sign * 0.5e5)


@DIRECTIONS
def test_no_solution_where_the_trial_at_the_limit_asks_for_less_too(
    monkeypatch: pytest.MonkeyPatch, with_flow: bool, sign: float
) -> None:
    solution, trials = _solve(
        monkeypatch, lambda p: sign * 5.0e5, with_flow=with_flow, dp=sign * 1.0e5
    )
    assert solution is None
    assert len(trials) == 2
    assert min(trials) >= FLOOR


def test_a_flagged_trial_is_returned_for_the_traverse_to_stop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    solution, trials = _solve(monkeypatch, lambda p: 5.0e5, with_flow=True, dp=1.0e5, critical=True)
    assert solution.gradient.critical_flow
    assert trials == [START - 1.0e5]


@DIRECTIONS
def test_a_segment_from_the_limit_itself(
    monkeypatch: pytest.MonkeyPatch, with_flow: bool, sign: float
) -> None:
    """A start below one atmosphere is its own limit: up from it there is a solution."""
    for guess in (sign * 1.0e4, 0.0):  # a fall, held at the limit, and no change
        rises, trials = _solve(
            monkeypatch, lambda p: -sign * 1.0e5, with_flow=with_flow, dp=guess,
            max_iterations=20, floor=START,
        )  # fmt: skip
        assert trials[0] == START
        assert rises.status == "ok"
        assert rises.p_end == pytest.approx(START + 1.0e5)
    falls, trials = _solve(
        monkeypatch, lambda p: sign * 1.0e5, with_flow=with_flow, dp=-sign * 1.0e4,
        max_iterations=20, floor=START,
    )  # fmt: skip
    assert falls is None
    assert min(trials) == START


def test_the_limit_of_iterations_is_reported_where_the_pressure_is_held_at_the_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A traverse of one segment that ends at the limit says that it did not converge."""
    real = march._Marcher.gradient

    def gradient(
        marcher: Any, p0: float, p1: float, t0: float, t1: float, sec: Any, dl: float
    ) -> Any:
        result, state = real(marcher, p0, p1, t0, t1, sec, dl)
        fall = 5.0e5 if p1 > 1.5e5 else 0.5e5
        return (
            dataclasses.replace(result, friction=fall / dl, elevation=0.0, acceleration=0.0),
            state,
        )

    monkeypatch.setattr(march._Marcher, "gradient", gradient)
    # 20 m: the first guess of a traverse, 4.5 kPa/m, is then above the limit.
    with pytest.warns(ConvergenceWarning, match="did not converge in 1 iterations"):
        r = pressure_traverse(
            Pipe.straight(20.0, 0.0, 0.062), OIL, liquid_rate=50.0 / 86400.0, pressure=START,
            start="inlet", inlet_temperature=300.0, outlet_temperature=300.0, segments=1,
            max_iterations=1,
        )  # fmt: skip
    assert r.status == "not_converged"
    assert r.end_pressure == pytest.approx(FLOOR, abs=1.0)
    assert r.end_pressure >= FLOOR
