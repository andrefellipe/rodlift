"""Beggs & Brill correlation for gas-liquid flow in pipes at any inclination.

References
----------
.. [BeggsBrill1973] Beggs, H.D. and Brill, J.P. (1973). "A study of two-phase flow in
   inclined pipes." *J. Pet. Technol.*, 25(5), 607-617.
.. [BrillBeggs1991] Brill, J.P. and Beggs, H.D. (1991). *Two-Phase Flow in Pipes*,
   6th ed. University of Tulsa.
.. [BrillMukherjee1999] Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in
   Wells*. SPE Monograph Vol. 17, Richardson, TX.
.. [Palmer1975] Palmer, C.M. (1975). *Evaluation of Inclined Pipe Two-Phase Liquid
   Holdup Correlations Using Experimental Data*. M.S. thesis, University of Tulsa.
.. [Payne1979] Payne, G.A., Palmer, C.M., Brill, J.P. and Beggs, H.D. (1979).
   "Evaluation of inclined-pipe, two-phase liquid holdup and pressure-loss correlation
   using experimental data." *J. Pet. Technol.*, 31(9), 1198-1208.
"""

from __future__ import annotations

import math
from typing import Final

from rodlift._report import report
from rodlift.exceptions import CorrelationRangeWarning
from rodlift.flow._field import (
    GC,
    FieldGradient,
    FieldState,
    kinetic_acceleration,
    to_field,
    to_result,
)
from rodlift.flow.correlations._common import two_phase
from rodlift.flow.friction import moody_friction_factor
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
# The same text for every state, so that a traverse says it once.
_NO_HOLDUP: Final = (
    "Beggs & Brill: the inclination factor of the method leaves no liquid holdup in this "
    "descending flow (little liquid at a low Froude number); the holdup is taken as zero"
)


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
    """Holdup of the inclined pipe for a single (non-transition) pattern, ``H_L(0) ψ``.

    With the two limits of the method ([BrillBeggs1991]_, Eqs. 3.80 to 3.84;
    [BrillMukherjee1999]_, Eqs. 4.114 to 4.117): the horizontal holdup ``H_L(0)`` is not
    below the no-slip holdup, and ``C ≥ 0`` in the inclination factor
    ``ψ = 1 + C [sin(1.8θ) − 0.333 sin³(1.8θ)]``.

    Uphill the bracket is positive and ``ψ ≥ 1``: the holdup is not below the no-slip
    one. Downhill it is negative and ``ψ < 1``: the holdup is below the horizontal one,
    lowest about 50° below the horizontal, and it may be below the no-slip holdup, as
    it was in the tests of the method ([BrillMukherjee1999]_, Fig. 4.18). With little
    liquid at a low Froude number ``C`` is large and ``ψ`` is zero or negative: the
    formula leaves no liquid in the pipe, and the holdup returned is zero (in the same
    figure the holdup measured with 1 % of liquid is next to zero from 35 to 55° below
    the horizontal).
    """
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
    return float(max(hl0 * psi, 0.0))


def _smooth_pipe_factor(re: float) -> float:
    """Normalising friction factor of the original method: the smooth-pipe curve.

    ``f_n = 1/[2 log₁₀(Re/(4.5223 log₁₀ Re − 3.8215))]²`` ([BrillBeggs1991]_, Eq. 3.87),
    and ``64/Re`` below a Reynolds number of 2000.
    """
    if re < 2000.0:
        return 64.0 / re
    return 1.0 / (2.0 * math.log10(re / (4.5223 * math.log10(re) - 3.8215))) ** 2


def _beggs_brill(s: FieldState, *, revised: bool, payne: bool) -> FieldGradient:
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

    if payne:
        # Uphill and downhill only; horizontal holdup needs no correction [BrillBeggs1991]_.
        if s.theta > 0.0:
            hl = max(hl * 0.924, lam)  # uphill holdup never below the no-slip holdup
        elif s.theta < 0.0:
            hl *= 0.685
    hl = min(hl, 1.0)  # the inclination factor can push the holdup above 1

    rho_s = hl * s.rho_l + (1.0 - hl) * s.rho_g

    # Two-phase friction factor ratio f_tp / f_n = e^s, a function of y = λ/H_L². As the
    # holdup vanishes y grows without bound and s falls to zero: f_tp = f_n.
    if hl <= 0.0:
        exp_s = 0.0
    else:
        y = lam / hl**2
        ln_y = math.log(y)
        if 1.0 < y < 1.2:
            exp_s = math.log(2.2 * y - 1.2)
        else:
            exp_s = ln_y / (-0.0523 + 3.182 * ln_y - 0.8725 * ln_y**2 + 0.01853 * ln_y**4)
    # Normalising factor: of a smooth pipe in the original method, whose tests were
    # made in smooth pipes; of the pipe as it is, from the Moody diagram, with the
    # modifications of Payne et al. ([BrillMukherjee1999]_, p. 43).
    f_n = moody_friction_factor(s.re_ns, s.ed) if payne else _smooth_pipe_factor(s.re_ns)
    f_tp = f_n * math.exp(exp_s)

    friction = f_tp * s.rho_ns * s.vm**2 / (2.0 * GC * s.d * 144.0)
    elevation = rho_s * math.sin(s.theta) / 144.0
    ek = rho_s * s.vm * s.vsg / (GC * s.p * 144.0)
    _, accel, capped = kinetic_acceleration(elevation, friction, ek)
    return FieldGradient(friction, elevation, accel, hl, _REGIME[pattern], capped)


def _result(state: FlowState, *, revised: bool, payne: bool) -> GradientResult:
    """Gradient of one of the two variants, with the warning of a holdup held at zero."""
    gradient = _beggs_brill(to_field(state), revised=revised, payne=payne)
    if gradient.holdup <= 0.0:
        report(_NO_HOLDUP, CorrelationRangeWarning)
    return to_result(gradient)


@two_phase
def beggs_brill(state: FlowState) -> GradientResult:
    """Beggs & Brill (1973) correlation [BeggsBrill1973]_.

    Holdup from the horizontal flow pattern (segregated, intermittent or distributed,
    original 1973 map) corrected for inclination; two-phase friction factor from the
    no-slip smooth-pipe factor times Beggs & Brill's ratio; acceleration from the
    kinetic-energy group.

    The pipe roughness is not used: the tests of the method were made in smooth pipes,
    and its normalising friction factor is the smooth-pipe curve ([BrillBeggs1991]_,
    Eq. 3.87). In a rough pipe the friction gradient is therefore below that of the
    liquid alone as the gas vanishes. :func:`beggs_brill_palmer` takes the factor of the
    pipe as it is.

    The reported regime is the *horizontal* flow pattern used to select the holdup
    equation: stratified (segregated), slug (intermittent) or bubble (distributed).

    In a descending pipe the holdup is below that of a horizontal pipe, and it may be
    below the no-slip holdup: the liquid runs ahead of the gas. The method limits the
    horizontal holdup at the no-slip one, not that of the inclined pipe.

    Warns
    -----
    CorrelationRangeWarning
        In a descending pipe, when the inclination factor of the method is zero or
        negative (little liquid at a low Froude number, far from the horizontal): the
        formula leaves no liquid holdup. The holdup is then zero, the hydrostatic term
        is that of the gas, and the friction factor is the normalising one.
    """
    return _result(state, revised=False, payne=False)


@two_phase
def beggs_brill_palmer(state: FlowState) -> GradientResult:
    """Beggs & Brill with the revised flow-pattern map and the modifications of Payne et al.

    Uses the revised horizontal map with a transition region [BrillBeggs1991]_ and the
    two modifications of [Payne1979]_, as [BrillMukherjee1999]_ give them (p. 43, with
    Example 4.7):

    * the holdup is multiplied by 0.924 in uphill and by 0.685 in downhill flow
      [Palmer1975]_, and uphill it is not below the no-slip holdup; the horizontal holdup
      is not corrected;
    * the normalising friction factor is that of the pipe as it is, the Moody factor at
      its relative roughness (:func:`~rodlift.flow.friction.moody_friction_factor`).
      The tests of the original method were made in smooth pipes, and Payne et al. found
      that it underpredicted the friction of a steel pipe.

    Otherwise identical to :func:`beggs_brill`. In a pipe without roughness the two
    normalising factors are two forms of the smooth-pipe curve, within 0.6 % of each
    other above a Reynolds number of 2100.

    Warns
    -----
    CorrelationRangeWarning
        In a descending pipe, when the inclination factor of the method leaves no
        liquid holdup, as in :func:`beggs_brill`.
    """
    return _result(state, revised=True, payne=True)
