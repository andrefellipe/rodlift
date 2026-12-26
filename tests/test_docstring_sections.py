"""The *Raises* and *Warns* sections of the entry points say what the code does (#309).

For each entry point, inputs that are refused and inputs that warn: the exception or the
warning must be an entry of the section, and the entry must name what calls for it. A
section that names the class for another reason is not enough. The two sections of
``rodlift.flow`` that 0.7.0 left behind named ``CorrelationRangeWarning`` for other
charts than the one that warned.
"""

from __future__ import annotations

import functools
import inspect
import math
import warnings
from collections.abc import Callable
from typing import Any, Literal

import numpy as np
import pytest

from rodlift import units
from rodlift.exceptions import (
    ConvergenceWarning,
    CorrelationDomainError,
    CorrelationRangeWarning,
    InvalidInputError,
    SimulationWarning,
    UnitsWarning,
)
from rodlift.flow import FlowState, pressure_gradient
from rodlift.flow.holdup import liquid_holdup
from rodlift.inflow import (
    CompositeIPR,
    FetkovichIPR,
    LinearIPR,
    VogelIPR,
    WigginsIPR,
    radial_productivity_index,
)
from rodlift.nodal import operating_point, tubing_outflow
from rodlift.pvt import BlackOil, Correlations, Separator, oil
from rodlift.rodpump import (
    CrankCounterbalance,
    DiagnosticResult,
    Pump,
    PumpingUnit,
    RodPumpResult,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
    check_pumping_unit,
    diagnose,
    estimate_damping,
    optimum_counterbalance,
    plunger_clearance,
    plunger_slippage,
    read_pump_card,
    simulate,
    torque_analysis,
)
from rodlift.traverse import Pipe, pressure_traverse

IN = units.INCH
SLOW: dict[str, Any] = {
    "rho_l": 850.0,
    "rho_g": 20.0,
    "mu_l": 5e-3,
    "mu_g": 1.2e-5,
    "sigma": 0.025,
    "diameter": 0.1,
    "pressure": 2e6,
}
LEVEL = FlowState(vsl=0.02, vsg=0.005, inclination=0.0, **SLOW)  # a slow level line
WELL = FlowState(vsl=0.002, vsg=0.01, **{**SLOW, "diameter": 0.062})  # a slow vertical well
FLUID = BlackOil(api=30.0, gas_sg=0.7, gor=80.0, water_cut=0.3)
TUBING = Pipe.vertical_well(depth=1500.0, diameter=2.441 * IN)
TRAVERSE: dict[str, Any] = {
    "liquid_rate": 300.0 / 86400.0,
    "pressure": 1.5e6,
    "start": "outlet",
    "inlet_temperature": 350.0,
    "outlet_temperature": 300.0,
}
OUTFLOW: dict[str, Any] = {
    "wellhead_pressure": 1.0e6,
    "bottomhole_temperature": 360.0,
    "surface_temperature": 300.0,
}
SLIP: dict[str, Any] = {
    "plunger_diameter": 1.75 * IN,
    "plunger_length": 1.2,
    "pressure_difference": 1.0e7,
    "viscosity": 1e-3,
}
ROCK: dict[str, Any] = {
    "thickness": 10.0,
    "viscosity": 1e-3,
    "volume_factor": 1.2,
    "drainage_radius": 300.0,
    "wellbore_radius": 0.1,
}
UNIT = PumpingUnit(
    geometry="class_i", a=111 * IN, c=96.05 * IN, p=114 * IN, r=37 * IN, k=151.34 * IN,
    i=96 * IN, strokes_per_minute=8.0,
)  # fmt: skip


RODS = RodString((RodSection(length=1000.0, diameter=0.875 * IN),), polished_rod_diameter=1.25 * IN)


@functools.cache
def _simulated() -> tuple[RodPumpResult, dict[str, Any]]:
    """The card of a simulated well, and what a diagnosis of it needs."""
    result = simulate(
        RODS,
        Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN),
        Pump(plunger_diameter=1.75 * IN, dead_space=0.5),
        SurfaceMotion(stroke_length=2.5, strokes_per_minute=9.0),
        BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.4),
        intake_pressure=1.5e6,
        wellhead_pressure=1.0e6,
        pump_temperature=340.0,
        surface_temperature=300.0,
        damping_viscosity=0.0,
        damping_factor=0.1,
    )
    pressures = {
        "strokes_per_minute": 9.0,
        "discharge_pressure": result.discharge_pressure,
        "wellhead_pressure": 1.0e6,
    }
    return result, pressures


def _diagnosis_after(change: Callable[[Any], Any]) -> DiagnosticResult:
    """The diagnosis of the simulated card after ``change`` to its two series."""
    result, pressures = _simulated()
    return diagnose(RODS, change(result.surface_position), change(result.surface_load), **pressures)


def _damping_of_a_cut_card() -> float:
    """The damping estimated from the simulated card without its last 2 %."""
    result, pressures = _simulated()
    points = result.surface_position.size
    step = 60.0 / 9.0 / points
    velocity = (np.roll(result.pump_position, -1) - np.roll(result.pump_position, 1)) / (2 * step)
    kept = int(0.98 * points)
    return estimate_damping(
        RODS,
        result.surface_position[:kept],
        result.surface_load[:kept],
        hydraulic_power=float(np.mean(result.pump_load * velocity)),
        **pressures,
    )


def _card(stroke: float) -> RodPumpResult:
    """A card built by hand, of a given stroke, m."""
    theta = 2.0 * math.pi * np.arange(60) / 60
    position = 0.5 * stroke * (1.0 - np.cos(theta))
    load = 4.0e4 + 1.0e4 * np.sin(theta)
    empty = np.zeros(1)
    return RodPumpResult(
        surface_position=position,
        surface_load=load,
        pump_position=position,
        pump_load=load,
        depth=empty,
        min_load=empty,
        max_load=empty,
        min_stress=empty,
        max_stress=empty,
        min_valve_spacing=0.0,
        pump_displacement=0.0,
        liquid_rate=0.0,
        discharge_pressure=0.0,
    )


def _separated(
    method: Literal["vazquez_beggs", "kartoatmodjo_schmidt"], pressure: float, temperature: float
) -> BlackOil:
    """A fluid whose solution-GOR correlation corrects the gas gravity to a separator."""
    return BlackOil(
        api=30.0,
        gas_sg=0.7,
        gor=80.0,
        correlations=Correlations(solution_gor=method),
        separator=Separator(pressure=pressure, temperature=temperature),
    )


def _diagnosed() -> DiagnosticResult:
    """A diagnosed card built by hand."""
    empty = np.zeros(1)
    return DiagnosticResult(
        pump_position=empty,
        pump_load=empty,
        depth=empty,
        min_load=empty,
        max_load=empty,
        min_stress=empty,
        max_stress=empty,
        damping_coefficient=0.0,
        polished_rod_power=0.0,
        pump_power=0.0,
    )


def _entries(obj: object, section: str) -> dict[str, str]:
    """The entries of a section of a NumPy-style docstring: each class and its text."""
    lines = (inspect.getdoc(obj) or "").splitlines()

    def heading(i: int) -> bool:
        return (
            i + 1 < len(lines)
            and bool(lines[i])
            and not lines[i].startswith(" ")
            and bool(lines[i + 1])
            and set(lines[i + 1]) == {"-"}
        )

    starts = [i for i in range(len(lines)) if heading(i) and lines[i] == section]
    if not starts:
        return {}
    entries: dict[str, str] = {}
    name = ""
    i = starts[0] + 2
    while i < len(lines) and not heading(i):
        line = lines[i]
        if line and not line.startswith(" "):
            name = line.strip()
            entries[name] = ""
        elif name:
            entries[name] += " " + line.strip()
        i += 1
    return {key: " ".join(text.split()) for key, text in entries.items()}


Call = Callable[[], object]

REFUSED: list[tuple[object, Call, type[Exception], str]] = [
    (
        liquid_holdup,
        lambda: liquid_holdup(LEVEL, method="nope"),  # type: ignore[arg-type]
        InvalidInputError,
        "unknown",
    ),
    (
        pressure_gradient,
        lambda: pressure_gradient(LEVEL, method="nope"),
        InvalidInputError,
        "registered",
    ),
    (
        pressure_traverse,
        lambda: pressure_traverse(TUBING, FLUID, **{**TRAVERSE, "start": "middle"}),
        InvalidInputError,
        "``start``",
    ),
    (
        pressure_traverse,
        lambda: pressure_traverse(TUBING, FLUID, liquid_rate=1e-3, pressure=1.5e6),
        InvalidInputError,
        "``temperature_profile``",
    ),
    (
        pressure_traverse,
        lambda: pressure_traverse(TUBING, FLUID, **{**TRAVERSE, "segments": 0}),
        InvalidInputError,
        "``segments``",
    ),
    (BlackOil.properties, lambda: FLUID.properties(0.0, 350.0), InvalidInputError, "positive"),
    (BlackOil.bubble_point, lambda: FLUID.bubble_point(0.0), InvalidInputError, "not positive"),
    (
        BlackOil.bubble_point,
        lambda: _separated("kartoatmodjo_schmidt", 790_828.0, 250.0).bubble_point(350.0),
        InvalidInputError,
        "``separator`` at 0 °F",
    ),
    (
        BlackOil.bubble_point,
        lambda: _separated("vazquez_beggs", 5.0e3, 420.0).bubble_point(350.0),
        CorrelationDomainError,
        "gas gravity",
    ),
    (
        BlackOil.bubble_point,
        lambda: _separated("kartoatmodjo_schmidt", 5.0e3, 256.0).bubble_point(350.0),
        CorrelationDomainError,
        "gas gravity",
    ),
    (
        BlackOil.properties,
        lambda: FLUID.properties(1.5e6, 250.0),
        CorrelationDomainError,
        "dead-oil viscosity",
    ),
    (
        BlackOil.properties,
        lambda: FLUID.properties(1.0e12, 350.0),
        CorrelationDomainError,
        "volume factor of a liquid",
    ),
    (
        torque_analysis,
        lambda: torque_analysis(_card(1.0), UNIT, CrankCounterbalance(max_moment=3e4)),
        InvalidInputError,
        "stroke",
    ),
    (
        torque_analysis,
        lambda: torque_analysis(_diagnosed(), UNIT, CrankCounterbalance(max_moment=3e4)),  # type: ignore[arg-type]
        InvalidInputError,
        "``result`` is not a result of",
    ),
    (
        optimum_counterbalance,
        lambda: optimum_counterbalance(_diagnosed(), UNIT),  # type: ignore[arg-type]
        InvalidInputError,
        "``result`` is not a result of",
    ),
    (
        optimum_counterbalance,
        lambda: optimum_counterbalance(_card(UNIT.stroke_length), UNIT, criterion="nope"),  # type: ignore[arg-type]
        InvalidInputError,
        "``criterion``",
    ),
    (
        plunger_slippage,
        lambda: plunger_slippage(clearance=1.5e-4, method="patterson_2007", **SLIP),
        InvalidInputError,
        "``strokes_per_minute``",
    ),
    (
        plunger_slippage,
        lambda: plunger_slippage(clearance=-1e-4, strokes_per_minute=8.0, **SLIP),
        InvalidInputError,
        "clearance",
    ),
    (
        plunger_clearance,
        lambda: plunger_clearance(1e-5, **{**SLIP, "pressure_difference": 0.0}, method="laminar"),
        InvalidInputError,
        "pressure difference",
    ),
    (
        operating_point,
        lambda: operating_point(VogelIPR(22e6, 3e-3), lambda q: 5e6 + 1e9 * q, points=1),
        InvalidInputError,
        "``points``",
    ),
    (
        operating_point,
        lambda: operating_point(
            VogelIPR(22e6, 3e-3), tubing_outflow(TUBING, FLUID, method="nope", **OUTFLOW)
        ),
        InvalidInputError,
        "unknown ``method``",
    ),
    (
        tubing_outflow,
        lambda: tubing_outflow(TUBING, FLUID, **{**OUTFLOW, "wellhead_pressure": -1.0}),
        InvalidInputError,
        "``wellhead_pressure``",
    ),
    (
        tubing_outflow,
        lambda: tubing_outflow(TUBING, FLUID, **OUTFLOW)(0.0),
        InvalidInputError,
        "rate that is not positive",
    ),
    (
        check_pumping_unit,
        lambda: check_pumping_unit("X-1-2-3", _card(UNIT.stroke_length)),
        InvalidInputError,
        "unknown geometry letter",
    ),
    (
        check_pumping_unit,
        lambda: check_pumping_unit("C-228D-213-86", _diagnosed()),  # type: ignore[arg-type]
        InvalidInputError,
        "``result`` is not a result of",
    ),
    (
        LinearIPR.from_test,
        lambda: LinearIPR.from_test(2e7, 0.0, pressure=1e7),
        InvalidInputError,
        "``rate``",
    ),
    (
        VogelIPR.from_test,
        lambda: VogelIPR.from_test(2e7, 1e-3, pressure=2.5e7),
        InvalidInputError,
        "``pressure``",
    ),
    (
        FetkovichIPR.from_test,
        lambda: FetkovichIPR.from_test(2e7, 1e-3, pressure=1e7, exponent=0.0),
        InvalidInputError,
        "``exponent``",
    ),
    (
        FetkovichIPR.from_tests,
        lambda: FetkovichIPR.from_tests(2e7, [1e-3], pressures=[1e7]),
        InvalidInputError,
        "two tests",
    ),
    (
        CompositeIPR.from_test,
        lambda: CompositeIPR.from_test(2e7, 1e-3, pressure=1e7, bubble_point=1.5e7, water_cut=2.0),
        InvalidInputError,
        "``water_cut``",
    ),
    (
        WigginsIPR.from_test,
        lambda: WigginsIPR.from_test(2e7, oil_rate=-1e-3, water_rate=1e-3, pressure=1e7),
        InvalidInputError,
        "``oil_rate``",
    ),
    (
        radial_productivity_index,
        lambda: radial_productivity_index(permeability=-1e-13, **ROCK),
        InvalidInputError,
        "permeability",
    ),
    *[
        (
            getattr(oil, name),
            lambda name=name, args=args: getattr(oil, name)(*args, method="nope"),
            InvalidInputError,
            "``method`` is unknown",
        )
        for name, args in (
            ("solution_gor", (8e6, 350.0, 35.0, 0.8)),
            ("bubble_point_pressure", (50.0, 350.0, 35.0, 0.8)),
            ("saturated_oil_fvf", (50.0, 350.0, 35.0, 0.8)),
            ("oil_compressibility", (2e7, 350.0, 35.0, 0.8, 50.0)),
            ("dead_oil_viscosity", (350.0, 35.0)),
            ("undersaturated_oil_viscosity", (2e-3, 2e7, 1e7)),
        )
    ],
]

WARNED: list[tuple[object, Call, type[Warning], str]] = [
    (
        liquid_holdup,
        lambda: liquid_holdup(LEVEL, method="minami_brill"),
        CorrelationRangeWarning,
        '``"minami_brill"``',
    ),
    (
        pressure_gradient,
        lambda: pressure_gradient(LEVEL, method="yocum"),
        CorrelationRangeWarning,
        "``yocum``",
    ),
    (
        pressure_gradient,
        lambda: pressure_gradient(WELL, method="hagedorn_brown"),
        CorrelationRangeWarning,
        "``hagedorn_brown``",
    ),
    (
        pressure_traverse,
        lambda: pressure_traverse(TUBING, FLUID, **{**TRAVERSE, "pressure": 1500.0}),
        UnitsWarning,
        "``pressure``",
    ),
    (
        pressure_traverse,
        lambda: pressure_traverse(TUBING, FLUID, **{**TRAVERSE, "liquid_rate": 50.0}),
        UnitsWarning,
        "liquid rate alone",
    ),
    (
        pressure_traverse,
        lambda: pressure_traverse(
            TUBING, FLUID, **{**TRAVERSE, "liquid_rate": 2.0 / 86400.0}, method="hagedorn_brown"
        ),
        CorrelationRangeWarning,
        "``hagedorn_brown``",
    ),
    (BlackOil.properties, lambda: FLUID.properties(1500.0, 350.0), UnitsWarning, "pressure"),
    (BlackOil.bubble_point, lambda: FLUID.bubble_point(100.0), UnitsWarning, "200 to 700 K"),
    (
        BlackOil.bubble_point,
        lambda: BlackOil(
            api=45.0, gas_sg=0.9, gor=900.0, correlations=Correlations(solution_gor="lasater")
        ).bubble_point(400.0),
        CorrelationRangeWarning,
        "Lasater's chart",
    ),
    (
        BlackOil.properties,
        lambda: FLUID.properties(1.5e6, 285.0),
        CorrelationRangeWarning,
        "viscosity correlation",
    ),
    (
        plunger_slippage,
        lambda: plunger_slippage(
            clearance=1.5e-4, method="patterson_2007", strokes_per_minute=30.0, **SLIP
        ),
        CorrelationRangeWarning,
        "pumping speed",
    ),
    (
        tubing_outflow,
        lambda: tubing_outflow(TUBING, FLUID, **{**OUTFLOW, "surface_temperature": 27.0}),
        UnitsWarning,
        "temperature",
    ),
    (
        VogelIPR.from_test,
        lambda: VogelIPR.from_test(2e7, 1e-3, pressure=2e6, flow_efficiency=1.5),
        CorrelationRangeWarning,
        "``flow_efficiency``",
    ),
    (
        oil.solution_gor,
        lambda: oil.solution_gor(80.0, 350.0, 35.0, 0.8),  # bar for Pa
        UnitsWarning,
        "``pressure``",
    ),
    (
        diagnose,
        lambda: _diagnosis_after(lambda series: series[: int(0.9 * series.size)]),
        SimulationWarning,
        "its last point does not lead back to its first",
    ),
    (
        diagnose,
        lambda: _diagnosis_after(lambda series: np.tile(series, 2)),
        SimulationWarning,
        "rises and falls more than once",
    ),
    (estimate_damping, _damping_of_a_cut_card, SimulationWarning, "not one whole cycle"),
]


def _pump_card(net: float, fluid_load: float = 18.0e3) -> tuple[Any, Any]:
    """A pump card of straight lines, 2 m long, whose travelling valve opens ``net`` m up."""
    position = np.concatenate(
        [np.linspace(0.0, 2.0, 50), np.linspace(2.0, net, 50)[1:], np.linspace(net, 0.0, 50)[1:]]
    )
    load = np.concatenate(
        [np.full(50, fluid_load), np.linspace(fluid_load, 0.0, 50)[1:], np.zeros(49)]
    )
    return position, load


_PLUNGER: dict[str, Any] = {"plunger_diameter": 1.75 * IN, "discharge_pressure": 12.0e6}
_GAS: dict[str, Any] = {"gas_sg": 0.7, "pump_temperature": 330.0}
_A_LINE = np.array([0.0, 1.0, 2.0, 3.0, 4.0, 3.0, 2.0, 1.0])
_FREE_TUBING = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=False)


def _reading_after_too_much_damping() -> object:
    """The reading of the simulated card, diagnosed with five times the damping of its run."""
    result, pressures = _simulated()
    card = diagnose(
        RODS, result.surface_position, result.surface_load, damping_factor=0.5, **pressures
    )
    return read_pump_card(card.pump_position, card.pump_load, **_PLUNGER)


def _reading_with_one_load_at_the_lower_line() -> object:
    """A card whose load is at the lower line once, before its valve opens."""
    position, load = _pump_card(1.0)
    load[55] = 0.0
    return read_pump_card(position, load, **_PLUNGER)


REFUSED += [
    (
        read_pump_card,
        lambda: read_pump_card(_pump_card(1.0)[0][::-1], _pump_card(1.0)[1][::-1], **_PLUNGER),
        InvalidInputError,
        "travelled the wrong way",
    ),
    (
        read_pump_card,
        _reading_after_too_much_damping,
        InvalidInputError,
        "it is the card of a diagnosis with more damping than the well has",
    ),
    (
        read_pump_card,
        lambda: read_pump_card(*_pump_card(1.0), tubing=_FREE_TUBING, **_PLUNGER),
        InvalidInputError,
        "tubing that is not anchored without ``pump_depth``",
    ),
    (
        read_pump_card,
        lambda: read_pump_card(*_pump_card(1.0), gas_sg=0.7, **_PLUNGER),
        InvalidInputError,
        "One of ``gas_sg`` and ``pump_temperature`` is given without the other",
    ),
    (
        read_pump_card,
        lambda: read_pump_card(*_pump_card(1.0), y_co2=0.05, **_PLUNGER),
        InvalidInputError,
        "a mole fraction without ``gas_sg``",
    ),
]
WARNED += [
    (
        read_pump_card,
        lambda: read_pump_card(*_pump_card(1.0), **{**_PLUNGER, "discharge_pressure": 10.0e6}),
        SimulationWarning,
        "The fluid load leaves no intake pressure",
    ),
    (
        read_pump_card,
        lambda: read_pump_card(*_pump_card(0.6, 6.0e6 * 1.552e-3), **{**_PLUNGER, **_GAS}),
        SimulationWarning,
        "The gas law cannot give the card",
    ),
    (
        read_pump_card,
        lambda: read_pump_card(
            *_pump_card(1.0), **{**_PLUNGER, **_GAS, "discharge_pressure": 0.99e9}
        ),
        SimulationWarning,
        "The z-factor of the gas was not found",
    ),
    (
        read_pump_card,
        lambda: read_pump_card(
            _pump_card(1.0)[0], 1.0e-17 * _pump_card(1.0)[1], **{**_PLUNGER, **_GAS}
        ),
        SimulationWarning,
        "the gas is no denser where the valve opens than at the intake",
    ),
    (
        read_pump_card,
        lambda: read_pump_card(_A_LINE, 1.0e3 * _A_LINE, **_PLUNGER),
        SimulationWarning,
        "The card has next to no area",
    ),
    (
        read_pump_card,
        lambda: read_pump_card(*_pump_card(0.02), **_PLUNGER),
        SimulationWarning,
        "opens within the last tenth of the fall",
    ),
    (
        read_pump_card,
        _reading_with_one_load_at_the_lower_line,
        SimulationWarning,
        "A load of the fall is above the middle of the two load lines again",
    ),
    (
        read_pump_card,
        lambda: read_pump_card(
            *_pump_card(2.0), tubing=_FREE_TUBING, pump_depth=2000.0, **_PLUNGER
        ),
        SimulationWarning,
        "the stroke in the barrel comes out longer than the travel of the plunger",
    ),
    (
        read_pump_card,
        lambda: read_pump_card(*_pump_card(1.0), **{**_PLUNGER, "discharge_pressure": 1740.0}),
        UnitsWarning,
        "``discharge_pressure``",
    ),
    (
        read_pump_card,
        lambda: read_pump_card(
            *_pump_card(1.95, 12.0e3), gas_sg=1.5, pump_temperature=300.0, **_PLUNGER
        ),
        CorrelationRangeWarning,
        "z-factor of the gas",
    ),
    (
        read_pump_card,
        lambda: read_pump_card(
            *_pump_card(1.0), **{**_PLUNGER, **_GAS, "discharge_pressure": 0.99e9}
        ),
        ConvergenceWarning,
        "The z-factor of the gas was not found at the intake pressure that the card gives",
    ),
]


def _label(obj: object) -> str:
    return str(getattr(obj, "__qualname__", obj))


@pytest.mark.parametrize(
    ("obj", "call", "error", "words"),
    REFUSED,
    ids=[f"{_label(case[0])}-{n}" for n, case in enumerate(REFUSED)],
)
def test_what_an_entry_point_refuses_is_in_its_raises_section(
    obj: object, call: Call, error: type[Exception], words: str
) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # a warning before the error is not what is tested
        with pytest.raises(error) as raised:
            call()
    assert type(raised.value) is error
    entries = _entries(obj, "Raises")
    assert error.__name__ in entries, f"{_label(obj)}: no {error.__name__} in Raises"
    assert words in entries[error.__name__], f"{_label(obj)}: {words!r} not in Raises"


@pytest.mark.parametrize(
    ("obj", "call", "category", "words"),
    WARNED,
    ids=[f"{_label(case[0])}-{n}" for n, case in enumerate(WARNED)],
)
def test_what_an_entry_point_warns_of_is_in_its_warns_section(
    obj: object, call: Call, category: type[Warning], words: str
) -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")  # the other warnings of the call are not tested
        call()
    assert any(issubclass(w.category, category) for w in caught), f"no {category.__name__}"
    entries = _entries(obj, "Warns")
    assert category.__name__ in entries, f"{_label(obj)}: no {category.__name__} in Warns"
    assert words in entries[category.__name__], f"{_label(obj)}: {words!r} not in Warns"


def test_the_sections_are_read_as_they_are_written() -> None:
    """The reader of the sections, on a docstring whose entries are known."""

    def documented() -> None:
        """Summary.

        Raises
        ------
        InvalidInputError
            If the first
            input is refused.
        CorrelationDomainError
            If there is no value.

        Warns
        -----
        UnitsWarning
            If a unit looks wrong.

        Examples
        --------
        InvalidInputError
            Not an entry.
        """

    assert _entries(documented, "Raises") == {
        "InvalidInputError": "If the first input is refused.",
        "CorrelationDomainError": "If there is no value.",
    }
    assert _entries(documented, "Warns") == {"UnitsWarning": "If a unit looks wrong."}
    assert _entries(documented, "Notes") == {}
