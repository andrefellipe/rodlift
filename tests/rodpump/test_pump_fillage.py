"""A pump that fills partly: ``fillage`` of :func:`rodlift.rodpump.simulate` (issue #110).

Of the volume that such a pump takes in, at the intake pressure, the fraction ``fillage``
is the fluid of the well and the rest is gas at that pressure: the low-pressure gas of a
pumped-off well. The gas is compressed on the downstroke before the travelling valve
opens, so the load stays on the rods for part of the downstroke (a fluid pound), and it
leaves the pump with the fluid.

The published example is the sample case of Takacs (2015), §6.4.2.3.1 "Incomplete pump
fillage" (pp. 479-487): a plunger of 2 in with a stroke of 144 in, half filled with a
liquid that does not compress, a gas of gravity 0.6 at 150 °F above it, and a discharge
pressure of 1,600 psi (p. 481). Its Fig. 6.33 has the load on the plunger while that gas
is compressed, for intake pressures of 10, 50, 100, 200 and 400 psi, from Eq. 6.44,
``p_b = PIP (V1/V2) (Z2/Z1)``, and Eq. 6.45, ``F_o = A_p (p_d − p_b)`` (p. 480). The
handbook does not say with which deviation factors the figure was drawn. Those of these
tests are of the equation that it gives, Papay's (Eq. 2.28, p. 26), with the
pseudo-critical properties of its Eqs. 2.23 and 2.24 (p. 25); the pressures of the
sample case are taken as absolute.

Takacs, G. (2015). *Sucker-Rod Pumping Handbook: Production Engineering Fundamentals
and Long-Stroke Rod Pumping*. Gulf Professional Publishing, Waltham, MA.
"""

from __future__ import annotations

import dataclasses
import math
import warnings
from typing import Any, Final

import numpy as np
import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st
from test_pump_chamber import (
    ANCHORED,
    DEAD_OIL,
    DISCHARGE,
    FLUIDS,
    FREE,
    GASSY,
    INTAKE,
    MOTION,
    PUMP,
    RODS,
    SOME_GAS,
    TABLED,
    TEMPERATURE,
    run,
    said_of_a_pump_that_does_not_pump,
    simulator,
    traced,
    travel_needed,
)

from rodlift import units
from rodlift._report import collect
from rodlift.exceptions import (
    ConvergenceWarning,
    CorrelationDomainError,
    CorrelationRangeWarning,
    InvalidInputError,
    RodliftWarning,
    SimulationWarning,
)
from rodlift.flow import FlowRegime
from rodlift.pvt import BlackOil
from rodlift.pvt.gas import gas_fvf, z_factor
from rodlift.pvt.oil import dissolved_gas_sg_katz
from rodlift.pvt.water import water_fvf, water_gas_solubility
from rodlift.rodpump import (
    Pump,
    RodPumpResult,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
    default_points_per_cycle,
    discharge_pressure,
    free_gas_fraction,
    pump_fluid,
    rod_string_loading,
    simulate,
    surface_liquid_rate,
)
from rodlift.rodpump import intake as pump_intake
from rodlift.rodpump.intake import (
    WATER_COMPRESSIBILITY,
    _chamber_fluid,
    _chamber_volume,
    _fillage_gas_sg,
    _gas_is_free,
    _with_gas_of_the_fillage,
)
from rodlift.traverse import TraverseResult

IN, PSI, LBF = units.INCH, units.PSI, units.LBF

WATER = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=1.0)
#: An oil that holds all its gas at the intake of the tests: its bubble point is below it.
UNDERSATURATED = BlackOil(api=30.0, gas_sg=0.7, gor=3.0, water_cut=0.4)
SOUR = BlackOil(api=30.0, gas_sg=0.8, gor=40.0, water_cut=0.2, y_co2=0.05, y_h2s=0.02, y_n2=0.01)
EVERY_FLUID: Final = {
    **FLUIDS,
    "water": WATER,
    "undersaturated": UNDERSATURATED,
    "sour": SOUR,
}


def chamber(
    fluid: BlackOil,
    pressure: Any,
    fillage: float = 1.0,
    *,
    temperature: float = TEMPERATURE,
    water_compressibility: float = WATER_COMPRESSIBILITY,
) -> tuple[np.ndarray, float]:
    """The volume law of the chamber and the liquid fraction at the intake, without the
    warnings of the fluid model."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        return _chamber_fluid(
            fluid, np.asarray(pressure, dtype=float), temperature, water_compressibility, fillage
        )


def gas_of_the_fillage(
    fluid: BlackOil, intake: float = INTAKE, temperature: float = TEMPERATURE
) -> float:
    """Gravity of the gas that fills the rest of the barrel, as the chamber takes it."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        return _fillage_gas_sg(fluid, fluid.properties(intake, temperature), intake, temperature)


# --------------------------------------------------------------------------- #
# The sample case of the handbook (Takacs 2015, pp. 480-484)
# --------------------------------------------------------------------------- #
SAMPLE_GAS: Final = 0.6  # gas specific gravity (p. 481)
SAMPLE_TEMPERATURE: Final = 150.0  # pumping temperature, °F
SAMPLE_DISCHARGE: Final = 1600.0  # pump discharge pressure, psi
SAMPLE_STROKE: Final = 144.0  # plunger stroke length, in
SAMPLE_FILLAGE: Final = 0.5  # pump fillage, 50 %
SAMPLE_INTAKES: Final = (10.0, 50.0, 100.0, 200.0, 400.0)  # the curves of Fig. 6.33, psi
SAMPLE_WATER: Final = BlackOil(api=30.0, gas_sg=SAMPLE_GAS, gor=0.0, water_cut=1.0)
SAMPLE_KELVIN: Final = float(units.to_si(SAMPLE_TEMPERATURE, "degF", kind="temperature"))


def papay(reduced_pressure: Any, reduced_temperature: float) -> Any:
    """Deviation factor of Papay, as the handbook gives it (Eq. 2.28, p. 26)."""
    return (
        1.0
        - 3.52 * reduced_pressure / 10.0 ** (0.9813 * reduced_temperature)
        + 0.274 * reduced_pressure**2 / 10.0 ** (0.8157 * reduced_temperature)
    )


def handbook_z(pressure: Any, gravity: float = SAMPLE_GAS) -> Any:
    """Deviation factor of the gas of the sample case at a pressure in psia.

    Eq. 2.28 with the pseudo-critical pressure and temperature of Eqs. 2.23 and 2.24
    (p. 25), in psia and °R, and the temperature in °R as the handbook takes it in its
    Example 2.7, ``100 + 460``. ``gravity`` is for a gas of another gravity.
    """
    critical_pressure = 709.6 - 58.7 * gravity
    critical_temperature = 170.5 + 307.3 * gravity
    return papay(
        np.asarray(pressure) / critical_pressure,
        (SAMPLE_TEMPERATURE + 460.0) / critical_temperature,
    )


def sample_positions(intake: float, pressure: Any) -> tuple[np.ndarray, np.ndarray]:
    """Height of the plunger above the bottom of its stroke at chamber pressures (psi), in.

    The first array is of the chamber of the simulator with a liquid that does not
    compress, the second of Eq. 6.44 of the handbook: the liquid fills half of the
    stroke, 72 in, and the gas above it follows ``V2 = V1 (PIP/p_b) (Z2/Z1)``.
    """
    pressure = np.asarray(pressure, dtype=float)
    volume, liquid_fraction = chamber(
        SAMPLE_WATER,
        np.concatenate(([intake], pressure)) * PSI,
        SAMPLE_FILLAGE,
        temperature=SAMPLE_KELVIN,
        water_compressibility=0.0,
    )
    # "Pump fillage [...] is identical to the fraction of liquid in the barrel at the
    # end of the upstroke, 50%" (p. 484).
    assert liquid_fraction == SAMPLE_FILLAGE
    liquid = SAMPLE_FILLAGE * SAMPLE_STROKE
    gas = (SAMPLE_STROKE - liquid) * (intake / pressure) * handbook_z(pressure) / handbook_z(intake)
    return SAMPLE_STROKE * volume[1:] / volume[0], liquid + gas


def test_deviation_factor_of_the_handbook_is_that_of_its_example() -> None:
    """Example 2.7 (pp. 26-27): ``Z = 1 − 0.091 + 0.012 = 0.921`` at ``p_pr = 0.946`` and
    ``T_pr = 1.594``, for a gas of gravity 0.65 whose pseudo-critical properties are 671.4
    psia and 370.2 °R before the correction for its sour gases."""
    assert round(3.52 * 0.946 / 10.0 ** (0.9813 * 1.594), 3) == 0.091
    assert round(0.274 * 0.946**2 / 10.0 ** (0.8157 * 1.594), 3) == 0.012
    assert papay(0.946, 1.594) == pytest.approx(0.921, abs=5e-4)
    assert round(709.6 - 58.7 * 0.65, 1) == 671.4
    assert round(170.5 + 307.3 * 0.65, 1) == 370.2


@pytest.mark.parametrize("intake", SAMPLE_INTAKES)
def test_gas_of_the_sample_case_is_compressed_as_the_handbook_compresses_it(
    intake: float,
) -> None:
    """Fig. 6.33 (p. 481): where the plunger is at each pressure of the gas below it.

    Within 0.3 in of the 144 in of the stroke at every pressure. The difference is the
    deviation factor: that of Dranchuk and Abou-Kassem here, with the pseudo-critical
    properties of the fluid model, and Papay's in the handbook.
    """
    pressure = np.geomspace(intake, SAMPLE_DISCHARGE, 40)
    ours, handbook = sample_positions(intake, pressure)
    assert ours[0] == handbook[0] == SAMPLE_STROKE  # the top of the stroke
    np.testing.assert_allclose(ours, handbook, rtol=0.0, atol=0.3)
    assert np.all(np.diff(ours) < 0.0)
    # The valve opens above the liquid, by what the gas takes at the discharge pressure.
    assert SAMPLE_FILLAGE * SAMPLE_STROKE < ours[-1] < SAMPLE_STROKE


def test_travelling_valve_of_the_sample_case_opens_where_the_handbook_reads_it() -> None:
    """The two positions that the handbook reads from its figures.

    At 400 psi "the traveling valve opens" "at a plunger stroke length of 87.5 in"
    (p. 482). Eq. 6.44 with Papay's factors gives 88.7 in for the data of the sample
    case, 1.2 in from the printed number, and the chamber of the simulator 88.4 in,
    0.9 in from it. The printed number is what the equation gives for a gas of gravity
    0.78 in place of 0.6, or a reading of the figure. At 10 psi, a fluid pound, there
    is "a distance of about 0.5 in between the plunger and the liquid before impact"
    (p. 484): 0.40 in by both.
    """
    liquid = SAMPLE_FILLAGE * SAMPLE_STROKE
    ours, handbook = sample_positions(400.0, [SAMPLE_DISCHARGE])
    assert ours[0] == pytest.approx(87.5, abs=1.0)
    assert handbook[0] == pytest.approx(87.5, abs=1.2)
    assert ours[0] == pytest.approx(88.44, abs=0.01)
    assert handbook[0] == pytest.approx(88.66, abs=0.01)
    heavier = handbook_z(SAMPLE_DISCHARGE, 0.78) / handbook_z(400.0, 0.78)
    assert liquid + liquid * (400.0 / SAMPLE_DISCHARGE) * heavier == pytest.approx(87.5, abs=0.01)
    ours, handbook = sample_positions(10.0, [SAMPLE_DISCHARGE])
    assert ours[0] - liquid == pytest.approx(0.5, abs=0.15)
    assert ours[0] - liquid == pytest.approx(0.40, abs=0.01)
    assert handbook[0] - liquid == pytest.approx(0.40, abs=0.01)


@pytest.mark.parametrize(
    ("intake", "fluid_load", "opens", "under_load"),
    [(400.0, 3770.0, 0.612, 0.459), (10.0, 4995.0, 0.500, 0.602)],
)
def test_card_of_the_sample_case_keeps_its_load_until_the_gas_is_compressed(
    intake: float, fluid_load: float, opens: float, under_load: float
) -> None:
    """A whole run with the pump of the sample case, half filled: its pump card.

    The load on the plunger is that of Eq. 6.45: "Fo FL = 2²π/4 (1,600 − 400) = 3,770 lb"
    (p. 482), and 4,995 lb at 10 psi (p. 484). It stays on the rods on the downstroke
    until the gas reaches the discharge pressure, at the height that the volume law
    gives: 0.612 of the height of the chamber at the top of the stroke at 400 psi, and
    half of it at 10 psi, where the valve opens as the plunger comes to the liquid. (The
    water of the simulator compresses: by 0.3 in of the 144 in of the handbook's stroke.)
    The handbook gives no rod string for its sample case: the well is that of these
    tests, with half a metre between the valves at rest, and the plunger comes down 46 %
    and 60 % of its travel under the load.
    """
    pump = Pump(plunger_diameter=2.0 * IN, dead_space=0.5)
    result = run(
        pump=pump, fluid=SAMPLE_WATER, intake_pressure=intake * PSI,
        discharge_pressure=SAMPLE_DISCHARGE * PSI, pump_temperature=SAMPLE_KELVIN,
        fillage=SAMPLE_FILLAGE,
    )  # fmt: skip
    assert result.status == "ok"
    load = result.pump_load
    assert float(np.ptp(load)) / LBF == pytest.approx(fluid_load, abs=0.5)
    # Anchored tubing: the valve spacing is the position of the plunger plus a constant.
    height = result.pump_position - np.min(result.pump_position) + result.min_valve_spacing
    volume, _ = chamber(
        SAMPLE_WATER, np.array([intake, SAMPLE_DISCHARGE]) * PSI, SAMPLE_FILLAGE,
        temperature=SAMPLE_KELVIN,
    )  # fmt: skip
    assert volume[1] / volume[0] == pytest.approx(opens, abs=1e-3)
    opens_at = float(np.max(height)) * volume[1] / volume[0]
    # The downstroke: the points of the card from the top of the stroke to its bottom.
    down = np.roll(np.arange(height.size), -int(np.argmax(height)))
    down = down[1 : int(np.argmin(height[down])) + 1]
    carried = load[down] > np.min(load) + 1e-6 * np.ptp(load)
    # The load is on the rods from the top of the stroke down to that height, which is
    # between the last point of the card with the load and the first without it. (The
    # table of the simulator is within 2 parts in 100,000 of the volume law. Further
    # down, at 10 psi, the plunger swings up for a moment and the valve closes again.)
    first = int(np.argmin(carried))
    assert first > 100
    assert np.all(carried[:first])
    assert not carried[first]
    assert height[down][first] < opens_at * (1.0 + 1e-4)
    assert height[down][first - 1] > opens_at * (1.0 - 1e-4)
    # Of the travel of the plunger down, that much is under the load.
    travel = float(np.max(height) - np.min(height))
    assert (float(np.max(height)) - opens_at) / travel == pytest.approx(under_load, abs=0.005)


# --------------------------------------------------------------------------- #
# The gas of the fillage in the chamber
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("fillage", [0.9, 0.5, 0.2])
@pytest.mark.parametrize("name", EVERY_FLUID)
def test_gas_of_the_fillage_is_gas_of_the_intake_that_follows_the_gas_law(
    name: str, fillage: float
) -> None:
    """``v_φ(p) = v(p) + v(p_i) (1 − φ)/φ · B_g(p)/B_g(p_i)``, with the public functions."""
    fluid = EVERY_FLUID[name]
    pressure = np.geomspace(INTAKE, DISCHARGE, 33)
    full, liquid_of_the_fluid = chamber(fluid, pressure)
    partly, liquid_fraction = chamber(fluid, pressure, fillage)
    # At the intake the fluid of the well is the fillage of the volume, and its liquid
    # that share of the liquid of the fluid.
    assert partly[0] * fillage == pytest.approx(full[0], rel=1e-14)
    assert liquid_fraction == pytest.approx(fillage * liquid_of_the_fluid, rel=1e-14)
    free = free_gas_fraction(fluid, INTAKE, TEMPERATURE)
    assert liquid_of_the_fluid == pytest.approx(1.0 - free, rel=1e-12)
    # The rest is gas of the gravity of the free gas of the intake (the next test), and
    # of the composition of the gas of the fluid, compressed by the real-gas law.
    gravity = gas_of_the_fillage(fluid)
    z = z_factor(
        pressure, TEMPERATURE, gravity, y_n2=fluid.y_n2, y_co2=fluid.y_co2, y_h2s=fluid.y_h2s
    )
    b_g = gas_fvf(pressure, TEMPERATURE, z)
    np.testing.assert_allclose(
        partly - full, full[0] * (1.0 - fillage) / fillage * b_g / b_g[0], rtol=1e-12
    )
    # A fixed mass: smaller at every higher pressure.
    assert np.all(np.diff(partly) < 0.0)


def test_gas_of_the_fillage_has_the_gravity_of_the_free_gas_of_the_intake() -> None:
    """Lighter than all the gas of the fluid; of a fluid without gas, its ``gas_sg``."""
    gravity = {name: gas_of_the_fillage(fluid) for name, fluid in EVERY_FLUID.items()}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        free_gas = {
            name: float(fluid.properties(INTAKE, TEMPERATURE).free_gas_sg)
            for name, fluid in EVERY_FLUID.items()
        }
    for name in ("some gas", "gassy", "sour"):
        assert gravity[name] == free_gas[name]
    assert gravity["some gas"] == pytest.approx(0.643, abs=1e-3)
    assert gravity["gassy"] == pytest.approx(0.682, abs=1e-3)
    assert gravity["sour"] == pytest.approx(0.791, abs=1e-3)
    # A dead oil and water have no gas of their own: the gravity that they were given.
    assert gravity["dead oil"] == gravity["water"] == 0.7
    # The oil that holds all its gas at the intake: the gas that it gives up first, the
    # lightest, and not the 0.7 that the fluid model reports where no gas is free (#523).
    assert gravity["undersaturated"] == 0.56
    assert free_gas["undersaturated"] == 0.7


# --------------------------------------------------------------------------- #
# The gas of the fillage where no gas is free at the intake (#523)
# --------------------------------------------------------------------------- #
#: Fluids by the gas that they give up first as the pressure falls, with its gravity.
#: In seven, Katz's gravity of the gas in solution is above that of all the gas where the
#: first gas is free, and that gas is the lightest that the fluid can hold: methane, with
#: the carbon dioxide, the hydrogen sulfide and the nitrogen of the sour fluid. In the
#: heavy oil, in the oil with 30 % of water and in the last fluid it is below, and the
#: first gas has the gravity of all the gas. With water, the first gas is free below the
#: bubble point of the oil, at 0.47 of it with 99 % of water, where the oil holds less
#: gas and Katz's gravity is larger: 0.81 at the bubble point and 0.89 at the first free
#: gas of that fluid, whose gas has a gravity of 0.85. In the last two fluids the first
#: gas is free where Katz's gravity is 1.1007, above the gravity of the gas of the one
#: and below that of the other.
FIRST_GAS: Final[dict[str, tuple[BlackOil, float]]] = {
    "oil alone": (BlackOil(api=35.0, gas_sg=0.85, gor=60.0), 0.56),
    "heavy oil": (BlackOil(api=12.0, gas_sg=0.7, gor=60.0), 0.7),
    "undersaturated": (UNDERSATURATED, 0.56),
    "some gas": (SOME_GAS, 0.56),
    "sour": (SOUR, 0.56 * 0.92 + 0.967 * 0.01 + 1.52 * 0.05 + 1.18 * 0.02),
    "table": (TABLED, 0.56),
    "water holds little": (BlackOil(api=35.0, gas_sg=0.85, gor=200.0, water_cut=0.3), 0.85),
    "water holds half": (BlackOil(api=35.0, gas_sg=0.85, gor=200.0, water_cut=0.99), 0.56),
    "water holds a tenth": (BlackOil(api=45.0, gas_sg=1.1, gor=60.0, water_cut=0.9), 0.56),
    "a heavier gas": (BlackOil(api=45.0, gas_sg=1.101, gor=60.0, water_cut=0.9), 1.101),
}


def has_free_gas(fluid: BlackOil, pressure: float, temperature: float = TEMPERATURE) -> bool:
    """Whether a billionth of the volume of ``fluid`` is gas at ``pressure`` (Pa)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        return bool(free_gas_fraction(fluid, pressure, temperature) > 1e-9)


def first_free_gas(fluid: BlackOil, temperature: float = TEMPERATURE) -> float:
    """Pressure at which the first gas of ``fluid`` is free as the pressure falls, Pa.

    The highest pressure at which a billionth of the volume of the fluid is gas, within a
    part in 10¹²: by bisection from twice the bubble point down to 0.1 MPa, where the
    fluid has free gas, with :func:`~rodlift.rodpump.free_gas_fraction`.
    """
    assert has_free_gas(fluid, 1.0e5, temperature)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        low, high = 1.0e5, 2.0 * float(fluid.bubble_point(temperature))
        assert free_gas_fraction(fluid, high, temperature) == 0.0
        while high > low * (1.0 + 1e-12):
            middle = math.sqrt(low * high)
            if free_gas_fraction(fluid, middle, temperature) > 1e-9:
                low = middle
            else:
                high = middle
    return low


def across_the_first_free_gas(
    fluid: BlackOil, first: float, fillage: float, temperature: float = TEMPERATURE
) -> tuple[list[np.ndarray], list[float]]:
    """The chamber and the GOR that goes up the tubing, a millionth below and above ``first``.

    The volume of the chamber at 33 pressures from the intake to three times it.
    """
    volumes, gors = [], []
    for part in (1.0 - 1e-6, 1.0 + 1e-6):
        intake = first * part
        pressure = intake * 3.0 ** (np.arange(33) / 32.0)
        volumes.append(chamber(fluid, pressure, fillage, temperature=temperature)[0])
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RodliftWarning)
            gors.append(_with_gas_of_the_fillage(fluid, intake, temperature, fillage).gor)
    return volumes, gors


@pytest.mark.parametrize("name", FIRST_GAS)
def test_gas_of_the_fillage_above_the_first_free_gas_is_that_gas(name: str) -> None:
    """Where no gas is free at the intake: the gas that is free next below it.

    The limit from below of the gravity that the fluid model gives its free gas. The
    model reports the gravity of all the gas where none is free, which was the gravity of
    the gas of the fillage until #523: another gas on the two sides of the pressure of
    the first free gas, in all of these fluids but the three whose first gas has the
    gravity of all their gas.
    """
    fluid, gravity = FIRST_GAS[name]
    first = first_free_gas(fluid)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        bubble_point = float(fluid.bubble_point(TEMPERATURE))
        below = float(fluid.properties(first * (1.0 - 1e-6), TEMPERATURE).free_gas_sg)
        held = float(fluid.properties(first, TEMPERATURE).rs)
    assert first <= bubble_point
    # Katz's gravity of the gas that the oil holds there, and that of all the gas.
    assert (float(dissolved_gas_sg_katz(fluid.api, held)) > fluid.gas_sg) == (
        gravity < fluid.gas_sg
    )
    # A millionth below the first free gas: the gas of the fluid model, which is there
    # at its limit.
    assert below == pytest.approx(gravity, abs=1e-9)
    assert gas_of_the_fillage(fluid, first * (1.0 - 1e-6)) == below
    # Above it, next to it and far from it: that limit. (With water the first gas is free
    # below the bubble point of the oil, and the second pressure is between the two.)
    for intake in (
        first * (1.0 + 1e-6),
        max(first * (1.0 + 1e-6), 0.5 * (first + bubble_point)),
        1.2 * bubble_point,
        3.0 * bubble_point,
    ):
        assert gas_of_the_fillage(fluid, intake) == pytest.approx(gravity, rel=1e-15)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RodliftWarning)
            assert float(fluid.properties(intake, TEMPERATURE).free_gas_sg) == fluid.gas_sg


@pytest.mark.parametrize("fillage", [0.5, 0.05])
@pytest.mark.parametrize("name", [name for name in FIRST_GAS if name != "table"])
def test_chamber_does_not_jump_where_the_first_gas_is_free(name: str, fillage: float) -> None:
    """Two intake pressures two millionths apart, with the first free gas between them.

    Until #523 the volume of the chamber, at some pressure up to three times that of the
    intake, was another by 0.3 to 8.6 % at a fillage of 0.5 and by 0.9 to 25 % at 0.05,
    and the GOR that goes up the tubing by 0.4 to 25 %: in the six of these fluids whose
    first gas is lighter than all their gas. (The oil of the table is not here: above its
    bubble point the chamber follows the rows of the table and below it the correlation,
    which compress that oil by 1.2 and by 2.0 % up to three times the pressure.)
    """
    fluid, _ = FIRST_GAS[name]
    first = first_free_gas(fluid)
    (below, above), (gor_below, gor_above) = across_the_first_free_gas(fluid, first, fillage)
    np.testing.assert_allclose(above, below, rtol=1e-5)
    assert gor_above == pytest.approx(gor_below, rel=1e-5)
    assert gor_below > fluid.gor


def test_chamber_of_the_tabled_oil_has_the_gas_of_the_fillage_of_both_sides() -> None:
    """At the bubble point of a table the oil changes its law, and the gas does not.

    The difference of the chamber with a fillage and without one is the gas of the
    fillage: the same volume on the two sides of the bubble point, for each volume that
    the fluid has at the intake.
    """
    first = first_free_gas(TABLED)
    assert first == pytest.approx(6.0e6, rel=1e-6)
    gas = []
    for part in (1.0 - 1e-6, 1.0 + 1e-6):
        pressure = first * part * 3.0 ** (np.arange(33) / 32.0)
        filled = chamber(TABLED, pressure)[0]
        gas.append((chamber(TABLED, pressure, 0.5)[0] - filled) / filled[0])
    np.testing.assert_allclose(gas[1], gas[0], rtol=1e-5)
    # The oil: the rows of the table above, and the correlation below.
    above = chamber(TABLED, first * (1.0 + 1e-6) * np.array([1.0, 3.0]))[0]
    below = chamber(TABLED, first * (1.0 - 1e-6) * np.array([1.0, 3.0]))[0]
    assert above[1] / above[0] == pytest.approx(0.988, abs=5e-4)
    assert below[1] / below[0] == pytest.approx(0.980, abs=5e-4)


@pytest.mark.parametrize(("discharge", "fillage"), [(12.0e6, 0.5), (30.0e6, 0.2)])
def test_card_does_not_jump_where_the_first_gas_is_free(discharge: float, fillage: float) -> None:
    """The runs of #523: an oil alone, taken in a millionth below and above its bubble point.

    Until then the surface card of the second run was another by 5.0 and 8.2 % of the
    range of its loads, and the liquid rate by 0.4 and 1.5 %.
    """
    fluid, _ = FIRST_GAS["oil alone"]
    first = first_free_gas(fluid)
    below, above = (
        run(
            fluid=fluid, intake_pressure=first * part, discharge_pressure=discharge, fillage=fillage
        )
        for part in (1.0 - 1e-6, 1.0 + 1e-6)
    )
    assert below.status == above.status == "ok"
    change = float(np.max(np.abs(above.surface_load - below.surface_load)))
    assert change < 1e-4 * float(np.ptp(below.surface_load))
    assert above.liquid_rate == pytest.approx(below.liquid_rate, rel=1e-5)


@pytest.mark.parametrize("intake", [0.09e6, INTAKE, 30.0e6])
def test_fluid_without_gas_has_its_gas_gravity_in_the_barrel_at_any_pressure(
    intake: float,
) -> None:
    """A GOR of 0, or water alone: ``gas_sg`` is the gravity of the gas of the annulus.

    An oil with a trace of gas has the gas that it would give up first, here the
    lightest: also where none of its gas is ever free, because the oil holds more at the
    standard pressure. A step at a GOR of 0, for a chamber that does not jump where the
    intake pressure passes that of the first free gas.
    """
    assert gas_of_the_fillage(DEAD_OIL, intake) == gas_of_the_fillage(WATER, intake) == 0.7
    trace = BlackOil(api=30.0, gas_sg=0.7, gor=0.05)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        assert free_gas_fraction(trace, 0.09e6, TEMPERATURE) == 0.0
    assert gas_of_the_fillage(trace, intake) == 0.56


@pytest.mark.parametrize("intake", [0.09e6, INTAKE, 30.0e6])
def test_fluid_of_which_no_gas_is_free_at_the_standard_pressure_has_the_gas_of_its_oil(
    intake: float,
) -> None:
    """Where the search for the first free gas finds none, and below where it looks.

    An oil with water and a trace of gas, whose gas has the gravity of Katz's gas within
    0.0002: an oil without gas would give up the lightest gas first, and this one, which
    holds all its gas at every pressure, the gas of that gravity.
    """
    fluid = BlackOil(api=30.0, gas_sg=0.8499, gor=0.3, water_cut=0.5)
    assert float(dissolved_gas_sg_katz(30.0, 0.0)) == pytest.approx(0.85, abs=1e-12)
    assert 0.8497 < float(dissolved_gas_sg_katz(30.0, 0.3)) < 0.8499
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        for pressure in (0.09e6, units.P_STANDARD, intake):
            assert free_gas_fraction(fluid, pressure, TEMPERATURE) == 0.0
            # The oil holds all the gas, and the water none of it.
            assert float(fluid.properties(pressure, TEMPERATURE).rs) == fluid.gor
    assert gas_of_the_fillage(fluid, intake) == 0.8499


def test_search_for_the_first_free_gas_ends_after_its_passes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With one pass allowed where two are needed: the gas of the pressure above.

    The search keeps the 64th of its interval that holds the pressure of the first free
    gas, until the oil gives up the same first gas at the two ends of it, and for eight
    passes at most. From 1.2 times that pressure these two fluids need two. After one,
    the oil of the upper end holds enough gas for Katz's gravity to be below that of all
    the gas, and the oil of the lower end does not: the answer is then that of the upper
    end, all the gas, which is the first gas of the one fluid and not of the other.
    """
    fluid, gravity = FIRST_GAS["water holds a tenth"]
    heavier, all_the_gas = FIRST_GAS["a heavier gas"]
    intake = 1.2 * first_free_gas(fluid)
    assert gas_of_the_fillage(fluid, intake) == gravity == 0.56
    assert gas_of_the_fillage(heavier, intake) == all_the_gas == heavier.gas_sg
    monkeypatch.setattr(pump_intake, "_FIRST_GAS_PASSES", 1)
    assert gas_of_the_fillage(fluid, intake) == fluid.gas_sg == 1.1
    assert gas_of_the_fillage(heavier, intake) == all_the_gas


def test_search_for_the_first_free_gas_reports_nothing() -> None:
    """What the fluid says of pressures that the pump does not see is not passed on.

    At 420 K the dead-oil viscosity is outside the temperatures of its data, and the
    fluid says so each time that it is asked: once for the chamber of a pump that fills,
    and once for that of a pump that fills partly, whose gas a search finds.
    """
    temperature = 420.0
    fluid, gravity = FIRST_GAS["water holds a tenth"]
    intake = 1.2 * first_free_gas(fluid, temperature)
    pressure = intake * np.array([1.0, 2.0])
    with collect() as filled:
        _chamber_fluid(fluid, pressure, temperature, WATER_COMPRESSIBILITY)
    with collect() as partly:
        _chamber_fluid(fluid, pressure, temperature, WATER_COMPRESSIBILITY, 0.5)
    assert [said.category for said in filled] == [CorrelationRangeWarning]
    assert list(partly) == list(filled)
    # The search was made: the oil of the intake alone would give up all its gas first.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        held = float(fluid.properties(intake, temperature).rs)
    assert fluid._first_free_gas_sg(held) == fluid.gas_sg
    assert gas_of_the_fillage(fluid, intake, temperature) == gravity


def test_what_rounding_leaves_of_the_gas_is_not_free_gas_for_the_chamber() -> None:
    """At 200 intake pressures next above that of the first free gas of one fluid.

    The water of this fluid holds what its oil has given up, and the two sums of the gas
    in solution differ from the produced gas by a bit or two: at some of these pressures
    a part in 10¹⁸ of the gas is left over. For the fluid model that is not free gas, and
    it is not for the gas of the fillage either: the first gas at every one of these
    pressures, and a chamber that changes from one to the next as the pressure does.
    (With the gravity that the fluid model reports at the pressures where something is
    left over, the compression to three times the intake pressure would differ by 1.3 %
    between two pressures that are 5 millionths apart.)
    """
    fluid, gravity = FIRST_GAS["some gas"]
    intakes = first_free_gas(fluid) * np.linspace(1.000001, 1.001, 200)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        props = fluid.properties(intakes, TEMPERATURE)
    fw = fluid.water_cut
    left = (fluid.gor - np.asarray(props.rs)) * (1.0 - fw) - np.asarray(props.rw) * fw
    assert 0 < np.count_nonzero(left > 0.0) < intakes.size
    assert float(np.max(np.abs(left))) < 1e-15 * fluid.gor
    assert not np.any(_gas_is_free(fluid, np.asarray(props.rs), np.asarray(props.rw)))
    compression = []
    for intake in intakes.tolist():
        assert gas_of_the_fillage(fluid, intake) == gravity
        volume = chamber(fluid, intake * np.array([1.0, 3.0]), 0.5)[0]
        compression.append(float(volume[1] / volume[0]))
    assert float(np.max(np.abs(np.diff(compression)))) < 1e-7


@pytest.mark.parametrize(
    "name", ["oil alone", "undersaturated", "some gas", "sour", "water holds half"]
)
def test_chamber_tells_free_gas_as_the_fluid_model_does(name: str) -> None:
    """On 2,001 pressures within a thousandth of that of the first free gas.

    With free gas, the fluid model gives the gas in solution in these fluids a gravity
    above that of all the gas; without, it reports the gravity of all the gas for both.
    """
    fluid, _ = FIRST_GAS[name]
    first = first_free_gas(fluid)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        props = fluid.properties(first * np.linspace(0.999, 1.001, 2001), TEMPERATURE)
    free = _gas_is_free(fluid, np.asarray(props.rs), np.asarray(props.rw))
    np.testing.assert_array_equal(free, np.asarray(props.dissolved_gas_sg) > fluid.gas_sg)
    np.testing.assert_array_equal(free, np.asarray(props.free_gas_sg) < fluid.gas_sg)
    # Up to the pressure of the first free gas, and at none above it.
    assert np.flatnonzero(free).tolist() == list(range(1001))


@pytest.mark.parametrize("name", EVERY_FLUID)
def test_chamber_of_a_pump_that_fills_is_the_chamber_without_a_fillage(name: str) -> None:
    fluid = EVERY_FLUID[name]
    pressure = np.geomspace(INTAKE, DISCHARGE, 33)
    default, liquid = chamber(fluid, pressure)
    explicit, the_same = chamber(fluid, pressure, 1.0)
    assert np.array_equal(default, explicit)
    assert liquid == the_same
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        volume = _chamber_volume(fluid, pressure, TEMPERATURE, WATER_COMPRESSIBILITY)
    assert np.array_equal(default, volume)


@settings(max_examples=100, deadline=None)
@given(
    api=st.floats(15.0, 45.0),
    gor=st.one_of(st.just(0.0), st.floats(1.0, 300.0)),
    water_cut=st.floats(0.0, 1.0),
    intake=st.floats(3.0e5, 6.0e6),
    ratio=st.floats(1.05, 30.0),
    temperature=st.floats(300.0, 400.0),
    fillages=st.tuples(st.floats(0.01, 1.0), st.floats(0.01, 1.0)),
)
def test_gas_of_the_fillage_for_any_fluid(
    api: float,
    gor: float,
    water_cut: float,
    intake: float,
    ratio: float,
    temperature: float,
    fillages: tuple[float, float],
) -> None:
    """The less a pump fills, the more its content is compressed between two pressures:
    never more than a gas alone, never less than the fluid alone."""
    fluid = BlackOil(api=api, gas_sg=0.7, gor=gor, water_cut=water_cut)
    pressure = intake * ratio ** (np.arange(33) / 32.0)
    full, liquid = chamber(fluid, pressure, temperature=temperature)
    assume(bool(np.all(np.isfinite(full))))
    lower, upper = sorted(fillages)
    less, liquid_of_less = chamber(fluid, pressure, lower, temperature=temperature)
    more, liquid_of_more = chamber(fluid, pressure, upper, temperature=temperature)
    for fillage, volume, fraction in ((lower, less, liquid_of_less), (upper, more, liquid_of_more)):
        assert np.all(np.isfinite(volume))
        # At the intake: the fluid is the fillage of the volume, and the liquid its share.
        assert volume[0] * fillage == pytest.approx(full[0], rel=1e-12)
        assert fraction == pytest.approx(fillage * liquid, rel=1e-12)
        assert 0.0 < fraction <= fillage
        # A fixed mass, with all the fluid in it.
        assert np.all(np.diff(volume) < 0.0)
        assert np.all(volume >= full)
    slack = 1.0 + 1e-12
    assert np.all(less / less[0] <= more / more[0] * slack)
    assert np.all(more / more[0] <= full / full[0] * slack)
    # The gas alone: what the volume of the fillage's gas does (where that gas is enough
    # of the volume for a difference of two volumes to say it).
    if lower < 0.999:
        gas = (less - full) / (less[0] - full[0])
        assert np.all(gas <= less / less[0] * slack)
        assert gas[-1] > 0.3 / ratio  # as in test_volume_law_properties


# --------------------------------------------------------------------------- #
# Whole runs
# --------------------------------------------------------------------------- #
def same(one: Any, other: Any) -> bool:
    """Whether two values of a result are the same to the last bit (NaN is NaN)."""
    if isinstance(one, np.ndarray):
        return isinstance(other, np.ndarray) and bool(np.array_equal(one, other, equal_nan=True))
    if isinstance(one, float):
        return isinstance(other, float) and (one == other or (one != one and other != other))
    return bool(one == other)


@pytest.mark.parametrize(
    "more",
    [{}, {"tubing": FREE}, {"discharge_pressure": None}, {"cycles": 5, "points_per_cycle": 300}],
    ids=["anchored", "free", "traverse", "five cycles"],
)
@pytest.mark.parametrize("name", FLUIDS)
def test_pump_that_fills_is_the_run_without_a_fillage_to_the_last_bit(
    name: str, more: dict[str, Any]
) -> None:
    """``fillage=1`` is the default: not a number of the run changes (issue #110)."""
    default = run(fluid=FLUIDS[name], **more)
    explicit = run(fluid=FLUIDS[name], fillage=1.0, **more)
    for field in dataclasses.fields(RodPumpResult):
        one, other = getattr(default, field.name), getattr(explicit, field.name)
        assert same(one, other), field.name
    assert default.fillage == 1.0


def test_pump_that_all_but_fills_is_all_but_the_pump_that_fills() -> None:
    """The limit: the gas of the fillage goes to nothing without a jump."""
    full = run(fluid=SOME_GAS)
    nearly = run(fluid=SOME_GAS, fillage=1.0 - 1e-9)
    assert nearly.fillage == 1.0 - 1e-9
    assert nearly.liquid_fraction == pytest.approx(full.liquid_fraction, rel=2e-9)
    assert nearly.liquid_rate == pytest.approx(full.liquid_rate, rel=1e-6)
    assert nearly.effective_pump_stroke == pytest.approx(full.effective_pump_stroke, rel=1e-6)
    np.testing.assert_allclose(nearly.surface_load, full.surface_load, rtol=1e-6)
    np.testing.assert_allclose(nearly.pump_position, full.pump_position, rtol=0.0, atol=1e-6)


@pytest.mark.parametrize("name", FLUIDS)
def test_result_says_the_fillage_and_the_liquid_of_what_the_pump_takes_in(name: str) -> None:
    fluid = FLUIDS[name]
    free = free_gas_fraction(fluid, INTAKE, TEMPERATURE)
    for fillage in (1.0, 0.6):
        result = run(fluid=fluid, fillage=fillage, cycles=3)
        assert result.fillage == fillage
        assert result.liquid_fraction == pytest.approx(fillage * (1.0 - free), rel=1e-12)
    # A dead oil has no gas of its own: its liquid is the fillage.
    assert run(fluid=DEAD_OIL, fillage=0.6, cycles=3).liquid_fraction == 0.6
    # With a separator, the fluid is the one admitted to the pump.
    separating = Pump(plunger_diameter=1.75 * IN, dead_space=0.5, gas_separation_efficiency=0.5)
    admitted = pump_fluid(GASSY, INTAKE, TEMPERATURE, gas_separation_efficiency=0.5)
    left = free_gas_fraction(admitted, INTAKE, TEMPERATURE)
    result = run(fluid=GASSY, pump=separating, fillage=0.6, cycles=3)
    assert result.liquid_fraction == pytest.approx(0.6 * (1.0 - left), rel=1e-12)
    assert left < free_gas_fraction(GASSY, INTAKE, TEMPERATURE)


@pytest.mark.parametrize("tubing", [ANCHORED, FREE], ids=["anchored", "free"])
@pytest.mark.parametrize("fillage", [0.8, 0.4])
@pytest.mark.parametrize("name", FLUIDS)
def test_what_a_pump_that_fills_partly_takes_in_leaves_it(
    name: str, fillage: float, tubing: Tubing, monkeypatch: pytest.MonkeyPatch
) -> None:
    fluid = FLUIDS[name]
    result, trace = traced(monkeypatch, fluid=fluid, tubing=tubing, fillage=fillage, cycles=40)
    assert result.status == "ok"
    model = trace.model
    spacing, pressure, charge, before = trace.last_cycle(400)
    closed = (pressure > INTAKE) & (pressure < DISCHARGE)
    assert closed.sum() > 5
    # Both valves closed: not a bit of the content changes, and it fills the chamber at
    # the pressure of the volume law, which is that of the fluid with the gas of the
    # fillage.
    assert np.array_equal(charge[closed], before[closed])
    np.testing.assert_allclose(
        spacing[closed], charge[closed] * trace.relative_volume(pressure[closed]), rtol=1e-12
    )
    exact, _ = chamber(fluid, np.asarray(model.tab_p), fillage)
    np.testing.assert_allclose(model.tab_w, exact / exact[-1], rtol=1e-12)
    # Periodic cycle: what comes in through one valve leaves through the other.
    assert model.admitted == pytest.approx(model.discharged, rel=1e-9)
    # Of the volume taken in at the intake, the fillage is the fluid: its liquid is
    # the liquid delivered.
    taken_in = result.effective_pump_stroke * PUMP.area / MOTION.period
    assert result.liquid_rate == pytest.approx(
        fillage * surface_liquid_rate(fluid, INTAKE, TEMPERATURE, taken_in), rel=1e-12
    )


@pytest.mark.parametrize("name", FLUIDS)
def test_load_stays_on_the_rods_for_more_of_the_cycle_as_the_fillage_falls(name: str) -> None:
    """The travelling valve opens later, and less liquid is delivered."""
    under_load, rates = [], []
    for fillage in (1.0, 0.8, 0.6, 0.4):
        result = run(fluid=FLUIDS[name], fillage=fillage)
        assert result.status == "ok"
        load = result.pump_load
        under_load.append(float(np.mean(load > np.min(load) + 1e-6 * np.ptp(load))))
        rates.append(result.liquid_rate)
    assert under_load == sorted(under_load)
    assert under_load[-1] > under_load[0] + 0.04
    assert rates == sorted(rates, reverse=True)
    # Less than in proportion to the fillage: the gas left between the valves at the
    # bottom of the stroke expands before the standing valve opens.
    assert rates[-1] < 0.4 * rates[0]


def test_release_of_the_load_late_in_the_downstroke_compresses_the_bottom_rods() -> None:
    """Water at a low intake pressure, 0.3 MPa under 12 MPa: a fluid pound.

    The load leaves the rods at once, where the string comes down fast, and the bottom
    of the string goes into compression: 3.9 kN of effective load at a fillage of 0.8
    on the 400 points in a cycle of these tests and 4.4 kN on the default grid of this
    well, 1,500 points (4.9 kN on either with 50 cm between the valves in place of 15),
    and none when the pump fills. The handbook describes it (Takacs 2015, p. 486:
    the compressive forces "cannot usually be detected on the pump card; only the
    variation of effective loads along the rod string gives a proper indication"). The
    model has the release of the load, and not the impact of the plunger on the liquid.
    """
    pump = Pump(plunger_diameter=1.75 * IN, dead_space=0.15)
    at = {"fluid": WATER, "pump": pump, "intake_pressure": 0.3e6, "discharge_pressure": 12.0e6}
    full = run(**at)
    pound = run(fillage=0.8, **at)
    assert full.status == pound.status == "ok"
    assert rod_string_loading(full).in_compression == (False, False)
    assert rod_string_loading(pound).in_compression == (False, True)
    assert full.min_effective_load is not None
    assert pound.min_effective_load is not None
    assert float(np.min(full.min_effective_load)) >= 0.0
    assert float(np.min(pound.min_effective_load)) == pytest.approx(-3.9e3, abs=0.2e3)
    # On the default grid, which is what a run without ``points_per_cycle`` has.
    assert default_points_per_cycle(RODS, MOTION) == 1500
    fine = run(fillage=0.8, points_per_cycle=None, **at)
    assert fine.min_effective_load is not None
    assert float(np.min(fine.min_effective_load)) == pytest.approx(-4.4e3, abs=0.2e3)
    # The pump card says nothing of it: the load on the plunger stays between the same
    # two levels.
    assert float(np.ptp(pound.pump_load)) == pytest.approx(float(np.ptp(full.pump_load)), rel=1e-9)


def test_pump_that_fills_too_little_is_gas_locked_and_says_so() -> None:
    """Half a metre between the valves and a fifth of the pump filled, of a gassy oil."""
    with pytest.warns(SimulationWarning, match="the pump does not pump") as caught:
        result = run_with_warnings(fluid=GASSY, fillage=0.2)
    assert result.status == "not_pumping"
    assert result.liquid_rate == result.effective_pump_stroke == 0.0
    free = free_gas_fraction(GASSY, INTAKE, TEMPERATURE)
    assert result.liquid_fraction == pytest.approx(0.2 * (1.0 - free), rel=1e-12)
    said = [str(note.message) for note in caught if "does not pump" in str(note.message)]
    # The gas that the warning names is all the gas of what the pump takes in, and the
    # travel that the fluid takes is that of the fluid with that gas: 2.49 m, where the
    # plunger travels 2.23 m and the fluid of the same pump, full, would take 1.00 m.
    needed = travel_needed(result, GASSY, PUMP, fillage=0.2)
    assert said == [
        said_of_a_pump_that_does_not_pump(
            result,
            needed,
            f"{100.0 * (1.0 - result.liquid_fraction):.3g} % gas by volume at the intake, "
            "at a fillage of 0.2",
        )
    ]
    assert 100.0 * (1.0 - result.liquid_fraction) == pytest.approx(95.3, abs=0.05)
    assert result.pump_stroke == pytest.approx(2.226, abs=5e-3)
    assert needed == pytest.approx(2.493, abs=5e-3)
    assert travel_needed(result, GASSY, PUMP) == pytest.approx(0.996, abs=5e-3)
    # A liquid without gas of its own is locked by the gas of the fillage alone.
    wide = Pump(plunger_diameter=1.75 * IN, dead_space=3.0)
    with pytest.warns(SimulationWarning, match="90 % gas by volume at the intake, at a fillage"):
        assert run_with_warnings(fluid=DEAD_OIL, pump=wide, fillage=0.1).status == "not_pumping"
    # And the two pumps pump when they fill.
    assert run(fluid=GASSY).status == run(fluid=DEAD_OIL, pump=wide).status == "ok"


def test_pump_that_fills_and_is_gas_locked_names_the_free_gas_of_its_fluid() -> None:
    """Three metres between the valves, and a gassy oil: this pump is gas locked when it
    fills, by the free gas of its own fluid. The gas that its warning names is the free
    gas of the fluid, and no fillage (the second review of the pull request of issue
    #110: no test had this text, which the text of a pump that fills partly is written
    next to). The warning is one, and it is given from the place of the call."""
    wide = Pump(plunger_diameter=1.75 * IN, dead_space=3.0)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = run_with_warnings(fluid=GASSY, pump=wide)
    assert result.status == "not_pumping"
    assert result.fillage == 1.0
    assert free_gas_fraction(GASSY, INTAKE, TEMPERATURE) == pytest.approx(0.766, abs=5e-4)
    needed = travel_needed(result, GASSY, wide)
    assert [(w.category, str(w.message), w.filename) for w in caught] == [
        (
            SimulationWarning,
            said_of_a_pump_that_does_not_pump(
                result, needed, "76.6 % free gas by volume at the intake"
            ),
            __file__,
        )
    ]
    # The plunger has nine tenths of the stroke of the polished rod, and its fluid takes
    # two and a half times that stroke.
    assert result.pump_stroke == pytest.approx(2.289, abs=5e-3)
    assert needed == pytest.approx(6.29, abs=0.02)


def test_pump_that_does_not_pump_when_it_fills_is_not_promised_to_pump_when_it_fills_more() -> None:
    """A stroke of 0.25 m and a tubing that is free to stretch: the plunger hardly moves
    in its barrel, and the pump does not pump when it fills. At a fillage of 0.9 the
    warning said that a pump that fills more would work (the review of the pull request
    of issue #110): it would not. The warning promises nothing now (#509): at either
    fillage it says that the plunger travels millimetres of the 0.25 m.
    """
    short = SurfaceMotion(stroke_length=0.25, strokes_per_minute=8.0)
    at = {"fluid": WATER, "motion": short, "tubing": FREE}
    with warnings.catch_warnings(record=True) as when_it_fills:
        warnings.simplefilter("always")
        full = run_with_warnings(**at)
    with warnings.catch_warnings(record=True) as at_a_fillage:
        warnings.simplefilter("always")
        partly = run_with_warnings(fillage=0.9, **at)
    assert full.status == partly.status == "not_pumping"
    needed = travel_needed(full, WATER, PUMP)
    assert [(w.category, str(w.message), w.filename) for w in when_it_fills] == [
        (
            SimulationWarning,
            said_of_a_pump_that_does_not_pump(full, needed, "no free gas"),
            __file__,
        )
    ]
    more = travel_needed(partly, WATER, PUMP, fillage=0.9)
    assert [(w.category, str(w.message), w.filename) for w in at_a_fillage] == [
        (
            SimulationWarning,
            said_of_a_pump_that_does_not_pump(
                partly, more, "10 % gas by volume at the intake, at a fillage of 0.9"
            ),
            __file__,
        )
    ]
    # Full, the plunger travels 1.4 mm and the water takes 2.3 mm; with a tenth of gas it
    # travels 8.7 mm, and the fluid takes 51 mm.
    assert (full.pump_stroke, needed) == pytest.approx((1.392e-3, 2.323e-3), rel=0.01)
    assert (partly.pump_stroke, more) == pytest.approx((8.68e-3, 50.7e-3), rel=0.01)


def run_with_warnings(**kw: Any) -> RodPumpResult:
    """:func:`run`, whose warnings are those of the simulator and no others."""
    args: dict[str, Any] = {
        "intake_pressure": INTAKE,
        "discharge_pressure": DISCHARGE,
        "wellhead_pressure": 1.0e6,
        "pump_temperature": TEMPERATURE,
        "surface_temperature": 300.0,
        "damping_viscosity": 0.01,
        "points_per_cycle": 400,
        **kw,
    }
    fluid, pump = args.pop("fluid"), args.pop("pump", PUMP)
    tubing, motion = args.pop("tubing", ANCHORED), args.pop("motion", MOTION)
    return simulate(RODS, tubing, pump, motion, fluid, **args)


# --------------------------------------------------------------------------- #
# The gas of the fillage in the tubing
# --------------------------------------------------------------------------- #
UP_THE_TUBING: Final[dict[str, Any]] = {
    "liquid_rate": 20.0 / 86_400,
    "wellhead_pressure": 1.0e6,
    "pump_temperature": TEMPERATURE,
    "surface_temperature": 300.0,
}


@pytest.mark.parametrize("fillage", [0.9, 0.5])
@pytest.mark.parametrize("name", [*FLUIDS, "undersaturated", "sour"])
def test_gas_of_the_fillage_goes_up_the_tubing_with_the_fluid(name: str, fillage: float) -> None:
    """The discharge pressure is that of the fluid with that gas added to its GOR."""
    fluid = EVERY_FLUID[name]
    # The volume factor of the gas of the fillage at the intake: that of the free gas of
    # the fluid, and of the first gas of the oil that holds all its gas there.
    b_g = float(
        gas_fvf(
            INTAKE,
            TEMPERATURE,
            z_factor(
                INTAKE,
                TEMPERATURE,
                gas_of_the_fillage(fluid),
                y_n2=fluid.y_n2,
                y_co2=fluid.y_co2,
                y_h2s=fluid.y_h2s,
            ),
        )
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        if name != "undersaturated":
            assert b_g == pytest.approx(float(fluid.properties(INTAKE, TEMPERATURE).bg), rel=1e-14)
        # Volume at the intake of the fluid of a unit volume of stock-tank liquid.
        at_intake = 1.0 / surface_liquid_rate(fluid, INTAKE, TEMPERATURE, 1.0)
        # The gas that fills the rest of the barrel, as a standard volume: per stock-tank
        # liquid, and per stock-tank oil in the GOR.
        gas = at_intake * (1.0 - fillage) / fillage / b_g
        richer = dataclasses.replace(fluid, gor=fluid.gor + gas / (1.0 - fluid.water_cut))
        with_fillage = discharge_pressure(
            RODS, ANCHORED, fluid, intake_pressure=INTAKE, fillage=fillage, **UP_THE_TUBING
        )
        of_the_richer = discharge_pressure(RODS, ANCHORED, richer, **UP_THE_TUBING)
        of_the_fluid = discharge_pressure(RODS, ANCHORED, fluid, **UP_THE_TUBING)
        filled = discharge_pressure(
            RODS, ANCHORED, fluid, intake_pressure=INTAKE, fillage=1.0, **UP_THE_TUBING
        )
    assert with_fillage == pytest.approx(of_the_richer, rel=1e-12)
    assert filled == of_the_fluid
    # More gas in the column: a lower pressure at the pump for the same liquid.
    assert with_fillage < of_the_fluid


#: Water cuts on the two sides of the one from which a fluid is water alone, and above.
ABOUT_WATER_ALONE: Final = (1.0 - 1.1e-5, 1.0 - 1e-5, 1.0 - 1e-6, 1.0 - 1e-9, 1.0)


@pytest.mark.parametrize("fillage", [0.95, 0.5, 0.05, 0.002])
def test_the_gas_of_the_fillage_goes_up_the_tubing_with_water_alone(fillage: float) -> None:
    """#524: the discharge pressure went from 15.74 to 16.64 MPa at a water cut of
    0.99999, from which the gas of the fillage was left out. A dead oil and water alone
    have gas of the same gravity in the barrel."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        given = {"intake_pressure": INTAKE, "fillage": fillage, **UP_THE_TUBING}
        pressures = [
            discharge_pressure(RODS, ANCHORED, dataclasses.replace(WATER, water_cut=fw), **given)
            for fw in ABOUT_WATER_ALONE
        ]
        full = discharge_pressure(RODS, ANCHORED, WATER, **UP_THE_TUBING)
    assert pressures == pytest.approx([pressures[0]] * len(pressures), rel=1e-5)
    assert pressures[-1] < full


@given(
    water=st.builds(
        BlackOil,
        api=st.floats(8.0, 60.0),
        gas_sg=st.floats(0.6, 1.2),
        gor=st.just(0.0),
        water_cut=st.sampled_from([1.0 - 1e-5, 1.0 - 1e-8, 1.0]),
        water_sg=st.floats(1.0, 1.15),
    ),
    intake=st.floats(2e5, 2e7),
    temperature=st.floats(290.0, 420.0),
    fillage=st.floats(1e-6, 0.999),
)
@settings(max_examples=60, deadline=None)
@example(water=WATER, intake=INTAKE, temperature=TEMPERATURE, fillage=0.5)
def test_water_alone_takes_up_the_gas_that_the_pump_took_in(
    water: BlackOil, intake: float, temperature: float, fillage: float
) -> None:
    """Per volume of water at the intake ``(1 - fillage)/fillage`` volumes of gas, by the
    volume factors of the water and of a gas of ``gas_sg``, and not by those of a fluid."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        up = _with_gas_of_the_fillage(water, intake, temperature, fillage)
        bw = water_fvf(intake, temperature)
        bg = gas_fvf(intake, temperature, z_factor(intake, temperature, water.gas_sg))
    gas = up.gor * (1.0 - up.water_cut)
    assert gas == pytest.approx((1.0 - fillage) / fillage * bw / bg, rel=2e-5)
    # What carries it is a trace, and everything else is the fluid that was given.
    assert 1.0 - up.water_cut == pytest.approx(1e-5, rel=1e-9)
    assert dataclasses.replace(up, gor=0.0, water_cut=water.water_cut) == water


def test_the_flow_of_water_with_the_gas_of_the_fillage_is_that_of_water_and_gas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In the middle of every segment of the tubing: the water by its volume factor, and the
    gas that the water does not dissolve by its own, at the gravity that the fluid model
    gives the free gas (0.687 at the pump: the heavier part of the 0.7 is in the water)."""
    kept: list[TraverseResult] = []
    march = simulator.pressure_traverse

    def traverse(*args: Any, **options: Any) -> TraverseResult:
        kept.append(march(*args, **options))
        return kept[-1]

    monkeypatch.setattr(simulator, "pressure_traverse", traverse)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        discharge_pressure(
            RODS, ANCHORED, WATER, intake_pressure=INTAKE, fillage=0.5, **UP_THE_TUBING
        )
    (result,) = kept
    p, t = (0.5 * (x[1:] + x[:-1]) for x in (result.pressure, result.temperature))
    bw = water_fvf(p, t)
    gas = water_fvf(INTAKE, TEMPERATURE) / gas_fvf(
        INTAKE, TEMPERATURE, z_factor(INTAKE, TEMPERATURE, WATER.gas_sg)
    )
    free = gas - water_gas_solubility(p, t, WATER.water_sg)
    assert np.all(free > 0.0)
    up = _with_gas_of_the_fillage(WATER, INTAKE, TEMPERATURE, 0.5)
    gas_sg = up.properties(p, t).free_gas_sg
    expected = free * gas_fvf(p, t, z_factor(p, t, gas_sg)) / bw
    np.testing.assert_allclose(result.vsg / result.vsl, expected, rtol=2e-4)


def test_in_the_chamber_the_gas_of_the_fillage_is_there_with_water_alone() -> None:
    full, _ = chamber(WATER, [INTAKE, DISCHARGE])
    partly, liquid = chamber(WATER, [INTAKE, DISCHARGE], 0.5)
    assert liquid == 0.5
    assert partly[1] / partly[0] < 0.6 < 0.99 < full[1] / full[0]


def test_water_alone_with_the_gas_of_a_fillage_says_nothing_of_an_oil() -> None:
    """The oil that carries the gas is not one that the caller gave: at 8 °API the
    correlation of its viscosity is out of its range."""
    heavy = dataclasses.replace(WATER, api=8.0)
    given = {"intake_pressure": INTAKE, "fillage": 0.5, **UP_THE_TUBING}
    with warnings.catch_warnings(record=True) as said:
        warnings.simplefilter("always")
        discharge_pressure(RODS, ANCHORED, heavy, **given)
    assert said == []
    with pytest.warns(CorrelationRangeWarning, match="not valid below 10 °API"):
        discharge_pressure(RODS, ANCHORED, dataclasses.replace(heavy, water_cut=0.9999), **given)


@pytest.mark.parametrize("name", ["dead oil", "gassy"])
def test_discharge_pressure_of_a_run_is_that_of_its_fillage(name: str) -> None:
    """Without a discharge pressure, the tubing of the run has the gas of the fillage,
    and the apparent liquid rate of the pump the fillage's share."""
    fluid = FLUIDS[name]
    result = run(fluid=fluid, fillage=0.5, discharge_pressure=None, cycles=3)
    apparent = PUMP.area * MOTION.stroke_length * MOTION.strokes_per_minute / 60.0
    liquid = apparent * 0.5 * (1.0 - free_gas_fraction(fluid, INTAKE, TEMPERATURE))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        expected = discharge_pressure(
            RODS, ANCHORED, fluid, liquid_rate=liquid, wellhead_pressure=1.0e6,
            pump_temperature=TEMPERATURE, surface_temperature=300.0, intake_pressure=INTAKE,
            fillage=0.5,
        )  # fmt: skip
    assert result.discharge_pressure == expected
    assert (
        result.discharge_pressure
        < run(fluid=fluid, discharge_pressure=None, cycles=3).discharge_pressure
    )


def test_water_alone_is_a_water_cut_within_a_hundred_thousandth_of_one() -> None:
    """From a water cut of ``1 − 1e-5`` a fluid is water alone: no gas to separate and
    none free at the intake. Next below it the fluid has both (with the limit at
    ``1 − 1e-3`` no test failed: the review of the pull request of issue #110). The GOR is
    per volume of oil, of which such a fluid has a hundred-thousandth: at a million, 43 %
    of it is free gas at the intake. Up the tubing that gas and the gas of a fillage go on
    both sides of the limit."""
    limit = 1.0 - 1e-5
    alone = BlackOil(api=30.0, gas_sg=0.7, gor=1.0e6, water_cut=limit)
    carries = dataclasses.replace(alone, water_cut=math.nextafter(limit, 0.0))
    below = _with_gas_of_the_fillage(carries, INTAKE, TEMPERATURE, 0.5)
    assert below.gor > 3.0 * carries.gor
    for water_cut in (limit, 1.0 - 1e-7):
        own = BlackOil(api=30.0, gas_sg=0.7, gor=10.0 / (1.0 - water_cut), water_cut=water_cut)
        up = _with_gas_of_the_fillage(own, INTAKE, TEMPERATURE, 0.5)
        assert up.water_cut == limit
        assert up.gor == pytest.approx(below.gor, rel=1e-4)
    assert pump_fluid(alone, INTAKE, TEMPERATURE, gas_separation_efficiency=0.5) is alone
    admitted = pump_fluid(carries, INTAKE, TEMPERATURE, gas_separation_efficiency=0.5)
    assert admitted.gor == pytest.approx(0.509 * carries.gor, rel=1e-2)
    assert free_gas_fraction(alone, INTAKE, TEMPERATURE) == 0.0
    assert free_gas_fraction(carries, INTAKE, TEMPERATURE) == pytest.approx(0.427, abs=1e-3)


# --------------------------------------------------------------------------- #
# A tubing with next to no liquid in what flows
# --------------------------------------------------------------------------- #
#: What the discharge pressure says of a tubing that its traverse took as gas, after the
#: length: the largest velocity of the gas there, and the pressure.
AS_GAS: Final = (
    "no more than 0.1 % of the volume that flows there is liquid, and the traverse takes "
    "such a flow as gas that carries its liquid without slip, at any velocity of the gas "
    "(here {velocity} m/s at most). Over that length the pressure rises as in a column of "
    "gas, far less than in a tubing that holds liquid: the discharge pressure, {pressure} "
    "Pa, holds only if the gas does carry the liquid"
)


def kept_traverses(monkeypatch: pytest.MonkeyPatch) -> list[TraverseResult]:
    """Make the simulator keep every traverse of a tubing that it computes."""
    traverses: list[TraverseResult] = []
    real = simulator.pressure_traverse

    def kept(*args: Any, **kwargs: Any) -> TraverseResult:
        traverses.append(real(*args, **kwargs))
        return traverses[-1]

    monkeypatch.setattr(simulator, "pressure_traverse", kept)
    return traverses


def said_of_a_tubing_taken_as_gas(traverse: TraverseResult, pressure: float) -> str:
    """What is said of a tubing of 1,500 m of which ``traverse`` took a part as gas, with
    ``pressure`` at the pump, Pa."""
    gas = np.array([regime is FlowRegime.GAS for regime in traverse.regime])
    length = float(np.sum(np.diff(traverse.distance)[gas]))
    return (
        f"the tubing above the pump was computed as gas over {length:.4g} m of its 1500 m: "
        + AS_GAS.format(
            velocity=f"{float(np.max(traverse.vsg[gas])):.2g}", pressure=f"{pressure:.4g}"
        )
    )


def test_tubing_above_a_pump_that_fills_very_little_is_taken_as_gas_and_says_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Dead oil at 1.5 MPa under a wellhead at 1 MPa, with the gas of the fillage.

    Where no more than 0.1 % of the volume that flows is liquid, the traverse takes the
    flow as gas that carries its liquid (:func:`rodlift.flow.single_phase_gradient`). At
    a fillage of 0.0014 no part of this tubing is such, and the discharge pressure is
    11.9 MPa. At 0.0013 all of it is: 1.14 MPa, that of a column of gas, below the
    intake pressure. The run said nothing of it (the review of the pull request of
    issue #110). Between the two, at 0.00134, the upper 618 m are taken so.
    """
    traverses = kept_traverses(monkeypatch)

    def said_of(fillage: float) -> tuple[RodPumpResult, list[warnings.WarningMessage]]:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            result = run_with_warnings(fluid=DEAD_OIL, fillage=fillage, discharge_pressure=None)
        assert all(w.category is SimulationWarning and w.filename == __file__ for w in caught)
        return result, caught

    full, caught = said_of(1.0)
    assert not caught
    assert full.discharge_pressure == pytest.approx(14.92e6, abs=0.01e6)

    liquid, caught = said_of(0.0014)
    assert liquid.discharge_pressure == pytest.approx(11.94e6, abs=0.01e6)
    assert FlowRegime.GAS not in traverses[-1].regime
    assert not [w for w in caught if "computed as gas" in str(w.message)]

    partly, caught = said_of(0.00134)
    traverse = traverses[-1]
    gas = np.array([regime is FlowRegime.GAS for regime in traverse.regime])
    # The result runs from the pump up: the gas is the upper part of the tubing.
    assert not gas[0]
    assert gas[-1]
    assert np.all(np.diff(gas.astype(int)) >= 0)
    length = float(np.sum(np.diff(traverse.distance)[gas]))
    assert length == pytest.approx(618.0, abs=5.0)
    assert partly.discharge_pressure == traverse.end_pressure
    assert partly.discharge_pressure == pytest.approx(7.02e6, rel=5e-3)
    assert [str(w.message) for w in caught] == [
        said_of_a_tubing_taken_as_gas(traverse, partly.discharge_pressure)
    ]
    # The gas is fastest where the flow is taken so, at the top of the tubing: the
    # velocity of the message is the highest of the whole tubing, too.
    assert float(np.max(traverse.vsg[gas])) > float(np.max(traverse.vsg[~gas]))

    light, caught = said_of(0.0013)
    assert all(regime is FlowRegime.GAS for regime in traverses[-1].regime)
    assert light.discharge_pressure == pytest.approx(1.136e6, rel=1e-3)
    assert [str(w.message) for w in caught] == [
        "the tubing above the pump was computed as gas over 1500 m of its 1500 m: "
        + AS_GAS.format(velocity="0.27", pressure="1.136e+06"),
        "pump intake pressure (1.5e+06 Pa) is not below the discharge pressure (1.136e+06 "
        "Pa): the well would flow without the pump",
    ]


def test_discharge_pressure_says_where_its_traverse_took_the_tubing_as_gas() -> None:
    """The warning is of the function that computes the pressure, at any fillage.

    The gas of a small fillage brings a tubing to that rule. So does the gas of the fluid
    itself, above a pump that fills: it was computed so with nothing said of it (issue
    #510).
    """
    at = {key: value for key, value in UP_THE_TUBING.items() if key != "liquid_rate"}
    apparent = PUMP.area * MOTION.stroke_length * MOTION.strokes_per_minute / 60.0
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        pressure = discharge_pressure(
            RODS, ANCHORED, DEAD_OIL, liquid_rate=0.0013 * apparent, intake_pressure=INTAKE,
            fillage=0.0013, **at,
        )  # fmt: skip
    assert pressure == pytest.approx(1.136e6, rel=1e-3)
    assert [(w.category, str(w.message), w.filename) for w in caught] == [
        (
            SimulationWarning,
            "the tubing above the pump was computed as gas over 1500 m of its 1500 m: "
            + AS_GAS.format(velocity="0.27", pressure="1.136e+06"),
            __file__,
        )
    ]
    # A gas with a trace of oil, and a pump that fills: the same column of gas, which is
    # below the intake pressure of these tests, and the same warning. So it is with that
    # fluid at a fillage.
    wet_gas = BlackOil(api=30.0, gas_sg=0.7, gor=50_000.0, water_cut=0.0)
    column_of_gas = (
        SimulationWarning,
        "the tubing above the pump was computed as gas over 1500 m of its 1500 m: "
        + AS_GAS.format(velocity="0.23", pressure="1.125e+06"),
        __file__,
    )
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        pressure = discharge_pressure(RODS, ANCHORED, wet_gas, liquid_rate=0.01 / 86_400, **at)
    assert pressure == pytest.approx(1.1248e6, rel=1e-4)
    assert at["wellhead_pressure"] < pressure < INTAKE
    assert [(w.category, str(w.message), w.filename) for w in caught] == [column_of_gas]
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        partly = discharge_pressure(
            RODS, ANCHORED, wet_gas, liquid_rate=0.01 / 86_400, intake_pressure=INTAKE,
            fillage=0.999, **at,
        )  # fmt: skip
    assert partly == pytest.approx(pressure, rel=1e-5)
    assert [(w.category, str(w.message), w.filename) for w in caught] == [column_of_gas]
    # The tubing of the fluids of these tests holds liquid, and nothing is said of it.
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        for fluid in (DEAD_OIL, SOME_GAS, WATER):
            discharge_pressure(RODS, ANCHORED, fluid, **UP_THE_TUBING)
            discharge_pressure(
                RODS, ANCHORED, fluid, intake_pressure=INTAKE, fillage=0.5, **UP_THE_TUBING
            )


@pytest.mark.parametrize(
    ("gor", "megapascals", "per_day", "as_gas"),
    [
        (2000.0, 8.122, 0.261, 0.0),
        (2800.0, 8.104, 0.185, 0.0),
        (3000.0, 4.473, 0.229, 560.0),
        (3500.0, 0.351, 0.236, 1500.0),
        (5000.0, 0.347, 0.166, 1500.0),
    ],
)
def test_tubing_above_a_pump_that_fills_is_taken_as_gas_where_its_fluid_is_nearly_all_gas(
    monkeypatch: pytest.MonkeyPatch, gor: float, megapascals: float, per_day: float, as_gas: float
) -> None:
    """The runs of issue #510: 1,500 m, 2 MPa at the intake and 0.3 MPa at the wellhead.

    The pump fills, and takes in all the gas of its fluid. Between 2,800 and 3,000 m³/m³
    the tubing comes to the rule of the traverse for gas with traces of liquid, first at
    the wellhead, and the pressure above the plunger falls by 3.6 MPa; from 3,500 on the
    whole tubing is computed so, and the well would flow. Each run ends as ``ok``. In
    1.1.0 the first three said nothing, and the last two only that the well would flow.
    The pressures and the rates are those of the issue, which the warning does not change.
    """
    rods = RodString(
        (RodSection(length=1500.0, diameter=0.875 * IN),), polished_rod_diameter=1.25 * IN
    )
    pump = Pump(plunger_diameter=1.75 * IN, dead_space=0.3)
    oil = BlackOil(api=35.0, gas_sg=0.7, gor=gor, water_cut=0.0)
    traverses = kept_traverses(monkeypatch)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = simulate(
            rods, ANCHORED, pump, MOTION, oil, intake_pressure=2.0e6, wellhead_pressure=0.3e6,
            pump_temperature=330.0, surface_temperature=300.0, damping_viscosity=0.001,
        )  # fmt: skip
    assert result.status == "ok"
    assert result.discharge_pressure == pytest.approx(megapascals * 1e6, rel=2e-3)
    assert result.liquid_rate * 86_400 == pytest.approx(per_day, rel=5e-3)
    assert all(w.category is SimulationWarning and w.filename == __file__ for w in caught)
    traverse = traverses[-1]
    assert result.discharge_pressure == traverse.end_pressure
    gas = np.array([regime is FlowRegime.GAS for regime in traverse.regime])
    assert float(np.sum(np.diff(traverse.distance)[gas])) == pytest.approx(as_gas, abs=5.0)
    if not as_gas:
        assert not caught
        return
    # The result runs from the pump up: the gas is the upper part of the tubing.
    assert gas[-1]
    assert np.all(np.diff(gas.astype(int)) >= 0)
    said = [said_of_a_tubing_taken_as_gas(traverse, result.discharge_pressure)]
    assert "(here 1.3 m/s at most)" in said[0]
    if gas.all():
        said.append(
            "pump intake pressure (2e+06 Pa) is not below the discharge pressure "
            f"({result.discharge_pressure:.4g} Pa): the well would flow without the pump"
        )
    assert [str(w.message) for w in caught] == said


@pytest.mark.parametrize(
    ("wellhead", "water_cut", "for_each_atmosphere"),
    [
        (0.15e6, 0.0, 973.0),
        (0.3e6, 0.0, 978.0),
        (1.0e6, 0.0, 1004.0),
        (3.0e6, 0.0, 1092.0),
        (0.15e6, 0.5, 971.0),
        (0.3e6, 0.5, 975.0),
        (1.0e6, 0.5, 998.0),
        (3.0e6, 0.5, 1071.0),
    ],
)
def test_pump_that_fills_comes_to_that_rule_at_a_thousand_volumes_of_gas_for_each_atmosphere(
    wellhead: float, water_cut: float, for_each_atmosphere: float
) -> None:
    """Where the rule is first met: at the wellhead, by the gas-liquid ratio of the fluid.

    No more than 0.1 % of liquid is a thousand volumes of gas to one of liquid, and at
    the wellhead, where the gas has expanded most, it has about its standard volume
    divided by the pressure in atmospheres. So the tubing above a pump that fills is
    first taken as gas at a gas-liquid ratio of about a thousand times the wellhead
    pressure in atmospheres: 971 to 1,092 times in these wells, found by bisection,
    which is 2,900 m³/m³ under 0.3 MPa and 9,900 m³/m³ under 1 MPa for the oil without
    water.
    """
    at: dict[str, Any] = {
        "wellhead_pressure": wellhead,
        "pump_temperature": 330.0,
        "surface_temperature": 300.0,
    }
    atmospheres = wellhead / units.P_STANDARD

    def told(gas_liquid_ratio: float) -> bool:
        oil = BlackOil(
            api=35.0, gas_sg=0.7, gor=gas_liquid_ratio / (1.0 - water_cut), water_cut=water_cut
        )
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            discharge_pressure(RODS, ANCHORED, oil, liquid_rate=0.002 / 86_400, **at)
        return any("computed as gas" in str(w.message) for w in caught)

    assert not told(0.995 * for_each_atmosphere * atmospheres)
    assert told(1.005 * for_each_atmosphere * atmospheres)
    assert 950.0 < for_each_atmosphere < 1100.0


@settings(max_examples=40, deadline=None)
@given(
    gor=st.one_of(st.floats(0.0, 500.0), st.floats(500.0, 60_000.0)),
    water_cut=st.floats(0.0, 0.95),
    per_day=st.floats(0.005, 30.0),
    wellhead=st.floats(0.15e6, 3.0e6),
    fillage=st.one_of(st.just(1.0), st.floats(5e-4, 1.0)),
)
@example(gor=50_000.0, water_cut=0.0, per_day=0.01, wellhead=1.0e6, fillage=1.0)
@example(gor=10_100.0, water_cut=0.0, per_day=0.01, wellhead=1.0e6, fillage=1.0)
@example(gor=0.0, water_cut=0.4, per_day=0.03, wellhead=1.0e6, fillage=0.00134)
@example(gor=0.0, water_cut=0.4, per_day=20.0, wellhead=1.0e6, fillage=1.0)
def test_discharge_pressure_says_of_any_tubing_which_part_of_it_was_taken_as_gas(
    gor: float, water_cut: float, per_day: float, wellhead: float, fillage: float
) -> None:
    """Whatever brings the gas, that of a fillage or that of the fluid of a pump that fills.

    The warning is there if, and only if, some part of the tubing was computed as gas,
    which is where no more than 0.1 % of the volume that flows is liquid. It gives the
    length of that part, the largest velocity of the gas in it and the pressure that the
    function returns.
    """
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=gor, water_cut=water_cut)
    pressure, refused = math.nan, ""
    with pytest.MonkeyPatch.context() as patch:
        traverses = kept_traverses(patch)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                pressure = discharge_pressure(
                    RODS, ANCHORED, fluid, liquid_rate=per_day / 86_400,
                    wellhead_pressure=wellhead, pump_temperature=TEMPERATURE,
                    surface_temperature=300.0, intake_pressure=INTAKE, fillage=fillage,
                )  # fmt: skip
            except InvalidInputError as error:
                refused = str(error)
    (traverse,) = traverses
    if refused:
        # Too much gas for this wellhead pressure: the traverse stops, at a flow that is
        # critical there, and there is no pressure to say anything of.
        assert not traverse.complete
        assert refused.startswith("the tubing traverse from the wellhead stopped before the pump")
        assert SimulationWarning not in [w.category for w in caught]
        return
    assert pressure == traverse.end_pressure
    gas = np.array([regime is FlowRegime.GAS for regime in traverse.regime])
    liquid = traverse.vsl / (traverse.vsl + traverse.vsg)
    assert np.all(liquid[gas] <= 0.001)
    assert np.all(liquid[~gas] > 0.001)
    said = [str(w.message) for w in caught if w.category is SimulationWarning]
    assert all(w.filename == __file__ for w in caught if w.category is SimulationWarning)
    if gas.any():
        assert said == [said_of_a_tubing_taken_as_gas(traverse, pressure)]
    else:
        assert said == []


# --------------------------------------------------------------------------- #
# A fillage that is not one
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("fillage", [0.0, -0.1, 1.0000001, 2.0, math.nan, math.inf, -math.inf])
def test_fillage_outside_its_range_is_refused(fillage: float) -> None:
    said = f"fillage must be above 0 and at most 1, got {fillage!r}"
    with pytest.raises(InvalidInputError) as refused:
        run(fillage=fillage)
    assert str(refused.value) == said
    with pytest.raises(InvalidInputError) as refused:
        discharge_pressure(
            RODS, ANCHORED, DEAD_OIL, intake_pressure=INTAKE, fillage=fillage, **UP_THE_TUBING
        )
    assert str(refused.value) == said


@pytest.mark.parametrize("fillage", [5e-324, 1e-300, 1e-31, math.nextafter(1e-30, 0.0)])
@pytest.mark.parametrize("name", ["dead oil", "some gas", "water"])
def test_fillage_too_small_for_the_arithmetic_is_refused_by_its_name(
    name: str, fillage: float
) -> None:
    """The gas of the fillage is ``(1 − fillage)/fillage`` volumes for each volume of
    the fluid, which a float does not hold for the smallest fillages. They were refused
    by the name of a quantity that the caller did not give, ``gor`` or ``liquid_rate``,
    or by the fluid model (the review of the pull request of issue #110)."""
    fluid = EVERY_FLUID[name]
    said = (
        f"fillage = {fillage!r} is beyond the numbers that the calculation holds, from 1e-30 "
        "to 1e+30: check its value and its unit"
    )
    with pytest.raises(InvalidInputError) as refused:
        run(fluid=fluid, fillage=fillage)
    assert str(refused.value) == said
    with pytest.raises(InvalidInputError) as refused:
        run(fluid=fluid, fillage=fillage, discharge_pressure=None)
    assert str(refused.value) == said
    with pytest.raises(InvalidInputError) as refused:
        discharge_pressure(
            RODS, ANCHORED, fluid, intake_pressure=INTAKE, fillage=fillage, **UP_THE_TUBING
        )
    assert str(refused.value) == said


@pytest.mark.parametrize("name", ["dead oil", "some gas", "water"])
def test_smallest_fillage_is_a_run_with_numbers(name: str) -> None:
    """A fillage of 1e-30 is the smallest that is taken: the run has its numbers."""
    fluid = EVERY_FLUID[name]
    for discharge in (DISCHARGE, None):
        result = run(fluid=fluid, fillage=1e-30, discharge_pressure=discharge)
        assert result.fillage == 1e-30
        assert 0.0 < result.liquid_fraction <= 1e-30
        assert result.status in ("ok", "not_pumping")
        assert 0.0 <= result.liquid_rate < 1e-30
        assert math.isfinite(result.discharge_pressure)
        assert np.all(np.isfinite(result.surface_load))
        assert np.all(np.isfinite(result.pump_load))


@pytest.mark.parametrize(
    ("intake", "said"),
    [
        (math.nan, "intake_pressure must be finite, got nan"),
        (math.inf, "intake_pressure must be finite, got inf"),
        (-math.inf, "intake_pressure must be finite, got -inf"),
        (0.0, "intake_pressure must be positive, got 0.0"),
        (-1.0e5, "intake_pressure must be positive, got -100000.0"),
        (
            1e-31,
            "intake_pressure = 1e-31 is beyond the numbers that the calculation holds, from "
            "1e-30 to 1e+30: check its value and its unit",
        ),
        (
            1e31,
            "intake_pressure = 1e+31 is beyond the numbers that the calculation holds, from "
            "1e-30 to 1e+30: check its value and its unit",
        ),
    ],
)
def test_intake_pressure_of_the_gas_of_the_fillage_is_refused_by_its_name(
    intake: float, said: str
) -> None:
    """The gas of a fillage in the tubing is computed at the intake pressure. A value
    that is not a pressure was refused by the name ``gor``, or as a ``pressure`` (the
    review of the pull request of issue #110): it is refused as the simulation refuses
    it, before any fluid property."""
    with pytest.raises(InvalidInputError) as refused:
        discharge_pressure(
            RODS, ANCHORED, DEAD_OIL, intake_pressure=intake, fillage=0.5, **UP_THE_TUBING
        )
    assert str(refused.value) == said
    with pytest.raises(InvalidInputError) as refused:
        run(intake_pressure=intake, fillage=0.5, discharge_pressure=None)
    assert str(refused.value) == said
    # A pump that fills and separates no gas sends up the fluid of the well: the intake
    # pressure is not used then, and is not looked at.
    assert discharge_pressure(
        RODS, ANCHORED, DEAD_OIL, intake_pressure=intake, **UP_THE_TUBING
    ) == discharge_pressure(RODS, ANCHORED, DEAD_OIL, **UP_THE_TUBING)


def test_gas_of_the_fillage_at_an_intake_pressure_without_a_fluid_model_says_so() -> None:
    """At 1,000 MPa the gas has no volume factor: the gas of the fillage has no amount,
    which was refused as a ``gor`` that is not finite."""
    with (
        pytest.warns(ConvergenceWarning, match="z-factor did not converge") as caught,
        pytest.raises(CorrelationDomainError) as refused,
    ):
        discharge_pressure(
            RODS, ANCHORED, DEAD_OIL, intake_pressure=1.0e9, fillage=0.5, **UP_THE_TUBING
        )
    assert str(refused.value) == (
        "the fluid model has no value at the pump intake (1e+09 Pa, 340 K): the gas that "
        "fills the rest of the pump there, which goes up the tubing, is nan standard "
        "volumes for each volume of stock-tank liquid. The warnings of the fluid model say "
        "where it failed"
    )
    assert {w.filename for w in caught} == {__file__}


@pytest.mark.parametrize("fillage", ["half", None, True, [0.5], np.array([0.5, 0.6])])
def test_fillage_that_is_not_a_number_is_refused(fillage: Any) -> None:
    said = f"fillage must be one number, got {fillage!r}"
    with pytest.raises(InvalidInputError) as refused:
        run(fillage=fillage)
    assert str(refused.value) == said
    with pytest.raises(InvalidInputError) as refused:
        discharge_pressure(
            RODS, ANCHORED, DEAD_OIL, intake_pressure=INTAKE, fillage=fillage, **UP_THE_TUBING
        )
    assert str(refused.value) == said


@pytest.mark.parametrize("fillage", [1, np.float64(0.5), np.array(0.5)])
def test_fillage_is_any_one_number(fillage: Any) -> None:
    result = run(fillage=fillage, cycles=2, points_per_cycle=200)
    assert type(result.fillage) is float
    assert result.fillage == float(fillage)


def test_gas_of_the_fillage_in_the_tubing_needs_the_intake_pressure() -> None:
    with pytest.raises(InvalidInputError) as refused:
        discharge_pressure(RODS, ANCHORED, DEAD_OIL, fillage=0.5, **UP_THE_TUBING)
    assert str(refused.value) == "intake_pressure is needed when fillage is below 1"


# --------------------------------------------------------------------------- #
# Any pump, fluid and fillage
# --------------------------------------------------------------------------- #
@settings(max_examples=100, deadline=None)
@given(
    api=st.floats(15.0, 45.0),
    gas_sg=st.floats(0.6, 1.2),
    gor=st.floats(1.0, 300.0),
    water_cut=st.one_of(st.just(0.0), st.floats(0.0, 0.99)),
    temperature=st.floats(300.0, 400.0),
    fillage=st.floats(0.01, 0.99),
)
def test_chamber_of_any_fluid_does_not_jump_where_its_first_gas_is_free(
    api: float, gas_sg: float, gor: float, water_cut: float, temperature: float, fillage: float
) -> None:
    """The chamber and the gas that goes up the tubing, for any fluid and fillage (#523).

    Two millionths of the pressure apart they differ by what the pressure does, less than
    a part in 10,000, where they differed by 0.3 to 25 % in the fluids above with another
    gas of the fillage on the two sides. A fluid whose gas has the gravity of Katz's gas
    within 0.001 where its first gas is free is left out: the gravity of its free gas
    goes from the lightest to that of all the gas within less than the step of this test.
    """
    fluid = BlackOil(api=api, gas_sg=gas_sg, gor=gor, water_cut=water_cut)
    assume(has_free_gas(fluid, 1.0e5, temperature))
    first = first_free_gas(fluid, temperature)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        held = float(fluid.properties(first, temperature).rs)
    assume(abs(float(dissolved_gas_sg_katz(api, held)) - gas_sg) > 1e-3)
    (below, above), (gor_below, gor_above) = across_the_first_free_gas(
        fluid, first, fillage, temperature
    )
    assert np.all(np.isfinite(below))
    np.testing.assert_allclose(above, below, rtol=1e-4)
    assert gor_above == pytest.approx(gor_below, rel=1e-4)
    # Above the first free gas the gas of the fillage is one gas at every pressure.
    gravity = gas_of_the_fillage(fluid, first * (1.0 + 1e-6), temperature)
    assert gravity in (fluid._lightest_gas_sg, gas_sg)
    for part in (1.5, 4.0):
        assert gas_of_the_fillage(fluid, first * part, temperature) == gravity


@settings(max_examples=40, deadline=None)
@given(
    gor=st.one_of(st.just(0.0), st.floats(5.0, 200.0)),
    water_cut=st.floats(0.0, 1.0),
    intake=st.floats(2.0e5, 6.0e6),
    discharge=st.floats(7.0e6, 2.0e7),
    dead_space=st.floats(0.1, 3.0),
    separation=st.floats(0.0, 0.9),
    fillage=st.floats(0.02, 1.0),
    anchored=st.booleans(),
)
def test_liquid_is_the_fillage_of_what_is_taken_in_for_any_fluid_and_pump(
    gor: float,
    water_cut: float,
    intake: float,
    discharge: float,
    dead_space: float,
    separation: float,
    fillage: float,
    anchored: bool,
) -> None:
    """In the well of the tests, whatever the fluid, the pump and its fillage.

    The stock-tank liquid of a unit volume taken in is in proportion to the fillage. The
    liquid rate itself is not: the stroke over which the pump takes in fluid changes with
    the fillage, by the gas left between the valves and by the load on the rods, and in
    one random well of 60 the rate rose as the fillage fell (issue #110).
    """
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=gor, water_cut=water_cut)
    pump = Pump(
        plunger_diameter=1.75 * IN, dead_space=dead_space, gas_separation_efficiency=separation
    )
    at = {
        "fluid": fluid, "pump": pump, "tubing": ANCHORED if anchored else FREE,
        "intake_pressure": intake, "discharge_pressure": discharge, "points_per_cycle": 200,
        "cycles": 4,
    }  # fmt: skip
    result = run(fillage=fillage, **at)
    assume(result.status != "pump_tagging")
    assert result.status in ("ok", "not_pumping")
    assert result.fillage == fillage
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        admitted = pump_fluid(fluid, intake, TEMPERATURE, gas_separation_efficiency=separation)
        free = free_gas_fraction(admitted, intake, TEMPERATURE)
    assert result.liquid_fraction == pytest.approx(fillage * (1.0 - free), rel=1e-9)
    assert 0.0 <= result.effective_pump_stroke <= result.pump_stroke * (1.0 + 1e-12)
    assert (result.effective_pump_stroke > 0.0) == (result.status == "ok")
    assert (result.liquid_rate > 0.0) == (result.status == "ok")
    # The liquid of the fluid admitted in its share of the volume taken in.
    taken_in = result.effective_pump_stroke * pump.area / MOTION.period
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        of_the_fluid = surface_liquid_rate(admitted, intake, TEMPERATURE, taken_in)
    assert result.liquid_rate == pytest.approx(fillage * of_the_fluid, rel=1e-9, abs=1e-18)
    # The chamber pressure stays between the intake and the discharge pressure.
    assert float(np.ptp(result.pump_load)) <= (discharge - intake) * pump.area * (1.0 + 1e-9)
    assert np.all(np.isfinite(result.surface_load))
