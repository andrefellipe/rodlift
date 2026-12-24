"""The rod-string grid of the simulator: its size, its lumped cells and its accuracy.

:func:`rodlift.rodpump.simulate` divides the rod string into equal cells, the most for
which a stress wave crosses at most one cell per time step, whatever the lengths of the
rod sections: a change of diameter may fall inside a cell. These tests establish

* the number of time steps chosen by default, and the smallest number accepted;
* the bounds of a calculation: the rod string that a stress wave travels within a cycle,
  which holds the cells of the grids of a simulation and of a diagnosis to the points of
  the cycle, and the pumping speed at which a run by itself has more cycles than it takes;
* the lumped cells: the mass, static stretch, first moment and damping of the string are
  exact, and every cell satisfies the stability bound;
* convergence with the time step, for strings with long and with very short sections
  and for pumps that take in free gas;
* an independent check of the cards: the pump card that Gibbs and Neely's Fourier-series
  solution of the damped wave equation (:func:`rodlift.rodpump.diagnose`) computes from
  the simulated surface card is the simulated pump card;
* short sections, and the load envelope at the pump, at the surface and at the changes
  of rod diameter;
* the implicit plunger node: the weights of the fluid load, and a chamber full of liquid.

The thresholds are about twice the values measured when the tests were written, which
the comments quote.
"""

from __future__ import annotations

import functools
import math
import sys
import warnings
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np
import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st

from rodlift.exceptions import (
    ConvergenceWarning,
    CorrelationDomainError,
    InvalidInputError,
    RodliftWarning,
    UnitsWarning,
)
from rodlift.inflow import LinearIPR
from rodlift.nodal import rod_pump_operating_point
from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    Pump,
    PumpingUnit,
    RodPumpResult,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
    damping_coefficients,
    default_points_per_cycle,
    diagnose,
    estimate_damping,
    rod_string_loading,
    simulate,
)
from rodlift.rodpump.diagnose import _grid
from rodlift.rodpump.model import _check_travel
from rodlift.rodpump.simulate import (
    _LOAD_WEIGHTS,
    _MAX_CYCLES,
    _cells,
    _check_speed,
    _fewest_and_most_cycles,
    _lumped_grid,
    _minimum_points,
)

IN, FT, PSI = 0.0254, 0.3048, 6894.757
P_ATM = 101_325.0
TUBING = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True)
PUMP = Pump(plunger_diameter=1.75 * IN, dead_space=0.5)
MOTION = SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0)
DEAD_OIL = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.4)
CONDITIONS: Mapping[str, float] = {
    "intake_pressure": 1.5e6,
    "wellhead_pressure": 1.0e6,
    "pump_temperature": 340.0,
    "surface_temperature": 300.0,
    "damping_viscosity": 0.01,
}


def string(*sections: tuple[float, float], modulus: float | None = None) -> RodString:
    """Rod string from (length m, diameter in) pairs, top first."""
    rods = RodString(
        tuple(RodSection(length=length, diameter=d * IN) for length, d in sections),
        polished_rod_diameter=1.25 * IN,
    )
    return rods if modulus is None else replace(rods, elastic_modulus=modulus)


@dataclass(frozen=True)
class Well:
    rods: RodString
    tubing: Tubing = TUBING
    pump: Pump = PUMP
    motion: SurfaceMotion | PumpingUnit = MOTION
    fluid: BlackOil = DEAD_OIL
    conditions: Mapping[str, float] = field(default_factory=dict)  # changes to CONDITIONS

    def run(self, **kw: Any) -> RodPumpResult:
        args = {**CONDITIONS, **self.conditions, **kw}
        return simulate(self.rods, self.tubing, self.pump, self.motion, self.fluid, **args)

    def condition(self, name: str) -> float:
        return float({**CONDITIONS, **self.conditions}[name])


TWO_TAPERS = "two tapers"
SINKER_BARS = "100 m of sinker bars"
FOUR_TAPERS = "four tapers on unanchored tubing, 20 m of sinker bars"
SINGLE = "one section at 5 strokes/min"
EXAMPLE_4_5 = "sharp load peaks (Takacs' Example 4.5)"
SOME_GAS = "39 % of free gas at the intake"
GASSY = "77 % of free gas at the intake"
VISCOUS = "77 % of free gas, and a viscous oil around the rods"
WELLS = {
    TWO_TAPERS: Well(string((600.0, 0.875), (900.0, 0.75))),
    # The same well with free gas in the pump: the valves open late, after the fluid
    # between them has been compressed or expanded (10 % and 35 % of the plunger stroke
    # take in no fluid).
    SOME_GAS: Well(
        string((600.0, 0.875), (900.0, 0.75)),
        fluid=BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.4),
    ),
    GASSY: Well(
        string((600.0, 0.875), (900.0, 0.75)),
        fluid=BlackOil(api=30.0, gas_sg=0.7, gor=50.0, water_cut=0.0),
        conditions={"discharge_pressure": 9.25e6},
    ),
    # The same pump with 0.15 Pa·s of oil around the rods, fifteen times the viscosity of
    # the other wells: the rod-fluid damping with the travelling valve open is then far
    # from the one with it closed, and the time at which a step takes the valve to open
    # or to close shows in the fluid taken in.
    VISCOUS: Well(
        string((600.0, 0.875), (900.0, 0.75)),
        fluid=BlackOil(api=30.0, gas_sg=0.7, gor=50.0, water_cut=0.0),
        conditions={"discharge_pressure": 9.25e6, "damping_viscosity": 0.15},
    ),
    # The case that the earlier grid could not resolve below 770 points per cycle.
    SINKER_BARS: Well(
        string((700.0, 0.875), (700.0, 0.75), (100.0, 1.5)),
        conditions={"discharge_pressure": 1.5e7},
    ),
    FOUR_TAPERS: Well(
        string((500.0, 1.0), (500.0, 0.875), (480.0, 0.75), (20.0, 1.5)),
        tubing=replace(TUBING, anchored=False),
    ),
    SINGLE: Well(
        string((800.0, 0.875)), motion=SurfaceMotion(stroke_length=2.5, strokes_per_minute=5.0)
    ),
    # The well of tests/rodpump/test_rodpump_published_examples.py: 120 in at 10
    # strokes/min on 5,000 ft of light rods, unanchored tubing, Gibbs damping only. The
    # peak and the minimum of its card are sharp (the load changes by 1 % of its range in
    # two time steps, against 0.2 to 0.5 % in the first well), hence the largest errors.
    EXAMPLE_4_5: Well(
        string((2115 * FT, 0.75), (2020 * FT, 0.625), (865 * FT, 0.5)),
        tubing=replace(TUBING, anchored=False),
        pump=Pump(plunger_diameter=1.5 * IN, dead_space=0.5),
        motion=SurfaceMotion(stroke_length=120 * IN, strokes_per_minute=10.0),
        # A dead liquid of specific gravity 0.95: an oil, since a water is never lighter
        # than pure water.
        fluid=BlackOil(api=141.5 / 0.95 - 131.5, gas_sg=0.7, gor=0.0),
        conditions={
            "intake_pressure": P_ATM + 0.433 * 0.95 * PSI * 200.0,
            "wellhead_pressure": P_ATM,
            "discharge_pressure": P_ATM + 0.433 * 0.95 * PSI * 5000.0,
            "pump_temperature": 300.0,
            "damping_viscosity": 0.0,
            "damping_factor": 0.1,
        },
    ),
}


@functools.cache
def default_run(name: str) -> tuple[RodPumpResult, tuple[str, ...]]:
    """The well simulated with every default, and the warnings of the run."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = WELLS[name].run()
    return result, tuple(f"{w.category.__name__}: {w.message}" for w in caught)


def _log_uniform(lo: float, hi: float) -> st.SearchStrategy[float]:
    return st.floats(math.log(lo), math.log(hi)).map(math.exp)


def _rms(values: np.ndarray) -> float:
    return float(np.sqrt(np.mean(values**2)))


# --------------------------------------------------------------------------- #
# Number of time steps per cycle
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("length", "strokes_per_minute", "expected"),
    [
        (1500.0, 8.0, 1500),  # a period of 7.5 s in steps of 5 ms
        (1500.0, 2.0, 6000),  # a slow well: 30 s / 5 ms
        (1500.0, 20.0, 600),  # a fast one: 3 s / 5 ms
        (800.0, 5.0, 2400),
        # A very shallow well: 5 ms steps would leave 7.8 cells in 200 m and 3.9 in 100 m
        # (a stress wave travels 5,133 m/s x 5 ms = 25.7 m per step); eight cells take
        # 8 a T / L = 1,539.9 and 3,079.9 steps.
        (200.0, 8.0, 1540),
        (100.0, 8.0, 3080),
        (1500.0, 75.0, 200),  # never fewer than 200 points: 0.8 s / 5 ms = 160
        (1500.0, 0.4, 25_000),  # the cap: 150 s / 5 ms = 30,000
        (10.0, 8.0, 25_000),  # the cap: eight cells in 10 m would take 30,799 steps
    ],
)
def test_default_points_per_cycle_worked_values(
    length: float, strokes_per_minute: float, expected: int
) -> None:
    motion = SurfaceMotion(stroke_length=2.5, strokes_per_minute=strokes_per_minute)
    assert default_points_per_cycle(string((length, 0.875)), motion) == expected


def test_default_points_per_cycle_of_a_tapered_string_a_unit_and_a_slower_wave() -> None:
    rods = WELLS[TWO_TAPERS].rods  # 600 m + 900 m count as 1,500 m
    assert default_points_per_cycle(rods, MOTION) == 1500
    unit = PumpingUnit(
        geometry="class_i", a=111 * IN, c=96.05 * IN, p=114 * IN, r=37 * IN, k=151.34 * IN,
        i=96 * IN, strokes_per_minute=8.0,
    )  # fmt: skip
    assert default_points_per_cycle(rods, unit) == 1500
    # A wave half as fast (a modulus of 50 GPa: 2,524 m/s) crosses half the length per
    # step, so eight cells fit in a string half as long: 8 a T / L = 1,514.3 for 100 m.
    assert default_points_per_cycle(string((1500.0, 0.875), modulus=5.0e10), MOTION) == 1500
    assert default_points_per_cycle(string((100.0, 0.875), modulus=5.0e10), MOTION) == 1515


@settings(max_examples=300, deadline=None)
@given(
    lengths=st.lists(_log_uniform(2.0, 4000.0), min_size=1, max_size=4),
    strokes_per_minute=_log_uniform(0.3, 80.0),
    modulus=st.floats(5.0e10, 2.2e11),
)
def test_default_points_per_cycle_is_the_smallest_that_meets_its_rules(
    lengths: list[float], strokes_per_minute: float, modulus: float
) -> None:
    """A step of at most 5 ms, at least 8 cells and 200 points; one point fewer breaks one."""
    rods = string(*((x, 0.875) for x in lengths), modulus=modulus)
    motion = SurfaceMotion(stroke_length=2.5, strokes_per_minute=strokes_per_minute)
    period = motion.period
    n = default_points_per_cycle(rods, motion)

    def cells_before_rounding(points: int) -> float:
        return rods.length / (rods.sound_speed * (period / points))

    assert 200 <= n <= 25_000
    if n < 25_000:
        assert period / n <= 0.005 * (1.0 + 1e-9)
        assert _cells(rods, period, n) >= 8
    # Also at the cap, which is reached only when a rule asks for more than 25,000 points.
    fewer = n - 1
    assert fewer < 200 or period / fewer > 0.005 or cells_before_rounding(fewer) < 8.0


def test_the_fewest_points_divide_the_string_into_two_cells() -> None:
    # Two cells in 1,500 m: 2 a T / L = 51.3 steps per cycle.
    assert _minimum_points(WELLS[TWO_TAPERS].rods, MOTION.period) == 52


@settings(max_examples=50, deadline=None)
@given(
    # At least 30 m, so that two cells never take more than the 25,000 points allowed.
    lengths=st.lists(_log_uniform(30.0, 3000.0), min_size=1, max_size=4),
    strokes_per_minute=st.floats(1.0, 20.0),
    modulus=st.floats(5.0e10, 2.2e11),
)
def test_simulate_runs_with_the_minimum_points_and_not_with_one_fewer(
    lengths: list[float], strokes_per_minute: float, modulus: float
) -> None:
    well = replace(
        WELLS[TWO_TAPERS],
        rods=string(*((x, 0.875) for x in lengths), modulus=modulus),
        motion=SurfaceMotion(stroke_length=2.5, strokes_per_minute=strokes_per_minute),
    )
    # Soft rods, long and fast, are beyond the bound of the next section.
    assume(well.rods.length <= well.rods.sound_speed * well.motion.period)
    n = _minimum_points(well.rods, well.motion.period)
    assert 2 <= n <= 25_000
    assert _cells(well.rods, well.motion.period, n) >= 2
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)  # two cells: a crude card
        r = well.run(points_per_cycle=n, cycles=1, discharge_pressure=1.0e7)
    assert len(r.surface_load) == n
    if n > 2:
        with pytest.raises(
            InvalidInputError, match=rf"points_per_cycle = {n - 1} is too small .* at least {n} to"
        ):
            well.run(points_per_cycle=n - 1, cycles=1, discharge_pressure=1.0e7)


# --------------------------------------------------------------------------- #
# The bounds of a calculation (issue #435)
# --------------------------------------------------------------------------- #
A_WAVE = string((1.0, 0.75)).sound_speed  # m/s: steel, as the library has it by default
CIRCLE = np.linspace(0.0, 2.0 * np.pi, 48, endpoint=False)
A_CARD = (1.0 - np.cos(CIRCLE), 40_000.0 + 10_000.0 * np.sin(CIRCLE))  # m, N


def at(strokes_per_minute: float) -> SurfaceMotion:
    return SurfaceMotion(stroke_length=2.5, strokes_per_minute=strokes_per_minute)


def too_long(travel: str, length: str, cycle: str) -> str:
    return (
        f"a stress wave takes {travel} s to travel this rod string ({length} m), which is more "
        f"than the cycle of {cycle} strokes/min), and the calculation takes a rod string that "
        "a wave travels within a cycle: check the lengths of its sections and the pumping "
        "speed, with their units"
    )


def test_a_simulation_takes_the_rod_string_that_a_wave_travels_in_a_cycle_and_no_longer() -> None:
    edge = 60.0 * A_WAVE / 1300.0  # strokes/min: a wave travels these 1,300 m in one cycle
    assert 236.0 < edge < 237.0
    well = replace(WELLS[TWO_TAPERS], rods=string((600.0, 0.875), (700.0, 0.75)))
    quick: dict[str, Any] = {"cycles": 1, "discharge_pressure": 1.0e7}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)  # a pump at 237 strokes/min tags
        r = replace(well, motion=at(edge * (1.0 - 1e-9))).run(**quick)
    assert len(r.depth) - 3 <= len(r.surface_load) == 200  # the ends and the change of diameter
    # Beyond it, whether the cycles are given or not: before the fluid and the discharge
    # pressure are computed, so the inputs of the message are what is wrong.
    for given_too in (quick, {}):
        with pytest.raises(InvalidInputError) as refused:
            replace(well, motion=at(edge * (1.0 + 1e-9))).run(**given_too)
        assert str(refused.value) == too_long("0.2533", "1300", "the pump (0.2533 s at 236.9")
    # A length in millimetres where metres are meant.
    long = replace(WELLS[TWO_TAPERS], rods=string((600.0e3, 0.875), (700.0e3, 0.75)))
    with pytest.raises(InvalidInputError) as refused:
        long.run()
    assert str(refused.value) == too_long("253.3", "1.3e+06", "the pump (7.5 s at 8")


@pytest.mark.parametrize("method", ["finite_difference", "fourier"])
def test_a_diagnosis_takes_the_rod_string_that_a_wave_travels_in_a_cycle_and_no_longer(
    method: Any,
) -> None:
    edge = 7.5 * A_WAVE  # m, at the 8 strokes/min of the card
    assert 38_498.0 < edge < 38_499.0
    card: dict[str, Any] = {
        "strokes_per_minute": 8.0, "discharge_pressure": 1.0e7, "method": method,
    }  # fmt: skip
    with pytest.warns(UnitsWarning, match="less than half of the weight of the rods"):
        at_the_bound = diagnose(string((edge, 0.75)), *A_CARD, **card)
    assert len(at_the_bound.depth) == len(A_CARD[0]) + 1  # a cell for each point of the card
    for length, travel, shown in (
        (edge * (1.0 + 1e-9), "7.5", "3.85e+04"),
        (1.0e12, "1.948e+08", "1e+12"),
        (1.0e30, "1.948e+26", "1e+30"),
    ):
        with pytest.raises(InvalidInputError) as refused:
            diagnose(string((length, 0.75)), *A_CARD, **card)
        assert str(refused.value) == too_long(travel, shown, "the card (7.5 s at 8")
    # A speed of no pump shortens the cycle, and a string of a well is refused.
    with pytest.raises(InvalidInputError) as refused:
        diagnose(string((1500.0, 0.75)), *A_CARD, **{**card, "strokes_per_minute": 1.0e8})
    assert str(refused.value) == too_long("0.2922", "1500", "the card (6e-07 s at 1e+08")


def test_rods_in_which_a_wave_hardly_moves_are_refused() -> None:
    """The slowest wave of the densities and the moduli that a rod string takes (#429)."""
    still = replace(string((1500.0, 0.75)), density=1.0e30, elastic_modulus=1.0e-30)
    assert still.sound_speed == pytest.approx(1.0e-30)
    said = too_long("1.5e+33", "1500", "the pump (7.5 s at 8")
    with pytest.raises(InvalidInputError) as refused:
        replace(WELLS[TWO_TAPERS], rods=still).run()
    assert str(refused.value) == said


def test_what_simulates_and_what_diagnoses_make_the_same_refusals() -> None:
    long = string((1.0e6, 0.75))
    state: dict[str, Any] = {**CONDITIONS}
    del state["intake_pressure"]
    inflow = LinearIPR(6.0e6, 40.0 / 86_400.0 / 2.0e6)
    with pytest.raises(InvalidInputError, match=r"^a stress wave takes 194\.8 s to travel"):
        rod_pump_operating_point(inflow, long, TUBING, PUMP, MOTION, DEAD_OIL, **state)
    short = string((300.0, 0.75))
    with pytest.raises(InvalidInputError, match=r"^at 400 strokes/min a simulation would run 101"):
        rod_pump_operating_point(inflow, short, TUBING, PUMP, at(400.0), DEAD_OIL, **state)
    with pytest.raises(InvalidInputError, match=r"^a stress wave takes 194\.8 s to travel"):
        estimate_damping(
            long, *A_CARD, strokes_per_minute=8.0, hydraulic_power=1.0e3, discharge_pressure=1.0e7
        )


def test_a_run_by_itself_has_so_many_cycles_and_a_run_of_given_cycles_as_many_as_are_given() -> (
    None
):
    """From 400 strokes/min the 15 s that a run covers at least are more than 100 cycles."""
    well = replace(WELLS[TWO_TAPERS], rods=string((300.0, 0.75)))
    here: dict[str, Any] = {"discharge_pressure": 1.0e7}
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        replace(well, motion=at(399.99)).run(**here)
    (said,) = [str(each.message) for each in caught if each.category is ConvergenceWarning]
    assert said.startswith("the run did not become periodic in 100 cycles: ")
    assert _MAX_CYCLES == 100
    with pytest.raises(InvalidInputError) as refused:
        replace(well, motion=at(400.0)).run(**here)
    assert str(refused.value) == (
        "at 400 strokes/min a simulation would run 101 cycles, for the 15 s of the well that it "
        "covers at least, and it runs 100 at most by itself: check the pumping speed and its "
        "unit, or give the number of cycles to simulate (cycles)"
    )
    # The number that is given is the number that runs, above the bound of a run by itself too.
    simulator = sys.modules["rodlift.rodpump.simulate"]
    ran = []
    run_cycles = simulator._run_cycles

    def counted(*args: Any, **kwargs: Any) -> Any:
        ran.append(run_cycles(*args, **kwargs))
        return ran[-1]

    with pytest.MonkeyPatch.context() as patch, warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        patch.setattr(simulator, "_run_cycles", counted)
        for cycles in (1, 101):
            replace(well, motion=at(400.0)).run(cycles=cycles, **here)
    assert [run.cycle for run in ran] == [1, 101]


def test_the_cycles_of_a_refusal_are_whole_and_short_at_any_speed() -> None:
    """A whole number where it has few digits, and a few figures where it would have many."""
    said = {}
    for speed in (400.0, 5000.0, 1.0e10, 1.0e300):
        with pytest.raises(InvalidInputError) as refused:
            _check_speed(60.0 / speed)
        said[speed] = str(refused.value).partition(", for the 15 s")[0]
    assert said == {
        400.0: "at 400 strokes/min a simulation would run 101 cycles",
        5000.0: "at 5000 strokes/min a simulation would run 1251 cycles",
        1.0e10: "at 1e+10 strokes/min a simulation would run 2.5e+09 cycles",
        1.0e300: "at 1e+300 strokes/min a simulation would run 2.5e+299 cycles",
    }


@settings(deadline=None)
@given(
    travel=_log_uniform(1e-4, 1e4),
    strokes_per_minute=_log_uniform(0.5, 2000.0),
    points=st.integers(2, 25_000),
    shares=st.lists(st.floats(0.05, 1.0), min_size=1, max_size=5),
    modulus=st.floats(5.0e10, 2.2e11),
)
def test_no_grid_has_more_cells_than_the_cycle_has_points(
    travel: float, strokes_per_minute: float, points: int, shares: list[float], modulus: float
) -> None:
    """What the bound keeps, for both grids, and that it refuses nothing else.

    A simulation has as many cells as the steps of time that a wave takes along the rod
    string, and a diagnosis as many in each section, rounded up.
    """
    period = 60.0 / strokes_per_minute
    length = travel * string((1.0, 0.75), modulus=modulus).sound_speed * period
    rods = string(*((length * share / sum(shares), 0.75) for share in shares), modulus=modulus)
    try:
        _check_travel(rods, period, "the pump")
    except InvalidInputError:
        assert travel > 1.0 - 1e-9  # at the bound, the sum of the lengths may be rounded up
        return
    assert travel < 1.0 + 1e-9
    assert _cells(rods, period, points) <= points
    assert _grid(rods, period / points).dx.size <= points + len(shares)


@given(strokes_per_minute=_log_uniform(1e-3, 1e6), cycles=st.integers(1, 10**9))
def test_no_run_by_itself_has_more_cycles_than_the_most(
    strokes_per_minute: float, cycles: int
) -> None:
    period = 60.0 / strokes_per_minute
    assert _fewest_and_most_cycles(cycles, period) == (cycles, cycles)
    if strokes_per_minute >= 400.0 * (1.0 + 1e-12):
        with pytest.raises(InvalidInputError, match="or give the number of cycles to simulate"):
            _fewest_and_most_cycles(None, period)
    elif strokes_per_minute <= 400.0 * (1.0 - 1e-12):
        fewest, most = _fewest_and_most_cycles(None, period)
        assert 1 <= fewest <= most == 100
        assert (fewest - 1) * period <= 15.0 * (1.0 + 1e-12) < fewest * period * (1.0 + 1e-9)


# --------------------------------------------------------------------------- #
# Lumped cells
# --------------------------------------------------------------------------- #
def _shape_function_integral(node: float, dx: float, lo: float, hi: float) -> float:
    """Integral over [lo, hi] of the linear shape function of the node at ``node``.

    The function falls from 1 at the node to 0 at its neighbours, ``dx`` away, and is
    linear on each side, so the trapezoidal rule is exact there.
    """
    total = 0.0
    for a, b in ((max(lo, node - dx), min(hi, node)), (max(lo, node), min(hi, node + dx))):
        if b > a:
            total += 0.5 * (b - a) * ((1.0 - abs(a - node) / dx) + (1.0 - abs(b - node) / dx))
    return total


def _cell_contributions(
    edges: list[float], weight: list[float], cell: int, dx: float
) -> tuple[float, float]:
    """What a cell adds to its lower and upper node of a quantity ``weight`` per length."""
    x0, x1 = cell * dx, (cell + 1) * dx
    lower = upper = 0.0
    for k, w in enumerate(weight):
        lo, hi = max(x0, edges[k]), min(x1, edges[k + 1])
        if hi > lo:
            lower += w * _shape_function_integral(x0, dx, lo, hi)
            upper += w * _shape_function_integral(x1, dx, lo, hi)
    return lower, upper


_damping = st.just(0.0) | st.floats(0.01, 5.0)  # damping coefficient, 1/s
_section = st.tuples(
    _log_uniform(1.0, 5000.0),  # length, m
    _log_uniform(1.0, 16.0),  # cross-section relative to the thinnest rod
    _damping,  # on the upstroke
    _damping,  # on the downstroke
)


@settings(max_examples=300, deadline=None)
@given(
    sections=st.lists(_section, min_size=1, max_size=4),
    cells=st.integers(2, 200),
    density=st.floats(1500.0, 8500.0),
    modulus=st.floats(3.0e10, 2.2e11),
)
def test_lumped_grid_keeps_the_mass_stretch_and_damping_of_the_string(
    sections: list[tuple[float, float, float, float]], cells: int, density: float, modulus: float
) -> None:
    """Whatever the section lengths and the cells: exact totals, and a stable scheme."""
    lengths = [s[0] for s in sections]
    rho_a = [density * 1.0e-4 * s[1] for s in sections]  # kg/m
    e_a = [modulus * 1.0e-4 * s[1] for s in sections]  # N
    damping = [(s[2], s[3]) for s in sections]
    edges = [0.0]
    for x in lengths:
        edges.append(edges[-1] + x)
    length = edges[-1]
    mass, compliance, damping_up, damping_down = _lumped_grid(edges, rho_a, e_a, damping, cells)
    assert mass.shape == damping_up.shape == damping_down.shape == (cells + 1,)
    assert compliance.shape == (cells,)
    assert np.all(mass > 0.0)
    assert np.all(compliance > 0.0)

    # Totals of the string: mass, static stretch per unit load, first moment of the mass
    # about the pump, and the damping force per unit velocity on each stroke.
    total_mass = sum(m * x for m, x in zip(rho_a, lengths, strict=True))
    assert mass.sum() == pytest.approx(total_mass, rel=1e-12)
    static_stretch = sum(x / k for x, k in zip(lengths, e_a, strict=True))
    assert compliance.sum() == pytest.approx(static_stretch, rel=1e-12)
    dx = length / cells
    moment = sum(
        m * (hi**2 - lo**2) / 2.0 for m, lo, hi in zip(rho_a, edges[:-1], edges[1:], strict=True)
    )
    assert float(mass @ (np.arange(cells + 1) * dx)) == pytest.approx(moment, rel=1e-12)
    for column, total in ((0, damping_up.sum()), (1, damping_down.sum())):
        force = sum(c[column] * m * x for c, m, x in zip(damping, rho_a, lengths, strict=True))
        assert total == pytest.approx(force, rel=1e-12)

    # Cell by cell, against the shape-function integrals computed here: the compliance,
    # the node masses and damping assembled from the cells, and the stability bound of
    # the central-difference scheme with a time step of one cell per wave transit,
    # (Δt²/S)(1/m₋ + 1/m₊) ≤ 4 (an equality in a cell of one diameter).
    dt = dx / math.sqrt(modulus / density)
    assembled = np.zeros((3, cells + 1))
    weights = (rho_a, *([c[i] * m for c, m in zip(damping, rho_a, strict=True)] for i in (0, 1)))
    for cell in range(cells):
        for row, weight in zip(assembled, weights, strict=True):
            lower, upper = _cell_contributions(edges, weight, cell, dx)
            row[cell] += lower
            row[cell + 1] += upper
        m_minus, m_plus = _cell_contributions(edges, rho_a, cell, dx)
        # The two shape functions of a cell add up to one: together they give ∫ dx / (E A).
        stretch = sum(_cell_contributions(edges, [1.0 / k for k in e_a], cell, dx))
        assert compliance[cell] == pytest.approx(stretch, rel=1e-9)
        assert (dt**2 / compliance[cell]) * (1.0 / m_minus + 1.0 / m_plus) <= 4.0 * (1.0 + 1e-12)
    for got, want in zip((mass, damping_up, damping_down), assembled, strict=True):
        # The absolute tolerance is for a node next to a section without damping, when a
        # section end and a cell boundary differ by rounding only.
        np.testing.assert_allclose(got, want, rtol=1e-9, atol=1e-12 * float(np.max(want)))


def test_lumped_grid_of_a_uniform_string() -> None:
    rho_a, e_a, length, cells = 3.0, 8.0e7, 1200.0, 48
    mass, compliance, damping_up, damping_down = _lumped_grid(
        [0.0, length], [rho_a], [e_a], [(0.3, 0.7)], cells
    )
    dx = length / cells
    expected = np.full(cells + 1, rho_a * dx)
    expected[[0, -1]] *= 0.5  # half a cell at the plunger and at the polished rod
    np.testing.assert_allclose(mass, expected, rtol=1e-12)
    np.testing.assert_allclose(compliance, dx / e_a, rtol=1e-12)
    np.testing.assert_allclose(damping_up, 0.3 * expected, rtol=1e-12)
    np.testing.assert_allclose(damping_down, 0.7 * expected, rtol=1e-12)
    # The same string described as three sections of one diameter, cut inside cells.
    split = _lumped_grid([0.0, 7.3, 611.0, length], [rho_a] * 3, [e_a] * 3, [(0.3, 0.7)] * 3, cells)
    for got, want in zip(split, (mass, compliance, damping_up, damping_down), strict=True):
        np.testing.assert_allclose(got, want, rtol=1e-12)


# --------------------------------------------------------------------------- #
# Convergence with the time step
# --------------------------------------------------------------------------- #
def _same_times(fine: np.ndarray, coarse: np.ndarray) -> np.ndarray:
    """The points of a finer card at the times of a coarser one (card point k is at (k+1) Δt)."""
    step, rest = divmod(len(fine), len(coarse))
    assert rest == 0
    return fine[step - 1 :: step]


def _grid_errors(coarse: RodPumpResult, fine: RodPumpResult) -> dict[str, float]:
    """Errors against the finer grid, percent: four numbers of the run and the whole card."""
    np.testing.assert_allclose(
        _same_times(fine.surface_position, coarse.surface_position),
        coarse.surface_position,
        atol=1e-9,
    )
    numbers = {
        "peak": (coarse.peak_polished_rod_load, fine.peak_polished_rod_load),
        "minimum": (coarse.minimum_polished_rod_load, fine.minimum_polished_rod_load),
        "stroke": (coarse.pump_displacement, fine.pump_displacement),
        "rate": (coarse.liquid_rate, fine.liquid_rate),
    }
    errors = {name: 100.0 * abs(a / b - 1.0) for name, (a, b) in numbers.items()}
    difference = coarse.surface_load - _same_times(fine.surface_load, coarse.surface_load)
    errors["card"] = 100.0 * _rms(difference) / float(np.ptp(fine.surface_load))
    return errors


# Largest errors allowed, percent: peak and minimum polished-rod load, plunger stroke and
# liquid rate, RMS of the surface card over its load range. In the comments, the errors
# measured at the default grid (and at twice its points) against four times its points.
GRID_ERRORS = {
    TWO_TAPERS: (0.6, 0.8, 0.003, 0.12),  # 0.288 (0.106), 0.363 (0.075), 0.0013, 0.058
    SINKER_BARS: (0.12, 0.17, 0.005, 0.1),  # 0.062 (0.022), 0.087 (0.008), 0.0024, 0.050
    FOUR_TAPERS: (0.06, 0.2, 0.002, 0.16),  # 0.030 (0.017), 0.071 (0.005), 0.0006, 0.079
    SINGLE: (0.37, 0.85, 0.001, 0.06),  # 0.193 (0.067), 0.374 (0.143), 0.0004, 0.032
    EXAMPLE_4_5: (0.7, 1.8, 0.009, 0.085),  # 0.325 (0.117), 0.997 (0.399), 0.0037, 0.040
    SOME_GAS: (0.075, 1.3, 0.0015, 0.07),  # 0.045 (0.016), 0.592 (0.182), 0.0005, 0.037
    GASSY: (0.01, 0.2, 0.006, 0.045),  # 0.001 (0.0004), 0.102 (0.063), 0.0004, 0.023
    # With the damping of a step all that of one valve state, the liquid rate of this
    # well was 0.017 % off at the default grid, its stroke 0.003 % and its card 0.028 %.
    VISCOUS: (0.004, 0.21, 0.001, 0.023),  # 0.002 (0.0005), 0.106 (0.040), 0.0005, 0.011
}


@pytest.mark.slow
@pytest.mark.parametrize("name", GRID_ERRORS)
def test_default_grid_against_finer_grids(name: str) -> None:
    """The default grid against four times its points; the error falls with the time step.

    The three runs take the same number of cycles, so that they differ by the grid
    alone. The error of the card as a whole falls in proportion to the time step: a
    third of it is left at twice the points when both are measured against four times
    the points (0.33 to 0.42 in the wells without free gas; 0.49 to 0.63 in the three
    with it, where the error is already one to four hundredths of a percent at the
    default grid). The peak and the minimum load are single points of the card: their
    errors, a few hundredths of a percent where the card is smooth there, also depend
    on where the changes of diameter fall inside the cells and do not fall steadily, so
    they are only bounded. The liquid rate follows the effective plunger stroke, the
    travel of the plunger with the standing valve open: free gas does not make it less
    accurate.
    """
    well = WELLS[name]
    peak, minimum, stroke, card = GRID_ERRORS[name]
    default = default_points_per_cycle(well.rods, well.motion)
    coarse, medium, fine = (
        well.run(cycles=6, points_per_cycle=multiple * default if multiple > 1 else None)
        for multiple in (1, 2, 4)
    )
    assert coarse.status == medium.status == fine.status == "ok"
    assert len(coarse.surface_load) == default
    allowed = {"peak": peak, "minimum": minimum, "stroke": stroke, "rate": stroke, "card": card}
    at_default, at_twice = _grid_errors(coarse, fine), _grid_errors(medium, fine)
    for quantity, limit in allowed.items():
        assert at_default[quantity] <= limit, quantity
        assert at_twice[quantity] <= limit, quantity
    gas = name in (SOME_GAS, GASSY, VISCOUS)
    assert at_twice["card"] < (0.75 if gas else 0.6) * at_default["card"]


# --------------------------------------------------------------------------- #
# The accuracy that the documentation states for the default grid
# --------------------------------------------------------------------------- #
# docs/theory/rod-pump.md, *Accuracy*, and the docstring of default_points_per_cycle: the
# errors that nine wells in ten do not exceed and the largest ones, percent, of the peak
# load (of its value), of the minimum load (of the range of the loads) and of the plunger
# stroke (of its value). From 2,237 random wells against eight times the default points.
NINE_IN_TEN = {"peak": 0.3, "minimum": 0.4, "stroke": 0.01}
LARGEST = {"peak": 1.0, "minimum": 0.7, "stroke": 0.1}
LARGEST_OUTSIDE = {"peak": 2.5, "minimum": 1.7, "stroke": 0.3}


def _unit(stroke_length: float, strokes_per_minute: float) -> PumpingUnit:
    """A conventional unit with the linkage, in m, scaled to the stroke."""

    def scaled(s: float) -> PumpingUnit:
        return PumpingUnit(
            geometry="class_i",
            strokes_per_minute=strokes_per_minute,
            a=2.9039 * s,
            c=2.9427 * s,
            p=3.8279 * s,
            r=1.0384 * s,
            k=2.9718 * s,
            i=2.5429 * s,
        )

    return scaled(stroke_length / scaled(1.0).stroke_length)


def _sampled_well(k: int) -> Well:
    """Well ``k`` of a sample of up to 10 strokes/min and 750 m of rods or more.

    Its inputs are the fractional parts of the multiples of square roots of primes, which
    fill their ranges evenly. The sample is then the same with any version of NumPy.
    """
    primes = (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)
    part = [math.modf(k * math.sqrt(p))[0] for p in primes]

    def between(j: int, lo: float, hi: float) -> float:
        return lo + part[j] * (hi - lo)

    def one_of(j: int, options: tuple[Any, ...]) -> Any:
        return options[int(part[j] * len(options))]

    length, spm = between(0, 750.0, 3000.0), between(1, 4.0, 10.0)
    # The polished rod accelerates at 0.4 g at most, as a harmonic motion.
    stroke = between(2, 0.8, min(6.0, 0.4 * 1790.0 / spm**2))
    top = between(3, 0.25, 0.75)
    tapers = one_of(
        4,
        (
            ((1.0, 0.75),),
            ((top, 0.875), (1.0 - top, 0.75)),
            ((top, 1.0), (1.0 - top, 0.875)),
            ((top / 2, 1.0), (0.5, 0.875), ((1.0 - top) / 2, 0.75)),
        ),
    )
    motion = SurfaceMotion if k % 2 else _unit
    return Well(
        string(*((share / sum(x for x, _ in tapers) * length, d) for share, d in tapers)),
        tubing=Tubing(inner_diameter=2.992 * IN, outer_diameter=3.5 * IN, anchored=part[5] < 0.5),
        pump=Pump(
            plunger_diameter=one_of(6, (1.25, 1.5, 1.75, 2.0, 2.25)) * IN,
            dead_space=0.3 + 0.0008 * length,
        ),
        motion=motion(stroke_length=stroke, strokes_per_minute=spm),
        fluid=BlackOil(
            api=between(7, 12.0, 42.0),
            gas_sg=0.75,
            gor=max(between(8, -50.0, 50.0), 0.0),  # half of the wells have no gas
            water_cut=between(9, 0.0, 0.95),
        ),
        conditions={
            "intake_pressure": between(10, 1.0e6, 5.0e6),
            "pump_temperature": 300.0 + 0.03 * length,
            "damping_viscosity": 10.0 ** between(11, -3.0, -1.3),
        },
    )


def _default_grid_errors(well: Well) -> dict[str, float] | None:
    """The errors that the documentation states, against four times the default points.

    An error that falls in proportion to the time step is 7/8 of itself against eight
    times the points, the reference of the documentation, and 3/4 against four times.
    None for a pump that delivers nothing.
    """
    points = default_points_per_cycle(well.rods, well.motion)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)  # ranges of the fluid model
        coarse, fine = (well.run(cycles=6, points_per_cycle=m * points) for m in (1, 4))
    if coarse.status != "ok" or fine.status != "ok":
        return None
    peak, minimum = fine.peak_polished_rod_load, fine.minimum_polished_rod_load
    errors = {
        "peak": (coarse.peak_polished_rod_load - peak) / peak,
        "minimum": (coarse.minimum_polished_rod_load - minimum) / (peak - minimum),
        "stroke": coarse.pump_stroke / fine.pump_stroke - 1.0,
    }
    return {name: 100.0 * abs(error) * (7 / 8) / (3 / 4) for name, error in errors.items()}


@pytest.mark.slow
def test_default_grid_has_the_accuracy_stated_for_its_wells() -> None:
    """Up to 10 strokes/min and from 750 m on, the stated errors hold in a sample."""
    runs = [_default_grid_errors(_sampled_well(k)) for k in range(1, 41)]
    sample = [errors for errors in runs if errors is not None]
    assert len(sample) >= 36  # 38: the pumps of the other two deliver nothing
    for quantity, limit in NINE_IN_TEN.items():
        within = sum(errors[quantity] <= limit for errors in sample)
        assert within >= 0.9 * len(sample), quantity
        assert max(errors[quantity] for errors in sample) <= LARGEST[quantity], quantity


# The two wells of issue #282, among the worst of its sample: a fast one on a short string
# and a fast one.
FAST_AND_SHORT = {
    "815 m, 16.8 strokes/min": Well(
        string((705.923, 1.125), (41.292, 0.875), (68.306, 0.625)),
        tubing=Tubing(inner_diameter=3.958 * IN, outer_diameter=4.5 * IN, anchored=False),
        pump=Pump(plunger_diameter=2.175 * IN, dead_space=0.3405),
        motion=SurfaceMotion(stroke_length=3.2849, strokes_per_minute=16.7553),
        fluid=BlackOil(api=33.988, gas_sg=0.6907, gor=0.0, water_cut=0.5345),
        conditions={
            "intake_pressure": 157_102.6,
            "wellhead_pressure": 192_952.6,
            "pump_temperature": 335.8088,
            "surface_temperature": 311.5093,
            "damping_viscosity": 0.0008136677,
            "discharge_pressure": 5_466_577.0,
        },
    ),
    "978 m, 12.9 strokes/min": Well(
        string((49.42, 1.0), (412.287, 0.875), (515.98, 0.625)),
        pump=Pump(plunger_diameter=1.5767 * IN, dead_space=0.2425),
        tubing=Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN),
        motion=SurfaceMotion(stroke_length=4.5805, strokes_per_minute=12.9461),
        fluid=BlackOil(api=15.938, gas_sg=0.9157, gor=0.0, water_cut=0.0),
        conditions={
            "intake_pressure": 759_556.1,
            "wellhead_pressure": 2_204_866.0,
            "pump_temperature": 377.061,
            "surface_temperature": 313.1186,
            "damping_viscosity": 0.01123947,
            "discharge_pressure": 7_222_701.0,
        },
    ),
}


@pytest.mark.slow
@pytest.mark.parametrize("name", FAST_AND_SHORT)
def test_default_grid_is_less_accurate_above_10_strokes_per_minute(name: str) -> None:
    """The figures of the slower and longer wells do not hold there; the larger ones do."""
    errors = _default_grid_errors(FAST_AND_SHORT[name])
    assert errors is not None
    assert any(errors[quantity] > limit for quantity, limit in NINE_IN_TEN.items())
    for quantity, limit in LARGEST_OUTSIDE.items():
        assert errors[quantity] <= limit, quantity


# --------------------------------------------------------------------------- #
# The cards against the analytical solution of the wave equation
# --------------------------------------------------------------------------- #
@functools.cache
def periodic_run(name: str, multiple: int) -> RodPumpResult:
    """A run with Gibbs damping only, long enough to be periodic.

    Without a viscosity the damping coefficient is one number, the same on both strokes
    and in every rod section, as the diagnostic model takes it. After 12 cycles (90 s
    and more) what is left of the start from rest is below a hundred-thousandth of the
    loads; more cycles do not change the numbers below.
    """
    well = WELLS[name]
    points = multiple * default_points_per_cycle(well.rods, well.motion)
    return well.run(points_per_cycle=points, cycles=12, damping_viscosity=0.0)


def _damping_coefficient(well: Well) -> float:
    """The simulator's damping coefficient without a viscosity, 1/s: Gibbs' π a ν / (2 L)."""
    factor = well.conditions.get("damping_factor", 0.05)  # 0.05 is simulate's default
    coefficients = [
        damping_coefficients(
            sound_speed=well.rods.sound_speed,
            rod_length=well.rods.length,
            damping_factor=factor,
            viscosity=0.0,
            rod_diameter=section.diameter,
            rod_density=well.rods.density,
            tubing_inner_diameter=well.tubing.inner_diameter,
            plunger_area=well.pump.area,
        )
        for section in well.rods.sections
    ]
    c = coefficients[0].upstroke
    assert all(x.upstroke == x.downstroke == c for x in coefficients)
    assert c == pytest.approx(math.pi * well.rods.sound_speed * factor / (2.0 * well.rods.length))
    return c


def _against_the_fourier_solution(
    well: Well,
    r: RodPumpResult,
    *,
    rods: RodString | None = None,
    damping: float = 1.0,
    shift: int = 0,
) -> tuple[float, float, float]:
    """Pump card of the Fourier solution for the simulated surface card, less the simulated one.

    Returns the RMS and the largest difference of the loads, percent of the fluid load,
    and the RMS difference of the positions, percent of the plunger stroke. The
    comparison is like for like:

    * every harmonic that the card resolves is kept (``fourier_terms`` is not given);
    * both loads are the true load on the bottom rod, at the times of the card;
    * the diagnostic model measures the plunger position from its lowest point and the
      simulator from the plunger at rest, so the lowest simulated position is subtracted.

    ``rods``, ``damping`` (a factor on the coefficient) and ``shift`` (card points by
    which the simulated pump card is delayed) falsify the comparison on purpose.
    """
    solution = diagnose(
        well.rods if rods is None else rods,
        r.surface_position,
        r.surface_load,
        strokes_per_minute=well.motion.strokes_per_minute,
        discharge_pressure=r.discharge_pressure,
        wellhead_pressure=well.condition("wellhead_pressure"),
        damping_coefficient=damping * _damping_coefficient(well),
        method="fourier",
    )
    load, position = np.roll(r.pump_load, shift), np.roll(r.pump_position, shift)
    fluid_load = (r.discharge_pressure - well.condition("intake_pressure")) * well.pump.area
    assert float(np.ptp(r.pump_load)) == pytest.approx(fluid_load, rel=1e-9)  # both valves open
    difference = solution.pump_load - load
    moved = solution.pump_position - (position - np.min(position))
    return (
        100.0 * _rms(difference) / fluid_load,
        100.0 * float(np.max(np.abs(difference))) / fluid_load,
        100.0 * _rms(moved) / float(np.ptp(position)),
    )


# Largest differences allowed: RMS and largest difference of the load, percent of the
# fluid load, and RMS difference of the position, percent of the stroke. In the comments,
# the three measured at the default grid, at twice and at four times its points.
FOURIER = {
    # load 0.0280, 0.0096, 0.0032; largest 0.412, 0.166, 0.133; position 0.00056, 0.00014, 0.00004
    TWO_TAPERS: (0.06, 0.75, 0.0018),
    # load 0.0389, 0.0196, 0.0060; largest 0.316, 0.241, 0.112; position 0.00031, 0.00010, 0.00003
    SINKER_BARS: (0.1, 1.2, 0.0006),
    # load 0.0212, 0.0097, 0.0018; largest 0.203, 0.093, 0.049; position 0.00041, 0.00014, 0.00003
    FOUR_TAPERS: (0.045, 0.6, 0.0008),
    # load 0.0152, 0.0049, 0.0017; largest 0.407, 0.195, 0.093; position 0.00019, 0.00005, 0.00001
    SINGLE: (0.03, 0.8, 0.0004),
}


@pytest.mark.slow
@pytest.mark.parametrize("name", FOURIER)
def test_pump_card_is_the_fourier_solution_for_the_surface_card(name: str) -> None:
    """The simulated cards satisfy the damped wave equation of the rod string.

    Gibbs and Neely's solution carries the harmonics of the measured polished-rod
    position and load down the string analytically, section by section; it knows nothing
    of the pump, the valves or the simulator's grid. Fed with the simulated surface card
    and the simulator's damping coefficient, it returns the simulated pump card: to a few
    hundredths of a percent of the fluid load and a thousandth of a percent of the
    stroke at the default grid, and closer as the time step is refined.
    """
    well = WELLS[name]
    load_rms, load_max, position_rms = FOURIER[name]
    at_default = _against_the_fourier_solution(well, periodic_run(name, 1))
    at_twice = _against_the_fourier_solution(well, periodic_run(name, 2))
    for difference in (at_default, at_twice):
        assert difference[0] <= load_rms
        assert difference[1] <= load_max
        assert difference[2] <= position_rms
    # Doubling the points leaves 0.32 to 0.50 of the load difference and 0.25 to 0.33 of
    # the position difference.
    assert at_twice[0] < 0.7 * at_default[0]
    assert at_twice[2] < 0.7 * at_default[2]


@pytest.mark.slow
def test_fourier_comparison_tells_a_wrong_model() -> None:
    """The comparison above is sharp: small changes miss its threshold more than tenfold."""
    well = WELLS[TWO_TAPERS]
    allowed = FOURIER[TWO_TAPERS][2]
    r = periodic_run(TWO_TAPERS, 1)
    assert _against_the_fourier_solution(well, r)[2] <= allowed  # 0.00056 % of the stroke
    stiffer = replace(well.rods, elastic_modulus=1.01 * well.rods.elastic_modulus)
    falsified: dict[str, dict[str, Any]] = {
        "damping coefficient 10 % higher": {"damping": 1.1},  # 0.046 % of the stroke
        "elastic modulus 1 % higher": {"rods": stiffer},  # 0.13 %
        "pump card one time step (5 ms) late": {"shift": 1},  # 0.18 %
    }
    for what, change in falsified.items():
        assert _against_the_fourier_solution(well, r, **change)[2] > 10.0 * allowed, what


# --------------------------------------------------------------------------- #
# Short sections
# --------------------------------------------------------------------------- #
@pytest.mark.slow
@pytest.mark.parametrize("name", [SINKER_BARS, FOUR_TAPERS])
def test_short_sections_are_resolved(name: str) -> None:
    """100 m and 20 m of sinker bars: a normal run, also on a grid coarser than them."""
    well = WELLS[name]
    r, messages = default_run(name)
    assert r.status == "ok"
    assert messages == ()
    assert len(r.surface_load) == default_points_per_cycle(well.rods, well.motion) == 1500
    # 200 points per cycle: seven cells of 214 m, each longer than the short section.
    assert _cells(well.rods, well.motion.period, 200) == 7
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        coarse = well.run(points_per_cycle=200)
    assert coarse.status == "ok"
    # Already close to the default grid. Measured in the two wells: peak load 0.31 % and
    # 1.2 % away, minimum load 2.3 % and 0.21 %, liquid rate 0.32 % and 0.17 %.
    assert coarse.peak_polished_rod_load == pytest.approx(r.peak_polished_rod_load, rel=0.025)
    assert coarse.minimum_polished_rod_load == pytest.approx(r.minimum_polished_rod_load, rel=0.05)
    assert coarse.liquid_rate == pytest.approx(r.liquid_rate, rel=0.0065)


@pytest.mark.slow
def test_a_very_short_bottom_section_does_not_disturb_the_run() -> None:
    """1 cm of 1.5 in bar below the string: the same stroke, rate and card.

    The fluid pressure on the larger lower end and on the shoulder just above it cancel
    but for the weight of 1 cm of fluid: both are gauge pressures. (Until 0.4.0 the lower
    end took the absolute pressure, and such a stub lowered every load by atmospheric
    pressure on the difference of the two cross-sections, 87 N.)
    """
    well = WELLS[TWO_TAPERS]
    bottom = well.rods.sections[-1]
    stub = RodSection(length=0.01, diameter=1.5 * IN)
    with_stub = replace(
        well,
        rods=replace(
            well.rods,
            sections=(
                *well.rods.sections[:-1],
                replace(bottom, length=bottom.length - stub.length),
                stub,
            ),
        ),
    )
    # The same discharge pressure for both: by default it comes from a tubing traverse
    # around the bottom rod section.
    plain = well.run(discharge_pressure=1.2e7)
    short = with_stub.run(discharge_pressure=1.2e7)
    assert plain.status == short.status == "ok"
    # Measured: 0.0004 % on the stroke and the rate.
    assert short.pump_displacement == pytest.approx(plain.pump_displacement, rel=1e-4)
    assert short.liquid_rate == pytest.approx(plain.liquid_rate, rel=1e-4)
    assert P_ATM * (stub.area - bottom.area) == pytest.approx(86.6, abs=0.1)
    # Measured: 1.1 N and 6.1 N (0.002 % and 0.02 %) on the peak and the minimum load, and
    # at most 13 N anywhere on the card.
    peak, minimum = plain.peak_polished_rod_load, plain.minimum_polished_rod_load
    assert short.peak_polished_rod_load == pytest.approx(peak, abs=5.0)
    assert short.minimum_polished_rod_load == pytest.approx(minimum, abs=15.0)
    np.testing.assert_allclose(short.surface_load, plain.surface_load, atol=30.0)


# --------------------------------------------------------------------------- #
# Load envelope
# --------------------------------------------------------------------------- #
@pytest.mark.slow
@pytest.mark.parametrize("name", [TWO_TAPERS, SINKER_BARS, FOUR_TAPERS])
def test_load_envelope_at_its_ends_and_at_the_changes_of_diameter(name: str) -> None:
    well = WELLS[name]
    rods, sections = well.rods, well.rods.sections
    r, _ = default_run(name)
    wellhead = well.condition("wellhead_pressure")
    assert r.min_effective_load is not None
    envelopes = (r.min_load, r.max_load, r.min_stress, r.max_stress, r.min_effective_load)
    assert all(x.shape == r.depth.shape for x in envelopes)
    assert np.all(np.diff(r.depth) >= 0.0)  # from the surface down

    # The pump end: the extremes of the pump card.
    assert r.depth[-1] == rods.length
    assert r.max_load[-1] == np.max(r.pump_load)
    assert r.min_load[-1] == np.min(r.pump_load)
    # The top of the string, just below the polished rod, which is thicker: its load is
    # the polished-rod load plus the wellhead pressure on the shoulder between them.
    polished_rod_area = math.pi * rods.polished_rod_diameter**2 / 4.0
    shoulder = (wellhead - P_ATM) * (polished_rod_area - sections[0].area)
    assert shoulder > 250.0
    assert r.depth[0] == 0.0
    assert r.max_load[0] - r.peak_polished_rod_load == pytest.approx(shoulder, rel=1e-9)
    assert r.min_load[0] - r.minimum_polished_rod_load == pytest.approx(shoulder, rel=1e-9)

    # Every change of diameter appears twice, first with the rod above it, and the two
    # loads differ by the fluid pressure on the shoulder (gauge, on the linear profile
    # from the wellhead to the discharge pressure).
    twice = np.flatnonzero(np.diff(r.depth) == 0.0)
    assert len(twice) == len(sections) - 1
    # The two ends of every section and the centre of every cell.
    cells = _cells(rods, well.motion.period, len(r.surface_load))
    assert len(r.depth) == cells + 2 * len(sections)
    junctions = np.cumsum([s.length for s in sections])[:-1]
    for j, depth, upper, lower in zip(twice, junctions, sections[:-1], sections[1:], strict=True):
        i = int(j)
        assert r.depth[i] == r.depth[i + 1] == pytest.approx(depth, rel=1e-12)
        pressure = wellhead + (r.discharge_pressure - wellhead) * depth / rods.length
        force = (pressure - P_ATM) * (upper.area - lower.area)
        assert abs(force) > 500.0
        assert r.max_load[i + 1] - r.max_load[i] == pytest.approx(force, rel=1e-9)
        assert r.min_load[i + 1] - r.min_load[i] == pytest.approx(force, rel=1e-9)
        for stress, load in ((r.max_stress, r.max_load), (r.min_stress, r.min_load)):
            assert stress[i] == pytest.approx(load[i] / upper.area, rel=1e-12)
            assert stress[i + 1] == pytest.approx(load[i + 1] / lower.area, rel=1e-12)


@pytest.mark.slow
def test_rod_string_loading_takes_the_load_on_each_section_own_side() -> None:
    """At the top of the sinker bars the load is 11.9 kN lower than in the rods above them."""
    well = WELLS[SINKER_BARS]
    r, _ = default_run(SINKER_BARS)
    # The lower point of each pair at a change of diameter: the second of the two.
    top_of_rods, top_of_bars = (int(i) + 1 for i in np.flatnonzero(np.diff(r.depth) == 0.0))
    assert r.depth[top_of_bars] == pytest.approx(1400.0)
    assert r.depth[top_of_rods] == pytest.approx(700.0)
    assert r.max_load[top_of_bars - 1] - r.max_load[top_of_bars] == pytest.approx(11_941.0, abs=1.0)
    assert r.max_load[top_of_rods - 1] - r.max_load[top_of_rods] == pytest.approx(-765.0, abs=1.0)
    check = rod_string_loading(r, well.rods)
    _, rods_above, bars = well.rods.sections
    # Each section is most loaded at its top, where the envelope has two points: the
    # section takes the one below the shoulder, the load in its own rods.
    assert check.max_stress[2] == r.max_load[top_of_bars] / bars.area
    assert check.min_stress[2] == r.min_load[top_of_bars] / bars.area
    assert check.max_stress[1] == r.max_load[top_of_rods] / rods_above.area
    assert check.min_stress[1] == r.min_load[top_of_rods] / rods_above.area
    # With the load above the shoulder the sinker bars would seem 1.6 times as loaded.
    assert r.max_load[top_of_bars - 1] / bars.area > 1.5 * check.max_stress[2]


# --------------------------------------------------------------------------- #
# The plunger node
# --------------------------------------------------------------------------- #
def test_plunger_load_weights_are_centred_damped_and_stable() -> None:
    """The weights of the fluid load in the plunger equation do what their docstring says."""
    ahead, now, before, earlier = _LOAD_WEIGHTS
    assert ahead + now + before + earlier == pytest.approx(1.0, abs=1e-15)
    # Centred on the current time level, hence second-order accurate.
    assert ahead - before - 2.0 * earlier == pytest.approx(0.0, abs=1e-15)
    # A plunger held by a chamber full of liquid: the weighted mean of the holding force
    # is what the equation fixes, and an error in the force itself is halved at every
    # step (a triple root at -1/2, which a root finder locates to about 1e-5).
    assert np.abs(np.roots(_LOAD_WEIGHTS)) == pytest.approx(0.5, abs=1e-4)
    # A mass on a spring of any stiffness, with the spring force weighted this way in the
    # central-difference equation of motion: no root of the recurrence leaves the unit
    # circle, so the time step is not limited by the stiffness of the chamber.
    for stiffness in np.logspace(-8.0, 12.0, 2001):  # k Δt² / m
        recurrence = np.array([1.0, -2.0, 1.0, 0.0]) + stiffness * np.asarray(_LOAD_WEIGHTS)
        assert float(np.max(np.abs(np.roots(recurrence)))) <= 1.0 + 1e-9


def _longest_alternation(values: np.ndarray) -> int:
    """Longest run of reversals of the step-to-step change of a periodic series."""
    change = np.diff(np.concatenate((values, values[:2])))
    longest = run = 0
    for reverses in change[1:] * change[:-1] < 0.0:
        run = run + 1 if reverses else 0
        longest = max(longest, run)
    return longest


def test_plunger_load_does_not_alternate_with_a_chamber_full_of_liquid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """While both valves are closed on a liquid-full chamber, the load on the plunger ramps.

    The fluid load is then the force that holds the plunger. With the symmetric weights
    1/4, 1/2, 1/4 an error in it alternates in sign from one time step to the next: in
    this well, at 120 points per cycle, the pump load reversed six times in a row with a
    swing of 60 % of its range. With the weights used the error dies out.
    """
    r = WELLS[TWO_TAPERS].run(points_per_cycle=120, cycles=10)
    assert r.status == "ok"
    assert _longest_alternation(r.pump_load) <= 2
    # The comparison that shows the test is sharp, with the weights it guards against.
    monkeypatch.setattr(
        sys.modules["rodlift.rodpump.simulate"], "_LOAD_WEIGHTS", (0.25, 0.5, 0.25, 0.0)
    )
    symmetric = WELLS[TWO_TAPERS].run(points_per_cycle=120, cycles=10)
    assert _longest_alternation(symmetric.pump_load) >= 5


# A result whose status is "ok" holds numbers (issue #278). Up to 1 GPa at the discharge,
# where the z-factor of the gassy oils stops converging and the run is refused instead: in
# 4 of 600 draws, hence the example of the issue, refused, and one of each other outcome.
@settings(max_examples=30, deadline=None)
@example(name=GASSY, intake=1.5e6, discharge=9.0e8, cycles=1)
@example(name=GASSY, intake=1.5e6, discharge=8.0e8, cycles=1)
@example(name=TWO_TAPERS, intake=1.5e6, discharge=1.1e7, cycles=1)
@given(
    name=st.sampled_from(sorted(WELLS)),
    intake=_log_uniform(2.0e5, 1.0e7),
    discharge=_log_uniform(1.0e6, 1.0e9),
    cycles=st.integers(1, 3),
)
def test_a_result_that_is_ok_holds_numbers(
    name: str, intake: float, discharge: float, cycles: int
) -> None:
    refused: CorrelationDomainError | None = None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        try:
            result = WELLS[name].run(
                intake_pressure=intake, discharge_pressure=discharge, cycles=cycles
            )
        except CorrelationDomainError as error:
            refused = error
    if refused is not None:
        assert "the fluid model has no value in the pump chamber" in str(refused)
        return
    for card in (result.surface_position, result.surface_load):
        assert np.all(np.isfinite(card))
    for card in (result.pump_position, result.pump_load, result.min_load, result.max_load):
        assert np.all(np.isfinite(card))
    assert math.isfinite(result.peak_polished_rod_load)
    respaced = (
        result.respaced_pump_stroke,
        result.respaced_effective_pump_stroke,
        result.respaced_liquid_rate,
    )
    assert all(math.isfinite(value) for value in respaced)
    if result.status == "ok":
        own = (
            result.pump_stroke,
            result.effective_pump_stroke,
            result.pump_displacement,
            result.liquid_rate,
        )
        assert all(math.isfinite(value) for value in own)
