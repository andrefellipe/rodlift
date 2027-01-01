"""The functions of one correlation check what they are given (issues #272 and #533).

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

The other arguments passed unchecked until issue #533: a solution GOR, a z-factor, a
viscosity, a separator, and shapes that do not go together. An argument has one
declaration now, ``rodlift._validate.ARGUMENTS``, and the tests go through every argument
of every function, so that a new function cannot leave one out. What each may be is
written here again (``MAY_BE_ZERO`` and ``UNIT``), and not read from the declarations.
"""

from __future__ import annotations

import contextlib
import inspect
import itertools
import math
import typing
import warnings
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from rodlift import units
from rodlift._validate import ARGUMENTS
from rodlift.exceptions import InvalidInputError, RodliftError, UnitsWarning
from rodlift.pvt import BlackOil, Correlations, PVTTable, gas, liquid, oil, water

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
    "pour_point": 270.0,
    "y_n2": 0.01,
    "y_co2": 0.02,
    "y_h2s": 0.03,
}

# The arguments of the state, and a value of each in the units that are easy to give by
# mistake: a pressure of 1,160 psi (8 MPa) and a temperature of 80 °C (353 K).
PRESSURES = ("pressure", "bubble_point")
TEMPERATURES = ("temperature",)
GRAVITIES = ("api", "gas_sg")
OTHER_UNITS = dict.fromkeys(PRESSURES, 1160.0) | dict.fromkeys(TEMPERATURES, 80.0)

# What the arguments may be: a number that is positive and finite, but for these, and the
# unit that the message of a refusal has.
MAY_BE_ZERO = ("rs", "y_n2", "y_co2", "y_h2s")
UNIT = {
    "pressure": " (Pa, absolute)",
    "bubble_point": " (Pa, absolute)",
    "temperature": " (K)",
    "pour_point": " (K)",
    "rs": " (m³/m³)",
    "dead_viscosity": " (Pa·s)",
    "saturated_viscosity": " (Pa·s)",
    "oil_viscosity": " (Pa·s)",
    "water_viscosity": " (Pa·s)",
}
# Those with a rule of their own: see the tests of the water fraction below, and
# ``test_a_water_is_not_lighter_than_pure_water`` for the gravity of the water.
OWN_RULE = ("water_fraction", "water_sg")
# What is not declared: options, and the reduced state, which its one function checks.
NOT_DECLARED = ("method", "separator", "reference", "kinematic", "tolerance", "max_iterations")
REDUCED = ("ppr", "tpr")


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


def _numbers(name: str) -> list[str]:
    """The arguments of a function that are numbers or arrays, in their order."""
    return [a for a in inspect.signature(FUNCTIONS[name]).parameters if a not in NOT_DECLARED]


def _call(name: str, **passed: Any) -> Any:
    function = FUNCTIONS[name]
    if "pour_point" in passed:  # which one method uses
        passed = {"method": "egbogah_ng_pour_point"} | passed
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
CHECKED = [
    (name, argument)
    for name in FUNCTIONS
    for argument in _numbers(name)
    if argument not in OWN_RULE + REDUCED
]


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
        "liquid.liquid_viscosity",
        "oil.bubble_point_pressure",
        "oil.dead_oil_viscosity",
        "oil.dissolved_gas_sg_katz",
        "oil.live_oil_viscosity",
        "oil.oil_compressibility",
        "oil.saturated_oil_fvf",
        "oil.solution_gor",
        "oil.undersaturated_oil_viscosity",
        "water.water_fvf",
    ]


def test_every_argument_that_is_a_number_has_one_declaration() -> None:
    """And none is declared that no function takes."""
    taken = {argument for name in FUNCTIONS for argument in _numbers(name)}
    assert taken == set(ARGUMENTS) | set(REDUCED)
    assert set(MAY_BE_ZERO + OWN_RULE) | set(UNIT) <= set(ARGUMENTS)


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


@pytest.mark.parametrize("value", [0.0, -1e-9, -1.0, -math.inf, math.inf])
@pytest.mark.parametrize(("name", "argument"), CHECKED)
def test_a_value_that_is_not_possible_is_refused(name: str, argument: str, value: float) -> None:
    """Before anything is said of the units: the rest of the state is in psi and °C (#356)."""
    others = {a: OTHER_UNITS[a] for a in _numbers(name) if a in OTHER_UNITS and a != argument}
    for passed in (value, np.array([VALUES[argument], value])):
        if value == 0.0 and argument in MAY_BE_ZERO:
            result = _call(name, **{argument: passed})
            values = result if isinstance(result, tuple) else (result,)
            assert all(np.all(np.isfinite(number)) for number in values)
            continue
        with pytest.raises(InvalidInputError) as raised:
            _call(name, **others, **{argument: passed})
        rule = "non-negative" if argument in MAY_BE_ZERO else "positive"
        rule = "finite" if value > 0.0 else f"{rule}{UNIT.get(argument, '')}"
        assert str(raised.value) == f"{argument} must be {rule}, got {value!r}"


@pytest.mark.parametrize("value", [0.0, -1.0, math.inf])
@pytest.mark.parametrize("argument", REDUCED)
def test_a_reduced_state_that_is_not_possible_is_refused(argument: str, value: float) -> None:
    with pytest.raises(
        InvalidInputError, match=r"^pseudo-reduced pressure and temperature must be"
    ):
        _call("gas.z_factor_dranchuk_abou_kassem", **{argument: value})


@pytest.mark.parametrize("name", [name for name in FUNCTIONS if len(_numbers(name)) > 1])
def test_shapes_that_do_not_go_together_are_refused(name: str) -> None:
    """Each two arguments of a function, by their names, before anything is said of the units."""
    for first, second in itertools.combinations(_numbers(name), 2):
        passed = {first: np.full(2, VALUES[first]), second: np.full((4, 3), VALUES[second])}
        others = {a: OTHER_UNITS[a] for a in _numbers(name) if a in OTHER_UNITS and a not in passed}
        with pytest.raises(InvalidInputError) as raised:
            _call(name, **others, **passed)
        assert str(raised.value) == (
            f"the shapes of the arguments do not go together: {first} (2,), {second} (4, 3)"
        )
        together = passed | {first: np.full(3, VALUES[first])}
        result = _call(name, **together)
        assert np.shape(result[0] if isinstance(result, tuple) else result) == (4, 3)


@pytest.mark.parametrize("value", [None, "oops", 790e3, {"pressure": 790e3}])
def test_a_separator_is_a_separator(value: Any) -> None:
    """Also for a method that has no use for one, and before a word on the units."""
    names = [n for n in FUNCTIONS if "separator" in inspect.signature(FUNCTIONS[n]).parameters]
    assert len(names) == 4
    for name in names:
        others = {a: OTHER_UNITS[a] for a in _numbers(name) if a in OTHER_UNITS}
        with pytest.raises(InvalidInputError, match=r"^separator must be a Separator, got "):
            _call(name, **others, separator=value)


@pytest.mark.parametrize(("name", "argument"), CHECKED)
def test_a_missing_value_is_taken(name: str, argument: str) -> None:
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
    value=st.one_of(
        st.floats(max_value=0.0, exclude_max=True), st.just(-math.inf), st.just(math.inf)
    ),
    case=st.sampled_from(CHECKED),
)
def test_the_first_value_that_is_refused_is_named(
    position: int, value: float, case: tuple[str, str]
) -> None:
    """Wherever it is in the array, and whatever the values around it."""
    name, argument = case
    passed = np.full(10, VALUES[argument])
    passed[position:] = -7.0
    passed[position] = value
    with pytest.raises(InvalidInputError) as raised:
        _call(name, **{argument: passed})
    assert str(raised.value).startswith(f"{argument} must be ")
    assert str(raised.value).endswith(f", got {value!r}")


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
            if name == "oil.bubble_point_pressure":
                expected = np.maximum(expected, units.P_STANDARD)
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


@pytest.mark.parametrize("method", typing.get_args(oil.BubblePointMethod))
def test_the_bubble_point_is_not_below_the_atmosphere(method: oil.BubblePointMethod) -> None:
    """An oil without gas has its bubble point there, as in the fluid model (#533).

    Standing's equation is -0.18 MPa without gas, and Glasø's has its logarithm.
    """
    rs = np.array([0.0, 1e-6, 0.01, 0.1, 0.5, 1.0, 5.0, 50.0])
    pb = oil.bubble_point_pressure(rs, 350.0, 30.0, 0.7, method=method)
    correlations = Correlations(solution_gor=method)
    fluids = [BlackOil(api=30.0, gas_sg=0.7, gor=r, correlations=correlations) for r in rs]
    np.testing.assert_allclose(pb, [fluid.bubble_point(350.0) for fluid in fluids], rtol=1e-14)
    assert np.all(np.diff(pb) >= 0.0)
    assert pb[0] == units.P_STANDARD
    assert oil.bubble_point_pressure(0.0, 350.0, 30.0, 0.7, method=method) == units.P_STANDARD
    # Where the equation gives more, the function is the inverse of the solution GOR.
    above = pb > units.P_STANDARD
    assert above[-2:].all()
    back = oil.solution_gor(pb[above], 350.0, 30.0, 0.7, method=method)
    np.testing.assert_allclose(back, rs[above], rtol=1e-9)


def test_the_examples_of_issue_533() -> None:
    """Its twelve calls gave negative numbers, NaN, infinity and errors of Python."""
    for method in ("standing", "glaso"):
        assert oil.bubble_point_pressure(0.0, 350.0, 30.0, 0.7, method=method) == units.P_STANDARD
    assert oil.bubble_point_pressure(0.1, 350.0, 30.0, 0.7) == units.P_STANDARD
    with pytest.raises(InvalidInputError, match=r"^rs must be non-negative \(m³/m³\), got -10.0$"):
        oil.bubble_point_pressure(-10.0, 350.0, 30.0, 0.7)
    with pytest.raises(InvalidInputError, match=r"^saturated_viscosity must be positive \(Pa·s\)"):
        oil.undersaturated_oil_viscosity(-1e-3, 2e7, 1e7)
    with pytest.raises(InvalidInputError, match=r"^dead_viscosity must be positive \(Pa·s\)"):
        oil.live_oil_viscosity(-1e-3, 50.0)
    with pytest.raises(InvalidInputError, match=r"^z must be positive, got 0.0$"):
        gas.gas_density(1e7, 350.0, 0.7, 0.0)
    with pytest.raises(InvalidInputError, match=r"^z must be positive, got -0.9$"):
        gas.gas_fvf(1e7, 350.0, -0.9)
    with pytest.raises(InvalidInputError, match=r"^oil_viscosity must be positive \(Pa·s\)"):
        liquid.liquid_viscosity(-1.0, 1e-3, 0.5)
    no_separator: dict[str, Any] = {"None": None, "'oops'": "oops"}
    for shown, separator in no_separator.items():
        with pytest.raises(
            InvalidInputError, match=rf"^separator must be a Separator, got {shown}$"
        ):
            oil.solution_gor(1e7, 350.0, 30.0, 0.7, method="vazquez_beggs", separator=separator)
    with pytest.raises(InvalidInputError) as raised:
        BlackOil(api=30.0, gas_sg=0.7, gor=90.0).properties([1e7, 2e7], [350.0, 360.0, 370.0])
    assert str(raised.value) == (
        "the shapes of the arguments do not go together: pressure (2,), temperature (3,)"
    )


# --------------------------------------------------------------------------- #
# The fluid model (issue #356)
# --------------------------------------------------------------------------- #
# ``BlackOil.bubble_point`` checked nothing, and ``BlackOil.properties`` said that a state
# looks like one in other units before it refused it.
TABLE = PVTTable(
    pressure=(1e6, 5e6, 10e6), rs=(10.0, 40.0, 80.0), bo=(1.05, 1.15, 1.25), bubble_point=10e6
)
FLUIDS = {
    "with gas": BlackOil(api=30.0, gas_sg=0.7, gor=80.0),
    "without gas": BlackOil(api=30.0, gas_sg=0.7, gor=0.0),
    "with a PVT table": BlackOil(api=30.0, gas_sg=0.75, gor=80.0, pvt_table=TABLE),
}


def _bubble_point_of_the_kernel(name: str, temperature: Any) -> Any:
    """What ``BlackOil.bubble_point`` returned before it checked its temperature.

    The kernel is given an array of the shape that the method gives it, because the last
    bit of a number can depend on the shape in which it is computed (#289).
    """
    fluid = FLUIDS[name]
    t = np.asarray(temperature, dtype=float)
    if name == "with gas":
        return np.maximum(oil._bubble_point_pressure(80.0, t, 30.0, 0.7), units.P_STANDARD)
    constant = TABLE.bubble_point if fluid.pvt_table is not None else units.P_STANDARD
    return np.full(t.shape, constant)


def test_the_examples_of_the_bubble_point_of_a_fluid() -> None:
    """The three calls of the issue: 4,143,066 Pa at 0 K, 3,983,213 Pa at -10 K, and
    6,121,667 Pa at 100 K without a word."""
    fluid = FLUIDS["with gas"]
    with pytest.raises(InvalidInputError, match=r"^temperature must be positive \(K\), got 0.0$"):
        fluid.bubble_point(0.0)
    with pytest.raises(InvalidInputError, match=r"^temperature must be positive \(K\), got -10.0$"):
        fluid.bubble_point(-10.0)
    with pytest.warns(UnitsWarning, match=r"^temperature = 100 K is outside 200-700 K") as said:
        value = fluid.bubble_point(100.0)
    assert len(said) == 1
    assert said[0].filename == __file__
    # The value is the one that the issue gives: the check changes no number.
    assert value == pytest.approx(6_121_667.0, abs=0.5)
    assert value == _bubble_point_of_the_kernel("with gas", 100.0)


@pytest.mark.parametrize("value", [0.0, -0.0, -10.0, -math.inf])
@pytest.mark.parametrize("name", FLUIDS)
def test_the_bubble_point_of_a_fluid_refuses_a_temperature_that_is_not_positive(
    name: str, value: float
) -> None:
    """Also where the temperature changes nothing: an oil without gas, a PVT table."""
    for passed in (value, np.array([350.0, value]), [[350.0], [value]]):
        with pytest.raises(InvalidInputError) as raised:
            FLUIDS[name].bubble_point(passed)
        assert str(raised.value) == f"temperature must be positive (K), got {value!r}"
    with pytest.raises(InvalidInputError, match=r"^temperature must be finite, got inf$"):
        FLUIDS[name].bubble_point(math.inf)


@pytest.mark.parametrize("value", [80.0, 199.0, 701.0, 3000.0])
@pytest.mark.parametrize("name", FLUIDS)
def test_the_bubble_point_of_a_fluid_reports_a_temperature_in_other_units(
    name: str, value: float
) -> None:
    for passed in (value, np.array([350.0, value, value])):
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            result = FLUIDS[name].bubble_point(passed)
        assert [w.category for w in record] == [UnitsWarning]
        assert str(record[0].message).startswith(
            f"temperature = {value:.4g} K is outside 200-700 K"
        )
        assert record[0].filename == __file__
        np.testing.assert_array_equal(result, _bubble_point_of_the_kernel(name, passed))


@pytest.mark.parametrize("name", FLUIDS)
def test_the_bubble_point_of_a_fluid_at_a_valid_temperature(name: str) -> None:
    """Warnings are errors in the suite: nothing is said from 200 to 700 K, the ends
    included, and the shape of the temperature is that of the result."""
    fluid = FLUIDS[name]
    one_number: tuple[Any, ...] = (200.0, 700.0, 350, np.float64(350.0), np.array(350.0))
    for passed in one_number:
        result = fluid.bubble_point(passed)
        assert type(result) is float
        assert result == _bubble_point_of_the_kernel(name, float(passed))
    for shape in ((0,), (3,), (2, 3)):
        temperatures = np.linspace(280.0, 420.0, math.prod(shape)).reshape(shape)
        result = fluid.bubble_point(temperatures)
        assert result.shape == shape
        np.testing.assert_array_equal(result, _bubble_point_of_the_kernel(name, temperatures))
    # A temperature that is not known has no check to fail, as in the other functions.
    assert np.isnan(FLUIDS["with gas"].bubble_point(math.nan))


@pytest.mark.parametrize("name", FLUIDS)
def test_the_properties_of_a_fluid_have_the_bubble_point_of_its_method(name: str) -> None:
    """``properties`` takes the path that does not check again, to the same bits."""
    fluid = FLUIDS[name]
    temperatures = np.linspace(280.0, 420.0, 8)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # the ranges of the viscosities, not looked at here
        in_arrays = fluid.properties(8e6, temperatures).bubble_point
        alone = [fluid.properties(8e6, float(t)).bubble_point for t in temperatures]
    expected = fluid.bubble_point(temperatures)
    np.testing.assert_array_equal(in_arrays, expected)
    # On the Linux machines of CI the third of these eight was two units in the last place
    # apart, 14262670.693894766 alone and 14262670.693894763 in the array, until the
    # powers of both were made by one function (#289).
    np.testing.assert_array_equal(alone, expected)


@pytest.mark.parametrize(
    ("pressure", "temperature"),
    [
        (0.0, 350.0),  # the call of the issue: 0 Pa was reported as a pressure in psi
        (-1.0, 350.0),
        (8e6, 0.0),
        (8e6, -10.0),
        (1160.0, 0.0),  # one in psi, the other not possible
        (0.0, 80.0),
        ([8e6, 0.0], 350.0),
        (8e6, [350.0, -5.0]),
        ([1160.0, 0.0], [80.0, 350.0]),
        (-math.inf, 350.0),
    ],
)
@pytest.mark.parametrize("name", FLUIDS)
def test_a_fluid_refuses_a_state_before_it_reports_its_units(
    name: str, pressure: Any, temperature: Any
) -> None:
    """A state that is not possible is an error, and nothing is said of its units."""
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        with pytest.raises(InvalidInputError) as raised:
            FLUIDS[name].properties(pressure, temperature)
    assert str(raised.value) == "pressure (Pa, absolute) and temperature (K) must be positive"
    assert not record


def test_a_fluid_refuses_what_is_not_a_number_before_it_reports_the_units() -> None:
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        with pytest.raises(InvalidInputError, match=r"^temperature must be a number"):
            FLUIDS["with gas"].properties(1160.0, "hot")
    assert not record


def test_a_fluid_still_reports_the_units_of_a_state_that_it_takes() -> None:
    """The pressure first and the temperature after it, as before."""
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        FLUIDS["with gas"].properties(1160.0, 750.0)
    assert [w.category for w in record[:2]] == [UnitsWarning, UnitsWarning]
    assert [str(w.message)[:16] for w in record[:2]] == ["pressure = 1160 ", "temperature = 75"]
    assert not any(w.category is UnitsWarning for w in record[2:])


class MeasuredBubblePoint(BlackOil):
    """A fluid that is given its bubble point, in the method that returns it."""

    def bubble_point(self, temperature: Any) -> Any:
        return np.full(np.shape(temperature), 9.0e6)


class RaisedBubblePoint(BlackOil):
    """A fluid that changes the bubble point of its correlation, which it asks for."""

    def bubble_point(self, temperature: Any) -> Any:
        return 1.1 * super().bubble_point(temperature)


def test_a_subclass_with_a_bubble_point_of_its_own_is_asked_for_it() -> None:
    """``properties`` has the bubble point of the method that a subclass changed.

    It had before the method checked its temperature. The path of ``properties`` that
    does not check again is the one of a ``BlackOil`` itself.
    """
    plain = FLUIDS["with gas"]
    measured = MeasuredBubblePoint(api=30.0, gas_sg=0.7, gor=80.0)
    pressures = np.array([5e6, 12e6, 20e6])
    in_arrays = measured.properties(pressures, 350.0)
    assert in_arrays.bubble_point.tolist() == [9.0e6] * 3
    assert measured.properties(12e6, 350.0).bubble_point == 9.0e6
    # Between the two bubble points the oil of the subclass holds all its gas, and that
    # of the correlation, whose bubble point is 16 MPa, does not.
    assert in_arrays.rs[1] == 80.0
    assert plain.properties(12e6, 350.0).rs < 80.0
    assert in_arrays.rs[0] == plain.properties(5e6, 350.0).rs
    raised = RaisedBubblePoint(api=30.0, gas_sg=0.7, gor=80.0)
    assert raised.properties(12e6, 350.0).bubble_point == 1.1 * plain.bubble_point(350.0)


def test_a_subclass_that_asks_the_correlation_reports_the_units_once() -> None:
    """Its method checks the temperature that ``properties`` has checked: said once."""
    raised = RaisedBubblePoint(api=30.0, gas_sg=0.7, gor=80.0)
    for state in ((8e6, 750.0), (np.array([8e6, 9e6]), np.array([350.0, 750.0]))):
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            raised.properties(*state)
        said = [str(w.message)[:17] for w in record if w.category is UnitsWarning]
        assert said == ["temperature = 750"]
    with pytest.warns(UnitsWarning, match=r"^temperature = 750 K") as alone:
        raised.bubble_point(750.0)  # asked for by itself, the method says it
    assert len(alone) == 1


def test_a_subclass_still_reports_the_range_of_its_correlation() -> None:
    """Only what is said of the units is dropped: the end of Lasater's chart is passed on."""
    lasater = Correlations(solution_gor="lasater")
    fluids = [
        cls(api=45.0, gas_sg=0.9, gor=900.0, correlations=lasater)
        for cls in (BlackOil, RaisedBubblePoint)
    ]
    reports = []
    for fluid in fluids:
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            fluid.properties(np.array([8e6, 9e6]), 400.0)
        reports.append([str(w.message) for w in record])
    assert any(text.startswith("Lasater: gas mole fraction beyond") for text in reports[0])
    assert reports[1] == reports[0]


@given(
    temperature=st.one_of(st.floats(-1e4, 1e4), st.just(-math.inf)),
    position=st.integers(0, 3),
    name=st.sampled_from(sorted(FLUIDS)),
)
def test_the_bubble_point_of_a_fluid_takes_a_temperature_as_its_correlation_does(
    temperature: float, position: int, name: str
) -> None:
    """Refused, reported or taken as by ``oil.bubble_point_pressure``, wherever it is."""
    passed = np.full(4, 350.0)
    passed[position] = temperature
    outcomes = []
    for function in (
        FLUIDS[name].bubble_point,
        lambda t: oil.bubble_point_pressure(80.0, t, 30.0, 0.7),
    ):
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            try:
                function(passed)
                error = None
            except InvalidInputError as refused:
                error = str(refused)
        outcomes.append((error, [(w.category, str(w.message)) for w in record]))
    assert outcomes[0] == outcomes[1]
    error, said = outcomes[0]
    assert (error is not None) == (temperature <= 0.0)
    assert len(said) == (0.0 < temperature < 200.0 or temperature > 700.0)
    if error is None:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UnitsWarning)
            result = FLUIDS[name].bubble_point(passed)
        np.testing.assert_array_equal(result, _bubble_point_of_the_kernel(name, passed))


@pytest.mark.parametrize("sg", [0.0, -1.0, -math.inf, math.inf])
def test_a_specific_gravity_that_is_not_possible_has_no_api_gravity(sg: float) -> None:
    rule = "finite" if sg > 0.0 else "positive"
    for passed in (sg, [0.876, sg]):
        with pytest.raises(InvalidInputError, match=rf"^sg must be {rule}, got {sg!r}$"):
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
