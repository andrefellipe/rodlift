"""The commands of the rod pump: ``pump``, ``simulate``, ``checks``, ``diagnose``, ``unit`` (#384).

``tests/test_cli.py`` holds what every command follows: the snapshot, the help with its
example, the exit statuses, what the program does with its streams and with anything on
its command line. ``tests/test_cli_flow.py`` holds the rules of a part of a result in a
CSV file, which the cards, the torque and the cycle follow too. ``tests/test_tools_rodpump.py``
holds the calculations that these commands run, which the tools of the same names run:
every status, every warning, the cards and the checks. These tests hold what is
particular to the five commands:

- the examples of *Getting started* and of *Designing a rod-pumped well* through the
  commands, with the numbers of those pages;
- each command against the direct call of the library, to the last digit, and against
  its tool: one case gives one JSON, and a command has the arguments of its tool but for
  those that it reads from its case and from the file of a card;
- every option, passed on to the calculation, and the counterbalance of a unit as options;
- a measured card, read from a CSV file, and what is refused of one;
- the table of a result with its parts within parts, and the CSV files of the cards, of
  the torque and of the cycle;
- what a command refuses, and the exit status of a calculation that ran and has another
  status than ``"ok"``.
"""

from __future__ import annotations

import argparse
import dataclasses
import functools
import inspect
import io
import json
import math
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Final, TextIO, cast

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import rodlift.nodal
import rodlift.rodpump
from rodlift import _cli, units
from rodlift._calculations import FORMER_KEYS, Answer
from rodlift._cli import NOT_OK, OK, REFUSED, reference
from rodlift._status import MEANINGS
from rodlift._tools import TOOLS, call
from rodlift.case import FORMAT_VERSION, Case, SurfaceCard, load
from rodlift.exceptions import InvalidInputError, UnitsWarning
from rodlift.rodpump import (
    SERVICE_FACTORS,
    AirCounterbalance,
    CrankCounterbalance,
    PumpingUnit,
    RodPumpResult,
    check_pumping_unit,
    optimum_counterbalance,
    parse_unit_designation,
    rod_string_loading,
    torque_analysis,
)
from test_cli_flow import (
    as_columns,
    as_text,
    cells,
    columns_as_lines,
    one_line,
    refused,
    rows_of,
    run,
    written,
)
from test_tools_rodpump import (
    AIR_BALANCED,
    AIR_CYLINDER,
    COARSE,
    DESIGNS,
    IN_CELSIUS_AS_KELVIN,
    ON_A_COARSE_GRID,
    PUMPS,
    WATER,
    conditions_of,
    design,
    linear,
    pump_with,
    the_point,
    the_pump,
    the_rod_string,
    the_unit,
    without,
)
from test_tools_rodpump import WELLS as AT_EACH_STATUS
from tool_arguments import (
    FLUID,
    INFLOW,
    PUMPED,
    ROD_PUMP,
    RODS,
    SHALLOW_PUMPED,
    UNIT_DESIGNATION,
    VALID_ROD_PUMP,
    WELL,
    quantity,
    quantity_in,
    shown_units,
    unit_names,
)

#: The tools of the rod pump, and the command of each.
ROD_PUMP_COMMANDS: Final = {
    "rod_pump_operating_point": "pump",
    "rod_pump_simulate": "simulate",
    "rod_pump_design_checks": "checks",
    "rod_pump_diagnose": "diagnose",
    "pumping_unit_kinematics": "unit",
}
#: The part of a result that each command writes on request: its place in the result,
#: the option that asks for it, and the option that names a CSV file for it.
ON_REQUEST: Final[dict[str, tuple[tuple[str, ...], str, str]]] = {
    "pump": (("pump", "cards"), "--card-points", "--card-csv"),
    "simulate": (("cards",), "--card-points", "--card-csv"),
    "checks": (("torque", "cycle"), "--torque-points", "--torque-csv"),
    "diagnose": (("card",), "--card-points", "--card-csv"),
    "unit": (("cycle",), "--cycle-points", "--cycle-csv"),
}
PARTS: Final = ("fluid", "well", "inflow", "rod_pump", "options")
DAY: Final = units.M3_PER_DAY
#: The motion of a polished rod that no pumping unit gives: a harmonic one.
HARMONIC: Final[dict[str, Any]] = {
    "type": "SurfaceMotion.harmonic",
    "stroke_length": quantity(60.0, "in"),
    "strokes_per_minute": quantity(12.0, "1/min"),
}


def parts_of(arguments: Mapping[str, Any]) -> dict[str, Any]:
    """The parts of a case among the arguments of a tool."""
    return {part: value for part, value in arguments.items() if part in PARTS}


def design_name(diameter: float, speed: float) -> str:
    """The name of the file of one design of *Designing a rod-pumped well*."""
    return f"design_{diameter}_{speed}"


#: The wells of these tests, as the parts of a case: each is a file of the fixture.
WELLS: Final[dict[str, dict[str, Any]]] = {
    "pumped": PUMPED,  # the rod-pumped well of Getting started, section 5
    "shallow": SHALLOW_PUMPED,  # a pump at 300 m on a grid of 200 points: a quick one
    "coarse": parts_of(ON_A_COARSE_GRID),  # Getting started on a grid of 300 points
    # One centimetre between the valves at rest: the plunger tags.
    "tagging": {
        **parts_of(ON_A_COARSE_GRID),
        "rod_pump": pump_with(dead_space=quantity(1.0, "cm")),
    },
    # Temperatures in degrees Celsius with the unit of kelvin: the fluid has no value.
    "cold": {**PUMPED, "options": COARSE, "well": IN_CELSIUS_AS_KELVIN},
    "flowing": {"fluid": FLUID, "well": WELL, "inflow": INFLOW},  # without a rod pump
    "harmonic": {**SHALLOW_PUMPED, "rod_pump": {**SHALLOW_PUMPED["rod_pump"], "motion": HARMONIC}},
    "air_balanced": {**PUMPED, "options": COARSE, "rod_pump": {**ROD_PUMP, "motion": AIR_BALANCED}},
    **{
        design_name(diameter, speed): parts_of(design(diameter, speed))
        for diameter, speed in DESIGNS
    },
}
#: A measured card of sixteen points, equally spaced in time over one cycle: a stroke of
#: 2.4 m, and loads from 18 to 42 kN.
CARD: Final = "position (m),load (N)\n" + "".join(
    f"{1.2 * (1.0 - math.cos(angle))!r},{30e3 + 12e3 * math.sin(angle)!r}\n"
    for angle in (2.0 * math.pi * point / 16 for point in range(16))
)
#: The options of the operating point of *Getting started*, section 5.
OF_THE_POINT: Final = (
    "--damping-viscosity", "0.005 Pa.s", "--plunger-clearance", "0.004 in",
    "--plunger-length", "48 in",
)  # fmt: skip
#: The options of the operating points of *Designing a rod-pumped well*, section 3.
OF_THE_DESIGNS: Final = (
    *OF_THE_POINT, "--pressure-below-pump", "30 psi", "--units", "field",
)  # fmt: skip
#: A simulation of the shallow well, as the tools of these tests have it.
AT_10_BAR: Final = ("--intake-pressure", "10 bar", "--damping-viscosity", "2 cP")
#: A diagnosis of the card of these tests.
OF_THE_CARD: Final = ("--strokes-per-minute", "8 spm", "--discharge-pressure", "11.77 MPa")


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A folder with the wells of these tests, each a case file of JSON, and a card."""
    path = tmp_path_factory.mktemp("wells")
    for name, parts in WELLS.items():
        case = {"format_version": FORMAT_VERSION, **parts}
        (path / f"{name}.json").write_text(json.dumps(case), encoding="utf-8")
    (path / "card.csv").write_text(CARD, encoding="utf-8")
    return path


@pytest.fixture
def well(folder: Path) -> Callable[[str], str]:
    """The file of a well of these tests, by its name."""
    return lambda name: str(folder / f"{name}.json")


@pytest.fixture
def card(folder: Path) -> str:
    """The file of the card of these tests."""
    return str(folder / "card.csv")


@pytest.fixture(autouse=True)
def elsewhere(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test runs in an empty folder of its own, where a file that is not to be written
    would land: not in the repository, and not where the next test looks."""
    monkeypatch.chdir(tmp_path_factory.mktemp("here"))


def case_of(name: str) -> Case:
    """A well of these tests as the library reads it."""
    return Case.from_dict({"format_version": FORMAT_VERSION, **WELLS[name]})


def at(data: Mapping[str, Any], place: tuple[str, ...]) -> Any:
    """What a result has at a place, as ``("pump", "cards")``."""
    for name in place:
        data = data[name]
    return data


def but(data: Mapping[str, Any], place: tuple[str, ...]) -> dict[str, Any]:
    """A result without what it has at a place, and the rest as it is."""
    name, *deeper = place
    if not deeper:
        return {key: value for key, value in data.items() if key != name}
    return {**data, name: but(data[name], tuple(deeper))}


def column(path: Path, name: str) -> list[float]:
    """The numbers of one column of a CSV file of the program, by its name and unit."""
    first, others = rows_of(path)
    place = first.index(name)
    return [float(row[place]) for row in others]


# --------------------------------------------------------------------------- #
# The wells, and the examples of Getting started
# --------------------------------------------------------------------------- #
def test_the_wells_of_these_tests_are_read_as_the_library_builds_them(folder: Path) -> None:
    for name in WELLS:
        if name == "cold":  # whose temperatures are those of degrees Celsius, as kelvin
            with pytest.warns(UnitsWarning, match="K is outside 200-700 K"):
                assert load(folder / f"{name}.json") == case_of(name)
            continue
        assert load(folder / f"{name}.json") == case_of(name)
    assert isinstance(case_of("pumped").need("rod_pump").motion, PumpingUnit)


@pytest.fixture(scope="module")
def point(folder: Path) -> dict[str, Any]:
    """The operating point of *Getting started* through ``rodlift pump``, its cards in a file."""
    cards = folder / "cards.csv"
    return written("pump", str(folder / "pumped.json"), *OF_THE_POINT, "--card-csv", str(cards))


@pytest.mark.stored_output
def test_the_rod_pump_of_getting_started_balances_its_well_as_its_page_says(
    point: dict[str, Any],
) -> None:
    """*Getting started*, section 5: 21.4 m³/d at 4.6 MPa, 54 and 29 kN, 2.12 m and 94 %."""
    assert (point["command"], point["status"]) == ("pump", "ok")
    result = point["result"]
    assert result["rate"]["value"] / DAY == pytest.approx(21.4, abs=0.05)
    assert result["intake_pressure"]["value"] / 1e6 == pytest.approx(4.6, abs=0.05)
    pump = result["pump"]
    assert pump["status"] == "ok"
    assert pump["stroke_length"]["value"] == pytest.approx(2.24, abs=0.005)
    assert pump["peak_polished_rod_load"]["value"] / 1e3 == pytest.approx(54, abs=0.5)
    assert pump["minimum_polished_rod_load"]["value"] / 1e3 == pytest.approx(29, abs=0.5)
    assert pump["pump_stroke"]["value"] == pytest.approx(2.12, abs=0.005)
    taking_in = pump["effective_pump_stroke"]["value"] / pump["pump_stroke"]["value"]
    assert taking_in == pytest.approx(0.94, abs=0.005)
    assert point["methods"]["plunger_slippage"] == "patterson_2007"
    assert point["warnings"] == []
    assert "cards" not in pump  # which are in the file


@pytest.mark.stored_output
def test_the_unit_and_the_rods_of_getting_started_carry_its_pump(
    point: dict[str, Any], well: Callable[[str], str]
) -> None:
    """*Getting started*, section 6: 70, 57, 103 and 44 % of the ratings, rods at 64 and 56 %."""
    intake = point["result"]["intake_pressure"]["value"]
    service = SERVICE_FACTORS["D"]["salt_water"]
    answer = written(
        "checks", well("pumped"), "--intake-pressure", f"{intake!r} Pa",
        "--damping-viscosity", "0.005 Pa.s", "--unit-rating", UNIT_DESIGNATION,
        "--service-factor", repr(service),
    )  # fmt: skip
    assert (answer["command"], answer["status"]) == ("checks", "ok")
    unit = answer["result"]["pumping_unit"]
    assert unit["torque_loading_percent"] == pytest.approx(70, abs=0.5)
    assert unit["structure_loading_percent"] == pytest.approx(57, abs=0.5)
    assert unit["stroke_loading_percent"] == pytest.approx(103, abs=0.5)
    assert unit["speed_loading_percent"] == pytest.approx(44, abs=0.5)
    assert unit["ok"] is True  # the stroke may pass its nominal value by 5 %
    rods = answer["result"]["rod_string"]
    assert rods["loading_percent"] == [pytest.approx(64, abs=0.5), pytest.approx(56, abs=0.5)]
    assert rods["in_compression"] == [False, False]
    assert rods["service_factor"] == service
    assert rods["ok"] is True
    assert answer["result"]["torque"]["counterbalance"] == "optimum"
    assert answer["inputs"]["service_factor"] == service


@pytest.mark.stored_output
def test_the_measured_card_of_getting_started_gives_back_its_pump_card(
    point: dict[str, Any], folder: Path, well: Callable[[str], str], tmp_path: Path
) -> None:
    """*Getting started*, section 7: the file of the cards is a card, and its diagnosis gives
    the pump card of the simulation within 1 % of the fluid load."""
    discharge = point["result"]["pump"]["discharge_pressure"]["value"]
    diagnosed = tmp_path / "pump_card.csv"
    answer = written(
        "diagnose", well("pumped"), str(folder / "cards.csv"), "--strokes-per-minute", "8 spm",
        "--discharge-pressure", f"{discharge!r} Pa", "--wellhead-pressure", "0.5 MPa",
        "--card-csv", str(diagnosed),
    )  # fmt: skip
    assert (answer["command"], answer["status"]) == ("diagnose", "ok")
    assert answer["result"]["plunger_travel"]["value"] == pytest.approx(2.12, abs=0.005)
    assert answer["result"]["points"] == 1500  # every point of the cycle of the simulation
    simulated = np.array(column(folder / "cards.csv", "pump_load (N)"))
    found = np.array(column(diagnosed, "pump_load (N)"))
    assert round(100.0 * np.abs(found - simulated).max() / np.ptp(simulated)) == 1


@pytest.mark.stored_output
def test_the_unit_of_getting_started_has_the_stroke_of_its_page(
    well: Callable[[str], str],
) -> None:
    """*Getting started*, section 5: a polished-rod stroke of about 2.24 m, at 8 strokes/min."""
    answer = written("unit", well("pumped"))
    assert (answer["command"], answer["status"], answer["inputs"]) == ("unit", "ok", {})
    assert answer["result"]["stroke_length"]["value"] == pytest.approx(2.24, abs=0.005)
    assert answer["result"]["period"] == quantity(7.5, "s")  # 60 s for 8 strokes
    assert (answer["methods"], answer["warnings"]) == ({}, [])


# --------------------------------------------------------------------------- #
# Designing a rod-pumped well
# --------------------------------------------------------------------------- #
@pytest.fixture(scope="module")
def designed(folder: Path) -> Callable[[float, float], dict[str, Any]]:
    """The operating point of a design of the guide through ``rodlift pump``: run once."""

    @functools.cache
    def point(diameter: float, speed: float) -> dict[str, Any]:
        path = folder / f"{design_name(diameter, speed)}.json"
        return written("pump", str(path), *OF_THE_DESIGNS)

    return point


@pytest.mark.stored_output
@pytest.mark.parametrize(("diameter", "speed"), DESIGNS)
def test_a_design_of_the_guide_produces_what_its_page_prints(
    diameter: float, speed: float, designed: Callable[[float, float], dict[str, Any]]
) -> None:
    """*Designing a rod-pumped well*, section 3: the line that the page prints for each design."""
    answer = designed(diameter, speed)
    assert answer["status"] == "ok"
    rate, intake = answer["result"]["rate"], answer["result"]["intake_pressure"]
    assert (rate["unit"], intake["unit"]) == ("bbl/d", "psi")
    printed = f"{rate['value']:5.1f} bbl/d, intake {intake['value']:4.0f} psi"
    assert printed == DESIGNS[diameter, speed]


@pytest.mark.stored_output
def test_the_unit_and_the_rods_of_the_design_guide_carry_its_choice(
    designed: Callable[[float, float], dict[str, Any]], well: Callable[[str], str]
) -> None:
    """*Designing a rod-pumped well*, sections 4 and 5."""

    def checks(diameter: float, speed: float) -> dict[str, Any]:
        intake = designed(diameter, speed)["result"]["intake_pressure"]
        answer = written(
            "checks", well(design_name(diameter, speed)),
            "--intake-pressure", f"{intake['value']!r} {intake['unit']}",
            "--damping-viscosity", "0.005 Pa.s", "--unit-rating", UNIT_DESIGNATION,
            "--service-factor", repr(SERVICE_FACTORS["D"]["salt_water"]), "--units", "field",
        )  # fmt: skip
        assert answer["status"] == "ok"
        result: dict[str, Any] = answer["result"]
        return result

    fast = checks(2.0, 10.0)["pumping_unit"]
    assert fast["torque_loading_percent"] == pytest.approx(76.4, abs=0.05)
    assert fast["speed_loading_percent"] == pytest.approx(55, abs=0.5)
    assert fast["ok"] is True  # "within the ratings"
    slow = checks(2.0, 8.0)
    assert slow["pumping_unit"]["torque_loading_percent"] == pytest.approx(71, abs=0.5)
    assert slow["pumping_unit"]["structure_loading_percent"] == pytest.approx(51.5, abs=0.05)
    assert slow["pumping_unit"]["speed_loading_percent"] == pytest.approx(44, abs=0.5)
    rods = slow["rod_string"]
    assert rods["loading_percent"] == [pytest.approx(61, abs=0.5), pytest.approx(57, abs=0.5)]
    assert rods["in_compression"] == [False, False]
    assert rods["tensile_strength"] == {"value": pytest.approx(115_000.0), "unit": "psi"}
    chosen = designed(2.0, 8.0)["result"]
    assert chosen["slippage"] == {"value": pytest.approx(1.6, abs=0.05), "unit": "bbl/d"}
    assert chosen["pump"]["peak_polished_rod_load"]["value"] == pytest.approx(10_960, abs=5)
    pump = chosen["pump"]
    taking_in = pump["effective_pump_stroke"]["value"] / pump["pump_stroke"]["value"]
    assert taking_in == pytest.approx(0.935, abs=0.0005)


# --------------------------------------------------------------------------- #
# Against the library, to the last digit
# --------------------------------------------------------------------------- #
def test_an_operating_point_is_what_the_library_gives_to_the_last_digit(
    well: Callable[[str], str], tmp_path: Path
) -> None:
    case = case_of("shallow")
    direct = rodlift.nodal.rod_pump_operating_point(
        case.need("inflow"),
        case.need("rod_pump"),
        **conditions_of(case),
        damping_viscosity=0.002,
        options=case.options,
    )
    file = tmp_path / "cards.csv"
    answer = written(
        "pump", well("shallow"), "--damping-viscosity", "0.002 Pa.s", "--card-csv", str(file)
    )
    assert answer["status"] == direct.status == "ok"
    assert answer["result"] == {
        "relationship": "LinearIPR",
        "rate": quantity(direct.rate, "m3/s"),
        "intake_pressure": quantity(direct.intake_pressure, "Pa"),
        "bottomhole_pressure": quantity(direct.bottomhole_pressure, "Pa"),
        "slippage": quantity(direct.slippage, "m3/s"),
        "last_intake_pressure": quantity(direct.last_intake_pressure, "Pa"),
        "fillage": 1.0,
        "liquid_fraction": direct.liquid_fraction,
        "pump": {"status": direct.pump.status, **the_pump(direct.pump)},
    }
    assert direct.fillage == 1.0
    # Every point of the cycle in the file, digit for digit.
    for name, values in (
        ("surface_position (m)", direct.pump.surface_position),
        ("surface_load (N)", direct.pump.surface_load),
        ("pump_position (m)", direct.pump.pump_position),
        ("pump_load (N)", direct.pump.pump_load),
    ):
        assert column(file, name) == values.tolist(), name
    assert len(values) == 200  # the points of a cycle of the shallow well


def test_a_simulation_is_what_the_library_gives_to_the_last_digit(
    well: Callable[[str], str],
) -> None:
    case = case_of("shallow")
    direct = rodlift.rodpump.simulate(
        case.need("rod_pump"),
        intake_pressure=1.0e6,
        damping_viscosity=0.002,
        **conditions_of(case),
        options=case.options,
    )
    answer = written(
        "simulate", well("shallow"), "--intake-pressure", "1e6 Pa",
        "--damping-viscosity", "0.002 Pa.s", "--card-points", "7",
    )  # fmt: skip
    assert answer["status"] == direct.status == "ok"
    assert answer["result"] == the_pump(direct, card_points=7)


@pytest.mark.parametrize(("given", "repeated"), [("0.6", 0.6), ("60 %", 0.6), ("6e-1 1", 0.6)])
def test_a_simulation_at_a_fillage_is_what_the_library_gives_to_the_last_digit(
    well: Callable[[str], str], given: str, repeated: float
) -> None:
    """A pump that fills partly: the fillage as a number alone, or with its unit."""
    case = case_of("shallow")
    direct = rodlift.rodpump.simulate(
        case.need("rod_pump"),
        intake_pressure=1.0e6,
        damping_viscosity=0.002,
        fillage=0.6,
        **conditions_of(case),
        options=case.options,
    )
    words = ("--intake-pressure", "1e6 Pa", "--damping-viscosity", "0.002 Pa.s", "--fillage", given)
    answer = written("simulate", well("shallow"), *words)
    assert answer["status"] == direct.status == "ok"
    assert answer["inputs"]["fillage"] == repeated
    assert answer["result"] == the_pump(direct)
    assert answer["result"]["fillage"] == 0.6
    assert answer["result"] != written("simulate", well("shallow"), *words[:4])["result"]
    # The checks of a design take the fillage of their simulation in the same way.
    checked = written("checks", well("shallow"), *words)
    assert checked["inputs"]["fillage"] == repeated
    assert checked["result"]["peak_polished_rod_load"] == answer["result"]["peak_polished_rod_load"]


@pytest.mark.parametrize(
    ("given", "said"),
    [
        ("0", "fillage must be above 0 and at most 1, got 0.0"),
        ("1.2", "fillage must be above 0 and at most 1, got 1.2"),
        ("120 %", "fillage must be above 0 and at most 1, got 1.2"),
        # Too small for the arithmetic of its gas: in the words of the library.
        (
            "5e-324",
            "fillage = 5e-324 is beyond the numbers that the calculation holds, from 1e-30 to "
            "1e+30: check its value and its unit",
        ),
        (
            "1e-31",
            "fillage = 1e-31 is beyond the numbers that the calculation holds, from 1e-30 to "
            "1e+30: check its value and its unit",
        ),
        (
            "half",
            "argument --fillage: must be a finite number, as 0.5, or one with its unit, as "
            "'50 %', got 'half'",
        ),
        (
            "nan",
            "argument --fillage: must be a finite number, as 0.5, or one with its unit, as "
            "'50 %', got 'nan'",
        ),
        (
            "1e999",
            "argument --fillage: must be a finite number, as 0.5, or one with its unit, as "
            "'50 %', got '1e999'",
        ),
        (
            "50 psi",
            "argument --fillage: unit must be a unit of fraction, one of 1, %, got 'psi', which "
            "is a unit of pressure, of pressure_difference and of stress",
        ),
    ],
)
@pytest.mark.parametrize("command", ["simulate", "checks"])
def test_a_fillage_that_is_not_one_is_refused(
    well: Callable[[str], str], command: str, given: str, said: str
) -> None:
    words = (command, well("shallow"), *AT_10_BAR, "--fillage", given)
    assert refused(*words) == f"rodlift {command}: error: {said}"


@pytest.mark.parametrize(
    ("given", "said"),
    [
        ("0 Pa", "intake_pressure must be positive, got 0.0"),
        (
            "1e31 Pa",
            "intake_pressure = 1e+31 is beyond the numbers that the calculation holds, from "
            "1e-30 to 1e+30: check its value and its unit",
        ),
    ],
)
@pytest.mark.parametrize("command", ["simulate", "checks"])
def test_an_intake_pressure_that_is_not_one_is_refused_by_its_name_at_a_fillage(
    well: Callable[[str], str], command: str, given: str, said: str
) -> None:
    """The gas of a fillage is taken at the intake pressure. One that is not a pressure
    is refused by its own name, in the words of the library, and not by a property of
    the fluid there. The check is the one of ``simulate``, which the command reaches
    first and which a run without a fillage has too: the test of the library holds the
    same check of ``discharge_pressure``, which the review of the pull request added."""
    words = (
        command, well("shallow"), "--intake-pressure", given, "--damping-viscosity", "2 cP",
        "--fillage", "0.5",
    )  # fmt: skip
    assert refused(*words) == f"rodlift {command}: error: {said}"


def test_the_checks_are_those_of_the_library_to_the_last_digit(
    well: Callable[[str], str], tmp_path: Path
) -> None:
    """The four functions of the library that *Getting started* calls, one after the other."""
    case = case_of("shallow")
    found = rodlift.rodpump.simulate(
        case.need("rod_pump"),
        intake_pressure=1.0e6,
        damping_viscosity=0.002,
        **conditions_of(case),
        options=case.options,
    )
    unit = found.motion
    assert isinstance(unit, PumpingUnit)
    moment = optimum_counterbalance(found, unit)
    torque = torque_analysis(found, unit, CrankCounterbalance(max_moment=moment))
    rating = parse_unit_designation(UNIT_DESIGNATION)
    file = tmp_path / "torque.csv"
    answer = written(
        "checks", well("shallow"), "--intake-pressure", "1e6 Pa",
        "--damping-viscosity", "0.002 Pa.s", "--unit-rating", UNIT_DESIGNATION,
        "--service-factor", "0.65", "--torque-csv", str(file),
    )  # fmt: skip
    assert answer["status"] == "ok"
    result = answer["result"]
    assert result["rod_string"] == the_rod_string(
        rod_string_loading(found, service_factor=0.65), service_factor=0.65
    )
    assert result["torque"] == {
        "counterbalance": "optimum",
        "max_moment": quantity(moment, "N.m"),
        "peak": quantity(torque.peak, "N.m"),
        "minimum": quantity(torque.minimum, "N.m"),
        "cyclic_load_factor": torque.cyclic_load_factor,
    }
    assert result["pumping_unit"] == the_unit(rating, check_pumping_unit(rating, found, torque))
    # The torque over the whole cycle in the file, digit for digit.
    for name, values in (
        ("crank_angle (rad)", torque.theta),
        ("rod (N.m)", torque.rod),
        ("counterbalance (N.m)", torque.counterbalance),
        ("net (N.m)", torque.net),
    ):
        assert column(file, name) == values.tolist(), name


def test_a_diagnosis_is_what_the_library_gives_to_the_last_digit(
    well: Callable[[str], str], tmp_path: Path
) -> None:
    """A card in feet and pounds, which the library is given in SI."""
    position = [0.0, 1.5, 3.0, 4.5, 6.0, 4.5, 3.0, 1.5]  # ft
    load = [6700.0, 10100.0, 11200.0, 11700.0, 11200.0, 7900.0, 6700.0, 6500.0]  # lbf
    measured = tmp_path / "measured.csv"
    measured.write_text(
        "position (ft),load (lbf)\n"
        + "".join(f"{x!r},{y!r}\n" for x, y in zip(position, load, strict=True)),
        encoding="utf-8",
    )
    direct = rodlift.rodpump.diagnose(
        case_of("pumped").need("rod_pump").rods,
        units.to_si(np.array(position), "ft", kind="length"),
        units.to_si(np.array(load), "lbf", kind="force"),
        strokes_per_minute=8.0,
        discharge_pressure=11.77e6,
    )
    file = tmp_path / "pump_card.csv"
    answer = written(
        "diagnose", well("pumped"), str(measured), "--strokes-per-minute", "8 spm",
        "--discharge-pressure", "11.77e6 Pa", "--card-csv", str(file),
    )  # fmt: skip
    assert answer["result"] == {
        "plunger_travel": quantity(float(direct.plunger_travel), "m"),
        "pump_stroke": quantity(float(direct.plunger_travel), "m"),  # its former name (#511)
        "peak_pump_load": quantity(float(np.max(direct.pump_load)), "N"),
        "minimum_pump_load": quantity(float(np.min(direct.pump_load)), "N"),
        "damping_coefficient": quantity(float(direct.damping_coefficient), "1/s"),
        "polished_rod_power": quantity(float(direct.polished_rod_power), "W"),
        "pump_power": quantity(float(direct.pump_power), "W"),
        "points": 8,
    }
    assert column(file, "pump_position (m)") == direct.pump_position.tolist()
    assert column(file, "pump_load (N)") == direct.pump_load.tolist()
    assert answer["methods"] == {"pump_card": "finite_difference"}


def test_the_motion_of_a_unit_is_that_of_the_library_to_the_last_digit(
    well: Callable[[str], str],
) -> None:
    unit = case_of("pumped").need("rod_pump").motion
    assert isinstance(unit, PumpingUnit)
    angle = np.linspace(0.0, 2.0 * math.pi, 5)
    answer = written("unit", well("pumped"), "--cycle-points", "5")
    assert answer["result"] == {
        "stroke_length": quantity(float(unit.stroke_length), "m"),
        "period": quantity(float(unit.period), "s"),
        "upstroke_angle": quantity(float(unit.upstroke_angle), "rad"),
        "bottom_crank_angle": quantity(float(unit.bottom_crank_angle), "rad"),
        "top_crank_angle": quantity(float(unit.top_crank_angle), "rad"),
        "cycle": {
            "crank_angle": quantity(angle.tolist(), "rad"),
            "api_crank_angle": quantity(np.asarray(unit.api_crank_angle(angle)).tolist(), "rad"),
            "position": quantity(np.asarray(unit.position(angle)).tolist(), "m"),
            "velocity": quantity(np.asarray(unit.velocity(angle)).tolist(), "m/s"),
            "torque_factor": quantity(np.asarray(unit.torque_factor(angle)).tolist(), "m"),
        },
    }


# --------------------------------------------------------------------------- #
# A command and its tool: one case, one JSON
# --------------------------------------------------------------------------- #
#: The four fields of an air counterbalance, each given by the option ``--air-NAME``.
AIR: Final = ("area_factor", "unbalance_pressure", "bottom_pressure", "top_pressure")


def as_quantity(value: Mapping[str, Any]) -> str:
    """A quantity of the arguments of a tool as an option takes it: its number, its unit."""
    return f"{value['value']!r} {value['unit']}"


def card_file(card: Mapping[str, Any], file: Path) -> Path:
    """The file of a card that a tool is given: each column in one unit, with every digit."""
    columns: list[tuple[str, list[float]]] = []
    for name in ("position", "load"):
        values = card[name]
        if isinstance(values, Mapping):  # a quantity whose value is the list of the column
            columns.append((f"{name} ({values['unit']})", list(values["value"])))
        else:  # a quantity for each point, here all in one unit
            (unit,) = {each["unit"] for each in values}
            columns.append((f"{name} ({unit})", [each["value"] for each in values]))
    points = zip(*(values for _, values in columns), strict=True)
    lines = [",".join(name for name, _ in columns)]
    lines += [",".join(repr(float(value)) for value in point) for point in points]
    file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return file


def command_line(name: str, arguments: Mapping[str, Any], folder: Path) -> list[str]:
    """The command line that asks of the program what ``arguments`` ask of the tool ``name``.

    The parts of the case go to a file of ``folder``, and so does a card. A diagnosis reads
    its rods, and ``rodlift unit`` its pumping unit, from the rod pump of the case: here
    the rod pump of *Getting started* with them in their place. A counterbalance is given
    by the options of its fields. Every other argument is the option of its name.
    """
    parts = parts_of(arguments)
    if "rods" in arguments:
        parts = {"fluid": FLUID, "rod_pump": {**ROD_PUMP, "rods": arguments["rods"]}}
    if "pumping_unit" in arguments:
        motion = {"type": "PumpingUnit", **arguments["pumping_unit"]}
        parts = {"fluid": FLUID, "rod_pump": {**ROD_PUMP, "motion": motion}}
    file = folder / "case.json"
    file.write_text(json.dumps({"format_version": FORMAT_VERSION, **parts}), encoding="utf-8")
    words = [ROD_PUMP_COMMANDS[name], str(file)]
    if "card" in arguments:
        words.append(str(card_file(arguments["card"], folder / "card.csv")))
        words += ["--strokes-per-minute", as_quantity(arguments["card"]["strokes_per_minute"])]
    for key, value in arguments.items():
        option = f"--{key.replace('_', '-')}"
        if key in (*PARTS, "rods", "pumping_unit", "card") or value == {}:
            continue
        if key == "units":
            named = [unit if kind == "system" else f"{kind}={unit}" for kind, unit in value.items()]
            words += [option, ",".join(named)]
        elif key == "counterbalance" and value["type"] == "CrankCounterbalance":
            words += ["--counterbalance-moment", as_quantity(value["max_moment"])]
            if "phase" in value:
                words += ["--counterbalance-phase", as_quantity(value["phase"])]
        elif key == "counterbalance":
            for field in AIR:
                words += [f"--air-{field.replace('_', '-')}", as_quantity(value[field])]
        elif isinstance(value, Mapping):
            words += [option, as_quantity(value)]
        else:
            words += [option, str(value)]
    return words


def designated(arguments: Mapping[str, Any]) -> dict[str, Any]:
    """Arguments with the API designation of the unit where they have its ratings as numbers,
    which a tool takes and a command does not."""
    if isinstance(arguments.get("unit_rating"), Mapping):
        return {**arguments, "unit_rating": UNIT_DESIGNATION}
    return dict(arguments)


#: A simulation of *Getting started* at 4 MPa on a coarse grid, as the tools take it.
AT_4_MPA: Final[dict[str, Any]] = PUMPS["ok"]
#: Calls of the tools beside the valid ones of their tests, each with the status of its
#: result: the counterbalances that a command gives by options, and the calculations that
#: ran and did not succeed.
MORE_CALLS: Final[list[tuple[str, dict[str, Any], str]]] = [
    (
        "rod_pump_design_checks",
        {
            **VALID_ROD_PUMP["rod_pump_simulate"][0],
            "counterbalance": {
                "type": "CrankCounterbalance",
                "max_moment": quantity(30.0, "kN.m"),
                "phase": quantity(-5.0, "deg"),
            },
            "torque_points": 3,
        },
        "ok",
    ),
    (
        "rod_pump_design_checks",
        {
            **AT_4_MPA,
            "rod_pump": {**ROD_PUMP, "motion": AIR_BALANCED},
            "unit_rating": "A-456D-305-144",
            "counterbalance": AIR_CYLINDER,
            "torque_points": 3,
        },
        "ok",
    ),
    *(
        ("rod_pump_operating_point", arguments, status)
        for status, arguments in AT_EACH_STATUS.items()
        if status != "ok"
    ),
    (
        "rod_pump_operating_point",
        {**ON_A_COARSE_GRID, "well": IN_CELSIUS_AS_KELVIN},
        "out_of_correlation_domain",
    ),
    *(
        (name, arguments, status)
        for name in ("rod_pump_simulate", "rod_pump_design_checks")
        for status, arguments in PUMPS.items()
        if status != "ok"
    ),
]
CALLS: Final = [
    *(
        (name, designated(arguments), "ok")
        for name in ROD_PUMP_COMMANDS
        for arguments in VALID_ROD_PUMP[name]
    ),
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
    # Where the fluid model has no value NumPy warns before the library says so, which is
    # #417 (the fluid at a state far from any well).
    with np.errstate(invalid="ignore" if status == "out_of_correlation_domain" else "warn"):
        answer = written(*command_line(name, arguments, tmp_path))
        assert answer == call(name, arguments)
    assert answer["command"] == ROD_PUMP_COMMANDS[name] == TOOLS[name].command
    assert answer["status"] == status
    assert ("message" in answer) == (status != "ok")


def test_a_search_that_ends_on_a_jump_is_written_as_the_tool_writes_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """``not_converged``, which no well of these tests leads to: by the stand-in of the
    simulation with which the tests of the tool reach it."""
    simulated = the_point().pump

    def jumping(*_: Any, intake_pressure: float, **__: Any) -> RodPumpResult:
        delivered = (10.0 if intake_pressure < 4.0e6 else 40.0) * DAY
        found: RodPumpResult = dataclasses.replace(
            simulated, liquid_rate=delivered, respaced_liquid_rate=delivered
        )
        return found

    monkeypatch.setattr(rodlift.nodal, "simulate", jumping)
    asked = {
        **without(ON_A_COARSE_GRID, "inflow"),
        "inflow": linear(9.0, 5.0),
        "fluid": WATER,
        "card_points": 3,
    }
    answer = written(*command_line("rod_pump_operating_point", asked, tmp_path))
    assert answer == call("rod_pump_operating_point", asked)
    assert answer["status"] == "not_converged"
    assert answer["message"] == MEANINGS["not_converged"]


def test_the_calls_of_these_tests_reach_every_status_of_a_tool() -> None:
    """Each status, and the exit status 1 of those that are not ``ok``, through a command."""
    reached: dict[str, set[str]] = {name: set() for name in ROD_PUMP_COMMANDS}
    for name, _, status in CALLS:
        assert status in TOOLS[name].statuses
        reached[name].add(status)
    reached["rod_pump_operating_point"].add("not_converged")  # by its stand-in, above
    assert reached == {name: set(TOOLS[name].statuses) for name in ROD_PUMP_COMMANDS}


#: The arguments of a tool that its command takes in another form, and the arguments of
#: the command that stand for them: a counterbalance by the options of its fields, the
#: rods of a diagnosis and a pumping unit from the rod pump of the case, and a card from
#: a file, at the pumping speed of an option.
IN_ANOTHER_FORM: Final[dict[str, tuple[set[str], set[str]]]] = {
    "rod_pump_design_checks": (
        {"--counterbalance"},
        {"--counterbalance-moment", *(f"--air-{field.replace('_', '-')}" for field in AIR)},
    ),
    "rod_pump_diagnose": ({"--rods", "--card"}, {"CARD", "--strokes-per-minute"}),
    "pumping_unit_kinematics": ({"--pumping-unit"}, set()),
}


@pytest.mark.parametrize("name", list(ROD_PUMP_COMMANDS))
def test_a_command_has_the_arguments_of_its_tool(name: str) -> None:
    """So that who knows one knows the other: the same names, and the same ones required,
    but for those that a command reads from its case or from the file of a card."""
    command = ROD_PUMP_COMMANDS[name]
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
    instead, standing = IN_ANOTHER_FORM.get(name, (set(), set()))
    assert instead <= set(of_the_tool)
    assert standing <= set(own)
    assert {key: value for key, value in own.items() if key not in standing} == {
        key: value for key, value in of_the_tool.items() if key not in instead
    }
    assert asks in own
    assert [each["name"] for each in described][-4:] == [
        to_a_file,
        "--units",
        "--json",
        "--traceback",
    ]


#: The options that name a method, and the function and argument whose default they have.
METHOD_OPTIONS: Final[dict[tuple[str, str], tuple[Callable[..., Any], str]]] = {
    ("pump", "--slippage-method"): (rodlift.nodal.rod_pump_operating_point, "slippage_method"),
    ("checks", "--goodman-method"): (rodlift.rodpump.rod_string_loading, "method"),
    ("diagnose", "--method"): (rodlift.rodpump.diagnose, "method"),
}


def test_an_option_that_names_a_method_says_the_default_of_its_function() -> None:
    found = {
        (command, each["name"]): each["help"]
        for command in ON_REQUEST
        for each in reference()[command]["arguments"]
        if each["value"] == "METHOD"
    }
    assert set(found) == set(METHOD_OPTIONS)
    for place, (function, argument) in METHOD_OPTIONS.items():
        default = inspect.signature(function).parameters[argument].default
        assert found[place].endswith(f"; {default} without it"), place
    defaults = [
        inspect.signature(function).parameters[argument].default
        for function, argument in METHOD_OPTIONS.values()
    ]
    assert defaults == ["patterson_2007", "api", "finite_difference"]


def test_the_option_of_the_damping_factor_says_the_default_of_the_library() -> None:
    """The calculation is given no damping factor without the option, and the help says why."""
    found = {each["name"]: each["help"] for each in reference()["diagnose"]["arguments"]}
    default = inspect.signature(rodlift.rodpump.diagnose).parameters["damping_factor"].default
    assert found["--damping-factor"].startswith(
        f"Gibbs' dimensionless damping factor of the rod string; {default:g} without it"
    )
    assert default == 0.05


def recorder(monkeypatch: pytest.MonkeyPatch, name: str) -> dict[str, Any]:
    """What the calculation ``name`` of the program is given, by a stand-in that calls it."""
    passed: dict[str, Any] = {}
    real = getattr(_cli, name)

    @functools.wraps(real)
    def calculation(*args: Any, **keywords: Any) -> Answer:
        passed.update(keywords, positional=args)
        found: Answer = real(*args, **keywords)
        return found

    monkeypatch.setattr(_cli, name, calculation)
    return passed


@pytest.mark.parametrize(
    ("command", "calculation", "words", "named"),
    [
        ("pump", "rod_pump_operating_point", ("--damping-viscosity", "2 cP"), "slippage_method"),
        ("checks", "rod_pump_design_checks", AT_10_BAR, "goodman_method"),
        ("diagnose", "rod_pump_diagnose", ("CARD", *OF_THE_CARD), "method"),
    ],
)
def test_a_command_without_a_method_lets_its_function_choose(
    command: str,
    calculation: str,
    words: tuple[str, ...],
    named: str,
    well: Callable[[str], str],
    card: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No name is passed on where none is given, so that the function has its own default."""
    passed = recorder(monkeypatch, calculation)
    written(command, well("shallow"), *(card if word == "CARD" else word for word in words))
    assert named in passed
    assert passed[named] is None


# --------------------------------------------------------------------------- #
# Every option, passed on to the calculation
# --------------------------------------------------------------------------- #
def si(value: float, unit: str, kind: str) -> float:
    """A quantity of the command line as the program reads it, in SI."""
    return float(units.to_si(value, unit, kind=kind))


def test_every_option_of_an_operating_point_is_what_the_calculation_is_given(
    well: Callable[[str], str], monkeypatch: pytest.MonkeyPatch
) -> None:
    passed = recorder(monkeypatch, "rod_pump_operating_point")
    written(
        "pump", well("shallow"), "--damping-viscosity", "2 cP", "--pressure-below-pump", "5 psi",
        "--minimum-intake-pressure", "2 bar", "--plunger-clearance", "0.004 in",
        "--plunger-length", "48 in", "--slippage-method", "patterson_2000",
        "--slippage-viscosity", "1 cP", "--card-points", "4",
    )  # fmt: skip
    assert passed.pop("positional") == (case_of("shallow"),)
    assert passed == {
        "damping_viscosity": si(2.0, "cP", "viscosity"),
        "pressure_below_pump": si(5.0, "psi", "pressure_difference"),
        "minimum_intake_pressure": si(2.0, "bar", "pressure"),
        "plunger_clearance": si(0.004, "in", "length"),
        "plunger_length": si(48.0, "in", "length"),
        "slippage_method": "patterson_2000",
        "slippage_viscosity": si(1.0, "cP", "viscosity"),
        "card_points": 4,
    }


def test_every_option_of_a_simulation_is_what_the_calculation_is_given(
    well: Callable[[str], str], monkeypatch: pytest.MonkeyPatch
) -> None:
    passed = recorder(monkeypatch, "rod_pump_simulate")
    written(
        "simulate", well("shallow"), *AT_10_BAR, "--discharge-pressure", "400 psig",
        "--fillage", "0.8", "--card-points", "5",
    )  # fmt: skip
    assert passed.pop("positional") == (case_of("shallow"),)
    assert passed == {
        "intake_pressure": si(10.0, "bar", "pressure"),
        "damping_viscosity": si(2.0, "cP", "viscosity"),
        "discharge_pressure": si(400.0, "psig", "pressure"),
        "fillage": 0.8,
        "card_points": 5,
    }


#: For each command with a pump, options whose numbers a conversion to SI and back changes.
AS_GIVEN: Final[dict[str, dict[str, tuple[float, str, str]]]] = {
    "pump": {
        "damping_viscosity": (2.0, "cP", "viscosity"),
        "pressure_below_pump": (11.0, "psi", "pressure_difference"),
        "minimum_intake_pressure": (115.0, "psig", "pressure"),
        "plunger_clearance": (0.007, "in", "length"),
        "plunger_length": (48.0, "in", "length"),
        "slippage_viscosity": (1.0, "cP", "viscosity"),
    },
    "simulate": {
        "intake_pressure": (115.0, "psig", "pressure"),
        "damping_viscosity": (2.0, "cP", "viscosity"),
        "discharge_pressure": (455.0, "psig", "pressure"),
        "fillage": (57.0, "%", "fraction"),
    },
    "checks": {
        "intake_pressure": (115.0, "psig", "pressure"),
        "damping_viscosity": (2.0, "cP", "viscosity"),
        "structural_unbalance": (-15.0, "lbf", "force"),
        "tensile_strength": (91_000.0, "psi", "stress"),
    },
    "diagnose": {
        "discharge_pressure": (1700.0, "psig", "pressure"),
        "wellhead_pressure": (115.0, "psig", "pressure"),
        "damping_coefficient": (0.3, "1/s", "damping_coefficient"),
    },
}


@pytest.mark.parametrize("command", AS_GIVEN)
def test_a_command_repeats_every_input_as_it_was_given(
    command: str, well: Callable[[str], str], card: str
) -> None:
    """The number of the option, and not that of a conversion to SI and back (issue #425)."""
    options = AS_GIVEN[command]
    words = [
        command,
        well("shallow"),
        *((card, "--strokes-per-minute", "12 spm") * (command == "diagnose")),
    ]
    for name, (number, unit, _) in options.items():
        words += [f"--{name.replace('_', '-')}", f"{number!r} {unit}"]
    shown = {kind: unit for _, unit, kind in options.values()}
    answer = written(*words, "--units", ",".join(f"{kind}={unit}" for kind, unit in shown.items()))
    for name, (number, unit, _) in options.items():
        assert answer["inputs"][name] == quantity(number, unit)
    changed = [
        name
        for name, (number, unit, kind) in options.items()
        if units.from_si(units.to_si(number, unit, kind=kind), unit, kind=kind) != number
    ]
    assert changed  # the test sees the difference


#: The checks of the shallow well with every option that is not of a counterbalance.
EVERY_CHECK: Final = (
    *AT_10_BAR, "--discharge-pressure", "400 psig", "--fillage", "90 %",
    "--unit-rating", UNIT_DESIGNATION,
    "--structural-unbalance", "-500 lbf", "--tensile-strength", "90000 psi",
    "--service-factor", "0.65", "--goodman-method", "api", "--derating", "0.9",
    "--torque-points", "4",
)  # fmt: skip


def test_every_option_of_the_checks_is_what_the_calculation_is_given(
    well: Callable[[str], str], monkeypatch: pytest.MonkeyPatch
) -> None:
    passed = recorder(monkeypatch, "rod_pump_design_checks")
    written(
        "checks", well("shallow"), *EVERY_CHECK, "--counterbalance-moment", "30 kN.m",
        "--counterbalance-phase", "-5 deg",
    )  # fmt: skip
    assert passed.pop("positional") == (case_of("shallow"),)
    assert passed == {
        "intake_pressure": si(10.0, "bar", "pressure"),
        "damping_viscosity": si(2.0, "cP", "viscosity"),
        "discharge_pressure": si(400.0, "psig", "pressure"),
        "fillage": si(90.0, "%", "fraction"),
        "unit_rating": UNIT_DESIGNATION,
        # The phase of the counterweights that are given goes with their moment.
        "counterbalance": CrankCounterbalance(
            max_moment=si(30.0, "kN.m", "torque"), phase=si(-5.0, "deg", "angle")
        ),
        "counterbalance_phase": None,
        "structural_unbalance": si(-500.0, "lbf", "force"),
        "tensile_strength": si(90_000.0, "psi", "stress"),
        "service_factor": 0.65,
        "goodman_method": "api",
        "derating": 0.9,
        "torque_points": 4,
    }


def test_every_option_of_a_diagnosis_is_what_the_calculation_is_given(
    well: Callable[[str], str], card: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    passed = recorder(monkeypatch, "rod_pump_diagnose")
    written(
        "diagnose", well("shallow"), card, "--strokes-per-minute", "12 spm",
        "--discharge-pressure", "400 psig", "--wellhead-pressure", "70 psig",
        "--damping-coefficient", "0.3 1/s", "--method", "fourier", "--card-points", "4",
    )  # fmt: skip
    rods, measured = passed.pop("positional")
    assert rods == case_of("shallow").need("rod_pump").rods
    points = [line.split(",") for line in CARD.splitlines()[1:]]
    assert measured == SurfaceCard(
        position=tuple(float(position) for position, _ in points),
        load=tuple(float(load) for _, load in points),
        strokes_per_minute=12.0,
    )
    assert passed == {
        "discharge_pressure": si(400.0, "psig", "pressure"),
        "wellhead_pressure": si(70.0, "psig", "pressure"),
        "damping_factor": None,
        "damping_coefficient": 0.3,
        "method": "fourier",
        "card_points": 4,
    }
    damped = recorder(monkeypatch, "rod_pump_diagnose")
    written("diagnose", well("shallow"), card, *OF_THE_CARD, "--damping-factor", "0.1")
    assert (damped["damping_factor"], damped["damping_coefficient"]) == (0.1, None)
    assert damped["wellhead_pressure"] is None  # the function has its own default


def test_the_motion_of_a_unit_is_that_of_the_rod_pump_of_its_case(
    well: Callable[[str], str], monkeypatch: pytest.MonkeyPatch
) -> None:
    passed = recorder(monkeypatch, "pumping_unit_kinematics")
    written("unit", well("shallow"), "--cycle-points", "9")
    assert passed.pop("positional") == (case_of("shallow").need("rod_pump").motion,)
    assert passed == {"cycle_points": 9}


# --------------------------------------------------------------------------- #
# The counterbalance of a unit, by options
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("options", "counterbalance", "phase"),
    [
        ((), None, None),  # the optimum crank counterweights, in phase with the crank
        (("--counterbalance-phase", "-5 deg"), None, si(-5.0, "deg", "angle")),
        (
            ("--counterbalance-moment", "30 kN.m"),
            CrankCounterbalance(max_moment=30e3, phase=0.0),
            None,
        ),
        (
            ("--counterbalance-moment", "30 kN.m", "--counterbalance-phase", "10 deg"),
            CrankCounterbalance(max_moment=30e3, phase=si(10.0, "deg", "angle")),
            None,
        ),
    ],
    ids=["optimum", "optimum in a phase", "given", "given in a phase"],
)
def test_crank_counterweights_are_given_by_their_moment_and_their_phase(
    options: tuple[str, ...],
    counterbalance: CrankCounterbalance | None,
    phase: float | None,
    well: Callable[[str], str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    passed = recorder(monkeypatch, "rod_pump_design_checks")
    answer = written("checks", well("shallow"), *AT_10_BAR, *options)
    assert (passed["counterbalance"], passed["counterbalance_phase"]) == (counterbalance, phase)
    assert answer["result"]["torque"]["counterbalance"] == (
        "optimum" if counterbalance is None else "given"
    )


def test_an_air_counterbalance_is_given_by_its_four_options(
    well: Callable[[str], str], monkeypatch: pytest.MonkeyPatch
) -> None:
    passed = recorder(monkeypatch, "rod_pump_design_checks")
    answer = written(
        "checks", well("air_balanced"), "--intake-pressure", "4 MPa",
        "--damping-viscosity", "5 cP", "--air-area-factor", "0.03 m2",
        "--air-unbalance-pressure", "2 bar", "--air-bottom-pressure", "20 bar",
        "--air-top-pressure", "15 bar",
    )  # fmt: skip
    assert passed["counterbalance"] == AirCounterbalance(
        area_factor=0.03, unbalance_pressure=2e5, bottom_pressure=20e5, top_pressure=15e5
    )
    assert passed["counterbalance_phase"] is None
    assert answer["result"]["torque"]["counterbalance"] == "given"
    assert answer["result"]["torque"]["max_moment"] == {"value": None, "unit": "N.m"}


#: Four options of an air counterbalance with values.
OF_AN_AIR_CYLINDER: Final = (
    "--air-area-factor", "0.03 m2", "--air-unbalance-pressure", "2 bar",
    "--air-bottom-pressure", "20 bar", "--air-top-pressure", "15 bar",
)  # fmt: skip


@pytest.mark.parametrize(
    ("options", "said"),
    [
        (
            OF_AN_AIR_CYLINDER[:2],
            "an air counterbalance takes the four options --air-, and "
            "--air-unbalance-pressure, --air-bottom-pressure and --air-top-pressure are not "
            "given",
        ),
        (
            OF_AN_AIR_CYLINDER[:6],
            "an air counterbalance takes the four options --air-, and --air-top-pressure is "
            "not given",
        ),
        (
            ("--counterbalance-moment", "30 kN.m", *OF_AN_AIR_CYLINDER),
            "--counterbalance-moment and --air-area-factor do not go together: a unit is "
            "balanced by crank counterweights or by an air cylinder",
        ),
        (
            ("--counterbalance-phase", "5 deg", *OF_AN_AIR_CYLINDER[2:4]),
            "--counterbalance-phase and --air-unbalance-pressure do not go together: a unit is "
            "balanced by crank counterweights or by an air cylinder",
        ),
    ],
    ids=["two of four", "three of four", "with a moment", "with a phase"],
)
def test_a_counterbalance_of_two_kinds_or_of_some_fields_is_refused(
    options: tuple[str, ...], said: str, well: Callable[[str], str]
) -> None:
    assert refused("checks", well("air_balanced"), *AT_10_BAR, *options) == (
        f"rodlift checks: error: {said}"
    )


def test_the_counterbalance_of_a_unit_of_another_kind_is_refused_by_the_library(
    well: Callable[[str], str],
) -> None:
    """Crank counterweights for an air-balanced unit, and an air cylinder for another one."""
    said = "air-balanced units need an AirCounterbalance, other units a CrankCounterbalance"
    crank = ("--counterbalance-moment", "30 kN.m")
    assert refused("checks", well("air_balanced"), *AT_10_BAR, *crank).endswith(said)
    assert refused("checks", well("shallow"), *AT_10_BAR, *OF_AN_AIR_CYLINDER).endswith(said)


# --------------------------------------------------------------------------- #
# A measured card, from a CSV file
# --------------------------------------------------------------------------- #
#: The points of the card of these tests: its positions, m, and its loads, N.
POSITIONS: Final = [float(line.split(",")[0]) for line in CARD.splitlines()[1:]]
LOADS: Final = [float(line.split(",")[1]) for line in CARD.splitlines()[1:]]


def as_si(values: list[float], unit: str, kind: str) -> list[float]:
    """Numbers of a column in a unit, as the program reads them in SI."""
    return list(units.to_si(np.array(values), unit, kind=kind).tolist())


def in_unit(values: list[float], unit: str, kind: str) -> list[float]:
    """Numbers in SI, in another unit."""
    return list(units.from_si(np.array(values), unit, kind=kind).tolist())


def lines_of(*columns: list[float]) -> str:
    """Lines of a CSV file, one for each point of the columns, with every digit."""
    return "".join(
        ",".join(repr(value) for value in point) + "\n" for point in zip(*columns, strict=True)
    )


FEET: Final = in_unit(POSITIONS, "ft", "length")
KILONEWTONS: Final = in_unit(LOADS, "kN", "force")
#: Files that are cards, each with the positions, m, and the loads, N, that it gives.
CARDS: Final[dict[str, tuple[str | bytes, list[float], list[float]]]] = {
    "plain": (CARD, POSITIONS, LOADS),
    "in other units": (
        "position (ft),load (kN)\n" + lines_of(FEET, KILONEWTONS),
        as_si(FEET, "ft", "length"),
        as_si(KILONEWTONS, "kN", "force"),
    ),
    "in another order, with another column, spaces and quotes": (
        '"load (kN)", position(ft) ,time (s)\n'
        + "".join(
            f"{load!r}, {position!r} ,{0.5 * point}\n"
            for point, (position, load) in enumerate(zip(FEET, KILONEWTONS, strict=True))
        ),
        as_si(FEET, "ft", "length"),
        as_si(KILONEWTONS, "kN", "force"),
    ),
    "with a byte-order mark and the ends of lines of Windows": (
        ("﻿" + CARD.replace("\n", "\r\n")).encode("utf-8"),
        POSITIONS,
        LOADS,
    ),
    "with lines without a value": (
        CARD.replace("\n", "\n\n", 3) + ",\n \n",
        POSITIONS,
        LOADS,
    ),
    "the cards of a simulation": (
        "surface_position (m),surface_load (N),pump_position (m),pump_load (N)\n"
        + lines_of(POSITIONS, LOADS, [0.0] * 16, [1.0] * 16),
        POSITIONS,
        LOADS,
    ),
    "a position and a load besides those of the surface": (
        "surface_position (m),surface_load (N),position (m),load (N)\n"
        + lines_of([0.0] * 16, [1.0] * 16, POSITIONS, LOADS),
        POSITIONS,
        LOADS,
    ),
}


def card_read(
    text: str | bytes, case: str, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> SurfaceCard:
    """The card that ``rodlift diagnose`` reads from a file of a text, as its calculation
    is given it."""
    file = folder / "measured.csv"
    if isinstance(text, bytes):
        file.write_bytes(text)
    else:
        file.write_text(text, encoding="utf-8", newline="")
    passed = recorder(monkeypatch, "rod_pump_diagnose")
    written("diagnose", case, str(file), *OF_THE_CARD)
    measured: SurfaceCard = passed["positional"][1]
    return measured


@pytest.mark.parametrize("name", list(CARDS))
def test_a_card_is_read_in_the_units_of_its_first_line(
    name: str, well: Callable[[str], str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text, positions, loads = CARDS[name]
    measured = card_read(text, well("pumped"), tmp_path, monkeypatch)
    assert measured == SurfaceCard(
        position=tuple(positions), load=tuple(loads), strokes_per_minute=8.0
    )


def _another_kind() -> str:
    """What the units say of a unit of force where a length is expected."""
    with pytest.raises(InvalidInputError) as refusal:
        units.to_si(0.0, "kN", kind="length")
    return str(refusal.value)


#: The lines of the card of these tests, after its first.
ITS_POINTS: Final = CARD.split("\n", 1)[1]
#: Files that are not cards, each with what the program says of it after the name.
NOT_CARDS: Final[dict[str, tuple[str | bytes, str]]] = {
    "empty": ("", "the first line is empty: it names the columns, as position (m),load (N)"),
    "an empty first line": (
        "\n" + ITS_POINTS,
        "the first line is empty: it names the columns, as position (m),load (N)",
    ),
    "no column of the card": (
        "x (m),y (N)\n" + ITS_POINTS,
        "the first line names no column position and no column load: a card has them, each "
        "with its unit, as position (m),load (N), and this line has 'x (m)' and 'y (N)'",
    ),
    "no load": (
        "position (m),force (N)\n" + ITS_POINTS,
        "the first line names no column load: a card has them, each with its unit, as "
        "position (m),load (N), and this line has 'position (m)' and 'force (N)'",
    ),
    "a column without its unit": (
        "time (s),position,load (N)\n" + ITS_POINTS.replace("\n", ",1\n"),
        "the column position has no unit: the first line has it, as position (m),load (N)",
    ),
    "a column twice": (
        "position (m),load (N),position (ft)\n" + ITS_POINTS.replace("\n", ",1\n"),
        "the first line names the column position 2 times",
    ),
    "a unit of another kind": (
        "position (kN),load (N)\n" + ITS_POINTS,
        f"the column position: {_another_kind()}",
    ),
    "a decimal comma": (
        "position (m),load (N)\n0,5,30000\n",
        "line 2 has 3 values, and the first line names 2 columns: commas separate the "
        "values, and a point is the decimal mark",
    ),
    "a line of one value": (
        "position (m),load (N)\n0.5\n",
        "line 2 has 1 value, and the first line names 2 columns: commas separate the values, "
        "and a point is the decimal mark",
    ),
    "a line of fewer values than columns": (
        "time (s),position (m),load (N)\n0,0.5,30000\n0.1,0.6\n",
        "line 3 has 2 values, and the first line names 3 columns: commas separate the "
        "values, and a point is the decimal mark",
    ),
    "a value missing": ("position (m),load (N)\n,30000\n", "line 2: the position has no value"),
    "a load missing": ("position (m),load (N)\n0.5, \n", "line 2: the load has no value"),
    "a word": (
        "position (m),load (N)\n\n0.5,heavy\n",
        "line 3: the load must be a finite number, got 'heavy'",
    ),
    "no number": (
        "position (m),load (N)\nnan,30000\n",
        "line 2: the position must be a finite number, got 'nan'",
    ),
    "an infinite load": (
        "position (m),load (N)\n0.5,-inf\n",
        "line 2: the load must be a finite number, got '-inf'",
    ),
    "one point": (
        "position (m),load (N)\n0.5,30000\n",
        "the card has 1 point, and a card has 8 at least: one whole cycle, at points equally "
        "spaced in time",
    ),
    "seven points": (
        "position (m),load (N)\n" + "".join(CARD.splitlines(keepends=True)[1:8]),
        "the card has 7 points, and a card has 8 at least: one whole cycle, at points "
        "equally spaced in time",
    ),
    "a point more than a card has": (
        "position (m),load (N)\n" + "0.5,30000\n" * 25_001,
        "the card has more than 25,000 points, the most that a card has: give one cycle at "
        "fewer points, equally spaced in time",
    ),
    "a line longer than a line of a card": (
        "position (m),load (N)\n" + "0.5," + " " * 4_090 + "30000\n",
        "line 2 is longer than 4,096 characters, which no line of a card is",
    ),
    "a first line longer than a line of a card": (
        "position (m)," + "x" * 5_000 + "\n" + ITS_POINTS,
        "line 1 is longer than 4,096 characters, which no line of a card is",
    ),
    "many lines without a value": (
        "position (m),load (N)\n" + "\n" * 25_001 + ITS_POINTS,
        "the file has more than 25,000 lines without a value, and a card has one line for "
        "each of its points, 25,000 at most",
    ),
    "not UTF-8": (
        "position (m),load (N)\n0.5,30000 ± 5\n".encode("latin-1"),
        "the text of a card is UTF-8, and this file is not",
    ),
}


@pytest.mark.parametrize("name", list(NOT_CARDS))
def test_a_file_that_is_not_a_card_is_refused_in_one_line_with_its_name(
    name: str, well: Callable[[str], str], tmp_path: Path
) -> None:
    text, said = NOT_CARDS[name]
    file = tmp_path / "measured.csv"
    if isinstance(text, bytes):
        file.write_bytes(text)
    else:
        file.write_text(text, encoding="utf-8")
    assert refused("diagnose", well("pumped"), str(file), *OF_THE_CARD) == (
        f"rodlift diagnose: error: measured.csv: {said}"
    )


def test_a_card_of_the_most_points_and_of_the_longest_lines_is_diagnosed(
    well: Callable[[str], str], tmp_path: Path
) -> None:
    """25,000 points, and a line of 4,096 characters: those of the refusals, one fewer."""
    most = 25_000
    angle = 2.0 * math.pi * np.arange(most) / most
    position, load = 1.2 * (1.0 - np.cos(angle)), 30e3 + 12e3 * np.sin(angle)
    lines = [f"{x!r},{y!r}" for x, y in zip(position.tolist(), load.tolist(), strict=True)]
    lines[1] = lines[1].replace(",", "," + " " * (4_096 - len(lines[1])))
    assert len(lines[1]) == 4_096
    file = tmp_path / "long.csv"
    file.write_text("position (m),load (N)\n" + "\n".join(lines) + "\n", encoding="utf-8")
    pump_card = tmp_path / "pump_card.csv"
    answer = written(
        "diagnose", well("pumped"), str(file), *OF_THE_CARD, "--card-csv", str(pump_card)
    )
    assert answer["result"]["points"] == most
    assert len(rows_of(pump_card)[1]) == most  # every point, where no count is given


def test_a_card_of_the_fewest_points_and_the_most_lines_without_a_value_is_diagnosed(
    well: Callable[[str], str], tmp_path: Path
) -> None:
    """Eight points, and 25,000 lines without a value: those of the refusals, one fewer."""
    eight = "".join(CARD.splitlines(keepends=True)[1::2])  # every other point of the cycle
    file = tmp_path / "eight.csv"
    file.write_text("position (m),load (N)\n" + "\n" * 25_000 + eight, encoding="utf-8")
    answer = written("diagnose", well("pumped"), str(file), *OF_THE_CARD)
    assert answer["result"]["points"] == 8


def test_a_line_is_read_up_to_one_character_more_than_a_line_of_a_card_has() -> None:
    """So that a file of one line of any length is refused without being read whole."""

    class Recorded:
        """A text of one line of a million characters, which records each size asked for."""

        def __init__(self) -> None:
            self.text = io.StringIO("x" * 1_000_000 + "\n")
            self.asked: list[int] = []

        def readline(self, size: int = -1) -> str:
            self.asked.append(size)
            return self.text.readline(size)

    recorded = Recorded()
    lines = _cli._lines_of(cast("TextIO", recorded))
    with pytest.raises(InvalidInputError, match="line 1 is longer than 4,096 characters"):
        next(lines)
    assert recorded.asked == [4_097]


def test_a_quote_that_is_not_closed_is_refused_in_the_words_of_the_csv_module(
    well: Callable[[str], str], tmp_path: Path
) -> None:
    """The rest of the file is then one value, longer than the module reads, of lines that
    are each short enough."""
    file = tmp_path / "quoted.csv"
    file.write_text("position (m),load (N)\n" + '"' + ("x" * 4_000 + "\n") * 40, encoding="utf-8")
    ran = run("diagnose", well("pumped"), str(file), *OF_THE_CARD)
    assert (ran.status, ran.out) == (REFUSED, "")
    assert ran.err.startswith("rodlift diagnose: error: quoted.csv: ")
    assert ran.err.count("\n") == 1


@pytest.mark.parametrize(
    ("words", "said"),
    [
        (
            ("-",),
            "CARD takes the name of a file, and - is not one: the standard input can have the case",
        ),
        (
            ("CARD", "--card-csv", "CARD"),
            "--card-csv names the file of the card, which it would replace",
        ),
        (
            ("CARD", "--card-csv", "CASE"),
            "--card-csv names the file of the case, which it would replace",
        ),
        (
            ("CARD", "--card-csv", "-"),
            "--card-csv takes the name of a file, and - is not one: the standard output has the "
            "result",
        ),
    ],
)
def test_the_files_of_a_diagnosis_are_three_files(
    words: tuple[str, ...], said: str, well: Callable[[str], str], card: str
) -> None:
    """The case, the card, and the file of the pump card, which the standard streams are not."""
    names = {"CARD": card, "CASE": well("pumped")}
    line = (well("pumped"), *(names.get(word, word) for word in words), *OF_THE_CARD)
    assert refused("diagnose", *line) == f"rodlift diagnose: error: {said}"
    assert Path(card).read_text(encoding="utf-8") == CARD  # which is not replaced


def test_a_card_that_cannot_be_read_is_refused_with_its_name(
    well: Callable[[str], str], tmp_path: Path
) -> None:
    """In the words of the operating system, as for a case."""
    missing = refused("diagnose", well("pumped"), str(tmp_path / "missing.csv"), *OF_THE_CARD)
    assert missing.startswith(f"rodlift diagnose: error: {tmp_path / 'missing.csv'}: ")
    folder = refused("diagnose", well("pumped"), str(tmp_path), *OF_THE_CARD)
    assert folder.startswith(f"rodlift diagnose: error: {tmp_path}: ")


# --------------------------------------------------------------------------- #
# The table of a result
# --------------------------------------------------------------------------- #
#: The names under which a table has the columns of a part that is asked for.
IN_COLUMNS: Final = frozenset(place[-1] for place, _, _ in ON_REQUEST.values())


def shown(value: object) -> str:
    """A value of an answer as the line of its name has it, with six figures."""
    if isinstance(value, Mapping):  # a quantity, of one number or of several
        numbers = value["value"] if isinstance(value["value"], list) else [value["value"]]
        if not numbers or numbers == [None]:
            return "-"
        return f"{', '.join(as_text(each) for each in numbers)} {value['unit']}"
    if isinstance(value, list):
        return ", ".join(as_text(each) for each in value)
    return as_text(value)


def in_columns(value: object) -> bool:
    """Whether a part of a result is columns of one length: lists, or quantities of lists."""
    return (
        isinstance(value, Mapping)
        and bool(value)
        and all(
            isinstance(each, list)
            or (isinstance(each, Mapping) and isinstance(each["value"], list))
            for each in value.values()
        )
    )


def as_blocks(part: Mapping[str, Any]) -> dict[str, Any]:
    """What a table shows of a part of an answer: each value as its line has it, and each
    part within it as a block of its own, but for columns, which come after the blocks."""
    found: dict[str, Any] = {}
    for name, value in part.items():
        if in_columns(value):
            continue
        is_a_part = isinstance(value, Mapping) and set(value) != {"value", "unit"}
        found[name] = as_blocks(value) if is_a_part else shown(value)
    return found


def read_back(lines: list[str]) -> tuple[dict[str, Any], dict[str, list[str]]]:
    """The blocks of a table as nested dictionaries of texts, and its columns by their name.

    A name at the start of a line begins a part. A line two spaces further in than its part
    is within it: a name alone begins a part of its own, and a name with a text is a value.
    The lines of columns are kept as they are.
    """
    blocks: dict[str, Any] = {}
    columns: dict[str, list[str]] = {}
    within: list[tuple[int, dict[str, Any]]] = []
    for line in lines:
        depth = (len(line) - len(line.lstrip(" "))) // 2
        if depth == 0 and line in IN_COLUMNS:
            columns[line] = []
            continue
        if columns:
            columns[list(columns)[-1]].append(line)
            continue
        while within and within[-1][0] >= depth:
            within.pop()
        part = within[-1][1] if within else blocks
        found = cells(line)
        if len(found) == 1:
            part[found[0]] = {}
            within.append((depth, part[found[0]]))
        else:
            label, text = found
            part[label] = text
    return blocks, columns


#: Command lines whose tables these tests read: the well, and the options.
TABLES: Final[list[tuple[str, str, tuple[str, ...]]]] = [
    ("pump", "shallow", ("--damping-viscosity", "2 cP", "--card-points", "4")),
    ("pump", "coarse", ("--damping-viscosity", "5 cP", "--minimum-intake-pressure", "8 MPa")),
    ("simulate", "shallow", (*AT_10_BAR, "--card-points", "3", "--units", "field")),
    ("simulate", "tagging", ("--intake-pressure", "4 MPa", "--damping-viscosity", "5 cP")),
    ("checks", "pumped", (*AT_10_BAR, "--unit-rating", UNIT_DESIGNATION, "--torque-points", "3")),
    ("checks", "harmonic", AT_10_BAR),
    ("diagnose", "pumped", ("CARD", *OF_THE_CARD, "--card-points", "5", "--units", "field")),
    ("unit", "pumped", ("--cycle-points", "4", "--units", "length=in,angle=deg")),
]


@pytest.mark.parametrize(
    ("command", "name", "options"),
    TABLES,
    ids=[" ".join((command, name, *options)) for command, name, options in TABLES],
)
def test_the_table_of_a_command_has_the_numbers_of_its_json_with_six_figures(
    command: str, name: str, options: tuple[str, ...], well: Callable[[str], str], card: str
) -> None:
    words = (command, well(name), *(card if word == "CARD" else word for word in options))
    answer = written(*words)
    table = run(*words)
    assert table.status == (OK if answer["status"] == "ok" else NOT_OK)
    lines = table.out.splitlines()
    if answer["status"] != "ok":
        assert lines[0] == f"status: {answer['status']}: {one_line(answer['message'])}"
        lines = lines[1:]
    blocks, columns = read_back(lines)
    # The inputs, the result and the methods, each under its name and only where it has
    # any, with the parts of the result within it; then the columns, under their name.
    # A key of the result under its former name is for a program, and not in the table.
    former = FORMER_KEYS.get(command, {})
    for_a_person = {
        **answer,
        "result": {key: value for key, value in answer["result"].items() if key not in former},
    }
    assert blocks == {
        part: as_blocks(for_a_person[part])
        for part in ("inputs", "result", "methods")
        if answer[part]
    }
    asked: Any = answer["result"]
    for name_within in ON_REQUEST[command][0]:
        asked = asked.get(name_within) if isinstance(asked, Mapping) else None
    named = ON_REQUEST[command][0][-1]
    assert columns == ({} if asked is None else {named: columns_as_lines(asked)})
    # Every value starts in one column of the table, whatever the depth of its name.
    end_of_the_blocks = len(lines) - sum(1 + len(each) for each in columns.values())
    values = [line for line in lines[:end_of_the_blocks] if len(cells(line)) == 2]
    assert len({len(line) - len(cells(line)[1]) for line in values}) == 1
    # What the library said goes to the standard error, one line each.
    assert table.err.splitlines() == [
        f"warning: {each['category']}: {one_line(each['message'])}" for each in answer["warnings"]
    ]


def test_a_key_under_its_former_name_is_in_the_json_and_not_in_the_table(
    well: Callable[[str], str], card: str
) -> None:
    """The travel of the plunger of a diagnosis, ``pump_stroke`` up to 1.1 (#511).

    A program reads the JSON, which has the number under both keys until 2.0. A table is
    for a person, who reads the new name. The stroke in the barrel keeps the name in the
    table of a simulation.
    """
    words = ("diagnose", well("pumped"), card, *OF_THE_CARD)
    result = written(*words)["result"]
    assert list(result)[:2] == ["plunger_travel", "pump_stroke"]
    assert result["pump_stroke"] == result["plunger_travel"]
    table = run(*words)
    assert (table.status, table.err) == (OK, "")
    labels = [cells(line)[0] for line in table.out.splitlines()]
    assert labels[labels.index("result") + 1] == "plunger_travel"
    assert "pump_stroke" not in labels
    simulated = run("simulate", well("shallow"), *AT_10_BAR)
    assert "pump_stroke" in [cells(line)[0] for line in simulated.out.splitlines()]


def test_a_result_with_parts_within_it_is_written_as_blocks(
    well: Callable[[str], str],
) -> None:
    """The checks of *Getting started*: a block for the rods, the torque and the unit."""
    ran = run(
        "checks", well("pumped"), "--intake-pressure", "4.6 MPa", "--damping-viscosity",
        "5 cP", "--unit-rating", UNIT_DESIGNATION, "--units", "field,torque=kN.m",
    )  # fmt: skip
    assert (ran.status, ran.err) == (OK, "")
    lines = ran.out.splitlines()
    result = lines[lines.index("result") + 1 : lines.index("methods")]
    assert [line[: len(line) - len(line.lstrip())] + cells(line)[0] for line in result] == [
        "  peak_polished_rod_load",
        "  minimum_polished_rod_load",
        "  stroke_length",
        "  strokes_per_minute",
        "  rod_string",
        "    tensile_strength",
        "    service_factor",
        "    derating",
        "    top_depth",
        "    max_stress",
        "    min_stress",
        "    allowable_stress",
        "    loading_percent",
        "    actual_service_factor",
        "    in_compression",
        "    ok",
        "  torque",
        "    counterbalance",
        "    max_moment",
        "    peak",
        "    minimum",
        "    cyclic_load_factor",
        "  pumping_unit",
        "    torque_rating",
        "    structure_capacity",
        "    max_stroke",
        "    torque_loading_percent",
        "    structure_loading_percent",
        "    stroke_loading_percent",
        "    critical_speed",
        "    rating_speed",
        "    speed_loading_percent",
        "    ok",
    ]
    # One number for each section of the rods, from the top, on the line of its quantity.
    top_depth = next(line for line in result if cells(line)[0] == "top_depth")
    assert cells(top_depth)[1] == "0, 1968.5 ft"  # 600 m
    in_compression = next(line for line in result if cells(line)[0] == "in_compression")
    assert cells(in_compression)[1] == "False, False"
    assert cells(next(line for line in result if cells(line)[0] == "counterbalance")) == [
        "counterbalance",
        "optimum",
    ]


# --------------------------------------------------------------------------- #
# The CSV file of the cards, of the torque and of the cycle
# --------------------------------------------------------------------------- #
#: A command line of each command that asks for its part by a count: the name of the
#: well, and the options.
ASKED: Final[dict[str, tuple[str, tuple[str, ...]]]] = {
    "pump": ("shallow", ("--damping-viscosity", "2 cP", "--card-points", "5")),
    "simulate": ("shallow", (*AT_10_BAR, "--card-points", "5")),
    "checks": ("shallow", (*AT_10_BAR, "--torque-points", "5")),
    "diagnose": ("shallow", ("CARD", *OF_THE_CARD, "--card-points", "5")),
    "unit": ("shallow", ("--cycle-points", "5")),
}


@pytest.mark.parametrize(("command", "points"), [
    ("pump", 200), ("simulate", 200), ("checks", 200), ("diagnose", None),
])  # fmt: skip
def test_a_count_above_the_points_of_the_cycle_gives_every_point(
    command: str,
    points: int | None,
    well: Callable[[str], str],
    card: str,
    tmp_path: Path,
) -> None:
    """The points of the file without a count, in their order, as the help says (#449)."""
    place, _, option = ON_REQUEST[command]
    name, options = ASKED[command]
    *words, _ = (command, well(name), *(card if word == "CARD" else word for word in options))
    names, values = as_columns(at(written(*words, "10000")["result"], place))
    file = tmp_path / "every.csv"
    written(*words[:-1], option, str(file))
    first, others = rows_of(file)
    assert first == names
    assert [[float(text) for text in row] for row in others] == [
        list(point) for point in zip(*values, strict=True)
    ]
    assert len(others) == (points or len(Path(card).read_text(encoding="utf-8").splitlines()) - 1)


#: What the table of each command says where its part is written to a file.
WRITTEN_TO: Final = {
    "pump": "the cards are written to",
    "simulate": "the cards are written to",
    "checks": "the torque over the cycle is written to",
    "diagnose": "the pump card is written to",
    "unit": "the cycle is written to",
}


@pytest.mark.parametrize("command", list(ASKED))
@pytest.mark.parametrize("units_shown", [None, "field", "si,length=ft,force=kN,angle=deg"])
def test_the_file_has_the_numbers_of_the_json_and_the_result_has_them_no_longer(
    command: str,
    units_shown: str | None,
    well: Callable[[str], str],
    card: str,
    tmp_path: Path,
) -> None:
    place, _, option = ON_REQUEST[command]
    name, options = ASKED[command]
    words = [
        command,
        well(name),
        *(card if word == "CARD" else word for word in options),
        *(() if units_shown is None else ("--units", units_shown)),
    ]
    in_the_result = written(*words)
    file = tmp_path / "written.csv"
    file.write_text("what was there before\n" * 100, encoding="utf-8")
    to_the_file = written(*words, option, str(file))
    # The answer is the same one, but for the part, which is in the file, and for the
    # name of the file, which is the last of the inputs.
    assert to_the_file["inputs"] == {
        **in_the_result["inputs"],
        option[2:].replace("-", "_"): str(file),
    }
    assert to_the_file["result"] == but(in_the_result["result"], place)
    for other in ("rodlift", "format_version", "command", "status", "methods", "warnings"):
        assert to_the_file[other] == in_the_result[other]
    # The file: the names of the columns with their units, then the numbers, digit for digit.
    names, values = as_columns(at(in_the_result["result"], place))
    first, others = rows_of(file)
    assert first == names
    assert [[float(text) for text in row] for row in others] == [
        list(point) for point in zip(*values, strict=True)
    ]
    assert len(others) == 5
    table = run(*words, option, str(file))
    assert table.status == OK
    assert table.out.splitlines()[-1] == f"{WRITTEN_TO[command]} {file}"


@pytest.mark.parametrize(
    ("command", "options", "points"),
    [
        ("pump", ("--damping-viscosity", "2 cP"), 200),
        ("simulate", AT_10_BAR, 200),
        ("checks", AT_10_BAR, 200),
        ("diagnose", ("CARD", *OF_THE_CARD), 16),
    ],
)
def test_without_a_count_the_file_has_every_point_of_the_cycle(
    command: str,
    options: tuple[str, ...],
    points: int,
    well: Callable[[str], str],
    card: str,
    tmp_path: Path,
) -> None:
    """The 200 points of a cycle of the shallow well, and the sixteen of the card."""
    file = tmp_path / "every.csv"
    _, asks, option = ON_REQUEST[command]
    words = (command, well("shallow"), *(card if word == "CARD" else word for word in options))
    answer = written(*words, option, str(file))
    assert len(rows_of(file)[1]) == points
    counted = written(*words, asks, str(points))
    place = ON_REQUEST[command][0]
    names, values = as_columns(at(counted["result"], place))
    assert rows_of(file) == (
        names,
        [[repr(each) for each in point] for point in zip(*values, strict=True)],
    )
    assert answer["result"] == but(counted["result"], place)


def test_without_a_count_the_torque_has_every_point_beyond_the_most_of_an_option(
    tmp_path: Path,
) -> None:
    """A cycle of 10,001 points, one more than the option of a count takes."""
    case = tmp_path / "fine.json"
    parts = {**SHALLOW_PUMPED, "options": {"points_per_cycle": 10_001}}
    case.write_text(json.dumps({"format_version": FORMAT_VERSION, **parts}), encoding="utf-8")
    file = tmp_path / "torque.csv"
    written("checks", str(case), *AT_10_BAR, "--torque-csv", str(file))
    assert len(rows_of(file)[1]) == 10_001


def test_the_cycle_of_a_unit_goes_to_a_file_with_its_count(
    well: Callable[[str], str], tmp_path: Path
) -> None:
    """Its crank angles are spread over a turn: they have no number of their own."""
    file = tmp_path / "cycle.csv"
    assert refused("unit", well("shallow"), "--cycle-csv", str(file)) == (
        "rodlift unit: error: --cycle-csv is given without --cycle-points, which says how many "
        "points the cycle has"
    )
    assert not file.exists()
    written("unit", well("shallow"), "--cycle-points", "3", "--cycle-csv", str(file))
    assert column(file, "crank_angle (rad)") == [0.0, math.pi, 2.0 * math.pi]


@pytest.mark.parametrize(
    ("command", "options"),
    [
        ("pump", ("--damping-viscosity", "5 cP", "--card-csv")),
        ("simulate", ("--intake-pressure", "4 MPa", "--damping-viscosity", "5 cP", "--card-csv")),
        ("checks", ("--intake-pressure", "4 MPa", "--damping-viscosity", "5 cP", "--torque-csv")),
    ],
)
def test_a_result_without_its_part_writes_no_file(
    command: str, options: tuple[str, ...], well: Callable[[str], str], tmp_path: Path
) -> None:
    """A fluid without a value at the pump: no result, and so no file. A file of that name
    is left as it was, and the inputs do not name it."""
    file = tmp_path / "before.csv"
    file.write_text("what was there before\n", encoding="utf-8")
    # Where the fluid model has no value NumPy warns before the library says so (#417).
    with np.errstate(invalid="ignore"):
        answer = written(command, well("cold"), *options, str(file))
        table = run(command, well("cold"), *options, str(file))
    assert (answer["status"], answer["result"]) == ("out_of_correlation_domain", None)
    assert file.read_text(encoding="utf-8") == "what was there before\n"
    assert all(not name.endswith("_csv") for name in answer["inputs"])
    assert table.status == NOT_OK
    assert "written to" not in table.out


@pytest.mark.parametrize(
    ("name", "options", "why"),
    [
        (
            "harmonic",
            AT_10_BAR,
            "the motion of the rod pump of the case is not a pumping unit, and the torque "
            "needs its linkage",
        ),
        (
            "air_balanced",
            AT_10_BAR,
            "the torque of an air-balanced unit needs its counterbalance, the four options "
            "--air-, and has no optimum here",
        ),
    ],
)
def test_the_file_of_a_torque_that_the_checks_do_not_compute_is_refused(
    name: str, options: tuple[str, ...], why: str, well: Callable[[str], str], tmp_path: Path
) -> None:
    file = tmp_path / "torque.csv"
    assert refused("checks", well(name), *options, "--torque-csv", str(file)) == (
        f"rodlift checks: error: --torque-csv is given, and the gearbox torque is not computed: "
        f"{why}"
    )
    assert not file.exists()
    # Without the file the checks are computed, with no torque.
    assert "torque" not in written("checks", well(name), *options)["result"]


# --------------------------------------------------------------------------- #
# What is refused
# --------------------------------------------------------------------------- #
#: A command line of each command, without its case.
ONE_OF_EACH: Final[dict[str, tuple[str, ...]]] = {
    "pump": ("--damping-viscosity", "5 cP"),
    "simulate": AT_10_BAR,
    "checks": AT_10_BAR,
    "diagnose": ("CARD", *OF_THE_CARD),
    "unit": (),
}
#: What each command needs a rod pump for, as its refusal says.
NEEDS: Final = {
    "pump": "the operating point of a rod pump",
    "simulate": "the simulation of a rod pump",
    "checks": "the checks of a rod-pump design",
    "diagnose": "the diagnosis of a card",
    "unit": "the motion of a pumping unit",
}


@pytest.mark.parametrize("command", list(ONE_OF_EACH))
def test_a_case_without_a_rod_pump_is_refused_by_every_command(
    command: str, well: Callable[[str], str], card: str, tmp_path: Path
) -> None:
    options = [card if word == "CARD" else word for word in ONE_OF_EACH[command]]
    said = f"rodlift {command}: error: the case has no rod pump, which {NEEDS[command]} needs"
    assert refused(command, well("flowing"), *options) == said
    # And where its part goes to a file without a count, which is then not written: the
    # cycle of a unit, which needs its count.
    _, asks, option = ON_REQUEST[command]
    counted = (asks, "3") if command == "unit" else ()
    file = tmp_path / "part.csv"
    assert refused(command, well("flowing"), *options, *counted, option, str(file)) == said
    assert not file.exists()


def test_the_motion_of_a_unit_is_that_of_a_pumping_unit(well: Callable[[str], str]) -> None:
    assert refused("unit", well("harmonic")) == (
        "rodlift unit: error: the motion of the rod pump of the case is a SurfaceMotion, and "
        "not a pumping unit by its API Spec 11E dimensions (type PumpingUnit), whose motion "
        "the command gives"
    )


@pytest.mark.parametrize(
    ("arguments", "said"),
    [
        (
            ("checks", "shallow", *AT_10_BAR, "--service-factor", "-1"),
            "service_factor must be positive, got -1.0",
        ),
        (
            ("checks", "shallow", *AT_10_BAR, "--derating", "1.5"),
            "derating factors must be in (0, 1]",
        ),
        (
            ("checks", "shallow", *AT_10_BAR, "--unit-rating", "X-1"),
            "cannot read pumping-unit designation 'X-1' (e.g. 'C-228D-213-86')",
        ),
        (
            ("pump", "shallow", "--damping-viscosity", "2 cP", "--slippage-viscosity", "1 cP"),
            "slippage_viscosity is given without plunger_clearance and plunger_length, which "
            "the slippage past the plunger needs",
        ),
    ],
    ids=["a service factor", "a derating", "a designation", "a slippage without a plunger"],
)
def test_what_the_calculation_refuses_is_said_in_one_line_without_the_usage(
    arguments: tuple[str, ...], said: str, well: Callable[[str], str]
) -> None:
    ran = run(arguments[0], well(arguments[1]), *arguments[2:])
    assert (ran.status, ran.out) == (REFUSED, "")
    assert ran.err == f"rodlift {arguments[0]}: error: {said}\n"


@pytest.mark.parametrize("command", ["pump", "simulate", "checks"])
@pytest.mark.parametrize(
    ("change", "said"),
    [
        (
            {"motion": {**HARMONIC, "strokes_per_minute": quantity(400.0, "1/min")}},
            "at 400 strokes/min a simulation would run 101 cycles, for the 15 s of the well "
            "that it covers at least, and it runs 100 at most by itself: check the pumping "
            "speed and its unit, or give the number of cycles to simulate (cycles)",
        ),
        (
            {"rods": {**RODS, "sections": [{"length": "1500000 m", "diameter": "0.75 in"}]}},
            "a stress wave takes 292.2 s to travel this rod string (1.5e+06 m), which is more "
            "than the cycle of the pump (5 s at 12 strokes/min), and the calculation takes a "
            "rod string that a wave travels within a cycle: check the lengths of its sections "
            "and the pumping speed, with their units",
        ),
    ],
    ids=["a speed", "a rod string"],
)
def test_a_pump_far_from_any_well_is_refused_in_one_line(
    command: str, change: dict[str, Any], said: str, tmp_path: Path
) -> None:
    """The refusals of the library (#435), where it took minutes or gigabytes to answer."""
    parts = {**WELLS["shallow"], "rod_pump": {**WELLS["shallow"]["rod_pump"], **change}}
    file = tmp_path / "far.json"
    file.write_text(json.dumps({"format_version": FORMAT_VERSION, **parts}), encoding="utf-8")
    assert refused(command, str(file), *ONE_OF_EACH[command]) == f"rodlift {command}: error: {said}"


def test_a_card_of_a_rod_string_far_from_any_well_is_refused_in_one_line(
    card: str, tmp_path: Path
) -> None:
    long = {**RODS, "sections": [{"length": "1500000 m", "diameter": "0.75 in"}]}
    parts = {**WELLS["shallow"], "rod_pump": {**WELLS["shallow"]["rod_pump"], "rods": long}}
    file = tmp_path / "far.json"
    file.write_text(json.dumps({"format_version": FORMAT_VERSION, **parts}), encoding="utf-8")
    assert refused("diagnose", str(file), card, *OF_THE_CARD).startswith(
        "rodlift diagnose: error: a stress wave takes 292.2 s to travel this rod string "
        "(1.5e+06 m), which is more than the cycle of the card (7.5 s at 8 strokes/min), "
    )


@pytest.mark.parametrize(
    ("arguments", "word"),
    [
        (("pump", "shallow"), "--damping-viscosity"),
        (("simulate", "shallow", "--damping-viscosity", "2 cP"), "--intake-pressure"),
        (("checks", "shallow", "--intake-pressure", "10 bar"), "--damping-viscosity"),
        (("diagnose", "shallow"), "CARD"),
        (("diagnose", "shallow", "CARD", "--discharge-pressure", "1 MPa"), "--strokes-per-minute"),
        (("diagnose", "shallow", "CARD", "--strokes-per-minute", "8 spm"), "--discharge-pressure"),
        (
            (
                "diagnose",
                "shallow",
                "CARD",
                *OF_THE_CARD,
                "--damping-factor",
                "0.1",
                "--damping-coefficient",
                "0.3 1/s",
            ),
            "--damping-factor",
        ),
        (
            ("checks", "shallow", *AT_10_BAR, "--service-factor", "nan"),
            "argument --service-factor: must be a finite number",
        ),
        (
            ("checks", "shallow", *AT_10_BAR, "--derating", "nan"),
            "argument --derating: must be a finite number",
        ),
        (
            ("diagnose", "shallow", "CARD", *OF_THE_CARD, "--damping-factor", "inf"),
            "argument --damping-factor: must be a finite number",
        ),
        (("pump", "shallow", "--damping-viscosity", "5 MPa"), "--damping-viscosity"),
        (("pump", "shallow", "--damping-viscosity", "5"), "--damping-viscosity"),
        (
            ("checks", "shallow", *AT_10_BAR, "--counterbalance-phase", "5 kN.m"),
            "--counterbalance-phase",
        ),
        (("unit", "shallow", "--cycle-points", "1"), "--cycle-points"),
        (("checks", "shallow", *AT_10_BAR, "--torque-points", "10001"), "--torque-points"),
        (("simulate", "shallow", *AT_10_BAR, "--card"), "--card"),
        (("unit", "shallow", "--units"), "--units"),
    ],
    ids=lambda value: " ".join(value) if isinstance(value, tuple) else None,
)
def test_a_command_line_of_another_form_is_refused_with_the_usage(
    arguments: tuple[str, ...], word: str, well: Callable[[str], str], card: str
) -> None:
    """In the words of ``argparse``, which change with the version of Python."""
    names = {"CARD": card}
    ran = run(arguments[0], well(arguments[1]), *(names.get(each, each) for each in arguments[2:]))
    assert (ran.status, ran.out) == (REFUSED, "")
    assert ran.err.startswith("usage: rodlift ")  # of the command, or of the program
    last = ran.err.splitlines()[-1]
    assert ": error: " in last
    assert word in last


def test_a_number_of_the_command_line_is_finite(well: Callable[[str], str]) -> None:
    for text, value in (("0.9", 0.9), ("1e-3", 1e-3), (" 2 ", 2.0), ("-0", -0.0)):
        assert _cli._a_number(text) == value
    for text in ("", "nan", "inf", "-Infinity", "0.9.1", "1,5", "x"):
        with pytest.raises(argparse.ArgumentTypeError, match=r"must be a finite number, as 0\.9"):
            _cli._a_number(text)


# --------------------------------------------------------------------------- #
# Any card, in any units, and anything in the file of a card
# --------------------------------------------------------------------------- #
@settings(max_examples=40, deadline=None)
@given(
    data=st.data(),
    points=st.integers(8, 60),
    stroke=st.floats(0.3, 6.0),
    mean=st.floats(5e3, 8e4),
    swing=st.floats(0.0, 0.9),
    speed=st.floats(1.0, 20.0),
    asked=st.none() | st.integers(2, 60),
    units_=shown_units("rod_pump_diagnose"),
)
def test_any_card_in_any_units_is_what_the_tool_gives(
    data: st.DataObject,
    points: int,
    stroke: float,
    mean: float,
    swing: float,
    speed: float,
    asked: int | None,
    units_: tuple[dict[str, str] | None, Any],
    folder: Path,
) -> None:
    """A card of any points, its columns in any units, read as the tool reads its argument."""
    angle = 2.0 * np.pi * np.arange(points) / points
    length = data.draw(st.sampled_from(unit_names("length")))
    force = data.draw(st.sampled_from(unit_names("force")))
    position = in_unit((0.5 * stroke * (1.0 - np.cos(angle))).tolist(), length, "length")
    load = in_unit((mean * (1.0 + swing * np.sin(angle))).tolist(), force, "force")
    spm, _ = quantity_in(data.draw, speed, "pumping_speed")
    discharge, _ = quantity_in(data.draw, 10.0e6, "pressure")
    arguments: dict[str, Any] = {
        "rods": RODS,  # those of the rod pump of the well "pumped", with their units
        "card": {
            "position": quantity(position, length),
            "load": quantity(load, force),
            "strokes_per_minute": spm,
        },
        "discharge_pressure": discharge,
        **({} if asked is None else {"card_points": asked}),
        **({} if units_[0] is None else {"units": units_[0]}),
    }
    drawn = folder / "drawn"
    drawn.mkdir(exist_ok=True)
    try:
        expected = call("rod_pump_diagnose", arguments)
    except InvalidInputError:
        assert run(*command_line("rod_pump_diagnose", arguments, drawn)).status == REFUSED
        return
    assert written(*command_line("rod_pump_diagnose", arguments, drawn)) == expected


#: Any character that a text file of UTF-8 can hold: every one but the surrogates.
IN_UTF_8: Final = st.characters(codec="utf-8")
#: Lines that are, or are nearly, those of a card.
NEAR: Final = st.sampled_from(
    [
        "position (m),load (N)", "load (kN),position (ft)", "surface_position (m),surface_load (N)",
        "position (m),load (kN),time (s)", "0.5,30000", "1.2,4e4", "0.3,2.5e4,1", ",", "", " ",
        "nan,1", "1,2,3", '"1",2', "1e999,1", "-0,0",
    ]
)  # fmt: skip


@settings(max_examples=150, deadline=None)
@given(
    first=NEAR | st.text(IN_UTF_8, max_size=40),
    lines=st.lists(NEAR | st.text(IN_UTF_8, max_size=30), max_size=30),
    repeated=st.integers(0, 12),
    newline=st.sampled_from(["\n", "\r\n", "\r"]),
    raw=st.none() | st.binary(max_size=200),
)
def test_anything_in_the_file_of_a_card_is_read_or_refused_in_one_line(
    first: str, lines: list[str], repeated: int, newline: str, raw: bytes | None, folder: Path
) -> None:
    """A status of the four but the failure, never an exception, and a refusal in one line
    of bounded length."""
    drawn = folder / "drawn"
    drawn.mkdir(exist_ok=True)
    file = drawn / "any.csv"
    if raw is None:
        text = newline.join([first, *lines, *(["0.5,30000"] * repeated)])
        file.write_text(text, encoding="utf-8", newline="")
    else:
        file.write_bytes(raw)
    ran = run("diagnose", str(folder / "pumped.json"), str(file), *OF_THE_CARD)
    assert ran.status in (OK, NOT_OK, REFUSED), ran
    if ran.status == REFUSED:
        assert ran.out == ""
        assert ran.err.startswith("rodlift diagnose: error: "), ran.err
        assert ran.err.count("\n") == 1
        assert len(ran.err) < 1200
    else:
        assert written("diagnose", str(folder / "pumped.json"), str(file), *OF_THE_CARD)
