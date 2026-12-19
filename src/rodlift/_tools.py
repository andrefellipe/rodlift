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
- **Bounded work.** The arguments of one call hold :data:`MOST_VALUES` values at most.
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
from rodlift._calculations import Answer, Units, fluid_properties, methods
from rodlift._catalogue import KINDS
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
)
from rodlift._kinds import kind_of
from rodlift._report import collect, distinct
from rodlift.case import Case, _part_schema, _read_parts
from rodlift.exceptions import InvalidInputError
from rodlift.pvt import FluidProperties

__all__ = [
    "ANNOTATIONS",
    "INSTRUCTIONS",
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
    ``run`` reads them and computes. ``command`` is the command of the program
    ``rodlift`` that gives the same answer. ``statuses`` are those that its answer may
    have, ``kinds`` the kinds of quantity that the answer may hold, and ``inputs`` and
    ``result`` the schemas of these two parts of the answer.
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


# --------------------------------------------------------------------------- #
# The arguments: their schemas and how they are read
# --------------------------------------------------------------------------- #
def _part(name: str) -> Argument:
    """The argument that is the part ``name`` of a case, by the name and the form of the case."""
    _, parts = documented(Case.__doc__)
    return Argument(name, parts.get(name, ""), lambda builder: _part_schema(builder, name))


def _quantity(name: str, kind: str, description: str) -> Argument:
    """An argument that is one quantity of ``kind``, with its unit."""
    return Argument(
        name,
        description,
        lambda builder: {"description": description, **builder.quantity(kind)},
    )


def _name(name: str, description: str, choices: tuple[str, ...] = ()) -> Argument:
    """An optional argument that is a name: one of ``choices``, where they are few."""
    form: dict[str, Any] = {"enum": list(choices)} if choices else {"type": "string"}
    return Argument(name, description, lambda _: {"description": description, **form}, False)


def _case(given: Mapping[str, Any], *parts: str) -> Case:
    """The case that has the parts ``parts`` of the arguments, every quantity with its unit."""
    data = {name: given[name] for name in parts if name in given}
    return Case(**_read_parts(data, units_required=True))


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
_TEXT: Final = {"type": "string"}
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


def _of_a_kind(kind: str | None) -> dict[str, Any]:
    """The schema of one number of a result as it is written: with its unit, if it has one."""
    if kind is None:
        return dict(_NUMBER)
    if units.UNITS_BY_KIND[kind][0] == "1":  # a number alone in SI, with a unit in another
        return {"anyOf": [dict(_NUMBER), dict(_ONE_QUANTITY)]}
    return dict(_ONE_QUANTITY)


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

    Every tool gives the same keys. ``result`` may be null for a tool that has another
    status than ``"ok"``, and so may every number of a result: JSON has neither NaN nor
    infinity.
    """
    result = tool.result()
    if len(tool.statuses) > 1:  # with another status than ok, there may be no result
        result = {"anyOf": [result, {"type": "null"}]}
    properties = {
        "rodlift": {"description": "The version of rodlift that computed the answer.", **_TEXT},
        "format_version": {
            "description": "The version of the format of a case, which the answer follows.",
            "type": "integer",
        },
        "command": {
            "description": (
                "The calculation, by the name of the command of the program rodlift that "
                "gives the same answer."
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
