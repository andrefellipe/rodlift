"""Eaton et al. (1967) method for gas-liquid flow in horizontal pipelines.

Holdup from Eaton's holdup correlation (:func:`rodlift.flow.holdup.eaton`); friction
from Eaton's two-phase friction-factor chart; acceleration from the change in kinetic
energy of each phase between the segment ends (energy balance).

Friction: ``dp/dL = f W_m v_m² / (2 g_c d q_m)`` (``W_m/q_m`` is the no-slip mixture
density), where ``f (W_L/W_m)^0.1`` is read from Eaton's chart against
``0.057 (W_g W_m)^0.5 / (μ_g d^2.25)`` (mass rates in lbm/s, gas viscosity in
lbm/(ft·s), diameter in ft) for the tested diameters of 2, 4 and 17 in, interpolated
linearly in diameter [BrillBeggs1991]_.

Acceleration: ``[W_L Δ(v_L²) + W_g Δ(v_g²)] / (2 g_c q_m ΔL)`` between
``state.upstream`` and ``state.downstream`` over ``state.segment_length``, with the
in-situ velocities ``v_L = v_sL/H_L`` and ``v_g = v_sg/(1-H_L)`` from Eaton's holdup
at each end. A missing end is replaced by the mid-segment state (over half the
length); without either end or a segment length the acceleration term is zero.

The method was developed for horizontal pipes. The elevation term is added from the
slip mixture density, ``(ρ_L H_L + ρ_g (1-H_L)) g sin θ``, which is only meaningful
for small inclinations. No flow regime is identified.

References
----------
.. [Eaton1967] Eaton, B.A., Andrews, D.E., Knowles, C.R., Silberberg, I.H. and
   Brown, K.E. (1967). "The prediction of flow patterns, liquid holdup and pressure
   losses occurring during continuous two-phase flow in horizontal pipelines."
   *J. Pet. Technol.*, 19(6), 815-828.
.. [BrillBeggs1991] Brill, J.P. and Beggs, H.D. (1991). *Two-Phase Flow in Pipes*,
   6th ed. University of Tulsa.
"""

from __future__ import annotations

import math
import warnings
from typing import Final

import numpy as np

from rodlift._interp import interp2
from rodlift.exceptions import CorrelationRangeWarning
from rodlift.flow._field import (
    GC,
    RE_FIELD,
    FieldGradient,
    FieldState,
    is_two_phase,
    to_field,
    to_result,
)
from rodlift.flow.correlations._common import two_phase
from rodlift.flow.correlations.dukler import holdup_elevation, segment_ends
from rodlift.flow.holdup import FIELD_METHODS
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["eaton"]

_holdup = FIELD_METHODS["eaton"]

_D_FT: Final = np.array([0.16667, 0.33333, 1.41667])
_LOG_X: Final = np.array(
    [
        3.602, 4.699, 4.778, 4.845, 4.903, 4.954, 5.000, 5.301, 5.477, 5.602, 5.699,
        5.778, 5.845, 5.903, 5.954, 6.000, 6.301,
    ]
)  # fmt: skip
# Chart ordinate log10 of f times the liquid mass fraction to the 0.1 power.
# Rows: abscissa nodes. Columns: diameter nodes.
_LOG_F: Final = np.array(
    [
        [0.8480, 0.8480, 0.8480],
        [-1.0000, -1.0000, -1.0000],
        [-1.0650, -1.0650, -1.0650],
        [-1.1304, -1.1739, -1.1739],
        [-1.2065, -1.2391, -1.2609],
        [-1.2826, -1.3261, -1.3478],
        [-1.3261, -1.3913, -1.4565],
        [-1.5652, -1.6522, -1.9348],
        [-1.6304, -1.7391, -2.0000],
        [-1.6522, -1.7500, -1.9891],
        [-1.6522, -1.7391, -1.9565],
        [-1.6304, -1.7174, -1.9565],
        [-1.5869, -1.6956, -1.9782],
        [-1.6304, -1.7065, -2.0000],
        [-1.6522, -1.7391, -2.0217],
        [-1.6739, -1.7609, -2.0435],
        [-1.8261, -1.9130, -2.1956],
    ]
).T
_ABSCISSA_COEF: Final = 0.057 * RE_FIELD  # with μ_g in cP


def _velocities(s: FieldState) -> tuple[float, float]:
    """In-situ liquid and gas velocities, ft/s, from Eaton's holdup.

    At a single-phase segment end both phases move at the mixture velocity.
    """
    if not is_two_phase(s.lam):
        return s.vm, s.vm
    hl = _holdup(s)
    return s.vsl / hl, s.vsg / (1.0 - hl)


def _acceleration(state: FlowState, s: FieldState, q_m: float) -> float:
    ends = segment_ends(state)
    if ends is None:
        return 0.0
    up, down, length = ends
    vl_u, vg_u = _velocities(up)
    vl_d, vg_d = _velocities(down)
    work = s.wl * (vl_d**2 - vl_u**2) + s.wg * (vg_d**2 - vg_u**2)
    return work / (2.0 * GC * length * 144.0 * q_m)


@two_phase
def eaton(state: FlowState) -> GradientResult:
    """Eaton et al. method for horizontal pipelines [Eaton1967]_.

    See the module description for the friction, holdup and acceleration terms.
    """
    s = to_field(state)
    hl = _holdup(s)
    wm = s.wl + s.wg
    q_m = s.wg / s.rho_g + s.wl / s.rho_l  # ft³/s

    x = _ABSCISSA_COEF * math.sqrt(s.wg * wm) / (s.mu_g * float(s.d**2.25))
    log_x = math.log10(x)
    if not _LOG_X[0] <= log_x <= _LOG_X[-1]:
        warnings.warn(
            f"Eaton friction-chart abscissa {x:.4g} is outside the chart; "
            "using the end of the curve",
            CorrelationRangeWarning,
            stacklevel=3,
        )
        log_x = min(max(log_x, float(_LOG_X[0])), float(_LOG_X[-1]))
    log_f = float(interp2(s.d, log_x, _D_FT, _LOG_X, _LOG_F))
    f = float(10.0**log_f) / float((s.wl / wm) ** 0.1)
    friction = f * wm * s.vm**2 / (2.0 * GC * s.d * 144.0 * q_m)

    elevation = holdup_elevation(s, hl)
    accel = _acceleration(state, s, q_m)
    return to_result(FieldGradient(friction, elevation, accel, hl, FlowRegime.UNKNOWN))
