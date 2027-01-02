"""Warnings and exceptions raised by rodlift."""

from __future__ import annotations

from typing import NamedTuple

__all__ = [
    "ConvergenceWarning",
    "CorrelationDomainError",
    "CorrelationRangeWarning",
    "Diagnostic",
    "InvalidInputError",
    "RodliftError",
    "RodliftWarning",
    "SimulationWarning",
    "StatusError",
    "UnitsWarning",
]


class RodliftWarning(UserWarning):
    """Base class for all warnings emitted by rodlift."""


class CorrelationRangeWarning(RodliftWarning):
    """An input lies outside the range for which a correlation was developed.

    The result is still computed (usually by extrapolation or by clamping the input,
    as documented on each function) but should be treated with caution.
    """


class ConvergenceWarning(RodliftWarning):
    """An iterative solver stopped before reaching its tolerance."""


class SimulationWarning(RodliftWarning):
    """A rod-pump simulation or diagnosis ran but its result needs attention.

    For example the plunger reaches the standing valve, the pump does not pump, the
    polished-rod load becomes negative, or the surface card given to
    :func:`~rodlift.rodpump.diagnose` is not one whole cycle, or not in the order of time.
    The message says which.
    """


class UnitsWarning(RodliftWarning):
    """An input looks as if it were given in other units than rodlift's SI units.

    For example a temperature below 200 K (°C or °F passed instead of kelvin), an
    absolute pressure below 5 kPa (psi or bar passed instead of pascal) or a surface card
    whose loads do not carry the rods (kN or lbf passed instead of newtons).
    """


class Diagnostic(NamedTuple):
    """Something a calculation reported about its result, kept instead of warned.

    A function that runs another many times, such as the search of an operating point,
    does not issue as warnings what all these runs reported. It keeps them in the
    ``diagnostics`` of its result, each distinct report once, in the order in which it
    was first made. For :func:`~rodlift.nodal.operating_point` that is the only place,
    also for what concerns the point that it returns;
    :func:`~rodlift.nodal.rod_pump_operating_point` issues that as warnings too.

    Attributes
    ----------
    category
        The class of the warning that the report would have been, for example
        :class:`CorrelationRangeWarning`.
    message
        Its text.
    """

    category: type[Warning]
    message: str


class RodliftError(ValueError):
    """Base class for errors raised by rodlift (a subclass of :class:`ValueError`)."""


class InvalidInputError(RodliftError):
    """An argument is invalid: NaN, out of its physical range, or inconsistent.

    A subclass of :class:`ValueError` (through :class:`RodliftError`), so code that
    catches ``ValueError`` keeps working.
    """

    _field: str | None = None
    # The field of an input class that was refused, when the check of one field refused
    # it: the reading of an object from plain data adds it to the place of its message.


class CorrelationDomainError(RodliftError):
    """A correlation cannot be evaluated at the given conditions.

    For example accelerated (near-sonic) flow for the Olujić method, or a flow outside
    the friction-factor chart of the Guzhov method where it cannot be extrapolated.
    """


class StatusError(RodliftError):
    """A result whose ``status`` is not ``"ok"`` was asked to raise for it.

    Raised by the ``raise_for_status()`` of a result, never by a calculation itself: a
    calculation that ran and did not succeed returns its result with a ``status``.

    Attributes
    ----------
    status
        The status of the result, for example ``"not_converged"``.
    """

    def __init__(self, message: str, *, status: str) -> None:
        super().__init__(message)
        self.status = status

    def __reduce__(self) -> tuple[object, ...]:
        return _rebuild_status_error, (str(self), self.status)


def _rebuild_status_error(message: str, status: str) -> StatusError:
    """Build a :class:`StatusError` again when it is unpickled."""
    return StatusError(message, status=status)
