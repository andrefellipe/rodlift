"""The functions of one correlation check the state they are given (issue #272).

Getting started and the scope page say that rodlift reports an input that looks like the
wrong units with a :class:`~rodlift.exceptions.UnitsWarning` and refuses a non-physical one
with :class:`~rodlift.exceptions.InvalidInputError`. The fluid model did both, and the
public functions of :mod:`rodlift.pvt.oil`, ``gas``, ``water`` and ``liquid`` neither.

Each function is called here with a valid state, then with a temperature in °C, a pressure
in psi, and a pressure, temperature or gravity that is not positive; a function of a
water fraction, with one outside 0 to 1 (issue #337). The functions are
found from the ``__all__`` of the four modules: a new one fails
:func:`test_every_function_of_one_correlation_is_called_here` until ``VALUES`` holds its
arguments.
"""

from __future__ import annotations

import contextlib
import inspect
import math
import warnings
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from rodlift import units
from rodlift.exceptions import InvalidInputError, RodliftError, UnitsWarning
from rodlift.pvt import BlackOil, Correlations, gas, liquid, oil, water

MODULES = (oil, gas, water, liquid)

# A valid value of every argument that a function of the four modules needs.
VALUES: dict[str, float] = {
    "pressure": 8e6,
    "bubble_point": 6e6,
    "temperature": 350.0,
    "api": 35.0,
    "gas_sg": 0.8,
    "rs": 50.0,
    "z": 0.9,
    "dead_viscosity": 5e-3,
    "saturated_viscosity": 1e-3,
    "water_sg": 1.05,
    "water_fraction": 0.3,
    "oil_viscosity": 2e-3,
    "water_viscosity": 5e-4,
    "ppr": 2.0,
    "tpr": 1.5,
}

# The arguments of the state, and a value of each in the units that are easy to give by
# mistake: a pressure of 1,160 psi (8 MPa) and a temperature of 80 °C (353 K).
PRESSURES = ("pressure", "bubble_point")
TEMPERATURES = ("temperature",)
GRAVITIES = ("api", "gas_sg")
OTHER_UNITS = dict.fromkeys(PRESSURES, 1160.0) | dict.fromkeys(TEMPERATURES, 80.0)


def _functions() -> dict[str, Callable[..., Any]]:
    return {
        f"{module.__name__.rpartition('.')[2]}.{name}": getattr(module, name)
        for module in MODULES
        for name in module.__all__
        if inspect.isfunction(getattr(module, name))
    }


FUNCTIONS = _functions()


def _needed(function: Callable[..., Any]) -> list[str]:
    return [
        name
        for name, parameter in inspect.signature(function).parameters.items()
        if parameter.default is inspect.Parameter.empty
    ]


def _call(name: str, **passed: Any) -> Any:
    function = FUNCTIONS[name]
    return function(**({argument: VALUES[argument] for argument in _needed(function)} | passed))


def _cases(arguments: tuple[str, ...]) -> list[tuple[str, str]]:
    return [
        (name, argument)
        for name, function in FUNCTIONS.items()
        for argument in _needed(function)
        if argument in arguments
    ]


STATE = _cases(PRESSURES + TEMPERATURES + GRAVITIES)
UNITS = _cases(PRESSURES + TEMPERATURES)


def _kernels() -> dict[str, Callable[..., Any]]:
    """The kernels that the package calls in place of a public function, by its name."""
    found: dict[str, Callable[..., Any]] = {}
    for name, function in FUNCTIONS.items():
        kernel = getattr(inspect.getmodule(function), f"_{function.__name__}", None)
        if kernel is not None and list(inspect.signature(kernel).parameters) == list(
            inspect.signature(function).parameters
        ):
            found[name] = kernel
    return found


KERNELS = _kernels()


def test_every_function_of_one_correlation_is_called_here() -> None:
    missing = {
        name: [argument for argument in _needed(function) if argument not in VALUES]
        for name, function in FUNCTIONS.items()
    }
    assert {name: arguments for name, arguments in missing.items() if arguments} == {}
    # Every function that takes a pressure, a temperature or an oil or gas gravity.
    assert {name for name, _ in STATE} == set(FUNCTIONS) - {
        "gas.z_factor_dranchuk_abou_kassem",  # reduced pressure and temperature
        "oil.live_oil_viscosity",
        "liquid.liquid_viscosity",
        "water.salinity_ppm",  # its gravity is refused below 1 (#273)
    }
    # The functions that the fluid model and the rod pump evaluate through a kernel.
    assert sorted(KERNELS) == [
        "gas.gas_density",
        "gas.gas_fvf",
        "gas.gas_viscosity_lee",
        "liquid.gas_oil_surface_tension",
        "liquid.gas_water_surface_tension",
        "liquid.liquid_surface_tension",
        "oil.bubble_point_pressure",
        "oil.dead_oil_viscosity",
        "oil.dissolved_gas_sg_katz",
        "oil.oil_compressibility",
        "oil.saturated_oil_fvf",
        "oil.solution_gor",
        "oil.undersaturated_oil_viscosity",
        "water.water_fvf",
    ]


@pytest.mark.parametrize("name", sorted(FUNCTIONS))
def test_the_valid_call_is_valid(name: str) -> None:
    """Warnings are errors in the suite: the valid state reports nothing."""
    result = _call(name)
    values = result if isinstance(result, tuple) else (result,)
    assert all(math.isfinite(float(value)) for value in values)


@pytest.mark.parametrize("shape", ["one number", "in an array"])
@pytest.mark.parametrize(("name", "argument"), UNITS)
def test_a_state_in_other_units_is_reported_first(name: str, argument: str, shape: str) -> None:
    wrong = OTHER_UNITS[argument]
    passed = wrong if shape == "one number" else np.array([VALUES[argument], wrong])
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        # A state in other units may also be beyond what the method allows.
        with contextlib.suppress(RodliftError):
            _call(name, **{argument: passed})
    assert record
    first = record[0]
    assert first.category is UnitsWarning
    assert str(first.message).startswith(f"{argument} = {wrong:.4g} ")
    assert first.filename == __file__


@pytest.mark.parametrize("value", [0.0, -1.0, -math.inf])
@pytest.mark.parametrize(("name", "argument"), STATE)
def test_a_state_that_is_not_positive_is_refused(name: str, argument: str, value: float) -> None:
    for passed in (value, np.array([VALUES[argument], value])):
        with pytest.raises(InvalidInputError, match=rf"^{argument} must be positive"):
            _call(name, **{argument: passed})


@pytest.mark.parametrize(("name", "argument"), STATE)
def test_a_missing_state_is_taken(name: str, argument: str) -> None:
    """NaN is a value that is not known, which the functions carry to their result."""
    result = _call(name, **{argument: np.array([VALUES[argument], math.nan])})
    values = result if isinstance(result, tuple) else (result,)
    for value in values:
        assert np.isfinite(value[0])
        assert np.isnan(value[1])


FRACTIONS = _cases(("water_fraction",))


def test_the_functions_of_a_water_fraction() -> None:
    assert {name for name, _ in FRACTIONS} == {
        "liquid.liquid_surface_tension",
        "liquid.liquid_viscosity",
    }


@pytest.mark.parametrize("value", [-0.5, -1e-12, 1.0 + 1e-12, 1.5, math.inf, math.nan])
@pytest.mark.parametrize(("name", "argument"), FRACTIONS)
def test_a_water_fraction_outside_zero_and_one_is_refused(
    name: str, argument: str, value: float
) -> None:
    """A mixture of the two liquids is not extrapolated beyond them (#337)."""
    for passed in (value, np.array([VALUES[argument], value])):
        with pytest.raises(InvalidInputError, match=rf"^{argument} must be within \[0, 1\]$"):
            _call(name, **{argument: passed})


@pytest.mark.parametrize("shape", ["one number", "in an array"])
def test_the_surface_tension_at_the_ends_of_the_water_fraction(shape: str) -> None:
    """A water fraction of 0 is the oil alone, and one of 1 the water alone."""
    p, t, api = VALUES["pressure"], VALUES["temperature"], VALUES["api"]
    fractions: Any = (0.0, 1.0) if shape == "one number" else (np.array([0.0, 1.0]),)
    tensions = np.hstack([liquid.liquid_surface_tension(p, t, api, f) for f in fractions])
    assert tensions.tolist() == [
        liquid.gas_oil_surface_tension(p, t, api),
        liquid.gas_water_surface_tension(p, t),
    ]


@given(
    position=st.integers(0, 9),
    value=st.one_of(st.floats(max_value=0.0), st.just(-math.inf)),
    name=st.sampled_from(sorted({name for name, _ in STATE})),
)
def test_the_first_value_that_is_not_positive_is_named(
    position: int, value: float, name: str
) -> None:
    """Wherever it is in the array, and whatever the valid values around it."""
    argument = next(a for n, a in STATE if n == name)
    passed = np.full(10, VALUES[argument])
    passed[position:] = value
    with pytest.raises(InvalidInputError) as raised:
        _call(name, **{argument: passed})
    assert str(raised.value) == (
        f"{argument} must be positive"
        + {"pressure": " (Pa, absolute)", "bubble_point": " (Pa, absolute)"}.get(
            argument, " (K)" if argument == "temperature" else ""
        )
        + f", got {value!r}"
    )


@given(
    pressure=st.floats(5e3, 1e9),
    temperature=st.floats(200.0, 700.0),
    api=st.floats(1.0, 80.0),
    gas_sg=st.floats(0.56, 2.0),
)
def test_the_checks_change_no_value(
    pressure: float, temperature: float, api: float, gas_sg: float
) -> None:
    """Each public function returns the bits of the kernel that the package calls."""
    state = {"pressure": pressure, "temperature": temperature, "api": api, "gas_sg": gas_sg}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for name, kernel in KERNELS.items():
            function = FUNCTIONS[name]
            arguments = {a: state.get(a, VALUES[a]) for a in _needed(function)}
            try:
                expected = kernel(**arguments)
            except RodliftError:
                with pytest.raises(RodliftError):
                    function(**arguments)
                continue
            np.testing.assert_array_equal(function(**arguments), expected)


def test_the_pour_point_is_a_temperature() -> None:
    def viscosity(pour_point: float) -> float:
        return oil.dead_oil_viscosity(
            350.0, 35.0, method="egbogah_ng_pour_point", pour_point=pour_point
        )

    for value in (0.0, -10.0):
        with pytest.raises(InvalidInputError, match=r"^pour_point must be positive \(K\)"):
            viscosity(value)
    with pytest.warns(UnitsWarning, match=r"^pour_point = -?10 K is outside"):
        viscosity(10.0)  # 10 °C
    correlations = Correlations(dead_oil_viscosity="egbogah_ng_pour_point")
    with pytest.warns(UnitsWarning, match=r"^pour_point = 10 K is outside"):
        BlackOil(api=35.0, gas_sg=0.8, gor=80.0, correlations=correlations, pour_point=10.0)


def test_the_fluid_reports_a_state_once() -> None:
    """The fluid checks its state and calls the kernels, which do not check it again."""
    fluid = BlackOil(api=35.0, gas_sg=0.8, gor=80.0, water_cut=0.3, water_sg=1.05)
    for pressure in (1160.0, np.array([8e6, 1160.0, 1160.0])):
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            fluid.properties(pressure, 350.0)
        assert [w.category for w in record] == [UnitsWarning]


def test_the_examples_of_the_issue() -> None:
    with pytest.warns(UnitsWarning, match=r"^temperature = 77 K"):
        oil.solution_gor(8e6, 77.0, api=35, gas_sg=0.8)
    with pytest.warns(UnitsWarning, match=r"^pressure = 1160 Pa"):
        oil.solution_gor(1160.0, 350.0, api=35, gas_sg=0.8)
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        gas.gas_density(150.0, 87.0, 0.7, 0.9)  # bar and °C
    assert [str(w.message)[:14] for w in record] == ["pressure = 150", "temperature = "]
    with pytest.raises(InvalidInputError, match=r"^gas_sg must be positive, got -0.8$"):
        oil.solution_gor(8e6, 350.0, api=35, gas_sg=-0.8)
    with pytest.raises(InvalidInputError, match=r"^pressure must be positive"):
        gas.gas_density(-15e6, 360.0, 0.7, 0.9)
    with pytest.raises(InvalidInputError, match=r"^pressure must be positive"):
        gas.gas_fvf(0.0, 360.0, 0.9)
    with pytest.raises(InvalidInputError, match=r"^water_sg must be 1 or more"):
        water.water_viscosity(350.0, water_sg=0.5)


@pytest.mark.parametrize("sg", [0.0, -1.0, -math.inf])
def test_a_specific_gravity_that_is_not_positive_has_no_api_gravity(sg: float) -> None:
    for passed in (sg, [0.876, sg]):
        with pytest.raises(InvalidInputError, match=r"^sg must be positive"):
            units.sg_to_api(passed)


@pytest.mark.parametrize("api", [-131.5, -200.0, -math.inf])
def test_an_api_gravity_of_no_specific_gravity_is_refused(api: float) -> None:
    """At -131.5 °API the specific gravity is infinite, and below it negative."""
    for passed in (api, [30.0, api]):
        with pytest.raises(InvalidInputError, match=r"^api must be above -131.5"):
            units.api_to_sg(passed)


@given(sg=st.floats(1e-6, 1e6))
def test_every_positive_specific_gravity_has_an_api_gravity_and_back(sg: float) -> None:
    """Heavier than water is a negative °API, which the conversion takes."""
    api = units.sg_to_api(sg)
    assert api > -131.5
    assert (api < 0.0) == (sg > 141.5 / 131.5)
    assert units.api_to_sg(api) == pytest.approx(sg, rel=1e-9)
