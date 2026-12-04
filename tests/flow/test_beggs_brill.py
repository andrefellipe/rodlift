"""Beggs & Brill: the flow-pattern map, the friction factor and the inclined holdup.

The limits of the map are those of Brill & Beggs (1991), pp. 3-58 and 3-59, which Brill &
Mukherjee (1999) repeat as Eqs. 4.110 to 4.113 and the inequalities that follow them. The
reported regime is the horizontal flow pattern that selects the holdup equation, at any
inclination.

The normalising friction factor is that of a smooth pipe in the original method (Brill &
Beggs 1991, Eq. 3.87) and the Moody factor of the pipe at its roughness with the
modifications of Payne et al. (Brill & Mukherjee 1999, p. 43).

The holdup of the inclined pipe is that of the horizontal pipe times the inclination
factor (Brill & Beggs 1991, Eqs. 3.80 to 3.84; Brill & Mukherjee 1999, Eqs. 4.114 to
4.119), with two limits: the horizontal holdup is not below the no-slip one, and C ≥ 0.
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Callable

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from rodlift.exceptions import CorrelationRangeWarning
from rodlift.flow import FlowRegime, FlowState, GradientResult, pressure_gradient
from rodlift.flow.correlations.beggs_brill import beggs_brill, beggs_brill_palmer
from rodlift.flow.friction import moody_friction_factor

G = 9.80665
D = 0.0759

SEGREGATED = FlowRegime.STRATIFIED
INTERMITTENT = FlowRegime.SLUG
DISTRIBUTED = FlowRegime.BUBBLE
TRANSITION = FlowRegime.TRANSITION


def _state(lam: float, fr: float, inclination: float = 0.0, roughness: float = 4.6e-5) -> FlowState:
    """A flow with the no-slip liquid fraction ``lam`` and the Froude number ``v_m²/(g d)``."""
    vm = math.sqrt(fr * G * D)
    return FlowState(
        vsl=lam * vm,
        vsg=(1.0 - lam) * vm,
        rho_l=850.0,
        rho_g=40.0,
        mu_l=3e-3,
        mu_g=1.5e-5,
        sigma=0.025,
        diameter=D,
        roughness=roughness,
        inclination=inclination,
        pressure=5e6,
    )


def _no_slip_reynolds(state: FlowState) -> float:
    """``ρ_n v_m d/μ_n`` with the no-slip density and viscosity of the mixture."""
    vm = state.vsl + state.vsg
    lam = state.vsl / vm
    rho_n = lam * state.rho_l + (1.0 - lam) * state.rho_g
    mu_n = lam * state.mu_l + (1.0 - lam) * state.mu_g
    return rho_n * vm * state.diameter / mu_n


def _smooth_pipe_factor(re: float) -> float:
    """Smooth-pipe curve of the original method (Brill & Beggs 1991, Eq. 3.87)."""
    return 1.0 / (2.0 * math.log10(re / (4.5223 * math.log10(re) - 3.8215))) ** 2


def _limits(lam: float) -> tuple[float, float, float, float]:
    """L1 to L4 of the revised map."""
    return (
        316.0 * lam**0.302,
        0.0009252 * lam**-2.4684,
        0.10 * lam**-1.4516,
        0.5 * lam**-6.738,
    )


def _published(lam: float, fr: float) -> set[FlowRegime]:
    """The patterns whose published inequalities hold (two of them on a few borders)."""
    l1, l2, l3, l4 = _limits(lam)
    found = set()
    if (lam < 0.01 and fr < l1) or (lam >= 0.01 and fr < l2):
        found.add(SEGREGATED)
    if lam >= 0.01 and l2 <= fr <= l3:
        found.add(TRANSITION)
    if (0.01 <= lam < 0.4 and l3 < fr <= l1) or (lam >= 0.4 and l3 < fr <= l4):
        found.add(INTERMITTENT)
    if (lam < 0.4 and fr >= l1) or (lam >= 0.4 and fr > l4):
        found.add(DISTRIBUTED)
    return found


def _horizontal_holdup(pattern: FlowRegime, lam: float, fr: float) -> float:
    """``a λ^b / Fr^c`` of one pattern, not below the no-slip holdup and not above 1."""
    a, b, c = {
        SEGREGATED: (0.98, 0.4846, 0.0868),
        INTERMITTENT: (0.845, 0.5351, 0.0173),
        DISTRIBUTED: (1.065, 0.5824, 0.0609),
    }[pattern]
    return min(max(a * float(lam**b) / float(fr**c), lam), 1.0)


def _log_uniform(low: float, high: float) -> st.SearchStrategy[float]:
    return st.floats(math.log(low), math.log(high)).map(math.exp)


NO_HOLDUP = "leaves no liquid holdup"


def _quiet(method: Callable[[FlowState], GradientResult], state: FlowState) -> GradientResult:
    """The gradient, without the warning of a descending flow left with no holdup."""
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", f".*{NO_HOLDUP}", CorrelationRangeWarning)
        return method(state)


# Points worked by hand from the four limits. At λ = 0.3: L1 = 220, L2 = 0.0181 and
# L3 = 0.574; at λ = 0.6: L2 = 0.00326, L3 = 0.210 and L4 = 15.6; at λ = 0.005: L1 = 63.8.
MAP_POINTS = [
    (0.005, 10.0, SEGREGATED),
    (0.005, 100.0, DISTRIBUTED),
    (0.05, 1.0, SEGREGATED),
    (0.3, 0.01, SEGREGATED),
    (0.3, 0.1, TRANSITION),
    (0.3, 5.0, INTERMITTENT),
    (0.3, 300.0, DISTRIBUTED),
    (0.6, 0.001, SEGREGATED),
    (0.6, 0.1, TRANSITION),
    (0.6, 10.0, INTERMITTENT),
    (0.6, 20.0, DISTRIBUTED),
]


@pytest.mark.parametrize(("lam", "fr", "pattern"), MAP_POINTS)
def test_revised_map_at_points_worked_by_hand(lam: float, fr: float, pattern: FlowRegime) -> None:
    assert beggs_brill_palmer(_state(lam, fr)).regime is pattern


@given(lam=_log_uniform(0.0011, 0.9989), fr=_log_uniform(1e-4, 1e3))
@settings(max_examples=500, deadline=None)
def test_revised_map_follows_the_published_inequalities(lam: float, fr: float) -> None:
    # The function works in field units: leave out the states that rounding could put on
    # the other side of a limit.
    assume(all(abs(fr / limit - 1.0) > 1e-9 for limit in _limits(lam)))
    assume(abs(lam / 0.01 - 1.0) > 1e-9 and abs(lam / 0.4 - 1.0) > 1e-9)
    published = _published(lam, fr)
    assert published, "the published inequalities leave no state without a pattern"
    assert beggs_brill_palmer(_state(lam, fr)).regime in published


@pytest.mark.parametrize("inclination", [0.0, math.pi / 6, math.pi / 2, -math.pi / 6])
@pytest.mark.parametrize(("lam", "fr"), [(0.16, 0.05), (0.3, 0.01), (0.6, 0.001), (0.9, 0.001)])
def test_slow_flow_with_much_liquid_is_segregated(
    lam: float, fr: float, inclination: float
) -> None:
    # Segregated flow is "λ ≥ 0.01 and Fr < L2", with no upper limit on λ. L2 is 0.1 at
    # λ = 0.15, so these are flows slower than Fr = 0.1: 0.27 m/s in this 75.9 mm tubing.
    assert fr < _limits(lam)[1] <= 0.1
    r = _quiet(beggs_brill_palmer, _state(lam, fr, inclination))
    assert r.regime is SEGREGATED
    if inclination == 0.0:
        assert r.holdup == pytest.approx(_horizontal_holdup(SEGREGATED, lam, fr), rel=1e-9)


@given(lam=_log_uniform(0.0101, 0.9989), below_l3=_log_uniform(1e-4, 1.0))
@settings(max_examples=300, deadline=None)
def test_horizontal_holdup_up_to_the_transition_limit(lam: float, below_l3: float) -> None:
    """Up to L3 the holdup is the segregated one, or lies between it and the intermittent."""
    _, l2, l3, _ = _limits(lam)
    fr = below_l3 * l3
    assume(abs(fr / l2 - 1.0) > 1e-9)
    holdup = beggs_brill_palmer(_state(lam, fr)).holdup
    segregated = _horizontal_holdup(SEGREGATED, lam, fr)
    intermittent = _horizontal_holdup(INTERMITTENT, lam, fr)
    if fr < l2:
        assert holdup == pytest.approx(segregated, rel=1e-9)
    else:
        a = (l3 - fr) / (l3 - l2)
        assert 0.0 <= a <= 1.0
        assert holdup == pytest.approx(a * segregated + (1.0 - a) * intermittent, rel=1e-6)
        low, high = sorted((segregated, intermittent))
        assert low * (1.0 - 1e-9) <= holdup <= high * (1.0 + 1e-9)


# --------------------------------------------------------------------------- #
# Normalising friction factor (#167)
# --------------------------------------------------------------------------- #
_INCLINATIONS = st.sampled_from([0.0, math.pi / 12, math.pi / 2, -math.pi / 12, -math.pi / 2])


@given(
    lam=_log_uniform(0.0011, 0.9989),
    fr=_log_uniform(1e-3, 1e3),
    relative_roughness=_log_uniform(1e-6, 0.04),
    inclination=_INCLINATIONS,
)
@settings(max_examples=300, deadline=None)
def test_payne_factor_is_the_moody_factor_of_the_pipe(
    lam: float, fr: float, relative_roughness: float, inclination: float
) -> None:
    """With the modifications of Payne et al. the roughness acts on the friction alone.

    Against the same flow in a pipe without roughness, the friction gradient is higher by
    the ratio of the two Moody factors at the no-slip Reynolds number, and the holdup and
    the elevation gradient are the same.
    """
    rough = _state(lam, fr, inclination, roughness=relative_roughness * D)
    smooth = _state(lam, fr, inclination, roughness=0.0)
    re = _no_slip_reynolds(rough)
    r, r0 = _quiet(beggs_brill_palmer, rough), _quiet(beggs_brill_palmer, smooth)
    ratio = moody_friction_factor(re, relative_roughness) / moody_friction_factor(re, 0.0)
    assert ratio >= 1.0
    assert r.friction == pytest.approx(r0.friction * ratio, rel=1e-9)
    assert r.holdup == r0.holdup
    assert r.elevation == r0.elevation
    assert r.regime == r0.regime


@given(
    lam=_log_uniform(0.0011, 0.9989),
    fr=_log_uniform(1e-3, 1e3),
    relative_roughness=_log_uniform(1e-6, 0.04),
    inclination=_INCLINATIONS,
)
@settings(max_examples=200, deadline=None)
def test_original_method_does_not_use_the_roughness(
    lam: float, fr: float, relative_roughness: float, inclination: float
) -> None:
    """Beggs & Brill (1973) take the factor of a smooth pipe, whatever the pipe."""
    rough = _state(lam, fr, inclination, roughness=relative_roughness * D)
    assert _quiet(beggs_brill, rough) == _quiet(beggs_brill, _state(lam, fr, inclination, 0.0))


@pytest.mark.parametrize("re_target", [5.0e3, 3.0e4, 3.0e5, 3.0e6])
def test_payne_factor_in_a_pipe_without_roughness(re_target: float) -> None:
    """Without roughness the two factors are two forms of the smooth-pipe curve.

    Colebrook's equation at zero roughness and the explicit equation of the original
    method agree within 0.6 % above the laminar limit, so in the horizontal pipe, where
    the holdup of the two methods can be the same, the friction gradients do too.
    """
    lam = 0.3
    vm = re_target * (lam * 3e-3 + (1.0 - lam) * 1.5e-5) / ((lam * 850.0 + (1.0 - lam) * 40.0) * D)
    state = _state(lam, vm**2 / (G * D), roughness=0.0)
    re = _no_slip_reynolds(state)
    assert re == pytest.approx(re_target, rel=1e-9)
    factors = moody_friction_factor(re, 0.0) / _smooth_pipe_factor(re)
    assert factors == pytest.approx(1.0, abs=0.006)
    modified, original = beggs_brill_palmer(state), beggs_brill(state)
    if modified.holdup == original.holdup:  # the two maps can choose different patterns
        assert modified.friction == pytest.approx(original.friction * factors, rel=1e-9)


@pytest.mark.parametrize(
    ("diameter", "velocity", "viscosity", "roughness", "original"),
    [
        (0.062, 0.5, 2e-3, 4.572e-5, 0.96),
        (0.100, 1.5, 1e-3, 4.572e-5, 0.88),
        (0.400, 2.0, 1e-3, 4.572e-5, 0.88),
        (0.062, 2.0, 1e-3, 1.5e-4, 0.68),
    ],
)
def test_payne_factor_meets_the_liquid_alone_in_a_rough_pipe(
    diameter: float, velocity: float, viscosity: float, roughness: float, original: float
) -> None:
    """As the gas vanishes the friction gradient becomes that of the liquid in the pipe.

    At a no-slip liquid fraction of 0.9989, just before single-phase flow takes over, the
    friction gradient with the factor of the pipe is within 2 % of that of the liquid
    alone (the friction ratio of the method is 1.02 there). With the factor of a smooth
    pipe it is 4 to 32 % below it in these steel pipes.
    """
    lam = 0.9989
    state = FlowState(
        vsl=lam * velocity,
        vsg=(1.0 - lam) * velocity,
        rho_l=850.0,
        rho_g=40.0,
        mu_l=viscosity,
        mu_g=1.5e-5,
        sigma=0.025,
        diameter=diameter,
        roughness=roughness,
        pressure=5e6,
    )
    re_liquid = 850.0 * velocity * diameter / viscosity
    liquid = (
        moody_friction_factor(re_liquid, roughness / diameter)
        * 850.0
        * velocity**2
        / (2.0 * diameter)
    )
    assert beggs_brill_palmer(state).friction / liquid == pytest.approx(1.01, abs=0.012)
    assert beggs_brill(state).friction / liquid == pytest.approx(original, abs=0.005)


# --------------------------------------------------------------------------- #
# Holdup of the inclined pipe (#173)
# --------------------------------------------------------------------------- #
_DOWNHILL = (4.70, -0.3692, 0.1244, -0.5056)
_UPHILL = {
    SEGREGATED: (0.011, -3.768, 3.539, -1.614),
    INTERMITTENT: (2.96, 0.305, -0.4473, 0.0978),
}
PALMER_UPHILL, PALMER_DOWNHILL = 0.924, 0.685


def _liquid_velocity_number(state: FlowState) -> float:
    """``N_Lv = v_sL (ρ_L/(g σ))^¼``, the form in consistent units of 1.938 v_sL (ρ_L/σ)^¼."""
    return float(state.vsl * (state.rho_l / (G * state.sigma)) ** 0.25)


def _inclination_factor(pattern: FlowRegime, state: FlowState, lam: float, fr: float) -> float:
    """``ψ = 1 + C [sin(1.8θ) − 0.333 sin³(1.8θ)]`` with ``C ≥ 0`` (Eqs. 3.82 and 3.84)."""
    theta = state.inclination
    if theta == 0.0 or (theta > 0.0 and pattern is DISTRIBUTED):
        return 1.0
    d, e, f, g = _DOWNHILL if theta < 0.0 else _UPHILL[pattern]
    n_lv = _liquid_velocity_number(state)
    c = (1.0 - lam) * math.log(d * float(lam**e) * float(n_lv**f) * float(fr**g))
    x = math.sin(1.8 * theta)
    return 1.0 + max(c, 0.0) * (x - 0.333 * x**3)


def _published_holdup(pattern: FlowRegime, state: FlowState, lam: float, fr: float) -> float:
    """``H_L(θ) = H_L(0) ψ`` of one pattern. Not negative: a holdup is a fraction."""
    psi = _inclination_factor(pattern, state, lam, fr)
    return max(_horizontal_holdup(pattern, lam, fr) * psi, 0.0)


def _original_pattern(lam: float, fr: float) -> FlowRegime:
    """The map of the original method (1973), which has no transition region."""
    x = math.log(lam)
    l1 = math.exp(-4.62 - 3.757 * x - 0.481 * x**2 - 0.0207 * x**3)
    l2 = math.exp(1.061 - 4.602 * x - 1.609 * x**2 - 0.179 * x**3 + 0.635e-3 * x**5)
    if fr < l1:
        return SEGREGATED
    return DISTRIBUTED if fr > l2 else INTERMITTENT


_DESCENT = st.floats(-90.0, -0.5).map(math.radians)
_RISE = st.floats(0.5, 90.0).map(math.radians)


@given(lam=_log_uniform(0.0011, 0.9989), fr=_log_uniform(1e-3, 1e3), inclination=_DESCENT)
@settings(max_examples=400, deadline=None)
def test_descending_holdup_of_the_original_method_is_the_published_one(
    lam: float, fr: float, inclination: float
) -> None:
    """``H_L(0) ψ`` with the downhill coefficients: below the horizontal holdup, with no
    limit at the no-slip holdup."""
    state = _state(lam, fr, inclination)
    pattern = _original_pattern(lam, fr)
    r = _quiet(beggs_brill, state)
    assert r.regime is pattern
    expected = _published_holdup(pattern, state, lam, fr)
    # The velocity number of the method has a rounded constant, 1.938.
    assert r.holdup == pytest.approx(expected, rel=2e-3, abs=2e-4)
    assert 0.0 <= r.holdup <= _horizontal_holdup(pattern, lam, fr) * (1.0 + 1e-12)


@given(lam=_log_uniform(0.0101, 0.9989), fr=_log_uniform(1e-3, 1e3), inclination=_DESCENT)
@settings(max_examples=400, deadline=None)
def test_descending_holdup_with_the_revised_map_and_the_factor_of_payne(
    lam: float, fr: float, inclination: float
) -> None:
    """0.685 times the published holdup; in the transition region, of the interpolation
    between the segregated and the intermittent holdups, each of them a fraction."""
    _, l2, l3, _ = _limits(lam)
    assume(all(abs(fr / limit - 1.0) > 1e-9 for limit in _limits(lam)))
    state = _state(lam, fr, inclination)
    r = _quiet(beggs_brill_palmer, state)
    if r.regime is TRANSITION:
        a = (l3 - fr) / (l3 - l2)
        expected = a * _published_holdup(SEGREGATED, state, lam, fr) + (
            1.0 - a
        ) * _published_holdup(INTERMITTENT, state, lam, fr)
    else:
        expected = _published_holdup(r.regime, state, lam, fr)
    assert r.holdup == pytest.approx(PALMER_DOWNHILL * expected, rel=2e-3, abs=2e-4)
    assert 0.0 <= r.holdup <= 1.0


@given(lam=_log_uniform(0.0011, 0.9989), fr=_log_uniform(1e-3, 1e3), inclination=_RISE)
@settings(max_examples=300, deadline=None)
def test_rising_holdup_is_not_below_the_no_slip_one(
    lam: float, fr: float, inclination: float
) -> None:
    """Uphill the inclination factor is at least 1, and Payne's factor stops at λ."""
    state = _state(lam, fr, inclination)
    for method in (beggs_brill, beggs_brill_palmer):
        r = method(state)  # no warning: the holdup of a rising pipe is never left at zero
        assert lam * (1.0 - 1e-12) <= r.holdup <= 1.0
    pattern = _original_pattern(lam, fr)
    expected = min(_published_holdup(pattern, state, lam, fr), 1.0)
    assert beggs_brill(state).holdup == pytest.approx(expected, rel=2e-3)
    assert expected >= _horizontal_holdup(pattern, lam, fr) * (1.0 - 1e-12)


def test_holdup_against_the_inclination_has_the_shape_of_the_tests_of_the_method() -> None:
    """Highest about 50° above the horizontal and lowest about 50° below it.

    Brill & Mukherjee (1999, Fig. 4.18 and the text beside it) show the holdup measured by
    Beggs & Brill against the angle for three of their tests: "a maximum at about +50°
    from horizontal and a minimum at approximately −50°", and, in the descending pipe,
    holdups below the no-slip one (about 0.05 and 0.09 at −50° for no-slip holdups of
    0.156 and 0.164).
    """
    lam, fr = 0.16, 12.0
    angles = range(-90, 91, 5)
    holdup = {deg: beggs_brill(_state(lam, fr, math.radians(deg))).holdup for deg in angles}
    assert min(holdup, key=holdup.__getitem__) == -50
    assert max(holdup, key=holdup.__getitem__) == 50
    assert 0.0 < holdup[-50] < lam < holdup[0] < holdup[50]
    assert holdup[-90] > holdup[-50]  # the vertical descent holds more than the steep one
    assert all(holdup[deg] < lam for deg in range(-75, -24, 5))


# (no-slip holdup, Froude number, inclination in degrees)
NO_HOLDUP_STATES = [
    (0.0164, 3.0, -30.0),
    (0.0164, 3.0, -50.0),
    (0.3, 0.5, -50.0),
    (0.6, 0.001, -30.0),
]


@pytest.mark.parametrize(("lam", "fr", "degrees"), NO_HOLDUP_STATES)
@pytest.mark.parametrize("method", [beggs_brill, beggs_brill_palmer])
def test_inclination_factor_that_leaves_no_holdup(
    method: Callable[[FlowState], GradientResult], lam: float, fr: float, degrees: float
) -> None:
    """With little liquid, or a slow flow, far from the horizontal: ψ ≤ 0.

    The formula leaves no liquid in the pipe. The holdup is zero, the hydrostatic term is
    that of the gas, and the friction factor is the normalising one, the limit of the
    ratio of the method as λ/H_L² grows without bound. The method says so.
    """
    state = _state(lam, fr, math.radians(degrees))
    pattern = _original_pattern(lam, fr) if method is beggs_brill else SEGREGATED
    assert _inclination_factor(pattern, state, lam, fr) <= 0.0
    with pytest.warns(CorrelationRangeWarning, match=NO_HOLDUP) as record:
        r = method(state)
    assert len(record) == 1
    assert record[0].filename == __file__
    assert r.holdup == 0.0
    assert r.elevation == pytest.approx(state.rho_g * G * math.sin(state.inclination), rel=1e-6)
    vm = state.vsl + state.vsg
    rho_n = lam * state.rho_l + (1.0 - lam) * state.rho_g
    re = _no_slip_reynolds(state)
    if method is beggs_brill:
        f_n = 64.0 / re if re < 2000.0 else _smooth_pipe_factor(re)
    else:
        f_n = float(moody_friction_factor(re, state.roughness / D))
    assert r.friction == pytest.approx(f_n * rho_n * vm**2 / (2.0 * D), rel=1e-4)
    assert math.isfinite(r.total)
    assert not r.critical_flow


@pytest.mark.parametrize("method", [beggs_brill, beggs_brill_palmer])
def test_gradient_is_continuous_where_the_holdup_vanishes(
    method: Callable[[FlowState], GradientResult],
) -> None:
    """Between −5° and −30° the holdup of this flow falls to zero: no jump there."""
    lam, fr = 0.0164, 3.0
    low, high = math.radians(-30.0), math.radians(-5.0)
    assert _quiet(method, _state(lam, fr, low)).holdup == 0.0
    assert method(_state(lam, fr, high)).holdup > 0.0
    for _ in range(200):
        middle = 0.5 * (low + high)
        if _quiet(method, _state(lam, fr, middle)).holdup > 0.0:
            high = middle
        else:
            low = middle
    with_liquid, without = method(_state(lam, fr, high)), _quiet(method, _state(lam, fr, low))
    assert 0.0 < with_liquid.holdup < 1e-9
    assert without.holdup == 0.0
    assert with_liquid.friction == pytest.approx(without.friction, rel=1e-3)
    assert with_liquid.elevation == pytest.approx(without.elevation, rel=1e-6)
    assert with_liquid.total == pytest.approx(without.total, rel=1e-3)


def test_no_holdup_is_said_through_pressure_gradient_in_one_text() -> None:
    """The text has no numbers of the state in it, so a traverse can say it once."""
    said = set()
    for lam, fr, degrees in NO_HOLDUP_STATES:
        with pytest.warns(CorrelationRangeWarning, match=NO_HOLDUP) as record:
            r = pressure_gradient(_state(lam, fr, math.radians(degrees)), method="beggs_brill")
        assert r.holdup == 0.0
        said |= {str(w.message) for w in record}
    assert len(said) == 1
