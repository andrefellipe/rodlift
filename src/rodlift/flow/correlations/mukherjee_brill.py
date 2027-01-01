"""Mukherjee & Brill correlation for gas-liquid flow in pipes at any inclination.

References
----------
.. [MukherjeeBrill1983] Mukherjee, H. and Brill, J.P. (1983). "Liquid holdup
   correlations for inclined two-phase flow." *J. Pet. Technol.*, 35(5), 1003-1008.
.. [MukherjeeBrill1985a] Mukherjee, H. and Brill, J.P. (1985). "Pressure drop
   correlations for inclined two-phase flow." *J. Energy Resour. Technol.*, 107(4),
   549-554.
.. [MukherjeeBrill1985b] Mukherjee, H. and Brill, J.P. (1985). "Empirical equations to
   predict flow patterns in two-phase inclined flow." *Int. J. Multiphase Flow*,
   11(3), 299-315.
.. [BrillMukherjee1999] Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in
   Wells*. SPE Monograph Vol. 17, Richardson, TX.
.. [BrillBeggs1991] Brill, J.P. and Beggs, H.D. (1991). *Two-Phase Flow in Pipes*,
   6th ed. University of Tulsa.
"""

from __future__ import annotations

import math
from typing import Final

from rodlift._interp import interp1
from rodlift._report import report_reading
from rodlift.exceptions import CorrelationDomainError, CorrelationRangeWarning
from rodlift.flow._field import (
    GC,
    RE_FIELD,
    FieldGradient,
    FieldState,
    kinetic_acceleration,
    to_field,
    to_result,
)
from rodlift.flow.correlations._common import two_phase
from rodlift.flow.friction import moody_friction_factor
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["mukherjee_brill"]

# Holdup coefficients C1..C6: H_L = exp[(C1 + C2 sinθ + C3 sin²θ + C4 N_L²) N_gv^C5 / N_lv^C6]
# (Eq. 10 and Table 1 of [MukherjeeBrill1985a]: "uphill and horizontal flow", and downhill
# flow, "stratified" and "other")
_C_UPHILL: Final = (-0.380113, 0.129875, -0.119788, 2.343227, 0.475686, 0.288657)
_C_DOWN_STRATIFIED: Final = (-1.330282, 4.808139, 4.171584, 56.262268, 0.079951, 0.504887)
_C_DOWN_OTHER: Final = (-0.516644, 0.789805, 0.551627, 15.519214, 0.371771, 0.393952)

# Annular-mist friction-factor ratio f_R versus log10(H_R), H_R = λ_L / H_L: Table 2 of
# [MukherjeeBrill1985a], which has H_R from 0.01 to 10. The first node keeps the ratio at
# the 1.00 of the table's first row below it.
_LOG_HR: Final = (-3.0, -2.0, -0.699, -0.5229, -0.3979, -0.301, -0.1549, 0.0, 1.0)
_F_R: Final = (1.0, 1.0, 0.98, 1.2, 1.25, 1.30, 1.25, 1.0, 1.0)

_THIRTY_DEG: Final = math.radians(30.0)

# The liquid viscosity number of the more viscous of the two liquids of the tests, a lube
# oil, at 60 °F: the one temperature at which the paper gives the properties of its liquids
# (p. 549 of [MukherjeeBrill1985a]), 29 cp, 53 lbm/ft³ and 35 dyn/cm. The group is written
# as `FieldState.n_l` has it, so that the lube oil itself has this number to the last bit.
_N_L_LUBE_OIL: Final = 0.15726 * 29.0 * (1.0 / (53.0 * 35.0**3)) ** 0.25

# What is said of a liquid that is more viscous than that. The two numbers at its end are
# the lowest and the highest N_L at which the bracket of Eq. 10 reaches zero.
_VISCOUS: Final = (
    "Mukherjee & Brill: liquid viscosity number N_L = {:.3g} is above 0.117, that of the "
    "lube oil of the paper's tests at 60 °F. The holdup of the method rises with N_L "
    "whatever the gas rate, and its equation has no holdup from an N_L of 0.15 to 0.40, "
    "by the inclination and the flow pattern"
)


def _transition(exponent: float, s: FieldState) -> float:
    """``10**exponent`` for a flow-pattern transition; a domain error if it overflows.

    The transition equations are powers of ten of polynomials in the dimensionless
    groups. Far outside the data (for example N_L above about 80, a very viscous cold
    oil) they exceed the largest floating-point number.
    """
    try:
        return float(10.0**exponent)
    except OverflowError:
        msg = (
            "Mukherjee-Brill flow-pattern transition cannot be evaluated: the liquid "
            f"viscosity number N_L = {s.n_l:.3g}, liquid velocity number N_Lv = "
            f"{s.n_lv:.3g} or gas velocity number N_gv = {s.n_gv:.3g} is far outside "
            "the range of the correlation"
        )
        raise CorrelationDomainError(msg) from None


def _regime(s: FieldState) -> FlowRegime:
    """Flow pattern from the four transition equations of the method.

    Eqs. 6 to 9 of [MukherjeeBrill1985a]_, from [MukherjeeBrill1985b]_, asked in the order
    of the flow chart of [BrillMukherjee1999]_ (Fig. 4.19).
    """
    sin_t = math.sin(s.theta)
    n_l, n_lv, n_gv = s.n_l, s.n_lv, s.n_gv
    log_lv, log_gv = math.log10(n_lv), math.log10(n_gv)
    # Eq. 7: slug to annular mist, at any inclination
    n_gv_sm = _transition(1.401 - 2.694 * n_l + 0.521 * n_lv**0.329, s)
    # Eq. 9: the boundary of stratified flow, downhill and horizontal
    n_lv_st = _transition(
        0.321 - 0.017 * n_gv - 4.267 * sin_t - 2.972 * n_l - 0.033 * log_gv**2 - 3.925 * sin_t**2,
        s,
    )
    # Eq. 8: bubble to slug, downhill and horizontal
    n_gv_bs = _transition(
        0.431 + 1.132 * sin_t - 3.003 * n_l - 1.138 * log_lv * sin_t - 0.429 * log_lv**2 * sin_t,
        s,
    )
    # Eq. 6: bubble to slug, uphill
    n_lv_bs = _transition(log_gv + 0.940 + 0.074 * sin_t - 0.855 * sin_t**2 + 3.695 * n_l, s)

    if n_gv >= n_gv_sm:
        return FlowRegime.ANNULAR
    if s.theta > 0.0:
        return FlowRegime.BUBBLE if n_lv > n_lv_bs else FlowRegime.SLUG
    if abs(s.theta) > _THIRTY_DEG:
        if n_gv < n_gv_bs:
            return FlowRegime.BUBBLE
        return FlowRegime.SLUG if n_lv > n_lv_st else FlowRegime.STRATIFIED
    if n_lv < n_lv_st:
        return FlowRegime.STRATIFIED
    return FlowRegime.SLUG if n_gv > n_gv_bs else FlowRegime.BUBBLE


def _holdup(s: FieldState, regime: FlowRegime) -> float:
    """Liquid holdup of Eq. 10, not below the no-slip holdup for θ ≥ 0.

    Eq. 10 and Table 1 of [MukherjeeBrill1985a]_, from [MukherjeeBrill1983]_. The paper
    gives no limits. The lower one is that of the program of the method, which
    [BrillBeggs1991]_ print (Appendix A.1, p. A-18i); the program has no upper one.

    The bracket of the equation rises with the square of ``N_L`` and is not negative from
    an ``N_L`` of 0.15 to 0.40, by the inclination and the set of coefficients. From there
    the equation gives a pipe full of liquid, or more than full, whatever the gas rate:
    it has no holdup, and that is a `CorrelationDomainError`. Below it, a liquid with a
    larger ``N_L`` than the lube oil of the paper's tests at 60 °F is warned of.
    """
    if s.theta >= 0.0:  # "uphill and horizontal flow"
        c = _C_UPHILL
    elif regime == FlowRegime.STRATIFIED:
        c = _C_DOWN_STRATIFIED
    else:
        c = _C_DOWN_OTHER
    sin_t = math.sin(s.theta)
    c1, c2, c3, c4, c5, c6 = c
    # The bracket of Eq. 10 without its N_L term is negative at every inclination, in the
    # three sets, and C4 is positive: the bracket has one zero in N_L.
    thin = c1 + c2 * sin_t + c3 * sin_t**2
    bracket = thin + c4 * s.n_l**2
    if bracket >= 0.0:
        msg = (
            "Mukherjee-Brill holdup equation has no holdup at a liquid viscosity number "
            f"N_L of {s.n_l:.3g}: from an N_L of {math.sqrt(-thin / c4):.3g}, at this "
            "inclination and in this flow pattern, its exponent is not negative and the "
            "pipe is full of liquid whatever the gas rate"
        )
        raise CorrelationDomainError(msg)
    if s.n_l > _N_L_LUBE_OIL:
        report_reading(_VISCOUS, CorrelationRangeWarning, s.n_l)
    hl = math.exp(bracket * s.n_gv**c5 / s.n_lv**c6)
    return max(hl, s.lam) if s.theta >= 0.0 else hl


def _vanishing_holdup(s: FieldState, hl: float) -> CorrelationDomainError:
    """Error for a holdup that underflows to zero (vanishing liquid rates, downhill)."""
    msg = (
        f"Mukherjee-Brill holdup vanishes (H_L = {hl:.3g}; liquid velocity number "
        f"N_Lv = {s.n_lv:.3g} is outside the range of the correlation)"
    )
    return CorrelationDomainError(msg)


def _wetted_angle(hl: float) -> float:
    """Angle δ subtended by the liquid chord: (δ - sin δ) / 2π = H_L (bisection)."""
    target = 2.0 * math.pi * hl
    lo, hi = 0.0, 2.0 * math.pi
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if mid in (lo, hi):
            break
        if mid - math.sin(mid) < target:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _stratified(s: FieldState, hl: float) -> FieldGradient:
    """Stratified flow: the sum of the momentum balances of the two layers.

    Eq. 17 of [MukherjeeBrill1985a]_, with the geometry of its Eqs. 18 to 25 and the wall
    shear of its Eqs. 26 and 27 as printed, ``f ρ v²/(2 g_c)`` with the Moody factor. The
    paper chose the balance of the gas (Eq. 15) for its own calculations.
    """
    if hl >= 1.0:  # Eq. 10 is below 1 where it has a holdup: one that rounds to 1
        msg = "Mukherjee-Brill stratified flow has no gas layer at a holdup of 1"
        raise CorrelationDomainError(msg)
    d = s.d
    delta = _wetted_angle(hl)
    area = math.pi * d**2 / 4.0
    a_l = area * hl
    a_g = area - a_l
    sd = math.sin(delta)
    if delta - sd <= 0.0:  # a liquid layer too thin to have a hydraulic diameter
        raise _vanishing_holdup(s, hl)
    d_hl = d * (delta - sd) / (delta + 2.0 * math.sin(delta / 2.0))
    d_hg = (
        d * (2.0 * math.pi - (delta - sd)) / (2.0 * math.pi - delta + 2.0 * math.sin(delta / 2.0))
    )
    perimeter = math.pi * d
    p_g = (1.0 - delta / (2.0 * math.pi)) * perimeter
    p_l = perimeter - p_g
    v_g = s.vsg / (1.0 - hl)
    v_l = s.vsl / hl
    f_g = moody_friction_factor(RE_FIELD * d_hg * v_g * s.rho_g / s.mu_g, s.ed)
    f_l = moody_friction_factor(RE_FIELD * d_hl * v_l * s.rho_l / s.mu_l, s.ed)
    tau_g = f_g * v_g**2 * s.rho_g / (2.0 * GC)
    tau_l = f_l * v_l**2 * s.rho_l / (2.0 * GC)
    friction = (tau_l * p_l + tau_g * p_g) / area / 144.0
    elevation = (s.rho_l * a_l + s.rho_g * a_g) * math.sin(s.theta) / area / 144.0
    return FieldGradient(friction, elevation, 0.0, hl, FlowRegime.STRATIFIED)


def _mukherjee_brill(s: FieldState) -> FieldGradient:
    regime = _regime(s)
    hl = _holdup(s, regime)
    if hl <= 0.0:
        raise _vanishing_holdup(s, hl)
    if regime == FlowRegime.STRATIFIED:
        return _stratified(s, hl)

    rho_s = s.rho_l * hl + s.rho_g * (1.0 - hl)
    f = moody_friction_factor(s.re_ns, s.ed)
    if regime == FlowRegime.ANNULAR:
        f_r = float(interp1(math.log10(s.lam / hl), _LOG_HR, _F_R))
        friction = f_r * f * s.vm**2 * s.rho_ns / (2.0 * GC * s.d) / 144.0
    else:
        friction = f * s.vm**2 * rho_s / (2.0 * GC * s.d) / 144.0
    elevation = rho_s * math.sin(s.theta) / 144.0
    ek = rho_s * s.vm * s.vsg / (GC * s.p * 144.0)
    _, accel, capped = kinetic_acceleration(elevation, friction, ek)
    return FieldGradient(friction, elevation, accel, hl, regime, capped)


@two_phase
def mukherjee_brill(state: FlowState) -> GradientResult:
    """Mukherjee & Brill (1985) correlation for any inclination [MukherjeeBrill1985a]_.

    * **Flow pattern** from the four empirical transition equations of the paper (its
      Eqs. 6 to 9, from [MukherjeeBrill1985b]_), asked in the order of the flow chart of
      [BrillMukherjee1999]_ (Fig. 4.19): annular-mist (any inclination), bubble or slug
      for upward flow, and bubble, slug or stratified for horizontal and downward flow.
    * **Holdup** ``H_L = exp[(C1 + C2 sinθ + C3 sin²θ + C4 N_L²) N_gv^C5 / N_lv^C6]``
      (Eq. 10) with the coefficient sets of Table 1, from [MukherjeeBrill1983]_: one for
      uphill and horizontal flow, one for downhill stratified flow and one for the other
      downhill flow patterns. Horizontal flow (θ = 0) has the holdup of the uphill set
      and the flow patterns of downhill flow. For θ ≥ 0 the holdup is at least the
      no-slip holdup, as in the program of the method, which [BrillBeggs1991]_ print
      (Appendix A.1); the paper gives no limits. The bracket of the equation rises with
      the square of the liquid viscosity number ``N_L``, whatever the gas rate, and
      where it is not negative the equation has no holdup (see *Raises*). The more
      viscous of the two liquids of the paper's tests, a lube oil, has an ``N_L`` of
      0.117 at 60 °F, the one temperature at which the paper gives its properties:
      with a larger ``N_L`` the method is warned of, and it gives more and more liquid
      than other methods as ``N_L`` grows (see *Scope*).
    * **Bubble and slug flow**: friction ``f ρ_s v_m²/(2d)`` with the Moody factor at the
      no-slip Reynolds number (Eq. 14). **Annular-mist flow**: friction
      ``f_R f ρ_n v_m²/(2d)``, with the friction ratio ``f_R`` of Table 2 against
      ``H_R = λ_L/H_L``, interpolated on ``log H_R`` and 1 beyond the table. In both
      cases ``dp/dL = (elevation + friction)/(1 - E_k)``, ``E_k = ρ_s v_m v_sg / p``
      (Eq. 1).
    * **Stratified flow**: the sum of the momentum balances of the liquid and the gas
      layers (Eq. 17), in which the shear between them cancels, with the wall shear of
      each layer from its hydraulic diameter and wetted perimeter (Eqs. 18 to 27); no
      acceleration. The paper gives the sum for large pipes and for a shear between
      the layers that is not known, and chose the balance of the gas (Eq. 15) for its
      own calculations, of tests in a pipe of 1.5 in.: rodlift has the sum for every
      diameter. The wall shear is as printed, ``f ρ v²/2`` with the Moody factor,
      which is four times that of single-phase flow. The two decide the result of a
      steep descent: the *Verification* page has an example under *Modelling choices*.
      In the sum the liquid runs at its superficial velocity over the holdup. With
      little liquid in a descending pipe the holdup of Eq. 10 is very small, and the
      velocity of the layer and its friction are then not physical; no warning is
      issued (see *Scope*).

    See [BrillMukherjee1999]_ for a complete description (pp. 44 to 46), with a worked
    example of vertical flow.

    Raises
    ------
    CorrelationDomainError
        Where the bracket of the holdup equation is not negative, in every flow
        pattern: from an ``N_L`` of 0.397 in a vertical pipe and 0.403 in a level one
        (0.384 at the least, at 33° from the horizontal), and in a descending pipe
        from 0.15 to 0.22 in stratified flow and from 0.18 to 0.23 in the other flow
        patterns. For an oil of 900 kg/m³ with 30 mN/m, 0.397 is 89 mPa·s. Also when
        the holdup correlation underflows to 0 (vanishing liquid rates in horizontal or
        downward flow); and when a flow-pattern transition equation, a power of ten of
        the dimensionless groups, exceeds the largest floating-point number (``N_L``
        above about 80).

    Warns
    -----
    CorrelationRangeWarning
        With a liquid viscosity number above 0.117, that of the lube oil of the paper's
        tests at 60 °F (26 mPa·s for an oil of 900 kg/m³ with 30 mN/m), with the
        ``N_L`` of the flow.
    """
    return to_result(_mukherjee_brill(to_field(state)))
