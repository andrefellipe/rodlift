"""Pump chamber of the simulator: volume law of its fluid, valves, delivered rate, spacing.

While both valves are closed the chamber holds a fixed mass of the fluid admitted at the
intake, at the composition it has there: the free gas follows the gas law and none of it
dissolves, for lack of time (Takacs 2015, Sec. 6.4, Eq. 6.44). These tests check that
law against the fluid's own properties, that the chamber conserves mass, that the liquid
delivered is the liquid that comes in through the standing valve, and what is reported
when no fluid goes through the valves (a gas-locked pump).

The last part is about the distance between the valves: the plunger travels below its
position at rest (overtravel), and a plunger that reaches the standing valve in the
periodic cycle is a tagging pump, whatever the first cycles of the run did. Such a run
goes on as that of the same pump with the valves further apart by the distance passed.
"""

from __future__ import annotations

import cmath
import itertools
import math
import re
import sys
import warnings
from dataclasses import dataclass, field, replace
from typing import Any, cast

import numpy as np
import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st

from rodlift import units
from rodlift.exceptions import (
    ConvergenceWarning,
    CorrelationDomainError,
    CorrelationRangeWarning,
    RodliftError,
    RodliftWarning,
    SimulationWarning,
    StatusError,
    UnitsWarning,
)
from rodlift.pvt import BlackOil, Correlations, PVTTable
from rodlift.pvt.gas import gas_fvf, z_factor
from rodlift.pvt.oil import _VB_LOWEST_PRESSURE as VB_LOWEST_PRESSURE
from rodlift.pvt.oil import (
    OilCompressibilityMethod,
    dead_oil_compressibility,
    oil_compressibility,
)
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
from rodlift.rodpump.intake import WATER_COMPRESSIBILITY, _chamber_fluid, _chamber_volume

simulator = sys.modules["rodlift.rodpump.simulate"]
MODEL = simulator._RodModel  # the simulator's own model, before any test replaces it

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
    rest: float = math.nan  # valve spacing with the string at rest, before the first step, m
    spacing: list[float] = field(default_factory=list)  # valve spacing, m
    pressure: list[float] = field(default_factory=list)  # chamber pressure, Pa
    charge: list[float] = field(default_factory=list)  # chamber content after the step
    before: list[float] = field(default_factory=list)  # and before it
    bottom: list[float] = field(default_factory=list)  # chamber bottom above the standing valve, m
    valve: list[bool] = field(default_factory=list)  # travelling valve open

    def last_cycle(self, points: int) -> tuple[np.ndarray, ...]:
        return tuple(
            np.asarray(values[-points:])
            for values in (self.spacing, self.pressure, self.charge, self.before)
        )

    def relative_volume(self, pressure: np.ndarray) -> np.ndarray:
        """Volume of the chamber fluid relative to its volume at the discharge pressure."""
        return np.asarray(np.interp(pressure, self.model.tab_p, self.model.tab_w), dtype=float)

    def rises(self, points: int) -> float:
        """All the rises of the plunger in the last cycle, added, m (its falls left out)."""
        return math.fsum(self.each_rise(points))

    def each_rise(self, points: int) -> list[float]:
        """Each rise of the plunger in the last cycle, from where it turns up to where it
        turns down, m."""
        start = self.spacing[-points - 1] if len(self.spacing) > points else self.rest
        travel = np.diff(np.asarray([start, *self.spacing[-points:]]))
        up = travel > 0.0
        # A rise is a run of steps up; it ends at the first step that is not.
        first = np.flatnonzero(up & ~np.concatenate([[False], up[:-1]]))
        last = np.flatnonzero(up & ~np.concatenate([up[1:], [False]]))
        return [float(np.sum(travel[i : j + 1])) for i, j in zip(first, last, strict=True)]


def recording(monkeypatch: pytest.MonkeyPatch) -> Trace:
    """Make the simulator record the chamber state of its model at every step."""
    trace = Trace()

    class Recording(MODEL):  # type: ignore[misc, valid-type]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            trace.model = self
            trace.rest = self.stv

        def step(self, p0: float, p1: float, p2: float) -> None:
            before = self.charge
            super().step(p0, p1, p2)
            trace.spacing.append(self.stv)
            trace.pressure.append(self.pb)
            trace.charge.append(self.charge)
            trace.before.append(before)
            trace.bottom.append(self.floor)
            trace.valve.append(self.valve_open)

    monkeypatch.setattr(simulator, "_RodModel", Recording)
    return trace


def traced(monkeypatch: pytest.MonkeyPatch, **kw: Any) -> tuple[RodPumpResult, Trace]:
    """:func:`run`, recording the chamber state of the simulator's model at every step."""
    trace = recording(monkeypatch)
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
    """Oil and water of the law, from the public correlations.

    A gas-free oil has the constant compressibility of a dead oil. The oil of the other
    two fluids is saturated at the intake, above the lowest pressure of Vazquez and
    Beggs' data, and has their ``c_o = A/p`` up to the pressure at which that has
    fallen to the compressibility of the gas-free oil, which it keeps from there on
    (#154).
    """
    props = fluid.properties(INTAKE, TEMPERATURE)
    dead = float(dead_oil_compressibility(TEMPERATURE, fluid.api))
    if fluid.gor > 0.0:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RodliftWarning)
            co = float(
                oil_compressibility(INTAKE, TEMPERATURE, fluid.api, fluid.gas_sg, float(props.rs))
            )
        a = co * INTAKE  # c_o p is constant
        meets = np.clip(a / dead, INTAKE, pressure)
        oil = float(props.bo) * (INTAKE / meets) ** a * np.exp(-dead * (pressure - meets))
    else:
        oil = float(props.bo) * np.exp(-dead * (pressure - INTAKE))
    water = float(props.bw) * np.exp(-WATER_COMPRESSIBILITY * (pressure - INTAKE))
    return np.asarray((1.0 - fluid.water_cut) * oil + fluid.water_cut * water)


def test_liquid_follows_its_compressibility() -> None:
    pressure, volume = _law(DEAD_OIL)
    np.testing.assert_allclose(volume, _liquids(DEAD_OIL, pressure), rtol=1e-12)
    # Compressed by 0.7 % from 1.5 to 11 MPa: the oil by the 9.0e-10 1/Pa of a dead oil
    # at 340 K, the water by the default 4.9e-10 1/Pa. (By 2 % until #124, with the
    # Vazquez-Beggs compressibility evaluated without gas: 1.0e-8 1/Pa at the intake.)
    assert volume[0] / volume[-1] == pytest.approx(1.0070, abs=1e-4)


@pytest.mark.parametrize("gor", [0.0, 2.0, 5.0])
@pytest.mark.parametrize("method", ["vazquez_beggs", "trube"])
def test_undersaturated_oil_is_compressed_as_the_fluid_model_compresses_it(
    method: OilCompressibilityMethod, gor: float
) -> None:
    """Above the bubble point the chamber holds the oil of :class:`BlackOil`: no free gas.

    The chamber compresses its oil with the integral of the fluid model, exact for
    Trube's chart too (until #124 the chamber took it by the trapezoidal rule in ln p, to
    2e-8), and so also an oil with little or no gas: its compressibility is joined to
    that of a dead oil (bubble points 1 atm, 0.6 and 1.3 MPa).
    """
    fluid = BlackOil(
        api=30.0, gas_sg=0.75, gor=gor, water_cut=0.0,
        correlations=Correlations(oil_compressibility=method),
    )  # fmt: skip
    assert float(fluid.bubble_point(TEMPERATURE)) < INTAKE
    pressure, volume = _law(fluid, points=513)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        bo = np.asarray(fluid.properties(pressure, TEMPERATURE).bo)
    np.testing.assert_allclose(volume / volume[0], bo / bo[0], rtol=1e-13)


# --------------------------------------------------------------------------- #
# A fluid model without a value in the chamber (issue #278)
# --------------------------------------------------------------------------- #
def _gassy_at(discharge_pressure: float, **kw: Any) -> RodPumpResult:
    """The gassy oil in the well of the tests, warnings left to the caller."""
    return simulate(
        RODS, ANCHORED, PUMP, MOTION, GASSY, intake_pressure=INTAKE,
        discharge_pressure=discharge_pressure, wellhead_pressure=1.0e6,
        pump_temperature=TEMPERATURE, surface_temperature=300.0, damping_viscosity=0.01, **kw,
    )  # fmt: skip


@pytest.mark.filterwarnings("ignore::rodlift.exceptions.CorrelationRangeWarning")
def test_a_chamber_where_the_fluid_model_has_no_value_is_an_error() -> None:
    """At 900 MPa the z-factor of the gassy oil does not converge: the run is refused.

    Before, it marched 100 cycles on NaN and returned cards of NaN with the status
    "ok". The table of the chamber has no value at its top, the discharge pressure.
    """
    with (
        pytest.warns(ConvergenceWarning, match="z-factor did not converge"),
        pytest.raises(
            CorrelationDomainError,
            match=(
                r"^the fluid model has no value in the pump chamber at 9e\+08 Pa, between "
                r"the intake pressure \(1\.5e\+06 Pa\) and the discharge pressure "
                r"\(9e\+08 Pa\): the volume of the fluid there is nan\. The warnings of "
                r"the fluid model say where it failed$"
            ),
        ),
    ):
        _gassy_at(9.0e8)


def _gassy_from(intake_pressure: float) -> RodPumpResult:
    """The same well at an intake pressure, without a discharge pressure."""
    return simulate(
        RODS, ANCHORED, PUMP, MOTION, GASSY, intake_pressure=intake_pressure,
        wellhead_pressure=1.0e6, pump_temperature=TEMPERATURE, surface_temperature=300.0,
        damping_viscosity=0.01, cycles=3,
    )  # fmt: skip


@pytest.mark.filterwarnings("ignore::rodlift.exceptions.CorrelationRangeWarning")
def test_an_intake_where_the_fluid_model_has_no_value_is_an_error() -> None:
    """The refusal was ``liquid_rate must be finite``, an argument of the traverse (#433)."""
    with (
        pytest.warns(ConvergenceWarning, match="z-factor did not converge"),
        pytest.raises(CorrelationDomainError) as error,
    ):
        _gassy_from(9.0e8)
    assert str(error.value) == (
        "the fluid model has no value at the pump intake (9e+08 Pa, 340 K): the fraction of "
        "free gas there, from which the discharge pressure is computed, is nan. The warnings "
        "of the fluid model say where it failed"
    )


@pytest.mark.filterwarnings("ignore::rodlift.exceptions.RodliftWarning")
def test_an_intake_where_the_fluid_model_has_a_value_runs() -> None:
    assert np.all(np.isfinite(_gassy_from(8.0e8).surface_load))


@pytest.mark.filterwarnings("ignore::rodlift.exceptions.RodliftWarning")
def test_a_chamber_where_the_fluid_model_has_values_runs() -> None:
    """At 800 MPa the z-factor converges: the pump runs, and does not pump."""
    result = _gassy_at(8.0e8, cycles=3)
    assert result.status == "not_pumping"
    assert np.all(np.isfinite(result.surface_load))
    assert result.liquid_rate == 0.0


@pytest.mark.parametrize("missing", [math.nan, math.inf, -math.inf])
def test_the_error_names_the_lowest_pressure_without_a_value(
    missing: float, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first pressure of the table, from the intake, at which the volume is not finite."""

    def fluid_with_gaps(*args: Any) -> tuple[np.ndarray, float]:
        volume, liquid_fraction = _chamber_fluid(*args)
        volume[[100, 180]] = missing
        return volume, liquid_fraction

    monkeypatch.setattr(simulator, "_chamber_fluid", fluid_with_gaps)
    pressure = INTAKE * (DISCHARGE / INTAKE) ** (100 / 256)
    at, value = re.escape(f"{pressure:.6g} Pa,"), re.escape(f"{missing!r}.")
    with pytest.raises(
        CorrelationDomainError, match=rf"no value in the pump chamber at {at} .* there is {value}"
    ):
        simulator._chamber_table(DEAD_OIL, INTAKE, DISCHARGE, TEMPERATURE, WATER_COMPRESSIBILITY)


def test_cards_that_are_not_finite_are_never_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    """The guard where the status is set: a table of NaN past the check gives an error.

    No checked input is known to give cards that are not finite; this one is made by
    removing the check of the table, the way the defect of issue #278 got through.
    """
    table = simulator._chamber_table

    def table_of_nan(*args: Any) -> tuple[np.ndarray, np.ndarray, float]:
        pressure, volume, liquid_fraction = table(*args)
        return pressure, np.full_like(volume, math.nan), liquid_fraction

    monkeypatch.setattr(simulator, "_chamber_table", table_of_nan)
    with pytest.raises(RodliftError, match="cards that are not finite") as caught:
        run(cycles=2)
    assert caught.type is RodliftError  # not one of its subclasses


# A 32 °API oil with 40 m³/m³ of gas and a bubble point of 6 MPa, with rows measured up
# to 20 MPa: above the bubble point its volume factor falls by 1.0e-9 of its
# bubble-point value per pascal.
TABLED = BlackOil(
    api=32.0, gas_sg=0.75, gor=40.0, water_cut=0.0,
    pvt_table=PVTTable(
        pressure=(1.0e6, 3.0e6, 6.0e6, 10.0e6, 15.0e6, 20.0e6),
        rs=(6.0, 20.0, 40.0, 40.0, 40.0, 40.0),
        bo=(1.05, 1.095, 1.15, 1.15 * 0.996, 1.15 * 0.991, 1.15 * 0.986),
        bubble_point=6.0e6,
    ),
)  # fmt: skip


def test_oil_taken_in_above_the_bubble_point_of_a_table_follows_its_rows() -> None:
    """#150: an intake of 8 MPa, between the bubble point and the last row of the table.

    The chamber compressed this oil with Vazquez and Beggs' compressibility, by 1.26 %
    up to 16 MPa. The rows of the table, which the fluid model follows, give 0.80 %.
    """
    pressure = np.geomspace(8.0e6, 16.0e6, 65)
    volume = _chamber_volume(TABLED, pressure, TEMPERATURE, WATER_COMPRESSIBILITY)
    bo = np.asarray(TABLED.properties(pressure, TEMPERATURE).bo)
    np.testing.assert_array_equal(volume, bo)  # no water and no free gas: the oil alone
    assert volume[-1] / volume[0] == pytest.approx(0.990 / 0.998, rel=1e-12)
    assert 1.0 - volume[-1] / volume[0] == pytest.approx(0.0080, abs=5e-5)


@pytest.mark.parametrize(
    ("intake", "discharge"),
    [
        (6.0e6, 9.0e6),  # from the bubble point, short of the next row
        (8.0e6, 30.0e6),  # across two rows and beyond the last one
        (20.0e6, 30.0e6),  # from the last row
        (25.0e6, 40.0e6),  # beyond the table
    ],
)
def test_chamber_and_fluid_model_compress_the_oil_of_a_table_alike(
    intake: float, discharge: float
) -> None:
    """Taken in at or above its bubble point, it is the oil of the fluid model."""
    pressure = np.geomspace(intake, discharge, 129)
    pressure[0], pressure[-1] = intake, discharge
    volume = _chamber_volume(TABLED, pressure, TEMPERATURE, WATER_COMPRESSIBILITY)
    bo = np.asarray(TABLED.properties(pressure, TEMPERATURE).bo)
    np.testing.assert_allclose(volume / volume[0], bo / bo[0], rtol=1e-13)
    assert volume[0] == bo[0]


@pytest.mark.parametrize("sample", [300.0, 390.0])
def test_chamber_follows_a_table_to_the_temperature_of_the_pump(sample: float) -> None:
    """#532: the bubble point and the rows above it are moved from the temperature of the
    sample to that of the pump, and the last one is where the correlation begins."""
    assert TABLED.pvt_table is not None
    table = replace(TABLED.pvt_table, temperature=sample)
    fluid = replace(TABLED, pvt_table=table)
    bubble_point = float(fluid.bubble_point(TEMPERATURE))
    assert (bubble_point > table.bubble_point + 0.5e6) == (sample < TEMPERATURE)
    last = max(table.pressure) + bubble_point - table.bubble_point
    # From the bubble point, from just before the last row, and from beyond it.
    for intake in (bubble_point, last - 0.2e6, last + 1.0e6):
        pressure = np.linspace(intake, intake + 8.0e6, 65)
        volume = _chamber_volume(fluid, pressure, TEMPERATURE, WATER_COMPRESSIBILITY)
        bo = np.asarray(fluid.properties(pressure, TEMPERATURE).bo)
        np.testing.assert_allclose(volume, bo, rtol=1e-13)


def test_oil_taken_in_below_the_bubble_point_of_a_table_keeps_the_correlation() -> None:
    """At 1.5 MPa the oil holds 9.5 of its 40 m³/m³ of gas, and the rest is free.

    It is not the oil of the rows above 6 MPa, which holds all of the gas: the chamber
    compresses it as an oil saturated at the intake, with ``c_o = A/p``, as it does
    without a table.
    """
    pressure, volume = _law(TABLED)
    props = TABLED.properties(INTAKE, TEMPERATURE)
    assert float(props.rs) == pytest.approx(9.5)
    gas = volume - _liquids(TABLED, pressure)
    assert gas[0] == pytest.approx((40.0 - 9.5) * float(props.bg), rel=1e-12)
    z = np.asarray(z_factor(pressure, TEMPERATURE, float(props.free_gas_sg)))
    np.testing.assert_allclose(gas * pressure / z, gas[0] * INTAKE / z[0], rtol=1e-10)


def test_chamber_steps_at_the_bubble_point_of_a_table() -> None:
    """#670: an oil taken in just below it shrinks by the correlation, and from it on by the rows.

    From 6 to 18 MPa the correlation has 2.0 %, which is ``1 - 3**-A`` with the ``c_o = A/p`` of
    Vazquez and Beggs, and the rows have 1.2 %. *Scope and limitations* gives both. Without the
    table the same oil has one law on the two sides of its bubble point.
    """

    def kept(fluid: BlackOil, intake: float) -> float:
        """The volume of the oil at three times the intake pressure, over that at the intake."""
        pressure = np.array([intake, 3.0 * intake])
        volume = _chamber_volume(fluid, pressure, TEMPERATURE, WATER_COMPRESSIBILITY)
        return float(volume[1] / volume[0])

    bubble_point = 6.0e6
    a = bubble_point * float(oil_compressibility(bubble_point, TEMPERATURE, 32.0, 0.75, 40.0))
    just_below = bubble_point * (1.0 - 1e-6)
    assert 3.0**-a == pytest.approx(0.980, abs=5e-4)
    assert kept(TABLED, just_below) == pytest.approx(3.0**-a, abs=2e-6)
    assert kept(TABLED, bubble_point) == pytest.approx(0.988, rel=1e-12)
    plain = replace(TABLED, pvt_table=None)
    own = float(plain.bubble_point(TEMPERATURE))
    assert kept(plain, own * (1.0 - 1e-6)) == pytest.approx(kept(plain, own), abs=2e-6)


@pytest.mark.stored_output
def test_a_run_steps_at_the_bubble_point_of_a_table() -> None:
    """#670: by the numbers that *Scope and limitations* gives for four pumps."""
    rate, load = [], []
    for dead_space, discharge in itertools.product((0.5, 2.0), (12.0e6, 30.0e6)):
        below, above = (
            run(
                fluid=TABLED, pump=replace(PUMP, dead_space=dead_space), intake_pressure=intake,
                discharge_pressure=discharge, points_per_cycle=None,
            )
            for intake in (6.0e6 * (1.0 - 1e-6), 6.0e6)
        )  # fmt: skip
        rate.append(above.liquid_rate / below.liquid_rate - 1.0)
        load.append(above.peak_polished_rod_load / below.peak_polished_rod_load - 1.0)
    assert [min(rate), max(rate)] == pytest.approx([0.004, 0.011], abs=5e-4)
    assert [min(load), max(load)] == pytest.approx([0.005, 0.029], abs=5e-4)


def test_simulated_chamber_of_an_oil_with_a_table_follows_its_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The table of the simulator's chamber, from 8 to 16 MPa, is the fluid model's Bo."""
    _, trace = traced(
        monkeypatch, fluid=TABLED, intake_pressure=8.0e6, discharge_pressure=16.0e6,
        cycles=1, points_per_cycle=200,
    )  # fmt: skip
    model = trace.model
    pressure = np.asarray(model.tab_p)
    bo = np.asarray(TABLED.properties(pressure, TEMPERATURE).bo)
    np.testing.assert_allclose(np.asarray(model.tab_w) / model.liquid, bo, rtol=1e-13)
    assert bo[0] / bo[-1] == pytest.approx(0.998 / 0.990, rel=1e-12)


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
    """Gross stroke about the same; effective stroke 99.9, 91 and 62 % of it."""
    results = {name: run(fluid=fluid) for name, fluid in FLUIDS.items()}
    fractions = {name: r.effective_pump_stroke / r.pump_stroke for name, r in results.items()}
    assert all(r.status == "ok" for r in results.values())
    assert fractions["dead oil"] == pytest.approx(0.9988, abs=1e-3)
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
def test_strokes_rate_and_status_agree_for_any_fluid_and_pump_at_8_strokes_a_minute(
    gor: float,
    water_cut: float,
    intake: float,
    discharge: float,
    dead_space: float,
    separation: float,
    anchored: bool,
) -> None:
    """In the well of the tests, at 8 strokes/min, whatever the fluid and the pump.

    There the effective stroke is a part of the stroke. In a fast well the plunger can
    rise more than once in a cycle and take in more than its stroke
    (test_a_plunger_that_rises_twice_in_a_cycle_takes_in_more_than_its_stroke): the
    bound of any well is all the rises of the plunger, added
    (test_a_pump_takes_in_no_more_than_its_plunger_rises_in_any_well).
    """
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
    # In this well the pump takes in fluid over part of its stroke, or over none of it.
    assert 0.0 <= result.effective_pump_stroke <= result.pump_stroke * (1.0 + 1e-12)
    assert (result.effective_pump_stroke > 0.0) == (result.status == "ok")
    assert (result.liquid_rate > 0.0) == (result.status == "ok")
    _assert_rate_and_displacement(result, fluid, pump, MOTION, intake, TEMPERATURE)
    # The chamber pressure stays between the intake and the discharge pressure.
    assert float(np.ptp(result.pump_load)) <= (discharge - intake) * pump.area * (1.0 + 1e-9)
    assert np.all(np.isfinite(result.surface_load))


def _assert_rate_and_displacement(
    result: RodPumpResult,
    fluid: BlackOil,
    pump: Pump,
    motion: SurfaceMotion,
    intake: float,
    temperature: float,
) -> None:
    """The liquid delivered and the displacement are what the two strokes say.

    The liquid is the stock-tank liquid of the fluid taken in after separation, the
    effective stroke at the intake; the displacement is the volume that the stroke sweeps.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        admitted = pump_fluid(
            fluid, intake, temperature, gas_separation_efficiency=pump.gas_separation_efficiency
        )
        at_intake = _chamber_volume(
            admitted, np.array([intake]), temperature, WATER_COMPRESSIBILITY
        )[0]
    taken_in = result.effective_pump_stroke * pump.area / motion.period
    assert result.liquid_rate == pytest.approx(taken_in / at_intake, rel=1e-9, abs=1e-18)
    assert result.pump_displacement == pytest.approx(
        result.pump_stroke * pump.area / motion.period, rel=1e-12
    )


# Wells of two rod sections, 500 to 2,500 m deep, at up to 20 strokes/min: in about three
# runs of ten the plunger rises more than once in a cycle, by more than a millimetre (593
# of 2,000 drawn so), and in about one of a hundred it takes in more than its stroke.
@settings(max_examples=40, deadline=None)
@given(
    depth=st.floats(500.0, 2500.0),
    upper=st.floats(0.3, 0.7),
    stroke_length=st.floats(1.0, 5.0),
    strokes_per_minute=st.floats(5.0, 20.0),
    plunger=st.floats(1.25, 2.25),
    dead_space=st.floats(0.1, 1.5),
    gor=st.one_of(st.just(0.0), st.floats(5.0, 200.0)),
    water_cut=st.floats(0.0, 1.0),
    intake=st.floats(4.0e5, 1.5e7),
    lift=st.floats(5.0e5, 1.2e7),
    anchored=st.booleans(),
)
def test_a_pump_takes_in_no_more_than_its_plunger_rises_in_any_well(
    depth: float,
    upper: float,
    stroke_length: float,
    strokes_per_minute: float,
    plunger: float,
    dead_space: float,
    gor: float,
    water_cut: float,
    intake: float,
    lift: float,
    anchored: bool,
) -> None:
    """What a pump takes in is never more than all the rises of its plunger, added.

    Not its stroke: a plunger that rises more than once in a cycle takes in fluid on each
    rise (test_a_plunger_that_rises_twice_in_a_cycle_takes_in_more_than_its_stroke).
    """
    rods = RodString(
        (
            RodSection(length=upper * depth, diameter=0.875 * IN),
            RodSection(length=(1.0 - upper) * depth, diameter=0.75 * IN),
        ),
        polished_rod_diameter=1.25 * IN,
    )
    pump = Pump(plunger_diameter=plunger * IN, dead_space=dead_space)
    motion = SurfaceMotion(stroke_length=stroke_length, strokes_per_minute=strokes_per_minute)
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=gor, water_cut=water_cut)
    with pytest.MonkeyPatch.context() as patch:
        trace = recording(patch)
        result = run(
            rods=rods, tubing=ANCHORED if anchored else FREE, pump=pump, motion=motion,
            fluid=fluid, intake_pressure=intake, discharge_pressure=intake + lift,
            points_per_cycle=None, cycles=4,
        )  # fmt: skip
    assume(result.status != "pump_tagging")
    assert result.status in ("ok", "not_pumping")
    points = result.pump_position.size
    assert 0.0 <= result.effective_pump_stroke <= trace.rises(points) * (1.0 + 1e-12)
    assert (result.effective_pump_stroke > 0.0) == (result.status == "ok")
    _assert_rate_and_displacement(result, fluid, pump, motion, intake, TEMPERATURE)


# A well of the review of 0.7.0 (issue #277), one of 5 in 4,800 random wells whose plunger
# rises more than once in a cycle, with its values rounded: 1,781 m, 17 strokes/min, water.
FAST_WELL: dict[str, Any] = {
    "rods": RodString(
        (
            RodSection(length=1238.472, diameter=1.0 * IN),
            RodSection(length=37.438, diameter=0.875 * IN),
            RodSection(length=505.238, diameter=0.75 * IN),
        ),
        polished_rod_diameter=1.25 * IN,
    ),
    "tubing": Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN),
    "pump": Pump(plunger_diameter=1.4819 * IN, dead_space=0.3078),
    "motion": SurfaceMotion(stroke_length=2.2882, strokes_per_minute=17.001),
    "fluid": BlackOil(api=35.0, gas_sg=0.7, gor=0.0, water_cut=1.0),
    "intake_pressure": 14295700.0,
    "wellhead_pressure": 2353981.0,
    "pump_temperature": 301.7704,
    "surface_temperature": 295.5087,
    "damping_viscosity": 0.001544319,
    "discharge_pressure": 19875200.0,
}


@pytest.mark.parametrize(
    ("more", "points"),
    [({}, 706), ({"points_per_cycle": 2 * 706}, 2 * 706), ({"cycles": 60}, 706)],
    ids=["default", "twice the points", "60 cycles"],
)
def test_a_plunger_that_rises_twice_in_a_cycle_takes_in_more_than_its_stroke(
    more: dict[str, Any], points: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A volumetric efficiency of 103 %, in the cycle that repeats, with the status "ok".

    The plunger rises over its stroke less 7 mm, falls back and rises again by 87 mm in
    each stroke of the polished rod, and with ideal valves the pump takes in fluid on both
    rises: 1.030 times its stroke, and 1.030 times the liquid of its displacement, which
    is the volume that the stroke sweeps. The same at twice the points and after 60
    cycles, and with no warning, since the suite makes warnings errors.
    """
    trace = recording(monkeypatch)
    well = dict(FAST_WELL)
    result = simulate(
        well.pop("rods"), well.pop("tubing"), well.pop("pump"), well.pop("motion"),
        well.pop("fluid"), **well, **more,
    )  # fmt: skip
    assert result.status == "ok"
    assert result.pump_position.size == points
    rises = [rise for rise in trace.each_rise(points) if rise > 1e-3]  # and three below 0.2 mm
    assert rises == pytest.approx([2.4109, 0.0870], abs=5e-4)
    assert result.pump_stroke - rises[0] == pytest.approx(0.0072, abs=3e-4)
    efficiency = result.effective_pump_stroke / result.pump_stroke
    assert efficiency == pytest.approx(1.0301, abs=1e-4)
    assert result.effective_pump_stroke <= trace.rises(points) * (1.0 + 1e-12)
    _assert_rate_and_displacement(
        result, FAST_WELL["fluid"], FAST_WELL["pump"], FAST_WELL["motion"],
        FAST_WELL["intake_pressure"], FAST_WELL["pump_temperature"],
    )  # fmt: skip
    # The liquid rate over the liquid of the displacement is the same ratio.
    liquid_displaced = result.liquid_rate / efficiency
    assert surface_liquid_rate(
        FAST_WELL["fluid"], FAST_WELL["intake_pressure"], FAST_WELL["pump_temperature"],
        result.pump_displacement,
    ) == pytest.approx(liquid_displaced, rel=1e-9)  # fmt: skip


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


def travel_needed(
    result: RodPumpResult,
    fluid: BlackOil,
    pump: Pump,
    *,
    intake: float = INTAKE,
    discharge: float = DISCHARGE,
    fillage: float = 1.0,
) -> float:
    """The plunger travel that the fluid between the valves takes to go from the discharge
    pressure to the intake pressure, m.

    The fluid that fills the chamber at its shortest, at the discharge pressure, fills
    ``v(p_i) / v(p_d)`` times that length at the intake pressure, by the volume law of
    the chamber as the simulator tabulates it. In a cycle that repeats, the standing
    valve opens where the plunger has travelled the difference.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        admitted = pump_fluid(
            fluid, intake, TEMPERATURE, gas_separation_efficiency=pump.gas_separation_efficiency
        )
        _, volume, _ = simulator._chamber_table(
            admitted, intake, discharge, TEMPERATURE, WATER_COMPRESSIBILITY, fillage
        )
    return result.min_valve_spacing * (float(volume[0] / volume[-1]) - 1.0)


def gas_between_the_valves(
    result: RodPumpResult, fluid: BlackOil, intake: float, fillage: float, separation: float = 0.0
) -> str:
    """The gas that the warning of a pump that does not pump names: the free gas of the
    fluid after the separator, and for a pump that fills partly all the gas of what it
    takes in."""
    if fillage < 1.0:
        taken_in = 100.0 * (1.0 - result.liquid_fraction)
        return f"{taken_in:.3g} % gas by volume at the intake, at a fillage of {fillage:.3g}"
    free = free_gas_fraction(fluid, intake, TEMPERATURE, gas_separation_efficiency=separation)
    if free > 0.0:
        return f"{100.0 * free:.3g} % free gas by volume at the intake"
    return "no free gas"


def said_of_a_pump_that_does_not_pump(result: RodPumpResult, needed: float, gas: str) -> str:
    """The warning of a pump that takes in no fluid: the travel of its plunger, the travel
    that the fluid between its valves takes to reach the intake pressure, and what gas
    that fluid has. It names neither a cause nor a cure (#509). A plunger that travels
    more than its fluid takes is in a cycle that does not repeat, and the warning says so.
    """
    said = (
        "the pump does not pump: no fluid came in through its standing valve in the last "
        f"cycle. The plunger travels {result.pump_stroke:.3g} m in its barrel under a "
        f"polished-rod stroke of {result.stroke_length:.3g} m, and the fluid between the "
        f"valves ({gas}), {result.min_valve_spacing:.3g} m apart at their closest, takes "
        f"{needed:.3g} m of plunger travel to go from the discharge pressure to the intake "
        "pressure, where the standing valve opens"
    )
    if result.pump_stroke > needed:
        said += (
            ". The chamber held more fluid than that on the way up: the cycle is not one "
            "that repeats, and a run of more cycles says whether the pump pumps"
        )
    return said


def test_warning_of_a_gas_locked_pump_gives_the_two_travels() -> None:
    """The comparison of ``test_gas_locked_pump_is_reported``, as lengths: the plunger
    travels 2.24 m in its barrel, and the fluid left between the valves, 1.47 m apart at
    their closest, takes 3.12 m to expand from the discharge pressure to the intake
    pressure."""
    locked = Pump(plunger_diameter=1.75 * IN, dead_space=1.5)
    result, messages = _warnings_of(fluid=GASSY, pump=locked)
    assert result.status == "not_pumping"
    needed = travel_needed(result, GASSY, locked)
    assert messages == [
        said_of_a_pump_that_does_not_pump(result, needed, "76.6 % free gas by volume at the intake")
    ]
    assert result.pump_stroke == pytest.approx(2.239, abs=2e-3)
    assert result.min_valve_spacing == pytest.approx(1.468, abs=2e-3)
    assert needed == pytest.approx(3.116, abs=5e-3)
    assert result.stroke_length == 2.5 < needed
    # The two ratios of that test: 2.5 and 3.12.
    assert 1.0 + result.pump_stroke / result.min_valve_spacing == pytest.approx(2.525, abs=5e-3)
    assert 1.0 + needed / result.min_valve_spacing == pytest.approx(3.123, abs=2e-3)


def test_stroke_taken_up_by_the_stretch_does_not_pump_either() -> None:
    """No gas: a 2.75 in plunger on unanchored tubing, 1 m of stroke, 2,500 m deep.

    The rods and the tubing stretch more than the polished rod travels; what is left
    for the plunger is less than the tubing recovers when the rods take the fluid load.
    The warning says how little that is, 2 mm, and that the oil takes 7 mm.
    """
    deep = RodString(
        (
            RodSection(length=1200.0, diameter=0.875 * IN),
            RodSection(length=1300.0, diameter=0.75 * IN),
        ),
        polished_rod_diameter=1.25 * IN,
    )
    wide = Pump(plunger_diameter=2.75 * IN, dead_space=0.5)
    result, messages = _warnings_of(
        rods=deep,
        tubing=Tubing(inner_diameter=2.992 * IN, outer_diameter=3.5 * IN, anchored=False),
        pump=wide,
        motion=SurfaceMotion(stroke_length=1.0, strokes_per_minute=6.0),
        discharge_pressure=2.2e7,
    )
    assert result.status == "not_pumping"
    assert result.liquid_rate == 0.0
    needed = travel_needed(result, DEAD_OIL, wide, discharge=2.2e7)
    assert messages == [said_of_a_pump_that_does_not_pump(result, needed, "no free gas")]
    assert result.stroke_length == 1.0
    assert (result.pump_stroke, needed) == pytest.approx((2.22e-3, 7.43e-3), rel=0.01)


# The well of issue #509: a polished-rod stroke of 0.25 m, less than the rods alone
# stretch under the fluid load of this pump (the next test). The oil with gas is
# ``SOME_GAS``.
SHORT_STROKE = SurfaceMotion(stroke_length=0.25, strokes_per_minute=8.0)
ALL_WATER = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=1.0)
SOME_FREE_GAS = "39.3 % free gas by volume at the intake"
#: The rows of the issue, and two with the tubing anchored: the fluid, the pump, the
#: tubing, and then what the warning says: the gas of the fluid between the valves, the
#: travel of the plunger in its barrel and the travel that this fluid takes, m.
NOT_PUMPING = {
    "water": (ALL_WATER, {}, FREE, "no free gas", 1.39e-3, 2.32e-3),
    "oil with gas": (SOME_GAS, {}, FREE, SOME_FREE_GAS, 34.6e-3, 0.272),
    "its gas vented": (
        SOME_GAS, {"gas_separation_efficiency": 1.0}, FREE, "no free gas", 2.49e-3, 6.34e-3,
    ),
    "a hundredth of the dead space": (
        SOME_GAS, {"dead_space": 0.01}, FREE, SOME_FREE_GAS, 0.746e-3, 4.32e-3,
    ),
    "water, anchored": (ALL_WATER, {}, ANCHORED, "no free gas", 1.75e-3, 2.33e-3),
    "oil with gas, anchored": (SOME_GAS, {}, ANCHORED, SOME_FREE_GAS, 48.5e-3, 0.272),
}  # fmt: skip


def test_rods_of_that_well_stretch_by_more_than_its_stroke_under_the_fluid_load() -> None:
    """Hooke's law, with the fluid load of the pump on the rods at rest: 0.34 m, and
    0.43 m with what the free tubing recovers. The polished rod travels 0.25 m. At an
    intake pressure of 8 MPa the fluid load is 0.32 of that, and the two stretches are
    0.11 m and 0.13 m."""

    def stretch(intake: float) -> tuple[float, float]:
        load = (DISCHARGE - intake) * PUMP.area
        rods = sum(
            load * each.length / (RODS.elastic_modulus * each.area) for each in RODS.sections
        )
        return rods, rods + load * RODS.length / (FREE.elastic_modulus * FREE.steel_area)

    assert stretch(INTAKE) == pytest.approx((0.335, 0.427), abs=1e-3)
    assert stretch(8.0e6) == pytest.approx((0.106, 0.135), abs=1e-3)
    assert stretch(8.0e6)[1] < SHORT_STROKE.stroke_length < stretch(INTAKE)[0]


@pytest.mark.parametrize("name", NOT_PUMPING)
def test_warning_of_a_pump_that_does_not_pump_names_no_cause_and_no_cure(name: str) -> None:
    """A stroke shorter than the stretch of the rods under the fluid load: the pump takes
    in no fluid.

    With free gas in its fluid the warning named a gas lock, and four cures: a smaller
    dead space, a longer stroke, a higher intake pressure and a gas separator (#509). Of
    those, the separator and the dead space of a hundredth leave the pump as it is, and
    it does not pump water either. The warning now gives what tells the cases apart: the
    plunger travels a fifth of the polished-rod stroke or less, and never what the fluid
    between its valves takes.
    """
    fluid, changed, tubing, gas, travel, needed = NOT_PUMPING[name]
    pump = Pump(**{"plunger_diameter": 1.75 * IN, "dead_space": 0.5, **changed})
    result, messages = _warnings_of(fluid=fluid, pump=pump, tubing=tubing, motion=SHORT_STROKE)
    assert result.status == "not_pumping"
    has_to = travel_needed(result, fluid, pump)
    assert messages[0] == said_of_a_pump_that_does_not_pump(result, has_to, gas)
    for word in ("gas lock", "separator", "dead space", "let the pump work", "repeats"):
        assert word not in messages[0]
    assert result.pump_stroke == pytest.approx(travel, rel=0.01)
    assert has_to == pytest.approx(needed, rel=0.01)
    assert result.pump_stroke < has_to
    assert result.pump_stroke < 0.2 * SHORT_STROKE.stroke_length
    # Where the rods do not even move the plunger, a second warning says so.
    assert [message[:24] for message in messages[1:]] == (
        ["the plunger hardly moves"] if name == "water, anchored" else []
    )


def test_one_of_the_cures_that_the_warning_named_does_make_that_pump_work() -> None:
    """A higher intake pressure: at 8 MPa, where the rods and the tubing stretch by
    0.13 m of the 0.25 m under the fluid load, the same pump pumps the oil with gas
    (#509)."""
    result, messages = _warnings_of(
        fluid=SOME_GAS, tubing=FREE, motion=SHORT_STROKE, intake_pressure=8.0e6
    )
    assert result.status == "ok"
    assert messages == []
    needed = travel_needed(result, SOME_GAS, PUMP, intake=8.0e6)
    # What its plunger travels beyond what the fluid takes, the pump takes in.
    assert result.pump_stroke == pytest.approx(0.132, abs=2e-3)
    assert needed == pytest.approx(1.5e-3, abs=2e-4)
    assert result.effective_pump_stroke == pytest.approx(result.pump_stroke - needed, abs=1e-4)


def test_plunger_of_a_gas_locked_pump_can_travel_more_than_the_polished_rod() -> None:
    """At 16 strokes/min, with a dead space of 3 m and a fluid that is 98 % gas at the
    intake, the plunger travels 2.59 m under a polished-rod stroke of 2.5 m, and its
    fluid takes 44.9 m. The travel of a plunger is not always a part of the stroke of
    the polished rod, and the warning does not say that it is."""
    fast = SurfaceMotion(stroke_length=2.5, strokes_per_minute=16.0)
    foam = BlackOil(api=30.0, gas_sg=0.7, gor=200.0, water_cut=0.0)
    wide = Pump(plunger_diameter=1.75 * IN, dead_space=3.0)
    result, messages = _warnings_of(fluid=foam, pump=wide, motion=fast, intake_pressure=0.5e6)
    assert result.status == "not_pumping"
    needed = travel_needed(result, foam, wide, intake=0.5e6)
    assert messages == [
        said_of_a_pump_that_does_not_pump(result, needed, "97.8 % free gas by volume at the intake")
    ]
    assert result.pump_stroke == pytest.approx(2.59, abs=0.01)
    assert needed == pytest.approx(44.9, abs=0.2)
    assert result.stroke_length < result.pump_stroke < needed


def test_first_cycle_from_rest_can_take_nothing_in_with_the_travel_to_do_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One cycle from rest of a pump that pumps: a dead space of 1 m, the gassy oil, and
    free tubing.

    At rest the chamber holds the fluid that fills its 1 m at the discharge pressure. On
    the way down the valves come 3 cm closer than that, and the pump gives out what no
    longer fits: it takes nothing in, and its status is that of a pump that does not
    pump. From its lowest point the plunger has travelled 2.14 m, more than the 2.05 m
    that the fluid left there takes to reach the intake pressure; but the chamber held
    the fluid of the start on the way up, which takes 2.16 m. The warning gives the two
    travels and says that the cycle is not one that repeats. The default run of the same
    pump pumps.
    """
    eased = Pump(plunger_diameter=1.75 * IN, dead_space=1.0)
    well: dict[str, Any] = {"fluid": GASSY, "pump": eased, "tubing": FREE}
    result, messages = _warnings_of(cycles=1, **well)
    assert result.status == "not_pumping"
    needed = travel_needed(result, GASSY, eased)
    assert (result.pump_stroke, needed) == pytest.approx((2.142, 2.052), abs=2e-3)
    assert messages == [
        said_of_a_pump_that_does_not_pump(result, needed, "76.6 % free gas by volume at the intake")
    ]
    assert messages[0].endswith(
        " where the standing valve opens. The chamber held more fluid than that on the way "
        "up: the cycle is not one that repeats, and a run of more cycles says whether the "
        "pump pumps"
    )
    _, trace = traced(monkeypatch, cycles=1, **well)
    spacing, pressure, charge, before = trace.last_cycle(400)
    expansion = trace.model.tab_w[0]
    # What the chamber holds, as its length at the discharge pressure: the spacing of
    # the valves at rest, and then less, down to their closest.
    assert before[0] == pytest.approx(trace.rest) == pytest.approx(eased.dead_space)
    assert np.all(charge <= before)
    assert charge[-1] == pytest.approx(result.min_valve_spacing) == pytest.approx(0.966, abs=1e-3)
    # The fluid of the start is at the intake pressure where the valves are 3.12 m apart,
    # and they get to 3.11 m: the standing valve stays closed.
    assert np.max(spacing) == pytest.approx(3.108, abs=2e-3)
    assert np.max(spacing) < before[0] * expansion == pytest.approx(3.123, abs=2e-3)
    assert before[0] * expansion - result.min_valve_spacing == pytest.approx(2.157, abs=2e-3)
    assert np.min(pressure) > INTAKE
    assert run(**well).status == "ok"


def test_cycle_that_takes_fluid_in_and_gives_none_out_is_said_not_to_repeat(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The third cycle from rest of a fast pump that fills a fifth, and that ends gas
    locked: 16 strokes/min of 2.75 m, a dead space of 2.5 m, between 3.5 and 10.5 MPa.

    In the first cycle the valves come within 2.25 m, and the chamber keeps the fluid
    that fits there at the discharge pressure. In the third they stay 2.29 m apart and
    the plunger travels 2.86 m: less than the fluid of those 2.29 m would take (2.89 m),
    and more than the fluid that the chamber holds takes (2.80 m). The standing valve
    opens and fluid comes in, which the way down compresses to 10.2 MPa: none leaves.
    The warning says that, and nothing of the two travels, which do not say when the
    valve of such a cycle opens. In the cycle after it, and in the default run, no fluid
    comes in.
    """
    fast = SurfaceMotion(stroke_length=2.75, strokes_per_minute=16.0)
    light = BlackOil(api=30.0, gas_sg=0.7, gor=16.0, water_cut=0.13)
    roomy = Pump(plunger_diameter=1.75 * IN, dead_space=2.5)
    low, high = 3.5e6, 10.5e6
    well: dict[str, Any] = {
        "fluid": light, "pump": roomy, "motion": fast, "fillage": 0.2,
        "intake_pressure": low, "discharge_pressure": high,
    }  # fmt: skip
    result, messages = _warnings_of(cycles=3, **well)
    assert result.status == "not_pumping"
    assert result.liquid_rate == result.effective_pump_stroke == 0.0
    assert messages == [
        "the pump does not pump: fluid came in through its standing valve in the last cycle "
        "and none left through its travelling valve. That cycle is not one that repeats: a "
        "run of more cycles says whether the pump pumps"
    ]
    _, trace = traced(monkeypatch, cycles=3, **well)
    spacing, pressure, charge, before = trace.last_cycle(400)
    expansion = trace.model.tab_w[0]
    # The chamber holds what the first cycle left it, which is less than fits between the
    # valves at their closest in this one; it takes fluid in and gives none out.
    assert before[0] == pytest.approx(2.2455, abs=1e-3)
    assert before[0] < result.min_valve_spacing
    assert np.all(charge >= before)
    assert charge[-1] - before[0] == pytest.approx(0.0265, abs=1e-3)
    assert np.min(pressure) == pytest.approx(low, rel=1e-12)
    assert np.max(pressure) == pytest.approx(10.2e6, abs=0.05e6)
    # The two travels of this cycle, and the travel that the fluid of the chamber takes.
    needed = travel_needed(result, light, roomy, intake=low, discharge=high, fillage=0.2)
    assert (
        np.min(spacing)
        == pytest.approx(result.min_valve_spacing)
        == pytest.approx(2.2886, abs=1e-3)
    )
    assert (result.pump_stroke, needed) == pytest.approx((2.857, 2.895), abs=2e-3)
    taken = before[0] * expansion - result.min_valve_spacing
    assert taken == pytest.approx(2.797, abs=2e-3)
    assert taken < result.pump_stroke < needed
    for cycles in (4, None):
        later, said = _warnings_of(cycles=cycles, **well)
        assert later.status == "not_pumping"
        enough = travel_needed(later, light, roomy, intake=low, discharge=high, fillage=0.2)
        assert later.pump_stroke < enough
        assert said == [
            said_of_a_pump_that_does_not_pump(
                later, enough, "81 % gas by volume at the intake, at a fillage of 0.2"
            )
        ]
        assert "repeats" not in said[0]


@pytest.mark.parametrize("tubing", [ANCHORED, FREE], ids=["anchored", "free"])
def test_pump_stops_pumping_where_its_plunger_travels_what_its_fluid_takes(
    tubing: Tubing,
) -> None:
    """The travel that the warning names is where the pump stops pumping.

    With the gassy oil the pump of these tests pumps at a dead space of 0.5 m and does
    not at one of 1.5 m. Between two dead spaces 0.02 mm apart, of which the smaller
    pumps and the larger does not, the plunger travels what the fluid between the valves
    needs (2.22 m with the tubing anchored, 2.13 m with it free) within 0.1 mm. Away
    from there, what the plunger travels beyond it is the effective stroke.
    """

    def at(dead_space: float) -> tuple[RodPumpResult, float]:
        pump = Pump(plunger_diameter=1.75 * IN, dead_space=dead_space)
        result = run(fluid=GASSY, pump=pump, tubing=tubing)
        return result, result.pump_stroke - travel_needed(result, GASSY, pump)

    pumps, locked = 0.5, 1.5
    for _ in range(16):
        middle = 0.5 * (pumps + locked)
        if at(middle)[0].status == "ok":
            pumps = middle
        else:
            locked = middle
    assert locked - pumps < 2e-5
    (last, over), (first, under) = at(pumps), at(locked)
    assert (last.status, first.status) == ("ok", "not_pumping")
    assert abs(over) < 1e-4
    assert abs(under) < 1e-4
    assert last.pump_stroke == pytest.approx(2.22 if tubing.anchored else 2.13, abs=0.01)
    assert last.effective_pump_stroke < 1e-4
    assert first.effective_pump_stroke == 0.0
    # A tenth of a metre of dead space to either side.
    less, beyond = at(pumps - 0.1)
    more, short = at(locked + 0.1)
    assert (less.status, more.status) == ("ok", "not_pumping")
    assert beyond == pytest.approx(0.235 if tubing.anchored else 0.229, abs=2e-3)
    assert less.effective_pump_stroke == pytest.approx(beyond, abs=1e-4)
    assert short == pytest.approx(-0.200 if tubing.anchored else -0.197, abs=2e-3)


@settings(max_examples=40, deadline=None)
@given(
    gor=st.one_of(st.just(0.0), st.floats(5.0, 200.0)),
    water_cut=st.floats(0.0, 1.0),
    intake=st.floats(4.0e5, 6.0e6),
    discharge=st.floats(7.0e6, 2.0e7),
    dead_space=st.floats(0.1, 3.0),
    separation=st.floats(0.0, 1.0),
    fillage=st.one_of(st.just(1.0), st.floats(0.05, 1.0)),
    stroke_length=st.floats(0.2, 3.0),
    anchored=st.booleans(),
)
def test_a_pump_takes_in_what_its_plunger_travels_beyond_what_its_fluid_takes(
    gor: float,
    water_cut: float,
    intake: float,
    discharge: float,
    dead_space: float,
    separation: float,
    fillage: float,
    stroke_length: float,
    anchored: bool,
) -> None:
    """In the well of the tests, at 8 strokes/min, whatever the fluid, the pump, its
    fillage and the stroke of the polished rod.

    The fluid left between the valves expands from the discharge pressure to the intake
    pressure before the standing valve opens: over the travel that the warning of a pump
    that does not pump names. What the plunger travels beyond it is the effective stroke.
    A plunger that travels less takes in nothing, and the warning has the two travels.
    """
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=gor, water_cut=water_cut)
    pump = Pump(
        plunger_diameter=1.75 * IN, dead_space=dead_space, gas_separation_efficiency=separation
    )
    motion = SurfaceMotion(stroke_length=stroke_length, strokes_per_minute=8.0)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = simulate(
            RODS, ANCHORED if anchored else FREE, pump, motion, fluid,
            intake_pressure=intake, discharge_pressure=discharge, wellhead_pressure=1.0e6,
            pump_temperature=TEMPERATURE, surface_temperature=300.0, damping_viscosity=0.01,
            points_per_cycle=200, fillage=fillage,
        )  # fmt: skip
    assume(result.status != "pump_tagging")
    # A run that has not become periodic says so, and its last cycle is not one that repeats.
    assume(not any(issubclass(each.category, ConvergenceWarning) for each in caught))
    assert result.status in ("ok", "not_pumping")
    needed = travel_needed(result, fluid, pump, intake=intake, discharge=discharge, fillage=fillage)
    beyond = result.pump_stroke - needed
    # The band of the comparison: a run stops where its cycle repeats within ``TOL`` of
    # the polished-rod stroke, and a difference of that size in the closest approach of
    # the valves is ``v(p_i) / v(p_d)`` times as large in what their fluid fills at the
    # intake pressure.
    slack = TOL * stroke_length * (1.0 + needed / result.min_valve_spacing)
    assert result.effective_pump_stroke == pytest.approx(max(beyond, 0.0), abs=slack)
    said = [str(each.message) for each in caught if "does not pump" in str(each.message)]
    if result.status == "ok":
        assert beyond > -slack
        assert said == []
        return
    assert beyond < slack
    gas = gas_between_the_valves(result, fluid, intake, fillage, separation)
    assert said == [said_of_a_pump_that_does_not_pump(result, needed, gas)]


# Random wells seldom have the two cycles that do not repeat: one of each is given, with
# the first cycle of a gas-locked pump, which gives fluid out and whose plunger travels
# less than its fluid takes.
@settings(max_examples=40, deadline=None)
@example(
    gor=50.0, water_cut=0.0, intake=1.5e6, discharge=1.1e7, dead_space=1.5, fillage=1.0,
    stroke_length=2.5, strokes_per_minute=8.0, anchored=True, cycles=1,
)  # fmt: skip
@example(
    gor=50.0, water_cut=0.0, intake=1.5e6, discharge=1.1e7, dead_space=1.0, fillage=1.0,
    stroke_length=2.5, strokes_per_minute=8.0, anchored=False, cycles=1,
)  # fmt: skip
@example(
    gor=16.0, water_cut=0.13, intake=3.5e6, discharge=1.05e7, dead_space=2.5, fillage=0.2,
    stroke_length=2.75, strokes_per_minute=16.0, anchored=True, cycles=3,
)  # fmt: skip
@given(
    gor=st.one_of(st.just(0.0), st.floats(5.0, 200.0)),
    water_cut=st.floats(0.0, 1.0),
    intake=st.floats(4.0e5, 6.0e6),
    discharge=st.floats(7.0e6, 2.0e7),
    dead_space=st.floats(0.1, 3.0),
    fillage=st.one_of(st.just(1.0), st.floats(0.05, 1.0)),
    stroke_length=st.floats(0.2, 3.0),
    strokes_per_minute=st.floats(4.0, 16.0),
    anchored=st.booleans(),
    cycles=st.integers(1, 4),
)
def test_warning_of_a_pump_that_does_not_pump_says_what_its_last_cycle_did(
    gor: float,
    water_cut: float,
    intake: float,
    discharge: float,
    dead_space: float,
    fillage: float,
    stroke_length: float,
    strokes_per_minute: float,
    anchored: bool,
    cycles: int,
) -> None:
    """Whatever the well, after one to four cycles from rest, which need not repeat.

    The status is that of a cycle that takes no fluid in or gives none out, and the
    warning says which. Where none came in, it has the travel of the plunger and the
    travel that the fluid between the valves takes. A plunger that travels more than
    that held more fluid on the way up than fits between the valves at their closest,
    and gave fluid out on the way down: the warning says that the cycle is not one that
    repeats. Where fluid came in, the chamber holds more of it after the cycle than
    before, and the warning says the same, and nothing of the two travels.
    """
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=gor, water_cut=water_cut)
    pump = Pump(plunger_diameter=1.75 * IN, dead_space=dead_space)
    motion = SurfaceMotion(stroke_length=stroke_length, strokes_per_minute=strokes_per_minute)
    with pytest.MonkeyPatch.context() as patch, warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        trace = recording(patch)
        result = simulate(
            RODS, ANCHORED if anchored else FREE, pump, motion, fluid,
            intake_pressure=intake, discharge_pressure=discharge, wellhead_pressure=1.0e6,
            pump_temperature=TEMPERATURE, surface_temperature=300.0, damping_viscosity=0.01,
            points_per_cycle=200, fillage=fillage, cycles=cycles,
        )  # fmt: skip
    said = [str(each.message) for each in caught if "does not pump" in str(each.message)]
    if result.status != "not_pumping":
        assert said == []
        return
    spacing, _, charge, before = trace.last_cycle(200)
    # What came in and what left in the cycle, as plunger travel at the intake pressure,
    # and the least of it that counts as a flow.
    expansion = trace.model.tab_w[0]
    came_in = expansion * math.fsum(np.clip(charge - before, 0.0, None))
    left = expansion * math.fsum(np.clip(before - charge, 0.0, None))
    least = simulator._NO_FLOW * stroke_length
    assert min(came_in, left) <= least
    if came_in > least:
        assert said == [
            "the pump does not pump: fluid came in through its standing valve in the last "
            "cycle and none left through its travelling valve. That cycle is not one that "
            "repeats: a run of more cycles says whether the pump pumps"
        ]
        assert charge[-1] > before[0]
        # None left on the way down, so the fluid that the cycle found fits between the
        # valves at their closest: it reaches the intake pressure in less travel than
        # the fluid of that spacing takes, and the two travels are not given.
        assert before[0] <= np.min(spacing) + least
        return
    needed = travel_needed(result, fluid, pump, intake=intake, discharge=discharge, fillage=fillage)
    gas = gas_between_the_valves(result, fluid, intake, fillage)
    assert said == [said_of_a_pump_that_does_not_pump(result, needed, gas)]
    if result.pump_stroke > needed:
        assert said[0].endswith(" and a run of more cycles says whether the pump pumps")
        top = int(np.argmax(spacing))
        assert charge[top] > result.min_valve_spacing
        assert np.any(charge[top:] < before[top:])
    else:
        assert said[0].endswith(" where the standing valve opens")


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
# A cold heavy oil; a chamber of incompressible liquid; the state of rest
# --------------------------------------------------------------------------- #
# All of its gas is dissolved at the intake: its bubble point, 1.3 MPa, is above the
# lowest pressure of Vazquez and Beggs' data.
# Beal's dead-oil viscosity: Beggs and Robinson's reports itself below 70 °F.
COLD_HEAVY_OIL = BlackOil(
    api=15.0,
    gas_sg=0.7,
    gor=3.5,
    water_cut=0.0,
    correlations=Correlations(dead_oil_viscosity="beal"),
)


def test_chamber_compresses_a_cold_heavy_oil_as_its_gas_free_oil() -> None:
    """#154: the fitted compressibility is negative, and that of the gas-free oil is used.

    Until then it was taken as zero: with its 3.5 m³/m³ of gas this oil did not give at
    all in the chamber, while the same oil without gas was compressed as a dead oil.
    """
    lowest = float(units.psi_to_pa(VB_LOWEST_PRESSURE))  # of Vazquez and Beggs' data
    assert lowest < float(COLD_HEAVY_OIL.bubble_point(290.0)) < INTAKE
    ends = np.array([INTAKE, DISCHARGE])
    with pytest.warns(CorrelationRangeWarning, match="oil compressibility is negative"):
        volume = _chamber_volume(COLD_HEAVY_OIL, ends, 290.0, WATER_COMPRESSIBILITY)
    dead = float(dead_oil_compressibility(290.0, 15.0))
    assert dead == pytest.approx(5.455e-10, rel=1e-3)
    assert volume[1] / volume[0] == pytest.approx(math.exp(-dead * (DISCHARGE - INTAKE)), rel=1e-13)
    without_gas = BlackOil(
        api=15.0, gas_sg=0.7, gor=0.0, correlations=Correlations(dead_oil_viscosity="beal")
    )
    gas_free = _chamber_volume(without_gas, ends, 290.0, WATER_COMPRESSIBILITY)
    assert volume[1] / volume[0] == pytest.approx(gas_free[1] / gas_free[0], rel=1e-13)
    # The oil is compressed by 0.5 % up to the discharge pressure, so the valves no
    # longer open at the very ends of the stroke: 0.09 % of it is lost.
    assert 1.0 - volume[1] / volume[0] == pytest.approx(0.0052, abs=1e-4)
    result = run(fluid=COLD_HEAVY_OIL, pump_temperature=290.0)
    assert result.status == "ok"
    assert 1.0 - result.effective_pump_stroke / result.pump_stroke == pytest.approx(
        0.00087, rel=0.1
    )


# An oil whose table has the same volume factor in every row from its bubble point up:
# the liquid of the chamber does not give at all.
RIGID_OIL = BlackOil(
    api=30.0, gas_sg=0.7, gor=2.0, water_cut=0.0,
    pvt_table=PVTTable(
        pressure=(0.5e6, 1.0e6, 20.0e6), rs=(1.0, 2.0, 2.0), bo=(1.02, 1.03, 1.03),
        bubble_point=1.0e6,
    ),
)  # fmt: skip


def test_chamber_of_incompressible_liquid() -> None:
    """An oil that its table gives one volume above the bubble point, taken in above it.

    With anchored tubing nothing gives in the chamber: the plunger stands still while
    the load passes between the tubing and the rods, and the pump card has vertical
    sides. (rodlift 0.3 divided by the chamber's zero compliance here.) Until #154 a
    cold heavy oil with a little gas was such a liquid without a table: its fitted
    compressibility is negative, and was taken as zero.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        _law_at = _chamber_volume(
            RIGID_OIL, np.array([INTAKE, DISCHARGE]), TEMPERATURE, WATER_COMPRESSIBILITY
        )
        bo = float(RIGID_OIL.properties(INTAKE, TEMPERATURE).bo)
    assert _law_at[0] == _law_at[1] == bo == 1.03
    result = run(fluid=RIGID_OIL)
    assert result.status == "ok"
    assert result.effective_pump_stroke == pytest.approx(result.pump_stroke, rel=1e-12)
    fluid_load = (DISCHARGE - INTAKE) * PUMP.area
    load = result.pump_load - np.min(result.pump_load)
    between = (load > 0.01 * fluid_load) & (load < 0.99 * fluid_load)
    assert between.sum() > 10
    travel = np.abs(np.diff(result.pump_position))
    assert np.max(travel[between[:-1] & between[1:]]) < 1e-12
    assert np.ptp(result.pump_position) == pytest.approx(result.pump_stroke)


def test_chamber_reports_the_units_of_its_temperature_once() -> None:
    """The chamber takes the bubble point of a fluid whose properties it has just asked for.

    The properties say that 720 K looks like a temperature in other units; the bubble
    point of the fluid, which checks its temperature since #356, is taken on the path
    that does not say it a second time.
    """
    pressure = np.array([INTAKE, 5.0e6, DISCHARGE])
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        _chamber_volume(GASSY, pressure, 720.0, WATER_COMPRESSIBILITY)
    units_said = [str(w.message) for w in record if w.category is UnitsWarning]
    assert len(units_said) == 1
    assert units_said[0].startswith("temperature = 720 K is outside 200-700 K")


class HalvedBubblePoint(BlackOil):
    """A fluid that changes the bubble point of its correlation, which it asks for."""

    def bubble_point(self, temperature: Any) -> Any:
        return 0.5 * super().bubble_point(temperature)


def test_chamber_asks_a_subclass_for_the_bubble_point_that_it_changed() -> None:
    """The oil of a subclass is compressed from the bubble point of the subclass.

    Taken in between the two bubble points, the oil of the subclass is undersaturated and
    that of the correlation is not. So low a bubble point is where the compressibility is
    joined to that of the dead oil, by the bubble point itself: the chamber has to ask
    the subclass for it, as it did before the method checked its temperature (#356). The
    volumes are those of rodlift before that change, and they are not those of a chamber
    that asks the correlation (1.0414 and 1.0287 at the two higher pressures).
    """
    plain = BlackOil(api=30.0, gas_sg=0.7, gor=5.0)
    halved = HalvedBubblePoint(api=30.0, gas_sg=0.7, gor=5.0)
    bubble_point = plain.bubble_point(340.0)
    assert halved.bubble_point(340.0) == 0.5 * bubble_point
    pressure = bubble_point * np.array([0.75, 2.0, 8.0])
    volume = _chamber_volume(halved, pressure, 340.0, WATER_COMPRESSIBILITY)
    np.testing.assert_allclose(
        volume, [1.05046572127458, 1.0438025708041598, 1.0326574757186027], rtol=1e-12
    )
    # The oil of the correlation has free gas at the intake, which the chamber compresses.
    assert np.all(_chamber_volume(plain, pressure, 340.0, WATER_COMPRESSIBILITY) > volume)


def test_chamber_of_water_alone_has_no_oil_to_warn_about() -> None:
    """A water cut of 1 (#74): the water, compressed with its own compressibility.

    The oil of this fluid is the cold heavy oil above, with the default dead-oil
    viscosity: colder than the data of that correlation, and with a fitted
    compressibility below zero. There is none of it, and nothing is said of it.
    """
    water = BlackOil(api=15.0, gas_sg=0.7, gor=3.5, water_cut=1.0)
    pressure = np.array([INTAKE, 5.0e6, DISCHARGE])
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        volume = _chamber_volume(water, pressure, 290.0, WATER_COMPRESSIBILITY)
        bw = float(water.properties(INTAKE, 290.0).bw)
    compressed = bw * np.exp(-WATER_COMPRESSIBILITY * (pressure - INTAKE))
    np.testing.assert_allclose(volume, compressed, rtol=1e-15)


@pytest.mark.parametrize(
    "gas",
    [
        {"gas_sg": 0.75, "y_n2": 0.02, "y_co2": 0.05, "y_h2s": 0.03},  # a sour gas
        {"gas_sg": 0.6, "y_co2": 0.1},  # hydrocarbons of 0.498, lighter than methane
    ],
)
def test_chamber_gas_has_the_composition_of_the_fluid(gas: dict[str, Any]) -> None:
    """The free gas of the intake, with the inert gases of the fluid (#74).

    A gas whose hydrocarbons are lighter than methane is reported when the fluid is
    created, and not again by the chamber.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        fluid = BlackOil(api=30.0, gor=50.0, **gas)
    pressure = np.geomspace(INTAKE, DISCHARGE, 5)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        volume = _chamber_volume(fluid, pressure, TEMPERATURE, WATER_COMPRESSIBILITY)
        props = fluid.properties(INTAKE, TEMPERATURE)
    inert = {name: value for name, value in gas.items() if name != "gas_sg"}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        z = z_factor(pressure, TEMPERATURE, float(props.free_gas_sg), **inert)
    free = (fluid.gor - float(props.rs)) * np.asarray(gas_fvf(pressure, TEMPERATURE, z))
    assert volume[0] == pytest.approx(float(props.bo) + free[0], rel=1e-14)
    assert 0.25 < free[-1] / volume[-1] < free[0] / volume[0] < 0.8
    oil = volume - free  # the oil of the intake, compressed
    assert np.all(np.diff(oil) < 0.0)
    assert oil[-1] > 0.98 * oil[0]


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
    """No rounding in the state of rest: the travelling valve is open, nothing moves."""
    model = _model(tubing, FLUIDS[name])
    for _ in range(50):
        model.step(0.0, 0.0, 0.0)
    assert model.vp == 0.0
    assert not model.v.any()
    assert not model.f.any()
    assert model.pb == DISCHARGE
    assert model.charge == model.stv == PUMP.dead_space
    assert model.admitted == model.discharged == 0.0
    assert model.valve_open


def test_copy_of_a_string_at_rest_is_marched_for_one_cycle_and_no_further(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The copy that looks for a plunger below the standing valve gives up after a cycle.

    A string at rest does not move under a polished rod that does not move: its plunger
    is never below the standing valve, and its standing valve never opens. The copy
    takes the steps of one cycle, from the step at which the model is, finds neither,
    and says that the plunger does not go on below the valve (issue #493). The model is
    as it was.
    """
    model = _model(FREE)
    points = 30
    taken: list[Any] = []
    step = simulator._STEP

    def counted(ahead: Any, *positions: float) -> None:
        step(ahead, *positions)
        taken.append(ahead)

    monkeypatch.setattr(simulator, "_STEP", counted)
    model.at = 7
    assert not model._goes_on_below(np.zeros(points + 2))
    assert len(taken) == points
    assert all(ahead is taken[0] is not model for ahead in taken)
    assert taken[0].valve_open
    assert taken[0].stv == PUMP.dead_space
    assert not model.v.any()
    assert not model.f.any()
    assert model.charge == model.stv == PUMP.dead_space
    assert model.valve_open


def _scripted(model: Any, slacks: list[float]) -> list[float]:
    """Steps of a model whose plunger finds the slacks given; the open part of each.

    The plunger and its chamber are taken out of the step: at rest, with the travelling
    valve open where the slack is not positive. What is left is the rest of the step,
    the damping of the nodes. Returns the part of each step's damping with the valve
    open, as the velocities that the nodes keep show it.
    """
    mass, d_up, d_down = model._mass, model._d_up, model._d_down
    assert np.all(d_down[1:-1] > d_up[1:-1])  # more damping with the valve open, in this well
    inner = slice(1, -1)
    dt = model.dt
    parts: list[float] = []
    for slack in slacks:
        seen: list[float] = []

        def plunger(
            rhs: float, ahead: float, slack: float = slack, seen: list[float] = seen
        ) -> Any:
            seen.append(ahead)
            return 0.0, model.stv, model.pb, model.charge, 0.0, slack <= 0.0, slack

        model._plunger = plunger
        model.v[:] = 1.0
        model.f[:] = 0.0
        model.step(0.0, 0.001, 0.003)
        assert model.valve_open == (slack <= 0.0)
        assert model.slack == slack
        # Without load differences an interior node keeps a part of its velocity, which
        # gives the damping of the step, and that the part of it with the valve open.
        keep = model.v[inner]
        half = (1.0 - keep) / (1.0 + keep)
        part = (2.0 * half * mass[inner] / dt - d_up[inner]) / (d_down[inner] - d_up[inner])
        assert np.ptp(part) < 1e-9  # one number for all the nodes
        part = float(np.mean(part))
        # The plunger node and the top node have the damping of the same mixture.
        damping = d_up + part * (d_down - d_up)
        assert seen[-1] == pytest.approx(mass[0] / dt * (1.0 + 0.5 * dt * damping[0] / mass[0]))
        acceleration, velocity = (0.003 - 2.0 * 0.001) / dt**2, 0.003 / (2.0 * dt)
        top = float(model.f[-1]) + model.top_mass * (
            acceleration + damping[-1] / mass[-1] * velocity
        )
        assert model.top_load == pytest.approx(top, rel=1e-12)
        parts.append(part)
    return parts


def test_damping_set_is_that_of_the_travelling_valve() -> None:
    """A step through which the valve stays as it is has the damping of that state.

    Valve open: the rods move through fluid that only they displace (the downstroke
    coefficients). Valve closed: the plunger carries the fluid column, which moves with
    it (the upstroke coefficients).
    """
    model = _model(ANCHORED)
    assert model.valve_open  # at rest
    keep_up, keep_down = model._up[0], model._down[0]
    assert np.all(keep_down < keep_up)
    parts = _scripted(model, [-1e-3, -2e-3])
    assert np.array_equal(model.v[1:-1], keep_down)
    assert parts == pytest.approx([1.0, 1.0], abs=1e-12)
    # It closes in the first of these steps, and its damping still reaches the second.
    parts = _scripted(model, [1e-3, 2e-3, 1e-3, 1e-3])
    assert np.array_equal(model.v[1:-1], keep_up)
    assert parts[2:] == pytest.approx([0.0, 0.0], abs=1e-9)


@pytest.mark.parametrize(
    ("before", "after", "parts"),
    [
        # It closes after three quarters of a step. The damping of that step ends half a
        # step after its time level: it is all that of the open valve, and so is the
        # first quarter of the next one's.
        (-3.0, 1.0, [1.0, 0.25, 0.0]),
        (-1.0, 3.0, [0.75, 0.0, 0.0]),  # after a quarter of a step
        (3.0, -1.0, [0.0, 0.75, 1.0]),  # it opens after three quarters of a step
        (1.0, -3.0, [0.25, 1.0, 1.0]),  # after a quarter
        (-3.0, 0.0, [1.0, 1.0, 1.0]),  # no slack is an open valve
    ],
)
def test_valve_event_is_where_the_slack_of_the_plunger_is_zero(
    before: float, after: float, parts: list[float]
) -> None:
    """The damping of a step is that of the two valve states for the time that each lasts.

    A valve event lies between two time levels, where the slack of the plunger, taken as
    linear in time between them, is zero. Here the slack is ``before`` for three steps
    and ``after`` from then on: the open part of that fourth step and of the two that
    follow it.
    """
    found = _scripted(_model(ANCHORED), [before] * 3 + [after] * 3)
    assert found[3:] == pytest.approx(parts, abs=1e-9)


@pytest.mark.parametrize(
    ("slacks", "parts"),
    [
        # Open for the last quarter of one step and the first quarter of the next.
        ([3.0, 3.0, -1.0, 3.0, 3.0], [0.0, 0.0, 0.5, 0.0]),
        # Closed for as long, in the same way.
        ([-3.0, -3.0, 1.0, -3.0, -3.0], [1.0, 1.0, 0.5, 1.0]),
    ],
)
def test_valve_that_opens_or_closes_for_part_of_a_step(
    slacks: list[float], parts: list[float]
) -> None:
    """Half a step in all with the valve open, or closed: half a step of the other damping.

    It falls in the one step whose damping reaches from the middle of the first of the
    two steps to the middle of the second.
    """
    assert _scripted(_model(ANCHORED), slacks)[1:] == pytest.approx(parts, abs=1e-9)


def _open_time(before: float, after: float, start: float, end: float) -> float:
    """Time with no slack from ``start`` to ``end`` of a step (0 to 1), the slack linear in it."""
    if before <= 0.0 and after <= 0.0:
        return end - start
    if before > 0.0 and after > 0.0:
        return 0.0
    zero = before / (before - after)
    low, high = (start, min(end, zero)) if before <= 0.0 else (max(start, zero), end)
    return max(high - low, 0.0)


_slack = st.floats(1e-9, 1e-2).flatmap(lambda size: st.sampled_from([size, -size]))


@given(slacks=st.lists(st.one_of(_slack, st.just(0.0)), min_size=1, max_size=12))
def test_damping_of_a_step_is_open_for_the_time_without_slack(slacks: list[float]) -> None:
    """Any sequence of slacks: each step is damped for the time that the valve is open.

    The damping of a step acts from half a step before its time level to half a step
    after it. Its part with the valve open is the time without slack in that interval,
    with the slack as a broken line through its values at the time levels.
    """
    line = [0.0, 0.0, *slacks]  # at rest before the first step, with no slack
    expected = [
        _open_time(line[k], line[k + 1], 0.5, 1.0) + _open_time(line[k + 1], line[k + 2], 0.0, 0.5)
        for k in range(len(slacks))
    ]
    assert _scripted(_model(ANCHORED), slacks) == pytest.approx(expected, abs=1e-9)


@pytest.mark.parametrize("name", ["some gas", "gassy"])
def test_valve_state_follows_the_chamber_not_the_direction_of_the_plunger(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With free gas the travelling valve stays closed for part of the downstroke.

    The fluid in the chamber is compressed while the plunger moves down, and the fluid
    column above still moves with the plunger: the damping is that of the closed valve.
    A plunger held on its chamber while the rods take the load has it too, whether it
    is exactly at rest or creeping (issue #127).
    """
    result, trace = traced(monkeypatch, fluid=FLUIDS[name], cycles=6)
    assert result.status == "ok"
    spacing, pressure, _, _ = trace.last_cycle(400)
    is_open = np.asarray(trace.valve[-400:])
    assert np.array_equal(is_open, pressure == DISCHARGE)
    moving_down = np.diff(spacing, prepend=spacing[-1]) < -1e-6
    assert np.count_nonzero(moving_down & ~is_open) > 20
    assert np.count_nonzero(moving_down & is_open) > 20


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


def _unevenness(values: np.ndarray) -> float:
    """How far a difference of neighbouring values is from the mean of the two next to it.

    The largest such distance, in median differences: far below one for values on a
    smooth curve, one and more where the curve jumps.
    """
    step = np.diff(values)
    off = np.abs(step[1:-1] - 0.5 * (step[:-2] + step[2:]))
    return float(off.max() / np.median(np.abs(step)))


@pytest.mark.parametrize("name", FLUIDS)
def test_run_changes_without_jumps_as_a_valve_event_moves_to_another_time_step(name: str) -> None:
    """Forty-one discharge pressures within 1 %: the fluid taken in follows a smooth curve.

    The valves open and close at other times as the pressure changes, a few time steps
    apart over these runs, and the oil around the rods is viscous: the damping with the
    travelling valve open is far from the one with it closed. When the damping of a
    step was all that of one valve state, the results jumped where an event moved to
    another step, by 0.7 (dead oil), 2.3 and 12 median differences here; they are now
    within 0.02 of one (issue #159).
    """
    pressures = DISCHARGE * (1.0 + np.linspace(-0.01, 0.01, 41))
    runs = [
        run(fluid=FLUIDS[name], damping_viscosity=0.15, cycles=6, discharge_pressure=float(p))
        for p in pressures
    ]
    assert {r.status for r in runs} == {"ok"}
    assert _unevenness(np.array([r.liquid_rate for r in runs])) < 0.1
    assert _unevenness(np.array([r.effective_pump_stroke for r in runs])) < 0.1


def test_run_whose_cycles_took_turns_is_periodic() -> None:
    """A well with a viscous oil whose cycles alternated for ever, by 0.27 % of the loads.

    1,950 m of rods in 0.135 Pa·s of oil, 1,328 time steps per cycle. With the damping
    of a step chosen by the valve at its time level, the travelling valve closed one
    step earlier in every other cycle: the peak polished-rod load was 83,364 N and
    83,400 N in turn from the sixth cycle on, and the default run took its 100 cycles
    and warned (issue #159). It now ends after 6 cycles, 1.4 N from the cycle of a run
    of 100.
    """
    rods = RodString(
        (
            RodSection(length=1556.0, diameter=0.875 * IN),
            RodSection(length=394.0, diameter=0.75 * IN),
        ),
        polished_rod_diameter=1.5 * IN,
    )

    def well(**kw: Any) -> RodPumpResult:
        return simulate(
            rods,
            Tubing(inner_diameter=1.995 * IN, outer_diameter=2.375 * IN, anchored=False),
            Pump(plunger_diameter=1.5 * IN, dead_space=0.3318, gas_separation_efficiency=0.4633),
            SurfaceMotion(stroke_length=4.493, strokes_per_minute=9.039),
            BlackOil(api=17.84, gas_sg=0.7846, gor=50.88, water_cut=0.41),
            intake_pressure=232.7e3,
            wellhead_pressure=714.8e3,
            pump_temperature=312.9,
            surface_temperature=298.0,
            damping_viscosity=0.1352,
            discharge_pressure=16.83545e6,
            **kw,
        )

    cycles: list[int] = []
    run_cycles = simulator._run_cycles

    def counting(*args: Any, **kwargs: Any) -> Any:
        out = run_cycles(*args, **kwargs)
        cycles.append(out.cycle)
        return out

    with pytest.MonkeyPatch.context() as patch, warnings.catch_warnings():
        warnings.simplefilter("error", ConvergenceWarning)
        warnings.simplefilter("ignore", CorrelationRangeWarning)  # the oil's compressibility
        patch.setattr(simulator, "_run_cycles", counting)
        result = well()
        long, longer = well(cycles=100), well(cycles=101)
    assert len(result.surface_load) == 1328
    assert cycles[0] <= 8  # 6
    assert result.status == "ok"
    load_range = float(np.ptp(long.surface_load))
    assert np.max(np.abs(longer.surface_load - long.surface_load)) < 1e-6 * load_range
    assert np.max(np.abs(result.surface_load - long.surface_load)) < TOL * load_range
    assert result.peak_polished_rod_load == pytest.approx(long.peak_polished_rod_load, abs=5.0)
    assert result.liquid_rate == pytest.approx(long.liquid_rate, rel=1e-4)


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


# --------------------------------------------------------------------------- #
# Valve spacing: overtravel of the plunger, tagging
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("length", "strokes_per_minute", "damping_factor"),
    [(800.0, 5.0, 0.05), (1500.0, 8.0, 0.05), (1500.0, 8.0, 0.2), (2500.0, 10.0, 0.05)],
)
def test_overtravel_of_an_unloaded_rod_string_in_harmonic_motion(
    length: float, strokes_per_minute: float, damping_factor: float
) -> None:
    """The plunger goes ``(S/2) (1/|cos kL| − 1)`` past each end of its stroke at rest.

    A uniform rod string without fluid load (intake at the discharge pressure), driven
    at the top with ``x = (S/2)(1 − cos ωt)``, obeys ``u_tt + c u_t = a² u_xx`` with a
    free lower end: its bottom moves with the amplitude ``(S/2)/|cos kL|``,
    ``k = (ω/a) √(1 − i c/ω)``. The smallest valve spacing is the spacing at rest less
    the overtravel at the bottom, and the plunger stroke grows by twice the overtravel:
    4 mm for 800 m at 5 strokes/min, 18 cm for 2,500 m at 10.
    """
    stroke, spacing = 2.5, 2.0
    rods = RodString(
        (RodSection(length=length, diameter=0.875 * IN),), polished_rod_diameter=1.25 * IN
    )
    motion = SurfaceMotion.harmonic(stroke_length=stroke, strokes_per_minute=strokes_per_minute)
    result = run(
        rods=rods,
        motion=motion,
        pump=Pump(plunger_diameter=1.75 * IN, dead_space=spacing),
        intake_pressure=DISCHARGE,
        damping_viscosity=0.0,
        damping_factor=damping_factor,
        points_per_cycle=None,
        cycles=40,  # the start-up of the run has died out
    )
    assert result.status == "ok"
    speed, omega = rods.sound_speed, motion.angular_speed
    c = math.pi * speed * damping_factor / (2.0 * length)  # Gibbs' coefficient, 1/s
    k = (omega / speed) * cmath.sqrt(1.0 - 1j * c / omega)
    gain = 1.0 / abs(cmath.cos(k * length))
    overtravel = 0.5 * stroke * (gain - 1.0)
    # The minimum is taken at the points of the cycle: up to 0.006 % off at this grid.
    assert spacing - result.min_valve_spacing == pytest.approx(overtravel, rel=1e-4)
    assert result.pump_stroke == pytest.approx(stroke * gain, rel=1e-5)
    # Coberly's formula (Takacs 2015, Eq. 4.14), e_o = 1.36e-6 L² α inches for both ends
    # with L in ft and Mills' acceleration factor α = S N²/70,500 (S in inches), is the
    # leading term without damping, S (ωL/a)²/2, for the speed of sound in steel rods.
    acceleration_factor = (stroke / IN) * strokes_per_minute**2 / 70_500.0
    coberly = 1.36e-6 * (length / 0.3048) ** 2 * acceleration_factor * IN
    assert coberly == pytest.approx(0.5 * stroke * (omega * length / speed) ** 2, rel=3e-3)
    # The leading term falls short as the string gets longer and the pumping faster:
    # by 3 % at 1,500 m and 8 strokes/min, by 11 % at 2,500 m and 10.
    undamped = stroke * (1.0 / math.cos(omega * length / speed) - 1.0)
    assert 0.88 * undamped < coberly < undamped


FAST = SurfaceMotion(stroke_length=2.5, strokes_per_minute=12.0)


def _fast_traced(
    monkeypatch: pytest.MonkeyPatch, dead_space: float, **kw: Any
) -> tuple[RodPumpResult, Trace, list[warnings.WarningMessage]]:
    """The well at 12 strokes/min on its default grid: result, chamber states, warnings."""
    trace = recording(monkeypatch)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = simulate(
            RODS,
            kw.pop("tubing", ANCHORED),
            Pump(plunger_diameter=1.75 * IN, dead_space=dead_space),
            FAST,
            kw.pop("fluid", DEAD_OIL),
            intake_pressure=INTAKE,
            wellhead_pressure=1.0e6,
            pump_temperature=TEMPERATURE,
            surface_temperature=300.0,
            damping_viscosity=0.01,
            **kw,
        )
    return result, trace, [w for w in caught if issubclass(w.category, RodliftWarning)]


def _fast(
    monkeypatch: pytest.MonkeyPatch, dead_space: float, **kw: Any
) -> tuple[RodPumpResult, np.ndarray, list[warnings.WarningMessage]]:
    """The same, with the smallest valve spacing of each cycle of the run."""
    result, trace, caught = _fast_traced(monkeypatch, dead_space, **kw)
    by_cycle = np.asarray(trace.spacing).reshape(-1, len(result.surface_load))
    return result, by_cycle.min(axis=1), caught


def test_smallest_valve_spacing_is_that_of_the_last_cycle(monkeypatch: pytest.MonkeyPatch) -> None:
    """A run starts from rest, and at 12 strokes/min its second cycle reaches 3 cm lower.

    The plunger travels 15.0 cm below its position at rest in the periodic cycle.
    """
    result, smallest, caught = _fast(monkeypatch, 0.5)
    assert result.status == "ok"
    assert caught == []
    assert result.min_valve_spacing == smallest[-1]
    assert 0.5 - result.min_valve_spacing == pytest.approx(0.1505, abs=0.002)
    assert int(np.argmin(smallest)) == 1
    assert smallest[-1] - smallest.min() == pytest.approx(0.027, abs=0.003)


def test_start_up_of_the_run_does_not_decide_the_tagging(monkeypatch: pytest.MonkeyPatch) -> None:
    """16.5 cm between the valves: the periodic cycle clears the standing valve by 1.5 cm.

    The second cycle of the run passes the valve by 1.3 cm; until 0.4.0 the run stopped
    there with the status "pump_tagging".
    """
    result, smallest, caught = _fast(monkeypatch, 0.165)
    assert smallest.min() == pytest.approx(-0.013, abs=0.003)
    assert int(np.argmin(smallest)) == 1
    assert result.status == "ok"
    assert caught == []
    assert result.min_valve_spacing == smallest[-1] == pytest.approx(0.015, abs=0.003)
    assert result.liquid_rate > 0.0
    # The same cycle as with the valves far apart, but for the liquid between them.
    apart, _, _ = _fast(monkeypatch, 0.5)
    assert result.peak_polished_rod_load == pytest.approx(apart.peak_polished_rod_load, rel=0.02)
    assert result.liquid_rate == pytest.approx(apart.liquid_rate, rel=0.01)


def test_tagging_is_judged_on_the_last_cycle_simulated(monkeypatch: pytest.MonkeyPatch) -> None:
    """With two cycles asked for, the last one is the start-up cycle that passes the valve.

    The run says so twice: the plunger reaches the valve, and the cycle is not periodic.
    """
    result, smallest, caught = _fast(monkeypatch, 0.165, cycles=2)
    assert result.status == "pump_tagging"
    assert result.min_valve_spacing == smallest[1] == pytest.approx(-0.013, abs=0.003)
    assert [w.category for w in caught] == [SimulationWarning, ConvergenceWarning]
    assert "in cycle 2, the last one simulated" in str(caught[0].message)
    assert "not yet periodic" in str(caught[1].message)
    # One cycle more, and the plunger clears the valve (still not periodic).
    result, smallest, caught = _fast(monkeypatch, 0.165, cycles=3)
    assert result.status == "ok"
    assert result.min_valve_spacing == smallest[2] > 0.0
    assert [w.category for w in caught] == [ConvergenceWarning]


def test_plunger_that_reaches_the_standing_valve_in_the_periodic_cycle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """13 cm between the valves under a plunger that travels 15.0 cm below its rest position."""
    result, smallest, caught = _fast(monkeypatch, 0.13)
    assert result.status == "pump_tagging"
    assert np.all(smallest < 0.0)  # in every cycle, the last one included
    # By how much the plunger would pass the valve: 2.0 cm.
    assert result.min_valve_spacing == smallest[-1] == pytest.approx(-0.0199, abs=0.0005)
    assert [w.category for w in caught] == [SimulationWarning]
    message = str(caught[0].message)
    assert "the plunger reaches the standing valve" in message
    assert f"would pass it by {-result.min_valve_spacing:.3g} m" in message
    assert "lacks that much valve spacing (dead_space)" in message
    # The pump as it is spaced cannot run like that: its stroke and its delivery have no
    # value. Those of the pump that was simulated are under names of their own.
    own = (result.pump_stroke, result.effective_pump_stroke)
    assert all(math.isnan(value) for value in (*own, result.pump_displacement, result.liquid_rate))
    # With no fluid left between its valves, the simulated pump takes in over its whole
    # stroke where its plunger rises once in a cycle, as here: the two are equal in the
    # cycle that repeats, and the run ends within a tolerance of it.
    assert result.respaced_effective_pump_stroke == pytest.approx(
        result.respaced_pump_stroke, rel=TOL
    )
    assert result.respaced_liquid_rate > 0.0
    assert not result.ok
    with pytest.raises(StatusError, match="RodPumpResult has the status 'pump_tagging'"):
        result.raise_for_status()
    # The cards and the envelope are complete: those of the pump spaced further apart.
    for values in (
        result.surface_position, result.surface_load, result.pump_position, result.pump_load,
        result.min_load, result.max_load, result.min_stress, result.max_stress,
    ):  # fmt: skip
        assert np.all(np.isfinite(values))


def test_distance_passed_does_not_depend_on_the_spacing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Below the tagging limit the plunger reaches the same depth, whatever the spacing.

    A pump that tags is simulated as the pump that just clears the standing valve, so
    the lowest point of the plunger (14.99 cm below its position at rest) and the cards
    are the same for 2 cm and for 13 cm between the valves, once the start-up of the
    runs has died out.
    """
    close, _, _ = _fast(monkeypatch, 0.02, cycles=40)
    wider, _, _ = _fast(monkeypatch, 0.13, cycles=40)
    assert close.status == wider.status == "pump_tagging"
    assert 0.02 - close.min_valve_spacing == pytest.approx(0.1499, abs=2e-4)
    assert 0.02 - close.min_valve_spacing == pytest.approx(0.13 - wider.min_valve_spacing, abs=1e-8)
    scale = float(np.ptp(close.surface_load))
    assert np.max(np.abs(close.surface_load - wider.surface_load)) < 1e-8 * scale


@pytest.mark.parametrize("tubing", [ANCHORED, FREE], ids=["anchored", "free"])
@pytest.mark.parametrize("name", FLUIDS)
def test_chamber_of_a_plunger_that_passes_the_standing_valve(
    name: str, tubing: Tubing, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Below the standing valve the chamber is empty and its bottom follows the plunger.

    The chamber keeps that bottom while the valves are closed and while it takes in
    fluid, and, in a pump that passes the valve in every cycle, with the travelling
    valve open above the standing valve as well: it is the chamber of the pump with the
    standing valve lower all through the cycle. Measured from its bottom it obeys the
    same laws as any chamber.
    """
    result, trace, _ = _fast_traced(monkeypatch, 0.02, fluid=FLUIDS[name], tubing=tubing)
    assert result.status == "pump_tagging"
    points = len(result.surface_load)
    spacing, pressure, charge, before = trace.last_cycle(points)
    bottom = np.asarray(trace.bottom[-points:])
    intake, discharge = trace.model.psuc, trace.model.pd
    closed = (pressure > intake) & (pressure < discharge)
    filling = pressure == intake
    emptying = pressure == discharge
    assert closed.sum() > 5
    assert filling.sum() > 30
    assert emptying.sum() > 30
    # The bottom is the standing valve or below it, and never above the plunger.
    assert np.all(bottom <= 0.0)
    assert np.all(spacing >= bottom)
    assert np.all(charge >= 0.0)
    # Travelling valve open: below the standing valve the bottom is the plunger and
    # the chamber is empty; above it the chamber keeps the bottom that the plunger gave
    # it, the lowest point of the cycle, and is full of fluid down to it.
    under, over = emptying & (spacing < 0.0), emptying & (spacing > 0.0)
    assert np.array_equal(bottom[under], spacing[under])
    assert np.all(charge[under] == 0.0)
    assert under.sum() > 3
    assert over.sum() > 30
    first = len(trace.spacing) - points + int(np.flatnonzero(over)[0])
    turn = min(trace.spacing[first - points : first])  # in the period before the valve opened
    assert turn < 0.0
    assert np.all(bottom[over] == turn)
    assert np.array_equal(charge[over], (spacing - bottom)[over])
    # The distance passed is the lowest point of that bottom, and of the plunger.
    assert result.min_valve_spacing == float(np.min(bottom)) == float(np.min(spacing))
    # Both valves closed: not a bit of the content changes, and it fills the chamber,
    # from its bottom to the plunger, at the pressure of the volume law.
    assert np.array_equal(charge[closed], before[closed])
    np.testing.assert_allclose(
        (spacing - bottom)[closed],
        charge[closed] * trace.relative_volume(pressure[closed]),
        rtol=1e-12,
        atol=1e-15,
    )
    # Check valves, as in any chamber.
    assert np.all(charge[filling] >= before[filling])
    assert np.all(charge[emptying] <= before[emptying])


def _started(
    patch: pytest.MonkeyPatch,
    *,
    gor: float,
    dead_space: float,
    strokes_per_minute: float,
    cycles: int,
    intake: float = 4.0e5,
    anchored: bool = True,
) -> tuple[RodPumpResult, Trace]:
    """A run of a given number of cycles from rest, 200 points in each, and its chamber."""
    return traced(
        patch,
        fluid=BlackOil(api=30.0, gas_sg=0.7, gor=gor, water_cut=0.3),
        pump=Pump(plunger_diameter=1.75 * IN, dead_space=dead_space),
        motion=SurfaceMotion(stroke_length=2.5, strokes_per_minute=strokes_per_minute),
        tubing=ANCHORED if anchored else FREE,
        intake_pressure=intake,
        points_per_cycle=200,
        cycles=cycles,
    )


@pytest.mark.parametrize(
    ("strokes_per_minute", "cycles", "excess"), [(14.0, 2, 9.2e-3), (12.0, 5, 0.9e-3)]
)
def test_cycle_that_does_not_repeat_can_take_in_more_than_its_stroke(
    strokes_per_minute: float, cycles: int, excess: float, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The strokes are those of a period of the polished rod, not of a stroke of the plunger.

    The stroke is the range of the plunger positions in the period, which runs from one
    bottom of the polished-rod stroke to the next, and the effective stroke is the fluid
    taken in during it. The plunger turns close to both ends of the period. A pump with
    no room between its valves is empty when it turns, and it takes in fluid from the
    first millimetre that its plunger rises.

    In a cycle that repeats, the period holds what the rises of the plunger in a cycle
    take in, wherever it is cut. In a cycle that does not, the plunger turns lower or
    higher, sooner or later than it did a period before, and the period can hold the
    start of the next upstroke besides the whole of its own, or an upstroke that starts
    below the lowest point of the period (where the plunger is when the period starts is
    not a point of it). The pump then takes in more fluid than its stroke sweeps: 9.2 mm
    and 0.9 mm more in these two runs (issue #214). Never more than its plunger rises in
    the period, all the rises added.
    """
    result, trace = _started(
        monkeypatch,
        gor=5.0,
        dead_space=0.25,
        strokes_per_minute=strokes_per_minute,
        cycles=cycles,
    )
    stroke, taken_in = result.respaced_pump_stroke, result.respaced_effective_pump_stroke
    assert result.status == "pump_tagging"
    assert taken_in - stroke == pytest.approx(excess, rel=0.15)
    assert taken_in <= trace.rises(200) * (1.0 + 1e-12)


# The examples: the first four take in more than their stroke (issue #214), and the
# last one more than its stroke and the distance that its plunger ends the cycle above
# where it started, a bound that does not hold either.
@settings(max_examples=40, deadline=None)
@example(gor=5.0, dead_space=0.25, strokes_per_minute=14.0, intake=4.0e5, anchored=True, cycles=2)
@example(gor=5.0, dead_space=0.25, strokes_per_minute=12.0, intake=4.0e5, anchored=True, cycles=5)
@example(
    gor=9.625, dead_space=0.125, strokes_per_minute=9.65625, intake=4.0e5, anchored=True, cycles=6
)
@example(
    gor=5.0, dead_space=0.0625, strokes_per_minute=13.125, intake=4.0e5, anchored=True, cycles=4
)
@example(
    gor=7.173153263895357,
    dead_space=0.13278059168328826,
    strokes_per_minute=11.904510089106022,
    intake=567428.276887058,
    anchored=True,
    cycles=6,
)
@given(
    gor=st.one_of(st.just(0.0), st.floats(5.0, 200.0)),
    dead_space=st.floats(0.002, 0.4),
    strokes_per_minute=st.floats(5.0, 14.0),
    intake=st.floats(4.0e5, 6.0e6),
    anchored=st.booleans(),
    cycles=st.integers(1, 6),
)
def test_tagging_is_reported_for_any_pump_whose_plunger_passes_the_valve(
    gor: float,
    dead_space: float,
    strokes_per_minute: float,
    intake: float,
    anchored: bool,
    cycles: int,
) -> None:
    """Whatever the pump and the number of cycles, the result is complete and consistent."""
    with pytest.MonkeyPatch.context() as patch:
        result, trace = _started(
            patch,
            gor=gor,
            dead_space=dead_space,
            strokes_per_minute=strokes_per_minute,
            cycles=cycles,
            intake=intake,
            anchored=anchored,
        )
    assert result.status in ("ok", "not_pumping", "pump_tagging")
    # Tagging is a plunger below the standing valve in the last cycle, and nothing else.
    assert (result.min_valve_spacing < 0.0) == (result.status == "pump_tagging")
    for values in (
        result.surface_load, result.pump_position, result.pump_load,
        result.min_load, result.max_load, result.min_effective_load,
    ):  # fmt: skip
        assert np.all(np.isfinite(values))
    assert np.all(result.min_load <= result.max_load)
    respaced = (
        result.respaced_pump_stroke,
        result.respaced_effective_pump_stroke,
        result.respaced_liquid_rate,
    )
    # A pump takes in fluid only while its plunger rises: no more than all the rises of
    # the cycle, added. That is not its stroke where the cycle does not repeat (see
    # test_cycle_that_does_not_repeat_can_take_in_more_than_its_stroke).
    assert trace.rises(200) * (1.0 + 1e-12) >= respaced[1] >= 0.0
    assert (respaced[2] > 0.0) == (respaced[1] > 0.0)
    if result.status == "pump_tagging":
        own = (result.pump_stroke, result.effective_pump_stroke)
        assert all(
            math.isnan(value) for value in (*own, result.pump_displacement, result.liquid_rate)
        )
    else:
        assert respaced == (result.pump_stroke, result.effective_pump_stroke, result.liquid_rate)
    # The chamber pressure stays between the intake and the discharge pressure.
    assert float(np.ptp(result.pump_load)) <= (DISCHARGE - intake) * PUMP.area * (1.0 + 1e-9)


@pytest.mark.parametrize("name", FLUIDS)
def test_tagging_run_is_the_run_of_the_pump_with_the_spacing_that_it_lacks(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the distance passed added to the spacing, the plunger just clears the valve.

    The contact of the plunger and the standing valve is not modelled: below the valve
    the chamber is empty and its bottom goes down with the plunger, and the chamber
    keeps that bottom until the plunger is below the valve again. That is the chamber
    of the same pump with the standing valve lower by the distance passed, so the run
    with that distance added to the spacing (and a micrometre more, to clear the
    valve) has the same cards, with or without gas in the pump.
    """
    kw = {"fluid": FLUIDS[name], "tubing": FREE, "cycles": 40}
    tagging, _, _ = _fast(monkeypatch, 0.13, **kw)
    assert tagging.status == "pump_tagging"
    lacking = -tagging.min_valve_spacing
    assert 0.005 < lacking < 0.2  # 1 cm without gas, 16 cm with 77 % of free gas
    spaced, _, caught = _fast(monkeypatch, 0.13 + lacking + 1e-6, **kw)
    assert spaced.status == "ok"
    assert [w for w in caught if issubclass(w.category, SimulationWarning)] == []
    assert spaced.min_valve_spacing == pytest.approx(1e-6, abs=5e-7)
    assert spaced.liquid_rate > 0.0
    scale = float(np.ptp(spaced.surface_load))
    for mine, theirs in (
        (tagging.surface_load, spaced.surface_load),
        (tagging.pump_load, spaced.pump_load),
        (tagging.min_load, spaced.min_load),
        (tagging.max_load, spaced.max_load),
    ):
        assert np.max(np.abs(mine - theirs)) < 1e-4 * scale
    assert np.max(np.abs(tagging.pump_position - spaced.pump_position)) < 1e-5


def test_tagging_run_in_anchored_tubing_is_that_pump_too(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """In anchored tubing the plunger of a tagging run is held exactly at rest on its chamber.

    While the damping was chosen by the direction of the plunger, that run kept the
    damping of the downstroke during the load pick-up, the pump with the spacing added
    (whose plunger creeps up on the liquid left between the valves) had that of the
    upstroke, and the two differed by 0.2 % of the load range (issue #127).
    """
    tagging, _, _ = _fast(monkeypatch, 0.13, cycles=40)
    assert tagging.status == "pump_tagging"
    lacking = -tagging.min_valve_spacing
    spaced, _, _ = _fast(monkeypatch, 0.13 + lacking + 1e-6, cycles=40)
    assert spaced.status == "ok"
    assert spaced.min_valve_spacing == pytest.approx(1e-6, abs=5e-7)
    scale = float(np.ptp(spaced.surface_load))
    assert np.max(np.abs(tagging.surface_load - spaced.surface_load)) < 1e-5 * scale
    assert tagging.peak_polished_rod_load == pytest.approx(spaced.peak_polished_rod_load, rel=1e-6)


def _well_493(
    monkeypatch: pytest.MonkeyPatch, dead_space: float, cycles: int
) -> tuple[RodPumpResult, Trace]:
    """The well of issue #493, one of 4,000 drawn at random, and its chamber."""
    trace = recording(monkeypatch)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        result = simulate(
            RodString(
                (RodSection(length=2270.0568838072545, diameter=0.875 * IN),),
                polished_rod_diameter=1.25 * IN,
            ),
            Tubing(inner_diameter=1.995 * IN, outer_diameter=2.375 * IN, anchored=True),
            Pump(
                plunger_diameter=1.5 * IN,
                dead_space=dead_space,
                gas_separation_efficiency=0.6845293643429363,
            ),
            SurfaceMotion(stroke_length=2.345427829906127, strokes_per_minute=10.198205953240524),
            BlackOil(
                api=22.896466760544918,
                gas_sg=0.6666012906746425,
                gor=74.93437595865655,
                water_cut=0.0946741402098138,
            ),
            intake_pressure=1442651.7996960182,
            wellhead_pressure=2142184.0239784815,
            discharge_pressure=18717778.838441186,
            pump_temperature=327.0649325775464,
            surface_temperature=293.78096988343316,
            damping_viscosity=0.009505510113934636,
            cycles=cycles,
        )
    return result, trace


def test_tagging_run_whose_valve_closes_twice_is_that_pump_too(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A valve that closes again above the standing valve closes on the chamber of that pump.

    The travelling valve of this pump closes twice in a cycle: where the plunger turns,
    below the standing valve, and once before that, above the valve, where the plunger
    is held for an instant on its way down. The pump with the standing valve lower has
    its whole chamber under the plunger at that first closing. While the chamber of the
    run that tags had the valve for a bottom again as soon as the travelling valve was
    open above it, the first closing found a shorter chamber: the loads of the two runs
    were 8.6 % of their range apart, and the pump that should just clear its valve had
    7.6 mm to spare (issue #493). This pump has free gas, and its cards follow the room
    between its valves closely: the spacing added is the distance passed and nothing
    more, and after 60 cycles the pump with it is within a hundredth of a micrometre
    of its valve.
    """
    dead_space = 0.06359708401744493
    tagging, trace = _well_493(monkeypatch, dead_space, 60)
    assert tagging.status == "pump_tagging"
    points = len(tagging.surface_load)
    spacing = np.asarray(trace.spacing[-points:])
    bottom = np.asarray(trace.bottom[-points:])
    valve = np.asarray(trace.valve[-points - 1 :])
    closes = valve[:-1] & ~valve[1:]
    assert closes.sum() == 2
    assert (closes & (spacing > 0.0) & (bottom < 0.0)).sum() == 1
    assert (closes & (spacing < 0.0)).sum() == 1
    lacking = -tagging.min_valve_spacing
    assert 0.2 < lacking < 0.5
    spaced, _ = _well_493(monkeypatch, dead_space + lacking, 60)
    assert spaced.min_valve_spacing == pytest.approx(0.0, abs=1e-6)
    scale = float(np.ptp(spaced.surface_load))
    for mine, theirs in (
        (tagging.surface_load, spaced.surface_load),
        (tagging.pump_load, spaced.pump_load),
        (tagging.min_load, spaced.min_load),
        (tagging.max_load, spaced.max_load),
    ):
        assert np.max(np.abs(mine - theirs)) < 1e-5 * scale
    assert np.max(np.abs(tagging.pump_position - spaced.pump_position)) < 1e-6
    assert tagging.respaced_liquid_rate == pytest.approx(spaced.respaced_liquid_rate, rel=1e-6)


def test_start_up_that_passes_the_standing_valve_leaves_the_pump_its_own_chamber(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A run whose first cycles pass the valve, and whose later ones do not, ends as without them.

    15.5 cm between the valves, under a plunger that travels 15.0 cm below its position
    at rest in the periodic cycle: the first three cycles of the run pass the valve, by
    up to 2.3 cm, and the cycles after them clear it. With the travelling valve open
    above the standing valve the chamber keeps the bottom that the third cycle left,
    7.0 mm below the valve, until the valve closes in the fourth, with the plunger
    2.0 mm above the standing valve. The plunger turns there: the chamber is the one
    between the valves from that step on, and the run ends as that of a pump that does
    not tag.
    """
    result, trace, caught = _fast_traced(monkeypatch, 0.155)
    points = len(result.surface_load)
    spacing = np.asarray(trace.spacing).reshape(-1, points)
    bottom = np.asarray(trace.bottom).reshape(-1, points)
    valve = np.asarray(trace.valve).reshape(-1, points)
    smallest = spacing.min(axis=1)
    assert np.all(smallest[:3] < 0.0)
    assert float(np.min(smallest[:3])) == pytest.approx(-0.023, abs=0.003)
    assert np.all(smallest[3:] > 0.0)
    assert smallest[2] == pytest.approx(-7.0e-3, abs=1e-4)
    # The step of the fourth cycle that closes the valve.
    closing = int(np.flatnonzero(~valve[3])[0])
    assert 0 < closing < 20
    assert np.all(bottom[3, :closing] == smallest[2])
    assert spacing[3, closing - 1] == pytest.approx(2.015e-3, abs=1e-5)
    assert np.all(bottom[3, closing:] == 0.0)
    assert np.all(bottom[4:] == 0.0)
    assert len(smallest) > 6
    assert result.status == "ok"
    assert caught == []
    assert result.min_valve_spacing == smallest[-1]
    # Tagging is judged on the plunger of the last cycle, not on a bottom that the
    # chamber kept: with four cycles asked for, the run ends in the cycle that starts
    # with the bottom of the third, and its plunger clears the valve.
    result, trace, caught = _fast_traced(monkeypatch, 0.155, cycles=4)
    assert min(trace.bottom[-points:]) == smallest[2] < 0.0
    assert result.status == "ok"
    assert result.min_valve_spacing == smallest[3] > 0.0
    assert [w.category for w in caught] == [ConvergenceWarning]
    # What the chamber held below the standing valve leaves it where the plunger turns,
    # and the count of the cycle has it: the 7.0 mm that the third cycle passed.
    held, charge = (np.asarray(values[-points:]) for values in (trace.before, trace.charge))
    assert (held - charge)[closing] == pytest.approx(-smallest[2], rel=1e-9)
    leaving = held > charge
    assert trace.model.discharged == pytest.approx(float(np.sum((held - charge)[leaving])))


def test_valve_that_closes_where_the_plunger_turns_closes_on_the_standing_valve(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A plunger that turns above the standing valve leaves nothing below it.

    A pump with free gas, whose plunger passes its standing valve by 3.2 mm in the
    periodic cycle. The run from rest reaches lower at first: its first cycle passes the
    valve by 16.7 mm, and the second turns 6.1 mm above it. With the travelling valve
    open the chamber has kept the bottom of the first cycle, and where the valve closes
    the model marches a copy of itself ahead: the standing valve of the copy opens
    before its plunger is below it, so the plunger turns here, and the valve closes on
    the chamber between the valves, on 6.1 mm of fluid and not on 22.8 mm. The same
    happens once more, in the fourth cycle, and the run is periodic after twelve.

    Were the valve to close there on the bottom that the chamber kept, the fluid left
    under the plunger would take up the fluid load more slowly, the next cycle would
    reach lower and empty the chamber, and the one after it would turn high again: the
    run took turns for a hundred cycles between a cycle that passes the valve by
    11.9 mm and one that turns 1.9 mm above it. That was the first form of the change
    for issue #493, and it is the reason for the copy.
    """
    trace = recording(monkeypatch)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = simulate(
            RodString(
                (
                    RodSection(length=900.0, diameter=1.0 * IN),
                    RodSection(length=200.0, diameter=0.875 * IN),
                    RodSection(length=550.0, diameter=0.75 * IN),
                ),
                polished_rod_diameter=1.5 * IN,
            ),
            Tubing(inner_diameter=2.992 * IN, outer_diameter=3.5 * IN, anchored=True),
            Pump(plunger_diameter=1.75 * IN, dead_space=0.145, gas_separation_efficiency=0.2),
            SurfaceMotion(stroke_length=3.7, strokes_per_minute=6.7),
            BlackOil(api=38.0, gas_sg=0.79, gor=140.0, water_cut=0.57),
            intake_pressure=8.8e5,
            wellhead_pressure=9.2e5,
            discharge_pressure=1.71e7,
            pump_temperature=350.0,
            surface_temperature=300.0,
            damping_viscosity=0.004,
        )
    assert result.status == "pump_tagging"
    assert ConvergenceWarning not in [w.category for w in caught]
    points = len(result.surface_load)
    assert len(trace.spacing) == 12 * points
    assert result.min_valve_spacing == pytest.approx(-3.22e-3, abs=2e-5)
    spacing, bottom, charge, held = (
        np.asarray(values) for values in (trace.spacing, trace.bottom, trace.charge, trace.before)
    )
    valve = np.asarray(trace.valve)
    # The steps that close the valve above the standing valve, over a bottom below it.
    closes = np.flatnonzero(valve[:-1] & ~valve[1:]) + 1
    turns = [k for k in closes.tolist() if bottom[k - 1] < 0.0 < spacing[k - 1]]
    assert [k // points for k in turns] == [1, 3]
    for k, full in zip(turns, (22.8e-3, 12.0e-3), strict=True):
        assert held[k] == pytest.approx(full, abs=1e-4)  # the chamber, full down to its bottom
        assert bottom[k] == 0.0
        assert charge[k] == held[k] + bottom[k - 1]  # what was above the standing valve
        assert charge[k] == pytest.approx(spacing[k - 1], rel=1e-9)
    assert charge[turns[0]] == pytest.approx(6.1e-3, abs=1e-4)
    # Every cycle after those passes the valve, and less from one to the next.
    assert np.all(spacing.reshape(12, points)[4:].min(axis=1) < 0.0)


def _well_2201(monkeypatch: pytest.MonkeyPatch, cycles: int) -> tuple[RodPumpResult, Trace]:
    """Another of the 4,000 wells, its numbers to four digits: a pump without gas that tags.

    Its travelling valve closes twice at the top of the stroke, 3.7 m above the standing
    valve, besides where the plunger turns.
    """
    trace = recording(monkeypatch)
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
            cycles=cycles,
        )
    return result, trace


@pytest.mark.parametrize(("well", "cycles", "reach"), [("issue", 12, 190), ("top", 8, 435)])
def test_copy_that_is_marched_ahead_takes_the_steps_that_the_model_then_takes(
    well: str, cycles: int, reach: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Where the copy finds the plunger below the standing valve, the model follows it.

    Two pumps that tag. The valve of the well of issue #493 closes for an instant
    0.56 m above the standing valve in every cycle; that of the other closes twice at
    the top of the stroke, 3.7 m above it. At the first closing of a descent the model
    marches a copy of itself ahead, the copy goes on below the standing valve, and the
    chamber keeps its bottom. The steps of the copy are then those that the model takes
    after it, to the last bit: the same polished-rod positions go in, and the same
    plunger and chamber come out. The positions are those of the cycle and then, for the
    second pump, those of the next one: its plunger is below the standing valve after
    the period ends.
    """
    State = tuple[float, float, float, bool, tuple[float, ...]]
    own: list[State] = []
    copies: list[tuple[int, list[State]]] = []
    found: list[bool] = []
    step, march = MODEL.step, MODEL._goes_on_below

    def step_of_the_model(model: Any, *positions: float) -> None:
        step(model, *positions)
        own.append((model.stv, model.pb, model.floor, model.valve_open, positions))

    def step_of_a_copy(model: Any, *positions: float) -> None:
        step(model, *positions)
        copies[-1][1].append((model.stv, model.pb, model.floor, model.valve_open, positions))

    def marched(model: Any, path: np.ndarray) -> bool:
        copies.append((len(own), []))  # the step that the model is taking, and those of the copy
        found.append(march(model, path))
        return found[-1]

    monkeypatch.setattr(MODEL, "step", step_of_the_model)
    monkeypatch.setattr(MODEL, "_goes_on_below", marched)
    monkeypatch.setattr(simulator, "_STEP", step_of_a_copy)
    if well == "issue":
        tagging, trace = _well_493(monkeypatch, 0.06359708401744493, cycles)
    else:
        tagging, trace = _well_2201(monkeypatch, cycles)
    assert tagging.status == "pump_tagging"
    points = len(tagging.surface_load)
    # One copy in every cycle after the first, whatever the closings of the valve in it.
    assert len(found) == cycles - 1
    assert all(found)
    valve = np.asarray(trace.valve)
    closings = int(np.sum(valve[:-1] & ~valve[1:]))
    assert closings >= (3 * cycles - 4 if well == "top" else 2 * cycles - 1)
    for first, steps in copies:
        assert len(steps) == pytest.approx(reach, abs=15)
        assert (first % points + len(steps) > points) == (well == "top")
        assert steps[-1][0] < 0.0  # the copy stops below the standing valve
        assert all(spacing > 0.0 for spacing, *_ in steps[:-1])
        taken = own[first : first + len(steps)]
        assert taken == steps[: len(taken)]
        assert len(taken) > 10


# The examples: a pump whose valve closes in its second cycle 39 cm above the standing
# valve, twenty steps before the plunger passes the valve, on the bottom that the chamber
# kept; and a start-up that passes the valve in its first two cycles, turns 47 mm above
# it in the third, and leaves the pump its own chamber.
@settings(max_examples=40, deadline=None)
@example(gor=20.0, dead_space=0.05, strokes_per_minute=10.0, intake=4.0e5, anchored=False, cycles=6)
@example(gor=0.0, dead_space=0.2, strokes_per_minute=12.0, intake=4.0e5, anchored=False, cycles=6)
@given(
    gor=st.one_of(st.just(0.0), st.floats(5.0, 200.0)),
    dead_space=st.floats(0.002, 0.4),
    strokes_per_minute=st.floats(5.0, 14.0),
    intake=st.floats(4.0e5, 6.0e6),
    anchored=st.booleans(),
    cycles=st.integers(1, 6),
)
def test_bottom_of_the_chamber_is_where_its_rule_puts_it_for_any_pump(
    gor: float,
    dead_space: float,
    strokes_per_minute: float,
    intake: float,
    anchored: bool,
    cycles: int,
) -> None:
    """Whatever the pump and the number of cycles: the bottom of the chamber after each step.

    With the travelling valve open, the bottom is the plunger where that is at the
    standing valve or below it, and the chamber is empty. Above the standing valve the
    chamber keeps the bottom that it has, and is full from it to the plunger. With the
    valve closed the chamber keeps its bottom as well, but for one step: the one that
    closes the valve above the standing valve where the plunger turns. There the bottom
    is the valve from that step on, and the chamber holds what was above the valve.
    Where the valve closes above the standing valve and the chamber keeps its bottom,
    the plunger is below the standing valve before the standing valve opens.
    """
    with pytest.MonkeyPatch.context() as patch:
        result, trace = _started(
            patch,
            gor=gor,
            dead_space=dead_space,
            strokes_per_minute=strokes_per_minute,
            cycles=cycles,
            intake=intake,
            anchored=anchored,
        )
    spacing, bottom, charge, held, pressure = (
        np.asarray(values)
        for values in (trace.spacing, trace.bottom, trace.charge, trace.before, trace.pressure)
    )
    is_open = np.asarray(trace.valve)
    before = np.concatenate([[0.0], bottom[:-1]])
    assert np.all(bottom <= np.minimum(spacing, 0.0))
    under, over = is_open & (spacing <= 0.0), is_open & (spacing > 0.0)
    assert np.array_equal(bottom[under], spacing[under])
    assert np.all(charge[under] == 0.0)
    assert np.array_equal(bottom[over], before[over])
    assert np.array_equal(charge[over], (spacing - bottom)[over])
    # The steps that close the valve above the standing valve, over a bottom below it.
    closes = np.zeros(len(spacing), dtype=bool)
    closes[1:] = over[:-1] & ~is_open[1:] & (bottom[:-1] < 0.0)
    turns = closes & (bottom != before)
    assert np.array_equal(bottom[~is_open & ~turns], before[~is_open & ~turns])
    assert np.all(bottom[turns] == 0.0)
    assert np.array_equal(charge[turns], (held + before)[turns])
    taking_in = ~is_open & (pressure == trace.model.psuc)
    for k in np.flatnonzero(closes & ~turns):
        ends = np.flatnonzero((spacing[k:] < 0.0) | taking_in[k:])
        if len(ends):  # the run goes that far
            assert spacing[k + ends[0]] < 0.0
    # A plunger below the standing valve in the last cycle is a pump that tags.
    if np.min(spacing[-200:]) < 0.0:
        assert result.status == "pump_tagging"
        assert result.min_valve_spacing <= float(np.min(spacing[-200:]))


# --------------------------------------------------------------------------- #
# When the default run stops
# --------------------------------------------------------------------------- #
TOL = simulator._PERIODIC_TOL
WINDOW = simulator._PERIODIC_CYCLES + 1  # changes that the run keeps: one more than their ratios


def test_stop_rule_on_changes_that_shrink_by_a_constant_ratio() -> None:
    """The run stops when the cycles to come, together, would change less than the tolerance.

    Changes ``d, d r, d r², ...`` leave ``d r / (1 − r)`` to come after the first.
    """
    is_periodic = simulator._is_periodic
    # Fast settling (each change a quarter of the one before): the change itself decides.
    assert not is_periodic([4.04 * TOL, 1.01 * TOL])
    assert is_periodic([3.96 * TOL, 0.99 * TOL])
    # Slow settling (1 % less each cycle): 99 times the change is still to come.
    assert not is_periodic([0.5 * TOL / 0.99, 0.5 * TOL])
    assert not is_periodic([0.0102 * TOL / 0.99, 0.0102 * TOL])
    # A change that does not shrink says nothing about what is to come ...
    assert not is_periodic([0.5 * TOL, 0.5 * TOL])
    assert not is_periodic([0.4 * TOL, 0.5 * TOL])
    # ... unless it is a hundred times below the tolerance.
    assert is_periodic([0.005 * TOL, 0.01 * TOL])
    assert is_periodic([0.0, 0.0])
    # The second cycle has one change and no ratio: a small first difference is enough.
    assert is_periodic([0.5 * TOL])
    assert not is_periodic([1.5 * TOL])


def test_stop_rule_takes_the_slowest_ratio_of_the_last_cycles() -> None:
    """One change far below the trend does not end a run (issue #153).

    These are the changes of cycles 12 to 23 of the pump of ``_near_gas_lock`` with
    26.5 cm between the valves. Each is 0.76 to 0.82 of the one before it, but that of
    cycle 17, which is 0.57 of it. That ratio alone leaves 0.09 % to come, where 0.27 %
    of the stroke were still to come.
    """
    changes = [
        3.522e-3, 2.687e-3, 2.048e-3, 1.573e-3, 1.215e-3, 6.918e-4,
        5.678e-4, 4.461e-4, 3.540e-4, 2.810e-4, 2.227e-4, 1.762e-4,
    ]  # fmt: skip
    is_periodic = simulator._is_periodic
    assert is_periodic(changes[4:6])  # cycle 17 on the ratio of its change alone
    stops = [
        cycle
        for cycle, last in enumerate(range(len(changes)), start=12)
        if is_periodic(changes[max(last + 1 - WINDOW, 0) : last + 1])
    ]
    assert stops == [23]
    # With its last ratio, 0.79, cycle 23 has 0.07 % to come.
    assert changes[-1] * 0.79 / 0.21 == pytest.approx(6.6e-4, rel=0.01)

    # A change above the trend is followed by one that seems to shrink fast: the surface
    # loads of a cycle differ by twice the trend where a steep part of the card moves
    # by a time step. The changes here shrink by 10 % a cycle, so that nine times the
    # last one is still to come.
    even = [2.0 * 0.9**cycle * TOL for cycle in range(14)]
    spiked = [*even[:8], 2.0 * even[8], *even[9:]]
    assert is_periodic(spiked[8:10])  # on the ratio after the spike alone: 0.45
    for last in range(len(spiked)):
        window = slice(max(last + 1 - WINDOW, 0), last + 1)
        assert not is_periodic(spiked[window])
        assert not is_periodic(even[window])


_changes = st.lists(st.floats(0.0, 3.0 * TOL), min_size=1, max_size=WINDOW + 2)


@given(changes=_changes)
def test_stop_rule_bounds_what_is_left(changes: list[float]) -> None:
    """Where the rule lets a run stop, the slowest of its ratios adds no more than the tolerance."""
    if not simulator._is_periodic(changes):
        return
    last = changes[-1]
    assert last <= TOL
    if last > 1e-2 * TOL:
        ratios = [after / before for before, after in itertools.pairwise(changes)]
        slowest = max(ratios, default=0.0)
        assert slowest < 1.0
        assert last * slowest / (1.0 - slowest) <= TOL * (1.0 + 1e-12)


def test_stop_rule_on_a_run_that_goes_between_two_cycles() -> None:
    """A run whose cycles repeat every other time has nothing left to change (issue #216).

    Its changes from one cycle to the next do not shrink, and never end it. Its changes
    over two cycles are judged as those over one are, once its two cycles are within the
    tolerance of each other, for as long as each cycle is nearer to the one two before
    it than to the one before it.
    """
    is_periodic = simulator._is_periodic
    turns = [0.6 * TOL] * WINDOW
    assert not is_periodic(turns)
    assert not is_periodic(turns, [])
    # Each cycle is the one two before it, to rounding or not at all.
    assert is_periodic(turns, [1e-13] * WINDOW)
    assert is_periodic(turns, [0.0, 0.0])
    assert not is_periodic(turns, [0.5 * TOL, 0.5 * TOL])
    assert not is_periodic(turns, [0.4 * TOL, 0.5 * TOL])
    # Two cycles that come closer every other time: what is to come has to be small ...
    assert is_periodic(turns, [0.4 * TOL, 0.1 * TOL])
    assert not is_periodic(turns, [0.5 * TOL / 0.99, 0.5 * TOL])
    assert is_periodic([TOL] * WINDOW, [0.9 * TOL, 0.57 * TOL])  # 0.57 · 0.63 / 0.37 = 0.98
    assert not is_periodic([TOL] * WINDOW, [0.9 * TOL, 0.58 * TOL])  # 0.58 · 0.64 / 0.36 = 1.05
    # ... and one change over two cycles does not say that it shrinks.
    assert not is_periodic(turns, [0.0])
    assert not is_periodic(turns, [0.1 * TOL])
    # The two cycles are no further apart than the tolerance.
    assert is_periodic([TOL] * WINDOW, [0.0, 0.0])
    assert not is_periodic([1.01 * TOL] * WINDOW, [0.0, 0.0])
    assert not is_periodic([0.6 * TOL, 1.01 * TOL], [0.0, 0.0])
    # Every cycle is nearer to the one two before it than to the one before it: the last
    # one alone does not show a run that takes turns.
    assert is_periodic(turns, [0.59 * TOL, 0.0])
    assert not is_periodic(turns, [0.6 * TOL, 0.0])
    assert not is_periodic(turns, [3.96 * TOL, 0.99 * TOL, 0.0])
    assert not is_periodic([TOL, 0.4 * TOL, 0.6 * TOL, 0.6 * TOL], [0.5 * TOL, 0.1 * TOL, 0.0])


def test_stop_rule_leaves_a_run_from_one_side_to_its_own_changes() -> None:
    """The changes over two cycles of a drifting run can shrink fast while it is far away.

    Cycles 3 to 8, to four digits, of a pump with free gas whose dead space is a
    thousandth above the one at which a run of 60 cycles first tags (a well of the
    sample of issue #216). Its changes over two cycles pass the two conditions at cycle
    8, with that cycle within the tolerance of the one before it. The run is then 4.7
    tolerances from its cycle, cycle 9 changes by 1.9 of them, and the changes from
    cycle to cycle end it at cycle 16, 0.2 away. No cycle before the eighth is nearer to
    the one two before it than to the one before it.
    """
    changes = [7.193e-2, 2.890e-2, 8.385e-3, 3.309e-3, 1.037e-3, 9.422e-4]
    over_two = [2.145e-1, 5.602e-2, 2.338e-2, 6.095e-3, 2.619e-3, 9.011e-4]
    assert changes[-1] <= TOL
    assert simulator._settles(over_two)
    assert not simulator._settles(changes)
    assert not simulator._is_periodic(changes, over_two)
    nearer = [two < one for one, two in zip(changes, over_two, strict=True)]
    assert nearer == [False, False, False, False, False, True]


_changes_over_two = st.lists(st.floats(0.0, 3.0 * TOL), max_size=WINDOW + 2)


@given(changes=_changes, over_two=_changes_over_two)
def test_changes_over_two_cycles_end_a_run_only_within_the_tolerance(
    changes: list[float], over_two: list[float]
) -> None:
    """They add one way for a run to stop, and take none away.

    A run that stops on them has its last two cycles within the tolerance of each other,
    and two changes over two cycles or more, which pass the rule taken alone and are
    each smaller than the change of the same cycle from the one before it.
    """
    alone = simulator._is_periodic(changes)
    stops = simulator._is_periodic(changes, over_two)
    if alone:
        assert stops
    assert simulator._is_periodic(changes, over_two[:1]) == alone
    if stops and not alone:
        assert changes[-1] <= TOL
        assert len(over_two) > 1
        assert simulator._is_periodic(over_two)
        assert all(two < one for one, two in zip(changes[::-1], over_two[::-1], strict=False))


@given(
    changes=st.lists(st.floats(1e-9, TOL), min_size=2, max_size=WINDOW),
    parts=st.lists(st.floats(0.0, 0.999), min_size=WINDOW, max_size=WINDOW),
    other=st.none() | st.tuples(st.integers(0, WINDOW - 2), st.floats(1.0, 4.0)),
)
@example(changes=[0.6 * TOL] * WINDOW, parts=[0.0] * WINDOW, other=None)
@example(changes=[0.6 * TOL] * WINDOW, parts=[0.5] * WINDOW, other=None)
@example(changes=[0.6 * TOL] * WINDOW, parts=[0.0] * WINDOW, other=(WINDOW - 2, 1.0))
@example(changes=[0.6 * TOL] * WINDOW, parts=[0.0] * WINDOW, other=(0, 1.0))
def test_run_seen_to_take_turns_is_judged_by_its_changes_over_two_cycles(
    changes: list[float], parts: list[float], other: tuple[int, float] | None
) -> None:
    """With every cycle nearer to the one two before it, those changes decide. Not otherwise.

    The last cycle is within the tolerance of the one before it. ``parts`` gives the
    change of each cycle over two as a part of its change over one, for all the cycles
    but the first, and ``other`` one cycle that is not nearer to the one two before it.
    """
    over_two = [part * one for part, one in zip(parts, changes[1:], strict=False)]
    if other is not None and other[0] < len(over_two):
        over_two[other[0]] = other[1] * changes[1 + other[0]]
    alone = simulator._is_periodic(changes)
    stops = simulator._is_periodic(changes, over_two)
    takes_turns = all(two < one for one, two in zip(changes[1:], over_two, strict=True))
    assert takes_turns == (other is None or other[0] >= len(over_two))
    if takes_turns and len(over_two) > 1:
        assert stops == (alone or simulator._settles(over_two))
    else:
        assert stops == alone


@given(
    first=st.floats(1e-6, 1.0),
    ratio=st.floats(0.01, 1.0),
    count=st.integers(4, WINDOW + 3),
)
@example(first=0.6 * TOL, ratio=1.0, count=4)
@example(first=1.0, ratio=0.75, count=28)
def test_run_that_closes_in_from_both_sides_stops_when_two_cycles_tell(
    first: float, ratio: float, count: int
) -> None:
    """Cycles ``a (−r)ⁿ`` around the one that they are heading for, zero.

    The last change is ``c = a rⁿ⁻¹ (1 + r)`` and the last one over two cycles
    ``d = c (1 − r) / r``, which leaves ``d r / (1 − r) = c`` to come by the rule. Taken
    by its changes from cycle to cycle, the run would have ``c r / (1 − r)`` to come: 99
    times its change with 1 % less each cycle, and no end with ``r = 1``. It is
    ``c r / (1 + r)`` from where it is heading, half its change at most. So it stops when
    both ``c`` and ``d`` are within the tolerance, and no later than by its changes from
    cycle to cycle.
    """
    cycles = [first * (-ratio) ** n for n in range(count)]
    changes = [abs(b - a) for a, b in itertools.pairwise(cycles)][-WINDOW:]
    over_two = [abs(c - a) for a, c in zip(cycles, cycles[2:], strict=False)][-WINDOW:]
    last, two = changes[-1], over_two[-1]
    assume(abs(last / TOL - 1.0) > 1e-4 and abs(two / TOL - 1.0) > 1e-4)
    alone = simulator._is_periodic(changes)
    expected = alone or (last <= TOL and two <= TOL)
    assert simulator._is_periodic(changes, over_two) == expected
    if expected:
        assert abs(cycles[-1]) <= 0.5 * TOL * (1.0 + 1e-9)


@given(changes=_changes)
def test_more_cycles_to_look_back_on_never_end_a_run_sooner(changes: list[float]) -> None:
    """A run that may stop on the changes of its last cycles may stop on fewer of them."""
    if simulator._is_periodic(changes):
        assert all(simulator._is_periodic(changes[first:]) for first in range(len(changes)))


@given(
    first=st.floats(1e-6, 1.0),
    ratio=st.floats(0.01, 0.99),
    count=st.integers(1, WINDOW),
)
def test_run_that_settles_evenly_stops_where_two_changes_tell(
    first: float, ratio: float, count: int
) -> None:
    """Changes in a constant ratio: looking back on more of them changes nothing."""
    changes = [first * ratio**cycle for cycle in range(count)]
    last = changes[-1]
    left = last * ratio / (1.0 - ratio) if count > 1 else 0.0
    assume(abs(last / TOL - 1.0) > 1e-9 and abs(left / TOL - 1.0) > 1e-9)
    assume(abs(last / (1e-2 * TOL) - 1.0) > 1e-9)
    expected = last <= 1e-2 * TOL or (last <= TOL and left <= TOL)
    assert simulator._is_periodic(changes) == expected


class _DriftingSpacing:
    """A stand-in for the rod model: every cycle is the same but for the valve spacing."""

    tab_w = (1.0,)
    floor = u_pump = pump_load = 0.0
    kept = False

    def __init__(self, drift: float) -> None:
        self.drift = drift  # of the valve spacing, m per cycle
        self.spacing = 1.0
        self.admitted = self.discharged = 0.0
        self.stv = self.surface_load = 0.0

    def reset_extremes(self) -> None:
        self.spacing -= self.drift  # called at the start of each cycle

    def step(self, _before: float, position: float, _after: float) -> None:
        self.stv = self.spacing + position
        self.surface_load = 1.0e4 * position

    def track_extremes(self) -> None:
        pass


def test_run_goes_on_while_the_valve_spacing_still_changes() -> None:
    """The smallest valve spacing is compared for a plunger that stays clear of the valve.

    It was compared only below the standing valve, where it is the lowest point that the
    plunger reached: for a plunger above the valve the run compared zero with zero.
    """
    points = 60  # the run measures the stroke on the positions of its time steps
    positions = [MOTION.position(2.0 * math.pi * k / points) for k in range(points)]
    drifting = _DriftingSpacing(0.5 * TOL * float(np.ptp(positions)))
    run = simulator._run_cycles(cast(Any, drifting), MOTION, points, 3, 12, adaptive=True)
    assert (run.cycle, run.settled) == (12, False)
    assert run.change == pytest.approx(0.5 * TOL, rel=1e-9)
    lowest = 1.0 - 12 * drifting.drift + min(positions)
    assert run.min_valve_spacing == pytest.approx(lowest, rel=1e-12)
    # Without the drift the cycles are all the same: the run stops as soon as it may.
    still = cast(Any, _DriftingSpacing(0.0))
    run = simulator._run_cycles(still, MOTION, points, 3, 12, adaptive=True)
    assert (run.cycle, run.settled, run.change) == (3, True, 0.0)


class _TakingTurns(_DriftingSpacing):
    """Every other cycle differs, in one of the three things that the run compares.

    ``apart`` is the difference between the two cycles in the measure of the stop rule,
    and ``drift`` what the same thing changes by from each cycle to the next.
    """

    tab_w = (2.0,)  # the fluid taken in counts twice: as plunger travel at the intake pressure

    def __init__(self, what: str, apart: float, drift: float, stroke: float) -> None:
        super().__init__(0.0)
        self.what, self.apart, self.adrift, self.stroke = what, apart, drift, stroke
        self.cycle = 0
        self.extra = 0.0

    def reset_extremes(self) -> None:
        self.cycle += 1
        self.extra = (self.apart * (self.cycle % 2) + self.adrift * self.cycle) * self.stroke

    def step(self, _before: float, position: float, _after: float) -> None:
        self.stv = 1.0 + position - (self.extra if self.what == "spacing" else 0.0)
        self.surface_load = 1.0e4 * (position + (self.extra if self.what == "loads" else 0.0))
        self.admitted = 1.0 + (self.extra / self.tab_w[0] if self.what == "fluid" else 0.0)


@pytest.mark.parametrize("what", ["loads", "fluid", "spacing"])
def test_run_that_goes_between_two_cycles_stops(what: str) -> None:
    """The run reads each of the three things two cycles back, and stops at its fourth cycle.

    By then it has two changes over two cycles, both nothing. Its changes from each cycle
    to the next stay at 0.6 of the tolerance.
    """
    points = 60
    stroke = float(np.ptp([MOTION.position(2.0 * math.pi * k / points) for k in range(points)]))

    def cycles(apart: float, drift: float = 0.0) -> tuple[int, bool, float]:
        model = cast(Any, _TakingTurns(what, apart * TOL, drift * TOL, stroke))
        run = simulator._run_cycles(model, MOTION, points, 3, 12, adaptive=True)
        return run.cycle, run.settled, run.change / TOL

    cycle, settled, change = cycles(0.6)
    assert (cycle, settled) == (4, True)
    assert change == pytest.approx(0.6, rel=1e-9)
    # Two cycles further apart than the tolerance are not one result.
    cycle, settled, change = cycles(1.2)
    assert (cycle, settled) == (12, False)
    assert change == pytest.approx(1.2, rel=1e-9)
    # A run that also drifts goes on while what it changes over two cycles does not
    # shrink: here by 0.012 of the tolerance, where 0.01 would end it ...
    cycle, settled, change = cycles(0.6, drift=0.006)
    assert (cycle, settled) == (12, False)
    assert change == pytest.approx(0.6 - 0.006, rel=1e-6)  # the drift is towards the other cycle
    # ... and here by 0.008 of it.
    assert cycles(0.6, drift=0.004)[:2] == (4, True)


def test_well_that_goes_between_two_cycles_is_periodic() -> None:
    """A tagging pump whose default run took its 100 cycles and warned (issue #216).

    2,026 m of rods in 0.043 Pa·s of oil, a 2¼ in plunger that passes the standing valve
    by 171 mm, 1,531 time steps per cycle. At the top of the stroke the chamber is full
    of liquid, and the plunger is all but held while the rods above it, which move at up
    to 1.1 m/s, pass the fluid load to the tubing; then the travelling valve opens. In
    every other cycle it opens for an instant three steps before, and the rod-fluid
    damping, which follows the valve, is the other one for that long. The two cycles are
    0.064 % of the load range apart, and they leave the bottom of the chamber 0.125 mm
    apart. The run now ends after 14 cycles, within the tolerance of both: from the
    ninth on, each cycle is nearer to the one two before it than to the one before it.
    """
    rods = RodString(
        (
            RodSection(length=653.9098692069537, diameter=1.125 * IN),
            RodSection(length=1371.7517886410294, diameter=1.0 * IN),
        ),
        polished_rod_diameter=1.5 * IN,
    )

    def well(**kw: Any) -> RodPumpResult:
        return simulate(
            rods,
            Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True),
            Pump(
                plunger_diameter=2.25 * IN,
                dead_space=0.08161709256440117,
                gas_separation_efficiency=0.042990943579583774,
            ),
            SurfaceMotion(stroke_length=3.663789760106901, strokes_per_minute=7.841006732042373),
            BlackOil(
                api=24.939738810719742,
                gas_sg=0.947708743758461,
                gor=10.690908763139685,
                water_cut=0.27018700131692724,
            ),
            intake_pressure=2796356.2547414456,
            wellhead_pressure=644843.6662902572,
            discharge_pressure=16353071.24712834,
            pump_temperature=312.29647571776104,
            surface_temperature=293.0832600185718,
            damping_viscosity=0.042717433343412936,
            **kw,
        )

    cycles: list[int] = []
    run_cycles = simulator._run_cycles

    def counting(*args: Any, **kwargs: Any) -> Any:
        out = run_cycles(*args, **kwargs)
        cycles.append(out.cycle)
        return out

    with pytest.MonkeyPatch.context() as patch, warnings.catch_warnings():
        warnings.simplefilter("error", ConvergenceWarning)
        warnings.simplefilter("ignore", SimulationWarning)  # the pump tags
        warnings.simplefilter("ignore", CorrelationRangeWarning)  # the oil's compressibility
        patch.setattr(simulator, "_run_cycles", counting)
        result = well()
        one, other, again = well(cycles=60), well(cycles=61), well(cycles=62)
    assert len(result.surface_load) == 1531
    assert cycles[0] <= 20  # 14
    assert result.status == one.status == other.status == "pump_tagging"
    load_range = float(np.ptp(one.surface_load))
    stroke = float(np.ptp(one.surface_position))

    def apart(a: RodPumpResult, b: RodPumpResult) -> float:
        return float(np.max(np.abs(a.surface_load - b.surface_load))) / load_range

    # The run of 60 cycles and that of 62 end on the same cycle, that of 61 on the other.
    assert apart(again, one) < 1e-9
    assert 0.3 * TOL < apart(other, one) < TOL
    # The default run is within the tolerance of each. The spacing that the pump lacks is
    # the lower of the two bottoms in both: a cycle starts on the bottom of the one before.
    assert apart(result, one) < TOL
    assert apart(result, other) < TOL
    assert one.min_valve_spacing == other.min_valve_spacing == pytest.approx(-0.170996, abs=1e-6)
    assert abs(result.min_valve_spacing - one.min_valve_spacing) < TOL * stroke


def _near_gas_lock(
    dead_space: float, **kw: Any
) -> tuple[RodPumpResult, list[warnings.WarningMessage]]:
    """A 1,830 m well with 0.5 MPa at the intake of a pump that takes in mostly gas.

    The discharge pressure is given: how close the pump is to gas lock depends on it to
    the fourth digit, and these tests are not about the tubing.
    """
    rods = RodString(
        (RodSection(length=1830.0, diameter=0.75 * IN),), polished_rod_diameter=1.25 * IN
    )
    fluid = BlackOil(api=19.0, gas_sg=0.83, gor=77.0, water_cut=0.0)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = simulate(
            rods,
            Tubing(inner_diameter=1.995 * IN, outer_diameter=2.375 * IN, anchored=False),
            Pump(plunger_diameter=1.5 * IN, dead_space=dead_space, gas_separation_efficiency=0.53),
            SurfaceMotion(stroke_length=2.4, strokes_per_minute=9.5),
            fluid,
            intake_pressure=0.53e6,
            wellhead_pressure=1.57e6,
            pump_temperature=363.0,
            surface_temperature=305.0,
            damping_viscosity=0.0072,
            discharge_pressure=16.51326e6,
            **kw,
        )
    return result, [w for w in caught if issubclass(w.category, ConvergenceWarning)]


def test_run_goes_on_while_the_pump_chamber_still_drifts() -> None:
    """Close to gas lock the surface card settles long before the fluid taken in does.

    With 26.26 cm between the valves this pump is periodic after some 40 cycles. A run
    that stops when its surface loads change by less than 0.1 % in a cycle (the rule
    before 0.4.0) ends with the rate 1 % low and the valve spacing 2.1 mm off.
    """
    result, caught = _near_gas_lock(0.2626)
    periodic, _ = _near_gas_lock(0.2626, cycles=400)
    assert caught == []
    assert result.status == periodic.status == "ok"
    assert periodic.liquid_rate * 86400 == pytest.approx(3.173, abs=0.002)
    assert result.liquid_rate == pytest.approx(periodic.liquid_rate, rel=2e-3)
    assert result.effective_pump_stroke == pytest.approx(periodic.effective_pump_stroke, rel=2e-3)
    assert result.min_valve_spacing == pytest.approx(periodic.min_valve_spacing, abs=5e-4)
    assert result.peak_polished_rod_load == pytest.approx(periodic.peak_polished_rod_load, rel=1e-3)


def test_one_change_below_the_trend_does_not_end_the_run() -> None:
    """With 26.5 cm between the valves each change is 0.8 of the one before, but for one.

    The change of cycle 17 is 0.57 of the one before it. The run ended there, with the
    rate 0.36 % low and the effective stroke 0.27 % of the polished-rod stroke short
    (issue #153).
    """
    result, caught = _near_gas_lock(0.265)
    periodic, _ = _near_gas_lock(0.265, cycles=400)
    assert caught == []
    assert result.status == periodic.status == "ok"
    stroke = float(np.ptp(result.surface_position))
    short = periodic.effective_pump_stroke - result.effective_pump_stroke
    assert 0.0 < short < TOL * stroke
    assert result.liquid_rate == pytest.approx(periodic.liquid_rate, rel=1.5e-3)


def test_run_that_creeps_towards_its_periodic_cycle_says_so() -> None:
    """With 26.2 cm between the valves the pump takes some 120 cycles.

    Its changes shrink by 5 % a cycle, stop shrinking after 50 cycles, and grow for
    another 50 before the run settles. In cycle 36 the travelling valve opens one time
    step earlier than in the cycles before, and the change is two thirds of the one
    before it: the run ended there with no warning, 4.8 % of the polished-rod stroke
    short of the effective stroke of the periodic cycle (issue #153). After 100 cycles
    it is 1.6 % short.
    """
    result, caught = _near_gas_lock(0.262)
    periodic, _ = _near_gas_lock(0.262, cycles=300)
    assert len(caught) == 1
    assert "did not become periodic in 100 cycles" in str(caught[0].message)
    stroke = float(np.ptp(result.surface_position))
    short = periodic.effective_pump_stroke - result.effective_pump_stroke
    assert 0.01 * stroke < short < 0.02 * stroke


def test_run_that_settles_fast_is_not_made_longer() -> None:
    """A liquid-full pump is periodic within the tolerance after its first few cycles."""
    cycles: list[int] = []
    run_cycles = simulator._run_cycles

    def counting(*args: Any, **kwargs: Any) -> Any:
        run = run_cycles(*args, **kwargs)
        cycles.append(run.cycle)
        assert run.settled
        assert run.change <= TOL
        return run

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(simulator, "_run_cycles", counting)
        result = run(points_per_cycle=None, discharge_pressure=None)
        periodic = run(points_per_cycle=None, discharge_pressure=None, cycles=60)
    assert cycles[0] <= 8
    scale = float(np.ptp(periodic.surface_load))
    assert np.max(np.abs(result.surface_load - periodic.surface_load)) < TOL * scale
    assert result.liquid_rate == pytest.approx(periodic.liquid_rate, rel=1e-4)


def test_run_that_does_not_settle_in_time_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    """With 26.12 cm between the valves the same pump needs some 50 cycles.

    Stopped at 20, the run warns, and its rate is still 1 to 10 % off (6 %). (The well
    of issue #128 needed more than the 100 cycles that a run may take.)
    """
    result, caught = _near_gas_lock(0.2612)
    assert caught == []
    monkeypatch.setattr(simulator, "_MAX_CYCLES", 20)
    stopped, caught = _near_gas_lock(0.2612)
    assert len(caught) == 1
    message = str(caught[0].message)
    assert "did not become periodic in 20 cycles" in message
    assert "pass cycles to run longer" in message
    assert 0.01 < abs(stopped.liquid_rate / result.liquid_rate - 1.0) < 0.1


TAGGING_LIMIT = 77.1604e-3
"""Dead space, m, below which the periodic cycle of the pump of ``_next_to_tagging`` tags
(bisection with runs of 600 cycles)."""


def _next_to_tagging(
    below: float, **kw: Any
) -> tuple[RodPumpResult, list[warnings.WarningMessage]]:
    """A 1,473 m well with 0.26 MPa at the intake, its dead space ``below`` the tagging limit.

    ``below`` is a fraction of the limit. The well is that of issue #160.
    """
    rods = RodString(
        (RodSection(length=1473.15, diameter=0.625 * IN),), polished_rod_diameter=1.5 * IN
    )
    fluid = BlackOil(api=34.0, gas_sg=0.934, gor=72.3, water_cut=0.0)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = simulate(
            rods,
            FREE,
            Pump(plunger_diameter=2.25 * IN, dead_space=TAGGING_LIMIT * (1.0 - below)),
            SurfaceMotion(stroke_length=2.4564, strokes_per_minute=7.7066),
            fluid,
            intake_pressure=0.26e6,
            wellhead_pressure=2.99e6,
            pump_temperature=312.0,
            surface_temperature=300.0,
            damping_viscosity=0.00734,
            discharge_pressure=14.76e6,
            **kw,
        )
    return result, [w for w in caught if issubclass(w.category, ConvergenceWarning)]


def test_default_run_next_to_the_tagging_limit_can_stop_before_the_pump_tags() -> None:
    """The limit of the stop rule that *Scope and limitations* describes (issue #160).

    Just below the limit the run first comes close to the cycle of a pump that does not
    tag, and passes the rule there, at cycle 8; it would go over to the cycle that tags
    in cycle 53. No rule that reads the last cycles closes that band, 0.04 mm wide, so
    the rule was kept and the documentation says what happens. A change that makes the
    first run tag is good news, and the text of *Scope and limitations* is then to be
    brought up to date.
    """
    stopped, caught = _next_to_tagging(5e-4)
    assert caught == []
    assert stopped.status == "ok"
    assert stopped.peak_polished_rod_load == pytest.approx(57.87e3, abs=0.03e3)
    periodic, _ = _next_to_tagging(5e-4, cycles=70)
    assert periodic.status == "pump_tagging"
    assert periodic.peak_polished_rod_load == pytest.approx(61.89e3, abs=0.03e3)
    assert periodic.min_valve_spacing == pytest.approx(-13.6e-3, abs=0.2e-3)
    # A little farther from the limit the default run goes on, and reaches that cycle.
    for below in (7e-4, 1e-3):
        farther, caught = _next_to_tagging(below)
        assert caught == []
        assert farther.status == "pump_tagging"
        assert farther.peak_polished_rod_load == pytest.approx(61.89e3, abs=0.03e3)
