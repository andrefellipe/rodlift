"""Behavioural tests: horizontal holdup correlations and the Dukler, Eaton,
Lockhart-Martinelli and Oliemans pressure-loss methods."""

from __future__ import annotations

import dataclasses
import itertools
import math
import warnings
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rodlift import units as u
from rodlift._interp import interp1, interp2
from rodlift.exceptions import CorrelationRangeWarning, InvalidInputError, RodliftWarning
from rodlift.flow import (
    CorrelationName,
    FlowRegime,
    FlowState,
    GradientResult,
    available_correlations,
    get_correlation,
    pressure_gradient,
    required_inputs,
    single_phase_gradient,
)
from rodlift.flow import holdup as hu
from rodlift.flow._field import RE_FIELD, to_field
from rodlift.flow.correlations import eaton as ea
from rodlift.flow.correlations import lockhart_martinelli as lm
from rodlift.flow.friction import moody_friction_factor

HORIZONTAL = (
    "dukler",
    "dukler_eaton",
    "dukler_hughmark",
    "dukler_minami",
    "eaton",
    "lockhart_martinelli",
    "oliemans",
)
WITH_ACCELERATION = HORIZONTAL[:5]
DUKLER_HOLDUP: dict[str, hu.HoldupMethod] = {
    "dukler": "dukler",
    "dukler_eaton": "eaton",
    "dukler_hughmark": "hughmark",
    "dukler_minami": "minami_brill",
    "eaton": "eaton",
}


def _state(vsl: float = 0.6, vsg: float = 3.0, p: float = 2.0e6, **kw: float) -> FlowState:
    rho_g = 18.0 * p / 2.0e6
    base = {
        "vsl": vsl,
        "vsg": vsg,
        "rho_l": 850.0,
        "rho_g": rho_g,
        "mu_l": 3e-3,
        "mu_g": 1.5e-5,
        "sigma": 0.025,
        "diameter": 0.1016,
        "roughness": 4.57e-5,
        "inclination": 0.0,
        "pressure": p,
    }
    base.update(kw)
    return FlowState(**base)  # type: ignore[arg-type]


def _segment(mid: FlowState, dp: float = 2.0e4, length: float = 100.0) -> FlowState:
    """Mid state with ends at p ± dp/2 (isothermal ideal-gas expansion)."""

    def end(sign: float) -> FlowState:
        r = (mid.pressure + sign * dp / 2.0) / mid.pressure
        return dataclasses.replace(
            mid, pressure=mid.pressure * r, vsg=mid.vsg / r, rho_g=mid.rho_g * r
        )

    return dataclasses.replace(mid, upstream=end(1.0), downstream=end(-1.0), segment_length=length)


# --------------------------------------------------------------------------- #
# Holdup module
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("method", hu.HOLDUP_METHODS)
@pytest.mark.parametrize(("vsl", "vsg"), [(0.05, 10.0), (0.6, 3.0), (3.0, 0.5), (0.1, 30.0)])
def test_holdup_is_a_fraction(method: hu.HoldupMethod, vsl: float, vsg: float) -> None:
    s = _state(vsl, vsg)
    h = hu.liquid_holdup(s, method=method)
    assert 0.0 < h <= 1.0
    assert h == getattr(hu, method)(s)


@pytest.mark.parametrize("method", hu.HOLDUP_METHODS)
def test_holdup_single_phase_limits(method: hu.HoldupMethod) -> None:
    assert hu.liquid_holdup(_state(vsg=0.0), method=method) == 1.0
    assert hu.liquid_holdup(_state(vsl=0.0), method=method) == 0.0


def test_unknown_holdup_method() -> None:
    with pytest.raises(ValueError, match="unknown holdup method"):
        hu.liquid_holdup(_state(), method="nope")  # type: ignore[arg-type]


@pytest.mark.parametrize("method", ["hughmark", "eaton", "dukler", "minami_brill", "chawla"])
def test_holdup_increases_with_liquid_rate(method: hu.HoldupMethod) -> None:
    values = [hu.liquid_holdup(_state(vsl=v), method=method) for v in (0.1, 0.3, 1.0, 3.0)]
    assert values == sorted(values)
    assert values[0] < values[-1]


def test_hughmark_solves_its_implicit_equation() -> None:
    s = _state(0.3, 5.0)
    f = to_field(s)
    h = hu.hughmark(s)
    mu = f.mu_l * h + f.mu_g * (1.0 - h)
    re = RE_FIELD * f.rho_ns * f.vm * f.d / mu
    z = re ** (1 / 6) * f.froude**0.125 / f.lam**0.25
    assert h == pytest.approx(1.0 - hu._hughmark_k(z) * (1.0 - f.lam), abs=1e-12)
    assert h > f.lam  # slip: liquid accumulates


def test_hughmark_k_fit_matches_published_curve() -> None:
    # Points read from Hughmark's K(Z) curve.
    for z, k in [(2.0, 0.325), (5.0, 0.675), (10.0, 0.78), (70.0, 0.93)]:
        assert hu._hughmark_k(z) == pytest.approx(k, abs=0.01)
    assert hu._hughmark_k(0.1) == hu._hughmark_k(1.0)
    assert hu._hughmark_k(500.0) == hu._hughmark_k(100.0)


def test_beggs_brill_distributed_holdup() -> None:
    s = _state(2.0, 4.0)
    f = to_field(s)
    expected = 1.065 * f.lam**0.5824 / f.froude**0.0609
    assert hu.beggs_brill(s) == pytest.approx(max(expected, f.lam), rel=1e-14)
    # very high Froude number: never below the no-slip holdup
    fast = _state(0.5, 60.0, diameter=0.0254)
    assert hu.beggs_brill(fast) >= fast.no_slip_holdup


def test_minami_brill_equation_and_eaton_group() -> None:
    s = _state()
    z = hu._eaton_abscissa(to_field(s))
    assert hu.minami_brill(s) == pytest.approx(
        1.0 - math.exp(-(((math.log(z) + 9.21) / 8.7115) ** 4.3374)), rel=1e-14
    )
    # Eaton group limited to [0.001, 10], and the end points of the chart
    little_liquid, little_gas = _state(vsl=1e-4, vsg=50.0), _state(vsl=20.0, vsg=1e-3)
    with pytest.warns(CorrelationRangeWarning, match="starts at an abscissa of 0.001"):
        assert hu._eaton_abscissa(to_field(little_liquid)) == 0.001
    with pytest.warns(CorrelationRangeWarning, match="starts at an abscissa of 0.001"):
        assert hu.eaton(little_liquid) == pytest.approx(0.0091)
    with pytest.warns(CorrelationRangeWarning, match="ends at an abscissa of 10"):
        assert hu._eaton_abscissa(to_field(little_gas)) == 10.0
    with pytest.warns(CorrelationRangeWarning, match="ends at an abscissa of 10"):
        assert hu.eaton(little_gas) == pytest.approx(0.9682)


def test_minami_brill_goes_on_to_a_full_pipe() -> None:
    """The equation "for any horizontal pipeline (0 < yL < 1.0)" (Minami & Brill 1987; #165).

    It was held at the end of Eaton's chart, a group of 10, where it gives 0.965
    however little gas flows.
    """
    s = _state(vsl=2.0, vsg=0.002)
    z = hu._eaton_group(to_field(s))
    assert z > 100.0
    with pytest.warns(CorrelationRangeWarning, match="ends at an abscissa of 10"):
        assert hu._eaton_abscissa(to_field(s)) == 10.0
    expected = 1.0 - math.exp(-(((math.log(z) + 9.21) / 8.7115) ** 4.3374))
    with pytest.warns(CorrelationRangeWarning, match="below the gas velocity numbers"):
        holdup = hu.minami_brill(s)
    assert holdup == pytest.approx(expected, rel=1e-14)
    assert 0.9999 < holdup < 1.0
    at_the_end_of_the_chart = 1.0 - math.exp(-(((math.log(10.0) + 9.21) / 8.7115) ** 4.3374))
    assert at_the_end_of_the_chart == pytest.approx(0.965, abs=5e-4)
    # The start of the chart still bounds the group: the equation needs ln Z > -9.21.
    assert hu._eaton_group(to_field(_state(vsl=1e-4, vsg=50.0))) == 0.001


_SLOW_GAS = "ignore:Minami & Brill holdup below:rodlift.exceptions.CorrelationRangeWarning"


def test_minami_brill_warns_below_the_gas_velocities_of_its_data() -> None:
    """Gas velocity numbers of the data: 1.85 to 152.32 (Minami & Brill 1987; #218).

    The number that comes out is that of the equation, on both sides of the limit.
    """
    slow, fast = _state(vsl=0.5, vsg=0.1), _state(vsl=0.5, vsg=2.0)
    assert to_field(slow).n_gv < 1.85 < to_field(fast).n_gv
    with pytest.warns(CorrelationRangeWarning, match="below the gas velocity numbers") as caught:
        below = hu.minami_brill(slow)
    assert len(caught) == 1
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        above = hu.minami_brill(fast)
    for state, holdup in ((slow, below), (fast, above)):
        z = hu._eaton_group(to_field(state))
        expected = 1.0 - math.exp(-(((math.log(z) + 9.21) / 8.7115) ** 4.3374))
        assert holdup == pytest.approx(expected, rel=1e-14)


@settings(max_examples=300, deadline=None)
@given(
    vsl=st.floats(math.log(1e-3), math.log(10.0)).map(math.exp),
    vsg=st.floats(math.log(1e-4), math.log(50.0)).map(math.exp),
    p=st.floats(math.log(2e5), math.log(2e7)).map(math.exp),
)
def test_minami_brill_warns_only_below_the_gas_velocities_of_its_data(
    vsl: float, vsg: float, p: float
) -> None:
    state = _state(vsl, vsg, p)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        hu.minami_brill(state)
    said = [w for w in caught if "below the gas velocity numbers" in str(w.message)]
    assert len(said) == (1 if to_field(state).n_gv < 1.85 else 0)
    assert all(w.category is CorrelationRangeWarning for w in said)


def test_dukler_minami_warns_where_its_friction_leaves_that_of_the_liquid() -> None:
    """The flow of #218: next to the liquid end, 5.6 times the friction of the liquid.

    The holdup of Minami & Brill is within 2.4e-8 of 1 there, where the gas is 0.11 % of
    the flow, and Dukler's density divides by what is left for the gas.
    """

    def flow(vsl: float, vsg: float) -> FlowState:
        return FlowState(
            vsl=vsl, vsg=vsg, rho_l=850.0, rho_g=160.0, mu_l=2e-3, mu_g=1.3e-5, sigma=0.025,
            diameter=0.2, roughness=4.6e-5, inclination=0.0, pressure=5.0e6,
            temperature=330.0, gas_sg=0.7, z=0.9, gas_liquid_ratio=100.0,
            liquid_sg_standard=0.85,
        )  # fmt: skip

    liquid = single_phase_gradient(flow(0.03, 0.0)).friction
    with pytest.warns(CorrelationRangeWarning, match="below the gas velocity numbers"):
        two_phase = pressure_gradient(flow(0.03 * 0.9989, 0.03 * 0.0011), method="dukler_minami")
    assert two_phase.friction / liquid == pytest.approx(5.6, abs=0.05)
    assert 1.0 - two_phase.holdup == pytest.approx(2.4e-8, rel=0.05)


@pytest.mark.filterwarnings(_SLOW_GAS)
@settings(max_examples=300, deadline=None)
@given(
    vsl=st.floats(math.log(1e-3), math.log(10.0)).map(math.exp),
    vsg=st.floats(math.log(1e-4), math.log(50.0)).map(math.exp),
    less=st.floats(0.05, 0.95),
    p=st.floats(math.log(2e5), math.log(2e7)).map(math.exp),
)
def test_minami_brill_holdup_rises_as_the_gas_falls(
    vsl: float, vsg: float, less: float, p: float
) -> None:
    """From the start of Eaton's chart to a full pipe, without a step at its end."""
    more_gas, less_gas = (
        hu.minami_brill(_state(vsl, vsg, p)),
        hu.minami_brill(_state(vsl, vsg * less, p)),
    )
    assert 0.0 < more_gas <= less_gas <= 1.0
    with pytest.warns(CorrelationRangeWarning, match="ends at an abscissa of 10"):
        assert hu.eaton(_state(vsl=20.0, vsg=1e-3)) == pytest.approx(0.9682)


# The holdup chart of Dukler's method, [BrillBeggs1991] Fig. 4.4: some of its points.
DUKLER_CHART: dict[float, dict[float, float]] = {  # no-slip fraction: Reynolds number, holdup
    0.003: {5e3: 0.073, 1e4: 0.053, 2.5e4: 0.033, 5e4: 0.019, 1e5: 0.011, 2e5: 0.0054},
    0.01: {1e2: 0.57, 5e2: 0.355, 1e3: 0.28, 2.5e3: 0.21, 1e5: 0.034, 2e5: 0.017},
    0.05: {1e3: 0.4, 2.5e3: 0.32, 5e3: 0.3, 1e4: 0.265, 2.5e4: 0.21, 5e4: 0.16},
}
DUKLER_LAST_CURVE = {0.003: 0.0031, 0.01: 0.01, 0.05: 0.052}  # an infinite Reynolds number


def _dukler_slip_density(rho_l: float, rho_g: float, fraction: float, holdup: float) -> float:
    """The density of the Reynolds number of the chart."""
    return rho_l * fraction**2 / holdup + rho_g * (1.0 - fraction) ** 2 / (1.0 - holdup)


def _dukler_flow(reynolds: float, fraction: float, holdup: float) -> FlowState:
    """A flow that has this Reynolds number where its holdup is this one."""
    velocity, d, rho_l, rho_g = 5.0, 0.1, 850.0, 18.0
    mu = d * velocity * _dukler_slip_density(rho_l, rho_g, fraction, holdup) / reynolds
    return _state(
        velocity * fraction, velocity * (1.0 - fraction), rho_l=rho_l, rho_g=rho_g, diameter=d,
        mu_l=mu, mu_g=mu,
    )  # fmt: skip


@pytest.mark.parametrize("fraction", DUKLER_CHART)
def test_dukler_holdup_is_that_of_the_chart_on_its_curves(fraction: float) -> None:
    for reynolds, holdup in DUKLER_CHART[fraction].items():
        found = hu.dukler(_dukler_flow(reynolds, fraction, holdup))
        assert found == pytest.approx(holdup, rel=1e-6), reynolds


@pytest.mark.parametrize("fraction", DUKLER_CHART)
def test_dukler_chart_is_read_in_the_logarithm_of_the_reynolds_number(fraction: float) -> None:
    """Half way between two curves on a logarithmic scale the holdup is their geometric
    mean. From the curve of 200,000 to that of infinity the scale is the inverse of the
    Reynolds number, on which 400,000 is half way."""
    points = list(DUKLER_CHART[fraction].items())
    for (re0, h0), (re1, h1) in itertools.pairwise(points):
        if (re0, re1) == (2.5e3, 1e5):
            continue  # not neighbours on the chart
        holdup = math.sqrt(h0 * h1)
        found = hu.dukler(_dukler_flow(math.sqrt(re0 * re1), fraction, holdup))
        assert found == pytest.approx(holdup, rel=1e-6), (re0, re1)
    if 2e5 in DUKLER_CHART[fraction]:
        holdup = math.sqrt(DUKLER_CHART[fraction][2e5] * DUKLER_LAST_CURVE[fraction])
        found = hu.dukler(_dukler_flow(4e5, fraction, holdup))
        assert found == pytest.approx(holdup, rel=1e-6)


def _dukler_reading(reynolds: float, fraction: float) -> float:
    """The chart as the method says that it reads it, written again, for a flow on it."""
    log_fraction = math.log10(fraction)
    curves = [np.interp(log_fraction, hu._DK_LOG_LAM, curve) for curve in hu._DK_LOG_HL]
    if reynolds >= 2e5:
        return float(10.0 ** (curves[-1] + (curves[-2] - curves[-1]) * 2e5 / reynolds))
    return float(10.0 ** np.interp(math.log(reynolds), np.log(hu._DK_RE), curves[:-1]))


def _log_uniform(lo: float, hi: float) -> st.SearchStrategy[float]:
    return st.floats(math.log(lo), math.log(hi)).map(math.exp)


@settings(max_examples=200, deadline=None)
@given(
    fraction=_log_uniform(0.001, 0.999),
    velocity=_log_uniform(0.05, 50.0),
    rho_g=_log_uniform(0.2, 300.0),
    mu_l=_log_uniform(2e-4, 0.5),
    d=_log_uniform(0.025, 1.2),
)
def test_dukler_holdup_solves_its_equation_and_no_other_does(
    fraction: float, velocity: float, rho_g: float, mu_l: float, d: float
) -> None:
    """The chart at the Reynolds number of the holdup gives the holdup back, and there is
    one holdup for which it does, with any gas heavier than 1.2e-4 of the liquid."""
    s = _state(velocity * fraction, velocity * (1.0 - fraction), rho_g=rho_g, mu_l=mu_l, diameter=d)

    lam = s.no_slip_holdup
    mu = lam * s.mu_l + (1.0 - lam) * s.mu_g

    def excess(holdup: float) -> float:
        reynolds = d * s.vm * _dukler_slip_density(s.rho_l, s.rho_g, lam, holdup) / mu
        if reynolds < 100.0:
            return math.nan  # off the chart
        return math.log(_dukler_reading(reynolds, lam) / holdup)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        holdup = hu.dukler(s)
    found = excess(holdup)
    assert math.isnan(found) or found == pytest.approx(0.0, abs=2e-6)
    tried = [excess(h) for h in np.geomspace(lam, 1.0, 201)[:-1]]
    signs = [value > 0.0 for value in tried if not math.isnan(value) and value != 0.0]
    assert signs == sorted(signs, reverse=True)  # above zero, then below it


@pytest.mark.parametrize("vsg", [1e-15, 2e-16, 1e-16, 1e-300])
def test_dukler_holdup_of_a_pipe_without_gas_to_round_off(vsg: float) -> None:
    """The holdup rounds to 1 before the no-slip one does, and the density of the gas over
    its holdup has no value there."""
    assert hu.dukler(_state(1.0, vsg)) == pytest.approx(1.0, abs=1e-14)
    assert hu.dukler(_state(1.0, 2e-16)) == 1.0


def test_dukler_chart_nowhere_rises_with_the_reynolds_number() -> None:
    """So that the holdup is between those of an infinite Reynolds number and of a fluid at
    rest, also where the chart is extended."""
    reynolds = [0.0, *np.geomspace(1.0, 1e12, 241), math.inf]
    for fraction in np.geomspace(1e-9, 1.0, 181):
        curves = [float(interp1(math.log10(fraction), hu._DK_LOG_LAM, c)) for c in hu._DK_LOG_HL]
        read = [hu._dukler_chart(float(re), curves) for re in reynolds]
        assert np.max(np.diff(read)) <= 1e-12, fraction


def _dukler_slopes(fraction: float) -> list[tuple[float, float]]:
    """-d ln H / d ln Re between two curves and the next, and the lower of the holdups."""
    re = [*hu._DK_RE[:-1]]
    h = [_dukler_reading(x, fraction) for x in hu._DK_RE]
    return [
        (math.log(h[i] / h[i + 1]) / math.log(hu._DK_RE[i + 1] / x), h[i + 1])
        for i, x in enumerate(re)
    ]


def test_dukler_chart_has_one_holdup_for_a_flow_unless_its_gas_is_very_light() -> None:
    """The density of the Reynolds number has a term of the liquid, ∝ 1/H, and one of the
    gas. Two holdups can solve the equation where the slope of the chart is above the
    inverse of the share of the liquid's term, which takes a slope above 1. The chart has
    one between its curves of 100,000 and 200,000 only, and there by 3 %: a gas of 1.2e-4
    of the density of the liquid is enough to keep the share below."""
    steepest, density_ratio = 0.0, 0.0
    for fraction in np.geomspace(0.001, 0.99, 1001):
        slopes = _dukler_slopes(float(fraction))
        assert max(slope for slope, _ in slopes[:-1]) < 0.901
        slope, lowest = slopes[-1]
        steepest = max(steepest, slope)
        limit = (slope - 1.0) * fraction**2 * (1.0 - lowest) / (lowest * (1.0 - fraction) ** 2)
        density_ratio = max(density_ratio, limit)
        # From 200,000 to infinity the slope falls from this one to zero.
        assert math.log(lowest / _dukler_reading(math.inf, float(fraction))) < 0.65
    assert steepest == pytest.approx(1.032, abs=0.001)
    assert density_ratio == pytest.approx(1.22e-4, rel=0.01)


def test_dukler_gives_one_of_three_holdups_for_a_gas_that_is_lighter_still() -> None:
    velocity, fraction, d = 14.411, 0.007, 0.1  # a gas of 0.0085 kg/m³
    s = _state(
        velocity * fraction, velocity * (1.0 - fraction), 101325.0, rho_g=0.0085, mu_l=1e-3,
        mu_g=1.8e-5, diameter=d,
    )  # fmt: skip
    mu = fraction * s.mu_l + (1.0 - fraction) * s.mu_g

    def excess(holdup: float) -> float:
        rho_k = _dukler_slip_density(s.rho_l, s.rho_g, fraction, holdup)
        return math.log(_dukler_reading(d * velocity * rho_k / mu, fraction) / holdup)

    signs = [excess(h) > 0.0 for h in (0.0110, 0.0140, 0.0200, 0.0300)]
    assert signs == [True, False, True, False]  # three changes of sign
    assert excess(hu.dukler(s)) == pytest.approx(0.0, abs=1e-5)


@pytest.mark.parametrize(
    ("rho_g", "largest", "rises"), [(0.8, 0.020, False), (1.2, 0.010, False), (3.0, 0.005, True),
                                    (20.0, 0.006, True)]
)  # fmt: skip
def test_dukler_has_no_step_along_the_liquid_rate(
    rho_g: float, largest: float, rises: bool
) -> None:
    """Water with a gas at 8 m/s in a level pipe of 100 mm (#530), the liquid rates 0.5 %
    apart. Read in the Reynolds number itself, the chart had three holdups for some of these
    flows, and the one returned stepped by 24 % with 1.2 kg/m³.

    With a light gas the holdup falls over a part of the rates, which is in the chart: more
    liquid takes the flow to a curve of a higher Reynolds number."""
    states = [
        _state(
            float(vsl), 8.0, 101325.0, rho_l=998.0, rho_g=rho_g, mu_l=1e-3, mu_g=1.8e-5,
            sigma=0.072, diameter=0.1, roughness=4.6e-5,
        )
        for vsl in np.geomspace(0.02, 0.5, 651)
    ]  # fmt: skip
    holdup = np.diff(np.log([hu.dukler(s) for s in states]))
    assert np.max(np.abs(holdup)) < largest
    assert bool(np.all(holdup > 0.0)) is rises
    friction = np.diff(np.log([pressure_gradient(s, method="dukler").friction for s in states]))
    assert 0.0 < np.min(friction) < np.max(friction) < 0.022


@pytest.mark.stored_output
def test_dukler_holdup_with_a_light_gas_is_that_of_the_scope_page() -> None:
    """docs/scope.md, *Dukler's holdup with a light gas*."""
    fluid = {"rho_l": 998.0, "rho_g": 1.2, "mu_l": 1e-3, "mu_g": 1.8e-5, "sigma": 0.072}
    found = [
        hu.dukler(_state(vsl, 8.0, 101325.0, diameter=0.1, **fluid)) for vsl in (0.05, 0.077, 0.1)
    ]
    assert found == pytest.approx([0.0223, 0.0162, 0.0185], abs=6e-5)


def test_dukler_curves_are_where_the_reading_of_the_chart_puts_them() -> None:
    """The evidence for the reading (docs/verification.md, *Modelling choices*).

    Each of the nine curves that have two neighbours is left out and read from them, at the
    ten fractions of the chart below 1. Until 1.1 rodlift read the chart in the Reynolds
    number itself, with the curve of an infinite one at 10⁷."""
    curves = np.log(hu._DK_HL[:, :-1])
    re = np.array(hu._DK_RE)

    def left_out(scale: np.ndarray, last: float) -> np.ndarray:
        off = []
        for i in range(1, len(re)):
            t = (scale[i] - scale[i - 1]) / (scale[i + 1] - scale[i - 1]) if i < 9 else last
            read = curves[i - 1] + t * (curves[i + 1] - curves[i - 1])
            off.append(np.abs(np.expm1(read - curves[i])))
        return np.array(off)

    now = left_out(np.log(re), last=0.5)  # 1/Re: 200,000 is half way from 100,000 to infinity
    before = left_out(re, last=(re[9] - re[8]) / (1e7 - re[8]))
    assert np.mean(now) == pytest.approx(0.0505, abs=5e-4)
    assert np.max(now) == pytest.approx(0.148, abs=1e-3)
    assert np.mean(before) == pytest.approx(0.203, abs=1e-3)
    assert np.max(before) == pytest.approx(1.02, abs=0.01)
    assert np.all(np.mean(now, axis=1) < np.mean(before, axis=1))


def test_lockhart_martinelli_holdup_curve() -> None:
    # Large X (liquid-dominated) -> high holdup; small X -> low holdup.
    lo = hu.lockhart_martinelli(_state(0.05, 30.0))
    hi = hu.lockhart_martinelli(_state(3.0, 0.3))
    assert lo < 0.1 < 0.5 < hi <= 1.0


# --------------------------------------------------------------------------- #
# Pressure-loss methods
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("name", HORIZONTAL)
def test_horizontal_methods_basic(name: str) -> None:
    func = get_correlation(name)
    r = func(_segment(_state()))
    assert r.friction > 0.0
    assert r.elevation == 0.0
    assert r.regime == FlowRegime.UNKNOWN
    assert 0.0 < r.holdup < 1.0
    # friction grows with the flow rate
    assert func(_segment(_state(1.2, 6.0))).friction > r.friction


@pytest.mark.parametrize("name", HORIZONTAL)
def test_elevation_from_slip_density(name: str) -> None:
    theta = math.radians(5.0)
    up = get_correlation(name)(_state(inclination=theta))
    down = get_correlation(name)(_state(inclination=-theta))
    s = _state()
    rho_s = s.rho_l * up.holdup + s.rho_g * (1.0 - up.holdup)
    assert up.elevation == pytest.approx(rho_s * 9.80665 * math.sin(theta), rel=1e-12)
    assert down.elevation == pytest.approx(-up.elevation, rel=1e-12)


@pytest.mark.parametrize("name", WITH_ACCELERATION)
def test_acceleration_needs_segment_ends(name: str) -> None:
    func = get_correlation(name)
    mid = _state()
    assert func(mid).acceleration == 0.0
    seg = _segment(mid)
    r = func(seg)
    # gas expands downstream -> positive acceleration loss, small vs friction
    assert 0.0 < r.acceleration < 0.1 * r.friction
    # same friction and holdup with or without the ends
    assert r.friction == func(mid).friction
    assert r.holdup == func(mid).holdup
    # A length without an end, or ends without a length, is not a segment: refused by
    # name, where the acceleration used to be zero without a word.
    for half in (
        dataclasses.replace(seg, segment_length=None),
        dataclasses.replace(mid, segment_length=100.0),
    ):
        with pytest.raises(InvalidInputError, match=f"the acceleration term of {name} is"):
            func(half)
    with pytest.raises(InvalidInputError, match="segment_length must be positive and finite"):
        dataclasses.replace(seg, segment_length=math.nan)


@pytest.mark.parametrize("name", WITH_ACCELERATION)
def test_acceleration_with_one_end_uses_half_segment(name: str) -> None:
    func = get_correlation(name)
    seg = _segment(_state(), dp=2.0e4, length=100.0)
    half = dataclasses.replace(seg, upstream=None, segment_length=200.0)
    # downstream end over half of 200 m: same states as a 100 m segment from mid
    ref = dataclasses.replace(seg, upstream=_state(), segment_length=100.0)
    assert func(half).acceleration == pytest.approx(func(ref).acceleration, rel=1e-12)


def test_dukler_acceleration_formula() -> None:
    seg = _segment(_state(), dp=3.0e4, length=150.0)
    r = get_correlation("dukler_minami")(seg)

    def flux(s: FlowState) -> float:
        h = hu.minami_brill(s)  # ends use the same holdup method as the mid-point
        return s.rho_g * s.vsg**2 / (1 - h) + s.rho_l * s.vsl**2 / h

    assert seg.upstream is not None
    assert seg.downstream is not None
    expected = (flux(seg.downstream) - flux(seg.upstream)) / 150.0
    assert r.acceleration == pytest.approx(expected, rel=1e-10)


def test_eaton_acceleration_formula() -> None:
    seg = _segment(_state(), dp=3.0e4, length=150.0)
    r = get_correlation("eaton")(seg)
    assert seg.upstream is not None
    assert seg.downstream is not None
    s = seg

    def v2(e: FlowState) -> tuple[float, float]:
        h = hu.eaton(e)
        return (e.vsl / h) ** 2, (e.vsg / (1 - h)) ** 2

    (l_u, g_u), (l_d, g_d) = v2(s.upstream), v2(s.downstream)  # type: ignore[arg-type]
    q = s.vsl * s.area + s.vsg * s.area
    work = s.mass_flow_liquid * (l_d - l_u) + s.mass_flow_gas * (g_d - g_u)
    assert r.acceleration == pytest.approx(work / (2 * q * 150.0), rel=1e-10)


def test_dukler_friction_formula() -> None:
    s = _state(0.4, 4.0)
    r = get_correlation("dukler")(s)
    lam, h = s.no_slip_holdup, r.holdup
    y = -math.log(lam)
    ratio = 1 + y / (1.281 - 0.478 * y + 0.444 * y**2 - 0.094 * y**3 + 0.00843 * y**4)
    rho_k = s.rho_l * lam**2 / h + s.rho_g * (1 - lam) ** 2 / (1 - h)
    re = s.diameter * s.vm * rho_k / s.mu_ns
    f_o = 0.0014 + 0.125 * re**-0.32
    assert r.friction == pytest.approx(2 * ratio * f_o * rho_k * s.vm**2 / s.diameter, rel=1e-10)


def test_dukler_variants_use_their_holdup() -> None:
    s = _state()
    for name, method in DUKLER_HOLDUP.items():
        assert get_correlation(name)(s).holdup == hu.liquid_holdup(s, method=method)
    for name in ("lockhart_martinelli", "oliemans"):
        assert get_correlation(name)(s).holdup == hu.lockhart_martinelli(s)


def test_lockhart_martinelli_multiplier_exceeds_one() -> None:
    s = _state(0.6, 3.0)
    r = get_correlation("lockhart_martinelli")(s)
    _, dp_l, _, _ = hu._martinelli_parameter(to_field(s))
    single = dp_l * u.PSI / u.FT / 144.0  # superficial-liquid gradient, Pa/m
    assert r.friction > single
    assert r.acceleration == 0.0


def test_oliemans_friction_formula() -> None:
    s = _state(0.6, 3.0)
    r = get_correlation("oliemans")(s)
    lam, h = s.no_slip_holdup, r.holdup
    core = 1.0 - (h - lam)
    g = (s.mass_flow_liquid + s.mass_flow_gas) / (core * s.area)
    d_eff = math.sqrt(core) * s.diameter
    rho = (s.rho_l * lam + s.rho_g * (1 - h)) / core
    mu = (s.mu_l * lam + s.mu_g * (1 - h)) / core
    f = moody_friction_factor(d_eff * g / mu, s.roughness / d_eff)
    assert r.friction == pytest.approx(f * g**2 / (2 * d_eff * rho), rel=1e-10)
    assert r.acceleration == 0.0


@pytest.mark.parametrize(
    ("theta", "eps", "holdup"),
    [
        (4000.0, 0.00316, 0.246),
        (400.0, 0.00316, 0.108),
        (40.0, 0.00316, 0.047),
        (4000.0, 0.0316, 0.601),
        (400.0, 0.0316, 0.409),
        (40.0, 0.0316, 0.278),
        (4000.0, 0.0708, 0.827),
        (40.0, 0.0708, 0.526),
        (4000.0, 0.1, 0.967),
        (40.0, 0.1, 0.689),
    ],
)
def test_chawla_holdup_chart_matches_published_figure(
    theta: float, eps: float, holdup: float
) -> None:
    """Points traced from Chawla (1969), Abb. 1 (1 − α against ε and θ = μ_L/μ_G)."""
    got = 10.0 ** float(interp2(theta, math.log10(eps), hu._CH_VISC, hu._CH_LOG_EPS, hu._CH_HL))
    assert got == pytest.approx(holdup, rel=0.05)


@pytest.mark.parametrize(
    ("rough", "param", "eps"),
    [
        (1.0e-3, 1.0e-2, 4.385e-2),
        (1.0e-4, 1.0e-2, 3.485e-2),
        (1.0e-5, 1.0e-2, 2.677e-2),
        (1.0e-6, 1.0e-2, 2.134e-2),
        (1.0e-3, 7.079e-2, 9.282e-2),
        (1.0e-6, 7.079e-2, 5.936e-2),
        (1.0e-3, 2.169e-3, 1.879e-2),
        (1.0e-6, 2.169e-3, 9.036e-3),
    ],
)
def test_chawla_eps_chart_matches_published_figure(rough: float, param: float, eps: float) -> None:
    """Points traced from Chawla (1968), Bild 12 (ε against the two-phase parameter)."""
    got = 10.0 ** float(interp2(rough, math.log10(param), hu._CH_ED, hu._CH_X, hu._CH_E))
    assert got == pytest.approx(eps, rel=0.04)


def test_chawla_eps_low_branch_is_proportional() -> None:
    """Bild 12: below the split the curve is a single line, ε ≈ 8.6 × parameter."""
    for lp in (-5.5, -4.5, -3.8):
        le = float(np.interp(lp, hu._CH_X_LOW, hu._CH_E_LOW))
        assert 10.0**le / 10.0**lp == pytest.approx(8.6, rel=0.05)


LM_CURVES = [(False, False), (False, True), (True, False), (True, True)]
"""The four curves: (liquid turbulent, gas turbulent)."""


def _lm_phi_l(curve: tuple[bool, bool], x: float) -> float:
    y = math.log(x)
    return math.exp(sum(c * y**k for k, c in enumerate(lm._PHI_COEF[curve])))


@pytest.mark.parametrize("curve", LM_CURVES)
def test_lockhart_martinelli_fits_follow_the_chart_to_its_ends(curve: tuple[bool, bool]) -> None:
    """Brill & Beggs (1991), Fig. 4.7: the liquid curves from X = 0.01 to 100.

    The four curves start between about 105 (viscous-viscous) and 135
    (turbulent-turbulent) at X = 0.01, and end run together, a little above 1.1, at
    X = 100. With a positive fourth-order coefficient (#164) the viscous-viscous fit
    gave 377 and 3.9.
    """
    assert (lm._X_MIN, lm._X_MAX) == (0.01, 100.0)
    assert 100.0 < _lm_phi_l(curve, 0.01) < 135.0
    assert 1.05 < _lm_phi_l(curve, 100.0) < 1.2
    if curve == (False, False):
        assert _lm_phi_l(curve, 0.01) == pytest.approx(105.0, rel=0.01)
        assert _lm_phi_l(curve, 100.0) == pytest.approx(1.09, rel=0.01)


@pytest.mark.parametrize("curve", LM_CURVES)
def test_lockhart_martinelli_multipliers_fall_to_one_with_their_own_phase(
    curve: tuple[bool, bool],
) -> None:
    """φ_L falls towards 1 as X grows, and φ_g = X φ_L as X shrinks, over the whole chart."""
    x = np.geomspace(0.01, 100.0, 801)
    phi_l = np.array([_lm_phi_l(curve, v) for v in x])
    phi_g = x * phi_l
    assert np.all(np.diff(phi_l) < 0.0)
    assert np.all(np.diff(phi_g) > 0.0)
    assert 1.0 < phi_l[-1] < 1.2
    assert 1.0 < phi_g[0] < 1.3


def test_lockhart_martinelli_with_both_phases_viscous() -> None:
    """A slow flow of oil and gas near atmospheric pressure: the viscous-viscous curve at X = 10."""
    s = _state(0.018, 0.12, mu_l=0.01, rho_g=1.2)
    x, dp_l, re_l, re_g = hu._martinelli_parameter(to_field(s))
    assert re_l < lm._RE_VISCOUS
    assert re_g < lm._RE_VISCOUS
    assert x == pytest.approx(10.0, rel=1e-6)  # laminar: X² = μ_L v_sL / (μ_g v_sg)
    r = get_correlation("lockhart_martinelli")(s)
    single = dp_l * u.PSI / u.FT / 144.0  # superficial-liquid gradient, Pa/m
    assert r.friction == pytest.approx(_lm_phi_l((False, False), x) ** 2 * single, rel=1e-12)
    # About 1.5 on the chart at X = 10; 1.61 with the sign of #164.
    assert math.sqrt(r.friction / single) == pytest.approx(1.49, abs=0.02)


def test_lockhart_martinelli_inside_chart_does_not_warn() -> None:
    s = _state(0.6, 3.0)
    x, *_ = hu._martinelli_parameter(to_field(s))
    assert 0.01 < x < 10.0
    get_correlation("lockhart_martinelli")(s)  # warnings are errors in the test suite


# --------------------------------------------------------------------------- #
# Near single-phase flow: beyond the Lockhart & Martinelli chart, below Eaton's
# --------------------------------------------------------------------------- #
def _alone(s: FlowState) -> tuple[float, float]:
    """Friction gradient of the liquid and of the gas flowing alone in the pipe, Pa/m."""
    dp_l, dp_g, _, _ = hu._superficial_gradients(to_field(s))
    k = u.PSI / u.FT / 144.0
    return dp_l * k, dp_g * k


def _vsg_where(
    target: float, value: Callable[[FlowState], float], vsl: float, **kw: float
) -> float:
    """Gas velocity at which ``value(state)``, monotonic in it, is ``target`` (bisection)."""
    lo, hi = 1e-9, 1e4
    rising = value(_state(vsl, hi, **kw)) > value(_state(vsl, lo, **kw))
    for _ in range(200):
        mid = math.sqrt(lo * hi)
        if (value(_state(vsl, mid, **kw)) < target) == rising:
            lo = mid
        else:
            hi = mid
    return math.sqrt(lo * hi)


def _martinelli_x(s: FlowState) -> float:
    x, *_ = hu._martinelli_parameter(to_field(s))
    return x


def _eaton_abscissa(s: FlowState) -> float:
    """Abscissa of Eaton's friction chart, 0.057 (W_g W_m)^0.5 / (μ_g d^2.25), field units."""
    f = to_field(s)
    return 0.057 * RE_FIELD * math.sqrt(f.wg * (f.wl + f.wg)) / (f.mu_g * float(f.d**2.25))


@pytest.mark.parametrize(
    ("vsl", "vsg", "curve", "x_end"),
    [
        (2.0, 0.02, (True, True), 100.0),  # X = 470
        (0.6, 0.0007, (True, False), 100.0),  # X = 1,130: where single-phase flow takes over
        (1e-4, 30.0, (False, True), 0.01),  # X = 0.00084
    ],
)
def test_lockhart_martinelli_is_continued_beyond_the_chart(
    vsl: float, vsg: float, curve: tuple[bool, bool], x_end: float
) -> None:
    """Chisholm's form, φ_L² = 1 + C/X + 1/X², from the end of the chart (#73)."""
    s = _state(vsl, vsg)
    x, _, re_l, re_g = hu._martinelli_parameter(to_field(s))
    assert (re_l > lm._RE_VISCOUS, re_g > lm._RE_VISCOUS) == curve
    liquid_end = x_end == 100.0
    assert x > x_end if liquid_end else x < x_end
    with pytest.warns(CorrelationRangeWarning, match="(above|below) the Lockhart"):
        r = get_correlation("lockhart_martinelli")(s)
    dp_l, dp_g = _alone(s)
    c = (lm._phi_l2(curve, x_end) - 1.0 - 1.0 / x_end**2) * x_end  # meets the fit at the end
    assert r.friction == pytest.approx(dp_l * (1.0 + c / x + 1.0 / x**2), rel=1e-9)
    # Between the phase that is left and the end of the chart (φ_g² = X² φ_L² at the gas end).
    alone = dp_l if liquid_end else dp_g
    at_end = lm._phi_l2(curve, x_end) * (1.0 if liquid_end else x_end**2)
    assert 1.0 < r.friction / alone < at_end
    assert r.acceleration == 0.0


@pytest.mark.parametrize(
    ("vsl", "x_end", "kw"),
    [
        (5.0, 100.0, {}),  # both turbulent
        (0.6, 100.0, {"mu_g": 1.0e-4}),  # turbulent liquid, viscous gas
        (0.018, 100.0, {"mu_l": 0.01, "rho_g": 1.2}),  # both viscous
        (0.05, 0.01, {}),  # both turbulent
        (1e-3, 0.01, {}),  # viscous liquid, turbulent gas
    ],
)
def test_lockhart_martinelli_is_continuous_at_the_ends_of_the_chart(
    vsl: float, x_end: float, kw: dict[str, float]
) -> None:
    vsg = _vsg_where(x_end, _martinelli_x, vsl, **kw)  # X falls as the gas velocity rises
    inside, outside = (1.0 + 1e-6, 1.0 - 1e-6) if x_end == 100.0 else (1.0 - 1e-6, 1.0 + 1e-6)
    a = get_correlation("lockhart_martinelli")(_state(vsl, vsg * inside, **kw))  # no warning
    with pytest.warns(CorrelationRangeWarning, match="(above|below) the Lockhart"):
        b = get_correlation("lockhart_martinelli")(_state(vsl, vsg * outside, **kw))
    assert b.friction == pytest.approx(a.friction, rel=1e-4)


@pytest.mark.parametrize(
    ("vsl", "vsg", "liquid"), [(0.6, 1e-9, True), (0.02, 1e-9, True), (1e-9, 30.0, False)]
)
def test_lockhart_martinelli_tends_to_a_phase_alone(vsl: float, vsg: float, liquid: bool) -> None:
    """As a phase vanishes the friction gradient becomes that of the other one alone."""
    s = _state(vsl, vsg)
    with pytest.warns(CorrelationRangeWarning, match="(above|below) the Lockhart"):
        r = get_correlation("lockhart_martinelli")(s)
    dp_l, dp_g = _alone(s)
    assert r.friction == pytest.approx(dp_l if liquid else dp_g, rel=1e-3)
    assert r.friction > (dp_l if liquid else dp_g)


@settings(max_examples=300, deadline=None)
@given(
    vsl=_log_uniform(1e-7, 10.0),
    vsg=_log_uniform(1e-7, 60.0),
    p=_log_uniform(2e5, 2e7),
    mu_l=_log_uniform(3e-4, 0.3),
    d=_log_uniform(0.025, 0.5),
)
def test_lockhart_martinelli_friction_is_above_that_of_the_two_phases_alone(
    vsl: float, vsg: float, p: float, mu_l: float, d: float
) -> None:
    """On the chart and beyond it, on every curve: ``(dp/dL)_L + C sqrt(...) + (dp/dL)_g``.

    The constant of that form is 5 to 20 in Chisholm's paper for the whole curves; the
    four fits and what continues them have 4.3 to 66. Held at the end of the chart, the
    liquid multiplier let the friction gradient fall below that of the gas alone as the
    liquid vanished.
    """
    s = _state(vsl, vsg, p, mu_l=mu_l, diameter=d)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        r = get_correlation("lockhart_martinelli")(s)
    dp_l, dp_g = _alone(s)
    assert 4.0 < (r.friction - dp_l - dp_g) / math.sqrt(dp_l * dp_g) < 67.0


HANDOVER = [(0.062, 0.5, 2e-3), (0.062, 0.05, 50e-3), (0.1, 1.5, 5e-3), (0.4, 0.3, 2e-3)]
"""Diameter (m), mixture velocity (m/s) and liquid viscosity (Pa·s) of four flows."""


def _handover(d: float, vm: float, mu_l: float, lam: float) -> FlowState:
    """A flow with the no-slip liquid fraction ``lam`` in a smooth, level pipe at 5 MPa."""
    return _state(
        vm * lam, vm * (1.0 - lam), 5.0e6, rho_g=40.0, mu_l=mu_l, mu_g=1.3e-5, diameter=d,
        roughness=0.0,
    )  # fmt: skip


@pytest.mark.parametrize(("d", "vm", "mu_l"), HANDOVER)
def test_lockhart_martinelli_meets_single_phase_liquid(d: float, vm: float, mu_l: float) -> None:
    """Where single-phase flow takes over, at a no-slip liquid fraction of 0.999 (#73).

    The friction gradient was 2.6 to 2.8 times that of the liquid there, with the
    multiplier held at the end of the chart.
    """
    liquid = pressure_gradient(_handover(d, vm, mu_l, 0.9991), method="lockhart_martinelli")
    assert liquid.regime is FlowRegime.LIQUID
    assert liquid == single_phase_gradient(_handover(d, vm, mu_l, 0.9991))
    with pytest.warns(CorrelationRangeWarning, match="(above|below) the Lockhart"):
        r = pressure_gradient(_handover(d, vm, mu_l, 0.9989), method="lockhart_martinelli")
    assert r.friction == pytest.approx(liquid.friction, rel=0.03)
    assert r.friction > liquid.friction
    assert r.holdup == 1.0


HOLDUP_CHART_END = (
    "ignore:Eaton's holdup chart ends at an abscissa of 10"
    ":rodlift.exceptions.CorrelationRangeWarning"
)
"""With as little gas as the friction chart of Eaton needs for its start, the holdup group
is beyond the end of his holdup chart, which the method says too
(``tests/flow/test_chart_ends.py``). The tests of the friction chart leave that out."""


@pytest.mark.filterwarnings(HOLDUP_CHART_END)
def test_eaton_below_its_friction_chart_uses_the_homogeneous_friction() -> None:
    """The chart starts at an abscissa of 4,000; below it the mixture's Moody factor (#73)."""
    s = _state(0.6, 0.0007)
    assert 2000.0 < _eaton_abscissa(s) < 4000.0
    with pytest.warns(CorrelationRangeWarning, match="below the chart"):
        r = get_correlation("eaton")(s)
    f = moody_friction_factor(s.rho_ns * s.vm * s.diameter / s.mu_ns, s.relative_roughness)
    assert r.friction == pytest.approx(f * s.rho_ns * s.vm**2 / (2.0 * s.diameter), rel=1e-10)
    # Nearly the friction of the liquid alone: 260 times it with the first point held.
    assert r.friction == pytest.approx(single_phase_gradient(_state(s.vm, 0.0)).friction, rel=5e-3)
    assert r.holdup == hu.eaton(s)


@pytest.mark.filterwarnings(HOLDUP_CHART_END)
@pytest.mark.parametrize(("d", "vm", "mu_l"), [HANDOVER[1], HANDOVER[3]])
def test_eaton_meets_single_phase_liquid_below_its_chart(d: float, vm: float, mu_l: float) -> None:
    """Flows that reach single-phase liquid below the chart: 5.8 and 339 times before (#73)."""
    liquid = pressure_gradient(_handover(d, vm, mu_l, 0.9991), method="eaton")
    assert liquid.regime is FlowRegime.LIQUID
    with pytest.warns(CorrelationRangeWarning, match="below the chart"):
        r = pressure_gradient(_handover(d, vm, mu_l, 0.9989), method="eaton")
    assert r.friction == pytest.approx(liquid.friction, rel=5e-3)


@pytest.mark.filterwarnings(HOLDUP_CHART_END)
def test_eaton_on_the_straight_line_of_its_chart_warns() -> None:
    """Brill & Beggs (1991), Fig. 4.1 and pp. 4-35, 4-37: the line that is "probably incorrect"."""
    s = _state(0.6, 0.02)
    x = _eaton_abscissa(s)
    assert 4000.0 < x < 5.0e4
    with pytest.warns(CorrelationRangeWarning, match="on its straight line"):
        r = get_correlation("eaton")(s)
    # The chart as it is drawn: a straight line on log-log axes from (4,000; 7.05) to (5×10⁴; 0.1).
    group = 10.0 ** (0.848 - 1.848 / 1.097 * (math.log10(x) - 3.602))
    f = group / (s.mass_flow_liquid / (s.mass_flow_liquid + s.mass_flow_gas)) ** 0.1
    assert r.friction == pytest.approx(f * s.rho_ns * s.vm**2 / (2.0 * s.diameter), rel=1e-9)
    moody = moody_friction_factor(s.rho_ns * s.vm * s.diameter / s.mu_ns, s.relative_roughness)
    assert 20.0 < f / moody < 30.0


@pytest.mark.filterwarnings(HOLDUP_CHART_END)
def test_eaton_friction_jumps_where_its_chart_begins() -> None:
    """The first point of the chart has a factor of 7: some 250 times a Moody factor."""
    vsl = 0.6
    vsg = _vsg_where(10.0**3.602, _eaton_abscissa, vsl)  # the abscissa rises with the gas rate
    with pytest.warns(CorrelationRangeWarning, match="below the chart"):
        below = get_correlation("eaton")(_state(vsl, vsg * (1.0 - 1e-6)))
    with pytest.warns(CorrelationRangeWarning, match="on its straight line"):
        above = get_correlation("eaton")(_state(vsl, vsg * (1.0 + 1e-6)))
    s = _state(vsl, vsg)
    moody = moody_friction_factor(s.rho_ns * s.vm * s.diameter / s.mu_ns, s.relative_roughness)
    lr = s.mass_flow_liquid / (s.mass_flow_liquid + s.mass_flow_gas)
    assert above.friction / below.friction == pytest.approx(10.0**0.848 / lr**0.1 / moody, rel=1e-4)
    assert 200.0 < above.friction / below.friction < 300.0


OUTSIDE_DIAMETERS = "developed in pipes of 2, 4 and 17 in"


def _on_the_curves(d: float, x: float = 3.0e5) -> FlowState:
    """A flow in a pipe of diameter ``d`` at the abscissa ``x`` of Eaton's friction chart."""
    vsl = 0.3
    s = _state(vsl, _vsg_where(x, _eaton_abscissa, vsl, diameter=d), diameter=d)
    assert _eaton_abscissa(s) == pytest.approx(x, rel=1e-9)
    return s


def _eaton_group(r_friction: float, s: FlowState) -> float:
    """``f (W_L/W_m)^0.1``, the ordinate of the chart, from a friction gradient."""
    f = r_friction * 2.0 * s.diameter / (s.rho_ns * s.vm**2)
    return float(f * (s.mass_flow_liquid / (s.mass_flow_liquid + s.mass_flow_gas)) ** 0.1)


@pytest.mark.parametrize(
    ("d_in", "curve"), [(1.0, 0), (1.5, 0), (1.89, 0), (17.9, 2), (24.0, 2), (32.0, 2)]
)
def test_eaton_outside_its_diameters_reads_the_nearest_curve(d_in: float, curve: int) -> None:
    """Pipes of 2, 4 and 17 in. in the tests of the method (#165).

    Brill & Beggs (1991): "should not be used for pipe diameters less than 2 inches"
    (p. 4-35), and a chart extended to 32 in. "predicted ... less than that predicted
    for single-phase gas flow" (p. 4-37). The curves were extended linearly in diameter
    before, without a word.
    """
    s = _on_the_curves(d_in * u.INCH)
    with pytest.warns(CorrelationRangeWarning, match=OUTSIDE_DIAMETERS) as caught:
        r = get_correlation("eaton")(s)
    assert len(caught) == 1
    assert caught[0].filename == __file__  # reported at the caller's line
    on_the_curve = 10.0 ** float(np.interp(math.log10(3.0e5), ea._LOG_X, ea._LOG_F[curve]))
    assert _eaton_group(r.friction, s) == pytest.approx(on_the_curve, rel=1e-6)


@pytest.mark.parametrize("d_in", [1.91, 1.995, 2.0, 3.0, 4.0, 10.0, 17.0, 17.8])
def test_eaton_inside_its_diameters_says_nothing_of_them(d_in: float) -> None:
    """With a margin of 5 %: tubing of 2⅜ in. has 1.995 in. inside."""
    s = _on_the_curves(d_in * u.INCH)
    r = get_correlation("eaton")(s)  # warnings are errors in the test suite
    d = min(max(s.diameter / u.FT, float(ea._D_FT[0])), float(ea._D_FT[-1]))
    between = float(interp2(d, math.log10(3.0e5), ea._D_FT, ea._LOG_X, ea._LOG_F))
    assert _eaton_group(r.friction, s) == pytest.approx(10.0**between, rel=1e-6)


def test_eaton_in_a_large_line_is_not_below_the_gas_alone() -> None:
    """The anomaly that Brill & Beggs (1991, p. 4-37) report, in a line of 32 in.

    Gas at 10 m/s and 40 kg/m³ with 0.3 % of liquid: 18 Pa/m with the curves extended
    to 32 in., two thirds of the friction of the gas alone.
    """
    lam = 0.003
    kw = {"p": 5.0e6, "rho_g": 40.0, "mu_l": 2e-3, "mu_g": 1.3e-5, "diameter": 32.0 * u.INCH}
    s = _state(10.0 * lam / (1.0 - lam), 10.0, **kw)
    with pytest.warns(CorrelationRangeWarning, match=OUTSIDE_DIAMETERS):
        r = get_correlation("eaton")(s)
    gas = single_phase_gradient(_state(0.0, 10.0, **kw))
    assert gas.friction == pytest.approx(26.8, rel=5e-3)
    assert r.friction == pytest.approx(35.2, rel=5e-3)


def test_eaton_on_the_curves_of_its_chart_does_not_warn() -> None:
    s = _state(0.6, 3.0)
    assert 7.0e4 < _eaton_abscissa(s) < 2.0e6
    get_correlation("eaton")(s)  # warnings are errors in the test suite


def test_eaton_above_its_friction_chart_uses_the_end_of_the_curve() -> None:
    s = _state(3.0, 40.0, 6.0e6)
    assert _eaton_abscissa(s) > 2.0e6
    with pytest.warns(CorrelationRangeWarning, match="above the chart"):
        r = get_correlation("eaton")(s)
    # The last point of the curve of the 4 in. pipe, which this one is.
    f = 10.0**-1.9130 / (s.mass_flow_liquid / (s.mass_flow_liquid + s.mass_flow_gas)) ** 0.1
    assert r.friction == pytest.approx(f * s.rho_ns * s.vm**2 / (2.0 * s.diameter), rel=1e-5)


# --------------------------------------------------------------------------- #
# What a correlation needs of the optional fields of the state (#84)
# --------------------------------------------------------------------------- #
def _with(state: FlowState, **changes: float) -> FlowState:
    """The state with some of its optional numbers given, by name."""
    fields: dict[str, Any] = dict(changes)
    return dataclasses.replace(state, **fields)


def test_optional_fields_are_none_when_not_given() -> None:
    state = _state()
    optional = ("temperature", "gas_sg", "z", "gas_liquid_ratio", "liquid_sg_standard")
    assert all(getattr(state, name) is None for name in (*optional, "segment_length"))
    for name in (*optional, "segment_length"):
        for bad in (math.nan, math.inf, -1.0):
            with pytest.raises(InvalidInputError, match=f"{name} must be"):
                _with(state, **{name: bad})
    assert dataclasses.replace(state, gas_liquid_ratio=0.0).gas_liquid_ratio == 0.0
    with pytest.raises(InvalidInputError, match="temperature must be positive"):
        dataclasses.replace(state, temperature=0.0)


def test_required_inputs() -> None:
    needing = {name: required_inputs(name) for name in available_correlations()}
    assert {name: fields for name, fields in needing.items() if fields} == {
        "fancher_brown": ("gas_liquid_ratio",),
        "olujic": ("temperature", "z", "gas_sg"),
    }
    with pytest.raises(InvalidInputError, match="unknown correlation 'nobody'"):
        required_inputs("nobody")


@pytest.mark.parametrize("name", ["fancher_brown", "olujic"])
@pytest.mark.parametrize("through", ["pressure_gradient", "the correlation"])
def test_a_missing_input_is_named(name: CorrelationName, through: str) -> None:
    """One message, whichever way it is reached: what is missing, and how to give it."""
    state = _state(inclination=math.pi / 2)
    needed = required_inputs(name)

    def evaluate(s: FlowState) -> GradientResult:
        if through == "pressure_gradient":
            return pressure_gradient(s, method=name)
        return get_correlation(name)(s)

    with pytest.raises(InvalidInputError) as caught:
        evaluate(state)
    message = str(caught.value)
    assert message.startswith(f"{name} needs {' and '.join(needed)} of the FlowState")
    assert "pressure_traverse builds complete states from a BlackOil" in message
    # All but the last: only that one is named.
    given = {"temperature": 330.0, "z": 0.9, "gas_sg": 0.7, "gas_liquid_ratio": 100.0}
    partial = _with(state, **{field: given[field] for field in needed[:-1]})
    with pytest.raises(InvalidInputError, match=f"^{name} needs {needed[-1]} of the FlowState"):
        evaluate(partial)
    complete = _with(state, **{field: given[field] for field in needed})
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        assert math.isfinite(evaluate(complete).total)
    # One phase alone does not use the correlation, and needs none of it.
    liquid = dataclasses.replace(state, vsg=0.0)
    assert math.isfinite(evaluate(liquid).total)
