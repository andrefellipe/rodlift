"""A correlation and a temperature profile of the user's (#79)."""

from __future__ import annotations

import math
import warnings
from collections.abc import Iterator
from typing import Any

import numpy as np
import pytest

from rodlift.exceptions import CorrelationRangeWarning, InvalidInputError, UnitsWarning
from rodlift.flow import (
    FlowState,
    GradientResult,
    available_correlations,
    correlation_limits,
    get_correlation,
    pressure_gradient,
    register_correlation,
    required_inputs,
    unregister_correlation,
)
from rodlift.flow.correlations import _REGISTERED
from rodlift.flow.correlations.beggs_brill import beggs_brill
from rodlift.nodal import tubing_outflow
from rodlift.pvt import BlackOil
from rodlift.rodpump import SimulationOptions
from rodlift.traverse import Pipe, TemperatureProfile, pressure_traverse

G = 9.80665
FLUID = BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3)
WELL = Pipe.vertical_well(1500.0, 0.062)
TRAVERSE: dict[str, Any] = {
    "liquid_rate": 300 / 86400,
    "pressure": 1.5e6,
    "start": "outlet",
    "segments": 20,
}
ENDS: dict[str, Any] = {"inlet_temperature": 350.0, "outlet_temperature": 300.0}


def state(**changes: Any) -> FlowState:
    fields: dict[str, Any] = {
        "vsl": 1.0, "vsg": 2.0, "rho_l": 850.0, "rho_g": 60.0, "mu_l": 2e-3, "mu_g": 1.5e-5,
        "sigma": 0.025, "diameter": 0.0762, "pressure": 8e6,
    }  # fmt: skip
    return FlowState(**{**fields, **changes})


def no_slip(s: FlowState) -> GradientResult:
    """A homogeneous model without friction."""
    return GradientResult(
        friction=0.0,
        elevation=s.rho_ns * G * math.sin(s.inclination),
        acceleration=0.0,
        holdup=s.no_slip_holdup,
    )


def handed_on(s: FlowState) -> GradientResult:
    """Beggs and Brill, as a function that the package does not know."""
    return beggs_brill(s)


@pytest.fixture(autouse=True)
def _clean_registry() -> Iterator[None]:
    yield
    _REGISTERED.clear()


# --- correlations ----------------------------------------------------------------------


def test_a_registered_correlation_is_one_of_the_correlations() -> None:
    builtin = available_correlations()
    register_correlation("no_slip", no_slip)
    assert available_correlations() == [*builtin, "no_slip"]
    assert get_correlation("no_slip") is no_slip
    assert required_inputs("no_slip") == ()
    assert correlation_limits("no_slip").inclination == (-math.pi / 2, math.pi / 2)
    expected = (850.0 / 3 + 60.0 * 2 / 3) * G
    assert pressure_gradient(state(), method="no_slip").total == pytest.approx(expected)
    unregister_correlation("no_slip")
    assert available_correlations() == builtin
    with pytest.raises(InvalidInputError, match="unknown correlation 'no_slip'"):
        pressure_gradient(state(), method="no_slip")


def test_a_registered_correlation_in_a_traverse_and_an_outflow_curve() -> None:
    """One that hands the state to Beggs and Brill gives what the name gives."""
    register_correlation("mine", handed_on)
    by_name = pressure_traverse(WELL, FLUID, method="beggs_brill", **TRAVERSE, **ENDS)
    mine = pressure_traverse(WELL, FLUID, method="mine", **TRAVERSE, **ENDS)
    assert np.array_equal(mine.pressure, by_name.pressure)
    assert mine.regime == by_name.regime
    outflow = tubing_outflow(
        WELL, FLUID, wellhead_pressure=1.5e6, bottomhole_temperature=350.0,
        surface_temperature=300.0, method="mine", segments=20,
    )  # fmt: skip
    assert outflow(300 / 86400) == by_name.end_pressure
    assert SimulationOptions(tubing_correlation="mine").tubing_correlation == "mine"


def test_a_function_as_the_method() -> None:
    expected = pressure_gradient(state(), method="beggs_brill")
    # One of the package's own is the correlation of that name.
    assert pressure_gradient(state(), method=beggs_brill) == expected
    with pytest.warns(CorrelationRangeWarning, match="hagedorn_brown was developed for"):
        pressure_gradient(state(inclination=0.0), method=get_correlation("hagedorn_brown"))
    # One of the user's that was not registered: at any inclination, without a word.
    down = pressure_gradient(state(inclination=-math.pi / 2), method=no_slip)
    assert down.elevation < 0.0
    traverse = pressure_traverse(WELL, FLUID, method=no_slip, **TRAVERSE, **ENDS)
    assert traverse.ok
    assert np.all(traverse.friction == 0.0)

    class Model:
        def __call__(self, s: FlowState) -> GradientResult:
            return no_slip(s)

    assert pressure_gradient(state(), method=Model()).total == pytest.approx(
        pressure_gradient(state(), method=no_slip).total
    )


def test_what_was_registered_holds_for_the_function_too() -> None:
    register_correlation(
        "no_slip", no_slip, inclination=(0.0, math.pi / 2), developed_for="upward flow in tests"
    )
    text = (
        "no_slip was developed for upward flow in tests and is used here outside its range "
        "of pipe inclinations, 0° to 90° from the horizontal"
    )
    for method in ("no_slip", no_slip):
        with pytest.warns(CorrelationRangeWarning, match=text) as record:
            pressure_gradient(state(inclination=-0.5), method=method)
        assert [w.filename for w in record] == [__file__]
    assert correlation_limits("no_slip").developed_for == "upward flow in tests"
    assert math.isfinite(pressure_gradient(state(inclination=0.5), method="no_slip").total)
    # A traverse says it once for the pipe.
    descending = Pipe.straight(500.0, -0.5, 0.062)
    with pytest.warns(CorrelationRangeWarning, match=text) as record:
        pressure_traverse(
            descending, FLUID, liquid_rate=300 / 86400, pressure=5e6, segments=10, method="no_slip",
            **ENDS,
        )  # fmt: skip
    assert len(record) == 1


def test_one_phase_does_not_reach_the_function() -> None:
    def never(s: FlowState) -> GradientResult:
        raise AssertionError(s)

    register_correlation("never", never)
    assert math.isfinite(pressure_gradient(state(vsg=0.0), method="never").total)
    assert math.isfinite(pressure_gradient(state(vsl=0.0), method=never).total)


def test_what_the_function_needs_is_checked_before_it() -> None:
    seen: list[FlowState] = []

    def recording(s: FlowState) -> GradientResult:
        seen.append(s)
        return no_slip(s)

    register_correlation(
        "needy", recording, required_inputs=("temperature", "liquid_sg_standard"), segment_ends=True
    )
    assert required_inputs("needy") == ("temperature", "liquid_sg_standard")
    with pytest.raises(
        InvalidInputError, match=r"^needy needs temperature and liquid_sg_standard of the FlowState"
    ):
        pressure_gradient(state(), method="needy")
    with pytest.raises(InvalidInputError, match=r"^needy needs liquid_sg_standard of the"):
        pressure_gradient(state(temperature=330.0), method=recording)
    complete = state(temperature=330.0, liquid_sg_standard=0.9)
    with pytest.raises(InvalidInputError, match="the acceleration term of needy is computed"):
        pressure_gradient(
            FlowState(**{**_fields(complete), "segment_length": 10.0}), method="needy"
        )
    assert not seen
    assert math.isfinite(pressure_gradient(complete, method="needy").total)
    assert len(seen) == 1
    # A traverse builds complete states, with the two ends of every segment.
    seen.clear()
    pressure_traverse(WELL, FLUID, method="needy", **TRAVERSE, **ENDS)
    assert seen
    for s in seen:
        assert s.upstream is not None
        assert s.downstream is not None
        assert s.segment_length == pytest.approx(75.0)
        assert s.temperature is not None
        assert s.liquid_sg_standard is not None


def _fields(s: FlowState) -> dict[str, Any]:
    names = ("vsl", "vsg", "rho_l", "rho_g", "mu_l", "mu_g", "sigma", "diameter", "pressure")
    optional = ("temperature", "liquid_sg_standard")
    return {name: getattr(s, name) for name in (*names, *optional)}


def test_what_the_function_returns_is_checked() -> None:
    register_correlation("number", lambda s: 1234.5)  # type: ignore[arg-type, return-value]
    with pytest.raises(
        InvalidInputError, match=r"the correlation number returned float, not a rodlift.flow"
    ):
        pressure_gradient(state(), method="number")


def test_what_cannot_be_registered() -> None:
    with pytest.raises(InvalidInputError, match="letters, digits and underscores, got 'my model'"):
        register_correlation("my model", no_slip)
    with pytest.raises(InvalidInputError, match="letters, digits and underscores, got 3"):
        register_correlation(3, no_slip)  # type: ignore[arg-type]
    with pytest.raises(InvalidInputError, match="beggs_brill is a correlation of rodlift"):
        register_correlation("beggs_brill", no_slip, replace=True)
    with pytest.raises(InvalidInputError, match="function must be callable, got str"):
        register_correlation("text", "no_slip")  # type: ignore[arg-type]
    for bad in ((1.0, 0.5), (-2.0, 1.0), (0.0, 2.0), (math.nan, 1.0)):
        with pytest.raises(InvalidInputError, match="inclination must be a lowest and a highest"):
            register_correlation("bad", no_slip, inclination=bad)
    for angles in (1.0, (0.0,), (0.0, 0.5, 1.0), "0, 1"):  # not two angles (#287)
        with pytest.raises(InvalidInputError, match="inclination must be a lowest and a highest"):
            register_correlation("bad", no_slip, inclination=angles)  # type: ignore[arg-type]
    with pytest.raises(InvalidInputError, match=r"required_inputs must be among .*; got 'vsl'"):
        register_correlation("bad", no_slip, required_inputs=("temperature", "vsl"))
    assert "bad" not in available_correlations()
    register_correlation("taken", no_slip)
    with pytest.raises(InvalidInputError, match="already registered as 'taken': pass replace=True"):
        register_correlation("taken", beggs_brill)
    register_correlation("taken", handed_on, replace=True)
    assert get_correlation("taken") is not no_slip
    with pytest.raises(InvalidInputError, match="no correlation was registered as 'beggs_brill'"):
        unregister_correlation("beggs_brill")
    with pytest.raises(InvalidInputError, match="no correlation was registered as 'nobody'"):
        unregister_correlation("nobody")


def test_what_is_not_a_method() -> None:
    register_correlation("mine", no_slip)
    with pytest.raises(InvalidInputError, match=r"unknown correlation 'nobody'; valid: .*, mine$"):
        pressure_gradient(state(), method="nobody")
    with pytest.raises(InvalidInputError, match="a function of a FlowState, got int"):
        pressure_gradient(state(), method=3)  # type: ignore[arg-type]
    # Refused before the march, also where the flow is of one phase.
    with pytest.raises(InvalidInputError, match="unknown correlation 'nobody'"):
        pressure_traverse(WELL, FLUID, method="nobody", **TRAVERSE, **ENDS)


# --- temperature profile ---------------------------------------------------------------


def test_a_function_as_the_temperature_profile() -> None:
    """In a vertical well the surroundings of the two temperatures are linear in the distance."""
    by_ends = pressure_traverse(WELL, FLUID, **TRAVERSE, **ENDS)

    def linear(distance: float) -> float:
        return 350.0 - 50.0 * distance / 1500.0

    given = pressure_traverse(WELL, FLUID, temperature_profile=linear, **TRAVERSE)
    assert np.allclose(given.temperature, by_ends.temperature, rtol=1e-12)
    assert given.end_pressure == pytest.approx(by_ends.end_pressure, rel=1e-9)
    # A profile of the package, built by hand, is such a function.
    profile = TemperatureProfile(inlet_temperature=350.0, outlet_temperature=300.0, length=1500.0)
    built = pressure_traverse(WELL, FLUID, temperature_profile=profile, **TRAVERSE)
    assert np.allclose(built.temperature, by_ends.temperature, rtol=1e-12)


def test_a_measured_temperature_log() -> None:
    depth = np.array([0.0, 400.0, 900.0, 1500.0])  # from the surface
    measured = np.array([305.0, 322.0, 338.0, 349.0])

    def log(distance: float) -> float:  # the inlet of the well is its bottom
        return float(np.interp(1500.0 - distance, depth, measured))

    found = pressure_traverse(WELL, FLUID, temperature_profile=log, **TRAVERSE)
    assert found.ok
    assert found.temperature[0] == 349.0
    assert found.temperature[-1] == 305.0
    assert np.array_equal(found.temperature, [log(float(s)) for s in found.distance])
    # The traverse that chooses its steps asks for the temperature between the nodes too.
    adaptive = pressure_traverse(
        WELL, FLUID, temperature_profile=log, **{**TRAVERSE, "segments": None}
    )
    assert adaptive.end_pressure == pytest.approx(found.end_pressure, rel=2e-3)


def test_the_profile_or_the_two_temperatures() -> None:
    def linear(distance: float) -> float:
        return 350.0 - 50.0 * distance / 1500.0

    with pytest.raises(InvalidInputError, match=r"or temperature_profile$"):
        pressure_traverse(WELL, FLUID, **TRAVERSE)
    with pytest.raises(InvalidInputError, match=r"or temperature_profile$"):
        pressure_traverse(WELL, FLUID, inlet_temperature=350.0, **TRAVERSE)
    with pytest.raises(InvalidInputError, match="not both: the profile is the temperature"):
        pressure_traverse(
            WELL, FLUID, temperature_profile=linear, outlet_temperature=300.0, **TRAVERSE
        )
    with pytest.raises(
        InvalidInputError, match="'shiu_beggs' is not used with temperature_profile"
    ):
        pressure_traverse(
            WELL, FLUID, temperature_profile=linear, temperature_model="shiu_beggs", **TRAVERSE
        )
    with pytest.raises(InvalidInputError, match=r"must be a function of the distance.*got float"):
        pressure_traverse(WELL, FLUID, temperature_profile=330.0, **TRAVERSE)  # type: ignore[arg-type]


@pytest.mark.parametrize("bad", [math.nan, -5.0, 0.0, math.inf, "warm", None])
def test_what_a_profile_returns_is_checked(bad: Any) -> None:
    with pytest.raises(InvalidInputError, match=r"temperature_profile returned .* at 0 m from"):
        pressure_traverse(WELL, FLUID, temperature_profile=lambda distance: bad, **TRAVERSE)

    def breaks_on_the_way(distance: float) -> Any:
        return 330.0 if distance in (0.0, 1500.0) else bad

    with pytest.raises(
        InvalidInputError, match=r"temperature_profile returned .* m from the inlet"
    ):
        pressure_traverse(WELL, FLUID, temperature_profile=breaks_on_the_way, **TRAVERSE)


def test_a_profile_in_celsius_is_reported() -> None:
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        pressure_traverse(
            WELL, FLUID, temperature_profile=lambda distance: 80.0 - 0.03 * distance, **TRAVERSE
        )
    said = [str(w.message).split(" = ")[0] for w in record if issubclass(w.category, UnitsWarning)]
    # Once for each end of the pipe, before what the fluid says of its own temperatures.
    assert said[:2] == ["temperature_profile at the inlet", "temperature_profile at the outlet"]
    assert said.count("temperature_profile at the inlet") == 1
