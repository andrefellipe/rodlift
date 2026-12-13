"""A separator at which Kartoatmodjo & Schmidt have no gas gravity at 100 psig (#368).

Kartoatmodjo & Schmidt correct the gravity of the gas to a separator at 100 psig
(114.7 psia) by the factor ``1 + 0.1595 · API^0.4078 · T^-0.2466 · log10(p / 114.7)``,
with the separator's ``T`` in °F and ``p`` in psia. Below 114.7 psia the logarithm is
negative, and the power of the temperature grows without bound as it falls to 0 °F: for a
separator under vacuum and just above 0 °F the factor is zero or less. The functions of
the correlation gave NaN there, with a warning of NumPy; they now raise
:class:`~rodlift.exceptions.CorrelationDomainError`, as those of Vazquez & Beggs do
(``test_separator.py``). At 0 °F or below they refuse the separator with
:class:`~rodlift.exceptions.InvalidInputError`, as they did.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any, Final

import numpy as np
import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from rodlift import units as u
from rodlift.exceptions import CorrelationDomainError, InvalidInputError, RodliftWarning
from rodlift.pvt import BlackOil, Correlations, Separator, oil
from rodlift.traverse import Pipe, pressure_traverse

# The state and the oil of the issue.
PRESSURE = 1e7
TEMPERATURE = 350.0
API = 30.0
GAS_SG = 0.7
RS = 60.0
COLD_VACUUM = Separator(pressure=5000.0, temperature=256.0)  # 1.13 °F
BELOW_0_DEGF = Separator(pressure=5000.0, temperature=250.0)
REFUSED = (
    r"^Kartoatmodjo-Schmidt has no value for a separator at 5000 Pa and 256 K with an oil "
    r"of 30 °API: the gas gravity that it corrects to a separator at 100 psig is not "
    r"positive"
)
METHOD: Final = "kartoatmodjo_schmidt"


def factor(separator: Separator, api: float) -> float:
    """The factor of Kartoatmodjo & Schmidt, as rodlift writes it."""
    t_sep = float(u.k_to_degf(separator.temperature))
    p_sep = float(u.pa_to_psi(separator.pressure))
    return float(1.0 + 0.1595 * api**0.4078 * t_sep**-0.2466 * math.log10(p_sep / 114.7))


def zero_at(api: float, temperature: float) -> float:
    """The separator pressure, Pa, at which the factor of an oil is zero."""
    t_sep = float(u.k_to_degf(temperature))
    return float(u.psi_to_pa(114.7 * 10.0 ** (-1.0 / (0.1595 * api**0.4078 * t_sep**-0.2466))))


def test_the_example_of_the_issue() -> None:
    assert factor(COLD_VACUUM, API) == pytest.approx(-0.362, abs=5e-4)
    with pytest.raises(CorrelationDomainError, match=REFUSED):
        oil.solution_gor(PRESSURE, TEMPERATURE, API, GAS_SG, method=METHOD, separator=COLD_VACUUM)
    # At 260 K the factor is positive, and the ratio is that of the correlation, with the
    # numbers that rodlift has for an oil of 30 °API and below, written in full.
    warmer = Separator(pressure=5000.0, temperature=260.0)
    assert factor(warmer, API) == pytest.approx(0.168, abs=5e-4)
    t_f = float(u.k_to_degf(TEMPERATURE))
    written = (
        0.05958
        * (GAS_SG * factor(warmer, API)) ** 0.7972
        * u.pa_to_psi(PRESSURE) ** 1.0014
        * 10.0 ** (13.1405 * API / (t_f + 459.67))
    )
    ours = oil.solution_gor(PRESSURE, TEMPERATURE, API, GAS_SG, method=METHOD, separator=warmer)
    assert u.m3_per_m3_to_scf_per_stb(ours) == pytest.approx(written, rel=1e-12)
    assert ours == pytest.approx(11.9, abs=0.05)


def black_oil(correlation: str) -> Callable[[Separator], Any]:
    """The properties of the oil with one correlation of Kartoatmodjo & Schmidt."""

    def properties(separator: Separator) -> Any:
        chosen: dict[str, Any] = {correlation: METHOD}
        fluid = BlackOil(
            api=API,
            gas_sg=GAS_SG,
            gor=RS,
            separator=separator,
            correlations=Correlations(**chosen),
        )
        return fluid.properties(PRESSURE, TEMPERATURE)

    return properties


CALLS: dict[str, Callable[[Separator], Any]] = {
    "solution_gor": lambda separator: oil.solution_gor(
        PRESSURE, TEMPERATURE, API, GAS_SG, method=METHOD, separator=separator
    ),
    "bubble_point_pressure": lambda separator: oil.bubble_point_pressure(
        RS, TEMPERATURE, API, GAS_SG, method=METHOD, separator=separator
    ),
    "saturated_oil_fvf": lambda separator: oil.saturated_oil_fvf(
        RS, TEMPERATURE, API, GAS_SG, method=METHOD, separator=separator
    ),
    **{f"BlackOil with {name}": black_oil(name) for name in ("solution_gor", "oil_fvf")},
}


@pytest.mark.parametrize("name", sorted(CALLS))
def test_every_use_of_the_factor_refuses_it(name: str) -> None:
    CALLS[name](Separator())  # the separator of 100 psig: a factor of 1
    with pytest.raises(CorrelationDomainError, match=REFUSED):
        CALLS[name](COLD_VACUUM)


@pytest.mark.parametrize("name", sorted(CALLS))
def test_a_separator_at_0_degf_or_below_is_refused(name: str) -> None:
    with pytest.raises(InvalidInputError, match=r"requires a separator temperature above 0 °F"):
        CALLS[name](BELOW_0_DEGF)


@pytest.mark.parametrize(
    ("api", "temperature", "pressure"),
    # The table of the issue, where the factor is zero above 5 kPa, below which a
    # separator is reported as one in other units.
    [
        (15.0, 255.5, 28_306),
        (30.0, 255.5, 64_264),
        (45.0, 255.5, 94_212),
        (15.0, 256.0, 5_709),
        (30.0, 256.0, 19_226),
        (45.0, 256.0, 33_876),
    ],
)
def test_the_limit_is_where_the_factor_is_zero(
    api: float, temperature: float, pressure: float
) -> None:
    at_zero = zero_at(api, temperature)
    assert at_zero == pytest.approx(pressure, abs=0.5)
    below = Separator(pressure=at_zero * (1.0 - 1e-9), temperature=temperature)
    above = Separator(pressure=at_zero * (1.0 + 1e-6), temperature=temperature)
    with pytest.raises(CorrelationDomainError, match=r"^Kartoatmodjo-Schmidt has no value"):
        oil.solution_gor(PRESSURE, TEMPERATURE, api, GAS_SG, method=METHOD, separator=below)
    assert oil.solution_gor(PRESSURE, TEMPERATURE, api, GAS_SG, method=METHOD, separator=above) > 0


def test_the_lowest_of_the_factors_is_named() -> None:
    apis = np.array([10.0, 30.0, 25.0, math.nan])
    with pytest.raises(CorrelationDomainError, match=REFUSED):
        oil.solution_gor(PRESSURE, TEMPERATURE, apis, GAS_SG, method=METHOD, separator=COLD_VACUUM)


def test_a_missing_gravity_is_carried() -> None:
    """An API gravity that is NaN is not known: NaN, as for any state that is NaN."""
    assert factor(COLD_VACUUM, 10.0) > 0.0
    rs = oil.solution_gor(
        PRESSURE,
        TEMPERATURE,
        np.array([10.0, math.nan]),
        GAS_SG,
        method=METHOD,
        separator=COLD_VACUUM,
    )
    assert np.isfinite(rs[0])
    assert rs[0] > 0.0
    assert np.isnan(rs[1])


@example(log_pressure=3.7, temperature=255.4, api=70.0)  # refused
@example(log_pressure=9.0, temperature=255.4, api=70.0)  # above 114.7 psia: a factor above 1
@given(
    log_pressure=st.floats(3.7, 9.0),
    temperature=st.floats(255.4, 700.0),
    api=st.floats(5.0, 70.0),
)
def test_the_solution_gor_is_positive_or_refused(
    log_pressure: float, temperature: float, api: float
) -> None:
    """Any separator above 0 °F in the range of a state, and any oil: never NaN."""
    separator = Separator(pressure=10.0**log_pressure, temperature=temperature)
    call: dict[str, Any] = {"method": METHOD, "separator": separator}
    if factor(separator, api) <= -1e-12:
        with pytest.raises(CorrelationDomainError, match=r"^Kartoatmodjo-Schmidt has no value"):
            oil.solution_gor(PRESSURE, TEMPERATURE, api, GAS_SG, **call)
    elif factor(separator, api) >= 1e-12:
        assert oil.solution_gor(PRESSURE, TEMPERATURE, api, GAS_SG, **call) > 0.0


def test_a_traverse_stops_where_it_starts() -> None:
    fluid = BlackOil(
        api=API,
        gas_sg=GAS_SG,
        gor=RS,
        separator=COLD_VACUUM,
        correlations=Correlations(solution_gor=METHOD, oil_fvf=METHOD),
    )
    stopped = (
        "traverse stopped 0 m from its start: Kartoatmodjo-Schmidt has no value for a "
        "separator at 5000 Pa and 256 K"
    )
    with pytest.warns(RodliftWarning, match=f"^{stopped}"):
        r = pressure_traverse(
            Pipe.vertical_well(depth=1200.0, diameter=0.062),
            fluid,
            liquid_rate=20.0 / 86400.0,
            pressure=0.5e6,
            start="outlet",
            inlet_temperature=u.degc_to_k(60.0),
            outlet_temperature=u.degc_to_k(30.0),
        )
    assert r.status == "out_of_correlation_domain"
    assert r.distance.size == 1
