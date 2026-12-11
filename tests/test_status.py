"""One way to report that a calculation did not succeed (#83)."""

from __future__ import annotations

import dataclasses
import math
import pickle
import re
from pathlib import Path
from typing import Any, get_args

import numpy as np
import pytest

from rodlift._status import MEANINGS
from rodlift.exceptions import InvalidInputError, RodliftError, StatusError
from rodlift.nodal import NodalResult, NodalStatus, OperatingPointStatus, RodPumpOperatingPoint
from rodlift.rodpump import RodPumpResult, RodPumpStatus
from rodlift.traverse import TraverseResult, TraverseStatus

DOCS = Path(__file__).parent.parent / "docs"
STATUS_TYPES = {
    TraverseResult: TraverseStatus,
    RodPumpResult: RodPumpStatus,
    NodalResult: NodalStatus,
    RodPumpOperatingPoint: OperatingPointStatus,
}


def _pump(status: str) -> RodPumpResult:
    zeros = np.zeros(2)
    return RodPumpResult(
        surface_position=zeros, surface_load=zeros, pump_position=zeros, pump_load=zeros,
        depth=zeros, min_load=zeros, max_load=zeros, min_stress=zeros, max_stress=zeros,
        min_valve_spacing=0.1, pump_displacement=1e-3, liquid_rate=1e-3,
        discharge_pressure=1e7, status=status,  # type: ignore[arg-type]
    )  # fmt: skip


def _result(cls: type, status: str) -> Any:
    """A result of ``cls`` with ``status``; its values do not matter here."""
    if cls is RodPumpResult:
        return _pump(status)
    if cls is NodalResult:
        return NodalResult(rate=1e-3, pressure=1e7, status=status)  # type: ignore[arg-type]
    if cls is RodPumpOperatingPoint:
        return RodPumpOperatingPoint(
            rate=1e-3, intake_pressure=1e6, bottomhole_pressure=1e6, slippage=0.0,
            pump=_pump("ok"), status=status,  # type: ignore[arg-type]
        )  # fmt: skip
    one, none = np.ones(1), np.zeros(0)
    return TraverseResult(
        distance=one, elevation=one, pressure=one, temperature=one, holdup=none, regime=(),
        friction=none, elevation_gradient=none, acceleration=none, vsl=none, vsg=none,
        rho_l=none, rho_g=none, iterations=(), status=status,  # type: ignore[arg-type]
    )  # fmt: skip


def test_one_list_of_status_names() -> None:
    """Every status that a result can have is in the list, and nothing else is."""
    names = {name for alias in STATUS_TYPES.values() for name in get_args(alias)}
    assert names == set(MEANINGS)
    assert next(iter(MEANINGS)) == "ok"
    with pytest.raises(TypeError):
        MEANINGS["new"] = "a status of one's own"  # type: ignore[index]


# A source distribution holds the tests without the documentation.
@pytest.mark.skipif(not DOCS.is_dir(), reason="no docs folder")
@pytest.mark.parametrize("page", ["scope.md", "scope.pt-BR.md"])
def test_the_documentation_lists_the_same_names(page: str) -> None:
    text = (DOCS / page).read_text(encoding="utf-8")
    table = text[text.index("\n| Status | ") :].strip().split("\n\n")[0]
    rows = dict(re.findall(r"^\| `(\w+)` \| (.+) \|$", table, flags=re.MULTILINE))
    assert list(rows) == list(MEANINGS)
    if page == "scope.md":
        assert rows == {name: text[0].upper() + text[1:] for name, text in MEANINGS.items()}


@pytest.mark.parametrize("cls", STATUS_TYPES, ids=lambda cls: cls.__name__)
def test_every_result_with_a_status_reports_it_alike(cls: type) -> None:
    for status in get_args(STATUS_TYPES[cls]):
        result = _result(cls, status)
        assert result.ok == (status == "ok")
        if status == "ok":
            result.raise_for_status()  # nothing happens
            continue
        expected = f"{cls.__name__} has the status {status!r}: {MEANINGS[status]}"
        with pytest.raises(StatusError, match=re.escape(expected)) as caught:
            result.raise_for_status()
        assert caught.value.status == status


@pytest.mark.parametrize("cls", STATUS_TYPES, ids=lambda cls: cls.__name__)
def test_a_result_has_one_of_its_statuses(cls: type) -> None:
    """A result made by hand or with ``dataclasses.replace`` has a known status (#287)."""
    expected = f"{cls.__name__} has no status 'finished'; its statuses are 'ok', "
    with pytest.raises(InvalidInputError, match=re.escape(expected)):
        dataclasses.replace(_result(cls, "ok"), status="finished")
    with pytest.raises(InvalidInputError, match=re.escape(expected)):
        _result(cls, "finished")


def test_status_error() -> None:
    error = StatusError(
        "TraverseResult has the status 'critical_flow': choked", status="critical_flow"
    )
    assert isinstance(error, RodliftError)
    assert isinstance(error, ValueError)  # as every error of rodlift
    again = pickle.loads(pickle.dumps(error))
    assert type(again) is StatusError
    assert (str(again), again.status) == (str(error), "critical_flow")


def test_a_result_built_without_the_new_fields() -> None:
    """Results that code built itself before 0.6.0 still build: what is new is NaN."""
    pump = _pump("ok")
    new = (
        pump.respaced_pump_stroke,
        pump.respaced_effective_pump_stroke,
        pump.respaced_liquid_rate,
    )
    assert all(math.isnan(value) for value in new)
    assert math.isnan(_result(NodalResult, "ok").last_rate)
    assert math.isnan(_result(RodPumpOperatingPoint, "ok").last_intake_pressure)
