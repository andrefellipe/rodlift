"""Property-based and behavioural tests for the PVT layer."""

from __future__ import annotations

import math
import warnings
from typing import get_args

import numpy as np
import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st

from rodlift import units as u
from rodlift._interp import interp1, interp1_slope, interp2
from rodlift.exceptions import CorrelationDomainError, CorrelationRangeWarning, RodliftWarning
from rodlift.pvt import BlackOil, Correlations, PVTTable, Separator, gas, liquid, oil, water
from rodlift.pvt.oil import _sg_at_temperature

pressure_psia = st.floats(100.0, 5000.0)
temperature_f = st.floats(80.0, 280.0)
api_st = st.floats(15.0, 50.0)
gas_sg_st = st.floats(0.6, 1.2)
SEP = Separator(pressure=float(u.psi_to_pa(150.0)), temperature=float(u.degf_to_k(90.0)))


# --------------------------------------------------------------------------- #
# Units and interpolation
# --------------------------------------------------------------------------- #
@given(st.floats(-1e6, 1e6))
def test_unit_round_trips(x: float) -> None:
    assert u.pa_to_psi(u.psi_to_pa(x)) == pytest.approx(x, abs=1e-9)
    assert u.k_to_degf(u.degf_to_k(x)) == pytest.approx(x, abs=1e-9)
    assert u.m3_per_m3_to_scf_per_stb(u.scf_per_stb_to_m3_per_m3(x)) == pytest.approx(x, abs=1e-9)


def test_standard_conditions() -> None:
    assert u.pa_to_psi(u.P_STANDARD) == pytest.approx(14.6959488)
    assert u.k_to_degf(u.T_STANDARD) == pytest.approx(60.0)
    assert u.sg_to_api(u.api_to_sg(35.0)) == pytest.approx(35.0)


@given(st.floats(0.0, 10.0))
def test_interp1_matches_numpy_inside_range(x: float) -> None:
    xp, fp = np.array([0.0, 2.0, 5.0, 10.0]), np.array([1.0, 3.0, -2.0, 4.0])
    assert interp1(x, xp, fp) == pytest.approx(np.interp(x, xp, fp))


def test_interp_extrapolates_and_ignores_order() -> None:
    assert interp1(-1.0, [2.0, 0.0], [2.0, 0.0]) == pytest.approx(-1.0)
    assert interp1(12.0, [0.0, 10.0], [0.0, 1.0]) == pytest.approx(1.2)
    table = np.array([[0.0, 1.0], [10.0, 11.0]])  # f = 10 z + x
    assert interp2(0.5, 0.25, [0.0, 1.0], [0.0, 1.0], table) == pytest.approx(5.25)
    assert interp2(2.0, 3.0, [1.0, 0.0], [0.0, 1.0], table[::-1]) == pytest.approx(23.0)


def test_interp1_slope_is_that_of_the_segment_used() -> None:
    xp, fp = [0.0, 1.0, 3.0], [0.0, 10.0, 0.0]
    # Inside each segment, at a node (the segment to its right), at the last node (the
    # last segment) and beyond both ends, where interp1 extrapolates.
    x = [0.5, 2.0, 1.0, 3.0, -1.0, 4.0]
    np.testing.assert_array_equal(interp1_slope(x, xp, fp), [10.0, -5.0, -5.0, -5.0, 10.0, -5.0])
    # Abscissae in any order, as for interp1.
    assert interp1_slope(0.5, [3.0, 0.0, 1.0], [0.0, 0.0, 10.0]) == 10.0


@given(x=st.floats(-5.0, 15.0), step=st.floats(1e-3, 1.0))
def test_interp1_slope_is_the_derivative_of_interp1(x: float, step: float) -> None:
    xp, fp = [0.0, 1.0, 4.0, 10.0], [0.0, 2.0, 3.0, -1.0]
    assume(not any(x < node <= x + step for node in xp))  # both ends in one segment
    rise = float(interp1(x + step, xp, fp)) - float(interp1(x, xp, fp))
    assert rise == pytest.approx(float(interp1_slope(x, xp, fp)) * step, abs=1e-12)


# --------------------------------------------------------------------------- #
# Oil
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("method", get_args(oil.SolutionGORMethod))
@given(p=pressure_psia, t=temperature_f, api=api_st, sg=gas_sg_st)
@settings(max_examples=60)
def test_bubble_point_inverts_solution_gor(
    method: oil.SolutionGORMethod, p: float, t: float, api: float, sg: float
) -> None:
    pa, tk = u.psi_to_pa(p), u.degf_to_k(t)
    if method == "lasater" and p * sg / (t + 459.67) >= 6.7:
        # Chart limit: Rs is held at the chart's last value (with a warning past it), so
        # the inverse is not unique.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", CorrelationRangeWarning)
            oil.solution_gor(pa, tk, api, sg, method=method, separator=SEP)
        return
    rs = oil.solution_gor(pa, tk, api, sg, method=method, separator=SEP)
    pb = oil.bubble_point_pressure(rs, tk, api, sg, method=method, separator=SEP)
    assert pb == pytest.approx(pa, rel=1e-9)


@pytest.mark.parametrize("method", get_args(oil.SolutionGORMethod))
def test_solution_gor_increases_with_pressure(method: oil.SolutionGORMethod) -> None:
    p = u.psi_to_pa(np.linspace(200.0, 5000.0, 50))
    rs = np.asarray(oil.solution_gor(p, 350.0, 32.0, 0.8, method=method))
    assert np.all(np.diff(rs) > 0)


@pytest.mark.parametrize("method", get_args(oil.OilFVFMethod))
@given(rs=st.floats(0.0, 300.0), t=temperature_f, api=api_st, sg=gas_sg_st)
@settings(max_examples=40)
def test_oil_fvf_at_least_one(
    method: oil.OilFVFMethod, rs: float, t: float, api: float, sg: float
) -> None:
    bo = oil.saturated_oil_fvf(rs, u.degf_to_k(t), api, sg, method=method, separator=SEP)
    assert bo >= 1.0


def test_scalar_and_array_inputs_agree() -> None:
    p = np.array([5e6, 10e6, 20e6])
    vec = np.asarray(oil.solution_gor(p, 360.0, 30.0, 0.8))
    one = [oil.solution_gor(float(x), 360.0, 30.0, 0.8) for x in p]
    assert isinstance(one[0], float)
    np.testing.assert_allclose(vec, np.array(one, dtype=float))


def test_unknown_method_raises() -> None:
    with pytest.raises(ValueError, match="unknown"):
        oil.solution_gor(1e7, 350.0, 30.0, 0.8, method="nope")  # type: ignore[call-overload]


def test_dead_oil_viscosity_low_api_warns_and_clamps() -> None:
    with pytest.warns(CorrelationRangeWarning):
        low = oil.dead_oil_viscosity(330.0, 8.0, method="beggs_robinson")
    assert low == pytest.approx(oil.dead_oil_viscosity(330.0, 11.0, method="beggs_robinson"))


def test_egbogah_requires_temperature_above_pour_point() -> None:
    with pytest.raises(ValueError, match="pour point"):
        oil.dead_oil_viscosity(280.0, 25.0, method="egbogah_ng_pour_point", pour_point=285.0)
    with pytest.raises(ValueError, match="pour_point"):
        oil.dead_oil_viscosity(330.0, 25.0, method="egbogah_ng_pour_point")


def test_astm_d341_reproduces_reference_points() -> None:
    ref = ((300.0, 50e-3), (350.0, 8e-3))
    for t_ref, mu_ref in ref:
        mu = oil.dead_oil_viscosity(t_ref, 25.0, method="astm_d341", reference=ref)
        assert mu == pytest.approx(mu_ref, rel=1e-9)


def test_astm_d341_ends_where_its_double_logarithm_does() -> None:
    """The numbers of the messages: Z is 1 at 0.2062 cSt, below the 0.21 cSt of X1.4.2."""
    assert float(oil._astm_z(np.array(0.20619459))) == pytest.approx(1.0, abs=1e-6)
    assert float(oil._astm_z(np.array(0.21))) > 1.0 > float(oil._astm_z(np.array(0.206)))
    assert float(oil._astm_z(np.array(0.2))) < 0.0
    assert 0.21 * (1.0 - 1e-8) < oil._ASTM_NU_MIN < 0.21  # room for a rounded 0.21e-6 m²/s


def test_astm_d341_followed_below_its_equation_has_a_value_and_says_so() -> None:
    """Two points in range, read far above them: the value of the equation, and a warning.

    Before, nothing was said of a result below 0.21 cSt, and a point below it gave NaN.
    """
    t_r = np.array([560.0, 580.0, 600.0, 900.0, 5000.0, 1.0e300])
    with pytest.warns(CorrelationRangeWarning, match=r"below 0\.21 cSt \(2\.1e-07 m²/s\)") as said:
        nu = oil._astm_d341_interp(np.array(0.5), 500.0, np.array(0.25), 560.0, t_r)
    assert len(said) == 1  # and no warning of NumPy or of the inversion
    assert "0.2062 cSt" in str(said[0].message)
    assert nu[0] == pytest.approx(0.25, rel=1e-9)
    assert nu[1] > 0.21 > nu[2]
    assert np.all(np.diff(nu) <= 0.0)
    assert nu[-1] == pytest.approx(0.20619459, rel=1e-7)  # Z = 1
    # Above the limit nothing is said (a warning is an error in these tests).
    assert oil._astm_d341_interp(np.array(0.5), 500.0, np.array(0.25), 560.0, t_r[:2]).shape == (2,)


@settings(max_examples=300, deadline=None)
@given(
    nu_cold=st.floats(0.21, 2.0e7),
    fraction=st.floats(0.0, 1.0),
    t_cold=st.floats(400.0, 800.0),
    span=st.floats(1.0, 400.0),
    above=st.floats(0.0, 3000.0),
    further=st.floats(0.0, 3000.0),
)
@example(nu_cold=0.21, fraction=0.0, t_cold=500.0, span=60.0, above=0.0, further=0.0)
@example(nu_cold=0.21, fraction=1.0, t_cold=500.0, span=60.0, above=60.0, further=3000.0)
@example(nu_cold=2.0e7, fraction=1.0, t_cold=400.0, span=1.0, above=3000.0, further=3000.0)
# A colder point at a viscosity where a term of ``Z`` falls to 10⁻¹⁰ (#490). The first was
# drawn by the weekly run; the others were found with the colder point held there.
@example(nu_cold=1.83, fraction=1.0, t_cold=400.0, span=1.0, above=0.0, further=0.0)
@example(
    nu_cold=0.48, fraction=0.25, t_cold=400.0, span=42.0, above=5.960464477539063e-08, further=0.0
)
@example(
    nu_cold=0.26, fraction=0.25, t_cold=400.0, span=11.0, above=5.960464477539063e-08, further=0.0
)
@example(
    nu_cold=0.31, fraction=1.2821850885649611e-09, t_cold=400.0, span=1.0, above=3.0, further=0.0
)
@example(
    nu_cold=0.31, fraction=1.2821850885649611e-09, t_cold=400.0, span=1.0, above=0.0, further=1.0
)
@example(
    nu_cold=8.23, fraction=2.1495419115809113e-13, t_cold=400.0, span=1.0, above=99.0, further=0.0
)
@example(
    nu_cold=0.76, fraction=3.1901093001298407e-16, t_cold=400.0, span=1.0, above=8.0, further=0.0
)
def test_astm_d341_has_a_value_from_the_colder_point_up(
    nu_cold: float, fraction: float, t_cold: float, span: float, above: float, further: float
) -> None:
    """Points in the range of the standard: a finite viscosity that does not rise with T.

    The viscosities are in cSt between 0.21 and 2 × 10⁷ (ASTM D341-17, X1.4.2) and the
    temperatures in °R. The only thing said is that the result is below 0.21 cSt, and it
    is said exactly then.
    """
    nu_hot = 0.21 * (nu_cold / 0.21) ** (1.0 - fraction)
    t_r = np.array([t_cold + above, t_cold + above + further])
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        nu = oil._astm_d341_interp(np.array(nu_cold), t_cold, np.array(nu_hot), t_cold + span, t_r)
    assert np.all(np.isfinite(nu))
    assert np.all(nu > 0.2061)
    assert nu[0] <= nu_cold * (1.0 + 1e-9)
    assert nu[1] <= nu[0] * (1.0 + 1e-9)
    below = bool(np.any(nu < oil._ASTM_NU_MIN))
    assert [w.category for w in caught] == [CorrelationRangeWarning] * below


# Kinematic viscosities, cSt, at which the terms C to H of ``Z`` fall to 10⁻¹⁰. Each term
# was left out from there up, so ``Z`` had a step of that size at each of them (#490).
ASTM_TERM_ENDS = (8.23, 1.83, 0.76, 0.48, 0.31, 0.26)


def test_astm_d341_z_rises_by_its_slope_at_every_viscosity() -> None:
    """``Z`` has no step: over a short distance it rises by the slope of the inversion.

    The slope is compared with the difference of ``Z`` one millionth of the viscosity to
    each side, from 0.21 to 2 × 10⁷ cSt. The difference is good to 10⁻⁸. Across a
    viscosity above which a term was left out, it was off by the step: 6 × 10⁻⁶ to
    3 × 10⁻⁴. The slope is positive throughout, so ``Z`` has each value once.
    """
    nu = np.concatenate(
        [np.linspace(0.21, 10.0, 20_001), np.geomspace(10.0, 2.0e7, 2_001), ASTM_TERM_ENDS]
    )
    step = 1.0e-6 * nu
    difference = (oil._astm_z(nu + step) - oil._astm_z(nu - step)) / (2.0 * step)
    slope = oil._astm_dz(nu)
    assert np.max(np.abs(difference - slope)) < 1.0e-6
    assert np.all(slope > 0.08)


def test_astm_d341_inversion_returns_the_viscosity_of_every_z() -> None:
    """From 0.21 to 2 × 10⁷ cSt, and closely around the viscosities where a term ends.

    A ``Z`` between the two sides of a step had no viscosity: Newton's method went from
    one side to the other a hundred times, and said that it did not converge (#490). A
    warning is an error in these tests.
    """
    nu = np.concatenate([np.geomspace(0.21, 2.0e7, 4_001), ASTM_TERM_ENDS])
    assert oil._astm_nu_from_z(oil._astm_z(nu)) == pytest.approx(nu, rel=1e-12)
    for end in ASTM_TERM_ENDS:
        z = float(oil._astm_z(np.array(end))) + np.linspace(-3.0e-10, 3.0e-10, 601)
        found = oil._astm_nu_from_z(z)
        assert np.max(np.abs(oil._astm_z(found) - z)) < 1.0e-12
        assert np.all(np.diff(found) > 0.0)


@pytest.mark.parametrize("nu_point", ASTM_TERM_ENDS)
def test_astm_d341_gives_a_measured_point_its_viscosity(nu_point: float) -> None:
    """Read at its own temperature and a hair to each side, whatever the other point is.

    The colder point is at a viscosity where a term ends, at five temperatures in °R,
    and the hotter one 1 to 400 °R above it, at twenty viscosities down to 0.21 cSt.
    Nothing is said (a warning is an error here). At 1.83 cSt the inversion said that it
    did not converge, and at 0.48 and 0.26 cSt it said so for a point that was read a hair
    above its temperature (#490).
    """
    t_point = np.array([400.0, 477.3, 535.2, 709.0, 800.0])[:, None, None]
    span = np.array([1.0, 11.0, 42.0, 400.0])[None, :, None]
    nu_other = 0.21 * np.power(nu_point / 0.21, 1.0 - np.linspace(0.05, 1.0, 20))
    hair = 2.0**-24  # °R, the nearest that the property above had drawn
    for beside, tolerance in ((0.0, 1e-10), (hair, 1e-6), (-hair, 1e-6)):
        nu = oil._astm_d341_interp(
            np.array(nu_point), t_point, nu_other, t_point + span, t_point + beside
        )
        assert nu.shape == (5, 4, 20)
        assert nu == pytest.approx(nu_point, rel=tolerance)


def test_undersaturated_viscosity_unchanged_below_bubble_point() -> None:
    mu = oil.undersaturated_oil_viscosity(2e-3, [5e6, 15e6], 10e6, method="beal")
    assert np.asarray(mu)[0] == 2e-3
    assert np.asarray(mu)[1] > 2e-3


# --------------------------------------------------------------------------- #
# Gas
# --------------------------------------------------------------------------- #
@given(ppr=st.floats(1e-4, 29.0), tpr=st.floats(gas._DAK_SINGLE_VALUED, 3.0, exclude_min=True))
@example(ppr=1e-3, tpr=1.5)
def test_dak_root_satisfies_equation(ppr: float, tpr: float) -> None:
    """To rounding: the solver does not leave a root that it has found (#396)."""
    z = gas.z_factor_dranchuk_abou_kassem(ppr, tpr)
    rho = 0.27 * ppr / (z * tpr)
    c = gas._dak_terms(np.asarray(tpr))
    f, _ = gas._dak_residual(np.asarray(rho), np.asarray(tpr), np.asarray(ppr), c)
    assert abs(float(f)) <= 1e-14 * ppr


def _second_virial_slope(tpr: float) -> float:
    """dz/dPpr at zero pressure: the density-linear term of the equation, 0.27 C1/Tpr."""
    a1, a2, a3, a4, a5 = gas._DAK[:5]
    return 0.27 * (a1 + a2 / tpr + a3 / tpr**3 + a4 / tpr**4 + a5 / tpr**5) / tpr


def test_z_tends_to_one_at_low_pressure() -> None:
    # Warnings are errors here: none is given at low reduced pressure.
    assert gas.z_factor_dranchuk_abou_kassem(1e-4, 1.5) == pytest.approx(1.0, abs=1e-4)
    # z -> 1 smoothly: (z - 1)/Ppr tends to the second virial slope, and z rises
    # steadily toward 1 as the pressure falls from the old limit Ppr = 0.2.
    ppr = np.geomspace(0.2, 1e-3, 60)
    for tpr in (1.0221, 1.05, 1.2, 1.5, 2.0, 3.0):
        z = np.asarray(gas.z_factor_dranchuk_abou_kassem(ppr, tpr))
        slope = _second_virial_slope(tpr)
        assert slope < 0.0
        assert np.all(z < 1.0)
        assert np.all(np.diff(z) > 0.0)
        assert (z[-1] - 1.0) / ppr[-1] == pytest.approx(slope, rel=1e-2)
        # The departure from the linear (second-virial) term is of second order in Ppr.
        assert np.all(np.abs(z - 1.0 - slope * ppr) <= 0.1 * ppr**2)


def test_z_factor_at_one_atmosphere_is_quiet() -> None:
    # 0.7-gravity gas at standard pressure: Ppr = 0.022, far below 0.2.
    z = gas.z_factor(u.P_STANDARD, 300.0, 0.7)
    assert 0.99 < float(z) < 1.0


@given(ppr=st.floats(1e-4, 0.2), tpr=st.floats(gas._DAK_SINGLE_VALUED, 3.0, exclude_min=True))
def test_z_at_low_pressure_follows_the_virial_limit(ppr: float, tpr: float) -> None:
    z = float(gas.z_factor_dranchuk_abou_kassem(ppr, tpr))
    slope = _second_virial_slope(tpr)
    assert slope < 0.0
    # Linear in Ppr up to a second-order term.
    assert abs(z - 1.0 - slope * ppr) <= 0.1 * ppr**2
    assert z < 1.0


@settings(max_examples=300, deadline=None)
@given(rho=st.floats(0.01, 3.0), tpr=st.floats(0.7, 3.0))
def test_the_slope_of_the_residual_is_its_derivative(rho: float, tpr: float) -> None:
    """The slope that Newton's steps and the limit of one density use: d f/d ρ_r."""
    c = gas._dak_terms(np.asarray(tpr))
    h = 1e-5 * rho
    f_up, _ = gas._dak_residual(np.asarray(rho + h), np.asarray(tpr), np.asarray(1.0), c)
    f_down, _ = gas._dak_residual(np.asarray(rho - h), np.asarray(tpr), np.asarray(1.0), c)
    _, slope = gas._dak_residual(np.asarray(rho), np.asarray(tpr), np.asarray(1.0), c)
    numerical = (float(f_up) - float(f_down)) / (2.0 * h)
    assert float(slope) == pytest.approx(numerical, rel=1e-6, abs=1e-8)


def _lowest_slope_of_the_isotherm(tpr: float) -> float:
    """The least of d(ρ_r T_r z)/dρ_r, 0.27 times the rise of the pressure with the density.

    Over reduced densities up to 6, twice the end of the scan for the root.
    """
    rho = np.linspace(1e-4, 6.0, 60_000)
    _, slope = gas._dak_residual(rho, tpr, 0.0, gas._dak_terms(tpr))
    return float(np.min(slope))


def test_the_equation_gives_one_density_for_a_pressure_above_its_limit() -> None:
    """The warning starts at the limit of the equation, 1.0217, rounded up (#267).

    Below it an isotherm has a stretch in which the pressure falls as the density rises,
    so that some pressures have three densities; above it, up to Tpr = 3, none.
    """
    lo, hi = 1.0, 1.1
    assert _lowest_slope_of_the_isotherm(lo) < 0.0 < _lowest_slope_of_the_isotherm(hi)
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if _lowest_slope_of_the_isotherm(mid) <= 0.0 else (lo, mid)
    assert hi == pytest.approx(1.0217, abs=5e-5)
    assert math.ceil(hi * 1000.0) / 1000.0 == gas._DAK_SINGLE_VALUED
    for tpr in np.linspace(gas._DAK_SINGLE_VALUED, 3.0, 50):
        assert _lowest_slope_of_the_isotherm(float(tpr)) > 0.0


@pytest.mark.parametrize(
    ("tpr", "step", "at"), [(1.0001, 0.174, 0.9719), (1.01, 0.135, 1.0224), (1.02, 0.058, 1.0820)]
)
def test_z_jumps_between_neighbouring_pressures_below_the_limit(
    tpr: float, step: float, at: float
) -> None:
    """Where the smallest density ends, z falls to the dense root: once, and by much.

    On a grid of 1e-5 in ppr; next to the jump z is steep, by 1.5e-3 a step at most.
    """
    ppr = np.arange(at - 0.01, at + 0.01, 1e-5)
    with pytest.warns(CorrelationRangeWarning, match="three densities"):
        z = np.asarray(gas.z_factor_dranchuk_abou_kassem(ppr, tpr))
    fall = -np.diff(z)
    k = int(np.argmax(fall))
    assert fall[k] == pytest.approx(step, abs=1e-3)
    assert ppr[k] == pytest.approx(at, abs=1e-4)
    assert float(np.max(np.abs(np.delete(fall, k)))) < 0.03 * step


@settings(max_examples=300, deadline=None)
@given(ppr=st.floats(0.01, 29.0), tpr=st.floats(gas._DAK_SINGLE_VALUED, 3.0, exclude_min=True))
@example(ppr=1.097, tpr=1.0221)  # where z changes fastest, on the isotherm nearest the limit
def test_z_is_continuous_in_pressure_above_the_limit(ppr: float, tpr: float) -> None:
    """Between two pressures 1e-7 apart, z moves by 6e-6 at most, where it jumps below."""
    z = np.asarray(gas.z_factor_dranchuk_abou_kassem(np.array([ppr, ppr * (1.0 + 1e-7)]), tpr))
    assert abs(float(z[1] - z[0])) <= 1e-4


def test_a_heavy_gas_near_room_temperature_meets_the_jump() -> None:
    """The example of #267: a gas of gravity 1.2 at 30 °C, Tpr = 1.01.

    It has three densities at some pressures below 33.4 °C; its density, and the volume
    factor of the gas of a fluid, change by about 40 % between two neighbouring pressures.
    """
    tpc = float(gas.pseudo_critical_properties(1.2)[1])
    assert u.k_to_degc(1.0217 * tpc) == pytest.approx(33.4, abs=0.05)
    with pytest.warns(CorrelationRangeWarning, match="three densities"):
        z = np.asarray(gas.z_factor(np.array([4.515e6, 4.520e6]), 303.0, 1.2))
    assert z == pytest.approx([0.3465, 0.1964], abs=1e-4)
    fluid = BlackOil(api=45.0, gas_sg=1.2, gor=400.0)
    with pytest.warns(CorrelationRangeWarning, match="three densities"):
        bg = [fluid.properties(p, 303.0).bg for p in (4.518e6, 4.519e6)]
    assert bg == pytest.approx([0.007899, 0.004621], rel=1e-3)
    assert bg[1] / bg[0] == pytest.approx(0.585, abs=0.001)


def test_z_factor_out_of_range_warns() -> None:
    with pytest.warns(CorrelationRangeWarning, match="Ppr < 30"):
        gas.z_factor_dranchuk_abou_kassem(35.0, 2.0)
    with pytest.warns(CorrelationRangeWarning, match="Tpr"):
        gas.z_factor_dranchuk_abou_kassem(2.0, 0.95)
    with pytest.warns(CorrelationRangeWarning, match="Tpr"):
        gas.z_factor_dranchuk_abou_kassem(2.0, 3.5)


def test_sweet_gas_pseudo_criticals_match_standing() -> None:
    ppc, tpc = gas.pseudo_critical_properties(0.7)
    assert u.pa_to_psi(ppc) == pytest.approx(677 + 15 * 0.7 - 37.5 * 0.49)
    assert u.k_to_degr(tpc) == pytest.approx(168 + 325 * 0.7 - 12.5 * 0.49)


def test_sour_gas_lowers_pseudo_critical_temperature() -> None:
    _, tpc_sweet = gas.pseudo_critical_properties(0.8)
    _, tpc_sour = gas.pseudo_critical_properties(0.8, y_co2=0.1, y_h2s=0.1)
    assert tpc_sour != tpc_sweet
    with pytest.raises(ValueError, match="mole fractions"):
        gas.pseudo_critical_properties(0.8, y_co2=0.6, y_h2s=0.5)


def test_gas_density_ideal_limit() -> None:
    rho = gas.gas_density(u.P_STANDARD, u.T_STANDARD, 1.0, 1.0)
    assert rho == pytest.approx(1.2228, rel=1e-3)  # air at 60 °F, 1 atm


# --------------------------------------------------------------------------- #
# Water and liquid mixture
# --------------------------------------------------------------------------- #
def test_water_properties_reasonable() -> None:
    mu = water.water_viscosity(u.degf_to_k(68.0), 1.0)
    assert u.pa_s_to_cp(mu) == pytest.approx(1.0, rel=0.1)  # correlation accuracy
    # Gould's fit at standard conditions: 1 less its pressure term at 14.7 psia.
    assert water.water_fvf(u.P_STANDARD, u.T_STANDARD) == pytest.approx(1.0, abs=5e-5)
    fresh = water.water_gas_solubility(20e6, 350.0, 1.0)
    brine = water.water_gas_solubility(20e6, 350.0, 1.15)
    assert brine < fresh


def test_woelflin_continuous_at_inversion() -> None:
    fw = np.array([0.35 - 1e-9, 0.35 + 1e-9])
    mu = np.asarray(liquid.liquid_viscosity(10e-3, 0.5e-3, fw, method="woelflin"))
    assert mu[0] == pytest.approx(mu[1], rel=1e-6)


# --------------------------------------------------------------------------- #
# Black-oil model
# --------------------------------------------------------------------------- #
FLUID = BlackOil(api=32.0, gas_sg=0.8, gor=float(u.scf_per_stb_to_m3_per_m3(600)), water_cut=0.4)


def test_black_oil_rs_capped_and_bo_continuous_at_bubble_point() -> None:
    t = 360.0
    pb = float(FLUID.bubble_point(t))
    p = np.array([0.5 * pb, pb * (1 - 1e-9), pb * (1 + 1e-9), 2 * pb])
    props = FLUID.properties(p, t)
    rs, bo = np.asarray(props.rs), np.asarray(props.bo)
    assert np.all(rs <= FLUID.gor + 1e-12)
    assert rs[-1] == FLUID.gor
    assert bo[1] == pytest.approx(bo[2], rel=1e-6)
    assert bo[3] < bo[2]  # undersaturated oil compresses
    assert np.isnan(np.asarray(props.oil_compressibility)[0])


def test_black_oil_scalar_output_types() -> None:
    props = FLUID.properties(10e6, 350.0)
    assert isinstance(props.bo, float)
    assert isinstance(props.z, float)


def test_black_oil_dead_oil_and_validation() -> None:
    dead = BlackOil(api=20.0, gas_sg=0.7, gor=0.0, water_cut=0.5)
    props = dead.properties(5e6, 330.0)
    assert props.rs == 0.0
    assert props.bubble_point == u.P_STANDARD
    # The oil of the FVF correlation without gas, compressed from atmospheric pressure as
    # a dead oil (test_undersaturated_oil.py has the rest).
    co = float(oil.dead_oil_compressibility(330.0, 20.0))
    bo = float(oil.saturated_oil_fvf(0.0, 330.0, 20.0, 0.7)) * math.exp(-co * (5e6 - u.P_STANDARD))
    assert props.oil_compressibility == pytest.approx(co, rel=1e-14)
    assert props.bo == pytest.approx(bo, rel=1e-14)
    for water_cut in (-0.01, 1.01, math.nan):
        with pytest.raises(ValueError, match="water_cut"):
            BlackOil(api=20.0, gas_sg=0.7, gor=10.0, water_cut=water_cut)


def test_black_oil_with_pvt_table() -> None:
    table = PVTTable(
        pressure=(1e6, 10e6, 20e6), rs=(10.0, 80.0, 80.0), bo=(1.05, 1.30, 1.28),
        bubble_point=10e6,
    )  # fmt: skip
    fluid = BlackOil(api=30.0, gas_sg=0.8, gor=80.0, pvt_table=table)
    props = fluid.properties(5.5e6, 350.0)
    assert props.rs == pytest.approx(45.0)
    assert props.bo == pytest.approx(1.175)
    with pytest.raises(ValueError, match="distinct"):
        PVTTable(pressure=(1.0, 1.0), rs=(0.0, 1.0), bo=(1.0, 1.1), bubble_point=1.0)
    # Rows above the bubble point are measured undersaturated volumes: Bo follows them
    # up to the last row and is compressed beyond it; Rs stays at the GOR. Vazquez-Beggs'
    # co = A/p, integrated from the last row: Bo = Bo(20 MPa) (20/30)^A.
    above = fluid.properties(np.array([15e6, 20e6, 30e6]), 350.0)
    assert np.all(np.asarray(above.rs) == 80.0)
    a = float(oil.oil_compressibility(30e6, 350.0, 30.0, 0.8, 80.0)) * 30e6
    np.testing.assert_allclose(above.bo, [1.29, 1.28, 1.28 * (20.0 / 30.0) ** a], rtol=1e-12)


_TABLE = PVTTable(
    pressure=(1e6, 5e6, 10e6), rs=(10.0, 40.0, 80.0), bo=(1.05, 1.15, 1.25), bubble_point=10e6
)


def test_pvt_table_is_not_extrapolated_above_its_bubble_point() -> None:
    # Extrapolating the table gave Rs = 120, 160 and 240 m³/m³ at 15, 20 and 30 MPa
    # (more gas in solution than the 80 produced) and a Bo that kept rising.
    fluid = BlackOil(api=30.0, gas_sg=0.75, gor=80.0, pvt_table=_TABLE)
    p = np.array([15e6, 20e6, 30e6])
    props = fluid.properties(p, 350.0)
    np.testing.assert_array_equal(props.rs, [80.0, 80.0, 80.0])
    # Undersaturated oil, as without a table: Bo = Bob (pb/p)^A, with co = A/p.
    co = np.asarray(oil.oil_compressibility(p, 350.0, 30.0, 0.75, 80.0))
    np.testing.assert_allclose(props.bo, 1.25 * (10e6 / p) ** (co * p), rtol=1e-12)
    np.testing.assert_allclose(props.oil_compressibility, co, rtol=1e-12)
    assert np.all(np.diff(np.asarray(props.bo)) < 0.0)
    assert np.all(np.asarray(props.bo) < 1.25)
    assert np.all(np.diff(np.asarray(props.oil_density)) > 0.0)
    # Below the bubble point the table is used as before, and co is not defined.
    below = fluid.properties(np.array([0.5e6, 3e6, 7.5e6]), 350.0)
    np.testing.assert_allclose(below.rs, [6.25, 25.0, 60.0])
    np.testing.assert_allclose(below.bo, [1.0375, 1.1, 1.2])
    assert np.all(np.isnan(np.asarray(below.oil_compressibility)))


def test_pvt_table_is_continuous_at_its_bubble_point() -> None:
    fluid = BlackOil(api=30.0, gas_sg=0.75, gor=80.0, pvt_table=_TABLE)
    below = fluid.properties(10e6 * (1.0 - 1e-9), 350.0)
    at = fluid.properties(10e6, 350.0)
    above = fluid.properties(10e6 * (1.0 + 1e-9), 350.0)
    assert (at.rs, at.bo) == (80.0, 1.25)
    for name in ("rs", "bo", "oil_density", "oil_viscosity", "dissolved_gas_sg"):
        assert getattr(below, name) == pytest.approx(getattr(at, name), rel=1e-7), name
        assert getattr(above, name) == pytest.approx(getattr(at, name), rel=1e-7), name


def test_pvt_table_rs_stays_between_zero_and_the_gor() -> None:
    # A steep first interval extrapolates to a negative Rs below the first row.
    steep = PVTTable(pressure=(5e6, 10e6), rs=(40.0, 100.0), bo=(1.15, 1.3), bubble_point=10e6)
    fluid = BlackOil(api=30.0, gas_sg=0.75, gor=100.0, pvt_table=steep)
    assert fluid.properties(1e6, 350.0).rs == 0.0
    # A producing GOR below the table's: Rs stops at the GOR, with a warning.
    with pytest.warns(RodliftWarning, match="PVT table gives Rs = 80 .* GOR is 50"):
        lean = BlackOil(api=30.0, gas_sg=0.75, gor=50.0, pvt_table=_TABLE)
    np.testing.assert_allclose(
        lean.properties(np.array([5e6, 8e6, 10e6, 20e6]), 350.0).rs, [40.0, 50.0, 50.0, 50.0]
    )
    # ... and above it: the table's Rs at its bubble point is kept, also with a warning.
    with pytest.warns(RodliftWarning, match="PVT table"):
        rich = BlackOil(api=30.0, gas_sg=0.75, gor=200.0, pvt_table=_TABLE)
    assert rich.properties(20e6, 350.0).rs == 80.0
    with pytest.warns(RodliftWarning, match="PVT table"):
        dead = BlackOil(api=30.0, gas_sg=0.75, gor=0.0, pvt_table=_TABLE)
    props = dead.properties(np.array([1e6, 20e6]), 350.0)
    assert np.all(np.asarray(props.rs) == 0.0)
    assert np.all(np.isfinite(np.asarray(props.bo)))
    # Within 1 % the table and the GOR agree: no warning (warnings are errors here).
    BlackOil(api=30.0, gas_sg=0.75, gor=80.5, pvt_table=_TABLE)


@st.composite
def _monotone_tables(draw: st.DrawFn) -> PVTTable:
    n = draw(st.integers(2, 6))
    steps = st.lists(st.floats(0.05, 1.0), min_size=n, max_size=n)
    pressure = np.cumsum(draw(steps)) * draw(st.floats(0.5e6, 10e6))
    rs = np.cumsum(draw(steps)) * draw(st.floats(0.1, 100.0)) - draw(st.floats(0.0, 5.0))
    bo = 1.0 + np.cumsum(draw(steps)) * draw(st.floats(0.01, 0.2))
    bubble_point = draw(st.floats(0.5, 1.5)) * float(pressure[-1])
    with warnings.catch_warnings():
        # With a bubble point below the last row, Bo rises above it: reported, and used.
        warnings.simplefilter("ignore", RodliftWarning)
        return PVTTable(
            pressure=tuple(pressure.tolist()),
            rs=tuple(np.maximum(rs, 0.0).tolist()),
            bo=tuple(bo.tolist()),
            bubble_point=bubble_point,
        )


def _bo_below_the_first_row(table: PVTTable, p: float) -> float:
    """Bo on the line through the first two rows, down to the pressure ``p``."""
    (p0, p1), (bo0, bo1) = table.pressure[:2], table.bo[:2]
    return bo0 + (bo1 - bo0) * min(p - p0, 0.0) / (p1 - p0)


@settings(max_examples=200, deadline=None)
@given(
    table=_monotone_tables(),
    gor=st.just(0.0) | st.floats(0.1, 500.0),
    p=st.floats(1.1e5, 1.0e8),
    t=st.floats(290.0, 420.0),
)
@example(  # a Bo of exactly zero at p, by which the slope of the table was divided
    table=PVTTable(
        pressure=(528_000.0, 594_000.0, 1_122_000.0, 1_650_000.0),
        rs=(1.0, 2.0, 3.0, 4.0),
        bo=(1.1875, 1.375, 1.5625, 1.75),
        bubble_point=1_650_000.0,
    ),
    gor=0.0,
    p=110_000.0,
    t=290.0,
)
@example(  # a Bo of −0.435 at p
    table=PVTTable(
        pressure=(500_000.0, 531_250.0), rs=(1.0, 2.0), bo=(1.125, 1.25), bubble_point=531_250.0
    ),
    gor=0.0,
    p=110_000.0,
    t=290.0,
)
def test_pvt_table_rs_is_bounded_property(table: PVTTable, gor: float, p: float, t: float) -> None:
    """0 ≤ Rs ≤ GOR at any pressure, and Rs does not change above the bubble point.

    A steep table extrapolated far below its first row has no oil left: refused.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)  # GOR mismatch, co range
        fluid = BlackOil(api=30.0, gas_sg=0.75, gor=gor, pvt_table=table)
        lowest = _bo_below_the_first_row(table, min(p, table.bubble_point))
        assume(lowest == 0.0 or abs(lowest) > 1e-9)  # not by the rounding of the line
        if lowest <= 0.0:
            with pytest.raises(CorrelationDomainError, match="PVT table, extrapolated beyond"):
                fluid.properties([p, table.bubble_point], t)
            return
        props = fluid.properties(p, t)
        at_pb = fluid.properties(table.bubble_point, t)
        top = fluid.properties(max(table.bubble_point, *table.pressure), t)
    assert 0.0 <= props.rs <= gor
    assert math.isfinite(props.bo)
    if p >= table.bubble_point:
        assert props.rs == at_pb.rs
        if p >= max(table.pressure):
            assert props.oil_compressibility >= 0.0
            assert props.bo <= top.bo  # compressed, never expanding with pressure
        else:
            # Up to the last row, the slope of the table: negative here, where Bo rises.
            row = int(np.searchsorted(table.pressure, p, side="right")) - 1
            row = min(max(row, 0), len(table.pressure) - 2)
            slope = (table.bo[row + 1] - table.bo[row]) / (
                table.pressure[row + 1] - table.pressure[row]
            )
            assert props.oil_compressibility == pytest.approx(-slope / props.bo, rel=1e-12)
    else:
        assert props.rs <= at_pb.rs
        assert math.isnan(props.oil_compressibility)


@pytest.mark.parametrize(
    "corr",
    [
        Correlations(),
        Correlations(solution_gor="glaso", oil_fvf="glaso", oil_compressibility="trube"),
        Correlations(dead_oil_viscosity="glaso", live_oil_viscosity="chew_connally",
                     undersaturated_oil_viscosity="beal"),
    ],
)  # fmt: skip
def test_black_oil_all_finite(corr: Correlations) -> None:
    fluid = BlackOil(api=30.0, gas_sg=0.75, gor=90.0, water_cut=0.2, correlations=corr)
    p = np.geomspace(1e6, 40e6, 25)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        props = fluid.properties(p, 360.0)
    for name in props.__slots__:
        if name == "oil_compressibility":
            continue
        assert np.all(np.isfinite(getattr(props, name))), name


def test_oil_density_temperature_correction_is_astm_d1250() -> None:
    """Crude-oil VCF of ASTM D1250-80 / API MPMS 11.1: exp[-a dT (1 + 0.8 a dT)]."""
    sg = 141.5 / (131.5 + 30.0)  # 30 °API
    alpha = 341.0957 / (sg * 999.016) ** 2
    vcf_100 = math.exp(-alpha * 40.0 * (1.0 + 0.8 * alpha * 40.0))
    out = _sg_at_temperature(np.array([sg, sg, sg]), np.array([60.0, 100.0, 20.0]))
    assert out[0] == sg
    assert out[1] == pytest.approx(sg * vcf_100, rel=1e-12)
    assert vcf_100 == pytest.approx(0.9821, abs=5e-4)
    assert out[2] > sg


def test_free_gas_gravity_material_balance_brill_beggs() -> None:
    """Brill & Beggs (1991) p. 2-29: 40 °API, γ_g 0.8, Rs 200 of 530 scf/STB -> γ_gf 0.666."""
    scf_stb = 0.178107607  # m³/m³ per scf/STB
    b = BlackOil(api=40.0, gas_sg=0.8, gor=530.0 * scf_stb)
    free, dissolved = b._gas_gravities(np.array([200.0 * scf_stb]), np.array([0.0]))
    assert float(free[0]) == pytest.approx(0.666, abs=0.002)
    assert float(dissolved[0]) > 0.8


def test_trube_reduced_compressibility_decreases_with_pressure() -> None:
    """Each Trube isotherm falls monotonically with reduced pressure (chart nodes)."""
    assert np.all(np.diff(oil._TRUBE_LOGPR) > 0)
    assert np.all(np.diff(oil._TRUBE_LOGCR, axis=1) < 0)


def test_trube_route_brill_beggs_example_2_2() -> None:
    """Brill & Beggs (1991) Example 2.2: γ_o,60 = 0.79, p_b,60 = 2150 psia -> T_pc = 860 °R
    and p_pc = 480 psia; at Tr = 0.767 and pr = 4.48 the book reads cr = 0.01 from the
    chart (one figure), so c_o = 2.08e-5 /psi at 2150 psia and 200 °F.

    The table reads 0.0097 there, which is 2.02e-5. By its own route rodlift gives
    1.92e-5, 8 % below the book: the book takes p_b at 60 °F from Lasater and rodlift,
    like Trube, from Standing (1,885 psia), so that Tr = 0.756.
    """
    tpc = oil._trube_tpc(np.array(0.79), np.array(2150.0))
    assert float(tpc) == pytest.approx(860.0, abs=3.0)
    chart = (oil._TRUBE_TR, oil._TRUBE_LOGPR, oil._TRUBE_LOGCR)
    cr = 10.0 ** float(interp2(0.767, np.log10(4.48), *chart))
    assert cr == pytest.approx(0.01, abs=5e-4)  # the book's reading, to its one figure
    assert cr == pytest.approx(0.00971, rel=2e-3)
    co = oil.oil_compressibility(
        u.psi_to_pa(2150.0),
        u.degf_to_k(200.0),
        30.0,
        0.8,
        u.scf_per_stb_to_m3_per_m3(530.0),
        method="trube",
    )
    assert u.per_pa_to_per_psi(co) == pytest.approx(2.08e-5, rel=0.09)
    assert u.per_pa_to_per_psi(co) == pytest.approx(1.92e-5, rel=2e-3)


def test_one_point_viscosity_matches_published_form_at_100f() -> None:
    """Puttagunta et al. as reproduced by Santos et al. (2021): from ν at 37.8 °C,
    log ν_T = B (559.67/(T + 459.67))^S − 0.86960, B = log ν + 0.86960,
    S = 0.28008 log ν + 1.8616 (T in °F)."""
    nu1 = 25.0  # cSt at 100 °F
    for t_f in (60.0, 150.0, 250.0):
        lg = math.log10(nu1)
        b, s = lg + 0.86960, 0.28008 * lg + 1.8616
        expected = 10.0 ** (b * (559.67 / (t_f + 459.67)) ** s - 0.86960)
        got = oil._singh_kinematic(
            np.array(nu1), np.array((100.0 - 32.0) / 1.8), np.array((t_f - 32.0) / 1.8)
        )
        assert float(got) == pytest.approx(expected, rel=2e-4)


def test_woelflin_emulsion_up_to_inversion_at_60_percent() -> None:
    """Woelflin's medium curve up to 60 % water (end of his data; Brill & Beggs 1991:
    inversion at 60-70 %), then a blend toward water that is continuous at the inversion."""
    mu_o, mu_w = 0.01, 0.0005
    assert liquid.liquid_viscosity(mu_o, mu_w, 0.5, method="woelflin") == pytest.approx(8.0 * mu_o)
    below = liquid.liquid_viscosity(mu_o, mu_w, 0.6 - 1e-9, method="woelflin")
    above = liquid.liquid_viscosity(mu_o, mu_w, 0.6 + 1e-9, method="woelflin")
    assert below == pytest.approx(15.0 * mu_o)
    assert above == pytest.approx(below, rel=1e-6)
    assert liquid.liquid_viscosity(mu_o, mu_w, 1.0, method="woelflin") == pytest.approx(mu_w)


# --------------------------------------------------------------------------- #
# Free and dissolved gas gravity (Brill & Mukherjee 1999, Eqs. B-30 to B-35)
# --------------------------------------------------------------------------- #
_GAS_FLUIDS = st.builds(
    lambda api, sg, gor, fw, rs_m, bo_m: BlackOil(
        api=api,
        gas_sg=sg,
        gor=float(u.scf_per_stb_to_m3_per_m3(gor)),
        water_cut=fw,
        correlations=Correlations(solution_gor=rs_m, oil_fvf=bo_m),
    ),
    api_st,
    gas_sg_st,
    st.floats(30.0, 1500.0),
    st.sampled_from([0.0, 0.3, 0.7]),
    st.sampled_from(get_args(oil.SolutionGORMethod)),
    st.sampled_from(get_args(oil.OilFVFMethod)),
)


@settings(max_examples=60, deadline=None)
@given(fluid=_GAS_FLUIDS, t_f=temperature_f)
def test_oil_properties_continuous_at_bubble_point(fluid: BlackOil, t_f: float) -> None:
    """Rs, Bo, oil density and dissolved-gas gravity have no jump at pb."""
    t = float(u.degf_to_k(t_f))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", CorrelationRangeWarning)
        pb = float(fluid.bubble_point(t))
        below = fluid.properties(pb * (1.0 - 1e-9), t)
        above = fluid.properties(pb * (1.0 + 1e-9), t)
    # Past the end of Lasater's chart the solution GOR cannot reach the producing GOR.
    assume(not any("end of the chart" in str(w.message) for w in caught))
    for name in ("rs", "bo", "oil_density", "dissolved_gas_sg"):
        assert getattr(below, name) == pytest.approx(getattr(above, name), rel=1e-6), name


@settings(max_examples=60, deadline=None)
@given(fluid=_GAS_FLUIDS, t_f=temperature_f, frac=st.floats(0.02, 0.999))
@example(
    fluid=BlackOil(
        api=44.0,
        gas_sg=1.125,
        gor=float(u.scf_per_stb_to_m3_per_m3(30.0)),
        water_cut=0.0,
        correlations=Correlations(solution_gor="glaso", oil_fvf="standing"),
    ),
    t_f=80.0,
    frac=0.021484375,
)  # 4,983 Pa: left out, not a failure
def test_gas_gravities_conserve_mass(fluid: BlackOil, t_f: float, frac: float) -> None:
    """Free + dissolved gas mass equals the produced gas mass (Eq. B-35), with
    γ_gd ≥ γ_gt (Eq. B-33) and γ_gt ≥ γ_gf ≥ 0.56 (Eq. B-34)."""
    t = float(u.degf_to_k(t_f))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        p = frac * float(fluid.bubble_point(t))
        # A light oil with little gas has a low bubble point, and a small fraction of it
        # is a pressure below 5 kPa, which rodlift takes for psi or bar and warns about.
        assume(p >= 5.0e3)
        props = fluid.properties(p, t)
    fw = fluid.water_cut
    fo = 1.0 - fw
    sgd, sgf = float(props.dissolved_gas_sg), float(props.free_gas_sg)
    dissolved = fo * float(props.rs) + fw * float(props.rw)
    total = fo * fluid.gor
    assert dissolved * sgd <= total * fluid.gas_sg * (1.0 + 1e-12)
    assert dissolved * sgd + (total - dissolved) * sgf == pytest.approx(
        total * fluid.gas_sg, rel=1e-9
    )
    assert sgd >= fluid.gas_sg * (1.0 - 1e-12)
    assert 0.56 * (1.0 - 1e-12) <= sgf <= fluid.gas_sg * (1.0 + 1e-12)


def test_oil_density_continuous_at_bubble_point_example() -> None:
    """Katz's γ_gd for 35 °API at Rs → Rp is ≈0.84, far above γ_gt = 0.65; without the
    material-balance limit the oil density jumped from 699.5 to 674.6 kg/m³ at pb."""
    fluid = BlackOil(api=35.0, gas_sg=0.65, gor=150.0)
    pb = float(fluid.bubble_point(350.0))
    below = fluid.properties(pb * (1.0 - 1e-9), 350.0)
    above = fluid.properties(pb * (1.0 + 1e-9), 350.0)
    assert float(oil.dissolved_gas_sg_katz(35.0, 150.0)) > 0.8
    assert below.oil_density == pytest.approx(above.oil_density, rel=1e-7)
    assert above.oil_density == pytest.approx(674.6, abs=0.05)
    assert below.dissolved_gas_sg == pytest.approx(0.65, rel=1e-6)


def test_lasater_beyond_its_chart_warns() -> None:
    # A heavy, gas-rich oil: gas mole fraction above the chart's last value (0.85).
    fluid = BlackOil(
        api=15.0, gas_sg=1.0, gor=float(u.scf_per_stb_to_m3_per_m3(1491.0)),
        correlations=Correlations(solution_gor="lasater", oil_fvf="standing"),
    )  # fmt: skip
    with pytest.warns(CorrelationRangeWarning, match="end of the chart"):
        fluid.bubble_point(300.0)
    inside = BlackOil(
        api=15.0, gas_sg=1.0, gor=float(u.scf_per_stb_to_m3_per_m3(300.0)),
        correlations=Correlations(solution_gor="lasater", oil_fvf="standing"),
    )  # fmt: skip
    with warnings.catch_warnings():
        warnings.simplefilter("error", CorrelationRangeWarning)
        inside.properties(np.array([1e6, 1e7, 8e7]), 330.0)  # no warning above pb
