"""A number returns a float and an array returns an array, for a type checker too (#89).

``assert_type`` is checked by mypy, which runs on the tests with the settings of the
package (strict); at run time it returns its argument, and the tests check the values.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
import typing
from typing import Any, assert_type

import numpy as np
import pytest

import rodlift
import rodlift._typing
import rodlift.typing
from rodlift import units
from rodlift._typing import ArrayLike
from rodlift.inflow import InflowPerformance, VogelIPR
from rodlift.pvt import BlackOil, FluidProperties
from rodlift.pvt.gas import PseudoCritical, pseudo_critical_properties, z_factor
from rodlift.pvt.oil import solution_gor
from rodlift.rodpump import (
    CrankCounterbalance,
    PumpingUnit,
    SurfaceMotion,
    TorqueComponents,
    gearbox_torque,
    goodman_allowable_stress,
)
from rodlift.typing import FloatArray, FloatOrArray

ARRAY = np.array([2.0e6, 8.0e6])
FLUID = BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3)


def test_the_script_of_the_issue_type_checks() -> None:
    """Plain assignments of a user's script, which failed ``mypy --strict``."""
    t: float = units.degf_to_k(180.0)
    fluid = BlackOil(api=32.0, gas_sg=0.75, gor=units.scf_per_stb_to_m3_per_m3(600))
    rs: float = fluid.properties(8.0e6, t).rs
    assert isinstance(t, float)
    assert isinstance(rs, float)


def test_one_argument() -> None:
    assert isinstance(assert_type(units.psi_to_pa(100.0), float), float)
    assert isinstance(assert_type(units.psi_to_pa(100), float), float)
    assert isinstance(assert_type(units.psi_to_pa(ARRAY), FloatArray), np.ndarray)
    assert isinstance(assert_type(units.psi_to_pa([100.0, 200.0]), FloatArray), np.ndarray)
    assert isinstance(assert_type(units.psi_to_pa(np.arange(3)), FloatArray), np.ndarray)
    # The limit of the pattern, which is that of NumPy's own functions: a type checker
    # takes the first overload that fits, so what is not known to be a number is taken
    # for an array. Each of these is a number at run time: a value typed as array-like,
    # one typed as "float or array", and an array of no dimensions.
    array_like: ArrayLike = 100.0
    assert isinstance(assert_type(units.psi_to_pa(array_like), FloatArray), float)
    either: FloatOrArray = 100.0
    assert isinstance(assert_type(units.psi_to_pa(either), FloatArray), float)
    assert isinstance(assert_type(units.psi_to_pa(np.array(100.0)), FloatArray), float)


def test_several_arguments() -> None:
    assert isinstance(assert_type(z_factor(8.0e6, 350.0, 0.7), float), float)
    assert isinstance(assert_type(z_factor(ARRAY, 350.0, 0.7), FloatArray), np.ndarray)
    # An array in any of the array arguments.
    later = assert_type(z_factor(8.0e6, np.array([330.0, 350.0]), 0.7), FloatArray)
    assert isinstance(later, np.ndarray)
    assert isinstance(assert_type(solution_gor(8.0e6, 350.0, 32.0, 0.75), float), float)
    assert isinstance(assert_type(goodman_allowable_stress(ARRAY, 7.9e8), FloatArray), np.ndarray)


def test_methods() -> None:
    curve = VogelIPR(20e6, 1e-3)
    assert isinstance(assert_type(curve.rate(1.0e7), float), float)
    assert isinstance(assert_type(curve.rate(ARRAY), FloatArray), np.ndarray)
    assert isinstance(assert_type(curve.pressure(5e-4), float), float)
    assert isinstance(assert_type(FLUID.bubble_point(350.0), float), float)
    motion = SurfaceMotion.harmonic(stroke_length=2.0, strokes_per_minute=8.0)
    assert isinstance(assert_type(motion.position(1.0), float), float)
    assert isinstance(assert_type(motion.position(np.array([0.0, 1.0])), FloatArray), np.ndarray)
    # A curve of the user's needs one signature: the protocol has no overloads.
    known_as: InflowPerformance = curve
    assert isinstance(assert_type(known_as.rate(1.0e7), FloatOrArray), float)


def test_fluid_properties_are_floats_or_arrays() -> None:
    one = assert_type(FLUID.properties(8.0e6, 350.0), FluidProperties[float])
    assert isinstance(assert_type(one.rs, float), float)
    many = assert_type(FLUID.properties(ARRAY, 350.0), FluidProperties[FloatArray])
    assert isinstance(assert_type(many.rs, FloatArray), np.ndarray)
    along = assert_type(FLUID.properties(8.0e6, [330.0, 350.0]), FluidProperties[FloatArray])
    assert isinstance(along.bo, np.ndarray)

    # A record of floats, or of arrays, is a record: a function that takes any takes both.
    def oil_density(properties: FluidProperties) -> FloatOrArray:
        return properties.oil_density

    assert oil_density(one) == one.oil_density
    assert np.array_equal(oil_density(many), many.oil_density)
    assert FluidProperties[float] is not FluidProperties  # generic at run time as well


def test_records_of_floats_or_arrays() -> None:
    """A record that the issue (#290) found holding a float or an array to a type checker."""
    critical = assert_type(pseudo_critical_properties(0.7), PseudoCritical[float])
    temperature: float = critical.temperature  # the line of the issue
    assert isinstance(temperature, float)
    assert isinstance(assert_type(critical.pressure, float), float)
    gases = assert_type(pseudo_critical_properties([0.7, 0.8]), PseudoCritical[FloatArray])
    assert isinstance(assert_type(gases.temperature, FloatArray), np.ndarray)
    mixed = assert_type(
        pseudo_critical_properties(0.7, np.array([0.0, 0.05])), PseudoCritical[FloatArray]
    )
    assert mixed.pressure.shape == (2,)
    unit = PumpingUnit(
        geometry="class_i", a=2.82, c=2.44, p=2.9, r=0.94, k=3.84, i=2.44, strokes_per_minute=8.0
    )
    weights = CrankCounterbalance(max_moment=1.0e4)
    one = assert_type(gearbox_torque(unit, weights, 1.0, 3.0e4), TorqueComponents[float])
    assert isinstance(assert_type(one.net, float), float)
    angles = np.array([0.5, 1.0])
    many = assert_type(gearbox_torque(unit, weights, angles, 3.0e4), TorqueComponents[FloatArray])
    assert isinstance(assert_type(many.net, FloatArray), np.ndarray)
    assert PseudoCritical[float] is not PseudoCritical  # generic at run time as well
    assert TorqueComponents[float] is not TorqueComponents


def test_the_aliases_are_public() -> None:
    """``rodlift.typing`` holds the aliases that the package itself uses."""
    assert rodlift.typing.FloatArray is rodlift._typing.FloatArray
    assert rodlift.typing.FloatOrArray is rodlift._typing.FloatOrArray
    assert rodlift.typing.__all__ == ["FloatArray", "FloatOrArray"]


def _holds_a_float_or_an_array(function: Any, returned: str) -> bool:
    """Whether the class that ``function`` returns has a field of a float or an array.

    A field that is a ``FloatOrArray`` or the type variable of a generic record. The
    annotations of a named tuple are forward references, those of a dataclass strings.
    """
    record = function.__globals__.get(returned)
    if not inspect.isclass(record):
        return False
    annotations: dict[str, Any] = {}
    for base in reversed(record.__mro__):
        annotations.update(getattr(base, "__annotations__", {}))
    held = (getattr(a, "__forward_arg__", a) for a in annotations.values())
    return any(a in {"FloatOrArray", "ValueT_co"} for a in held)


def _vectorised() -> list[tuple[str, Any]]:
    """Every public function and method that returns a float or an array, or a record of
    them (as ``FluidProperties``)."""
    found: dict[str, Any] = {}
    for info in pkgutil.walk_packages(rodlift.__path__, "rodlift."):
        if any(part.startswith("_") for part in info.name.split(".")):
            continue
        module = importlib.import_module(info.name)
        for name in getattr(module, "__all__", ()):
            member = inspect.getattr_static(module, name, None)
            candidates = [(name, member)]
            if inspect.isclass(member) and not getattr(member, "_is_protocol", False):
                candidates = [
                    (f"{name}.{key}", value)
                    for key, value in vars(member).items()
                    if not key.startswith("_")
                ]
            for label, candidate in candidates:
                function = inspect.unwrap(candidate) if callable(candidate) else None
                if not inspect.isfunction(function):
                    continue
                returned = function.__annotations__.get("return")
                if returned == "FloatOrArray" or (
                    isinstance(returned, str) and _holds_a_float_or_an_array(function, returned)
                ):
                    found[f"{function.__module__}.{label}"] = function
    return sorted(found.items())


VECTORISED = _vectorised()


def test_the_functions_were_found() -> None:
    names = [name for name, _ in VECTORISED]
    assert len(names) >= 75
    assert "rodlift.units.psi_to_pa" in names
    assert "rodlift.pvt.gas.z_factor" in names
    assert "rodlift.inflow.VogelIPR.rate" in names
    assert "rodlift.rodpump.kinematics.PumpingUnit.position" in names
    # Records of floats or of arrays.
    assert "rodlift.pvt.black_oil.BlackOil.properties" in names
    assert "rodlift.pvt.gas.pseudo_critical_properties" in names
    assert "rodlift.rodpump.torque.gearbox_torque" in names


@pytest.mark.parametrize(("name", "function"), VECTORISED, ids=[n for n, _ in VECTORISED])
def test_every_vectorised_function_has_the_overloads(name: str, function: Any) -> None:
    """Numbers give a float; the arguments of the function itself give an array."""
    numbers, arrays = typing.get_overloads(function)
    own = inspect.signature(function).parameters
    returned = function.__annotations__["return"]
    of = (
        "{}" if returned == "FloatOrArray" else returned + "[{}]"
    )  # a record: of floats, or of arrays
    assert numbers.__annotations__["return"] == of.format("float")
    assert arrays.__annotations__["return"] == of.format("FloatArray")
    of_numbers = inspect.signature(numbers).parameters
    of_arrays = inspect.signature(arrays).parameters
    assert list(of_numbers) == list(of_arrays) == list(own)
    assert [p.annotation for p in of_arrays.values()] == [p.annotation for p in own.values()]
    assert [p.kind for p in of_numbers.values()] == [p.kind for p in own.values()]
    array_like = [name for name, p in own.items() if "ArrayLike" in str(p.annotation)]
    assert array_like, name
    for argument, parameter in own.items():
        expected = parameter.annotation
        if isinstance(expected, str):  # ``self`` has none
            expected = expected.replace("ArrayLike", "float")
        assert of_numbers[argument].annotation == expected
        # An argument that may be left out may be left out in both.
        for overload in (of_numbers, of_arrays):
            assert (overload[argument].default is inspect.Parameter.empty) == (
                parameter.default is inspect.Parameter.empty
            )
