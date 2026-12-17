"""The calculations of rodlift as tools that an AI assistant calls (internal).

A tool is one function of ``rodlift._calculations`` with what a model needs to call it: a
name, a title, a description, the JSON Schema of its arguments and that of its answer.
``rodlift.mcp`` publishes the tools of this module through the SDK of the Model Context
Protocol. Nothing here needs the SDK: the tools are plain data and plain functions, so
that they are tested, and their reference page is written, where the SDK is not
installed.

Every tool follows the same rules:

- **A calculation and nothing else.** No file, no network, nothing kept between two
  calls: the same arguments give the same answer.
- **Every quantity comes with its unit**, ``{"value": 150, "unit": "psi"}``, and the
  schema lists the units of its kind. A number alone is refused where a unit belongs: a
  model does no arithmetic with units, and no unit is assumed for it. A fraction is a
  number. The answer is written in SI or in oilfield units, or with the unit that
  ``units`` names for a kind of quantity, each value with its unit.
- **The arguments are read by the reader of a case** (:mod:`rodlift.case`), under the
  names of its parts: a tool takes the parts of a case that it needs. What is refused is
  refused in the words of the library, which name the place
  (:class:`~rodlift.exceptions.InvalidInputError`: ``fluid.gor.unit: ...``).
- **The answer is that of the command line**: what ``Answer.written`` gives for the same
  calculation, with ``status``, ``methods``, ``result`` and ``warnings``. A calculation
  that ran and has no result says so in ``status``; that is an answer and not an error.
  What the library reports while the arguments are read is among the warnings.
- **Small answers.** An answer has what an engineer would quote of a result. A profile
  or a curve comes on request, with :data:`MOST_POINTS` points at most, and a warning
  that a traverse repeats at each of its steps comes once.
- **Bounded work.** The arguments of one call hold :data:`MOST_VALUES` values at most,
  and the pipe of a well :data:`MOST_SECTIONS` sections. The time of a call is not
  bounded here: a traverse far from any well can take what the bound of the library on
  its own evaluations allows (``rodlift.traverse.march``), which is tens of seconds, and
  an operating point is some sixty traverses.
- **The descriptions are part of the interface.** A model reads the name, the
  description and the schema of a tool as instructions: ``tests/mcp.json`` holds them,
  and they change on purpose.
"""

from __future__ import annotations

import copy
import dataclasses
import json
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Final

from rodlift import units
from rodlift._calculations import (
    Answer,
    Units,
    fluid_properties,
    inflow,
    methods,
    operating_point,
    pressure_traverse,
    temperature_profile,
)
from rodlift._catalogue import KINDS, Use, default_of
from rodlift._data import (
    SchemaBuilder,
    documented,
    listed,
    nearest,
    read_quantity,
    refuse,
    short,
    shown,
    unit_name,
    whole,
)
from rodlift._kinds import kind_of
from rodlift._report import collect, distinct
from rodlift.case import Case, _part_schema, _read_parts
from rodlift.exceptions import InvalidInputError
from rodlift.flow import FlowRegime
from rodlift.pvt import FluidProperties

__all__ = [
    "ANNOTATIONS",
    "INSTRUCTIONS",
    "MOST_POINTS",
    "MOST_SECTIONS",
    "MOST_VALUES",
    "TOOLS",
    "Argument",
    "Tool",
    "call",
    "input_schema",
    "output_schema",
    "reference",
    "text_of",
]

MOST_VALUES: Final = 10_000
"""The most values that the arguments of one call hold.

Every number, text, true, false and null counts, and every list and object as one more.
A table of laboratory data of a hundred rows is some hundreds of values; what a call
reads and computes grows with their number, and a server takes whatever it is sent.
"""

MOST_SECTIONS: Final = 50
"""The most sections that the pipe of one call has.

The work of a pressure traverse grows with the sections of its pipe, in each of which the
march takes several steps, and an operating point is some sixty traverses. Fifty sections
are a deviated well with a station every 30 m down to 1,500 m. A survey with more stations
is joined into fewer sections, or the calculation is run from Python, where nothing is
bounded. ``tests/test_tools_flow.py`` counts the steps of an operating point with a pipe
of this many sections.
"""

MOST_POINTS: Final = 100
"""The most points of a profile or of a curve that one answer has.

A model reads every number that it is given, and one client cuts the result of a tool at
25,000 tokens. ``tests/test_tools_flow.py`` holds the longest answers with this many
points below that size, counted in bytes: the longest that was found has 13,308.
"""

ANNOTATIONS: Final[Mapping[str, bool]] = MappingProxyType(
    {
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    }
)
"""What every tool says of itself to a client, by the names of the protocol.

It changes nothing, repeating a call changes nothing, and it reaches nothing outside the
process: no file, no network.
"""

INSTRUCTIONS: Final = (
    "The tools of this server are calculations of rodlift, a Python library of published "
    "methods of production engineering: black-oil fluid properties, multiphase flow in "
    "wells, inflow, and sucker-rod pumping. A tool computes and does nothing else: it "
    "reads no file, keeps nothing between two calls, and gives the same answer to the "
    "same arguments.\n"
    "\n"
    "Give every quantity with its unit, in the unit that the user gave, as "
    '{"value": 150, "unit": "psi"}: rodlift converts it, so do not convert a value '
    "yourself. A number alone is refused where a unit belongs. A fraction is a number, "
    'as 0.3, or {"value": 30, "unit": "%"}.\n'
    "\n"
    'Choose the units of the answer with the argument units: {"system": "si"} (the '
    'default) or {"system": "field"} for oilfield units, and the unit of a kind of '
    'quantity besides, as {"system": "field", "pressure": "bar"}.\n'
    "\n"
    "fluid, well and inflow are the parts of one well, as a case of rodlift describes "
    "it, and they are the same in every tool. Nothing is kept between two calls: give "
    "them again in each one.\n"
    "\n"
    "In an answer read status first. ok is a result. Any other status means that the "
    "calculation ran and has no result to quote as it stands, and message says why. "
    "methods names the published method used for each choice, and the tool methods gives "
    "its source. warnings are part of the result: pass them on with it. rodlift is the "
    "version that computed the answer.\n"
    "\n"
    "An argument that is refused comes back as an error that names the argument and what "
    "it takes: correct the call and repeat it."
)
"""What the server says to a model about all its tools, before any of them is called."""

_SYSTEM: Final = "system"
_UNITS: Final = "units"
_SYSTEMS: Final = ("si", "field")
_TRAVERSE: Final = "rodlift.traverse.pressure_traverse"
_OUTFLOW: Final = "rodlift.nodal.tubing_outflow"
_ENDS: Final = ("inlet", "outlet")


# --------------------------------------------------------------------------- #
# What a tool is
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Argument:
    """One argument of a tool: its name, what it is, and the schema of its value."""

    name: str
    description: str
    schema: Callable[[SchemaBuilder], dict[str, Any]]
    required: bool = True


@dataclass(frozen=True)
class Tool:
    """One calculation as a tool.

    ``arguments`` are those of the calculation; every tool takes ``units`` besides.
    ``run`` reads them and computes. ``command`` is the name of the calculation in the
    answer: that of the command of the program ``rodlift`` that gives the same answer,
    which the program has for some of the tools and not yet for the others. ``statuses``
    are those that its answer may have, ``kinds`` the kinds of quantity that the answer
    may hold, and ``inputs`` and ``result`` the schemas of these two parts of the answer.
    ``no_result`` says whether an answer whose status is not ``"ok"`` has no result at
    all.
    """

    name: str
    title: str
    description: str
    command: str
    arguments: tuple[Argument, ...]
    run: Callable[[Mapping[str, Any]], Answer]
    statuses: tuple[str, ...]
    kinds: tuple[str, ...]
    inputs: Callable[[], dict[str, Any]]
    result: Callable[[], dict[str, Any]]
    result_description: str
    no_result: bool = False


# --------------------------------------------------------------------------- #
# The arguments: their schemas and how they are read
# --------------------------------------------------------------------------- #
def _part(name: str, *, required: bool = True) -> Argument:
    """The argument that is the part ``name`` of a case, by the name and the form of the case.

    The well says besides how many sections its pipe has in one call.
    """
    _, parts = documented(Case.__doc__)
    said = parts.get(name, "")
    if name == "well":
        said = f"{said} Its pipe has {MOST_SECTIONS} sections at most.".lstrip()

    def form(builder: SchemaBuilder) -> dict[str, Any]:
        part = {k: v for k, v in _part_schema(builder, name).items() if k != "description"}
        return {"description": said, **part} if said else part

    return Argument(name, said, form, required)


def _quantity(name: str, kind: str, description: str, *, required: bool = True) -> Argument:
    """An argument that is one quantity of ``kind``, with its unit."""
    return Argument(
        name,
        description,
        lambda builder: {"description": description, **builder.quantity(kind)},
        required,
    )


def _name(
    name: str,
    description: str,
    choices: tuple[str, ...] = (),
    *,
    default: str | None = None,
    required: bool = False,
) -> Argument:
    """An argument that is a name: one of ``choices``, where they are few."""
    form: dict[str, Any] = {"enum": list(choices)} if choices else {"type": "string"}
    if default is not None:
        form["default"] = default
    return Argument(name, description, lambda _: {"description": description, **form}, required)


def _method(argument: str, kind: str, description: str, *, where: str = _TRAVERSE) -> Argument:
    """The optional argument that names a method of ``kind``, with the default of ``where``."""
    default = default_of(Use(where, argument))
    said = f"{description} Without it, {default}."
    return _name(argument, said, KINDS[kind].names, default=default)


def _points(name: str, description: str, what: str) -> Argument:
    """The optional argument that asks for so many points of ``what``: a profile, a curve."""
    said = f"{description}, from 2 to {MOST_POINTS}. Without it, the answer has no {what}."
    return Argument(name, said, lambda _: {"description": said, "type": "integer"}, False)


def _flag(name: str, description: str) -> Argument:
    """An optional argument that is true or false, and false without it."""
    form = {"description": description, "type": "boolean", "default": False}
    return Argument(name, description, lambda _: dict(form), False)


def _case(given: Mapping[str, Any], *parts: str) -> Case:
    """The case that has the parts ``parts`` of the arguments, every quantity with its unit."""
    data = {name: given[name] for name in parts if name in given}
    case = Case(**_read_parts(data, units_required=True))
    sections = 0 if case.well is None else len(case.well.pipe.sections)
    if sections > MOST_SECTIONS:
        raise refuse(
            "well.pipe",
            f"has {sections} sections, and the pipe of one call has {MOST_SECTIONS} at most: "
            "join the stations of a survey into fewer sections, or run the calculation "
            "from Python, where nothing is bounded",
        )
    return case


def _one_quantity(given: Mapping[str, Any], name: str, kind: str) -> float | None:
    """The number in SI of the quantity ``name`` of the arguments; ``None`` without it."""
    return read_quantity(given[name], kind, name) if name in given else None


def _how_many(given: Mapping[str, Any], name: str) -> int | None:
    """How many points the argument ``name`` asks for; ``None`` without it."""
    if name not in given:
        return None
    count = whole(given[name])
    if count is None or not 2 <= count <= MOST_POINTS:
        raise refuse(
            name, f"must be a whole number from 2 to {MOST_POINTS}, got {shown(given[name])}"
        )
    return count


def _whether(given: Mapping[str, Any], name: str) -> bool:
    """What the flag ``name`` of the arguments says; false without it."""
    value = given.get(name, False)
    if not isinstance(value, bool):
        raise refuse(name, f"must be true or false, got {shown(value)}")
    return value


def _units_description(tool: Tool) -> str:
    kinds = listed(list(tool.kinds))
    return (
        "The units of the answer: system is si (the default) or field, for oilfield "
        f"units, and a kind of quantity names the unit of that kind whatever the system. "
        f"The kinds of quantity of this answer: {kinds}."
    )


def _units_schema(tool: Tool, builder: SchemaBuilder) -> dict[str, Any]:
    properties: dict[str, Any] = {_SYSTEM: {"enum": list(_SYSTEMS), "default": _SYSTEMS[0]}}
    for kind in tool.kinds:
        properties[kind] = builder.unit(kind)
    return {
        "description": _units_description(tool),
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }


def _shown(tool: Tool, given: Mapping[str, Any]) -> Units:
    """The units of the answer that the argument ``units`` names; SI without it."""
    if _UNITS not in given:
        return Units()
    data = given[_UNITS]
    kinds = list(tool.kinds)
    if not isinstance(data, Mapping) or not all(isinstance(key, str) for key in data):
        raise refuse(
            _UNITS,
            f"must be an object with {_SYSTEM} (si or field) and the unit of a kind of "
            f"quantity ({listed(kinds)}), got {shown(data)}",
        )
    system = data.get(_SYSTEM, _SYSTEMS[0])
    if not isinstance(system, str) or system not in _SYSTEMS:
        raise refuse(f"{_UNITS}.{_SYSTEM}", f"must be si or field, got {shown(system)}")
    by_kind: dict[str, str] = {}
    for kind, unit in data.items():
        if kind == _SYSTEM:
            continue
        if kind not in tool.kinds:
            known = [_SYSTEM, *kinds]
            what = (
                f"{tool.name} writes no quantity of the kind {kind}"
                if kind in units.UNITS_BY_KIND
                else f"{short(kind)} is not a kind of quantity"
            )
            raise refuse(_UNITS, f"{what}: {nearest(kind, known)}it takes {listed(known)}")
        where = f"{_UNITS}.{kind}"
        name = unit_name(unit, where)
        try:
            units.from_si(1.0, name, kind=kind)  # which refuses a unit of another kind
        except InvalidInputError as error:
            raise refuse(where, str(error).removeprefix("unit ")) from None
        by_kind[kind] = name
    return Units("field" if system == "field" else "si", MappingProxyType(by_kind))


def _count(data: object) -> int:
    """How many values ``data`` hold, without a function that calls itself: at any depth."""
    count = 0
    waiting = [data]
    while waiting:
        value = waiting.pop()
        count += 1
        if count > MOST_VALUES:  # the rest is not walked: it is refused as it is
            break
        if isinstance(value, Mapping):
            waiting.extend(value.values())
        elif isinstance(value, list | tuple):
            waiting.extend(value)
    return count


def _given(tool: Tool, arguments: object) -> Mapping[str, Any]:
    """The arguments of a call, which are those of the tool and no other, or their refusal."""
    names = [*(each.name for each in tool.arguments), _UNITS]
    if arguments is None:  # a call without arguments, as a client writes one
        arguments = {}
    if not isinstance(arguments, Mapping) or not all(isinstance(key, str) for key in arguments):
        msg = (
            f"the arguments of {tool.name} must be an object with {listed(names)}, "
            f"got {shown(arguments)}"
        )
        raise InvalidInputError(msg)
    if _count(arguments) > MOST_VALUES:
        msg = (
            f"the arguments of {tool.name} hold more than {MOST_VALUES} values, which is "
            "the most that one call takes: every number, text, list and object counts"
        )
        raise InvalidInputError(msg)
    for name, value in arguments.items():
        if name not in names:
            msg = (
                f"{tool.name} has no argument {short(name)}: {nearest(name, names)}it has "
                f"{listed(names)}"
            )
            raise InvalidInputError(msg)
        if value is None:
            raise refuse(name, "must not be null: an argument that is not given is left out")
    needed = [each.name for each in tool.arguments if each.required]
    missing = [name for name in needed if name not in arguments]
    if missing:
        verb = "is" if len(missing) == 1 else "are"
        msg = f"{listed(missing)} {verb} missing: {tool.name} needs {listed(needed)}"
        raise InvalidInputError(msg)
    return arguments


# --------------------------------------------------------------------------- #
# The answer: its schema
# --------------------------------------------------------------------------- #
_NUMBER: Final = {"$ref": "#/$defs/number"}
_ONE_QUANTITY: Final = {"$ref": "#/$defs/quantity"}
_QUANTITIES: Final = {"$ref": "#/$defs/quantities"}
_TEXT: Final = {"type": "string"}
_WHOLE: Final = {"type": "integer"}
_DEFINITIONS: Final[Mapping[str, Any]] = MappingProxyType(
    {
        "number": {
            "description": "A number, or null where the calculation has no value for it.",
            "anyOf": [{"type": "number"}, {"type": "null"}],
        },
        "quantity": {
            "description": "A value with its unit.",
            "type": "object",
            "properties": {"value": _NUMBER, "unit": _TEXT},
            "required": ["value", "unit"],
            "additionalProperties": False,
        },
        "quantities": {
            "description": "The values of a column with their unit.",
            "type": "object",
            "properties": {"value": {"type": "array", "items": _NUMBER}, "unit": _TEXT},
            "required": ["value", "unit"],
            "additionalProperties": False,
        },
        "range": {
            "description": "Two values with their unit: the lowest and the highest.",
            "type": "object",
            "properties": {
                "value": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 2,
                    "maxItems": 2,
                },
                "unit": _TEXT,
            },
            "required": ["value", "unit"],
            "additionalProperties": False,
        },
    }
)
"""The definitions that the schema of an answer may use, by name."""


def _closed(properties: Mapping[str, Any], *, optional: tuple[str, ...] = ()) -> dict[str, Any]:
    """The schema of an object that has these keys and no other."""
    return {
        "type": "object",
        "properties": dict(properties),
        "required": [name for name in properties if name not in optional],
        "additionalProperties": False,
    }


def _of_a_kind(kind: str | None, *, several: bool = False) -> dict[str, Any]:
    """The schema of one number of a result as it is written: with its unit, if it has one.

    With ``several``, that of the numbers of a column, which have one unit together.
    """
    alone: dict[str, Any] = {"type": "array", "items": _NUMBER} if several else dict(_NUMBER)
    with_unit = dict(_QUANTITIES if several else _ONE_QUANTITY)
    if kind is None:
        return alone
    if units.UNITS_BY_KIND[kind][0] == "1":  # a number alone in SI, with a unit in another
        return {"anyOf": [alone, with_unit]}
    return with_unit


def _said(description: str, schema: Mapping[str, Any]) -> dict[str, Any]:
    """``schema`` with what it describes."""
    return {"description": description, **schema}


def _one(kind: str | None, description: str) -> dict[str, Any]:
    """The schema of one number of a result of ``kind``, with what it is."""
    return _said(description, _of_a_kind(kind))


def _column(kind: str | None, description: str) -> dict[str, Any]:
    """The schema of the numbers of a column of ``kind``, with what they are."""
    return _said(description, _of_a_kind(kind, several=True))


def _ordered(*kinds: str) -> tuple[str, ...]:
    """Kinds of quantity in the order of the units of the library."""
    return tuple(kind for kind in units.UNITS_BY_KIND if kind in kinds)


def _numbers_of(cls: type) -> dict[str, Any]:
    """The schema of a result whose fields are numbers: those of the class ``cls``."""
    _, described = documented(cls.__doc__)
    properties: dict[str, Any] = {}
    for each in dataclasses.fields(cls):
        said = {"description": described[each.name]} if each.name in described else {}
        kind = kind_of(each)  # as rodlift._calculations writes it: a quantity, or a number
        properties[each.name] = {**said, **_of_a_kind(kind if isinstance(kind, str) else None)}
    return _closed(properties)


def _kinds_of(cls: type, *more: str) -> tuple[str, ...]:
    """The kinds of quantity of the fields of ``cls`` and ``more``, in the order of the units."""
    found = {kind_of(each) for each in dataclasses.fields(cls)} | set(more)
    return tuple(kind for kind in units.UNITS_BY_KIND if kind in found)


def _references(schema: object) -> Iterator[str]:
    """The names of the definitions that ``schema`` refers to, at any depth."""
    if isinstance(schema, Mapping):
        for key, value in schema.items():
            if key == "$ref":
                yield str(value).rpartition("/")[2]
            else:
                yield from _references(value)
    elif isinstance(schema, list | tuple):
        for value in schema:
            yield from _references(value)


def _with_definitions(schema: dict[str, Any]) -> dict[str, Any]:
    """``schema`` with the definitions that it uses, and those that these use."""
    used: dict[str, Any] = {}
    waiting = list(_references(schema))
    while waiting:
        name = waiting.pop()
        if name not in used:
            used[name] = _DEFINITIONS[name]
            waiting.extend(_references(used[name]))
    ordered = {name: _DEFINITIONS[name] for name in _DEFINITIONS if name in used}
    return {**schema, "$defs": ordered} if ordered else schema


_WARNING: Final = _closed(
    {
        "category": {
            "description": "The class of the warning in rodlift.exceptions.",
            **_TEXT,
        },
        "message": _TEXT,
    }
)


def output_schema(tool: Tool) -> dict[str, Any]:
    """The JSON Schema of the answer of ``tool``: what ``Answer.written`` gives for it.

    Every tool gives the same keys. ``result`` may be null for a tool that has no result
    with another status than ``"ok"``, and every number of a result may be: JSON has
    neither NaN nor infinity.
    """
    result = tool.result()
    if tool.no_result:  # with another status than ok
        result = {"anyOf": [result, {"type": "null"}]}
    properties = {
        "rodlift": {"description": "The version of rodlift that computed the answer.", **_TEXT},
        "format_version": {
            "description": "The version of the format of a case, which the answer follows.",
            "type": "integer",
        },
        "command": {
            "description": (
                "The calculation, by its name. The command of this name of the program "
                "rodlift, where the program has it, gives the same answer."
            ),
            "const": tool.command,
        },
        "status": {
            "description": (
                "ok for a result. Another status says that the calculation ran and has no "
                "result to quote as it stands."
            ),
            "enum": list(tool.statuses),
        },
        "message": {
            "description": "Why the status is not ok. Only with such a status.",
            **_TEXT,
        },
        "inputs": {
            "description": "What was asked, beside the parts of a case, as the answer writes it.",
            **tool.inputs(),
        },
        "methods": {
            "description": "The method used for each choice that the calculation made.",
            "type": "object",
            "additionalProperties": _TEXT,
        },
        "result": {"description": tool.result_description, **result},
        "warnings": {
            "description": (
                "What rodlift reports about the result, each text once. They are part of "
                "the result."
            ),
            "type": "array",
            "items": _WARNING,
        },
    }
    # A copy at every depth: what the caller does with it changes no other answer.
    return copy.deepcopy(_with_definitions(_closed(properties, optional=("message",))))


def input_schema(tool: Tool) -> dict[str, Any]:
    """The JSON Schema of the arguments of ``tool``, with the definitions that it uses.

    A part of a case has the schema of the case (:func:`rodlift.case.schema`), where a
    quantity that has a unit is the object with its value and its unit and nothing else.
    """
    builder = SchemaBuilder(units_required=True)
    properties = {each.name: each.schema(builder) for each in tool.arguments}
    properties[_UNITS] = _units_schema(tool, builder)
    schema = {
        "type": "object",
        "properties": properties,
        "required": [each.name for each in tool.arguments if each.required],
        "additionalProperties": False,
    }
    if not schema["required"]:
        del schema["required"]
    return copy.deepcopy({**schema, "$defs": builder.definitions})


# --------------------------------------------------------------------------- #
# The tools
# --------------------------------------------------------------------------- #
def _fluid_properties(given: Mapping[str, Any]) -> Answer:
    case = _case(given, "fluid")
    pressure = read_quantity(given["pressure"], "pressure", "pressure")
    temperature = read_quantity(given["temperature"], "temperature", "temperature")
    return fluid_properties(case, pressure=pressure, temperature=temperature)


def _methods(given: Mapping[str, Any]) -> Answer:
    return methods(given.get("kind"), given.get("method"))


def _pressure_traverse(given: Mapping[str, Any]) -> Answer:
    case = _case(given, "fluid", "well")
    return pressure_traverse(
        case,
        liquid_rate=read_quantity(given["liquid_rate"], "liquid_rate", "liquid_rate"),
        pressure=read_quantity(given["pressure"], "pressure", "pressure"),
        start=given["start"],
        method=given.get("method"),
        temperature_model=given.get("temperature_model"),
        liquid_viscosity_method=given.get("liquid_viscosity_method"),
        liquid_density_method=given.get("liquid_density_method"),
        profile_points=_how_many(given, "profile_points"),
    )


def _temperature_profile(given: Mapping[str, Any]) -> Answer:
    case = _case(given, "fluid", "well")
    return temperature_profile(
        case,
        liquid_rate=_one_quantity(given, "liquid_rate", "liquid_rate"),
        temperature_model=given.get("temperature_model"),
        profile_points=_how_many(given, "profile_points"),
    )


def _inflow(given: Mapping[str, Any]) -> Answer:
    case = _case(given, "inflow")
    return inflow(
        case,
        pressure=_one_quantity(given, "pressure", "pressure"),
        rate=_one_quantity(given, "rate", "liquid_rate"),
        curve_points=_how_many(given, "curve_points"),
    )


def _operating_point(given: Mapping[str, Any]) -> Answer:
    case = _case(given, "fluid", "well", "inflow")
    return operating_point(case, method=given.get("method"), curves=_whether(given, "curves"))


_FROM_THE_INLET: Final = "from the inlet toward the outlet"
_RELATIONSHIP: Final = _said(
    "The inflow relationship, by the name of its class in rodlift.inflow.", _TEXT
)


def _traverse_result() -> dict[str, Any]:
    regimes = [str(regime.value) for regime in FlowRegime]
    profile = _closed(
        {
            "distance": _column("length", "The distance of each node from the inlet."),
            "elevation": _column("length", "The elevation of each node above the inlet."),
            "pressure": _column("pressure", "The absolute pressure at each node."),
            "temperature": _column("temperature", "The temperature of the fluid at each node."),
            "holdup": _column(
                "fraction",
                "The liquid holdup in the segment of the march that starts at each node, "
                "toward the outlet; at the last node, in the one that ends there.",
            ),
            "regime": _said(
                "The flow regime in the same segment, as the correlation names it.",
                {
                    "type": "array",
                    "items": {"anyOf": [{"enum": regimes}, {"type": "null"}]},
                },
            ),
        }
    )
    return _closed(
        {
            "end": _said(
                "The end of the pipe that the march goes toward: the one opposite to start.",
                {"enum": list(_ENDS)},
            ),
            "end_pressure": _one(
                "pressure",
                "The absolute pressure at that end. null for a march that stopped before it.",
            ),
            "pressure_error": _one(
                "pressure_difference",
                "The estimate of the error that the steps of the march leave in "
                "last_pressure. It is not the error of the correlation.",
            ),
            "last_pressure": _one(
                "pressure",
                "The absolute pressure at the last node that was computed: end_pressure, "
                "or the pressure where the march stopped.",
            ),
            "last_distance": _one("length", "The distance of that node from the inlet."),
            "nodes": _said("How many nodes the march has.", _WHOLE),
            "profile": _said(
                f"Nodes of the march, {_FROM_THE_INLET}: evenly by their order, with the "
                "first and the last among them, or every node where there are no more than "
                "were asked for. Only with profile_points.",
                profile,
            ),
        },
        optional=("profile",),
    )


def _temperature_result() -> dict[str, Any]:
    profile = _closed(
        {
            "distance": _column("length", "The distance of each point from the inlet."),
            "surrounding_temperature": _column(
                "temperature", "The temperature of the surroundings at each point."
            ),
            "temperature": _column("temperature", "The temperature of the fluid at each point."),
        }
    )
    return _closed(
        {
            "relaxation_distance": _column(
                "length",
                "The relaxation distance of each section of the pipe, from the inlet. An "
                "empty list for a model that has none.",
            ),
            "outlet_temperature": _one(
                "temperature", "The temperature of the fluid at the outlet."
            ),
            "profile": _said(
                f"Points equally spaced along the pipe, {_FROM_THE_INLET}. Only with "
                "profile_points.",
                profile,
            ),
        },
        optional=("profile",),
    )


def _inflow_result() -> dict[str, Any]:
    curve = _closed(
        {
            "pressure": _column(
                "pressure",
                "Flowing bottomhole pressures, equally spaced from the reservoir pressure "
                "down to zero.",
            ),
            "rate": _column("liquid_rate", "The stock-tank rate at each pressure."),
        }
    )
    return _closed(
        {
            "relationship": _RELATIONSHIP,
            "reservoir_pressure": _one("pressure", "The average reservoir pressure, absolute."),
            "max_rate": _one(
                "liquid_rate", "The stock-tank rate at a flowing bottomhole pressure of zero."
            ),
            "pressure": _one(
                "pressure",
                "The flowing bottomhole pressure of the point that was asked for: the one "
                "given, or the one at the rate given. null where neither was given.",
            ),
            "rate": _one(
                "liquid_rate",
                "The stock-tank rate of that point: the one at the pressure given, or the "
                "one given. null where neither was given.",
            ),
            "curve": _said("The inflow curve. Only with curve_points.", curve),
        },
        optional=("curve",),
    )


def _operating_point_result() -> dict[str, Any]:
    curves = _closed(
        {
            "rate": _column(
                "liquid_rate",
                "The stock-tank liquid rates that the search scans, equally spaced up to the "
                "maximum rate of the inflow.",
            ),
            "inflow_pressure": _column(
                "pressure", "The flowing bottomhole pressure of the inflow curve at each rate."
            ),
            "outflow_pressure": _column(
                "pressure",
                "The bottomhole pressure that the tubing needs at each rate. null where the "
                "traverse does not reach the bottom.",
            ),
        }
    )
    return _closed(
        {
            "relationship": _RELATIONSHIP,
            "rate": _one(
                "liquid_rate",
                "The stock-tank liquid rate at which the well produces: 0 with no_flow, and "
                "null where the curves were not found to meet.",
            ),
            "pressure": _one(
                "pressure",
                "The flowing bottomhole pressure, absolute: that of the inflow curve at "
                "rate. The reservoir pressure with no_flow, and null where the curves were "
                "not found to meet.",
            ),
            "last_rate": _one(
                "liquid_rate",
                "The rate at which the search ended: rate, or what the status says.",
            ),
            "outflow_pressure": _one(
                "pressure",
                "The bottomhole pressure that the tubing needs at rate, by one more "
                "traverse. null unless the status is ok.",
            ),
            "outflow_evaluations": _said(
                "How many times the search computed the outflow curve, each time by one "
                "pressure traverse.",
                _WHOLE,
            ),
            "curves": _said("The two curves. Only with curves.", curves),
        },
        optional=("curves",),
    )


_PLACE: Final = _closed(
    {
        "where": {"description": "The function or the class of rodlift.", **_TEXT},
        "argument": {"description": "Its argument that takes the name.", **_TEXT},
        "default": {"description": "The method used when none is named.", **_TEXT},
        "in_a_case": {"description": "The same choice in the data of a case.", **_TEXT},
    },
    optional=("in_a_case",),
)
_KIND: Final[Mapping[str, Any]] = MappingProxyType(
    {
        "what": {"description": "What a method of this kind computes.", **_TEXT},
        "chosen_in": {
            "description": "Where a method of this kind is chosen.",
            "type": "array",
            "items": _PLACE,
        },
    }
)
_METHOD: Final = _closed(
    {
        "developed_for": {
            "description": "The flow that a pressure-gradient correlation was developed for.",
            **_TEXT,
        },
        "inclination": {
            "description": (
                "The pipe inclinations, from the horizontal and in the direction of flow, "
                "in which a pressure-gradient correlation is used without a warning."
            ),
            "$ref": "#/$defs/range",
        },
        "sources": {
            "description": "The keys of the references that the method comes from.",
            "type": "array",
            "items": _TEXT,
        },
    },
    optional=("developed_for", "inclination"),
)


def _methods_result() -> dict[str, Any]:
    names = {"description": "Its methods, by name.", "type": "array", "items": _TEXT}
    every_kind = _closed(
        {
            "kinds": {
                "description": "Every kind of method, by name.",
                "type": "object",
                "additionalProperties": _closed({**_KIND, "methods": names}),
            }
        }
    )
    one_kind = _closed(
        {
            **_KIND,
            "methods": {
                "description": "The methods of the kind, or the one that was named, by name.",
                "type": "object",
                "additionalProperties": _METHOD,
            },
            "references": {
                "description": (
                    "The references in full, by key: those of the sources, and those that "
                    "the text of one of them cites."
                ),
                "type": "object",
                "additionalProperties": _TEXT,
            },
        }
    )
    return {"anyOf": [every_kind, one_kind]}


_GAUGE: Final = tuple(
    name
    for name in units.UNITS_BY_KIND["pressure"]
    if units.to_si(0.0, name, kind="pressure") != 0.0
)
"""The units of a gauge pressure, whose zero is one atmosphere: a description names them."""

TOOLS: Final[Mapping[str, Tool]] = MappingProxyType(
    {
        tool.name: tool
        for tool in (
            Tool(
                name="fluid_properties",
                title="Black-oil fluid properties at one pressure and temperature",
                description=(
                    "The properties of a produced black-oil fluid (oil, gas and water) at "
                    "one pressure and temperature, from published correlations: the "
                    "bubble-point pressure; the gas in solution, the formation volume "
                    "factor, the density and the viscosity of the oil and of the water; the "
                    "compressibility of the undersaturated oil; and the gravity, the "
                    "compressibility factor, the formation volume factor, the density and "
                    "the viscosity of the gas. Use it wherever a question needs a property "
                    "of the fluid at a state, and do not compute one from memory of a "
                    "correlation. "
                    "fluid needs the stock-tank oil gravity (api), the gas gravity (gas_sg) "
                    "and the producing gas-oil ratio (gor) at least; fluid.correlations "
                    "names the correlation of each property, and the tool methods lists "
                    "them with their sources. The pressure is absolute, unless its unit is "
                    f"a gauge one ({', '.join(_GAUGE)}). In the answer, status is ok or "
                    "out_of_correlation_domain: a correlation has no value at this state, "
                    "message says which, and result is null. methods has the correlation "
                    "used for each property."
                ),
                command="fluid",
                arguments=(
                    _part("fluid"),
                    _quantity(
                        "pressure",
                        "pressure",
                        "The pressure at which the properties are wanted: absolute, unless "
                        f"its unit is a gauge one ({', '.join(_GAUGE)}).",
                    ),
                    _quantity(
                        "temperature",
                        "temperature",
                        "The temperature at which the properties are wanted.",
                    ),
                ),
                run=_fluid_properties,
                statuses=("ok", "out_of_correlation_domain"),
                kinds=_kinds_of(FluidProperties, "pressure", "temperature"),
                inputs=lambda: _closed({"pressure": _ONE_QUANTITY, "temperature": _ONE_QUANTITY}),
                result=lambda: _numbers_of(FluidProperties),
                result_description=(
                    "The properties at the state, each with its unit. null where the status "
                    "is not ok."
                ),
                no_result=True,
            ),
            Tool(
                name="pressure_traverse",
                title="Pressure at the other end of a well or of a flowline",
                description=(
                    "The pressure at the other end of a well or of a flowline that carries "
                    "oil, gas and water together, from the pressure at one end and the "
                    "liquid rate: a march along the pipe, by steps that it chooses for "
                    "their error, with a published correlation for the pressure gradient. "
                    "Use it for the flowing bottomhole pressure of a well from its wellhead "
                    "pressure (start outlet), for the wellhead pressure from a bottomhole "
                    "pressure (start inlet), and for the pressure along a line. It needs "
                    "fluid, well, liquid_rate, pressure and start. "
                    "well.pipe has the sections of the pipe in the direction of flow, from "
                    "the inlet (the bottom of a well) to the outlet (its wellhead), each "
                    "with its inclination from the horizontal: 90 deg in a vertical well, 0 "
                    "in a level line, negative where the flow goes down. "
                    "well.bottomhole_temperature and well.surface_temperature are the "
                    "temperatures of the surroundings at the inlet and at the outlet. The "
                    "wellhead pressure of well is not used: the pressure of the traverse is "
                    "the argument pressure, at the end that start names. Without method the "
                    f"correlation is {default_of(Use(_TRAVERSE, 'method'))}, where the tool "
                    f"operating_point takes {default_of(Use(_OUTFLOW, 'method'))}: name the "
                    "same one in both to compare them. The correlations do not give the "
                    "same pressure, and in a slow well they can be far apart; the tool "
                    "methods lists them (kind pressure_gradient) with the flow that each "
                    "was developed for. In the answer, status is ok; not_converged for a "
                    "march that reached the other end without meeting its tolerance; or "
                    "below_atmospheric, out_of_correlation_domain or critical_flow for a "
                    "march that stopped before the other end: end_pressure is then null, "
                    "and last_pressure and last_distance say where it stopped. "
                    "pressure_error is the estimate of the error that the steps leave in "
                    "the pressure, and not the error of the correlation. A warning that "
                    "the march makes at many of its steps comes once, with the numbers of "
                    "the first. profile_points asks for the profile: nodes of the march "
                    "with their pressure, their temperature, the liquid holdup and the "
                    "flow regime."
                ),
                command="traverse",
                arguments=(
                    _part("fluid"),
                    _part("well"),
                    _quantity(
                        "liquid_rate",
                        "liquid_rate",
                        "The stock-tank liquid rate of the stream: oil and water together, "
                        "with the water cut of the fluid.",
                    ),
                    _quantity(
                        "pressure",
                        "pressure",
                        "The pressure that is known, at the end of the pipe that start "
                        f"names: absolute, unless its unit is a gauge one ({', '.join(_GAUGE)}).",
                    ),
                    _name(
                        "start",
                        "The end of the pipe where the pressure is known, from which the "
                        "march starts: inlet, the bottom of a well, or outlet, its wellhead.",
                        _ENDS,
                        required=True,
                    ),
                    _method(
                        "method", "pressure_gradient", "The correlation of the pressure gradient."
                    ),
                    _method(
                        "temperature_model",
                        "temperature_profile",
                        "The temperature of the fluid between those of the two ends: linear, "
                        "that of the surroundings, or shiu_beggs, that of a fluid that cools "
                        "more slowly than the surroundings on its way up a well.",
                    ),
                    _method(
                        "liquid_viscosity_method",
                        "liquid_viscosity",
                        "The rule for the viscosity of oil and water flowing together.",
                    ),
                    _method(
                        "liquid_density_method",
                        "liquid_density",
                        "The rule for the density of oil and water flowing together.",
                    ),
                    _points(
                        "profile_points",
                        "How many nodes of the march the answer has as its profile",
                        "profile",
                    ),
                ),
                run=_pressure_traverse,
                statuses=(
                    "ok",
                    "not_converged",
                    "below_atmospheric",
                    "out_of_correlation_domain",
                    "critical_flow",
                ),
                kinds=_ordered(
                    "pressure",
                    "pressure_difference",
                    "temperature",
                    "length",
                    "liquid_rate",
                    "fraction",
                ),
                inputs=lambda: _closed(
                    {
                        "liquid_rate": _ONE_QUANTITY,
                        "pressure": _ONE_QUANTITY,
                        "start": {"enum": list(_ENDS)},
                    }
                ),
                result=_traverse_result,
                result_description=(
                    "The pressure at the other end of the pipe, with the estimate of its "
                    "error, and where the march ended. With any status."
                ),
            ),
            Tool(
                name="temperature_profile",
                title="Temperature of the fluid along a well or a flowline",
                description=(
                    "The temperature of the fluid along a well or a flowline, and that of "
                    "its surroundings, between the temperatures of the surroundings at the "
                    "two ends of the pipe (well.bottomhole_temperature at the inlet, "
                    "well.surface_temperature at the outlet): the temperatures that the "
                    "tool pressure_traverse uses. With the model linear, the default, the "
                    "fluid is at the temperature of its surroundings, which follows the "
                    "vertical depth in a well and the distance in a level line. With "
                    "shiu_beggs the fluid of a well cools on its way up more slowly than "
                    "its surroundings, by the relaxation distance of Shiu and Beggs: use it "
                    "for the flowing temperature at the wellhead. It needs fluid and "
                    "liquid_rate, which the model linear does not take. In the answer, "
                    "outlet_temperature is the temperature of the fluid at the outlet, and "
                    "relaxation_distance has one distance for each section of the pipe. "
                    "profile_points asks for the profile, at distances equally spaced from "
                    "the inlet to the outlet."
                ),
                command="temperature",
                arguments=(
                    _part("well"),
                    _part("fluid", required=False),
                    _quantity(
                        "liquid_rate",
                        "liquid_rate",
                        "The stock-tank liquid rate of the stream, oil and water together. "
                        "With the model shiu_beggs, and with no other.",
                        required=False,
                    ),
                    _method(
                        "temperature_model",
                        "temperature_profile",
                        "The model of the temperature of the fluid: linear or shiu_beggs.",
                    ),
                    _points(
                        "profile_points",
                        "How many points along the pipe the answer has as its profile",
                        "profile",
                    ),
                ),
                run=_temperature_profile,
                statuses=("ok",),
                kinds=_ordered("temperature", "length", "liquid_rate"),
                inputs=lambda: _closed({"liquid_rate": _ONE_QUANTITY}, optional=("liquid_rate",)),
                result=_temperature_result,
                result_description=(
                    "The temperature of the fluid at the outlet and the relaxation distances."
                ),
            ),
            Tool(
                name="inflow",
                title="Inflow performance of a well: its rate at a flowing pressure",
                description=(
                    "What an inflow performance relationship (IPR) gives for a well: the "
                    "stock-tank rate that the reservoir delivers at a flowing bottomhole "
                    "pressure, or the flowing bottomhole pressure for a rate, and the "
                    "maximum rate, at a flowing pressure of zero. inflow is the "
                    "relationship, by its type: LinearIPR (a constant productivity index), "
                    "VogelIPR (Vogel's curve, with Standing's flow efficiency), "
                    "FetkovichIPR (the back-pressure equation), WigginsIPR (oil and water, "
                    "each with its curve) or CompositeIPR (oil and water, above and below "
                    "the bubble point). Each one is given by its own numbers, or fitted to "
                    "a well test by the type whose name ends in .from_test: "
                    "VogelIPR.from_test takes reservoir_pressure and the rate and the "
                    "pressure of the test. Give pressure for the rate at that pressure, or "
                    "rate for the pressure at that rate, or neither for the maximum rate "
                    "alone. A pressure above the reservoir pressure and a rate above the "
                    "maximum are refused. Pressures are absolute. curve_points asks for the "
                    "curve: the rates at pressures equally spaced from the reservoir "
                    "pressure down to zero."
                ),
                command="inflow",
                arguments=(
                    _part("inflow"),
                    _quantity(
                        "pressure",
                        "pressure",
                        "The flowing bottomhole pressure at which the rate is wanted: "
                        f"absolute, unless its unit is a gauge one ({', '.join(_GAUGE)}). Not "
                        "with rate.",
                        required=False,
                    ),
                    _quantity(
                        "rate",
                        "liquid_rate",
                        "The stock-tank rate for which the flowing bottomhole pressure is "
                        "wanted. Not with pressure.",
                        required=False,
                    ),
                    _points("curve_points", "How many points the answer has as the curve", "curve"),
                ),
                run=_inflow,
                statuses=("ok",),
                kinds=_ordered("pressure", "liquid_rate"),
                inputs=lambda: _closed(
                    {"pressure": _ONE_QUANTITY, "rate": _ONE_QUANTITY},
                    optional=("pressure", "rate"),
                ),
                result=_inflow_result,
                result_description=(
                    "The reservoir pressure and the maximum rate of the relationship, and "
                    "the point of its curve that was asked for."
                ),
            ),
            Tool(
                name="operating_point",
                title="Rate and bottomhole pressure of a flowing well",
                description=(
                    "The stock-tank liquid rate at which a flowing well produces, and its "
                    "flowing bottomhole pressure: the point where the inflow curve of the "
                    "reservoir meets the outflow curve of the tubing, which is the "
                    "bottomhole pressure that the tubing needs to carry each rate to the "
                    "wellhead (nodal analysis, with the node at the bottom of the well). It "
                    "needs fluid, inflow and well, and well.wellhead_pressure with them. "
                    "Each point of the outflow curve is one pressure traverse down the "
                    "tubing, and the search computes some sixty of them: this is the "
                    "slowest of the tools, and slower with a pipe of many sections. Without "
                    f"method the correlation is {default_of(Use(_OUTFLOW, 'method'))}. In "
                    "the answer, status is ok where the curves meet at rate and pressure; "
                    "no_flow for a well that does not flow, where the tubing needs more "
                    "pressure than the reservoir gives at every rate, and rate is 0; "
                    "inflow_above_outflow, outflow_undefined or discontinuous where the "
                    "curves were not found to meet: rate and pressure are then null, and "
                    "last_rate is where the search ended. A warning that the traverses "
                    "make at many rates comes once, with the numbers of the first. A well "
                    "that pumps is not this tool: it describes a well that flows by "
                    "itself. curves asks for the two curves, at the rates that the search "
                    "scans."
                ),
                command="nodal",
                arguments=(
                    _part("fluid"),
                    _part("well"),
                    _part("inflow"),
                    _method(
                        "method",
                        "pressure_gradient",
                        "The correlation of the pressure gradient of the outflow curve.",
                        where=_OUTFLOW,
                    ),
                    _flag(
                        "curves",
                        "Whether the answer has the two curves, at the rates that the "
                        "search scans. Without it, false.",
                    ),
                ),
                run=_operating_point,
                statuses=(
                    "ok",
                    "no_flow",
                    "inflow_above_outflow",
                    "outflow_undefined",
                    "discontinuous",
                ),
                kinds=_ordered("pressure", "liquid_rate"),
                inputs=lambda: _closed({}),
                result=_operating_point_result,
                result_description=(
                    "The rate and the flowing bottomhole pressure of the well, and where "
                    "the search ended. With any status."
                ),
            ),
            Tool(
                name="methods",
                title="The methods of rodlift and their sources",
                description=(
                    "The methods that rodlift chooses by a name, such as the correlation "
                    "for a pressure gradient or for the viscosity of the oil, with the "
                    "publications that each one comes from. Without arguments: every kind "
                    "of method, what it computes, the names of its methods, and where one "
                    "is chosen, with the default there. With kind: the methods of that kind "
                    "with their sources, and the references in full; a correlation for the "
                    "pressure gradient also says the flow that it was developed for and the "
                    "pipe inclinations in which it is used without a warning. With kind and "
                    "method: that method alone. Use it before a correlation is chosen, and "
                    "to cite the source of a method that an answer names."
                ),
                command="methods",
                arguments=(
                    _name("kind", "A kind of method.", tuple(KINDS)),
                    _name("method", "One method of the kind, by its name. Given with kind."),
                ),
                run=_methods,
                statuses=("ok",),
                kinds=("angle",),
                inputs=lambda: _closed(
                    {"kind": _TEXT, "method": _TEXT}, optional=("kind", "method")
                ),
                result=_methods_result,
                result_description="The kinds of method, or the methods of one kind.",
            ),
        )
    }
)
"""Every tool, by name, in the order in which a server lists them."""


# --------------------------------------------------------------------------- #
# A call
# --------------------------------------------------------------------------- #
def call(name: str, arguments: object = None) -> dict[str, Any]:
    """Run the tool ``name`` with ``arguments`` and give its answer as it is written.

    Parameters
    ----------
    name
        The name of a tool of :data:`TOOLS`.
    arguments
        The arguments, as plain data: a mapping by the names of the arguments of the
        tool. ``None`` is a call without arguments.

    Returns
    -------
    dict
        What ``Answer.written`` gives, ready for ``json.dumps(..., allow_nan=False)``
        and valid by :func:`output_schema`: with any status, and with the warnings of
        the reading of the arguments and of the calculation.

    Raises
    ------
    InvalidInputError
        If ``name`` is not a tool, if the arguments are not those of the tool, hold more
        than :data:`MOST_VALUES` values or have a quantity without its unit, or if the
        library refuses a value. The message names the argument.
    """
    if not isinstance(name, str) or name not in TOOLS:
        known = list(TOOLS)
        meant = nearest(name, known) if isinstance(name, str) else ""
        msg = f"{short(name)} is not a tool of rodlift: {meant}there are {listed(known)}"
        raise InvalidInputError(msg)
    tool = TOOLS[name]
    given = _given(tool, arguments)
    written_in = _shown(tool, given)
    with collect() as said:
        answer = tool.run(given)
    answer = dataclasses.replace(answer, warnings=distinct([*said, *answer.warnings]))
    return answer.written(written_in)


def text_of(written: Mapping[str, Any]) -> str:
    """An answer as the text that goes beside it, for a client that reads text alone.

    The same JSON and nothing else: no sentence is written beside it that a reader of
    the structured answer would miss.
    """
    return json.dumps(written, ensure_ascii=False, allow_nan=False)


def reference() -> dict[str, dict[str, Any]]:
    """Every tool as data: what ``tests/mcp.json`` holds and what its reference page shows.

    The name of each tool, with its title, its description, its arguments (name,
    whether it is required, what it is), and the two schemas.
    """
    listed_tools: dict[str, dict[str, Any]] = {}
    for tool in TOOLS.values():
        arguments = [
            {"name": each.name, "required": each.required, "description": each.description}
            for each in tool.arguments
        ]
        arguments.append(
            {"name": _UNITS, "required": False, "description": _units_description(tool)}
        )
        listed_tools[tool.name] = {
            "title": tool.title,
            "description": tool.description,
            "arguments": arguments,
            "input_schema": input_schema(tool),
            "output_schema": output_schema(tool),
        }
    return listed_tools
