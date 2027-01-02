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
  the pipe of a well and the rod string of a pump :data:`MOST_SECTIONS` sections, and a
  measured card :data:`MOST_CARD_POINTS` points. A simulation of a rod pump runs
  :data:`MOST_CYCLES` cycles at most. The library bounds the rest of its work: the cells
  of its grid and the cycles that it runs by itself (``rodlift.rodpump.simulate``,
  ``rodlift.rodpump.diagnose``), and a tool gives such a refusal the place in its
  arguments before it computes. The time of a call is not bounded here: a
  traverse far from any well can take what the bound of the library on its own
  evaluations allows (``rodlift.traverse.march``), which is tens of seconds, and an
  operating point is some sixty traverses. The heaviest simulation of a rod pump that
  these bounds leave takes two minutes, and the operating point of a rod pump is some
  ten simulations, and thirty-one where its search ends without a balance.
  ``docs/scope.md`` gives the times as they were measured.
- **The descriptions are part of the interface.** A model reads the name, the
  description and the schema of a tool as instructions: ``tests/mcp.json`` holds them,
  and they change on purpose.
"""

from __future__ import annotations

import copy
import dataclasses
import inspect
import json
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Final

from rodlift import units
from rodlift._calculations import (
    FORMER_KEYS,
    Answer,
    Units,
    fluid_properties,
    inflow,
    methods,
    operating_point,
    pressure_traverse,
    pumping_unit_kinematics,
    rod_pump_design_checks,
    rod_pump_diagnose,
    rod_pump_operating_point,
    rod_pump_simulate,
    temperature_profile,
)
from rodlift._catalogue import KINDS, Use, default_of
from rodlift._data import (
    SchemaBuilder,
    as_given,
    documented,
    listed,
    nearest,
    read,
    read_number,
    read_quantity,
    refuse,
    short,
    shown,
    unit_name,
    whole,
)
from rodlift._deprecate import message
from rodlift._kinds import kind_of
from rodlift._report import arithmetic, collect, distinct
from rodlift.case import _CARD_POINTS, Case, SurfaceCard, _part_schema, _read_parts
from rodlift.exceptions import Diagnostic, InvalidInputError
from rodlift.flow import FlowRegime
from rodlift.pvt import FluidProperties
from rodlift.rodpump import (
    ROD_GRADE_TENSILE_STRENGTH,
    SERVICE_FACTORS,
    AirCounterbalance,
    CrankCounterbalance,
    PumpingUnit,
    RodString,
    UnitRating,
    diagnose,
    parse_unit_designation,
)
from rodlift.rodpump.model import _check_travel
from rodlift.rodpump.simulate import _check_speed

__all__ = [
    "ANNOTATIONS",
    "INSTRUCTIONS",
    "MOST_CARD_POINTS",
    "MOST_CYCLES",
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
"""The most sections that the pipe of one call has, and the most that its rod string has.

The work of a pressure traverse grows with the sections of its pipe, in each of which the
march takes several steps, and an operating point is some sixty traverses. Fifty sections
are a deviated well with a station every 30 m down to 1,500 m. A survey with more stations
is joined into fewer sections, or the calculation is run from Python, where nothing is
bounded. ``tests/test_tools_flow.py`` counts the steps of an operating point with a pipe
of this many sections.

A simulation of a rod pump follows the load at the two ends of every section of the rod
string, at every step of time, and the checks of a design answer with a row for each
section: the work and the answer grow with their number too. A rod string has a few
sections, one for each diameter; fifty are more than a string that is described rod size
by rod size, with its sinker bars. ``tests/test_tools_rodpump.py`` counts the points that
a simulation follows with this many, and holds the answer of the checks below the size at
which a client cuts it.
"""

MOST_CYCLES: Final = 100
"""The most cycles that a simulation of a rod pump runs in one call.

With ``cycles`` in its options a simulation runs as many as it is told, and the library
takes any number: a call that asks for more than these is refused. Without ``cycles`` it
runs until its cycle repeats, for as many at most, and the library refuses the pumping
speed at which it would run more, from 400 strokes/min (``rodlift.rodpump.simulate``).

The operating point of a rod pump is some ten simulations, and thirty-one where its search
ends without a balance: one at the lowest intake pressure, and one for each halving of the
interval of the search, which closes after thirty
(``rodlift.nodal.rod_pump_operating_point``). ``tests/test_tools_rodpump.py`` counts them.
"""

MOST_CARD_POINTS: Final = 2_000
"""The most points that the measured card of one call has.

The card is the one large argument of a tool: a model writes every number of it, and the
two columns of a card of this many points are tens of thousands of characters. The card
that *Getting started* diagnoses, of a simulation at 8 strokes/min, has 1,500 points. A
longer card is given with fewer points, equally spaced in time over the cycle, or it is
diagnosed from Python, where a card has up to 25,000.
"""

MOST_POINTS: Final = 100
"""The most points of a profile or of a curve that one answer has.

A model reads every number that it is given, and one client cuts the result of a tool at
25,000 tokens. ``tests/test_tools_flow.py`` and ``tests/test_tools_rodpump.py`` hold the
longest answers with this many points below that size, counted in bytes: the longest that
was found has 15,581, the checks of a rod string of fifty sections with the torque of a
cycle.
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
    "fluid, well, inflow, rod_pump and options are the parts of one well, as a case of "
    "rodlift describes it, and they are the same in every tool. Nothing is kept between "
    "two calls: give them again in each one.\n"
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
_A_DESIGNATION: Final = "C-228D-213-86"
"""An API Spec 11E designation of a pumping unit, for the descriptions and the messages."""
_LONGEST_DESIGNATION: Final = 40
"""The most characters of a designation that is read.

A designation has some fifteen. The library reads one of any length, and a long run of
spaces takes it a time that grows with the square of the length: a text is one value of
the arguments, whatever its length, so that the count of the values does not bound it.
"""
_COUNTERBALANCES: Final = (CrankCounterbalance, AirCounterbalance)
_SYSTEMS: Final = ("si", "field")
_TRAVERSE: Final = "rodlift.traverse.pressure_traverse"
_OUTFLOW: Final = "rodlift.nodal.tubing_outflow"
_ROD_PUMP_POINT: Final = "rodlift.nodal.rod_pump_operating_point"
_ROD_LOADING: Final = "rodlift.rodpump.rod_string_loading"
_DIAGNOSIS: Final = "rodlift.rodpump.diagnose"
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
    answer: that of the command of the program ``rodlift`` that gives the same answer.
    ``statuses`` are those that its answer may have, ``kinds`` the kinds of quantity that
    the answer may hold, and ``inputs`` and ``result`` the schemas of these two parts of
    the answer. ``no_result`` are the statuses with which an answer has no result at all.
    ``sized`` refuses arguments that are too large for the tool in its own words, before
    the refusal of every tool for too many values: it is given the arguments as they
    came, and whether they hold more values than one call takes.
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
    no_result: tuple[str, ...] = ()
    sized: Callable[[Mapping[str, Any], bool], None] | None = None


# --------------------------------------------------------------------------- #
# The arguments: their schemas and how they are read
# --------------------------------------------------------------------------- #
_BOUND_OF_A_PART: Final[Mapping[str, str]] = MappingProxyType(
    {
        "well": f"Its pipe has {MOST_SECTIONS} sections at most.",
        "rod_pump": f"Its rod string has {MOST_SECTIONS} sections at most.",
        "options": f"Its cycles are {MOST_CYCLES} at most.",
    }
)
"""What a part of a case says besides of its size in one call."""


def _part(name: str, *, required: bool = True) -> Argument:
    """The argument that is the part ``name`` of a case, by the name and the form of the case.

    A part that one call bounds says besides how large it may be.
    """
    _, parts = documented(Case.__doc__)
    said = parts.get(name, "")
    if name in _BOUND_OF_A_PART:
        said = f"{said} {_BOUND_OF_A_PART[name]}".lstrip()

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


def _method(
    argument: str,
    kind: str,
    description: str,
    *,
    where: str = _TRAVERSE,
    name: str | None = None,
) -> Argument:
    """The optional argument that names a method of ``kind``, with the default of ``where``.

    ``argument`` is the argument of ``where`` that takes the method, and ``name`` that of
    the tool where it is another.
    """
    default = default_of(Use(where, argument))
    said = f"{description} Without it, {default}."
    return _name(name or argument, said, KINDS[kind].names, default=default)


def _points(name: str, description: str, what: str, *, fewer: str = "") -> Argument:
    """The optional argument that asks for so many points of ``what``: a profile, a curve.

    ``fewer`` says what a count above the points computed gives, where the points are
    picked from those of the calculation and not computed at the count.
    """
    said = f"{description}, from 2 to {MOST_POINTS}{fewer}. Without it, the answer has no {what}."
    return Argument(name, said, lambda _: {"description": said, "type": "integer"}, False)


def _flag(name: str, description: str) -> Argument:
    """An optional argument that is true or false, and false without it."""
    form = {"description": description, "type": "boolean", "default": False}
    return Argument(name, description, lambda _: dict(form), False)


def _number(name: str, description: str) -> Argument:
    """An optional argument that is a number without a unit."""
    form = {"description": description, "type": "number"}
    return Argument(name, description, lambda _: dict(form), False)


def _object(name: str, description: str, *classes: type, required: bool = True) -> Argument:
    """An argument that is an object of one of ``classes``, in the form of its data."""
    return Argument(
        name,
        description,
        lambda builder: {"description": description, **builder.one_of(classes)},
        required,
    )


def _capped(schema: Any, most: int) -> Any:
    """``schema`` with no list of more than ``most`` items, at any depth."""
    if isinstance(schema, Mapping):
        return {
            key: min(value, most) if key == "maxItems" else _capped(value, most)
            for key, value in schema.items()
        }
    if isinstance(schema, list):
        return [_capped(item, most) for item in schema]
    return schema


def _card(name: str, description: str) -> Argument:
    """The argument that is a measured card, with the points that one call takes."""

    def form(builder: SchemaBuilder) -> dict[str, Any]:
        reference = builder.one_of((SurfaceCard,))
        defined = reference["$ref"].rpartition("/")[2]
        # The class takes the longest card of a simulation, and one call fewer points.
        builder.definitions[defined] = _capped(builder.definitions[defined], MOST_CARD_POINTS)
        return {"description": description, **reference}

    return Argument(name, description, form)


def _bounded_rods(rods: RodString, path: str) -> RodString:
    """``rods``, or the refusal of a rod string of more sections than one call takes."""
    sections = len(rods.sections)
    if sections > MOST_SECTIONS:
        raise refuse(
            path,
            f"has {sections} sections, and the rod string of one call has {MOST_SECTIONS} at "
            "most: join the sections of one diameter that follow each other, or run the "
            "calculation from Python, which does not bound them",
        )
    return rods


def _in_place(path: str, check: Callable[..., None], *values: Any) -> None:
    """Run a check of the library on ``values``, and give its refusal the place ``path``.

    The library makes the same check when it computes, and knows no arguments of a tool.
    """
    try:
        check(*values)
    except InvalidInputError as error:
        raise refuse(path, str(error)) from None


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
            "from Python, which does not bound them",
        )
    cycles = None if case.options is None else case.options.cycles
    if cycles is not None and cycles > MOST_CYCLES:
        raise refuse(
            "options.cycles",
            f"is {cycles}, and the simulation of one call runs {MOST_CYCLES} cycles at most: "
            "leave cycles out, and the simulation runs until its cycle repeats, or run it "
            "from Python, which does not bound them",
        )
    if case.rod_pump is not None:
        rods, period = case.rod_pump.rods, case.rod_pump.motion.period
        _bounded_rods(rods, "rod_pump.rods")
        _in_place("rod_pump.rods", _check_travel, rods, period, "the pump")
        if cycles is None:
            _in_place("rod_pump.motion.strokes_per_minute", _check_speed, period)
    return case


def _one_quantity(given: Mapping[str, Any], name: str, kind: str) -> float | None:
    """The number in SI of the quantity ``name`` of the arguments; ``None`` without it."""
    return read_quantity(given[name], kind, name) if name in given else None


def _one_number(given: Mapping[str, Any], name: str) -> float | None:
    """The number ``name`` of the arguments, which has no unit; ``None`` without it."""
    return read_number(given[name], name) if name in given else None


def _one_object(given: Mapping[str, Any], name: str, *classes: type) -> Any:
    """The object of one of ``classes`` that is the argument ``name``; ``None`` without it."""
    if name not in given:
        return None
    return read(classes, given[name], name, units_required=True)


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
    too_many = _count(arguments) > MOST_VALUES
    if tool.sized is not None:
        tool.sized(arguments, too_many)
    if too_many:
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


def _formerly(command: str, key: str, kind: str | None) -> dict[str, Any]:
    """The schema of a number of the result of ``command`` under its former name, ``key``.

    What it is described as is the text of a deprecation of the library, which names
    the key to read in its place and the release that removes this one.
    """
    former = FORMER_KEYS[command][key]
    return _one(
        kind,
        message(
            key,
            f"read {former.now}, which has the same number",
            since=former.since,
            removal=former.removal,
        ),
    )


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
            "description": "Its class: of rodlift.exceptions, or RuntimeWarning.",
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
    if tool.no_result:  # with one of these statuses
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


_PUMPED: Final = ("fluid", "well", "rod_pump", "options")
"""The parts of a case that a simulation of a rod pump takes."""


def _at_an_intake_pressure(given: Mapping[str, Any]) -> dict[str, Any]:
    """The quantities of a simulation at an intake pressure, by the names of its arguments."""
    return {
        "intake_pressure": read_quantity(given["intake_pressure"], "pressure", "intake_pressure"),
        "damping_viscosity": read_quantity(
            given["damping_viscosity"], "viscosity", "damping_viscosity"
        ),
        "discharge_pressure": _one_quantity(given, "discharge_pressure", "pressure"),
        "fillage": _one_quantity(given, "fillage", "fraction"),
    }


def _rod_pump_operating_point(given: Mapping[str, Any]) -> Answer:
    case = _case(given, *_PUMPED, "inflow")
    return rod_pump_operating_point(
        case,
        damping_viscosity=read_quantity(
            given["damping_viscosity"], "viscosity", "damping_viscosity"
        ),
        pressure_below_pump=_one_quantity(given, "pressure_below_pump", "pressure_difference"),
        minimum_intake_pressure=_one_quantity(given, "minimum_intake_pressure", "pressure"),
        plunger_clearance=_one_quantity(given, "plunger_clearance", "length"),
        plunger_length=_one_quantity(given, "plunger_length", "length"),
        slippage_method=given.get("slippage_method"),
        slippage_viscosity=_one_quantity(given, "slippage_viscosity", "viscosity"),
        card_points=_how_many(given, "card_points"),
    )


def _rod_pump_simulate(given: Mapping[str, Any]) -> Answer:
    case = _case(given, *_PUMPED)
    return rod_pump_simulate(
        case, **_at_an_intake_pressure(given), card_points=_how_many(given, "card_points")
    )


def _unit_rating(given: Mapping[str, Any]) -> UnitRating | None:
    """The ratings of a unit that the arguments give: by its designation, or one by one."""
    if "unit_rating" not in given:
        return None
    value = given["unit_rating"]
    if isinstance(value, str):
        if len(value) > _LONGEST_DESIGNATION:
            raise refuse(
                "unit_rating",
                f"has {len(value)} characters, and the designation of a pumping unit, as "
                f"{_A_DESIGNATION!r}, has {_LONGEST_DESIGNATION} at most",
            )
        try:
            return parse_unit_designation(value)
        except InvalidInputError as error:
            raise refuse("unit_rating", str(error)) from None
    if not isinstance(value, Mapping):
        raise refuse(
            "unit_rating",
            f"must be the API designation of the unit as text, as {_A_DESIGNATION!r}, or an "
            f"object with its ratings, got {shown(value)}",
        )
    rating: UnitRating = read((UnitRating,), value, "unit_rating", units_required=True)
    return rating


def _rod_pump_design_checks(given: Mapping[str, Any]) -> Answer:
    case = _case(given, *_PUMPED)
    return rod_pump_design_checks(
        case,
        **_at_an_intake_pressure(given),
        unit_rating=_unit_rating(given),
        counterbalance=_one_object(given, "counterbalance", *_COUNTERBALANCES),
        counterbalance_phase=_one_quantity(given, "counterbalance_phase", "angle"),
        structural_unbalance=_one_quantity(given, "structural_unbalance", "force"),
        tensile_strength=_one_quantity(given, "tensile_strength", "stress"),
        service_factor=_one_number(given, "service_factor"),
        goodman_method=given.get("goodman_method"),
        derating=_one_number(given, "derating"),
        torque_points=_how_many(given, "torque_points"),
    )


def _card_fits(arguments: Mapping[str, Any], too_many: bool) -> None:
    """Refuse a card that has not the points of one call, in either form of a column.

    The reader of a case takes a column as a list, or as an object with the list under
    ``value``, and nothing else: a card that passes here has no more points when it is
    read. What is not a card is left for the reader to refuse. ``too_many`` says whether
    the arguments hold more values than one call takes: a column with a unit for each
    point holds three values for a point, and is told the form that holds one.
    """
    card = arguments.get("card")
    if not isinstance(card, Mapping):
        return
    fewest = _CARD_POINTS[0]
    with_a_unit_each: list[str] = []
    for name in ("position", "load"):
        column = card.get(name)
        if isinstance(column, Mapping):
            column = column.get("value")
        elif isinstance(column, list | tuple):
            with_a_unit_each.append(name)
        if not isinstance(column, list | tuple):
            continue
        if len(column) > MOST_CARD_POINTS:
            raise refuse(
                f"card.{name}",
                f"has {len(column)} points, and the card of one call has {MOST_CARD_POINTS} "
                "at most: give the card with fewer points, equally spaced in time over the "
                "cycle, or run the diagnosis from Python, where a card has more",
            )
        if len(column) < fewest:
            raise refuse(
                f"card.{name}",
                f"has {len(column)} points, and a card has {fewest} at least: one whole "
                "cycle, at points equally spaced in time",
            )
    if not (too_many and with_a_unit_each):
        return
    # With those columns as one object each, which holds a value for a point: would the
    # arguments fit? If not, the card is not what makes them too many.
    rest = {name: each for name, each in card.items() if name not in with_a_unit_each}
    as_objects = sum(len(card[name]) + 3 for name in with_a_unit_each)
    if _count({**arguments, "card": rest}) + as_objects <= MOST_VALUES:
        raise refuse(
            f"card.{with_a_unit_each[0]}",
            f"the arguments hold more than {MOST_VALUES} values, which is the most that one "
            "call takes: give each column of the card as one object with the values and "
            "their unit, as {'value': [0.0, 0.1], 'unit': 'm'}, and not a unit with each point",
        )


def _rod_pump_diagnose(given: Mapping[str, Any]) -> Answer:
    rods = _bounded_rods(_one_object(given, "rods", RodString), "rods")
    card: SurfaceCard = _one_object(given, "card", SurfaceCard)
    _in_place("rods", _check_travel, rods, 60.0 / card.strokes_per_minute, "the card")
    return rod_pump_diagnose(
        rods,
        card,
        discharge_pressure=read_quantity(
            given["discharge_pressure"], "pressure", "discharge_pressure"
        ),
        wellhead_pressure=_one_quantity(given, "wellhead_pressure", "pressure"),
        damping_factor=_one_number(given, "damping_factor"),
        damping_coefficient=_one_quantity(given, "damping_coefficient", "damping_coefficient"),
        method=given.get("method"),
        card_points=_how_many(given, "card_points"),
    )


def _pumping_unit_kinematics(given: Mapping[str, Any]) -> Answer:
    return pumping_unit_kinematics(
        _one_object(given, "pumping_unit", PumpingUnit),
        cycle_points=_how_many(given, "cycle_points"),
    )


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


def _pump_properties() -> dict[str, Any]:
    """The schema of what an answer has of one simulated pump, by its keys."""
    respaced = (
        "of the pump that was simulated: for a pump that tags, the same pump with the "
        "valve spacing that it lacks; otherwise the same number."
    )
    tagging = "null for a pump that tags."
    cards = _closed(
        {
            "surface_position": _column(
                "length", "The position of the polished rod above the bottom of its stroke."
            ),
            "surface_load": _column("force", "The load on the polished rod."),
            "pump_position": _column("length", "The position of the plunger."),
            "pump_load": _column(
                "force", "The load on the bottom rod: tension positive, with the buoyancy."
            ),
        }
    )
    return {
        "peak_polished_rod_load": _one("force", "The largest load on the polished rod."),
        "minimum_polished_rod_load": _one("force", "The smallest load on the polished rod."),
        "stroke_length": _one("length", "The stroke of the polished rod."),
        "strokes_per_minute": _one("pumping_speed", "The pumping speed."),
        "pump_stroke": _one(
            "length", f"The stroke of the plunger in the pump barrel (gross stroke). {tagging}"
        ),
        "effective_pump_stroke": _one(
            "length",
            "The part of the stroke of the plunger that takes in fluid (net stroke): its "
            "travel with the standing valve open. The rest expands the fluid left between "
            f"the valves. {tagging}",
        ),
        "pump_displacement": _one(
            "liquid_rate",
            "The volume that the stroke of the plunger sweeps in a unit of time, at the "
            f"conditions of the pump. {tagging}",
        ),
        "liquid_rate": _one(
            "liquid_rate",
            f"The stock-tank liquid rate that the pump delivers: 0 with not_pumping. {tagging}",
        ),
        "discharge_pressure": _one(
            "pressure",
            "The absolute pressure above the pump that was used: the one given, or that of "
            "the traverse down the tubing.",
        ),
        "min_valve_spacing": _one(
            "length",
            "The smallest distance between the travelling and the standing valve in the "
            "cycle. Negative for a pump that tags, by the valve spacing that it lacks.",
        ),
        "respaced_pump_stroke": _one("length", f"pump_stroke {respaced}"),
        "respaced_effective_pump_stroke": _one("length", f"effective_pump_stroke {respaced}"),
        "respaced_liquid_rate": _one("liquid_rate", f"liquid_rate {respaced}"),
        "fillage": _one(
            "fraction",
            "The part of the volume that the pump takes in, at the intake pressure, that is "
            "the fluid of the well: 1 for a pump that fills with it. The rest is gas.",
        ),
        "liquid_fraction": _one(
            "fraction",
            "The liquid part of the volume that the pump takes in, at the intake pressure.",
        ),
        "points_per_cycle": _said("How many points each card of the simulation has.", _WHOLE),
        "cards": _said(
            "The surface card and the pump card: points of the cycle evenly by their order, "
            "which is their order in time, the first just after the bottom of the stroke "
            "of the polished rod. Only with card_points.",
            cards,
        ),
    }


_PUMP_STATUSES: Final = ("ok", "pump_tagging", "not_pumping")
"""The statuses of one simulation of a rod pump."""


def _rod_pump_result() -> dict[str, Any]:
    return _closed(_pump_properties(), optional=("cards",))


def _rod_pump_point_result() -> dict[str, Any]:
    without = "null with not_converged."
    pump = _closed(
        {
            "status": _said(
                "The status of that simulation by itself.", {"enum": list(_PUMP_STATUSES)}
            ),
            **_pump_properties(),
        },
        optional=("cards",),
    )
    return _closed(
        {
            "relationship": _RELATIONSHIP,
            "rate": _one(
                "liquid_rate",
                "The stock-tank liquid rate of the well: what the reservoir supplies at "
                f"intake_pressure. {without}",
            ),
            "intake_pressure": _one(
                "pressure", f"The pump intake pressure of the point, absolute. {without}"
            ),
            "bottomhole_pressure": _one(
                "pressure",
                "The flowing bottomhole pressure, absolute: intake_pressure plus "
                f"pressure_below_pump. {without}",
            ),
            "slippage": _one(
                "liquid_rate",
                "The liquid that slips past the plunger, at the conditions of the pump: 0 "
                "without the fit of the plunger.",
            ),
            "last_intake_pressure": _one(
                "pressure",
                "The intake pressure at which the search ended: intake_pressure, or with "
                "not_converged the pressure at which the delivery of the pump jumps past "
                "the supply of the reservoir.",
            ),
            "fillage": _one(
                "fraction",
                "The fillage of the pump at the point: 1, or for a pumped-off well the "
                "one at which the pump delivers what the reservoir supplies (the status is "
                "then pumped_off, or pump_tagging if the pump filled so tags). null where "
                "none was found, which a warning says.",
            ),
            "liquid_fraction": _one(
                "fraction", "The liquid fraction of pump. null where fillage is."
            ),
            "pump": _said("The simulation of the pump at last_intake_pressure.", pump),
        }
    )


_YES_OR_NO: Final = {"type": "boolean"}


def _checks_result() -> dict[str, Any]:
    rod_string = _closed(
        {
            "tensile_strength": _one(
                "stress", "The minimum tensile strength of the rods that was used."
            ),
            "service_factor": _said("The service factor that was used.", _NUMBER),
            "derating": _said("The factor on the allowable stress that was used.", _NUMBER),
            "top_depth": _column("length", "The depth of the top of each section."),
            "max_stress": _column(
                "stress",
                "The maximum stress at the most heavily loaded point of each section, "
                "which is usually its top.",
            ),
            "min_stress": _column("stress", "The minimum stress at that point."),
            "allowable_stress": _column(
                "stress",
                "The allowable stress at that point, by the modified Goodman diagram: the "
                "limit of max_stress.",
            ),
            "loading_percent": _column(
                None, "max_stress as a percent of allowable_stress: 100 or less passes."
            ),
            "actual_service_factor": _column(
                None, "The service factor at which each section would be fully loaded."
            ),
            "in_compression": _said(
                "Whether the effective load of each section becomes negative somewhere in "
                "it: a tendency to buckle, which the Goodman diagram does not judge.",
                {"type": "array", "items": _YES_OR_NO},
            ),
            "ok": _said(
                "Whether every section is within its allowable stress and none is in compression.",
                _YES_OR_NO,
            ),
        }
    )
    cycle = _closed(
        {
            "crank_angle": _column(
                "angle",
                "The crank angle of each point, from the bottom of the stroke in the "
                "direction of rotation.",
            ),
            "rod": _column(
                "torque",
                "The torque of the polished-rod load, less the structural unbalance of the unit.",
            ),
            "counterbalance": _column(
                "torque", "The torque of the counterbalance, which opposes it."
            ),
            "net": _column("torque", "The net torque of the gear reducer: their sum."),
        }
    )
    torque = _closed(
        {
            "counterbalance": _said(
                "given, or optimum for the crank counterweights whose moment makes the "
                "two peaks of the net torque equal.",
                {"enum": ["optimum", "given"]},
            ),
            "max_moment": _one(
                "torque",
                "The maximum moment of the crank counterweights about the crankshaft: that "
                "of the optimum, or the one given. null for an air counterbalance.",
            ),
            "peak": _one("torque", "The largest net torque of the gear reducer in the cycle."),
            "minimum": _one(
                "torque",
                "The smallest net torque in the cycle: negative where the load drives the "
                "gear reducer.",
            ),
            "cyclic_load_factor": _said(
                "The root mean square of the net torque over its mean. null where the mean "
                "is not positive.",
                _NUMBER,
            ),
            "cycle": _said(
                "The torques at points of the cycle, evenly by their order, which is their "
                "order in time. Only with torque_points.",
                cycle,
            ),
        },
        optional=("cycle",),
    )
    pumping_unit = _closed(
        {
            "torque_rating": _one("torque", "The peak torque rating of the gear reducer."),
            "structure_capacity": _one(
                "force", "The largest polished-rod load that the structure is rated for."
            ),
            "max_stroke": _one("length", "The longest stroke of the unit, by its rating."),
            "torque_loading_percent": _said(
                "The largest net torque of the cycle, whatever its sign, as a percent of "
                "torque_rating. null where the answer has no torque.",
                _NUMBER,
            ),
            "structure_loading_percent": _said(
                "peak_polished_rod_load as a percent of structure_capacity.", _NUMBER
            ),
            "stroke_loading_percent": _said(
                "The stroke of the polished rod as a percent of max_stroke. Up to 105 "
                "passes: the stroke of a designation is nominal.",
                _NUMBER,
            ),
            "critical_speed": _one(
                "pumping_speed",
                "The pumping speed above which the rods no longer follow the horsehead on "
                "the downstroke, for this stroke. null where the geometry of the unit is "
                "not known.",
            ),
            "rating_speed": _one(
                "pumping_speed", "The nominal speed of the rating of the gear reducer."
            ),
            "speed_loading_percent": _said(
                "The pumping speed as a percent of the lower of the two speeds.", _NUMBER
            ),
            "ok": _said(
                "Whether no loading that has a value is above 100, and the stroke not above 105.",
                _YES_OR_NO,
            ),
        }
    )
    return _closed(
        {
            "peak_polished_rod_load": _one("force", "The largest load on the polished rod."),
            "minimum_polished_rod_load": _one("force", "The smallest load on the polished rod."),
            "stroke_length": _one("length", "The stroke of the polished rod."),
            "strokes_per_minute": _one("pumping_speed", "The pumping speed."),
            "rod_string": _said(
                "The rod string on the modified Goodman diagram: one entry for each "
                "section, from the top one down.",
                rod_string,
            ),
            "torque": _said(
                "The net torque of the gear reducer over the cycle. Only where "
                "rod_pump.motion is a pumping unit, and for an air-balanced one only with "
                "counterbalance.",
                torque,
            ),
            "pumping_unit": _said(
                "The cycle against the ratings of the unit. Only with unit_rating.",
                pumping_unit,
            ),
        },
        optional=("torque", "pumping_unit"),
    )


def _diagnosis_result() -> dict[str, Any]:
    card = _closed(
        {
            "pump_position": _column(
                "length", "The position of the plunger, upward from its lowest point."
            ),
            "pump_load": _column(
                "force", "The load on the bottom rod: tension positive, with the buoyancy."
            ),
        }
    )
    return _closed(
        {
            "plunger_travel": _one(
                "length",
                "The travel of the plunger in the cycle, relative to the ground: the "
                "stretch of the tubing is not taken from it, as it is from pump_stroke in "
                "the answer of rod_pump_simulate, the stroke in the barrel.",
            ),
            "pump_stroke": _formerly("diagnose", "pump_stroke", "length"),
            "peak_pump_load": _one("force", "The largest load on the bottom rod in the cycle."),
            "minimum_pump_load": _one("force", "The smallest load on the bottom rod in the cycle."),
            "damping_coefficient": _one(
                "damping_coefficient", "The damping coefficient that was used."
            ),
            "polished_rod_power": _one(
                "power", "The mean power of the surface card: its area over the period."
            ),
            "pump_power": _one("power", "The mean power of the pump card."),
            "points": _said("How many points the card has.", _WHOLE),
            "card": _said(
                "The pump card: points of the cycle evenly by their order, which is their "
                "order in time, the first and the last of the card among them. Only with "
                "card_points.",
                card,
            ),
        },
        optional=("card",),
    )


def _kinematics_result() -> dict[str, Any]:
    cycle = _closed(
        {
            "crank_angle": _column(
                "angle",
                "The crank angle of each point, from the bottom of the stroke in the "
                "direction of rotation: from 0 to one whole turn.",
            ),
            "api_crank_angle": _column(
                "angle", "The same angle in the convention of API Spec 11E for the geometry."
            ),
            "position": _column(
                "length", "The position of the polished rod above the bottom of its stroke."
            ),
            "velocity": _column("velocity", "The velocity of the polished rod, upward positive."),
            "torque_factor": _column(
                "length",
                "The torque factor: the torque on the crankshaft for each unit of "
                "polished-rod load. Positive on the upstroke.",
            ),
        }
    )
    return _closed(
        {
            "stroke_length": _one("length", "The stroke of the polished rod."),
            "period": _one("time", "The time of one pumping cycle."),
            "upstroke_angle": _one("angle", "The turn of the crank during the upstroke."),
            "bottom_crank_angle": _one("angle", "The API crank angle at the bottom of the stroke."),
            "top_crank_angle": _one("angle", "The API crank angle at the top of the stroke."),
            "cycle": _said("One turn of the crank. Only with cycle_points.", cycle),
        },
        optional=("cycle",),
    )


_PLACE: Final = _closed(
    {
        "where": {"description": "The function or the class of rodlift.", **_TEXT},
        "argument": {"description": "Its argument that takes the name.", **_TEXT},
        "default": {
            "description": "The method used when none is named. Not where one has to be given.",
            **_TEXT,
        },
        "in_a_case": {"description": "The same choice in the data of a case.", **_TEXT},
    },
    optional=("default", "in_a_case"),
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
            "description": (
                "The flow that a pressure-gradient correlation was developed for, or the "
                "wells that an inflow relationship is for."
            ),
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

_ABSOLUTE: Final = f"absolute, unless its unit is a gauge one ({', '.join(_GAUGE)})"
_INTAKE_PRESSURE: Final = f"The pressure at the intake of the pump: {_ABSOLUTE}."
_DISCHARGE_PRESSURE: Final = (
    f"The pressure above the pump, in the tubing: {_ABSOLUTE}. Without it, that of a "
    "pressure traverse down the tubing from the wellhead pressure."
)
_DAMPING_VISCOSITY: Final = (
    "The viscosity of the fluid around the rods, for the damping of the rod string by the fluid."
)
_FILLAGE: Final = (
    "The fillage of a pump that fills partly, as in a pumped-off well: the part of the "
    "volume that it takes in, at the intake pressure, that is the fluid of the well, above "
    "0 and up to 1. The rest is gas at that pressure. Without it, 1."
)
_CARDS_ON_REQUEST: Final = (
    "How many points of the cycle the answer has as the surface card and the pump card"
)
_FEWER_IN_THE_CYCLE: Final = ", or every point where the cycle has fewer"
_THE_ROD_PUMP: Final = (
    "rod_pump has the rod string from the surface down (rods), the tubing, the pump, and "
    "motion, the motion of the polished rod: a pumping unit by its API Spec 11E dimensions "
    "(type PumpingUnit), or a motion without a unit (types SurfaceMotion.harmonic and "
    "SurfaceMotion). The pump is at the depth of the rod string, in a vertical tubing: of "
    "well the tool reads wellhead_pressure, surface_temperature and "
    "bottomhole_temperature, which is taken at the pump, and not well.pipe. options has "
    "the numerical choices of the simulation."
)
"""What the tools that simulate a rod pump say of the parts of a case that they take."""
_GRADES: Final = ", ".join(
    f"{grade} {strength / units.PSI:,.0f} psi"
    for grade, strength in ROD_GRADE_TENSILE_STRENGTH.items()
)
"""The minimum tensile strength of each API grade of rods, as the library has them."""
_SERVICE: Final = "; ".join(
    f"Grade {grade}, "
    + ", ".join(f"{factor:g} {where.replace('_', ' ')}" for where, factor in factors.items())
    for grade, factors in SERVICE_FACTORS.items()
)
"""The service factors of the library, by the grade of the rods and by the environment."""
_RATED: Final = parse_unit_designation(_A_DESIGNATION)
_THE_DESIGNATION: Final = (
    f"a gear reducer of {_RATED.torque_rating / units.IN_LBF:,.0f} in.lbf, a structure of "
    f"{_RATED.structure_capacity / units.LBF:,.0f} lbf and a stroke of "
    f"{_RATED.max_stroke / units.INCH:.0f} in"
)
"""What that designation says, in the units of a designation."""
_UNIT_RATING: Final = (
    "The ratings of the pumping unit: its API Spec 11E designation as text, as "
    f"{_A_DESIGNATION}, of {_LONGEST_DESIGNATION} characters at most, or an object with "
    "torque_rating, structure_capacity and max_stroke. Without it, the unit is not checked "
    "against ratings."
)
_DAMPING_FACTOR: Final[float] = inspect.signature(diagnose).parameters["damping_factor"].default
"""The damping factor of a diagnosis when none is given."""


def _simulation_inputs() -> dict[str, Any]:
    return _closed(
        {
            "intake_pressure": _ONE_QUANTITY,
            "damping_viscosity": _ONE_QUANTITY,
            "discharge_pressure": _ONE_QUANTITY,
            "fillage": _of_a_kind("fraction"),
        },
        optional=("discharge_pressure", "fillage"),
    )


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
                no_result=("out_of_correlation_domain",),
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
                        fewer=", or every node where the march has fewer",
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
                name="rod_pump_operating_point",
                title="Rate and pump intake pressure of a rod-pumped well",
                description=(
                    "The stock-tank liquid rate that a sucker-rod pump (a beam pump) "
                    "produces from a well, and its pump intake pressure: the point where "
                    "the liquid that the pump delivers equals what the reservoir supplies "
                    "at the same pressure. The search simulates the pumping cycle at each "
                    "trial pressure, by the wave equation of the rod string with the pump "
                    "at its lower end, and the answer has the simulation at the point: the "
                    "peak and the minimum polished-rod load, the stroke of the plunger "
                    "(pump_stroke) and the part of it that takes in fluid "
                    "(effective_pump_stroke). It needs fluid, well, inflow, rod_pump and "
                    f"damping_viscosity. {_THE_ROD_PUMP} pressure_below_pump is the "
                    "bottomhole pressure less the intake pressure, for a pump above the "
                    "perforations. plunger_clearance and plunger_length, given together, "
                    "take the slippage past the plunger from what the pump delivers. "
                    "In the answer, status is ok at a balance of the pump and the "
                    "reservoir. With pumped_off the pump could lift more than the "
                    "reservoir supplies at the lowest intake pressure: the well produces "
                    "what the reservoir delivers there, and the pump fills partly, the rest "
                    "of what it takes in being gas (a fluid pound): fillage is the part "
                    "that is the fluid of the well, and pump the pump filled so. "
                    "With flowing the well flows through the pump, and rate is a lower "
                    "bound. With pump_tagging the plunger reaches the standing valve: the "
                    "point is that of the same pump with the valve spacing that it lacks, "
                    "which is pump.min_valve_spacing without its sign. With not_pumping no "
                    "fluid goes through the valves of the pump at any intake pressure, as "
                    "in a gas-locked pump. With not_converged no balance was found, and "
                    "rate, intake_pressure and bottomhole_pressure are null. With "
                    "out_of_correlation_domain the fluid model has no value at a pressure "
                    "of the pump, and result is null. For the checks of the rods and of "
                    "the unit at the point, give its intake_pressure, and its fillage "
                    "where that is below 1, to the tool rod_pump_design_checks. A well "
                    "that flows by itself is the tool "
                    "operating_point. card_points asks for the surface card and the pump "
                    "card."
                ),
                command="pump",
                arguments=(
                    _part("fluid"),
                    _part("well"),
                    _part("inflow"),
                    _part("rod_pump"),
                    _part("options", required=False),
                    _quantity("damping_viscosity", "viscosity", _DAMPING_VISCOSITY),
                    _quantity(
                        "pressure_below_pump",
                        "pressure_difference",
                        "The flowing bottomhole pressure less the pump intake pressure: the "
                        "pressure of the fluid between the pump and the perforations, "
                        "negative for a pump below them. Without it, 0.",
                        required=False,
                    ),
                    _quantity(
                        "minimum_intake_pressure",
                        "pressure",
                        f"The lowest pump intake pressure that the search considers: {_ABSOLUTE}. "
                        "Without it, one standard atmosphere.",
                        required=False,
                    ),
                    _quantity(
                        "plunger_clearance",
                        "length",
                        "The diametral clearance between the plunger and the barrel of the "
                        "pump, for the slippage past the plunger. With plunger_length.",
                        required=False,
                    ),
                    _quantity(
                        "plunger_length",
                        "length",
                        "The length of the plunger. With plunger_clearance.",
                        required=False,
                    ),
                    _method(
                        "slippage_method",
                        "plunger_slippage",
                        "The method of the slippage past the plunger. Only with "
                        "plunger_clearance and plunger_length.",
                        where=_ROD_PUMP_POINT,
                    ),
                    _quantity(
                        "slippage_viscosity",
                        "viscosity",
                        "The viscosity of the liquid that slips, at the pump. Without it, "
                        "damping_viscosity. Only with plunger_clearance and plunger_length.",
                        required=False,
                    ),
                    _points("card_points", _CARDS_ON_REQUEST, "cards", fewer=_FEWER_IN_THE_CYCLE),
                ),
                run=_rod_pump_operating_point,
                statuses=(
                    "ok",
                    "pumped_off",
                    "flowing",
                    "pump_tagging",
                    "not_pumping",
                    "not_converged",
                    "out_of_correlation_domain",
                ),
                kinds=_ordered(
                    "pressure",
                    "pressure_difference",
                    "length",
                    "liquid_rate",
                    "viscosity",
                    "force",
                    "pumping_speed",
                    "fraction",
                ),
                inputs=lambda: _closed(
                    {
                        "damping_viscosity": _ONE_QUANTITY,
                        "pressure_below_pump": _ONE_QUANTITY,
                        "minimum_intake_pressure": _ONE_QUANTITY,
                        "plunger_clearance": _ONE_QUANTITY,
                        "plunger_length": _ONE_QUANTITY,
                        "slippage_viscosity": _ONE_QUANTITY,
                    },
                    optional=(
                        "pressure_below_pump",
                        "minimum_intake_pressure",
                        "plunger_clearance",
                        "plunger_length",
                        "slippage_viscosity",
                    ),
                ),
                result=_rod_pump_point_result,
                result_description=(
                    "The rate and the pump intake pressure of the well, and the simulation "
                    "of the pump there. null with out_of_correlation_domain."
                ),
                no_result=("out_of_correlation_domain",),
            ),
            Tool(
                name="rod_pump_simulate",
                title="A rod pump at a known intake pressure: loads, strokes and rate",
                description=(
                    "One pumping cycle of a sucker-rod pump at a pump intake pressure that "
                    "is known, by the wave equation of the rod string with the pump at its "
                    "lower end: the peak and the minimum polished-rod load, the stroke of "
                    "the plunger in the barrel (pump_stroke), the part of it that takes in "
                    "fluid (effective_pump_stroke), the displacement of the pump and the "
                    "stock-tank liquid rate that it delivers. Use it where the intake "
                    "pressure is known, as from a fluid level; where it is not, the tool "
                    "rod_pump_operating_point finds the one at which the pump balances the "
                    "inflow of the well. It needs fluid, well, rod_pump, intake_pressure "
                    f"and damping_viscosity. {_THE_ROD_PUMP} Without discharge_pressure, "
                    "the pressure above the pump is that of a pressure traverse down the "
                    "tubing from the wellhead pressure, with the correlation "
                    "options.tubing_correlation. With fillage the pump fills partly, the "
                    "rest of what it takes in being gas, and its travelling valve opens "
                    "late in the downstroke (a fluid pound). "
                    "In the answer, status is ok for a normal cycle. With pump_tagging the "
                    "plunger reaches the standing valve: pump_stroke, "
                    "effective_pump_stroke, pump_displacement and liquid_rate are null, "
                    "min_valve_spacing is negative by the valve spacing that the pump "
                    "lacks, and the numbers whose names start with respaced are those of "
                    "the same pump with that spacing. With not_pumping no fluid goes "
                    "through the valves, and liquid_rate is 0: a warning says why. With "
                    "out_of_correlation_domain the fluid model has no value at a pressure "
                    "of the pump, and result is null. card_points asks for the surface "
                    "card and the pump card."
                ),
                command="simulate",
                arguments=(
                    _part("fluid"),
                    _part("well"),
                    _part("rod_pump"),
                    _part("options", required=False),
                    _quantity("intake_pressure", "pressure", _INTAKE_PRESSURE),
                    _quantity("damping_viscosity", "viscosity", _DAMPING_VISCOSITY),
                    _quantity(
                        "discharge_pressure", "pressure", _DISCHARGE_PRESSURE, required=False
                    ),
                    _quantity("fillage", "fraction", _FILLAGE, required=False),
                    _points("card_points", _CARDS_ON_REQUEST, "cards", fewer=_FEWER_IN_THE_CYCLE),
                ),
                run=_rod_pump_simulate,
                statuses=(*_PUMP_STATUSES, "out_of_correlation_domain"),
                kinds=_ordered(
                    "pressure",
                    "length",
                    "liquid_rate",
                    "viscosity",
                    "force",
                    "pumping_speed",
                    "fraction",
                ),
                inputs=_simulation_inputs,
                result=_rod_pump_result,
                result_description=(
                    "The loads, the strokes and the rate of the pump in the cycle. null with "
                    "out_of_correlation_domain."
                ),
                no_result=("out_of_correlation_domain",),
            ),
            Tool(
                name="rod_pump_design_checks",
                title="Rods, gearbox torque and unit ratings of a rod-pump design",
                description=(
                    "The checks of a sucker-rod pumping design for one simulated cycle: "
                    "whether the rods, the gear reducer and the structure of the pumping "
                    "unit carry it. It needs fluid, well, rod_pump, intake_pressure and "
                    "damping_viscosity, which are those of the tool rod_pump_simulate: the "
                    "pump is simulated in the same way at intake_pressure. For the checks "
                    "at the operating point of a well, give the intake_pressure that "
                    "rod_pump_operating_point returned, and its fillage where that is "
                    "below 1. "
                    "rod_string has the stresses of each section of the rod string on the "
                    "modified Goodman diagram, from the top section down: loading_percent "
                    "is the maximum stress as a percent of the allowable one, and "
                    "in_compression says whether the section tends to buckle. "
                    "tensile_strength is the minimum tensile strength of the rods, and "
                    "service_factor lowers the allowable stress in a corrosive well. "
                    "torque has the net torque of the gear reducer over the cycle, where "
                    "rod_pump.motion is a pumping unit: with counterbalance, or without it "
                    "with the crank counterweights whose moment makes the peaks of the "
                    "upstroke and of the downstroke equal, which max_moment gives. An "
                    "air-balanced unit has its torque with counterbalance alone. "
                    "pumping_unit, with unit_rating, has the torque, the peak polished-rod "
                    "load, the stroke and the pumping speed as percents of the ratings of "
                    "the unit. unit_rating is the API Spec 11E designation of the unit as "
                    f"text, as {_A_DESIGNATION} ({_THE_DESIGNATION}), or the three "
                    "ratings. A loading of 100 or less passes, and a stroke up to 105, "
                    "since the stroke of a designation is nominal; each ok says whether its "
                    "checks pass. In the answer, status is that of the simulation: ok for "
                    "a normal cycle. With pump_tagging or not_pumping the checks are of "
                    "the cycle that was simulated, which is not a normal one. With "
                    "out_of_correlation_domain the fluid model has no value at a pressure "
                    "of the pump, and result is null. torque_points asks for the torque "
                    "over the cycle."
                ),
                command="checks",
                arguments=(
                    _part("fluid"),
                    _part("well"),
                    _part("rod_pump"),
                    _part("options", required=False),
                    _quantity("intake_pressure", "pressure", _INTAKE_PRESSURE),
                    _quantity("damping_viscosity", "viscosity", _DAMPING_VISCOSITY),
                    _quantity(
                        "discharge_pressure", "pressure", _DISCHARGE_PRESSURE, required=False
                    ),
                    _quantity("fillage", "fraction", _FILLAGE, required=False),
                    Argument(
                        "unit_rating",
                        _UNIT_RATING,
                        lambda builder: {
                            "description": _UNIT_RATING,
                            "anyOf": [dict(_TEXT), builder.one_of((UnitRating,))],
                        },
                        required=False,
                    ),
                    _object(
                        "counterbalance",
                        "The counterbalance of the unit: crank counterweights by their "
                        "maximum moment (type CrankCounterbalance), or the air cylinder of "
                        "an air-balanced unit (type AirCounterbalance). Without it, the "
                        "crank counterweights whose moment makes the two peaks of the net "
                        "torque equal.",
                        *_COUNTERBALANCES,
                        required=False,
                    ),
                    _quantity(
                        "counterbalance_phase",
                        "angle",
                        "The phase angle of those crank counterweights: 0 for a "
                        "conventional unit, positive for a Class III unit. Without it, 0. "
                        "Not with counterbalance, which has its own.",
                        required=False,
                    ),
                    _quantity(
                        "structural_unbalance",
                        "force",
                        "The structural unbalance of the unit, positive downward, with the "
                        "sign that its maker gives. Without it, 0. Not for an air-balanced "
                        "unit.",
                        required=False,
                    ),
                    _quantity(
                        "tensile_strength",
                        "stress",
                        "The minimum tensile strength of the rods, one value for the "
                        f"string. API grades: {_GRADES}. Without it, that of Grade D.",
                        required=False,
                    ),
                    _number(
                        "service_factor",
                        "The service factor of the rods, which lowers the allowable stress "
                        f"in a corrosive well. Generally accepted values: {_SERVICE}. "
                        "Without it, 1.",
                    ),
                    _method(
                        "method",
                        "allowable_rod_stress",
                        "The line of the allowable stress on the modified Goodman diagram: "
                        "the tool methods lists them (kind allowable_rod_stress).",
                        where=_ROD_LOADING,
                        name="goodman_method",
                    ),
                    _number(
                        "derating",
                        "A factor on the allowable stress, above 0 and up to 1, as for "
                        "slimhole couplings: one value for the string. Without it, 1.",
                    ),
                    _points(
                        "torque_points",
                        "How many points of the cycle the answer has as the torque over the cycle",
                        "torque over the cycle",
                        fewer=_FEWER_IN_THE_CYCLE,
                    ),
                ),
                run=_rod_pump_design_checks,
                statuses=(*_PUMP_STATUSES, "out_of_correlation_domain"),
                kinds=_ordered(
                    "pressure",
                    "length",
                    "viscosity",
                    "force",
                    "torque",
                    "stress",
                    "pumping_speed",
                    "angle",
                    "fraction",
                ),
                inputs=lambda: _closed(
                    {
                        **_simulation_inputs()["properties"],
                        "counterbalance_phase": _ONE_QUANTITY,
                        "structural_unbalance": _ONE_QUANTITY,
                        "tensile_strength": _ONE_QUANTITY,
                        "service_factor": {"type": "number"},
                        "derating": {"type": "number"},
                    },
                    optional=(
                        "discharge_pressure",
                        "fillage",
                        "counterbalance_phase",
                        "structural_unbalance",
                        "tensile_strength",
                        "service_factor",
                        "derating",
                    ),
                ),
                result=_checks_result,
                result_description=(
                    "The loads of the cycle, and the checks of the rod string, of the "
                    "gearbox torque and of the ratings of the unit. null with "
                    "out_of_correlation_domain."
                ),
                no_result=("out_of_correlation_domain",),
            ),
            Tool(
                name="rod_pump_diagnose",
                title="Pump card from a measured surface card",
                description=(
                    "The pump card that a measured surface card (a dynamometer card) "
                    "gives: the load on the bottom rod against the position of the "
                    "plunger, by the wave equation of the rod string solved from the "
                    "surface down. Use it for a card that was measured on a well; the "
                    "tool rod_pump_simulate computes the cards of a pump that is "
                    "described. It needs rods, card and discharge_pressure. rods is the "
                    "rod string from the surface down, as rod_pump.rods in the other "
                    "tools. card has position and load, those of the polished rod at "
                    "points equally spaced in time over one whole cycle, the point after "
                    "the last being the first, and strokes_per_minute. A column is a list "
                    "of values each with its unit, or one object with the values and "
                    'their unit, as {"value": [0, 0.1], "unit": "m"}. A card has from '
                    f"{_CARD_POINTS[0]} to {MOST_CARD_POINTS:,} points. discharge_pressure "
                    "is the pressure in "
                    "the tubing at the pump, as rod_pump_simulate gives it. In the answer, "
                    "plunger_travel is the travel of the plunger relative to the ground, "
                    "which with tubing that is not anchored is longer than the stroke in "
                    "the barrel by the stretch of the tubing (pump_stroke is the former "
                    "name of the same number); peak_pump_load and "
                    "minimum_pump_load are the largest and the smallest load on the bottom "
                    "rod, whose difference is the fluid load on the plunger; and "
                    "polished_rod_power and pump_power are the mean powers of the two "
                    "cards. A card that is not one whole cycle gives a warning. "
                    "card_points asks for the pump card."
                ),
                command="diagnose",
                arguments=(
                    _object(
                        "rods",
                        "The rod string of the well, from the surface down to the pump. It "
                        f"has {MOST_SECTIONS} sections at most.",
                        RodString,
                    ),
                    _card(
                        "card",
                        "The measured surface card: the position and the load of the "
                        "polished rod at points equally spaced in time over one cycle, and "
                        f"the pumping speed. It has {MOST_CARD_POINTS:,} points at most.",
                    ),
                    _quantity(
                        "discharge_pressure",
                        "pressure",
                        f"The pressure in the tubing at the pump: {_ABSOLUTE}.",
                    ),
                    _quantity(
                        "wellhead_pressure",
                        "pressure",
                        f"The tubing-head pressure: {_ABSOLUTE}. Without it, one standard "
                        "atmosphere.",
                        required=False,
                    ),
                    _number(
                        "damping_factor",
                        "Gibbs' dimensionless damping factor of the rod string. Without "
                        f"it, {_DAMPING_FACTOR:g}. Not with damping_coefficient.",
                    ),
                    _quantity(
                        "damping_coefficient",
                        "damping_coefficient",
                        "The damping coefficient of the rod string, in place of damping_factor.",
                        required=False,
                    ),
                    _method(
                        "method",
                        "pump_card",
                        "How the wave equation is solved: by finite differences, or by a "
                        "Fourier series.",
                        where=_DIAGNOSIS,
                    ),
                    _points(
                        "card_points",
                        "How many points of the cycle the answer has as the pump card",
                        "card",
                        fewer=", or every point where the card has fewer",
                    ),
                ),
                run=_rod_pump_diagnose,
                statuses=("ok",),
                kinds=_ordered("pressure", "length", "force", "damping_coefficient", "power"),
                inputs=lambda: _closed(
                    {
                        "discharge_pressure": _ONE_QUANTITY,
                        "wellhead_pressure": _ONE_QUANTITY,
                        "damping_factor": {"type": "number"},
                        "damping_coefficient": _ONE_QUANTITY,
                    },
                    optional=("wellhead_pressure", "damping_factor", "damping_coefficient"),
                ),
                result=_diagnosis_result,
                result_description=(
                    "The travel of the plunger, the loads on the bottom rod and the powers "
                    "of the two cards."
                ),
                sized=_card_fits,
            ),
            Tool(
                name="pumping_unit_kinematics",
                title="Stroke, position, velocity and torque factor of a pumping unit",
                description=(
                    "The motion that a beam pumping unit gives the polished rod, from its "
                    "geometry and its API Spec 11E dimensions (a, c, p, r, k and i) at a "
                    "constant crank speed: the length of the stroke, the time of one "
                    "cycle, the turn of the crank during the upstroke, and the API crank "
                    "angles at the bottom and at the top of the stroke. It needs "
                    "pumping_unit, whose geometry is class_i for a conventional unit, "
                    "class_iii for a front-mounted unit with crank counterweights, or "
                    "air_balanced. cycle_points asks for one "
                    "turn of the crank: the position of the polished rod above the bottom "
                    "of its stroke, its velocity and the torque factor, which is the "
                    "torque on the crankshaft for each unit of polished-rod load, at crank "
                    "angles equally spaced from the bottom of the stroke and back to it, "
                    "with the same angles in the convention of API Spec 11E. Use it for "
                    "the stroke that the dimensions of a unit give, and to compare a unit "
                    "with the table of its maker."
                ),
                command="unit",
                arguments=(
                    _object(
                        "pumping_unit",
                        "The pumping unit: its geometry, its API Spec 11E dimensions and "
                        "its pumping speed.",
                        PumpingUnit,
                    ),
                    _points(
                        "cycle_points",
                        "How many crank angles the answer has as one turn of the crank",
                        "cycle",
                    ),
                ),
                run=_pumping_unit_kinematics,
                statuses=("ok",),
                kinds=_ordered("length", "time", "angle", "velocity"),
                inputs=lambda: _closed({}),
                result=_kinematics_result,
                result_description=(
                    "The stroke of the unit, the time of its cycle and the crank angles of "
                    "its stroke."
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
        the reading of the arguments and of the calculation, its arithmetic included.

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
    met: list[Diagnostic] = []
    with arithmetic(met), collect() as said:
        answer = tool.run(given)
    answer = dataclasses.replace(answer, warnings=distinct([*said, *answer.warnings, *met]))
    asked = {name: as_given(given.get(name)) for name in answer.inputs}
    return answer.written(
        written_in, given={name: each for name, each in asked.items() if each is not None}
    )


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
