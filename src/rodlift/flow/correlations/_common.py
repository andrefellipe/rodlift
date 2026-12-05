"""Sub-models shared by several correlations (field units, internal).

References
----------
.. [GriffithWallis1961] Griffith, P. and Wallis, G.B. (1961). "Two-phase slug flow."
   *J. Heat Transfer*, 83(3), 307-318.
.. [Orkiszewski1967] Orkiszewski, J. (1967). "Predicting two-phase pressure drops in
   vertical pipe." *J. Pet. Technol.*, 19(6), 829-838.
.. [DunsRos1963] Duns, H. Jr. and Ros, N.C.J. (1963). "Vertical flow of gas and liquid
   mixtures in wells." *Proc. 6th World Petroleum Congress*, Frankfurt, 451-465.
"""

from __future__ import annotations

import functools
import math
from collections.abc import Callable

from rodlift.exceptions import CorrelationDomainError
from rodlift.flow._field import (
    GC,
    RE_FIELD,
    FieldGradient,
    FieldState,
    kinetic_acceleration,
)
from rodlift.flow.correlations import _check_inputs
from rodlift.flow.friction import moody_friction_factor
from rodlift.flow.single_phase import single_phase_gradient
from rodlift.flow.state import FlowRegime, FlowState, GradientResult


def griffith_bubble(
    s: FieldState, regime: FlowRegime = FlowRegime.BUBBLE, *, slip: float = 0.8
) -> FieldGradient:
    """Bubble flow after Griffith & Wallis with a constant slip velocity (ft/s).

    Holdup as given by Orkiszewski [Orkiszewski1967]_ (never below the no-slip value);
    friction from the in-situ liquid velocity; acceleration neglected.
    """
    vs = slip
    root = math.sqrt((1.0 + s.vm / vs) ** 2 - 4.0 * s.vsg / vs)
    hl = max(1.0 - 0.5 * (1.0 + s.vm / vs - root), s.lam)
    rho_s = s.rho_l * hl + s.rho_g * (1.0 - hl)
    elevation = rho_s * math.sin(s.theta) / 144.0
    v_l = s.vsl / hl
    re = RE_FIELD * s.rho_l * s.d * v_l / s.mu_l
    f = moody_friction_factor(re, s.ed)
    friction = f * s.rho_l * v_l**2 / (2.0 * GC * s.d * 144.0)
    return FieldGradient(friction, elevation, 0.0, hl, regime)


def duns_ros_mist(s: FieldState) -> FieldGradient:
    """Mist flow after Duns & Ros [DunsRos1963]_.

    No slip between phases. Friction is governed by the gas phase, with an effective wall
    roughness equal to the liquid film thickness, found iteratively from the Weber and
    viscosity numbers (field units, σ in dyn/cm):
    ``ε/d = 0.0749 σ/(ρ_g v_sg² d)`` for ``N_we N_μ ≤ 0.005``, otherwise
    ``ε/d = 0.3713 σ/(ρ_g v_sg² d) (N_we N_μ)^0.302``, bounded by the pipe roughness and
    0.5. The gas velocity is corrected for the area taken by the film.
    """
    ed_pipe = s.ed
    ed = ed_pipe
    vsg = s.vsg
    edc = ed
    for _ in range(20):
        prod = 0.093 * (s.rho_g / s.rho_l) * (vsg * s.mu_l / s.sigma) ** 2
        aux = s.rho_g * vsg**2 * s.d
        edc = 0.0749 * s.sigma / aux if prod <= 0.005 else 0.3713 * prod**0.302 * s.sigma / aux
        edc = min(max(edc, ed_pipe), 0.5)
        if edc <= 0.05 or abs(edc - ed) <= 1.0e-7:
            break
        ed = edc
        vsg = s.vsg / (1.0 - ed) ** 2
    else:
        edc = 0.5 * (ed + edc)
        vsg = s.vsg / (1.0 - edc) ** 2

    re = RE_FIELD * s.rho_g * vsg * s.d / s.mu_g
    f = moody_friction_factor(re, edc)
    friction = f * s.rho_g * vsg**2 / (2.0 * GC * s.d * 144.0)
    vm = s.vsl + vsg
    lam = s.vsl / vm
    rho_m = s.rho_l * lam + s.rho_g * (1.0 - lam)
    elevation = rho_m * math.sin(s.theta) / 144.0
    ek = rho_m * vm * vsg / (GC * s.p * 144.0)
    _, accel, capped = kinetic_acceleration(elevation, friction, ek)
    return FieldGradient(friction, elevation, accel, lam, FlowRegime.ANNULAR, capped)


def require_lighter_gas(s: FieldState, name: str) -> None:
    """Raise :class:`CorrelationDomainError` unless the gas is lighter than the liquid.

    Bubble-rise velocities and flow-pattern groups take roots of, or divide by,
    ``ρ_L − ρ_g``. A black-oil model can return a gas denser than the oil far outside
    its range (a light, gas-rich oil at very high pressure).
    """
    if s.rho_g >= s.rho_l:
        msg = (
            f"{name} needs a gas lighter than the liquid; the gas density is "
            f"{s.rho_g / s.rho_l:.3g} times the liquid density"
        )
        raise CorrelationDomainError(msg)


def two_phase(
    func: Callable[[FlowState], GradientResult],
) -> Callable[[FlowState], GradientResult]:
    """Decorator for public correlations: single-phase states use the single-phase model.

    The correlations are defined for two-phase flow only; a state without gas or without
    liquid is passed to :func:`rodlift.flow.single_phase_gradient`.
    (:func:`rodlift.flow.pressure_gradient` also does so for nearly single-phase flow.)
    """
    name = func.__name__

    @functools.wraps(func)
    def wrapper(state: FlowState) -> GradientResult:
        if state.vsg <= 0.0 or state.vsl <= 0.0:
            return single_phase_gradient(state)
        _check_inputs(name, state)
        return func(state)

    return wrapper
