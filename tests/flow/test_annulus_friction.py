"""Friction of laminar flow in an annulus (Brill & Mukherjee 1999; Snyder & Goldstein 1965)."""

from __future__ import annotations

import math

import numpy as np
import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from rodlift.exceptions import InvalidInputError
from rodlift.flow import FlowState, single_phase_gradient
from rodlift.flow.friction import (
    _trigamma,
    annulus_friction_geometry,
    fanning_friction_factor,
    moody_friction_factor,
)
from rodlift.traverse import PipeSection

IN = 0.0254
ratios = st.floats(1e-3, 0.99)
eccentricities = st.floats(0.0, 1.0)


# --------------------------------------------------------------------------- #
# Published values
# --------------------------------------------------------------------------- #
def test_concentric_limits_of_the_monograph() -> None:
    """Brill & Mukherjee (1999), p. 12 and 13, on Fig. 2.6: 16 for a pipe, 24 as K → 1."""
    assert annulus_friction_geometry(0.0) == 16.0
    assert annulus_friction_geometry(0.99) == pytest.approx(24.0, rel=1e-5)
    assert annulus_friction_geometry(0.9999) == 24.0
    # Eq. 2.50 itself, at the K = 0.553 of the dashed line of Fig. 2.6.
    k = 0.553
    eq_2_50 = 16.0 * (1.0 - k) ** 2 / ((1.0 - k**4) / (1.0 - k**2) - (1.0 - k**2) / math.log(1 / k))
    assert annulus_friction_geometry(k) == pytest.approx(eq_2_50, rel=1e-13)


@pytest.mark.parametrize(
    ("ratio", "eccentricity", "read"),
    [
        # Snyder & Goldstein (1965), Fig. 8, read from the curves (to about 0.2).
        (1 / 2, 0.1, 23.5), (5 / 6, 0.1, 23.6), (1 / 2, 0.5, 17.7), (5 / 6, 0.5, 17.5),
        # Brill & Mukherjee (1999), Fig. 2.6, read at K = 0.553 (to about 0.3).
        (0.553, 0.5, 17.6), (0.553, 0.8, 12.6), (0.553, 1.0, 10.1),
    ],
)  # fmt: skip
def test_values_read_from_the_published_figures(
    ratio: float, eccentricity: float, read: float
) -> None:
    assert annulus_friction_geometry(ratio, eccentricity) == pytest.approx(read, abs=0.35)


def _as_printed(ratio: float, eccentricity: float) -> float:
    """Eqs. 2.52 to 2.55 of the monograph, letter by letter."""
    k, e = ratio, eccentricity
    eta_i = math.acosh((k * (1 + e**2) + (1 - e**2)) / (2 * k * e))
    eta_o = math.acosh((k * (1 - e**2) + (1 + e**2)) / (2 * k * e))
    n = np.arange(1, 2000)
    # 2n/(e^(2nηᵢ) − e^(2nη₀)) without an overflow; as printed η₀ is the larger of the two.
    assert eta_o > eta_i
    series = -float(np.sum(2 * n * np.exp(-2 * n * eta_o) / -np.expm1(-2 * n * (eta_o - eta_i))))
    phi = (math.cosh(eta_i) - math.cosh(eta_o)) ** 2 * (1 / (eta_i - eta_o) - 2 * series) + 0.25 * (
        1 / math.sinh(eta_o) ** 4 - 1 / math.sinh(eta_i) ** 4
    )
    return 4 * (1 - k) ** 2 * (1 - k**2) / (phi * math.sinh(eta_o) ** 4)


def test_the_equations_as_printed_are_not_the_ones_of_the_figure() -> None:
    """The evidence for the three corrections: as printed the parameter is negative."""
    printed = _as_printed(0.5, 0.5)
    assert printed == pytest.approx(-0.00618, rel=1e-3)
    assert annulus_friction_geometry(0.5, 0.5) == pytest.approx(17.7, abs=0.1)  # Fig. 2.6


# --------------------------------------------------------------------------- #
# An independent solution
# --------------------------------------------------------------------------- #
def _numerical(ratio: float, eccentricity: float, n_xi: int = 1024, n_eta: int = 1200) -> float:
    """``F`` from ``∇²u = −1`` with ``u = 0`` on both walls, solved numerically.

    In bipolar coordinates the annulus is the rectangle ``η₀ ≤ η ≤ ηᵢ``, ``0 ≤ ξ < 2π``,
    and the equation is ``u_ξξ + u_ηη = −a²/(cosh η − cos ξ)²``: Fourier modes in ``ξ``,
    second-order differences in ``η``. Nothing of the series is used but the geometry.
    """
    outer, inner = 1.0, ratio
    centres = eccentricity * (outer - inner)
    eta_i = math.acosh((outer**2 - inner**2 - centres**2) / (2 * inner * centres))
    eta_o = math.acosh((outer**2 - inner**2 + centres**2) / (2 * outer * centres))
    a = inner * math.sinh(eta_i)
    xi = 2 * math.pi * np.arange(n_xi) / n_xi
    eta = np.linspace(eta_o, eta_i, n_eta + 1)
    h = eta[1] - eta[0]
    jacobian = a**2 / (np.cosh(eta)[:, None] - np.cos(xi)[None, :]) ** 2
    source = np.fft.rfft(jacobian, axis=1)
    # One tridiagonal system for each mode m: (u[j-1] + u[j+1])/h² − (2/h² + m²) u[j] = −s[j].
    # Thomas' algorithm along η, for all the modes at once.
    m = np.arange(source.shape[1])
    diagonal = -2 / h**2 - m**2
    side = 1 / h**2
    size = n_eta - 1
    upper = np.zeros((size, len(m)))
    right = np.zeros((size, len(m)), dtype=complex)
    upper[0] = side / diagonal
    right[0] = -source[1] / diagonal
    for j in range(1, size):
        pivot = diagonal - side * upper[j - 1]
        upper[j] = side / pivot
        right[j] = (-source[j + 1] - side * right[j - 1]) / pivot
    modes = np.zeros_like(source)
    modes[size] = right[size - 1]
    for j in range(size - 1, 0, -1):
        modes[j] = right[j - 1] - upper[j - 1] * modes[j + 1]
    velocity = np.fft.irfft(modes, n=n_xi, axis=1)
    along_xi = (velocity * jacobian).sum(axis=1) * (2 * math.pi / n_xi)
    flow = float(np.sum((along_xi[1:] + along_xi[:-1]) / 2) * h)
    area = math.pi * (outer**2 - inner**2)
    hydraulic_diameter = 2 * (outer - inner)
    # f = (dp/dz) d_h / (2 ρ v²) and Re = ρ v d_h / μ, with v = flow/area.
    return hydraulic_diameter**2 * area / (2 * flow)


@pytest.mark.parametrize("ratio", [0.1, 0.875 / 2.441, 0.553, 5 / 6])
@pytest.mark.parametrize("eccentricity", [0.1, 0.5, 0.9, 0.95])
def test_against_a_numerical_solution_of_the_flow(ratio: float, eccentricity: float) -> None:
    assert annulus_friction_geometry(ratio, eccentricity) == pytest.approx(
        _numerical(ratio, eccentricity), rel=2e-4
    )


# --------------------------------------------------------------------------- #
# Identities and limits
# --------------------------------------------------------------------------- #
def _series(ratio: float, eccentricity: float, terms: int) -> float:
    """The corrected Eqs. 2.52 to 2.55 in the form of the monograph, with many terms."""
    k, e = ratio, eccentricity
    eta_i = math.acosh((k * (1 + e**2) + (1 - e**2)) / (2 * k * e))
    eta_o = math.acosh((k * (1 - e**2) + (1 + e**2)) / (2 * e))
    n = np.arange(1, terms + 1)
    series = float(np.sum(2 * n * np.exp(-2 * n * eta_i) / -np.expm1(-2 * n * (eta_i - eta_o))))
    coth = 1 / math.tanh(eta_i) - 1 / math.tanh(eta_o)
    phi = coth**2 * (1 / (eta_o - eta_i) - 2 * series) + 0.25 * (
        1 / math.sinh(eta_o) ** 4 - 1 / math.sinh(eta_i) ** 4
    )
    return 4 * (1 - k) ** 2 * (1 - k**2) / (phi * math.sinh(eta_o) ** 4)


@pytest.mark.parametrize("ratio", [0.05, 0.3, 0.7, 0.95])
def test_the_form_of_the_monograph_and_the_one_computed(ratio: float) -> None:
    # Not closer, and not for a smaller e: the form of the monograph subtracts numbers
    # that are nearly equal.
    for eccentricity in (0.1, 0.3, 0.8, 0.99):
        assert annulus_friction_geometry(ratio, eccentricity) == pytest.approx(
            _series(ratio, eccentricity, 3000), rel=1e-6
        )


@pytest.mark.parametrize("ratio", [0.05, 0.3, 0.7, 0.95])
def test_a_string_near_the_wall_and_on_it(ratio: float) -> None:
    """From e = 0.999 the result goes straight to the limit: the series, summed far, agrees."""
    for eccentricity in (0.9995, 0.9999):
        assert annulus_friction_geometry(ratio, eccentricity) == pytest.approx(
            _series(ratio, eccentricity, 200_000), rel=1e-6
        )
    on_the_wall = annulus_friction_geometry(ratio, 1.0)
    assert annulus_friction_geometry(ratio, 1.0 - 1e-9) == pytest.approx(on_the_wall, rel=1e-7)
    assert annulus_friction_geometry(ratio, 0.999) == pytest.approx(
        _series(ratio, 0.999, 50_000), rel=1e-9
    )
    assert on_the_wall < 16.0 < annulus_friction_geometry(ratio)  # less than a pipe, and more


def test_trigamma() -> None:
    values = _trigamma(np.array([1.0, 2.0, 1.5, 500.0, 501.0]))
    assert values[0] == pytest.approx(math.pi**2 / 6.0, rel=1e-13)
    assert values[1] == pytest.approx(math.pi**2 / 6.0 - 1.0, rel=1e-13)
    assert values[2] == pytest.approx(math.pi**2 / 2.0 - 4.0, rel=1e-13)  # ψ₁(1/2) − 4
    assert values[3] - values[4] == pytest.approx(1.0 / 500.0**2, rel=1e-9)  # the recurrence
    assert values[3] == pytest.approx(1 / 500 + 0.5 / 500**2 + 1 / (6 * 500**3), rel=1e-12)


@pytest.mark.parametrize("eccentricity", [0.0, 0.4, 1.0])
def test_a_narrow_gap(eccentricity: float) -> None:
    """Above K = 0.998 the limit of a narrow gap, 24/(1 + 3e²/2), which the series joins."""
    limit = 24.0 / (1.0 + 1.5 * eccentricity**2)
    assert annulus_friction_geometry(0.9985, eccentricity) == limit
    assert annulus_friction_geometry(0.998, eccentricity) == pytest.approx(limit, rel=2e-6)
    assert annulus_friction_geometry(0.9, eccentricity) == pytest.approx(limit, rel=3e-3)


def test_an_eccentricity_too_small_to_tell() -> None:
    centred = annulus_friction_geometry(0.4)
    assert annulus_friction_geometry(0.4, 9e-7) == centred
    assert annulus_friction_geometry(0.4, 2e-6) == pytest.approx(centred, rel=1e-10)
    assert annulus_friction_geometry(0.4, 2e-6) != centred


@given(ratio=ratios, eccentricity=eccentricities)
@example(ratio=0.99, eccentricity=1e-5)  # the subtractions cost 2 parts in 10⁹ here
def test_between_a_string_on_the_wall_and_one_on_the_axis(
    ratio: float, eccentricity: float
) -> None:
    value = annulus_friction_geometry(ratio, eccentricity)
    on_the_wall, centred = annulus_friction_geometry(ratio, 1.0), annulus_friction_geometry(ratio)
    # To the accuracy of the function near a diameter ratio of 1 (see its notes).
    assert on_the_wall * (1 - 1e-7) <= value <= centred * (1 + 1e-7)
    assert 9.5 < value <= 24.0


@given(ratio=ratios, low=eccentricities, high=eccentricities)
def test_falls_as_the_string_moves_off_the_axis(ratio: float, low: float, high: float) -> None:
    low, high = sorted((low, high))
    assert annulus_friction_geometry(ratio, high) <= annulus_friction_geometry(ratio, low) * (
        1 + 1e-7
    )


def test_arrays_broadcast_and_scalars_stay_scalars() -> None:
    assert isinstance(annulus_friction_geometry(0.3, 0.2), float)
    ratio = np.array([0.0, 0.2, 0.5, 0.9, 0.999])
    eccentricity = np.array([[0.0], [1e-7], [0.5], [0.9995], [1.0]])
    grid = annulus_friction_geometry(ratio, eccentricity)
    assert isinstance(grid, np.ndarray)
    assert grid.shape == (5, 5)
    for i, e in enumerate(eccentricity[:, 0]):
        for j, k in enumerate(ratio):
            assert grid[i, j] == annulus_friction_geometry(float(k), float(e))
    assert np.all(grid[:, 0] == 16.0)  # no string: a pipe, wherever the axis is said to be


@pytest.mark.parametrize(
    ("ratio", "eccentricity", "text"),
    [
        (1.0, 0.0, "diameter_ratio"), (-0.1, 0.0, "diameter_ratio"),
        (math.nan, 0.0, "diameter_ratio"),
        (0.5, 1.1, "eccentricity"), (0.5, -0.1, "eccentricity"), (0.5, math.nan, "eccentricity"),
    ],
)  # fmt: skip
def test_impossible_geometry(ratio: float, eccentricity: float, text: str) -> None:
    with pytest.raises(InvalidInputError, match=text):
        annulus_friction_geometry(ratio, eccentricity)


# --------------------------------------------------------------------------- #
# Where it is used
# --------------------------------------------------------------------------- #
def test_friction_factor_of_laminar_flow_only() -> None:
    assert moody_friction_factor(1000.0, 1e-4, friction_geometry=24.0) == 96.0 / 1000.0
    assert fanning_friction_factor(1000.0) == 16.0 / 1000.0
    np.testing.assert_array_equal(
        moody_friction_factor(np.array([500.0, 2100.0]), 0.0, friction_geometry=20.0),
        [80.0 / 500.0, 80.0 / 2100.0],
    )
    turbulent = moody_friction_factor(1.0e5, 1e-4)
    assert moody_friction_factor(1.0e5, 1e-4, friction_geometry=24.0) == turbulent
    array = np.asarray(moody_friction_factor(np.array([1.0e5]), 1e-4, friction_geometry=24.0))
    assert array[0] == turbulent
    for bad in (0.0, -16.0, math.inf, math.nan):
        with pytest.raises(InvalidInputError, match="friction_geometry"):
            moody_friction_factor(1000.0, 0.0, friction_geometry=bad)


def test_pipe_section_around_a_string() -> None:
    tubing, rods = 2.441 * IN, 0.875 * IN
    pipe = PipeSection(length=100.0, inclination=math.pi / 2, diameter=tubing)
    centred = PipeSection(
        length=100.0, inclination=math.pi / 2, diameter=tubing, inner_string_diameter=rods
    )
    on_the_wall = PipeSection(
        length=100.0, inclination=math.pi / 2, diameter=tubing, inner_string_diameter=rods,
        inner_string_eccentricity=1.0,
    )  # fmt: skip
    assert pipe.friction_geometry == 16.0
    assert centred.friction_geometry == annulus_friction_geometry(rods / tubing)
    assert centred.friction_geometry == pytest.approx(23.60, abs=0.005)
    # The Moody factor times the Reynolds number that the issue gives: 94 against 64.
    assert 4.0 * centred.friction_geometry == pytest.approx(94.4, abs=0.05)
    assert on_the_wall.friction_geometry == pytest.approx(10.89, abs=0.005)
    with pytest.raises(InvalidInputError, match="inner_string_eccentricity"):
        PipeSection(
            length=1.0, inclination=0.0, diameter=tubing, inner_string_diameter=rods,
            inner_string_eccentricity=1.5,
        )  # fmt: skip
    with pytest.raises(InvalidInputError, match="needs an inner_string_diameter"):
        PipeSection(length=1.0, inclination=0.0, diameter=tubing, inner_string_eccentricity=0.5)


def _liquid(velocity: float, viscosity: float, friction_geometry: float = 16.0) -> FlowState:
    return FlowState(
        vsl=velocity, vsg=0.0, rho_l=950.0, rho_g=10.0, mu_l=viscosity, mu_g=1.2e-5,
        sigma=0.03, diameter=0.04, roughness=4.6e-5, inclination=0.0,
        friction_geometry=friction_geometry,
    )  # fmt: skip


def test_single_phase_gradient_in_an_annulus() -> None:
    """Laminar: friction in proportion to F. Turbulent: the hydraulic diameter alone."""
    slow = single_phase_gradient(_liquid(0.3, 0.5))  # Re = 23
    slow_annulus = single_phase_gradient(_liquid(0.3, 0.5, 23.6))
    assert slow_annulus.friction == pytest.approx(slow.friction * 23.6 / 16.0, rel=1e-12)
    # Hagen-Poiseuille in the pipe: dp/dL = 32 μ v / d².
    assert slow.friction == pytest.approx(32.0 * 0.5 * 0.3 / 0.04**2, rel=1e-9)
    fast = single_phase_gradient(_liquid(3.0, 1e-3))  # Re = 114,000
    assert single_phase_gradient(_liquid(3.0, 1e-3, 23.6)).friction == fast.friction
    with pytest.raises(InvalidInputError, match="friction_geometry"):
        _liquid(0.3, 0.5, 0.0)
