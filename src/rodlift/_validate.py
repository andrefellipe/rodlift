"""Input checks shared by the public entry points (internal)."""

from __future__ import annotations

import math
import operator
import sys
from collections.abc import Callable, Iterable, Mapping
from functools import partial
from types import MappingProxyType
from typing import Final, NamedTuple, TypeVar

import numpy as np

from rodlift._echo import short
from rodlift._report import report
from rodlift._typing import ArrayLike, as_array, is_one_number
from rodlift.exceptions import InvalidInputError, UnitsWarning

T = TypeVar("T")

_P_MIN = 5.0e3  # Pa absolute; lower values are almost certainly psi or bar
_P_MAX = 1.0e9  # Pa
_T_MIN = 200.0  # K; lower values are almost certainly °C or °F
_T_MAX = 700.0  # K
_SMALLEST_POSITIVE = math.ulp(0.0)
_LARGEST_FLOAT = sys.float_info.max
SMALLEST_SCALE: Final = 1e-30
LARGEST_SCALE: Final = 1e30
"""What a number of a pipe or of a rod pump may be, in SI units.

Their areas, weights and stiffnesses are products of a few of these numbers and of their
squares. Within these bounds each such product is a number that a float holds; beyond them
Python raises an ``OverflowError`` or divides by an area of zero (issue #429). No length,
density, modulus or pressure of a well is within twenty orders of magnitude of either."""
_LARGEST_COUNT: Final = 2**63 - 1
ANGLE_SLACK: Final = 1e-6
"""How far an inclination, rad, may pass ±π/2 and still be vertical.

π/2 rounded through single precision is 4.4e-8 too large. ``FlowState``, ``PipeSection``
and the ranges of inclination of the correlations share this one value, so that an angle
that one of them takes is not refused or reported by another.
"""


def require_inclination(name: str, value: float) -> None:
    """Refuse an inclination, rad, beyond ±π/2 by more than :data:`ANGLE_SLACK`."""
    if not abs(value) <= math.pi / 2 + ANGLE_SLACK:  # NaN is refused too
        msg = f"{name} must be within [-pi/2, pi/2] rad, got {value!r}"
        raise InvalidInputError(msg)


def require_number(
    name: str, value: object, *, positive: bool = False, finite: bool = True
) -> float:
    """``value`` as a ``float``; InvalidInputError unless it is one finite real number.

    For the fields of the input classes and the scalar arguments of the functions that
    work on one well. One number is an integer or a float of Python or of NumPy, or an
    array of no dimension that holds one; it is returned as a Python ``float``, which the
    caller computes with, so that a ``np.float32`` does not take the arithmetic down to
    single precision and an array does not change the shape of the result. A list, an
    array with a dimension (even of one element), a string, ``None``, a boolean, a
    complex number or a masked array is refused here, with the name of the argument,
    where it would otherwise fail later with a ``TypeError`` or give a result of another
    shape. With ``finite=False`` only that is checked, and NaN and infinity pass, for an
    argument whose values the function checks itself.
    """
    number = value if type(value) is float else _one_number(name, value)
    if finite or positive:
        require_finite(name, number, positive=positive)
    return number


def _one_number(name: str, value: object) -> float:
    """``value`` as a ``float`` if it is one real number, else InvalidInputError."""
    item = value
    if (
        isinstance(value, np.ndarray)
        and not isinstance(value, np.ma.MaskedArray)
        and value.ndim == 0
    ):
        item = value[()]
    if isinstance(item, (bool, np.bool_)) or not isinstance(
        item, (int, float, np.integer, np.floating)
    ):
        msg = f"{name} must be one number, got {short(value)}"
        raise InvalidInputError(msg)
    try:
        return float(item)
    except OverflowError:  # an integer of Python beyond the largest float
        msg = f"{name} must be one number that a float can hold, got {short(value)}"
        raise InvalidInputError(msg) from None


def require_numbers(names: tuple[str, ...], *values: object) -> tuple[float, ...]:
    """:func:`require_number` with ``finite=False`` for each of ``values``, by its name.

    A ``float`` passes at once, so that a function called at every state of a traverse
    pays little for the check.
    """
    return tuple(
        value if type(value) is float else _one_number(name, value)
        for name, value in zip(names, values, strict=True)
    )


def number_field(
    instance: object,
    attribute: str,
    name: str | None = None,
    *,
    positive: bool = False,
    finite: bool = True,
    scaled: bool = False,
) -> float:
    """:func:`require_number` for a field of a frozen input class, which then holds the float.

    ``name`` is the name in the message, the attribute's by default. With ``scaled=True``
    the number is one that :func:`require_scale` takes too. The error of a field that is
    refused knows the field, for the reading of an object from plain data.
    """
    value = getattr(instance, attribute)
    try:
        number = require_number(name or attribute, value, positive=positive, finite=finite)
        if scaled:
            require_scale(name or attribute, number)
    except InvalidInputError as error:
        error._field = attribute
        raise
    if type(value) is not float:
        object.__setattr__(instance, attribute, number)
    return number


def require_scale(name: str, value: float, *, zero: bool = False) -> None:
    """Refuse a number too small or too large for the arithmetic of a pipe or a rod pump.

    The bounds are :data:`SMALLEST_SCALE` and :data:`LARGEST_SCALE`. With ``zero=True``
    zero is a value too, and so is every number down to it: what a fit leaves of a
    coefficient that is zero. The value was seen to be a number, and not a negative one.
    """
    low = 0.0 if zero else SMALLEST_SCALE
    if low <= value <= LARGEST_SCALE:
        return
    msg = (
        f"{name} = {value!r} is beyond the numbers that the calculation holds, from {low:g} "
        f"to {LARGEST_SCALE:g}: check its value and its unit"
    )
    raise InvalidInputError(msg)


def require_instance(name: str, value: object, kind: type) -> None:
    """Raise InvalidInputError unless ``value`` is a ``kind``, naming the argument.

    For a field that holds an object of rodlift, which would otherwise fail later, where
    it is used, with an error that does not name it.
    """
    if not isinstance(value, kind):
        msg = f"{name} must be a {kind.__name__}, got {short(value)}"
        raise InvalidInputError(msg)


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
        msg = f"{name} must be a sequence of {kind.__name__}, got {short(sections)}"
        raise InvalidInputError(msg)
    result = tuple(sections)
    for item in result:
        if not isinstance(item, kind):
            msg = f"{name} must hold {kind.__name__} objects, got {short(item)}"
            raise InvalidInputError(msg)
    return result


def require_finite(name: str, value: ArrayLike, *, positive: bool = False) -> None:
    """Raise InvalidInputError if ``value`` is NaN or infinite (or not > 0 when ``positive``).

    Arrays are checked element by element, and anything but numbers is refused as
    :func:`~rodlift._typing.as_array` refuses it.
    """
    if isinstance(value, float):
        scalar = value
    else:
        v = as_array(value, name)
        if v.ndim != 0:
            if not np.all(np.isfinite(v)):
                msg = f"{name} must be finite"
                raise InvalidInputError(msg)
            if positive and not np.all(v > 0.0):
                msg = f"{name} must be positive, got {float(np.min(v))!r}"
                raise InvalidInputError(msg)
            return
        scalar = float(v)
    if not math.isfinite(scalar):
        msg = f"{name} must be finite, got {value!r}"
        raise InvalidInputError(msg)
    if positive and scalar <= 0.0:
        msg = f"{name} must be positive, got {value!r}"
        raise InvalidInputError(msg)


def require_integer(name: str, value: object) -> int:
    """``value`` as an ``int``; InvalidInputError unless it is an integer.

    A float is refused even when it is whole: 2.0 cycles would pass, 2.5 would not, and a
    count that came out of a division is better rounded where it is computed. A boolean
    is refused too.
    """
    try:
        if isinstance(value, (bool, np.bool_, np.ma.MaskedArray)):
            raise TypeError
        return int(operator.index(value))  # type: ignore[arg-type]
    except TypeError:
        msg = f"{name} must be an integer, got {short(value)}"
        raise InvalidInputError(msg) from None


def require_count(name: str, value: object, *, minimum: int = 1, maximum: int | None = None) -> int:
    """``value`` as an ``int``; InvalidInputError unless it is an integer within the limits.

    What is an integer is :func:`require_integer`'s. Without a ``maximum``, a count is one
    that 64 bits hold, as in data: nothing counts so far, and a larger one can be more than
    a float holds, where a length is divided by it.
    """
    count = require_integer(name, value)
    if maximum is None and count > _LARGEST_COUNT:
        msg = f"{name} must be an integer that 64 bits hold, got {short(count)}"
        raise InvalidInputError(msg)
    if maximum is not None and not minimum <= count <= maximum:
        msg = f"{name} must be between {minimum} and {maximum}, got {short(count)}"
        raise InvalidInputError(msg)
    if count < minimum:
        msg = f"{name} must be at least {minimum}, got {short(count)}"
        raise InvalidInputError(msg)
    return count


def require_fraction(name: str, value: ArrayLike) -> None:
    """Raise InvalidInputError unless every element of ``value`` is finite and within [0, 1].

    What is not a number is refused first, as :func:`~rodlift._typing.as_array` refuses it.
    """
    if is_one_number(value):  # one number, as at each point of a traverse
        valid = 0.0 <= value <= 1.0  # False for NaN
    else:
        v = as_array(value, name)
        valid = bool(np.all(np.isfinite(v) & (v >= 0.0) & (v <= 1.0)))
    if not valid:
        msg = f"{name} must be within [0, 1]"
        raise InvalidInputError(msg)


def _first_outside(name: str, value: ArrayLike, low: float, high: float) -> float | None:
    """The first finite element of ``value`` outside ``[low, high]``, or None."""
    if _within(name, value, low, high):
        return None
    v = np.atleast_1d(as_array(value, name)).ravel()
    outside = np.flatnonzero(np.isfinite(v) & ((v < low) | (v > high)))
    return float(v[outside[0]]) if outside.size else None


def check_pressure(
    name: str,
    value: ArrayLike,
) -> None:
    """Warn if an absolute pressure in Pa looks like psi or bar."""
    outside = _first_outside(name, value, _P_MIN, _P_MAX)
    if outside is not None:
        report(
            f"{name} = {outside:.4g} Pa is outside {_P_MIN:g}-{_P_MAX:g} Pa; "
            "rodlift expects absolute pressure in pascal (did you pass psi or bar?)",
            UnitsWarning,
        )


def check_temperature(
    name: str,
    value: ArrayLike,
) -> None:
    """Warn if a temperature in K looks like °C or °F."""
    outside = _first_outside(name, value, _T_MIN, _T_MAX)
    if outside is not None:
        report(
            f"{name} = {outside:.4g} K is outside {_T_MIN:g}-{_T_MAX:g} K; "
            "rodlift expects temperature in kelvin (did you pass °C or °F?)",
            UnitsWarning,
        )


def _within(name: str, value: ArrayLike, low: float, high: float) -> bool:
    """Whether every element of ``value`` is in ``[low, high]``: NaN is not."""
    if type(value) is float:
        return low <= value <= high
    v = as_array(value, name)
    return v.size == 0 or bool(low <= np.min(v) and np.max(v) <= high)


def require_positive(name: str, value: ArrayLike, unit: str = "", *, zero: bool = False) -> None:
    """Refuse a value that is not positive and finite; with ``zero``, zero is taken too.

    NaN, a value that is not known, passes. The message names the first value refused, and
    the ``unit`` that the argument has.
    """
    if _within(name, value, _SMALLEST_POSITIVE, _LARGEST_FLOAT):
        return
    values = np.atleast_1d(as_array(value, name))
    refused = (values < 0.0 if zero else values <= 0.0) | (values == math.inf)
    if not np.any(refused):
        return
    first = float(values[refused][0])
    rule = "finite" if first > 0.0 else f"{'non-negative' if zero else 'positive'}{unit}"
    msg = f"{name} must be {rule}, got {first!r}"
    raise InvalidInputError(msg)


def require_brine(name: str, value: ArrayLike) -> None:
    """Refuse a water specific gravity below 1, or infinite; NaN, a missing value, passes."""
    values = np.atleast_1d(as_array(value, name))
    below = values < 1.0
    if np.any(below):
        msg = (
            f"{name} must be 1 or more, got {float(values[below][0])!r}: it is the "
            "specific gravity of the water relative to pure water at 60 °F, and its "
            "dissolved solids are found from how much heavier than pure water it is. For "
            "a liquid lighter than water, give an oil of that gravity (api)"
        )
        raise InvalidInputError(msg)
    require_positive(name, value)


class Argument(NamedTuple):
    """What one argument of the functions of one correlation may be."""

    refuse: Callable[[str, ArrayLike], None]
    """Raises InvalidInputError for a value that is not possible, naming the argument."""
    look: Callable[[str, ArrayLike], None] | None = None
    """Reports a value that looks like one in other units."""


_PRESSURE: Final = Argument(partial(require_positive, unit=" (Pa, absolute)"), check_pressure)
_TEMPERATURE: Final = Argument(partial(require_positive, unit=" (K)"), check_temperature)
_VISCOSITY: Final = Argument(partial(require_positive, unit=" (Pa·s)"))
_MOLE_FRACTION: Final = Argument(partial(require_positive, zero=True))
ARGUMENTS: Final[Mapping[str, Argument]] = MappingProxyType(
    {
        "pressure": _PRESSURE,
        "bubble_point": _PRESSURE,
        "temperature": _TEMPERATURE,
        "pour_point": _TEMPERATURE,
        "api": Argument(require_positive),
        "gas_sg": Argument(require_positive),
        "rs": Argument(partial(require_positive, unit=" (m³/m³)", zero=True)),
        "z": Argument(require_positive),
        "dead_viscosity": _VISCOSITY,
        "saturated_viscosity": _VISCOSITY,
        "oil_viscosity": _VISCOSITY,
        "water_viscosity": _VISCOSITY,
        "water_fraction": Argument(require_fraction),
        "water_sg": Argument(require_brine),
        "y_n2": _MOLE_FRACTION,
        "y_co2": _MOLE_FRACTION,
        "y_h2s": _MOLE_FRACTION,
    }
)
"""The arguments of the functions of one correlation in :mod:`rodlift.pvt`, by their name.

An argument has one declaration, whatever functions take it, and :func:`require_arguments`
is the one check that reads it. ``tests/pvt/test_state_checks.py`` goes through the public
functions and finds an argument that is not declared, or that a function does not check.
"""


def require_arguments(**given: ArrayLike) -> None:
    """Check the arguments of a function of one correlation, by their :data:`ARGUMENTS`.

    At the entry of a public function, which a user may call with any number in any unit.
    The functions of the package that evaluate a fluid many times check its state once
    and call the kernels, which do not.

    What is not possible is refused before anything is said of the units: it is an error,
    and whoever turns warnings into errors is to see this one (issue #356).
    """
    for name, value in given.items():
        ARGUMENTS[name].refuse(name, value)
    require_shapes(**given)
    for name, value in given.items():
        look = ARGUMENTS[name].look
        if look is not None:
            look(name, value)


def require_shapes(**given: ArrayLike) -> None:
    """Refuse arrays whose shapes do not go together (NumPy cannot broadcast them)."""
    shapes = {name: np.shape(value) for name, value in given.items() if type(value) is not float}
    try:
        np.broadcast_shapes(*shapes.values())
    except ValueError:
        shown = ", ".join(f"{name} {shape}" for name, shape in shapes.items() if shape)
        msg = f"the shapes of the arguments do not go together: {shown}"
        raise InvalidInputError(msg) from None
