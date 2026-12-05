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
"""

from __future__ import annotations

import sys
import warnings
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from rodlift.exceptions import Diagnostic

__all__ = ["collect", "distinct", "emit", "relay", "report"]

_PACKAGE = __name__.partition(".")[0]


_collector: ContextVar[list[Diagnostic] | None] = ContextVar("rodlift_reports", default=None)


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
    collected = _collector.get()
    if collected is None:
        emit(message, category)
    else:
        collected.append(Diagnostic(category, message))


@contextmanager
def collect() -> Iterator[list[Diagnostic]]:
    """Collect what the functions called inside the block report, in place of warnings.

    The list is filled as they report, in their order, and is complete when the block
    ends, also when it ends with an exception. Only what goes through :func:`report` is
    collected: a warning of NumPy, or a deprecation, is issued as usual.
    """
    reports: list[Diagnostic] = []
    token = _collector.set(reports)
    try:
        yield reports
    finally:
        _collector.reset(token)


def distinct(reports: Iterable[Diagnostic]) -> tuple[Diagnostic, ...]:
    """The reports without repetitions, each at the place where it came first."""
    return tuple(dict.fromkeys(reports))


def relay(reports: Iterable[Diagnostic]) -> None:
    """Pass reports on to a function that is collecting further up, if there is one.

    For what would be noise as warnings but is worth keeping for a caller that asked:
    without a collector the reports are dropped.
    """
    collected = _collector.get()
    if collected is not None:
        collected.extend(reports)
