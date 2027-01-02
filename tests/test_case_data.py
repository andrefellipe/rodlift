"""A well as data: the input objects from plain data and back (#381).

Every input class has ``to_dict()`` and ``from_dict()``, and :mod:`rodlift.case` reads a
whole well from TOML or JSON. These tests hold

- the round trip: what an object writes reads back as an equal object, for every class;
- the forms of a quantity: a number in SI, text with its unit, a value with its unit;
- the refusals, each with its message and the place of what is refused;
- that the classes check the values, as they do for Python code;
- the parts of a case, its version, and the two syntaxes;
- the well of *Getting started* as a case, which gives the numbers of that page.

``tests/test_case_schema.py`` holds the JSON Schema to the same reader, and
``tests/test_kinds.py`` the kinds of quantity that both are built from.
"""

from __future__ import annotations

import copy
import dataclasses
import datetime
import importlib
import json
import math
import re
import sys
import tomllib
import traceback
import warnings
from pathlib import Path
from typing import Any, Final, Literal

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from input_strategies import AT_THE_ENDS, STRATEGIES
from rodlift import _data, _results, case, units
from rodlift._kinds import of_kind
from rodlift.case import FORMAT_VERSION, Case, SurfaceCard, Well, load, loads
from rodlift.exceptions import InvalidInputError, RodliftWarning, UnitsWarning
from rodlift.inflow import CompositeIPR, FetkovichIPR, LinearIPR, VogelIPR
from rodlift.nodal import operating_point, rod_pump_operating_point, tubing_outflow
from rodlift.pvt import BlackOil, Correlations, PVTTable, Separator, oil
from rodlift.rodpump import (
    Pump,
    PumpingUnit,
    RodPumpSystem,
    RodSection,
    RodString,
    SimulationOptions,
    SurfaceMotion,
    Tubing,
    simulate,
)
from rodlift.traverse import Pipe, PipeSection, TemperatureProfile

IN: Final = units.INCH
DAY: Final = units.M3_PER_DAY
CLASSES: Final[dict[str, Any]] = {cls.__name__: cls for cls in _data.describable()} | {"Case": Case}


def refusal(message: str) -> str:
    """A pattern for ``pytest.raises`` that is the whole of ``message``."""
    return f"^{re.escape(message)}$"


# --------------------------------------------------------------------------- #
# The round trip
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("name", sorted(STRATEGIES))
@given(data=st.data())
@settings(max_examples=50, deadline=None)
def test_what_an_object_writes_reads_back_as_an_equal_object(
    name: str, data: st.DataObject
) -> None:
    instance = data.draw(STRATEGIES[name])
    written = instance.to_dict()
    text = json.dumps(written, allow_nan=False)  # plain data, of finite numbers
    assert json.loads(text) == written  # lists and dictionaries, as JSON gives them back
    again = type(instance).from_dict(json.loads(text))
    assert type(again) is type(instance)
    assert again == instance
    # A field that the comparison of the class leaves out is in the data all the same.
    assert again.to_dict() == written
    assert instance.to_dict() == written  # and writing changes nothing


def test_the_objects_at_the_ends_of_their_ranges_read_back_equal() -> None:
    for instance in AT_THE_ENDS:
        written = instance.to_dict()
        again = type(instance).from_dict(json.loads(json.dumps(written, allow_nan=False)))
        assert again == instance
        assert again.to_dict() == written


def test_reading_leaves_the_data_as_they_were() -> None:
    data = {
        "format_version": 1,
        "fluid": {"api": 30.0, "gas_sg": 0.7, "gor": "337 scf/STB", "water_cut": "40 %"},
        "inflow": {
            "type": "LinearIPR.from_test",
            "reservoir_pressure": "9 MPa",
            "rate": "20 m3/d",
            "pressure": {"value": 5.0, "unit": "MPa"},
        },
    }
    before = copy.deepcopy(data)
    Case.from_dict(data)
    assert data == before


# --------------------------------------------------------------------------- #
# What is written
# --------------------------------------------------------------------------- #
def test_an_object_writes_every_field_in_the_unit_of_rodlift() -> None:
    rods = RodString(
        (
            RodSection(length=600.0, diameter=0.875 * IN),
            RodSection(length=900.0, diameter=0.75 * IN),
        ),
        polished_rod_diameter=1.25 * IN,
    )
    assert rods.to_dict() == {
        "sections": [
            {"length": 600.0, "diameter": 0.875 * IN},
            {"length": 900.0, "diameter": 0.75 * IN},
        ],
        "polished_rod_diameter": 1.25 * IN,
        "density": rods.density,  # a default is written too
        "elastic_modulus": rods.elastic_modulus,
        "weight_factor": rods.weight_factor,
    }
    assert list(rods.to_dict()) == [field.name for field in dataclasses.fields(RodString)]
    options = SimulationOptions(points_per_cycle=400).to_dict()
    assert options["points_per_cycle"] == 400
    assert type(options["points_per_cycle"]) is int
    assert options["cycles"] is None  # what is left out in Python is null in the data
    tubing = Tubing(inner_diameter=0.062, outer_diameter=0.073, anchored=False)
    assert tubing.to_dict()["anchored"] is False


def test_a_class_that_shares_its_place_with_others_writes_its_type() -> None:
    unit = PumpingUnit(
        geometry="class_i", a=2.8, c=2.4, p=2.9, r=0.94, k=3.8, i=2.4, strokes_per_minute=8.0
    )
    assert unit.to_dict()["type"] == "PumpingUnit"
    assert next(iter(unit.to_dict())) == "type"
    assert SurfaceMotion.harmonic(stroke_length=2.0, strokes_per_minute=8.0).to_dict()["type"] == (
        "SurfaceMotion"
    )
    assert LinearIPR(9.0e6, 1.0e-9).to_dict() == {
        "type": "LinearIPR",
        "reservoir_pressure": 9.0e6,
        "productivity_index": 1.0e-9,
    }
    # A class that stands alone in its place does not.
    for alone in (Pipe.vertical_well(1500.0, 0.062), Separator(), Correlations(), Case()):
        assert "type" not in alone.to_dict()
    assert Case().to_dict() == {"format_version": FORMAT_VERSION}


def test_a_numpy_number_is_written_as_a_number_of_python() -> None:
    numbers: dict[str, Any] = {"length": np.float64(600.0), "diameter": np.float32(0.022)}
    section = RodSection(**numbers)
    written = section.to_dict()
    assert type(written["length"]) is float
    assert type(written["diameter"]) is float
    assert RodSection.from_dict(json.loads(json.dumps(written))) == section


# --------------------------------------------------------------------------- #
# The forms of a quantity
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "diameter",
    [
        1.75 * IN,
        "1.75 in",
        "1.75in",
        "  1.75\tin ",
        "+1.75e0 in",
        "4.445 cm",
        "44.45 mm",
        {"value": 1.75, "unit": "in"},
        {"unit": "mm", "value": 44.45},
    ],
)
def test_a_quantity_is_a_number_in_si_or_a_value_with_its_unit(diameter: object) -> None:
    pump = Pump.from_dict({"plunger_diameter": diameter, "dead_space": 0.5})
    assert pump.plunger_diameter == pytest.approx(1.75 * IN, rel=1e-15)
    assert pump == Pump(plunger_diameter=pump.plunger_diameter, dead_space=0.5)


def test_the_value_read_is_the_one_that_to_si_gives() -> None:
    read = Separator.from_dict({"pressure": "100 psig", "temperature": {"value": 60, "unit": "°F"}})
    assert read.pressure == units.to_si(100.0, "psig")
    assert read.temperature == units.to_si(60.0, "degF", kind="temperature")
    assert Separator.from_dict({"pressure": 8.0e5, "temperature": 300}).pressure == 8.0e5
    assert type(Separator.from_dict({"pressure": 800000, "temperature": 300}).pressure) is float


def test_several_numbers_are_a_list_or_one_column_with_its_unit() -> None:
    expected = PVTTable(
        pressure=(10.0e5, 50.0e5, 100.0e5),
        rs=(5.0, 30.0, 60.0),
        bo=(1.05, 1.10, 1.20),
        bubble_point=100.0e5,
    )
    rest = {"rs": [5.0, 30.0, 60.0], "bo": [1.05, 1.10, 1.20], "bubble_point": "100 bar"}
    for pressure in (
        [10.0e5, 50.0e5, 100.0e5],
        {"value": [10.0, 50.0, 100.0], "unit": "bar"},
        ["10 bar", 50.0e5, {"value": 10.0, "unit": "MPa"}],  # each with its own unit
        {"value": [1.0, 5.0, 10.0], "unit": "MPa"},
    ):
        read = PVTTable.from_dict({"pressure": pressure, **rest})
        assert read.pressure == pytest.approx(expected.pressure, rel=1e-15)
        assert read.rs == expected.rs
    assert PVTTable.from_dict({"pressure": {"value": [10, 50, 100], "unit": "bar"}, **rest}) == (
        PVTTable.from_dict({"pressure": ["10 bar", "50 bar", "100 bar"], **rest})
    )
    # The temperature of the sample is a temperature, with its unit or in K, and may be left out.
    assert expected.temperature is None
    for temperature in ("97 degC", 370.15, {"value": 206.6, "unit": "°F"}):
        read = PVTTable.from_dict({"pressure": [1, 2, 3], "temperature": temperature, **rest})
        assert read.temperature == pytest.approx(370.15, rel=1e-15)


def test_a_field_of_one_number_or_several_takes_both() -> None:
    pipe = {"type": "Pipe.vertical_well", "depth": 1500.0, "diameter": 0.062}
    profile = {
        "type": "TemperatureProfile.for_pipe",
        "pipe": pipe,
        "inlet_temperature": 343.15,
        "outlet_temperature": 298.15,
    }
    one = TemperatureProfile.from_dict({**profile, "relaxation_distance": "3000 ft"})
    assert one.relaxation_distance == units.to_si(3000.0, "ft")
    several = TemperatureProfile.from_dict({**profile, "relaxation_distance": ["3000 ft"]})
    assert several.relaxation_distance == (units.to_si(3000.0, "ft"),)
    column = {"value": [3000.0], "unit": "ft"}
    assert TemperatureProfile.from_dict({**profile, "relaxation_distance": column}) == several
    assert TemperatureProfile.from_dict({**profile, "relaxation_distance": None}) == (
        TemperatureProfile.from_dict(profile)
    )


def test_a_number_without_a_unit_takes_none() -> None:
    assert BlackOil.from_dict({"api": 30, "gas_sg": 0.7, "gor": 60.0}).api == 30.0
    for api in ("30", "30 degAPI", {"value": 30.0, "unit": "1"}):
        with pytest.raises(InvalidInputError, match=r"^api: must be a number, got "):
            BlackOil.from_dict({"api": api, "gas_sg": 0.7, "gor": 60.0})


def test_an_integer_is_whole_however_it_is_written() -> None:
    assert SimulationOptions.from_dict({"points_per_cycle": 400}).points_per_cycle == 400
    read = SimulationOptions.from_dict({"points_per_cycle": 400.0, "cycles": np.int64(6)})
    assert (read.points_per_cycle, read.cycles) == (400, 6)
    assert type(read.points_per_cycle) is int
    assert type(read.cycles) is int
    for points in (400.5, True, "400", [400], math.nan, math.inf, {"value": 400, "unit": "1"}):
        with pytest.raises(InvalidInputError, match=r"^points_per_cycle: must be an integer, got "):
            SimulationOptions.from_dict({"points_per_cycle": points})
    assert SimulationOptions.from_dict({"points_per_cycle": None}).points_per_cycle is None


def test_the_kind_of_a_measured_viscosity_follows_the_flag_of_the_fluid() -> None:
    fluid = {
        "api": 30.0,
        "gas_sg": 0.7,
        "gor": 60.0,
        "correlations": {"dead_oil_viscosity": "astm_d341"},
    }
    dynamic = BlackOil.from_dict(
        {**fluid, "viscosity_reference": [["100 degF", "20 cP"], ["210 degF", "4 cP"]]}
    )
    assert dynamic.viscosity_reference == (
        (units.to_si(100.0, "degF", kind="temperature"), units.to_si(20.0, "cP")),
        (units.to_si(210.0, "degF", kind="temperature"), units.to_si(4.0, "cP")),
    )
    kinematic = BlackOil.from_dict(
        {
            **fluid,
            "viscosity_reference_kinematic": True,
            "viscosity_reference": [["100 degF", "20 cSt"], ["210 degF", "4 cSt"]],
        }
    )
    assert kinematic.viscosity_reference is not None
    assert kinematic.viscosity_reference[0][1] == units.to_si(20.0, "cSt")
    assert BlackOil.from_dict(kinematic.to_dict()) == kinematic
    with pytest.raises(
        InvalidInputError,
        match=r"^viscosity_reference\[0\]\[1\]: its unit must be a unit of viscosity, one of "
        r"Pa.s, mPa.s, cP, got 'cSt', which is a unit of kinematic_viscosity$",
    ):
        BlackOil.from_dict(
            {**fluid, "viscosity_reference": [["100 degF", "20 cSt"], ["210 degF", "4 cSt"]]}
        )
    with pytest.raises(
        InvalidInputError,
        match=r"^viscosity_reference\[1\]\[1\]: its unit must be a unit of kinematic",
    ):
        BlackOil.from_dict(
            {
                **fluid,
                "viscosity_reference_kinematic": True,
                "viscosity_reference": [["100 degF", "20 cSt"], ["210 degF", "4 cP"]],
            }
        )


@pytest.mark.parametrize(
    ("text", "syntax"),
    [
        ("format_version = 1\n[fluid]\napi = 30\ngas_sg = 0.7\ngor = 60\n%s", "toml"),
        ('{"format_version": 1, "fluid": {"api": 30, "gas_sg": 0.7, "gor": 60%s}}', "json"),
    ],
    ids=["toml", "json"],
)
def test_a_fluid_without_a_measured_viscosity_may_say_so_with_an_empty_list(
    text: str, syntax: Literal["toml", "json"]
) -> None:
    empty = {"toml": "viscosity_reference = []\n", "json": ', "viscosity_reference": []'}[syntax]
    assert loads(text % empty, syntax) == loads(text % "", syntax)


def test_a_gauge_pressure_is_read_where_a_pressure_is_and_not_where_a_difference_is() -> None:
    assert Separator.from_dict({"pressure": "100 psig", "temperature": 300.0}).pressure == (
        pytest.approx((100.0 + 14.696) * units.PSI, rel=1e-5)
    )
    counterbalance = CLASSES["AirCounterbalance"].from_dict(
        {
            "area_factor": "52.5 in2",
            "unbalance_pressure": "150 psi",
            "bottom_pressure": "350 psi",
            "top_pressure": {"value": 290.0, "unit": "psi"},
        }
    )
    assert counterbalance.bottom_pressure == 350.0 * units.PSI  # above the atmosphere, as given
    with pytest.raises(
        InvalidInputError,
        match=r"^bottom_pressure: its unit must be a unit of pressure_difference, one of Pa, kPa, "
        r"MPa, bar, psi, kgf/cm2, got 'psig', which is a unit of pressure$",
    ):
        CLASSES["AirCounterbalance"].from_dict(
            {
                "area_factor": "52.5 in2",
                "unbalance_pressure": "150 psi",
                "bottom_pressure": "350 psig",
                "top_pressure": "290 psi",
            }
        )


# --------------------------------------------------------------------------- #
# The refusals of the form, each with its message
# --------------------------------------------------------------------------- #
FLUID: Final[dict[str, Any]] = {"api": 30.0, "gas_sg": 0.7, "gor": 60.0}
RODS: Final[dict[str, Any]] = {
    "sections": [
        {"length": 600.0, "diameter": "0.875 in"},
        {"length": 900.0, "diameter": "0.75 in"},
    ],
    "polished_rod_diameter": "1.25 in",
}
ROD_PUMP: Final[dict[str, Any]] = {
    "rods": RODS,
    "tubing": {"inner_diameter": "2.441 in", "outer_diameter": "2.875 in", "anchored": True},
    "pump": {"plunger_diameter": "1.75 in", "dead_space": 0.5},
    "motion": {"type": "SurfaceMotion.harmonic", "stroke_length": "86 in", "strokes_per_minute": 8},
}
_FIELDS_OF_A_FLUID: Final = (
    "api, gas_sg, gor, water_cut, water_sg, y_n2, y_co2, y_h2s, separator, correlations, "
    "pour_point, viscosity_reference, viscosity_reference_kinematic and pvt_table"
)
_FORMS_OF_A_GOR: Final = (
    "a number in m3/m3, or a value with its unit, as '2.5 scf/STB' or "
    "{'value': 2.5, 'unit': 'scf/STB'}"
)
_INFLOWS: Final = (
    "LinearIPR, LinearIPR.from_test, VogelIPR, VogelIPR.from_test, FetkovichIPR, "
    "FetkovichIPR.from_test, FetkovichIPR.from_tests, WigginsIPR, WigginsIPR.from_test, "
    "CompositeIPR and CompositeIPR.from_test"
)
_A_CASE: Final = (
    "a case must be a mapping with format_version and the parts of the case (fluid, well, "
    "inflow, rod_pump and options)"
)


def _fluid(**more: object) -> dict[str, Any]:
    return {"format_version": 1, "fluid": {**FLUID, **more}}


def _rod_pump(**more: object) -> dict[str, Any]:
    return {"format_version": 1, "fluid": FLUID, "rod_pump": {**ROD_PUMP, **more}}


REFUSED: Final[dict[str, tuple[Any, str]]] = {
    # The case itself
    "not a mapping": ([1, 2], f"{_A_CASE}, got [1, 2]"),
    "a key that is no text": (
        {"format_version": 1, 3: 4},
        f"{_A_CASE}, got {{'format_version': 1, 3: 4}}",
    ),
    "no version": (
        {"fluid": FLUID},
        "format_version: is missing: a case states the version of its format, which is 1 for "
        "this release of rodlift",
    ),
    "a later version": (
        {"format_version": 2},
        "format_version: is 2, and this release of rodlift reads the version 1: a later "
        "release wrote these data, and reads them",
    ),
    "a version as text": (
        {"format_version": "1"},
        "format_version: must be the integer 1, got '1'",
    ),
    "a version as a flag": (
        {"format_version": True},
        "format_version: must be the integer 1, got true",
    ),
    "a version of zero": ({"format_version": 0}, "format_version: must be the integer 1, got 0"),
    "a version and a half": (
        {"format_version": 1.5},
        "format_version: must be the integer 1, got 1.5",
    ),
    "a part that is none": (
        {"format_version": 1, "fluids": FLUID},
        "a case has no part 'fluids': did you mean 'fluid'? it has fluid, well, inflow, "
        "rod_pump and options",
    ),
    "a part far from any": (
        {"format_version": 1, "notes": "of mine"},
        "a case has no part 'notes': it has fluid, well, inflow, rod_pump and options",
    ),
    "a schema that is no text": (
        {"format_version": 1, "$schema": 3},
        "$schema: must be text, got 3",
    ),
    # An object
    "an object that is no mapping": (
        {"format_version": 1, "fluid": 3},
        "fluid: must be a mapping with the fields of a BlackOil, got 3",
    ),
    "a key that is no field": (
        _fluid(watercut=0.4),
        "fluid: BlackOil has no field 'watercut': did you mean 'water_cut'? it has "
        f"{_FIELDS_OF_A_FLUID}",
    ),
    "a key far from any field": (
        _fluid(zzz=0.4),
        f"fluid: BlackOil has no field 'zzz': it has {_FIELDS_OF_A_FLUID}",
    ),
    "fields left out": (
        {"format_version": 1, "fluid": {"api": 30.0}},
        "fluid: gas_sg and gor are missing: BlackOil needs api, gas_sg and gor",
    ),
    "one field left out": (
        {"format_version": 1, "fluid": {"api": 30.0, "gor": 60.0}},
        "fluid: gas_sg is missing: BlackOil needs api, gas_sg and gor",
    ),
    "an object inside that is no mapping": (
        _fluid(separator=[8.0e5, 300.0]),
        "fluid.separator: must be a mapping with the fields of a Separator, got [800000.0, 300.0]",
    ),
    # A quantity
    "a unit of another kind": (
        _fluid(gor="60 psi"),
        "fluid.gor: its unit must be a unit of gas_oil_ratio, one of m3/m3, scf/STB, got 'psi', "
        "which is a unit of pressure, of pressure_difference and of stress",
    ),
    "a unit of another kind, with its value": (
        _fluid(gor={"value": 60, "unit": "psi"}),
        "fluid.gor.unit: must be a unit of gas_oil_ratio, one of m3/m3, scf/STB, got 'psi', "
        "which is a unit of pressure, of pressure_difference and of stress",
    ),
    "a unit that is none": (
        _fluid(gor="60 furlongs"),
        "fluid.gor: its unit must be a unit of gas_oil_ratio, one of m3/m3, scf/STB, got "
        "'furlongs'",
    ),
    "a number as text": (
        _fluid(gor="60"),
        "fluid.gor: a quantity must be a number followed by its unit, as in '150 psi', got '60'",
    ),
    "a unit without its value": (
        _fluid(gor={"unit": "scf/STB"}),
        "fluid.gor: a value with its unit has the keys 'value' and 'unit': this one has no value",
    ),
    "a value without its unit": (
        _fluid(gor={"value": 337.0}),
        "fluid.gor: a value with its unit has the keys 'value' and 'unit': this one has no unit",
    ),
    "a value with its unit and more": (
        _fluid(gor={"value": 1, "unit": "scf/STB", "note": 1}),
        "fluid.gor: a value with its unit has the keys 'value' and 'unit': this one has also "
        "'note'",
    ),
    "a value that is text": (
        _fluid(gor={"value": "60", "unit": "scf/STB"}),
        "fluid.gor.value: must be one number, got '60'",
    ),
    "several values for one number": (
        _fluid(gor={"value": [60], "unit": "scf/STB"}),
        "fluid.gor.value: must be one number, got [60]",
    ),
    "a unit that is no text": (
        _fluid(gor={"value": 60, "unit": 3}),
        "fluid.gor.unit: must be the name of a unit, as text, got 3",
    ),
    "a unit with a space": (
        _fluid(gor={"value": 337.0, "unit": "scf/STB "}),
        "fluid.gor.unit: must be the name of a unit alone, got 'scf/STB '",
    ),
    "a flag for a number": (_fluid(gor=True), f"fluid.gor: must be {_FORMS_OF_A_GOR}, got true"),
    "a list for a number": (
        _fluid(gor=[60.0]),
        f"fluid.gor: must be {_FORMS_OF_A_GOR}, got [60.0]",
    ),
    "nothing for a number": (_fluid(gor=None), f"fluid.gor: must be {_FORMS_OF_A_GOR}, got null"),
    "a number with a unit where none is": (
        _fluid(api={"value": 30, "unit": "m"}),
        "fluid.api: must be a number, got {'unit': 'm', 'value': 30}",
    ),
    "a number that is not finite": (
        _fluid(gor=math.inf),
        "fluid.gor: data hold finite numbers, neither NaN nor infinity, got inf",
    ),
    "a number that no float holds": (
        _fluid(gor=10**400),
        "fluid.gor: must be a number that a float holds, got "
        "100000000000000000...0000000000000000000",
    ),
    "a number with its unit that is not finite": (
        _fluid(gor="1e400 scf/STB"),
        "fluid.gor: data hold finite numbers, neither NaN nor infinity, got '1e400 scf/STB'",
    ),
    # Other values
    "a number for a flag": (
        _fluid(viscosity_reference_kinematic=1),
        "fluid.viscosity_reference_kinematic: must be true or false, got 1",
    ),
    "a number for a name": (
        _fluid(correlations={"oil_fvf": 3}),
        "fluid.correlations.oil_fvf: must be text, such as 'standing', 'vazquez_beggs', 'glaso' "
        "and 'kartoatmodjo_schmidt', got 3",
    ),
    "a number for free text": (
        {"format_version": 1, "options": {"tubing_correlation": 3}},
        "options.tubing_correlation: must be text, such as 'poettmann_carpenter', "
        "'baxendell_thomas', 'fancher_brown', 'hagedorn_brown' and others, got 3",
    ),
    "a row of another length": (
        _fluid(viscosity_reference=[["100 degF", "20 cP", 3]]),
        "fluid.viscosity_reference[0]: must be a list of 2 values, got ['100 degF', '20 cP', 3]",
    ),
    "a row that is no list": (
        _fluid(viscosity_reference=["100 degF"]),
        "fluid.viscosity_reference[0]: must be a list of 2 values, got '100 degF'",
    ),
    "one number for several": (
        _fluid(pvt_table={"pressure": 3.0, "rs": [5.0], "bo": [1.05], "bubble_point": 1.0e7}),
        "fluid.pvt_table.pressure: must be a list of numbers in Pa, or "
        "{'value': [...], 'unit': ...}, got 3.0",
    ),
    "text among several numbers": (
        _fluid(
            pvt_table={"pressure": ["10 bar", "x"], "rs": [5.0], "bo": [1.05], "bubble_point": 1e7}
        ),
        "fluid.pvt_table.pressure[1]: a quantity must be a number followed by its unit, as in "
        "'150 psi', got 'x'",
    ),
    "a column whose values are no list": (
        _fluid(
            pvt_table={
                "pressure": {"value": 3.0, "unit": "bar"},
                "rs": [5.0],
                "bo": [1.05],
                "bubble_point": 1.0e7,
            }
        ),
        "fluid.pvt_table.pressure.value: must be a list of numbers, got 3.0",
    ),
    "a text that is beyond a float in the unit of the field": (
        _fluid(separator={"pressure": "1e308 kPa", "temperature": 300.0}),
        "fluid.separator.pressure: data hold finite numbers, neither NaN nor infinity, "
        "got '1e308 kPa'",
    ),
    "a value with its unit that is beyond a float in the unit of the field": (
        _fluid(separator={"pressure": {"value": 1.0e308, "unit": "kPa"}, "temperature": 300.0}),
        "fluid.separator.pressure: data hold finite numbers, neither NaN nor infinity, "
        "got {'unit': 'kPa', 'value': 1e+308}",
    ),
    "a column with its unit that is not finite": (
        _fluid(
            pvt_table={
                "pressure": {"value": [1.0, 1.0e308], "unit": "MPa"},
                "rs": [5.0, 30.0],
                "bo": [1.05, 1.1],
                "bubble_point": 1.0e7,
            }
        ),
        "fluid.pvt_table.pressure.value: data hold finite numbers, neither NaN nor infinity, "
        "got [1.0, 1e+308]",
    ),
    "a family that is no mapping": (
        {"format_version": 1, "inflow": 3},
        "inflow: must be a mapping with the fields of a LinearIPR, VogelIPR, FetkovichIPR, "
        "WigginsIPR or CompositeIPR, got 3",
    ),
    "a list that is none, of objects": (
        _rod_pump(rods={"sections": 3, "polished_rod_diameter": 0.03}),
        "rod_pump.rods.sections: must be a list, got 3",
    ),
    # The type of an object
    "a family without its type": (
        {"format_version": 1, "inflow": {"reservoir_pressure": 9e6, "max_rate": 1e-4}},
        f"inflow.type: is missing: it says what the fields describe, one of {_INFLOWS}",
    ),
    "a type that is none": (
        {"format_version": 1, "inflow": {"type": "Vogel", "reservoir_pressure": 9e6}},
        f"inflow.type: must be one of {_INFLOWS}, got 'Vogel'",
    ),
    "a type that is no text": (
        {"format_version": 1, "inflow": {"type": 3}},
        f"inflow.type: must be one of {_INFLOWS}, got 3",
    ),
    "a field of another class of the family": (
        {
            "format_version": 1,
            "inflow": {"type": "VogelIPR", "reservoir_pressure": 9e6, "max_rate": 1e-4},
        },
        "inflow: VogelIPR has no field 'max_rate': did you mean 'max_rate_undamaged'? it has "
        "reservoir_pressure, max_rate_undamaged and flow_efficiency",
    ),
    "arguments of a class method left out": (
        {"format_version": 1, "inflow": {"type": "VogelIPR.from_test", "reservoir_pressure": 9e6}},
        "inflow: rate and pressure are missing: VogelIPR.from_test needs reservoir_pressure, "
        "rate and pressure",
    ),
    "a key that is no argument of the class method": (
        {
            "format_version": 1,
            "inflow": {
                "type": "VogelIPR.from_test",
                "reservoir_pressure": 9e6,
                "rate": "20 m3/d",
                "pressure": "5 MPa",
                "max_rate": 3,
            },
        },
        "inflow: VogelIPR.from_test has no argument 'max_rate': did you mean 'rate'? it has "
        "reservoir_pressure, rate, pressure and flow_efficiency",
    ),
    "a class method of another class": (
        {
            "format_version": 1,
            "well": {
                "pipe": {"type": "Pipe.vertical", "depth": 1500.0},
                "bottomhole_temperature": 343.15,
                "surface_temperature": 298.15,
            },
        },
        "well.pipe.type: must be one of Pipe, Pipe.vertical_well and Pipe.straight, got "
        "'Pipe.vertical'",
    ),
    "a motion without its type": (
        _rod_pump(motion={"stroke_length": 2.0, "strokes_per_minute": 8}),
        "rod_pump.motion.type: is missing: it says what the fields describe, one of PumpingUnit, "
        "SurfaceMotion and SurfaceMotion.harmonic",
    ),
    # The rod pump and the fluid of the case
    "a rod pump without a fluid": (
        {"format_version": 1, "rod_pump": ROD_PUMP},
        "rod_pump: a rod pump pumps the fluid of the case, which has no fluid",
    ),
    "a rod pump with a fluid of its own": (
        _rod_pump(fluid=FLUID),
        "rod_pump: fluid is not given here: it is the fluid of the case",
    ),
    "a rod pump without its parts": (
        {"format_version": 1, "fluid": FLUID, "rod_pump": {"rods": RODS}},
        "rod_pump: tubing, pump and motion are missing: RodPumpSystem needs rods, tubing, pump "
        "and motion",
    ),
    "a flag as text": (
        _rod_pump(tubing={"inner_diameter": 0.062, "outer_diameter": 0.073, "anchored": "yes"}),
        "rod_pump.tubing.anchored: must be true or false, got 'yes'",
    ),
}


@pytest.mark.parametrize("label", sorted(REFUSED))
def test_data_of_another_form_are_refused_with_the_place_and_the_reason(label: str) -> None:
    data, message = REFUSED[label]
    with pytest.raises(InvalidInputError, match=refusal(message)):
        Case.from_dict(data)


def test_a_refusal_shows_a_large_value_in_a_few_words() -> None:
    with pytest.raises(InvalidInputError) as refused:
        Case.from_dict(_fluid(gor=list(range(100_000))))
    assert (
        str(refused.value) == f"fluid.gor: must be {_FORMS_OF_A_GOR}, got [0, 1, 2, 3, 4, 5, ...]"
    )
    for long in ("x" * 100_000, "5 " + "x" * 100_000, {"value": 5.0, "unit": "x" * 100_000}):
        with pytest.raises(InvalidInputError) as refused:
            Case.from_dict(_fluid(gor=long))
        assert len(str(refused.value)) < 300
    # A number with its unit is read however much room it has around it.
    assert Case.from_dict(_fluid(gor=" " * 1000 + "337 scf/STB" + " " * 1000)).need(
        "fluid"
    ).gor == (units.to_si(337.0, "scf/STB"))


_LONG: Final = "k" * 100_000
_SHORT: Final = f"'{'k' * 27}...{'k' * 28}'"
"""``_LONG`` as a message shows it."""
_HUGE: Final = 10**5000
_DIGITS: Final = "<an integer of about 5000 digits>"
"""``_HUGE`` as a message shows it: Python does not write out a whole number of over 4300 digits."""
_NESTED: Final = {
    "a" * 50: {"b" * 50: {"c" * 50: ["d" * 50] * 9}, "f" * 50: "g" * 70},
    "h": [1.0] * 50,
}
_A_GOR: Final = (
    "must be a number in m3/m3, or a value with its unit, as '2.5 scf/STB' or "
    "{'value': 2.5, 'unit': 'scf/STB'}"
)
_BOTH_KEYS: Final = "a value with its unit has the keys 'value' and 'unit'"
SHOWN_SHORT: Final[dict[str, tuple[Any, str]]] = {
    "a key of a case": (
        {"format_version": 1, _LONG: 1},
        f"a case has no part {_SHORT}: it has fluid, well, inflow, rod_pump and options",
    ),
    "a key of a class": (
        _fluid(separator={_LONG: 1}),
        f"fluid.separator: Separator has no field {_SHORT}: it has pressure and temperature",
    ),
    "a key beside a value and its unit": (
        _fluid(gor={"value": 60.0, "unit": "m3/m3", _LONG: 1}),
        f"fluid.gor: {_BOTH_KEYS}: this one has also {_SHORT}",
    ),
    "many keys beside a value and its unit": (
        _fluid(
            gor={"value": 60.0, "unit": "m3/m3", **{f"key{index}": 1 for index in range(10_000)}}
        ),
        f"fluid.gor: {_BOTH_KEYS}: this one has also 'key0', 'key1', 'key10', 'key100' and 9996 "
        "others",
    ),
    "a unit that is a list of long texts": (
        _fluid(gor={"value": 60.0, "unit": [_LONG] * 2}),
        f"fluid.gor.unit: must be the name of a unit, as text, got [{_SHORT}, {_SHORT}]",
    ),
    "a type": (
        _rod_pump(motion={"type": _LONG}),
        f"rod_pump.motion.type: must be one of PumpingUnit, SurfaceMotion and "
        f"SurfaceMotion.harmonic, got {_SHORT}",
    ),
    "a whole number of 5001 digits": (
        _fluid(gor=_HUGE),
        f"fluid.gor: must be a number that a float holds, got {_DIGITS}",
    ),
    "a negative one": (
        _fluid(gor=-_HUGE),
        "fluid.gor: must be a number that a float holds, got "
        "<a negative integer of about 5000 digits>",
    ),
    "one in a list": (_fluid(gor=[_HUGE, 1.0]), f"fluid.gor: {_A_GOR}, got [{_DIGITS}, 1.0]"),
    "one with a unit": (
        _fluid(gor={"value": _HUGE, "unit": "m3/m3"}),
        f"fluid.gor.value: must be a number that a float holds, got {_DIGITS}",
    ),
    "one as the version": (
        {"format_version": _HUGE},
        f"format_version: is {_DIGITS}, and this release of rodlift reads the version 1: a later "
        "release wrote these data, and reads them",
    ),
    "one as a key": (
        {"format_version": 1, _HUGE: 1},
        f"{_A_CASE}, got {{'format_version': 1, {_DIGITS}: 1}}",
    ),
    "one as a key beside a value and its unit": (
        _fluid(gor={"value": 60.0, "unit": "m3/m3", _HUGE: 1}),
        f"fluid.gor: {_BOTH_KEYS}: this one has also {_DIGITS}",
    ),
    "one as a unit": (
        _fluid(gor={"value": 60.0, "unit": _HUGE}),
        f"fluid.gor.unit: must be the name of a unit, as text, got {_DIGITS}",
    ),
    "one in a field that is a whole number": (
        {"format_version": 1, "options": {"cycles": _HUGE}},
        f"options.cycles: must be an integer that 64 bits hold, got {_DIGITS}",
    ),
    "one as a type": (
        _rod_pump(motion={"type": _HUGE}),
        f"rod_pump.motion.type: must be one of PumpingUnit, SurfaceMotion and "
        f"SurfaceMotion.harmonic, got {_DIGITS}",
    ),
}


@pytest.mark.parametrize("label", sorted(SHOWN_SHORT))
def test_a_refusal_shows_a_long_key_and_a_number_of_many_digits_short(
    label: str,
) -> None:
    data, message = SHOWN_SHORT[label]
    with pytest.raises(InvalidInputError) as refused:
        Case.from_dict(data)
    assert str(refused.value) == message
    assert len(message) < 400


def test_a_value_is_written_into_a_message_with_200_characters_at_most() -> None:
    """Mappings in a mapping, each of them shortened, are shortened once more as a whole."""
    with pytest.raises(InvalidInputError) as refused:
        Case.from_dict(_fluid(gor=_NESTED))
    start, _, echo = str(refused.value).partition(", got ")
    assert start == f"fluid.gor: {_A_GOR}"
    assert len(echo) == 199
    assert echo.startswith(f"{{'{'a' * 50}': {{'{'b' * 40}")
    assert "..." in echo
    assert echo.endswith("'h': [1.0, 1.0, 1.0, 1.0, 1.0, 1.0, ...]}")
    assert _data.short("k" * 200) == _SHORT
    assert _data.short(list(range(100_000))) == "[0, 1, 2, 3, 4, 5, ...]"


def test_a_message_of_a_class_shows_a_long_name_in_a_few_words() -> None:
    with pytest.raises(InvalidInputError) as refused:
        Case.from_dict(_fluid(correlations={"oil_fvf": _LONG}))
    assert str(refused.value) == (
        f"fluid.correlations: unknown oil FVF method '{'k' * 27}...{'k' * 28}'; "
        "valid: standing, vazquez_beggs, glaso, kartoatmodjo_schmidt"
    )


def test_a_message_comes_without_its_middle_beyond_1000_characters() -> None:
    whole = "s" + "k" * 998 + "e"
    assert _data.bounded(whole) == whole
    assert _data.bounded(f"{whole}e") == f"s{'k' * 496} ... {'k' * 495}ee"
    assert len(_data.bounded(f"{whole}e")) == 999
    assert str(_data.refuse("fluid", whole)) == f"fluid: s{'k' * 489} ... {'k' * 496}e"


def test_a_message_of_a_parser_comes_without_its_middle_beyond_1000_characters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The parser of TOML writes the name of a table that is declared twice whole."""
    with pytest.raises(InvalidInputError, match=r"^not valid TOML: ") as refused:
        loads(f"[{_LONG}]\n[{_LONG}]\n", "toml")
    assert len(str(refused.value)) <= 1000

    def refuses(text: str, **_: object) -> None:
        raise ValueError(text)

    for syntax, module in (("JSON", json), ("TOML", tomllib)):
        monkeypatch.setattr(module, "loads", refuses)
        with pytest.raises(InvalidInputError) as refused:
            loads(_LONG, syntax.lower())  # type: ignore[arg-type]
        message = str(refused.value)
        assert message == f"not valid {syntax}: {'k' * (497 - len(syntax) - 12)} ... {'k' * 497}"
        assert len(message) == 999


def test_a_whole_number_is_one_that_64_bits_hold() -> None:
    """The whole numbers of data are the integers that a reader of TOML is to take.

    Python holds a larger one, and beyond 4300 digits it writes it neither as text nor as
    JSON, so that what was read could not be written again.
    """
    for count in (2**63 - 1, -(2**63)):
        read = Case.from_dict({"format_version": 1, "options": {"cycles": count}})
        assert read.options is not None
        assert read.options.cycles == count
        assert Case.from_dict(json.loads(json.dumps(read.to_dict()))) == read
    refused: dict[float, str] = {
        2**63: "9223372036854775808",
        -(2**63) - 1: "-9223372036854775809",
        1e300: "1e+300",
        -_HUGE: "<a negative integer of about 5000 digits>",
    }
    for beyond, echo in refused.items():
        message = f"options.cycles: must be an integer that 64 bits hold, got {echo}"
        with pytest.raises(InvalidInputError, match=refusal(message)):
            Case.from_dict({"format_version": 1, "options": {"cycles": beyond}})
    # What the reader refuses is not written: an object of Python code holds such a number.
    for large in (2**63, -(2**63) - 1, _HUGE):
        message = (
            f"SimulationOptions.cycles is {_data.short(large)}, and data hold whole numbers of "
            "64 bits"
        )
        with pytest.raises(ValueError, match=refusal(message)) as unwritten:
            SimulationOptions(cycles=large).to_dict()
        assert type(unwritten.value) is ValueError
    # A hexadecimal number of TOML has as many digits as one likes.
    text = f"format_version = 1\n[options]\npoints_per_cycle = 0x{'f' * 5000}\n"
    message = (
        "options.points_per_cycle: must be an integer that 64 bits hold, got "
        "<an integer of about 6021 digits>"
    )
    with pytest.raises(InvalidInputError, match=refusal(message)):
        loads(text, "toml")


def test_a_whole_number_is_shown_under_the_lowest_limit_that_python_takes() -> None:
    """Python can be told to write no whole number of over 640 digits, and no fewer."""
    limit = sys.get_int_max_str_digits()
    digits = str(2**2000 - 1)
    assert len(digits) == 603
    sys.set_int_max_str_digits(sys.int_info.str_digits_check_threshold)
    try:
        assert sys.get_int_max_str_digits() == 640
        assert _data.short(2**2000 - 1) == f"{digits[:18]}...{digits[-19:]}"
        assert _data.short(2**2000) == "<an integer of about 602 digits>"
        assert _data.short(10**700) == "<an integer of about 700 digits>"
        assert _data.short([-(10**700)]) == "[<a negative integer of about 700 digits>]"
    finally:
        sys.set_int_max_str_digits(limit)


def test_the_arguments_of_python_are_shown_short_too() -> None:
    with pytest.raises(
        InvalidInputError, match=refusal(f"syntax must be 'toml' or 'json', got {_SHORT}")
    ):
        loads("{}", _LONG)  # type: ignore[arg-type]
    with pytest.raises(
        InvalidInputError, match=refusal("syntax must be 'toml' or 'json', got None")
    ):
        loads("{}", None)  # type: ignore[arg-type]
    parts = "fluid, well, inflow, rod_pump and options"
    with pytest.raises(
        InvalidInputError, match=refusal(f"part must be one of {parts}, got {_SHORT}")
    ):
        Case().need(_LONG)  # type: ignore[call-overload]
    with pytest.raises(
        InvalidInputError, match=refusal(f"position must be a sequence of numbers, got {_SHORT}")
    ):
        SurfaceCard(position=_LONG, load=[1.0] * 8, strokes_per_minute=8.0)  # type: ignore[arg-type]
    twice = f'{{"{_LONG}": 1, "{_LONG}": 2}}'
    with pytest.raises(
        InvalidInputError,
        match=refusal(f"not valid JSON for a case: the key {_SHORT} is written twice"),
    ):
        loads(twice, "json")


def test_data_that_hold_themselves_are_refused_and_not_followed() -> None:
    state: dict[str, Any] = {
        "vsl": 1.0,
        "vsg": 2.0,
        "rho_l": 800.0,
        "rho_g": 50.0,
        "mu_l": 1e-3,
        "mu_g": 1e-5,
        "sigma": 0.02,
        "diameter": 0.062,
        "pressure": 5.0e6,
    }
    state["upstream"] = state
    with pytest.raises(
        InvalidInputError, match=refusal("the data are too deep, one object inside the other")
    ):
        CLASSES["FlowState"].from_dict(state)


# --------------------------------------------------------------------------- #
# Whatever the data
# --------------------------------------------------------------------------- #
_UNITS: Final = (
    "m",
    "in",
    "psi",
    "psig",
    "degC",
    "%",
    "1",
    "bbl/d",
    "cP",
    "1/min",
    "",
    " m",
    "ell",
)
_TYPES: Final = (*sorted(CLASSES), *sorted(_data._METHOD_KINDS), "", "Pipe.nothing")
_KEYS: Final = (
    *("type", "value", "unit", "format_version", "$schema", "sections", "fluid", "pipe"),
    *("length", "diameter", "api", "pressure", "position", "upstream", "motion", "k" * 5000),
)
#: What JSON or TOML can hold, and what Python alone can.
_ODD: Final = (
    *(10**400, -(10**400), math.inf, math.nan, 1e308, -0.0, "nan m", "1e400 m", "2,5 m"),
    *("1e308 psi", {"value": 1e308, "unit": "psi"}),  # a float, and none in the unit of a field
    "k" * 5000,  # which no message should write out
    *(
        b"bytes",
        datetime.date(1979, 5, 27),
        datetime.time(7, 32),
        (1, 2),
        frozenset({1}),
        object,
        1j,
    ),
)
_LEAVES: Final = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(),
    st.floats(),
    st.floats(-10.0, 1.0e4),
    st.text(max_size=8),
    st.sampled_from(_UNITS),
    st.sampled_from(_TYPES),
    st.sampled_from(_ODD),
    st.builds(
        "{} {}".format, st.floats(allow_nan=False, allow_infinity=False), st.sampled_from(_UNITS)
    ),
)


def _mappings(inner: st.SearchStrategy[Any]) -> st.SearchStrategy[dict[str, Any]]:
    return st.dictionaries(st.sampled_from(_KEYS) | st.text(max_size=6), inner, max_size=5)


ANYTHING: Final = st.recursive(
    _LEAVES,
    lambda inner: st.one_of(
        st.lists(inner, max_size=5),
        _mappings(inner),
        st.builds(
            lambda value, unit: {"value": value, "unit": unit}, inner, st.sampled_from(_UNITS)
        ),
        st.builds(
            lambda name, rest: {"type": name, **rest}, st.sampled_from(_TYPES), _mappings(inner)
        ),
    ),
    max_leaves=12,
)
#: Values that no message should write out, by a name: Python does not write a whole number
#: of over 4300 digits at all, and so neither can a report of Hypothesis that has one.
_LARGE: Final[dict[str, Any]] = {
    "a whole number of 5001 digits": _HUGE,
    "a negative one": -_HUGE,
    "one in a list": [_HUGE, 1.0],
    "one with a unit": {"value": _HUGE, "unit": "m"},
    "several with a unit": {"value": [_HUGE, _HUGE], "unit": "m"},
    "one as a key": {_HUGE: 1.0},
    "one as a type": {"type": _HUGE},
    "a long text": _LONG,
    "a long text after a number": f"5 {_LONG}",
    "a number of 100,000 digits with a unit": f"{'1' * 100_000} m",
    "a long unit": {"value": 1.0, "unit": _LONG},
    "a long type": {"type": _LONG},
    "a long key": {_LONG: 1.0},
    "a long key beside a value and its unit": {"value": 1.0, "unit": "m", _LONG: 1.0},
    "many keys beside a value and its unit": {"value": 1.0, "unit": "m"}
    | {f"key{index}": 1.0 for index in range(1000)},
    "one as a key beside a value and its unit": {"value": 1.0, "unit": "m", _HUGE: 1.0},
    "one as a unit": {"value": 1.0, "unit": _HUGE},
    "long texts as a unit": {"value": 1.0, "unit": [_LONG] * 50},
    "many numbers": [1.0] * 10_000,
    "many long texts": [_LONG] * 50,
    "many mappings": [{_LONG: {_LONG: [_LONG] * 9}}] * 50,
}
#: The modules of the reader, and of what it calls that is no class of the library. A
#: failure whose traceback passes through no other module of rodlift is the reader's own.
_READER: Final = ("_data.py", "_echo.py", "_kinds.py", "_validate.py", "case.py", "units.py")
_PACKAGE: Final = Path(_data.__file__).parent


def _in_a_class(error: BaseException) -> bool:
    """Whether ``error`` was raised while a class of the library checked its arguments."""
    files = (Path(frame.filename) for frame in traceback.extract_tb(error.__traceback__))
    return any(
        _PACKAGE in file.parents and file.relative_to(_PACKAGE).as_posix() not in _READER
        for file in files
    )


def _places(data: Any, path: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    """The paths to every value of plain data, the data themselves first."""
    inner: Any = ()
    if isinstance(data, dict):
        inner = data.items()
    elif isinstance(data, list):
        inner = enumerate(data)
    return [path, *(place for key, value in inner for place in _places(value, (*path, key)))]


def _with(data: Any, path: tuple[Any, ...], value: object, how: str) -> Any:
    """``data`` with ``value`` at ``path``, without what is there, or with its key renamed."""
    if not path:
        return value
    copied: Any = dict(data) if isinstance(data, dict) else list(data)
    if path[1:]:
        copied[path[0]] = _with(copied[path[0]], path[1:], value, how)
    elif how == "remove":
        del copied[path[0]]
    elif how == "rename" and isinstance(copied, dict):
        copied[str(value)[:12]] = copied.pop(path[0])
    else:
        copied[path[0]] = value
    return copied


def test_a_failure_of_the_reader_is_told_from_one_inside_a_class(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The test below holds the first and lets the second pass: this is how it tells them."""

    def fails(*_: object, **__: object) -> None:
        raise ZeroDivisionError

    given = {"pressure": 2.0e5, "temperature": 300.0}
    assert _failure("Separator", given) is None
    with monkeypatch.context() as patch:
        patch.setattr(_data, "_as_float", fails)  # which the reader calls
        found = _failure("Separator", given)
    assert found is not None
    assert found.startswith("ZeroDivisionError at test_case_data.py:")
    with monkeypatch.context() as patch:
        patch.setattr(oil, "check_pressure", fails)  # which the class calls
        assert _failure("Separator", given) is None
    assert _failure("Separator", given) is None


def _failure(name: str, given: object) -> str | None:
    """How the reader of the class ``name`` failed on ``given``, or None if it answered."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RodliftWarning)  # which a class may give
            CLASSES[name].from_dict(given)
    except InvalidInputError as refused:
        length = len(str(refused))
        return None if length <= _data._LONGEST_MESSAGE else f"a message of {length} characters"
    except Exception as error:
        if not _in_a_class(error):
            last = traceback.extract_tb(error.__traceback__)[-1]
            return f"{type(error).__name__} at {Path(last.filename).name}:{last.lineno}: {error}"
    return None


@pytest.mark.parametrize("name", sorted(STRATEGIES))
@given(data=st.data())
@settings(max_examples=20, deadline=None)
def test_whatever_the_data_the_reader_answers_with_an_object_or_with_a_refusal(
    name: str, data: st.DataObject
) -> None:
    """Valid data with anything, or something large, in one place, and anything in their place.

    The reader raises :class:`InvalidInputError` and nothing else of its own, with a
    message that does not write the data out. What is not held here is a failure inside
    the constructor of a class that the library had: the traceback then passes through a
    module of the library that is not the reader's. A constructor takes those arguments
    in Python code too, a few of them fail far beyond any well (an oil gravity of 1e308
    °API divides by zero), and the reader does not hide what a class does.
    """
    written = data.draw(STRATEGIES[name]).to_dict()
    path = data.draw(st.sampled_from(_places(written)))
    how = data.draw(st.sampled_from(("replace", "replace", "remove", "rename")))
    changed = _with(written, path, data.draw(ANYTHING), how)
    assert _failure(name, changed) is None, changed
    anything = data.draw(ANYTHING)
    assert _failure(name, anything) is None, anything
    large = data.draw(st.sampled_from(sorted(_LARGE)))
    assert _failure(name, _with(written, path, _LARGE[large], "replace")) is None, (path, large)


# --------------------------------------------------------------------------- #
# The classes check the values
# --------------------------------------------------------------------------- #
BY_THE_CLASS: Final[dict[str, tuple[Any, str]]] = {
    "a negative gas-oil ratio": (_fluid(gor=-1.0), "fluid.gor: gor must be non-negative"),
    "a water cut in per cent, as a number": (
        _fluid(water_cut=40),
        "fluid.water_cut: water_cut must be in [0, 1]",
    ),
    "a method that is none": (
        _fluid(correlations={"oil_fvf": "nope"}),
        "fluid.correlations: unknown oil FVF method 'nope'; valid: standing, vazquez_beggs, "
        "glaso, kartoatmodjo_schmidt",
    ),
    "a pressure below zero, absolute": (
        _fluid(separator={"pressure": "-100 psi", "temperature": "60 degF"}),
        "fluid.separator.pressure: Separator.pressure must be positive, got "
        f"{-100.0 * units.PSI!r}",
    ),
    "measured viscosities that the method does not use": (
        _fluid(viscosity_reference=[["100 degF", "20 cP"], ["210 degF", "4 cP"]]),
        "fluid.viscosity_reference: viscosity_reference is not used by the dead-oil viscosity "
        "method 'beggs_robinson': choose Correlations(dead_oil_viscosity='astm_d341') for two "
        "measured points or 'singh' for one, or leave it out",
    ),
    "a test above the reservoir pressure": (
        {
            "format_version": 1,
            "inflow": {
                "type": "VogelIPR.from_test",
                "reservoir_pressure": 9e6,
                "rate": "20 m3/d",
                "pressure": "15 MPa",
            },
        },
        "inflow: the test pressure must be at least 0 and below the reservoir pressure",
    ),
    "a rod of negative diameter": (
        _rod_pump(
            rods={
                "polished_rod_diameter": 0.03,
                "sections": [
                    {"length": 600.0, "diameter": "0.875 in"},
                    {"length": 900.0, "diameter": "-0.75 in"},
                ],
            }
        ),
        "rod_pump.rods.sections[1].diameter: rod section diameter must be positive, got "
        f"{-0.75 * IN!r}",
    ),
    "a rod string without sections": (
        _rod_pump(rods={"polished_rod_diameter": 0.03, "sections": []}),
        "rod_pump.rods: a rod string needs at least one section",
    ),
    "a tubing inside out": (
        _rod_pump(tubing={"inner_diameter": "2.875 in", "outer_diameter": "2.441 in"}),
        "rod_pump.tubing: tubing needs 0 < inner_diameter < outer_diameter (finite)",
    ),
    "a geometry that is none": (
        _rod_pump(
            motion={
                "type": "PumpingUnit",
                "geometry": "class_ii",
                "a": 1,
                "c": 1,
                "p": 1,
                "r": 1,
                "k": 1,
                "i": 1,
                "strokes_per_minute": 8,
            }
        ),
        "rod_pump.motion: unknown geometry 'class_ii'; valid: class_i, class_iii, air_balanced",
    ),
    "a section steeper than vertical": (
        {
            "format_version": 1,
            "well": {
                "pipe": {
                    "sections": [{"length": 1500, "inclination": "190 deg", "diameter": "2.441 in"}]
                },
                "bottomhole_temperature": 343.15,
                "surface_temperature": 298.15,
            },
        },
        "well.pipe.sections[0].inclination: inclination must be within [-pi/2, pi/2] rad, got "
        f"{math.radians(190.0)!r}",
    ),
    "an argument of a class method that its class refuses": (
        {
            "format_version": 1,
            "well": {
                "pipe": {"type": "Pipe.vertical_well", "depth": 1500.0, "diameter": "-2.441 in"},
                "bottomhole_temperature": 343.15,
                "surface_temperature": 298.15,
            },
        },
        f"well.pipe.diameter: section diameter must be positive, got {-2.441 * IN!r}",
    ),
    "a temperature of the well below zero": (
        {
            "format_version": 1,
            "well": {
                "pipe": {"type": "Pipe.vertical_well", "depth": 1500.0, "diameter": "2.441 in"},
                "bottomhole_temperature": -5.0,
                "surface_temperature": 298.15,
            },
        },
        "well.bottomhole_temperature: bottomhole_temperature must be positive, got -5.0",
    ),
}


@pytest.mark.parametrize("label", sorted(BY_THE_CLASS))
def test_the_classes_refuse_the_values_as_they_do_in_python(label: str) -> None:
    """The message is that of the class, after the place of the object or of its field."""
    data, message = BY_THE_CLASS[label]
    with pytest.raises(InvalidInputError, match=refusal(message)):
        Case.from_dict(data)


def test_the_message_of_the_class_is_the_one_that_python_code_gets() -> None:
    with pytest.raises(InvalidInputError) as in_python:
        RodSection(length=900.0, diameter=-0.75 * IN)
    with pytest.raises(InvalidInputError) as in_data:
        RodSection.from_dict({"length": 900.0, "diameter": "-0.75 in"})
    assert str(in_data.value) == f"diameter: {in_python.value}"
    assert in_data.value.__cause__ is None  # one error, with the place: not a chain of two
    assert in_data.value.__suppress_context__


def _text_fields() -> list[tuple[str, str]]:
    """Every field that takes one of a closed list of names, by its class."""
    found = []
    for cls in _data.describable():
        for argument in _data._formats().own[cls].arguments:
            shape = argument.shape
            if isinstance(shape, _data._Text) and shape.closed and shape.choices:
                found.append((cls.__name__, argument.name))
    return found


@pytest.mark.parametrize(("name", "field"), _text_fields())
def test_a_name_outside_the_list_of_a_field_is_refused_by_its_class(name: str, field: str) -> None:
    """The reader checks that a name is text; which names there are, the class knows."""

    @given(instance=STRATEGIES[name])
    @settings(max_examples=5, deadline=None, database=None)
    def check(instance: Any) -> None:
        written = instance.to_dict()
        with pytest.raises(InvalidInputError):
            CLASSES[name].from_dict({**written, field: "not_a_name_of_the_list"})

    check()


def test_there_are_fields_that_take_one_of_a_list_of_names() -> None:
    assert ("PumpingUnit", "geometry") in _text_fields()
    assert ("Correlations", "dead_oil_viscosity") in _text_fields()
    assert len(_text_fields()) >= 7


def test_a_name_that_a_user_registered_is_text_like_any_other() -> None:
    """A correlation is named in the options by a name that rodlift may not know yet."""
    options = SimulationOptions.from_dict({"tubing_correlation": "my_own_correlation"})
    assert options.tubing_correlation == "my_own_correlation"
    assert SimulationOptions.from_dict(options.to_dict()) == options


def test_a_warning_of_a_class_reaches_the_caller() -> None:
    data = {
        "format_version": 1,
        "well": {
            "pipe": {"type": "Pipe.vertical_well", "depth": 1500.0, "diameter": "2.441 in"},
            "bottomhole_temperature": 70,  # °C, written as if it were K
            "surface_temperature": 298.15,
        },
    }
    with pytest.warns(UnitsWarning, match=r"bottomhole_temperature = 70 K is outside 200-700 K"):
        read = Case.from_dict(data)
    assert read.need("well").bottomhole_temperature == 70.0


# --------------------------------------------------------------------------- #
# The well and the surface card, as classes
# --------------------------------------------------------------------------- #
PIPE: Final = Pipe.vertical_well(depth=1500.0, diameter=2.441 * IN)


def test_a_well_holds_its_pipe_its_temperatures_and_its_wellhead_pressure() -> None:
    well = Well(pipe=PIPE, bottomhole_temperature=343.15, surface_temperature=298.15)
    assert well.wellhead_pressure is None
    assert dataclasses.replace(well, wellhead_pressure=0.5e6).wellhead_pressure == 0.5e6
    with pytest.raises(dataclasses.FrozenInstanceError):
        well.surface_temperature = 300.0  # type: ignore[misc]
    with pytest.raises(TypeError):
        Well(PIPE, 343.15, 298.15)  # type: ignore[call-arg]
    with pytest.raises(InvalidInputError, match=r"^pipe must be a Pipe, got"):
        Well(pipe=PIPE.sections[0], bottomhole_temperature=343.15, surface_temperature=298.15)  # type: ignore[arg-type]
    for name in ("bottomhole_temperature", "surface_temperature", "wellhead_pressure"):
        given_ = {"bottomhole_temperature": 343.15, "surface_temperature": 298.15, name: -1.0}
        with pytest.raises(InvalidInputError, match=rf"^{name} must be positive, got -1.0$"):
            Well(pipe=PIPE, **given_)
        given_[name] = math.nan
        with pytest.raises(InvalidInputError, match=rf"^{name} must be finite"):
            Well(pipe=PIPE, **given_)


@pytest.mark.parametrize(
    ("given_", "message"),
    [
        ({"bottomhole_temperature": 70.0}, r"bottomhole_temperature = 70 K is outside 200-700 K"),
        ({"surface_temperature": 25.0}, r"surface_temperature = 25 K is outside 200-700 K"),
        ({"wellhead_pressure": 72.5}, r"wellhead_pressure = 72.5 Pa"),
    ],
)
def test_a_well_reports_a_number_that_looks_like_another_unit(
    given_: dict[str, float], message: str
) -> None:
    values = {"bottomhole_temperature": 343.15, "surface_temperature": 298.15, **given_}
    with pytest.warns(UnitsWarning, match=message):
        Well(pipe=PIPE, **values)


def _card(points: int) -> dict[str, Any]:
    angle = [2.0 * math.pi * k / points for k in range(points)]
    return {
        "position": [1.2 * (1.0 - math.cos(a)) for a in angle],
        "load": [30.0e3 + 12.0e3 * math.sin(a) for a in angle],
        "strokes_per_minute": 8.0,
    }


def test_a_surface_card_keeps_its_columns_as_tuples_of_floats() -> None:
    data = _card(16)
    card = SurfaceCard(**data)
    assert card.position == tuple(data["position"])
    assert isinstance(card.load, tuple)
    arrays: dict[str, Any] = {name: np.asarray(data[name]) for name in ("position", "load")}
    from_arrays = SurfaceCard(**arrays, strokes_per_minute=8)
    assert from_arrays == card
    assert all(type(value) is float for value in from_arrays.position)
    assert hash(from_arrays) == hash(card)
    in_field_units = SurfaceCard.from_dict(
        {
            "position": {"value": [p / IN for p in data["position"]], "unit": "in"},
            "load": {"value": [f / units.LBF for f in data["load"]], "unit": "lbf"},
            "strokes_per_minute": "8 spm",
        }
    )
    assert in_field_units.position == pytest.approx(card.position, rel=1e-12, abs=1e-15)
    assert in_field_units.load == pytest.approx(card.load, rel=1e-12)


def test_a_surface_card_has_between_8_and_25000_points() -> None:
    assert len(SurfaceCard(**_card(8)).position) == 8
    assert len(SurfaceCard(**_card(25_000)).position) == 25_000
    for points in (0, 7, 25_001):
        message = f"a surface card has between 8 and 25000 points, got {points}"
        with pytest.raises(InvalidInputError, match=refusal(message)):
            SurfaceCard(**_card(points))
        with pytest.raises(InvalidInputError, match=refusal(message)):
            SurfaceCard.from_dict(_card(points))


def test_a_surface_card_is_refused_for_what_a_diagnosis_could_not_use() -> None:
    card = _card(16)
    with pytest.raises(
        InvalidInputError,
        match=refusal(
            "position and load must have one value for each point of the card, got 16 "
            "positions and 15 loads"
        ),
    ):
        SurfaceCard(**{**card, "load": card["load"][:-1]})
    with pytest.raises(InvalidInputError, match=r"^position must be finite"):
        SurfaceCard(**{**card, "position": [math.nan, *card["position"][1:]]})
    with pytest.raises(InvalidInputError, match=r"^load must be finite"):
        SurfaceCard(**{**card, "load": [math.inf, *card["load"][1:]]})
    points = card["position"]
    columns = ("12345678", b"12345678", 3.0, None, dict.fromkeys(points), set(points))
    for column in columns:  # the last two can be iterated, as a text can, and are no column
        with pytest.raises(
            InvalidInputError, match=r"^position must be a sequence of numbers, got "
        ):
            SurfaceCard(**{**card, "position": column})
    assert SurfaceCard(**{**card, "position": iter(points)}) == SurfaceCard(**card)
    with pytest.raises(InvalidInputError, match=r"^load must be one number, got '1'"):
        SurfaceCard(**{**card, "load": ["1", *card["load"][1:]]})
    for speed in (0.0, -8.0, math.nan):
        with pytest.raises(InvalidInputError, match=r"^strokes_per_minute must be "):
            SurfaceCard(**{**card, "strokes_per_minute": speed})


def test_the_limits_of_a_surface_card_are_those_of_the_functions_that_take_one() -> None:
    fewest, most = case._CARD_POINTS
    assert fewest == importlib.import_module("rodlift.rodpump.diagnose")._MIN_CARD_POINTS == 8
    assert most == importlib.import_module("rodlift.rodpump.simulate")._MAX_POINTS_PER_CYCLE
    assert most == 25_000


# --------------------------------------------------------------------------- #
# The case and its parts
# --------------------------------------------------------------------------- #
def _system(fluid: BlackOil) -> RodPumpSystem:
    return RodPumpSystem(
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
            a=111 * IN,
            c=96.05 * IN,
            p=114 * IN,
            r=37 * IN,
            k=151.34 * IN,
            i=96 * IN,
            strokes_per_minute=8.0,
        ),
        fluid=fluid,
    )


def test_every_part_of_a_case_is_optional_and_need_says_which_one_is_missing() -> None:
    empty = Case()
    assert (empty.fluid, empty.well, empty.inflow, empty.rod_pump, empty.options) == (None,) * 5
    assert Case.from_dict({"format_version": 1}) == empty
    with pytest.raises(InvalidInputError, match=refusal("the case has no fluid")):
        empty.need("fluid")
    with pytest.raises(
        InvalidInputError,
        match=refusal("the case has no rod pump, which a rod-pump simulation needs"),
    ):
        empty.need("rod_pump", by="a rod-pump simulation")
    with pytest.raises(
        InvalidInputError,
        match=refusal("part must be one of fluid, well, inflow, rod_pump and options, got 'pump'"),
    ):
        empty.need("pump")  # type: ignore[call-overload]
    for part, echo in ((None, "None"), (["fluid"], "['fluid']"), ({"fluid": 1}, "{'fluid': 1}")):
        with pytest.raises(
            InvalidInputError,
            match=refusal(
                f"part must be one of fluid, well, inflow, rod_pump and options, got {echo}"
            ),
        ):
            empty.need(part)  # type: ignore[call-overload]
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=60.0)
    full = Case(
        fluid=fluid,
        well=Well(pipe=PIPE, bottomhole_temperature=343.15, surface_temperature=298.15),
        inflow=LinearIPR(9.0e6, 1.0e-9),
        rod_pump=_system(fluid),
        options=SimulationOptions(cycles=6),
    )
    assert full.need("fluid") is fluid
    assert full.need("well").pipe is PIPE
    assert full.need("inflow", by="a nodal analysis").rate(8.0e6) > 0.0
    assert full.need("rod_pump").fluid is fluid
    assert full.need("options").cycles == 6
    assert list(full.to_dict()) == [
        "format_version",
        "fluid",
        "well",
        "inflow",
        "rod_pump",
        "options",
    ]


def test_a_rod_pump_pumps_the_fluid_of_the_case() -> None:
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=60.0, water_cut=0.4)
    system = _system(fluid)
    with_pump = Case(rod_pump=system)
    assert with_pump.fluid is fluid  # the fluid of the rod pump is that of the case
    assert Case(fluid=fluid, rod_pump=system) == with_pump
    equal_fluid = BlackOil(api=30.0, gas_sg=0.7, gor=60.0, water_cut=0.4)
    assert Case(fluid=equal_fluid, rod_pump=system) == with_pump
    with pytest.raises(
        InvalidInputError,
        match=refusal(
            "the fluid of rod_pump is not the fluid of the case: build the RodPumpSystem with "
            "the fluid of the case, or leave fluid out"
        ),
    ):
        Case(fluid=dataclasses.replace(fluid, water_cut=0.5), rod_pump=system)
    written = with_pump.to_dict()
    assert "fluid" not in written["rod_pump"]  # written once, as the fluid of the case
    assert written["fluid"] == fluid.to_dict()
    again = Case.from_dict(json.loads(json.dumps(written)))
    assert again == with_pump
    assert again.need("rod_pump").fluid is again.fluid
    # The system by itself has its fluid, in its own data.
    assert system.to_dict()["fluid"] == fluid.to_dict()
    assert RodPumpSystem.from_dict(system.to_dict()) == system


def test_the_parts_of_a_case_are_objects_of_their_classes() -> None:
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=60.0)
    for part, value, message in (
        ("fluid", 3, "fluid must be a BlackOil, got 3"),
        ("well", PIPE, "well must be a Well, got Pipe("),
        ("rod_pump", fluid, "rod_pump must be a RodPumpSystem, got BlackOil("),
        ("options", {"cycles": 6}, "options must be a SimulationOptions, got {'cycles': 6}"),
    ):
        parts: dict[str, Any] = {part: value}
        with pytest.raises(InvalidInputError, match=f"^{re.escape(message)}"):
            Case(**parts)
    with pytest.raises(InvalidInputError, match="inflow"):
        Case(inflow=3)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Case(fluid)  # type: ignore[call-arg]


def test_a_case_built_in_python_may_hold_an_inflow_of_another_class() -> None:
    class Measured:
        """An inflow relationship of the user's: the members that a nodal analysis calls."""

        reservoir_pressure = 9.0e6
        max_rate = 30.0 * DAY

        def rate(self, pressure: float) -> float:
            return self.max_rate * (1.0 - pressure / self.reservoir_pressure)

        def pressure(self, rate: float) -> float:
            return self.reservoir_pressure * (1.0 - rate / self.max_rate)

    own = Case(inflow=Measured())  # type: ignore[arg-type]
    assert own.need("inflow").max_rate == 30.0 * DAY
    with pytest.raises(
        TypeError,
        match=r"^Case\.inflow is an object of the class Measured, which has no description as "
        r"data: LinearIPR, VogelIPR, FetkovichIPR, WigginsIPR and CompositeIPR have one$",
    ):
        own.to_dict()


# --------------------------------------------------------------------------- #
# What has no description as data
# --------------------------------------------------------------------------- #
def test_an_object_of_another_class_has_no_description_as_data() -> None:
    class Hydraulic:
        """A polished-rod motion of the user's."""

        strokes_per_minute = 4.0
        stroke_length = 3.0

        def position(self, time: float) -> float:
            return time

    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=60.0)
    system = dataclasses.replace(_system(fluid), motion=Hydraulic())  # type: ignore[arg-type]
    message = (
        r"^RodPumpSystem\.motion is an object of the class Hydraulic, which has no description "
        r"as data: PumpingUnit and SurfaceMotion have one$"
    )
    with pytest.raises(TypeError, match=message):
        system.to_dict()
    with pytest.raises(TypeError, match=message):
        Case(rod_pump=system).to_dict()

    def gradient(state: object) -> object:
        return state

    with pytest.raises(
        TypeError,
        match=r"^SimulationOptions\.tubing_correlation is the function gradient, which has no "
        r"description as data: a name, as text, has one$",
    ):
        SimulationOptions(tubing_correlation=gradient).to_dict()  # type: ignore[arg-type]

    class Heavier(RodSection):
        """A class of the user's: the data of a RodSection would not say that it is one."""

    with pytest.raises(TypeError, match=r"^Heavier has no description as data$"):
        Heavier(length=600.0, diameter=0.022).to_dict()
    with pytest.raises(
        TypeError,
        match=r"^RodString\.sections is an object of the class Heavier, which has no description "
        r"as data: RodSection has one$",
    ):
        RodString((Heavier(length=600.0, diameter=0.022),), polished_rod_diameter=0.03).to_dict()


def test_a_number_that_is_not_finite_is_not_written() -> None:
    """Written as null it would be read as a value that was left out."""
    for value in (math.nan, math.inf, -math.inf):
        options = SimulationOptions(damping_factor=value)  # which Python code may build
        with pytest.raises(
            ValueError,
            match=rf"^SimulationOptions\.damping_factor is {value}, and data hold finite numbers: "
            r"JSON has neither NaN nor infinity$",
        ):
            options.to_dict()
        with pytest.raises(ValueError, match=r"SimulationOptions\.damping_factor"):
            Case(options=options).to_dict()
        with pytest.raises(InvalidInputError, match=r"^damping_factor: data hold finite numbers"):
            SimulationOptions.from_dict({"damping_factor": value})


def test_a_value_of_another_type_than_its_field_is_not_written() -> None:
    """A class that does not check the type of a field cannot write what the field holds."""
    tubing = Tubing(inner_diameter=0.062, outer_diameter=0.073, anchored="yes")  # type: ignore[arg-type]
    with pytest.raises(
        TypeError,
        match=r"^Tubing\.anchored is 'yes', which has no description as data: true and false "
        r"have one$",
    ):
        tubing.to_dict()
    with pytest.raises(
        TypeError,
        match=r"^Sample\.depth is '1500', which has no description as data: a number has one$",
    ):
        _data._write_number(_data._Number("length"), "1500", "Sample.depth")
    with pytest.raises(TypeError, match=r"^Sample\.depth is null, which has no description"):
        _data._write_number(_data._Number("length"), None, "Sample.depth")
    with pytest.raises(InvalidInputError, match=r"^geometry_letter: must be text, got 3$"):
        CLASSES["UnitRating"].from_dict(
            {
                "torque_rating": 1.0e4,
                "structure_capacity": 1.0e5,
                "max_stroke": 2.0,
                "geometry_letter": 3,
            }
        )


def test_a_result_writes_field_by_field_an_input_that_cannot_write_itself() -> None:
    """A result is a record of what was calculated, whatever the inputs were."""

    class Heavier(RodSection):
        """A rod section of a class of the user's."""

    rods = RodString((Heavier(length=600.0, diameter=0.022),), polished_rod_diameter=0.03)
    with pytest.raises(TypeError):
        rods.to_dict()
    plain = _results._plain(rods)
    assert plain["sections"] == [{"length": 600.0, "diameter": 0.022}]
    assert plain["polished_rod_diameter"] == 0.03
    assert json.loads(json.dumps(plain)) == plain
    not_finite = SimulationOptions(damping_factor=math.nan)
    assert _results._plain(not_finite)["damping_factor"] is None  # as a result writes NaN
    assert _results._plain(SimulationOptions()) == SimulationOptions().to_dict()

    @dataclasses.dataclass(frozen=True)
    class LongStroke:
        """A motion of the user's that is a dataclass, and no input of rodlift."""

        stroke_length: float
        period: float

    assert _results._plain(LongStroke(stroke_length=7.3, period=math.inf)) == {
        "stroke_length": 7.3,
        "period": None,
    }


def test_a_result_holds_an_input_as_the_input_writes_itself() -> None:
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=60.0, water_cut=0.4)
    system = _system(fluid)
    result = simulate(
        system,
        intake_pressure=3.0e6,
        wellhead_pressure=0.5e6,
        pump_temperature=343.15,
        surface_temperature=298.15,
        damping_viscosity=0.005,
    )
    written = result.to_dict()
    motion = system.motion
    assert isinstance(motion, PumpingUnit)
    assert written["motion"] == motion.to_dict()
    assert written["motion"]["type"] == "PumpingUnit"
    assert written["rods"] == system.rods.to_dict()
    assert PumpingUnit.from_dict(json.loads(json.dumps(written["motion"]))) == system.motion
    assert RodString.from_dict(json.loads(json.dumps(written["rods"]))) == system.rods


# --------------------------------------------------------------------------- #
# TOML and JSON
# --------------------------------------------------------------------------- #
STARTED: Final = """
format_version = 1

[fluid]
api = 30.0
gas_sg = 0.7
gor = 60.0                # m3/m3: a number alone is in the unit of rodlift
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
"""The well of *Getting started* as it is in its sections 4 and 5, as a case in TOML."""


def started_in_python() -> Case:
    """The same well as the page builds it, with the bubble point that it calculates."""
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=60.0, water_cut=0.40)
    reservoir_temperature = units.degc_to_k(70.0)
    return Case(
        fluid=fluid,
        well=Well(
            pipe=Pipe.vertical_well(depth=1500.0, diameter=2.441 * IN),
            bottomhole_temperature=reservoir_temperature,
            surface_temperature=units.degc_to_k(25.0),
            wellhead_pressure=0.5e6,
        ),
        inflow=CompositeIPR.from_test(
            9.0e6,
            20 * DAY,
            pressure=5.0e6,
            bubble_point=fluid.bubble_point(reservoir_temperature),
            water_cut=0.40,
        ),
        rod_pump=_system(fluid),
    )


def pumped(well_case: Case) -> Any:
    """The operating point of the rod pump of a case, as *Getting started* finds it."""
    well = well_case.need("well", by="the operating point of a rod pump")
    assert well.wellhead_pressure is not None
    return rod_pump_operating_point(
        well_case.need("inflow"),
        well_case.need("rod_pump"),
        wellhead_pressure=well.wellhead_pressure,
        pump_temperature=well.bottomhole_temperature,
        surface_temperature=well.surface_temperature,
        damping_viscosity=0.005,
        plunger_clearance=0.004 * IN,
        plunger_length=48 * IN,
    )


@pytest.mark.stored_output
def test_the_well_of_getting_started_as_a_case_is_the_well_of_the_page() -> None:
    read = loads(STARTED, "toml")
    page = started_in_python()
    assert read.fluid == page.fluid
    assert read.rod_pump == page.rod_pump
    assert read.options is None
    # A length in inches and a temperature in °C are converted as the page converts them.
    assert read.well == page.well
    # The bubble point is a number of the data, to five figures: that of the page is the
    # one that the fluid calculates.
    theirs, ours = read.need("inflow"), page.need("inflow")
    assert isinstance(theirs, CompositeIPR)
    assert isinstance(ours, CompositeIPR)
    assert theirs.bubble_point == 12.233e6
    assert ours.bubble_point == pytest.approx(12.233e6, rel=5e-5)
    assert theirs.productivity_index == pytest.approx(ours.productivity_index, rel=1e-12)


@pytest.mark.stored_output
def test_the_well_of_getting_started_as_a_case_gives_the_numbers_of_the_page() -> None:
    """Sections 4 and 5 of the page: the well does not flow, and what the rod pump delivers."""
    read = loads(STARTED, "toml")
    well, fluid, inflow = read.need("well"), read.need("fluid"), read.need("inflow")
    assert fluid.bubble_point(well.bottomhole_temperature) / 1e6 == pytest.approx(12.2, abs=0.05)
    assert inflow.max_rate / DAY == pytest.approx(31.0, abs=0.5)
    assert well.wellhead_pressure is not None
    flowing = operating_point(
        inflow,
        tubing_outflow(
            well.pipe,
            fluid,
            wellhead_pressure=well.wellhead_pressure,
            bottomhole_temperature=well.bottomhole_temperature,
            surface_temperature=well.surface_temperature,
        ),
    )
    assert flowing.status == "no_flow"
    motion = read.need("rod_pump").motion
    assert isinstance(motion, PumpingUnit)
    assert motion.stroke_length == pytest.approx(2.24, abs=0.005)
    point = pumped(read)
    assert point.status == "ok"
    assert point.rate / DAY == pytest.approx(21.4, abs=0.05)
    assert point.intake_pressure / 1e6 == pytest.approx(4.6, abs=0.05)
    assert point.pump.peak_polished_rod_load / 1e3 == pytest.approx(54.0, abs=0.5)
    assert point.pump.minimum_polished_rod_load / 1e3 == pytest.approx(29.0, abs=0.5)
    assert point.pump.pump_stroke == pytest.approx(2.12, abs=0.005)


def test_a_case_that_is_written_and_read_gives_the_same_numbers_to_the_last_bit() -> None:
    page = started_in_python()
    again = loads(json.dumps(page.to_dict()), "json")
    assert again == page
    first, second = pumped(page), pumped(again)
    assert second.rate == first.rate
    assert second.intake_pressure == first.intake_pressure
    assert np.array_equal(second.pump.surface_load, first.pump.surface_load)
    assert np.array_equal(second.pump.pump_position, first.pump.pump_position)


def test_toml_and_json_hold_the_same_case() -> None:
    from_toml = loads(STARTED, "toml")
    as_json = json.dumps(from_toml.to_dict(), indent=2)
    assert loads(as_json, "json") == from_toml
    # The same data in the two syntaxes, as they were written.
    assert loads(json.dumps(tomllib.loads(STARTED)), "json") == from_toml


def test_loads_refuses_a_text_that_is_not_what_it_says() -> None:
    for text, syntax, message in (
        ("format_version = ", "toml", "not valid TOML: Invalid value (at end of document)"),
        (
            "format_version = 1\nformat_version = 1",
            "toml",
            "not valid TOML: Cannot overwrite a value",
        ),
        # The words after the colon are those of Python, and the same from 3.11 to 3.15.
        ("{format_version: 1}", "json", "not valid JSON: Expecting property name enclosed in"),
        ("", "json", "not valid JSON: Expecting value"),
        (
            '{"format_version": 1, "format_version": 1}',
            "json",
            "not valid JSON for a case: the key 'format_version' is written twice",
        ),
        (
            '{"format_version": 1, "fluid": {"api": 30, "api": 31}}',
            "json",
            "not valid JSON for a case: the key 'api' is written twice",
        ),
        (
            '{"format_version": 1, "fluid": {"api": NaN}}',
            "json",
            "not valid JSON: NaN is not a number of JSON",
        ),
        (
            '{"format_version": 1, "fluid": {"api": -Infinity}}',
            "json",
            "not valid JSON: -Infinity is not a number of JSON",
        ),
        ("[1]", "json", f"{_A_CASE}, got [1]"),
        ("", "toml", "format_version: is missing"),
        ("{}", "yaml", "syntax must be 'toml' or 'json', got 'yaml'"),
        ("{}", None, "syntax must be 'toml' or 'json', got None"),
        (b"{}", "json", "text must be the text of a case, got bytes"),
    ):
        with pytest.raises(InvalidInputError, match=f"^{re.escape(message)}"):
            loads(text, syntax)  # type: ignore[arg-type]


_DEEP: Final = 100_000
_TOO_DEEP: Final = {
    "json": "not valid JSON for a case: its lists and objects are too deep, one inside the other",
    "toml": "not valid TOML for a case: its arrays and tables are too deep, one inside the other",
}


@pytest.mark.parametrize(
    ("text", "syntax"),
    [
        ("[" * _DEEP + "]" * _DEEP, "json"),
        (
            '{"format_version": 1, "fluid": {"gas_sg": 0.7, "gor": 60.0, "api": '
            + '{"a": ' * _DEEP
            + "1"
            + "}" * (_DEEP + 2),
            "json",
        ),
        ("format_version = 1\nfluid = " + "[" * _DEEP + "]" * _DEEP, "toml"),
        (
            "format_version = 1\n[fluid]\ngas_sg = 0.7\ngor = 60.0\napi = "
            + "{a = " * _DEEP
            + "1"
            + "}" * _DEEP,
            "toml",
        ),
    ],
    ids=["lists of JSON", "objects of JSON", "arrays of TOML", "tables of TOML"],
)
def test_loads_refuses_data_that_are_too_deep_for_the_parser_or_are_no_case(
    text: str, syntax: str
) -> None:
    """The parser of Python gives up at a depth of its own, which is not the same in every
    version; where it reads the text, the data are refused as the reader refuses them.
    """
    with pytest.raises(InvalidInputError) as refused:
        loads(text, syntax)  # type: ignore[arg-type]
    message = str(refused.value)
    assert len(message) < 300  # which does not write the data out
    if message != _TOO_DEEP[syntax]:
        assert re.match(r"(a case must be a mapping|fluid(\.api)?: must be a )", message), message


@pytest.mark.parametrize("syntax", ["json", "toml"])
def test_a_parser_that_gives_up_at_a_depth_is_a_refusal(
    syntax: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def gives_up(*_: object, **__: object) -> None:
        raise RecursionError

    monkeypatch.setattr(json if syntax == "json" else tomllib, "loads", gives_up)
    with pytest.raises(InvalidInputError, match=refusal(_TOO_DEEP[syntax])):
        loads("", syntax)  # type: ignore[arg-type]


def test_a_whole_number_of_more_digits_than_python_converts_is_refused() -> None:
    """Python converts no text of over 4300 digits to a whole number, unless it is told to.

    The parsers then raise a ``ValueError`` that is not their own error, whose message ends
    with advice for the author of a program. Where the limit is taken off, the number is
    read, and it is no version of the format.
    """
    most = sys.get_int_max_str_digits()
    limited = 0 < most < 5000
    digits = "9" * 5000
    texts = {"JSON": f'{{"format_version": {digits}}}', "TOML": f"format_version = {digits}\n"}
    for name, text in texts.items():
        with pytest.raises(InvalidInputError) as refused:
            loads(text, name.lower())  # type: ignore[arg-type]
        message = str(refused.value)
        if limited:
            assert message == f"not valid {name}: a whole number has more than {most:,} digits"
        else:
            assert message.startswith(f"format_version: is {_DIGITS}, and "), message
    # A hexadecimal number of TOML has no such limit: it is read, and shown in a few words.
    with pytest.raises(
        InvalidInputError, match=r"^format_version: is <an integer of about 6021 digits>, and "
    ):
        loads(f"format_version = 0x{'f' * 5000}\n", "toml")


@pytest.mark.parametrize("syntax", ["json", "toml"])
def test_a_parser_that_raises_another_error_of_a_value_is_a_refusal(
    syntax: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuses(*_: object, **__: object) -> None:
        msg = "Exceeds the limit"
        raise ValueError(msg)

    monkeypatch.setattr(json if syntax == "json" else tomllib, "loads", refuses)
    with pytest.raises(
        InvalidInputError, match=refusal(f"not valid {syntax.upper()}: Exceeds the limit")
    ):
        loads("", syntax)  # type: ignore[arg-type]


def test_a_number_of_toml_that_json_does_not_have_is_refused_by_the_reader() -> None:
    fluid = "format_version = 1\n[fluid]\ngas_sg = 0.7\ngor = 60.0\napi = "
    for number in ("nan", "inf", "-inf"):
        with pytest.raises(InvalidInputError, match=r"^fluid\.api: data hold finite numbers"):
            loads(fluid + number, "toml")
    with pytest.raises(
        InvalidInputError, match=r"^fluid\.api: data hold finite numbers.* got inf$"
    ):
        loads('{"format_version": 1, "fluid": {"api": 1e999, "gas_sg": 0.7, "gor": 60.0}}', "json")
    with pytest.raises(
        InvalidInputError, match=r"^fluid\.api: must be a number, got datetime\.date"
    ):
        loads(fluid + "1979-05-27", "toml")


def test_load_reads_a_file_by_its_suffix(tmp_path: Path) -> None:
    expected = loads(STARTED, "toml")
    toml = tmp_path / "well.toml"
    toml.write_text(STARTED, encoding="utf-8")
    assert load(toml) == expected
    assert load(str(toml)) == expected
    as_json = tmp_path / "well.JSON"  # whatever the case of the suffix
    as_json.write_text(json.dumps(expected.to_dict()), encoding="utf-8")
    assert load(as_json) == expected
    with_comment = tmp_path / "poço.toml"
    with_comment.write_text("# poço de produção, 2 ⅞ in\n" + STARTED, encoding="utf-8")
    assert load(with_comment) == expected


def test_a_byte_order_mark_at_the_start_is_not_part_of_the_text(tmp_path: Path) -> None:
    """Some programs of Windows write it at the start of a file of UTF-8."""
    expected = loads(STARTED, "toml")
    as_json = json.dumps(expected.to_dict())
    for name, text, syntax in (("well.toml", STARTED, "toml"), ("well.json", as_json, "json")):
        file = tmp_path / name
        file.write_text(text, encoding="utf-8-sig")
        assert file.read_bytes().startswith(b"\xef\xbb\xbf")
        assert load(file) == expected
        assert loads("\ufeff" + text, syntax) == expected  # type: ignore[arg-type]
    # At the start alone: elsewhere it is a character of the text, which the parser refuses.
    with pytest.raises(InvalidInputError, match=r"^not valid TOML: .*\(at line 2, column 1\)$"):
        loads("format_version = 1\n\ufeff[fluid]\n", "toml")
    with pytest.raises(
        InvalidInputError, match=r"^not valid JSON: .*: line 1 column 1 \(char 0\)$"
    ):
        loads("\ufeff\ufeff{}", "json")


def test_load_says_which_file_it_refuses(tmp_path: Path) -> None:
    with pytest.raises(
        InvalidInputError, match=refusal("well.yaml: a case is read from a .toml or a .json file")
    ):
        load(tmp_path / "well.yaml")  # by its name alone: the file is not opened
    with pytest.raises(
        InvalidInputError, match=refusal("well: a case is read from a .toml or a .json file")
    ):
        load(tmp_path / "well")
    with pytest.raises(FileNotFoundError):
        load(tmp_path / "missing.toml")
    for path, echo in ((None, "None"), (3, "3"), (["well.toml"], "['well.toml']")):
        with pytest.raises(
            InvalidInputError, match=refusal(f"path must be the path of a file, got {echo}")
        ):
            load(path)  # type: ignore[arg-type]
    wrong = tmp_path / "wrong.toml"
    wrong.write_text(STARTED.replace('"40 %"', '"40 psi"', 1), encoding="utf-8")
    with pytest.raises(
        InvalidInputError,
        match=r"^wrong\.toml: fluid\.water_cut: its unit must be a unit of fraction, one of 1, %, "
        r"got 'psi', which is a unit of pressure, of pressure_difference and of stress$",
    ):
        load(wrong)
    broken = tmp_path / "broken.json"
    broken.write_text("{format_version: 1}", encoding="utf-8")
    with pytest.raises(
        InvalidInputError,
        match=r"^broken\.json: not valid JSON: Expecting property name .*: line 1 column 2 ",
    ):
        load(broken)
    latin = tmp_path / "latin.toml"
    latin.write_bytes("# poço\nformat_version = 1\n".encode("latin-1"))
    with pytest.raises(
        InvalidInputError,
        match=refusal("latin.toml: the text of a case is UTF-8, and this file is not"),
    ):
        load(latin)


def test_loads_reports_what_the_classes_report() -> None:
    text = STARTED.replace('bottomhole_temperature = "70 degC"', "bottomhole_temperature = 70.0")
    assert text != STARTED
    with pytest.warns(UnitsWarning, match=r"bottomhole_temperature = 70 K") as caught:
        read = loads(text, "toml")
    assert len(caught) == 1
    assert read.need("well").bottomhole_temperature == 70.0


def test_the_inflow_relationships_of_tests_are_read_from_their_tests() -> None:
    by_parameters = Case.from_dict(
        {
            "format_version": 1,
            "inflow": {
                "type": "VogelIPR",
                "reservoir_pressure": "9 MPa",
                "max_rate_undamaged": "30 m3/d",
            },
        }
    ).need("inflow")
    assert by_parameters == VogelIPR(9.0e6, units.to_si(30.0, "m3/d"))
    by_tests = Case.from_dict(
        {
            "format_version": 1,
            "inflow": {
                "type": "FetkovichIPR.from_tests",
                "reservoir_pressure": "9 MPa",
                "rates": {"value": [10, 20, 25], "unit": "m3/d"},
                "pressures": ["7 MPa", "5 MPa", 3.5e6],
            },
        }
    ).need("inflow")
    assert by_tests == FetkovichIPR.from_tests(
        9.0e6,
        [float(rate) for rate in units.to_si([10.0, 20.0, 25.0], "m3/d")],
        pressures=[units.to_si(7.0, "MPa"), units.to_si(5.0, "MPa"), 3.5e6],
    )


def test_a_pipe_is_its_sections_or_one_of_its_short_forms() -> None:
    sections = Pipe.from_dict(
        {"sections": [{"length": 1500.0, "inclination": "90 deg", "diameter": "2.441 in"}]}
    )
    short = Pipe.from_dict({"type": "Pipe.vertical_well", "depth": 1500.0, "diameter": "2.441 in"})
    assert sections.sections[0].inclination == pytest.approx(math.pi / 2, rel=1e-15)
    assert short == Pipe.vertical_well(1500.0, units.to_si(2.441, "in"))
    slanted = Pipe.from_dict(
        {"type": "Pipe.straight", "length": 1500.0, "inclination": "45 deg", "diameter": 0.062}
    )
    assert slanted == Pipe.straight(1500.0, inclination=units.to_si(45.0, "deg"), diameter=0.062)
    assert Pipe.from_dict({"type": "Pipe", **sections.to_dict()}) == sections
    assert isinstance(sections.sections[0], PipeSection)
    with pytest.raises(
        InvalidInputError,
        match=refusal(
            "type: must be one of Pipe, Pipe.vertical_well and Pipe.straight, got 'PipeSection'"
        ),
    ):
        Pipe.from_dict(
            {"type": "PipeSection", "length": 10.0, "inclination": 0.0, "diameter": 0.05}
        )
    with pytest.raises(
        InvalidInputError,
        match=refusal(
            "sections[0]: inclination is missing: PipeSection needs length, inclination and "
            "diameter"
        ),
    ):
        Pipe.from_dict({"sections": [{"length": 10.0, "diameter": 0.05}]})


def test_read_and_write_are_for_the_classes_that_have_a_description() -> None:
    with pytest.raises(TypeError, match=r"^dict has no description as data$"):
        _data.read((dict,), {})
    with pytest.raises(TypeError, match=r"^int has no description as data$"):
        _data.write(3)


# --------------------------------------------------------------------------- #
# A class that cannot be described says why, when the format is built
# --------------------------------------------------------------------------- #
def _form_of(fields: list[tuple[Any, ...]], doc: str | None = None) -> Any:
    """The form of a class made for the test, with the fields ``fields``."""
    sample = dataclasses.make_dataclass("Sample", fields)
    sample.__doc__ = doc
    return _data._class_form(sample, {})


def _of_kind(*names: str | None, **more: Any) -> Any:
    return dataclasses.field(metadata=of_kind(*names), **more)


@pytest.mark.parametrize(
    ("annotation", "field", "message"),
    [
        (float, dataclasses.field(), "Sample.x holds a number and does not declare its kind"),
        (int, dataclasses.field(), "Sample.x holds a number and does not declare its kind"),
        (
            float,
            _of_kind("length", "length"),
            "Sample.x holds a number and does not declare its kind",
        ),
        (
            tuple[tuple[float, float], ...],
            _of_kind("length", "length", "length"),
            "Sample.x has rows of 2 values and 3 kinds",
        ),
        (complex, _of_kind(None), "Sample.x is of a type that has no description as data: "),
        (
            dict[str, float],
            _of_kind(None),
            "Sample.x is of a type that has no description as data: ",
        ),
        (float | PipeSection, _of_kind("length"), "Sample.x is a number or "),
        (int | bytes, _of_kind(None), "Sample.x is of a type that has no description as data: "),
    ],
)
def test_a_field_that_has_no_description_as_data_is_refused_when_the_format_is_built(
    annotation: Any, field: Any, message: str
) -> None:
    with pytest.raises(TypeError, match=f"^{re.escape(message)}"):
        _form_of([("x", annotation, field)])


def test_the_form_of_a_class_has_the_fields_that_its_constructor_takes() -> None:
    form = _form_of(
        [
            ("depth", float, _of_kind("length")),
            ("count", int | None, _of_kind(None, default=None)),
            ("name", str, dataclasses.field(default="")),
            ("derived", float, _of_kind("length", init=False, default=0.0)),
        ],
        doc="A sample.\n\nAttributes\n----------\ndepth\n    Its depth, m. More of it.\n",
    )
    assert [argument.name for argument in form.arguments] == ["depth", "count", "name"]
    assert [argument.required for argument in form.arguments] == [True, False, False]
    assert form.description == "A sample."
    assert form.arguments[0].description == "Its depth, m."
    built = form.build(depth=2.0)
    assert (built.depth, built.count, built.name, built.derived) == (2.0, None, "", 0.0)
    # Its schema, with what is documented and nothing for what is not.
    written = _data.SchemaBuilder().form(form)
    assert written["properties"]["depth"]["description"] == "Its depth, m."
    assert "description" not in written["properties"]["count"]
    assert written["properties"]["count"] == {
        "anyOf": [{"type": "integer"}, {"type": "null"}],
        "default": None,
    }
    assert written["properties"]["name"] == {"type": "string", "default": ""}
    assert written["required"] == ["depth"]
    assert "description" not in _data.SchemaBuilder().form(_form_of([("x", float, _of_kind(None))]))


def test_a_class_method_is_described_by_the_arguments_that_it_has(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = _data._METHOD_KINDS["Pipe.vertical_well"]
    kinds = {**_data._METHOD_KINDS, "Pipe.vertical_well": {**real, "width": "length"}}
    monkeypatch.setattr(_data, "_METHOD_KINDS", kinds)
    with pytest.raises(TypeError, match=r"^Pipe\.vertical_well has no argument width$"):
        _data._method_form(Pipe, "vertical_well", {})
    kinds["Pipe.vertical_well"] = {"depth": "length"}
    with pytest.raises(
        TypeError,
        match=r"^Pipe\.vertical_well\(diameter\) holds a number and does not declare its kind",
    ):
        _data._method_form(Pipe, "vertical_well", {})


def test_the_documentation_of_a_class_is_read_for_the_descriptions() -> None:
    doc = """One line of summary, which
        goes on. A second sentence.

        More text.

        Parameters
        ----------
        first : float
            The first, m (see :func:`~rodlift.units.to_si`). Not this.
        second, third
            Both of ``them``, **here**.

        Returns
        -------
        float
            Not a parameter.
        """
    summary, entries = _data.described(doc)
    assert summary == "One line of summary, which goes on. A second sentence."
    assert list(entries) == ["first", "second", "third"]
    assert entries["first"] == "The first, m (see :func:`~rodlift.units.to_si`). Not this."
    short, first = _data.documented(doc)
    assert short == "One line of summary, which goes on."
    assert first == {
        "first": "The first, m (see to_si).",
        "second": "Both of them, here.",
        "third": "Both of them, here.",
    }
    # Python run with -OO has no documentation: there is nothing to describe with.
    assert _data.described(None) == ("", {})
    assert _data.documented("") == ("", {})
