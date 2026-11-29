"""Warnings and exceptions raised by rodlift."""

from __future__ import annotations

__all__ = ["ConvergenceWarning", "CorrelationRangeWarning", "RodliftWarning"]


class RodliftWarning(UserWarning):
    """Base class for all warnings emitted by rodlift."""


class CorrelationRangeWarning(RodliftWarning):
    """An input lies outside the range for which a correlation was developed.

    The result is still computed (usually by extrapolation or by clamping the input,
    as documented on each function) but should be treated with caution.
    """


class ConvergenceWarning(RodliftWarning):
    """An iterative solver stopped before reaching its tolerance."""
