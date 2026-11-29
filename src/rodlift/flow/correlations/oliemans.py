"""Oliemans (1976) method for gas-liquid flow in gas-transmission pipelines.

The liquid in excess of the no-slip holdup, ``β = H_L - λ_L``, is treated as
stagnant and reduces the area available to the flowing no-slip mixture. The flowing
core occupies the fraction ``1 - β`` of the pipe, with effective diameter
``d_eff = d sqrt(1 - β)``, mass flux ``G = W_m / ((1-β) A)``, and density and
viscosity ``(ρ_L λ_L + ρ_g (1-H_L)) / (1-β)``, ``(μ_L λ_L + μ_g (1-H_L)) / (1-β)``.
The friction gradient is ``f G² / (2 g_c d_eff ρ)`` with the Moody friction factor at
``Re = d_eff G / μ`` for commercial steel pipe (roughness 0.0457 mm), independent of
``state.roughness``.

Holdup from the Lockhart & Martinelli curve (:func:`rodlift.flow.holdup.lockhart_martinelli`).
The method has no acceleration term. It was developed for horizontal pipelines; the
elevation term is added from the slip mixture density, which is only meaningful for
small inclinations. No flow regime is identified.

References
----------
.. [Oliemans1976] Oliemans, R.V.A. (1976). "Two-phase flow in gas-transmission
   pipelines." ASME paper 76-Pet-25, Petroleum Division Conference, Mexico City.
.. [LockhartMartinelli1949] Lockhart, R.W. and Martinelli, R.C. (1949). "Proposed
   correlation of data for isothermal two-phase, two-component flow in pipes."
   *Chem. Eng. Prog.*, 45(1), 39-48.
"""

from __future__ import annotations

import math

from rodlift.flow._field import GC, RE_FIELD, FieldGradient, to_field, to_result
from rodlift.flow.correlations.dukler import holdup_elevation
from rodlift.flow.friction import moody_friction_factor
from rodlift.flow.holdup import COMMERCIAL_ROUGHNESS_FT, FIELD_METHODS
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["oliemans"]


def oliemans(state: FlowState) -> GradientResult:
    """Oliemans method [Oliemans1976]_.

    See the module description for the friction model.
    """
    s = to_field(state)
    lam = s.lam
    hl = FIELD_METHODS["lockhart_martinelli"](s)
    core = 1.0 - (hl - lam)  # flowing fraction of the cross-section
    g = (s.wl + s.wg) / (core * s.area)
    d_eff = math.sqrt(core) * s.d
    rho = (s.rho_l * lam + s.rho_g * (1.0 - hl)) / core
    mu = (s.mu_l * lam + s.mu_g * (1.0 - hl)) / core
    re = RE_FIELD * d_eff * g / mu
    f = moody_friction_factor(re, COMMERCIAL_ROUGHNESS_FT / d_eff)
    friction = f * g**2 / (2.0 * GC * d_eff * rho) / 144.0
    elevation = holdup_elevation(s, hl)
    return to_result(FieldGradient(friction, elevation, 0.0, hl, FlowRegime.UNKNOWN))
