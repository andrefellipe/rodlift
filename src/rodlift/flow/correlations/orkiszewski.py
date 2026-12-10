"""Orkiszewski correlation for vertical two-phase flow.

The flow pattern is selected from the bubble-slug boundary of Griffith & Wallis and the
slug-transition-mist boundaries of Duns & Ros. Bubble flow follows Griffith & Wallis,
slug flow uses Orkiszewski's liquid distribution coefficient, and mist flow follows Duns
& Ros. In the transition region the slug and mist gradients are linearly interpolated.

References
----------
.. [Orkiszewski1967] Orkiszewski, J. (1967). "Predicting two-phase pressure drops in
   vertical pipe." *J. Pet. Technol.*, 19(6), 829-838.
.. [GriffithWallis1961] Griffith, P. and Wallis, G.B. (1961). "Two-phase slug flow."
   *J. Heat Transfer*, 83(3), 307-318.
.. [DunsRos1963] Duns, H. Jr. and Ros, N.C.J. (1963). "Vertical flow of gas and liquid
   mixtures in wells." *Proc. 6th World Petroleum Congress*, Frankfurt, 451-465.
.. [BrillMukherjee1999] Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in
   Wells*. SPE Monograph 17, Society of Petroleum Engineers.
"""

from __future__ import annotations

import dataclasses
import math
from typing import Final, Literal

from rodlift._interp import interp1, interp2
from rodlift._report import report
from rodlift.exceptions import ConvergenceWarning, CorrelationRangeWarning
from rodlift.flow._field import (
    G_FT,
    GC,
    RE_FIELD,
    FieldGradient,
    FieldState,
    to_field,
    to_result,
)
from rodlift.flow.correlations._common import (
    duns_ros_mist,
    griffith_bubble,
    require_lighter_gas,
    two_phase,
)
from rodlift.flow.friction import moody_friction_factor
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["orkiszewski", "orkiszewski_modified"]

# Griffith & Wallis bubble-rise coefficient C1 versus N_Reb / 10^4 (digitised chart).
_C1_REB: Final = (
    0.16635e-04, 0.17876e-01, 0.48479e-01, 0.71696e-01, 0.10424, 0.13790,
    0.17142, 0.20974, 0.25896, 0.31614, 0.36212, 0.45400,
)  # fmt: skip
_C1: Final = (
    0.81688e-03, 0.99574e-01, 0.20153, 0.25206, 0.29355, 0.31215,
    0.32423, 0.33791, 0.34254, 0.34877, 0.34934, 0.35000,
)  # fmt: skip
# Coefficient C2 versus liquid Reynolds number N_ReL (rows) and N_Reb (columns).
_C2_REL: Final = (0.0, 500.0, 1000.0, 1500.0, 2000.0, 2500.0, 3000.0, 3500.0, 4000.0,
                  4500.0, 5000.0, 5500.0, 6000.0)  # fmt: skip
_C2_REB: Final = (3000.0, 4000.0, 5000.0, 6000.0, 7000.0, 8000.0)
_C2: Final = (
    (1.0000, 1.0000, 1.0000, 1.0000, 1.0000, 1.0000),
    (1.1126, 1.0436, 1.0272, 1.0222, 1.0180, 1.0164),
    (1.2211, 1.0884, 1.0540, 1.0427, 1.0345, 1.0311),
    (1.3162, 1.1304, 1.0840, 1.0635, 1.0514, 1.0465),
    (1.3922, 1.1724, 1.1062, 1.0843, 1.0682, 1.0618),
    (1.4515, 1.2132, 1.1312, 1.1045, 1.0844, 1.0766),
    (1.4953, 1.2541, 1.1562, 1.1248, 1.1006, 1.0915),
    (1.5407, 1.2952, 1.1811, 1.1444, 1.1164, 1.1054),
    (1.5742, 1.3327, 1.2060, 1.1641, 1.1321, 1.1193),
    (1.6021, 1.3697, 1.2294, 1.1827, 1.1473, 1.1318),
    (1.6261, 1.4063, 1.2527, 1.2013, 1.1625, 1.1443),
    (1.6480, 1.4409, 1.2750, 1.2190, 1.1766, 1.1556),
    (1.6700, 1.4755, 1.2973, 1.2366, 1.1907, 1.1668),
)
_RATIO_TOL: Final = 0.01
_MAX_ITER: Final = 20

_BELOW_NO_SLIP: Final = (
    "Orkiszewski: the slug density is below the no-slip density in this flow, so the "
    "liquid would move faster than the gas; the method is kept as published, and "
    "orkiszewski_modified takes the no-slip density there (Brill & Mukherjee 1999)"
)
_BELOW_GAS: Final = (
    "Orkiszewski: the slug density is below the density of the gas in this flow; it is "
    "held at that of the gas and the friction at zero where it would be negative, and "
    "orkiszewski_modified takes the no-slip density there (Brill & Mukherjee 1999)"
)
_ABOVE_LIQUID: Final = (
    "Orkiszewski: the slug density is above the density of the liquid in this flow, a "
    "holdup above 1; it is held at that of the liquid"
)


def _bubble_rise_velocity(s: FieldState, extension: Literal["orkiszewski", "chierici"]) -> float:
    """Taylor-bubble rise velocity v_b in slug flow, ft/s (internal, shared).

    ``v_b = C1 C2 sqrt(g d)`` with C1 and C2 from the Griffith & Wallis charts
    [GriffithWallis1961]_, solved by successive substitution because C1 and C2 depend on
    the bubble Reynolds number ``N_Reb = ρ_L v_b d / μ_L``. The C2 chart ends at
    ``N_ReL = 6000``; above it Orkiszewski's equations [Orkiszewski1967]_ or Chierici et
    al.'s extension of C2 are used, as selected by ``extension``.
    """
    a = math.sqrt(G_FT * s.d)
    rel = RE_FIELD * s.rho_l * s.d * s.vm / s.mu_l
    vb = 0.35 * a
    for it in range(1, _MAX_ITER + 1):
        reb = RE_FIELD * s.rho_l * vb * s.d / s.mu_l
        rebp = reb / 1.0e4
        c1 = float(interp1(rebp, _C1_REB, _C1)) if rebp <= _C1_REB[-1] else 0.35
        reb_c = min(max(reb, 3000.0), 8000.0)
        if rel < 6000.0:
            c2 = float(interp2(rel, reb_c, _C2_REL, _C2_REB, _C2))
            vbc = c1 * c2 * a
        elif extension == "chierici":
            # C2 = 1/(1 - 0.2 v_m/v_b)  =>  v_b = 0.2 v_m + C1 sqrt(g d)
            vbc = 0.2 * s.vm + c1 * a
        elif reb <= 3000.0:
            vbc = (0.546 + 8.74e-6 * rel) * a
        elif reb > 8000.0:
            vbc = (0.350 + 8.74e-6 * rel) * a
        else:
            vbi = (0.251 + 8.74e-6 * rel) * a
            vbc = 0.5 * (vbi + math.sqrt(vbi**2 + 13.59 * s.mu_l / (s.rho_l * math.sqrt(s.d))))
        if abs(vb / vbc - 1.0) <= _RATIO_TOL:
            return vbc
        vb = 0.5 * (vbc + vb)
        if it == _MAX_ITER:
            report(
                "bubble-rise velocity did not converge; using the last average",
                ConvergenceWarning,
            )
    return vb


def _distribution_coefficient(s: FieldState, *, modified: bool = False) -> float:
    """Orkiszewski's liquid distribution coefficient Γ (before the lower bounds).

    The continuous liquid phase is the one with the larger superficial velocity. With
    ``modified`` the equations for v_m > 10 ft/s are those of Brill & Mukherjee
    (1999), Eqs. 4.80-4.82, which meet the v_m < 10 ft/s equations at 10 ft/s.
    """
    d, vm = s.d, s.vm
    water = s.vsw >= s.vso
    if vm <= 10.0:
        if water:
            return (
                0.013 * math.log10(s.mu_l) / float(d**1.38)
                - 0.681
                + 0.232 * math.log10(vm)
                - 0.428 * math.log10(d)
            )
        return (
            0.0127 * math.log10(s.mu_l + 1.0) / float(d**1.415)
            - 0.284
            + 0.167 * math.log10(vm)
            + 0.113 * math.log10(d)
        )
    if modified:
        if water:
            return (
                0.013 * math.log10(s.mu_l) / float(d**1.38)
                - 0.287
                - 0.162 * math.log10(vm)
                - 0.428 * math.log10(d)
            )
        mu1 = math.log10(s.mu_l + 1.0)
        c = 0.01 * mu1 / float(d**1.571) + 0.397 + 0.63 * math.log10(d)
        return (
            0.0127 * mu1 / float(d**1.415)
            - 0.117
            + 0.113 * math.log10(d)
            + c * (1.0 - math.log10(vm))
        )
    if water:
        return (
            0.045 * math.log10(s.mu_l) / float(d**0.799)
            - 0.709
            - 0.162 * math.log10(vm)
            - 0.888 * math.log10(d)
        )
    mu1 = math.log10(s.mu_l + 1.0)
    return (
        0.0274 * mu1 / float(d**1.371)
        + 0.161
        + 0.569 * math.log10(d)
        - math.log10(vm) * (0.01 * mu1 / float(d**1.571) + 0.397 + 0.63 * math.log10(d))
    )


def _slug(s: FieldState, *, modified: bool = False) -> FieldGradient:
    require_lighter_gas(s, "Orkiszewski slug flow")
    vb = _bubble_rise_velocity(s, "orkiszewski")
    vm = s.vm
    gamma = _distribution_coefficient(s, modified=modified)
    if vm <= 10.0:
        gamma = max(gamma, -0.065 * vm)
    rho0 = (s.rho_l * (s.vsl + vb) + s.rho_g * s.vsg) / (vm + vb)
    rho_s = rho0 + s.rho_l * gamma
    if vm > 10.0:
        gamma_min = -vb / (vm + vb) * (1.0 - rho_s / s.rho_l)
        if gamma < gamma_min:
            gamma = gamma_min
            rho_s = rho0 + s.rho_l * gamma
    # The published lower bounds on Γ do not keep the slug density between the no-slip
    # density and that of the liquid. Below the no-slip density the modified method takes
    # the no-slip one (below); the original says so, and is held at the density of the gas
    # (and the friction at zero, which is negative only below it). Above the density of the
    # liquid both are held at it.
    if rho_s > s.rho_l:
        report(_ABOVE_LIQUID, CorrelationRangeWarning)
    elif not modified and rho_s < s.rho_g:
        report(_BELOW_GAS, CorrelationRangeWarning)
    elif not modified and rho_s < s.rho_ns:
        report(_BELOW_NO_SLIP, CorrelationRangeWarning)
    rho_s = min(max(rho_s, s.rho_g), s.rho_l)
    hl = (rho_s - s.rho_g) / (s.rho_l - s.rho_g)
    elevation = rho_s * math.sin(s.theta) / 144.0
    rel = RE_FIELD * s.rho_l * s.d * vm / s.mu_l
    f = moody_friction_factor(rel, s.ed)
    friction = max(
        f * s.rho_l * vm**2 / (2.0 * GC * s.d) * ((s.vsl + vb) / (vm + vb) + gamma) / 144.0, 0.0
    )
    if modified and rho_s < s.rho_ns:
        # Brill & Mukherjee (1999), Eqs. 4.83-4.84: no-slip density and friction.
        f = moody_friction_factor(s.re_ns, s.ed)
        friction = f * s.rho_ns * vm**2 / (2.0 * GC * s.d * 144.0)
        elevation = s.rho_ns * math.sin(s.theta) / 144.0
        hl = s.lam
    return FieldGradient(friction, elevation, 0.0, hl, FlowRegime.SLUG)


def _interpolate_transition(
    slug: FieldGradient, mist: FieldGradient, weight: float
) -> FieldGradient:
    """Linear interpolation ``weight * slug + (1 - weight) * mist`` (internal, shared)."""
    w = weight
    return FieldGradient(
        w * slug.friction + (1.0 - w) * mist.friction,
        w * slug.elevation + (1.0 - w) * mist.elevation,
        w * slug.acceleration + (1.0 - w) * mist.acceleration,
        w * slug.holdup + (1.0 - w) * mist.holdup,
        FlowRegime.TRANSITION,
        slug.critical_flow or mist.critical_flow,
    )


def _orkiszewski(s: FieldState, *, modified: bool = False) -> FieldGradient:
    vm = s.vm
    lb = max(1.071 - 0.2218 * vm**2 / s.d, 0.13)
    ngv, nlv = s.n_gv, s.n_lv
    ls = 50.0 + 36.0 * nlv
    lm = float(75.0 + 84.0 * nlv**0.75)
    if ngv > lm:
        return duns_ros_mist(s)
    if ngv > ls:
        slug = _slug(s, modified=modified)
        # Mist gradient with the gas density scaled to the mist boundary [DunsRos1963]_.
        mist = duns_ros_mist(dataclasses.replace(s, rho_g=s.rho_g * ngv / lm))
        return _interpolate_transition(slug, mist, (lm - ngv) / (lm - ls))
    if s.vsg / vm <= lb:
        return griffith_bubble(s)
    return _slug(s, modified=modified)


@two_phase
def orkiszewski(state: FlowState) -> GradientResult:
    """Orkiszewski (1967) correlation for vertical upward flow [Orkiszewski1967]_.

    Flow patterns:

    * **Bubble** (``v_sg/v_m <= L_B``, ``L_B = 1.071 - 0.2218 v_m²/d`` ≥ 0.13, v in ft/s,
      d in ft): Griffith & Wallis with a 0.8 ft/s slip velocity [GriffithWallis1961]_.
    * **Slug** (``N_gv <= 50 + 36 N_lv``): mixture density and friction with the
      Taylor-bubble rise velocity of Griffith & Wallis and Orkiszewski's liquid
      distribution coefficient Γ (the continuous liquid phase is the one with the larger
      superficial velocity), with the published lower bounds on Γ.
    * **Mist** (``N_gv > 75 + 84 N_lv^0.75``): Duns & Ros [DunsRos1963]_.
    * **Transition**: linear interpolation in N_gv between the slug and mist gradients;
      the mist gradient uses the gas density scaled by ``N_gv / L_M`` as recommended by
      Duns & Ros.

    The acceleration term is neglected except in mist flow. The holdup reported in slug
    flow is the one equivalent to the slug mixture density. Formulas as summarised by
    Brill & Mukherjee [BrillMukherjee1999]_.

    The lower bounds on Γ (``Γ ≥ −0.065 v_m`` up to 10 ft/s, and
    ``Γ ≥ −v_b/(v_m + v_b) (1 − ρ_s/ρ_L)`` above, evaluated once with the ``ρ_s`` of the
    unbounded Γ) do not keep the slug density at or above the no-slip density, at any
    mixture velocity. Below it the method is kept as published and warns;
    :func:`orkiszewski_modified` takes the no-slip density there. Below the density of the
    gas the slug density is held at it, and the friction, which is negative only there, at
    zero. Above the density of the liquid, which a large positive Γ gives with viscous
    liquids, the slug density is held at that of the liquid (a holdup of 1).

    Warns
    -----
    CorrelationRangeWarning
        Where the slug density is below the no-slip density, below the density of the gas
        or above the density of the liquid, once for each.

    Raises
    ------
    CorrelationDomainError
        If the gas is not lighter than the liquid, in slug flow (the holdup divides by
        ``ρ_L − ρ_g``).
    """
    return to_result(_orkiszewski(to_field(state)))


@two_phase
def orkiszewski_modified(state: FlowState) -> GradientResult:
    """Orkiszewski correlation with continuous liquid distribution coefficients.

    Identical to :func:`orkiszewski` except in slug flow, following the modification
    given by Brill & Mukherjee [BrillMukherjee1999]_ (Eqs. 4.80-4.84):

    * for v_m > 10 ft/s, Γ keeps the slopes of Orkiszewski's equations but its
      intercepts are changed so that it is continuous with the v_m < 10 ft/s equations,
      which removes the pressure-gradient discontinuity at 10 ft/s
      (water continuous: ``0.013 log μ_L/d^1.38 − 0.287 − 0.162 log v_m − 0.428 log d``;
      oil continuous: ``0.0127 log(μ_L+1)/d^1.415 − 0.117 + 0.113 log d + C (1 − log v_m)``
      with ``C = 0.01 log(μ_L+1)/d^1.571 + 0.397 + 0.63 log d``);
    * if the slug mixture density falls below the no-slip density, the no-slip density
      is used, with friction ``f ρ_n v_m²/(2d)`` and the no-slip Reynolds number.

    Units in the formulas: μ in cP, d in ft, v in ft/s.

    Warns
    -----
    CorrelationRangeWarning
        Where the slug density is above the density of the liquid; it is held at it, as
        in :func:`orkiszewski`.

    Raises
    ------
    CorrelationDomainError
        If the gas is not lighter than the liquid, in slug flow (the holdup divides by
        ``ρ_L − ρ_g``).
    """
    return to_result(_orkiszewski(to_field(state), modified=True))
