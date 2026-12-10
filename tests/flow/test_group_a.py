"""Behaviour of the Poettmann & Carpenter family and Hagedorn & Brown correlations."""

from __future__ import annotations

import itertools
import math
import warnings
from dataclasses import replace
from typing import Any

import pytest

from rodlift import units as u
from rodlift.exceptions import CorrelationRangeWarning
from rodlift.flow import FlowRegime, FlowState, GradientResult, get_correlation
from rodlift.flow.correlations.hagedorn_brown import hagedorn_brown, hagedorn_brown_modified
from rodlift.flow.correlations.poettmann_carpenter import (
    baxendell_thomas,
    fancher_brown,
    poettmann_carpenter,
)

HOMOGENEOUS = [poettmann_carpenter, baxendell_thomas, fancher_brown]
LBM_FT_S = u.LBM / u.FT  # lbm/(ft s) -> kg/(m s)


_BASE = FlowState(
    vsl=0.5,
    vsg=1.0,
    rho_l=850.0,
    rho_g=50.0,
    mu_l=2.0e-3,
    mu_g=1.5e-5,
    sigma=0.025,
    diameter=0.0635,
    roughness=4.6e-5,
    pressure=5.0e6,
    gas_liquid_ratio=100.0,
)


def _state(**kw: Any) -> FlowState:
    return replace(_BASE, **kw)


def _with_dvrho(dvrho_field: float, **kw: Any) -> FlowState:
    """State whose mass-flux group d v rho_n equals ``dvrho_field`` lbm/(ft s)."""
    s = _state(**kw)
    scale = dvrho_field * LBM_FT_S / (s.diameter * s.vm * s.rho_ns)
    return replace(s, vsl=s.vsl * scale, vsg=s.vsg * scale)


def test_registered_names() -> None:
    assert get_correlation("poettmann_carpenter") is poettmann_carpenter
    assert get_correlation("baxendell_thomas") is baxendell_thomas
    assert get_correlation("fancher_brown") is fancher_brown
    assert get_correlation("hagedorn_brown") is hagedorn_brown
    assert get_correlation("hagedorn_brown_modified") is hagedorn_brown_modified


@pytest.mark.parametrize("func", HOMOGENEOUS)
def test_homogeneous_model(func) -> None:  # type: ignore[no-untyped-def]
    s = _with_dvrho(20.0)
    with warnings.catch_warnings():
        warnings.simplefilter("error", CorrelationRangeWarning)
        r = func(s)
    assert r.holdup == pytest.approx(s.no_slip_holdup)
    assert r.acceleration == 0.0
    assert r.regime is FlowRegime.UNKNOWN
    assert r.elevation == pytest.approx(s.rho_ns * 9.80665, rel=1e-12)
    assert r.friction > 0.0


@pytest.mark.parametrize("func", HOMOGENEOUS)
def test_out_of_chart_warns(func) -> None:  # type: ignore[no-untyped-def]
    with pytest.warns(CorrelationRangeWarning):
        func(_with_dvrho(500.0))


def test_horizontal_has_no_elevation() -> None:
    r = poettmann_carpenter(replace(_with_dvrho(20.0), inclination=0.0))
    assert r.elevation == pytest.approx(0.0, abs=1e-12)


def test_poettmann_carpenter_factor_decreases_with_mass_flux() -> None:
    def factor(dvrho: float) -> float:
        s = _with_dvrho(dvrho)
        r = poettmann_carpenter(s)
        return r.friction * s.diameter / (2.0 * s.rho_ns * s.vm**2)

    values = [factor(x) for x in (2.0, 3.0, 10.0, 30.0, 70.0)]
    assert all(a > b for a, b in itertools.pairwise(values))


def test_baxendell_thomas_composite_curve() -> None:
    """As printed (Brill & Beggs 1991, Figs 3.3-3.4): close to Poettmann & Carpenter at low
    rates, flattening to a constant factor above d v rho ~ 30."""
    for dvrho in (2.5, 5.0, 10.0, 20.0):
        s = _with_dvrho(dvrho)
        ratio = baxendell_thomas(s).friction / poettmann_carpenter(s).friction
        assert 0.78 < ratio < 1.05
    s = _with_dvrho(80.0)
    assert baxendell_thomas(s).friction > 1.5 * poettmann_carpenter(s).friction


def test_fancher_brown_glr_bands() -> None:
    s = _with_dvrho(10.0)
    to_si = u.scf_per_stb_to_m3_per_m3
    f = [
        fancher_brown(replace(s, gas_liquid_ratio=float(to_si(glr)))).friction
        for glr in (500.0, 2000.0, 4000.0)
    ]
    # Higher gas-liquid ratios have lower energy-loss factors on the published charts.
    assert f[0] > f[1] > f[2]


def test_fancher_brown_requires_glr() -> None:
    with pytest.raises(ValueError, match="gas_liquid_ratio"):
        fancher_brown(replace(_with_dvrho(10.0), gas_liquid_ratio=math.nan))


# --------------------------------------------------------------------------- #
# Hagedorn & Brown
# --------------------------------------------------------------------------- #
GRID = [
    _state(vsl=vsl, vsg=vsg, mu_l=mu, diameter=d)
    for vsl in (0.05, 0.3, 2.0)
    for vsg in (0.1, 1.0, 5.0, 20.0)
    for mu in (1.0e-3, 0.05)
    for d in (0.04, 0.1)
]


def _whatever_it_says(method: Any, s: FlowState) -> GradientResult:
    """The method without what it says of its charts (``tests/flow/test_chart_ends.py``)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        result: GradientResult = method(s)
    return result


@pytest.mark.parametrize("s", GRID)
def test_hagedorn_brown_bounds(s: FlowState) -> None:
    orig = _whatever_it_says(hagedorn_brown, s)
    mod = _whatever_it_says(hagedorn_brown_modified, s)
    assert 0.0 < orig.holdup <= 1.0
    assert s.no_slip_holdup <= mod.holdup <= 1.0
    assert orig.friction > 0.0
    assert mod.friction > 0.0
    assert orig.acceleration >= 0.0
    assert mod.acceleration >= 0.0
    assert orig.regime is FlowRegime.UNKNOWN
    assert mod.regime in (FlowRegime.BUBBLE, FlowRegime.UNKNOWN)


def test_original_holdup_can_fall_below_no_slip() -> None:
    below = [s for s in GRID if _whatever_it_says(hagedorn_brown, s).holdup < s.no_slip_holdup]
    assert len(below) == 9  # of the 48 flows of the grid
    for s in below:
        with pytest.warns(CorrelationRangeWarning, match="below the no-slip holdup") as said:
            hagedorn_brown(s)
        assert said[0].filename == __file__


def test_modified_bubble_flow() -> None:
    s = _state(vsl=1.0, vsg=0.05)
    r = hagedorn_brown_modified(s)
    assert r.regime is FlowRegime.BUBBLE
    assert r.acceleration == 0.0
    assert s.no_slip_holdup <= r.holdup < 1.0
    # Away from bubble flow, with H_L >= lambda, the two methods share the holdup, the
    # elevation and the friction. Their acceleration terms differ: E_k with the slip
    # density in the original (Brill & Mukherjee 1999, Eq. 4.9), with the no-slip density
    # in the modified method (Duns & Ros, Eq. 4.53; the fourth modification of p. 30).
    s2 = _state(vsl=0.3, vsg=5.0)
    a, b = hagedorn_brown(s2), hagedorn_brown_modified(s2)
    assert b.regime is FlowRegime.UNKNOWN
    assert a.holdup >= s2.no_slip_holdup
    assert (b.holdup, b.elevation, b.friction) == (a.holdup, a.elevation, a.friction)
    lam = s2.no_slip_holdup
    for r, density in (
        (a, s2.rho_l * a.holdup + s2.rho_g * (1.0 - a.holdup)),
        (b, s2.rho_l * lam + s2.rho_g * (1.0 - lam)),
    ):
        ek = density * (s2.vsl + s2.vsg) * s2.vsg / s2.pressure
        assert r.acceleration == pytest.approx((r.elevation + r.friction) * ek / (1.0 - ek))
    assert 0.0 < b.acceleration < a.acceleration


def test_hagedorn_brown_holdup_decreases_with_gas_rate() -> None:
    holdups = [
        _whatever_it_says(hagedorn_brown, _state(vsl=0.3, vsg=v)).holdup
        for v in (1.0, 3.0, 10.0, 30.0)
    ]
    assert all(a > b for a, b in itertools.pairwise(holdups))


def test_hagedorn_brown_single_phase() -> None:
    r = hagedorn_brown(_state(vsg=0.0))
    assert r.regime is FlowRegime.LIQUID
    assert r.holdup == 1.0
