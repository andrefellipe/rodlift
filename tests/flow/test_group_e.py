"""Behavioural tests for the mechanistic flow-pattern map and the Hasan & Kabir model."""

from __future__ import annotations

import math
import re
import warnings
from typing import Any

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from rodlift import units
from rodlift.exceptions import CorrelationRangeWarning
from rodlift.flow import (
    CorrelationName,
    FlowRegime,
    FlowState,
    get_correlation,
    pressure_gradient,
)
from rodlift.flow._field import to_field
from rodlift.flow.correlations import hasan_kabir as hk
from rodlift.flow.correlations.hasan_kabir import hasan_kabir
from rodlift.flow.patterns import (
    FlowPattern,
    flow_pattern,
    stratified_liquid_level,
    upward_transitions,
)
from rodlift.pvt import BlackOil
from rodlift.traverse import Pipe, TraverseResult, pressure_traverse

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
    with pytest.warns(CorrelationRangeWarning, match="a liquid film of 0.076 of the diameter"):
        assert hasan_kabir(oil_gas(0.5, 1.01 * v_an)).regime == FlowRegime.ANNULAR


def test_hasan_kabir_slug_and_churn_constants() -> None:
    """Slug C1 = 1.2, churn C1 = 1.15, Taylor rise 0.345 √(g d Δρ/ρ_L)."""
    for vsg, c1, regime in [(0.5, 1.2, FlowRegime.SLUG), (1.0, 1.15, FlowRegime.CHURN)]:
        s = oil_gas(0.5, vsg)
        r = hasan_kabir(s)
        assert r.regime == regime
        v_t = 0.345 * math.sqrt(9.80665 * s.diameter * (s.rho_l - s.rho_g) / s.rho_l)
        assert 1.0 - r.holdup == pytest.approx(vsg / (c1 * (0.5 + vsg) + v_t), rel=1e-5)


# --------------------------------------------------------------------------- #
# Hasan & Kabir: the order of the criteria, and annular flow with much liquid (#528)
# --------------------------------------------------------------------------- #
G = 9.80665
LBM_PER_FT_S2 = 0.45359237 / 0.3048
"""Pascals in a lbm/(ft s²), the unit of the curve of Hewitt & Roberts in the paper."""


def criteria(state: FlowState) -> dict[str, float]:
    """The criteria of the paper's Appendix, each as a ratio that is 1 on its boundary.

    From the state in SI units: all but the curve of slug and churn flow are the same in
    any consistent units. ``bubbly`` below 1 is bubbly flow (Eq. 4 of the deviated-well
    paper), ``void`` below 1 with ``turbulence`` above 1 dispersed bubbly flow (a void
    fraction of bubbly flow below 0.52, and Eq. 6), ``annular`` above 1 annular flow
    (Eq. 13) and ``churn`` above 1 churn flow (Eqs. 8 and 9).
    """
    drho = state.rho_l - state.rho_g
    rise = 1.53 * (G * state.sigma * drho / state.rho_l**2) ** 0.25
    mixture = state.vsl + state.vsg
    bubbly = (0.429 * state.vsl + 0.357 * rise) * math.sin(max(state.inclination, 0.0))
    turbulent = (
        4.68
        * state.diameter**0.48
        * math.sqrt(G * drho / state.sigma)
        * (state.sigma / state.rho_l) ** 0.6
        * (state.rho_l / state.mu_l) ** 0.08
    )
    momentum = state.rho_l * state.vsl**2 / LBM_PER_FT_S2
    curve = 17.1 * math.log10(momentum) - 23.2 if momentum > 50.0 else 0.00673 * momentum**1.7
    return {
        "bubbly": state.vsg / bubbly if bubbly > 0.0 else math.inf,
        "void": state.vsg / (1.2 * mixture + rise) / 0.52,
        "turbulence": mixture**1.12 / turbulent,
        "annular": state.vsg / (3.1 * (state.sigma * G * drho / state.rho_g**2) ** 0.25),
        "churn": state.rho_g * state.vsg**2 / LBM_PER_FT_S2 / curve,
    }


def pattern_of_the_paper(state: FlowState) -> FlowRegime:
    """Bubbly and dispersed bubbly flow first, then annular flow, then churn or slug flow."""
    c = criteria(state)
    if c["bubbly"] < 1.0:
        return FlowRegime.BUBBLE
    if c["void"] < 1.0 < c["turbulence"]:
        return FlowRegime.DISPERSED
    if c["annular"] > 1.0:
        return FlowRegime.ANNULAR
    return FlowRegime.CHURN if c["churn"] > 1.0 else FlowRegime.SLUG


def said_by(state: FlowState) -> tuple[FlowRegime, float, list[str]]:
    """The pattern and the holdup of the method, and what it says, each report checked."""
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        result = hasan_kabir(state)
    assert [w.category for w in record] == [CorrelationRangeWarning] * len(record)
    assert [w.filename for w in record] == [__file__] * len(record)
    return result.regime, result.holdup, [str(w.message) for w in record]


def _log_uniform(lowest: float, highest: float) -> st.SearchStrategy[float]:
    return st.floats(math.log(lowest), math.log(highest)).map(math.exp)


# Gases of 0.8 to 450 kg/m³ under liquids of 600 to 1,100 kg/m³ in any pipe: with a dense
# gas the velocity of Eq. 13 is a few tenths of a metre per second, and with a light
# liquid the holdup of annular flow is below the no-slip one under a thin film.
STATES = st.builds(
    FlowState,
    vsl=_log_uniform(1e-3, 10.0),
    vsg=_log_uniform(1e-3, 50.0),
    rho_l=st.floats(600.0, 1100.0),
    rho_g=_log_uniform(0.8, 450.0),
    mu_l=_log_uniform(2e-4, 0.5),
    mu_g=_log_uniform(8e-6, 4e-5),
    sigma=_log_uniform(0.005, 0.08),
    diameter=_log_uniform(0.025, 0.3),
    roughness=_log_uniform(1e-6, 1e-3),
    pressure=_log_uniform(2e5, 6e7),
    inclination=st.floats(-math.pi / 2, math.pi / 2),
)

# The oil of issue 528 under a gas of 50 kg/m³ (7 MPa), in 62 mm tubing. The velocity of
# Eq. 13 is 1.53 m/s of gas.
FAST: dict[str, Any] = {
    "rho_l": 800.0,
    "rho_g": 50.0,
    "mu_l": 1.0e-3,
    "mu_g": 1.5e-5,
    "sigma": 0.02,
    "diameter": 0.062,
    "roughness": 4.6e-5,
    "pressure": 7.0e6,
}
# A light liquid under a gas of 210 kg/m³ (40 MPa).
DENSE: dict[str, Any] = {
    "rho_l": 700.0,
    "rho_g": 210.0,
    "mu_l": 3.0e-4,
    "mu_g": 2.5e-5,
    "sigma": 0.005,
    "diameter": 0.062,
    "roughness": 4.6e-5,
    "pressure": 4.0e7,
}


@settings(max_examples=500, deadline=None)
@given(state=STATES)
def test_hasan_kabir_asks_the_criteria_of_bubbly_flow_before_that_of_annular_flow(
    state: FlowState,
) -> None:
    """The pattern is that of the criteria of the Appendix, in the order of the module."""
    assume(all(abs(ratio - 1.0) > 1.0e-9 for ratio in criteria(state).values()))
    assert said_by(state)[0] is pattern_of_the_paper(state)


@pytest.mark.parametrize("vsg", [1.52, 1.54, 2.0, 5.0])
def test_hasan_kabir_a_fast_liquid_with_bubbles_is_not_a_gas_core(vsg: float) -> None:
    """The liquid at 3 m/s: dispersed bubbles on both sides of the gas velocity of Eq. 13.

    The holdup is that of the bubbly flow of the paper, ``1 - v_sg / (1.2 v_m + v_∞)``.
    """
    state = FlowState(vsl=3.0, vsg=vsg, **FAST)
    c = criteria(state)
    assert vsg / c["annular"] == pytest.approx(1.527, abs=0.0005)
    assert c["void"] < 1.0 < c["turbulence"]
    assert (c["annular"] > 1.0) == (vsg > 1.53)
    regime, holdup, said = said_by(state)
    assert regime is FlowRegime.DISPERSED
    assert said == []
    rise = 1.53 * (G * 0.02 * 750.0 / 800.0**2) ** 0.25
    assert 1.0 - holdup == pytest.approx(vsg / (1.2 * (3.0 + vsg) + rise), rel=1e-12)
    assert holdup > state.no_slip_holdup


def test_hasan_kabir_bubble_flow_under_a_dense_gas_is_not_a_gas_core() -> None:
    """A gas of 180 kg/m³ at 0.75 m/s, above the velocity of Eq. 13 and below that of Eq. 4."""
    state = FlowState(
        vsl=2.0,
        vsg=0.75,
        rho_l=700.0,
        rho_g=180.0,
        mu_l=5.0e-4,
        mu_g=2.5e-5,
        sigma=0.01,
        diameter=0.062,
        roughness=4.6e-5,
        pressure=3.0e7,
    )
    c = criteria(state)
    assert c["bubbly"] < 1.0 < c["annular"]
    regime, holdup, said = said_by(state)
    assert regime is FlowRegime.BUBBLE
    assert holdup == pytest.approx(0.7829, abs=0.00005)
    assert said == []


def test_hasan_kabir_annular_flow_follows_dispersed_bubbles_at_a_void_fraction_of_0_52() -> None:
    """Above the velocity of Eq. 13 a fast liquid has bubbles up to 0.52 of gas, then a core."""
    rise = 1.53 * (G * 0.02 * 750.0 / 800.0**2) ** 0.25
    at = 0.52 * (1.2 * 3.0 + rise) / (1.0 - 0.52 * 1.2)  # the gas velocity of that void fraction
    assert at == pytest.approx(5.24, abs=0.005)
    below = FlowState(vsl=3.0, vsg=0.999 * at, **FAST)
    above = FlowState(vsl=3.0, vsg=1.001 * at, **FAST)
    assert criteria(below)["annular"] > 3.0
    assert said_by(below)[::2] == (FlowRegime.DISPERSED, [])
    regime, holdup, said = said_by(above)
    assert regime is FlowRegime.ANNULAR
    assert said == [hk._THICK_FILM.format(0.25 * holdup), hk._BELOW_NO_SLIP]


# Air and water at atmospheric pressure in a pipe of 50 mm: the velocity of Eq. 13 is
# 14.6 m/s there.
AIR_WATER: dict[str, Any] = {
    "rho_l": 1000.0,
    "rho_g": 1.2,
    "mu_l": 1.0e-3,
    "mu_g": 1.8e-5,
    "sigma": 0.072,
    "diameter": 0.05,
    "roughness": 4.6e-5,
    "pressure": 1.0e5,
}


def gas_velocity_at(criterion: str, vsl: float, degrees: float, fluid: dict[str, Any]) -> float:
    """The gas velocity at which a criterion is on its boundary: each ratio grows with it."""
    low, high = 1.0e-3, 1.0e3
    for _ in range(100):
        middle = math.sqrt(low * high)
        state = FlowState(vsl=vsl, vsg=middle, inclination=math.radians(degrees), **fluid)
        low, high = (middle, high) if criteria(state)[criterion] < 1.0 else (low, middle)
    return low


@pytest.mark.parametrize(
    ("fluid", "degrees", "vsl", "criterion", "below", "above"),
    [
        (FAST, 90.0, 0.5, "bubbly", "BUBBLE", "SLUG"),
        (FAST, 50.0, 0.5, "bubbly", "BUBBLE", "SLUG"),
        (AIR_WATER, 90.0, 5.0, "bubbly", "BUBBLE", "DISPERSED"),
        (FAST, 90.0, 2.0, "turbulence", "CHURN", "DISPERSED"),
        (FAST, 90.0, 1.7, "turbulence", "ANNULAR", "DISPERSED"),
        (AIR_WATER, 90.0, 5.0, "void", "DISPERSED", "CHURN"),
        (FAST, 90.0, 3.0, "void", "DISPERSED", "ANNULAR"),
        (FAST, 90.0, 0.5, "annular", "CHURN", "ANNULAR"),
        (AIR_WATER, 90.0, 0.5, "annular", "CHURN", "ANNULAR"),
        (FAST, 90.0, 2.0, "annular", "DISPERSED", "DISPERSED"),
        (AIR_WATER, 90.0, 0.5, "churn", "SLUG", "CHURN"),
        (AIR_WATER, 90.0, 0.1, "churn", "SLUG", "CHURN"),
    ],
)
def test_hasan_kabir_pattern_on_both_sides_of_each_boundary_of_the_map(
    fluid: dict[str, Any], degrees: float, vsl: float, criterion: str, below: str, above: str
) -> None:
    """0.1 % of the gas velocity below and above the boundary of a criterion of the paper.

    That of annular flow is no boundary where the flow is one of dispersed bubbles.
    """
    at = gas_velocity_at(criterion, vsl, degrees, fluid)
    inclination = math.radians(degrees)
    patterns = [
        said_by(FlowState(vsl=vsl, vsg=factor * at, inclination=inclination, **fluid))[0].name
        for factor in (0.999, 1.001)
    ]
    assert patterns == [below, above]


def test_hasan_kabir_slug_and_churn_flow_where_the_two_parts_of_the_curve_meet() -> None:
    """The curve of the Appendix goes from 5.20 to 5.85 lbm/(ft s²) at 50 of the liquid."""
    slower, faster = 0.00673 * 50.0**1.7, 17.1 * math.log10(50.0) - 23.2
    assert slower == pytest.approx(5.20, abs=0.005)
    assert faster == pytest.approx(5.85, abs=0.005)
    vsl = math.sqrt(50.0 * LBM_PER_FT_S2 / AIR_WATER["rho_l"])
    vsg = math.sqrt(5.5 * LBM_PER_FT_S2 / AIR_WATER["rho_g"])
    patterns = [
        said_by(FlowState(vsl=factor * vsl, vsg=vsg, **AIR_WATER))[0].name
        for factor in (0.999, 1.001)
    ]
    assert patterns == ["CHURN", "SLUG"]


@pytest.mark.parametrize(
    ("fluid", "vsl", "vsg", "film", "thick", "below"),
    [
        (FAST, 0.05, 5.0, 0.011, False, False),
        (FAST, 0.2, 1.54, 0.049, False, False),
        (FAST, 0.5, 5.0, 0.043, False, False),
        (FAST, 1.0, 5.0, 0.060, True, False),
        (FAST, 1.0, 2.0, 0.086, True, False),
        (FAST, 1.0, 1.54, 0.094, True, True),
        (FAST, 2.0, 5.5, 0.077, True, False),
        (DENSE, 0.5, 4.0, 0.030, False, False),
        (DENSE, 0.88, 4.0, 0.041, False, True),
        (DENSE, 1.5, 4.0, 0.053, True, True),
    ],
)
def test_hasan_kabir_says_when_annular_flow_has_a_thick_film_or_too_little_liquid(
    fluid: dict[str, Any], vsl: float, vsg: float, film: float, thick: bool, below: bool
) -> None:
    """A film of more than 5 % of the diameter, and a holdup below the no-slip holdup.

    The film is a quarter of the holdup, as in the film friction factor of the paper:
    ``1 + 300 δ/d = 1 + 75 (1 - f_g)`` (Eqs. 38 and 39).
    """
    state = FlowState(vsl=vsl, vsg=vsg, **fluid)
    regime, holdup, said = said_by(state)
    assert regime is FlowRegime.ANNULAR
    assert 0.25 * holdup == pytest.approx(film, abs=0.0005)
    assert (0.25 * holdup > 0.05) == thick
    assert (holdup < state.no_slip_holdup) == below
    expected = [hk._THICK_FILM.format(0.25 * holdup)] if thick else []
    assert said == expected + ([hk._BELOW_NO_SLIP] if below else [])
    assert all(text.startswith("Hasan & Kabir: ") for text in said)
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        assert pressure_gradient(state, method="hasan_kabir").holdup == holdup
    assert [str(w.message) for w in record] == said  # through the front door as well
    assert [w.filename for w in record] == [__file__] * len(said)


def test_hasan_kabir_the_film_of_the_report_is_in_diameters() -> None:
    """To a thousandth of the diameter, so that a film of 0.1 is not printed beside 0.099."""
    assert hk._FILM == 0.05
    assert hk._THICK_FILM.format(0.0941).startswith(
        "Hasan & Kabir: annular flow with a liquid film of 0.094 of the diameter, by the void "
        "fraction of the method. The paper has the film of this flow at less than 0.05 of "
    )
    assert " a liquid film of 0.100 of the diameter, " in hk._THICK_FILM.format(0.1004)


@pytest.mark.parametrize(
    ("fluid", "vsg", "slowest", "fastest"),
    [(FAST, 5.0, 0.55, 0.85), (FAST, 2.0, 0.2, 0.32), (DENSE, 4.0, 1.1, 1.7)],
)
def test_hasan_kabir_reports_a_film_thicker_than_5_percent_of_the_diameter(
    fluid: dict[str, Any], vsg: float, slowest: float, fastest: float
) -> None:
    """Liquid velocities across a film of 0.05 of the diameter, some within 1 % of it.

    The film is the holdup times 75/300, the two numbers of the film friction factor of
    the paper (Eqs. 38 and 39), and it grows with the liquid.
    """
    films = []
    for step in range(81):
        vsl = slowest * (fastest / slowest) ** (step / 80)
        regime, holdup, said = said_by(FlowState(vsl=vsl, vsg=vsg, **fluid))
        assert regime is FlowRegime.ANNULAR
        films.append(75.0 / 300.0 * holdup)
        of_the_film = [text for text in said if "liquid film" in text]
        assert of_the_film == ([hk._THICK_FILM.format(films[-1])] if films[-1] > 0.05 else [])
    assert films == sorted(films)
    assert films[0] < 0.046
    assert films[-1] > 0.054
    assert any(0.0495 < film < 0.05 for film in films)
    assert any(0.05 < film < 0.0505 for film in films)


@pytest.mark.parametrize(
    ("fluid", "gas_velocities", "limit"),
    [
        (FAST, (1.54, 5.0, 15.0), 0.119),
        (DENSE, (1.0, 4.0, 8.0), 0.247),
        (AIR_WATER, (15.0, 30.0), 0.023),
    ],
)
def test_hasan_kabir_film_is_too_thick_from_one_no_slip_holdup_of_the_two_fluids(
    fluid: dict[str, Any], gas_velocities: tuple[float, ...], limit: float
) -> None:
    """A film of 0.05 is a void fraction of 0.8, and Eqs. 40 and 42 then give (1 - x)/x.

    With x the mass fraction of the gas that is a ratio of the superficial velocities, the
    same at every gas velocity.
    """
    parameter = (0.8 ** (-1.0 / 0.378) - 1.0) ** (1.0 / 0.8)
    densities = fluid["rho_g"] / fluid["rho_l"]
    viscosities = fluid["mu_l"] / fluid["mu_g"]
    masses = (parameter / (math.sqrt(densities) * viscosities**0.1)) ** (1.0 / 0.9)
    no_slip = masses * densities / (1.0 + masses * densities)
    assert no_slip == pytest.approx(limit, abs=0.0005)
    for vsg in gas_velocities:
        for factor, reported in ((0.995, False), (1.005, True)):
            vsl = factor * masses * densities * vsg
            regime, _, said = said_by(FlowState(vsl=vsl, vsg=vsg, **fluid))
            assert regime is FlowRegime.ANNULAR
            assert any("liquid film" in text for text in said) is reported


@pytest.mark.parametrize("degrees", [-90.0, -30.0, 0.0])
def test_hasan_kabir_a_holdup_below_no_slip_is_reported_in_a_rising_pipe_only(
    degrees: float,
) -> None:
    """In a level pipe or a descent the liquid may be the faster phase: only the film is said."""
    rising = FlowState(vsl=1.0, vsg=1.54, inclination=math.radians(60.0), **FAST)
    other = FlowState(vsl=1.0, vsg=1.54, inclination=math.radians(degrees), **FAST)
    regime, holdup, said = said_by(other)
    assert regime is FlowRegime.ANNULAR
    assert holdup < other.no_slip_holdup
    assert said == [hk._THICK_FILM.format(0.25 * holdup)]
    assert said_by(rising) == (regime, holdup, [*said, hk._BELOW_NO_SLIP])


@settings(max_examples=500, deadline=None)
@given(state=STATES)
def test_hasan_kabir_holdup_is_not_below_the_no_slip_holdup_unless_it_says_so(
    state: FlowState,
) -> None:
    """Bubbles and slugs rise through the liquid; annular flow says what its film is.

    In the four patterns of the drift flux the gas is faster than the mixture by a factor
    of 1.15 or 1.2 and a rise velocity, so the holdup is above the no-slip one and nothing
    is said. In annular flow the holdup is that of Lockhart & Martinelli, whatever the
    share of the liquid in the flow, and the two reports say what it is.
    """
    regime, holdup, said = said_by(state)
    if regime is not FlowRegime.ANNULAR:
        assert said == []
        assert holdup > state.no_slip_holdup
        return
    no_slip = to_field(state).lam  # as the method has it, from the velocities in ft/s
    expected = [hk._THICK_FILM.format(0.25 * holdup)] if 0.25 * holdup > 0.05 else []
    if state.inclination > 0.0 and holdup < no_slip:
        expected.append(hk._BELOW_NO_SLIP)
    assert said == expected
    if state.inclination > 0.0 and not said:
        assert no_slip <= holdup <= 0.2


@pytest.mark.parametrize(
    ("fluid", "vsg", "degrees", "vsl"),
    [
        (FAST, 1.54, 90.0, 0.859812422333593),
        (FAST, 2.0, 90.0, 1.1166395095241461),
        (DENSE, 4.0, 90.0, 0.6348070081558034),
        (DENSE, 6.0, 75.0, 0.9522105122337061),
    ],
)
def test_hasan_kabir_reports_a_holdup_below_no_slip_and_not_one_equal_to_it(
    fluid: dict[str, Any], vsg: float, degrees: float, vsl: float
) -> None:
    """Across the crossing, one floating-point number of the liquid velocity after another.

    The holdup of annular flow falls below the no-slip holdup as the liquid gets faster.
    Of the 129 velocities around the crossing some have a holdup that is the no-slip
    holdup to the last bit, and those are not reported: the report is of a holdup below.
    """
    velocity = vsl
    for _ in range(64):
        velocity = math.nextafter(velocity, 0.0)
    below = []
    for _ in range(129):
        state = FlowState(vsl=velocity, vsg=vsg, inclination=math.radians(degrees), **fluid)
        regime, holdup, said = said_by(state)
        assert regime is FlowRegime.ANNULAR
        below.append(holdup < to_field(state).lam)
        assert (hk._BELOW_NO_SLIP in said) == below[-1]
        velocity = math.nextafter(velocity, math.inf)
    assert not below[0]
    assert below[-1]


FAST_WELL = Pipe.vertical_well(depth=3000.0, diameter=0.062)
FILM_OF_THE_REPORT = r"a liquid film of (0\.\d+) to (0\.\d+) of the diameter"
# The nine other methods that the Scope page compares in wells.
OTHER_METHODS_FOR_WELLS: tuple[CorrelationName, ...] = (
    "hagedorn_brown",
    "hagedorn_brown_modified",
    "orkiszewski",
    "orkiszewski_modified",
    "duns_ros",
    "aziz_govier_fogarasi",
    "chierici",
    "beggs_brill",
    "mukherjee_brill",
)


def fast_well(method: CorrelationName) -> tuple[TraverseResult, list[warnings.WarningMessage]]:
    """600 m³/d of a 38 °API oil with 250 m³/m³ of gas up 3,000 m, 8 MPa at the wellhead."""
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        result = pressure_traverse(
            FAST_WELL,
            BlackOil(api=38.0, gas_sg=0.75, gor=250.0),
            liquid_rate=600.0 / 86400.0,
            pressure=8.0e6,
            method=method,
            start="outlet",
            inlet_temperature=float(units.degc_to_k(100.0)),
            outlet_temperature=float(units.degc_to_k(40.0)),
        )
    assert result.status == "ok"
    return result, record


def test_hasan_kabir_a_traverse_reports_the_film_once_with_its_range() -> None:
    """The fast well: bubbles up to the last metres below the wellhead, then a gas core."""
    result, record = fast_well("hasan_kabir")
    assert [w.category for w in record] == [CorrelationRangeWarning] * 2
    assert [w.filename for w in record] == [__file__] * 2
    found = re.search(FILM_OF_THE_REPORT, str(record[0].message))
    assert found is not None
    patterns = [each.name for each in result.regime]  # from the inlet, at the bottom, up
    first = patterns.index("ANNULAR")
    assert set(patterns[:first]) == {"BUBBLE", "DISPERSED"}
    assert set(patterns[first:]) == {"ANNULAR"}
    # The range is of every state that the traverse computed, and the nodes are among them.
    thinnest, thickest = (float(number) for number in found.groups())
    films = 0.25 * result.holdup[first:]
    assert hk._FILM < thinnest <= min(films) + 0.0005
    assert max(films) - 0.0005 <= thickest < 0.1
    assert str(record[1].message) == hk._BELOW_NO_SLIP


@pytest.mark.stored_output
def test_the_fast_well_of_the_scope_page() -> None:
    """The numbers of the well in *Annular flow of Hasan & Kabir* (``docs/scope.md``)."""
    result, record = fast_well("hasan_kabir")
    assert result.pressure[0] == pytest.approx(30.14e6, abs=0.005e6)
    bottom = {name: float(fast_well(name)[0].pressure[0]) for name in OTHER_METHODS_FOR_WELLS}
    assert bottom.pop("aziz_govier_fogarasi") == pytest.approx(21.33e6, abs=0.005e6)
    assert min(bottom.values()) == pytest.approx(26.88e6, abs=0.005e6)
    assert max(bottom.values()) == pytest.approx(29.71e6, abs=0.005e6)
    # The annular part, below the wellhead, and the dispersed bubbles just below it.
    patterns = [each.name for each in result.regime]
    first = patterns.index("ANNULAR")
    assert patterns[first - 1] == "DISPERSED"
    assert 3000.0 - result.distance[first] == pytest.approx(15.6, abs=0.5)
    gradient = result.friction + result.elevation_gradient + result.acceleration
    assert min(gradient[first:]) == pytest.approx(22.2e3, abs=0.05e3)
    assert max(gradient[first:]) == pytest.approx(22.9e3, abs=0.05e3)
    assert gradient[first - 1] == pytest.approx(7.6e3, abs=0.05e3)
    found = re.search(FILM_OF_THE_REPORT, str(record[0].message))
    assert found is not None
    assert found.groups() == ("0.084", "0.086")


@pytest.mark.stored_output
@pytest.mark.parametrize(
    ("vsl", "vsg", "kilopascals", "lowest", "highest"),
    [(2.0, 5.0, 15.8, 3.0, 6.2), (1.0, 1.54, 2.4, 3.7, 4.9)],
)
def test_the_annular_flows_of_the_scope_page(
    vsl: float, vsg: float, kilopascals: float, lowest: float, highest: float
) -> None:
    """Two flows with a thick film: one above the nine other methods, one below them."""
    state = FlowState(vsl=vsl, vsg=vsg, **FAST)
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        result = pressure_gradient(state, method="hasan_kabir")
    said = [str(w.message) for w in record]
    assert said[0] == hk._THICK_FILM.format(0.25 * result.holdup)
    assert said[1:] == ([hk._BELOW_NO_SLIP] if vsl == 1.0 else [])
    assert result.regime is FlowRegime.ANNULAR
    assert result.total == pytest.approx(kilopascals * 1.0e3, abs=50.0)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)  # what the others say
        others = [pressure_gradient(state, method=m).total for m in OTHER_METHODS_FOR_WELLS]
    assert min(others) == pytest.approx(lowest * 1.0e3, abs=50.0)
    assert max(others) == pytest.approx(highest * 1.0e3, abs=50.0)
    if vsl == 2.0:
        assert result.friction / result.total == pytest.approx(0.87, abs=0.005)
        assert 0.25 * result.holdup == pytest.approx(0.080, abs=0.0005)
    else:
        assert 0.25 * result.holdup == pytest.approx(0.094, abs=0.0005)
        assert result.holdup == pytest.approx(0.377, abs=0.0005)
        assert state.no_slip_holdup == pytest.approx(0.394, abs=0.0005)
