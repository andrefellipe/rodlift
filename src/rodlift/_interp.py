"""Piecewise-linear interpolation used for digitised correlation charts (internal).

Unlike :func:`numpy.interp`, values outside the tabulated range are *linearly
extrapolated* from the nearest segment, which is how chart-based correlations are
conventionally evaluated in production-engineering software. :func:`loglog_integral`
integrates a chart read on log-log axes exactly, cell by cell.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

from rodlift._typing import ArrayLike, FloatArray, as_array


def _segment(xp: FloatArray, x: FloatArray) -> NDArray[np.intp]:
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


def interp1_point(x: float, xp: Sequence[float], fp: Sequence[float]) -> float:
    """:func:`interp1` at one point: the same arithmetic on floats, so the same bits.

    The abscissae ``xp`` must be in ascending order.
    """
    i = min(max(bisect_right(xp, x) - 1, 0), len(xp) - 2)
    x0, x1 = xp[i], xp[i + 1]
    f0, f1 = fp[i], fp[i + 1]
    return f0 + (f1 - f0) / (x1 - x0) * (x - x0)


def interp1_slope(x: ArrayLike, xp: ArrayLike, fp: ArrayLike) -> FloatArray:
    """Slope of :func:`interp1` at ``x``: that of the segment it uses there.

    At a node this is the segment to its right (the last segment at the last node), so
    the slope is continuous from the right, as the value is.
    """
    xa = as_array(x)
    xpa = as_array(xp)
    fpa = as_array(fp)
    order = np.argsort(xpa)
    xpa, fpa = xpa[order], fpa[order]
    i = _segment(xpa, xa)
    return np.asarray((fpa[i + 1] - fpa[i]) / (xpa[i + 1] - xpa[i]), dtype=np.float64)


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


def interp2_point(
    z: float,
    x: float,
    zp: Sequence[float],
    xp: Sequence[float],
    table: Sequence[Sequence[float]],
) -> float:
    """:func:`interp2` at one point: the same arithmetic on floats, so the same bits.

    The axes ``zp`` and ``xp`` must be in ascending order, and ``table[i][j]`` is the
    value at ``(zp[i], xp[j])``.
    """
    i = min(max(bisect_right(zp, z) - 1, 0), len(zp) - 2)
    j = min(max(bisect_right(xp, x) - 1, 0), len(xp) - 2)
    tz = (z - zp[i]) / (zp[i + 1] - zp[i])
    tx = (x - xp[j]) / (xp[j + 1] - xp[j])
    f00 = table[i][j]
    f01 = table[i][j + 1]
    f10 = table[i + 1][j]
    f11 = table[i + 1][j + 1]
    a = f00 + (f01 - f00) * tx
    b = f10 + (f11 - f10) * tx
    return a + (b - a) * tz


def loglog_integral(
    z: ArrayLike,
    x_lo: ArrayLike,
    x_hi: ArrayLike,
    zp: ArrayLike,
    log10_xp: ArrayLike,
    log10_table: ArrayLike,
    *,
    floor: ArrayLike = 0.0,
) -> FloatArray:
    """Exact integral over ``x`` of a log-log chart, ``10**interp2(z, log10 x, ...)``.

    At a fixed ``z`` the charted value is, in each cell of the ``log10_xp`` axis, a power
    of ``x``: ``f = f(a) (x/a)**b``, with ``b`` the slope of ``log10 f`` against
    ``log10 x`` in that cell (the first and the last cell reach ``x → 0`` and ``x → ∞``,
    since :func:`interp2` extrapolates them). Over the part ``[a, c]`` of
    ``[x_lo, x_hi]`` inside a cell the integral is ``a f(a) L φ((b + 1) L)``, with
    ``L = ln(c/a)`` and ``φ(w) = (eʷ − 1)/w``, a form that needs no special case at
    ``b = −1``. Every term is non-negative, so the sum over the cells has no cancellation.

    With a ``floor`` the integrand is ``max(f, floor)``. A power of ``x`` crosses the
    floor at most once in a cell, so each cell is split there: the power is integrated
    on the side where it is above the floor, and the floor times the width of the other
    side is added. Both terms are non-negative too.

    Parameters
    ----------
    z
        Chart parameter (the rows), broadcast with ``x_lo`` and ``x_hi``.
    x_lo, x_hi
        Limits of the integral, ``0 < x_lo <= x_hi``; the result is 0 where they are
        equal.
    zp, log10_xp, log10_table
        The chart, as :func:`interp2` takes it: rows at ``zp``, columns at
        ``log10_xp`` (log10 of the abscissa) and ``log10_table``, log10 of the charted
        value, of shape ``(len(zp), len(log10_xp))``. Any order, distinct values.
    floor
        Lowest value of the integrand, not negative, broadcast with ``z``. Default: 0,
        the chart as it is.
    """
    za, lo, hi, low = np.broadcast_arrays(
        as_array(z), as_array(x_lo), as_array(x_hi), as_array(floor)
    )
    zpa, xpa, tab = as_array(zp), as_array(log10_xp), as_array(log10_table)
    zo, xo = np.argsort(zpa), np.argsort(xpa)
    zpa, xpa, tab = zpa[zo], xpa[xo], tab[np.ix_(zo, xo)]

    # log10 f at every column of the chart, at this z (rows as interp2 takes them).
    i = _segment(zpa, za)
    tz = (za - zpa[i]) / (zpa[i + 1] - zpa[i])
    row = tab[i] + (tab[i + 1] - tab[i]) * tz[..., None]
    slope = np.diff(row, axis=-1) / np.diff(xpa)  # d ln f / d ln x in each cell
    knots = np.log(10.0) * xpa  # ln x at the columns
    lower = np.concatenate(([-np.inf], knots[1:-1]))  # cell j: lower[j] <= ln x <= upper[j]
    upper = np.concatenate((knots[1:-1], [np.inf]))
    s_lo = np.clip(np.log(lo)[..., None], lower, upper)
    s_hi = np.clip(np.log(hi)[..., None], lower, upper)
    ln_f = np.log(10.0) * row[..., :-1] + slope * (s_lo - knots[:-1])  # ln f at s_lo
    # Where the power meets the floor in each cell: beyond the cell if it does not.
    with np.errstate(divide="ignore", invalid="ignore"):
        ln_low = np.log(low)[..., None]  # -inf without a floor
        cross = s_lo + (ln_low - ln_f) / slope
    above = ln_f >= ln_low  # at s_lo, which decides for a flat cell
    cross = np.where(slope == 0.0, np.where(above, np.inf, -np.inf), cross)
    cross = np.clip(cross, s_lo, s_hi)
    falling = slope <= 0.0  # the power is above the floor before the crossing
    a_lo = np.where(falling, s_lo, cross)
    a_hi = np.where(falling, cross, s_hi)
    span = a_hi - a_lo  # zero in the cells that the interval does not reach
    w = (slope + 1.0) * span
    safe = np.where(w == 0.0, 1.0, w)
    phi = np.where(w == 0.0, 1.0, np.expm1(safe) / safe)
    power = np.exp(ln_f + slope * (a_lo - s_lo) + a_lo) * span * phi
    # The rest of the cell, at the floor: its width in x.
    b_lo = np.where(falling, cross, s_lo)
    b_hi = np.where(falling, s_hi, cross)
    flat = low[..., None] * np.exp(b_lo) * np.expm1(b_hi - b_lo)
    return np.asarray(np.sum(power + flat, axis=-1), dtype=np.float64)
