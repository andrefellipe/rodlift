"""Behavioural tests for pressure traverses, temperature profiles and oil-water slip."""

from __future__ import annotations

import contextlib
import dataclasses
import math
import re
import warnings
from typing import Any

import numpy as np
import pytest

from rodlift import units as u
from rodlift.exceptions import (
    ConvergenceWarning,
    CorrelationDomainError,
    CorrelationRangeWarning,
    RodliftWarning,
    StatusError,
    UnitsWarning,
)
from rodlift.flow import CorrelationName, FlowRegime, correlation_limits
from rodlift.flow.oil_water import in_situ_water_holdup, liquid_mixture_density
from rodlift.pvt import BlackOil, Correlations, PVTTable, gas
from rodlift.pvt.black_oil import AIR_DENSITY_STANDARD, WATER_DENSITY_STANDARD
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


OUTSIDE = "outside its range of pipe inclinations"


def _outside_its_inclinations(
    method: str, inclination: float = math.pi / 2
) -> contextlib.AbstractContextManager[Any]:
    """Expect the warning of a method used outside its inclinations, and only there."""
    if correlation_limits(method).covers_inclination(inclination):
        return contextlib.nullcontext()
    return pytest.warns(CorrelationRangeWarning, match=OUTSIDE)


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
    prof = TemperatureProfile(
        inlet_temperature=T_IN, outlet_temperature=T_OUT, length=2000.0, rise=2000.0
    )
    assert prof(0.0) == pytest.approx(T_IN)
    assert prof(2000.0) == pytest.approx(T_OUT)
    assert prof(1000.0) == pytest.approx(0.5 * (T_IN + T_OUT))


def test_ramey_profile_is_warmer_than_surroundings() -> None:
    prof = TemperatureProfile(
        inlet_temperature=T_IN,
        outlet_temperature=T_OUT,
        length=2000.0,
        rise=2000.0,
        relaxation_distance=500.0,
    )
    assert prof(0.0) == pytest.approx(T_IN)
    for z in (100.0, 1000.0, 2000.0):
        assert prof(z) > prof.surrounding(z)
    flat = TemperatureProfile(
        inlet_temperature=T_IN,
        outlet_temperature=T_OUT,
        length=2000.0,
        rise=0.0,
        relaxation_distance=500.0,
    )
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
    if method == "eaton":
        # With the gas of this well Eaton's friction chart is on its straight line and,
        # where the gas is least, his holdup chart at its end; and a method for pipelines
        # says that a vertical well is outside its inclinations. Each of them once.
        with pytest.warns(CorrelationRangeWarning) as record:
            r = _traverse(start="outlet", method=method)
        said = [str(w.message) for w in record]
        assert len(said) == len(set(said)) == 3
        assert sum(OUTSIDE in text for text in said) == 1
        assert sum("on its straight line" in text for text in said) == 1
        assert sum("holdup chart ends at an abscissa of 10" in text for text in said) == 1
    else:
        r = _traverse(start="outlet", method=method)
    p = np.asarray(r.pressure)
    assert np.all(np.diff(p) < 0)  # listed from the bottom: pressure falls going up the well
    assert len(r.holdup) == len(p) - 1
    assert np.all((r.holdup >= 0) & (r.holdup <= 1))


def test_result_arrays_and_patterns() -> None:
    r = _traverse(start="outlet", flow_patterns=True, temperature_model="shiu_beggs")
    n = len(r.pressure)
    assert r.start == "outlet"
    assert r.end == "inlet"
    assert r.distance[0] == pytest.approx(0.0)  # from the inlet, whatever the start
    assert r.distance[-1] == pytest.approx(2000.0)
    assert r.pattern is not None
    assert len(r.pattern) == n - 1
    assert r.temperature[-1] > T_OUT  # Ramey: produced fluid warmer than surface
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
    assert r.elevation[0] == pytest.approx(0.0)
    assert r.elevation[-1] == pytest.approx(pipe.rise)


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
    real = march._gradient  # type: ignore[attr-defined]

    def failing(state: Any, method: Any) -> Any:
        calls["n"] += 1
        if calls["n"] > 40:
            msg = "outside the method's domain"
            raise CorrelationDomainError(msg)
        return real(state, method)

    monkeypatch.setattr(march, "_gradient", failing)
    with pytest.warns(RodliftWarning, match="domain"):
        r = _traverse(start="outlet")
    assert r.status == "out_of_correlation_domain"
    assert not r.complete
    assert 1 <= len(r.pressure) < 31
    assert len(r.holdup) == len(r.pressure) - 1


GASSY = BlackOil(api=40.0, gas_sg=0.75, gor=2000.0, water_cut=0.0)
FLOWLINE = Pipe.straight(300.0, 0.0, 0.05)


def _gassy(**kw: Any) -> TraverseResult:
    """A gassy stream in a level line, with a method that has the kinetic-energy term.

    Hagedorn & Brown is a method for wells, and says that a level line is outside its
    inclinations, that so much gas is off its charts and that its holdup is below the
    no-slip one. That is not the subject of these tests and is left out of them.
    """
    args: dict[str, Any] = {"method": "hagedorn_brown", **kw}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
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
    assert math.isnan(r.end_pressure)  # the traverse did not reach the end of the pipe
    assert r.last_pressure == 0.15e6
    assert not r.ok
    with pytest.raises(StatusError, match="TraverseResult has the status 'critical_flow'") as e:
        r.raise_for_status()
    assert e.value.status == "critical_flow"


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

    real = march._gradient  # type: ignore[attr-defined]
    calls = {"n": 0}

    def flagged(state: Any, method: Any) -> Any:
        calls["n"] += 1
        result, outside = real(state, method)
        return dataclasses.replace(result, critical_flow=calls["n"] > 60), outside

    monkeypatch.setattr(march, "_gradient", flagged)
    with pytest.warns(RodliftWarning, match="critical"):
        r = _traverse(start="outlet")
    assert r.status == "critical_flow"
    assert 1 < len(r.pressure) < 31


def test_viscous_oil_outside_mukherjee_brill_stops_the_traverse() -> None:
    # 11 °API oil at 283 K: the liquid viscosity number is 7400 and a flow-pattern
    # transition of the correlation, 10^(... + 3.695 N_L), overflowed (a raw
    # OverflowError before). The viscosity behind it is Beggs and Robinson's at a
    # temperature below its data, which it reports (#74): 7,300 Pa·s for the dead oil
    # and 1,500 Pa·s with its gas at 3 MPa.
    with (
        pytest.warns(CorrelationRangeWarning, match="Beggs-Robinson .* outside 70 to 295 °F"),
        pytest.warns(RodliftWarning, match="stopped 0 m from its start: .*viscosity number N_L"),
    ):
        r = pressure_traverse(
            Pipe.straight(1000.0, 0.0, 0.1),
            BlackOil(api=11.0, gas_sg=0.75, gor=10.0, water_cut=0.0),
            liquid_rate=100.0 / 86400.0, pressure=3e6, start="inlet",
            inlet_temperature=283.0, outlet_temperature=283.0, method="mukherjee_brill",
        )  # fmt: skip
    assert r.status == "out_of_correlation_domain"
    assert not r.complete
    assert len(r.pressure) == 1


@pytest.mark.parametrize("method", ["hagedorn_brown_modified", "beggs_brill", "mukherjee_brill"])
def test_water_alone_is_a_single_liquid(method: CorrelationName) -> None:
    """A water cut of 1 (#74): the water column and its friction, with any correlation.

    It is the traverse of the same water with a trace of dead oil, which is how such a
    fluid had to be written before, and nothing is warned about: the oil of the fluid's
    description, with gas and colder at the wellhead than the data of its viscosity
    correlation, does not exist.
    """
    water = BlackOil(api=30.0, gas_sg=0.7, gor=150.0, water_cut=1.0, water_sg=1.05)
    trace = BlackOil(
        api=30.0, gas_sg=0.7, gor=0.0, water_cut=1.0 - 1e-9, water_sg=1.05,
        correlations=Correlations(dead_oil_viscosity="beal"),
    )  # fmt: skip
    kw: dict[str, Any] = {
        "liquid_rate": 100.0 / 86400.0, "pressure": 1.0e6, "start": "outlet",
        "inlet_temperature": 320.0, "outlet_temperature": 285.0, "method": method,
    }  # fmt: skip
    well = Pipe.vertical_well(1500.0, 0.062)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        r = pressure_traverse(well, water, **kw)
        column = np.asarray(water.properties(r.pressure, r.temperature).water_density)
    ref = pressure_traverse(well, trace, **kw)
    assert r.status == ref.status == "ok"
    np.testing.assert_array_equal(r.holdup, 1.0)
    assert r.end_pressure == pytest.approx(ref.end_pressure, rel=1e-8)
    static = 1.0e6 + 9.80665 * 1500.0 * float(np.mean(column))
    assert static < r.end_pressure < 1.005 * static  # 0.05 MPa of friction


def test_traverse_says_once_what_the_fluid_reports_of_its_states() -> None:
    """What the fluid model says of one state of a march it says of most (#74).

    A line that cools to 280 K, below the data of the default dead-oil viscosity: the
    fluid reports it at each of the 159 states that the march evaluates, and the
    traverse says it once, at the line that called it. So it does with the warnings
    that the fluid had before, here the compressibility of a cold heavy oil above its
    bubble point (71 states).
    """
    line = Pipe.straight(1000.0, 0.0, 0.1)
    cool: dict[str, Any] = {
        "liquid_rate": 100.0 / 86400.0, "pressure": 3.0e6, "start": "inlet",
        "inlet_temperature": 300.0, "outlet_temperature": 280.0, "method": "beggs_brill",
    }  # fmt: skip
    fluid = BlackOil(api=30.0, gas_sg=0.75, gor=90.0, water_cut=0.2)
    for segments in (None, 20):  # the steps chosen by the traverse, and equal segments
        with pytest.warns(CorrelationRangeWarning) as record:
            r = pressure_traverse(line, fluid, segments=segments, **cool)
        assert r.status == "ok"
        assert [str(w.message).split(" outside ")[0] for w in record] == [
            "Beggs-Robinson dead-oil viscosity evaluated"
        ]
        assert record[0].filename == __file__
    heavy = BlackOil(api=12.0, gas_sg=0.9, gor=10.0)
    with pytest.warns(CorrelationRangeWarning) as record:
        r = pressure_traverse(
            line, heavy, liquid_rate=20.0 / 86400.0, pressure=2.0e7, start="inlet",
            inlet_temperature=300.0, outlet_temperature=296.0, method="beggs_brill",
        )  # fmt: skip
    assert r.status == "ok"
    assert len(record) == 1
    assert "oil compressibility is negative" in str(record[0].message)
    assert record[0].filename == __file__


def test_traverse_says_what_the_fluid_reported_before_it_stopped() -> None:
    """A traverse that stops early still says what the fluid reported up to there (#74).

    A line that cools to 250 K, at a low pressure: the gas expands, the pressure would
    fall below atmospheric 606 m along it, and the oil had left the data of its
    viscosity correlation long before; the water, the chart of its own (#162).
    """
    fluid = BlackOil(api=30.0, gas_sg=0.75, gor=90.0, water_cut=0.2)
    with pytest.warns(RodliftWarning) as record:
        r = pressure_traverse(
            Pipe.straight(1000.0, 0.0, 0.1), fluid, liquid_rate=100.0 / 86400.0,
            pressure=3.0e6, start="inlet", inlet_temperature=300.0,
            outlet_temperature=250.0, method="beggs_brill",
        )  # fmt: skip
    assert r.status == "below_atmospheric"
    said = [(w.category, str(w.message)[:22]) for w in record]
    # In the order in which each was first said: the fluid, then the stop.
    assert said == [
        (CorrelationRangeWarning, "Beggs-Robinson dead-oi"),
        (CorrelationRangeWarning, "Van Wingen water visco"),
        (RodliftWarning, "traverse stopped 605.5"),
    ]
    assert {w.filename for w in record} == {__file__}


def test_traverse_passes_on_a_warning_that_is_not_of_the_package(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A warning of NumPy, say, keeps the line it came from, and is not held back (#74).

    Only what the fluid model itself reports is kept for the end of the traverse and
    said once: a warning of another origin points at the place of a fault, which the
    line of the caller would hide.
    """
    evaluate = BlackOil.properties

    def noisy(self: BlackOil, pressure: Any, temperature: Any) -> Any:
        warnings.warn("overflow encountered in a fluid property", RuntimeWarning, stacklevel=1)
        return evaluate(self, pressure, temperature)

    monkeypatch.setattr(BlackOil, "properties", noisy)
    fluid = BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3)
    with pytest.warns(RuntimeWarning, match="overflow encountered") as record:
        r = pressure_traverse(
            Pipe.vertical_well(depth=500.0, diameter=0.062), fluid, liquid_rate=100.0 / 86400.0,
            pressure=1.5e6, start="outlet", inlet_temperature=330.0,
            outlet_temperature=300.0, method="beggs_brill", segments=4,
        )  # fmt: skip
    assert r.status == "ok"
    assert len(record) > 4  # one for each state of the march, not one for the traverse
    assert {w.filename for w in record} == {__file__}
    assert {w.lineno for w in record} == {noisy.__code__.co_firstlineno + 1}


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
    with _outside_its_inclinations(method):  # Dukler's method in a vertical well
        r = _traverse(start=start, p=p, method=method, fluid=fluid)
    with _outside_its_inclinations(method):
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
    """A gas-free, very viscous oil up a narrow annulus: 64 MPa after 400 m, 613 after 700.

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
    reached = float(r.distance[-1] - r.distance[0])
    assert r.distance[-1] == 1800.0  # the part of the pipe next to the start, the outlet
    assert 700.0 < reached < 900.0
    assert np.all(np.isfinite(r.pressure))
    assert math.isnan(r.end_pressure)
    assert 3.0e8 < r.last_pressure < 1.0e9
    # The pressure does run away: the 300 m after the first 400 need nine times as much.
    at_400, at_700 = (float(np.interp(d, r.distance, r.pressure)) for d in (1400.0, 1100.0))
    assert at_400 == pytest.approx(64e6, rel=0.1)
    assert at_700 == pytest.approx(613e6, rel=0.1)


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


# --------------------------------------------------------------------------- #
# Step control
# --------------------------------------------------------------------------- #
DEEP_WELL = Pipe.vertical_well(2000.0, 0.062)
LIVE_OIL = BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3)
FROM_WELLHEAD: dict[str, Any] = {
    "pressure": 1.5e6, "start": "outlet", "inlet_temperature": 353.15, "outlet_temperature": 303.15,
}  # fmt: skip
JUMPY = ["hagedorn_brown_modified", "beggs_brill", "duns_ros", "orkiszewski", "hasan_kabir"]
# What Hasan & Kabir say of their annular flow at the top of these wells, where the film is
# thicker than in the paper (tests/flow/test_group_e.py); here only the steps are looked at.
THICK_FILM = "Hasan & Kabir: annular flow with a liquid film"


@pytest.mark.slow
@pytest.mark.parametrize("method", JUMPY)
def test_error_estimate_bounds_the_error_of_the_end_pressure(method: CorrelationName) -> None:
    """The steps are chosen for an error estimate, which is returned with the result.

    Against a run at a tolerance a thousand times smaller: the end pressure is within
    the estimate (as it is in all but a few wells in a thousand), and within 3 kPa of
    14 MPa. The Hasan and Kabir method changes regime
    five times in this well, with jumps of the gradient of up to 3 kPa/m.
    """
    kw: dict[str, Any] = {"liquid_rate": 300.0 / 86400.0, "method": method, **FROM_WELLHEAD}
    with warnings.catch_warnings():
        # Orkiszewski's slug density is below the no-slip density in most of this well,
        # and it says so (tests/flow/test_group_b.py); here only the steps are looked at.
        warnings.filterwarnings("ignore", "Orkiszewski: the slug density", CorrelationRangeWarning)
        # Hasan & Kabir's annular flow, at the top, has a film of a tenth of the diameter.
        warnings.filterwarnings("ignore", THICK_FILM, CorrelationRangeWarning)
        r = pressure_traverse(DEEP_WELL, LIVE_OIL, **kw)
        exact = pressure_traverse(DEEP_WELL, LIVE_OIL, error_tolerance=1e-7, **kw)
    assert r.status == exact.status == "ok"
    assert exact.pressure_error < 100.0
    error = abs(r.end_pressure - exact.end_pressure)
    assert error <= r.pressure_error
    assert 0.0 < r.pressure_error < 8.0e3
    assert error < 3.0e3
    assert len(r.holdup) < 120
    assert len(exact.holdup) > 3 * len(r.holdup)


@pytest.mark.slow
def test_step_control_resolves_a_change_of_regime_that_equal_segments_miss() -> None:
    """Hasan and Kabir: annular flow gives way to churn flow 107 m below the wellhead.

    The gradient more than doubles there (1.9 to 5.0 kPa/m). With 50 equal segments of
    40 m the change is placed at the end of a segment, and the bottomhole pressure is
    64 kPa off; the step control has a segment end within 10 cm of the change.
    """
    kw: dict[str, Any] = {"liquid_rate": 300.0 / 86400.0, "method": "hasan_kabir", **FROM_WELLHEAD}
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", THICK_FILM, CorrelationRangeWarning)
        exact = pressure_traverse(DEEP_WELL, LIVE_OIL, error_tolerance=1e-7, **kw)
        equal = pressure_traverse(DEEP_WELL, LIVE_OIL, segments=50, **kw)
        chosen = pressure_traverse(DEEP_WELL, LIVE_OIL, **kw)
    assert abs(equal.end_pressure - exact.end_pressure) > 40.0e3
    assert abs(chosen.end_pressure - exact.end_pressure) < 3.0e3
    assert math.isnan(equal.pressure_error)

    def change(r: TraverseResult) -> tuple[float, float]:
        """Depth of the node between annular and churn flow, and the two gradients there."""
        names = [regime.name for regime in r.regime]  # from the bottom of the well up
        i = names.index("ANNULAR")
        assert names[i - 1] == "CHURN"
        total = r.friction + r.elevation_gradient + r.acceleration
        return 2000.0 - float(r.distance[i]), float(total[i - 1] / total[i])

    depth, ratio = change(exact)
    assert depth == pytest.approx(107.3, abs=0.2)
    assert ratio > 2.5
    assert change(chosen)[0] == pytest.approx(depth, abs=0.1)
    assert change(equal)[0] == pytest.approx(120.0, abs=1e-6)  # a multiple of 40 m
    # Steps of a few centimetres at the change, of tens of metres away from it.
    lengths = np.abs(np.diff(chosen.distance))
    assert lengths.min() < 0.1
    assert lengths.max() > 30.0


@pytest.mark.slow
@pytest.mark.parametrize(
    ("method", "low", "high", "steps"),
    [("hasan_kabir", 130.0, 180.0, 100.0e3), ("beggs_brill", 40.0, 60.0, 10.0e3)],
)
def test_bottomhole_pressure_varies_smoothly_with_the_rate(
    method: CorrelationName, low: float, high: float, steps: float
) -> None:
    """With equal segments the curve has steps, which a nodal solver can take for crossings.

    Between neighbouring rates 2 m³/d apart the error changes by up to 400 kPa (Hasan
    and Kabir) and 27 kPa (Beggs and Brill) with 50 segments: a change of flow regime
    moves from one segment to the next. With step control it changes by less than
    3 kPa.
    """
    fluid = BlackOil(api=32.0, gas_sg=0.75, gor=150.0, water_cut=0.3)
    rates = np.arange(low, high + 1.0, 2.0) / 86400.0

    def curve(**kw: Any) -> np.ndarray:
        with warnings.catch_warnings():  # equal segments do not converge at a jump
            warnings.simplefilter("ignore", ConvergenceWarning)
            warnings.filterwarnings("ignore", THICK_FILM, CorrelationRangeWarning)
            return np.array(
                [
                    pressure_traverse(
                        DEEP_WELL, fluid, liquid_rate=float(q), method=method, **FROM_WELLHEAD, **kw
                    ).end_pressure
                    for q in rates
                ]
            )

    exact = curve(error_tolerance=1e-7)
    chosen = curve()
    assert np.max(np.abs(chosen - exact)) < 4.0e3
    assert np.max(np.abs(np.diff(chosen - exact))) < 3.0e3
    assert np.max(np.abs(np.diff(curve(segments=50) - exact))) > steps


def test_equal_segments_are_kept_as_they_were() -> None:
    """Asked for, equal segments give the nodes at fixed places and no error estimate."""
    kw: dict[str, Any] = {"liquid_rate": 300.0 / 86400.0, "method": "beggs_brill", **FROM_WELLHEAD}
    r = pressure_traverse(DEEP_WELL, LIVE_OIL, segments=40, **kw)
    np.testing.assert_allclose(np.abs(np.diff(r.distance)), 50.0, rtol=1e-12)
    assert len(r.holdup) == 40
    assert math.isnan(r.pressure_error)
    assert r.end_pressure == pytest.approx(15.3441e6, rel=1e-4)


def test_steps_end_at_the_ends_of_the_pipe_sections() -> None:
    """A step never straddles a change of diameter or inclination."""
    pipe = Pipe(
        (
            PipeSection(length=700.0, inclination=math.radians(40.0), diameter=0.062),
            PipeSection(length=300.0, inclination=math.pi / 2, diameter=0.0759),
            PipeSection(length=1000.0, inclination=math.pi / 2, diameter=0.062),
        )
    )
    for start, pressure in (("inlet", 2.0e7), ("outlet", 1.5e6)):
        r = pressure_traverse(
            pipe, LIVE_OIL, liquid_rate=200.0 / 86400.0, pressure=pressure, start=start,  # type: ignore[arg-type]
            inlet_temperature=350.0, outlet_temperature=300.0,
        )  # fmt: skip
        assert r.status == "ok"
        for junction in (0.0, 700.0, 1000.0, 2000.0):
            assert np.min(np.abs(r.distance - junction)) < 1e-9
        assert np.all(np.diff(r.distance) > 0.0) or np.all(np.diff(r.distance) < 0.0)
        assert r.pressure_error > 0.0


def test_a_tighter_tolerance_costs_steps_and_buys_accuracy() -> None:
    kw: dict[str, Any] = {"liquid_rate": 300.0 / 86400.0, "method": "beggs_brill", **FROM_WELLHEAD}
    runs = [
        pressure_traverse(DEEP_WELL, LIVE_OIL, error_tolerance=tol, **kw)
        for tol in (1e-3, 1e-5, 1e-7)
    ]
    steps = [len(r.holdup) for r in runs]
    estimates = [r.pressure_error for r in runs]
    assert steps[0] < steps[1] < steps[2]
    assert estimates[0] > 10.0 * estimates[1] > 100.0 * estimates[2]
    for r in runs[:2]:
        assert abs(r.end_pressure - runs[2].end_pressure) <= r.pressure_error
    for bad in (0.0, -1e-4, math.nan):
        with pytest.raises(ValueError, match="error_tolerance"):
            pressure_traverse(DEEP_WELL, LIVE_OIL, error_tolerance=bad, **kw)


def test_step_control_stops_where_the_pipe_does_not_allow_the_flow() -> None:
    """Marching with the flow up a well that cannot lift the fluid to the surface.

    The traverse ends where the pressure reaches atmospheric: with step control, within
    a metre; with 50 equal segments, at the last segment end before it.
    """
    kw: dict[str, Any] = {
        "liquid_rate": 100.0 / 86400.0, "pressure": 8.0e6, "start": "inlet",
        "inlet_temperature": 350.0, "outlet_temperature": 300.0, "method": "beggs_brill",
    }  # fmt: skip
    dead = BlackOil(api=30.0, gas_sg=0.7, gor=0.0)
    with pytest.warns(RodliftWarning, match="below atmospheric"):
        chosen = pressure_traverse(DEEP_WELL, dead, **kw)
    with pytest.warns(RodliftWarning, match="below atmospheric"):
        equal = pressure_traverse(DEEP_WELL, dead, segments=50, **kw)
    assert chosen.status == equal.status == "below_atmospheric"
    assert math.isnan(chosen.end_pressure)
    assert math.isnan(equal.end_pressure)
    assert chosen.last_pressure == pytest.approx(101_325.0, rel=0.02)
    assert equal.last_pressure > 2.0 * 101_325.0
    assert equal.distance[-1] <= chosen.distance[-1] <= equal.distance[-1] + 40.0


# --------------------------------------------------------------------------- #
# Methods outside their pipe inclinations (#72)
# --------------------------------------------------------------------------- #
DOWNWARD = Pipe.straight(2000.0, -math.pi / 2, 0.062)


@pytest.mark.parametrize("segments", [30, None])
@pytest.mark.parametrize("method", ["hagedorn_brown_modified", "duns_ros", "orkiszewski"])
def test_downward_traverse_with_a_method_for_wells_says_so_once(
    method: CorrelationName, segments: int | None
) -> None:
    """Oil, water and gas flowing 2,000 m down a tubing, with a method for upward flow.

    The traverse computes, with the status ``"ok"`` as before, and now says once, at the
    line that called it, that the method is outside its inclinations.
    """
    with pytest.warns(CorrelationRangeWarning) as record:
        r = _traverse(pipe=DOWNWARD, start="inlet", p=5.0e6, method=method, segments=segments)
    assert r.status == "ok"
    said = [w for w in record if "was developed for upward flow" in str(w.message)]
    assert len(said) == 1
    assert str(said[0].message) == (
        f"{method} was developed for upward flow in vertical wells and is used here "
        f"{OUTSIDE}, 45° to 90° from the horizontal in the direction of flow"
    )
    assert said[0].filename == __file__
    # Orkiszewski also says where its slug density leaves its bounds, each text once.
    others = [str(w.message) for w in record if w not in said]
    assert len(others) == len(set(others))
    assert all(text.startswith("Orkiszewski: the slug density") for text in others)
    assert others == [] or method == "orkiszewski"


@pytest.mark.parametrize("method", ["beggs_brill", "beggs_brill_palmer", "mukherjee_brill"])
def test_downward_traverse_with_a_method_for_any_inclination_says_nothing(
    method: CorrelationName,
) -> None:
    r = _traverse(pipe=DOWNWARD, start="inlet", p=5.0e6, method=method)
    assert r.status == "ok"
    assert r.end_pressure > 5.0e6


def test_one_section_outside_the_inclinations_is_enough() -> None:
    """A well and its flowline with a method for pipelines: the well is outside."""
    pipe = Pipe(
        (
            PipeSection(length=1500.0, inclination=math.pi / 2, diameter=0.062),
            PipeSection(length=800.0, inclination=0.0, diameter=0.062),
        )
    )
    with pytest.warns(CorrelationRangeWarning) as record:
        r = _traverse(pipe=pipe, start="outlet", method="dukler")
    assert r.status == "ok"
    assert [OUTSIDE in str(w.message) for w in record] == [True]
    # The flowline alone is inside them, level or rising, and outside as it descends.
    line: dict[str, Any] = {"start": "outlet", "method": "dukler"}
    assert _traverse(pipe=Pipe.straight(800.0, 0.0, 0.062), **line).status == "ok"
    rising = Pipe.straight(800.0, math.radians(5.0), 0.062)
    assert _traverse(pipe=rising, **line).status == "ok"
    with pytest.warns(CorrelationRangeWarning, match=OUTSIDE) as record:
        r = _traverse(pipe=Pipe.straight(800.0, math.radians(-5.0), 0.062), **line)
    assert r.status == "ok"
    assert len(record) == 1


def test_traverse_of_liquid_alone_says_nothing_of_the_inclinations() -> None:
    """Without gas the gradient is that of single-phase flow, whatever the method."""
    dead = BlackOil(api=32.0, gas_sg=0.75, gor=0.0, water_cut=0.3)
    r = _traverse(pipe=DOWNWARD, start="inlet", p=5.0e6, method="hagedorn_brown", fluid=dead)
    assert r.status == "ok"
    assert np.all(r.holdup == 1.0)


# --------------------------------------------------------------------------- #
# Beggs & Brill in a steep descent with little liquid (#173)
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("method", ["beggs_brill", "beggs_brill_palmer"])
def test_descending_traverse_where_beggs_brill_leaves_no_holdup(method: CorrelationName) -> None:
    """Gas with little liquid down a line at 30°: the inclination factor is negative.

    The method then has no liquid holdup to give. The traverse goes on with a holdup of
    zero, which leaves the head of the gas and the friction of the no-slip mixture, and
    the method says so.
    """
    fluid = BlackOil(api=45.0, gas_sg=0.7, gor=3000.0, water_cut=0.0)
    pipe = Pipe.straight(500.0, math.radians(-30.0), 0.1)
    with pytest.warns(CorrelationRangeWarning, match="leaves no liquid holdup"):
        r = pressure_traverse(
            pipe, fluid, liquid_rate=20.0 / 86400.0, pressure=3.0e6, start="inlet",
            inlet_temperature=310.0, outlet_temperature=300.0, method=method,
        )  # fmt: skip
    assert r.status == "ok"
    assert r.complete
    assert np.all(r.holdup == 0.0)
    assert np.all(r.elevation_gradient < 0.0)
    assert np.all(r.friction > 0.0)
    # 250 m of gas at about 30 kg/m³ is 0.07 MPa, less the friction.
    assert 0.03e6 < r.end_pressure - 3.0e6 < 0.07e6


# --------------------------------------------------------------------------- #
# Gas that carries traces of liquid (#166)
# --------------------------------------------------------------------------- #
def _wet_gas_well(gor: float, method: CorrelationName = "beggs_brill") -> TraverseResult:
    """2 m³/d of condensate up 2,000 m of 62 mm tubing, 1 MPa at the wellhead."""
    fluid = BlackOil(api=50.0, gas_sg=0.7, gor=gor, water_cut=0.0)
    pipe = Pipe.straight(2000.0, math.pi / 2, 0.062, roughness=4.572e-5)
    return pressure_traverse(
        pipe, fluid, liquid_rate=2.0 / 86400.0, pressure=1.0e6, start="outlet",
        inlet_temperature=350.0, outlet_temperature=300.0, method=method, segments=40,
    )  # fmt: skip


def test_wet_gas_well_keeps_the_mass_of_its_liquid() -> None:
    """Below a liquid fraction of 0.001 the gas carries the liquid: none of the mass is lost.

    The liquid is under 0.1 % of the volume here and 6 % of the mass. The weight of the
    column times the mixture velocity is the mass flux of the well, all along it.
    """
    r = _wet_gas_well(14000.0)
    assert r.status == "ok"
    assert set(r.regime) == {FlowRegime.GAS}
    fraction = r.vsl / (r.vsl + r.vsg)
    assert 0.0007 < float(np.min(fraction)) < float(np.max(fraction)) < 0.001
    np.testing.assert_allclose(r.holdup, fraction, rtol=1e-12)
    oil = 141.5 / (131.5 + 50.0) * WATER_DENSITY_STANDARD  # kg/m³ at standard conditions
    gas = 14000.0 * 0.7 * AIR_DENSITY_STANDARD  # kg of gas per m³ of oil
    assert oil / (oil + gas) == pytest.approx(0.061, abs=1e-3)
    mass_flux = 2.0 / 86400.0 * (oil + gas) / (math.pi / 4.0 * 0.062**2)
    np.testing.assert_allclose(
        r.elevation_gradient / 9.80665 * (r.vsl + r.vsg), mass_flux, rtol=1e-9
    )
    # 0.460 MPa with the gas alone, as it was computed before.
    assert r.end_pressure - 1.0e6 == pytest.approx(0.489e6, abs=1e3)


@pytest.mark.parametrize("method", ["hagedorn_brown_modified", "duns_ros", "eaton"])
def test_wet_gas_well_is_the_same_with_every_method(method: CorrelationName) -> None:
    with warnings.catch_warnings():  # methods for wells in a well, a method for lines in a well
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        r = _wet_gas_well(14000.0, method)
    assert r.end_pressure == _wet_gas_well(14000.0).end_pressure


@pytest.mark.parametrize("method", ["beggs_brill", "hagedorn_brown_modified", "duns_ros"])
def test_wet_gas_well_that_crosses_the_limit_sees_a_step(method: CorrelationName) -> None:
    """Down the well the pressure rises and the liquid fraction with it, through 0.001.

    Below it the gas carries the liquid without slip. Above it the method holds liquid
    back, 50 times what flows in or more, and the gradient is 2 to 4 times as large from
    one segment to the next (*Scope and limitations*, "Gas with traces of liquid").

    With so little liquid the holdup chart of Hagedorn & Brown is left at its start,
    where it gives 0.049 whatever the share of the liquid: the method says so, once.
    """
    if method == "hagedorn_brown_modified":
        with pytest.warns(CorrelationRangeWarning, match="holdup chart starts") as said:
            r = _wet_gas_well(11000.0, method)
        assert len(said) == 1
    else:
        r = _wet_gas_well(11000.0, method)
    assert r.status == "ok"
    # The result runs from the bottom of the well up: read it from the wellhead down.
    down = slice(None, None, -1)
    gas_end = [regime is FlowRegime.GAS for regime in r.regime[down]]
    last = gas_end.index(False) - 1  # the last segment below the limit, from the wellhead
    assert last == 15
    assert not any(gas_end[last + 1 :])
    fraction = (r.vsl / (r.vsl + r.vsg))[down]
    holdup = r.holdup[down]
    assert fraction[last] < 0.001 < fraction[last + 1]
    assert holdup[last] == pytest.approx(fraction[last], rel=1e-12)
    assert holdup[last + 1] > 40.0 * fraction[last + 1]
    total = (r.friction + r.elevation_gradient + r.acceleration)[down]
    assert 2.0 < total[last + 1] / total[last] < 4.5


def test_a_traverse_through_the_jump_of_the_z_factor_passes_its_warning_on() -> None:
    """A gas of gravity 1.2 at 30 °C, which crosses 4.52 MPa in the well (#267).

    The traverse says what the z-factor says, once, and nothing more.
    """
    fluid = BlackOil(api=45.0, gas_sg=1.2, gor=400.0)
    with warnings.catch_warnings(record=True) as said:
        warnings.simplefilter("always")
        result = pressure_traverse(
            Pipe.vertical_well(depth=1000.0, diameter=0.062), fluid, liquid_rate=50 / 86400,
            pressure=3.0e6, start="outlet", inlet_temperature=303.0, outlet_temperature=303.0,
        )  # fmt: skip
    assert result.status == "ok"
    assert float(np.min(result.pressure)) < 4.5e6 < result.end_pressure
    assert [str(w.message) for w in said] == [gas._DAK_THREE_DENSITIES]


@pytest.mark.parametrize("segments", [None, 40, 200])
@pytest.mark.parametrize(
    ("method", "rate", "expected"),
    [
        ("eaton", 0.5, "Eaton friction-chart abscissa {} is below the chart, which starts at 4000"),
        ("eaton", 2000.0, "Eaton friction-chart abscissa {} is above the chart, which ends at 2e6"),
        ("lockhart_martinelli", 2000.0, "Martinelli parameter X = {} is above the Lockhart"),
    ],
)
def test_a_traverse_says_once_where_it_is_outside_a_chart(
    method: str, rate: float, expected: str, segments: int | None
) -> None:
    """With the range of what it read, whatever the number of its steps (issue #427)."""
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=60.0, water_cut=0.10)
    well = Pipe.vertical_well(depth=1500.0, diameter=2.441 * u.INCH)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        found = pressure_traverse(
            well, fluid, liquid_rate=rate * u.M3_PER_DAY, pressure=0.5e6, start="outlet",
            inlet_temperature=343.15, outlet_temperature=298.15, method=method, segments=segments,
        )  # fmt: skip
    assert found.ok
    said = [
        str(each.message) for each in caught if issubclass(each.category, CorrelationRangeWarning)
    ]
    before, after = expected.split("{}")
    ranges = [each for each in said if each.startswith(before) and after in each]
    assert len(ranges) == 1
    low, high = map(float, ranges[0].removeprefix(before).split(after)[0].split(" to "))
    assert low < high
    assert len({re.sub(r"[-+.e0-9]+", "0", each) for each in said}) == len(said) <= 3


# --------------------------------------------------------------------------- #
# A laboratory table along a pipe whose temperature changes (issue #532)
# --------------------------------------------------------------------------- #
def _tabled(temperature: float | None, **changes: Any) -> BlackOil:
    """FLUID with a table of its own Rs and Bo at the temperature of the bottom of the well."""
    pb = float(FLUID.bubble_point(T_IN))
    rows = FLUID.properties(np.linspace(0.1e6, pb, 60), T_IN)
    table = PVTTable(
        pressure=tuple(np.linspace(0.1e6, pb, 60).tolist()),
        rs=tuple(np.asarray(rows.rs).tolist()),
        bo=tuple(np.asarray(rows.bo).tolist()),
        bubble_point=pb,
        temperature=temperature,
    )
    return dataclasses.replace(FLUID, pvt_table=table, **changes)


@pytest.mark.parametrize("segments", [None, 30])
def test_a_table_without_a_temperature_is_reported_once_along_a_well(
    segments: int | None,
) -> None:
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        as_it_is = _traverse(fluid=_tabled(None), segments=segments, start="outlet")
    assert [w.category for w in record] == [RodliftWarning]
    assert [w.filename for w in record] == [__file__]
    assert str(record[0].message) == (
        "the PVT table of the fluid has no temperature, and its Rs, Bo and bubble point were "
        "used as they are all along a pipe whose temperature changes by 50 K, while an oil that "
        "cools shrinks and holds more gas: give the table the temperature of its sample, "
        "PVTTable(..., temperature=...)"
    )
    # With its temperature the table is the fluid that it was made from, and nothing is said.
    expected = _traverse(segments=segments, start="outlet").end_pressure
    moved = _traverse(fluid=_tabled(T_IN), segments=segments, start="outlet").end_pressure
    assert moved == pytest.approx(expected, rel=1e-4)
    assert as_it_is.end_pressure < 0.985 * expected


def test_when_a_table_without_a_temperature_is_not_reported() -> None:
    """A warning is an error here: where the temperature changes by 10 K or less, and for
    water alone, which is a fluid with a hundred-thousandth of oil at most."""
    _traverse(fluid=_tabled(None), start="outlet", outlet_temperature=T_IN - 10.0)
    with pytest.raises(RodliftWarning, match=r"changes by 10\.1 K"):
        _traverse(fluid=_tabled(None), start="outlet", outlet_temperature=T_IN - 10.1)
    for water_cut in (1.0 - 1e-5, 1.0):
        _traverse(fluid=_tabled(None, water_cut=water_cut), start="outlet")
    with pytest.raises(RodliftWarning, match=r"has no temperature"):
        _traverse(fluid=_tabled(None, water_cut=1.0 - 2e-5), start="outlet")


@pytest.mark.stored_output
def test_an_oil_is_one_percent_denser_10_k_below_the_temperature_of_its_table() -> None:
    """What the limit of the report is worth: a table as it is misses this."""
    fluid = _tabled(T_IN)
    warm, cool = (float(fluid.properties(5e6, t).oil_density) for t in (T_IN, T_IN - 10.0))
    assert cool / warm - 1.0 == pytest.approx(0.009, abs=1e-3)
