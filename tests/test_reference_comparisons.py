"""The comparisons with the reference data notice a wrong result (#535).

Each of the five comparisons, of the fluid properties, the flow correlations, the flow
patterns, the pressure traverses and the rod-pump simulator, is given results that are
wrong in one way, and has to fail for each of them:

* a result that ends early: a traverse without the last node of its march, a card without
  its last point, a column of a fluid property without its last value;
* a result in which one number is off by twice the tolerance of its comparison: the first
  and the last number that the comparison has of each quantity.

With the same number off by half the tolerance the comparison has to pass. That says that
the tolerance written in this file is the one of the comparison, and that what fails a
wrong result is the number that was changed. The tolerances are those of
``tests/reference/tolerances.toml``, and a number that a comparison has in its own lines
is written here a second time.

This file came with a comparison that did not notice: the one of the traverses compared
the nodes that a result had with as many of the reference, and passed a traverse that had
stopped after its first node.

The results are those of rodlift with the change made in them. Each comparison runs in a
copy of its module, so that what it is given here reaches no other test. A comparison
that has one value for each case of a file asks for each of them itself: its result
cannot end early, and the number that is off is in the first case and in the last.

A test of the fluid properties compares what it gives to ``assert_close``, and that is
where it is given other numbers: the tolerance is the one that the test gives with the
column, and this file does not say which entry of the tolerances a test has to take. A
test that left out an output of the reference, or the end of one, would pass like that, so
the last test of this file says that every number which the files have of a fluid property
is compared in some test.

The last part says what the comparisons reach: on the page *Verification status*, a method
for which there are no reference data has the mark † (#555).

This file imports ``refdata``, and so ``tests/mutation.py`` counts its tests among those
against the reference data.
"""

from __future__ import annotations

import dataclasses
import functools
import importlib
import importlib.util
import inspect
import json
import math
import re
import sys
import warnings
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from types import CodeType, FrameType, ModuleType
from typing import Any, NamedTuple

import numpy as np
import pytest

from mutation import reference_files
from refdata import PATTERNS, REFERENCE_DIR, assert_close, load_reference, tolerance
from rodlift import units as u
from rodlift.exceptions import RodliftWarning
from rodlift.flow import get_correlation, holdup
from rodlift.pvt import oil

TESTS = Path(__file__).parent
COMPARISONS = (
    "flow/test_flow_reference.py",
    "flow/test_patterns_reference.py",
    "pvt/test_pvt_reference.py",
    "rodpump/test_rodpump_reference.py",
    "traverse/test_traverse_reference.py",
)

Given = tuple[str, Any, bool]
"""What was done to a result, the result, and whether its comparison has to fail."""


def _copy(comparison: str) -> ModuleType:
    """A copy of the module of a comparison, which this file gives other results to."""
    path = TESTS / comparison
    spec = importlib.util.spec_from_file_location(f"given_{path.stem}", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FLOW, MAP, PVT, RODPUMP, TRAVERSE = (_copy(comparison) for comparison in COMPARISONS)


def _verdicts(compare: Callable[[Any], None], given: Iterable[Given]) -> None:
    """``compare`` fails every wrong result, and passes every one within the tolerance."""
    passed, failed, wrong_ones = [], [], 0
    for what, result, wrong in given:
        wrong_ones += wrong
        try:
            compare(result)
        except AssertionError:
            if not wrong:
                failed.append(what)
        else:
            if wrong:
                passed.append(what)
    assert wrong_ones
    assert not passed, f"wrong results that the comparison passed: {passed}"
    assert not failed, f"results within the tolerance that the comparison failed: {failed}"


def _off(quantity: str, place: str) -> Iterator[tuple[str, float, bool]]:
    """Half the tolerance, which passes, and twice the tolerance, which does not."""
    for factor in (0.5, 2.0):
        yield f"{quantity}, {place}: off by {factor} of the tolerance", factor, factor > 1.0


def _with(result: Any, name: str, place: int, value: float) -> Any:
    """``result`` with one number of one of its arrays replaced."""
    changed = np.array(getattr(result, name), dtype=float)
    changed[place] = value
    return dataclasses.replace(result, **{name: changed})


def _given(
    module: ModuleType, name: str, value: Any, test: Callable[..., None], *args: Any
) -> None:
    """Run a test of a comparison with ``value`` in the place of ``name`` of its module."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(module, name, value)
        test(*args)


def test_every_comparison_with_the_reference_data_is_given_wrong_results() -> None:
    # A file of tests that reads the reference data, as ``tests/mutation.py`` finds them,
    # is a comparison of this file, or one of the two that compare nothing with the data:
    # this file, and the one that reads where the data come from.
    others = {Path(__file__).name, "test_reference_provenance.py"}
    assert reference_files(TESTS.parent) == {f"tests/{file}" for file in {*COMPARISONS, *others}}


# --------------------------------------------------------------------------- #
# Pressure traverses
# --------------------------------------------------------------------------- #
def _traverses() -> dict[str, dict[str, Any]]:
    """The traverses that are given wrong results.

    Each one that the reference ended before the end of the pipe, and of those that it
    took to the end the first of each file from each end of the pipe.
    """
    chosen = {}
    for file, cases in (("gradient", TRAVERSE.CASES), ("gas-end", TRAVERSE.GAS_END)):
        to_the_end: set[str] = set()
        for index, case in enumerate(cases):
            start, stopped = case["inputs"]["start"], case["outputs"]["iexit"] == 1
            if stopped or start not in to_the_end:
                name = f"{file}-{index}-{case['inputs']['method']}-{start}"
                chosen[name + "-stopped" * stopped] = case
            if not stopped:
                to_the_end.add(start)
    return chosen


TRAVERSES = _traverses()


@functools.cache
def _traverse(name: str) -> Any:
    """The traverse of rodlift for one of the chosen cases."""
    return TRAVERSE._run(TRAVERSES[name]["inputs"])


def _first_nodes(traverse: Any, count: int) -> Any:
    """The traverse with the first ``count`` nodes of its march, and no other."""
    nodes = len(traverse.pressure)
    cut = {}
    for field in dataclasses.fields(traverse):
        value = getattr(traverse, field.name)
        if isinstance(value, (np.ndarray, tuple)) and len(value) in (nodes, nodes - 1):
            keep = max(count - (nodes - len(value)), 0)
            from_inlet = traverse.start == "inlet"
            cut[field.name] = value[:keep] if from_inlet else value[len(value) - keep :]
    return dataclasses.replace(traverse, **cut)


class _Incomplete:
    """A traverse that reached the end of the pipe, and says that it did not."""

    complete = False

    def __init__(self, traverse: Any) -> None:
        self.traverse = traverse

    def __getattr__(self, name: str) -> Any:
        return getattr(self.traverse, name)


def _wrong_traverses(case: dict[str, Any], right: Any) -> Iterator[Given]:
    out = case["outputs"]
    stopped = out["iexit"] == 1
    nodes = out["nodes"][:-1] if stopped else out["nodes"]  # as the comparison takes them
    rtol, atol = tolerance("traverse")
    count = len(right.pressure)

    def node(k: int) -> int:  # the place in an array of node k of the march
        return k if right.start == "inlet" else count - 1 - k

    def segment(k: int) -> int:
        return k if right.start == "inlet" else count - 2 - k

    # It ends early, or it says something else of its end.
    yield "without the last node of its march", _first_nodes(right, count - 1), True
    if count > 1:
        alone = _first_nodes(right, 1)
        yield "its first node alone", alone, True
        said = dataclasses.replace(alone, status="below_atmospheric")
        yield "its first node alone, and it says that it stopped", said, True
    unconverged = dataclasses.replace(right, status="not_converged")
    yield "it says that it did not converge", unconverged, True
    if not stopped:
        yield "it says that it is not complete", _Incomplete(right), True
    yield "it has no patterns", dataclasses.replace(right, pattern=None), True
    if stopped and right.status == "ok":
        # Beyond the last node of the reference, the pressure at the end is what is held.
        for atmospheres, wrong in ((2.99, False), (3.0, True)):
            end = _with(right, "pressure", node(count - 1), atmospheres * u.P_STANDARD)
            yield f"{atmospheres} atm at the end of the pipe", end, wrong

    # One number is off.
    ends = (("first", 0), ("last", len(nodes) - 1))
    p_ref = [nd["p"] + TRAVERSE.P_ATM for nd in nodes]
    of_pressure = atol + rtol * max(abs(p_ref[-1] - p_ref[0]), 1.0)
    for place, k in ends:
        for what, factor, wrong in _off("pressure", f"{place} node"):
            pressure = float(u.psi_to_pa(p_ref[k] + factor * of_pressure))
            yield what, _with(right, "pressure", node(k), pressure), wrong
        for what, factor, wrong in _off("temperature", f"{place} node"):
            temperature = float(u.degf_to_k(nodes[k]["t"] + factor * 1e-3))
            yield what, _with(right, "temperature", node(k), temperature), wrong
    between = (("first", 0), ("last", len(nodes) - 2)) if len(nodes) > 1 else ()
    for place, k in between:
        for what, factor, wrong in _off("holdup", f"{place} segment"):
            holdup = nodes[k + 1]["hl"] + factor * 50 * rtol
            yield what, _with(right, "holdup", segment(k), holdup), wrong
    # The patterns of the reference, with another one in the last segment, which the
    # comparison allows, and in the last two.
    for others in range(1, min(len(nodes) - 1, 2) + 1):
        pattern = list(right.pattern)
        for k, nd in enumerate(nodes[1:]):
            other = k >= len(nodes) - 1 - others
            pattern[segment(k)] = PATTERNS[(nd["pattern"] + other) % len(PATTERNS)]
        changed = dataclasses.replace(right, pattern=tuple(pattern))
        yield f"another pattern in {others} of the segments", changed, others > 1


@pytest.mark.parametrize("name", TRAVERSES)
def test_the_comparison_of_the_traverses_notices_a_wrong_one(name: str) -> None:
    case, right = TRAVERSES[name], _traverse(name)

    def compare(traverse: Any) -> None:
        test = TRAVERSE.test_traverse_matches_reference
        _given(TRAVERSE, "_run", lambda inputs: traverse, test, case)

    compare(right)
    _verdicts(compare, _wrong_traverses(case, right))


def test_the_traverses_given_wrong_results_are_of_every_kind() -> None:
    # A traverse that the reference took to the end, from each end of the pipe; one that
    # it stopped and rodlift too; and one that it stopped where rodlift reaches the end.
    kinds = set()
    for name, case in TRAVERSES.items():
        stopped = case["outputs"]["iexit"] == 1
        kinds.add(("stopped", _traverse(name).status) if stopped else case["inputs"]["start"])
    assert kinds == {"inlet", "outlet", ("stopped", "below_atmospheric"), ("stopped", "ok")}


# --------------------------------------------------------------------------- #
# Rod-pump simulator
# --------------------------------------------------------------------------- #
def _runs() -> list[Any]:
    """The runs that are given wrong results.

    The first of each kind (a pump that pumps, one through whose valves nothing goes, one
    whose plunger passes the standing valve), and each run that the comparison names.
    """
    chosen, kinds = [], set()
    for index, case in enumerate(RODPUMP.CASES):
        out = case["outputs"]
        kind = "tagging" if out["error"] == 2 else "not-pumping" if out["not_pumping"] else "ok"
        if kind not in kinds or index in RODPUMP.SECOND_CLOSING:
            chosen.append(pytest.param(index, case, id=f"{index}-{kind}"))
        kinds.add(kind)
    return chosen


def _part(run: Any, length: int, part: slice) -> Any:
    """The run with a part of each of its arrays of one length."""
    cut = {
        field.name: getattr(run, field.name)[part]
        for field in dataclasses.fields(run)
        if isinstance(getattr(run, field.name), np.ndarray)
        and len(getattr(run, field.name)) == length
    }
    return dataclasses.replace(run, **cut)


def _wrong_runs(index: int, case: dict[str, Any], right: Any) -> Iterator[Given]:
    out, x = case["outputs"], case["inputs"]
    rtol, atol = tolerance("rodpump")
    load = float(np.max(np.abs(out["surface_load"])))
    stroke = float(np.ptp(out["pump_position"])) or 1.0
    points, string = len(right.surface_load), len(right.depth)
    assert points != string
    closing = RODPUMP.SECOND_CLOSING.get(index)

    # It ends early, or it says something else of its end.
    yield "the cards without their last point", _part(right, points, slice(None, -1)), True
    yield "the envelope without the pump end", _part(right, string, slice(None, -1)), True
    yield "the envelope without the surface", _part(right, string, slice(1, None)), True
    other = "not_pumping" if right.status == "ok" else "ok"
    yield "another status", dataclasses.replace(right, status=other), True

    # One number of a card is off.
    for name, of in (
        ("surface_position", 1e-6),
        ("surface_load", rtol * load),
        ("pump_position", rtol * stroke + atol),
        ("pump_load", rtol * load),
    ):
        end = closing if closing is not None and name == "surface_load" else points
        for place, i in (("first", 0), ("last", end - 1)):
            for what, factor, wrong in _off(name, f"{place} point"):
                card = _with(right, name, i, out[name][i] + factor * of)
                if name == "pump_load":
                    # The envelope ends with the largest and the smallest load of the pump.
                    low, high = np.min(card.pump_load), np.max(card.pump_load)
                    card = _with(_with(card, "min_load", -1, low), "max_load", -1, high)
                yield what, card, wrong
    if closing is not None:
        # From the second closing on, a load is held to twice the tolerance of the others.
        last = out["surface_load"][-1] + 2.0 * (2.0 * rtol * load)
        after = _with(right, "surface_load", points - 1, last)
        yield "surface_load, last point: off by 2.0 of the tolerance", after, True

    # One number of the envelope is off. The reference lists it from the pump up, without
    # the pump end.
    stress = rtol * float(np.max(np.abs(out["max_stress"])))
    for name, of in (
        ("depth", 1e-3),
        ("min_load", rtol * load + atol),
        ("max_load", rtol * load + atol),
        ("min_stress", stress),
        ("max_stress", stress),
    ):
        for place, k in (("deepest", 0), ("shallowest", len(out[name]) - 1)):
            for what, factor, wrong in _off(name, f"{place} point"):
                yield what, _with(right, name, string - 2 - k, out[name][k] + factor * of), wrong

    # The envelope of rodlift has one point more, the pump end: it is the deepest, and it
    # has the smallest and the largest load of the pump card.
    above = _with(right, "depth", -1, right.depth[-2])
    yield "the pump end at the depth of the point above it", above, True
    for name, extreme in (("min_load", np.min), ("max_load", np.max)):
        at_the_pump = float(extreme(right.pump_load))
        of = max(1e-9 * abs(at_the_pump), 1e-6)
        for what, factor, wrong in _off(name, "pump end"):
            yield what, _with(right, name, -1, at_the_pump + factor * of), wrong

    # One of the numbers of the run is off. ``pytest.approx`` takes the larger of its two
    # tolerances, and 1e-12 where it is given a relative one alone.
    def number(name: str, reference: float, of: float, *same: str) -> Iterator[Given]:
        for what, factor, wrong in _off(name, "of the run"):
            value = reference + math.copysign(factor * of, reference)
            yield what, dataclasses.replace(right, **dict.fromkeys((name, *same), value)), wrong

    pressure, spacing = out["discharge_pressure"], out["min_valve_spacing"]
    yield from number("discharge_pressure", pressure, rtol * pressure)
    yield from number("min_valve_spacing", spacing, max(rtol * abs(spacing), 1e-5))
    if right.status == "pump_tagging":
        # The pump as it is spaced has no stroke, and the pump that was simulated has one.
        yield (
            "a stroke of the pump as it is spaced",
            dataclasses.replace(right, pump_stroke=right.respaced_pump_stroke),
            True,
        )
        yield (
            "no stroke of the pump that was simulated",
            dataclasses.replace(right, respaced_pump_stroke=0.0),
            True,
        )
        # The pump that was simulated delivers liquid when it has an effective stroke, and
        # then alone, and neither of the two is negative.
        for effective, rate, wrong in (
            (0.0, 0.0, False),
            (1e-9, 1e-9, False),
            (-1e-9, 0.0, True),
            (0.0, -1e-9, True),
            (1e-9, 0.0, True),
            (0.0, 1e-9, True),
        ):
            simulated = dataclasses.replace(
                right, respaced_effective_pump_stroke=effective, respaced_liquid_rate=rate
            )
            what = f"an effective stroke of {effective} and a rate of {rate}, simulated"
            yield what, simulated, wrong
        return
    displacement, rate = out["pump_displacement"], out["liquid_rate"]
    gross = displacement * (60.0 / x["spm"]) / (math.pi * x["plunger_d"] ** 2 / 4.0)
    effective = out["effective_pump_stroke"]
    yield from number("pump_displacement", displacement, max(rtol * displacement, 1e-12))
    # In a run that does not tag, the pump that was simulated is the pump as it is spaced.
    yield from number("pump_stroke", gross, max(rtol * gross, 1e-12), "respaced_pump_stroke")
    yield from number(
        "effective_pump_stroke",
        effective,
        max(rtol * abs(effective), rtol * gross),
        "respaced_effective_pump_stroke",
    )
    yield from number(
        "liquid_rate", rate, max(rtol * abs(rate), rtol * displacement), "respaced_liquid_rate"
    )
    # ... to the last bit: one of its three numbers alone makes it another pump.
    for name in ("respaced_pump_stroke", "respaced_effective_pump_stroke", "respaced_liquid_rate"):
        next_number = math.nextafter(getattr(right, name), math.inf)
        yield f"{name} alone", dataclasses.replace(right, **{name: next_number}), True


@pytest.mark.parametrize(("index", "case"), _runs())
def test_the_comparison_of_the_rod_pump_notices_a_wrong_run(
    index: int, case: dict[str, Any]
) -> None:
    right = RODPUMP.run_case(case["inputs"])

    def compare(run: Any) -> None:
        test = RODPUMP.test_rodpump_matches_reference
        _given(RODPUMP, "run_case", lambda inputs: run, test, index, case)

    compare(right)
    _verdicts(compare, _wrong_runs(index, case, right))


def test_the_runs_given_wrong_results_are_of_every_kind() -> None:
    chosen = {parameter.values[0]: parameter.id for parameter in _runs()}
    kinds = {name.partition("-")[2] for name in chosen.values()}
    assert kinds == {"ok", "not-pumping", "tagging"}
    assert RODPUMP.SECOND_CLOSING
    assert set(RODPUMP.SECOND_CLOSING) <= set(chosen)


# --------------------------------------------------------------------------- #
# Flow correlations
# --------------------------------------------------------------------------- #
def _wrong_gradients(name: str, cases: list[dict[str, Any]], right: list[Any]) -> Iterator[Given]:
    rtol, atol = tolerance("flow", name)
    for place, i in (("first", 0), ("last", len(cases) - 1)):
        reference = cases[i]["outputs"]
        for key in ("friction", "elevation", "acceleration", "holdup"):
            # A part of the gradient is held against the larger of the gradient and the
            # part, in the psi/ft of the reference, and the holdup against one.
            held = key == "holdup"
            scale = 1.0 if held else max(abs(reference["total"]), abs(reference[key]))
            for what, factor, wrong in _off(key, f"{place} state"):
                value = reference[key] + factor * (atol + rtol * scale)
                changed = {key: value if held else value * FLOW.PSI_FT}
                gradients = list(right)
                gradients[i] = dataclasses.replace(right[i], **changed)
                yield what, gradients, wrong


@pytest.mark.parametrize("name", FLOW.DATASETS)
def test_the_comparison_of_a_flow_correlation_notices_a_wrong_gradient(name: str) -> None:
    cases = load_reference("flow", name)["cases"]
    correlation = FLOW.get_correlation(name)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        right = [correlation(FLOW.build_state(case)) for case in cases]

    def compare(gradients: list[Any]) -> None:
        # The comparison asks for the gradient of each state of the file in turn.
        in_turn = iter(gradients)
        test = FLOW.test_flow_correlation_matches_reference
        _given(FLOW, "get_correlation", lambda name: lambda state: next(in_turn), test, name)

    compare(right)
    _verdicts(compare, _wrong_gradients(name, cases, right))


# --------------------------------------------------------------------------- #
# Flow patterns
# --------------------------------------------------------------------------- #
REAL = MAP.fp
"""``rodlift.flow.patterns``, which the comparison of the patterns asks."""
KEPT = {
    name: functools.cache(getattr(REAL, name))
    for name in (
        "flow_pattern",
        "_fluid",
        "upward_transitions",
        "stratified_liquid_level",
        "_film_holdup",
    )
}
"""The answers of rodlift, each computed once and kept from one wrong result to the next."""


class _Answers:
    """``rodlift.flow.patterns`` with other answers to some of the questions."""

    def __init__(self, **others: Callable[..., Any]) -> None:
        self.others = others

    def __getattr__(self, name: str) -> Any:
        return self.others.get(name) or KEPT.get(name) or getattr(REAL, name)


RIGHT = _Answers()


def _another(pattern: Any) -> Any:
    patterns = list(REAL.FlowPattern)
    return patterns[(patterns.index(pattern) + 1) % len(patterns)]


def _around(state: Any, place: Any) -> bool:
    """Whether ``state`` is ``place`` with velocities and a diameter within 0.1 % of its own.

    The comparison says that a case is at a boundary when the pattern changes within 0.01 %.
    """
    moved = ("vsl", "vsg", "diameter")
    there = dataclasses.replace(state, **{name: getattr(place, name) for name in moved})
    return bool(there == place) and all(
        math.isclose(getattr(state, name), getattr(place, name), rel_tol=1e-3) for name in moved
    )


def _wrong_patterns(data: dict[str, Any]) -> Iterator[Given]:
    cases, rough = data["cases"], bool(data["rough_wall"])
    states = [MAP._state(case["inputs"]) for case in cases]
    expected = [PATTERNS[case["outputs"]["pattern"]] for case in cases]
    agreeing = [
        i
        for i, (state, pattern) in enumerate(zip(states, expected, strict=True))
        if RIGHT.flow_pattern(state, rough_wall=rough) is pattern
    ]

    def far_from_a_boundary(i: int) -> _Answers:
        # Another pattern in one case, and around it too.
        def flow_pattern(state: Any, *, rough_wall: bool) -> Any:
            if _around(state, states[i]):
                return _another(expected[i])
            return RIGHT.flow_pattern(state, rough_wall=rough_wall)

        return _Answers(flow_pattern=flow_pattern)

    def at_a_boundary(count: int) -> _Answers:
        # Another pattern in some cases, and the one of the reference around each.
        others = {states[i]: _another(expected[i]) for i in agreeing[:count]}

        def flow_pattern(state: Any, *, rough_wall: bool) -> Any:
            if state in others:
                return others[state]
            return RIGHT.flow_pattern(state, rough_wall=rough_wall)

        return _Answers(flow_pattern=flow_pattern)

    yield "another pattern in the first case", far_from_a_boundary(agreeing[0]), True
    yield "another pattern in the last case", far_from_a_boundary(agreeing[-1]), True
    # One case in two hundred may be at a boundary.
    allowed = len(cases) // 200 - (len(cases) - len(agreeing))
    assert allowed > 0
    yield "as many cases at a boundary as are allowed", at_a_boundary(allowed), False
    yield "one more case at a boundary than is allowed", at_a_boundary(allowed + 1), True


def _wrong_maps(data: dict[str, Any]) -> Iterator[Given]:
    cases, rough = data["cases"], bool(data["rough_wall"])
    states = [MAP._state(case["inputs"]) for case in cases]

    def ends(held: Callable[[int], bool]) -> list[tuple[str, int]]:
        # The first and the last case of the file of which the comparison holds a number.
        found = [i for i in range(len(cases)) if held(i)]
        return [("first", found[0]), ("last", found[-1])] if found else []

    def upward(i: int) -> bool:
        return bool(cases[i]["inputs"]["ang"] > 15.0)

    def off_the_jump(i: int) -> bool:
        # The comparison leaves out a transition that lies on the jump of the friction.
        if not upward(i):
            return False
        answer = RIGHT.upward_transitions(states[i], rough_wall=rough)
        fluid = RIGHT._fluid(states[i], rough)
        return not MAP._on_friction_jump(fluid, answer.vsl_dispersed, answer.vsg_dispersed)

    def level(i: int) -> bool:
        return bool(-89.9 < cases[i]["inputs"]["ang"] <= 15.0)

    def film(i: int) -> bool:
        return bool(cases[i]["inputs"]["ang"] <= -89.9 and cases[i]["outputs"]["level"] > 0.0)

    def transitions(i: int, name: str, value: float) -> _Answers:
        def upward_transitions(state: Any, *, rough_wall: bool) -> Any:
            answer = RIGHT.upward_transitions(state, rough_wall=rough_wall)
            return dataclasses.replace(answer, **{name: value}) if state == states[i] else answer

        return _Answers(upward_transitions=upward_transitions)

    def liquid_level(i: int, value: float) -> _Answers:
        def stratified_liquid_level(state: Any, *, rough_wall: bool) -> Any:
            if state == states[i]:
                return value
            return RIGHT.stratified_liquid_level(state, rough_wall=rough_wall)

        return _Answers(stratified_liquid_level=stratified_liquid_level)

    def film_holdup(i: int, value: float) -> _Answers:
        here = (RIGHT._fluid(states[i], rough), states[i].vsl, states[i].vsg)

        def _film_holdup(*asked: Any) -> Any:
            return value if asked == here else RIGHT._film_holdup(*asked)

        return _Answers(_film_holdup=_film_holdup)

    for name, relative, held in (
        ("vsg_annular", 5e-6, upward),
        ("vsg_annular_min", 5e-6, upward),
        ("vsl_dispersed", 1e-4, off_the_jump),
        ("vsg_dispersed", 1e-4, off_the_jump),
    ):
        for place, i in ends(held):
            reference = cases[i]["outputs"][name]
            assert math.isfinite(reference)
            assert reference > 0.0
            for what, factor, wrong in _off(name, f"{place} case"):
                yield what, transitions(i, name, reference * (1.0 + factor * relative)), wrong
    for place, i in ends(level):
        for what, factor, wrong in _off("level", f"{place} case"):
            yield what, liquid_level(i, cases[i]["outputs"]["level"] + factor * 2e-6), wrong
    for place, i in ends(film):
        thickness = cases[i]["outputs"]["level"]
        holdup = 4.0 * (thickness - thickness * thickness)
        for what, factor, wrong in _off("film holdup", f"{place} case"):
            yield what, film_holdup(i, holdup + factor * 1e-5), wrong


@pytest.mark.parametrize("name", MAP.DATASETS)
@pytest.mark.parametrize(
    ("test", "wrong"),
    [
        (MAP.test_flow_pattern_matches_reference, _wrong_patterns),
        (MAP.test_map_quantities_match_reference, _wrong_maps),
    ],
    ids=["patterns", "quantities"],
)
def test_the_comparison_of_the_flow_patterns_notices_a_wrong_map(
    name: str, test: Callable[[str], None], wrong: Callable[[dict[str, Any]], Iterator[Given]]
) -> None:
    def compare(answers: _Answers) -> None:
        _given(MAP, "fp", answers, test, name)

    compare(RIGHT)
    _verdicts(compare, wrong(load_reference("flow_patterns", name)))


# --------------------------------------------------------------------------- #
# Fluid properties
# --------------------------------------------------------------------------- #
def _property_tests() -> list[Any]:
    """Each test of the fluid properties, with each of its parameters."""
    found = []
    for name, test in sorted(vars(PVT).items()):
        if not name.startswith("test_"):
            continue
        marks = [mark for mark in getattr(test, "pytestmark", ()) if mark.name == "parametrize"]
        if not marks:
            found.append(pytest.param(test, (), id=name))
            continue
        (mark,) = marks
        found += [
            pytest.param(test, (value,), id=f"{name}-{value if isinstance(value, str) else i}")
            for i, value in enumerate(mark.args[1])
        ]
    return found


def _content(case: dict[str, Any]) -> str:
    """What a case of the reference is known by: no two of them are the same.

    The object would not do. ``tests/mutation.py`` empties the caches before each test, and a
    case that was read when a file of tests was imported is then another object when it is
    read again.
    """
    return json.dumps(case, sort_keys=True)


class _Read(np.ndarray[Any, np.dtype[np.float64]]):
    """The numbers of an output of the reference, which know the case that each is of.

    A part of them knows its cases too, and what a calculation makes of them is no longer
    an output of the reference.
    """

    output: str | None = None
    cases: Any = None  # the case of each number, by its content

    def __array_finalize__(self, parent: Any) -> None:
        self.output = getattr(parent, "output", None)
        self.cases = getattr(parent, "cases", None)

    def __getitem__(self, key: Any) -> Any:
        part = super().__getitem__(key)
        if isinstance(part, _Read) and self.cases is not None:
            part.cases = self.cases[key]
        return part

    def __array_ufunc__(self, ufunc: Any, method: str, *inputs: Any, **kwargs: Any) -> Any:
        plain = [np.asarray(value) if isinstance(value, _Read) else value for value in inputs]
        return getattr(ufunc, method)(*plain, **kwargs)


class Column(NamedTuple):
    """What a test of the fluid properties gives to ``assert_close``."""

    label: str
    actual: Any
    expected: Any
    rtol: float
    atol: float
    output: str | None  # the output of the reference that ``expected`` is, if it is one
    cases: tuple[str, ...]  # and the case of each of its numbers, by its content


def _columns(test: Callable[..., None], parameters: tuple[Any, ...]) -> list[Column]:
    """The columns that a test of the fluid properties compares, in their order."""
    columns: list[Column] = []
    column_of = PVT._col

    def read(cases: list[dict[str, Any]], section: str, name: str) -> Any:
        column = column_of(cases, section, name)
        if section != "outputs":
            return column
        output = column.view(_Read)
        output.output = name
        output.cases = np.array([_content(case) for case in cases], dtype=object)
        return output

    def kept(actual: Any, expected: Any, rtol: float, atol: float, label: str = "") -> None:
        numbers = np.array(actual, dtype=float), np.array(expected, dtype=float)
        output = getattr(expected, "output", None)
        cases = () if output is None else tuple(expected.cases)
        assert output is None or len(cases) == len(numbers[1])
        columns.append(Column(label, *numbers, rtol, atol, output, cases))
        assert_close(actual, expected, rtol, atol, label)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(PVT, "_col", read)
        patch.setattr(PVT, "assert_close", kept)
        test(*parameters)
    return columns


def _wrong_columns(column: Column) -> Iterator[Given]:
    yield f"{column.label} without its last value", column.actual[:-1], True
    for place, i in (("first", 0), ("last", len(column.expected) - 1)):
        of = column.atol + column.rtol * abs(column.expected[i])
        assert of > 0.0
        for what, factor, wrong in _off(column.label, f"{place} value"):
            numbers = column.actual.copy()
            numbers[i] = column.expected[i] + factor * of
            yield what, numbers, wrong


def _column_verdicts(column: Column) -> None:
    assert column.actual.shape == column.expected.shape == (len(column.expected),)

    def compare(numbers: Any) -> None:
        # The comparison of the test: what it gave to ``assert_close``, with other numbers.
        assert_close(numbers, column.expected, column.rtol, column.atol, column.label)

    compare(column.actual)
    _verdicts(compare, _wrong_columns(column))


@pytest.mark.parametrize(("test", "parameters"), _property_tests())
def test_the_comparison_of_a_fluid_property_notices_a_wrong_column(
    test: Callable[..., None], parameters: tuple[Any, ...]
) -> None:
    columns = _columns(test, parameters)
    # A column can have no number in one test (see the test after this one), and a test
    # has at least one column with numbers.
    with_numbers = [column for column in columns if len(column.expected)]
    assert with_numbers
    for column in with_numbers:
        _column_verdicts(column)


def test_every_number_of_the_fluid_properties_is_compared_in_some_test() -> None:
    # What a test of the fluid properties compares is what it gives to ``assert_close``:
    # an output of the reference that it leaves out, or the end of one, is missed here.
    compared: set[tuple[str, str]] = set()
    others: Counter[str] = Counter()
    numbers_of_others: Counter[str] = Counter()
    for parameter in _property_tests():
        test, parameters = parameter.values
        for column in _columns(test, parameters):
            if column.output is None:
                others[column.label] += 1
                numbers_of_others[column.label] += len(column.expected)
            else:
                compared.update((case, column.output) for case in column.cases)
    left: dict[tuple[str, str], list[int]] = {}
    known: list[str] = []
    for path in sorted((REFERENCE_DIR / "pvt").glob("*.json")):
        for index, case in enumerate(load_reference("pvt", path.stem)["cases"]):
            known.append(_content(case))
            for output in case["outputs"]:
                if (known[-1], output) not in compared:
                    left.setdefault((path.stem, output), []).append(index)
    assert len(set(known)) == len(known)
    # Two kinds of numbers of the reference have nothing to be compared with. The gas of
    # an oil without gas has no properties, and the compressibility of the oil is that of
    # an oil above its bubble point.
    cases = load_reference("pvt", "black_oil")["cases"]
    without_gas = [i for i, case in enumerate(cases) if case["fluid"]["gor"] <= 0.0]
    not_above = [
        i
        for i, case in enumerate(cases)
        if case["fluid"]["gor"] <= 0.0 or case["outputs"]["pb"] > case["inputs"]["p"]
    ]
    assert without_gas
    assert len(without_gas) < len(not_above) < len(cases)
    assert left == {
        ("black_oil", "bg"): without_gas,
        ("black_oil", "co"): not_above,
        ("black_oil", "mu_gas"): without_gas,
        ("black_oil", "z"): without_gas,
    }
    # One column is not an output of the reference: the oil volume of rodlift above the
    # bubble point, which a fluid with gas has when its compressibility is A/p.
    integrated = {
        json.dumps(case["fluid"], sort_keys=True)
        for case in cases
        if case["fluid"]["gor"] > 0.0
        and case["fluid"]["correlations"]["oil_compressibility"] == "vazquez_beggs"
    }
    assert others == {"bo of rodlift": len(integrated)}
    assert numbers_of_others["bo of rodlift"] > 0


# --------------------------------------------------------------------------- #
# What the comparisons reach
# --------------------------------------------------------------------------- #
VERIFICATION = TESTS.parent / "docs" / "verification.md"
PUBLIC = json.loads((TESTS / "public_api.json").read_text(encoding="utf-8"))
needs_the_page = pytest.mark.skipif(not VERIFICATION.is_file(), reason="needs the documentation")


def _evidence(section: str) -> dict[str, bool]:
    """A table of *Evidence by method*: the first cell of each row, and whether it has the mark."""
    text = VERIFICATION.read_text(encoding="utf-8")
    table = text.partition(f"\n### {section}\n")[2].partition("\n#")[0]
    rows = [line.split(" | ") for line in table.splitlines() if line.startswith("| ")]
    assert rows[0][1] == "Evidence"
    return {cells[0].removeprefix("| "): "†" in cells[1] for cells in rows[1:]}


@functools.cache
def _run_by_the_comparisons() -> frozenset[CodeType]:
    """The functions that run in the comparisons: for a case of every kind that a file has."""
    kinds = ("temperature_model", "liquid_density_method", "liquid_viscosity_method", "flanigan")
    pipes = [case["inputs"] for case in (*TRAVERSE.CASES, *TRAVERSE.GAS_END)]
    traverses = {tuple(x[kind] for kind in kinds): x for x in pipes}
    ran: set[CodeType] = set()

    def note(frame: FrameType, event: str, _: object) -> None:
        if event == "call":
            ran.add(frame.f_code)

    before = sys.getprofile()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        sys.setprofile(note)
        try:
            for name in FLOW.DATASETS:
                get_correlation(name)(FLOW.build_state(load_reference("flow", name)["cases"][0]))
            for test, parameters in (each.values for each in _property_tests()):
                test(*parameters)
            for given in traverses.values():
                TRAVERSE._run(given)
            for _, case in (each.values for each in _runs()):
                RODPUMP.run_case(case["inputs"])
        finally:
            sys.setprofile(before)
    return frozenset(ran)


def _code_of(owner: Any) -> set[CodeType]:
    """The code of a function, of the methods of a class, or of all that a module defines.

    Of the package alone: from Python 3.13 on every data class has a method of
    ``dataclasses``, which runs for all of them.
    """
    if inspect.ismodule(owner):
        own = [each for each in vars(owner).values() if inspect.getmodule(each) is owner]
        return set().union(*map(_code_of, own))
    if inspect.isclass(owner):
        return set().union(*map(_code_of, vars(owner).values()))
    function = inspect.unwrap(getattr(owner, "fget", None) or getattr(owner, "__func__", owner))
    ours = inspect.isfunction(function) and function.__module__.partition(".")[0] == "rodlift"
    return {function.__code__} if ours else set()


def _named(name: str) -> Any:
    """A module of the package, or the public function or class of that name."""
    if name.startswith("rodlift."):
        return importlib.import_module(name)
    module = next(module for module, names in PUBLIC.items() if name in names)
    return getattr(importlib.import_module(module), name)


@needs_the_page
def test_a_method_without_reference_data_has_its_mark() -> None:
    """A row is about the first name in it: a comparison runs it, or the row has the mark."""
    ran = _run_by_the_comparisons()
    for item, marked in _evidence("Wells and rod pump").items():
        code = _code_of(_named(re.findall(r"`([\w.]+)`", item)[0]))
        assert code, item
        assert marked == ran.isdisjoint(code), item
    marks = {
        name: marked
        for item, marked in _evidence("Holdup methods (`liquid_holdup`)").items()
        for name in re.findall(r"`(\w+)`", item)
    }
    assert set(marks) == set(holdup.HOLDUP_METHODS)
    for name, marked in marks.items():
        assert marked == ran.isdisjoint(_code_of(getattr(holdup, f"_{name}"))), name


@needs_the_page
def test_the_comparisons_do_not_notice_the_dead_oil_compressibility(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """It runs in them as a lower limit, which no oil of the data reaches: with a limit of
    next to nothing every comparison of a fluid property passes."""
    marked = [item for item, mark in _evidence("Fluid properties").items() if mark]
    assert marked == ["Dead-oil compressibility (`dead_oil_compressibility`)"]
    assert _code_of(oil._dead_oil_compressibility_field) <= _run_by_the_comparisons()
    before = oil.dead_oil_compressibility(330.0, 30.0)
    monkeypatch.setattr(oil, "_dead_oil_compressibility_field", lambda t, _: np.full_like(t, 1e-12))
    assert oil.dead_oil_compressibility(330.0, 30.0) < 1e-6 * before
    for test, parameters in (each.values for each in _property_tests()):
        test(*parameters)


@needs_the_page
def test_the_pipes_of_the_reference_data_have_one_section() -> None:
    assert "The pipes of the reference data have one section" in VERIFICATION.read_text("utf-8")
    pipes = [case["inputs"] for case in (*TRAVERSE.CASES, *TRAVERSE.GAS_END)]
    assert all(type(x[key]) is float for x in pipes for key in ("comp", "angv", "dtub"))
