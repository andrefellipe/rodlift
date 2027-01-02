"""The command-line program ``rodlift``: its rules, its commands, and what they write.

The program is a function, ``rodlift._cli.main``, that takes the arguments and returns
the exit status. Most tests here call it in the process of the tests and compare what it
writes with the direct call of the library, to the last digit. A few run the installed
command and ``python -m rodlift`` as processes of their own.

The commands, their arguments, the JSON that they write and the exit statuses are public:
a script and an agent are written against them. ``tests/cli.json`` holds them, as
``tests/public_api.json`` holds the functions. After a deliberate change, update it with::

    UPDATE_CLI_SNAPSHOT=1 uv run pytest tests/test_cli.py

and commit it with the change, so the difference shows up in the review.
"""

from __future__ import annotations

import contextlib
import dataclasses
import errno
import importlib.metadata
import io
import json
import math
import os
import re
import runpy
import shlex
import shutil
import subprocess
import sys
import sysconfig
import warnings
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any, NamedTuple
from unittest import mock

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

import rodlift
from rodlift import _cli, units
from rodlift._calculations import Answer, Units, convert, fluid_properties, methods
from rodlift._catalogue import CITATIONS, KINDS, with_what_they_cite
from rodlift._cli import (
    EXIT_STATUSES,
    FAILED,
    GUIDE,
    NOT_OK,
    OK,
    REFUSED,
    main,
    parser,
    reference,
)
from rodlift._kinds import kind_of
from rodlift._report import report
from rodlift.case import FORMAT_VERSION, Case, load, loads, schema
from rodlift.exceptions import (
    ConvergenceWarning,
    Diagnostic,
    InvalidInputError,
    SimulationWarning,
    UnitsWarning,
)

ROOT = Path(__file__).parent.parent
SNAPSHOT = Path(__file__).with_name("cli.json")

WELL = """\
format_version = 1

[fluid]
api = 30.0
gas_sg = 0.7
gor = 60.0
water_cut = "10 %"

[well]
bottomhole_temperature = "70 degC"
surface_temperature = "25 degC"
wellhead_pressure = "0.5 MPa"
pipe = { type = "Pipe.vertical_well", depth = 1500.0, diameter = "2.441 in" }

[inflow]
type = "CompositeIPR.from_test"
reservoir_pressure = "15 MPa"
rate = "58 m3/d"
pressure = "9 MPa"
bubble_point = "12.233 MPa"
water_cut = "10 %"
"""
PUMPED = """\
format_version = 1

[fluid]
api = 30.0
gas_sg = 0.7
gor = 60.0
water_cut = "40 %"

[well]
bottomhole_temperature = "70 degC"
surface_temperature = "25 degC"
wellhead_pressure = "0.5 MPa"
pipe = { type = "Pipe.vertical_well", depth = 1500.0, diameter = "2.441 in" }

[inflow]
type = "CompositeIPR.from_test"
reservoir_pressure = "9 MPa"
rate = "20 m3/d"
pressure = "5 MPa"
bubble_point = "12.233 MPa"
water_cut = "40 %"

[rod_pump.rods]
polished_rod_diameter = "1.25 in"
sections = [
    { length = 600.0, diameter = "0.875 in" },
    { length = 900.0, diameter = "0.75 in" },
]

[rod_pump.tubing]
inner_diameter = "2.441 in"
outer_diameter = "2.875 in"
anchored = true

[rod_pump.pump]
plunger_diameter = "1.75 in"
dead_space = 0.5

[rod_pump.motion]
type = "PumpingUnit"
geometry = "class_i"
a = "111 in"
c = "96.05 in"
p = "114 in"
r = "37 in"
k = "151.34 in"
i = "96 in"
strokes_per_minute = 8.0
"""
"""The same well years later, with its rod pump: the well of the guide of the program."""
CARD = "position (m),load (N)\n" + "".join(
    f"{1.2 * (1.0 - math.cos(angle))!r},{30e3 + 12e3 * math.sin(angle)!r}\n"
    for angle in (2.0 * math.pi * point / 16 for point in range(16))
)
"""A measured card of sixteen points, equally spaced in time over one cycle."""
ROD_PUMP = ("pump", "simulate", "checks", "diagnose", "unit")
"""The commands of the rod pump, whose examples are of a well that has one."""
PRESSURE = units.to_si(150.0, "bar", kind="pressure")
TEMPERATURE = units.to_si(80.0, "degC", kind="temperature")
FLUID = ("fluid", "well.toml", "--pressure", "150 bar", "--temperature", "80 degC")
ANSWER = [
    "rodlift", "format_version", "command", "status", "inputs", "methods", "result", "warnings",
]  # fmt: skip
COMMANDS = list(reference())
SMALL = 15_000
"""Characters: half of what one agent reads of the output of a command, about 30 000."""


class Ran(NamedTuple):
    """What a run of the program gave."""

    status: int
    out: str
    err: str


@pytest.fixture(autouse=True)
def _without_colours(monkeypatch: pytest.MonkeyPatch) -> None:
    """The help of ``argparse`` as plain text, whatever the environment asks of Python 3.14."""
    monkeypatch.setenv("PYTHON_COLORS", "0")
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.delenv("FORCE_COLOR", raising=False)


@pytest.fixture
def run(capsys: pytest.CaptureFixture[str]) -> Callable[..., Ran]:
    """Run the program in this process: its exit status and what it wrote."""

    def ran(*arguments: str) -> Ran:
        status = main(arguments)
        written = capsys.readouterr()
        return Ran(status, written.out, written.err)

    return ran


@pytest.fixture
def well(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Case:
    """The case of ``well.toml``, a file of the working directory of the test.

    Beside it are ``pumped.toml``, the well with a rod pump, and ``card.csv``, a card.
    """
    (tmp_path / "well.toml").write_text(WELL, encoding="utf-8")
    (tmp_path / "pumped.toml").write_text(PUMPED, encoding="utf-8")
    (tmp_path / "card.csv").write_text(CARD, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return loads(WELL, "toml")


def with_a_rod_pump(command: str) -> None:
    """For a command of the rod pump, ``well.toml`` is the well with its pump, as in its example."""
    if command in ROD_PUMP:
        Path("well.toml").write_text(PUMPED, encoding="utf-8")


def strict(text: str) -> Any:
    """The data of a text of JSON, as a parser that knows no NaN and no Infinity reads it."""

    def refuse(name: str) -> Any:
        raise AssertionError(f"{name} is not JSON")

    return json.loads(text, parse_constant=refuse)


def one_line(text: str) -> str:
    """The text of a stream that has one line, without the end of the line."""
    assert text.endswith("\n"), text
    assert text.count("\n") == 1, text
    return text[:-1]


# --------------------------------------------------------------------------- #
# The program
# --------------------------------------------------------------------------- #
def test_the_version_is_that_of_the_package(run: Callable[..., Ran]) -> None:
    assert run("--version") == Ran(OK, f"rodlift {rodlift.__version__}\n", "")


def test_the_exit_statuses_are_four_numbers() -> None:
    assert (OK, NOT_OK, REFUSED, FAILED) == (0, 1, 2, 3)
    assert list(EXIT_STATUSES) == [OK, NOT_OK, REFUSED, FAILED]
    with pytest.raises(TypeError):
        EXIT_STATUSES[4] = "another"  # type: ignore[index]


@pytest.mark.parametrize("arguments", [(), ("case",), ("nothing",), ("fluid",)])
def test_a_command_line_without_its_command_is_refused_with_the_usage(
    arguments: tuple[str, ...], run: Callable[..., Ran]
) -> None:
    ran = run(*arguments)
    assert (ran.status, ran.out) == (REFUSED, "")
    assert ran.err.startswith("usage: rodlift ")
    assert ": error: " in ran.err.splitlines()[-1]


def test_the_help_of_the_program_names_the_commands_and_the_guide(run: Callable[..., Ran]) -> None:
    ran = run("--help")
    assert (ran.status, ran.err) == (OK, "")
    words = [
        "fluid", "traverse", "temperature", "inflow", "nodal",
        "pump", "simulate", "checks", "diagnose", "unit",
        "methods", "convert", "case", "mcp",
    ]  # fmt: skip
    # Each at the start of a line of its own, in this order. Python 3.11 writes a name as
    # long as temperature alone on its line, and its help on the next one.
    assert re.findall(r"^ {4}(\S+)", ran.out, flags=re.MULTILINE) == words
    assert GUIDE in ran.out
    # The commands that compute, which reference() has; mcp starts the server instead.
    assert list(dict.fromkeys(name.split()[0] for name in COMMANDS)) == words[:-1]
    assert re.search(r"^ {4}mcp +the server for AI assistants, on the standard", ran.out, re.M)
    of_case = run("case", "--help")
    assert (of_case.status, of_case.err) == (OK, "")
    assert "\n    check " in of_case.out
    assert "\n    schema " in of_case.out


def test_the_text_of_the_help_that_is_not_wrapped_fits_a_terminal() -> None:
    program = parser()
    for text in (program.description, program.epilog):
        assert text
        assert max(len(line) for line in text.splitlines()) <= 79


@pytest.mark.skipif(not (ROOT / "docs").is_dir(), reason="no docs folder")
def test_the_guide_that_the_help_names_is_a_page_of_the_documentation() -> None:
    site, _, page = GUIDE.partition("latest/")
    assert f"site_url: {site}\n" in (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    assert (ROOT / "docs" / f"{page.strip('/')}.md").is_file()


def test_rodlift_mcp_says_that_it_starts_the_server_and_takes_no_argument(
    run: Callable[..., Ran],
) -> None:
    """The server itself, which tests/test_mcp.py runs, is no command that computes."""
    helped = run("mcp", "--help")
    assert (helped.status, helped.err) == (OK, "")
    assert helped.out.startswith("usage: rodlift mcp [-h]\n")
    for said in (
        "over the Model Context Protocol:\nthe command rodlift-mcp.",
        'pip install "rodlift[mcp]"',
        "https://rodlift.andrefellipelabs.com/latest/mcp/",
        "and 3 where the server cannot serve",
    ):
        assert said in helped.out, said
    assert helped.out.endswith("\nexample:\n  rodlift mcp\n")
    assert max(len(line) for line in helped.out.splitlines()) <= 79
    assert "mcp" not in reference()
    refused = run("mcp", "--json")
    assert (refused.status, refused.out) == (REFUSED, "")
    assert refused.err.splitlines()[-1] == "rodlift: error: unrecognized arguments: --json"


@pytest.mark.usefixtures("well")
@pytest.mark.parametrize("name", COMMANDS)
def test_the_help_of_a_command_ends_with_an_example_that_runs(
    name: str, run: Callable[..., Ran]
) -> None:
    example = reference()[name]["example"]
    helped = run(*name.split(), "--help")
    assert (helped.status, helped.err) == (OK, "")
    assert helped.out.endswith(f"\nexample:\n  {example}\n")
    words = shlex.split(example)
    assert words[: 1 + len(name.split())] == ["rodlift", *name.split()]
    with_a_rod_pump(name)
    ran = run(*words[1:])
    assert (ran.status, ran.err) == (OK, "")
    assert ran.out


SHORT_OUTPUTS = [
    *(tuple(shlex.split(described["example"])[1:]) for described in reference().values()),
    ("methods",),
    *(("methods", kind) for kind in KINDS),
    (*FLUID, "--units", "field"),
]


@pytest.mark.usefixtures("well")
@pytest.mark.parametrize("arguments", SHORT_OUTPUTS, ids=" ".join)
def test_what_a_command_writes_is_small(
    arguments: tuple[str, ...], run: Callable[..., Ran]
) -> None:
    """Far below what an agent reads of a command, as a table and as JSON."""
    with_a_rod_pump(arguments[0])
    table = run(*arguments)
    assert table.status == OK
    assert len(table.out) + len(table.err) <= SMALL
    if arguments[:2] != ("case", "schema"):  # whose JSON is the schema itself, asked for
        assert len(run(*arguments, "--json").out) <= SMALL


def test_the_schema_is_too_long_for_a_default_output() -> None:
    """Why ``rodlift case schema`` writes a summary, and the schema where it is asked for."""
    assert len(json.dumps(schema())) > 30_000


# --------------------------------------------------------------------------- #
# Two forms of every result, in the units asked for
# --------------------------------------------------------------------------- #
def test_the_json_of_a_result_is_one_line_that_a_strict_parser_reads(
    well: Case, run: Callable[..., Ran]
) -> None:
    ran = run(*FLUID, "--json")
    assert (ran.status, ran.err) == (OK, "")
    text = one_line(ran.out)
    assert text.isascii()
    written = strict(text)
    assert list(written) == ANSWER
    assert written == fluid_properties(well, pressure=PRESSURE, temperature=TEMPERATURE).written()
    assert (written["rodlift"], written["format_version"]) == (rodlift.__version__, FORMAT_VERSION)
    assert (written["command"], written["status"], written["warnings"]) == ("fluid", "ok", [])


def test_the_json_is_ascii_whatever_characters_its_texts_have(
    well: Case, run: Callable[..., Ran]
) -> None:
    message = fluid_properties(well, pressure=PRESSURE, temperature=250.0).message
    assert message is not None
    assert "°" in message  # the correlation is written in the temperature in °F
    ran = run("fluid", "well.toml", "--pressure", "150 bar", "--temperature", "250 K", "--json")
    assert ran.out.isascii()
    assert "\\u00b0" in ran.out
    assert strict(ran.out)["message"] == message


def test_json_that_would_not_be_strict_is_a_defect_and_is_not_written(
    monkeypatch: pytest.MonkeyPatch, run: Callable[..., Ran]
) -> None:
    def with_a_number_that_json_has_not(_: object) -> dict[str, Any]:
        written = convert(1.0, "psi", "MPa").written()  # which leaves no such number
        return {**written, "result": {"value": float("nan"), "unit": "MPa"}}

    monkeypatch.setattr(_cli, "_answered", with_a_number_that_json_has_not)
    ran = run("convert", "1 psi", "--to", "MPa", "--json")
    assert (ran.status, ran.out) == (FAILED, "")
    assert ran.err.startswith("rodlift convert: error: ValueError: ")
    assert ran.err.count("\n") == 1


@pytest.mark.usefixtures("well")
def test_a_quantity_without_a_value_is_a_dash_in_the_table_and_null_in_the_json(
    run: Callable[..., Ran],
) -> None:
    # Below the bubble point the compressibility of the undersaturated oil has no value.
    arguments = ("fluid", "well.toml", "--pressure", "50 bar", "--temperature", "80 degC")
    result = strict(run(*arguments, "--json").out)["result"]
    assert result["bubble_point"]["value"] > units.to_si(50.0, "bar", kind="pressure")
    assert result["oil_compressibility"] == {"value": None, "unit": "1/Pa"}
    lines = [line.split() for line in run(*arguments).out.splitlines()]
    assert ["oil_compressibility", "-"] in lines
    in_field_units = run(*arguments, "--units", "field").out.splitlines()
    assert ["oil_compressibility", "-"] in [line.split() for line in in_field_units]


def test_the_numbers_of_a_fluid_are_those_of_the_library_to_the_last_digit(
    well: Case, run: Callable[..., Ran]
) -> None:
    assert well.fluid is not None
    direct = well.fluid.properties(PRESSURE, TEMPERATURE)
    result = strict(run(*FLUID, "--json").out)["result"]
    assert list(result) == [each.name for each in dataclasses.fields(direct)]
    for each in dataclasses.fields(direct):
        value, kind = result[each.name], kind_of(each)
        if kind is None:
            assert value == getattr(direct, each.name), each.name
        else:
            assert isinstance(kind, str)
            assert value == {
                "value": getattr(direct, each.name),
                "unit": units.UNITS_BY_KIND[kind][0],
            }, each.name


def test_the_table_of_a_fluid_has_the_numbers_of_the_json_with_six_figures(
    well: Case, run: Callable[..., Ran]
) -> None:
    assert well.fluid is not None
    direct = well.fluid.properties(PRESSURE, TEMPERATURE)
    ran = run(*FLUID)
    assert (ran.status, ran.err) == (OK, "")
    lines = ran.out.splitlines()
    fields = dataclasses.fields(direct)
    expected = [["inputs"], ["pressure", "1.5e+07", "Pa"], ["temperature", "353.15", "K"]]
    expected.append(["result"])
    for each in fields:
        kind = kind_of(each)
        unit = [] if kind is None else [units.UNITS_BY_KIND[str(kind)][0]]
        expected.append([each.name, format(getattr(direct, each.name), ".6g"), *unit])
    expected.append(["methods"])
    expected += [[name, method] for name, method in well.fluid.correlations.to_dict().items()]
    assert [line.split() for line in lines] == expected
    column = 2 + len("undersaturated_oil_viscosity") + 2
    for line in lines:
        if line.startswith(" "):
            assert line[:2] == "  ", line
            assert line[2] != " ", line
            assert (line[column - 1], line[column] != " ") == (" ", True), line


@pytest.mark.parametrize(
    "asked", ["field", "field,pressure=bar", "si,viscosity=cP,temperature=degC"]
)
def test_a_result_is_written_in_the_units_asked_for(
    asked: str, well: Case, run: Callable[..., Ran]
) -> None:
    direct = fluid_properties(well, pressure=PRESSURE, temperature=TEMPERATURE)
    ran = run(*FLUID, "--units", asked, "--json")
    assert (ran.status, ran.err) == (OK, "")
    assert strict(ran.out) == direct.written(Units.parse(asked))
    table = run(
        "fluid", "--units", asked, "well.toml", "--pressure=150 bar", "--temperature=80 degC"
    )
    assert table.status == OK
    lines = table.out.splitlines()
    block = lines[lines.index("result") + 1 : lines.index("methods")]
    shown = dict(line.split(None, 1) for line in block)
    result = strict(ran.out)["result"]
    assert list(shown) == list(result)
    for name, value in result.items():
        if isinstance(value, dict):
            assert shown[name] == f"{value['value']:.6g} {value['unit']}", name
        else:
            assert shown[name] == f"{value:.6g}", name


@pytest.mark.usefixtures("well")
def test_the_answer_repeats_an_input_as_it_was_given(run: Callable[..., Ran]) -> None:
    """158 °F was written as 158.00000000000006 (issue #425); the last of two options counts."""
    words = ("--pressure", "3 bar", "--pressure", " 230psig", "--temperature", "158 °F")
    ran = run(*FLUID[:2], *words, "--units", "field,pressure=psig", "--json")
    assert strict(ran.out)["inputs"] == {
        "pressure": {"value": 230.0, "unit": "psig"},
        "temperature": {"value": 158.0, "unit": "degF"},
    }


def test_oilfield_units_are_those_of_the_library(well: Case, run: Callable[..., Ran]) -> None:
    assert well.fluid is not None
    direct = well.fluid.properties(PRESSURE, TEMPERATURE)
    written = strict(run(*FLUID, "--units", "field", "--json").out)
    assert written["inputs"] == {
        "pressure": {"value": units.from_si(PRESSURE, "psi", kind="pressure"), "unit": "psi"},
        "temperature": {
            "value": units.from_si(TEMPERATURE, "degF", kind="temperature"),
            "unit": "degF",
        },
    }
    assert written["result"]["bubble_point"] == {
        "value": units.from_si(direct.bubble_point, "psi", kind="pressure"),
        "unit": "psi",
    }
    assert written["result"]["rs"] == {
        "value": units.from_si(direct.rs, "scf/STB", kind="gas_oil_ratio"),
        "unit": "scf/STB",
    }
    assert written["result"]["bo"] == direct.bo


# --------------------------------------------------------------------------- #
# The exit status, and what is refused
# --------------------------------------------------------------------------- #
NOT_A_QUANTITY = (
    "a quantity must be a number followed by its unit, as in '150 psi', and not too large to "
    "be a number in the unit of the library, got {}"
)
REFUSED_COMMAND_LINES = [
    (
        ("fluid", "well.toml", "--pressure", "150", "--temperature", "80 degC"),
        "rodlift fluid: error: argument --pressure: a quantity must be a number followed by its "
        "unit, as in '150 psi', got '150'",
    ),
    (
        ("fluid", "well.toml", "--pressure", "150 m", "--temperature", "80 degC"),
        "rodlift fluid: error: argument --pressure: unit must be a unit of pressure, one of Pa, "
        "kPa, MPa, bar, psi, atm, kgf/cm2, psig, barg, kPag, kgf/cm2g, got 'm', which is a unit "
        "of length",
    ),
    (
        ("fluid", "well.toml", "--pressure", "150 bar", "--temperature", "1e999 K"),
        f"rodlift fluid: error: argument --temperature: {NOT_A_QUANTITY.format(repr('1e999 K'))}",
    ),
    (
        ("fluid", "well.toml", "--pressure", "1e308 bar", "--temperature", "80 degC"),
        f"rodlift fluid: error: argument --pressure: {NOT_A_QUANTITY.format(repr('1e308 bar'))}",
    ),
    (
        (*FLUID, "--units", "metric"),
        "rodlift fluid: error: argument --units: units must be si or field, or kind=unit for one "
        "kind of quantity, with commas between them, got 'metric'",
    ),
    (
        ("convert", "2500", "--to", "MPa"),
        f"rodlift convert: error: argument QUANTITY: {NOT_A_QUANTITY.format(repr('2500'))}",
    ),
    (
        ("convert", "1e999 psi", "--to", "MPa"),
        f"rodlift convert: error: argument QUANTITY: {NOT_A_QUANTITY.format(repr('1e999 psi'))}",
    ),
    (
        ("convert", "nan psi", "--to", "MPa"),
        f"rodlift convert: error: argument QUANTITY: {NOT_A_QUANTITY.format(repr('nan psi'))}",
    ),
]


@pytest.mark.usefixtures("well")
@pytest.mark.parametrize(("arguments", "last"), REFUSED_COMMAND_LINES)
def test_a_command_line_that_is_refused_gets_the_usage_and_one_line(
    arguments: tuple[str, ...], last: str, run: Callable[..., Ran]
) -> None:
    ran = run(*arguments)
    assert (ran.status, ran.out) == (REFUSED, "")
    lines = ran.err.splitlines()
    assert lines[0].startswith(f"usage: rodlift {arguments[0]} ")
    assert lines[-1] == last


@pytest.mark.usefixtures("well")
@pytest.mark.parametrize(
    "arguments",
    [
        ("fluid", "well.toml", "--pres", "150 bar", "--temperature", "80 degC"),
        ("fluid", "well.toml", "--pressure", "150 bar"),
        (*FLUID, "--nothing"),
        (*FLUID, "more"),
        ("convert", "2500 psi"),
        ("convert", "2500 psi", "--to"),
        ("methods", "pump_card", "fourier", "more"),
        ("case", "check"),
        ("case", "schema", "more"),
    ],
    ids=" ".join,
)
def test_a_command_line_of_another_form_is_refused(
    arguments: tuple[str, ...], run: Callable[..., Ran]
) -> None:
    """In the words of ``argparse``, which change with the version of Python."""
    ran = run(*arguments)
    assert (ran.status, ran.out) == (REFUSED, "")
    assert ran.err.startswith("usage: rodlift ")
    assert ": error: " in ran.err.splitlines()[-1]


def test_a_long_command_line_is_refused_in_a_line_of_bounded_length(
    run: Callable[..., Ran],
) -> None:
    for arguments in (
        ("k" * 100_000,),
        ("fluid", "k" * 100_000),
        ("fluid", "well.toml", "--pressure", "9" * 100_000, "--temperature", "80 degC"),
        ("convert", "1 " + "k" * 100_000, "--to", "MPa"),
        ("convert", "1 psi", "--to", "k" * 100_000),
        ("methods", "k" * 100_000),
        ("methods", "pump_card", "k" * 100_000),
        ("case", "check", "k" * 100_000 + ".toml"),
        ("case", "schema", "--output", "k" * 100_000),
        (*FLUID, "--units", "k" * 100_000),
    ):  # fmt: skip
        ran = run(*arguments)
        assert (ran.status, ran.out) == (REFUSED, ""), arguments[:2]
        assert max(len(line) for line in ran.err.splitlines()) < 1200, arguments[:2]


def test_a_file_that_is_not_there_is_refused_in_one_line(
    tmp_path: Path, run: Callable[..., Ran]
) -> None:
    path = str(tmp_path / "nothing.toml")
    ran = run("case", "check", path)
    assert (ran.status, ran.out) == (REFUSED, "")
    assert one_line(ran.err).startswith(f"rodlift case check: error: {path}: ")
    fluid = run("fluid", path, "--pressure", "150 bar", "--temperature", "80 degC", "--json")
    assert (fluid.status, fluid.out) == (REFUSED, "")
    assert one_line(fluid.err).startswith(f"rodlift fluid: error: {path}: ")


def test_a_folder_in_the_place_of_the_file_is_refused_in_one_line(
    tmp_path: Path, run: Callable[..., Ran]
) -> None:
    folder = tmp_path / "folder.toml"
    folder.mkdir()
    ran = run("case", "check", str(folder))
    assert (ran.status, ran.out) == (REFUSED, "")
    assert one_line(ran.err).startswith(f"rodlift case check: error: {folder}: ")


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("well.txt", WELL),
        ("well.toml", WELL.replace("water_cut", "watercut", 1)),
        ("well.toml", WELL.replace('"10 %"', '"10 psi"', 1)),
        ("well.toml", WELL.replace("gor = 60.0", "gor = -60.0")),
        ("well.toml", WELL + "[fluid]\n"),
        ("well.json", "{"),
        ("well.json", '{"format_version": 2}'),
        ("well.toml", ""),
    ],
)
def test_a_file_that_is_no_case_is_refused_with_the_place_of_what_is_wrong(
    name: str, text: str, tmp_path: Path, run: Callable[..., Ran]
) -> None:
    """In the words of the reader of a case, after the name of the file."""
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    with pytest.raises(InvalidInputError) as refusal:
        load(path)
    assert str(refusal.value).startswith(f"{name}: ")
    ran = run("case", "check", str(path))
    assert ran == Ran(REFUSED, "", f"rodlift case check: error: {refusal.value}\n")
    as_json = run("case", "check", str(path), "--json")
    assert as_json == ran


def test_the_reader_says_where_a_name_is_wrong(tmp_path: Path, run: Callable[..., Ran]) -> None:
    path = tmp_path / "well.toml"
    path.write_text(WELL.replace("water_cut", "watercut"), encoding="utf-8")
    ran = run("case", "check", str(path))
    assert one_line(ran.err).startswith("rodlift case check: error: well.toml: fluid: ")
    assert "'watercut'" in ran.err
    assert "did you mean 'water_cut'?" in ran.err


@pytest.mark.usefixtures("well")
@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (
            ("fluid", "well.toml", "--pressure", "0 Pa", "--temperature", "80 degC"),
            "rodlift fluid: error: pressure (Pa, absolute) and temperature (K) must be positive",
        ),
        (
            ("fluid", "empty.toml", "--pressure", "150 bar", "--temperature", "80 degC"),
            "rodlift fluid: error: the case has no fluid, which the properties of a fluid needs",
        ),
        (
            ("methods", "flow"),
            f"rodlift methods: error: 'flow' is not a kind of method: there are {', '.join(KINDS)}",
        ),
        (
            ("methods", "solution_gor", "standng"),
            "rodlift methods: error: 'standng' is not a method of the kind solution_gor: did you "
            "mean 'standing'? there are standing, lasater, vazquez_beggs, glaso, "
            "kartoatmodjo_schmidt",
        ),
        (
            ("convert", "80 degC", "--to", "degF"),
            "rodlift convert: error: 'degC' to 'degF' is converted in one way as a temperature "
            "and in another as a temperature_difference: name the kind",
        ),
        (
            ("convert", "1 psi", "--to", "m"),
            "rodlift convert: error: 'psi' is a unit of pressure, pressure_difference and stress "
            "and 'm' is a unit of length: no kind of quantity has both",
        ),
        (
            ("convert", "1e308 MPa", "--to", "Pa"),
            "rodlift convert: error: 1e+308 MPa is too large a number to be written in Pa",
        ),
        (
            ("convert", "1 psi", "--to", "MPa", "--kind", "length"),
            "rodlift convert: error: unit must be a unit of length, one of m, mm, cm, ft, in, "
            "got 'psi', which is a unit of pressure, of pressure_difference and of stress",
        ),
    ],
)
def test_what_the_library_refuses_is_said_in_one_line_without_the_usage(
    arguments: tuple[str, ...], message: str, run: Callable[..., Ran]
) -> None:
    Path("empty.toml").write_text("format_version = 1\n", encoding="utf-8")
    assert run(*arguments) == Ran(REFUSED, "", message + "\n")
    assert run(*arguments, "--json") == Ran(REFUSED, "", message + "\n")


def test_a_result_that_is_not_ok_is_still_written_and_the_status_is_one(
    well: Case, run: Callable[..., Ran]
) -> None:
    arguments = ("fluid", "well.toml", "--pressure", "150 bar", "--temperature", "250 K")
    direct = fluid_properties(well, pressure=PRESSURE, temperature=250.0)
    assert direct.status == "out_of_correlation_domain"
    as_json = run(*arguments, "--json")
    assert (as_json.status, as_json.err) == (NOT_OK, "")
    written = strict(one_line(as_json.out))
    assert written == direct.written()
    assert list(written) == [*ANSWER[:4], "message", *ANSWER[4:]]
    assert (written["status"], written["result"]) == ("out_of_correlation_domain", None)
    table = run(*arguments)
    assert (table.status, table.err) == (NOT_OK, "")
    lines = table.out.splitlines()
    assert lines[0] == f"status: out_of_correlation_domain: {direct.message}"
    assert [line for line in lines if not line.startswith(" ")][1:] == ["inputs", "methods"]


def test_a_result_that_is_not_ok_comes_with_what_was_reported_before_it(
    well: Case, run: Callable[..., Ran]
) -> None:
    arguments = ("fluid", "well.toml", "--pressure", "2e9 Pa", "--temperature", "250 K")
    direct = fluid_properties(well, pressure=2.0e9, temperature=250.0)
    assert direct.status == "out_of_correlation_domain"
    assert [said.category for said in direct.warnings] == [UnitsWarning]
    said = f"warning: UnitsWarning: {direct.warnings[0].message}"
    table = run(*arguments)
    assert (table.status, table.err) == (NOT_OK, said + "\n")
    assert table.out.startswith("status: out_of_correlation_domain: ")
    as_json = run(*arguments, "--json")
    assert (as_json.status, as_json.err) == (NOT_OK, "")
    assert strict(as_json.out)["warnings"] == [
        {"category": "UnitsWarning", "message": direct.warnings[0].message}
    ]


def failing(*_: object, **__: object) -> Answer:
    msg = "what the program did not foresee"  # in words of the test: those of Python change
    raise LookupError(msg)


@pytest.mark.usefixtures("well")
def test_a_defect_of_rodlift_is_one_line_that_says_what_to_do_and_the_status_is_three(
    run: Callable[..., Ran], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_cli, "fluid_properties", failing)
    line = (
        "rodlift fluid: error: LookupError: what the program did not foresee. This is a "
        "defect of rodlift: please report it at https://github.com/andrefellipe/rodlift/issues, "
        "with the output of the same command with --traceback"
    )
    assert run(*FLUID) == Ran(FAILED, "", line + "\n")
    assert run(*FLUID, "--json") == Ran(FAILED, "", line + "\n")
    traced = run(*FLUID, "--traceback")
    assert (traced.status, traced.out) == (FAILED, "")
    assert traced.err.startswith("Traceback (most recent call last):\n")
    assert "in failing" in traced.err
    assert traced.err.endswith(f"LookupError: what the program did not foresee\n{line}\n")


def without_its_kind(*_: object) -> Answer:
    return methods(None, "standing")


def test_a_refusal_has_its_traceback_where_it_is_asked_for(run: Callable[..., Ran]) -> None:
    line = "rodlift methods: error: a method is named with its kind\n"
    with mock.patch.object(_cli, "methods", without_its_kind):
        assert run("methods") == Ran(REFUSED, "", line)
        traced = run("methods", "--traceback")
    assert (traced.status, traced.out) == (REFUSED, "")
    assert traced.err.startswith("Traceback (most recent call last):\n")
    assert traced.err.endswith(f"InvalidInputError: a method is named with its kind\n{line}")


def test_an_error_is_one_line_whatever_its_message(run: Callable[..., Ran]) -> None:
    def refuse(*_: object) -> Answer:
        raise InvalidInputError("first line\n  second line\n" + "k" * 5000)

    with mock.patch.object(_cli, "methods", refuse):
        ran = run("methods")
    line = one_line(ran.err)
    assert line.startswith("rodlift methods: error: first line second line kkk")
    assert 990 <= len(line) - len("rodlift methods: error: ") <= 1000
    assert " ... " in line
    assert line.endswith("kkk")


# --------------------------------------------------------------------------- #
# Warnings are part of the result
# --------------------------------------------------------------------------- #
OUTSIDE = ("fluid", "well.toml", "--pressure", "2e9 Pa", "--temperature", "350 K")


def test_with_the_table_the_warnings_go_to_the_standard_error_one_line_each(
    well: Case, run: Callable[..., Ran]
) -> None:
    direct = fluid_properties(well, pressure=2.0e9, temperature=350.0)
    assert len(direct.warnings) == 3
    ran = run(*OUTSIDE)
    assert ran.status == OK
    assert ran.err.splitlines() == [
        f"warning: {said.category.__name__}: {said.message}" for said in direct.warnings
    ]
    assert ran.err.startswith("warning: UnitsWarning: pressure = 2e+09 Pa is outside 5000-1e+09 Pa")
    assert "warning" not in ran.out
    assert ran.out.splitlines()[0] == "inputs"


def test_in_the_json_the_warnings_are_a_list_of_the_object(
    well: Case, run: Callable[..., Ran]
) -> None:
    direct = fluid_properties(well, pressure=2.0e9, temperature=350.0)
    ran = run(*OUTSIDE, "--json")
    assert (ran.status, ran.err) == (OK, "")
    assert strict(ran.out)["warnings"] == [
        {"category": said.category.__name__, "message": said.message} for said in direct.warnings
    ]
    assert [each["category"] for each in strict(ran.out)["warnings"]] == [
        "UnitsWarning", "CorrelationRangeWarning", "ConvergenceWarning",
    ]  # fmt: skip


def test_what_is_reported_while_the_case_is_read_is_a_warning_of_the_result(
    tmp_path: Path, run: Callable[..., Ran]
) -> None:
    path = tmp_path / "hot.toml"
    path.write_text(WELL.replace('"70 degC"', "2000.0"), encoding="utf-8")
    with pytest.warns(UnitsWarning) as direct:
        load(path)
    (said,) = direct
    assert str(said.message).startswith("bottomhole_temperature = 2000 K is outside 200-700 K")
    ran = run("case", "check", str(path))
    assert ran == Ran(
        OK,
        "valid: the case has fluid, well and inflow\n",
        f"warning: UnitsWarning: {said.message}\n",
    )
    as_json = run("fluid", str(path), "--pressure", "150 bar", "--temperature", "80 degC", "--json")
    assert (as_json.status, as_json.err) == (OK, "")
    assert strict(as_json.out)["warnings"] == [
        {"category": "UnitsWarning", "message": str(said.message)}
    ]


def noisy(*_: object) -> Answer:
    """A calculation that says everything twice, in each of the three ways."""
    for _again in range(2):
        report("reported outside the calculation", SimulationWarning)
        warnings.warn("a warning\nof Python", RuntimeWarning, stacklevel=1)
    said = Diagnostic(ConvergenceWarning, "collected by the calculation")
    again = Diagnostic(SimulationWarning, "reported outside the calculation")
    return Answer("methods", {"kinds": {}}, warnings=(said, again, said))


def test_no_warning_is_lost_and_none_is_written_twice(run: Callable[..., Ran]) -> None:
    with mock.patch.object(_cli, "methods", noisy):
        table = run("methods")
        as_json = run("methods", "--json")
    assert table == Ran(
        OK,
        "",
        "warning: SimulationWarning: reported outside the calculation\n"
        "warning: ConvergenceWarning: collected by the calculation\n"
        "warning: RuntimeWarning: a warning of Python\n",
    )
    assert (as_json.status, as_json.err) == (OK, "")
    assert strict(as_json.out)["warnings"] == [
        {"category": "SimulationWarning", "message": "reported outside the calculation"},
        {"category": "ConvergenceWarning", "message": "collected by the calculation"},
        {"category": "RuntimeWarning", "message": "a warning\nof Python"},
    ]


def test_the_program_leaves_the_warnings_of_the_process_as_they_were(
    run: Callable[..., Ran],
) -> None:
    filters = list(warnings.filters)
    with mock.patch.object(_cli, "methods", noisy):
        run("methods")
    assert warnings.filters == filters
    with pytest.warns(SimulationWarning, match="outside the program"):
        report("outside the program", SimulationWarning)


# --------------------------------------------------------------------------- #
# The case on the standard input
# --------------------------------------------------------------------------- #
AS_JSON = json.dumps(
    {
        "format_version": 1,
        "fluid": {"api": 30.0, "gas_sg": 0.7, "gor": 60.0, "water_cut": "10 %"},
        "well": {
            "bottomhole_temperature": "70 °C",
            "surface_temperature": "25 °C",
            "wellhead_pressure": "0.5 MPa",
            "pipe": {"type": "Pipe.vertical_well", "depth": 1500.0, "diameter": "2.441 in"},
        },
        "inflow": {
            "type": "CompositeIPR.from_test",
            "reservoir_pressure": "15 MPa",
            "rate": "58 m3/d",
            "pressure": "9 MPa",
            "bubble_point": "12.233 MPa",
            "water_cut": "10 %",
        },
    },
    ensure_ascii=False,
)


def test_a_case_is_read_from_the_standard_input_as_json(
    well: Case, run: Callable[..., Ran], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert loads(AS_JSON, "json") == well
    monkeypatch.setattr(sys, "stdin", io.StringIO(AS_JSON))
    assert run("case", "check", "-") == Ran(OK, "valid: the case has fluid, well and inflow\n", "")
    monkeypatch.setattr(sys, "stdin", io.StringIO(AS_JSON))
    from_stdin = run("fluid", "-", *FLUID[2:], "--json")
    assert from_stdin == run(*FLUID, "--json")


def test_the_standard_input_is_utf_8_whatever_the_system_says(
    well: Case, run: Callable[..., Ran], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The bytes are read: ``°`` in a unit is two bytes, and two letters in another encoding."""
    assert not AS_JSON.isascii()
    for start in (b"", b"\xef\xbb\xbf"):  # without and with a byte-order mark
        stream = io.TextIOWrapper(io.BytesIO(start + AS_JSON.encode("utf-8")), encoding="cp1252")
        monkeypatch.setattr(sys, "stdin", stream)
        assert run("fluid", "-", *FLUID[2:], "--json") == run(*FLUID, "--json")
    assert well.well is not None


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"\xff\xfe{}", "the standard input: the text of a case is UTF-8, and this is not"),
        (b"", None),
        (b"{", None),
        (WELL.encode("utf-8"), None),
        (b'{"format_version": 1, "fluid": {"api": "light"}}', None),
        pytest.param(b'{"format_version": %s}' % (b"9" * 1_000_000), None, id="a million digits"),
    ],
)
def test_a_standard_input_that_is_no_case_is_refused(
    data: bytes, message: str | None, run: Callable[..., Ran], monkeypatch: pytest.MonkeyPatch
) -> None:
    if message is None:
        with pytest.raises(InvalidInputError) as refusal:
            loads(data.decode("utf-8"), "json")
        message = f"the standard input: {refusal.value}"
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data), encoding="utf-8"))
    assert run("case", "check", "-") == Ran(REFUSED, "", f"rodlift case check: error: {message}\n")


def test_a_standard_input_that_is_closed_is_refused(
    run: Callable[..., Ran], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "stdin", None)
    assert run("case", "check", "-") == Ran(
        REFUSED,
        "",
        "rodlift case check: error: the standard input is closed, and - reads the case from it\n",
    )


# --------------------------------------------------------------------------- #
# An output that cannot be written
# --------------------------------------------------------------------------- #
def test_a_character_that_the_terminal_does_not_have_is_written_by_its_number(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kind = next(
        kind
        for kind, entry in KINDS.items()
        if any(not CITATIONS[key].isascii() for keys in entry.sources.values() for key in keys)
    )
    written = io.BytesIO()
    # The ends of the lines are not what is tested: on Windows a text stream writes its own.
    terminal = io.TextIOWrapper(written, encoding="ascii", newline="\n")
    monkeypatch.setattr(sys, "stdout", terminal)
    status = main(["methods", kind])
    terminal.flush()
    text = written.getvalue().decode("ascii")
    assert status == OK
    assert text.startswith(f"{kind}: {KINDS[kind].what}\n")
    assert "\\x" in text or "\\u" in text
    result = methods(kind).written()["result"]
    assert text.count("\n") == len(
        _cli._methods_table({"inputs": {"kind": kind}, "result": result})
    )


@pytest.mark.skipif(sys.platform == "win32", reason="a closed pipe is another error on Windows")
def test_a_reader_that_stops_reading_is_no_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """As ``rodlift methods | head -1``: nothing on the standard error, at the exit either."""
    read_end, write_end = os.pipe()
    os.close(read_end)
    with os.fdopen(write_end, "w", encoding="utf-8") as stream:
        monkeypatch.setattr(sys, "stdout", stream)
        status = main(["methods"])
        # The stream now writes to nothing: closing it, as the exit of Python does, flushes
        # what is left in it without an error.
    assert status == OK
    assert capsys.readouterr().err == ""


class Full(io.StringIO):
    """A stream on a disk that is full."""

    def write(self, text: str) -> int:
        raise OSError(errno.ENOSPC, "No space left on device")


def test_a_result_that_cannot_be_written_is_a_failure_of_the_program(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    line = "rodlift methods: error: the result could not be written: No space left on device\n"
    monkeypatch.setattr(sys, "stdout", Full())
    assert main(["methods"]) == FAILED
    assert capsys.readouterr().err == line
    assert main(["methods", "--json", "--traceback"]) == FAILED
    traced = capsys.readouterr().err
    assert traced.startswith("Traceback (most recent call last):\n")
    assert traced.endswith(f"OSError: [Errno {errno.ENOSPC}] No space left on device\n{line}")


class Gone(io.StringIO):
    """A stream whose reader has gone."""

    def write(self, text: str) -> int:
        raise BrokenPipeError(errno.EPIPE, "Broken pipe")


@pytest.mark.usefixtures("well")
def test_a_standard_error_that_takes_no_more_changes_no_exit_status(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "stderr", Gone())
    assert main(list(OUTSIDE)) == OK  # its three warnings cannot be written
    assert capsys.readouterr().out.startswith("inputs\n")
    assert main(["methods", "flow"]) == REFUSED
    assert main(["methods", "flow", "--traceback"]) == REFUSED
    monkeypatch.setattr(sys, "stderr", None)
    assert main(list(OUTSIDE)) == OK
    assert main(["methods", "flow", "--traceback"]) == REFUSED
    closed = io.StringIO()
    closed.close()
    monkeypatch.setattr(sys, "stderr", closed)
    assert main(list(OUTSIDE)) == OK
    assert main(["methods", "flow"]) == REFUSED
    assert main(["methods", "flow", "--traceback"]) == REFUSED
    out = capsys.readouterr().out
    assert out.count("inputs\n") == 2
    assert "Traceback" not in out  # with no standard error, a traceback is not written at all
    assert "error" not in out


@pytest.mark.parametrize(
    "refused",
    [(), ("fluid",), ("fluid", "-", "--bogus"), ("case", "check"), ("mcp", "--bogus"), ("no",)],
    ids=" ".join,
)
def test_a_refused_command_line_without_a_standard_error_writes_nothing(
    refused: tuple[str, ...], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """argparse would write the usage on the standard output, where a program reads a result."""
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm")  # with colours, for which argparse asks the stream
    closed = io.StringIO()
    closed.close()
    for error in (None, closed):
        monkeypatch.setattr(sys, "stderr", error)
        assert main(list(refused)) == REFUSED
        assert capsys.readouterr().out == ""


def not_in_ascii(*_: object, **__: object) -> Answer:
    msg = "o que o programa não previu"
    raise LookupError(msg)


@pytest.mark.usefixtures("well")
def test_a_traceback_that_cannot_be_written_leaves_the_line_of_the_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The traceback has the text of the code, and this stream takes ASCII and nothing else:
    # the traceback stops where it meets another character, and the line is still written.
    monkeypatch.setattr(_cli, "fluid_properties", not_in_ascii)
    raw = io.BytesIO()
    strict_ascii = io.TextIOWrapper(raw, encoding="ascii", errors="strict")
    monkeypatch.setattr(sys, "stderr", strict_ascii)
    assert main([*FLUID, "--traceback"]) == FAILED
    strict_ascii.flush()
    said = raw.getvalue().decode("ascii").splitlines()
    assert said[0] == "Traceback (most recent call last):"
    assert said[-1] == (
        "rodlift fluid: error: LookupError: o que o programa n\\xe3o previu. This is a defect "
        "of rodlift: please report it at https://github.com/andrefellipe/rodlift/issues, with "
        "the output of the same command with --traceback"
    )
    assert not any("LookupError: o que" in line for line in said[:-1])  # it stopped before


class FullAtTheEnd(io.StringIO):
    """A stream on a disk that is full, which says so when what was written is flushed."""

    def flush(self) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")


@pytest.mark.parametrize("arguments", [("--help",), ("--version",), ("fluid", "--help")])
def test_help_that_cannot_be_written_is_a_failure_of_the_program(
    arguments: tuple[str, ...], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "stdout", FullAtTheEnd())
    assert main(list(arguments)) == FAILED
    assert capsys.readouterr().err == (
        "rodlift: error: the output could not be written: No space left on device\n"
    )


def test_a_command_line_that_is_refused_keeps_its_status_whatever_the_output(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "stdout", FullAtTheEnd())
    assert main(["fluid"]) == REFUSED
    assert capsys.readouterr().err.splitlines()[-1].startswith("rodlift fluid: error: ")
    monkeypatch.setattr(sys, "stderr", None)
    assert main(["--version"]) == FAILED  # and nothing can say why


def test_a_standard_output_that_is_a_closed_file_is_a_failure_and_no_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    closed = (tmp_path / "out.txt").open("w", encoding="utf-8")
    closed.close()
    with pytest.raises(ValueError, match="closed file") as told:
        closed.write("anything")
    why = str(told.value)  # in the words of Python
    monkeypatch.setattr(sys, "stdout", closed)
    assert main(["convert", "2500 psi", "--to", "MPa"]) == FAILED
    assert capsys.readouterr().err == (
        f"rodlift convert: error: the result could not be written: {why}\n"
    )
    for arguments in (["--version"], ["--help"], ["case", "schema", "--help"]):
        assert main(arguments) == FAILED
        assert capsys.readouterr().err == (
            f"rodlift: error: the output could not be written: {why}\n"
        )
    assert main(["fluid"]) == REFUSED  # the standard error is there, and has the refusal
    assert capsys.readouterr().err.splitlines()[-1].startswith("rodlift fluid: error: ")
    monkeypatch.setattr(sys, "stderr", closed)
    assert main(["fluid"]) == REFUSED
    assert main(["--version"]) == FAILED
    assert main(["convert", "2500 psi", "--to", "MPa"]) == FAILED
    assert (tmp_path / "out.txt").read_text(encoding="utf-8") == ""


def test_a_standard_output_that_is_closed_gets_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "stdout", None)
    assert main(["convert", "2500 psi", "--to", "MPa"]) == OK
    assert capsys.readouterr().err == ""


# --------------------------------------------------------------------------- #
# rodlift methods
# --------------------------------------------------------------------------- #
def test_the_kinds_of_method_are_listed_with_their_methods(run: Callable[..., Ran]) -> None:
    ran = run("methods")
    assert (ran.status, ran.err) == (OK, "")
    blocks = ran.out.rstrip("\n").split("\n\n")
    assert len(blocks) == len(KINDS)
    for block, (kind, entry) in zip(blocks, KINDS.items(), strict=True):
        lines = block.splitlines()
        assert lines[0] == f"{kind}: {entry.what}"
        assert lines[-1] == f"  methods: {', '.join(entry.names)}"
        assert len(lines) == 2 + len(entry.uses)
        assert all(line.startswith("  chosen in rodlift.") for line in lines[1:-1])
    assert (
        '  chosen in rodlift.pvt.Correlations(solution_gor="standing"), in a case '
        "fluid.correlations.solution_gor\n"
    ) in ran.out
    assert strict(run("methods", "--json").out) == methods().written()


def test_the_methods_of_a_kind_come_in_a_table_with_their_references(
    run: Callable[..., Ran],
) -> None:
    ran = run("methods", "pressure_gradient")
    assert (ran.status, ran.err) == (OK, "")
    head, table, references = ran.out.rstrip("\n").split("\n\n")
    entry = KINDS["pressure_gradient"]
    assert head.splitlines()[0] == f"pressure_gradient: {entry.what}"
    rows = table.splitlines()
    assert [row.split()[0] for row in rows[1:]] == list(entry.names)
    cells = [re.split(" {2,}", row) for row in rows]
    assert cells[0] == ["method", "developed for", "inclination", "sources"]
    assert cells[1 + entry.names.index("hagedorn_brown")] == [
        "hagedorn_brown",
        "upward flow in vertical wells",
        "0.785398 to 1.5708 rad",
        "HagedornBrown1965, BrillMukherjee1999",
    ]
    for column in range(4):  # every column starts at one place, two spaces after the widest text
        starts = {row.index(cell[column]) for row, cell in zip(rows, cells, strict=True)}
        assert len(starts) == 1, column
    cited = list(with_what_they_cite(key for keys in entry.sources.values() for key in keys))
    listed_references = references.splitlines()
    assert listed_references[0] == "references"
    assert [line.split()[0] for line in listed_references[1:]] == cited
    assert all(
        line == f"  {key.ljust(max(map(len, cited)))}  {CITATIONS[key]}"
        for line, key in zip(listed_references[1:], cited, strict=True)
    )
    assert strict(run("methods", "pressure_gradient", "--json").out) == (
        methods("pressure_gradient").written()
    )


def test_the_inflow_relationships_come_with_what_each_is_for(run: Callable[..., Ran]) -> None:
    ran = run("methods", "inflow_relationship")
    assert (ran.status, ran.err) == (OK, "")
    head, table, _ = ran.out.rstrip("\n").split("\n\n")
    assert head.splitlines()[1:] == [  # a place without a default
        "  chosen in rodlift.case.Case(inflow), in a case inflow.type",
        "  chosen in rodlift.nodal.operating_point(inflow)",
        "  chosen in rodlift.nodal.rod_pump_operating_point(inflow)",
    ]
    cells = [re.split(" {2,}", row) for row in table.splitlines()]
    assert cells[0] == ["method", "developed for", "sources"]
    entry = KINDS["inflow_relationship"]
    assert cells[1:] == [
        [name, entry.developed_for[name], ", ".join(entry.sources[name])] for name in entry.names
    ]


def test_an_inclination_is_written_in_the_unit_asked_for(run: Callable[..., Ran]) -> None:
    ran = run("methods", "pressure_gradient", "hagedorn_brown", "--units", "angle=deg")
    assert (ran.status, ran.err) == (OK, "")
    assert "  upward flow in vertical wells  45 to 90 deg  HagedornBrown1965" in ran.out
    in_field = run("methods", "pressure_gradient", "hagedorn_brown", "--units", "field", "--json")
    assert strict(in_field.out) == methods("pressure_gradient", "hagedorn_brown").written(
        Units("field")
    )


def test_one_method_comes_with_its_references_and_one_without_sources_with_none(
    run: Callable[..., Ran],
) -> None:
    ran = run("methods", "solution_gor", "standing")
    assert ran.out.endswith(
        "\n\nmethod    sources\nstanding  Standing1947\n\nreferences\n"
        f"  Standing1947  {CITATIONS['Standing1947']}\n"
    )
    holdup = run("methods", "liquid_holdup", "minami_brill")  # its source cites two more
    assert holdup.out.endswith(
        "\n\nmethod        sources\nminami_brill  MinamiBrill1987\n\nreferences\n"
        f"  MinamiBrill1987  {CITATIONS['MinamiBrill1987']}\n"
        f"  Garcia2005       {CITATIONS['Garcia2005']}\n"
        f"  Mathure2010      {CITATIONS['Mathure2010']}\n"
    )
    without = run("methods", "liquid_viscosity", "volumetric")
    assert (without.status, without.err) == (OK, "")
    assert without.out.endswith("\n\nmethod      sources\nvolumetric  -\n")
    assert "references" not in without.out
    assert strict(run("methods", "liquid_viscosity", "volumetric", "--json").out) == (
        methods("liquid_viscosity", "volumetric").written()
    )


# --------------------------------------------------------------------------- #
# rodlift convert
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("arguments", "shown", "kind"),
    [
        (("2500 psi", "--to", "MPa"), "17.23689323 MPa", "pressure"),
        (("2500psi", "--to", "MPa"), "17.23689323 MPa", "pressure"),
        (("80 degC", "--to", "degF", "--kind", "temperature"), "176 degF", "temperature"),
        (
            ("80 degC", "--to", "degF", "--kind", "temperature_difference"),
            "144 degF",
            "temperature_difference",
        ),
        (("60 °C", "--to", "K", "--kind", "temperature"), "333.15 K", "temperature"),
        (("-5 degC", "--to", "degF", "--kind=temperature"), "23 degF", "temperature"),
        (("2.441 in", "--to", "mm"), "62.0014 mm", "length"),
        (("35 %", "--to", "1"), "0.35 1", "fraction"),
        (("1 MPa", "--to", "psi", "--kind", "stress"), "145.0377377 psi", "stress"),
    ],
)
def test_a_quantity_is_converted_as_the_library_converts_it(
    arguments: tuple[str, ...], shown: str, kind: str, run: Callable[..., Ran]
) -> None:
    assert run("convert", *arguments) == Ran(OK, shown + "\n", "")
    number, unit = _cli._number_and_unit(arguments[0])
    to = arguments[2]
    through = units.from_si(units.to_si(number, unit, kind=kind), to, kind=kind)
    assert shown == f"{through:.10g} {to}"
    as_json = run("convert", *arguments, "--json")
    assert (as_json.status, as_json.err) == (OK, "")
    written = strict(one_line(as_json.out))
    assert written == convert(number, unit, to, kind=kind).written()
    assert written["result"] == {"value": through, "unit": to}
    assert written["inputs"] == {"value": {"value": number, "unit": unit}, "kind": kind}


# --------------------------------------------------------------------------- #
# rodlift case
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("text", "said", "parts"),
    [
        (WELL, "valid: the case has fluid, well and inflow", ["fluid", "well", "inflow"]),
        (WELL.partition("[inflow]")[0], "valid: the case has fluid and well", ["fluid", "well"]),
        ("format_version = 1\n", "valid: the case has no part", []),
        (WELL.partition("[well]")[0], "valid: the case has fluid", ["fluid"]),
    ],
)
def test_a_valid_case_says_which_parts_it_has(
    text: str, said: str, parts: list[str], tmp_path: Path, run: Callable[..., Ran]
) -> None:
    path = tmp_path / "well.toml"
    path.write_text(text, encoding="utf-8")
    assert run("case", "check", str(path)) == Ran(OK, said + "\n", "")
    as_json = run("case", "check", str(path), "--json")
    assert (as_json.status, as_json.err) == (OK, "")
    assert strict(as_json.out)["result"] == {"parts": parts}
    assert strict(as_json.out)["command"] == "case check"


def test_a_case_of_json_is_checked_as_one_of_toml(tmp_path: Path, run: Callable[..., Ran]) -> None:
    path = tmp_path / "well.json"
    path.write_text(AS_JSON, encoding="utf-8")
    assert run("case", "check", str(path)) == Ran(
        OK, "valid: the case has fluid, well and inflow\n", ""
    )


def test_the_schema_is_described_in_a_few_lines(run: Callable[..., Ran]) -> None:
    ran = run("case", "schema")
    assert (ran.status, ran.err) == (OK, "")
    assert ran.out.splitlines() == [
        "title           A well as data for rodlift",
        "dialect         https://json-schema.org/draft/2020-12/schema",
        f"format_version  {FORMAT_VERSION}",
        "parts           fluid, well, inflow, rod_pump, options",
        f"definitions     {len(schema()['$defs'])}",
        "the schema itself: --output FILE writes it to a file, and --json to the standard output",
    ]
    assert [each.name for each in dataclasses.fields(Case)] == [
        "fluid", "well", "inflow", "rod_pump", "options",
    ]  # fmt: skip


def test_the_schema_is_written_where_it_is_asked_for(
    tmp_path: Path, run: Callable[..., Ran]
) -> None:
    as_json = run("case", "schema", "--json")
    assert (as_json.status, as_json.err) == (OK, "")
    written = strict(one_line(as_json.out))
    assert written["result"] == schema()
    assert (written["command"], written["inputs"]) == ("case schema", {})
    path = tmp_path / "case.schema.json"
    path.write_text("what was there", encoding="utf-8")
    ran = run("case", "schema", "--output", str(path))
    assert (ran.status, ran.err) == (OK, "")
    assert ran.out.splitlines()[-1] == f"the schema is written to {path}"
    assert len(ran.out.splitlines()) == 6
    text = json.dumps(schema(), indent=2) + "\n"
    assert path.read_bytes() == text.encode("utf-8")  # the same bytes on every system
    assert json.loads(text) == schema()
    both = strict(run("case", "schema", "--output", str(path), "--json").out)
    assert (both["inputs"], both["result"]) == ({"output": str(path)}, schema())


def test_a_schema_that_cannot_be_written_is_refused(
    tmp_path: Path, run: Callable[..., Ran]
) -> None:
    path = str(tmp_path / "no such folder" / "case.schema.json")
    ran = run("case", "schema", "--output", path)
    assert (ran.status, ran.out) == (REFUSED, "")
    assert one_line(ran.err).startswith(f"rodlift case schema: error: {path}: ")


def test_a_name_that_no_file_can_have_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, run: Callable[..., Ran]
) -> None:
    monkeypatch.chdir(tmp_path)
    ran = run("case", "schema", "--output", "a\x00b")
    assert (ran.status, ran.out) == (REFUSED, "")
    assert one_line(ran.err).startswith(
        "rodlift case schema: error: --output takes the name of a file, got 'a\\x00b': "
    )
    assert list(tmp_path.iterdir()) == []


def test_the_schema_is_not_written_to_a_file_named_as_the_standard_input_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, run: Callable[..., Ran]
) -> None:
    monkeypatch.chdir(tmp_path)
    for arguments in (("--output", "-"), ("--output=-",), ("--output", "-", "--json")):
        ran = run("case", "schema", *arguments)
        assert (ran.status, ran.out) == (REFUSED, "")
        assert one_line(ran.err) == (
            "rodlift case schema: error: --output takes the name of a file, and - is not one: "
            "with --json the schema goes to the standard output, as the result of the object"
        )
    assert list(tmp_path.iterdir()) == []


# --------------------------------------------------------------------------- #
# The commands and what they write, held as the public API is
# --------------------------------------------------------------------------- #
DOWN = ("traverse", "well.toml", "--liquid-rate", "50 m3/d", "--pressure", "0.5 MPa")
POINT = ("pump", "pumped.toml", "--damping-viscosity", "5 mPa.s")
AT_THE_PUMP = ("pumped.toml", "--intake-pressure", "4.6 MPa", "--damping-viscosity", "5 mPa.s")
DIAGNOSIS = (
    "diagnose", "pumped.toml", "card.csv", "--strokes-per-minute", "8 spm",
    "--discharge-pressure", "11.8 MPa",
)  # fmt: skip
FORMS: dict[str, list[tuple[str, ...]]] = {
    "fluid": [
        FLUID,
        ("fluid", "well.toml", "--pressure", "150 bar", "--temperature", "250 K"),
        ("fluid", "well.toml", "--pressure", "2e9 Pa", "--temperature", "350 K"),
    ],
    "traverse": [
        (*DOWN, "--start", "outlet"),
        (*DOWN, "--start", "outlet", "--profile-points", "3"),
        (*DOWN, "--start", "outlet", "--profile-csv", "profile.csv"),
        (*DOWN, "--start", "inlet"),  # which runs out of pressure on its way up
    ],
    "temperature": [
        ("temperature", "well.toml"),
        (
            "temperature",
            "well.toml",
            "--profile-points",
            "3",
            "--liquid-rate",
            "50 m3/d",
            "--temperature-model",
            "shiu_beggs",
        ),
        ("temperature", "well.toml", "--profile-points", "3", "--profile-csv", "profile.csv"),
    ],
    "inflow": [
        ("inflow", "well.toml"),
        ("inflow", "well.toml", "--pressure", "12 MPa", "--curve-points", "3"),
        (
            "inflow",
            "well.toml",
            "--rate",
            "30 m3/d",
            "--curve-points",
            "3",
            "--curve-csv",
            "curve.csv",
        ),
    ],
    "nodal": [
        ("nodal", "well.toml"),
        ("nodal", "well.toml", "--curves"),
        ("nodal", "well.toml", "--curves-csv", "curves.csv"),
    ],
    "pump": [
        (*POINT,),
        (
            *POINT,
            "--plunger-clearance",
            "0.004 in",
            "--plunger-length",
            "48 in",
            "--card-points",
            "3",
        ),
        (*POINT, "--card-csv", "cards.csv"),
        # Which pumps the well off: the pump fills partly, and at 8 MPa its gas would make
        # the well flow, so that the point has no fillage.
        (*POINT, "--minimum-intake-pressure", "6 MPa"),
        (*POINT, "--minimum-intake-pressure", "8 MPa"),
    ],
    "simulate": [
        ("simulate", *AT_THE_PUMP),
        ("simulate", *AT_THE_PUMP, "--card-points", "3"),
        ("simulate", *AT_THE_PUMP, "--card-csv", "cards.csv"),
    ],
    "checks": [
        ("checks", *AT_THE_PUMP),
        ("checks", *AT_THE_PUMP, "--unit-rating", "C-228D-213-86", "--torque-points", "3"),
        (
            "checks",
            *AT_THE_PUMP,
            "--counterbalance-moment",
            "50 kN.m",
            "--torque-csv",
            "torque.csv",
        ),
    ],
    "diagnose": [
        (*DIAGNOSIS,),
        (*DIAGNOSIS, "--card-points", "3"),
        (*DIAGNOSIS, "--card-csv", "pump_card.csv"),
    ],
    "unit": [
        ("unit", "pumped.toml"),
        ("unit", "pumped.toml", "--cycle-points", "3"),
        ("unit", "pumped.toml", "--cycle-points", "3", "--cycle-csv", "cycle.csv"),
    ],
    "methods": [
        ("methods",),
        ("methods", "pressure_gradient"),
        ("methods", "solution_gor"),
        ("methods", "solution_gor", "standing"),
    ],
    "convert": [("convert", "2500 psi", "--to", "MPa")],
    "case check": [("case", "check", "well.toml")],
    "case schema": [("case", "schema")],
}
"""The command lines whose JSON the snapshot holds, by its form."""

OPEN = ("result/kinds", "result/methods", "result/references")
"""Places of an answer where the names are data, kinds, methods and references: one form each."""


def form(value: Any, place: str = "") -> Any:
    """The form of a value of JSON: its keys, and for each the kind of thing that it is."""
    if isinstance(value, dict):
        if set(value) == {"value", "unit"}:
            return f"quantity in {value['unit']}"
        if place in OPEN:
            return {"<name>": distinct_forms(value.values())}
        return {name: form(item, f"{place}/{name}".strip("/")) for name, item in value.items()}
    if isinstance(value, list):
        return distinct_forms(value)
    if value is None:
        return "nothing"
    return {bool: "true or false", int: "whole number", float: "number", str: "text"}[type(value)]


def distinct_forms(values: Iterable[Any]) -> list[Any]:
    """The forms of the values of a list, each form once."""
    forms: list[Any] = []
    for value in values:
        if (found := form(value)) not in forms:
            forms.append(found)
    return forms


def test_the_form_of_json_keeps_names_and_kinds_and_drops_values() -> None:
    value = {
        "result": {
            "bo": 1.2,
            "rs": {"value": 60.0, "unit": "m3/m3"},
            "parts": ["a", "b"],
            "methods": {"standing": {"sources": ["Standing1947"]}, "glaso": {"sources": []}},
        },
        "methods": {"solution_gor": "standing"},
        "count": 3,
        "flag": True,
        "message": None,
    }
    assert form(value) == {
        "result": {
            "bo": "number",
            "rs": "quantity in m3/m3",
            "parts": ["text"],
            "methods": {"<name>": [{"sources": ["text"]}, {"sources": []}]},
        },
        "methods": {"solution_gor": "text"},
        "count": "whole number",
        "flag": "true or false",
        "message": "nothing",
    }


def flat(value: Any, path: str = "") -> dict[str, Any]:
    """Every leaf of nested mappings, by its path."""
    if isinstance(value, dict) and value:
        found: dict[str, Any] = {}
        for name, item in value.items():
            found.update(flat(item, f"{path} / {name}" if path else name))
        return found
    return {path: value}


def current(run: Callable[..., Ran]) -> dict[str, Any]:
    """The program as the snapshot holds it."""
    commands: dict[str, Any] = {}
    for name, described in reference().items():
        written = {}
        for arguments in FORMS[name]:
            ran = run(*arguments, "--json")
            assert ran.status in (OK, NOT_OK), ran.err
            data = strict(ran.out)
            if name == "case schema":
                assert data["result"] == schema()
                data["result"] = None
            written[shlex.join(["rodlift", *arguments, "--json"])] = form(data)
            if name == "case schema":
                held = "the JSON Schema of a case, which tests/case_schema.json holds"
                written[shlex.join(["rodlift", *arguments, "--json"])]["result"] = held
        commands[name] = {
            "arguments": {
                argument["name"]: {
                    "value": argument["value"],
                    "required": argument["required"],
                }
                for argument in described["arguments"]
            },
            "json": written,
        }
    return {
        "exit_statuses": {str(status): meaning for status, meaning in EXIT_STATUSES.items()},
        "commands": commands,
    }


@pytest.mark.stored_output
@pytest.mark.usefixtures("well")
def test_the_program_matches_its_snapshot(run: Callable[..., Ran]) -> None:
    program = current(run)
    if os.environ.get("UPDATE_CLI_SNAPSHOT"):
        SNAPSHOT.write_text(json.dumps(program, indent=1) + "\n", encoding="utf-8")
    stored = flat(json.loads(SNAPSHOT.read_text(encoding="utf-8")))
    now = flat(program)
    lines = [f"removed: {path}" for path in stored if path not in now]
    lines += [
        f"changed: {path}\n  was {stored[path]}\n  now {now[path]}"
        for path in stored
        if path in now and stored[path] != now[path]
    ]
    lines += [f"added:   {path}" for path in now if path not in stored]
    assert not lines, (
        "the command-line program differs from tests/cli.json:\n"
        + "\n".join(lines)
        + "\nA command, an option or a key of the JSON that is removed or changed breaks the "
        "scripts of users: it needs a deprecation first (CONTRIBUTING, Changing the public "
        "API). After a deliberate change:\n"
        "    UPDATE_CLI_SNAPSHOT=1 uv run pytest tests/test_cli.py"
    )
    assert list(json.loads(SNAPSHOT.read_text(encoding="utf-8"))["commands"]) == COMMANDS


def test_the_snapshot_holds_a_form_of_every_command() -> None:
    assert list(FORMS) == COMMANDS
    for name, forms in FORMS.items():
        assert all(arguments[: len(name.split())] == tuple(name.split()) for arguments in forms)


def test_every_command_has_the_options_of_every_command() -> None:
    for name, described in reference().items():
        names = [argument["name"] for argument in described["arguments"]]
        assert len(set(names)) == len(names), name
        assert names[-2:] == ["--json", "--traceback"], name
        assert ("--units" in names) == (name not in ("convert", "case check", "case schema")), name
        assert described["summary"].endswith("."), name
        assert all(argument["help"] for argument in described["arguments"]), name
        for argument in described["arguments"]:
            takes_a_value = argument["value"] is not None
            assert takes_a_value == (
                argument["name"].startswith("--")
                and argument["name"] not in ("--json", "--traceback", "--curves")
            ), (name, argument["name"])


def test_a_count_of_points_says_whether_a_result_can_have_fewer() -> None:
    """Where the points are picked from those computed, and only there (#449)."""
    picked = {
        ("traverse", "--profile-points"): "every node where the march has fewer",
        ("pump", "--card-points"): "every point where the cycle has fewer",
        ("simulate", "--card-points"): "every point where the cycle has fewer",
        ("checks", "--torque-points"): "every point where the cycle has fewer",
        ("diagnose", "--card-points"): "every point where the card has fewer",
    }
    counts = {
        (name, argument["name"]): argument["help"]
        for name, described in reference().items()
        for argument in described["arguments"]
        if argument["name"].endswith("-points")
    }
    assert len(counts) == 8
    for place, said in counts.items():
        what = f", or {picked[place]}" if place in picked else ""
        assert f", from 2 to 10000{what}; without it, " in said, place


def test_an_option_is_not_found_by_the_start_of_its_name(run: Callable[..., Ran]) -> None:
    """So that an option added later cannot change what a command line means."""
    assert run("convert", "2500 psi", "--to", "MPa", "--js").status == REFUSED
    assert run("convert", "2500 psi", "--t", "MPa").status == REFUSED
    assert run("case", "schema", "--out", "x.json").status == REFUSED
    assert not Path("x.json").exists()


# --------------------------------------------------------------------------- #
# Anything on the command line
# --------------------------------------------------------------------------- #
WORDS = [
    "fluid", "methods", "convert", "case", "check", "schema", "--json", "--units", "--to",
    "--kind", "--pressure", "--temperature", "--traceback", "--help", "--version", "-", "--",
    "field", "si", "pressure=bar", "150 bar", "80 degC", "2500 psi", "-5 degC", "1e999 K", "MPa",
    "degF", "temperature", "pressure_gradient", "solution_gor", "standing", "WELL", "nothing.toml",
    "", " ", "=", ",", "-1", "1e5", "0 Pa", "250 K",
    "traverse", "inflow", "nodal", "--liquid-rate", "--rate", "--start", "--method",
    "--temperature-model", "--profile-points", "--profile-csv", "--curve-points", "--curve-csv",
    "--curves", "--curves-csv", "50 m3/d", "inlet", "outlet", "beggs_brill", "shiu_beggs", "3",
    "CSV",
    "pump", "simulate", "checks", "diagnose", "unit", "--damping-viscosity", "--intake-pressure",
    "--discharge-pressure", "--card-points", "--card-csv", "--torque-points", "--torque-csv",
    "--cycle-points", "--cycle-csv", "--unit-rating", "--counterbalance-moment",
    "--counterbalance-phase", "--air-area-factor", "--air-top-pressure", "--strokes-per-minute",
    "--damping-factor", "--service-factor", "5 mPa.s", "4.6 MPa", "8 spm", "50 kN.m", "0.9",
    "C-228D-213-86", "PUMPED", "CARD",
    "mcp",
]  # fmt: skip


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A folder with the files of ``well`` for the module, which a test of many examples needs."""
    path = tmp_path_factory.mktemp("cli")
    (path / "well.toml").write_text(WELL, encoding="utf-8")
    (path / "pumped.toml").write_text(PUMPED, encoding="utf-8")
    (path / "card.csv").write_text(CARD, encoding="utf-8")
    return path


@contextlib.contextmanager
def quietly(stdin: str) -> Iterator[tuple[io.StringIO, io.StringIO]]:
    """The three standard streams as texts, for a test that cannot take a fixture."""
    out, err = io.StringIO(), io.StringIO()
    with (
        contextlib.redirect_stdout(out),
        contextlib.redirect_stderr(err),
        mock.patch.object(sys, "stdin", io.StringIO(stdin)),
    ):
        yield out, err


@settings(max_examples=150, deadline=None)
@given(
    words=st.lists(st.sampled_from(WORDS) | st.text(max_size=12), max_size=9),
    stdin=st.sampled_from([AS_JSON, "", "{", "[]"]) | st.text(max_size=30),
)
@example(words=["mcp"], stdin="")  # the server, which a draw rarely starts
def test_anything_on_the_command_line_is_computed_or_refused(
    words: list[str], stdin: str, folder: Path
) -> None:
    """A status of the four but the failure, never an exception, and lines of bounded length.

    But for ``rodlift mcp``, which computes nothing: it starts the server, which refuses
    the streams of text alone of this test with the status of the failure.
    """
    files = {
        "WELL": str(folder / "well.toml"),
        "CSV": str(folder / "written.csv"),
        "PUMPED": str(folder / "pumped.toml"),
        "CARD": str(folder / "card.csv"),
    }
    arguments = [files.get(word, word) for word in words]
    with quietly(stdin) as (out, err):
        status = main(arguments)
    if status == FAILED and err.getvalue().startswith("rodlift mcp: error: "):
        assert "mcp" in arguments
        assert out.getvalue() == ""
        assert err.getvalue().count("\n") == 1
        return
    assert status in (OK, NOT_OK, REFUSED), (arguments, err.getvalue())
    if status == REFUSED:
        assert out.getvalue() == ""
        assert ": error: " in err.getvalue()
    assert max((len(line) for line in err.getvalue().splitlines()), default=0) < 1200
    if "--json" in arguments and status in (OK, NOT_OK) and out.getvalue().startswith("{"):
        assert list(strict(one_line(out.getvalue())))[:4] == ANSWER[:4]


# --------------------------------------------------------------------------- #
# The program as a process
# --------------------------------------------------------------------------- #
INSTALLED = shutil.which("rodlift", path=sysconfig.get_path("scripts"))
PROGRAMS: list[list[str | None]] = [[sys.executable, "-m", "rodlift"], [INSTALLED]]


def process(
    program: list[str | None], *arguments: str, cwd: Path, stdin: bytes = b""
) -> subprocess.CompletedProcess[bytes]:
    """Run the program as a process of its own, with a plain environment."""
    assert None not in program, "the command rodlift is not installed beside this Python"
    environment = {**os.environ, "PYTHON_COLORS": "0", "NO_COLOR": "1"}
    environment.pop("FORCE_COLOR", None)
    return subprocess.run(
        [str(word) for word in program] + list(arguments),
        input=stdin,
        capture_output=True,
        cwd=cwd,
        env=environment,
        timeout=300,
        check=False,
    )


@pytest.mark.parametrize("program", PROGRAMS, ids=["python -m rodlift", "rodlift"])
def test_the_installed_program_is_the_function(
    program: list[str | None], folder: Path, well: Case
) -> None:
    version = process(program, "--version", cwd=folder)
    assert (version.returncode, version.stderr) == (OK, b"")
    assert version.stdout.decode("ascii").splitlines() == [f"rodlift {rodlift.__version__}"]
    ran = process(program, *FLUID, "--json", cwd=folder)
    assert (ran.returncode, ran.stderr) == (OK, b"")
    direct = fluid_properties(well, pressure=PRESSURE, temperature=TEMPERATURE)
    assert strict(ran.stdout.decode("ascii")) == direct.written()


@pytest.mark.parametrize("program", PROGRAMS, ids=["python -m rodlift", "rodlift"])
def test_the_exit_status_of_the_process_is_that_of_the_function(
    program: list[str | None], folder: Path
) -> None:
    not_ok = process(program, *FLUID[:4], "--temperature", "250 K", cwd=folder)
    assert (not_ok.returncode, not_ok.stderr) == (NOT_OK, b"")
    assert not_ok.stdout.startswith(b"status: out_of_correlation_domain: ")
    refused = process(program, "case", "check", "nothing.toml", cwd=folder)
    assert (refused.returncode, refused.stdout) == (REFUSED, b"")
    assert refused.stderr.startswith(b"rodlift case check: error: nothing.toml: ")
    assert len(refused.stderr.splitlines()) == 1
    usage = process(program, "fluid", cwd=folder)
    assert (usage.returncode, usage.stdout) == (REFUSED, b"")
    assert usage.stderr.startswith(b"usage: rodlift fluid ")


def test_a_process_reads_the_case_from_its_standard_input_as_utf_8(
    folder: Path, well: Case
) -> None:
    """Where the system gives another encoding to a pipe, as Windows does."""
    ran = process(
        PROGRAMS[0], "fluid", "-", *FLUID[2:], "--json", cwd=folder, stdin=AS_JSON.encode("utf-8")
    )
    assert (ran.returncode, ran.stderr) == (OK, b"")
    direct = fluid_properties(well, pressure=PRESSURE, temperature=TEMPERATURE)
    assert strict(ran.stdout.decode("ascii")) == direct.written()
    refused = process(PROGRAMS[0], "case", "check", "-", cwd=folder, stdin=b"\xff")
    assert (refused.returncode, refused.stdout) == (REFUSED, b"")
    assert refused.stderr.splitlines() == [
        b"rodlift case check: error: the standard input: the text of a case is UTF-8, and this "
        b"is not"
    ]


@pytest.mark.skipif(sys.platform == "win32", reason="a closed pipe is another error on Windows")
@pytest.mark.parametrize(
    "arguments",
    [
        ("methods", "pressure_gradient"),
        ("methods", "--json"),
        ("--help",),  # which argparse writes, as it writes the version
        ("fluid", "--help"),
        ("--version",),
    ],
)
def test_a_process_whose_reader_has_gone_ends_quietly(
    arguments: tuple[str, ...], folder: Path
) -> None:
    """As ``rodlift methods | head -1``, where ``head`` is gone before the program writes."""
    read_end, write_end = os.pipe()
    os.close(read_end)
    try:
        ran = subprocess.run(
            [sys.executable, "-m", "rodlift", *arguments],
            stdout=write_end,
            stderr=subprocess.PIPE,
            cwd=folder,
            timeout=300,
            check=False,
        )
    finally:
        os.close(write_end)
    assert (ran.returncode, ran.stderr) == (OK, b"")


@pytest.mark.skipif(sys.platform != "win32", reason="the closed pipe of Windows")
@pytest.mark.parametrize("arguments", [("methods", "pressure_gradient"), ("methods", "--json")])
def test_a_process_whose_reader_has_gone_writes_no_traceback_on_windows(
    arguments: tuple[str, ...], folder: Path
) -> None:
    """What Windows gives a program that writes to a closed pipe is another error.

    The program then ends as for any result that cannot be written, or quietly: either
    way without a traceback, and with at most the one line of the error.
    """
    read_end, write_end = os.pipe()
    os.close(read_end)
    try:
        ran = subprocess.run(
            [sys.executable, "-m", "rodlift", *arguments],
            stdout=write_end,
            stderr=subprocess.PIPE,
            cwd=folder,
            timeout=300,
            check=False,
        )
    finally:
        os.close(write_end)
    said = ran.stderr.decode("utf-8", "replace")
    assert ran.returncode in (OK, FAILED), (ran.returncode, said)
    assert "Traceback" not in said, said
    if ran.returncode == OK:
        assert said == ""
    else:
        assert said.startswith("rodlift methods: error: the result could not be written: "), said
        assert len(said.splitlines()) == 1, said


def test_python_m_rodlift_runs_the_program_and_exits_with_its_status(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # A test that imports every module of the package may have run before this one, and
    # Python warns of a module that it runs after it was imported.
    monkeypatch.delitem(sys.modules, "rodlift.__main__", raising=False)
    monkeypatch.setattr(sys, "argv", ["rodlift", "convert", "2500 psi", "--to", "MPa"])
    with pytest.raises(SystemExit) as stop:
        runpy.run_module("rodlift", run_name="__main__")
    assert stop.value.code == OK
    assert capsys.readouterr().out == "17.23689323 MPa\n"
    monkeypatch.setattr(sys, "argv", ["rodlift", "convert", "2500 psi", "--to", "m"])
    with pytest.raises(SystemExit) as refused:
        runpy.run_module("rodlift", run_name="__main__")
    assert refused.value.code == REFUSED


def test_the_entry_module_is_imported_without_running_the_program(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # What walks the modules of the package imports this one as any other: the program
    # does not run, whatever the command line of the process says.
    monkeypatch.delitem(sys.modules, "rodlift.__main__", raising=False)
    monkeypatch.setattr(sys, "argv", ["rodlift", "convert", "2500 psi", "--to", "MPa"])
    entry = importlib.import_module("rodlift.__main__")
    assert entry.main is _cli.main
    assert capsys.readouterr().out == ""


def test_the_package_declares_the_command() -> None:
    (declared,) = importlib.metadata.entry_points(group="console_scripts", name="rodlift")
    assert declared.value == "rodlift._cli:main"
    assert declared.load() is main
