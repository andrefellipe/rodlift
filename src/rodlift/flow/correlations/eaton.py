"""Eaton et al. (1967) method for gas-liquid flow in horizontal pipelines.

Holdup from Eaton's holdup correlation (:func:`rodlift.flow.holdup.eaton`); friction
from Eaton's two-phase friction-factor chart; acceleration from the change in kinetic
energy of each phase between the segment ends (energy balance).

Friction: ``dp/dL = f W_m v_m² / (2 g_c d q_m)`` (``W_m/q_m`` is the no-slip mixture
density), where ``f (W_L/W_m)^0.1`` is read from Eaton's chart against
``0.057 (W_g W_m)^0.5 / (μ_g d^2.25)`` (mass rates in lbm/s, gas viscosity in
lbm/(ft·s), diameter in ft) for the tested diameters of 2, 4 and 17 in, interpolated
linearly in diameter [BrillBeggs1991]_. A smaller pipe takes the curve of 2 in. and a
larger one that of 17 in., with a ``CorrelationRangeWarning``: [BrillBeggs1991]_
report that the correlation "should not be used for pipe diameters less than 2 inches"
(p. 4-35, after Hernandez and Brill) and that a chart extended to 32 in. gave less
pressure loss than the gas alone (p. 4-37).

The chart ([BrillBeggs1991]_, Fig. 4.1) has one straight line for the three diameters
from an abscissa of about 4,000 to 7×10⁴, and a curve for each diameter from there to
2×10⁶. The abscissa falls with the gas rate, and the chart has no limit of liquid
alone: on the straight line ``f (W_L/W_m)^0.1`` rises from 0.07 to 7 as the gas
vanishes, where a Moody friction factor is 0.02 to 0.03. [BrillBeggs1991]_ report
that the straight line "is probably incorrect" (p. 4-35, after Hernandez and Brill)
and that the correlation "predicts an extremely large friction factor as single-phase
liquid flow is approached" (p. 4-37). What rodlift does, with a
``CorrelationRangeWarning`` in each of the three cases:

* on the straight line the chart is taken as it is drawn;
* below the chart, where it has no line, the friction factor is that of the
  homogeneous mixture, the Moody factor at the no-slip Reynolds number and the pipe's
  relative roughness, which becomes that of the liquid alone as the gas vanishes;
* above the chart the end of the curve is used.

So the friction gradient meets that of single-phase liquid when the gas is too little
for the chart, and jumps where the chart begins to apply: its first point has a
friction factor of 7, some hundreds of times a Moody factor.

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
from typing import Final

import numpy as np

from rodlift._interp import interp2
from rodlift._report import once, report, report_reading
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
from rodlift.flow.correlations.dukler import _holdup_elevation, _segment_ends
from rodlift.flow.friction import moody_friction_factor
from rodlift.flow.holdup import _FIELD_METHODS
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["eaton"]

_holdup = _FIELD_METHODS["eaton"]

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
_X_CURVES: Final = 7.0e4
"""Abscissa at which the straight line ends and the curves of the three diameters begin."""
_D_SLACK: Final = 0.05
"""Margin on the tested diameters: a pipe of 2 in. nominal may be a little under 2 in."""
_OUTSIDE_DIAMETERS: Final = (
    "Eaton's method was developed in pipes of 2, 4 and 17 in. (51 to 432 mm), and this pipe "
    "is outside them: its friction chart is read on the curve of the nearest of those "
    "diameters (Brill & Beggs 1991 advise against the method under 2 in. and report too "
    "little friction from a chart extended to 32 in.)"
)


def _velocities(s: FieldState) -> tuple[float, float]:
    """In-situ liquid and gas velocities, ft/s, from Eaton's holdup.

    At a single-phase segment end both phases move at the mixture velocity.
    """
    if not is_two_phase(s.lam):
        return s.vm, s.vm
    hl = _holdup(s)
    return s.vsl / hl, s.vsg / (1.0 - hl)


def _acceleration(state: FlowState, s: FieldState, q_m: float) -> float:
    ends = _segment_ends(state)
    if ends is None:
        return 0.0
    up, down, length = ends
    vl_u, vg_u = _velocities(up)
    vl_d, vg_d = _velocities(down)
    work = s.wl * (vl_d**2 - vl_u**2) + s.wg * (vg_d**2 - vg_u**2)
    return work / (2.0 * GC * length * 144.0 * q_m)


@two_phase
@once  # the holdup is read at the state and at the two ends of its segment
def eaton(state: FlowState) -> GradientResult:
    """Eaton et al. method for horizontal pipelines [Eaton1967]_.

    See the module description for the friction, holdup and acceleration terms.

    Warns
    -----
    CorrelationRangeWarning
        If the abscissa of the friction chart is below the chart (under 4,000: the
        friction factor of the homogeneous mixture is used), on its straight line
        (under 7×10⁴: the chart is used, and its friction factors there are reported
        to be too high), or above the chart (over 2×10⁶: the end of the curve is used).
        If the pipe is smaller than 2 in. or larger than 17 in., the diameters of the
        tests (with a margin of 5 %): the chart is read on the curve of the nearest.
        If the flow is beyond an end of the holdup chart, at the state or at an end of
        its segment (see :func:`rodlift.flow.holdup.eaton`).
    """
    s = to_field(state)
    if not _D_FT[0] * (1.0 - _D_SLACK) <= s.d <= _D_FT[-1] * (1.0 + _D_SLACK):
        # The same text for every state, so that a traverse says it once.
        report(_OUTSIDE_DIAMETERS, CorrelationRangeWarning)
    hl = _holdup(s)
    wm = s.wl + s.wg
    q_m = s.wg / s.rho_g + s.wl / s.rho_l  # ft³/s

    x = _ABSCISSA_COEF * math.sqrt(s.wg * wm) / (s.mu_g * float(s.d**2.25))
    log_x = math.log10(x)
    if log_x < _LOG_X[0]:
        report_reading(
            "Eaton friction-chart abscissa {:.4g} is below the chart, which starts at 4000; "
            "using the friction factor of the homogeneous mixture",
            CorrelationRangeWarning,
            x,
        )
        f = moody_friction_factor(s.re_ns, s.ed)
    else:
        if log_x > _LOG_X[-1]:
            report_reading(
                "Eaton friction-chart abscissa {:.4g} is above the chart, which ends at 2e6; "
                "using the end of the curve",
                CorrelationRangeWarning,
                x,
            )
            log_x = float(_LOG_X[-1])
        elif x < _X_CURVES:
            # The same text for every state, so that a traverse says it once.
            report(
                "Eaton's friction chart is used on its straight line (abscissa below 7e4), "
                "where its friction factors are reported to be too high (Brill & Beggs 1991)",
                CorrelationRangeWarning,
            )
        d_chart = min(max(s.d, float(_D_FT[0])), float(_D_FT[-1]))
        log_f = float(interp2(d_chart, log_x, _D_FT, _LOG_X, _LOG_F))
        f = float(10.0**log_f) / float((s.wl / wm) ** 0.1)
    friction = f * wm * s.vm**2 / (2.0 * GC * s.d * 144.0 * q_m)

    elevation = _holdup_elevation(s, hl)
    accel = _acceleration(state, s, q_m)
    return to_result(FieldGradient(friction, elevation, accel, hl, FlowRegime.UNKNOWN))
