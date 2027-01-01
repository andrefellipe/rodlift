"""Inputs that used to slip through, or to end in a raw Python error (issue #138)."""

from __future__ import annotations

import math
import warnings
from collections.abc import Callable
from functools import partial
from typing import Any

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from rodlift import units as u
from rodlift._validate import (
    _first_outside,
    check_pressure,
    check_temperature,
    require_count,
    require_finite,
)
from rodlift.exceptions import InvalidInputError, UnitsWarning
from rodlift.flow import FlowState
from rodlift.flow._field import to_field
from rodlift.flow.oil_water import in_situ_water_holdup, liquid_mixture_density
from rodlift.inflow import VogelIPR
from rodlift.nodal import operating_point
from rodlift.pvt import BlackOil, Correlations, PVTTable, Separator, water
from rodlift.rodpump import (
    Pump,
    PumpingUnit,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
    diagnose,
    discharge_pressure,
    free_gas_fraction,
    optimum_counterbalance,
    simulate,
    surface_liquid_rate,
)
from rodlift.traverse import Pipe, PipeSection, pressure_traverse

IN = 0.0254
RODS = RodString((RodSection(length=1000.0, diameter=0.75 * IN),), polished_rod_diameter=1.25 * IN)
TUBING = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN)
PUMP = Pump(plunger_diameter=1.75 * IN, dead_space=0.5)
MOTION = SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0)
FLUID = BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.4)
CONDITIONS: dict[str, Any] = {
    "intake_pressure": 1.5e6,
    "wellhead_pressure": 1.0e6,
    "pump_temperature": 340.0,
    "surface_temperature": 300.0,
    "damping_viscosity": 0.01,
}


def run(**kw: Any) -> Any:
    args: dict[str, Any] = {
        "rods": RODS, "tubing": TUBING, "pump": PUMP, "motion": MOTION, "fluid": FLUID,
    }  # fmt: skip
    args.update({k: kw.pop(k) for k in list(kw) if k in args})
    return simulate(*args.values(), **{**CONDITIONS, "points_per_cycle": 200, **kw})


# --------------------------------------------------------------------------- #
# Counts are integers
# --------------------------------------------------------------------------- #
def test_count_helper() -> None:
    assert require_count("n", 3) == 3
    assert require_count("n", np.int64(7), minimum=2) == 7
    assert type(require_count("n", np.int32(4))) is int
    for bad in (2.0, 2.5, "3", None, True, math.nan):
        with pytest.raises(InvalidInputError, match="n must be an integer"):
            require_count("n", bad)
    with pytest.raises(InvalidInputError, match="n must be at least 2, got 1"):
        require_count("n", 1, minimum=2)
    with pytest.raises(InvalidInputError, match="n must be between 2 and 9, got 10"):
        require_count("n", 10, minimum=2, maximum=9)


@given(st.integers(-1000, 1000), st.integers(-10, 10))
def test_count_helper_accepts_exactly_the_integers_from_the_minimum_up(n: int, low: int) -> None:
    if n >= low:
        assert require_count("n", n, minimum=low) == n
    else:
        with pytest.raises(InvalidInputError):
            require_count("n", n, minimum=low)


@pytest.mark.parametrize(
    ("argument", "value"),
    [("points_per_cycle", 200.5), ("cycles", 2.5), ("cycles", 0), ("points_per_cycle", 1)],
)
def test_simulate_refuses_counts_that_are_not_whole(argument: str, value: Any) -> None:
    with pytest.raises(InvalidInputError, match=argument):
        run(**{argument: value})


def test_other_counts_are_checked_too() -> None:
    card = run()
    kw: dict[str, Any] = {
        "strokes_per_minute": 8.0, "discharge_pressure": card.discharge_pressure,
    }  # fmt: skip
    for argument in ("resample", "fourier_terms", "position_harmonics"):
        with pytest.raises(InvalidInputError, match=f"{argument} must be an integer"):
            diagnose(RODS, card.surface_position, card.surface_load, **{**kw, argument: 1.5})
    with pytest.raises(InvalidInputError, match="resample must be at least 1"):
        diagnose(RODS, card.surface_position, card.surface_load, resample=0, **kw)
    ipr = VogelIPR(20e6, 40 / 86_400)
    with pytest.raises(InvalidInputError, match="points must be an integer"):
        operating_point(ipr, lambda q: 5e6 + 1e9 * q, points=2.5)  # type: ignore[arg-type]
    with pytest.raises(InvalidInputError, match="points must be at least 2"):
        operating_point(ipr, lambda q: 5e6 + 1e9 * q, points=1)
    for segments, message in ((2.5, "must be an integer"), (0, "must be at least 1")):
        with pytest.raises(InvalidInputError, match=f"segments {message}"):
            pressure_traverse(
                Pipe.vertical_well(1000.0, 0.062),
                FLUID,
                liquid_rate=1e-3,
                pressure=1e6,
                inlet_temperature=340.0,
                outlet_temperature=300.0,
                segments=segments,  # type: ignore[arg-type]
            )


# --------------------------------------------------------------------------- #
# Values that gave a wrong number
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("efficiency", [2.0, -0.1, math.nan, math.inf])
def test_gas_separation_efficiency_is_a_fraction(efficiency: float) -> None:
    """2.0 used to give a free-gas fraction of 1.34 and a negative liquid rate."""
    gassy = BlackOil(api=30.0, gas_sg=0.7, gor=80.0)
    with pytest.raises(InvalidInputError, match="gas_separation_efficiency"):
        free_gas_fraction(gassy, 2e6, 340.0, gas_separation_efficiency=efficiency)
    with pytest.raises(InvalidInputError, match="gas_separation_efficiency"):
        surface_liquid_rate(gassy, 2e6, 340.0, 1e-3, gas_separation_efficiency=efficiency)
    # Also for a fluid that is all water, where the answer does not depend on it.
    water = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.999999)
    with pytest.raises(InvalidInputError, match="gas_separation_efficiency"):
        free_gas_fraction(water, 2e6, 340.0, gas_separation_efficiency=efficiency)


@pytest.mark.parametrize(
    ("column", "values", "message"),
    [
        ("rs", (10.0, math.nan, 80.0), "PVTTable.rs must be finite"),
        ("rs", (10.0, -1.0, 80.0), "PVTTable.rs must not be negative"),
        ("bo", (1.05, -1.0, 1.25), "PVTTable.bo must be positive"),
        ("bo", (1.05, math.inf, 1.25), "PVTTable.bo must be finite"),
        ("pressure", (0.0, 5e6, 1e7), "PVTTable.pressure must be positive"),
        ("bubble_point", math.nan, "PVTTable.bubble_point must be finite"),
        ("bubble_point", -1.0, "PVTTable.bubble_point must be positive"),
        ("temperature", math.nan, "PVTTable.temperature must be finite"),
        ("temperature", 0.0, "PVTTable.temperature must be positive"),
        ("temperature", "370 K", "PVTTable.temperature must be one number"),
    ],
)
def test_pvt_table_checks_its_values(column: str, values: Any, message: str) -> None:
    table: dict[str, Any] = {
        "pressure": (1e6, 5e6, 1e7),
        "rs": (10.0, 45.0, 80.0),
        "bo": (1.05, 1.15, 1.25),
        "bubble_point": 1e7,
    }
    PVTTable(**table)
    table[column] = values
    with pytest.raises(InvalidInputError, match=message):
        PVTTable(**table)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("pressure", 0.0, "Separator.pressure must be positive, got 0.0"),
        ("pressure", -1.0e5, "Separator.pressure must be positive"),
        ("pressure", math.nan, "Separator.pressure must be finite"),
        ("pressure", math.inf, "Separator.pressure must be finite"),
        ("temperature", 0.0, "Separator.temperature must be positive"),
        ("temperature", math.nan, "Separator.temperature must be finite"),
    ],
)
def test_a_separator_is_at_a_positive_finite_state(field: str, value: float, message: str) -> None:
    """#273: a separator at 0 Pa made the bubble point one atmosphere; NaN gave NaN."""
    with pytest.raises(InvalidInputError, match=message):
        Separator(**{field: value})


def test_a_separator_makes_the_unit_checks_of_a_state() -> None:
    """#273: at 2,000 Pa and 400 K the solution GOR of Vazquez-Beggs was -8.8 m³/m³ unsaid."""
    with pytest.warns(UnitsWarning, match=r"Separator.pressure = 2000 Pa is outside"):
        Separator(pressure=2000.0, temperature=400.0)
    with pytest.warns(UnitsWarning, match=r"Separator.temperature = 60 K is outside"):
        Separator(temperature=60.0)  # 60 °F given as kelvin
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        Separator()
        Separator(pressure=101_325.0, temperature=250.0)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("separator", "oops", "separator must be a Separator, got 'oops'"),
        ("separator", Correlations(), "separator must be a Separator, got Correlations"),
        ("correlations", "standing", "correlations must be a Correlations, got 'standing'"),
        ("correlations", Separator(), "correlations must be a Correlations, got Separator"),
        ("pvt_table", "table", "pvt_table must be a PVTTable, got 'table'"),
    ],
)
def test_the_objects_of_a_fluid_are_of_their_class(field: str, value: Any, message: str) -> None:
    """#273: they were taken, and failed where used with an ``AttributeError``."""
    with pytest.raises(InvalidInputError, match=message):
        BlackOil(api=30.0, gas_sg=0.7, gor=80.0, **{field: value})


@pytest.mark.parametrize("water_sg", [0.999, 0.99, 0.76, 0.5, 1e-9])
def test_a_water_is_not_lighter_than_pure_water(water_sg: float) -> None:
    """#273: its solids were negative, -15,305 ppm at 0.99, and its viscosity at 0.5 too."""
    with pytest.raises(InvalidInputError, match=rf"water_sg must be 1 or more, got {water_sg}: "):
        BlackOil(api=30.0, gas_sg=0.7, gor=80.0, water_cut=0.5, water_sg=water_sg)
    with pytest.raises(InvalidInputError, match="relative to pure water at 60 °F"):
        BlackOil(api=30.0, gas_sg=0.7, gor=80.0, water_sg=water_sg)  # without water too
    gravities = np.array([1.07, water_sg, math.nan])
    calls: tuple[Callable[[], object], ...] = (
        lambda: water.salinity_ppm(gravities),
        lambda: water.water_viscosity(350.0, gravities),
        lambda: water.water_gas_solubility(1e7, 350.0, gravities),
    )
    for call in calls:
        with pytest.raises(InvalidInputError, match=rf"got {water_sg}: .* give an oil"):
            call()


def test_a_water_of_infinite_gravity_is_refused() -> None:
    """Its solids were NaN, with a warning of NumPy (#533)."""
    for passed in (math.inf, np.array([1.07, math.inf])):
        calls: tuple[Callable[[], object], ...] = (
            partial(water.salinity_ppm, passed),
            partial(water.water_viscosity, 350.0, passed),
            partial(water.water_gas_solubility, 1e7, 350.0, passed),
        )
        for call in calls:
            with pytest.raises(InvalidInputError, match=r"^water_sg must be finite, got inf$"):
                call()


def test_pure_water_and_a_missing_gravity_are_taken() -> None:
    assert BlackOil(api=30.0, gas_sg=0.7, gor=80.0, water_sg=1.0).water_sg == 1.0
    assert water.salinity_ppm(1.0) == 0.0
    np.testing.assert_array_equal(water.salinity_ppm([1.0, math.nan]), [0.0, math.nan])
    for value in (math.nan, math.inf, -1.0):
        with pytest.raises(InvalidInputError, match="water_sg must be"):
            BlackOil(api=30.0, gas_sg=0.7, gor=80.0, water_sg=value)


def test_fluid_state_must_be_positive() -> None:
    """A negative pressure used to give NaN properties; zero already raised."""
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=80.0)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UnitsWarning)
        for pressure, temperature in ((-1e6, 350.0), (0.0, 350.0), (1e7, -5.0), (1e7, 0.0)):
            with pytest.raises(InvalidInputError, match="must be positive"):
                fluid.properties(pressure, temperature)
        with pytest.raises(InvalidInputError, match="must be positive"):
            fluid.properties(np.array([1e7, -1e6]), 350.0)


def test_counterbalance_criterion_is_checked() -> None:
    """An unknown criterion used to be taken for "equal_peaks"."""
    unit = PumpingUnit(
        geometry="class_i",
        a=111.0 * IN, c=96.05 * IN, p=114.0 * IN, r=37.0 * IN, k=151.34 * IN, i=96.0 * IN,
        strokes_per_minute=8.0,
    )  # fmt: skip
    card = run(motion=unit)
    with pytest.raises(InvalidInputError, match="criterion must be"):
        optimum_counterbalance(card, unit, criterion="x")  # type: ignore[arg-type]
    assert optimum_counterbalance(card, unit) > 0.0
    assert optimum_counterbalance(card, unit, criterion="minimum_load_factor") > 0.0


def test_rods_must_fit_in_the_tubing() -> None:
    """They used to end in "section diameter must be positive, got -0.0022"."""
    thick = RodString(
        (RodSection(length=1000.0, diameter=2.5 * IN),), polished_rod_diameter=1.25 * IN
    )
    with pytest.raises(InvalidInputError, match="the rods do not fit in the tubing"):
        run(rods=thick)
    with pytest.raises(InvalidInputError, match="the rods do not fit in the tubing"):
        discharge_pressure(
            thick, TUBING, FLUID, liquid_rate=1e-4, wellhead_pressure=1e6,
            pump_temperature=340.0, surface_temperature=300.0,
        )  # fmt: skip


@pytest.mark.parametrize("roughness", [1.0, 0.05, -1e-6, math.nan])
def test_roughness_is_smaller_than_the_pipe(roughness: float) -> None:
    with pytest.raises(InvalidInputError, match="roughness"):
        PipeSection(length=100.0, inclination=math.pi / 2, diameter=0.05, roughness=roughness)
    PipeSection(length=100.0, inclination=math.pi / 2, diameter=0.05, roughness=0.0)
    PipeSection(length=100.0, inclination=math.pi / 2, diameter=0.05, roughness=1e-3)


STATE: dict[str, Any] = {
    "vsl": 1.0, "vsg": 0.5, "rho_l": 850.0, "rho_g": 50.0, "mu_l": 1e-3, "mu_g": 1e-5,
    "sigma": 0.02, "diameter": 0.06, "inclination": math.pi / 2, "pressure": 5e6,
}  # fmt: skip


@pytest.mark.parametrize(
    "split",
    [
        {"vso": 0.3, "vsw": 0.3},  # 0.6 of a liquid velocity of 1
        {"vso": 0.8, "vsw": 0.8},
        {"vso": -0.1, "vsw": 1.1},
        {"vso": math.nan, "vsw": 1.0},
        {"vso": 1.0, "vsw": math.inf},
    ],
)
def test_oil_and_water_velocities_add_up_to_the_liquid(split: dict[str, Any]) -> None:
    with pytest.raises(InvalidInputError, match="vso and vsw"):
        FlowState(**STATE, **split)


@pytest.mark.parametrize(
    ("split", "missing"),
    [({"vso": 1.0}, "vsw"), ({"vso": 0.3}, "vsw"), ({"vsw": 0.25}, "vso"), ({"vsw": 1.2}, "vso")],
)
def test_oil_and_water_velocities_are_given_together(split: dict[str, Any], missing: str) -> None:
    """One of the two alone was read as all the liquid in oil, or as no water (#296)."""
    with pytest.raises(InvalidInputError, match=f"given together.*Give {missing} too"):
        FlowState(**STATE, **split)


@pytest.mark.parametrize(
    ("split", "oil", "water"),
    [
        ({}, 1.0, 0.0),
        ({"vso": 0.4, "vsw": 0.6}, 0.4, 0.6),
        ({"vso": 1.0, "vsw": 0.0}, 1.0, 0.0),
        ({"vso": 0.0, "vsw": 1.0}, 0.0, 1.0),
    ],
)
def test_oil_and_water_velocities_that_are_consistent(
    split: dict[str, Any], oil: float, water: float
) -> None:
    """What a correlation reads is the split given, or all oil when none is."""
    field = to_field(FlowState(**STATE, **split))
    assert field.vso * u.FT == pytest.approx(oil, abs=1e-15)
    assert field.vsw * u.FT == pytest.approx(water, abs=1e-15)


# --------------------------------------------------------------------------- #
# Raw errors
# --------------------------------------------------------------------------- #
def test_motion_without_travel_is_refused() -> None:
    """It used to end in ZeroDivisionError inside the simulator."""
    still = SurfaceMotion(
        stroke_length=2.5, strokes_per_minute=5.0, cosine_coefficients=(), sine_coefficients=()
    )
    with pytest.raises(InvalidInputError, match="the polished rod does not move"):
        run(motion=still, points_per_cycle=None, cycles=None)


@pytest.mark.parametrize("inclination", [math.pi / 2, 0.1, -math.pi / 3])
def test_oil_water_holdup_of_a_liquid_at_rest(inclination: float) -> None:
    """Mukhopadhyay's equations divide by the velocity: ZeroDivisionError at rest."""
    kw: dict[str, Any] = {
        "diameter": 0.06, "inclination": inclination, "mu_liquid": 5e-3, "method": "mukhopadhyay",
    }  # fmt: skip
    assert in_situ_water_holdup(0.5, 0.0, 850.0, 1050.0, **kw) == 0.5
    assert liquid_mixture_density(0.5, 0.0, 850.0, 1050.0, **kw) == pytest.approx(950.0)
    assert 0.0 <= in_situ_water_holdup(0.5, 1e-6, 850.0, 1050.0, **kw) <= 1.0


# --------------------------------------------------------------------------- #
# The units warning names the value that is out of range
# --------------------------------------------------------------------------- #
def test_units_warning_reports_the_value_outside_the_range() -> None:
    """It reported the smallest element: "pressure = 1e+06 Pa is outside 5000-1e+09 Pa"."""
    with pytest.warns(UnitsWarning, match=r"pressure = 2e\+09 Pa is outside"):
        check_pressure("pressure", np.array([1e6, 2e9, 30.0]))
    with pytest.warns(UnitsWarning, match="temperature = 900 K is outside"):
        check_temperature("temperature", np.array([[350.0, 900.0], [60.0, 300.0]]))
    with pytest.warns(UnitsWarning, match="pressure = 14.7 Pa is outside"):
        check_pressure("pressure", 14.7)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        check_pressure("pressure", np.array([1e6, math.nan, 5e7]))
        check_temperature("temperature", 350.0)


@given(
    st.lists(st.floats(1.0, 1e12) | st.just(math.nan), min_size=1, max_size=8),
    st.floats(10.0, 1e6),
    st.floats(1e6, 1e10),
)
def test_first_value_outside_a_range(values: list[float], low: float, high: float) -> None:
    found = _first_outside("value", np.array(values), low, high)
    outside = [v for v in values if math.isfinite(v) and not low <= v <= high]
    assert found == (outside[0] if outside else None)


# --------------------------------------------------------------------------- #
# What is stored is what was checked (#91)
# --------------------------------------------------------------------------- #
SECTION = PipeSection(length=100.0, inclination=math.pi / 2, diameter=0.062)
ROD = RodSection(length=500.0, diameter=0.75 * IN)


def test_sections_given_as_a_list_are_kept_as_a_tuple() -> None:
    pipe = Pipe([SECTION, SECTION])  # type: ignore[arg-type]
    assert pipe.sections == (SECTION, SECTION)
    assert pipe == Pipe((SECTION, SECTION))
    assert hash(pipe) == hash(Pipe((SECTION, SECTION)))
    rods = RodString([ROD, ROD], polished_rod_diameter=1.25 * IN)  # type: ignore[arg-type]
    assert rods.sections == (ROD, ROD)
    assert hash(rods) == hash(RodString((ROD, ROD), polished_rod_diameter=1.25 * IN))
    one = iter([SECTION])  # any iterable, read once
    assert Pipe(one).sections == (SECTION,)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("sections", "message"),
    [
        (("x",), "must hold {kind} objects, got 'x'"),
        ((None,), "must hold {kind} objects, got None"),
        ("xy", "must be a sequence of {kind}, got 'xy'"),
        (5, "must be a sequence of {kind}, got 5"),
        ((), "at least one section"),
        ([], "at least one section"),
    ],
)
def test_sections_that_are_not_sections(sections: Any, message: str) -> None:
    with pytest.raises(InvalidInputError, match=message.format(kind="PipeSection")):
        Pipe(sections)
    with pytest.raises(InvalidInputError, match=message.format(kind="RodSection")):
        RodString(sections, polished_rod_diameter=1.25 * IN)


def test_one_section_without_its_tuple() -> None:
    with pytest.raises(InvalidInputError, match="put the single one in a tuple"):
        Pipe(SECTION)  # type: ignore[arg-type]
    with pytest.raises(InvalidInputError, match="put the single one in a tuple"):
        RodString(ROD, polished_rod_diameter=1.25 * IN)  # type: ignore[arg-type]
    with pytest.raises(InvalidInputError, match="must hold PipeSection objects"):
        Pipe((ROD,))  # type: ignore[arg-type]


@pytest.mark.parametrize("value", ["32", b"32", [32.0], (32.0,), np.array([32.0]), True, None, 3j])
def test_a_field_is_one_number(value: Any) -> None:
    with pytest.raises(InvalidInputError, match="api must be one number"):
        BlackOil(api=value, gas_sg=0.7, gor=50.0, water_cut=0.1)
    with pytest.raises(InvalidInputError, match="section length must be one number"):
        PipeSection(length=value, inclination=0.0, diameter=0.062)
    with pytest.raises(InvalidInputError, match="rod section length must be one number"):
        RodSection(length=value, diameter=0.75 * IN)
    with pytest.raises(InvalidInputError, match="stroke_length must be one number"):
        SurfaceMotion(stroke_length=value, strokes_per_minute=8.0)


@pytest.mark.parametrize(
    "value",
    [
        32,
        32.0,
        np.float64(32.0),
        np.int64(32),
        np.float32(32.0),
        np.array(32.0),
        np.array(32),
        np.array(32.0, dtype=np.float32),
        np.array(32, dtype=object),
    ],
)
def test_the_numbers_that_a_field_takes(value: Any) -> None:
    """One number of Python or NumPy, an array of no dimension too, kept as a float."""
    fluid = BlackOil(api=value, gas_sg=0.7, gor=50.0, water_cut=0.1)
    same = BlackOil(api=32.0, gas_sg=0.7, gor=50.0, water_cut=0.1)
    assert type(fluid.api) is float
    assert fluid.api == 32.0
    assert fluid == same
    assert hash(fluid) == hash(same)


@pytest.mark.parametrize(
    "value",
    [
        np.array(True),
        np.array(3.0 + 1.0j),
        np.array("32"),
        np.array(None, dtype=object),
        np.ma.masked_array(32.0),
        np.array([32.0]),
        np.array([[32.0]]),
    ],
)
def test_an_array_of_no_dimension_is_one_number_if_it_holds_one(value: Any) -> None:
    with pytest.raises(InvalidInputError, match="api must be one number"):
        BlackOil(api=value, gas_sg=0.7, gor=50.0, water_cut=0.1)


def test_an_integer_beyond_the_largest_float_is_refused() -> None:
    with pytest.raises(InvalidInputError, match="api must be one number that a float can hold"):
        BlackOil(api=2**1100, gas_sg=0.7, gor=50.0, water_cut=0.1)
    with pytest.raises(InvalidInputError, match="water_cut must be one number that a float"):
        BlackOil(api=32.0, gas_sg=0.7, gor=50.0, water_cut=10**400)


@pytest.mark.parametrize(
    "argument", ["liquid_rate", "pressure", "inlet_temperature", "outlet_temperature"]
)
@pytest.mark.parametrize("value", [[1.0e-3, 2.0e-3], np.array([1.0e6]), "1e6", True])
def test_a_traverse_is_of_one_well_at_one_rate(argument: str, value: Any) -> None:
    kw: dict[str, Any] = {
        "liquid_rate": 1.0e-3, "pressure": 1.0e6, "inlet_temperature": 330.0,
        "outlet_temperature": 300.0, argument: value,
    }  # fmt: skip
    fluid = BlackOil(api=32.0, gas_sg=0.7, gor=50.0, water_cut=0.1)
    with pytest.raises(InvalidInputError, match=f"{argument} must be one number"):
        pressure_traverse(Pipe.vertical_well(1000.0, 0.062), fluid, **kw)


def test_text_is_not_read_as_numbers_in_an_array_either() -> None:
    for values in (["1", "2"], np.array(["1.0"]), [b"1"], [None, 1.0], "1.0", b"1"):
        with pytest.raises(InvalidInputError, match="rate must be a number"):
            require_finite("rate", values)
    require_finite("rate", [1, 2.0, np.float32(3.0)])
    require_finite("rate", 1)
