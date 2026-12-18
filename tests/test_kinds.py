"""Every number of a public class says what kind of quantity it is (#381).

The kind is declared once, with the field (``rodlift._kinds``), and from it come the unit
of a value that is read from data, the schema of the data, and the unit of a result that
is written in another one. These tests hold the declarations to the classes: every number
has one, none is left on a field that holds no number, and the unit of the kind is the
unit that the documentation of the field gives.
"""

from __future__ import annotations

import dataclasses
import importlib
import inspect
import pkgutil
import re
import types
import typing
from collections.abc import Sequence
from typing import Any, Final

import numpy as np
import pytest

import rodlift
from rodlift import _data, _kinds
from rodlift._data import Input
from rodlift._kinds import count_of, declare, declared, kind_of, kinds_of, of_kind, switch_of
from rodlift._results import Result
from rodlift.units import UNITS_BY_KIND


def _public_classes() -> dict[str, type]:
    """Every class that a public module exports, by its name."""
    found: dict[str, type] = {}
    for info in pkgutil.walk_packages(rodlift.__path__, "rodlift."):
        if any(part.startswith("_") for part in info.name.split(".")):
            continue
        module = importlib.import_module(info.name)
        for name in getattr(module, "__all__", ()):
            member = getattr(module, name)
            if inspect.isclass(member):
                assert found.setdefault(name, member) is member, f"two classes are named {name}"
    return found


CLASSES: Final = _public_classes()
DATACLASSES: Final = {name: cls for name, cls in CLASSES.items() if dataclasses.is_dataclass(cls)}
#: What rodlift makes and returns that is neither a result nor an input: the record of
#: what a correlation covers, and the damping coefficients of a rod section.
RECORDS: Final = frozenset({"CorrelationLimits", "DampingCoefficients"})
FIELDS: Final = [
    (name, field.name)
    for name, cls in sorted(DATACLASSES.items())
    for field in dataclasses.fields(cls)
]


def _holds_numbers(annotation: Any) -> bool:
    """Whether a value of the type ``annotation`` is a number or is made of numbers."""
    if annotation in (float, int):
        return True
    if isinstance(annotation, typing.TypeVar):  # a record of floats, or of arrays
        return _holds_numbers(annotation.__bound__)
    origin = typing.get_origin(annotation)
    # A recent NumPy writes its array type as an alias, which names the array class.
    origin = typing.get_origin(getattr(origin, "__value__", None)) or origin
    if origin is np.ndarray:
        return True
    if origin in (typing.Union, types.UnionType, tuple, Sequence):
        return any(_holds_numbers(member) for member in typing.get_args(annotation))
    return False


# --------------------------------------------------------------------------- #
# The classes
# --------------------------------------------------------------------------- #
def test_every_public_dataclass_is_a_result_an_input_or_a_record() -> None:
    assert len(DATACLASSES) >= 40
    assert set(DATACLASSES) >= RECORDS
    for name, cls in DATACLASSES.items():
        groups = [issubclass(cls, Result), issubclass(cls, Input), name in RECORDS]
        assert sum(groups) == 1, f"{name} is one of three: a result, an input, a record"


def test_the_input_classes_are_the_classes_that_have_a_description_as_data() -> None:
    inputs = {name for name, cls in CLASSES.items() if issubclass(cls, Input)}
    described = {cls.__name__ for cls in _data.describable()}
    assert inputs - {"Case"} == described
    assert "Case" in inputs  # which describes itself: its parts, and the version of the format
    # The base adds no dictionary to the objects: every class above them has slots.
    for cls in (*_data.describable(), CLASSES["Case"]):
        without = [base.__name__ for base in cls.__mro__[:-1] if "__slots__" not in vars(base)]
        assert not without, f"{cls.__name__} has a base without __slots__: {without}"


# --------------------------------------------------------------------------- #
# The fields
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(("name", "field"), FIELDS, ids=[f"{c}.{f}" for c, f in FIELDS])
def test_a_field_declares_a_kind_if_and_only_if_it_holds_numbers(name: str, field: str) -> None:
    cls = DATACLASSES[name]
    hint = typing.get_type_hints(cls)[field]
    (declaration,) = (f for f in dataclasses.fields(cls) if f.name == field)
    if _holds_numbers(hint):
        assert declared(declaration), (
            f"{name}.{field} holds numbers: say their kind with "
            "field(metadata=of_kind(...)), or of_kind(None) for a number without a unit"
        )
    else:
        assert not declared(declaration), f"{name}.{field} holds no number and declares a kind"


def test_the_kinds_are_kinds_of_the_units() -> None:
    used: set[str] = set()
    for name, field in FIELDS:
        (declaration,) = (f for f in dataclasses.fields(DATACLASSES[name]) if f.name == field)
        if not declared(declaration):
            continue
        kinds = [kind_of(declaration)]
        switch = switch_of(declaration)
        if switch is not None:
            kinds.append(switch[1])
        for kind in kinds:
            used.update(one for one in (kind if isinstance(kind, tuple) else (kind,)) if one)
    assert used <= set(UNITS_BY_KIND)
    # A kind that no field and no argument has would be a list of units without a use.
    arguments = {
        kind
        for kinds in _data._METHOD_KINDS.values()
        for kind in kinds.values()
        if isinstance(kind, str)
    }
    unused = set(UNITS_BY_KIND) - used - arguments
    assert unused == {"gas_rate", "temperature_difference"}  # arguments of functions


#: How the documentation of a field writes the unit of each kind.
WRITTEN: Final = {
    "pressure": r"\bPa\b",
    "pressure_difference": r"\bPa\b",
    "temperature": r"\bK\b",
    "length": r"\bm\b",
    "area": r"m²",
    "liquid_rate": r"m³/s",
    "gas_oil_ratio": r"m³/m³",
    "viscosity": r"Pa·s",
    "kinematic_viscosity": r"m²/s",
    "density": r"kg/m³",
    "force": r"\bN\b",
    "torque": r"N·m",
    "stress": r"\bPa\b",
    "pumping_speed": r"strokes per minute|strokes/min",
    "time": r"\bs\b",
    "damping_coefficient": r"1/s",
    "power": r"\bW\b",
    "angle": r"\brad\b",
    "fraction": r"fraction|0-1|from 0 to 1",
    "compressibility": r"1/Pa",
    "surface_tension": r"N/m",
    "velocity": r"m/s",
    "pressure_gradient": r"Pa/m",
    "productivity_index": r"m³/s/Pa",
}
#: The two fields whose documentation says the unit in other words.
IN_OTHER_WORDS: Final = {
    ("BlackOil", "gor"): "standard m³ of gas per standard m³ of oil",
    ("TraverseResult", "holdup"): "Liquid holdup",
}


@pytest.mark.skipif(rodlift.__doc__ is None, reason="python -OO removes the documentation")
@pytest.mark.parametrize(("name", "field"), FIELDS, ids=[f"{c}.{f}" for c, f in FIELDS])
def test_the_unit_of_the_kind_is_the_unit_that_the_documentation_gives(
    name: str, field: str
) -> None:
    cls = DATACLASSES[name]
    (declaration,) = (f for f in dataclasses.fields(cls) if f.name == field)
    if not declared(declaration):
        return
    summary, entries = _data.described(cls.__doc__)
    assert field in entries, f"{name}.{field} is not documented under Attributes"
    kind = kind_of(declaration)
    for one in kind if isinstance(kind, tuple) else (kind,):
        if one is None:
            continue
        if (name, field) in IN_OTHER_WORDS:
            assert IN_OTHER_WORDS[name, field] in entries[field]
            continue
        # The unit is with the field, or in the first lines for a class of one unit.
        assert re.search(WRITTEN[one], f"{entries[field]} {summary}"), (
            f"{name}.{field} is declared as a {one}, and its documentation does not give "
            f"the unit of one: {entries[field]!r}"
        )


def test_every_kind_that_a_field_has_is_looked_for_in_its_documentation() -> None:
    assert set(WRITTEN) == set(UNITS_BY_KIND) - {"gas_rate", "temperature_difference"}
    assert set(IN_OTHER_WORDS) <= set(FIELDS)


# --------------------------------------------------------------------------- #
# Named tuples
# --------------------------------------------------------------------------- #
def test_a_named_tuple_of_numbers_declares_the_kinds_of_its_fields() -> None:
    named = {
        name: cls
        for name, cls in CLASSES.items()
        if issubclass(cls, tuple) and hasattr(cls, "_fields")
    }
    assert {"Diagnostic", "PseudoCritical"} <= set(named)
    for name, cls in named.items():
        hints = typing.get_type_hints(cls)
        numbers = [field for field in cls._fields if _holds_numbers(hints[field])]
        kinds = kinds_of(cls)
        if numbers:
            assert kinds is not None, f"say the kinds of the fields of {name} with declare()"
            assert list(kinds) == numbers
        else:
            assert kinds is None, f"{name} holds no number and declares kinds"
    assert kinds_of(named["PseudoCritical"]) == {
        "pressure": "pressure",
        "temperature": "temperature",
    }
    assert kinds_of(named["Diagnostic"]) is None
    assert kinds_of(dict) is None


# --------------------------------------------------------------------------- #
# The declaration itself
# --------------------------------------------------------------------------- #
def test_a_declaration_is_read_back() -> None:
    @dataclasses.dataclass
    class Sample:
        diameter: float = dataclasses.field(default=0.1, metadata=of_kind("length"))
        factor: float = dataclasses.field(default=1.0, metadata=of_kind(None))
        rows: tuple[tuple[float, float], ...] = dataclasses.field(
            default=(), metadata=of_kind("length", None)
        )
        points: tuple[float, ...] = dataclasses.field(
            default=(), metadata=of_kind("force", count=(8, 100))
        )
        reference: tuple[float, float] = dataclasses.field(
            default=(300.0, 1e-3),
            metadata=of_kind("temperature", "viscosity", when=("kinematic", ("temperature", None))),
        )
        name: str = ""

    by_name = {field.name: field for field in dataclasses.fields(Sample)}
    assert kind_of(by_name["diameter"]) == "length"
    assert kind_of(by_name["factor"]) is None
    assert declared(by_name["factor"])
    assert kind_of(by_name["rows"]) == ("length", None)
    assert count_of(by_name["points"]) == (8, 100)
    assert count_of(by_name["diameter"]) is None
    assert switch_of(by_name["reference"]) == ("kinematic", ("temperature", None))
    assert switch_of(by_name["diameter"]) is None
    assert not declared(by_name["name"])
    assert kind_of(by_name["name"]) is None
    with pytest.raises(TypeError):  # the declaration of a field is not changed afterwards
        by_name["diameter"].metadata["kind"] = "force"  # type: ignore[index]


def test_a_kind_that_is_not_one_is_refused_where_it_is_declared() -> None:
    not_a_kind = "'lenght' is not a kind of rodlift.units.UNITS_BY_KIND"
    with pytest.raises(ValueError, match=not_a_kind):
        of_kind("lenght")
    with pytest.raises(ValueError, match=not_a_kind):
        of_kind("length", "lenght")
    with pytest.raises(ValueError, match=not_a_kind):
        of_kind("length", when=("flag", ("lenght",)))
    with pytest.raises(TypeError, match=r"of_kind\(\) takes the kind of the field, or None"):
        of_kind()

    class Pair(typing.NamedTuple):
        low: float
        high: float

    with pytest.raises(TypeError, match="Pair has the fields low, high, got low"):
        declare(Pair, low="length")
    with pytest.raises(ValueError, match=not_a_kind):
        declare(Pair, low="length", high="lenght")
    assert kinds_of(Pair) is None
    declare(Pair, low="length", high=None)
    try:
        assert kinds_of(Pair) == {"low": "length", "high": None}
    finally:
        del _kinds._DECLARED[Pair]


# --------------------------------------------------------------------------- #
# The class methods that build an input
# --------------------------------------------------------------------------- #
def _builders(cls: type) -> list[str]:
    """The public class methods of ``cls`` that return an object of it."""
    found = []
    for name, member in vars(cls).items():
        if name.startswith("_") or not isinstance(member, classmethod):
            continue
        returns = inspect.signature(inspect.unwrap(member.__func__)).return_annotation
        if returns in ("Self", cls.__name__, cls):
            found.append(f"{cls.__name__}.{name}")
    return found


def test_every_class_method_that_builds_an_input_can_be_named_in_the_data() -> None:
    builders = {name for cls in _data.describable() for name in _builders(cls)}
    assert builders - {f"{cls.__name__}.from_dict" for cls in _data.describable()} == set(
        _data._METHOD_KINDS
    )
    assert len(_data._METHOD_KINDS) == 11


def test_the_arguments_of_those_class_methods_have_their_kinds() -> None:
    """A number that an argument takes has a kind, and no kind is given to another argument."""
    for name, kinds in _data._METHOD_KINDS.items():
        owner, _, method = name.partition(".")
        function = getattr(CLASSES[owner], method)
        hints = typing.get_type_hints(function)
        takes = {
            argument
            for argument in inspect.signature(function).parameters
            if _holds_numbers(hints[argument])
        }
        assert takes == set(kinds), name
    documented = {
        name: _data.described(
            getattr(CLASSES[name.partition(".")[0]], name.partition(".")[2]).__doc__
        )
        for name in _data._METHOD_KINDS
    }
    for name, kinds in _data._METHOD_KINDS.items():
        summary, entries = documented[name]
        for argument, kind in kinds.items():
            assert argument in entries, f"{name}({argument}) is not documented"
            if isinstance(kind, str):
                assert re.search(WRITTEN[kind], f"{entries[argument]} {summary}"), (name, argument)
