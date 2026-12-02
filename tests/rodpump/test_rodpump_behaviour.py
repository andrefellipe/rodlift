"""Behavioural tests for the sucker-rod pumping simulator."""

from __future__ import annotations

import math
import warnings
from dataclasses import replace
from typing import Any

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rodlift.exceptions import InvalidInputError, RodliftWarning, SimulationWarning
from rodlift.pvt import BlackOil, Correlations, PVTTable
from rodlift.rodpump import (
    Pump,
    RodPumpResult,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
    damping_coefficients,
    discharge_pressure,
    free_gas_fraction,
    minimum_points_per_cycle,
    pump_fluid,
    simulate,
)
from rodlift.rodpump.damping import annulus_k1, annulus_k2
from rodlift.rodpump.simulate import _elements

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
    with pytest.raises(ValueError, match="one to four"):
        RodString((), polished_rod_diameter=0.03)
    with pytest.raises(ValueError, match="one to four"):
        RodString(
            tuple(RodSection(length=100.0, diameter=0.02) for _ in range(5)),
            polished_rod_diameter=0.03,
        )
    with pytest.raises(ValueError, match="inner_diameter"):
        Tubing(inner_diameter=0.08, outer_diameter=0.07)
    with pytest.raises(ValueError, match="efficiency"):
        Pump(plunger_diameter=0.04, dead_space=0.5, gas_separation_efficiency=1.5)
    with pytest.raises(ValueError, match="positive"):
        SurfaceMotion(stroke_length=0.0, strokes_per_minute=8.0)
    with pytest.raises(ValueError, match="equal length"):
        SurfaceMotion(stroke_length=2.0, strokes_per_minute=8.0, a=(0.1,), b=(0.1, 0.2))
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
    assert r.depth[0] == pytest.approx(RODS.length)  # pump end first
    assert r.max_load[0] == pytest.approx(np.max(r.pump_load))
    assert r.depth[-1] == pytest.approx(0.0, abs=1e-6)


@pytest.mark.slow
def test_anchoring_increases_net_stroke() -> None:
    free = run(tubing=Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=False))
    anchored = run()
    assert anchored.pump_displacement > free.pump_displacement


@pytest.mark.slow
def test_free_gas_reduces_liquid_rate() -> None:
    dead = run()
    gassy = run(fluid=GASSY, intake_pressure=1.0e6)
    assert free_gas_fraction(GASSY, 1.0e6, 340.0) > 0.3
    assert gassy.liquid_rate < dead.liquid_rate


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


def test_coarse_grid_warns() -> None:
    with pytest.warns(SimulationWarning, match=r"sections? 1 .* use points_per_cycle >= 129"):
        r = simulate(
            RODS, TUBING, PUMP, MOTION, DEAD_OIL, intake_pressure=1.5e6,
            wellhead_pressure=1.0e6, pump_temperature=340.0, surface_temperature=300.0,
            damping_viscosity=0.01, points_per_cycle=50, discharge_pressure=1.0e7,
        )  # fmt: skip
    assert r.status == "under_resolved"


# A 100 m section of sinker bars: 2 a T / L = 770 points at 8 strokes/min.
SINKER_BARS = RodString(
    (
        RodSection(length=700.0, diameter=0.875 * IN),
        RodSection(length=700.0, diameter=0.75 * IN),
        RodSection(length=100.0, diameter=1.5 * IN),
    ),
    polished_rod_diameter=1.25 * IN,
)


def test_under_resolved_section_is_not_ok() -> None:
    """One element in the bottom section: the numbers are returned, marked and explained."""
    assert minimum_points_per_cycle(SINKER_BARS, MOTION) == 770
    r, messages = _simulate_warning(
        rods=SINKER_BARS, discharge_pressure=1.5e7, points_per_cycle=200, cycles=2
    )
    assert r.status == "under_resolved"
    assert np.all(np.isfinite(r.surface_load))
    grid = [m for m in messages if "rod grid" in m]
    assert len(grid) == 1
    assert "points_per_cycle = 200" in grid[0]
    assert "section 3 (100 m)" in grid[0]
    assert "section 1" not in grid[0]
    assert "use points_per_cycle >= 770" in grid[0]
    # At the stated number of points the grid is fine: no status, no warning.
    r, messages = _simulate_warning(
        rods=SINKER_BARS, discharge_pressure=1.5e7, points_per_cycle=770, cycles=2
    )
    assert r.status == "ok"
    assert not any("rod grid" in m for m in messages)


@pytest.mark.slow
def test_resolved_grids_agree_where_the_coarse_one_does_not() -> None:
    """The reported case: 103 kN on the coarse grid against 78 kN on resolved ones."""
    peak, rate = {}, {}
    for points in (200, 770, 1000):
        r, _ = _simulate_warning(
            rods=SINKER_BARS, discharge_pressure=1.5e7, points_per_cycle=points
        )
        peak[points], rate[points] = r.peak_polished_rod_load, r.liquid_rate * 86_400
    assert peak[770] == pytest.approx(peak[1000], rel=0.01)
    assert rate[770] == pytest.approx(rate[1000], rel=0.01)
    assert peak[200] > 1.25 * peak[1000]
    assert rate[200] < 0.6 * rate[1000]


def test_a_stopped_run_keeps_its_status_on_a_coarse_grid() -> None:
    # A run that stops keeps the status of the stop, also on a grid that is too coarse.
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
        points_per_cycle=60,
    )
    assert any("rod grid" in m for m in messages)
    assert r.status == "pump_tagging"


def test_section_too_short_for_any_grid() -> None:
    # A 1 m section would need more points than simulate accepts: say what to do.
    stub = RodString(
        (RodSection(length=1299.0, diameter=0.875 * IN), RodSection(length=1.0, diameter=1.5 * IN)),
        polished_rod_diameter=1.25 * IN,
    )
    needed = minimum_points_per_cycle(stub, MOTION)
    assert needed > 25_000
    r, messages = _simulate_warning(rods=stub, discharge_pressure=1.0e7, cycles=1)
    assert r.status == "under_resolved"
    assert any(f"points_per_cycle = {needed}, above the limit of 25000" in m for m in messages)
    assert any("part of its neighbour" in m for m in messages)


@settings(max_examples=200, deadline=None)
@given(
    lengths=st.lists(st.floats(5.0, 3000.0), min_size=1, max_size=4),
    spm=st.floats(1.0, 20.0),
    modulus=st.floats(5.0e10, 2.2e11),
)
def test_minimum_points_per_cycle_is_the_threshold(
    lengths: list[float], spm: float, modulus: float
) -> None:
    """Two elements in every section at the number returned, and not with one point less."""
    rods = RodString(
        tuple(RodSection(length=x, diameter=0.875 * IN) for x in lengths),
        polished_rod_diameter=1.25 * IN,
        elastic_modulus=modulus,
    )
    motion = SurfaceMotion(stroke_length=2.5, strokes_per_minute=spm)
    n = minimum_points_per_cycle(rods, motion)
    assert n >= 2
    assert min(_elements(rods, motion.period, n)) >= 2
    if n > 2:
        assert min(_elements(rods, motion.period, n - 1)) < 2
    # The shortest section sets it: 2 a T / L, rounded up.
    exact = 2.0 * rods.sound_speed * motion.period / min(lengths)
    assert abs(n - max(math.ceil(exact), 2)) <= 1
    # No element is shorter than the distance a wave travels in a time step.
    step = rods.sound_speed * motion.period / n
    for length, m in zip(lengths, _elements(rods, motion.period, n), strict=True):
        assert length / m >= step * (1.0 - 1e-12)


def test_discharge_pressure_needs_a_complete_traverse() -> None:
    # Near-sonic gas flow at a low wellhead pressure is outside the Olujic method: the
    # traverse stops at the wellhead, whose pressure is not the discharge pressure.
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
        with pytest.raises(InvalidInputError, match=r"'out_of_correlation_domain', 0 m of 800 m"):
            discharge_pressure(rods, TUBING, gassy, method="olujic", **kw)
        assert discharge_pressure(rods, TUBING, gassy, **kw) > 2.0e5  # the default method


@pytest.mark.filterwarnings("ignore::rodlift.exceptions.RodliftWarning")
def test_flowing_well_warns() -> None:
    with pytest.warns(RodliftWarning, match="flow without the pump"):
        simulate(
            RODS, TUBING, PUMP, MOTION, DEAD_OIL, intake_pressure=2.0e7,
            wellhead_pressure=1.0e6, pump_temperature=340.0, surface_temperature=300.0,
            damping_viscosity=0.01, points_per_cycle=50, discharge_pressure=1.0e7,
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
    assert r.min_valve_spacing <= 0.0
    assert r.pump_displacement == 0.0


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
    r, messages = _simulate_warning(discharge_pressure=4.0e8)
    assert np.ptp(r.pump_position) < 0.01 * MOTION.stroke_length
    assert any("hardly moves" in m for m in messages)


def test_early_stop_warns_and_leaves_nan() -> None:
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
    assert any("stopped" in m for m in messages)
    assert np.isnan(r.surface_load[-1])
    assert np.isfinite(r.peak_polished_rod_load)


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
        SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0, a=(math.nan,), b=(0.5,))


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
    assert default.a == CONVENTIONAL_UNIT_AVERAGE["a"]
    assert default.c0 == CONVENTIONAL_UNIT_AVERAGE["c0"]


# --------------------------------------------------------------------------- #
# Per-run PVT memoisation
# --------------------------------------------------------------------------- #
SEPARATOR_PUMP = Pump(plunger_diameter=1.75 * IN, dead_space=0.5, gas_separation_efficiency=0.3)


def test_chamber_fluid_terms_match_public_functions() -> None:
    from rodlift.rodpump import liquid_compressibility  # noqa: PLC0415
    from rodlift.rodpump.simulate import _RodModel  # noqa: PLC0415

    model = _RodModel(
        RODS, TUBING, SEPARATOR_PUMP, GASSY,
        dt=0.01, pd=8e6, psuc=1.5e6, wellhead_pressure=1e6, pump_temperature=340.0,
        damping_viscosity=0.01, damping_factor=0.05, water_compressibility=5e-10,
    )  # fmt: skip
    # The model holds the admitted fluid: separation is applied before, not again here.
    for p in (1.5e6, 3.3e6, 8e6):
        kl = liquid_compressibility(GASSY, p, 340.0, water_compressibility=5e-10)
        al = free_gas_fraction(GASSY, p, 340.0)
        assert model.fluid_terms(p) == (kl, al)  # exactly
        assert model.chamber_fluid(p) == (kl, al)
        assert model.chamber_fluid(p) == (kl, al)  # from the cache


def test_pvt_memoisation_gives_identical_cards(monkeypatch: pytest.MonkeyPatch) -> None:
    from rodlift.rodpump.simulate import _RodModel  # noqa: PLC0415

    calls = {"n": 0}
    real = BlackOil.properties

    def counting(self: BlackOil, pressure: Any, temperature: Any) -> Any:
        calls["n"] += 1
        return real(self, pressure, temperature)

    monkeypatch.setattr(BlackOil, "properties", counting)
    kw: dict[str, Any] = {"fluid": GASSY, "discharge_pressure": 8e6, "cycles": 3}
    cached = run(**kw)
    n_cached = calls["n"]
    calls["n"] = 0
    monkeypatch.setattr(_RodModel, "chamber_fluid", _RodModel.fluid_terms)
    uncached = run(**kw)
    assert n_cached < 0.75 * calls["n"]  # repeated chamber pressures are reused
    for name in ("surface_load", "pump_position", "pump_load", "max_load", "min_load"):
        np.testing.assert_array_equal(getattr(cached, name), getattr(uncached, name))
    assert cached.liquid_rate == uncached.liquid_rate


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
    empty = SurfaceMotion(stroke_length=2.0, strokes_per_minute=8.0, a=(), b=(), c0=0.5)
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


def test_plunger_root_solver_exits() -> None:
    from rodlift.rodpump.simulate import _root  # noqa: PLC0415

    assert _root(lambda x: x, 0.0, 1.0, 1e-9) == 0.0  # first guess is the root
    assert _root(lambda x: x - 1.0, 0.0, 1.0, 1e-9) == 1.0  # second guess is the root
    root = _root(lambda x: x * x - 2.0, 0.0, 3.0, 1e-6)  # the tolerance simulate uses
    assert root == pytest.approx(math.sqrt(2.0), abs=1e-5)
    assert _root(math.exp, 0.0, 1.0, 1e-9) is None  # no root


def test_scalar_results_are_plain_floats() -> None:
    r = run(cycles=2)
    for name in ("liquid_rate", "pump_displacement", "discharge_pressure", "min_valve_spacing"):
        assert type(getattr(r, name)) is float, name
