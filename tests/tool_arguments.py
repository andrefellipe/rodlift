"""Arguments of the tools as a model writes them, for the tests of the tools.

The well of *Getting started*, whose numbers the documentation gives, and a shallow well,
whose calculations are quick: an operating point is some sixty pressure traverses, and the
tests that put anything in the place of an argument run it many times.
:data:`VALID_FLOW` has, for each tool of flow, arguments that its schema takes and that it
answers, and :data:`VALID_ROD_PUMP` those of the tools of the rod pump: the rod-pumped
well of *Getting started* (:data:`PUMPED`), and a pump at 300 m on a coarse grid, whose
operating point is quick.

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
    "A_CARD",
    "CASE",
    "DAMPING",
    "FLUID",
    "FOURIER_REPEATS",
    "INFLOW",
    "LATER",
    "PUMPED",
    "PUMPING_UNIT",
    "RATE",
    "RODS",
    "ROD_PUMP",
    "SHALLOW",
    "SHALLOW_INFLOW",
    "SHALLOW_PUMPED",
    "UNIT_DESIGNATION",
    "VALID_FLOW",
    "VALID_ROD_PUMP",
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


def quantity(value: float | list[float], unit: str) -> dict[str, Any]:
    """A value with the name of its unit, or a column of them, as an argument of a tool has it."""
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


#: The pumping unit of *Getting started*: a conventional unit by its API dimensions.
PUMPING_UNIT: Final[dict[str, Any]] = {
    "geometry": "class_i",
    "a": quantity(111.0, "in"),
    "c": quantity(96.05, "in"),
    "p": quantity(114.0, "in"),
    "r": quantity(37.0, "in"),
    "k": quantity(151.34, "in"),
    "i": quantity(96.0, "in"),
    "strokes_per_minute": quantity(8.0, "1/min"),
}
#: Its API Spec 11E designation (*Getting started*, section 6).
UNIT_DESIGNATION: Final = "C-228D-213-86"
#: The rod string of *Getting started*: 7/8 in over 3/4 in, as a model writes it.
RODS: Final[dict[str, Any]] = {
    "sections": [
        {"length": quantity(600.0, "m"), "diameter": quantity(0.875, "in")},
        {"length": quantity(900.0, "m"), "diameter": quantity(0.75, "in")},
    ],
    "polished_rod_diameter": quantity(1.25, "in"),
}
#: The rod pump of *Getting started* (section 5).
ROD_PUMP: Final[dict[str, Any]] = {
    "rods": RODS,
    "tubing": {
        "inner_diameter": quantity(2.441, "in"),
        "outer_diameter": quantity(2.875, "in"),
        "anchored": True,
    },
    "pump": {"plunger_diameter": quantity(1.75, "in"), "dead_space": quantity(0.5, "m")},
    "motion": {"type": "PumpingUnit", **PUMPING_UNIT},
}
#: The viscosity of the fluid around the rods that *Getting started* takes.
DAMPING: Final = quantity(0.005, "Pa.s")
#: The rod-pumped well of *Getting started*: the well years later, with its pump.
PUMPED: Final[dict[str, Any]] = {**LATER, "rod_pump": ROD_PUMP}

_SHALLOW_PUMP: Final[dict[str, Any]] = {
    "rods": {
        "sections": [{"length": quantity(300.0, "m"), "diameter": quantity(0.75, "in")}],
        "polished_rod_diameter": quantity(1.25, "in"),
    },
    "tubing": {"inner_diameter": quantity(62.0, "mm"), "outer_diameter": quantity(73.0, "mm")},
    "pump": {"plunger_diameter": quantity(1.5, "in"), "dead_space": quantity(0.3, "m")},
    "motion": {**ROD_PUMP["motion"], "strokes_per_minute": quantity(12.0, "1/min")},
}
#: A pump at 300 m on a grid of 200 points: its operating point takes a quarter of a second.
SHALLOW_PUMPED: Final[dict[str, Any]] = {
    "fluid": FLUID,
    "well": {
        "pipe": {
            "type": "Pipe.vertical_well",
            "depth": quantity(300.0, "m"),
            "diameter": quantity(62.0, "mm"),
        },
        "bottomhole_temperature": quantity(40.0, "degC"),
        "surface_temperature": quantity(25.0, "degC"),
        "wellhead_pressure": quantity(3.0, "bar"),
    },
    "inflow": {
        "type": "LinearIPR",
        "reservoir_pressure": quantity(12.0, "bar"),
        "productivity_index": quantity(0.02, "m3/d/kPa"),
    },
    "rod_pump": _SHALLOW_PUMP,
    "options": {"points_per_cycle": 200},
}
_SHALLOW_SIMULATED: Final[dict[str, Any]] = {
    **{name: part for name, part in SHALLOW_PUMPED.items() if name != "inflow"},
    "intake_pressure": quantity(10.0, "bar"),
    "damping_viscosity": quantity(2.0, "cP"),
}


def _a_product_is_one_wherever_it_lies() -> bool:
    """Whether NumPy rounds the product of two complex arrays the same wherever it lies.

    The product is computed away from its factors, and against each of them in memory.
    """
    count = 32
    step = np.arange(1.0, count + 1.0)
    first, second = step / 7.0 + 1j * step / 3.0, step / 11.0 - 1j * step / 13.0

    def product(of_first: int, of_second: int, of_product: int) -> bytes:
        room = np.empty(4 * count, dtype=complex)
        x, y, out = (room[start : start + count] for start in (of_first, of_second, of_product))
        x[:], y[:] = first, second
        return np.multiply(x, y, out=out).tobytes()

    apart = product(0, count + 1, 2 * count + 2)
    return all(
        product(*places) == apart
        for places in (
            (0, count + 1, 2 * count + 1),  # the product right after the second factor
            (0, 2 * count + 1, count),  # right after the first
            (count, 2 * count + 1, 0),  # right before the first
        )
    )


#: Whether a second run of the Fourier solution of a diagnosis gives the numbers of the first
#: to the last bit. With NumPy 1.26 it need not: that NumPy rounds the product of two complex
#: arrays in one way where the product lies in memory against one of its factors, and in
#: another way elsewhere, and the place of an array is not the same in a second run (measured
#: on Apple silicon: NumPy 1.26.0 and 1.26.4 give two products; 2.0.0 and the last version of
#: each minor one up to 2.5 give one). The Fourier solution multiplies complex amplitudes,
#: and the finite differences have no complex number. Where the product is not one, the
#: tests compare two runs of the Fourier solution within rounding, and a call that is
#: compared to the last bit names the other method.
FOURIER_REPEATS: Final = _a_product_is_one_wherever_it_lies()

#: A measured card of eight points, each column in one of the two forms that it takes.
A_CARD: Final[dict[str, Any]] = {
    "position": quantity([0.0, 0.5, 1.0, 1.5, 2.0, 1.5, 1.0, 0.5], "m"),
    "load": [quantity(load, "kN") for load in (30.0, 45.0, 50.0, 52.0, 50.0, 35.0, 30.0, 29.0)],
    "strokes_per_minute": quantity(8.0, "1/min"),
}

#: For each tool of the rod pump, arguments that its schema takes and that it answers.
VALID_ROD_PUMP: Final[dict[str, list[dict[str, Any]]]] = {
    "rod_pump_operating_point": [
        {**SHALLOW_PUMPED, "damping_viscosity": quantity(2.0, "cP")},
        {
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
            "units": {"system": "field", "force": "kN"},
        },
    ],
    "rod_pump_simulate": [
        _SHALLOW_SIMULATED,
        {
            **_SHALLOW_SIMULATED,
            "rod_pump": {
                **_SHALLOW_PUMP,
                "motion": {
                    "type": "SurfaceMotion.harmonic",
                    "stroke_length": quantity(60.0, "in"),
                    "strokes_per_minute": quantity(12.0, "1/min"),
                },
            },
            "discharge_pressure": quantity(400.0, "psig"),
            "card_points": 5,
            "units": {"system": "field", "length": "m"},
        },
    ],
    "rod_pump_design_checks": [
        _SHALLOW_SIMULATED,
        {
            **_SHALLOW_SIMULATED,
            "unit_rating": UNIT_DESIGNATION,
            "counterbalance_phase": quantity(0.0, "deg"),
            "structural_unbalance": quantity(-500.0, "lbf"),
            "tensile_strength": quantity(90_000.0, "psi"),
            "service_factor": 0.65,
            "goodman_method": "api",
            "derating": 0.9,
            "torque_points": 4,
            "units": {"system": "field", "torque": "kN.m"},
        },
        {
            **_SHALLOW_SIMULATED,
            "unit_rating": {
                "torque_rating": quantity(228_000.0, "in.lbf"),
                "structure_capacity": quantity(21_300.0, "lbf"),
                "max_stroke": quantity(86.0, "in"),
            },
            "counterbalance": {
                "type": "CrankCounterbalance",
                "max_moment": quantity(30.0, "kN.m"),
            },
        },
    ],
    "rod_pump_diagnose": [
        {"rods": RODS, "card": A_CARD, "discharge_pressure": quantity(11.77, "MPa")},
        {
            "rods": RODS,
            "card": A_CARD,
            "discharge_pressure": quantity(1700.0, "psig"),
            "wellhead_pressure": quantity(70.0, "psig"),
            "damping_coefficient": quantity(0.3, "1/s"),
            # A method by its name: the Fourier solution, where two runs of it are one.
            "method": "fourier" if FOURIER_REPEATS else "finite_difference",
            "card_points": 4,
            "units": {"system": "field", "power": "kW"},
        },
        {
            "rods": RODS,
            "card": A_CARD,
            "discharge_pressure": quantity(11.77, "MPa"),
            "damping_factor": 0.1,
        },
    ],
    "pumping_unit_kinematics": [
        {"pumping_unit": PUMPING_UNIT},
        {
            "pumping_unit": {**PUMPING_UNIT, "geometry": "class_iii"},
            "cycle_points": 5,
            "units": {"length": "in", "angle": "deg", "velocity": "ft/s"},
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
