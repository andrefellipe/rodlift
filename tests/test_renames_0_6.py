"""Names that 0.6.0 changed still work until 2.0, with a DeprecationWarning (#85)."""

# These tests use the old, untyped forms on purpose.
# mypy: disable-error-code="call-arg, misc, attr-defined, arg-type, comparison-overlap"
# mypy: disable-error-code="operator, unreachable, call-overload"

from __future__ import annotations

import pickle
import re
import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import numpy as np
import pytest

import rodlift.rodpump
import rodlift.rodpump.design
from rodlift._deprecate import FormerIntEnum, message
from rodlift.exceptions import UnitsWarning
from rodlift.flow import FlowRegime
from rodlift.flow.patterns import FlowPattern
from rodlift.nodal import tubing_outflow
from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    CONVENTIONAL_UNIT_AVERAGE,
    RodPumpResult,
    SurfaceMotion,
    UnitGeometry,
    UnitRating,
    check_pumping_unit,
    critical_pumping_speed,
    gas_column_pressure,
    parse_unit_designation,
    pump_intake_pressure,
)
from rodlift.traverse import Pipe

IN = 0.0254


@contextmanager
def renamed(old: str, instead: str) -> Iterator[None]:
    """One warning of a name deprecated in 0.6.0, at the line of this file that used it."""
    text = re.escape(message(old, instead, since="0.6.0", removal="2.0"))
    with pytest.warns(DeprecationWarning, match=text) as record:
        yield
    assert [w.filename for w in record] == [__file__]


def _card(stroke: float) -> RodPumpResult:
    theta = np.linspace(0.0, 2.0 * np.pi, 73)
    zeros = np.zeros(2)
    return RodPumpResult(
        surface_position=0.5 * stroke * (1.0 - np.cos(theta)),
        surface_load=40e3 + 20e3 * np.sin(theta),
        pump_position=zeros, pump_load=zeros, depth=zeros, min_load=zeros, max_load=zeros,
        min_stress=zeros, max_stress=zeros, min_valve_spacing=0.0, pump_displacement=0.0,
        liquid_rate=0.0, discharge_pressure=0.0,
    )  # fmt: skip


def test_geometry_of_the_pumping_unit() -> None:
    new = critical_pumping_speed(2.0, geometry="class_iii")
    assert new == critical_pumping_speed(2.0, "class_iii")
    with renamed("critical_pumping_speed(unit=...)", "use geometry=..."):
        assert critical_pumping_speed(2.0, unit="class_iii") == new
    card = _card(86.0 * IN)
    checked = check_pumping_unit("C-228D-213-86", card, geometry="air_balanced")
    with renamed("check_pumping_unit(unit=...)", "use geometry=..."):
        old = check_pumping_unit("C-228D-213-86", card, unit="air_balanced")
    assert repr(old) == repr(checked)  # repr: a NaN field never compares equal
    assert checked.critical_speed == pytest.approx(
        critical_pumping_speed(86.0 * IN, "air_balanced")
    )


@pytest.mark.parametrize("module", [rodlift.rodpump, rodlift.rodpump.design])
def test_critical_speed_unit_is_unit_geometry(module: Any) -> None:
    with pytest.warns(DeprecationWarning, match=r"CriticalSpeedUnit is deprecated .* 2\.0") as rec:
        assert module.CriticalSpeedUnit is UnitGeometry
    assert [w.filename for w in rec] == [__file__]
    assert "CriticalSpeedUnit" not in module.__all__
    with pytest.raises(AttributeError):
        _ = module.NoSuchName


def test_letters_of_the_unit_rating() -> None:
    rating = parse_unit_designation("M-320D-213-120")
    assert (rating.geometry_letter, rating.reduction_letter) == ("M", "D")
    assert rating.unit_geometry == "class_iii"
    with renamed("UnitRating.geometry", "use geometry_letter"):
        assert rating.geometry == "M"
    with renamed("UnitRating.reduction", "use reduction_letter"):
        assert rating.reduction == "D"
    with renamed("UnitRating.critical_speed_unit", "use unit_geometry"):
        assert rating.critical_speed_unit == "class_iii"
    with renamed("UnitRating(geometry=...)", "use geometry_letter=..."):
        old = UnitRating(1e5, 1e5, 3.0, geometry="C")
    assert old == UnitRating(1e5, 1e5, 3.0, geometry_letter="C")
    with renamed("UnitRating(reduction=...)", "use reduction_letter=..."):
        assert UnitRating(1e5, 1e5, 3.0, reduction="D").reduction_letter == "D"
    # By position the letters are where they were.
    assert UnitRating(1e5, 1e5, 3.0, "C", "D") == UnitRating(
        1e5, 1e5, 3.0, geometry_letter="C", reduction_letter="D"
    )


def test_bottomhole_temperature_of_the_outflow() -> None:
    well = Pipe.vertical_well(depth=1500.0, diameter=2.441 * IN)
    fluid = BlackOil(api=35.0, gas_sg=0.7, gor=100.0, water_cut=0.2)
    kw: dict[str, Any] = {"wellhead_pressure": 1.0e6, "surface_temperature": 300.0, "segments": 8}
    new = tubing_outflow(well, fluid, bottomhole_temperature=350.0, **kw)
    with renamed("tubing_outflow(bottom_temperature=...)", "use bottomhole_temperature=..."):
        old = tubing_outflow(well, fluid, bottom_temperature=350.0, **kw)
    assert old(1e-3) == new(1e-3)
    with pytest.raises(TypeError, match="both"):
        tubing_outflow(well, fluid, bottom_temperature=350.0, bottomhole_temperature=350.0, **kw)
    # The wrapper that takes the old name does not move the other warnings of the function.
    with pytest.warns(UnitsWarning, match="bottomhole_temperature") as record:
        tubing_outflow(well, fluid, bottomhole_temperature=80.0, **kw)
    assert [w.filename for w in record] == [__file__]


def test_segments_of_the_annulus_columns() -> None:
    column: dict[str, Any] = {"surface_temperature": 300.0, "bottom_temperature": 340.0}
    new = gas_column_pressure(2e6, 1000.0, 0.7, segments=7, **column)
    with renamed("gas_column_pressure(steps=...)", "use segments=..."):
        assert gas_column_pressure(2e6, 1000.0, 0.7, steps=7, **column) == new
    well: dict[str, Any] = {
        "liquid_density": 850.0, "surface_temperature": 300.0, "pump_temperature": 340.0,
        "gas_sg": 0.7,
    }  # fmt: skip
    intake = pump_intake_pressure(2e6, 500.0, 1500.0, segments=9, **well)
    with renamed("pump_intake_pressure(steps=...)", "use segments=..."):
        assert pump_intake_pressure(2e6, 500.0, 1500.0, steps=9, **well) == intake
    # The wrapper that takes the old name does not move the other warnings of the functions.
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        gas_column_pressure(2e6, 1000.0, 0.7, surface_temperature=30.0, bottom_temperature=340.0)
        pump_intake_pressure(2e6, 500.0, 1500.0, **(well | {"pump_temperature": 70.0}))
    units = [w for w in caught if w.category is UnitsWarning]
    assert ["surface_temperature" in str(units[0].message), len(units)] == [True, 2]
    assert "pump_temperature" in str(units[1].message)
    assert [w.filename for w in units] == [__file__] * 2


def test_fourier_coefficients_of_the_surface_motion() -> None:
    new = SurfaceMotion(
        stroke_length=2.0, strokes_per_minute=8.0,
        cosine_coefficients=(0.0,), sine_coefficients=(0.5,), position_offset=0.5,
    )  # fmt: skip
    assert new == SurfaceMotion.harmonic(stroke_length=2.0, strokes_per_minute=8.0)
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        old = SurfaceMotion(stroke_length=2.0, strokes_per_minute=8.0, a=(0.0,), b=(0.5,), c0=0.5)
    assert old == new
    assert [(w.category, w.filename) for w in record] == [(DeprecationWarning, __file__)] * 3
    assert sorted(str(w.message) for w in record) == [
        message(f"SurfaceMotion({o}=...)", f"use {n}=...", since="0.6.0", removal="2.0")
        for o, n in (
            ("a", "cosine_coefficients"),
            ("b", "sine_coefficients"),
            ("c0", "position_offset"),
        )
    ]
    with renamed("SurfaceMotion.a", "use cosine_coefficients"):
        assert new.a == (0.0,)
    with renamed("SurfaceMotion.b", "use sine_coefficients"):
        assert new.b == (0.5,)
    with renamed("SurfaceMotion.c0", "use position_offset"):
        assert new.c0 == 0.5


def test_default_coefficients_under_the_field_names() -> None:
    names = ["cosine_coefficients", "sine_coefficients", "position_offset"]
    assert list(CONVENTIONAL_UNIT_AVERAGE) == names
    assert len(CONVENTIONAL_UNIT_AVERAGE) == 3
    assert "position_offset" in repr(CONVENTIONAL_UNIT_AVERAGE)
    default = SurfaceMotion(stroke_length=2.0, strokes_per_minute=8.0)
    assert SurfaceMotion(
        stroke_length=2.0, strokes_per_minute=8.0, **CONVENTIONAL_UNIT_AVERAGE
    ) == (default)
    for old, new in zip(("a", "b", "c0"), names, strict=True):
        with renamed(f"the key {old!r} of the coefficients", f"use {new!r}"):
            assert CONVENTIONAL_UNIT_AVERAGE[old] == getattr(default, new)
    with pytest.raises(KeyError):
        CONVENTIONAL_UNIT_AVERAGE["c1"]


REGIME_NUMBERS = {
    "UNKNOWN": 0, "LIQUID": 1, "BUBBLE": 2, "SLUG": 3, "TRANSITION": 4, "ANNULAR": 5,
    "STRATIFIED": 6, "GAS": 7, "DISPERSED": 8, "CHURN": 9,
}  # fmt: skip
PATTERN_NUMBERS = {
    "SINGLE_PHASE": 0, "STRATIFIED_SMOOTH": 1, "STRATIFIED_WAVY": 2, "ANNULAR": 3, "SLUG": 4,
    "DISPERSED_BUBBLE": 5, "BUBBLE": 6,
}  # fmt: skip
"""The values of the two classes in 0.5.0, written out: they must not move."""


@pytest.mark.parametrize(
    ("cls", "numbers"), [(FlowRegime, REGIME_NUMBERS), (FlowPattern, PATTERN_NUMBERS)]
)
def test_regimes_and_patterns_have_names_for_values(
    cls: type[FormerIntEnum], numbers: dict[str, int]
) -> None:
    assert [m.name for m in cls] == list(numbers)
    name = cls.__name__
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # nothing here is deprecated
        for member in cls:
            assert member.value == member.name.lower()
            assert cls(member.value) is member
            assert cls[member.name] is member
            assert pickle.loads(pickle.dumps(member)) is member
            assert member == member
            assert not member != member  # noqa: SIM202
            assert member != member.value  # a member is not its name
            assert {member: 1}[member] == 1
        assert len(set(cls)) == len(numbers)
        assert str(cls("slug")) == f"{name}.SLUG"
        assert cls.SLUG is not cls.ANNULAR
        assert cls.SLUG != cls.ANNULAR
        with pytest.raises(ValueError, match="is not a valid"):
            cls("no such name")
        # Two members have no order (#312), and the docstring says so with the replacement.
        with pytest.raises(TypeError):
            _ = cls.SLUG < cls.ANNULAR
        with pytest.raises(TypeError):
            sorted([cls.SLUG, cls.ANNULAR])
        with pytest.raises(TypeError):
            max(cls.SLUG, cls.ANNULAR)
        backwards = list(cls)[::-1]
        assert sorted(backwards, key=list(cls).index) == list(cls)
        assert "The members have no order" in (cls.__doc__ or "")
        assert f"key=list({name}).index" in (cls.__doc__ or "")
    for member in cls:
        number = numbers[member.name]
        with renamed(f"{name}({number})", f"use {name}.{member.name} or {name}({member.value!r})"):
            assert cls(number) is member
        with renamed(f"the number of a {name}", "use the member, its name or its value"):
            assert int(member) == number
        with renamed(f"the comparison of a {name} with an integer", f"compare it with a {name}"):
            assert member == number
        with pytest.warns(DeprecationWarning, match="comparison"):  # noqa: PT031
            by_number: dict[Any, str] = {number: "found"}
            assert by_number[member] == "found"  # hashed as its number was
    slug = cls.SLUG
    n = numbers["SLUG"]
    with renamed(f"the number of a {name}", "use the member, its name or its value"):
        assert list(range(10))[slug] == n
    with pytest.warns(DeprecationWarning, match="comparison") as record:  # noqa: PT031
        assert slug != n + 1
        assert slug < n + 1
        assert slug <= n
        assert slug > n - 1
        assert slug >= np.int64(n)
        assert not slug < n
    assert len(record) == 6
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # a number that no member had: an error, no warning
        with pytest.raises(ValueError, match="42 is not a valid"):
            cls(42)


def test_a_regime_is_not_a_pattern() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert FlowRegime.SLUG != FlowPattern.SLUG
        assert FlowRegime.ANNULAR != FlowPattern.ANNULAR  # 5 and 3 in 0.5.0
        assert FlowRegime.UNKNOWN != FlowPattern.SINGLE_PHASE  # both 0 in 0.5.0
