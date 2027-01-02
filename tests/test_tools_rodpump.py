"""The tools of the rod pump: operating point, simulation, checks, a card and the unit (#186).

``tests/test_tools.py`` holds what every tool follows: the snapshot, the form of the
schemas, the units, what is refused and what leaves a call. These tests hold what is
particular to the five tools of the rod pump:

- the examples of *Getting started*, of *Designing a rod-pumped well* and of *Simulating a
  rod pump* through the tools, with the numbers of those pages;
- the answer of each tool against the direct call of the library, to the last digit, and
  against the calculation that the command line is to run;
- every status that a simulation and an operating point can have, each with a well that
  has it, and what the answer says with it;
- the cards and the cycles that come on request: which points they have, and what they
  cost;
- the bounds of these tools, on the sections of a rod string, on the cycles of a
  simulation and on the points of a measured card, and the work that they keep; and those
  of the library, on the travel of a stress wave and on the pumping speed, with the place
  in the arguments that a tool gives them;
- what these tools refuse, in their words, and what the library reports through them.
"""

from __future__ import annotations

import dataclasses
import functools
import itertools
import json
import math
import warnings
from collections.abc import Callable, Iterator
from typing import Any, Final

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import rodlift.nodal
import rodlift.rodpump
from input_strategies import DIMENSIONS, STRATEGIES, numbers
from rodlift import _tools, units
from rodlift._calculations import (
    FORMER_KEYS,
    Answer,
    Former,
    Quantity,
    Units,
    _some,
    pumping_unit_kinematics,
    rod_pump_design_checks,
    rod_pump_diagnose,
    rod_pump_operating_point,
    rod_pump_simulate,
)
from rodlift._catalogue import KINDS
from rodlift._data import read, read_number
from rodlift._kinds import kind_of
from rodlift._report import arithmetic, collect, distinct, report
from rodlift._status import MEANINGS
from rodlift._tools import (
    MOST_CARD_POINTS,
    MOST_CYCLES,
    MOST_POINTS,
    MOST_SECTIONS,
    MOST_VALUES,
    TOOLS,
    call,
    input_schema,
    output_schema,
    text_of,
)
from rodlift.case import Case, SurfaceCard, _read_parts
from rodlift.exceptions import (
    Diagnostic,
    InvalidInputError,
    RodliftWarning,
    SimulationWarning,
    UnitsWarning,
)
from rodlift.flow import (
    FlowState,
    GradientResult,
    available_correlations,
    get_correlation,
    register_correlation,
    unregister_correlation,
)
from rodlift.inflow import CompositeIPR, LinearIPR, VogelIPR
from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    ROD_GRADE_TENSILE_STRENGTH,
    SERVICE_FACTORS,
    AirCounterbalance,
    CrankCounterbalance,
    Pump,
    PumpingUnit,
    RodPumpResult,
    RodPumpSystem,
    RodSection,
    RodString,
    SimulationOptions,
    SurfaceMotion,
    Tubing,
    UnitRating,
    check_pumping_unit,
    diagnose,
    optimum_counterbalance,
    parse_unit_designation,
    rod_string_loading,
    simulate,
    torque_analysis,
)
from schema_check import check
from tool_arguments import (
    A_CARD,
    DAMPING,
    LATER,
    PUMPED,
    PUMPING_UNIT,
    ROD_PUMP,
    RODS,
    SHALLOW_PUMPED,
    UNIT_DESIGNATION,
    VALID_FLOW,
    VALID_ROD_PUMP,
    quantity,
    quantity_in,
    shown_units,
    with_units,
    written_as_given,
)

ROD_PUMP_TOOLS: Final = (
    "rod_pump_operating_point",
    "rod_pump_simulate",
    "rod_pump_design_checks",
    "rod_pump_diagnose",
    "pumping_unit_kinematics",
)
#: The three that simulate the pump of a well.
SIMULATING: Final = ROD_PUMP_TOOLS[:3]
INPUTS: Final = {name: input_schema(tool) for name, tool in TOOLS.items()}
OUTPUTS: Final = {name: output_schema(tool) for name, tool in TOOLS.items()}
IN: Final = units.INCH
DAY: Final = units.M3_PER_DAY
#: Where one client cuts the result of a tool, in tokens. A token is one byte at least.
MOST_TOKENS: Final = 25_000
#: The fit of the plunger that *Getting started* and *Designing a rod-pumped well* take.
PLUNGER_FIT: Final[dict[str, Any]] = {
    "plunger_clearance": quantity(0.004, "in"),
    "plunger_length": quantity(48.0, "in"),
}
#: The operating point of *Getting started*, section 5, as a model asks for it.
THE_POINT: Final[dict[str, Any]] = {**PUMPED, "damping_viscosity": DAMPING, **PLUNGER_FIT}
#: The same well without its inflow, for a simulation at an intake pressure.
SIMULATED: Final[dict[str, Any]] = {
    **{name: part for name, part in PUMPED.items() if name != "inflow"},
    "damping_viscosity": DAMPING,
}
#: A grid of 300 points for the tests that are not about the grid (1,500 by default).
COARSE: Final[dict[str, Any]] = {"points_per_cycle": 300}


def wrong_arguments(name: str, arguments: object) -> list[str]:
    """What the schema of the arguments of the tool ``name`` finds wrong in ``arguments``."""
    return check(INPUTS[name], INPUTS[name], arguments)[0]


def wrong_answer(name: str, written: object) -> list[str]:
    """What the schema of the answer of the tool ``name`` finds wrong in ``written``."""
    return check(OUTPUTS[name], OUTPUTS[name], written)[0]


def refusal(name: str, arguments: object) -> str:
    """The words with which the tool ``name`` refuses ``arguments``."""
    with pytest.raises(InvalidInputError) as refused:
        call(name, arguments)
    return str(refused.value)


def answered(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """The answer of the tool ``name``, which its two schemas take."""
    assert wrong_arguments(name, arguments) == []
    written = call(name, arguments)
    assert wrong_answer(name, written) == []
    assert json.loads(text_of(written)) == written
    return written


def case_of(arguments: dict[str, Any]) -> Case:
    """The case that the parts of ``arguments`` describe, as the library reads them."""
    names = ("fluid", "well", "inflow", "rod_pump", "options")
    parts: dict[str, Any] = {name: arguments[name] for name in names if name in arguments}
    return Case(**_read_parts(parts, units_required=True))


def value(written: dict[str, Any], *names: str) -> Any:
    """The number of a quantity of the result of an answer, by the keys that lead to it."""
    found = written["result"]
    for name in names:
        found = found[name]
    return found["value"]


def without(data: dict[str, Any], *names: str) -> dict[str, Any]:
    return {name: each for name, each in data.items() if name not in names}


def conditions_of(case: Case) -> dict[str, Any]:
    """What a simulation takes of the well of a case, as *A well as data* gives it."""
    well = case.need("well")
    return {
        "wellhead_pressure": well.wellhead_pressure,
        "pump_temperature": well.bottomhole_temperature,
        "surface_temperature": well.surface_temperature,
    }


@functools.cache
def the_point() -> Any:
    """The operating point of *Getting started* by the library, as its page computes it."""
    case = case_of(PUMPED)
    return rodlift.nodal.rod_pump_operating_point(
        case.need("inflow"),
        case.need("rod_pump"),
        **conditions_of(case),
        damping_viscosity=0.005,
        plunger_clearance=0.004 * IN,
        plunger_length=48 * IN,
    )


@functools.cache
def the_pumped_well() -> dict[str, Any]:
    """The operating point of *Getting started* through the tool, in SI: computed once."""
    return answered("rod_pump_operating_point", THE_POINT)


def at_the_point(**more: Any) -> dict[str, Any]:
    """The arguments of a simulation of *Getting started* at the intake pressure of its point."""
    intake = the_pumped_well()["result"]["intake_pressure"]
    return {**SIMULATED, "intake_pressure": intake, **more}


# --------------------------------------------------------------------------- #
# The examples of the documentation, through the tools
# --------------------------------------------------------------------------- #
def test_the_rod_pump_is_read_as_getting_started_builds_it() -> None:
    """*Getting started*, section 5: the system, and the stroke of its unit."""
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=60.0, water_cut=0.40)
    system = RodPumpSystem(
        rods=RodString(
            (
                RodSection(length=600.0, diameter=0.875 * IN),
                RodSection(length=900.0, diameter=0.75 * IN),
            ),
            polished_rod_diameter=1.25 * IN,
        ),
        tubing=Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True),
        pump=Pump(plunger_diameter=1.75 * IN, dead_space=0.5),
        motion=PumpingUnit(
            geometry="class_i",
            a=111 * IN, c=96.05 * IN, p=114 * IN, r=37 * IN, k=151.34 * IN, i=96 * IN,
            strokes_per_minute=8.0,
        ),
        fluid=fluid,
    )  # fmt: skip
    case = case_of(PUMPED)
    assert case.rod_pump == system
    # A rate in m³/d is read by a division, where the page multiplies: the last digit.
    built = CompositeIPR.from_test(
        9.0e6,
        20 * DAY,
        pressure=5.0e6,
        bubble_point=fluid.bubble_point(units.degc_to_k(70.0)),
        water_cut=0.40,
    )
    read_ = case.need("inflow")
    assert isinstance(read_, CompositeIPR)
    for name in ("reservoir_pressure", "productivity_index", "bubble_point", "water_cut"):
        assert getattr(read_, name) == pytest.approx(getattr(built, name), rel=1e-15), name
    assert conditions_of(case) == {
        "wellhead_pressure": 0.5e6,
        "pump_temperature": units.degc_to_k(70.0),
        "surface_temperature": units.degc_to_k(25.0),
    }


@pytest.mark.stored_output
def test_the_pumped_well_of_getting_started_produces_what_its_page_says() -> None:
    """*Getting started*, section 5, with the numbers that its comments give."""
    shown = {"liquid_rate": "m3/d", "pressure": "MPa", "force": "kN"}
    written = answered("rod_pump_operating_point", {**THE_POINT, "units": shown})
    assert written["command"] == "pump"
    assert written["status"] == "ok"  # "the pump's delivery and the inflow agree here"
    assert "message" not in written
    result = written["result"]
    assert result["relationship"] == "CompositeIPR"
    assert result["rate"] == {"value": pytest.approx(21.4, abs=0.05), "unit": "m3/d"}
    assert result["intake_pressure"] == {"value": pytest.approx(4.6, abs=0.05), "unit": "MPa"}
    # "the pump is set at the perforations unless pressure_below_pump is given"
    assert result["bottomhole_pressure"] == result["intake_pressure"]
    assert result["last_intake_pressure"] == result["intake_pressure"]
    pump = result["pump"]
    assert pump["status"] == "ok"
    assert pump["peak_polished_rod_load"] == {"value": pytest.approx(54, abs=0.5), "unit": "kN"}
    assert pump["minimum_polished_rod_load"] == {"value": pytest.approx(29, abs=0.5), "unit": "kN"}
    assert pump["pump_stroke"] == {"value": pytest.approx(2.12, abs=0.005), "unit": "m"}
    assert pump["stroke_length"]["value"] == pytest.approx(2.24, abs=0.005)
    # The page: the part of the stroke that takes in fluid is about 94 %.
    taking_in = pump["effective_pump_stroke"]["value"] / pump["pump_stroke"]["value"]
    assert taking_in == pytest.approx(0.94, abs=0.005)
    # The page: the well is back at 21 m³/d, 70 % of what the reservoir could deliver at most.
    reservoir = answered("inflow", {"inflow": LATER["inflow"], "units": {"liquid_rate": "m3/d"}})
    most = reservoir["result"]["max_rate"]["value"]
    assert result["rate"]["value"] / most == pytest.approx(0.70, abs=0.005)
    assert written["methods"]["pressure_gradient"] == "aziz_govier_fogarasi"
    assert written["methods"]["plunger_slippage"] == "patterson_2007"
    assert written["warnings"] == []


@pytest.mark.stored_output
def test_the_unit_and_the_rods_of_getting_started_carry_its_design() -> None:
    """*Getting started*, section 6: the checks at the operating point of section 5."""
    asked = at_the_point(
        unit_rating=UNIT_DESIGNATION,
        service_factor=SERVICE_FACTORS["D"]["salt_water"],
        units={"system": "field"},
    )
    written = answered("rod_pump_design_checks", asked)
    assert written["command"] == "checks"
    assert written["status"] == "ok"
    unit = written["result"]["pumping_unit"]
    # "a gearbox of 228,000 in·lbf, a structure of 21,300 lbf and a nominal stroke of 86 in"
    assert unit["torque_rating"] == {"value": pytest.approx(228_000.0), "unit": "in.lbf"}
    assert unit["structure_capacity"] == {"value": pytest.approx(21_300.0), "unit": "lbf"}
    assert unit["max_stroke"] == {"value": pytest.approx(86.0 / 12.0), "unit": "ft"}
    assert unit["torque_loading_percent"] == pytest.approx(70, abs=0.5)
    assert unit["structure_loading_percent"] == pytest.approx(57, abs=0.5)
    assert unit["stroke_loading_percent"] == pytest.approx(103, abs=0.5)
    assert unit["speed_loading_percent"] == pytest.approx(44, abs=0.5)
    assert unit["ok"] is True  # "the stroke may pass its nominal value by 5 %"
    rods = written["result"]["rod_string"]
    assert rods["service_factor"] == 0.9
    assert rods["loading_percent"] == [pytest.approx(64, abs=0.5), pytest.approx(56, abs=0.5)]
    assert rods["in_compression"] == [False, False]
    assert rods["ok"] is True
    # The torque is that of the counterbalance "that makes its two peaks equal".
    torque = written["result"]["torque"]
    assert torque["counterbalance"] == "optimum"
    assert written["methods"]["allowable_rod_stress"] == "api"


@pytest.mark.stored_output
def test_the_card_of_getting_started_is_diagnosed_as_its_page_says() -> None:
    """*Getting started*, section 7: the simulated card stands for the measured one."""
    simulated = the_point().pump
    card = {
        "position": quantity(simulated.surface_position.tolist(), "m"),
        "load": quantity(simulated.surface_load.tolist(), "N"),
        "strokes_per_minute": quantity(8.0, "1/min"),
    }
    asked = {
        "rods": RODS,
        "card": card,
        "discharge_pressure": quantity(float(simulated.discharge_pressure), "Pa"),
        "wellhead_pressure": quantity(0.5, "MPa"),
        "card_points": MOST_POINTS,
    }
    written = answered("rod_pump_diagnose", asked)
    assert written["command"] == "diagnose"
    assert written["status"] == "ok"
    assert value(written, "plunger_travel") == pytest.approx(2.12, abs=0.005)
    assert written["result"]["points"] == 1500
    # "largest difference (about 1 %)" of the fluid load, over the card that the answer
    # has points of.
    direct = diagnose(
        simulated.rods,
        simulated.surface_position,
        simulated.surface_load,
        strokes_per_minute=8.0,
        discharge_pressure=simulated.discharge_pressure,
        wellhead_pressure=0.5e6,
    )
    fluid_load = float(np.ptp(simulated.pump_load))
    largest = float(np.abs(direct.pump_load - simulated.pump_load).max()) / fluid_load
    assert round(100.0 * largest) == 1
    chosen = _some(MOST_POINTS, 1500)
    assert value(written, "card", "pump_load") == direct.pump_load[chosen].tolist()
    assert value(written, "card", "pump_position") == direct.pump_position[chosen].tolist()
    assert written["methods"] == {"pump_card": "finite_difference"}
    assert written["warnings"] == []


#: *Designing a rod-pumped well*, sections 1 to 3: the well, and what its page prints for
#: each plunger diameter (in) and pumping speed (strokes/min).
DESIGNS: Final = {
    (1.5, 8.0): "135.5 bbl/d, intake  857 psi",
    (1.75, 8.0): "162.8 bbl/d, intake  686 psi",
    (2.0, 8.0): "179.5 bbl/d, intake  562 psi",
    (2.0, 10.0): "192.8 bbl/d, intake  447 psi",
}


def design(diameter: float, speed: float) -> dict[str, Any]:
    """The well of *Designing a rod-pumped well* with one pump and one speed."""
    return {
        "fluid": {"api": 32.0, "gas_sg": 0.75, "gor": quantity(60.0, "m3/m3"), "water_cut": 0.5},
        "well": {
            # The pump is at the depth of the rod string: the pipe is not read.
            "pipe": {
                "type": "Pipe.vertical_well",
                "depth": quantity(1200.0, "m"),
                "diameter": quantity(2.441, "in"),
            },
            "wellhead_pressure": quantity(100.0, "psi"),
            "bottomhole_temperature": quantity(330.0, "K"),
            "surface_temperature": quantity(300.0, "K"),
        },
        "inflow": {
            "type": "VogelIPR.from_test",
            "reservoir_pressure": quantity(1500.0, "psi"),
            "rate": quantity(150.0, "bbl/d"),
            "pressure": quantity(800.0, "psi"),
        },
        "rod_pump": {
            "rods": {
                "sections": [
                    {"length": quantity(480.0, "m"), "diameter": quantity(0.875, "in")},
                    {"length": quantity(720.0, "m"), "diameter": quantity(0.75, "in")},
                ],
                "polished_rod_diameter": quantity(1.25, "in"),
            },
            "tubing": ROD_PUMP["tubing"],
            "pump": {
                "plunger_diameter": quantity(diameter, "in"),
                "dead_space": quantity(0.5, "m"),
            },
            "motion": {
                "type": "PumpingUnit",
                **PUMPING_UNIT,
                "strokes_per_minute": quantity(speed, "1/min"),
            },
        },
        "damping_viscosity": quantity(0.005, "Pa.s"),
        "pressure_below_pump": quantity(30.0, "psi"),
        **PLUNGER_FIT,
    }


@functools.cache
def designed(diameter: float, speed: float) -> dict[str, Any]:
    """The operating point of one design, in oilfield units: computed once."""
    return answered("rod_pump_operating_point", {**design(diameter, speed), "units": FIELD})


FIELD: Final = {"system": "field"}


@pytest.mark.stored_output
def test_the_reservoir_of_the_design_guide_delivers_what_its_page_says() -> None:
    """*Designing a rod-pumped well*, section 1: "at most about 225 bbl/d"."""
    written = answered("inflow", {"inflow": design(2.0, 8.0)["inflow"], "units": FIELD})
    assert written["result"]["max_rate"] == {"value": pytest.approx(225, abs=0.5), "unit": "bbl/d"}
    assert case_of(design(2.0, 8.0)).inflow == VogelIPR.from_test(
        1500 * units.PSI, 150 * units.BBL_PER_DAY, pressure=800 * units.PSI
    )


@pytest.mark.stored_output
@pytest.mark.parametrize(("diameter", "speed"), DESIGNS)
def test_a_design_of_the_guide_produces_what_its_page_prints(diameter: float, speed: float) -> None:
    """*Designing a rod-pumped well*, section 3: the line that the page prints for each design."""
    written = designed(diameter, speed)
    assert written["status"] == "ok"
    result = written["result"]
    assert (result["rate"]["unit"], result["intake_pressure"]["unit"]) == ("bbl/d", "psi")
    rate, intake = result["rate"]["value"], result["intake_pressure"]["value"]
    printed = f"{rate:5.1f} bbl/d, intake {intake:4.0f} psi"
    assert printed == DESIGNS[diameter, speed]
    # "liquid between the pump and the perforations": 30 psi more at the bottom of the well.
    below = result["bottomhole_pressure"]["value"] - result["intake_pressure"]["value"]
    assert below == pytest.approx(30.0)
    assert written["inputs"]["pressure_below_pump"] == {"value": pytest.approx(30.0), "unit": "psi"}


@pytest.mark.stored_output
def test_the_gas_shortens_the_stroke_that_takes_in_fluid_as_the_guide_says() -> None:
    """Section 3: "over 91 % of its stroke in the last design, against 97.9 % in the first"."""
    first, last = designed(1.5, 8.0)["result"]["pump"], designed(2.0, 10.0)["result"]["pump"]
    for pump, part, to in ((last, 0.91, 0.005), (first, 0.979, 0.0005)):
        taking_in = pump["effective_pump_stroke"]["value"] / pump["pump_stroke"]["value"]
        assert taking_in == pytest.approx(part, abs=to)


def checks_of(diameter: float, speed: float) -> dict[str, Any]:
    """The checks of one design at its operating point, with the designation of the guide."""
    point = designed(diameter, speed)["result"]
    asked = {
        **without(design(diameter, speed), "inflow", "pressure_below_pump", *PLUNGER_FIT),
        "intake_pressure": point["intake_pressure"],
        "unit_rating": UNIT_DESIGNATION,
        "service_factor": SERVICE_FACTORS["D"]["salt_water"],
        "units": FIELD,
    }
    return answered("rod_pump_design_checks", asked)


@pytest.mark.stored_output
def test_the_unit_of_the_design_guide_carries_both_speeds() -> None:
    """*Designing a rod-pumped well*, section 4."""
    fast = checks_of(2.0, 10.0)["result"]["pumping_unit"]
    assert fast["torque_loading_percent"] == pytest.approx(76.4, abs=0.05)
    assert fast["speed_loading_percent"] == pytest.approx(55, abs=0.5)
    assert fast["ok"] is True  # "within the ratings"
    slow = checks_of(2.0, 8.0)["result"]["pumping_unit"]
    assert slow["torque_loading_percent"] == pytest.approx(71, abs=0.5)
    assert slow["structure_loading_percent"] == pytest.approx(51.5, abs=0.05)
    assert slow["speed_loading_percent"] == pytest.approx(44, abs=0.5)
    point = designed(2.0, 8.0)["result"]
    assert point["slippage"] == {"value": pytest.approx(1.6, abs=0.05), "unit": "bbl/d"}
    # The page: a peak polished-rod load of about 10,960 lbf.
    assert point["pump"]["peak_polished_rod_load"]["value"] == pytest.approx(10_960, abs=5)
    taking_in = (
        point["pump"]["effective_pump_stroke"]["value"] / point["pump"]["pump_stroke"]["value"]
    )
    assert taking_in == pytest.approx(0.935, abs=0.0005)
    # "the 88.3 in computed above" is the stroke of the unit, in feet here.
    assert point["pump"]["stroke_length"]["value"] * 12.0 == pytest.approx(88.3, abs=0.05)


@pytest.mark.stored_output
def test_the_rods_of_the_design_guide_carry_the_design() -> None:
    """*Designing a rod-pumped well*, section 5: Grade D rods in salt water."""
    rods = checks_of(2.0, 8.0)["result"]["rod_string"]
    assert rods["loading_percent"] == [pytest.approx(61, abs=0.5), pytest.approx(57, abs=0.5)]
    assert rods["in_compression"] == [False, False]
    assert rods["tensile_strength"] == {"value": pytest.approx(115_000.0), "unit": "psi"}
    assert rods["ok"] is True


#: *Simulating a rod pump*: its well, with the pump at 1,300 m and the average motion of
#: a conventional unit.
AT_1300_M: Final[dict[str, Any]] = {
    "fluid": {"api": 30.0, "gas_sg": 0.7, "gor": quantity(20.0, "m3/m3"), "water_cut": 0.4},
    "well": {
        "pipe": {
            "type": "Pipe.vertical_well",
            "depth": quantity(1300.0, "m"),
            "diameter": quantity(2.441, "in"),
        },
        "wellhead_pressure": quantity(1.0, "MPa"),
        "bottomhole_temperature": quantity(340.0, "K"),
        "surface_temperature": quantity(300.0, "K"),
    },
    "rod_pump": {
        "rods": {
            "sections": [
                {"length": quantity(600.0, "m"), "diameter": quantity(0.875, "in")},
                {"length": quantity(700.0, "m"), "diameter": quantity(0.75, "in")},
            ],
            "polished_rod_diameter": quantity(1.25, "in"),
        },
        "tubing": ROD_PUMP["tubing"],
        "pump": {"plunger_diameter": quantity(1.75, "in"), "dead_space": quantity(0.5, "m")},
        "motion": {
            "type": "SurfaceMotion",
            "stroke_length": quantity(2.5, "m"),
            "strokes_per_minute": quantity(8.0, "1/min"),
        },
    },
    "intake_pressure": quantity(1.5, "MPa"),
    "damping_viscosity": quantity(0.01, "Pa.s"),
}


@pytest.mark.stored_output
def test_the_simulation_of_its_guide_gives_the_numbers_of_its_page() -> None:
    """*Simulating a rod pump*, "The simulation"."""
    written = answered("rod_pump_simulate", {**AT_1300_M, "units": {"liquid_rate": "m3/d"}})
    assert written["command"] == "simulate"
    assert written["status"] == "ok"
    result = written["result"]
    assert result["liquid_rate"] == {"value": pytest.approx(21.8, abs=0.05), "unit": "m3/d"}
    assert result["pump_stroke"]["value"] == pytest.approx(2.3, abs=0.05)
    assert result["effective_pump_stroke"]["value"] == pytest.approx(2.1, abs=0.05)
    assert result["min_valve_spacing"]["value"] == pytest.approx(0.38, abs=0.005)
    # "the plunger travels below that position, here by 11.9 cm"
    assert 0.5 - result["min_valve_spacing"]["value"] == pytest.approx(0.119, abs=0.0005)
    # The page: 7.5 s in steps of 5 ms are about 1,500 time steps in a cycle.
    assert result["points_per_cycle"] == 1500
    assert "cards" not in result


@pytest.mark.stored_output
def test_the_pump_that_tags_in_the_guide_says_what_it_lacks() -> None:
    """*Simulating a rod pump*: with 5 cm of dead space the plunger reaches the standing valve."""
    pump = {**AT_1300_M["rod_pump"]["pump"], "dead_space": quantity(0.05, "m")}
    asked = {
        **AT_1300_M,
        "rod_pump": {**AT_1300_M["rod_pump"], "pump": pump},
        "units": {"liquid_rate": "m3/d"},
    }
    written = answered("rod_pump_simulate", asked)
    assert written["status"] == "pump_tagging"
    assert written["message"] == MEANINGS["pump_tagging"]
    assert [each["category"] for each in written["warnings"]] == ["SimulationWarning"]
    result = written["result"]
    assert result["min_valve_spacing"]["value"] == pytest.approx(-0.042, abs=0.0005)
    assert result["respaced_liquid_rate"]["value"] == pytest.approx(24.2, abs=0.05)
    # The page: the rate has no value.
    for name in ("liquid_rate", "pump_stroke", "effective_pump_stroke", "pump_displacement"):
        assert result[name]["value"] is None, name


@pytest.mark.stored_output
def test_the_checks_of_the_simulation_guide_are_those_of_its_page() -> None:
    """*Simulating a rod pump*, "Design checks": the run with the pumping unit."""
    asked = {
        **AT_1300_M,
        "rod_pump": {**AT_1300_M["rod_pump"], "motion": {"type": "PumpingUnit", **PUMPING_UNIT}},
        "unit_rating": UNIT_DESIGNATION,
        "service_factor": 0.9,
    }
    written = answered("rod_pump_design_checks", asked)
    rods = written["result"]["rod_string"]
    assert rods["loading_percent"] == [pytest.approx(68.3, abs=0.05), pytest.approx(63.4, abs=0.05)]
    assert rods["in_compression"] == [False, False]
    assert rods["ok"] is True
    unit = written["result"]["pumping_unit"]
    assert unit["structure_loading_percent"] == pytest.approx(57.0, abs=0.05)
    assert unit["critical_speed"] == {"value": pytest.approx(18.2, abs=0.05), "unit": "1/min"}


def test_the_unit_of_the_documentation_moves_as_its_class_says() -> None:
    """The example of :class:`~rodlift.rodpump.PumpingUnit`: a quarter of a turn from the bottom."""
    asked = {"pumping_unit": PUMPING_UNIT, "cycle_points": 5}
    written = answered("pumping_unit_kinematics", asked)
    assert written["command"] == "unit"
    assert written["status"] == "ok"
    assert (written["inputs"], written["methods"], written["warnings"]) == ({}, {}, [])
    result = written["result"]
    assert round(result["stroke_length"]["value"], 2) == 2.24
    assert round(result["stroke_length"]["value"] / IN, 1) == 88.3
    assert result["period"] == {"value": 7.5, "unit": "s"}
    cycle = result["cycle"]
    quarters = [0.5 * math.pi * turn for turn in range(5)]
    assert cycle["crank_angle"]["value"] == pytest.approx(quarters)
    assert round(cycle["position"]["value"][1], 2) == 1.32
    assert round(cycle["torque_factor"]["value"][1], 2) == 1.04
    assert round(cycle["velocity"]["value"][1], 2) == 0.87
    # The turn begins and ends at the bottom of the stroke.
    assert cycle["position"]["value"][0] == pytest.approx(0.0, abs=1e-12)
    assert cycle["position"]["value"][-1] == pytest.approx(0.0, abs=1e-9)


# --------------------------------------------------------------------------- #
# Each tool against the direct call of the library, to the last digit
# --------------------------------------------------------------------------- #
#: The fields of a simulation that are one quantity of an answer, each with its kind.
OF_A_PUMP: Final = {
    "stroke_length": "length",
    "strokes_per_minute": "pumping_speed",
    "pump_stroke": "length",
    "effective_pump_stroke": "length",
    "pump_displacement": "liquid_rate",
    "liquid_rate": "liquid_rate",
    "discharge_pressure": "pressure",
    "min_valve_spacing": "length",
    "respaced_pump_stroke": "length",
    "respaced_effective_pump_stroke": "length",
    "respaced_liquid_rate": "liquid_rate",
    "fillage": "fraction",
    "liquid_fraction": "fraction",
}
CARDS: Final = {
    "surface_position": "length",
    "surface_load": "force",
    "pump_position": "length",
    "pump_load": "force",
}


def si(number: float, kind: str) -> Any:
    """A number of the library as an answer in SI writes it: with the unit of its kind.

    A fraction is its number alone.
    """
    value = None if math.isnan(number) else float(number)
    unit = units.UNITS_BY_KIND[kind][0]
    return value if unit == "1" else {"value": value, "unit": unit}


def the_pump(found: RodPumpResult, card_points: int | None = None) -> dict[str, Any]:
    """What an answer has of one simulation of the library, in SI."""
    summary: dict[str, Any] = {
        "peak_polished_rod_load": si(float(np.max(found.surface_load)), "force"),
        "minimum_polished_rod_load": si(float(np.min(found.surface_load)), "force"),
    }
    for name, kind in OF_A_PUMP.items():
        summary[name] = si(getattr(found, name), kind)
    summary["points_per_cycle"] = len(found.surface_load)
    if card_points is not None:
        chosen = _some(card_points, len(found.surface_load))
        summary["cards"] = {
            name: {
                "value": getattr(found, name)[chosen].tolist(),
                "unit": units.UNITS_BY_KIND[kind][0],
            }
            for name, kind in CARDS.items()
        }
    return summary


def test_the_kinds_of_a_simulation_of_these_tests_are_those_of_the_library() -> None:
    kinds = {each.name: kind_of(each) for each in dataclasses.fields(RodPumpResult)}
    for name, kind in {**OF_A_PUMP, **CARDS}.items():
        assert kinds[name] == kind, name
    # What an answer leaves out of a simulation: the envelopes along the string, the
    # angle and the time of the points of the cards, and the objects that were simulated.
    assert set(kinds) - set(OF_A_PUMP) - set(CARDS) == {
        "depth", "min_load", "max_load", "min_stress", "max_stress", "min_effective_load",
        "status", "crank_angle", "time", "motion", "rods",
    }  # fmt: skip


def test_an_operating_point_is_what_the_library_gives_to_the_last_digit() -> None:
    found = the_point()
    written = the_pumped_well()
    assert written["status"] == found.status == "ok"
    assert written["inputs"] == {
        "damping_viscosity": {"value": 0.005, "unit": "Pa.s"},
        "plunger_clearance": {"value": 0.004 * IN, "unit": "m"},
        "plunger_length": {"value": 48 * IN, "unit": "m"},
    }
    assert written["result"] == {
        "relationship": "CompositeIPR",
        "rate": si(found.rate, "liquid_rate"),
        "intake_pressure": si(found.intake_pressure, "pressure"),
        "bottomhole_pressure": si(found.bottomhole_pressure, "pressure"),
        "slippage": si(found.slippage, "liquid_rate"),
        "last_intake_pressure": si(found.last_intake_pressure, "pressure"),
        "fillage": 1.0,
        "liquid_fraction": found.liquid_fraction,
        "pump": {"status": "ok", **the_pump(found.pump)},
    }
    assert found.fillage == found.pump.fillage == 1.0  # the pump fills with the fluid
    assert 0.0 < found.liquid_fraction == found.pump.liquid_fraction < 1.0
    assert found.slippage > 0.0
    kinds = ["inflow_relationship", "pressure_gradient", "plunger_slippage"]
    assert list(written["methods"])[:3] == kinds
    assert written["methods"]["inflow_relationship"] == written["result"]["relationship"]


def test_a_simulation_is_what_the_library_gives_and_what_the_operating_point_has() -> None:
    """At the intake pressure of the point, the simulation is the ``pump`` of the point."""
    case = case_of(PUMPED)
    intake = the_point().intake_pressure
    found = simulate(
        case.need("rod_pump"),
        intake_pressure=intake,
        **conditions_of(case),
        damping_viscosity=0.005,
    )
    written = answered("rod_pump_simulate", at_the_point(card_points=7))
    assert written["status"] == "ok"
    assert written["inputs"] == {
        "intake_pressure": {"value": intake, "unit": "Pa"},
        "damping_viscosity": {"value": 0.005, "unit": "Pa.s"},
    }
    assert written["result"] == the_pump(found, card_points=7)
    of_the_point = dict(the_pumped_well()["result"]["pump"])
    assert of_the_point.pop("status") == "ok"
    assert without(written["result"], "cards") == of_the_point
    assert "plunger_slippage" not in written["methods"]
    assert written["methods"]["pressure_gradient"] == "aziz_govier_fogarasi"


def test_a_discharge_pressure_that_is_given_is_used_and_no_tubing_is_traversed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = case_of(PUMPED)
    given_ = simulate(
        case.need("rod_pump"),
        intake_pressure=4.0e6,
        **conditions_of(case),
        damping_viscosity=0.005,
        discharge_pressure=12.5e6,
    )
    asked = {
        **SIMULATED,
        "intake_pressure": quantity(4.0, "MPa"),
        "discharge_pressure": quantity(12.5, "MPa"),
    }
    traverses: list[object] = []
    traverse = rodlift.rodpump.simulate.__globals__["pressure_traverse"]

    def counted(*args: Any, **kwargs: Any) -> Any:
        traverses.append(args)
        return traverse(*args, **kwargs)

    monkeypatch.setitem(rodlift.rodpump.simulate.__globals__, "pressure_traverse", counted)
    written = answered("rod_pump_simulate", asked)
    assert traverses == []
    assert written["result"] == the_pump(given_)
    assert written["result"]["discharge_pressure"] == {"value": 12.5e6, "unit": "Pa"}
    assert written["inputs"]["discharge_pressure"] == {"value": 12.5e6, "unit": "Pa"}
    # The correlation of the tubing was not used, and the answer does not name one.
    assert "pressure_gradient" not in written["methods"]
    answered("rod_pump_simulate", without(asked, "discharge_pressure"))
    assert len(traverses) == 1


def test_every_choice_of_a_simulation_is_passed_on_to_the_library() -> None:
    """The options of the case, with values that are not their defaults."""
    options = {
        "points_per_cycle": 400,
        "cycles": 3,
        "damping_factor": 0.1,
        "water_compressibility": quantity(5.0e-10, "1/Pa"),
        "tubing_correlation": "beggs_brill",
        "tubing_roughness": quantity(0.1, "mm"),
    }
    asked = {**SIMULATED, "options": options, "intake_pressure": quantity(4.0, "MPa")}
    case = case_of(asked)
    assert case.options == SimulationOptions(
        points_per_cycle=400,
        cycles=3,
        damping_factor=0.1,
        water_compressibility=5.0e-10,
        tubing_correlation="beggs_brill",
        tubing_roughness=1.0e-4,
    )
    with collect() as said:
        found = simulate(
            case.need("rod_pump"),
            intake_pressure=4.0e6,
            **conditions_of(case),
            damping_viscosity=0.005,
            options=case.options,
        )
    written = answered("rod_pump_simulate", asked)
    assert written["result"] == the_pump(found)
    assert written["result"]["points_per_cycle"] == 400
    assert written["methods"]["pressure_gradient"] == "beggs_brill"
    assert [each["message"] for each in written["warnings"]] == [
        each.message for each in distinct(said)
    ]
    default = answered("rod_pump_simulate", without(asked, "options"))
    assert default["result"] != written["result"]


def test_every_choice_of_an_operating_point_is_passed_on_to_the_library() -> None:
    asked = {
        **SHALLOW_PUMPED,
        "options": {"points_per_cycle": 200, "tubing_correlation": "beggs_brill"},
        "damping_viscosity": quantity(2.0, "cP"),
        "pressure_below_pump": quantity(5.0, "psi"),
        "minimum_intake_pressure": quantity(2.0, "bar"),
        "plunger_clearance": quantity(0.004, "in"),
        "plunger_length": quantity(48.0, "in"),
        "slippage_method": "patterson_2000",
        "slippage_viscosity": quantity(1.0, "cP"),
        "card_points": 4,
    }
    case = case_of(asked)
    found = rodlift.nodal.rod_pump_operating_point(
        case.need("inflow"),
        case.need("rod_pump"),
        **conditions_of(case),
        damping_viscosity=float(units.to_si(2.0, "cP", kind="viscosity")),
        pressure_below_pump=float(units.to_si(5.0, "psi", kind="pressure_difference")),
        minimum_intake_pressure=2.0e5,
        plunger_clearance=float(units.to_si(0.004, "in", kind="length")),
        plunger_length=float(units.to_si(48.0, "in", kind="length")),
        slippage_method="patterson_2000",
        slippage_viscosity=float(units.to_si(1.0, "cP", kind="viscosity")),
        options=case.options,
    )
    written = answered("rod_pump_operating_point", asked)
    assert written["status"] == found.status == "ok"
    result = written["result"]
    assert result["rate"] == si(found.rate, "liquid_rate")
    assert result["slippage"] == si(found.slippage, "liquid_rate")
    assert result["bottomhole_pressure"]["value"] - result["intake_pressure"][
        "value"
    ] == pytest.approx(5.0 * units.PSI)
    assert result["pump"] == {"status": "ok", **the_pump(found.pump, card_points=4)}
    assert written["methods"]["pressure_gradient"] == "beggs_brill"
    assert written["methods"]["plunger_slippage"] == "patterson_2000"
    assert list(written["inputs"]) == [
        "damping_viscosity", "pressure_below_pump", "minimum_intake_pressure",
        "plunger_clearance", "plunger_length", "slippage_viscosity",
    ]  # fmt: skip
    # Each choice changes the point: without it, another rate.
    for name in ("pressure_below_pump", "slippage_method", "slippage_viscosity", "options"):
        other = answered("rod_pump_operating_point", without(asked, name))
        assert other["result"]["rate"] != result["rate"], name


def test_without_the_fit_of_the_plunger_nothing_slips_and_no_method_is_named() -> None:
    written = answered("rod_pump_operating_point", without(THE_POINT, *PLUNGER_FIT))
    case = case_of(PUMPED)
    found = rodlift.nodal.rod_pump_operating_point(
        case.need("inflow"),
        case.need("rod_pump"),
        **conditions_of(case),
        damping_viscosity=0.005,
    )
    assert written["result"]["rate"] == si(found.rate, "liquid_rate")
    assert written["result"]["slippage"] == {"value": 0.0, "unit": "m3/s"}
    assert "plunger_slippage" not in written["methods"]
    assert written["result"]["rate"]["value"] > the_pumped_well()["result"]["rate"]["value"]


def the_simulation(arguments: dict[str, Any]) -> RodPumpResult:
    """The simulation that the arguments of a tool describe, by the library."""
    case = case_of(arguments)
    discharge = arguments.get("discharge_pressure")
    return simulate(
        case.need("rod_pump"),
        intake_pressure=float(units.to_si(**arguments["intake_pressure"], kind="pressure")),
        **conditions_of(case),
        damping_viscosity=float(units.to_si(**arguments["damping_viscosity"], kind="viscosity")),
        discharge_pressure=(
            None if discharge is None else float(units.to_si(**discharge, kind="pressure"))
        ),
        fillage=in_si(arguments.get("fillage", 1.0), "fraction"),
        options=case.options,
    )


def counterbalance_of(given_: dict[str, Any]) -> Any:
    """The counterbalance that an argument describes, as the library reads it."""
    classes = (CrankCounterbalance, AirCounterbalance)
    return read(classes, given_, "counterbalance", units_required=True)


def columns(found: Any, kinds: dict[str, str | None]) -> dict[str, Any]:
    """Fields of a result of the library as the columns of an answer in SI."""
    written: dict[str, Any] = {}
    for name, kind in kinds.items():
        column = [
            None if math.isnan(each) else each
            for each in np.asarray(getattr(found, name), dtype=float).tolist()
        ]
        written[name] = (
            column if kind is None else {"value": column, "unit": units.UNITS_BY_KIND[kind][0]}
        )
    return written


OF_THE_RODS: Final[dict[str, str | None]] = {
    "top_depth": "length",
    "max_stress": "stress",
    "min_stress": "stress",
    "allowable_stress": "stress",
    "loading_percent": None,
    "actual_service_factor": None,
}


def the_rod_string(loading: Any, **used: float) -> dict[str, Any]:
    """What an answer has of the check of a rod string of the library, in SI."""
    return {
        "tensile_strength": si(
            used.get("tensile_strength", ROD_GRADE_TENSILE_STRENGTH["D"]), "stress"
        ),
        "service_factor": used.get("service_factor", 1.0),
        "derating": used.get("derating", 1.0),
        **columns(loading, OF_THE_RODS),
        "in_compression": [bool(each) for each in loading.in_compression],
        "ok": loading.ok,
    }


def the_unit(rating: UnitRating, check_: Any) -> dict[str, Any]:
    """What an answer has of the check of a unit against its ratings, in SI."""

    def number(value: float) -> float | None:
        return None if math.isnan(value) else value

    return {
        "torque_rating": si(rating.torque_rating, "torque"),
        "structure_capacity": si(rating.structure_capacity, "force"),
        "max_stroke": si(rating.max_stroke, "length"),
        "torque_loading_percent": number(check_.torque_loading_percent),
        "structure_loading_percent": number(check_.structure_loading_percent),
        "stroke_loading_percent": number(check_.stroke_loading_percent),
        "critical_speed": si(check_.critical_speed, "pumping_speed"),
        "rating_speed": si(check_.rating_speed, "pumping_speed"),
        "speed_loading_percent": number(check_.speed_loading_percent),
        "ok": check_.ok,
    }


def test_the_checks_are_those_of_the_library_with_the_optimum_counterbalance() -> None:
    """The four functions of the library that *Getting started* calls, one after the other."""
    asked = at_the_point(unit_rating=UNIT_DESIGNATION, service_factor=0.9, torque_points=6)
    found = the_simulation(asked)
    unit = found.motion
    assert isinstance(unit, PumpingUnit)
    moment = optimum_counterbalance(found, unit)
    torque = torque_analysis(found, unit, CrankCounterbalance(max_moment=moment))
    rating = parse_unit_designation(UNIT_DESIGNATION)
    written = answered("rod_pump_design_checks", asked)
    assert written["status"] == "ok"
    chosen = _some(6, len(torque.theta))
    assert written["result"] == {
        "peak_polished_rod_load": si(found.peak_polished_rod_load, "force"),
        "minimum_polished_rod_load": si(found.minimum_polished_rod_load, "force"),
        "stroke_length": si(found.stroke_length, "length"),
        "strokes_per_minute": si(found.strokes_per_minute, "pumping_speed"),
        "rod_string": the_rod_string(
            rod_string_loading(found, service_factor=0.9), service_factor=0.9
        ),
        "torque": {
            "counterbalance": "optimum",
            "max_moment": si(moment, "torque"),
            "peak": si(torque.peak, "torque"),
            "minimum": si(torque.minimum, "torque"),
            "cyclic_load_factor": torque.cyclic_load_factor,
            "cycle": {
                "crank_angle": {"value": torque.theta[chosen].tolist(), "unit": "rad"},
                "rod": {"value": torque.rod[chosen].tolist(), "unit": "N.m"},
                "counterbalance": {"value": torque.counterbalance[chosen].tolist(), "unit": "N.m"},
                "net": {"value": torque.net[chosen].tolist(), "unit": "N.m"},
            },
        },
        "pumping_unit": the_unit(rating, check_pumping_unit(rating, found, torque)),
    }
    assert written["inputs"] == {
        "intake_pressure": si(the_point().intake_pressure, "pressure"),
        "damping_viscosity": {"value": 0.005, "unit": "Pa.s"},
        "service_factor": 0.9,
    }
    # The optimum makes the peak of the upstroke and that of the downstroke equal.
    theta, net = torque.theta, torque.net
    upstroke = theta <= unit.upstroke_angle
    assert np.max(net[upstroke]) == pytest.approx(np.max(net[~upstroke]), rel=1e-6)
    # The cycle of the answer ends where the crank is back at the bottom of the stroke.
    assert written["result"]["torque"]["cycle"]["crank_angle"]["value"][-1] == 2.0 * math.pi


def test_the_checks_take_the_counterbalance_and_the_numbers_that_are_given() -> None:
    balance = {
        "type": "CrankCounterbalance",
        "max_moment": quantity(400_000.0, "in.lbf"),
        "phase": quantity(2.0, "deg"),
    }
    rating = {
        "torque_rating": quantity(228_000.0, "in.lbf"),
        "structure_capacity": quantity(21_300.0, "lbf"),
        "max_stroke": quantity(86.0, "in"),
    }
    asked = at_the_point(
        unit_rating=rating,
        counterbalance=balance,
        structural_unbalance=quantity(450.0, "lbf"),
        tensile_strength=quantity(90_000.0, "psi"),
        service_factor=0.65,
        goodman_method="high_strength",
        derating=0.9,
    )
    found = the_simulation(asked)
    unit = found.motion
    assert isinstance(unit, PumpingUnit)
    given_ = CrankCounterbalance(max_moment=400_000.0 * units.IN_LBF, phase=math.radians(2.0))
    assert counterbalance_of(balance) == given_
    torque = torque_analysis(found, unit, given_, structural_unbalance=450.0 * units.LBF)
    ratings = read((UnitRating,), rating, "unit_rating", units_required=True)
    assert ratings == UnitRating(
        torque_rating=228_000.0 * units.IN_LBF,
        structure_capacity=21_300.0 * units.LBF,
        max_stroke=86.0 * IN,
    )
    strength = float(units.to_si(90_000.0, "psi", kind="stress"))
    loading = rod_string_loading(
        found, tensile_strength=strength, service_factor=0.65, method="high_strength", derating=0.9
    )
    written = answered("rod_pump_design_checks", asked)
    result = written["result"]
    assert result["rod_string"] == the_rod_string(
        loading, tensile_strength=strength, service_factor=0.65, derating=0.9
    )
    assert result["torque"] == {
        "counterbalance": "given",
        "max_moment": si(given_.max_moment, "torque"),
        "peak": si(torque.peak, "torque"),
        "minimum": si(torque.minimum, "torque"),
        "cyclic_load_factor": torque.cyclic_load_factor,
    }
    # The ratings have no geometry letter: the critical speed is that of the unit of the case.
    assert result["pumping_unit"] == the_unit(
        ratings, check_pumping_unit(ratings, found, torque, geometry="class_i")
    )
    assert result["pumping_unit"]["critical_speed"]["value"] is not None
    assert written["methods"]["allowable_rod_stress"] == "high_strength"
    assert written["inputs"] == {
        "intake_pressure": si(the_point().intake_pressure, "pressure"),
        "damping_viscosity": {"value": 0.005, "unit": "Pa.s"},
        "structural_unbalance": si(450.0 * units.LBF, "force"),
        "tensile_strength": si(strength, "stress"),
        "service_factor": 0.65,
        "derating": 0.9,
    }
    # Each of them changes the checks.
    plain = answered("rod_pump_design_checks", at_the_point(unit_rating=rating))["result"]
    assert plain["rod_string"]["loading_percent"] != result["rod_string"]["loading_percent"]
    assert plain["torque"]["peak"] != result["torque"]["peak"]


def test_the_optimum_counterweights_are_those_of_a_unit_with_its_structural_unbalance() -> None:
    unbalance = 450.0 * units.LBF
    asked = at_the_point(structural_unbalance=quantity(450.0, "lbf"))
    found = the_simulation(asked)
    unit = found.motion
    assert isinstance(unit, PumpingUnit)
    moment = optimum_counterbalance(found, unit, structural_unbalance=unbalance)
    assert moment != optimum_counterbalance(found, unit)
    balanced = CrankCounterbalance(max_moment=moment)
    torque = torque_analysis(found, unit, balanced, structural_unbalance=unbalance)
    written = answered("rod_pump_design_checks", asked)
    assert written["result"]["torque"] == {
        "counterbalance": "optimum",
        "max_moment": si(moment, "torque"),
        "peak": si(torque.peak, "torque"),
        "minimum": si(torque.minimum, "torque"),
        "cyclic_load_factor": torque.cyclic_load_factor,
    }
    assert written["inputs"]["structural_unbalance"] == si(unbalance, "force")


def test_a_unit_that_is_too_small_for_the_cycle_does_not_pass() -> None:
    """A gear reducer and a structure of a quarter of the ratings that the design needs."""
    small = {
        "torque_rating": quantity(57_000.0, "in.lbf"),
        "structure_capacity": quantity(5_300.0, "lbf"),
        "max_stroke": quantity(86.0, "in"),
    }
    asked = at_the_point(unit_rating=small)
    found = the_simulation(asked)
    unit = found.motion
    assert isinstance(unit, PumpingUnit)
    balanced = CrankCounterbalance(max_moment=optimum_counterbalance(found, unit))
    torque = torque_analysis(found, unit, balanced)
    ratings = read((UnitRating,), small, "unit_rating", units_required=True)
    check_ = check_pumping_unit(ratings, found, torque, geometry="class_i")
    assert not check_.ok
    written = answered("rod_pump_design_checks", asked)
    assert written["status"] == "ok"  # the status is of the simulation, not of the checks
    checked = written["result"]["pumping_unit"]
    assert checked == the_unit(ratings, check_)
    assert checked["ok"] is False
    assert checked["torque_loading_percent"] > 100.0
    assert checked["structure_loading_percent"] > 100.0
    # The stroke is within the 5 % that the library allows of a nominal stroke.
    assert checked["stroke_loading_percent"] == pytest.approx(102.7, abs=0.05)
    # The rods are another check, and pass.
    assert written["result"]["rod_string"]["ok"] is True
    # With the ratings of the designation of *Getting started* the unit passes.
    enough = answered("rod_pump_design_checks", at_the_point(unit_rating=UNIT_DESIGNATION))
    assert enough["result"]["pumping_unit"]["ok"] is True


def test_the_phase_of_the_optimum_counterweights_is_that_of_a_class_iii_unit() -> None:
    a, c, p, r, k, i = DIMENSIONS["class_iii"]
    front_mounted = {
        "type": "PumpingUnit",
        "geometry": "class_iii",
        **{
            name: quantity(each, "in")
            for name, each in zip("acprki", (a, c, p, r, k, i), strict=True)
        },
        "strokes_per_minute": quantity(8.0, "1/min"),
    }
    asked = {
        **SIMULATED,
        "rod_pump": {**ROD_PUMP, "motion": front_mounted},
        "options": COARSE,
        "intake_pressure": quantity(4.0, "MPa"),
        "counterbalance_phase": quantity(24.0, "deg"),
        "unit_rating": "M-456D-305-144",
    }
    found = the_simulation(asked)
    unit = found.motion
    assert isinstance(unit, PumpingUnit)
    phase = float(units.to_si(24.0, "deg", kind="angle"))
    moment = optimum_counterbalance(found, unit, phase=phase)
    torque = torque_analysis(found, unit, CrankCounterbalance(max_moment=moment, phase=phase))
    written = answered("rod_pump_design_checks", asked)
    assert written["result"]["torque"] == {
        "counterbalance": "optimum",
        "max_moment": si(moment, "torque"),
        "peak": si(torque.peak, "torque"),
        "minimum": si(torque.minimum, "torque"),
        "cyclic_load_factor": torque.cyclic_load_factor,
    }
    assert written["inputs"]["counterbalance_phase"] == {"value": phase, "unit": "rad"}
    rating = parse_unit_designation("M-456D-305-144")
    assert written["result"]["pumping_unit"] == the_unit(
        rating, check_pumping_unit(rating, found, torque)
    )
    without_phase = answered("rod_pump_design_checks", without(asked, "counterbalance_phase"))
    assert (
        without_phase["result"]["torque"]["max_moment"] != written["result"]["torque"]["max_moment"]
    )


#: An air-balanced unit, by the dimensions of one, and the cylinder that balances it.
AIR_BALANCED: Final[dict[str, Any]] = {
    "type": "PumpingUnit",
    "geometry": "air_balanced",
    **{
        name: quantity(each, "in")
        for name, each in zip("acprki", DIMENSIONS["air_balanced"], strict=True)
    },
    "strokes_per_minute": quantity(8.0, "1/min"),
}
AIR_CYLINDER: Final[dict[str, Any]] = {
    "type": "AirCounterbalance",
    "area_factor": quantity(0.03, "m2"),
    "unbalance_pressure": quantity(2.0, "bar"),
    "bottom_pressure": quantity(20.0, "bar"),
    "top_pressure": quantity(15.0, "bar"),
}


def test_an_air_balanced_unit_has_its_torque_with_its_cylinder_and_none_without() -> None:
    asked = {
        **SIMULATED,
        "rod_pump": {**ROD_PUMP, "motion": AIR_BALANCED},
        "options": COARSE,
        "intake_pressure": quantity(4.0, "MPa"),
        "unit_rating": "A-456D-305-144",
    }
    found = the_simulation(asked)
    unit = found.motion
    assert isinstance(unit, PumpingUnit)
    rating = parse_unit_designation("A-456D-305-144")
    without_torque = answered("rod_pump_design_checks", asked)
    assert "torque" not in without_torque["result"]
    assert without_torque["result"]["pumping_unit"] == the_unit(
        rating, check_pumping_unit(rating, found)
    )
    assert without_torque["result"]["pumping_unit"]["torque_loading_percent"] is None
    cylinder = counterbalance_of(AIR_CYLINDER)
    assert isinstance(cylinder, AirCounterbalance)
    torque = torque_analysis(found, unit, cylinder)
    written = answered("rod_pump_design_checks", {**asked, "counterbalance": AIR_CYLINDER})
    assert written["result"]["torque"] == {
        "counterbalance": "given",
        "max_moment": {"value": None, "unit": "N.m"},  # an air cylinder has no moment
        "peak": si(torque.peak, "torque"),
        "minimum": si(torque.minimum, "torque"),
        "cyclic_load_factor": None
        if math.isnan(torque.cyclic_load_factor)
        else torque.cyclic_load_factor,
    }
    assert written["result"]["pumping_unit"] == the_unit(
        rating, check_pumping_unit(rating, found, torque)
    )


def test_a_motion_without_a_unit_has_the_checks_that_need_no_linkage() -> None:
    """The rods, and the ratings of a unit without its torque: by its letter, the critical speed."""
    harmonic = {
        "type": "SurfaceMotion.harmonic",
        "stroke_length": quantity(86.0, "in"),
        "strokes_per_minute": quantity(8.0, "1/min"),
    }
    asked = {
        **SIMULATED,
        "rod_pump": {**ROD_PUMP, "motion": harmonic},
        "options": COARSE,
        "intake_pressure": quantity(4.0, "MPa"),
    }
    found = the_simulation(asked)
    assert isinstance(found.motion, SurfaceMotion)
    written = answered("rod_pump_design_checks", asked)
    assert list(written["result"]) == [
        "peak_polished_rod_load", "minimum_polished_rod_load", "stroke_length",
        "strokes_per_minute", "rod_string",
    ]  # fmt: skip
    assert written["result"]["rod_string"] == the_rod_string(rod_string_loading(found))
    for designation, has_a_speed in (
        ("C-228D-213-86", True),
        ("228-213-86", False),
        ("RM-228D-213-86", False),
    ):
        rating = parse_unit_designation(designation)
        rated = answered("rod_pump_design_checks", {**asked, "unit_rating": designation})
        unit = rated["result"]["pumping_unit"]
        assert unit == the_unit(rating, check_pumping_unit(rating, found))
        assert unit["torque_loading_percent"] is None
        assert (unit["critical_speed"]["value"] is not None) == has_a_speed, designation
        assert unit["speed_loading_percent"] is not None  # the rating speed alone, without it
        assert "torque" not in rated["result"]


def test_a_designation_without_a_letter_takes_the_geometry_of_the_unit_of_the_case() -> None:
    """With a letter the library compares it with the unit; without one, the tool names the unit."""
    lettered = answered("rod_pump_design_checks", at_the_point(unit_rating="C-228D-213-86"))
    bare = answered("rod_pump_design_checks", at_the_point(unit_rating="228D-213-86"))
    assert bare["result"]["pumping_unit"] == lettered["result"]["pumping_unit"]
    assert bare["result"]["pumping_unit"]["critical_speed"]["value"] is not None
    # A phased crank on the linkage of Class I: the library has no critical speed for it.
    phased = answered("rod_pump_design_checks", at_the_point(unit_rating="RM-228D-213-86"))
    assert phased["result"]["pumping_unit"]["critical_speed"] == {"value": None, "unit": "1/min"}
    for letter, geometry in (("M", "class_iii"), ("A", "air_balanced")):
        assert refusal(
            "rod_pump_design_checks", at_the_point(unit_rating=f"{letter}-228D-213-86")
        ) == (
            f"the geometry letter {letter!r} of the designation names the geometry {geometry!r}, "
            "but the card was simulated with a unit of geometry 'class_i': the critical speed "
            "and the loads of one unit say nothing of the other"
        )


@pytest.mark.parametrize("method", ["finite_difference", "fourier"])
def test_a_diagnosis_is_what_the_library_gives_to_the_last_digit(method: str) -> None:
    simulated = the_point().pump
    every_third = slice(None, None, 3)  # 500 points, equally spaced in time
    position = simulated.surface_position[every_third]
    load = simulated.surface_load[every_third]
    asked = {
        "rods": RODS,
        "card": {
            "position": quantity(position.tolist(), "m"),
            "load": quantity(load.tolist(), "N"),
            "strokes_per_minute": quantity(8.0, "1/min"),
        },
        "discharge_pressure": quantity(float(simulated.discharge_pressure), "Pa"),
        "wellhead_pressure": quantity(0.5e6, "Pa"),
        "damping_coefficient": quantity(0.3, "1/s"),
        "method": method,
        "card_points": 9,
    }
    found = diagnose(
        simulated.rods,
        position,
        load,
        strokes_per_minute=8.0,
        discharge_pressure=simulated.discharge_pressure,
        wellhead_pressure=0.5e6,
        damping_coefficient=0.3,
        method=method,  # type: ignore[arg-type]
    )
    written = answered("rod_pump_diagnose", asked)
    chosen = _some(9, 500)
    expected = {
        "plunger_travel": si(found.plunger_travel, "length"),
        "pump_stroke": si(found.plunger_travel, "length"),  # its former name (#511)
        "peak_pump_load": si(float(np.max(found.pump_load)), "force"),
        "minimum_pump_load": si(float(np.min(found.pump_load)), "force"),
        "damping_coefficient": {"value": 0.3, "unit": "1/s"},
        "polished_rod_power": si(found.polished_rod_power, "power"),
        "pump_power": si(found.pump_power, "power"),
        "points": 500,
        "card": {
            "pump_position": {"value": found.pump_position[chosen].tolist(), "unit": "m"},
            "pump_load": {"value": found.pump_load[chosen].tolist(), "unit": "N"},
        },
    }
    assert written["result"] == expected
    assert written["methods"] == {"pump_card": method}
    assert written["inputs"] == {
        "discharge_pressure": si(simulated.discharge_pressure, "pressure"),
        "wellhead_pressure": {"value": 0.5e6, "unit": "Pa"},
        "damping_coefficient": {"value": 0.3, "unit": "1/s"},
    }
    # The pump lifts less power than the polished rod gives: the rest is the damping.
    assert 0.0 < found.pump_power < found.polished_rod_power


def test_the_damping_and_the_wellhead_pressure_of_a_diagnosis_are_those_given() -> None:
    base = {"rods": RODS, "card": A_CARD, "discharge_pressure": quantity(11.77, "MPa")}
    card = read((SurfaceCard,), A_CARD, "card", units_required=True)
    rods = read((RodString,), RODS, "rods", units_required=True)

    def direct(**more: Any) -> Any:
        return diagnose(
            rods,
            card.position,
            card.load,
            strokes_per_minute=card.strokes_per_minute,
            discharge_pressure=11.77e6,
            **more,
        )

    default = answered("rod_pump_diagnose", base)
    assert value(default, "plunger_travel") == direct().plunger_travel
    assert default["inputs"] == {"discharge_pressure": {"value": 11.77e6, "unit": "Pa"}}
    damped = answered("rod_pump_diagnose", {**base, "damping_factor": 0.2})
    assert value(damped, "plunger_travel") == direct(damping_factor=0.2).plunger_travel
    assert damped["inputs"]["damping_factor"] == 0.2
    assert value(damped, "damping_coefficient") == direct(damping_factor=0.2).damping_coefficient
    assert value(damped, "damping_coefficient") != value(default, "damping_coefficient")
    under = answered("rod_pump_diagnose", {**base, "wellhead_pressure": quantity(2.0, "MPa")})
    assert value(under, "peak_pump_load") == float(direct(wellhead_pressure=2.0e6).pump_load.max())
    assert value(under, "peak_pump_load") != value(default, "peak_pump_load")
    # The default of the tool is the default of the library, which its description names.
    assert f"Without it, {_tools._DAMPING_FACTOR:g}." in next(
        each.description
        for each in TOOLS["rod_pump_diagnose"].arguments
        if each.name == "damping_factor"
    )
    by_default = direct(damping_factor=_tools._DAMPING_FACTOR).damping_coefficient
    assert value(default, "damping_coefficient") == by_default


def test_the_travel_of_a_diagnosis_is_also_under_the_key_that_it_had() -> None:
    """``pump_stroke``, the key of the travel of the plunger up to 1.1 (#511).

    In the answer of a simulation that key is the stroke in the barrel, which a diagnosis
    does not have. A program that reads it from a diagnosis has its number until 2.0, in
    the unit of the answer, and the schema of the answer names the key to read.
    """
    assert {command: dict(keys) for command, keys in FORMER_KEYS.items()} == {
        "diagnose": {"pump_stroke": Former("plunger_travel", since="1.2.0", removal="2.0")}
    }
    base = {"rods": RODS, "card": A_CARD, "discharge_pressure": quantity(11.77, "MPa")}
    in_si = answered("rod_pump_diagnose", base)["result"]
    in_inches = answered("rod_pump_diagnose", {**base, "units": {"length": "in"}})["result"]
    for result, unit in ((in_si, "m"), (in_inches, "in")):
        assert list(result)[:2] == ["plunger_travel", "pump_stroke"]
        assert result["pump_stroke"] == result["plunger_travel"]
        assert result["pump_stroke"]["unit"] == unit
    assert in_inches["pump_stroke"]["value"] == pytest.approx(in_si["pump_stroke"]["value"] / IN)
    # The stroke in the barrel keeps the name in the answer of a simulation.
    simulated = answered("rod_pump_simulate", AT_1300_M)["result"]
    assert "pump_stroke" in simulated
    assert "plunger_travel" not in simulated


@pytest.mark.parametrize(
    ("command", "key"),
    [(command, key) for command, keys in FORMER_KEYS.items() for key in keys],
)
def test_the_schema_of_an_answer_says_which_key_replaces_a_former_one(
    command: str, key: str
) -> None:
    """The text of a deprecation of the library, as the description of the key."""
    former = FORMER_KEYS[command][key]
    (name,) = (name for name, tool in TOOLS.items() if tool.command == command)
    result = OUTPUTS[name]["properties"]["result"]
    described = result["properties"]
    assert described[key]["description"] == (
        f"{key} is deprecated since rodlift {former.since} and will be removed in rodlift "
        f"{former.removal}: read {former.now}, which has the same number"
    )
    # One number under two keys: the same kind of quantity, and both always there.
    forms = [
        {word: said for word, said in described[each].items() if word != "description"}
        for each in (key, former.now)
    ]
    assert forms[0] == forms[1] != {}
    assert {key, former.now} <= set(result["required"])
    assert f"{key} is the former name" in TOOLS[name].description


@pytest.mark.parametrize("geometry", sorted(DIMENSIONS))
def test_the_kinematics_are_the_members_of_the_unit_of_the_library(geometry: str) -> None:
    dimensions = dict(zip("acprki", DIMENSIONS[geometry], strict=True))
    given_ = {
        "geometry": geometry,
        **{name: quantity(each, "in") for name, each in dimensions.items()},
        "strokes_per_minute": quantity(6.0, "1/min"),
    }
    a, c, p, r, k, i = (each * IN for each in DIMENSIONS[geometry])
    unit = PumpingUnit(
        geometry=geometry,  # type: ignore[arg-type]
        a=a,
        c=c,
        p=p,
        r=r,
        k=k,
        i=i,
        strokes_per_minute=6.0,
    )
    assert read((PumpingUnit,), given_, "pumping_unit", units_required=True) == unit
    written = answered("pumping_unit_kinematics", {"pumping_unit": given_, "cycle_points": 13})
    angle = np.linspace(0.0, 2.0 * math.pi, 13)
    assert written["result"] == {
        "stroke_length": si(unit.stroke_length, "length"),
        "period": {"value": 10.0, "unit": "s"},
        "upstroke_angle": si(unit.upstroke_angle, "angle"),
        "bottom_crank_angle": si(unit.bottom_crank_angle, "angle"),
        "top_crank_angle": si(unit.top_crank_angle, "angle"),
        "cycle": {
            "crank_angle": {"value": angle.tolist(), "unit": "rad"},
            "api_crank_angle": {
                "value": np.asarray(unit.api_crank_angle(angle)).tolist(),
                "unit": "rad",
            },
            "position": {"value": np.asarray(unit.position(angle)).tolist(), "unit": "m"},
            "velocity": {"value": np.asarray(unit.velocity(angle)).tolist(), "unit": "m/s"},
            "torque_factor": {"value": np.asarray(unit.torque_factor(angle)).tolist(), "unit": "m"},
        },
    }
    position = written["result"]["cycle"]["position"]["value"]
    # The polished rod is at its top where the crank has turned by the upstroke angle.
    assert max(position) <= unit.stroke_length * (1.0 + 1e-12)
    assert float(unit.position(unit.upstroke_angle)) == pytest.approx(unit.stroke_length, rel=1e-9)
    assert "cycle" not in answered("pumping_unit_kinematics", {"pumping_unit": given_})["result"]


# --------------------------------------------------------------------------- #
# The answer is that of the calculation that the command line is to run
# --------------------------------------------------------------------------- #
CALCULATIONS: Final[dict[str, Callable[..., Answer]]] = {
    "rod_pump_operating_point": rod_pump_operating_point,
    "rod_pump_simulate": rod_pump_simulate,
    "rod_pump_design_checks": rod_pump_design_checks,
    "rod_pump_diagnose": rod_pump_diagnose,
    "pumping_unit_kinematics": pumping_unit_kinematics,
}
COMMANDS: Final = {
    "rod_pump_operating_point": "pump",
    "rod_pump_simulate": "simulate",
    "rod_pump_design_checks": "checks",
    "rod_pump_diagnose": "diagnose",
    "pumping_unit_kinematics": "unit",
}
#: The kind of each quantity that these tools take beside the parts of a case.
QUANTITIES: Final = {
    "intake_pressure": "pressure",
    "damping_viscosity": "viscosity",
    "discharge_pressure": "pressure",
    "pressure_below_pump": "pressure_difference",
    "minimum_intake_pressure": "pressure",
    "plunger_clearance": "length",
    "plunger_length": "length",
    "slippage_viscosity": "viscosity",
    "counterbalance_phase": "angle",
    "structural_unbalance": "force",
    "tensile_strength": "stress",
    "wellhead_pressure": "pressure",
    "damping_coefficient": "damping_coefficient",
    "fillage": "fraction",
}
#: The classes of each object that these tools take beside the parts of a case.
OBJECTS: Final[dict[str, tuple[type, ...]]] = {
    "counterbalance": (CrankCounterbalance, AirCounterbalance),
    "rods": (RodString,),
    "card": (SurfaceCard,),
    "pumping_unit": (PumpingUnit,),
}
PARTS: Final = ("fluid", "well", "inflow", "rod_pump", "options")


def in_si(given_: Any, kind: str) -> float:
    """A quantity of a call in SI: a value with its unit, or the number alone of a fraction."""
    if isinstance(given_, dict):
        return float(units.to_si(given_["value"], given_["unit"], kind=kind))
    assert units.UNITS_BY_KIND[kind][0] == "1"
    return float(given_)


def beside_the_parts(arguments: dict[str, Any]) -> dict[str, Any]:
    """What a call gives beside the parts of a case, as ``to_si`` and the reader make it."""
    beside: dict[str, Any] = {}
    for key, each in arguments.items():
        if key in (*PARTS, "units"):
            continue
        if key in QUANTITIES:
            beside[key] = in_si(each, QUANTITIES[key])
        elif key in OBJECTS:
            beside[key] = read(OBJECTS[key], each, key, units_required=True)
        elif key == "unit_rating" and not isinstance(each, str):
            beside[key] = read((UnitRating,), each, key, units_required=True)
        else:
            beside[key] = each
    return beside


def directly(name: str, arguments: dict[str, Any]) -> Answer:
    """The calculation of the tool ``name`` on what ``to_si`` and the reader make of a call."""
    beside = beside_the_parts(arguments)
    if name == "rod_pump_diagnose":
        return rod_pump_diagnose(beside.pop("rods"), beside.pop("card"), **beside)
    if name == "pumping_unit_kinematics":
        return pumping_unit_kinematics(beside.pop("pumping_unit"), **beside)
    return CALCULATIONS[name](case_of(arguments), **beside)


@pytest.mark.parametrize(
    ("name", "arguments"),
    [(name, arguments) for name in ROD_PUMP_TOOLS for arguments in VALID_ROD_PUMP[name]],
)
def test_the_answer_is_that_of_the_calculation_of_the_command(
    name: str, arguments: dict[str, Any]
) -> None:
    named = dict(arguments.get("units", {}))
    system = named.pop("system", "si")
    with collect() as said:  # what the parts report when they are read
        direct = directly(name, arguments)
    expected = Answer(
        direct.command,
        direct.result,
        status=direct.status,
        message=direct.message,
        inputs=direct.inputs,
        methods=direct.methods,
        warnings=distinct([*said, *direct.warnings]),
    )
    written = answered(name, arguments)
    assert written == expected.written(Units(system, named))
    assert written["command"] == TOOLS[name].command == COMMANDS[name]
    assert written["status"] == "ok"


def test_the_arguments_of_these_tests_are_those_of_the_tools() -> None:
    """Every argument of a tool is a part of a case, a quantity, an object, or one of the rest."""
    rest = {
        "slippage_method", "card_points", "unit_rating", "service_factor", "goodman_method",
        "derating", "torque_points", "damping_factor", "method", "cycle_points",
    }  # fmt: skip
    taken = {each.name for name in ROD_PUMP_TOOLS for each in TOOLS[name].arguments}
    assert taken == {*PARTS, *QUANTITIES, *OBJECTS, *rest}
    for name in ROD_PUMP_TOOLS:
        for each in TOOLS[name].arguments:
            if each.name in QUANTITIES:
                units_of = INPUTS[name]["properties"][each.name]
                valid = quantity(1.0, units.UNITS_BY_KIND[QUANTITIES[each.name]][0])
                assert check(INPUTS[name], units_of, valid)[0] == [], each.name


@pytest.mark.parametrize("name", ROD_PUMP_TOOLS)
def test_the_kinds_of_quantity_of_a_tool_are_those_of_its_answer(name: str) -> None:
    """With everything that a call can ask for: every quantity of the answer has its kind."""

    def kinds(data: Any) -> Iterator[str]:
        if isinstance(data, Quantity):
            yield data.kind
        elif isinstance(data, dict):
            for each in data.values():
                yield from kinds(each)

    found: set[str] = set()
    for arguments in VALID_ROD_PUMP[name]:
        direct = directly(name, arguments)
        found |= set(kinds(direct.result)) | set(kinds(direct.inputs))
    assert list(TOOLS[name].kinds) == [kind for kind in units.UNITS_BY_KIND if kind in found]


def test_an_answer_in_oilfield_units_has_them_in_every_place() -> None:
    asked = at_the_point(
        unit_rating=UNIT_DESIGNATION,
        torque_points=3,
        units={"system": "field", "angle": "deg"},
    )
    written = answered("rod_pump_design_checks", asked)
    assert written["inputs"]["intake_pressure"]["unit"] == "psi"
    assert written["inputs"]["damping_viscosity"]["unit"] == "cP"
    result = written["result"]
    assert result["peak_polished_rod_load"]["unit"] == "lbf"
    assert result["stroke_length"]["unit"] == "ft"
    assert result["strokes_per_minute"] == quantity(8.0, "1/min")
    assert result["rod_string"]["top_depth"] == {
        "value": [0.0, pytest.approx(600.0 / 0.3048)],
        "unit": "ft",
    }
    assert result["rod_string"]["max_stress"]["unit"] == "psi"
    assert result["torque"]["peak"]["unit"] == "in.lbf"
    assert result["torque"]["cycle"]["crank_angle"]["unit"] == "deg"
    assert result["torque"]["cycle"]["crank_angle"]["value"][-1] == pytest.approx(360.0)
    assert result["torque"]["cycle"]["net"]["unit"] == "in.lbf"
    # A loading is a percent of a limit, and a number alone in every system.
    in_si = answered("rod_pump_design_checks", without(asked, "units"))["result"]
    assert result["rod_string"]["loading_percent"] == in_si["rod_string"]["loading_percent"]
    assert result["pumping_unit"]["torque_loading_percent"] == pytest.approx(
        in_si["pumping_unit"]["torque_loading_percent"]
    )
    unit = answered(
        "pumping_unit_kinematics",
        {"pumping_unit": PUMPING_UNIT, "cycle_points": 5, "units": {"system": "field"}},
    )
    assert unit["result"]["stroke_length"]["unit"] == "ft"
    assert unit["result"]["cycle"]["velocity"]["unit"] == "ft/s"
    assert unit["result"]["cycle"]["torque_factor"]["unit"] == "ft"
    assert unit["result"]["period"]["unit"] == "s"


# --------------------------------------------------------------------------- #
# A calculation that does not succeed says so, with what it has
# --------------------------------------------------------------------------- #
def linear(pressure: float, index: float) -> dict[str, Any]:
    """A reservoir of a static pressure, MPa, and a productivity index, m³/d for each MPa."""
    return {
        "type": "LinearIPR",
        "reservoir_pressure": quantity(pressure, "MPa"),
        "productivity_index": quantity(index / 1000.0, "m3/d/kPa"),
    }


#: Water without gas, as a weak water well produces it.
WATER: Final[dict[str, Any]] = {
    "api": 30.0,
    "gas_sg": 0.7,
    "gor": quantity(0.0, "m3/m3"),
    "water_cut": 0.98,
}
#: An oil with much gas and no water: 77 % of free gas by volume at 1.5 MPa and 340 K.
GASSY: Final[dict[str, Any]] = {
    "api": 30.0,
    "gas_sg": 0.7,
    "gor": quantity(50.0, "m3/m3"),
    "water_cut": 0.0,
}
ON_A_COARSE_GRID: Final[dict[str, Any]] = {
    **PUMPED,
    "options": COARSE,
    "damping_viscosity": DAMPING,
}


def pump_with(**changed: Any) -> dict[str, Any]:
    """The rod pump of *Getting started* with another pump."""
    return {**ROD_PUMP, "pump": {**ROD_PUMP["pump"], **changed}}


#: A well for each status of an operating point that a real well of these tests has.
WELLS: Final[dict[str, dict[str, Any]]] = {
    "ok": ON_A_COARSE_GRID,
    # A weak water well: the pump could lift more than its reservoir gives.
    "pumped_off": {
        **ON_A_COARSE_GRID,
        "fluid": WATER,
        "inflow": linear(4.0, 2.0),
        "minimum_intake_pressure": quantity(1.0, "MPa"),
    },
    # A strong reservoir: the balance is above the discharge pressure of the pump.
    "flowing": {**ON_A_COARSE_GRID, "inflow": linear(20.0, 8.0)},
    # One centimetre between the valves at rest.
    "pump_tagging": {**ON_A_COARSE_GRID, "rod_pump": pump_with(dead_space=quantity(1.0, "cm"))},
    # A gassy oil with 1.5 m between the valves, and a reservoir below its gas lock.
    "not_pumping": {
        **ON_A_COARSE_GRID,
        "fluid": GASSY,
        "rod_pump": pump_with(dead_space=quantity(1.5, "m")),
        "inflow": linear(1.2, 5.0),
    },
}
#: The temperatures of *Getting started* in degrees Celsius, with the unit of kelvin.
IN_CELSIUS_AS_KELVIN: Final[dict[str, Any]] = {
    **PUMPED["well"],
    "bottomhole_temperature": quantity(70.0, "K"),
    "surface_temperature": quantity(25.0, "K"),
}
AT_4_MPA: Final[dict[str, Any]] = {
    **SIMULATED,
    "options": COARSE,
    "intake_pressure": quantity(4.0, "MPa"),
}
#: A pump at an intake pressure for each status of a simulation.
PUMPS: Final[dict[str, dict[str, Any]]] = {
    "ok": AT_4_MPA,
    "pump_tagging": {**AT_4_MPA, "rod_pump": pump_with(dead_space=quantity(1.0, "cm"))},
    "not_pumping": {
        **AT_4_MPA,
        "fluid": GASSY,
        "rod_pump": pump_with(dead_space=quantity(1.5, "m")),
        "intake_pressure": quantity(1.0, "MPa"),
    },
    "out_of_correlation_domain": {**AT_4_MPA, "well": IN_CELSIUS_AS_KELVIN},
}


def reached(name: str, arguments: dict[str, Any], status: str) -> dict[str, Any]:
    """The answer of ``name``, which has the status ``status`` with its meaning."""
    if status == "out_of_correlation_domain":  # whose message is that of the fluid model
        # Where the fluid model has no value NumPy meets an invalid one before the library
        # says so, which is #417 (the fluid at a state far from any well).
        with pytest.warns(RuntimeWarning, match="^invalid value encountered"):
            written = answered(name, arguments)
        assert written["warnings"][-1]["category"] == "RuntimeWarning"
    else:
        written = answered(name, arguments)
        assert written.get("message") == (None if status == "ok" else MEANINGS[status])
    assert written["status"] == status
    return written


def test_a_pump_that_balances_its_reservoir_is_ok() -> None:
    result = reached("rod_pump_operating_point", WELLS["ok"], "ok")["result"]
    assert result["pump"]["status"] == "ok"
    # The pump delivers what the reservoir supplies there, within the tolerance of the search.
    assert result["pump"]["liquid_rate"]["value"] == pytest.approx(
        result["rate"]["value"], rel=2e-3
    )
    assert result["last_intake_pressure"] == result["intake_pressure"]


def test_a_pump_that_could_lift_more_than_its_reservoir_gives_is_pumped_off() -> None:
    written = reached("rod_pump_operating_point", WELLS["pumped_off"], "pumped_off")
    result = written["result"]
    # The point is at the lowest intake pressure allowed, with what the reservoir gives there.
    assert result["intake_pressure"] == {"value": 1.0e6, "unit": "Pa"}
    assert result["rate"]["value"] == pytest.approx(2.0 * 3.0 * DAY)  # 2 m³/d/MPa over 3 MPa
    assert written["inputs"]["minimum_intake_pressure"] == {"value": 1.0e6, "unit": "Pa"}
    # The pump fills partly: at its fillage it delivers that, within the tolerance of the
    # search.
    pump = result["pump"]
    assert pump["status"] == "ok"
    assert pump["liquid_rate"]["value"] == pytest.approx(result["rate"]["value"], rel=1e-3)
    assert pump["fillage"] == result["fillage"]
    # Water with a little dead oil has no free gas of its own: the liquid is the fillage.
    assert pump["liquid_fraction"] == result["liquid_fraction"]
    assert result["liquid_fraction"] == pytest.approx(result["fillage"], rel=1e-12)
    full = answered(
        "rod_pump_simulate",
        {
            **without(WELLS["pumped_off"], "inflow", "minimum_intake_pressure"),
            "intake_pressure": result["intake_pressure"],
        },
    )
    # The pump that fills with the fluid of the well would lift five times as much. The
    # fillage is more than a fifth: with gas between the valves, which expands again, less
    # of the stroke takes in fluid.
    assert full["result"]["fillage"] == 1.0
    share = result["rate"]["value"] / full["result"]["liquid_rate"]["value"]
    assert share == pytest.approx(0.19, abs=0.005)
    assert result["fillage"] == pytest.approx(0.30, abs=0.005)
    assert (
        pump["effective_pump_stroke"]["value"]
        < 0.7 * full["result"]["effective_pump_stroke"]["value"]
    )


def test_the_pump_of_a_pumped_off_well_is_the_simulation_at_its_fillage() -> None:
    """What the point gives is what a simulation takes: its intake pressure and its fillage."""
    result = reached("rod_pump_operating_point", WELLS["pumped_off"], "pumped_off")["result"]
    at_the_fillage = {
        **without(WELLS["pumped_off"], "inflow", "minimum_intake_pressure"),
        "intake_pressure": result["intake_pressure"],
        "fillage": result["fillage"],
    }
    written = answered("rod_pump_simulate", at_the_fillage)
    assert written["inputs"]["fillage"] == result["fillage"]
    assert written["result"] == without(result["pump"], "status")
    assert written["result"] == the_pump(the_simulation(at_the_fillage))
    # The checks of the design at the point are those of that cycle, and not of a full pump.
    checked = answered("rod_pump_design_checks", at_the_fillage)["result"]
    assert checked["peak_polished_rod_load"] == written["result"]["peak_polished_rod_load"]
    full = answered("rod_pump_design_checks", without(at_the_fillage, "fillage"))["result"]
    assert full["minimum_polished_rod_load"] != checked["minimum_polished_rod_load"]


def test_a_fillage_is_a_number_or_a_value_with_its_unit_and_is_written_as_the_units_say() -> None:
    asked = {**SIMULATED, "options": COARSE, "intake_pressure": quantity(4.0, "MPa")}
    alone = answered("rod_pump_simulate", {**asked, "fillage": 0.6})
    assert alone["inputs"]["fillage"] == alone["result"]["fillage"] == 0.6
    assert alone["result"] == the_pump(the_simulation({**asked, "fillage": 0.6}))
    assert alone["result"] != answered("rod_pump_simulate", asked)["result"]
    percent = answered("rod_pump_simulate", {**asked, "fillage": quantity(60.0, "%")})
    assert percent == alone
    shown = answered(
        "rod_pump_simulate",
        {**asked, "fillage": quantity(60.0, "%"), "units": {"fraction": "%"}},
    )
    assert shown["inputs"]["fillage"] == {"value": 60.0, "unit": "%"}
    assert shown["result"]["fillage"] == {"value": 60.0, "unit": "%"}
    assert shown["result"]["liquid_fraction"] == {
        "value": pytest.approx(100.0 * alone["result"]["liquid_fraction"], rel=1e-12),
        "unit": "%",
    }


def test_a_well_that_flows_through_its_pump_says_so() -> None:
    written = reached("rod_pump_operating_point", WELLS["flowing"], "flowing")
    result = written["result"]
    assert result["pump"]["status"] == "ok"
    assert result["intake_pressure"]["value"] > result["pump"]["discharge_pressure"]["value"]
    assert [each["category"] for each in written["warnings"]] == ["SimulationWarning"]
    assert "the well would flow without the pump" in written["warnings"][0]["message"]


def test_a_pump_that_tags_at_its_point_has_the_point_of_the_pump_respaced() -> None:
    written = reached("rod_pump_operating_point", WELLS["pump_tagging"], "pump_tagging")
    result = written["result"]
    pump = result["pump"]
    assert pump["status"] == "pump_tagging"
    for name in ("liquid_rate", "pump_stroke", "effective_pump_stroke", "pump_displacement"):
        assert pump[name]["value"] is None, name
    lacking = -pump["min_valve_spacing"]["value"]
    assert 0.07 < lacking < 0.10  # more than the centimetre that the pump has
    # The pump with the spacing that it lacks delivers what the reservoir supplies there.
    assert pump["respaced_liquid_rate"]["value"] == pytest.approx(result["rate"]["value"], rel=2e-3)
    assert result["rate"]["value"] > 0.0
    (said,) = written["warnings"]
    assert said["category"] == "SimulationWarning"
    assert f"would pass it by {lacking:.3g} m" in said["message"]


def test_a_gas_locked_pump_below_its_reservoir_does_not_pump() -> None:
    written = reached("rod_pump_operating_point", WELLS["not_pumping"], "not_pumping")
    result = written["result"]
    assert result["pump"]["status"] == "not_pumping"
    assert result["pump"]["liquid_rate"] == {"value": 0.0, "unit": "m3/s"}
    # The point is at the static pressure of the reservoir, where it gives nothing.
    assert result["intake_pressure"]["value"] == pytest.approx(1.2e6, rel=1e-3)
    assert result["rate"]["value"] < 0.01 * DAY
    (said,) = written["warnings"]
    # The warning of the simulation at the point: the travel of its plunger, and the
    # travel that the fluid between its valves takes.
    assert said["message"].startswith(
        "the pump does not pump: no fluid came in through its standing valve in the last "
        "cycle. The plunger travels "
    )
    assert " m in its barrel under a polished-rod stroke of 2.24 m, and the " in said["message"]
    assert "free gas by volume at the intake), 1.47 m apart at their closest" in said["message"]
    assert said["message"].endswith(" pressure, where the standing valve opens")


def test_a_search_that_ends_on_a_jump_has_no_point(monkeypatch: pytest.MonkeyPatch) -> None:
    """A pump model stands for the simulation, as in the tests of the search of the library.

    No well of these tests has a delivery that jumps past the supply of its reservoir.
    The delivery of this one jumps from 10 to 40 m³/d at 4 MPa, where the reservoir gives
    25 m³/d.
    """
    simulated = the_point().pump

    def jumping(*args: Any, intake_pressure: float, **kwargs: Any) -> RodPumpResult:
        delivered = (10.0 if intake_pressure < 4.0e6 else 40.0) * DAY
        found: RodPumpResult = dataclasses.replace(
            simulated, liquid_rate=delivered, respaced_liquid_rate=delivered
        )
        return found

    monkeypatch.setattr(rodlift.nodal, "simulate", jumping)
    asked = {**without(ON_A_COARSE_GRID, "inflow"), "inflow": linear(9.0, 5.0), "card_points": 3}
    asked["fluid"] = WATER  # a linear inflow has no water cut of its own to agree with
    written = reached("rod_pump_operating_point", asked, "not_converged")
    result = written["result"]
    for name in ("rate", "intake_pressure", "bottomhole_pressure"):
        assert result[name]["value"] is None, name
    assert result["last_intake_pressure"]["value"] == pytest.approx(4.0e6, rel=1e-6)
    assert result["pump"]["status"] == "ok"
    assert len(result["pump"]["cards"]["surface_load"]["value"]) == 3
    assert [each["category"] for each in written["warnings"]] == ["ConvergenceWarning"]
    assert "no pump intake pressure balances" in written["warnings"][0]["message"]


@pytest.mark.parametrize("name", SIMULATING)
def test_a_well_where_the_fluid_has_no_value_is_an_answer_without_a_result(name: str) -> None:
    """Temperatures in another unit: the fluid model has no value, and the answer says why."""
    asked = THE_POINT if name == "rod_pump_operating_point" else at_the_point()
    cold = {**asked, "well": IN_CELSIUS_AS_KELVIN}
    written = reached(name, cold, "out_of_correlation_domain")
    assert written["message"] == (
        "Beggs-Robinson dead-oil viscosity has no finite value at 70 K: it is written in the "
        "temperature in °F, which must be above 0 °F (255.37 K), and is meant for the "
        "temperatures of its data, far above that"
    )
    assert written["result"] is None
    # What was asked is in the answer, as in one that has a result.
    normal = answered(name, asked)
    assert written["inputs"] == normal["inputs"]
    assert written["methods"] == normal["methods"]
    # Each place that reads a temperature says so by the name that it has there. The
    # search leaves out what its simulations say of units, which was said of its arguments.
    names = ["bottomhole_temperature", "surface_temperature", "pump_temperature"]
    if name != "rod_pump_operating_point":
        names.append("temperature")
    # The value that the fluid model does not have is an error of the arithmetic too.
    *said, arithmetic_of_numpy = written["warnings"]
    assert said == [
        {
            "category": "UnitsWarning",
            "message": f"{argument} = {25 if argument.startswith('surface') else 70} K is "
            "outside 200-700 K; rodlift expects temperature in kelvin (did you pass °C or °F?)",
        }
        for argument in names
    ]
    assert arithmetic_of_numpy["category"] == "RuntimeWarning"


#: A discharge pressure at which the z-factor of the gassy oil does not converge at 340 K.
NO_VALUE: Final[dict[str, Any]] = {
    **SIMULATED,
    "fluid": GASSY,
    "well": {**PUMPED["well"], "bottomhole_temperature": quantity(340.0, "K")},
    "intake_pressure": quantity(1.5, "MPa"),
    "discharge_pressure": quantity(900.0, "MPa"),
}


@pytest.mark.parametrize("name", ["rod_pump_simulate", "rod_pump_design_checks"])
def test_a_chamber_where_the_fluid_has_no_value_is_an_answer_without_a_result(name: str) -> None:
    asked = dict(NO_VALUE)
    if name == "rod_pump_design_checks":
        asked |= {"unit_rating": UNIT_DESIGNATION, "service_factor": 0.9}
    written = answered(name, asked)
    assert written["status"] == "out_of_correlation_domain"
    assert written["message"] == (
        "the fluid model has no value in the pump chamber at 9e+08 Pa, between the intake "
        "pressure (1.5e+06 Pa) and the discharge pressure (9e+08 Pa): the volume of the fluid "
        "there is nan. The warnings of the fluid model say where it failed"
    )
    assert written["result"] is None
    assert written["inputs"]["discharge_pressure"] == {"value": 9.0e8, "unit": "Pa"}
    if name == "rod_pump_design_checks":
        assert written["inputs"]["service_factor"] == 0.9
        assert written["methods"]["allowable_rod_stress"] == "api"
    assert "pressure_gradient" not in written["methods"]  # the discharge pressure was given
    # "The warnings of the fluid model say where it failed": they are in the answer.
    assert [each["category"] for each in written["warnings"]] == [
        "CorrelationRangeWarning",
        "ConvergenceWarning",
    ]
    assert "z-factor did not converge" in written["warnings"][1]["message"]
    # A degree and a half warmer, the z-factor converges: the pump runs, and does not pump.
    warmer = {**asked, "well": PUMPED["well"]}
    assert reached(name, warmer, "not_pumping")["result"] is not None


def test_an_intake_where_the_fluid_has_no_value_is_an_answer_without_a_result() -> None:
    asked = {**NO_VALUE, "intake_pressure": quantity(900.0, "MPa")}
    del asked["discharge_pressure"]
    written = answered("rod_pump_simulate", asked)
    assert (written["status"], written["result"]) == ("out_of_correlation_domain", None)
    assert written["message"].startswith("the fluid model has no value at the pump intake (9e+08")
    assert "liquid_rate" not in written["message"]
    assert "z-factor did not converge" in written["warnings"][1]["message"]


@pytest.mark.parametrize("name", ["rod_pump_simulate", "rod_pump_design_checks"])
def test_a_simulation_has_each_of_its_statuses_and_the_checks_have_the_same(name: str) -> None:
    normal = reached(name, at_the_point(), "ok")
    assert normal["warnings"] == []
    tagging = at_the_point(rod_pump=pump_with(dead_space=quantity(1.0, "cm")))
    written = reached(name, tagging, "pump_tagging")
    assert [each["category"] for each in written["warnings"]] == ["SimulationWarning"]
    assert "the plunger reaches the standing valve" in written["warnings"][0]["message"]
    locked = {
        **SIMULATED,
        "fluid": GASSY,
        "rod_pump": pump_with(dead_space=quantity(1.5, "m")),
        "intake_pressure": quantity(1.0, "MPa"),
    }
    written = reached(name, locked, "not_pumping")
    # 1.5 m between the valves: the plunger travels less than its gassy oil takes.
    assert " m of plunger travel to go from the " in written["warnings"][0]["message"]
    assert "(83.9 % free gas by volume at the intake), 1.47 m" in written["warnings"][0]["message"]
    if name == "rod_pump_simulate":
        assert written["result"]["liquid_rate"] == {"value": 0.0, "unit": "m3/s"}
        assert written["result"]["pump_stroke"]["value"] > 0.0
    else:  # the checks are of the cycle that was simulated, whatever its status
        assert written["result"]["rod_string"]["loading_percent"][0] > 0.0


def test_the_checks_of_a_pump_that_tags_are_those_of_its_cycle() -> None:
    asked = at_the_point(
        rod_pump=pump_with(dead_space=quantity(1.0, "cm")), unit_rating=UNIT_DESIGNATION
    )
    with collect() as said:  # the library reports the contact, as the answer does
        found = the_simulation(asked)
    assert found.status == "pump_tagging"
    assert [each.category for each in said] == [SimulationWarning]
    written = answered("rod_pump_design_checks", asked)
    assert written["result"]["rod_string"] == the_rod_string(rod_string_loading(found))
    assert written["result"]["peak_polished_rod_load"] == si(found.peak_polished_rod_load, "force")
    assert written["result"]["pumping_unit"]["structure_loading_percent"] > 0.0


@pytest.mark.parametrize("name", SIMULATING)
def test_every_status_of_a_tool_is_one_that_a_well_of_these_tests_has(name: str) -> None:
    """Each status with a well that has it, but the search without a balance, which has none."""
    if name == "rod_pump_operating_point":
        cold = {**ON_A_COARSE_GRID, "well": IN_CELSIUS_AS_KELVIN}
        wells = {**WELLS, "out_of_correlation_domain": cold}
        by_a_stand_in = {"not_converged"}  # test_a_search_that_ends_on_a_jump_has_no_point
    else:
        wells, by_a_stand_in = PUMPS, set()
    for status, well in wells.items():
        reached(name, well, status)
    assert set(wells) | by_a_stand_in == set(TOOLS[name].statuses)
    assert not set(wells) & by_a_stand_in
    assert TOOLS[name].no_result == ("out_of_correlation_domain",)
    result = OUTPUTS[name]["properties"]["result"]
    assert result["anyOf"][-1] == {"type": "null"}


def test_the_two_tools_without_a_search_or_a_simulation_are_always_ok() -> None:
    for name in ("rod_pump_diagnose", "pumping_unit_kinematics"):
        assert TOOLS[name].statuses == ("ok",)
        assert TOOLS[name].no_result == ()
        assert OUTPUTS[name]["properties"]["status"] == {
            "description": OUTPUTS[name]["properties"]["status"]["description"],
            "enum": ["ok"],
        }


# --------------------------------------------------------------------------- #
# The cards and the cycles come on request, with so many points and no more
# --------------------------------------------------------------------------- #
#: The quick well of these tests, at an intake pressure: 200 points in a cycle.
QUICK: Final[dict[str, Any]] = VALID_ROD_PUMP["rod_pump_simulate"][0]
#: The same well with its reservoir, and a card of eight points.
A_POINT: Final[dict[str, Any]] = VALID_ROD_PUMP["rod_pump_operating_point"][0]
A_DIAGNOSIS: Final[dict[str, Any]] = VALID_ROD_PUMP["rod_pump_diagnose"][0]
ON_REQUEST: Final = [
    # The tool, the argument that asks, a call without it, and where the answer has the part.
    ("rod_pump_operating_point", "card_points", A_POINT, ("pump", "cards")),
    ("rod_pump_simulate", "card_points", QUICK, ("cards",)),
    ("rod_pump_design_checks", "torque_points", QUICK, ("torque", "cycle")),
    ("rod_pump_diagnose", "card_points", A_DIAGNOSIS, ("card",)),
    ("pumping_unit_kinematics", "cycle_points", {"pumping_unit": PUMPING_UNIT}, ("cycle",)),
]  # fmt: skip


def part_of(written: dict[str, Any], path: tuple[str, ...]) -> dict[str, Any] | None:
    """The part of the result of an answer at ``path``, or none where it has none."""
    found = written["result"]
    for name in path:
        if name not in found:
            return None
        found = found[name]
    return dict(found)


@pytest.mark.parametrize(("name", "argument", "base", "path"), ON_REQUEST)
def test_a_card_or_a_cycle_has_so_many_points_and_no_more(
    name: str, argument: str, base: dict[str, Any], path: tuple[str, ...]
) -> None:
    assert part_of(answered(name, base), path) is None
    # The card of the diagnosis of these tests has eight points, and comes whole.
    whole = 8 if name == "rod_pump_diagnose" else None
    for count in (2, MOST_POINTS, 7.0):  # a whole number, as some programs write it
        part = part_of(answered(name, {**base, argument: count}), path)
        assert part is not None
        lengths = {len(column["value"]) for column in part.values()}
        assert lengths == {min(int(count), whole) if whole else int(count)}, (count, lengths)
    for wrong, shown in (
        (1, "1"),
        (0, "0"),
        (-5, "-5"),
        (MOST_POINTS + 1, str(MOST_POINTS + 1)),
        (10**30, str(10**30)),
        (2.5, "2.5"),
        (True, "true"),
        ("20", "'20'"),
        ([20], "[20]"),
        ({"value": 20}, "{'value': 20}"),
    ):
        assert refusal(name, {**base, argument: wrong}) == (
            f"{argument}: must be a whole number from 2 to {MOST_POINTS}, got {shown}"
        )
    assert f"from 2 to {MOST_POINTS}" in INPUTS[name]["properties"][argument]["description"]
    assert INPUTS[name]["properties"][argument]["type"] == "integer"


@pytest.mark.parametrize(("name", "argument", "base", "path"), ON_REQUEST)
def test_the_points_of_a_calculation_of_the_pump_are_a_count_of_two_at_least(
    name: str, argument: str, base: dict[str, Any], path: tuple[str, ...]
) -> None:
    """The calculation by itself, as a command is to call it: it has no upper bound.

    That of a tool is the tool's, whose reader refuses a count before the calculation does.
    """
    refused_counts: tuple[tuple[Any, str], ...] = (
        (1, f"{argument} must be at least 2, got 1"),
        (0, f"{argument} must be at least 2, got 0"),
        (2.0, f"{argument} must be an integer, got 2.0"),
        (True, f"{argument} must be an integer, got True"),
    )
    for wrong, said in refused_counts:
        with pytest.raises(InvalidInputError) as refused:
            directly(name, {**base, argument: wrong})
        assert str(refused.value) == said
    beyond = MOST_POINTS + 50
    found: Any = directly(name, {**base, argument: beyond}).result
    for key in path:
        found = found[key]
    lengths = {len(column.value) for column in found.values()}
    # The card of the diagnosis of these tests has eight points, and comes whole.
    assert lengths == ({8} if name == "rod_pump_diagnose" else {beyond})


#: What each calculation of a pump says that it needs a part of the case for.
NEEDED_BY: Final = {
    "rod_pump_operating_point": "the operating point of a rod pump",
    "rod_pump_simulate": "the simulation of a rod pump",
    "rod_pump_design_checks": "the checks of a rod-pump design",
}


@pytest.mark.parametrize("name", SIMULATING)
def test_the_calculation_of_a_pump_refuses_what_is_not_a_case_or_lacks_a_part(name: str) -> None:
    """Through a tool the reader of the arguments refuses these first: here, the calculation."""
    calculation = CALCULATIONS[name]
    arguments = VALID_ROD_PUMP[name][0]
    beside = beside_the_parts(arguments)
    with pytest.raises(InvalidInputError) as refused:
        calculation("a well", **beside)
    assert str(refused.value) == "case must be a Case, got 'a well'"
    whole = case_of(arguments)
    parts = ["rod_pump", "well"] + ["inflow"] * (name == "rod_pump_operating_point")
    for part in parts:
        lacking = dataclasses.replace(whole, **{part: None})
        with pytest.raises(InvalidInputError) as refused:
            calculation(lacking, **beside)
        assert str(refused.value) == (
            f"the case has no {part.replace('_', ' ')}, which {NEEDED_BY[name]} needs"
        )
    assert calculation(whole, **beside).status == "ok"


def test_the_calculations_without_a_case_refuse_what_is_not_their_object() -> None:
    rods = read((RodString,), A_DIAGNOSIS["rods"], "rods", units_required=True)
    card = read((SurfaceCard,), A_DIAGNOSIS["card"], "card", units_required=True)
    assert rod_pump_diagnose(rods, card, discharge_pressure=1.0e7).status == "ok"
    with pytest.raises(InvalidInputError) as refused:
        rod_pump_diagnose("rods", card, discharge_pressure=1.0e7)  # type: ignore[arg-type]
    assert str(refused.value) == "rods must be a RodString, got 'rods'"
    with pytest.raises(InvalidInputError) as refused:
        rod_pump_diagnose(rods, "a card", discharge_pressure=1.0e7)  # type: ignore[arg-type]
    assert str(refused.value) == "card must be a SurfaceCard, got 'a card'"
    with pytest.raises(InvalidInputError) as refused:
        pumping_unit_kinematics(UNIT_DESIGNATION)  # type: ignore[arg-type]
    assert str(refused.value) == f"unit must be a PumpingUnit, got {UNIT_DESIGNATION!r}"
    with pytest.raises(InvalidInputError) as refused:
        rod_pump_design_checks(case_of(QUICK), **beside_the_parts(QUICK), unit_rating=228)  # type: ignore[arg-type]
    assert str(refused.value) == "unit_rating must be a UnitRating, got 228"


@pytest.mark.parametrize(("name", "argument", "base", "path"), ON_REQUEST[:3])
def test_a_cycle_of_fewer_points_than_were_asked_for_comes_whole(
    name: str, argument: str, base: dict[str, Any], path: tuple[str, ...]
) -> None:
    """As its description says (#449). The well is deeper: a short string takes more points."""
    deep = json.loads(json.dumps(base))
    deep["well"]["pipe"]["depth"]["value"] = 900.0
    deep["rod_pump"]["rods"]["sections"][0]["length"]["value"] = 900.0
    deep["options"]["points_per_cycle"] = 90
    asked = {**deep, argument: MOST_POINTS}
    whole = part_of(answered(name, asked), path)
    assert whole is not None
    assert {len(column["value"]) for column in whole.values()} == {90}
    # In their order: some of them are those that the shorter answer has.
    some = part_of(answered(name, {**deep, argument: 10}), path)
    assert some is not None
    for column, values in some.items():
        assert values["value"] == [whole[column]["value"][point] for point in _some(10, 90)]


def test_the_points_of_a_card_are_spread_over_the_cycle_from_its_first_to_its_last() -> None:
    found = the_simulation(QUICK)
    points = len(found.surface_load)
    assert points == 200
    for count in (2, 3, 50, MOST_POINTS):
        chosen = _some(count, points)
        assert len(chosen) == len(set(chosen)) == count
        assert (chosen[0], chosen[-1]) == (0, points - 1)
        assert list(chosen) == sorted(chosen)
        steps = {after - before for before, after in itertools.pairwise(chosen)}
        assert max(steps) - min(steps) <= 1  # as even as whole points allow
        cards = answered("rod_pump_simulate", {**QUICK, "card_points": count})["result"]["cards"]
        for name in CARDS:
            assert cards[name]["value"] == getattr(found, name)[list(chosen)].tolist(), name
    # The summary is of the whole cycle, whatever the points of the cards that are shown.
    two = answered("rod_pump_simulate", {**QUICK, "card_points": 2})["result"]
    assert two["peak_polished_rod_load"]["value"] == float(np.max(found.surface_load))
    assert two["peak_polished_rod_load"]["value"] > max(two["cards"]["surface_load"]["value"])
    assert two["points_per_cycle"] == points


def test_the_torque_of_a_cycle_comes_at_the_points_of_its_card() -> None:
    found = the_simulation(QUICK)
    unit = found.motion
    assert isinstance(unit, PumpingUnit)
    balance = CrankCounterbalance(max_moment=optimum_counterbalance(found, unit))
    torque = torque_analysis(found, unit, balance)
    asked = {**QUICK, "torque_points": 5}
    cycle = answered("rod_pump_design_checks", asked)["result"]["torque"]["cycle"]
    chosen = list(_some(5, len(torque.theta)))
    assert cycle["net"]["value"] == torque.net[chosen].tolist()
    assert cycle["crank_angle"]["value"] == torque.theta[chosen].tolist()
    # The net torque is the sum of the two: that of the weights opposes that of the rods on
    # the upstroke. The beam has no inertia here, whose torque the library adds to them.
    assert not torque.articulating.any()
    for rod, weights, net in zip(
        cycle["rod"]["value"], cycle["counterbalance"]["value"], cycle["net"]["value"], strict=True
    ):
        assert net == pytest.approx(rod + weights, rel=1e-12, abs=1e-9)
    assert min(cycle["counterbalance"]["value"]) < 0.0 < max(cycle["rod"]["value"])


def number_of_bytes(written: dict[str, Any]) -> int:
    return len(text_of(written).encode())


def string_of(sections: int, length: float = 1500.0) -> dict[str, Any]:
    """A rod string of so many sections of one length, of two diameters in turn."""
    return {
        "sections": [
            {
                "length": quantity(length / sections, "m"),
                "diameter": quantity(0.875 if index % 2 == 0 else 0.75, "in"),
            }
            for index in range(sections)
        ],
        "polished_rod_diameter": quantity(1.25, "in"),
    }


def test_the_longest_answers_are_shorter_than_a_client_reads() -> None:
    """With the most points and sections, counted in bytes, which are no fewer than tokens."""
    longest_string = {**ROD_PUMP, "rods": string_of(MOST_SECTIONS)}
    asked: dict[str, tuple[str, dict[str, Any]]] = {
        "checks": (
            "rod_pump_design_checks",
            {
                **SIMULATED,
                "rod_pump": longest_string,
                "intake_pressure": quantity(4.0, "MPa"),
                "unit_rating": UNIT_DESIGNATION,
                "torque_points": MOST_POINTS,
            },
        ),
        "kinematics": (
            "pumping_unit_kinematics",
            {"pumping_unit": PUMPING_UNIT, "cycle_points": MOST_POINTS},
        ),
        "operating point": ("rod_pump_operating_point", {**THE_POINT, "card_points": MOST_POINTS}),
        "simulation": ("rod_pump_simulate", at_the_point(card_points=MOST_POINTS)),
        "diagnosis": (
            "rod_pump_diagnose",
            {**A_DIAGNOSIS, "card": a_card_of(MOST_CARD_POINTS), "card_points": MOST_POINTS},
        ),
    }  # fmt: skip
    sizes = {
        label: number_of_bytes(answered(name, arguments))
        for label, (name, arguments) in asked.items()
    }
    # 15,581 bytes for the checks when this was written, and 10,648, 9,963, 9,462 and 4,702.
    assert max(sizes.values()) < 0.7 * MOST_TOKENS, sizes
    assert sorted(sizes, key=lambda label: -sizes[label]) == list(asked)
    # By construction: a number has 24 characters at the most as JSON writes it. The checks,
    # which are the longest, have six columns of numbers and one of true and false with a
    # value for each section, and four columns with a value for each point of the torque.
    assert max(len(repr(each)) for each in (-2.2250738585072014e-308, 5e-324)) == 24
    of_the_rods = MOST_SECTIONS * (6 * (24 + 2) + len("false, "))
    of_the_torque = MOST_POINTS * 4 * (24 + 2)
    beside = sizes["checks"] - number_of_bytes(
        answered("rod_pump_design_checks", {**SIMULATED, "intake_pressure": quantity(4.0, "MPa")})
    )
    assert beside > 0
    assert of_the_rods + of_the_torque + 3000 < MOST_TOKENS
    assert (MOST_SECTIONS, MOST_POINTS) == (50, 100)


# --------------------------------------------------------------------------- #
# The bounds of these tools, and the work that they keep
# --------------------------------------------------------------------------- #
def a_card_of(points: int, *, each_with_its_unit: bool = False) -> dict[str, Any]:
    """A card of so many points of one cycle, as one object for a column or a unit for each."""
    angle = [2.0 * math.pi * point / points for point in range(points)]
    position = [1.1 * (1.0 - math.cos(each)) for each in angle]
    load = [40.0 + 12.0 * math.sin(each) for each in angle]
    if each_with_its_unit:
        return {
            "position": [quantity(each, "m") for each in position],
            "load": [quantity(each, "kN") for each in load],
            "strokes_per_minute": quantity(8.0, "1/min"),
        }
    return {
        "position": quantity(position, "m"),
        "load": quantity(load, "kN"),
        "strokes_per_minute": quantity(8.0, "1/min"),
    }


@pytest.mark.parametrize("name", [*SIMULATING, "rod_pump_diagnose"])
def test_the_rod_string_of_one_call_has_so_many_sections_and_no_more(name: str) -> None:
    base = VALID_ROD_PUMP[name][0]

    def with_a_string_of(sections: int) -> dict[str, Any]:
        if name == "rod_pump_diagnose":
            return {**base, "rods": string_of(sections)}
        return {**base, "rod_pump": {**base["rod_pump"], "rods": string_of(sections, 300.0)}}

    assert answered(name, with_a_string_of(MOST_SECTIONS))["status"] == "ok"
    one_more = with_a_string_of(MOST_SECTIONS + 1)
    assert wrong_arguments(name, one_more) == []  # the schema does not count them
    place = "rods" if name == "rod_pump_diagnose" else "rod_pump.rods"
    assert refusal(name, one_more) == (
        f"{place}: has {MOST_SECTIONS + 1} sections, and the rod string of one call has "
        f"{MOST_SECTIONS} at most: join the sections of one diameter that follow each other, "
        "or run the calculation from Python, which does not bound them"
    )
    # The description of the part says so, where a model reads it.
    described = INPUTS[name]["properties"][place.split(".", maxsplit=1)[0]]["description"]
    assert f"has {MOST_SECTIONS} sections at most." in described


def test_a_simulation_follows_two_points_for_each_section_beside_those_of_its_grid() -> None:
    """What the bound on the sections keeps: the points that are followed at every step."""
    at_4_mpa = {**SIMULATED, "intake_pressure": quantity(4.0, "MPa")}
    one, most = (
        the_simulation({**at_4_mpa, "rod_pump": {**ROD_PUMP, "rods": string_of(sections)}})
        for sections in (1, MOST_SECTIONS)
    )
    assert len(one.surface_load) == len(most.surface_load) == 1500
    cells = len(one.depth) - 2  # the centres of the cells, and the two ends of the string
    assert cells == 58
    # Some centres of cells fall on the end of a section, and are that end.
    assert cells + MOST_SECTIONS < len(most.depth) <= cells + 2 * MOST_SECTIONS
    assert len(most.depth) == 158


@pytest.mark.parametrize("name", SIMULATING)
def test_a_simulation_of_one_call_runs_so_many_cycles_and_no_more(name: str) -> None:
    base = VALID_ROD_PUMP[name][0]
    options = base["options"]
    assert answered(name, {**base, "options": {**options, "cycles": MOST_CYCLES}})["status"] == "ok"
    for more, shown in ((MOST_CYCLES + 1, "101"), (2**63 - 1, str(2**63 - 1)), (1000.0, "1000")):
        one_more = {**base, "options": {**options, "cycles": more}}
        assert wrong_arguments(name, one_more) == []  # the schema does not bound them
        assert refusal(name, one_more) == (
            f"options.cycles: is {shown}, and the simulation of one call runs {MOST_CYCLES} "
            "cycles at most: leave cycles out, and the simulation runs until its cycle "
            "repeats, or run it from Python, which does not bound them"
        )
    described = INPUTS[name]["properties"]["options"]["description"]
    assert f"cycles are {MOST_CYCLES} at most" in described
    # A count that no machine holds is refused by the reader of the options, before the bound.
    assert refusal(name, {**base, "options": {**options, "cycles": 10**30}}) == (
        f"options.cycles: must be an integer that 64 bits hold, got {10**30}"
    )
    # The most that a simulation runs by itself, until its cycle repeats.
    assert rodlift.rodpump.simulate.__globals__["_MAX_CYCLES"] == MOST_CYCLES


def at_a_speed_of(base: dict[str, Any], speed: float, **options: Any) -> dict[str, Any]:
    """The call ``base`` with its pump at ``speed`` strokes/min, and with these options too."""
    motion = {**base["rod_pump"]["motion"], "strokes_per_minute": quantity(speed, "1/min")}
    return {
        **base,
        "options": {**base["options"], **options},
        "rod_pump": {**base["rod_pump"], "motion": motion},
    }


def cycles_that_did_not_repeat(warned: list[dict[str, Any]]) -> int:
    """The cycles of a run that did not become periodic, as its warning counts them."""
    (said,) = [each["message"] for each in warned if each["category"] == "ConvergenceWarning"]
    assert said.startswith("the run did not become periodic in ")
    return int(said.split()[7])


@pytest.mark.parametrize("name", SIMULATING)
def test_a_simulation_runs_so_many_cycles_by_itself_and_no_more(name: str) -> None:
    """From 400 strokes/min a simulation runs more cycles by itself: 15 s of the well at least."""
    base = VALID_ROD_PUMP[name][0]
    below = answered(name, at_a_speed_of(base, 399.99))
    if name != "rod_pump_operating_point":  # whose warnings are those of the search
        assert cycles_that_did_not_repeat(below["warnings"]) == MOST_CYCLES
    at_the_bound = at_a_speed_of(base, 400.0)
    assert wrong_arguments(name, at_the_bound) == []  # the schema does not know
    assert refusal(name, at_the_bound) == (
        "rod_pump.motion.strokes_per_minute: at 400 strokes/min a simulation would run 101 "
        f"cycles, for the 15 s of the well that it covers at least, and it runs {MOST_CYCLES} "
        "at most by itself: check the pumping speed and its unit, or give the number of "
        "cycles to simulate (cycles)"
    )
    assert refusal(name, at_a_speed_of(base, 1000.0)).startswith(
        "rod_pump.motion.strokes_per_minute: at 1000 strokes/min a simulation would run 251 "
    )
    # With the cycles in its options, a simulation runs those at any speed.
    asked = answered(name, at_a_speed_of(base, 400.0, cycles=MOST_CYCLES))
    assert not [each for each in asked["warnings"] if "become periodic" in each["message"]]


#: The speed of a stress wave in the rods of these tests, m/s: steel, as the library has it.
A_WAVE: Final = RodString(
    (RodSection(length=1.0, diameter=0.75 * IN),), polished_rod_diameter=1.25 * IN
).sound_speed


def refused_for_its_travel(place: str, travel: str, length: str, whose: str, cycle: str) -> str:
    return (
        f"{place}: a stress wave takes {travel} s to travel this rod string ({length} m), which "
        f"is more than the cycle of {whose} ({cycle} strokes/min), and the calculation takes a "
        "rod string that a wave travels within a cycle: check the lengths of its sections and "
        "the pumping speed, with their units"
    )


@pytest.mark.parametrize("name", SIMULATING)
def test_the_rod_string_of_a_simulation_is_one_that_a_wave_travels_in_a_cycle(name: str) -> None:
    """The bound of the library (``tests/rodpump/test_rodpump_grid.py``), with the place."""
    base = VALID_ROD_PUMP[name][0]
    # The speed at which a wave travels the 300 m of this string in one cycle. The cycles
    # are given, and so the speed is not refused for the cycles of a simulation by itself.
    edge = 60.0 * A_WAVE / 300.0
    assert 1026.0 < edge < 1027.0
    answered(name, at_a_speed_of(base, edge * (1.0 - 1e-9), cycles=3))
    beyond = at_a_speed_of(base, edge * (1.0 + 1e-9), cycles=3)
    assert wrong_arguments(name, beyond) == []  # the schema does not know
    assert refusal(name, beyond) == refused_for_its_travel(
        "rod_pump.rods", "0.05844", "300", "the pump", "0.05844 s at 1027"
    )
    assert refusal(name, at_a_speed_of(base, 2.0 * edge, cycles=3)) == refused_for_its_travel(
        "rod_pump.rods", "0.05844", "300", "the pump", "0.02922 s at 2053"
    )
    # A length of no well is refused the same, before anything is simulated.
    long = {**base, "rod_pump": {**base["rod_pump"], "rods": string_of(2, 1e12)}}
    assert refusal(name, long) == refused_for_its_travel(
        "rod_pump.rods", "1.948e+08", "1e+12", "the pump", "5 s at 12"
    )


def test_the_rod_string_of_a_diagnosis_is_one_that_a_wave_travels_in_a_cycle_of_its_card() -> None:
    edge = A_WAVE * 7.5  # m: the card is of 8 strokes/min
    assert 38_498.0 < edge < 38_499.0

    def with_a_string_of(length: float) -> dict[str, Any]:
        return {**A_DIAGNOSIS, "rods": string_of(2, length)}

    assert answered("rod_pump_diagnose", with_a_string_of(edge * (1.0 - 1e-9)))["status"] == "ok"
    # At the bound itself, with one section of the length that a wave travels in the cycle.
    at_the_bound = {**A_DIAGNOSIS, "rods": string_of(1, edge)}
    assert read((RodString,), at_the_bound["rods"], "rods", units_required=True).length == edge
    assert answered("rod_pump_diagnose", at_the_bound)["status"] == "ok"
    beyond = with_a_string_of(edge * (1.0 + 1e-9))
    assert wrong_arguments("rod_pump_diagnose", beyond) == []  # the schema does not know
    assert refusal("rod_pump_diagnose", beyond) == refused_for_its_travel(
        "rods", "7.5", "3.85e+04", "the card", "7.5 s at 8"
    )
    assert refusal("rod_pump_diagnose", with_a_string_of(1e12)) == refused_for_its_travel(
        "rods", "1.948e+08", "1e+12", "the card", "7.5 s at 8"
    )
    # A speed of no pump shortens the cycle, and the same string is refused.
    fast = {**A_CARD, "strokes_per_minute": quantity(1e8, "1/min")}
    assert refusal("rod_pump_diagnose", {**A_DIAGNOSIS, "card": fast}) == refused_for_its_travel(
        "rods", "0.2922", "1500", "the card", "6e-07 s at 1e+08"
    )
    # Rods in which a wave hardly moves: the largest density and the smallest modulus.
    still = {**RODS, "density": quantity(1e30, "kg/m3"), "elastic_modulus": quantity(1e-30, "Pa")}
    assert read((RodString,), still, "rods", units_required=True).sound_speed < 1.1e-30
    assert refusal("rod_pump_diagnose", {**A_DIAGNOSIS, "rods": still}) == refused_for_its_travel(
        "rods", "1.5e+33", "1500", "the card", "7.5 s at 8"
    )


def test_the_library_makes_the_refusals_of_a_tool_that_are_its_own(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The tool refuses before it computes, with the place; the library, by itself, without."""
    base = VALID_ROD_PUMP["rod_pump_simulate"][0]
    fast = at_a_speed_of(base, 400.0)
    long = {**base, "rod_pump": {**base["rod_pump"], "rods": string_of(2, 1e12)}}
    far = {**A_DIAGNOSIS, "rods": string_of(2, 1e12)}
    calls = (
        ("rod_pump_simulate", fast, "rod_pump.motion.strokes_per_minute: "),
        ("rod_pump_simulate", long, "rod_pump.rods: "),
        ("rod_pump_diagnose", far, "rods: "),
    )
    placed = [refusal(name, given) for name, given, _ in calls]
    monkeypatch.setattr(_tools, "_in_place", lambda *_: None)
    by_itself = [refusal(name, given) for name, given, _ in calls]
    assert placed == [place + said for (_, _, place), said in zip(calls, by_itself, strict=True)]


def test_an_operating_point_is_some_ten_simulations_and_thirty_one_at_most(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """What the bounds on a simulation are multiplied by: the simulations of one search."""
    simulated: list[float] = []
    real = simulate  # the function that the search calls, by the name that it has there
    assert rodlift.nodal.__dict__["simulate"] is real

    def counted(*args: Any, intake_pressure: float, **kwargs: Any) -> RodPumpResult:
        simulated.append(intake_pressure)
        found: RodPumpResult = real(*args, intake_pressure=intake_pressure, **kwargs)
        return found

    monkeypatch.setattr(rodlift.nodal, "simulate", counted)
    counts = {}
    for status, well in WELLS.items():
        simulated.clear()
        assert call("rod_pump_operating_point", well)["status"] == status
        counts[status] = len(simulated)
    # A pump that is pumped off at the lowest pressure is found by the first simulation,
    # and its fillage by a search of its own, of 11 simulations here.
    assert counts == {
        "ok": 11,
        "pumped_off": 12,
        "flowing": 10,
        "pump_tagging": 11,
        "not_pumping": 11,
    }
    # A search that ends on a jump halves its interval until it is one part in 10⁹ of the
    # pressure at its top, which thirty halvings do: no search takes more.
    one = the_simulation({**SIMULATED, "options": COARSE, "intake_pressure": quantity(4.0, "MPa")})

    def jumping(*args: Any, intake_pressure: float, **kwargs: Any) -> RodPumpResult:
        simulated.append(intake_pressure)
        delivered = (0.001 if intake_pressure < 1.234567e6 else 4000.0) * DAY
        found: RodPumpResult = dataclasses.replace(
            one, liquid_rate=delivered, respaced_liquid_rate=delivered
        )
        return found

    monkeypatch.setattr(rodlift.nodal, "simulate", jumping)
    simulated.clear()
    asked = {**ON_A_COARSE_GRID, "fluid": WATER, "inflow": linear(30.0, 5.0)}
    assert call("rod_pump_operating_point", asked)["status"] == "not_converged"
    assert len(simulated) == 31
    assert 2.0**-30 < 1e-9 < 2.0**-29

    # The search for the fillage of a pumped-off pump halves the fillages between 0 and 1
    # in the same way: the first simulation and thirty more, where the delivery jumps past
    # the supply at a fillage.
    def jumping_at_a_fillage(
        *args: Any, intake_pressure: float, fillage: float, **kwargs: Any
    ) -> RodPumpResult:
        simulated.append(fillage)
        delivered = (0.001 if fillage < 0.1234567 else 4000.0) * DAY
        found: RodPumpResult = dataclasses.replace(
            one, liquid_rate=delivered, respaced_liquid_rate=delivered, fillage=fillage
        )
        return found

    monkeypatch.setattr(rodlift.nodal, "simulate", jumping_at_a_fillage)
    simulated.clear()
    written = call("rod_pump_operating_point", asked)
    assert written["status"] == "pumped_off"
    assert simulated[0] == 1.0
    assert len(simulated) == 31
    assert all(0.0 < fillage < 1.0 for fillage in simulated[1:])
    assert abs(simulated[-1] - 0.1234567) < 1e-9
    # No fillage balances: the point has none, and a warning says so.
    assert written["result"]["fillage"] is None
    assert written["result"]["liquid_fraction"] is None
    assert written["result"]["pump"]["fillage"] == simulated[-1]
    assert [each["category"] for each in written["warnings"]] == ["ConvergenceWarning"]
    assert written["warnings"][0]["message"].startswith(
        "the search found no fillage that balances the pumped-off pump and the reservoir at "
        "101325 Pa: at a "
        f"fillage of {simulated[-1]:.10g} the pump delivers "
    )
    assert f"{simulated[-1]:.10g}".startswith("0.1234567")


def test_an_operating_point_next_to_a_refused_fillage_has_what_was_reported_there(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An answer has the warnings of the point and not its diagnostics. Where the search
    for the fillage of a pumped-off pump ends next to a fillage that the simulator
    refuses, what it reported there, which says why, is one of them."""
    one = the_simulation({**SIMULATED, "options": COARSE, "intake_pressure": quantity(4.0, "MPa")})

    def refusing(
        *args: Any, intake_pressure: float, fillage: float, **kwargs: Any
    ) -> RodPumpResult:
        if fillage < 0.25:
            report("the correlation of the tubing has no value for so much gas", RodliftWarning)
            raise InvalidInputError("the tubing traverse stopped before the pump")
        delivered = 4000.0 * DAY
        found: RodPumpResult = dataclasses.replace(
            one, liquid_rate=delivered, respaced_liquid_rate=delivered, fillage=fillage
        )
        return found

    monkeypatch.setattr(rodlift.nodal, "simulate", refusing)
    asked = {**ON_A_COARSE_GRID, "fluid": WATER, "inflow": linear(30.0, 5.0)}
    written = call("rod_pump_operating_point", asked)
    assert written["status"] == "pumped_off"
    assert written["result"]["fillage"] is None
    assert written["result"]["pump"]["fillage"] == 0.25
    assert "diagnostics" not in written
    assert "diagnostics" not in written["result"]
    assert [each["category"] for each in written["warnings"]] == [
        "ConvergenceWarning", "RodliftWarning",
    ]  # fmt: skip
    of_the_search, of_the_fillage = (each["message"] for each in written["warnings"])
    assert of_the_search.endswith(
        "the simulator has no run of the pump: the tubing traverse stopped before the pump. "
        "What it reported at that fillage comes with the warnings of the simulation "
        "returned, which is that at 0.25, and the fillage of the point has no value (NaN)"
    )
    assert of_the_fillage == "the correlation of the tubing has no value for so much gas"


def test_a_measured_card_has_so_many_points_and_no_more() -> None:
    base = VALID_ROD_PUMP["rod_pump_diagnose"][0]
    longest = answered("rod_pump_diagnose", {**base, "card": a_card_of(MOST_CARD_POINTS)})
    assert longest["result"]["points"] == MOST_CARD_POINTS == 2000
    for each_with_its_unit in (False, True):
        longer = a_card_of(MOST_CARD_POINTS + 1, each_with_its_unit=each_with_its_unit)
        one_more = {**base, "card": longer}
        assert wrong_arguments("rod_pump_diagnose", one_more) == [
            ".card.position: must be valid by one of 2 schemas",
            ".card.load: must be valid by one of 2 schemas",
        ]
        assert refusal("rod_pump_diagnose", one_more) == (
            f"card.position: has {MOST_CARD_POINTS + 1} points, and the card of one call has "
            f"{MOST_CARD_POINTS} at most: give the card with fewer points, equally spaced in "
            "time over the cycle, or run the diagnosis from Python, where a card has more"
        )
    # The schema of the card says the same, in both forms of a column.
    assert INPUTS["rod_pump_diagnose"]["properties"]["card"]["$ref"] == "#/$defs/SurfaceCard"
    card = INPUTS["rod_pump_diagnose"]["$defs"]["SurfaceCard"]
    bounds = sorted(set(every(card, "maxItems")))
    assert bounds == [MOST_CARD_POINTS]
    assert sorted(set(every(card, "minItems"))) == [8]
    # The library reads a card of more points, which the description of the bound says.
    most_of_the_library = rodlift.case.__dict__["_CARD_POINTS"][1]
    assert MOST_CARD_POINTS < most_of_the_library == 25_000
    assert (
        f"A card has from 8 to {MOST_CARD_POINTS:,} points."
        in TOOLS["rod_pump_diagnose"].description
    )


def every(schema: Any, keyword: str) -> Iterator[Any]:
    """Every value of the keyword ``keyword`` in a schema, at any depth."""
    if isinstance(schema, dict):
        for name, each in schema.items():
            if name == keyword:
                yield each
            else:
                yield from every(each, keyword)
    elif isinstance(schema, list):
        for each in schema:
            yield from every(each, keyword)


def test_a_long_card_with_a_unit_for_each_point_is_told_the_form_that_holds_it() -> None:
    """Three values for a point: with the rod string of these tests, 1,661 points fit a call."""
    base = VALID_ROD_PUMP["rod_pump_diagnose"][0]
    shorter = {**base, "card": a_card_of(1661, each_with_its_unit=True)}
    assert _tools._count(shorter) == 9995
    assert answered("rod_pump_diagnose", shorter)["result"]["points"] == 1661
    one_more = {**base, "card": a_card_of(1662, each_with_its_unit=True)}
    assert refusal("rod_pump_diagnose", one_more).startswith(
        f"card.position: the arguments hold more than {MOST_VALUES} values"
    )
    longer = {**base, "card": a_card_of(MOST_CARD_POINTS, each_with_its_unit=True)}
    assert wrong_arguments("rod_pump_diagnose", longer) == []  # the schema counts no values
    assert _tools._count(longer) > MOST_VALUES
    assert refusal("rod_pump_diagnose", longer) == (
        f"card.position: the arguments hold more than {MOST_VALUES} values, which is the most "
        "that one call takes: give each column of the card as one object with the values and "
        "their unit, as {'value': [0.0, 0.1], 'unit': 'm'}, and not a unit with each point"
    )
    # In that form the same card is taken, and gives the same pump card.
    as_objects = {**base, "card": a_card_of(MOST_CARD_POINTS)}
    assert _tools._count(as_objects) < MOST_VALUES / 2
    assert answered("rod_pump_diagnose", as_objects)["status"] == "ok"
    # The advice is given where the card in that form fits the call, to the last value.
    room = MOST_VALUES - _tools._count(as_objects) - 2  # an object and a list hold the rest

    def with_more(count: int, card: dict[str, Any]) -> dict[str, Any]:
        return {**base, "card": card, "units": {"system": ["si"] * count}}

    assert _tools._count(with_more(room, as_objects["card"])) == MOST_VALUES
    assert refusal("rod_pump_diagnose", with_more(room, longer["card"])).startswith(
        f"card.position: the arguments hold more than {MOST_VALUES} values"
    )
    assert refusal("rod_pump_diagnose", with_more(room + 1, longer["card"])).startswith(
        f"the arguments of rod_pump_diagnose hold more than {MOST_VALUES} values"
    )
    # Arguments that are too many for another reason are refused as those of any tool,
    # whatever the form of their card: the card of these tests has a unit for each load.
    assert isinstance(base["card"]["load"], list)
    padded = {**base, "units": {"system": ["si"] * MOST_VALUES}}
    assert refusal("rod_pump_diagnose", padded) == (
        f"the arguments of rod_pump_diagnose hold more than {MOST_VALUES} values, which is "
        "the most that one call takes: every number, text, list and object counts"
    )


def test_a_card_of_too_few_points_is_refused_in_the_words_of_the_tool() -> None:
    """The library names the most points of a card of its own, which is not the bound here."""
    base = VALID_ROD_PUMP["rod_pump_diagnose"][0]
    for points in (0, 3, 7):
        short = a_card_of(8)
        short["position"] = quantity(short["position"]["value"][:points], "m")
        short["load"] = quantity(short["load"]["value"][:points], "kN")
        assert wrong_arguments("rod_pump_diagnose", {**base, "card": short}) != []
        assert refusal("rod_pump_diagnose", {**base, "card": short}) == (
            f"card.position: has {points} points, and a card has 8 at least: one whole cycle, "
            "at points equally spaced in time"
        )
    assert answered("rod_pump_diagnose", {**base, "card": a_card_of(8)})["result"]["points"] == 8
    # Columns of two lengths are refused by the reader, where both have the points of a card.
    uneven = a_card_of(16)
    uneven["load"] = quantity(uneven["load"]["value"][:9], "kN")
    assert refusal("rod_pump_diagnose", {**base, "card": uneven}) == (
        "card.position: position and load must have one value for each point of the card, "
        "got 16 positions and 9 loads"
    )


def test_the_designation_of_a_unit_has_so_many_characters_and_no_more() -> None:
    """A long run of spaces takes the library a time that grows with its square: it is not read."""
    longest = _tools._LONGEST_DESIGNATION
    assert longest == 40

    def spaced(length: int) -> str:
        designation = "C" + " " * (length - len(UNIT_DESIGNATION)) + UNIT_DESIGNATION[1:]
        assert len(designation) == length
        return designation

    plain = answered("rod_pump_design_checks", {**QUICK, "unit_rating": UNIT_DESIGNATION})
    spread = answered("rod_pump_design_checks", {**QUICK, "unit_rating": spaced(longest)})
    assert spread["result"]["pumping_unit"] == plain["result"]["pumping_unit"]
    for length in (longest + 1, 40_000):
        one_more = {**QUICK, "unit_rating": spaced(length)}
        assert wrong_arguments("rod_pump_design_checks", one_more) == []  # the schema has no length
        assert refusal("rod_pump_design_checks", one_more) == (
            f"unit_rating: has {length} characters, and the designation of a pumping unit, as "
            f"'C-228D-213-86', has {longest} at most"
        )
    described = INPUTS["rod_pump_design_checks"]["properties"]["unit_rating"]["description"]
    assert f"{longest} characters at most" in described


# --------------------------------------------------------------------------- #
# What these tools refuse, in their words
# --------------------------------------------------------------------------- #
BASES: Final[dict[str, dict[str, Any]]] = {
    "rod_pump_operating_point": A_POINT,
    "rod_pump_simulate": QUICK,
    "rod_pump_design_checks": QUICK,
    "rod_pump_diagnose": A_DIAGNOSIS,
    "pumping_unit_kinematics": {"pumping_unit": PUMPING_UNIT},
}
#: The quick well with a motion that is not a pumping unit, and with an air-balanced unit.
HARMONIC: Final[dict[str, Any]] = {
    **QUICK["rod_pump"],
    "motion": {
        "type": "SurfaceMotion.harmonic",
        "stroke_length": quantity(60.0, "in"),
        "strokes_per_minute": quantity(12.0, "1/min"),
    },
}
ON_AIR: Final[dict[str, Any]] = {
    **QUICK["rod_pump"],
    "motion": {**AIR_BALANCED, "strokes_per_minute": quantity(12.0, "1/min")},
}
WEIGHTS: Final[dict[str, Any]] = {
    "type": "CrankCounterbalance",
    "max_moment": quantity(30.0, "kN.m"),
}
FIT: Final = PLUNGER_FIT
A_RATING: Final[dict[str, Any]] = {
    "torque_rating": quantity(228_000.0, "in.lbf"),
    "structure_capacity": quantity(21_300.0, "lbf"),
    "max_stroke": quantity(86.0, "in"),
}
NO: Final = ...  # an argument, or a field, that is taken out
OF_THE_POINT: Final = (
    "fluid, well, inflow, rod_pump, options, damping_viscosity, pressure_below_pump, "
    "minimum_intake_pressure, plunger_clearance, plunger_length, slippage_method, "
    "slippage_viscosity, card_points and units"
)
OF_A_SIMULATION: Final = (
    "fluid, well, rod_pump, options, intake_pressure, damping_viscosity, discharge_pressure, "
    "fillage, card_points and units"
)
OF_THE_CHECKS: Final = (
    "fluid, well, rod_pump, options, intake_pressure, damping_viscosity, discharge_pressure, "
    "fillage, unit_rating, counterbalance, counterbalance_phase, structural_unbalance, "
    "tensile_strength, service_factor, goodman_method, derating, torque_points and units"
)
OF_A_DIAGNOSIS: Final = (
    "rods, card, discharge_pressure, wellhead_pressure, damping_factor, damping_coefficient, "
    "method, card_points and units"
)
NO_TORQUE: Final = "the gearbox torque is not computed"
NO_LINKAGE: Final = "rod_pump.motion is not a pumping unit, and the torque needs its linkage"
A_LETTER: Final = (
    "the geometry letter 'M' of the designation names the geometry 'class_iii', but the card "
    "was simulated with a unit of geometry 'class_i': the critical speed and the loads of one "
    "unit say nothing of the other"
)
#: The tool, what is changed in its valid call, the refusal, and whether the schema refuses too.
REFUSED: Final[list[tuple[str, dict[str, Any], str, bool]]] = [
    # A simulation at an intake pressure.
    (
        "rod_pump_simulate",
        {"rod_pump": NO},
        "rod_pump is missing: rod_pump_simulate needs fluid, well, rod_pump, intake_pressure "
        "and damping_viscosity",
        True,
    ),
    (
        "rod_pump_simulate",
        {"well": without(QUICK["well"], "wellhead_pressure")},
        "the well of the case has no wellhead_pressure, which the simulation of a rod pump needs",
        False,
    ),
    (
        "rod_pump_simulate",
        {"intake_pressure": quantity(-1.0, "bar")},
        "intake_pressure must be positive, got -100000.0",
        False,
    ),
    (
        "rod_pump_simulate",
        {"damping_viscosity": quantity(-1.0, "cP")},
        "damping_viscosity must be non-negative",
        False,
    ),
    (
        "rod_pump_simulate",
        {"options": {"points_per_cycle": 25_001}},
        "points_per_cycle must be between 2 and 25000, got 25001",
        False,
    ),
    (
        "rod_pump_simulate",
        {"options": {"points_per_cycle": 50}},
        "points_per_cycle = 50 is too small for this rod string and pumping speed: it needs at "
        "least 172 to divide the string into two grid cells (the default, "
        "default_points_per_cycle(), is far larger)",
        False,
    ),
    (
        "rod_pump_simulate",
        {"options": {"cycles": 0}},
        "cycles must be at least 1, got 0",
        False,
    ),
    (
        "rod_pump_simulate",
        {"fillage": 0.0},
        "fillage must be above 0 and at most 1, got 0.0",
        False,
    ),
    (
        "rod_pump_simulate",
        {"fillage": quantity(120.0, "%")},
        "fillage must be above 0 and at most 1, got 1.2",
        False,
    ),
    # Too small for the arithmetic of its gas: in the words of the library.
    (
        "rod_pump_simulate",
        {"fillage": 5e-324},
        "fillage = 5e-324 is beyond the numbers that the calculation holds, from 1e-30 to "
        "1e+30: check its value and its unit",
        False,
    ),
    (
        "rod_pump_simulate",
        {"fillage": quantity(1e-29, "%")},
        "fillage = 9.999999999999999e-32 is beyond the numbers that the calculation holds, "
        "from 1e-30 to 1e+30: check its value and its unit",
        False,
    ),
    # The gas of a fillage is taken at the intake pressure: one that is not a pressure is
    # refused by its own name, in the words of the library, and not by a property of the
    # fluid there. The check is the one of simulate(), which a tool reaches first.
    (
        "rod_pump_simulate",
        {"fillage": 0.5, "intake_pressure": quantity(0.0, "Pa")},
        "intake_pressure must be positive, got 0.0",
        False,
    ),
    (
        "rod_pump_simulate",
        {"fillage": 0.5, "intake_pressure": quantity(1e31, "Pa")},
        "intake_pressure = 1e+31 is beyond the numbers that the calculation holds, from 1e-30 "
        "to 1e+30: check its value and its unit",
        False,
    ),
    (
        "rod_pump_simulate",
        {"fillage": "half"},
        "fillage: must be a number, or a value with its unit, as {'value': 2.5, 'unit': '%'}, "
        "got 'half'",
        True,
    ),
    (
        "rod_pump_simulate",
        {"fillage": quantity(50.0, "psi")},
        "fillage.unit: must be a unit of fraction, one of 1, %, got 'psi', which is a unit of "
        "pressure, of pressure_difference and of stress",
        True,
    ),
    (
        "rod_pump_simulate",
        {"inflow": A_POINT["inflow"]},
        f"rod_pump_simulate has no argument 'inflow': it has {OF_A_SIMULATION}",
        True,
    ),
    (
        "rod_pump_simulate",
        {"plunger_clearance": FIT["plunger_clearance"]},
        f"rod_pump_simulate has no argument 'plunger_clearance': it has {OF_A_SIMULATION}",
        True,
    ),
    # An operating point.
    (
        "rod_pump_operating_point",
        {"inflow": NO},
        "inflow is missing: rod_pump_operating_point needs fluid, well, inflow, rod_pump and "
        "damping_viscosity",
        True,
    ),
    (
        "rod_pump_operating_point",
        {"slippage_method": "patterson_2007"},
        "slippage_method is given without plunger_clearance and plunger_length, which the "
        "slippage past the plunger needs",
        False,
    ),
    (
        "rod_pump_operating_point",
        {"slippage_viscosity": quantity(1.0, "cP")},
        "slippage_viscosity is given without plunger_clearance and plunger_length, which the "
        "slippage past the plunger needs",
        False,
    ),
    (
        "rod_pump_operating_point",
        {"slippage_method": "laminar", "slippage_viscosity": quantity(1.0, "cP")},
        "slippage_method and slippage_viscosity are given without plunger_clearance and "
        "plunger_length, which the slippage past the plunger needs",
        False,
    ),
    (
        "rod_pump_operating_point",
        {"plunger_clearance": FIT["plunger_clearance"]},
        "give both plunger_clearance and plunger_length, or neither",
        False,
    ),
    (
        "rod_pump_operating_point",
        {"plunger_length": FIT["plunger_length"]},
        "give both plunger_clearance and plunger_length, or neither",
        False,
    ),
    (
        "rod_pump_operating_point",
        {**FIT, "slippage_method": "paterson_2007"},
        "'paterson_2007' is not a method of the kind plunger_slippage: did you mean "
        "'patterson_2007'? there are patterson_2007, patterson_2000, robinson_reekstin, laminar",
        True,
    ),
    (
        "rod_pump_operating_point",
        {**FIT, "slippage_method": 7},
        "7 is not a method of the kind plunger_slippage: there are patterson_2007, "
        "patterson_2000, robinson_reekstin, laminar",
        True,
    ),
    (
        "rod_pump_operating_point",
        {"intake_pressure": quantity(10.0, "bar")},
        "rod_pump_operating_point has no argument 'intake_pressure': did you mean "
        f"'minimum_intake_pressure'? it has {OF_THE_POINT}",
        True,
    ),
    (
        "rod_pump_operating_point",
        {
            "inflow": {
                "type": "CompositeIPR",
                "reservoir_pressure": quantity(12.0, "bar"),
                "productivity_index": quantity(0.02, "m3/d/kPa"),
                "bubble_point": quantity(50.0, "bar"),
                "water_cut": 0.5,
            }
        },
        "the inflow curve has a water cut of 0.5 and the fluid one of 0.1: the two describe "
        "different wells. Give both the same",
        False,
    ),
    (
        "rod_pump_operating_point",
        {"minimum_intake_pressure": quantity(20.0, "bar")},
        "the reservoir pressure less pressure_below_pump is not above the minimum intake "
        "pressure: the well cannot produce",
        False,
    ),
    (
        "rod_pump_operating_point",
        {"pressure_below_pump": quantity(5.0, "psig")},
        "pressure_below_pump.unit: must be a unit of pressure_difference, one of Pa, kPa, MPa, "
        "bar, psi, kgf/cm2, got 'psig', which is a unit of pressure",
        True,
    ),
    # The checks: the fillage of their simulation, as that of a simulation.
    (
        "rod_pump_design_checks",
        {"fillage": 0.0},
        "fillage must be above 0 and at most 1, got 0.0",
        False,
    ),
    (
        "rod_pump_design_checks",
        {"fillage": 5e-324},
        "fillage = 5e-324 is beyond the numbers that the calculation holds, from 1e-30 to "
        "1e+30: check its value and its unit",
        False,
    ),
    (
        "rod_pump_design_checks",
        {"fillage": 0.5, "intake_pressure": quantity(0.0, "Pa")},
        "intake_pressure must be positive, got 0.0",
        False,
    ),
    (
        "rod_pump_design_checks",
        {"fillage": 0.5, "intake_pressure": quantity(1e31, "Pa")},
        "intake_pressure = 1e+31 is beyond the numbers that the calculation holds, from 1e-30 "
        "to 1e+30: check its value and its unit",
        False,
    ),
    (
        "rod_pump_design_checks",
        {"fillage": "half"},
        "fillage: must be a number, or a value with its unit, as {'value': 2.5, 'unit': '%'}, "
        "got 'half'",
        True,
    ),
    # The checks: what the torque needs.
    (
        "rod_pump_design_checks",
        {"rod_pump": HARMONIC, "torque_points": 5},
        f"torque_points is given and {NO_TORQUE}: {NO_LINKAGE}",
        False,
    ),
    (
        "rod_pump_design_checks",
        {
            "rod_pump": HARMONIC,
            "counterbalance": WEIGHTS,
            "structural_unbalance": quantity(1.0, "kN"),
        },
        f"counterbalance and structural_unbalance are given and {NO_TORQUE}: {NO_LINKAGE}",
        False,
    ),
    (
        "rod_pump_design_checks",
        {"rod_pump": ON_AIR, "counterbalance_phase": quantity(5.0, "deg")},
        f"counterbalance_phase is given and {NO_TORQUE}: the torque of an air-balanced unit "
        "needs counterbalance, an AirCounterbalance, and has no optimum here",
        False,
    ),
    (
        "rod_pump_design_checks",
        {"rod_pump": ON_AIR, "torque_points": 5},
        f"torque_points is given and {NO_TORQUE}: the torque of an air-balanced unit needs "
        "counterbalance, an AirCounterbalance, and has no optimum here",
        False,
    ),
    (
        "rod_pump_design_checks",
        {
            "rod_pump": ON_AIR,
            "counterbalance": AIR_CYLINDER,
            "structural_unbalance": quantity(1.0, "kN"),
        },
        "structural_unbalance is given for an air-balanced unit, which does not use it: the "
        "unbalance_pressure of its counterbalance plays that part",
        False,
    ),
    (
        "rod_pump_design_checks",
        {"rod_pump": ON_AIR, "counterbalance": WEIGHTS},
        "air-balanced units need an AirCounterbalance, other units a CrankCounterbalance",
        False,
    ),
    (
        "rod_pump_design_checks",
        {"counterbalance": AIR_CYLINDER},
        "air-balanced units need an AirCounterbalance, other units a CrankCounterbalance",
        False,
    ),
    (
        "rod_pump_design_checks",
        {"counterbalance": WEIGHTS, "counterbalance_phase": quantity(5.0, "deg")},
        "counterbalance_phase is the phase of the optimum counterweights: not with "
        "counterbalance, which has its own",
        False,
    ),
    (
        "rod_pump_design_checks",
        {"counterbalance": without(WEIGHTS, "type")},
        "counterbalance.type: is missing: it says what the fields describe, one of "
        "CrankCounterbalance and AirCounterbalance",
        True,
    ),
    (
        "rod_pump_design_checks",
        {"counterbalance": {**WEIGHTS, "type": "Counterweights"}},
        "counterbalance.type: must be one of CrankCounterbalance and AirCounterbalance, got "
        "'Counterweights'",
        True,
    ),
    (
        "rod_pump_design_checks",
        {"counterbalance": {**WEIGHTS, "max_moment": 30_000.0}},
        "counterbalance.max_moment: must be a value with its unit, as {'value': 2.5, 'unit': "
        "'kN.m'}, got 30000.0",
        True,
    ),
    # The checks: the ratings of the unit.
    (
        "rod_pump_design_checks",
        {"unit_rating": "C-228-213"},
        "unit_rating: cannot read pumping-unit designation 'C-228-213' (e.g. 'C-228D-213-86')",
        False,
    ),
    (
        "rod_pump_design_checks",
        {"unit_rating": "X-228D-213-86"},
        "unit_rating: unknown geometry letter 'X'; valid: B, C, A, M, RM",
        False,
    ),
    (
        "rod_pump_design_checks",
        {"unit_rating": 228},
        "unit_rating: must be the API designation of the unit as text, as 'C-228D-213-86', or "
        "an object with its ratings, got 228",
        True,
    ),
    (
        "rod_pump_design_checks",
        {"unit_rating": ["C-228D-213-86"]},
        "unit_rating: must be the API designation of the unit as text, as 'C-228D-213-86', or "
        "an object with its ratings, got ['C-228D-213-86']",
        True,
    ),
    (
        "rod_pump_design_checks",
        {"unit_rating": without(A_RATING, "structure_capacity", "max_stroke")},
        "unit_rating: structure_capacity and max_stroke are missing: UnitRating needs "
        "torque_rating, structure_capacity and max_stroke",
        True,
    ),
    (
        "rod_pump_design_checks",
        {"unit_rating": {**A_RATING, "torque_rating": 25_000.0}},
        "unit_rating.torque_rating: must be a value with its unit, as {'value': 2.5, 'unit': "
        "'kN.m'}, got 25000.0",
        True,
    ),
    ("rod_pump_design_checks", {"unit_rating": "M-228D-213-86"}, A_LETTER, False),
    (
        "rod_pump_design_checks",
        {"unit_rating": {**A_RATING, "geometry_letter": "M"}},
        A_LETTER,
        False,
    ),
    # The checks: the rods.
    (
        "rod_pump_design_checks",
        {"service_factor": 0},
        "service_factor must be positive, got 0.0",
        False,
    ),
    (
        "rod_pump_design_checks",
        {"service_factor": -0.5},
        "service_factor must be positive, got -0.5",
        False,
    ),
    (
        "rod_pump_design_checks",
        {"service_factor": "0.9"},
        "service_factor: must be a number, got '0.9'",
        True,
    ),
    (
        "rod_pump_design_checks",
        {"service_factor": True},
        "service_factor: must be a number, got true",
        True,
    ),
    (
        "rod_pump_design_checks",
        {"service_factor": 10**400},
        "service_factor: must be a number that a float holds, got "
        "100000000000000000...0000000000000000000",
        False,
    ),
    (
        "rod_pump_design_checks",
        {"service_factor": quantity(90.0, "%")},
        "service_factor: must be a number, got {'unit': '%', 'value': 90.0}",
        True,
    ),
    ("rod_pump_design_checks", {"derating": 1.5}, "derating factors must be in (0, 1]", False),
    ("rod_pump_design_checks", {"derating": 0.0}, "derating must be positive, got 0.0", False),
    (
        "rod_pump_design_checks",
        {"tensile_strength": quantity(0.0, "psi")},
        "tensile_strength must be positive, got 0.0",
        False,
    ),
    (
        "rod_pump_design_checks",
        {"tensile_strength": 115_000.0},
        "tensile_strength: must be a value with its unit, as {'value': 2.5, 'unit': 'MPa'}, "
        "got 115000.0",
        True,
    ),
    (
        "rod_pump_design_checks",
        {"goodman_method": "goodman"},
        "'goodman' is not a method of the kind allowable_rod_stress: there are api, "
        "high_strength, premium_connection",
        True,
    ),
    (
        "rod_pump_design_checks",
        {"method": "api"},
        "rod_pump_design_checks has no argument 'method': did you mean 'goodman_method'? it "
        f"has {OF_THE_CHECKS}",
        True,
    ),
    # The diagnosis of a card.
    (
        "rod_pump_diagnose",
        {"card": without(A_CARD, "strokes_per_minute")},
        "card: strokes_per_minute is missing: SurfaceCard needs position, load and "
        "strokes_per_minute",
        True,
    ),
    (
        "rod_pump_diagnose",
        {"card": {**A_CARD, "load": [30.0, 45.0, 50.0, 52.0, 50.0, 35.0, 30.0, 29.0]}},
        "card.load[0]: must be a value with its unit, as {'value': 2.5, 'unit': 'kN'}, got 30.0",
        True,
    ),
    (
        "rod_pump_diagnose",
        {"damping_factor": 0.1, "damping_coefficient": quantity(0.3, "1/s")},
        "give damping_factor or damping_coefficient: one of the two, not both",
        False,
    ),
    ("rod_pump_diagnose", {"damping_factor": -0.1}, "damping must be non-negative", False),
    (
        "rod_pump_diagnose",
        {"damping_factor": "0.1"},
        "damping_factor: must be a number, got '0.1'",
        True,
    ),
    (
        "rod_pump_diagnose",
        {"method": "finite_diference"},
        "'finite_diference' is not a method of the kind pump_card: did you mean "
        "'finite_difference'? there are finite_difference, fourier",
        True,
    ),
    (
        "rod_pump_diagnose",
        {"discharge_pressure": NO},
        "discharge_pressure is missing: rod_pump_diagnose needs rods, card and discharge_pressure",
        True,
    ),
    (
        "rod_pump_diagnose",
        {"fluid": PUMPED["fluid"]},
        f"rod_pump_diagnose has no argument 'fluid': it has {OF_A_DIAGNOSIS}",
        True,
    ),
    # The kinematics of a unit.
    (
        "pumping_unit_kinematics",
        {"pumping_unit": {**PUMPING_UNIT, "geometry": "class_ii"}},
        "pumping_unit: unknown geometry 'class_ii'; valid: class_i, class_iii, air_balanced",
        True,
    ),
    (
        "pumping_unit_kinematics",
        {"pumping_unit": without(PUMPING_UNIT, "a")},
        "pumping_unit: a is missing: PumpingUnit needs geometry, a, c, p, r, k, i and "
        "strokes_per_minute",
        True,
    ),
    (
        "pumping_unit_kinematics",
        {"pumping_unit": {**PUMPING_UNIT, "r": quantity(300.0, "in")}},
        "pumping_unit: these dimensions do not form a linkage in which the crank turns fully",
        False,
    ),
    (
        "pumping_unit_kinematics",
        {"pumping_unit": {**PUMPING_UNIT, "strokes_per_minute": quantity(0.0, "1/min")}},
        "pumping_unit.strokes_per_minute: strokes_per_minute must be positive, got 0.0",
        False,
    ),
    (
        "pumping_unit_kinematics",
        {"strokes_per_minute": quantity(8.0, "1/min")},
        "pumping_unit_kinematics has no argument 'strokes_per_minute': it has pumping_unit, "
        "cycle_points and units",
        True,
    ),
    (
        "pumping_unit_kinematics",
        {"pumping_unit": NO},
        "pumping_unit is missing: pumping_unit_kinematics needs pumping_unit",
        True,
    ),
]


@pytest.mark.parametrize(
    ("name", "changes", "said", "by_the_schema"),
    REFUSED,
    ids=[f"{name}-{index}" for index, (name, *_) in enumerate(REFUSED)],
)
def test_what_a_tool_refuses_it_refuses_in_these_words(
    name: str, changes: dict[str, Any], said: str, by_the_schema: bool
) -> None:
    """Whether the schema refuses them too is said for each: the tool is the one that refuses."""
    arguments = {key: each for key, each in {**BASES[name], **changes}.items() if each is not NO}
    assert refusal(name, arguments) == said
    assert bool(wrong_arguments(name, arguments)) is by_the_schema
    assert len(said) <= 500  # no refusal repeats a long argument


def test_every_tool_of_the_rod_pump_has_refusals_in_this_table() -> None:
    assert {name for name, *_ in REFUSED} == set(ROD_PUMP_TOOLS)
    # The names that these refusals list are those of the tools.
    for name, listed_ in (
        ("rod_pump_operating_point", OF_THE_POINT),
        ("rod_pump_simulate", OF_A_SIMULATION),
        ("rod_pump_design_checks", OF_THE_CHECKS),
        ("rod_pump_diagnose", OF_A_DIAGNOSIS),
    ):
        names = [each.name for each in TOOLS[name].arguments]
        assert listed_ == ", ".join(names) + " and units"


@pytest.mark.parametrize("name", SIMULATING)
def test_a_correlation_of_the_tubing_that_is_not_one_is_refused_with_those_that_are(
    name: str,
) -> None:
    """The library reads the name only where it traverses the tubing, and repeats all of it."""
    base = VALID_ROD_PUMP[name][0]
    known = ", ".join(KINDS["pressure_gradient"].names)
    wrong = {**base, "options": {**base["options"], "tubing_correlation": "begs_brill"}}
    assert wrong_arguments(name, wrong) == []  # a text, to the schema
    said = (
        "options.tubing_correlation: 'begs_brill' is not a method of the kind "
        f"pressure_gradient: did you mean 'beggs_brill'? there are {known}"
    )
    assert refusal(name, wrong) == said
    if name != "rod_pump_operating_point":
        # With the discharge pressure given the tubing is not traversed: refused all the same.
        assert refusal(name, {**wrong, "discharge_pressure": quantity(30.0, "bar")}) == said
    # A long name is shown up to a length.
    long = {**base, "options": {**base["options"], "tubing_correlation": "x" * 5000}}
    assert refusal(name, long) == (
        f"options.tubing_correlation: '{'x' * 27}...{'x' * 28}' is not a method of the kind "
        f"pressure_gradient: there are {known}"
    )


def handed_on(state: FlowState) -> GradientResult:
    """Beggs and Brill, as a function that the package does not know."""
    return get_correlation("beggs_brill")(state)


def test_a_correlation_that_a_program_registered_is_not_one_of_the_tools() -> None:
    """The tools take the methods of the catalogue, which the tool ``methods`` describes."""
    of_the_tubing = {**QUICK, "options": {**QUICK["options"], "tubing_correlation": "users_own"}}
    of_a_traverse = {**VALID_FLOW["pressure_traverse"][0], "method": "users_own"}
    register_correlation("users_own", handed_on)
    try:
        assert "users_own" in available_correlations()
        assert refusal("rod_pump_simulate", of_the_tubing).startswith(
            "options.tubing_correlation: 'users_own' is not a method of the kind "
            "pressure_gradient: "
        )
        assert refusal("pressure_traverse", of_a_traverse).startswith(
            "'users_own' is not a method of the kind pressure_gradient: "
        )
    finally:
        unregister_correlation("users_own")
    assert "users_own" not in available_correlations()


def test_a_traverse_that_stops_before_the_pump_is_a_refusal_with_the_place() -> None:
    """Without a discharge pressure there is no simulation: the library refuses, and says where."""
    vacuum = {**QUICK, "well": {**QUICK["well"], "wellhead_pressure": quantity(3.0, "Pa")}}
    for name in ("rod_pump_simulate", "rod_pump_design_checks"):
        assert refusal(name, vacuum) == (
            "the tubing traverse from the wellhead stopped before the pump (status "
            "'critical_flow', 0 m of 300 m, at 3 Pa): there is no discharge pressure for this "
            "rate and wellhead pressure"
        )
    # With the discharge pressure given, the tubing is not traversed.
    given_ = {**vacuum, "discharge_pressure": quantity(30.0, "bar")}
    assert answered("rod_pump_simulate", given_)["status"] == "ok"


# --------------------------------------------------------------------------- #
# What the library reports through these tools
# --------------------------------------------------------------------------- #
def said_by(written: dict[str, Any]) -> list[tuple[str, str]]:
    return [(each["category"], each["message"]) for each in written["warnings"]]


def test_an_intake_pressure_above_the_discharge_pressure_is_reported() -> None:
    above = {**AT_4_MPA, "intake_pressure": quantity(14.0, "MPa")}
    written = answered("rod_pump_simulate", above)
    assert written["status"] == "ok"  # of the simulation: the well flows, and the pump runs
    [(category, message)] = said_by(written)
    assert category == "SimulationWarning"
    discharge = written["result"]["discharge_pressure"]["value"]
    assert message == (
        f"pump intake pressure (1.4e+07 Pa) is not below the discharge pressure "
        f"({discharge:.4g} Pa): the well would flow without the pump"
    )
    # The checks of the same cycle say the same.
    assert said_by(answered("rod_pump_design_checks", above)) == [(category, message)]


def test_rods_that_float_in_a_viscous_fluid_are_reported() -> None:
    thick = {**AT_4_MPA, "damping_viscosity": quantity(5.0, "Pa.s")}
    written = answered("rod_pump_simulate", thick)
    assert said_by(written) == [
        (
            "SimulationWarning",
            "the polished-rod load becomes negative (rod string in compression at the "
            "surface, e.g. rod float with a viscous fluid)",
        )
    ]
    assert written["result"]["minimum_polished_rod_load"]["value"] < 0.0
    # The rods of that cycle are in compression, which their check says section by section.
    checked = answered("rod_pump_design_checks", thick)["result"]["rod_string"]
    assert checked["in_compression"] == [True, True]
    assert checked["ok"] is False


def test_a_unit_that_looks_like_another_is_reported_by_each_place_that_reads_it() -> None:
    """A pressure of some pascals: psi or bar were meant, and the answer has the question."""
    low = {**QUICK, "intake_pressure": quantity(145.0, "Pa")}
    written = answered("rod_pump_simulate", low)
    assert said_by(written)[:2] == [
        (
            "UnitsWarning",
            f"{name} = 145 Pa is outside 5000-1e+09 Pa; rodlift expects absolute pressure in "
            "pascal (did you pass psi or bar?)",
        )
        for name in ("intake_pressure", "pressure")
    ]
    # In a search it is said once, of the argument, and not at each of its simulations.
    searched = answered(
        "rod_pump_operating_point", {**A_POINT, "minimum_intake_pressure": quantity(15.0, "Pa")}
    )
    assert said_by(searched) == [
        (
            "UnitsWarning",
            "minimum_intake_pressure = 15 Pa is outside 5000-1e+09 Pa; rodlift expects "
            "absolute pressure in pascal (did you pass psi or bar?)",
        )
    ]


def test_the_warnings_of_a_search_are_those_of_the_simulation_that_it_returns() -> None:
    """The simulations on the way are not the point: what they report is left out."""
    found = the_point()
    on_the_way = [each for each in found.diagnostics if "does not pump" in each.message]
    assert len(on_the_way) == 1  # at the lowest intake pressure, where this pump is gas locked
    assert the_pumped_well()["warnings"] == []
    with collect() as said:
        again = the_simulation(at_the_point())
    assert again.status == "ok"
    assert said == []


@pytest.mark.parametrize(
    ("turns", "said"),
    [
        (1.0, None),
        (
            0.9,
            "the surface card is not one whole cycle: its last point does not lead back to its "
            "first. The position and the speed of the polished rod jump between them by what a "
            "harmonic motion of the same stroke covers in about 9.1 % of a cycle. The card is "
            "taken as periodic, so a part of a cycle that is missing or repeated can put an "
            "error of a large part of the fluid load into the pump card. Give one whole cycle, "
            "without its first point repeated at the end",
        ),
        (
            2.0,
            "the surface card holds more than one pumping cycle: the polished rod rises and "
            "falls about 2 times in it, and the card is taken as one cycle of 7.5 s (60 / "
            "strokes_per_minute). Give one cycle of it",
        ),
    ],
)
def test_a_card_that_is_not_one_whole_cycle_is_reported(turns: float, said: str | None) -> None:
    angle = [2.0 * math.pi * turns * point / 100 for point in range(100)]
    card = {
        "position": quantity([1.0 - math.cos(each) for each in angle], "m"),
        "load": quantity([40.0 + 12.0 * math.sin(each) for each in angle], "kN"),
        "strokes_per_minute": quantity(8.0, "1/min"),
    }
    written = answered("rod_pump_diagnose", {**A_DIAGNOSIS, "card": card})
    assert written["status"] == "ok"
    assert said_by(written) == ([] if said is None else [("SimulationWarning", said)])


def test_what_the_parts_report_when_they_are_read_comes_before_what_the_calculation_reports(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The order of an answer: the parts as they are read, then the calculation, each once."""
    real = rodlift.rodpump.simulate

    def telling(*args: Any, **kwargs: Any) -> RodPumpResult:
        report("the pump of this well is checked", RodliftWarning)
        report("temperature = 70 K is outside 200-700 K", UnitsWarning)
        found: RodPumpResult = real(*args, **kwargs)
        return found

    monkeypatch.setattr(rodlift.rodpump, "simulate", telling)
    cold = {**AT_4_MPA, "discharge_pressure": quantity(11.0, "MPa")}
    cold["well"] = {**AT_4_MPA["well"], "surface_temperature": quantity(25.0, "K")}
    written = answered("rod_pump_simulate", cold)
    assert said_by(written) == [
        (
            "UnitsWarning",
            "surface_temperature = 25 K is outside 200-700 K; rodlift expects temperature in "
            "kelvin (did you pass °C or °F?)",
        ),
        ("RodliftWarning", "the pump of this well is checked"),
        ("UnitsWarning", "temperature = 70 K is outside 200-700 K"),
    ]


def test_what_is_not_a_card_is_refused_by_the_reader_of_a_card() -> None:
    """The bound on its points reads lists alone, and leaves the rest to the reader."""
    for wrong, said in (
        ([1, 2, 3], "card: must be a mapping with the fields of a SurfaceCard, got [1, 2, 3]"),
        (
            {**A_CARD, "position": 3.0},
            "card.position: must be numbers with their unit, as {'value': [...], 'unit': ...}, "
            "got 3.0",
        ),
        (
            {**A_CARD, "position": {"value": 3.0, "unit": "m"}},
            "card.position.value: must be a list of numbers, got 3.0",
        ),
        (
            {**A_CARD, "position": "0,1,2"},
            "card.position: must be numbers with their unit, as {'value': [...], 'unit': ...}, "
            "got '0,1,2'",
        ),
        (
            without(A_CARD, "load"),
            "card: load is missing: SurfaceCard needs position, load and strokes_per_minute",
        ),
    ):
        asked = {**A_DIAGNOSIS, "card": wrong}
        assert wrong_arguments("rod_pump_diagnose", asked) != []
        assert refusal("rod_pump_diagnose", asked) == said


@pytest.mark.parametrize(
    ("name", "argument"),
    [
        ("rod_pump_design_checks", "service_factor"),
        ("rod_pump_design_checks", "derating"),
        ("rod_pump_diagnose", "damping_factor"),
    ],
)
def test_a_number_without_a_unit_is_a_finite_number_and_nothing_else(
    name: str, argument: str
) -> None:
    base = BASES[name]
    for whole in (1, 0.5):  # a whole number is a number
        written = answered(name, {**base, argument: whole})
        assert written["inputs"][argument] == float(whole)
        assert isinstance(written["inputs"][argument], float)
    for wrong, shown in (("0.9", "'0.9'"), (True, "true"), ([0.9], "[0.9]")):
        assert wrong_arguments(name, {**base, argument: wrong}) != []
        assert refusal(name, {**base, argument: wrong}) == (
            f"{argument}: must be a number, got {shown}"
        )
    # What some programs write for a number that is none: Python reads them from JSON.
    for no_number in (math.nan, math.inf, -math.inf):
        assert refusal(name, {**base, argument: no_number}) == (
            f"{argument}: data hold finite numbers, neither NaN nor infinity, got {no_number}"
        )
    assert refusal(name, {**base, argument: 10**400}) == (
        f"{argument}: must be a number that a float holds, got "
        "100000000000000000...0000000000000000000"
    )
    assert refusal(name, {**base, argument: None}) == (
        f"{argument}: must not be null: an argument that is not given is left out"
    )
    assert INPUTS[name]["properties"][argument]["type"] == "number"


def test_the_reader_of_a_number_without_a_unit_gives_a_float() -> None:
    assert read_number(3, "factor") == 3.0
    assert isinstance(read_number(3, "factor"), float)
    assert read_number(0.65, "factor") == 0.65
    with pytest.raises(InvalidInputError, match=r"^factor: must be a number, got '3'$"):
        read_number("3", "factor")


# --------------------------------------------------------------------------- #
# Any unit, any card and any pump of a well, in any units
# --------------------------------------------------------------------------- #
def the_same(
    name: str, arguments: dict[str, Any], direct: Callable[[], Answer], shown: Units
) -> dict[str, Any] | None:
    """The answer of the tool, which is that of the calculation: or the refusal of both.

    ``direct`` builds the parts from what ``to_si`` makes of the data, and calls the
    calculation that the command line is to run.
    """
    assert wrong_arguments(name, arguments) == []
    met: list[Diagnostic] = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # of NumPy: both answers list it
        with arithmetic(met), collect() as said:  # what the parts report when built
            try:
                found: Answer | InvalidInputError = direct()
            except InvalidInputError as error:
                found = error
        if isinstance(found, InvalidInputError):
            assert refusal(name, arguments) == str(found)
            return None
        written = call(name, arguments)
    expected = Answer(
        found.command,
        found.result,
        status=found.status,
        message=found.message,
        inputs=found.inputs,
        methods=found.methods,
        warnings=distinct([*said, *found.warnings, *met]),
    )
    assert written == written_as_given(expected, shown, arguments)
    assert wrong_answer(name, written) == []
    assert written["status"] in TOOLS[name].statuses
    assert json.loads(text_of(written)) == written
    assert number_of_bytes(written) < MOST_TOKENS
    return written


def given_those(arguments: dict[str, Any], **optional: Any) -> dict[str, Any]:
    """The arguments with those of ``optional`` that are given."""
    return {**arguments, **{name: each for name, each in optional.items() if each is not None}}


@settings(max_examples=60, deadline=None)
@given(
    data=st.data(),
    unit=STRATEGIES["PumpingUnit"],
    points=st.none() | st.integers(2, MOST_POINTS),
    units_=shown_units("pumping_unit_kinematics"),
)
def test_any_unit_in_any_units_moves_as_the_calculation_says(
    data: st.DataObject,
    unit: PumpingUnit,
    points: int | None,
    units_: tuple[dict[str, str] | None, Units],
) -> None:
    unit_given, unit_in_si = with_units(unit.to_dict(), data.draw, "PumpingUnit")
    arguments = given_those({"pumping_unit": unit_given}, cycle_points=points, units=units_[0])
    written = the_same(
        "pumping_unit_kinematics",
        arguments,
        lambda: pumping_unit_kinematics(PumpingUnit.from_dict(unit_in_si), cycle_points=points),
        units_[1],
    )
    assert written is not None
    assert written["status"] == "ok"
    assert ("cycle" in written["result"]) == (points is not None)


@settings(max_examples=60, deadline=None)
@given(
    data=st.data(),
    rods=STRATEGIES["RodString"],
    card=STRATEGIES["SurfaceCard"],
    discharge=numbers(1.0e6, 3.0e7),
    wellhead=st.none() | numbers(1.0e5, 3.0e6),
    damping=st.none()
    | st.tuples(st.just("damping_factor"), numbers(0.0, 1.0))
    | st.tuples(st.just("damping_coefficient"), numbers(0.0, 2.0)),
    method=st.none() | st.sampled_from(KINDS["pump_card"].names),
    points=st.none() | st.integers(2, MOST_POINTS),
    units_=shown_units("rod_pump_diagnose"),
)
def test_any_card_in_any_units_is_diagnosed_as_the_calculation_does(
    data: st.DataObject,
    rods: RodString,
    card: SurfaceCard,
    discharge: float,
    wellhead: float | None,
    damping: tuple[str, float] | None,
    method: str | None,
    points: int | None,
    units_: tuple[dict[str, str] | None, Units],
) -> None:
    """A card of any numbers: what the library says of it, the tool says in the same words."""
    rods_given, rods_in_si = with_units(rods.to_dict(), data.draw, "RodString")
    card_given, card_in_si = with_units(card.to_dict(), data.draw, "SurfaceCard")
    discharge_given, discharge_in_si = quantity_in(data.draw, discharge, "pressure")
    arguments: dict[str, Any] = {
        "rods": rods_given,
        "card": card_given,
        "discharge_pressure": discharge_given,
    }
    beside: dict[str, Any] = {"discharge_pressure": discharge_in_si}
    if wellhead is not None:
        arguments["wellhead_pressure"], beside["wellhead_pressure"] = quantity_in(
            data.draw, wellhead, "pressure"
        )
    if damping is not None and damping[0] == "damping_factor":
        arguments["damping_factor"] = beside["damping_factor"] = damping[1]
    elif damping is not None:
        arguments["damping_coefficient"], beside["damping_coefficient"] = quantity_in(
            data.draw, damping[1], "damping_coefficient"
        )
    arguments = given_those(arguments, method=method, card_points=points, units=units_[0])
    written = the_same(
        "rod_pump_diagnose",
        arguments,
        lambda: rod_pump_diagnose(
            RodString.from_dict(rods_in_si),
            SurfaceCard.from_dict(card_in_si),
            **beside,
            method=method,
            card_points=points,
        ),
        units_[1],
    )
    if written is not None:
        assert written["result"]["points"] == len(card.position)
        assert ("card" in written["result"]) == (points is not None)


#: The quick well of these tests as a case writes it, in SI: the rod pump without its fluid.
QUICK_WRITTEN: Final[dict[str, Any]] = case_of(QUICK).to_dict()
PARTS_OF_A_PUMP: Final = {
    "rods": "RodString",
    "tubing": "Tubing",
    "pump": "Pump",
    "motion": "PolishedRodMotion",
}


def a_quick_well(
    data: st.DataObject, options: dict[str, Any] | None, inflow: LinearIPR | None = None
) -> tuple[dict[str, Any], Callable[[], Case]]:
    """The parts of the quick well in units that are drawn, and the case that they describe."""
    arguments: dict[str, Any] = {"rod_pump": {}}
    in_si: dict[str, Any] = {"rod_pump": {}}
    arguments["fluid"], in_si["fluid"] = with_units(QUICK_WRITTEN["fluid"], data.draw)
    arguments["well"], in_si["well"] = with_units(QUICK_WRITTEN["well"], data.draw, "Well")
    for name, definition in PARTS_OF_A_PUMP.items():
        arguments["rod_pump"][name], in_si["rod_pump"][name] = with_units(
            QUICK_WRITTEN["rod_pump"][name], data.draw, definition
        )
    if inflow is not None:
        inflow_given, inflow_in_si = with_units(inflow.to_dict(), data.draw, "LinearIPR")
        arguments["inflow"] = {"type": "LinearIPR", **inflow_given}
        in_si["inflow"] = {"type": "LinearIPR", **inflow_in_si}
    if options is not None:
        arguments["options"] = in_si["options"] = options
    return arguments, lambda: Case(**_read_parts(in_si))


GRIDS: Final = st.none() | st.fixed_dictionaries(
    {"points_per_cycle": st.sampled_from([200, 240, 300])},
    optional={"cycles": st.integers(1, 6)},
)


@settings(max_examples=40, deadline=None)
@given(
    data=st.data(),
    options=GRIDS,
    intake=numbers(1.0e5, 4.0e6),
    damping=numbers(0.0, 0.02),
    discharge=st.none() | numbers(2.0e6, 6.0e6),
    points=st.none() | st.integers(2, MOST_POINTS),
    units_=shown_units("rod_pump_simulate"),
)
def test_any_simulation_in_any_units_is_what_the_calculation_gives(
    data: st.DataObject,
    options: dict[str, Any] | None,
    intake: float,
    damping: float,
    discharge: float | None,
    points: int | None,
    units_: tuple[dict[str, str] | None, Units],
) -> None:
    arguments, case = a_quick_well(data, options)
    beside: dict[str, Any] = {}
    arguments["intake_pressure"], beside["intake_pressure"] = quantity_in(
        data.draw, intake, "pressure"
    )
    arguments["damping_viscosity"], beside["damping_viscosity"] = quantity_in(
        data.draw, damping, "viscosity"
    )
    if discharge is not None:
        arguments["discharge_pressure"], beside["discharge_pressure"] = quantity_in(
            data.draw, discharge, "pressure"
        )
    arguments = given_those(arguments, card_points=points, units=units_[0])
    written = the_same(
        "rod_pump_simulate",
        arguments,
        lambda: rod_pump_simulate(case(), **beside, card_points=points),
        units_[1],
    )
    if written is not None and written["result"] is not None:
        assert ("cards" in written["result"]) == (points is not None)


DESIGNATIONS: Final = (
    "C-228D-213-86",
    "C-160D-173-64",
    "B-80D-119-54",
    "228D-213-86",
    "RM-228D-213-86",
    "M-320D-256-120",
    "A-228D-213-86",
    "C 228D-213-86",
)


@settings(max_examples=40, deadline=None)
@given(
    data=st.data(),
    options=GRIDS,
    intake=numbers(1.0e5, 4.0e6),
    damping=numbers(0.0, 0.02),
    rating=st.none() | st.sampled_from(DESIGNATIONS) | STRATEGIES["UnitRating"],
    balance=st.none() | STRATEGIES["CrankCounterbalance"] | STRATEGIES["AirCounterbalance"],
    phase=st.none() | numbers(-0.5, 0.5),
    unbalance=st.none() | numbers(-5.0e3, 5.0e3),
    strength=st.none() | numbers(4.0e8, 1.0e9),
    service=st.none() | numbers(0.5, 1.0),
    goodman=st.none() | st.sampled_from(KINDS["allowable_rod_stress"].names),
    derating=st.none() | numbers(0.5, 1.0),
    points=st.none() | st.integers(2, MOST_POINTS),
    units_=shown_units("rod_pump_design_checks"),
)
def test_any_checks_in_any_units_are_what_the_calculation_gives(
    data: st.DataObject,
    options: dict[str, Any] | None,
    intake: float,
    damping: float,
    rating: str | UnitRating | None,
    balance: CrankCounterbalance | AirCounterbalance | None,
    phase: float | None,
    unbalance: float | None,
    strength: float | None,
    service: float | None,
    goodman: str | None,
    derating: float | None,
    points: int | None,
    units_: tuple[dict[str, str] | None, Units],
) -> None:
    """Whatever is asked together: the checks of the calculation, or its refusal."""
    arguments, case = a_quick_well(data, options)
    beside: dict[str, Any] = {}
    for name, number, kind in (
        ("intake_pressure", intake, "pressure"),
        ("damping_viscosity", damping, "viscosity"),
        ("counterbalance_phase", phase, "angle"),
        ("structural_unbalance", unbalance, "force"),
        ("tensile_strength", strength, "stress"),
    ):
        if number is not None:
            arguments[name], beside[name] = quantity_in(data.draw, number, kind)
    if isinstance(rating, str):
        arguments["unit_rating"] = beside["unit_rating"] = rating
    elif rating is not None:
        arguments["unit_rating"], rating_in_si = with_units(
            rating.to_dict(), data.draw, "UnitRating"
        )
        beside["unit_rating"] = UnitRating.from_dict(rating_in_si)
    if balance is not None:
        balance_given, balance_in_si = with_units(
            balance.to_dict(), data.draw, type(balance).__name__
        )
        arguments["counterbalance"] = {"type": type(balance).__name__, **balance_given}
        beside["counterbalance"] = type(balance).from_dict(balance_in_si)
    plain: dict[str, Any] = {
        "service_factor": service,
        "goodman_method": goodman,
        "derating": derating,
    }
    arguments = given_those(arguments, **plain, torque_points=points, units=units_[0])
    written = the_same(
        "rod_pump_design_checks",
        arguments,
        lambda: rod_pump_design_checks(case(), **beside, **plain, torque_points=points),
        units_[1],
    )
    if written is not None and written["result"] is not None:
        assert ("pumping_unit" in written["result"]) == (rating is not None)


@settings(max_examples=10, deadline=None)
@given(
    data=st.data(),
    inflow=st.builds(
        LinearIPR,
        reservoir_pressure=numbers(0.8e6, 2.5e6),
        productivity_index=numbers(5.0e-11, 6.0e-10),
    ),
    damping=numbers(0.0, 0.02),
    below=st.none() | numbers(0.0, 2.0e5),
    lowest=st.none() | numbers(1.0e5, 5.0e5),
    fit=st.booleans(),
    slippage=st.none() | st.sampled_from(KINDS["plunger_slippage"].names),
    thin=st.none() | numbers(1.0e-4, 1.0e-2),
    points=st.none() | st.integers(2, MOST_POINTS),
    units_=shown_units("rod_pump_operating_point"),
)
def test_any_operating_point_in_any_units_is_what_the_calculation_gives(
    data: st.DataObject,
    inflow: LinearIPR,
    damping: float,
    below: float | None,
    lowest: float | None,
    fit: bool,
    slippage: str | None,
    thin: float | None,
    points: int | None,
    units_: tuple[dict[str, str] | None, Units],
) -> None:
    arguments, case = a_quick_well(data, QUICK["options"], inflow)
    beside: dict[str, Any] = {}
    for name, number, kind in (
        ("damping_viscosity", damping, "viscosity"),
        ("pressure_below_pump", below, "pressure_difference"),
        ("minimum_intake_pressure", lowest, "pressure"),
        ("plunger_clearance", 0.004 * IN if fit else None, "length"),
        ("plunger_length", 48 * IN if fit else None, "length"),
        ("slippage_viscosity", thin, "viscosity"),
    ):
        if number is not None:
            arguments[name], beside[name] = quantity_in(data.draw, number, kind)
    arguments = given_those(
        arguments, slippage_method=slippage, card_points=points, units=units_[0]
    )
    the_same(
        "rod_pump_operating_point",
        arguments,
        lambda: rod_pump_operating_point(
            case(), **beside, slippage_method=slippage, card_points=points
        ),
        units_[1],
    )
