"""Griffith, Lau, Hon & Pearson correlation for inclined and vertical wells.

References
----------
.. [Griffith1973] Griffith, P., Lau, C.W., Hon, P.C. and Pearson, J.F. (1973). *Two
   Phase Pressure Drop in Inclined and Vertical Pipes*. Technical Report No. 81, Heat
   Transfer Laboratory, Massachusetts Institute of Technology, Cambridge, MA.
.. [BrillBeggs1991] Brill, J.P. and Beggs, H.D. (1991). *Two-Phase Flow in Pipes*,
   6th ed. University of Tulsa.
"""

from __future__ import annotations

import math
from typing import Final

from rodlift._interp import interp1, interp2
from rodlift._report import report
from rodlift.exceptions import CorrelationRangeWarning
from rodlift.flow._field import G_FT, GC, RE_FIELD, FieldGradient, FieldState, to_field, to_result
from rodlift.flow.correlations._common import require_lighter_gas, two_phase
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["pearson"]

# Friction parameter log10(S) versus gas mass fraction (%) and log10(ρ_L/ρ_G).
_S_QUALITY: Final = (
    1.0, 1.5, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 15.0, 20.0, 30.0, 40.0, 50.0,
    60.0, 70.0, 80.0, 90.0, 100.0,
)  # fmt: skip
_S_LOG_RATIO: Final = (0.722, 1.0, 1.301, 1.603, 2.0, 2.217, 2.477, 2.9)
_S_COLUMNS: Final = (
    (0.000, 0.000, 0.000, 0.015, 0.031, 0.031, 0.031, 0.031, 0.031, 0.031, 0.031, 0.092,
     0.092, 0.153, 0.215, 0.261, 0.284, 0.323, 0.323, 0.392, 0.453),
    (0.030, 0.030, 0.046, 0.061, 0.092, 0.123, 0.138, 0.161, 0.184, 0.200, 0.215, 0.307,
     0.361, 0.476, 0.553, 0.661, 0.707, 0.769, 0.830, 0.877, 0.923),
    (0.092, 0.123, 0.138, 0.184, 0.231, 0.276, 0.315, 0.353, 0.407, 0.430, 0.477, 0.576,
     0.669, 0.807, 0.930, 1.030, 1.100, 1.153, 1.215, 1.284, 1.323),
    (0.200, 0.238, 0.277, 0.354, 0.431, 0.484, 0.546, 0.592, 0.646, 0.692, 0.723, 0.846,
     0.953, 1.107, 1.230, 1.330, 1.423, 1.476, 1.538, 1.592, 1.630),
    (0.338, 0.423, 0.500, 0.615, 0.715, 0.784, 0.853, 0.900, 0.961, 1.000, 1.038, 1.184,
     1.292, 1.461, 1.584, 1.676, 1.769, 1.830, 1.876, 1.923, 1.972),
    (0.430, 0.584, 0.677, 0.815, 0.907, 0.984, 1.046, 1.100, 1.161, 1.207, 1.253, 1.415,
     1.507, 1.692, 1.807, 1.892, 1.976, 2.046, 2.107, 2.138, 2.184),
    (0.554, 0.738, 0.838, 0.977, 1.084, 1.153, 1.215, 1.269, 1.323, 1.384, 1.430, 1.600,
     1.715, 1.900, 2.023, 2.123, 2.200, 2.276, 2.330, 2.369, 2.415),
    (0.831, 0.938, 1.030, 1.160, 1.246, 1.338, 1.407, 1.523, 1.561, 1.600, 1.653, 1.884,
     2.000, 2.207, 2.307, 2.484, 2.600, 2.692, 2.715, 2.769, 2.830),
)  # fmt: skip
# table[i][j] = log10 S at quality i, density ratio j
_S_TABLE: Final = tuple(tuple(col[i] for col in _S_COLUMNS) for i in range(len(_S_QUALITY)))

# Slug-flow drift coefficient K(θ), v_d = K sqrt(g d), θ in degrees from horizontal
_K_ANGLE: Final = (0.0, 2.0, 4.0, 6.0, 10.0, 15.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0)
_K: Final = (0.0, 0.2, 0.3, 0.4, 0.5, 0.6, 0.68, 0.75, 0.78, 0.78, 0.75, 0.66, 0.48, 0.3)

# Annular-flow slip ratio: log10(v_G/v_L) versus log10(ρ_L/ρ_G)
_SLIP_X: Final = (0.0, 1.3, 1.7, 2.3, 2.6, 2.845, 3.0)
_SLIP_Y: Final = (0.0, 0.23, 0.3, 0.447, 0.556, 0.653, 0.716)

_LAMINAR: Final = 2100.0
"""Reynolds number up to which the liquid is laminar (that of the Moody factor here)."""
_LAMINAR_SLUG: Final = (
    "Griffith, Lau, Hon & Pearson: the friction factor of the method is for turbulent flow, "
    "and the liquid of this slug flow is laminar (Reynolds number of the mixture velocity "
    "with the liquid up to 2,100); its authors expect a considerable error there"
)
_DENSER_GAS: Final = (
    "Griffith, Lau, Hon & Pearson: the chart of Thom's friction multiplier starts at a liquid "
    "5.3 times as dense as the gas (Fig. 6 of the report), and the gas of this flow is denser "
    "than that: the chart is extended in a straight line"
)
_LIGHTER_GAS: Final = (
    "Griffith, Lau, Hon & Pearson: the chart of Thom's friction multiplier ends at a liquid "
    "794 times as dense as the gas (Fig. 6 of the report), and the gas of this flow is lighter "
    "than that: the chart is extended in a straight line"
)


def _pearson(s: FieldState) -> FieldGradient:
    require_lighter_gas(s, "Griffith, Lau, Hon & Pearson")
    theta_deg = math.degrees(s.theta)
    quality = 100.0 * s.wg / (s.wl + s.wg)  # gas mass fraction, %
    log_ratio = math.log10(s.rho_l / s.rho_g)

    # Flow pattern (dimensionless velocities v sqrt(ρ / (g d Δρ)))
    scale = G_FT * s.d * (s.rho_l - s.rho_g)
    n_l = s.vsl * math.sqrt(s.rho_l / scale)
    n_g = s.vsg * math.sqrt(s.rho_g / scale)
    # Slug/annular transition (TR-81, Eqs. 4-5): above N_L = 1.5 annular flow needs
    # v_sg >= (7 + 0.06 ρ_L/ρ_G) v_sl (superficial velocities); below, N_G >= 0.9 + 0.6 N_L.
    if n_l > 1.5:
        annular = s.vsg >= (7.0 + 0.06 * s.rho_l / s.rho_g) * s.vsl
    else:
        annular = n_g >= 0.9 + 0.6 * n_l
    regime = FlowRegime.ANNULAR if annular else FlowRegime.SLUG

    if regime == FlowRegime.SLUG:
        k = math.copysign(float(interp1(abs(theta_deg), _K_ANGLE, _K)), theta_deg)
        v_drift = k * math.sqrt(G_FT * s.d)
        hl = 1.0 - s.vsg / (1.15 * s.vm + v_drift)
    else:
        slip = 10.0 ** float(interp1(log_ratio, _SLIP_X, _SLIP_Y))
        hl = slip * s.vsl / (s.vsg + slip * s.vsl)
    hl = min(max(hl, 0.0), 1.0)  # downward drift can push the slug holdup out of [0, 1]

    # The lowest curve of the chart is that of 1 % of gas by mass. With less gas the
    # multiplier goes to 1, its value for the liquid alone, in proportion to the gas, as
    # the multiplier of a homogeneous flow does.
    on_chart = min(max(quality, _S_QUALITY[0]), _S_QUALITY[-1])
    # The chart has no column beyond its two ends, and is read on the line through the
    # last two. The same text for every state, so that a traverse says it once.
    if log_ratio < _S_LOG_RATIO[0]:
        report(_DENSER_GAS, CorrelationRangeWarning)
    elif log_ratio > _S_LOG_RATIO[-1]:
        report(_LIGHTER_GAS, CorrelationRangeWarning)
    s_factor = 10.0 ** float(interp2(on_chart, log_ratio, _S_QUALITY, _S_LOG_RATIO, _S_TABLE))
    if quality < _S_QUALITY[0]:
        s_factor = 1.0 + (s_factor - 1.0) * quality / _S_QUALITY[0]
    rho_n = s.rho_ns
    rho_s = s.rho_l * hl + s.rho_g * (1.0 - hl)
    re = RE_FIELD * rho_n * s.vm * s.d / s.mu_l
    f = 0.184 / re**0.20
    # TR-81 Eq. 4: liquid-only friction at the mixture mass flux G = ρ_n v_m, times r_f.
    friction = f * (rho_n * s.vm) ** 2 * s_factor / (2.0 * GC * s.rho_l * s.d) / 144.0
    elevation = rho_s * math.sin(s.theta) / 144.0
    return FieldGradient(friction, elevation, 0.0, hl, regime)


@two_phase
def pearson(state: FlowState) -> GradientResult:
    """Griffith, Lau, Hon & Pearson (1973) correlation for inclined wells [Griffith1973]_.

    * **Flow pattern** (slug or annular; bubble flow is treated as slug flow) from the
      dimensionless velocities ``N = v_s sqrt(ρ/(g d (ρ_L - ρ_G)))``: annular when
      ``N_L > 1.5`` and ``v_sg >= (7 + 0.06 ρ_L/ρ_G) v_sl``, or when ``N_L <= 1.5`` and
      ``N_G >= 0.9 + 0.6 N_L`` (Eqs. 4-5 of the report).
    * **Slug-flow holdup** ``H_L = 1 - v_sg/(1.15 v_m + K sqrt(g d))``, with the drift
      coefficient ``K`` tabulated against inclination (maximum near 45°).
    * **Annular-flow holdup** from a slip ratio ``v_G/v_L`` that depends on the density
      ratio: ``H_L = S_v v_sl/(v_sg + S_v v_sl)``.
    * **Friction** ``4f G² r_f / (2 ρ_L d)``: liquid flowing alone at the mixture mass
      flux ``G = ρ_n v_m`` with the Fanning factor ``f = 0.046 Re^-0.2``, ``Re = G d/μ_L``
      (Eqs. 5.10 and 5.11 of [BrillBeggs1991]_, as the Moody factor ``0.184 Re^-0.2``),
      times Thom's two-phase multiplier ``r_f`` read from a chart against the gas mass
      fraction and the density ratio (Eq. 4 and Fig. 6 of the report). The lowest curve
      of the chart is that of 1 % of gas by mass: with less gas the multiplier goes
      from that curve to 1, its value for the liquid alone, in proportion to the gas
      mass fraction. Acceleration neglected.

    The chart values are digitised from a low-quality figure, so results carry the
    corresponding uncertainty. Developed for upward flow; for downward flow the drift
    velocity is taken against the flow direction. The method leaves out the roughness of
    the pipe, and its friction factor is for turbulent flow.

    Raises
    ------
    CorrelationDomainError
        If the gas is not lighter than the liquid (the dimensionless velocities take
        the root of ``ρ_L − ρ_G``).

    Warns
    -----
    CorrelationRangeWarning
        In slug flow, if the liquid would be laminar at the mixture velocity
        (``ρ_L v_m d/μ_L`` up to 2,100, the criterion of the report): the friction factor
        of the method does not follow the laminar law, and its authors expect a
        considerable error there.
        If the liquid is less than 5.3 times or more than 794 times as dense as the gas,
        the ends of the chart of the multiplier (Fig. 6 of the report): the chart is
        extended there in a straight line, in the logarithms of the multiplier and of
        the density ratio.
    """
    s = to_field(state)
    gradient = _pearson(s)
    if gradient.regime == FlowRegime.SLUG and RE_FIELD * s.rho_l * s.vm * s.d / s.mu_l <= _LAMINAR:
        # The same text for every state, so that a traverse says it once.
        report(_LAMINAR_SLUG, CorrelationRangeWarning)
    return to_result(gradient)
