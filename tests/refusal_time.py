"""How the time to refuse a text grows with a run of white space in it.

A regular expression that divides a run of white space between two of its parts, in every
way, refuses the text in a time that grows with the square of the run (#432, #461).
Nothing counts the work of a regular expression, so the tests of this are the ones of the
suite that read a clock and can fail by it (*Tests* in CONTRIBUTING.md). What else the
machine is doing must not decide them:

- The two lengths are measured in turn, round after round, and the fastest refusal of each
  one counts: both are then measured under the same load.
- The longer run has 64 times the spaces of the shorter one. In proportion its refusal
  takes 64 times as long, and with the square 4,096 times: the limit, 512, is eight times
  away from both.
- A measurement above the limit is made again, and the lowest of three counts.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable

#: The spaces of the two runs.
SHORT, LONG = 250, 16_000
#: How many times as long the longer run may take.
LIMIT = 512.0


def times_as_long(
    refuse: Callable[[str], object],
    shape: str,
    *,
    rounds: int = 20,
    attempts: int = 3,
    patience: float = 0.25,
    clock: Callable[[], float] = time.perf_counter,
) -> float:
    """How many times as long ``refuse`` takes with the longer run of spaces.

    ``shape`` has ``{}`` in each place of a run, and ``refuse`` returns when it has seen the
    text refused. The result is the lowest of up to ``attempts`` measurements, and a
    measurement below ``LIMIT`` is the last one. Once a measurement has taken ``patience``
    seconds it goes on with the shorter text alone: with the square, one refusal of the
    longer text takes about a second.
    """
    shorter, longer = shape.replace("{}", " " * SHORT), shape.replace("{}", " " * LONG)
    lowest = math.inf
    for _ in range(attempts):
        fastest_shorter = fastest_longer = math.inf
        begun = clock()
        patient = True
        for _ in range(rounds):
            start = clock()
            refuse(shorter)
            fastest_shorter = min(fastest_shorter, clock() - start)
            if patient:
                start = clock()
                refuse(longer)
                fastest_longer = min(fastest_longer, clock() - start)
                patient = clock() - begun <= patience
        lowest = min(lowest, fastest_longer / fastest_shorter)
        if lowest < LIMIT:
            break
    return lowest
