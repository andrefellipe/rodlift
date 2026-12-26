"""The commands of flow of the program: ``traverse``, ``temperature``, ``inflow``, ``nodal`` (#383).

``tests/test_cli.py`` holds what every command follows: the snapshot, the help with its
example, the exit statuses, what the program does with its streams and with anything on
its command line. ``tests/test_tools_flow.py`` holds the calculations that these commands
run, which the tools of the same names run too: every status, every warning, the points
of a profile. These tests hold what is particular to the four commands:

- the examples of *Getting started* through the commands, with the numbers of that page;
- each command against the direct call of the library, to the last digit, and against
  its tool: one case gives one JSON, and a command has the arguments of its tool;
- every option, passed on to the calculation;
- the table of a result, with a profile or a curve as its columns;
- the CSV file of a profile or of a curve, which has the numbers of the JSON;
- what a command refuses, and the exit status of a calculation that ran and has another
  status than ``"ok"``.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import functools
import inspect
import io
import json
import os
import re
import stat
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final, NamedTuple, TextIO
from unittest import mock

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import rodlift.nodal
import rodlift.traverse
from input_strategies import STRATEGIES
from rodlift import _cli, units
from rodlift._calculations import (
    Answer,
    Units,
    inflow,
    operating_point,
    pressure_traverse,
    temperature_profile,
)
from rodlift._catalogue import KINDS
from rodlift._cli import NOT_OK, OK, REFUSED, main, reference
from rodlift._report import collect, distinct
from rodlift._status import MEANINGS
from rodlift._tools import MOST_POINTS, TOOLS, call
from rodlift.case import FORMAT_VERSION, Case, load
from rodlift.exceptions import InvalidInputError
from rodlift.traverse import TemperatureProfile
from tool_arguments import (
    CASE,
    FLUID,
    INFLOW,
    LATER,
    SHALLOW,
    SHALLOW_INFLOW,
    VALID_FLOW,
    WELL,
    quantity,
    quantity_in,
    shown_units,
    written_as_given,
)

#: The tools of flow, and the command of each.
FLOW: Final = {
    "pressure_traverse": "traverse",
    "temperature_profile": "temperature",
    "inflow": "inflow",
    "operating_point": "nodal",
}
#: The calculation that each command runs.
CALCULATIONS: Final[dict[str, Callable[..., Answer]]] = {
    "traverse": pressure_traverse,
    "temperature": temperature_profile,
    "inflow": inflow,
    "nodal": operating_point,
}
#: The part of a result that each command writes on request, the option that asks for
#: it, and the option that names a CSV file for it.
ON_REQUEST: Final = {
    "traverse": ("profile", "--profile-points", "--profile-csv"),
    "temperature": ("profile", "--profile-points", "--profile-csv"),
    "inflow": ("curve", "--curve-points", "--curve-csv"),
    "nodal": ("curves", "--curves", "--curves-csv"),
}
PARTS: Final = ("fluid", "well", "inflow")
#: The units in which *Getting started* writes its numbers.
OF_THE_PAGE: Final = ("--units", "pressure=MPa,liquid_rate=m3/d")
#: The traverse of *Getting started*: from the wellhead down, at the rate of the well.
DOWN: Final = ("--liquid-rate", "54 m3/d", "--pressure", "0.5 MPa", "--start", "outlet")
#: At 250 K the default correlation of the dead-oil viscosity has no value: a traverse
#: stops at its first node, and no rate has a point of the outflow curve.
AT_250_K: Final = {
    "bottomhole_temperature": quantity(250.0, "K"),
    "surface_temperature": quantity(250.0, "K"),
}
#: A reservoir that has less pressure than the wellhead of the shallow well and its column.
WEAK: Final[dict[str, Any]] = {
    "type": "LinearIPR",
    "reservoir_pressure": quantity(8.0, "bar"),
    "productivity_index": quantity(0.02, "m3/d/kPa"),
}
#: A reservoir that gives more than the shallow well can carry: the traverses of the four
#: highest rates of its curve stop at critical flow, and the outflow has no value there.
PROLIFIC: Final[dict[str, Any]] = {
    "type": "LinearIPR",
    "reservoir_pressure": quantity(40.0, "MPa"),
    "productivity_index": quantity(0.05, "m3/d/kPa"),
}
#: A stimulated well, which gives all that its reservoir has: at every rate of its inflow
#: curve the reservoir has more pressure than the tubing needs.
STIMULATED: Final[dict[str, Any]] = {
    "type": "VogelIPR",
    "reservoir_pressure": quantity(30.0, "MPa"),
    "max_rate_undamaged": quantity(20.0, "m3/d"),
    "flow_efficiency": 2.0,
}
#: The wells of these tests, as the parts of a case: each is a file of the fixture. The
#: well of *Getting started* is 1,500 m deep, and the shallow one, of 100 m, is the one
#: of the tests that need no particular well: its operating point takes a third of the time.
WELLS: Final[dict[str, dict[str, Any]]] = {
    "flowing": {"fluid": FLUID, "well": WELL, "inflow": INFLOW},  # that of Getting started
    "later": LATER,  # the same well years later, which no longer flows
    "cold": {"fluid": FLUID, "well": {**WELL, **AT_250_K}},
    "shallow": {"fluid": FLUID, "well": SHALLOW, "inflow": SHALLOW_INFLOW},
    "weak": {"fluid": FLUID, "well": SHALLOW, "inflow": WEAK},
    "prolific": {"fluid": FLUID, "well": SHALLOW, "inflow": PROLIFIC},
    "stimulated": {"fluid": FLUID, "well": SHALLOW, "inflow": STIMULATED},
    "shallow_and_cold": {
        "fluid": FLUID,
        "well": {**SHALLOW, **AT_250_K},
        "inflow": SHALLOW_INFLOW,
    },
    # The shallow well in 25 sections of 4 m: a march of 151 nodes, more than a tool gives.
    "in_sections": {
        "fluid": FLUID,
        "well": {
            **SHALLOW,
            "pipe": {
                "sections": [{**SHALLOW["pipe"]["sections"][0], "length": quantity(4.0, "m")}] * 25
            },
        },
    },
    "fluid_alone": {"fluid": FLUID},
    "without_a_wellhead_pressure": {
        "fluid": FLUID,
        "well": {name: value for name, value in WELL.items() if name != "wellhead_pressure"},
        "inflow": INFLOW,
    },
}


class Ran(NamedTuple):
    """What a run of the program gave."""

    status: int
    out: str
    err: str


def run(*arguments: str, stdin: str | TextIO = "") -> Ran:
    """Run the program in this process: its exit status and what it wrote.

    The standard input is a text, or an open file. The help of ``argparse`` is plain text,
    whatever the environment asks of Python 3.14.
    """
    given = io.StringIO(stdin) if isinstance(stdin, str) else stdin
    out, err = io.StringIO(), io.StringIO()
    plain = {name: value for name, value in os.environ.items() if name != "FORCE_COLOR"}
    plain.update(PYTHON_COLORS="0", NO_COLOR="1")
    with (
        contextlib.redirect_stdout(out),
        contextlib.redirect_stderr(err),
        mock.patch.object(sys, "stdin", given),
        mock.patch.dict(os.environ, plain, clear=True),
    ):
        status = main(arguments)
    return Ran(status, out.getvalue(), err.getvalue())


def strict(text: str) -> Any:
    """The data of a text of JSON, as a parser that knows no NaN and no Infinity reads it."""

    def refuse(name: str) -> Any:
        raise AssertionError(f"{name} is not JSON")

    return json.loads(text, parse_constant=refuse)


def written(*arguments: str, stdin: str = "") -> dict[str, Any]:
    """The object that a command writes with ``--json``: one line, and nothing else."""
    ran = run(*arguments, "--json", stdin=stdin)
    assert ran.status in (OK, NOT_OK), ran.err
    assert ran.err == ""
    assert ran.out.endswith("\n")
    assert ran.out.count("\n") == 1
    data: dict[str, Any] = strict(ran.out)
    assert ran.status == (OK if data["status"] == "ok" else NOT_OK)
    return data


def refused(*arguments: str) -> str:
    """The last line with which the program refuses a command line, which writes no result."""
    ran = run(*arguments)
    assert (ran.status, ran.out) == (REFUSED, ""), ran
    return ran.err.splitlines()[-1]


def one_line(text: str) -> str:
    """A message as the program writes it: on one line."""
    return " ".join(text.split())


def per_day(rate: float) -> float:
    """A rate in m³/d as the program reads it, in m³/s."""
    return float(units.to_si(rate, "m3/d", kind="liquid_rate"))


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A folder with the wells of these tests, each a case file of JSON."""
    path = tmp_path_factory.mktemp("wells")
    for name, parts in WELLS.items():
        case = {"format_version": FORMAT_VERSION, **parts}
        (path / f"{name}.json").write_text(json.dumps(case), encoding="utf-8")
    return path


@pytest.fixture
def well(folder: Path) -> Callable[[str], str]:
    """The file of a well of these tests, by its name."""
    return lambda name: str(folder / f"{name}.json")


@pytest.fixture(autouse=True)
def elsewhere(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test runs in an empty folder of its own.

    A file that a command is not to write, by a name that is not a path, lands there and
    not in the repository, and the next test does not find it.
    """
    monkeypatch.chdir(tmp_path_factory.mktemp("here"))


def case_of(name: str) -> Case:
    """A well of these tests as the library reads it."""
    return Case.from_dict({"format_version": FORMAT_VERSION, **WELLS[name]})


def rows_of(path: Path) -> tuple[list[str], list[list[str]]]:
    """The first line of a CSV file and its other lines, each as its fields."""
    with path.open(encoding="utf-8", newline="") as file:
        first, *others = list(csv.reader(file))
    return first, others


def as_columns(table: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    """Columns of an answer as a file and a table write them: their names, and their values."""
    names = [
        f"{name} ({column['unit']})" if isinstance(column, dict) else name
        for name, column in table.items()
    ]
    values = [column["value"] if isinstance(column, dict) else column for column in table.values()]
    return names, values


def cells(line: str) -> list[str]:
    """The texts of the columns of one line of a table: two spaces at least are between them."""
    return re.split(r" {2,}", line.strip())


def as_text(value: object) -> str:
    """A value as a table writes it, with six figures."""
    if value is None:
        return "-"
    return format(value, ".6g") if isinstance(value, float) else str(value)


def as_a_row(value: object) -> str:
    """A value of an answer as the line of its name has it: a quantity with its unit."""
    if not isinstance(value, dict):
        return as_text(value)
    numbers = value["value"] if isinstance(value["value"], list) else [value["value"]]
    if not numbers or numbers == [None]:
        return "-"
    return f"{', '.join(as_text(each) for each in numbers)} {value['unit']}"


# --------------------------------------------------------------------------- #
# The wells, and the examples of Getting started
# --------------------------------------------------------------------------- #
def test_the_wells_of_these_tests_are_read_as_the_library_builds_them(folder: Path) -> None:
    assert load(folder / "flowing.json") == CASE
    for name in WELLS:
        assert load(folder / f"{name}.json") == case_of(name)


@pytest.mark.stored_output
def test_the_reservoir_of_getting_started_delivers_what_its_page_says(
    well: Callable[[str], str],
) -> None:
    answer = written("inflow", well("flowing"), "--pressure", "12 MPa", *OF_THE_PAGE)
    assert (answer["command"], answer["status"]) == ("inflow", "ok")
    assert answer["inputs"] == {"pressure": quantity(12.0, "MPa")}
    result = answer["result"]
    assert result["relationship"] == "CompositeIPR"
    assert result["reservoir_pressure"] == quantity(15.0, "MPa")
    assert result["rate"]["value"] == pytest.approx(30.8, abs=0.05)  # m³/d at 12 MPa
    assert result["max_rate"]["value"] == pytest.approx(99.0, abs=0.5)
    assert answer["methods"] == {"inflow_relationship": "CompositeIPR"}
    assert answer["warnings"] == []


@pytest.mark.stored_output
def test_the_well_of_getting_started_flows_at_the_rate_of_its_page(
    well: Callable[[str], str],
) -> None:
    answer = written("nodal", well("flowing"), *OF_THE_PAGE)
    assert (answer["command"], answer["status"], answer["inputs"]) == ("nodal", "ok", {})
    assert "message" not in answer
    assert answer["result"]["rate"]["value"] == pytest.approx(54.0, abs=0.05)  # m³/d
    assert answer["result"]["pressure"]["value"] == pytest.approx(9.5, abs=0.05)  # MPa
    assert answer["methods"]["pressure_gradient"] == "aziz_govier_fogarasi"
    assert answer["warnings"] == []
    assert "curves" not in answer["result"]


@pytest.mark.stored_output
@pytest.mark.parametrize(
    ("method", "bottomhole_pressure"),
    [
        ("aziz_govier_fogarasi", 9.5),
        ("duns_ros", 9.0),
        ("beggs_brill", 8.1),
        ("hagedorn_brown_modified", 6.1),
    ],
)
def test_the_traverses_of_getting_started_end_at_the_pressures_of_its_page(
    method: str, bottomhole_pressure: float, well: Callable[[str], str]
) -> None:
    answer = written("traverse", well("flowing"), *DOWN, "--method", method, *OF_THE_PAGE)
    assert (answer["command"], answer["status"]) == ("traverse", "ok")
    assert answer["inputs"] == {
        "liquid_rate": quantity(54.0, "m3/d"),
        "pressure": quantity(0.5, "MPa"),
        "start": "outlet",
    }
    assert answer["result"]["end"] == "inlet"
    assert answer["result"]["end_pressure"]["value"] == pytest.approx(bottomhole_pressure, abs=0.05)
    assert answer["methods"]["pressure_gradient"] == method


@pytest.mark.stored_output
def test_years_later_the_well_of_getting_started_does_not_flow(
    well: Callable[[str], str],
) -> None:
    """A result, and not an error of the program: it is written, and the exit status is 1."""
    table = run("nodal", well("later"), *OF_THE_PAGE)
    assert (table.status, table.err) == (NOT_OK, "")
    lines = table.out.splitlines()
    assert lines[0] == "status: no_flow: the well does not flow"
    assert lines[0] == f"status: no_flow: {MEANINGS['no_flow']}"
    assert lines[1] == "result"
    assert [cells(line) for line in lines[2:8]] == [
        ["relationship", "CompositeIPR"],
        ["rate", "0 m3/d"],
        ["pressure", "9 MPa"],  # that of the reservoir
        ["last_rate", "0 m3/d"],
        ["outflow_pressure", "-"],
        ["outflow_evaluations", "60"],
    ]
    assert lines[8] == "methods"


# --------------------------------------------------------------------------- #
# Against the library, to the last digit
# --------------------------------------------------------------------------- #
def test_a_traverse_is_what_the_library_gives_to_the_last_digit(
    well: Callable[[str], str], tmp_path: Path
) -> None:
    case = CASE
    assert case.fluid is not None
    assert case.well is not None
    direct = rodlift.traverse.pressure_traverse(
        case.well.pipe,
        case.fluid,
        liquid_rate=per_day(54.0),
        pressure=0.5e6,
        start="outlet",
        inlet_temperature=case.well.bottomhole_temperature,
        outlet_temperature=case.well.surface_temperature,
    )
    file = tmp_path / "profile.csv"
    answer = written("traverse", well("flowing"), *DOWN, "--profile-csv", str(file))
    assert answer["status"] == direct.status == "ok"
    assert answer["methods"]["pressure_gradient"] == "beggs_brill"  # that of the traverse
    assert answer["result"] == {
        "end": "inlet",
        "end_pressure": quantity(direct.end_pressure, "Pa"),
        "pressure_error": quantity(direct.pressure_error, "Pa"),
        "last_pressure": quantity(direct.last_pressure, "Pa"),
        "last_distance": quantity(0.0, "m"),
        "nodes": len(direct.distance),
    }
    # Every node of the march, from the inlet up: the numbers of the library, digit for digit.
    first, others = rows_of(file)
    assert first == [
        "distance (m)", "elevation (m)", "pressure (Pa)", "temperature (K)", "holdup", "regime",
    ]  # fmt: skip
    assert len(others) == len(direct.distance) == 43
    columns = list(zip(*others, strict=True))
    assert [float(text) for text in columns[0]] == direct.distance.tolist()
    assert [float(text) for text in columns[1]] == direct.elevation.tolist()
    assert [float(text) for text in columns[2]] == direct.pressure.tolist()
    assert [float(text) for text in columns[3]] == direct.temperature.tolist()
    # Of the segment that starts at each node, and at the last node of the one that ends.
    holdup = direct.holdup.tolist()
    assert [float(text) for text in columns[4]] == [*holdup, holdup[-1]]
    regimes = [regime.value for regime in direct.regime]
    assert list(columns[5]) == [*regimes, regimes[-1]]
    assert float(columns[2][0]) == direct.end_pressure  # the inlet comes first


def test_the_temperatures_are_those_of_the_profile_of_the_library(
    well: Callable[[str], str],
) -> None:
    case = case_of("shallow")
    assert case.well is not None
    direct = TemperatureProfile.for_pipe(
        case.well.pipe,
        inlet_temperature=case.well.bottomhole_temperature,
        outlet_temperature=case.well.surface_temperature,
    )
    answer = written("temperature", well("shallow"), "--profile-points", "5")
    assert (answer["command"], answer["status"], answer["inputs"]) == ("temperature", "ok", {})
    assert answer["methods"] == {"temperature_profile": "linear"}
    distance = [0.0, 25.0, 50.0, 75.0, 100.0]
    assert answer["result"] == {
        "relaxation_distance": quantity([], "m"),
        "outlet_temperature": quantity(float(direct(100.0)), "K"),
        "profile": {
            "distance": quantity(distance, "m"),
            "surrounding_temperature": quantity(
                [float(direct.surrounding(each)) for each in distance], "K"
            ),
            "temperature": quantity([float(direct(each)) for each in distance], "K"),
        },
    }


def test_an_inflow_is_what_the_relationship_of_the_library_gives(
    well: Callable[[str], str],
) -> None:
    relationship = CASE.inflow
    assert relationship is not None
    at_a_pressure = written("inflow", well("flowing"), "--pressure", "12 MPa")
    rate = float(relationship.rate(12.0e6))
    assert at_a_pressure["inputs"] == {"pressure": quantity(12.0e6, "Pa")}
    assert at_a_pressure["result"] == {
        "relationship": "CompositeIPR",
        "reservoir_pressure": quantity(float(relationship.reservoir_pressure), "Pa"),
        "max_rate": quantity(float(relationship.max_rate), "m3/s"),
        "pressure": quantity(12.0e6, "Pa"),
        "rate": quantity(rate, "m3/s"),
    }
    at_a_rate = written("inflow", well("flowing"), "--rate", "30 m3/d")
    assert at_a_rate["inputs"] == {"rate": quantity(per_day(30.0), "m3/s")}
    assert at_a_rate["result"]["rate"] == quantity(per_day(30.0), "m3/s")
    assert at_a_rate["result"]["pressure"] == quantity(
        float(relationship.pressure(per_day(30.0))), "Pa"
    )
    neither = written("inflow", well("flowing"), "--curve-points", "3")
    assert neither["inputs"] == {}
    assert neither["result"]["pressure"] == {"value": None, "unit": "Pa"}
    assert neither["result"]["rate"] == {"value": None, "unit": "m3/s"}
    pressures = [15.0e6, 7.5e6, 0.0]
    assert neither["result"]["curve"] == {
        "pressure": quantity(pressures, "Pa"),
        "rate": quantity([float(relationship.rate(each)) for each in pressures], "m3/s"),
    }


def test_an_operating_point_is_what_the_library_gives_to_the_last_digit(
    well: Callable[[str], str],
) -> None:
    case = case_of("shallow")
    assert case.fluid is not None
    assert case.well is not None
    assert case.inflow is not None
    assert case.well.wellhead_pressure is not None
    outflow = rodlift.nodal.tubing_outflow(
        case.well.pipe,
        case.fluid,
        wellhead_pressure=case.well.wellhead_pressure,
        bottomhole_temperature=case.well.bottomhole_temperature,
        surface_temperature=case.well.surface_temperature,
    )
    direct = rodlift.nodal.operating_point(case.inflow, outflow)
    answer = written("nodal", well("shallow"))
    assert answer["status"] == direct.status == "ok"
    assert answer["methods"]["pressure_gradient"] == "aziz_govier_fogarasi"  # of the outflow
    result = answer["result"]
    assert result["relationship"] == "LinearIPR"
    assert result["rate"] == quantity(direct.rate, "m3/s")
    assert result["pressure"] == quantity(direct.pressure, "Pa")
    assert result["last_rate"] == quantity(direct.last_rate, "m3/s")
    assert result["outflow_pressure"] == quantity(outflow(direct.rate), "Pa")


# --------------------------------------------------------------------------- #
# A command and its tool: one case, one JSON
# --------------------------------------------------------------------------- #
def command_line(name: str, arguments: dict[str, Any], file: Path) -> list[str]:
    """The command line that asks of the program what ``arguments`` ask of the tool ``name``.

    The parts of the case go to ``file``, as the arguments have them, and every other
    argument is the option of its name: a quantity with its unit, a name, a count, a flag.
    """
    parts = {part: arguments[part] for part in PARTS if part in arguments}
    file.write_text(json.dumps({"format_version": FORMAT_VERSION, **parts}), encoding="utf-8")
    words = [FLOW[name], str(file)]
    for key, value in arguments.items():
        option = f"--{key.replace('_', '-')}"
        if key in PARTS or value is False or value == {}:
            continue
        if key == "units":
            named = [unit if kind == "system" else f"{kind}={unit}" for kind, unit in value.items()]
            words += [option, ",".join(named)]
        elif isinstance(value, dict):
            words += [option, f"{value['value']!r} {value['unit']}"]
        elif value is True:
            words.append(option)
        else:
            words += [option, str(value)]
    return words


#: Calls of the tools beside the valid ones of their tests, each with the status of its
#: result: calculations that ran and did not succeed, and a value with a minus sign.
MORE_CALLS: Final[list[tuple[str, dict[str, Any], str]]] = [
    ("operating_point", {**WELLS["weak"], "curves": True}, "no_flow"),
    ("operating_point", {**WELLS["prolific"], "curves": True}, "outflow_undefined"),
    ("operating_point", WELLS["stimulated"], "inflow_above_outflow"),
    (
        "pressure_traverse",
        {
            **WELLS["cold"],
            "liquid_rate": quantity(54.0, "m3/d"),
            "pressure": quantity(0.5, "MPa"),
            "start": "outlet",
            "profile_points": 5,
        },
        "out_of_correlation_domain",  # with one node
    ),
    (
        "pressure_traverse",
        {
            "fluid": FLUID,
            "well": WELL,
            "liquid_rate": quantity(54.0, "m3/d"),
            "pressure": quantity(0.5, "MPa"),
            "start": "inlet",
            "profile_points": 4,
            "units": {"system": "field"},
        },
        "below_atmospheric",
    ),
    (
        "pressure_traverse",
        {
            "fluid": FLUID,
            "well": WELL,
            "liquid_rate": quantity(54.0, "m3/s"),  # the m³/d of the page, as m³/s
            "pressure": quantity(0.5, "MPa"),
            "start": "outlet",
        },
        "critical_flow",
    ),
    ("inflow", {"inflow": INFLOW, "pressure": quantity(-5.0, "psig")}, "ok"),
]
CALLS: Final = [
    *((name, arguments, "ok") for name in FLOW for arguments in VALID_FLOW[name]),
    *MORE_CALLS,
]


@pytest.mark.parametrize(
    ("name", "arguments", "status"), CALLS, ids=[f"{name}, {status}" for name, _, status in CALLS]
)
def test_a_command_writes_the_json_of_its_tool(
    name: str, arguments: dict[str, Any], status: str, tmp_path: Path
) -> None:
    """One case through the tool and through the command: the same object, key for key.

    Also where the calculation did not succeed: the result is written with its status,
    and the exit status of the program is 1, which ``written`` holds.
    """
    answer = written(*command_line(name, arguments, tmp_path / "case.json"))
    assert answer == call(name, arguments)
    assert answer["command"] == FLOW[name] == TOOLS[name].command
    assert answer["status"] == status
    assert ("message" in answer) == (status != "ok")


def _hurried(real: Callable[..., Any]) -> Callable[..., Any]:
    """The traverse of the library with two iterations a segment, which do not converge."""

    @functools.wraps(real)  # whose signature has the defaults of the help
    def pressure_traverse(*args: Any, **keywords: Any) -> Any:
        return real(*args, **keywords, segments=3, max_iterations=2)

    return pressure_traverse


def _jumping(real: Callable[..., Any]) -> Callable[..., Any]:
    """An outflow that jumps past the inflow of the well, as at a change of flow regime."""

    @functools.wraps(real)
    def tubing_outflow(*_: Any, **__: Any) -> Callable[[float], float]:
        return lambda rate: 3.0e6 if rate < per_day(40.0) else 14.0e6

    return tubing_outflow


#: The statuses that no case leads to, which a test reaches as the tests of the tools
#: reach them: by a function of the library replaced, with the arguments of the call.
REPLACED: Final[dict[str, tuple[str, Any, str, Callable[..., Any], dict[str, Any]]]] = {
    "pressure_traverse": (
        "not_converged",
        rodlift.traverse,
        "pressure_traverse",
        _hurried,
        {
            "fluid": FLUID,
            "well": WELL,
            "liquid_rate": quantity(54.0, "m3/d"),
            "pressure": quantity(0.5, "MPa"),
            "start": "outlet",
            "profile_points": 10,
        },
    ),
    "operating_point": (
        "discontinuous",
        rodlift.nodal,
        "tubing_outflow",
        _jumping,
        {**WELLS["flowing"], "curves": True},
    ),
}


@pytest.mark.parametrize("name", list(REPLACED))
def test_a_status_that_no_case_leads_to_is_written_as_the_tool_writes_it(
    name: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    status, module, function, replacement, arguments = REPLACED[name]
    monkeypatch.setattr(module, function, replacement(getattr(module, function)))
    answer = written(*command_line(name, arguments, tmp_path / "case.json"))
    assert answer == call(name, arguments)
    assert answer["status"] == status
    assert answer["message"] == MEANINGS[status]


def test_the_calls_of_these_tests_reach_every_status_of_a_tool() -> None:
    """Each status, and the exit status 1 of those that are not ``ok``, through a command."""
    reached: dict[str, set[str]] = {name: set() for name in FLOW}
    for name, _, status in CALLS:
        assert status in TOOLS[name].statuses
        reached[name].add(status)
    for name, (status, *_) in REPLACED.items():
        reached[name].add(status)
    assert reached == {name: set(TOOLS[name].statuses) for name in FLOW}
    assert set(reached["pressure_traverse"]) > {"ok", "critical_flow", "not_converged"}
    assert set(reached["operating_point"]) > {"ok", "no_flow", "discontinuous"}


@pytest.mark.parametrize("name", list(FLOW))
def test_a_command_has_the_arguments_of_its_tool(name: str) -> None:
    """So that who knows one knows the other: the same names, and the same ones required."""
    command = FLOW[name]
    _, asks, to_a_file = ON_REQUEST[command]
    described = reference()[command]["arguments"]
    assert described[0] == {
        "name": "CASE",
        "value": None,
        "required": True,
        "help": described[0]["help"],
    }
    own = {
        each["name"]: each["required"]
        for each in described[1:]
        if each["name"] not in (to_a_file, "--units", "--json", "--traceback")
    }
    of_the_tool = {
        f"--{each.name.replace('_', '-')}": each.required
        for each in TOOLS[name].arguments
        if each.name not in PARTS
    }
    assert own == of_the_tool
    assert asks in own
    assert [each["name"] for each in described][-4:] == [
        to_a_file,
        "--units",
        "--json",
        "--traceback",
    ]


def test_an_option_that_names_a_method_says_the_default_of_its_function() -> None:
    signatures = {
        "traverse": inspect.signature(rodlift.traverse.pressure_traverse),
        "temperature": inspect.signature(rodlift.traverse.pressure_traverse),
        "nodal": inspect.signature(rodlift.nodal.tubing_outflow),
    }
    found = 0
    for command, signature in signatures.items():
        for each in reference()[command]["arguments"]:
            if each["value"] != "METHOD":
                continue
            default = signature.parameters[each["name"][2:].replace("-", "_")].default
            assert each["help"].endswith(f"; {default} without it"), (command, each["name"])
            found += 1
    assert found == 4 + 1 + 1
    # The two defaults of the correlation of the pressure gradient are not the same one.
    assert signatures["traverse"].parameters["method"].default == "beggs_brill"
    assert signatures["nodal"].parameters["method"].default == "aziz_govier_fogarasi"


#: The arguments of each calculation that name a method, which an option of its command gives.
METHOD_ARGUMENTS: Final = {
    "traverse": ("method", "temperature_model", "liquid_viscosity_method", "liquid_density_method"),
    "temperature": ("temperature_model",),
    "nodal": ("method",),
}


@pytest.mark.parametrize("command", list(METHOD_ARGUMENTS))
def test_a_command_without_a_method_lets_its_function_choose(
    command: str, well: Callable[[str], str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """No name is passed on where none is given, so that the function has its own default.

    A default of the command that is the default of the library today gives the same
    numbers, and would keep the old method on the day that the library changes its own.
    """
    given: dict[str, Any] = {}
    real = CALCULATIONS[command]

    @functools.wraps(real)
    def calculation(*args: Any, **keywords: Any) -> Answer:
        given.update(keywords)
        return real(*args, **keywords)

    monkeypatch.setattr(_cli, real.__name__, calculation)
    written(command, well("shallow"), *(DOWN if command == "traverse" else ()))
    assert given, "the command did not run its calculation"
    assert {name: given.get(name) for name in METHOD_ARGUMENTS[command]} == dict.fromkeys(
        METHOD_ARGUMENTS[command]
    )
    assert set(METHOD_ARGUMENTS[command]) == {
        each["name"][2:].replace("-", "_")
        for each in reference()[command]["arguments"]
        if each["value"] == "METHOD"
    }


# --------------------------------------------------------------------------- #
# Every option, passed on to the calculation
# --------------------------------------------------------------------------- #
def test_every_choice_of_a_traverse_is_the_one_that_the_calculation_is_given(
    well: Callable[[str], str],
) -> None:
    answer = written(
        "traverse", well("shallow"),
        "--liquid-rate", "120 bbl/d", "--pressure", "150 psig", "--start", "inlet",
        "--method", "duns_ros", "--temperature-model", "shiu_beggs",
        "--liquid-viscosity-method", "woelflin", "--liquid-density-method", "no_slip",
        "--profile-points", "3", "--units", "field,length=m",
    )  # fmt: skip
    direct = pressure_traverse(
        case_of("shallow"),
        liquid_rate=units.to_si(120.0, "bbl/d", kind="liquid_rate"),
        pressure=units.to_si(150.0, "psig", kind="pressure"),
        start="inlet",
        method="duns_ros",
        temperature_model="shiu_beggs",
        liquid_viscosity_method="woelflin",
        liquid_density_method="no_slip",
        profile_points=3,
    )
    assert answer == direct.written(Units("field", {"length": "m"}))
    assert [answer["methods"][kind] for kind in list(answer["methods"])[:4]] == [
        "duns_ros", "shiu_beggs", "woelflin", "no_slip",
    ]  # fmt: skip
    assert answer["result"]["end"] == "outlet"
    assert len(answer["result"]["profile"]["regime"]) == 3
    # And each of the four alone, where the others have their defaults.
    plain = ("--liquid-rate", "20 m3/d", "--pressure", "5 bar", "--start", "outlet")
    for option, argument, method in (
        ("--method", "method", "hagedorn_brown"),
        ("--temperature-model", "temperature_model", "shiu_beggs"),
        ("--liquid-viscosity-method", "liquid_viscosity_method", "woelflin"),
        ("--liquid-density-method", "liquid_density_method", "no_slip"),
    ):
        alone = written("traverse", well("shallow"), *plain, option, method)
        chosen: dict[str, Any] = {argument: method}
        expected = pressure_traverse(
            case_of("shallow"), liquid_rate=per_day(20.0), pressure=5.0e5, start="outlet", **chosen
        )
        assert alone == expected.written(), option


def test_the_choices_of_the_other_commands_are_those_that_the_calculation_is_given(
    well: Callable[[str], str],
) -> None:
    temperatures = written(
        "temperature", well("shallow"), "--liquid-rate", "20 m3/d", "--temperature-model",
        "shiu_beggs", "--profile-points", "4", "--units", "temperature=degC",
    )  # fmt: skip
    assert temperatures == temperature_profile(
        case_of("shallow"),
        liquid_rate=per_day(20.0),
        temperature_model="shiu_beggs",
        profile_points=4,
    ).written(Units("si", {"temperature": "degC"}))
    assert temperatures["methods"] == {"temperature_profile": "shiu_beggs"}
    assert len(temperatures["result"]["relaxation_distance"]["value"]) == 2  # one a section
    curve = written(
        "inflow", well("shallow"), "--rate", "100 bbl/d", "--curve-points", "6", "--units", "field"
    )
    assert curve == inflow(
        case_of("shallow"),
        rate=units.to_si(100.0, "bbl/d", kind="liquid_rate"),
        curve_points=6,
    ).written(Units("field"))
    point = written("nodal", well("shallow"), "--method", "beggs_brill", "--curves")
    assert point == operating_point(case_of("shallow"), method="beggs_brill", curves=True).written()
    assert point["methods"]["pressure_gradient"] == "beggs_brill"
    assert len(point["result"]["curves"]["rate"]["value"]) == 40  # those that the search scans


# --------------------------------------------------------------------------- #
# The table of a result
# --------------------------------------------------------------------------- #
def blocks(text: str) -> dict[str, list[str]]:
    """The lines of a table by the name that they follow: ``inputs``, ``result``, ``profile``."""
    found: dict[str, list[str]] = {}
    name = ""
    for line in text.splitlines():
        if line.startswith(" "):
            found[name].append(line)
        else:
            name = line
            found[name] = []
    return found


def columns_as_lines(table: dict[str, Any]) -> list[str]:
    """The lines of a table for columns of an answer: their names, then a line for each point."""
    names, values = as_columns(table)
    rows = [names, *([as_text(each) for each in point] for point in zip(*values, strict=True))]
    widths = [max(len(row[column]) for row in rows) for column in range(len(names))]
    return [
        "  "
        + "  ".join(text.ljust(width) for text, width in zip(row, widths, strict=True)).rstrip()
        for row in rows
    ]


@pytest.mark.parametrize(
    ("arguments", "part", "without_a_value"),
    [
        (("traverse", "shallow", *DOWN, "--profile-points", "4"), "profile", 0),
        (("traverse", "shallow", *DOWN, "--profile-points", "4", "--units", "field"), "profile", 0),
        (("temperature", "shallow", "--profile-points", "3"), "profile", 0),
        (("inflow", "flowing", "--pressure", "12 MPa", "--curve-points", "5"), "curve", 0),
        (("nodal", "shallow", "--curves", "--units", "pressure=bar,liquid_rate=m3/d"), "curves", 0),
        # The outflow curve ends before the inflow curve does: four rates have no pressure.
        (("nodal", "prolific", "--curves"), "curves", 4),
        # One node and no segment: no holdup, and no flow regime.
        (("traverse", "cold", *DOWN, "--profile-points", "4"), "profile", 2),
    ],
    ids=lambda value: " ".join(value) if isinstance(value, tuple) else None,
)
def test_the_table_of_a_command_has_the_numbers_of_its_json_with_six_figures(
    arguments: tuple[str, ...], part: str, without_a_value: int, well: Callable[[str], str]
) -> None:
    words = (arguments[0], well(arguments[1]), *arguments[2:])
    answer = written(*words)
    table = run(*words)
    assert table.status == (OK if answer["status"] == "ok" else NOT_OK)
    lines = table.out.splitlines()
    if answer["status"] != "ok":
        assert lines[0] == f"status: {answer['status']}: {one_line(answer['message'])}"
        lines = lines[1:]
    found = blocks("\n".join(lines))
    # The inputs, the result and the methods, each under its name and only where it has any,
    # then the profile or the curve: nothing else.
    names = [name for name in ("inputs", "result", "methods") if answer[name]]
    assert list(found) == [*names, part]
    width = max(len(key) for name in names for key in answer[name] if key != part)
    for name in names:
        shown = {key: value for key, value in answer[name].items() if key != part}
        assert len(found[name]) == len(shown)
        for line, (key, value) in zip(found[name], shown.items(), strict=True):
            assert line == f"  {key.ljust(width)}  {as_a_row(value)}", key
    assert found[part] == columns_as_lines(answer["result"][part])
    assert len(found[part]) == 1 + len(next(iter(as_columns(answer["result"][part])[1])))
    # A number without a value is a dash in its column, among the numbers of the others.
    assert sum(cells(line).count("-") for line in found[part][1:]) == without_a_value
    # What the library said goes to the standard error, one line each.
    assert table.err.splitlines() == [
        f"warning: {each['category']}: {one_line(each['message'])}" for each in answer["warnings"]
    ]


def test_a_number_without_a_value_is_a_dash_in_a_column(well: Callable[[str], str]) -> None:
    stopped = run("traverse", well("cold"), *DOWN, "--profile-points", "4").out.splitlines()
    assert cells(stopped[-2]) == [
        "distance (m)", "elevation (m)", "pressure (Pa)", "temperature (K)", "holdup", "regime",
    ]  # fmt: skip
    assert cells(stopped[-1]) == ["1500", "1500", "500000", "250", "-", "-"]


def test_several_numbers_of_one_quantity_are_on_one_line(well: Callable[[str], str]) -> None:
    """The relaxation distances of a pipe, one for each of its sections; none with the default."""
    words = ("temperature", well("shallow"), "--liquid-rate", "20 m3/d", "--temperature-model")
    first, second = written(*words, "shiu_beggs")["result"]["relaxation_distance"]["value"]
    lines = run(*words, "shiu_beggs").out.splitlines()
    assert cells(lines[lines.index("result") + 1]) == [
        "relaxation_distance",
        f"{first:.6g}, {second:.6g} m",
    ]
    lines = run("temperature", well("shallow")).out.splitlines()
    assert lines[0] == "result"  # with the model of the default, nothing was asked
    assert cells(lines[1]) == ["relaxation_distance", "-"]


def test_a_result_without_its_profile_is_a_few_lines(well: Callable[[str], str]) -> None:
    ran = run("traverse", well("flowing"), *DOWN, *OF_THE_PAGE)
    assert (ran.status, ran.err) == (OK, "")
    found = blocks(ran.out)
    assert list(found) == ["inputs", "result", "methods"]
    assert [cells(line) for line in found["inputs"]] == [
        ["liquid_rate", "54 m3/d"],
        ["pressure", "0.5 MPa"],
        ["start", "outlet"],
    ]
    assert [cells(line)[0] for line in found["result"]] == [
        "end", "end_pressure", "pressure_error", "last_pressure", "last_distance", "nodes",
    ]  # fmt: skip
    assert cells(found["result"][0]) == ["end", "inlet"]
    assert cells(found["result"][-1]) == ["nodes", "43"]
    assert cells(found["methods"][0]) == ["pressure_gradient", "beggs_brill"]


# --------------------------------------------------------------------------- #
# The CSV file of a profile or of a curve
# --------------------------------------------------------------------------- #
#: A command line of each command that asks for its profile or its curve, by a count
#: where it has one: the name of the well, and the options.
ASKED: Final[dict[str, tuple[str, tuple[str, ...]]]] = {
    "traverse": ("shallow", (*DOWN, "--profile-points", "5")),
    "temperature": ("shallow", ("--profile-points", "5")),
    "inflow": ("flowing", ("--pressure", "12 MPa", "--curve-points", "5")),
    "nodal": ("shallow", ("--curves",)),
}


@pytest.mark.parametrize("command", list(ASKED))
@pytest.mark.parametrize("shown", [None, "field", "si,pressure=bar,length=ft,temperature=°C"])
def test_the_file_has_the_numbers_of_the_json_and_the_result_has_them_no_longer(
    command: str, shown: str | None, well: Callable[[str], str], tmp_path: Path
) -> None:
    part, _, option = ON_REQUEST[command]
    name, options = ASKED[command]
    words = [command, well(name), *options, *(() if shown is None else ("--units", shown))]
    in_the_result = written(*words)
    file = tmp_path / "written.csv"
    file.write_text("what was there before\n" * 100, encoding="utf-8")
    to_the_file = written(*words, option, str(file))
    # The answer is the same one, but for the part, which is in the file, and for the
    # name of the file, which is the last of the inputs.
    key = option[2:].replace("-", "_")
    assert to_the_file["inputs"] == {**in_the_result["inputs"], key: str(file)}
    assert to_the_file["result"] == {
        name: value for name, value in in_the_result["result"].items() if name != part
    }
    for other in ("rodlift", "format_version", "command", "status", "methods", "warnings"):
        assert to_the_file[other] == in_the_result[other]
    # The file: the names of the columns with their units, then the numbers, digit for digit.
    names, values = as_columns(in_the_result["result"][part])
    first, others = rows_of(file)
    assert first == names
    assert len(others) == len(values[0])
    for column, expected in zip(zip(*others, strict=True), values, strict=True):
        if isinstance(expected[0], str):
            assert list(column) == expected
        else:
            assert [float(text) for text in column] == expected
    # The same bytes on every system: UTF-8, and lines that end as those of Unix do.
    raw = file.read_bytes()
    assert raw.decode("utf-8").splitlines() == [",".join(first), *(",".join(row) for row in others)]
    assert b"\r" not in raw
    assert raw.endswith(b"\n")
    assert not raw.endswith(b"\n\n")
    if shown is not None:
        return
    # And the table says where the part went, in its last line.
    table = run(*words, option, str(file))
    assert (table.status, table.err) == (OK, "")
    verb = "are" if part == "curves" else "is"
    assert table.out.splitlines()[-1] == f"the {part} {verb} written to {file}"
    assert part not in blocks(table.out)
    assert cells(blocks(table.out)["inputs"][-1]) == [key, str(file)]


def test_without_a_count_the_file_of_a_traverse_has_every_node_of_the_march(
    well: Callable[[str], str], tmp_path: Path
) -> None:
    file = tmp_path / "every.csv"
    answer = written("traverse", well("flowing"), *DOWN, "--profile-csv", str(file))
    nodes = answer["result"]["nodes"]
    assert nodes == 43
    assert len(rows_of(file)[1]) == nodes
    some = tmp_path / "some.csv"
    written("traverse", well("flowing"), *DOWN, "--profile-points", "5", "--profile-csv", str(some))
    assert len(rows_of(some)[1]) == 5
    assert rows_of(some)[1][0] == rows_of(file)[1][0]  # the inlet
    assert rows_of(some)[1][-1] == rows_of(file)[1][-1]  # and the outlet
    # A count that the march does not reach gives every node too.
    many = written("traverse", well("flowing"), *DOWN, "--profile-points", "10000")
    names, values = as_columns(many["result"]["profile"])
    assert rows_of(file) == (
        names,
        [[str(each) for each in point] for point in zip(*values, strict=True)],
    )
    # More nodes than a tool gives, all of them.
    longer = tmp_path / "longer.csv"
    answer = written("traverse", well("in_sections"), *DOWN, "--profile-csv", str(longer))
    assert answer["result"]["nodes"] == 151 > MOST_POINTS
    assert len(rows_of(longer)[1]) == 151


def test_the_curves_of_an_operating_point_go_to_a_file_without_the_flag(
    well: Callable[[str], str], tmp_path: Path
) -> None:
    file = tmp_path / "curves.csv"
    answer = written("nodal", well("shallow"), "--curves-csv", str(file))
    assert "curves" not in answer["result"]
    first, others = rows_of(file)
    assert first == ["rate (m3/s)", "inflow_pressure (Pa)", "outflow_pressure (Pa)"]
    assert len(others) == 40
    both = tmp_path / "both.csv"
    assert written("nodal", well("shallow"), "--curves", "--curves-csv", str(both)) == {
        **answer,
        "inputs": {"curves_csv": str(both)},
    }
    assert both.read_bytes() == file.read_bytes()


def test_a_number_without_a_value_is_an_empty_field_of_the_file(
    well: Callable[[str], str], tmp_path: Path
) -> None:
    file = tmp_path / "stopped.csv"
    answer = written("traverse", well("cold"), *DOWN, "--profile-csv", str(file))
    assert answer["status"] == "out_of_correlation_domain"  # written all the same
    assert file.read_text(encoding="utf-8") == (
        "distance (m),elevation (m),pressure (Pa),temperature (K),holdup,regime\n"
        "1500.0,1500.0,500000.0,250.0,,\n"
    )
    curves = tmp_path / "curves.csv"
    written("nodal", well("prolific"), "--curves-csv", str(curves))
    _, others = rows_of(curves)
    assert [row[2] == "" for row in others] == [False] * 36 + [True] * 4
    assert all(row[0] and row[1] for row in others)


def test_a_fraction_in_percent_has_its_unit_in_the_first_line(
    well: Callable[[str], str], tmp_path: Path
) -> None:
    file = tmp_path / "profile.csv"
    written("traverse", well("shallow"), *DOWN, "--profile-csv", str(file), "--units", "fraction=%")
    first, others = rows_of(file)
    assert first[4] == "holdup (%)"
    assert all(0.0 < float(row[4]) <= 100.0 for row in others)


def test_the_file_is_written_once_for_one_calculation(
    well: Callable[[str], str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file costs no second march: the calculation runs once, with or without it."""
    real = rodlift.traverse.pressure_traverse
    marches: list[int] = []

    @functools.wraps(real)  # the program reads the defaults of the function for its help
    def counted(*arguments: Any, **keywords: Any) -> Any:
        marches.append(1)
        return real(*arguments, **keywords)

    monkeypatch.setattr(rodlift.traverse, "pressure_traverse", counted)
    monkeypatch.setattr(rodlift.nodal, "pressure_traverse", counted)
    written("traverse", well("shallow"), *DOWN)
    assert len(marches) == 1
    written("traverse", well("shallow"), *DOWN, "--profile-csv", str(tmp_path / "profile.csv"))
    assert len(marches) == 2
    marches.clear()
    without = written("nodal", well("shallow"))
    searched = len(marches)
    assert searched == without["result"]["outflow_evaluations"] + 1  # and that of the point
    marches.clear()
    written("nodal", well("shallow"), "--curves-csv", str(tmp_path / "curves.csv"))
    assert len(marches) == searched  # the curves are at the rates that the search scanned


def test_a_case_on_the_standard_input_has_its_file_too(tmp_path: Path) -> None:
    file = tmp_path / "curve.csv"
    case = json.dumps({"format_version": FORMAT_VERSION, **WELLS["flowing"]})
    answer = written(
        "inflow", "-", "--curve-points", "3", "--curve-csv", str(file), "--units",
        "pressure=MPa", stdin=case,
    )  # fmt: skip
    assert answer["inputs"] == {"curve_csv": str(file)}
    first, others = rows_of(file)
    assert first == ["pressure (MPa)", "rate (m3/s)"]
    assert [row[0] for row in others] == ["15.0", "7.5", "0.0"]


# --------------------------------------------------------------------------- #
# What is refused
# --------------------------------------------------------------------------- #
QUANTITY: Final = "a quantity must be a number followed by its unit, as in '150 psi', got {}"
COUNT: Final = "must be a whole number from 2 to 10000, got {}"
REFUSED_WITH_THE_USAGE: Final[list[tuple[tuple[str, ...], str]]] = [
    (
        (
            "traverse",
            "flowing",
            "--liquid-rate",
            "54",
            "--pressure",
            "0.5 MPa",
            "--start",
            "outlet",
        ),
        f"rodlift traverse: error: argument --liquid-rate: {QUANTITY.format(repr('54'))}",
    ),
    (
        (
            "traverse",
            "flowing",
            "--liquid-rate",
            "54 psi",
            "--pressure",
            "5 bar",
            "--start",
            "inlet",
        ),
        "rodlift traverse: error: argument --liquid-rate: unit must be a unit of liquid_rate, "
        "one of m3/s, m3/d, bbl/d, got 'psi', which is a unit of pressure, of "
        "pressure_difference and of stress",
    ),
    (
        ("traverse", "flowing", *DOWN, "--profile-points", "1"),
        f"rodlift traverse: error: argument --profile-points: {COUNT.format(repr('1'))}",
    ),
    (
        ("temperature", "flowing", "--profile-points", "10001"),
        f"rodlift temperature: error: argument --profile-points: {COUNT.format(repr('10001'))}",
    ),
    (
        ("temperature", "flowing", "--liquid-rate", "54"),
        f"rodlift temperature: error: argument --liquid-rate: {QUANTITY.format(repr('54'))}",
    ),
    (
        ("inflow", "flowing", "--curve-points", "5.0"),
        f"rodlift inflow: error: argument --curve-points: {COUNT.format(repr('5.0'))}",
    ),
    (
        ("inflow", "flowing", "--rate", "30"),
        f"rodlift inflow: error: argument --rate: {QUANTITY.format(repr('30'))}",
    ),
    (
        ("inflow", "flowing", "--pressure", "12"),
        f"rodlift inflow: error: argument --pressure: {QUANTITY.format(repr('12'))}",
    ),
]


@pytest.mark.parametrize(("arguments", "last"), REFUSED_WITH_THE_USAGE)
def test_a_command_line_that_is_refused_gets_the_usage_and_one_line(
    arguments: tuple[str, ...], last: str, well: Callable[[str], str]
) -> None:
    ran = run(arguments[0], well(arguments[1]), *arguments[2:])
    assert (ran.status, ran.out) == (REFUSED, "")
    lines = ran.err.splitlines()
    assert lines[0].startswith(f"usage: rodlift {arguments[0]} ")
    assert lines[-1] == last


@pytest.mark.parametrize(
    ("arguments", "word"),
    [
        (("traverse", "flowing", "--liquid-rate", "54 m3/d", "--pressure", "0.5 MPa"), "--start"),
        (("traverse", "flowing", "--pressure", "0.5 MPa", "--start", "inlet"), "--liquid-rate"),
        (("traverse", "flowing", "--liquid-rate", "54 m3/d", "--start", "inlet"), "--pressure"),
        (("traverse", "flowing", *DOWN[:-1], "top"), "--start"),
        (("traverse", "flowing", *DOWN[:-1], "Outlet"), "--start"),
        (("traverse", "flowing", *DOWN, "--profile"), "--profile"),
        (("traverse", "flowing", *DOWN, "--curves"), "--curves"),
        (("inflow", "flowing", "--pressure", "12 MPa", "--rate", "30 m3/d"), "--rate"),
        (("nodal", "flowing", "--curves", "yes"), "yes"),
        (("nodal", "flowing", "--pressure", "12 MPa"), "--pressure"),
        (("temperature",), "CASE"),
    ],
    ids=lambda value: " ".join(value) if isinstance(value, tuple) else None,
)
def test_a_command_line_of_another_form_is_refused(
    arguments: tuple[str, ...], word: str, well: Callable[[str], str]
) -> None:
    """In the words of ``argparse``, which change with the version of Python."""
    ran = run(arguments[0], *(well(name) for name in arguments[1:2]), *arguments[2:])
    assert (ran.status, ran.out) == (REFUSED, "")
    assert ran.err.startswith("usage: rodlift ")  # of the command, or of the program
    assert ": error: " in ran.err.splitlines()[-1]
    assert word in ran.err.splitlines()[-1]


@pytest.mark.parametrize(
    "text",
    ["2", "3", "40", "9999", "10000", "0002", "00000000000000000000000000000010000"],
)
def test_a_count_of_points_is_a_whole_number_within_its_bounds(text: str) -> None:
    assert _cli._points(text) == int(text)


@pytest.mark.parametrize(
    "text",
    [
        "", "0", "1", "10001", "-3", "+3", " 3", "3 ", "3\n", "3.0", "1e3", "1_000", "three",
        "0x10", "٣", "³", "9" * 5000, "9" * 100_000,
    ],
)  # fmt: skip
def test_what_is_not_a_count_of_points_is_refused_in_a_few_words(text: str) -> None:
    with pytest.raises(argparse.ArgumentTypeError) as refusal:
        _cli._points(text)
    message = str(refusal.value)
    assert message.startswith("must be a whole number from 2 to 10000, got '")
    assert len(message) < 200


@settings(max_examples=200, deadline=None)
@given(text=st.integers(-5, 20_000).map(str) | st.text(max_size=8))
def test_any_text_is_a_count_within_the_bounds_or_is_refused(text: str) -> None:
    try:
        count = _cli._points(text)
    except argparse.ArgumentTypeError:
        assert not (text.isascii() and text.isdigit() and 2 <= int(text) <= 10_000)
    else:
        assert 2 <= count <= 10_000
        assert text.isascii()
        assert text.isdigit()
        assert count == int(text)


def test_the_most_points_of_a_command_are_more_than_those_of_a_tool() -> None:
    """A program reads what a model would not: the bound of a command is on its memory."""
    assert _cli._MOST_POINTS == 10_000 > MOST_POINTS


#: What a calculation refuses: the command, the well, the options, and the arguments with
#: which the calculation is called for the same refusal.
REFUSED_BY_THE_LIBRARY: Final[list[tuple[str, str, tuple[str, ...], dict[str, Any]]]] = [
    (
        "traverse", "flowing", (*DOWN, "--method", "begs_brill"),
        {"liquid_rate": per_day(54.0), "pressure": 0.5e6, "start": "outlet",
         "method": "begs_brill"},
    ),
    (
        "traverse", "flowing", (*DOWN, "--temperature-model", "duns_ros"),
        {"liquid_rate": per_day(54.0), "pressure": 0.5e6, "start": "outlet",
         "temperature_model": "duns_ros"},
    ),
    (
        "traverse", "flowing", (*DOWN, "--liquid-viscosity-method", ""),
        {"liquid_rate": per_day(54.0), "pressure": 0.5e6, "start": "outlet",
         "liquid_viscosity_method": ""},
    ),
    (
        "traverse", "flowing", (*DOWN, "--liquid-density-method", "k" * 5000),
        {"liquid_rate": per_day(54.0), "pressure": 0.5e6, "start": "outlet",
         "liquid_density_method": "k" * 5000},
    ),
    (
        "traverse", "flowing",
        ("--liquid-rate", "-54 m3/d", "--pressure", "0.5 MPa", "--start", "outlet"),
        {"liquid_rate": per_day(-54.0), "pressure": 0.5e6, "start": "outlet"},
    ),
    (
        "traverse", "flowing",
        ("--liquid-rate", "54 m3/d", "--pressure", "-200 psig", "--start", "outlet"),
        {"liquid_rate": per_day(54.0), "pressure": units.to_si(-200.0, "psig", kind="pressure"),
         "start": "outlet"},
    ),
    ("traverse", "fluid_alone", DOWN, {"liquid_rate": per_day(54.0), "pressure": 0.5e6,
                                      "start": "outlet"}),
    ("temperature", "fluid_alone", (), {}),
    ("temperature", "flowing", ("--liquid-rate", "54 m3/d"), {"liquid_rate": per_day(54.0)}),
    (
        "temperature", "flowing", ("--temperature-model", "shiu_beggs"),
        {"temperature_model": "shiu_beggs"},
    ),
    ("temperature", "flowing", ("--temperature-model", "exact"), {"temperature_model": "exact"}),
    ("inflow", "fluid_alone", (), {}),
    ("inflow", "flowing", ("--pressure", "20 MPa"), {"pressure": 20.0e6}),
    ("inflow", "flowing", ("--rate", "500 m3/d"), {"rate": per_day(500.0)}),
    ("nodal", "fluid_alone", (), {}),
    ("nodal", "without_a_wellhead_pressure", (), {}),
    ("nodal", "flowing", ("--method", "linear"), {"method": "linear"}),
]  # fmt: skip


@pytest.mark.parametrize(
    ("command", "name", "options", "keywords"),
    REFUSED_BY_THE_LIBRARY,
    ids=[" ".join([each[0], each[1], *each[2]])[:70] for each in REFUSED_BY_THE_LIBRARY],
)
def test_what_the_calculation_refuses_is_said_in_one_line_without_the_usage(
    command: str,
    name: str,
    options: tuple[str, ...],
    keywords: dict[str, Any],
    well: Callable[[str], str],
) -> None:
    """In the words of the calculation, which the tool of the command has too."""
    with pytest.raises(InvalidInputError) as refusal:
        CALCULATIONS[command](case_of(name), **keywords)
    ran = run(command, well(name), *options)
    assert (ran.status, ran.out) == (REFUSED, "")
    assert ran.err.count("\n") == 1
    said = ran.err.removesuffix("\n").removeprefix(f"rodlift {command}: error: ")
    message = one_line(str(refusal.value))
    if len(message) < 1000:
        assert said == message
    else:  # a line of bounded length, with the two ends of the message
        assert len(said) < 1200
        assert (said[:400], said[-400:]) == (message[:400], message[-400:])
    with_json = run(command, well(name), *options, "--json")
    assert (with_json.status, with_json.out, with_json.err) == (REFUSED, "", ran.err)


@pytest.mark.parametrize("command", list(ASKED))
def test_a_file_that_cannot_be_written_is_refused_and_no_result_is_written(
    command: str, well: Callable[[str], str], tmp_path: Path
) -> None:
    _, _, option = ON_REQUEST[command]
    name, options = ASKED[command]
    if command == "nodal":
        name = "shallow_and_cold"  # whose search has nothing to compute
    words = (command, well(name), *options, option)
    # A dash is the standard input and the standard output elsewhere, and no file here.
    assert refused(*words, "-") == (
        f"rodlift {command}: error: {option} takes the name of a file, and - is not one: the "
        "standard output has the result"
    )
    assert not Path("-").exists()
    # The case itself, by its name or by another name of the same file.
    before = Path(well(name)).read_bytes()
    same = f"rodlift {command}: error: {option} names the file of the case, which it would replace"
    assert refused(*words, well(name)) == same
    other_name = os.path.join(os.path.dirname(well(name)), ".", f"{name}.json")
    assert other_name != well(name)
    assert refused(*words, other_name) == same
    assert Path(well(name)).read_bytes() == before
    # A folder that is not there, a folder, and a name that no file can have.
    nowhere = tmp_path / "nowhere" / "written.csv"
    assert refused(*words, str(nowhere)).startswith(f"rodlift {command}: error: {nowhere}: ")
    assert refused(*words, str(tmp_path)).startswith(f"rodlift {command}: error: ")
    assert refused(*words, "written\0.csv").startswith(
        f"rodlift {command}: error: {option} takes the name of a file, got 'written\\x00.csv': "
    )
    assert list(tmp_path.iterdir()) == []


def test_the_file_of_a_case_on_the_standard_input_is_refused_too(
    well: Callable[[str], str], tmp_path: Path
) -> None:
    """``rodlift traverse - ... --profile-csv well.json < well.json`` would replace the case."""
    case = tmp_path / "well.json"
    case.write_bytes(Path(well("flowing")).read_bytes())
    kept = case.read_bytes()
    same = (
        "rodlift traverse: error: --profile-csv names the file of the case, which it would "
        "replace\n"
    )
    for name in (str(case), os.path.join(str(tmp_path), ".", "well.json")):
        with case.open(encoding="utf-8") as given:
            ran = run("traverse", "-", *DOWN, "--profile-csv", name, stdin=given)
        assert (ran.status, ran.out, ran.err) == (REFUSED, "", same), name
        assert case.read_bytes() == kept
    if os.path.isdir("/dev/fd"):  # the file, and a pipe, by the name that the system gives
        reading, writing = os.pipe()
        os.write(writing, kept)
        os.close(writing)
        for opened in (case.open(encoding="utf-8"), os.fdopen(reading, encoding="utf-8")):
            with opened as given:
                name = f"/dev/fd/{given.fileno()}"
                alike = os.path.samestat(os.stat(name), os.fstat(given.fileno()))
                ran = run("traverse", "-", *DOWN, "--profile-csv", name, stdin=given)
            # Linux gives that name the status of the file or of the pipe. macOS gives it one
            # of its own, that of a descriptor open for reading, which it does not open for
            # writing.
            refusal = same if alike else f"rodlift traverse: error: {name}: Permission denied\n"
            assert (ran.status, ran.out, ran.err) == (REFUSED, "", refusal)
            assert case.read_bytes() == kept
    # Another file is written, and a standard input that is not a file is not compared.
    other = tmp_path / "profile.csv"
    with case.open(encoding="utf-8") as given:
        ran = run("traverse", "-", *DOWN, "--profile-csv", str(other), stdin=given)
    assert (ran.status, ran.err) == (OK, "")
    assert other.read_bytes().startswith(b"distance (m),")
    other.unlink()
    ran = run("traverse", "-", *DOWN, "--profile-csv", str(other), stdin=kept.decode("utf-8"))
    assert (ran.status, ran.err) == (OK, "")
    assert other.read_bytes().startswith(b"distance (m),")
    assert case.read_bytes() == kept


class _Given:
    """A standard input as the system has it: a number of a file descriptor."""

    def fileno(self) -> int:
        return 0


@pytest.mark.parametrize(
    ("given", "named", "the_case"),
    [
        ((stat.S_IFREG | 0o644, 7, 3), (stat.S_IFREG | 0o644, 7, 3), True),
        ((stat.S_IFIFO | 0o600, 9, 1), (stat.S_IFIFO | 0o600, 9, 1), True),  # a pipe, on Linux
        ((stat.S_IFREG | 0o644, 7, 3), (stat.S_IFREG | 0o644, 8, 3), False),
        (
            (stat.S_IFIFO, 0, 0),
            (stat.S_IFCHR, 0, 0),
            False,
        ),  # a pipe and the null device, on Windows
    ],
)
def test_the_standard_input_is_the_file_of_the_case_where_it_has_an_identity(
    given: tuple[int, int, int], named: tuple[int, int, int], the_case: bool
) -> None:
    """What the system says of the standard input and of a name: its kind, inode and device."""
    of_the_input = os.stat_result((*given, 1, 0, 0, 0, 0, 0, 0))
    of_the_name = os.stat_result((*named, 1, 0, 0, 0, 0, 0, 0))
    with (
        mock.patch.object(sys, "stdin", _Given()),
        mock.patch.object(os, "fstat", return_value=of_the_input),
        mock.patch.object(os, "stat", return_value=of_the_name),
    ):
        assert _cli._one_file("named.csv", "-") is the_case


@pytest.mark.parametrize(
    ("command", "option", "count", "part"),
    [
        ("temperature", "--profile-csv", "--profile-points", "profile"),
        ("inflow", "--curve-csv", "--curve-points", "curve"),
    ],
)
def test_a_file_without_the_count_of_its_points_is_refused(
    command: str, option: str, count: str, part: str, well: Callable[[str], str], tmp_path: Path
) -> None:
    file = tmp_path / "written.csv"
    assert refused(command, well("flowing"), option, str(file)) == (
        f"rodlift {command}: error: {option} is given without {count}, which says how many "
        f"points the {part} has"
    )
    assert not file.exists()
    assert run(command, well("flowing"), option, str(file), count, "2").status == OK
    assert len(rows_of(file)[1]) == 2


def test_no_file_is_written_for_a_calculation_that_is_refused(
    well: Callable[[str], str], tmp_path: Path
) -> None:
    file = tmp_path / "written.csv"
    for words in (
        ("traverse", well("flowing"), *DOWN, "--method", "nothing", "--profile-csv", str(file)),
        ("traverse", well("fluid_alone"), *DOWN, "--profile-csv", str(file)),
        ("traverse", str(tmp_path / "nothing.json"), *DOWN, "--profile-csv", str(file)),
        ("inflow", well("flowing"), "--rate", "500 m3/d", "--curve-points", "3", "--curve-csv",
         str(file)),
        ("nodal", well("without_a_wellhead_pressure"), "--curves-csv", str(file)),
    ):  # fmt: skip
        assert run(*words).status == REFUSED
        assert not file.exists()


def test_a_long_command_line_is_refused_in_a_line_of_bounded_length(
    well: Callable[[str], str],
) -> None:
    long = "k" * 100_000
    for words in (
        ("traverse", well("flowing"), *DOWN, "--method", long),
        ("traverse", well("flowing"), *DOWN[:-1], long),
        ("traverse", well("flowing"), *DOWN, "--profile-points", "9" * 100_000),
        ("traverse", well("flowing"), *DOWN, "--profile-csv", long),
        ("traverse", well("flowing"), "--liquid-rate", f"1 {long}", *DOWN[2:]),
        ("temperature", well("flowing"), "--temperature-model", long),
        ("inflow", well("flowing"), "--curve-points", "3", "--curve-csv", long),
        ("nodal", well("flowing"), "--method", long),
        ("nodal", well("shallow_and_cold"), "--curves-csv", long),
        ("nodal", long),
    ):
        ran = run(*words)
        assert (ran.status, ran.out) == (REFUSED, ""), words[:1]
        assert max(len(line) for line in ran.err.splitlines()) < 1200, words[0]


# --------------------------------------------------------------------------- #
# A calculation that ran and did not succeed
# --------------------------------------------------------------------------- #
def test_a_traverse_that_runs_out_of_pressure_is_written_and_the_status_is_one(
    well: Callable[[str], str], tmp_path: Path
) -> None:
    words = ("traverse", well("flowing"), "--liquid-rate", "54 m3/d", "--pressure", "0.5 MPa")
    file = tmp_path / "profile.csv"
    answer = written(*words, "--start", "inlet", "--profile-csv", str(file))
    assert answer["status"] == "below_atmospheric"
    assert answer["message"] == MEANINGS["below_atmospheric"]
    assert answer["result"]["end_pressure"] == {"value": None, "unit": "Pa"}
    stopped = answer["result"]["last_distance"]["value"]
    assert 200.0 < stopped < 300.0  # m from the inlet, of 1,500
    # The file has the nodes that the march reached, up to where it stopped.
    _, others = rows_of(file)
    assert len(others) == answer["result"]["nodes"]
    assert float(others[0][0]) == 0.0
    assert float(others[-1][0]) == stopped
    table = run(*words, "--start", "inlet")
    assert table.status == NOT_OK
    lines = table.out.splitlines()
    assert lines[0] == f"status: below_atmospheric: {MEANINGS['below_atmospheric']}"
    assert ["end_pressure", "-"] in [cells(line) for line in lines]
    assert table.err == (
        f"warning: RodliftWarning: traverse stopped {stopped:.6g} m from its start: the "
        "pressure would fall below atmospheric; the result ends where it stopped\n"
    )


# --------------------------------------------------------------------------- #
# Any quantity in any unit
# --------------------------------------------------------------------------- #
def as_option(named: dict[str, str] | None) -> list[str]:
    """The option ``--units`` that names what the argument ``units`` of a tool names."""
    if not named:
        return []
    items = [unit if kind == "system" else f"{kind}={unit}" for kind, unit in named.items()]
    return ["--units", ",".join(items)]


@settings(max_examples=40, deadline=None)
@given(
    data=st.data(),
    liquid_rate=st.floats(1.0, 500.0),
    pressure=st.floats(2.0e5, 3.0e7),
    start=st.sampled_from(["inlet", "outlet"]),
    method=st.none() | st.sampled_from(KINDS["pressure_gradient"].names),
    points=st.none() | st.integers(2, 60),
    to_a_file=st.booleans(),
    units_=shown_units("pressure_traverse"),
)
def test_any_traverse_in_any_units_is_what_the_calculation_gives(
    data: st.DataObject,
    liquid_rate: float,
    pressure: float,
    start: str,
    method: str | None,
    points: int | None,
    to_a_file: bool,
    units_: tuple[dict[str, str] | None, Units],
    folder: Path,
) -> None:
    """The quantities of the command line are read as ``to_si`` reads them, in any unit."""
    rate_given, rate_in_si = quantity_in(data.draw, per_day(liquid_rate), "liquid_rate")
    pressure_given, pressure_in_si = quantity_in(data.draw, pressure, "pressure")
    file = folder / "drawn.csv"
    file.unlink(missing_ok=True)
    words = [
        "traverse", str(folder / "shallow.json"),
        "--liquid-rate", f"{rate_given['value']!r} {rate_given['unit']}",
        "--pressure", f"{pressure_given['value']!r} {pressure_given['unit']}",
        "--start", start,
        *(() if method is None else ("--method", method)),
        *(() if points is None else ("--profile-points", str(points))),
        *(("--profile-csv", str(file)) if to_a_file else ()),
        *as_option(units_[0]),
    ]  # fmt: skip
    with collect() as said:
        try:
            direct: Answer | InvalidInputError = pressure_traverse(
                case_of("shallow"),
                liquid_rate=rate_in_si,
                pressure=pressure_in_si,
                start=start,  # type: ignore[arg-type]
                method=method,
                profile_points=10**9 if to_a_file and points is None else points,
            )
        except InvalidInputError as error:
            direct = error
    if isinstance(direct, InvalidInputError):
        assert refused(*words) == f"rodlift traverse: error: {one_line(str(direct))}"
        assert not file.exists()
        return
    expected = written_as_given(
        Answer(
            direct.command,
            direct.result,
            status=direct.status,
            inputs=direct.inputs,
            methods=direct.methods,
            warnings=distinct([*said, *direct.warnings]),
        ),
        units_[1],
        {"liquid_rate": rate_given, "pressure": pressure_given},
    )
    answer = written(*words)
    if not to_a_file:
        assert answer == expected
        assert not file.exists()
        return
    profile = expected["result"].pop("profile")
    expected["inputs"]["profile_csv"] = str(file)
    assert answer == expected
    names, values = as_columns(profile)
    first, others = rows_of(file)
    assert first == names
    assert others == [
        ["" if each is None else str(each) for each in point] for point in zip(*values, strict=True)
    ]
    for column, numbers in zip(zip(*others, strict=True), values[:4], strict=False):
        assert [float(text) for text in column] == numbers  # digit for digit


@settings(max_examples=40, deadline=None)
@given(
    data=st.data(),
    relationship=st.one_of(
        STRATEGIES["LinearIPR"],
        STRATEGIES["VogelIPR"],
        STRATEGIES["FetkovichIPR"],
        STRATEGIES["WigginsIPR"],
        STRATEGIES["CompositeIPR"],
    ),
    where=st.floats(0.0, 1.0),
    which=st.sampled_from(["pressure", "rate", None]),
    points=st.none() | st.integers(2, 60),
    units_=shown_units("inflow"),
)
def test_any_inflow_in_any_units_is_what_the_calculation_gives(
    data: st.DataObject,
    relationship: Any,
    where: float,
    which: str | None,
    points: int | None,
    units_: tuple[dict[str, str] | None, Units],
    folder: Path,
) -> None:
    name = type(relationship).__name__
    file = folder / "drawn.json"
    case = {"format_version": FORMAT_VERSION, "inflow": {"type": name, **relationship.to_dict()}}
    file.write_text(json.dumps(case), encoding="utf-8")
    words = ["inflow", str(file)]
    asked: dict[str, float] = {}
    given_: dict[str, Any] = {}
    if which == "pressure":
        given_["pressure"], asked["pressure"] = quantity_in(
            data.draw, where * relationship.reservoir_pressure, "pressure"
        )
    elif which == "rate":
        given_["rate"], asked["rate"] = quantity_in(
            data.draw, where * relationship.max_rate, "liquid_rate"
        )
    for each, value in given_.items():
        words += [f"--{each}", f"{value['value']!r} {value['unit']}"]
    words += [*(() if points is None else ("--curve-points", str(points))), *as_option(units_[0])]
    with collect() as said:
        read = load(file)
        try:
            direct: Answer | InvalidInputError = inflow(read, curve_points=points, **asked)
        except InvalidInputError as error:  # a point that the conversions put off the curve
            direct = error
    if isinstance(direct, InvalidInputError):
        assert refused(*words) == f"rodlift inflow: error: {one_line(str(direct))}"
        return
    expected = Answer(
        direct.command,
        direct.result,
        inputs=direct.inputs,
        methods=direct.methods,
        warnings=distinct([*said, *direct.warnings]),
    )
    answer = written(*words)
    assert answer == written_as_given(expected, units_[1], given_)
    assert answer["result"]["relationship"] == name
