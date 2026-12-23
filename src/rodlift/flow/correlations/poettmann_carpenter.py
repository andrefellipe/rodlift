"""Energy-loss-factor correlations of Poettmann & Carpenter and its successors.

These early vertical-flow methods treat the gas-liquid mixture as homogeneous (no slip):
the elevation term uses the no-slip density and all irreversible losses are lumped into
an empirical Fanning-type friction factor ``f`` read from a chart as a function of the
mass-flux group ``d v ρ``. They identify no flow regime and neglect acceleration.

* Poettmann & Carpenter [PoettmannCarpenter1952]_: one curve of ``f`` against ``d v ρ``.
* Baxendell & Thomas [BaxendellThomas1961]_: extension of that curve to high rates,
  plotted against the mass flow rate per unit diameter ``w/d``.
* Fancher & Brown [FancherBrown1963]_: three curves for gas-liquid ratios below 1500,
  between 1500 and 3000, and above 3000 scf/STB.

The chart curves are tabulated in log-log coordinates and interpolated linearly; outside
a curve the end segment is extrapolated and a
:class:`~rodlift.exceptions.CorrelationRangeWarning` is issued.

References
----------
.. [PoettmannCarpenter1952] Poettmann, F.H. and Carpenter, P.G. (1952). "The multiphase
   flow of gas, oil, and water through vertical flow strings with application to the
   design of gas-lift installations." *Drilling and Production Practice*, API, 257-317.
.. [BaxendellThomas1961] Baxendell, P.B. and Thomas, R. (1961). "The calculation of
   pressure gradients in high-rate flowing wells." *J. Pet. Technol.*, 13(10),
   1023-1028.
.. [FancherBrown1963] Fancher, G.H. Jr. and Brown, K.E. (1963). "Prediction of pressure
   gradients for multiphase flow in tubing." *Soc. Pet. Eng. J.*, 3(1), 59-69.
.. [BrownBeggs1977] Brown, K.E. and Beggs, H.D. (1977). *The Technology of Artificial
   Lift Methods*, vol. 1. PennWell, Tulsa.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Final

from rodlift._report import report_reading
from rodlift.exceptions import CorrelationRangeWarning
from rodlift.flow._field import GC, FieldGradient, FieldState, to_field, to_result
from rodlift.flow.correlations._common import two_phase
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["baxendell_thomas", "fancher_brown", "poettmann_carpenter"]

# Poettmann & Carpenter: log10(d v rho) -> log10(f) (Brill & Beggs 1991, Fig. 3.3)
_PC_X: Final = (
    0.29459, 0.31452, 0.39424, 0.52236, 0.59069, 0.70458, 0.87825, 0.96651,
    1.069, 1.1829, 1.2882, 1.4163, 1.4334, 1.4932, 1.6185, 1.7096,
    1.7665, 1.8548, 2,
)  # fmt: skip
_PC_Y: Final = (
    0.73412, 0.69167, 0.43288, 0.050534, -0.14519, -0.44631, -0.87764, -1.087,
    -1.3132, -1.5511, -1.7548, -1.9805, -2.0028, -2.105, -2.2902, -2.4181,
    -2.4896, -2.5933, -2.7426,
)  # fmt: skip
# Baxendell & Thomas: 1e-6 w/d [lbm/(day ft)] -> log10(f); the whole published curve,
# which follows Poettmann & Carpenter at low rates (Brill & Beggs 1991, Fig. 3.4)
_BT_X: Final = (
    0.13564, 0.13844, 0.15023, 0.17376, 0.20357, 0.24094, 0.27797, 0.31023,
    0.34979, 0.38151, 0.41294, 0.4813, 0.54685, 0.61815, 0.70233, 0.8249,
    0.94927, 0.99139, 1.0327, 1.2006, 1.2995, 1.443, 1.6991, 1.8675,
    2.0368, 2.1656, 2.3984, 2.7112, 3.0725, 3.5268, 4.1528, 5.0294,
    6.2325,
)  # fmt: skip
_BT_Y: Final = (
    0.71927, 0.70259, 0.57719, 0.36648, 0.14762, -0.079821, -0.2642, -0.39919,
    -0.54788, -0.6512, -0.7447, -0.91229, -1.0477, -1.1686, -1.2839, -1.4264,
    -1.5569, -1.5901, -1.631, -1.7527, -1.8145, -1.8924, -1.9994, -2.0563,
    -2.1051, -2.1347, -2.1738, -2.2111, -2.2414, -2.2684, -2.2898, -2.3045,
    -2.3045,
)  # fmt: skip
# Fancher & Brown: log10(d v rho) -> log10(f), one curve per GLR band
_FB_X: Final = (
    (
        0.48425, 0.52414, 0.55795, 0.60164, 0.63595, 0.67241, 0.73817, 0.80352, 0.87318,
        0.93993, 1.0045, 1.0787, 1.1602, 1.2306, 1.3282, 1.4589, 1.6096, 1.7613, 1.8611,
    ),
    (
        0.55430, 0.65152, 0.73528, 0.83665, 0.94723, 1.0619, 1.1344, 1.2238, 1.3138,
        1.4053, 1.5489,
    ),
    (
        0.44931, 0.51988, 0.58821, 0.65454, 0.73225, 0.82707, 0.91847, 1.0133, 1.1011,
        1.1675, 1.2472, 1.2968, 1.3883,
    ),
)  # fmt: skip
_FB_Y: Final = (
    (
        -0.42934, -0.58167, -0.68563, -0.79210, -0.88353, -0.97087, -1.0741, -1.1878,
        -1.2933, -1.3715, -1.4538, -1.5448, -1.6550, -1.7418, -1.8464, -1.9734, -2.1472,
        -2.2981, -2.3987,
    ),
    (
        -1.1331, -1.2482, -1.3501, -1.4612, -1.5914, -1.7198, -1.8024, -1.9151, -2.0110,
        -2.1175, -2.2701,
    ),
    (
        -1.3168, -1.3993, -1.4881, -1.5767, -1.6805, -1.8059, -1.9165, -2.0419, -2.1420,
        -2.2306, -2.3323, -2.3910, -2.4995,
    ),
)  # fmt: skip
_FB_GLR_BANDS: Final = (1500.0, 3000.0)  # scf/STB
_SECONDS_PER_DAY: Final = 86_400.0


def _interp(xs: Sequence[float], ys: Sequence[float], x: float, what: str) -> float:
    """Piecewise-linear interpolation; extrapolates the end segments with a warning."""
    if not xs[0] <= x <= xs[-1]:
        side, end = ("below", xs[0]) if x < xs[0] else ("above", xs[-1])
        report_reading(
            f"{what} = {{:.4g}} is {side} the end of the correlation chart, {end:.4g}; "
            "extrapolating",
            CorrelationRangeWarning,
            x,
        )
    i = 1
    while i < len(xs) - 1 and x >= xs[i]:
        i += 1
    x0, x1, y0, y1 = xs[i - 1], xs[i], ys[i - 1], ys[i]
    return y0 + (y1 - y0) / (x1 - x0) * (x - x0)


def _homogeneous(s: FieldState, f: float) -> FieldGradient:
    """Gradients for a no-slip mixture with Fanning energy-loss factor ``f``."""
    rho = s.rho_ns
    friction = 2.0 * f * rho * s.vm**2 / (GC * s.d * 144.0)
    elevation = rho * math.sin(s.theta) / 144.0
    return FieldGradient(friction, elevation, 0.0, s.lam, FlowRegime.UNKNOWN)


def _dvrho(s: FieldState) -> float:
    """Mass-flux group ``d v ρ`` with no-slip density, lbm/(ft·s)."""
    return s.d * s.vm * s.rho_ns


def _poettmann_carpenter(s: FieldState) -> FieldGradient:
    x = math.log10(_dvrho(s))
    return _homogeneous(s, 10.0 ** _interp(_PC_X, _PC_Y, x, "log10(d v rho)"))


def _baxendell_thomas(s: FieldState) -> FieldGradient:
    w_per_day = s.rho_ns * s.vm * s.area * _SECONDS_PER_DAY  # lbm/day
    x = 1.0e-6 * w_per_day / s.d
    return _homogeneous(s, 10.0 ** _interp(_BT_X, _BT_Y, x, "1e-6 w/d"))


def _fancher_brown(s: FieldState) -> FieldGradient:
    glr = s.glr  # given: see the inputs of the correlations
    k = 0 if glr <= _FB_GLR_BANDS[0] else 1 if glr <= _FB_GLR_BANDS[1] else 2
    x = math.log10(_dvrho(s))
    return _homogeneous(s, 10.0 ** _interp(_FB_X[k], _FB_Y[k], x, "log10(d v rho)"))


@two_phase
def poettmann_carpenter(state: FlowState) -> GradientResult:
    """Poettmann & Carpenter (1952) correlation [PoettmannCarpenter1952]_.

    No-slip (homogeneous) mixture. The energy-loss factor ``f`` (Fanning type) is read
    from the published curve of ``f`` against ``d v ρ_n`` (lbm/(ft·s), chart range
    1.97-100); the friction gradient is ``2 f ρ_n v_m² / (g_c d)``. Acceleration is
    neglected, the holdup is the no-slip holdup and no regime is identified.

    Warns
    -----
    CorrelationRangeWarning
        If ``d v ρ_n`` lies outside the chart (the curve is extrapolated).
    """
    return to_result(_poettmann_carpenter(to_field(state)))


@two_phase
def baxendell_thomas(state: FlowState) -> GradientResult:
    """Baxendell & Thomas (1961) correlation [BaxendellThomas1961]_.

    Same homogeneous model as :func:`poettmann_carpenter`, with the energy-loss factor
    curve extended to high rates and plotted against ``10⁻⁶ w/d``, the mass flow rate
    (lbm/day) per unit diameter (ft), chart range 0.136-6.23 [BrownBeggs1977]_.

    Warns
    -----
    CorrelationRangeWarning
        If ``10⁻⁶ w/d`` lies outside the chart (the curve is extrapolated).
    """
    return to_result(_baxendell_thomas(to_field(state)))


@two_phase
def fancher_brown(state: FlowState) -> GradientResult:
    """Fancher & Brown (1963) correlation [FancherBrown1963]_.

    Same homogeneous model as :func:`poettmann_carpenter`, with one energy-loss factor
    curve (against ``d v ρ_n``) for each band of producing gas-liquid ratio: up to 1500,
    1500-3000 and above 3000 scf/STB (the paper gives three curves and no interpolation
    between them). The data cover 2⅜-in. OD tubing only, gas-liquid ratios of
    105-9433 scf/bbl and 75-936 bbl/d of mostly water; the authors warn that other tubing
    sizes may give erroneous results.

    Raises
    ------
    InvalidInputError
        If ``state.gas_liquid_ratio`` is not set.

    Warns
    -----
    CorrelationRangeWarning
        If ``d v ρ_n`` lies outside the chart curve (the curve is extrapolated).
    """
    return to_result(_fancher_brown(to_field(state)))
