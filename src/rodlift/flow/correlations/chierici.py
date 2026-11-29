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

import math

from rodlift.flow._field import GC, RE_FIELD, FieldGradient, FieldState, to_field, to_result
from rodlift.flow.correlations._common import duns_ros_mist, griffith_bubble, two_phase
from rodlift.flow.correlations.orkiszewski import bubble_rise_velocity, interpolate_transition
from rodlift.flow.friction import moody_friction_factor
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["chierici"]


def _slug(s: FieldState) -> FieldGradient:
    vb = bubble_rise_velocity(s, "chierici")
    hl = 1.0 - s.vsg / (s.vm + vb)
    rho_s = s.rho_l * hl + s.rho_g * (1.0 - hl)
    rel = RE_FIELD * s.rho_l * s.d * s.vm / s.mu_l
    f = moody_friction_factor(rel, s.ed)
    friction = f * s.rho_l * hl * s.vm**2 / (2.0 * GC * s.d * 144.0)
    elevation = rho_s * math.sin(s.theta) / 144.0
    return FieldGradient(friction, elevation, 0.0, hl, FlowRegime.SLUG)


def _chierici(s: FieldState) -> FieldGradient:
    lb = max(1.071 - 0.2218 * s.vm**2 / s.d, 0.13)
    if s.vsg / s.vm <= lb:
        return griffith_bubble(s)
    ngv, nlv = s.n_gv, s.n_lv
    ls = 50.0 + 36.0 * nlv
    lm = float(75.0 + 84.0 * nlv**0.75)
    if ngv < ls:
        return _slug(s)
    if ngv <= lm:
        return interpolate_transition(_slug(s), duns_ros_mist(s), (lm - ngv) / (lm - ls))
    return duns_ros_mist(s)


@two_phase
def chierici(state: FlowState) -> GradientResult:
    """Chierici, Ciucci & Sclocchi (1974) correlation [Chierici1974]_.

    Flow patterns as in Orkiszewski's method [Orkiszewski1967]_:

    * **Bubble** (``v_sg/v_m <= L_B``, ``L_B = 1.071 - 0.2218 v_m²/d`` ≥ 0.13, v in ft/s,
      d in ft): Griffith & Wallis [GriffithWallis1961]_.
    * **Slug** (``N_gv < 50 + 36 N_lv``): holdup ``H_L = 1 - v_sg/(v_m + v_b)`` with the
      Taylor-bubble rise velocity of Griffith & Wallis; for ``N_ReL > 6000`` the
      coefficient ``C2 = 1/(1 - 0.2 N_Reb/N_ReL)``. Friction
      ``f ρ_L H_L v_m²/(2 g_c d)`` with the Moody factor at ``N_ReL = ρ_L v_m d/μ_L``.
    * **Mist** (``N_gv > 75 + 84 N_lv^0.75``): Duns & Ros [DunsRos1963]_.
    * **Transition**: linear interpolation in N_gv between the slug and mist gradients.

    The acceleration term is neglected except in mist flow.
    """
    return to_result(_chierici(to_field(state)))
