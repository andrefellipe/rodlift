"""A surface card that is not one whole pumping cycle (issue #276).

``diagnose`` takes its card as periodic. The cards here are those of five simulated wells,
whose pump card is known: three beam units, the motion of two harmonics and a long-stroke
unit. A card of fewer points is the simulated one read at equal times by interpolation.
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from rodlift._report import collect
from rodlift._typing import FloatArray
from rodlift.exceptions import InvalidInputError, SimulationWarning
from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    DiagnosticMethod,
    Pump,
    PumpingUnit,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
    diagnose,
    estimate_damping,
    simulate,
)
from rodlift.rodpump.diagnose import (
    _check_one_cycle,
    _extrapolation,
    _open_part,
    _phase_gaps,
    _strokes,
)

IN = 0.0254
STARTS = [0.0, 0.125, 0.25, 0.375, 0.5, 0.625, 0.75, 0.875]
"""Where a card starts, in cycles after the bottom of the stroke."""
DIMENSIONS = {
    "class_i": (111.0, 96.05, 114.0, 37.0, 151.34, 96.0),
    "class_iii": (222.0, 186.0, 135.75, 31.5, 169.37, 124.0),
    "air_balanced": (150.0, 80.0, 110.0, 36.0, 120.0, 80.0),
}


class LongStroke:
    """A long-stroke unit: constant speed between two reversals of sinusoidal speed.

    Each reversal takes ``reversal`` radians of the turn, 4.8 % of the cycle by default.
    """

    def __init__(
        self, *, stroke_length: float, strokes_per_minute: float, reversal: float = 0.3
    ) -> None:
        self._stroke, self._speed, self._reversal = stroke_length, strokes_per_minute, reversal
        self._rate = stroke_length / (math.pi - reversal + 2.0 * reversal / math.pi)  # m/rad

    @property
    def stroke_length(self) -> float:
        return self._stroke

    @property
    def strokes_per_minute(self) -> float:
        return self._speed

    @property
    def period(self) -> float:
        return 60.0 / self._speed

    def position(self, theta: float) -> float:
        x = theta % (2.0 * math.pi)
        rate, reversal = self._rate, self._reversal
        half, turn = reversal / 2.0, rate * reversal / math.pi
        if x <= half:
            return turn * (1.0 - math.cos(math.pi * x / reversal))
        if x <= math.pi - half:
            return turn + rate * (x - half)
        if x <= math.pi + half:
            return (
                turn
                + rate * (math.pi - reversal)
                + turn * math.cos(math.pi * (x - math.pi) / reversal)
            )
        if x <= 2.0 * math.pi - half:
            return turn + rate * (math.pi - reversal) - rate * (x - math.pi - half)
        return turn * (1.0 - math.cos(math.pi * (x - 2.0 * math.pi) / reversal))

    def velocity(self, theta: float) -> float:
        x = theta % (2.0 * math.pi)
        rate, reversal = self._rate, self._reversal
        half = reversal / 2.0
        if x <= half:
            per_radian = rate * math.sin(math.pi * x / reversal)
        elif x <= math.pi - half:
            per_radian = rate
        elif x <= math.pi + half:
            per_radian = -rate * math.sin(math.pi * (x - math.pi) / reversal)
        elif x <= 2.0 * math.pi - half:
            per_radian = -rate
        else:
            per_radian = rate * math.sin(math.pi * (x - 2.0 * math.pi) / reversal)
        return per_radian * 2.0 * math.pi / self.period


def _unit(geometry: str, strokes_per_minute: float = 8.0) -> PumpingUnit:
    a, c, p, r, k, i = DIMENSIONS[geometry]
    return PumpingUnit(
        geometry=geometry,  # type: ignore[arg-type]
        a=a * IN, c=c * IN, p=p * IN, r=r * IN, k=k * IN, i=i * IN,
        strokes_per_minute=strokes_per_minute,
    )  # fmt: skip


def _rods(*sections: tuple[float, float], polished_rod: float = 1.25) -> RodString:
    """Rod string from (length m, diameter in) pairs, surface first."""
    return RodString(
        tuple(RodSection(length=length, diameter=d * IN) for length, d in sections),
        polished_rod_diameter=polished_rod * IN,
    )


TUBING = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN)
WELLS: dict[str, dict[str, Any]] = {
    # The well of the issue.
    "harmonics, 1300 m": {
        "rods": _rods((600.0, 0.875), (700.0, 0.75)),
        "pump": Pump(plunger_diameter=1.75 * IN, dead_space=0.5),
        "motion": SurfaceMotion(stroke_length=2.5, strokes_per_minute=9.0),
        "fluid": BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.4),
        "pressures": (1.5e6, 1.0e6),
        "temperature": 340.0,
    },
    "Class I, 800 m": {
        "rods": _rods((800.0, 0.875)),
        "pump": Pump(plunger_diameter=2.25 * IN, dead_space=0.3),
        "motion": _unit("class_i", 12.0),
        "fluid": BlackOil(api=25.0, gas_sg=0.7, gor=0.0, water_cut=0.8),
        "pressures": (2.0e6, 0.8e6),
        "temperature": 330.0,
    },
    "Class III, 2400 m": {
        "rods": _rods((800.0, 1.0), (800.0, 0.875), (800.0, 0.75), polished_rod=1.5),
        "pump": Pump(plunger_diameter=1.5 * IN, dead_space=0.5),
        "motion": _unit("class_iii", 6.0),
        "fluid": BlackOil(api=35.0, gas_sg=0.7, gor=0.0, water_cut=0.3),
        "pressures": (3.0e6, 1.2e6),
        "temperature": 360.0,
    },
    "air balanced, 1700 m": {
        "rods": _rods((900.0, 0.875), (800.0, 0.75)),
        "pump": Pump(plunger_diameter=1.75 * IN, dead_space=0.4),
        "motion": _unit("air_balanced", 8.0),
        "fluid": BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.5),
        "pressures": (1.0e6, 1.0e6),
        "temperature": 345.0,
    },
    "long stroke, 2000 m": {
        "rods": _rods((1000.0, 1.0), (1000.0, 0.875), polished_rod=1.5),
        "pump": Pump(plunger_diameter=2.25 * IN, dead_space=0.5),
        "motion": LongStroke(stroke_length=7.3, strokes_per_minute=3.5),
        "fluid": BlackOil(api=28.0, gas_sg=0.7, gor=0.0, water_cut=0.6),
        "pressures": (2.5e6, 1.0e6),
        "temperature": 350.0,
    },
}


class Card:
    """The surface card of a simulated well, its pump load, and what a diagnosis needs."""

    def __init__(self, well: dict[str, Any]) -> None:
        intake, wellhead = well["pressures"]
        result = simulate(
            well["rods"],
            TUBING,
            well["pump"],
            well["motion"],
            well["fluid"],
            intake_pressure=intake,
            wellhead_pressure=wellhead,
            pump_temperature=well["temperature"],
            surface_temperature=300.0,
            damping_viscosity=0.0,
            damping_factor=0.1,
        )
        assert result.status == "ok"
        self.rods: RodString = well["rods"]
        self.position, self.load = result.surface_position, result.surface_load
        self.pump_load, self.pump_position = result.pump_load, result.pump_position
        self.fluid_load = float(np.ptp(result.pump_load))
        self.arguments: dict[str, Any] = {
            "strokes_per_minute": well["motion"].strokes_per_minute,
            "discharge_pressure": result.discharge_pressure,
            "wellhead_pressure": wellhead,
            "damping_factor": 0.1,
        }

    def read(self, points: int, start: float = 0.0) -> tuple[FloatArray, FloatArray, FloatArray]:
        """Position, load and pump load of one whole cycle of ``points`` points.

        Read from the simulated card at equal times, from ``start`` cycles after the
        bottom of the stroke.
        """
        native = self.position.size
        at = (start + np.arange(points) / points) % 1.0 * native
        position, load, pump_load = (
            np.interp(at, np.arange(native + 1), np.append(series, series[0]))
            for series in (self.position, self.load, self.pump_load)
        )
        return position, load, pump_load

    def error(
        self, position: FloatArray, load: FloatArray, pump_load: FloatArray, **more: Any
    ) -> tuple[float, float]:
        """Error of the diagnosed pump load: (root mean square, largest), of the fluid load.

        What ``diagnose`` says of the card is not looked at here.
        """
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SimulationWarning)
            diagnosed = diagnose(self.rods, position, load, **{**self.arguments, **more})
        error = (diagnosed.pump_load - pump_load) / self.fluid_load
        return float(np.sqrt(np.mean(error**2))), float(np.max(np.abs(error)))


@pytest.fixture(scope="module")
def cards() -> dict[str, Card]:
    return {name: Card(well) for name, well in WELLS.items()}


@pytest.fixture(scope="module")
def card(cards: dict[str, Card]) -> Card:
    """The card of the issue."""
    return cards["harmonics, 1300 m"]


def _cut(part: float) -> Callable[[FloatArray], FloatArray]:
    """The card without its last ``part``."""
    return lambda series: series[: series.size - max(1, round(part * series.size))]


def _more(part: float) -> Callable[[FloatArray], FloatArray]:
    """The card and the first ``part`` of the next cycle."""
    return lambda series: np.append(series, series[: max(1, round(part * series.size))])


def _repeated(series: FloatArray) -> FloatArray:
    """The card with its first point again at the end."""
    return np.append(series, series[0])


def _said(position: FloatArray) -> list[str]:
    """What the check reports of a position."""
    with collect() as reports:
        _check_one_cycle(position, 6.0)
    assert all(category is SimulationWarning for category, _ in reports)
    return [message for _, message in reports]


def _motion(name: str, points: int, start: float) -> FloatArray:
    """The position of a motion over one cycle, computed and not simulated."""
    theta = 2.0 * math.pi * (start + np.arange(points) / points)
    if name == "long_stroke":
        unit = LongStroke(stroke_length=7.3, strokes_per_minute=3.5)
        return np.array([unit.position(float(angle)) for angle in theta])
    if name == "harmonic":
        return np.asarray(1.25 * (1.0 - np.cos(theta)), dtype=float)
    if name == "two_harmonics":
        motion = SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0)
        return np.asarray(motion.position(theta), dtype=float)
    return np.asarray(_unit(name).position(theta), dtype=float)


def _unequal_reversals(points: int, start: float, bottom: float, top: float) -> FloatArray:
    """A long stroke whose reversals take ``bottom`` and ``top`` of the cycle, from the bottom."""
    fine = 200 * points
    x = (start + np.arange(fine) / fine) % 1.0
    speed = np.select(
        [x <= bottom / 2.0, x <= 0.5 - top / 2.0, x <= 0.5 + top / 2.0, x <= 1.0 - bottom / 2.0],
        [np.sin(np.pi * x / bottom), 1.0, -np.sin(np.pi * (x - 0.5) / top), -1.0],
        default=np.sin(np.pi * (x - 1.0) / bottom),
    )
    speed -= np.mean(speed)  # the position closes
    return np.asarray(np.cumsum(speed)[::200] / fine, dtype=float)


SMOOTH = ["class_i", "class_iii", "air_balanced", "harmonic", "two_harmonics"]


# --------------------------------------------------------------------------- #
# The cards of the issue
# --------------------------------------------------------------------------- #
def test_the_whole_card_of_the_issue_is_diagnosed_without_a_word(card: Card) -> None:
    """Warnings are errors in the suite."""
    diagnosed = diagnose(card.rods, card.position, card.load, **card.arguments)
    error = (diagnosed.pump_load - card.pump_load) / card.fluid_load
    assert card.position.size == 1334
    assert float(np.sqrt(np.mean(error**2))) < 0.001
    assert float(np.max(np.abs(error))) == pytest.approx(0.006, abs=0.001)


@pytest.mark.parametrize(
    ("kept", "read", "rms", "largest"),
    [
        (0.98, 2.5, 0.030, 0.163),  # the errors of the issue, and of the docstring
        (0.90, 11, 0.165, 0.792),
    ],
)
def test_the_card_of_the_issue_cut_before_its_end_is_reported(
    card: Card, kept: float, read: float, rms: float, largest: float
) -> None:
    points = int(kept * card.position.size)
    position, load = card.position[:points], card.load[:points]
    with pytest.warns(SimulationWarning) as said:
        diagnosed = diagnose(card.rods, position, load, **card.arguments)
    assert len(said) == 1
    assert said[0].filename == __file__
    message = str(said[0].message)
    assert message.startswith(
        "the surface card is not one whole cycle: its last point does not lead back to its first."
    )
    assert f"in about {read:.2g} % of a cycle" in message
    # The pump card is wrong by what the issue measured: the warning is deserved.
    error = (diagnosed.pump_load - card.pump_load[:points]) / card.fluid_load
    assert float(np.sqrt(np.mean(error**2))) == pytest.approx(rms, abs=0.001)
    assert float(np.max(np.abs(error))) == pytest.approx(largest, abs=0.002)


@pytest.mark.parametrize("method", ["finite_difference", "fourier"])
def test_the_warning_does_not_depend_on_the_method(card: Card, method: DiagnosticMethod) -> None:
    position, load = _cut(0.05)(card.position), _cut(0.05)(card.load)
    with pytest.warns(SimulationWarning, match="in about 5.9 % of a cycle") as said:
        diagnose(card.rods, position, load, method=method, **card.arguments)
    assert len(said) == 1


def test_a_card_that_starts_elsewhere_in_the_cycle_is_whole(cards: dict[str, Card]) -> None:
    """Periodic wherever it starts: nothing is said, and the pump card is the same one."""
    for well in cards.values():
        reference = diagnose(well.rods, well.position, well.load, **well.arguments)
        for shift in (1, 7, well.position.size // 4, well.position.size // 2, -3):
            position, load = np.roll(well.position, shift), np.roll(well.load, shift)
            assert _said(position) == []
            moved = diagnose(well.rods, position, load, **well.arguments)
            np.testing.assert_allclose(
                moved.pump_load, np.roll(reference.pump_load, shift), rtol=0, atol=1e-6
            )


def test_a_cycle_and_a_part_of_the_next_is_reported(card: Card) -> None:
    for part, read in ((0.02, "2.7"), (0.10, "14"), (0.25, "31")):
        position, load = _more(part)(card.position), _more(part)(card.load)
        with pytest.warns(SimulationWarning, match=f"in about {read} % of a cycle") as said:
            diagnose(card.rods, position, load, **card.arguments)
        assert len(said) == 1


# --------------------------------------------------------------------------- #
# More than one cycle
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("cycles", [2, 3])
def test_a_card_of_several_cycles_is_reported(card: Card, cycles: int) -> None:
    """It closes, so only the count of the strokes sees it."""
    position, load = np.tile(card.position, cycles), np.tile(card.load, cycles)
    with pytest.warns(SimulationWarning) as said:
        diagnose(card.rods, position, load, **card.arguments)
    assert len(said) == 1
    assert said[0].filename == __file__
    assert str(said[0].message) == (
        "the surface card holds more than one pumping cycle: the polished rod rises and "
        f"falls about {cycles} times in it, and the card is taken as one cycle of 6.67 s "
        "(60 / strokes_per_minute). Give one cycle of it"
    )
    rms, _ = card.error(position, load, np.tile(card.pump_load, cycles))
    assert rms > 0.2


def test_two_cycles_at_half_the_speed_are_the_same_calculation(card: Card) -> None:
    """The message says how the card is taken, and here that is what the caller meant."""
    one = diagnose(card.rods, card.position, card.load, **card.arguments)
    arguments = {**card.arguments, "strokes_per_minute": 4.5, "position_harmonics": 40}
    with pytest.warns(SimulationWarning, match=r"about 2 times in it.*one cycle of 13.3 s"):
        two = diagnose(card.rods, np.tile(card.position, 2), np.tile(card.load, 2), **arguments)
    np.testing.assert_allclose(two.pump_load, np.tile(one.pump_load, 2), rtol=0, atol=1e-6)
    np.testing.assert_allclose(two.pump_position, np.tile(one.pump_position, 2), atol=1e-9)


@given(
    name=st.sampled_from([*SMOOTH, "long_stroke"]),
    points=st.integers(8, 600),
    start=st.floats(0.0, 1.0),
    cycles=st.integers(1, 3),
)
def test_the_strokes_of_a_card_are_counted(
    name: str, points: int, start: float, cycles: int
) -> None:
    """With four points or more to a cycle, wherever the card starts."""
    position = np.tile(_motion(name, points, start), cycles)
    assert _strokes(position) == cycles
    assert _strokes(position[::-1]) == cycles


def test_a_card_that_is_cut_has_one_stroke(card: Card) -> None:
    """Missing or repeated parts are the matter of the other reading."""
    for change in (_cut(0.02), _cut(0.25), _more(0.02), _more(0.25), _repeated):
        assert _strokes(change(card.position)) == 1


# --------------------------------------------------------------------------- #
# The first point repeated at the end
# --------------------------------------------------------------------------- #
def test_the_first_point_repeated_at_the_end_is_one_point_too_many(card: Card) -> None:
    """Reported when the point is well over 1 % of the cycle: 2 % in a card of 50 points."""
    position, load, _ = (_repeated(series) for series in card.read(50))
    with pytest.warns(SimulationWarning, match="in about 2.6 % of a cycle") as said:
        diagnose(card.rods, position, load, **card.arguments)
    assert len(said) == 1
    assert str(said[0].message).endswith("without its first point repeated at the end")
    for points in (200, 400, 1334):
        position, load, _ = (_repeated(series) for series in card.read(points))
        diagnose(card.rods, position, load, **card.arguments)  # a warning is an error here


@given(name=st.sampled_from(SMOOTH), points=st.integers(200, 3000), start=st.floats(0.0, 1.0))
def test_a_repeated_point_of_a_beam_card_of_200_points_is_under_the_floor(
    name: str, points: int, start: float
) -> None:
    """Half of 1 % of a cycle or less, read as under 1 % wherever the card starts."""
    position = _repeated(_motion(name, points, start))
    assert _phase_gaps(position, 3)[0] < 0.0095
    assert _open_part(position) is None


def test_the_part_read_is_that_of_a_harmonic_motion() -> None:
    """Where a long-stroke unit reverses, one point is several times what it is elsewhere."""
    for start, seen in ((0.0, True), (0.5, True), (0.25, False), (0.75, False)):
        part = _open_part(_repeated(_motion("long_stroke", 300, start)))
        assert (part is not None) is seen
        if part is not None:
            assert 4.0 < part * 300 < 8.0  # one point of 300, read as 4 to 8


def test_what_a_repeated_point_costs(cards: dict[str, Card]) -> None:
    """The numbers of the docstring: 0.5 % of a cycle, in a card of 200 points."""
    errors = [
        well.error(*(_repeated(series) for series in well.read(200, start)))[0]
        for well in cards.values()
        for start in STARTS
    ]
    assert 0.006 < min(errors) < 0.008
    assert 0.033 < max(errors) < 0.035


def test_what_one_percent_of_a_cycle_costs(cards: dict[str, Card]) -> None:
    """Where the floor of the warning is: 1 to 7 % of the fluid load, root mean square."""
    for change in (_cut(0.01), _more(0.01)):
        errors = np.array(
            [
                well.error(*(change(series) for series in well.read(1000, start)))
                for well in cards.values()
                for start in STARTS
            ]
        )
        assert 0.009 < np.min(errors[:, 0]) < 0.011
        assert 0.06 < np.max(errors[:, 0]) < 0.07
        assert 0.3 < np.max(errors[:, 1]) < 0.35  # at the worst point of the worst card


# --------------------------------------------------------------------------- #
# The reading
# --------------------------------------------------------------------------- #
def test_the_weights_of_three_points_are_those_of_the_parabola_through_them() -> None:
    value, slope = _extrapolation(3)
    np.testing.assert_allclose(value, [15.0 / 8.0, -5.0 / 4.0, 3.0 / 8.0], rtol=1e-12)
    np.testing.assert_allclose(slope, [-2.0, 3.0, -1.0], rtol=1e-12)


def test_the_weights_are_computed_once_and_cannot_be_changed() -> None:
    """They are kept for the next card, so nothing may write to them."""
    value, slope = _extrapolation(7)
    again = _extrapolation(7)
    assert again[0] is value
    assert again[1] is slope
    for weights in (value, slope):
        with pytest.raises(ValueError, match="read-only"):
            weights[0] = 0.0


@given(
    points=st.integers(3, 400),
    coefficients=st.tuples(st.floats(-5.0, 5.0), st.floats(-5.0, 5.0), st.floats(-5.0, 5.0)),
)
def test_the_extrapolation_is_exact_for_a_parabola(
    points: int, coefficients: tuple[float, float, float]
) -> None:
    """Position and speed half a step past the window, for the count along the window."""
    c0, c1, c2 = coefficients
    count = np.arange(points, dtype=float)
    value, slope = _extrapolation(points)
    series = c0 + c1 * count + c2 * count**2
    scale = abs(c0) + abs(c1) * points + abs(c2) * points**2 + 1e-12
    assert float(series @ value) == pytest.approx(c0 - 0.5 * c1 + 0.25 * c2, abs=1e-9 * scale)
    assert float(series @ slope) == pytest.approx(c1 - c2, abs=1e-9 * scale)


@pytest.mark.parametrize("points", [200, 1000])
@pytest.mark.parametrize("missing", [0.01, 0.02, 0.05, 0.10])
def test_the_reading_of_a_harmonic_motion_is_the_part_that_is_missing(
    points: int, missing: float
) -> None:
    """A phase is a distance on the circle of position and speed: wherever the card was cut.

    The speed is measured against that of a whole cycle of the points that are left,
    which makes the reading smaller by the part that is missing, at most.
    """
    for start in np.arange(16) / 16.0:
        position = _cut(missing)(_motion("harmonic", points, float(start)))
        closing, inside = _phase_gaps(position, 3)
        assert (1.0 - 1.05 * missing) * missing < closing < 1.0001 * missing
        assert inside < 2e-5
        if missing > 0.01:
            # The smallest of the readings that count, which the longer windows also give.
            part = _open_part(position)
            assert part is not None
            assert 0.9 * missing < part <= closing


def test_the_shortest_window_is_read_whatever_the_longest() -> None:
    """A card of 47 points: three points resolve its cut, an eighth of the card does not."""
    position = _motion("air_balanced", 50, 0.0)[:47]
    short, long = _phase_gaps(position, 3), _phase_gaps(position, 47 // 8)
    assert short[0] > 3.0 * short[1]
    assert 0.01 < long[0] < 3.0 * long[1]
    assert _open_part(position) == short[0]


def test_half_a_cycle_reads_as_half_a_cycle() -> None:
    """The far side of the circle of position and speed: no reading is larger."""
    for position in (
        _motion("harmonic", 400, 0.0)[:200],
        _motion("harmonic", 400, 0.25)[:200],
        _motion("long_stroke", 300, 0.03)[:150],
    ):
        assert _open_part(position) == pytest.approx(0.5, rel=1e-12)
        said = _said(position)
        assert len(said) == 1
        assert "in about 50 % of a cycle" in said[0]


@given(
    name=st.sampled_from(SMOOTH),
    points=st.integers(50, 3000),
    start=st.floats(0.0, 1.0),
    missing=st.floats(0.03, 0.30),
)
def test_a_card_cut_by_three_percent_or_more_is_reported(
    name: str, points: int, start: float, missing: float
) -> None:
    """Beam units and harmonic motions, from 50 points: wherever the cut falls."""
    gone = max(1, round(missing * points))
    part = _open_part(_motion(name, points, start)[: points - gone])
    assert part is not None
    # The part read is that of a harmonic motion: within a factor of two of the part gone.
    assert 0.5 < part / (gone / points) < 2.0


@given(
    name=st.sampled_from([*SMOOTH, "long_stroke"]),
    points=st.integers(8, 3000),
    start=st.floats(0.0, 1.0),
    reverse=st.booleans(),
)
def test_a_whole_card_is_not_reported(name: str, points: int, start: float, reverse: bool) -> None:
    """Six motions, any number of points, any starting point, either direction of time."""
    position = _motion(name, points, start)
    assert _said(position[::-1] if reverse else position) == []


@given(
    name=st.sampled_from(SMOOTH),
    points=st.integers(24, 800),
    start=st.floats(0.0, 1.0),
    missing=st.floats(0.0, 0.3),
    scale=st.floats(1e-3, 1e3),
    datum=st.floats(-10.0, 10.0),
    window=st.sampled_from([3, 6, 12]),
)
def test_the_reading_does_not_depend_on_the_units_or_on_the_direction(
    name: str, points: int, start: float, missing: float, scale: float, datum: float, window: int
) -> None:
    """Metres or feet, from a datum some strokes away, upward or downward, forward or back."""
    position = _motion(name, points, start)[: points - round(missing * points)]
    if position.size < 2 * window + 1:
        return
    closing, inside = _phase_gaps(position, window)
    for other in (scale * (position + datum), scale * (datum - position)):
        assert _phase_gaps(other, window) == pytest.approx((closing, inside), rel=1e-6, abs=1e-9)
    assert _phase_gaps(position[::-1], window)[0] == pytest.approx(closing, rel=1e-9, abs=1e-12)


# --------------------------------------------------------------------------- #
# A measured card: noise in the position
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("points", [24, 50, 200, 1000])
@pytest.mark.parametrize("noise", [0.0005, 0.002, 0.005])
def test_a_whole_card_with_noise_is_not_reported(
    cards: dict[str, Card], points: int, noise: float
) -> None:
    """0.5 to 5 mm on strokes of 2.2 to 7.3 m: 200 cards of each size and noise."""
    rng = np.random.default_rng(276)
    for well in cards.values():
        for start in STARTS:
            position, _, _ = well.read(points, start)
            for _ in range(5):
                assert _said(position + rng.normal(0.0, noise, points)) == []


@pytest.mark.parametrize("points", [200, 1000])
def test_a_large_cut_is_seen_through_the_noise(cards: dict[str, Card], points: int) -> None:
    """A fifth of the cycle missing, under 2 mm of noise: every card, the long stroke too."""
    rng = np.random.default_rng(276)
    for well in cards.values():
        for start in STARTS:
            position = _cut(0.20)(well.read(points, start)[0])
            said = _said(position + rng.normal(0.0, 0.002, position.size))
            assert len(said) == 1
            assert said[0].startswith("the surface card is not one whole cycle")


# --------------------------------------------------------------------------- #
# What the check does not see, as the docstring says
# --------------------------------------------------------------------------- #
def test_a_card_of_fewer_than_24_points_is_not_checked(card: Card) -> None:
    for points in (8, 16, 23):
        position, load, _ = card.read(points + 2)
        assert position[:-2].size == points
        assert _open_part(position[:-2]) is None
        diagnose(card.rods, position[:-2], load[:-2], **card.arguments)
    assert _open_part(card.read(26)[0][:-2]) is not None


def test_a_small_cut_is_hidden_by_the_noise(card: Card) -> None:
    """The reading inside the card rises with the noise, and with it what is reported.

    1 % of the cycle missing from a card of 200 points: seen in the clean card, in half
    of the cards with 1 mm of noise, and in none of those with 50 mm.
    """
    rng = np.random.default_rng(276)
    position = _cut(0.01)(card.read(200)[0])
    assert len(_said(position)) == 1
    seen = sum(bool(_said(position + rng.normal(0.0, 0.001, position.size))) for _ in range(200))
    assert 60 < seen < 140
    for _ in range(200):
        assert _said(position + rng.normal(0.0, 0.05, position.size)) == []


def test_the_corners_of_a_long_stroke_hide_a_cut_in_a_card_of_few_points() -> None:
    """With 300 points the reversals are resolved and a cut is seen; with 40 it is not."""
    for points, seen in ((40, False), (300, True), (1000, True)):
        for start in np.arange(12) / 12.0:
            for missing in (0.03, 0.10, 0.30):
                position = _cut(missing)(_motion("long_stroke", points, float(start)))
                assert (_open_part(position) is not None) is seen


def test_a_wrong_position_at_an_end_of_the_card_is_not_a_jump(cards: dict[str, Card]) -> None:
    """The readings inside the card reach its first point and its last, and see it too."""
    for well in cards.values():
        for start in STARTS:
            for place in (0, 1, -2, -1):
                position = well.read(200, start)[0].copy()
                position[place] += 0.01
                assert _said(position) == []


def test_a_whole_card_that_starts_at_a_much_sharper_reversal_reads_as_a_jump() -> None:
    """What the check takes for a jump, as the docstring says: reversals of 1 % and 20 %."""
    for start in (0.0, 0.25, 0.5, 0.75):
        assert _open_part(_unequal_reversals(300, start, 0.05, 0.05)) is None
    sharp = _open_part(_unequal_reversals(300, 0.0, 0.01, 0.20))
    assert sharp is not None
    assert sharp > 0.05
    for start in (0.25, 0.5, 0.75):  # away from the sharp one
        assert _open_part(_unequal_reversals(300, start, 0.01, 0.20)) is None


def test_only_the_position_is_read(card: Card) -> None:
    """A load that does not close, on a position that does, is diagnosed as it is."""
    load = card.load + np.linspace(0.0, 0.3 * float(np.ptp(card.load)), card.load.size)
    diagnose(card.rods, card.position, load, **card.arguments)


def test_a_rod_that_does_not_move_has_no_cycle_to_check() -> None:
    assert _open_part(np.full(60, 1.5)) is None
    assert _said(np.full(60, 1.5)) == []


# --------------------------------------------------------------------------- #
# The number of points of a whole card
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("points", "finite_differences", "fourier"),
    [
        # lowest and highest over the five wells, of the fluid load, root mean square
        (200, (0.0043, 0.012), (0.0015, 0.0048)),
        (100, (0.0091, 0.027), (0.0045, 0.020)),
        (50, (0.0153, 0.044), (0.0102, 0.036)),
        (24, (0.032, 0.155), (0.017, 0.134)),
    ],
)
def test_what_the_number_of_points_costs(
    cards: dict[str, Card],
    points: int,
    finite_differences: tuple[float, float],
    fourier: tuple[float, float],
) -> None:
    """The worst of eight starting points of each well; the docstring has the highest."""
    for method, (low, high) in (("finite_difference", finite_differences), ("fourier", fourier)):
        worst = [
            max(well.error(*well.read(points, start), method=method)[0] for start in STARTS)
            for well in cards.values()
        ]
        assert min(worst) == pytest.approx(low, rel=0.05), method
        assert max(worst) == pytest.approx(high, rel=0.05), method


# --------------------------------------------------------------------------- #
# Where the warning is issued
# --------------------------------------------------------------------------- #
def test_the_card_is_refused_before_it_is_reported(card: Card) -> None:
    """Whatever is wrong with the other arguments is an error, with nothing said first."""
    position, load = _cut(0.10)(card.position), _cut(0.10)(card.load)
    for wrong in (
        {"damping_factor": -0.1},
        {"method": "exact"},
        {"resample": 0},
        {"strokes_per_minute": 0.0},
    ):
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            with pytest.raises(InvalidInputError):
                diagnose(card.rods, position, load, **{**card.arguments, **wrong})
        assert not record


def test_the_estimate_of_the_damping_reports_its_card_once(card: Card) -> None:
    """The card is diagnosed at every damping that is tried."""
    points = card.position.size
    step = 60.0 / 9.0 / points
    velocity = (np.roll(card.pump_position, -1) - np.roll(card.pump_position, 1)) / (2.0 * step)
    arguments = {
        "strokes_per_minute": 9.0,
        "hydraulic_power": float(np.mean(card.pump_load * velocity)),
        "discharge_pressure": card.arguments["discharge_pressure"],
        "wellhead_pressure": card.arguments["wellhead_pressure"],
    }
    whole = estimate_damping(card.rods, card.position, card.load, **arguments)
    assert whole > 0.0
    position, load = _cut(0.02)(card.position), _cut(0.02)(card.load)
    with pytest.warns(SimulationWarning, match="not one whole cycle") as said:
        estimate_damping(card.rods, position, load, **arguments)
    assert len(said) == 1
    assert said[0].filename == __file__
    # An estimate that ends with an error has diagnosed the card first, and a card that is
    # cut may be why no damping fits: the report comes with the error.
    arguments["hydraulic_power"] = 1.0e9
    with (
        pytest.warns(SimulationWarning, match="not one whole cycle") as said,
        pytest.raises(InvalidInputError, match="does not carry more power"),
    ):
        estimate_damping(card.rods, position, load, **arguments)
    assert len(said) == 1
    with pytest.raises(InvalidInputError, match="does not carry more power"):
        estimate_damping(card.rods, card.position, card.load, **arguments)
