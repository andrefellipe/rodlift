"""The rod pump refuses what it cannot compute with (issue #281).

The issue gave three tables of public functions of :mod:`rodlift.rodpump`: an array, a
list or text where one number is meant; a count or a control of a solver; NaN, infinity
or a geometry that cannot be. They stopped with an exception that is not rodlift's, or
returned NaN, infinity or a number for an input that has none. Each call of the tables
now raises :class:`~rodlift.exceptions.InvalidInputError`, whose message names what is
wrong, or returns a finite value. The first table and the counts were done in #271 and
#287; they are kept here with the rest.
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from rodlift import rodpump
from rodlift.exceptions import InvalidInputError
from rodlift.pvt import BlackOil
from rodlift.rodpump import damping as damping_module

# Typed as Any: the calls below give the functions what their types do not allow.
rp: Any = rodpump
damping: Any = damping_module
IN = 0.0254
T = rp.ROD_GRADE_TENSILE_STRENGTH["D"]
FLUID = BlackOil(api=30.0, gas_sg=0.7, gor=80.0, water_cut=0.3)
RODS = rp.RodString(
    (
        rp.RodSection(length=600.0, diameter=0.875 * IN),
        rp.RodSection(length=700.0, diameter=0.75 * IN),
    ),
    polished_rod_diameter=1.25 * IN,
)
TUBING = rp.Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN)
PUMP = rp.Pump(plunger_diameter=1.5 * IN, dead_space=0.5)
UNIT = rp.PumpingUnit(
    geometry="class_i", a=111 * IN, c=96.05 * IN, p=114 * IN, r=37 * IN, k=151.34 * IN,
    i=96 * IN, strokes_per_minute=8.0,
)  # fmt: skip
AIR_UNIT = rp.PumpingUnit(
    geometry="air_balanced", a=150 * IN, c=80 * IN, p=110 * IN, r=36 * IN, k=120 * IN,
    i=80 * IN, strokes_per_minute=8.0,
)  # fmt: skip
HARMONIC = rp.SurfaceMotion.harmonic(stroke_length=2.0, strokes_per_minute=8.0)
WEIGHTS = rp.CrankCounterbalance(max_moment=3.0e4)
WELL: dict[str, Any] = {
    "wellhead_pressure": 1.0e6,
    "pump_temperature": 330.0,
    "surface_temperature": 300.0,
}
COLUMN: dict[str, Any] = {"surface_temperature": 300.0, "bottom_temperature": 320.0}
INTAKE: dict[str, Any] = {
    "gas_sg": 0.7, "liquid_density": 820.0, "surface_temperature": 295.0,
    "pump_temperature": 325.0,
}  # fmt: skip
DAMPED: dict[str, Any] = {
    "sound_speed": 5100.0, "rod_length": 1500.0, "damping_factor": 0.05, "viscosity": 0.01,
    "rod_density": 7850.0, "tubing_inner_diameter": 0.062, "plunger_area": 1.5e-3,
}  # fmt: skip
PAIR, RATES = np.array([1.0e6, 2.0e6]), np.array([1.0e-4, 2.0e-4])


def _simulate(motion: rp.PumpingUnit | rp.SurfaceMotion) -> rp.RodPumpResult:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return rp.simulate(
            RODS, TUBING, PUMP, motion, FLUID, intake_pressure=1.5e6, damping_viscosity=0.01,
            **WELL,
        )  # fmt: skip


@pytest.fixture(scope="module")
def well() -> SimpleNamespace:
    """The card of a Class I unit, its torque, and what a diagnosis of it needs."""
    card = _simulate(UNIT)
    y, f = card.surface_position, card.surface_load
    measured = {
        "strokes_per_minute": 8.0, "discharge_pressure": card.discharge_pressure,
        "wellhead_pressure": 1.0e6,
    }  # fmt: skip
    diagnosed = rp.diagnose(RODS, y, f, **measured)
    power = {"hydraulic_power": 0.8 * diagnosed.pump_power}
    return SimpleNamespace(
        card=card, analysis=rp.torque_analysis(card, UNIT, WEIGHTS), y=y, f=f,
        power=power | measured, diagnosed=diagnosed, harmonic=_simulate(HARMONIC),
    )  # fmt: skip


Call = Callable[[SimpleNamespace], Any]

# Each call of the issue's tables, with the start of the message it is refused with.
REFUSED: dict[str, tuple[Call, str]] = {
    # An array, a list or text where one number is meant (#271, #287).
    "free_gas_fraction: two pressures": (
        lambda w: rp.free_gas_fraction(FLUID, PAIR, 340.0),
        "pressure must be one number",
    ),
    "surface_liquid_rate: two rates": (
        lambda w: rp.surface_liquid_rate(FLUID, 1.0e6, 340.0, RATES),
        "displacement must be one number",
    ),
    "pump_intake_pressure: two pressures": (
        lambda w: rp.pump_intake_pressure(PAIR, 400.0, 1300.0, **INTAKE),
        "casing_pressure must be one number",
    ),
    "damping_coefficients: two diameters": (
        lambda w: rp.damping_coefficients(rod_diameter=np.array([0.019, 0.022]), **DAMPED),
        "rod_diameter must be one number",
    ),
    "rod_string_loading: a grade for a strength": (
        lambda w: rp.rod_string_loading(w.card, tensile_strength="D"),
        "tensile_strength must be one number",
    ),
    "gearbox_torque: two unbalances": (
        lambda w: rp.gearbox_torque(UNIT, WEIGHTS, 1.0, 4.0e4, structural_unbalance=[1.0, 2.0]),
        "structural_unbalance must be one number",
    ),
    "parse_unit_designation: a number": (
        lambda w: rp.parse_unit_designation(228),
        "designation must be text such as 'C-228D-213-86', got 228",
    ),
    "goodman_allowable_stress: text": (
        lambda w: rp.goodman_allowable_stress("1e8", T),
        "min_stress must be a number or an array of numbers",
    ),
    "PumpingUnit.position: text": (lambda w: UNIT.position("1.0"), "theta must be a number"),
    # A count or a control of a solver (#287, and the tolerance here).
    "gas_column_pressure: 20.0 segments": (
        lambda w: rp.gas_column_pressure(5.0e5, 400.0, 0.7, **COLUMN, segments=20.0),
        "segments must be an integer",
    ),
    "gas_column_pressure: '20' segments": (
        lambda w: rp.gas_column_pressure(5.0e5, 400.0, 0.7, **COLUMN, segments="20"),
        "segments must be an integer",
    ),
    "pump_intake_pressure: NaN segments": (
        lambda w: rp.pump_intake_pressure(5.0e5, 400.0, 1300.0, **INTAKE, segments=math.nan),
        "segments must be an integer",
    ),
    "pump_intake_pressure: infinite segments": (
        lambda w: rp.pump_intake_pressure(5.0e5, 400.0, 1300.0, **INTAKE, segments=math.inf),
        "segments must be an integer",
    ),
    "estimate_damping: 2.5 iterations": (
        lambda w: rp.estimate_damping(RODS, w.y, w.f, **w.power, max_iterations=2.5),
        "max_iterations must be an integer",
    ),
    "estimate_damping: no tolerance": (
        lambda w: rp.estimate_damping(RODS, w.y, w.f, **w.power, tolerance=0.0),
        "tolerance must be positive, got 0.0",
    ),
    # NaN, infinity or a geometry that cannot be.
    "free_gas_fraction: NaN pressure": (
        lambda w: rp.free_gas_fraction(FLUID, math.nan, 340.0),
        "pressure must be finite, got nan",
    ),
    "surface_liquid_rate: NaN pressure": (
        lambda w: rp.surface_liquid_rate(FLUID, math.nan, 340.0, 1.0e-3),
        "pressure must be finite, got nan",
    ),
    "gearbox_torque: NaN crank angle": (
        lambda w: rp.gearbox_torque(UNIT, WEIGHTS, math.nan, 4.0e4),
        "theta must be finite, got nan",
    ),
    "permissible_load: NaN crank angle": (
        lambda w: rp.permissible_load(UNIT, WEIGHTS, math.nan, 2.0e4),
        "theta must be finite, got nan",
    ),
    "permissible_load: NaN unbalance": (
        lambda w: rp.permissible_load(UNIT, WEIGHTS, 1.0, 2.0e4, structural_unbalance=math.nan),
        "structural_unbalance must be finite, got nan",
    ),
    "max_moment_from_cbe: NaN effect": (
        lambda w: rp.max_moment_from_cbe(UNIT, math.nan),
        "cbe must be finite, got nan",
    ),
    "max_moment_from_cbe: infinite unbalance": (
        lambda w: rp.max_moment_from_cbe(UNIT, 3.0e4, structural_unbalance=math.inf),
        "structural_unbalance must be finite, got inf",
    ),
    "max_moment_from_cbe: infinite crank angle": (
        lambda w: rp.max_moment_from_cbe(UNIT, 4.0e4, api_crank_angle=math.inf),
        "api_crank_angle must be finite, got inf",
    ),
    "max_moment_from_cbe: an air-balanced unit": (
        lambda w: rp.max_moment_from_cbe(AIR_UNIT, 3.0e4),
        "an air-balanced unit has no crank counterweights",
    ),
    "critical_pumping_speed: an infinite stroke": (
        lambda w: rp.critical_pumping_speed(math.inf),
        "stroke_length must be positive and finite",
    ),
    "reducer_rating_speed: an infinite rating": (
        lambda w: rp.reducer_rating_speed(math.inf),
        "torque_rating must be positive and finite",
    ),
    "PumpingUnit.position: an infinite angle": (
        lambda w: UNIT.position(math.inf),
        "theta must be finite, got inf",
    ),
    "SurfaceMotion.position: an infinite angle": (
        lambda w: HARMONIC.position(math.inf),
        "theta must be finite, got inf",
    ),
    "annulus_k1: a rod of no radius": (
        lambda w: damping.annulus_k1(0.031, 0.0),
        "rod_radius must be positive, got 0.0",
    ),
    "annulus_k1: a rod as wide as its tubing": (
        lambda w: damping.annulus_k1(0.031, 0.031),
        "rod_radius must be smaller than tubing_radius, got 0.031 and 0.031",
    ),
    "annulus_k1: a rod wider than its tubing": (
        lambda w: damping.annulus_k1(0.011, 0.031),
        "rod_radius must be smaller than tubing_radius, got 0.031 and 0.011",
    ),
    "check_pumping_unit: the letter of an air-balanced unit": (
        lambda w: rp.check_pumping_unit("A-228D-213-86", w.card, w.analysis),
        "the geometry letter 'A' of the designation names the geometry 'air_balanced', but "
        "the card was simulated with a unit of geometry 'class_i'",
    ),
}

# The siblings that the issue gave, which do what is asked, and the one call of the
# tables that is now taken.
TAKEN: dict[str, Call] = {
    "rod_string_loading: a strength per section in an array": lambda w: (
        rp.rod_string_loading(w.card, tensile_strength=np.array([T, T])).max_stress
    ),
    "rod_string_loading: a strength per section in a list": lambda w: (
        rp.rod_string_loading(w.card, tensile_strength=[T, T]).max_stress
    ),
    "gas_column_pressure: two pressures": lambda w: rp.gas_column_pressure(
        PAIR, 400.0, 0.7, **COLUMN
    ),
    "estimate_damping": lambda w: rp.estimate_damping(RODS, w.y, w.f, **w.power),
    "annulus_k1": lambda w: damping.annulus_k1(0.031, 0.011),
    "check_pumping_unit: the letter of a Class I unit": lambda w: (
        rp.check_pumping_unit("C-228D-213-86", w.card, w.analysis).critical_speed
    ),
}


@pytest.mark.parametrize("case", sorted(REFUSED))
def test_what_cannot_be_computed_with_is_refused(case: str, well: SimpleNamespace) -> None:
    call, message = REFUSED[case]
    with pytest.raises(InvalidInputError) as raised:
        call(well)
    assert str(raised.value).startswith(message)


@pytest.mark.parametrize("case", sorted(TAKEN))
def test_what_can_be_computed_with_is_taken(case: str, well: SimpleNamespace) -> None:
    assert np.all(np.isfinite(TAKEN[case](well)))


def test_a_strength_per_section_is_the_same_in_an_array_and_in_a_list(
    well: SimpleNamespace,
) -> None:
    for strengths, deratings in (([T, 0.9 * T], [1.0, 0.8]), ([T, T], [0.9, 0.9])):
        listed = rp.rod_string_loading(well.card, tensile_strength=strengths, derating=deratings)
        arrays = rp.rod_string_loading(
            well.card, tensile_strength=np.array(strengths), derating=np.array(deratings)
        )
        assert repr(arrays) == repr(listed)
        np.testing.assert_array_equal(arrays.loading_percent, listed.loading_percent)


@pytest.mark.parametrize(
    ("strengths", "message"),
    [
        (np.array([[T, T]]), "tensile_strength must be one number"),
        (np.array([T]), r"tensile_strength needs one value per rod section \(2\), got 1"),
        (np.array([T, math.nan]), "tensile_strength must be finite"),
        ([T, -T], "tensile_strength must be positive"),
        (math.inf, "tensile_strength must be finite"),
        (np.ma.masked_array([T, T], mask=[False, True]), "tensile_strength must be one number"),
    ],
)
def test_a_strength_per_section_is_a_positive_number_for_each(
    strengths: Any, message: str, well: SimpleNamespace
) -> None:
    with pytest.raises(InvalidInputError, match=rf"^{message}"):
        rp.rod_string_loading(well.card, tensile_strength=strengths)


def test_a_derating_that_is_not_known_is_refused(well: SimpleNamespace) -> None:
    with pytest.raises(InvalidInputError, match=r"^derating must be finite"):
        rp.rod_string_loading(well.card, derating=[1.0, math.nan])


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
@pytest.mark.parametrize("argument", ["pressure", "temperature"])
def test_the_state_at_the_intake_is_a_finite_number(argument: str, value: float) -> None:
    """As in ``pump_intake_pressure`` and ``discharge_pressure`` (#281)."""
    state = {"pressure": 1.5e6, "temperature": 340.0} | {argument: value}
    water = BlackOil(api=30.0, gas_sg=0.7, gor=80.0, water_cut=1.0)
    calls: tuple[Callable[[], object], ...] = (
        lambda: rp.free_gas_fraction(FLUID, **state),
        lambda: rp.free_gas_fraction(water, **state),  # gave 0.0 for water alone
        lambda: rp.surface_liquid_rate(FLUID, displacement=1e-3, **state),
        lambda: rp.pump_fluid(FLUID, gas_separation_efficiency=0.5, **state),
    )
    for call in calls:
        with pytest.raises(InvalidInputError, match=rf"^{argument} must be finite"):
            call()
    with pytest.raises(InvalidInputError, match=r"^gas_separation_efficiency must be finite"):
        rp.free_gas_fraction(FLUID, 1.5e6, 340.0, gas_separation_efficiency=math.nan)


@pytest.mark.parametrize("letter", ["B", "C", "RM", "A", "M", ""])
def test_the_letter_of_the_unit_is_that_of_the_card(letter: str, well: SimpleNamespace) -> None:
    """The card is of a Class I unit: B, C and RM are Class I, A and M are not."""
    designation = f"{letter}-228D-213-86" if letter else "228D-213-86"
    if letter in ("A", "M"):
        with pytest.raises(InvalidInputError, match=rf"^the geometry letter '{letter}'"):
            rp.check_pumping_unit(designation, well.card, well.analysis)
    else:
        rp.check_pumping_unit(designation, well.card, well.analysis)


@pytest.mark.parametrize("geometry", ["class_i", "class_iii", "air_balanced"])
def test_the_geometry_given_is_that_of_the_card(geometry: str, well: SimpleNamespace) -> None:
    def check() -> rp.PumpingUnitCheck:
        return rp.check_pumping_unit("C-228D-213-86", well.card, geometry=geometry)

    if geometry == "class_i":
        assert check().critical_speed == pytest.approx(18.2423, rel=1e-5)
    else:
        with pytest.raises(InvalidInputError, match=rf"^geometry = '{geometry}' names"):
            check()


@pytest.mark.parametrize("geometry", ["nope", "", "Class_I", 1, ["class_i"]])
def test_an_unknown_geometry_is_called_unknown_for_every_card(
    geometry: object, well: SimpleNamespace
) -> None:
    """One mistake, one message, with or without a unit to compare the name with (#357).

    With the card of a unit the name was refused as that of another unit: "geometry =
    'nope' names the geometry 'nope', but the card was simulated with a unit of geometry
    'class_i'". A list failed in ``critical_pumping_speed`` with ``TypeError``.
    """
    message = r"^unknown geometry .*; valid: class_i, air_balanced, class_iii$"
    for card in (well.card, well.harmonic):
        with pytest.raises(InvalidInputError, match=message):
            rp.check_pumping_unit("C-228D-213-86", card, geometry=geometry)
    with pytest.raises(InvalidInputError, match=message):
        rp.critical_pumping_speed(2.0, geometry)


def test_a_card_without_a_unit_takes_any_letter() -> None:
    """A card of a motion that is not a unit says nothing of its geometry."""
    card = _simulate(HARMONIC)
    for letter in ("A", "C", "M"):
        checked = rp.check_pumping_unit(f"{letter}-228D-213-86", card)
        assert math.isfinite(checked.critical_speed)


# The functions that read the surface card of a simulation, each with what its message
# says that a diagnosed card does not keep.
TORQUE_READS = "the surface card and the motion that the torque is computed from"
SIMULATED_ONLY: dict[str, tuple[Callable[[Any], Any], str]] = {
    "check_pumping_unit": (
        lambda card: rp.check_pumping_unit("C-228D-213-86", card).structure_loading_percent,
        "the surface card and the pumping speed that the check of a unit reads",
    ),
    "torque_analysis": (lambda card: rp.torque_analysis(card, UNIT, WEIGHTS).peak, TORQUE_READS),
    "optimum_counterbalance": (lambda card: rp.optimum_counterbalance(card, UNIT), TORQUE_READS),
}


@pytest.mark.parametrize("function", sorted(SIMULATED_ONLY))
def test_a_diagnosed_card_is_refused_where_a_simulated_one_is_read(
    function: str, well: SimpleNamespace
) -> None:
    """It failed with ``'DiagnosticResult' object has no attribute 'motion'`` (#375)."""
    call, keeps = SIMULATED_ONLY[function]
    with pytest.raises(InvalidInputError) as raised:
        call(well.diagnosed)
    message = str(raised.value)
    assert message.startswith(f"result is a card of diagnose, which does not keep {keeps}: ")
    assert "give the result of simulate (a RodPumpResult)" in message
    assert math.isfinite(call(well.card))  # the simulated card of the same well is taken


@pytest.mark.parametrize("function", sorted(SIMULATED_ONLY))
@pytest.mark.parametrize("value", [None, "card", 1.0, (1.0, 2.0)])
def test_what_is_not_a_result_is_refused_as_the_result(function: str, value: object) -> None:
    call, _ = SIMULATED_ONLY[function]
    with pytest.raises(InvalidInputError, match=r"^result must be a RodPumpResult, got "):
        call(value)


def test_the_torque_of_a_measured_card_comes_from_gearbox_torque(well: SimpleNamespace) -> None:
    """What the refusal of a diagnosed card advises: the loads at their crank angles."""
    with pytest.raises(InvalidInputError, match=r"gearbox_torque, with its loads at their crank"):
        rp.torque_analysis(well.diagnosed, UNIT, WEIGHTS)
    parts = rp.gearbox_torque(UNIT, WEIGHTS, well.card.crank_angle, well.f)
    np.testing.assert_allclose(parts.net, well.analysis.net, rtol=1e-12, atol=1e-6)


def test_a_moment_of_counterweights_needs_a_unit_with_counterweights() -> None:
    class_iii = rp.PumpingUnit(
        geometry="class_iii", a=150 * IN, c=80 * IN, p=110 * IN, r=36 * IN, k=120 * IN,
        i=80 * IN, strokes_per_minute=8.0,
    )  # fmt: skip
    assert math.isfinite(rp.max_moment_from_cbe(class_iii, 3.0e4))
    assert math.isfinite(rp.max_moment_from_cbe(UNIT, 3.0e4))


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf, 0.0, -1.0])
def test_the_speeds_of_a_unit_need_a_positive_finite_size(value: float) -> None:
    for given_value in (value, [1.0, value]):
        with pytest.raises(InvalidInputError, match=r"^stroke_length must be positive and finite"):
            rp.critical_pumping_speed(given_value)
        with pytest.raises(InvalidInputError, match=r"^torque_rating must be positive and finite"):
            rp.reducer_rating_speed(given_value)


MOTIONS = {"PumpingUnit": UNIT, "SurfaceMotion": HARMONIC}


@given(
    theta=st.floats(-1e3, 1e3),
    motion=st.sampled_from(sorted(MOTIONS)),
)
def test_a_finite_crank_angle_has_a_position_within_the_stroke(theta: float, motion: str) -> None:
    moving = MOTIONS[motion]
    position = moving.position(theta)
    assert -1e-9 <= position <= moving.stroke_length + 1e-9
    assert math.isfinite(moving.velocity(theta))


@given(
    position=st.integers(0, 4),
    value=st.sampled_from([math.nan, math.inf, -math.inf]),
    motion=st.sampled_from(sorted(MOTIONS)),
    method=st.sampled_from(["position", "velocity"]),
)
def test_a_crank_angle_that_is_not_finite_is_refused_wherever_it_is(
    position: int, value: float, motion: str, method: str
) -> None:
    theta = np.linspace(0.0, 2.0 * math.pi, 5)
    theta[position] = value
    with pytest.raises(InvalidInputError, match=r"^theta must be finite"):
        getattr(MOTIONS[motion], method)(theta)


@given(tubing_radius=st.floats(0.005, 0.2), ratio=st.floats(1e-3, 0.999))
def test_the_factors_of_an_annulus_are_finite_and_negative(
    tubing_radius: float, ratio: float
) -> None:
    """Both oppose the motion of the rod; they keep their sign while the gap is a
    thousandth of the radius or more (at a millionth, rounding gives ``k2`` the other)."""
    rod_radius = ratio * tubing_radius
    k1 = damping.annulus_k1(tubing_radius, rod_radius)
    k2 = damping.annulus_k2(tubing_radius, rod_radius)
    assert math.isfinite(k1)
    assert math.isfinite(k2)
    assert k1 < 0.0
    assert k2 < 0.0
    for factor in (damping.annulus_k1, damping.annulus_k2):
        with pytest.raises(InvalidInputError, match=r"^rod_radius must be smaller"):
            factor(rod_radius, tubing_radius)


PIP_NUMBERS = {
    "casing_pressure": 5.0e5, "fluid_level": 400.0, "pump_depth": 1300.0, "gas_sg": 0.7,
    "liquid_density": 820.0, "surface_temperature": 295.0, "pump_temperature": 325.0,
    "annular_gas_rate": 0.0, "surface_tension": 0.02, "y_n2": 0.0, "y_co2": 0.0,
    "y_h2s": 0.0,
}  # fmt: skip


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
@pytest.mark.parametrize("argument", sorted(PIP_NUMBERS))
def test_every_number_of_the_intake_pressure_is_finite(argument: str, value: float) -> None:
    """The temperatures, the gravity and the fractions gave NaN with a warning of NumPy."""
    with pytest.raises(InvalidInputError, match=rf"^{argument} must be finite"):
        rp.pump_intake_pressure(**(PIP_NUMBERS | {argument: value}))


@pytest.mark.parametrize("value", [0.0, -1.0])
@pytest.mark.parametrize("argument", ["casing_pressure", "surface_temperature", "pump_temperature"])
def test_the_absolute_state_of_the_annulus_is_positive(argument: str, value: float) -> None:
    with pytest.raises(InvalidInputError, match=rf"^{argument} must be positive, got {value}"):
        rp.pump_intake_pressure(**(PIP_NUMBERS | {argument: value}))


def test_the_valid_intake_pressure_is_finite() -> None:
    assert math.isfinite(rp.pump_intake_pressure(**PIP_NUMBERS).intake_pressure)
