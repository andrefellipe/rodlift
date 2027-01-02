"""A laboratory table at another temperature than its own (:class:`rodlift.pvt.PVTTable`).

A table is the oil at the temperature of its sample. At another one the correlations of the
fluid say how the oil differs from the table (issue #532). That rule is compared here with
oils that were measured at several temperatures, and held by what it has to be: the table at
its own temperature, and the correlations themselves where the table was made from them.

References
----------
Motahhari, H. (2013). Development of Viscosity Model for Petroleum Industry Applications.
    PhD thesis, University of Calgary (the oils, p. 60; Tables E.4 and E.6, pp. 304 and 305).
Sage, B.H. (1931). The Determination of the Solubility of Natural Gases in Crude Oils.
    Master's thesis, California Institute of Technology (Figs. 10 and 11).
"""

from __future__ import annotations

import warnings
from dataclasses import replace
from typing import get_args

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rodlift import units as u
from rodlift.exceptions import CorrelationDomainError, CorrelationRangeWarning, UnitsWarning
from rodlift.pvt import BlackOil, Correlations, PVTTable, Separator, oil
from rodlift.pvt.oil import OilCompressibilityMethod, OilFVFMethod, SolutionGORMethod

ATMOSPHERE = u.P_STANDARD
GAS_IN_SOLUTION: tuple[SolutionGORMethod, ...] = get_args(SolutionGORMethod)
VOLUME: tuple[OilFVFMethod, ...] = get_args(OilFVFMethod)
COMPRESSION: tuple[OilCompressibilityMethod, ...] = get_args(OilCompressibilityMethod)
FIELDS = tuple(BlackOil(api=30.0, gas_sg=0.7, gor=10.0).properties(1e6, 300.0).to_dict())


def celsius(temperature: float) -> float:
    return temperature + 273.15


def psig(gauge: np.ndarray) -> np.ndarray:
    return np.asarray(u.psi_to_pa(gauge)) + ATMOSPHERE


def table_of(fluid: BlackOil, pressure: np.ndarray, temperature: float) -> BlackOil:
    """The same fluid with a table of its own Rs and Bo, as measured at one temperature."""
    p = np.sort(pressure)
    props = fluid.properties(p, temperature)
    table = PVTTable(
        pressure=tuple(p.tolist()),
        rs=tuple(props.rs.tolist()),
        bo=tuple(props.bo.tolist()),
        bubble_point=float(fluid.bubble_point(temperature)),
        temperature=temperature,
    )
    return replace(fluid, pvt_table=table)


def without_temperature(fluid: BlackOil) -> BlackOil:
    assert fluid.pvt_table is not None
    return replace(fluid, pvt_table=replace(fluid.pvt_table, temperature=None))


# --------------------------------------------------------------------------- #
# Measured: the gas that one oil holds at two temperatures
# --------------------------------------------------------------------------- #
# Sage (1931): the gas of a well dissolved in its oil, in cu ft/bbl, by the gauge pressure in
# psi. Fig. 10 prints the numbers at 140 °F. Those at 200 °F are read from the circles of
# Fig. 11, where the circles at 140 °F read within 10 psi and 6 cu ft/bbl of the numbers
# printed. The author calls the figure an illustration of what the apparatus does.
AT_140F = (
    (163.0, 49.7), (394.0, 124.7), (555.0, 175.4), (767.0, 250.8), (979.0, 325.0),
    (1313.0, 452.8), (1637.0, 573.1), (1953.0, 691.2),
)  # fmt: skip
AT_200F = (
    (454.0, 119.0), (659.0, 182.0), (847.0, 244.0), (1033.0, 303.0), (1236.0, 366.0),
    (1424.0, 427.0), (1600.0, 483.0), (1772.0, 529.0), (1928.0, 588.0),
)  # fmt: skip
# The gravity of the gas is that of its analysis: methane 80.13 %, ethane 6.91, propane 5.43,
# butanes 4.04, isopentane 0.39 and 3.10 of heavier gases, taken as hexane.
SAGE_OIL, SAGE_GAS = 60.8, 0.781


def sage(method: SolutionGORMethod, *, temperature: float | None) -> np.ndarray:
    """Rs of the table of 140 °F over the one measured at 200 °F, less 1, at each pressure."""
    gauge, scf = np.array(AT_140F).T
    pressure = psig(gauge)
    fluid = BlackOil(
        api=SAGE_OIL,
        gas_sg=SAGE_GAS,
        gor=float(u.scf_per_stb_to_m3_per_m3(scf[-1])),
        correlations=Correlations(solution_gor=method),
        pvt_table=PVTTable(
            pressure=tuple(pressure.tolist()),
            rs=tuple(np.asarray(u.scf_per_stb_to_m3_per_m3(scf)).tolist()),
            bo=tuple(np.linspace(1.05, 1.35, len(scf)).tolist()),
            bubble_point=float(pressure[-1]),
            temperature=temperature,
        ),
    )
    gauge, measured = np.array(AT_200F).T
    rs = fluid.properties(psig(gauge), float(u.degf_to_k(200.0))).rs
    return np.array(u.m3_per_m3_to_scf_per_stb(rs) / measured - 1.0)


@pytest.mark.parametrize("method", GAS_IN_SOLUTION)
def test_gas_in_solution_follows_the_temperature_as_measured(method: SolutionGORMethod) -> None:
    """At each pressure the table is nearer to the gas measured than it is as it is."""
    as_it_is = sage(method, temperature=None)
    moved = sage(method, temperature=float(u.degf_to_k(140.0)))
    assert np.all(as_it_is > 0.0)  # a warmer oil holds less gas
    assert np.all(np.abs(moved) < as_it_is)


# --------------------------------------------------------------------------- #
# Measured: the volume of two oils without gas, from 25 to 175 °C
# --------------------------------------------------------------------------- #
# Motahhari (2013): the density, kg/m³, by the temperature in °C, at the pressures in MPa.
DENSITIES: dict[str, tuple[float, tuple[float, ...], dict[float, tuple[float, ...]]]] = {
    "WC-HO-S1, a heavy oil": (
        10.4,
        (0.1, 2.5, 5.0, 7.5, 10.0),
        {
            25.0: (990.3, 991.5, 992.8, 994.3, 995.9),
            50.0: (973.5, 974.6, 976.2, 977.9, 979.3),
            75.0: (957.0, 958.6, 960.1, 961.8, 963.3),
            100.0: (940.7, 942.6, 944.4, 946.0, 947.9),
            125.0: (923.9, 926.1, 928.2, 930.2, 932.4),
            150.0: (907.4, 910.0, 912.3, 914.4, 916.5),
            175.0: (891.2, 894.1, 896.6, 899.1, 901.4),
        },
    ),
    "a condensate": (
        69.8,
        (2.5, 5.0, 7.5, 10.0),
        {
            25.0: (696.1, 698.3, 700.2, 704.2),
            50.0: (673.0, 676.1, 678.9, 682.1),
            75.0: (649.3, 653.3, 656.6, 660.3),
            100.0: (627.8, 632.1, 636.3, 640.9),
            125.0: (601.5, 607.2, 612.7, 617.8),
            150.0: (572.2, 580.4, 587.5, 593.8),
            175.0: (539.7, 551.1, 560.4, 568.6),
        },
    ),
}


def volumes(name: str, method: OilFVFMethod, *, temperature: float | None) -> np.ndarray:
    """Bo of the table of 100 °C over the one measured, less 1: a row for each temperature."""
    api, pressures, densities = DENSITIES[name]
    stock_tank = 1000.0 * float(u.api_to_sg(api))
    p = np.array(pressures) * 1e6
    fluid = BlackOil(
        api=api,
        gas_sg=0.7,
        gor=0.0,
        correlations=Correlations(oil_fvf=method),
        pvt_table=PVTTable(
            pressure=tuple(p.tolist()),
            rs=(0.0,) * len(p),
            bo=tuple(stock_tank / rho for rho in densities[100.0]),
            bubble_point=float(p[0]),
            temperature=temperature,
        ),
    )
    with warnings.catch_warnings():  # of the viscosity, and of a compression beyond the rows
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        bo = np.array([fluid.properties(p, celsius(t)).bo for t in densities])
    return np.array(bo * np.array(list(densities.values())) / stock_tank - 1.0)


def compressed(name: str, *, temperature: float | None) -> np.ndarray:
    """The error, from the first pressure to 10 MPa, in the ratio of the volumes."""
    v = 1.0 + volumes(name, "standing", temperature=temperature)
    return np.asarray(np.abs(v[:, -1] / v[:, 0] - 1.0))


@pytest.mark.parametrize("method", VOLUME)
@pytest.mark.parametrize("name", DENSITIES)
def test_volume_follows_the_temperature_as_measured(name: str, method: OilFVFMethod) -> None:
    """At each temperature but its own, and at each pressure, the table is nearer to the volume
    measured than it is as it is, and so is its compression."""
    others = np.array(list(DENSITIES[name][2])) != 100.0
    table = np.abs(volumes(name, method, temperature=None))
    moved = np.abs(volumes(name, method, temperature=celsius(100.0)))
    assert np.all(moved[others] < table[others])
    assert np.all(moved[~others] < 1e-15)
    table, moved = (compressed(name, temperature=t) for t in (None, celsius(100.0)))
    assert np.all(moved[others] < table[others])


@pytest.mark.stored_output
def test_numbers_of_the_verification_page() -> None:
    """docs/verification.md, *A laboratory table away from its temperature*, in %."""
    own = float(u.degf_to_k(140.0))
    assert np.mean(sage("standing", temperature=None)) * 100 == pytest.approx(16.3, abs=0.06)
    mean = {m: float(np.mean(sage(m, temperature=own))) * 100 for m in GAS_IN_SOLUTION}
    assert mean == pytest.approx(
        {
            "standing": 1.0,
            "lasater": 4.8,
            "vazquez_beggs": -5.1,
            "glaso": 7.1,
            "kartoatmodjo_schmidt": -8.5,
        },
        abs=0.06,
    )
    # The correlations themselves have far more gas in this oil than it held at 140 °F.
    gauge, scf = np.array(AT_140F).T
    held = np.asarray(u.scf_per_stb_to_m3_per_m3(scf))
    excess = []
    for method in GAS_IN_SOLUTION:
        rs = oil.solution_gor(psig(gauge), own, SAGE_OIL, SAGE_GAS, method=method)
        excess.append(float(np.mean(rs / held - 1.0)) * 100)
    assert (min(excess), max(excess)) == pytest.approx((35.1, 111.4), abs=0.06)
    for name, as_it_is, followed in (
        ("WC-HO-S1, a heavy oil", 5.1, (1.9, 2.0, 1.3, 3.8)),
        ("a condensate", 12.8, (6.8, 3.2, 8.8, 5.2)),
    ):
        column = DENSITIES[name][1].index(5.0)
        table = np.abs(volumes(name, "standing", temperature=None)[:, column])
        assert np.max(table) * 100 == pytest.approx(as_it_is, abs=0.06)
        for method, largest in zip(VOLUME, followed, strict=True):
            moved = np.abs(volumes(name, method, temperature=celsius(100.0))[:, column])
            assert np.max(moved) * 100 == pytest.approx(largest, abs=0.06)
    for name, as_it_is, largest in (
        ("WC-HO-S1, a heavy oil", 0.38, 0.07),
        ("a condensate", 3.20, 1.25),
    ):
        assert np.max(compressed(name, temperature=None)) * 100 == pytest.approx(as_it_is, abs=6e-3)
        moved = compressed(name, temperature=celsius(100.0))
        assert np.max(moved) * 100 == pytest.approx(largest, abs=6e-3)


# --------------------------------------------------------------------------- #
# A table that was made from the correlations gives the correlations
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("volume", VOLUME)
@pytest.mark.parametrize("gas", GAS_IN_SOLUTION)
def test_a_table_of_the_correlations_is_the_correlations_at_every_temperature(
    gas: SolutionGORMethod, volume: OilFVFMethod
) -> None:
    """Made at 370 K. The states are those that fall on its rows, which need no interpolation."""
    separator = Separator(pressure=2.0e6, temperature=310.0)
    correlated = BlackOil(
        api=32.0,
        gas_sg=0.75,
        gor=100.0,
        separator=separator,
        correlations=Correlations(solution_gor=gas, oil_fvf=volume),
    )
    made_at = 370.0
    rows = np.linspace(0.05, 1.0, 20) * float(correlated.bubble_point(made_at))
    fluid = table_of(correlated, rows, made_at)
    assert fluid.pvt_table is not None
    for temperature in (300.0, 330.0, 369.0, 371.0, 410.0):
        pb = fluid.bubble_point(temperature)
        assert pb == pytest.approx(correlated.bubble_point(temperature), rel=1e-12)
        p = np.array(
            [
                oil.bubble_point_pressure(
                    rs, temperature, 32.0, 0.75, method=gas, separator=separator
                )
                for rs in fluid.pvt_table.rs[:-1]
            ]
        )
        moved, expected = (f.properties(p, temperature) for f in (fluid, correlated))
        for name in FIELDS:
            np.testing.assert_allclose(
                getattr(moved, name), getattr(expected, name), rtol=1e-11, err_msg=name
            )
        np.testing.assert_allclose(moved.rs, fluid.pvt_table.rs[:-1], rtol=1e-11)


@pytest.mark.parametrize("method", COMPRESSION)
def test_compression_of_a_table_of_the_correlations(method: OilCompressibilityMethod) -> None:
    """Above the bubble point a table is not the correlation: its rows are compressed as much
    more or less as the gas-free oil is, and the correlations of an oil with gas depend on the
    temperature in ways of their own. Bo is within 1 % of theirs up to 10 MPa above it, and
    nearer than with the compression of the table."""
    correlated = BlackOil(
        api=32.0, gas_sg=0.75, gor=40.0, correlations=Correlations(oil_compressibility=method)
    )
    made_at = 370.0
    pb = float(correlated.bubble_point(made_at))
    above = np.arange(0.0, 12.5e6, 1e6)
    fluid = table_of(correlated, np.concatenate([[0.2 * pb, 0.6 * pb], pb + above]), made_at)
    rows = np.asarray(fluid.properties(pb + above, made_at).bo)
    for temperature in (300.0, 330.0, 400.0):
        p = float(fluid.bubble_point(temperature)) + above
        expected = np.asarray(correlated.properties(p, temperature).bo)
        errors = np.abs(fluid.properties(p, temperature).bo / expected - 1.0)[:11]
        unchanged = np.abs(rows / rows[0] * expected[0] / expected - 1.0)[:11]
        assert np.max(errors) < 0.01
        assert np.max(errors) < np.max(unchanged)


@pytest.mark.stored_output
def test_numbers_of_the_issue() -> None:
    """The oil of #532: a table made from the correlations at 370 K, at two other states."""
    correlated = BlackOil(api=32.0, gas_sg=0.75, gor=100.0)
    rows = np.linspace(0.2e6, float(correlated.bubble_point(370.0)), 40)
    fluid = table_of(correlated, rows, 370.0)
    for p, t, rs, without in ((4e6, 310.0, 21.57, 16.42), (1e6, 295.0, 5.01, 3.58)):
        expected = float(correlated.properties(p, t).rs)
        assert expected == pytest.approx(rs, abs=5e-3)
        assert fluid.properties(p, t).rs == pytest.approx(expected, rel=3e-3)
        assert without_temperature(fluid).properties(p, t).rs == pytest.approx(without, abs=5e-3)


# --------------------------------------------------------------------------- #
# At its own temperature, and without one, the oil is the table
# --------------------------------------------------------------------------- #
@st.composite
def measured_oils(draw: st.DrawFn) -> BlackOil:
    """An oil with a table: rows that rise from 0.1 MPa, where it holds no gas, to the bubble
    point, and some above it that fall."""
    below, above = draw(st.integers(2, 6)), draw(st.integers(0, 3))
    rows = below - 1 + above
    steps = draw(st.lists(st.floats(0.3e6, 4e6), min_size=rows, max_size=rows))
    pressure = 0.1e6 + np.append(0.0, np.cumsum(steps))
    gor = draw(st.floats(1.0, 250.0))
    shares = np.cumsum(draw(st.lists(st.floats(0.2, 1.0), min_size=below - 1, max_size=below - 1)))
    rs = gor * np.concatenate([[0.0], shares / shares[-1], np.ones(above)])
    bo = draw(st.floats(1.02, 1.12)) + draw(st.floats(1e-3, 4e-3)) * rs
    compressibility = draw(st.floats(4e-10, 4e-9))
    bo[below:] *= np.exp(-compressibility * (pressure[below:] - pressure[below - 1]))
    return BlackOil(
        api=draw(st.floats(12.0, 50.0)),
        gas_sg=draw(st.floats(0.6, 1.1)),
        gor=gor,
        correlations=Correlations(
            solution_gor=draw(st.sampled_from(GAS_IN_SOLUTION)),
            oil_fvf=draw(st.sampled_from(VOLUME)),
            oil_compressibility=draw(st.sampled_from(COMPRESSION)),
        ),
        pvt_table=PVTTable(
            pressure=tuple(pressure.tolist()),
            rs=tuple(rs.tolist()),
            bo=tuple(bo.tolist()),
            bubble_point=float(pressure[below - 1]),
            temperature=draw(st.floats(300.0, 415.0)),
        ),
    )


TEMPERATURES = st.floats(296.0, 419.0)
"""Within the data of the default correlation of the dead-oil viscosity."""


def parts(fluid: BlackOil) -> tuple[PVTTable, float]:
    """The table of a fluid and its temperature."""
    assert fluid.pvt_table is not None
    assert fluid.pvt_table.temperature is not None
    return fluid.pvt_table, fluid.pvt_table.temperature


@pytest.mark.filterwarnings("ignore::rodlift.exceptions.CorrelationRangeWarning")
@settings(max_examples=60, deadline=None)
@given(fluid=measured_oils(), other=TEMPERATURES)
def test_at_its_own_temperature_the_oil_is_the_table_to_the_last_bit(
    fluid: BlackOil, other: float
) -> None:
    table, own = parts(fluid)
    p = np.append(np.linspace(0.02, 1.4, 24) * max(table.pressure), table.bubble_point)
    as_it_is = without_temperature(fluid)
    expected = as_it_is.properties(p, own)
    alone = fluid.properties(p, own)
    # Also for states among others at another temperature, where the table is moved.
    both = fluid.properties(np.stack([p, p]), np.array([[own], [other]]))
    for name in FIELDS:
        np.testing.assert_array_equal(getattr(alone, name), getattr(expected, name), name)
        np.testing.assert_array_equal(getattr(both, name)[0], getattr(expected, name), name)
        np.testing.assert_array_equal(
            getattr(both, name)[1], getattr(fluid.properties(p, other), name), name
        )
    assert fluid.bubble_point(own) == table.bubble_point
    # Without a temperature the table is used as it is at every one.
    assert as_it_is.bubble_point(other) == table.bubble_point
    at_other = as_it_is.properties(p, other)
    np.testing.assert_array_equal(at_other.rs, expected.rs)
    below = p < max(table.pressure)
    np.testing.assert_array_equal(at_other.bo[below], np.asarray(expected.bo)[below])


@pytest.mark.filterwarnings("ignore::rodlift.exceptions.CorrelationRangeWarning")
@settings(max_examples=60, deadline=None)
@given(fluid=measured_oils(), temperature=TEMPERATURES)
def test_an_oil_moved_to_a_temperature_is_an_oil(fluid: BlackOil, temperature: float) -> None:
    """Rs rises to the GOR and stays, Bo has no step, and its slope is the compressibility."""
    table, own = parts(fluid)
    pb = float(fluid.bubble_point(temperature))
    last = fluid._last_row(table, pb)
    assert last - pb == pytest.approx(max(table.pressure) - table.bubble_point, abs=1e-6)
    saturated = np.append(np.geomspace(1e4, pb, 40)[:-1], pb)
    below = fluid.properties(saturated, temperature)
    rs = np.asarray(below.rs)
    assert np.all(rs >= 0.0)
    assert np.all(np.diff(rs) >= 0.0)
    assert rs[-1] == pytest.approx(fluid.gor, rel=1e-12)
    assert np.all(np.asarray(below.bo) > 0.0)
    above = fluid.properties(np.linspace(pb, last + 5e6, 40), temperature)
    np.testing.assert_allclose(above.rs, fluid.gor, rtol=1e-12)
    assert np.all(np.diff(above.bo) < 0.0)
    for p in (pb, last):
        before, at, after = np.asarray(
            fluid.properties(np.array([p - 0.01, p, p + 0.01]), temperature).bo
        )
        assert before == pytest.approx(at, rel=1e-7)
        assert after == pytest.approx(at, rel=1e-7)
    # Between two rows above the bubble point, and beyond the last one.
    moved = np.array([x - table.bubble_point + pb for x in table.pressure])
    moved = np.append(moved[moved >= pb], last + 2e6)
    middle = 0.5 * (moved[1:] + moved[:-1])
    props = fluid.properties(np.stack([middle - 50.0, middle, middle + 50.0]), temperature)
    slope = (props.bo[2] - props.bo[0]) / 100.0
    np.testing.assert_allclose(props.oil_compressibility[1], -slope / props.bo[1], rtol=1e-4)
    # A colder oil holds more gas at a pressure, and all of it at a lower one.
    warmer = temperature + 5.0
    assert fluid.bubble_point(warmer) >= pb
    assert np.all(fluid.properties(saturated, warmer).rs <= rs + 1e-9)
    assert (pb > table.bubble_point) == (temperature > own) or pb == table.bubble_point


def test_oil_without_gas_has_its_bubble_point_at_every_temperature() -> None:
    """There is no gas whose Rs could be the same at two pressures: only the volume moves."""
    table = PVTTable(
        pressure=(1e6, 6e6, 12e6), rs=(0.0,) * 3, bo=(1.08, 1.074, 1.068), bubble_point=1e6,
        temperature=370.0,
    )  # fmt: skip
    fluid = BlackOil(api=32.0, gas_sg=0.75, gor=0.0, pvt_table=table)
    np.testing.assert_array_equal(fluid.bubble_point(np.array([300.0, 370.0, 410.0])), 1e6)
    p = np.array([0.5e6, 1e6, 6e6, 9e6])
    bo, rs = (getattr(fluid.properties(p, 310.0), name) for name in ("bo", "rs"))
    np.testing.assert_array_equal(rs, 0.0)
    thermal = oil.saturated_oil_fvf(0.0, 310.0, 32.0, 0.75) / (
        oil.saturated_oil_fvf(0.0, 370.0, 32.0, 0.75)
    )
    assert bo[1] == pytest.approx(1.08 * thermal, rel=1e-14)
    ratio = oil.dead_oil_compressibility(310.0, 32.0) / oil.dead_oil_compressibility(370.0, 32.0)
    assert ratio == pytest.approx(0.704, abs=5e-4)
    np.testing.assert_allclose(
        bo[2:] / bo[1], (np.array([1.074, 1.071]) / 1.08) ** ratio, rtol=1e-14
    )


@pytest.mark.parametrize("gor", [60.0, 1.0, 0.0])
def test_oil_that_lost_gas_is_moved_as_its_table(gor: float) -> None:
    """A pump takes in less gas than the sample has where some is separated: the rows and the
    bubble point are those of the table, whatever the GOR is, and Rs ends at it."""
    table = PVTTable(
        pressure=(1e6, 5e6, 10e6, 15e6), rs=(8.0, 40.0, 80.0, 80.0), bo=(1.08, 1.16, 1.27, 1.262),
        bubble_point=10e6, temperature=370.0,
    )  # fmt: skip
    sample = BlackOil(api=32.0, gas_sg=0.75, gor=80.0, pvt_table=table)
    with warnings.catch_warnings():  # the GOR is not that of the table
        warnings.simplefilter("ignore")
        pumped = replace(sample, gor=gor)
    assert pumped.bubble_point(320.0) == sample.bubble_point(320.0) < 9e6
    p = np.array([0.5e6, 2e6, 6e6, 8e6, 12e6])
    full, less = (fluid.properties(p, 320.0) for fluid in (sample, pumped))
    np.testing.assert_array_equal(less.rs, np.minimum(full.rs, gor))
    volume = oil.saturated_oil_fvf
    expected = (
        np.asarray(full.bo)
        * (volume(less.rs, 320.0, 32.0, 0.75) / volume(less.rs, 370.0, 32.0, 0.75))
        / (volume(full.rs, 320.0, 32.0, 0.75) / volume(full.rs, 370.0, 32.0, 0.75))
    )
    np.testing.assert_allclose(less.bo, expected, rtol=1e-13)


def test_bubble_point_stays_at_the_atmosphere() -> None:
    """An oil that would have to be below it to lose its gas is saturated at the atmosphere,
    as by the correlation, and a table of a sample below it is not raised to it."""
    table = PVTTable(
        pressure=(0.1e6, 0.12e6, 5e6), rs=(1.5, 2.0, 2.0), bo=(1.08, 1.081, 1.076),
        bubble_point=0.12e6, temperature=370.0,
    )  # fmt: skip
    fluid = BlackOil(api=32.0, gas_sg=0.75, gor=2.0, pvt_table=table)
    assert fluid.bubble_point(300.0) == ATMOSPHERE
    assert fluid.bubble_point(390.0) > 0.12e6
    below_it = replace(table, pressure=(0.05e6, 0.08e6, 5e6), bubble_point=0.08e6)
    assert replace(fluid, pvt_table=below_it).bubble_point(300.0) == 0.08e6
    assert replace(fluid, pvt_table=below_it).bubble_point(410.0) > ATMOSPHERE


def test_a_table_is_read_between_zero_pressure_and_its_bubble_point() -> None:
    """Standing's correlation has gas in solution at zero pressure, so that the pressure of the
    same Rs can be less than that in a colder table; and where the bubble point is held at the
    atmosphere it can be more than the bubble point of the table."""
    table = PVTTable(
        pressure=(0.1e6, 5e6), rs=(1.0, 40.0), bo=(1.05, 1.15), bubble_point=5e6, temperature=300.0
    )
    fluid = BlackOil(api=32.0, gas_sg=0.75, gor=40.0, pvt_table=table)
    hot = fluid.properties(6e3, 400.0)
    assert hot.rs == pytest.approx(1.0 - 39.0 / 49.0, rel=1e-12)
    thermal = oil.saturated_oil_fvf(hot.rs, 400.0, 32.0, 0.75) / (
        oil.saturated_oil_fvf(hot.rs, 300.0, 32.0, 0.75)
    )
    assert hot.bo == pytest.approx((1.05 - 0.1 / 49.0) * thermal, rel=1e-12)
    table = PVTTable(
        pressure=(0.1e6, 0.12e6, 0.3e6), rs=(1.5, 2.0, 2.0), bo=(1.08, 1.1, 1.09),
        bubble_point=0.12e6, temperature=370.0,
    )  # fmt: skip
    fluid = BlackOil(api=32.0, gas_sg=0.75, gor=2.0, pvt_table=table)
    cold = fluid.properties(np.array([1.0e5, ATMOSPHERE]), 300.0)
    np.testing.assert_allclose(cold.bo[0], cold.bo[1], rtol=1e-12)
    np.testing.assert_array_equal(cold.rs, 2.0)


def test_a_volume_that_the_rows_do_not_have_is_refused() -> None:
    """At the state, as at the temperature of the table, and at the bubble point, over whose
    volume the compression of the rows is counted."""
    rows = PVTTable(
        pressure=(5e6, 6e6, 7e6), rs=(50.0, 60.0, 60.0), bo=(1.1, 1.3, 1.2), bubble_point=6e6,
        temperature=370.0,
    )  # fmt: skip
    fluid = BlackOil(api=32.0, gas_sg=0.75, gor=60.0, pvt_table=rows)
    assert fluid.properties(5.5e6, 350.0).bo > 1.0
    steep = replace(rows, pressure=(5.9e6, 6e6, 7e6), bo=(0.9, 1.3, 1.2))
    with pytest.raises(CorrelationDomainError, match="extrapolated beyond its rows"):
        replace(fluid, pvt_table=steep).properties(1e6, 350.0)
    with warnings.catch_warnings():  # Bo rises above this bubble point, and the GOR is less
        warnings.simplefilter("ignore")
        fluid = replace(fluid, pvt_table=replace(steep, bubble_point=1e6))
        as_it_is = without_temperature(fluid)
    assert as_it_is.properties(6.5e6, 350.0).bo == pytest.approx(1.25)
    with pytest.raises(CorrelationDomainError, match="extrapolated beyond its rows"):
        fluid.properties(6.5e6, 350.0)


def test_a_temperature_in_other_units_is_reported() -> None:
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        PVTTable(
            pressure=(1e6, 5e6), rs=(8.0, 40.0), bo=(1.05, 1.15), bubble_point=5e6, temperature=97.0
        )
    assert [w.category for w in record] == [UnitsWarning]
    assert str(record[0].message).startswith("PVTTable.temperature = 97 K is outside 200-700 K")
    assert record[0].filename == __file__
