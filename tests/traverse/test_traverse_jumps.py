"""A traverse along a jump of the pressure gradient, and the bound on its work (#268).

Where the gradient on each side of a jump takes the pressure back across it, the pressure of
the pipe stays at the pressure of the jump, which moves along the pipe with the temperature
and the elevation. The march with chosen steps follows it in long steps; a segment of equal
length that holds the jump is judged by the error that the jump can cause in it; and a march
with chosen steps evaluates the gradient a bounded number of times.
"""

from __future__ import annotations

import math
import re
import warnings
from typing import Any

import numpy as np
import pytest

import rodlift.traverse.march as march
from rodlift.exceptions import ConvergenceWarning, InvalidInputError, RodliftWarning
from rodlift.pvt import BlackOil
from rodlift.traverse import Pipe, PipeSection, TraverseResult, pressure_traverse

# The wells of the issue say where their correlations leave the data of a viscosity or of a
# chart, which is not what these tests are about.
pytestmark = pytest.mark.filterwarnings("ignore::rodlift.exceptions.CorrelationRangeWarning")

DAY = 86_400.0
# Beggs & Brill, the default: from 68 to 337 m the pressure stays at the boundary between
# segregated and intermittent flow, where the gradient jumps from about 2.0 to 1.3 kPa/m.
WELL_A = Pipe.vertical_well(depth=400.0, diameter=0.0506)
OIL_A = BlackOil(api=21.4, gas_sg=0.71, gor=632.0)
A: dict[str, Any] = {
    "liquid_rate": 17.1 / DAY, "pressure": 1.84e6, "inlet_temperature": 398.0,
    "outlet_temperature": 294.0,
}  # fmt: skip
# Chierici et al. from the wellhead down, as tubing_outflow marches: from 267 to 613 m the
# pressure stays where the gradient of their slug flow jumps between about 0.6 and 2.8 kPa/m.
WELL_B = Pipe.vertical_well(depth=2000.0, diameter=0.062)
OIL_B = BlackOil(api=25.0, gas_sg=0.72, gor=1375.0, water_cut=0.16)
B: dict[str, Any] = {
    "liquid_rate": 2.5 / DAY, "pressure": 275e3, "start": "outlet", "inlet_temperature": 380.0,
    "outlet_temperature": 297.0, "method": "chierici",
}  # fmt: skip
STRETCH = re.compile(
    r"jumps across the solution of (\d+) segments? between ([\d.]+) and ([\d.]+) m"
)


def _run(pipe: Pipe, fluid: BlackOil, **kw: Any) -> tuple[TraverseResult, list[str]]:
    """The traverse, and what it said with a ConvergenceWarning."""
    with warnings.catch_warnings(record=True) as said:
        warnings.simplefilter("always", RodliftWarning)
        r = pressure_traverse(pipe, fluid, **kw)
    return r, [str(w.message) for w in said if issubclass(w.category, ConvergenceWarning)]


def _stretch(r: TraverseResult) -> tuple[int, float, float]:
    """The segments that hold a jump, and from where to where, of the one note of a result."""
    (note,) = r.diagnostics
    assert note.category is RodliftWarning
    found = STRETCH.search(note.message)
    assert found is not None, note.message
    return int(found[1]), float(found[2]), float(found[3])


def test_a_traverse_follows_a_change_of_regime_in_long_steps() -> None:
    """Well A: 74 steps, where it took 3,588 steps of 7.6 cm.

    The steps along the boundary were refused until they were centimetres long: their
    estimate had the jump in it, which they do not cross. Each estimate was then added up
    to 172 kPa. The end pressure is within its estimate of the one with a tolerance a
    thousand times smaller, which agrees with 400 equal segments within 2 Pa.
    """
    r, said = _run(WELL_A, OIL_A, **A)
    tight, _ = _run(WELL_A, OIL_A, error_tolerance=1e-7, **A)
    equal, _ = _run(WELL_A, OIL_A, segments=400, **A)
    assert r.status == tight.status == "ok"
    assert said == []
    assert len(r.holdup) < 150
    assert abs(r.end_pressure - tight.end_pressure) <= r.pressure_error < 2.0e3
    assert abs(tight.end_pressure - equal.end_pressure) < 5.0
    assert {regime.name for regime in r.regime} == {"STRATIFIED", "SLUG"}
    _, first, last = _stretch(r)
    assert first == pytest.approx(68.4, abs=1.0)
    assert last == pytest.approx(337.2, abs=1.0)


def test_a_traverse_from_the_wellhead_follows_a_jump_of_chierici() -> None:
    """Well B: under 400 steps, where it took 23,528 steps and about a minute."""
    r, said = _run(WELL_B, OIL_B, **B)
    equal, _ = _run(WELL_B, OIL_B, segments=2000, **B)
    assert r.status == "ok"
    assert said == []
    assert len(r.holdup) < 400
    assert abs(r.end_pressure - equal.end_pressure) <= r.pressure_error
    _, first, last = _stretch(r)
    assert first == pytest.approx(267.3, abs=2.0)
    assert last == pytest.approx(613.0, abs=2.0)


def test_equal_segments_that_hold_a_jump_are_judged_by_the_error_that_it_can_cause() -> None:
    """In segments of 1 m of well A the jump changes the pressure change by 716 Pa.

    That is more than the 1e-4 of the pressure that ``error_tolerance`` allows by default,
    170 Pa: the traverse is ``"not_converged"``, as every segment that held a jump made it
    before. With 1e-3 it is within, and the traverse is ``"ok"``, with a note of where.
    The pressures are the same.
    """
    strict, said = _run(WELL_A, OIL_A, segments=400, **A)
    loose, nothing = _run(WELL_A, OIL_A, segments=400, error_tolerance=1e-3, **A)
    assert strict.status == "not_converged"
    assert strict.diagnostics == ()
    assert said[0] == (
        "segment 70 of 400, 69 to 70 m from the start of the traverse, did not converge: the "
        "pressure gradient jumps across the solution (e.g. at a flow-regime change), and the "
        "jump changes the pressure change of the segment by 716 Pa, more than the 170 Pa "
        "allowed (error_tolerance); shorter segments allow for it"
    )
    assert len(said) == 217
    assert loose.status == "ok"
    assert nothing == []
    assert _stretch(loose) == (217, 69.0, 337.0)
    np.testing.assert_array_equal(loose.pressure, strict.pressure)
    assert math.isnan(loose.pressure_error)


def test_an_equal_segment_out_of_iterations_is_not_converged_without_a_jump() -> None:
    """A segment that runs out of iterations away from any jump is not judged as one.

    A 2,000 m well of 62 mm in ten segments of 200 m, solved in three iterations: the
    first segment needs a fourth.
    """
    well = Pipe.vertical_well(depth=2000.0, diameter=0.062)
    oil = BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3)
    r, said = _run(
        well, oil, liquid_rate=300 / DAY, pressure=1.5e6, start="outlet",
        inlet_temperature=353.15, outlet_temperature=303.15, segments=10, max_iterations=3,
    )  # fmt: skip
    assert r.status == "not_converged"
    assert r.complete
    assert r.diagnostics == ()
    assert said == [
        "segment 1 of 10, 0 to 200 m from the start of the traverse, did not converge in 3 "
        "iterations"
    ]


def test_a_traverse_at_its_bound_of_work_marches_the_rest_in_equal_segments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With a bound of 2,500 evaluations, the rest of well B in segments of 125 m at most."""
    monkeypatch.setattr(march, "_EVALUATIONS", 1_500)  # and 1,000 for the one section
    r, said = _run(WELL_B, OIL_B, **B)
    assert r.status == "not_converged"
    assert r.complete
    assert math.isnan(r.pressure_error)
    found = re.fullmatch(
        r"the traverse reached its bound of 2,500 evaluations of the pressure gradient "
        r"([\d.]+) m from its start, where its steps were [\d.]+ m long; the remaining "
        r"([\d.]+) m are marched in (\d+) equal segments, without an estimate of their error",
        said[0],
    )
    assert found is not None, said[0]
    where, left, n = float(found[1]), float(found[2]), int(found[3])
    assert where + left == pytest.approx(2000.0, abs=0.01)  # each to six digits
    assert n == math.ceil(left / 125.0)
    # The march started at the wellhead: the rest is next to the inlet, the bottom.
    lengths = np.diff(r.distance)[:n]
    np.testing.assert_allclose(lengths, lengths[0], rtol=1e-9)
    assert lengths.sum() == pytest.approx(left, abs=0.01)
    assert r.distance[0] == 0.0
    assert r.distance[-1] == 2000.0


NO_WELL = Pipe.vertical_well(depth=1500.0, diameter=2.54e28)
"""A pipe in which no step meets its tolerance from a pressure next to zero (issue #428)."""
NEXT_TO_ZERO: dict[str, Any] = {
    "liquid_rate": 1.0 / 86_400.0, "pressure": 1.0e-294, "start": "outlet",
    "inlet_temperature": 343.15, "outlet_temperature": 298.15,
}  # fmt: skip


def test_a_traverse_marches_the_rest_in_equal_segments_after_twenty_steps_above_tolerance() -> None:
    r, said = _run(NO_WELL, OIL_B, **NEXT_TO_ZERO)
    assert (r.status, r.complete) == ("not_converged", True)
    assert math.isnan(r.pressure_error)
    kept = [text for text in said if "keeps an error estimate of" in text]
    assert len(kept) == 20
    found = re.fullmatch(
        r"the traverse kept 20 steps with an error estimate above the one allowed, the last "
        r"([\d.]+) m from its start, where its steps were 1.5e-05 m long; the remaining "
        r"([\d.]+) m are marched in 16 equal segments, without an estimate of their error",
        said[20],
    )
    assert found is not None, said[20]
    # Twenty steps of 1e-8 of the pipe, each marched as its two halves; then the rest.
    assert float(found[1]) == pytest.approx(20 * 1.5e-5, rel=1e-3)
    assert r.pressure.size == 1 + 2 * 20 + 16


def test_a_traverse_chooses_its_steps_to_the_end_with_nineteen_of_them_above_tolerance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pipe of nineteen and a half of the smallest steps: eighteen, and one with the rest."""
    short = Pipe.vertical_well(depth=19.5 * 1.5e-5, diameter=2.54e28)
    monkeypatch.setattr(march, "_SMALLEST_STEP", 1.0 / 19.5)
    r, said = _run(short, OIL_B, **NEXT_TO_ZERO)
    assert (r.status, r.pressure.size) == ("not_converged", 1 + 2 * 19)
    assert len(said) == 19
    assert all("keeps an error estimate of" in text for text in said)
    assert r.pressure_error > 0.0


def test_the_rest_of_a_pipe_of_sections_is_marched_a_sixteenth_of_each_at_a_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The bound is reached in the first section marched; the second is not begun."""
    monkeypatch.setattr(march, "_EVALUATIONS", 60)
    monkeypatch.setattr(march, "_EVALUATIONS_PER_SECTION", 0)
    pipe = Pipe(
        (
            PipeSection(length=1200.0, inclination=math.pi / 2, diameter=0.062),
            PipeSection(length=800.0, inclination=math.pi / 2, diameter=0.0759),
        )
    )
    kw = {**B, "method": "beggs_brill"}
    r, said = _run(pipe, OIL_B, **kw)
    found = re.search(r"the remaining ([\d.]+) m are marched in (\d+) equal segments", said[0])
    assert found is not None, said[0]
    left, n = float(found[1]), int(found[2])
    assert left > 1200.0  # the bound came in the section at the wellhead, of 800 m
    in_the_first = left - 1200.0
    assert n == math.ceil(in_the_first / 50.0) + 16
    lengths = np.diff(r.distance)[:n]  # from the bottom: the section of 1,200 m first
    np.testing.assert_allclose(lengths[:16], 75.0, rtol=1e-9)
    np.testing.assert_allclose(lengths[16:], lengths[16], rtol=1e-9)
    assert lengths[16:].sum() == pytest.approx(in_the_first, abs=0.01)
    assert np.min(np.abs(r.distance - 1200.0)) == 0.0
    assert r.status == "not_converged"
    assert r.complete


def test_error_tolerance_down_to_1e_12() -> None:
    """Steps of 1e-12 of the pressure: the segments are solved to 1e-8, and no jump is seen.

    Solved to 1e-12, the solver took the rounding of the gradient, up to 4e-12 of the
    pressure change, for a jump in 18 of its segments. Below 1e-12 the error of a step nears the
    rounding of the pressure: 1e-15 did not end, and is refused.
    """
    pipe = Pipe.vertical_well(depth=300.0, diameter=0.062)
    oil = BlackOil(api=35.0, gas_sg=0.8, gor=80.0)
    kw: dict[str, Any] = {
        "liquid_rate": 300 / DAY, "pressure": 1.0e6, "start": "outlet",
        "inlet_temperature": 350.0, "outlet_temperature": 300.0,
    }  # fmt: skip
    fine, said = _run(pipe, oil, error_tolerance=1e-12, **kw)
    coarse, _ = _run(pipe, oil, error_tolerance=1e-8, **kw)
    assert fine.status == coarse.status == "ok"
    assert said == []
    assert fine.diagnostics == ()
    assert abs(fine.end_pressure - coarse.end_pressure) <= coarse.pressure_error
    assert fine.pressure_error < 0.01
    for below in (1e-13, 1e-20):
        with pytest.raises(InvalidInputError, match="error_tolerance must be at least 1e-12"):
            pressure_traverse(pipe, oil, error_tolerance=below, **kw)
