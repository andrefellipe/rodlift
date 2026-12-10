"""Hagedorn & Brown correlation for vertical upward gas-liquid flow.

The liquid holdup comes from three charts in the Duns & Ros dimensionless groups
(Eq. 14 of [HagedornBrown1965]_):

* the viscosity-number coefficient ``CN_L`` as a function of ``N_L`` (its Fig. 12);
* the holdup factor ``H_L/ψ`` as a function of
  ``(N_LV / N_GV^0.575) (p/p_a)^0.1 (CN_L / N_D)`` (Fig. 13), with ``p_a = 14.7`` psia:
  the paper says atmospheric pressure, and the number is that of [BrillMukherjee1999]_;
* the secondary correction ``ψ`` as a function of ``N_GV N_L^0.380 / N_D^2.14`` (Fig. 9).

The friction factor is read from the Moody diagram at the two-phase Reynolds number
``Re = ρ_n v_m d / μ_s`` with ``μ_s = μ_L^H_L μ_G^(1-H_L)``, and the friction gradient is
``f ρ_n² v_m² / (2 g_c ρ_s d)`` [HagedornBrown1965]_: its Eqs. 1, 8 and 12, which the
paper writes for the liquid rate in B/D and the mass that goes with a barrel of liquid.
The acceleration term is computed from the kinetic-energy group
``E_k = ρ_s v_m v_sg / (g_c p)``, with the slip density ([BrillMukherjee1999]_, Eqs. 4.8
and 4.9). :func:`hagedorn_brown_modified` takes the group of Duns & Ros instead,
``E_k = ρ_n v_m v_sg / (g_c p)`` with the no-slip density ([BrillMukherjee1999]_,
Eq. 4.53).

The chart curves are tabulated and interpolated linearly (``CN_L`` log-log, ``H_L/ψ``
against the logarithm of its abscissa, ``ψ`` linear); outside the charts the end values
are used, with a ``CorrelationRangeWarning``. The curves ([BrillBeggs1991]_, Figs. 3.6
to 3.8; [BrillMukherjee1999]_, Figs. 4.2 to 4.4) run from a liquid viscosity number of
0.002 to 0.49 (``CN_L``), from an abscissa of 2.3×10⁻⁶ to 5.2×10⁻³ (``H_L/ψ``, from
0.049 to 0.966) and up to an abscissa of 0.089 (``ψ``, 1 below 0.011 and 1.81 at the
end).

The tables are not quite the curves of the paper's figures. Against Figs. 9, 12 and 13,
read on a scan, the holdup of the tables is lower by 0.003 to 0.02 and the pressure
gradient, by an estimate, about 3 % lower where the charts set the holdup: the
*Verification* page has the comparison under *Differences found*.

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

from rodlift._report import report
from rodlift.exceptions import CorrelationRangeWarning
from rodlift.flow._field import (
    GC,
    RE_FIELD,
    FieldGradient,
    FieldState,
    kinetic_acceleration,
    to_field,
    to_result,
)
from rodlift.flow.correlations._common import griffith_bubble, two_phase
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
# log10 CN_L: mean of the reproductions in Brill & Beggs (1991) and Brill & Mukherjee
# (1999), which agree within 1.3 % on average. Fig. 12 of the paper gives 1.1 % less on
# average (tests/flow/test_hagedorn_brown_charts.py).
_CNL_Y: Final = (
    -2.7035, -2.6954, -2.6776, -2.6655, -2.6463, -2.6234, -2.6012, -2.5767, -2.5451,
    -2.5155, -2.4748, -2.4162, -2.3696, -2.2991, -2.2379, -2.1712, -2.1304, -2.0953,
    -2.0575, -2.0262, -1.9956, -1.9680, -1.9497, -1.9398, -1.9395,
)  # fmt: skip
# psi chart (linear axes): N_GV N_L^0.38 / N_D^2.14 -> psi (Brill & Beggs 1991, Fig. 3.8).
# Fig. 9 of the paper gives up to 0.021 more beyond an abscissa of 0.04.
_PSI_X: Final = (
    0.0108, 0.011582, 0.013537, 0.01458, 0.017577, 0.020314, 0.022009, 0.024224,
    0.028134, 0.030871, 0.031653, 0.03439, 0.036736, 0.041559, 0.045208, 0.049248,
    0.055244, 0.060066, 0.071926, 0.081571, 0.08887,
)  # fmt: skip
_PSI_Y: Final = (
    1, 1.0062, 1.0128, 1.0217, 1.0579, 1.1054, 1.1403, 1.1946,
    1.3484, 1.4338, 1.4551, 1.5133, 1.5546, 1.6131, 1.646, 1.6746,
    1.7104, 1.7332, 1.7762, 1.7964, 1.8081,
)  # fmt: skip
# Holdup chart: log10(1e5 * holdup abscissa) -> H_L / psi. Fig. 13 of the paper gives
# 0.002 to 0.023 more.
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

# What is said at the ends of the charts and of a holdup that upward flow does not allow:
# the same words for every state, so that a traverse says each of them once.
_OUTSIDE_VISCOSITY_NUMBERS: Final = (
    "Hagedorn & Brown: the chart of the coefficient CN_L covers liquid viscosity numbers "
    "from 0.002 to 0.49, and that of this flow is outside them: the coefficient of the "
    "nearest end of the chart is used"
)
_ABOVE_SECONDARY_CHART: Final = (
    "Hagedorn & Brown: the chart of the secondary correction ends at an abscissa of 0.089, "
    "and that of this flow is above it: the correction of the end of the chart, 1.81, is used"
)
_BELOW_HOLDUP_CHART: Final = (
    "Hagedorn & Brown: the holdup chart starts at an abscissa of 2.3e-6, and that of this "
    "flow is below it: the value of the start of the chart, 0.049, is used, whatever the "
    "share of the liquid in the flow"
)
_ABOVE_HOLDUP_CHART: Final = (
    "Hagedorn & Brown: the holdup chart ends at an abscissa of 5.2e-3, and that of this flow "
    "is above it: the value of the end of the chart, 0.966, is used, however little the gas"
)
_BELOW_NO_SLIP: Final = (
    "Hagedorn & Brown: the holdup of the charts is below the no-slip holdup in this flow, "
    "which upward flow does not allow (Brill & Mukherjee 1999); the method is kept as "
    "published, and hagedorn_brown_modified takes the no-slip holdup there"
)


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
    log_nl = math.log10(n_l)
    if not _CNL_X[0] <= log_nl <= _CNL_X[-1]:
        report(_OUTSIDE_VISCOSITY_NUMBERS, CorrelationRangeWarning)
    cnl = 10.0 ** _interp_clamped(_CNL_X, _CNL_Y, log_nl)
    xb = n_gv * n_l**0.38 / n_d**2.14
    if xb > _PSI_X[-1]:
        report(_ABOVE_SECONDARY_CHART, CorrelationRangeWarning)
    psi = 1.0 if xb <= _PSI_X[0] else _interp_clamped(_PSI_X, _PSI_Y, xb)
    xa = (n_lv / n_gv**0.575) * (s.p / _P_ATM) ** 0.1 * (cnl / n_d) * 1.0e5
    log_xa = math.log10(xa)
    if log_xa < _HL_X[0]:
        report(_BELOW_HOLDUP_CHART, CorrelationRangeWarning)
    elif log_xa > _HL_X[-1]:
        report(_ABOVE_HOLDUP_CHART, CorrelationRangeWarning)
    hl_psi = _interp_clamped(_HL_X, _HL_Y, log_xa)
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
    elif hl < s.lam:
        report(_BELOW_NO_SLIP, CorrelationRangeWarning)

    rho_s = s.rho_l * hl + s.rho_g * (1.0 - hl)
    elevation = rho_s * math.sin(s.theta) / 144.0

    mu_s = float(s.mu_l**hl * s.mu_g ** (1.0 - hl))
    rho_n = s.rho_ns
    re = RE_FIELD * rho_n * s.vm * s.d / mu_s
    f = moody_friction_factor(re, s.ed)
    friction = f * rho_n**2 * s.vm**2 / (2.0 * GC * rho_s * s.d * 144.0)

    # The original: Eq. 4.9 of Brill & Mukherjee, with the slip density. The modified method:
    # the term of Duns & Ros, with the no-slip density (their Eq. 4.53 and p. 30).
    ek = (rho_n if modified else rho_s) * s.vm * s.vsg / (GC * s.p * 144.0)
    _, accel, capped = kinetic_acceleration(elevation, friction, ek)
    return FieldGradient(friction, elevation, accel, hl, FlowRegime.UNKNOWN, capped)


@two_phase
def hagedorn_brown(state: FlowState) -> GradientResult:
    """Original Hagedorn & Brown (1965) correlation [HagedornBrown1965]_.

    Holdup from the three published charts (it can fall below the no-slip holdup, a
    known weakness of the original method; it is limited to 1). Friction from the Moody
    friction factor at the two-phase Reynolds number, acceleration from ``E_k`` with the
    slip density (capped at 0.95 near critical flow, which the result reports as
    ``critical_flow``). The correlation identifies no flow regime.

    That term "was not used by Hagedorn and Brown to analyze their data and is known to
    overpredict acceleration" ([BrillMukherjee1999]_, p. 30). Where the gas moves fast,
    as at the wellhead of a well with much gas or a low wellhead pressure, the slip
    density can be many times the no-slip one, and this method then stops a traverse in
    critical flow where :func:`hagedorn_brown_modified` marches on.

    Developed for vertical upward flow; for an inclined pipe only the elevation term
    uses the inclination. Single-phase states are delegated to
    :func:`rodlift.flow.single_phase_gradient`.

    Warns
    -----
    CorrelationRangeWarning
        If the holdup of the charts is below the no-slip holdup, which upward flow does
        not allow: "liquid cannot travel faster than the gas phase", and the value "must
        be replaced with one that is physically possible" ([BrillMukherjee1999]_, p. 30).
        The method is kept as published; :func:`hagedorn_brown_modified` takes the
        no-slip holdup there.
        If a chart is left at one of its ends (see the module description): the value
        of that end is used.
    """
    if state.vsl == 0.0 or state.vsg == 0.0:
        return single_phase_gradient(state)
    return to_result(_hagedorn_brown(to_field(state), modified=False))


@two_phase
def hagedorn_brown_modified(state: FlowState) -> GradientResult:
    """Hagedorn & Brown with the modifications of [BrillBeggs1991]_ and [BrillMukherjee1999]_.

    * Bubble flow, when the no-slip gas fraction ``λ_G`` is below
      ``L_B = 1.071 - 0.2218 v_m²/d`` (``v_m`` in ft/s, ``d`` in ft; ``L_B ≥ 0.13``), is
      computed with the Griffith & Wallis slip model [GriffithWallis1961]_ and reported
      as :attr:`~rodlift.flow.FlowRegime.BUBBLE`.
    * Otherwise the chart holdup is not allowed below the no-slip holdup
      [BrillMukherjee1999]_ and the regime is reported as unknown.
    * The acceleration term is that of Duns & Ros, ``E_k = ρ_n v_m v_sg / (g_c p)`` with
      the no-slip density ([BrillMukherjee1999]_, Eq. 4.53), in the place of the term of
      the original method: the fourth modification of [BrillMukherjee1999]_ (p. 30),
      which says that the original term "was not used by Hagedorn and Brown to analyze
      their data and is known to overpredict acceleration".

    The third modification of that page, the method of Duns & Ros wherever it predicts
    mist or transition flow, is not taken: the book gives it no physical justification.
    Otherwise identical to :func:`hagedorn_brown`.

    Warns
    -----
    CorrelationRangeWarning
        Outside bubble flow, if a chart is left at one of its ends (see the module
        description): the value of that end is used.
    """
    if state.vsl == 0.0 or state.vsg == 0.0:
        return single_phase_gradient(state)
    return to_result(_hagedorn_brown(to_field(state), modified=True))
