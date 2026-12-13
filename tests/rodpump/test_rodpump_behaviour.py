"""Behavioural tests for the sucker-rod pumping simulator."""

from __future__ import annotations

import inspect
import math
import sys
import warnings
from dataclasses import replace
from typing import Any

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rodlift.exceptions import InvalidInputError, RodliftWarning
from rodlift.pvt import BlackOil, Correlations, PVTTable
from rodlift.rodpump import (
    Pump,
    RodPumpResult,
    RodSection,
    RodString,
    SimulationOptions,
    SurfaceMotion,
    Tubing,
    damping_coefficients,
    discharge_pressure,
    free_gas_fraction,
    pump_fluid,
    rod_string_loading,
    simulate,
)
from rodlift.rodpump.damping import annulus_k1, annulus_k2
from rodlift.traverse import Pipe, PipeSection, pressure_traverse
from rodlift.traverse.geometry import COMMERCIAL_STEEL_ROUGHNESS

IN = 0.0254
RODS = RodString(
    (RodSection(length=600.0, diameter=0.875 * IN), RodSection(length=700.0, diameter=0.75 * IN)),
    polished_rod_diameter=1.25 * IN,
)
TUBING = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True)
PUMP = Pump(plunger_diameter=1.75 * IN, dead_space=0.5)
MOTION = SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0)
DEAD_OIL = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.4)
GASSY = BlackOil(api=30.0, gas_sg=0.7, gor=150.0, water_cut=0.2)


def run(**kw: Any) -> RodPumpResult:
    args: dict[str, Any] = {
        "rods": RODS,
        "tubing": TUBING,
        "pump": PUMP,
        "motion": MOTION,
        "fluid": DEAD_OIL,
        "intake_pressure": 1.5e6,
        "wellhead_pressure": 1.0e6,
        "pump_temperature": 340.0,
        "surface_temperature": 300.0,
        "damping_viscosity": 0.01,
        "points_per_cycle": 400,
        **kw,
    }
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        return simulate(
            args.pop("rods"), args.pop("tubing"), args.pop("pump"), args.pop("motion"),
            args.pop("fluid"), **args,
        )  # fmt: skip


# --------------------------------------------------------------------------- #
# Model objects
# --------------------------------------------------------------------------- #
def test_validation() -> None:
    with pytest.raises(ValueError, match="positive"):
        RodSection(length=0.0, diameter=0.02)
    with pytest.raises(ValueError, match="at least one section"):
        RodString((), polished_rod_diameter=0.03)
    with pytest.raises(ValueError, match="inner_diameter"):
        Tubing(inner_diameter=0.08, outer_diameter=0.07)
    with pytest.raises(ValueError, match="efficiency"):
        Pump(plunger_diameter=0.04, dead_space=0.5, gas_separation_efficiency=1.5)
    with pytest.raises(ValueError, match="positive"):
        SurfaceMotion(stroke_length=0.0, strokes_per_minute=8.0)
    with pytest.raises(ValueError, match="equal length"):
        SurfaceMotion(
            stroke_length=2.0,
            strokes_per_minute=8.0,
            cosine_coefficients=(0.1,),
            sine_coefficients=(0.1, 0.2),
        )
    with pytest.raises(ValueError, match="points_per_cycle must be between 2 and 25000"):
        run(points_per_cycle=1)
    with pytest.raises(ValueError, match="points_per_cycle must be between 2 and 25000"):
        run(points_per_cycle=25_001)


def test_surface_motion_kinematics() -> None:
    th = np.linspace(0.0, 2 * math.pi, 2001)
    x = np.array([MOTION.position(t) for t in th])
    assert x[0] == pytest.approx(0.0, abs=5e-3 * MOTION.stroke_length)
    assert x.max() - x.min() == pytest.approx(MOTION.stroke_length, rel=0.01)
    # velocity is the time derivative of position (dθ/dt = ω)
    v = np.array([MOTION.velocity(t) for t in th])
    dxdt = np.gradient(x, th) * MOTION.angular_speed
    np.testing.assert_allclose(v[5:-5], dxdt[5:-5], atol=1e-3 * np.abs(v).max())
    assert MOTION.period == pytest.approx(7.5)


def test_annulus_factors_and_damping() -> None:
    assert math.isfinite(annulus_k1(0.031, 0.011))
    assert math.isfinite(annulus_k2(0.031, 0.011))
    d = damping_coefficients(
        sound_speed=5000.0, rod_length=1300.0, damping_factor=0.05, viscosity=0.0,
        rod_diameter=0.0222, rod_density=7850.0, tubing_inner_diameter=0.062, plunger_area=1.5e-3,
    )  # fmt: skip
    gibbs = math.pi * 5000.0 * 0.05 / (2 * 1300.0)
    assert d.downstroke == pytest.approx(gibbs)
    assert d.upstroke == pytest.approx(gibbs)


def test_damping_is_continuous_in_viscosity() -> None:
    # 3/4 in rods in 2.441 in tubing with a 2.25 in plunger: Lea's upstroke term is
    # negative; it is floored at zero, so the coefficient stays at Gibbs' value for
    # any viscosity (no jump at mu > 0) and never falls below it.
    kw: dict[str, Any] = {
        "sound_speed": 5000.0, "rod_length": 1300.0, "damping_factor": 0.05,
        "rod_diameter": 0.75 * 0.0254, "rod_density": 7850.0,
        "tubing_inner_diameter": 2.441 * 0.0254, "plunger_area": math.pi * (2.25 * 0.0254) ** 2 / 4,
    }  # fmt: skip
    gibbs = math.pi * 5000.0 * 0.05 / (2 * 1300.0)
    for mu in (0.0, 1e-6, 1e-3, 0.1):
        d = damping_coefficients(viscosity=mu, **kw)
        assert d.upstroke == pytest.approx(gibbs)
        assert d.downstroke >= gibbs
    # Small plunger: the annulus term is positive and grows with the viscosity.
    small = {**kw, "plunger_area": math.pi * (1.25 * 0.0254) ** 2 / 4}
    ups = [damping_coefficients(viscosity=mu, **small).upstroke for mu in (0.0, 1e-3, 1e-2)]
    assert ups[0] == pytest.approx(gibbs)
    assert ups[0] < ups[1] < ups[2]


def test_pump_fluid_separates_only_free_gas() -> None:
    fluid = BlackOil(api=35.0, gas_sg=0.75, gor=90.0, water_cut=0.3)
    p, t = 5.5e6, 340.0
    props = fluid.properties(p, t)
    fw, rs, rw = 0.3, float(props.rs), float(props.rw)
    free = (fluid.gor - rs) * (1 - fw) - rw * fw  # free gas per stock-tank liquid
    for es in (0.0, 0.4, 1.0):
        admitted = pump_fluid(fluid, p, t, gas_separation_efficiency=es)
        # Only free gas is vented: R' = R - Es * free / (1 - fw); dissolved gas stays.
        assert admitted.gor == pytest.approx(fluid.gor - es * free / (1 - fw), rel=1e-12)
        assert admitted.gor >= rs * (1 - 1e-12)
        # Free gas entering the pump: (1 - Es) times the intake value (gravity kept: ~1 %).
        a = free_gas_fraction(admitted, p, t)
        b = free_gas_fraction(fluid, p, t, gas_separation_efficiency=es)
        assert a == pytest.approx(b, rel=0.02, abs=1e-9)
    assert pump_fluid(fluid, p, t, gas_separation_efficiency=0.0) is fluid
    # Above the bubble point there is no free gas to separate.
    assert pump_fluid(fluid, 4e7, t, gas_separation_efficiency=0.9).gor == fluid.gor
    with pytest.raises(ValueError, match="gas_separation_efficiency"):
        pump_fluid(fluid, p, t, gas_separation_efficiency=1.5)


def test_pump_fluid_with_a_pvt_table_limits_rs_to_the_admitted_gor() -> None:
    table = PVTTable(
        pressure=(1e6, 5e6, 10e6), rs=(10.0, 40.0, 80.0), bo=(1.05, 1.15, 1.25), bubble_point=10e6
    )
    fluid = BlackOil(api=30.0, gas_sg=0.75, gor=80.0, pvt_table=table)
    # Venting gas lowers the GOR below the table's on purpose: no mismatch warning.
    admitted = pump_fluid(fluid, 2e6, 340.0, gas_separation_efficiency=0.5)
    assert admitted.gor == pytest.approx(80.0 - 0.5 * (80.0 - 17.5))
    assert admitted.properties(8e6, 340.0).rs == admitted.gor
    assert admitted.properties(2e6, 340.0).rs == pytest.approx(17.5)


def test_discharge_pressure_keeps_dissolved_gas() -> None:
    # The old treatment (GOR x (1 - Es)) also removed dissolved gas and made the tubing
    # column too heavy; with only free gas vented the discharge pressure is lower.
    rods = RodString(
        (RodSection(length=1500.0, diameter=0.875 * 0.0254),), polished_rod_diameter=0.0318
    )
    tubing = Tubing(inner_diameter=2.441 * 0.0254, outer_diameter=2.875 * 0.0254, anchored=True)
    fluid = BlackOil(api=35.0, gas_sg=0.75, gor=89.0, water_cut=0.5)
    kw: dict[str, Any] = {
        "liquid_rate": 100 / 86400, "wellhead_pressure": 1.0e6,
        "pump_temperature": 340.0, "surface_temperature": 300.0,
    }  # fmt: skip
    pd = discharge_pressure(rods, tubing, fluid, gas_separation_efficiency=0.7,
                            intake_pressure=5.5e6, **kw)  # fmt: skip
    old = discharge_pressure(rods, tubing, replace(fluid, gor=fluid.gor * 0.3), **kw)
    assert pd < old
    with pytest.raises(ValueError, match="intake_pressure"):
        discharge_pressure(rods, tubing, fluid, gas_separation_efficiency=0.7, **kw)


# --------------------------------------------------------------------------- #
# Simulation
# --------------------------------------------------------------------------- #
@pytest.mark.slow
def test_cards_are_physical() -> None:
    r = run()
    assert r.status == "ok"
    n = len(r.surface_load)
    assert n == 400
    # Polished-rod load swings around the buoyant rod weight.
    rods_mass = sum(7850.0 * s.area * 1.0868 * s.length for s in RODS.sections)
    assert r.minimum_polished_rod_load < rods_mass * 9.80665 < r.peak_polished_rod_load
    # Plunger stroke shorter than the surface stroke (rod stretch), but positive.
    assert 0.0 < np.ptp(r.pump_position) < MOTION.stroke_length
    # Steady state: the card closes on itself.
    assert r.surface_load[-1] == pytest.approx(r.surface_load[0], rel=0.05)
    assert r.liquid_rate > 0.0
    assert r.pump_displacement > r.liquid_rate * 0.9
    # Stress envelope: max ≥ min everywhere; max stress highest near the top.
    assert np.all(r.max_load >= r.min_load)
    assert r.depth[0] == pytest.approx(0.0, abs=1e-6)  # from the surface down
    assert r.depth[-1] == pytest.approx(RODS.length)
    assert r.max_load[-1] == pytest.approx(np.max(r.pump_load))


@pytest.mark.slow
def test_anchoring_increases_net_stroke() -> None:
    free = run(tubing=Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=False))
    anchored = run()
    assert anchored.pump_displacement > free.pump_displacement


@pytest.mark.slow
def test_free_gas_reduces_liquid_rate() -> None:
    """Twice over: gas takes room in the barrel, and the valves open late.

    With 93 % of free gas at the intake the pump takes in fluid over 44 % of its stroke
    only (see tests/rodpump/test_pump_chamber.py), so the liquid delivered is well
    below the liquid fraction of the displacement.
    """
    dead = run()
    # Against 4.83 MPa above the pump (a light column: most of the gas goes up the tubing).
    gassy = run(fluid=GASSY, intake_pressure=1.0e6, discharge_pressure=4.83e6)
    assert free_gas_fraction(GASSY, 1.0e6, 340.0) == pytest.approx(0.93, abs=0.005)
    assert gassy.status == "ok"
    assert gassy.effective_pump_stroke == pytest.approx(0.44 * gassy.pump_stroke, rel=0.05)
    assert 0.0 < gassy.liquid_rate < 0.6 * (1.0 - 0.93) * dead.liquid_rate


def test_water_alone_is_pumped() -> None:
    """A water cut of 1 (#74): no oil and no gas, in the tubing and in the pump.

    The run is that of the same water with a trace of dead oil, which is how such a
    fluid had to be written before. Nothing is warned about: the oil of the fluid's
    description, which here has gas and is colder at the wellhead than the data of its
    viscosity correlation, does not exist.
    """
    well: dict[str, Any] = {"pump_temperature": 320.0, "surface_temperature": 285.0}
    water = BlackOil(api=30.0, gas_sg=0.7, gor=150.0, water_cut=1.0, water_sg=1.05)
    trace = BlackOil(
        api=30.0, gas_sg=0.7, gor=0.0, water_cut=1.0 - 1e-9, water_sg=1.05,
        correlations=Correlations(dead_oil_viscosity="beal"),
    )  # fmt: skip
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        r = simulate(
            RODS, TUBING, PUMP, MOTION, water, intake_pressure=1.5e6, wellhead_pressure=1.0e6,
            damping_viscosity=0.01, points_per_cycle=400, **well,
        )  # fmt: skip
        assert free_gas_fraction(water, 1.5e6, 320.0) == 0.0
        assert pump_fluid(water, 1.5e6, 320.0, gas_separation_efficiency=0.5) is water
    ref = run(fluid=trace, **well)
    assert r.status == ref.status == "ok"
    assert r.discharge_pressure == pytest.approx(ref.discharge_pressure, rel=1e-8)
    assert r.liquid_rate == pytest.approx(ref.liquid_rate, rel=1e-8)
    assert r.liquid_rate * 86400.0 == pytest.approx(39.6, abs=0.05)  # m³/d
    np.testing.assert_allclose(r.surface_load, ref.surface_load, rtol=0.0, atol=1e-3)


@pytest.mark.slow
def test_explicit_discharge_pressure_is_used() -> None:
    r = run(discharge_pressure=9.0e6)
    assert r.discharge_pressure == 9.0e6


@pytest.mark.slow
def test_more_damping_adds_drag_both_ways() -> None:
    # Viscous drag opposes rod motion: higher peak load on the upstroke and lower
    # minimum load on the downstroke.
    low = run(damping_factor=0.02)
    high = run(damping_factor=0.3)
    assert high.peak_polished_rod_load > low.peak_polished_rod_load
    assert high.minimum_polished_rod_load < low.minimum_polished_rod_load


def test_grid_with_fewer_than_two_cells_is_an_error() -> None:
    # 50 steps of 0.15 s: a stress wave travels 770 m in one step, more than half of the
    # 1,300 m string, which then cannot be divided into the two cells the scheme needs.
    with pytest.raises(
        InvalidInputError, match=r"points_per_cycle = 50 is too small .* at least 60"
    ):
        simulate(
            RODS, TUBING, PUMP, MOTION, DEAD_OIL, intake_pressure=1.5e6,
            wellhead_pressure=1.0e6, pump_temperature=340.0, surface_temperature=300.0,
            damping_viscosity=0.01, points_per_cycle=50, discharge_pressure=1.0e7,
        )  # fmt: skip


def test_rod_string_too_short_for_any_grid_is_an_error() -> None:
    # A 2 m string: a stress wave crosses it in 0.4 ms, so two cells would take more
    # time steps per cycle than simulate accepts. The default (the cap) is not enough
    # either, and the message says what is wrong instead of asking for more points.
    stub = RodString((RodSection(length=2.0, diameter=0.75 * IN),), polished_rod_diameter=1.25 * IN)
    with pytest.raises(
        InvalidInputError, match=r"rod string \(2 m\) is too short .* above the limit of 25000"
    ):
        simulate(
            stub, TUBING, PUMP, MOTION, DEAD_OIL, intake_pressure=1.5e6,
            wellhead_pressure=1.0e6, pump_temperature=340.0, surface_temperature=300.0,
            damping_viscosity=0.01, discharge_pressure=1.0e7,
        )  # fmt: skip


def test_discharge_pressure_needs_a_complete_traverse() -> None:
    # Gas at a low wellhead pressure, faster than the critical flow of the Olujic method:
    # the traverse stops at the wellhead, whose pressure is not the discharge pressure.
    rods = RodString(
        (RodSection(length=800.0, diameter=0.875 * IN),), polished_rod_diameter=1.25 * IN
    )
    gassy = BlackOil(api=30.0, gas_sg=0.7, gor=2000.0, water_cut=0.0)
    kw: dict[str, Any] = {
        "liquid_rate": 300 / 86_400,
        "wellhead_pressure": 2.0e5,
        "pump_temperature": 340.0,
        "surface_temperature": 300.0,
    }
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        with pytest.raises(InvalidInputError, match=r"'critical_flow', 0 m of 800 m"):
            discharge_pressure(rods, TUBING, gassy, method="olujic", **kw)
        # The same stream leaving at 3 MPa is far below critical flow.
        kw["wellhead_pressure"] = 3.0e6
        assert discharge_pressure(rods, TUBING, gassy, method="olujic", **kw) > 3.0e6


@pytest.mark.filterwarnings("ignore::rodlift.exceptions.RodliftWarning")
def test_flowing_well_warns() -> None:
    with pytest.warns(RodliftWarning, match="flow without the pump"):
        simulate(
            RODS, TUBING, PUMP, MOTION, DEAD_OIL, intake_pressure=2.0e7,
            wellhead_pressure=1.0e6, pump_temperature=340.0, surface_temperature=300.0,
            damping_viscosity=0.01, points_per_cycle=100, discharge_pressure=1.0e7,
        )  # fmt: skip


def test_pump_tagging_detected() -> None:
    deep = RodString(
        (
            RodSection(length=1200.0, diameter=0.875 * IN),
            RodSection(length=1300.0, diameter=0.75 * IN),
        ),
        polished_rod_diameter=1.25 * IN,
    )
    r = run(
        rods=deep,
        pump=Pump(plunger_diameter=2.25 * IN, dead_space=0.005),
        tubing=Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=False),
        intake_pressure=3.0e5,
        wellhead_pressure=2.0e6,
    )
    assert r.status == "pump_tagging"
    assert r.min_valve_spacing < 0.0
    assert math.isnan(r.pump_displacement)


@pytest.mark.slow
def test_measured_viscosity_fluid_reaches_discharge_traverse() -> None:
    """The tubing traverse keeps every fluid option (here two measured viscosities)."""
    fluid = BlackOil(
        api=30.0,
        gas_sg=0.7,
        gor=50.0,
        water_cut=0.2,
        correlations=Correlations(dead_oil_viscosity="astm_d341"),
        viscosity_reference=((311.0, 0.012), (372.0, 0.004)),
    )
    r = run(fluid=fluid)
    assert r.status == "ok"
    assert r.discharge_pressure > 1.0e6


def _simulate_warning(**kw: Any) -> tuple[RodPumpResult, list[str]]:
    args: dict[str, Any] = {
        "intake_pressure": 1.5e6,
        "wellhead_pressure": 1.0e6,
        "pump_temperature": 340.0,
        "surface_temperature": 300.0,
        "damping_viscosity": 0.01,
        "points_per_cycle": 400,
        **kw,
    }
    rods, pump, tubing = args.pop("rods", RODS), args.pop("pump", PUMP), args.pop("tubing", TUBING)
    motion = args.pop("motion", MOTION)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", RodliftWarning)
        r = simulate(rods, tubing, pump, motion, DEAD_OIL, **args)
    return r, [str(w.message) for w in caught if issubclass(w.category, RodliftWarning)]


@pytest.mark.slow
def test_unliftable_fluid_load_warns() -> None:
    """400 MPa at the discharge: the rods stretch by the whole stroke.

    The plunger moves only as much as the liquid between the valves gives, 0.6 % of the
    stroke with 25 cm of it. (With 50 cm it moves 1.2 % since #124, which compresses a
    gas-free oil as a dead oil.)
    """
    pump = Pump(plunger_diameter=1.75 * IN, dead_space=0.25)
    r, messages = _simulate_warning(discharge_pressure=4.0e8, pump=pump)
    assert np.ptp(r.pump_position) < 0.01 * MOTION.stroke_length
    assert any("hardly moves" in m for m in messages)


def test_tagging_warns_and_keeps_the_cards_complete() -> None:
    deep = RodString(
        (
            RodSection(length=1200.0, diameter=0.875 * IN),
            RodSection(length=1300.0, diameter=0.75 * IN),
        ),
        polished_rod_diameter=1.25 * IN,
    )
    r, messages = _simulate_warning(
        rods=deep,
        pump=Pump(plunger_diameter=2.25 * IN, dead_space=0.005),
        tubing=Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=False),
        intake_pressure=3.0e5,
        wellhead_pressure=2.0e6,
    )
    assert r.status == "pump_tagging"
    assert r.min_valve_spacing < 0.0
    assert len(messages) == 1
    assert "reaches the standing valve" in messages[0]
    assert f"would pass it by {-r.min_valve_spacing:.3g} m" in messages[0]
    # The contact is not modelled: the cards are those of the same pump with the
    # standing valve lower by that distance, and nothing is reported as pumped.
    assert np.all(np.isfinite(r.surface_load))
    assert np.all(np.isfinite(r.pump_position))
    assert np.isfinite(r.peak_polished_rod_load)
    assert all(math.isnan(value) for value in (r.pump_stroke, r.pump_displacement, r.liquid_rate))
    # This pump would not pump with more spacing either: its plunger stays on the fluid
    # below it, and the travel is taken up by the stretch of the unanchored tubing.
    assert r.respaced_pump_stroke == r.respaced_liquid_rate == 0.0


@pytest.mark.parametrize(
    "kw",
    [
        {"intake_pressure": math.nan},
        {"pump_temperature": -1.0},
        {"damping_viscosity": -0.1},
        {"damping_factor": math.inf},
        {"cycles": 0},
        {"discharge_pressure": 0.0},
    ],
)
def test_simulate_rejects_bad_inputs(kw: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match=r"must|cycles"):
        run(**kw)


def test_model_rejects_nan() -> None:
    with pytest.raises(ValueError, match="finite"):
        RodSection(length=math.nan, diameter=0.02)
    with pytest.raises(ValueError, match="finite"):
        Pump(plunger_diameter=math.nan, dead_space=0.5)
    with pytest.raises(ValueError, match="finite"):
        SurfaceMotion(
            stroke_length=2.5,
            strokes_per_minute=8.0,
            cosine_coefficients=(math.nan,),
            sine_coefficients=(0.5,),
        )


@pytest.mark.slow
def test_default_run_reaches_periodic_state() -> None:
    fast = SurfaceMotion(stroke_length=2.5, strokes_per_minute=15.0)
    _, few = _simulate_warning(motion=fast, cycles=4)
    r, default = _simulate_warning(motion=fast)
    assert any("not yet periodic" in m for m in few)
    assert not any("not yet periodic" in m for m in default)
    assert r.status == "ok"


def test_harmonic_and_default_motion() -> None:
    from rodlift.rodpump import CONVENTIONAL_UNIT_AVERAGE  # noqa: PLC0415

    h = SurfaceMotion.harmonic(stroke_length=2.0, strokes_per_minute=6.0)
    assert h.position(0.0) == pytest.approx(0.0, abs=1e-12)
    assert h.position(math.pi) == pytest.approx(2.0)
    assert h.position(math.pi / 2) == pytest.approx(1.0)
    default = SurfaceMotion(stroke_length=2.0, strokes_per_minute=6.0)
    assert default.cosine_coefficients == CONVENTIONAL_UNIT_AVERAGE["cosine_coefficients"]
    assert default.position_offset == CONVENTIONAL_UNIT_AVERAGE["position_offset"]
    assert default == SurfaceMotion(
        stroke_length=2.0, strokes_per_minute=6.0, **CONVENTIONAL_UNIT_AVERAGE
    )


MOTIONS = {
    "conventional": MOTION,
    "harmonic": SurfaceMotion.harmonic(stroke_length=2.5, strokes_per_minute=8.0),
}


@pytest.mark.parametrize("name", MOTIONS)
def test_surface_motion_array_matches_scalar(name: str) -> None:
    motion = MOTIONS[name]
    thetas = np.linspace(-1.0, 8.0, 60).reshape(3, 20)
    for method in (motion.position, motion.velocity, motion.normalised_velocity):
        out = method(thetas)
        assert isinstance(out, np.ndarray)
        assert out.shape == thetas.shape
        expected = np.array([[method(float(t)) for t in row] for row in thetas])
        np.testing.assert_allclose(out, expected, rtol=1e-12, atol=1e-12)
        assert type(method(np.float64(1.0))) is float
    empty = SurfaceMotion(
        stroke_length=2.0,
        strokes_per_minute=8.0,
        cosine_coefficients=(),
        sine_coefficients=(),
        position_offset=0.5,
    )
    np.testing.assert_array_equal(empty.position([0.0, 1.0]), [1.0, 1.0])


@settings(max_examples=60, deadline=None)
@given(
    st.sampled_from(list(MOTIONS)),
    st.lists(st.floats(-10.0, 10.0), min_size=1, max_size=20).map(np.array),
    st.integers(-3, 3),
)
def test_surface_motion_periodic_and_velocity_is_the_derivative(
    name: str, theta: np.ndarray, turns: int
) -> None:
    motion = MOTIONS[name]
    s = motion.stroke_length
    x = motion.position(theta)
    np.testing.assert_allclose(motion.position(theta + 2 * math.pi * turns), x, atol=1e-12 * s)
    h = 1e-5
    dx = (motion.position(theta + h) - motion.position(theta - h)) / (2 * h)
    np.testing.assert_allclose(motion.velocity(theta), motion.angular_speed * dx, atol=1e-7 * s)


@pytest.mark.parametrize(
    ("strokes_per_minute", "least"),
    [(10.0, 3), (12.0, 4), (4.0, 2), (3.0, 1)],
)
def test_a_run_lasts_the_first_whole_number_of_cycles_beyond_15_s(
    strokes_per_minute: float, least: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The least run of ``simulate`` without ``cycles``, as its docstring says (#309).

    3 cycles (18 s) at 10 strokes/min; 4 (20 s) at 12, where 3 last 15 s exactly; 2 (30 s)
    at 4; and 1 (20 s) at 3.
    """
    simulator = sys.modules["rodlift.rodpump.simulate"]
    run_cycles = simulator._run_cycles
    asked: list[int] = []

    def counting(*args: Any, **kwargs: Any) -> Any:
        asked.append(args[3])  # n_min
        return run_cycles(*args, **kwargs)

    monkeypatch.setattr(simulator, "_run_cycles", counting)
    motion = SurfaceMotion(stroke_length=2.5, strokes_per_minute=strokes_per_minute)
    run(motion=motion, points_per_cycle=200)
    assert asked == [least]
    assert (least - 1) * 60.0 / strokes_per_minute <= 15.0 < least * 60.0 / strokes_per_minute


def test_scalar_results_are_plain_floats() -> None:
    r = run(cycles=2)
    for name in ("liquid_rate", "pump_displacement", "discharge_pressure", "min_valve_spacing"):
        assert type(getattr(r, name)) is float, name


def test_discharge_pressure_of_an_oil_that_no_pump_could_lift() -> None:
    """The example of issue #123, which ended in "vsg must be finite", at 30 m³/d.

    A gas-free 13 °API oil up 1,800 m of 2 3/8 in tubing around 3/4 in rods: its
    viscosity grows with the pressure, and the pressure with its viscosity. The
    traverse from the wellhead reaches 850 MPa 630 m down, where the fluid properties
    can no longer be evaluated. (At the 20 m³/d of the issue it reaches the pump at
    640 MPa since #124, which compresses a gas-free oil as a dead oil.)
    """
    rods = RodString(
        (RodSection(length=1800.0, diameter=0.75 * IN),), polished_rod_diameter=1.25 * IN
    )
    tubing = Tubing(inner_diameter=1.995 * IN, outer_diameter=2.375 * IN)
    fluid = BlackOil(
        api=13.0,
        gas_sg=0.63,
        gor=0.0,
        water_cut=0.0,
        correlations=Correlations(dead_oil_viscosity="beal", undersaturated_oil_viscosity="beal"),
    )
    conditions: dict[str, Any] = {
        "wellhead_pressure": 4.3e5, "pump_temperature": 325.0, "surface_temperature": 294.0,
    }  # fmt: skip
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        with pytest.raises(InvalidInputError, match="out_of_correlation_domain") as error:
            discharge_pressure(rods, tubing, fluid, liquid_rate=30.0 / 86400.0, **conditions)
        message = str(error.value)
        assert "vsg" not in message
        assert "stopped before the pump" in message
        assert "more pressure than any pump gives" in message
        # simulate() computes the same discharge pressure when none is given.
        with pytest.raises(InvalidInputError, match="out_of_correlation_domain"):
            simulate(
                rods, tubing, Pump(plunger_diameter=1.5 * IN, dead_space=0.5),
                SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0), fluid,
                intake_pressure=1.5e6, damping_viscosity=0.5, **conditions,
            )  # fmt: skip


def test_discharge_pressure_error_names_the_reason_of_the_stop() -> None:
    """Critical flow at the wellhead is not a matter of fluid properties: no such hint."""
    rods = RodString(
        (RodSection(length=800.0, diameter=0.875 * IN),), polished_rod_diameter=1.25 * IN
    )
    tubing = Tubing(inner_diameter=1.995 * IN, outer_diameter=2.375 * IN)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        with pytest.raises(InvalidInputError, match="status 'critical_flow'") as error:
            discharge_pressure(
                rods, tubing, BlackOil(api=35.0, gas_sg=0.7, gor=5000.0),
                liquid_rate=500.0 / 86400.0, wellhead_pressure=1.1e5,
                pump_temperature=330.0, surface_temperature=300.0,
            )  # fmt: skip
    assert "there is no discharge pressure" in str(error.value)
    assert "fluid properties" not in str(error.value)


# --------------------------------------------------------------------------- #
# The tubing above the pump: an annulus around each rod section
# --------------------------------------------------------------------------- #
LIVE_OIL = BlackOil(api=30.0, gas_sg=0.7, gor=100.0, water_cut=0.3)
TUBING_FLOW: dict[str, Any] = {
    "liquid_rate": 20.0 / 86400.0, "wellhead_pressure": 1.0e6, "pump_temperature": 340.0,
    "surface_temperature": 300.0,
}  # fmt: skip


def tapered(*sections: tuple[float, float]) -> RodString:
    """Rod string from (length m, diameter in) pairs, top first."""
    return RodString(
        tuple(RodSection(length=length, diameter=d * IN) for length, d in sections),
        polished_rod_diameter=1.25 * IN,
    )


def test_discharge_pressure_is_the_traverse_of_the_annulus_around_each_rod_section() -> None:
    rods = tapered((750.0, 0.875), (750.0, 0.75))
    # The pipe is listed from the pump up: the bottom rod section comes first.
    annulus = Pipe(
        tuple(
            PipeSection(
                length=750.0,
                inclination=math.pi / 2,
                diameter=TUBING.inner_diameter,
                inner_string_diameter=d * IN,
            )
            for d in (0.75, 0.875)
        )
    )
    expected = pressure_traverse(
        annulus, LIVE_OIL, liquid_rate=TUBING_FLOW["liquid_rate"], pressure=1.0e6, start="outlet",
        inlet_temperature=340.0, outlet_temperature=300.0, method="aziz_govier_fogarasi",
    )  # fmt: skip
    assert expected.status == "ok"
    assert discharge_pressure(rods, TUBING, LIVE_OIL, **TUBING_FLOW) == expected.end_pressure
    # The order of the sections matters: the wider gap is where the gas takes more room.
    upside_down = tapered((750.0, 0.75), (750.0, 0.875))
    other = discharge_pressure(upside_down, TUBING, LIVE_OIL, **TUBING_FLOW)
    assert other != pytest.approx(expected.end_pressure, rel=1e-4)


def test_every_pipe_and_tubing_has_the_roughness_of_commercial_steel() -> None:
    """One default roughness behind the five signatures (issue #283).

    The tubing of the rod pump took 1.83e-4 m and every other pipe 4.572e-5 m, so one
    annulus had two discharge pressures; the test above holds them equal.
    """
    feet = COMMERCIAL_STEEL_ROUGHNESS / 0.3048
    assert feet == pytest.approx(0.00015, rel=1e-15)
    defaults = {
        "PipeSection": inspect.signature(PipeSection).parameters["roughness"].default,
        "Pipe.vertical_well": inspect.signature(Pipe.vertical_well).parameters["roughness"].default,
        "Pipe.straight": inspect.signature(Pipe.straight).parameters["roughness"].default,
        "discharge_pressure": inspect.signature(discharge_pressure).parameters["roughness"].default,
        "SimulationOptions": SimulationOptions().tubing_roughness,
    }
    assert defaults == dict.fromkeys(defaults, COMMERCIAL_STEEL_ROUGHNESS)
    section = PipeSection(length=1.0, inclination=0.0, diameter=0.05)
    assert section.roughness == COMMERCIAL_STEEL_ROUGHNESS
    assert Pipe.vertical_well(1000.0, 0.062).sections[0].roughness == COMMERCIAL_STEEL_ROUGHNESS


def test_short_section_of_sinker_bars_hardly_changes_the_discharge_pressure() -> None:
    """Each rod section counts for its own length (issue #69).

    One centimetre of 1 1/2 in bars under these rods used to give their diameter to the
    whole tubing: 11.0 MPa in the place of 6.7, with ``hagedorn_brown_modified``, the
    default method then (issue #338), which the test keeps.
    """
    flow = {**TUBING_FLOW, "method": "hagedorn_brown_modified"}
    plain = discharge_pressure(tapered((750.0, 0.875), (750.0, 0.75)), TUBING, LIVE_OIL, **flow)
    stub = discharge_pressure(
        tapered((750.0, 0.875), (749.99, 0.75), (0.01, 1.5)), TUBING, LIVE_OIL, **flow
    )
    assert plain == pytest.approx(6.83e6, rel=0.01)
    assert stub == pytest.approx(plain, rel=1e-4)
    # A hundred metres of them do count, for a hundred metres.
    bars = discharge_pressure(
        tapered((750.0, 0.875), (650.0, 0.75), (100.0, 1.5)), TUBING, LIVE_OIL, **flow
    )
    assert 1e-3 < abs(bars / plain - 1.0) < 0.1


def test_dead_oil_at_a_low_rate_is_the_static_column_whatever_the_rods() -> None:
    thin = discharge_pressure(tapered((1500.0, 0.625)), TUBING, DEAD_OIL, **TUBING_FLOW)
    thick = discharge_pressure(tapered((1500.0, 1.125)), TUBING, DEAD_OIL, **TUBING_FLOW)
    # A little more friction in the narrower gap: laminar flow, with the friction of an
    # annulus (about 1.47 times that of a pipe of the hydraulic diameter for both strings).
    assert thick == pytest.approx(thin, rel=4e-3)
    assert thick > thin


def test_simulation_takes_its_discharge_pressure_from_that_traverse() -> None:
    rods = tapered((750.0, 0.875), (745.0, 0.75), (5.0, 1.5))
    r = run(rods=rods, fluid=LIVE_OIL, intake_pressure=3.0e6)
    expected = discharge_pressure(
        rods, TUBING, LIVE_OIL,
        liquid_rate=PUMP.area * MOTION.stroke_length * MOTION.strokes_per_minute / 60.0
        * (1.0 - float(free_gas_fraction(LIVE_OIL, 3.0e6, 340.0))),
        wellhead_pressure=1.0e6, pump_temperature=340.0, surface_temperature=300.0,
    )  # fmt: skip
    assert r.discharge_pressure == expected


def test_a_rod_string_of_six_sections() -> None:
    """No limit on the number of sections (#91): six tapers, and one section cut in six."""
    six = tapered((300.0, 1.0), (300.0, 0.875), (300.0, 0.75), (300.0, 0.875), (200.0, 1.0),
                  (100.0, 1.5))  # fmt: skip
    r = run(rods=six)
    assert r.status == "ok"
    assert r.depth[0] == 0.0
    assert r.depth[-1] == pytest.approx(1500.0)
    # The envelope repeats the depth of each of the five changes of diameter.
    assert int(np.count_nonzero(np.diff(r.depth) == 0.0)) == 5
    loading = rod_string_loading(r, six)
    assert np.shape(loading.loading_percent) == (6,)
    assert np.all(np.isfinite(loading.loading_percent))
    # The same rods described as one section and as six pieces of it: the same well.
    whole = run(rods=tapered((1500.0, 0.875)), points_per_cycle=1200)
    pieces = run(rods=tapered(*[(250.0, 0.875)] * 6), points_per_cycle=1200)
    assert pieces.peak_polished_rod_load == pytest.approx(whole.peak_polished_rod_load, rel=2e-3)
    assert pieces.minimum_polished_rod_load == pytest.approx(
        whole.minimum_polished_rod_load, rel=5e-3
    )
    assert pieces.pump_displacement == pytest.approx(whole.pump_displacement, rel=1e-3)
