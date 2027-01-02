"""Liquid-holdup correlations for gas-liquid flow in horizontal pipes.

Each function takes a :class:`~rodlift.flow.FlowState` and returns the in-situ liquid
volume fraction ``H_L``; :func:`liquid_holdup` selects one by name. These holdups are
used by the horizontal pressure-loss methods (Dukler, Eaton, Lockhart & Martinelli,
Oliemans) but can be combined with any other method.

Chart-based correlations are evaluated from digitised curves by piecewise-linear
interpolation with linear extrapolation beyond the tabulated range. (How Dukler's chart
is read between its curves is said at :func:`dukler`.) The holdups of Hughmark, Eaton and
Dukler say where a flow is beyond an end of their chart, with a
``CorrelationRangeWarning`` whose text is the same for every such flow (see each
function): Hughmark's and Eaton's are held at the value of the end, Dukler's is extended.

References
----------
.. [Hughmark1962] Hughmark, G.A. (1962). "Holdup in gas-liquid flow."
   *Chem. Eng. Prog.*, 58(4), 62-65.
.. [LockhartMartinelli1949] Lockhart, R.W. and Martinelli, R.C. (1949). "Proposed
   correlation of data for isothermal two-phase, two-component flow in pipes."
   *Chem. Eng. Prog.*, 45(1), 39-48.
.. [BeggsBrill1973] Beggs, H.D. and Brill, J.P. (1973). "A study of two-phase flow in
   inclined pipes." *J. Pet. Technol.*, 25(5), 607-617.
.. [Chawla1968] Chawla, J.M. (1968). "Reibungsdruckabfall bei der Strömung von
   Flüssigkeits-Gas-Gemischen in waagerechten Rohren." *Forschung auf dem Gebiete des
   Ingenieurwesens*, 34(2), 47-54.
.. [Chawla1969] Chawla, J.M. (1969). "Flüssigkeitsinhalt in Rohren für
   Flüssigkeits/Gas-Gemische bei der Zweiphasenströmung." *Chem.-Ing.-Tech.*, 41(5-6),
   328-330. doi:10.1002/cite.330410520.
.. [Eaton1967] Eaton, B.A., Andrews, D.E., Knowles, C.R., Silberberg, I.H. and
   Brown, K.E. (1967). "The prediction of flow patterns, liquid holdup and pressure
   losses occurring during continuous two-phase flow in horizontal pipelines."
   *J. Pet. Technol.*, 19(6), 815-828.
.. [Dukler1964b] Dukler, A.E., Wicks, M. and Cleveland, R.G. (1964). "Frictional
   pressure drop in two-phase flow: B. An approach through similarity analysis."
   *AIChE J.*, 10(1), 44-51.
.. [MinamiBrill1987] Minami, K. and Brill, J.P. (1987). "Liquid holdup in wet-gas
   pipelines." *SPE Prod. Eng.*, 2(1), 36-44.
   The general correlation (Eq. 5, "Correlation 2", 0 < H_L < 1) on the group of
   Eq. 1, with the holdups that Tables 1 and 2 print for the runs of the paper; also
   reproduced in [Garcia2005]_ (Eq. A.34) and [Mathure2010]_. The separate wet-gas
   correlation (Eqs. 2 and 3) is not implemented.
.. [Garcia2005] García, F., García, J.M. and Joseph, D.D. (2005). "Composite power law
   holdup correlations in horizontal pipes." *Int. J. Multiphase Flow*, 31, 1276-1303.
.. [Mathure2010] Mathure, N. (2010). *Study of Flow Patterns and Void Fraction in
   Horizontal Two-Phase Flow*. MS thesis, Oklahoma State University.
.. [BrillBeggs1991] Brill, J.P. and Beggs, H.D. (1991). *Two-Phase Flow in Pipes*,
   6th ed. University of Tulsa.
.. [BrillMukherjee1999] Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in
   Wells*. SPE Monograph Vol. 17, Richardson, TX.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Callable, Sequence
from typing import Final, Literal, TypeAlias

import numpy as np

from rodlift._interp import interp1, interp2
from rodlift._methods import resolve
from rodlift._report import report
from rodlift.exceptions import ConvergenceWarning, CorrelationRangeWarning
from rodlift.flow._field import G_FT, RE_FIELD, FieldState, to_field
from rodlift.flow.friction import moody_friction_factor
from rodlift.flow.patterns import _bisect
from rodlift.flow.state import FlowState

__all__ = [
    "HOLDUP_METHODS",
    "HoldupMethod",
    "beggs_brill",
    "chawla",
    "dukler",
    "eaton",
    "hughmark",
    "liquid_holdup",
    "lockhart_martinelli",
    "minami_brill",
]

_COMMERCIAL_ROUGHNESS_FT: Final = 0.00015
"""Wall roughness of commercial steel pipe, ft, used by the chart methods."""

_MAX_ITER: Final = 200


# --------------------------------------------------------------------------- #
# Hughmark
# --------------------------------------------------------------------------- #
_HUGHMARK_RANGE: Final = (1.0, 100.0)
"""Ends of ``Z`` on Hughmark's curve of the flow factor ``K`` ([BrillBeggs1991]_, Fig. 4.11)."""
_HUGHMARK_BELOW: Final = (
    "Hughmark's curve of the flow factor K starts at Z = 1, and Z of this flow is below it: "
    "the factor of the start of the curve, 0.11, is used"
)
_HUGHMARK_ABOVE: Final = (
    "Hughmark's curve of the flow factor K ends at Z = 100, and Z of this flow is above it: "
    "the factor of the end of the curve, 0.98, is used"
)


def _hughmark_k(z: float) -> float:
    """Hughmark's flow factor K(Z), polynomial fit of the published curve, 1 <= Z <= 100."""
    z = min(max(z, _HUGHMARK_RANGE[0]), _HUGHMARK_RANGE[1])
    if z <= 10.0:
        return -0.163673 + 0.310372 * z - 0.0352491 * z**2 + 0.001366 * z**3
    return 0.726662 + 0.0063636 * z - 7.63565e-5 * z**2 + 3.80839e-7 * z**3


def _hughmark(s: FieldState) -> float:
    lam = s.lam
    g_m = s.rho_ns * s.vm  # mass flux, lbm/(ft² s)
    fr_term = float(s.froude**0.125) / float(lam**0.25)
    hl = lam
    for _ in range(_MAX_ITER):
        mu = s.mu_g * (1.0 - hl) + s.mu_l * hl
        re = RE_FIELD * g_m * s.d / mu
        z = float(re ** (1.0 / 6.0)) * fr_term
        new = 1.0 - _hughmark_k(z) * (1.0 - lam)
        if abs(new - hl) <= 1.0e-12:
            # Said of the holdup that is returned (Z moves a little with the holdup of
            # each pass), in the same words for every state: a traverse says it once.
            if z < _HUGHMARK_RANGE[0]:
                report(_HUGHMARK_BELOW, CorrelationRangeWarning)
            elif z > _HUGHMARK_RANGE[1]:
                report(_HUGHMARK_ABOVE, CorrelationRangeWarning)
            return new
        hl = new
    report("Hughmark holdup iteration did not converge", ConvergenceWarning)
    return hl


# --------------------------------------------------------------------------- #
# Lockhart & Martinelli
# --------------------------------------------------------------------------- #
# log10(X) -> log10(H_L)
_LM_LOG_X: Final = np.array(
    [-1.76829, -1.31707, -0.48780, -0.28049, -0.17070, -0.04878, 0.18536, 0.39024, 1.0]
)
_LM_LOG_HL: Final = np.array(
    [-1.86585, -1.50000, -0.87805, -0.75609, -0.68293, -0.63415, -0.53658, -0.46341, -0.24390]
)


def _superficial_gradients(s: FieldState) -> tuple[float, float, float, float]:
    """Friction gradient of each phase flowing alone in the pipe (internal).

    Returns ``(dp_l, dp_g, re_l, re_g)``: the gradients of the liquid and of the gas in
    lbf/ft³ (psf/ft), with the Moody friction factor at the pipe's relative roughness,
    and their superficial Reynolds numbers.
    """
    re_l = RE_FIELD * s.rho_l * s.vsl * s.d / s.mu_l
    re_g = RE_FIELD * s.rho_g * s.vsg * s.d / s.mu_g
    dp_l = moody_friction_factor(re_l, s.ed) * s.rho_l * s.vsl**2 / (2.0 * G_FT * s.d)
    dp_g = moody_friction_factor(re_g, s.ed) * s.rho_g * s.vsg**2 / (2.0 * G_FT * s.d)
    return dp_l, dp_g, re_l, re_g


def _martinelli_parameter(s: FieldState) -> tuple[float, float, float, float]:
    """Martinelli parameter X, superficial liquid gradient and Reynolds numbers (internal).

    Returns ``(X, dp_l, re_l, re_g)`` with ``dp_l`` in lbf/ft³ (psf/ft).
    """
    dp_l, dp_g, re_l, re_g = _superficial_gradients(s)
    return math.sqrt(dp_l / dp_g), dp_l, re_l, re_g


def _lockhart_martinelli(s: FieldState) -> float:
    x, _, _, _ = _martinelli_parameter(s)
    q = float(interp1(math.log10(x), _LM_LOG_X, _LM_LOG_HL))
    return min(float(10.0**q), 1.0)


# --------------------------------------------------------------------------- #
# Beggs & Brill (distributed pattern)
# --------------------------------------------------------------------------- #
def _beggs_brill(s: FieldState) -> float:
    lam = s.lam
    hl = 1.065 * float(lam**0.5824) / float(s.froude**0.0609)
    return min(max(hl, lam), 1.0)


# --------------------------------------------------------------------------- #
# Chawla
# --------------------------------------------------------------------------- #
# ε chart of Chawla (1968), Bild 12, traced from the published figure (relative roughness
# 1e-6 to 1e-3). Low-parameter branch (one straight line): log10(parameter) -> log10(ε)
_CH_X_LOW: Final = np.array([-5.904203, -3.63770])
_CH_E_LOW: Final = np.array([-4.96942, -2.71061])
# Roughness-dependent branch: ε/D (rows) x log10(parameter) (columns) -> log10(ε)
_CH_ED: Final = np.array([1.0e-6, 1.0e-5, 1.0e-4, 1.0e-3])
_CH_X: Final = np.array(
    [
        -3.63770,
        -3.49275,
        -3.27246,
        -3.13043,
        -2.98551,
        -2.83768,
        -2.66377,
        -2.43188,
        -2.20000,
        -2.00000,
        -1.70000,
        -1.40000,
        -1.15000,
        -0.92000,
        -0.69565,
    ]
)
_CH_E: Final = np.array(
    [
        [-2.71061, -2.71061, -2.71061, -2.71061],
        [-2.60082, -2.55787, -2.55787, -2.55787],
        [-2.43547, -2.34091, -2.34091, -2.34091],
        [-2.33527, -2.23975, -2.19175, -2.19175],
        [-2.23954, -2.13727, -2.05054, -2.05054],
        [-2.14813, -2.04231, -1.90854, -1.90854],
        [-2.04404, -1.92966, -1.80560, -1.72609],
        [-1.90932, -1.79176, -1.67597, -1.53838],
        [-1.78043, -1.67619, -1.55452, -1.45361],
        [-1.67078, -1.57238, -1.45774, -1.35801],
        [-1.51087, -1.42287, -1.32556, -1.23936],
        [-1.35577, -1.27867, -1.20079, -1.12583],
        [-1.22649, -1.16120, -1.10265, -1.03236],
        [-1.10753, -1.05528, -1.01704, -0.94728],
        [-0.99146, -0.95396, -0.93785, -0.86514],
    ]
).T
# Viscosity ratio (rows) x log10(eps) (columns) -> log10(H_L); Chawla (1969) Abb. 1
# (straight lines in log-log up to ε ≈ 0.07; ε = 0.1 column traced from the figure).
_CH_VISC: Final = np.array([40.0, 50.0, 100.0, 200.0, 400.0, 800.0, 1200.0, 1600.0, 4000.0])
_CH_LOG_EPS: Final = np.array([-3.0, -1.0, -0.6989, -0.3010])
_CH_HL: Final = np.array(
    [
        [-1.6989, -1.6575, -1.5199, -1.3851, -1.2518, -1.1157, -1.0385, -0.9431, -0.8068],
        [-0.1618, -0.1397, -0.1198, -0.0996, -0.0794, -0.0660, -0.0526, -0.0381, -0.0146],
        [-0.0222] * 9,
        [0.0] * 9,
    ]
).T


def _chawla(s: FieldState) -> float:
    wm = s.wl + s.wg
    x = s.wg / wm  # gas mass fraction
    g_l = wm / s.area * (1.0 - x)  # liquid mass flux, lbm/(ft² s)
    visc_ratio = s.mu_l / s.mu_g
    re_l = RE_FIELD * g_l * s.d / s.mu_l
    fr_l = g_l**2 / (G_FT * s.rho_l**2 * s.d)
    param = (
        (1.0 - x)
        / x
        * float((re_l * fr_l) ** (-1.0 / 6.0))
        * float((s.rho_l / s.rho_g) ** -0.9)
        * float(visc_ratio**-0.5)
    )
    log_param = math.log10(param)
    if log_param > _CH_X[0]:
        ed = _COMMERCIAL_ROUGHNESS_FT / s.d
        log_eps = float(interp2(ed, log_param, _CH_ED, _CH_X, _CH_E))
    else:
        log_eps = float(interp1(log_param, _CH_X_LOW, _CH_E_LOW))
    hl = float(10.0 ** float(interp2(visc_ratio, log_eps, _CH_VISC, _CH_LOG_EPS, _CH_HL)))
    # The chart is extrapolated beyond its lines; a holdup cannot exceed 1.
    return min(hl, 1.0)


# --------------------------------------------------------------------------- #
# Eaton and Minami & Brill
# --------------------------------------------------------------------------- #
_P_BASE: Final = 14.65  # psia
_N_LB: Final = 0.00226  # base liquid viscosity number

# log10(abscissa) -> H_L
_EATON_LOG_X: Final = np.array(
    [
        -3.0, -2.6990, -2.3979, -2.22185, -2.0969, -2.0, -1.6990, -1.3979, -1.22185,
        -1.0969, -1.0, -0.6990, -0.3979, -0.22185, -0.0969, 0.0, 0.3010, 0.6020,
        0.77815, 0.9031, 1.0,
    ]
)  # fmt: skip
_EATON_HL: Final = np.array(
    [
        0.0091, 0.0091, 0.0091, 0.0091, 0.0136, 0.0182, 0.0545, 0.1182, 0.1818, 0.2182,
        0.2454, 0.3818, 0.5364, 0.6364, 0.7000, 0.7454, 0.8500, 0.9182, 0.9454, 0.9591,
        0.9682,
    ]
)  # fmt: skip


_EATON_RANGE: Final = (0.001, 10.0)
"""Ends of the abscissa of Eaton's holdup chart ([BrillBeggs1991]_, Fig. 4.2)."""
_EATON_BELOW: Final = (
    "Eaton's holdup chart starts at an abscissa of 0.001, and the holdup group of this flow "
    "is below it: the holdup of the start of the chart, 0.009, is used"
)
_EATON_ABOVE: Final = (
    "Eaton's holdup chart ends at an abscissa of 10, and the holdup group of this flow is "
    "above it: the holdup of the end of the chart, 0.968, is used, however little the gas"
)


def _eaton_group_as_it_is(s: FieldState) -> float:
    """Eaton's holdup group of the flow, whatever the ends of his chart (internal)."""
    return (
        float(s.n_lv**0.575)
        / (s.n_gv * float(s.n_d**0.0277))
        * float((s.p / _P_BASE) ** 0.05)
        * float((s.n_l / _N_LB) ** 0.10)
    )


def _eaton_group(s: FieldState) -> float:
    """Eaton's holdup group, not below the start of his chart, 0.001 (internal)."""
    return max(_eaton_group_as_it_is(s), _EATON_RANGE[0])


def _eaton_abscissa(s: FieldState) -> float:
    """Eaton's holdup group, limited to the charted range [0.001, 10] (internal).

    A group outside the chart is reported, in the same words for every state: a traverse
    says them once.
    """
    z = _eaton_group_as_it_is(s)
    if z < _EATON_RANGE[0]:
        report(_EATON_BELOW, CorrelationRangeWarning)
    elif z > _EATON_RANGE[1]:
        report(_EATON_ABOVE, CorrelationRangeWarning)
    return min(max(z, _EATON_RANGE[0]), _EATON_RANGE[1])


def _eaton(s: FieldState) -> float:
    return float(interp1(math.log10(_eaton_abscissa(s)), _EATON_LOG_X, _EATON_HL))


_MINAMI_BRILL_GAS_VELOCITY: Final = 1.85
"""Lowest gas velocity number of the data of Minami & Brill's general equation."""

_BELOW_MINAMI_BRILL: Final = (
    "Minami & Brill holdup below the gas velocity numbers of its data (1.85 to 152.32): "
    "the holdup goes to 1 faster than the liquid fills the pipe, and a method that "
    "divides by the gas fraction, as Dukler's does, is not to be trusted there"
)


def _minami_brill(s: FieldState) -> float:
    # An equation, not a chart: it is not held at the end of Eaton's chart, and goes on
    # to a full pipe as the gas vanishes.
    if s.n_gv < _MINAMI_BRILL_GAS_VELOCITY:
        report(_BELOW_MINAMI_BRILL, CorrelationRangeWarning)
    z = _eaton_group(s)
    return 1.0 - math.exp(-float(((math.log(z) + 9.21) / 8.7115) ** 4.3374))


# --------------------------------------------------------------------------- #
# Dukler
# --------------------------------------------------------------------------- #
_DK_RE: Final = (100.0, 500.0, 1000.0, 2500.0, 5000.0, 1.0e4, 2.5e4, 5.0e4, 1.0e5, 2.0e5)
"""Reynolds numbers of the curves of Dukler's chart. The curve after them is that of ∞."""
_DK_LAM: Final = np.array([0.001, 0.002, 0.003, 0.005, 0.007, 0.01, 0.02, 0.03, 0.05, 0.1, 1.0])
# rows: Reynolds number, the last one infinite; columns: no-slip holdup
_DK_HL: Final = np.array(
    [
        [0.35, 0.44, 0.48, 0.54, 0.55, 0.57, 0.59, 0.6, 0.62, 0.68, 1.0],
        [0.14, 0.21, 0.245, 0.3, 0.325, 0.355, 0.41, 0.435, 0.47, 0.53, 1.0],
        [0.075, 0.125, 0.16, 0.215, 0.25, 0.28, 0.335, 0.365, 0.4, 0.46, 1.0],
        [0.041, 0.074, 0.1, 0.148, 0.17, 0.21, 0.25, 0.28, 0.32, 0.38, 1.0],
        [0.024, 0.05, 0.073, 0.11, 0.138, 0.17, 0.235, 0.26, 0.3, 0.38, 1.0],
        [0.0155, 0.034, 0.053, 0.084, 0.11, 0.13, 0.2, 0.23, 0.265, 0.34, 1.0],
        [0.01, 0.0205, 0.033, 0.052, 0.07, 0.094, 0.148, 0.175, 0.21, 0.28, 1.0],
        [0.0061, 0.0125, 0.019, 0.0325, 0.043, 0.06, 0.098, 0.127, 0.16, 0.23, 1.0],
        [0.0037, 0.0072, 0.011, 0.018, 0.0245, 0.034, 0.06, 0.08, 0.11, 0.17, 1.0],
        [0.0019, 0.0037, 0.0054, 0.0088, 0.012, 0.017, 0.032, 0.045, 0.066, 0.12, 1.0],
        [0.001, 0.002, 0.0031, 0.0051, 0.007, 0.01, 0.0205, 0.031, 0.052, 0.105, 1.0],
    ]
)
_DK_LOG_LAM: Final = np.log10(_DK_LAM)
_DK_LOG_HL: Final = np.log10(_DK_HL)
_DK_CURVES: Final = np.arange(len(_DK_HL))
_DK_BELOW_REYNOLDS: Final = (
    "Dukler's holdup chart has no curve below a Reynolds number of 100, and that of this flow "
    "is lower: the chart is extended in a straight line from its two lowest curves"
)
_DK_BELOW_FRACTION: Final = (
    "Dukler's holdup chart starts at a no-slip liquid fraction of 0.001, and that of this "
    "flow is lower: its curves are extended in straight lines"
)
_DK_LOWEST: Final = 0.001
"""Lowest holdup of the method: that of the chart at its start, on its last curve."""


def _dukler_chart(re: float, curves: Sequence[float]) -> float:
    """log10 of the holdup at a Reynolds number, from that of every curve (internal).

    Between two curves with a number the chart is read in the logarithm of the Reynolds
    number. From the last of them to the curve of an infinite Reynolds number it is read in
    the inverse, where that curve has a place: 0. Below the lowest curve it goes on along
    the line through the lowest two, in the Reynolds number itself.
    """
    if re < _DK_RE[0]:
        i = 0
        t = (re - _DK_RE[0]) / (_DK_RE[1] - _DK_RE[0])
    elif re < _DK_RE[-1]:
        i = bisect_right(_DK_RE, re) - 1
        t = math.log(re / _DK_RE[i]) / math.log(_DK_RE[i + 1] / _DK_RE[i])
    else:
        i = len(_DK_RE) - 1
        t = 1.0 - _DK_RE[-1] / re
    return max(curves[i] + t * (curves[i + 1] - curves[i]), math.log10(_DK_LOWEST))


def _dukler_ends(re: float, lam: float) -> None:
    """Say where a flow is outside Dukler's chart, in the same words for every state."""
    if re < _DK_RE[0]:
        report(_DK_BELOW_REYNOLDS, CorrelationRangeWarning)
    if lam < _DK_LAM[0]:
        report(_DK_BELOW_FRACTION, CorrelationRangeWarning)


def _dukler(s: FieldState) -> float:
    lam = s.lam
    curves = interp2(_DK_CURVES, math.log10(lam), _DK_CURVES, _DK_LOG_LAM, _DK_LOG_HL).tolist()

    def reynolds(hl: float) -> float:
        if hl >= 1.0:  # no gas to within round-off: the chart's end point
            return math.inf
        rho_k = s.rho_l * lam**2 / hl + s.rho_g * (1.0 - lam) ** 2 / (1.0 - hl)
        return RE_FIELD * rho_k * s.vm * s.d / s.mu_ns

    def excess(log_hl: float) -> float:
        """What the chart gives for the Reynolds number of a holdup, less that holdup."""
        return _dukler_chart(reynolds(10.0**log_hl), curves) - log_hl

    # The holdup of the chart nowhere rises with the Reynolds number, so the solution is
    # between those of an infinite Reynolds number and of a fluid at rest.
    lo, hi = _dukler_chart(math.inf, curves), _dukler_chart(0.0, curves)
    hl = float(10.0 ** _bisect(excess, lo, excess(lo), hi, 0.0))
    _dukler_ends(reynolds(hl), lam)
    return hl


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
_FIELD_METHODS: Final[dict[str, Callable[[FieldState], float]]] = {
    "hughmark": _hughmark,
    "lockhart_martinelli": _lockhart_martinelli,
    "beggs_brill": _beggs_brill,
    "chawla": _chawla,
    "eaton": _eaton,
    "dukler": _dukler,
    "minami_brill": _minami_brill,
}
"""Field-unit implementations by method name (internal)."""

HoldupMethod: TypeAlias = Literal[
    "hughmark", "lockhart_martinelli", "beggs_brill", "chawla", "eaton", "dukler", "minami_brill"
]
"""Names of the stand-alone holdup methods."""
HOLDUP_METHODS: Final = tuple(_FIELD_METHODS)
"""Names accepted by :func:`liquid_holdup`."""


def _evaluate(state: FlowState, method: str) -> float:
    if state.vsg == 0.0:
        return 1.0
    if state.vsl == 0.0:
        return 0.0
    return _FIELD_METHODS[method](to_field(state))


def hughmark(state: FlowState) -> float:
    """Liquid holdup after Hughmark [Hughmark1962]_.

    ``H_L = 1 - K (1 - λ_L)``, with the flow factor ``K`` a function of
    ``Z = Re^(1/6) Fr^(1/8) / λ_L^(1/4)``. The Reynolds number ``Re = d G_m / μ``
    uses the holdup-weighted viscosity ``μ = μ_L H_L + μ_g (1 - H_L)``, so the
    equation is solved by successive substitution. ``Fr = v_m² / (g d)``. ``K(Z)`` is a
    polynomial fit of the published curve; ``Z`` is limited to [1, 100].

    Warns
    -----
    CorrelationRangeWarning
        If ``Z`` of the holdup that is returned is below 1 or above 100, the ends of the
        published curve ([BrillBeggs1991]_, Fig. 4.11): the factor of the end is used,
        0.11 or 0.98.
    ConvergenceWarning
        If the successive substitution does not settle in 200 passes.
    """
    return _evaluate(state, "hughmark")


def lockhart_martinelli(state: FlowState) -> float:
    """Liquid holdup from the Lockhart & Martinelli curve [LockhartMartinelli1949]_.

    ``H_L`` is read from the published curve as a function of the Martinelli parameter
    ``X = sqrt((dp/dL)_L / (dp/dL)_g)``, the ratio of the superficial single-phase
    friction gradients, from the Moody friction factor at the pipe's relative roughness.
    Limited to 1.
    """
    return _evaluate(state, "lockhart_martinelli")


def beggs_brill(state: FlowState) -> float:
    """Horizontal holdup of the Beggs & Brill *distributed* pattern [BeggsBrill1973]_.

    ``H_L = 1.065 λ_L^0.5824 / Fr^0.0609``, limited to ``[λ_L, 1]``. No flow-pattern
    selection and no inclination correction (see
    :func:`rodlift.flow.correlations.beggs_brill.beggs_brill` for the full method).
    """
    return _evaluate(state, "beggs_brill")


def chawla(state: FlowState) -> float:
    """Liquid holdup after Chawla [Chawla1969]_.

    A parameter built from the gas mass fraction ``x``, the liquid Reynolds and Froude
    numbers (from the superficial liquid mass flux), the density ratio and the
    viscosity ratio, ``(1-x)/x (Re_L Fr_L)^(-1/6) (ρ_L/ρ_g)^(-0.9) (μ_L/μ_g)^(-0.5)``,
    gives an intermediate quantity ``ε`` from a chart that depends on the relative
    roughness (commercial steel, 0.0457 mm) [Chawla1968]_; ``H_L`` is then read from a
    second chart in ``ε`` and the viscosity ratio [Chawla1969]_.

    Both charts are digitised from the published figures (Chawla 1968, Bild 12, relative
    roughness 10⁻⁶ to 10⁻³; Chawla 1969, Abb. 1). Chawla (1969) establishes the holdup
    chart for horizontal and upward vertical flow in pipes with relative roughness up to
    2.5·10⁻³; it does not represent downward or inclined flow, and rougher pipes hold more
    liquid than it predicts. For density ratios ρ_L/ρ_G ≤ 200 the ε chart applies only to
    gas mass fractions above 0.1 (Chawla 1968).
    """
    return _evaluate(state, "chawla")


def eaton(state: FlowState) -> float:
    """Liquid holdup after Eaton et al. [Eaton1967]_.

    ``H_L`` is read from the published curve as a function of
    ``N_Lv^0.575 / (N_gv N_d^0.0277) (p/p_b)^0.05 (N_L/N_LB)^0.1`` with
    ``p_b = 14.65 psia`` and ``N_LB = 0.00226`` [BrillMukherjee1999]_. The abscissa is
    limited to the charted range [0.001, 10].

    Warns
    -----
    CorrelationRangeWarning
        If the abscissa is below 0.001 or above 10, the ends of the chart
        ([BrillBeggs1991]_, Fig. 4.2): the holdup of the end is used, 0.009 or 0.968. The
        abscissa rises as the gas vanishes, so above 10 the holdup stays at 0.968 in a
        pipe that is all but full of liquid.
    """
    return _evaluate(state, "eaton")


def dukler(state: FlowState) -> float:
    """Liquid holdup after Dukler et al. [Dukler1964b]_.

    ``H_L`` is read from the holdup chart used with Dukler's Case II method, as reproduced
    by Brill & Beggs (1991, Fig. 4.4, "after Baker et al."; the chart is not in the 1964
    paper, which pairs Case II with Hughmark's holdup) [BrillBeggs1991]_, as a
    function of the no-slip holdup and the two-phase Reynolds number
    ``Re_k = d v_m ρ_k / μ_ns`` with
    ``ρ_k = ρ_L λ_L²/H_L + ρ_g (1-λ_L)²/(1-H_L)``. ``Re_k`` depends on ``H_L``, which is
    therefore the solution of an equation: it is between the holdups that the chart gives
    for an infinite Reynolds number and for a fluid at rest, and is found by halving.

    The chart has ten curves for Reynolds numbers from 100 to 200,000 and one for an
    infinite Reynolds number, which is the no-slip holdup or little more. The book does not
    say how to read between them. Here the chart is read in the logarithm of the Reynolds
    number between two of the ten, and in its inverse from 200,000 on, so that it meets the
    last curve at infinity. Read so, the equation has one solution unless the gas is
    lighter than 1.2·10⁻⁴ of the liquid, where it can have three and the one on which the
    halving closes is returned. The holdup is never below the no-slip holdup, nor below
    0.001.

    Warns
    -----
    CorrelationRangeWarning
        If ``Re_k`` of the holdup that is returned is below 100, the lowest curve of the
        chart, or if the no-slip holdup is below 0.001, where the chart starts: the chart
        is extended there in straight lines, below 100 in the Reynolds number itself.
    """
    return _evaluate(state, "dukler")


def minami_brill(state: FlowState) -> float:
    """Liquid holdup after Minami & Brill, general equation [MinamiBrill1987]_ (Eq. 5).

    ``H_L = 1 - exp(-((ln Z + 9.21) / 8.7115)^4.3374)`` where ``Z`` is Eaton's holdup
    group (see :func:`eaton`; Eq. 1 of the paper, which prints 1.84 for
    ``(1/N_LB)^0.1 = 1.839``), not taken below 0.001, the start of Eaton's chart. The
    authors give the equation "for any horizontal pipeline", with holdups from 0 to 1:
    it is not held at the end of Eaton's chart (a group of 10, where it gives 0.965), and
    tends to 1 as the gas vanishes.

    The equation was fitted to the runs of the paper (air with kerosene or water in a
    3.068-in. pipe) and to the horizontal data of Beggs. Together they cover liquid
    velocity numbers from 0.032 to 15.86, gas velocity numbers from 1.85 to 152.32,
    pipe diameter numbers from 9.15 to 42.57 and liquid viscosity numbers from 0.0014
    to 0.0096. Beyond these ranges the authors ask for care, "especially" in the
    viscosity number, the data having two liquids of low viscosity. rodlift warns below
    the gas velocity numbers and not at the other ends.

    Warns
    -----
    CorrelationRangeWarning
        If the gas velocity number is below 1.85, the lowest of the data. With little
        gas in a slow flow the holdup comes much closer to 1 than the no-slip holdup
        does, which no run of the data shows, and a method that divides by the gas
        fraction (:func:`rodlift.flow.correlations.dukler.dukler_minami`) then gives
        a friction several times that of the liquid.
    """
    return _evaluate(state, "minami_brill")


def liquid_holdup(state: FlowState, *, method: HoldupMethod = "eaton") -> float:
    """Liquid holdup with the named method.

    Parameters
    ----------
    state
        Local flow conditions.
    method
        One of :data:`HOLDUP_METHODS`: ``"hughmark"``, ``"lockhart_martinelli"``,
        ``"beggs_brill"``, ``"chawla"``, ``"eaton"``, ``"dukler"`` or
        ``"minami_brill"``.

    Returns
    -------
    float
        In-situ liquid volume fraction. 1 when there is no gas, 0 when there is no
        liquid.

    Raises
    ------
    InvalidInputError
        If the method is unknown.

    Warns
    -----
    CorrelationRangeWarning
        If the flow is beyond an end of the chart of ``"hughmark"``, ``"eaton"`` or
        ``"dukler"``, or below the gas velocity numbers of the data of
        ``"minami_brill"``, as a slow flow with little gas is (see :func:`hughmark`,
        :func:`eaton`, :func:`dukler` and :func:`minami_brill`).
    ConvergenceWarning
        If the successive substitution of ``"hughmark"`` does not settle.
    """
    return _evaluate(state, resolve("holdup", method, HoldupMethod))
