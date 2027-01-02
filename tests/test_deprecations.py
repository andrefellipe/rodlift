"""What was deprecated up to 0.5.0 is removed in 1.0 (#104).

Each of these forms warned, with its replacement, in every release from the one that
deprecated it to the last one before 1.0. Now it fails as an unknown name or argument
does, with no warning first: an argument or a field by its old name raises
``TypeError``, a removed function or attribute ``AttributeError``, and a method by its
old spelling or a status that is no longer returned ``InvalidInputError``. What 0.6.0
deprecated still works until 2.0, and ``test_renames_0_6.py`` tests it. So does what 1.2.0
deprecated, which the last test of this file holds (#511).
"""

# These tests call the removed forms on purpose.
# mypy: disable-error-code="call-arg, misc, attr-defined, arg-type, call-overload"

from __future__ import annotations

import importlib
import math
import re
import warnings
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, get_args

import numpy as np
import pytest

import rodlift
from rodlift._deprecate import message
from rodlift._status import MEANINGS
from rodlift.exceptions import InvalidInputError, RodliftError, RodliftWarning, SimulationWarning
from rodlift.flow.oil_water import in_situ_water_holdup
from rodlift.inflow import LinearIPR
from rodlift.nodal import OperatingPointStatus, RodPumpOperatingPoint, rod_pump_operating_point
from rodlift.pvt import BlackOil, Correlations
from rodlift.pvt.gas import z_factor_dranchuk_abou_kassem
from rodlift.pvt.oil import solution_gor
from rodlift.rodpump import (
    AirCounterbalance,
    Pump,
    RodPumpStatus,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
    diagnose,
    simulate,
)
from rodlift.traverse import PipeSection, Rates, flow_state, shiu_beggs_relaxation_distance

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
IPR = LinearIPR(6.0e6, 40 / 86_400 / 2.0e6)
WELL = (RODS, TUBING, PUMP, MOTION, FLUID)
CYLINDER = AirCounterbalance(
    area_factor=0.03, unbalance_pressure=5e5, bottom_pressure=2e6, top_pressure=1.8e6
)


def _quiet(func: Any, *args: Any, **kwargs: Any) -> Any:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        return func(*args, **kwargs)


def _flow_state_by_props() -> object:
    properties = FLUID.properties(5e6, 340.0)
    section = PipeSection(length=100.0, inclination=math.pi / 2, diameter=0.062)
    rates = Rates.from_liquid(1e-3, water_cut=0.5)
    return flow_state(
        FLUID, props=properties, rates=rates, section=section, pressure=5e6, temperature=340.0
    )


def _module(name: str) -> Any:
    # rodlift.rodpump.simulate is the function; the module of the same name is imported.
    return importlib.import_module(name)


# The form of 0.x, what calling it does in 1.0, and a pattern of the error.
REMOVED: dict[str, tuple[Callable[[], object], type[Exception], str]] = {
    "simulate(fluid_viscosity=...)": (
        lambda: simulate(
            *WELL,
            intake_pressure=1.5e6,
            fluid_viscosity=0.01,
            **CONDITIONS,
        ),
        TypeError,
        "unexpected keyword argument 'fluid_viscosity'",
    ),
    "rod_pump_operating_point(fluid_viscosity=...)": (
        lambda: rod_pump_operating_point(IPR, *WELL, fluid_viscosity=0.01, **CONDITIONS),
        TypeError,
        "unexpected keyword argument 'fluid_viscosity'",
    ),
    "rod_pump_operating_point(liquid_viscosity=...)": (
        lambda: rod_pump_operating_point(
            IPR,
            *WELL,
            damping_viscosity=0.01,
            liquid_viscosity=0.002,
            **CONDITIONS,
        ),
        TypeError,
        "unexpected keyword argument 'liquid_viscosity'",
    ),
    "z_factor_dranchuk_abou_kassem(tol=...)": (
        lambda: z_factor_dranchuk_abou_kassem(2.0, 1.5, tol=1e-10),
        TypeError,
        "unexpected keyword argument 'tol'",
    ),
    "z_factor_dranchuk_abou_kassem(max_iter=...)": (
        lambda: z_factor_dranchuk_abou_kassem(2.0, 1.5, max_iter=50),
        TypeError,
        "unexpected keyword argument 'max_iter'",
    ),
    "flow_state(props=...)": (
        _flow_state_by_props,
        TypeError,
        "unexpected keyword argument 'props'",
    ),
    "AirCounterbalance(pressure_bottom=...)": (
        lambda: AirCounterbalance(
            area_factor=0.03, unbalance_pressure=5e5, pressure_bottom=2e6, top_pressure=1.8e6
        ),
        TypeError,
        "unexpected keyword argument 'pressure_bottom'",
    ),
    "AirCounterbalance(pressure_top=...)": (
        lambda: AirCounterbalance(
            area_factor=0.03, unbalance_pressure=5e5, bottom_pressure=2e6, pressure_top=1.8e6
        ),
        TypeError,
        "unexpected keyword argument 'pressure_top'",
    ),
    "AirCounterbalance.pressure_bottom": (
        lambda: CYLINDER.pressure_bottom,
        AttributeError,
        "pressure_bottom",
    ),
    "AirCounterbalance.pressure_top": (
        lambda: CYLINDER.pressure_top,
        AttributeError,
        "pressure_top",
    ),
    "shiu_beggs_relaxation_distance(mass_rate, diameter, ...) by position": (
        lambda: shiu_beggs_relaxation_distance(5.0, 0.062, 32.0, 0.75, 870.0),
        TypeError,
        "takes 1 positional argument but 5 were given",
    ),
    "rodlift.rodpump.minimum_points_per_cycle": (
        lambda: rodlift.rodpump.minimum_points_per_cycle,
        AttributeError,
        "minimum_points_per_cycle",
    ),
    "rodlift.rodpump.simulate.minimum_points_per_cycle": (
        lambda: _module("rodlift.rodpump.simulate").minimum_points_per_cycle,
        AttributeError,
        "minimum_points_per_cycle",
    ),
    "rodlift.rodpump.liquid_compressibility": (
        lambda: rodlift.rodpump.liquid_compressibility,
        AttributeError,
        "liquid_compressibility",
    ),
    "rodlift.rodpump.intake.liquid_compressibility": (
        lambda: _module("rodlift.rodpump.intake").liquid_compressibility,
        AttributeError,
        "liquid_compressibility",
    ),
    'Correlations(oil_compressibility="vasquez_beggs")': (
        lambda: Correlations(oil_compressibility="vasquez_beggs"),
        InvalidInputError,
        r"unknown .* method 'vasquez_beggs'; valid: .*vazquez_beggs",
    ),
    'solution_gor(method="vasquez_beggs")': (
        lambda: solution_gor(2e7, 350.0, 30.0, 0.7, method="vasquez_beggs"),
        InvalidInputError,
        r"unknown .* method 'vasquez_beggs'; valid: .*vazquez_beggs",
    ),
    'in_situ_water_holdup(method="guzov_litvinov")': (
        lambda: in_situ_water_holdup(
            0.5,
            1.0,
            850.0,
            1000.0,
            diameter=0.062,
            inclination=math.pi / 2,
            mu_liquid=1e-3,
            method="guzov_litvinov",
        ),
        InvalidInputError,
        r"unknown .* method 'guzov_litvinov'; valid: .*guzhov_litvinov",
    ),
}


@pytest.mark.parametrize("form", REMOVED)
def test_what_was_deprecated_up_to_0_5_is_removed(form: str) -> None:
    use, error, pattern = REMOVED[form]
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)  # no warning comes first
        with pytest.raises(error, match=pattern):
            use()


@pytest.fixture(scope="module")
def point() -> RodPumpOperatingPoint:
    result: RodPumpOperatingPoint = _quiet(
        rod_pump_operating_point, IPR, *WELL,
        damping_viscosity=0.01, points_per_cycle=200, **CONDITIONS,
    )  # fmt: skip
    return result


def test_the_statuses_no_longer_returned_are_removed(point: RodPumpOperatingPoint) -> None:
    # Not returned since 0.4.0: the grid resolves a rod section of any length, and the
    # plunger equation is solved in closed form.
    assert get_args(RodPumpStatus) == ("ok", "pump_tagging", "not_pumping")
    assert "plunger_not_converged" not in get_args(OperatingPointStatus)
    assert not {"under_resolved", "plunger_not_converged"} & set(MEANINGS)
    for status in ("under_resolved", "plunger_not_converged"):
        with pytest.raises(InvalidInputError, match=status):
            replace(point.pump, status=status)
    with pytest.raises(InvalidInputError, match="plunger_not_converged"):
        replace(point, status="plunger_not_converged")


def test_nothing_is_left_that_1_0_removes() -> None:
    package = Path(rodlift.__file__).parent
    left = [
        f"{path.relative_to(package)}:{number}"
        for path in sorted(package.rglob("*.py"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if 'removal="1.0"' in line or "removed in rodlift 1.0" in line
    ]
    assert left == []


def test_error_and_warning_classes() -> None:
    with pytest.raises(InvalidInputError) as info:
        Rates(oil=-1.0, water=0.0)
    assert isinstance(info.value, RodliftError)
    assert isinstance(info.value, ValueError)  # existing `except ValueError` keeps working
    assert issubclass(SimulationWarning, RodliftWarning)


def test_results_holding_arrays_compare_by_identity() -> None:
    a = _quiet(
        simulate, *WELL, intake_pressure=1.5e6,
        damping_viscosity=0.01, cycles=2, **CONDITIONS,
    )  # fmt: skip
    assert a == a
    assert a != _quiet(
        simulate, *WELL, intake_pressure=1.5e6,
        damping_viscosity=0.01, cycles=2, **CONDITIONS,
    )  # fmt: skip


# --------------------------------------------------------------------------- #
# What 1.2.0 deprecates works until 2.0
# --------------------------------------------------------------------------- #
def test_the_travel_of_a_diagnosis_still_answers_to_pump_stroke() -> None:
    """``DiagnosticResult.pump_stroke`` is ``plunger_travel`` since 1.2.0 (#511).

    The old name is that of the stroke in the barrel in a simulation result, which a
    diagnosis does not have. It gives the travel until 2.0, with a warning at the line
    that reads it, and the new name gives none.
    """
    angle = 2.0 * math.pi * np.arange(96) / 96
    card = diagnose(
        RODS,
        1.0 - np.cos(angle),
        30e3 + 8e3 * np.sin(angle),
        strokes_per_minute=8.0,
        discharge_pressure=8.0e6,
    )
    text = message(
        "DiagnosticResult.pump_stroke", "use plunger_travel", since="1.2.0", removal="2.0"
    )
    with pytest.warns(DeprecationWarning, match=re.escape(text)) as record:
        stroke = card.pump_stroke
    assert [each.filename for each in record] == [__file__]
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        travel = card.plunger_travel
    assert stroke == travel == float(np.ptp(card.pump_position))
    assert travel == pytest.approx(2.0, rel=0.1)  # near the stroke of the polished rod
