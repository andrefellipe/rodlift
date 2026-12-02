"""Work budgets: guard the speed of the main entry points against regressions.

Wall-clock timings vary between machines, so these tests count the work done instead:
fluid-property evaluations, solver iterations and outflow evaluations. Each budget is
the count measured when the test was written plus a margin of about 25 %. Before the
speed-ups of December 2026, ``simulate`` needed 3.2 times more fluid-property
evaluations and the traverses 4.6 to 5.2 times more iterations, so those versions fail
these budgets. If a deliberate change needs more work, raise the budget in the same
pull request and say why.
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Callable
from typing import Any

import pytest

import rodlift.nodal
from rodlift import units
from rodlift.exceptions import RodliftWarning
from rodlift.flow import CorrelationName
from rodlift.inflow import LinearIPR, VogelIPR
from rodlift.nodal import operating_point, rod_pump_operating_point, tubing_outflow
from rodlift.pvt import BlackOil
from rodlift.rodpump import Pump, RodSection, RodString, SurfaceMotion, Tubing, simulate
from rodlift.traverse import Pipe, pressure_traverse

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
    # Three cycles on the default grid: 1,500 time steps per cycle at 8 strokes/min.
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


def test_operating_point_outflow_evaluations() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        outflow = _Counter(
            tubing_outflow(
                Pipe.vertical_well(2000.0, 0.062),
                BlackOil(api=35.0, gas_sg=0.7, gor=150.0, water_cut=0.2),
                wellhead_pressure=1.0e6,
                bottom_temperature=360.0,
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


BUDGETS: dict[str, int] = {  # measured count in the comment
    # 2761. The chamber-fluid terms are evaluated at every time step while both valves
    # are closed, and the default grid of the rod-string solver of 0.4.0 has 7.5 times
    # the time steps of the earlier default (1,500 per cycle against 200 at 8
    # strokes/min), for loads within tenths of a percent instead of several percent. The
    # count per time step did not change: 733 at the 400 points per cycle this test used
    # before, against 744 then. A table of those terms is to replace the evaluations in
    # the next change, which is expected to bring this budget below its earlier 900.
    "simulate": 3450,
    "traverse_hagedorn_brown_modified": 190,  # 150
    "traverse_beggs_brill": 190,  # 150
    "traverse_duns_ros": 190,  # 151
    "operating_point": 70,  # 56: 40 scanned rates and 16 bisection steps
    # 9 on the default grid (11 with the earlier scheme and its default, 12 with 200 to
    # 400 points per cycle now). The number of simulations did not grow, but each one
    # takes the time steps of the default grid, so the search costs several times more
    # until the change described above.
    "rod_pump_operating_point": 14,
}
