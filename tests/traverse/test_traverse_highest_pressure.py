"""The highest pressure of a traverse, and what it says of the units of its inputs (#301)."""

from __future__ import annotations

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
from rodlift.exceptions import (
    CorrelationDomainError,
    Diagnostic,
    InvalidInputError,
    RodliftWarning,
    UnitsWarning,
)
from rodlift.flow import CorrelationName, available_correlations
from rodlift.inflow import LinearIPR
from rodlift.nodal import operating_point, tubing_outflow
from rodlift.pvt import BlackOil
from rodlift.traverse import Pipe, PipeSection, Rates, TraverseResult, pressure_traverse

DAY = 86400.0
GPA = 1.0e9
OIL = BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3)
WELL = Pipe.vertical_well(depth=2000.0, diameter=0.062)


def _run(
    pipe: Pipe = WELL, fluid: BlackOil = OIL, **kw: Any
) -> tuple[TraverseResult, list[Diagnostic]]:
    """The traverse that Getting started showed in 0.7, and every warning that it gave."""
    args: dict[str, Any] = {
        "liquid_rate": 300.0 / DAY,
        "pressure": 1.5e6,
        "start": "outlet",
        **kw,
    }
    if "temperature_profile" not in args:
        args = {"inlet_temperature": 353.15, "outlet_temperature": 303.15, **args}
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = pressure_traverse(pipe, fluid, **args)
    return result, [Diagnostic(w.category, str(w.message)) for w in caught]


def _units(said: list[Diagnostic]) -> list[str]:
    return [d.message for d in said if d.category is UnitsWarning]


# --------------------------------------------------------------------------- #
# The two calls of the issue


@pytest.mark.parametrize(
    "method", ["hagedorn_brown_modified", "beggs_brill", "aziz_govier_fogarasi"]
)
def test_a_rate_in_m3_per_day_is_named(method: CorrelationName) -> None:
    """300 m³/d given as 300 m³/s: 39 warnings, of trial pressures up to 2e15 Pa and of NumPy."""
    r, said = _run(liquid_rate=300.0, method=method, temperature_model="shiu_beggs")
    assert r.status in ("out_of_correlation_domain", "critical_flow")
    assert all(issubclass(d.category, RodliftWarning) for d in said)
    assert said[0].category is UnitsWarning
    assert said[0].message == (
        "liquid_rate = 300 m³/s is a liquid velocity of 9.94e+04 m/s in the widest section of "
        "the pipe (0.00302 m²); rodlift expects rates in m³/s (did you pass m³/d or bbl/d?)"
    )
    assert len(_units(said)) == 1
    assert len(said) <= 7


def test_a_search_down_to_a_rate_near_zero_is_silent() -> None:
    """Its trials reached 3e17 Pa, with 108 warnings of NumPy for a call that is valid."""
    outflow = tubing_outflow(
        Pipe.vertical_well(depth=3700.0, diameter=0.0759),
        BlackOil(api=32.6, gas_sg=0.87, gor=5.3, water_cut=0.74),
        wellhead_pressure=4.4e5,
        bottomhole_temperature=385.0,
        surface_temperature=296.0,
        method="fancher_brown",
    )
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        point = operating_point(LinearIPR(30e6, 2.5e-12), outflow)
    assert point.status == "no_flow"


# --------------------------------------------------------------------------- #
# No state beyond the limits is evaluated


@settings(max_examples=60, deadline=None)
@given(
    method=st.sampled_from(available_correlations()),
    length=st.floats(200.0, 4000.0),
    inclination=st.floats(-math.pi / 2, math.pi / 2),
    diameter=st.floats(0.02, 0.2),
    fluid=st.builds(
        BlackOil,
        api=st.floats(15.0, 45.0),
        gas_sg=st.floats(0.6, 1.0),
        gor=st.just(0.0) | st.floats(1.0, 400.0),
        water_cut=st.just(0.0) | st.floats(0.01, 0.95),
    ),
    rate=st.floats(-9.0, 1.0).map(lambda exponent: float(10.0**exponent)),
    pressure=st.floats(6.0e4, 1.0e8),
    start=st.sampled_from(["inlet", "outlet"]),
    segments=st.none() | st.integers(1, 40),
    max_iterations=st.sampled_from([1, 3, 200]),
)
@example(
    method="hagedorn_brown_modified",
    length=2000.0,
    inclination=math.pi / 2,
    diameter=0.062,
    fluid=OIL,
    rate=10.0,
    pressure=1.5e6,
    start="outlet",
    segments=None,
    max_iterations=200,
)
def test_no_state_beyond_the_limits_is_evaluated(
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
    asked: list[float] = []
    real = march._Marcher.properties

    def properties(marcher: Any, p: float, t: float) -> Any:
        asked.append(p)
        return real(marcher, p, t)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(march._Marcher, "properties", properties)
        r, said = _run(
            Pipe.straight(length, inclination, diameter),
            fluid,
            method=method,
            liquid_rate=rate,
            pressure=pressure,
            start=start,
            segments=segments,
            max_iterations=max_iterations,
        )
    assert min(asked) >= min(u.P_STANDARD, pressure)
    assert max(asked) <= GPA
    assert np.max(r.pressure) <= GPA
    assert all(issubclass(d.category, RodliftWarning) for d in said)
    fast = rate / (math.pi * diameter**2 / 4.0) >= 100.0
    assert len(_units(said)) == int(fast)


# --------------------------------------------------------------------------- #
# The units of what was given


def test_the_rate_is_judged_in_the_widest_section() -> None:
    def said(pipe: Pipe, **kw: Any) -> list[str]:
        return _units(_run(pipe, segments=4, **kw)[1])

    area = WELL.sections[0].area
    assert said(WELL, liquid_rate=99.9 * area) == []
    assert len(said(WELL, liquid_rate=100.1 * area)) == 1
    # A restriction in which the liquid is fast is not a rate in other units.
    tight = PipeSection(length=1.0, inclination=math.pi / 2, diameter=0.004)
    restricted = Pipe((*WELL.sections, tight))
    assert 300.0 / DAY / tight.area > 200.0
    assert said(restricted) == []
    # The flow area of an annulus, not that of the pipe around it.
    annulus = Pipe(
        (PipeSection(length=500.0, inclination=1.5, diameter=0.062, inner_string_diameter=0.06),)
    )
    assert annulus.sections[0].area < 0.1 * area
    assert len(said(annulus, liquid_rate=20.0 * area)) == 1


def test_rates_of_two_streams_are_named_as_they_were_given() -> None:
    _, said = _run(liquid_rate=None, rates=Rates(oil=210.0, water=90.0))
    messages = _units(said)
    assert len(messages) == 1
    assert messages[0].startswith("oil + water of rates = 300 m³/s is a liquid velocity")


def test_the_states_of_a_traverse_say_nothing_of_their_units() -> None:
    """A start at 3 kPa is reported once, under its name, and not for each state near it."""
    pipe = Pipe.straight(1000.0, 0.0, 0.1)
    r, said = _run(pipe, pressure=3.0e3, liquid_rate=0.1 / DAY, outlet_temperature=353.15)
    assert 3.0e3 < np.sort(r.pressure)[1] < 5.0e3
    assert len(_units(said)) == 1
    assert _units(said)[0].startswith("pressure = 3000 Pa is outside")
    _, said = _run(inlet_temperature=80.0, outlet_temperature=30.0)
    assert [m.split(" = ")[0] for m in _units(said)] == ["inlet_temperature", "outlet_temperature"]


@pytest.mark.parametrize("wrong", [80.0, 710.0])  # the first stops the traverse there
def test_a_profile_that_leaves_the_range_between_its_ends_is_reported_once(wrong: float) -> None:
    _, said = _run(temperature_profile=lambda s: 350.0 - 0.02 * s)
    assert _units(said) == []
    r, said = _run(
        temperature_profile=lambda s: wrong + 1e-3 * s if 800.0 < s < 1200.0 else 330.0,
        segments=20,
    )
    assert r.complete == (wrong > 300.0)
    assert len(_units(said)) == 1
    # From the outlet in steps of 100 m, 1,100 m is the first place in the gap.
    assert _units(said)[0].startswith(
        f"temperature_profile at 1100 m from the inlet = {wrong + 1.1:.4g} K is outside"
    )


def test_a_profile_whose_ends_look_wrong_is_reported_at_the_ends_alone() -> None:
    _, said = _run(temperature_profile=lambda s: 80.0 - 0.02 * s, segments=20)
    assert [m.split(" = ")[0] for m in _units(said)] == [
        "temperature_profile at the inlet",
        "temperature_profile at the outlet",
    ]


# --------------------------------------------------------------------------- #
# The solver at the two limits, with a gradient of one's own

SECTION = PipeSection(length=100.0, inclination=math.pi / 2, diameter=0.06)
START, CEILING = 8.0e8, GPA  # 0.2 GPa between them

# A rise of the pressure is negative with the flow, and positive against it.
DIRECTIONS = pytest.mark.parametrize(("with_flow", "sign"), [(True, -1.0), (False, 1.0)])


def _solve(
    monkeypatch: pytest.MonkeyPatch,
    asked: Any,
    *,
    with_flow: bool,
    dp: float,
    max_iterations: int = 20,
    critical: Any = lambda p: False,
) -> tuple[Any, list[float]]:
    """Solve a segment whose trial end pressure ``p`` asks for the change ``asked(p)``, Pa."""
    trials: list[float] = []

    def gradient(
        marcher: Any, p0: float, p1: float, t0: float, t1: float, sec: Any, dl: float
    ) -> Any:
        trials.append(p1)
        return SimpleNamespace(total=asked(p1) / dl, critical_flow=critical(p1)), object()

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
    )
    return marcher.solve(START, 300.0, 300.0, SECTION, 100.0, dp), trials


@DIRECTIONS
@pytest.mark.parametrize("max_iterations", [1, 2, 20])
def test_a_segment_that_asks_for_more_than_the_ceiling_has_no_solution(
    monkeypatch: pytest.MonkeyPatch, with_flow: bool, sign: float, max_iterations: int
) -> None:
    trials: list[float] = []

    def asked(p: float) -> float:
        trials.append(p)
        return sign * 5.0e12

    with pytest.raises(CorrelationDomainError, match=r"would rise above 1e\+09 Pa"):
        _solve(
            monkeypatch, asked, with_flow=with_flow, dp=sign * 1.0e6, max_iterations=max_iterations
        )
    assert trials[0] == START + 1.0e6
    assert CEILING - 1.0e3 < max(trials) < CEILING
    assert len(trials) == min(max_iterations + 1, 3)


@DIRECTIONS
def test_a_trial_held_at_the_ceiling_can_lead_to_a_solution(
    monkeypatch: pytest.MonkeyPatch, with_flow: bool, sign: float
) -> None:
    """The segment asks for a rise that the first trial overstates."""
    solution, trials = _solve(
        monkeypatch,
        lambda p: sign * (5.0e12 if p < START + 2.0e6 else 5.0e7),
        with_flow=with_flow,
        dp=sign * 1.0e6,
    )
    assert solution.status == "ok"
    assert solution.p_end == pytest.approx(START + 5.0e7)
    assert max(trials) < CEILING


@DIRECTIONS
def test_the_estimate_of_a_segment_out_of_iterations_is_held_at_the_ceiling(
    monkeypatch: pytest.MonkeyPatch, with_flow: bool, sign: float
) -> None:
    solution, trials = _solve(
        monkeypatch,
        lambda p: sign * (5.0e12 if p < START + 2.0e6 else 5.0e7),
        with_flow=with_flow,
        dp=sign * 1.0e6,
        max_iterations=1,
    )
    assert solution.status == "not_converged"
    assert solution.p_end == trials[-1]
    assert CEILING - 1.0e3 < solution.p_end < CEILING
    assert solution.residual == pytest.approx(1.5e8, rel=1e-4)


@DIRECTIONS
def test_a_flagged_trial_that_asks_for_more_than_the_ceiling_is_returned(
    monkeypatch: pytest.MonkeyPatch, with_flow: bool, sign: float
) -> None:
    """The capped gradient of critical flow is no reason to try the fluid at 1 GPa."""
    solution, trials = _solve(
        monkeypatch,
        lambda p: sign * (5.0e12 if p < START + 2.0e6 else 5.0e7),
        with_flow=with_flow,
        dp=sign * 1.0e6,
        critical=lambda p: p < START + 2.0e6,
    )
    assert solution.gradient.critical_flow
    assert solution.p_end == START + 1.0e6
    assert trials == [START + 1.0e6]


def test_a_flagged_trial_is_returned_where_the_next_one_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Below the ceiling, where the fluid model can have no value either."""

    def asked(p: float) -> float:
        if p > START + 2.0e6:
            msg = "no properties there"
            raise InvalidInputError(msg)
        return 1.0e8

    solution, _ = _solve(
        monkeypatch, asked, with_flow=False, dp=1.0e6, critical=lambda p: p < START + 2.0e6
    )
    assert solution.gradient.critical_flow
    assert solution.p_end == START + 1.0e6
    with pytest.raises(InvalidInputError, match="no properties there"):
        _solve(monkeypatch, asked, with_flow=False, dp=1.0e6)


def test_a_flagged_trial_that_asks_for_less_than_the_floor_is_not_the_last(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With the flow the pressure at the floor can have a solution above it."""
    solution, trials = _solve(
        monkeypatch,
        lambda p: 5.0e12 if p > START - 2.0e6 else 5.0e7,
        with_flow=True,
        dp=1.0e6,
        critical=lambda p: p > START - 2.0e6,
    )
    assert solution.status == "ok"
    assert solution.p_end == pytest.approx(START - 5.0e7)
    assert u.P_STANDARD < trials[1] < u.P_STANDARD + 1.0e3


def test_a_start_above_the_highest_pressure_is_its_own_limit() -> None:
    """1.2 GPa, reported as a pressure in other units, marched to where it falls."""
    r, said = _run(
        Pipe.vertical_well(depth=100.0, diameter=0.1),
        BlackOil(api=20.0, gas_sg=0.7, gor=0.0),
        pressure=1.2e9,
        start="inlet",
        inlet_temperature=690.0,
        outlet_temperature=690.0,
    )
    assert r.status == "ok"
    assert GPA < r.end_pressure < 1.2e9
    assert [m.split(" = ")[0] for m in _units(said)] == ["pressure"]


def test_a_traverse_stops_at_the_highest_pressure() -> None:
    """A dead oil near 700 K, at which the z-factor has a value up to 1 GPa."""
    r, said = _run(
        Pipe.vertical_well(depth=3000.0, diameter=0.02),
        BlackOil(api=20.0, gas_sg=0.7, gor=0.0),
        liquid_rate=0.02,
        pressure=5.0e8,
        inlet_temperature=690.0,
        outlet_temperature=690.0,
    )
    assert r.status == "out_of_correlation_domain"
    assert "the pressure would rise above 1e+09 Pa" in said[-1].message
    assert r.last_pressure == pytest.approx(GPA, rel=1e-3)
    assert np.max(r.pressure) <= GPA


# --------------------------------------------------------------------------- #
# The fluid model far above 1 GPa


def test_a_liquid_without_a_volume_is_refused() -> None:
    """``bo`` was 0 with an infinite density, and ``bw`` negative with a negative density."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        with pytest.raises(
            CorrelationDomainError, match=r"volume factor of the oil at 1e\+12 Pa and 353.1 K"
        ):
            OIL.properties(1.0e12, 353.15)
        with pytest.raises(
            CorrelationDomainError, match=r"volume factor of the water at 3e\+09 Pa"
        ):
            OIL.properties([1.0e7, 3.0e9, 1.0e10], 353.15)
        # Without water its volume factor is 1, and the oil keeps some volume.
        dry = BlackOil(api=32.0, gas_sg=0.75, gor=80.0)
        assert dry.properties(3.0e9, 353.15).bo > 0.0
        # Up to 1 GPa both liquids keep a volume.
        props = OIL.properties(np.geomspace(1.0e5, GPA, 50), 353.15)
    assert np.all(np.asarray(props.bo) > 0.0)
    assert np.all(np.asarray(props.bw) > 0.0)
    assert np.all(np.isfinite(props.oil_density))
