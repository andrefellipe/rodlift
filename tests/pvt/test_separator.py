"""A separator at which Vazquez & Beggs has no gas gravity at 100 psig (issue #336).

Vazquez & Beggs correct the gravity of the gas to a separator at 100 psig (114.7 psia) by
the factor ``1 + 5.912e-5 · API · T · log10(p / 114.7)``, with the separator's ``T`` in
°F and ``p`` in psia (Brill & Mukherjee 1999, Eq. B-9). Below 114.7 psia and above 0 °F
the factor is below 1, and for a separator far below that pressure and hot it is zero or
less. The functions of the correlation said nothing there, and gave a negative solution
GOR; they now raise :class:`~rodlift.exceptions.CorrelationDomainError`.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from rodlift import units as u
from rodlift.exceptions import CorrelationDomainError, RodliftWarning
from rodlift.pvt import BlackOil, Correlations, Separator, oil
from rodlift.traverse import Pipe, pressure_traverse

# The state and the oil of the issue.
PRESSURE = 1e7
TEMPERATURE = 350.0
API = 30.0
GAS_SG = 0.7
RS = 60.0
ABOVE_THE_BUBBLE_POINT = 3e7  # where the compressibility is that of a correlation
HOT_VACUUM = Separator(pressure=5000.0, temperature=400.0)
REFUSED = (
    r"^Vazquez-Beggs has no value for a separator at 5000 Pa and 400 K with an oil of "
    r"30 °API: the gas gravity that it corrects to a separator at 100 psig is not positive"
)


def factor(separator: Separator, api: float) -> float:
    """The factor of Eq. B-9 of Brill & Mukherjee (1999)."""
    t_sep = float(u.k_to_degf(separator.temperature))
    return 1.0 + 5.912e-5 * api * t_sep * math.log10(u.pa_to_psi(separator.pressure) / 114.7)


def zero_at(api: float, temperature: float) -> float:
    """The separator pressure, Pa, at which the factor of an oil is zero."""
    t_sep = float(u.k_to_degf(temperature))
    return float(u.psi_to_pa(114.7 * 10.0 ** (-1.0 / (5.912e-5 * api * t_sep))))


def test_the_example_of_the_issue() -> None:
    assert factor(HOT_VACUUM, API) < 0.0
    with pytest.raises(CorrelationDomainError, match=REFUSED):
        oil.solution_gor(
            PRESSURE, TEMPERATURE, API, GAS_SG, method="vazquez_beggs", separator=HOT_VACUUM
        )
    # At 6 kPa the factor is positive, and the ratio is that of the correlation, with
    # the numbers that rodlift has for an oil of 30 °API and below, written in full.
    warmer = Separator(pressure=6000.0, temperature=400.0)
    t_f = float(u.k_to_degf(TEMPERATURE))
    written = (
        0.0362
        * GAS_SG
        * factor(warmer, API)
        * u.pa_to_psi(PRESSURE) ** 1.0937
        * math.exp(25.7240 * API / (t_f + 459.67))
    )
    ours = oil.solution_gor(
        PRESSURE, TEMPERATURE, API, GAS_SG, method="vazquez_beggs", separator=warmer
    )
    assert ours > 0.0
    assert u.m3_per_m3_to_scf_per_stb(ours) == pytest.approx(written, rel=1e-12)


def black_oil(correlation: str) -> Callable[[Separator], Any]:
    """The properties of the oil with one correlation of Vazquez & Beggs, above its pb."""

    def properties(separator: Separator) -> Any:
        chosen: dict[str, Any] = {correlation: "vazquez_beggs"}
        fluid = BlackOil(
            api=API,
            gas_sg=GAS_SG,
            gor=RS,
            separator=separator,
            correlations=Correlations(**chosen),
        )
        return fluid.properties(ABOVE_THE_BUBBLE_POINT, TEMPERATURE)

    return properties


CALLS: dict[str, Callable[[Separator], Any]] = {
    "solution_gor": lambda separator: oil.solution_gor(
        PRESSURE, TEMPERATURE, API, GAS_SG, method="vazquez_beggs", separator=separator
    ),
    "bubble_point_pressure": lambda separator: oil.bubble_point_pressure(
        RS, TEMPERATURE, API, GAS_SG, method="vazquez_beggs", separator=separator
    ),
    "saturated_oil_fvf": lambda separator: oil.saturated_oil_fvf(
        RS, TEMPERATURE, API, GAS_SG, method="vazquez_beggs", separator=separator
    ),
    "oil_compressibility": lambda separator: oil.oil_compressibility(
        PRESSURE, TEMPERATURE, API, GAS_SG, RS, method="vazquez_beggs", separator=separator
    ),
    **{
        f"BlackOil with {name}": black_oil(name)
        for name in ("solution_gor", "oil_fvf", "oil_compressibility")
    },
}


@pytest.mark.parametrize("name", sorted(CALLS))
def test_every_use_of_the_factor_refuses_it(name: str) -> None:
    CALLS[name](Separator())  # the separator of 100 psig: a factor of 1
    with pytest.raises(CorrelationDomainError, match=REFUSED):
        CALLS[name](HOT_VACUUM)


@pytest.mark.parametrize(
    ("api", "temperature"),
    # Where the factor is zero above 5 kPa, below which a separator is reported as one in
    # other units: from 5.4 kPa (30 °API, 400 K) to 351 kPa (60 °API, 700 K).
    [(30.0, 400.0), (60.0, 330.0), (45.0, 400.0), (20.0, 600.0), (30.0, 500.0), (60.0, 700.0)],
)
def test_the_limit_is_where_the_factor_is_zero(api: float, temperature: float) -> None:
    at_zero = zero_at(api, temperature)
    assert 5000.0 < at_zero < 4e5
    below = Separator(pressure=at_zero * (1.0 - 1e-9), temperature=temperature)
    above = Separator(pressure=at_zero * (1.0 + 1e-6), temperature=temperature)
    kw: dict[str, Any] = {"method": "vazquez_beggs"}
    with pytest.raises(CorrelationDomainError, match=r"^Vazquez-Beggs has no value"):
        oil.solution_gor(PRESSURE, TEMPERATURE, api, GAS_SG, separator=below, **kw)
    assert oil.solution_gor(PRESSURE, TEMPERATURE, api, GAS_SG, separator=above, **kw) > 0.0


def test_the_lowest_of_the_factors_is_named() -> None:
    apis = np.array([10.0, 30.0, 25.0, math.nan])
    with pytest.raises(CorrelationDomainError, match=REFUSED):
        oil.solution_gor(
            PRESSURE, TEMPERATURE, apis, GAS_SG, method="vazquez_beggs", separator=HOT_VACUUM
        )


def test_a_missing_gravity_is_carried() -> None:
    """An API gravity that is NaN is not known: NaN, as for any state that is NaN."""
    rs = oil.solution_gor(
        PRESSURE,
        TEMPERATURE,
        np.array([10.0, math.nan]),
        GAS_SG,
        method="vazquez_beggs",
        separator=HOT_VACUUM,
    )
    assert np.isfinite(rs[0])
    assert rs[0] > 0.0
    assert np.isnan(rs[1])


@example(log_pressure=3.7, temperature=700.0, api=70.0)  # refused
@example(log_pressure=9.0, temperature=200.0, api=70.0)  # refused too: below 0 °F, at 1 GPa
@given(
    log_pressure=st.floats(3.7, 9.0),
    temperature=st.floats(200.0, 700.0),
    api=st.floats(5.0, 70.0),
)
def test_the_solution_gor_is_positive_or_refused(
    log_pressure: float, temperature: float, api: float
) -> None:
    """Any separator of the range of a state, and any oil: never a negative ratio."""
    separator = Separator(pressure=10.0**log_pressure, temperature=temperature)
    call: dict[str, Any] = {"method": "vazquez_beggs", "separator": separator}
    if factor(separator, api) <= -1e-12:
        with pytest.raises(CorrelationDomainError, match=r"^Vazquez-Beggs has no value"):
            oil.solution_gor(PRESSURE, TEMPERATURE, api, GAS_SG, **call)
    elif factor(separator, api) >= 1e-12:
        assert oil.solution_gor(PRESSURE, TEMPERATURE, api, GAS_SG, **call) > 0.0


def test_a_traverse_stops_where_it_starts() -> None:
    fluid = BlackOil(
        api=API,
        gas_sg=GAS_SG,
        gor=RS,
        separator=HOT_VACUUM,
        correlations=Correlations(solution_gor="vazquez_beggs", oil_fvf="vazquez_beggs"),
    )
    stopped = "traverse stopped 0 m from its start: Vazquez-Beggs has no value for a separator"
    with pytest.warns(RodliftWarning, match=f"^{stopped} at 5000 Pa and 400 K"):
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
