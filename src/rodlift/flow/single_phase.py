"""Single-phase (all-liquid or all-gas) pressure gradient."""

from __future__ import annotations

import math

from rodlift.flow._field import GC, RE_FIELD, FieldGradient, kinetic_acceleration, to_field
from rodlift.flow._field import to_result as _to_result
from rodlift.flow.friction import moody_friction_factor
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["single_phase_gradient"]


def single_phase_gradient(state: FlowState) -> GradientResult:
    """Pressure gradient when only one phase flows.

    The phase is liquid when the no-slip holdup is at least 0.9, gas otherwise. Friction
    uses :func:`rodlift.flow.friction.moody_friction_factor`. For gas, the acceleration
    term is included through the kinetic-energy group ``E_k = ρ v² / (g_c p)``.

    Parameters
    ----------
    state
        Local flow conditions (SI units). Only the density, viscosity and superficial
        velocity of the flowing phase, the pipe diameter, roughness and inclination and
        (for gas) the pressure are used.

    Returns
    -------
    GradientResult
        Friction, elevation and acceleration components of the pressure loss per unit
        length in the flow direction, Pa/m (the acceleration term is 0 for liquid);
        holdup 1 and regime ``LIQUID``, or holdup 0 and regime ``GAS``. For gas,
        ``critical_flow`` is True when ``E_k`` reached its cap of 0.95 (flow at or
        beyond critical).
    """
    s = to_field(state)
    is_liquid = s.lam >= 0.9
    rho = s.rho_l if is_liquid else s.rho_g
    v = s.vsl if is_liquid else s.vsg
    mu = s.mu_l if is_liquid else s.mu_g
    re = RE_FIELD * rho * v * s.d / mu
    f = moody_friction_factor(re, s.ed)
    friction = f * rho * v**2 / (2.0 * GC * s.d) / 144.0
    elevation = rho * math.sin(s.theta) / 144.0
    if is_liquid:
        return _to_result(FieldGradient(friction, elevation, 0.0, 1.0, FlowRegime.LIQUID))
    ek = rho * v**2 / (GC * s.p) / 144.0
    _, accel, capped = kinetic_acceleration(elevation, friction, ek)
    return _to_result(FieldGradient(friction, elevation, accel, 0.0, FlowRegime.GAS, capped))
