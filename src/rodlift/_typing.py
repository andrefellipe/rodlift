"""Shared type aliases and small array helpers (internal)."""

from __future__ import annotations

from typing import TypeAlias

import numpy as np
import numpy.typing as npt

#: A float array.
FloatArray: TypeAlias = npt.NDArray[np.float64]

#: Anything that NumPy can turn into a float array (scalars, sequences, arrays).
ArrayLike: TypeAlias = npt.ArrayLike

#: Return type of vectorised functions: a Python ``float`` for scalar input,
#: otherwise a float array broadcast from the inputs.
FloatOrArray: TypeAlias = float | FloatArray


def as_array(x: ArrayLike) -> FloatArray:
    """Convert ``x`` to a float64 array (no copy when already float64)."""
    return np.asarray(x, dtype=np.float64)


def to_output(x: FloatArray) -> FloatOrArray:
    """Return a Python ``float`` for 0-d results, the array otherwise."""
    if x.ndim == 0:
        return float(x)
    return x
