"""Hasan & Kabir mechanistic model for upward flow in vertical and deviated wells.

References
----------
.. [HasanKabir1988] Hasan, A.R. and Kabir, C.S. (1988). "A study of multiphase flow
   behavior in vertical wells." *SPE Prod. Eng.*, 3(2), 263-272.
.. [HasanKabir1988b] Hasan, A.R. and Kabir, C.S. (1988). "Predicting multiphase flow
   behavior in a deviated well." *SPE Prod. Eng.*, 3(4), 474-482.
.. [HasanKabir1989] Hasan, A.R. and Kabir, C.S. (1989). "Erratum." *SPE Prod. Eng.*,
   4(2), 183.
.. [Wallis1969] Wallis, G.B. (1969). *One-Dimensional Two-Phase Flow*. McGraw-Hill.
"""

from __future__ import annotations

import math
from typing import Final

from rodlift import units
from rodlift._report import report, report_reading
from rodlift.exceptions import CorrelationRangeWarning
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
from rodlift.flow.correlations._common import require_lighter_gas, two_phase
from rodlift.flow.friction import moody_friction_factor
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["hasan_kabir"]

_SIGMA_FIELD: Final = 1.0e-3 / units.LBM
"""dyn/cm -> lbm/s²."""

_FILM: Final = 0.05
"""The thickness of the liquid film of annular flow in the paper, in diameters (p. 269)."""

# What is said of annular flow with a thicker film than that, with its thickness:
_THICK_FILM: Final = (
    "Hasan & Kabir: annular flow with a liquid film of {:.3f} of the diameter, by the void "
    "fraction of the method. The paper has the film of this flow at less than 0.05 of the "
    "diameter, and its equations are those of a gas core that fills the pipe"
)
# What is said of annular flow in a rising pipe whose holdup is below the no-slip one:
_BELOW_NO_SLIP: Final = (
    "Hasan & Kabir: the holdup of annular flow, from the void fraction of Lockhart & "
    "Martinelli, is below the no-slip holdup in this flow, with which the liquid would "
    "rise faster than the gas"
)


def _deviation(s: FieldState) -> tuple[float, float]:
    """``(cos θ, sin θ)`` of the deviation θ from vertical, for upward flow.

    Horizontal and downward pipes are outside the model; they use its horizontal limit.
    """
    alpha = max(s.theta, 0.0)  # inclination from horizontal
    return math.sin(alpha), math.cos(alpha)


def _rise_velocities(s: FieldState) -> tuple[float, float]:
    """Small-bubble (Harmathy) and Taylor-bubble rise velocities, ft/s.

    The small-bubble velocity does not depend on the deviation; the Taylor-bubble velocity
    is ``v_∞T √(cos θ) (1 + sin θ)^1.2`` [HasanKabir1988b]_ (Eq. 15).
    """
    drho = s.rho_l - s.rho_g
    v_inf = float(1.53 * (G_FT * s.sigma * _SIGMA_FIELD * drho / s.rho_l**2) ** 0.25)
    cos_dev, sin_dev = _deviation(s)
    v_inf_t = (
        0.345 * math.sqrt(G_FT * s.d * drho / s.rho_l) * math.sqrt(cos_dev) * (1.0 + sin_dev) ** 1.2
    )
    return v_inf, v_inf_t


def _drift_flux(s: FieldState, regime: FlowRegime) -> FieldGradient:
    """Drift-flux void fraction; friction with the liquid Reynolds number (Appendix)."""
    v_inf, v_inf_t = _rise_velocities(s)
    if regime in (FlowRegime.BUBBLE, FlowRegime.DISPERSED):
        hg = s.vsg / (1.2 * s.vm + v_inf)
    else:
        c1 = 1.15 if regime == FlowRegime.CHURN else 1.2
        hg = s.vsg / (c1 * s.vm + v_inf_t)
    rho = (1.0 - hg) * s.rho_l + hg * s.rho_g
    re = RE_FIELD * s.d * s.vm * s.rho_l / s.mu_l
    f = moody_friction_factor(re, s.ed)
    if regime in (FlowRegime.BUBBLE, FlowRegime.DISPERSED):
        friction = f * s.vm**2 * rho / (2.0 * GC * s.d * 144.0)
    else:
        friction = f * s.vm**2 * s.rho_l * (1.0 - hg) / (2.0 * GC * s.d * 144.0)
    elevation = rho * math.sin(s.theta) / 144.0
    return FieldGradient(friction, elevation, 0.0, 1.0 - hg, regime)


def _annular(s: FieldState) -> FieldGradient:
    """Annular flow: Wallis void fraction, entrained-droplet core and interfacial friction.

    The equations are those of the gas core with its droplets, "a tube of slightly reduced
    diameter because of the liquid film", whose thickness "is typically less than 5% of the
    tube diameter, thus introducing little error even if it is neglected in calculating
    tube diameter" (pp. 268-269).
    The criterion of the pattern is a gas velocity alone, so the method can have this flow
    with more liquid than that. The film friction factor of the paper relates the thickness
    δ to the void fraction, ``1 + 300 δ/d = 1 + 75 (1 - f_g)`` (Eqs. 38 and 39): a film of
    more than ``_FILM`` diameters by it is reported, with its thickness. So is, in a
    rising pipe, a holdup ``1 - f_g`` below the no-slip holdup, which the void fraction of
    Lockhart & Martinelli gives with a dense gas or much liquid.
    """
    xg = s.wg / (s.wl + s.wg)
    x = float(((1.0 - xg) / xg) ** 0.9 * math.sqrt(s.rho_g / s.rho_l) * (s.mu_l / s.mu_g) ** 0.1)
    hg = float((1.0 + x**0.8) ** -0.378)
    film = 0.25 * (1.0 - hg)
    if film > _FILM:
        report_reading(_THICK_FILM, CorrelationRangeWarning, film)
    if s.theta > 0.0 and 1.0 - hg < s.lam:
        report(_BELOW_NO_SLIP, CorrelationRangeWarning)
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
    _, accel, capped = kinetic_acceleration(elevation, friction, ek)
    return FieldGradient(friction, elevation, accel, 1.0 - hg, FlowRegime.ANNULAR, capped)


def _regime(s: FieldState) -> FlowRegime:
    """Flow-pattern transitions of the paper's Appendix (field units).

    The Appendix has a criterion for each pattern and no order among them, and that of
    annular flow is a gas velocity alone (Eq. 13), which a dense gas meets at a velocity at
    which a fast liquid is still bubbly by its own criterion. The two criteria of bubbly
    flow are asked first. The paper has the transition to annular flow "from churn or slug
    flow", writes Eq. 13 for a void fraction that "approaches unity" (p. 266), and says of
    a fast liquid that "the existing flow pattern is either dispersed bubbly or annular"
    (p. 265).
    """
    sigma = s.sigma * _SIGMA_FIELD  # lbm/s²
    drho = s.rho_l - s.rho_g
    v_inf, _ = _rise_velocities(s)
    cos_dev, _ = _deviation(s)
    if s.vsg < (0.429 * s.vsl + 0.357 * v_inf) * cos_dev:
        return FlowRegime.BUBBLE
    mu_l = s.mu_l / RE_FIELD  # lbm/(ft s)
    dispersed = (
        4.68
        * s.d**0.48
        * (G_FT * drho / sigma) ** 0.5
        * (sigma / s.rho_l) ** 0.6
        * (s.rho_l / mu_l) ** 0.08
    )
    if s.vsg / (1.2 * s.vm + v_inf) < 0.52 and s.vm**1.12 > dispersed:
        return FlowRegime.DISPERSED
    if s.vsg > 3.1 * (sigma * G_FT * drho / s.rho_g**2) ** 0.25:
        return FlowRegime.ANNULAR
    liquid_momentum = s.rho_l * s.vsl**2  # lbm/(ft s²)
    if liquid_momentum > 50.0:
        churn = 17.1 * math.log10(liquid_momentum) - 23.2
    else:
        churn = 0.00673 * liquid_momentum**1.7
    return FlowRegime.CHURN if s.vsg**2 * s.rho_g > churn else FlowRegime.SLUG


@two_phase
def hasan_kabir(state: FlowState) -> GradientResult:
    """Hasan & Kabir (1988) mechanistic model for vertical and deviated wells.

    Vertical model as summarised in the Appendix of [HasanKabir1988]_, with the authors'
    erratum [HasanKabir1989]_; deviation from vertical θ as in [HasanKabir1988b]_.

    Flow pattern, by the first of these criteria that is met (field units, σ in lbm/s²,
    μ_L in lbm/(ft s)):

    * **bubble** if v_sg < (0.429 v_sL + 0.357 v_∞) cos θ, with the Harmathy rise
      velocity v_∞ = 1.53 [g σ Δρ/ρ_L²]^¼;
    * **dispersed bubble** if the bubble void fraction is below 0.52 and
      v_m^1.12 > 4.68 d^0.48 [g Δρ/σ]^½ (σ/ρ_L)^0.6 (ρ_L/μ_L)^0.08; computed with the
      bubble-flow equations;
    * **annular** if v_sg > 3.1 [σ g Δρ/ρ_g²]^¼;
    * otherwise **churn** if ρ_g v_sg² exceeds the Hewitt & Roberts boundary
      17.1 log₁₀(ρ_L v_sL²) − 23.2 (or 0.00673 (ρ_L v_sL²)^1.7 when ρ_L v_sL² < 50),
      else **slug**.

    The Appendix gives the criteria without an order. That of annular flow is a gas
    velocity alone, which a dense gas reaches in a flow that is mostly liquid and bubbly
    by its own criteria: those are asked first.

    Void fraction f_g = v_sg/(C v_m + v_r): bubble C = 1.2 with v_∞; slug C = 1.2 and
    churn C = 1.15 with the Taylor-bubble rise velocity
    0.345 √(g d Δρ/ρ_L) · √(cos θ) (1 + sin θ)^1.2. Friction
    uses the Moody factor at Re = ρ_L v_m d/μ_L, on the mixture density in bubble flow
    and on ρ_L (1 − f_g) in slug and churn flow.

    **Annular**: void fraction (1 + X^0.8)^−0.378 from the Lockhart & Martinelli
    parameter, droplet entrainment after Steen & Wallis [Wallis1969]_, gas-core density
    and interfacial friction factor 0.079 [1 + 75(1 − f_g)]/Re^0.25 (Fanning);
    acceleration from the kinetic-energy group.

    The other relations do not depend on the deviation [HasanKabir1988b]_; the
    hydrostatic term uses ρ_m g cos θ.

    Downward flow is outside the model: the slip relations then use their horizontal
    limit (no bubble flow, no Taylor-bubble rise), and the hydrostatic term the actual
    inclination. :func:`rodlift.flow.pressure_gradient` and a traverse warn of it, as of
    any pipe more than 45° from the vertical (:func:`rodlift.flow.correlation_limits`).

    Warns
    -----
    CorrelationRangeWarning
        In annular flow, if the liquid film is more than 0.05 of the diameter by the void
        fraction of the method and the film friction factor (δ/d = (1 − f_g)/4): the paper
        has the film at less than that, and its equations are those of the gas core
        alone. In annular flow in a rising pipe, if the holdup 1 − f_g is below the
        no-slip holdup.

    Raises
    ------
    CorrelationDomainError
        If the gas is not lighter than the liquid (the rise velocities and the
        flow-pattern transitions take roots of ``ρ_L − ρ_g``).
    """
    s = to_field(state)
    require_lighter_gas(s, "Hasan & Kabir")
    regime = _regime(s)
    g = _annular(s) if regime == FlowRegime.ANNULAR else _drift_flux(s, regime)
    return to_result(g)
