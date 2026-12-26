"""The measurement of ``refusal_time``, on a clock that moves only by what a refusal costs."""

from __future__ import annotations

import itertools
from collections.abc import Callable, Iterable, Iterator

import pytest

from refusal_time import LIMIT, LONG, SHORT, times_as_long


class Machine:
    """Refuses a text in ``cost`` of its length, times the load of the moment."""

    def __init__(self, cost: Callable[[int], float], load: Iterable[float] = ()) -> None:
        self.cost = cost
        self.load: Iterator[float] = itertools.chain(load, itertools.repeat(1.0))
        self.now = 0.0
        self.refused: list[int] = []

    def clock(self) -> float:
        return self.now

    def refuse(self, text: str) -> None:
        self.refused.append(len(text))
        self.now += self.cost(len(text)) * next(self.load)

    def measure(self, shape: str = "{}") -> float:
        return times_as_long(self.refuse, shape, clock=self.clock)


def in_proportion(length: int) -> float:
    return 1.0e-8 * length


def with_the_square(length: int) -> float:
    return 1.5e-9 * length**2


def test_the_limit_is_eight_times_away_from_both_answers() -> None:
    assert LONG / SHORT == 64.0
    assert LIMIT == 8.0 * 64.0 == 64.0**2 / 8.0


def test_a_time_in_proportion_is_measured_once_with_the_two_lengths_in_turn() -> None:
    machine = Machine(in_proportion)
    assert machine.measure() == pytest.approx(64.0)
    assert machine.refused == [SHORT, LONG] * 20


def test_a_run_in_each_place_of_the_shape_is_made_longer() -> None:
    machine = Machine(in_proportion)
    assert machine.measure("1 m{}x{}y") == pytest.approx((2 * LONG + 5) / (2 * SHORT + 5))
    assert set(machine.refused) == {2 * SHORT + 5, 2 * LONG + 5}


def test_a_time_with_the_square_is_measured_three_times_and_is_above_the_limit() -> None:
    machine = Machine(with_the_square)
    assert machine.measure() == pytest.approx(4096.0)
    assert machine.measure() > LIMIT
    # One refusal of the longer text is more than the patience of a measurement.
    assert with_the_square(LONG) > 0.25
    assert machine.refused[:21] == [SHORT, LONG] + [SHORT] * 19
    assert machine.refused == ([SHORT, LONG] + [SHORT] * 19) * 6


def test_the_fastest_refusal_of_each_length_counts() -> None:
    """A machine that is ten times slower in every round but the seventh."""
    load = [10.0] * 12 + [1.0, 1.0] + [10.0] * 26
    machine = Machine(in_proportion, load)
    assert machine.measure() == pytest.approx(64.0)
    assert len(machine.refused) == 40


def test_a_measurement_above_the_limit_is_made_again() -> None:
    """Twenty times slower for the longer text, for the whole of the first measurement."""
    load = [1.0, 20.0] * 20
    machine = Machine(in_proportion, load)
    assert machine.measure() == pytest.approx(64.0)
    assert len(machine.refused) == 80


def test_the_lowest_of_three_measurements_counts_when_none_is_below_the_limit() -> None:
    load = [1.0, 30.0] * 20 + [1.0, 10.0] * 20 + [1.0, 20.0] * 20
    machine = Machine(in_proportion, load)
    assert machine.measure() == pytest.approx(640.0)
    assert len(machine.refused) == 120


def test_a_slow_machine_keeps_both_lengths_in_turn_until_its_patience_ends() -> None:
    """In proportion and slow: a tenth of a second for the longer text."""
    machine = Machine(lambda length: 0.1 * length / LONG)
    assert machine.measure() == pytest.approx(64.0)
    assert machine.refused == [SHORT, LONG] * 3 + [SHORT] * 17
