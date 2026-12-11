"""The step control of the traverse, piece by piece (with stand-ins for the solver)."""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Any

import pytest

import rodlift.traverse.march as march
from rodlift.exceptions import ConvergenceWarning, CorrelationDomainError, RodliftWarning
from rodlift.pvt import BlackOil
from rodlift.traverse import Pipe, PipeSection, pressure_traverse

SECTION = PipeSection(length=100.0, inclination=math.pi / 2, diameter=0.06)


def solution(
    p_end: float,
    gradient: float = 1000.0,
    residual: float = 0.0,
    jump: float = 0.0,
    dp: float = -1.0,
) -> Any:
    """Stand-in for the solution of a segment."""
    parts = SimpleNamespace(friction=0.0, elevation=gradient, acceleration=0.0, total=gradient)
    return SimpleNamespace(p_end=p_end, dp=dp, residual=residual, gradient=parts, jump=jump)


class Marcher:
    """Stand-in for the object that solves segments: a pipe length and a point gradient."""

    pipe_length = 100.0

    def __init__(self, gradient: float | None = 1000.0) -> None:
        self.gradient = gradient
        self.work = march._Work()

    def at(self, p: float, t: float, sec: PipeSection) -> float:
        if self.gradient is None:
            msg = "no gradient here"
            raise CorrelationDomainError(msg)
        return self.gradient


def scripted(monkeypatch: pytest.MonkeyPatch, *outcomes: Any) -> list[float]:
    """Make the segment solver return ``outcomes`` in turn; the lengths asked for are recorded."""
    asked: list[float] = []
    left = list(outcomes)

    def try_segment(
        marcher: Any, p0: float, t0: float, t1: float, sec: Any, dl: float, dp: float
    ) -> Any:
        asked.append(dl)
        outcome = left.pop(0)
        if outcome is None:
            return None, "critical_flow", "choked"
        return outcome, None, ""

    monkeypatch.setattr(march, "_try_segment", try_segment)
    return asked


def solve_step(marcher: Any = None) -> Any:
    stand_in: Any = marcher or Marcher()
    return march._solve_step(stand_in, 2.0e6, (300.0, 301.0, 302.0), SECTION, 8.0, 1.0)


def test_step_is_solved_whole_and_as_two_halves(monkeypatch: pytest.MonkeyPatch) -> None:
    whole, first, second = solution(1.0), solution(2.0), solution(3.0)
    asked = scripted(monkeypatch, whole, first, second)
    solved, kept, stop, reason = solve_step()
    assert solved == (whole, first, second, 1000.0, False)
    assert (kept, stop, reason) == (None, None, "")
    assert asked == [8.0, 4.0, 4.0]


def test_step_that_cannot_be_solved_reports_why_and_what_holds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Whichever of the three solutions fails; only a solved first half is of use."""
    first = solution(2.0)
    scripted(monkeypatch, None)
    assert solve_step() == (None, None, "critical_flow", "choked")
    scripted(monkeypatch, solution(1.0), None)
    assert solve_step() == (None, None, "critical_flow", "choked")
    scripted(monkeypatch, solution(1.0), first, None)
    assert solve_step() == (None, first, "critical_flow", "choked")
    # The gradient at the end of the step, outside the correlation.
    scripted(monkeypatch, solution(1.0), first, solution(3.0))
    assert solve_step(Marcher(gradient=None)) == (
        None,
        first,
        "out_of_correlation_domain",
        "no gradient here",
    )


def test_error_estimate_of_a_step() -> None:
    """A third of the difference to the whole step, a jump of the gradient, what is unsolved."""
    whole, first, second = solution(1000.0), solution(1100.0), solution(1030.0, residual=2.0)
    smooth = march._step_error((1000.0, 1000.0), whole, first, second, 8.0, follows=False)
    assert smooth == pytest.approx(30.0 / 3.0 + 2.0)
    # A jump of 600 Pa/m between the first half and the second: its size, wherever it is.
    for gradients in (
        (1000.0, 1600.0, 1600.0, 1600.0),
        (1000.0, 1000.0, 1600.0, 1600.0),
        (1000.0, 1000.0, 1000.0, 1600.0),
    ):
        first, second = solution(1100.0, gradients[1]), solution(1030.0, gradients[2])
        ends = (gradients[0], gradients[3])
        error = march._step_error(ends, whole, first, second, 8.0, follows=False)
        assert error == pytest.approx(30.0 / 3.0 + 600.0 * 0.25 * 8.0)
    # A gradient that varies linearly along the step has no jump.
    first, second = solution(1100.0, 1050.0), solution(1030.0, 1150.0)
    linear = march._step_error((1000.0, 1200.0), whole, first, second, 8.0, follows=False)
    assert linear == pytest.approx(30.0 / 3.0)


def test_error_estimate_of_a_step_that_follows_a_jump() -> None:
    """A step that follows the jump to its end: a third of the difference alone.

    The gradients alternate between the two sides of the jump, and what the solvers left is
    the jump again; neither is an error of a pressure that the jump itself sets. A step
    that does not follow it to its end is estimated as any step, and the jump counts.
    """
    whole = solution(1000.0, jump=200.0)
    first = solution(1100.0, 1600.0, residual=90.0, jump=200.0)
    second = solution(1030.0, 1000.0, residual=110.0, jump=200.0)
    follows = march._step_error((1000.0, 1600.0), whole, first, second, 8.0, follows=True)
    assert follows == pytest.approx(30.0 / 3.0)
    leaves = march._step_error((1000.0, 1600.0), whole, first, second, 8.0, follows=False)
    assert leaves > 30.0 / 3.0 + 90.0 + 110.0


def test_step_follows_a_jump_that_all_three_hold_and_that_holds_at_its_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Whether the jump still holds the pressure at the end is asked of such a step alone."""
    held = (solution(1.0, jump=200.0), solution(2.0, jump=200.0), solution(3.0, jump=200.0))
    answers: list[Any] = []

    def still_at_jump(*args: Any) -> bool:
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return bool(answer)

    monkeypatch.setattr(march, "_still_at_jump", still_at_jump)
    outside = CorrelationDomainError("outside")
    for answer, follows in ((True, True), (False, False), (outside, False)):
        answers.append(answer)
        scripted(monkeypatch, *held)
        assert solve_step()[0][4] is follows
    # One of the three with a solution: the step crosses the jump, and is not asked.
    for i in range(3):
        crossing = list(held)
        crossing[i] = solution(float(i + 1))
        scripted(monkeypatch, *crossing)
        assert solve_step()[0][4] is False


class AtJump:
    """Stand-in for the object that solves segments, where the gradient jumps.

    At the end of the step the jump is ``at`` from the pressure at its start, in the
    direction of the march; the gradient is ``near`` on the side of the start and ``far``
    beyond. It records where it is asked, in the same terms.
    """

    tolerance = 1e-6

    def __init__(self, near: float, far: float, at: float, *, with_flow: bool = True) -> None:
        self.near, self.far, self.at, self.with_flow = near, far, at, with_flow
        self.asked: list[float] = []

    def gradient(self, p0: float, p1: float, t0: float, t1: float, sec: Any, dl: float) -> Any:
        change = 2.0e6 - p0 if self.with_flow else p0 - 2.0e6
        self.asked.append(change)
        return SimpleNamespace(total=self.near if change < self.at else self.far), None


def along(rate: float, curvature: float = 0.0) -> tuple[Any, Any, Any]:
    """A step of 8 m and its halves, each ending where the pressure at its middle is that of
    a jump, ``rate x + curvature x²`` from the pressure at the start at ``x`` m."""

    def jump(x: float) -> float:
        return rate * x + curvature * x * x

    first, whole = 2.0 * jump(2.0), 2.0 * jump(4.0)
    second = 2.0 * (jump(6.0) - first)
    return tuple(solution(0.0, jump=1.0, dp=dp) for dp in (whole, first, second))


@pytest.mark.parametrize("with_flow", [True, False])
def test_pressure_stays_at_a_jump_that_moves_between_the_gradients_on_its_sides(
    with_flow: bool,
) -> None:
    """The jump moves at 1,200 Pa/m: 9,600 Pa from the start at the end of the step.

    The gradient on the side of the start takes the pressure faster than the jump moves,
    and that on the other side slower; where one of the two does not, the pressure
    leaves the jump.
    """

    def stays(near: float, far: float) -> bool:
        marcher: Any = AtJump(near, far, 9600.0, with_flow=with_flow)
        answer = march._still_at_jump(marcher, 2.0e6, 300.0, SECTION, 8.0, along(1200.0))
        assert marcher.asked[0] < 9600.0 < marcher.asked[1]  # on its two sides
        return answer

    assert stays(1600.0, 1000.0)
    assert not stays(1600.0, 1300.0)  # beyond the jump the pressure moves faster than it
    assert not stays(1100.0, 1000.0)  # the jump moves faster than the pressure behind it


def test_pressure_leaves_a_jump_by_the_rate_at_the_end_of_the_step() -> None:
    """A jump 1,200 x + 50 x² Pa from the start at x m: at 2,000 Pa/m at the end of 8 m.

    Its mean rate along the step, 1,600 Pa/m, lies between gradients of 1,900 and
    1,000 Pa/m on its two sides, but its rate at the end does not: the pressure has left
    the jump before the end of the step (issue 326).
    """
    leaves: Any = AtJump(1900.0, 1000.0, 12800.0)
    assert not march._still_at_jump(leaves, 2.0e6, 300.0, SECTION, 8.0, along(1200.0, 50.0))
    stays: Any = AtJump(2400.0, 1000.0, 12800.0)
    assert march._still_at_jump(stays, 2.0e6, 300.0, SECTION, 8.0, along(1200.0, 50.0))


def adaptive(marcher: Any = None, tolerance: float = 1e-4, length: float = 100.0) -> Any:
    """March one section of ``length`` m of a pipe of 100 m."""
    stand_in: Any = marcher or Marcher()
    profile: Any = lambda s: 300.0  # noqa: E731
    sections = [(0.0, 0.0, length, length, SECTION)]
    return march._march_adaptive(stand_in, sections, (0.0, 0.0, 2.0e6, 300.0), profile, tolerance)


def test_march_halves_a_step_that_fails_and_stops_at_the_smallest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """It ends where the pipe does not allow the flow, with the half step that still holds."""
    monkeypatch.setattr(march, "_SMALLEST_STEP", 1.0 / 64.0)
    steps: list[float] = []
    first = solution(1.9e6, residual=3.0)

    def solve(marcher: Any, p0: float, temperatures: Any, sec: Any, step: float, dp: float) -> Any:
        steps.append(step)
        return None, first, "critical_flow", "choked"

    monkeypatch.setattr(march, "_solve_step", solve)
    with pytest.warns(RodliftWarning, match="traverse stopped 0.78125 m from its start: choked"):
        result = adaptive()
    assert steps == [6.25, 3.125, 1.5625]  # down to a 64th of the pipe
    assert result.status == "critical_flow"
    assert result.nodes["distance"] == [0.0, 0.78125]
    assert result.nodes["pressure"] == [2.0e6, 1.9e6]
    assert result.solutions == [first]
    assert result.error == 3.0


def test_march_stops_at_once_where_the_gradient_cannot_be_evaluated() -> None:
    with pytest.warns(RodliftWarning, match="stopped 0 m from its start: no gradient here"):
        result = adaptive(Marcher(gradient=None))
    assert result.status == "out_of_correlation_domain"
    assert result.nodes["distance"] == [0.0]


def test_march_reports_a_step_that_stays_above_the_tolerance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """At the smallest step size the step is taken, and the result says so."""
    monkeypatch.setattr(march, "_SMALLEST_STEP", 0.25)
    monkeypatch.setattr(march, "_FIRST_STEP", 0.25)

    def solve(marcher: Any, p0: float, temperatures: Any, sec: Any, step: float, dp: float) -> Any:
        # The whole step and its halves disagree by 3 kPa, whatever the step.
        return (solution(p0 + 3.0e3), solution(p0), solution(p0), 1000.0, False), None, None, ""

    monkeypatch.setattr(march, "_solve_step", solve)
    with pytest.warns(ConvergenceWarning, match="keeps an error estimate of 1e\\+03 Pa") as caught:
        result = adaptive()
    assert len(caught) == 4
    assert result.status == "not_converged"
    assert result.nodes["distance"] == [0.0, 12.5, 25.0, 37.5, 50.0, 62.5, 75.0, 87.5, 100.0]
    assert result.error == pytest.approx(4.0e3)


def test_march_ends_in_a_sliver_where_the_flow_cannot_go_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Less than two smallest steps are left: one step, tried once. It used to go on for ever.

    The step was made all that is left, halved to the smallest step when it could not
    be solved, and made all that is left again.
    """
    monkeypatch.setattr(march, "_SMALLEST_STEP", 0.25)  # 25 m of the pipe of 100 m
    steps: list[float] = []

    def solve(marcher: Any, p0: float, temperatures: Any, sec: Any, step: float, dp: float) -> Any:
        steps.append(step)
        assert len(steps) < 10, "the march does not end"
        return None, None, "below_atmospheric", "no pressure left"

    monkeypatch.setattr(march, "_solve_step", solve)
    with pytest.warns(RodliftWarning, match="stopped 0 m from its start: no pressure left"):
        result = adaptive(length=37.5)
    assert steps == [37.5]
    assert result.status == "below_atmospheric"
    assert result.nodes["distance"] == [0.0]


def test_march_takes_a_sliver_whose_error_stays_above_the_tolerance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The same end of a section, with a step that can be solved but not within the tolerance."""
    monkeypatch.setattr(march, "_SMALLEST_STEP", 0.25)
    steps: list[float] = []

    def solve(marcher: Any, p0: float, temperatures: Any, sec: Any, step: float, dp: float) -> Any:
        steps.append(step)
        assert len(steps) < 10, "the march does not end"
        return (solution(p0 + 3.0e3), solution(p0), solution(p0), 1000.0, False), None, None, ""

    monkeypatch.setattr(march, "_solve_step", solve)
    with pytest.warns(ConvergenceWarning, match="a step of 37.5 m") as caught:
        result = adaptive(length=37.5)
    assert len(caught) == 1
    assert steps == [37.5]
    assert result.status == "not_converged"
    assert result.nodes["distance"] == [0.0, 18.75, 37.5]


def test_march_still_halves_a_step_with_two_smallest_steps_left(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two smallest steps or more can be halved: nothing changes there."""
    monkeypatch.setattr(march, "_SMALLEST_STEP", 0.25)
    monkeypatch.setattr(march, "_FIRST_STEP", 1.0)  # the whole section at first
    steps: list[float] = []

    def solve(marcher: Any, p0: float, temperatures: Any, sec: Any, step: float, dp: float) -> Any:
        steps.append(step)
        return None, None, "critical_flow", "choked"

    monkeypatch.setattr(march, "_solve_step", solve)
    with pytest.warns(RodliftWarning, match="choked"):
        result = adaptive(length=60.0)
    assert steps == [60.0, 30.0, 25.0]
    assert result.status == "critical_flow"


# The top of these wells, at 294 K, is just below the temperatures of the viscosity data.
@pytest.mark.filterwarnings("ignore:Beggs-Robinson:rodlift.exceptions.CorrelationRangeWarning")
@pytest.mark.parametrize(("rate", "gor"), [(12.8, 874.0), (12.5, 860.0)])
def test_traverse_sees_where_the_pressure_leaves_a_jump(rate: float, gor: float) -> None:
    """Gassy oil up 300 m of 2 3/8 in. tubing (issue 326).

    The pressure stays at the change from segregated to intermittent flow of Beggs & Brill
    for some 150 m and leaves it inside a step. The traverse did not see it, and ended
    6.9 and 2.9 kPa from one with error_tolerance=1e-8, 24 and 7.4 times its estimate.
    """
    pipe = Pipe.vertical_well(300.0, 0.0506)
    oil = BlackOil(api=18.0, gas_sg=0.71, gor=gor)
    kw: dict[str, Any] = {
        "liquid_rate": rate / 86400.0, "pressure": 1.4e6, "inlet_temperature": 398.0,
        "outlet_temperature": 294.0,
    }  # fmt: skip
    loose = pressure_traverse(pipe, oil, **kw)
    tight = pressure_traverse(pipe, oil, error_tolerance=1e-8, **kw)
    assert loose.status == tight.status == "ok"
    assert abs(loose.end_pressure - tight.end_pressure) <= loose.pressure_error


# In the pipe of 2 mm the flow is beyond the charts of the method, which it reports.
@pytest.mark.filterwarnings("ignore:Hagedorn & Brown:rodlift.exceptions.CorrelationRangeWarning")
def test_traverse_returns_when_the_flow_ends_in_a_very_short_last_section(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A last section of 1.5 × 10⁻⁸ of the pipe that the flow cannot cross (issue 215)."""
    pipe = Pipe(
        (
            PipeSection(length=1000.0, inclination=math.pi / 2, diameter=0.062),
            PipeSection(length=1.5e-5, inclination=math.pi / 2, diameter=0.002),
        )
    )
    solve_step = march._solve_step
    calls = 0

    def counted(*args: Any) -> Any:
        nonlocal calls
        calls += 1
        assert calls < 2000, "the march does not end"
        return solve_step(*args)

    monkeypatch.setattr(march, "_solve_step", counted)
    with pytest.warns(RodliftWarning, match="traverse stopped 1000 m from its start"):
        result = pressure_traverse(
            pipe,
            BlackOil(api=35.0, gas_sg=0.75, gor=300.0, water_cut=0.0),
            liquid_rate=300.0 / 86400.0,
            pressure=8.0e6,
            start="inlet",
            method="hagedorn_brown",
            inlet_temperature=330.0,
            outlet_temperature=300.0,
        )
    assert result.status == "below_atmospheric"
    assert float(result.distance[-1]) == 1000.0
    assert calls < 50
