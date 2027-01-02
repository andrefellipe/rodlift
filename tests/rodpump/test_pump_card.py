"""Reading a pump card: :func:`rodlift.rodpump.read_pump_card` (issue #111).

The published numbers are those of two books.

Gibbs (2012), Example 4.5 (pp. 167-170): a well of 4,900 ft with a pump of 1.50 in, a gas
of gravity 0.9 and a surface tubing pressure of 90 psi (p. 167). Its pump card, Fig. 4.8
(p. 168), has a fluid load of 1,986 lb, a gross stroke of 94.1 in and a net stroke of
56.9 in, with the "tubing anchored at pump". The pump outlet pressure is "2050 psi
[90 + 0.4 (4900) = 2050]", and Eq. 4.18a gives ``p_i = 2050 − 1986/1.767 = 926 psi`` (p.
169). The book notes "that the compressibility factors at p_a and p_i are 0.685 and 0.795,
respectively", at 140 °F, and Eq. 4.19 gives ``S_gas = −34447/−1453 = 23.7 in.``, Eq. 4.20
``S_l = 56.9 − 23.7 = 33.2 in.`` (p. 170). These pressures are gauge pressures: on the
same page the book writes its Eq. 4.3 with ``(2050 + 14.65)/14.65``, and Eq. 4.19 with the
2,050 and the 926 psi as they are.

Takacs (2015), the sample case of §6.4.2.3.1 (pp. 481-484): a plunger of 2 in with a
stroke of 144 in, half filled with liquid, a gas of gravity 0.6 at 150 °F and a discharge
pressure of 1,600 psi (p. 481). The largest fluid load, with no pressure in the barrel, is
5,027 lb, and the fluid load at 400 psi is 3,770 lb (p. 482); the cards of Fig. 6.34
(p. 483) have 4,398 lb at 200 psi and 4,869 lb at 50 psi, and the text 4,995 lb at 10 psi
(p. 484). At 400 psi the travelling valve opens "at a plunger stroke length of 87.5 in",
and the plunger "reaches the liquid at a stroke length of 72 in" (p. 482).

Gibbs, S.G. (2012). *Rod Pumping: Modern Methods of Design, Diagnosis and Surveillance*.
ISBN 978-0-9849661-0-3.

Takacs, G. (2015). *Sucker-Rod Pumping Handbook: Production Engineering Fundamentals
and Long-Stroke Rod Pumping*. Gulf Professional Publishing, Waltham, MA.
"""

from __future__ import annotations

import dataclasses
import functools
import itertools
import math
import re
import warnings
from typing import Any, Final

import numpy as np
import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st
from test_pump_chamber import (
    ANCHORED,
    DISCHARGE,
    FREE,
    MOTION,
    PUMP,
    RODS,
    SOME_GAS,
    TEMPERATURE,
    run,
)

from rodlift import units
from rodlift.exceptions import (
    ConvergenceWarning,
    CorrelationRangeWarning,
    InvalidInputError,
    RodliftWarning,
    SimulationWarning,
    UnitsWarning,
)
from rodlift.pvt import BlackOil
from rodlift.pvt.gas import z_factor
from rodlift.rodpump import (
    DiagnosticResult,
    Pump,
    PumpCardReading,
    RodPumpResult,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
    default_points_per_cycle,
    diagnose,
    free_gas_fraction,
    read_pump_card,
    simulate,
)
from rodlift.rodpump.card import (
    _ROUNDING,
    _from_the_bottom,
    _gas_and_liquid,
    _load_lines,
)

IN, PSI, LBF = units.INCH, units.PSI, units.LBF
P_ATM: Final = units.P_STANDARD

WATER = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=1.0)


def kelvin(fahrenheit: float) -> float:
    return float(units.to_si(fahrenheit, "degF", kind="temperature"))


def same(a: PumpCardReading, b: PumpCardReading) -> bool:
    """Whether two readings are the same to the last bit (a value that is missing in both too)."""
    return all(
        x == y or (isinstance(x, float) and math.isnan(x) and math.isnan(y))
        for x, y in zip(dataclasses.astuple(a), dataclasses.astuple(b), strict=True)
    )


def ideal_card(
    gross: float, net: float, upper: float, lower: float, *, points: int = 200
) -> tuple[np.ndarray, np.ndarray]:
    """A card of straight lines, from the bottom of the stroke with the load on the rods.

    The load is ``upper`` all the way up. On the way down it falls on a straight line,
    and reaches ``lower`` at the height ``net``; it stays there down to the bottom, which
    is the last point.
    """
    position = np.concatenate(
        [
            np.linspace(0.0, gross, points),
            np.linspace(gross, net, points)[1:],
            np.linspace(net, 0.0, points)[1:],
        ]
    )
    load = np.concatenate(
        [
            np.full(points, upper),
            np.linspace(upper, lower, points)[1:],
            np.full(points - 1, lower),
        ]
    )
    return position, load


def quiet(position: Any, load: Any, **kw: Any) -> PumpCardReading:
    """A reading that says nothing: a warning would be an error."""
    return read_pump_card(position, load, **kw)


def area_part(position: np.ndarray, load: np.ndarray) -> float:
    """The work of a card over its cycle, as a part of the rectangle of its ranges."""
    work = float(np.sum(0.5 * (load + np.roll(load, -1)) * (np.roll(position, -1) - position)))
    return work / (float(np.ptp(position)) * float(np.ptp(load)))


# --------------------------------------------------------------------------- #
# Gibbs (2012), Example 4.5
# --------------------------------------------------------------------------- #
GIBBS: Final = {
    "gross": 94.1,  # in (Fig. 4.8)
    "net": 56.9,  # in
    "fluid_load": 1986.0,  # lb
    "plunger": 1.50,  # in (p. 167)
    "discharge": 2050.0,  # psi, a gauge pressure (p. 169)
    "intake": 926.0,  # psi, a gauge pressure (p. 169)
    "atmosphere": 14.65,  # psi, which Eq. 4.3 adds to the 2,050 psi (p. 170)
    "z_intake": 0.795,  # at 926 psi (p. 170)
    "z_discharge": 0.685,  # at 2,050 psi
    "gas_sg": 0.9,  # (p. 167)
    "temperature": 140.0,  # °F (p. 170)
    "gas_stroke": 23.7,  # in (p. 170)
    "liquid_stroke": 33.2,  # in
}


def test_equations_of_gibbs_give_the_numbers_of_his_example() -> None:
    """Eqs. 4.18a, 4.19 and 4.20 with the numbers of the book, in its units.

    The book writes Eq. 4.19 with its gauge pressures, 2,050 and 926 psi, and so does
    this test: it is the arithmetic of the page.
    """
    area = math.pi * GIBBS["plunger"] ** 2 / 4.0
    assert round(area, 3) == 1.767  # the area that the book divides by
    assert round(90.0 + 0.4 * 4900.0) == GIBBS["discharge"]
    intake = GIBBS["discharge"] - GIBBS["fluid_load"] / area  # Eq. 4.18a
    assert round(intake) == GIBBS["intake"]
    # The two numbers of the fraction that the book writes for Eq. 4.19.
    lost = GIBBS["gross"] - GIBBS["net"]
    assert round(-GIBBS["intake"] * lost) == -34447
    ratio = GIBBS["z_intake"] * GIBBS["discharge"] / GIBBS["z_discharge"]
    assert round(GIBBS["intake"] - ratio) == -1453
    # The same equation as the module writes it, with the ratio of the densities of the gas.
    density_ratio = (GIBBS["intake"] / GIBBS["z_intake"]) / (
        GIBBS["discharge"] / GIBBS["z_discharge"]
    )
    gas, liquid = _gas_and_liquid(GIBBS["gross"], GIBBS["net"], 0.0, density_ratio)
    assert gas == pytest.approx(-GIBBS["intake"] * lost / (GIBBS["intake"] - ratio), rel=1e-12)
    assert round(gas, 1) == GIBBS["gas_stroke"]
    assert round(liquid, 1) == GIBBS["liquid_stroke"]  # Eq. 4.20


def test_card_of_gibbs_example_is_read() -> None:
    """A card with the strokes and the fluid load of Fig. 4.8, read with the gas of the well.

    The function takes absolute pressures, and the 2,050 psi of the book are a gauge
    pressure: the card is read under 2,050 + 14.65 psi, and the intake pressure that it
    gives is the 926 psi of the book above those 14.65 psi. The gas stroke is then 22.55
    in and the liquid stroke 34.35 in, where the book has 23.7 and 33.2 in: the book
    writes Eq. 4.19 with its gauge pressures, and the deviation factors that it read for
    its gas, 0.795 and 0.685, are 0.788 and 0.652 by the correlations of rodlift. The
    valve is read where the load reaches the lower line itself, as the book reads it, and
    so with the discharge pressure in the gas law.
    """
    temperature = kelvin(GIBBS["temperature"])
    atmosphere = GIBBS["atmosphere"] * PSI
    discharge = GIBBS["discharge"] * PSI + atmosphere
    position, load = ideal_card(
        GIBBS["gross"] * IN, GIBBS["net"] * IN, GIBBS["fluid_load"] * LBF, 0.0
    )
    reading = quiet(
        position, load, plunger_diameter=GIBBS["plunger"] * IN, discharge_pressure=discharge,
        gas_sg=GIBBS["gas_sg"], pump_temperature=temperature, opening_load_fraction=0.0,
    )  # fmt: skip
    assert reading.gross_stroke / IN == pytest.approx(GIBBS["gross"], rel=1e-12)
    assert reading.net_stroke / IN == pytest.approx(GIBBS["net"], rel=1e-12)
    assert reading.fluid_load / LBF == pytest.approx(GIBBS["fluid_load"], rel=1e-12)
    assert (reading.intake_pressure - atmosphere) / PSI == pytest.approx(GIBBS["intake"], abs=0.5)
    assert reading.fillage == pytest.approx(GIBBS["net"] / GIBBS["gross"], rel=1e-12)  # Eq. 4.4
    assert reading.plunger_travel == reading.gross_stroke
    assert reading.tubing_stretch == 0.0  # "tubing anchored at pump"
    z_intake = float(z_factor(reading.intake_pressure, temperature, GIBBS["gas_sg"]))
    z_discharge = float(z_factor(discharge, temperature, GIBBS["gas_sg"]))
    assert z_intake == pytest.approx(0.7877, abs=5e-5)
    assert z_discharge == pytest.approx(0.6525, abs=5e-5)
    assert reading.gas_stroke / IN == pytest.approx(22.55, abs=0.005)
    assert reading.liquid_stroke / IN == pytest.approx(34.35, abs=0.005)
    assert reading.condition == "gas_interference"
    assert not reading.unaccounted_friction


# --------------------------------------------------------------------------- #
# Takacs (2015), the sample case of incomplete pump fillage
# --------------------------------------------------------------------------- #
SAMPLE_PLUNGER: Final = 2.0  # in (p. 481)
SAMPLE_DISCHARGE: Final = 1600.0  # psi
SAMPLE_GAS: Final = 0.6
SAMPLE_STROKE: Final = 144.0  # in
SAMPLE_KELVIN: Final = kelvin(150.0)  # the pumping temperature, 150 °F
SAMPLE_LIQUID: Final = 72.0  # in: the pump is half full
#: The fluid load of each intake pressure, lb and psi (pp. 482-484 and Fig. 6.34).
SAMPLE_LOADS: Final = {400.0: 3770.0, 200.0: 4398.0, 50.0: 4869.0, 10.0: 4995.0}
SAMPLE_LARGEST: Final = 5027.0  # Fo max, lb (p. 482)


def sample_card(intake: float, *, points: int = 600) -> tuple[np.ndarray, np.ndarray]:
    """The synthetic card of the sample case for an intake pressure in psi, in SI units.

    As the handbook makes its Fig. 6.34: the load of Eq. 6.45, ``F_o = A_p (p_d − p_b)``,
    while the gas above the liquid is compressed by Eq. 6.44, ``p_b = PIP (V1/V2)(Z2/Z1)``,
    and none once the travelling valve is open. The loads are effective ones, and the
    deviation factors those of rodlift; the pressures are taken as absolute.
    """
    area = math.pi * (SAMPLE_PLUNGER * IN) ** 2 / 4.0
    stroke, liquid = SAMPLE_STROKE * IN, SAMPLE_LIQUID * IN
    pressure = np.geomspace(intake, SAMPLE_DISCHARGE, points) * PSI
    z = z_factor(pressure, SAMPLE_KELVIN, SAMPLE_GAS)
    height = liquid + (stroke - liquid) * (pressure[0] / pressure) * (z / z[0])
    position = np.concatenate(
        [np.linspace(0.0, stroke, points), height[1:], np.linspace(height[-1], 0.0, points)[1:]]
    )
    load = np.concatenate(
        [
            np.full(points, area * (pressure[-1] - pressure[0])),
            area * (pressure[-1] - pressure[1:]),
            np.zeros(points - 1),
        ]
    )
    return position, load


def read_sample(intake: float, **kw: Any) -> PumpCardReading:
    position, load = sample_card(intake)
    return quiet(
        position, load, plunger_diameter=SAMPLE_PLUNGER * IN,
        discharge_pressure=SAMPLE_DISCHARGE * PSI, rod_diameter=0.0, gas_sg=SAMPLE_GAS,
        pump_temperature=SAMPLE_KELVIN, **kw,
    )  # fmt: skip


@pytest.mark.parametrize(("intake", "fluid_load"), SAMPLE_LOADS.items())
def test_fluid_load_and_liquid_stroke_of_the_sample_case(intake: float, fluid_load: float) -> None:
    """The fluid load that the handbook prints for each card, and the liquid at 72 in.

    The handbook reads the liquid from where it put it; the function finds it from the
    card, through the gas law: "the actual liquid fillage of the pump is not at point D
    where the traveling valve opens but always at a lower position" (p. 484).
    """
    reading = read_sample(intake)
    assert reading.fluid_load / LBF == pytest.approx(fluid_load, abs=0.5)
    assert reading.fluid_load / reading.fluid_load_ratio / LBF == pytest.approx(
        SAMPLE_LARGEST, abs=0.5
    )
    assert reading.intake_pressure / PSI == pytest.approx(intake, rel=1e-9)
    assert reading.gross_stroke / IN == pytest.approx(SAMPLE_STROKE, rel=1e-12)
    assert reading.liquid_stroke / IN == pytest.approx(SAMPLE_LIQUID, abs=0.01)
    assert reading.liquid_stroke / reading.gross_stroke == pytest.approx(0.5, abs=1e-4)
    assert reading.downstroke_load == 0.0
    assert not reading.unaccounted_friction


def test_valve_of_the_sample_case_opens_above_the_liquid() -> None:
    """Where the valve opens at 400 psi, and how near the liquid at 10 psi.

    The handbook has the opening at 400 psi "at a plunger stroke length of 87.5 in" (p.
    482). With the deviation factors of rodlift it is at 88.4 in, within an inch of it.
    At 10 psi the plunger is 0.4 in above the liquid: "at higher PIPs the plunger's
    effective stroke length is less than the value estimated from the plunger position
    at the opening of the traveling valve" (p. 484), and at low ones it is that value.
    """
    opening = read_sample(400.0, opening_load_fraction=0.0)
    assert opening.net_stroke / IN == pytest.approx(88.44, abs=0.01)
    assert opening.net_stroke / IN == pytest.approx(87.5, abs=1.0)
    assert opening.gas_stroke / IN == pytest.approx(16.44, abs=0.02)
    pound = read_sample(10.0, opening_load_fraction=0.0)
    assert pound.gas_stroke / IN == pytest.approx(0.40, abs=0.01)


def test_liquid_of_the_sample_case_is_the_same_wherever_the_valve_is_read() -> None:
    """The gas law holds at every point of the compression, with the pressure of that point.

    The valve is read higher with a larger part of the fluid load: 0.27 in higher with
    the 2 % of the default, and 10.9 in higher at the middle of the fall. The liquid
    stroke stays at 72 in.
    """
    nets = []
    for part in (0.0, 0.005, 0.02, 0.05, 0.5):
        reading = read_sample(400.0, opening_load_fraction=part)
        nets.append(reading.net_stroke / IN)
        assert reading.liquid_stroke / IN == pytest.approx(SAMPLE_LIQUID, abs=0.01)
    assert nets == sorted(nets)
    assert nets[2] - nets[0] == pytest.approx(0.27, abs=0.01)  # the default, 2 %
    assert nets[-1] - nets[0] == pytest.approx(10.9, abs=0.05)


def test_condition_of_the_sample_case_is_told_by_the_fluid_load() -> None:
    """ "Gas interference and fluid pound, therefore, can be distinguished on the basis of
    the actual pump intake pressure" (p. 484): the pump is half full of liquid in the four
    cards, and the fluid load is 0.75 of the largest at 400 psi and 0.994 of it at 10 psi.
    The fillage of the cards is not the same: the valve opens above the liquid, 0.616 of
    the stroke up at 400 psi and 0.503 of it at 10 psi."""
    conditions, fillages = {}, {}
    for intake in SAMPLE_LOADS:
        reading = read_sample(intake)
        conditions[intake] = reading.condition
        fillages[intake] = round(reading.fillage, 3)
        assert reading.fluid_load_ratio == pytest.approx(1.0 - intake / SAMPLE_DISCHARGE)
    assert fillages == {400.0: 0.616, 200.0: 0.557, 50.0: 0.514, 10.0: 0.503}
    assert round(read_sample(400.0).fluid_load_ratio, 2) == 0.75
    assert round(read_sample(10.0).fluid_load_ratio, 3) == 0.994
    assert conditions == {
        400.0: "gas_interference",
        200.0: "gas_interference",
        50.0: "gas_interference",
        10.0: "fluid_pound",
    }
    # The 10 psi of the handbook are less than one atmosphere if they are absolute, as they
    # are taken here, and a well has no less than that at its intake. The reading does not
    # need them: with one atmosphere the card is a fluid pound too.
    one_atmosphere = read_sample(P_ATM / PSI)
    assert one_atmosphere.condition == "fluid_pound"
    assert round(one_atmosphere.fluid_load_ratio, 3) == 0.991
    assert one_atmosphere.liquid_stroke / IN == pytest.approx(SAMPLE_LIQUID, abs=0.01)
    # The limits are arguments.
    assert read_sample(50.0, fluid_pound_load_ratio=0.95).condition == "fluid_pound"
    assert read_sample(10.0, fluid_pound_load_ratio=1.0).condition == "gas_interference"
    assert read_sample(400.0, full_pump_fillage=0.6).condition == "full_pump"


# --------------------------------------------------------------------------- #
# The cards of the simulator
# --------------------------------------------------------------------------- #
@functools.cache
def simulated(
    name: str, anchored: bool, intake: float, fillage: float, viscosity: float = 0.01,
    points: int | None = 400,
) -> RodPumpResult:  # fmt: skip
    """A run of the well of ``test_pump_chamber``, 1,500 m deep, under 11 MPa."""
    fluid = {"water": WATER, "some gas": SOME_GAS}[name]
    count = default_points_per_cycle(RODS, MOTION) if points is None else points
    return run(
        fluid=fluid, tubing=ANCHORED if anchored else FREE, intake_pressure=intake,
        fillage=fillage, damping_viscosity=viscosity, points_per_cycle=count,
    )  # fmt: skip


def gas_of(name: str, intake: float) -> float:
    """Gravity of the gas in the pump: of the free gas of the intake, or of all the gas."""
    fluid = {"water": WATER, "some gas": SOME_GAS}[name]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        free = float(fluid.properties(intake, TEMPERATURE).free_gas_sg)
    return free if math.isfinite(free) and free > 0.0 else fluid.gas_sg


def liquid_taken_in(name: str, intake: float, result: RodPumpResult) -> float:
    """The liquid of a cycle of a run at the intake, as a length of the plunger's stroke, m."""
    fluid = {"water": WATER, "some gas": SOME_GAS}[name]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        state = fluid.properties(intake, TEMPERATURE)
    cut = fluid.water_cut
    in_place = (1.0 - cut) * float(state.bo) + cut * float(state.bw)
    return result.liquid_rate * 60.0 / MOTION.strokes_per_minute / PUMP.area * in_place


def read_run(
    name: str, anchored: bool, intake: float, result: RodPumpResult, card: Any = None, **kw: Any
) -> PumpCardReading:
    """The card of a run, or another card of it, read with the data of the run."""
    position, load = (result.pump_position, result.pump_load) if card is None else card
    args: dict[str, Any] = {
        "plunger_diameter": PUMP.plunger_diameter,
        "discharge_pressure": DISCHARGE,
        "rod_diameter": RODS.sections[-1].diameter,
        "tubing": ANCHORED if anchored else FREE,
        "pump_depth": RODS.length,
        "gas_sg": gas_of(name, intake),
        "pump_temperature": TEMPERATURE,
        "min_valve_spacing": result.min_valve_spacing,
        **kw,
    }
    return quiet(position, load, **args)


RUNS: Final = [
    (name, anchored, intake, fillage)
    for name, intakes in (("water", (0.11e6, 0.3e6, 3.0e6)), ("some gas", (1.5e6, 3.0e6)))
    for anchored in (True, False)
    for intake in intakes
    for fillage in (1.0, 0.8, 0.5, 0.3)
]
RUN_IDS: Final = [
    f"{name}, {'anchored' if anchored else 'free'}, {intake / 1e6:g} MPa, {fillage:g}"
    for name, anchored, intake, fillage in RUNS
]


@pytest.mark.parametrize(("name", "anchored", "intake", "fillage"), RUNS, ids=RUN_IDS)
def test_card_of_a_run_gives_back_the_pressures_and_the_stroke_of_the_run(
    name: str, anchored: bool, intake: float, fillage: float
) -> None:
    """The intake pressure, the stroke in the barrel and the buoyancy line of the run.

    With the tubing anchored and not: the card of the simulator is relative to the
    ground, and the stroke of its result relative to the barrel.
    """
    result = simulated(name, anchored, intake, fillage)
    assert result.status == "ok"
    reading = read_run(name, anchored, intake, result)
    assert reading.intake_pressure == pytest.approx(intake, rel=1e-9)
    assert reading.fluid_load == pytest.approx((DISCHARGE - intake) * PUMP.area, rel=1e-9)
    assert reading.fluid_load_ratio == pytest.approx(1.0 - intake / DISCHARGE, rel=1e-9)
    assert reading.gross_stroke == pytest.approx(result.pump_stroke, rel=1e-12)
    # With the valve open and no friction, the pressure of the tubing on the bottom rod.
    buoyancy = -(DISCHARGE - P_ATM) * RODS.sections[-1].area
    assert reading.downstroke_load == pytest.approx(buoyancy, rel=1e-9)
    assert not reading.unaccounted_friction
    assert reading.plunger_travel == pytest.approx(float(np.ptp(result.pump_position)), rel=1e-15)
    # The net stroke of the card is not ``effective_pump_stroke`` of the run, the travel
    # of the plunger with the standing valve open: it is the shorter of the two.
    assert reading.net_stroke < result.effective_pump_stroke
    # The card of a run that pumps has an area.
    assert area_part(result.pump_position, result.pump_load) > 0.18
    stretch = 0.0 if anchored else reading.fluid_load * RODS.length / (
        FREE.elastic_modulus * FREE.steel_area
    )  # fmt: skip
    assert reading.tubing_stretch == pytest.approx(stretch, rel=1e-12)
    # Gibbs's Eq. 3.42 for the gross stroke: the travel less the stretch of the tubing.
    assert reading.gross_stroke == pytest.approx(
        reading.plunger_travel - reading.tubing_stretch, rel=1e-12
    )
    if not anchored:
        assert 0.07 < reading.tubing_stretch < 0.11
        assert reading.plunger_travel > reading.gross_stroke + 0.07


@pytest.mark.parametrize(("name", "anchored", "intake", "fillage"), RUNS, ids=RUN_IDS)
def test_liquid_stroke_of_a_run_is_the_liquid_that_the_run_takes_in(
    name: str, anchored: bool, intake: float, fillage: float
) -> None:
    """The liquid stroke against the liquid of the run, at the conditions of the intake.

    The chamber of the simulator is one mixture of gas and liquid, and with the distance
    between the valves of the run the reading has the same chamber: the liquid stroke is
    that of the run within 0.8 % for water, of which 0.5 % is the water itself, which is
    compressed where the valve opens, and within 1.6 % for the oil with gas. Eq. 4.19 as
    it is written is of a barrel that keeps no gas between its valves, and its liquid
    stroke is lower by the gas that the mixture keeps there, ``G d/(S_n + d)``: by more
    than 5 % of the liquid of the run where the run has a ``fillage`` of 0.5 or less at
    1.5 MPa and above, and by more than 13 % with the oil and gas. That is how far the
    two chambers are from each other on these runs, which are of the first of them; it
    is not what the equation is off by in a well.
    """
    result = simulated(name, anchored, intake, fillage)
    expected = liquid_taken_in(name, intake, result)
    reading = read_run(name, anchored, intake, result)
    limit = 0.008 if name == "water" else 0.016
    assert reading.liquid_stroke == pytest.approx(expected, rel=limit)
    assert 0.0 <= reading.gas_stroke < reading.net_stroke
    plain = read_run(name, anchored, intake, result, min_valve_spacing=0.0)
    assert plain.liquid_stroke < reading.liquid_stroke
    assert same(dataclasses.replace(plain, gas_stroke=0.0, liquid_stroke=0.0),
                dataclasses.replace(reading, gas_stroke=0.0, liquid_stroke=0.0))  # fmt: skip
    # The gas of Eq. 4.19 is all the gas of the chamber at the opening, and the part of it
    # that stays between the valves is what the two liquid strokes differ by.
    spacing = result.min_valve_spacing
    stays = plain.gas_stroke * spacing / (reading.net_stroke + spacing)
    assert reading.liquid_stroke - plain.liquid_stroke == pytest.approx(stays, rel=1e-9)
    assert reading.gas_stroke == pytest.approx(plain.gas_stroke - stays, rel=1e-9)
    if fillage <= 0.5 and intake >= 1.5e6:
        assert plain.liquid_stroke < 0.95 * expected
    if name == "some gas" and fillage <= 0.5:
        assert plain.liquid_stroke < 0.87 * expected


def test_card_of_a_run_that_tags_is_read_with_no_distance_between_the_valves() -> None:
    """The run of a pump whose plunger reaches the standing valve.

    Its ``min_valve_spacing`` is negative, the valve spacing that the pump lacks, and the
    reading refuses it. The card of such a run is that of the same pump with that spacing,
    whose plunger just reaches the valve: read with no distance between the valves it
    gives back the stroke and the intake pressure of that pump, and its liquid within 1.5
    %, as the cards of the other runs with gas do with their distance.
    """
    pump = Pump(plunger_diameter=PUMP.plunger_diameter, dead_space=0.01)
    result = run(fluid=SOME_GAS, pump=pump, intake_pressure=1.5e6)
    assert result.status == "pump_tagging"
    assert result.min_valve_spacing == pytest.approx(-0.118, abs=0.001)
    kw: dict[str, Any] = {
        "plunger_diameter": pump.plunger_diameter,
        "discharge_pressure": DISCHARGE,
        "gas_sg": gas_of("some gas", 1.5e6),
        "pump_temperature": TEMPERATURE,
    }
    refused(
        result.pump_position, result.pump_load, "min_valve_spacing must not be negative",
        min_valve_spacing=result.min_valve_spacing, **kw,
    )  # fmt: skip
    reading = quiet(result.pump_position, result.pump_load, min_valve_spacing=0.0, **kw)
    assert reading.gross_stroke == pytest.approx(result.respaced_pump_stroke, rel=1e-12)
    assert reading.intake_pressure == pytest.approx(1.5e6, rel=1e-9)
    spaced = dataclasses.replace(result, liquid_rate=result.respaced_liquid_rate)
    liquid = liquid_taken_in("some gas", 1.5e6, spaced)
    assert reading.liquid_stroke == pytest.approx(liquid, rel=0.015)
    assert reading.liquid_stroke < liquid


def test_condition_of_a_run() -> None:
    """A pump that fills, one that is held back by gas, and one that pounds fluid."""
    full = simulated("water", True, 3.0e6, 1.0)
    assert read_run("water", True, 3.0e6, full).condition == "full_pump"
    assert read_run("water", True, 3.0e6, full).fillage > 0.99
    # The free gas of the intake: the pump takes in all that it can, and the card is short.
    gassy = simulated("some gas", True, 1.5e6, 1.0)
    reading = read_run("some gas", True, 1.5e6, gassy)
    assert reading.condition == "gas_interference"
    assert reading.fillage == pytest.approx(0.59, abs=0.01)
    # A pumped-off well: little more than one atmosphere at the intake, and a pump half
    # full.
    pound = read_run("water", True, 0.11e6, simulated("water", True, 0.11e6, 0.5))
    assert pound.condition == "fluid_pound"
    assert pound.fluid_load_ratio == pytest.approx(0.990, abs=5e-4)
    # The same fillage with 3 MPa at the intake is gas interference.
    held = read_run("water", True, 3.0e6, simulated("water", True, 3.0e6, 0.5))
    assert held.condition == "gas_interference"
    assert held.fluid_load_ratio == pytest.approx(0.727, abs=5e-4)


def test_condition_is_a_limit_on_the_intake_pressure() -> None:
    """The fluid load over the largest is ``1 − p_i/p_a``, and the class changes at the limit.

    With the default, a fluid pound is an intake pressure of 2 % of the discharge pressure
    or less: 0.24 MPa under 12 MPa. Under less than fifty atmospheres, 5.066 MPa, a card
    whose intake pressure is one atmosphere is not read as one.
    """
    area = math.pi * (1.75 * IN) ** 2 / 4.0

    def card_with(intake: float, discharge: float) -> PumpCardReading:
        position, load = ideal_card(2.0, 1.0, (discharge - intake) * area, 0.0)
        return quiet(position, load, plunger_diameter=1.75 * IN, discharge_pressure=discharge)

    reading = card_with(3.0e6, 12.0e6)
    assert reading.fluid_load_ratio == pytest.approx(0.75, rel=1e-12)
    assert reading.fluid_load_ratio == pytest.approx(
        1.0 - reading.intake_pressure / 12.0e6, rel=1e-12
    )
    assert card_with(0.2399e6, 12.0e6).condition == "fluid_pound"
    assert card_with(0.2401e6, 12.0e6).condition == "gas_interference"
    # The limit itself is a fluid pound, and the next number above it is not.
    position, load = ideal_card(2.0, 1.0, 14.0e3, 0.0)
    ratio = quiet(position, load, **PLAIN).fluid_load_ratio
    at_the_limit = quiet(position, load, fluid_pound_load_ratio=ratio, **PLAIN)
    above = quiet(position, load, fluid_pound_load_ratio=float(np.nextafter(ratio, 1.0)), **PLAIN)
    assert (at_the_limit.condition, above.condition) == ("fluid_pound", "gas_interference")
    # One atmosphere at the intake, on either side of fifty atmospheres above the plunger.
    fifty_atmospheres = 50.0 * P_ATM
    assert fifty_atmospheres == pytest.approx(5.06625e6, rel=1e-12)
    assert card_with(P_ATM, 0.9999 * fifty_atmospheres).condition == "gas_interference"
    assert card_with(P_ATM, 1.0001 * fifty_atmospheres).condition == "fluid_pound"


def test_pump_is_read_as_full_from_a_fillage_of_ninety_five_hundredths() -> None:
    """The default of ``full_pump_fillage``: a card whose valve opens 0.951 of the stroke
    above its bottom is that of a full pump, and one whose valve opens at 0.946 is not."""
    full = quiet(*ideal_card(2.0, 1.90, 18e3, 0.0), **PLAIN)
    less = quiet(*ideal_card(2.0, 1.89, 18e3, 0.0), **PLAIN)
    assert (round(full.fillage, 4), full.condition) == (0.951, "full_pump")
    assert (round(less.fillage, 4), less.condition) == (0.9461, "gas_interference")


def test_condition_follows_the_intake_pressure_and_not_where_the_gas_came_from() -> None:
    """Two runs that the limit reads against what they are.

    A well of 300 m that is pumped off, with 0.11 MPa at the intake of a pump half full:
    under its discharge pressure of 3.4 MPa the fluid load is 0.967 of the largest, and
    the card reads as gas interference. And the well of these tests with an oil of 3
    m³/m³ of gas at 0.2 MPa: its pump takes in the free gas of its own fluid, 42 % of
    the mixture, and no more, and its card, half full, reads as a fluid pound, with
    0.982 of the largest.
    """
    rods = RodString(
        (RodSection(length=300.0, diameter=0.75 * IN),), polished_rod_diameter=1.25 * IN
    )
    pump = Pump(plunger_diameter=1.75 * IN, dead_space=0.3)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        shallow = simulate(
            rods, ANCHORED, pump, MOTION, WATER, intake_pressure=0.11e6, wellhead_pressure=0.3e6,
            pump_temperature=320.0, surface_temperature=300.0, damping_viscosity=0.001,
            fillage=0.5, points_per_cycle=400,
        )  # fmt: skip
    assert shallow.status == "ok"
    assert shallow.discharge_pressure == pytest.approx(3.376e6, abs=0.005e6)
    reading = quiet(
        shallow.pump_position, shallow.pump_load, plunger_diameter=pump.plunger_diameter,
        discharge_pressure=shallow.discharge_pressure, rod_diameter=0.75 * IN,
    )  # fmt: skip
    assert reading.intake_pressure == pytest.approx(0.11e6, rel=1e-9)
    assert reading.fillage == pytest.approx(0.45, abs=0.01)
    assert reading.fluid_load_ratio == pytest.approx(0.9674, abs=5e-4)
    assert reading.condition == "gas_interference"

    oil = BlackOil(api=30.0, gas_sg=0.7, gor=3.0, water_cut=0.4)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        free_gas = free_gas_fraction(oil, 0.2e6, TEMPERATURE)
    assert free_gas == pytest.approx(0.42, abs=0.005)
    own_gas = run(fluid=oil, intake_pressure=0.2e6)
    assert own_gas.status == "ok"
    reading = quiet(
        own_gas.pump_position, own_gas.pump_load, plunger_diameter=PUMP.plunger_diameter,
        discharge_pressure=DISCHARGE, rod_diameter=RODS.sections[-1].diameter,
    )  # fmt: skip
    assert reading.intake_pressure == pytest.approx(0.2e6, rel=1e-9)
    assert reading.fillage == pytest.approx(0.51, abs=0.01)
    assert reading.fluid_load_ratio == pytest.approx(0.982, abs=5e-4)
    assert reading.condition == "fluid_pound"


def test_card_of_tubing_that_is_not_anchored_read_as_it_is_is_too_long() -> None:
    """Without the tubing the card is read relative to the ground: the stroke holds the
    stretch of the tubing, 10 cm of 2.2 m here, and the fillage is that much lower."""
    result = simulated("water", False, 0.3e6, 1.0)
    barrel = read_run("water", False, 0.3e6, result)
    ground = read_run("water", False, 0.3e6, result, tubing=None, pump_depth=None)
    assert ground.gross_stroke == ground.plunger_travel == barrel.plunger_travel
    assert ground.tubing_stretch == 0.0
    assert ground.gross_stroke - barrel.gross_stroke == pytest.approx(barrel.tubing_stretch)
    assert barrel.tubing_stretch == pytest.approx(0.103, abs=0.001)
    assert barrel.plunger_travel == pytest.approx(2.246, abs=0.001)
    assert barrel.fillage > 0.99 > 0.97 > ground.fillage
    # Over the travel of the plunger, the gross stroke of Gibbs's Eq. 3.42, the net stroke
    # of this full pump is short by the stretch of the tubing: the stroke in the barrel is
    # 0.954 of the travel, and the net stroke 0.948 of it with the fillage of the card.
    assert barrel.gross_stroke / barrel.plunger_travel == pytest.approx(0.954, abs=0.001)
    assert barrel.fillage == pytest.approx(0.993, abs=0.001)
    assert barrel.net_stroke / barrel.plunger_travel == pytest.approx(0.948, abs=0.001)
    # The depth of the pump is not used where the tubing is anchored.
    anchored = simulated("water", True, 0.3e6, 1.0)
    assert same(
        read_run("water", True, 0.3e6, anchored),
        read_run("water", True, 0.3e6, anchored, tubing=None, pump_depth=None),
    )


# --------------------------------------------------------------------------- #
# The cards of the diagnostic analysis
# --------------------------------------------------------------------------- #
DIAGNOSED: Final = [
    (name, anchored, intake, fillage)
    for name, anchored, intake in (
        ("water", True, 0.3e6),
        ("water", False, 3.0e6),
        ("some gas", True, 1.5e6),
    )
    for fillage in (1.0, 0.5)
]
DIAGNOSED_IDS: Final = [
    f"{name}, {'anchored' if anchored else 'free'}, {intake / 1e6:g} MPa, {fillage:g}"
    for name, anchored, intake, fillage in DIAGNOSED
]


def diagnosis(
    result: RodPumpResult, method: str = "finite_difference", **kw: Any
) -> DiagnosticResult:
    """The diagnostic analysis of the surface card of a run."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        return diagnose(
            RODS, result.surface_position, result.surface_load,
            strokes_per_minute=MOTION.strokes_per_minute, discharge_pressure=DISCHARGE,
            wellhead_pressure=1.0e6, method=method, **kw,  # type: ignore[arg-type]
        )  # fmt: skip


def diagnosed(result: RodPumpResult, method: str) -> tuple[np.ndarray, np.ndarray]:
    """The pump card that the diagnostic analysis computes from the surface card of a run."""
    card = diagnosis(result, method)
    return card.pump_position, card.pump_load


@pytest.mark.parametrize("method", ["finite_difference", "fourier"])
@pytest.mark.parametrize(("name", "anchored", "intake", "fillage"), DIAGNOSED, ids=DIAGNOSED_IDS)
def test_diagnosed_card_of_a_run_without_rod_fluid_damping_reads_as_the_run(
    name: str, anchored: bool, intake: float, fillage: float, method: str
) -> None:
    """From the surface card of a run back to its pump card, and the same reading.

    The run has next to no damping of the rods in the fluid (a viscosity of 1e-6 Pa·s),
    and the diagnosis has the damping factor of the run: the fluid load comes back within
    0.02 %, the intake pressure within 2 kPa and the strokes within 0.01 %.
    """
    result = simulated(name, anchored, intake, fillage, 1e-6, None)
    own = read_run(name, anchored, intake, result)
    card = diagnosis(result, method)
    reading = read_run(name, anchored, intake, result, card=(card.pump_position, card.pump_load))
    assert reading.intake_pressure == pytest.approx(intake, abs=2.0e3)
    assert reading.fluid_load == pytest.approx(own.fluid_load, rel=2e-4)
    assert reading.gross_stroke == pytest.approx(own.gross_stroke, rel=1e-4)
    assert reading.net_stroke == pytest.approx(own.net_stroke, rel=1e-3)
    assert reading.liquid_stroke == pytest.approx(own.liquid_stroke, rel=1e-3)
    assert reading.tubing_stretch == pytest.approx(own.tubing_stretch, rel=2e-4)
    assert reading.condition == own.condition
    assert not reading.unaccounted_friction
    # Each of the two lengths has one name in the three results. ``pump_stroke`` of a run
    # is the stroke in the barrel, the gross stroke of the reading. A diagnosis, which is
    # not given the tubing, has the travel of the plunger, under the name that the reading
    # has for it (#511). On tubing that is not anchored the travel is longer by the stretch
    # of the tubing, 7.7 cm here.
    assert result.pump_stroke == pytest.approx(reading.gross_stroke, rel=1e-4)
    assert card.plunger_travel == reading.plunger_travel
    travelled_more = card.plunger_travel - result.pump_stroke
    assert travelled_more == pytest.approx(reading.tubing_stretch, abs=3e-4)
    assert reading.tubing_stretch == (0.0 if anchored else pytest.approx(0.077, abs=5e-4))


@pytest.mark.parametrize("method", ["finite_difference", "fourier"])
@pytest.mark.parametrize(("name", "anchored", "intake", "fillage"), DIAGNOSED, ids=DIAGNOSED_IDS)
def test_diagnosed_card_of_a_run_with_rod_fluid_damping_reads_a_larger_fluid_load(
    name: str, anchored: bool, intake: float, fillage: float, method: str
) -> None:
    """The same with the damping of the rods in a fluid of 0.01 Pa·s, which the simulator
    has and the diagnosis does not take out of the card.

    The diagnosed card has its lower line 0.5 to 1.0 % of the fluid load below the run's:
    the fluid load is read 0.6 to 1.1 % too large and the intake pressure 0.06 to 0.11
    MPa too low, which is what Gibbs says of the method: "The main source of error is
    that the analyst will read a fluid load that is too large, and this will result in a
    computed pump intake pressure that is too low" (p. 180). The strokes are those of the
    run within 0.03 % and 0.4 %, and the liquid stroke within 1.8 %. A fluid load that is
    1 % too large is enough to move a card over the limit of a fluid pound: the pump half
    full at 0.3 MPa, whose fluid load is 0.973 of the largest in the run, reads as one.
    """
    result = simulated(name, anchored, intake, fillage)
    own = read_run(name, anchored, intake, result)
    reading = read_run(name, anchored, intake, result, card=diagnosed(result, method))
    assert 0.004 < reading.fluid_load / own.fluid_load - 1.0 < 0.015
    assert 0.04e6 < intake - reading.intake_pressure < 0.14e6
    lower = (reading.downstroke_load - own.downstroke_load) / own.fluid_load
    assert -0.014 < lower < -0.004
    assert reading.gross_stroke == pytest.approx(own.gross_stroke, rel=1e-3)
    assert reading.net_stroke == pytest.approx(own.net_stroke, rel=5e-3)
    assert reading.liquid_stroke == pytest.approx(own.liquid_stroke, rel=0.025)
    if (name, intake, fillage) == ("water", 0.3e6, 0.5):
        assert own.fluid_load_ratio == pytest.approx(0.973, abs=5e-4)
        assert reading.fluid_load_ratio > 0.98
        assert (own.condition, reading.condition) == ("gas_interference", "fluid_pound")
    else:
        assert reading.condition == own.condition
    # The line is below the buoyancy line by less than the part of the fluid load that
    # the reading allows, and by more than a tenth of it.
    assert not reading.unaccounted_friction
    strict = read_run(
        name, anchored, intake, result, card=diagnosed(result, method),
        opening_load_fraction=0.002,
    )  # fmt: skip
    assert strict.unaccounted_friction


def test_diagnosed_card_with_more_damping_than_the_well_has_is_refused() -> None:
    """A diagnosis with too much damping takes more work out of the card than the rods lost.

    A run with a damping factor of 0.05 and a ``fillage`` of 0.3: its card has 0.23 of
    the rectangle of its ranges, and so has the card that the diagnosis computes
    with that factor. With a factor of 0.2 the card of the diagnosis has −0.11 of it, a
    pump that would give 570 W to the rods: the reading refuses it, and names the two
    causes that such a card can have.
    """
    result = simulated("some gas", True, 1.5e6, 0.3)
    assert result.status == "ok"
    kw: dict[str, Any] = {
        "plunger_diameter": PUMP.plunger_diameter,
        "discharge_pressure": DISCHARGE,
    }
    assert area_part(result.pump_position, result.pump_load) == pytest.approx(0.23, abs=0.005)
    own = diagnosis(result)
    assert area_part(own.pump_position, own.pump_load) == pytest.approx(0.23, abs=0.005)
    assert quiet(own.pump_position, own.pump_load, **kw).condition == "gas_interference"
    damped = diagnosis(result, damping_factor=0.2)
    assert area_part(damped.pump_position, damped.pump_load) == pytest.approx(-0.11, abs=0.005)
    assert damped.pump_power == pytest.approx(-570.0, abs=5.0)
    with pytest.raises(InvalidInputError, match="the pump card gives work to the rods") as refusal:
        read_pump_card(damped.pump_position, damped.pump_load, **kw)
    said = str(refusal.value)
    assert "its work over the cycle is -42" in said
    assert "Either the card is travelled the wrong way" in said
    assert "or it is the card of a diagnosis with more damping than the well has" in said
    assert "a lower damping factor leaves more work in the card" in said


def test_diagnosed_card_of_a_gas_locked_pump_is_seldom_one_without_an_area() -> None:
    """The card without an area is that of the simulator, and hardly ever that of a diagnosis.

    The gas-locked run of these tests has a millionth of the rectangle of its ranges in
    its card. In the card that a diagnosis computes from its surface card, each 0.01 of
    the damping factor is 0.023 of the rectangle. With the factor of the run, 0.05, the
    card has 0.004 of it, four times the limit of the warning: it is read, as one whose
    valve opens in the last tenth of the fall. With 0.052 it has next to none, and is
    reported as such; with 0.06 it gives work to the rods, and is refused.
    """
    result = simulated("some gas", True, 0.8e6, 0.3)
    assert result.status == "not_pumping"
    assert abs(area_part(result.pump_position, result.pump_load)) < 2e-6
    kw: dict[str, Any] = {
        "plunger_diameter": PUMP.plunger_diameter,
        "discharge_pressure": DISCHARGE,
    }
    cards = {factor: diagnosis(result, damping_factor=factor) for factor in (0.05, 0.052, 0.06)}
    areas = {
        factor: area_part(card.pump_position, card.pump_load) for factor, card in cards.items()
    }
    assert areas[0.05] == pytest.approx(0.0044, abs=3e-4)
    assert areas[0.052] == pytest.approx(-0.0002, abs=3e-4)
    assert areas[0.06] == pytest.approx(-0.0186, abs=3e-4)
    with pytest.warns(SimulationWarning, match="within the last tenth of the fall") as record:
        read_pump_card(cards[0.05].pump_position, cards[0.05].pump_load, **kw)
    assert [w.filename for w in record] == [__file__]
    with pytest.warns(SimulationWarning, match="the pump card has next to no area") as record:
        read_pump_card(cards[0.052].pump_position, cards[0.052].pump_load, **kw)
    assert [w.filename for w in record] == [__file__]
    with pytest.raises(InvalidInputError, match="the pump card gives work to the rods"):
        read_pump_card(cards[0.06].pump_position, cards[0.06].pump_load, **kw)


def test_damping_factor_of_the_diagnosis_moves_the_intake_pressure_that_is_read() -> None:
    """What a card says of the intake pressure follows the damping that made the card.

    The well of the guide of the rod pump with water, 3 MPa at the intake under 12 MPa,
    simulated with a damping factor of 0.05 and rods in a fluid of 0.01 Pa·s. Its surface
    card, diagnosed with other damping factors, has a fluid load that is read 9.1 % too
    large with no damping and 7.4 % too small with a factor of 0.10: each 0.01 of the
    factor moves the fluid load by 1.7 % and the intake pressure by 0.15 MPa. With too
    little damping the card keeps friction, and its lower load line is below the buoyancy
    line: by 5.2 % of the fluid load with none, which sets the flag.
    """
    rods = RodString(
        (
            RodSection(length=600.0, diameter=0.875 * IN),
            RodSection(length=700.0, diameter=0.75 * IN),
        ),
        polished_rod_diameter=1.25 * IN,
    )
    motion = SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        result = simulate(
            rods, ANCHORED, PUMP, motion, WATER, intake_pressure=3.0e6, wellhead_pressure=1.0e6,
            pump_temperature=340.0, surface_temperature=300.0, damping_viscosity=0.01,
            discharge_pressure=12.0e6,
        )  # fmt: skip
    kw: dict[str, Any] = {
        "plunger_diameter": PUMP.plunger_diameter,
        "discharge_pressure": 12.0e6,
        "rod_diameter": 0.75 * IN,
    }
    own = quiet(result.pump_position, result.pump_load, **kw)
    assert own.intake_pressure == pytest.approx(3.0e6, rel=1e-9)
    read = {}
    for factor in (0.0, 0.04, 0.05, 0.06, 0.10):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RodliftWarning)
            card = diagnose(
                rods, result.surface_position, result.surface_load, strokes_per_minute=8.0,
                discharge_pressure=12.0e6, wellhead_pressure=1.0e6, damping_factor=factor,
            )  # fmt: skip
        read[factor] = quiet(card.pump_position, card.pump_load, **kw)
    excess = {factor: 100.0 * (r.fluid_load / own.fluid_load - 1.0) for factor, r in read.items()}
    assert excess[0.0] == pytest.approx(9.1, abs=0.2)
    assert excess[0.04] == pytest.approx(2.7, abs=0.2)
    assert excess[0.05] == pytest.approx(1.0, abs=0.2)
    assert excess[0.06] == pytest.approx(-0.65, abs=0.2)
    assert excess[0.10] == pytest.approx(-7.4, abs=0.2)
    assert read[0.0].intake_pressure == pytest.approx(2.18e6, abs=0.02e6)
    assert read[0.04].intake_pressure == pytest.approx(2.76e6, abs=0.02e6)
    assert read[0.06].intake_pressure == pytest.approx(3.06e6, abs=0.02e6)
    assert read[0.10].intake_pressure == pytest.approx(3.67e6, abs=0.02e6)
    below = 100.0 * (own.downstroke_load - read[0.0].downstroke_load) / own.fluid_load
    assert below == pytest.approx(5.2, abs=0.2)
    assert [r.unaccounted_friction for r in read.values()] == [True, False, False, False, False]
    assert all(r.condition == "full_pump" for r in read.values())


# --------------------------------------------------------------------------- #
# Properties
# --------------------------------------------------------------------------- #
def pumping_card(
    *,
    points: int,
    gross: float,
    fillage: float,
    upper: float,
    lower: float,
    shape: float,
    phase: float,
    ripple: float = 0.0,
) -> tuple[np.ndarray, np.ndarray]:
    """A card sampled in time, as a pumping unit moves the plunger: a harmonic motion.

    The load is taken up over the first twentieth of the rise. On the way down it comes
    off between the top and the height ``fillage`` of the stroke, as a power ``shape`` of
    the way, and stays off below it. ``phase`` is the part of a cycle at which the card
    begins, and ``ripple`` a wave of that part of the fluid load on all of it.
    """
    time = (np.arange(points) + phase * points) / points
    height = 0.5 * (1.0 - np.cos(2.0 * math.pi * time))
    rising = np.sin(2.0 * math.pi * time) > 0.0
    taken_up = np.minimum(1.0, height / 0.05)
    left = np.clip((1.0 - height) / (1.0 - fillage), 0.0, 1.0) if fillage < 1.0 else 1.0
    carried = np.where(rising, taken_up, 1.0 - left**shape)
    carried = carried + ripple * np.sin(2.0 * math.pi * 7.0 * time)
    return gross * height, lower + (upper - lower) * carried


CARDS: Final = st.fixed_dictionaries(
    {
        "points": st.integers(60, 400),
        "gross": st.floats(0.3, 6.0),
        "fillage": st.floats(0.15, 1.0),
        "upper": st.floats(5.0e3, 60.0e3),
        "lower": st.floats(-20.0e3, 4.0e3),
        "shape": st.floats(0.5, 3.0),
        "phase": st.floats(0.0, 1.0, exclude_max=True),
        "ripple": st.sampled_from([0.0, 0.0, 0.01, 0.03]),
    }
)
STRETCHING: Final = st.one_of(st.none(), st.floats(200.0, 3000.0))
"""The depth of a pump on tubing that is not anchored, m; None for anchored tubing."""


def tubing_of(depth: float | None, stiffer: float = 1.0) -> dict[str, Any]:
    if depth is None:
        return {}
    tubing = Tubing(
        inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=False,
        elastic_modulus=stiffer * ANCHORED.elastic_modulus,
    )  # fmt: skip
    return {"tubing": tubing, "pump_depth": depth}


def card_on(card: dict[str, Any], depth: float | None) -> tuple[np.ndarray, np.ndarray]:
    """The card of :func:`pumping_card` as it is seen from the ground: on tubing that is
    not anchored, each position is higher by the stretch of the tubing under its load."""
    position, load = pumping_card(**card)
    if depth is not None:
        position = position + load * depth / (FREE.elastic_modulus * FREE.steel_area)
    return position, load


def apart_at_the_ends(position: np.ndarray) -> float:
    """How far the points of a card are apart at the two ends of its travel: at the highest
    position and at the lowest, the distance to the farther of the two points next to it,
    the two added. The card is closed: the point before its first is its last. Where
    several points are at an end, the largest of their distances is the one."""
    apart = 0.0
    for end in (np.max(position), np.min(position)):
        apart += max(
            max(
                abs(position[k] - position[k - 1]),
                abs(position[k] - position[(k + 1) % position.size]),
            )
            for k in np.flatnonzero(position == end).tolist()
        )
    return float(apart)


def answer(position: Any, load: Any, **kw: Any) -> PumpCardReading | str:
    """The reading of a card, or ``"refused"``; nothing but a warning of rodlift is issued."""
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        warnings.simplefilter("ignore", RodliftWarning)
        try:
            return read_pump_card(position, load, **kw)
        except InvalidInputError:
            return "refused"


def check_reading(reading: PumpCardReading) -> None:
    """What holds for every reading."""
    assert 0.0 <= reading.net_stroke <= reading.gross_stroke
    assert 0.0 <= reading.fillage <= 1.0
    assert reading.fluid_load > 0.0
    assert reading.tubing_stretch >= 0.0
    assert reading.plunger_travel > 0.0
    assert reading.condition in ("full_pump", "gas_interference", "fluid_pound")
    assert (reading.intake_pressure <= 0.0) == (reading.fluid_load_ratio >= 1.0) or math.isclose(
        reading.fluid_load_ratio, 1.0, rel_tol=1e-12
    )
    assert math.isnan(reading.gas_stroke) == math.isnan(reading.liquid_stroke)
    if not math.isnan(reading.liquid_stroke):
        # No gas stroke is below zero: not by the rounding of a pump that is full either.
        assert reading.gas_stroke >= 0.0
        assert reading.liquid_stroke <= reading.net_stroke
    for value in dataclasses.astuple(reading):
        assert type(value) in (float, str, bool)


@settings(max_examples=150, deadline=None)
@given(card=CARDS, depth=STRETCHING, start=st.integers(0, 400), gas=st.booleans())
def test_reading_does_not_depend_on_where_the_card_begins(
    card: dict[str, Any], depth: float | None, start: int, gas: bool
) -> None:
    """The same reading to the last bit, from whatever point of the cycle the card is given."""
    position, load = card_on(card, depth)
    kw: dict[str, Any] = {
        "plunger_diameter": 1.75 * IN,
        "discharge_pressure": 14.0e6,
        "rod_diameter": 0.75 * IN,
        "min_valve_spacing": 0.2,
        **tubing_of(depth),
    }
    if gas:
        kw.update(gas_sg=0.7, pump_temperature=330.0)
    first = answer(position, load, **kw)
    again = answer(np.roll(position, start), np.roll(load, start), **kw)
    if isinstance(first, str) or isinstance(again, str):
        assert first == again
    else:
        check_reading(first)
        assert same(first, again)


def cards_of(numbers: st.SearchStrategy[float]) -> st.SearchStrategy[tuple[list[float], ...]]:
    """Positions and loads of 8 to 24 points, each of them one of ``numbers``."""
    return st.integers(8, 24).flatmap(
        lambda count: st.tuples(
            st.lists(numbers, min_size=count, max_size=count),
            st.lists(numbers, min_size=count, max_size=count),
        )
    )


NUMBERS: Final = st.floats(-1.0e5, 1.0e5).map(lambda value: round(value, 1))
FEW_NUMBERS: Final = st.integers(0, 3).map(float)
ANY_CARD: Final = st.one_of(cards_of(NUMBERS), cards_of(FEW_NUMBERS))


@settings(max_examples=300, deadline=None)
@given(card=ANY_CARD, start=st.integers(1, 23), depth=STRETCHING, gas=st.booleans())
def test_any_numbers_are_read_or_refused_the_same_wherever_they_begin(
    card: tuple[list[float], ...], start: int, depth: float | None, gas: bool
) -> None:
    """Any two lists of numbers are a card that is read, or refused with an
    ``InvalidInputError``, and nothing else happens; the answer is that of the same card
    given from another of its points. Half of the cards are of the numbers 0 to 3 alone:
    their plunger comes to its lowest position, and to its highest, several times."""
    position, load = np.array(card[0]), np.array(card[1])
    kw: dict[str, Any] = {
        "plunger_diameter": 0.05,
        "discharge_pressure": 2.0e7,
        "rod_diameter": 0.019,
        **tubing_of(depth),
    }
    if gas:
        kw.update(gas_sg=0.7, pump_temperature=330.0, min_valve_spacing=0.3)
    first = answer(position, load, **kw)
    again = answer(np.roll(position, start), np.roll(load, start), **kw)
    if isinstance(first, str) or isinstance(again, str):
        assert first == again
    else:
        check_reading(first)
        assert same(first, again)


@settings(max_examples=150, deadline=None)
@given(card=CARDS, depth=STRETCHING, friction=st.booleans())
def test_twice_the_loads_under_twice_the_pressure_are_the_same_card(
    card: dict[str, Any], depth: float | None, friction: bool
) -> None:
    """Loads and discharge pressure doubled (and the stiffness of tubing that stretches):
    the loads and the intake pressure are doubled to the last bit, and the strokes, the
    fillage and the condition are those of the card."""
    position, load = card_on(card, depth)
    kw: dict[str, Any] = {"plunger_diameter": 1.75 * IN}
    if friction:
        kw["rod_diameter"] = 0.0  # a card of effective loads: the buoyancy line is zero
    once = answer(position, load, discharge_pressure=14.0e6, **kw, **tubing_of(depth))
    twice = answer(position, 2.0 * load, discharge_pressure=28.0e6, **kw, **tubing_of(depth, 2.0))
    assert isinstance(once, PumpCardReading)
    assert isinstance(twice, PumpCardReading)
    doubled = dataclasses.replace(
        once,
        upstroke_load=2.0 * once.upstroke_load,
        downstroke_load=2.0 * once.downstroke_load,
        fluid_load=2.0 * once.fluid_load,
        intake_pressure=2.0 * once.intake_pressure,
    )
    assert same(twice, doubled)


@settings(max_examples=150, deadline=None)
@given(card=CARDS, depth=STRETCHING)
def test_twice_the_points_read_the_same_within_a_step_of_the_card(
    card: dict[str, Any], depth: float | None
) -> None:
    """A card of twice the points, of the same motion and loads.

    The load lines are the same; the strokes differ by less than the largest step of the
    plunger between two points of the coarser card, and the intake pressure is the same.
    """
    card = {**card, "ripple": 0.0, "points": max(card["points"], 100)}
    position, load = card_on(card, depth)
    finer = card_on({**card, "points": 2 * card["points"]}, depth)
    kw: dict[str, Any] = {
        "plunger_diameter": 1.75 * IN,
        "discharge_pressure": 14.0e6,
        **tubing_of(depth),
    }
    coarse, fine = answer(position, load, **kw), answer(*finer, **kw)
    assert isinstance(coarse, PumpCardReading)
    assert isinstance(fine, PumpCardReading)
    step = float(np.max(np.abs(np.diff(position, append=position[:1]))))
    scale = coarse.fluid_load
    assert fine.upstroke_load == pytest.approx(coarse.upstroke_load, abs=1e-9 * scale)
    assert fine.downstroke_load == pytest.approx(coarse.downstroke_load, abs=1e-9 * scale)
    assert fine.intake_pressure == pytest.approx(coarse.intake_pressure, abs=1e-6)
    assert abs(fine.gross_stroke - coarse.gross_stroke) < step
    assert abs(fine.net_stroke - coarse.net_stroke) < step
    assert abs(fine.fillage - coarse.fillage) < step / coarse.gross_stroke
    assert (
        fine.condition == coarse.condition
        or abs(coarse.fillage - 0.95) < step / coarse.gross_stroke
    )


EVEN_AT_THE_TOP: Final[dict[str, Any]] = {
    "points": 195, "gross": 1.0, "fillage": 0.5, "upper": 5.0e3, "lower": 0.0, "shape": 1.0,
    "phase": 0.9999999999999998, "ripple": 0.01,
}  # fmt: skip
"""A card that the weekly run found (issue #667): its top is between two points, which are at
one height but for the last bit."""


@settings(max_examples=100, deadline=None)
@given(
    card=CARDS,
    moved=st.floats(-50.0, 50.0),
    dead=st.floats(0.0, 1.0),
    part=st.floats(0.0, 0.2),
)
@example(card=EVEN_AT_THE_TOP, moved=2.0, dead=0.0, part=0.0)
def test_strokes_of_a_card_with_gas(
    card: dict[str, Any], moved: float, dead: float, part: float
) -> None:
    """Where the position is measured from does not matter; and with a distance ``d``
    between the valves the gas stroke is the part ``S_n/(S_n + d)`` of the gas of Eq. 4.19
    as it is written. The rest of that gas stays between the valves, and the liquid stroke
    is longer by it."""
    position, load = pumping_card(**{**card, "lower": 0.0, "upper": 15.0e3})
    kw: dict[str, Any] = {
        "plunger_diameter": 1.75 * IN,
        "discharge_pressure": 14.0e6,
        "gas_sg": 0.7,
        "pump_temperature": 330.0,
        "opening_load_fraction": part,
    }
    plain = answer(position, load, **kw)
    spaced = answer(position, load, min_valve_spacing=dead, **kw)
    assert isinstance(plain, PumpCardReading)
    assert isinstance(spaced, PumpCardReading)
    check_reading(plain)
    check_reading(spaced)
    assert plain.net_stroke == spaced.net_stroke
    net = plain.net_stroke
    if net > 0.0:
        stays = plain.gas_stroke * dead / (net + dead)
        rounding = 1e-12 * max(plain.gas_stroke, plain.gross_stroke)
        assert spaced.gas_stroke == pytest.approx(plain.gas_stroke - stays, abs=rounding)
        assert spaced.liquid_stroke - plain.liquid_stroke == pytest.approx(stays, abs=rounding)
    elsewhere = answer(position + moved, load, min_valve_spacing=dead, **kw)
    assert isinstance(elsewhere, PumpCardReading)
    for name in ("gross_stroke", "net_stroke", "liquid_stroke", "gas_stroke"):
        assert getattr(elsewhere, name) == pytest.approx(
            getattr(spaced, name), abs=1e-9 * (1.0 + abs(moved))
        )
    assert elsewhere.fluid_load == spaced.fluid_load


ELSEWHERE: Final = (0.0, 1e-3, 0.3, 1.0, -7.3, 50.0, 2000.0)
"""How much higher, m, a position is when it is measured from elsewhere. Each rounds the
positions of a card otherwise."""


def steps_of(step: float, gross: int = 20) -> np.ndarray:
    """A plunger at a constant speed: ``gross`` steps of ``step`` metres up, and as many down."""
    return step * np.concatenate([np.arange(gross + 1.0), np.arange(gross - 1.0, 0.0, -1.0)])


def on_and_off(loads: dict[int, float], gross: int = 20, off: int = 21) -> np.ndarray:
    """The loads of a card of :func:`steps_of`: 15 kN until the point ``off``, and none from
    it on, but for those of ``loads``."""
    load = np.zeros(2 * gross)
    load[1:off] = 15.0e3
    load[list(loads)] = list(loads.values())
    return load


@pytest.mark.parametrize("depth", [None, 2000.0])
@pytest.mark.parametrize("stroke", [1.0, 1.1, 1.3, 2.7, 5.9])
def test_the_first_of_two_points_at_the_top_is_the_top(stroke: float, depth: float | None) -> None:
    """Ten points of a harmonic motion, whose top and bottom are each between two points.

    The two at the top are at one height, and the first of them is the top, which is the
    last point of the rise. The one before it has risen 0.81 of the stroke, so the load of
    the top alone is the upper line. The next, of 14 kN, is a load of the fall. Of the two
    at the bottom the second is the bottom, from which the plunger rises. It closes the
    fall, so that the last tenth has both, over ways that are equal: half of it is reached
    at the lower of their loads, 100 N of 300 and 100. On tubing that is not anchored it
    is in the barrel that two points are at one height: the plunger is higher at the one
    with the larger load.
    """
    place = np.arange(10) + 5.5
    position = 0.5 * stroke * (1.0 - np.cos(2.0 * math.pi * place / 10))
    load = np.array([14e3, 7e3, 200.0, 0.0, 300.0, 100.0, 15.2e3, 14.9e3, 15.1e3, 15e3])
    kw = {**PLAIN, **tubing_of(depth)}
    if depth is not None:
        position += load * depth / (FREE.elastic_modulus * FREE.steel_area)
    for moved in ELSEWHERE:
        reading = quiet(position + moved, load, **kw)
        assert (reading.upstroke_load, reading.downstroke_load) == (15e3, 100.0)
        assert reading.gross_stroke == pytest.approx(stroke * math.cos(0.1 * math.pi), abs=1e-11)
    # The last bit of each of the four, set by hand: a cosine is not rounded alike everywhere.
    for bits in itertools.product((-1.0, 0.0, 1.0), repeat=4):
        uneven = position.copy()
        uneven[[9, 0, 4, 5]] += np.array(bits) * math.ulp(stroke)
        reading = quiet(uneven, load, **kw)
        assert (reading.upstroke_load, reading.downstroke_load) == (15e3, 100.0)


@pytest.mark.parametrize("step", [0.07, 0.1, 0.15, 0.3])
def test_points_at_the_limit_of_a_tenth_are_not_within_it(step: float) -> None:
    """Twenty steps up and twenty down: a tenth of the stroke is two steps.

    The point that is two steps below the top, or above the bottom, has a tenth of the
    stroke to go, and the last tenth is what is nearer. So each tenth has two points, which
    hold it over one step each, and half of that is reached at the lower of their loads:
    15.0 kN of 15.0 and 15.4, and none of none and 0.4. The points at the limits have 15.2
    and 0.2 kN, which would be the medians of three.
    """
    load = on_and_off({18: 15.2e3, 19: 15.4e3, 20: 15.0e3, 38: 200.0, 39: 400.0, 0: 0.0})
    for moved in ELSEWHERE:
        reading = quiet(steps_of(step) + moved, load, **PLAIN)
        assert (reading.upstroke_load, reading.downstroke_load) == (15.0e3, 0.0)


@pytest.mark.parametrize("step", [0.07, 0.1, 0.15, 0.3])
def test_limits_of_a_reading_are_met_wherever_the_position_is_measured_from(step: float) -> None:
    """What is at a limit is on one side of it, however its position is rounded.

    With the opening read at the first load of the fall on the lower line, a valve that is
    open one step below the top of twenty has a fillage of 0.95, and the pump is full. One
    that opens two steps above the bottom opens before the last tenth of the fall, and
    nothing is reported. A load of 10 kN there comes back before that tenth, and is. And of
    38 steps a tenth is four points of one step each: two loads of 13 kN beside a line of 6
    hold half of its way, and are the line, and so are two of −7 kN beside a line of none.
    Two of −7 kN in the middle of the fall are loads as the others, and leave no line.
    """
    at_once: dict[str, Any] = {**PLAIN, "opening_load_fraction": 0.0}
    for moved in ELSEWHERE:
        position = steps_of(step) + moved
        full = quiet(position, on_and_off({}), **at_once)
        assert full.fillage == pytest.approx(0.95, abs=1e-9)
        assert full.condition == "full_pump"
        late = quiet(position, on_and_off({}, off=38), **at_once)
        assert late.fillage == pytest.approx(0.1, abs=1e-9)
        assert late.condition == "gas_interference"
        with pytest.warns(SimulationWarning, match="above the middle of the two load lines again"):
            read_pump_card(position, on_and_off({38: 10e3}, off=30), **PLAIN)
        held = 0.4 * on_and_off({35: 32.5e3, 36: 32.5e3}, gross=38, off=39)
        assert quiet(steps_of(step, 38) + moved, held, **PLAIN).upstroke_load == 13e3
        held = 0.4 * on_and_off({74: -17.5e3, 75: -17.5e3}, gross=38, off=39)
        with pytest.warns(SimulationWarning, match="within the last tenth of the fall"):
            reading = read_pump_card(steps_of(step, 38) + moved, held, **PLAIN)
        assert reading.downstroke_load == -7e3
        held = 0.4 * on_and_off({57: -17.5e3, 58: -17.5e3}, gross=38, off=39)
        refused(steps_of(step, 38) + moved, held, "below the middle of its range, -500 N$")


def test_valve_that_opens_at_an_end_of_the_stroke_opens_at_it() -> None:
    """The net stroke is nothing, or all of the gross stroke, and not a last bit from it.

    A harmonic motion whose top and bottom are each between two points, with the last bit
    of each of the four set by hand. Where the load comes off at the last point of the
    fall the net stroke is nothing, and so are the gas and the liquid stroke, as the gas
    law has it for that one number only. Where it comes off between the two points of the
    top the fillage is 1.
    """
    gas: dict[str, Any] = {**PLAIN, "gas_sg": 0.7, "pump_temperature": 330.0}
    place = np.arange(10) + 5.5
    position = 1.0 - np.cos(2.0 * math.pi * place / 10)
    last, first = np.full(10, 15e3), np.where(place % 10.0 < 5.0, 15e3, 0.0)
    last[[4, 5]] = 0.0
    for bits in itertools.product((-1.0, 0.0, 1.0), repeat=4):
        uneven = position.copy()
        uneven[[9, 0, 4, 5]] += np.array(bits) * math.ulp(2.0)
        with pytest.warns(SimulationWarning, match="next to no area") as record:
            empty = read_pump_card(uneven, last, opening_load_fraction=0.0, **gas)
        assert len(record) == 1
        assert (empty.net_stroke, empty.gas_stroke, empty.liquid_stroke) == (0.0, 0.0, 0.0)
        full = quiet(uneven, first, opening_load_fraction=0.0, **gas)
        assert (full.net_stroke, full.fillage) == (full.gross_stroke, 1.0)
    # Measured from near the bottom of a long step, its end is rounded as its beginning is.
    last = on_and_off({}, off=40)
    for step, moved in itertools.product((0.07, 0.1, 0.15, 0.3), ELSEWHERE):
        with pytest.warns(SimulationWarning, match="next to no area"):
            empty = read_pump_card(steps_of(step) + moved, last, opening_load_fraction=0.0, **gas)
        assert (empty.net_stroke, empty.gas_stroke, empty.liquid_stroke) == (0.0, 0.0, 0.0)


def test_pump_that_holds_gas_alone_has_no_liquid_stroke() -> None:
    """A valve that opens a tenth of the way up, in a pump with room for that much gas.

    With no volume between the valves the gas law has the gas of this card longer than its
    net stroke, and with as much between them as the difference the two are one: the pump
    holds gas alone. Its liquid stroke is then nothing, which is a card that the gas law
    gives, and nothing is reported. With a centimetre less the law does not give it.
    """
    gas: dict[str, Any] = {**PLAIN, "opening_load_fraction": 0.0, "gas_sg": 0.7,
                           "pump_temperature": 330.0}  # fmt: skip
    load = on_and_off({}, off=38)
    for step in (0.07, 0.1, 0.15, 0.3):
        for moved in ELSEWHERE:
            position = steps_of(step) + moved
            with pytest.warns(SimulationWarning, match="the gas law does not give this card"):
                none = read_pump_card(position, load, **gas)
            room = none.gas_stroke - none.net_stroke
            alone = quiet(position, load, min_valve_spacing=room, **gas)
            assert (alone.gas_stroke, alone.liquid_stroke) == (alone.net_stroke, 0.0)
            with pytest.warns(SimulationWarning, match="the gas law does not give this card"):
                read_pump_card(position, load, min_valve_spacing=room - 0.01, **gas)


def test_ends_of_the_travel_are_those_of_every_point_at_them() -> None:
    """How far a card shows an end of the travel is told by each of two points at it.

    A card with two points at the top, one 20 mm above the point before it and one 70 mm
    above the point after it, and as many at the bottom: it shows the ends to 0.14 m. Read
    as one of tubing that stretches by 0.124 m, its stroke in the barrel is longer than its
    travel by that, which is less, and nothing is reported. With one of the two points
    alone, the one that the last bit makes the higher, it would show them to 0.09 m.
    """
    position = np.array(
        [0.0, 0.07, 0.3, 0.7, 1.2, 1.6, 1.98, 2.0, 2.0, 1.93, 1.5, 1.0, 0.5, 0.02, 0.0]
    )
    load = np.array([15e3] * 8 + [0.0] * 7)
    for bits in itertools.product((-1.0, 0.0, 1.0), repeat=4):
        uneven = position.copy()
        uneven[[0, 14, 7, 8]] += np.array(bits) * math.ulp(2.0)
        reading = quiet(uneven, load, **PLAIN, **tubing_of(2000.0))
        assert reading.gross_stroke - reading.plunger_travel == pytest.approx(0.124, abs=5e-4)


def test_card_of_two_strokes_begins_with_the_same_one() -> None:
    """Two strokes in one card, the second with 14 kN on the way up and not 15.

    They begin at one height, and their points are at the same heights. The one that
    comes first is then told by the loads, and it is the second. So it is where the last
    bit of a position says otherwise, and from whatever point the card is given.
    """
    position = np.tile(steps_of(0.1), 2)
    load = np.concatenate([on_and_off({}), on_and_off({}) * 14.0 / 15.0])
    for bits in itertools.product((-1.0, 0.0, 1.0), repeat=3):
        uneven = position.copy()
        uneven[[0, 1, 41]] += np.array(bits) * math.ulp(2.0)
        for begin in (0, 7, 40, 63):
            card = np.roll(uneven, -begin), np.roll(load, -begin)
            assert quiet(*card, **PLAIN).upstroke_load == pytest.approx(14e3, rel=1e-12)


def test_stroke_within_the_rounding_of_its_positions_is_refused() -> None:
    """A stroke of a few last bits of the positions is refused, and one of more is read.

    Four steps up and four down, a quarter of the stroke each. A tenth of 16 times the
    rounding is 1.6 times the rounding, and that of 8 times is within it. Of steps that
    are within it themselves, as those of a longer stroke of more steps, all the points
    are at one height.
    """
    load, rounding = on_and_off({}, gross=4, off=5), _ROUNDING * 1000.0
    for times in (1.0, 3.0, 5.0, 8.0, 9.0, 12.0, 15.0):
        refused(1000.0 + times * rounding * steps_of(0.25, 4), load, "does not move in the barrel")
    for times in (18.0, 20.0, 30.0, 50.0, 100.0, 1e3, 1e6):
        reading = quiet(1000.0 + times * rounding * steps_of(0.25, 4), load, **PLAIN)
        assert (reading.upstroke_load, reading.downstroke_load) == (15e3, 0.0)
    refused(1000.0 + 0.5 * rounding * steps_of(1.0, 40), on_and_off({}, 40, 41), "does not move")
    # In tubing that stretches by 0.8 m the positions in the barrel are the larger ones.
    with pytest.raises(InvalidInputError, match="does not move in the barrel"):
        read_pump_card(
            1e-14 * steps_of(0.05), 1e5 + 1e-14 * on_and_off({}), **PLAIN, **tubing_of(2000.0)
        )


@st.composite
def short_cards(draw: st.DrawFn) -> tuple[np.ndarray, np.ndarray]:
    """A card of 8 to 60 points at equal times, with loads of whole newtons.

    The plunger moves as a pumping unit moves it, or at a constant speed, or with a stand
    at each end. Its points fall evenly about the top or the bottom of the stroke, or on
    it, so that two of them are at one height but for the rounding, and at a constant speed
    many of them are at a tenth of the stroke.
    """
    points = draw(st.integers(8, 60))
    start = draw(st.integers(0, points - 1)) + draw(st.sampled_from([0.0, 0.5]))
    time = ((np.arange(points) + start) / points) % 1.0
    wave = np.cos(2.0 * math.pi * time)
    height = draw(
        st.sampled_from(
            [0.5 - 0.5 * wave, 1.0 - np.abs(1.0 - 2.0 * time), np.clip(0.5 - 0.65 * wave, 0.0, 1.0)]
        )
    )
    some = st.lists(st.integers(-2000, 2000), min_size=points, max_size=points)
    load = np.where(time < 0.5, 15.0e3, 0.0) + np.array(draw(some), dtype=float)
    return draw(st.floats(0.3, 6.0)) * height, load


@settings(max_examples=200, deadline=None)
@given(
    card=short_cards(),
    moved=st.floats(-2000.0, 2000.0),
    part=st.sampled_from([0.0, 0.02, 0.2]),
    depth=STRETCHING,
    spacing=st.one_of(st.none(), st.sampled_from([0.0, 0.3])),
)
def test_reading_does_not_depend_on_where_the_position_is_measured_from(
    card: tuple[np.ndarray, np.ndarray],
    moved: float,
    part: float,
    depth: float | None,
    spacing: float | None,
) -> None:
    """The same loads to the last bit, and the same strokes but for the rounding; the same
    condition, and the same things reported."""
    position, load = card
    kw: dict[str, Any] = {**PLAIN, "opening_load_fraction": part, **tubing_of(depth)}
    if spacing is not None:
        kw.update(gas_sg=0.7, pump_temperature=330.0, min_valve_spacing=spacing)
    said: list[list[str]] = []
    answers: list[PumpCardReading | None] = []
    for place in (position, position + moved):
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            try:
                answers.append(read_pump_card(place, load, **kw))
            except InvalidInputError:
                answers.append(None)
        said.append([re.sub(r"[-+.\de]*\d", "#", str(w.message)) for w in record])
    here, there = answers
    assert said[0] == said[1]
    assert (here is None) == (there is None)
    if here is None or there is None:
        return
    check_reading(here)
    check_reading(there)
    for name in ("upstroke_load", "downstroke_load", "condition", "intake_pressure"):
        assert getattr(there, name) == getattr(here, name)
    for name in ("gross_stroke", "net_stroke", "plunger_travel", "gas_stroke", "liquid_stroke"):
        assert getattr(there, name) == pytest.approx(
            getattr(here, name), abs=1e-9 * (1.0 + abs(moved)), nan_ok=True
        )


COARSE: Final[dict[str, Any]] = {
    "points": 60, "gross": 2.0, "fillage": 1.0, "upper": 5.0e3, "lower": 0.0, "shape": 1.0,
    "phase": 0.03515625, "ripple": 0.0,
}  # fmt: skip
"""A card of sixty points that Hypothesis found at 200 m, with nine thousand times the
examples of the test: its top is between two points, and it comes out 3 µm longer in the
barrel than the travel that its points show."""


@settings(max_examples=100, deadline=None)
@given(card=CARDS, depth=st.floats(200.0, 3000.0))
@example(card=COARSE, depth=200.0)
def test_card_of_tubing_that_stretches_is_shorter_in_the_barrel(
    card: dict[str, Any], depth: float
) -> None:
    """A card as it is seen from the ground, on tubing that follows its loads: referred to
    the barrel it has the stroke that it was made with, and the reading does not say that
    it came out longer than the travel of the plunger.

    It is shorter than the travel wherever the card shows the stretch of the tubing: where
    that stretch is more than the points of the card are apart at the two ends of the
    travel. A card of fewer points can come out longer by a small part of that distance,
    its points not being at the two ends of the travel: the example does, by 3 µm, where
    that distance, the two ends together, is 14 mm and the tubing stretches 4 mm.
    """
    position, load = card_on(card, depth)
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        reading = read_pump_card(
            position, load, plunger_diameter=1.75 * IN, discharge_pressure=14.0e6,
            **tubing_of(depth),
        )  # fmt: skip
    assert not [w for w in record if "longer than its travel" in str(w.message)]
    in_barrel = pumping_card(**card)[0]
    assert reading.gross_stroke == pytest.approx(float(np.ptp(in_barrel)), rel=1e-9)
    apart = apart_at_the_ends(position)
    if reading.tubing_stretch > apart:
        assert reading.gross_stroke < reading.plunger_travel
    if card == COARSE:
        assert reading.gross_stroke - reading.plunger_travel == pytest.approx(2.71e-6, rel=0.01)
        assert apart == pytest.approx(0.0136, abs=5e-5)
        assert reading.tubing_stretch == pytest.approx(0.0041, abs=5e-5)


# --------------------------------------------------------------------------- #
# The corners of a card
# --------------------------------------------------------------------------- #
PLAIN: Final[dict[str, Any]] = {"plunger_diameter": 1.75 * IN, "discharge_pressure": 12.0e6}
EIGHT: Final = (
    np.array([0.0, 0.0, 1.0, 2.0, 1.5, 1.0, 0.5, 0.25]),
    np.array([0.0, 18e3, 18e3, 18e3, 9e3, 0.0, 0.0, 0.0]),
)
"""The card of the example of the function: eight points, the valve open half of the way."""


def test_card_of_eight_points() -> None:
    """The fewest points of a card, and each number of its reading by hand."""
    reading = quiet(*EIGHT, **PLAIN)
    area = math.pi * (1.75 * IN) ** 2 / 4.0
    assert reading.gross_stroke == reading.plunger_travel == 2.0
    assert (reading.upstroke_load, reading.downstroke_load, reading.fluid_load) == (18e3, 0.0, 18e3)
    # The load is 2 % of the fluid load above the lower line 0.96 of the way from the
    # point at 9 kN and 1.5 m to the point at 1 m without a load.
    assert reading.net_stroke == pytest.approx(1.5 - 0.96 * 0.5, rel=1e-12)
    assert reading.fillage == pytest.approx(0.51, rel=1e-12)
    assert reading.intake_pressure == pytest.approx(12.0e6 - 18e3 / area, rel=1e-12)
    assert reading.fluid_load_ratio == pytest.approx(18e3 / (12.0e6 * area), rel=1e-12)
    assert reading.tubing_stretch == 0.0
    assert math.isnan(reading.gas_stroke)
    assert math.isnan(reading.liquid_stroke)
    assert reading.condition == "gas_interference"
    assert not reading.unaccounted_friction
    assert "fillage=0.51" in repr(reading)
    assert reading.to_dict()["condition"] == "gas_interference"


def test_reading_is_of_floats_whatever_the_card_is_made_of() -> None:
    """Lists, integers and single precision: the same reading, of floats of Python."""
    reading = quiet(*EIGHT, **PLAIN)
    position, load = EIGHT
    assert same(quiet(position.tolist(), load.astype(int).tolist(), **PLAIN), reading)
    assert same(quiet(position.astype(np.float32), load.astype(np.float32), **PLAIN), reading)
    assert same(quiet(tuple(position), load.astype(np.int64), **PLAIN), reading)
    for value in dataclasses.astuple(reading):
        assert type(value) in (float, str, bool)
    with pytest.raises(dataclasses.FrozenInstanceError):
        reading.fillage = 1.0  # type: ignore[misc]


def test_reading_is_compared_and_printed_by_its_values() -> None:
    """As the other results that hold no array: two readings of one card are equal, and
    the text of a reading names its class and each of its values.

    The readings are those of a card with its gas, each of whose values is a number.
    Without the gas the two strokes of the gas law are NaN, which is equal to nothing:
    from Python 3.13, which compares the values one by one, two such readings are not
    equal, as two results of the library with a NaN are not.
    """
    kw: dict[str, Any] = {**PLAIN, "gas_sg": 0.7, "pump_temperature": 330.0}
    reading, again = quiet(*EIGHT, **kw), quiet(*EIGHT, **kw)
    assert reading is not again
    assert reading == again
    assert hash(reading) == hash(again)
    assert reading != quiet(*EIGHT, **{**kw, "discharge_pressure": 13.0e6})
    assert repr(reading).startswith("PumpCardReading(gross_stroke=2.0, net_stroke=1.02")
    assert repr(reading).endswith("condition='gas_interference', unaccounted_friction=False)")


def test_card_is_not_changed() -> None:
    position, load = EIGHT[0].copy(), EIGHT[1].copy()
    quiet(position, load, tubing=FREE, pump_depth=1000.0, **PLAIN)
    assert np.array_equal(position, EIGHT[0])
    assert np.array_equal(load, EIGHT[1])


def test_valve_that_is_open_at_the_top_of_the_stroke_gives_a_full_pump() -> None:
    """The load is off at the first point of the way down: the net stroke is the gross one."""
    position = np.array([0.0, 0.0, 0.5, 1.0, 1.5, 1.9, 2.0, 1.0, 0.1])
    load = np.array([0.0, 10e3, 10e3, 10e3, 10e3, 10e3, 0.0, 0.0, 0.0])
    reading = quiet(position, load, **PLAIN)
    assert reading.net_stroke == reading.gross_stroke == 2.0
    assert reading.fillage == 1.0
    assert reading.condition == "full_pump"
    # And an ideal card, whose load comes off at the top between two points.
    square = quiet(*ideal_card(2.0, 2.0, 10e3, 0.0, points=20), **PLAIN)
    assert square.fillage == 1.0


def test_plunger_that_comes_to_its_lowest_position_twice() -> None:
    """Two points at the lowest position that the plunger leaves upward: the card begins
    at the same one of them wherever it is given from."""
    position = np.array([0.0, 0.3, 0.0, 1.0, 2.0, 2.0, 1.2, 0.6, 0.3, 0.1])
    load = np.array([1e3, 2e3, 9e3, 10e3, 10e3, 6e3, 0.0, 0.0, 0.0, 0.0])
    readings = [
        quiet(np.roll(position, k), np.roll(load, k), **PLAIN) for k in range(position.size)
    ]
    assert all(same(reading, readings[0]) for reading in readings)
    assert readings[0].gross_stroke == 2.0
    # Two cycles as one card: the same reading as one of them.
    one = quiet(*EIGHT, **PLAIN)
    two = quiet(np.tile(EIGHT[0], 2), np.tile(EIGHT[1], 2), **PLAIN)
    assert same(two, one)


@settings(max_examples=200, deadline=None)
@given(card=cards_of(st.integers(0, 2).map(float)))
def test_first_point_of_a_card_is_the_one_whose_card_comes_first(
    card: tuple[list[float], ...],
) -> None:
    """Among the lowest points that the plunger leaves upward, the card begins at the one
    whose card is the first in the order of its numbers, point by point: the definition,
    against the search that finds it in a few sorts."""
    position, load = np.array(card[0]), np.array(card[1])
    lowest = position.min()
    if position.max() == lowest:
        return
    leaves = [
        i
        for i in range(position.size)
        if position[i] == lowest and position[(i + 1) % position.size] > lowest
    ]

    def card_from(i: int) -> list[tuple[float, float]]:
        return list(zip(np.roll(position, -i).tolist(), np.roll(load, -i).tolist(), strict=True))

    first = min(leaves, key=card_from)
    x, f = _from_the_bottom(position, load)
    assert np.array_equal(x, np.roll(position, -first))
    assert np.array_equal(f, np.roll(load, -first))


def test_first_point_of_a_card_is_found_in_a_few_sorts(monkeypatch: pytest.MonkeyPatch) -> None:
    """A plunger that leaves its lowest position 2,048 times in a card of 4,096 points.

    The first point is found in thirteen sorts: one of the points themselves, and one
    for each of the twelve doublings of the number of points that are compared (4,096 is
    2 to the 12th). The 2,048 cards of 4,096 points are not compared with each other.
    """
    sorts = []
    lexsort = np.lexsort

    def counted(keys: Any) -> Any:
        sorts.append(len(keys))
        return lexsort(keys)

    monkeypatch.setattr(np, "lexsort", counted)
    position, load = np.tile([0.0, 1.0], 2048), np.tile([0.0, 5.0], 2048)
    x, f = _from_the_bottom(position, load)
    # Every card is the same one: they are compared to their last point.
    assert sorts == [2] * 13
    assert np.array_equal(x, position)
    assert np.array_equal(f, load)
    # One load that is not as the others: the card begins at the point before it.
    sorts.clear()
    load[1001] = 4.0
    x, f = _from_the_bottom(position, load)
    assert 2 <= len(sorts) <= 13
    assert np.array_equal(f, np.roll(load, -1000))
    # A card that comes to its lowest position once needs no sort.
    sorts.clear()
    _from_the_bottom(*EIGHT)
    assert sorts == []


@settings(max_examples=200, deadline=None)
@given(
    gross=st.floats(0.3, 6.0),
    fillage=st.floats(0.01, 1.0),
    spacing=st.floats(0.0, 2.0),
    ratio=st.floats(0.001, 0.999),
)
def test_gas_law_is_that_of_one_mixture_between_the_valves(
    gross: float, fillage: float, spacing: float, ratio: float
) -> None:
    """The chamber of the reading, written out: the liquid that it holds does not change
    from the top of the stroke to the opening of the valve, and its gas is there at
    ``ratio`` of its volume. The plunger displaces the part ``S_n/(S_n + d)`` of both.

    The gas at the opening does not depend on the distance between the valves: it is the
    gas stroke of Eq. 4.19, and with the distance the two liquid strokes differ by the
    part of it that stays there.
    """
    net = fillage * gross
    gas, liquid = _gas_and_liquid(gross, net, spacing, ratio)
    assert gas >= 0.0
    assert liquid <= net
    part = net / (net + spacing)
    liquid_held, gas_held = liquid / part, gas / part
    scale = 1e-9 * (gross + spacing + gas_held)
    assert liquid_held + gas_held == pytest.approx(net + spacing, abs=scale)
    assert gas_held == pytest.approx(ratio * (gross + spacing - liquid_held), abs=scale)
    plain_gas, plain_liquid = _gas_and_liquid(gross, net, 0.0, ratio)
    assert plain_gas == pytest.approx(gas_held, abs=scale)
    assert plain_gas == pytest.approx(ratio * (gross - net) / (1.0 - ratio), abs=scale)  # Eq. 4.19
    assert liquid - plain_liquid == pytest.approx(plain_gas * spacing / (net + spacing), abs=scale)


def test_gas_law_of_a_pump_that_displaces_nothing_and_of_a_gas_that_is_not_denser() -> None:
    """The two ends of the equation: no net stroke, and no compression to read."""
    assert _gas_and_liquid(2.0, 0.0, 0.0, 0.3) == (0.0, 0.0)
    assert _gas_and_liquid(2.0, 0.0, 0.5, 0.3) == (0.0, 0.0)
    for ratio in (1.0, 1.5, math.nan):
        gas, liquid = _gas_and_liquid(2.0, 1.0, 0.0, ratio)
        assert math.isnan(gas)
        assert math.isnan(liquid)
    # A pump full of liquid: the valve opens at the top, and all of the stroke is liquid.
    assert _gas_and_liquid(2.0, 2.0, 0.3, 0.2) == (0.0, 2.0)
    # However near the two densities are: the gas stroke is nothing, and not what the
    # rounding of ``1 − r`` leaves, which was 2 mm below zero for one card of 2.45 m.
    for ratio in (1.0 - 1e-9, 1.0 - 1e-13, float(np.nextafter(1.0, 0.0))):
        for spacing in (0.0, 0.3, 5.0):
            assert _gas_and_liquid(2.454, 2.454, spacing, ratio) == (0.0, 2.454)
    # A pump full of gas, which the compression brings to the ratio of the densities.
    gas, liquid = _gas_and_liquid(2.0, 0.6, 0.0, 0.3)
    assert liquid == pytest.approx(0.0, abs=1e-15)
    assert gas == pytest.approx(0.6)


# --------------------------------------------------------------------------- #
# What is reported
# --------------------------------------------------------------------------- #
def test_fluid_load_that_leaves_no_intake_pressure_is_reported() -> None:
    """A discharge pressure too low for the fluid load of the card: friction, or wrong data."""
    with pytest.warns(SimulationWarning, match="leaves an intake pressure of -") as record:
        reading = read_pump_card(
            *EIGHT, plunger_diameter=1.75 * IN, discharge_pressure=10.0e6, gas_sg=0.7,
            pump_temperature=330.0,
        )  # fmt: skip
    assert [w.filename for w in record] == [__file__]
    assert "1.16 of the largest" in str(record[0].message)
    assert reading.intake_pressure < 0.0
    assert reading.fluid_load_ratio == pytest.approx(1.16, abs=0.005)
    assert reading.unaccounted_friction
    assert reading.condition == "fluid_pound"
    assert math.isnan(reading.gas_stroke)
    assert math.isnan(reading.liquid_stroke)


def test_card_that_the_gas_law_cannot_give_is_reported() -> None:
    """A card whose valve opens lower than a pump full of gas would open it.

    The fluid load of the card leaves 6 MPa at the intake, under 12 MPa. Gas alone, taken
    in at 6 MPa, reaches the pressure of the reading with the plunger 0.9 m above the
    bottom of a stroke of 2 m, and this card opens the valve 0.6 m above it. The equations
    are followed all the same, to a liquid stroke that is negative.
    """
    area = math.pi * (1.75 * IN) ** 2 / 4.0
    card = ideal_card(2.0, 0.6, 6.0e6 * area, 0.0)
    with pytest.warns(SimulationWarning, match="the gas law does not give this card") as record:
        reading = read_pump_card(*card, gas_sg=0.7, pump_temperature=330.0, **PLAIN)
    assert [w.filename for w in record] == [__file__]
    said = str(record[0].message)
    assert "would open the travelling valve 0.9181 m above the bottom" in said
    assert "the card opens it at 0.628 m" in said
    assert reading.intake_pressure == pytest.approx(6.0e6)
    assert reading.liquid_stroke == pytest.approx(-0.536, abs=0.001)
    assert reading.gas_stroke == pytest.approx(1.164, abs=0.001)  # more than the net stroke
    # With 0.2 m between the valves, gas alone would open the valve lower, and still above
    # the opening of the card: the height that is printed is that of the chamber with them.
    with pytest.warns(SimulationWarning, match="the gas law does not give this card") as record:
        reading = read_pump_card(
            *card, gas_sg=0.7, pump_temperature=330.0, min_valve_spacing=0.2, **PLAIN
        )
    assert [w.filename for w in record] == [__file__]
    assert "would open the travelling valve 0.8099 m above the bottom" in str(record[0].message)
    assert reading.liquid_stroke == pytest.approx(-0.255, abs=0.001)
    # With enough room between the valves the same card is that of a pump that holds gas.
    spaced = quiet(*card, gas_sg=0.7, pump_temperature=330.0, min_valve_spacing=1.5, **PLAIN)
    assert 0.0 < spaced.liquid_stroke < spaced.net_stroke


def test_pump_that_displaces_nothing_has_no_gas_law_to_report() -> None:
    """A card whose load comes off at the bottom of the stroke only, read with nothing
    allowed above the lower load line: the net stroke is nothing, and so are the gas and
    the liquid stroke. That is not a card that the gas law cannot give, and the reading
    says only that the card has no area."""
    position = np.array([0.0, 0.5, 1.0, 1.5, 2.0, 1.5, 1.0, 0.5])
    load = np.array([0.0, 18e3, 18e3, 18e3, 18e3, 18e3, 18e3, 18e3])
    with pytest.warns(SimulationWarning) as record:
        reading = read_pump_card(
            position, load, gas_sg=0.7, pump_temperature=330.0, opening_load_fraction=0.0,
            **PLAIN,
        )  # fmt: skip
    assert [w.filename for w in record] == [__file__]
    assert str(record[0].message).startswith("the pump card has next to no area")
    assert (reading.net_stroke, reading.gas_stroke, reading.liquid_stroke) == (0.0, 0.0, 0.0)


def test_z_factor_that_is_not_found_leaves_the_gas_and_the_liquid_stroke_out() -> None:
    """Under 990 MPa the z-factor of the gas is not found: the correlation says so, and
    the reading that it gives neither of the two strokes of the gas law."""
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        reading = read_pump_card(
            *EIGHT, plunger_diameter=1.75 * IN, discharge_pressure=0.99e9, gas_sg=0.7,
            pump_temperature=330.0,
        )  # fmt: skip
    assert [w.category for w in record] == [
        CorrelationRangeWarning,
        ConvergenceWarning,
        SimulationWarning,
    ]
    assert [w.filename for w in record] == [__file__] * 3
    assert "z-factor did not converge" in str(record[1].message)
    said = str(record[2].message)
    assert said.startswith(
        "the gas and the liquid stroke are not given: the z-factor of the gas was not found"
    )
    assert "(it came out as nan and nan)" in said
    assert math.isnan(reading.gas_stroke)
    assert math.isnan(reading.liquid_stroke)
    # The rest of the reading does not need the gas.
    area = math.pi * (1.75 * IN) ** 2 / 4.0
    assert reading.intake_pressure == pytest.approx(0.99e9 - 18e3 / area, rel=1e-12)
    assert reading.fillage == pytest.approx(0.51, rel=1e-12)
    # One of the two is enough: a fluid load that leaves 500 MPa at the intake, where the
    # z-factor is found, under the 990 MPa at which it is not.
    position, load = ideal_card(2.0, 1.0, 0.49e9 * area, 0.0)
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        reading = read_pump_card(
            position, load, plunger_diameter=1.75 * IN, discharge_pressure=0.99e9, gas_sg=0.7,
            pump_temperature=330.0,
        )  # fmt: skip
    assert [w.category for w in record][1:] == [ConvergenceWarning, SimulationWarning]
    assert [w.filename for w in record] == [__file__] * 3
    said = str(record[2].message)
    assert "the z-factor of the gas was not found" in said
    assert "(it came out as 7.044 and nan)" in said
    assert reading.intake_pressure == pytest.approx(0.5e9, rel=1e-12)
    assert math.isnan(reading.gas_stroke)
    assert math.isnan(reading.liquid_stroke)


def test_card_with_next_to_no_fluid_load_has_no_gas_law_to_read() -> None:
    """Loads of a tenth of a piconewton under 12 MPa: the intake pressure that they leave
    is the discharge pressure to its last bit, the gas is as dense at the one as at the
    other, and the gas law has nothing to divide by."""
    position, load = EIGHT
    with pytest.warns(SimulationWarning, match="the gas law needs a gas that is denser") as record:
        reading = read_pump_card(
            position, 1e-17 * load, gas_sg=0.7, pump_temperature=330.0, **PLAIN
        )
    assert [w.filename for w in record] == [__file__]
    assert "is 1 of its density" in str(record[0].message)
    assert reading.intake_pressure == 12.0e6
    assert math.isnan(reading.gas_stroke)
    assert math.isnan(reading.liquid_stroke)
    assert reading.fillage == pytest.approx(0.51, rel=1e-12)


def test_load_that_comes_back_after_the_opening_of_the_valve_is_reported() -> None:
    """One load of the fall at the lower line, before the valve opens, is read as its opening.

    A card of 200 points whose valve opens half of the way down. With one load of the
    fall set to the lower line, 1.89 m above the bottom of the stroke of 2 m, the net
    stroke is read there: a fillage of 0.946 where the card has 0.503. The loads that
    follow that point are above the middle of the two load lines again, and the reading
    says so, as it does where one load alone follows above the middle, after a point 1.25
    m up. Where the loads that follow are below it already, as after a point 1.19 m up,
    the point is read as the opening and nothing is said: the fillage is 0.594.
    """
    position, load = pumping_card(
        points=200, gross=2.0, fillage=0.5, upper=18e3, lower=0.0, shape=3.0, phase=0.0
    )
    assert quiet(position, load, **PLAIN).fillage == pytest.approx(0.503, abs=5e-4)
    early, late = load.copy(), load.copy()
    assert position[115] == pytest.approx(1.891, abs=5e-4)
    assert position[144] == pytest.approx(1.187, abs=5e-4)
    assert load[116] > 9e3 > load[145] > 0.02 * 18e3
    early[115] = late[144] = 0.0
    with pytest.warns(SimulationWarning, match="above the middle of the two load lines") as record:
        reading = read_pump_card(position, early, **PLAIN)
    assert [w.filename for w in record] == [__file__]
    said = str(record[0].message)
    assert said.startswith(
        "after the point that was read as the opening of the travelling valve, 1.891 m above"
    )
    assert "above the middle of the two load lines again, 9000 N" in said
    assert reading.fillage == pytest.approx(0.946, abs=5e-4)
    assert quiet(position, late, **PLAIN).fillage == pytest.approx(0.594, abs=5e-4)
    one_more = load.copy()
    assert load[143] > 9e3 > load[144]
    one_more[142] = 0.0
    with pytest.warns(SimulationWarning, match="above the middle of the two load lines") as record:
        reading = read_pump_card(position, one_more, **PLAIN)
    assert [w.filename for w in record] == [__file__]
    assert reading.fillage == pytest.approx(0.625, abs=5e-4)
    # A valve that is read as open above the middle, with nine tenths of the fluid load
    # still on the rods: the loads that follow the opening on their way to the middle have
    # not come back, and the one that is above the load of the opening again has.
    high = quiet(position, load, opening_load_fraction=0.9, **PLAIN)
    assert high.fillage == pytest.approx(0.768, abs=5e-4)
    with pytest.warns(SimulationWarning, match="above the middle of the two load lines") as record:
        read_pump_card(position, early, opening_load_fraction=0.9, **PLAIN)
    assert [w.filename for w in record] == [__file__]


def test_load_that_comes_back_is_looked_for_down_to_the_last_tenth_of_the_fall() -> None:
    """Where the search for a load that comes back ends, and what it compares.

    The card of 200 points whose valve opens half of the way down, with one load of the
    fall changed. Its point 179 is 0.105 of the stroke above the bottom, and its point 180
    is 0.095 above it, within the last tenth of the fall, where the lower load line is
    read: the fluid load at the one is reported, and at the other it is not, the reading
    being that of the card as it was. The load has to be above the middle of the two load
    lines, 9,000 N: that load itself is not. The middle is that of the two lines, and not
    that of the loads of the card, which one load of 30 kN on the way up puts at 15 kN;
    and it is printed with the lower line in it, as 5,000 N for the lines of 14 and −4 kN.
    """
    position, load = pumping_card(
        points=200, gross=2.0, fillage=0.5, upper=18e3, lower=0.0, shape=3.0, phase=0.0
    )
    plain = quiet(position, load, **PLAIN)
    assert position[179] / 2.0 == pytest.approx(0.105, abs=5e-4)
    assert position[180] / 2.0 == pytest.approx(0.095, abs=5e-4)

    def with_load(index: int, value: float, card: np.ndarray = load) -> np.ndarray:
        changed = card.copy()
        changed[index] = value
        return changed

    with pytest.warns(SimulationWarning, match="above the middle of the two load lines") as record:
        reading = read_pump_card(position, with_load(179, 18e3), **PLAIN)
    assert [w.filename for w in record] == [__file__]
    assert same(reading, plain)
    assert same(quiet(position, with_load(180, 18e3), **PLAIN), plain)
    # The middle of the two load lines itself, and the next number above it.
    assert (plain.upstroke_load, plain.downstroke_load) == (18e3, 0.0)
    assert same(quiet(position, with_load(175, 9000.0), **PLAIN), plain)
    with pytest.warns(SimulationWarning, match="above the middle of the two load lines") as record:
        read_pump_card(position, with_load(175, float(np.nextafter(9000.0, math.inf))), **PLAIN)
    assert [w.filename for w in record] == [__file__]
    # One load of 30 kN on the way up, 0.095 of the stroke above the bottom: the middle of
    # the loads of the card is 15 kN, and a load of 12 kN on the way down is above the
    # middle of the two lines all the same.
    spiked = with_load(20, 30e3)
    assert same(quiet(position, spiked, **PLAIN), plain)
    with pytest.warns(SimulationWarning, match="above the middle of the two load lines") as record:
        read_pump_card(position, with_load(175, 12e3, spiked), **PLAIN)
    assert [w.filename for w in record] == [__file__]
    assert "above the middle of the two load lines again, 9000 N" in str(record[0].message)
    # The same card 4 kN lower: lines of 14 and -4 kN, whose middle is 5 kN.
    with pytest.warns(SimulationWarning, match="above the middle of the two load lines") as record:
        read_pump_card(position, with_load(175, 14e3, load - 4e3), **PLAIN)
    assert [w.filename for w in record] == [__file__]
    assert "above the middle of the two load lines again, 5000 N" in str(record[0].message)


def test_load_that_is_taken_up_at_the_bottom_of_the_stroke_is_not_one_that_comes_back() -> None:
    """The plunger is held at the bottom while the rods take up the load: the points of a
    card that are there, with part of the load, are within the last tenth of the fall,
    where the lower load line is read, and are not loads that come back."""
    position = np.array([0.0, 0.0, 0.0, 1.0, 2.0, 1.5, 1.0, 0.5, 0.25])
    load = np.array([0.0, 12e3, 18e3, 18e3, 18e3, 9e3, 0.0, 0.0, 0.0])
    assert same(quiet(position, load, **PLAIN), quiet(*EIGHT, **PLAIN))


def test_stroke_that_is_longer_in_the_barrel_than_the_travel_is_reported() -> None:
    """The card of a full pump in anchored tubing, read with tubing that is not anchored.

    The card of the run of 1,500 m, of 400 points. Referred to a barrel that follows the
    load, it comes out 6 cm longer than the travel of the plunger, where the distances
    between its points at the two ends of that travel add to 2 mm: the reading says so.
    The card of a pump that is not full comes out shorter, and nothing is said of it. Nor
    of a card of tubing that does stretch, of sixty points, which comes out 14 µm longer
    where those distances add to 50 mm; nor of a card that comes out one bit longer.
    """
    result = simulated("water", True, 3.0e6, 1.0)
    kw: dict[str, Any] = {"tubing": FREE, "pump_depth": RODS.length, **PLAIN}
    with pytest.warns(SimulationWarning, match="longer than its travel") as record:
        reading = read_pump_card(result.pump_position, result.pump_load, **kw)
    assert [w.filename for w in record] == [__file__]
    assert str(record[0].message).startswith(
        "the stroke of the plunger in the barrel, 2.457 m, comes out 0.0631 m longer than its "
        "travel, 2.394 m, which is more than the points of the card are apart at the two ends "
        "of the travel, 0.00182 m: "
    )
    assert reading.gross_stroke - reading.plunger_travel == pytest.approx(0.063, abs=0.001)
    assert apart_at_the_ends(result.pump_position) == pytest.approx(0.00182, abs=5e-6)
    # A pump that is not full, in anchored tubing: its card is shorter in that barrel.
    partial = simulated("water", True, 0.3e6, 0.5)
    shorter = quiet(partial.pump_position, partial.pump_load, **kw)
    assert shorter.plunger_travel - shorter.gross_stroke == pytest.approx(0.056, abs=0.001)
    # Tubing that does stretch, at 200 m, and a card of sixty points whose top is between
    # two of them.
    coarse = {**COARSE, "gross": 6.0, "phase": 1.0 / 240.0}
    position, load = card_on(coarse, 200.0)
    few = quiet(position, load, **tubing_of(200.0), **PLAIN)
    assert few.gross_stroke - few.plunger_travel == pytest.approx(14.2e-6, abs=0.05e-6)
    assert apart_at_the_ends(position) == pytest.approx(0.0496, abs=5e-5)
    # One bit longer, of a card that begins 0.3 m above the zero of its positions.
    rounded = quiet(EIGHT[0] + 0.3, EIGHT[1], tubing=FREE, pump_depth=1000.0, **PLAIN)
    assert 0.0 < rounded.gross_stroke - rounded.plunger_travel < 1e-15


def test_longer_stroke_is_reported_from_what_the_points_are_apart_at_the_ends() -> None:
    """The limit of the report, on a card of straight lines of a full pump in anchored tubing.

    The card is 2 m long with 200 points to a side, 2/199 m apart at each end of the
    travel. Read with tubing that is not anchored it comes out longer by the stretch of
    that tubing under its fluid load, which grows with the depth of the pump. The two
    distances together are that stretch at 270 m: with the pump a thousandth deeper the
    reading says that the stroke came out longer, and with it a thousandth less deep it
    does not.
    """
    position, load = ideal_card(2.0, 2.0, 18e3, 0.0)
    apart = apart_at_the_ends(position)
    assert apart == pytest.approx(4.0 / 199.0, rel=1e-12)
    depth = apart * FREE.elastic_modulus * FREE.steel_area / 18e3
    assert depth == pytest.approx(270.03, abs=0.005)
    less_deep = quiet(position, load, tubing=FREE, pump_depth=0.999 * depth, **PLAIN)
    longer = less_deep.gross_stroke - less_deep.plunger_travel
    assert longer == pytest.approx(0.999 * apart, rel=1e-9)
    assert less_deep.tubing_stretch == pytest.approx(0.999 * apart, rel=1e-9)
    with pytest.warns(SimulationWarning, match="longer than its travel") as record:
        deeper = read_pump_card(position, load, tubing=FREE, pump_depth=1.001 * depth, **PLAIN)
    assert [w.filename for w in record] == [__file__]
    assert deeper.gross_stroke - deeper.plunger_travel == pytest.approx(1.001 * apart, rel=1e-9)
    # The same from whatever point the card is given, and with its points in two cycles.
    for card in (
        (np.roll(position, 301), np.roll(load, 301)),
        (np.tile(position, 2), np.tile(load, 2)),
    ):
        assert same(quiet(*card, tubing=FREE, pump_depth=0.999 * depth, **PLAIN), less_deep)
        with pytest.warns(SimulationWarning, match="longer than its travel") as record:
            read_pump_card(*card, tubing=FREE, pump_depth=1.001 * depth, **PLAIN)
        assert [w.filename for w in record] == [__file__]


@pytest.mark.parametrize(
    ("phase", "farther", "unsaid_at", "unsaid", "said_at", "said"),
    [
        (0.002, 1, 1414.0, 4.741e-3, 1440.0, 6.676e-3),
        (0.998, -1, 1430.0, 4.691e-3, 1460.0, 6.698e-3),
    ],
    ids=["the farther point after each end", "the farther point before each end"],
)
def test_longer_stroke_does_not_depend_on_where_the_card_begins(
    phase: float, farther: int, unsaid_at: float, unsaid: float, said_at: float, said: float
) -> None:
    """The points next to an end of the travel are those of a closed card: the point
    before its first is its last, and the point after its last is its first.

    A card of a hundred points sampled in time, with one point at each end of its travel,
    1.2 mm from the point on one side of it and 2.8 mm from the point on the other: its
    points are 5.5 mm apart at the two ends. Read with tubing that is not anchored at
    1,414 m, the first card comes out 4.7 mm longer than its travel and nothing is said,
    from whichever of its hundred points the card is given: also where its highest
    point, or its lowest, is the last of the card and the farther point next to it the
    first. At 1,440 m it comes out 6.7 mm longer, and the reading says so from each of
    them. The second card is the first one begun a little earlier in its cycle, with
    the farther point before each end: also where an end is the first point of the card
    and the farther point next to it the last. Were the first and the last point of a
    card not next to each other, that distance would be 3.9 mm from two of the hundred
    beginnings, and the less deep card reported from those alone (the third pass of the
    review of the pull request of issue #111).
    """
    position, load = pumping_card(
        points=100, gross=2.0, fillage=1.0, upper=18e3, lower=0.0, shape=1.0, phase=phase
    )
    top, bottom = int(np.argmax(position)), int(np.argmin(position))
    assert (top, bottom) == (50, 0)
    assert np.sum(position == position[top]) == np.sum(position == position[bottom]) == 1
    for end in (top, bottom):
        assert abs(position[end] - position[end - farther]) == pytest.approx(1.184e-3, abs=5e-7)
        assert abs(position[end] - position[end + farther]) == pytest.approx(2.762e-3, abs=5e-7)
    assert apart_at_the_ends(position) == pytest.approx(5.524e-3, abs=5e-7)
    kw: dict[str, Any] = {"tubing": FREE, **PLAIN}
    first = quiet(position, load, pump_depth=unsaid_at, **kw)
    assert first.gross_stroke - first.plunger_travel == pytest.approx(unsaid, abs=5e-7)
    for begun in range(position.size):
        card = (np.roll(position, begun), np.roll(load, begun))
        assert same(quiet(*card, pump_depth=unsaid_at, **kw), first)
        with pytest.warns(SimulationWarning, match="longer than its travel") as record:
            deeper = read_pump_card(*card, pump_depth=said_at, **kw)
        assert [w.filename for w in record] == [__file__]
        assert deeper.gross_stroke - deeper.plunger_travel == pytest.approx(said, abs=5e-7)


def test_card_of_few_points_can_come_out_longer_with_nothing_said() -> None:
    """The fewer the points of a card, the farther they are apart, and the less of the sign.

    The card of the run of 1,500 m, of a full pump in anchored tubing, read with tubing
    that is not anchored. With its 400 points it comes out 63 mm longer than its travel,
    and with every fourth of them 58 to 64 mm, from whichever of the four the count
    begins: the reading says so each time. With every tenth point, forty of them, it
    comes out 54 to 65 mm longer from each of the ten points at which the count can
    begin, and the reading says so from seven of them. From the three others the
    distances between its points at the two ends of the travel add to 104, 85 and 67 mm,
    more than it comes out longer, and nothing is said (the third pass of the review of
    the pull request of issue #111).
    """
    result = simulated("water", True, 3.0e6, 1.0)
    assert result.pump_position.size == 400
    kw: dict[str, Any] = {"tubing": FREE, "pump_depth": RODS.length, **PLAIN}
    longer: dict[int, list[float]] = {4: [], 10: []}
    apart: dict[int, list[float]] = {4: [], 10: []}
    said: dict[int, list[bool]] = {4: [], 10: []}
    for step in (4, 10):
        for begun in range(step):
            position, load = result.pump_position[begun::step], result.pump_load[begun::step]
            with warnings.catch_warnings(record=True) as record:
                warnings.simplefilter("always")
                reading = read_pump_card(position, load, **kw)
            assert reading.condition == "full_pump"
            assert [w.filename for w in record] == [__file__] * len(record)
            messages = [str(w.message) for w in record]
            assert all("longer than its travel" in message for message in messages)
            longer[step].append(reading.gross_stroke - reading.plunger_travel)
            apart[step].append(apart_at_the_ends(position))
            said[step].append(bool(messages))
            assert said[step][-1] == (longer[step][-1] > apart[step][-1])
    assert said[4] == [True] * 4
    assert (min(longer[4]), max(longer[4])) == pytest.approx((0.0582, 0.0635), abs=1e-4)
    assert said[10] == [True, True, False, False, False, True, True, True, True, True]
    assert (min(longer[10]), max(longer[10])) == pytest.approx((0.0542, 0.0649), abs=1e-4)
    unsaid = [a for a, told in zip(apart[10], said[10], strict=True) if not told]
    assert unsaid == pytest.approx([0.1041, 0.0851, 0.0673], abs=1e-4)


def test_card_of_anchored_tubing_at_a_small_depth_does_not_come_out_longer() -> None:
    """Where that sign is missing: full pumps of water in anchored tubing, at three depths.

    The whole card of each run, of 1,500 points, read with tubing that is not anchored. At
    800 m it comes out 5 mm longer than the travel, and the reading says so. At 300 m it
    comes out 0.4 mm shorter and at 500 m too, where that tubing would stretch 2 and 6 mm:
    nothing is said. The card of the run at 300 m is at its top with the fluid load still
    on the rods, in that barrel as on the card as it was given.
    """
    motion = SurfaceMotion(stroke_length=2.0, strokes_per_minute=8.0)
    pump = Pump(plunger_diameter=1.0625 * IN, dead_space=0.3)
    longer: dict[float, float] = {}
    stretch: dict[float, float] = {}
    for depth in (300.0, 500.0, 800.0):
        rods = RodString(
            (RodSection(length=depth, diameter=0.75 * IN),), polished_rod_diameter=1.25 * IN
        )
        result = simulate(
            rods, ANCHORED, pump, motion, WATER, intake_pressure=0.5e6, wellhead_pressure=0.3e6,
            pump_temperature=320.0, surface_temperature=300.0, damping_viscosity=0.001,
        )  # fmt: skip
        assert (result.status, result.pump_position.size) == ("ok", 1500)
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            reading = read_pump_card(
                result.pump_position, result.pump_load, plunger_diameter=pump.plunger_diameter,
                discharge_pressure=result.discharge_pressure, tubing=FREE, pump_depth=depth,
            )  # fmt: skip
        assert reading.condition == "full_pump"
        assert [w.filename for w in record] == [__file__] * len(record)
        said = ["longer than its travel" in str(w.message) for w in record]
        assert said == ([True] if depth == 800.0 else [])
        longer[depth] = reading.gross_stroke - reading.plunger_travel
        stretch[depth] = reading.tubing_stretch
        if depth == 300.0:
            top = int(np.argmax(result.pump_position))
            in_barrel = result.pump_position - result.pump_load * depth / (
                FREE.elastic_modulus * FREE.steel_area
            )
            assert int(np.argmax(in_barrel)) == top
            assert result.pump_load[top] == pytest.approx(reading.upstroke_load, rel=1e-3)
    assert longer[300.0] == pytest.approx(-0.45e-3, abs=0.01e-3)
    assert longer[500.0] == pytest.approx(-0.44e-3, abs=0.01e-3)
    assert longer[800.0] == pytest.approx(5.19e-3, abs=0.01e-3)
    assert stretch[300.0] == pytest.approx(2.08e-3, abs=0.01e-3)
    assert stretch[500.0] == pytest.approx(5.94e-3, abs=0.01e-3)


def test_valve_that_opens_where_the_lower_line_is_read_is_reported() -> None:
    """A pump that takes in next to nothing: the valve opens in the last tenth of the fall.

    The lower load line is read there, on the loads of the compression: of this card,
    whose valve opens 2 cm above the bottom of a stroke of 2 m, it is read 0.7 kN too
    high, and the intake pressure 0.47 MPa too high.
    """
    card = ideal_card(2.0, 0.02, 18e3, 0.0, points=400)
    with pytest.warns(SimulationWarning, match="within the last tenth of the fall") as record:
        reading = read_pump_card(*card, **PLAIN)
    assert [w.filename for w in record] == [__file__]
    assert "opens 0.0687 of the stroke above its bottom" in str(record[0].message)
    assert reading.downstroke_load == pytest.approx(0.72e3, abs=0.01e3)
    area = math.pi * (1.75 * IN) ** 2 / 4.0
    assert reading.intake_pressure - (12.0e6 - 18e3 / area) == pytest.approx(0.47e6, abs=0.01e6)
    # From a tenth of the stroke up, nothing is said.
    assert quiet(*ideal_card(2.0, 0.2, 18e3, 0.0, points=400), **PLAIN).fillage > 0.1


def test_card_without_an_area_is_reported() -> None:
    """The card of a gas-locked run of the simulator: neither valve opens, and the load
    goes up and down one curve.

    What is read of such a card is not a fluid load: the intake pressure is read as 4.2
    MPa where the run has 0.8 MPa. The work of the card is a millionth of the rectangle
    of its ranges, of either sign.
    """
    result = simulated("some gas", True, 0.8e6, 0.3)
    assert result.status == "not_pumping"
    assert abs(area_part(result.pump_position, result.pump_load)) < 2e-6
    with pytest.warns(SimulationWarning, match="the pump card has next to no area") as record:
        reading = read_pump_card(
            result.pump_position, result.pump_load, plunger_diameter=PUMP.plunger_diameter,
            discharge_pressure=DISCHARGE,
        )  # fmt: skip
    assert [w.filename for w in record] == [__file__]
    assert "whose valves do not open (a gas lock), or of one that delivers next to nothing" in str(
        record[0].message
    )
    assert reading.fillage < 0.1
    assert reading.intake_pressure == pytest.approx(4.2e6, abs=0.1e6)
    # A card that is one line, up and down: no area at all.
    line = np.array([0.0, 1.0, 2.0, 3.0, 4.0, 3.0, 2.0, 1.0])
    with pytest.warns(SimulationWarning, match="its work over the cycle is 0 of") as record:
        reading = read_pump_card(line, 1e3 * line, **PLAIN)
    assert [w.filename for w in record] == [__file__]
    assert reading.fillage == pytest.approx(0.02)


def test_card_is_one_without_an_area_below_a_thousandth_of_its_rectangle() -> None:
    """The limit of that report, and of the refusal of a card that gives work to the rods.

    A card of eight points on one line, whose three loads of the way up are raised or
    lowered by a few newtons: its work is three times that many joules, in a rectangle of 4
    m by 4,000 N. With 0.0009 of the rectangle the card is one without an area, of either
    sign. With 0.0011 of it the card is read as any other, and this one is that of a valve
    that opens in the last tenth of the fall; with 0.0011 of it given to the rods, the
    card is refused.
    """
    line = np.array([0.0, 1.0, 2.0, 3.0, 4.0, 3.0, 2.0, 1.0])

    def card(raised: float) -> tuple[np.ndarray, np.ndarray]:
        load = 1e3 * line
        load[1:4] += raised
        return line, load

    assert area_part(*card(4.8)) == pytest.approx(0.0009, rel=1e-9)
    assert area_part(*card(5.9)) == pytest.approx(0.0011, abs=1e-5)
    for raised, part in ((4.8, "0.0009"), (-4.8, "-0.0009")):
        with pytest.warns(SimulationWarning, match="the pump card has next to no area") as record:
            read_pump_card(*card(raised), **PLAIN)
        assert [w.filename for w in record] == [__file__]
        assert f"its work over the cycle is {part} of the rectangle" in str(record[0].message)
    with pytest.warns(SimulationWarning, match="within the last tenth of the fall") as record:
        read_pump_card(*card(5.9), **PLAIN)
    assert [w.filename for w in record] == [__file__]
    refused(*card(-5.9), "the pump card gives work to the rods")


def test_card_of_a_pump_that_delivers_next_to_nothing_is_reported_as_one_without_an_area() -> None:
    """A run that pumps, and whose card has less area than the limit of the warning.

    A pump of 1.25 in at 2,500 m with 0.11 MPa at its intake, simulated with a
    ``fillage`` of 0.086: the run ends as one that pumps, and delivers 9 litres a day.
    Its card has 0.0005 of the rectangle of its ranges, where the forty runs that these
    tests read with their data have 0.18 or more, and it is reported with the cards of
    the pumps whose valves do not open. What is read from it is not the run either: an
    intake pressure of 11 MPa.
    """
    rods = RodString(
        (RodSection(length=2500.0, diameter=0.875 * IN),), polished_rod_diameter=1.25 * IN
    )
    pump = Pump(plunger_diameter=1.25 * IN, dead_space=0.65)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        result = simulate(
            rods, ANCHORED, pump, MOTION, WATER, intake_pressure=0.11e6, wellhead_pressure=0.5e6,
            pump_temperature=340.0, surface_temperature=300.0, damping_viscosity=0.001,
            fillage=0.086,
        )  # fmt: skip
    assert result.status == "ok"
    assert result.liquid_rate * 86400.0e3 == pytest.approx(8.6, abs=0.9)  # litres a day
    assert area_part(result.pump_position, result.pump_load) == pytest.approx(5.3e-4, abs=1e-4)
    with pytest.warns(SimulationWarning, match="the pump card has next to no area") as record:
        reading = read_pump_card(
            result.pump_position, result.pump_load, plunger_diameter=pump.plunger_diameter,
            discharge_pressure=result.discharge_pressure,
        )  # fmt: skip
    assert [w.filename for w in record] == [__file__]
    assert "its work over the cycle is 0.00053 of the rectangle" in str(record[0].message)
    assert reading.intake_pressure == pytest.approx(10.7e6, abs=0.5e6)


@pytest.mark.parametrize(
    ("kw", "category", "said"),
    [
        ({"discharge_pressure": 1740.0}, UnitsWarning, "discharge_pressure = 1740 Pa"),
        ({"gas_sg": 0.7, "pump_temperature": 60.0}, UnitsWarning, "pump_temperature = 60 K"),
    ],
)
def test_value_in_another_unit_is_reported(
    kw: dict[str, Any], category: type[Warning], said: str
) -> None:
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        read_pump_card(*EIGHT, **{**PLAIN, **kw})
    units_warnings = [w for w in record if issubclass(w.category, category)]
    assert [w.filename for w in units_warnings] == [__file__]
    assert said in str(units_warnings[0].message)
    assert all(issubclass(w.category, RodliftWarning) for w in record)
    assert all(w.filename == __file__ for w in record)


def test_gas_outside_the_range_of_its_deviation_factor_is_reported_once() -> None:
    """A heavy gas at a low temperature: the correlation says so, once for the two
    pressures at which the reading evaluates it."""
    with pytest.warns(CorrelationRangeWarning, match="Tpr <= 1.022") as record:
        reading = read_pump_card(
            *ideal_card(2.0, 1.95, 12e3, 0.0), gas_sg=1.5, pump_temperature=300.0, **PLAIN
        )
    assert [w.filename for w in record] == [__file__]
    assert 0.0 < reading.liquid_stroke < reading.net_stroke


# --------------------------------------------------------------------------- #
# Loads far beyond a load line
# --------------------------------------------------------------------------- #
LEFT_OUT: Final = "which leaves out, at each end, the loads that are held over less than half"
"""Words of the report of load lines that were read without the ends of the range of the loads."""
DRAWN: Final[dict[str, Any]] = {"plunger_diameter": 1.75 * IN, "discharge_pressure": 11.0e6}


def drawn_card(points: int = 400) -> tuple[np.ndarray, np.ndarray, float]:
    """The card of issue #522, a full pump drawn by hand, and its fluid load.

    The plunger moves as a cosine over 2 m. The load is on the upper line on the way up
    and on the lower one on the way down, and changes over 3 % of the stroke at each end.
    The plunger is one of 1.75 in under 11 MPa, and the pump takes in at 6 MPa.
    """
    fluid_load = math.pi * (1.75 * IN) ** 2 / 4.0 * (11.0e6 - 6.0e6)
    angle = 2.0 * math.pi * np.arange(points) / points
    position = 1.0 - np.cos(angle)
    on_the_way_up = np.clip(position / 0.06, 0.0, 1.0)
    on_the_way_down = np.clip((position - 1.94) / 0.06, 0.0, 1.0)
    return (
        position,
        fluid_load * np.where(angle < math.pi, on_the_way_up, on_the_way_down),
        fluid_load,
    )


def stepped_card(gross: int, *, down: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """A full pump whose plunger goes up a step at a time, and down ``down`` steps at a time.

    A step is a sixteenth of a metre, and the loads are 6 kN on the way up and none on the
    way down: the ways of the points and the sums of the rule of the load lines are whole
    numbers of steps and of newtons, so that a limit of the rule is met to the last bit.
    The card begins at the bottom of its stroke of ``gross`` steps, with the load off.
    """
    fall = np.arange(float(gross - down), 0.0, -down)
    position = np.concatenate([np.arange(0.0, gross + 1.0), fall]) / 16.0
    return position, np.concatenate([[0.0], np.full(gross, 6e3), np.zeros(fall.size)])


def with_loads(load: np.ndarray, loads: dict[int, float]) -> np.ndarray:
    changed = load.copy()
    for index, value in loads.items():
        changed[index] = value
    return changed


def way_of(position: np.ndarray) -> np.ndarray:
    """The distance that the plunger travels at each point of a card, which is closed: half
    of the way from the point before and half of the way to the next one."""
    step = np.abs(np.diff(position, append=position[:1]))
    return np.asarray(0.5 * (step + np.roll(step, 1)))


def tenths_of(position: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The points of the last tenth of the rise, and those of the last tenth of the fall, of
    a card that begins at the bottom of its stroke. The bottom is a point of the fall."""
    top = int(np.argmax(position))
    index = np.arange(position.size)
    height = (position - position[0]) / (position[top] - position[0])
    return (index <= top) & (height > 1.0 - 0.10), ((index >= top) | (index == 0)) & (height < 0.10)


def median_by(values: np.ndarray, weights: np.ndarray) -> float:
    """The value at which half of the weight is reached, from the smallest value up."""
    order = np.argsort(values, kind="stable")
    reached = np.cumsum(weights[order])
    return float(values[order][int(np.searchsorted(reached, 0.5 * reached[-1]))])


def whole_range_lines(position: Any, load: Any) -> tuple[float | None, float | None]:
    """The load lines of a card in anchored tubing by the middle of the range of all its
    loads: of each tenth, the median of the loads on their side of that middle, by their
    ways. None for a line that has no load there."""
    x, f = _from_the_bottom(np.asarray(position, dtype=float), np.asarray(load, dtype=float))
    rising, falling = tenths_of(x)
    way = way_of(x)
    middle = 0.5 * (float(np.min(f)) + float(np.max(f)))
    rise, fall = rising & (f > middle), falling & (f < middle)
    return (
        median_by(f[rise], way[rise]) if rise.any() else None,
        median_by(f[fall], way[fall]) if fall.any() else None,
    )


def left_out(position: Any, load: Any, **kw: Any) -> PumpCardReading:
    """A reading that says one thing: that its load lines were read without the ends of the
    range of the loads."""
    with pytest.warns(SimulationWarning, match=LEFT_OUT) as record:
        reading = read_pump_card(position, load, **kw)
    assert [w.filename for w in record] == [__file__]
    return reading


def test_load_far_beyond_a_load_line_is_not_read_as_the_line() -> None:
    """One sample more than a fluid load beyond a line, within its last tenth (issue #522).

    The card of a full pump that takes in at 6 MPa, of 400 points. One load 0.9 of the
    fluid load above the upper line, three samples before the top of the stroke, leaves
    the middle of the loads below the line, and nothing changes. One that is 1.05 of it
    above puts that middle above the line. By the middle of all the loads that one load
    is then the line: a fluid load of 15,906 N for 7,759 N, and an intake pressure of
    0.75 MPa. The reading is that of the card as it was, to the last bit, and says which
    range of the loads it was read with. So it is with three such loads, and with loads
    below the lower line before the bottom of the stroke, which by the middle of all the
    loads are the lower line, and the valve one that opens where they are.
    """
    position, load, fluid_load = drawn_card()
    top = int(np.argmax(position))
    plain = quiet(position, load, **DRAWN)
    assert plain.fluid_load == pytest.approx(fluid_load, rel=1e-12)
    assert round(plain.fluid_load) == 7759
    assert plain.intake_pressure == pytest.approx(6.0e6, rel=1e-12)
    assert plain.condition == "full_pump"
    assert plain.fillage == pytest.approx(0.971, abs=5e-4)
    assert same(quiet(position, with_loads(load, {top - 3: 1.90 * fluid_load}), **DRAWN), plain)

    one = with_loads(load, {top - 3: 2.05 * fluid_load})
    upper, lower = whole_range_lines(position, one)
    assert upper is not None
    assert (round(upper), lower) == (15906, 0.0)
    assert 11.0e6 - upper / (fluid_load / 5.0e6) == pytest.approx(0.75e6, rel=1e-9)
    with pytest.warns(SimulationWarning, match=LEFT_OUT) as record:
        reading = read_pump_card(position, one, **DRAWN)
    assert [w.filename for w in record] == [__file__]
    assert same(reading, plain)
    assert str(record[0].message) == (
        "the loads of the card go from 0 to 1.591e+04 N, while those of the last tenth of the "
        "plunger's rise are about 7759 N and those of the last tenth of its fall about 0 N: "
        "the middle of that range, 7953 N, does not tell the ones from the others, and the "
        "load lines were read with the middle of the range of 0 to 7759 N, which leaves out, "
        "at each end, the loads that are held over less than half of the way of a tenth. A "
        "load that is not as the others, as one of a load cell or the blow of a plunger that "
        "tags, is not a load line. If the loads that were left out are a load line after all, "
        "that of a valve that opens within the last twentieth of a stroke, the fluid load of "
        "this reading is too small"
    )
    three = with_loads(load, dict.fromkeys(range(top - 5, top - 2), 2.1 * fluid_load))
    assert same(left_out(position, three, **DRAWN), plain)

    # Below the lower line, before the bottom of the stroke: the card begins at the bottom.
    for low in ({397: -1.1 * fluid_load}, dict.fromkeys((395, 396, 397), -1.1 * fluid_load)):
        below = with_loads(load, low)
        lines = whole_range_lines(position, below)
        assert lines == pytest.approx((fluid_load, -1.1 * fluid_load), rel=1e-12)
        assert same(left_out(position, below, **DRAWN), plain)


def test_load_far_beyond_a_load_line_in_the_middle_of_a_stroke_is_left_out() -> None:
    """A load that is not as the others where no line is read, and one on a card of few points.

    On the card of 400 points, one load 1.1 of the fluid load above the upper line in the
    middle of the rise: by the middle of all the loads no load of the last tenth of the
    rise is an upper one, and the card had no upper line. It is read as the card without
    that load. On the same card of 40 points, that one sample is held over more of the
    plunger's way than half of a tenth, 0.63 of one: it is a load of the card as any
    other, and the card has no upper line. One sample three before the top, where the
    plunger is slow, is held over 0.29 of a tenth, and is left out.
    """
    position, load, fluid_load = drawn_card()
    top = int(np.argmax(position))
    plain = quiet(position, load, **DRAWN)
    spiked = with_loads(load, {top // 2: 2.1 * fluid_load})
    assert whole_range_lines(position, spiked) == (None, 0.0)
    assert same(left_out(position, spiked, **DRAWN), plain)

    position, load, fluid_load = drawn_card(40)
    top = int(np.argmax(position))
    plain = quiet(position, load, **DRAWN)
    way = way_of(position)
    tenth = float(np.sum(way[tenths_of(position)[0]]))
    assert way[top // 2] / tenth == pytest.approx(0.63, abs=0.005)
    assert way[top - 3] / tenth == pytest.approx(0.29, abs=0.005)
    said = "the upper load line cannot be read: over the last tenth of the plunger's rise no"
    with pytest.raises(InvalidInputError, match=said) as refusal:
        read_pump_card(position, with_loads(load, {top // 2: 2.1 * fluid_load}), **DRAWN)
    assert "without the loads at its ends" not in str(refusal.value)
    assert same(left_out(position, with_loads(load, {top - 3: 2.1 * fluid_load}), **DRAWN), plain)


def test_loads_are_a_load_line_from_half_of_the_way_of_a_tenth() -> None:
    """What is left out of the range of the loads: less than half of the way of a tenth.

    Cards on whole steps, with loads of 13 kN on the way up and of −7 kN on the way down,
    which put the middle of all the loads beyond a line of 6 kN or of none. On a stroke
    of 38 steps a tenth is four points of one step each. One such load is left out,
    within the tenth or in the middle of the stroke. Two of them hold half of the way of
    the tenth, and are loads as the others: within the tenth they are the line, and in
    the middle of the stroke the card has no line. On a stroke of 42 steps a tenth is
    five points: two loads are left out, and three are not. The way is that of the tenth
    of the line: on a card that goes down two steps at a time the tenth of the rise is
    held over 4.5 steps and that of the fall over 3.5, and 2 steps are less than half of
    the one and more than half of the other.
    """
    position, load = stepped_card(38)
    rising, falling = (np.flatnonzero(tenth).tolist() for tenth in tenths_of(position))
    assert (rising, falling) == ([35, 36, 37, 38], [0, 73, 74, 75])
    assert (16.0 * way_of(position)[rising + falling]).tolist() == [1.0] * 8
    plain = quiet(position, load, **PLAIN)
    assert (plain.upstroke_load, plain.downstroke_load, plain.condition) == (6e3, 0.0, "full_pump")
    for one in ({35: 13e3}, {19: 13e3}, {75: -7e3}, {57: -7e3}):
        assert same(left_out(position, with_loads(load, one), **PLAIN), plain)
    assert quiet(position, with_loads(load, {35: 13e3, 36: 13e3}), **PLAIN).upstroke_load == 13e3
    refused(
        position, with_loads(load, {19: 13e3, 20: 13e3}), "above the middle of its range, 6500 N$"
    )
    refused(
        position, with_loads(load, {57: -7e3, 58: -7e3}), "below the middle of its range, -500 N$"
    )
    # Two loads at the bottom are the lower line, and the valve is one that opens there.
    with pytest.warns(SimulationWarning, match="within the last tenth of the fall") as record:
        reading = read_pump_card(position, with_loads(load, {74: -7e3, 75: -7e3}), **PLAIN)
    assert len(record) == 1
    assert reading.downstroke_load == -7e3

    position, load = stepped_card(42)
    rising, falling = (np.flatnonzero(tenth).tolist() for tenth in tenths_of(position))
    assert (rising, falling) == ([38, 39, 40, 41, 42], [0, 80, 81, 82, 83])
    assert (16.0 * way_of(position)[rising + falling]).tolist() == [1.0] * 10
    plain = quiet(position, load, **PLAIN)
    for two in (
        {38: 13e3, 39: 13e3},
        {20: 13e3, 21: 13e3},
        {82: -7e3, 83: -7e3},
        {60: -7e3, 61: -7e3},
    ):
        assert same(left_out(position, with_loads(load, two), **PLAIN), plain)
    three = with_loads(load, {38: 13e3, 39: 13e3, 40: 13e3})
    assert quiet(position, three, **PLAIN).upstroke_load == 13e3
    refused(position, with_loads(load, {20: 13e3, 21: 13e3, 22: 13e3}), "range, 6500 N$")
    refused(position, with_loads(load, {60: -7e3, 61: -7e3, 62: -7e3}), "range, -500 N$")

    position, load = stepped_card(40, down=2)
    rising, falling = (np.flatnonzero(tenth).tolist() for tenth in tenths_of(position))
    assert (rising, falling) == ([37, 38, 39, 40], [0, 59])
    assert (16.0 * way_of(position)[rising]).tolist() == [1.0, 1.0, 1.0, 1.5]
    assert (16.0 * way_of(position)[falling]).tolist() == [1.5, 2.0]
    plain = quiet(position, load, **PLAIN)
    assert same(left_out(position, with_loads(load, {37: 13e3, 38: 13e3}), **PLAIN), plain)
    assert same(left_out(position, with_loads(load, {20: 13e3, 21: 13e3}), **PLAIN), plain)
    assert 16.0 * way_of(position)[50] == 2.0
    refused(position, with_loads(load, {50: -7e3}), "below the middle of its range, -500 N$")
    assert left_out(position, with_loads(load, {0: -7e3}), **PLAIN).downstroke_load == 0.0


def test_tenths_are_flat_and_apart_beyond_eight_times_their_spreads() -> None:
    """Where the range of the loads is taken without its ends: the limit on the two tenths.

    The card on whole steps, with one load of 13 kN in the middle of the rise, which puts
    the middle of all the loads above the line of 6 kN. The four loads of a tenth are made
    one of the line, one a number of newtons to one side of it and two as many to the
    other: their median is the line, and their median distance from it that number. With
    750 N in the two tenths together, an eighth of the 6 kN between the two medians, the
    tenths are not flat and apart: the middle of all the loads is the one, and the upper
    line is read on the loads above it, or the card has none. With 749 N the load of 13 kN
    is left out.
    """
    position, load = stepped_card(38)

    def uneven(up: float, down: float) -> np.ndarray:
        rise = {35: 6e3 - up, 36: 6e3, 37: 6e3 + up, 38: 6e3 + up}
        return with_loads(load, {**rise, 73: down, 74: down, 75: -down})

    def spiked(up: float, down: float) -> np.ndarray:
        card = uneven(up, down)
        plain = quiet(position, card, **PLAIN)
        assert (plain.upstroke_load, plain.downstroke_load) == (6e3, 0.0)
        return with_loads(card, {19: 13e3})

    def is_left_out(up: float, down: float) -> bool:
        return same(
            left_out(position, spiked(up, down), **PLAIN),
            quiet(position, uneven(up, down), **PLAIN),
        )

    # The spread of the tenth of the rise alone: the middle of all the loads is 6,500 N.
    assert quiet(position, spiked(750.0, 0.0), **PLAIN).upstroke_load == 6750.0
    assert is_left_out(749.0, 0.0)
    # That of the tenth of the fall alone: the lowest load is -750 N, and the middle 6,125 N.
    refused(position, spiked(0.0, 750.0), "above the middle of its range, 6125 N$")
    assert is_left_out(0.0, 749.0)
    # The two together, 500 and 250 N: the middle of all the loads is 6,375 N.
    assert quiet(position, spiked(500.0, 250.0), **PLAIN).upstroke_load == 6500.0
    assert is_left_out(500.0, 249.0)
    assert is_left_out(499.0, 250.0)

    # A spread is by the ways of the points, as a median is. On the card that goes down two
    # steps at a time the top is held over a step and a half: half of the way of the tenth
    # of the rise is reached at the third of its four distances from the line, 750 N, and
    # half of its points at the second, which is none.
    position, load = stepped_card(40, down=2)
    rising = np.flatnonzero(tenths_of(position)[0]).tolist()
    assert (rising, (16.0 * way_of(position)[rising]).tolist()) == (
        [37, 38, 39, 40],
        [1, 1, 1, 1.5],
    )
    wider = with_loads(load, {37: 5250.0, 40: 6750.0})
    assert quiet(position, wider, **PLAIN).upstroke_load == 6e3
    assert quiet(position, with_loads(wider, {20: 13e3}), **PLAIN).upstroke_load == 6750.0
    nearer = with_loads(load, {37: 5251.0, 40: 6749.0})
    plain = quiet(position, nearer, **PLAIN)
    assert same(left_out(position, with_loads(nearer, {20: 13e3}), **PLAIN), plain)


def test_load_at_the_middle_of_the_loads_counts_for_neither_line() -> None:
    """A load that is the middle of the range of the loads is on neither side of it.

    The card on whole steps, with loads of 6 kN and of none: two loads of 3 kN in the
    last tenth of the rise, of four, are not loads of the upper line, and three in the
    last tenth of the fall are not loads of the lower one.
    """
    position, load = stepped_card(38)
    assert _load_lines(position, with_loads(load, {35: 3e3, 36: 3e3}), 38, 0.0) == (6e3, 0.0)
    three = with_loads(load, {73: 3e3, 74: 3e3, 75: 3e3})
    assert _load_lines(position, three, 38, 0.0) == (6e3, 0.0)


def test_middle_of_all_the_loads_is_kept_an_eighth_of_the_way_from_both_tenths() -> None:
    """Where the range of the loads is taken without its ends: the limit on its middle.

    The card on whole steps, whose tenths have their medians at 6 kN and at none: an
    eighth of the way from the one to the other is 750 N. One load of 10,500 N in the
    middle of the rise puts the middle of all the loads at 5,250 N, an eighth of the way
    below the upper median, and that load is left out. One of 10,498 N puts it at 5,249
    N, which is farther from both medians than an eighth of the way: it is the middle that
    the lines are read with, and nothing is said. The loads of the tenth of the rise are
    such that the line is 6,000 N with the one middle and 6,006 N with the other. So it
    is below: a load of −4,500 N puts the middle of all the loads at 750 N, and one of
    −4,498 N at 751 N, for a lower line of none or of −6 N.
    """
    position, load = stepped_card(38)
    above = with_loads(load, {35: 4e3, 36: 6e3, 37: 6006.0, 38: 6006.0})
    plain = quiet(position, above, **PLAIN)
    assert plain.upstroke_load == 6e3
    assert same(left_out(position, with_loads(above, {19: 10500.0}), **PLAIN), plain)
    assert quiet(position, with_loads(above, {19: 10498.0}), **PLAIN).upstroke_load == 6006.0

    below = with_loads(load, {73: 2e3, 74: 2e3, 75: -6.0})
    plain = quiet(position, below, **PLAIN)
    assert plain.downstroke_load == 0.0
    assert left_out(position, with_loads(below, {57: -4500.0}), **PLAIN).downstroke_load == 0.0
    assert quiet(position, with_loads(below, {57: -4498.0}), **PLAIN).downstroke_load == -6.0


BEYOND: Final = [
    ("three before the top", (-3,), 1.0),
    ("one before the top", (-1,), 1.0),
    ("three loads before the top", (-4, -3, -2), 1.0),
    ("three before the bottom", (-3,), -1.0),
    ("one before the bottom", (-1,), -1.0),
    ("three loads before the bottom", (-4, -3, -2), -1.0),
]
"""Loads beyond a load line next to the end of its stroke: the points, counted from the top
of the stroke or from its bottom, and the side of the line."""


@pytest.mark.parametrize(("name", "anchored", "intake", "fillage"), RUNS, ids=RUN_IDS)
def test_loads_far_beyond_a_load_line_of_the_card_of_a_run_are_left_out(
    name: str, anchored: bool, intake: float, fillage: float
) -> None:
    """The cards of the forty runs, whose loads ring about their lines, with loads far beyond one.

    One load and three, next to the top of the stroke above the upper line and next to
    its bottom below the lower one, and one load above the upper line in the middle of
    the rise. With the tubing anchored, loads 1.1, 3 and 30 fluid loads beyond the line:
    the reading is that of the card as it comes, to the last bit, and says what it left
    out. Tubing that is not anchored stretches under the load of each point, by 0.34 to
    0.49 of a tenth of the stroke for one fluid load on these runs, and a load far
    beyond a line moves its point in the barrel by as much for each fluid load. With 1.1
    and 1.5 fluid loads at an end of the stroke the reading is that of the card as it
    comes. With 3 the point has left the tenth of its line and is held over more than a
    tenth of the stroke: it is a load as the others, and the card has no line.
    """
    result = simulated(name, anchored, intake, fillage)
    position, load = np.asarray(result.pump_position), np.asarray(result.pump_load)
    plain = read_run(name, anchored, intake, result)
    kw: dict[str, Any] = {
        "plunger_diameter": PUMP.plunger_diameter,
        "discharge_pressure": DISCHARGE,
        "rod_diameter": RODS.sections[-1].diameter,
        "tubing": ANCHORED if anchored else FREE,
        "pump_depth": RODS.length,
        "gas_sg": gas_of(name, intake),
        "pump_temperature": TEMPERATURE,
        "min_valve_spacing": result.min_valve_spacing,
    }
    top, bottom = int(np.argmax(position)), int(np.argmin(position))

    def beyond(places: tuple[int, ...], size: float) -> np.ndarray:
        card = load.copy()
        card[[place % load.size for place in places]] += size * plain.fluid_load
        return card

    for _, steps, side in BEYOND:
        end = top if side > 0.0 else bottom
        places = tuple(end + step for step in steps)
        for size in (1.1, 3.0, 30.0) if anchored else (1.1, 1.5):
            assert same(left_out(position, beyond(places, side * size), **kw), plain)
        if not anchored:
            said = "load line cannot be read: over the last tenth"
            refused(position, beyond(places, side * 3.0), said, **kw)
    if anchored:
        middle = (bottom + ((top - bottom) % load.size) // 2) % load.size
        for size in (1.1, 3.0, 30.0):
            assert same(left_out(position, beyond((middle,), size), **kw), plain)


def test_load_far_beyond_a_load_line_decides_where_a_tenth_is_not_flat() -> None:
    """What the rule leaves as it was: a card whose valve opens in the last tenth of the fall.

    A run that takes in at 0.11 MPa with a fillage of 0.2. Its travelling valve opens
    0.04 of the stroke above the bottom, and the last tenth of the fall holds the end of
    the compression: the two tenths are 1.5 times their spreads apart, where the rule
    asks for 8. The lower line is held over little of its tenth, and the middle of all
    the loads is what tells it from the loads of the compression: the reading has the
    fluid load of the run. With one load 1.1 fluid loads above the upper line, three
    points before the top, that middle is above the line. The load is then the upper
    line and the loads of the compression the lower one, as by the middle of all the
    loads: a fluid load 1.6 times that of the run, which leaves no intake pressure, and
    the function says that and no more.
    """
    result = simulated("water", True, 0.11e6, 0.2)
    assert result.status == "ok"
    position, load = np.asarray(result.pump_position), np.asarray(result.pump_load)
    kw: dict[str, Any] = {
        "plunger_diameter": PUMP.plunger_diameter,
        "discharge_pressure": DISCHARGE,
    }
    with pytest.warns(SimulationWarning, match="within the last tenth of the fall") as record:
        plain = read_pump_card(position, load, **kw)
    assert len(record) == 1
    assert plain.fillage == pytest.approx(0.040, abs=0.0005)
    assert plain.fluid_load == pytest.approx((DISCHARGE - 0.11e6) * PUMP.area, rel=1e-9)

    x, f = _from_the_bottom(position, load)
    way = way_of(x)
    rising, falling = tenths_of(x)
    above, below = median_by(f[rising], way[rising]), median_by(f[falling], way[falling])
    spread = median_by(np.abs(f[rising] - above), way[rising])
    spread += median_by(np.abs(f[falling] - below), way[falling])
    assert (above - below) / spread == pytest.approx(1.46, abs=0.005)

    top = int(np.argmax(position))
    spiked = with_loads(load, {top - 3: load[top - 3] + 1.1 * plain.fluid_load})
    with pytest.warns(SimulationWarning) as record:
        reading = read_pump_card(position, spiked, **kw)
    said = [str(warning.message) for warning in record]
    assert len(said) == 2
    assert "it leaves an intake pressure of -6.443e+06 Pa" in said[0]
    assert "within the last tenth of the fall" in said[1]
    assert (reading.upstroke_load, reading.downstroke_load) == whole_range_lines(position, spiked)
    assert reading.upstroke_load == spiked[top - 3]
    assert reading.downstroke_load == below
    assert reading.fluid_load / plain.fluid_load == pytest.approx(1.60, abs=0.005)


def test_loads_that_were_left_out_may_be_a_load_line_after_all() -> None:
    """A load that comes off in two steps, the second within the last twentieth of the fall.

    The card on whole steps, with a stroke of 60: a tenth is six points of one step each.
    Its load of 6 kN comes off to 3 kN at the top of the stroke, and to none over the
    last step before the bottom. By the middle of all the loads, which is the 3 kN, the
    lower line is the load of none, that of a valve that opens 0.017 of the stroke above
    the bottom. Those two points are a third of the way of the tenth, and nothing tells
    them from the blow of a plunger that tags: the reading takes the 3 kN for the line,
    a fluid load of half, and says that it is too small if they are a line. The nearer
    the first step is to the upper line, the smaller that fluid load. A first step below
    the middle of all the loads is the line by that middle too, and nothing is said. So
    it is with a load that comes on in two steps, the second over the last two points of
    the rise. Three points are half of the way of the tenth, and a line.
    """
    position, load = stepped_card(60)
    rising, falling = (np.flatnonzero(tenth).tolist() for tenth in tenths_of(position))
    assert (rising, falling) == ([55, 56, 57, 58, 59, 60], [0, 115, 116, 117, 118, 119])
    assert (16.0 * way_of(position)[rising + falling]).tolist() == [1.0] * 12
    said = (
        "If the loads that were left out are a load line after all, that of a valve that "
        "opens within the last twentieth of a stroke, the fluid load of this reading is too "
        "small$"
    )

    def off_in_two(first: float, steps: int = 1) -> np.ndarray:
        """Off to ``first`` at the top, and to none ``steps`` steps before the bottom."""
        card = load.copy()
        card[61 : 120 - steps] = first
        return card

    assert whole_range_lines(position, off_in_two(3e3)) == (6e3, 0.0)
    with pytest.warns(SimulationWarning, match=said) as record:
        reading = read_pump_card(position, off_in_two(3e3), **PLAIN)
    assert len(record) == 1
    assert "read with the middle of the range of 3000 to 6000 N" in str(record[0].message)
    assert (reading.upstroke_load, reading.downstroke_load) == (6e3, 3e3)
    assert (reading.fluid_load, reading.condition) == (3e3, "full_pump")
    assert left_out(position, off_in_two(5.7e3), **PLAIN).downstroke_load == 5.7e3
    assert whole_range_lines(position, off_in_two(2.9e3)) == (6e3, 2.9e3)
    assert quiet(position, off_in_two(2.9e3), **PLAIN).downstroke_load == 2.9e3
    # Off over the last two steps, three points of the six: the lower line, and the valve
    # one that opens where it is read.
    with pytest.warns(SimulationWarning, match="within the last tenth of the fall") as record:
        reading = read_pump_card(position, off_in_two(3e3, steps=2), **PLAIN)
    assert len(record) == 1
    assert (reading.upstroke_load, reading.downstroke_load) == (6e3, 0.0)

    on_in_two = load.copy()
    on_in_two[1:59] = 3e3
    assert whole_range_lines(position, on_in_two) == (6e3, 0.0)
    with pytest.warns(SimulationWarning, match=said) as record:
        reading = read_pump_card(position, on_in_two, **PLAIN)
    assert len(record) == 1
    assert "read with the middle of the range of 0 to 3000 N" in str(record[0].message)
    assert (reading.upstroke_load, reading.downstroke_load) == (3e3, 0.0)
    on_in_two[58] = 6e3
    plain = quiet(position, on_in_two, **PLAIN)
    assert (plain.upstroke_load, plain.downstroke_load) == (6e3, 0.0)


LATE: Final = [
    ("water", 0.11e6, 0.06),
    ("water", 0.11e6, 0.02),
    ("water", 1.0e6, 0.02),
    ("some gas", 0.8e6, 0.02),
]


@pytest.mark.parametrize(
    ("name", "intake", "fillage"), LATE, ids=[f"{n}, {i / 1e6:g} MPa, {f:g}" for n, i, f in LATE]
)
def test_card_of_a_valve_that_opens_next_to_the_last_twentieth_is_read_with_all_its_loads(
    name: str, intake: float, fillage: float
) -> None:
    """Runs that take in next to nothing, as simulated and as a diagnosis computes them.

    The travelling valve of each opens 0.014 to 0.057 of the stroke above its bottom, so
    that the lower line is held over about half of its tenth, or less: the loads that a
    reading without the ends of the range of the loads leaves out. The load before the
    opening is that of a compression, and not flat: the two tenths of such a card are
    not flat and apart, or the middle of all its loads is not near a median. On the card
    that the diagnosis computes without damping from the last of these runs, the tenths
    are 10 times their spreads apart, and that middle is 0.39 of the way from the lower
    median to the upper one. Each card is read with all its loads, and says one thing,
    which is not that loads were left out.
    """
    result = simulated(name, True, intake, fillage)
    cards = [(result.pump_position, result.pump_load)]
    for method in ("finite_difference", "fourier"):
        for factor in (0.0, 0.05):
            card = diagnosis(result, method, damping_factor=factor)
            cards.append((card.pump_position, card.pump_load))
    numbers = []
    for position, load in cards:
        with pytest.warns(SimulationWarning) as record:
            reading = read_pump_card(
                position, load, plunger_diameter=PUMP.plunger_diameter, discharge_pressure=DISCHARGE
            )
        assert len(record) == 1
        assert LEFT_OUT not in str(record[0].message)
        assert 0.014 < reading.fillage < 0.057
        assert (reading.upstroke_load, reading.downstroke_load) == whole_range_lines(position, load)

        x, f = _from_the_bottom(np.asarray(position, dtype=float), np.asarray(load, dtype=float))
        way = way_of(x)
        rising, falling = tenths_of(x)
        above, below = median_by(f[rising], way[rising]), median_by(f[falling], way[falling])
        spread = median_by(np.abs(f[rising] - above), way[rising])
        spread += median_by(np.abs(f[falling] - below), way[falling])
        middle = 0.5 * (float(np.min(f)) + float(np.max(f)))
        numbers.append(((above - below) / spread, (middle - below) / (above - below)))
    if name == "some gas":
        assert numbers[1] == pytest.approx((10.1, 0.39), abs=0.05)


def test_card_without_a_load_line_is_refused_with_the_range_that_was_read() -> None:
    """The load is off before the top of the stroke, and one load is far below the others.

    The card on whole steps, with 10 kN on the way up until 1 kN is left, eight steps
    below the top. It has no upper line, whatever the middle. With one load of −12 kN on
    the way down, the middle of all the loads is −1 kN: the loads of 1 kN would be the
    upper line, and no load the lower one. That load is left out, and the refusal names
    the range that it was left out of.
    """
    position, load = stepped_card(38)
    off = with_loads(
        load, {**dict.fromkeys(range(1, 31), 10e3), **dict.fromkeys(range(31, 39), 1e3)}
    )
    refused(position, off, "the upper load line cannot be read: .* its range, 5000 N$")
    low = with_loads(off, {57: -12e3})
    assert whole_range_lines(position, low) == (1e3, None)
    refused(
        position,
        low,
        "the upper load line cannot be read: over the last tenth of the plunger's rise no "
        "value of pump_load is above the middle of its range, 5000 N: the range of 0 to "
        "1e\\+04 N, without the loads at its ends that are held over less than half of the "
        "way of a tenth$",
    )


NOT_PUMPING: Final = [
    ("water", True, 1.0e6, 0.08),
    ("water", False, 0.3e6, 0.04),
    ("some gas", True, 0.8e6, 0.15),
]


@pytest.mark.parametrize(("name", "anchored", "intake", "fillage"), NOT_PUMPING)
def test_card_of_a_run_that_does_not_pump_is_read_with_all_its_loads(
    name: str, anchored: bool, intake: float, fillage: float
) -> None:
    """Runs of 60 points a cycle whose valves do not open: one curve, up and down.

    The last tenth of the fall of such a card is the end of a compression, and not a
    line: its lowest loads are held over little of the plunger's way, and are not loads
    that are not as the others. The tenths of these cards are not flat and apart, and the
    cards are read with all their loads, as the card without an area that each of them
    is. They are 6.0 to 6.1 times their spreads apart, and the middle of all their loads
    is 0.15 to 0.16 of the way from the lower median to the upper one: a factor of 6 in
    the place of 8, with a sixth of the way, is where the rule begins to read such cards
    without the ends of their ranges.
    """
    result = simulated(name, anchored, intake, fillage, points=60)
    assert result.status == "not_pumping"
    position, load = np.asarray(result.pump_position), np.asarray(result.pump_load)
    kw: dict[str, Any] = {
        "plunger_diameter": PUMP.plunger_diameter,
        "discharge_pressure": DISCHARGE,
    }
    in_barrel = position
    if not anchored:
        kw.update(tubing=FREE, pump_depth=RODS.length)
        in_barrel = position - load * RODS.length / (FREE.elastic_modulus * FREE.steel_area)
    with pytest.warns(SimulationWarning, match="the pump card has next to no area") as record:
        reading = read_pump_card(position, load, **kw)
    assert len(record) == 1
    assert (reading.upstroke_load, reading.downstroke_load) == whole_range_lines(in_barrel, load)

    x, f = _from_the_bottom(in_barrel, load)
    way = way_of(x)
    rising, falling = tenths_of(x)
    above, below = median_by(f[rising], way[rising]), median_by(f[falling], way[falling])
    spread = median_by(np.abs(f[rising] - above), way[rising])
    spread += median_by(np.abs(f[falling] - below), way[falling])
    assert (above - below) / spread == pytest.approx(6.05, abs=0.15)
    middle = 0.5 * (float(np.min(f)) + float(np.max(f)))
    assert (middle - below) / (above - below) == pytest.approx(0.156, abs=0.01)


def gas_card(
    *, points: int, phase: float, dead: float, exponent: float, opening: float
) -> tuple[np.ndarray, np.ndarray]:
    """A card of a pump with gas, drawn from the gas law: a stroke of 2 m, loads of 0 to 10 kN.

    At the bottom of the stroke the pump has a space of ``dead`` strokes between its
    valves. On the way down its gas is compressed from the intake pressure, the pressure
    as the volume to the power ``-exponent``, until the travelling valve opens at
    ``opening`` times the intake pressure, if it does. On the way up the gas of that
    space expands again from the pressure that it had at the bottom. The plunger moves as
    a cosine, and the card begins ``phase`` of a step of time after the bottom.
    """
    time = (np.arange(points) + phase) / points
    height = 0.5 * (1.0 - np.cos(2.0 * math.pi * time))
    at_the_bottom = min(((1.0 + dead) / dead) ** exponent, opening)
    down = np.minimum(((1.0 + dead) / (height + dead)) ** exponent, opening)
    up = np.maximum(at_the_bottom * (dead / (height + dead)) ** exponent, 1.0)
    load = -np.where(np.sin(2.0 * math.pi * time) > 0.0, up, down)
    return 2.0 * height, 10e3 * (load - np.min(load)) / np.ptp(load)


GAS_CARDS: Final = st.fixed_dictionaries(
    {
        "points": st.integers(40, 400),
        "phase": st.floats(0.0, 1.0, exclude_max=True),
        "dead": st.floats(0.005, 2.0),
        "exponent": st.floats(1.0, 1.4),
        "opening": st.one_of(st.floats(1.5, 100.0), st.just(math.inf)),
    }
)


@settings(max_examples=300, deadline=None)
@given(card=GAS_CARDS)
@example(
    card={
        "points": 75,
        "phase": 0.5,
        "dead": 0.0858708837323868,
        "exponent": 1.0,
        "opening": math.inf,
    }
)
def test_card_of_a_pump_with_gas_is_read_with_all_its_loads(card: dict[str, Any]) -> None:
    """No card that the gas law draws is read without the ends of the range of its loads.

    Whether its travelling valve opens or not, late or early: the loads of the end of a
    compression are held over little of the plunger's way, as a load that is not as the
    others is, and they are the lower line of such a card, or the nearest thing to one
    that it has. The card of the example has tenths 6.1 times their spreads apart, and
    the middle of all its loads 0.16 of the way from a median: with a factor of 6 it
    would be read without them.
    """
    position, load = gas_card(**card)
    refusal = ""
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        try:
            read_pump_card(position, load, **PLAIN)
        except InvalidInputError as error:
            refusal = str(error)
    assert "without the loads at its ends" not in refusal
    assert not [w for w in record if LEFT_OUT in str(w.message)]


@settings(max_examples=200, deadline=None)
@given(
    card=CARDS,
    places=st.lists(st.integers(0, 399), max_size=12, unique=True),
    data=st.data(),
)
def test_loads_over_less_than_half_of_a_tenth_do_not_move_a_load_line(
    card: dict[str, Any], places: list[int], data: st.DataObject
) -> None:
    """What the rule of the load lines holds, whatever the loads that are not as the others.

    A card whose loads are all between those of its two tenths, the two apart by more than
    eight times their two ranges together. The loads of some of its points are changed, to
    anything: points that hold, together, less than half of the way of either tenth (0.49
    of it here, which is clear of the rounding of the sums). Each line is then a load
    between the lowest and the highest of its tenth that were not changed.
    """
    x, f = _from_the_bottom(*pumping_card(**card))
    way = way_of(x)
    rising, falling = tenths_of(x)
    most = 0.49 * min(float(np.sum(way[rising])), float(np.sum(way[falling])))
    changed = np.zeros(x.size, dtype=bool)
    for place in places:
        one = place % x.size
        if not changed[one] and float(np.sum(way[changed])) + way[one] < most:
            changed[one] = True
    kept = ~changed
    loads = np.clip(f, np.min(f[falling & kept]), np.max(f[rising & kept]))
    rise, fall = loads[rising & kept], loads[falling & kept]
    assume(np.min(rise) - np.max(fall) > 8.0 * (np.ptp(rise) + np.ptp(fall)))
    count = int(np.sum(changed))
    loads[changed] = data.draw(st.lists(st.floats(-1.0e6, 1.0e6), min_size=count, max_size=count))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        upper, lower = _load_lines(x, loads, int(np.argmax(x)), 0.0)
    assert np.min(rise) <= upper <= np.max(rise)
    assert np.min(fall) <= lower <= np.max(fall)


@st.composite
def cards_with_other_loads(draw: st.DrawFn) -> tuple[list[float], list[float]]:
    """A card of :func:`pumping_card` with up to six of its loads changed, to anything."""
    card: dict[str, Any] = draw(CARDS)
    position, load = pumping_card(**card)
    for place in draw(st.lists(st.integers(0, 399), max_size=6, unique=True)):
        load[place % load.size] = draw(st.floats(-2.0e5, 2.0e5))
    return position.tolist(), load.tolist()


@settings(max_examples=300, deadline=None)
@given(numbers=st.one_of(ANY_CARD, cards_with_other_loads()))
def test_load_lines_are_those_of_all_the_loads_unless_the_reading_says_otherwise(
    numbers: tuple[list[float], list[float]],
) -> None:
    """The range of the loads is taken without its ends only where that is said.

    Of any card that is read, the load lines are those that the middle of the range of
    all its loads gives, which this test works out by itself, unless the reading reports
    that it left out the ends of that range; and then they are others. A card that is
    refused for a load line has none by the middle of all its loads either, unless the
    refusal names the range that it was read with.
    """
    position, load = (np.array(values, dtype=float) for values in numbers)
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        try:
            reading = read_pump_card(position, load, **PLAIN)
        except InvalidInputError as error:
            reading, refusal = None, str(error)
    if reading is None:
        if "load line cannot be read" in refusal and "without the loads at its ends" not in refusal:
            upper, lower = whole_range_lines(position, load)
            missing = "upper" if upper is None else "lower"
            assert upper is None or lower is None
            assert refusal.startswith(f"the {missing} load line cannot be read")
        return
    lines = (reading.upstroke_load, reading.downstroke_load)
    if any(LEFT_OUT in str(warning.message) for warning in record):
        assert lines != whole_range_lines(position, load)
    else:
        assert lines == whole_range_lines(position, load)


# --------------------------------------------------------------------------- #
# What is refused
# --------------------------------------------------------------------------- #
def refused(position: Any, load: Any, said: str, **kw: Any) -> None:
    with pytest.raises(InvalidInputError, match=said):
        read_pump_card(position, load, **{**PLAIN, **kw})


def test_card_that_is_not_one_is_refused() -> None:
    position, load = EIGHT
    refused(position[:7], load[:7], "1-D arrays of equal length")
    refused(position, load[:7], "1-D arrays of equal length")
    refused(position.reshape(2, 4), load.reshape(2, 4), "1-D arrays of equal length")
    refused(2.0, 18e3, "1-D arrays of equal length")
    for bad in (math.nan, math.inf, -math.inf):
        refused(np.where(position == 1.5, bad, position), load, "must be finite")
        refused(position, np.where(load == 9e3, bad, load), "must be finite")
    refused(position * 1e31, load, "the largest pump_position")
    refused(position, load * 1e30, "the largest pump_load")
    refused(np.full(8, 1.5), load, "pump_position is the same at every point")
    refused(position, np.full(8, 9e3), "pump_load is the same at every point")
    refused(position * 1e-31, load, "the range of pump_position")
    refused(position, load * 1e-35, "the range of pump_load")
    # A travel of 2 m at 10,000,000,000,000,000 m is the rounding of the positions.
    refused(1.0e16 + position, load, "within the rounding of pump_position")


def test_card_that_is_travelled_the_other_way_is_refused() -> None:
    """Backwards in time, upside down, or with the loads as compression: the card would
    give work to the rods, the 27 kJ that the pump takes from them."""
    position, load = EIGHT
    said = (
        "the pump card gives work to the rods: its work over the cycle is -2.7e\\+04 J, and a "
        "pump takes work from them. Either the card is travelled the wrong way \\(pump_position"
    )
    refused(position[::-1], load[::-1], said)
    refused(-position, load, said)
    refused(position, -load, said)


def test_card_whose_load_lines_cannot_be_read_is_refused() -> None:
    """The load is off before the top of the stroke, as where the plunger leaves the
    barrel; and a spike of the load below all the others, which moves the middle."""
    position = np.array([0.0, 0.0, 0.5, 1.0, 1.5, 1.7, 1.9, 2.0, 1.0, 0.1])
    load = np.array([0.0, 10e3, 10e3, 10e3, 10e3, 1e3, 1e3, 1e3, 0.0, 0.0])
    refused(position, load, "the upper load line cannot be read: over the last tenth of the")
    position = np.array([0.0, 1.0, 2.0, 1.5, 1.0, 0.5, 0.15, 0.1, 0.05])
    load = np.array([10e3, 10e3, 10e3, 6e3, -40e3, 6e3, 6e3, 6e3, 6e3])
    refused(position, load, "the lower load line cannot be read: over the last tenth of the")


def test_tubing_and_depth_go_together() -> None:
    refused(*EIGHT, "give the tubing too", pump_depth=1000.0)
    refused(*EIGHT, "give pump_depth", tubing=FREE)
    refused(*EIGHT, "tubing must be a Tubing", tubing={"anchored": False}, pump_depth=1000.0)
    refused(*EIGHT, "pump_depth must be positive", tubing=FREE, pump_depth=0.0)
    refused(*EIGHT, "pump_depth must be positive", tubing=ANCHORED, pump_depth=-5.0)
    assert same(quiet(*EIGHT, tubing=ANCHORED, **PLAIN), quiet(*EIGHT, **PLAIN))
    assert same(quiet(*EIGHT, tubing=ANCHORED, pump_depth=900.0, **PLAIN), quiet(*EIGHT, **PLAIN))


def test_plunger_that_only_moves_with_the_tubing_is_refused() -> None:
    """Every position is the stretch of the tubing under its load: no stroke in the barrel."""
    per_load = 1000.0 / (FREE.elastic_modulus * FREE.steel_area)
    load = np.array([1024.0, 2048.0, 4096.0, 8192.0, 8192.0, 4096.0, 2048.0, 1024.0])
    refused(
        per_load * load, load, "does not move in the barrel: all of its travel",
        tubing=FREE, pump_depth=1000.0,
    )  # fmt: skip


def test_gas_and_temperature_go_together() -> None:
    refused(*EIGHT, "gas_sg and pump_temperature are given together", gas_sg=0.7)
    refused(*EIGHT, "gas_sg and pump_temperature are given together", pump_temperature=330.0)
    refused(*EIGHT, "give gas_sg too", y_co2=0.02)
    refused(*EIGHT, "gas_sg must be positive", gas_sg=0.0, pump_temperature=330.0)
    refused(*EIGHT, "pump_temperature must be positive", gas_sg=0.7, pump_temperature=-3.0)
    refused(*EIGHT, "mole fractions must be", gas_sg=0.7, pump_temperature=330.0, y_co2=1.2)
    sour = quiet(*EIGHT, gas_sg=0.8, pump_temperature=330.0, y_co2=0.05, y_h2s=0.02, y_n2=0.01,
                 **PLAIN)  # fmt: skip
    sweet = quiet(*EIGHT, gas_sg=0.8, pump_temperature=330.0, **PLAIN)
    assert sour.liquid_stroke != sweet.liquid_stroke
    assert sour.liquid_stroke == pytest.approx(sweet.liquid_stroke, rel=0.01)


@pytest.mark.parametrize(
    ("kw", "said"),
    [
        ({"plunger_diameter": 0.0}, "plunger_diameter must be positive"),
        ({"plunger_diameter": -0.04}, "plunger_diameter must be positive"),
        ({"plunger_diameter": 1e-31}, "plunger_diameter = 1e-31 is beyond the numbers"),
        ({"plunger_diameter": math.nan}, "plunger_diameter must be finite"),
        ({"discharge_pressure": 0.0}, "discharge_pressure must be positive"),
        ({"discharge_pressure": math.inf}, "discharge_pressure must be finite"),
        ({"rod_diameter": -0.019}, "rod_diameter must not be negative"),
        ({"rod_diameter": 1e31}, "rod_diameter = 1e\\+31 is beyond the numbers"),
        ({"min_valve_spacing": -0.1}, "min_valve_spacing must not be negative"),
        ({"min_valve_spacing": math.nan}, "min_valve_spacing must be finite"),
        ({"opening_load_fraction": -0.01}, "opening_load_fraction must be 0 or more and less"),
        ({"opening_load_fraction": 1.0}, "opening_load_fraction must be 0 or more and less"),
        ({"opening_load_fraction": math.nan}, "opening_load_fraction must be finite"),
        ({"full_pump_fillage": 1.01}, "full_pump_fillage must be within \\[0, 1\\]"),
        ({"fluid_pound_load_ratio": -0.1}, "fluid_pound_load_ratio must be within \\[0, 1\\]"),
    ],
)
def test_number_that_cannot_be_is_refused(kw: dict[str, Any], said: str) -> None:
    refused(*EIGHT, said, **kw)


def test_rod_diameter_gives_the_buoyancy_line() -> None:
    """A lower load line below the buoyancy line is friction; without the rod it is not
    looked at, and a card of effective loads has its buoyancy line at zero."""
    position, load = ideal_card(2.0, 1.0, 14e3, -4e3)
    rod = 0.75 * IN
    buoyancy = -(12.0e6 - P_ATM) * math.pi * rod**2 / 4.0
    assert buoyancy == pytest.approx(-3391.5, abs=0.5)
    # The lower line, -4,000 N, is 608 N below it: 3.4 % of the fluid load of 18 kN.
    assert not quiet(position, load, **PLAIN).unaccounted_friction
    assert quiet(position, load, rod_diameter=rod, **PLAIN).unaccounted_friction
    assert not quiet(
        position, load, rod_diameter=rod, opening_load_fraction=0.04, **PLAIN
    ).unaccounted_friction
    assert quiet(position, load, rod_diameter=0.0, **PLAIN).unaccounted_friction
    assert not quiet(position, load + 4e3, rod_diameter=0.0, **PLAIN).unaccounted_friction
    assert not quiet(position, load + 3.7e3, rod_diameter=0.0, **PLAIN).unaccounted_friction
    assert quiet(position, load + 3.6e3, rod_diameter=0.0, **PLAIN).unaccounted_friction


def test_friction_is_not_decided_by_the_last_bit_of_the_buoyancy_line() -> None:
    """A lower load line that is on the buoyancy line is not below it.

    With ``opening_load_fraction=0`` nothing is allowed between the two lines, and the
    buoyancy line of the reading is not the number of the program that made the card to
    its last bit: the two are computed apart. A line that is one bit, two bits or sixteen
    below the buoyancy line is on it. One that is a tenth of a billionth of a newton below
    it, of loads of 14 kN, is below it.
    """
    rod = 0.75 * IN
    buoyancy = -(12.0e6 - P_ATM) * math.pi * rod**2 / 4.0
    kw: dict[str, Any] = {"rod_diameter": rod, "opening_load_fraction": 0.0, **PLAIN}
    lower = buoyancy
    for bits in range(1, 17):
        lower = float(np.nextafter(lower, -math.inf))
        if bits in (1, 2, 16):
            assert 0.0 < buoyancy - lower < 1e-11
            assert not quiet(*ideal_card(2.0, 1.0, 14e3, lower), **kw).unaccounted_friction
    assert quiet(*ideal_card(2.0, 1.0, 14e3, buoyancy - 1e-10), **kw).unaccounted_friction
    assert not quiet(*ideal_card(2.0, 1.0, 14e3, buoyancy + 1e-10), **kw).unaccounted_friction


@pytest.mark.parametrize(
    ("diameter", "discharge"),
    [(0.7, 11.0e6), (0.75, 9.7e6), (0.75, 13.1e6), (0.8123, 9.7e6), (1.0, 16.0e6)],
)
def test_run_is_not_read_as_friction_where_nothing_is_allowed_below_the_buoyancy_line(
    diameter: float, discharge: float
) -> None:
    """The lower load line of a run is its buoyancy line, to the rounding of the two.

    Runs with a bottom rod of several diameters, in inches, under several discharge
    pressures: the line that is read from the card and the buoyancy line of the rod
    differ by a trillionth of a newton at most, to either side, and with
    ``opening_load_fraction=0`` none of the runs is read as one with friction.
    """
    rods = RodString(
        (
            RodSection(length=600.0, diameter=1.0 * IN),
            RodSection(length=900.0, diameter=diameter * IN),
        ),
        polished_rod_diameter=1.25 * IN,
    )
    result = run(
        rods=rods, fluid=WATER, discharge_pressure=discharge, intake_pressure=1.5e6,
        points_per_cycle=300,
    )  # fmt: skip
    assert result.status == "ok"
    reading = quiet(
        result.pump_position, result.pump_load, plunger_diameter=PUMP.plunger_diameter,
        discharge_pressure=discharge, rod_diameter=diameter * IN, opening_load_fraction=0.0,
    )  # fmt: skip
    buoyancy = -(discharge - P_ATM) * math.pi * (diameter * IN) ** 2 / 4.0
    assert abs(reading.downstroke_load - buoyancy) < 2e-12
    assert not reading.unaccounted_friction
