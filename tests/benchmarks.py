"""Benchmarks: the seconds that the main entry points take, and their trend.

The suite guards speed by counting work (``tests/test_work_budgets.py``), which is the
same on every machine and says nothing about seconds. This script measures the seconds
of the same entry points, so that a claim about speed can be checked and a slow drift be
seen::

    uv run python tests/benchmarks.py

It is not a test and it fails nothing: a time depends on the machine and on what else the
machine is doing. The *Benchmarks* workflow runs it once a week and keeps the runs before
it in the file that it uploads, so that its summary shows each time beside the last one
and beside the median of the runs kept. To read a time across machines, each run also
measures a fixed piece of NumPy work, and the table gives every case as a multiple of it.

A time is the best of several repeats, as ``timeit`` reports it: the other repeats are
slower because of the machine, not because of the code.
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
import warnings
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

import rodlift
from rodlift import units
from rodlift.exceptions import RodliftWarning
from rodlift.flow import CorrelationName
from rodlift.inflow import LinearIPR, VogelIPR
from rodlift.nodal import operating_point, rod_pump_operating_point, tubing_outflow
from rodlift.pvt import BlackOil, gas
from rodlift.rodpump import Pump, RodSection, RodString, SurfaceMotion, Tubing, simulate
from rodlift.traverse import Pipe, pressure_traverse

IN = units.INCH
PSI = units.PSI
BPD = units.BBL / 86_400.0

# The well of tests/test_work_budgets.py, so that a count there and a time here are of
# the same work.
RODS = RodString(
    (RodSection(length=600.0, diameter=0.875 * IN), RodSection(length=700.0, diameter=0.75 * IN)),
    polished_rod_diameter=1.25 * IN,
)
TUBING = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True)
PUMP = Pump(plunger_diameter=1.75 * IN, dead_space=0.5)
MOTION = SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0)
GASSY = BlackOil(api=30.0, gas_sg=0.7, gor=150.0, water_cut=0.2)
CONDITIONS: dict[str, Any] = {
    "wellhead_pressure": 1.0e6,
    "pump_temperature": 340.0,
    "surface_temperature": 300.0,
    "damping_viscosity": 0.01,
}
STATES = 10_000
PRESSURES = np.linspace(1.0e6, 30.0e6, STATES)
TEMPERATURES = np.linspace(300.0, 380.0, STATES)

REFERENCE = "reference"
KEPT = 60  # runs kept in the file: more than a year of weekly runs


def reference() -> object:
    """A fixed piece of NumPy work, to compare the machines of two runs."""
    x = np.linspace(0.1, 10.0, 200_000)
    return float(np.sum(np.exp(-x) * np.log(x) / np.sqrt(x)))


def simulate_three_cycles() -> object:
    """A rod pump with free gas at the intake: three cycles of 1,500 steps."""
    result = simulate(
        RODS, TUBING, PUMP, MOTION, GASSY, intake_pressure=1.5e6, discharge_pressure=8e6,
        cycles=3, **CONDITIONS,
    )  # fmt: skip
    return result.status


def traverse(method: CorrelationName) -> Callable[[], object]:
    """A traverse of a vertical well of 2,000 m from the wellhead, with one correlation."""

    def run() -> object:
        result = pressure_traverse(
            Pipe.vertical_well(2000.0, 0.062),
            GASSY,
            liquid_rate=150 / 86_400,
            pressure=1.0e6,
            inlet_temperature=360.0,
            outlet_temperature=300.0,
            method=method,
            start="outlet",
        )
        return result.status

    return run


def natural_flow() -> object:
    """The operating point of a flowing well: Vogel's inflow and a tubing outflow."""
    outflow = tubing_outflow(
        Pipe.vertical_well(2000.0, 0.062),
        BlackOil(api=35.0, gas_sg=0.7, gor=150.0, water_cut=0.2),
        wellhead_pressure=1.0e6,
        bottomhole_temperature=360.0,
        surface_temperature=300.0,
    )
    return operating_point(VogelIPR(2500 * PSI, 1500 * BPD), outflow).status


def pumped_well() -> object:
    """The operating point of a pumped well: a rod-pump simulation at each rate tried."""
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.4)
    result = rod_pump_operating_point(
        LinearIPR(6.0e6, 40 / 86_400 / 2.0e6), RODS, TUBING, PUMP, MOTION, fluid,
        pressure_below_pump=1.0e5, **CONDITIONS,
    )  # fmt: skip
    return result.status


def black_oil_on_arrays() -> object:
    """The properties of a black oil at 10,000 states at once."""
    return "ok" if GASSY.properties(PRESSURES, TEMPERATURES) is not None else "none"


def z_factor_on_arrays() -> object:
    """The z-factor of a gas at 10,000 states at once."""
    z = gas.z_factor(PRESSURES, TEMPERATURES, 0.7)
    return "ok" if bool(np.all(np.isfinite(z))) else "not finite"


# Each case returns "ok", or what went wrong: a case that fails fast would look fast.
CASES: dict[str, Callable[[], object]] = {
    "simulate, 3 cycles": simulate_three_cycles,
    "pressure_traverse, hagedorn_brown_modified": traverse("hagedorn_brown_modified"),
    "pressure_traverse, beggs_brill": traverse("beggs_brill"),
    "pressure_traverse, duns_ros": traverse("duns_ros"),
    "operating_point": natural_flow,
    "rod_pump_operating_point": pumped_well,
    "BlackOil.properties, 10,000 states": black_oil_on_arrays,
    "z_factor, 10,000 states": z_factor_on_arrays,
}


def best_time(
    function: Callable[[], object],
    *,
    repeats: int = 5,
    at_least: float = 0.2,
    clock: Callable[[], float] = time.perf_counter,
) -> float:
    """Seconds of one call: the best of ``repeats`` runs of at least ``at_least`` seconds.

    The number of calls in a run is found on the first one, by doubling, and a first call
    that is not timed lets the caches fill.
    """
    function()
    calls = 1
    while True:
        start = clock()
        for _ in range(calls):
            function()
        elapsed = clock() - start
        if elapsed >= at_least:
            break
        calls *= 2
    best = elapsed
    for _ in range(repeats - 1):
        start = clock()
        for _ in range(calls):
            function()
        best = min(best, clock() - start)
    return best / calls


def measure(
    names: Sequence[str], *, repeats: int = 5, at_least: float = 0.2, commit: str = ""
) -> dict[str, Any]:
    """One run: the seconds of the cases named, of the reference work, and where it ran."""
    seconds: dict[str, float] = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        for name in [REFERENCE, *names]:
            function = reference if name == REFERENCE else CASES[name]
            status = function()
            if name != REFERENCE and status != "ok":
                raise RuntimeError(f"the case {name!r} ended with {status!r}")
            seconds[name] = best_time(function, repeats=repeats, at_least=at_least)
    return {
        "when": datetime.now(UTC).strftime("%Y-%m-%d %H:%M"),
        "commit": commit,
        "rodlift": rodlift.__version__,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "machine": f"{platform.system()} {platform.machine()}",
        "seconds": seconds,
    }


def read_history(path: Path | None) -> list[dict[str, Any]]:
    """The runs of a file that an earlier run wrote; none when there is no such file."""
    if path is None or not path.is_file():
        return []
    runs = json.loads(path.read_text(encoding="utf-8"))["runs"]
    assert isinstance(runs, list)
    return runs


def write_history(path: Path, runs: Sequence[dict[str, Any]]) -> None:
    """The last ``KEPT`` runs, the newest last."""
    text = json.dumps({"runs": list(runs)[-KEPT:]}, indent=1, ensure_ascii=False)
    path.write_text(text + "\n", encoding="utf-8")


def show(seconds: float) -> str:
    """A time with three figures, in the unit that suits it."""
    if seconds >= 1.0:
        return f"{seconds:.3g} s"
    if seconds >= 1.0e-3:
        return f"{1.0e3 * seconds:.3g} ms"
    return f"{1.0e6 * seconds:.3g} µs"


def change(now: float, before: float | None) -> str:
    """The change from an earlier time, in percent; a dash when there is none."""
    if before is None or before <= 0.0:
        return "–"
    percent = round(100.0 * (now / before - 1.0))
    return f"{percent:+d} %" if percent else "0 %"


def table(runs: Sequence[dict[str, Any]]) -> str:
    """The last run beside the one before it and the median of the runs kept, in Markdown.

    The comparison with earlier runs is made on the multiples of the reference work, so
    that a faster or slower machine does not look like a change of the code.
    """
    last = runs[-1]
    earlier = list(runs[:-1])
    unit = last["seconds"][REFERENCE]

    def multiple(run: dict[str, Any], name: str) -> float | None:
        seconds = run["seconds"]
        if name not in seconds or REFERENCE not in seconds:
            return None
        return float(seconds[name]) / float(seconds[REFERENCE])

    lines = [
        f"rodlift {last['rodlift']}"
        + (f" at `{last['commit'][:7]}`" if last["commit"] else "")
        + f", Python {last['python']}, NumPy {last['numpy']}, {last['machine']},"
        f" {last['when']} UTC. Runs before this one: {len(earlier)}.",
        "",
        "| Case | Time | Multiple of the reference | Since the last run | From the median |",
        "|---|---:|---:|---:|---:|",
    ]
    for name, seconds in last["seconds"].items():
        if name == REFERENCE:
            continue
        now = seconds / unit
        before = multiple(earlier[-1], name) if earlier else None
        known = [m for m in (multiple(run, name) for run in earlier) if m is not None]
        median = statistics.median(known) if known else None
        lines.append(
            f"| {name} | {show(seconds)} | {now:.3g} | {change(now, before)} |"
            f" {change(now, median)} |"
        )
    lines += [
        "",
        f"The reference work (a fixed piece of NumPy) took {show(unit)}. The two last"
        " columns compare multiples of it, not seconds. A time is the best of several"
        " repeats; a change of a few percent is what a shared machine does by itself.",
    ]
    return "\n".join(lines) + "\n"


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("--history", type=Path, help="the file of an earlier run, if any")
    parser.add_argument("--output", type=Path, help="write the runs, this one last, here")
    parser.add_argument("--summary", type=Path, help="append the table to this file")
    parser.add_argument("--commit", default="", help="the commit that is measured")
    parser.add_argument("--repeats", type=int, default=5, help="runs of each case (default 5)")
    parser.add_argument(
        "--at-least", type=float, default=0.2, help="seconds of one run of a case (default 0.2)"
    )
    parser.add_argument(
        "--only", action="append", choices=sorted(CASES), help="a case to run (repeatable)"
    )
    options = parser.parse_args(arguments)

    names = options.only or list(CASES)
    run = measure(names, repeats=options.repeats, at_least=options.at_least, commit=options.commit)
    runs = [*read_history(options.history), run]
    text = table(runs)
    sys.stdout.write(text)
    if options.summary is not None:
        with options.summary.open("a", encoding="utf-8") as summary:
            summary.write("## Benchmarks\n\n" + text)
    if options.output is not None:
        write_history(options.output, runs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
