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

__all__ = ["TemperatureModel", "TemperatureProfile", "shiu_beggs_relaxation_distance"]

TemperatureModel: TypeAlias = Literal["linear", "shiu_beggs"]
"""``"linear"``: fluid at the surrounding (geothermal) temperature; ``"shiu_beggs"``:
Ramey-type transient profile with Shiu & Beggs' relaxation distance."""


def shiu_beggs_relaxation_distance(
    mass_rate: float, diameter: float, api: float, gas_sg: float, liquid_density: float
) -> float:
    """Relaxation distance of Shiu & Beggs [ShiuBeggs1980]_, m.

    Correlation for unknown wellhead pressure,
    ``A = 0.0149 w^0.5253 d^-0.2904 API^0.2608 γ_g^4.4146 ρ_L^2.9303`` with ``w`` in
    lbm/s, ``d`` in inches and ``ρ_L`` in lbm/ft³ (``A`` in ft).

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
    """
    w = mass_rate / units.LBM
    d_in = diameter / units.INCH
    rho = liquid_density / units.LBM_PER_FT3
    a_ft = (
        math.exp(-4.2051) * w**0.5253 * d_in**-0.2904 * api**0.2608 * gas_sg**4.4146 * rho**2.9303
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

    def surrounding(self, distance: float) -> float:
        """Surrounding temperature at ``distance`` m from the inlet, K."""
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
