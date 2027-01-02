"""How rodlift says something about a result: once, at the line of the caller.

A function of rodlift that has something to say about its result (an input outside the
range of a correlation, a traverse that stopped) calls :func:`report`. Nothing in the
package calls :func:`warnings.warn` for it, counts frames, or changes the warning filters:

- The warning is issued at the first line outside rodlift, found by walking the stack.
  No function counts the frames between itself and its caller, so a wrapper or a helper
  more changes nothing.
- A public function that runs other functions of rodlift many times (a traverse evaluates
  the fluid at hundreds of states, a search runs dozens of simulations) wraps them in
  :func:`collect`. What they report then goes to a list instead of becoming a warning,
  and the function decides what to pass on, once, with :func:`report` again. The list
  belongs to the context of the call (:mod:`contextvars`): two threads, or two tasks,
  do not see or lose each other's warnings, which a change of the process-wide filters
  of :mod:`warnings` could not promise.
- What is said of one state often has a number of that state (the abscissa at which a chart
  was read). :func:`report_reading` says it: where the reports of many states are passed on
  as one, they become one with the range of the numbers, and not one for each state.
- A call can be interrupted at any point, by ``KeyboardInterrupt`` or by another
  exception raised from a signal handler: also between two steps of a block of
  :func:`collect`, where no ``finally`` is armed yet or the one that there was has just
  ended. What such a block leaves behind is not trusted. A collector counts only while
  the function that entered its block is still running, and a block that ends puts back
  the collector that it found, whatever is there by then (issue #305).
- An error of the arithmetic, such as an overflow, is a warning of NumPy and no report. An
  answer that is read without the warnings of the process takes it in by
  :func:`arithmetic`.
"""

from __future__ import annotations

import functools
import sys
import warnings
from collections.abc import Callable, Iterable
from contextvars import ContextVar
from types import FrameType
from typing import Final, NamedTuple, ParamSpec, TypeVar, cast

import numpy as np

from rodlift.exceptions import Diagnostic

__all__ = [
    "Reading",
    "arithmetic",
    "collect",
    "distinct",
    "emit",
    "once",
    "plain",
    "relay",
    "repeat",
    "report",
    "report_reading",
]

_PACKAGE = __name__.partition(".")[0]

_P = ParamSpec("_P")
_T = TypeVar("_T")


class _Range(NamedTuple):
    """The lowest and the highest of the numbers that were read."""

    low: float
    high: float

    def __format__(self, spec: str) -> str:
        """The one number, or ``low to high`` where the two are not written the same."""
        low, high = format(self.low, spec), format(self.high, spec)
        return low if low == high else f"{low} to {high}"


class Reading(Diagnostic):
    """A report with numbers of the state, or of the states, that it was made at.

    ``template`` is its message with a field of :meth:`str.format` for each number, and
    ``values`` the range of each. It is a :class:`~rodlift.exceptions.Diagnostic` with the
    numbers written in, and only the functions of this module know more of it.
    """

    template: str
    values: tuple[_Range, ...]

    def __new__(cls, category: type[Warning], template: str, values: tuple[_Range, ...]) -> Reading:
        reading = super().__new__(cls, category, template.format(*values))
        reading.template, reading.values = template, values
        return reading

    @classmethod
    def over(cls, readings: list[Reading]) -> Reading:
        """One report for all of ``readings``, which have the same text around their numbers."""
        first = readings[0]
        ranges = tuple(
            _Range(min(each.low for each in several), max(each.high for each in several))
            for several in zip(*(each.values for each in readings), strict=True)
        )
        return cls(first.category, first.template, ranges)


class _Collector(NamedTuple):
    """What a block of :func:`collect` puts in the context variable while it runs."""

    owner: FrameType
    """The frame of the function whose ``with`` statement the block is."""
    reports: list[Diagnostic]
    outer: _Collector | None
    """The collector that was running when the block began."""


_collector: ContextVar[_Collector | None] = ContextVar("rodlift_reports", default=None)


def _running(held: _Collector | None) -> _Collector | None:
    """The innermost of ``held`` and the collectors around it whose function still runs.

    A function runs while its frame is on the stack of the caller. The collector of a
    block that was left without its last step belongs to a frame that is not: nobody
    reads its list any more, and what is reported must not go there.
    """
    if held is None:
        return None
    owner = held.owner
    frame: FrameType | None = sys._getframe(1)
    while frame is not None:
        if frame is owner:
            return held  # the usual case, a few frames up
        frame = frame.f_back
    return _nearest_running(held.outer)


def _nearest_running(held: _Collector | None) -> _Collector | None:
    """:func:`_running` for a chain of collectors whose innermost one was left behind."""
    stack = set()
    frame: FrameType | None = sys._getframe(1)
    while frame is not None:
        stack.add(frame)
        frame = frame.f_back
    while held is not None and held.owner not in stack:
        held = held.outer
    return held


def _collecting() -> list[Diagnostic] | None:
    """The list that collects what is reported now, or None for a warning.

    A collector that was left behind is taken out of the context variable here.
    """
    held = _collector.get()
    if held is None:
        return None
    running = _running(held)
    if running is not held:
        _collector.set(running)
    return None if running is None else running.reports


def inside(module: str) -> bool:
    """Whether a module is part of rodlift, or the machinery of one of its classes.

    Judged by the name of the module and not by its file: the ``__init__`` that
    ``dataclass`` writes for a class of rodlift has no file, and it is not the user's line.
    Nor is the line of ``enum`` that looks a value up for ``FlowRegime(3)``.
    """
    return module in (_PACKAGE, "enum") or module.startswith(_PACKAGE + ".")


def emit(message: str, category: type[Warning]) -> None:
    """Issue a warning at the first line outside rodlift, whatever is being collected.

    The place is given to :func:`warnings.warn_explicit` as it is, not as a number of
    frames to count: the count changes with every wrapper. The globals of the user's
    module are not passed on: Python 3.12 and 3.13 warn about those of a script, which
    has no import specification.
    """
    frame = sys._getframe(1)
    while frame.f_back is not None and inside(frame.f_globals.get("__name__", "")):
        frame = frame.f_back
    warnings.warn_explicit(
        message,
        category,
        filename=frame.f_code.co_filename,
        lineno=frame.f_lineno,
        module=frame.f_globals.get("__name__", "<unknown>"),
        registry=frame.f_globals.setdefault("__warningregistry__", {}),
    )


def report(message: str, category: type[Warning]) -> None:
    """Say ``message`` about the result being computed.

    It becomes a warning at the line of the caller of rodlift, unless a function further
    up is collecting (see :func:`collect`): then it is that function's to pass on.
    """
    _say(Diagnostic(category, message))


def report_reading(template: str, category: type[Warning], *numbers: float) -> None:
    """Say something with ``numbers`` of the state that is being computed.

    ``template`` has a field of :meth:`str.format` for each number, in their order, as in
    ``"the abscissa {:.4g} is below the chart"``. Where the reports of several states are
    passed on as one, each field has the range: *the abscissa 731 to 3990 is below the
    chart*. The text says on which side of a chart the number is, so that a range is not
    of the two sides.
    """
    _say(Reading(category, template, tuple(_Range(each, each) for each in numbers)))


def repeat(reports: Iterable[Diagnostic]) -> None:
    """Pass on what a block of :func:`collect` has: each thing once (:func:`distinct`)."""
    for each in distinct(reports):
        _say(each)


def _say(said: Diagnostic) -> None:
    """A warning at the line of the caller of rodlift, or one more report of a collector."""
    collected = _collecting()
    if collected is None:
        emit(said.message, said.category)
    else:
        collected.append(said)


class _Block:
    """The context manager of :func:`collect`.

    A class and not a generator behind :func:`contextlib.contextmanager`: a generator
    that an exception leaves suspended runs its ``finally`` when it is finalised, which
    can be after the blocks around it have ended, and what it then put back was the
    collector of one of them (issue #305). Here nothing runs later than ``__exit__``,
    and ``__exit__`` puts back a value and not a token: the block around this one does
    the same, and so repairs what this one could not do.
    """

    __slots__ = ("_outer",)

    _outer: _Collector | None

    def __enter__(self) -> list[Diagnostic]:
        reports: list[Diagnostic] = []
        self._outer = _running(_collector.get())
        _collector.set(_Collector(sys._getframe(1), reports, self._outer))
        return reports

    def __exit__(self, *exc: object) -> None:
        _collector.set(self._outer)


def collect() -> _Block:
    """Collect what the functions called inside the block report, in place of warnings.

    ``with collect() as said:`` gives the list, which is filled as they report, in their
    order, and is complete when the block ends, also when it ends with an exception.
    Only what goes through :func:`report` is collected: a warning of NumPy, or a
    deprecation, is issued as usual.

    It is the manager of a ``with`` statement in the function whose calls it collects,
    and of nothing else: the collector counts while that function runs. Entered by a
    helper that returns before the block does (``contextlib.ExitStack``, or a generator
    with a ``yield`` inside the block), it would collect nothing.
    """
    return _Block()


_ARITHMETIC: Final = (
    "{} encountered in the arithmetic of the calculation, so that a number of the result can "
    "be meaningless: check the values given and their units"
)


def arithmetic(met: list[Diagnostic]) -> np.errstate:
    """Add to ``met`` what goes wrong in the arithmetic of NumPy inside the block.

    For an answer whose reader does not see the warnings of the process: a division by
    zero, an overflow and an invalid value are then a report each, however often they
    come. Only what the thread of the block computes counts, which the filters of
    :mod:`warnings` could not promise, and a place of the library that expects one of them
    and tells NumPy so is left as it is.

    The warning is issued as well, at the line that computed, as NumPy does: the library
    is to refuse such a state or to answer it with a status, and a test fails on the
    warning.
    """

    def said(kind: str, _flag: int) -> None:
        each = Diagnostic(RuntimeWarning, _ARITHMETIC.format(kind))
        if each not in met:
            met.append(each)
        warnings.warn(each.message, each.category, stacklevel=2)

    return np.errstate(divide="call", over="call", invalid="call", call=said)


def distinct(reports: Iterable[Diagnostic]) -> tuple[Diagnostic, ...]:
    """The reports without repetitions, each at the place where it came first.

    Those of :func:`report_reading` that have the same text around their numbers are one
    report, with the range of the numbers.
    """
    kept: dict[Diagnostic | tuple[type[Warning], str], list[Diagnostic]] = {}
    for each in reports:
        same = (each.category, each.template) if isinstance(each, Reading) else each
        kept.setdefault(same, []).append(each)
    return tuple(
        Reading.over(cast("list[Reading]", said)) if isinstance(said[0], Reading) else said[0]
        for said in kept.values()
    )


def plain(reports: Iterable[Diagnostic]) -> tuple[Diagnostic, ...]:
    """The reports as the fields of a result have them: of the public class alone."""
    return tuple(Diagnostic(*each) for each in reports)


def once(function: Callable[_P, _T]) -> Callable[_P, _T]:
    """Decorator: what the function reports is passed on when it ends, each thing once.

    For a function that reads one chart at several states, such as a flow state and the
    two ends of its segment: every reading says the same thing. The reports keep their
    order, and they are passed on also when the function ends with an exception.

    A decorator and not a context manager: the reports are passed on from a frame of
    rodlift, and :func:`emit` finds the line of the caller behind it.
    """

    @functools.wraps(function)
    def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _T:
        said: list[Diagnostic] = []
        try:
            with collect() as said:
                return function(*args, **kwargs)
        finally:
            repeat(said)

    return wrapper


def relay(reports: Iterable[Diagnostic]) -> None:
    """Pass reports on to a function that is collecting further up, if there is one.

    For what would be noise as warnings but is worth keeping for a caller that asked:
    without a collector the reports are dropped.
    """
    collected = _collecting()
    if collected is not None:
        collected.extend(reports)
