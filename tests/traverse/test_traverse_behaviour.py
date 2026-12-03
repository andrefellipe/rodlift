"""Behavioural tests for pressure traverses, temperature profiles and oil-water slip."""

from __future__ import annotations

import contextlib
import dataclasses
import math
import warnings
from typing import Any

import numpy as np
import pytest

from rodlift import units as u
from rodlift.exceptions import (
    ConvergenceWarning,
    CorrelationDomainError,
    RodliftWarning,
    UnitsWarning,
)
from rodlift.flow import CorrelationName
from rodlift.flow.oil_water import in_situ_water_holdup, liquid_mixture_density
from rodlift.pvt import BlackOil, Correlations
from rodlift.traverse import (
    Pipe,
    PipeSection,
    Rates,
    TemperatureProfile,
    TraverseResult,
    flanigan_factor,
    flow_state,
    pressure_traverse,
    shiu_beggs_relaxation_distance,
)

FLUID = BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3)
WELL = Pipe.vertical_well(depth=2000.0, diameter=0.062)
T_IN, T_OUT = float(u.degc_to_k(80.0)), float(u.degc_to_k(30.0))
RATE = 300.0 / 86400.0


def _traverse(**kw: Any) -> TraverseResult:
    args: dict[str, Any] = {
        "inlet_temperature": T_IN,
        "outlet_temperature": T_OUT,
        "segments": 30,
        **kw,
    }
    pipe = args.pop("pipe", WELL)
    fluid = args.pop("fluid", FLUID)
    rate = args.pop("rate", RATE)
    p = args.pop("p", 1.5e6)
    return pressure_traverse(pipe, fluid, liquid_rate=rate, pressure=p, **args)


# --------------------------------------------------------------------------- #
# Geometry
# --------------------------------------------------------------------------- #
def test_geometry() -> None:
    pipe = Pipe(
        (
            PipeSection(length=1000.0, inclination=math.pi / 2, diameter=0.062),
            PipeSection(length=500.0, inclination=math.radians(30.0), diameter=0.062),
            PipeSection(length=200.0, inclination=math.radians(-10.0), diameter=0.062),
        )
    )
    assert pipe.length == 1700.0
    assert pipe.rise == pytest.approx(1000 + 250 - 200 * math.sin(math.radians(10)))
    assert pipe.uphill_rise == pytest.approx(1250.0)
    with pytest.raises(ValueError, match="length"):
        PipeSection(length=0.0, inclination=0.0, diameter=0.1)
    with pytest.raises(ValueError, match="diameter"):
        PipeSection(length=1.0, inclination=0.0, diameter=-0.1)
    with pytest.raises(ValueError, match="inclination"):
        PipeSection(length=1.0, inclination=2.0, diameter=0.1)
    with pytest.raises(ValueError, match="roughness"):
        PipeSection(length=1.0, inclination=0.0, diameter=0.1, roughness=-1.0)
    with pytest.raises(ValueError, match="at least one"):
        Pipe(())


# --------------------------------------------------------------------------- #
# Temperature
# --------------------------------------------------------------------------- #
def test_linear_temperature_profile_hits_both_ends() -> None:
    prof = TemperatureProfile(T_IN, T_OUT, 2000.0, 2000.0)
    assert prof(0.0) == pytest.approx(T_IN)
    assert prof(2000.0) == pytest.approx(T_OUT)
    assert prof(1000.0) == pytest.approx(0.5 * (T_IN + T_OUT))


def test_ramey_profile_is_warmer_than_surroundings() -> None:
    prof = TemperatureProfile(T_IN, T_OUT, 2000.0, 2000.0, relaxation_distance=500.0)
    assert prof(0.0) == pytest.approx(T_IN)
    for z in (100.0, 1000.0, 2000.0):
        assert prof(z) > prof.surrounding(z)
    flat = TemperatureProfile(T_IN, T_OUT, 2000.0, 0.0, relaxation_distance=500.0)
    assert flat(1000.0) == pytest.approx(flat.surrounding(1000.0))


def test_shiu_beggs_relaxation_distance_scales_with_rate() -> None:
    a1 = shiu_beggs_relaxation_distance(
        5.0, diameter=0.062, api=32.0, gas_sg=0.75, liquid_density=870.0
    )
    a2 = shiu_beggs_relaxation_distance(
        20.0, diameter=0.062, api=32.0, gas_sg=0.75, liquid_density=870.0
    )
    assert 0.0 < a1 < a2
    assert a2 / a1 == pytest.approx(4.0**0.5253)


# --------------------------------------------------------------------------- #
# Traverse
# --------------------------------------------------------------------------- #
def test_round_trip_down_and_up() -> None:
    down = _traverse(start="outlet")
    up = _traverse(start="inlet", p=down.end_pressure)
    assert down.status == "ok"
    assert up.end_pressure == pytest.approx(1.5e6, rel=1e-4)


@pytest.mark.parametrize("method", ["beggs_brill", "hagedorn_brown_modified", "duns_ros", "eaton"])
def test_pressure_monotonic_in_vertical_well(method: str) -> None:
    r = _traverse(start="outlet", method=method)
    p = np.asarray(r.pressure)
    assert np.all(np.diff(p) > 0)  # pressure rises going down the well
    assert len(r.holdup) == len(p) - 1
    assert np.all((r.holdup >= 0) & (r.holdup <= 1))


def test_result_arrays_and_patterns() -> None:
    r = _traverse(start="outlet", flow_patterns=True, temperature_model="shiu_beggs")
    n = len(r.pressure)
    assert r.distance[0] == pytest.approx(2000.0)
    assert r.distance[-1] == pytest.approx(0.0)
    assert r.pattern is not None
    assert len(r.pattern) == n - 1
    assert r.temperature[0] > T_OUT  # Ramey: produced fluid warmer than surface
    assert max(r.iterations) < 200


def test_below_atmospheric_detected() -> None:
    with pytest.warns(RodliftWarning, match="below atmospheric"):
        r = _traverse(start="inlet", p=2.0e6, rate=50.0 / 86400.0)
    assert r.status == "below_atmospheric"
    assert not r.complete
    assert np.all(r.pressure >= u.P_STANDARD)


@pytest.mark.slow
def test_flanigan_adds_head_on_hilly_pipeline() -> None:
    line = Pipe.straight(5000.0, 0.0, 0.1)
    flat = _traverse(pipe=line, start="inlet", p=6e6, rate=1000 / 86400, method="dukler")
    hilly = _traverse(
        pipe=line, start="inlet", p=6e6, rate=1000 / 86400, method="dukler", flanigan_rise=60.0
    )
    assert flat.complete
    assert hilly.complete
    assert hilly.end_pressure < flat.end_pressure
    assert flanigan_factor(0.0) == 1.0
    assert 0.0 < flanigan_factor(5.0) < flanigan_factor(1.0) < 1.0


def test_multi_section_well() -> None:
    pipe = Pipe(
        (
            PipeSection(length=800.0, inclination=math.radians(60.0), diameter=0.062),
            PipeSection(length=1200.0, inclination=math.pi / 2, diameter=0.062),
        )
    )
    r = _traverse(pipe=pipe, start="outlet")
    assert r.status == "ok"
    assert r.elevation[0] == pytest.approx(pipe.rise)
    assert r.elevation[-1] == pytest.approx(0.0)


def test_input_validation() -> None:
    with pytest.raises(ValueError, match="liquid_rate"):
        _traverse(rate=0.0)
    with pytest.raises(ValueError, match="segments"):
        _traverse(segments=0)
    with pytest.raises(ValueError, match="start"):
        _traverse(start="middle")
    with pytest.raises(ValueError, match="temperature model"):
        _traverse(temperature_model="ramey")


# --------------------------------------------------------------------------- #
# Oil-water slip
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("method", ["no_slip", "guzhov_litvinov", "mukhopadhyay"])
@pytest.mark.parametrize("theta_deg", [-60.0, -10.0, 0.0, 15.0, 90.0])
def test_water_holdup_finite_all_angles(method: str, theta_deg: float) -> None:
    hw = in_situ_water_holdup(
        0.4, 0.5, 850.0, 1050.0, diameter=0.1, inclination=math.radians(theta_deg),
        mu_liquid=5e-3, method=method,  # type: ignore[arg-type]
    )  # fmt: skip
    assert math.isfinite(hw)
    assert hw > 0.0


def test_guzov_slip_increases_water_holdup_at_low_velocity() -> None:
    kw = {"diameter": 0.062, "inclination": math.pi / 2, "mu_liquid": 5e-3}
    slow = in_situ_water_holdup(0.3, 0.05, 850.0, 1050.0, method="guzhov_litvinov", **kw)
    fast = in_situ_water_holdup(0.3, 5.0, 850.0, 1050.0, method="guzhov_litvinov", **kw)
    assert slow > 0.3
    assert fast == pytest.approx(0.3)
    rho = liquid_mixture_density(0.3, 0.05, 850.0, 1050.0, method="guzhov_litvinov", **kw)
    assert rho == pytest.approx(850.0 * (1 - slow) + 1050.0 * slow)
    with pytest.raises(ValueError, match="unknown"):
        in_situ_water_holdup(0.3, 1.0, 850.0, 1050.0, method="nope", **kw)  # type: ignore[arg-type]


def test_shiu_beggs_set1_needs_gauge_pressure_above_zero() -> None:
    with pytest.raises(ValueError, match="atmospheric"):
        shiu_beggs_relaxation_distance(
            5.0,
            diameter=0.062,
            api=32.0,
            gas_sg=0.75,
            liquid_density=870.0,
            wellhead_pressure=1.0e5,
        )


@pytest.mark.parametrize(
    ("kw", "match"),
    [
        ({"rate": math.nan}, "liquid_rate"),
        ({"p": -1.0}, "pressure"),
        ({"inlet_temperature": math.inf}, "inlet_temperature"),
        ({"tolerance": 0.0}, "tolerance"),
        ({"max_iterations": 0}, "max_iterations"),
        ({"flanigan_rise": -1.0}, "flanigan_rise"),
        ({"method": "no_such_method"}, "unknown correlation"),
    ],
)
def test_invalid_inputs_rejected(kw: dict[str, Any], match: str) -> None:
    with pytest.raises(ValueError, match=match):
        _traverse(**kw)


@pytest.mark.filterwarnings("ignore::RuntimeWarning")
@pytest.mark.filterwarnings("ignore::rodlift.exceptions.RodliftWarning")
def test_units_mistakes_warn() -> None:
    # The misread values may then fail; the warning comes first and names the cause.
    for kw, match in (({"inlet_temperature": 80.0}, "kelvin"), ({"p": 200.0}, "pascal")):
        with pytest.warns(UnitsWarning, match=match), contextlib.suppress(ValueError):
            _traverse(**kw)


def test_correlation_domain_error_stops_traverse(monkeypatch: pytest.MonkeyPatch) -> None:
    import rodlift.traverse.march as march  # noqa: PLC0415

    calls = {"n": 0}
    real = march.pressure_gradient  # type: ignore[attr-defined]

    def failing(state: Any, *, method: Any) -> Any:
        calls["n"] += 1
        if calls["n"] > 40:
            msg = "outside the method's domain"
            raise CorrelationDomainError(msg)
        return real(state, method=method)

    monkeypatch.setattr(march, "pressure_gradient", failing)
    with pytest.warns(RodliftWarning, match="domain"):
        r = _traverse(start="outlet")
    assert r.status == "out_of_correlation_domain"
    assert not r.complete
    assert 1 <= len(r.pressure) < 31
    assert len(r.holdup) == len(r.pressure) - 1


GASSY = BlackOil(api=40.0, gas_sg=0.75, gor=2000.0, water_cut=0.0)
FLOWLINE = Pipe.straight(300.0, 0.0, 0.05)


def _gassy(**kw: Any) -> TraverseResult:
    args: dict[str, Any] = {"method": "hagedorn_brown", **kw}
    return pressure_traverse(
        FLOWLINE, GASSY, liquid_rate=150.0 / 86400.0, inlet_temperature=300.0,
        outlet_temperature=300.0, **args,
    )  # fmt: skip


def test_flow_beyond_critical_stops_the_traverse() -> None:
    # 150 m³/d of oil with 2000 m³/m³ of gas leaving a 50 mm line at 1.5 bar: about
    # 870 m/s of gas. The kinetic-energy group is far above 1, and with its cap the
    # traverse used to return "ok" and 3.77 MPa at the inlet.
    with pytest.warns(RodliftWarning, match=r"segment 1 of 320: .*critical \(choked\) flow"):
        r = _gassy(pressure=0.15e6, start="outlet", segments=320)
    assert r.status == "critical_flow"
    assert not r.complete
    assert len(r.pressure) == 1  # stopped in the first segment: nothing to report
    assert len(r.vsg) == len(r.holdup) == len(r.iterations) == 0
    assert r.end_pressure == 0.15e6


def test_critical_flow_reached_along_the_pipe_ends_the_arrays_there() -> None:
    # With the flow the pressure falls and the gas accelerates: the cap is reached
    # part of the way, and the arrays stop before that segment.
    with pytest.warns(RodliftWarning, match="segment 15 of 40: .*critical"):
        r = _gassy(pressure=3.0e6, start="inlet", segments=40)
    assert r.status == "critical_flow"
    assert not r.complete
    assert len(r.pressure) == 15
    assert len(r.holdup) == len(r.vsg) == 14
    assert r.distance[-1] == pytest.approx(300.0 * 14 / 40)
    # No reported segment was computed at the cap (E_k = acceleration / total).
    total = r.friction + r.elevation_gradient + r.acceleration
    assert np.all(r.acceleration / total < 0.95)
    assert np.all(np.diff(r.pressure) < 0.0)
    # The 3.77 MPa that the capped traverse reported cannot push this stream through.
    with pytest.warns(RodliftWarning, match="critical"):
        assert _gassy(pressure=3.767e6, start="inlet", segments=320).status == "critical_flow"


@pytest.mark.filterwarnings("ignore:Dranchuk-Abou-Kassem")  # the trial at 770 MPa
def test_capped_trial_that_leaves_the_fluid_model_stops_the_traverse() -> None:
    # Against the flow, the capped gradient of the first trial (170 MPa/m) put the next
    # trial at 770 MPa, where the z-factor has no root and the gas properties are NaN
    # (InvalidInputError "vsg must be finite" before).
    with pytest.warns(RodliftWarning, match="segment 1 of 12: .*critical"):
        r = pressure_traverse(
            Pipe.straight(109.0, 0.0, 0.03125),
            BlackOil(api=38.0, gas_sg=0.75, gor=775.0, water_cut=0.0),
            liquid_rate=0.004019046339002061, pressure=120000.0, start="outlet",
            inlet_temperature=320.0, outlet_temperature=300.0, method="mukherjee_brill",
            segments=12,
        )  # fmt: skip
    assert r.status == "critical_flow"
    assert len(r.pressure) == 1


def test_traverse_below_the_cap_is_unchanged_by_the_critical_flow_check() -> None:
    # The same line at a higher pressure: subcritical everywhere, status "ok".
    r = _gassy(pressure=4.0e6, start="inlet", segments=40)
    assert r.status == "ok"
    assert r.complete
    total = r.friction + r.elevation_gradient + r.acceleration
    assert 0.5 < float(np.max(r.acceleration / total)) < 0.95
    assert r.end_pressure == pytest.approx(2.529925e6, rel=1e-6)


def test_flagged_gradient_stops_the_traverse_before_its_segment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import rodlift.traverse.march as march  # noqa: PLC0415

    real = march.pressure_gradient  # type: ignore[attr-defined]
    calls = {"n": 0}

    def flagged(state: Any, *, method: Any) -> Any:
        calls["n"] += 1
        return dataclasses.replace(real(state, method=method), critical_flow=calls["n"] > 60)

    monkeypatch.setattr(march, "pressure_gradient", flagged)
    with pytest.warns(RodliftWarning, match="critical"):
        r = _traverse(start="outlet")
    assert r.status == "critical_flow"
    assert 1 < len(r.pressure) < 31


def test_viscous_oil_outside_mukherjee_brill_stops_the_traverse() -> None:
    # 11 °API oil at 283 K: the liquid viscosity number is 7400 and a flow-pattern
    # transition of the correlation, 10^(... + 3.695 N_L), overflowed (a raw
    # OverflowError before).
    with pytest.warns(RodliftWarning, match="segment 1 of 50: .*viscosity number N_L"):
        r = pressure_traverse(
            Pipe.straight(1000.0, 0.0, 0.1),
            BlackOil(api=11.0, gas_sg=0.75, gor=10.0, water_cut=0.0),
            liquid_rate=100.0 / 86400.0, pressure=3e6, start="inlet",
            inlet_temperature=283.0, outlet_temperature=283.0, method="mukherjee_brill",
        )  # fmt: skip
    assert r.status == "out_of_correlation_domain"
    assert not r.complete
    assert len(r.pressure) == 1


@pytest.mark.filterwarnings("ignore::rodlift.exceptions.RodliftWarning")
@pytest.mark.parametrize(
    "method", ["dukler", "dukler_eaton", "dukler_hughmark", "dukler_minami", "eaton", "beggs_brill"]
)
@pytest.mark.slow
def test_traverse_across_bubble_point(method: CorrelationName) -> None:
    """All-liquid at the bottom, gas at the top: no division by zero at the transition."""
    fluid = BlackOil(api=30.0, gas_sg=0.75, gor=100.0, water_cut=0.3)
    r = pressure_traverse(
        Pipe.vertical_well(2000.0, 0.0759), fluid, liquid_rate=100.0 / 86400.0, pressure=20e6,
        inlet_temperature=360.0, outlet_temperature=300.0, method=method,
    )  # fmt: skip
    assert r.complete
    assert r.holdup[0] == pytest.approx(1.0)
    assert r.holdup[-1] < 1.0
    assert np.all(np.isfinite(r.pressure))


def test_mukhopadhyay_equations_as_published() -> None:
    """Mukherjee, Beggs & Brill (1981), Eqs. 18 (uphill) and 20 (downhill)."""
    from rodlift.flow import oil_water  # noqa: PLC0415

    fw, nre, fr, th = 0.5, 10_000.0, 1.2, math.radians(60.0)
    up = 2.2142 * fr**0.0193 * fw**1.0498 / (nre**0.0781 * math.sin(th) ** 0.1069)
    down = 8.4681 * fw**1.2478 * math.sin(th) ** 0.5031 / (nre**0.2080 * fr**0.0965)
    assert oil_water._mukhopadhyay_up(fw, nre, fr, th) == pytest.approx(up, rel=1e-12)
    assert oil_water._mukhopadhyay_down(fw, nre, fr, -th) == pytest.approx(down, rel=1e-12)


# --------------------------------------------------------------------------- #
# Segment solver
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("method", ["hagedorn_brown_modified", "beggs_brill", "dukler"])
@pytest.mark.parametrize("start", ["inlet", "outlet"])
def test_segment_solver_converges_in_few_iterations(method: CorrelationName, start: str) -> None:
    p = 15e6 if start == "inlet" else 1.0e6
    fluid = BlackOil(api=35.0, gas_sg=0.7, gor=150.0, water_cut=0.3)
    r = _traverse(start=start, p=p, method=method, fluid=fluid)
    tight = _traverse(start=start, p=p, method=method, fluid=fluid, tolerance=1e-12)
    assert r.status == tight.status == "ok"
    # Plain substitution followed by secant steps (a damped iteration needs ~15-20).
    assert max(r.iterations) <= 5
    assert sum(r.iterations) <= 4 * len(r.iterations)
    total = abs(tight.end_pressure - p)
    assert np.max(np.abs(r.pressure - tight.pressure)) <= 1e-5 * total


def test_jump_across_the_fixed_point_is_bisected(monkeypatch: pytest.MonkeyPatch) -> None:
    """A gradient discontinuity with no fixed point ends quickly as "not_converged"."""
    import rodlift.traverse.march as march  # noqa: PLC0415

    pipe = Pipe.vertical_well(depth=100.0, diameter=0.062)
    p0 = 3.0e6
    base = _traverse(pipe=pipe, start="outlet", p=p0, segments=1)
    dp_base = base.end_pressure - p0
    p_jump = p0 + 0.75 * dp_base  # mid-segment pressure where the gradient drops
    real = march._Marcher.gradient

    def jumping(self: Any, p_a: float, p_b: float, *args: Any) -> Any:
        result, state = real(self, p_a, p_b, *args)
        if 0.5 * (p_a + p_b) < p_jump:  # twice the gradient below the jump
            result = dataclasses.replace(result, elevation=result.elevation + result.total)
        return result, state

    monkeypatch.setattr(march._Marcher, "gradient", jumping)
    with pytest.warns(ConvergenceWarning, match="did not converge"):
        r = _traverse(pipe=pipe, start="outlet", p=p0, segments=1)
    assert r.status == "not_converged"
    assert r.complete
    assert r.iterations[0] < 40  # bisection, not the 200-iteration limit
    # The estimate sits at the jump (mid-segment pressure = p_jump).
    assert r.end_pressure == pytest.approx(2.0 * p_jump - p0, rel=1e-5)


def test_segment_step_bisects_when_the_secant_leaves_the_bracket() -> None:
    from rodlift.traverse.march import _next_step  # noqa: PLC0415

    # Secant from (0, 1) and (1, 0.1) lands at 1.111..., inside (0.5, 1.2) ...
    assert _next_step(1.0, 0.1, (0.0, 1.0), (0.5, 1.2)) == pytest.approx(1.0 + 1 / 9)
    # ... and outside (0.5, 1.05), where the bracket is bisected instead.
    assert _next_step(1.0, 0.1, (0.0, 1.0), (0.5, 1.05)) == pytest.approx(0.775)


# --------------------------------------------------------------------------- #
# A march that leaves the range of the fluid model
# --------------------------------------------------------------------------- #
HEAVY = BlackOil(
    api=13.0,
    gas_sg=0.63,
    gor=0.0,
    correlations=Correlations(dead_oil_viscosity="beal", undersaturated_oil_viscosity="beal"),
)


def test_traverse_stops_where_the_fluid_model_gives_no_properties() -> None:
    """A gas-free, very viscous oil up a narrow annulus: 25 MPa after 100 m, 185 after 200.

    Its viscosity grows with the pressure, and the pressure with the viscosity. Near
    1 GPa the gas z-factor has no solution, and the march ended in "vsg must be
    finite": the free-gas rate of a fluid without gas, zero times a NaN volume factor.
    """
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        r = pressure_traverse(
            Pipe.vertical_well(1800.0, 1.245 * 0.0254),  # 1.995 in tubing, 3/4 in rods
            HEAVY,
            liquid_rate=20.0 / 86400.0,
            pressure=4.3e5,
            start="outlet",
            inlet_temperature=325.0,
            outlet_temperature=294.0,
            method="hagedorn_brown_modified",
            segments=100,
        )
    assert r.status == "out_of_correlation_domain"
    assert not r.complete
    # The z-factor says that it found no solution; the traverse says where it stopped.
    assert {w.category for w in caught} == {ConvergenceWarning, RodliftWarning}
    (message,) = {str(w.message) for w in caught if w.category is RodliftWarning}
    assert "traverse stopped in segment" in message
    assert "the fluid properties cannot be evaluated at" in message
    assert "outside the range of the fluid model" in message
    reached = float(r.distance[0] - r.distance[-1])
    assert 200.0 < reached < 400.0
    assert np.all(np.isfinite(r.pressure))
    assert 3.0e8 < r.end_pressure < 1.0e9
    # The pressure does run away: each 100 m needs several times the last.
    at_100, at_200 = (float(np.interp(-d, -r.distance, r.pressure)) for d in (1700.0, 1600.0))
    assert at_100 == pytest.approx(25e6, rel=0.1)
    assert at_200 == pytest.approx(185e6, rel=0.1)


def test_no_free_gas_stays_none_whatever_the_gas_volume_factor() -> None:
    """Zero times NaN was NaN: a fluid without gas does not need the gas volume factor."""
    section = PipeSection(length=100.0, inclination=math.pi / 2, diameter=0.05)
    properties = HEAVY.properties(5.0e8, 310.0)
    broken = dataclasses.replace(properties, bg=np.float64(math.nan))
    state = flow_state(HEAVY, broken, Rates(oil=1e-4, water=0.0), section, 5.0e8, 310.0)
    assert state.vsg == 0.0
    gassy = BlackOil(api=30.0, gas_sg=0.7, gor=100.0)
    props = gassy.properties(2.0e6, 330.0)
    assert flow_state(gassy, props, Rates(oil=1e-4, water=0.0), section, 2.0e6, 330.0).vsg > 0.0
