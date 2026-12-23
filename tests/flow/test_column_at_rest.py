"""A column that comes to rest: both rates towards zero at a fixed ratio (#97).

No method is a model of a pipe at rest, where gas and liquid part, and ``FlowState``
refuses a flow with both velocities zero. A traverse comes close to it in a well that
produces little, so what each method does on the way is held here, and *Scope and
limitations* says it:

- the gradient that is left is a weight, that of the liquid and the gas at the holdup of
  the method (all 25 methods);
- friction and acceleration vanish with the velocity in 22 methods, and in three they do
  not, because a chart is continued beyond its end;
- the holdup tends to a full pipe, to a value that the ratio of the rates sets, or to
  the no-slip one, by method.

Each method is taken in a pipe of 62 mm at the steepest inclination of its range, with
no-slip liquid fractions of 0.1, 0.5 and 0.9 and mixture velocities down to 10⁻⁸ m/s.
"""

from __future__ import annotations

import math
import warnings
from typing import cast

import pytest

from rodlift.exceptions import CorrelationDomainError, CorrelationRangeWarning, RodliftWarning
from rodlift.flow import (
    CorrelationName,
    FlowRegime,
    FlowState,
    GradientResult,
    available_correlations,
    correlation_limits,
    pressure_gradient,
)

G = 9.80665
RHO_L, RHO_G = 850.0, 40.0
FRACTIONS = (0.1, 0.5, 0.9)

DOES_NOT_VANISH = ("poettmann_carpenter", "fancher_brown", "yocum")
"""Methods whose friction does not go to zero with the velocity."""
VANISHES = tuple(name for name in available_correlations() if name not in DOES_NOT_VANISH)

FULL_PIPE = (
    "hagedorn_brown_modified",
    "beggs_brill",
    "orkiszewski",
    "orkiszewski_modified",
    "duns_ros",
    "chierici",
    "aziz_govier_fogarasi",
    "pearson",
    "hasan_kabir",
    "dukler_minami",
    "guzhov",
)
"""Methods whose holdup is 1 at rest: the gas rises through liquid that stands."""
SET_BY_THE_RATIO = {
    "beggs_brill_palmer": 0.924,
    "dukler": 0.907,
    "dukler_eaton": 0.968,
    "dukler_hughmark": 0.944,
    "eaton": 0.968,
    "lockhart_martinelli": 0.616,
    "oliemans": 0.616,
    "olujic": 0.532,
}
"""Methods whose holdup at rest is a value below 1 that depends on the ratio of the
rates, the end of a chart or a factor on a full pipe, with the value at a no-slip liquid
fraction of 0.5."""
NO_SLIP = ("poettmann_carpenter", "baxendell_thomas", "fancher_brown", "yocum")
"""Methods with no holdup of their own: they report the no-slip one."""
OTHERS = ("mukherjee_brill", "hagedorn_brown")


def _names() -> list[CorrelationName]:
    """Every correlation, with the type that the helpers of this module take."""
    return cast("list[CorrelationName]", available_correlations())


def _inclination(name: CorrelationName) -> float:
    """The steepest inclination of the range of a method, rad."""
    return correlation_limits(name).inclination[1]


def _state(name: CorrelationName, velocity: float, fraction: float) -> FlowState:
    """A mixture velocity (m/s) and a no-slip liquid fraction in a steel pipe at 5 MPa."""
    return FlowState(
        vsl=velocity * fraction,
        vsg=velocity * (1.0 - fraction),
        rho_l=RHO_L,
        rho_g=RHO_G,
        mu_l=2e-3,
        mu_g=1.3e-5,
        sigma=0.025,
        diameter=0.062,
        roughness=4.6e-5,
        inclination=_inclination(name),
        pressure=5.0e6,
        temperature=330.0,
        gas_sg=0.7,
        z=0.9,
        gas_liquid_ratio=100.0,
        liquid_sg_standard=0.85,
    )


def _quiet(name: CorrelationName, velocity: float, fraction: float) -> GradientResult | None:
    """What a method gives, or nothing where the flow is outside its domain."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        try:
            return pressure_gradient(_state(name, velocity, fraction), method=name)
        except CorrelationDomainError:
            return None


def _resistance(name: CorrelationName, velocity: float, fraction: float) -> float:
    """Friction and acceleration as a fraction of the weight of the liquid."""
    r = _quiet(name, velocity, fraction)
    assert r is not None
    return (r.friction + r.acceleration) / (RHO_L * G * math.sin(_inclination(name)))


def _holdup(name: CorrelationName, velocity: float, fraction: float) -> float:
    r = _quiet(name, velocity, fraction)
    assert r is not None
    return r.holdup


def _fractions(name: CorrelationName) -> tuple[float, ...]:
    """The liquid fractions at which a method gives a number near rest."""
    return tuple(f for f in FRACTIONS if _quiet(name, 1e-6, f) is not None)


def test_lists_of_methods_are_whole() -> None:
    names = [*FULL_PIPE, *SET_BY_THE_RATIO, *NO_SLIP, *OTHERS]
    assert sorted(names) == sorted(available_correlations())
    assert len(VANISHES) == 22
    # Steepest inclinations: vertical for the methods of wells and of any angle, 45° for
    # those of pipelines, 9° for Guzhov's.
    steepest = {round(math.degrees(_inclination(name))) for name in _names()}
    assert steepest == {90, 45, 9}


def test_only_the_friction_chart_of_guzhov_ends_before_rest() -> None:
    """With nine parts of gas in ten its friction chart has no value at any velocity."""
    outside = [name for name in _names() if _fractions(name) != FRACTIONS]
    assert outside == ["guzhov"]
    assert _fractions("guzhov") == (0.5, 0.9)


@pytest.mark.parametrize("name", available_correlations())
def test_gradient_at_rest_is_the_weight_at_the_holdup_of_the_method(name: CorrelationName) -> None:
    sine = math.sin(_inclination(name))
    for fraction in _fractions(name):
        for velocity in (1e-4, 1e-6, 1e-8):
            r = _quiet(name, velocity, fraction)
            assert r is not None
            weight = (RHO_L * r.holdup + RHO_G * (1.0 - r.holdup)) * G * sine
            assert r.elevation == pytest.approx(weight, rel=1e-12)


@pytest.mark.parametrize("name", VANISHES)
def test_friction_and_acceleration_vanish_with_the_velocity(name: CorrelationName) -> None:
    """Below 2.5 × 10⁻⁶ of the weight of the liquid at 10⁻⁴ m/s, and a hundredth at 10⁻⁶.

    The largest measured are 1.1 × 10⁻⁶ and 1.1 × 10⁻⁸, of Guzhov's method at 9°, where
    the weight is a sixth of that of a vertical pipe.
    """
    for fraction in _fractions(name):
        assert 0.0 <= _resistance(name, 1e-4, fraction) < 2.5e-6
        assert 0.0 <= _resistance(name, 1e-6, fraction) < 2.5e-8
        assert _resistance(name, 1e-8, fraction) < _resistance(name, 1e-6, fraction)


@pytest.mark.parametrize("name", ["poettmann_carpenter", "fancher_brown"])
def test_energy_loss_factor_below_its_chart_grows_faster_than_the_flow_slows(
    name: CorrelationName,
) -> None:
    """The last segment of the chart is continued, with a warning, and it is steep.

    The friction term is the factor times the velocity squared. Below the chart the
    factor of Poettmann & Carpenter rises a little faster than that, and the term goes
    from 0.14 of the weight of the liquid at 0.01 m/s to 0.86 at 10⁻⁸ m/s (equal parts
    of liquid and gas). That of Fancher & Brown rises much faster: 2.8 times that
    weight at 0.01 m/s and 12,000 times at 10⁻⁴ m/s.
    """
    for fraction in FRACTIONS:
        with pytest.warns(CorrelationRangeWarning, match="below the end of the correlation chart"):
            pressure_gradient(_state(name, 1e-4, fraction), method=name)
        values = [_resistance(name, velocity, fraction) for velocity in (1e-2, 1e-4, 1e-6, 1e-8)]
        assert values == sorted(values)
        assert values[0] > 0.05
    half = [_resistance(name, velocity, 0.5) for velocity in (1e-2, 1e-4, 1e-8)]
    if name == "poettmann_carpenter":
        assert half == pytest.approx([0.14, 0.26, 0.86], rel=0.05)
    else:
        assert half[:2] == pytest.approx([2.8, 1.2e4], rel=0.05)


def test_baxendell_thomas_below_its_chart_goes_to_rest() -> None:
    """Its factor is continued too, less steeply than the velocity squared falls."""
    with pytest.warns(CorrelationRangeWarning, match="below the end of the correlation chart"):
        pressure_gradient(_state("baxendell_thomas", 1e-4, 0.5), method="baxendell_thomas")
    assert "baxendell_thomas" in VANISHES


def test_friction_of_yocum_does_not_depend_on_the_velocity_near_rest() -> None:
    """Between 0.5 and 5 % of the weight of the liquid, which the method says.

    Below a Froude number squared of 4 the friction factor is read from the chart of the
    author against that number. On the first segment of the chart, which is continued
    below its first point, the factor is nearly as the inverse of the velocity squared,
    so the friction term stays: 0.6 to 4.3 % for the three liquid fractions, a sixth to
    a fifth more at 10⁻⁸ m/s than at 0.01 m/s. Below the first point of the chart, a
    Froude number squared of 0.02 (0.11 m/s in this pipe), the method warns (#201).
    """
    for fraction in FRACTIONS:
        values = [_resistance("yocum", velocity, fraction) for velocity in (1e-2, 1e-4, 1e-6, 1e-8)]
        assert all(0.005 < value < 0.05 for value in values)
        assert max(values) / min(values) < 1.25
    assert math.sqrt(0.02 * G * 0.062) == pytest.approx(0.11, abs=0.005)
    with pytest.warns(CorrelationRangeWarning, match="falls little or not at all") as said:
        pressure_gradient(_state("yocum", 1e-6, 0.5), method="yocum")
    assert len(said) == 1
    pressure_gradient(_state("yocum", 0.12, 0.5), method="yocum")  # on the chart: nothing said


@pytest.mark.parametrize("name", FULL_PIPE)
def test_holdup_at_rest_is_a_full_pipe(name: CorrelationName) -> None:
    """Above 0.9999 at 10⁻⁸ m/s (the lowest measured is 0.99999), and rising on the way."""
    for fraction in _fractions(name):
        assert _holdup(name, 1e-8, fraction) > 0.9999
        assert _holdup(name, 1e-8, fraction) >= _holdup(name, 1e-4, fraction) > fraction


def test_holdup_of_mukherjee_brill_rises_towards_a_full_pipe_slowly() -> None:
    """0.969, 0.985 and 0.994 at 10⁻⁸ m/s for the three liquid fractions.

    At a fixed ratio of the rates the exponent of its holdup equation goes with the
    power 0.19 of the velocity, the difference of two of its coefficients.
    """
    for fraction, measured in zip(FRACTIONS, (0.969, 0.985, 0.994), strict=True):
        holdups = [
            _holdup("mukherjee_brill", velocity, fraction) for velocity in (1e-4, 1e-6, 1e-8)
        ]
        assert holdups == sorted(holdups)
        assert holdups[-1] == pytest.approx(measured, abs=0.002)


@pytest.mark.parametrize("name", SET_BY_THE_RATIO)
def test_holdup_at_rest_is_set_by_the_ratio_of_the_rates(name: CorrelationName) -> None:
    """The same at 10⁻⁶ and at 10⁻⁸ m/s, between the no-slip holdup and a full pipe."""
    for fraction in FRACTIONS:
        holdup = _holdup(name, 1e-8, fraction)
        assert holdup == pytest.approx(_holdup(name, 1e-6, fraction), abs=1e-4)
        assert fraction < holdup < 0.99
    assert _holdup(name, 1e-8, 0.5) == pytest.approx(SET_BY_THE_RATIO[name], abs=0.002)


@pytest.mark.parametrize("name", ["eaton", "dukler_eaton"])
def test_holdup_of_eaton_at_rest_is_the_end_of_its_chart(name: CorrelationName) -> None:
    """0.968 whatever the liquid fraction: the chart ends there (#201)."""
    for fraction in FRACTIONS:
        assert _holdup(name, 1e-8, fraction) == pytest.approx(0.9682, abs=1e-4)


def test_holdup_of_beggs_brill_palmer_at_rest_is_its_uphill_factor_on_a_full_pipe() -> None:
    """0.924 whatever the liquid fraction up to that much liquid, and the no-slip one above."""
    for fraction in FRACTIONS:
        assert _holdup("beggs_brill_palmer", 1e-8, fraction) == pytest.approx(0.924, abs=1e-4)
    assert _holdup("beggs_brill_palmer", 1e-8, 0.95) == pytest.approx(0.95, abs=1e-4)


@pytest.mark.parametrize("name", NO_SLIP)
def test_method_without_a_holdup_of_its_own_reports_the_no_slip_one(name: CorrelationName) -> None:
    for fraction in FRACTIONS:
        for velocity in (1e-4, 1e-8):
            assert _holdup(name, velocity, fraction) == pytest.approx(fraction, rel=1e-12)


def test_holdup_of_the_original_hagedorn_brown_at_rest_is_the_first_point_of_its_chart() -> None:
    """0.0485 whatever the liquid fraction, below the no-slip holdup (#217).

    ``hagedorn_brown_modified`` does not let the holdup below the no-slip one, and goes
    to a full pipe.
    """
    for fraction in FRACTIONS:
        assert _holdup("hagedorn_brown", 1e-8, fraction) == pytest.approx(0.0485, abs=1e-4)
        assert _holdup("hagedorn_brown", 1e-8, fraction) < fraction


@pytest.mark.parametrize("name", available_correlations())
def test_one_fluid_at_rest_is_its_weight_whatever_the_method(name: CorrelationName) -> None:
    """Liquid alone, and gas alone, at 10⁻⁹ m/s: the weight to nine digits."""
    sine = math.sin(_inclination(name))
    liquid = pressure_gradient(_state(name, 1e-9, 1.0), method=name)
    assert liquid.regime is FlowRegime.LIQUID
    assert liquid.total == pytest.approx(RHO_L * G * sine, rel=1e-9)
    gas = pressure_gradient(_state(name, 1e-9, 0.0), method=name)
    assert gas.regime is FlowRegime.GAS
    assert gas.total == pytest.approx(RHO_G * G * sine, rel=1e-9)
