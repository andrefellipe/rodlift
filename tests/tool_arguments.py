"""Arguments of the tools as a model writes them, for the tests of the tools.

The well of *Getting started*, whose numbers the documentation gives, and a shallow well,
whose calculations are quick: an operating point is some sixty pressure traverses, and the
tests that put anything in the place of an argument run it many times.
:data:`VALID_FLOW` has, for each tool of flow, arguments that its schema takes and that it
answers.

For the property tests, :func:`with_units` writes what an object of the library wrote, in
SI, with a unit of its kind for every quantity, and :func:`shown_units` draws the argument
``units`` of a tool.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any, Final

import numpy as np
from hypothesis import strategies as st

from rodlift import units
from rodlift._calculations import Units
from rodlift._tools import TOOLS
from rodlift.case import Case, Well, schema
from rodlift.inflow import CompositeIPR
from rodlift.pvt import BlackOil
from rodlift.traverse import Pipe
from rodlift.units import UNITS_BY_KIND
from schema_check import Path, check

__all__ = [
    "CASE",
    "FLUID",
    "INFLOW",
    "LATER",
    "RATE",
    "SHALLOW",
    "SHALLOW_INFLOW",
    "VALID_FLOW",
    "WELL",
    "at",
    "put",
    "quantity",
    "quantity_in",
    "shown_units",
    "unit_names",
    "with_units",
]

CASE_SCHEMA: Final = schema()

DAY: Final = units.M3_PER_DAY
BOTTOMHOLE_TEMPERATURE: Final = units.degc_to_k(70.0)
SURFACE_TEMPERATURE: Final = units.degc_to_k(25.0)
_OIL: Final = BlackOil(api=30.0, gas_sg=0.7, gor=60.0, water_cut=0.10)

#: The well of *Getting started* as the library has it: its fluid, its well and its inflow.
CASE: Final = Case(
    fluid=_OIL,
    well=Well(
        pipe=Pipe.vertical_well(depth=1500.0, diameter=2.441 * units.INCH),
        bottomhole_temperature=BOTTOMHOLE_TEMPERATURE,
        surface_temperature=SURFACE_TEMPERATURE,
        wellhead_pressure=0.5e6,
    ),
    inflow=CompositeIPR.from_test(
        15.0e6,
        58 * DAY,
        pressure=9.0e6,
        bubble_point=_OIL.bubble_point(BOTTOMHOLE_TEMPERATURE),
        water_cut=0.10,
    ),
)


def quantity(value: float, unit: str) -> dict[str, Any]:
    """A value with the name of its unit, as an argument of a tool has it."""
    return {"value": value, "unit": unit}


#: The same well as a model writes it. The bubble point is the one that the fluid has.
FLUID: Final[dict[str, Any]] = {
    "api": 30.0,
    "gas_sg": 0.7,
    "gor": quantity(60.0, "m3/m3"),
    "water_cut": 0.10,
}
WELL: Final[dict[str, Any]] = {
    "pipe": {
        "type": "Pipe.vertical_well",
        "depth": quantity(1500.0, "m"),
        "diameter": quantity(2.441, "in"),
    },
    "bottomhole_temperature": quantity(70.0, "degC"),
    "surface_temperature": quantity(25.0, "degC"),
    "wellhead_pressure": quantity(0.5, "MPa"),
}
INFLOW: Final[dict[str, Any]] = {
    "type": "CompositeIPR.from_test",
    "reservoir_pressure": quantity(15.0, "MPa"),
    "rate": quantity(58.0, "m3/d"),
    "pressure": quantity(9.0, "MPa"),
    "bubble_point": quantity(_OIL.bubble_point(BOTTOMHOLE_TEMPERATURE), "Pa"),
    "water_cut": 0.10,
}
#: The liquid rate at which that well flows, to the first decimal (*Getting started*).
RATE: Final = quantity(54.0, "m3/d")
#: The well years later: more water, and a reservoir that no longer lifts it.
LATER: Final[dict[str, Any]] = {
    "fluid": {**FLUID, "water_cut": 0.40},
    "well": WELL,
    "inflow": {
        "type": "CompositeIPR.from_test",
        "reservoir_pressure": quantity(9.0, "MPa"),
        "rate": quantity(20.0, "m3/d"),
        "pressure": quantity(5.0, "MPa"),
        "bubble_point": quantity(
            BlackOil(api=30.0, gas_sg=0.7, gor=60.0, water_cut=0.40).bubble_point(
                BOTTOMHOLE_TEMPERATURE
            ),
            "Pa",
        ),
        "water_cut": 0.40,
    },
}

#: A well of 100 m in two sections, the lower one deviated: quick to compute.
SHALLOW: Final[dict[str, Any]] = {
    "pipe": {
        "sections": [
            {
                "length": quantity(40.0, "m"),
                "inclination": quantity(60.0, "deg"),
                "diameter": quantity(62.0, "mm"),
            },
            {
                "length": quantity(60.0, "m"),
                "inclination": quantity(90.0, "deg"),
                "diameter": quantity(62.0, "mm"),
                "roughness": quantity(0.05, "mm"),
            },
        ]
    },
    "bottomhole_temperature": quantity(40.0, "degC"),
    "surface_temperature": quantity(25.0, "degC"),
    "wellhead_pressure": quantity(5.0, "bar"),
}
SHALLOW_INFLOW: Final[dict[str, Any]] = {
    "type": "LinearIPR",
    "reservoir_pressure": quantity(15.0, "bar"),
    "productivity_index": quantity(0.02, "m3/d/kPa"),
}
_A_LINE: Final[dict[str, Any]] = {
    "pipe": {
        "type": "Pipe.straight",
        "length": quantity(500.0, "ft"),
        "inclination": quantity(0.0, "deg"),
        "diameter": quantity(4.0, "in"),
    },
    "bottomhole_temperature": quantity(100.0, "degF"),
    "surface_temperature": quantity(80.0, "degF"),
}

#: For each tool of flow, arguments that its schema takes and that it answers.
VALID_FLOW: Final[dict[str, list[dict[str, Any]]]] = {
    "pressure_traverse": [
        {
            "fluid": FLUID,
            "well": SHALLOW,
            "liquid_rate": quantity(20.0, "m3/d"),
            "pressure": quantity(5.0, "bar"),
            "start": "outlet",
        },
        {
            "fluid": {**FLUID, "correlations": {"solution_gor": "vazquez_beggs"}},
            "well": _A_LINE,
            "liquid_rate": quantity(500.0, "bbl/d"),
            "pressure": quantity(100.0, "psig"),
            "start": "inlet",
            "method": "dukler",
            "temperature_model": "linear",
            "liquid_viscosity_method": "volumetric",
            "liquid_density_method": "no_slip",
            "profile_points": 4,
            "units": {"system": "field", "length": "m", "fraction": "%"},
        },
    ],
    "temperature_profile": [
        {"well": SHALLOW},
        {
            "well": SHALLOW,
            "fluid": FLUID,
            "liquid_rate": quantity(20.0, "m3/d"),
            "temperature_model": "shiu_beggs",
            "profile_points": 5,
            "units": {"system": "field", "temperature": "degC"},
        },
    ],
    "inflow": [
        {"inflow": SHALLOW_INFLOW},
        {
            "inflow": {
                "type": "VogelIPR.from_test",
                "reservoir_pressure": quantity(2000.0, "psi"),
                "rate": quantity(300.0, "bbl/d"),
                "pressure": quantity(1200.0, "psi"),
            },
            "pressure": quantity(800.0, "psi"),
            "curve_points": 6,
            "units": {"system": "field"},
        },
        {
            "inflow": {
                "type": "WigginsIPR",
                "reservoir_pressure": quantity(12.0, "MPa"),
                "max_oil_rate": quantity(80.0, "m3/d"),
                "max_water_rate": quantity(20.0, "m3/d"),
            },
            "rate": quantity(50.0, "m3/d"),
            "units": {"liquid_rate": "m3/d"},
        },
    ],
    "operating_point": [
        {"fluid": FLUID, "well": SHALLOW, "inflow": SHALLOW_INFLOW},
        {
            "fluid": FLUID,
            "well": SHALLOW,
            "inflow": SHALLOW_INFLOW,
            "method": "beggs_brill",
            "curves": True,
            "units": {"system": "field", "pressure": "bar"},
        },
    ],
}


# --------------------------------------------------------------------------- #
# Data in any unit, for the property tests
# --------------------------------------------------------------------------- #
def unit_names(kind: str) -> list[str]:
    return [*UNITS_BY_KIND[kind], *units._spellings(kind)]


def at(data: Any, path: Path) -> Any:
    for part in path:
        data = data[part]
    return data


def put(data: Any, path: Path, value: object) -> None:
    at(data, path[:-1])[path[-1]] = value


def with_units(
    written: Any, draw: Callable[[Any], Any], definition: str = "BlackOil"
) -> tuple[Any, Any]:
    """What an object wrote, in SI, with every quantity as a value with a unit of its kind.

    ``definition`` is the definition of the schema of a case that the data follow: the
    name of the class, or of a family of classes. Returns the data for a tool, and the
    same data in SI as ``to_si`` gives them, which are what the tool reads. A fraction
    stays a number in some of them, which it may; a column of numbers has one unit for
    all of them in some, and each its own in others.
    """
    wrong, marks = check(CASE_SCHEMA, {"$ref": f"#/$defs/{definition}"}, written)
    assert wrong == [], wrong
    kinds = dict(marks)
    for path, kind in kinds.items():
        # The schema cannot say which of the two viscosities a measured point holds: the
        # flag of the fluid does.
        if kind == "viscosity" and "viscosity_reference" in path:
            kinds[path] = (
                "kinematic_viscosity" if written["viscosity_reference_kinematic"] else kind
            )
    given_, expected = copy.deepcopy(written), copy.deepcopy(written)
    columns = {
        path[:-1] for path in kinds if isinstance(path[-1], int) and isinstance(path[-2], str)
    }
    for column in sorted(columns, key=repr):
        if not draw(st.booleans()):
            continue
        kind = kinds[(*column, 0)]
        unit = draw(st.sampled_from(unit_names(kind)))
        values = [
            float(v) for v in np.atleast_1d(units.from_si(at(written, column), unit, kind=kind))
        ]
        put(given_, column, {"value": values, "unit": unit})
        put(
            expected,
            column,
            [float(v) for v in np.atleast_1d(units.to_si(values, unit, kind=kind))],
        )
        for index in range(len(values)):
            del kinds[(*column, index)]
    for path, kind in sorted(kinds.items(), key=repr):
        if UNITS_BY_KIND[kind][0] == "1" and draw(st.booleans()):
            continue
        unit = draw(st.sampled_from(unit_names(kind)))
        value = float(units.from_si(at(written, path), unit, kind=kind))
        put(given_, path, {"value": value, "unit": unit})
        put(expected, path, float(units.to_si(value, unit, kind=kind)))
    return given_, expected


def quantity_in(
    draw: Callable[[Any], Any], number: float, kind: str
) -> tuple[dict[str, Any], float]:
    """``number`` as a value with a unit of its kind, and what ``to_si`` reads of it."""
    unit = draw(st.sampled_from(unit_names(kind)))
    value = float(units.from_si(number, unit, kind=kind))
    return {"value": value, "unit": unit}, float(units.to_si(value, unit, kind=kind))


@st.composite
def shown_units(draw: st.DrawFn, name: str) -> tuple[dict[str, str] | None, Units]:
    """The argument ``units`` of the tool ``name``, or none, and the units that it names."""
    if draw(st.booleans()):
        return None, Units()
    named: dict[str, str] = {}
    system = draw(st.sampled_from([None, "si", "field"]))
    if system is not None:
        named["system"] = system
    by_kind = {
        kind: draw(st.sampled_from(unit_names(kind)))
        for kind in TOOLS[name].kinds
        if draw(st.booleans())
    }
    return {**named, **by_kind}, Units("field" if system == "field" else "si", by_kind)
