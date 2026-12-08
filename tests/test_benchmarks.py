"""The benchmark script: its arithmetic, its file and its table (tests/benchmarks.py).

The times themselves are not tested: they depend on the machine. What is tested is that
each case does the work it names and ends well, and that a time is found, kept and
compared as the script says.
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path
from typing import Any

import pytest

import benchmarks
from rodlift.exceptions import RodliftWarning


def run(seconds: dict[str, float], **other: Any) -> dict[str, Any]:
    """A run as the script records it."""
    return {
        "when": "2026-12-06 04:00",
        "commit": "0123456789abcdef",
        "rodlift": "0.6.0",
        "python": "3.12.0",
        "numpy": "2.0.0",
        "machine": "Linux x86_64",
        "seconds": seconds,
    } | other


class Clock:
    """A clock that a call of the work advances by a fixed time."""

    def __init__(self, times: list[float]) -> None:
        self.now = 0.0
        self.times = times  # seconds of each call of the work, the last one repeated
        self.calls = 0

    def work(self) -> None:
        self.now += self.times[min(self.calls, len(self.times) - 1)]
        self.calls += 1

    def __call__(self) -> float:
        return self.now


@pytest.mark.parametrize("name", list(benchmarks.CASES))
def test_every_case_ends_well(name: str) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        assert benchmarks.CASES[name]() == "ok"


def test_the_reference_work_is_fixed() -> None:
    assert benchmarks.reference() == benchmarks.reference()


def test_best_time_doubles_the_calls_until_a_run_is_long_enough() -> None:
    clock = Clock([0.03])
    seconds = benchmarks.best_time(clock.work, repeats=3, at_least=0.2, clock=clock)
    assert seconds == pytest.approx(0.03)
    # One call to warm up, then runs of 1, 2, 4 and 8 calls, and two more runs of 8.
    assert clock.calls == 1 + 1 + 2 + 4 + 8 + 2 * 8


def test_best_time_is_the_best_of_the_repeats() -> None:
    # The warm-up, a slow first run, a fast second one and a slow third one.
    clock = Clock([9.0, 0.5, 0.3, 0.4])
    assert benchmarks.best_time(clock.work, repeats=3, at_least=0.2, clock=clock) == (
        pytest.approx(0.3)
    )
    assert clock.calls == 4


def test_measure_refuses_a_case_that_does_not_end_well(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(benchmarks.CASES, "broken", lambda: "max_iterations")
    with pytest.raises(RuntimeError, match="'broken' ended with 'max_iterations'"):
        benchmarks.measure(["broken"], repeats=1, at_least=0.0)


def test_measure_records_the_reference_and_where_it_ran(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(benchmarks.CASES, "quick", lambda: "ok")
    measured = benchmarks.measure(["quick"], repeats=1, at_least=0.0, commit="abc")
    assert list(measured["seconds"]) == [benchmarks.REFERENCE, "quick"]
    assert all(seconds > 0.0 for seconds in measured["seconds"].values())
    assert measured["commit"] == "abc"
    assert set(measured) == {"when", "commit", "rodlift", "python", "numpy", "machine", "seconds"}


def test_the_file_keeps_the_last_runs(tmp_path: Path) -> None:
    path = tmp_path / "benchmarks.json"
    assert benchmarks.read_history(None) == []
    assert benchmarks.read_history(path) == []
    runs = [run({"reference": 1.0e-3, "a": float(i)}) for i in range(1, benchmarks.KEPT + 4)]
    benchmarks.write_history(path, runs)
    kept = benchmarks.read_history(path)
    assert len(kept) == benchmarks.KEPT
    assert kept[-1] == runs[-1]
    assert kept[0] == runs[3]
    assert json.loads(path.read_text(encoding="utf-8"))["runs"] == kept


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(2.5, "2.5 s"), (0.5841, "584 ms"), (0.0193, "19.3 ms"), (8.73e-4, "873 µs")],
)
def test_a_time_is_shown_in_the_unit_that_suits_it(seconds: float, text: str) -> None:
    assert benchmarks.show(seconds) == text


@pytest.mark.parametrize(
    ("now", "before", "text"),
    [
        (1.1, 1.0, "+10 %"),
        (0.8, 1.0, "-20 %"),
        (1.001, 1.0, "0 %"),
        (0.999, 1.0, "0 %"),
        (1.0, None, "–"),
        (1.0, 0.0, "–"),
    ],
)
def test_a_change_is_in_percent_of_the_earlier_time(
    now: float, before: float | None, text: str
) -> None:
    assert benchmarks.change(now, before) == text


def test_the_table_of_a_first_run_has_no_comparison() -> None:
    text = benchmarks.table([run({"reference": 1.0e-3, "a": 0.02})])
    assert "rodlift 0.6.0 at `0123456`, Python 3.12.0, NumPy 2.0.0, Linux x86_64" in text
    assert "Runs before this one: 0." in text
    assert "| a | 20 ms | 20 | – | – |" in text
    assert "| reference |" not in text
    assert "took 1 ms" in text


def test_the_table_compares_multiples_of_the_reference_work() -> None:
    # The machine of the last run is twice as slow: the reference and the case "same" take
    # twice the seconds, and only the case "slower" has changed.
    runs = [
        run({"reference": 1.0e-3, "same": 0.010, "slower": 0.010}),
        run({"reference": 1.0e-3, "same": 0.012, "slower": 0.010}),
        run({"reference": 1.0e-3, "same": 0.010, "slower": 0.010}),
        run({"reference": 2.0e-3, "same": 0.020, "slower": 0.030, "new": 0.004}, commit=""),
    ]
    text = benchmarks.table(runs)
    assert "rodlift 0.6.0, Python" in text  # no commit was given
    assert "Runs before this one: 3." in text
    assert "| same | 20 ms | 10 | 0 % | 0 % |" in text
    assert "| slower | 30 ms | 15 | +50 % | +50 % |" in text
    assert "| new | 4 ms | 2 | – | – |" in text


def test_the_table_takes_the_median_of_the_runs_that_have_the_case() -> None:
    runs = [
        run({"reference": 1.0, "a": 10.0}),
        run({"a": 99.0}),  # a run without the reference work is left out
        run({"reference": 1.0, "a": 12.0}),
        run({"reference": 1.0, "a": 20.0}),
        run({"reference": 1.0, "a": 18.0}),
    ]
    assert "| a | 18 s | 18 | -10 % | +50 % |" in benchmarks.table(runs)


def test_the_script_writes_its_table_and_its_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    history, output, summary = (tmp_path / name for name in ("old.json", "new.json", "summary.md"))
    benchmarks.write_history(history, [run({"reference": 1.0e-3, "z_factor, 10,000 states": 1.0})])
    summary.write_text("Before.\n", encoding="utf-8")
    arguments = ["--only", "z_factor, 10,000 states", "--repeats", "1", "--at-least", "0"]
    arguments += ["--history", str(history), "--output", str(output), "--summary", str(summary)]
    assert benchmarks.main([*arguments, "--commit", "fedcba9876"]) == 0

    printed = capsys.readouterr().out
    assert "at `fedcba9`" in printed
    assert "Runs before this one: 1." in printed
    assert "| z_factor, 10,000 states |" in printed
    assert summary.read_text(encoding="utf-8") == "Before.\n## Benchmarks\n\n" + printed
    runs = benchmarks.read_history(output)
    assert len(runs) == 2
    assert list(runs[-1]["seconds"]) == [benchmarks.REFERENCE, "z_factor, 10,000 states"]


def test_the_script_runs_every_case_when_none_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    named: list[list[str]] = []

    def measure(names: list[str], **_: Any) -> dict[str, Any]:
        named.append(list(names))
        return run({"reference": 1.0e-3} | dict.fromkeys(names, 0.01))

    monkeypatch.setattr(benchmarks, "measure", measure)
    assert benchmarks.main([]) == 0
    assert named == [list(benchmarks.CASES)]
