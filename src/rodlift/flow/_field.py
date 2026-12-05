"""Oilfield-unit view of a :class:`FlowState` (internal).

Most multiphase correlations are published in oilfield units with dimensional
constants. Correlation modules work on :class:`FieldState` and return
:class:`FieldGradient`; :func:`to_result` converts back to SI.

Unit constants are exact. The dimensionless groups of Duns & Ros use the field-unit
coefficients given by Brill & Mukherjee (1999), *Multiphase Flow in Wells*, SPE
Monograph 17.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

from rodlift import units
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

G_FT: Final = 9.80665 / units.FT
"""Standard gravity, ft/s²."""
GC: Final = G_FT
"""Unit conversion constant g_c, lbm·ft/(lbf·s²)."""
RE_FIELD: Final = units.LBM / units.FT / units.CP
"""Reynolds-number constant for ρ [lbm/ft³], v [ft/s], d [ft], μ [cP] (≈ 1488.16)."""
SINGLE_PHASE_LIMIT: Final = 0.001
"""No-slip holdup below which (or above 1 minus which) the flow is treated as single phase."""


def is_two_phase(lam: float) -> bool:
    """Whether a no-slip liquid holdup is far enough from 0 and 1 for two-phase methods."""
    return SINGLE_PHASE_LIMIT < lam < 1.0 - SINGLE_PHASE_LIMIT


PSI_PER_FT_TO_PA_PER_M: Final = units.PSI / units.FT
"""Conversion of a gradient from psi/ft to Pa/m."""


@dataclass(frozen=True, slots=True)
class FieldState:
    """Flow conditions in oilfield units, plus the usual derived groups."""

    vsl: float  # ft/s
    vsg: float  # ft/s
    rho_l: float  # lbm/ft³
    rho_g: float  # lbm/ft³
    mu_l: float  # cP
    mu_g: float  # cP
    sigma: float  # dyn/cm
    d: float  # ft
    eps: float  # ft (absolute roughness)
    theta: float  # rad
    p: float  # psia
    t: float  # °F
    vso: float  # ft/s
    vsw: float  # ft/s
    gas_sg: float
    z: float
    glr: float  # scf/STB
    liquid_sg: float
    flow_area: float | None = None  # ft² (None: a circular pipe of diameter d)

    # Derived
    @property
    def vm(self) -> float:
        return self.vsl + self.vsg

    @property
    def lam(self) -> float:
        """No-slip liquid holdup."""
        return self.vsl / self.vm

    @property
    def rho_ns(self) -> float:
        return self.rho_l * self.lam + self.rho_g * (1.0 - self.lam)

    @property
    def mu_ns(self) -> float:
        return self.mu_l * self.lam + self.mu_g * (1.0 - self.lam)

    @property
    def area(self) -> float:
        """ft²."""
        if self.flow_area is not None:
            return self.flow_area
        return math.pi * self.d**2 / 4.0

    @property
    def ed(self) -> float:
        """Relative roughness."""
        return self.eps / self.d

    @property
    def re_ns(self) -> float:
        """No-slip mixture Reynolds number."""
        return RE_FIELD * self.rho_ns * self.vm * self.d / self.mu_ns

    @property
    def froude(self) -> float:
        """Mixture Froude number v_m²/(g d)."""
        return self.vm**2 / (G_FT * self.d)

    @property
    def wl(self) -> float:
        """Liquid mass rate, lbm/s."""
        return self.rho_l * self.vsl * self.area

    @property
    def wg(self) -> float:
        """Gas mass rate, lbm/s."""
        return self.rho_g * self.vsg * self.area

    # Duns & Ros dimensionless groups (Brill & Mukherjee 1999, field units)
    @property
    def n_lv(self) -> float:
        """Liquid velocity number."""
        return float(1.938 * self.vsl * (self.rho_l / self.sigma) ** 0.25)

    @property
    def n_gv(self) -> float:
        """Gas velocity number."""
        return float(1.938 * self.vsg * (self.rho_l / self.sigma) ** 0.25)

    @property
    def n_d(self) -> float:
        """Pipe diameter number."""
        return float(120.872 * self.d * (self.rho_l / self.sigma) ** 0.5)

    @property
    def n_l(self) -> float:
        """Liquid viscosity number."""
        return float(0.15726 * self.mu_l * (1.0 / (self.rho_l * self.sigma**3)) ** 0.25)


@dataclass(frozen=True, slots=True)
class FieldGradient:
    """Correlation output in psi/ft."""

    friction: float
    elevation: float
    acceleration: float
    holdup: float
    regime: FlowRegime = FlowRegime.UNKNOWN
    critical_flow: bool = False  # the kinetic-energy group reached its cap


def _or_nan(value: float | None) -> float:
    """An optional input of the state as a number: NaN when it was not given.

    A correlation that needs it was checked before it gets here
    (:func:`rodlift.flow.correlations._check_inputs`).
    """
    return math.nan if value is None else value


def to_field(s: FlowState) -> FieldState:
    """Convert a :class:`FlowState` to oilfield units."""
    ft = units.FT
    vso = s.vsl if s.vso is None else s.vso
    vsw = 0.0 if s.vsw is None else s.vsw
    return FieldState(
        vsl=s.vsl / ft,
        vsg=s.vsg / ft,
        rho_l=s.rho_l / units.LBM_PER_FT3,
        rho_g=s.rho_g / units.LBM_PER_FT3,
        mu_l=s.mu_l / units.CP,
        mu_g=s.mu_g / units.CP,
        sigma=s.sigma * 1.0e3,
        d=s.diameter / ft,
        eps=s.roughness / ft,
        theta=s.inclination,
        p=s.pressure / units.PSI,
        t=math.nan if s.temperature is None else s.temperature * 1.8 - 459.67,
        vso=vso / ft,
        vsw=vsw / ft,
        gas_sg=_or_nan(s.gas_sg),
        z=_or_nan(s.z),
        glr=_or_nan(s.gas_liquid_ratio) / units.SCF_PER_STB,
        liquid_sg=_or_nan(s.liquid_sg_standard),
        flow_area=None if s.flow_area is None else s.flow_area / ft**2,
    )


def to_result(g: FieldGradient) -> GradientResult:
    """Convert a field-unit gradient to an SI :class:`GradientResult`."""
    k = PSI_PER_FT_TO_PA_PER_M
    return GradientResult(
        friction=g.friction * k,
        elevation=g.elevation * k,
        acceleration=g.acceleration * k,
        holdup=g.holdup,
        regime=g.regime,
        critical_flow=g.critical_flow,
    )


EK_MAX: Final = 0.95
"""Cap on the kinetic-energy group ``E_k`` (``E_k = 1`` is critical, i.e. choked, flow)."""


def kinetic_acceleration(
    elevation: float, friction: float, ek: float, *, ek_max: float = EK_MAX
) -> tuple[float, float, bool]:
    """Total and acceleration gradients from the kinetic-energy group ``E_k``.

    ``dp/dz = (elevation + friction) / (1 - E_k)``; ``E_k`` is capped at ``ek_max``
    to avoid the singularity at critical (choked) flow. A gradient computed at the cap
    is not a prediction of the model (the flow it describes cannot exist), so the cap
    is reported to the caller.

    Returns
    -------
    tuple
        ``(total, acceleration, capped)``; ``capped`` is true when ``E_k`` reached
        ``ek_max``.
    """
    capped = ek >= ek_max
    ek = min(ek, ek_max)
    total = (elevation + friction) / (1.0 - ek)
    return total, total - elevation - friction, capped
