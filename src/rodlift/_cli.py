"""The command-line program ``rodlift`` (the program is public, this module is not).

``pip install rodlift`` gives the command ``rodlift``, and ``python -m rodlift`` runs the
same program: :func:`main`, a function that takes the arguments and returns the exit
status. Its commands, their options, the JSON that they write and their exit statuses
follow the rules of the public API, and ``tests/cli.json`` holds them.

Every command follows the same rules:

- **A calculation and nothing else.** A command reads its case and writes its result.
  It writes no file that an option does not name, asks nothing and fetches nothing.
- **Two forms of every result.** A short table for a person, or with ``--json`` one JSON
  object on one line of the standard output: what ``Answer.written`` of
  ``rodlift._calculations`` gives, which a tool of a server for AI assistants is to
  return too.
- **Units in and out.** A quantity of an option carries its unit (``--pressure
  "150 bar"``). A result is written in SI or in oilfield units, or with the unit that
  ``--units`` names for a kind of quantity, each value with its unit.
- **Small.** A command writes what an engineer would quote of a result. A profile, a
  curve, the cards of a rod pump or the points of a cycle come where an option asks for
  them: in the result, with as many points as the option says, or in the CSV file that
  another option names, in the place of the result. The one long input, a measured card,
  is read from a CSV file up to the most points that a card has.
- **Warnings are part of the result.** With the table they go to the standard error,
  one line each; in the JSON they are a list of the object. What is reported while the
  case is read is among them, and so is a warning of Python that is not of rodlift.
- **The exit status says what happened.** :data:`OK`: the status of the result is
  ``"ok"``. :data:`NOT_OK`: the calculation ran and its status is another one; the
  result is still written. :data:`REFUSED`: the input was refused, on the command line,
  in the file or by the library, and one line on the standard error says why (after
  the usage of the command, where the command line is what was refused).
  :data:`FAILED`: the program failed for a reason that is not the input: the result
  could not be written, or rodlift has a defect.
- **No traceback** unless ``--traceback`` asks for it.

``rodlift mcp`` is no calculation: it starts the server for AI assistants of
:mod:`rodlift.mcp`, the command ``rodlift-mcp``, which speaks on the standard input and
output and follows the rules of its own guide. Where the SDK of the Model Context
Protocol is not installed, it says how to install it.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import dataclasses
import inspect
import io
import json
import math
import os
import re
import sys
import traceback
import warnings
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from types import MappingProxyType
from typing import Any, Final, NamedTuple, NoReturn, TextIO

import numpy as np

from rodlift import __version__, units
from rodlift._calculations import (
    FORMER_KEYS,
    Answer,
    Units,
    case_check,
    case_schema,
    convert,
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
from rodlift._data import Given, bounded, listed, short
from rodlift._report import collect, distinct
from rodlift._typing import FloatArray
from rodlift.case import _CARD_POINTS, Case, SurfaceCard, load, loads
from rodlift.exceptions import Diagnostic, InvalidInputError
from rodlift.rodpump import (
    ROD_GRADE_TENSILE_STRENGTH,
    SERVICE_FACTORS,
    AirCounterbalance,
    CrankCounterbalance,
    PumpingUnit,
    diagnose,
)

__all__ = [
    "EXIT_STATUSES",
    "FAILED",
    "GUIDE",
    "NOT_OK",
    "OK",
    "REFUSED",
    "main",
    "parser",
    "reference",
]

OK: Final = 0
"""Exit status: the result is written and its status is ``"ok"``."""
NOT_OK: Final = 1
"""Exit status: the calculation ran, and the status of its result is not ``"ok"``."""
REFUSED: Final = 2
"""Exit status: the input was refused, on the command line, in the file or by the library."""
FAILED: Final = 3
"""Exit status: the result could not be written, or rodlift has a defect."""
EXIT_STATUSES: Final[Mapping[int, str]] = MappingProxyType(
    {
        OK: "The result is written, and its status is ok.",
        NOT_OK: (
            "The calculation ran, and the status of its result is another one. "
            "The result is still written."
        ),
        REFUSED: (
            "The input was refused: the command line, a file that it names (a case that "
            "cannot be read, an output that cannot be written), or a value that the library "
            "does not take. One line of the standard error says why, after the usage of the "
            "command where the command line is what was refused."
        ),
        FAILED: (
            "The standard output could not be written to, or rodlift has a defect. One line "
            "of the standard error says which, and that of a defect asks for a report."
        ),
    }
)
"""What each exit status means: the words of the reference page, held by ``tests/cli.json``."""

GUIDE: Final = "https://rodlift.andrefellipelabs.com/latest/cli/"
"""The page of the documentation that the help of the program names."""
_SERVER_GUIDE: Final = "https://rodlift.andrefellipelabs.com/latest/mcp/"
"""The guide of the server for AI assistants, which the help of ``rodlift mcp`` names."""
_ISSUES: Final = "https://github.com/andrefellipe/rodlift/issues"
_STDIN: Final = "-"
_FIGURES: Final = 6
"""Significant figures of a number in a table. The JSON has every figure."""
_CONVERTED_FIGURES: Final = 10
"""Significant figures of ``rodlift convert``, whose table is one number."""
_MOST_POINTS: Final = 10_000
"""The most points that an option asks of a profile or of a curve.

More than a figure shows, and a number that is read before anything is computed: a
command does not take the memory of a billion points to write them, or to fail.
"""
_EVERY_NODE: Final = sys.maxsize
"""How many points a part has where it goes to a file whole: every node of a march, every
point of the cycle of a simulation."""
_ENDS: Final = ("inlet", "outlet")
_TRAVERSE: Final = "rodlift.traverse.pressure_traverse"
_OUTFLOW: Final = "rodlift.nodal.tubing_outflow"
_ROD_PUMP_POINT: Final = "rodlift.nodal.rod_pump_operating_point"
_ROD_LOADING: Final = "rodlift.rodpump.rod_string_loading"
_DIAGNOSIS: Final = "rodlift.rodpump.diagnose"
_APART: Final[Mapping[tuple[str, str], str]] = MappingProxyType(
    {
        ("traverse", "profile_csv"): "the profile is written to",
        ("temperature", "profile_csv"): "the profile is written to",
        ("inflow", "curve_csv"): "the curve is written to",
        ("nodal", "curves_csv"): "the curves are written to",
        ("pump", "card_csv"): "the cards are written to",
        ("simulate", "card_csv"): "the cards are written to",
        ("checks", "torque_csv"): "the torque over the cycle is written to",
        ("diagnose", "card_csv"): "the pump card is written to",
        ("unit", "cycle_csv"): "the cycle is written to",
    }
)
"""What a table says of the file that a part of the result went to, by the command and the
option that named the file."""
_AIR: Final = ("area_factor", "unbalance_pressure", "bottom_pressure", "top_pressure")
"""The fields of an air counterbalance, each the option ``--air-`` and its name."""
_OF_THE_SURFACE: Final = "surface_"
"""What the names of the columns of a surface card begin with, in a file of the cards."""


# --------------------------------------------------------------------------- #
# Arguments
# --------------------------------------------------------------------------- #
_NOT_A_QUANTITY: Final = (
    "a quantity must be a number followed by its unit, as in '150 psi', and not too large "
    "to be a number in the unit of the library, got {}"
)


class _Read(NamedTuple):
    """An option that is a quantity, as its reader leaves it: in SI, and as it was given."""

    in_si: float
    given: Given


class _Quantity(argparse.Action):
    """Keep a quantity in SI under the name of its option, and in ``given`` as it was given."""

    def __call__(
        self, parser: Any, namespace: argparse.Namespace, values: Any, option_string: Any = None
    ) -> None:
        setattr(namespace, self.dest, values.in_si)
        namespace.given = {**getattr(namespace, "given", {}), self.dest: values.given}


def _quantity(kind: str) -> dict[str, Any]:
    """What an option is that is a quantity of ``kind``, with its unit, for :meth:`_Parser.take`."""

    def read(text: str) -> _Read:
        try:
            with np.errstate(over="ignore", invalid="ignore"):  # refused below
                value = units.parse_quantity(text, kind=kind)
        except InvalidInputError as error:
            raise argparse.ArgumentTypeError(_line(str(error))) from None
        if not math.isfinite(value):
            raise argparse.ArgumentTypeError(_NOT_A_QUANTITY.format(short(text)))
        return _Read(value, Given(*_number_and_unit(text)))

    return {"action": _Quantity, "type": read, "metavar": "QUANTITY"}


def _fraction() -> dict[str, Any]:
    """What an option is that is a fraction: its number alone, as 0.5, or with a unit, as '50 %'."""
    with_its_unit = _quantity("fraction")

    def read(text: str) -> _Read:
        try:
            value = float(text)
        except ValueError:
            if units._QUANTITY.fullmatch(text) is not None:  # a number with a unit
                found: _Read = with_its_unit["type"](text)
                return found
            value = math.nan
        if not math.isfinite(value):
            msg = (
                "must be a finite number, as 0.5, or one with its unit, as '50 %', got "
                f"{short(text)}"
            )
            raise argparse.ArgumentTypeError(msg)
        return _Read(value, Given(value, units.UNITS_BY_KIND["fraction"][0]))

    return {**with_its_unit, "type": read, "metavar": "FRACTION"}


def _number_and_unit(text: str) -> tuple[float, str]:
    """A number and the name of its unit, of any kind: the quantity of ``rodlift convert``."""
    match = units._QUANTITY.fullmatch(text)  # the reading of units.parse_quantity
    value = float(match.group(1)) if match else math.nan
    if match is None or not math.isfinite(value):
        raise argparse.ArgumentTypeError(_NOT_A_QUANTITY.format(short(text)))
    return value, match.group(2)


def _units(text: str) -> Units:
    try:
        return Units.parse(text)
    except InvalidInputError as error:
        raise argparse.ArgumentTypeError(_line(str(error))) from None


def _a_number(text: str) -> float:
    """A number without a unit, as a factor, which must be finite."""
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not math.isfinite(value):
        msg = f"must be a finite number, as 0.9, got {short(text)}"
        raise argparse.ArgumentTypeError(msg)
    return value


_A_COUNT: Final = re.compile("[0-9]+")


def _points(text: str) -> int:
    """How many points a profile or a curve has: the reader of the option that asks for one."""
    try:
        count = int(text) if _A_COUNT.fullmatch(text) else 0
    except ValueError:  # of more digits than Python reads as one number
        count = _MOST_POINTS + 1
    if not 2 <= count <= _MOST_POINTS:
        msg = f"must be a whole number from 2 to {_MOST_POINTS}, got {short(text)}"
        raise argparse.ArgumentTypeError(msg)
    return count


def _case(path: str) -> Case:
    """The case of a file, or of the JSON on the standard input for ``-``."""
    if path != _STDIN:
        return load(path)
    if sys.stdin is None:
        msg = "the standard input is closed, and - reads the case from it"
        raise InvalidInputError(msg)
    # The bytes and not the text: the text of a case is UTF-8, whatever encoding the
    # system gives to the standard input.
    stream = getattr(sys.stdin, "buffer", None)
    try:
        text = sys.stdin.read() if stream is None else stream.read().decode("utf-8")
        return loads(text, "json")
    except UnicodeDecodeError:
        msg = "the standard input: the text of a case is UTF-8, and this is not"
        raise InvalidInputError(msg) from None
    except InvalidInputError as error:
        msg = f"the standard input: {error}"
        raise InvalidInputError(msg) from None


_A_COLUMN: Final = re.compile(r"(?P<name>[^()]*?)\s*\((?P<unit>[^()]*)\)")
"""The name of a column of a CSV file with its unit between parentheses: ``position (m)``."""
_THE_FORM: Final = "as position (m),load (N)"
"""How the first line of the file of a card is written, for a message."""
_LONGEST_LINE: Final = 4_096
"""The most characters that a line of the file of a card has: a few numbers, or names."""


def _measured(path: str, strokes_per_minute: float) -> SurfaceCard:
    """The measured card of a CSV file, with the pumping speed at which it was measured.

    The first line names the columns, each with its unit between parentheses, as the CSV
    files of the program have them. The card is in the columns ``position`` and ``load``
    or, in a file without them, ``surface_position`` and ``surface_load``: those of the
    surface card in the file of the cards of ``rodlift simulate``, which is a card too.
    Other columns are left aside, and so is a line without a value. Each other line is
    one point, with its values between commas and a point as the decimal mark.

    The file is read up to one point more than a card has at most, and as many lines
    without a value, each line up to one character more than a line of a card has: a file
    of any size is refused without being read whole.
    """
    if path == _STDIN:
        msg = (
            "CARD takes the name of a file, and - is not one: the standard input can have the case"
        )
        raise InvalidInputError(msg)
    name = Path(path).name
    fewest, most = _CARD_POINTS
    try:
        with Path(path).open(encoding="utf-8-sig", newline="") as file:
            lines = csv.reader(_lines_of(file))
            first = next(lines, [])
            (at_position, position_unit), (at_load, load_unit) = _card_columns(first)
            points: list[tuple[float, float]] = []
            without_a_value = 0
            for row in lines:
                if not any(field.strip() for field in row):
                    without_a_value += 1
                    if without_a_value > most:
                        msg = (
                            f"the file has more than {most:,} lines without a value, and a "
                            f"card has one line for each of its points, {most:,} at most"
                        )
                        raise InvalidInputError(msg)
                    continue
                if len(points) == most:
                    msg = (
                        f"the card has more than {most:,} points, the most that a card has: "
                        "give one cycle at fewer points, equally spaced in time"
                    )
                    raise InvalidInputError(msg)
                where = f"line {lines.line_num}"
                if len(row) != len(first):
                    msg = (
                        f"{where} has {len(row)} value{'s' if len(row) > 1 else ''}, and the "
                        f"first line names {len(first)} columns: commas separate the values, "
                        "and a point is the decimal mark"
                    )
                    raise InvalidInputError(msg)
                points.append(
                    (
                        _card_value(row[at_position], "position", where),
                        _card_value(row[at_load], "load", where),
                    )
                )
    except UnicodeDecodeError:
        msg = f"{name}: the text of a card is UTF-8, and this file is not"
        raise InvalidInputError(msg) from None
    except (csv.Error, InvalidInputError) as error:  # csv: a value longer than it reads
        msg = f"{name}: {error}"
        raise InvalidInputError(msg) from None
    if len(points) < fewest:
        msg = (
            f"{name}: the card has {len(points)} point{'s' if len(points) != 1 else ''}, and a "
            f"card has {fewest} at least: one whole cycle, at points equally spaced in time"
        )
        raise InvalidInputError(msg)
    card: FloatArray = np.array(points)
    return SurfaceCard(
        position=tuple(units.to_si(card[:, 0], position_unit, kind="length").tolist()),
        load=tuple(units.to_si(card[:, 1], load_unit, kind="force").tolist()),
        strokes_per_minute=strokes_per_minute,
    )


def _lines_of(file: TextIO) -> Iterator[str]:
    """The lines of a text, each refused where it is longer than a line of a card can be."""
    number = 0
    while line := file.readline(_LONGEST_LINE + 1):
        number += 1
        if len(line.rstrip("\r\n")) > _LONGEST_LINE:
            msg = (
                f"line {number} is longer than {_LONGEST_LINE:,} characters, which no line of "
                "a card is"
            )
            raise InvalidInputError(msg)
        yield line


def _card_columns(first: list[str]) -> tuple[tuple[int, str], tuple[int, str]]:
    """The place of the position and of the load in the first line of a card, and their units."""
    if not any(text.strip() for text in first):
        msg = f"the first line is empty: it names the columns, {_THE_FORM}"
        raise InvalidInputError(msg)
    places: dict[str, list[int]] = {}
    unit_at: dict[int, str] = {}
    for place, text in enumerate(first):
        named = _A_COLUMN.fullmatch(text.strip())
        places.setdefault(named["name"] if named else text.strip(), []).append(place)
        if named:
            unit_at[place] = named["unit"].strip()
    pair = next(
        (
            (prefix + "position", prefix + "load")
            for prefix in ("", _OF_THE_SURFACE)
            if f"{prefix}position" in places and f"{prefix}load" in places
        ),
        None,
    )
    if pair is None:
        lacking = " and ".join(
            f"no column {name}" for name in ("position", "load") if name not in places
        )
        msg = (
            f"the first line names {lacking}: a card has them, each with its unit, "
            f"{_THE_FORM}, and this line has " + listed([repr(text.strip()) for text in first])
        )
        raise InvalidInputError(msg)
    found: list[tuple[int, str]] = []
    for column, kind in zip(pair, ("length", "force"), strict=True):
        if len(places[column]) > 1:
            msg = f"the first line names the column {column} {len(places[column])} times"
            raise InvalidInputError(msg)
        unit = unit_at.get(places[column][0], "")
        if not unit:
            msg = f"the column {column} has no unit: the first line has it, {_THE_FORM}"
            raise InvalidInputError(msg)
        try:
            units.to_si(0.0, unit, kind=kind)
        except InvalidInputError as error:
            msg = f"the column {column}: {error}"
            raise InvalidInputError(msg) from None
        found.append((places[column][0], unit))
    return found[0], found[1]


def _card_value(text: str, field: str, where: str) -> float:
    """One number of a column of a card, which must have a finite value."""
    shown = text.strip()
    if not shown:
        msg = f"{where}: the {field} has no value"
        raise InvalidInputError(msg)
    try:
        value = float(shown)
    except ValueError:
        value = math.nan
    if not math.isfinite(value):
        msg = f"{where}: the {field} must be a finite number, got {short(shown)}"
        raise InvalidInputError(msg)
    return value


# --------------------------------------------------------------------------- #
# The commands: what each one computes
# --------------------------------------------------------------------------- #
def _fluid(arguments: argparse.Namespace) -> Answer:
    return fluid_properties(
        _case(arguments.case), pressure=arguments.pressure, temperature=arguments.temperature
    )


def _one_file(path: str, read: str) -> bool:
    """Whether ``path`` names the file ``read``, which a command reads and a CSV would replace.

    By the name of that file, or by any other name of the same file. For ``-``, the
    standard input, by a name of what the standard input is: a file, or a pipe that the
    program would write into and never read. Windows gives a pipe, and its null device,
    no number of their own, and they are compared with nothing.
    """
    with contextlib.suppress(OSError, ValueError, AttributeError):  # no file, or no name
        if read != _STDIN:
            return os.path.samefile(path, read)
        given = os.fstat(sys.stdin.fileno())
        return bool(given.st_ino) and os.path.samestat(given, os.stat(path))
    return False


def _file_for(arguments: argparse.Namespace, part: str, *, counted_by: str | None = None) -> bool:
    """Whether the option ``--PART-csv`` names a CSV file for a part of the result.

    The name is checked before anything is computed: it is not ``-``, nor a file that
    the command reads, its case or its card. ``counted_by`` is the option that says how
    many points the part has, where nothing else does.
    """
    option = f"--{part}-csv"
    path = getattr(arguments, f"{part}_csv")
    if path is None:
        return False
    if path == _STDIN:  # which would be a file of that name
        msg = (
            f"{option} takes the name of a file, and - is not one: the standard output has "
            "the result"
        )
        raise InvalidInputError(msg)
    for read, what in ((arguments.case, "case"), (getattr(arguments, "card", None), "card")):
        if read is not None and _one_file(path, read):
            msg = f"{option} names the file of the {what}, which it would replace"
            raise InvalidInputError(msg)
    if counted_by is not None and getattr(arguments, counted_by) is None:
        asked = f"--{counted_by.replace('_', '-')}"
        msg = f"{option} is given without {asked}, which says how many points the {part} has"
        raise InvalidInputError(msg)
    return True


def _columns(table: Mapping[str, Any]) -> tuple[list[str], list[list[Any]]]:
    """Columns of one length as they are written: the name of each with its unit, and its values.

    A column is a quantity, whose values have one unit, or a list of numbers or of names.
    """
    names: list[str] = []
    values: list[list[Any]] = []
    for name, column in table.items():
        with_a_unit = isinstance(column, Mapping)
        names.append(f"{name} ({column['unit']})" if with_a_unit else name)
        values.append(column["value"] if with_a_unit else column)
    return names, values


def _apart(arguments: argparse.Namespace, answer: Answer, part: str, *within: str) -> Answer:
    """``answer`` with a part of its result in the CSV file of the option ``--PART-csv``.

    ``within`` is the place of the part in the result: ``("pump", "cards")`` for the cards
    of the simulation at an operating point. The file has one line with the names of the
    columns, each with its unit between parentheses, and one line for each point, with
    every digit and in the units of the result. A number without a value is an empty
    field. The answer then has the name of the file among its inputs, and the part no
    longer. A result without the part, as that of a calculation that gives none, leaves
    the answer as it is, and no file is written.
    """
    option = f"{part}_csv"
    path = getattr(arguments, option)
    if path is None:
        return answer
    found: Any = answer.written(arguments.units)["result"]
    for name in within:
        found = found.get(name) if isinstance(found, Mapping) else None
    if found is None:
        return answer
    names, values = _columns(found)
    text = io.StringIO(newline="")
    lines = csv.writer(text, lineterminator="\n")
    lines.writerow(names)
    lines.writerows(zip(*values, strict=True))
    try:  # the same bytes on every system: the ends of the lines are not those of Windows
        Path(path).write_text(text.getvalue(), encoding="utf-8", newline="\n")
    except ValueError as error:  # of a name that no file can have: one with a null character
        msg = f"--{part}-csv takes the name of a file, got {short(path)}: {error}"
        raise InvalidInputError(msg) from None
    result = _without(answer.result, within)
    return dataclasses.replace(answer, result=result, inputs={**answer.inputs, option: path})


def _without(result: Mapping[str, Any], within: Sequence[str]) -> dict[str, Any]:
    """``result`` without the part at the place ``within``, and the rest as it is."""
    name, *deeper = within
    if not deeper:
        return {each: value for each, value in result.items() if each != name}
    return {**result, name: _without(result[name], deeper)}


def _traverse(arguments: argparse.Namespace) -> Answer:
    to_a_file = _file_for(arguments, "profile")
    points = arguments.profile_points
    answer = pressure_traverse(
        _case(arguments.case),
        liquid_rate=arguments.liquid_rate,
        pressure=arguments.pressure,
        start=arguments.start,
        method=arguments.method,
        temperature_model=arguments.temperature_model,
        liquid_viscosity_method=arguments.liquid_viscosity_method,
        liquid_density_method=arguments.liquid_density_method,
        profile_points=_EVERY_NODE if to_a_file and points is None else points,
    )
    return _apart(arguments, answer, "profile", "profile")


def _temperature(arguments: argparse.Namespace) -> Answer:
    _file_for(arguments, "profile", counted_by="profile_points")
    answer = temperature_profile(
        _case(arguments.case),
        liquid_rate=arguments.liquid_rate,
        temperature_model=arguments.temperature_model,
        profile_points=arguments.profile_points,
    )
    return _apart(arguments, answer, "profile", "profile")


def _inflow(arguments: argparse.Namespace) -> Answer:
    _file_for(arguments, "curve", counted_by="curve_points")
    answer = inflow(
        _case(arguments.case),
        pressure=arguments.pressure,
        rate=arguments.rate,
        curve_points=arguments.curve_points,
    )
    return _apart(arguments, answer, "curve", "curve")


def _nodal(arguments: argparse.Namespace) -> Answer:
    to_a_file = _file_for(arguments, "curves")
    answer = operating_point(
        _case(arguments.case), method=arguments.method, curves=arguments.curves or to_a_file
    )
    return _apart(arguments, answer, "curves", "curves")


def _cards_at(arguments: argparse.Namespace, part: str) -> int | None:
    """How many points the part has that ``--PART-points`` asks for, or every point.

    Every point where the part goes to a file without a count, and none where it does
    not go to one: the part is then in the result where the count asks for it.
    """
    to_a_file = _file_for(arguments, part)
    points: int | None = getattr(arguments, f"{part}_points")
    return _EVERY_NODE if to_a_file and points is None else points


def _pump(arguments: argparse.Namespace) -> Answer:
    card_points = _cards_at(arguments, "card")
    answer = rod_pump_operating_point(
        _case(arguments.case),
        damping_viscosity=arguments.damping_viscosity,
        pressure_below_pump=arguments.pressure_below_pump,
        minimum_intake_pressure=arguments.minimum_intake_pressure,
        plunger_clearance=arguments.plunger_clearance,
        plunger_length=arguments.plunger_length,
        slippage_method=arguments.slippage_method,
        slippage_viscosity=arguments.slippage_viscosity,
        card_points=card_points,
    )
    return _apart(arguments, answer, "card", "pump", "cards")


def _simulate(arguments: argparse.Namespace) -> Answer:
    card_points = _cards_at(arguments, "card")
    answer = rod_pump_simulate(
        _case(arguments.case),
        intake_pressure=arguments.intake_pressure,
        damping_viscosity=arguments.damping_viscosity,
        discharge_pressure=arguments.discharge_pressure,
        fillage=arguments.fillage,
        card_points=card_points,
    )
    return _apart(arguments, answer, "card", "cards")


def _counterbalance(
    arguments: argparse.Namespace,
) -> tuple[CrankCounterbalance | AirCounterbalance | None, float | None]:
    """The counterbalance that the command line gives, and the phase of the optimum one.

    ``--counterbalance-moment`` gives crank counterweights, of the phase of
    ``--counterbalance-phase``, and the four options ``--air-`` an air counterbalance.
    Without either, the checks take the crank counterweights that make the two peaks of
    the net torque equal, of the phase of ``--counterbalance-phase``.
    """
    air = {name: getattr(arguments, f"air_{name}") for name in _AIR}
    given = [f"--air-{name.replace('_', '-')}" for name, value in air.items() if value is not None]
    moment, phase = arguments.counterbalance_moment, arguments.counterbalance_phase
    if given:
        crank = [
            option
            for option, value in (
                ("--counterbalance-moment", moment),
                ("--counterbalance-phase", phase),
            )
            if value is not None
        ]
        if crank:
            msg = (
                f"{crank[0]} and {given[0]} do not go together: a unit is balanced by crank "
                "counterweights or by an air cylinder"
            )
            raise InvalidInputError(msg)
        missing = [
            f"--air-{name.replace('_', '-')}" for name, value in air.items() if value is None
        ]
        if missing:
            msg = (
                f"an air counterbalance takes the four options --air-, and {listed(missing)} "
                f"{'is' if len(missing) == 1 else 'are'} not given"
            )
            raise InvalidInputError(msg)
        return AirCounterbalance(**air), None
    if moment is not None:
        return CrankCounterbalance(max_moment=moment, phase=0.0 if phase is None else phase), None
    return None, phase


def _checks(arguments: argparse.Namespace) -> Answer:
    to_a_file = _file_for(arguments, "torque")
    case = _case(arguments.case)
    counterbalance, phase = _counterbalance(arguments)
    torque_points = arguments.torque_points
    if to_a_file and torque_points is None:
        _a_torque_to_write(case, counterbalance)
        torque_points = _EVERY_NODE
    answer = rod_pump_design_checks(
        case,
        intake_pressure=arguments.intake_pressure,
        damping_viscosity=arguments.damping_viscosity,
        discharge_pressure=arguments.discharge_pressure,
        fillage=arguments.fillage,
        unit_rating=arguments.unit_rating,
        counterbalance=counterbalance,
        counterbalance_phase=phase,
        structural_unbalance=arguments.structural_unbalance,
        tensile_strength=arguments.tensile_strength,
        service_factor=arguments.service_factor,
        goodman_method=arguments.goodman_method,
        derating=arguments.derating,
        torque_points=torque_points,
    )
    return _apart(arguments, answer, "torque", "torque", "cycle")


def _a_torque_to_write(
    case: Case, counterbalance: CrankCounterbalance | AirCounterbalance | None
) -> None:
    """Refuse ``--torque-csv`` where the checks compute no torque, and so no cycle of it.

    A case without a rod pump is left for the checks to refuse.
    """
    if case.rod_pump is None:
        return
    motion = case.rod_pump.motion
    if not isinstance(motion, PumpingUnit):
        why = (
            "the motion of the rod pump of the case is not a pumping unit, and the torque "
            "needs its linkage"
        )
    elif motion.geometry == "air_balanced" and counterbalance is None:
        why = (
            "the torque of an air-balanced unit needs its counterbalance, the four options "
            "--air-, and has no optimum here"
        )
    else:
        return
    msg = f"--torque-csv is given, and the gearbox torque is not computed: {why}"
    raise InvalidInputError(msg)


def _diagnose(arguments: argparse.Namespace) -> Answer:
    card_points = _cards_at(arguments, "card")
    rods = _case(arguments.case).need("rod_pump", by="the diagnosis of a card").rods
    answer = rod_pump_diagnose(
        rods,
        _measured(arguments.card, arguments.strokes_per_minute),
        discharge_pressure=arguments.discharge_pressure,
        wellhead_pressure=arguments.wellhead_pressure,
        damping_factor=arguments.damping_factor,
        damping_coefficient=arguments.damping_coefficient,
        method=arguments.method,
        card_points=card_points,
    )
    return _apart(arguments, answer, "card", "card")


def _unit(arguments: argparse.Namespace) -> Answer:
    _file_for(arguments, "cycle", counted_by="cycle_points")
    rod_pump = _case(arguments.case).need("rod_pump", by="the motion of a pumping unit")
    if not isinstance(rod_pump.motion, PumpingUnit):
        msg = (
            f"the motion of the rod pump of the case is a {type(rod_pump.motion).__name__}, "
            "and not a pumping unit by its API Spec 11E dimensions (type PumpingUnit), "
            "whose motion the command gives"
        )
        raise InvalidInputError(msg)
    answer = pumping_unit_kinematics(rod_pump.motion, cycle_points=arguments.cycle_points)
    return _apart(arguments, answer, "cycle", "cycle")


def _methods(arguments: argparse.Namespace) -> Answer:
    return methods(arguments.kind, arguments.method)


def _convert(arguments: argparse.Namespace) -> Answer:
    value, unit = arguments.quantity
    return convert(value, unit, arguments.to, kind=arguments.kind)


def _case_check(arguments: argparse.Namespace) -> Answer:
    return case_check(_case(arguments.case))


def _case_schema(arguments: argparse.Namespace) -> Answer:
    answer = case_schema()
    if arguments.output is None:
        return answer
    if arguments.output == _STDIN:  # which would be a file of that name
        msg = (
            "--output takes the name of a file, and - is not one: with --json the schema "
            "goes to the standard output, as the result of the object"
        )
        raise InvalidInputError(msg)
    text = json.dumps(answer.result, indent=2, allow_nan=False) + "\n"
    try:  # the same bytes on every system: the ends of the lines are not those of Windows
        Path(arguments.output).write_text(text, encoding="utf-8", newline="\n")
    except ValueError as error:  # of a name that no file can have: one with a null character
        msg = f"--output takes the name of a file, got {short(arguments.output)}: {error}"
        raise InvalidInputError(msg) from None
    return dataclasses.replace(answer, inputs={"output": arguments.output})


# --------------------------------------------------------------------------- #
# The table of each command, from the data that --json writes
# --------------------------------------------------------------------------- #
def _number(value: Any, figures: int = _FIGURES) -> str:
    """A number of a table, rounded; ``-`` for one without a value."""
    if value is None:
        return "-"
    return format(value, f".{figures}g") if isinstance(value, float) else str(value)


def _shown(value: Any, figures: int = _FIGURES) -> str:
    """One value of a result in a table: a quantity with its unit, a number, a name.

    Several numbers, as the relaxation distances of the sections of a pipe, have commas
    between them. ``-`` is a quantity without a value, and one of no number.
    """
    if isinstance(value, Mapping):  # a quantity: its value and its unit
        numbers = _shown(value["value"], figures)
        return numbers if numbers == "-" else f"{numbers} {value['unit']}"
    if isinstance(value, list):
        return ", ".join(_number(item, figures) for item in value) or "-"
    return _number(value, figures)


def _aligned(rows: Sequence[Sequence[str]], indent: str = "") -> list[str]:
    """Rows of text in columns: every column but the last as wide as its widest text."""
    widths = [max(len(row[column]) for row in rows) for column in range(len(rows[0]) - 1)]
    return [
        indent
        + "  ".join(
            [*(text.ljust(width) for text, width in zip(row, widths, strict=False)), row[-1]]
        )
        for row in rows
    ]


def _in_columns(part: Mapping[str, Any]) -> bool:
    """Whether a part of a result is columns of one length: lists, or quantities of lists.

    A profile, a curve, the cards of a pump or the points of a cycle. A part with one
    number or one name in it, as the check of a rod string, is not.
    """
    return bool(part) and all(
        isinstance(column.get("value") if isinstance(column, Mapping) else column, list)
        for column in part.values()
    )


def _table(written: Mapping[str, Any]) -> list[str]:
    """The inputs, the result and the methods of the answer, each under its name.

    A part of the result that has parts of its own, as the simulation of the pump at an
    operating point or the check of the rod string, is a block under its name, two
    spaces further in. Columns of one length, as a profile or the cards of a pump, come
    after them under their own name, a line for each of their points. One that went to a
    file is named in a last line. A key of the result under its former name is left out
    (``FORMER_KEYS``): it is there for a program, which reads the JSON.
    """
    rows: list[tuple[str, str | None]] = []  # a label, and its text: none for a block
    tables: dict[str, Mapping[str, Any]] = {}

    def add(part: Mapping[str, Any], indent: str) -> None:
        for name, value in part.items():
            if not isinstance(value, Mapping) or set(value) == {"value", "unit"}:
                rows.append((indent + name, _shown(value)))
            elif _in_columns(value):
                tables[name] = value
            else:
                rows.append((indent + name, None))
                add(value, indent + "  ")

    former = FORMER_KEYS.get(written["command"], {})
    for part in ("inputs", "result", "methods"):
        rows.append((part, None))
        shown = written[part] or {}
        if part == "result":
            shown = {name: value for name, value in shown.items() if name not in former}
        add(shown, "  ")
        if rows[-1] == (part, None):  # nothing under it
            rows.pop()
    width = max((len(label) for label, text in rows if text is not None), default=0)
    lines = [label if text is None else f"{label.ljust(width)}  {text}" for label, text in rows]
    for name, table in tables.items():
        names, values = _columns(table)
        points = ([_number(item) for item in point] for point in zip(*values, strict=True))
        lines += [name, *_aligned([names, *points], "  ")]
    lines += [
        f"{said} {written['inputs'][option]}"
        for (command, option), said in _APART.items()
        if command == written["command"] and option in written["inputs"]
    ]
    return lines


def _chosen(place: Mapping[str, Any]) -> str:
    default = f'="{place["default"]}"' if "default" in place else ""
    text = f"{place['where']}({place['argument']}{default})"
    if "in_a_case" in place:
        text += f", in a case {place['in_a_case']}"
    return text


def _kind_lines(kind: str, described: Mapping[str, Any]) -> list[str]:
    return [
        f"{kind}: {described['what']}",
        *(f"  chosen in {_chosen(place)}" for place in described["chosen_in"]),
    ]


def _methods_table(written: Mapping[str, Any]) -> list[str]:
    result = written["result"]
    if "kinds" in result:
        lines: list[str] = []
        for kind, described in result["kinds"].items():
            if lines:
                lines.append("")
            lines.extend(_kind_lines(kind, described))
            lines.append(f"  methods: {', '.join(described['methods'])}")
        return lines
    lines = _kind_lines(written["inputs"]["kind"], result)
    every = result["methods"].values()
    said_for = all("developed_for" in described for described in every)
    with_limits = all("inclination" in described for described in every)
    rows = [
        [
            "method",
            *(["developed for"] if said_for else []),
            *(["inclination"] if with_limits else []),
            "sources",
        ]
    ]
    for name, described in result["methods"].items():
        row = [name]
        if said_for:
            row.append(described["developed_for"])
        if with_limits:
            low, high = described["inclination"]["value"]
            unit = described["inclination"]["unit"]
            row.append(f"{_number(low)} to {_number(high)} {unit}")
        rows.append([*row, ", ".join(described["sources"]) or "-"])
    lines += ["", *_aligned(rows)]
    if result["references"]:
        references = [[key, text] for key, text in result["references"].items()]
        lines += ["", "references", *_aligned(references, "  ")]
    return lines


def _convert_table(written: Mapping[str, Any]) -> list[str]:
    return [_shown(written["result"], _CONVERTED_FIGURES)]


def _case_check_table(written: Mapping[str, Any]) -> list[str]:
    parts = written["result"]["parts"]
    return [f"valid: the case has {listed(parts)}" if parts else "valid: the case has no part"]


def _case_schema_table(written: Mapping[str, Any]) -> list[str]:
    schema = written["result"]
    output = written["inputs"].get("output")
    rows = [
        ["title", schema["title"]],
        ["dialect", schema["$schema"]],
        ["format_version", str(written["format_version"])],
        ["parts", ", ".join(part.name for part in dataclasses.fields(Case))],
        ["definitions", str(len(schema["$defs"]))],
    ]
    last = (
        "the schema itself: --output FILE writes it to a file, and --json to the standard output"
        if output is None
        else f"the schema is written to {output}"
    )
    return [*_aligned(rows), last]


# --------------------------------------------------------------------------- #
# The parser
# --------------------------------------------------------------------------- #
class _Parser(argparse.ArgumentParser):
    """A parser whose words are whole, and that knows what a command was given.

    An option is not found by the start of its name: ``--pres`` is not ``--pressure``,
    so that an option added later cannot change what a command line means. The
    arguments of a command are kept as they are added, and the commands of the program
    by their names (``"case check"``), for :func:`reference`.
    """

    def __init__(self, **keywords: Any) -> None:
        keywords.setdefault("allow_abbrev", False)
        keywords.setdefault("formatter_class", argparse.RawDescriptionHelpFormatter)
        super().__init__(**keywords)
        self.arguments: list[argparse.Action] = []
        self.example = ""
        self.commands: dict[str, _Parser] = {}

    def take(self, *names: str, within: Any = None, **keywords: Any) -> None:
        """Add an argument of the command, which :func:`reference` then lists.

        ``within`` is a group of the command that the argument belongs to: one of
        options that do not go together.
        """
        self.arguments.append((within or self).add_argument(*names, **keywords))

    def error(self, message: str) -> NoReturn:
        """Refuse the command line: the usage and one line, however long what was typed."""
        super().error(_line(message))

    def _print_message(self, message: str, file: Any = None) -> None:
        """Write the help, the version or a refusal, also to a stream that is a closed file.

        argparse writes nothing to a standard stream that is not there or that takes no
        more, and goes on. A closed file raises another error, which is taken in the
        same way here: the status is still that of the command line.
        """
        with contextlib.suppress(ValueError):
            super()._print_message(message, file)


_CASE_HELP: Final = (
    "the case: a file of TOML (.toml) or of JSON (.json), or - for JSON on the standard input"
)
_UNITS_HELP: Final = (
    "the units of the result: si (the default) or field, and kind=unit for one kind of "
    "quantity, with commas between them, as in field,pressure=bar"
)


_POINTS_HELP: Final = "from 2 to {most}{fewer}; without it, the result has no {part}"
"""``fewer`` says what a count above the points computed gives, where the points are picked
from those of the calculation and not computed at the count."""
_ABSOLUTE_HELP: Final = 'absolute with its unit, as in "{example}", or a gauge one'
_DAMPING_HELP: Final = (
    "the viscosity of the fluid around the rods, for the damping of the rod string by the "
    'fluid, with its unit, as in "5 mPa.s"'
)
_DAMPING_FACTOR: Final[float] = inspect.signature(diagnose).parameters["damping_factor"].default
"""Gibbs' damping factor of a diagnosis where none is given."""
_SERVICE: Final = "; ".join(
    f"Grade {grade} rods, "
    + ", ".join(f"{factor:g} {where.replace('_', ' ')}" for where, factor in factors.items())
    for grade, factors in SERVICE_FACTORS.items()
)
"""The service factors of the library, by the grade of the rods and by the environment."""
_GRADES: Final = ", ".join(
    f"{grade} {strength / units.PSI:,.0f} psi"
    for grade, strength in ROD_GRADE_TENSILE_STRENGTH.items()
)
"""The minimum tensile strength of each API grade of rods, as the library has them."""
_CSV_HELP: Final = (
    "write the {part} to this file, which is replaced, and not in the result: a CSV file "
    "with the unit of each column in its first line{more}"
)


def _method_help(what: str, kind: str, where: str, argument: str = "method") -> str:
    """The help of an option that names a method of ``kind``, with the default of ``where``."""
    return (
        f"{what}: a method of the kind {kind}, which rodlift methods {kind} lists; "
        f"{default_of(Use(where, argument))} without it"
    )


def _command(
    program: _Parser,
    commands: Any,
    name: str,
    *,
    summary: str,
    example: str,
    run: Callable[[argparse.Namespace], Answer],
    table: Callable[[Mapping[str, Any]], list[str]],
) -> _Parser:
    """A command that computes something, by its whole name: its help ends with its example."""
    command: _Parser = commands.add_parser(
        name.rpartition(" ")[2], help=summary, description=summary[0].upper() + summary[1:] + ".",
        epilog=f"example:\n  {example}",
    )  # fmt: skip
    command.example = example
    command.set_defaults(command=name, run=run, table=table)
    program.commands[name] = command
    return command


def _for_every_command(command: _Parser, *, with_units: bool = False) -> None:
    """The options that every command has, after its own."""
    if with_units:
        command.take("--units", type=_units, default=Units(), metavar="UNITS", help=_UNITS_HELP)
    command.take(
        "--json", action="store_true", help="write the result as one JSON object, on one line"
    )
    command.take("--traceback", action="store_true", help="with an error, write its traceback too")


def _of_the_fluid(program: _Parser, commands: Any) -> None:
    """The command of the fluid of a case."""
    fluid = _command(
        program,
        commands,
        "fluid",
        summary="the properties of the fluid of a case at one pressure and temperature",
        example='rodlift fluid well.toml --pressure "150 bar" --temperature "80 degC"',
        run=_fluid,
        table=_table,
    )
    fluid.take("case", metavar="CASE", help=_CASE_HELP)
    fluid.take(
        "--pressure", **_quantity("pressure"), required=True,
        help='the absolute pressure with its unit, as in "150 bar", or a gauge one, "2000 psig"',
    )  # fmt: skip
    fluid.take(
        "--temperature", **_quantity("temperature"), required=True,
        help='the temperature with its unit, as in "80 degC"',
    )  # fmt: skip
    _for_every_command(fluid, with_units=True)


def _of_flow(program: _Parser, commands: Any) -> None:
    """The commands of flow: the traverse, the temperatures, the inflow and the operating point."""
    traverse = _command(
        program,
        commands,
        "traverse",
        summary=(
            "the pressure at the other end of the pipe of a case, from the pressure at one "
            "end and the liquid rate"
        ),
        example=(
            'rodlift traverse well.toml --liquid-rate "50 m3/d" --pressure "0.5 MPa" --start outlet'
        ),
        run=_traverse,
        table=_table,
    )
    traverse.take("case", metavar="CASE", help=_CASE_HELP)
    traverse.take(
        "--liquid-rate", **_quantity("liquid_rate"), required=True,
        help='the stock-tank liquid rate, oil and water together, with its unit, as in "50 m3/d"',
    )  # fmt: skip
    traverse.take(
        "--pressure", **_quantity("pressure"), required=True,
        help=(
            "the pressure that is known, at the end of the pipe that --start names: absolute "
            'with its unit, as in "0.5 MPa", or a gauge one, "60 psig"'
        ),
    )  # fmt: skip
    traverse.take(
        "--start", choices=_ENDS, required=True,
        help=(
            "the end of the pipe where the pressure is known, from which the march starts: "
            "inlet, the bottom of a well, or outlet, its wellhead"
        ),
    )  # fmt: skip
    traverse.take(
        "--method", metavar="METHOD",
        help=_method_help(
            "the correlation of the pressure gradient", "pressure_gradient", _TRAVERSE
        ),
    )  # fmt: skip
    traverse.take(
        "--temperature-model", metavar="METHOD",
        help=_method_help(
            "the temperature of the fluid between those of the two ends",
            "temperature_profile", _TRAVERSE, "temperature_model",
        ),
    )  # fmt: skip
    traverse.take(
        "--liquid-viscosity-method", metavar="METHOD",
        help=_method_help(
            "the rule for the viscosity of oil and water flowing together",
            "liquid_viscosity", _TRAVERSE, "liquid_viscosity_method",
        ),
    )  # fmt: skip
    traverse.take(
        "--liquid-density-method", metavar="METHOD",
        help=_method_help(
            "the rule for the density of oil and water flowing together",
            "liquid_density", _TRAVERSE, "liquid_density_method",
        ),
    )  # fmt: skip
    traverse.take(
        "--profile-points", type=_points, metavar="COUNT",
        help=(
            "how many nodes of the march the result has as its profile, with the pressure, "
            "the temperature, the liquid holdup and the flow regime of each, "
            + _POINTS_HELP.format(
                most=_MOST_POINTS, part="profile", fewer=", or every node where the march has fewer"
            )
        ),
    )  # fmt: skip
    traverse.take(
        "--profile-csv", metavar="FILE",
        help=_CSV_HELP.format(
            part="profile", more="; every node of the march, without --profile-points"
        ),
    )  # fmt: skip
    _for_every_command(traverse, with_units=True)

    temperature = _command(
        program,
        commands,
        "temperature",
        summary=(
            "the temperature of the fluid along the pipe of a case, and that of its surroundings"
        ),
        example="rodlift temperature well.toml --profile-points 4",
        run=_temperature,
        table=_table,
    )
    temperature.take("case", metavar="CASE", help=_CASE_HELP)
    temperature.take(
        "--liquid-rate", **_quantity("liquid_rate"),
        help=(
            "the stock-tank liquid rate, oil and water together, with its unit: with the "
            "model shiu_beggs, and with no other"
        ),
    )  # fmt: skip
    temperature.take(
        "--temperature-model", metavar="METHOD",
        help=_method_help(
            "the model of the temperature of the fluid",
            "temperature_profile", _TRAVERSE, "temperature_model",
        ),
    )  # fmt: skip
    temperature.take(
        "--profile-points", type=_points, metavar="COUNT",
        help=(
            "how many points along the pipe the result has as its profile, equally spaced "
            "from the inlet to the outlet, "
            + _POINTS_HELP.format(most=_MOST_POINTS, part="profile", fewer="")
        ),
    )  # fmt: skip
    temperature.take(
        "--profile-csv", metavar="FILE",
        help=_CSV_HELP.format(part="profile", more="; with --profile-points"),
    )  # fmt: skip
    _for_every_command(temperature, with_units=True)

    relationship = _command(
        program,
        commands,
        "inflow",
        summary=(
            "the rate that the inflow of a case gives at a flowing bottomhole pressure, or "
            "the pressure for a rate, and its maximum rate"
        ),
        example='rodlift inflow well.toml --pressure "12 MPa"',
        run=_inflow,
        table=_table,
    )
    relationship.take("case", metavar="CASE", help=_CASE_HELP)
    asked = relationship.add_mutually_exclusive_group()
    relationship.take(
        "--pressure", within=asked, **_quantity("pressure"),
        help=(
            "the flowing bottomhole pressure at which the rate is wanted: absolute with its "
            'unit, as in "12 MPa", or a gauge one; not with --rate'
        ),
    )  # fmt: skip
    relationship.take(
        "--rate", within=asked, **_quantity("liquid_rate"),
        help=(
            "the stock-tank rate for which the flowing bottomhole pressure is wanted, with "
            'its unit, as in "30 m3/d"; not with --pressure'
        ),
    )  # fmt: skip
    relationship.take(
        "--curve-points", type=_points, metavar="COUNT",
        help=(
            "how many points the result has as the curve, at pressures equally spaced from "
            "the reservoir pressure down to zero, "
            + _POINTS_HELP.format(most=_MOST_POINTS, part="curve", fewer="")
        ),
    )  # fmt: skip
    relationship.take(
        "--curve-csv", metavar="FILE",
        help=_CSV_HELP.format(part="curve", more="; with --curve-points"),
    )  # fmt: skip
    _for_every_command(relationship, with_units=True)

    nodal = _command(
        program,
        commands,
        "nodal",
        summary=(
            "the rate and the bottomhole pressure at which the well of a case flows, where "
            "its inflow meets the outflow of its tubing"
        ),
        example="rodlift nodal well.toml",
        run=_nodal,
        table=_table,
    )
    nodal.take("case", metavar="CASE", help=_CASE_HELP)
    nodal.take(
        "--method", metavar="METHOD",
        help=_method_help(
            "the correlation of the pressure gradient of the outflow curve",
            "pressure_gradient", _OUTFLOW,
        ),
    )  # fmt: skip
    nodal.take(
        "--curves", action="store_true",
        help="with the two curves in the result, at the rates that the search scans",
    )  # fmt: skip
    nodal.take(
        "--curves-csv", metavar="FILE",
        help=_CSV_HELP.format(part="two curves", more=""),
    )  # fmt: skip
    _for_every_command(nodal, with_units=True)


def _of_the_rod_pump(program: _Parser, commands: Any) -> None:
    """The commands of the rod pump.

    Its operating point, a simulation, the checks of a design, the diagnosis of a measured
    card and the motion of a pumping unit.
    """
    point = _command(
        program,
        commands,
        "pump",
        summary=(
            "the rate and the pump intake pressure at which the rod pump of a case balances "
            "the inflow of its well, with the simulation of the pump there"
        ),
        example='rodlift pump well.toml --damping-viscosity "5 mPa.s"',
        run=_pump,
        table=_table,
    )
    point.take("case", metavar="CASE", help=_CASE_HELP)
    point.take(
        "--damping-viscosity", **_quantity("viscosity"), required=True,
        help=_DAMPING_HELP,
    )  # fmt: skip
    point.take(
        "--pressure-below-pump", **_quantity("pressure_difference"),
        help=(
            "the flowing bottomhole pressure less the pump intake pressure, with its unit, as "
            'in "30 psi": that of the fluid between the pump and the perforations, negative '
            "for a pump below them; 0 without it"
        ),
    )  # fmt: skip
    point.take(
        "--minimum-intake-pressure", **_quantity("pressure"),
        help=(
            "the lowest pump intake pressure that the search considers: "
            + _ABSOLUTE_HELP.format(example="0.2 MPa")
            + "; one standard atmosphere without it"
        ),
    )  # fmt: skip
    point.take(
        "--plunger-clearance", **_quantity("length"),
        help=(
            "the diametral clearance between the plunger and the barrel, with its unit, as in "
            '"0.004 in", for the slippage past the plunger: with --plunger-length'
        ),
    )  # fmt: skip
    point.take(
        "--plunger-length", **_quantity("length"),
        help='the length of the plunger, with its unit, as in "48 in": with --plunger-clearance',
    )  # fmt: skip
    point.take(
        "--slippage-method", metavar="METHOD",
        help=_method_help(
            "the slippage past the plunger, with --plunger-clearance and --plunger-length",
            "plunger_slippage", _ROD_PUMP_POINT, "slippage_method",
        ),
    )  # fmt: skip
    point.take(
        "--slippage-viscosity", **_quantity("viscosity"),
        help=(
            "the viscosity of the liquid that slips past the plunger, with its unit, with "
            "--plunger-clearance and --plunger-length; that of --damping-viscosity without it"
        ),
    )  # fmt: skip
    _cards(point, "the two cards of the pump, its surface card and its pump card")
    _for_every_command(point, with_units=True)

    simulation = _command(
        program,
        commands,
        "simulate",
        summary=(
            "the loads, the strokes and the rate of the rod pump of a case at a pump intake "
            "pressure"
        ),
        example=(
            'rodlift simulate well.toml --intake-pressure "4.6 MPa" --damping-viscosity "5 mPa.s"'
        ),
        run=_simulate,
        table=_table,
    )
    simulation.take("case", metavar="CASE", help=_CASE_HELP)
    _at_an_intake_pressure(simulation)
    _cards(simulation, "the surface card and the pump card")
    _for_every_command(simulation, with_units=True)

    checks = _command(
        program,
        commands,
        "checks",
        summary=(
            "the checks of the rod string, of the gearbox torque and of the ratings of the "
            "pumping unit of a case, over a cycle of its pump at a pump intake pressure"
        ),
        example=(
            'rodlift checks well.toml --intake-pressure "4.6 MPa" --damping-viscosity "5 mPa.s" '
            "--unit-rating C-228D-213-86"
        ),
        run=_checks,
        table=_table,
    )
    checks.take("case", metavar="CASE", help=_CASE_HELP)
    _at_an_intake_pressure(checks)
    checks.take(
        "--unit-rating", metavar="DESIGNATION",
        help=(
            "the ratings of the pumping unit: its API Spec 11E designation, as C-228D-213-86; "
            "without it, the unit is not checked against ratings"
        ),
    )  # fmt: skip
    checks.take(
        "--counterbalance-moment", **_quantity("torque"),
        help=(
            "the moment of the crank counterweights of the unit about its crankshaft, with its "
            'unit, as in "50 kN.m"; without it, the moment that makes the two peaks of the net '
            "torque equal"
        ),
    )  # fmt: skip
    checks.take(
        "--counterbalance-phase", **_quantity("angle"),
        help=(
            'the phase angle of the crank counterweights, with its unit, as in "-15 deg": '
            "negative where the weights lag the crank pin, positive for a Class III unit; 0 "
            "without it"
        ),
    )  # fmt: skip
    for name, kind, what in (
        ("area_factor", "area", 'the area factor of its cylinder (API M), as in "150 in2"'),
        (
            "unbalance_pressure", "pressure_difference",
            'the gauge pressure that balances its beam (API S), as in "40 psi"',
        ),
        (
            "bottom_pressure", "pressure_difference",
            'the gauge pressure of its tank at the bottom of the stroke, as in "280 psi"',
        ),
        (
            "top_pressure", "pressure_difference",
            'the gauge pressure of its tank at the top of the stroke, as in "320 psi"',
        ),
    ):  # fmt: skip
        checks.take(
            f"--air-{name.replace('_', '-')}", **_quantity(kind),
            help=(
                f"the air counterbalance of an air-balanced unit, with the three other options "
                f"--air-: {what}, with its unit"
            ),
        )  # fmt: skip
    checks.take(
        "--structural-unbalance", **_quantity("force"),
        help=(
            'the structural unbalance of the unit, positive downward, with its unit, as in "500 '
            'lbf"; 0 without it, and not for an air-balanced unit'
        ),
    )  # fmt: skip
    checks.take(
        "--tensile-strength", **_quantity("stress"),
        help=(
            "the minimum tensile strength of the rods, one for the string, with its unit "
            f"(API grades {_GRADES}); that of Grade D rods without it"
        ),
    )  # fmt: skip
    checks.take(
        "--service-factor", type=_a_number, metavar="NUMBER",
        help=(
            "the service factor of the rods, which lowers their allowable stress in a "
            f"corrosive well (API: {_SERVICE}); 1 without it"
        ),
    )  # fmt: skip
    checks.take(
        "--goodman-method", metavar="METHOD",
        help=_method_help(
            "the line of the allowable stress on the modified Goodman diagram",
            "allowable_rod_stress", _ROD_LOADING,
        ),
    )  # fmt: skip
    checks.take(
        "--derating", type=_a_number, metavar="NUMBER",
        help=(
            "a factor on the allowable stress of the rods, above 0 and up to 1, as for slimhole "
            "couplings; 1 without it"
        ),
    )  # fmt: skip
    checks.take(
        "--torque-points", type=_points, metavar="COUNT",
        help=(
            "how many points of the cycle the result has as the torque over the cycle: the "
            "crank angle, and the torques of the rod load, of the counterbalance and net, "
            + _POINTS_HELP.format(
                most=_MOST_POINTS,
                part="torque over the cycle",
                fewer=", or every point where the cycle has fewer",
            )
        ),
    )  # fmt: skip
    checks.take(
        "--torque-csv", metavar="FILE",
        help=_CSV_HELP.format(
            part="torque over the cycle", more="; every point of the cycle, without --torque-points"
        ),
    )  # fmt: skip
    _for_every_command(checks, with_units=True)

    diagnosis = _command(
        program,
        commands,
        "diagnose",
        summary=(
            "the pump card that a measured surface card gives, through the rod string of a case"
        ),
        example=(
            'rodlift diagnose well.toml card.csv --strokes-per-minute "8 spm" '
            '--discharge-pressure "11.8 MPa"'
        ),
        run=_diagnose,
        table=_table,
    )
    diagnosis.take("case", metavar="CASE", help=_CASE_HELP)
    diagnosis.take(
        "card", metavar="CARD",
        help=(
            "the measured surface card: a CSV file whose first line names the columns position "
            "and load, each with its unit, as position (m),load (N), and whose other lines are "
            f"from {_CARD_POINTS[0]} to {_CARD_POINTS[1]:,} points of one cycle, equally spaced "
            "in time; a file of the cards of rodlift simulate is one too"
        ),
    )  # fmt: skip
    diagnosis.take(
        "--strokes-per-minute", **_quantity("pumping_speed"), required=True,
        help='the pumping speed at which the card was measured, with its unit, as in "8 spm"',
    )  # fmt: skip
    diagnosis.take(
        "--discharge-pressure", **_quantity("pressure"), required=True,
        help="the pressure in the tubing at the pump: " + _ABSOLUTE_HELP.format(example="11.8 MPa"),
    )  # fmt: skip
    diagnosis.take(
        "--wellhead-pressure", **_quantity("pressure"),
        help=(
            "the tubing-head pressure: "
            + _ABSOLUTE_HELP.format(example="0.5 MPa")
            + "; one standard atmosphere without it"
        ),
    )  # fmt: skip
    damping = diagnosis.add_mutually_exclusive_group()
    diagnosis.take(
        "--damping-factor", within=damping, type=_a_number, metavar="NUMBER",
        help=(
            f"Gibbs' dimensionless damping factor of the rod string; {_DAMPING_FACTOR:g} "
            "without it, and not with --damping-coefficient"
        ),
    )  # fmt: skip
    diagnosis.take(
        "--damping-coefficient", within=damping, **_quantity("damping_coefficient"),
        help=(
            'the damping coefficient of the rod string, with its unit, as in "0.3 1/s", in the '
            "place of --damping-factor"
        ),
    )  # fmt: skip
    diagnosis.take(
        "--method", metavar="METHOD",
        help=_method_help(
            "how the wave equation of the rod string is solved", "pump_card", _DIAGNOSIS
        ),
    )  # fmt: skip
    diagnosis.take(
        "--card-points", type=_points, metavar="COUNT",
        help=(
            "how many points of the cycle the result has as the pump card, evenly by their "
            "order, the first and the last among them, "
            + _POINTS_HELP.format(
                most=_MOST_POINTS, part="card", fewer=", or every point where the card has fewer"
            )
        ),
    )  # fmt: skip
    diagnosis.take(
        "--card-csv", metavar="FILE",
        help=_CSV_HELP.format(
            part="pump card", more="; every point of the card, without --card-points"
        ),
    )  # fmt: skip
    _for_every_command(diagnosis, with_units=True)

    kinematics = _command(
        program,
        commands,
        "unit",
        summary=(
            "the stroke of the pumping unit of a case and, over one turn of its crank, the "
            "motion that it gives the polished rod"
        ),
        example="rodlift unit well.toml --cycle-points 5",
        run=_unit,
        table=_table,
    )
    kinematics.take("case", metavar="CASE", help=_CASE_HELP)
    kinematics.take(
        "--cycle-points", type=_points, metavar="COUNT",
        help=(
            "how many crank angles the result has as one turn of the crank, equally spaced from "
            "the bottom of the stroke and back to it, with the position of the polished rod, "
            "its velocity and the torque factor at each, "
            + _POINTS_HELP.format(most=_MOST_POINTS, part="cycle", fewer="")
        ),
    )  # fmt: skip
    kinematics.take(
        "--cycle-csv", metavar="FILE",
        help=_CSV_HELP.format(part="cycle", more="; with --cycle-points"),
    )  # fmt: skip
    _for_every_command(kinematics, with_units=True)


def _at_an_intake_pressure(command: _Parser) -> None:
    """The options of a simulation at a pump intake pressure: that pressure, and the damping."""
    command.take(
        "--intake-pressure", **_quantity("pressure"), required=True,
        help="the pressure at the intake of the pump: " + _ABSOLUTE_HELP.format(example="4.6 MPa"),
    )  # fmt: skip
    command.take(
        "--damping-viscosity", **_quantity("viscosity"), required=True,
        help=_DAMPING_HELP,
    )  # fmt: skip
    command.take(
        "--discharge-pressure", **_quantity("pressure"),
        help=(
            "the pressure above the pump, in the tubing: "
            + _ABSOLUTE_HELP.format(example="11.8 MPa")
            + "; without it, that of a pressure traverse down the tubing from the wellhead "
            "pressure of the case"
        ),
    )  # fmt: skip
    command.take(
        "--fillage", **_fraction(),
        help=(
            "the fillage of a pump that fills partly, as in a pumped-off well: the part of "
            "the volume that the pump takes in, at the intake pressure, that is the fluid of "
            'the well, above 0 and up to 1, as in 0.5 or "50 %%"; the rest is gas at the '
            "intake pressure; without it, 1"
        ),
    )  # fmt: skip


def _cards(command: _Parser, cards: str) -> None:
    """The two options of the cards of a simulated pump: in the result, or in a file."""
    command.take(
        "--card-points", type=_points, metavar="COUNT",
        help=(
            f"how many points of the cycle the result has as {cards}, evenly by their order, "
            "the first and the last among them, "
            + _POINTS_HELP.format(
                most=_MOST_POINTS, part="cards", fewer=", or every point where the cycle has fewer"
            )
        ),
    )  # fmt: skip
    command.take(
        "--card-csv", metavar="FILE",
        help=_CSV_HELP.format(
            part="cards", more="; every point of the cycle, without --card-points"
        ),
    )  # fmt: skip


def _of_the_library(program: _Parser, commands: Any) -> None:
    """The commands that need no case: the methods and the conversion of a quantity."""
    listing = _command(
        program,
        commands,
        "methods",
        summary="the methods that are chosen by a name, with their sources",
        example="rodlift methods pressure_gradient",
        run=_methods,
        table=_methods_table,
    )
    listing.take(
        "kind", nargs="?", metavar="KIND",
        help=f"a kind of method, for its methods and their sources: {', '.join(KINDS)}",
    )  # fmt: skip
    listing.take("method", nargs="?", metavar="METHOD", help="one method of the kind")
    _for_every_command(listing, with_units=True)

    conversion = _command(
        program,
        commands,
        "convert",
        summary="a quantity in another unit of its kind",
        example='rodlift convert "2500 psi" --to MPa',
        run=_convert,
        table=_convert_table,
    )
    conversion.take(
        "quantity", type=_number_and_unit, metavar="QUANTITY",
        help='a number followed by its unit, as in "2500 psi"',
    )  # fmt: skip
    conversion.take("--to", required=True, metavar="UNIT", help="the unit of the result")
    conversion.take(
        "--kind", metavar="KIND",
        help=(
            "the kind of quantity, where the two units are converted in more than one way: "
            "temperature or temperature_difference for degC and degF"
        ),
    )  # fmt: skip
    _for_every_command(conversion)


def _of_a_case(program: _Parser, commands: Any) -> None:
    """The commands of a case file: its check and the schema of its format."""
    case = commands.add_parser(
        "case", help="a case file: check it, or describe the format",
        description="A case file: check it, or describe the format.",
    )  # fmt: skip
    of_case = case.add_subparsers(
        title="commands", metavar="COMMAND", required=True, parser_class=_Parser
    )
    check = _command(
        program,
        of_case,
        "case check",
        summary="whether a file is a valid case, with the place of what is wrong",
        example="rodlift case check well.toml",
        run=_case_check,
        table=_case_check_table,
    )
    check.take("case", metavar="CASE", help=_CASE_HELP)
    _for_every_command(check)
    schema = _command(
        program,
        of_case,
        "case schema",
        summary="the JSON Schema of the format of a case",
        example="rodlift case schema --output case.schema.json",
        run=_case_schema,
        table=_case_schema_table,
    )
    schema.take("--output", metavar="FILE", help="write the schema to this file, which is replaced")
    _for_every_command(schema)


def _of_the_server(commands: Any) -> None:
    """The command that starts the server for AI assistants, which computes nothing itself."""
    server = commands.add_parser(
        "mcp", help="the server for AI assistants, on the standard input and output",
        description=(
            "The server of rodlift for AI assistants, over the Model Context Protocol:\n"
            "the command rodlift-mcp. It speaks the protocol on its standard input and\n"
            "output, and an assistant starts it. It needs the SDK of the protocol:\n"
            'pip install "rodlift[mcp]".\n'
            f"{_SERVER_GUIDE}"
        ),
        epilog=(
            "The exit status is 0 when the assistant has closed the input, 2 for a\n"
            "command line that is refused, and 3 where the server cannot serve: the SDK\n"
            "is not installed, or the standard input or output is missing, is not a\n"
            "stream of bytes, or fails.\n"
            "example:\n"
            "  rodlift mcp"
        ),
    )  # fmt: skip
    server.set_defaults(command="mcp")


def parser() -> _Parser:
    """The parser of the program. Its ``commands`` are those that compute, by their names."""
    program = _Parser(
        prog="rodlift",
        description=(
            "Calculations of rodlift for a well written as a case: a file of TOML or\n"
            "of JSON with the fluid, the well, the inflow and the rod pump.\n"
            f"{GUIDE}"
        ),
        epilog=(
            "Every command has --help, with an example. A result is a short table, or\n"
            "one JSON object with --json. The exit status is 0 for a result that is ok,\n"
            "1 for a result with another status, 2 for an input that is refused, and 3\n"
            "where the result could not be written or rodlift has a defect."
        ),
    )
    program.add_argument("--version", action="version", version=f"rodlift {__version__}")
    commands = program.add_subparsers(
        title="commands", metavar="COMMAND", required=True, parser_class=_Parser
    )
    _of_the_fluid(program, commands)
    _of_flow(program, commands)
    _of_the_rod_pump(program, commands)
    _of_the_library(program, commands)
    _of_a_case(program, commands)
    _of_the_server(commands)
    return program


def _value(action: argparse.Action) -> Any:
    """What stands for the value of an option: its name, or its choices; nothing for a flag."""
    if not action.option_strings or action.nargs == 0:
        return None
    if action.choices is not None:
        return "{" + ",".join(action.choices) + "}"
    return action.metavar


def reference() -> dict[str, dict[str, Any]]:
    """Every command of the program as data: its summary, its arguments and its example.

    What the snapshot ``tests/cli.json`` holds and what the reference page of the
    documentation is written from. An argument has its name (``CASE``, ``--pressure``),
    the name of its value where it is an option that takes one, whether it is required,
    and its help.
    """
    return {
        name: {
            "summary": command.description,
            "arguments": [
                {
                    "name": action.option_strings[0] if action.option_strings else action.metavar,
                    "value": _value(action),
                    "required": action.required,
                    "help": action.help,
                }
                for action in command.arguments
            ],
            "example": command.example,
        }
        for name, command in parser().commands.items()
    }


# --------------------------------------------------------------------------- #
# The program
# --------------------------------------------------------------------------- #
def _line(text: str) -> str:
    """A text as one line of bounded length, for the standard error."""
    return bounded(" ".join(text.split()))


def _write(stream: TextIO | None, text: str) -> None:
    """Write a line to a stream, whatever characters the encoding of the stream has."""
    if stream is None:  # a standard stream that is closed: Python writes nothing to it either
        return
    try:
        stream.write(text + "\n")
    except UnicodeEncodeError:
        encoding = getattr(stream, "encoding", None) or "ascii"
        stream.write(text.encode(encoding, "backslashreplace").decode(encoding) + "\n")


def _give_up_the_output() -> None:
    """Point the standard output at nothing, when it takes no more.

    Python flushes the standard output again when it exits, and would then say of a
    closed pipe what the program has already dealt with. The recipe is that of the
    documentation of :mod:`signal`.
    """
    with contextlib.suppress(OSError, ValueError, AttributeError):
        nothing = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(nothing, sys.stdout.fileno())
        finally:
            os.close(nothing)


def _put(lines: Sequence[str] = ()) -> Exception | None:
    """Write lines to the standard output and flush it: the error that kept them out, if any.

    A reader that closed the output, as ``rodlift methods | head -1`` does, is no error.
    Flushing here puts a result before its warnings where both go to one pipe, and finds
    now what Python would find when it exits.
    """
    try:
        for line in lines:
            _write(sys.stdout, line)
        if sys.stdout is not None:
            sys.stdout.flush()
    except BrokenPipeError:
        _give_up_the_output()
    except (OSError, ValueError) as error:  # a full disk, a terminal that is gone, a closed file
        _give_up_the_output()
        return error
    return None


def _why(error: Exception) -> str:
    """The words of the system for an error of a file or of a stream."""
    return str(getattr(error, "strerror", None) or error)


def _answered(arguments: argparse.Namespace) -> dict[str, Any]:
    """Run the command, and give its answer as it is written, with everything that was said.

    What the library reports while the case is read, and a warning of Python that is not
    of rodlift, join what the calculation collected: none is lost, and none comes twice.
    """
    with warnings.catch_warnings(record=True) as caught, collect() as said:
        warnings.simplefilter("always")
        answer: Answer = arguments.run(arguments)
    others = (Diagnostic(each.category, str(each.message)) for each in caught)
    answer = dataclasses.replace(answer, warnings=distinct([*said, *answer.warnings, *others]))
    return answer.written(
        getattr(arguments, "units", None), given=getattr(arguments, "given", None)
    )


def _lines(arguments: argparse.Namespace, written: dict[str, Any]) -> tuple[list[str], list[str]]:
    """The lines of an answer for the standard output and for the standard error."""
    if arguments.json:
        return [json.dumps(written, allow_nan=False)], []
    lines: list[str] = arguments.table(written)
    if written["status"] != "ok":
        lines.insert(0, _line(f"status: {written['status']}: {written['message']}"))
    said = [
        _line(f"warning: {each['category']}: {each['message']}") for each in written["warnings"]
    ]
    return lines, said


def _where_it_can_be_said() -> contextlib.suppress:
    """For what goes to the standard error: one that takes no more changes no exit status."""
    return contextlib.suppress(OSError, ValueError)


def _error(arguments: argparse.Namespace, error: BaseException, message: str) -> None:
    """Say an error in one line of the standard error, after its traceback where it is asked.

    The line is written whatever became of the traceback, which a stream may refuse
    where it takes the line: a traceback has the text of the code, in any character.
    """
    if arguments.traceback and sys.stderr is not None:  # with no file, it would be printed
        with _where_it_can_be_said():
            traceback.print_exception(error, file=sys.stderr)
    with _where_it_can_be_said():
        _write(sys.stderr, f"rodlift {arguments.command}: error: {_line(message)}")


def main(argv: Sequence[str] | None = None) -> int:
    """Run the program ``rodlift`` with the arguments ``argv`` and return its exit status.

    Parameters
    ----------
    argv
        The arguments, without the name of the program. Those of the process by default.

    Returns
    -------
    int
        :data:`OK`, :data:`NOT_OK`, :data:`REFUSED` or :data:`FAILED`. The result goes
        to the standard output, and warnings and the line of an error to the standard
        error.
    """
    try:
        arguments = parser().parse_args(argv)
    except SystemExit as stop:  # of argparse: 0 after --help and --version, 2 for an error
        status = stop.code if isinstance(stop.code, int) else REFUSED
        kept_out = _put()  # the help or the version, which argparse wrote
        if kept_out is None or status != OK:
            return status
        with _where_it_can_be_said():
            reason = _line(f"the output could not be written: {_why(kept_out)}")
            _write(sys.stderr, f"rodlift: error: {reason}")
        return FAILED
    if arguments.command == "mcp":
        from rodlift.mcp import _start  # noqa: PLC0415 - the server, where it is asked for

        return _start("rodlift mcp")
    try:
        written = _answered(arguments)
        lines, said = _lines(arguments, written)
    except (InvalidInputError, OSError) as error:
        where = f"{error.filename}: " if isinstance(error, OSError) and error.filename else ""
        _error(arguments, error, f"{where}{_why(error)}")
        return REFUSED
    except Exception as error:  # whatever it is, the user gets one line and a status
        _error(
            arguments,
            error,
            f"{type(error).__name__}: {error}. This is a defect of rodlift: please report it "
            f"at {_ISSUES}, with the output of the same command with --traceback",
        )
        return FAILED
    kept_out = _put(lines)
    if kept_out is not None:
        _error(arguments, kept_out, f"the result could not be written: {_why(kept_out)}")
        return FAILED
    with _where_it_can_be_said():
        for line in said:
            _write(sys.stderr, line)
    return OK if written["status"] == "ok" else NOT_OK
