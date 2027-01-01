"""Behavioural tests: Mukherjee-Brill, Griffith et al. (pearson), Yocum, Guzhov, Olujic."""

from __future__ import annotations

import dataclasses
import math
import statistics
import warnings
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rodlift import units as u
from rodlift.exceptions import CorrelationDomainError, CorrelationRangeWarning
from rodlift.flow import (
    FlowState,
    GradientResult,
    available_correlations,
    correlation_limits,
    get_correlation,
    pressure_gradient,
    single_phase_gradient,
)
from rodlift.flow.correlations.guzhov import _WET_GAS, guzhov
from rodlift.flow.correlations.mukherjee_brill import _wetted_angle, mukherjee_brill
from rodlift.flow.correlations.olujic import olujic
from rodlift.flow.correlations.pearson import pearson
from rodlift.flow.correlations.yocum import yocum
from rodlift.flow.friction import moody_friction_factor
from rodlift.flow.state import FlowRegime
from rodlift.pvt import BlackOil
from rodlift.traverse import Pipe, pressure_traverse

NAMES = ("mukherjee_brill", "pearson", "yocum", "guzhov", "olujic")


def field_state(
    vsl: float,
    vsg: float,
    *,
    angle_deg: float = 90.0,
    dia_in: float = 3.0,
    denl: float = 55.0,
    deng: float = 4.0,
    visl: float = 2.0,
    visg: float = 0.015,
    sigma: float = 25.0,
    p: float = 1000.0,
    rough_ft: float = 0.00015,
    gas_sg: float = 0.7,
    z: float = 0.9,
    temp_f: float = 120.0,
) -> FlowState:
    """FlowState from oilfield-unit inputs."""
    return FlowState(
        vsl=vsl * u.FT,
        vsg=vsg * u.FT,
        rho_l=denl * u.LBM_PER_FT3,
        rho_g=deng * u.LBM_PER_FT3,
        mu_l=visl * u.CP,
        mu_g=visg * u.CP,
        sigma=sigma * 1e-3,
        diameter=dia_in * u.INCH,
        roughness=rough_ft * u.FT,
        inclination=math.radians(angle_deg),
        pressure=p * u.PSI,
        temperature=(temp_f + 459.67) / 1.8,
        gas_sg=gas_sg,
        z=z,
    )


@pytest.mark.parametrize("name", NAMES)
def test_registered_and_finite(name: str) -> None:
    r = get_correlation(name)(field_state(2.0, 5.0, angle_deg=5.0))
    assert all(math.isfinite(v) for v in (r.friction, r.elevation, r.acceleration, r.total))
    assert r.friction > 0.0
    assert 0.0 < r.holdup <= 1.0


@pytest.mark.parametrize("name", ["yocum", "guzhov", "olujic"])
def test_pipeline_elevation_follows_inclination(name: str) -> None:
    func = get_correlation(name)
    flat = func(field_state(2.0, 5.0, angle_deg=0.0))
    up = func(field_state(2.0, 5.0, angle_deg=5.0))
    down = func(field_state(2.0, 5.0, angle_deg=-5.0))
    assert flat.elevation == 0.0
    assert flat.acceleration == 0.0
    assert up.elevation > 0.0
    assert down.elevation == pytest.approx(-up.elevation)
    assert up.friction == pytest.approx(flat.friction)


# ---------------------------------------------------------------- Mukherjee-Brill
def test_mukherjee_brill_regimes() -> None:
    assert mukherjee_brill(field_state(0.5, 150.0)).regime == FlowRegime.ANNULAR
    assert mukherjee_brill(field_state(10.0, 0.3)).regime == FlowRegime.BUBBLE
    assert mukherjee_brill(field_state(1.0, 5.0)).regime == FlowRegime.SLUG
    strat = mukherjee_brill(field_state(0.1, 2.0, angle_deg=-10.0))
    assert strat.regime == FlowRegime.STRATIFIED
    assert strat.acceleration == 0.0


def test_mukherjee_brill_acceleration_from_kinetic_group() -> None:
    s = field_state(1.0, 20.0, p=150.0, deng=0.6)
    r = mukherjee_brill(s)
    assert r.regime in (FlowRegime.SLUG, FlowRegime.BUBBLE, FlowRegime.ANNULAR)
    rho_s = r.holdup * s.rho_l + (1.0 - r.holdup) * s.rho_g
    ek = rho_s * s.vm * s.vsg / s.pressure
    assert r.total == pytest.approx((r.elevation + r.friction) / (1.0 - ek), rel=1e-12)
    assert r.acceleration > 0.0


def test_mukherjee_brill_holdup_bounds() -> None:
    for vsl, vsg in ((0.2, 30.0), (5.0, 1.0), (1.0, 10.0)):
        s = field_state(vsl, vsg, angle_deg=45.0)
        r = mukherjee_brill(s)
        assert s.no_slip_holdup <= r.holdup <= 1.0


@pytest.mark.parametrize("hl", [1e-4, 0.1, 0.5, 0.9, 0.9999])
def test_wetted_angle_inverts_holdup(hl: float) -> None:
    delta = _wetted_angle(hl)
    assert (delta - math.sin(delta)) / (2.0 * math.pi) == pytest.approx(hl, rel=1e-12)


def test_mukherjee_brill_stratified_full_holdup_raises() -> None:
    # 41 cp: an N_L of 0.2, and the holdup equation of stratified flow gives a full pipe
    # from 0.193 at this inclination.
    with pytest.raises(ValueError, match=r"no holdup at .* N_L of 0\.2: from an N_L of 0\.193"):
        mukherjee_brill(field_state(0.07, 5.8, angle_deg=-74.0, visl=41.0, sigma=27.0))


# --------------------------------------------------------------------- Pearson
def test_pearson_regimes_and_holdup() -> None:
    slug = pearson(field_state(2.0, 2.0))
    assert slug.regime == FlowRegime.SLUG
    annular = pearson(field_state(0.2, 80.0))
    assert annular.regime == FlowRegime.ANNULAR
    s = field_state(0.2, 80.0)
    # slip ratio >= 1: holdup at least the no-slip value, well below 1
    assert s.no_slip_holdup <= annular.holdup < 0.2
    assert slug.acceleration == annular.acceleration == 0.0


def test_pearson_drift_peaks_at_intermediate_angle() -> None:
    hl = {a: pearson(field_state(1.0, 1.0, angle_deg=a)).holdup for a in (10.0, 45.0, 90.0)}
    assert hl[45.0] > hl[90.0]
    assert hl[45.0] > hl[10.0]


def test_pearson_transition_high_liquid_rate_uses_superficial_velocity_ratio() -> None:
    """N_L > 1.5: annular only when v_sg >= (7 + 0.06 ρ_L/ρ_G) v_sl (TR-81 Eq. 4)."""
    boundary = (7.0 + 0.06 * 55.0 / 4.0) * 8.0  # ft/s, with denl 55 and deng 4
    assert pearson(field_state(8.0, 0.97 * boundary)).regime == FlowRegime.SLUG
    assert pearson(field_state(8.0, 1.03 * boundary)).regime == FlowRegime.ANNULAR
    assert pearson(field_state(8.0, 40.0)).regime == FlowRegime.SLUG


def test_pearson_transition_low_liquid_rate() -> None:
    """N_L <= 1.5: annular when N_G >= 0.9 + 0.6 N_L (TR-81 Eq. 5)."""
    s = field_state(1.0, 1.0)
    scale = 9.80665 * s.diameter * (s.rho_l - s.rho_g)
    n_l = s.vsl * math.sqrt(s.rho_l / scale)
    vsg = (0.9 + 0.6 * n_l) / math.sqrt(s.rho_g / scale) / u.FT  # ft/s
    assert pearson(field_state(1.0, 0.97 * vsg)).regime == FlowRegime.SLUG
    assert pearson(field_state(1.0, 1.03 * vsg)).regime == FlowRegime.ANNULAR


def test_pearson_friction_is_liquid_only_times_thom_multiplier() -> None:
    """TR-81 Eq. 4: 4f G² r_f/(2 ρ_L d), f = 0.046 Re^-0.2, Re = G d/μ_L."""
    s = field_state(2.0, 2.0)
    r = pearson(s)
    g = s.rho_l * s.vsl + s.rho_g * s.vsg
    f4 = 4.0 * 0.046 * (g * s.diameter / s.mu_l) ** -0.2
    r_f = r.friction / (f4 * g**2 / (2.0 * s.rho_l * s.diameter))
    assert 1.0 < r_f < 3.0  # Thom multiplier at 2-3 % gas quality


def test_pearson_report_worked_example() -> None:
    """TR-81 appendix, well M-3, first step: 80° from horizontal, D = 0.2493 ft (from the
    report's flow area), j_f = 1.021 ft/s (Q_f/A; the printed 1.205 is a slip),
    j_g = 0.2299 ft/s, ρ_f = 44.2, ρ_g = 10.02 lbm/ft³. Report: slug flow, α = 8.52 %
    (with K2 = 0.44 read at 80°; rodlift's K2 curve gives 0.48).

    The liquid of the example is 4.416 times as dense as the gas (p. 78), which is beyond
    the end of the chart of the multiplier as it is drawn, near 5.3 (Fig. 6): the method
    says so. The report reads 1.3 there for 4.8 % of gas by mass, and a friction of
    6.9×10⁻⁴ psi/ft; the line through the last two columns of the chart gives 1.02, and
    5.5×10⁻⁴ psi/ft, two parts in a thousand of the gradient of the example."""
    s = field_state(
        1.021, 0.2299, angle_deg=80.0, dia_in=0.2493 * 12.0, denl=44.2, deng=10.02, visl=0.752
    )
    with pytest.warns(CorrelationRangeWarning, match="the gas of this flow is denser") as said:
        r = pearson(s)
    assert len(said) == 1
    assert r.regime == FlowRegime.SLUG
    assert 1.0 - r.holdup == pytest.approx(0.0852, rel=0.05)
    assert s.rho_l / s.rho_g == pytest.approx(4.416, abs=0.01)
    g = s.rho_l * s.vsl + s.rho_g * s.vsg
    assert g * s.diameter / s.mu_l == pytest.approx(23400.0, rel=1e-3)  # Re of p. 78
    liquid_alone = 0.184 * 23400.0**-0.2 * g**2 / (2.0 * s.rho_l * s.diameter)
    assert r.friction / liquid_alone == pytest.approx(1.015, abs=0.002)
    assert r.friction / u.PSI * u.FT == pytest.approx(5.5e-4, rel=0.01)
    assert r.friction / r.total == pytest.approx(0.002, abs=0.0005)


LAMINAR_SLUG = "liquid of this slug flow is laminar"


def _pearson_quiet(s: FlowState) -> GradientResult:
    """The method without its word on laminar slug flow."""
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", f".*{LAMINAR_SLUG}", CorrelationRangeWarning)
        return pearson(s)


def _with_gas_fraction(x: float, flux: float, deng: float, **kw: float) -> FlowState:
    """A flow of ``flux`` lbm/(ft² s) of which the mass fraction ``x`` is gas."""
    return field_state((1.0 - x) * flux / 55.0, x * flux / deng, deng=deng, **kw)


def _pearson_multiplier(s: FlowState) -> float:
    """Thom's multiplier as the method applied it: its friction over that of the liquid alone."""
    g = s.rho_l * s.vsl + s.rho_g * s.vsg
    f = 0.184 * (g * s.diameter / s.mu_l) ** -0.2
    return float(_pearson_quiet(s).friction / (f * g**2 / (2.0 * s.rho_l * s.diameter)))


@settings(max_examples=300, deadline=None)
@given(
    part=st.floats(1e-6, 1.0),
    flux=st.floats(5.0, 500.0),
    deng=st.floats(0.07, 10.0),
)
def test_pearson_multiplier_goes_to_one_with_the_gas(part: float, flux: float, deng: float) -> None:
    """Below the lowest curve of the chart, 1 % of gas by mass (TR-81, Fig. 6; #165).

    The multiplier is 1 for the liquid alone, by its definition. Held on the curve of
    1 %, it left 1.2 to 6.8 times the friction of the liquid where single-phase flow
    takes over (density ratios of 20 to 800).
    """
    on_curve = _pearson_multiplier(_with_gas_fraction(0.01, flux, deng))
    got = _pearson_multiplier(_with_gas_fraction(0.01 * part, flux, deng))
    assert got == pytest.approx(1.0 + (on_curve - 1.0) * part, rel=1e-9)


@pytest.mark.parametrize("deng", [0.07, 2.75, 10.0])
def test_pearson_multiplier_is_continuous_at_the_lowest_curve(deng: float) -> None:
    below = _pearson_multiplier(_with_gas_fraction(0.01 * (1.0 - 1e-9), 100.0, deng))
    above = _pearson_multiplier(_with_gas_fraction(0.01 * (1.0 + 1e-9), 100.0, deng))
    assert below == pytest.approx(above, rel=1e-7)
    assert above > 1.0


def test_pearson_laminar_slug_flow_warns() -> None:
    """TR-81, Discussion: laminar flow by "a Reynolds Number based on mixture velocity,
    liquid density and viscosity"; "the error under these conditions would be
    considerable" (#165)."""
    viscous = field_state(2.0, 2.0, visl=400.0)
    reynolds = viscous.rho_l * (viscous.vsl + viscous.vsg) * viscous.diameter / viscous.mu_l
    assert reynolds < 2100.0
    with pytest.warns(CorrelationRangeWarning, match=LAMINAR_SLUG) as caught:
        r = pearson(viscous)
    assert r.regime == FlowRegime.SLUG
    assert len(caught) == 1
    assert caught[0].filename == __file__  # reported at the caller's line
    with pytest.warns(CorrelationRangeWarning, match=LAMINAR_SLUG) as caught:
        assert pressure_gradient(viscous, method="pearson") == r
    assert len(caught) == 1
    # The friction is that of the method as published, 0.184 Re^-0.2: a quarter of the
    # laminar law in this flow.
    assert r == _pearson_quiet(viscous)
    g = viscous.rho_l * viscous.vsl + viscous.rho_g * viscous.vsg
    assert 0.184 * (g * viscous.diameter / viscous.mu_l) ** -0.2 < 0.3 * 64.0 / reynolds


@pytest.mark.parametrize("factor", [0.999, 1.001])
def test_pearson_laminar_limit_is_that_of_the_moody_factor(factor: float) -> None:
    """A Reynolds number of 2,100, with the density of the liquid and the mixture velocity."""
    base = field_state(2.0, 2.0)
    visl = base.rho_l * (base.vsl + base.vsg) * base.diameter / 2100.0 / u.CP
    s = field_state(2.0, 2.0, visl=visl / factor)  # Reynolds number of 2,100 × factor
    if factor < 1.0:
        with pytest.warns(CorrelationRangeWarning, match=LAMINAR_SLUG):
            pearson(s)
    else:
        pearson(s)  # warnings are errors in the test suite


def test_pearson_says_nothing_of_laminar_flow_in_annular_flow() -> None:
    """ "In annular flow the film is almost always effectively turbulent" (TR-81)."""
    s = field_state(0.2, 80.0, visl=5000.0)
    assert s.rho_l * (s.vsl + s.vsg) * s.diameter / s.mu_l < 2100.0
    assert pearson(s).regime == FlowRegime.ANNULAR  # warnings are errors in the test suite


# ----------------------------------------------------------------------- Yocum
def test_yocum_no_slip_and_curve_choice() -> None:
    s = field_state(2.0, 5.0, angle_deg=0.0, dia_in=4.0)
    r = yocum(s)
    assert r.holdup == pytest.approx(s.no_slip_holdup)
    assert r.regime == FlowRegime.UNKNOWN
    # 6-in. curve below 6 in., 8-in. curve above: same Froude number, different f
    s6 = field_state(2.0, 5.0, angle_deg=0.0, dia_in=6.0)
    s8 = field_state(2.0 * (8 / 6) ** 0.5, 5.0 * (8 / 6) ** 0.5, angle_deg=0.0, dia_in=8.0)
    f6 = yocum(s6).friction * s6.diameter / (s6.rho_ns * s6.vm**2)
    f8 = yocum(s8).friction * s8.diameter / (s8.rho_ns * s8.vm**2)
    assert f6 > f8


# ---------------------------------------------------------------------- Guzhov
def test_guzhov_holdup_formula_and_regimes() -> None:
    s = field_state(3.0, 4.0, angle_deg=0.0)
    r = guzhov(s)
    fr = s.vm**2 / (9.80665 * s.diameter)
    lam_g = 1.0 - s.no_slip_holdup
    assert r.holdup == pytest.approx(1.0 - 0.81 * lam_g * (1.0 - math.exp(-2.2 * math.sqrt(fr))))
    assert r.regime == FlowRegime.SLUG
    assert guzhov(field_state(0.3, 0.3, angle_deg=0.0, dia_in=6.0)).regime == (
        FlowRegime.STRATIFIED
    )


def test_guzhov_no_solution_region() -> None:
    with pytest.raises(ValueError, match="no solution"):
        guzhov(field_state(0.1, 2.0, angle_deg=0.0, dia_in=6.0))


def test_guzhov_uses_pipe_roughness() -> None:
    smooth = guzhov(field_state(3.0, 4.0, angle_deg=0.0, rough_ft=0.0))
    rough = guzhov(field_state(3.0, 4.0, angle_deg=0.0, rough_ft=0.001))
    assert rough.friction > smooth.friction


# Guzhov in a line of wet gas: the line of the issue, 150 mm at 2 MPa (#529).
WET_GAS: dict[str, Any] = {
    "rho_l": 750.0,
    "rho_g": 15.2,
    "mu_l": 1.0e-3,
    "mu_g": 1.3e-5,
    "sigma": 0.02,
    "diameter": 0.15,
    "roughness": 4.6e-5,
    "pressure": 2.0e6,
    "inclination": 0.0,
}


def of_guzhov(state: FlowState) -> tuple[GradientResult, list[str]]:
    """The result of the method and what it says."""
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        result = guzhov(state)
    assert all(each.category is CorrelationRangeWarning for each in record)
    assert all(each.filename == __file__ for each in record)
    return result, [str(each.message) for each in record]


def friction_of_the_gas_alone(state: FlowState) -> float:
    return single_phase_gradient(dataclasses.replace(state, vsl=0.0)).friction


@pytest.mark.parametrize(
    ("vsl", "vsg", "chart"),
    [
        # Wet gas: the chart for Froude numbers of 4 or more, on its last straight line.
        (0.0033, 3.0, 2.771 + (5.0 - 2.771) * (3.0 / 3.0033 - 0.9) / 0.1),
        (0.006, 3.0, 2.771 + (5.0 - 2.771) * (3.0 / 3.006 - 0.9) / 0.1),
        # A slow flow with half of each, at a Froude number of 0.0272: the chart begins at
        # 0.4, and the method goes on along the line through its points at 0.8 and 0.4.
        (0.1, 0.1, 1.514 + (1.514 - 1.385) * (0.4 - 0.02719) / 0.4),
    ],
)
def test_guzhov_friction_of_stratified_flow_is_that_of_the_book(
    vsl: float, vsg: float, chart: float
) -> None:
    """Eqs. 4.13 to 4.16 of Brill & Beggs (1991, pp. 4-17 and 4-19), written again."""
    state = FlowState(vsl=vsl, vsg=vsg, **WET_GAS)
    diameter, rho_l, rho_g = state.diameter, state.rho_l, state.rho_g
    vm = vsl + vsg
    lam_l, lam_g = vsl / vm, vsg / vm
    froude = vm**2 / (9.80665 * diameter)
    assert froude < 0.2 * math.exp(-2.5 * lam_g) / lam_l
    gas = 0.81 * lam_g * (1.0 - math.exp(-2.2 * math.sqrt(froude)))
    rho_n = lam_l * rho_l + lam_g * rho_g
    k = lam_l * (gas + lam_g * rho_g / rho_n * (lam_g - gas)) / gas
    rho_k = rho_l * lam_l**2 / (1.0 - gas) + rho_g * lam_g**2 / gas
    reynolds = rho_k * vm * diameter / (lam_l * state.mu_l + lam_g * state.mu_g)
    factor = chart * moody_friction_factor(reynolds, state.roughness / diameter)
    result, _ = of_guzhov(state)
    assert result.regime is FlowRegime.STRATIFIED
    assert result.holdup == pytest.approx(1.0 - gas, rel=1e-5)
    assert result.friction == pytest.approx(factor * rho_n * vm**2 * k / (2.0 * diameter), rel=1e-4)


def test_guzhov_says_that_little_liquid_leaves_little_friction() -> None:
    """The friction vanishes with the liquid, where that of the gas alone should be left."""
    shares = []
    for vsl in (0.0033, 0.006, 0.008):
        state = FlowState(vsl=vsl, vsg=3.0, **WET_GAS)
        result, said = of_guzhov(state)
        shares.append(result.friction / friction_of_the_gas_alone(state))
        assert result.regime is FlowRegime.STRATIFIED
        assert said == [_WET_GAS.format(state.no_slip_holdup, shares[-1])]
    assert shares == pytest.approx([0.0070, 0.0132, 0.0180], abs=0.00005)
    assert said[0].startswith(
        "Guzhov: stratified flow of a gas with a no-slip liquid fraction of 0.0027, where the "
        "friction of the method is 0.018 times that of the gas flowing alone. "
    )
    # With 0.3 % of liquid the flow is slug flow, which has more friction than the gas.
    slug = FlowState(vsl=0.009, vsg=3.0, **WET_GAS)
    result, said = of_guzhov(slug)
    assert (result.regime, said) == (FlowRegime.SLUG, [])
    assert result.friction / friction_of_the_gas_alone(slug) == pytest.approx(3.96, abs=0.005)


def test_guzhov_has_a_value_below_a_froude_number_of_4_up_to_a_gas_fraction_of_0_817() -> None:
    velocity = math.sqrt(3.999 * 9.80665 * WET_GAS["diameter"])
    at = [
        FlowState(vsl=(1.0 - gas) * velocity, vsg=gas * velocity, **WET_GAS)
        for gas in (0.816, 0.818)
    ]
    assert of_guzhov(at[0])[0].regime is FlowRegime.SLUG
    with pytest.raises(CorrelationDomainError, match=r"no-slip gas fraction 0\.818 > 0\.817"):
        guzhov(at[1])


def test_guzhov_wet_gas_is_stratified_below_0_42_percent_of_liquid_only() -> None:
    """Above a gas fraction of 0.817 the method has a value from a Froude number of 4 up.

    With so much gas the flow is then stratified for 4 < 0.2 exp(-2.5 lam_g) / lam_L at
    the least, and the stratified flows of the method have less than 0.42 % of liquid or
    more than 18 %.
    """
    limit = 0.0
    for _ in range(60):
        limit = 0.05 * math.exp(-2.5 * (1.0 - limit))
    assert limit == pytest.approx(0.00415, abs=0.000005)
    velocity = math.sqrt(4.0001 * 9.80665 * WET_GAS["diameter"])
    for factor, regime, reports in ((0.99, "STRATIFIED", 1), (1.01, "SLUG", 0)):
        lam = factor * limit
        state = FlowState(vsl=lam * velocity, vsg=(1.0 - lam) * velocity, **WET_GAS)
        result, said = of_guzhov(state)
        assert (result.regime.name, len(said)) == (regime, reports)


@given(
    liquid_fraction=st.floats(-3.0, -2.3) | st.floats(-3.0, -0.01),
    froude=st.floats(0.6, 1.2) | st.floats(-3.0, 4.0),
    diameter=st.floats(0.05, 1.0),
    rho_l=st.floats(650.0, 1050.0),
    rho_g=st.floats(0.0, 2.3),
    mu_l=st.floats(-4.0, 0.0),
    mu_g=st.floats(1.0e-5, 2.0e-5),
    roughness=st.floats(0.0, 3.0e-4),
    degrees=st.floats(0.0, 9.0),
)
def test_guzhov_friction_is_not_below_that_of_the_gas_alone_unless_it_says_so(
    liquid_fraction: float,
    froude: float,
    diameter: float,
    rho_l: float,
    rho_g: float,
    mu_l: float,
    mu_g: float,
    roughness: float,
    degrees: float,
) -> None:
    """A liquid takes some of the pipe from the gas, whose friction can only grow."""
    lam = 10.0**liquid_fraction
    velocity = math.sqrt(10.0**froude * 9.80665 * diameter)
    state = FlowState(
        vsl=lam * velocity,
        vsg=(1.0 - lam) * velocity,
        rho_l=rho_l,
        rho_g=10.0**rho_g,
        mu_l=10.0**mu_l,
        mu_g=mu_g,
        sigma=0.02,
        diameter=diameter,
        roughness=roughness,
        pressure=2.0e6,
        inclination=math.radians(degrees),
    )
    try:
        result, said = of_guzhov(state)
    except CorrelationDomainError:
        return
    share = result.friction / friction_of_the_gas_alone(state)
    wet_gas = result.regime is FlowRegime.STRATIFIED and lam < 0.00416
    assert said == ([_WET_GAS.format(state.no_slip_holdup, share)] if wet_gas else [])
    assert wet_gas or share >= 1.0


@pytest.mark.stored_output
def test_friction_of_wet_gas_on_the_scope_page() -> None:
    """The line of 150 mm with the gas at 3 m/s: `guzhov`, the gas alone, and the others."""
    others = [
        name
        for name in available_correlations()
        # `olujic` needs the compressibility factor of the gas, which a state has not. How
        # `dukler` reads its chart is the subject of #530, which moves its numbers.
        if correlation_limits(name).covers_inclination(0.0)
        and name not in {"guzhov", "olujic", "dukler"}
    ]
    assert len(others) == 11
    frictions, medians = [], []
    for vsl in (0.0033, 0.006, 0.008, 0.009):
        state = FlowState(vsl=vsl, vsg=3.0, **WET_GAS)
        frictions.append(of_guzhov(state)[0].friction)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", CorrelationRangeWarning)
            medians.append(
                statistics.median(pressure_gradient(state, method=each).friction for each in others)
            )
    assert friction_of_the_gas_alone(state) == pytest.approx(7.42, abs=0.005)
    assert frictions == pytest.approx([0.0521, 0.0980, 0.1338, 29.41], rel=1e-3)
    assert medians == pytest.approx([12.66, 13.59, 14.34, 15.59], abs=0.01)


@pytest.mark.stored_output
def test_guzhov_in_the_wet_gas_line_of_the_scope_page() -> None:
    """10 km of the line with 6 and 12 m³/d of condensate and 12,000 m³/m³ of gas."""
    line = Pipe.straight(10_000.0, 0.0, 0.15)
    fluid = BlackOil(api=55.0, gas_sg=0.7, gor=12_000.0)
    drops: dict[float, list[float]] = {}
    said: dict[float, list[str]] = {}
    for rate in (6.0, 12.0):
        for method in ("guzhov", "beggs_brill_palmer", "oliemans", "lockhart_martinelli"):
            with warnings.catch_warnings(record=True) as record:
                warnings.simplefilter("always")
                result = pressure_traverse(
                    line,
                    fluid,
                    liquid_rate=rate / 86_400.0,
                    pressure=2.0e6,
                    start="outlet",
                    inlet_temperature=310.0,
                    outlet_temperature=310.0,
                    method=method,
                )
            assert result.status == "ok"
            drops.setdefault(rate, []).append((result.end_pressure - 2.0e6) / 1e3)
            said.setdefault(rate, []).extend(str(each.message) for each in record)
            if method == "guzhov":
                pattern = FlowRegime.STRATIFIED if rate < 10.0 else FlowRegime.SLUG
                assert set(result.regime) == {pattern}
    assert drops[6.0] == pytest.approx([0.595, 67.0, 59.7, 92.0], abs=0.05)
    assert drops[12.0] == pytest.approx([689.8, 295.8, 218.1, 360.0], abs=0.05)
    assert said[6.0] == [_WET_GAS.format(0.0017, 0.011)]


# ---------------------------------------------------------------------- Olujic
def test_olujic_regions() -> None:
    assert olujic(field_state(0.3, 30.0, angle_deg=0.0)).regime == FlowRegime.UNKNOWN  # α
    assert olujic(field_state(5.0, 1.0, angle_deg=0.0)).regime == FlowRegime.BUBBLE  # β


def test_olujic_beta_viscosity_is_harmonic_mean() -> None:
    """Awad (2007) Eq. 2.132: Re = G d / (μ_L [1 − x(1 − μ_L/μ_G)]^-1); the mixture
    viscosity tends to μ_L at x = 0 and to μ_G at x = 1."""
    mu_l, mu_g = 2.0, 0.015
    for x, expected in ((0.0, mu_l), (1.0, mu_g)):
        assert mu_l / (1.0 - x * (1.0 - mu_l / mu_g)) == pytest.approx(expected)


def test_olujic_accelerated_flow_raises() -> None:
    with pytest.raises(ValueError, match="accelerated"):
        olujic(field_state(0.07, 120.0, angle_deg=0.0, dia_in=2.8, deng=5.3, p=600.0))


def test_mukherjee_brill_horizontal_uses_uphill_holdup_set() -> None:
    """Brill & Mukherjee (1999): one coefficient set 'for uphill and horizontal flow'."""
    kw: dict[str, Any] = {
        "vsl": 0.3, "vsg": 1.0, "rho_l": 850.0, "rho_g": 30.0, "mu_l": 3e-3,
        "mu_g": 1.5e-5, "sigma": 0.025, "diameter": 0.1, "pressure": 3e6,
    }  # fmt: skip
    mb = get_correlation("mukherjee_brill")
    at_zero = mb(FlowState(inclination=0.0, **kw)).holdup
    just_up = mb(FlowState(inclination=math.radians(1e-4), **kw)).holdup
    assert at_zero == pytest.approx(just_up, rel=1e-4)


def test_yocum_reynolds_controlled_above_froude_4() -> None:
    """Yocum (1973): from N_f² = 4 up, Colebrook at Re = d G_m / μ_L (Eqs. 8A, 9)."""
    from rodlift.flow.friction import moody_friction_factor  # noqa: PLC0415

    s = field_state(3.0, 6.0, angle_deg=0.0, dia_in=6.0)  # v_m = 9 ft/s, d = 0.5 ft
    froude = (9.0 * u.FT) ** 2 / (9.80665 * s.diameter)
    assert froude >= 4.0
    rho_ns = s.rho_l * s.no_slip_holdup + s.rho_g * (1.0 - s.no_slip_holdup)
    vm = s.vsl + s.vsg
    f = moody_friction_factor(rho_ns * vm * s.diameter / s.mu_l, s.roughness / s.diameter)
    r = get_correlation("yocum")(s)
    assert r.friction == pytest.approx(f * rho_ns * vm**2 / (2.0 * s.diameter), rel=1e-9)
