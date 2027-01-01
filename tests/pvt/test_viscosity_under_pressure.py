"""The viscosity of an oil above its bubble point, and that of an oil without gas (#531).

The two laws for the viscosity above the bubble point were fitted to oils with gas. That of
Vazquez and Beggs is a power of pressure over bubble point, which has no limit as the gas,
and the bubble point with it, goes to zero. :class:`rodlift.pvt.BlackOil` does not take the
viscosity of an oil above that of the same oil without its gas at the same pressure, for
which it has the exponential law of Kouzel (1965).
"""

from __future__ import annotations

import math
import warnings
from typing import Any, get_args

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rodlift import units as u
from rodlift._typing import FloatArray
from rodlift.exceptions import CorrelationRangeWarning
from rodlift.pvt import BlackOil, Correlations, oil
from rodlift.pvt.oil import LiveOilViscosityMethod, UndersaturatedViscosityMethod

LAWS: tuple[UndersaturatedViscosityMethod, ...] = get_args(UndersaturatedViscosityMethod)
ATMOSPHERE = 101325.0


def fluid(law: UndersaturatedViscosityMethod = "vazquez_beggs", **kw: Any) -> BlackOil:
    """The oil of the issue, unless told."""
    args: dict[str, Any] = {"api": 25.0, "gas_sg": 0.7, "gor": 0.0, **kw}
    return BlackOil(correlations=Correlations(undersaturated_oil_viscosity=law), **args)


def law_alone(
    law: UndersaturatedViscosityMethod, saturated: Any, pressure: Any, bubble_point: Any
) -> FloatArray:
    """The published law, whatever it says of its range."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        return np.asarray(
            oil.undersaturated_oil_viscosity(saturated, pressure, bubble_point, method=law)
        )


def kouzel(dead: Any, pressure: Any) -> FloatArray:
    """Kouzel's law as Fotias, Georgakopoulos & Gaganis (2022) print it in their Table 1.

    ``μ = μ0 exp[α (p − p0)]`` with ``α = 5.50318·10⁻⁵ + 3.77163·10⁻⁵ μ0^0.278`` per psi and
    μ0 in cP, here from atmospheric pressure. In and out in Pa and Pa·s.
    """
    mu = np.asarray(dead) * 1000.0
    psi = (np.asarray(pressure) - ATMOSPHERE) / 6894.757293168361
    return mu / 1000.0 * np.exp((5.50318e-5 + 3.77163e-5 * mu**0.278) * psi)


# --------------------------------------------------------------------------- #
# An oil without gas
# --------------------------------------------------------------------------- #
def test_constants_of_kouzel_are_round_numbers_in_base_ten() -> None:
    """A check of the print: per 1,000 psi and with a power of ten for the exponential, the two
    coefficients have four digits or less, as the law of a paper of 1965 would."""
    to_base_ten = 1000.0 / math.log(10.0)
    assert 5.50318e-5 * to_base_ten == pytest.approx(0.0239, rel=1e-5)
    assert 3.77163e-5 * to_base_ten == pytest.approx(0.01638, rel=1e-5)


@pytest.mark.parametrize(("api", "temperature"), [(45.0, 380.0), (25.0, 330.0), (14.0, 340.0)])
def test_oil_without_gas_follows_kouzels_law(api: float, temperature: float) -> None:
    """Its viscosity at atmospheric pressure is that of the dead-oil correlation."""
    pressure = np.array([5e6, 1e7, 2e7, 4e7, 6e7])
    props = fluid(api=api).properties(pressure, temperature)
    dead = np.asarray(props.dead_oil_viscosity)
    assert np.all(law_alone("vazquez_beggs", dead, pressure, ATMOSPHERE) > props.oil_viscosity)
    assert props.oil_viscosity == pytest.approx(kouzel(dead, pressure), rel=1e-12)
    at_rest = fluid(api=api).properties(ATMOSPHERE, temperature)
    assert at_rest.oil_viscosity == pytest.approx(at_rest.dead_oil_viscosity, rel=1e-15)


# Motahhari (2013), PhD thesis, University of Calgary, Tables E.4 and E.5 (pp. 304 and 305):
# the viscosity, mPa·s, at 0.1, 2.5, 5, 7.5 and 10 MPa of two oils without gas, by their
# temperature in °C. The isotherms measured from 0.1 MPa with less than 200 mPa·s there.
MEASURED: dict[str, dict[float, tuple[float, ...]]] = {
    "WC-HO-S1, a heavy oil": {
        75.0: (187.0, 197.0, 204.0, 218.0, 232.0),
        100.0: (61.1, 64.2, 67.3, 70.4, 73.9),
        125.0: (25.5, 27.3, 29.2, 31.0, 32.6),
        150.0: (14.4, 15.1, 15.8, 16.4, 17.2),
        175.0: (8.6, 8.9, 9.4, 9.8, 10.2),
    },
    "WC-B-B3-DA, a de-asphalted bitumen": {
        50.0: (145.0, 157.0, 167.0, 176.0, 186.0),
        75.0: (41.8, 44.5, 47.2, 49.8, 52.6),
        100.0: (16.9, 17.5, 18.3, 19.2, 20.1),
        125.0: (8.8, 9.1, 9.4, 9.8, 10.2),
    },
}
ABOVE_ATMOSPHERE = np.array([2.5e6, 5.0e6, 7.5e6, 1.0e7])


def _errors(law: UndersaturatedViscosityMethod, *, alone: bool) -> FloatArray:
    """(computed − measured)/measured: a row for each isotherm, a column for each pressure.

    Each oil is given its viscosity at atmospheric pressure, at the temperature of the
    isotherm and at another one. Its gravity plays no part then: 10.4 °API is that of
    WC-HO-S1 (p. 60).
    """
    rows = []
    for isotherms in MEASURED.values():
        temperatures = list(isotherms)
        for i, t in enumerate(temperatures):
            measured = np.array(isotherms[t][1:]) / 1000.0
            points = ((x + 273.15, isotherms[x][0] / 1000.0) for x in (t, temperatures[i - 1]))
            dead_oil = BlackOil(
                api=10.4,
                gas_sg=0.7,
                gor=0.0,
                viscosity_reference=tuple(points),
                correlations=Correlations(
                    dead_oil_viscosity="astm_d341", undersaturated_oil_viscosity=law
                ),
            )
            props = dead_oil.properties(ABOVE_ATMOSPHERE, t + 273.15)
            dead = isotherms[t][0] / 1000.0
            assert props.dead_oil_viscosity == pytest.approx(dead, rel=1e-9)
            mu = (
                law_alone(law, dead, ABOVE_ATMOSPHERE, ATMOSPHERE) if alone else props.oil_viscosity
            )
            rows.append(np.asarray(mu) / measured - 1.0)
    return np.array(rows)


@pytest.mark.parametrize("law", ["vazquez_beggs", "beal"])
def test_oil_without_gas_is_as_viscous_under_pressure_as_measured(
    law: UndersaturatedViscosityMethod,
) -> None:
    """36 viscosities of 9 to 232 mPa·s, up to 10 MPa: each within an eighth, and nearer on
    average than with the law alone."""
    errors = np.abs(_errors(law, alone=False))
    assert errors.size == 36
    assert np.max(errors) < 0.125
    assert np.mean(errors) < np.mean(np.abs(_errors(law, alone=True)))


def test_laws_alone_make_an_oil_without_gas_too_viscous() -> None:
    """What the limit is for. That of Vazquez and Beggs is more than a third too high at 10 MPa
    for every one of the nine isotherms, and that of Beal for the most viscous."""
    assert np.all(_errors("vazquez_beggs", alone=True)[:, -1] > 1.0 / 3.0)
    beal = _errors("beal", alone=True)
    assert np.max(beal) == beal[0, -1] > 1.0 / 3.0


# The other isotherms of Motahhari's Tables E.4 to E.6 (pp. 304 and 305) that were measured
# from 0.1 MPa: outside the data of Kouzel's law, which are of 1.22 to 134 mPa·s.
OUTSIDE = {
    "WC-HO-S1 at 50 °C": (803.0, 871.0, 924.0, 1020.0, 1090.0),
    "WC-B-B3-DA at 20 °C": (1280.0, 1390.0, 1540.0, 1650.0, 1810.0),
    "WC-HO-S1 at 25 °C": (5000.0, 5640.0, 6320.0, 6990.0, 7690.0),
    "WC-B-B1, a condensate, at 25 °C": (0.35, 0.35, 0.36, 0.37, 0.39),
}


def _errors_outside(isotherm: str) -> tuple[FloatArray, FloatArray]:
    """(computed − measured)/measured, with the limit and with Vazquez and Beggs' law alone."""
    dead, *measured = OUTSIDE[isotherm]
    psi, p_sc = u.pa_to_psi(ABOVE_ATMOSPHERE), float(u.pa_to_psi(ATMOSPHERE))
    limited = oil._oil_viscosity_field("vazquez_beggs", dead, dead, psi, p_sc)
    alone = oil._undersaturated_viscosity_field("vazquez_beggs", dead, psi, p_sc)
    first, second = (np.asarray(mu) / np.array(measured) - 1.0 for mu in (limited, alone))
    return first, second


@pytest.mark.parametrize("isotherm", OUTSIDE)
def test_oils_outside_the_data_of_kouzels_law(isotherm: str) -> None:
    """The three viscous ones are given too much at 10 MPa, and less than a fifth; for the most
    viscous the limit is above the correlation of Vazquez and Beggs there."""
    limited, alone = _errors_outside(isotherm)
    assert np.all(limited <= alone)
    assert np.max(np.abs(limited)) < 0.2
    if OUTSIDE[isotherm][0] > 1.0:
        assert limited[-1] == np.max(limited) > 0.0
    assert (limited[-1] == alone[-1]) == (isotherm == "WC-HO-S1 at 25 °C")


@pytest.mark.stored_output
def test_numbers_of_the_verification_page() -> None:
    """docs/verification.md, *Oil viscosity not above that of the gas-free oil*, in %."""
    limited, alone = (_errors("vazquez_beggs", alone=x) * 100.0 for x in (False, True))
    assert np.mean(np.abs(limited)) == pytest.approx(2.4, abs=0.05)
    assert np.max(np.abs(limited)) == pytest.approx(10.0, abs=0.1)
    assert np.mean(np.abs(alone)) == pytest.approx(24.0, abs=0.5)
    at_10_mpa = alone[:, -1]
    assert (np.min(at_10_mpa), np.max(at_10_mpa)) == pytest.approx((41.0, 56.0), abs=0.5)
    largest = [float(np.max(np.abs(_errors_outside(x)[0]))) * 100.0 for x in OUTSIDE]
    assert largest == pytest.approx([12.9, 13.7, 17.7, 3.4], abs=0.1)


@pytest.mark.stored_output
def test_numbers_of_the_scope_page() -> None:
    """docs/scope.md, *Viscosity of an oil with little or no gas*: 25 °API at 330 K, mPa·s."""

    def at_20_mpa(law: UndersaturatedViscosityMethod, gor: float) -> float:
        return float(fluid(law, gor=gor).properties(2e7, 330.0).oil_viscosity) * 1e3

    dead = float(fluid().properties(2e7, 330.0).dead_oil_viscosity)
    assert dead * 1e3 == pytest.approx(12.4, abs=0.05)
    alone = float(law_alone("vazquez_beggs", dead, 2e7, ATMOSPHERE))
    assert alone * 1e3 == pytest.approx(48.4, abs=0.05)
    assert alone / dead == pytest.approx(3.9, abs=0.05)
    assert at_20_mpa("vazquez_beggs", 0.0) == pytest.approx(18.0, abs=0.05)
    assert at_20_mpa("vazquez_beggs", 5.0) == pytest.approx(18.0, abs=0.05)
    assert at_20_mpa("beal", 5.0) == pytest.approx(12.1, abs=0.05)


# --------------------------------------------------------------------------- #
# An oil with gas
# --------------------------------------------------------------------------- #
def _log_uniform(lo: float, hi: float) -> st.SearchStrategy[float]:
    return st.floats(math.log(lo), math.log(hi)).map(math.exp)


@settings(max_examples=300, deadline=None)
@given(
    api=st.floats(10.0, 55.0),
    gas_sg=st.floats(0.6, 1.2),
    gor=st.one_of(st.just(0.0), _log_uniform(1e-6, 400.0)),
    temperature=st.floats(295.0, 420.0),
    pressure=_log_uniform(1e5, 1e8),
    law=st.sampled_from(LAWS),
    live=st.sampled_from(get_args(LiveOilViscosityMethod)),
)
def test_gas_in_solution_does_not_make_an_oil_more_viscous(
    api: float,
    gas_sg: float,
    gor: float,
    temperature: float,
    pressure: float,
    law: UndersaturatedViscosityMethod,
    live: LiveOilViscosityMethod,
) -> None:
    """At the same pressure and temperature, wherever the correlation for the gas in solution
    gives less than the dead oil. It gives more for a very thin oil, and Beggs and Robinson's
    0.1 % more for a trace of gas in a viscous one: then the limit of the law above the
    bubble point is the viscosity there."""
    choice = Correlations(undersaturated_oil_viscosity=law, live_oil_viscosity=live)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        oil_ = BlackOil(api=api, gas_sg=gas_sg, gor=gor, correlations=choice)
        props = oil_.properties(pressure, temperature)
        at_bubble_point = oil_.properties(props.bubble_point, temperature).oil_viscosity
        without_gas = BlackOil(api=api, gas_sg=gas_sg, gor=0.0, correlations=choice)
        dead = without_gas.properties(pressure, temperature).oil_viscosity
    if at_bubble_point <= props.dead_oil_viscosity:
        assert props.oil_viscosity <= dead * (1.0 + 1e-12)
    if pressure <= props.bubble_point:
        return
    published = float(law_alone(law, at_bubble_point, pressure, props.bubble_point))
    limit = max(float(kouzel(props.dead_oil_viscosity, pressure)), at_bubble_point)
    assert props.oil_viscosity == pytest.approx(min(published, limit), rel=1e-11)


@pytest.mark.parametrize("law", LAWS)
@pytest.mark.parametrize("pressure", [1e6, 5e6, 2e7])
def test_viscosity_falls_without_a_step_as_gas_is_added(
    law: UndersaturatedViscosityMethod, pressure: float
) -> None:
    """An oil without gas is the limit of one whose gas goes to zero, to 0.05 %: that is how
    near Beggs and Robinson's correlation for the gas in solution comes to the dead oil."""
    ratios = [0.0, *np.geomspace(1e-9, 100.0, 1401)]  # each 1.8 % above the one before
    mu = [fluid(law, gor=gor).properties(pressure, 330.0).oil_viscosity for gor in ratios]
    first, *steps = np.diff(np.log(mu))
    assert 0.0 <= first < 6e-4
    assert -0.02 < min(steps) < max(steps) <= 1e-12
    assert mu[0] / mu[-1] > 1.2  # the gas counts


@pytest.mark.parametrize("law", LAWS)
@pytest.mark.parametrize("gor", [0.0, 0.5, 2.0, 30.0])
def test_viscosity_has_no_step_along_the_pressure(
    law: UndersaturatedViscosityMethod, gor: float
) -> None:
    """Across the bubble point, and across the pressure from which the limit holds."""
    pressure = np.geomspace(1e5, 6e7, 3201)  # each 0.2 % above the one before
    mu = np.asarray(fluid(law, gor=gor).properties(pressure, 330.0).oil_viscosity)
    assert np.max(np.abs(np.diff(np.log(mu)))) < 4e-3


def test_limit_of_a_very_thin_oil_is_its_viscosity_at_the_bubble_point() -> None:
    """Chew and Connally's correlation for the gas in solution gives a hot light oil 3 % more
    at its bubble point than it has there without gas, so a limit without this would be a
    step down."""
    choice = Correlations(dead_oil_viscosity="beal", live_oil_viscosity="chew_connally")
    thin = BlackOil(api=61.0, gas_sg=1.14, gor=32.6, correlations=choice)
    bubble_point = float(thin.bubble_point(439.0))
    props = thin.properties(bubble_point * np.array([1.0, 1.001, 1.01]), 439.0)
    saturated = props.oil_viscosity[0]
    assert saturated > 1.03 * kouzel(props.dead_oil_viscosity[0], bubble_point)
    assert props.oil_viscosity == pytest.approx(saturated, rel=1e-12)


# --------------------------------------------------------------------------- #
# The published law, where its data end
# --------------------------------------------------------------------------- #
def _said(*args: Any, **kwargs: Any) -> list[warnings.WarningMessage]:
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        oil.undersaturated_oil_viscosity(*args, **kwargs)
    return record


def test_vazquez_and_beggs_say_that_a_bubble_point_is_below_their_data() -> None:
    """126 psig (Brill & Mukherjee 1999, B.3.5.3, p. 111: 141 to 9,515 psia)."""
    lowest = float(u.psi_to_pa(126.0 + 14.696))
    for bubble_point in (ATMOSPHERE, 0.999 * lowest, [1e7, ATMOSPHERE, 0.5 * lowest]):
        (warning,) = _said(0.01, 2e7, bubble_point)
        assert warning.category is CorrelationRangeWarning
        assert warning.filename == __file__
        assert "below 126 psig (0.97 MPa), the lowest pressure of their data" in str(
            warning.message
        )
    assert not _said(0.01, 2e7, 1.001 * lowest)
    assert not _said(0.01, [5e4, ATMOSPHERE], ATMOSPHERE)  # not above it
    assert not _said(0.01, math.nan, ATMOSPHERE)
    assert not _said(0.01, 2e7, math.nan)
    assert not _said(0.01, 2e7, ATMOSPHERE, method="beal")  # linear in the pressure


def test_a_pressure_of_no_oil_field_leaves_the_law_without_a_limit() -> None:
    """The exponential has no value in floating point there, and nothing is said of it."""
    for law in LAWS:
        alone = oil._undersaturated_viscosity_field(law, 1e9, 1.4e5, 14.7)
        for dead in (1e9, np.array([1e9, 1e9])):
            mu = oil._oil_viscosity_field(law, dead, 1e9, 1.4e5, 14.7)
            assert np.all(mu == alone)
