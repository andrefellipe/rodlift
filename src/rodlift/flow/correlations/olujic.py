"""Olujić correlation for two-phase friction loss in pipelines.

References
----------
.. [Olujic1985] Olujić, Ž. (1985). "Predicting two-phase-flow friction loss in
   horizontal pipes." *Chem. Eng.*, 92(13), 45-50. Not available to us; equations as
   reproduced in [Awad2007]_ and [MorenoQuiben2005]_.
.. [Awad2007] Awad, M.M. (2007). *Two-Phase Flow Modeling in Circular Pipes*. PhD
   thesis, Memorial University of Newfoundland, §2.2.3, Eqs. 2.130-2.143.
.. [MorenoQuiben2005] Moreno Quibén, J. (2005). *Experimental and Analytical Study of
   Two-Phase Pressure Drops during Evaporation in Horizontal Tubes*. Thesis no. 3337,
   EPFL, Lausanne, §4.4.4. doi:10.5075/epfl-thesis-3337.
.. [Bankoff1960] Bankoff, S.G. (1960). "A variable density single-fluid model for
   two-phase flow with particular reference to steam-water flow." *J. Heat Transfer*,
   82(4), 265-272.
"""

from __future__ import annotations

import math
from typing import Final

from rodlift.exceptions import CorrelationDomainError
from rodlift.flow._field import G_FT, GC, RE_FIELD, FieldGradient, FieldState, to_field, to_result
from rodlift.flow.correlations._common import two_phase
from rodlift.flow.friction import moody_friction_factor
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["olujic"]

_SONIC: Final = 41.43156
"""sqrt(R g_c / M_air), ft/s per sqrt(°R): sonic speed = _SONIC sqrt(k z T / γ_g)."""
_MACH_LIMIT: Final = 0.09
"""Largest (two-phase Mach number)² for which the α-region method applies."""


def _olujic(s: FieldState) -> FieldGradient:
    mu_l = s.mu_l / RE_FIELD  # lbm/(ft s)
    mu_g = s.mu_g / RE_FIELD
    g_g = s.rho_g * s.vsg  # gas mass flux, lbm/(ft² s)
    g_l = s.rho_l * s.vsl
    g = g_g + g_l
    x = g_g / g
    r = s.rho_l / s.rho_g
    beta = (1.0 - x) / (r * x)  # liquid-to-gas volume ratio
    visc_ratio = s.mu_l / s.mu_g

    # Holdup: Bankoff's form with Olujić's exponent
    n = (0.671 / beta) * (1.0 + math.sqrt(1.0 + 0.907 * beta))
    num = (7.0 + 8.0 * n) * (7.0 + 15.0 * n)
    k_b = num / (60.0 * (n + 1.0) * (2.0 * n + 1.0))
    hl = 1.0 - k_b / (1.0 + beta)

    # α region (gas continuous) unless the gas-liquid volume ratio is below the bound
    fr_sqrt = math.sqrt((g_g / s.rho_l) ** 2 * r / (G_FT * s.d))
    alpha_region = 1.0 / beta >= 84.0 * fr_sqrt / (7.0 + fr_sqrt)

    if alpha_region:
        k_heat = 1.305 + 0.000266 * s.t
        sonic = _SONIC * math.sqrt(k_heat * s.z * (s.t + 459.67) / s.gas_sg)
        mach2 = (g_g / (sonic * s.rho_g)) ** 2 * (4575.0 / r**2 + 1.0)
        if not mach2 <= _MACH_LIMIT:
            msg = (
                f"Olujic correlation not applicable to accelerated flow "
                f"(Mach² = {mach2:.4g} > {_MACH_LIMIT})"
            )
            raise CorrelationDomainError(msg)
        re = g_g * s.d / mu_g
        f = 0.3164 / re**0.25
        dp_gas = f * g_g**2 / (2.0 * GC * s.d * s.rho_g * 144.0)
        a2 = float((g_l**2 / (s.rho_l**2 * G_FT * s.d)) ** -0.25)
        gamma = (1.0 - x) / x * a2 * r**-0.5 * visc_ratio**-0.125
        e1 = 0.77 * r**-0.55 * gamma ** (0.266 * r**0.057)
        e2 = 2.19 * r**-0.61 * gamma ** (1.780 * r**-0.078)
        eps = float((e1**-3 + e2**-3) ** (-1.0 / 3.0))
        if s.ed > 0.006:
            eps *= math.exp((0.006 / s.ed - 1.0) * x**0.2)
        friction = float(dp_gas * (1.0 + (1.0 - x) / (x * eps * r)) ** 2.375)
        regime = FlowRegime.UNKNOWN  # wavy, slug or annular flow
    else:
        k2 = 1.2 * num / ((7.0 + 9.0 * n) * (7.0 + 16.0 * n))
        k1 = 1.02
        # Awad (2007) Eq. 2.132: harmonic (McAdams-type) mean of the phase viscosities.
        mu_tp = mu_l / (1.0 - x * (1.0 - visc_ratio))
        re = g * s.d / mu_tp
        f = moody_friction_factor(re, s.ed)
        a1 = g**2 / (2.0 * GC * s.d * s.rho_l * 144.0)
        a2 = 1.0 + x * (r - 1.0)
        a3 = 1.0 - x * (r - 1.0) * (k2 - 1.0)
        friction = f * k1 * a1 * a2 * a3
        regime = FlowRegime.BUBBLE  # bubble and plug flow

    elevation = (s.rho_l * hl + s.rho_g * (1.0 - hl)) * math.sin(s.theta) / 144.0
    return FieldGradient(friction, elevation, 0.0, hl, regime)


@two_phase
def olujic(state: FlowState) -> GradientResult:
    """Olujić (1985) correlation [Olujic1985]_.

    The original article could not be obtained; the method is implemented as reproduced
    in two theses [Awad2007]_, [MorenoQuiben2005]_ and in a separately maintained
    reference implementation. Two regions are distinguished by comparing the gas-to-liquid volume
    ratio with a function of a gas Froude number:

    * **β region** (low quality: bubble and plug flow, gas and liquid at nearly the same
      velocity; reported as bubble): homogeneous-type gradient
      ``f G²/(2 ρ_L d) [1 + x(ρ_L/ρ_G − 1)] [1 − x(ρ_L/ρ_G − 1)(K₂ − 1)]`` with the
      Moody friction factor at ``Re = G d/μ``, ``μ = μ_L/[1 − x(1 − μ_L/μ_G)]`` (the
      harmonic mean of the phase viscosities).
    * **α region** (wavy, slug and annular flow, gas much faster than liquid; reported
      as unknown): gas-alone gradient with the Blasius friction factor times
      ``[1 + (1 − x)/(x ε₀ ρ_L/ρ_G)]^(19/8)``, with ε₀ from density and viscosity ratios
      and a liquid Froude number. Requires the gas specific gravity, ``z`` and
      temperature to check that the flow is not accelerated (two-phase Mach number).

    Not printed in the reproductions, and taken from the reference implementation: the
    region boundary ``1/β ≥ 84 √Fr/(7 + √Fr)``, the factor 1.02 in the β region, the
    roughness correction of ε₀ for ε/d > 0.006, the holdup (Bankoff's form
    [Bankoff1960]_ with Olujić's exponent; it gives the elevation term for inclined
    pipes) and the Mach-number limit. The two reproductions differ in three places
    (0.671 or 0.617 in the slip exponent n; 0.057 or 0.067 in ε₁; the sign of the
    exponent 0.078 of R in ε₂); rodlift uses 0.671, 0.057 and −0.078 [Awad2007]_.
    Acceleration is neglected.

    Raises
    ------
    CorrelationDomainError
        In the α region when the flow is accelerated (``Mach² > 0.09``).
    """
    return to_result(_olujic(to_field(state)))
