"""The tools of flow: the traverse, the temperatures, the inflow and the operating point (#185).

``tests/test_tools.py`` holds what every tool follows: the snapshot, the form of the
schemas, the units, what is refused and what leaves a call. These tests hold what is
particular to the four tools of flow:

- the examples of *Getting started* through the tools, with the numbers of that page;
- the answer of each tool against the direct call of the library, to the last digit, and
  against the calculation that the command line is to run;
- every status that a traverse and an operating point can have, each with a well that
  has it, and what the answer says with it;
- the profile and the curves: which points they have, and what they cost;
- the two bounds of these tools, on the sections of a pipe and on the points of an
  answer, and the size and the work that they keep.
"""

from __future__ import annotations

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

import rodlift._calculations as calculations
import rodlift.nodal
import rodlift.traverse
from input_strategies import STRATEGIES, fluids
from rodlift import _tools, units
from rodlift._calculations import (
    Answer,
    Quantity,
    Units,
    _some,
    inflow,
    operating_point,
    pressure_traverse,
    temperature_profile,
)
from rodlift._catalogue import KINDS, Use, default_of
from rodlift._report import arithmetic, collect, distinct, report
from rodlift._status import MEANINGS
from rodlift._tools import (
    MOST_POINTS,
    MOST_SECTIONS,
    TOOLS,
    call,
    input_schema,
    output_schema,
    text_of,
)
from rodlift.case import Case, Well, _read_parts
from rodlift.exceptions import (
    CorrelationRangeWarning,
    Diagnostic,
    InvalidInputError,
    RodliftWarning,
    UnitsWarning,
)
from rodlift.flow import FlowRegime
from rodlift.inflow import CompositeIPR, FetkovichIPR, LinearIPR, VogelIPR, WigginsIPR
from rodlift.pvt import BlackOil
from rodlift.traverse import Pipe, PipeSection, TemperatureProfile, TraverseResult
from schema_check import check
from tool_arguments import (
    CASE,
    FLUID,
    INFLOW,
    LATER,
    RATE,
    SHALLOW,
    SHALLOW_INFLOW,
    VALID_FLOW,
    WELL,
    quantity,
    quantity_in,
    shown_units,
    with_units,
    written_as_given,
)

FLOW: Final = ("pressure_traverse", "temperature_profile", "inflow", "operating_point")
INPUTS: Final = {name: input_schema(TOOLS[name]) for name in FLOW}
OUTPUTS: Final = {name: output_schema(TOOLS[name]) for name in FLOW}
DAY: Final = units.M3_PER_DAY
#: The units in which *Getting started* writes its numbers.
OF_THE_PAGE: Final = {"pressure": "MPa", "liquid_rate": "m3/d"}
WELLHEAD: Final = quantity(0.5, "MPa")
#: The traverse of *Getting started*: from the wellhead down, at the rate of the well.
DOWN: Final[dict[str, Any]] = {
    "fluid": FLUID,
    "well": WELL,
    "liquid_rate": RATE,
    "pressure": WELLHEAD,
    "start": "outlet",
}
FLOWING: Final[dict[str, Any]] = {"fluid": FLUID, "well": WELL, "inflow": INFLOW}
#: A stimulated well: with a flow efficiency above 1, Standing's curve holds the maximum
#: rate down from half of the reservoir pressure, which is more than this tubing needs.
STIMULATED: Final[dict[str, Any]] = {
    "type": "VogelIPR",
    "reservoir_pressure": quantity(30.0, "MPa"),
    "max_rate_undamaged": quantity(20.0, "m3/d"),
    "flow_efficiency": 2.0,
}
#: A reservoir that gives more than this tubing can carry: 20,000 m³/d at the most, and
#: the traverses stop at critical flow from some 1,800 m³/d on.
PROLIFIC: Final[dict[str, Any]] = {
    "type": "LinearIPR",
    "reservoir_pressure": quantity(40.0, "MPa"),
    "productivity_index": quantity(0.5, "m3/d/kPa"),
}
#: The same with a productivity index a hundred times that one, as a wrong unit gives it:
#: every rate of the search is one that the library takes for a rate in another unit.
FAR_TOO_PROLIFIC: Final[dict[str, Any]] = {
    **PROLIFIC,
    "productivity_index": quantity(50.0, "m3/d/kPa"),
}
#: A well at 250 K, where the default correlation of the dead-oil viscosity has no value.
COLD: Final[dict[str, Any]] = {
    **WELL,
    "bottomhole_temperature": quantity(250.0, "K"),
    "surface_temperature": quantity(250.0, "K"),
}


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
    parts: dict[str, Any] = {
        name: arguments[name] for name in ("fluid", "well", "inflow") if name in arguments
    }
    return Case(**_read_parts(parts, units_required=True))


def value(written: dict[str, Any], name: str) -> Any:
    """The number of the quantity ``name`` of the result of an answer."""
    return written["result"][name]["value"]


@functools.cache
def the_flowing_well() -> dict[str, Any]:
    """The operating point of *Getting started* with its curves, in SI: computed once."""
    return answered("operating_point", {**FLOWING, "curves": True})


@functools.cache
def the_traverse() -> TraverseResult:
    """The traverse of *Getting started* by the library, with its default method."""
    case = case_of(DOWN)
    well = case.need("well")
    return rodlift.traverse.pressure_traverse(
        well.pipe,
        case.need("fluid"),
        liquid_rate=54.0 * DAY,
        pressure=0.5e6,
        start="outlet",
        inlet_temperature=well.bottomhole_temperature,
        outlet_temperature=well.surface_temperature,
    )


# --------------------------------------------------------------------------- #
# The examples of Getting started
# --------------------------------------------------------------------------- #
def test_the_parts_of_the_well_are_read_as_the_page_builds_them() -> None:
    assert case_of(FLOWING) == CASE


@pytest.mark.stored_output
def test_the_reservoir_of_getting_started_delivers_what_its_page_says() -> None:
    asked = {"inflow": INFLOW, "pressure": quantity(12.0, "MPa"), "units": OF_THE_PAGE}
    written = answered("inflow", asked)
    assert (written["command"], written["status"]) == ("inflow", "ok")
    assert written["inputs"] == {"pressure": quantity(12.0, "MPa")}
    assert written["result"]["relationship"] == "CompositeIPR"
    assert written["result"]["reservoir_pressure"] == quantity(15.0, "MPa")
    assert value(written, "rate") == pytest.approx(30.8, abs=0.05)  # m³/d at 12 MPa
    assert value(written, "max_rate") == pytest.approx(99.0, abs=0.5)
    assert written["result"]["pressure"] == quantity(12.0, "MPa")
    assert written["methods"] == {"inflow_relationship": "CompositeIPR"}
    assert written["warnings"] == []


@pytest.mark.stored_output
def test_the_well_of_getting_started_flows_at_the_rate_of_its_page() -> None:
    written = answered("operating_point", {**FLOWING, "units": OF_THE_PAGE})
    assert (written["command"], written["status"], written["inputs"]) == ("nodal", "ok", {})
    assert "message" not in written
    assert value(written, "rate") == pytest.approx(54.0, abs=0.05)  # m³/d
    assert value(written, "pressure") == pytest.approx(9.5, abs=0.05)  # MPa
    assert written["result"]["last_rate"] == written["result"]["rate"]
    assert written["result"]["relationship"] == "CompositeIPR"
    assert written["methods"]["pressure_gradient"] == "aziz_govier_fogarasi"
    assert written["warnings"] == []
    assert "curves" not in written["result"]
    # The two curves meet: the tubing needs the pressure of the inflow at that rate, within
    # what the search allows, 100 times its tolerance of 1e-6 times the reservoir pressure.
    needed = value(written, "outflow_pressure")
    assert needed != value(written, "pressure")
    assert needed == pytest.approx(value(written, "pressure"), abs=100 * 1e-6 * 15.0)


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
    method: str, bottomhole_pressure: float
) -> None:
    written = answered("pressure_traverse", {**DOWN, "method": method, "units": OF_THE_PAGE})
    assert (written["command"], written["status"]) == ("traverse", "ok")
    assert written["inputs"] == {"liquid_rate": RATE, "pressure": WELLHEAD, "start": "outlet"}
    assert written["result"]["end"] == "inlet"
    assert value(written, "end_pressure") == pytest.approx(bottomhole_pressure, abs=0.05)
    assert written["result"]["last_pressure"] == written["result"]["end_pressure"]
    assert written["result"]["last_distance"] == quantity(0.0, "m")
    assert written["methods"]["pressure_gradient"] == method
    assert written["result"]["pressure_error"]["unit"] == "Pa"  # a difference, and not in MPa
    assert 0.0 < value(written, "pressure_error") < 5000.0


@pytest.mark.stored_output
def test_years_later_the_well_of_getting_started_does_not_flow() -> None:
    written = answered("operating_point", {**LATER, "curves": True, "units": OF_THE_PAGE})
    assert written["status"] == "no_flow"
    assert written["message"] == MEANINGS["no_flow"] == "the well does not flow"
    result = written["result"]
    assert result["rate"] == result["last_rate"] == quantity(0.0, "m3/d")
    assert result["pressure"] == quantity(9.0, "MPa")  # that of the reservoir
    assert result["outflow_pressure"] == {"value": None, "unit": "MPa"}
    # At every rate the tubing needs more pressure than the reservoir gives.
    curves = result["curves"]
    for gives, needs in zip(
        curves["inflow_pressure"]["value"], curves["outflow_pressure"]["value"], strict=True
    ):
        assert needs > gives


# --------------------------------------------------------------------------- #
# Against the library, to the last digit
# --------------------------------------------------------------------------- #
def test_a_traverse_is_what_the_library_gives_to_the_last_digit() -> None:
    direct = the_traverse()
    written = answered("pressure_traverse", {**DOWN, "profile_points": MOST_POINTS})
    assert written["status"] == direct.status == "ok"
    assert written["methods"]["pressure_gradient"] == "beggs_brill"  # that of the traverse
    result = written["result"]
    assert result["end"] == direct.end == "inlet"
    assert result["end_pressure"] == quantity(direct.end_pressure, "Pa")
    assert result["pressure_error"] == quantity(direct.pressure_error, "Pa")
    assert result["last_pressure"] == quantity(direct.last_pressure, "Pa")
    assert result["last_distance"] == quantity(0.0, "m")
    nodes = len(direct.distance)
    assert result["nodes"] == nodes == 43  # fewer than the points asked for: every node
    profile = result["profile"]
    assert list(profile) == ["distance", "elevation", "pressure", "temperature", "holdup", "regime"]
    assert profile["distance"] == {"value": direct.distance.tolist(), "unit": "m"}
    assert profile["elevation"] == {"value": direct.elevation.tolist(), "unit": "m"}
    assert profile["pressure"] == {"value": direct.pressure.tolist(), "unit": "Pa"}
    assert profile["temperature"] == {"value": direct.temperature.tolist(), "unit": "K"}
    # Of the segment that starts at each node, and at the last node of the one that ends.
    holdup = direct.holdup.tolist()
    assert profile["holdup"] == [*holdup, holdup[-1]]
    regimes = [regime.value for regime in direct.regime]
    assert profile["regime"] == [*regimes, regimes[-1]]
    assert len(holdup) == nodes - 1
    assert profile["pressure"]["value"][0] == direct.end_pressure  # the inlet comes first
    assert profile["pressure"]["value"][-1] == 0.5e6


def test_the_methods_of_a_traverse_are_those_that_it_used() -> None:
    written = answered("pressure_traverse", DOWN)
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=60.0, water_cut=0.10)
    of_the_fluid = calculations._fluid_methods(fluid)
    assert written["methods"] == {
        "pressure_gradient": "beggs_brill",
        "temperature_profile": "linear",
        "liquid_viscosity": "volumetric",
        "liquid_density": "no_slip",
        **of_the_fluid,
    }
    assert set(written["methods"]) < set(KINDS)
    for argument, kind in calculations._CHOICES.items():
        default = default_of(Use("rodlift.traverse.pressure_traverse", argument))
        assert written["methods"][kind] == default
        assert INPUTS["pressure_traverse"]["properties"][argument]["default"] == default
        assert INPUTS["pressure_traverse"]["properties"][argument]["enum"] == list(
            KINDS[kind].names
        )


def test_every_choice_of_a_traverse_is_passed_on_to_the_library() -> None:
    case = case_of(DOWN)
    well = case.need("well")
    chosen = {
        "method": "duns_ros",
        "temperature_model": "shiu_beggs",
        "liquid_viscosity_method": "woelflin",
        "liquid_density_method": "guzhov_litvinov",
    }
    for argument, name in chosen.items():
        assert name in KINDS[calculations._CHOICES[argument]].names
        assert name != default_of(Use("rodlift.traverse.pressure_traverse", argument))
    direct = rodlift.traverse.pressure_traverse(
        well.pipe,
        case.need("fluid"),
        liquid_rate=54.0 * DAY,
        pressure=0.5e6,
        start="outlet",
        inlet_temperature=well.bottomhole_temperature,
        outlet_temperature=well.surface_temperature,
        **chosen,  # type: ignore[arg-type]
    )
    written = answered("pressure_traverse", {**DOWN, **chosen})
    assert written["result"]["end_pressure"] == quantity(direct.end_pressure, "Pa")
    assert written["result"]["end_pressure"] != quantity(the_traverse().end_pressure, "Pa")
    for argument, name in chosen.items():
        assert written["methods"][calculations._CHOICES[argument]] == name
        # Each one changes the pressure by itself.
        alone = answered("pressure_traverse", {**DOWN, argument: name})
        assert value(alone, "end_pressure") != the_traverse().end_pressure, argument


def test_a_traverse_from_the_inlet_ends_at_the_outlet() -> None:
    bottom = quantity(the_traverse().end_pressure, "Pa")
    written = answered("pressure_traverse", {**DOWN, "pressure": bottom, "start": "inlet"})
    assert written["status"] == "ok"
    assert written["result"]["end"] == "outlet"
    assert written["result"]["last_distance"] == quantity(1500.0, "m")
    # Back at the wellhead pressure, within the errors of the two marches.
    assert value(written, "end_pressure") == pytest.approx(0.5e6, abs=1.5e4)


def test_the_temperatures_are_those_of_the_profile_of_the_library() -> None:
    well = case_of(DOWN).need("well")
    profile = TemperatureProfile.for_pipe(
        well.pipe,
        inlet_temperature=well.bottomhole_temperature,
        outlet_temperature=well.surface_temperature,
    )
    written = answered("temperature_profile", {"well": WELL, "profile_points": 4})
    assert (written["command"], written["status"]) == ("temperature", "ok")
    assert (written["inputs"], written["warnings"]) == ({}, [])
    assert written["methods"] == {"temperature_profile": "linear"}
    distance = np.linspace(0.0, 1500.0, 4)
    assert written["result"] == {
        "relaxation_distance": {"value": [], "unit": "m"},
        "outlet_temperature": quantity(float(profile(1500.0)), "K"),
        "profile": {
            "distance": {"value": [0.0, 500.0, 1000.0, 1500.0], "unit": "m"},
            "surrounding_temperature": {
                "value": profile.surrounding(distance).tolist(),
                "unit": "K",
            },
            "temperature": {"value": profile(distance).tolist(), "unit": "K"},
        },
    }
    # The fluid is at the temperature of its surroundings, from the bottom to the wellhead.
    assert written["result"]["profile"]["temperature"]["value"] == pytest.approx(
        [343.15, 328.15, 313.15, 298.15]
    )
    assert "profile" not in answered("temperature_profile", {"well": WELL})["result"]


def test_the_temperatures_of_shiu_and_beggs_are_those_of_a_traverse_with_that_model() -> None:
    """The fluid of a traverse is at the temperature that the tool gives at its nodes."""
    case = case_of(DOWN)
    well = case.need("well")
    direct = rodlift.traverse.pressure_traverse(
        well.pipe,
        case.need("fluid"),
        liquid_rate=54.0 * DAY,
        pressure=0.5e6,
        start="outlet",
        inlet_temperature=well.bottomhole_temperature,
        outlet_temperature=well.surface_temperature,
        temperature_model="shiu_beggs",
        segments=4,
    )
    asked = {
        "well": WELL,
        "fluid": FLUID,
        "liquid_rate": RATE,
        "temperature_model": "shiu_beggs",
        "profile_points": 5,
    }
    written = answered("temperature_profile", asked)
    assert written["inputs"] == {"liquid_rate": quantity(54.0 * DAY, "m3/s")}
    assert written["methods"] == {"temperature_profile": "shiu_beggs"}
    result = written["result"]
    assert result["profile"]["distance"]["value"] == direct.distance.tolist()
    assert result["profile"]["temperature"]["value"] == direct.temperature.tolist()
    assert result["outlet_temperature"] == quantity(float(direct.temperature[-1]), "K")
    # The fluid arrives warmer than the surroundings of the wellhead, and enters as they are.
    surroundings = result["profile"]["surrounding_temperature"]["value"]
    assert surroundings == pytest.approx([343.15, 331.9, 320.65, 309.4, 298.15])
    assert result["profile"]["temperature"]["value"][0] == surroundings[0]
    assert value(written, "outlet_temperature") > surroundings[-1] + 5.0
    assert len(value(written, "relaxation_distance")) == 1  # one for each section
    assert 100.0 < value(written, "relaxation_distance")[0] < 1000.0


INFLOWS: Final[dict[str, dict[str, Any]]] = {
    "LinearIPR": SHALLOW_INFLOW,
    "VogelIPR": STIMULATED,
    "FetkovichIPR": {
        "type": "FetkovichIPR.from_tests",
        "reservoir_pressure": quantity(2500.0, "psi"),
        "rates": {"value": [300.0, 520.0, 700.0], "unit": "bbl/d"},
        "pressures": {"value": [2000.0, 1500.0, 1000.0], "unit": "psi"},
    },
    "WigginsIPR": {
        "type": "WigginsIPR.from_test",
        "reservoir_pressure": quantity(12.0, "MPa"),
        "oil_rate": quantity(40.0, "m3/d"),
        "water_rate": quantity(15.0, "m3/d"),
        "pressure": quantity(8.0, "MPa"),
    },
    "CompositeIPR": INFLOW,
}


@pytest.mark.parametrize("name", INFLOWS)
def test_every_inflow_relationship_gives_what_the_library_gives(name: str) -> None:
    relationship = case_of({"inflow": INFLOWS[name]}).need("inflow")
    assert type(relationship).__name__ == name
    assert answered("inflow", {"inflow": INFLOWS[name]})["methods"] == {"inflow_relationship": name}
    reservoir, most = relationship.reservoir_pressure, relationship.max_rate
    alone = answered("inflow", {"inflow": INFLOWS[name]})
    assert alone["result"] == {
        "relationship": name,
        "reservoir_pressure": quantity(reservoir, "Pa"),
        "max_rate": quantity(most, "m3/s"),
        "pressure": {"value": None, "unit": "Pa"},
        "rate": {"value": None, "unit": "m3/s"},
    }
    assert alone["inputs"] == {}
    pressure = 0.4 * reservoir
    at_a_pressure = answered(
        "inflow", {"inflow": INFLOWS[name], "pressure": quantity(pressure, "Pa")}
    )
    assert at_a_pressure["inputs"] == {"pressure": quantity(pressure, "Pa")}
    assert at_a_pressure["result"]["pressure"] == quantity(pressure, "Pa")
    assert at_a_pressure["result"]["rate"] == quantity(float(relationship.rate(pressure)), "m3/s")
    rate = 0.3 * most
    at_a_rate = answered(
        "inflow", {"inflow": INFLOWS[name], "rate": quantity(rate, "m3/s"), "curve_points": 7}
    )
    assert at_a_rate["inputs"] == {"rate": quantity(rate, "m3/s")}
    assert at_a_rate["result"]["rate"] == quantity(rate, "m3/s")
    assert at_a_rate["result"]["pressure"] == quantity(float(relationship.pressure(rate)), "Pa")
    pressures = np.linspace(reservoir, 0.0, 7)
    assert at_a_rate["result"]["curve"] == {
        "pressure": {"value": pressures.tolist(), "unit": "Pa"},
        "rate": {"value": np.asarray(relationship.rate(pressures)).tolist(), "unit": "m3/s"},
    }
    rates = at_a_rate["result"]["curve"]["rate"]["value"]
    assert rates[0] == pytest.approx(0.0, abs=1e-12 * most)  # at the reservoir pressure
    assert rates[-1] == pytest.approx(most)  # and at a flowing pressure of zero
    assert all(later >= earlier for earlier, later in itertools.pairwise(rates))


#: Every way of writing an inflow that the tool takes, in SI, each with the object of the
#: library that it is: a relationship by its parameters, or fitted to tests by the library.
WAYS: Final[dict[str, tuple[dict[str, Any], Any]]] = {
    "LinearIPR": (
        {
            "type": "LinearIPR",
            "reservoir_pressure": quantity(15.0e6, "Pa"),
            "productivity_index": quantity(2.0e-10, "m3/s/Pa"),
        },
        LinearIPR(15.0e6, 2.0e-10),
    ),
    "LinearIPR.from_test": (
        {
            "type": "LinearIPR.from_test",
            "reservoir_pressure": quantity(15.0e6, "Pa"),
            "rate": quantity(6.0e-4, "m3/s"),
            "pressure": quantity(9.0e6, "Pa"),
        },
        LinearIPR.from_test(15.0e6, 6.0e-4, pressure=9.0e6),
    ),
    "VogelIPR": (
        {
            "type": "VogelIPR",
            "reservoir_pressure": quantity(15.0e6, "Pa"),
            "max_rate_undamaged": quantity(1.2e-3, "m3/s"),
            "flow_efficiency": 0.8,
        },
        VogelIPR(15.0e6, 1.2e-3, flow_efficiency=0.8),
    ),
    "VogelIPR.from_test": (
        {
            "type": "VogelIPR.from_test",
            "reservoir_pressure": quantity(15.0e6, "Pa"),
            "rate": quantity(6.0e-4, "m3/s"),
            "pressure": quantity(9.0e6, "Pa"),
            "flow_efficiency": 0.8,
        },
        VogelIPR.from_test(15.0e6, 6.0e-4, pressure=9.0e6, flow_efficiency=0.8),
    ),
    "FetkovichIPR": (
        {
            "type": "FetkovichIPR",
            "reservoir_pressure": quantity(15.0e6, "Pa"),
            "max_rate": quantity(1.2e-3, "m3/s"),
            "exponent": 0.8,
        },
        FetkovichIPR(15.0e6, 1.2e-3, exponent=0.8),
    ),
    "FetkovichIPR.from_test": (
        {
            "type": "FetkovichIPR.from_test",
            "reservoir_pressure": quantity(15.0e6, "Pa"),
            "rate": quantity(6.0e-4, "m3/s"),
            "pressure": quantity(9.0e6, "Pa"),
            "exponent": 0.8,
        },
        FetkovichIPR.from_test(15.0e6, 6.0e-4, pressure=9.0e6, exponent=0.8),
    ),
    "FetkovichIPR.from_tests": (
        {
            "type": "FetkovichIPR.from_tests",
            "reservoir_pressure": quantity(15.0e6, "Pa"),
            "rates": {"value": [3.0e-4, 6.0e-4, 8.0e-4], "unit": "m3/s"},
            "pressures": {"value": [12.0e6, 9.0e6, 6.0e6], "unit": "Pa"},
        },
        FetkovichIPR.from_tests(15.0e6, [3.0e-4, 6.0e-4, 8.0e-4], pressures=[12.0e6, 9.0e6, 6.0e6]),
    ),
    "WigginsIPR": (
        {
            "type": "WigginsIPR",
            "reservoir_pressure": quantity(15.0e6, "Pa"),
            "max_oil_rate": quantity(8.0e-4, "m3/s"),
            "max_water_rate": quantity(4.0e-4, "m3/s"),
        },
        WigginsIPR(15.0e6, 8.0e-4, max_water_rate=4.0e-4),
    ),
    "WigginsIPR.from_test": (
        {
            "type": "WigginsIPR.from_test",
            "reservoir_pressure": quantity(15.0e6, "Pa"),
            "oil_rate": quantity(4.0e-4, "m3/s"),
            "water_rate": quantity(2.0e-4, "m3/s"),
            "pressure": quantity(9.0e6, "Pa"),
        },
        WigginsIPR.from_test(15.0e6, 4.0e-4, water_rate=2.0e-4, pressure=9.0e6),
    ),
    "CompositeIPR": (
        {
            "type": "CompositeIPR",
            "reservoir_pressure": quantity(15.0e6, "Pa"),
            "productivity_index": quantity(2.0e-10, "m3/s/Pa"),
            "bubble_point": quantity(10.0e6, "Pa"),
            "water_cut": 0.3,
        },
        CompositeIPR(15.0e6, 2.0e-10, bubble_point=10.0e6, water_cut=0.3),
    ),
    "CompositeIPR.from_test": (
        {
            "type": "CompositeIPR.from_test",
            "reservoir_pressure": quantity(15.0e6, "Pa"),
            "rate": quantity(6.0e-4, "m3/s"),
            "pressure": quantity(9.0e6, "Pa"),
            "bubble_point": quantity(10.0e6, "Pa"),
            "water_cut": 0.3,
        },
        CompositeIPR.from_test(15.0e6, 6.0e-4, pressure=9.0e6, bubble_point=10.0e6, water_cut=0.3),
    ),
}


def test_the_ways_of_writing_an_inflow_of_these_tests_are_those_of_the_tool() -> None:
    relationships = INPUTS["inflow"]["$defs"]["InflowPerformance"]["oneOf"]
    assert [each["$ref"].rpartition("/")[2] for each in relationships] == list(WAYS)
    assert all(given["type"] == way for way, (given, _) in WAYS.items())


@pytest.mark.parametrize("way", WAYS)
def test_every_way_of_writing_an_inflow_is_the_relationship_of_the_library(way: str) -> None:
    """By its parameters or fitted to tests, the tool answers with what the library builds."""
    given, direct = WAYS[way]
    name = way.partition(".")[0]
    assert type(direct).__name__ == name
    assert case_of({"inflow": given}).need("inflow") == direct
    pressure = 0.4 * direct.reservoir_pressure
    at_a_pressure = answered("inflow", {"inflow": given, "pressure": quantity(pressure, "Pa")})
    assert at_a_pressure["status"] == "ok"
    assert at_a_pressure["warnings"] == []
    assert at_a_pressure["result"] == {
        "relationship": name,
        "reservoir_pressure": quantity(direct.reservoir_pressure, "Pa"),
        "max_rate": quantity(direct.max_rate, "m3/s"),
        "pressure": quantity(pressure, "Pa"),
        "rate": quantity(float(direct.rate(pressure)), "m3/s"),
    }
    rate = 0.3 * direct.max_rate
    at_a_rate = answered("inflow", {"inflow": given, "rate": quantity(rate, "m3/s")})
    assert at_a_rate["result"]["rate"] == quantity(rate, "m3/s")
    assert at_a_rate["result"]["pressure"] == quantity(float(direct.pressure(rate)), "Pa")
    assert 0.0 < value(at_a_rate, "pressure") < direct.reservoir_pressure


def test_an_operating_point_is_what_the_library_gives_to_the_last_digit() -> None:
    case = case_of(FLOWING)
    well, relationship = case.need("well"), case.need("inflow")
    assert well.wellhead_pressure is not None
    outflow = rodlift.nodal.tubing_outflow(
        well.pipe,
        case.need("fluid"),
        wellhead_pressure=well.wellhead_pressure,
        bottomhole_temperature=well.bottomhole_temperature,
        surface_temperature=well.surface_temperature,
    )
    direct = rodlift.nodal.operating_point(relationship, outflow)
    written = the_flowing_well()
    assert written["status"] == direct.status == "ok"
    result = written["result"]
    assert result["rate"] == result["last_rate"] == quantity(direct.rate, "m3/s")
    assert result["pressure"] == quantity(direct.pressure, "Pa")
    assert result["outflow_pressure"] == quantity(outflow(direct.rate), "Pa")
    # The curves, at the rates that the search of the library scans.
    most = relationship.max_rate
    rates = [most * (point + 1) / 40 for point in range(40)]
    rates[-1] = most
    curves = result["curves"]
    assert list(curves) == ["rate", "inflow_pressure", "outflow_pressure"]
    assert curves["rate"] == {"value": rates, "unit": "m3/s"}
    assert curves["inflow_pressure"]["value"] == [float(relationship.pressure(q)) for q in rates]
    for index in (0, 7, 21, 39):
        assert curves["outflow_pressure"]["value"][index] == outflow(rates[index])
    # The inflow curve falls to zero and the outflow curve stays above the wellhead pressure.
    assert curves["inflow_pressure"]["value"][-1] == 0.0
    assert min(curves["outflow_pressure"]["value"]) > 0.5e6
    assert written["warnings"] == []


@pytest.mark.parametrize("method", ["beggs_brill", "duns_ros"])
def test_the_method_of_an_operating_point_is_that_of_its_outflow_curve(method: str) -> None:
    case = case_of({"fluid": FLUID, "well": SHALLOW, "inflow": SHALLOW_INFLOW})
    well = case.need("well")
    assert well.wellhead_pressure is not None
    outflow = rodlift.nodal.tubing_outflow(
        well.pipe,
        case.need("fluid"),
        wellhead_pressure=well.wellhead_pressure,
        bottomhole_temperature=well.bottomhole_temperature,
        surface_temperature=well.surface_temperature,
        method=method,
    )
    direct = rodlift.nodal.operating_point(case.need("inflow"), outflow)
    asked = {"fluid": FLUID, "well": SHALLOW, "inflow": SHALLOW_INFLOW, "method": method}
    written = answered("operating_point", asked)
    assert written["status"] == direct.status == "ok"
    assert written["result"]["rate"] == quantity(direct.rate, "m3/s")
    assert written["methods"]["pressure_gradient"] == method
    assert written["methods"]["temperature_profile"] == "linear"
    default = INPUTS["operating_point"]["properties"]["method"]["default"]
    assert (
        default
        == "aziz_govier_fogarasi"
        != INPUTS["pressure_traverse"]["properties"]["method"]["default"]
    )
    assert default == default_of(Use("rodlift.nodal.tubing_outflow", "method"))


# --------------------------------------------------------------------------- #
# The answer is that of the calculation that the command line is to run
# --------------------------------------------------------------------------- #
#: For each tool, the arguments of the calculation beside the case, by the first of its
#: valid arguments.
CALCULATIONS: Final[dict[str, Callable[..., Answer]]] = {
    "pressure_traverse": pressure_traverse,
    "temperature_profile": temperature_profile,
    "inflow": inflow,
    "operating_point": operating_point,
}
COMMANDS: Final = {
    "pressure_traverse": "traverse",
    "temperature_profile": "temperature",
    "inflow": "inflow",
    "operating_point": "nodal",
}


def beside_the_case(arguments: dict[str, Any]) -> dict[str, Any]:
    """The arguments of a calculation that a call gives beside the parts of a case, in SI."""
    kinds = {"liquid_rate": "liquid_rate", "pressure": "pressure", "rate": "liquid_rate"}
    given_: dict[str, Any] = {}
    for name, each in arguments.items():
        if name in ("fluid", "well", "inflow", "units"):
            continue
        if name in kinds:
            given_[name] = float(units.to_si(each["value"], each["unit"], kind=kinds[name]))
        else:
            given_[name] = each
    return given_


@pytest.mark.parametrize(
    ("name", "arguments"),
    [(name, arguments) for name in FLOW for arguments in VALID_FLOW[name]],
)
def test_the_answer_is_that_of_the_calculation_of_the_command(
    name: str, arguments: dict[str, Any]
) -> None:
    named = dict(arguments.get("units", {}))
    system = named.pop("system", "si")
    with collect() as said:  # what the parts report when they are read
        case = case_of(arguments)
        direct = CALCULATIONS[name](case, **beside_the_case(arguments))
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


@pytest.mark.parametrize("name", FLOW)
def test_the_kinds_of_quantity_of_a_tool_are_those_of_its_answer(name: str) -> None:
    """With everything that a call can ask for: every quantity of the answer has its kind."""

    def kinds(data: Any) -> Iterator[str]:
        if isinstance(data, Quantity):
            yield data.kind
        elif isinstance(data, dict):
            for each in data.values():
                yield from kinds(each)

    found: set[str] = set()
    for arguments in VALID_FLOW[name]:
        direct = CALCULATIONS[name](case_of(arguments), **beside_the_case(arguments))
        found |= set(kinds(direct.result)) | set(kinds(direct.inputs))
    assert list(TOOLS[name].kinds) == [kind for kind in units.UNITS_BY_KIND if kind in found]


def test_an_answer_in_oilfield_units_has_them_in_every_place() -> None:
    asked = {**DOWN, "profile_points": 3, "units": {"system": "field", "fraction": "%"}}
    written = answered("pressure_traverse", asked)
    assert written["inputs"]["liquid_rate"]["unit"] == "bbl/d"
    assert written["inputs"]["pressure"]["unit"] == "psi"
    result = written["result"]
    assert result["end_pressure"]["unit"] == "psi"
    assert result["pressure_error"]["unit"] == "psi"
    assert result["last_distance"] == quantity(0.0, "ft")
    profile = result["profile"]
    assert [profile[name]["unit"] for name in ("distance", "elevation")] == ["ft", "ft"]
    assert profile["temperature"]["value"][0] == pytest.approx(158.0)  # °F, at the bottom
    assert profile["temperature"]["unit"] == "degF"
    assert profile["distance"]["value"][-1] == pytest.approx(1500.0 / 0.3048)
    # A fraction is a number alone in SI, and a value with its unit in per cent.
    assert profile["holdup"]["unit"] == "%"
    in_si = answered("pressure_traverse", {**DOWN, "profile_points": 3})["result"]["profile"]
    assert profile["holdup"]["value"] == pytest.approx([100.0 * h for h in in_si["holdup"]])
    assert profile["regime"] == in_si["regime"]


# --------------------------------------------------------------------------- #
# A calculation that does not succeed says so, with what it has
# --------------------------------------------------------------------------- #
def test_a_traverse_that_runs_out_of_pressure_says_where_it_stopped() -> None:
    asked = {**DOWN, "start": "inlet", "profile_points": 5}
    written = answered("pressure_traverse", asked)
    assert written["status"] == "below_atmospheric"
    assert written["message"] == MEANINGS["below_atmospheric"]
    result = written["result"]
    assert result["end"] == "outlet"
    assert result["end_pressure"] == {"value": None, "unit": "Pa"}
    assert value(written, "last_pressure") == pytest.approx(units.P_STANDARD, rel=1e-4)
    stopped = value(written, "last_distance")
    assert 200.0 < stopped < 300.0  # m from the inlet, of 1,500
    assert result["profile"]["distance"]["value"][0] == 0.0
    assert result["profile"]["distance"]["value"][-1] == stopped
    assert result["profile"]["pressure"]["value"][0] == 0.5e6
    assert written["warnings"] == [
        {
            "category": "RodliftWarning",
            "message": (
                f"traverse stopped {stopped:.6g} m from its start: the pressure would fall "
                "below atmospheric; the result ends where it stopped"
            ),
        }
    ]


def test_a_traverse_that_cannot_leave_its_start_has_one_node_and_no_segment() -> None:
    asked = {**DOWN, "well": COLD, "profile_points": 5}
    written = answered("pressure_traverse", asked)
    assert written["status"] == "out_of_correlation_domain"
    assert written["message"] == MEANINGS["out_of_correlation_domain"]
    result = written["result"]
    assert result["end_pressure"] == {"value": None, "unit": "Pa"}
    assert result["last_pressure"] == quantity(0.5e6, "Pa")  # that of its start, the outlet
    assert result["last_distance"] == quantity(1500.0, "m")
    assert result["nodes"] == 1
    assert result["profile"] == {
        "distance": {"value": [1500.0], "unit": "m"},
        "elevation": {"value": [1500.0], "unit": "m"},
        "pressure": {"value": [0.5e6], "unit": "Pa"},
        "temperature": {"value": [250.0], "unit": "K"},
        "holdup": [None],
        "regime": [None],
    }
    [said] = written["warnings"]
    assert said["category"] == "RodliftWarning"
    assert said["message"].startswith(
        "traverse stopped 0 m from its start: Beggs-Robinson dead-oil viscosity has no "
        "finite value at 250 K"
    )


def test_a_rate_that_no_tubing_carries_is_critical_flow_and_looks_like_another_unit() -> None:
    asked = {**DOWN, "liquid_rate": quantity(54.0, "m3/s")}  # the m³/d of the page, as m³/s
    written = answered("pressure_traverse", asked)
    assert written["status"] == "critical_flow"
    assert written["message"] == MEANINGS["critical_flow"]
    assert written["result"]["nodes"] == 1
    categories = [said["category"] for said in written["warnings"]]
    assert categories == ["UnitsWarning", "CorrelationRangeWarning", "RodliftWarning"]
    assert written["warnings"][0]["message"].startswith(
        "liquid_rate = 54 m³/s is a liquid velocity of 1.79e+04 m/s in the widest section"
    )


def test_a_traverse_that_does_not_converge_still_has_its_end_pressure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No option of the tool leads there: the library is given two iterations a segment."""
    real = rodlift.traverse.pressure_traverse

    def hurried(*args: Any, **keywords: Any) -> TraverseResult:
        return real(*args, **keywords, segments=3, max_iterations=2)

    monkeypatch.setattr(rodlift.traverse, "pressure_traverse", hurried)
    written = answered("pressure_traverse", {**DOWN, "profile_points": 10})
    assert written["status"] == "not_converged"
    assert written["message"] == MEANINGS["not_converged"]
    result = written["result"]
    assert value(written, "end_pressure") == value(written, "last_pressure") > 0.5e6
    assert result["pressure_error"] == {"value": None, "unit": "Pa"}  # with equal segments
    assert result["nodes"] == 4
    assert len(result["profile"]["regime"]) == 4
    assert [said["category"] for said in written["warnings"]] == ["ConvergenceWarning"]


def test_a_stimulated_well_gives_all_that_its_reservoir_has() -> None:
    asked = {"fluid": FLUID, "well": WELL, "inflow": STIMULATED, "units": OF_THE_PAGE}
    written = answered("operating_point", asked)
    assert written["status"] == "inflow_above_outflow"
    assert written["message"] == MEANINGS["inflow_above_outflow"]
    result = written["result"]
    assert result["rate"] == {"value": None, "unit": "m3/d"}
    assert result["pressure"] == {"value": None, "unit": "MPa"}
    assert result["outflow_pressure"] == {"value": None, "unit": "MPa"}
    assert value(written, "last_rate") == pytest.approx(20.0)  # the maximum of the inflow
    assert result["outflow_evaluations"] == 40  # the scan, with nothing to refine


def test_a_reservoir_that_gives_more_than_the_tubing_carries_has_no_operating_point() -> None:
    asked = {"fluid": FLUID, "well": WELL, "inflow": PROLIFIC, "curves": True}
    written = answered("operating_point", asked)
    assert written["status"] == "outflow_undefined"
    assert written["message"] == MEANINGS["outflow_undefined"]
    result = written["result"]
    assert result["rate"] == {"value": None, "unit": "m3/s"}
    assert result["pressure"] == {"value": None, "unit": "Pa"}
    assert result["outflow_pressure"] == {"value": None, "unit": "Pa"}
    most = value(answered("inflow", {"inflow": PROLIFIC}), "max_rate")
    last = value(written, "last_rate")
    assert 0.0 < last < most
    # The outflow curve has values up to the last rate, and none beyond it.
    curves = result["curves"]
    for rate, needs in zip(
        curves["rate"]["value"], curves["outflow_pressure"]["value"], strict=True
    ):
        assert (needs is not None) == (rate <= last), rate
    assert curves["outflow_pressure"]["value"][0] is not None
    assert curves["outflow_pressure"]["value"][-1] is None
    assert "RodliftWarning" in [said["category"] for said in written["warnings"]]


def test_a_well_whose_traverses_all_stop_has_no_outflow_curve() -> None:
    asked = {"fluid": FLUID, "well": COLD, "inflow": INFLOW, "curves": True}
    written = answered("operating_point", asked)
    assert written["status"] == "outflow_undefined"
    result = written["result"]
    assert result["last_rate"] == {"value": None, "unit": "m3/s"}  # nothing was computed
    assert result["curves"]["outflow_pressure"]["value"] == [None] * 40
    assert result["curves"]["inflow_pressure"]["value"][0] > 0.0
    assert len(written["warnings"]) == 1  # each text once, of a hundred traverses


def test_curves_that_jump_past_each_other_are_discontinuous(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A jump of the outflow curve past the inflow curve, as at a change of flow regime."""

    def tubing_outflow(*_: Any, **keywords: Any) -> Callable[[float], float]:
        assert keywords["method"] == "aziz_govier_fogarasi"
        return lambda rate: 3.0e6 if rate < 40.0 * DAY else 14.0e6

    monkeypatch.setattr(rodlift.nodal, "tubing_outflow", tubing_outflow)
    written = answered("operating_point", {**FLOWING, "curves": True})
    assert written["status"] == "discontinuous"
    assert written["message"] == MEANINGS["discontinuous"]
    result = written["result"]
    assert result["rate"]["value"] is None
    assert result["pressure"]["value"] is None
    assert value(written, "last_rate") == pytest.approx(40.0 * DAY, rel=1e-5)
    assert set(result["curves"]["outflow_pressure"]["value"]) == {3.0e6, 14.0e6}


@pytest.mark.parametrize("name", ["pressure_traverse", "operating_point"])
def test_every_status_of_a_tool_is_one_that_these_tests_reach(name: str) -> None:
    reached = {
        "pressure_traverse": {
            "ok", "below_atmospheric", "out_of_correlation_domain", "critical_flow",
            "not_converged",
        },
        "operating_point": {
            "ok", "no_flow", "inflow_above_outflow", "outflow_undefined", "discontinuous",
        },
    }  # fmt: skip
    assert set(TOOLS[name].statuses) == reached[name]
    assert not TOOLS[name].no_result
    result = OUTPUTS[name]["properties"]["result"]
    assert result["type"] == "object"  # with any status, and never null


# --------------------------------------------------------------------------- #
# Which points a profile has
# --------------------------------------------------------------------------- #
@given(count=st.integers(2, 200), of=st.integers(0, 5000))
def test_the_points_of_a_profile_are_spread_evenly_with_the_two_ends(count: int, of: int) -> None:
    chosen = _some(count, of)
    if of <= count:
        assert chosen == list(range(of))
        return
    assert len(chosen) == count
    assert (chosen[0], chosen[-1]) == (0, of - 1)
    steps = [later - earlier for earlier, later in itertools.pairwise(chosen)]
    assert min(steps) >= 1  # no position twice
    assert max(steps) - min(steps) <= 1  # as even as whole numbers are


@pytest.mark.parametrize("points", [2, 3, 7, 42, 43])
def test_a_profile_has_the_nodes_of_the_march_that_its_points_fall_on(points: int) -> None:
    direct = the_traverse()
    nodes = len(direct.distance)
    profile = answered("pressure_traverse", {**DOWN, "profile_points": points})["result"]["profile"]
    chosen = _some(points, nodes)
    assert len(chosen) == points
    assert profile["distance"]["value"] == [float(direct.distance[node]) for node in chosen]
    assert profile["elevation"]["value"] == [float(direct.elevation[node]) for node in chosen]
    assert profile["pressure"]["value"] == [float(direct.pressure[node]) for node in chosen]
    assert profile["temperature"]["value"] == [float(direct.temperature[node]) for node in chosen]
    segments = [min(node, nodes - 2) for node in chosen]
    assert profile["holdup"] == [float(direct.holdup[segment]) for segment in segments]
    assert profile["regime"] == [direct.regime[segment].value for segment in segments]
    assert set(profile["regime"]) <= {regime.value for regime in FlowRegime}
    # The two ends of the pipe are among them, the bottom first.
    assert (profile["distance"]["value"][0], profile["distance"]["value"][-1]) == (0.0, 1500.0)


def test_the_elevation_of_a_profile_is_the_height_above_the_inlet_and_not_the_distance() -> None:
    """Forty metres at 60° from the horizontal and sixty vertical: 94.6 m above the inlet."""
    asked = {**DOWN, "well": SHALLOW, "profile_points": 6}
    case = case_of(asked)
    well = case.need("well")
    direct = rodlift.traverse.pressure_traverse(
        well.pipe,
        case.need("fluid"),
        liquid_rate=54.0 * DAY,
        pressure=0.5e6,
        start="outlet",
        inlet_temperature=well.bottomhole_temperature,
        outlet_temperature=well.surface_temperature,
    )
    profile = answered("pressure_traverse", asked)["result"]["profile"]
    chosen = _some(6, len(direct.distance))
    distance, elevation = profile["distance"]["value"], profile["elevation"]["value"]
    assert distance == [float(direct.distance[node]) for node in chosen]
    assert elevation == [float(direct.elevation[node]) for node in chosen]
    assert (distance[0], elevation[0]) == (0.0, 0.0)
    assert distance[-1] == 100.0
    assert elevation[-1] == pytest.approx(40.0 * math.sin(math.radians(60.0)) + 60.0, rel=1e-12)
    assert all(high < along for high, along in zip(elevation[1:], distance[1:], strict=True))


def test_the_regimes_of_a_profile_are_those_that_the_schema_lists() -> None:
    said = OUTPUTS["pressure_traverse"]["properties"]["result"]["properties"]["profile"]
    names, nothing = said["properties"]["regime"]["items"]["anyOf"]
    assert names == {"enum": [regime.value for regime in FlowRegime]}
    assert nothing == {"type": "null"}


# --------------------------------------------------------------------------- #
# Small answers and bounded work
# --------------------------------------------------------------------------- #
#: Where one client cuts the result of a tool, in tokens. A token is one byte at least.
MOST_TOKENS: Final = 25_000


def deviated(sections: int) -> dict[str, Any]:
    """A well of 3,000 m that turns from 30° to the vertical, in so many sections."""
    return {
        **WELL,
        "pipe": {
            "sections": [
                {
                    "length": quantity(3000.0 / sections, "m"),
                    "inclination": quantity(30.0 + 60.0 * (index + 1) / sections, "deg"),
                    "diameter": quantity(2.441, "in"),
                }
                for index in range(sections)
            ]
        },
    }


def test_the_longest_answers_are_shorter_than_a_client_reads() -> None:
    """With the most points, counted in bytes, which are no fewer than the tokens of a text.

    The traverse is the longest that a scan of 2,400 of them found, over every
    correlation, six rates, four pressures, the two ends and two pipes: one that runs out
    of pressure in the largest pipe of a call, at a rate that no tubing carries.
    """
    asked: dict[str, dict[str, Any]] = {
        "pressure_traverse": {
            "fluid": FLUID,
            "well": deviated(MOST_SECTIONS),
            "liquid_rate": quantity(1.0e5, "m3/d"),
            "pressure": quantity(5.0, "MPa"),
            "start": "inlet",
            "method": "baxendell_thomas",
            "profile_points": MOST_POINTS,
        },
        "temperature_profile": {
            "well": deviated(MOST_SECTIONS),
            "fluid": FLUID,
            "liquid_rate": RATE,
            "temperature_model": "shiu_beggs",
            "profile_points": MOST_POINTS,
        },
        "inflow": {"inflow": INFLOW, "curve_points": MOST_POINTS},
        "operating_point": {**FLOWING, "curves": True},
    }
    sizes: dict[str, int] = {}
    for name, arguments in asked.items():
        written = the_flowing_well() if name == "operating_point" else answered(name, arguments)
        sizes[name] = len(text_of(written).encode())
    traverse = call("pressure_traverse", asked["pressure_traverse"])
    assert traverse["status"] == "below_atmospheric"
    assert traverse["result"]["nodes"] > MOST_POINTS  # of which the answer has the most
    assert len(traverse["result"]["profile"]["distance"]["value"]) == MOST_POINTS
    assert len(traverse["warnings"]) == 5
    # 13,308 bytes for the traverse when this was written, and 7,219, 4,344 and 3,276.
    assert max(sizes.values()) < 0.6 * MOST_TOKENS, sizes
    assert sorted(sizes, key=lambda name: -sizes[name]) == list(asked)
    # By construction: a number has 24 characters at the most as JSON writes it, and the
    # profile of a traverse, which is the longest, has five columns of numbers and one of
    # names. What an answer has beside its profile was under 2,500 bytes in that scan.
    assert max(len(repr(each)) for each in (-2.2250738585072014e-308, 5e-324)) == 24
    longest_regime = max(len(regime.value) for regime in FlowRegime)
    profile = MOST_POINTS * (5 * (24 + 2) + longest_regime + 4)
    assert profile + 2500 < MOST_TOKENS
    assert MOST_POINTS == 100


@pytest.mark.parametrize(
    ("name", "argument"),
    [
        ("pressure_traverse", "profile_points"),
        ("temperature_profile", "profile_points"),
        ("inflow", "curve_points"),
    ],
)
def test_a_profile_has_so_many_points_and_no_more(name: str, argument: str) -> None:
    base = VALID_FLOW[name][0]
    for count in (2, MOST_POINTS, 7.0):  # a whole number, as some programs write it
        written = answered(name, {**base, argument: count})
        part = written["result"]["profile" if argument == "profile_points" else "curve"]
        assert all(len(column) <= count for column in part.values() if isinstance(column, list))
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


@pytest.mark.parametrize("name", ["pressure_traverse", "temperature_profile", "operating_point"])
def test_the_pipe_of_one_call_has_so_many_sections_and_no_more(name: str) -> None:
    base = VALID_FLOW[name][0]
    one_more = {**base, "well": deviated(MOST_SECTIONS + 1)}
    assert wrong_arguments(name, one_more) == []  # the schema does not count them
    assert refusal(name, one_more) == (
        f"well.pipe: has {MOST_SECTIONS + 1} sections, and the pipe of one call has "
        f"{MOST_SECTIONS} at most: join the stations of a survey into fewer sections, or run "
        "the calculation from Python, which does not bound them"
    )
    assert MOST_SECTIONS == 50
    if name != "operating_point":  # whose work the test below counts
        assert answered(name, {**base, "well": deviated(MOST_SECTIONS)})["status"] == "ok"


class Counted:
    """The pressure traverses of the library, counted, with the steps of each."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.nodes: list[int] = []
        real = rodlift.traverse.pressure_traverse

        def counted(*args: Any, **keywords: Any) -> TraverseResult:
            found = real(*args, **keywords)
            self.nodes.append(len(found.distance))
            return found

        monkeypatch.setattr(rodlift.nodal, "pressure_traverse", counted)
        monkeypatch.setattr(rodlift.traverse, "pressure_traverse", counted)


def test_an_operating_point_is_so_many_traverses_and_its_curves_cost_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    counted = Counted(monkeypatch)
    asked = {"fluid": FLUID, "well": SHALLOW, "inflow": SHALLOW_INFLOW}
    alone = answered("operating_point", asked)
    searched = alone["result"]["outflow_evaluations"]
    # The 40 rates of the scan and the bisection between two of them: 57 when this was
    # written, and a quarter more as the budget.
    assert 40 < searched <= 72
    assert len(counted.nodes) == searched + 1  # and one more, at the rate that was found
    counted.nodes.clear()
    with_curves = answered("operating_point", {**asked, "curves": True})
    assert len(counted.nodes) == searched + 1  # the curves are the rates of the scan
    assert with_curves["result"]["outflow_evaluations"] == searched
    assert {key: each for key, each in with_curves["result"].items() if key != "curves"} == (
        alone["result"]
    )


def test_the_last_rate_of_the_curves_is_the_maximum_of_the_inflow_to_the_last_digit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Forty fortieths of this maximum rate are not that rate, by the last digit."""
    far = {**SHALLOW_INFLOW, "reservoir_pressure": quantity(15.0, "MPa")}
    asked = {"fluid": FLUID, "well": SHALLOW, "inflow": far, "curves": True}
    maximum = case_of(asked).need("inflow").max_rate
    scanned = calculations._SCANNED
    assert maximum * scanned / scanned != maximum
    counted = Counted(monkeypatch)
    written = answered("operating_point", asked)
    assert written["status"] == "ok"
    assert written["result"]["curves"]["rate"]["value"][-1] == maximum
    # So the curves end at a rate of the search, and cost no traverse of their own.
    assert len(counted.nodes) == written["result"]["outflow_evaluations"] + 1


def test_the_largest_pipe_of_a_call_is_so_much_work(monkeypatch: pytest.MonkeyPatch) -> None:
    """Counted in the nodes of the traverses: what the bound on the sections keeps.

    A march takes several steps in each section, and so the work of an operating point
    grows with the sections of its pipe. With the most sections that a call takes it was
    18,060 steps when this was written; the budget is a quarter more.
    """
    counted = Counted(monkeypatch)
    asked = {"fluid": FLUID, "well": deviated(MOST_SECTIONS), "inflow": INFLOW}
    written = answered("operating_point", asked)
    assert written["status"] in TOOLS["operating_point"].statuses
    assert len(counted.nodes) <= 72
    assert min(counted.nodes) > MOST_SECTIONS  # one step at least in each section
    assert sum(counted.nodes) <= 22_600


# --------------------------------------------------------------------------- #
# What is refused
# --------------------------------------------------------------------------- #
def without(data: dict[str, Any], *names: str) -> dict[str, Any]:
    return {name: each for name, each in data.items() if name not in names}


TEMPERATURES: Final[dict[str, Any]] = {"well": WELL, "fluid": FLUID, "liquid_rate": RATE}
OF_A_GRADIENT: Final = ", ".join(KINDS["pressure_gradient"].names)


@pytest.mark.parametrize(
    ("name", "arguments", "said"),
    [
        # What a calculation needs.
        (
            "pressure_traverse",
            without(DOWN, "start"),
            "start is missing: pressure_traverse needs fluid, well, liquid_rate, pressure "
            "and start",
        ),
        (
            "pressure_traverse",
            without(DOWN, "pressure", "liquid_rate"),
            "liquid_rate and pressure are missing: pressure_traverse needs fluid, well, "
            "liquid_rate, pressure and start",
        ),
        (
            "operating_point",
            {"fluid": FLUID, "well": without(WELL, "wellhead_pressure"), "inflow": INFLOW},
            "the well of the case has no wellhead_pressure, which an operating point needs",
        ),
        (
            "operating_point",
            without(FLOWING, "inflow"),
            "inflow is missing: operating_point needs fluid, well and inflow",
        ),
        ("inflow", {}, "inflow is missing: inflow needs inflow"),
        (
            "temperature_profile",
            {"fluid": FLUID},
            "well is missing: temperature_profile needs well",
        ),
        # The two ends of a pipe.
        ("pressure_traverse", {**DOWN, "start": "wellhead"}, "start must be 'inlet' or 'outlet'"),
        ("pressure_traverse", {**DOWN, "start": ["outlet"]}, "start must be 'inlet' or 'outlet'"),
        ("pressure_traverse", {**DOWN, "start": 0}, "start must be 'inlet' or 'outlet'"),
        # A method of its kind, and of no other.
        (
            "pressure_traverse",
            {**DOWN, "method": "beggs_bril"},
            "'beggs_bril' is not a method of the kind pressure_gradient: did you mean "
            f"'beggs_brill'? there are {OF_A_GRADIENT}",
        ),
        (
            "operating_point",
            {**FLOWING, "method": "shiu_beggs"},
            "'shiu_beggs' is not a method of the kind pressure_gradient: there are "
            f"{OF_A_GRADIENT}",
        ),
        (
            "pressure_traverse",
            {**DOWN, "temperature_model": "ramey"},
            "'ramey' is not a method of the kind temperature_profile: there are linear, shiu_beggs",
        ),
        (
            "pressure_traverse",
            {**DOWN, "liquid_density_method": 3},
            "3 is not a method of the kind liquid_density: there are "
            f"{', '.join(KINDS['liquid_density'].names)}",
        ),
        (
            "pressure_traverse",
            {**DOWN, "liquid_viscosity_method": ["volumetric"]},
            "['volumetric'] is not a method of the kind liquid_viscosity: there are "
            f"{', '.join(KINDS['liquid_viscosity'].names)}",
        ),
        # What the library refuses of a rate and of a pressure.
        (
            "pressure_traverse",
            {**DOWN, "liquid_rate": quantity(0.0, "m3/d")},
            "liquid_rate must be positive, got 0.0",
        ),
        (
            "pressure_traverse",
            {**DOWN, "pressure": quantity(-1.0, "bar")},
            "pressure must be positive, got -100000.0",
        ),
        (
            "pressure_traverse",
            {**DOWN, "liquid_rate": 54.0},
            "liquid_rate: must be a value with its unit, as {'value': 2.5, 'unit': 'm3/d'}, "
            "got 54.0",
        ),
        (
            "pressure_traverse",
            {**DOWN, "pressure": quantity(0.5, "m")},
            "pressure.unit: must be a unit of pressure, one of "
            f"{', '.join(units.UNITS_BY_KIND['pressure'])}, got 'm', which is a unit of length",
        ),
        # The temperatures: the rate goes with the model that uses it.
        (
            "temperature_profile",
            TEMPERATURES,
            "liquid_rate is given and the temperature model is linear, which does not use "
            "it: the fluid is at the temperature of its surroundings, whatever the rate. "
            "Name the model shiu_beggs, or leave liquid_rate out",
        ),
        (
            "temperature_profile",
            {"well": WELL, "fluid": FLUID, "temperature_model": "shiu_beggs"},
            "liquid_rate is missing: the temperature model shiu_beggs needs it",
        ),
        (
            "temperature_profile",
            {"well": WELL, "liquid_rate": RATE, "temperature_model": "shiu_beggs"},
            "the case has no fluid, which the temperature model shiu_beggs needs",
        ),
        (
            "temperature_profile",
            {**TEMPERATURES, "temperature_model": "shiu_beggs", "liquid_rate": quantity(0, "m3/d")},
            "liquid_rate must be positive, got 0.0",
        ),
        # The inflow: one point of the curve, on the curve.
        (
            "inflow",
            {"inflow": INFLOW, "pressure": quantity(9.0, "MPa"), "rate": quantity(50.0, "m3/d")},
            "give pressure or rate: one of the two, not both",
        ),
        (
            "inflow",
            {"inflow": SHALLOW_INFLOW, "pressure": quantity(16.0, "bar")},
            "flowing bottomhole pressure 1600000.0 Pa must be between 0 and the reservoir "
            "pressure 1500000.0 Pa",
        ),
        # The curves of an operating point are asked for with true.
        ("operating_point", {**FLOWING, "curves": 1}, "curves: must be true or false, got 1"),
        (
            "operating_point",
            {**FLOWING, "curves": "true"},
            "curves: must be true or false, got 'true'",
        ),
        (
            "operating_point",
            {**FLOWING, "curve_points": 20},
            "operating_point has no argument 'curve_points': did you mean 'curves'? it has "
            "fluid, well, inflow, method, curves and units",
        ),
        # The units of an answer are those of its kinds of quantity.
        (
            "inflow",
            {"inflow": INFLOW, "units": {"temperature": "degC"}},
            "units: inflow writes no quantity of the kind temperature: it takes system, "
            "pressure and liquid_rate",
        ),
    ],
)
def test_what_a_tool_of_flow_does_not_take_is_refused_in_these_words(
    name: str, arguments: dict[str, Any], said: str
) -> None:
    assert refusal(name, arguments) == said


def test_a_rate_above_the_maximum_of_the_inflow_is_refused_with_the_maximum() -> None:
    most = value(answered("inflow", {"inflow": SHALLOW_INFLOW}), "max_rate")
    said = refusal("inflow", {"inflow": SHALLOW_INFLOW, "rate": quantity(2.0 * most, "m3/s")})
    assert said == f"rate {2.0 * most!r} m³/s must be between 0 and the maximum rate {most!r} m³/s"


@pytest.mark.parametrize("name", FLOW)
def test_the_calculation_refuses_what_is_not_a_case_or_lacks_a_part(name: str) -> None:
    calculation = CALCULATIONS[name]
    beside = beside_the_case(VALID_FLOW[name][0])
    with pytest.raises(InvalidInputError) as refused:
        calculation("a well", **beside)
    assert str(refused.value) == "case must be a Case, got 'a well'"
    needed = {
        "pressure_traverse": "the case has no fluid, which a pressure traverse needs",
        "temperature_profile": "the case has no well, which a temperature profile needs",
        "inflow": "the case has no inflow, which the inflow of a well needs",
        "operating_point": "the case has no fluid, which an operating point needs",
    }
    with pytest.raises(InvalidInputError) as refused:
        calculation(Case(), **beside)
    assert str(refused.value) == needed[name]


def test_the_points_of_a_calculation_are_a_count_of_two_at_least() -> None:
    """The calculation has no upper bound: that of a tool is the tool's."""
    refused_counts: tuple[tuple[Any, str], ...] = (
        (1, "profile_points must be at least 2, got 1"),
        (2.0, "profile_points must be an integer, got 2.0"),
        (True, "profile_points must be an integer, got True"),
    )
    for wrong, said in refused_counts:
        with pytest.raises(InvalidInputError) as refused:
            pressure_traverse(
                CASE, liquid_rate=54.0 * DAY, pressure=0.5e6, start="outlet", profile_points=wrong
            )
        assert str(refused.value) == said
        with pytest.raises(InvalidInputError) as refused:
            temperature_profile(CASE, profile_points=wrong)
        assert str(refused.value) == said
        with pytest.raises(InvalidInputError) as refused:
            inflow(CASE, curve_points=wrong)
        assert str(refused.value) == said.replace("profile_points", "curve_points")
    with pytest.raises(InvalidInputError) as refused:
        operating_point(CASE, curves=1)  # type: ignore[arg-type]
    assert str(refused.value) == "curves must be true or false, got 1"
    many = inflow(CASE, curve_points=5 * MOST_POINTS).result["curve"]
    assert len(many["rate"].value) == 5 * MOST_POINTS


@pytest.mark.parametrize("point", ["pressure", "rate"])
def test_the_point_of_an_inflow_is_one_number_for_the_calculation(point: str) -> None:
    """Checked before the relationship is asked, which takes an array as well."""
    refused_points: tuple[tuple[Any, str], ...] = (
        ("9e6", "must be one number, got '9e6'"),
        (True, "must be one number, got True"),
        ([9.0e6], "must be one number, got [9000000.0]"),
        (np.array([9.0e6, 8.0e6]), "must be one number, got array([9000000., 8000000.])"),
        (math.nan, "must be finite, got nan"),
        (math.inf, "must be finite, got inf"),
    )
    for wrong, said in refused_points:
        with pytest.raises(InvalidInputError) as refused:
            inflow(CASE, **{point: wrong})
        assert str(refused.value) == f"{point} {said}"


# --------------------------------------------------------------------------- #
# Warnings are part of the answer
# --------------------------------------------------------------------------- #
def test_what_is_reported_of_a_well_is_in_the_answer_each_text_once() -> None:
    """Of the reading of the well and of the traverse, which both check its temperatures."""
    cool = {**WELL, "surface_temperature": quantity(190.0, "K")}
    asked = {**DOWN, "well": cool, "pressure": quantity(9.5, "MPa"), "start": "inlet"}
    with collect() as said:
        written = call("pressure_traverse", asked)
    assert said == []  # nothing is left for a caller that collects
    assert wrong_answer("pressure_traverse", written) == []
    messages = [(each["category"], each["message"]) for each in written["warnings"]]
    assert len(set(messages)) == len(messages)
    assert messages[0] == (
        "UnitsWarning",
        "surface_temperature = 190 K is outside 200-700 K; rodlift expects temperature in "
        "kelvin (did you pass °C or °F?)",
    )
    # The traverse names the same temperature by its own argument.
    assert messages[1] == ("UnitsWarning", messages[0][1].replace("surface", "outlet"))
    categories = {category for category, _ in messages}
    assert categories <= {
        each.__name__ for each in (UnitsWarning, CorrelationRangeWarning, RodliftWarning)
    }


def test_a_fit_that_the_library_warns_of_is_in_the_answer_of_the_inflow() -> None:
    """A test of a stimulated well in the zone where Standing's curves give no values."""
    fitted = {
        "type": "VogelIPR.from_test",
        "reservoir_pressure": quantity(20.0, "MPa"),
        "rate": quantity(100.0, "m3/d"),
        "pressure": quantity(2.0, "MPa"),
        "flow_efficiency": 2.0,
    }
    written = answered("inflow", {"inflow": fitted})
    [said] = written["warnings"]
    assert said["category"] == "CorrelationRangeWarning"
    assert "flow efficiency" in said["message"]


def test_a_rate_in_another_unit_is_reported_with_the_temperatures_as_by_a_traverse() -> None:
    """Shiu & Beggs take the rate, and the tool says of it what a traverse says."""
    asked = {
        "fluid": FLUID,
        "well": WELL,
        "liquid_rate": quantity(50000.0, "m3/d"),
        "temperature_model": "shiu_beggs",
    }
    written = answered("temperature_profile", asked)
    assert written["warnings"] == [
        {
            "category": "UnitsWarning",
            "message": "liquid_rate = 0.5787 m³/s is a liquid velocity of 192 m/s in the "
            "widest section of the pipe (0.00302 m²); rodlift expects rates in m³/s (did "
            "you pass m³/d or bbl/d?)",
        }
    ]
    case = case_of(asked)
    well = case.need("well")
    with collect() as said:
        rodlift.traverse.pressure_traverse(
            well.pipe,
            case.need("fluid"),
            liquid_rate=50000.0 * DAY,
            pressure=0.5e6,
            start="outlet",
            inlet_temperature=well.bottomhole_temperature,
            outlet_temperature=well.surface_temperature,
            temperature_model="shiu_beggs",
        )
    assert (UnitsWarning, written["warnings"][0]["message"]) in said
    # And nothing of the rate at which this well flows.
    assert answered("temperature_profile", {**asked, "liquid_rate": RATE})["warnings"] == []


def test_what_a_relationship_says_of_a_point_is_in_the_answer_of_the_inflow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No relationship of the library reports of a point of its curve: one that does."""
    real = LinearIPR.rate

    def telling(self: LinearIPR, pressure: Any) -> Any:
        report("the curve is read far below its test", CorrelationRangeWarning)
        return real(self, pressure)

    monkeypatch.setattr(LinearIPR, "rate", telling)
    asked = {"inflow": SHALLOW_INFLOW, "pressure": quantity(10.0, "bar")}
    with collect() as said:
        written = answered("inflow", asked)
    assert said == []  # nothing is left for a caller that collects
    assert written["warnings"] == [
        {"category": "CorrelationRangeWarning", "message": "the curve is read far below its test"}
    ]


def test_an_inflow_of_a_class_that_rodlift_does_not_have_is_not_named_as_a_method() -> None:
    """The catalogue has no such method: the result alone has the name of the class."""

    class OfTheUser(LinearIPR):
        pass

    answer = calculations.inflow(Case(inflow=OfTheUser(15.0e6, 1.0e-10)), pressure=10.0e6)
    assert (dict(answer.methods), answer.result["relationship"]) == ({}, "OfTheUser")


def test_what_a_traverse_notes_without_a_warning_is_in_the_answer() -> None:
    """A change of flow regime inside its segments: a note of the result of the library."""
    case = case_of(DOWN)
    well = case.need("well")
    with collect() as said:
        direct = rodlift.traverse.pressure_traverse(
            well.pipe,
            case.need("fluid"),
            liquid_rate=100.0 * DAY,
            pressure=0.5e6,
            start="outlet",
            inlet_temperature=well.bottomhole_temperature,
            outlet_temperature=well.surface_temperature,
            method="chierici",
        )
    assert direct.ok
    assert len(direct.diagnostics) == 1  # what the library keeps and does not warn of
    asked = {**DOWN, "liquid_rate": quantity(100.0, "m3/d"), "method": "chierici"}
    written = answered("pressure_traverse", asked)
    assert written["status"] == "ok"
    kept = [(each["category"], each["message"]) for each in written["warnings"]]
    assert kept == [
        (category.__name__, message)
        for category, message in calculations._once_whatever_the_numbers(
            [*said, *direct.diagnostics]
        )
    ]
    assert kept[-1] == ("RodliftWarning", direct.diagnostics[0].message)
    assert kept[-1][1].startswith("the pressure gradient jumps across the solution of ")


def test_what_a_traverse_says_at_every_step_is_in_the_answer_once() -> None:
    """A correlation for pipelines in a well: its charts are left at every step."""
    case = case_of(DOWN)
    well = case.need("well")
    with collect() as said:
        direct = rodlift.traverse.pressure_traverse(
            well.pipe,
            case.need("fluid"),
            liquid_rate=0.5 * DAY,
            pressure=0.5e6,
            start="outlet",
            inlet_temperature=well.bottomhole_temperature,
            outlet_temperature=well.surface_temperature,
            method="eaton",
        )
    reported = distinct([*said, *direct.diagnostics])
    assert len(reported) == 3  # one for each thing, with the range of its numbers
    asked = {**DOWN, "liquid_rate": quantity(0.5, "m3/d"), "method": "eaton"}
    written = answered("pressure_traverse", asked)
    assert written["result"]["end_pressure"] == quantity(direct.end_pressure, "Pa")
    kept = [(each["category"], each["message"]) for each in written["warnings"]]
    assert kept == [
        (category.__name__, message)
        for category, message in calculations._once_whatever_the_numbers(reported)
    ]
    assert [message.split(" ", 2)[:2] for _, message in kept] == [
        ["Eaton", "friction-chart"],
        ["eaton", "was"],
        ["Eaton's", "holdup"],
    ]
    assert kept == [(category.__name__, message) for category, message in reported]
    assert len(text_of(written).encode()) < 2500


@pytest.mark.parametrize("curves", [False, True])
def test_what_a_search_says_at_every_rate_is_in_the_answer_once(curves: bool) -> None:
    """A rate that looks like one in another unit, at each of the rates of the search."""
    asked = {"fluid": FLUID, "well": WELL, "inflow": FAR_TOO_PROLIFIC, "curves": curves}
    case = case_of(asked)
    well = case.need("well")
    assert well.wellhead_pressure is not None
    outflow = rodlift.nodal.tubing_outflow(
        well.pipe,
        case.need("fluid"),
        wellhead_pressure=well.wellhead_pressure,
        bottomhole_temperature=well.bottomhole_temperature,
        surface_temperature=well.surface_temperature,
    )
    direct = rodlift.nodal.operating_point(case.need("inflow"), outflow)
    assert len(direct.diagnostics) == 4  # one for each thing, whatever the number of rates
    written = answered("operating_point", asked)
    assert written["status"] == direct.status == "outflow_undefined"
    kept = [(each["category"], each["message"]) for each in written["warnings"]]
    assert kept == [
        (category.__name__, message)
        for category, message in calculations._once_whatever_the_numbers(direct.diagnostics)
    ]
    assert [category for category, _ in kept] == [
        "UnitsWarning",
        "CorrelationRangeWarning",
        "CorrelationRangeWarning",
        "RodliftWarning",
    ]
    assert kept[0][1].startswith("the maximum rate of the inflow, 23.15 m³/s, is a liquid velocity")
    # The default method of the tubing, at rates where its map has mist flow (issue #526).
    assert kept[1][1].startswith(
        "Aziz, Govier & Fogarasi: annular-mist flow, with a no-slip liquid fraction of "
    )
    assert len(text_of(written).encode()) < (4000 if curves else 2500)


def test_the_warnings_at_the_operating_point_come_before_those_of_the_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Those of the traverse at the rate that was found have the numbers of the answer.

    What the curve says of the well when it is built comes before them as it is: it is
    said once, and no rate of the search stands for it.
    """
    real = rodlift.nodal.tubing_outflow

    def tubing_outflow(*args: Any, **keywords: Any) -> Callable[[float], float]:
        outflow = real(*args, **keywords)

        def telling(rate: float) -> float:
            report(f"the chart is left at {rate * 86400.0:.3f} m³/d", RodliftWarning)
            return outflow(rate)

        report("the wellhead of this well is checked", UnitsWarning)
        report("the chart is left at 0.000 m³/d", RodliftWarning)
        return telling

    monkeypatch.setattr(rodlift.nodal, "tubing_outflow", tubing_outflow)
    written = answered("operating_point", {**FLOWING, "units": OF_THE_PAGE})
    rate = value(written, "rate")
    assert written["warnings"] == [
        {"category": "UnitsWarning", "message": "the wellhead of this well is checked"},
        {"category": "RodliftWarning", "message": "the chart is left at 0.000 m³/d"},
        {"category": "RodliftWarning", "message": f"the chart is left at {rate:.3f} m³/d"},
    ]


@given(
    drawn=st.lists(
        st.tuples(
            st.sampled_from([RodliftWarning, UnitsWarning]),
            st.sampled_from(["at {} m", "a rate of {} and {}", "nothing to count", "x{}y", "{}"]),
            st.integers() | st.floats(allow_nan=False, allow_infinity=False),
        ),
        max_size=30,
    )
)
def test_a_report_is_kept_once_whatever_its_numbers(
    drawn: list[tuple[type[Warning], str, float]],
) -> None:
    reports = [
        Diagnostic(category, text.format(number, number)) for category, text, number in drawn
    ]
    said = [(category, text) for category, text, _ in drawn]
    firsts = [reports[index] for index in range(len(drawn)) if said[index] not in said[:index]]
    kept = calculations._once_whatever_the_numbers(reports)
    assert list(kept) == firsts
    assert calculations._once_whatever_the_numbers(kept) == kept


@pytest.mark.parametrize(
    ("first", "second", "the_same"),
    [
        ("abscissa 746 is below 4000", "abscissa 745.7 is below 4000", True),
        ("stopped 0 m from its start", "stopped 3.71134 m from its start", True),
        ("velocity of 192 m/s", "velocity of 1.92e+04 m/s", True),
        ("outside -5 to 30 °C", "outside 5 to 30 °C", True),
        ("a holdup of .5", "a holdup of 0.25", True),
        ("0° to 45° from the horizontal", "0° to 90° from the horizontal", True),
        ("the area is 0.00302 m²", "the area is 0.00302 m³", False),  # a unit is no number
        ("Beggs-Robinson at 250 K", "Egbogah-Ng at 250 K", False),
        ("segment 1 of 3", "section 1 of 3", False),
    ],
)
def test_two_reports_are_one_where_only_their_numbers_differ(
    first: str, second: str, the_same: bool
) -> None:
    reports = [Diagnostic(RodliftWarning, first), Diagnostic(RodliftWarning, second)]
    kept = calculations._once_whatever_the_numbers(reports)
    assert kept == ((reports[0],) if the_same else tuple(reports))
    # And two categories are two reports, whatever they say.
    other = Diagnostic(UnitsWarning, first)
    assert calculations._once_whatever_the_numbers([reports[0], other]) == (reports[0], other)


# --------------------------------------------------------------------------- #
# Any well, in any units
# --------------------------------------------------------------------------- #
@settings(max_examples=25, deadline=None)
@given(
    data=st.data(),
    well=STRATEGIES["Well"],
    fluid=fluids(),
    liquid_rate=st.floats(1.0, 500.0),
    pressure=st.floats(2.0e5, 3.0e7),
    start=st.sampled_from(["inlet", "outlet"]),
    method=st.none() | st.sampled_from(KINDS["pressure_gradient"].names),
    points=st.none() | st.integers(2, MOST_POINTS),
    units_=shown_units("pressure_traverse"),
)
def test_any_traverse_in_any_units_is_what_the_calculation_gives(
    data: st.DataObject,
    well: Well,
    fluid: BlackOil,
    liquid_rate: float,
    pressure: float,
    start: str,
    method: str | None,
    points: int | None,
    units_: tuple[dict[str, str] | None, Units],
) -> None:
    """The same answer as the calculation on the parts that ``to_si`` makes of the data."""
    if len(well.pipe.sections) > 3:  # a march of a few sections: this is about the units
        well = Well(
            pipe=Pipe(well.pipe.sections[:3]),
            bottomhole_temperature=well.bottomhole_temperature,
            surface_temperature=well.surface_temperature,
        )
    well_given, well_in_si = with_units(well.to_dict(), data.draw, "Well")
    fluid_given, fluid_in_si = with_units(fluid.to_dict(), data.draw)
    rate_given, rate_in_si = quantity_in(data.draw, liquid_rate * DAY, "liquid_rate")
    pressure_given, pressure_in_si = quantity_in(data.draw, pressure, "pressure")
    arguments: dict[str, Any] = {
        "fluid": fluid_given,
        "well": well_given,
        "liquid_rate": rate_given,
        "pressure": pressure_given,
        "start": start,
    }
    optional = {"method": method, "profile_points": points, "units": units_[0]}
    arguments.update({name: each for name, each in optional.items() if each is not None})
    assert wrong_arguments("pressure_traverse", arguments) == []
    met: list[Diagnostic] = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # of NumPy: both answers list it
        with arithmetic(met), collect() as said:  # what the parts report when built
            case = Case(fluid=BlackOil.from_dict(fluid_in_si), well=Well.from_dict(well_in_si))
            try:
                direct: Answer | InvalidInputError = pressure_traverse(
                    case,
                    liquid_rate=rate_in_si,
                    pressure=pressure_in_si,
                    start=start,  # type: ignore[arg-type]
                    method=method,
                    profile_points=points,
                )
            except InvalidInputError as error:
                direct = error
        if isinstance(direct, InvalidInputError):
            assert refusal("pressure_traverse", arguments) == str(direct)
            return
        written = call("pressure_traverse", arguments)
    expected = Answer(
        direct.command,
        direct.result,
        status=direct.status,
        inputs=direct.inputs,
        methods=direct.methods,
        warnings=distinct([*said, *direct.warnings, *met]),
    )
    assert written == written_as_given(expected, units_[1], arguments)
    assert wrong_answer("pressure_traverse", written) == []
    assert written["status"] in TOOLS["pressure_traverse"].statuses
    assert json.loads(text_of(written)) == written
    assert len(text_of(written).encode()) < MOST_TOKENS


@settings(max_examples=60, deadline=None)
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
    points=st.none() | st.integers(2, MOST_POINTS),
    units_=shown_units("inflow"),
)
def test_any_inflow_in_any_units_is_what_the_calculation_gives(
    data: st.DataObject,
    relationship: Any,
    where: float,
    which: str | None,
    points: int | None,
    units_: tuple[dict[str, str] | None, Units],
) -> None:
    name = type(relationship).__name__
    inflow_given, inflow_in_si = with_units(relationship.to_dict(), data.draw, name)
    arguments: dict[str, Any] = {"inflow": {"type": name, **inflow_given}}
    asked: dict[str, float] = {}
    if which == "pressure":
        arguments["pressure"], asked["pressure"] = quantity_in(
            data.draw, where * relationship.reservoir_pressure, "pressure"
        )
    elif which == "rate":
        arguments["rate"], asked["rate"] = quantity_in(
            data.draw, where * relationship.max_rate, "liquid_rate"
        )
    optional = {"curve_points": points, "units": units_[0]}
    arguments.update({key: each for key, each in optional.items() if each is not None})
    assert wrong_arguments("inflow", arguments) == []
    with collect() as said:
        case = Case(inflow=type(relationship).from_dict(inflow_in_si))
        try:
            direct: Answer | InvalidInputError = inflow(case, curve_points=points, **asked)
        except InvalidInputError as error:  # a point that the conversions put off the curve
            direct = error
    if isinstance(direct, InvalidInputError):
        assert refusal("inflow", arguments) == str(direct)
        return
    expected = Answer(
        direct.command,
        direct.result,
        inputs=direct.inputs,
        methods=direct.methods,
        warnings=distinct([*said, *direct.warnings]),
    )
    written = call("inflow", arguments)
    assert written == written_as_given(expected, units_[1], arguments)
    assert wrong_answer("inflow", written) == []
    assert written["result"]["relationship"] == name
    assert len(text_of(written).encode()) < MOST_TOKENS


def test_the_same_arguments_give_the_same_answer_twice() -> None:
    for name in FLOW:
        arguments = VALID_FLOW[name][-1]
        before = json.dumps(arguments, sort_keys=True)
        assert call(name, arguments) == call(name, arguments)
        assert json.dumps(arguments, sort_keys=True) == before  # and are not changed


def test_the_shallow_well_and_the_line_of_these_tests_are_what_they_say() -> None:
    shallow = case_of({"well": SHALLOW}).need("well")
    assert shallow.pipe == Pipe(
        (
            PipeSection(length=40.0, inclination=math.radians(60.0), diameter=0.062),
            PipeSection(
                length=60.0, inclination=math.radians(90.0), diameter=0.062, roughness=5.0e-5
            ),
        )
    )
    assert shallow.wellhead_pressure == 5.0e5
    assert case_of({"inflow": SHALLOW_INFLOW}).need("inflow") == LinearIPR(
        1.5e6, 0.02 * units.M3_PER_DAY / 1000.0
    )
    assert isinstance(CASE.inflow, CompositeIPR)
    assert _tools._ENDS == ("inlet", "outlet")
