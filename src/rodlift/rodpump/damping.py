"""Damping of longitudinal rod vibrations.

Two contributions are combined:

* Gibbs' equivalent viscous damping coefficient ``c = π a ν / (2 L)`` with a
  dimensionless damping factor ``ν`` [Gibbs1963]_;
* viscous shear of the produced fluid in the annulus between rods and tubing, after Lea
  [Lea1991]_: laminar flow of a Newtonian fluid in a concentric annulus with a moving
  inner wall (rod) and a pressure-driven flow, which differs between upstroke and
  downstroke because the fluid is lifted with the plunger on the upstroke only. What
  sets the two apart is the travelling valve: closed, the plunger carries the fluid
  column, which moves with it; open, the rods move through fluid that only they
  displace. The simulator uses the "upstroke" coefficient whenever the valve is closed
  (also while the fluid in the pump is compressed on the way down) and the "downstroke"
  coefficient whenever it is open; in the time step in which the valve opens or closes,
  each of them for the time that its state lasts.

Lea presents the annulus model as an alternative to Gibbs' coefficient; rodlift adds
the two (the Gibbs term then represents the remaining, non-viscous losses). Lea notes
that his upstroke coefficient can come out negative (a fluid column lifted faster than
the rods, e.g. a large plunger in a narrow annulus); rodlift then floors the annulus
term at zero, so the coefficient never falls below Gibbs' and varies continuously with
the viscosity. Set the fluid viscosity to zero for Gibbs damping alone.

References
----------
.. [Gibbs1963] Gibbs, S.G. (1963). "Predicting the behavior of sucker-rod pumping
   systems." *J. Pet. Technol.*, 15(7), 769-778.
.. [Lea1991] Lea, J.F. (1991). "Modeling forces on a beam-pump system during pumping of
   highly viscous crude." *SPE Production Engineering*, 6(4), 420-426.
   doi:10.2118/20672-PA.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from rodlift._validate import require_finite
from rodlift.exceptions import InvalidInputError

__all__ = ["DampingCoefficients", "annulus_k1", "annulus_k2", "damping_coefficients"]


def annulus_k1(tubing_radius: float, rod_radius: float) -> float:
    """Shear-stress factor for rod motion in a concentric annulus, 1/m.

    Wall shear stress on the rod per unit rod velocity and viscosity (Couette part),
    corrected for the zero-net-flow constraint of the closed annulus.

    Parameters
    ----------
    tubing_radius
        Inside radius of the tubing, m.
    rod_radius
        Radius of the rod body, m (smaller than ``tubing_radius``).

    Returns
    -------
    float
        Shear-stress factor, 1/m.
    """
    t, r = tubing_radius, rod_radius
    ln = math.log(r / t)
    a = (t**4 - r**4) * ln + (t**2 - r**2) ** 2
    b = (2.0 * r**2 * ln + (t**2 - r**2)) ** 2
    c = r * ln
    return (a - b) / (c * a)


def annulus_k2(tubing_radius: float, rod_radius: float) -> float:
    """Shear-stress factor for the pressure-driven annular flow, 1/m.

    Parameters
    ----------
    tubing_radius
        Inside radius of the tubing, m.
    rod_radius
        Radius of the rod body, m (smaller than ``tubing_radius``).

    Returns
    -------
    float
        Shear-stress factor, 1/m.
    """
    t, r = tubing_radius, rod_radius
    a = t**2 - r**2
    b = math.log(r / t)
    c = t**4 - r**4
    return 2.0 * a * (2.0 * r**2 * b + a) / (r * (c * b + a**2))


@dataclass(frozen=True, slots=True)
class DampingCoefficients:
    """Damping coefficients of one rod section, 1/s.

    Attributes
    ----------
    upstroke
        Damping coefficient with the travelling valve closed (the plunger carries the
        fluid column, as on the upstroke), 1/s.
    downstroke
        Damping coefficient with the travelling valve open (the rods move through fluid
        that only they displace, as on the downstroke), 1/s.
    """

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

    Returns
    -------
    DampingCoefficients
        Upstroke and downstroke coefficients, 1/s: Gibbs' coefficient plus the annulus
        term of each state of the travelling valve (floored at zero), so never below
        Gibbs' coefficient.
    """
    for name, value in (
        ("sound_speed", sound_speed),
        ("rod_length", rod_length),
        ("rod_diameter", rod_diameter),
        ("rod_density", rod_density),
        ("tubing_inner_diameter", tubing_inner_diameter),
        ("plunger_area", plunger_area),
    ):
        require_finite(name, value, positive=True)
    for name, value in (("damping_factor", damping_factor), ("viscosity", viscosity)):
        require_finite(name, value)
        if value < 0.0:
            msg = f"{name} must be non-negative, got {value!r}"
            raise InvalidInputError(msg)
    if tubing_inner_diameter <= rod_diameter:
        msg = "tubing_inner_diameter must exceed rod_diameter"
        raise InvalidInputError(msg)
    c_gibbs = math.pi * sound_speed * damping_factor / (2.0 * rod_length)
    rr, rt = rod_diameter / 2.0, tubing_inner_diameter / 2.0
    area = math.pi * rod_diameter**2 / 4.0
    annulus = math.pi * tubing_inner_diameter**2 / 4.0 - area
    k1, k2 = annulus_k1(rt, rr), annulus_k2(rt, rr)
    shear = viscosity * math.pi * rod_diameter / (rod_density * area)
    lea_up = -shear * (k1 - k2 * (plunger_area - area) / annulus)
    lea_down = -shear * (k1 + k2 * area / annulus)
    return DampingCoefficients(
        upstroke=c_gibbs + max(lea_up, 0.0), downstroke=c_gibbs + max(lea_down, 0.0)
    )
