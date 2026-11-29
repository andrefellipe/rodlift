"""Piecewise-linear interpolation used for digitised correlation charts (internal).

Unlike :func:`numpy.interp`, values outside the tabulated range are *linearly
extrapolated* from the nearest segment, which is how chart-based correlations are
conventionally evaluated in production-engineering software.
"""

from __future__ import annotations

import numpy as np

from rodlift._typing import ArrayLike, FloatArray, as_array


def _segment(xp: FloatArray, x: FloatArray) -> FloatArray:
    """Index ``i`` of the segment ``[xp[i], xp[i+1]]`` used for each ``x``."""
    idx = np.searchsorted(xp, x, side="right") - 1
    return np.clip(idx, 0, xp.size - 2)


def interp1(x: ArrayLike, xp: ArrayLike, fp: ArrayLike) -> FloatArray:
    """Linear interpolation with linear extrapolation at both ends.

    Parameters
    ----------
    x
        Points to evaluate.
    xp
        Abscissae; any order (they are sorted together with ``fp``). Must be distinct.
    fp
        Ordinates, same length as ``xp``.
    """
    xa = as_array(x)
    xpa = as_array(xp)
    fpa = as_array(fp)
    order = np.argsort(xpa)
    xpa, fpa = xpa[order], fpa[order]
    i = _segment(xpa, xa)
    x0, x1 = xpa[i], xpa[i + 1]
    f0, f1 = fpa[i], fpa[i + 1]
    return np.asarray(f0 + (f1 - f0) / (x1 - x0) * (xa - x0), dtype=np.float64)


def interp2(
    z: ArrayLike, x: ArrayLike, zp: ArrayLike, xp: ArrayLike, table: ArrayLike
) -> FloatArray:
    """Bilinear interpolation (with extrapolation) of ``table[i, j] = f(zp[i], xp[j])``.

    Parameters
    ----------
    z, x
        Evaluation points (broadcast together).
    zp, xp
        Grid axes, any order, distinct values.
    table
        Array of shape ``(len(zp), len(xp))``.
    """
    za, xa = np.broadcast_arrays(as_array(z), as_array(x))
    zpa, xpa, tab = as_array(zp), as_array(xp), as_array(table)
    zo, xo = np.argsort(zpa), np.argsort(xpa)
    zpa, xpa, tab = zpa[zo], xpa[xo], tab[np.ix_(zo, xo)]

    i = _segment(zpa, za)
    j = _segment(xpa, xa)
    tz = (za - zpa[i]) / (zpa[i + 1] - zpa[i])
    tx = (xa - xpa[j]) / (xpa[j + 1] - xpa[j])
    f00 = tab[i, j]
    f01 = tab[i, j + 1]
    f10 = tab[i + 1, j]
    f11 = tab[i + 1, j + 1]
    a = f00 + (f01 - f00) * tx
    b = f10 + (f11 - f10) * tx
    return np.asarray(a + (b - a) * tz, dtype=np.float64)
