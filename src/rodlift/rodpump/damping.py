"""Damping of longitudinal rod vibrations.

Two contributions are combined:

* Gibbs' equivalent viscous damping coefficient ``c = π a ν / (2 L)`` with a
  dimensionless damping factor ``ν`` [Gibbs1963]_;
* viscous shear of the produced fluid in the annulus between rods and tubing, from the
  laminar flow of a Newtonian fluid in a concentric annulus with a moving inner wall
  (rod) and a pressure-driven return flow. It differs between upstroke and downstroke
  because the fluid is lifted with the plunger on the upstroke only.

References
----------
.. [Gibbs1963] Gibbs, S.G. (1963). "Predicting the behavior of sucker-rod pumping
   systems." *J. Pet. Technol.*, 15(7), 769-778.
.. [LekiaEvans1995] Lekia, S.D.L. and Evans, R.D. (1995). "A coupled rod and fluid
   dynamic model for predicting the behavior of sucker-rod pumping systems."
   *SPE Production & Facilities*, 10(1), 26-33.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

__all__ = ["DampingCoefficients", "annulus_k1", "annulus_k2", "damping_coefficients"]


def annulus_k1(tubing_radius: float, rod_radius: float) -> float:
    """Shear-stress factor for rod motion in a concentric annulus, 1/m.

    Wall shear stress on the rod per unit rod velocity and viscosity (Couette part),
    corrected for the zero-net-flow constraint of the closed annulus.
    """
    t, r = tubing_radius, rod_radius
    ln = math.log(r / t)
    a = (t**4 - r**4) * ln + (t**2 - r**2) ** 2
    b = (2.0 * r**2 * ln + (t**2 - r**2)) ** 2
    c = r * ln
    return (a - b) / (c * a)


def annulus_k2(tubing_radius: float, rod_radius: float) -> float:
    """Shear-stress factor for the pressure-driven annular flow, 1/m."""
    t, r = tubing_radius, rod_radius
    a = t**2 - r**2
    b = math.log(r / t)
    c = t**4 - r**4
    return 2.0 * a * (2.0 * r**2 * b + a) / (r * (c * b + a**2))


@dataclass(frozen=True, slots=True)
class DampingCoefficients:
    """Damping coefficients of one rod section, 1/s."""

    upstroke: float
    downstroke: float


def damping_coefficients(
    *,
    sound_speed: float,
    rod_length: float,
    damping_factor: float,
    viscosity: float,
    rod_diameter: float,
    rod_density: float,
    tubing_inner_diameter: float,
    plunger_area: float,
) -> DampingCoefficients:
    """Upstroke and downstroke damping coefficients of a rod section, 1/s.

    Parameters
    ----------
    sound_speed
        Speed of stress waves in the rods, m/s.
    rod_length
        Length used in Gibbs' coefficient (total rod-string length), m.
    damping_factor
        Gibbs' dimensionless damping factor ν (typically 0.05).
    viscosity
        Fluid viscosity in the annulus, Pa·s.
    rod_diameter
        Rod diameter of the section, m.
    rod_density
        Rod material density, kg/m³.
    tubing_inner_diameter
        Tubing inside diameter, m.
    plunger_area
        Pump plunger area, m².
    """
    c_gibbs = math.pi * sound_speed * damping_factor / (2.0 * rod_length)
    rr, rt = rod_diameter / 2.0, tubing_inner_diameter / 2.0
    area = math.pi * rod_diameter**2 / 4.0
    annulus = math.pi * tubing_inner_diameter**2 / 4.0 - area
    k1, k2 = annulus_k1(rt, rr), annulus_k2(rt, rr)
    shear = viscosity * math.pi * rod_diameter / (rod_density * area)
    up = -shear * (k1 - k2 * (plunger_area - area) / annulus)
    up = 2.0 * c_gibbs if up < 0.0 else up + c_gibbs
    down = c_gibbs - shear * (k1 + k2 * area / annulus)
    return DampingCoefficients(upstroke=up, downstroke=down)
