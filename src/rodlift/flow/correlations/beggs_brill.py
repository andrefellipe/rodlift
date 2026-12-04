"""Beggs & Brill correlation for gas-liquid flow in pipes at any inclination.

References
----------
.. [BeggsBrill1973] Beggs, H.D. and Brill, J.P. (1973). "A study of two-phase flow in
   inclined pipes." *J. Pet. Technol.*, 25(5), 607-617.
.. [BrillBeggs1991] Brill, J.P. and Beggs, H.D. (1991). *Two-Phase Flow in Pipes*,
   6th ed. University of Tulsa.
.. [BrillMukherjee1999] Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in
   Wells*. SPE Monograph 17.
.. [Palmer1975] Palmer, C.M. (1975). *Evaluation of Inclined Pipe Two-Phase Liquid
   Holdup Correlations Using Experimental Data*. M.S. thesis, University of Tulsa.
.. [Payne1979] Payne, G.A., Palmer, C.M., Brill, J.P. and Beggs, H.D. (1979).
   "Evaluation of inclined-pipe, two-phase liquid holdup and pressure-loss correlation
   using experimental data." *J. Pet. Technol.*, 31(9), 1198-1208.
"""

from __future__ import annotations

import math
from typing import Final

from rodlift.flow._field import (
    GC,
    FieldGradient,
    FieldState,
    kinetic_acceleration,
    to_field,
    to_result,
)
from rodlift.flow.correlations._common import two_phase
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["beggs_brill", "beggs_brill_palmer"]

_SEGREGATED, _INTERMITTENT, _DISTRIBUTED, _TRANSITION = 0, 1, 2, 3
_REGIME: Final = {
    _SEGREGATED: FlowRegime.STRATIFIED,
    _INTERMITTENT: FlowRegime.SLUG,
    _DISTRIBUTED: FlowRegime.BUBBLE,
    _TRANSITION: FlowRegime.TRANSITION,
}
# Horizontal holdup: H_L(0) = a λ^b / Fr^c (segregated, intermittent, distributed)
_A: Final = (0.980, 0.845, 1.065)
_B: Final = (0.4846, 0.5351, 0.5824)
_C: Final = (0.0868, 0.0173, 0.0609)
# Inclination factor C = (1-λ) ln(d' λ^e N_lv^f Fr^g): uphill per pattern, then downhill
_D: Final = (0.011, 2.96, 1.0, 4.70)
_E: Final = (-3.768, 0.305, 0.0, -0.3692)
_F: Final = (3.539, -0.4473, 0.0, 0.1244)
_G: Final = (-1.614, 0.0978, 0.0, -0.5056)
_DOWNHILL: Final = 3


def _pattern_1973(lam: float, fr: float) -> tuple[int, float, float]:
    """Original (1973) horizontal map. Returns (pattern, L2, L3); L2/L3 unused."""
    x = math.log(lam)
    l1 = math.exp(-4.62 - 3.757 * x - 0.481 * x**2 - 0.0207 * x**3)
    l2 = math.exp(1.061 - 4.602 * x - 1.609 * x**2 - 0.179 * x**3 + 0.635e-3 * x**5)
    if fr < l1:
        return _SEGREGATED, math.nan, math.nan
    if fr > l2:
        return _DISTRIBUTED, math.nan, math.nan
    return _INTERMITTENT, math.nan, math.nan


def _pattern_revised(lam: float, fr: float) -> tuple[int, float, float]:
    """Revised map with the transition region [BrillBeggs1991]_. Returns (pattern, L2, L3).

    The limits as published (p. 3-58), with ``λ`` the no-slip liquid holdup and ``Fr`` the
    Froude number ``v_m²/(g d)``:

    * segregated: ``λ < 0.01`` and ``Fr < L1``, or ``λ ≥ 0.01`` and ``Fr < L2``;
    * transition: ``λ ≥ 0.01`` and ``L2 ≤ Fr ≤ L3``;
    * intermittent: ``0.01 ≤ λ < 0.4`` and ``L3 < Fr ≤ L1``, or ``λ ≥ 0.4`` and
      ``L3 < Fr ≤ L4``;
    * distributed: ``λ < 0.4`` and ``Fr ≥ L1``, or ``λ ≥ 0.4`` and ``Fr > L4``.

    Segregated flow has no upper limit on ``λ``: a flow slower than ``L2``, which is 0.1
    at ``λ = 0.15`` and less with more liquid, is segregated whatever its liquid content.
    """
    l1 = 316.0 * lam**0.302
    l2 = 0.0009252 * lam**-2.4684
    l3 = 0.10 * lam**-1.4516
    l4 = 0.50 * lam**-6.738
    pattern = _TRANSITION
    if (lam < 0.01 and fr < l1) or (lam >= 0.01 and fr < l2):
        pattern = _SEGREGATED
    if (0.01 <= lam <= 0.4 and l3 < fr <= l1) or (lam >= 0.4 and l3 < fr <= l4):
        pattern = _INTERMITTENT
    if (lam < 0.4 and fr >= l1) or (lam >= 0.4 and fr > l4):
        pattern = _DISTRIBUTED
    return pattern, l2, l3


def _holdup_pattern(s: FieldState, pattern: int, fr: float) -> float:
    """Inclined holdup for a single (non-transition) pattern, ≥ no-slip holdup."""
    lam = s.lam
    hl0 = _A[pattern] * lam ** _B[pattern] / fr ** _C[pattern]
    hl0 = min(max(hl0, lam), 1.0)
    k = _DOWNHILL if s.theta < 0.0 else pattern
    x = math.sin(1.8 * s.theta)
    if x == 0.0:
        psi = 1.0
    else:
        c = (1.0 - lam) * math.log(_D[k] * lam ** _E[k] * s.n_lv ** _F[k] * fr ** _G[k])
        psi = 1.0 + max(c, 0.0) * (x - 0.333 * x**3)
    return float(max(hl0 * psi, lam))


def _beggs_brill(s: FieldState, *, revised: bool, palmer: bool) -> FieldGradient:
    lam = s.lam
    fr = s.froude
    pattern, l2, l3 = _pattern_revised(lam, fr) if revised else _pattern_1973(lam, fr)

    if pattern == _TRANSITION:
        a = (l3 - fr) / (l3 - l2)
        hl = a * _holdup_pattern(s, _SEGREGATED, fr) + (1.0 - a) * _holdup_pattern(
            s, _INTERMITTENT, fr
        )
    else:
        hl = _holdup_pattern(s, pattern, fr)

    if palmer:
        # Uphill and downhill only; horizontal holdup needs no correction [BrillBeggs1991]_.
        if s.theta > 0.0:
            hl = max(hl * 0.924, lam)  # uphill holdup never below the no-slip holdup
        elif s.theta < 0.0:
            hl *= 0.685
    hl = min(hl, 1.0)  # the inclination factor can push the holdup above 1

    rho_s = hl * s.rho_l + (1.0 - hl) * s.rho_g

    # Two-phase friction factor ratio f_tp / f_ns
    y = lam / hl**2
    ln_y = math.log(y)
    if 1.0 < y < 1.2:
        exp_s = math.log(2.2 * y - 1.2)
    else:
        exp_s = ln_y / (-0.0523 + 3.182 * ln_y - 0.8725 * ln_y**2 + 0.01853 * ln_y**4)
    re = s.re_ns
    f_ns = (
        64.0 / re
        if re < 2000.0
        else 1.0 / (2.0 * math.log10(re / (4.5223 * math.log10(re) - 3.8215))) ** 2
    )
    f_tp = f_ns * math.exp(exp_s)

    friction = f_tp * s.rho_ns * s.vm**2 / (2.0 * GC * s.d * 144.0)
    elevation = rho_s * math.sin(s.theta) / 144.0
    ek = rho_s * s.vm * s.vsg / (GC * s.p * 144.0)
    _, accel, capped = kinetic_acceleration(elevation, friction, ek)
    return FieldGradient(friction, elevation, accel, hl, _REGIME[pattern], capped)


@two_phase
def beggs_brill(state: FlowState) -> GradientResult:
    """Beggs & Brill (1973) correlation [BeggsBrill1973]_.

    Holdup from the horizontal flow pattern (segregated, intermittent or distributed,
    original 1973 map) corrected for inclination; two-phase friction factor from the
    no-slip smooth-pipe factor times Beggs & Brill's ratio; acceleration from the
    kinetic-energy group.

    The reported regime is the *horizontal* flow pattern used to select the holdup
    equation: stratified (segregated), slug (intermittent) or bubble (distributed).
    """
    return to_result(_beggs_brill(to_field(state), revised=False, palmer=False))


@two_phase
def beggs_brill_palmer(state: FlowState) -> GradientResult:
    """Beggs & Brill with the revised flow-pattern map and Palmer's holdup factors.

    Uses the revised horizontal map with a transition region [BrillBeggs1991]_ and
    multiplies the holdup by 0.924 for uphill and 0.685 for downhill flow [Palmer1975]_,
    [Payne1979]_; horizontal holdup is not corrected. Otherwise identical to
    :func:`beggs_brill`: the friction factor is normalised with the smooth-pipe one of
    the original method, and the pipe roughness is not used. (Payne et al., as
    [BrillMukherjee1999]_ report them, also recommend the Moody factor at the pipe's
    relative roughness there; that modification is not applied.)
    """
    return to_result(_beggs_brill(to_field(state), revised=True, palmer=True))
