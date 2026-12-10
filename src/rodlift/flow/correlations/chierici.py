"""Chierici, Ciucci & Sclocchi correlation for vertical two-phase flow in oil wells.

A modification of Orkiszewski's method: the liquid distribution coefficient is dropped
from the slug-flow model, the slug holdup follows directly from the Taylor-bubble rise
velocity, and the Griffith & Wallis coefficient C2 is extended beyond the range of the
original chart.

References
----------
.. [Chierici1974] Chierici, G.L., Ciucci, G.M. and Sclocchi, G. (1974). "Two-phase
   vertical flow in oil wells - prediction of pressure drop." *J. Pet. Technol.*,
   26(8), 927-938.
.. [Orkiszewski1967] Orkiszewski, J. (1967). "Predicting two-phase pressure drops in
   vertical pipe." *J. Pet. Technol.*, 19(6), 829-838.
.. [GriffithWallis1961] Griffith, P. and Wallis, G.B. (1961). "Two-phase slug flow."
   *J. Heat Transfer*, 83(3), 307-318.
.. [DunsRos1963] Duns, H. Jr. and Ros, N.C.J. (1963). "Vertical flow of gas and liquid
   mixtures in wells." *Proc. 6th World Petroleum Congress*, Frankfurt, 451-465.
"""

from __future__ import annotations

import dataclasses
import math
from typing import Final

from rodlift import units
from rodlift.flow._field import (
    G_FT,
    GC,
    RE_FIELD,
    FieldGradient,
    FieldState,
    kinetic_acceleration,
    to_field,
    to_result,
)
from rodlift.flow.correlations._common import griffith_bubble, two_phase
from rodlift.flow.correlations.orkiszewski import _bubble_rise_velocity
from rodlift.flow.friction import moody_friction_factor
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["chierici"]


_SLIP: Final = 24.0 / 30.48
"""Bubble slip velocity, ft/s (24 cm/s, after Griffith & Wallis) [Chierici1974]_."""
_SIGMA_FIELD: Final = 1.0e-3 / units.LBM
"""dyn/cm -> lbm/s²."""
_PROD_FIELD: Final = units.FT**2
"""(v [ft/s] μ [cP] / σ [dyn/cm])² -> dimensionless."""
_FILM_MAX: Final = 0.25
"""Upper bound on the film thickness ξ/d (the gas core keeps half the diameter)."""


def _accelerate(g: FieldGradient, s: FieldState) -> FieldGradient:
    """Acceleration as in Eq. 2: ``E_k = w_t q_g/(p A²) = ρ_ns v_m v_sg / p``."""
    ek = s.rho_ns * s.vm * s.vsg / (GC * s.p * 144.0)
    _, accel, capped = kinetic_acceleration(g.elevation, g.friction, ek)
    return dataclasses.replace(g, acceleration=accel, critical_flow=capped)


def _slug(s: FieldState) -> FieldGradient:
    """Slug-froth flow, Eqs. 12-15 and 18 (acceleration added by the caller)."""
    vb = _bubble_rise_velocity(s, "chierici")
    hl = 1.0 - s.vsg / (s.vm + vb)
    rho_s = s.rho_l * hl + s.rho_g * (1.0 - hl)
    rel = RE_FIELD * s.rho_l * s.d * s.vm / s.mu_l
    f = moody_friction_factor(rel, s.ed)
    friction = f * s.rho_l * hl * s.vm**2 / (2.0 * GC * s.d * 144.0)
    elevation = rho_s * math.sin(s.theta) / 144.0
    return FieldGradient(friction, elevation, 0.0, hl, FlowRegime.SLUG)


def _mist(s: FieldState) -> FieldGradient:
    """Mist flow, Eqs. 16-22 (acceleration added by the caller).

    No slip (Eq. 16). Friction from the gas phase with the wall roughness of the liquid
    film: ``N_We = 34`` for ``N_μ N_We ≤ 4.5e-3`` (Eq. 19), else
    ``N_We = 157.4 (N_μ N_We)^0.28`` (Eq. 20); when ξ/d > 0.05 the gas velocity is
    increased for the film, ``v_sg / (1 - 2ξ/d)²`` (Eq. 21).
    """
    ed_pipe = s.ed
    ed = edc = ed_pipe
    vsg = s.vsg
    for _ in range(20):
        prod = _PROD_FIELD * (s.rho_g / s.rho_l) * (vsg * s.mu_l / s.sigma) ** 2
        aux = s.rho_g * vsg**2 * s.d
        if prod <= 4.5e-3:
            edc = 34.0 * _SIGMA_FIELD * s.sigma / aux
        else:
            edc = 157.4 * _SIGMA_FIELD * prod**0.28 * s.sigma / aux
        edc = min(max(edc, ed_pipe), _FILM_MAX)
        if edc <= 0.05 or abs(edc - ed) <= 1.0e-7:
            break
        ed = edc
        vsg = s.vsg / (1.0 - 2.0 * ed) ** 2
    else:
        edc = 0.5 * (ed + edc)
        vsg = s.vsg / (1.0 - 2.0 * edc) ** 2
    re = RE_FIELD * s.rho_g * vsg * s.d / s.mu_g
    f = moody_friction_factor(re, edc)
    friction = f * s.rho_g * vsg**2 / (2.0 * GC * s.d * 144.0)
    lam = s.lam
    rho_m = s.rho_l * lam + s.rho_g * (1.0 - lam)
    elevation = rho_m * math.sin(s.theta) / 144.0
    return FieldGradient(friction, elevation, 0.0, lam, FlowRegime.ANNULAR)


def _transition(s: FieldState, ls: float, lm: float) -> FieldGradient:
    """Transition flow, Eqs. 23-26.

    Slug part at the slug-boundary gas rate; mist part at the mist-boundary gas rate with
    the gas density scaled to keep the gas mass rate; linear interpolation in N_gv.
    """
    k = s.n_gv / s.vsg  # N_gv per unit v_sg
    slug = _slug(dataclasses.replace(s, vsg=ls / k))
    vsg_m = lm / k
    mist = _mist(dataclasses.replace(s, vsg=vsg_m, rho_g=s.rho_g * s.vsg / vsg_m))
    a = (lm - s.n_gv) / (lm - ls)
    b = 1.0 - a
    return FieldGradient(
        a * slug.friction + b * mist.friction,
        a * slug.elevation + b * mist.elevation,
        0.0,
        a * slug.holdup + b * mist.holdup,
        FlowRegime.TRANSITION,
    )


def _chierici(s: FieldState) -> FieldGradient:
    nv = max(1.071 - 7.35 * s.vm**2 / (G_FT * s.d), 0.18)  # Eqs. 7a-7b
    if s.vsg / s.vm <= nv:
        return _accelerate(griffith_bubble(s, slip=_SLIP), s)
    ngv, nlv = s.n_gv, s.n_lv
    ls = 50.0 + 36.0 * nlv
    lm = float(75.0 + 84.0 * nlv**0.75)
    if ngv < ls:
        g = _slug(s)
    elif ngv <= lm:
        g = _transition(s, ls, lm)
    else:
        g = _mist(s)
    return _accelerate(g, s)


@two_phase
def chierici(state: FlowState) -> GradientResult:
    """Chierici, Ciucci & Sclocchi (1974) correlation [Chierici1974]_.

    Flow patterns after Orkiszewski [Orkiszewski1967]_ (Eqs. 3-7, SI groups):

    * **Bubble-plug** (``q_g/q_t < N_v``, ``N_v = 1.071 - 7.35 v_m²/(g d)`` ≥ 0.18):
      Griffith & Wallis [GriffithWallis1961]_ with a slip velocity of 24 cm/s.
    * **Slug-froth** (``N_gv < 50 + 36 N_lv``): holdup ``H_L = 1 - v_sg/(v_m + v_b)``
      with the Taylor-bubble rise velocity of Griffith & Wallis, extended for
      ``N_ReL > 6000`` by ``C2 = 1/(1 - 0.2 v_m/v_b)`` (Eq. 15). Friction
      ``f ρ_L H_L v_m²/(2 g_c d)`` with the Moody factor at ``N_ReL = ρ_L v_m d/μ_L``.
    * **Mist** (``N_gv > 75 + 84 N_lv^0.75``): no slip; gas-phase friction with the
      liquid-film roughness of the authors' Eqs. 19-21 (after Duns & Ros [DunsRos1963]_,
      with their own constants).
    * **Transition**: linear interpolation in N_gv between the slug gradient at the
      slug-boundary gas rate and the mist gradient at the mist-boundary gas rate with the
      gas density scaled to keep the gas mass rate (Eqs. 23-26).

    The acceleration term of Eq. 2 is included in every pattern. The paper gives no bound
    on the film thickness; rodlift limits ξ/d to 0.25.

    The rise velocity is found as in
    :func:`~rodlift.flow.correlations.orkiszewski.orkiszewski`, from the same chart of C1.

    Warns
    -----
    CorrelationRangeWarning
        Where the Taylor bubble rises at a bubble Reynolds number below 485, below the
        points of the chart of C1 (Griffith & Wallis 1961, Fig. 8): in a viscous liquid
        the bubble hardly rises and the holdup of the slug falls towards the no-slip
        holdup.
    """
    return to_result(_chierici(to_field(state)))
