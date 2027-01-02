"""The fluid properties at their limits (#74).

The lightest gas of a fluid with non-hydrocarbon gases, a state without a pressure or a
temperature, water with gas in solution and water alone, a dead oil colder than the data
of its viscosity correlation, and the gas-oil surface tension at high pressure.
"""

from __future__ import annotations

import dataclasses
import math
import re
import warnings
from typing import Any

import numpy as np
import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from rodlift import units as u
from rodlift.exceptions import (
    CorrelationDomainError,
    CorrelationRangeWarning,
    InvalidInputError,
    UnitsWarning,
)
from rodlift.pvt import BlackOil, Correlations, PVTTable, gas, liquid, oil, water
from rodlift.pvt.black_oil import AIR_DENSITY_STANDARD, WATER_DENSITY_STANDARD

GASSY = BlackOil(api=30.0, gas_sg=0.75, gor=90.0, water_cut=0.2)
# 2 % of nitrogen, 5 % of carbon dioxide and 3 % of hydrogen sulfide in the gas.
SOUR = BlackOil(api=35.0, gas_sg=0.75, gor=150.0, y_n2=0.02, y_co2=0.05, y_h2s=0.03)


def inert_sg(fluid: BlackOil) -> float:
    """What the non-hydrocarbon gases of ``fluid`` add to the gravity of its gas."""
    return 0.967 * fluid.y_n2 + 1.52 * fluid.y_co2 + 1.18 * fluid.y_h2s


def hydrocarbon_sg(sg: Any, fluid: BlackOil) -> Any:
    """Gravity of the hydrocarbons of a gas with the non-hydrocarbon gases of ``fluid``."""
    return (np.asarray(sg) - inert_sg(fluid)) / (1.0 - fluid.y_n2 - fluid.y_co2 - fluid.y_h2s)


def quiet_fluid(**kw: Any) -> BlackOil:
    """A fluid whose gas may have hydrocarbons lighter than methane, which is reported."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        return BlackOil(**kw)


# --------------------------------------------------------------------------- #
# The lightest gas (Brill & Mukherjee 1999, Eqs. B-33 to B-35)
# --------------------------------------------------------------------------- #
def test_hydrocarbons_of_the_free_gas_are_not_lighter_than_methane() -> None:
    """The first gas to leave the oil is methane with the inert gases of the fluid.

    Until #74 the limit of 0.56 was applied to the gas with them: hydrocarbons of 0.477,
    lighter than methane (0.554), and a gas density of 106.5 kg/m³ at 0.8 pb.
    """
    pb = float(SOUR.bubble_point(350.0))
    props = SOUR.properties(np.array([0.05, 0.2, 0.5, 0.8, 0.95, 0.999]) * pb, 350.0)
    free = np.asarray(props.free_gas_sg)
    lightest = 0.56 * 0.90 + inert_sg(SOUR)
    assert lightest == pytest.approx(0.63474, abs=5e-6)
    assert np.all(free[:2] > lightest)
    np.testing.assert_allclose(free[2:], lightest, rtol=1e-12)
    np.testing.assert_allclose(hydrocarbon_sg(free[2:], SOUR), 0.56, rtol=1e-12)
    assert np.asarray(props.gas_density)[3] == pytest.approx(125.08, abs=0.01)


@pytest.mark.parametrize(("gas_sg", "y_co2"), [(0.555, 0.0), (0.6, 0.1)])
def test_gas_lighter_than_the_lightest_is_not_split(gas_sg: float, y_co2: float) -> None:
    """Its free and its dissolved part both have its gravity: no mass is created.

    Until #74 the free gas of such a fluid was given the gravity 0.56 all the same, more
    than the gas that was produced weighs.
    """
    light = quiet_fluid(api=35.0, gas_sg=gas_sg, gor=150.0, y_co2=y_co2)
    assert light._lightest_gas_sg == gas_sg
    pb = float(light.bubble_point(350.0))
    props = light.properties(np.array([0.1, 0.5, 0.9, 1.2]) * pb, 350.0)
    np.testing.assert_allclose(props.free_gas_sg, gas_sg, rtol=1e-13)
    np.testing.assert_allclose(props.dissolved_gas_sg, gas_sg, rtol=1e-13)


@pytest.mark.parametrize(
    ("gor", "water_cut", "temperature"), [(20.0, 0.9, 330.0), (90.0, 0.44, 350.0)]
)
def test_gas_gravities_are_those_of_the_produced_gas_where_none_is_free(
    gor: float, water_cut: float, temperature: float
) -> None:
    """Above the bubble point, and below it where the water holds what the oil does not.

    Until #74 the free gas of the second case, of which there is none, had the gravity
    0.56, and the gas in solution was left with all of the mass.
    """
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=gor, water_cut=water_cut)
    pb = float(fluid.bubble_point(temperature))
    props = fluid.properties(np.array([0.99, 0.999, 1.0, 1.5]) * pb, temperature)
    rs, rw = np.asarray(props.rs), np.asarray(props.rw)
    assert np.all(rs[:2] < gor)
    assert np.all(rw[:2] > 0.0)  # the oil does not hold all of the gas: the water does
    free = (1.0 - water_cut) * (gor - rs) - water_cut * rw
    assert np.all(np.abs(free) <= 1e-12 * (1.0 - water_cut) * gor)
    np.testing.assert_array_equal(props.free_gas_sg, 0.7)
    np.testing.assert_array_equal(props.dissolved_gas_sg, 0.7)
    # With free gas, just below: the lightest gas, and the rest in solution.
    below = fluid.properties(0.5 * pb, temperature)
    assert 0.56 <= float(below.free_gas_sg) < 0.7 < float(below.dissolved_gas_sg)


@pytest.mark.parametrize(
    ("fluid", "first"),
    [
        (BlackOil(api=30.0, gas_sg=0.7, gor=90.0), 0.56),
        (GASSY, 0.56),
        (SOUR, 0.56 * 0.9 + 0.967 * 0.02 + 1.52 * 0.05 + 1.18 * 0.03),
        # Katz's gravity of the gas in solution in an oil of 12 °API is 0.49 at most.
        (BlackOil(api=12.0, gas_sg=0.7, gor=90.0), 0.7),
        # A gas as light as methane is not split.
        (BlackOil(api=30.0, gas_sg=0.56, gor=90.0), 0.56),
    ],
)
def test_first_free_gas_is_the_lightest_where_the_gas_in_solution_is_heavier_than_all(
    fluid: BlackOil, first: float
) -> None:
    """The limit of the gravity of the free gas as the free gas goes to none (#523).

    Where Katz's gravity of the gas in solution is above that of all the gas, the first
    free gas is the lightest that the fluid can hold, and where it is not, it has the
    gravity of all the gas. :meth:`BlackOil.properties` reports the gravity of all the
    gas where none is free: the pump chamber asks for the gas that is free next.
    """
    gor, fw = fluid.gor, fluid.water_cut
    assert fluid._first_free_gas_sg(gor) == pytest.approx(first, rel=1e-15)
    katz = float(oil.dissolved_gas_sg_katz(fluid.api, gor))
    assert (katz > fluid.gas_sg) == (first < fluid.gas_sg) or fluid.gas_sg == 0.56
    # A share of the gas free, and the oil with the rest: the balance of the fluid model.
    for share in (1e-3, 1e-6, 1e-9):
        rs = np.array([gor * (1.0 - share / (1.0 - fw))])
        free, _ = fluid._gas_gravities(rs, np.array([0.0]))
        assert float(free[0]) == pytest.approx(first, abs=1e-6)
    # And through the properties, a millionth below the pressure of the first free gas.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        low, high = 1.0e5, 2.0 * float(fluid.bubble_point(350.0))
        while high > low * (1.0 + 1e-12):
            middle = math.sqrt(low * high)
            there = fluid.properties(middle, 350.0)
            gas = (1.0 - fw) * (gor - float(there.rs)) - fw * float(there.rw)
            low, high = (middle, high) if gas > 1e-9 * gor else (low, middle)
        below = fluid.properties(low * (1.0 - 1e-6), 350.0)
        above = fluid.properties(low * (1.0 + 1e-6), 350.0)
    assert float(below.free_gas_sg) == pytest.approx(first, abs=1e-9)
    assert fluid._first_free_gas_sg(float(below.rs)) == pytest.approx(first, rel=1e-15)
    assert float(above.free_gas_sg) == fluid.gas_sg


def test_first_free_gas_has_the_gravity_of_all_the_gas_where_katz_gives_that_gravity() -> None:
    """Katz's gravity equal to that of all the gas: the gas in solution is not heavier.

    An oil of 30 °API without gas in solution has a gravity of (30 + 12.5)/50 = 0.85 on
    the fit of Katz's chart. With the water holding all the gas but a millionth of it,
    the balance of the fluid model gives the free gas that gravity, and not the lightest.
    """
    fluid = BlackOil(api=30.0, gas_sg=0.85, gor=90.0, water_cut=0.5)
    assert float(oil.dissolved_gas_sg_katz(30.0, 0.0)) == 0.85
    assert fluid._first_free_gas_sg(0.0) == 0.85
    free, dissolved = fluid._gas_gravities(np.array([0.0]), np.array([90.0 * (1.0 - 1e-6)]))
    assert float(free[0]) == pytest.approx(0.85, abs=1e-8)
    assert float(dissolved[0]) == 0.85
    # A gas lighter by a thousandth, and the first free gas is the lightest.
    lighter = BlackOil(api=30.0, gas_sg=0.849, gor=90.0, water_cut=0.5)
    assert lighter._first_free_gas_sg(0.0) == 0.56
    free, _ = lighter._gas_gravities(np.array([0.0]), np.array([90.0 * (1.0 - 1e-6)]))
    assert float(free[0]) == pytest.approx(0.56, abs=1e-8)


_FLUIDS = st.builds(
    quiet_fluid,
    api=st.floats(15.0, 50.0),
    gas_sg=st.floats(0.6, 1.2),
    gor=st.floats(5.0, 270.0),
    water_cut=st.sampled_from([0.0, 0.3, 0.7, 0.95]),
    water_sg=st.floats(1.0, 1.15),
    y_n2=st.floats(0.0, 0.1),
    y_co2=st.floats(0.0, 0.2),
    y_h2s=st.floats(0.0, 0.1),
)


@settings(max_examples=200, deadline=None)
@given(fluid=_FLUIDS, temperature=st.floats(300.0, 410.0), frac=st.floats(0.02, 1.5))
def test_fluid_in_situ_weighs_what_was_produced(
    fluid: BlackOil, temperature: float, frac: float
) -> None:
    """Oil, water and gas in situ have the mass of the stock-tank oil, water and gas.

    Each liquid carries the gas in solution in it. Until #74 the gas in solution in the
    water was taken from the free gas and added to nothing: 0.1 % of the mass of a fluid
    with a water cut of 50 % was missing at 20 MPa.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        p = frac * float(fluid.bubble_point(temperature))
        assume(p >= 5.0e3)  # below it rodlift takes a pressure for psi or bar, and warns
        props = fluid.properties(p, temperature)
    fw = fluid.water_cut
    fo = 1.0 - fw
    total = fo * fluid.gor  # standard volumes of gas per volume of stock-tank liquid
    dissolved = fo * float(props.rs) + fw * float(props.rw)
    free = total - dissolved
    assert free >= -1e-12 * total
    sgd, sgf = float(props.dissolved_gas_sg), float(props.free_gas_sg)
    # The gas: free and in solution, in the oil and in the water.
    assert dissolved * sgd + free * sgf == pytest.approx(total * fluid.gas_sg, rel=1e-9)
    lightest = min(
        0.56 * (1.0 - fluid.y_n2 - fluid.y_co2 - fluid.y_h2s) + inert_sg(fluid), fluid.gas_sg
    )
    assert lightest * (1.0 - 1e-12) <= sgf <= fluid.gas_sg * (1.0 + 1e-12)
    assert sgd >= fluid.gas_sg * (1.0 - 1e-12)
    # The whole fluid, from the densities and the volume factors of its three phases.
    in_situ = (
        fo * float(props.bo) * float(props.oil_density)
        + fw * float(props.bw) * float(props.water_density)
        + free * float(props.bg) * float(props.gas_density)
    )
    produced = (
        WATER_DENSITY_STANDARD * (fo * fluid.oil_sg + fw * fluid.water_sg)
        + AIR_DENSITY_STANDARD * fluid.gas_sg * total
    )
    assert in_situ == pytest.approx(produced, rel=1e-9)


@settings(max_examples=200, deadline=None)
@given(fluid=_FLUIDS, part=st.floats(0.0, 1.0), share=st.floats(1e-9, 1e-4))
def test_first_free_gas_of_any_fluid_is_the_limit_of_its_free_gas(
    fluid: BlackOil, part: float, share: float
) -> None:
    """With a small share of the gas free, whatever the oil and the water hold (#523).

    The free gas then has one of two gravities, within what the rounding of the balance
    leaves of so little gas: the lightest where Katz's gravity of the gas in solution is
    above that of all the gas, and that of all the gas where it is below. Within 0.001
    of it the free gas goes from the one to the other, and the fluid is left out.
    """
    fw = fluid.water_cut
    fo = 1.0 - fw
    total = fo * fluid.gor
    # Without water the oil holds all the gas that is not free; with water, a part of it.
    rs = fluid.gor * (1.0 - share) * (part if fw > 0.0 else 1.0)
    rw = (total * (1.0 - share) - rs * fo) / fw if fw > 0.0 else 0.0
    katz = float(oil.dissolved_gas_sg_katz(fluid.api, rs))
    assume(abs(katz - fluid.gas_sg) > 1e-3)
    lightest = min(
        0.56 * (1.0 - fluid.y_n2 - fluid.y_co2 - fluid.y_h2s) + inert_sg(fluid), fluid.gas_sg
    )
    first = fluid._first_free_gas_sg(rs)
    assert first == pytest.approx(lightest if katz > fluid.gas_sg else fluid.gas_sg, rel=1e-14)
    free, dissolved = fluid._gas_gravities(np.array([rs]), np.array([rw]))
    assert float(free[0]) == pytest.approx(first, abs=1e-6)
    # Next to none of the gas is free: the gas in solution is all but all the gas.
    assert float(dissolved[0]) == pytest.approx(fluid.gas_sg, abs=1e-4)
    # Where none is free the fluid model reports the gravity of all the gas for both.
    none = fluid._gas_gravities(np.array([rs]), np.array([rw + total * share / max(fw, 1e-300)]))
    if fw > 0.0:
        assert (float(none[0][0]), float(none[1][0])) == (fluid.gas_sg, fluid.gas_sg)


def test_gas_with_hydrocarbons_lighter_than_methane_is_reported_once() -> None:
    """A gas gravity of 0.56 given with 30 % of carbon dioxide: hydrocarbons of 0.149.

    It is what comes of giving the gravity of the hydrocarbons alone as ``gas_sg``. The
    fluid says so when it is created, and not again at each of its evaluations.
    """
    with pytest.warns(CorrelationRangeWarning, match=r"gravity of 0\.149, below that of") as record:
        fluid = BlackOil(api=35.0, gas_sg=0.56, gor=100.0, y_co2=0.3)
    assert [w.filename for w in record] == [__file__]
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        props = fluid.properties(np.array([2e6, 2e7]), 350.0)
    np.testing.assert_array_equal(props.free_gas_sg, 0.56)


def test_inert_gases_cannot_weigh_as_much_as_the_gas() -> None:
    """Without hydrocarbons, or with a negative amount of them, there is no gas to describe."""
    for gas_sg in (0.56, 1.52 * 0.4):  # lighter than its carbon dioxide, and as heavy
        with pytest.raises(InvalidInputError, match="alone weigh as much as the gas or more"):
            BlackOil(api=35.0, gas_sg=gas_sg, gor=100.0, y_co2=0.4)
        with pytest.raises(InvalidInputError, match="alone weigh as much as the gas or more"):
            gas.pseudo_critical_properties(gas_sg, y_co2=0.4)
        with pytest.raises(InvalidInputError, match="alone weigh as much as the gas or more"):
            gas.z_factor(5e6, 350.0, gas_sg, y_co2=0.4)


@pytest.mark.parametrize("kw", [{"gor": 0.0}, {"water_cut": 1.0}])
def test_gas_of_a_fluid_that_produces_none_is_not_checked(kw: dict[str, float]) -> None:
    """A dead oil and water alone: their gas gravity describes nothing."""
    args: dict[str, Any] = {"api": 35.0, "gas_sg": 0.56, "gor": 100.0, "y_co2": 0.4, **kw}
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        fluid = BlackOil(**args)
        props = fluid.properties(np.array([2e6, 2e7]), 350.0)
    np.testing.assert_array_equal(props.free_gas_sg, 0.56)
    np.testing.assert_array_equal(props.dissolved_gas_sg, 0.56)


def test_gas_functions_report_hydrocarbons_lighter_than_methane() -> None:
    """The z-factor and the pseudo-critical properties, at the caller's line."""
    with pytest.warns(CorrelationRangeWarning, match=r"gravity of 0\.206, below that of") as record:
        z = gas.z_factor(5e6, 350.0, np.array([0.9, 0.6]), y_co2=0.3)  # 0.634 and 0.206
    assert [w.filename for w in record] == [__file__]
    assert np.all(np.isfinite(z))
    with pytest.warns(CorrelationRangeWarning, match="hydrocarbon part of the gas") as record:
        gas.pseudo_critical_properties(0.56, y_co2=0.3)
    assert [w.filename for w in record] == [__file__]
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        gas.pseudo_critical_properties(0.554)  # methane
        gas.z_factor(5e6, 350.0, 0.7, y_co2=0.05)  # hydrocarbons of 0.657


# --------------------------------------------------------------------------- #
# A state without a pressure or a temperature
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("pressure", "temperature"),
    [(math.nan, 350.0), (5e6, math.nan), (math.nan, math.nan), (math.inf, 350.0), (5e6, math.inf)],
)
def test_state_without_a_pressure_or_a_temperature_has_no_properties(
    pressure: float, temperature: float
) -> None:
    """Every property is NaN, and nothing is warned about.

    Until #74 a NaN pressure gave NaN in some properties and plausible numbers in others
    (the bubble point, the viscosities of the dead oil and of the water, the volume
    factor of the water), with a warning that the z-factor had not converged.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        props = GASSY.properties(pressure, temperature)
        both = GASSY.properties(np.full((2, 3), pressure), np.full(3, temperature))
    for name in props.__slots__:
        value = getattr(props, name)
        assert isinstance(value, float), name
        assert math.isnan(value), name
        assert getattr(both, name).shape == (2, 3), name
        assert np.all(np.isnan(getattr(both, name))), name


def test_states_without_a_pressure_do_not_change_the_others() -> None:
    """The states that have both are those of a call without the others, to the last bit."""
    nan = math.nan
    p = np.array([nan, 5e6, nan, 2e7, 1e6, math.inf])
    t = np.array([350.0, 350.0, nan, nan, 320.0, 320.0])
    given = np.array([1, 4])
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        props = GASSY.properties(p, t)
        alone = GASSY.properties(p[given], t[given])
        grid = GASSY.properties(np.array([[5e6], [nan]]), np.array([330.0, nan, 350.0]))
        row = GASSY.properties(5e6, np.array([330.0, 350.0]))
    for name in props.__slots__:
        value = np.asarray(getattr(props, name))
        np.testing.assert_array_equal(value[given], getattr(alone, name), err_msg=name)
        assert np.all(np.isnan(np.delete(value, given))), name
        value = np.asarray(getattr(grid, name))
        assert value.shape == (2, 3), name
        np.testing.assert_array_equal(value[0, [0, 2]], getattr(row, name), err_msg=name)
        assert np.all(np.isnan(value[1])), name
        assert math.isnan(value[0, 1]), name


def test_state_without_a_pressure_does_not_hide_an_impossible_one() -> None:
    """A pressure or a temperature that is not positive is still refused."""
    states: tuple[tuple[Any, Any], ...] = (
        ([math.nan, -1.0], 350.0),
        (5e6, [math.nan, 0.0]),
        (-math.inf, 350.0),
    )
    for pressure, temperature in states:
        # Warnings are errors here: nothing is said of the units of -1 Pa or of 0 K
        # before they are refused (#356).
        with pytest.raises(InvalidInputError, match="must be positive"):
            GASSY.properties(pressure, temperature)


def test_functions_of_the_pressure_give_nan_without_one() -> None:
    """Until #74 these three gave a number, or a warning, for a pressure that is NaN."""
    nan = math.nan
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        z = gas.z_factor(np.array([nan, 5e6]), np.array([350.0, nan]), 0.7)
        assert math.isnan(gas.z_factor(nan, 350.0, 0.7))
        reduced = gas.z_factor_dranchuk_abou_kassem(np.array([nan, 2.0, 2.0]), [1.5, nan, 1.5])
        above = oil.undersaturated_oil_viscosity(2e-3, np.array([nan, 2e7, 2e7]), [1e7, nan, 1e7])
        live = oil.live_oil_viscosity(5e-3, np.array([nan, 0.0, 50.0]))
    assert np.all(np.isnan(z))
    assert np.isnan(reduced).tolist() == [True, True, False]
    assert np.isnan(above).tolist() == [True, True, False]
    assert np.isnan(live).tolist() == [True, False, False]
    assert np.asarray(live)[1] == 5e-3  # no gas in solution: the dead oil


# --------------------------------------------------------------------------- #
# Water
# --------------------------------------------------------------------------- #
def test_water_density_carries_its_gas_in_solution() -> None:
    """The gas that the water holds is taken from the free gas: its mass is the water's."""
    fluid = BlackOil(api=40.0, gas_sg=0.75, gor=300.0, water_cut=0.5, water_sg=1.05)
    props = fluid.properties(2e7, 350.0)
    rw, sgd, bw = float(props.rw), float(props.dissolved_gas_sg), float(props.bw)
    assert rw == pytest.approx(1.969, abs=5e-4)
    assert bw == pytest.approx(1.0158, abs=5e-5)
    water_alone = WATER_DENSITY_STANDARD * 1.05 / bw
    gas_in_it = AIR_DENSITY_STANDARD * rw * sgd / bw
    assert float(props.water_density) == pytest.approx(water_alone + gas_in_it, rel=1e-14)
    assert gas_in_it == pytest.approx(2.17, abs=0.005)  # kg/m³, of 1,034.87


def test_water_volume_factor_is_not_limited_to_one() -> None:
    """Gould's equation as it is written: cold water under pressure is compressed.

    Brill & Beggs (1991), p. 2-22: the factor "always increases with decreasing
    pressure". Until #74 it was 1 wherever the equation gives less, and the water had
    no compressibility there: at 80 °F from 841 psia up.
    """
    p, t = u.psi_to_pa(4000.0), u.degf_to_k(80.0)
    gould = 1.0 + 1.2e-4 * 20.0 + 1e-6 * 20.0**2 - 3.33e-6 * 4000.0
    assert water.water_fvf(p, t) == pytest.approx(gould)
    assert water.water_fvf(p, t) == pytest.approx(0.98948, abs=5e-6)
    assert water.water_fvf(u.P_STANDARD, u.T_STANDARD) == pytest.approx(1.0 - 3.33e-6 * 14.696)
    hot = water.water_fvf(u.psi_to_pa(1000.0), u.degf_to_k(250.0))  # above 1: unchanged
    assert hot == pytest.approx(1.0 + 1.2e-4 * 190.0 + 1e-6 * 190.0**2 - 3.33e-6 * 1000.0)


@given(p1=st.floats(14.7, 15000.0), p2=st.floats(14.7, 15000.0), t=st.floats(40.0, 400.0))
def test_water_is_compressed_alike_at_every_pressure(p1: float, p2: float, t: float) -> None:
    """The volume factor falls by 3.33e-6 per psi, also where it is below 1."""
    kelvin = u.degf_to_k(t)
    bw1 = float(water.water_fvf(u.psi_to_pa(p1), kelvin))
    bw2 = float(water.water_fvf(u.psi_to_pa(p2), kelvin))
    assert bw2 - bw1 == pytest.approx(-3.33e-6 * (p2 - p1), abs=1e-12)


@given(
    pressure=st.floats(1.0e3, 2.0e8),
    temperature=st.floats(260.0, 480.0),
    water_sg=st.floats(1.0, 1.2),
)
def test_water_never_holds_a_negative_amount_of_gas(
    pressure: float, temperature: float, water_sg: float
) -> None:
    """The chart starts at atmospheric pressure, with none; below it there is none.

    Until #74 the straight line through its first two pressures was followed below the
    first one: −0.0098 m³/m³ at 50 kPa and 350 K. Below 5 kPa the pressure is also
    reported as one in other units than pascal.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UnitsWarning)
        rw = float(water.water_gas_solubility(pressure, temperature, water_sg))
    assert rw >= 0.0
    if pressure <= u.P_STANDARD:
        assert rw == 0.0
    if pressure >= 2.0 * u.P_STANDARD:
        assert rw > 0.0


def test_water_alone_is_a_fluid() -> None:
    """A water cut of 1: no oil, and no gas, which is produced with the oil.

    Until #74 it was refused, and a fluid of water was written with a water cut just
    below 1.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        wet = BlackOil(api=30.0, gas_sg=0.7, gor=100.0, water_cut=1.0, water_sg=1.05)
        # Colder than the data of the dead-oil viscosity, and below the lowest pressure
        # of the oil compressibility: there is no oil to warn about.
        props = wet.properties(np.array([1e5, 1e6, 2e7]), 285.0)
    assert not wet._produces_oil
    assert not wet._produces_gas
    np.testing.assert_array_equal(props.rw, 0.0)
    np.testing.assert_array_equal(props.free_gas_sg, 0.7)
    np.testing.assert_array_equal(props.dissolved_gas_sg, 0.7)
    bw = np.asarray(water.water_fvf(np.array([1e5, 1e6, 2e7]), 285.0))
    np.testing.assert_array_equal(props.bw, bw)
    np.testing.assert_allclose(props.water_density, WATER_DENSITY_STANDARD * 1.05 / bw, rtol=1e-15)
    for name in props.__slots__:
        if name != "oil_compressibility":  # NaN below the bubble point of the oil
            assert np.all(np.isfinite(getattr(props, name))), name
    # The same water with a trace of dead oil.
    trace = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=1.0 - 1e-12, water_sg=1.05)
    almost = trace.properties(np.array([1e5, 1e6, 2e7]), 320.0)
    exact = wet.properties(np.array([1e5, 1e6, 2e7]), 320.0)
    for name in ("rw", "bw", "water_density", "water_viscosity"):
        np.testing.assert_array_equal(getattr(almost, name), getattr(exact, name), err_msg=name)


@pytest.mark.parametrize("pressure", [3.0e6, np.array([3.0e6, 5.0e6])])
def test_a_trace_of_oil_says_nothing_of_its_ranges(pressure: Any) -> None:
    """From a water cut of 0.99999 (#524), for one state and for several: an oil of 8 °API
    is out of the range of its viscosity. The properties of the oil are there all the same."""
    limit = 1.0 - 1e-5
    below = BlackOil(api=8.0, gas_sg=0.7, gor=5.0, water_cut=math.nextafter(limit, 0.0))
    with pytest.warns(CorrelationRangeWarning, match="not valid below 10 °API"):
        said = below.properties(pressure, 340.0)
    for water_cut in (limit, 1.0):
        trace = dataclasses.replace(below, water_cut=water_cut)
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            silent = trace.properties(pressure, 340.0)
        np.testing.assert_array_equal(silent.oil_viscosity, said.oil_viscosity)


# --------------------------------------------------------------------------- #
# Water viscosity outside the temperatures of its chart (#162)
# --------------------------------------------------------------------------- #
def _van_wingen_fit(t_degf: Any) -> Any:
    """The fit as printed (Brill & Beggs 1991, p. 2-54), cP."""
    t = np.asarray(t_degf, dtype=float)
    return np.exp(1.003 - 1.479e-2 * t + 1.982e-5 * t**2)


def test_water_viscosity_reports_a_temperature_outside_its_chart() -> None:
    """Van Wingen's chart has points from about 30 to 320 °F; the two limits are inside."""
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        inside = water.water_viscosity(u.degf_to_k(np.array([30.0, 60.0, 212.0, 320.0])))
    assert np.all(np.diff(inside) < 0.0)
    np.testing.assert_allclose(
        u.pa_s_to_cp(inside), _van_wingen_fit([30.0, 60.0, 212.0, 320.0]), rtol=1e-12
    )
    for outside in (29.9, 320.1, 500.0):
        with pytest.warns(CorrelationRangeWarning, match=r"outside 30 to 320 °F") as record:
            water.water_viscosity(u.degf_to_k(outside))
        assert [w.filename for w in record] == [__file__]


def test_water_viscosity_is_held_at_the_minimum_of_its_fit() -> None:
    """#162. The exponent of the fit is a parabola in the temperature.

    Its minimum is at 373.1 °F (462.7 K), 0.1727 cP. Beyond it the fit rises again, to
    0.58 cP at 600 K, while water keeps thinning as it gets hotter.
    """
    assert float(water._VW_T_FLAT) == pytest.approx(373.108, abs=5e-4)
    assert float(u.degf_to_k(water._VW_T_FLAT)) == pytest.approx(462.65, abs=0.01)
    assert float(_van_wingen_fit(u.k_to_degf(600.0))) == pytest.approx(0.58, abs=0.005)
    with pytest.warns(CorrelationRangeWarning, match="held at the minimum of the fit"):
        hot = np.asarray(water.water_viscosity(u.degf_to_k(np.array([373.2, 400.0, 500.0, 600.0]))))
    np.testing.assert_allclose(u.pa_s_to_cp(hot), 0.17271, rtol=3e-5)
    np.testing.assert_array_equal(hot, hot[0])
    # Up to the minimum the fit is used as it is printed, beyond its chart too.
    with pytest.warns(CorrelationRangeWarning):
        falling = water.water_viscosity(u.degf_to_k(np.array([0.0, 20.0, 330.0, 350.0, 373.0])))
    np.testing.assert_allclose(
        u.pa_s_to_cp(falling), _van_wingen_fit([0.0, 20.0, 330.0, 350.0, 373.0]), rtol=1e-12
    )
    # The salinity factor multiplies the held value as any other.
    with pytest.warns(CorrelationRangeWarning):
        brine = float(water.water_viscosity(500.0, 1.1))
    salt = 100.0 * (1.1 - 1.0) / (0.66 * 1.1)
    assert brine == pytest.approx(float(hot[0]) * (1.0 + 0.5 / 24.0 * salt), rel=1e-12)


@settings(max_examples=300, deadline=None)
@given(t1=st.floats(240.0, 700.0), t2=st.floats(240.0, 700.0), sg=st.floats(1.0, 1.2))
def test_water_viscosity_never_rises_with_temperature(t1: float, t2: float, sg: float) -> None:
    cold, hot = sorted((t1, t2))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        mu = np.asarray(water.water_viscosity(np.array([cold, hot]), sg))
    assert mu[1] <= mu[0] * (1.0 + 1e-12)
    assert np.all(mu > 0.0)


def test_fluid_reports_its_hot_water_at_the_line_of_the_caller() -> None:
    """The warning of the chart, issued again where ``properties`` was called."""
    kw: dict[str, Any] = {
        "api": 30.0,
        "gas_sg": 0.75,
        "gor": 90.0,
        "correlations": Correlations(dead_oil_viscosity="beal"),
    }
    wet = BlackOil(water_cut=0.3, **kw)
    with pytest.warns(CorrelationRangeWarning, match="Van Wingen water viscosity") as record:
        props = wet.properties(5e6, 440.0)
    assert [w.filename for w in record] == [__file__]
    salt = 100.0 * (wet.water_sg - 1.0) / (0.66 * wet.water_sg)
    fit = float(u.cp_to_pa_s(_van_wingen_fit(u.k_to_degf(440.0)))) * (1.0 + 0.5 / 24.0 * salt)
    assert props.water_viscosity == pytest.approx(fit, rel=1e-12)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        wet.properties(5e6, 430.0)  # 314.3 °F, on the chart
        # A fluid without water: its water is reported for completeness only.
        dry = BlackOil(**kw)
        assert dry.properties(5e6, 440.0).water_viscosity == props.water_viscosity


# --------------------------------------------------------------------------- #
# A brine beyond the charts of its solids (#273)
# --------------------------------------------------------------------------- #
def test_the_gravities_at_which_the_charts_of_solids_end() -> None:
    """Where each chart that takes the solids of a water ends, and the gravity of rodlift.

    Brill & Beggs (1991): Frick's ratio of brine to pure-water viscosity (Fig. 2.33) goes
    to 24 % of solids; the curve of brine density from which the solids are found
    (Fig. 2.19, after McCain 1990, Fig. 16-8) ends at 26 % and 75.0 lb/ft³ (75.1 in
    McCain); Dodson & Standing's ratio of gas in solution (Fig. 2.11) goes to 300,000
    ppm, beyond it. rodlift finds the solids with ``S = 100 (γw − 1)/(0.66 γw)``, which
    reaches 24 and 26 % at gravities of 1.1882 and 1.2071.
    """
    assert water._SOLIDS_VISCOSITY_CHART == 24.0
    assert water._SOLIDS_DENSITY_CHART == 26.0
    assert water._SAL_PPM[-1] == 300_000.0 > 1.0e4 * water._SOLIDS_DENSITY_CHART
    for solids, gravity in ((24.0, 1.18821), (26.0, 1.20715)):
        assert water._gravity_of(solids) == pytest.approx(gravity, abs=1e-5)
        assert float(water._salt_percent(water._gravity_of(solids))) == pytest.approx(solids)


def test_a_brine_beyond_the_charts_of_its_solids_is_reported() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        water.water_viscosity(350.0, 1.188)  # 23.98 % of solids
        water.salinity_ppm(np.array([1.0, 1.207]))  # 25.99 %
        water.water_gas_solubility(1e7, 350.0, 1.207)
    viscosity = (
        r"^the brine viscosity is extrapolated: water_sg = 1.19 has 24.2 % of dissolved "
        r"solids, beyond the 24 % \(water_sg 1.1882\) at which Frick's chart of its ratio "
        r"to that of pure water \(Brill & Beggs 1991, Fig. 2.33\) ends$"
    )
    with pytest.warns(CorrelationRangeWarning, match=viscosity) as record:
        water.water_viscosity(350.0, np.array([1.07, 1.19, 1.3]))
    assert [w.filename for w in record] == [__file__]
    solids = (
        r"^the dissolved solids found from water_sg are extrapolated: water_sg = 1.21 has "
        r"26.3 % of dissolved solids, beyond the 26 % \(water_sg 1.2071\) at which the "
        r"chart of brine density that gives them \(Brill & Beggs 1991, Fig. 2.19\) ends$"
    )
    with pytest.warns(CorrelationRangeWarning, match=solids):
        water.salinity_ppm(np.array([1.0, 1.21, 1.3]))
    with pytest.warns(CorrelationRangeWarning, match=solids):
        water.water_gas_solubility(1e7, 350.0, 1.21)


def test_a_fluid_reports_its_brine_once_when_it_is_created() -> None:
    """As it says that its gas is lighter than methane: here, and not at each evaluation."""
    kw: dict[str, Any] = {"api": 30.0, "gas_sg": 0.75, "gor": 90.0, "water_cut": 0.3}
    with pytest.warns(CorrelationRangeWarning) as record:
        heavy = BlackOil(water_sg=1.25, **kw)
    assert [str(w.message)[:24] for w in record] == [
        "the brine viscosity is e",
        "the dissolved solids fou",
    ]
    assert [w.filename for w in record] == [__file__] * 2
    with pytest.warns(CorrelationRangeWarning, match="brine viscosity") as record:
        BlackOil(water_sg=1.2, **kw)  # 25.3 %: beyond the viscosity chart only
    assert len(record) == 1
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        heavy.properties(1e7, 350.0)
        heavy.properties(np.array([1e7, 2e7]), np.array([350.0, 360.0]))
        BlackOil(water_sg=1.25, **{**kw, "water_cut": 0.0})  # no water, nothing to say


# A fluid that has something to say of its brine, of its gas, of its pour point (in °C) and
# of its PVT table, in that order.
TALKATIVE: dict[str, Any] = {
    "api": 30.0,
    "gas_sg": 0.5,
    "gor": 90.0,
    "water_cut": 0.5,
    "water_sg": 1.25,
    "pour_point": 20.0,
    "correlations": Correlations(dead_oil_viscosity="egbogah_ng_pour_point"),
    "pvt_table": PVTTable(pressure=(1e6, 10e6), rs=(10.0, 60.0), bo=(1.05, 1.2), bubble_point=10e6),
}


def _said(**kw: Any) -> tuple[list[str], InvalidInputError | None]:
    """What the constructor of a fluid reports, and the error that it raises."""
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        try:
            BlackOil(**kw)
        except InvalidInputError as error:
            return [str(w.message) for w in record], error
    return [str(w.message) for w in record], None


def test_a_fluid_that_is_created_reports_everything_in_order() -> None:
    said, error = _said(**TALKATIVE)
    assert error is None
    starts = (
        "the brine viscosity is extrapolated",
        "the dissolved solids found from water_sg are extrapolated",
        "the hydrocarbon part of the gas has a specific gravity of 0.5,",
        "pour_point = 20 K is outside",
        "the PVT table gives Rs = 60 ",
    )
    assert len(said) == len(starts)
    for message, start in zip(said, starts, strict=True):
        assert message.startswith(start)


PLAIN_METHOD: dict[str, Any] = {"correlations": Correlations()}  # takes no pour point


@pytest.mark.parametrize(
    ("changed", "refusal"),
    [
        ({"gor": -1.0}, "gor must be non-negative"),
        (PLAIN_METHOD, "pour_point is not used by"),
        ({"pour_point": None}, "the dead-oil viscosity method .* needs pour_point"),
        ({"pour_point": 0.0}, "pour_point must be"),
        ({"viscosity_reference": ((350.0, 0.01),)}, "viscosity_reference is not used by"),
        ({"viscosity_reference_kinematic": True}, "there is no viscosity_reference"),
        ({"y_co2": 0.4}, "alone weigh as much as the gas or more"),
        ({**PLAIN_METHOD, "water_cut": 0.0}, "pour_point is not used by"),
    ],
)
def test_a_fluid_that_is_refused_reports_nothing(changed: dict[str, Any], refusal: str) -> None:
    """It warned of the brine and of the gas, and then raised (#397)."""
    said, error = _said(**{**TALKATIVE, **changed})
    assert said == []
    assert re.search(refusal, str(error))


@settings(max_examples=300, deadline=None)
@given(
    changed=st.fixed_dictionaries(
        {},
        optional={
            "api": st.sampled_from([30.0, 0.0]),
            "gas_sg": st.sampled_from([0.5, 0.7, -1.0]),
            "gor": st.sampled_from([0.0, 60.0, 90.0, -1.0, math.inf]),
            "water_cut": st.sampled_from([0.0, 0.5, 1.0, 1.1, math.nan]),
            "water_sg": st.sampled_from([1.07, 1.19, 1.25, 0.9]),
            "y_co2": st.sampled_from([0.0, 0.1, 0.4, 1.0]),
            "pour_point": st.sampled_from([None, 20.0, 280.0, 0.0, math.nan]),
            "correlations": st.sampled_from(
                [
                    Correlations(),
                    Correlations(dead_oil_viscosity="astm_d341"),
                    Correlations(dead_oil_viscosity="singh"),
                ]
            ),
            "viscosity_reference": st.sampled_from(
                [None, ((320.0, 0.02),), ((320.0, 0.02), (350.0, 0.01)), ((320.0, -1.0),)]
            ),
            "viscosity_reference_kinematic": st.booleans(),
            "pvt_table": st.just(None),
        },
    )
)
def test_a_fluid_is_refused_or_reported_and_never_both(changed: dict[str, Any]) -> None:
    said, error = _said(**{**TALKATIVE, **changed})
    assert error is None or said == []


@settings(max_examples=100, deadline=None)
@given(
    water_sg=st.floats(1.0, 1.5),
    pressure=st.floats(2.0e5, 4.0e7),
    temperature=st.floats(280.0, 420.0),
)
def test_a_fluid_has_the_water_of_the_water_functions(
    water_sg: float, pressure: float, temperature: float
) -> None:
    """The fluid calls the kernels of the water functions, which say nothing of the solids.

    Its water viscosity and the gas in solution in its water are theirs to the last bit,
    on the path for one state beside the functions given numbers, and on the path on
    arrays beside the functions given arrays (NumPy's ``exp`` of an array may differ in
    the last bit from that of a number). Neither path reports the solids again.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        fluid = BlackOil(api=30.0, gas_sg=0.75, gor=50.0, water_cut=0.5, water_sg=water_sg)
        states = ((pressure, temperature), (np.array([pressure]), np.array([temperature])))
        expected = [
            (water.water_viscosity(t, water_sg), water.water_gas_solubility(p, t, water_sg))
            for p, t in states
        ]
    with warnings.catch_warnings(record=True) as said:
        warnings.simplefilter("always")
        found = [fluid.properties(p, t) for p, t in states]
    assert not [w for w in said if "dissolved solids" in str(w.message)]
    for props, (mu, rw) in zip(found, expected, strict=True):
        viscosity, solution, rs = (
            np.ravel(x)[0] for x in (props.water_viscosity, props.rw, props.rs)
        )
        assert viscosity == np.ravel(mu)[0]
        held = (1.0 - 0.5) * (50.0 - rs) / 0.5  # what the water can be given
        assert solution == min(np.ravel(rw)[0], held)


# --------------------------------------------------------------------------- #
# Dead-oil viscosity outside the temperatures of its correlation
# --------------------------------------------------------------------------- #
def test_beggs_robinson_reports_a_temperature_outside_its_data() -> None:
    """70 to 295 °F (Brill & Mukherjee 1999, p. 110); the two limits are inside.

    A 30 °API oil at 60 °F has 189 mPa·s by this correlation, nine times the 21 mPa·s
    of Beal's chart. Until #74 nothing was said.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        inside = oil.dead_oil_viscosity(u.degf_to_k(np.array([70.0, 100.0, 295.0])), 30.0)
    assert np.all(np.diff(inside) < 0.0)
    for outside in (69.9, 295.1, 60.0):
        with pytest.warns(CorrelationRangeWarning, match=r"outside 70 to 295 °F") as record:
            oil.dead_oil_viscosity(u.degf_to_k(outside), 30.0)
        assert [w.filename for w in record] == [__file__]
    with pytest.warns(CorrelationRangeWarning, match="Beggs-Robinson"):
        cold = float(oil.dead_oil_viscosity(u.T_STANDARD, 30.0))
    assert cold == pytest.approx(0.1886, abs=5e-5)
    beal = float(oil.dead_oil_viscosity(u.T_STANDARD, 30.0, method="beal"))
    assert cold / beal == pytest.approx(9.0, abs=0.05)
    with pytest.warns(CorrelationRangeWarning, match="thousands of Pa·s for a heavy oil at 10 °C"):
        heavy = float(oil.dead_oil_viscosity(283.15, 11.0))
    assert heavy > 5000.0


def test_fluid_reports_its_cold_dead_oil_at_the_line_of_the_caller() -> None:
    """The warning of the correlation, issued again where ``properties`` was called."""
    with pytest.warns(CorrelationRangeWarning, match=r"outside 70 to 295 °F") as record:
        GASSY.properties(5e6, 285.0)
    assert [w.filename for w in record] == [__file__]
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        GASSY.properties(5e6, 300.0)
        beal = BlackOil(
            api=30.0, gas_sg=0.75, gor=90.0, correlations=Correlations(dead_oil_viscosity="beal")
        )
        beal.properties(5e6, 285.0)  # another correlation: nothing to report


@pytest.mark.parametrize(
    ("method", "name", "highest"),
    [
        ("beggs_robinson", "Beggs-Robinson", 0.5),
        ("egbogah_ng", "Egbogah-Ng", 1e-3),
        ("glaso", "Glasø", 0.0),
    ],
)
def test_viscosity_correlations_in_fahrenheit_have_no_value_from_zero_down(
    method: oil.DeadOilViscosityMethod, name: str, highest: float
) -> None:
    """A power or a logarithm of the temperature in °F: nothing at 0 °F and below.

    Until #74 they gave NaN or infinity there, with a warning of NumPy's.
    """
    for fahrenheit in (-40.0, 0.0, highest):
        kelvin = float(u.degf_to_k(fahrenheit))
        with pytest.raises(CorrelationDomainError, match=f"{name} dead-oil viscosity has no"):
            oil.dead_oil_viscosity(kelvin, 30.0, method=method)
    # In an array the error names the highest of the temperatures without a value.
    t = np.array([330.0, 210.0, float(u.degf_to_k(-10.0))])
    with pytest.raises(CorrelationDomainError, match=r"no finite value at 249\.82 K"):
        oil.dead_oil_viscosity(t, 30.0, method=method)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        just_above = float(oil.dead_oil_viscosity(float(u.degf_to_k(5.0)), 30.0, method=method))
        missing = oil.dead_oil_viscosity(np.array([math.nan, 330.0]), 30.0, method=method)
    assert math.isfinite(just_above)
    assert np.isnan(missing).tolist() == [True, False]


def test_fluid_has_no_properties_where_its_dead_oil_has_no_viscosity() -> None:
    """−23 °C with the default correlation: an error, not NaN in one of the properties."""
    with pytest.raises(CorrelationDomainError, match="Beggs-Robinson dead-oil viscosity"):
        GASSY.properties(np.array([5e6, 5e6]), np.array([330.0, 250.0]))


# --------------------------------------------------------------------------- #
# Gas-oil surface tension at high pressure
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("api", [10.0, 20.0, 33.0, 45.0, 60.0])
def test_gas_oil_surface_tension_is_not_taken_below_one_millinewton_per_metre(api: float) -> None:
    """Baker and Swerdloff's chart ends at 2,800 psia with 12 % of the dead-oil value.

    Continued along its last segment, as Brill & Beggs (1991) allow (p. 2-65), it meets
    1 mN/m near 3,400 psia, and the tension stays there. Until #74 it went on to 2 % of
    the dead-oil value: 0.58 mN/m for the oil of 33 °API at 180 °F.
    """
    t = float(u.degf_to_k(180.0))
    psia = np.array([1000.0, 2800.0, 3300.0, 3350.0, 3500.0, 5000.0, 9500.0])
    sigma = 1e3 * np.asarray(liquid.gas_oil_surface_tension(u.psi_to_pa(psia), t, api))
    # The first point of the chart, at 0 psia, is no pressure for the public function.
    dead = 1e3 * float(liquid._gas_oil_surface_tension(0.0, t, api))
    assert sigma[0] == pytest.approx(0.48 * dead, rel=1e-12)
    assert sigma[1] == pytest.approx(0.12 * dead, rel=1e-12)
    # The last segment of the chart: 8 % less for each 600 psi.
    assert sigma[2] == pytest.approx(dead * (12.0 - 8.0 * 500.0 / 600.0) / 100.0, rel=1e-12)
    assert np.all(np.diff(sigma) <= 0.0)
    assert sigma[3] > 1.0
    np.testing.assert_array_equal(sigma[4:], 1.0)


def test_surface_tension_of_the_example_of_the_monograph() -> None:
    """Brill & Mukherjee (1999), Example B.1: 33 °API oil at 1,700 psia and 180 °F.

    The example reads 29 dyn/cm for the dead oil and 29 % of it from the two charts:
    8.41 dyn/cm. The charts as rodlift holds them give 29.0 and 30.6 %, a straight line
    between the chart's values at 1,400 and 2,200 psia. The limit at high pressure is
    far from here.
    """
    t = float(u.degf_to_k(180.0))
    sigma = 1e3 * float(liquid.gas_oil_surface_tension(u.psi_to_pa(1700.0), t, 33.0))
    dead = 37.5 - 0.2571 * 33.0  # at 100 °F and above, dyn/cm
    percent = 37.0 + (20.0 - 37.0) * 300.0 / 800.0
    assert dead == pytest.approx(29.0, abs=0.05)
    assert sigma == pytest.approx(dead * percent / 100.0, rel=1e-12)
    assert sigma == pytest.approx(8.41, rel=0.06)


def test_liquid_surface_tension_follows_the_limit_of_the_oil() -> None:
    """The volume-weighted tension of oil and water above 3,500 psia."""
    t = float(u.degf_to_k(180.0))
    p = u.psi_to_pa(np.array([4000.0, 9000.0]))
    oil_water = np.asarray(liquid.liquid_surface_tension(p, t, 33.0, 0.5))
    water_gas = np.asarray(liquid.gas_water_surface_tension(p, t))
    np.testing.assert_allclose(oil_water, 0.5 * 1e-3 + 0.5 * water_gas, rtol=1e-12)
