"""One state of a fluid and of a flowing liquid, without the arrays (#77).

A traverse asks for the fluid at one pressure and temperature at a time. For such a
state :meth:`BlackOil.properties`, :func:`liquid_viscosity` and
:func:`liquid_surface_tension` take a path on floats, several times quicker than the path
on arrays. It must give the same numbers, bit for bit, the same warnings at the same
line and the same errors: these tests hold the two paths together. The path on arrays is
reached with the same state as arrays of no dimension.
"""

from __future__ import annotations

import contextlib
import functools
import math
import types
import warnings
from collections.abc import Callable, Iterator
from dataclasses import fields
from typing import Any, Literal, get_args

import numpy as np
import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st

from rodlift import _interp, _validate
from rodlift._report import report
from rodlift.exceptions import (
    ConvergenceWarning,
    CorrelationRangeWarning,
    InvalidInputError,
    RodliftError,
    RodliftWarning,
    UnitsWarning,
)
from rodlift.pvt import BlackOil, Correlations, FluidProperties, PVTTable, gas, liquid, oil, water
from rodlift.pvt import black_oil as black_oil_module
from rodlift.pvt.oil import Separator
from rodlift.traverse import Pipe, pressure_traverse

NAMES = tuple(f.name for f in fields(FluidProperties))
METHODS: dict[str, tuple[str, ...]] = {
    "solution_gor": get_args(oil.SolutionGORMethod),
    "oil_fvf": get_args(oil.OilFVFMethod),
    "oil_compressibility": get_args(oil.OilCompressibilityMethod),
    "dead_oil_viscosity": get_args(oil.DeadOilViscosityMethod),
    "live_oil_viscosity": get_args(oil.LiveOilViscosityMethod),
    "undersaturated_oil_viscosity": get_args(oil.UndersaturatedViscosityMethod),
}
Outcome = tuple[tuple[Any, ...] | None, tuple[type, str] | None, list[tuple[type, str, str, int]]]
Action = Literal["always", "error"]


def call(fluid: BlackOil, pressure: Any, temperature: Any) -> FluidProperties:
    """The one line that asks for the properties: a warning names the line of the caller."""
    return fluid.properties(pressure, temperature)


def outcome(func: Callable[..., Any], *args: Any, action: Action = "always") -> Outcome:
    """What a call gives: its values or its error, and the warnings with their lines."""
    values: tuple[Any, ...] | None = None
    error: tuple[type, str] | None = None
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter(action)
        try:
            result = func(*args)
        except Exception as exc:  # whatever it is, both paths must raise it
            error = (type(exc), str(exc))
        else:
            if isinstance(result, FluidProperties):
                values = tuple(getattr(result, name) for name in NAMES)
            else:
                values = (result,)
    return values, error, [(w.category, str(w.message), w.filename, w.lineno) for w in caught]


def assert_same_outcome(single: Outcome, general: Outcome) -> None:
    """The path on floats gave floats, and what the path on arrays gave."""
    assert single[1] == general[1]
    assert single[2] == general[2]
    if general[0] is None:
        assert single[0] is None
        return
    assert single[0] is not None
    for name, a, b in zip(NAMES, single[0], general[0], strict=False):
        assert type(a) is float, name
        assert a == b or (math.isnan(a) and math.isnan(b)), (name, a, b)


def assert_same_properties(
    fluid: BlackOil, pressure: Any, temperature: Any, *, action: Action = "always"
) -> Outcome:
    single = outcome(call, fluid, pressure, temperature, action=action)
    general = outcome(call, fluid, np.asarray(pressure), np.asarray(temperature), action=action)
    assert_same_outcome(single, general)
    return single


def taken(fluid: BlackOil, pressure: Any, temperature: Any) -> bool:
    """Whether the path on floats answers for this state."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return fluid._single_state(pressure, temperature) is not None


def quiet(**kw: Any) -> BlackOil | None:
    """The fluid, whatever its gas is reported for, or None if it is refused."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            return BlackOil(**kw)
        except InvalidInputError:
            return None


def one_method(group: str, method: str) -> Correlations:
    """The default correlations with one of them changed."""
    choice: dict[str, Any] = {group: method}
    return Correlations(**choice)


def viscosity_data(method: str, draw: Callable[..., Any] | None = None) -> dict[str, Any]:
    """What a dead-oil viscosity method needs besides the gravity of the oil."""

    def pick(low: float, high: float) -> float:
        return float(draw(st.floats(low, high))) if draw else math.sqrt(low * high)

    if method == "astm_d341":
        return {"viscosity_reference": ((300.0, pick(5e-3, 2.0)), (350.0, pick(1e-3, 4e-3)))}
    if method == "singh":
        if draw is not None and draw(st.booleans()):
            point = (pick(290.0, 330.0), pick(2e-6, 5e-4))
            return {"viscosity_reference": (point,), "viscosity_reference_kinematic": True}
        return {"viscosity_reference": ((310.93, pick(2e-3, 0.5)),)}
    if method == "egbogah_ng_pour_point":
        return {"pour_point": pick(230.0, 290.0)}
    return {}


@st.composite
def fluids(draw: Callable[..., Any]) -> BlackOil | None:
    """A fluid with any correlation for each property, any phases and any gas."""
    correlations = {name: draw(st.sampled_from(methods)) for name, methods in METHODS.items()}
    inert = st.one_of(st.just(0.0), st.floats(0.0, 0.1))
    whole = draw(st.booleans())  # numbers entered without a decimal point
    kw: dict[str, Any] = {
        "api": draw(st.integers(8, 60)) if whole else draw(st.floats(8.0, 60.0)),
        "gas_sg": draw(st.floats(0.56, 1.4)),
        "gor": draw(st.sampled_from([0, 80, 500]))
        if whole
        else draw(st.one_of(st.just(0.0), st.floats(0.0, 400.0), st.floats(0.0, 3000.0))),
        "water_cut": draw(st.sampled_from([0, 1]))
        if whole
        else draw(st.one_of(st.sampled_from([0.0, 1.0, 1e-9]), st.floats(0.0, 1.0))),
        "water_sg": draw(st.one_of(st.just(1.0), st.floats(1.0, 1.2))),
        "y_n2": draw(inert),
        "y_co2": draw(inert),
        "y_h2s": draw(inert),
        "correlations": Correlations(**correlations),
        **viscosity_data(correlations["dead_oil_viscosity"], draw),
    }
    if draw(st.booleans()):
        kw["separator"] = Separator(
            pressure=draw(st.floats(2e5, 2e6)), temperature=draw(st.floats(280.0, 340.0))
        )
    return quiet(**kw)


FLUIDS = fluids().filter(lambda fluid: fluid is not None)
# Mostly the states of a well; then anything that is a pressure and a temperature for
# the package; then those at and beyond what it takes for one.
PRESSURES = st.one_of(
    st.floats(1e5, 6e7),
    st.floats(5e3, 1e9),
    st.sampled_from([4e3, 5e3, 101325.0, 1e9, 1.1e9, 5000, 3_000_000, 10**9]),
)
TEMPERATURES = st.one_of(
    st.floats(285.0, 430.0),
    st.floats(200.0, 700.0),
    st.sampled_from([199.0, 200.0, 255.37, 294.26, 419.26, 433.15, 700.0, 701.0, 300, 350]),
)


# --------------------------------------------------------------------------- #
# The properties of a fluid at one state
# --------------------------------------------------------------------------- #
@settings(max_examples=600, deadline=None)
@given(fluid=FLUIDS, pressure=PRESSURES, temperature=TEMPERATURES)
def test_one_state_has_the_numbers_and_the_warnings_of_the_arrays(
    fluid: BlackOil, pressure: float, temperature: float
) -> None:
    assert_same_properties(fluid, pressure, temperature)


@settings(max_examples=300, deadline=None)
@given(fluid=FLUIDS, pressure=PRESSURES, temperature=TEMPERATURES)
def test_a_warning_turned_into_an_error_is_the_same_error(
    fluid: BlackOil, pressure: float, temperature: float
) -> None:
    assert_same_properties(fluid, pressure, temperature, action="error")


GRID_PRESSURES = (1.0e5, 3.0e5, 1.0e6, 3.0e6, 1.0e7, 2.5e7, 6.0e7, 3.0e8)
GRID_TEMPERATURES = (260.0, 290.0, 320.0, 350.0, 390.0, 430.0, 480.0)
STREAMS: dict[str, dict[str, Any]] = {
    "oil, water and gas": {"api": 30.0, "gas_sg": 0.75, "gor": 90.0, "water_cut": 0.3},
    "oil and gas": {"api": 42.0, "gas_sg": 0.65, "gor": 250.0},
    "heavy oil without gas": {"api": 14.0, "gas_sg": 0.7, "gor": 0.0, "water_cut": 0.1},
    "water alone": {"api": 30.0, "gas_sg": 0.7, "gor": 100.0, "water_cut": 1.0},
    "sour gas and brine": {
        "api": 35.0, "gas_sg": 0.85, "gor": 150.0, "water_cut": 0.5, "water_sg": 1.1,
        "y_n2": 0.02, "y_co2": 0.05, "y_h2s": 0.03,
        "separator": Separator(pressure=8.0e5, temperature=310.0),
    },
}  # fmt: skip


@pytest.mark.parametrize(
    ("group", "method"), [(group, m) for group, methods in METHODS.items() for m in methods]
)
def test_every_correlation_on_a_grid_of_states(group: str, method: str) -> None:
    """Each method of each property, for five streams, from 1 bar to 3,000 bar."""
    answered = 0
    for stream in STREAMS.values():
        fluid = quiet(**stream, correlations=one_method(group, method), **viscosity_data(method))
        assert fluid is not None
        for pressure in GRID_PRESSURES:
            for temperature in GRID_TEMPERATURES:
                assert_same_properties(fluid, pressure, temperature)
                answered += taken(fluid, pressure, temperature)
    # Most of them are answered on floats: the comparison is not of a path with itself.
    assert answered > 0.5 * len(STREAMS) * len(GRID_PRESSURES) * len(GRID_TEMPERATURES)


GASSY = BlackOil(api=30.0, gas_sg=0.75, gor=90.0, water_cut=0.3)


def no_arrays(*args: Any, **kwargs: Any) -> Any:
    msg = "the path on arrays was taken"
    raise AssertionError(msg)


@pytest.mark.parametrize(
    ("pressure", "temperature"),
    [(3.0e6, 330.0), (3_000_000, 330), (np.float64(3.0e6), np.float64(330.0)), (25.0e6, 350.0)],
)
def test_a_plain_state_does_not_go_through_the_arrays(
    monkeypatch: pytest.MonkeyPatch, pressure: Any, temperature: Any
) -> None:
    expected = call(GASSY, np.asarray(pressure), np.asarray(temperature))
    monkeypatch.setattr(BlackOil, "_rs_bo", no_arrays)
    result = call(GASSY, pressure, temperature)
    for name in NAMES:
        value = getattr(result, name)
        assert type(value) is float
        assert value == getattr(expected, name) or name == "oil_compressibility"
    with pytest.raises(AssertionError, match="the path on arrays"):
        call(GASSY, np.asarray(pressure), temperature)


TABLE = PVTTable(
    pressure=(1e6, 5e6, 10e6), rs=(10.0, 40.0, 80.0), bo=(1.05, 1.15, 1.25), bubble_point=10e6
)


class OtherGas(BlackOil):
    """A fluid that changes a part of the general path: all its gas has one gravity."""

    def _gas_gravities(self, rs: Any, rw: Any) -> tuple[Any, Any]:
        return np.full(np.shape(rs), self.gas_sg), np.full(np.shape(rs), self.gas_sg)


LEFT_TO_THE_ARRAYS: dict[str, tuple[BlackOil, Any, Any]] = {
    "a PVT table": (BlackOil(api=30.0, gas_sg=0.75, gor=80.0, pvt_table=TABLE), 5.0e6, 330.0),
    "a subclass": (OtherGas(api=30.0, gas_sg=0.75, gor=90.0), 3.0e6, 330.0),
    "a pressure that looks like psi": (GASSY, 3000.0, 330.0),
    "a pressure beyond any well": (GASSY, 2.0e9, 330.0),
    "a temperature that looks like °C": (GASSY, 3.0e6, 60.0),
    "a temperature beyond any well": (GASSY, 3.0e6, 800.0),
    "no pressure": (GASSY, math.nan, 330.0),
    "no temperature": (GASSY, 3.0e6, math.nan),
    "an infinite pressure": (GASSY, math.inf, 330.0),
    "a negative pressure": (GASSY, -3.0e6, 330.0),
    "a temperature of zero": (GASSY, 3.0e6, 0.0),
    "a whole number too large for a float": (GASSY, 10**400, 330.0),
    "a truth value": (GASSY, True, 330.0),
    "a gas colder than its critical point": (GASSY, 5.0e6, 205.0),
    "a pressure with no root of the z-factor": (GASSY, 9.0e8, 330.0),
    "the end of Lasater's chart": (
        BlackOil(
            api=30.0, gas_sg=0.75, gor=2500.0, correlations=Correlations(solution_gor="lasater")
        ),
        3.0e6,
        330.0,
    ),
    "an oil below its pour point": (
        BlackOil(
            api=30.0,
            gas_sg=0.75,
            gor=90.0,
            pour_point=290.0,
            correlations=Correlations(dead_oil_viscosity="egbogah_ng_pour_point"),
        ),
        3.0e6,
        285.0,
    ),
    "an oil too cold for its viscosity": (GASSY, 3.0e6, 255.0),
    "water alone, colder than the data of the oil viscosity": (
        BlackOil(api=30.0, gas_sg=0.75, gor=90.0, water_cut=1.0),
        3.0e6,
        285.0,
    ),
}


@pytest.mark.parametrize("case", list(LEFT_TO_THE_ARRAYS))
def test_what_the_arrays_have_more_to_say_about_is_left_to_them(case: str) -> None:
    """A table, a subclass, what is refused or reported: the answer is that of the arrays."""
    fluid, pressure, temperature = LEFT_TO_THE_ARRAYS[case]
    assert not taken(fluid, pressure, temperature)
    actions: tuple[Action, ...] = ("always", "error")
    for action in actions:
        assert_same_properties(fluid, pressure, temperature, action=action)


def test_a_subclass_keeps_what_it_changed() -> None:
    """The path on floats knows :class:`BlackOil` alone, so a subclass does not take it."""
    plain = call(BlackOil(api=30.0, gas_sg=0.75, gor=90.0), 3.0e6, 330.0)
    other = call(OtherGas(api=30.0, gas_sg=0.75, gor=90.0), 3.0e6, 330.0)
    assert other.dissolved_gas_sg == 0.75 != plain.dissolved_gas_sg
    assert other.oil_density != plain.oil_density


def test_units_warning_of_one_state_names_the_caller() -> None:
    single = outcome(call, GASSY, 3000.0, 330.0)
    assert [w[0] for w in single[2]] == [UnitsWarning]
    assert single[2][0][2] == __file__


WARNED: dict[str, tuple[dict[str, Any], float, float, list[str]]] = {
    "a cold oil": ({}, 3.0e6, 285.0, ["Beggs-Robinson dead-oil viscosity"]),
    "a hot oil and hot water": (
        {},
        3.0e6,
        440.0,
        ["Beggs-Robinson dead-oil viscosity", "Van Wingen water viscosity"],
    ),
    "a hot oil without water": (
        {"water_cut": 0.0},
        3.0e6,
        440.0,
        ["Beggs-Robinson dead-oil viscosity"],
    ),
    "a heavy oil above its bubble point": (
        {"api": 12.0, "gor": 5.0, "water_cut": 0.0},
        2.0e7,
        320.0,
        ["Vazquez-Beggs oil compressibility is negative"],
    ),
    "the same oil at its bubble point or below": (
        {"api": 12.0, "gor": 5.0, "water_cut": 0.0},
        1.0e5,
        320.0,
        [],
    ),
    "much gas in solution": (
        {"gor": 600.0, "correlations": Correlations(live_oil_viscosity="chew_connally")},
        6.0e7,
        350.0,
        ["Chew & Connally used above Rs = 1600 scf/STB"],
    ),
}


@pytest.mark.parametrize("case", list(WARNED))
def test_warnings_of_one_state_name_the_caller_once_each(case: str) -> None:
    """Those of the compressibility, of the oil viscosity and of the water viscosity."""
    changes, pressure, temperature, texts = WARNED[case]
    fluid = BlackOil(**{"api": 30.0, "gas_sg": 0.75, "gor": 90.0, "water_cut": 0.3, **changes})
    assert taken(fluid, pressure, temperature)
    single = assert_same_properties(fluid, pressure, temperature)
    assert len(single[2]) == len(texts)
    for (category, message, filename, _), text in zip(single[2], texts, strict=True):
        assert category is CorrelationRangeWarning
        assert message.startswith(text)
        assert filename == __file__


def test_a_property_that_is_not_finite_is_left_to_the_arrays(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Whatever a correlation gives, the path on floats answers with numbers only."""
    assert taken(GASSY, 3.0e6, 330.0)
    monkeypatch.setattr(water, "_fvf_field", lambda p, t: p * math.inf)
    assert not taken(GASSY, 3.0e6, 330.0)
    single = assert_same_properties(GASSY, 3.0e6, 330.0)
    assert single[0] is not None
    assert single[0][NAMES.index("bw")] == math.inf


def test_a_warning_of_the_gas_is_left_to_the_arrays(monkeypatch: pytest.MonkeyPatch) -> None:
    """What the gas reports is left to the arrays; the floats report none of it."""
    lee = gas._lee_field

    def warned(*args: Any) -> Any:
        report("a gas outside its data", CorrelationRangeWarning)
        return lee(*args)

    monkeypatch.setattr(gas, "_lee_field", warned)
    assert not taken(GASSY, 3.0e6, 330.0)
    single = assert_same_properties(GASSY, 3.0e6, 330.0)
    assert [w[1] for w in single[2]] == ["a gas outside its data"]


@settings(max_examples=300, deadline=None)
@given(
    fluid=FLUIDS,
    # The oil holds some of the gas wherever there is any: properties asks for no other.
    share=st.one_of(st.floats(1e-6, 1.0), st.just(1.0)),
    in_water=st.one_of(st.just(0.0), st.floats(0.0, 5.0)),
)
@example(fluid=GASSY, share=0.0, in_water=0.0)  # all the gas is free
@example(fluid=GASSY, share=1.0, in_water=0.0)  # none of it is
@example(fluid=GASSY, share=0.5, in_water=5.0)  # the water holds more than there is
def test_gas_gravities_of_one_state_are_those_of_the_arrays(
    fluid: BlackOil, share: float, in_water: float
) -> None:
    """The split of the gas into free and dissolved gas, by the same material balance."""
    assume(fluid._produces_gas)
    rs = share * float(fluid.gor)
    free, dissolved = fluid._gas_gravities(np.asarray(rs), np.asarray(in_water))
    assert fluid._gas_gravities_point(rs, in_water) == (float(free), float(dissolved))


def test_a_kernel_refuses_a_method_that_it_does_not_know() -> None:
    """The public functions check the name; the kernels are not left without an answer."""
    with pytest.raises(InvalidInputError, match="unknown dead-oil viscosity method: 'other'"):
        oil._dead_viscosity_field(
            "other", 150.0, 30.0, pour_point=None, reference=None, kinematic=False
        )


def test_viscosity_from_a_point_without_one_says_that_it_did_not_converge() -> None:
    """The warning of the one-point method names the line that it is told to name."""
    with pytest.warns(ConvergenceWarning, match="Singh viscosity iteration") as caught:
        nu = oil._singh_kinematic(np.array(math.nan), np.array(37.8), 60.0)
    assert math.isnan(float(nu))
    assert [w.filename for w in caught] == [__file__]


def test_viscosity_between_two_points_says_that_it_did_not_converge() -> None:
    """And so does the warning of the method of two points."""
    with pytest.warns(ConvergenceWarning, match="ASTM D341 inversion") as caught:
        nu = oil._astm_nu_from_z(np.array(math.nan))
    assert math.isnan(float(nu))
    assert [w.filename for w in caught] == [__file__]


# --------------------------------------------------------------------------- #
# The rule that keeps the bits: a power of an argument is NumPy's on both paths
# --------------------------------------------------------------------------- #
class Probe(float):
    """A float that does not let itself be raised to a power as a float.

    A kernel raises ``as_array(argument)`` to a power, never the argument itself, unless
    the other operand is an array: the power is then NumPy's anyway.
    """

    def __pow__(self, other: Any, mod: Any = None) -> Any:
        if isinstance(other, np.ndarray):
            return NotImplemented
        msg = f"an argument was raised to the power {other!r} as a float"
        raise AssertionError(msg)

    def __rpow__(self, other: Any, mod: Any = None) -> Any:
        if isinstance(other, np.ndarray):
            return NotImplemented
        msg = f"{other!r} was raised to the power of an argument as a float"
        raise AssertionError(msg)


def private_functions() -> Iterator[tuple[types.ModuleType, str, Callable[..., Any]]]:
    for module in (oil, gas, water, black_oil_module):
        for name, obj in list(vars(module).items()):
            if (
                isinstance(obj, types.FunctionType)
                and obj.__module__ == module.__name__
                and name.startswith("_")
            ):
                yield module, name, obj


ARITHMETIC_ONLY = {"rodlift.pvt.gas._dak_scan"}
"""Kernels that get one number where the arrays give them an array with dimensions, and
may: the scan of the z-factor takes sums and products only, which round alike."""


def test_kernels_are_given_what_keeps_the_bits(monkeypatch: pytest.MonkeyPatch) -> None:
    """The path on floats gives each kernel what makes it round as on the path on arrays.

    The two paths give a kernel different things. Sums, products, quotients and the
    functions of NumPy round alike on all of them, and the power does not: that of a
    float, or of a NumPy number, is the C library's, and that of an array is NumPy's,
    which is the same number on most machines and not on all.

    First the path on arrays is followed, to learn what each private function is given
    there. Then the path on floats is followed, and two things are checked:

    * where the arrays give a kernel an array without dimensions, the floats give it a
      :class:`Probe`: the kernel must raise ``as_array`` of it to a power, never the
      argument itself;
    * where the arrays always give a kernel an array with dimensions (the states that
      have gas, for the compressibility), so do the floats: what is computed from such
      an array is an array, and its powers NumPy's.
    """
    arrays: dict[str, set[int | str]] = {}
    dimensions: dict[str, dict[int | str, list[int]]] = {}
    probing = [False]

    def watched(key: str, func: Callable[..., Any]) -> Callable[..., Any]:
        places = arrays.setdefault(key, set())
        counts = dimensions.setdefault(key, {})

        def learn(place: int | str, value: Any) -> None:
            if isinstance(value, np.ndarray):
                places.add(place)
            if isinstance(value, (np.ndarray, np.generic, float, int)):
                count = counts.setdefault(place, [0, 0])
                count[0] += isinstance(value, np.ndarray) and value.ndim > 0
                count[1] += 1

        def probe(place: int | str, value: Any) -> Any:
            with_dimensions, calls = counts.get(place, (0, 0))
            if calls and with_dimensions == calls and key not in ARITHMETIC_ONLY:
                assert isinstance(value, np.ndarray), (key, place)
                assert value.ndim > 0, (key, place)
            return Probe(value) if place in places and type(value) is float else value

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            if not probing[0]:
                for index, value in enumerate(args):
                    learn(index, value)
                for name, value in kwargs.items():
                    learn(name, value)
                return func(*args, **kwargs)
            args = tuple(probe(i, a) for i, a in enumerate(args))
            return func(*args, **{k: probe(k, a) for k, a in kwargs.items()})

        return wrapper

    for module, name, func in private_functions():
        monkeypatch.setattr(module, name, watched(f"{module.__name__}.{name}", func))
    states = [(p, t) for p in GRID_PRESSURES for t in GRID_TEMPERATURES]
    streams = []
    for group, methods in METHODS.items():
        for method in methods:
            for stream in STREAMS.values():
                fluid = quiet(
                    **stream, correlations=one_method(group, method), **viscosity_data(method)
                )
                assert fluid is not None
                streams.append(fluid)
    answered = 0
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for fluid in streams:
            for pressure, temperature in states:
                with contextlib.suppress(RodliftError):
                    fluid.properties(np.asarray(pressure), np.asarray(temperature))
        probing[0] = True
        for fluid in streams:
            for pressure, temperature in states:
                answered += fluid._single_state(pressure, temperature) is not None
    assert answered > 0.5 * len(streams) * len(states)
    # The checks do check: the gas viscosity gets its temperature as an array without
    # dimensions, and the compressibility its pressure as one with dimensions, always.
    assert 0 in arrays["rodlift.pvt.gas._lee_field"]
    with_dimensions, calls = dimensions["rodlift.pvt.oil._compression_field"][0]
    assert with_dimensions == calls > 0
    with pytest.raises(AssertionError, match="as a float"):
        _ = Probe(2.0) ** 1.5
    with pytest.raises(AssertionError, match="as a float"):
        _ = 10.0 ** Probe(2.0)
    assert (Probe(2.0) ** np.asarray(1.5)) == np.asarray(2.0) ** np.asarray(1.5)


# --------------------------------------------------------------------------- #
# The pieces: the charts at a point and the z-factor of one state
# --------------------------------------------------------------------------- #
AXES = st.lists(st.integers(-50, 50), min_size=2, max_size=7, unique=True).map(
    lambda ticks: tuple(sorted(0.37 * tick for tick in ticks))
)
POINTS = st.one_of(st.floats(-40.0, 40.0), st.sampled_from([-18.5, 0.0, 0.37, 18.5]))


@settings(max_examples=300, deadline=None)
@given(data=st.data(), xp=AXES, x=POINTS)
def test_chart_of_one_variable_at_a_point(
    data: st.DataObject, xp: tuple[float, ...], x: float
) -> None:
    fp = tuple(data.draw(st.lists(st.floats(-1e3, 1e3), min_size=len(xp), max_size=len(xp))))
    for at in (x, *xp):  # between the nodes, beyond the ends, and at each node
        assert _interp.interp1_point(at, xp, fp) == float(_interp.interp1(at, xp, fp))


@settings(max_examples=300, deadline=None)
@given(data=st.data(), zp=AXES, xp=AXES, z=POINTS, x=POINTS)
def test_chart_of_two_variables_at_a_point(
    data: st.DataObject, zp: tuple[float, ...], xp: tuple[float, ...], z: float, x: float
) -> None:
    row = st.lists(st.floats(-1e3, 1e3), min_size=len(xp), max_size=len(xp)).map(tuple)
    table = tuple(data.draw(st.lists(row, min_size=len(zp), max_size=len(zp))))
    for at_z in (z, zp[0], zp[-1]):
        for at_x in (x, xp[0], xp[-1]):
            point = _interp.interp2_point(at_z, at_x, zp, xp, table)
            assert point == float(_interp.interp2(at_z, at_x, zp, xp, table))


@settings(max_examples=400, deadline=None)
@given(
    pr=st.one_of(st.floats(1e-3, 35.0), st.floats(0.2, 15.0)),
    tr=st.one_of(st.floats(0.7, 3.5), st.floats(1.022, 3.0)),
)
def test_z_factor_of_one_state_is_that_of_the_arrays(pr: float, tr: float) -> None:
    values, error, said = outcome(gas.z_factor_dranchuk_abou_kassem, pr, tr)
    assert values is not None
    assert error is None
    reported = ConvergenceWarning in [category for category, *_ in said]
    solved = gas._dak_single(pr, tr)
    if solved is None:  # no root, or one that was not reached: the arrays report it
        assert reported
    else:
        assert not reported
        # And it says where the arrays warn of the range.
        ranged = CorrelationRangeWarning in [category for category, *_ in said]
        assert solved == (values[0], ranged)
        assert ranged is (tr <= gas._DAK_SINGLE_VALUED or tr > 3.0 or pr >= 30.0)


@pytest.mark.parametrize(("pr", "tr"), [(0.0, 1.5), (-1.0, 1.5), (2.0, 0.0), (math.nan, 1.5)])
def test_z_factor_of_one_state_has_no_answer_for_what_the_arrays_refuse(
    pr: float, tr: float
) -> None:
    assert gas._dak_single(pr, tr) is None


def test_z_factor_of_one_state_that_does_not_converge_has_no_answer() -> None:
    assert gas._dak_single(2.0, 1.5) is not None
    assert gas._dak_single(2.0, 1.5, max_iterations=1) is None
    assert gas._dak_single(250.0, 1.5) is None  # denser than any root of the equation


# --------------------------------------------------------------------------- #
# The liquid of a traverse point: its viscosity and its surface tension
# --------------------------------------------------------------------------- #
ANY_NUMBER = st.one_of(
    st.floats(0.0, 1.0),
    st.floats(1e-5, 1e2),
    st.sampled_from([0.0, 1.0, 1e308, 1.7e308, -1.0, math.inf, -math.inf, math.nan, 0, 1]),
)
FRACTIONS = st.one_of(
    st.floats(0.0, 1.0),
    st.sampled_from([0.0, 0.6, 0.6000000000000001, 0.5999999999999999, 1.0, 0, 1, -0.1, 1.1]),
    st.just(math.nan),
)


def assert_same_number(func: Callable[..., Any], *args: Any) -> None:
    """A function of plain numbers gives what it gives for arrays of no dimension."""
    actions: tuple[Action, ...] = ("always", "error")
    for action in actions:
        single = outcome(func, *args, action=action)
        general = outcome(func, *(np.asarray(a, dtype=float) for a in args), action=action)
        assert single[1:] == general[1:]
        if general[0] is not None:
            assert single[0] is not None
            a, b = single[0][0], general[0][0]
            assert type(a) is float
            assert a == b or (math.isnan(a) and math.isnan(b))


@settings(max_examples=500, deadline=None)
@given(
    mu_o=ANY_NUMBER,
    mu_w=ANY_NUMBER,
    fw=FRACTIONS,
    method=st.sampled_from(get_args(liquid.LiquidViscosityMethod)),
)
def test_liquid_viscosity_of_one_state_is_that_of_the_arrays(
    mu_o: float, mu_w: float, fw: float, method: liquid.LiquidViscosityMethod
) -> None:
    def viscosity(*args: Any) -> Any:
        return liquid.liquid_viscosity(*args, method=method)

    assert_same_number(viscosity, mu_o, mu_w, fw)


STATE_NUMBERS = st.sampled_from(
    [0.0, 1e306, 1e308, 1.7e308, -1e308, -5.0, math.inf, -math.inf, math.nan, 30, 300]
)


@settings(max_examples=500, deadline=None)
@given(
    pressure=st.one_of(st.floats(1e5, 1e8), st.floats(5e3, 1e9), STATE_NUMBERS),
    temperature=st.one_of(st.floats(250.0, 480.0), STATE_NUMBERS),
    api=st.one_of(st.floats(8.0, 60.0), STATE_NUMBERS),
    fw=st.one_of(st.floats(0.0, 1.0), STATE_NUMBERS),
)
def test_surface_tension_of_one_state_is_that_of_the_arrays(
    pressure: float, temperature: float, api: float, fw: float
) -> None:
    assert_same_number(liquid.liquid_surface_tension, pressure, temperature, api, fw)


def test_liquid_of_one_state_does_not_go_through_the_arrays(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected = (
        float(liquid.liquid_viscosity(np.asarray(5e-3), 5e-4, 0.3, method="woelflin")),
        float(liquid.liquid_viscosity(np.asarray(5e-3), 5e-4, 0.8, method="woelflin")),
        float(liquid.liquid_viscosity(np.asarray(5e-3), 5e-4, 0.3)),
        float(liquid.liquid_surface_tension(np.asarray(3.0e6), 330.0, 30.0, 0.3)),
    )
    monkeypatch.setattr(liquid, "interp1", no_arrays)
    monkeypatch.setattr(liquid, "as_array", no_arrays)
    assert expected == (
        liquid.liquid_viscosity(5e-3, 5e-4, 0.3, method="woelflin"),
        liquid.liquid_viscosity(5e-3, 5e-4, 0.8, method="woelflin"),
        liquid.liquid_viscosity(5e-3, 5e-4, 0.3),
        liquid.liquid_surface_tension(3.0e6, 330.0, 30, 0.3),
    )


@pytest.mark.parametrize("value", [0.0, 1.0, 0.5, 0, 1, [0.0, 0.5, 1.0], np.asarray(0.3)])
def test_a_fraction_is_within_zero_and_one(value: Any) -> None:
    _validate.require_fraction("water_fraction", value)


@pytest.mark.parametrize("value", [True, np.True_, [0.5, True], "0.3", None, 0.3j])
def test_a_fraction_is_a_number(value: Any) -> None:
    with pytest.raises(InvalidInputError, match="water_fraction must be a number"):
        _validate.require_fraction("water_fraction", value)


@pytest.mark.parametrize(
    "value", [-0.1, 1.1, 2, -1, 10**400, math.nan, math.inf, [0.5, 1.5], np.asarray(math.nan)]
)
def test_a_fraction_outside_zero_and_one_is_refused(value: Any) -> None:
    with pytest.raises(InvalidInputError, match=r"water_fraction must be within \[0, 1\]"):
        _validate.require_fraction("water_fraction", value)


# --------------------------------------------------------------------------- #
# A traverse: every point of it is one state
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("method", ["hagedorn_brown_modified", "beggs_brill", "duns_ros"])
def test_a_traverse_is_the_same_with_and_without_the_paths_on_floats(
    monkeypatch: pytest.MonkeyPatch, method: Any
) -> None:
    pipe = Pipe.vertical_well(2000.0, 0.062)

    def traverse() -> Any:
        return pressure_traverse(
            pipe,
            GASSY,
            liquid_rate=150.0 / 86_400.0,
            pressure=1.0e6,
            inlet_temperature=360.0,
            outlet_temperature=300.0,
            method=method,
            start="outlet",
        )

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        quick = traverse()
        monkeypatch.setattr(BlackOil, "_single_state", lambda self, p, t: None)
        monkeypatch.setattr(liquid, "_surface_tension_point", lambda *args: math.nan)
        monkeypatch.setattr(liquid, "_viscosity_point", lambda *args: math.nan)
        slow = traverse()
    for name in ("pressure", "temperature", "holdup", "friction", "vsl", "vsg"):
        np.testing.assert_array_equal(getattr(quick, name), getattr(slow, name), err_msg=name)
    assert quick.regime == slow.regime


def test_a_report_of_another_kind_is_left_to_the_arrays(monkeypatch: pytest.MonkeyPatch) -> None:
    """The floats pass on the ranges of the compressibility and viscosities, nothing else."""
    single_water = BlackOil._single_water

    def warned(self: BlackOil, *args: float) -> tuple[float, float, float]:
        report("water that needs a look", RodliftWarning)
        return single_water(self, *args)

    assert taken(GASSY, 3.0e6, 330.0)
    monkeypatch.setattr(BlackOil, "_single_water", warned)
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # nothing is issued by the path that gives up
        assert GASSY._single_state(3.0e6, 330.0) is None
