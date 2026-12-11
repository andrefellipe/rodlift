"""In-situ water holdup and density of a flowing oil-water liquid.

When oil and water flow together, the heavier water may slip relative to the oil so that
the in-situ water fraction differs from the input (no-slip) water fraction. These
methods estimate the in-situ water holdup and the resulting liquid-mixture density.

References
----------
.. [GuzovLitvinov1979] Guzhov, A.I. and Litvinov, A.Ya. (1979). "True phase content
   during the movement of oil and water mixtures in wells." *Izv. Vyssh. Uchebn.
   Zaved., Neft' i Gaz*, No. 8, 29-34 (in Russian).
.. [Mukhopadhyay1977] Mukhopadhyay (Mukherjee), H. (1977). *An Experimental Study of
   Two-Phase Oil-Water Flow in Inclined Pipes*. M.S. thesis, University of Tulsa.
.. [MukherjeeBeggsBrill1981] Mukherjee, H., Brill, J.P. and Beggs, H.D. (1981).
   "Experimental study of oil-water flow in inclined pipes." *J. Energy Resour.
   Technol.*, 103(1), 56-66 (the journal version of the thesis).
"""

from __future__ import annotations

import math
from typing import Literal, TypeAlias

from rodlift import units
from rodlift._methods import resolve
from rodlift._validate import require_fraction, require_numbers
from rodlift.exceptions import InvalidInputError
from rodlift.flow._field import G_FT, RE_FIELD

__all__ = ["LiquidDensityMethod", "in_situ_water_holdup", "liquid_mixture_density"]

LiquidDensityMethod: TypeAlias = Literal["no_slip", "guzhov_litvinov", "mukhopadhyay"]
"""Methods for the in-situ water holdup of an oil-water liquid."""

_INTERP_ANGLE = math.radians(30.0)
_ARGUMENTS = (
    "water_fraction", "liquid_velocity", "rho_oil", "rho_water", "diameter", "inclination",
    "mu_liquid",
)  # fmt: skip


def _mukhopadhyay_up(fw: float, nre: float, fr: float, theta: float) -> float:
    return float(2.2142 * fr**0.0193 * fw**1.0498 / (nre**0.0781 * math.sin(theta) ** 0.1069))


def _mukhopadhyay_down(fw: float, nre: float, fr: float, theta: float) -> float:
    return float(8.4681 * fw**1.2478 * math.sin(abs(theta)) ** 0.5031 / (nre**0.208 * fr**0.0965))


def in_situ_water_holdup(
    water_fraction: float,
    liquid_velocity: float,
    rho_oil: float,
    rho_water: float,
    *,
    diameter: float,
    inclination: float,
    mu_liquid: float,
    method: LiquidDensityMethod = "no_slip",
) -> float:
    """In-situ water volume fraction of the liquid phase.

    Parameters
    ----------
    water_fraction
        Input (no-slip) water fraction of the liquid, 0-1.
    liquid_velocity
        Superficial liquid velocity, m/s.
    rho_oil, rho_water
        Phase densities, kg/m³.
    diameter
        Pipe inside diameter, m.
    inclination
        Angle from horizontal in the flow direction, rad.
    mu_liquid
        Liquid-mixture viscosity, Pa·s.
    method
        * ``"no_slip"`` – no slip between oil and water (holdup = input fraction).
        * ``"guzhov_litvinov"`` – slip model of Guzhov & Litvinov [GuzovLitvinov1979]_ for
          wells; falls back to no slip when the predicted slip velocity is not positive.
        * ``"mukhopadhyay"`` – empirical correlation of Mukhopadhyay
          [Mukhopadhyay1977]_, published as [MukherjeeBeggsBrill1981]_ Eqs. 18
          (uphill) and 20 (downhill), with ``N_Fr = v_m²/(g d)`` and the no-slip
          mixture Reynolds number. The authors fitted 1.5-in. data at
          ``v_m ≈ 2.12 ft/s`` for ±30° to ±90° only and warn against other angles;
          rodlift interpolates linearly between −30° and +30° (a modelling choice). For
          a liquid at rest the input fraction is returned.
    """
    water_fraction, liquid_velocity, rho_oil, rho_water, diameter, inclination, mu_liquid = (
        require_numbers(
            _ARGUMENTS, water_fraction, liquid_velocity, rho_oil, rho_water, diameter,
            inclination, mu_liquid,
        )
    )  # fmt: skip
    return _water_holdup(
        water_fraction, liquid_velocity, rho_oil, rho_water, diameter, inclination, mu_liquid,
        method,
    )  # fmt: skip


def _water_holdup(
    water_fraction: float,
    liquid_velocity: float,
    rho_oil: float,
    rho_water: float,
    diameter: float,
    inclination: float,
    mu_liquid: float,
    method: LiquidDensityMethod,
) -> float:
    """:func:`in_situ_water_holdup` of arguments that are numbers."""
    method = resolve("oil-water holdup", method, LiquidDensityMethod)
    fw = water_fraction
    name: str = method  # runtime check of user input beyond the static Literal type
    if name == "no_slip" or fw <= 0.0:
        return fw
    v_ft = liquid_velocity / units.FT
    rho_o = rho_oil / units.LBM_PER_FT3
    rho_w = rho_water / units.LBM_PER_FT3
    if name == "guzhov_litvinov":
        if rho_o >= rho_w:  # no buoyant slip of oil (heavy oil or light brine)
            return fw
        vm_cm = v_ft * 12.0 * 2.54
        v0 = 18.9 * math.sqrt((rho_w - rho_o) / rho_w)
        vs = v0 - 0.16 * vm_cm
        if vs <= 0.0:
            return fw
        vr = vm_cm / vs
        half = (1.0 - vr) / 2.0
        return float(half + math.sqrt(half**2 + vr * fw))
    if name == "mukhopadhyay":
        if v_ft <= 0.0:  # a liquid at rest: the equations divide by its velocity
            return fw
        d_ft = diameter / units.FT
        rho_l = fw * rho_w + (1.0 - fw) * rho_o
        nre = RE_FIELD * rho_l * v_ft * d_ft / (mu_liquid / units.CP)
        fr = v_ft**2 / (G_FT * d_ft)
        theta = inclination
        if -_INTERP_ANGLE < theta < _INTERP_ANGLE:
            lo = _mukhopadhyay_down(fw, nre, fr, -_INTERP_ANGLE)
            hi = _mukhopadhyay_up(fw, nre, fr, _INTERP_ANGLE)
            hw = lo + (theta + _INTERP_ANGLE) * (hi - lo) / (2.0 * _INTERP_ANGLE)
        elif theta > 0.0:
            hw = _mukhopadhyay_up(fw, nre, fr, theta)
        else:
            hw = _mukhopadhyay_down(fw, nre, fr, theta)
        # The fitted equations can leave [0, 1] outside their data; a holdup cannot.
        return min(max(hw, 0.0), 1.0)
    msg = f"unknown liquid density method: {method!r}"  # pragma: no cover - checked on entry
    raise InvalidInputError(msg)  # pragma: no cover


def liquid_mixture_density(
    water_fraction: float,
    liquid_velocity: float,
    rho_oil: float,
    rho_water: float,
    *,
    diameter: float,
    inclination: float,
    mu_liquid: float,
    method: LiquidDensityMethod = "no_slip",
) -> float:
    """In-situ density of a flowing oil-water liquid, kg/m³.

    ``ρ_L = ρ_o (1 − H_w) + ρ_w H_w`` with ``H_w`` from :func:`in_situ_water_holdup`
    (same parameters).
    """
    water_fraction, liquid_velocity, rho_oil, rho_water, diameter, inclination, mu_liquid = (
        require_numbers(
            _ARGUMENTS, water_fraction, liquid_velocity, rho_oil, rho_water, diameter,
            inclination, mu_liquid,
        )
    )  # fmt: skip
    require_fraction("water_fraction", water_fraction)
    hw = _water_holdup(
        water_fraction, liquid_velocity, rho_oil, rho_water, diameter, inclination, mu_liquid,
        method,
    )  # fmt: skip
    return rho_oil * (1.0 - hw) + rho_water * hw
