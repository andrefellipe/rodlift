"""Input objects from plain data and back, and the JSON Schema of the data (internal).

Plain data are what JSON and TOML hold: mappings, lists, text, numbers, booleans and, in
JSON, null. The rules of the format are few, and they are here and nowhere else:

- **An object is a mapping of the arguments that build it**, under their names: the
  fields of its class, or the arguments of one of the class methods that build it. The
  key ``type`` says which: the name of the class (``"PumpingUnit"``) or of the class
  method (``"Pipe.vertical_well"``). It may be left out where one class alone can stand
  and the object is described by its fields.
- **A number of a kind of quantity** is a number in the unit of rodlift, or a value with
  its unit: the text ``"2.441 in"`` or the mapping ``{"value": 2.441, "unit": "in"}``.
  Several numbers of one kind are a list of them, or one mapping whose value is the
  list. The kinds and their units are those of :mod:`rodlift.units`, and the kind of
  each field is declared with it (``rodlift._kinds``).
- **The classes check the data.** An object is built by the constructor that Python code
  calls. What this module checks is the form: that a number is a number, a unit a unit
  of the kind, and that every key is an argument.
- **A refusal says where, and is short.** Its message starts with the place in the data,
  has a value of the data in a few words (:func:`short`), and is :func:`bounded`
  whatever a class or a parser wrote into it.

The JSON Schema says the same of the form, from the same declarations. The description
of a whole well, with its parts and the version of the format, is :mod:`rodlift.case`.
"""

from __future__ import annotations

import collections.abc
import dataclasses
import difflib
import functools
import inspect
import math
import re
import reprlib
import types
import typing
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any, Final, Self, TypeAlias

import numpy as np

from rodlift import units
from rodlift._kinds import Kind, count_of, declared, kind_of, switch_of
from rodlift.exceptions import InvalidInputError

__all__ = [
    "TYPE",
    "Input",
    "SchemaBuilder",
    "bounded",
    "describable",
    "described",
    "documented",
    "listed",
    "nearest",
    "read",
    "read_number",
    "read_quantity",
    "refuse",
    "require_class",
    "short",
    "shown",
    "unit_name",
    "whole",
    "write",
]

TYPE: Final = "type"
"""The key that says which class, or which of its class methods, builds an object."""

_VALUE: Final = "value"
_UNIT: Final = "unit"
_NO_UNIT: Final = "1"
"""The unit of a fraction: a number of that kind says all that there is to say."""
_UNDECLARED: Final = object()
"""The kind of a field that declares none: a number there is a defect of the class."""


# --------------------------------------------------------------------------- #
# What a value may be
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class _Number:
    """One number of a kind of quantity, or without a unit; ``whole`` for an integer."""

    kind: str | None
    whole: bool = False


@dataclass(frozen=True)
class _Text:
    """Text. ``choices`` are the names that the type lists; ``closed`` if it takes no other."""

    choices: tuple[str, ...] = ()
    closed: bool = True


@dataclass(frozen=True)
class _Flag:
    """True or false."""


@dataclass(frozen=True)
class _Object:
    """An object of one of ``classes``."""

    classes: tuple[type, ...]


@dataclass(frozen=True)
class _Several:
    """Any number of values of one shape, or between ``count[0]`` and ``count[1]`` of them."""

    item: _Shape
    count: tuple[int, int] | None = None


@dataclass(frozen=True)
class _Row:
    """A fixed number of values, each of its own shape."""

    items: tuple[_Shape, ...]


@dataclass(frozen=True)
class _Maybe:
    """A value that may be absent (``None`` in Python, null in JSON)."""

    inner: _Shape


@dataclass(frozen=True)
class _OneOrSeveral:
    """One number, or several of them (one for each section of a pipe, for example)."""

    one: _Number
    several: _Several


_Shape: TypeAlias = _Number | _Text | _Flag | _Object | _Several | _Row | _Maybe | _OneOrSeveral


@dataclass(frozen=True)
class _Argument:
    """One argument of a form: a field of a class or a parameter of a class method."""

    name: str
    shape: _Shape
    required: bool
    default: object = dataclasses.MISSING
    switch: tuple[str, _Shape] | None = None  # a flag of the object, and the shape with it
    description: str = ""


@dataclass(frozen=True)
class _Form:
    """One way to build an object: a class by its fields, or one of its class methods."""

    name: str
    cls: type
    build: Callable[..., Any]
    arguments: tuple[_Argument, ...]
    description: str = ""


@dataclass(frozen=True)
class _Family:
    """The classes that may stand in one place: those of a protocol, or of a union."""

    name: str
    classes: tuple[type, ...]
    description: str


@dataclass(frozen=True)
class _Formats:
    """Every class that has a description as data, and the forms of each."""

    own: Mapping[type, _Form]  # the form of each class by its fields
    methods: Mapping[type, tuple[_Form, ...]]  # the class methods that build each class
    families: tuple[_Family, ...]
    typed: frozenset[type]  # the classes that say their type when they are written
    units_required: bool = False
    """Whether a quantity that has a unit is refused without it (see :func:`read`)."""

    def forms(self, classes: tuple[type, ...]) -> dict[str, _Form]:
        """The forms that may stand where an object of ``classes`` is expected, by name."""
        found: dict[str, _Form] = {}
        for cls in classes:
            found[self.own[cls].name] = self.own[cls]
            for form in self.methods.get(cls, ()):
                found[form.name] = form
        return found


# The kinds of the numbers that the class methods take, which have no field to say it.
_METHOD_KINDS: Final[Mapping[str, Mapping[str, Kind]]] = {
    "Pipe.vertical_well": {"depth": "length", "diameter": "length", "roughness": "length"},
    "Pipe.straight": {
        "length": "length",
        "inclination": "angle",
        "diameter": "length",
        "roughness": "length",
    },
    "Rates.from_liquid": {"liquid_rate": "liquid_rate", "water_cut": "fraction"},
    "TemperatureProfile.for_pipe": {
        "inlet_temperature": "temperature",
        "outlet_temperature": "temperature",
        "relaxation_distance": "length",
    },
    "LinearIPR.from_test": {
        "reservoir_pressure": "pressure",
        "rate": "liquid_rate",
        "pressure": "pressure",
    },
    "VogelIPR.from_test": {
        "reservoir_pressure": "pressure",
        "rate": "liquid_rate",
        "pressure": "pressure",
        "flow_efficiency": None,
    },
    "FetkovichIPR.from_test": {
        "reservoir_pressure": "pressure",
        "rate": "liquid_rate",
        "pressure": "pressure",
        "exponent": None,
    },
    "FetkovichIPR.from_tests": {
        "reservoir_pressure": "pressure",
        "rates": "liquid_rate",
        "pressures": "pressure",
    },
    "WigginsIPR.from_test": {
        "reservoir_pressure": "pressure",
        "oil_rate": "liquid_rate",
        "water_rate": "liquid_rate",
        "pressure": "pressure",
    },
    "CompositeIPR.from_test": {
        "reservoir_pressure": "pressure",
        "rate": "liquid_rate",
        "pressure": "pressure",
        "bubble_point": "pressure",
        "water_cut": "fraction",
    },
    "SurfaceMotion.harmonic": {"stroke_length": "length", "strokes_per_minute": "pumping_speed"},
}


# --------------------------------------------------------------------------- #
# The documentation of a field, for the schema
# --------------------------------------------------------------------------- #
_ROLE: Final = re.compile(r":[a-z]+:`~?([^`]+)`")
_SENTENCE_END: Final = re.compile(r"(?<=[^.\s][.])\s+(?=[A-Z`\"“(*])")


def _plain_text(text: str) -> str:
    """The text of a docstring without its markup: roles, and the marks of code and of bold."""
    text = _ROLE.sub(lambda m: m[1].rpartition(".")[2] if m[0].count("~") else m[1], text)
    return text.replace("``", "").replace("`", "").replace("**", "")


def _first_sentence(text: str) -> str:
    return _plain_text(_SENTENCE_END.split(text, maxsplit=1)[0])


def described(doc: str | None) -> tuple[str, dict[str, str]]:
    """The first paragraph of a docstring, and the text of each attribute or parameter.

    The sections are those of the NumPy style: a title, a line of dashes, and for each
    name (or names, with commas) the lines that describe it, indented.
    """
    if not doc:  # Python run with -OO
        return "", {}
    lines = inspect.cleandoc(doc).splitlines()

    def joined(part: list[str]) -> str:
        return " ".join(line.strip() for line in part if line.strip())

    end = next((i for i, line in enumerate(lines) if not line.strip()), len(lines))
    entries: dict[str, str] = {}
    titles = [
        i
        for i in range(len(lines) - 1)
        if lines[i + 1].startswith("---") and set(lines[i + 1]) == {"-"}
    ]
    for index, start in enumerate(titles):
        if lines[start] not in ("Attributes", "Parameters"):
            continue
        stop = titles[index + 1] if index + 1 < len(titles) else len(lines)
        names: list[str] = []
        text: list[str] = []
        for line in [*lines[start + 2 : stop], "end"]:
            if line and not line.startswith(" "):
                for name in names:
                    entries[name] = joined(text)
                names = [name.strip() for name in line.partition(":")[0].split(",")]
                text = []
            else:
                text.append(line)
    return joined(lines[:end]), entries


def documented(doc: str | None) -> tuple[str, dict[str, str]]:
    """The first sentence of a docstring, and that of each of its attributes or parameters."""
    summary, entries = described(doc)
    return _first_sentence(summary), {name: _first_sentence(text) for name, text in entries.items()}


# --------------------------------------------------------------------------- #
# The shape of a field, from its type and its kind
# --------------------------------------------------------------------------- #
def _one_kind(kind: object, where: str) -> str | None:
    if kind is _UNDECLARED or isinstance(kind, tuple):
        msg = f"{where} holds a number and does not declare its kind (rodlift._kinds.of_kind)"
        raise TypeError(msg)
    return typing.cast("str | None", kind)


def _shape(
    annotation: Any,
    kind: object,
    where: str,
    families: Mapping[object, tuple[type, ...]],
    count: tuple[int, int] | None = None,
) -> _Shape:
    """The shape of the values of a field of type ``annotation`` and kind ``kind``."""
    origin = typing.get_origin(annotation)
    if annotation is float:
        return _Number(_one_kind(kind, where))
    if annotation is int:
        _one_kind(kind, where)
        return _Number(None, whole=True)
    if annotation is bool:
        return _Flag()
    if annotation is str:
        return _Text(closed=False)
    if origin is typing.Literal:
        return _Text(tuple(str(choice) for choice in typing.get_args(annotation)))
    if annotation in families:
        return _Object(families[annotation])
    if origin in (typing.Union, types.UnionType):
        return _union(annotation, kind, where, families)
    if origin in (tuple, collections.abc.Sequence):
        arguments = typing.get_args(annotation)
        if origin is tuple and not (len(arguments) == 2 and arguments[1] is Ellipsis):
            kinds = kind if isinstance(kind, tuple) else (kind,) * len(arguments)
            if len(kinds) != len(arguments):
                msg = f"{where} has rows of {len(arguments)} values and {len(kinds)} kinds"
                raise TypeError(msg)
            return _Row(
                tuple(
                    _shape(argument, one, where, families)
                    for argument, one in zip(arguments, kinds, strict=True)
                )
            )
        return _Several(_shape(arguments[0], kind, where, families), count)
    if inspect.isclass(annotation) and dataclasses.is_dataclass(annotation):
        return _Object((annotation,))
    msg = f"{where} is of a type that has no description as data: {annotation!r}"
    raise TypeError(msg)


def _union(
    annotation: Any, kind: object, where: str, families: Mapping[object, tuple[type, ...]]
) -> _Shape:
    """The shape of a union: an optional value, text of several sorts, one number or several."""
    members = typing.get_args(annotation)
    rest = [member for member in members if member is not type(None)]
    shape: _Shape
    if len(rest) == 1:
        shape = _shape(rest[0], kind, where, families)
    elif any(member is str for member in rest):
        # A name of the package, another name, or a function, which is not data.
        choices = [
            str(choice)
            for member in rest
            if typing.get_origin(member) is typing.Literal
            for choice in typing.get_args(member)
        ]
        shape = _Text(tuple(choices), closed=False)
    elif float in rest and len(rest) == 2:
        one = _Number(_one_kind(kind, where))
        other = next(member for member in rest if member is not float)
        several = _shape(other, kind, where, families)
        if not isinstance(several, _Several):
            msg = f"{where} is a number or {other!r}, which has no description as data"
            raise TypeError(msg)
        shape = _OneOrSeveral(one, several)
    else:
        msg = f"{where} is of a type that has no description as data: {annotation!r}"
        raise TypeError(msg)
    return _Maybe(shape) if len(rest) < len(members) else shape


def _class_form(cls: type, families: Mapping[object, tuple[type, ...]]) -> _Form:
    """The form of a class by its fields."""
    hints = typing.get_type_hints(cls)
    summary, entries = documented(cls.__doc__)
    arguments = []
    for field in dataclasses.fields(cls):
        if not field.init:
            continue
        where = f"{cls.__name__}.{field.name}"
        kind: object = kind_of(field) if declared(field) else _UNDECLARED
        shape = _shape(hints[field.name], kind, where, families, count_of(field))
        switch = switch_of(field)
        required = field.default is dataclasses.MISSING and (
            field.default_factory is dataclasses.MISSING
        )
        arguments.append(
            _Argument(
                name=field.name,
                shape=shape,
                required=required,
                default=field.default,
                switch=None
                if switch is None
                else (switch[0], _shape(hints[field.name], switch[1], where, families)),
                description=entries.get(field.name, ""),
            )
        )
    return _Form(cls.__name__, cls, cls, tuple(arguments), summary)


def _method_form(cls: type, method: str, families: Mapping[object, tuple[type, ...]]) -> _Form:
    """The form of a class method that builds an object of ``cls``."""
    name = f"{cls.__name__}.{method}"
    function = getattr(cls, method)
    hints = typing.get_type_hints(function)
    kinds = _METHOD_KINDS[name]
    summary, entries = documented(function.__doc__)
    arguments = []
    for parameter in inspect.signature(function).parameters.values():
        where = f"{name}({parameter.name})"
        kind = kinds.get(parameter.name, _UNDECLARED)
        required = parameter.default is inspect.Parameter.empty
        arguments.append(
            _Argument(
                name=parameter.name,
                shape=_shape(hints[parameter.name], kind, where, families),
                required=required,
                default=dataclasses.MISSING if required else parameter.default,
                description=entries.get(parameter.name, ""),
            )
        )
    unknown = sorted(set(kinds) - {argument.name for argument in arguments})
    if unknown:
        msg = f"{name} has no argument {', '.join(unknown)}"
        raise TypeError(msg)
    return _Form(name, cls, function, tuple(arguments), summary)


@functools.cache
def _formats() -> _Formats:
    """Every class that has a description as data (built at the first use)."""
    # The classes inherit from Input, which is defined below: they are imported here.
    from rodlift import case, flow, inflow, pvt, rodpump, traverse  # noqa: PLC0415
    from rodlift.rodpump.kinematics import PolishedRodMotion  # noqa: PLC0415
    from rodlift.rodpump.torque import Counterbalance  # noqa: PLC0415

    inflows = _Family(
        "InflowPerformance",
        (
            inflow.LinearIPR,
            inflow.VogelIPR,
            inflow.FetkovichIPR,
            inflow.WigginsIPR,
            inflow.CompositeIPR,
        ),
        "An inflow performance relationship, by its parameters or fitted to tests.",
    )
    motions = _Family(
        "PolishedRodMotion",
        (rodpump.PumpingUnit, rodpump.SurfaceMotion),
        "The motion of the polished rod: a pumping unit by its dimensions, or a Fourier series.",
    )
    counterbalances = _Family(
        "Counterbalance",
        (rodpump.CrankCounterbalance, rodpump.AirCounterbalance),
        "The counterbalance of a pumping unit: weights on the crank, or an air cylinder.",
    )
    # The annotation of a field that takes any class of a family, and the classes.
    families: dict[object, tuple[type, ...]] = {
        inflow.InflowPerformance: inflows.classes,
        PolishedRodMotion: motions.classes,
        Counterbalance: counterbalances.classes,
    }
    classes: tuple[type, ...] = (
        pvt.BlackOil,
        pvt.Correlations,
        pvt.Separator,
        pvt.PVTTable,
        traverse.Pipe,
        traverse.PipeSection,
        traverse.Rates,
        traverse.TemperatureProfile,
        case.Well,
        *inflows.classes,
        rodpump.RodPumpSystem,
        rodpump.RodString,
        rodpump.RodSection,
        rodpump.Tubing,
        rodpump.Pump,
        *motions.classes,
        rodpump.SimulationOptions,
        *counterbalances.classes,
        rodpump.UnitRating,
        case.SurfaceCard,
        flow.FlowState,
    )
    own = {cls: _class_form(cls, families) for cls in classes}
    methods: dict[type, list[_Form]] = {}
    by_name = {cls.__name__: cls for cls in classes}
    for name in _METHOD_KINDS:
        owner, _, method = name.partition(".")
        cls = by_name[owner]
        methods.setdefault(cls, []).append(_method_form(cls, method, families))
    return _Formats(
        own=types.MappingProxyType(own),
        methods=types.MappingProxyType({cls: tuple(forms) for cls, forms in methods.items()}),
        families=(inflows, motions, counterbalances),
        typed=frozenset(cls for members in families.values() for cls in members),
    )


def describable() -> tuple[type, ...]:
    """The classes that have a description as data, in the order of the schema."""
    return tuple(_formats().own)


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #
_LONGEST_MESSAGE: Final = 1000
"""No refusal of data has more characters than this."""
_LEFT_OUT: Final = " ... "


def bounded(message: str) -> str:
    """``message``, without its middle if it is longer than a refusal of data is.

    The reader writes a value into a message in a few words (:func:`short`). A class and
    a parser write what they like, and some write a name or a column of the data whole.
    """
    if len(message) <= _LONGEST_MESSAGE:
        return message
    half = (_LONGEST_MESSAGE - len(_LEFT_OUT)) // 2
    return f"{message[:half]}{_LEFT_OUT}{message[-half:]}"


def refuse(path: str, message: str) -> InvalidInputError:
    """The error for the data at ``path``: its message starts with the place.

    The message is :func:`bounded`, whatever was written into it.
    """
    return InvalidInputError(bounded(f"{path}: {message}" if path else message))


def _at(path: str, name: str) -> str:
    return f"{path}.{name}" if path else name


def listed(names: Iterator[str] | list[str] | tuple[str, ...]) -> str:
    """Names in a sentence: ``a``, ``a and b``, ``a, b and c``."""
    items = list(names)
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


_MOST_BITS: Final = 2000
"""A whole number of more bits is not written out: Python refuses to write one of over
4300 digits, and can be told to refuse one of over 640 (``sys.set_int_max_str_digits``)."""
_WHOLE: Final = range(-(2**63), 2**63)
"""The whole numbers of the data: those that 64 bits hold, which are the integers that a
reader of TOML is to take (TOML v1.0.0, *Integer*)."""


class _Echo(reprlib.Repr):
    """``repr`` for a message: short, and of a whole number of any size."""

    def repr_int(self, x: int, level: int) -> str:
        if x.bit_length() > _MOST_BITS:
            sign = "a negative" if x < 0 else "an"
            return f"<{sign} integer of about {round(x.bit_length() * math.log10(2))} digits>"
        return super().repr_int(x, level)


_ECHO: Final = _Echo()
_ECHO.maxstring = _ECHO.maxother = 60
_ECHO.maxlevel = 3
_JSON_WORDS: Final[Mapping[object, str]] = {None: "null", True: "true", False: "false"}
_FEW: Final = 4
"""How many names of a long list a message shows."""
_LONGEST_QUANTITY: Final = 80
"""No number with its unit is a longer text than this, with room for spaces between them."""
_LONGEST_ECHO: Final = 200
"""No value is written into a message with more characters than this."""


def short(value: object) -> str:
    """``repr(value)`` for a message: short, however large the value is."""
    text = _ECHO.repr(value)
    if len(text) > _LONGEST_ECHO:  # a mapping in a mapping, each of them shortened
        half = (_LONGEST_ECHO - 3) // 2
        text = f"{text[:half]}...{text[-half:]}"
    return text


def shown(value: object) -> str:
    """``value`` for a message: short, however large it is, and in the words of the data."""
    if value is None or isinstance(value, bool):
        return _JSON_WORDS[value]
    return short(value)


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(
        value, (bool, np.bool_)
    )


def whole(value: object) -> int | None:
    """``value`` as an integer, if it is one: 400, and 400.0 as some programs write it."""
    if isinstance(value, (bool, np.bool_)):
        return None
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)) and float(value).is_integer():
        return int(value)
    return None


def _is_quantity(value: object) -> bool:
    """Whether ``value`` is a mapping written as a value with its unit."""
    return isinstance(value, Mapping) and (_VALUE in value or _UNIT in value)


def unit_name(unit: object, path: str) -> str:
    """``unit``, which is the name of a unit alone, as the schema lists them, or its refusal.

    Whether it is a unit of the kind is for the units to say.
    """
    if not isinstance(unit, str):  # which the units would write whole into their message
        raise refuse(path, f"must be the name of a unit, as text, got {shown(unit)}")
    if unit != unit.strip() or len(unit) > _LONGEST_QUANTITY:
        # Text has room for a space between the number and its unit; a name alone has none.
        raise refuse(path, f"must be the name of a unit alone, got {shown(unit)}")
    return unit


def _with_unit(value: Mapping[Any, Any], kind: str, path: str, *, several: bool) -> Any:
    """The numbers of ``{"value": ..., "unit": ...}`` in the unit of rodlift."""
    if set(value) != {_VALUE, _UNIT}:
        other = sorted(short(key) for key in value if key not in (_VALUE, _UNIT))
        missing = [key for key in (_VALUE, _UNIT) if key not in value]
        detail = f"has no {listed(missing)}" if missing else f"has also {_some(other)}"
        raise refuse(
            path, f"a value with its unit has the keys 'value' and 'unit': this one {detail}"
        )
    unit = unit_name(value[_UNIT], _at(path, _UNIT))
    given = value[_VALUE]
    if several:
        if not isinstance(given, (list, tuple)) or not all(_is_number(item) for item in given):
            raise refuse(_at(path, _VALUE), f"must be a list of numbers, got {shown(given)}")
        given = [
            _as_float(item, f"{_at(path, _VALUE)}[{index}]") for index, item in enumerate(given)
        ]
    elif not _is_number(given):
        raise refuse(_at(path, _VALUE), f"must be one number, got {shown(given)}")
    else:
        given = _as_float(given, _at(path, _VALUE))
    try:
        with np.errstate(over="ignore"):  # a value beyond a float is refused by the caller
            return units.to_si(given, unit, kind=kind)
    except InvalidInputError as error:
        raise refuse(_at(path, _UNIT), _after_name(str(error), _UNIT)) from None


def _as_float(value: Any, path: str) -> float:
    try:
        return float(value)
    except OverflowError:  # an integer of Python beyond the largest float
        raise refuse(path, f"must be a number that a float holds, got {shown(value)}") from None


def _after_name(message: str, name: str) -> str:
    """A message of the library without the name of the argument that it starts with."""
    return message[len(name) + 1 :] if message.startswith(f"{name} ") else message


def _needs_unit(formats: _Formats, kind: str | None) -> bool:
    """Whether a number of ``kind`` is refused without its unit, where the data ask for one."""
    return formats.units_required and kind is not None and units.UNITS_BY_KIND[kind][0] != _NO_UNIT


def _number_forms(formats: _Formats, kind: str) -> str:
    """How a number of ``kind`` may be written, for the message that refuses another form."""
    names = units.UNITS_BY_KIND[kind]
    other = names[1] if len(names) > 1 else names[0]
    with_unit = f"{{'value': 2.5, 'unit': '{other}'}}"
    if _needs_unit(formats, kind):
        return f"a value with its unit, as {with_unit}"
    if formats.units_required:  # a fraction: its number, or its value in another unit
        return f"a number, or a value with its unit, as {with_unit}"
    return f"a number in {names[0]}, or a value with its unit, as '2.5 {other}' or {with_unit}"


_FINITE: Final = "data hold finite numbers, neither NaN nor infinity"


def _read_whole(value: object, path: str) -> int:
    integer = whole(value)
    if integer is None:
        raise refuse(path, f"must be an integer, got {shown(value)}")
    if integer not in _WHOLE:
        # Python holds a larger one, and beyond 4300 digits it writes neither the
        # number nor the object that has it: what was read could not be written.
        raise refuse(path, f"must be an integer that 64 bits hold, got {shown(value)}")
    return integer


def _lacks_its_unit(formats: _Formats, kind: str | None, value: object) -> bool:
    """Whether ``value`` is refused where every quantity comes with its unit.

    The data of one call have no page that says the unit of a number alone, and their
    schema has no text form. A fraction is its own number.
    """
    if kind is None or not formats.units_required or _is_quantity(value):
        return False
    return _needs_unit(formats, kind) or not _is_number(value)


def _read_number(formats: _Formats, shape: _Number, value: object, path: str) -> float | int:
    if shape.whole:
        return _read_whole(value, path)
    kind = shape.kind
    if kind is not None and _lacks_its_unit(formats, kind, value):
        raise refuse(path, f"must be {_number_forms(formats, kind)}, got {shown(value)}")
    if _is_number(value):
        number = _as_float(value, path)
    elif kind is None:
        raise refuse(path, f"must be a number, got {shown(value)}")
    elif isinstance(value, str):
        if len(value.strip()) > _LONGEST_QUANTITY:  # which the units would echo whole
            raise refuse(path, f"must be {_number_forms(formats, kind)}, got {shown(value)}")
        try:
            with np.errstate(over="ignore"):  # a value beyond a float is refused below
                number = units.parse_quantity(value, kind=kind)
        except InvalidInputError as error:
            message = str(error)  # of the text, or of the unit that the text names
            raise refuse(path, f"its {message}" if message.startswith(_UNIT) else message) from None
    elif _is_quantity(value):
        given = typing.cast("Mapping[Any, Any]", value)
        number = float(_with_unit(given, kind, path, several=False))
    else:
        raise refuse(path, f"must be {_number_forms(formats, kind)}, got {shown(value)}")
    if not math.isfinite(number):
        # Read, it could not be written again: the data of an object hold finite numbers.
        raise refuse(path, f"{_FINITE}, got {shown(value)}")
    return number


def _read_several(formats: _Formats, shape: _Several, value: object, path: str) -> tuple[Any, ...]:
    item = shape.item
    if isinstance(item, _Number) and item.kind is not None and _is_quantity(value):
        given = typing.cast("Mapping[Any, Any]", value)
        column = _with_unit(given, item.kind, path, several=True)
        numbers = tuple(float(number) for number in np.atleast_1d(column))
        if not all(map(math.isfinite, numbers)):
            raise refuse(_at(path, _VALUE), f"{_FINITE}, got {shown(given[_VALUE])}")
        return numbers
    if not isinstance(value, (list, tuple)):
        what = "a list"
        if isinstance(item, _Number) and _needs_unit(formats, item.kind):
            what = "numbers with their unit, as {'value': [...], 'unit': ...}"
        elif isinstance(item, _Number) and item.kind is not None:
            unit = units.UNITS_BY_KIND[item.kind][0]
            what = f"a list of numbers in {unit}, or {{'value': [...], 'unit': ...}}"
        raise refuse(path, f"must be {what}, got {shown(value)}")
    return tuple(
        _read_value(formats, item, one, f"{path}[{index}]") for index, one in enumerate(value)
    )


def _read_value(formats: _Formats, shape: _Shape, value: object, path: str) -> Any:
    """``value`` as the Python value that the constructor takes, if it has the form of ``shape``."""
    if isinstance(shape, _Maybe):
        return None if value is None else _read_value(formats, shape.inner, value, path)
    if isinstance(shape, _Number):
        return _read_number(formats, shape, value, path)
    if isinstance(shape, _Flag):
        if not isinstance(value, bool):
            raise refuse(path, f"must be true or false, got {shown(value)}")
        return value
    if isinstance(shape, _Text):
        if not isinstance(value, str):
            raise refuse(path, f"must be text{_such_as(shape.choices)}, got {shown(value)}")
        return value
    if isinstance(shape, _Object):
        return _read_object(formats, shape.classes, value, path, {})
    if isinstance(shape, _Several):
        return _read_several(formats, shape, value, path)
    if isinstance(shape, _Row):
        if not isinstance(value, (list, tuple)) or len(value) != len(shape.items):
            raise refuse(path, f"must be a list of {len(shape.items)} values, got {shown(value)}")
        return tuple(
            _read_value(formats, item, one, f"{path}[{index}]")
            for index, (item, one) in enumerate(zip(shape.items, value, strict=True))
        )
    several = isinstance(value, (list, tuple)) or (
        _is_quantity(value)
        and isinstance(typing.cast("Mapping[Any, Any]", value).get(_VALUE), (list, tuple))
    )
    if several:
        return _read_several(formats, shape.several, value, path)
    return _read_number(formats, shape.one, value, path)


def _some(names: list[str]) -> str:
    """Names of the data in a sentence: all of a few, the first of many."""
    if len(names) > _FEW:
        return f"{', '.join(names[:_FEW])} and {len(names) - _FEW} others"
    return listed(names)


def _such_as(choices: tuple[str, ...]) -> str:
    """The names that a field takes, for a message: all of a few, the first of many."""
    names = [repr(choice) for choice in choices]
    if not names:
        return ""
    if len(names) > _FEW:
        return f", such as {', '.join(names[:_FEW])} and others"
    return f", such as {listed(names)}"


def _names(classes: tuple[type, ...]) -> str:
    names = [cls.__name__ for cls in classes]
    article = "an" if names[0][0] in "AEIOU" else "a"
    if len(names) == 1:
        return f"{article} {names[0]}"
    return f"{article} {', '.join(names[:-1])} or {names[-1]}"


def _read_object(
    formats: _Formats,
    classes: tuple[type, ...],
    data: object,
    path: str,
    given: Mapping[str, Any],
) -> Any:
    """The object that ``data`` describe: one of ``classes``, built by its constructor."""
    if not isinstance(data, Mapping) or not all(isinstance(key, str) for key in data):
        raise refuse(
            path, f"must be a mapping with the fields of {_names(classes)}, got {shown(data)}"
        )
    forms = formats.forms(classes)
    name = data.get(TYPE, _UNDECLARED)
    if name is _UNDECLARED:
        if len(classes) > 1:
            raise refuse(
                _at(path, TYPE),
                f"is missing: it says what the fields describe, one of {listed(list(forms))}",
            )
        form = formats.own[classes[0]]
    elif not isinstance(name, str) or name not in forms:
        raise refuse(_at(path, TYPE), f"must be one of {listed(list(forms))}, got {shown(name)}")
    else:
        form = forms[name]

    known = {argument.name: argument for argument in form.arguments if argument.name not in given}
    for key in data:
        if key != TYPE and key not in known:
            raise refuse(path, _unknown(form, key, list(known), given))
    missing = [
        argument.name
        for argument in known.values()
        if argument.required and argument.name not in data
    ]
    if missing:
        needed = [argument.name for argument in known.values() if argument.required]
        verb = "is" if len(missing) == 1 else "are"
        raise refuse(
            path,
            f"{listed(missing)} {verb} missing: {form.name} needs {listed(needed)}",
        )
    arguments = dict(given)
    for key, value in data.items():
        if key == TYPE:
            continue
        argument = known[key]
        shape = argument.shape
        if argument.switch is not None and data.get(argument.switch[0]) is True:
            shape = argument.switch[1]
        arguments[key] = _read_value(formats, shape, value, _at(path, key))
    try:
        return form.build(**arguments)
    except InvalidInputError as error:
        message = str(error)
        # The class says which field it refuses: by the check of one field, or by a
        # message that starts with the name of the field.
        field = error._field or next(
            (name for name in known if message.startswith(f"{name} ")), None
        )
        raise refuse(_at(path, field) if field in known else path, message) from None


def nearest(name: str, names: list[str]) -> str:
    """``did you mean ...?`` with the name of ``names`` that ``name`` is close to, or nothing."""
    close = difflib.get_close_matches(name, names, n=1)
    return f"did you mean {close[0]!r}? " if close else ""


def _unknown(form: _Form, key: str, known: list[str], given: Mapping[str, Any]) -> str:
    """The message for a key that is not an argument of the form."""
    what = "field" if form.build is form.cls else "argument"
    if key in given:
        return f"{key} is not given here: it is the {key} of the case"
    return f"{form.name} has no {what} {short(key)}: {nearest(key, known)}it has {listed(known)}"


def read(
    classes: tuple[type, ...],
    data: object,
    path: str = "",
    *,
    given: Mapping[str, Any] | None = None,
    units_required: bool = False,
) -> Any:
    """The object of one of ``classes`` that the plain data ``data`` describe.

    ``path`` is where the data are in a larger description, for the messages. ``given``
    are arguments that the data do not hold and must not: the caller has them.

    With ``units_required``, a quantity that has a unit comes with it. The file of a case
    takes a number alone as one in the unit of rodlift, which the format says. The data
    that a program writes for one call, as the arguments of a tool of a server for AI
    assistants, have no such page beside them: there a number alone is refused, and so
    is the text form, which the schema of such data does not have
    (``SchemaBuilder(units_required=True)``). A fraction has no unit, and stays a number.
    """
    formats = _formats()
    if units_required:
        formats = dataclasses.replace(formats, units_required=True)
    unknown = [cls.__name__ for cls in classes if cls not in formats.own]
    if unknown:
        msg = f"{listed(unknown)} has no description as data"
        raise TypeError(msg)
    try:
        return _read_object(formats, classes, data, path, given or {})
    except RecursionError:
        raise refuse(path, "the data are too deep, one object inside the other") from None


def read_quantity(value: object, kind: str, path: str) -> float:
    """The number in SI of one quantity of ``kind`` that is given with its unit, at ``path``.

    For a quantity that is not a field of a class, as the pressure of one state among the
    arguments of a tool. It is read as :func:`read` reads the quantity of a field with
    ``units_required``, and its schema is ``SchemaBuilder(units_required=True).quantity``.
    """
    formats = dataclasses.replace(_formats(), units_required=True)
    return float(_read_number(formats, _Number(kind), value, path))


def read_number(value: object, path: str) -> float:
    """The number at ``path`` that has no unit, as a factor: a finite number, and nothing else.

    For a number that is not a field of a class, as a service factor among the arguments
    of a tool. It is read as :func:`read` reads the number of a field that has no kind.
    """
    return float(_read_number(_formats(), _Number(None), value, path))


# --------------------------------------------------------------------------- #
# Writing
# --------------------------------------------------------------------------- #
_PLAIN: Final = (bool, int, float, str, list, tuple, dict, np.generic)


def _no_description(where: str, value: object, instead: str) -> TypeError:
    """The error for a value that cannot be written: by its class, if it is an object."""
    if value is None or isinstance(value, _PLAIN):
        what = shown(value)
    elif inspect.isroutine(value):
        what = f"the function {getattr(value, '__name__', shown(value))}"
    else:
        what = f"an object of the class {type(value).__name__}"
    return TypeError(f"{where} is {what}, which has no description as data: {instead}")


def require_class(value: object, classes: tuple[type, ...], where: str) -> None:
    """Refuse to write ``value`` at ``where`` unless it is an object of one of ``classes``.

    Of the class itself: the data of an object of a class derived from it would not say
    that it is one.
    """
    if type(value) not in classes:
        names = [cls.__name__ for cls in classes]
        have = "has" if len(names) == 1 else "have"
        raise _no_description(where, value, f"{listed(names)} {have} one")


def _write_number(shape: _Number, value: Any, where: str) -> float | int:
    if not _is_number(value):
        raise _no_description(where, value, "a number has one")
    if shape.whole:
        integer = int(value)
        if integer not in _WHOLE:  # which the reader would refuse
            msg = f"{where} is {short(integer)}, and data hold whole numbers of 64 bits"
            raise ValueError(msg)
        return integer
    number = float(value)
    if not math.isfinite(number):
        # Written as null, it would be read as a value that was left out.
        msg = (
            f"{where} is {number}, and data hold finite numbers: JSON has neither NaN nor infinity"
        )
        raise ValueError(msg)
    return number


def _write_value(formats: _Formats, shape: _Shape, value: Any, where: str) -> Any:
    """``value`` as plain data, in the unit of rodlift."""
    if isinstance(shape, _Maybe):
        return None if value is None else _write_value(formats, shape.inner, value, where)
    if isinstance(shape, _Number):
        return _write_number(shape, value, where)
    if isinstance(shape, _Flag):
        if not isinstance(value, (bool, np.bool_)):
            raise _no_description(where, value, "true and false have one")
        return bool(value)
    if isinstance(shape, _Text):
        if not isinstance(value, str):
            raise _no_description(where, value, "a name, as text, has one")
        return value
    if isinstance(shape, _Object):
        require_class(value, shape.classes, where)
        return write(value)
    if isinstance(shape, _Several):
        return [_write_value(formats, shape.item, item, where) for item in value]
    if isinstance(shape, _Row):
        return [
            _write_value(formats, item, one, where)
            for item, one in zip(shape.items, value, strict=True)
        ]
    if isinstance(value, (list, tuple)):
        return _write_value(formats, shape.several, value, where)
    return _write_number(shape.one, value, where)


def write(instance: object) -> dict[str, Any]:
    """The input object ``instance`` as plain data: every field, in the unit of rodlift."""
    formats = _formats()
    form = formats.own.get(type(instance))
    if form is None:
        msg = f"{type(instance).__name__} has no description as data"
        raise TypeError(msg)
    data: dict[str, Any] = {TYPE: form.name} if form.cls in formats.typed else {}
    for argument in form.arguments:
        value = getattr(instance, argument.name)
        shape = argument.shape
        if argument.switch is not None and getattr(instance, argument.switch[0]) is True:
            shape = argument.switch[1]
        data[argument.name] = _write_value(formats, shape, value, f"{form.name}.{argument.name}")
    return data


class Input:
    """Base of the input classes: an object as plain data, and back."""

    __slots__ = ()

    def to_dict(self) -> dict[str, Any]:
        """Every field as plain data, ready for ``json.dumps``. SI units, as the fields.

        Returns
        -------
        dict
            One entry for each field, by its name, with the value that the object
            holds: a default that was not given is written too, so that the data
            describe the same object under a later release whose defaults differ. A
            tuple is a list, and an object inside this one is a dict of its own
            fields. An object of a class that shares its place with others (an inflow
            relationship, a pumping unit or a surface motion, a counterbalance) has
            the name of its class under ``"type"``.

        Raises
        ------
        TypeError
            If the object holds something that has no description as data: a
            polished-rod motion of a class of your own, or a correlation given as a
            function and not by its name.
        ValueError
            If a number of the object is NaN or infinite, which JSON does not have, or
            a whole number that 64 bits do not hold.

        See Also
        --------
        from_dict : The object again, from these data.
        """
        return write(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """The object that plain data describe, built and checked as Python code builds it.

        Parameters
        ----------
        data
            A mapping of the fields of the class, by their names, as JSON or TOML hold
            them. A number of a kind of quantity is a number in the SI unit of the
            field, or a value with its unit, as the text ``"2.441 in"`` or as
            ``{"value": 2.441, "unit": "in"}``, in any unit of the kind
            (:data:`rodlift.units.UNITS_BY_KIND`); several numbers are a list, or
            ``{"value": [...], "unit": ...}``. An object inside this one is a mapping
            of its own fields. A field with a default may be left out. ``"type"`` may
            name the class, or one of the class methods that build it, whose
            arguments the other keys then are: ``{"type": "Pipe.vertical_well",
            "depth": 1500.0, "diameter": "2.441 in"}``.

        Returns
        -------
        Self
            The object, equal to the one that ``to_dict`` wrote if the data are its.

        Raises
        ------
        InvalidInputError
            If the data have a key that is not a field, lack a field without a
            default, hold a value of another form or a unit of another kind; or if
            the class refuses the values, as it does in Python code. The message
            starts with the place: ``sections[1].diameter: ...``.

        See Also
        --------
        to_dict : The data of an object.
        """
        instance: Self = read((cls,), data)
        return instance


# --------------------------------------------------------------------------- #
# The JSON Schema
# --------------------------------------------------------------------------- #
# A JSON Schema writes its patterns in the regular expressions of ECMA-262, and Python
# reads the same patterns. The two differ in what they call white space: the \s of
# ECMA-262 (its sections "White Space" and "Line Terminators") has not the five control
# characters U+001C to U+001F and U+0085, which Python reads as white space, and so the
# class names them. A minus sign in a class is written \-, which is one for every flag
# of ECMA-262, the flag v among them.
_SPACE_PATTERN: Final = r"[\s\u001c-\u001f\u0085]*"
"""The white space that :func:`rodlift.units.parse_quantity` takes around a number and a unit."""
_NUMBER_PATTERN: Final = r"[+\-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+\-]?[0-9]+)?(?![0-9.])"
"""A number as :func:`rodlift.units.parse_quantity` reads it: whole, with no digit left."""
_SYNTAX: Final = re.compile(r"[\\^$.*+?()\[\]{}|]")
"""The characters that a regular expression of ECMA-262 reads as its own."""


def _unit_names(kind: str) -> list[str]:
    """The names of the units of ``kind`` and their other spellings."""
    return [*units.UNITS_BY_KIND[kind], *units._spellings(kind)]


def _plain_default(value: object) -> object:
    """A default as plain data, or ``MISSING`` for one that the schema does not show."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, tuple) and all(isinstance(item, (int, float)) for item in value):
        return list(value)
    return dataclasses.MISSING


def _any_of(*options: dict[str, Any]) -> dict[str, Any]:
    """A value of any of ``options``, without one choice inside another or one twice."""
    flat: list[dict[str, Any]] = []
    for option in options:
        for one in option["anyOf"] if set(option) == {"anyOf"} else [option]:
            if one not in flat:
                flat.append(one)
    flat.sort(key=lambda one: one == {"type": "null"})  # null last
    return flat[0] if len(flat) == 1 else {"anyOf": flat}


class SchemaBuilder:
    """The JSON Schema of the forms: a definition for each class, each family and each kind.

    With ``units_required``, the schema is that of the data that :func:`read` takes with
    the same argument: a quantity that has a unit is the object with its value and its
    unit, and neither a number alone nor a text.
    """

    def __init__(self, *, units_required: bool = False) -> None:
        self._formats = dataclasses.replace(_formats(), units_required=units_required)
        self.definitions: dict[str, Any] = {}

    def _reference(self, name: str, make: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        if name not in self.definitions:
            self.definitions[name] = {}  # an object that holds itself is defined once
            self.definitions[name] = make()
        return {"$ref": f"#/$defs/{name}"}

    def _unit(self, kind: str) -> dict[str, Any]:
        return self._reference(f"{kind}_unit", lambda: {"enum": _unit_names(kind)})

    def _quantity(self, kind: str) -> dict[str, Any]:
        def make() -> dict[str, Any]:
            first = units.UNITS_BY_KIND[kind][0]
            name = kind.replace("_", " ").capitalize()
            with_unit = self._with_unit(kind, {"type": "number"})
            if _needs_unit(self._formats, kind):
                return {"description": f"{name}: a value with its unit.", **with_unit}
            if self._formats.units_required:  # a fraction, which is its own number
                return {
                    "description": f"{name}: a number, or a value with its unit.",
                    "anyOf": [{"type": "number"}, with_unit],
                }
            names = "|".join(_SYNTAX.sub(r"\\\g<0>", name) for name in _unit_names(kind))
            space, number = _SPACE_PATTERN, _NUMBER_PATTERN
            return {
                "description": (
                    f"{name}: a number in {first}, or a value with its unit, as text or as "
                    "an object."
                ),
                "anyOf": [
                    {"type": "number"},
                    {"type": "string", "pattern": f"^{space}{number}{space}(?:{names}){space}$"},
                    with_unit,
                ],
            }

        return self._reference(kind, make)

    def _with_unit(self, kind: str, value: dict[str, Any]) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {_VALUE: value, _UNIT: self._unit(kind)},
            "required": [_VALUE, _UNIT],
            "additionalProperties": False,
        }

    def value(self, shape: _Shape) -> dict[str, Any]:
        """The schema of a value of ``shape``."""
        if isinstance(shape, _Maybe):
            return _any_of(self.value(shape.inner), {"type": "null"})
        if isinstance(shape, _Number):
            if shape.whole:
                return {"type": "integer"}
            return {"type": "number"} if shape.kind is None else self._quantity(shape.kind)
        if isinstance(shape, _Flag):
            return {"type": "boolean"}
        if isinstance(shape, _Text):
            if not shape.choices:
                return {"type": "string"}
            names: dict[str, Any] = {"enum": list(shape.choices)}
            return names if shape.closed else {"anyOf": [names, {"type": "string"}]}
        if isinstance(shape, _Object):
            return self.one_of(shape.classes)
        if isinstance(shape, _Several):
            return self._several(shape)
        if isinstance(shape, _Row):
            # Its items and no other, by the two counts: a bare false in "items" is a
            # schema that a client of the tools may refuse where it expects an object.
            return {
                "type": "array",
                "prefixItems": [self.value(item) for item in shape.items],
                "minItems": len(shape.items),
                "maxItems": len(shape.items),
            }
        return _any_of(self.value(shape.one), self._several(shape.several))

    def _several(self, shape: _Several) -> dict[str, Any]:
        limits: dict[str, Any] = {}
        if shape.count is not None:
            limits = {"minItems": shape.count[0], "maxItems": shape.count[1]}
        listed_one_by_one = {"type": "array", "items": self.value(shape.item), **limits}
        item = shape.item
        if not (isinstance(item, _Number) and item.kind is not None):
            return listed_one_by_one
        column = {"type": "array", "items": {"type": "number"}, **limits}
        return {"anyOf": [listed_one_by_one, self._with_unit(item.kind, column)]}

    def one_of(self, classes: tuple[type, ...]) -> dict[str, Any]:
        """The schema of an object of one of ``classes``, in any of its forms."""
        family = next((f for f in self._formats.families if f.classes == classes), None)
        if family is not None:
            return self._reference(family.name, functools.partial(self._family, family))
        references = self._forms(classes, typed=False)
        return references[0] if len(references) == 1 else {"oneOf": references}

    def _forms(self, classes: tuple[type, ...], *, typed: bool) -> list[dict[str, Any]]:
        """A reference to each form of ``classes``; ``typed`` if each one must say its type."""
        references = []
        for name, form in self._formats.forms(classes).items():
            reference = self._reference(name, functools.partial(self.form, form))
            if typed and form.build is form.cls:  # a class method says its type anyway
                reference = {**reference, "required": [TYPE]}
            references.append(reference)
        return references

    def _family(self, family: _Family) -> dict[str, Any]:
        return {
            "description": family.description,
            "oneOf": self._forms(family.classes, typed=True),
        }

    def form(self, form: _Form, given: tuple[str, ...] = ()) -> dict[str, Any]:
        """The schema of a mapping with the arguments of ``form``, without those ``given``."""
        properties: dict[str, Any] = {TYPE: {"const": form.name}}
        required = [] if form.build is form.cls else [TYPE]
        for argument in form.arguments:
            if argument.name in given:
                continue
            schema = self.value(argument.shape)
            if argument.switch is not None:
                schema = _any_of(schema, self.value(argument.switch[1]))
            if argument.description:
                schema = {"description": argument.description, **schema}
            default = self._default(argument)
            if default is not dataclasses.MISSING:
                schema = {**schema, "default": default}
            properties[argument.name] = schema
            if argument.required:
                required.append(argument.name)
        schema = {"type": "object", "properties": properties, "additionalProperties": False}
        if required:
            schema["required"] = required
        return {"description": form.description, **schema} if form.description else schema

    def _default(self, argument: _Argument) -> object:
        """The default of an argument as the schema takes the value: with its unit, if so."""
        default = _plain_default(argument.default)
        shape: _Shape = argument.shape
        if isinstance(shape, _Maybe):
            shape = shape.inner
        if isinstance(shape, _OneOrSeveral):
            shape = shape.one
        if isinstance(shape, _Several):
            shape = shape.item
        if default is None or default is dataclasses.MISSING or not isinstance(shape, _Number):
            return default
        kind = shape.kind
        if kind is None or not _needs_unit(self._formats, kind):
            return default
        return {_VALUE: default, _UNIT: units.UNITS_BY_KIND[kind][0]}

    def quantity(self, kind: str) -> dict[str, Any]:
        """The schema of one quantity of ``kind``, which is not a field of a class."""
        return self._quantity(kind)

    def unit(self, kind: str) -> dict[str, Any]:
        """The schema of the name of a unit of ``kind``."""
        return self._unit(kind)

    def own_form(self, cls: type, given: tuple[str, ...] = ()) -> dict[str, Any]:
        """The schema of an object of ``cls`` by its fields, without the fields ``given``."""
        return self.form(self._formats.own[cls], given)

    def define_all(self) -> None:
        """A definition for every class that has a description as data, and every family."""
        for cls in self._formats.own:
            self.one_of((cls,))
        for family in self._formats.families:
            self.one_of(family.classes)
