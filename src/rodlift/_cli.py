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
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import json
import math
import os
import sys
import traceback
import warnings
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from types import MappingProxyType
from typing import Any, Final, NoReturn, TextIO

import numpy as np

from rodlift import __version__, units
from rodlift._calculations import (
    Answer,
    Units,
    case_check,
    case_schema,
    convert,
    fluid_properties,
    methods,
)
from rodlift._catalogue import KINDS
from rodlift._data import bounded, listed, short
from rodlift._report import collect, distinct
from rodlift.case import Case, load, loads
from rodlift.exceptions import Diagnostic, InvalidInputError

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
_ISSUES: Final = "https://github.com/andrefellipe/rodlift/issues"
_STDIN: Final = "-"
_FIGURES: Final = 6
"""Significant figures of a number in a table. The JSON has every figure."""
_CONVERTED_FIGURES: Final = 10
"""Significant figures of ``rodlift convert``, whose table is one number."""


# --------------------------------------------------------------------------- #
# Arguments
# --------------------------------------------------------------------------- #
_NOT_A_QUANTITY: Final = (
    "a quantity must be a number followed by its unit, as in '150 psi', and not too large "
    "to be a number in the unit of the library, got {}"
)


def _quantity(kind: str) -> Callable[[str], float]:
    """The reader of an option that is a quantity of ``kind``, with its unit."""

    def read(text: str) -> float:
        try:
            with np.errstate(over="ignore", invalid="ignore"):  # refused below
                value = units.parse_quantity(text, kind=kind)
        except InvalidInputError as error:
            raise argparse.ArgumentTypeError(_line(str(error))) from None
        if not math.isfinite(value):
            raise argparse.ArgumentTypeError(_NOT_A_QUANTITY.format(short(text)))
        return value

    return read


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


# --------------------------------------------------------------------------- #
# The commands: what each one computes
# --------------------------------------------------------------------------- #
def _fluid(arguments: argparse.Namespace) -> Answer:
    return fluid_properties(
        _case(arguments.case), pressure=arguments.pressure, temperature=arguments.temperature
    )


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
    """One value of a result in a table: a quantity with its unit, a number, a name."""
    if isinstance(value, Mapping):  # a quantity: its value and its unit
        if value["value"] is None:
            return "-"
        return f"{_number(value['value'], figures)} {value['unit']}"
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


def _fluid_table(written: Mapping[str, Any]) -> list[str]:
    """The inputs, the result and the methods of the answer, each under its name."""
    blocks = {
        part: [[name, _shown(value)] for name, value in (written[part] or {}).items()]
        for part in ("inputs", "result", "methods")
    }
    width = max(len(name) for rows in blocks.values() for name, _ in rows)
    lines: list[str] = []
    for part, rows in blocks.items():
        if rows:
            lines.append(part)
            lines.extend(f"  {name.ljust(width)}  {text}" for name, text in rows)
    return lines


def _chosen(place: Mapping[str, Any]) -> str:
    text = f'{place["where"]}({place["argument"]}="{place["default"]}")'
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
    with_limits = all("inclination" in described for described in result["methods"].values())
    rows = [["method", *(("developed for", "inclination") if with_limits else ()), "sources"]]
    for name, described in result["methods"].items():
        row = [name]
        if with_limits:
            low, high = described["inclination"]["value"]
            unit = described["inclination"]["unit"]
            row += [described["developed_for"], f"{_number(low)} to {_number(high)} {unit}"]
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

    def take(self, *names: str, **keywords: Any) -> None:
        """Add an argument of the command, which :func:`reference` then lists."""
        self.arguments.append(self.add_argument(*names, **keywords))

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

    fluid = _command(
        program,
        commands,
        "fluid",
        summary="the properties of the fluid of a case at one pressure and temperature",
        example='rodlift fluid well.toml --pressure "150 bar" --temperature "80 degC"',
        run=_fluid,
        table=_fluid_table,
    )
    fluid.take("case", metavar="CASE", help=_CASE_HELP)
    fluid.take(
        "--pressure", type=_quantity("pressure"), required=True, metavar="QUANTITY",
        help='the absolute pressure with its unit, as in "150 bar", or a gauge one, "2000 psig"',
    )  # fmt: skip
    fluid.take(
        "--temperature", type=_quantity("temperature"), required=True, metavar="QUANTITY",
        help='the temperature with its unit, as in "80 degC"',
    )  # fmt: skip
    _for_every_command(fluid, with_units=True)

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
    return program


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
                    "value": action.metavar
                    if action.option_strings and action.nargs != 0
                    else None,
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
    return answer.written(getattr(arguments, "units", None))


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
