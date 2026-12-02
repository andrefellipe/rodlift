"""Pump chamber of the simulator: volume law of its fluid, valves, delivered rate.

While both valves are closed the chamber holds a fixed mass of the fluid admitted at the
intake, at the composition it has there: the free gas follows the gas law and none of it
dissolves, for lack of time (Takacs 2015, Sec. 6.4, Eq. 6.44). These tests check that
law against the fluid's own properties, that the chamber conserves mass, that the liquid
delivered is the liquid that comes in through the standing valve, and what is reported
when no fluid goes through the valves (a gas-locked pump).
"""

from __future__ import annotations

import math
import sys
import warnings
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from rodlift import units
from rodlift.exceptions import RodliftWarning, SimulationWarning
from rodlift.pvt import BlackOil
from rodlift.pvt.gas import z_factor
from rodlift.pvt.oil import oil_compressibility
from rodlift.rodpump import (
    Pump,
    RodPumpResult,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
    free_gas_fraction,
    pump_fluid,
    simulate,
    surface_liquid_rate,
)
from rodlift.rodpump.intake import WATER_COMPRESSIBILITY, _chamber_volume

simulator = sys.modules["rodlift.rodpump.simulate"]

IN = 0.0254
RODS = RodString(
    (RodSection(length=600.0, diameter=0.875 * IN), RodSection(length=900.0, diameter=0.75 * IN)),
    polished_rod_diameter=1.25 * IN,
)
ANCHORED = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True)
FREE = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=False)
PUMP = Pump(plunger_diameter=1.75 * IN, dead_space=0.5)
MOTION = SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0)
INTAKE, DISCHARGE, TEMPERATURE = 1.5e6, 11.0e6, 340.0

DEAD_OIL = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.4)
SOME_GAS = BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.4)  # 39 % free gas at the intake
GASSY = BlackOil(api=30.0, gas_sg=0.7, gor=50.0, water_cut=0.0)  # 77 %
FLUIDS = {"dead oil": DEAD_OIL, "some gas": SOME_GAS, "gassy": GASSY}


def run(**kw: Any) -> RodPumpResult:
    """A 1,500 m well with anchored tubing and a given discharge pressure."""
    args: dict[str, Any] = {
        "rods": RODS,
        "tubing": ANCHORED,
        "pump": PUMP,
        "motion": MOTION,
        "fluid": DEAD_OIL,
        "intake_pressure": INTAKE,
        "discharge_pressure": DISCHARGE,
        "wellhead_pressure": 1.0e6,
        "pump_temperature": TEMPERATURE,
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


@dataclass
class Trace:
    """Chamber state after every time step of a run, and the model that produced it."""

    model: Any = None
    spacing: list[float] = field(default_factory=list)  # valve spacing, m
    pressure: list[float] = field(default_factory=list)  # chamber pressure, Pa
    charge: list[float] = field(default_factory=list)  # chamber content after the step
    before: list[float] = field(default_factory=list)  # and before it

    def last_cycle(self, points: int) -> tuple[np.ndarray, ...]:
        return tuple(
            np.asarray(values[-points:])
            for values in (self.spacing, self.pressure, self.charge, self.before)
        )

    def relative_volume(self, pressure: np.ndarray) -> np.ndarray:
        """Volume of the chamber fluid relative to its volume at the discharge pressure."""
        return np.asarray(np.interp(pressure, self.model.tab_p, self.model.tab_w), dtype=float)


def traced(monkeypatch: pytest.MonkeyPatch, **kw: Any) -> tuple[RodPumpResult, Trace]:
    """:func:`run`, recording the chamber state of the simulator's model at every step."""
    trace = Trace()

    class Recording(simulator._RodModel):  # type: ignore[misc, name-defined]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            trace.model = self

        def step(self, p0: float, p1: float, p2: float) -> None:
            before = self.charge
            super().step(p0, p1, p2)
            trace.spacing.append(self.stv)
            trace.pressure.append(self.pb)
            trace.charge.append(self.charge)
            trace.before.append(before)

    monkeypatch.setattr(simulator, "_RodModel", Recording)
    return run(**kw), trace


# --------------------------------------------------------------------------- #
# Volume of the chamber fluid as a function of pressure
# --------------------------------------------------------------------------- #
def _law(fluid: BlackOil, points: int = 65) -> tuple[np.ndarray, np.ndarray]:
    pressure = np.geomspace(INTAKE, DISCHARGE, points)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        return pressure, _chamber_volume(fluid, pressure, TEMPERATURE, WATER_COMPRESSIBILITY)


@pytest.mark.parametrize("name", FLUIDS)
def test_volume_at_the_intake_is_that_of_the_fluid_admitted(name: str) -> None:
    fluid = FLUIDS[name]
    props = fluid.properties(INTAKE, TEMPERATURE)
    liquid = float(props.bo) * (1.0 - fluid.water_cut) + float(props.bw) * fluid.water_cut
    _, volume = _law(fluid)
    # Liquid over total volume at the intake = 1 - free-gas fraction of the public function.
    assert liquid / volume[0] == pytest.approx(
        1.0 - free_gas_fraction(fluid, INTAKE, TEMPERATURE), rel=1e-9
    )
    assert np.all(np.diff(volume) < 0.0)  # a fixed mass: smaller at every higher pressure


def _liquids(fluid: BlackOil, pressure: np.ndarray) -> np.ndarray:
    """Oil and water of the law, from the public correlations (Vazquez-Beggs: c_o = A/p)."""
    props = fluid.properties(INTAKE, TEMPERATURE)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        co = float(
            oil_compressibility(
                INTAKE, TEMPERATURE, fluid.api, fluid.gas_sg if fluid.gor > 0 else 0.0,
                float(props.rs),
            )
        )  # fmt: skip
    exponent = co * INTAKE  # c_o p is the same at every pressure
    oil = float(props.bo) * (INTAKE / pressure) ** exponent
    water = float(props.bw) * np.exp(-WATER_COMPRESSIBILITY * (pressure - INTAKE))
    return np.asarray((1.0 - fluid.water_cut) * oil + fluid.water_cut * water)


def test_liquid_follows_its_compressibility() -> None:
    pressure, volume = _law(DEAD_OIL)
    np.testing.assert_allclose(volume, _liquids(DEAD_OIL, pressure), rtol=1e-12)
    # Compressed by 2 % from 1.5 to 11 MPa: the oil by the Vazquez-Beggs compressibility
    # of a gas-free oil, the water by the default 4.9e-10 1/Pa.
    assert volume[0] / volume[-1] == pytest.approx(1.0204, abs=2e-4)


@pytest.mark.parametrize("name", ["some gas", "gassy"])
def test_free_gas_follows_the_gas_law_and_does_not_dissolve(name: str) -> None:
    """Takacs (2015), Eq. 6.44: ``p_b = PIP (V_1/V_2) (Z_2/Z_1)`` for the gas admitted."""
    fluid = FLUIDS[name]
    pressure, volume = _law(fluid)
    gas = volume - _liquids(fluid, pressure)
    props = fluid.properties(INTAKE, TEMPERATURE)
    z = np.asarray(z_factor(pressure, TEMPERATURE, float(props.free_gas_sg)))
    assert gas[0] > 0.3 * volume[0]
    np.testing.assert_allclose(gas * pressure / z, gas[0] * INTAKE / z[0], rtol=1e-10)
    # The same standard volume of gas at every pressure: none of it goes into solution,
    # although at the discharge pressure the oil could dissolve all of it.
    at_discharge = fluid.properties(DISCHARGE, TEMPERATURE)
    assert float(at_discharge.rs) > float(props.rs)
    equilibrium = (
        float(at_discharge.bo) * (1.0 - fluid.water_cut)
        + float(at_discharge.bw) * fluid.water_cut
        + max((fluid.gor - float(at_discharge.rs)) * (1.0 - fluid.water_cut), 0.0)
        * float(at_discharge.bg)
    )
    assert volume[-1] > equilibrium


def test_expansion_of_a_gassy_oil_between_discharge_and_intake_pressure() -> None:
    """The numbers of the change: 50 m³/m³ of gas, from 12 MPa down to 1.5 MPa at 340 K.

    The fluid at its intake composition expands 3.21 times. The law of 0.3 (the free-gas
    fraction of the equilibrium at each pressure, in a compressibility without the
    volume of the gas that it took as dissolved) gave 2.39; full equilibrium would give
    3.89.
    """
    pressure = np.geomspace(INTAKE, 12.0e6, 257)
    volume = _chamber_volume(GASSY, pressure, TEMPERATURE, WATER_COMPRESSIBILITY)
    assert volume[0] / volume[-1] == pytest.approx(3.208, abs=2e-3)


@given(
    api=st.floats(15.0, 45.0),
    gor=st.one_of(st.just(0.0), st.floats(1.0, 300.0)),
    water_cut=st.floats(0.0, 0.95),
    intake=st.floats(3.0e5, 6.0e6),
    ratio=st.floats(1.05, 30.0),
    temperature=st.floats(300.0, 400.0),
    separation=st.floats(0.0, 0.9),
)
def test_volume_law_properties(
    api: float,
    gor: float,
    water_cut: float,
    intake: float,
    ratio: float,
    temperature: float,
    separation: float,
) -> None:
    fluid = BlackOil(api=api, gas_sg=0.7, gor=gor, water_cut=water_cut)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        admitted = pump_fluid(fluid, intake, temperature, gas_separation_efficiency=separation)
        pressure = intake * ratio ** (np.arange(65) / 64.0)
        volume = _chamber_volume(admitted, pressure, temperature, WATER_COMPRESSIBILITY)
        alpha = free_gas_fraction(fluid, intake, temperature, gas_separation_efficiency=separation)
        props = admitted.properties(intake, temperature)
    assert np.all(np.isfinite(volume))
    assert np.all(volume > 0.0)
    assert np.all(np.diff(volume) <= 0.0)
    # At the intake: the fluid admitted after separation, whose free-gas fraction the
    # public function gives (the gravity of the free gas shifts by about 1 % with the
    # gas vented, see pump_fluid).
    liquid = float(props.bo) * (1.0 - water_cut) + float(props.bw) * water_cut
    assert 1.0 - liquid / volume[0] == pytest.approx(alpha, abs=0.02)
    # Never more compressible than its gas taken as ideal with all the liquid gone:
    # the volume falls at most in proportion to 1/p times the change of the z-factor.
    assert volume[-1] / volume[0] > 0.3 / ratio


@pytest.mark.parametrize("name", ["some gas", "gassy"])
def test_table_of_the_model_is_within_two_parts_in_100_000(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """256 intervals of equal pressure ratio, linear in the pressure inside each."""
    _, trace = traced(monkeypatch, fluid=FLUIDS[name], cycles=1, points_per_cycle=200)
    model = trace.model
    assert len(model.tab_p) == simulator._CHAMBER_INTERVALS + 1 == 257
    assert model.tab_p[0] == INTAKE
    assert model.tab_p[-1] == DISCHARGE
    assert model.tab_w[-1] == 1.0
    middles = np.sqrt(np.asarray(model.tab_p[:-1]) * np.asarray(model.tab_p[1:]))
    pressure = np.sort(np.concatenate((model.tab_p, middles)))
    exact = _chamber_volume(FLUIDS[name], pressure, TEMPERATURE, WATER_COMPRESSIBILITY)
    table = trace.relative_volume(pressure) / model.liquid
    np.testing.assert_allclose(table, exact, rtol=2e-5)
    assert float(np.max(np.abs(table / exact - 1.0))) > 1e-6  # the bound is not idle


# --------------------------------------------------------------------------- #
# Mass in the chamber, valves
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("tubing", [ANCHORED, FREE], ids=["anchored", "free"])
@pytest.mark.parametrize("name", FLUIDS)
def test_mass_in_the_chamber_is_constant_while_both_valves_are_closed(
    name: str, tubing: Tubing, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, trace = traced(monkeypatch, fluid=FLUIDS[name], tubing=tubing)
    assert result.status == "ok"
    spacing, pressure, charge, before = trace.last_cycle(400)
    closed = (pressure > INTAKE) & (pressure < DISCHARGE)
    filling = pressure == INTAKE
    emptying = pressure == DISCHARGE
    assert closed.sum() > 5
    assert filling.sum() > 30
    assert emptying.sum() > 30
    # Both valves closed: not a bit of the content changes, and it fills the chamber at
    # the pressure of the volume law.
    assert np.array_equal(charge[closed], before[closed])
    np.testing.assert_allclose(
        spacing[closed], charge[closed] * trace.relative_volume(pressure[closed]), rtol=1e-12
    )
    # Check valves: fluid only comes in at the intake pressure and only leaves at the
    # discharge pressure.
    assert np.all(charge[filling] >= before[filling])
    assert np.all(charge[emptying] <= before[emptying])
    # The model's count per cycle is the sum of those changes.
    assert trace.model.admitted == pytest.approx(float(np.sum((charge - before)[filling])))
    assert trace.model.discharged == pytest.approx(float(np.sum((before - charge)[emptying])))


@pytest.mark.parametrize("tubing", [ANCHORED, FREE], ids=["anchored", "free"])
@pytest.mark.parametrize("name", FLUIDS)
def test_rate_is_the_liquid_that_comes_in_through_the_standing_valve(
    name: str, tubing: Tubing, monkeypatch: pytest.MonkeyPatch
) -> None:
    fluid = FLUIDS[name]
    result, trace = traced(monkeypatch, fluid=fluid, tubing=tubing, cycles=40)
    model = trace.model
    spacing, _, _, _ = trace.last_cycle(400)
    # Periodic cycle: what comes in through one valve leaves through the other.
    assert model.admitted == pytest.approx(model.discharged, rel=1e-9)
    # The chamber is fullest at the top of the stroke, at the intake pressure, and
    # emptiest at the bottom, at the discharge pressure. The fluid left there expands to
    # the intake pressure before the standing valve opens: the rest of the stroke takes
    # in fluid.
    expansion = model.tab_w[0]
    assert result.pump_stroke == pytest.approx(float(np.ptp(spacing)), rel=1e-12)
    assert result.effective_pump_stroke == pytest.approx(
        float(np.max(spacing) - np.min(spacing) * expansion), rel=1e-9
    )
    # That volume, at the intake, holds the liquid delivered.
    taken_in = result.effective_pump_stroke * PUMP.area / MOTION.period
    assert result.liquid_rate == pytest.approx(
        surface_liquid_rate(fluid, INTAKE, TEMPERATURE, taken_in), rel=1e-12
    )
    assert result.pump_displacement == pytest.approx(
        result.pump_stroke * PUMP.area / MOTION.period, rel=1e-12
    )


def test_free_gas_shortens_the_effective_stroke() -> None:
    """Gross stroke about the same; effective stroke 99.7, 91 and 62 % of it."""
    results = {name: run(fluid=fluid) for name, fluid in FLUIDS.items()}
    fractions = {name: r.effective_pump_stroke / r.pump_stroke for name, r in results.items()}
    assert all(r.status == "ok" for r in results.values())
    assert fractions["dead oil"] == pytest.approx(0.9965, abs=1e-3)
    assert fractions["some gas"] == pytest.approx(0.910, abs=5e-3)
    assert fractions["gassy"] == pytest.approx(0.618, abs=5e-3)
    strokes = [r.pump_stroke for r in results.values()]
    assert max(strokes) - min(strokes) < 0.04 * max(strokes)
    # The rate of 0.3 was the liquid of the gross displacement: too high by the same
    # ratio, 10 % and 62 % for the two gassy fluids.
    for name, r in results.items():
        gross = surface_liquid_rate(FLUIDS[name], INTAKE, TEMPERATURE, r.pump_displacement)
        assert r.liquid_rate == pytest.approx(gross * fractions[name], rel=1e-9)
    assert results["gassy"].liquid_rate < results["some gas"].liquid_rate
    assert results["some gas"].liquid_rate < results["dead oil"].liquid_rate


@settings(max_examples=40, deadline=None)
@given(
    gor=st.one_of(st.just(0.0), st.floats(5.0, 200.0)),
    water_cut=st.floats(0.0, 0.9),
    intake=st.floats(4.0e5, 6.0e6),
    discharge=st.floats(7.0e6, 2.0e7),
    dead_space=st.floats(0.1, 3.0),
    separation=st.floats(0.0, 0.9),
    anchored=st.booleans(),
)
def test_strokes_rate_and_status_agree_for_any_fluid_and_pump(
    gor: float,
    water_cut: float,
    intake: float,
    discharge: float,
    dead_space: float,
    separation: float,
    anchored: bool,
) -> None:
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=gor, water_cut=water_cut)
    pump = Pump(
        plunger_diameter=1.75 * IN, dead_space=dead_space, gas_separation_efficiency=separation
    )
    result = run(
        fluid=fluid, pump=pump, tubing=ANCHORED if anchored else FREE,
        intake_pressure=intake, discharge_pressure=discharge, points_per_cycle=200, cycles=4,
    )  # fmt: skip
    assume(result.status != "pump_tagging")
    assert result.status in ("ok", "not_pumping")
    # The pump takes in fluid over part of its stroke, or over none of it.
    assert 0.0 <= result.effective_pump_stroke <= result.pump_stroke * (1.0 + 1e-12)
    assert (result.effective_pump_stroke > 0.0) == (result.status == "ok")
    assert (result.liquid_rate > 0.0) == (result.status == "ok")
    # The liquid delivered is the stock-tank liquid of that volume of the fluid admitted
    # after separation, at the intake.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        admitted = pump_fluid(fluid, intake, TEMPERATURE, gas_separation_efficiency=separation)
        at_intake = _chamber_volume(
            admitted, np.array([intake]), TEMPERATURE, WATER_COMPRESSIBILITY
        )[0]
    taken_in = result.effective_pump_stroke * pump.area / MOTION.period
    assert result.liquid_rate == pytest.approx(taken_in / at_intake, rel=1e-9, abs=1e-18)
    assert result.pump_displacement == pytest.approx(
        result.pump_stroke * pump.area / MOTION.period, rel=1e-12
    )
    # The chamber pressure stays between the intake and the discharge pressure.
    assert float(np.ptp(result.pump_load)) <= (discharge - intake) * pump.area * (1.0 + 1e-9)
    assert np.all(np.isfinite(result.surface_load))


# --------------------------------------------------------------------------- #
# A pump that does not pump
# --------------------------------------------------------------------------- #
def _warnings_of(**kw: Any) -> tuple[RodPumpResult, list[str]]:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        args: dict[str, Any] = {
            "intake_pressure": INTAKE, "discharge_pressure": DISCHARGE,
            "wellhead_pressure": 1.0e6, "pump_temperature": TEMPERATURE,
            "surface_temperature": 300.0, "damping_viscosity": 0.01, "points_per_cycle": 400,
            **kw,
        }  # fmt: skip
        result = simulate(
            args.pop("rods", RODS), args.pop("tubing", ANCHORED), args.pop("pump", PUMP),
            args.pop("motion", MOTION), args.pop("fluid", DEAD_OIL), **args,
        )  # fmt: skip
    return result, [str(w.message) for w in caught if issubclass(w.category, SimulationWarning)]


def test_gas_locked_pump_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    """A dead space of 1.5 m under a 2.2 m stroke cannot compress this fluid enough.

    The chamber is 2.5 times larger at the top of the stroke than at the bottom, and
    the fluid (77 % free gas at the intake) takes 3.1 times the volume at the intake
    pressure that it takes at the discharge pressure: neither valve can open (Takacs
    2015, Sec. 3.2.6.3.1, where the same comparison is made for gas alone, Eq. 3.2).
    """
    locked = Pump(plunger_diameter=1.75 * IN, dead_space=1.5)
    result, trace = traced(monkeypatch, fluid=GASSY, pump=locked)
    spacing, pressure, charge, before = trace.last_cycle(400)
    assert result.status == "not_pumping"
    assert result.liquid_rate == 0.0
    assert result.effective_pump_stroke == 0.0
    # The plunger still sweeps its stroke, and the cards are complete.
    assert result.pump_stroke > 2.0
    assert result.pump_displacement == pytest.approx(
        result.pump_stroke * locked.area / MOTION.period
    )
    assert np.all(np.isfinite(result.surface_load))
    # The chamber fluid is compressed and expanded between two pressures that open
    # neither valve; nothing comes in, nothing leaves.
    assert INTAKE < np.min(pressure) < np.max(pressure) < DISCHARGE
    assert np.array_equal(charge, before)
    ratio = float(np.max(spacing) / np.min(spacing))
    assert ratio == pytest.approx(2.5, abs=0.1)
    assert ratio < trace.model.tab_w[0] == pytest.approx(3.12, abs=0.02)
    # With the dead space of the other tests the pump works.
    assert run(fluid=GASSY).status == "ok"


def test_gas_lock_warning_names_it() -> None:
    result, messages = _warnings_of(
        fluid=GASSY, pump=Pump(plunger_diameter=1.75 * IN, dead_space=1.5)
    )
    assert result.status == "not_pumping"
    assert len(messages) == 1
    assert "does not pump" in messages[0]
    assert "gas lock" in messages[0]
    assert "76.6 % free gas" in messages[0]


def test_stroke_taken_up_by_the_tubing_stretch_does_not_pump_either() -> None:
    """No gas: a 2.75 in plunger on unanchored tubing, 1 m of stroke, 2,500 m deep.

    The rods and the tubing stretch more than the polished rod travels; what is left
    for the plunger is less than the tubing recovers when the rods take the fluid load.
    """
    deep = RodString(
        (
            RodSection(length=1200.0, diameter=0.875 * IN),
            RodSection(length=1300.0, diameter=0.75 * IN),
        ),
        polished_rod_diameter=1.25 * IN,
    )
    result, messages = _warnings_of(
        rods=deep,
        tubing=Tubing(inner_diameter=2.992 * IN, outer_diameter=3.5 * IN, anchored=False),
        pump=Pump(plunger_diameter=2.75 * IN, dead_space=0.5),
        motion=SurfaceMotion(stroke_length=1.0, strokes_per_minute=6.0),
        discharge_pressure=2.2e7,
    )
    assert result.status == "not_pumping"
    assert result.liquid_rate == 0.0
    assert any("does not pump" in m and "stretch of the tubing" in m for m in messages)
    assert not any("gas lock" in m for m in messages)


def test_pump_that_works_emits_no_such_warning() -> None:
    result, messages = _warnings_of(fluid=SOME_GAS)
    assert result.status == "ok"
    assert messages == []


def test_intake_above_discharge_pressure_delivers_the_gross_displacement() -> None:
    """Both valves stay open: the pump takes in fluid over its whole stroke."""
    result = run(intake_pressure=1.2e7)
    assert result.status == "ok"
    assert result.effective_pump_stroke == pytest.approx(result.pump_stroke, rel=1e-9)
    assert result.liquid_rate == pytest.approx(
        surface_liquid_rate(DEAD_OIL, 1.2e7, TEMPERATURE, result.pump_displacement), rel=1e-9
    )


# --------------------------------------------------------------------------- #
# A chamber of incompressible liquid; the state of rest
# --------------------------------------------------------------------------- #
COLD_HEAVY_OIL = BlackOil(api=15.0, gas_sg=0.7, gor=0.0, water_cut=0.0)


def test_chamber_of_incompressible_liquid() -> None:
    """Cold heavy oil: the fitted compressibility is negative and taken as zero.

    With anchored tubing nothing gives in the chamber: the plunger stands still while
    the load passes between the tubing and the rods, and the pump card has vertical
    sides. (rodlift 0.3 divided by the chamber's zero compliance here.)
    """
    with pytest.warns(RodliftWarning, match="oil compressibility is negative"):
        _law_at = _chamber_volume(
            COLD_HEAVY_OIL, np.array([INTAKE, DISCHARGE]), 290.0, WATER_COMPRESSIBILITY
        )
    assert _law_at[0] == _law_at[1] == 1.0
    result = run(fluid=COLD_HEAVY_OIL, pump_temperature=290.0)
    assert result.status == "ok"
    assert result.effective_pump_stroke == pytest.approx(result.pump_stroke, rel=1e-12)
    fluid_load = (DISCHARGE - INTAKE) * PUMP.area
    load = result.pump_load - np.min(result.pump_load)
    between = (load > 0.01 * fluid_load) & (load < 0.99 * fluid_load)
    assert between.sum() > 10
    travel = np.abs(np.diff(result.pump_position))
    assert np.max(travel[between[:-1] & between[1:]]) < 1e-12
    assert np.ptp(result.pump_position) == pytest.approx(result.pump_stroke)


def _model(tubing: Tubing, fluid: BlackOil = DEAD_OIL) -> Any:
    return simulator._RodModel(
        RODS, tubing, PUMP, fluid,
        dt=0.01, cells=20, pd=DISCHARGE, psuc=INTAKE, wellhead_pressure=1.0e6,
        pump_temperature=TEMPERATURE, damping_viscosity=0.01, damping_factor=0.05,
        water_compressibility=WATER_COMPRESSIBILITY,
    )  # fmt: skip


@pytest.mark.parametrize("tubing", [ANCHORED, FREE], ids=["anchored", "free"])
@pytest.mark.parametrize("name", FLUIDS)
def test_string_at_rest_stays_exactly_at_rest(name: str, tubing: Tubing) -> None:
    """No rounding in the state of rest: the travelling valve is open, nothing moves.

    The damping coefficients depend on the direction of the plunger; a velocity of
    rounding size, of either sign, once chose them.
    """
    model = _model(tubing, FLUIDS[name])
    up = model.motion
    for _ in range(50):
        model.step(0.0, 0.0, 0.0)
    assert model.vp == 0.0
    assert not model.v.any()
    assert not model.f.any()
    assert model.pb == DISCHARGE
    assert model.charge == model.stv == PUMP.dead_space
    assert model.admitted == model.discharged == 0.0
    assert model.motion is up


def test_plunger_at_rest_keeps_the_direction_in_which_it_last_moved() -> None:
    model = _model(ANCHORED)
    up, down = model._up, model._down
    for velocity, expected in (
        (0.3, up), (1e-12, up), (-1e-12, up), (-0.3, down), (-1e-12, down), (1e-12, down),
        (0.0, down), (2e-9, up),
    ):  # fmt: skip
        model.vp = velocity
        model.step(0.0, 0.0, 0.0)
        assert model.motion is expected, velocity


@pytest.mark.parametrize("name", FLUIDS)
def test_cards_change_no_more_than_the_discharge_pressure_does(name: str) -> None:
    """One part in a billion more discharge pressure: a few parts in a billion in the cards.

    Before the state of rest was exact, such a change could move the loads by one part
    in ten thousand.
    """
    base = run(fluid=FLUIDS[name], points_per_cycle=200, cycles=3)
    shifted = run(
        fluid=FLUIDS[name], points_per_cycle=200, cycles=3,
        discharge_pressure=DISCHARGE * (1.0 + 1e-9),
    )  # fmt: skip
    scale = float(np.max(np.abs(base.surface_load)))
    assert float(np.max(np.abs(shifted.surface_load - base.surface_load))) < 1e-7 * scale
    assert float(np.max(np.abs(shifted.pump_position - base.pump_position))) < 1e-7


# --------------------------------------------------------------------------- #
# Pressure of the closed chamber
# --------------------------------------------------------------------------- #
@given(
    at=st.floats(0.0, 1.0),
    scale=st.floats(1e3, 1e9),
    pull=st.floats(1e-6, 1e-2),
    flat=st.booleans(),
)
def test_closed_chamber_pressure_solves_its_equation(
    at: float, scale: float, pull: float, flat: bool
) -> None:
    """``scale w(p) + pull (pd - p) = target`` on the table, also where the table is flat."""
    model = _MODELS["flat" if flat else "gassy"]
    tab_p, tab_w = np.asarray(model.tab_p), np.asarray(model.tab_w)
    pressure = INTAKE + at * (DISCHARGE - INTAKE)
    volume = float(np.interp(pressure, tab_p, tab_w))
    target = scale * volume + pull * (DISCHARGE - pressure)
    found, expansion = model._closed_valves(scale, pull, target)
    assert INTAKE <= found <= DISCHARGE
    assert expansion == pytest.approx(float(np.interp(found, tab_p, tab_w)), rel=1e-12)
    residual = scale * expansion + pull * (DISCHARGE - found) - target
    assert abs(residual) <= 1e-9 * (scale * volume + pull * DISCHARGE)


def _flat_model() -> Any:
    model = _model(ANCHORED)
    model.tab_w = [1.0] * len(model.tab_p)  # a liquid that does not give at all
    return model


_MODELS = {"gassy": _model(ANCHORED, GASSY), "flat": _flat_model()}


# --------------------------------------------------------------------------- #
# Gauge pressure on the lower end of the rods
# --------------------------------------------------------------------------- #
def test_load_on_the_bottom_rod_with_the_travelling_valve_open_is_the_gauge_pressure() -> None:
    """A load cell reads zero in air: atmospheric pressure acts all around the string."""
    result = run()
    area = RODS.sections[-1].area
    assert float(np.min(result.pump_load)) == pytest.approx(
        -(DISCHARGE - units.P_STANDARD) * area, rel=1e-12
    )
    # 29 N more than with the absolute pressure, for 3/4 in rods.
    assert units.P_STANDARD * area == pytest.approx(28.9, abs=0.1)
    assert math.isclose(float(np.ptp(result.pump_load)), (DISCHARGE - INTAKE) * PUMP.area)
