"""Beggs & Brill with the revised flow-pattern map: the map against its published limits.

The limits are those of Brill & Beggs (1991), pp. 3-58 and 3-59, which Brill & Mukherjee
(1999) repeat as Eqs. 4.110 to 4.113 and the inequalities that follow them. The reported
regime is the horizontal flow pattern that selects the holdup equation, at any
inclination.
"""

from __future__ import annotations

import math

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from rodlift.flow import FlowRegime, FlowState
from rodlift.flow.correlations.beggs_brill import beggs_brill_palmer

G = 9.80665
D = 0.0759

SEGREGATED = FlowRegime.STRATIFIED
INTERMITTENT = FlowRegime.SLUG
DISTRIBUTED = FlowRegime.BUBBLE
TRANSITION = FlowRegime.TRANSITION


def _state(lam: float, fr: float, inclination: float = 0.0) -> FlowState:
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
        roughness=4.6e-5,
        inclination=inclination,
        pressure=5e6,
    )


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
