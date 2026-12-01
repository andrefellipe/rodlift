"""Single-phase friction factors.

References
----------
.. [Colebrook1939] Colebrook, C.F. (1939). "Turbulent flow in pipes, with particular
   reference to the transition region between the smooth and rough pipe laws."
   *J. Inst. Civil Eng.*, 11(4), 133-156.
.. [DunsRos1963] Duns, H. Jr. and Ros, N.C.J. (1963). "Vertical flow of gas and liquid
   mixtures in wells." *Proc. 6th World Petroleum Congress*, Frankfurt, 451-465.
.. [DrewKooMcAdams1932] Drew, T.B., Koo, E.C. and McAdams, W.H. (1932). "The friction
   factor for clean round pipes." *Trans. AIChE*, 28, 56-72.
"""

from __future__ import annotations

import math
import warnings
from typing import Final, overload

import numpy as np

from rodlift._typing import ArrayLike, FloatArray, FloatOrArray, as_array, to_output
from rodlift.exceptions import ConvergenceWarning, InvalidInputError

__all__ = ["fanning_friction_factor", "moody_friction_factor", "smooth_pipe_fanning"]

_ROUGH_LIMIT: Final = 0.05
_LN10: Final = math.log(10.0)
_MAX_ITERATIONS = 100  # Colebrook converges in under 10 from the initial guess


def _colebrook(re: float, ed: float) -> float:
    """Moody friction factor from Colebrook's equation (Newton on x = 1/sqrt(f))."""
    a = ed / 3.7
    b = 2.51 / re
    x = -2.0 * math.log10(a + 1.0e-12)
    for _ in range(_MAX_ITERATIONS):
        y = x + 2.0 * math.log10(a + b * x)
        dy = 1.0 + 2.0 * b / (math.log(10.0) * (a + b * x))
        step = y / dy
        x -= step
        if abs(step) <= 1.0e-13 * abs(x):
            return 1.0 / x**2
    warnings.warn("Colebrook iteration did not converge", ConvergenceWarning, stacklevel=3)
    return 1.0 / x**2


def _colebrook_array(re: FloatArray, ed: FloatArray) -> FloatArray:
    """:func:`_colebrook` element by element; each element stops once it has converged."""
    a = ed / 3.7
    b = 2.51 / re
    x = -2.0 * np.log10(a + 1.0e-12)
    active = np.flatnonzero(np.isfinite(x) & np.isfinite(b))  # NaN inputs stay NaN
    for _ in range(_MAX_ITERATIONS):
        if active.size == 0:
            break
        aa, bb, xx = a[active], b[active], x[active]
        y = xx + 2.0 * np.log10(aa + bb * xx)
        dy = 1.0 + 2.0 * bb / (_LN10 * (aa + bb * xx))
        step = y / dy
        xx -= step
        x[active] = xx
        active = active[np.abs(step) > 1.0e-13 * np.abs(xx)]
    if active.size:
        warnings.warn("Colebrook iteration did not converge", ConvergenceWarning, stacklevel=4)
    out: FloatArray = 1.0 / x**2
    return out


def _check_reynolds(reynolds: FloatArray) -> None:
    if np.any(reynolds <= 0):
        msg = "Reynolds number must be positive"
        raise InvalidInputError(msg)


@overload
def moody_friction_factor(
    reynolds: float, relative_roughness: float = ..., *, laminar_limit: float = ...
) -> float: ...
@overload
def moody_friction_factor(
    reynolds: ArrayLike, relative_roughness: ArrayLike = ..., *, laminar_limit: float = ...
) -> FloatOrArray: ...
def moody_friction_factor(
    reynolds: ArrayLike, relative_roughness: ArrayLike = 0.0, *, laminar_limit: float = 2100.0
) -> FloatOrArray:
    """Moody (Darcy-Weisbach) friction factor.

    * ``Re <= laminar_limit``: ``f = 64/Re``.
    * ``ε/D < 0.05``: Colebrook's equation [Colebrook1939]_, solved to machine precision.
    * ``ε/D >= 0.05``: Duns & Ros' extension for very rough walls [DunsRos1963]_,
      ``f = 4[1/(4 log₁₀(0.27 ε/D))² + 0.067 (ε/D)^1.73]``.

    Accepts scalars or arrays (broadcast together) and returns a ``float`` for scalar
    input.

    Parameters
    ----------
    reynolds
        Reynolds number (> 0).
    relative_roughness
        Relative roughness ε/D (≥ 0).
    laminar_limit
        Reynolds number up to which the flow is treated as laminar. The default, 2100, is
        the traditional Moody-diagram value used by the multiphase correlations; note
        that :func:`fanning_friction_factor` and :func:`smooth_pipe_fanning` default to
        2300 instead, so between the two limits ``moody_friction_factor`` and
        ``4 * fanning_friction_factor`` differ unless the same ``laminar_limit`` is
        passed to both.
    """
    if type(reynolds) is float and type(relative_roughness) is float:  # fast path
        return _moody_scalar(reynolds, relative_roughness, laminar_limit)
    re, ed = as_array(reynolds), as_array(relative_roughness)
    if re.ndim == 0 and ed.ndim == 0:
        return _moody_scalar(float(re), float(ed), laminar_limit)
    _check_reynolds(re)
    if np.any(ed < 0):
        msg = "relative roughness must be non-negative"
        raise InvalidInputError(msg)
    re, ed = np.broadcast_arrays(re, ed)
    out = np.empty(re.shape)
    laminar = re <= laminar_limit
    smooth = ~laminar & (ed < _ROUGH_LIMIT)
    rough = ~laminar & ~smooth
    out[laminar] = 64.0 / re[laminar]
    out[smooth] = _colebrook_array(re[smooth], ed[smooth])
    e = ed[rough]
    out[rough] = 4.0 * (1.0 / (4.0 * np.log10(0.27 * e)) ** 2 + 0.067 * e**1.73)
    return out


def _moody_scalar(reynolds: float, relative_roughness: float, laminar_limit: float) -> float:
    if reynolds <= 0:
        msg = "Reynolds number must be positive"
        raise InvalidInputError(msg)
    if relative_roughness < 0:
        msg = "relative roughness must be non-negative"
        raise InvalidInputError(msg)
    if reynolds <= laminar_limit:
        return 64.0 / reynolds
    if relative_roughness < _ROUGH_LIMIT:
        return _colebrook(reynolds, relative_roughness)
    ed = relative_roughness
    return float(4.0 * (1.0 / (4.0 * math.log10(0.27 * ed)) ** 2 + 0.067 * ed**1.73))


@overload
def fanning_friction_factor(
    reynolds: float, relative_roughness: float = ..., *, laminar_limit: float = ...
) -> float: ...
@overload
def fanning_friction_factor(
    reynolds: ArrayLike, relative_roughness: ArrayLike = ..., *, laminar_limit: float = ...
) -> FloatOrArray: ...
def fanning_friction_factor(
    reynolds: ArrayLike, relative_roughness: ArrayLike = 0.0, *, laminar_limit: float = 2300.0
) -> FloatOrArray:
    """Fanning friction factor, one quarter of :func:`moody_friction_factor`.

    Accepts scalars or arrays (broadcast together) and returns a ``float`` for scalar
    input.

    Note the different default laminar limit: 2300 here (and in
    :func:`smooth_pipe_fanning`) against 2100 in :func:`moody_friction_factor`. For
    ``2100 < Re <= 2300`` this function returns the laminar ``16/Re`` while
    :func:`moody_friction_factor` with its default returns the turbulent (Colebrook)
    value; pass ``laminar_limit`` explicitly to make the two agree.
    """
    return moody_friction_factor(reynolds, relative_roughness, laminar_limit=laminar_limit) / 4


@overload
def smooth_pipe_fanning(reynolds: float, *, laminar_limit: float = ...) -> float: ...
@overload
def smooth_pipe_fanning(reynolds: ArrayLike, *, laminar_limit: float = ...) -> FloatOrArray: ...
def smooth_pipe_fanning(reynolds: ArrayLike, *, laminar_limit: float = 2300.0) -> FloatOrArray:
    """Fanning friction factor for smooth pipe, Drew, Koo & McAdams [DrewKooMcAdams1932]_.

    ``f = 0.0014 + 0.125 Re^-0.32`` in turbulent flow, ``16/Re`` in laminar flow
    (``Re <= laminar_limit``; 2300 by default, as in :func:`fanning_friction_factor`
    but unlike the 2100 of :func:`moody_friction_factor`). Accepts a scalar or an array
    and returns a ``float`` for scalar input.
    """
    re = as_array(reynolds)
    if re.ndim == 0:
        r = float(re)
        if r <= 0:
            msg = "Reynolds number must be positive"
            raise InvalidInputError(msg)
        if r <= laminar_limit:
            return 16.0 / r
        return float(0.0014 + 0.125 * r**-0.32)
    _check_reynolds(re)
    return to_output(np.where(re <= laminar_limit, 16.0 / re, 0.0014 + 0.125 * re**-0.32))
