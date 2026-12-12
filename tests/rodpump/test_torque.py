"""Gearbox torque against Gibbs (1975), Takacs (2015), API Spec 11E, and exact identities."""

from __future__ import annotations

import dataclasses
import math
import pickle
import warnings
from typing import Any

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rodlift.exceptions import RodliftWarning
from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    AirCounterbalance,
    CrankCounterbalance,
    Pump,
    PumpingUnit,
    RodPumpResult,
    RodSection,
    RodString,
    Tubing,
    UnitGeometry,
    gearbox_torque,
    max_moment_from_cbe,
    optimum_counterbalance,
    permissible_load,
    simulate,
    torque_analysis,
)

IN, LBF, INLB = 0.0254, 4.4482216152605, 0.112984829
LBMFT2, PSI, DEG = 0.0421401101, 6894.757, math.pi / 180.0


def _trapezoid(y: Any, x: Any) -> float:
    """Trapezoidal integral of y dx (NumPy renamed its own between 1.26 and 2.0)."""
    y, x = np.asarray(y, dtype=float), np.asarray(x, dtype=float)
    return float(np.sum(0.5 * (y[1:] + y[:-1]) * np.diff(x)))


def unit(
    dims: tuple[float, ...], spm: float = 10.0, geometry: UnitGeometry = "class_i"
) -> PumpingUnit:
    """Unit from (A, C, P, R, K, I) in inches."""
    a, c, p, r, k, i = (x * IN for x in dims)
    return PumpingUnit(geometry=geometry, a=a, c=c, p=p, r=r, k=k, i=i, strokes_per_minute=spm)


def at_api(u: PumpingUnit, degrees: float) -> float:
    """Motion angle of an API crank angle."""
    return (degrees * DEG - u.bottom_crank_angle) % (2 * math.pi)


# Gibbs (1975), Table 1: C-456-304-120 unit (L5 = A, L3 = C, L4 = P, L1 = R, L2 = K, L6 = I).
GIBBS_UNIT = (155.0, 111.0, 133.5, 42.0, 177.0, 111.0)
# Table 1 torque factor (in) and Table 2 rod, counterbalance and net torque (1000 in-lb),
# at API crank angles 0, 15, ..., 345 deg; SU = -120 lb, M = 675,000 in-lb, no phase.
GIBBS = [
    (0, -2.99, -41.9, 0.0, -41.9), (15, 18.45, 305.5, 174.7, 130.8),
    (30, 38.57, 602.6, 337.5, 265.1), (45, 53.55, 960.7, 477.3, 483.4),
    (60, 61.08, 925.0, 584.6, 340.5), (75, 61.53, 874.0, 652.0, 222.0),
    (90, 57.09, 739.2, 675.0, 64.2), (105, 50.11, 711.2, 652.0, 59.2),
    (120, 42.16, 576.4, 584.6, -8.2), (135, 33.87, 390.4, 477.3, -86.9),
    (150, 25.25, 279.8, 337.5, -57.7), (165, 15.9, 181.9, 174.7, 7.2),
    (180, 5.21, 57.6, 0.0, 57.6), (195, -7.26, -79.2, -174.7, 95.5),
    (210, -21.26, -204.4, -337.5, 133.1), (225, -35.45, -328.3, -477.3, 149.0),
    (240, -47.75, -437.1, -584.6, 147.5), (255, -56.5, -463.5, -652.0, 188.5),
    (270, -61.07, -432.6, -675.0, 242.4), (285, -61.46, -536.5, -652.0, 115.5),
    (300, -57.83, -633.2, -584.6, -48.6), (315, -50.21, -475.9, -477.3, 1.4),
    (330, -38.46, -376.1, -337.5, -38.6), (345, -22.54, -235.8, -174.7, -61.1),
]  # fmt: skip


@pytest.mark.parametrize(("angle", "tf", "rod", "cb", "net"), GIBBS)
def test_gibbs_1975_tables_1_and_2(
    angle: float, tf: float, rod: float, cb: float, net: float
) -> None:
    """Torque factor of the C-456 unit, and the completed API torque analysis."""
    u = unit(GIBBS_UNIT)
    theta = at_api(u, angle)
    assert u.torque_factor(theta) / IN == pytest.approx(tf, abs=0.01)
    load = rod * 1000.0 / tf - 120.0  # the polished-rod load behind each table row, lb
    t = gearbox_torque(
        u,
        CrankCounterbalance(max_moment=675_000.0 * INLB),
        theta,
        load * LBF,
        structural_unbalance=-120.0 * LBF,
    )
    tol = 0.15 + abs(load) * 0.01 / 1000.0  # table rounding + torque-factor digits
    assert t.rod / INLB / 1000.0 == pytest.approx(rod, abs=tol)
    assert t.counterbalance / INLB / 1000.0 == pytest.approx(-cb, abs=0.1)
    assert t.net / INLB / 1000.0 == pytest.approx(net, abs=tol)


def test_takacs_figure_4_29_articulating_inertia() -> None:
    """Example 4.18 rework: I_b = 125,789 lbm ft² at 14.86 SPM (Fig. 4.29 read-offs)."""
    u = unit((111.0, 96.05, 114.0, 37.0, 151.34, 96.0), spm=14.86)
    for angle, kinlb in ((35, 14.0), (105, -6.0), (240, 10.0), (330, -9.0)):
        t = gearbox_torque(
            u,
            CrankCounterbalance(max_moment=0.0),
            at_api(u, angle),
            0.0,
            beam_inertia=125_789.0 * LBMFT2,
        )
        assert t.articulating / INLB / 1000.0 == pytest.approx(kinlb, abs=2.0)


def test_api_11e_appendix_d_air_counterbalance() -> None:
    """M = 52.5 in², S = 73 psig, 328 psig at the bottom, 262 psig at the top."""
    cb = AirCounterbalance(
        area_factor=52.5 * IN**2,
        unbalance_pressure=73.0 * PSI,
        bottom_pressure=328.0 * PSI,
        top_pressure=262.0 * PSI,
    )
    assert cb.effect(0.0) / LBF == pytest.approx(13_388, abs=1.0)
    assert cb.effect(1.0) / LBF == pytest.approx(9_923, abs=1.0)


PHASED = [("class_i", 0.0), ("class_i", -14.0 * DEG), ("class_iii", 24.5 * DEG)]
DIMS = {
    "class_i": (111.0, 96.05, 114.0, 37.0, 151.34, 96.0),
    "class_iii": (222.0, 186.0, 135.75, 31.5, 169.37, 124.0),
}


@pytest.mark.parametrize(("geometry", "phase"), PHASED)
def test_measured_counterbalance_effect_balances(geometry: UnitGeometry, phase: float) -> None:
    """The CBE load at its measuring angle gives zero net torque (Takacs Eq. 4.99)."""
    u = unit(DIMS[geometry], geometry=geometry)
    cbe, su = 8_000.0 * LBF, -500.0 * LBF
    m = max_moment_from_cbe(u, cbe, phase=phase, structural_unbalance=su)
    assert m > 0.0
    t = gearbox_torque(
        u,
        CrankCounterbalance(max_moment=m, phase=phase),
        at_api(u, 90.0),
        cbe,
        structural_unbalance=su,
    )
    assert t.net == pytest.approx(0.0, abs=1e-6 * m)


def test_permissible_load_meets_the_rating() -> None:
    u = unit(DIMS["class_i"])
    cb = CrankCounterbalance(max_moment=250_000.0 * INLB)
    rating = 160_000.0 * INLB
    for angle in (30.0, 60.0, 120.0, 230.0, 300.0):
        theta = at_api(u, angle)
        low, high = permissible_load(u, cb, theta, rating, structural_unbalance=450.0 * LBF)
        torques = sorted(
            gearbox_torque(u, cb, theta, f, structural_unbalance=450.0 * LBF).net
            for f in (low, high)
        )
        assert torques == pytest.approx([-rating, rating], rel=1e-9)


@pytest.fixture(scope="module")
def card() -> tuple[PumpingUnit, RodPumpResult]:
    """Takacs Example 4.12 well with the C-228D-213-86 unit at 8 SPM."""
    ft = 0.3048
    u = unit(DIMS["class_i"], spm=8.0)
    rods = RodString(
        (
            RodSection(length=2268 * ft, diameter=0.875 * IN),
            RodSection(length=2226 * ft, diameter=0.75 * IN),
            RodSection(length=1506 * ft, diameter=0.625 * IN),
        ),
        polished_rod_diameter=1.25 * IN,
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        r = simulate(
            rods,
            Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True),
            Pump(plunger_diameter=1.75 * IN, dead_space=0.5),
            u,
            BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.99, water_sg=1.0),
            intake_pressure=101_325.0,
            wellhead_pressure=101_325.0,
            pump_temperature=300.0,
            surface_temperature=300.0,
            damping_viscosity=0.0,
            damping_factor=0.2,
            points_per_cycle=720,
        )
    return u, r


@pytest.mark.slow
def test_cycle_energy_balance(card: tuple[PumpingUnit, RodPumpResult]) -> None:
    """Mean net torque = polished-rod work per radian; counterweights average to zero."""
    u, r = card
    a = torque_analysis(r, u, CrankCounterbalance(max_moment=300_000.0 * INLB))
    work = abs(float(_trapezoid(r.surface_load, r.surface_position)))
    assert float(np.mean(a.net)) == pytest.approx(work / (2 * math.pi), rel=0.02)
    assert abs(float(np.mean(a.counterbalance))) < 1e-6 * float(np.max(np.abs(a.counterbalance)))


@pytest.mark.slow
def test_optimum_counterbalance_criteria(card: tuple[PumpingUnit, RodPumpResult]) -> None:
    u, r = card
    m = optimum_counterbalance(r, u)
    a = torque_analysis(r, u, CrankCounterbalance(max_moment=m))
    up = a.theta <= u.upstroke_angle
    assert np.max(a.net[up]) == pytest.approx(np.max(a.net[~up]), rel=1e-3)
    m_clf = optimum_counterbalance(r, u, criterion="minimum_load_factor")
    clf = [
        torque_analysis(r, u, CrankCounterbalance(max_moment=x * m_clf)).cyclic_load_factor
        for x in (0.9, 1.0, 1.1)
    ]
    assert clf[1] < clf[0]
    assert clf[1] < clf[2]


def test_a_card_without_crank_angles_starts_at_the_bottom_of_the_stroke(
    card: tuple[PumpingUnit, RodPumpResult],
) -> None:
    """A card built by hand is read at ``0, 2π/n, …, 2π(n − 1)/n`` (#309).

    The last point of the simulated card is at 2π, the bottom of the stroke. The same
    points with that one first, and without their angles, give the torque of each point.
    """
    u, r = card
    assert r.crank_angle is not None
    n = len(r.surface_load)
    assert float(r.crank_angle[-1]) == pytest.approx(2.0 * math.pi)
    cards = ("surface_position", "surface_load", "pump_position", "pump_load")
    by_hand = dataclasses.replace(
        r, crank_angle=None, time=None, **{name: np.roll(getattr(r, name), 1) for name in cards}
    )
    counterweights = CrankCounterbalance(max_moment=300_000.0 * INLB)
    simulated = torque_analysis(r, u, counterweights)
    read = torque_analysis(by_hand, u, counterweights)
    np.testing.assert_array_equal(read.theta, 2.0 * math.pi * np.arange(n) / n)
    scale = float(np.max(np.abs(simulated.rod)))
    np.testing.assert_allclose(read.net, np.roll(simulated.net, 1), rtol=0.0, atol=1e-9 * scale)
    assert read.peak == pytest.approx(simulated.peak, rel=1e-12)


@pytest.fixture(scope="module")
def light_card() -> tuple[PumpingUnit, RodPumpResult]:
    """300 m of 5/8 in rods and a 1.25 in plunger on the unit of the guides (issue #280)."""
    u = unit(DIMS["class_i"], spm=8.0)
    rods = RodString(
        (RodSection(length=300.0, diameter=0.625 * IN),), polished_rod_diameter=1.125 * IN
    )
    r = simulate(
        rods, Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN),
        Pump(plunger_diameter=1.25 * IN, dead_space=0.5), u,
        BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.4), intake_pressure=5.0e5,
        wellhead_pressure=3.0e5, pump_temperature=340.0, surface_temperature=300.0,
        damping_viscosity=0.0, damping_factor=0.1, discharge_pressure=3.0e6,
    )  # fmt: skip
    return u, r


@pytest.mark.parametrize(("unbalance", "expected"), [(1000.0, 877.7), (1500.0, 0.0), (2000.0, 0.0)])
def test_minimum_load_factor_never_gives_a_negative_moment(
    unbalance: float, expected: float, light_card: tuple[PumpingUnit, RodPumpResult]
) -> None:
    """A structural unbalance of 1,500 or 2,000 lbf offsets more than this light well needs.

    The moment that minimises the RMS net torque would be -1,598.9 and -4,075.4 N·m,
    which ``CrankCounterbalance`` refuses; the best moment that a crank can carry is 0,
    as ``"equal_peaks"`` gives. At 1,000 lbf the moment is the vertex itself.
    """
    u, r = light_card
    su = unbalance * LBF
    moment = optimum_counterbalance(r, u, criterion="minimum_load_factor", structural_unbalance=su)
    assert moment == pytest.approx(expected, abs=0.05)
    if expected == 0.0:
        assert moment == 0.0
        assert optimum_counterbalance(r, u, structural_unbalance=su) == 0.0
    factor = torque_analysis(
        r, u, CrankCounterbalance(max_moment=moment), structural_unbalance=su
    ).cyclic_load_factor
    for other in (0.0, 0.5 * moment, 2.0 * moment, moment + 100.0):
        weights = CrankCounterbalance(max_moment=other)
        assert factor <= torque_analysis(
            r, u, weights, structural_unbalance=su
        ).cyclic_load_factor * (1.0 + 1e-12)


def test_torque_components_hold_read_only_arrays() -> None:
    """As every result that holds arrays, with the short text of results (issue #288)."""
    u = unit(DIMS["class_i"], spm=8.0)
    theta, loads = np.linspace(0.0, 2.0 * math.pi, 7, endpoint=False), np.full(7, 3.0e4)
    torque = gearbox_torque(u, CrankCounterbalance(max_moment=1.0e4), theta, loads)
    names = ("rod", "counterbalance", "articulating", "net")
    unpickled = pickle.loads(pickle.dumps(torque))
    for name in names:
        values, again = getattr(torque, name), getattr(unpickled, name)
        assert values.shape == (7,)
        assert np.array_equal(again, values)
        assert not again.flags.writeable
        with pytest.raises(ValueError, match="read-only"):
            values[0] = 0.0
    assert theta.flags.writeable  # the caller's arrays stay as they were
    assert loads.flags.writeable
    assert repr(torque).startswith("TorqueComponents(rod=<7 values from ")
    assert "array(" not in repr(torque)
    one = gearbox_torque(u, CrankCounterbalance(max_moment=1.0e4), 1.0, 3.0e4)
    shown = ", ".join(f"{name}={getattr(one, name)!r}" for name in names)
    assert repr(one) == f"TorqueComponents({shown})"


def test_counterbalance_must_match_the_unit() -> None:
    crank = CrankCounterbalance(max_moment=1.0e4)
    air = AirCounterbalance(
        area_factor=0.03, unbalance_pressure=5e5, bottom_pressure=2e6, top_pressure=1.8e6
    )
    with pytest.raises(ValueError, match="air-balanced"):
        gearbox_torque(unit(DIMS["class_i"]), air, 1.0, 1e4)
    reverse = PumpingUnit(
        geometry="class_i",
        **dict(zip("acprki", (x * IN for x in DIMS["class_i"]), strict=True)),
        strokes_per_minute=8.0,
        reverse_rotation=True,
    )
    with pytest.raises(ValueError, match="phase"):
        gearbox_torque(reverse, CrankCounterbalance(max_moment=1e4, phase=0.2), 1.0, 1e4)
    # Same crank position and load: reversing the rotation reverses the reducer torque.
    forward = unit(DIMS["class_i"], spm=8.0)
    api = 60.0 * DEG
    t_fwd = gearbox_torque(forward, crank, at_api(forward, 60.0), 1e4)
    t_rev = gearbox_torque(reverse, crank, (reverse.bottom_crank_angle - api) % (2 * math.pi), 1e4)
    assert t_rev.net == pytest.approx(-t_fwd.net, rel=1e-9)


def test_air_balanced_net_torque() -> None:
    """API Spec 11E App. D: Tn = TF (W − Wc), with Wc linear in the rod position."""
    cb = AirCounterbalance(
        area_factor=52.5 * IN**2,
        unbalance_pressure=73.0 * PSI,
        bottom_pressure=328.0 * PSI,
        top_pressure=262.0 * PSI,
    )
    # At PR = 0.332 the example's Wc is 12,238 lb (derived from its printed end values).
    assert cb.effect(0.332) / LBF == pytest.approx(12_238, abs=1.0)
    u = unit((150.0, 80.0, 110.0, 36.0, 120.0, 80.0), geometry="air_balanced")
    theta, load = 1.2, 16_385.0 * LBF
    t = gearbox_torque(u, cb, theta, load, structural_unbalance=1e5)  # SU ignored
    fraction = u.position(theta) / u.stroke_length
    assert t.net == pytest.approx(u.torque_factor(theta) * (load - cb.effect(fraction)))
    assert t.rod == pytest.approx(u.torque_factor(theta) * load)
    low, high = permissible_load(u, cb, theta, 1e5)
    assert gearbox_torque(u, cb, theta, high).net == pytest.approx(1e5)
    assert gearbox_torque(u, cb, theta, low).net == pytest.approx(-1e5)
    with pytest.raises(ValueError, match="air-balanced"):
        gearbox_torque(u, CrankCounterbalance(max_moment=1e4), theta, load)


@pytest.mark.slow
def test_invalid_and_limiting_inputs(card: tuple[PumpingUnit, RodPumpResult]) -> None:
    u, r = card
    with pytest.raises(ValueError, match="non-negative"):
        CrankCounterbalance(max_moment=-1.0)
    with pytest.raises(ValueError, match="no torque"):
        max_moment_from_cbe(u, 1e4, api_crank_angle=0.0)
    # At the bottom of the stroke the torque factor vanishes: any load is permissible.
    assert permissible_load(u, CrankCounterbalance(max_moment=1e4), 0.0, 1e4) == (
        -math.inf,
        math.inf,
    )
    other = unit((*DIMS["class_i"][:3], 30.0, *DIMS["class_i"][4:]), spm=8.0)
    with pytest.raises(ValueError, match="another pumping unit"):
        torque_analysis(r, other, CrankCounterbalance(max_moment=1e4))
    # A beam far heavier at the tail than the rod load is already overbalanced.
    assert optimum_counterbalance(r, u, structural_unbalance=1e7) == 0.0


AIR_CB = AirCounterbalance(
    area_factor=52.5 * IN**2,
    unbalance_pressure=73.0 * PSI,
    bottom_pressure=328.0 * PSI,
    top_pressure=262.0 * PSI,
)
AIR_UNIT = unit((150.0, 80.0, 110.0, 36.0, 120.0, 80.0), geometry="air_balanced")
TORQUE_CASES: list[tuple[PumpingUnit, AirCounterbalance | CrankCounterbalance, float]] = [
    (unit(GIBBS_UNIT), CrankCounterbalance(max_moment=675_000 * INLB), 0.0),
    (
        unit(DIMS["class_iii"], geometry="class_iii"),
        CrankCounterbalance(max_moment=900_000 * INLB, phase=24.5 * DEG),
        5_000.0,
    ),
    (AIR_UNIT, AIR_CB, 0.0),
]


def test_air_counterbalance_effect_array_matches_scalar() -> None:
    fractions = np.linspace(0.0, 1.0, 11).reshape(1, 11)
    out = AIR_CB.effect(fractions)
    assert isinstance(out, np.ndarray)
    assert out.shape == fractions.shape
    np.testing.assert_array_equal(out[0], [AIR_CB.effect(float(x)) for x in fractions[0]])
    assert type(AIR_CB.effect(np.float64(0.5))) is float


@pytest.mark.parametrize("case", range(len(TORQUE_CASES)))
@pytest.mark.parametrize("inertia", [0.0, 5_000.0])
def test_gearbox_torque_array_matches_scalar(case: int, inertia: float) -> None:
    u, cb, su = TORQUE_CASES[case]
    thetas = np.linspace(0.0, 2 * math.pi, 37)
    loads = np.linspace(40e3, 90e3, 37)
    out = gearbox_torque(u, cb, thetas, loads, structural_unbalance=su, beam_inertia=inertia)
    for i, (t, f) in enumerate(zip(thetas, loads, strict=True)):
        one = gearbox_torque(
            u, cb, float(t), float(f), structural_unbalance=su, beam_inertia=inertia
        )
        for field in ("rod", "counterbalance", "articulating", "net"):
            got, want = getattr(out, field), getattr(one, field)
            assert isinstance(got, np.ndarray)
            assert got.shape == thetas.shape
            assert type(want) is float
            assert got[i] == pytest.approx(want, rel=1e-12, abs=1e-6)


@settings(max_examples=60, deadline=None)
@given(
    st.integers(0, len(TORQUE_CASES) - 1),
    st.lists(st.floats(-10.0, 10.0), min_size=1, max_size=20).map(np.array),
    st.floats(0.0, 200e3),
)
def test_gearbox_torque_properties(case: int, theta: np.ndarray, load: float) -> None:
    """Periodic in θ, net = sum of the parts, and the rod torque is TF (F − SU)."""
    u, cb, su = TORQUE_CASES[case]
    t = gearbox_torque(u, cb, theta, load, structural_unbalance=su)
    turned = gearbox_torque(u, cb, theta + 2 * math.pi, load, structural_unbalance=su)
    scale = float(np.max(np.abs(t.rod) + np.abs(t.counterbalance)))
    np.testing.assert_allclose(turned.net, t.net, atol=1e-9 * scale + 1e-6)
    np.testing.assert_allclose(t.net, t.rod + t.counterbalance + t.articulating, rtol=1e-15)
    np.testing.assert_array_equal(t.articulating, np.zeros_like(theta))
    eff_su = 0.0 if isinstance(cb, AirCounterbalance) else su
    np.testing.assert_allclose(t.rod, u.torque_factor(theta) * (load - eff_su), rtol=1e-15)
