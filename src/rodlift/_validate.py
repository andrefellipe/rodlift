"""Input checks shared by the public entry points (internal)."""

from __future__ import annotations

import math
import warnings

import numpy as np

from rodlift._typing import ArrayLike
from rodlift.exceptions import InvalidInputError, UnitsWarning

_P_MIN = 5.0e3  # Pa absolute; lower values are almost certainly psi or bar
_P_MAX = 1.0e9  # Pa
_T_MIN = 200.0  # K; lower values are almost certainly °C or °F
_T_MAX = 700.0  # K


def require_finite(name: str, value: ArrayLike, *, positive: bool = False) -> None:
    """Raise InvalidInputError if ``value`` is NaN or infinite (or not > 0 when ``positive``).

    Arrays are checked element by element.
    """
    if not isinstance(value, float) and np.ndim(value) != 0:
        v = np.asarray(value, dtype=float)
        if not np.all(np.isfinite(v)):
            msg = f"{name} must be finite"
            raise InvalidInputError(msg)
        if positive and not np.all(v > 0.0):
            msg = f"{name} must be positive, got {float(np.min(v))!r}"
            raise InvalidInputError(msg)
        return
    scalar = value if isinstance(value, float) else float(np.asarray(value, dtype=float))
    if not math.isfinite(scalar):
        msg = f"{name} must be finite, got {value!r}"
        raise InvalidInputError(msg)
    if positive and scalar <= 0.0:
        msg = f"{name} must be positive, got {value!r}"
        raise InvalidInputError(msg)


def require_fraction(name: str, value: ArrayLike) -> None:
    """Raise InvalidInputError unless every element of ``value`` is finite and within [0, 1]."""
    v = np.asarray(value, dtype=float)
    if not np.all(np.isfinite(v) & (v >= 0.0) & (v <= 1.0)):
        msg = f"{name} must be within [0, 1]"
        raise InvalidInputError(msg)


def check_pressure(name: str, value: ArrayLike, *, stacklevel: int = 3) -> None:
    """Warn if an absolute pressure in Pa looks like psi or bar."""
    v = np.asarray(value, dtype=float)
    if np.any(np.isfinite(v) & ((v < _P_MIN) | (v > _P_MAX))):
        warnings.warn(
            f"{name} = {float(np.nanmin(v)):.4g} Pa is outside {_P_MIN:g}-{_P_MAX:g} Pa; "
            "rodlift expects absolute pressure in pascal (did you pass psi or bar?)",
            UnitsWarning,
            stacklevel=stacklevel,
        )


def check_temperature(name: str, value: ArrayLike, *, stacklevel: int = 3) -> None:
    """Warn if a temperature in K looks like °C or °F."""
    v = np.asarray(value, dtype=float)
    if np.any(np.isfinite(v) & ((v < _T_MIN) | (v > _T_MAX))):
        warnings.warn(
            f"{name} = {float(np.nanmin(v)):.4g} K is outside {_T_MIN:g}-{_T_MAX:g} K; "
            "rodlift expects temperature in kelvin (did you pass °C or °F?)",
            UnitsWarning,
            stacklevel=stacklevel,
        )
