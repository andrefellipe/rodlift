"""Jumps of each pressure-gradient correlation along lines of constant velocity (#97).

A method with a flow-pattern map is one set of equations in each pattern, and the sets
were not made to meet at the boundaries: the gradient jumps there. A method without a
map has pieces of its own (a laminar and a turbulent friction factor, the segments of a
digitised chart). This module walks every method along seven lines of the plane of the two
superficial velocities, in each pipe of ``PIPES`` that is inside its range of
inclinations, finds every jump, and compares its position and its size with
``pattern_jumps.json``. Nothing here says that a jump is right or wrong. The file records
what the methods do, so that a change is noticed and its difference is read in the
review; *Scope and limitations* gives the sizes.

After a deliberate change, write the file again with::

    UPDATE_JUMP_SNAPSHOT=1 uv run pytest tests/flow/test_pattern_jumps.py

and commit it with the change.

**How a jump is found.** A line is walked in the logarithm of the velocity that varies,
first at ``POINTS + 1`` points. Five points at equal distances have three second
differences. Where the gradient is smooth the three differ by a term of third order
only. A jump of size ``J`` between two of the five points changes them unequally,
whatever the slope and the curvature of the gradient around it: the largest and the
smallest of the three are then ``J / 2`` apart at the least, as long as the fourth
difference of the smooth part is small beside the jump. So five points are passed over
when they have one flow pattern and their three second differences agree within
``FOLLOW`` of the gradient. Otherwise each half gets two more points and is looked at in
the same way, until the points are ``DEPTH`` halvings closer. What is left then between
two neighbours is a jump if the pattern changes, or if the gradient differs by
``SMALLEST`` of itself or more. (One second difference alone is not enough: at one scale
of the search the curvature of the gradient can cancel the jump, and the search then
stops above it. The tests of the search at the end of this module hold such a case.)

**What it does not see.** A jump inside one pattern of less than ``SMALLEST``, and what
happens between two neighbours of the first walk, which are 3 % of the velocity apart,
and leaves no trace outside: a pattern that begins and ends there, or two jumps that
cancel each other. A boundary between two patterns is recorded whatever its jump, also
when it has none.

**What the file holds.** For each method, pipe and line, the jumps in the order of the
walk. ``at`` is the velocity of the phase that varies (m/s), ``from`` and ``to`` the flow
patterns on its two sides, and ``gradient`` the total gradient before the jump (Pa/m).
``total``, ``friction`` and ``elevation`` are the changes of those terms as fractions of
the larger of the two gradients, each gradient taken as the sum of the magnitudes of its
three terms (in a descent the total passes through zero). ``holdup`` is the change of the
liquid holdup. A side on which the method gives no number has a pattern of
``"outside the domain"`` (a ``CorrelationDomainError``) or ``"above 1e8 Pa/m"``, and the
jump has no sizes.
"""

from __future__ import annotations

import functools
import itertools
import json
import math
import os
import warnings
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rodlift.exceptions import CorrelationDomainError, RodliftWarning
from rodlift.flow import (
    CorrelationName,
    FlowRegime,
    FlowState,
    GradientResult,
    available_correlations,
    correlation_limits,
    pressure_gradient,
)

SNAPSHOT = Path(__file__).with_name("pattern_jumps.json")
ABOUT = (
    "Jumps of the pressure-gradient correlations along lines of constant velocity. "
    "Written by tests/flow/test_pattern_jumps.py, which says what the numbers are and "
    "how to write the file again. Not edited by hand."
)

PIPES: dict[str, dict[str, float]] = {
    "well": {"diameter": 0.062, "inclination": math.pi / 2, "pressure": 5.0e6, "rho_g": 40.0},
    "line": {"diameter": 0.150, "inclination": 0.0, "pressure": 2.0e6, "rho_g": 16.0},
    "descent": {
        "diameter": 0.100,
        "inclination": -math.radians(30.0),
        "pressure": 2.0e6,
        "rho_g": 16.0,
    },
}
"""A vertical well, a level line and a line that descends at 30°: diameter (m),
inclination (rad), pressure (Pa) and gas density (kg/m³)."""

LINES: dict[str, tuple[str, float]] = {
    "liquid at 0.03 m/s": ("vsl", 0.03),
    "liquid at 0.3 m/s": ("vsl", 0.3),
    "liquid at 3 m/s": ("vsl", 3.0),
    "gas at 0.1 m/s": ("vsg", 0.1),
    "gas at 1 m/s": ("vsg", 1.0),
    "gas at 3 m/s": ("vsg", 3.0),
    "gas at 10 m/s": ("vsg", 10.0),
}
"""The superficial velocity that a line holds, and its value (m/s)."""

VARIES = {"vsl": (1e-5, 50.0), "vsg": (1e-5, 10.0)}
"""Range (m/s) of the other velocity: of the gas on a line of the liquid, and of the
liquid on a line of the gas. A line of the liquid starts in the flow of the liquid alone,
and the slowest one ends in that of the gas; a line of the gas starts in the flow of the
gas."""

POINTS = 480
"""Intervals of the first walk along a line, a multiple of 4. The jumps found are the
same with 120, 476, 484 and 1,000 intervals, and with a walk that starts a little higher
or lower: no point of those walks is a point of this one."""
FOLLOW = 0.002
"""Second differences that differ by this fraction of the gradient are followed."""
SMALLEST = 0.01
"""A jump inside one flow pattern is recorded from this fraction of the gradient on."""
DEPTH = 34
"""Halvings of the distance between two points of the first walk."""
CLOSE = 1e-7
"""Jumps this close in the logarithm (base 10) of the velocity are one jump. At a limit
that the method compares with a number of its own, rounding makes the gradient go back
and forth a few times within some parts in 10¹⁰ of the velocity."""
LARGEST = 1.0e8
"""A gradient of this size (Pa/m) or more is recorded as such, without its value."""

Row = dict[str, Any]


class Point(NamedTuple):
    """What a method gives at one point of a line."""

    x: float
    """Logarithm (base 10) of the velocity that varies."""
    label: str
    total: float
    friction: float
    elevation: float
    holdup: float
    scale: float
    """Sum of the magnitudes of the three terms of the gradient."""


def _no_number(x: float, label: str) -> Point:
    return Point(x, label, math.nan, math.nan, math.nan, math.nan, math.nan)


def _smooth(points: tuple[Point, ...]) -> bool:
    """Five points at equal distances show no jump between them."""
    first = points[0]
    if any(p.label != first.label for p in points):
        return False
    if math.isnan(first.total):
        return True
    bends = [points[i].total - 2.0 * points[i + 1].total + points[i + 2].total for i in range(3)]
    return max(bends) - min(bends) < FOLLOW * max(p.scale for p in points)


def _is_jump(before: Point, after: Point) -> bool:
    if before.label != after.label:
        return True
    if math.isnan(before.total):
        return False
    return abs(after.total - before.total) >= SMALLEST * max(before.scale, after.scale)


def _search(
    f: Callable[[float], Point],
    points: tuple[Point, ...],
    depth: int,
    found: list[tuple[Point, Point]],
) -> None:
    """Add to ``found`` the jumps between five points at equal distances."""
    if _smooth(points):
        return
    between = [0.5 * (p.x + q.x) for p, q in itertools.pairwise(points)]
    room = all(p.x < x < q.x for p, x, q in zip(points, between, points[1:], strict=False))
    if depth < DEPTH and room:
        new = [f(x) for x in between]
        _search(f, (points[0], new[0], points[1], new[1], points[2]), depth + 1, found)
        _search(f, (points[2], new[2], points[3], new[3], points[4]), depth + 1, found)
        return
    found.extend((p, q) for p, q in itertools.pairwise(points) if _is_jump(p, q))


def find_jumps(f: Callable[[float], Point], low: float, high: float) -> list[tuple[Point, Point]]:
    """Jumps of ``f`` between ``low`` and ``high``: the points just before and after each."""
    first = [f(low + (high - low) * i / POINTS) for i in range(POINTS + 1)]
    found: list[tuple[Point, Point]] = []
    for i in range(0, POINTS, 4):
        _search(f, tuple(first[i : i + 5]), 0, found)
    merged: list[tuple[Point, Point]] = []
    for before, after in found:
        if merged and before.x - merged[-1][1].x <= CLOSE:
            merged[-1] = (merged[-1][0], after)
        else:
            merged.append((before, after))
    return [(before, after) for before, after in merged if _is_jump(before, after)]


def _state(pipe: str, vsl: float, vsg: float) -> FlowState:
    p = PIPES[pipe]
    return FlowState(
        vsl=vsl,
        vsg=vsg,
        rho_l=850.0,
        rho_g=p["rho_g"],
        mu_l=2e-3,
        mu_g=1.3e-5,
        sigma=0.025,
        diameter=p["diameter"],
        roughness=4.6e-5,
        inclination=p["inclination"],
        pressure=p["pressure"],
        temperature=330.0,
        gas_sg=0.7,
        z=0.9,
        gas_liquid_ratio=100.0,
        liquid_sg_standard=0.85,
    )


def _point(name: CorrelationName, pipe: str, line: str, x: float) -> Point:
    held, value = LINES[line]
    other = 10.0**x
    state = _state(pipe, value, other) if held == "vsl" else _state(pipe, other, value)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        try:
            r = pressure_gradient(state, method=name)
        except CorrelationDomainError:
            return _no_number(x, "outside the domain")
    if abs(r.total) >= LARGEST:
        return _no_number(x, "above 1e8 Pa/m")
    label = r.regime.value + (", critical" if r.critical_flow else "")
    scale = abs(r.friction) + abs(r.elevation) + abs(r.acceleration)
    return Point(x, label, r.total, r.friction, r.elevation, r.holdup, scale)


def _row(before: Point, after: Point) -> Row:
    row: Row = {
        "at": float(f"{10.0 ** (0.5 * (before.x + after.x)):.6g}"),
        "from": before.label,
        "to": after.label,
    }
    if not (math.isnan(before.total) or math.isnan(after.total)):
        scale = max(before.scale, after.scale)
        row["gradient"] = float(f"{before.total:.5g}")
        row["total"] = round((after.total - before.total) / scale, 4) + 0.0
        row["friction"] = round((after.friction - before.friction) / scale, 4) + 0.0
        row["elevation"] = round((after.elevation - before.elevation) / scale, 4) + 0.0
        row["holdup"] = round(after.holdup - before.holdup, 4) + 0.0
    return row


def pipes_of(name: CorrelationName) -> list[str]:
    """The pipes of the scan whose inclination is in the range of the method."""
    limits = correlation_limits(name)
    return [pipe for pipe, p in PIPES.items() if limits.covers_inclination(p["inclination"])]


@functools.cache
def jumps_of(name: CorrelationName) -> dict[str, dict[str, list[Row]]]:
    """The jumps of a method on every line of every pipe of its range."""
    jumps: dict[str, dict[str, list[Row]]] = {}
    for pipe in pipes_of(name):
        jumps[pipe] = {}
        for line, (held, _) in LINES.items():
            low, high = (math.log10(v) for v in VARIES[held])
            found = find_jumps(functools.partial(_point, name, pipe, line), low, high)
            jumps[pipe][line] = [_row(before, after) for before, after in found]
    return jumps


def _text(jumps: dict[str, dict[str, dict[str, list[Row]]]]) -> str:
    """The file, with one jump on a line so that a difference is read at a glance."""
    methods = []
    for name, pipes in jumps.items():
        blocks = []
        for pipe, lines in pipes.items():
            entries = []
            for line, rows in lines.items():
                body = ",\n".join("     " + json.dumps(row) for row in rows)
                key = f"    {json.dumps(line)}: "
                entries.append(f"{key}[\n{body}\n    ]" if rows else f"{key}[]")
            blocks.append(f"   {json.dumps(pipe)}: {{\n" + ",\n".join(entries) + "\n   }")
        methods.append(f"  {json.dumps(name)}: {{\n" + ",\n".join(blocks) + "\n  }")
    body = ",\n".join(methods)
    return f'{{\n "about": {json.dumps(ABOUT)},\n "jumps": {{\n{body}\n }}\n}}\n'


@pytest.fixture(scope="module")
def stored() -> dict[str, dict[str, dict[str, list[Row]]]]:
    """The jumps of the file, which is first written again if that was asked for."""
    if os.environ.get("UPDATE_JUMP_SNAPSHOT"):
        text = _text({name: jumps_of(name) for name in available_correlations()})
        SNAPSHOT.write_text(text, encoding="utf-8")
    snapshot: dict[str, dict[str, dict[str, list[Row]]]] = json.loads(
        SNAPSHOT.read_text(encoding="utf-8")
    )["jumps"]
    return snapshot


def _name(row: Row) -> str:
    return f"{row['from']} > {row['to']} at {row['at']:g} m/s"


def _differences(now: list[Row], was: list[Row]) -> list[str]:
    """What differs between the jumps of one line and those of the file."""
    if [(r["from"], r["to"]) for r in now] != [(r["from"], r["to"]) for r in was]:
        return [
            "was: " + "; ".join(_name(r) for r in was),
            "now: " + "; ".join(_name(r) for r in now),
        ]
    lines = []
    for new, old in zip(now, was, strict=True):
        same = new.keys() == old.keys() and new["at"] == pytest.approx(old["at"], rel=1e-5)
        if same and "gradient" in new:
            # Sizes are stored to four decimals and the gradient to five digits.
            same = new["gradient"] == pytest.approx(old["gradient"], rel=1e-4, abs=1e-9) and all(
                new[key] == pytest.approx(old[key], abs=2e-4)
                for key in ("total", "friction", "elevation", "holdup")
            )
        if not same:
            lines += [f"was: {json.dumps(old)}", f"now: {json.dumps(new)}"]
    return lines


@pytest.mark.stored_output
@pytest.mark.parametrize("name", available_correlations())
def test_jumps_of_a_method_are_those_of_the_file(
    name: CorrelationName, stored: dict[str, dict[str, dict[str, list[Row]]]]
) -> None:
    now = jumps_of(name)
    assert name in stored, f"{name} is not in {SNAPSHOT.name}"
    was = stored[name]
    assert list(now) == list(was), "the pipes of the method differ from those of the file"
    lines = []
    for pipe, by_line in now.items():
        assert list(by_line) == list(was[pipe]) == list(LINES)
        for line, rows in by_line.items():
            lines += [f"{pipe}, {line}: {d}" for d in _differences(rows, was[pipe][line])]
    assert not lines, (
        f"The jumps of {name} differ from tests/flow/{SNAPSHOT.name}. If the change is "
        "deliberate, write the file again (see the module docstring), read its "
        "difference, and bring Scope and limitations up to date.\n" + "\n".join(lines)
    )


def test_file_holds_every_method_and_nothing_else(
    stored: dict[str, dict[str, dict[str, list[Row]]]],
) -> None:
    assert list(stored) == list(available_correlations())
    assert json.loads(SNAPSHOT.read_text(encoding="utf-8"))["about"] == ABOUT
    assert SNAPSHOT.read_text(encoding="utf-8") == _text(stored)


PATTERNS: dict[str, set[str]] = {
    "poettmann_carpenter": set(),
    "baxendell_thomas": set(),
    "fancher_brown": set(),
    "hagedorn_brown": set(),
    "hagedorn_brown_modified": {"bubble"},
    "beggs_brill": {"stratified", "slug", "bubble"},
    "beggs_brill_palmer": {"stratified", "transition", "slug", "bubble"},
    "orkiszewski": {"bubble", "slug", "transition", "annular"},
    "orkiszewski_modified": {"bubble", "slug", "transition", "annular"},
    "duns_ros": {"bubble", "slug", "transition", "annular"},
    "chierici": {"bubble", "slug", "transition", "annular"},
    "aziz_govier_fogarasi": {"bubble", "slug", "transition", "annular"},
    "pearson": {"slug", "annular"},
    "mukherjee_brill": {"stratified", "bubble", "slug", "annular"},
    "hasan_kabir": {"bubble", "dispersed", "slug", "churn", "annular"},
    "dukler": set(),
    "dukler_eaton": set(),
    "dukler_hughmark": set(),
    "dukler_minami": set(),
    "eaton": set(),
    "lockhart_martinelli": set(),
    "olujic": {"bubble"},
    "guzhov": {"stratified", "slug"},
    "yocum": set(),
    "oliemans": set(),
}
"""The flow patterns that each method names, besides ``"unknown"`` for a method or a
region without one."""
_NOT_A_PATTERN = {"liquid", "gas", "unknown", "outside the domain", "above 1e8 Pa/m"}


@pytest.mark.parametrize("name", available_correlations())
def test_lines_pass_through_every_pattern_of_a_method(
    name: CorrelationName, stored: dict[str, dict[str, dict[str, list[Row]]]]
) -> None:
    """If a method gains a pattern, a line of the scan has to cross it."""
    rows = [row for lines in stored[name].values() for line in lines.values() for row in line]
    seen = {row[side] for row in rows for side in ("from", "to")}
    assert seen - _NOT_A_PATTERN == PATTERNS[name]
    # Every line starts or ends in single-phase flow, where the method hands over.
    assert {"liquid", "gas"} <= seen


# What *Scope and limitations* quotes from the file. After the file is written again,
# these tests say which numbers of that page are no longer those of the code.

_SINGLE_PHASE = {"liquid", "gas"}
G = 9.80665


def _sized(
    stored: dict[str, dict[str, dict[str, list[Row]]]], name: str | None = None
) -> list[tuple[str, str, str, Row]]:
    """Method, pipe, line and jump, for every jump of the file that has sizes."""
    return [
        (method, pipe, line, row)
        for method, pipes in stored.items()
        if name is None or method == name
        for pipe, lines in pipes.items()
        for line, rows in lines.items()
        for row in rows
        if "total" in row
    ]


def _between_patterns(row: Row) -> bool:
    return row["from"] != row["to"] and not {row["from"], row["to"]} & _SINGLE_PHASE


def _mixture_velocity(line: str, row: Row) -> float:
    return float(LINES[line][1] + row["at"])


def _gradient(name: CorrelationName, pipe: str, vsl: float, vsg: float) -> GradientResult:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        return pressure_gradient(_state(pipe, vsl, vsg), method=name)


def test_numbers_of_jumps_that_scope_quotes(
    stored: dict[str, dict[str, dict[str, list[Row]]]],
) -> None:
    every = [row for lines in stored.values() for line in lines.values() for row in line.values()]
    assert sum(len(lines) for pipes in stored.values() for lines in pipes.values()) == 224
    assert sum(len(rows) for rows in every) == 520
    sized = [row for _, _, _, row in _sized(stored)]
    assert len(sized) == 520 - 15  # the others have a side on which there is no number
    between = [abs(row["total"]) for row in sized if _between_patterns(row)]
    assert len(between) == 204
    assert sum(size < 0.01 for size in between) == 85
    assert sum(size > 0.1 for size in between) == 54
    assert sum(size > 0.5 for size in between) == 18
    assert sum(row["from"] == row["to"] for row in sized) == 50
    handovers = [abs(r["total"]) for r in sized if {r["from"], r["to"]} & _SINGLE_PHASE]
    assert len(handovers) == 251
    assert sum(size > 0.1 for size in handovers) == 141


LARGEST_BETWEEN_PATTERNS = {
    "hagedorn_brown_modified": 0.771,
    "beggs_brill": 0.384,
    "beggs_brill_palmer": 0.282,
    "orkiszewski": 0.165,
    "orkiszewski_modified": 0.156,
    "duns_ros": 0.075,
    "chierici": 0.189,
    "aziz_govier_fogarasi": 0.387,
    "pearson": 0.676,
    "mukherjee_brill": 0.998,
    "hasan_kabir": 0.794,
    "olujic": 0.111,
    "guzhov": 0.995,
}
"""The largest step of each method between two of its flow patterns, as a fraction of
the larger gradient."""


def test_largest_step_of_each_method_between_two_patterns(
    stored: dict[str, dict[str, dict[str, list[Row]]]],
) -> None:
    largest: dict[str, float] = {}
    for name, _, _, row in _sized(stored):
        if _between_patterns(row):
            largest[name] = max(largest.get(name, 0.0), abs(row["total"]))
    assert largest == pytest.approx(LARGEST_BETWEEN_PATTERNS, abs=0.002)
    by_pipe = {"well": 0.0, "line": 0.0, "descent": 0.0}
    for _, pipe, _, row in _sized(stored, "mukherjee_brill"):
        if _between_patterns(row):
            by_pipe[pipe] = max(by_pipe[pipe], abs(row["total"]))
    assert by_pipe == pytest.approx({"well": 0.214, "line": 0.686, "descent": 0.998}, abs=0.002)


INSIDE_A_PATTERN = {
    # A Reynolds number passes the laminar limit of a friction factor: 2,000 in
    # `beggs_brill`, 2,300 in Dukler's friction, 2,100 in the others (of the mixture, of
    # the liquid layer of `mukherjee_brill`, of one phase in `oliemans`).
    "beggs_brill": 1,
    "beggs_brill_palmer": 1,
    "mukherjee_brill": 4,
    "dukler": 1,
    "dukler_eaton": 1,
    "dukler_minami": 2,
    "guzhov": 1,
    "oliemans": 6,
    # A phase passes a Reynolds number of 1,000, where its class changes, or of 2,100.
    "lockhart_martinelli": 12,
    # One at the laminar limit, and the others where two pieces of a chart or of an
    # equation meet: the fit of Hughmark's curve, Eaton's friction chart, the two
    # liquid-distribution coefficients of Orkiszewski at 10 ft/s, the no-slip density of
    # the modified method, the film of mist flow at 5 % of the diameter, the entrainment
    # of Hasan & Kabir, Yocum's chart at a Froude number squared of 4.
    "dukler_hughmark": 3,
    "eaton": 4,
    "orkiszewski": 3,
    "orkiszewski_modified": 3,
    "aziz_govier_fogarasi": 3,
    "hasan_kabir": 1,
    "yocum": 4,
}
"""Jumps of 1 % or more inside one flow pattern, by method, and where they are."""


def test_jumps_inside_a_pattern_are_where_scope_says(
    stored: dict[str, dict[str, dict[str, list[Row]]]],
) -> None:
    inside = [(n, pipe, line, r) for n, pipe, line, r in _sized(stored) if r["from"] == r["to"]]
    count: dict[str, int] = {}
    for name, _, _, _ in inside:
        count[name] = count.get(name, 0) + 1
    assert count == INSIDE_A_PATTERN
    at_a_reynolds_number = sum(
        INSIDE_A_PATTERN[name]
        for name in (
            "beggs_brill",
            "beggs_brill_palmer",
            "mukherjee_brill",
            "dukler",
            "dukler_eaton",
            "dukler_minami",
            "guzhov",
            "oliemans",
            "lockhart_martinelli",
        )
    )
    assert at_a_reynolds_number + 2 == 31  # and one each in `dukler_hughmark` and `eaton`

    line_pipe = PIPES["line"]
    for name, pipe, line, row in inside:
        velocity = _mixture_velocity(line, row)
        if name == "yocum":
            assert velocity**2 / (G * line_pipe["diameter"]) == pytest.approx(4.0, rel=1e-4)
        elif name == "orkiszewski":
            assert velocity == pytest.approx(10.0 * 0.3048, rel=1e-4)
        elif name == "orkiszewski_modified":
            # Where the slug density meets the no-slip density, and none at 10 ft/s.
            held, at = LINES[line]
            vsl, vsg = (at, row["at"]) if held == "vsl" else (row["at"], at)
            assert velocity > 4.0
            slip = _gradient("orkiszewski_modified", pipe, vsl, vsg).holdup
            assert slip == pytest.approx(vsl / velocity, rel=1e-4)
        elif name == "hasan_kabir":
            # The two pieces of the entrainment meet at a critical gas velocity of 4.
            well = PIPES["well"]
            critical = row["at"] * 1.3e-5 / 0.025 * math.sqrt(well["rho_g"] / 850.0) * 1.0e4
            assert critical == pytest.approx(4.0, rel=1e-4)
        elif name == "lockhart_martinelli":
            assert pipe == "line"
            gas_varies = LINES[line][0] == "vsl"
            density, viscosity = (line_pipe["rho_g"], 1.3e-5) if gas_varies else (850.0, 2e-3)
            reynolds = density * row["at"] * line_pipe["diameter"] / viscosity
            assert any(reynolds == pytest.approx(limit, rel=1e-4) for limit in (1000.0, 2100.0))
    largest = max(abs(r["friction"]) for n, _, _, r in inside if n == "lockhart_martinelli")
    assert largest == pytest.approx(0.358, abs=0.002)
    # A friction factor of the mixture that goes from laminar to turbulent, in ten methods
    # (`dukler_minami` twice); in the layers of `mukherjee_brill` and the phases of
    # `oliemans` the same limit gives less.
    laminar = [
        abs(row["friction"])
        for name, pipe, _, row in inside
        if pipe == "line" and name not in {"lockhart_martinelli", "yocum"}
        if 0.33 < abs(row["friction"]) < 0.45
    ]
    assert len(laminar) == 11
    assert min(laminar) == pytest.approx(0.346, abs=0.002)
    assert max(laminar) == pytest.approx(0.415, abs=0.002)


def test_modified_orkiszewski_method_steps_where_its_slug_density_meets_the_no_slip_one() -> None:
    """Friction from 1.08 to 2.62 kPa/m at a gas velocity of 17.96 m/s in the well.

    From there on the modified method takes the density and the friction of the mixture
    without slip (Brill & Mukherjee 1999, Eqs. 4.83 and 4.84), which has the mass of the
    gas that the friction of slug flow leaves out. The original method goes on.
    """
    before = _gradient("orkiszewski_modified", "well", 0.3, 17.94)
    after = _gradient("orkiszewski_modified", "well", 0.3, 17.98)
    assert before.friction == pytest.approx(1076.0, rel=0.01)
    assert after.friction == pytest.approx(2618.0, rel=0.01)
    assert after.elevation == pytest.approx(before.elevation, rel=0.002)
    original = [_gradient("orkiszewski", "well", 0.3, vsg).friction for vsg in (17.94, 17.98)]
    assert original[1] == pytest.approx(original[0], rel=0.005)


def test_stratified_flow_of_mukherjee_brill_in_a_descent_with_little_liquid() -> None:
    """Tens of kPa/m of friction, from a layer of liquid at tens of m/s.

    In the line that descends at 30°, with the liquid at 0.03 m/s, the holdup of the
    correlation is 4.0 × 10⁻³ with the gas at 0.1 m/s and 4.5 × 10⁻⁴ at 6.4 m/s. The
    velocity of the liquid layer, ``v_sL / H_L``, is then 7.5 and 66 m/s, and its wall
    shear goes with the square of it. Just above 6.4 m/s the method has annular flow.
    With less liquid the gradient passes 10⁸ Pa/m, and then the layer is too thin for
    the equations. With the liquid at 3 m/s the friction is four times that of
    ``beggs_brill_palmer``.
    """
    slow = _gradient("mukherjee_brill", "descent", 0.03, 0.1)
    fast = _gradient("mukherjee_brill", "descent", 0.03, 6.4)
    assert slow.regime is fast.regime is FlowRegime.STRATIFIED
    assert slow.friction == pytest.approx(2751.0, rel=0.01)
    assert fast.friction == pytest.approx(86600.0, rel=0.01)
    assert 0.03 / slow.holdup == pytest.approx(7.5, rel=0.01)
    assert 0.03 / fast.holdup == pytest.approx(66.0, rel=0.01)
    annular = _gradient("mukherjee_brill", "descent", 0.03, 6.5)
    assert annular.regime is FlowRegime.ANNULAR
    assert annular.friction == pytest.approx(73.0, rel=0.02)

    assert abs(_gradient("mukherjee_brill", "descent", 1e-3, 0.1).total) > LARGEST
    with pytest.raises(CorrelationDomainError, match="holdup vanishes"):
        _gradient("mukherjee_brill", "descent", 2e-4, 0.1)

    for vsg in (0.01, 0.1, 0.5):
        ours = _gradient("mukherjee_brill", "descent", 3.0, vsg)
        theirs = _gradient("beggs_brill_palmer", "descent", 3.0, vsg)
        assert ours.regime is FlowRegime.STRATIFIED
        assert 4000.0 < ours.friction < 5300.0
        assert 3.5 < ours.friction / theirs.friction < 4.2


# The search itself, on functions whose jumps are known.

LOW, HIGH = -5.0, 1.7
"""Ends of a made-up line, as those of a line of the liquid."""


def _curve(x: float, power: float = 1.8) -> float:
    """A gradient that goes with a power of the velocity, as friction does with 1.8."""
    return float(10.0 ** (power * x))


def _made_up(
    factors: dict[float, float], patterns: dict[float, str] | None = None, power: float = 1.8
) -> Callable[[float], Point]:
    """A curve multiplied by a factor from each position of ``factors`` on.

    Its pattern is ``"first"``, and from each position of ``patterns`` on the one given.
    """

    def f(x: float) -> Point:
        total = _curve(x, power)
        for position, factor in factors.items():
            if x >= position:
                total *= factor
        label = "first"
        for position, pattern in (patterns or {}).items():
            if x >= position:
                label = pattern
        return Point(x, label, total, total, 0.0, 0.5, total)

    return f


def _size(factor: float) -> float:
    """The jump of a factor as a fraction of the larger of the two gradients."""
    return (factor - 1.0) / max(factor, 1.0)


def _found(f: Callable[[float], Point]) -> list[tuple[float, float]]:
    """Position and size of each jump that the search finds on a made-up line."""
    return [
        (0.5 * (a.x + b.x), (b.total - a.total) / max(a.scale, b.scale))
        for a, b in find_jumps(f, LOW, HIGH)
    ]


@pytest.mark.parametrize("power", [1.8, 6.8])
def test_search_finds_a_jump_whatever_the_curve_around_it(power: float) -> None:
    """A jump down by 1.2 %, at two hundred places between the points of the first walk.

    The second difference of three points of a curve as steep as the power 6.8 is 4.8 %
    of it at the distance of the first walk, and 1.2 % at half of that. There it is the
    size of the jump, and takes it away when the jump is between the first two of the
    three points: a search that reads one second difference stops above the jump at 99
    of these 200 places. The three second differences of five points do not agree there.
    """
    for k in range(200):
        position = 0.3 + 0.0937 * k / 200
        found = _found(_made_up({position: 0.988}, power=power))
        assert len(found) == 1, position
        assert found[0][0] == pytest.approx(position, abs=1e-10)
        assert found[0][1] == pytest.approx(-0.012, rel=1e-6)


def test_search_leaves_out_a_small_jump_and_keeps_a_boundary_without_one() -> None:
    f = _made_up({-2.0: 1.005}, {0.5: "second"})
    found = find_jumps(f, LOW, HIGH)
    assert [(a.label, b.label) for a, b in found] == [("first", "second")]
    assert _found(f)[0] == pytest.approx((0.5, 0.0), abs=1e-10)
    row = _row(*found[0])
    assert row == {
        "at": pytest.approx(10.0**0.5, rel=1e-6),
        "from": "first",
        "to": "second",
        "gradient": pytest.approx(_curve(0.5) * 1.005, rel=1e-4),
        "total": 0.0,
        "friction": 0.0,
        "elevation": 0.0,
        "holdup": 0.0,
    }


def test_search_does_not_take_a_bend_for_a_jump() -> None:
    def f(x: float) -> Point:
        total = _curve(x) + 400.0 * max(x - 0.123, 0.0)
        return Point(x, "first", total, total, 0.0, 0.5, total)

    assert find_jumps(f, LOW, HIGH) == []


def test_search_takes_a_gradient_that_goes_back_and_forth_at_a_limit_for_one_jump() -> None:
    """Three steps within a part in 10¹⁰ of the velocity: up, down and up again."""
    found = _found(_made_up({0.2: 1.3, 0.2 + 2e-11: 1.0 / 1.3, 0.2 + 5e-11: 1.3}))
    assert found == [pytest.approx((0.2, _size(1.3)), abs=1e-9)]
    # A step up and the same step down that close leave nothing.
    assert _found(_made_up({0.2: 1.3, 0.2 + 2e-11: 1.0 / 1.3})) == []


def test_search_keeps_the_two_sides_of_a_region_without_numbers() -> None:
    def f(x: float) -> Point:
        if 0.1 <= x < 0.4:
            return _no_number(x, "outside the domain")
        return Point(x, "first", _curve(x), _curve(x), 0.0, 0.5, _curve(x))

    found = find_jumps(f, LOW, HIGH)
    rows = [_row(before, after) for before, after in found]
    assert rows == [
        {"at": pytest.approx(10.0**0.1, rel=1e-5), "from": "first", "to": "outside the domain"},
        {"at": pytest.approx(10.0**0.4, rel=1e-5), "from": "outside the domain", "to": "first"},
    ]


def test_text_of_the_file_is_read_back_as_it_was_written() -> None:
    jumps = {"a": {"well": {"one": [{"at": 1.5, "from": "x", "to": "y"}], "two": []}}}
    assert json.loads(_text(jumps)) == {"about": ABOUT, "jumps": jumps}


def test_difference_between_two_lines_is_said() -> None:
    row = {"at": 1.5, "from": "slug", "to": "annular", "gradient": 2000.0}
    row |= {"total": -0.25, "friction": 0.05, "elevation": -0.3, "holdup": -0.1}
    assert _differences([row], [row]) == []
    assert _differences([row | {"at": 1.50001}], [row]) == []
    assert _differences([row | {"total": -0.2501}], [row]) == []
    for moved in ({"at": 1.5001}, {"total": -0.2504}, {"gradient": 2001.0}, {"holdup": -0.1003}):
        assert len(_differences([row | moved], [row])) == 2, moved
    assert _differences([row | {"to": "transition"}], [row]) == [
        "was: slug > annular at 1.5 m/s",
        "now: slug > transition at 1.5 m/s",
    ]
    assert len(_differences([], [row])) == 2
    bare = {"at": 1.5, "from": "slug", "to": "annular"}
    assert len(_differences([bare], [row])) == 2


@settings(max_examples=100, deadline=None)
@given(
    start=st.floats(LOW + 0.05, LOW + 0.5),
    gaps=st.lists(st.floats(0.02, 2.0), min_size=0, max_size=3),
    sizes=st.lists(st.floats(0.012, 0.9), min_size=4, max_size=4),
    up=st.lists(st.booleans(), min_size=4, max_size=4),
    power=st.floats(0.0, 7.0),
)
def test_search_finds_every_jump_of_a_made_up_gradient(
    start: float, gaps: list[float], sizes: list[float], up: list[bool], power: float
) -> None:
    """Up to four jumps of 1.2 % or more, up or down, at least 0.02 apart on the line.

    That is more than the distance between two points of the first walk, 0.014: what two
    jumps between the same two points do is in the module docstring.
    """
    positions = [start]
    for gap in gaps:
        positions.append(positions[-1] + gap)
    positions = [x for x in positions if x < HIGH - 0.05]
    factors = [
        1.0 / (1.0 - size) if rises else 1.0 - size for size, rises in zip(sizes, up, strict=True)
    ]
    found = _found(_made_up(dict(zip(positions, factors, strict=False)), power=power))
    assert [x for x, _ in found] == pytest.approx(positions, abs=1e-10)
    for (_, size), factor in zip(found, factors, strict=False):
        assert size == pytest.approx(_size(factor), rel=1e-6)
