"""Warnings and exceptions raised by rodlift."""

from __future__ import annotations

__all__ = [
    "ConvergenceWarning",
    "CorrelationDomainError",
    "CorrelationRangeWarning",
    "InvalidInputError",
    "RodliftError",
    "RodliftWarning",
    "SimulationWarning",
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
    """A rod-pump simulation ran but its result needs attention.

    For example the plunger hit the standing valve, the polished-rod load became
    negative, or the time step was too large for the rod grid. The message says which.
    """


class UnitsWarning(RodliftWarning):
    """An input looks as if it were given in other units than rodlift's SI units.

    For example a temperature below 200 K (°C or °F passed instead of kelvin) or an
    absolute pressure below 5 kPa (psi or bar passed instead of pascal).
    """


class RodliftError(ValueError):
    """Base class for errors raised by rodlift (a subclass of :class:`ValueError`)."""


class InvalidInputError(RodliftError):
    """An argument is invalid: NaN, out of its physical range, or inconsistent.

    A subclass of :class:`ValueError` (through :class:`RodliftError`), so code that
    catches ``ValueError`` keeps working.
    """


class CorrelationDomainError(RodliftError):
    """A correlation cannot be evaluated at the given conditions.

    For example accelerated (near-sonic) flow for the Olujić method, or a flow outside
    the friction-factor chart of the Guzhov method where it cannot be extrapolated.
    """
