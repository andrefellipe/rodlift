"""Duns & Ros correlation for vertical two-phase flow.

Flow regions are defined on a map of the gas and liquid velocity numbers. In the bubble
and slug regions the holdup follows from a dimensionless slip velocity read from the
Duns & Ros charts; in the mist region there is no slip and friction is governed by the
gas phase. The charts are digitised and interpolated linearly.

References
----------
.. [DunsRos1963] Duns, H. Jr. and Ros, N.C.J. (1963). "Vertical flow of gas and liquid
   mixtures in wells." *Proc. 6th World Petroleum Congress*, Frankfurt, 451-465.
.. [BrillMukherjee1999] Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in
   Wells*. SPE Monograph 17, Society of Petroleum Engineers.
"""

from __future__ import annotations

import dataclasses
import math
from typing import Final

from rodlift._interp import interp1
from rodlift.flow._field import GC, RE_FIELD, FieldGradient, FieldState, to_field, to_result
from rodlift.flow.correlations._common import duns_ros_mist, two_phase
from rodlift.flow.correlations.orkiszewski import _interpolate_transition
from rodlift.flow.friction import moody_friction_factor
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["duns_ros"]

# Bubble/slug boundary N_gv = L1 + L2 N_lv; L1, L2 versus log10(N_d).
_L1_X: Final = (
    0.99554, 1.1945, 1.3792, 1.4265, 1.4640, 1.5000, 1.5408, 1.5847, 1.6253, 1.6657,
    1.7075, 1.7458, 1.7757, 1.8272, 1.9058, 2.0442, 2.2003, 2.4007,
)  # fmt: skip
_L1_Y: Final = (
    2.0148, 2.0032, 1.9946, 1.9728, 1.9367, 1.8817, 1.7651, 1.6271, 1.4999, 1.3600,
    1.2327, 1.1120, 1.0531, 1.0014, 0.99472, 0.99301, 0.98815, 0.98917,
)  # fmt: skip
_L2_X: Final = (
    1.1959, 1.2660, 1.3327, 1.4044, 1.4542, 1.5164, 1.5798, 1.6357, 1.6820, 1.7278,
    1.7773, 1.8359, 1.9173, 1.9781, 2.0808, 2.2273, 2.4081,
)  # fmt: skip
_L2_Y: Final = (
    0.47519, 0.53032, 0.59411, 0.66608, 0.72028, 0.79492, 0.87372, 0.93391, 0.98833,
    1.0174, 1.0526, 1.0660, 1.0824, 1.0894, 1.0982, 1.1002, 1.0853,
)  # fmt: skip
_LOG_ND_MIN_BUBBLE: Final = _L2_X[0]
"""Below this log10(N_d) (N_d ≈ 15.7, start of the L2 chart) bubble flow is treated as slug."""

# Bubble-flow slip factors versus log10(N_L): log10(F1), log10(F2), log10(F3) and F4.
_F1_X: Final = (
    -2.3745, -2.2231, -2.1024, -2.0487, -1.9414, -1.8244, -1.7209, -1.6229, -1.5610,
    -1.4875, -1.4039, -1.3300, -1.2580, -1.1859, -1.0987, -1.0138, -0.96534, -0.87504,
    -0.80988, -0.74098, -0.66093, -0.59242, -0.52042, -0.45611, -0.38624, -0.32050,
    -0.26267, -0.19514, -0.13152, -0.67865e-01, 0.21901e-01, 0.95301e-01, 0.17023,
    0.25111,
)  # fmt: skip
_F1_Y: Final = (
    0.10325, 0.10540, 0.10790, 0.10922, 0.11090, 0.11344, 0.11613, 0.12467, 0.13747,
    0.15497, 0.18200, 0.20913, 0.23533, 0.26249, 0.28465, 0.30009, 0.31305, 0.31975,
    0.32094, 0.32016, 0.31154, 0.30208, 0.28487, 0.26678, 0.24477, 0.21606, 0.18164,
    0.15001, 0.11650, 0.83948e-01, 0.35669e-01, 0.68664e-02, -0.30634e-01, -0.63380e-01,
)  # fmt: skip
_F2_X: Final = (
    -2.6468, -2.3907, -2.1538, -1.9853, -1.8286, -1.7650, -1.7104, -1.6631, -1.5321,
    -1.3858, -1.2655, -1.1907, -1.1139, -1.0452, -1.0062, -0.97149, -0.91940, -0.84066,
    -0.75639, -0.67230, -0.58278, -0.49701, -0.41723, -0.31655, -0.18750, -0.66025e-01,
    0.57213e-01, 0.15006, 0.24872,
)  # fmt: skip
_F2_Y: Final = (
    -0.61459, -0.61715, -0.61951, -0.61443, -0.61503, -0.60311, -0.57564, -0.53941,
    -0.41514, -0.29102, -0.19852, -0.14324, -0.86048e-01, -0.39401e-01, -0.21436e-01,
    -0.13089e-01, -0.10516e-02, 0.78220e-02, 0.11811e-01, 0.10971e-01, 0.23493e-02,
    -0.43030e-02, -0.17657e-01, -0.34118e-01, -0.58590e-01, -0.81055e-01, -0.10740,
    -0.12861, -0.14795,
)  # fmt: skip
_F3_X: Final = (
    -2.6934, -2.5192, -2.3925, -2.2983, -2.2230, -2.1545, -2.0933, -2.0420, -1.9905,
    -1.9118, -1.8410, -1.7740, -1.7114, -1.6331, -1.5492, -1.4828, -1.4090, -1.3332,
    -1.2481, -1.1513, -1.0604, -0.97552, -0.88108, -0.79636, -0.68665, -0.59063,
    -0.49269, -0.39080, -0.29303, -0.17613, -0.74412e-01, 0.19574e-01, 0.12699, 0.24946,
)  # fmt: skip
_F3_Y: Final = (
    -0.73523e-01, -0.71588e-01, -0.64295e-01, -0.54712e-01, -0.39124e-01, -0.31766e-02,
    0.39614e-01, 0.75753e-01, 0.11479, 0.16511, 0.20780, 0.25149, 0.28364, 0.32431,
    0.36009, 0.39123, 0.41553, 0.44174, 0.46398, 0.48899, 0.51020, 0.52568, 0.54106,
    0.55268, 0.56692, 0.57455, 0.58216, 0.59262, 0.59637, 0.59991, 0.60651, 0.61126,
    0.61684, 0.61645,
)  # fmt: skip
_F4_X: Final = (
    -2.7103, -2.6110, -2.4867, -2.3784, -2.2601, -2.1425, -2.0092, -1.8703, -1.7705,
    -1.6827, -1.5947, -1.5051, -1.4157, -1.3497, -1.2820, -1.2104, -1.1468, -1.0602,
    -0.98326, -0.91217, -0.83361, -0.74723, -0.65914, -0.54226, -0.32209, -0.17073,
    -0.24993e-01, 0.11858, 0.26236,
)  # fmt: skip
_F4_Y: Final = (
    -20.570, -12.655, -4.3840, 2.2803, 9.8889, 15.684, 22.512, 29.143, 33.716, 37.346,
    41.263, 44.700, 47.469, 49.499, 50.859, 52.405, 53.196, 53.963, 54.549, 54.950,
    54.865, 55.154, 54.964, 54.839, 54.220, 54.057, 54.187, 53.746, 53.782,
)  # fmt: skip

# Slug-flow slip factors versus log10(N_L): log10(F5), log10(F7) and F6.
_F5_X: Final = (
    -2.7249, -2.5956, -2.4761, -2.3738, -2.2389, -2.1135, -2.0036, -1.8839, -1.7950,
    -1.6947, -1.5980, -1.4897, -1.3870, -1.2900, -1.2121, -1.1495, -1.1023, -1.0513,
    -0.99831, -0.94159, -0.87938, -0.84256, -0.79433, -0.69054, -0.59475, -0.51059,
    -0.41880, -0.30787, -0.21604, -0.12041, -0.20843e-01, 0.90273e-01, 0.18992, 0.29548,
)  # fmt: skip
_F5_Y: Final = (
    -0.64923, -0.66414, -0.67524, -0.68544, -0.69264, -0.70852, -0.71966, -0.74038,
    -0.75640, -0.77239, -0.79800, -0.82743, -0.86841, -0.91616, -0.97648, -1.0436,
    -1.1050, -1.1673, -1.2345, -1.2930, -1.3322, -1.3474, -1.3530, -1.3392, -1.3061,
    -1.2673, -1.2237, -1.1723, -1.1315, -1.0879, -1.0490, -1.0101, -0.97703, -0.95258,
)  # fmt: skip
_F7_X: Final = (
    -2.6662, -2.5135, -2.3744, -2.2294, -2.0959, -1.9683, -1.8213, -1.7052, -1.5755,
    -1.4671, -1.3569, -1.2485, -1.1382, -1.0221, -0.91770, -0.79198, -0.68756, -0.58512,
    -0.44210, -0.30877, -0.18906, -0.50046e-01, 0.11207, 0.26645, 0.39764, 0.50954,
)  # fmt: skip
_F7_Y: Final = (
    -0.88022, -0.91359, -0.94699, -0.98712, -1.0254, -1.0646, -1.1124, -1.1536, -1.2034,
    -1.2407, -1.2799, -1.3192, -1.3565, -1.3986, -1.4283, -1.4675, -1.4971, -1.5219,
    -1.5543, -1.5820, -1.5971, -1.6141, -1.6263, -1.6365, -1.6420, -1.6466,
)  # fmt: skip
_F6_X: Final = (
    -2.6956, -2.6682, -2.6273, -2.5941, -2.5415, -2.4793, -2.4112, -2.3510, -2.2907,
    -2.2229, -2.1492, -2.0776, -1.9905, -1.9151, -1.8186, -1.7339, -1.6573, -1.6116,
    -1.5528, -1.4903, -1.4257, -1.3670, -1.3043, -1.2550, -1.2133, -1.1773, -1.1377,
    -1.1096, -1.0797, -1.0573, -1.0233, -0.97928, -0.93884, -0.90021, -0.83637,
    -0.75890, -0.66593, -0.54596, -0.47245, -0.36236, -0.25043, -0.11922, 0.21499e-01,
    0.12751, 0.28938,
)  # fmt: skip
_F6_Y: Final = (
    0.85568, 0.77446, 0.70089, 0.62348, 0.54050, 0.43677, 0.33684, 0.25012, 0.16340,
    0.89973e-01, 0.24143e-01, -0.32237e-01, -0.90425e-01, -0.12597, -0.15004, -0.12498,
    -0.50764e-01, 0.51671e-01, 0.21852, 0.43080, 0.66574, 0.82787, 1.01675, 1.17434,
    1.30911, 1.44401, 1.61382, 1.74615, 1.88279, 1.97167, 2.0380, 2.0950, 2.1028, 2.0879,
    2.0485, 1.9846, 1.9056, 1.8249, 1.7799, 1.7426, 1.7205, 1.6967, 1.6974, 1.6999,
    1.7083,
)  # fmt: skip

# Fanning friction factor in the laminar-turbulent transition, log10(f) vs log10(Re).
_FT_X: Final = (
    2.6021, 2.6990, 2.7782, 2.7938, 2.8326, 2.8908, 2.9353, 2.9802, 3.0565, 3.1071,
    3.1515, 3.2020, 3.2339, 3.2843, 3.3222, 3.3603, 3.3980, 3.4483, 3.4797,
)  # fmt: skip
_FT_Y: Final = (
    -1.3979, -1.4949, -1.5740, -1.5897, -1.6328, -1.6825, -1.7071, -1.7381, -1.7781,
    -1.7995, -1.8209, -1.8424, -1.8608, -1.8791, -1.8944, -1.9128, -1.9249, -1.9400,
    -1.9491,
)  # fmt: skip
# Friction correction f2 versus f1 R N_d^(2/3), both in log10.
_F2C_X: Final = (-3.0, -0.42, -0.22, 0.61, 1.00, 1.49, 1.72, 2.00, 3.00)
_F2C_Y: Final = (0.0, 0.03, -0.02, -0.35, -0.46, -0.59, -0.64, -0.68, -0.68)

_BUBBLE, _SLUG, _TRANSITION, _MIST = 1, 2, 3, 4


def _lin(x: float, xp: tuple[float, ...], fp: tuple[float, ...]) -> float:
    return float(interp1(x, xp, fp))


def _regime(s: FieldState) -> tuple[int, float, float]:
    """Flow region and the slug/transition and transition/mist boundaries L_S, L_M."""
    log_nd = math.log10(s.n_d)
    nlv, ngv = s.n_lv, s.n_gv
    lb = _lin(log_nd, _L1_X, _L1_Y) + _lin(log_nd, _L2_X, _L2_Y) * nlv
    ls = 50.0 + 36.0 * nlv
    lm = float(75.0 + 84.0 * nlv**0.75)
    if ngv >= lm:
        k = _MIST
    elif ngv >= ls:
        k = _TRANSITION
    elif ngv >= lb:
        k = _SLUG
    else:
        k = _BUBBLE
    if k == _BUBBLE and log_nd < _LOG_ND_MIN_BUBBLE:
        k = _SLUG
    return k, ls, lm


def _slip_number(s: FieldState, region: int) -> float:
    """Dimensionless slip velocity S for the bubble or slug region."""
    log_nl = math.log10(s.n_l)
    nlv, ngv, nd = s.n_lv, s.n_gv, s.n_d
    if region == _BUBBLE:
        f1 = 10.0 ** _lin(log_nl, _F1_X, _F1_Y)
        f2 = 10.0 ** _lin(log_nl, _F2_X, _F2_Y)
        f3 = 10.0 ** _lin(log_nl, _F3_X, _F3_Y)
        f4 = _lin(log_nl, _F4_X, _F4_Y)
        return float(f1 + f2 * nlv + (f3 - f4 / nd) * (ngv / (1.0 + nlv)) ** 2)
    f5 = 10.0 ** _lin(log_nl, _F5_X, _F5_Y)
    f7 = 10.0 ** _lin(log_nl, _F7_X, _F7_Y)
    f6 = 0.029 * nd + _lin(log_nl, _F6_X, _F6_Y)
    return float((1.0 + f5) * (ngv**0.982 + f6) / (1.0 + f7 * nlv) ** 2)


def _friction(s: FieldState) -> float:
    """Liquid-phase friction gradient in the bubble and slug regions, psi/ft."""
    re = RE_FIELD * s.rho_l * s.vsl * s.d / s.mu_l
    if re <= 3000.0:
        f1 = 4.0 * 10.0 ** _lin(math.log10(re), _FT_X, _FT_Y)
    else:
        f1 = moody_friction_factor(re, s.ed)
    r = s.vsg / s.vsl
    if r > 0.0:
        f2 = 10.0 ** _lin(math.log10(f1 * r * s.n_d ** (2.0 / 3.0)), _F2C_X, _F2C_Y)
        f3 = 1.0 + f1 * math.sqrt(r / 50.0)
        f = f1 * f2 / f3
    else:
        f = f1
    return float(f * s.rho_l * s.vsl * s.vm / (2.0 * GC * s.d * 144.0))


def _bubble_slug(s: FieldState, region: int) -> FieldGradient:
    sn = _slip_number(s, region)
    lam = s.lam
    if sn <= 0.0:
        hl = lam
    else:
        vs = float(sn / (1.938 * (s.rho_l / s.sigma) ** 0.25))
        a = vs - s.vsg - s.vsl
        # min: the root can exceed 1 by round-off when there is almost no gas.
        hl = min(max((a + math.sqrt(a * a + 4.0 * vs * s.vsl)) / (2.0 * vs), lam), 1.0)
    rho_s = s.rho_l * hl + s.rho_g * (1.0 - hl)
    elevation = rho_s * math.sin(s.theta) / 144.0
    regime = FlowRegime.BUBBLE if region == _BUBBLE else FlowRegime.SLUG
    return FieldGradient(_friction(s), elevation, 0.0, hl, regime)


def _duns_ros(s: FieldState) -> FieldGradient:
    region, ls, lm = _regime(s)
    if region == _MIST:
        return duns_ros_mist(s)
    if region == _TRANSITION:
        slug = _bubble_slug(s, _SLUG)
        mist = duns_ros_mist(dataclasses.replace(s, rho_g=s.rho_g * s.n_gv / lm))
        return _interpolate_transition(slug, mist, (lm - s.n_gv) / (lm - ls))
    return _bubble_slug(s, region)


@two_phase
def duns_ros(state: FlowState) -> GradientResult:
    """Duns & Ros (1963) correlation for vertical upward flow [DunsRos1963]_.

    Flow regions from the gas and liquid velocity numbers N_gv, N_lv:

    * **Bubble** (``N_gv < L1 + L2 N_lv``) and **slug** (``N_gv < 50 + 36 N_lv``): holdup
      from the dimensionless slip velocity
      ``S = F1 + F2 N_lv + F3' (N_gv/(1 + N_lv))²`` (bubble) or
      ``S = (1 + F5)(N_gv^0.982 + F6')/(1 + F7 N_lv)²`` (slug), with the chart factors
      F1-F7 as functions of the liquid viscosity number. Friction
      ``f ρ_L v_sL v_m/(2 g_c d)`` with ``f = f1 f2/f3``. Bubble flow is not allowed
      below the start of the L2 chart (``N_d ≈ 15.7``); slug flow is used instead.
    * **Mist** (``N_gv > 75 + 84 N_lv^0.75``): no slip, gas-phase friction with the
      liquid film as wall roughness, acceleration from the kinetic-energy group.
    * **Transition**: linear interpolation in N_gv between slug and mist, with the mist
      gas density scaled by ``N_gv / L_M``.

    For ``N_Re <= 3000`` the factor f1 follows a smooth laminar-turbulent transition
    curve instead of the Moody chart. Chart values and the field-unit groups are as
    given by Brill & Mukherjee [BrillMukherjee1999]_.
    """
    return to_result(_duns_ros(to_field(state)))
