"""Beggs & Brill: the revised flow-pattern map and the normalising friction factor.

The limits of the map are those of Brill & Beggs (1991), pp. 3-58 and 3-59, which Brill &
Mukherjee (1999) repeat as Eqs. 4.110 to 4.113 and the inequalities that follow them. The
reported regime is the horizontal flow pattern that selects the holdup equation, at any
inclination.

The normalising friction factor is that of a smooth pipe in the original method (Brill &
Beggs 1991, Eq. 3.87) and the Moody factor of the pipe at its roughness with the
modifications of Payne et al. (Brill & Mukherjee 1999, p. 43).
"""

from __future__ import annotations

import math

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from rodlift.flow import FlowRegime, FlowState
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
    r = beggs_brill_palmer(_state(lam, fr, inclination))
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
    r, r0 = beggs_brill_palmer(rough), beggs_brill_palmer(smooth)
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
    assert beggs_brill(_state(lam, fr, inclination, roughness=relative_roughness * D)) == (
        beggs_brill(_state(lam, fr, inclination, roughness=0.0))
    )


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
