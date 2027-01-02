"""The rod-fluid damping against the equations of Lea (1991), as printed.

Lea, J.F. (1991). "Modeling forces on a beam-pump system during pumping of highly viscous
crude." *SPE Production Engineering*, November 1991, pp. 420-426. Appendix A (p. 425) has
the laminar flow between a rod that moves at ``v_r`` and the tubing: the velocity profile
(Eq. A-4), the mean velocity of the fluid on each stroke (Eqs. A-7a and A-7b), the
pressure term that carries a mean velocity (Eq. A-9) and the shear stress on the rod
(Eq. A-12). The example of the paper has 1-in. rods in tubing of 2.992-in. inside
diameter and an oil of 15,850 cp (pp. 421-422).

``r_i`` is the radius of the rod and ``r_o`` the inside radius of the tubing, as in the
paper. The ratio ``A`` is the mean velocity of the fluid over the velocity of the rod
(Eq. A-8), positive when the fluid moves with the rod.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from rodlift import units as u
from rodlift.rodpump import damping_coefficients
from rodlift.rodpump.damping import annulus_k1, annulus_k2

ROD = 1.0 * u.INCH  # the example of the paper
TUBING = 2.992 * u.INCH
VISCOSITY = 15.85  # Pa·s: 15,850 cp at 68 °F
STEEL = 7850.0  # kg/m³; not in the paper, and no ratio below depends on it

# (rod diameter, tubing inside diameter), in.: the example of the paper and three others.
GEOMETRIES = [(1.0, 2.992), (0.75, 1.995), (0.875, 2.441), (1.125, 2.441)]
# Mean velocity of the fluid over the velocity of the rod: against the rod, none, with it.
RATIOS = [-0.5, -0.126, 0.0, 0.26, 0.83, 1.5]


def _pressure_term(
    viscosity: float, rod_velocity: float, ratio: float, r_i: float, r_o: float
) -> float:
    """``P`` of Eq. A-9: the pressure gradient, with gravity, of a mean velocity."""
    return (
        -8.0
        * viscosity
        * rod_velocity
        * (ratio - r_i**2 / (r_i**2 - r_o**2) + 1.0 / (2.0 * math.log(r_i / r_o)))
        / (r_i**2 + r_o**2 + (r_i**2 - r_o**2) / math.log(r_o / r_i))
    )


def _shear_on_rod(viscosity: float, rod_velocity: float, p: float, r_i: float, r_o: float) -> float:
    """Eq. A-12: the shear stress on the rod, ``τ = -μ dv_z/dr`` at ``r_i``."""
    return -viscosity * (
        p * r_i / (2.0 * viscosity)
        + (rod_velocity - p / (4.0 * viscosity) * (r_i**2 - r_o**2)) / (r_i * math.log(r_i / r_o))
    )


def _velocity(
    radius: np.ndarray, viscosity: float, rod_velocity: float, p: float, r_i: float, r_o: float
) -> np.ndarray:
    """Eq. A-4: the velocity of the fluid between the rod and the tubing."""
    couette = (rod_velocity - p / (4.0 * viscosity) * (r_i**2 - r_o**2)) / math.log(r_i / r_o)
    return np.asarray(p / (4.0 * viscosity) * (radius**2 - r_o**2) + np.log(radius / r_o) * couette)


@pytest.mark.parametrize(("rod", "tubing"), GEOMETRIES)
@pytest.mark.parametrize("ratio", RATIOS)
def test_annulus_factors_are_the_shear_stress_of_lea(
    rod: float, tubing: float, ratio: float
) -> None:
    """Eq. A-12 with the ``P`` of Eq. A-9 is ``τ = -μ v_r (k1 - k2 A)``, exactly."""
    r_i, r_o = rod * u.INCH / 2.0, tubing * u.INCH / 2.0
    rod_velocity = 0.5 * u.FT  # the velocity of the figures of the paper; τ is linear in it
    p = _pressure_term(VISCOSITY, rod_velocity, ratio, r_i, r_o)
    printed = _shear_on_rod(VISCOSITY, rod_velocity, p, r_i, r_o)
    k1, k2 = annulus_k1(r_o, r_i), annulus_k2(r_o, r_i)
    assert -VISCOSITY * rod_velocity * (k1 - k2 * ratio) == pytest.approx(printed, rel=1e-10)


@pytest.mark.parametrize(("rod", "tubing"), GEOMETRIES)
@pytest.mark.parametrize("ratio", RATIOS)
def test_printed_equations_agree_with_one_another(rod: float, tubing: float, ratio: float) -> None:
    """The profile of Eq. A-4 with the ``P`` of Eq. A-9, and its slope at the rod.

    It has the velocity of the rod at the rod and none at the tubing; its mean over the
    area of the annulus is the mean velocity that Eq. A-9 was given (Eq. A-5, by
    quadrature); and its slope at the rod is the shear stress of Eq. A-12. So a misprint
    in one of the three would show.
    """
    r_i, r_o = rod * u.INCH / 2.0, tubing * u.INCH / 2.0
    rod_velocity = 0.5 * u.FT
    p = _pressure_term(VISCOSITY, rod_velocity, ratio, r_i, r_o)
    radius = np.linspace(r_i, r_o, 20_001)
    velocity = _velocity(radius, VISCOSITY, rod_velocity, p, r_i, r_o)
    assert velocity[0] == pytest.approx(rod_velocity, rel=1e-12)
    assert velocity[-1] == pytest.approx(0.0, abs=1e-12)
    flow = velocity * radius  # the trapezoidal rule, written out
    mean = float(np.sum((flow[1:] + flow[:-1]) * np.diff(radius))) / (r_o**2 - r_i**2)
    assert mean == pytest.approx(ratio * rod_velocity, abs=1e-7 * rod_velocity)
    step = 1.0e-6 * r_i
    near = _velocity(np.array([r_i - step, r_i + step]), VISCOSITY, rod_velocity, p, r_i, r_o)
    slope = (near[1] - near[0]) / (2.0 * step)
    printed = _shear_on_rod(VISCOSITY, rod_velocity, p, r_i, r_o)
    assert -VISCOSITY * slope == pytest.approx(printed, rel=1e-6)


def _annulus_term(plunger: float) -> tuple[float, float]:
    """The rod-fluid term of each stroke for the example of the paper, 1/s (no Gibbs term)."""
    coefficients = damping_coefficients(
        sound_speed=16_300.0 * u.FT,
        rod_length=1_898.0 * u.FT,
        damping_factor=0.0,
        viscosity=VISCOSITY,
        rod_diameter=ROD,
        rod_density=STEEL,
        tubing_inner_diameter=TUBING,
        plunger_area=math.pi * (plunger * u.INCH) ** 2 / 4.0,
    )
    return coefficients.upstroke, coefficients.downstroke


def test_damping_of_each_stroke_is_the_shear_stress_of_lea() -> None:
    """The coefficient of each stroke from Eqs. A-7, A-9 and A-12, for a 1.75-in. plunger.

    The drag on a length of rod is the shear stress on its surface, ``τ 2π r_i`` (Eq.
    A-11a), and the damping coefficient is that drag over the mass of the length and its
    velocity. On the upstroke the plunger lifts the fluid with the rods (Eq. A-7b). On
    the downstroke "fluid is flowing up while the rods are going down. The fluid flows up
    because the rods displace fluid" (p. 422): the ratio of Eq. A-7a, against the rods.
    """
    r_i, r_o = ROD / 2.0, TUBING / 2.0
    rod_area, tubing_area = math.pi * r_i**2, math.pi * r_o**2
    plunger_area = math.pi * (1.75 * u.INCH) ** 2 / 4.0
    rod_velocity = 0.5 * u.FT
    printed = []
    for ratio in (
        (plunger_area - rod_area) / (tubing_area - rod_area),  # Eq. A-7b, upstroke
        -rod_area / (tubing_area - rod_area),  # Eq. A-7a, downstroke
    ):
        p = _pressure_term(VISCOSITY, rod_velocity, ratio, r_i, r_o)
        shear = _shear_on_rod(VISCOSITY, rod_velocity, p, r_i, r_o)
        printed.append(shear * 2.0 * math.pi * r_i / (STEEL * rod_area * rod_velocity))
    upstroke, downstroke = _annulus_term(1.75)
    assert upstroke == pytest.approx(printed[0], rel=1e-10)
    assert downstroke == pytest.approx(printed[1], rel=1e-10)
    # "The drag is always in a direction opposite the motion of the rods on the downstroke."
    assert 0.0 < upstroke < downstroke


def test_plunger_of_no_upstroke_drag_on_the_rods() -> None:
    """The plunger of "almost zero upstroke drag on the rods": 2.33 in. (p. 422).

    For the example of the paper the drag of the upstroke is none at 2.34 in.: at 2.33 in.
    it is 1 % of the drag of the downstroke. Smaller plungers leave "a net downward
    viscous drag on the rods on the upstroke"; with the 2.75-in. plunger of the well the
    fluid is "traveling faster than the rods, giving a local upward fluid drag (and a
    negative drag coefficient if only rod drag is considered)", which rodlift holds at
    zero.
    """
    r_i, r_o = ROD / 2.0, TUBING / 2.0
    k1, k2 = annulus_k1(r_o, r_i), annulus_k2(r_o, r_i)
    # No drag where the mean velocity of the fluid is k1/k2 of the velocity of the rods.
    no_drag = math.sqrt(ROD**2 + (TUBING**2 - ROD**2) * k1 / k2) / u.INCH
    assert no_drag == pytest.approx(2.33, abs=0.02)
    downstroke = _annulus_term(2.33)[1]
    assert 0.0 < _annulus_term(2.33)[0] < 0.02 * downstroke
    assert _annulus_term(1.75)[0] > _annulus_term(2.25)[0] > _annulus_term(2.33)[0]
    assert _annulus_term(2.75)[0] == 0.0
    # The plunger does not change the downstroke: the rods alone displace the fluid.
    assert _annulus_term(2.75)[1] == downstroke
