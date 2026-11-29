"""Olujić correlation for two-phase friction loss in pipelines.

References
----------
.. [Olujic1985] Olujić, Ž. (1985). "Predicting two-phase-flow friction loss in
   horizontal pipes." *Chem. Eng.*, 92(13), June 24, 1985.
.. [Bankoff1960] Bankoff, S.G. (1960). "A variable density single-fluid model for
   two-phase flow with particular reference to steam-water flow." *J. Heat Transfer*,
   82(4), 265-272.
"""

from __future__ import annotations

import math
from typing import Final

from rodlift.flow._field import G_FT, GC, RE_FIELD, FieldGradient, FieldState, to_field, to_result
from rodlift.flow.friction import moody_friction_factor
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["olujic"]

_SONIC: Final = 41.43156
"""sqrt(R g_c / M_air), ft/s per sqrt(°R): sonic speed = _SONIC sqrt(k z T / γ_g)."""
MACH_LIMIT: Final = 0.09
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
        if not mach2 <= MACH_LIMIT:
            msg = (
                f"Olujic correlation not applicable to accelerated flow "
                f"(Mach² = {mach2:.4g} > {MACH_LIMIT})"
            )
            raise ValueError(msg)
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
        regime = FlowRegime.ANNULAR
    else:
        k2 = 1.2 * num / ((7.0 + 9.0 * n) * (7.0 + 16.0 * n))
        k1 = 1.02
        mu_tp = mu_l * (1.0 - x * (1.0 - 1.0 / visc_ratio))
        re = g * s.d / mu_tp
        f = moody_friction_factor(re, s.ed)
        a1 = g**2 / (2.0 * GC * s.d * s.rho_l * 144.0)
        a2 = 1.0 + x * (r - 1.0)
        a3 = 1.0 - x * (r - 1.0) * (k2 - 1.0)
        friction = f * k1 * a1 * a2 * a3
        regime = FlowRegime.SLUG

    elevation = (s.rho_l * hl + s.rho_g * (1.0 - hl)) * math.sin(s.theta) / 144.0
    return FieldGradient(friction, elevation, 0.0, hl, regime)


def olujic(state: FlowState) -> GradientResult:
    """Olujić (1985) correlation [Olujic1985]_.

    Two regions are distinguished by comparing the gas-to-liquid volume ratio with a
    function of a gas Froude number:

    * **α region** (gas-continuous: stratified, wavy, annular; reported as annular): gas-
      alone pressure gradient (Blasius friction factor) times a two-phase multiplier
      built from density and viscosity ratios, the liquid Froude number and a
      roughness correction for ε/d > 0.006. Requires the gas specific gravity, ``z`` and
      temperature to check that the flow is not accelerated (two-phase Mach number).
    * **β region** (liquid-continuous / intermittent; reported as slug): homogeneous-type
      gradient with the Moody friction factor at a Reynolds number based on the
      quality-weighted viscosity ``μ_L (1 - x) + μ_G x``, corrected by slip factors.

    Holdup from Bankoff's model [Bankoff1960]_ with Olujić's exponent; it gives the
    elevation term for inclined pipes. Acceleration is neglected.

    Raises
    ------
    ValueError
        In the α region when the flow is accelerated (``Mach² > 0.09``).
    """
    return to_result(_olujic(to_field(state)))
