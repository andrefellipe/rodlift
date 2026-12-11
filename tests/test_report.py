"""Warnings are collected inside and issued once, at the line of the caller (#88)."""

from __future__ import annotations

import subprocess
import sys
import threading
import warnings
from pathlib import Path

import numpy as np
import pytest

import rodlift
from rodlift._report import collect, distinct, emit, once, relay, report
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


def test_a_warning_of_another_package_is_not_collected() -> None:
    with collect() as said, pytest.warns(RuntimeWarning, match="divide by zero"):
        np.float64(1.0) / np.float64(0.0)
    assert said == []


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
    allowed = {"_report.py"}  # issues the warnings, with their place
    found = []
    for path in sorted(SRC.rglob("*.py")):
        if path.name in allowed:
            continue
        text = path.read_text(encoding="utf-8")
        found += [
            f"{path.relative_to(SRC)}: {word}"
            for word in ("warnings.warn(", "catch_warnings", "simplefilter", "stacklevel")
            if word in text
        ]
    assert found == []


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


@pytest.mark.parametrize("name", ["hughmark", "dukler"])
def test_a_holdup_iteration_that_stops_says_so(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    state = FlowState(
        vsl=0.6, vsg=3.0, rho_l=850.0, rho_g=18.0, mu_l=3e-3, mu_g=1.5e-5, sigma=0.025,
        diameter=0.1016, inclination=0.0, pressure=2.0e6,
    )  # fmt: skip
    converged = getattr(holdup_module, name)(state)
    monkeypatch.setattr(holdup_module, "_MAX_ITER", 1)
    with pytest.warns(ConvergenceWarning, match="holdup iteration did not converge") as record:
        stopped = getattr(holdup_module, name)(state)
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
