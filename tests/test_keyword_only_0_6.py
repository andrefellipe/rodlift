"""What 0.6.0 made keyword-only is still taken by position until 2.0, with a warning (#81)."""

# These tests use the old, untyped forms on purpose.
# mypy: disable-error-code="call-arg, misc, arg-type"

from __future__ import annotations

import copy
import dataclasses
import inspect
import pickle
import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest

from rodlift._deprecate import message
from rodlift.exceptions import CorrelationRangeWarning
from rodlift.flow import GradientResult
from rodlift.flow.patterns import UpwardTransitions
from rodlift.inflow import CompositeIPR, FetkovichIPR, LinearIPR, VogelIPR, WigginsIPR
from rodlift.nodal import NodalResult, RodPumpOperatingPoint
from rodlift.pvt import BlackOil, Correlations, FluidProperties, PVTTable
from rodlift.rodpump import (
    AnnulusPressure,
    DiagnosticResult,
    PumpingUnitCheck,
    RodPumpResult,
    RodSection,
    RodString,
    RodStringLoading,
    TorqueAnalysis,
    TorqueComponents,
)
from rodlift.traverse import Pipe, TemperatureProfile, TraverseResult

IN = 0.0254


@contextmanager
def by_position(name: str, *arguments: str) -> Iterator[None]:
    """One warning for ``arguments`` of ``name`` given by position, at the line that did it."""
    text = message(
        f"{name}() with {', '.join(arguments)} by position",
        f"pass {', '.join(f'{argument}=...' for argument in arguments)}",
        since="0.6.0",
        removal="2.0",
    )
    with pytest.warns(DeprecationWarning, match=re.escape(text)) as record:
        yield
    assert [w.filename for w in record] == [__file__]


# --- classes ---------------------------------------------------------------------------

# Results are not checked when they are made, so any distinct values tell the fields apart.
RESULTS = (
    GradientResult,
    UpwardTransitions,
    NodalResult,
    RodPumpOperatingPoint,
    FluidProperties,
    AnnulusPressure,
    DiagnosticResult,
    PumpingUnitCheck,
    RodStringLoading,
    RodPumpResult,
    TorqueAnalysis,
    TorqueComponents,
    TraverseResult,
)

INPUTS = (
    BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.2, y_co2=0.01),
    Correlations(oil_fvf="vazquez_beggs"),
    PVTTable(
        pressure=(1e6, 5e6, 10e6), rs=(10.0, 40.0, 80.0), bo=(1.05, 1.15, 1.25), bubble_point=10e6
    ),
    TemperatureProfile(
        inlet_temperature=350.0,
        outlet_temperature=300.0,
        length=1500.0,
        rise=1200.0,
        relaxation_distance=400.0,
    ),
    RodString(
        (RodSection(length=600.0, diameter=0.875 * IN),),
        polished_rod_diameter=1.25 * IN,
        density=7800.0,
    ),
    CompositeIPR(20e6, 1e-9, bubble_point=12e6, water_cut=0.3),
    FetkovichIPR(20e6, 1e-3, exponent=0.8),
    VogelIPR(20e6, 1e-3, flow_efficiency=0.9),
    WigginsIPR(20e6, 1e-3, max_water_rate=5e-4),
)

# The fields that stay positional.
POSITIONAL = {RodString: 1, CompositeIPR: 2, FetkovichIPR: 2, VogelIPR: 2, WigginsIPR: 2}


def _fields(cls: type) -> list[str]:
    return [f.name for f in dataclasses.fields(cls) if f.init]


def _values(instance: Any) -> dict[str, Any]:
    """The fields of ``instance``: a PVT table is equal only to itself."""
    return {name: getattr(instance, name) for name in _fields(type(instance))}


def _by_position(instance: Any) -> Any:
    """``instance`` built again with every field by position."""
    cls = type(instance)
    names = _fields(cls)
    with by_position(cls.__name__, *names[POSITIONAL.get(cls, 0) :]):
        return cls(*(getattr(instance, name) for name in names))


@pytest.mark.parametrize("cls", RESULTS, ids=lambda cls: cls.__name__)
def test_result_fields_by_position(cls: type) -> None:
    names = _fields(cls)
    # Any value in each field, but a status that the result can have (issue #287).
    values = {name: "ok" if name == "status" else float(k) for k, name in enumerate(names)}
    result = cls(**values)
    again = _by_position(result)
    assert _values(again) == values


@pytest.mark.parametrize("instance", INPUTS, ids=lambda instance: type(instance).__name__)
def test_input_fields_by_position(instance: Any) -> None:
    assert _values(_by_position(instance)) == _values(instance)


@pytest.mark.parametrize(
    "cls", [*RESULTS, *(type(instance) for instance in INPUTS)], ids=lambda cls: cls.__name__
)
def test_signatures_say_keyword_only(cls: type) -> None:
    parameters = list(inspect.signature(cls).parameters.values())
    keep = POSITIONAL.get(cls, 0)
    assert [p.name for p in parameters] == _fields(cls)
    assert all(p.kind is p.POSITIONAL_OR_KEYWORD for p in parameters[:keep])
    assert all(p.kind is p.KEYWORD_ONLY for p in parameters[keep:])


def test_only_the_fields_given_by_position_are_named() -> None:
    with by_position("BlackOil", "api", "gas_sg"):
        fluid = BlackOil(32.0, 0.75, gor=80.0)
    assert fluid == BlackOil(api=32.0, gas_sg=0.75, gor=80.0)
    with by_position("VogelIPR", "flow_efficiency"):
        assert VogelIPR(20e6, 1e-3, 0.9) == VogelIPR(20e6, 1e-3, flow_efficiency=0.9)


def test_mistakes_are_still_type_errors() -> None:
    with pytest.raises(TypeError, match=r"AnnulusPressure\(\) takes 4 arguments"):  # with self
        AnnulusPressure(1.0, 2.0, 3.0, 4.0)
    with pytest.raises(TypeError, match="got 'api' by position and by keyword"):
        BlackOil(32.0, api=30.0, gas_sg=0.75, gor=80.0)
    with pytest.raises(TypeError, match="gor"):
        BlackOil(api=32.0, gas_sg=0.75)


@pytest.mark.parametrize("instance", INPUTS, ids=lambda instance: type(instance).__name__)
def test_copies_do_not_warn(instance: Any) -> None:
    # Warnings are errors here: none of these builds the object by position.
    for again in (
        pickle.loads(pickle.dumps(instance)),
        copy.deepcopy(instance),
        dataclasses.replace(instance),
    ):
        assert _values(again) == _values(instance)


# --- constructors ----------------------------------------------------------------------


def test_the_pressure_of_a_test_by_position() -> None:
    with by_position("LinearIPR.from_test", "pressure"):
        assert LinearIPR.from_test(20e6, 1e-3, 12e6) == LinearIPR.from_test(
            20e6, 1e-3, pressure=12e6
        )
    with by_position("VogelIPR.from_test", "pressure"):
        assert VogelIPR.from_test(20e6, 1e-3, 12e6, flow_efficiency=0.9) == VogelIPR.from_test(
            20e6, 1e-3, pressure=12e6, flow_efficiency=0.9
        )
    with by_position("FetkovichIPR.from_test", "pressure"):
        assert FetkovichIPR.from_test(20e6, 1e-3, 12e6, exponent=0.8) == FetkovichIPR.from_test(
            20e6, 1e-3, pressure=12e6, exponent=0.8
        )
    with by_position("FetkovichIPR.from_tests", "pressures"):
        assert FetkovichIPR.from_tests(20e6, [1e-3, 2e-3], [15e6, 8e6]) == FetkovichIPR.from_tests(
            20e6, [1e-3, 2e-3], pressures=[15e6, 8e6]
        )
    shape = {"bubble_point": 15e6, "water_cut": 0.3}
    with by_position("CompositeIPR.from_test", "pressure"):
        assert CompositeIPR.from_test(20e6, 1e-3, 12e6, **shape) == CompositeIPR.from_test(
            20e6, 1e-3, pressure=12e6, **shape
        )
    with by_position("WigginsIPR.from_test", "water_rate", "pressure"):
        assert WigginsIPR.from_test(20e6, 1e-3, 5e-4, 12e6) == WigginsIPR.from_test(
            20e6, 1e-3, water_rate=5e-4, pressure=12e6
        )


def test_the_roughness_of_a_pipe_by_position() -> None:
    with by_position("Pipe.vertical_well", "roughness"):
        assert Pipe.vertical_well(1500.0, 0.062, 1e-5) == Pipe.vertical_well(
            1500.0, 0.062, roughness=1e-5
        )
    with by_position("Pipe.straight", "roughness"):
        assert Pipe.straight(1500.0, 0.3, 0.062, 1e-5) == Pipe.straight(
            1500.0, 0.3, 0.062, roughness=1e-5
        )


def test_a_warning_of_a_constructor_points_at_its_caller() -> None:
    """The wrapper that takes the old form is a frame between the two."""
    with pytest.warns(CorrelationRangeWarning, match="Standing's curve") as record:
        VogelIPR.from_test(20e6, 1e-3, pressure=1e6, flow_efficiency=1.5)
    assert [w.filename for w in record] == [__file__]
