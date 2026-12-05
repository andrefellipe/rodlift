"""Inflow performance relationships: published examples and identities."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rodlift import units
from rodlift.exceptions import CorrelationRangeWarning
from rodlift.inflow import (
    CompositeIPR,
    FetkovichIPR,
    InflowPerformance,
    LinearIPR,
    VogelIPR,
    WigginsIPR,
    radial_productivity_index,
)

PSI = units.PSI
BPD = units.BBL / 86_400.0


def test_takacs_example_2_13_productivity_index() -> None:
    ipr = LinearIPR.from_test(2500 * PSI, 1000 * BPD, pressure=1500 * PSI)
    assert ipr.productivity_index == pytest.approx(1.0 * BPD / PSI)
    assert ipr.rate(1000 * PSI) / BPD == pytest.approx(1500.0)
    assert ipr.max_rate / BPD == pytest.approx(2500.0)


def test_vogel_1968_example() -> None:
    # 65 BOPD at 1,500 psi, reservoir 2,000 psi: (q_o)max = 162 BOPD and 146 BOPD at
    # 500 psi (read off Vogel's Fig. 5; the equation gives 162.5 and 146.25).
    ipr = VogelIPR.from_test(2000 * PSI, 65 * BPD, pressure=1500 * PSI)
    assert ipr.max_rate / BPD == pytest.approx(162.0, abs=0.6)
    assert ipr.rate(500 * PSI) / BPD == pytest.approx(146.0, abs=0.5)


def test_takacs_example_2_14_vogel() -> None:
    # 1,000 BPD at 1,500 psi, 2,500 psi: AOFP 1,689 BOPD; 1,330 BOPD at 1,000 psi; the
    # 540 BOPD at 2,000 psi is read off the chart (q/q_max = 0.32; the equation, 0.328).
    ipr = VogelIPR.from_test(2500 * PSI, 1000 * BPD, pressure=1500 * PSI)
    assert ipr.max_rate / BPD == pytest.approx(1689.0, abs=0.5)
    assert ipr.rate(1000 * PSI) / BPD == pytest.approx(1330.0, rel=0.01)
    assert ipr.rate(2000 * PSI) / BPD == pytest.approx(540.0, rel=0.03)


def test_standing_1970_flow_efficiency() -> None:
    # FE = 0.6 at p_wf/p = 0.7: equivalent ratio 0.82 and q/(q_o)max = 0.295 (chart).
    ipr = VogelIPR(1000 * PSI, 1.0, flow_efficiency=0.6)
    assert ipr.rate(700 * PSI) == pytest.approx(0.295, abs=0.004)
    # Standing's constructed IPRs: p = 1,850 psig, (q_o)max FE=1 = 724 B/D; the
    # q/(q_o)max values are read off his Fig. 2 to two decimals.
    damaged = VogelIPR(1850 * PSI, 724 * BPD, flow_efficiency=0.7)
    stimulated = VogelIPR(1850 * PSI, 724 * BPD, flow_efficiency=1.3)
    for pwf, q07, q13 in ((1480, 167, 297), (1110, 319, 521), (740, 441, 659)):
        assert damaged.rate(pwf * PSI) / BPD == pytest.approx(q07, abs=0.012 * 724)
        assert stimulated.rate(pwf * PSI) / BPD == pytest.approx(q13, abs=0.012 * 724)
    assert damaged.rate(0.0) / BPD == pytest.approx(630, abs=0.012 * 724)


def test_standing_stimulated_well_saturates() -> None:
    ipr = VogelIPR(2000 * PSI, 100 * BPD, flow_efficiency=1.5)
    # Equivalent pressure reaches zero at p_wf = p (1 - 1/FE) = 667 psi.
    assert ipr.max_rate == pytest.approx(100 * BPD)
    assert ipr.rate(500 * PSI) == pytest.approx(100 * BPD)
    assert ipr.pressure(100 * BPD) == pytest.approx(2000 * PSI / 3)


def test_standing_fit_from_a_test_below_the_curve_warns() -> None:
    # FE = 1.5: Standing's curve ends at a third of the reservoir pressure. A test at a
    # quarter of it is in the zone where the rate is held at its maximum.
    match = "Standing's curve for a flow efficiency of 1.5 has no values below 0.333"
    with pytest.warns(CorrelationRangeWarning, match=match):
        ipr = VogelIPR.from_test(2000 * PSI, 100 * BPD, pressure=500 * PSI, flow_efficiency=1.5)
    assert ipr.max_rate == pytest.approx(100 * BPD)
    assert ipr.rate(500 * PSI) == pytest.approx(100 * BPD)
    assert ipr.pressure(100 * BPD) == pytest.approx(2000 * PSI / 3)
    # Any test pressure in that zone gives the same curve.
    with pytest.warns(CorrelationRangeWarning, match="the fitted maximum rate is the test rate"):
        other = VogelIPR.from_test(2000 * PSI, 100 * BPD, pressure=100 * PSI, flow_efficiency=1.5)
    assert other == ipr


@settings(max_examples=200, deadline=None)
@given(
    fe=st.floats(0.2, 3.0),
    above=st.floats(1e-6, 1.0 - 1e-6),
    p_r=st.floats(2e6, 5e7),
)
def test_standing_fit_gives_back_a_test_on_the_curve(fe: float, above: float, p_r: float) -> None:
    """Down to the end of Standing's curve the fit warns of nothing and honours the test."""
    end = max(1.0 - 1.0 / fe, 0.0)
    x = end + above * (1.0 - end)
    ipr = VogelIPR.from_test(p_r, 100 * BPD, pressure=x * p_r, flow_efficiency=fe)
    assert ipr.rate(x * p_r) == pytest.approx(100 * BPD, rel=1e-9)
    assert ipr.pressure(100 * BPD) == pytest.approx(x * p_r, rel=1e-6, abs=1e-6 * p_r)


def test_takacs_example_2_15_composite() -> None:
    # 150 BPD at 2,200 psi, SBHP 2,500 psi, bubble point 2,100 psi, 60 % water.
    ipr = CompositeIPR.from_test(
        2500 * PSI, 150 * BPD, pressure=2200 * PSI, bubble_point=2100 * PSI, water_cut=0.6
    )
    assert ipr.productivity_index == pytest.approx(0.5 * BPD / PSI)
    assert ipr.bubble_point_rate / BPD == pytest.approx(200.0)
    assert ipr.max_oil_rate / BPD == pytest.approx(783.0, abs=0.5)
    # Eq. 2.59 takes the slope of the last interval as a secant over the last 0.1 % of
    # q_o,max and prints 8.22; the slope of the curve there is (0.6 + 9 × 0.4)/0.5.
    assert _published_secant(ipr) * BPD / PSI == pytest.approx(8.22, abs=0.005)
    assert ipr.slope * BPD / PSI == pytest.approx(8.4, rel=1e-12)
    assert ipr.pressure(100 * BPD) / PSI == pytest.approx(2300.0)
    assert ipr.pressure(600 * BPD) / PSI == pytest.approx(1212.0, abs=0.5)
    # Eq. 2.55 at 820 bpd: 256.2 psi printed, with q_o,max rounded to 783 and the secant
    # (unrounded, 258.7 psi). With the slope of the curve,
    # 0.6 (2,500 − 783.3/0.5) − 36.7 × 8.4 = 252.0 psi.
    assert ipr.pressure(820 * BPD) / PSI == pytest.approx(252.0, abs=0.05)
    assert ipr.pressure(820 * BPD) / PSI == pytest.approx(256.2, rel=0.02)


def _published_secant(ipr: CompositeIPR) -> float:
    """Takacs' Eq. 2.59: the slope as a secant over the last 0.1 % of ``q_o,max``."""
    qb, qmax, fw = ipr.bubble_point_rate, ipr.max_oil_rate, ipr.water_cut
    pb = min(ipr.bubble_point, ipr.reservoir_pressure)
    root = math.sqrt(81.0 - 80.0 * (0.999 * qmax - qb) / (qmax - qb))
    rise = fw * 0.001 * qmax / ipr.productivity_index + 0.125 * (1.0 - fw) * pb * (root - 1.0)
    return rise / (0.001 * qmax)


@pytest.mark.parametrize(("ratio", "low"), [(1.0, 0.019), (3.0, 0.078), (10.0, 0.213)])
def test_composite_slope_against_the_published_secant(ratio: float, low: float) -> None:
    # Without water: the secant is lower than the slope of the curve, and more so the
    # further the reservoir pressure is above the bubble point.
    ipr = CompositeIPR(ratio * 2000 * PSI, 1.0 * BPD / PSI, bubble_point=2000 * PSI)
    assert _published_secant(ipr) / ipr.slope == pytest.approx(1.0 - low, abs=5e-4)


def test_composite_with_a_very_low_bubble_point() -> None:
    # A bubble point of a thousandth of the reservoir pressure: 0.1 % of q_o,max reaches
    # across the bubble point, and the secant is a fifth of the slope of the curve.
    ipr = CompositeIPR(20e6, 1e-9, bubble_point=20e3, water_cut=0.3)
    assert ipr.slope == pytest.approx(6.6e9, rel=1e-12)
    assert _published_secant(ipr) == pytest.approx(1.27e9, rel=0.005)
    # The curve is then all but the straight line of the productivity index.
    linear = LinearIPR(20e6, 1e-9)
    assert linear.max_rate * (1.0 - 1e-3) < ipr.max_rate < linear.max_rate


@settings(max_examples=200, deadline=None)
@given(
    p_r=st.floats(2e6, 5e7),
    ratio=st.floats(math.log(0.5), math.log(1e4)).map(math.exp),
    fw=st.floats(0.0, 1.0),
    j=st.floats(1e-12, 1e-8),
)
def test_composite_slope_has_no_jump_at_the_maximum_oil_rate(
    p_r: float, ratio: float, fw: float, j: float
) -> None:
    """The last interval starts with the slope with which the curve ends."""
    ipr = CompositeIPR(p_r, j, bubble_point=p_r / ratio, water_cut=fw)
    pb = min(p_r / ratio, p_r)
    assert ipr.slope == pytest.approx((fw + 9.0 * (1.0 - fw)) / j, rel=1e-12)
    qb, qmax = ipr.bubble_point_rate, ipr.max_oil_rate
    assert ipr.max_rate == pytest.approx(
        qmax + 4.0 * fw * j * pb / (9.0 * (9.0 - 8.0 * fw)), rel=1e-9
    )
    at_qmax = float(ipr.pressure(qmax))
    h = 1e-6 * (qmax - qb)
    before = (float(ipr.pressure(qmax - h)) - at_qmax) / h
    assert before == pytest.approx(ipr.slope, rel=1e-3)
    tail = ipr.max_rate - qmax
    if tail > 1e-9 * qmax:
        after = (at_qmax - float(ipr.pressure(qmax + 0.5 * tail))) / (0.5 * tail)
        assert after == pytest.approx(ipr.slope, rel=1e-6)


def test_composite_without_water_is_generalized_vogel() -> None:
    ipr = CompositeIPR(3000 * PSI, 1.2 * BPD / PSI, bubble_point=2000 * PSI)
    vogel_below = VogelIPR(2000 * PSI, ipr.productivity_index * 2000 * PSI / 1.8)
    for pwf in (1900.0, 1200.0, 300.0):
        expected = ipr.bubble_point_rate + vogel_below.rate(pwf * PSI)
        assert ipr.rate(pwf * PSI) == pytest.approx(expected, rel=1e-9)
    assert ipr.max_rate == pytest.approx(ipr.max_oil_rate, rel=1e-12)
    # Saturated reservoir: pure Vogel.
    sat = CompositeIPR(1500 * PSI, 1.0 * BPD / PSI, bubble_point=2000 * PSI)
    vog = VogelIPR(1500 * PSI, 1.0 * BPD / PSI * 1500 * PSI / 1.8)
    assert sat.rate(700 * PSI) == pytest.approx(vog.rate(700 * PSI), rel=1e-9)


def test_composite_all_water_is_linear() -> None:
    ipr = CompositeIPR(2500 * PSI, 0.5 * BPD / PSI, bubble_point=2100 * PSI, water_cut=1.0)
    lin = LinearIPR(2500 * PSI, 0.5 * BPD / PSI)
    assert ipr.max_rate == pytest.approx(lin.max_rate)
    assert ipr.pressure(900 * BPD) == pytest.approx(lin.pressure(900 * BPD))


@pytest.mark.parametrize("test_pressure", [1800.0, 900.0])
@pytest.mark.parametrize("reservoir", [2500.0, 1900.0])
def test_composite_fit_below_bubble_point(test_pressure: float, reservoir: float) -> None:
    # Takacs' Cases Two (reservoir above, test below p_b) and Three (both below).
    ipr = CompositeIPR.from_test(
        reservoir * PSI,
        300 * BPD,
        pressure=test_pressure * PSI,
        bubble_point=2000 * PSI,
        water_cut=0.3,
    )
    assert ipr.pressure(300 * BPD) == pytest.approx(test_pressure * PSI, rel=1e-9)


def test_fetkovich_exponent_one_and_fit() -> None:
    one = FetkovichIPR.from_test(2000 * PSI, 100 * BPD, pressure=1000 * PSI)
    assert one.max_rate / BPD == pytest.approx(100 / 0.75)
    # Multi-rate fit recovers q_max and n exactly from points on a curve.
    truth = FetkovichIPR(1339 * PSI, 420 * BPD, exponent=0.648)
    pressures = [1250 * PSI, 1100 * PSI, 900 * PSI, 619 * PSI]
    fit = FetkovichIPR.from_tests(
        1339 * PSI, [float(truth.rate(p)) for p in pressures], pressures=pressures
    )
    assert fit.exponent == pytest.approx(0.648, rel=1e-9)
    assert fit.max_rate == pytest.approx(420 * BPD, rel=1e-9)


def test_fetkovich_table_1_well_3() -> None:
    # Field A, well 3: maximum test 292 BOPD at 530 psia, p_r = 1,200 psia, n = 0.648,
    # AOFP of the fitted curve 340 BOPD (the test point lies on the curve within 1.5 %).
    ipr = FetkovichIPR.from_test(1200.0, 292.0, pressure=530.0, exponent=0.648)
    assert ipr.max_rate == pytest.approx(340.0, rel=0.015)


def test_wiggins_curves() -> None:
    ipr = WigginsIPR.from_test(2000 * PSI, 300 * BPD, water_rate=200 * BPD, pressure=1000 * PSI)
    x = 0.5
    assert ipr.max_oil_rate == pytest.approx(300 * BPD / (1 - 0.52 * x - 0.48 * x * x))
    assert ipr.max_water_rate == pytest.approx(200 * BPD / (1 - 0.72 * x - 0.28 * x * x))
    assert ipr.rate(1000 * PSI) == pytest.approx(500 * BPD)
    assert ipr.water_rate(0.0) == pytest.approx(ipr.max_water_rate)


IPRS: list[InflowPerformance] = [
    LinearIPR(2000 * PSI, 0.8 * BPD / PSI),
    VogelIPR(2000 * PSI, 900 * BPD),
    VogelIPR(2000 * PSI, 900 * BPD, flow_efficiency=0.7),
    VogelIPR(2000 * PSI, 900 * BPD, flow_efficiency=1.3),
    FetkovichIPR(2000 * PSI, 900 * BPD, exponent=0.7),
    CompositeIPR(2500 * PSI, 0.5 * BPD / PSI, bubble_point=2100 * PSI, water_cut=0.6),
    CompositeIPR(2500 * PSI, 0.5 * BPD / PSI, bubble_point=2100 * PSI),
    WigginsIPR(2000 * PSI, 600 * BPD, max_water_rate=300 * BPD),
    WigginsIPR(2000 * PSI, 0.0, max_water_rate=300 * BPD),
]


@pytest.mark.parametrize("ipr", IPRS, ids=lambda i: type(i).__name__)
def test_rate_and_pressure_are_inverse(ipr: InflowPerformance) -> None:
    p_r = ipr.reservoir_pressure
    assert ipr.rate(p_r) == pytest.approx(0.0, abs=1e-12 * ipr.max_rate)
    assert ipr.rate(0.0) == pytest.approx(ipr.max_rate, rel=1e-9)
    previous = -1.0
    for frac in (0.95, 0.8, 0.6, 0.4, 0.2, 0.05):
        if isinstance(ipr, VogelIPR) and 1.0 - ipr.flow_efficiency * (1.0 - frac) <= 0.0:
            continue  # stimulated well: flat at q_max (see test_standing_stimulated...)
        q = float(ipr.rate(frac * p_r))
        assert q > previous
        previous = q
        assert ipr.pressure(q) == pytest.approx(frac * p_r, rel=1e-7)


def test_radial_productivity_index_field_constant() -> None:
    # Takacs Eq. 2.50: q (STB/d) = 0.00708 k h (p_r - p_wf) / (mu B ln(re/rw)), k in mD.
    md = 9.869233e-16
    j = radial_productivity_index(
        permeability=50 * md,
        thickness=30 * units.FT,
        viscosity=2 * units.CP,
        volume_factor=1.2,
        drainage_radius=745 * units.FT,
        wellbore_radius=0.354 * units.FT,
    )
    field = 0.00708 * 50 * 30 / (2 * 1.2 * math.log(745 / 0.354))
    assert j / (BPD / PSI) == pytest.approx(field, rel=1e-3)
    skinned = radial_productivity_index(
        permeability=50 * md,
        thickness=30 * units.FT,
        viscosity=2 * units.CP,
        volume_factor=1.2,
        drainage_radius=745 * units.FT,
        wellbore_radius=0.354 * units.FT,
        skin=3.0,
    )
    assert skinned < j


def test_invalid_inputs() -> None:
    ipr = LinearIPR(2000 * PSI, 1 * BPD / PSI)
    with pytest.raises(ValueError, match="between 0 and the reservoir"):
        ipr.rate(2500 * PSI)
    with pytest.raises(ValueError, match="between 0 and the maximum"):
        ipr.pressure(3 * ipr.max_rate)
    with pytest.raises(ValueError, match="below the reservoir"):
        LinearIPR.from_test(2000 * PSI, 1.0, pressure=2000 * PSI)
    with pytest.raises(ValueError, match="reservoir_pressure"):
        VogelIPR(-1.0, 1.0)
    with pytest.raises(ValueError, match="water_cut"):
        CompositeIPR(2000 * PSI, 1.0, bubble_point=1000 * PSI, water_cut=1.5)
    with pytest.raises(ValueError, match="not both zero"):
        WigginsIPR(2000 * PSI, 0.0, max_water_rate=0.0)
    with pytest.raises(ValueError, match=">= 0"):
        WigginsIPR.from_test(2000 * PSI, -1.0, water_rate=2.0, pressure=1000 * PSI)
    with pytest.raises(ValueError, match="at least two"):
        FetkovichIPR.from_tests(2000 * PSI, [1.0], pressures=[1000 * PSI])
    with pytest.raises(ValueError, match="different pressures"):
        FetkovichIPR.from_tests(2000 * PSI, [1.0, 1.1], pressures=[1000 * PSI, 1000 * PSI])
    with pytest.raises(ValueError, match="must be positive"):
        radial_productivity_index(
            permeability=1e-14,
            thickness=10.0,
            viscosity=1e-3,
            volume_factor=1.1,
            drainage_radius=200.0,
            wellbore_radius=0.1,
            skin=-10.0,
        )


@pytest.mark.parametrize("ipr", IPRS[:3] + IPRS[4:], ids=lambda i: type(i).__name__)
def test_arrays(ipr: InflowPerformance) -> None:
    pressures = np.array([[0.95, 0.75], [0.3, 0.0]]) * ipr.reservoir_pressure
    rates = ipr.rate(pressures)
    assert isinstance(rates, np.ndarray)
    assert rates.shape == (2, 2)
    assert rates[0, 1] == pytest.approx(ipr.rate(pressures[0, 1]))
    assert isinstance(ipr.rate(pressures[0, 1]), float)
    np.testing.assert_allclose(
        ipr.pressure(rates), pressures, rtol=1e-7, atol=1e-9 * ipr.reservoir_pressure
    )


def test_wiggins_phase_arrays() -> None:
    ipr = WigginsIPR(2000 * PSI, 600 * BPD, max_water_rate=300 * BPD)
    p = np.array([1500.0, 500.0]) * PSI
    np.testing.assert_allclose(ipr.oil_rate(p) + ipr.water_rate(p), ipr.rate(p))


def _ipr(kind: int, p_r: float, scale: float, shape: float, fw: float) -> InflowPerformance:
    """One relationship of each kind from Hypothesis draws."""
    q = scale * BPD
    if kind == 0:
        return LinearIPR(p_r, q / p_r)
    if kind == 1:
        return VogelIPR(p_r, q, flow_efficiency=0.5 + shape * 0.5)  # FE 0.5-1.0
    if kind == 2:
        return FetkovichIPR(p_r, q, exponent=0.5 + shape * 0.5)
    if kind == 3:
        return CompositeIPR(p_r, q / p_r, bubble_point=p_r * (0.3 + shape), water_cut=fw)
    return WigginsIPR(p_r, q * (1.0 - fw), max_water_rate=q * fw + 1e-3 * q)


@settings(max_examples=300, deadline=None)
@given(
    kind=st.integers(0, 4),
    p_r=st.floats(2e6, 5e7),
    scale=st.floats(1.0, 1e4),
    shape=st.floats(0.0, 1.0),
    fw=st.floats(0.0, 1.0),
    frac=st.floats(0.0, 1.0),
)
def test_rate_falls_with_pressure_and_inverts(
    kind: int, p_r: float, scale: float, shape: float, fw: float, frac: float
) -> None:
    ipr = _ipr(kind, p_r, scale, shape, fw)
    pwf = frac * p_r
    q = float(ipr.rate(pwf))
    assert 0.0 <= q <= ipr.max_rate * (1 + 1e-12)
    assert float(ipr.rate(min(pwf + 0.01 * p_r, p_r))) <= q * (1 + 1e-12)
    assert float(ipr.pressure(q)) == pytest.approx(pwf, rel=1e-6, abs=1e-6 * p_r)


RADIAL: dict[str, Any] = {
    "permeability": np.array([1e-14, 5e-14, 2e-13]),
    "thickness": 10.0,
    "viscosity": np.array([[1e-3], [5e-3]]),
    "volume_factor": 1.2,
    "drainage_radius": 300.0,
    "wellbore_radius": 0.1,
    "skin": np.array([-2.0, 0.0, 5.0]),
}


def test_radial_productivity_index_array_matches_scalar() -> None:
    out = radial_productivity_index(**RADIAL)
    assert isinstance(out, np.ndarray)
    assert out.shape == (2, 3)
    for i in range(2):
        for j in range(3):
            one = radial_productivity_index(
                permeability=float(RADIAL["permeability"][j]),
                thickness=10.0,
                viscosity=float(RADIAL["viscosity"][i, 0]),
                volume_factor=1.2,
                drainage_radius=300.0,
                wellbore_radius=0.1,
                skin=float(RADIAL["skin"][j]),
            )
            assert out[i, j] == pytest.approx(one, rel=1e-13)
    with pytest.raises(ValueError, match="must be positive"):
        radial_productivity_index(**{**RADIAL, "skin": np.array([-10.0, 0.0, 0.0])})
    with pytest.raises(ValueError, match="permeability must be positive"):
        radial_productivity_index(**{**RADIAL, "permeability": np.array([1e-14, 0.0, 1e-14])})


@settings(max_examples=100, deadline=None)
@given(
    st.lists(st.floats(1e-16, 1e-11), min_size=1, max_size=10),
    st.floats(1.0, 100.0),
    st.floats(1e-4, 0.1),
    st.floats(0.0, 10.0),
)
def test_radial_productivity_index_properties(
    perms: list[float], thickness: float, viscosity: float, skin: float
) -> None:
    """Proportional to k h, inversely to μ; damage (positive skin) lowers it."""
    k = np.array(perms)
    common = {
        "volume_factor": 1.2,
        "drainage_radius": 300.0,
        "wellbore_radius": 0.1,
    }
    j = radial_productivity_index(
        permeability=k, thickness=thickness, viscosity=viscosity, skin=skin, **common
    )
    doubled = radial_productivity_index(
        permeability=2.0 * k, thickness=thickness, viscosity=2.0 * viscosity, skin=skin, **common
    )
    np.testing.assert_allclose(doubled, j, rtol=1e-14)
    damaged = radial_productivity_index(
        permeability=k, thickness=thickness, viscosity=viscosity, skin=skin + 1.0, **common
    )
    assert np.all(damaged < j)
