"""Shared type aliases and small array helpers (internal)."""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeAlias, TypeGuard

import numpy as np
import numpy.typing as npt

from rodlift import typing as _public
from rodlift._echo import short
from rodlift.exceptions import InvalidInputError

# The two aliases that a user may write are public in rodlift.typing; these are they.
FloatArray: TypeAlias = _public.FloatArray
FloatOrArray: TypeAlias = _public.FloatOrArray

#: Anything that NumPy can turn into a float array (scalars, sequences, arrays).
ArrayLike: TypeAlias = npt.ArrayLike

# FloatOrArray is the return type of vectorised functions: a Python ``float`` for scalar
# input, otherwise a float array broadcast from the inputs. A public function that
# returns it, or a record that holds it (``ValueT_co`` below), has two overloads, which
# ``tests/test_typing_overloads.py`` holds every one of them to:
#
# - every array argument a ``float``: returns ``float`` (or the record of floats);
# - the signature of the function itself: returns ``FloatArray`` (or the record of them).
#
# A type checker takes the first that fits, so numbers give a float and anything else
# gives an array. The two overlap on purpose (a number is also array-like), which is why
# mypy's ``overload-overlap`` is switched off for the package. The one case where the
# type and the value differ is an array of no dimensions, which is a number at run time
# and returns a ``float``.

# What a record of properties holds: floats for one state, arrays for an array of states.
# A record that says neither holds one or the other. ``typing.TypeVar`` has no default
# before Python 3.13; type checkers bring ``typing_extensions`` with them.
if TYPE_CHECKING:
    from typing_extensions import TypeVar

    ValueT_co = TypeVar("ValueT_co", bound=FloatOrArray, default=FloatOrArray, covariant=True)
else:
    from typing import TypeVar

    ValueT_co = TypeVar("ValueT_co", bound=FloatOrArray, covariant=True)


def as_array(x: ArrayLike, name: str = "a value") -> FloatArray:
    """Convert ``x`` to a float64 array (no copy when already float64).

    Only numbers are taken: an integer or a float of Python or of NumPy, or an array or a
    sequence of them. NumPy would read the text ``"32"`` as the number 32, ``None`` as
    NaN and ``True`` as 1, drop the imaginary part of a complex number and the mask of a
    masked array; each of them raises :class:`~rodlift.exceptions.InvalidInputError`
    here, which names the argument ``name``. So does a whole number beyond the largest
    float, which NumPy leaves to an ``OverflowError``.
    """
    if type(x) is float:  # the most common, first
        return np.asarray(x, dtype=np.float64)
    if isinstance(x, np.ma.MaskedArray):
        msg = (
            f"{name} is a masked array, whose masked values would be read as numbers; "
            f"rodlift takes NaN for a missing value: pass {name}.filled(np.nan)"
        )
        raise InvalidInputError(msg)
    array = np.asarray(x)
    # NumPy reads a list of numbers and booleans as numbers: its elements are looked at.
    mixed = isinstance(x, (list, tuple)) and array.dtype.kind in "iuf"
    if array.dtype.kind not in "iuf" or mixed:
        for item in np.asarray(x, dtype=object).flat if mixed else array.flat:
            if not _is_number(item):
                value = item.item() if isinstance(item, np.generic) else item
                shown = short(value) if array.ndim == 0 else f"{short(value)} among its values"
                msg = f"{name} must be a number or an array of numbers, got {shown}"
                raise InvalidInputError(msg)
    try:
        return array.astype(np.float64, copy=False)
    except OverflowError:  # a whole number of Python beyond the largest float
        value = next(item for item in array.flat if not _fits(item))
        shown = short(value) if array.ndim == 0 else f"{short(value)} among its values"
        msg = f"{name} must be a number that a float can hold, or an array of them, got {shown}"
        raise InvalidInputError(msg) from None


def _fits(number: float) -> bool:
    """Whether a float can hold a number: not a whole number beyond the largest float."""
    try:
        float(number)
    except OverflowError:
        return False
    return True


def _is_number(item: object) -> bool:
    """Whether one element of an array is a real number that is not a boolean.

    An array of objects can hold numbers only, as an integer too large for NumPy's own
    integers does.
    """
    if isinstance(item, (bool, np.bool_)):
        return False
    return isinstance(item, (int, float, np.integer, np.floating))


def is_one_number(x: object) -> TypeGuard[float]:
    """Whether ``x`` is a plain ``float`` or ``int``, and not a boolean (the path for one state).

    A whole number that a float cannot hold is not one: :func:`as_array` refuses it.
    """
    return isinstance(x, float) or (isinstance(x, int) and not isinstance(x, bool) and _fits(x))


def to_output(x: FloatArray) -> FloatOrArray:
    """Return a Python ``float`` for 0-d results, the array otherwise."""
    if x.ndim == 0:
        return float(x)
    return x
