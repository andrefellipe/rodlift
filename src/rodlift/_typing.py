"""Shared type aliases and small array helpers (internal)."""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeAlias

import numpy as np
import numpy.typing as npt

#: A float array.
FloatArray: TypeAlias = npt.NDArray[np.float64]

#: Anything that NumPy can turn into a float array (scalars, sequences, arrays).
ArrayLike: TypeAlias = npt.ArrayLike

#: Return type of vectorised functions: a Python ``float`` for scalar input,
#: otherwise a float array broadcast from the inputs.
#:
#: A public function that returns it has two overloads, which
#: ``tests/test_typing_overloads.py`` holds every one of them to:
#:
#: - every array argument a ``float``: returns ``float``;
#: - the signature of the function itself: returns ``FloatArray``.
#:
#: A type checker takes the first that fits, so numbers give a float and anything else
#: gives an array. The two overlap on purpose (a number is also array-like), which is why
#: mypy's ``overload-overlap`` is switched off for the package. The one case where the
#: type and the value differ is an array of no dimensions, which is a number at run time
#: and returns a ``float``.
FloatOrArray: TypeAlias = float | FloatArray

# What a record of properties holds: floats for one state, arrays for an array of states.
# A record that says neither holds one or the other. ``typing.TypeVar`` has no default
# before Python 3.13; type checkers bring ``typing_extensions`` with them.
if TYPE_CHECKING:
    from typing_extensions import TypeVar

    ValueT_co = TypeVar("ValueT_co", bound=FloatOrArray, default=FloatOrArray, covariant=True)
else:
    from typing import TypeVar

    ValueT_co = TypeVar("ValueT_co", bound=FloatOrArray, covariant=True)


def as_array(x: ArrayLike) -> FloatArray:
    """Convert ``x`` to a float64 array (no copy when already float64)."""
    return np.asarray(x, dtype=np.float64)


def to_output(x: FloatArray) -> FloatOrArray:
    """Return a Python ``float`` for 0-d results, the array otherwise."""
    if x.ndim == 0:
        return float(x)
    return x
