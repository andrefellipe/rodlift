"""Hasan & Kabir mechanistic model for upward flow in vertical wells.

References
----------
.. [HasanKabir1988] Hasan, A.R. and Kabir, C.S. (1988). "A study of multiphase flow
   behavior in vertical wells." *SPE Prod. Eng.*, 3(2), 263-272.
.. [TaitelBarneaDukler1980b] Taitel, Y., Barnea, D. and Dukler, A.E. (1980). "Modelling
   flow pattern transitions for steady upward gas-liquid flow in vertical tubes."
   *AIChE J.*, 26(3), 345-354.
.. [Wallis1969] Wallis, G.B. (1969). *One-Dimensional Two-Phase Flow*. McGraw-Hill.
.. [DunsRos1963b] Duns, H. Jr. and Ros, N.C.J. (1963). "Vertical flow of gas and liquid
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
from rodlift.flow.correlations.duns_ros import _friction as _duns_ros_friction
from rodlift.flow.friction import moody_friction_factor
from rodlift.flow.patterns import FlowPattern, _fluid, _two_phase_pattern, upward_transitions
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["hasan_kabir"]

_SIGMA_FIELD: Final = 1.0e-3 / units.LBM
"""dyn/cm -> lbm/s²."""


def _bubble_slug(s: FieldState, regime: FlowRegime) -> FieldGradient:
    """Drift-flux holdup; friction from the mixture with liquid viscosity."""
    drho = s.rho_l - s.rho_g
    if regime == FlowRegime.BUBBLE:
        c0 = 1.2
        v_inf = float(1.53 * (G_FT * s.sigma * _SIGMA_FIELD * drho / s.rho_l**2) ** 0.25)
    else:
        c0 = 1.0 if regime == FlowRegime.CHURN else 1.2
        v_inf = 0.345 * math.sqrt(G_FT * s.d * drho / s.rho_l)
    hg = s.vsg / (c0 * s.vm + v_inf)
    rho = (1.0 - hg) * s.rho_l + hg * s.rho_g
    re = RE_FIELD * s.d * s.vm * rho / s.mu_l
    f = moody_friction_factor(re, s.ed)
    liquid = 1.0 if regime == FlowRegime.BUBBLE else 1.0 - hg
    friction = f * s.vm**2 * rho * liquid / (2.0 * GC * s.d * 144.0)
    elevation = rho * math.sin(s.theta) / 144.0
    return FieldGradient(friction, elevation, 0.0, 1.0 - hg, regime)


def _dispersed(s: FieldState) -> FieldGradient:
    """No-slip holdup with the Duns & Ros bubble-flow friction [DunsRos1963b]_."""
    elevation = s.rho_ns * math.sin(s.theta) / 144.0
    return FieldGradient(_duns_ros_friction(s), elevation, 0.0, s.lam, FlowRegime.DISPERSED)


def _annular(s: FieldState) -> FieldGradient:
    """Annular flow: Wallis void fraction, entrained-droplet core and interfacial friction."""
    xg = s.wg / (s.wl + s.wg)
    x = float(((1.0 - xg) / xg) ** 0.9 * math.sqrt(s.rho_g / s.rho_l) * (s.mu_l / s.mu_g) ** 0.1)
    hg = float((1.0 + x**0.8) ** -0.378)
    mu_g = s.mu_g / RE_FIELD  # lbm/(ft s)
    vsgc = s.vsg * mu_g / (s.sigma * _SIGMA_FIELD * math.sqrt(s.rho_l / s.rho_g)) * 1.0e4
    ent = float(0.0055 * vsgc**2.86) if vsgc <= 4.0 else 0.857 * math.log10(vsgc) - 0.20
    ent = min(ent, 1.0)
    egc = s.vsg / (s.vsg + ent * s.vsl)
    rho_c = egc * s.rho_g + (1.0 - egc) * s.rho_l
    vg = s.vsg / hg
    re = RE_FIELD * s.d * rho_c * vg / s.mu_g
    fc = float(0.316 * (1.0 + 75.0 * (1.0 - hg)) / re**0.25)
    friction = fc * rho_c * vg**2 / (2.0 * GC * s.d * 144.0)
    elevation = rho_c * math.sin(s.theta) / 144.0
    ek = rho_c * vg**2 / (GC * s.p * 144.0)
    _, accel = kinetic_acceleration(elevation, friction, ek)
    return FieldGradient(friction, elevation, accel, 1.0 - hg, FlowRegime.ANNULAR)


def _regime(state: FlowState, s: FieldState) -> FlowRegime:
    vertical = dataclasses.replace(state, inclination=math.pi / 2)
    pattern = _two_phase_pattern(_fluid(vertical, rough_wall=False), state.vsl, state.vsg)
    if pattern == FlowPattern.BUBBLE:
        return FlowRegime.BUBBLE
    if pattern == FlowPattern.DISPERSED_BUBBLE:
        return FlowRegime.DISPERSED
    if pattern == FlowPattern.SLUG:
        t = upward_transitions(vertical)
        vm_churn = (t.vsl_dispersed + t.vsg_dispersed) / units.FT
        return FlowRegime.CHURN if s.vsg > vm_churn - s.vsl else FlowRegime.SLUG
    return FlowRegime.ANNULAR


def hasan_kabir(state: FlowState) -> GradientResult:
    """Hasan & Kabir (1988) mechanistic model [HasanKabir1988]_.

    The flow pattern comes from the vertical upward map of Taitel, Barnea & Dukler
    [TaitelBarneaDukler1980b]_ (see :func:`rodlift.flow.patterns.flow_pattern`), with
    slug flow becoming churn flow once the mixture velocity exceeds that of the
    dispersed-bubble boundary at maximum bubble packing. Then:

    * **bubble**: drift flux, C₀ = 1.2 and Harmathy rise velocity
      1.53 [g σ Δρ/ρ_L²]^¼; friction from the mixture velocity;
    * **slug / churn**: C₀ = 1.2 (slug) or 1.0 (churn), Taylor-bubble rise velocity
      0.345 √(g D Δρ/ρ_L); friction acts on the liquid fraction;
    * **dispersed bubble**: no-slip holdup and Duns & Ros' friction (the paper gives no
      method for this pattern);
    * **annular**: void fraction (1 + X^0.8)^−0.378 from the Lockhart-Martinelli
      parameter, droplet entrainment after Wallis [Wallis1969]_, gas-core density and
      interfacial friction factor 0.079 [1 + 75(1 − α)]/Re^0.25 (Fanning);
      acceleration from the kinetic-energy group.

    The model is for vertical wells: the pattern and slip relations always use the
    vertical map. For an inclined pipe only the hydrostatic term uses the actual
    inclination.
    """
    s = to_field(state)
    regime = _regime(state, s)
    if regime == FlowRegime.ANNULAR:
        g = _annular(s)
    elif regime == FlowRegime.DISPERSED:
        g = _dispersed(s)
    else:
        g = _bubble_slug(s, regime)
    return to_result(g)
