"""Behavioural tests for the Orkiszewski, Duns & Ros, Chierici and Aziz et al. methods."""

from __future__ import annotations

import dataclasses
import math
from typing import Any

import pytest

from rodlift.flow import FlowRegime, FlowState, GradientResult, get_correlation

NAMES = ["orkiszewski", "duns_ros", "chierici", "aziz_govier_fogarasi"]


_BASE = FlowState(
    vsl=1.0,
    vsg=1.0,
    rho_l=850.0,
    rho_g=40.0,
    mu_l=3e-3,
    mu_g=1.5e-5,
    sigma=0.025,
    diameter=0.0762,
    roughness=4.6e-5,
    pressure=5e6,
)


def _state(vsl: float, vsg: float, **kw: Any) -> FlowState:
    return dataclasses.replace(_BASE, vsl=vsl, vsg=vsg, **kw)


def _run(name: str, state: FlowState) -> GradientResult:
    return get_correlation(name)(state)


@pytest.mark.parametrize("name", NAMES)
def test_low_gas_rate_is_bubble_flow(name: str) -> None:
    s = _state(1.0, 0.05)
    r = _run(name, s)
    assert r.regime == FlowRegime.BUBBLE
    assert s.no_slip_holdup <= r.holdup <= 1.0
    if name == "chierici":  # Eq. 2: acceleration in every pattern
        assert 0.0 < r.acceleration < 1e-3 * r.total
    else:
        assert r.acceleration == 0.0
    assert r.friction > 0.0
    assert r.elevation == pytest.approx(
        (r.holdup * s.rho_l + (1 - r.holdup) * s.rho_g) * 9.80665, rel=1e-12
    )


@pytest.mark.parametrize("name", NAMES)
def test_intermediate_gas_rate_is_slug_flow(name: str) -> None:
    s = _state(0.5, 1.0)
    r = _run(name, s)
    assert r.regime == FlowRegime.SLUG
    assert 0.0 < r.holdup < 1.0
    if name != "orkiszewski":  # a negative distribution coefficient may go below no-slip
        assert r.holdup > s.no_slip_holdup
    if name == "chierici":
        assert 0.0 < r.acceleration < 1e-2 * r.total
    else:
        assert r.acceleration == 0.0


@pytest.mark.parametrize("name", NAMES)
def test_high_gas_rate_is_mist_flow_without_slip(name: str) -> None:
    s = _state(0.02, 40.0)
    r = _run(name, s)
    assert r.regime == FlowRegime.ANNULAR
    assert r.holdup == pytest.approx(s.no_slip_holdup, rel=1e-12)
    assert r.acceleration > 0.0
    assert r.friction > 0.0


def _bisect_regime_change(name: str, lo: float, hi: float, vsl: float) -> float:
    """Gas velocity at which the reported regime changes between lo and hi."""
    r_lo = _run(name, _state(vsl, lo)).regime
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if _run(name, _state(vsl, mid)).regime == r_lo:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


@pytest.mark.parametrize("name", NAMES)
def test_gradient_continuous_across_transition_boundaries(name: str) -> None:
    """Slug -> transition and transition -> mist boundaries do not jump."""
    vsl = 0.1
    grid = [0.5 * 1.02**k for k in range(320)]  # 0.5 ... ~280 m/s
    regimes = [_run(name, _state(vsl, v)).regime for v in grid]
    edges = [
        (grid[k], grid[k + 1])
        for k in range(len(grid) - 1)
        if regimes[k] != regimes[k + 1] and FlowRegime.TRANSITION in regimes[k : k + 2]
    ]
    assert len(edges) == 2
    for lo, hi in edges:
        v = _bisect_regime_change(name, lo, hi, vsl)
        below = _run(name, _state(vsl, v * (1 - 1e-9)))
        above = _run(name, _state(vsl, v * (1 + 1e-9)))
        assert below.regime != above.regime
        if name == "aziz_govier_fogarasi":
            # The authors' program adds the kinetic term in mist flow only.
            assert above.total - above.acceleration == pytest.approx(
                below.total - below.acceleration, rel=1e-5
            )
        else:
            assert above.total == pytest.approx(below.total, rel=1e-5)
        assert above.holdup == pytest.approx(below.holdup, abs=1e-5)


@pytest.mark.parametrize("name", NAMES)
def test_elevation_scales_with_inclination(name: str) -> None:
    s = _state(0.5, 2.0)
    vertical = _run(name, s)
    tilted = _run(name, dataclasses.replace(s, inclination=math.radians(60.0)))
    assert tilted.elevation == pytest.approx(vertical.elevation * math.sin(math.radians(60.0)))
    assert tilted.holdup == pytest.approx(vertical.holdup)


def test_chierici_bubble_flow_differs_from_orkiszewski_as_published() -> None:
    """Chierici et al. (1974): slip 24 cm/s (Orkiszewski 0.8 ft/s) and Eq. 2 acceleration."""
    s = _state(2.0, 0.1)
    a = _run("orkiszewski", s)
    b = _run("chierici", s)
    assert a.regime == b.regime == FlowRegime.BUBBLE
    assert b.holdup < a.holdup  # smaller slip: gas stays longer, so less liquid holdup
    assert b.acceleration > 0.0 == a.acceleration


def test_chierici_slug_holdup_from_bubble_rise_velocity() -> None:
    """H_L = 1 - v_sg/(v_m + v_b) implies 0 < v_b, i.e. H_L > no-slip holdup."""
    s = _state(1.0, 4.0)
    r = _run("chierici", s)
    assert r.regime == FlowRegime.SLUG
    vb = s.vsg / (1.0 - r.holdup) - s.vm
    # High liquid Reynolds number: v_b = 0.2 v_m + 0.35 sqrt(g d)  (Eq. 4.106 in
    # Brill & Mukherjee 1999, after Chierici et al.)
    assert vb == pytest.approx(0.2 * s.vm + 0.35 * math.sqrt(9.80665 * s.diameter), rel=0.02)


def test_duns_ros_small_diameter_number_has_no_bubble_flow() -> None:
    # N_d = 120.872 d[ft] sqrt(rho_l[lbm/ft3] / sigma[dyn/cm]) < 15.7
    s = _state(1.0, 0.05, diameter=0.0381, rho_l=750.0, sigma=0.07)
    assert _run("duns_ros", s).regime == FlowRegime.SLUG
    assert _run("duns_ros", dataclasses.replace(s, diameter=0.1)).regime == FlowRegime.BUBBLE


def test_orkiszewski_continuous_phase_changes_slug_gradient() -> None:
    oil = _state(0.5, 2.0, vso=0.4, vsw=0.1)
    water = _state(0.5, 2.0, vso=0.1, vsw=0.4)
    r_oil = _run("orkiszewski", oil)
    r_water = _run("orkiszewski", water)
    assert r_oil.regime == r_water.regime == FlowRegime.SLUG
    assert r_oil.total != pytest.approx(r_water.total, rel=1e-3)


def test_aziz_high_liquid_rate_has_no_transition_region() -> None:
    """For N_y >= 4 slug flow goes directly to mist at N_x = 26.5."""
    regimes = {_run("aziz_govier_fogarasi", _state(3.0, vsg)).regime for vsg in range(1, 60)}
    assert FlowRegime.TRANSITION not in regimes
    assert {FlowRegime.SLUG, FlowRegime.ANNULAR} <= regimes


# --------------------------------------------------------------------------- #
# Orkiszewski, modified (Brill & Mukherjee 1999, Eqs. 4.80-4.84)
# --------------------------------------------------------------------------- #
FT = 0.3048


def _slug_state(vm_fts: float, *, water: bool, rho_g: float = 40.0) -> FlowState:
    vm = vm_fts * FT
    vsl, vsg = 0.6 * vm, 0.4 * vm
    return _state(vsl, vsg, rho_g=rho_g, vso=0.0 if water else vsl, vsw=vsl if water else 0.0)


@pytest.mark.parametrize("water", [False, True])
def test_orkiszewski_modified_is_continuous_at_10_fts(water: bool) -> None:
    below = _run("orkiszewski_modified", _slug_state(10.0 - 1e-6, water=water))
    above = _run("orkiszewski_modified", _slug_state(10.0 + 1e-6, water=water))
    assert below.regime == above.regime == FlowRegime.SLUG
    assert above.total == pytest.approx(below.total, rel=1e-4)


@pytest.mark.parametrize("water", [False, True])
def test_orkiszewski_modified_density_not_below_no_slip(water: bool) -> None:
    for vm in (3.0, 8.0, 12.0, 25.0):
        s = _slug_state(vm, water=water)
        r = _run("orkiszewski_modified", s)
        if r.regime == FlowRegime.SLUG:
            assert r.holdup >= s.no_slip_holdup - 1e-12


def test_orkiszewski_modified_equals_original_when_no_modification_applies() -> None:
    """Below 10 ft/s with the slip density above the no-slip one, both methods agree."""
    s = _state(0.3, 0.5, rho_g=10.0, diameter=0.1524)
    a, b = _run("orkiszewski", s), _run("orkiszewski_modified", s)
    assert a.regime == FlowRegime.SLUG
    assert a.holdup > s.no_slip_holdup
    assert b.total == pytest.approx(a.total, rel=1e-12)
