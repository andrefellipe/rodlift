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
from typing import Final, overload

import numpy as np

from rodlift._report import report
from rodlift._typing import ArrayLike, FloatArray, FloatOrArray, as_array, to_output
from rodlift._validate import require_number, require_numbers
from rodlift.exceptions import ConvergenceWarning, InvalidInputError

__all__ = [
    "annulus_friction_geometry",
    "fanning_friction_factor",
    "moody_friction_factor",
    "smooth_pipe_fanning",
]

_ROUGH_LIMIT: Final = 0.05
_LIMITS: Final = ("laminar_limit", "friction_geometry")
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
    report("Colebrook iteration did not converge", ConvergenceWarning)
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
        report("Colebrook iteration did not converge", ConvergenceWarning)
    out: FloatArray = 1.0 / x**2
    return out


def _check_reynolds(reynolds: FloatArray) -> None:
    if np.any(reynolds <= 0):
        msg = "Reynolds number must be positive"
        raise InvalidInputError(msg)


@overload
def moody_friction_factor(
    reynolds: float,
    relative_roughness: float = ...,
    *,
    laminar_limit: float = ...,
    friction_geometry: float = ...,
) -> float: ...
@overload
def moody_friction_factor(
    reynolds: ArrayLike,
    relative_roughness: ArrayLike = ...,
    *,
    laminar_limit: float = ...,
    friction_geometry: float = ...,
) -> FloatArray: ...
def moody_friction_factor(
    reynolds: ArrayLike,
    relative_roughness: ArrayLike = 0.0,
    *,
    laminar_limit: float = 2100.0,
    friction_geometry: float = 16.0,
) -> FloatOrArray:
    """Moody (Darcy-Weisbach) friction factor.

    * ``Re <= laminar_limit``: ``f = 64/Re``, or ``4 F/Re`` in a duct that is not a
      circular pipe (``friction_geometry``).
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
    friction_geometry
        Friction-geometry parameter ``F`` of laminar flow, dimensionless: the Fanning
        factor is ``F/Re``. 16 for a circular pipe; for an annulus, with the Reynolds
        number and the relative roughness on its hydraulic diameter, the value of
        :func:`annulus_friction_geometry`. Turbulent flow does not use it.
    """
    if type(laminar_limit) is not float or type(friction_geometry) is not float:
        laminar_limit, friction_geometry = require_numbers(
            _LIMITS, laminar_limit, friction_geometry
        )
    if not (math.isfinite(friction_geometry) and friction_geometry > 0.0):
        msg = "friction_geometry must be positive and finite"
        raise InvalidInputError(msg)
    laminar_constant = 4.0 * friction_geometry
    if type(reynolds) is float and type(relative_roughness) is float:  # fast path
        return _moody_scalar(reynolds, relative_roughness, laminar_limit, laminar_constant)
    re, ed = as_array(reynolds, "reynolds"), as_array(relative_roughness, "relative_roughness")
    if re.ndim == 0 and ed.ndim == 0:
        return _moody_scalar(float(re), float(ed), laminar_limit, laminar_constant)
    _check_reynolds(re)
    if np.any(ed < 0):
        msg = "relative roughness must be non-negative"
        raise InvalidInputError(msg)
    re, ed = np.broadcast_arrays(re, ed)
    out = np.empty(re.shape)
    laminar = re <= laminar_limit
    smooth = ~laminar & (ed < _ROUGH_LIMIT)
    rough = ~laminar & ~smooth
    out[laminar] = laminar_constant / re[laminar]
    out[smooth] = _colebrook_array(re[smooth], ed[smooth])
    e = ed[rough]
    out[rough] = 4.0 * (1.0 / (4.0 * np.log10(0.27 * e)) ** 2 + 0.067 * e**1.73)
    return out


def _moody_scalar(
    reynolds: float, relative_roughness: float, laminar_limit: float, laminar_constant: float = 64.0
) -> float:
    if reynolds <= 0:
        msg = "Reynolds number must be positive"
        raise InvalidInputError(msg)
    if relative_roughness < 0:
        msg = "relative roughness must be non-negative"
        raise InvalidInputError(msg)
    if reynolds <= laminar_limit:
        return laminar_constant / reynolds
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
) -> FloatArray: ...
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
def smooth_pipe_fanning(reynolds: ArrayLike, *, laminar_limit: float = ...) -> FloatArray: ...
def smooth_pipe_fanning(reynolds: ArrayLike, *, laminar_limit: float = 2300.0) -> FloatOrArray:
    """Fanning friction factor for smooth pipe, Drew, Koo & McAdams [DrewKooMcAdams1932]_.

    ``f = 0.0014 + 0.125 Re^-0.32`` in turbulent flow, ``16/Re`` in laminar flow
    (``Re <= laminar_limit``; 2300 by default, as in :func:`fanning_friction_factor`
    but unlike the 2100 of :func:`moody_friction_factor`). Accepts a scalar or an array
    and returns a ``float`` for scalar input.
    """
    if type(laminar_limit) is not float:
        laminar_limit = require_number("laminar_limit", laminar_limit, finite=False)
    re = as_array(reynolds, "reynolds")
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


_SERIES_TERMS: Final = 512  # the terms left out are below 1e-17 of the first one
_ALMOST_CONCENTRIC: Final = 1.0e-6
_ALMOST_TOUCHING: Final = 0.999
_NARROW_GAP: Final = 0.998


def _trigamma(x: FloatArray) -> FloatArray:
    """The trigamma function ``ψ₁(x) = Σ 1/(x + m)²`` over ``m = 0, 1, ...``, for x ≥ 1.

    Twenty terms, and the rest by the asymptotic series from ``y = x + 20``; the first
    term left out is ``1/(30 y⁹)``, below 1e-13.
    """
    head = np.zeros(x.shape)
    for m in range(20):
        head += 1.0 / (x + m) ** 2
    y = x + 20.0
    return (
        head + 1.0 / y + 0.5 / y**2 + 1.0 / (6.0 * y**3) - 1.0 / (30.0 * y**5) + 1.0 / (42.0 * y**7)
    )


def _eccentric_series(k: FloatArray, e: FloatArray) -> FloatArray:
    """Eqs. 2.52 to 2.55 of [BrillMukherjee1999]_, corrected, for ``0 < e < 1``.

    Written for the outer radius as the unit of length: with ``a = sinh η₀`` and the
    distance ``c = e (1 − K)`` between the centres, ``4 φ sinh⁴η₀`` of Eq. 2.52 is
    ``(1 − K⁴) − 4 c² a² [1/(ηᵢ − η₀) + 2 Σ]``. The two ``cosh η − 1`` are formed
    without the subtraction, which would lose the digits of an ``η`` near zero.
    """
    k, e = k[..., np.newaxis], e[..., np.newaxis]
    x_outer = (1.0 - e) * (k * (1.0 + e) + (1.0 - e)) / (2.0 * e)  # cosh η₀ − 1
    x_inner = (1.0 - e) * (k * (1.0 - e) + (1.0 + e)) / (2.0 * k * e)  # cosh ηᵢ − 1
    eta_outer = np.log1p(x_outer + np.sqrt(x_outer * (x_outer + 2.0)))
    eta_inner = np.log1p(x_inner + np.sqrt(x_inner * (x_inner + 2.0)))
    gap = eta_inner - eta_outer
    n = np.arange(1, _SERIES_TERMS + 1, dtype=float)
    series = np.sum(
        2.0 * n * np.exp(-2.0 * n * eta_inner) / -np.expm1(-2.0 * n * gap), axis=-1, keepdims=True
    )
    a_squared = x_outer * (x_outer + 2.0)
    centres = e * (1.0 - k)
    bracket = (1.0 - k**4) - 4.0 * centres**2 * a_squared * (1.0 / gap + 2.0 * series)
    result: FloatArray = (16.0 * (1.0 - k) ** 2 * (1.0 - k**2) / bracket)[..., 0]
    return result


def _touching(k: FloatArray) -> FloatArray:
    """The limit of :func:`_eccentric_series` at ``e = 1``: the string lies on the wall.

    There ``ηᵢ`` and ``η₀`` go to zero with ``η₀/ηᵢ = K``, the sum becomes the integral
    of ``2t e^(−2t)/(1 − e^(−2t(1 − K)))`` over ``t = n ηᵢ`` and
    ``F = 16 (1 − K)² (1 − K²) / [(1 − K⁴) − 4 K² ψ₁(1/(1 − K))]``.
    """
    return (
        16.0
        * (1.0 - k) ** 2
        * (1.0 - k**2)
        / ((1.0 - k**4) - 4.0 * k**2 * _trigamma(1.0 / (1.0 - k)))
    )


@overload
def annulus_friction_geometry(diameter_ratio: float, eccentricity: float = ...) -> float: ...
@overload
def annulus_friction_geometry(
    diameter_ratio: ArrayLike, eccentricity: ArrayLike = ...
) -> FloatArray: ...
def annulus_friction_geometry(
    diameter_ratio: ArrayLike, eccentricity: ArrayLike = 0.0
) -> FloatOrArray:
    """Friction-geometry parameter of laminar flow in an annulus.

    The Fanning friction factor of fully developed laminar flow of a Newtonian fluid is
    ``f = F/Re``, with the Reynolds number on the hydraulic diameter ``d_c − d_t`` and
    the mean velocity over the annulus. ``F`` is 16 for a circular pipe
    ([BrillMukherjee1999]_, Section 2.5.1, p. 12, Eq. 2.48), so that ``F/16`` is the
    factor on the laminar friction of a pipe of the hydraulic diameter.

    * **Concentric** (``eccentricity = 0``), [BrillMukherjee1999]_ Eq. 2.50, with
      ``K = d_t/d_c``:
      ``F = 16 (1 − K)² / [(1 − K⁴)/(1 − K²) − (1 − K²)/ln(1/K)]``,
      from 16 at ``K = 0`` to the 24 of parallel plates at ``K = 1``.
    * **Eccentric**, the solution of [SnyderGoldstein1965]_ in bipolar coordinates as
      [BrillMukherjee1999]_ Eqs. 2.52 to 2.55 give it:
      ``F = 4 (1 − K)² (1 − K²) / (φ sinh⁴η₀)`` with
      ``φ = (coth ηᵢ − coth η₀)² [1/(η₀ − ηᵢ) − 2 Σₙ 2n/(e^(2nηᵢ) − e^(2nη₀))] +
      ¼ (1/sinh⁴η₀ − 1/sinh⁴ηᵢ)``,
      ``cosh ηᵢ = [K(1 + e²) + (1 − e²)]/(2Ke)`` and
      ``cosh η₀ = [K(1 − e²) + (1 + e²)]/(2e)``. It falls as the string moves off the
      centre, to less than the 16 of a pipe for a string that lies on the wall.

    Parameters
    ----------
    diameter_ratio
        ``K = d_t/d_c``: outside diameter of the inner string over the inside diameter
        of the pipe around it, dimensionless (0 ≤ K < 1; 0 is a pipe without a string).
    eccentricity
        ``e = 2 D_BC/(d_c − d_t)``, with ``D_BC`` the distance between the two centres,
        dimensionless ([BrillMukherjee1999]_ Eq. 2.44): 0 for a string on the axis of the
        pipe, 1 for one that lies on its wall.

    Returns
    -------
    float or ndarray
        ``F``, dimensionless (16 for ``K = 0``). Scalars or arrays, broadcast together.

    Notes
    -----
    **Three corrections to the equations as the monograph prints them.** Eq. 2.53 has
    ``cosh`` where this has ``coth``, and ``1/(ηᵢ − η₀)`` where this has
    ``1/(η₀ − ηᵢ)``; Eq. 2.55 has ``2Ke`` in the denominator where this has ``2e``. The
    evidence: (1) Eq. 4c of [SnyderGoldstein1965]_, the source of Eq. 2.55, has ``2φ``
    alone under ``cosh β`` (its ``φ`` is the eccentricity), and with ``2Ke`` the outer
    wall would lie inside the inner one (``η₀ > ηᵢ``); (2) as printed the equations
    give a negative parameter (−0.006 for ``K = 0.5``, ``e = 0.5``, where Fig. 2.6 of the
    monograph shows about 17.7), and as written here they approach Eq. 2.50 as
    ``e → 0``; (3) a numerical solution of ``∇²u = −1`` in the annulus, by Fourier modes
    in bipolar coordinates, agrees with the corrected equations within 1 part in 10⁵
    for K from 0.1 to 5/6 and e from 0.1 to 0.98. The tests hold (2) and (3).

    Fig. 8 of [SnyderGoldstein1965]_ shows the same parameter for ``K`` of 1/2 and 5/6:
    its curves agree with this function up to an eccentricity of about 0.7. Beyond it
    the curve for 5/6 lies higher (about 11.8 at 0.95, against 10.2 here); the numerical
    solution and the narrow-gap limit below (10.2) support the value given here.

    **Three limits, where the series cannot be summed.** Below ``e = 1e-6`` the
    concentric equation is used (the eccentric one differs by terms in ``e²``). From
    ``e = 0.999`` to 1 the result goes in a straight line, in ``1 − e``, to the limit
    for a string that lies on the wall, ``16 (1 − K)² (1 − K²) / [(1 − K⁴) − 4 K²
    ψ₁(1/(1 − K))]`` with the trigamma function ``ψ₁`` (within 3 parts in 10⁷ of the
    series). Above ``K = 0.998``, where the subtractions lose too many digits, the
    limit of a narrow gap is used, ``24/(1 + 3e²/2)`` (within 1 part in 10⁶). These two
    limits are derived from the equations above, not taken from the sources.

    The subtractions cost digits as ``K`` approaches 1: the result is good to 2 parts in
    10¹² up to ``K = 0.9``, to 2 parts in 10⁹ at 0.99 and to 2 parts in 10⁷ just below
    0.998 (measured against 60-digit arithmetic).

    Turbulent flow needs none of this: the hydraulic diameter describes it well.

    References
    ----------
    .. [BrillMukherjee1999] Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in
       Wells*. SPE Monograph Vol. 17, Richardson, TX.
    .. [SnyderGoldstein1965] Snyder, W.T. and Goldstein, G.A. (1965). "An analysis of
       fully developed laminar flow in an eccentric annulus." *AIChE Journal*, 11(3),
       462-467.

    Examples
    --------
    ⅞ in rods in 2⅞ in tubing (2.441 in inside), on the axis and on the wall:

    >>> round(annulus_friction_geometry(0.875 / 2.441), 2)
    23.6
    >>> round(annulus_friction_geometry(0.875 / 2.441, 1.0), 2)
    10.89
    """
    k, e = np.broadcast_arrays(
        as_array(diameter_ratio, "diameter_ratio"), as_array(eccentricity, "eccentricity")
    )
    if np.any(~((k >= 0.0) & (k < 1.0))):
        msg = "diameter_ratio must be at least 0 and less than 1"
        raise InvalidInputError(msg)
    if np.any(~((e >= 0.0) & (e <= 1.0))):
        msg = "eccentricity must be between 0 and 1"
        raise InvalidInputError(msg)
    out = np.full(k.shape, 16.0)
    narrow = k > _NARROW_GAP
    out[narrow] = 24.0 / (1.0 + 1.5 * e[narrow] ** 2)
    annulus = (k > 0.0) & ~narrow
    centred = annulus & (e < _ALMOST_CONCENTRIC)
    kc = k[centred]
    out[centred] = 16.0 * (1.0 - kc) ** 2 / (1.0 + kc**2 + (1.0 - kc**2) / np.log(kc))
    off = annulus & ~centred
    ko = k[off]
    eo = np.minimum(e[off], _ALMOST_TOUCHING)
    series = _eccentric_series(ko, eo)
    wall = _touching(ko)
    weight = (1.0 - e[off]) / (1.0 - eo)  # 1 up to e = 0.999, then falling to 0 at e = 1
    out[off] = wall + (series - wall) * weight
    return to_output(out)
