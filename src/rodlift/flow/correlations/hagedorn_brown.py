"""Hagedorn & Brown correlation for vertical upward gas-liquid flow.

The liquid holdup comes from three charts in the Duns & Ros dimensionless groups:

* the viscosity-number coefficient ``CN_L`` as a function of ``N_L``;
* the holdup factor ``H_L/ψ`` as a function of
  ``(N_LV / N_GV^0.575) (p/p_a)^0.1 (CN_L / N_D)`` with ``p_a = 14.7`` psia;
* the secondary correction ``ψ`` as a function of ``N_GV N_L^0.380 / N_D^2.14``.

The friction factor is read from the Moody diagram at the two-phase Reynolds number
``Re = ρ_n v_m d / μ_s`` with ``μ_s = μ_L^H_L μ_G^(1-H_L)``, and the friction gradient is
``f ρ_n² v_m² / (2 g_c ρ_s d)`` [HagedornBrown1965]_. The acceleration term is computed
from the kinetic-energy group ``E_k = ρ_s v_m v_sg / (g_c p)`` [BrillMukherjee1999]_.

The chart curves are tabulated and interpolated linearly (``CN_L`` log-log, ``H_L/ψ``
against the logarithm of its abscissa, ``ψ`` linear); outside the charts the end values
are used.

References
----------
.. [HagedornBrown1965] Hagedorn, A.R. and Brown, K.E. (1965). "Experimental study of
   pressure gradients occurring during continuous two-phase flow in small-diameter
   vertical conduits." *J. Pet. Technol.*, 17(4), 475-484.
.. [BrillBeggs1991] Brill, J.P. and Beggs, H.D. (1991). *Two-Phase Flow in Pipes*,
   6th ed. University of Tulsa.
.. [BrillMukherjee1999] Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in
   Wells*. SPE Monograph 17, Society of Petroleum Engineers, Richardson, TX.
.. [GriffithWallis1961] Griffith, P. and Wallis, G.B. (1961). "Two-phase slug flow."
   *J. Heat Transfer*, 83(3), 307-318.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Final

from rodlift.flow._field import (
    GC,
    RE_FIELD,
    FieldGradient,
    FieldState,
    kinetic_acceleration,
    to_field,
    to_result,
)
from rodlift.flow.correlations._common import griffith_bubble
from rodlift.flow.friction import moody_friction_factor
from rodlift.flow.single_phase import single_phase_gradient
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["hagedorn_brown", "hagedorn_brown_modified"]

# CN_L chart: log10(N_L) -> log10(CN_L)
_CNL_X: Final = (
    -2.7043, -2.5265, -2.3902, -2.2907, -2.1752, -2.0501, -1.9378, -1.8302, -1.7209,
    -1.6165, -1.5039, -1.3783, -1.2894, -1.1828, -1.0906, -0.98399, -0.91778, -0.85167,
    -0.76299, -0.68728, -0.60200, -0.50877, -0.42371, -0.36447, -0.30835,
)  # fmt: skip
_CNL_Y: Final = (
    -2.7180, -2.7018, -2.6834, -2.6692, -2.6521, -2.6288, -2.6100, -2.5865, -2.5582,
    -2.5299, -2.4907, -2.4422, -2.3901, -2.3224, -2.2593, -2.1979, -2.1596, -2.1275,
    -2.0848, -2.0529, -2.0227, -1.9958, -1.9798, -1.9775, -1.9705,
)  # fmt: skip
# psi chart (linear axes): N_GV N_L^0.38 / N_D^2.14 -> psi
_PSI_X: Final = (
    0.010279, 0.011455, 0.015339, 0.017831, 0.019996, 0.021733, 0.023152, 0.024775,
    0.025974, 0.027268, 0.028464, 0.029977, 0.031286, 0.032913, 0.034334, 0.036233,
    0.038673, 0.040846, 0.043074, 0.045361, 0.047596, 0.049671, 0.052228, 0.054304,
    0.056806, 0.059208, 0.062142, 0.064599, 0.066948, 0.069189, 0.072340, 0.075065,
    0.077201, 0.080301, 0.083935, 0.086821, 0.089227,
)  # fmt: skip
_PSI_Y: Final = (
    0.99928, 1.0010, 1.0217, 1.0433, 1.0707, 1.0980, 1.1234, 1.1595, 1.1932, 1.2396,
    1.2784, 1.3224, 1.3569, 1.3954, 1.4246, 1.4598, 1.4896, 1.5177, 1.5440, 1.5652,
    1.5831, 1.6000, 1.6185, 1.6346, 1.6546, 1.6652, 1.6796, 1.6878, 1.6973, 1.7080,
    1.7179, 1.7264, 1.7335, 1.7410, 1.7500, 1.7574, 1.7622,
)  # fmt: skip
# Holdup chart: log10(1e5 * holdup abscissa) -> H_L / psi
_HL_X: Final = (
    -0.64222, -0.52497, -0.38160, -0.24840, -0.12819, -0.013074, 0.099315, 0.23760,
    0.38097, 0.50855, 0.62891, 0.72603, 0.85763, 0.97365, 1.0771, 1.1967, 1.2954,
    1.4292, 1.5394, 1.6254, 1.7202, 1.8094, 1.8877, 1.9842, 2.0619, 2.1548, 2.2817,
    2.4053, 2.5337, 2.6325, 2.7130,
)  # fmt: skip
_HL_Y: Final = (
    0.048523, 0.061429, 0.078107, 0.096938, 0.11490, 0.13394, 0.15097, 0.16873, 0.18541,
    0.19819, 0.21819, 0.23846, 0.27054, 0.30179, 0.33827, 0.38170, 0.42434, 0.48593,
    0.54270, 0.58753, 0.64550, 0.69843, 0.74437, 0.79112, 0.82789, 0.86144, 0.89969,
    0.92882, 0.95178, 0.96082, 0.96601,
)  # fmt: skip
_P_ATM: Final = 14.7  # psia, reference pressure of the holdup chart


def _interp_clamped(xs: Sequence[float], ys: Sequence[float], x: float) -> float:
    """Piecewise-linear interpolation, constant beyond the end points."""
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    i = 1
    while x >= xs[i]:
        i += 1
    x0, x1, y0, y1 = xs[i - 1], xs[i], ys[i - 1], ys[i]
    return y0 + (y1 - y0) / (x1 - x0) * (x - x0)


def _holdup(s: FieldState) -> float:
    """Hagedorn & Brown chart holdup ``ψ (H_L/ψ)``, not limited."""
    n_l, n_lv, n_gv, n_d = s.n_l, s.n_lv, s.n_gv, s.n_d
    cnl = 10.0 ** _interp_clamped(_CNL_X, _CNL_Y, math.log10(n_l))
    xb = n_gv * n_l**0.38 / n_d**2.14
    psi = 1.0 if xb <= _PSI_X[0] else _interp_clamped(_PSI_X, _PSI_Y, xb)
    xa = (n_lv / n_gv**0.575) * (s.p / _P_ATM) ** 0.1 * (cnl / n_d) * 1.0e5
    hl_psi = _interp_clamped(_HL_X, _HL_Y, math.log10(xa))
    return float(hl_psi * psi)


def _hagedorn_brown(s: FieldState, *, modified: bool) -> FieldGradient:
    if modified:
        # Griffith bubble-flow limit (Brill & Beggs modification)
        lb = max(1.071 - 0.2218 * s.vm**2 / s.d, 0.13)
        if s.vsg / s.vm < lb:
            return griffith_bubble(s)

    hl = min(_holdup(s), 1.0)
    if modified:
        hl = max(hl, s.lam)

    rho_s = s.rho_l * hl + s.rho_g * (1.0 - hl)
    elevation = rho_s * math.sin(s.theta) / 144.0

    mu_s = float(s.mu_l**hl * s.mu_g ** (1.0 - hl))
    rho_n = s.rho_ns
    re = RE_FIELD * rho_n * s.vm * s.d / mu_s
    f = moody_friction_factor(re, s.ed)
    friction = f * rho_n**2 * s.vm**2 / (2.0 * GC * rho_s * s.d * 144.0)

    ek = rho_s * s.vm * s.vsg / (GC * s.p * 144.0)
    _, accel = kinetic_acceleration(elevation, friction, ek)
    return FieldGradient(friction, elevation, accel, hl, FlowRegime.UNKNOWN)


def hagedorn_brown(state: FlowState) -> GradientResult:
    """Original Hagedorn & Brown (1965) correlation [HagedornBrown1965]_.

    Holdup from the three published charts (it can fall below the no-slip holdup, a
    known weakness of the original method; it is limited to 1). Friction from the Moody
    friction factor at the two-phase Reynolds number, acceleration from ``E_k``
    (capped at 0.95 near critical flow). The correlation identifies no flow regime.

    Developed for vertical upward flow; for an inclined pipe only the elevation term
    uses the inclination. Single-phase states are delegated to
    :func:`rodlift.flow.single_phase_gradient`.
    """
    if state.vsl == 0.0 or state.vsg == 0.0:
        return single_phase_gradient(state)
    return to_result(_hagedorn_brown(to_field(state), modified=False))


def hagedorn_brown_modified(state: FlowState) -> GradientResult:
    """Hagedorn & Brown with the Brill & Beggs modifications [BrillBeggs1991]_.

    * Bubble flow, when the no-slip gas fraction ``λ_G`` is below
      ``L_B = 1.071 - 0.2218 v_m²/d`` (``v_m`` in ft/s, ``d`` in ft; ``L_B ≥ 0.13``), is
      computed with the Griffith & Wallis slip model [GriffithWallis1961]_ and reported
      as :attr:`~rodlift.flow.FlowRegime.BUBBLE`.
    * Otherwise the chart holdup is not allowed below the no-slip holdup
      [BrillMukherjee1999]_ and the regime is reported as unknown.

    Otherwise identical to :func:`hagedorn_brown`.
    """
    if state.vsl == 0.0 or state.vsg == 0.0:
        return single_phase_gradient(state)
    return to_result(_hagedorn_brown(to_field(state), modified=True))
