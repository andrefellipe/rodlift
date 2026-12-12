"""Results that carry their context and are easy to use; the system and options objects.

Issues #80 (context of a rod-pump result), #86 (a system object, an options object, the
rates of a traverse, the water cut of an inflow curve) and #90 (short text, read-only
arrays, plain data, node and segment views).
"""

from __future__ import annotations

import copy
import dataclasses
import json
import math
import pickle
import warnings
from typing import Any

import numpy as np
import pytest

from rodlift import nodal
from rodlift._results import _brief, _plain
from rodlift.exceptions import (
    CorrelationRangeWarning,
    Diagnostic,
    InvalidInputError,
    RodliftWarning,
)
from rodlift.flow import FlowRegime
from rodlift.inflow import CompositeIPR, LinearIPR
from rodlift.nodal import NodalResult, rod_pump_operating_point
from rodlift.pvt import BlackOil, FluidProperties
from rodlift.rodpump import (
    CrankCounterbalance,
    DiagnosticResult,
    Pump,
    PumpingUnit,
    RodPumpResult,
    RodPumpSystem,
    RodSection,
    RodString,
    SimulationOptions,
    SurfaceMotion,
    TorqueAnalysis,
    Tubing,
    check_pumping_unit,
    rod_string_loading,
    simulate,
    torque_analysis,
)
from rodlift.traverse import Pipe, Rates, TraverseResult, pressure_traverse

IN = 0.0254
RODS = RodString((RodSection(length=1000.0, diameter=0.875 * IN),), polished_rod_diameter=1.25 * IN)
TUBING = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True)
PUMP = Pump(plunger_diameter=1.5 * IN, dead_space=0.5)
MOTION = SurfaceMotion.harmonic(stroke_length=2.0, strokes_per_minute=8.0)
FLUID = BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.5)
WELL = RodPumpSystem(rods=RODS, tubing=TUBING, pump=PUMP, motion=MOTION, fluid=FLUID)
CONDITIONS: dict[str, Any] = {
    "wellhead_pressure": 1.0e6,
    "pump_temperature": 330.0,
    "surface_temperature": 300.0,
    "damping_viscosity": 0.01,
}
# A coarse grid and two cycles: these tests are about the arguments, not the numbers.
QUICK = SimulationOptions(points_per_cycle=300, cycles=2)


def unit(*, strokes_per_minute: float = 8.0, r: float = 37.0) -> PumpingUnit:
    """A conventional unit, dimensions in inches."""
    a, c, p, k, i = (x * IN for x in (111.0, 96.05, 114.0, 151.34, 96.0))
    return PumpingUnit(
        geometry="class_i", a=a, c=c, p=p, r=r * IN, k=k, i=i, strokes_per_minute=strokes_per_minute
    )


def quiet(func: Any, *args: Any, **kwargs: Any) -> Any:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        return func(*args, **kwargs)


def run(well: RodPumpSystem = WELL, **kwargs: Any) -> RodPumpResult:
    arguments = {"intake_pressure": 1.5e6, **CONDITIONS, "options": QUICK, **kwargs}
    result: RodPumpResult = quiet(simulate, well, **arguments)
    return result


@pytest.fixture(scope="module")
def result() -> RodPumpResult:
    return run()


@pytest.fixture(scope="module")
def on_unit() -> RodPumpResult:
    return run(dataclasses.replace(WELL, motion=unit()))


@pytest.fixture(scope="module")
def traverse() -> TraverseResult:
    well = Pipe.vertical_well(1500.0, 0.062)
    found: TraverseResult = quiet(
        pressure_traverse,
        well,
        BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3),
        liquid_rate=300 / 86400,
        pressure=1.5e6,
        start="outlet",
        inlet_temperature=350.0,
        outlet_temperature=300.0,
        segments=40,
        flow_patterns=True,
    )
    return found


# --- #80: the context of a rod-pump result ---------------------------------------------


def test_a_simulation_says_what_it_simulated(result: RodPumpResult) -> None:
    n = len(result.surface_load)
    assert result.motion is MOTION
    assert result.rods is RODS
    assert result.strokes_per_minute == 8.0
    assert result.stroke_length == pytest.approx(2.0)
    assert result.crank_angle is not None
    assert result.time is not None
    assert result.crank_angle.shape == result.time.shape == (n,)
    assert result.crank_angle[-1] == pytest.approx(2.0 * math.pi)
    assert np.allclose(np.diff(result.crank_angle), 2.0 * math.pi / n)
    assert result.time[-1] == pytest.approx(MOTION.period)
    # The card is the motion at those angles.
    positions = [MOTION.position(float(angle)) for angle in result.crank_angle]
    assert np.allclose(result.surface_position, positions, rtol=0.0, atol=1e-12)


def test_a_result_built_by_hand_has_no_context(result: RodPumpResult) -> None:
    fields = {
        f.name: getattr(result, f.name)
        for f in dataclasses.fields(RodPumpResult)
        if f.default is dataclasses.MISSING
    }
    bare = RodPumpResult(**fields)
    assert bare.motion is None
    assert bare.rods is None
    assert bare.crank_angle is None
    assert bare.time is None
    assert math.isnan(bare.strokes_per_minute)
    assert math.isnan(bare.stroke_length)


def test_torque_of_the_unit_that_was_simulated(on_unit: RodPumpResult) -> None:
    balance = CrankCounterbalance(max_moment=3.0e4)
    torque = torque_analysis(on_unit, unit(), balance)  # an equal unit, not the same object
    assert torque.theta is on_unit.crank_angle
    # Another unit is refused whatever its stroke: here only the speed differs.
    with pytest.raises(InvalidInputError, match="simulated with another pumping unit"):
        torque_analysis(on_unit, unit(strokes_per_minute=9.0), balance)
    with pytest.raises(InvalidInputError, match="simulated with another pumping unit"):
        torque_analysis(on_unit, unit(r=30.0), balance)


def test_torque_of_a_card_that_names_no_unit(on_unit: RodPumpResult) -> None:
    """A card built by hand, or of a measured motion: the stroke is what is compared."""
    balance = CrankCounterbalance(max_moment=3.0e4)
    known = torque_analysis(on_unit, unit(), balance)
    bare = dataclasses.replace(on_unit, motion=None, crank_angle=None)
    again = torque_analysis(bare, unit(), balance)
    # Without its angles the card is read from the bottom of the stroke (#309), and a
    # simulated card starts one step after it: each point is read one step early.
    step = known.theta[0]
    assert np.allclose(again.theta, known.theta - step, rtol=0.0, atol=1e-12)
    assert again.peak != known.peak
    # The speed is not in the stroke: the card is taken for one of this unit.
    assert math.isfinite(torque_analysis(bare, unit(strokes_per_minute=9.0), balance).peak)
    with pytest.raises(InvalidInputError, match="stroke lengths differ"):
        torque_analysis(bare, unit(r=30.0), balance)
    # So is a card of a measured motion of the same stroke.
    measured = SurfaceMotion.harmonic(stroke_length=unit().stroke_length, strokes_per_minute=8.0)
    card = run(dataclasses.replace(WELL, motion=measured))
    assert math.isfinite(torque_analysis(card, unit(), balance).peak)


def test_the_speed_of_the_unit_check_is_that_of_the_card(on_unit: RodPumpResult) -> None:
    check = check_pumping_unit("C-228D-213-86", on_unit)
    assert math.isfinite(check.speed_loading_percent)
    given = check_pumping_unit("C-228D-213-86", on_unit, strokes_per_minute=8.0)
    assert given.speed_loading_percent == check.speed_loading_percent
    with pytest.raises(InvalidInputError, match="not the speed that the result was simulated at"):
        check_pumping_unit("C-228D-213-86", on_unit, strokes_per_minute=10.0)
    # A card that names no speed: none is checked unless one is given, and any may be.
    bare = dataclasses.replace(on_unit, strokes_per_minute=math.nan)
    assert math.isnan(check_pumping_unit("C-228D-213-86", bare).speed_loading_percent)
    other = check_pumping_unit("C-228D-213-86", bare, strokes_per_minute=10.0)
    assert other.speed_loading_percent == pytest.approx(1.25 * check.speed_loading_percent)


def test_the_rods_of_the_loading_are_those_of_the_result(result: RodPumpResult) -> None:
    loading = rod_string_loading(result)
    given = rod_string_loading(result, RODS)
    assert np.array_equal(loading.loading_percent, given.loading_percent)
    equal = RodString(
        (RodSection(length=1000.0, diameter=0.875 * IN),), polished_rod_diameter=1.25 * IN
    )
    assert np.array_equal(
        rod_string_loading(result, equal).loading_percent, loading.loading_percent
    )
    thinner = RodString(
        (RodSection(length=1000.0, diameter=0.75 * IN),), polished_rod_diameter=1.25 * IN
    )
    with pytest.raises(InvalidInputError, match="not the one that the result was computed for"):
        rod_string_loading(result, thinner)
    # A result that names no rods takes the ones given, as before.
    bare = dataclasses.replace(result, rods=None)
    assert np.array_equal(rod_string_loading(bare, RODS).loading_percent, loading.loading_percent)
    with pytest.raises(InvalidInputError, match="does not say which rod string"):
        rod_string_loading(bare)
    diagnosed = DiagnosticResult(
        pump_position=result.pump_position,
        pump_load=result.pump_load,
        depth=result.depth,
        min_load=result.min_load,
        max_load=result.max_load,
        min_stress=result.min_stress,
        max_stress=result.max_stress,
        damping_coefficient=0.5,
        polished_rod_power=1.0,
        pump_power=1.0,
    )
    with pytest.raises(InvalidInputError, match="does not say which rod string"):
        rod_string_loading(diagnosed)
    assert rod_string_loading(diagnosed, RODS).loading_percent.shape == (1,)


# --- #86: the system and the options ---------------------------------------------------


def test_a_system_is_its_five_parts(result: RodPumpResult) -> None:
    parts = quiet(
        simulate, RODS, TUBING, PUMP, MOTION, FLUID, intake_pressure=1.5e6,
        points_per_cycle=300, cycles=2, **CONDITIONS,
    )  # fmt: skip
    for name in ("surface_load", "pump_load", "max_load"):
        assert np.array_equal(getattr(parts, name), getattr(result, name))
    assert parts.liquid_rate == result.liquid_rate
    assert parts.discharge_pressure == result.discharge_pressure


def test_a_system_or_its_parts_not_both() -> None:
    with pytest.raises(InvalidInputError, match="give a RodPumpSystem alone"):
        simulate(WELL, TUBING, intake_pressure=1.5e6, **CONDITIONS)  # type: ignore[call-overload]
    with pytest.raises(InvalidInputError, match="give rods, tubing, pump, motion and fluid"):
        simulate(RODS, TUBING, PUMP, MOTION, intake_pressure=1.5e6, **CONDITIONS)


def test_options_or_their_keywords_not_both() -> None:
    with pytest.raises(InvalidInputError, match=r"^cycles given together with options: set it in"):
        simulate(WELL, intake_pressure=1.5e6, options=QUICK, cycles=3, **CONDITIONS)
    with pytest.raises(
        InvalidInputError,
        match=r"^points_per_cycle, damping_factor given together with options: set them in",
    ):
        simulate(
            WELL, intake_pressure=1.5e6, options=QUICK, points_per_cycle=400,
            damping_factor=0.1, **CONDITIONS,
        )  # fmt: skip
    # A keyword at its default says nothing.
    same = run(damping_factor=0.05, cycles=None)
    assert same.liquid_rate == run().liquid_rate


def test_the_options_reach_the_tubing_traverse() -> None:
    """The correlation and the roughness of the traverse that gives the discharge pressure."""
    # A pump large and fast enough for turbulent flow in the tubing, where roughness counts.
    fast = dataclasses.replace(
        WELL,
        pump=Pump(plunger_diameter=2.25 * IN, dead_space=0.5),
        motion=SurfaceMotion.harmonic(stroke_length=3.0, strokes_per_minute=12.0),
    )

    def discharge(**changes: Any) -> float:
        return run(fast, options=dataclasses.replace(QUICK, **changes)).discharge_pressure

    default = discharge()
    assert discharge(tubing_roughness=2.0e-3) > default
    assert discharge(tubing_correlation="beggs_brill") != default
    with pytest.raises(InvalidInputError, match="unknown correlation 'nobody'"):
        discharge(tubing_correlation="nobody")
    # A discharge pressure that is given needs no traverse.
    given = dataclasses.replace(QUICK, tubing_correlation="nobody")
    assert run(fast, discharge_pressure=9.0e6, options=given).discharge_pressure == 9.0e6


def test_the_operating_point_takes_the_system_and_the_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inflow = LinearIPR(12.0e6, 2.0e-10)
    seen: list[SimulationOptions] = []
    real = simulate

    def watched(*args: Any, **kwargs: Any) -> RodPumpResult:
        seen.append(kwargs["options"])
        return real(*args, **kwargs)

    monkeypatch.setattr(nodal, "simulate", watched)
    by_system = quiet(rod_pump_operating_point, inflow, WELL, options=QUICK, **CONDITIONS)
    assert seen
    assert all(options is QUICK for options in seen)
    seen.clear()
    by_parts = quiet(
        rod_pump_operating_point, inflow, RODS, TUBING, PUMP, MOTION, FLUID,
        points_per_cycle=300, **CONDITIONS,
    )  # fmt: skip
    assert seen[0] == SimulationOptions(points_per_cycle=300)
    assert by_system.status == by_parts.status
    assert by_system.pump.motion is MOTION
    with pytest.raises(InvalidInputError, match="points_per_cycle given together with options"):
        rod_pump_operating_point(inflow, WELL, options=QUICK, points_per_cycle=400, **CONDITIONS)
    with pytest.raises(InvalidInputError, match="give a RodPumpSystem alone"):
        rod_pump_operating_point(inflow, WELL, TUBING, **CONDITIONS)  # type: ignore[call-overload]


def test_the_inflow_curve_and_the_fluid_agree_on_the_water_cut() -> None:
    def curve(water_cut: float) -> CompositeIPR:
        return CompositeIPR(12.0e6, 2.0e-10, bubble_point=6.0e6, water_cut=water_cut)

    with pytest.raises(InvalidInputError, match=r"water cut of 0\.3 and the fluid one of 0\.5"):
        rod_pump_operating_point(curve(0.3), WELL, options=QUICK, **CONDITIONS)
    found = quiet(rod_pump_operating_point, curve(0.5), WELL, options=QUICK, **CONDITIONS)
    assert found.status in ("ok", "pumped_off", "flowing")


def test_the_rates_of_a_traverse() -> None:
    well = Pipe.vertical_well(1500.0, 0.062)
    fluid = BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3)
    common: dict[str, Any] = {
        "pressure": 1.5e6,
        "start": "outlet",
        "inlet_temperature": 350.0,
        "outlet_temperature": 300.0,
        "segments": 20,
    }
    liquid = 300 / 86400
    by_liquid = quiet(pressure_traverse, well, fluid, liquid_rate=liquid, **common)
    same = quiet(pressure_traverse, well, fluid, rates=Rates.from_liquid(liquid, 0.3), **common)
    assert same.end_pressure == pytest.approx(by_liquid.end_pressure, rel=1e-12)
    # The stream has the water cut of the rates, whatever that of the fluid.
    wetter = quiet(
        pressure_traverse, well, fluid, rates=Rates(oil=0.4 * liquid, water=0.6 * liquid), **common
    )
    of_that_cut = quiet(
        pressure_traverse,
        well,
        dataclasses.replace(fluid, water_cut=0.6),
        liquid_rate=liquid,
        **common,
    )
    assert wetter.end_pressure == pytest.approx(of_that_cut.end_pressure, rel=1e-12)
    assert wetter.end_pressure != by_liquid.end_pressure
    with pytest.raises(InvalidInputError, match="one of the two, not both"):
        pressure_traverse(
            well, fluid, liquid_rate=liquid, rates=Rates(oil=liquid, water=0.0), **common
        )
    with pytest.raises(InvalidInputError, match=r"^give liquid_rate or rates$"):
        pressure_traverse(well, fluid, **common)
    with pytest.raises(InvalidInputError, match="both are zero"):
        pressure_traverse(well, fluid, rates=Rates(oil=0.0, water=0.0), **common)


# --- #90: results that are easy to use -------------------------------------------------


def test_the_text_of_a_result_is_short(result: RodPumpResult, traverse: TraverseResult) -> None:
    for found in (result, traverse):
        text = repr(found)
        assert text.startswith(f"{type(found).__name__}(")
        assert len(text) < 2500
        assert "status='ok'" in text
    n = len(traverse.pressure)
    low, high = float(np.min(traverse.pressure)), float(np.max(traverse.pressure))
    assert f"pressure=<{n} values from {low:.6g} to {high:.6g}>" in repr(traverse)
    assert f"regime=<{n - 1} items>" in repr(traverse)
    assert "start='outlet'" in repr(traverse)


def test_how_a_field_is_told() -> None:
    assert _brief(np.array([])) == "<0 values>"
    assert _brief(np.arange(3)) == "<3 values>"
    assert _brief(np.full(3, np.nan)) == "<3 values, none finite>"
    assert _brief(np.array([1.0, np.nan, 3.0])) == "<3 values from 1 to 3>"
    assert _brief((1, 2, 3)) == "(1, 2, 3)"
    assert _brief(tuple(range(7))) == "<7 items>"
    assert _brief(1.5) == "1.5"


ARRAYS = [
    (RodPumpResult, "result"),
    (TraverseResult, "traverse"),
]


@pytest.mark.parametrize(("cls", "name"), ARRAYS)
def test_the_arrays_of_a_result_are_read_only(
    cls: type, name: str, request: pytest.FixtureRequest
) -> None:
    found = request.getfixturevalue(name)
    arrays = [
        getattr(found, f.name)
        for f in dataclasses.fields(cls)
        if isinstance(getattr(found, f.name), np.ndarray)
    ]
    assert len(arrays) >= 9
    for array in arrays:
        assert not array.flags.writeable
        with pytest.raises(ValueError, match="read-only"):
            array[0] = 0.0
    # So are those of its copies.
    for again in (
        pickle.loads(pickle.dumps(found)),
        copy.deepcopy(found),
        dataclasses.replace(found),
    ):
        assert type(again) is cls
        assert all(
            not getattr(again, f.name).flags.writeable
            for f in dataclasses.fields(cls)
            if isinstance(getattr(again, f.name), np.ndarray)
        )
        assert getattr(again, "status") == found.status  # noqa: B009 - typed as object


def test_an_array_given_to_a_result_stays_the_callers() -> None:
    mine = np.arange(4.0)
    torque = TorqueAnalysis(
        theta=mine, rod=mine, counterbalance=mine, articulating=mine, net=mine,
        peak=3.0, minimum=0.0, cyclic_load_factor=1.0,
    )  # fmt: skip
    assert not torque.net.flags.writeable
    mine[0] = 9.0  # still writable where it came from
    assert torque.net[0] == 9.0


def test_the_arrays_of_fluid_properties_are_read_only() -> None:
    fluid = BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3)
    properties = fluid.properties(np.array([2.0e6, 8.0e6, np.nan]), 330.0)
    for f in dataclasses.fields(FluidProperties):
        assert not np.asarray(getattr(properties, f.name)).flags.writeable
        assert isinstance(getattr(properties, f.name), np.ndarray)
    nowhere = fluid.properties(np.array([np.nan, np.nan]), 330.0)
    assert isinstance(nowhere.rs, np.ndarray)
    assert not nowhere.rs.flags.writeable
    assert isinstance(fluid.properties(2.0e6, 330.0).rs, float)
    again = pickle.loads(pickle.dumps(properties))
    assert not again.rs.flags.writeable
    assert np.array_equal(again.rs, properties.rs, equal_nan=True)


def test_a_traverse_as_plain_data(traverse: TraverseResult) -> None:
    data = traverse.to_dict()
    assert json.loads(json.dumps(data, allow_nan=False)) == data
    assert list(data) == [f.name for f in dataclasses.fields(TraverseResult)]
    assert data["pressure"] == traverse.pressure.tolist()
    assert data["regime"] == [regime.value for regime in traverse.regime]
    assert set(data["regime"]) <= {regime.value for regime in FlowRegime}
    assert data["iterations"] == list(traverse.iterations)
    assert data["status"] == "ok"
    assert data["pressure_error"] is None  # NaN with equal segments
    assert isinstance(data["pattern"], list)


def test_a_simulation_as_plain_data(result: RodPumpResult) -> None:
    data = result.to_dict()
    assert json.loads(json.dumps(data, allow_nan=False)) == data
    assert data["rods"]["sections"][0]["length"] == 1000.0
    assert data["motion"]["strokes_per_minute"] == 8.0
    assert data["crank_angle"] == result.crank_angle.tolist()  # type: ignore[union-attr]
    assert data["liquid_rate"] == result.liquid_rate


def test_what_plain_data_is_made_of() -> None:
    class Mine:
        def __repr__(self) -> str:
            return "a motion of mine"

    said = Diagnostic(CorrelationRangeWarning, "outside the data")
    found = NodalResult(rate=math.nan, pressure=math.inf, status="no_flow", diagnostics=(said,))
    assert found.to_dict() == {
        "rate": None,
        "pressure": None,
        "status": "no_flow",
        "last_rate": None,
        "diagnostics": [{"category": "CorrelationRangeWarning", "message": "outside the data"}],
    }
    assert _plain(Mine()) == "a motion of mine"
    assert _plain({"a": np.float64(1.5), 2: [np.int64(3), np.bool_(True)]}) == {
        "a": 1.5,
        "2": [3, True],
    }
    assert _plain(FlowRegime.SLUG) == "slug"
    assert _plain(found)["status"] == "no_flow"
    assert _plain(None) is None


def test_nodes_and_segments_are_columns_of_one_length(traverse: TraverseResult) -> None:
    nodes, segments = traverse.nodes(), traverse.segments()
    n = len(traverse.pressure)
    assert list(nodes) == ["distance", "elevation", "pressure", "temperature"]
    assert {len(column) for column in nodes.values()} == {n}
    assert {len(column) for column in segments.values()} == {n - 1}
    assert nodes["pressure"] is traverse.pressure
    assert np.array_equal(segments["inlet_distance"], traverse.distance[:-1])
    assert np.array_equal(segments["outlet_distance"], traverse.distance[1:])
    assert np.allclose(segments["length"], 1500.0 / 40)
    assert segments["holdup"] is traverse.holdup
    assert segments["pattern"] is traverse.pattern
    assert not segments["length"].flags.writeable
    without = dataclasses.replace(traverse, pattern=None)
    assert "pattern" not in without.segments()
    assert set(segments) - {"pattern"} == set(without.segments())
