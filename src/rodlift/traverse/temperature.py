"""Flowing-temperature profiles along a pipe.

References
----------
.. [ShiuBeggs1980] Shiu, K.C. and Beggs, H.D. (1980). "Predicting temperatures in
   flowing oil wells." *J. Energy Resour. Technol.*, 102(1), 2-11.
.. [Ramey1962] Ramey, H.J. Jr. (1962). "Wellbore heat transmission." *J. Pet. Technol.*,
   14(4), 427-435.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal, TypeAlias

from rodlift import units
from rodlift._deprecate import keyword_only_after
from rodlift._validate import require_finite
from rodlift.exceptions import InvalidInputError

__all__ = ["TemperatureModel", "TemperatureProfile", "shiu_beggs_relaxation_distance"]

TemperatureModel: TypeAlias = Literal["linear", "shiu_beggs"]
"""``"linear"``: fluid at the surrounding (geothermal) temperature; ``"shiu_beggs"``:
Ramey-type transient profile with Shiu & Beggs' relaxation distance."""


@keyword_only_after(1, "diameter", "api", "gas_sg", "liquid_density", "wellhead_pressure")
def shiu_beggs_relaxation_distance(
    mass_rate: float,
    *,
    diameter: float,
    api: float,
    gas_sg: float,
    liquid_density: float,
    wellhead_pressure: float | None = None,
) -> float:
    """Relaxation distance of Shiu & Beggs [ShiuBeggs1980]_, m.

    Without the wellhead pressure, Table 2 Set 2 of the paper:
    ``A = 0.0149 w^0.5253 d^-0.2904 API^0.2608 γ_g^4.4146 ρ_L^2.9303``. With it, the
    more accurate Set 1:
    ``A = 0.0063 w^0.4882 d^-0.3476 p_wh^0.2219 API^0.2519 γ_g^4.7240 ρ_L^2.9150``.
    Units in the formulas: ``w`` in lbm/s, ``d`` in inches, ``p_wh`` in psig and
    ``ρ_L`` in lbm/ft³ (``A`` in ft).

    Parameters
    ----------
    mass_rate
        Total mass flow rate, kg/s.
    diameter
        Tubing inside diameter, m.
    api
        Stock-tank oil gravity, °API.
    gas_sg
        Gas specific gravity (air = 1).
    liquid_density
        Stock-tank liquid density, kg/m³.
    wellhead_pressure
        Flowing wellhead pressure, Pa absolute (optional; selects Set 1). Must be
        above atmospheric pressure.

    Returns
    -------
    float
        Relaxation distance ``A``, m.

    Examples
    --------
    The worked example of Shiu & Beggs (1980): 9.329 lbm/s, 3-in. tubing, 24 °API,
    γ_g = 0.7, ρ_L = 56.781 lbm/ft³ and 150 psig give A = 2085.7 ft.

    >>> from rodlift import units as u
    >>> a = shiu_beggs_relaxation_distance(
    ...     9.329 * u.LBM, diameter=3.0 * u.INCH, api=24.0, gas_sg=0.7,
    ...     liquid_density=56.781 * u.LBM_PER_FT3, wellhead_pressure=(150.0 + 14.696) * u.PSI)
    >>> round(a / u.FT, 1)
    2085.7
    """
    for name, value in (
        ("mass_rate", mass_rate),
        ("diameter", diameter),
        ("api", api),
        ("gas_sg", gas_sg),
        ("liquid_density", liquid_density),
    ):
        require_finite(name, value, positive=True)
    if wellhead_pressure is not None:
        require_finite("wellhead_pressure", wellhead_pressure, positive=True)
    w = mass_rate / units.LBM
    d_in = diameter / units.INCH
    rho = liquid_density / units.LBM_PER_FT3
    if wellhead_pressure is None:
        a_ft = 0.0149 * w**0.5253 * d_in**-0.2904 * api**0.2608 * gas_sg**4.4146 * rho**2.9303
    else:
        p_g = wellhead_pressure / units.PSI - 14.696
        if p_g <= 0.0:
            msg = "wellhead_pressure must be above atmospheric pressure"
            raise InvalidInputError(msg)
        a_ft = (
            0.0063
            * w**0.4882
            * d_in**-0.3476
            * p_g**0.2219
            * api**0.2519
            * gas_sg**4.7240
            * rho**2.9150
        )
    return float(a_ft * units.FT)


@dataclass(frozen=True, slots=True)
class TemperatureProfile:
    """Flowing temperature as a function of distance from the pipe inlet.

    The surrounding (geothermal) temperature varies linearly with distance along the pipe
    from ``inlet_temperature`` at the inlet to ``outlet_temperature`` at the outlet.
    With a ``relaxation_distance`` ``A`` the
    fluid temperature follows Ramey's solution [Ramey1962]_ with the fluid entering at
    the surrounding temperature:

    ``T(z) = T_e(z) + A g (1 − e^{−z/A})``,

    where ``z`` is the distance from the inlet and ``g`` the rate at which the
    surrounding temperature falls per unit distance along the pipe.

    Attributes
    ----------
    inlet_temperature, outlet_temperature
        Surrounding temperature at the inlet and outlet, K.
    length
        Pipe length, m.
    rise
        Net elevation gain from inlet to outlet, m (0 for horizontal pipes).
    relaxation_distance
        Ramey relaxation distance, m; ``None`` means the fluid is always at the
        surrounding temperature (linear profile).
    """

    inlet_temperature: float
    outlet_temperature: float
    length: float
    rise: float = 0.0
    relaxation_distance: float | None = None

    def __post_init__(self) -> None:
        require_finite("inlet_temperature", self.inlet_temperature, positive=True)
        require_finite("outlet_temperature", self.outlet_temperature, positive=True)
        require_finite("length", self.length, positive=True)
        require_finite("rise", self.rise)
        if self.relaxation_distance is not None:
            require_finite("relaxation_distance", self.relaxation_distance, positive=True)

    def surrounding(self, distance: float) -> float:
        """Surrounding temperature at ``distance`` m from the inlet, K.

        Parameters
        ----------
        distance
            Distance from the pipe inlet, measured along the pipe, m.

        Returns
        -------
        float
            Surrounding (geothermal) temperature at that distance, K.
        """
        return self.inlet_temperature + (self.outlet_temperature - self.inlet_temperature) * (
            distance / self.length
        )

    def __call__(self, distance: float) -> float:
        """Fluid temperature at ``distance`` m from the inlet, K."""
        t_e = self.surrounding(distance)
        a = self.relaxation_distance
        if a is None or a <= 0.0 or self.rise == 0.0:
            return t_e
        g = (self.inlet_temperature - self.outlet_temperature) / self.length
        return t_e + a * g * (1.0 - math.exp(-distance / a))
