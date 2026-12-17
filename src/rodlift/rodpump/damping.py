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

The annulus term is the shear stress on the rod of Lea's Appendix A. His Eq. A-12, with
the pressure term of his Eq. A-9, is ``τ = -μ v_r (k1 - k2 A)``: ``k1`` and ``k2`` are
:func:`annulus_k1` and :func:`annulus_k2`, and ``A`` is the mean velocity of the fluid
over the velocity of the rod. With the travelling valve closed the plunger lifts the
fluid, ``A = (A_p - A_r)/(A_t - A_r)`` (Eq. A-7b); with it open the fluid that the rods
displace flows against them, ``A = -A_r/(A_t - A_r)`` (Eq. A-7a). The sentence after his
Eq. A-8 gives the two ratios with the strokes exchanged. The two equations, his p. 422
(on the downstroke "fluid is flowing up while the rods are going down") and the
plunger that he gives for no drag on the upstroke of his example (2.33 in.; these
factors give 2.34 in.) agree with one another and not with that sentence.

Lea's Appendix B then lumps the drag on the rods and the couplings, the pressure that
the friction of the flow puts on the plunger, and the drag of the plunger in its barrel
into one coefficient for each stroke (Eq. B-5). The term of rodlift has the drag on the
rod body only.

References
----------
.. [Gibbs1963] Gibbs, S.G. (1963). "Predicting the behavior of sucker-rod pumping
   systems." *J. Pet. Technol.*, 15(7), 769-778.
.. [Lea1991] Lea, J.F. (1991). "Modeling forces on a beam-pump system during pumping of
   highly viscous crude." *SPE Production Engineering*, 6(4), 420-426.
   doi:10.2118/20672-PA. Appendix A (Eqs. A-4, A-7, A-9 and A-12) and the example of
   pp. 421-422.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from rodlift._kinds import of_kind
from rodlift._validate import require_finite, require_number, require_numbers
from rodlift.exceptions import InvalidInputError

__all__ = ["DampingCoefficients", "annulus_k1", "annulus_k2", "damping_coefficients"]

_COEFFICIENT_ARGUMENTS = (
    "sound_speed", "rod_length", "damping_factor", "viscosity", "rod_diameter",
    "rod_density", "tubing_inner_diameter", "plunger_area",
)  # fmt: skip


def _radii(tubing_radius: float, rod_radius: float) -> tuple[float, float]:
    """The two radii of an annulus, refused unless ``0 < rod_radius < tubing_radius``."""
    t = require_number("tubing_radius", tubing_radius, positive=True)
    r = require_number("rod_radius", rod_radius, positive=True)
    if not r < t:
        msg = (
            f"rod_radius must be smaller than tubing_radius, got {r!r} and {t!r}: the rod "
            "moves inside the tubing"
        )
        raise InvalidInputError(msg)
    return t, r


def annulus_k1(tubing_radius: float, rod_radius: float) -> float:
    """Shear-stress factor for rod motion in a concentric annulus, 1/m.

    Wall shear stress on the rod per unit rod velocity and viscosity (Couette part),
    corrected for the zero-net-flow constraint of the closed annulus. With
    :func:`annulus_k2`, the shear stress on a rod that moves at ``v`` is
    ``-μ v (k1 - k2 A)`` where the mean velocity of the fluid is ``A v`` [Lea1991]_
    (Eq. A-12 with the pressure term of Eq. A-9).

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

    Raises
    ------
    InvalidInputError
        Unless ``0 < rod_radius < tubing_radius``, both finite.
    """
    t, r = _radii(tubing_radius, rod_radius)
    ln = math.log(r / t)
    a = (t**4 - r**4) * ln + (t**2 - r**2) ** 2
    b = (2.0 * r**2 * ln + (t**2 - r**2)) ** 2
    c = r * ln
    return (a - b) / (c * a)


def annulus_k2(tubing_radius: float, rod_radius: float) -> float:
    """Shear-stress factor for the pressure-driven annular flow, 1/m.

    The part of the shear stress on the rod that goes with the mean velocity of the
    fluid (see :func:`annulus_k1`) [Lea1991]_.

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

    Raises
    ------
    InvalidInputError
        Unless ``0 < rod_radius < tubing_radius``, both finite.
    """
    t, r = _radii(tubing_radius, rod_radius)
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

    upstroke: float = field(metadata=of_kind("damping_coefficient"))
    downstroke: float = field(metadata=of_kind("damping_coefficient"))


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

    The annulus term of a stroke is the drag on the surface of the rod over its mass and
    its velocity, ``-μ π d (k1 - k2 A) / (ρ A_r)``, with the ratio ``A`` of the mean
    velocity of the fluid to that of the rod on that stroke (see the module
    documentation) [Lea1991]_.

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
    (
        sound_speed, rod_length, damping_factor, viscosity, rod_diameter, rod_density,
        tubing_inner_diameter, plunger_area,
    ) = require_numbers(
        _COEFFICIENT_ARGUMENTS, sound_speed, rod_length, damping_factor, viscosity,
        rod_diameter, rod_density, tubing_inner_diameter, plunger_area,
    )  # fmt: skip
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
