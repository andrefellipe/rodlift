"""Ends of the charts of the flow methods: what is said beyond them (#201, #217).

A published chart ends somewhere. Beyond an end rodlift takes the value of the end (the
holdup charts of Eaton and of Hagedorn & Brown, Hughmark's curve) or the straight line
through the last two points (Dukler's holdup chart, Thom's multiplier in the Griffith, Lau,
Hon & Pearson method, Yocum's friction chart), and the number is the one it always was.
What is new is that the method says so, with a ``CorrelationRangeWarning`` whose text is
the same for every state, so that a traverse says it once. The original Hagedorn & Brown
method also says when the holdup of its charts is below the no-slip holdup.

The ends are those of the figures: Brill & Beggs (1991), Figs. 3.6 to 3.8 (Hagedorn &
Brown; Figs. 4.2 to 4.4 of Brill & Mukherjee 1999), 4.2 (Eaton), 4.4 (Dukler) and 4.11
(Hughmark); Fig. 6 of Griffith, Lau, Hon & Pearson (1973); Fig. 7 of Yocum (1973).

For each end there are here the flows on its two sides (nothing said inside, the text
outside, at the line of the caller) and the value outside; properties that tie each text
to the variable of its chart, computed here in SI units; and a sample of wells and lines
with the shares that *Scope and limitations* quotes.
"""

from __future__ import annotations

import dataclasses
import math
import random
import warnings
from collections.abc import Callable, Iterator
from functools import cache, partial
from typing import Any, Final

import numpy as np
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from rodlift import units as u
from rodlift.exceptions import ConvergenceWarning, CorrelationRangeWarning
from rodlift.flow import (
    CorrelationName,
    FlowRegime,
    FlowState,
    GradientResult,
    get_correlation,
    pressure_gradient,
)
from rodlift.flow import holdup as hu
from rodlift.flow._field import to_field
from rodlift.flow.correlations import hagedorn_brown as hb
from rodlift.flow.correlations import orkiszewski as ork
from rodlift.flow.correlations import pearson as pe
from rodlift.flow.correlations import yocum as yo
from rodlift.pvt import BlackOil
from rodlift.traverse import Pipe, TraverseResult, pressure_traverse

G: Final = 9.80665

EATON_BELOW: Final = "Eaton's holdup chart starts at an abscissa of 0.001"
EATON_ABOVE: Final = "Eaton's holdup chart ends at an abscissa of 10"
MINAMI_BRILL_BELOW: Final = "Minami & Brill holdup below the gas velocity numbers of its data"
HUGHMARK_BELOW: Final = "Hughmark's curve of the flow factor K starts at Z = 1"
HUGHMARK_ABOVE: Final = "Hughmark's curve of the flow factor K ends at Z = 100"
DUKLER_BELOW_RE: Final = "Dukler's holdup chart has no curve below a Reynolds number of 100"
DUKLER_ABOVE_RE: Final = "Dukler's holdup chart ends at the curve of an infinite Reynolds number"
DUKLER_BELOW_FRACTION: Final = "Dukler's holdup chart starts at a no-slip liquid fraction of 0.001"
THOM_BELOW: Final = "starts at a liquid 5.3 times as dense as the gas"
THOM_ABOVE: Final = "ends at a liquid 794 times as dense as the gas"
YOCUM_BELOW: Final = "Yocum's friction chart starts at a Froude number squared of 0.02"
HB_VISCOSITY: Final = "covers liquid viscosity numbers from 0.002 to 0.49"
HB_SECONDARY: Final = "the chart of the secondary correction ends at an abscissa of 0.089"
HB_HOLDUP_BELOW: Final = "the holdup chart starts at an abscissa of 2.3e-6"
HB_HOLDUP_ABOVE: Final = "the holdup chart ends at an abscissa of 5.2e-3"
HB_NO_SLIP: Final = "the holdup of the charts is below the no-slip holdup"
ORK_NO_SLIP: Final = "the slug density is below the no-slip density"
ORK_GAS: Final = "the slug density is below the density of the gas"
ORK_LIQUID: Final = "the slug density is above the density of the liquid"
ORK_SLOW: Final = "Orkiszewski: the Taylor bubble rises at a bubble Reynolds number below 485"
CHI_SLOW: Final = "Chierici et al.: the Taylor bubble rises at a bubble Reynolds number below 485"

TEXTS: Final = {
    "eaton": (hu._EATON_BELOW, hu._EATON_ABOVE),
    "hughmark": (hu._HUGHMARK_BELOW, hu._HUGHMARK_ABOVE),
    "dukler": (hu._DK_BELOW_REYNOLDS, hu._DK_ABOVE_REYNOLDS, hu._DK_BELOW_FRACTION),
    "pearson": (pe._DENSER_GAS, pe._LIGHTER_GAS, pe._LAMINAR_SLUG),
    "yocum": (yo._BELOW_CHART,),
    "hagedorn_brown": (
        hb._OUTSIDE_VISCOSITY_NUMBERS,
        hb._ABOVE_SECONDARY_CHART,
        hb._BELOW_HOLDUP_CHART,
        hb._ABOVE_HOLDUP_CHART,
        hb._BELOW_NO_SLIP,
    ),
    "orkiszewski": (
        ork._BELOW_NO_SLIP,
        ork._BELOW_GAS,
        ork._ABOVE_LIQUID,
        ork._SLOW_BUBBLE["orkiszewski"],
    ),
    "chierici": (ork._SLOW_BUBBLE["chierici"],),
}
"""Every text that a holdup or a method of this module can say, whatever the state."""


def _flow(vsl: float, vsg: float, **kw: float) -> FlowState:
    """Oil and gas in a level 100 mm steel pipe at 5 MPa, unless told otherwise."""
    values: dict[str, Any] = {
        "rho_l": 850.0,
        "rho_g": 40.0,
        "mu_l": 2.0e-3,
        "mu_g": 1.3e-5,
        "sigma": 0.025,
        "diameter": 0.1,
        "roughness": 4.6e-5,
        "inclination": 0.0,
        "pressure": 5.0e6,
        "temperature": 330.0,
        "gas_sg": 0.7,
        "z": 0.9,
        "gas_liquid_ratio": 100.0,
        "liquid_sg_standard": 0.85,
    }
    values.update(kw)
    return FlowState(vsl=vsl, vsg=vsg, **values)


def _said(call: Callable[[], object]) -> list[str]:
    """The texts of the range warnings of one call, in their order."""
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        call()
    assert all(w.category is CorrelationRangeWarning for w in record), record
    return [str(w.message) for w in record]


def _settles(call: Callable[[], object]) -> bool:
    """Whether the successive substitution of a holdup settles in its 200 passes.

    One that does not says so (a ``ConvergenceWarning``) and returns its last pass, with
    nothing said of the ends of the chart.
    """
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        call()
    return not any(w.category is ConvergenceWarning for w in record)


def _quiet(call: Callable[[], Any]) -> Any:
    """The value of a call, whatever it says."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        return call()


def _says_once(call: Callable[[], Any], text: str) -> Any:
    """The value of a call that says ``text``, once and at the line of its caller."""
    with pytest.warns(CorrelationRangeWarning, match=text) as record:
        value = call()
    assert len(record) == 1, [str(w.message) for w in record]
    assert record[0].filename == __file__
    return value


# --------------------------------------------------------------------------- #
# The variables of the charts, in SI units
# --------------------------------------------------------------------------- #
def _numbers(s: FlowState) -> tuple[float, float, float, float]:
    """The numbers of Duns & Ros: liquid velocity, gas velocity, diameter, liquid viscosity."""
    velocity = (s.rho_l / (G * s.sigma)) ** 0.25
    return (
        s.vsl * velocity,
        s.vsg * velocity,
        s.diameter * math.sqrt(s.rho_l * G / s.sigma),
        s.mu_l * (G / (s.rho_l * s.sigma**3)) ** 0.25,
    )


def _eaton_group(s: FlowState) -> float:
    """Abscissa of Eaton's holdup chart (Brill & Beggs 1991, Fig. 4.2)."""
    n_lv, n_gv, n_d, n_l = _numbers(s)
    base = 14.65 * u.PSI
    return float(
        n_lv**0.575 / (n_gv * n_d**0.0277) * (s.pressure / base) ** 0.05 * (n_l / 0.00226) ** 0.1
    )


def _hughmark_z(s: FlowState, holdup: float) -> float:
    """Hughmark's ``Z = Re^(1/6) Fr^(1/8) / λ^(1/4)`` with the viscosity of a holdup."""
    viscosity = s.mu_l * holdup + s.mu_g * (1.0 - holdup)
    reynolds = s.rho_ns * s.vm * s.diameter / viscosity
    froude = s.vm**2 / (G * s.diameter)
    return float(reynolds ** (1.0 / 6.0) * froude**0.125 / s.no_slip_holdup**0.25)


def _dukler_reynolds(s: FlowState, holdup: float) -> float:
    """Reynolds number of Dukler's chart, ``d v_m ρ_k / μ_ns``, with a holdup."""
    lam = s.no_slip_holdup
    rho_k = s.rho_l * lam**2 / holdup + s.rho_g * (1.0 - lam) ** 2 / (1.0 - holdup)
    return float(s.diameter * s.vm * rho_k / (s.mu_l * lam + s.mu_g * (1.0 - lam)))


def _hagedorn_brown_charts(s: FlowState) -> tuple[float, float, float, float]:
    """Hagedorn & Brown: viscosity number, the two abscissas and the holdup of the charts.

    The curves are read with ``numpy.interp``, which holds the value of an end beyond it.
    """
    n_lv, n_gv, n_d, n_l = _numbers(s)
    cn_l = 10.0 ** float(np.interp(math.log10(n_l), hb._CNL_X, hb._CNL_Y))
    secondary = n_gv * n_l**0.38 / n_d**2.14
    psi = float(np.interp(secondary, hb._PSI_X, hb._PSI_Y))
    abscissa = n_lv / n_gv**0.575 * (s.pressure / (14.7 * u.PSI)) ** 0.1 * cn_l / n_d
    over_psi = float(np.interp(math.log10(abscissa * 1.0e5), hb._HL_X, hb._HL_Y))
    return n_l, secondary, abscissa, over_psi * psi


def test_texts_are_those_of_the_modules() -> None:
    """The words that the tests look for are in one text of a module each."""
    looked_for = (
        EATON_BELOW, EATON_ABOVE, HUGHMARK_BELOW, HUGHMARK_ABOVE, DUKLER_BELOW_RE,
        DUKLER_ABOVE_RE, DUKLER_BELOW_FRACTION, THOM_BELOW, THOM_ABOVE, YOCUM_BELOW,
        HB_VISCOSITY, HB_SECONDARY, HB_HOLDUP_BELOW, HB_HOLDUP_ABOVE, HB_NO_SLIP,
        ORK_NO_SLIP, ORK_GAS, ORK_LIQUID, ORK_SLOW, CHI_SLOW,
    )  # fmt: skip
    texts = [text for group in TEXTS.values() for text in group]
    assert len(texts) == len(set(texts)) == len(looked_for) + 1  # and laminar slug flow
    for words in looked_for:
        assert sum(words in text for text in texts) == 1, words
    # The ends that the texts name are those of the tables.
    assert hu._EATON_RANGE == (0.001, 10.0)
    assert (hu._EATON_HL[0], hu._EATON_HL[-1]) == (0.0091, 0.9682)
    assert hu._HUGHMARK_RANGE == (1.0, 100.0)
    assert hu._hughmark_k(1.0) == pytest.approx(0.11, abs=0.005)
    assert hu._hughmark_k(100.0) == pytest.approx(0.98, abs=0.005)
    assert (hu._DK_RE[0], hu._DK_RE[-1], hu._DK_LAM[0]) == (100.0, 1.0e7, 0.001)
    assert 10.0 ** pe._S_LOG_RATIO[0] == pytest.approx(5.3, abs=0.05)
    assert 10.0 ** pe._S_LOG_RATIO[-1] == pytest.approx(794.0, abs=0.5)
    assert yo._FROUDE[0] == 0.02
    assert 10.0 ** hb._CNL_X[0] == pytest.approx(0.002, abs=5e-5)
    assert 10.0 ** hb._CNL_X[-1] == pytest.approx(0.49, abs=0.005)
    assert (hb._PSI_X[-1], hb._PSI_Y[-1]) == pytest.approx((0.089, 1.81), abs=0.002)
    assert 10.0 ** hb._HL_X[0] * 1e-5 == pytest.approx(2.3e-6, rel=0.02)
    assert 10.0 ** hb._HL_X[-1] * 1e-5 == pytest.approx(5.2e-3, rel=0.02)
    assert (hb._HL_Y[0], hb._HL_Y[-1]) == pytest.approx((0.049, 0.966), abs=0.0006)


# --------------------------------------------------------------------------- #
# Eaton's holdup chart
# --------------------------------------------------------------------------- #
def _with_eaton_group(group: float, vsl: float) -> FlowState:
    """A flow whose holdup group is ``group``: the group goes as the inverse of the gas."""
    s = _flow(vsl, 1.0)
    s = dataclasses.replace(s, vsg=_eaton_group(s) / group)
    assert _eaton_group(s) == pytest.approx(group, rel=1e-12)
    return s


def test_eaton_holdup_is_held_at_the_end_of_its_chart() -> None:
    """Above an abscissa of 10 the holdup is that of the end, 0.968, however little the gas."""
    inside, outside, far = (_with_eaton_group(group, 3.0) for group in (9.9, 10.1, 1000.0))
    assert _said(lambda: hu.eaton(inside)) == []
    assert hu.eaton(inside) == pytest.approx(0.9682, abs=1e-3)
    assert hu.eaton(inside) < 0.9682
    assert _says_once(lambda: hu.eaton(outside), EATON_ABOVE) == pytest.approx(0.9682, rel=1e-12)
    assert _says_once(lambda: hu.eaton(far), EATON_ABOVE) == pytest.approx(0.9682, rel=1e-12)
    assert far.no_slip_holdup > 0.9996  # a pipe all but full, and a holdup of 0.968


def test_eaton_holdup_is_held_at_the_start_of_its_chart() -> None:
    """Below an abscissa of 0.001, the holdup of the start, 0.009.

    The liquid is then less than a part in a thousand of the flow, which
    ``pressure_gradient`` takes for gas alone: the end is met by the holdup function.
    """
    inside, outside = (_with_eaton_group(group, 1e-4) for group in (0.00101, 0.00099))
    assert outside.no_slip_holdup < inside.no_slip_holdup < 0.001
    assert _said(lambda: hu.eaton(inside)) == []
    assert hu.eaton(inside) == pytest.approx(0.0091, rel=1e-12)  # the chart is level there
    assert _says_once(lambda: hu.eaton(outside), EATON_BELOW) == pytest.approx(0.0091, rel=1e-12)
    # The equation of Minami & Brill has the same group and is not a chart: it says nothing
    # of these ends, and of the slow gas of the second flow what it says of its own data.
    assert _said(lambda: hu.minami_brill(outside)) == []
    slow_gas = _with_eaton_group(1000.0, 3.0)
    assert _numbers(slow_gas)[1] < 1.85
    assert _says_once(lambda: hu.minami_brill(slow_gas), MINAMI_BRILL_BELOW) < 1.0


def test_minami_brill_says_the_start_of_its_data_from_there_down() -> None:
    """Gas velocity numbers on the two sides of 1.85, the lowest of the data."""
    flow = _flow(1.0, 1.0)
    inside, outside = (
        dataclasses.replace(flow, vsg=number / _numbers(flow)[1]) for number in (1.855, 1.845)
    )
    assert _said(lambda: hu.minami_brill(inside)) == []
    holdup = _says_once(lambda: hu.minami_brill(outside), MINAMI_BRILL_BELOW)
    assert holdup == pytest.approx(hu.minami_brill(inside), rel=1e-3)  # nothing jumps there


@pytest.mark.parametrize("method", ["eaton", "dukler_eaton"])
def test_methods_with_eaton_holdup_say_its_end(method: CorrelationName) -> None:
    inside, outside = (_with_eaton_group(group, 3.0) for group in (9.9, 10.1))
    assert 0.001 < outside.no_slip_holdup < 0.999  # two phases for ``pressure_gradient``
    assert EATON_ABOVE not in " ".join(_said(lambda: pressure_gradient(inside, method=method)))
    texts = _said(lambda: pressure_gradient(outside, method=method))
    assert sum(EATON_ABOVE in text for text in texts) == 1
    assert _quiet(lambda: pressure_gradient(outside, method=method)).holdup == pytest.approx(
        0.9682, rel=1e-12
    )


@pytest.mark.parametrize("method", ["eaton", "dukler_eaton"])
def test_methods_say_an_end_once_for_a_state_and_the_ends_of_its_segment(
    method: CorrelationName,
) -> None:
    """The acceleration term reads the holdup at the two ends of the segment as well."""
    s = _with_eaton_group(10.5, 3.0)
    upstream, downstream = (  # 1 % more and 1 % less pressure, and the gas with it
        dataclasses.replace(s, pressure=s.pressure * k, vsg=s.vsg / k, rho_g=s.rho_g * k)
        for k in (1.01, 0.99)
    )
    assert min(_eaton_group(end) for end in (s, upstream, downstream)) > 10.0
    segment = dataclasses.replace(s, upstream=upstream, downstream=downstream, segment_length=10.0)
    texts = _said(lambda: pressure_gradient(segment, method=method))
    assert sum(EATON_ABOVE in text for text in texts) == 1
    assert len(texts) == len(set(texts))
    with_ends = _quiet(lambda: pressure_gradient(segment, method=method))
    assert with_ends.acceleration > 0.0  # the gas expands along the segment
    assert _quiet(lambda: pressure_gradient(s, method=method)).acceleration == 0.0


# --------------------------------------------------------------------------- #
# Hughmark's curve
# --------------------------------------------------------------------------- #
def _crossing(reading: Callable[[float], float], target: float, low: float, high: float) -> float:
    """Where between ``low`` and ``high`` a reading that rises crosses ``target``."""
    assert reading(low) < target < reading(high)
    for _ in range(200):
        middle = math.sqrt(low * high)
        if reading(middle) < target:
            low = middle
        else:
            high = middle
    return math.sqrt(low * high)


def test_hughmark_factor_is_held_at_the_ends_of_its_curve() -> None:
    """``K`` of ``Z = 1`` below it and of ``Z = 100`` above it: 0.113 and 0.980."""

    def at(velocity: float, fraction: float, **kw: float) -> FlowState:
        return _flow(velocity * fraction, velocity * (1.0 - fraction), **kw)

    def z(s: FlowState) -> float:
        return _hughmark_z(s, _quiet(lambda: hu.hughmark(s)))

    # A slow flow of a viscous liquid, and a fast flow of gas with a little liquid.
    slow = _crossing(lambda v: z(at(v, 0.9, mu_l=0.5)), 1.0, 1e-4, 1.0)
    fast = _crossing(lambda v: z(at(v, 0.002)), 100.0, 1.0, 300.0)
    assert slow == pytest.approx(0.124, rel=0.05)  # m/s
    assert fast == pytest.approx(17.0, rel=0.05)
    for velocity, fraction, kw, text, factor in (
        (slow, 0.9, {"mu_l": 0.5}, HUGHMARK_BELOW, 0.1128159),
        (fast, 0.002, {}, HUGHMARK_ABOVE, 0.980296),
    ):
        toward_the_curve = 1.02 if text is HUGHMARK_BELOW else 1.0 / 1.02
        inside = at(velocity * toward_the_curve, fraction, **kw)
        outside = at(velocity / toward_the_curve, fraction, **kw)
        assert _said(partial(hu.hughmark, inside)) == []
        held = _says_once(partial(hu.hughmark, outside), text)
        assert held == pytest.approx(1.0 - factor * (1.0 - fraction), rel=1e-6)
        texts = _said(partial(pressure_gradient, outside, method="dukler_hughmark"))
        assert sum(text in said for said in texts) == 1


# --------------------------------------------------------------------------- #
# Dukler's holdup chart
# --------------------------------------------------------------------------- #
def _dukler_line(reynolds: float, column: int, rows: tuple[int, int]) -> float:
    """The holdup on the straight line through two curves of the chart, at one of its
    no-slip fractions."""
    r0, r1 = (float(hu._DK_RE[row]) for row in rows)
    v0, v1 = (float(hu._DK_LOG_HL[row, column]) for row in rows)
    return float(10.0 ** (v0 + (v1 - v0) / (r1 - r0) * (reynolds - r0)))


def test_dukler_chart_is_extended_below_its_lowest_curve() -> None:
    """Below a Reynolds number of 100, the line through the curves of 100 and 500."""
    fraction, column = 0.1, 9
    assert hu._DK_LAM[column] == fraction

    def at(velocity: float) -> FlowState:
        return _flow(velocity * fraction, velocity * (1.0 - fraction), mu_l=0.5, mu_g=2e-5)

    def reynolds(velocity: float) -> float:
        s = at(velocity)
        return _dukler_reynolds(s, _quiet(lambda: hu.dukler(s)))

    velocity = _crossing(reynolds, 100.0, 1e-3, 10.0)
    inside, outside = at(velocity * 1.05), at(velocity / 1.05)
    assert _said(lambda: hu.dukler(inside)) == []
    held = _says_once(lambda: hu.dukler(outside), DUKLER_BELOW_RE)
    re = _dukler_reynolds(outside, held)
    assert 90.0 < re < 100.0
    assert held == pytest.approx(_dukler_line(re, column, (0, 1)), rel=1e-6)
    assert held > 0.68  # above the curve of 100, which has 0.68 at this fraction
    # At rest the line gives 0.724: the holdup rises by 6 % from the lowest curve.
    assert _dukler_line(0.0, column, (0, 1)) == pytest.approx(0.724, abs=0.001)
    texts = _said(lambda: pressure_gradient(outside, method="dukler"))
    assert sum(DUKLER_BELOW_RE in text for text in texts) == 1


def test_dukler_chart_is_extended_beyond_its_last_curve() -> None:
    """Above 10⁷, where the curve of an infinite Reynolds number is read.

    That curve is the no-slip holdup, and the line through it and the curve of 200,000
    goes on below it: a holdup under the no-slip one, which the method says.
    """
    fraction, column = 0.1, 9

    def at(velocity: float) -> FlowState:
        return _flow(
            velocity * fraction, velocity * (1.0 - fraction), diameter=0.5, rho_g=150.0, mu_l=3e-4
        )

    def reynolds(velocity: float) -> float:
        s = at(velocity)
        return _dukler_reynolds(s, _quiet(lambda: hu.dukler(s)))

    velocity = _crossing(reynolds, 1.0e7, 0.1, 100.0)
    inside, outside = at(velocity / 1.05), at(velocity * 1.5)
    assert _said(lambda: hu.dukler(inside)) == []
    assert hu.dukler(inside) > 0.105  # the last curve has 0.105 at this fraction
    held = _says_once(lambda: hu.dukler(outside), DUKLER_ABOVE_RE)
    re = _dukler_reynolds(outside, held)
    assert re > 1.4e7
    assert held == pytest.approx(_dukler_line(re, column, (9, 10)), rel=1e-6)
    assert held < 0.105
    assert held < outside.no_slip_holdup


def test_dukler_chart_is_extended_below_its_first_fraction() -> None:
    """A no-slip liquid fraction under 0.001: gas alone for ``pressure_gradient``."""
    inside, outside = _flow(0.0101, 10.0), _flow(0.0099, 10.0)
    assert outside.no_slip_holdup < 0.001 < inside.no_slip_holdup
    assert _said(lambda: hu.dukler(inside)) == []
    held = _says_once(lambda: hu.dukler(outside), DUKLER_BELOW_FRACTION)
    assert held == pytest.approx(hu.dukler(inside), rel=0.05)
    assert _said(lambda: pressure_gradient(outside, method="dukler")) == []


# --------------------------------------------------------------------------- #
# Thom's multiplier in the Griffith, Lau, Hon & Pearson method
# --------------------------------------------------------------------------- #
def _thom_line(log_ratio: float, quality_row: int, columns: tuple[int, int]) -> float:
    """The multiplier on the straight line through two columns of the chart."""
    x0, x1 = (pe._S_LOG_RATIO[column] for column in columns)
    y0, y1 = (pe._S_TABLE[quality_row][column] for column in columns)
    return float(10.0 ** (y0 + (y1 - y0) / (x1 - x0) * (log_ratio - x0)))


def _multiplier(s: FlowState, result: GradientResult) -> float:
    """The friction of the method over that of the liquid alone at the mass flux."""
    flux = s.rho_l * s.vsl + s.rho_g * s.vsg
    factor = 0.184 * (flux * s.diameter / s.mu_l) ** -0.2
    return float(result.friction / (factor * flux**2 / (2.0 * s.rho_l * s.diameter)))


@pytest.mark.parametrize(
    ("ratio", "text", "columns"),
    [(10.0**0.722, THOM_BELOW, (0, 1)), (10.0**2.9, THOM_ABOVE, (6, 7))],
)
def test_thom_multiplier_is_extended_beyond_its_chart(
    ratio: float, text: str, columns: tuple[int, int]
) -> None:
    """Beyond a density ratio of 5.3 or of 794, the line through the last two columns."""
    quality, row = 0.10, 10
    assert pe._S_QUALITY[row] == 100.0 * quality
    toward_the_chart = 1.01 if text is THOM_BELOW else 1.0 / 1.01

    def at(density_ratio: float) -> FlowState:
        rho_g = 850.0 / density_ratio
        flux = 600.0  # kg/(m² s): turbulent, so that nothing is said of laminar slug flow
        return _flow(
            (1.0 - quality) * flux / 850.0, quality * flux / rho_g, rho_g=rho_g,
            inclination=math.pi / 2,
        )  # fmt: skip

    inside, outside, far = (
        at(ratio * toward_the_chart),
        at(ratio / toward_the_chart),
        at(ratio / toward_the_chart**60),
    )
    assert _said(lambda: pe.pearson(inside)) == []
    for s in (outside, far):
        result = _says_once(partial(pe.pearson, s), text)
        line = _thom_line(math.log10(s.rho_l / s.rho_g), row, columns)
        assert _multiplier(s, result) == pytest.approx(line, rel=1e-9)
    on_the_chart = _multiplier(inside, pe.pearson(inside))
    assert _multiplier(outside, _quiet(lambda: pe.pearson(outside))) == pytest.approx(
        on_the_chart, rel=0.03
    )
    texts = _said(lambda: pressure_gradient(outside, method="pearson"))
    assert sum(text in said for said in texts) == 1


def test_thom_multiplier_below_its_chart_falls_under_that_of_the_liquid() -> None:
    """With a gas denser than the chart has, the line goes under 1, the liquid alone.

    With 10 % of gas by mass it gives 1.07 at the end of the chart, 1 at a density ratio
    of 4.7 and 0.36 for equal densities; with all of the flow as gas, 2.84, 1 at a ratio
    of 2.8, and 0.17. At the other end, 45 and 676 at a ratio of 794, and 51 and 847 at
    1,000.
    """
    for row, at_the_end, one_at, equal, last, thousand in (
        (10, 1.074, 4.73, 0.357, 45.0, 50.8),
        (20, 2.838, 2.84, 0.171, 676.0, 847.0),
    ):
        assert _thom_line(0.722, row, (0, 1)) == pytest.approx(at_the_end, abs=0.001)
        assert _thom_line(math.log10(one_at), row, (0, 1)) == pytest.approx(1.0, abs=0.005)
        assert _thom_line(0.0, row, (0, 1)) == pytest.approx(equal, abs=0.001)
        assert _thom_line(2.9, row, (6, 7)) == pytest.approx(last, rel=0.001)
        assert _thom_line(3.0, row, (6, 7)) == pytest.approx(thousand, rel=0.001)


# --------------------------------------------------------------------------- #
# Yocum's friction chart
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("diameter", "curve", "per_decade"), [(0.1, yo._F_6IN, 1.012), (0.25, yo._F_8IN, 0.648)]
)
def test_yocum_chart_is_extended_below_its_start(
    diameter: float, curve: tuple[float, ...], per_decade: float
) -> None:
    """Below a Froude number squared of 0.02, the line through the first two points.

    On that line the friction factor rises as the flow slows, nearly as the inverse of
    the velocity squared for the 6-in. curve: a tenth of the Froude number squared has
    1.2 % more friction on that curve, and 35 % less on the 8-in. one.
    """

    def at(froude_squared: float) -> FlowState:
        velocity = math.sqrt(froude_squared * G * diameter)
        return _flow(0.5 * velocity, 0.5 * velocity, diameter=diameter)

    def friction_factor(s: FlowState, result: GradientResult) -> float:
        return float(result.friction * 2.0 * s.diameter / (s.rho_ns * s.vm**2))

    inside, outside, slower = at(0.0202), at(0.0198), at(0.00198)
    assert _said(lambda: pressure_gradient(inside, method="yocum")) == []
    slope = math.log10(curve[1] / curve[0]) / math.log10(yo._FROUDE[1] / yo._FROUDE[0])
    for s, froude_squared in ((outside, 0.0198), (slower, 0.00198)):
        result = _says_once(partial(pressure_gradient, s, method="yocum"), YOCUM_BELOW)
        line = curve[0] * (froude_squared / 0.02) ** slope
        assert friction_factor(s, result) == pytest.approx(line, rel=1e-9)
    assert friction_factor(inside, pressure_gradient(inside, method="yocum")) == pytest.approx(
        curve[0], rel=0.02
    )
    with_a_tenth = _quiet(lambda: pressure_gradient(slower, method="yocum")).friction
    assert with_a_tenth / _quiet(
        lambda: pressure_gradient(outside, method="yocum")
    ).friction == pytest.approx(per_decade, abs=0.002)


def test_yocum_says_nothing_where_its_chart_is_not_read() -> None:
    """From a Froude number squared of 4 up the factor is that of Colebrook."""
    velocity = math.sqrt(5.0 * G * 0.1)
    assert (
        _said(lambda: pressure_gradient(_flow(0.5 * velocity, 0.5 * velocity), method="yocum"))
        == []
    )


# --------------------------------------------------------------------------- #
# Hagedorn & Brown
# --------------------------------------------------------------------------- #
def _well(vsl: float, vsg: float, **kw: float) -> FlowState:
    """A flow in a vertical 62 mm tubing."""
    return _flow(vsl, vsg, **{"diameter": 0.062, "inclination": math.pi / 2, **kw})


def _hb_texts(s: FlowState, method: CorrelationName = "hagedorn_brown") -> list[str]:
    return _said(lambda: get_correlation(method)(s))


def _hb_holdup(s: FlowState) -> float:
    return float(_quiet(lambda: hb.hagedorn_brown(s)).holdup)


VISCOUS: Final = {"diameter": 0.03, "mu_l": 0.05}
DENSE: Final = {"diameter": 0.03, "mu_l": 0.09, "pressure": 2.0e7, "rho_g": 160.0}


def test_hagedorn_brown_holdup_is_that_of_the_charts_held_at_their_ends() -> None:
    """The three charts read here with ``numpy.interp``, on the two sides of every end."""
    flows = {
        "inside": _well(0.5, 2.0),
        "thin liquid": _well(0.5, 2.0, mu_l=2.5e-4),
        "thick liquid": _well(0.5, 2.0, mu_l=0.5),
        "fast gas in a small pipe": _well(0.5, 60.0, diameter=0.03, mu_l=0.05),
        "little liquid": _well(0.01, 5.0),
        "little gas": _well(3.0, 0.02),
    }
    expected = {
        "inside": [],
        "thin liquid": [HB_VISCOSITY],
        "thick liquid": [HB_VISCOSITY],
        "fast gas in a small pipe": [HB_SECONDARY],
        "little liquid": [HB_HOLDUP_BELOW],
        "little gas": [HB_HOLDUP_ABOVE],
    }
    for name, s in flows.items():
        n_l, secondary, abscissa, holdup = _hagedorn_brown_charts(s)
        outside = [
            not 10.0 ** hb._CNL_X[0] <= n_l <= 10.0 ** hb._CNL_X[-1],
            secondary > hb._PSI_X[-1],
            abscissa * 1e5 < 10.0 ** hb._HL_X[0],
            abscissa * 1e5 > 10.0 ** hb._HL_X[-1],
        ]
        texts = [text for text in _hb_texts(s) if HB_NO_SLIP not in text]
        assert [any(words in text for text in texts) for words in (
            HB_VISCOSITY, HB_SECONDARY, HB_HOLDUP_BELOW, HB_HOLDUP_ABOVE
        )] == outside, name  # fmt: skip
        assert len(texts) == len(expected[name]) == sum(outside), name
        assert _hb_holdup(s) == pytest.approx(min(holdup, 1.0), rel=2e-3), name


@pytest.mark.parametrize(
    ("text", "outside_it", "inside_it"),
    [
        # A liquid of 0.379 and of 94.3 mPa·s has the viscosity numbers of the two ends.
        (HB_VISCOSITY, {"mu_l": 3.75e-4}, {"mu_l": 3.83e-4}),
        (HB_VISCOSITY, {"mu_l": 0.0953}, {"mu_l": 0.0934}),
        # The correction ends at 8.64 m/s of gas in this 30 mm pipe with 50 mPa·s.
        (HB_SECONDARY, {"vsg": 8.72, **VISCOUS}, {"vsg": 8.55, **VISCOUS}),
        # The holdup chart starts at 0.0239 m/s of liquid with 5 m/s of gas,
        (HB_HOLDUP_BELOW, {"vsl": 0.0236, "vsg": 5.0}, {"vsl": 0.0242, "vsg": 5.0}),
        # and ends at 0.720 m/s of a liquid of 90 mPa·s with a quarter as much gas, in a
        # 30 mm pipe at 20 MPa: outside bubble flow, where the modified method reads it.
        (
            HB_HOLDUP_ABOVE,
            {"vsl": 0.734, "vsg": 0.1835, **DENSE},
            {"vsl": 0.706, "vsg": 0.1765, **DENSE},
        ),
    ],
)
def test_hagedorn_brown_says_each_end_from_the_end_on(
    text: str, outside_it: dict[str, float], inside_it: dict[str, float]
) -> None:
    """Flows 2 to 4 % apart on the two sides of an end: the text on one of them only."""
    outside, inside = (
        _well(**{"vsl": 0.5, "vsg": 2.0, **outside_it}),
        _well(**{"vsl": 0.5, "vsg": 2.0, **inside_it}),
    )
    for method in ("hagedorn_brown", "hagedorn_brown_modified"):
        assert not any(text in said for said in _hb_texts(inside, method)), method
        assert sum(text in said for said in _hb_texts(outside, method)) == 1, method
    assert _hb_holdup(outside) == pytest.approx(_hb_holdup(inside), rel=0.02)


def test_hagedorn_brown_holdup_chart_at_its_two_ends() -> None:
    """0.049 at the start whatever the share of the liquid, 0.966 at the end."""
    for vsl in (0.01, 0.001, 0.0001):
        s = _well(vsl, 5.0)
        assert _hb_holdup(s) == pytest.approx(0.048523, rel=1e-12)
        assert _hb_holdup(s) > 20.0 * s.no_slip_holdup  # 24, 240 and 2,400 times
    for vsg in (0.02, 0.002):
        s = _well(3.0, vsg)
        assert _hb_holdup(s) == pytest.approx(0.96601, rel=1e-12)
        assert _hb_holdup(s) < s.no_slip_holdup


def test_hagedorn_brown_says_when_its_holdup_is_below_the_no_slip_one() -> None:
    """The original method only: the modified one takes the no-slip holdup there.

    "Liquid-holdup values obtained from [the charts] are often less than no-slip holdup
    values. This is physically impossible because, for upward multiphase flow, liquid
    cannot travel faster than the gas phase" (Brill & Mukherjee 1999, p. 30).
    """
    below, above = _well(1.0, 1.0), _well(0.05, 5.0)
    assert _hb_holdup(below) == pytest.approx(0.464, abs=0.002)
    assert below.no_slip_holdup == 0.5
    result = _says_once(lambda: pressure_gradient(below, method="hagedorn_brown"), HB_NO_SLIP)
    assert result.holdup < below.no_slip_holdup
    modified = pressure_gradient(below, method="hagedorn_brown_modified")
    assert modified.holdup == pytest.approx(below.no_slip_holdup, rel=1e-12)
    assert modified.elevation / result.elevation == pytest.approx(1.070, abs=0.002)
    assert _hb_holdup(above) > above.no_slip_holdup
    assert _hb_texts(above) == []
    assert _hb_texts(above, "hagedorn_brown_modified") == []


def test_hagedorn_brown_modified_says_nothing_of_charts_that_it_does_not_read() -> None:
    """In bubble flow the holdup is Griffith's, whatever the charts would give."""
    s = _well(3.0, 0.02)
    assert pressure_gradient(s, method="hagedorn_brown_modified").regime is FlowRegime.BUBBLE
    assert _hb_texts(s, "hagedorn_brown_modified") == []
    assert any(HB_HOLDUP_ABOVE in text for text in _hb_texts(s))


# --------------------------------------------------------------------------- #
# A curve that is extended with nothing said
# --------------------------------------------------------------------------- #
def test_lockhart_martinelli_holdup_curve_is_extended_with_nothing_said() -> None:
    """Not one of the charts above, and *Scope and limitations* says so.

    The curve (Brill & Beggs 1991, Fig. 4.8) ends at a Martinelli parameter of 10 with a
    holdup of 0.57. Its last segment is continued, to a full pipe at a parameter of 48.
    """
    end, holdup = 10.0 ** hu._LM_LOG_X[-1], 10.0 ** hu._LM_LOG_HL[-1]
    assert (end, holdup) == pytest.approx((10.0, 0.5703), rel=1e-4)
    slope = (hu._LM_LOG_HL[-1] - hu._LM_LOG_HL[-2]) / (hu._LM_LOG_X[-1] - hu._LM_LOG_X[-2])
    full = end * holdup ** (-1.0 / slope)
    assert full == pytest.approx(47.6, abs=0.1)
    beyond, far = _flow(2.0, 0.3), _flow(2.0, 0.03)
    x_beyond, x_far = (float(hu._martinelli_parameter(to_field(s))[0]) for s in (beyond, far))
    assert end < x_beyond < full < x_far
    assert _said(lambda: hu.lockhart_martinelli(beyond)) == []
    assert hu.lockhart_martinelli(beyond) == pytest.approx(
        holdup * (x_beyond / end) ** slope, rel=1e-9
    )
    assert _said(lambda: hu.lockhart_martinelli(far)) == []
    assert hu.lockhart_martinelli(far) == 1.0


# --------------------------------------------------------------------------- #
# Properties: each text is said where the variable of its chart is beyond the end
# --------------------------------------------------------------------------- #
def _log_uniform(low: float, high: float) -> st.SearchStrategy[float]:
    return st.floats(math.log(low), math.log(high)).map(math.exp)


flows = st.builds(
    FlowState,
    vsl=_log_uniform(1e-6, 20.0),
    vsg=_log_uniform(1e-6, 200.0),
    rho_l=st.floats(600.0, 1100.0),
    rho_g=_log_uniform(0.6, 400.0),
    mu_l=_log_uniform(2e-4, 2.0),
    mu_g=_log_uniform(8e-6, 4e-5),
    sigma=_log_uniform(0.002, 0.08),
    diameter=_log_uniform(0.025, 0.6),
    roughness=_log_uniform(1e-6, 1e-3),
    pressure=_log_uniform(2e5, 6e7),
    inclination=st.sampled_from([0.0, math.pi / 2]),
)


def _beyond(value: float, end: float, margin: float) -> bool | None:
    """Whether a value is above an end, or ``None`` within a margin of it."""
    if abs(value / end - 1.0) < margin:
        return None
    return value > end


def _check(texts: list[str], words: str, beyond: bool | None) -> None:
    """A text is said once where the variable is beyond the end, and not at all inside."""
    if beyond is not None:
        assert sum(words in text for text in texts) == int(beyond), (words, texts)


SLOW_TO_SETTLE: Final = FlowState(
    vsl=math.exp(-2.875),
    vsg=1.0,
    rho_l=1079.0,
    rho_g=1.0,
    mu_l=math.exp(-6.7421875),
    mu_g=math.exp(-11.21875),
    sigma=math.exp(-3.0),
    diameter=math.exp(-1.1484375),
    roughness=math.exp(-7.0),
    pressure=math.exp(13.0),
    inclination=0.0,
)
"""A flow that Hypothesis found after more than 100,000 others: Dukler's substitution
closes on its holdup by a tenth at each pass there, and is 2e-11 from it when it stops."""

BETWEEN_THE_COEFFICIENTS: Final = FlowState(
    vsl=1.0,
    vsg=0.1294175073329333,
    rho_l=818.5,
    rho_g=1.0,
    mu_l=1.0,
    mu_g=math.exp(-11.0),
    sigma=0.0020000000000000005,
    diameter=math.exp(-1.0),
    roughness=math.exp(-7.0),
    pressure=math.exp(13.0),
    inclination=0.0,
)
"""A flow that Hypothesis found (#439), whose gas velocity number is 1.84974 in SI units and
1.85001 with the coefficient in field units that is published, 1.938."""


@settings(max_examples=300, deadline=None)
@given(s=flows)
@example(s=SLOW_TO_SETTLE)
@example(s=BETWEEN_THE_COEFFICIENTS)
def test_holdup_charts_say_their_ends_and_nothing_else(s: FlowState) -> None:
    # Eaton: the group of the flow against 0.001 and 10.
    texts = _said(lambda: hu.eaton(s))
    assert set(texts) <= set(TEXTS["eaton"])
    group = _eaton_group(s)
    below, above = _beyond(group, 0.001, 2e-3), _beyond(group, 10.0, 2e-3)
    _check(texts, EATON_BELOW, None if below is None else not below)
    _check(texts, EATON_ABOVE, above)
    # Minami & Brill: an equation with the same group and no chart, with the gas velocity
    # number of its data against 1.85. The library has the published coefficient of the
    # number in field units, 1.938, which is 1.5e-4 above that of the number in SI units.
    texts = _said(lambda: hu.minami_brill(s))
    _check(texts, MINAMI_BRILL_BELOW, _beyond(1.85, _numbers(s)[1], 2e-3))
    assert len(texts) == sum(MINAMI_BRILL_BELOW in text for text in texts)
    # Hughmark: Z of the holdup that is returned against 1 and 100.
    if _settles(lambda: hu.hughmark(s)):
        texts = _said(lambda: hu.hughmark(s))
        assert set(texts) <= set(TEXTS["hughmark"])
        z = _hughmark_z(s, _quiet(lambda: hu.hughmark(s)))
        below, above = _beyond(z, 1.0, 1e-6), _beyond(z, 100.0, 1e-6)
        _check(texts, HUGHMARK_BELOW, None if below is None else not below)
        _check(texts, HUGHMARK_ABOVE, above)
    # Dukler: the Reynolds number of the holdup that is returned, and the no-slip fraction.
    if _settles(lambda: hu.dukler(s)):
        texts = _said(lambda: hu.dukler(s))
        assert set(texts) <= set(TEXTS["dukler"])
        holdup = _quiet(lambda: hu.dukler(s))
        _check(texts, DUKLER_BELOW_FRACTION, s.no_slip_holdup < 0.001)
        if 0.0011 < holdup < 0.999:  # not held at 0.001 or 1, where the last pass is another
            reynolds = _dukler_reynolds(s, holdup)
            below, above = _beyond(reynolds, 100.0, 1e-6), _beyond(reynolds, 1.0e7, 1e-6)
            _check(texts, DUKLER_BELOW_RE, None if below is None else not below)
            _check(texts, DUKLER_ABOVE_RE, above)


@settings(max_examples=300, deadline=None)
@given(s=flows)
def test_methods_say_their_ends_and_nothing_else(s: FlowState) -> None:
    # Yocum: the Froude number squared against 0.02.
    texts = _said(lambda: yo.yocum(s))
    assert set(texts) <= set(TEXTS["yocum"])
    below = _beyond(s.vm**2 / (G * s.diameter), 0.02, 1e-9)
    _check(texts, YOCUM_BELOW, None if below is None else not below)
    # Griffith, Lau, Hon & Pearson: the density ratio against the two ends of Thom's chart.
    if s.rho_g < s.rho_l:
        texts = _said(lambda: pe.pearson(s))
        assert set(texts) <= set(TEXTS["pearson"])
        ratio = s.rho_l / s.rho_g
        below, above = _beyond(ratio, 10.0**0.722, 1e-9), _beyond(ratio, 10.0**2.9, 1e-9)
        _check(texts, THOM_BELOW, None if below is None else not below)
        _check(texts, THOM_ABOVE, above)
    # Hagedorn & Brown: the three charts, and the holdup against the no-slip one.
    texts = _said(lambda: hb.hagedorn_brown(s))
    assert set(texts) <= set(TEXTS["hagedorn_brown"])
    n_l, secondary, abscissa, holdup = _hagedorn_brown_charts(s)
    low, high = 10.0 ** hb._CNL_X[0], 10.0 ** hb._CNL_X[-1]
    if _beyond(n_l, low, 2e-3) is not None and _beyond(n_l, high, 2e-3) is not None:
        _check(texts, HB_VISCOSITY, not low <= n_l <= high)
        _check(texts, HB_SECONDARY, _beyond(secondary, hb._PSI_X[-1], 2e-3))
        below = _beyond(abscissa * 1e5, 10.0 ** hb._HL_X[0], 5e-3)
        _check(texts, HB_HOLDUP_BELOW, None if below is None else not below)
        _check(texts, HB_HOLDUP_ABOVE, _beyond(abscissa * 1e5, 10.0 ** hb._HL_X[-1], 5e-3))
        result = _quiet(lambda: hb.hagedorn_brown(s))
        assert result.holdup == pytest.approx(min(holdup, 1.0), rel=5e-3)
    result = _quiet(lambda: hb.hagedorn_brown(s))
    if abs(result.holdup / s.no_slip_holdup - 1.0) > 1e-9:
        _check(texts, HB_NO_SLIP, result.holdup < s.no_slip_holdup)
    # The modified method never says that, and its holdup is never below the no-slip one.
    modified = _said(lambda: hb.hagedorn_brown_modified(s))
    assert set(modified) <= set(TEXTS["hagedorn_brown"]) - {hb._BELOW_NO_SLIP}
    held = _quiet(lambda: hb.hagedorn_brown_modified(s)).holdup
    assert held >= s.no_slip_holdup * (1.0 - 1e-12)


# --------------------------------------------------------------------------- #
# How often: a sample of wells and of level lines
# --------------------------------------------------------------------------- #
SAMPLE: Final = 200
TUBING: Final = (0.0506, 0.062, 0.076, 0.1005)
"""Inside diameters of 2 3/8, 2 7/8, 3 1/2 and 4 1/2 in. tubing, m."""
LINE: Final = (0.0525, 0.0779, 0.1023, 0.1541, 0.2027, 0.2545, 0.3032)
"""Inside diameters of 2, 3, 4, 6, 8, 10 and 12 in. line pipe, m."""


class _Draw:
    """Numbers drawn from ``random.Random``, whose ``random()`` is the same everywhere."""

    def __init__(self, seed: int) -> None:
        self._random = random.Random(seed)

    def between(self, low: float, high: float) -> float:
        return low + (high - low) * self._random.random()

    def log_between(self, low: float, high: float) -> float:
        return math.exp(self.between(math.log(low), math.log(high)))

    def one_of(self, values: tuple[float, ...]) -> float:
        return values[int(self._random.random() * len(values))]


def _fluid(draw: _Draw) -> BlackOil:
    return BlackOil(
        api=draw.between(15.0, 45.0),
        gas_sg=draw.between(0.6, 0.9),
        gor=draw.log_between(10.0, 600.0),
        water_cut=draw.between(0.0, 0.95),
    )


def _wells() -> Iterator[dict[str, Any]]:
    """Vertical wells of 800 to 3,500 m: 5 to 800 m³/d of liquid in 2 7/8 in. tubing (in
    proportion to the area in the others), a gas-oil ratio of 10 to 600 m³/m³, 3 to 40 bar
    at the wellhead."""
    draw = _Draw(201)
    for _ in range(SAMPLE):
        diameter = draw.one_of(TUBING)
        yield {
            "pipe": Pipe.vertical_well(depth=draw.between(800.0, 3500.0), diameter=diameter),
            "fluid": _fluid(draw),
            "liquid_rate": draw.log_between(5.0, 800.0) * (diameter / 0.062) ** 2 / 86400.0,
            "pressure": draw.log_between(3e5, 4e6),
            "inlet_temperature": u.degc_to_k(draw.between(50.0, 120.0)),
            "outlet_temperature": u.degc_to_k(draw.between(20.0, 50.0)),
        }


def _lines() -> Iterator[dict[str, Any]]:
    """Level lines of 200 m to 10 km: 20 to 1,500 m³/d of liquid in a 4 in. line (in
    proportion to the area in the others), 2 to 30 bar at the outlet."""
    draw = _Draw(217)
    for _ in range(SAMPLE):
        diameter = draw.one_of(LINE)
        temperature = u.degc_to_k(draw.between(15.0, 60.0))
        yield {
            "pipe": Pipe.straight(draw.log_between(200.0, 10000.0), 0.0, diameter),
            "fluid": _fluid(draw),
            "liquid_rate": draw.log_between(20.0, 1500.0) * (diameter / 0.1023) ** 2 / 86400.0,
            "pressure": draw.log_between(2e5, 3e6),
            "inlet_temperature": temperature,
            "outlet_temperature": temperature,
        }


_Marched = tuple[tuple[int, TraverseResult, tuple[str, ...]], ...]


@cache
def _marched(sample: str, method: CorrelationName) -> _Marched:
    """The traverses of a sample that reach their other end, from the outlet against the
    flow, each with its place in the sample and what was said of it."""
    out = []
    for place, case in enumerate({"lines": _lines, "wells": _wells}[sample]()):
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            result = pressure_traverse(method=method, start="outlet", **case)
        assert result.status in ("ok", "critical_flow")
        if result.status == "ok":
            out.append((place, result, tuple(str(w.message) for w in record)))
    return tuple(out)


def _count(traverses: _Marched, words: str) -> int:
    """Traverses that say a text, each of them once."""
    said = [sum(words in text for text in texts) for _, _, texts in traverses]
    assert set(said) <= {0, 1}
    return sum(said)


LINES_THAT_SAY: Final[dict[CorrelationName, dict[str, int]]] = {
    "eaton": {EATON_BELOW: 0, EATON_ABOVE: 18},
    "dukler_eaton": {EATON_BELOW: 0, EATON_ABOVE: 15},
    "dukler_hughmark": {HUGHMARK_BELOW: 4, HUGHMARK_ABOVE: 0},
    "dukler": {DUKLER_BELOW_RE: 10, DUKLER_ABOVE_RE: 0, DUKLER_BELOW_FRACTION: 0},
    "yocum": {YOCUM_BELOW: 26},
}
"""Of the 200 level lines of the sample, those that say each text."""

WELLS_MARCHED: Final[dict[CorrelationName, int]] = {
    "pearson": 200,
    "hagedorn_brown": 195,
    "hagedorn_brown_modified": 200,
    "orkiszewski": 200,
    "orkiszewski_modified": 200,
    "chierici": 200,
}
"""Wells of the sample, of 200, that a method marches to the bottom: in the others the
flow is critical at the wellhead for the method. The modified method takes the
acceleration term of Duns & Ros (#270), with which none of them is critical. Chierici
et al. march them all; well 170, whose pressure stays where the gradient of the method
jumps for 240 m, took 17,426 steps before the march followed such a jump in long steps
(#268), and takes 100."""

WELLS_THAT_SAY: Final[dict[CorrelationName, dict[str, int]]] = {
    "pearson": {THOM_BELOW: 24, THOM_ABOVE: 0},
    "hagedorn_brown": {
        HB_VISCOSITY: 35, HB_SECONDARY: 1, HB_HOLDUP_BELOW: 0, HB_HOLDUP_ABOVE: 49,
        HB_NO_SLIP: 170,
    },
    "hagedorn_brown_modified": {
        HB_VISCOSITY: 23, HB_SECONDARY: 5, HB_HOLDUP_BELOW: 0, HB_HOLDUP_ABOVE: 0, HB_NO_SLIP: 0,
    },
    "orkiszewski": {ORK_NO_SLIP: 105, ORK_GAS: 6, ORK_LIQUID: 0, ORK_SLOW: 38},
    "orkiszewski_modified": {ORK_NO_SLIP: 0, ORK_GAS: 0, ORK_LIQUID: 0, ORK_SLOW: 38},
    "chierici": {CHI_SLOW: 39},
}  # fmt: skip
"""Of the wells that a method marches, those that say each text."""

SLACK: Final = 2
"""Traverses by which a count may differ on another platform: a flow that only touches
an end can fall on its other side with another rounding."""


@pytest.mark.slow
@pytest.mark.parametrize("method", sorted(LINES_THAT_SAY))
def test_lines_of_the_sample_that_meet_an_end(method: CorrelationName) -> None:
    traverses = _marched("lines", method)
    assert len(traverses) == SAMPLE
    for words, measured in LINES_THAT_SAY[method].items():
        assert abs(_count(traverses, words) - measured) <= SLACK, (method, words)


@pytest.mark.slow
@pytest.mark.parametrize("method", sorted(WELLS_THAT_SAY))
def test_wells_of_the_sample_that_meet_an_end(method: CorrelationName) -> None:
    traverses = _marched("wells", method)
    assert abs(len(traverses) - WELLS_MARCHED[method]) <= SLACK
    for words, measured in WELLS_THAT_SAY[method].items():
        assert abs(_count(traverses, words) - measured) <= SLACK, (method, words)


@pytest.mark.slow
def test_bottomhole_pressure_of_the_original_hagedorn_brown_method_in_the_sample() -> None:
    """What the modified method changes in the bottomhole pressure of the original one.

    It takes the no-slip holdup where that of the charts is lower and Griffith's holdup in
    bubble flow, which add to the pressure, and the acceleration term of Duns & Ros, which
    takes from it.
    """
    by_original = {place: result for place, result, _ in _marched("wells", "hagedorn_brown")}
    marched = {place: result for place, result, _ in _marched("wells", "hagedorn_brown_modified")}
    # Every well that the original method marches; the modified one also marches those in
    # which the flow at the wellhead is critical for the original.
    places = sorted(by_original)
    assert set(places) <= set(marched)
    original = np.array([by_original[place].end_pressure for place in places])
    modified = np.array([marched[place].end_pressure for place in places])
    more = modified / original - 1.0
    # Below the original in some gassy wells, by the smaller acceleration term.
    assert abs(int((more < -1e-9).sum()) - 22) <= SLACK
    assert float(more.min()) == pytest.approx(-0.033, abs=0.005)
    assert float(np.median(more)) == pytest.approx(0.082, abs=0.01)
    for above, wells in ((0.02, 127), (0.10, 86), (0.20, 70), (1.0, 32)):
        assert abs(int((more > above).sum()) - wells) <= SLACK, above
    largest = int(more.argmax())
    assert float(more[largest]) == pytest.approx(3.25, rel=0.02)
    assert (original[largest], modified[largest]) == pytest.approx((20.8e5, 88.4e5), rel=0.01)
    # The slower the well, the more: by the rate with the same velocity in 2 7/8 in. tubing.
    sample = list(_wells())
    diameter = np.array([sample[place]["pipe"].sections[0].diameter for place in places])
    rate = np.array([sample[place]["liquid_rate"] for place in places]) * 86400.0  # m³/d
    # The largest difference: 15 m³/d in 4 1/2 in. tubing.
    assert (float(rate[largest]), float(diameter[largest])) == pytest.approx(
        (15.1, 0.1005), abs=0.05
    )
    rate = rate * (0.062 / diameter) ** 2
    slow, fast = rate < 20.0, rate >= 150.0
    assert abs(int(slow.sum()) - 64) <= SLACK
    assert abs(int(fast.sum()) - 56) <= SLACK
    assert float(np.median(more[slow])) == pytest.approx(0.62, abs=0.05)
    assert float(np.median(more[fast])) == pytest.approx(0.014, abs=0.01)


@pytest.mark.slow
def test_bottomhole_pressure_of_the_original_orkiszewski_method_in_the_sample() -> None:
    """What the slug density below the no-slip density takes from the bottomhole pressure.

    Against the modified method, which takes the no-slip density there (Brill & Mukherjee
    1999, p. 38). Above 10 ft/s the modified method has a distribution coefficient of its
    own, so the two also differ a little in the wells where the original says nothing.
    """
    original = {place: (result, said) for place, result, said in _marched("wells", "orkiszewski")}
    modified = {place: result for place, result, _ in _marched("wells", "orkiszewski_modified")}
    assert sorted(original) == sorted(modified)
    places = sorted(original)
    more = np.array([original[p][0].end_pressure / modified[p].end_pressure - 1.0 for p in places])
    below = np.array(
        [any("the slug density is below" in t for t in original[p][1]) for p in places]
    )
    assert abs(int(below.sum()) - 105) <= SLACK
    # Where it says so, the original is lower: by 3.2 % at the median and by 41 % at most.
    assert float(np.median(more[below])) == pytest.approx(-0.032, abs=0.005)
    for under, wells in ((-0.02, 66), (-0.10, 21)):
        assert abs(int((more[below] < under).sum()) - wells) <= SLACK, under
    lowest = int(np.argmin(more))
    assert below[lowest]
    assert float(more[lowest]) == pytest.approx(-0.408, abs=0.005)
    place = places[lowest]
    assert (original[place][0].end_pressure, modified[place].end_pressure) == pytest.approx(
        (18.1e5, 30.6e5), rel=0.01
    )
    case = list(_wells())[place]
    assert (case["liquid_rate"] * 86400.0, case["pipe"].sections[0].diameter) == pytest.approx(
        (254.0, 0.076), abs=0.5
    )
    # Where it says nothing, the two agree at the median.
    assert float(np.median(more[~below])) == pytest.approx(0.0, abs=1e-3)
    assert float(np.abs(more[~below]).max()) == pytest.approx(0.043, abs=0.005)


THE_NAMED: Final[tuple[CorrelationName, ...]] = (
    "aziz_govier_fogarasi",
    "hasan_kabir",
    "duns_ros",
)
"""The methods that the text of a slow Taylor bubble names: they do not read the chart of C1."""


@pytest.mark.slow
def test_bottomhole_pressure_where_the_taylor_bubble_hardly_rises_in_the_sample() -> None:
    """What the chart of C1 below its lowest point takes from the bottomhole pressure (#274).

    Of ``orkiszewski_modified``, against the median of the three methods that the text
    names, in the wells where ``orkiszewski`` says it and in the others. The three agree
    within 1.7 % of their median, at the median, in both.
    """
    said = {place: texts for place, _, texts in _marched("wells", "orkiszewski")}
    modified = {place: result for place, result, _ in _marched("wells", "orkiszewski_modified")}
    places = sorted(modified)
    cases = list(_wells())
    others = []
    for method in THE_NAMED:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            results = [pressure_traverse(method=method, start="outlet", **cases[p]) for p in places]
        assert all(r.status == "ok" for r in results), method
        others.append([r.end_pressure for r in results])
    median = np.median(others, axis=0)
    spread = np.max(np.abs(np.array(others) / median - 1.0), axis=0)
    more = np.array([modified[p].end_pressure for p in places]) / median - 1.0
    slow = np.array([any(ORK_SLOW in t for t in said[p]) for p in places])
    assert abs(int(slow.sum()) - 38) <= SLACK
    for group in (slow, ~slow):
        assert float(np.median(spread[group])) == pytest.approx(0.017, abs=0.005)
    # Where it is said, lower: by 14 % at the median, by more than 25 % in 12 wells and by
    # 51 % at most.
    assert float(np.median(more[slow])) == pytest.approx(-0.139, abs=0.01)
    assert abs(int((more[slow] < -0.25).sum()) - 12) <= SLACK
    assert float(np.min(more)) == pytest.approx(-0.510, abs=0.01)
    assert slow[int(np.argmin(more))]
    # Elsewhere, within 0.8 % at the median.
    assert float(np.median(more[~slow])) == pytest.approx(-0.008, abs=0.005)
