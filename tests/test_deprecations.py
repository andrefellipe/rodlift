"""Deprecated names still work until 1.0, with a DeprecationWarning."""

# These tests call the old, untyped forms on purpose.
# mypy: disable-error-code="call-arg, misc, attr-defined, arg-type, call-overload"

from __future__ import annotations

import math
import re
import warnings
from typing import Any

import pytest

from rodlift._deprecate import message
from rodlift.exceptions import InvalidInputError, RodliftError, RodliftWarning, SimulationWarning
from rodlift.inflow import LinearIPR
from rodlift.nodal import rod_pump_operating_point
from rodlift.pvt import BlackOil, Correlations
from rodlift.pvt.gas import z_factor_dranchuk_abou_kassem
from rodlift.pvt.oil import oil_compressibility, solution_gor
from rodlift.rodpump import (
    AirCounterbalance,
    Pump,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
    default_points_per_cycle,
    liquid_compressibility,
    minimum_points_per_cycle,
    simulate,
)
from rodlift.traverse import Rates, flow_state, shiu_beggs_relaxation_distance

IN = 0.0254
RODS = RodString((RodSection(length=1000.0, diameter=0.875 * IN),), polished_rod_diameter=1.25 * IN)
TUBING = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True)
PUMP = Pump(plunger_diameter=1.5 * IN, dead_space=0.5)
MOTION = SurfaceMotion(stroke_length=2.0, strokes_per_minute=8.0)
FLUID = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.5)
CONDITIONS: dict[str, Any] = {
    "wellhead_pressure": 1.0e6,
    "pump_temperature": 330.0,
    "surface_temperature": 300.0,
}


def _text(old: str, instead: str) -> str:
    """Pattern for the warning of a form deprecated in 0.3.0 and removed in 1.0."""
    return re.escape(message(old, instead, since="0.3.0", removal="1.0"))


def _quiet(func: Any, *args: Any, **kwargs: Any) -> Any:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        return func(*args, **kwargs)


def test_simulate_fluid_viscosity() -> None:
    new = _quiet(
        simulate, RODS, TUBING, PUMP, MOTION, FLUID, intake_pressure=1.5e6,
        damping_viscosity=0.01, cycles=2, **CONDITIONS,
    )  # fmt: skip
    with pytest.warns(
        DeprecationWarning,
        match=_text("simulate(fluid_viscosity=...)", "use damping_viscosity=..."),
    ):
        old = _quiet(
            simulate, RODS, TUBING, PUMP, MOTION, FLUID, intake_pressure=1.5e6,
            fluid_viscosity=0.01, cycles=2, **CONDITIONS,
        )  # fmt: skip
    assert old.liquid_rate == new.liquid_rate
    with pytest.raises(TypeError, match="both"):
        simulate(
            RODS, TUBING, PUMP, MOTION, FLUID, intake_pressure=1.5e6,
            fluid_viscosity=0.01, damping_viscosity=0.01, **CONDITIONS,
        )  # fmt: skip


def test_operating_point_viscosities() -> None:
    ipr = LinearIPR(6.0e6, 40 / 86_400 / 2.0e6)
    kw = {
        "plunger_clearance": 0.004 * IN,
        "plunger_length": 48 * IN,
        "points_per_cycle": 200,  # the renamed arguments do not depend on the grid
        **CONDITIONS,
    }
    new = _quiet(
        rod_pump_operating_point, ipr, RODS, TUBING, PUMP, MOTION, FLUID,
        damping_viscosity=0.01, slippage_viscosity=0.002, **kw,
    )  # fmt: skip
    with pytest.warns(DeprecationWarning, match="removed in rodlift 1.0") as record:
        old = _quiet(
            rod_pump_operating_point, ipr, RODS, TUBING, PUMP, MOTION, FLUID,
            fluid_viscosity=0.01, liquid_viscosity=0.002, **kw,
        )  # fmt: skip
    assert {str(w.message) for w in record} == {
        "rod_pump_operating_point(fluid_viscosity=...) is deprecated since rodlift 0.3.0 and "
        "will be removed in rodlift 1.0: use damping_viscosity=...",
        "rod_pump_operating_point(liquid_viscosity=...) is deprecated since rodlift 0.3.0 and "
        "will be removed in rodlift 1.0: use slippage_viscosity=...",
    }
    assert old.rate == new.rate


def test_minimum_points_per_cycle() -> None:
    # Since 0.4.0 the grid resolves a rod section of any length: there is no number of
    # points below which a short section is not solved, only the two cells the scheme needs.
    with pytest.warns(DeprecationWarning, match="removed in rodlift 1.0") as record:
        n = minimum_points_per_cycle(RODS, MOTION)
    assert "use default_points_per_cycle()" in str(record[0].message)
    assert n == 77  # 2 a T / L = 76.997 for 1,000 m at 8 strokes/min
    assert n < default_points_per_cycle(RODS, MOTION) == 1500
    kw = {"intake_pressure": 1.5e6, "damping_viscosity": 0.01, "cycles": 1, **CONDITIONS}
    result = _quiet(simulate, RODS, TUBING, PUMP, MOTION, FLUID, points_per_cycle=n, **kw)
    assert len(result.surface_load) == n
    with pytest.raises(InvalidInputError, match="needs at least 77 to divide the string"):
        simulate(RODS, TUBING, PUMP, MOTION, FLUID, points_per_cycle=n - 1, **kw)


def test_liquid_compressibility() -> None:
    # Since 0.4.0 the simulator compresses the chamber fluid at its intake composition.
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=50.0, water_cut=0.4)
    with pytest.warns(DeprecationWarning, match="removed in rodlift 1.0") as record:
        value = liquid_compressibility(fluid, 3.0e6, 340.0, water_compressibility=5e-10)
    assert "rodlift.pvt.oil.oil_compressibility()" in str(record[0].message)
    rs = float(fluid.properties(3.0e6, 340.0).rs)  # solution GOR at this pressure
    oil = float(oil_compressibility(3.0e6, 340.0, 30.0, 0.7, rs))
    assert value == pytest.approx(0.6 * oil + 0.4 * 5e-10, rel=1e-12)
    # A fitted oil compressibility below zero (cool, heavy, gas-free oil) counts as zero.
    heavy = BlackOil(api=15.0, gas_sg=0.7, gor=0.0, water_cut=0.25)
    with pytest.warns(DeprecationWarning, match="liquid_compressibility"):
        value = _quiet(liquid_compressibility, heavy, 3.0e6, 290.0)
    assert value == pytest.approx(0.25 * 4.9e-10, rel=1e-12)


def test_z_factor_tolerance_names() -> None:
    new = z_factor_dranchuk_abou_kassem(2.0, 1.5, tolerance=1e-10, max_iterations=50)
    with pytest.warns(
        DeprecationWarning,
        match=_text("z_factor_dranchuk_abou_kassem(tol=...)", "use tolerance=..."),
    ):
        old = z_factor_dranchuk_abou_kassem(2.0, 1.5, tol=1e-10)
    assert old == new
    with pytest.warns(
        DeprecationWarning, match=r"\(max_iter=\.\.\.\) is deprecated .*: use max_iterations=\.\.\."
    ):
        z_factor_dranchuk_abou_kassem(2.0, 1.5, max_iter=50)


def test_flow_state_props() -> None:
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=50.0, water_cut=0.3)
    properties = fluid.properties(5e6, 340.0)
    rates = Rates.from_liquid(1e-3, water_cut=0.3)
    from rodlift.traverse import PipeSection  # noqa: PLC0415

    section = PipeSection(length=100.0, inclination=math.pi / 2, diameter=0.062)
    new = flow_state(fluid, properties, rates, section, 5e6, 340.0)
    with pytest.warns(
        DeprecationWarning, match=_text("flow_state(props=...)", "use properties=...")
    ):
        old = flow_state(
            fluid, props=properties, rates=rates, section=section, pressure=5e6, temperature=340.0
        )
    assert repr(old) == repr(new)  # repr: a NaN field never compares equal


def test_air_counterbalance_pressures() -> None:
    new = AirCounterbalance(
        area_factor=0.03, unbalance_pressure=5e5, bottom_pressure=2e6, top_pressure=1.8e6
    )
    with pytest.warns(
        DeprecationWarning,
        match=_text("AirCounterbalance(pressure_bottom=...)", "use bottom_pressure=..."),
    ):
        old = AirCounterbalance(
            area_factor=0.03, unbalance_pressure=5e5, pressure_bottom=2e6, top_pressure=1.8e6
        )
    assert old == new
    with pytest.warns(
        DeprecationWarning, match=_text("AirCounterbalance.pressure_top", "use top_pressure")
    ):
        assert new.pressure_top == new.top_pressure


def test_shiu_beggs_positional_arguments() -> None:
    kw = {"diameter": 0.062, "api": 32.0, "gas_sg": 0.75, "liquid_density": 870.0}
    new = shiu_beggs_relaxation_distance(5.0, **kw)
    with pytest.warns(
        DeprecationWarning,
        match="with diameter, api, gas_sg, liquid_density by position is deprecated",
    ):
        old = shiu_beggs_relaxation_distance(5.0, 0.062, 32.0, 0.75, 870.0)
    assert old == new
    with pytest.raises(TypeError, match="takes 6 arguments"):
        shiu_beggs_relaxation_distance(5.0, 0.062, 32.0, 0.75, 870.0, 1e5, 1.0)


def test_error_and_warning_classes() -> None:
    with pytest.raises(InvalidInputError) as info:
        Rates(oil=-1.0, water=0.0)
    assert isinstance(info.value, RodliftError)
    assert isinstance(info.value, ValueError)  # existing `except ValueError` keeps working
    assert issubclass(SimulationWarning, RodliftWarning)


def test_results_holding_arrays_compare_by_identity() -> None:
    a = _quiet(
        simulate, RODS, TUBING, PUMP, MOTION, FLUID, intake_pressure=1.5e6,
        damping_viscosity=0.01, cycles=2, **CONDITIONS,
    )  # fmt: skip
    assert a == a
    assert a != _quiet(
        simulate, RODS, TUBING, PUMP, MOTION, FLUID, intake_pressure=1.5e6,
        damping_viscosity=0.01, cycles=2, **CONDITIONS,
    )  # fmt: skip


def test_warnings_point_at_the_caller() -> None:
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always", DeprecationWarning)
        z_factor_dranchuk_abou_kassem(2.0, 1.5, tol=1e-10)
        shiu_beggs_relaxation_distance(5.0, 0.062, 32.0, 0.75, 870.0)
        cb = AirCounterbalance(
            area_factor=0.03, unbalance_pressure=5e5, pressure_bottom=2e6, pressure_top=1.8e6
        )
        _ = cb.pressure_top
        minimum_points_per_cycle(RODS, MOTION)
        Correlations(oil_compressibility="vasquez_beggs")
        solution_gor(2e7, 350.0, 30.0, 0.7, method="vasquez_beggs")
        # A function that is wrapped twice, and one that warns from the function it calls.
        ipr = LinearIPR(6.0e6, 40 / 86_400 / 2.0e6)
        _quiet(
            rod_pump_operating_point, ipr, RODS, TUBING, PUMP, MOTION, FLUID,
            fluid_viscosity=0.01, points_per_cycle=200, **CONDITIONS,
        )  # fmt: skip
    assert len(record) == 9
    assert {w.filename for w in record} == {__file__}
