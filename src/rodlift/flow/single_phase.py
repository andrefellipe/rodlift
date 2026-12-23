"""Pressure gradient of single-phase flow: liquid, or gas with the liquid it carries.

References
----------
.. [BrillMukherjee1999] Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in
   Wells*. SPE Monograph Vol. 17, Richardson, TX.
"""

from __future__ import annotations

import math

from rodlift.flow._field import GC, RE_FIELD, FieldGradient, kinetic_acceleration, to_field
from rodlift.flow._field import to_result as _to_result
from rodlift.flow.friction import moody_friction_factor
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["single_phase_gradient"]


def single_phase_gradient(state: FlowState) -> GradientResult:
    """Pressure gradient when one phase flows, or a gas that carries traces of liquid.

    Made for the two ends of gas-liquid flow, where :func:`rodlift.flow.pressure_gradient`
    uses it: a no-slip liquid holdup of at least 0.999 or of at most 0.001. The flow is
    taken as liquid when that holdup is at least 0.9, and as gas otherwise.

    * **Liquid**: the density, velocity and viscosity of the liquid alone.
    * **Gas**: the gas and the liquid that it carries are one fluid, without slip
      between them, as in the mist flow of Duns & Ros ("the liquid is transported mainly
      as small droplets", [BrillMukherjee1999]_, p. 34): the density ``ρ_n`` and the
      velocity ``v_m`` of the mixture in the three terms, so that the mass of the liquid
      is not lost, and the viscosity of the gas, the continuous phase. The acceleration
      term comes from the kinetic-energy group ``E_k = ρ_n v_m v_sg / p`` (the gas
      expands, the liquid does not). Without liquid this is the gas alone.

    Friction uses :func:`rodlift.flow.friction.moody_friction_factor`, with the
    friction-geometry parameter of the state when the flow is laminar: in an annulus,
    that of :func:`rodlift.flow.friction.annulus_friction_geometry`.

    Parameters
    ----------
    state
        Local flow conditions (SI units). For liquid, only the density, viscosity and
        superficial velocity of the liquid, the pipe diameter, roughness and
        inclination are used; for gas, also the density and superficial velocity of the
        liquid and the pressure.

    Returns
    -------
    GradientResult
        Friction, elevation and acceleration components of the pressure loss per unit
        length in the flow direction, Pa/m (the acceleration term is 0 for liquid);
        holdup 1 and regime ``LIQUID``, or the no-slip holdup and regime ``GAS``. For
        gas, ``critical_flow`` is True when ``E_k`` reached its cap of 0.95 (flow at or
        beyond critical).
    """
    s = to_field(state)
    is_liquid = s.lam >= 0.9
    rho = s.rho_l if is_liquid else s.rho_ns
    v = s.vsl if is_liquid else s.vm
    mu = s.mu_l if is_liquid else s.mu_g
    re = RE_FIELD * rho * v * s.d / mu
    f = moody_friction_factor(re, s.ed, friction_geometry=state.friction_geometry)
    friction = f * rho * v**2 / (2.0 * GC * s.d) / 144.0
    elevation = rho * math.sin(s.theta) / 144.0
    if is_liquid:
        return _to_result(FieldGradient(friction, elevation, 0.0, 1.0, FlowRegime.LIQUID))
    ek = rho * v * s.vsg / (GC * s.p) / 144.0
    _, accel, capped = kinetic_acceleration(elevation, friction, ek)
    return _to_result(FieldGradient(friction, elevation, accel, s.lam, FlowRegime.GAS, capped))
