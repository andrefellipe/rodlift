"""Warnings are collected inside and issued once, at the line of the caller (#88)."""

from __future__ import annotations

import ast
import gc
import subprocess
import sys
import threading
import warnings
from collections.abc import Callable, Iterator
from pathlib import Path
from types import FrameType
from typing import Any

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

import rodlift
from rodlift import _report
from rodlift._report import (
    Reading,
    arithmetic,
    collect,
    distinct,
    emit,
    once,
    plain,
    relay,
    report,
    report_reading,
)
from rodlift.exceptions import (
    ConvergenceWarning,
    CorrelationRangeWarning,
    Diagnostic,
    RodliftWarning,
    SimulationWarning,
    UnitsWarning,
)
from rodlift.flow import FlowState
from rodlift.flow import holdup as holdup_module
from rodlift.inflow import LinearIPR
from rodlift.nodal import operating_point, tubing_outflow
from rodlift.pvt import BlackOil, oil
from rodlift.pvt.gas import z_factor
from rodlift.traverse import Pipe

SRC = Path(rodlift.__file__).parent
FINITE = st.floats(allow_nan=False, allow_infinity=False)


def test_a_report_is_a_warning_at_the_line_of_the_caller() -> None:
    with pytest.warns(SimulationWarning, match="^something about the result$") as record:
        report("something about the result", SimulationWarning)
    assert [w.filename for w in record] == [__file__]


def test_collected_reports_are_not_warnings() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with collect() as said:
            report("first", SimulationWarning)
            report("second", CorrelationRangeWarning)
            report("first", SimulationWarning)
            assert [d.message for d in said] == ["first", "second", "first"]
    assert all(isinstance(d, Diagnostic) for d in said)
    assert distinct(said) == ((SimulationWarning, "first"), (CorrelationRangeWarning, "second"))


def test_collectors_nest_and_end_with_their_block() -> None:
    with collect() as outer:
        report("to the outer one", RodliftWarning)
        with collect() as inner:
            report("to the inner one", RodliftWarning)
        try:
            with collect() as failed:
                report("before the error", RodliftWarning)
                raise ZeroDivisionError
        except ZeroDivisionError:
            pass
        report("to the outer one again", RodliftWarning)
    assert [d.message for d in inner] == ["to the inner one"]
    assert [d.message for d in failed] == ["before the error"]
    assert [d.message for d in outer] == ["to the outer one", "to the outer one again"]
    with pytest.warns(RodliftWarning, match="no collector is left"):
        report("no collector is left", RodliftWarning)


# --- a call that is interrupted (#305) ----------------------------------------------------
# An exception raised from a signal handler, such as KeyboardInterrupt, arrives between
# any two bytecodes: also between two steps of a block of ``collect``. Until #305 a block
# that was ended there could leave its list in the context variable, and from then on
# nothing that rodlift reported in that interpreter was a warning.


@pytest.fixture
def no_collector_left() -> Iterator[None]:
    """A test that fails here does not leave a collector to the tests after it."""
    try:
        yield
    finally:
        _report._collector.set(None)


def _enters_a_block_and_is_gone() -> list[Diagnostic]:
    """What an interruption can make of a block: entered, and never left."""
    return collect().__enter__()


@pytest.mark.usefixtures("no_collector_left")
def test_a_collector_that_was_left_behind_is_not_used() -> None:
    left = _enters_a_block_and_is_gone()
    assert _report._collector.get() is not None  # the state that the issue found
    with pytest.warns(RodliftWarning, match="^said after the interruption$") as record:
        report("said after the interruption", RodliftWarning)
    assert [w.filename for w in record] == [__file__]
    assert _report._collector.get() is None  # taken out by the report that found it
    also_left = _enters_a_block_and_is_gone()
    relay([Diagnostic(RodliftWarning, "nobody collects: dropped")])
    assert _report._collector.get() is None
    assert left == also_left == []


def _enters_two_blocks_and_is_gone() -> list[list[Diagnostic]]:
    """A block inside a block, as a traverse has them, and neither is left."""
    outer = collect().__enter__()
    return [outer, _enters_a_block_and_is_gone()]


@pytest.mark.usefixtures("no_collector_left")
def test_a_report_goes_to_the_block_that_still_runs() -> None:
    """Past the collectors that were left behind inside it, however many."""
    with collect() as running:
        left = _enters_two_blocks_and_is_gone()
        report("to the block that runs", RodliftWarning)
        left += _enters_two_blocks_and_is_gone()
        relay([Diagnostic(RodliftWarning, "relayed to it")])
        left += _enters_two_blocks_and_is_gone()
        with collect() as inner:  # a new block finds the one that runs around it
            report("to the new block", RodliftWarning)
        report("to the block that runs, again", RodliftWarning)
    assert [d.message for d in running] == [
        "to the block that runs",
        "relayed to it",
        "to the block that runs, again",
    ]
    assert [d.message for d in inner] == ["to the new block"]
    assert len(left) == 6
    assert all(reports == [] for reports in left)
    assert _report._collector.get() is None
    left = _enters_two_blocks_and_is_gone()  # and with no block that runs
    with pytest.warns(RodliftWarning, match="no collector is left"):
        report("no collector is left", RodliftWarning)
    assert left == [[], []]
    assert _report._collector.get() is None


@pytest.mark.usefixtures("no_collector_left")
def test_a_block_that_ends_puts_back_what_it_found() -> None:
    """A value and not a token: the block around one that was left behind repairs it."""
    with collect():
        with collect():
            _enters_a_block_and_is_gone()
            assert _report._collector.get() is not None
        inside = _report._collector.get()
        assert inside is not None
        assert inside.owner is sys._getframe()
    assert _report._collector.get() is None


class _Interrupt(BaseException):
    """What a signal handler raises in the code that it interrupts."""


def _collects_inside() -> None:
    with collect() as said:
        report("from a block inside", RodliftWarning)
    relay(said)


@once
def _says_a_thing_twice() -> None:
    report("the chart ends here", RodliftWarning)
    report("the chart ends here", RodliftWarning)


def _collects() -> None:
    """The shape of a public function: blocks inside a block, and what they said passed on."""
    with collect() as said:
        report("first", RodliftWarning)
        for _ in range(2):
            _collects_inside()
        _says_a_thing_twice()
        with collect():
            report("of a trial: dropped", RodliftWarning)
    for category, message in distinct(said):
        report(message, category)


def _run(function: Callable[[], object], *, interrupt_at: int | None = None) -> tuple[bool, int]:
    """Run ``function`` and raise in it before one of its bytecodes, counted from zero.

    Returns whether it was interrupted, and the number of bytecodes that it began. Every
    function that it calls counts, those of rodlift included: a trace function is told of
    each bytecode, and an exception that it raises is raised in the code that it traces,
    as one of a signal handler is.

    The garbage collector is off meanwhile. A collection runs the functions of
    ``gc.callbacks`` (Hypothesis has one there) between two bytecodes of ``function``:
    theirs would be counted with its own, and an interruption raised in one of them is
    lost, since Python does not pass on what such a function raises.
    """
    count = 0

    def trace(frame: FrameType, event: str, arg: Any) -> Any:
        nonlocal count
        frame.f_trace = trace  # before the next line, or Python 3.12 sends no bytecode
        frame.f_trace_opcodes = True
        if event == "opcode":
            if count == interrupt_at:
                raise _Interrupt
            count += 1
        return trace

    before = sys.gettrace()
    collecting = gc.isenabled()
    gc.disable()
    sys.settrace(trace)
    try:
        function()
    except _Interrupt:
        return True, count
    finally:
        sys.settrace(before)
        if collecting:
            gc.enable()
    return False, count


@pytest.mark.usefixtures("no_collector_left")
def test_an_interruption_at_any_bytecode_leaves_no_collector() -> None:
    """Every bytecode of a function that collects is tried, those of ``collect`` included.

    The function is interrupted twice at each: inside a block that still runs afterwards,
    where the next report has to go to that block, and inside none, as a call that the
    user interrupts, after which the next report has to be a warning. The collector of
    before #305, a generator that put back a token, lost each of the two at 38 of its 827
    bytecodes on Python 3.12, and at 38 to 43 of 784 to 968 on 3.11 to 3.15.
    """
    with collect():
        _run(_collects)  # Python 3.12 traces no bytecode of a function the first time
        whole, bytecodes = _run(_collects)
    assert not whole
    assert bytecodes > 200
    interrupted = 0
    for step in range(bytecodes):
        with collect() as around:
            stopped, done = _run(_collects, interrupt_at=step)
            report("to the block around", RodliftWarning)
        assert around[-1] == (RodliftWarning, "to the block around"), step
        assert _report._collector.get() is None, step
        assert done == (step if stopped else bytecodes)
        interrupted += stopped

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # what the function passes on when it ends
            _run(_collects, interrupt_at=step)
        with pytest.warns(RodliftWarning, match="^after the interruption$"):
            report("after the interruption", RodliftWarning)
        assert _report._collector.get() is None, step
    assert interrupted > 0.9 * bytecodes


def test_no_garbage_is_collected_inside_the_function_that_is_traced() -> None:
    """A collection there would run its callbacks among the bytecodes of the function.

    Seen once on Linux with Python 3.12: the interruption was raised in the callback
    that Hypothesis keeps in ``gc.callbacks``, where Python ignores it, and the test
    above failed for an exception that nobody could catch. The function here makes more
    lists than the collector waits for, with a callback that counts its collections.
    """
    collections = 0
    seen: list[int] = []

    def callback(phase: str, info: dict[str, int]) -> None:
        nonlocal collections
        collections += phase == "start"

    def makes_garbage() -> None:
        seen.append(collections)
        lists: list[list[int]] = [[] for _ in range(1000)]
        seen.append(collections + len(lists) - 1000)

    collecting, thresholds = gc.isenabled(), gc.get_threshold()
    gc.callbacks.append(callback)
    gc.enable()
    gc.set_threshold(10, *thresholds[1:])
    try:
        makes_garbage()
        assert seen[1] > seen[0]  # collected where nothing prevents it
        assert _run(makes_garbage)[1] == _run(makes_garbage)[1]  # its bytecodes alone
        assert seen[3] == seen[2]
        assert seen[5] == seen[4]
        assert _run(makes_garbage, interrupt_at=40) == (True, 40)
        assert gc.isenabled()  # on again, also after an interruption
        gc.disable()  # and a collector that was off stays off
        _run(makes_garbage)
        assert not gc.isenabled()
    finally:
        gc.set_threshold(*thresholds)
        gc.callbacks.remove(callback)
        if collecting:
            gc.enable()


def test_collect_is_the_manager_of_a_with_statement() -> None:
    """In the function whose calls it collects, with no ``yield`` inside the block.

    The collector counts while that function runs: one entered by a helper that returns
    before the block ends, or held by a generator that is suspended, collects nothing.
    """
    found = []
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        managers: set[int] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.With):
                calls = [item.context_expr for item in node.items]
                mine = [c for c in calls if isinstance(c, ast.Call) and _names_collect(c)]
                managers.update(id(c) for c in mine)
                if mine and any(
                    isinstance(inner, ast.Yield | ast.YieldFrom | ast.Await)
                    for statement in node.body
                    for inner in ast.walk(statement)
                ):
                    found.append(f"{path.relative_to(SRC)}:{node.lineno}: a block that yields")
        found += [
            f"{path.relative_to(SRC)}:{node.lineno}: collect() outside a with statement"
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and _names_collect(node) and id(node) not in managers
        ]
    assert found == []


def _names_collect(call: ast.Call) -> bool:
    """Whether the call is one of ``collect``, by its name or as the attribute of a module.

    Not ``gc.collect()``, the garbage collector of Python, which collects no report: the
    command of the server for AI assistants calls it once, as a statement.
    """
    function = call.func
    if isinstance(function, ast.Name):
        return function.id == "collect"
    of_python = (
        isinstance(function, ast.Attribute)
        and isinstance(function.value, ast.Name)
        and function.value.id == "gc"
    )
    return getattr(function, "attr", "") == "collect" and not of_python


@pytest.mark.parametrize(
    ("source", "named"),
    [
        ("collect()", True),
        ("_report.collect()", True),
        ("rodlift._report.collect()", True),
        ("gc.collect()", False),
        ("collected()", False),
        ("report.collection()", False),
    ],
)
def test_the_rule_on_collect_tells_it_from_the_collector_of_python(
    source: str, named: bool
) -> None:
    call = ast.parse(source, mode="eval").body
    assert isinstance(call, ast.Call)
    assert _names_collect(call) is named


def test_emit_and_relay() -> None:
    with collect() as said:
        with pytest.warns(SimulationWarning, match="whatever is being collected") as record:
            emit("whatever is being collected", SimulationWarning)
        relay([Diagnostic(RodliftWarning, "for whoever collects")])
    assert record[0].filename == __file__
    assert said == [(RodliftWarning, "for whoever collects")]
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        relay([Diagnostic(RodliftWarning, "nobody collects: dropped")])


def test_a_function_that_says_a_thing_many_times_passes_it_on_once() -> None:
    @once
    def reads_a_chart_at_three_states(*, fails: bool = False) -> str:
        report("the chart ends here", CorrelationRangeWarning)
        report("something else", SimulationWarning)
        report("the chart ends here", CorrelationRangeWarning)
        if fails:
            raise ZeroDivisionError
        return "its value"

    assert reads_a_chart_at_three_states.__name__ == "reads_a_chart_at_three_states"
    expected = [
        (CorrelationRangeWarning, "the chart ends here"),
        (SimulationWarning, "something else"),
    ]
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        assert reads_a_chart_at_three_states() == "its value"
    assert [(w.category, str(w.message)) for w in record] == expected
    assert [w.filename for w in record] == [__file__, __file__]  # the line of the caller
    # To the function that collects further up, and also when the function fails.
    with collect() as said:
        assert reads_a_chart_at_three_states() == "its value"
    assert said == expected
    with collect() as said, pytest.raises(ZeroDivisionError):
        reads_a_chart_at_three_states(fails=True)
    assert said == expected
    with pytest.warns(RodliftWarning) as passed_on, pytest.raises(ZeroDivisionError):
        reads_a_chart_at_three_states(fails=True)
    assert [(w.category, str(w.message)) for w in passed_on] == expected


def test_the_readings_of_many_states_are_one_report_with_their_range() -> None:
    below, above = (
        "the abscissa {:.4g} is below the chart",
        "the abscissa {:.4g} is above the chart",
    )

    @once
    def read_many() -> None:
        for number in (731.23, 12.5, 3990.0, 12.5):
            report_reading(below, CorrelationRangeWarning, number)
            report("the chart is old", CorrelationRangeWarning)
        report_reading(above, CorrelationRangeWarning, 2.0e6)
        report_reading(below, UnitsWarning, 1.0)

    with collect() as said:
        read_many()
        read_many()
        report_reading(below, CorrelationRangeWarning, 5000.0)
    expected = [
        "the abscissa 12.5 to 3990 is below the chart",
        "the chart is old",
        "the abscissa 2e+06 is above the chart",
        "the abscissa 1 is below the chart",
    ]
    assert [each.message for each in said] == [
        *expected, *expected, "the abscissa 5000 is below the chart",
    ]  # fmt: skip
    # A function around them joins the ranges that they have, and not only single numbers.
    assert plain(distinct(said)) == (
        Diagnostic(CorrelationRangeWarning, "the abscissa 12.5 to 5000 is below the chart"),
        *(Diagnostic(said[k].category, expected[k]) for k in (1, 2, 3)),
    )
    assert {type(each) for each in plain(said)} == {Diagnostic}
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        read_many()
    assert [str(each.message) for each in caught] == expected
    assert {each.filename for each in caught} == {__file__}


@given(
    readings=st.lists(
        st.tuples(st.sampled_from(["x = {:g}", "y = {:g} in {:g}"]), FINITE, FINITE), max_size=20
    )
)
def test_a_range_is_that_of_all_the_numbers_in_any_grouping(
    readings: list[tuple[str, float, float]],
) -> None:
    def said_of(some: list[tuple[str, float, float]]) -> tuple[Diagnostic, ...]:
        with collect() as said:
            for text, *numbers in some:
                report_reading(text, RodliftWarning, *numbers[: text.count("{")])
        return distinct(said)

    whole = said_of(readings)
    assert len(whole) == len({text for text, *_ in readings})
    for text, *numbers in readings:
        found = next(each for each in whole if each.message.startswith(text[0]))
        assert isinstance(found, Reading)
        for number, (low, high) in zip(numbers, found.values, strict=False):
            assert low <= number <= high
    for cut in (1, len(readings) // 2):
        assert distinct([*said_of(readings[:cut]), *said_of(readings[cut:])]) == whole


def test_a_warning_of_another_package_is_not_collected() -> None:
    with collect() as said, pytest.warns(RuntimeWarning, match="divide by zero"):
        np.float64(1.0) / np.float64(0.0)
    assert said == []


def test_an_error_of_the_arithmetic_is_collected_once_for_each_kind() -> None:
    """Of a calculation with a million of them the list has three at most. An underflow is none."""

    def calculation() -> None:
        for _ in range(3):
            np.float64(1e308) * np.float64(1e308)
            np.float64(1.0) / np.float64(0.0)
            np.float64(1e-308) * np.float64(1e-308)

    met: list[Diagnostic] = []
    with pytest.warns(RuntimeWarning) as log, arithmetic(met):
        calculation()
    assert [(each.category, each.message.partition(" encountered")[0]) for each in met] == [
        (RuntimeWarning, "overflow"),
        (RuntimeWarning, "divide by zero"),
    ]
    assert [str(each.message) for each in log] == 3 * [each.message for each in met]


def test_threads_do_not_see_each_others_reports() -> None:
    """What a change of the filters of ``warnings`` could not promise: they are global."""
    both_inside = threading.Barrier(2)
    seen: dict[str, list[Diagnostic]] = {}

    def work(name: str) -> None:
        with collect() as said:
            both_inside.wait(timeout=10)
            for k in range(200):
                report(f"{name} {k}", RodliftWarning)
            both_inside.wait(timeout=10)
        seen[name] = said

    threads = [threading.Thread(target=work, args=(name,)) for name in ("a", "b")]
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # a report that escaped its thread would raise
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    assert [d.message for d in seen["a"]] == [f"a {k}" for k in range(200)]
    assert [d.message for d in seen["b"]] == [f"b {k}" for k in range(200)]


def test_no_function_counts_frames_or_changes_the_filters() -> None:
    """The rule of the package: ``report``, never ``warnings.warn`` and its filters."""
    words = ("warnings.warn(", "catch_warnings", "simplefilter", "stacklevel")
    allowed = {
        "_report.py": words,  # issues the warnings, with their place
        # The command-line program is a process of its own and no function of the library.
        # While a command runs it records every warning of Python, to write those that the
        # library did not report (one of NumPy, a deprecation) among those of the result.
        "_cli.py": ("catch_warnings", "simplefilter"),
    }
    found = []
    for path in sorted(SRC.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        found += [
            f"{path.relative_to(SRC)}: {word}"
            for word in words
            if word in text and word not in allowed.get(path.name, ())
        ]
    assert found == []
    assert set(allowed) <= {path.name for path in SRC.rglob("*.py")}


def test_the_default_filter_shows_a_report_for_each_line_that_caused_it() -> None:
    """Two calls on two lines are two warnings; Python shows each line once."""
    script = (
        "from rodlift.pvt.gas import z_factor\n"
        "for _ in range(3):\n"
        "    z_factor(1e5, 900.0, 0.7)\n"
        "z_factor(1e5, 900.0, 0.7)\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=True
    )
    shown = [line for line in done.stderr.splitlines() if "CorrelationRangeWarning" in line]
    assert [line.split(":")[1] for line in shown] == ["3", "4"]


def test_public_functions_point_at_their_caller() -> None:
    with pytest.warns(CorrelationRangeWarning) as record:
        z_factor(1e5, 680.0, 0.7)
    assert {w.filename for w in record} == {__file__}
    with pytest.warns(UnitsWarning) as record:
        z_factor(1160.0, 350.0, 0.7)
    assert {w.filename for w in record} == {__file__}
    with pytest.warns(CorrelationRangeWarning) as record:
        BlackOil(api=30.0, gas_sg=0.75, gor=90.0).properties(3e6, 280.0)
    assert {w.filename for w in record} == {__file__}


def test_the_outflow_curve_keeps_what_its_traverses_reported() -> None:
    """Not warnings of the curve, but there for a search that collects them."""
    cold = BlackOil(api=30.0, gas_sg=0.75, gor=90.0, water_cut=0.2)
    outflow = tubing_outflow(
        Pipe.vertical_well(1500.0, 0.062), cold, wellhead_pressure=1.0e6,
        bottomhole_temperature=285.0, surface_temperature=275.0,
    )  # fmt: skip
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        direct = outflow(50 / 86400)  # called by itself, the curve says nothing
        point = operating_point(LinearIPR(20e6, 100 / 86400 / 20e6), outflow)
    assert direct > 1.0e6
    assert point.diagnostics
    assert len(set(point.diagnostics)) == len(point.diagnostics)  # each distinct thing once
    assert all(isinstance(d, Diagnostic) for d in point.diagnostics)
    assert any(
        d.category is CorrelationRangeWarning and "viscosity" in d.message
        for d in point.diagnostics
    )
    # A curve that reports nothing leaves nothing.
    assert operating_point(LinearIPR(20e6, 1e-10), lambda q: 6e6 + 2e9 * q).diagnostics == ()


# --- reports that the other tests do not reach ------------------------------------------


def test_a_holdup_iteration_that_stops_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    state = FlowState(
        vsl=0.6, vsg=3.0, rho_l=850.0, rho_g=18.0, mu_l=3e-3, mu_g=1.5e-5, sigma=0.025,
        diameter=0.1016, inclination=0.0, pressure=2.0e6,
    )  # fmt: skip
    converged = holdup_module.hughmark(state)
    monkeypatch.setattr(holdup_module, "_MAX_ITER", 1)
    with pytest.warns(ConvergenceWarning, match="holdup iteration did not converge") as record:
        stopped = holdup_module.hughmark(state)
    assert [w.filename for w in record] == [__file__]
    assert 0.0 < stopped <= 1.0
    assert stopped != converged


def test_astm_d341_below_its_viscosities_says_so() -> None:
    # Only the report and its place are tested: two points in the range of the standard,
    # followed to a temperature at which their line is below it.
    with pytest.warns(RodliftWarning) as record:
        oil._astm_d341_interp(np.array([0.5]), 500.0, np.array([0.25]), 560.0, 600.0)
    assert [(w.category, w.filename) for w in record] == [(CorrelationRangeWarning, __file__)]
    assert "below 0.21 cSt" in str(record[0].message)
