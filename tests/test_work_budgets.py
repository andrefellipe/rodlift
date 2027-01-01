"""Work budgets: guard the speed of the main entry points against regressions.

Wall-clock timings vary between machines, so these tests count the work done instead:
fluid-property evaluations, solver iterations and outflow evaluations. Each budget is
the count measured when the test was written plus a margin of about 25 %. Before the
speed-ups of December 2026 the traverses needed 4.6 to 5.2 times more iterations, and
until 0.4.0 ``simulate`` evaluated the fluid properties at every time step with the
valves closed (2,761 times in the run below, against once now), so those versions fail
these budgets. If a deliberate change needs more work, raise the budget in the same
pull request and say why.

The tests have the marker ``work_budget``, and ``tests/mutation.py`` does not run them on
a changed constant: a count of work says nothing of the value of a constant.
"""

from __future__ import annotations

import math
import sys
import warnings
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest

import rodlift.nodal
import rodlift.traverse.march as march
from rodlift import units
from rodlift._typing import to_output
from rodlift.exceptions import ConvergenceWarning, InvalidInputError, RodliftWarning
from rodlift.flow import CorrelationName
from rodlift.inflow import CompositeIPR, LinearIPR, VogelIPR
from rodlift.nodal import operating_point, rod_pump_operating_point, tubing_outflow
from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    Pump,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
    diagnose,
    simulate,
)
from rodlift.traverse import Pipe, PipeSection, pressure_traverse

pytestmark = pytest.mark.work_budget

IN = units.INCH
PSI = units.PSI
BPD = units.BBL / 86_400.0

RODS = RodString(
    (RodSection(length=600.0, diameter=0.875 * IN), RodSection(length=700.0, diameter=0.75 * IN)),
    polished_rod_diameter=1.25 * IN,
)
TUBING = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True)
PUMP = Pump(plunger_diameter=1.75 * IN, dead_space=0.5)
MOTION = SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0)
GASSY = BlackOil(api=30.0, gas_sg=0.7, gor=150.0, water_cut=0.2)
CONDITIONS: dict[str, Any] = {
    "wellhead_pressure": 1.0e6,
    "pump_temperature": 340.0,
    "surface_temperature": 300.0,
    "damping_viscosity": 0.01,
}


class _Counter:
    """Wrap a callable and count its calls."""

    def __init__(self, func: Callable[..., Any]) -> None:
        self.func, self.calls = func, 0

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        self.calls += 1
        return self.func(*args, **kwargs)


def _count_properties(monkeypatch: pytest.MonkeyPatch) -> _Counter:
    counter = _Counter(BlackOil.properties)

    def properties(self: BlackOil, *args: Any, **kwargs: Any) -> Any:  # a bound method
        return counter(self, *args, **kwargs)

    monkeypatch.setattr(BlackOil, "properties", properties)
    return counter


def test_simulate_fluid_property_evaluations(monkeypatch: pytest.MonkeyPatch) -> None:
    # Three cycles on the default grid: 1,500 time steps per cycle at 8 strokes/min. The
    # volume of the chamber fluid is tabulated once, from its properties at the intake.
    counter = _count_properties(monkeypatch)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        result = simulate(
            RODS, TUBING, PUMP, MOTION, GASSY, intake_pressure=1.5e6, discharge_pressure=8e6,
            cycles=3, **CONDITIONS,
        )  # fmt: skip
    assert result.status == "ok"
    assert len(result.surface_load) == 1500
    print(f"simulate: {counter.calls} property evaluations")
    assert counter.calls <= BUDGETS["simulate"]


def test_simulate_fluid_property_evaluations_above_the_first_free_gas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A pump that fills partly, above the pressure at which the first gas of its fluid is
    # free. The gas of the fillage is that first gas, and its gravity follows from what
    # the oil holds where it is free: all the gas without water, and less with water.
    # Where the oil of the intake and an oil without gas give up the same first gas,
    # there is nothing to look for, and the run evaluates the fluid as often as that of a
    # pump that fills. Where they do not, the pressure of the first free gas is looked
    # for: 64 states in one evaluation, and again between two of them while the oil gives
    # up another gas at the one than at the other, eight times at most.
    def evaluations(fluid: BlackOil, intake: float, fillage: float) -> int:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RodliftWarning)
            # No gas is free at the intake: the fluid model reports the gravity of all the gas.
            assert float(fluid.properties(intake, 340.0).free_gas_sg) == fluid.gas_sg
            counter = _count_properties(monkeypatch)
            result = simulate(
                RODS, TUBING, PUMP, MOTION, fluid, intake_pressure=intake, fillage=fillage,
                discharge_pressure=20e6, cycles=3, **CONDITIONS,
            )  # fmt: skip
            monkeypatch.undo()
        assert result.status == "ok"
        return counter.calls

    for fluid in (
        BlackOil(api=35.0, gas_sg=0.85, gor=60.0),
        # Its first gas is all its gas, and that of an oil without gas the lightest.
        BlackOil(api=30.0, gas_sg=0.84, gor=30.0),
        BlackOil(api=35.0, gas_sg=0.85, gor=60.0, water_cut=0.4),
        # Its oil has given up gas to the water at the intake, and what it still holds
        # gives up the lightest gas first, as an oil without gas does: with all the gas
        # of the fluid, the oil would give up all its gas first.
        BlackOil(api=35.0, gas_sg=0.85, gor=200.0, water_cut=0.99),
    ):
        partly, filled = evaluations(fluid, 12.0e6, 0.5), evaluations(fluid, 12.0e6, 1.0)
        print(f"simulate above the first free gas: {partly} property evaluations, {filled} full")
        assert partly == filled <= BUDGETS["simulate"]
    searched = evaluations(BlackOil(api=45.0, gas_sg=1.1, gor=60.0, water_cut=0.9), 6.0e6, 0.5)
    print(f"simulate, looking for the first free gas: {searched} property evaluations")
    assert searched <= BUDGETS["simulate_first_free_gas"]


def test_simulate_work_of_a_valve_event(monkeypatch: pytest.MonkeyPatch) -> None:
    # The same run. The plunger is solved once in a time step, and once more in a step in
    # which the travelling valve opens or closes: twice in a cycle. The coefficients of
    # the nodes are computed for the two valve states when the run starts, and once more
    # for each of those events (the damping of the one step that the event divides).
    model = sys.modules["rodlift.rodpump.simulate"]._RodModel
    plunger, coefficients = _Counter(model._plunger), _Counter(model._node_coefficients)

    def solve(self: Any, *args: Any) -> Any:  # bound methods
        return plunger(self, *args)

    def compute(self: Any, *args: Any) -> Any:
        return coefficients(self, *args)

    monkeypatch.setattr(model, "_plunger", solve)
    monkeypatch.setattr(model, "_node_coefficients", compute)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        result = simulate(
            RODS, TUBING, PUMP, MOTION, GASSY, intake_pressure=1.5e6, discharge_pressure=8e6,
            cycles=3, **CONDITIONS,
        )  # fmt: skip
    assert result.status == "ok"
    steps = 3 * len(result.surface_load)
    print(f"simulate: {plunger.calls - steps} plunger solutions more than time steps")
    print(f"simulate: {coefficients.calls} sets of node coefficients")
    assert steps <= plunger.calls <= steps + BUDGETS["simulate_plunger_again"]
    assert coefficients.calls <= BUDGETS["simulate_node_coefficients"]


def test_simulate_work_of_a_plunger_that_passes_the_standing_valve(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A pump without gas that tags, whose travelling valve closes twice at the top of
    # the stroke besides where the plunger turns (one of 4,000 wells drawn at random,
    # its numbers to four digits). Those two closings are 3.7 m above the standing
    # valve, over the bottom that the chamber kept, and at such a closing the model
    # marches a copy of itself ahead, to see whether the plunger goes on below the
    # standing valve (issue #493). It does so once in a descent, whatever the closings
    # in it: seven copies in the eight cycles, each for 4/10 of a cycle.
    model = sys.modules["rodlift.rodpump.simulate"]
    copies, ahead = _Counter(model._RodModel._goes_on_below), _Counter(model._STEP)

    def march(self: Any, *args: Any) -> Any:  # a bound method
        return copies(self, *args)

    monkeypatch.setattr(model._RodModel, "_goes_on_below", march)
    monkeypatch.setattr(model, "_STEP", ahead)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        result = simulate(
            RodString(
                (
                    RodSection(length=381.4, diameter=0.75 * IN),
                    RodSection(length=803.9, diameter=0.625 * IN),
                ),
                polished_rod_diameter=1.25 * IN,
            ),
            Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True),
            Pump(plunger_diameter=2.0 * IN, dead_space=0.1),
            SurfaceMotion(stroke_length=3.871, strokes_per_minute=11.45),
            BlackOil(api=24.66, gas_sg=0.7336, gor=0.0, water_cut=0.1045),
            intake_pressure=4.474e6,
            wellhead_pressure=2.951e5,
            discharge_pressure=1.094e7,
            pump_temperature=359.6,
            surface_temperature=304.4,
            damping_viscosity=7.408e-4,
            cycles=8,
        )
    assert result.status == "pump_tagging"
    steps = 8 * len(result.surface_load)
    print(f"simulate: {copies.calls} copies, {ahead.calls} steps ahead of {steps} time steps")
    assert copies.calls == 7
    assert ahead.calls <= BUDGETS["simulate_steps_ahead"]


def test_diagnose_work_of_a_node(monkeypatch: pytest.MonkeyPatch) -> None:
    # The inertia and the damping of each node are computed once, and serve both the load
    # of that node and the displacement of the next: the 75 nodes of 300 points, and the
    # surface. Until #448 they were computed twice.
    diagnosis = sys.modules["rodlift.rodpump.diagnose"]
    operator = _Counter(diagnosis._operator)
    monkeypatch.setattr(diagnosis, "_operator", operator)
    phase = 2.0 * np.pi * np.arange(300) / 300
    card = diagnose(
        RODS, 1.25 * (1.0 - np.cos(phase)), 3.0e4 + 1.0e4 * np.sin(phase),
        strokes_per_minute=8.0, discharge_pressure=1.0e7,
    )  # fmt: skip
    # An envelope has one point for each node, and one more at each change of diameter.
    assert operator.calls == len(card.depth) - (len(RODS.sections) - 1)


def test_a_rod_pump_far_from_any_well_is_refused_before_any_work(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The slow rows of the tables of #435: minutes and gigabytes of memory in 1.0.0.

    Counted: the properties of the fluid, the rod models that a simulation builds and the
    grids of a diagnosis, whose arrays took the memory.
    """
    simulator, diagnosis = (
        sys.modules[f"rodlift.rodpump.{name}"] for name in ("simulate", "diagnose")
    )
    models, grids = _Counter(simulator._RodModel), _Counter(diagnosis._grid)
    properties = _count_properties(monkeypatch)
    monkeypatch.setattr(simulator, "_RodModel", models)
    monkeypatch.setattr(diagnosis, "_grid", grids)
    position, load = (0.0, 0.5, 1.0, 2.0, 2.5, 2.0, 1.0, 0.5), (3.0e4,) * 4 + (4.0e4,) * 4

    def of(length: float) -> RodString:
        return RodString(
            (RodSection(length=length, diameter=0.75 * IN),), polished_rod_diameter=1.25 * IN
        )

    def simulated(rods: RodString, speed: float) -> None:
        motion = SurfaceMotion(stroke_length=2.5, strokes_per_minute=speed)
        simulate(rods, TUBING, PUMP, motion, GASSY, intake_pressure=1.5e6, **CONDITIONS)

    def diagnosed(rods: RodString) -> None:
        diagnose(rods, position, load, strokes_per_minute=8.0, discharge_pressure=1.0e7)

    # A wave travels 10 m within a cycle up to 30,000 strokes/min: there it is the cycles
    # of a run by itself that are too many, and in the string of a well it is the travel.
    for speed in (400.0, 3.0e3, 1.0e4, 3.0e4, 1.0e5):
        for rods in (RODS, of(10.0)):
            with pytest.raises(InvalidInputError, match="strokes/min"):
                simulated(rods, speed)
    for length in (1.0e5, 1.0e6, 1.0e9, 1.0e10, 1.0e11, 1.0e12, 1.0e15, 1.0e30):  # m
        with pytest.raises(InvalidInputError, match="a stress wave takes"):
            simulated(of(length), 8.0)
        with pytest.raises(InvalidInputError, match="a stress wave takes"):
            diagnosed(of(length))
    assert (properties.calls, models.calls, grids.calls) == (0, 0, 0)
    # The counters count: the well of this file, simulated and diagnosed.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        simulated(RODS, 8.0)
        diagnosed(RODS)
    assert models.calls == grids.calls == 1 <= properties.calls


@pytest.mark.parametrize("method", ["hagedorn_brown_modified", "beggs_brill", "duns_ros"])
def test_traverse_iterations(method: CorrelationName) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        r = pressure_traverse(
            Pipe.vertical_well(2000.0, 0.062),
            GASSY,
            liquid_rate=150 / 86_400,
            pressure=1.0e6,
            inlet_temperature=360.0,
            outlet_temperature=300.0,
            method=method,
            start="outlet",
        )
    assert r.status == "ok"
    total = sum(r.iterations)
    print(f"traverse {method}: {total} iterations over {len(r.iterations)} segments")
    assert total <= BUDGETS[f"traverse_{method}"]


@pytest.mark.parametrize("method", ["hagedorn_brown_modified", "beggs_brill", "duns_ros"])
def test_traverse_states_on_arrays(
    monkeypatch: pytest.MonkeyPatch, method: CorrelationName
) -> None:
    # A traverse evaluates its fluid at one pressure and temperature at a time. Each of
    # those states takes the path for one state, of the fluid and of its liquid, which
    # gives the same numbers as the arrays in about a sixth of the time.
    oil = _Counter(BlackOil._rs_bo)

    def rs_bo(self: BlackOil, *args: Any, **kwargs: Any) -> Any:  # a bound method
        return oil(self, *args, **kwargs)

    liquid = _Counter(to_output)  # the last step of its functions on arrays
    monkeypatch.setattr(BlackOil, "_rs_bo", rs_bo)
    monkeypatch.setattr("rodlift.pvt.liquid.to_output", liquid)
    states = _count_properties(monkeypatch)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        r = pressure_traverse(
            Pipe.vertical_well(2000.0, 0.062),
            GASSY,
            liquid_rate=150 / 86_400,
            pressure=1.0e6,
            inlet_temperature=360.0,
            outlet_temperature=300.0,
            method=method,
            start="outlet",
        )
    assert r.status == "ok"
    assert states.calls > 100
    print(f"traverse {method}: {oil.calls} + {liquid.calls} of {states.calls} states on arrays")
    assert oil.calls + liquid.calls <= BUDGETS["traverse_states_on_arrays"]


# The wells of #268. Beggs & Brill: the pressure stays at the boundary between segregated
# and intermittent flow from 68 to 337 m. Chierici et al.: from the wellhead down, as
# tubing_outflow marches, it stays where the gradient of their slug flow jumps between
# about 0.6 and 2.8 kPa/m, from 267 to 613 m. The third asks for an error of 1e-12 of the
# pressure in each step.
ALONG_A_JUMP: dict[str, tuple[Pipe, BlackOil, dict[str, Any]]] = {
    "beggs_brill": (
        Pipe.vertical_well(depth=400.0, diameter=0.0506),
        BlackOil(api=21.4, gas_sg=0.71, gor=632.0),
        {"liquid_rate": 17.1 / 86_400, "pressure": 1.84e6},
    ),
    "chierici": (
        Pipe.vertical_well(depth=2000.0, diameter=0.062),
        BlackOil(api=25.0, gas_sg=0.72, gor=1375.0, water_cut=0.16),
        {"liquid_rate": 2.5 / 86_400, "pressure": 275e3, "start": "outlet", "method": "chierici"},
    ),
    "error_tolerance": (
        Pipe.vertical_well(depth=300.0, diameter=0.062),
        BlackOil(api=35.0, gas_sg=0.8, gor=80.0),
        {
            "liquid_rate": 300 / 86_400,
            "pressure": 1.0e6,
            "start": "outlet",
            "error_tolerance": 1e-12,
        },
    ),
}
TEMPERATURES: dict[str, tuple[float, float]] = {
    "beggs_brill": (398.0, 294.0), "chierici": (380.0, 297.0), "error_tolerance": (350.0, 300.0),
}  # fmt: skip


@pytest.mark.parametrize("case", sorted(ALONG_A_JUMP))
def test_traverse_gradients_along_a_jump(monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    # The pressure gradient evaluated, not the iterations of the segments kept: a step is
    # solved three times. The march with chosen steps took 125,000 evaluations and about 6 s
    # in the first well, 950,000 and about a minute in the second, and 177,000 and 9 s in
    # the third.
    counter = _count_gradients(monkeypatch)
    pipe, fluid, kw = ALONG_A_JUMP[case]
    inlet, outlet = TEMPERATURES[case]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        r = pressure_traverse(pipe, fluid, inlet_temperature=inlet, outlet_temperature=outlet, **kw)
    assert r.status == "ok"
    print(f"traverse along a jump, {case}: {counter.calls} evaluations of the gradient")
    assert counter.calls <= BUDGETS[f"jump_{case}"]


def _count_gradients(monkeypatch: pytest.MonkeyPatch) -> _Counter:
    counter = _Counter(march._Marcher.gradient)

    def gradient(self: Any, *args: Any) -> Any:  # a bound method
        return counter(self, *args)

    monkeypatch.setattr(march._Marcher, "gradient", gradient)
    return counter


@pytest.mark.slow
def test_traverse_gradients_far_from_any_well(monkeypatch: pytest.MonkeyPatch) -> None:
    """The slow traverses of #428, and the search of an operating point over such ones.

    A liquid velocity of 383 km/s in 50 sections of tubing took 37 s to run out of
    pressure, and a pressure next to zero in a pipe of 2.54e28 m took 42 s; the search over
    the second took forty minutes, and nothing of it converged.
    """
    counter = _count_gradients(monkeypatch)
    n = 50
    deviated = Pipe(
        tuple(
            PipeSection(
                length=60.0, diameter=0.062, inclination=math.radians(30.0 + 60.0 * (i + 1) / n)
            )
            for i in range(n)
        )
    )
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=60.0, water_cut=0.4)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        r = pressure_traverse(
            deviated, fluid, liquid_rate=1.0e8 / 86_400.0, pressure=5.0e6, start="inlet",
            method="dukler", inlet_temperature=343.15, outlet_temperature=298.15,
        )  # fmt: skip
        assert r.status == "below_atmospheric"
        velocity, counter.calls = counter.calls, 0
        outflow = tubing_outflow(
            Pipe.vertical_well(depth=1500.0, diameter=2.54e28), fluid, wellhead_pressure=1e-294,
            bottomhole_temperature=343.15, surface_temperature=298.15,
        )  # fmt: skip
        inflow = CompositeIPR.from_test(
            9.0e6, 20.0 / 86_400.0, pressure=5.0e6, bubble_point=12.233e6, water_cut=0.4
        )
        outflow(inflow.max_rate / 40.0)
        diameter, counter.calls = counter.calls, 0
        point = operating_point(inflow, outflow)
        search = counter.calls
    print(f"far from any well: {velocity}, {diameter} and {search} evaluations of the gradient")
    assert velocity <= BUDGETS["far_velocity"]
    assert diameter <= BUDGETS["far_diameter"]
    assert search <= BUDGETS["far_search"]
    # What the search says of its traverses: that they did not converge.
    assert any(note.category is ConvergenceWarning for note in point.diagnostics)


def test_operating_point_outflow_evaluations() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        outflow = _Counter(
            tubing_outflow(
                Pipe.vertical_well(2000.0, 0.062),
                BlackOil(api=35.0, gas_sg=0.7, gor=150.0, water_cut=0.2),
                wellhead_pressure=1.0e6,
                bottomhole_temperature=360.0,
                surface_temperature=300.0,
            )
        )
        r = operating_point(VogelIPR(2500 * PSI, 1500 * BPD), outflow)
    assert r.status == "ok"
    assert math.isfinite(r.rate)
    print(f"operating_point: {outflow.calls} outflow evaluations")
    assert outflow.calls <= BUDGETS["operating_point"]


def test_rod_pump_operating_point_simulations(monkeypatch: pytest.MonkeyPatch) -> None:
    counter = _Counter(simulate)
    monkeypatch.setattr(rodlift.nodal, "simulate", counter)
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.4)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        r = rod_pump_operating_point(
            LinearIPR(6.0e6, 40 / 86_400 / 2.0e6), RODS, TUBING, PUMP, MOTION, fluid,
            pressure_below_pump=1.0e5, **CONDITIONS,
        )  # fmt: skip
    assert r.status == "ok"
    print(f"rod_pump_operating_point: {counter.calls} simulations")
    assert counter.calls <= BUDGETS["rod_pump_operating_point"]


def test_rod_pump_pumped_off_point_simulations(monkeypatch: pytest.MonkeyPatch) -> None:
    """A pumped-off point is a search of the fillage, and each fillage a simulation."""
    counter = _Counter(simulate)
    monkeypatch.setattr(rodlift.nodal, "simulate", counter)
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.4)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        r = rod_pump_operating_point(
            LinearIPR(6.0e6, 5 / 86_400 / 2.0e6), RODS, TUBING, PUMP, MOTION, fluid,
            pressure_below_pump=1.0e5, minimum_intake_pressure=2.0e6, **CONDITIONS,
        )  # fmt: skip
    assert r.status == "pumped_off"
    assert 0.4 < r.fillage < 0.6
    print(f"rod_pump_operating_point, pumped off: {counter.calls} simulations")
    assert counter.calls <= BUDGETS["rod_pump_pumped_off"]


BUDGETS: dict[str, int] = {  # measured count in the comment
    # 1: the properties of the fluid admitted, at the intake pressure. (With the discharge
    # pressure left to the simulator, its tubing traverse adds about 150.)
    "simulate": 2,
    # 3: that evaluation, and two passes of the search for the pressure of the first free
    # gas of a fluid with water (at most eight).
    "simulate_first_free_gas": 4,
    "simulate_plunger_again": 8,  # 6: the travelling valve opens and closes in each cycle
    "simulate_node_coefficients": 10,  # 8: the two valve states and one for each event
    "simulate_steps_ahead": 3_800,  # 3,051 besides the 8,392 time steps of the run
    "traverse_hagedorn_brown_modified": 190,  # 150
    "traverse_beggs_brill": 190,  # 150
    "traverse_duns_ros": 190,  # 151
    "traverse_states_on_arrays": 0,  # 0 of the 178 to 329 states
    "jump_beggs_brill": 2_700,  # 2,213
    "jump_chierici": 9_800,  # 8,054
    "jump_error_tolerance": 30_500,  # 24,419
    "operating_point": 70,  # 56: 40 scanned rates and 16 bisection steps
    # Far from any well, where the steps do not meet their tolerance (issue #428).
    "far_velocity": 22_000,  # 18,166; 150,046 until 1.1
    "far_diameter": 280,  # 234; 91,566 until 1.1
    "far_search": 11_500,  # 9,360
    # 12 on the default grid, about 0.04 s each.
    "rod_pump_operating_point": 15,
    # 12: the pump that fills, and eleven fillages at the lowest intake pressure (until
    # 1.2 a pumped-off point was that first simulation alone).
    "rod_pump_pumped_off": 15,
}
