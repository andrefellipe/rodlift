"""Behavioural tests for the mechanistic flow-pattern map and the Hasan & Kabir model."""

from __future__ import annotations

import math

import pytest

from rodlift.exceptions import CorrelationRangeWarning
from rodlift.flow import FlowRegime, FlowState, get_correlation, pressure_gradient
from rodlift.flow.correlations.hasan_kabir import hasan_kabir
from rodlift.flow.patterns import (
    FlowPattern,
    flow_pattern,
    stratified_liquid_level,
    upward_transitions,
)

P = FlowPattern


def water_air(vsl: float, vsg: float, deg: float, d: float = 0.05) -> FlowState:
    return FlowState(
        vsl=vsl,
        vsg=vsg,
        rho_l=1000.0,
        rho_g=1.2,
        mu_l=1.0e-3,
        mu_g=1.8e-5,
        sigma=0.072,
        diameter=d,
        inclination=math.radians(deg),
    )


def oil_gas(vsl: float, vsg: float, deg: float = 90.0, d: float = 0.0762) -> FlowState:
    return FlowState(
        vsl=vsl,
        vsg=vsg,
        rho_l=820.0,
        rho_g=45.0,
        mu_l=3.0e-3,
        mu_g=1.5e-5,
        sigma=0.022,
        diameter=d,
        roughness=4.6e-5,
        inclination=math.radians(deg),
        pressure=6.0e6,
    )


def test_pattern_codes() -> None:
    assert [p.value for p in P] == [p.name.lower() for p in P]
    assert P("stratified_smooth") is P.STRATIFIED_SMOOTH
    # The numbers of 0.5.0, which the reference files hold, are the places in the class.
    assert list(P).index(P.STRATIFIED_SMOOTH) == 1
    assert list(P).index(P.BUBBLE) == 6


def test_single_phase_limits() -> None:
    assert flow_pattern(water_air(1.0, 0.0005, 90.0)) == P.SINGLE_PHASE
    assert flow_pattern(water_air(0.0, 1.0, 0.0)) == P.SINGLE_PHASE


@pytest.mark.parametrize(
    ("vsl", "vsg", "expected"),
    [
        (0.01, 0.1, P.STRATIFIED_SMOOTH),
        (0.01, 5.0, P.STRATIFIED_WAVY),
        (0.05, 30.0, P.ANNULAR),
        (0.5, 1.0, P.SLUG),
        (5.0, 0.2, P.DISPERSED_BUBBLE),
    ],
)
def test_horizontal_map(vsl: float, vsg: float, expected: FlowPattern) -> None:
    assert flow_pattern(water_air(vsl, vsg, 0.0)) == expected


@pytest.mark.parametrize(
    ("vsl", "vsg", "expected"),
    [
        (0.3, 1.0, P.SLUG),
        (0.05, 30.0, P.ANNULAR),
        (4.0, 0.5, P.DISPERSED_BUBBLE),
    ],
)
def test_vertical_upward_map(vsl: float, vsg: float, expected: FlowPattern) -> None:
    assert flow_pattern(water_air(vsl, vsg, 90.0)) == expected


def test_bubble_flow_needs_large_diameter() -> None:
    # Air-water: d_min = 19.01 [(ρL - ρG) σ / (ρL² g)]^0.5 ≈ 5.15 cm (Taitel et al. 1980).
    assert flow_pattern(water_air(0.3, 0.05, 90.0, d=0.10)) == P.BUBBLE
    assert flow_pattern(water_air(0.3, 0.05, 90.0, d=0.05)) == P.SLUG


def test_no_bubble_flow_in_small_or_inclined_pipes() -> None:
    assert flow_pattern(water_air(0.3, 0.05, 90.0, d=0.03)) == P.SLUG  # below critical D
    assert flow_pattern(water_air(0.3, 0.05, 45.0)) == P.SLUG
    assert math.isnan(upward_transitions(water_air(0.3, 0.05, 45.0)).vsg_bubble)


def test_downward_maps() -> None:
    assert flow_pattern(water_air(0.01, 0.5, -90.0)) == P.ANNULAR
    assert flow_pattern(water_air(5.0, 0.2, -90.0)) == P.DISPERSED_BUBBLE
    assert flow_pattern(water_air(0.01, 0.5, -45.0)) in {P.STRATIFIED_SMOOTH, P.STRATIFIED_WAVY}


def test_vertical_downward_bubble_flow_needs_a_wide_pipe() -> None:
    """Barnea, Shoham & Taitel (1982, vertical), Eqs. 19 and 21."""
    assert flow_pattern(water_air(3.0, 0.3, -90.0, d=0.10)) == P.BUBBLE
    assert flow_pattern(water_air(3.0, 0.3, -90.0, d=0.05)) != P.BUBBLE  # below D_min


def test_vertical_downward_packing_line_includes_rise_velocity() -> None:
    """Eq. 19: u_SL = u_SG (1 − α)/α + (1 − α) u₀ at α = 0.52."""
    u0 = 1.53 * (9.80665 * 1000.0 * 0.072 / 1000.0**2) ** 0.25
    vsg = 8.0
    line = vsg * 0.48 / 0.52 + 0.48 * u0
    assert flow_pattern(water_air(line - 0.05, vsg, -90.0)) == P.SLUG
    assert flow_pattern(water_air(line + 0.05, vsg, -90.0)) == P.DISPERSED_BUBBLE


def test_shallow_downward_slopes_use_froude_wave_criterion() -> None:
    """Barnea, Shoham & Taitel (1982, inclined): Eq. 1 on slopes down to −10°."""
    assert flow_pattern(water_air(0.05, 1.0, 0.0)) == P.STRATIFIED_SMOOTH
    assert flow_pattern(water_air(0.05, 1.0, -5.0)) == P.STRATIFIED_WAVY


def test_every_pattern_reachable_and_rough_wall_runs() -> None:
    seen = set()
    for deg in (-90.0, -45.0, 0.0, 45.0, 90.0):
        for vsl in (0.005, 0.05, 0.5, 5.0):
            for vsg in (0.05, 0.5, 5.0, 40.0):
                for d in (0.05, 0.10):
                    seen.add(flow_pattern(water_air(vsl, vsg, deg, d=d)))
                    flow_pattern(water_air(vsl, vsg, deg, d=d), rough_wall=True)
    assert seen >= set(P) - {P.SINGLE_PHASE}


def test_stratified_level_trends() -> None:
    base = stratified_liquid_level(water_air(0.05, 1.0, 0.0))
    assert 0.0 < base < 1.0
    assert stratified_liquid_level(water_air(0.2, 1.0, 0.0)) > base
    assert stratified_liquid_level(water_air(0.05, 5.0, 0.0)) < base
    assert stratified_liquid_level(water_air(0.05, 1.0, 3.0)) > base  # uphill: more liquid
    with pytest.raises(ValueError, match="both phases"):
        stratified_liquid_level(water_air(0.0, 1.0, 0.0))


def test_upward_transitions() -> None:
    t = upward_transitions(oil_gas(0.5, 1.0))
    assert t.vsg_annular >= t.vsg_annular_min > 0.0
    assert t.vsg_dispersed <= t.vsg_annular_min
    assert t.vsg_dispersed / (t.vsl_dispersed + t.vsg_dispersed) <= 0.52 + 1e-12
    with pytest.raises(ValueError, match="upward"):
        upward_transitions(oil_gas(0.5, 1.0, deg=-30.0))


# --------------------------------------------------------------------------- #
# Hasan & Kabir
# --------------------------------------------------------------------------- #
def test_hasan_kabir_registered() -> None:
    assert get_correlation("hasan_kabir") is hasan_kabir


@pytest.mark.parametrize(
    ("vsl", "vsg", "regime"),
    [
        (0.5, 0.05, FlowRegime.BUBBLE),
        (0.5, 0.5, FlowRegime.SLUG),
        (0.5, 1.0, FlowRegime.CHURN),
        (0.05, 20.0, FlowRegime.ANNULAR),
        (3.0, 1.4, FlowRegime.DISPERSED),
    ],
)
def test_hasan_kabir_regimes(vsl: float, vsg: float, regime: FlowRegime) -> None:
    state = oil_gas(vsl, vsg, d=0.1)
    r = hasan_kabir(state)
    assert r.regime == regime
    assert state.no_slip_holdup - 1e-12 <= r.holdup <= 1.0 or regime == FlowRegime.ANNULAR
    assert r.friction > 0.0
    assert r.elevation > 0.0
    assert r.acceleration >= 0.0


def test_hasan_kabir_slip_increases_holdup_in_slug_flow() -> None:
    state = oil_gas(0.5, 0.5)
    assert hasan_kabir(state).regime == FlowRegime.SLUG
    assert hasan_kabir(state).holdup > state.no_slip_holdup


def test_hasan_kabir_deviated_bubble_slug_boundary() -> None:
    """Deviated well: bubble/slug at v_sg = (0.429 v_sL + 0.357 v_inf) cos θ (Eq. 4)."""
    deg = 60.0  # inclination from horizontal -> deviation 30°
    s = oil_gas(0.5, 0.1, deg=deg)
    v_inf = 1.53 * (9.80665 * s.sigma * (s.rho_l - s.rho_g) / s.rho_l**2) ** 0.25
    v_bs = (0.429 * 0.5 + 0.357 * v_inf) * math.sin(math.radians(deg))
    assert hasan_kabir(oil_gas(0.5, 0.99 * v_bs, deg=deg)).regime == FlowRegime.BUBBLE
    assert hasan_kabir(oil_gas(0.5, 1.01 * v_bs, deg=deg)).regime == FlowRegime.SLUG


@pytest.mark.parametrize("deviation", [0.0, 20.0, 50.0, 80.0])
def test_hasan_kabir_deviated_taylor_bubble_velocity(deviation: float) -> None:
    """Slug void fraction with v_inf_T √(cos θ)(1 + sin θ)^1.2 (Eq. 15), C1 = 1.2."""
    s = oil_gas(0.5, 0.5, deg=90.0 - deviation)
    r = hasan_kabir(s)
    assert r.regime == FlowRegime.SLUG
    th = math.radians(deviation)
    v_t = 0.345 * math.sqrt(9.80665 * s.diameter * (s.rho_l - s.rho_g) / s.rho_l)
    v_t *= math.sqrt(math.cos(th)) * (1.0 + math.sin(th)) ** 1.2
    assert 1.0 - r.holdup == pytest.approx(0.5 / (1.2 * 1.0 + v_t), rel=1e-5)


def test_hasan_kabir_taylor_velocity_peaks_near_50_degrees() -> None:
    """The Taylor-bubble factor √(cos θ)(1 + sin θ)^1.2 is largest near 50° (paper, Fig. 5)."""
    devs = range(0, 90)
    f = [
        math.sqrt(math.cos(math.radians(d))) * (1 + math.sin(math.radians(d))) ** 1.2 for d in devs
    ]
    assert 45 <= max(devs, key=lambda d: f[d]) <= 55
    holdups = {d: hasan_kabir(oil_gas(0.5, 0.5, deg=90.0 - d)).holdup for d in (0, 50, 85)}
    assert holdups[50] > holdups[0] > holdups[85]  # faster bubbles -> less gas held up


def test_hasan_kabir_vertical_unchanged_and_elevation_uses_inclination() -> None:
    vertical = hasan_kabir(oil_gas(0.5, 0.5, deg=90.0))
    s = oil_gas(0.5, 0.5, deg=30.0)
    r = hasan_kabir(s)
    rho = (1.0 - r.holdup) * s.rho_g + r.holdup * s.rho_l
    assert r.elevation == pytest.approx(rho * 9.80665 * 0.5, rel=1e-9)
    assert r.holdup != vertical.holdup


def test_hasan_kabir_downward_flow_warns() -> None:
    """The warning of downward flow is that of every method outside its inclinations (#72)."""
    state = oil_gas(0.5, 0.5, deg=-10.0)
    with pytest.warns(CorrelationRangeWarning, match="upward flow in vertical and deviated"):
        r = pressure_gradient(state, method="hasan_kabir")
    assert r.elevation < 0.0
    assert hasan_kabir(state) == r  # the function itself computes, and says nothing


def test_hasan_kabir_via_pressure_gradient() -> None:
    g = pressure_gradient(oil_gas(0.5, 1.0), method="hasan_kabir")
    assert g.total > 0.0


def test_hasan_kabir_appendix_transitions() -> None:
    """Bubble/slug at v_sg = 0.429 v_sL + 0.357 v_inf; annular at 3.1 [σ g Δρ/ρ_g²]^¼."""
    s = oil_gas(0.5, 0.1)
    v_inf = 1.53 * (9.80665 * s.sigma * (s.rho_l - s.rho_g) / s.rho_l**2) ** 0.25
    v_bs = 0.429 * 0.5 + 0.357 * v_inf
    assert hasan_kabir(oil_gas(0.5, 0.99 * v_bs)).regime == FlowRegime.BUBBLE
    assert hasan_kabir(oil_gas(0.5, 1.01 * v_bs)).regime == FlowRegime.SLUG
    v_an = 3.1 * (s.sigma * 9.80665 * (s.rho_l - s.rho_g) / s.rho_g**2) ** 0.25
    assert hasan_kabir(oil_gas(0.5, 0.99 * v_an)).regime != FlowRegime.ANNULAR
    assert hasan_kabir(oil_gas(0.5, 1.01 * v_an)).regime == FlowRegime.ANNULAR


def test_hasan_kabir_slug_and_churn_constants() -> None:
    """Slug C1 = 1.2, churn C1 = 1.15, Taylor rise 0.345 √(g d Δρ/ρ_L)."""
    for vsg, c1, regime in [(0.5, 1.2, FlowRegime.SLUG), (1.0, 1.15, FlowRegime.CHURN)]:
        s = oil_gas(0.5, vsg)
        r = hasan_kabir(s)
        assert r.regime == regime
        v_t = 0.345 * math.sqrt(9.80665 * s.diameter * (s.rho_l - s.rho_g) / s.rho_l)
        assert 1.0 - r.holdup == pytest.approx(vsg / (c1 * (0.5 + vsg) + v_t), rel=1e-5)
