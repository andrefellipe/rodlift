"""A correlation and a temperature profile of the user's (#79)."""

from __future__ import annotations

import dataclasses
import math
import warnings
from collections.abc import Callable, Iterator
from typing import Any

import numpy as np
import pytest
from hypothesis import example, given
from hypothesis import strategies as st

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


def returning(**changes: Any) -> Callable[[FlowState], GradientResult]:
    """A correlation that returns the result of ``no_slip`` with ``changes``."""

    def changed(s: FlowState) -> GradientResult:
        return dataclasses.replace(no_slip(s), **changes)

    return changed


# What a function of the user's returns that no correlation could (#297): the field named
# in the message, and the start of what it says.
NOT_A_RESULT: dict[str, tuple[dict[str, Any], str]] = {
    "NaN everywhere": (
        {"friction": math.nan, "elevation": math.nan, "acceleration": math.nan,
         "holdup": math.nan},
        "a friction of nan Pa/m: a GradientResult holds one finite number",
    ),
    "NaN holdup": ({"holdup": math.nan}, "a holdup of nan: a GradientResult holds"),
    "infinite friction": ({"friction": math.inf}, "a friction of inf Pa/m"),
    "infinite elevation": ({"elevation": -math.inf}, "an? elevation of -inf Pa/m"),
    "NaN acceleration": ({"acceleration": math.nan}, "an? acceleration of nan Pa/m"),
    "arrays": ({"friction": np.array([1.0, 2.0])}, r"a friction of array\(\[1., 2.\]\)"),
    "an array of one": ({"elevation": np.array([1.0])}, r"an elevation of array\(\[1.\]\)"),
    "text": ({"friction": "10"}, "a friction of '10' Pa/m"),
    "None": ({"holdup": None}, "a holdup of None"),
    "a holdup above 1": ({"holdup": 1.2}, "a holdup of 1.2: the holdup is the fraction"),
    "a negative holdup": ({"holdup": -0.1}, "a holdup of -0.1: the holdup is the fraction"),
    "a negative friction": ({"friction": -10.0}, "a friction of -10.0 Pa/m: friction is a loss"),
    "a regime that is text": ({"regime": "slug"}, "a regime of 'slug': a GradientResult holds a"),
    "a critical flow that is text": ({"critical_flow": "no"}, "a critical_flow of 'no': a Gra"),
}  # fmt: skip


@pytest.mark.parametrize("case", NOT_A_RESULT)
def test_a_result_that_no_correlation_could_give_is_refused(case: str) -> None:
    """It went on into the traverse: NaN, arrays or text in the fields (#297)."""
    changes, said = NOT_A_RESULT[case]
    mine = returning(**changes)
    register_correlation("mine", mine)
    for method in ("mine", mine):
        with pytest.raises(InvalidInputError, match=f"^the correlation mine returned {said}"):
            pressure_gradient(state(), method=method)
    with pytest.raises(InvalidInputError, match=r"^the correlation mine returned"):
        pressure_traverse(WELL, FLUID, method="mine", **TRAVERSE, **ENDS)
    unregister_correlation("mine")
    # Not registered, it is named by its own name.
    with pytest.raises(InvalidInputError, match=r"^the correlation changed returned"):
        pressure_gradient(state(), method=mine)


@pytest.mark.parametrize(
    "changes",
    [
        {"friction": np.float32(10.0), "holdup": np.float64(0.5)},
        {"elevation": np.array(5000.0), "acceleration": 0},
        {"critical_flow": np.True_},
        {"holdup": np.float16(1.0)},
    ],
)
def test_numbers_of_numpy_in_a_result_are_taken_as_floats(changes: dict[str, Any]) -> None:
    result = pressure_gradient(state(), method=returning(**changes))
    for field in ("friction", "elevation", "acceleration", "holdup"):
        assert type(getattr(result, field)) is float
    assert type(result.critical_flow) is bool
    for field, value in changes.items():
        assert getattr(result, field) == value


finite = st.floats(allow_nan=True, allow_infinity=True, width=64)


@given(friction=finite, elevation=finite, acceleration=finite, holdup=finite)
@example(friction=0.0, elevation=-3000.0, acceleration=-5.0, holdup=0.0)
@example(friction=0.0, elevation=0.0, acceleration=0.0, holdup=1.0)
@example(friction=-0.0, elevation=0.0, acceleration=0.0, holdup=-0.0)
@example(friction=-5e-324, elevation=0.0, acceleration=0.0, holdup=0.5)
@example(friction=1.0, elevation=0.0, acceleration=0.0, holdup=1.0000000000000002)
def test_a_result_is_taken_exactly_when_a_correlation_could_give_it(
    friction: float, elevation: float, acceleration: float, holdup: float
) -> None:
    """Finite terms, a friction that is not negative and a holdup from 0 to 1: as the
    correlations of the package give, and as it was returned."""
    given_back = GradientResult(
        friction=friction, elevation=elevation, acceleration=acceleration, holdup=holdup
    )

    def mine(s: FlowState) -> GradientResult:
        return given_back

    could = (
        all(math.isfinite(v) for v in (friction, elevation, acceleration, holdup))
        and friction >= 0.0
        and 0.0 <= holdup <= 1.0
    )
    try:
        result = pressure_gradient(state(), method=mine)
    except InvalidInputError:
        assert not could
    else:
        assert could
        assert result is given_back


def test_a_function_has_one_name() -> None:
    """Passed itself as ``method=``, a function is the correlation of its name, with its
    limits: a second name would give it the limits of the first (#297)."""
    register_correlation("upward", no_slip, inclination=(0.0, math.pi / 2))
    with pytest.raises(
        InvalidInputError,
        match=r"^no_slip is registered as 'upward' already, .* register a wrapper, such as "
        r"lambda state: no_slip\(state\)",
    ):
        register_correlation("anywhere", no_slip)
    assert "anywhere" not in available_correlations()
    register_correlation("upward", no_slip, inclination=(0.0, 1.0), replace=True)  # itself

    def anywhere(s: FlowState) -> GradientResult:
        return no_slip(s)

    register_correlation("anywhere", anywhere)
    with pytest.warns(CorrelationRangeWarning, match="^upward was developed for"):
        pressure_gradient(state(inclination=-0.5), method=no_slip)
    unregister_correlation("upward")
    register_correlation("anywhere_too", no_slip)


@pytest.mark.parametrize("name", ["beggs_brill", "hagedorn_brown", "dukler"])
def test_a_function_of_the_package_keeps_its_name(name: str) -> None:
    """Registered under a name of the user's, the function of ``beggs_brill`` passed itself
    took that name and its limits (#297)."""
    own = get_correlation(name)
    with pytest.raises(
        InvalidInputError,
        match=rf"^{name} is the correlation '{name}' of rodlift: choose it by that name, or "
        rf"for other limits register a wrapper, such as lambda state: {name}\(state\)",
    ):
        register_correlation("mine", own, inclination=(0.0, 0.1))

    def wrapper(s: FlowState) -> GradientResult:
        return own(s)

    register_correlation("mine", wrapper, inclination=(0.0, 0.1))
    inside = state(inclination=correlation_limits(name).inclination[1])
    assert pressure_gradient(inside, method=own) == pressure_gradient(inside, method=name)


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
    for names in ("temperature", "z", None, {"z"}, 3):  # not a tuple or a list (#297)
        with pytest.raises(
            InvalidInputError,
            match=r"required_inputs must be a tuple or a list .*\('temperature',\)",
        ):
            register_correlation("bad", no_slip, required_inputs=names)  # type: ignore[arg-type]
    with pytest.raises(InvalidInputError, match=r"required_inputs must be among .*; got 3"):
        register_correlation("bad", no_slip, required_inputs=["z", 3])  # type: ignore[list-item]
    for words in (3, None, ("upward", "flow")):
        with pytest.raises(InvalidInputError, match="developed_for must be text"):
            register_correlation("bad", no_slip, developed_for=words)  # type: ignore[arg-type]
    for flag in ("segment_ends", "replace"):
        for value in ("no", 1, None):
            options: dict[str, Any] = {flag: value}
            with pytest.raises(InvalidInputError, match=f"{flag} must be True or False"):
                register_correlation("bad", no_slip, **options)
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
    steps: dict[str, Any] = {**TRAVERSE, "segments": None}
    adaptive = pressure_traverse(WELL, FLUID, temperature_profile=log, **steps)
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
