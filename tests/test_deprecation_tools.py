"""The helpers of ``rodlift._deprecate``, on functions and classes made for the test."""

# The old forms are called on purpose, and they are untyped.
# mypy: disable-error-code="call-arg, misc, attr-defined"

from __future__ import annotations

import importlib
import inspect
import math
import re
import sys
import types
import warnings
from collections.abc import Callable, Iterator
from dataclasses import KW_ONLY, dataclass
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

import rodlift
from rodlift import _deprecate
from rodlift._deprecate import (
    deprecated,
    deprecated_names,
    keyword_only_after,
    keyword_only_fields,
    message,
    renamed_arguments,
    renamed_attribute,
    renamed_field,
    renamed_method,
    warn_deprecated,
)

VERSIONS = {"since": "0.6.0", "removal": "2.0"}


def _warns(old: str, instead: str) -> Any:
    return pytest.warns(DeprecationWarning, match=re.escape(message(old, instead, **VERSIONS)))


# --- the message ---------------------------------------------------------------------


def test_message_names_both_versions() -> None:
    assert message("f(old=...)", "use new=...", since="0.6.0", removal="2.0") == (
        "f(old=...) is deprecated since rodlift 0.6.0 and will be removed in rodlift 2.0: "
        "use new=..."
    )


def test_every_deprecation_of_the_package_goes_through_the_helpers() -> None:
    # One text for all of them, with both versions: no module writes its own warning.
    package = Path(rodlift.__file__).parent
    own = [
        str(source.relative_to(package))
        for source in sorted(package.rglob("*.py"))
        if re.search(r"DeprecationWarning\s*[,)]", source.read_text(encoding="utf-8"))
    ]
    assert own == ["_deprecate.py"]


# --- arguments -----------------------------------------------------------------------


@renamed_arguments(**VERSIONS, tol="tolerance", n="count")
def solve(value: float, *, tolerance: float = 1e-6, count: int = 3) -> tuple[float, float, int]:
    return value, tolerance, count


def test_renamed_arguments() -> None:
    assert solve(1.0, tolerance=0.1, count=2) == (1.0, 0.1, 2)
    with _warns("solve(tol=...)", "use tolerance=..."):
        assert solve(1.0, tol=0.1) == (1.0, 0.1, 3)
    with pytest.warns(DeprecationWarning, match=r"solve\(") as record:
        assert solve(1.0, tol=0.1, n=2) == (1.0, 0.1, 2)
    assert len(record) == 2
    with pytest.raises(TypeError, match=r"solve\(\) got both 'n' \(deprecated\) and 'count'"):
        solve(1.0, n=2, count=2)
    assert list(inspect.signature(solve).parameters) == ["value", "tolerance", "count"]


@keyword_only_after(1, "diameter", "roughness", **VERSIONS)
def friction(velocity: float, *, diameter: float, roughness: float = 0.0) -> tuple[float, ...]:
    return velocity, diameter, roughness


class Section:
    @keyword_only_after(2, "diameter", **VERSIONS)
    def scaled(self, factor: float, *, diameter: float) -> float:
        return factor * diameter


def test_keyword_only_after() -> None:
    assert friction(2.0, diameter=0.1) == (2.0, 0.1, 0.0)
    with _warns("friction() with diameter by position", "pass diameter=..."):
        assert friction(2.0, 0.1) == (2.0, 0.1, 0.0)
    with _warns(
        "friction() with diameter, roughness by position", "pass diameter=..., roughness=..."
    ):
        assert friction(2.0, 0.1, 1e-5) == (2.0, 0.1, 1e-5)
    with pytest.raises(TypeError, match=r"friction\(\) takes 3 arguments"):
        friction(2.0, 0.1, 1e-5, 4.0)
    with pytest.raises(TypeError, match=r"friction\(\) got 'diameter' by position and by keyword"):
        friction(2.0, 0.1, diameter=0.2)
    # In a method, the count includes ``self``.
    with _warns("Section.scaled() with diameter by position", "pass diameter=..."):
        assert Section().scaled(2.0, 0.1) == 0.2
    assert Section().scaled(2.0, diameter=0.1) == 0.2


# --- dataclasses ---------------------------------------------------------------------


@keyword_only_fields(**VERSIONS)
@dataclass(frozen=True, slots=True)
class Result:
    rate: float
    _: KW_ONLY
    pressure: float
    stroke: float = 1.0
    status: str = "ok"


FIELDS = ("rate", "pressure", "stroke", "status")


def test_keyword_only_fields() -> None:
    new = Result(1.0, pressure=2.0, stroke=3.0)
    with _warns("Result() with pressure, stroke by position", "pass pressure=..., stroke=..."):
        assert Result(1.0, 2.0, 3.0) == new
    with pytest.raises(TypeError, match=r"Result\(\) takes 5 arguments"):  # with ``self``
        Result(1.0, 2.0, 3.0, "ok", 5.0)
    with pytest.raises(TypeError, match=r"Result\(\) got 'pressure' by position and by keyword"):
        Result(1.0, 2.0, pressure=2.0)
    assert list(inspect.signature(Result).parameters) == list(FIELDS)
    assert inspect.signature(Result).parameters["pressure"].kind is inspect.Parameter.KEYWORD_ONLY


@given(
    values=st.tuples(st.floats(-1e9, 1e9), st.floats(-1e9, 1e9), st.floats(-1e9, 1e9), st.text()),
    by_position=st.integers(0, 4),
)
def test_fields_by_position_give_the_object_of_the_keywords(
    values: tuple[float, float, float, str], by_position: int
) -> None:
    by_keyword: dict[str, Any] = dict(zip(FIELDS, values, strict=True))
    expected = Result(**by_keyword)
    args: tuple[Any, ...] = values[:by_position]
    kwargs = {name: by_keyword[name] for name in FIELDS[by_position:]}
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        assert Result(*args, **kwargs) == expected
    # ``rate`` stays positional: the warning is for the fields after it, and names them.
    assert len(record) == (by_position > 1)
    for warning in record:
        assert f"with {', '.join(FIELDS[1:by_position])} by position" in str(warning.message)


@dataclass(frozen=True, slots=True)
class Cylinder:
    bottom_pressure: float
    top_pressure: float

    @property
    def mean_pressure(self) -> float:
        return 0.5 * (self.bottom_pressure + self.top_pressure)

    def effect(self, fraction: float) -> float:
        return self.bottom_pressure + fraction * (self.top_pressure - self.bottom_pressure)

    @classmethod
    def from_mean(cls, mean: float, *, difference: float = 0.0) -> Cylinder:
        return cls(mean + 0.5 * difference, mean - 0.5 * difference)

    @staticmethod
    def area(diameter: float) -> float:
        return 0.25 * math.pi * diameter**2


renamed_field(Cylinder, "pressure_bottom", "bottom_pressure", **VERSIONS)
renamed_attribute(Cylinder, "average", "mean_pressure", **VERSIONS)
renamed_method(Cylinder, "counterbalance", "effect", **VERSIONS)
renamed_method(Cylinder, "from_average", "from_mean", **VERSIONS)
renamed_method(Cylinder, "piston_area", "area", **VERSIONS)


class WarmCylinder(Cylinder):
    def effect(self, fraction: float) -> float:
        return 2.0 * Cylinder.effect(self, fraction)


def test_renamed_field_and_attribute() -> None:
    new = Cylinder(bottom_pressure=2.0, top_pressure=1.0)
    with _warns("Cylinder(pressure_bottom=...)", "use bottom_pressure=..."):
        assert Cylinder(pressure_bottom=2.0, top_pressure=1.0) == new
    with _warns("Cylinder.pressure_bottom", "use bottom_pressure"):
        assert new.pressure_bottom == 2.0
    with _warns("Cylinder.average", "use mean_pressure"):
        assert new.average == 1.5
    assert inspect.getattr_static(Cylinder, "average").fset is None  # read-only
    assert Cylinder.average.__doc__ == "Deprecated alias of :attr:`mean_pressure`."


def test_renamed_method() -> None:
    cylinder = Cylinder(2.0, 1.0)
    with _warns("Cylinder.counterbalance()", "use effect()"):
        assert cylinder.counterbalance(0.5) == cylinder.effect(0.5) == 1.5
    with _warns("Cylinder.from_average()", "use from_mean()"):
        assert Cylinder.from_average(1.5, difference=1.0) == cylinder
    with _warns("Cylinder.piston_area()", "use area()"):
        assert Cylinder.piston_area(2.0) == Cylinder.area(2.0)
    with _warns("Cylinder.piston_area()", "use area()"):
        assert cylinder.piston_area(2.0) == Cylinder.area(2.0)
    # A subclass is served by its own method, and a class method builds the subclass.
    warm = WarmCylinder(2.0, 1.0)
    with _warns("Cylinder.counterbalance()", "use effect()"):
        assert warm.counterbalance(0.5) == 3.0
    with _warns("Cylinder.from_average()", "use from_mean()"):
        assert type(WarmCylinder.from_average(1.5)) is WarmCylinder


def test_an_alias_is_a_method_of_the_same_kind_with_the_same_arguments() -> None:
    assert Cylinder.counterbalance.__name__ == "counterbalance"
    assert Cylinder.counterbalance.__qualname__ == "Cylinder.counterbalance"
    assert Cylinder.counterbalance.__doc__ == "Deprecated alias of :meth:`effect`."
    assert isinstance(inspect.getattr_static(Cylinder, "from_average"), classmethod)
    assert isinstance(inspect.getattr_static(Cylinder, "piston_area"), staticmethod)
    for old, new in (("counterbalance", "effect"), ("from_average", "from_mean")):
        assert inspect.signature(getattr(Cylinder, old)) == inspect.signature(
            getattr(Cylinder, new)
        )
    # Looking at the members of the class, as the snapshot of the public API does, is silent.
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        names = [name for name, _ in inspect.getmembers(Cylinder)]
    assert {"average", "counterbalance", "from_average", "piston_area"} <= set(names)


# --- functions and classes that go away ---------------------------------------------


@deprecated(**VERSIONS, instead="use solve(); the grid no longer needs it")
def minimum_points(length: float, *, margin: int = 0) -> int:
    """Smallest number of points."""
    return int(length) + margin


@deprecated(**VERSIONS, instead="use Cylinder")
class Tank:
    def __init__(self, volume: float) -> None:
        self.volume = volume


@deprecated(**VERSIONS, instead="use Cylinder")
class Marker:
    pass


class SmallTank(Tank):
    pass


def test_deprecated_function() -> None:
    with _warns("minimum_points()", "use solve(); the grid no longer needs it"):
        assert minimum_points(3.7, margin=2) == 5
    assert minimum_points.__doc__ == "Smallest number of points."
    assert list(inspect.signature(minimum_points).parameters) == ["length", "margin"]


def test_deprecated_class() -> None:
    with _warns("Tank", "use Cylinder"):
        tank = Tank(2.0)
    assert isinstance(tank, Tank)
    assert tank.volume == 2.0
    assert list(inspect.signature(Tank).parameters) == ["volume"]
    with _warns("Tank", "use Cylinder"):
        assert isinstance(SmallTank(1.0), Tank)
    with _warns("Marker", "use Cylinder"):  # a class without an ``__init__`` of its own
        assert isinstance(Marker(), Marker)


# --- names of a module ---------------------------------------------------------------


@pytest.fixture
def module() -> Iterator[types.ModuleType]:
    toy = types.ModuleType("toy_wells")
    toy.Cylinder = Cylinder
    toy.__all__ = ["Cylinder"]
    toy.__getattr__ = deprecated_names(  # type: ignore[method-assign]
        "toy_wells",
        **VERSIONS,
        renamed={"AirCylinder": "Cylinder", "PI": "math.pi", "sibling": "rodlift.units.psi_to_pa"},
        removed={"LIMIT": (4, "the solver takes any number of sections")},
    )
    sys.modules["toy_wells"] = toy
    yield toy
    del sys.modules["toy_wells"]


def test_deprecated_names(module: types.ModuleType) -> None:
    with _warns("toy_wells.AirCylinder", "use toy_wells.Cylinder"):
        assert module.AirCylinder is Cylinder  # the same class: ``isinstance`` keeps working
    with _warns("toy_wells.PI", "use math.pi"):
        assert math.pi == module.PI
    with _warns("toy_wells.sibling", "use rodlift.units.psi_to_pa"):
        assert module.sibling is rodlift.units.psi_to_pa
    with _warns("toy_wells.LIMIT", "the solver takes any number of sections"):
        assert module.LIMIT == 4
    with pytest.raises(AttributeError, match="module 'toy_wells' has no attribute 'missing'"):
        _ = module.missing
    assert not hasattr(module, "missing")
    assert module.Cylinder is Cylinder  # a current name does not reach the hook


def test_deprecated_names_by_import(module: types.ModuleType) -> None:
    scope: dict[str, Any] = {"__name__": "user_script"}
    with _warns("toy_wells.AirCylinder", "use toy_wells.Cylinder"):
        exec("from toy_wells import AirCylinder", scope)
    assert scope["AirCylinder"] is Cylinder
    exec("from toy_wells import *", scope)
    assert "LIMIT" not in scope
    assert importlib.import_module("toy_wells") is module


# --- where the warning points ---------------------------------------------------------


def test_warnings_point_at_the_line_that_used_the_old_form(module: types.ModuleType) -> None:
    cylinder = Cylinder(2.0, 1.0)
    uses: list[Callable[[], object]] = [
        lambda: solve(1.0, tol=0.1),
        lambda: friction(2.0, 0.1),
        lambda: Result(1.0, 2.0),
        lambda: Cylinder(pressure_bottom=2.0, top_pressure=1.0),
        lambda: cylinder.pressure_bottom,
        lambda: cylinder.counterbalance(0.5),
        lambda: Cylinder.from_average(1.5),
        lambda: Cylinder.piston_area(2.0),
        lambda: minimum_points(3.0),
        lambda: Tank(2.0),
        lambda: module.AirCylinder,
        lambda: module.LIMIT,
    ]
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        for use in uses:
            use()
    assert [w.filename for w in record] == [__file__] * len(uses)
    assert [w.lineno for w in record] == [use.__code__.co_firstlineno for use in uses]
    assert {w.category for w in record} == {DeprecationWarning}


def test_a_warning_is_shown_once_for_each_line() -> None:
    # Python's default filter shows a warning once per location. With the location at the
    # user's line, two places that use an old form are two warnings, and a loop is one.
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("default")
        for _ in range(3):
            solve(1.0, tol=0.1)
        solve(1.0, tol=0.1)
    assert len(record) == 2


def test_a_script_gets_the_warning_and_no_other() -> None:
    # A script run as ``python script.py`` has no import specification, and Python 3.12
    # warns about that when it is handed the globals of such a module.
    scope: dict[str, Any] = {"__name__": "__main__", "__spec__": None, "solve": solve}
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        exec("solve(1.0, tol=0.1)", scope)
    assert [str(w.message) for w in record] == [
        message("solve(tol=...)", "use tolerance=...", **VERSIONS)
    ]


def test_what_counts_as_inside_the_package() -> None:
    assert _deprecate._inside("rodlift")
    assert _deprecate._inside("rodlift.rodpump.simulate")
    assert not _deprecate._inside("rodlift_tools")
    assert not _deprecate._inside("__main__")


def test_a_warning_from_the_top_of_the_stack_still_has_a_place() -> None:
    # Code run with globals that claim to be rodlift's (no frame outside it is found
    # before the stack ends) must warn all the same, not fail.
    scope = {"__name__": "rodlift.fake", "warn_deprecated": warn_deprecated}
    source = "def call():\n    warn_deprecated('x', 'use y', since='0.6.0', removal='2.0')\n"
    exec(source, scope)
    with pytest.warns(DeprecationWarning, match="x is deprecated since rodlift 0.6.0") as record:
        scope["call"]()  # type: ignore[operator]
    assert record[0].filename == __file__
