"""Guzhov, Mamayev & Odishariya correlation for gas-liquid flow in pipelines.

References
----------
.. [Guzhov1967] Guzhov, A.I., Mamayev, V.A. and Odishariya, G.E. (1967). "A study of
   transportation in gas-liquid systems." *10th International Gas Union Conference*,
   Hamburg.
.. [BrillBeggs1991] Brill, J.P. and Beggs, H.D. (1991). *Two-Phase Flow in Pipes*,
   6th ed. University of Tulsa.
.. [Carraretto2020] Carraretto, I.M., Colombo, L.P.M., Fasani, D., Guilizzoni, M. and
   Lucchini, A. (2020). "Pressure drop and void fraction in horizontal air-water
   stratified flows with smooth interface at atmospheric pressure." *Fluids*, 5(3), 101.
   doi:10.3390/fluids5030101
"""

from __future__ import annotations

import math
from typing import Final

from rodlift._interp import interp1, interp2
from rodlift._report import report_reading
from rodlift.exceptions import CorrelationDomainError, CorrelationRangeWarning
from rodlift.flow._field import GC, RE_FIELD, FieldGradient, FieldState, to_field, to_result
from rodlift.flow.correlations._common import two_phase
from rodlift.flow.friction import moody_friction_factor
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["guzhov"]

# Friction-factor multiplier F_R versus Froude number and no-slip gas fraction λ_G,
# for Fr < 4 (λ_G <= 0.817) ...
_FR_FROUDE: Final = (0.4, 0.8, 2.0, 4.0)
_FR_LAMBDA_G: Final = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.817)
_FR_ROWS: Final = (  # one row per λ_G, columns = Froude numbers
    (1.000, 1.000, 1.000, 1.000),
    (1.057, 1.047, 1.028, 1.028),
    (1.114, 1.085, 1.071, 1.057),
    (1.200, 1.157, 1.114, 1.100),
    (1.342, 1.242, 1.200, 1.171),
    (1.514, 1.385, 1.314, 1.271),
    (1.828, 1.585, 1.457, 1.400),
    (2.328, 1.928, 1.714, 1.600),
    (3.885, 2.585, 2.200, 1.971),
    (5.000, 2.800, 2.328, 2.028),
)
_FR_TABLE: Final = tuple(tuple(row[i] for row in _FR_ROWS) for i in range(len(_FR_FROUDE)))
# ... and for Fr >= 4
_FR4_LAMBDA_G: Final = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)
_FR4: Final = (1.000, 1.028, 1.057, 1.100, 1.171, 1.271, 1.400, 1.608, 1.971, 2.771, 5.000)

_LAMBDA_G_MAX_LOW_FROUDE: Final = 0.817
"""Largest no-slip gas fraction covered by the chart when Fr < 4."""

_WET_GAS: Final = (
    "Guzhov: stratified flow of a gas with a no-slip liquid fraction of {:.2g}, where the "
    "friction of the method is {:.2g} times that of the gas flowing alone. Its friction "
    "equation has the liquid fraction as a factor, and Brill & Beggs (1991) write that the "
    "method should not be used for gas pipelines"
)
"""What the method says of its stratified flow with little liquid."""


def _guzhov(s: FieldState) -> FieldGradient:
    lam = s.lam
    lam_g = 1.0 - lam
    fr = s.froude
    if fr >= 4.0:
        f_ratio = float(interp1(lam_g, _FR4_LAMBDA_G, _FR4))
    elif lam_g <= _LAMBDA_G_MAX_LOW_FROUDE:
        f_ratio = float(interp2(fr, lam_g, _FR_FROUDE, _FR_LAMBDA_G, _FR_TABLE))
    else:
        msg = (
            f"Guzhov correlation has no solution for no-slip gas fraction {lam_g:.4g} "
            f"> {_LAMBDA_G_MAX_LOW_FROUDE} with Froude number {fr:.4g} < 4"
        )
        raise CorrelationDomainError(msg)

    hl = 1.0 - 0.81 * lam_g * (1.0 - math.exp(-2.2 * math.sqrt(fr)))
    hg = 1.0 - hl
    if hg <= 0.0:
        msg = (
            "Guzhov correlation cannot be evaluated: its holdup leaves no gas in the pipe "
            f"(no-slip gas fraction {lam_g:.3g}); the flow is single-phase liquid"
        )
        raise CorrelationDomainError(msg)
    regime = FlowRegime.STRATIFIED if fr < 0.2 * math.exp(-2.5 * lam_g) / lam else FlowRegime.SLUG

    rho_k = s.rho_l * lam**2 / hl + s.rho_g * lam_g**2 / hg
    re_k = RE_FIELD * rho_k * s.vm * s.d / s.mu_ns
    f_tp = moody_friction_factor(re_k, s.ed) * f_ratio
    if regime == FlowRegime.STRATIFIED:
        rho_n = s.rho_ns
        k = lam * (hg + lam_g * s.rho_g * (lam_g - hg) / rho_n) / hg
        friction = f_tp * rho_n * s.vm**2 * k / (2.0 * GC * s.d)
        if lam_g > _LAMBDA_G_MAX_LOW_FROUDE:
            # The chart has given a value, so Fr is 4 or more, which makes this a flow with
            # less than 0.42 % of liquid. The other stratified flows have 18 % or more.
            re_g = RE_FIELD * s.rho_g * s.vsg * s.d / s.mu_g
            alone = moody_friction_factor(re_g, s.ed) * s.rho_g * s.vsg**2 / (2.0 * GC * s.d)
            report_reading(_WET_GAS, CorrelationRangeWarning, lam, friction / alone)
    else:
        momentum = s.vsl**2 * s.rho_l * hl + s.vsg**2 * s.rho_g * hg
        friction = f_tp * momentum / (2.0 * GC * s.d)
    friction /= 144.0
    elevation = (s.rho_l * hl + s.rho_g * hg) * math.sin(s.theta) / 144.0
    return FieldGradient(friction, elevation, 0.0, hl, regime)


@two_phase
def guzhov(state: FlowState) -> GradientResult:
    """Guzhov et al. (1967) correlation for pipelines [Guzhov1967]_, [BrillBeggs1991]_.

    * **Holdup** ``H_L = 1 - 0.81 λ_G [1 - exp(-2.2 sqrt(Fr))]``, with the mixture
      Froude number ``Fr = v_m²/(g d)`` (also reproduced by [Carraretto2020]_, Table 6).
    * **Flow pattern**: stratified when ``Fr < 0.2 exp(-2.5 λ_G)/λ_L``, otherwise slug.
    * **Friction**: Moody factor at a Reynolds number built with the slip density
      ``ρ_k = ρ_L λ_L²/H_L + ρ_G λ_G²/H_G`` and the no-slip viscosity, times a
      chart multiplier ``F_R(Fr, λ_G)``; the friction gradient then depends on the
      flow pattern.
    * Elevation from the slip density; acceleration neglected.

    The friction of stratified flow has the liquid fraction ``λ_L`` as a factor
    ([BrillBeggs1991]_, Eqs. 4.14 and 4.15): it vanishes with the liquid, where that of the
    gas alone should be left.

    Warns
    -----
    CorrelationRangeWarning
        In stratified flow with ``λ_G > 0.817``, which is a gas with less than 0.42 % of
        liquid. [BrillBeggs1991]_ (p. 4-35) write, of a comparison with measured friction,
        that the method "should not be used for gas pipelines".

    Raises
    ------
    CorrelationDomainError
        When ``λ_G > 0.817`` and ``Fr < 4``, a region not covered by the friction-factor
        chart (the method has no solution there), and when the gas fraction is so small
        that the holdup equation gives 1 (the slip density is then undefined).
    """
    return to_result(_guzhov(to_field(state)))
