"""Input checks shared by the public entry points (internal)."""

from __future__ import annotations

import math
import operator
import warnings
from collections.abc import Iterable
from typing import TypeVar

import numpy as np

from rodlift._typing import ArrayLike
from rodlift.exceptions import InvalidInputError, UnitsWarning

T = TypeVar("T")

_P_MIN = 5.0e3  # Pa absolute; lower values are almost certainly psi or bar
_P_MAX = 1.0e9  # Pa
_T_MIN = 200.0  # K; lower values are almost certainly °C or °F
_T_MAX = 700.0  # K


def _numbers_only(name: str, value: object) -> None:
    """Raise InvalidInputError for text: NumPy would read ``"32"`` as the number 32."""
    if isinstance(value, (str, bytes)) or np.asarray(value).dtype.kind in "USO":
        msg = f"{name} must be a number, got {value!r}"
        raise InvalidInputError(msg)


def require_number(name: str, value: object, *, positive: bool = False) -> None:
    """Raise InvalidInputError unless ``value`` is one finite real number.

    For the fields of the input classes and the scalar arguments of the functions that
    work on one well: a list, an array, a string or a boolean is refused here, with the
    name of the argument, where it would otherwise fail later with a ``TypeError`` or be
    stored as it came.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float, np.integer, np.floating)):
        msg = f"{name} must be one number, got {value!r}"
        raise InvalidInputError(msg)
    require_finite(name, float(value), positive=positive)


def as_sections(name: str, sections: object, kind: type[T]) -> tuple[T, ...]:
    """The sections of a rod string or of a pipe as a tuple, each one checked.

    A list or another sequence is taken, so that the object that holds them can be
    hashed and compared; anything that is not a section is refused, a single section
    given without its tuple too.
    """
    if isinstance(sections, kind):
        msg = f"{name} is a sequence of {kind.__name__}; put the single one in a tuple"
        raise InvalidInputError(msg)
    if isinstance(sections, (str, bytes)) or not isinstance(sections, Iterable):
        msg = f"{name} must be a sequence of {kind.__name__}, got {sections!r}"
        raise InvalidInputError(msg)
    result = tuple(sections)
    for item in result:
        if not isinstance(item, kind):
            msg = f"{name} must hold {kind.__name__} objects, got {item!r}"
            raise InvalidInputError(msg)
    return result


def require_finite(name: str, value: ArrayLike, *, positive: bool = False) -> None:
    """Raise InvalidInputError if ``value`` is NaN or infinite (or not > 0 when ``positive``).

    Arrays are checked element by element.
    """
    if not isinstance(value, float) and np.ndim(value) != 0:
        _numbers_only(name, value)
        v = np.asarray(value, dtype=float)
        if not np.all(np.isfinite(v)):
            msg = f"{name} must be finite"
            raise InvalidInputError(msg)
        if positive and not np.all(v > 0.0):
            msg = f"{name} must be positive, got {float(np.min(v))!r}"
            raise InvalidInputError(msg)
        return
    if not isinstance(value, float):
        _numbers_only(name, value)
    scalar = value if isinstance(value, float) else float(np.asarray(value, dtype=float))
    if not math.isfinite(scalar):
        msg = f"{name} must be finite, got {value!r}"
        raise InvalidInputError(msg)
    if positive and scalar <= 0.0:
        msg = f"{name} must be positive, got {value!r}"
        raise InvalidInputError(msg)


def require_count(name: str, value: object, *, minimum: int = 1, maximum: int | None = None) -> int:
    """``value`` as an ``int``; InvalidInputError unless it is an integer within the limits.

    A float is refused even when it is whole: 2.0 cycles would pass, 2.5 would not, and a
    count that came out of a division is better rounded where it is computed.
    """
    try:
        if isinstance(value, bool):
            raise TypeError
        count = operator.index(value)  # type: ignore[arg-type]
    except TypeError:
        msg = f"{name} must be an integer, got {value!r}"
        raise InvalidInputError(msg) from None
    if maximum is not None and not minimum <= count <= maximum:
        msg = f"{name} must be between {minimum} and {maximum}, got {count}"
        raise InvalidInputError(msg)
    if count < minimum:
        msg = f"{name} must be at least {minimum}, got {count}"
        raise InvalidInputError(msg)
    return int(count)


def require_fraction(name: str, value: ArrayLike) -> None:
    """Raise InvalidInputError unless every element of ``value`` is finite and within [0, 1]."""
    if isinstance(value, (float, int)):  # one number, as at each point of a traverse
        valid = 0.0 <= value <= 1.0  # False for NaN
    else:
        v = np.asarray(value, dtype=float)
        valid = bool(np.all(np.isfinite(v) & (v >= 0.0) & (v <= 1.0)))
    if not valid:
        msg = f"{name} must be within [0, 1]"
        raise InvalidInputError(msg)


def _first_outside(value: ArrayLike, low: float, high: float) -> float | None:
    """The first finite element of ``value`` outside ``[low, high]``, or None."""
    v = np.atleast_1d(np.asarray(value, dtype=float)).ravel()
    outside = np.flatnonzero(np.isfinite(v) & ((v < low) | (v > high)))
    return float(v[outside[0]]) if outside.size else None


def check_pressure(name: str, value: ArrayLike, *, stacklevel: int = 3) -> None:
    """Warn if an absolute pressure in Pa looks like psi or bar."""
    outside = _first_outside(value, _P_MIN, _P_MAX)
    if outside is not None:
        warnings.warn(
            f"{name} = {outside:.4g} Pa is outside {_P_MIN:g}-{_P_MAX:g} Pa; "
            "rodlift expects absolute pressure in pascal (did you pass psi or bar?)",
            UnitsWarning,
            stacklevel=stacklevel,
        )


def check_temperature(name: str, value: ArrayLike, *, stacklevel: int = 3) -> None:
    """Warn if a temperature in K looks like °C or °F."""
    outside = _first_outside(value, _T_MIN, _T_MAX)
    if outside is not None:
        warnings.warn(
            f"{name} = {outside:.4g} K is outside {_T_MIN:g}-{_T_MAX:g} K; "
            "rodlift expects temperature in kelvin (did you pass °C or °F?)",
            UnitsWarning,
            stacklevel=stacklevel,
        )
