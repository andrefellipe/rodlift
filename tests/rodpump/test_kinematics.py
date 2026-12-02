"""Pumping-unit kinematics against Takacs (2015) worked examples and exact identities."""

from __future__ import annotations

import math
import warnings

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rodlift.exceptions import RodliftWarning
from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    Pump,
    PumpingUnit,
    RodSection,
    RodString,
    Tubing,
    UnitGeometry,
    simulate,
)

IN = 0.0254
DEG = math.pi / 180.0

# C-228D-213-86 (conventional) and M-228D-213-86 (Class III), Takacs (2015) Example 3.16.
CONVENTIONAL = {"a": 111.0, "c": 96.05, "p": 114.0, "r": 37.0, "k": 151.34, "i": 96.0}
CLASS_III = {"a": 222.0, "c": 186.0, "p": 135.75, "r": 31.5, "k": 169.37, "i": 124.0}


def unit(
    dims: dict[str, float],
    geometry: UnitGeometry = "class_i",
    *,
    spm: float = 10.0,
    reverse_rotation: bool = False,
) -> PumpingUnit:
    """A unit from dimensions in inches."""
    m = {key: value * IN for key, value in dims.items()}
    return PumpingUnit(
        geometry=geometry,
        a=m["a"],
        c=m["c"],
        p=m["p"],
        r=m["r"],
        k=m["k"],
        i=m["i"],
        strokes_per_minute=spm,
        reverse_rotation=reverse_rotation,
    )


# Takacs (2015) Example 3.17, Exhibit 3.7: C-228D-213-86 at 10 SPM.
# (API crank angle deg, position fraction, torque factor in, velocity in/s, acceleration in/s²)
EXHIBIT_3_7 = [
    (0, 0.001, -2.4, -2.5, 64.5),
    (15, 0.017, 13.4, 14.1, 66.5),
    (30, 0.079, 28.4, 29.7, 56.4),
    (45, 0.181, 39.5, 41.3, 35.3),
    (60, 0.308, 45.0, 47.1, 10.8),
    (75, 0.442, 45.1, 47.2, -8.4),
    (90, 0.571, 41.6, 43.6, -19.4),
    (105, 0.687, 36.3, 38.1, -23.9),
    (120, 0.786, 30.4, 31.9, -25.2),
    (135, 0.867, 24.4, 25.5, -25.6),
    (150, 0.931, 18.2, 19.0, -26.8),
    (165, 0.975, 11.4, 12.0, -29.8),
    (180, 0.997, 3.8, 4.0, -34.6),
    (195, 0.996, -5.2, -5.4, -40.3),
    (210, 0.966, -15.3, -16.0, -43.8),
    (225, 0.905, -25.6, -26.8, -41.6),
    (240, 0.815, -34.6, -36.3, -33.0),
    (255, 0.702, -41.1, -43.0, -20.7),
    (270, 0.575, -44.5, -46.6, -7.8),
    (285, 0.442, -44.8, -46.9, 4.7),
    (300, 0.312, -42.3, -44.3, 16.8),
    (315, 0.194, -36.8, -38.5, 29.1),
    (330, 0.097, -28.3, -29.6, 42.1),
    (345, 0.029, -16.7, -17.5, 54.7),
    (360, 0.001, -2.4, -2.5, 64.5),
]


@pytest.mark.parametrize(("angle", "pr", "tf", "vel", "acc"), EXHIBIT_3_7)
def test_takacs_example_3_17(angle: float, pr: float, tf: float, vel: float, acc: float) -> None:
    """All columns within half a unit of the last printed digit."""
    u = unit(CONVENTIONAL)
    theta = (angle * DEG - u.bottom_crank_angle) % (2 * math.pi)
    assert u.position(theta) / u.stroke_length == pytest.approx(pr, abs=0.0006)
    assert u.torque_factor(theta) / IN == pytest.approx(tf, abs=0.06)
    assert u.velocity(theta) / IN == pytest.approx(vel, abs=0.06)
    assert u.acceleration(theta) / IN == pytest.approx(acc, abs=0.06)


def test_takacs_example_3_16_conventional() -> None:
    u = unit(CONVENTIONAL)
    assert u.stroke_length / IN == pytest.approx(88.35, abs=0.01)
    assert u.bottom_crank_angle / DEG == pytest.approx(2.32, abs=0.01)  # book: 2.4 (rounded φ)
    assert u.top_crank_angle / DEG == pytest.approx(186.65, abs=0.01)
    assert u.upstroke_angle / DEG == pytest.approx(184.32, abs=0.01)


def test_takacs_example_3_16_class_iii() -> None:
    u = unit(CLASS_III, "class_iii")
    assert u.stroke_length / IN == pytest.approx(86.05, abs=0.01)
    assert u.bottom_crank_angle / DEG == pytest.approx(325.14, abs=0.02)  # book: −34.8
    assert u.top_crank_angle / DEG == pytest.approx(159.98, abs=0.02)
    assert u.upstroke_angle / DEG == pytest.approx(194.85, abs=0.02)  # longer upstroke


AIR_BALANCED = {"a": 150.0, "c": 80.0, "p": 110.0, "r": 36.0, "k": 120.0, "i": 80.0}
CASES: list[tuple[dict[str, float], UnitGeometry, bool]] = [
    (CONVENTIONAL, "class_i", False),
    (CONVENTIONAL, "class_i", True),
    (CLASS_III, "class_iii", False),
    (AIR_BALANCED, "air_balanced", False),
    (AIR_BALANCED, "air_balanced", True),
]


@pytest.mark.parametrize(("dims", "geometry", "reverse"), CASES)
def test_kinematic_identities(
    dims: dict[str, float], geometry: UnitGeometry, reverse: bool
) -> None:
    """Position starts at 0 and spans the stroke; TF = ds/dθ; a = ω² d²s/dθ² (Svinos)."""
    u = unit(dims, geometry, reverse_rotation=reverse)
    thetas = np.linspace(0.0, 2 * math.pi, 721)
    s = np.array([u.position(t) for t in thetas])
    assert s[0] == pytest.approx(0.0, abs=1e-9)
    assert s.min() >= -1e-9
    assert s.max() == pytest.approx(u.stroke_length, rel=1e-5)
    h = 1e-5
    for t in thetas[1:-1:7]:
        ds = (u.position(t + h) - u.position(t - h)) / (2 * h)
        d2s = (u.position(t + h) - 2 * u.position(t) + u.position(t - h)) / h**2
        assert u.torque_factor(t) == pytest.approx(ds, abs=1e-7)
        assert u.acceleration(t) == pytest.approx(d2s * u.angular_speed**2, abs=1e-3)


def test_reverse_rotation_mirrors_the_motion() -> None:
    fwd = unit(CONVENTIONAL)
    rev = unit(CONVENTIONAL, reverse_rotation=True)
    assert rev.stroke_length == pytest.approx(fwd.stroke_length)
    assert rev.upstroke_angle == pytest.approx(2 * math.pi - fwd.upstroke_angle)


@pytest.mark.parametrize(
    ("geometry", "changes", "reverse"),
    [
        ("class_iii", {}, True),
        ("nope", {}, False),
        ("class_i", {"r": 200.0}, False),
        ("class_i", {"i": 160.0}, False),
        ("class_i", {"c": math.nan}, False),
    ],
)
def test_invalid_units_rejected(geometry: str, changes: dict[str, float], reverse: bool) -> None:
    dims = CLASS_III if geometry == "class_iii" else {**CONVENTIONAL, **changes}
    with pytest.raises(ValueError, match=r"geometry|linkage|offset|finite|direction"):
        unit(dims, geometry, reverse_rotation=reverse)  # type: ignore[arg-type]


@pytest.mark.slow
def test_takacs_example_4_12_with_the_unit_kinematics() -> None:
    """Example 4.12 with the C-228D-213-86's exact motion (book: PPRL 18,263 lb)."""
    ft, lbf = 0.3048, 4.4482216152605
    rods = RodString(
        (
            RodSection(length=2268 * ft, diameter=0.875 * IN),
            RodSection(length=2226 * ft, diameter=0.75 * IN),
            RodSection(length=1506 * ft, diameter=0.625 * IN),
        ),
        polished_rod_diameter=1.25 * IN,
    )
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.99, water_sg=1.0)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        r = simulate(
            rods,
            Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True),
            Pump(plunger_diameter=1.75 * IN, dead_space=0.5),
            unit(CONVENTIONAL, spm=8.0),
            fluid,
            intake_pressure=101_325.0,
            wellhead_pressure=101_325.0,
            pump_temperature=300.0,
            surface_temperature=300.0,
            damping_viscosity=0.0,
            damping_factor=0.2,
        )
    assert r.status == "ok"
    # 18,330 lb on the default grid (about 18,350 lb on a grid 16 times finer).
    assert r.peak_polished_rod_load / lbf == pytest.approx(18_263, rel=0.01)
    assert 58.0 < np.ptp(r.pump_position) / IN < 62.0


@pytest.mark.parametrize(("dims", "geometry", "reverse"), CASES)
def test_array_matches_scalar(
    dims: dict[str, float], geometry: UnitGeometry, reverse: bool
) -> None:
    """Arrays give the scalar results element by element, dead points included."""
    u = unit(dims, geometry, reverse_rotation=reverse)
    thetas = np.concatenate(
        [np.linspace(-1.0, 2 * math.pi + 1.0, 97), [0.0, u.upstroke_angle, 2 * math.pi]]
    ).reshape(4, 25)
    scale = u.stroke_length
    for method, atol in (
        (u.api_crank_angle, 1e-12),
        (u.position, 1e-12 * scale),
        (u.torque_factor, 1e-12 * scale),
        (u.velocity, 1e-12 * scale),
        (u.acceleration, 1e-9 * scale),
    ):
        out = method(thetas)
        assert isinstance(out, np.ndarray)
        assert out.shape == thetas.shape
        expected = np.array([[method(float(t)) for t in row] for row in thetas])
        np.testing.assert_allclose(out, expected, rtol=1e-12, atol=atol)
        assert type(method(np.float64(1.0))) is float
    assert isinstance(u.position([0.0, 1.0]), np.ndarray)


unit_cases = st.tuples(st.sampled_from(CASES), st.floats(0.5, 2.0), st.floats(2.0, 15.0))


def _scaled(case: tuple[tuple[dict[str, float], UnitGeometry, bool], float, float]) -> PumpingUnit:
    (dims, geometry, reverse), scale, spm = case
    return unit(
        {key: value * scale for key, value in dims.items()},
        geometry,
        spm=spm,
        reverse_rotation=reverse,
    )


angles = st.lists(st.floats(-10.0, 10.0), min_size=1, max_size=20).map(np.array)


@settings(max_examples=60, deadline=None)
@given(unit_cases, angles, st.integers(-3, 3))
def test_position_is_periodic(
    case: tuple[tuple[dict[str, float], UnitGeometry, bool], float, float],
    theta: np.ndarray,
    turns: int,
) -> None:
    u = _scaled(case)
    np.testing.assert_allclose(
        u.position(theta + 2 * math.pi * turns), u.position(theta), atol=1e-9 * u.stroke_length
    )


@settings(max_examples=60, deadline=None)
@given(unit_cases, angles)
def test_torque_factor_is_the_derivative_of_position(
    case: tuple[tuple[dict[str, float], UnitGeometry, bool], float, float],
    theta: np.ndarray,
) -> None:
    u = _scaled(case)
    h = 1e-5
    ds = (u.position(theta + h) - u.position(theta - h)) / (2 * h)
    np.testing.assert_allclose(u.torque_factor(theta), ds, atol=1e-7 * u.stroke_length)
    np.testing.assert_allclose(u.velocity(theta), u.angular_speed * ds, atol=1e-6)


@settings(max_examples=30, deadline=None)
@given(unit_cases)
def test_position_range_is_the_stroke_length(
    case: tuple[tuple[dict[str, float], UnitGeometry, bool], float, float],
) -> None:
    u = _scaled(case)
    s = u.position(np.linspace(0.0, 2 * math.pi, 20_001))
    assert isinstance(s, np.ndarray)
    assert np.min(s) == pytest.approx(0.0, abs=1e-9 * u.stroke_length)
    assert np.max(s) - np.min(s) == pytest.approx(u.stroke_length, rel=1e-6)
