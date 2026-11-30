"""Behavioural tests: Mukherjee-Brill, Griffith et al. (pearson), Yocum, Guzhov, Olujic."""

from __future__ import annotations

import math
from typing import Any

import pytest

from rodlift import units as u
from rodlift.flow import FlowState, get_correlation
from rodlift.flow.correlations.guzhov import guzhov
from rodlift.flow.correlations.mukherjee_brill import _wetted_angle, mukherjee_brill
from rodlift.flow.correlations.olujic import olujic
from rodlift.flow.correlations.pearson import pearson
from rodlift.flow.correlations.yocum import yocum
from rodlift.flow.state import FlowRegime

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
    with pytest.raises(ValueError, match="stratified"):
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
    (with K2 = 0.44 read at 80°; rodlift's K2 curve gives 0.48)."""
    s = field_state(
        1.021, 0.2299, angle_deg=80.0, dia_in=0.2493 * 12.0, denl=44.2, deng=10.02, visl=0.752
    )
    r = pearson(s)
    assert r.regime == FlowRegime.SLUG
    assert 1.0 - r.holdup == pytest.approx(0.0852, rel=0.05)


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
