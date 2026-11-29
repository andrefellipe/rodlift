"""Aziz, Govier & Fogarasi correlation for vertical two-phase flow in wells.

The flow pattern is read from Govier's vertical flow map, scaled to the air-water
system. Bubble and slug flow use a drift-flux holdup with the bubble rise velocities of
Harmathy and of Wallis; mist flow follows Duns & Ros, and the transition region is
interpolated linearly between slug and mist.

References
----------
.. [Aziz1972] Aziz, K., Govier, G.W. and Fogarasi, M. (1972). "Pressure drop in wells
   producing oil and gas." *J. Can. Pet. Technol.*, 11(3), 38-48.
.. [GovierAziz1972] Govier, G.W. and Aziz, K. (1972). *The Flow of Complex Mixtures in
   Pipes*. Van Nostrand Reinhold, New York.
.. [DunsRos1963] Duns, H. Jr. and Ros, N.C.J. (1963). "Vertical flow of gas and liquid
   mixtures in wells." *Proc. 6th World Petroleum Congress*, Frankfurt, 451-465.
.. [BrillMukherjee1999] Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in
   Wells*. SPE Monograph 17, Society of Petroleum Engineers.
"""

from __future__ import annotations

import math
from typing import Final

from rodlift import units
from rodlift.flow._field import G_FT, GC, RE_FIELD, FieldGradient, FieldState, to_field, to_result
from rodlift.flow.correlations._common import duns_ros_mist
from rodlift.flow.correlations.orkiszewski import interpolate_transition
from rodlift.flow.friction import moody_friction_factor
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["aziz_govier_fogarasi"]

_DYNCM_TO_LBM_S2: Final = 1.0e-3 / units.LBM
"""Surface tension dyn/cm (g/s²) -> lbm/s²."""
_RHO_AIR: Final = 0.0764  # lbm/ft³, air at standard conditions (map scaling)
_RHO_WATER: Final = 62.4  # lbm/ft³ (map scaling)
_SIGMA_WATER: Final = 72.0  # dyn/cm (map scaling)
_NY_LIMIT: Final = 4.0
_NX_LIMIT: Final = 26.5


def _map(s: FieldState) -> tuple[float, float, float, float, float]:
    """Govier map coordinates (N_x, N_y) and boundaries (N_1, N_2, N_3)."""
    a = float((_SIGMA_WATER * s.rho_l / (_RHO_WATER * s.sigma)) ** 0.25)
    nx = float(s.vsg * (s.rho_g / _RHO_AIR) ** (1.0 / 3.0) * a)
    ny = s.vsl * a
    n1 = float(0.51 * (100.0 * ny) ** 0.172)
    n2 = 8.6 + 3.8 * ny
    n3 = float(70.0 * (100.0 * ny) ** -0.152)
    return nx, ny, n1, n2, n3


def _bubble(s: FieldState) -> FieldGradient:
    sigma = s.sigma * _DYNCM_TO_LBM_S2
    vbs = float(1.41 * (G_FT * sigma * (s.rho_l - s.rho_g) / s.rho_l**2) ** 0.25)
    hl = 1.0 - s.vsg / (1.2 * s.vm + vbs)
    rho_s = s.rho_l * hl + s.rho_g * (1.0 - hl)
    re = RE_FIELD * s.rho_l * s.vm * s.d / s.mu_l
    f = moody_friction_factor(re, s.ed)
    friction = f * rho_s * s.vm**2 / (2.0 * GC * s.d * 144.0)
    elevation = rho_s * math.sin(s.theta) / 144.0
    return FieldGradient(friction, elevation, 0.0, hl, FlowRegime.BUBBLE)


def _slug(s: FieldState) -> FieldGradient:
    d, drho = s.d, s.rho_l - s.rho_g
    sigma = s.sigma * _DYNCM_TO_LBM_S2
    n_e = G_FT * d**2 * drho / sigma
    n_v = RE_FIELD * math.sqrt(d**3 * G_FT * s.rho_l * drho) / s.mu_l
    if n_v >= 250.0:
        m = 10.0
    elif n_v > 18.0:
        m = float(69.0 * n_v**-0.35)
    else:
        m = 25.0
    c = 0.345 * (1.0 - math.exp(-0.029 * n_v)) * (1.0 - math.exp((3.37 - n_e) / m))
    vbs = c * math.sqrt(G_FT * d * drho / s.rho_l)
    hl = 1.0 - s.vsg / (1.2 * s.vm + vbs)
    rho_s = s.rho_l * hl + s.rho_g * (1.0 - hl)
    elevation = rho_s * math.sin(s.theta) / 144.0

    # Friction over a slug unit: liquid slug of 10 d and a Taylor bubble whose length
    # follows from the gas fraction; mixture density with the in-slug gas fraction.
    hg = 1.0 - hl
    hgg = float(hg**1.8)
    l_s = 10.0 * d
    l_b = (hgg * l_s - 0.526 * d - l_s * hg) / (hg - 0.913)
    re = RE_FIELD * s.rho_l * s.vm * d / s.mu_l
    f = moody_friction_factor(re, s.ed)
    rho_f = s.rho_g * hgg + s.rho_l * (1.0 - hgg)
    friction = f * rho_f * s.vm**2 * (l_s / (l_s + l_b)) / (2.0 * GC * d * 144.0)
    return FieldGradient(friction, elevation, 0.0, hl, FlowRegime.SLUG)


def _aziz(s: FieldState) -> FieldGradient:
    nx, ny, n1, n2, n3 = _map(s)
    if nx <= n1:
        return _bubble(s)
    if ny >= _NY_LIMIT:
        return _slug(s) if nx < _NX_LIMIT else duns_ros_mist(s)
    if nx < n2:
        return _slug(s)
    if nx < n3:
        return interpolate_transition(_slug(s), duns_ros_mist(s), (n3 - nx) / (n3 - n2))
    return duns_ros_mist(s)


def aziz_govier_fogarasi(state: FlowState) -> GradientResult:
    """Aziz, Govier & Fogarasi (1972) correlation for vertical upward flow [Aziz1972]_.

    Map coordinates (field units) ``N_x = v_sg (ρ_g/0.0764)^(1/3) (72 ρ_L/(62.4 σ))^(1/4)``
    and ``N_y = v_sL (72 ρ_L/(62.4 σ))^(1/4)``; boundaries
    ``N_1 = 0.51 (100 N_y)^0.172``, ``N_2 = 8.6 + 3.8 N_y``, ``N_3 = 70 (100 N_y)^-0.152``
    (for ``N_y >= 4`` slug flow extends to ``N_x = 26.5`` and there is no transition).

    * **Bubble** (``N_x <= N_1``): ``H_L = 1 - v_sg/(1.2 v_m + v_bs)`` with
      ``v_bs = 1.41 [g σ (ρ_L - ρ_g)/ρ_L²]^(1/4)``; friction ``f ρ_s v_m²/(2 g_c d)``.
    * **Slug** (``N_1 < N_x < N_2``): same holdup form with the Taylor-bubble velocity
      ``v_bs = C [g d (ρ_L - ρ_g)/ρ_L]^(1/2)``, C from the Eötvös and viscosity numbers
      [GovierAziz1972]_; friction over a slug unit of liquid-slug length 10 d.
    * **Mist** (``N_x >= N_3``): Duns & Ros [DunsRos1963]_.
    * **Transition**: linear interpolation in N_x between slug and mist.

    Friction factors from the Moody chart at ``N_Re = ρ_L v_m d/μ_L``. The acceleration
    term is neglected except in mist flow. See also Brill & Mukherjee
    [BrillMukherjee1999]_.
    """
    return to_result(_aziz(to_field(state)))
