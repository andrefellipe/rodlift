"""Oil above its bubble point: the volume factor falls at the reported compressibility.

The correlations give the isothermal compressibility ``co = −(1/Bo) dBo/dp`` at a pressure
(Trube 1957, Eq. 1), so above the bubble point ``Bo = Bob exp(−∫ co dp)``, integrated from
the bubble point, or from the last row of a PVT table. With Vazquez-Beggs' ``co = A/p``
that is ``Bob (pb/p)^A``; Trube's chart is integrated exactly, cell by cell. Up to the last
row of a table Bo is the table's, and the compressibility its slope.
"""

from __future__ import annotations

import dataclasses
import math
import re
import warnings
from collections.abc import Callable
from typing import Any, get_args

import numpy as np
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from rodlift import units as u
from rodlift._interp import interp2, loglog_integral
from rodlift._typing import FloatArray
from rodlift.exceptions import CorrelationRangeWarning, InvalidInputError, RodliftWarning
from rodlift.pvt import BlackOil, Correlations, PVTTable, Separator, oil
from rodlift.pvt.black_oil import WATER_DENSITY_STANDARD
from rodlift.pvt.oil import OilCompressibilityMethod, OilFVFMethod, SolutionGORMethod

METHODS: tuple[OilCompressibilityMethod, ...] = ("vazquez_beggs", "trube")
CHART = (oil._TRUBE_TR, oil._TRUBE_LOGPR, oil._TRUBE_LOGCR)


def fluid(method: OilCompressibilityMethod = "vazquez_beggs", **kw: Any) -> BlackOil:
    """The oil of the issue (gas gravity 0.75, which the issue leaves out), unless told.

    Its dead-oil viscosity is Beal's: these tests go below 70 °F and above 295 °F, where
    Beggs and Robinson's reports that it is outside its data, and they count warnings.
    """
    args: dict[str, Any] = {"api": 32.0, "gas_sg": 0.75, "gor": 80.0, **kw}
    choice = Correlations(oil_compressibility=method, dead_oil_viscosity="beal")
    return BlackOil(correlations=choice, **args)


def with_own_table(oil_: BlackOil, rows: FloatArray, temperature: float) -> BlackOil:
    """The same oil, with a PVT table of its own Rs and Bo at the pressures ``rows``."""
    props = oil_.properties(rows, temperature)
    table = PVTTable(
        pressure=tuple(rows.tolist()),
        rs=tuple(np.asarray(props.rs).tolist()),
        bo=tuple(np.asarray(props.bo).tolist()),
        bubble_point=float(oil_.bubble_point(temperature)),
    )
    return dataclasses.replace(oil_, pvt_table=table)


def simpson_in_log(f: Callable[[FloatArray], Any], lo: float, hi: float) -> float:
    """∫ f dx from ``lo`` to ``hi`` by Simpson's rule in ln x, 200,000 cells.

    The step comes from ``ln(hi/lo)``: the difference of two grid values of ln x, near
    15 for pressures in pascals, loses some 1e-9 of a short interval's step.
    """
    cells = 200_000
    step = math.log(hi / lo) / cells
    x = lo * np.exp(step * np.arange(cells + 1))
    weights = np.ones(cells + 1)
    weights[1:-1:2], weights[2:-1:2] = 4.0, 2.0
    return float(step / 3.0 * np.sum(weights * np.asarray(f(x)) * x))


# --------------------------------------------------------------------------- #
# The volume factor
# --------------------------------------------------------------------------- #
def test_compressibility_is_the_slope_of_the_volume_factor() -> None:
    """The issue: 32 °API, GOR 80 m³/m³, 350 K, at 1.5 times the bubble point (14.24 MPa).

    Bo fell there at 1.018e-9 1/Pa (Bo = 1.245069), two thirds of the reported 1.527e-9:
    Bob exp[co(p) (pb − p)] has the slope co pb/p when co = A/p.
    """
    oil_ = fluid()
    pb = float(oil_.bubble_point(350.0))
    assert pb == pytest.approx(14.238e6, rel=1e-4)
    p, h = 1.5 * pb, 1.5e-5 * pb
    props = oil_.properties(np.array([p - h, p, p + h]), 350.0)
    bo = np.asarray(props.bo)
    co = float(np.asarray(props.oil_compressibility)[1])
    assert co == pytest.approx(1.5269e-9, rel=1e-4)
    assert -(math.log(bo[2]) - math.log(bo[0])) / (2.0 * h) == pytest.approx(co, rel=1e-6)
    bob = float(oil_.properties(pb, 350.0).bo)
    assert bo[1] == pytest.approx(bob * (pb / p) ** (co * p), rel=1e-12)
    assert bo[1] == pytest.approx(1.242143, abs=5e-7)


@settings(max_examples=80, deadline=None)
@given(
    api=st.floats(15.0, 45.0),
    gas_sg=st.floats(0.6, 1.0),
    gor=st.floats(5.0, 300.0),
    temperature=st.floats(290.0, 420.0),
    ratio=st.floats(1.001, 10.0),
    method=st.sampled_from(METHODS),
    table=st.booleans(),
)
# A cold heavy oil: Vazquez-Beggs' fit is negative, taken as zero, and Bo stays at Bob.
@example(
    api=12.0, gas_sg=0.9, gor=1.0, temperature=289.0, ratio=3.0, method=METHODS[0], table=False
)
@example(api=12.0, gas_sg=0.9, gor=1.0, temperature=289.0, ratio=3.0, method=METHODS[0], table=True)
def test_volume_factor_falls_at_the_reported_compressibility(
    api: float,
    gas_sg: float,
    gor: float,
    temperature: float,
    ratio: float,
    method: OilCompressibilityMethod,
    table: bool,
) -> None:
    """−d ln Bo/dp = co above the bubble point, or beyond the last row of a PVT table."""
    oil_ = fluid(method, api=api, gas_sg=gas_sg, gor=gor)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        start = float(oil_.bubble_point(temperature))
        start_bo = float(
            oil.saturated_oil_fvf(gor, temperature, api, gas_sg, method=oil_.correlations.oil_fvf)
        )
        if table:
            oil_ = with_own_table(oil_, np.array([0.5, 1.0, 1.3]) * start, temperature)
            assert oil_.pvt_table is not None
            start, start_bo = 1.3 * start, oil_.pvt_table.bo[-1]
        p, h = ratio * start, 1e-5 * ratio * start
        props = oil_.properties(np.array([start, p - h, p, p + h]), temperature)
    bo = np.asarray(props.bo)
    co = float(np.asarray(props.oil_compressibility)[2])
    # Across a column of Trube's chart the slope of co changes: about 1e-6 of co here.
    slope = -(math.log(bo[3]) - math.log(bo[1])) / (2.0 * h)
    assert slope == pytest.approx(co, rel=1e-5, abs=1e-15)
    assert bo[0] == pytest.approx(start_bo, rel=1e-14)
    assert np.all(np.diff(bo) <= 0.0)


@pytest.mark.parametrize("method", METHODS)
def test_oil_with_a_table_of_its_own_values_is_the_same_oil(
    method: OilCompressibilityMethod,
) -> None:
    """Compressed from the last row of the table or from the bubble point, the same Bo.

    The integral from the bubble point is that up to the last row plus the rest. Taken at
    the pressure itself, co gave two different oils, 0.8 % apart at 4 pb here.
    """
    oil_ = fluid(method)
    pb = float(oil_.bubble_point(350.0))
    tabled = with_own_table(oil_, np.array([0.3, 0.6, 1.0, 1.5, 2.0]) * pb, 350.0)
    p = np.array([2.0, 2.5, 3.0, 4.0]) * pb
    np.testing.assert_allclose(tabled.properties(p, 350.0).bo, oil_.properties(p, 350.0).bo,
                               rtol=1e-12)  # fmt: skip


def test_nearly_gas_free_oil_is_compressed_as_a_dead_oil() -> None:
    """#124: an oil with almost no gas is compressed from 1 atm as a dead crude oil.

    A 30 °API oil with almost no gas has its bubble point at atmospheric pressure, and is
    compressed from there. At 380 K Vazquez-Beggs' co = A/p, large near 1 atm, made its Bo
    fall by 9.6 % up to 20 MPa, to 0.978 (by 1.9 % with co taken at 20 MPa itself). The
    compressibility of a dead crude oil, 1.13e-9 1/Pa there, compresses it by 2.2 %.
    """
    oil_ = fluid(api=30.0, gas_sg=0.75, gor=1e-9)
    assert float(oil_.bubble_point(380.0)) == u.P_STANDARD
    bob = float(oil_.properties(u.P_STANDARD, 380.0).bo)
    bo = float(oil_.properties(20e6, 380.0).bo)
    assert bo / bob == pytest.approx(1.0 - 0.0222, abs=5e-4)
    assert bo == pytest.approx(1.058, abs=5e-4)


# --------------------------------------------------------------------------- #
# Rows of a PVT table above its bubble point
# --------------------------------------------------------------------------- #
# Measured at 10 MPa (the bubble point), 15 and 20 MPa: Bo falls by 2.0e-9 per pascal up
# to 15 MPa and by 1.6e-9 per pascal from there to the last row.
ROWS = PVTTable(
    pressure=(1e6, 10e6, 15e6, 20e6), rs=(10.0, 80.0, 80.0, 80.0),
    bo=(1.05, 1.30, 1.29, 1.282), bubble_point=10e6,
)  # fmt: skip


def test_compressibility_inside_a_table_is_the_slope_of_its_rows() -> None:
    """#150: between the bubble point and the last row Bo was measured, and co was not.

    Bo followed the rows, 1.296 at 12 MPa, where it falls by 2.0e-9/1.296 = 1.543e-9
    1/Pa, and the compressibility reported there was Vazquez and Beggs' 2.647e-9 1/Pa.
    From the last row on the oil is compressed with the correlation, whose value is the
    one reported, as before.
    """
    oil_ = BlackOil(api=30.0, gas_sg=0.8, gor=80.0, pvt_table=ROWS)
    inside = oil_.properties(np.array([10e6, 12e6, 15e6, 17e6]), 350.0)
    np.testing.assert_allclose(inside.bo, [1.30, 1.296, 1.29, 1.2868], rtol=1e-14)
    np.testing.assert_allclose(
        inside.oil_compressibility,
        [2.0e-9 / 1.30, 2.0e-9 / 1.296, 1.6e-9 / 1.29, 1.6e-9 / 1.2868],
        rtol=1e-12,
    )
    assert float(np.asarray(inside.oil_compressibility)[1]) == pytest.approx(1.5432e-9, rel=1e-4)
    fitted = np.asarray(
        oil.oil_compressibility(np.array([12e6, 20e6, 30e6]), 350.0, 30.0, 0.8, 80.0)
    )
    assert float(fitted[0]) == pytest.approx(2.6473e-9, rel=1e-4)
    beyond = oil_.properties(np.array([20e6, 30e6]), 350.0)
    np.testing.assert_allclose(beyond.oil_compressibility, fitted[1:], rtol=1e-14)
    assert math.isnan(float(oil_.properties(9e6, 350.0).oil_compressibility))


@settings(max_examples=80, deadline=None)
@given(
    api=st.floats(15.0, 45.0),
    gas_sg=st.floats(0.6, 1.0),
    gor=st.floats(5.0, 300.0),
    temperature=st.floats(290.0, 420.0),
    steps=st.lists(st.floats(0.05, 1.0), min_size=1, max_size=4),
    row=st.integers(0, 3),
    where=st.floats(0.1, 0.9),
    method=st.sampled_from(METHODS),
)
# A cold heavy oil: Vazquez-Beggs' fit is negative, the rows are equal, and co is zero.
@example(
    api=12.0, gas_sg=0.9, gor=1.0, temperature=289.0, steps=[0.5], row=0, where=0.5,
    method=METHODS[0],
)  # fmt: skip
def test_volume_factor_falls_at_the_reported_compressibility_inside_a_table(
    api: float,
    gas_sg: float,
    gor: float,
    temperature: float,
    steps: list[float],
    row: int,
    where: float,
    method: OilCompressibilityMethod,
) -> None:
    """−(1/Bo) dBo/dp = co between the bubble point and the last row of a PVT table too.

    The rows are those of the oil itself, at its bubble point and above it. Between two
    rows Bo is a straight line, whose slope is not that of the curve the rows come from.
    """
    oil_ = fluid(method, api=api, gas_sg=gas_sg, gor=gor)
    with warnings.catch_warnings():
        # Only the ranges of the correlations: a table that rises would be reported.
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        pb = float(oil_.bubble_point(temperature))
        rows = pb * np.concatenate(([0.5], 1.0 + np.cumsum([0.0, *steps])))
        tabled = with_own_table(oil_, rows, temperature)
        table = tabled.pvt_table
        assert table is not None
        k = 1 + min(row, len(steps) - 1)
        lo, hi = float(rows[k]), float(rows[k + 1])
        p = lo + where * (hi - lo)
        h = 0.5 * min(where, 1.0 - where) * (hi - lo)
        props = tabled.properties(np.array([lo, p - h, p, p + h]), temperature)
    bo = np.asarray(props.bo)
    co = np.asarray(props.oil_compressibility)
    # A straight line: its central difference is its slope, whatever the step.
    assert -(bo[3] - bo[1]) / (2.0 * h) / bo[2] == pytest.approx(co[2], rel=1e-8, abs=1e-15)
    np.testing.assert_allclose(co * bo, co[2] * bo[2], rtol=1e-12, atol=1e-30)
    assert np.all(co >= 0.0)
    assert bo[0] == pytest.approx(table.bo[k], rel=1e-14)
    assert np.all(np.diff(bo) <= 0.0)


def test_correlation_is_not_reported_where_the_rows_of_a_table_are_used() -> None:
    """A cold heavy oil again: its fitted compressibility is negative, and not used there."""
    oil_ = fluid(api=12.0, gas_sg=0.9, gor=10.0)
    pb = float(oil_.bubble_point(289.0))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        tabled = with_own_table(oil_, np.array([0.5, 1.0, 2.0]) * pb, 289.0)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        inside = tabled.properties(np.array([1.0, 1.5, 1.99]) * pb, 289.0)
    np.testing.assert_array_equal(inside.oil_compressibility, 0.0)  # the rows are equal
    with pytest.warns(CorrelationRangeWarning, match="negative") as record:
        tabled.properties(np.array([1.5, 2.0]) * pb, 289.0)  # from the last row on
    assert {w.filename for w in record} == {__file__}


@pytest.mark.parametrize(
    ("pressure", "rs", "bo", "found"),
    [
        # A row above the bubble point with a larger Bo than the oil has there.
        ((1e6, 10e6, 20e6), (10.0, 80.0, 80.0), (1.05, 1.30, 1.31),
         "from 1.3 at 1e+07 Pa to 1.31 at 2e+07 Pa"),
        # Two rows above the bubble point, the higher one with the larger Bo; any order.
        ((20e6, 1e6, 15e6, 10e6), (80.0, 10.0, 80.0, 80.0), (1.29, 1.05, 1.28, 1.30),
         "from 1.28 at 1.5e+07 Pa to 1.29 at 2e+07 Pa"),
        # No row at the bubble point: Bo is interpolated across it, 1.21429 at 10 MPa,
        # below the row at 12 MPa.
        ((5e6, 12e6), (40.0, 96.0), (1.15, 1.24),
         "from 1.21429 at 1e+07 Pa to 1.24 at 1.2e+07 Pa"),
        # Saturated rows that go on above the bubble point given.
        ((1e6, 10e6, 20e6), (10.0, 80.0, 150.0), (1.05, 1.30, 1.55),
         "from 1.3 at 1e+07 Pa to 1.55 at 2e+07 Pa"),
    ],
)  # fmt: skip
def test_table_whose_volume_factor_rises_above_its_bubble_point_is_reported(
    pressure: tuple[float, ...], rs: tuple[float, ...], bo: tuple[float, ...], found: str
) -> None:
    """An undersaturated oil is only compressed: such rows are not those of one."""
    with pytest.warns(RodliftWarning, match=re.escape(found)) as record:
        table = PVTTable(pressure=pressure, rs=rs, bo=bo, bubble_point=10e6)
    assert [w.filename for w in record] == [__file__]
    assert "a row at the bubble point" in str(record[0].message)
    # It is used as given: where Bo rises, the compressibility reported is negative.
    oil_ = BlackOil(api=30.0, gas_sg=0.8, gor=80.0, pvt_table=table)
    highest = max(pressure)
    p = np.array([highest - 2e6, highest - 1e6, highest - 0.5e6])
    props = oil_.properties(p, 350.0)
    bo_, co = np.asarray(props.bo), np.asarray(props.oil_compressibility)
    assert bo_[2] > bo_[0]
    assert co[1] == pytest.approx(-(bo_[2] - bo_[0]) / 1.5e6 / bo_[1], rel=1e-9)
    assert co[1] < 0.0


@pytest.mark.parametrize(
    ("pressure", "bo", "bubble_point"),
    [
        ((1e6, 10e6, 15e6, 20e6), (1.05, 1.30, 1.29, 1.282), 10e6),  # compressed above it
        ((1e6, 5e6, 10e6), (1.05, 1.15, 1.25), 10e6),  # saturated rows only
        ((1e6, 5e6, 10e6), (1.05, 1.15, 1.25), 15e6),  # bubble point beyond the last row
        ((1e6, 3e6), (1.05, 1.05), 1e6),  # the same Bo at every pressure
        ((5e6, 12e6), (1.25, 1.24), 10e6),  # no row at the bubble point, but no rise
        ((1e6, 10e6, 20e6), (1.05, 1.30, 1.30 * (1.0 + 5e-10)), 10e6),  # rounding
    ],
)
def test_table_of_an_oil_that_is_compressed_above_its_bubble_point_is_not_reported(
    pressure: tuple[float, ...], bo: tuple[float, ...], bubble_point: float
) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        PVTTable(pressure=pressure, rs=(0.0,) * len(bo), bo=bo, bubble_point=bubble_point)


# --------------------------------------------------------------------------- #
# An oil with little or no gas
# --------------------------------------------------------------------------- #
@settings(max_examples=60, deadline=None)
@given(
    api=st.floats(10.0, 50.0),
    gas_sg=st.floats(0.6, 1.2),
    temperature=st.floats(280.0, 420.0),
    pressure=st.floats(0.05e6, 60e6),
    solution_gor=st.sampled_from(get_args(SolutionGORMethod)),
    oil_fvf=st.sampled_from(get_args(OilFVFMethod)),
    method=st.sampled_from(METHODS),
)
def test_gas_free_oil_is_the_limit_of_an_oil_with_a_trace_of_gas(
    api: float,
    gas_sg: float,
    temperature: float,
    pressure: float,
    solution_gor: SolutionGORMethod,
    oil_fvf: OilFVFMethod,
    method: OilCompressibilityMethod,
) -> None:
    """No step at zero gas (#124): a trace of gas made the oil 2.7 % lighter.

    A gas-free oil had a constant volume, ``Bo = 1``; one with a trace of gas the volume
    of the FVF correlation, compressed from atmospheric pressure (30 °API at 380 K and
    1.5 MPa: 875.3 and 851.5 kg/m³).
    """
    correlations = Correlations(
        solution_gor=solution_gor, oil_fvf=oil_fvf, oil_compressibility=method
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        free, trace = (
            BlackOil(api=api, gas_sg=gas_sg, gor=gor, correlations=correlations).properties(
                pressure, temperature
            )
            for gor in (0.0, 1e-9)
        )
    assert free.bubble_point == trace.bubble_point == u.P_STANDARD
    assert trace.rs == pytest.approx(free.rs, abs=1e-9)
    for name in ("bo", "oil_density", "oil_compressibility"):
        assert getattr(trace, name) == pytest.approx(getattr(free, name), rel=1e-7, nan_ok=True)


@pytest.mark.parametrize("method", METHODS)
def test_gas_free_oil_is_a_dead_oil_compressed_from_atmospheric_pressure(
    method: OilCompressibilityMethod,
) -> None:
    """The volume of the FVF correlation without gas, the compressibility of a dead oil.

    No correlation of an oil with gas is evaluated, so no warning: this one is outside
    Trube's charts and Vazquez-Beggs' fit is negative for it.
    """
    free = fluid(method, api=15.0, gas_sg=0.8, gor=0.0)
    p = np.array([0.5e5, u.P_STANDARD, 5e6, 20e6])
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        props = free.properties(p, 290.0)
    co = float(oil.dead_oil_compressibility(290.0, 15.0))
    bo = float(oil.saturated_oil_fvf(0.0, 290.0, 15.0, 0.8))
    np.testing.assert_allclose(
        props.bo, bo * np.exp(-co * np.maximum(p - u.P_STANDARD, 0.0)), rtol=1e-14
    )
    np.testing.assert_allclose(np.asarray(props.oil_compressibility)[1:], co, rtol=1e-14)
    assert np.isnan(np.asarray(props.oil_compressibility)[0])  # below its bubble point
    np.testing.assert_allclose(
        props.oil_density, WATER_DENSITY_STANDARD * free.oil_sg / np.asarray(props.bo),
        rtol=1e-14,
    )  # fmt: skip


@pytest.mark.parametrize(
    ("t", "rho", "dp", "fs", "cpl"),
    [
        # Appendix G, the example of Sec. 11.1.6.1, Example 6 (customary units): a
        # generalized refined product, from an equilibrium pressure of 10 psi.
        (27.298898616759, 657.303689061482, 1234.5, 0.993527440282, 1.012417396817),
        # C.7, the example of Sec. 11.1.7.2, Example 8 (metric units): its alternate
        # conditions, from 0 psi.
        (131.115680255004, 865.759536986708, 943.470524051827, 0.599894402634, 1.005692042841),
    ],
)
def test_dead_oil_compressibility_is_that_of_the_standard(
    t: float, rho: float, dp: float, fs: float, cpl: float
) -> None:
    """API MPMS 11.1-2004, Addendum 2 (2019): its worked examples, to 12 digits.

    The examples give the temperature (°F) and the density at 60 °F (kg/m³) already on
    the scale of the 2004 standard. The scaled compressibility factor ``F_s`` is the
    compressibility in 10⁻⁵ per psi, as its pressure correction factor
    ``C_pl = 1/(1 − F_s 10⁻⁵ Δp)`` shows.
    """
    api = 141.5 * oil._WATER_DENSITY_60F / rho - 131.5
    c = float(u.per_pa_to_per_psi(oil.dead_oil_compressibility(u.degf_to_k(t), api)))
    assert c * 1e5 == pytest.approx(fs, rel=1e-11)
    assert 1.0 / (1.0 - c * dp) == pytest.approx(cpl, rel=1e-12)


# Largest difference, percent, between the volume of an oil-FVF correlation without gas
# and the thermal expansion of a dead crude oil (ASTM D1250-80 / API MPMS 11.1), for 15
# to 45 °API and 300 to 420 K. Measured: 2.58, 3.99 (at 30 °API, where Vazquez and
# Beggs change coefficients), 5.96 and 3.82.
GAS_FREE_EXPANSION: dict[OilFVFMethod, float] = {
    "standing": 2.7, "vazquez_beggs": 4.1, "glaso": 6.1, "kartoatmodjo_schmidt": 3.9,
}  # fmt: skip


@pytest.mark.parametrize("method", list(GAS_FREE_EXPANSION))
def test_gas_free_oil_expands_about_as_a_dead_crude_oil(method: OilFVFMethod) -> None:
    """The volume of a gas-free oil at 1 atm is that of its FVF correlation without gas.

    The correlations were fitted to oils with gas; without it they give the thermal
    expansion of a dead crude oil within a few percent. Until #124 a gas-free oil had a
    constant volume, ``Bo = 1``: 13 % too small at 45 °API and 420 K.
    """
    t = np.linspace(300.0, 420.0, 13)
    worst = 0.0
    for api in np.linspace(15.0, 45.0, 13):  # 30 °API included
        choice = Correlations(oil_fvf=method, dead_oil_viscosity="beal")  # to 420 K
        free = BlackOil(api=float(api), gas_sg=0.75, gor=0.0, correlations=choice)
        bo = np.asarray(free.properties(u.P_STANDARD, t).bo)
        sg = free.oil_sg
        expansion = sg / oil._sg_at_temperature(np.asarray(sg), np.asarray(u.k_to_degf(t)))
        worst = max(worst, float(np.max(np.abs(bo / expansion - 1.0))))
    assert 100.0 * worst <= GAS_FREE_EXPANSION[method]
    sg = 141.5 / (131.5 + 45.0)
    hot = float(u.k_to_degf(420.0))
    assert sg / float(oil._sg_at_temperature(np.asarray(sg), np.asarray(hot))) > 1.13


def _lowest_pressure(method: OilCompressibilityMethod, t: float, api: float, sg: float,
                     rs: float) -> float:  # fmt: skip
    """Pa: that of Vazquez and Beggs' data, or Trube's pseudo-critical pressure."""
    if method == "vazquez_beggs":
        return float(u.psi_to_pa(oil._VB_LOWEST_PRESSURE))
    _, ppc = oil._trube_state(
        np.array(u.k_to_degf(t)), np.array(api), np.array(sg),
        np.array(u.m3_per_m3_to_scf_per_stb(rs)), stacklevel=2,
    )  # fmt: skip
    return float(u.psi_to_pa(ppc))


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("w", [0.0, 0.3, 1.0, 2.0])
def test_little_gas_joins_the_dead_oil_to_the_correlation(
    method: OilCompressibilityMethod, w: float
) -> None:
    """``co = (1 − w) c_dead + w max(c, 0)``, ``w`` linear in the bubble point up to 1."""
    t, api, sg, rs = 360.0, 30.0, 0.75, 3.0
    low = _lowest_pressure(method, t, api, sg, rs)
    pb = u.P_STANDARD + w * (low - u.P_STANDARD)
    p = np.array([0.5 * pb, 2e6, 10e6, 30e6])
    dead = float(oil.dead_oil_compressibility(t, api))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)

        def joined(x: FloatArray) -> FloatArray:
            c = np.maximum(oil.oil_compressibility(x, t, api, sg, rs, method=method), 0.0)
            return np.asarray((1.0 - min(w, 1.0)) * dead + min(w, 1.0) * c)

        co, integral = oil._undersaturated_compression(
            p, pb, pb, t, api, sg, rs, method=method, separator=Separator()
        )
        np.testing.assert_allclose(co, joined(p), rtol=1e-13)
        for top, got in zip(p, integral, strict=True):
            expected = simpson_in_log(joined, pb, float(top)) if top > pb else 0.0
            assert got == pytest.approx(expected, rel=1e-9)


# --------------------------------------------------------------------------- #
# The integral
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("tr", "lo", "hi"),
    [
        (0.7, 2.0, 30.0),  # across several columns of Trube's chart
        (0.95, 0.6, 0.9),  # below its first column (pr = 1)
        (0.95, 1.0, 1.5),  # where that line leaves the top of the chart
        (0.5, 45.0, 90.0),  # beyond its last (pr = 40)
        (0.3, 0.5, 60.0),  # below its lowest line (Tr = 0.4), across every column
        (1.3, 0.05, 1.0),  # above its highest line (Tr = 1.1)
        (0.62, 1.2, 1.3),
    ],
)
def test_chart_integral_is_exact(tr: float, lo: float, hi: float) -> None:
    """The chart integrated as interp2 reads it, extrapolated lines and columns included."""

    def cr(pr: FloatArray) -> FloatArray:
        return np.asarray(10.0 ** interp2(np.full_like(pr, tr), np.log10(pr), *CHART))

    exact = float(loglog_integral(tr, lo, hi, *CHART))
    assert exact == pytest.approx(simpson_in_log(cr, lo, hi), rel=1e-9)


def test_chart_integral_of_powers_of_x() -> None:
    """A chart of 1/x up to x = 10 and x/100 beyond it: ∫ dx/x = ln(b/a), and so on.

    Its two lines differ by a factor of 10, so half-way between them by √10.
    """
    chart = ([0.0, 1.0], [0.0, 1.0, 2.0], [[0.0, -1.0, 0.0], [1.0, 0.0, 1.0]])
    lo = np.array([2.0, 5.0, 0.5, 100.0, 3.0])
    hi = np.array([8.0, 20.0, 1.0, 200.0, 3.0])
    expected = [math.log(4.0), math.log(2.0) + 1.5, math.log(2.0), 150.0, 0.0]
    np.testing.assert_allclose(loglog_integral(0.0, lo, hi, *chart), expected, rtol=1e-14)
    np.testing.assert_allclose(
        loglog_integral(0.5, lo, hi, *chart), math.sqrt(10.0) * np.array(expected), rtol=1e-14
    )
    assert loglog_integral(0.5, 3.0, 3.0, *chart) == 0.0


@pytest.mark.parametrize("method", METHODS)
def test_integral_is_that_of_the_published_compressibility(
    method: OilCompressibilityMethod,
) -> None:
    """In SI units: ∫ co dp of :func:`oil_compressibility` from the bubble point, 0 below it."""
    args = (350.0, 30.0, 0.75, 80.0)  # temperature, API, gas gravity, Rs
    separator = Separator()
    p = np.array([5e6, 10e6, 25e6, 40e6])
    co, integral = oil._undersaturated_compression(
        p, 10e6, 10e6, *args, method=method, separator=separator
    )
    np.testing.assert_array_equal(co, oil.oil_compressibility(p, *args, method=method))
    assert integral[0] == integral[1] == 0.0
    for top, got in zip(p[2:], integral[2:], strict=True):
        expected = simpson_in_log(
            lambda x: oil.oil_compressibility(x, *args, method=method), 10e6, float(top)
        )
        assert got == pytest.approx(expected, rel=1e-9)


def test_shared_core_refuses_an_unknown_method() -> None:
    """The public functions check the name first; the core does not rely on it."""
    unknown: Any = "standing"
    state = (np.array(3000.0), np.array(200.0), np.array(30.0), np.array(0.75), np.array(500.0))
    with pytest.raises(InvalidInputError, match="unknown oil compressibility method"):
        oil._compression_field(*state, None, method=unknown, separator=Separator(), stacklevel=2)


# --------------------------------------------------------------------------- #
# Trube's chart against his paper
# --------------------------------------------------------------------------- #
def test_chart_reads_as_trube_reads_it_in_his_second_example() -> None:
    """Trube (1957), Example 2: Tr = 0.615, on the curved part of Fig. 1.

    He reads cr = 0.0064, 0.0053 and 0.0040 at pr = 2.12, 3.52 and 5.63 (two figures);
    the table gives 0.00637, 0.00519 and 0.00386. At 2,500 and 4,000 psia, where 6.76
    and 5.97 (10⁻⁶ 1/psi) were measured, his readings give 7.45 and 5.64, and the
    table's 7.31 and 5.43: 8 % above and 9 % below the measured values.
    """
    pr = np.array([2.12, 3.52, 5.63])
    cr = 10.0 ** interp2(0.615, np.log10(pr), *CHART)
    np.testing.assert_allclose(cr, [0.0064, 0.0053, 0.0040], rtol=0.04)
    np.testing.assert_allclose(cr, [0.00637, 0.00519, 0.00386], rtol=2e-3)
    co = 1e6 * cr[1:] * pr[1:] / np.array([2500.0, 4000.0])  # co = cr pr / p
    np.testing.assert_allclose(co / np.array([6.76, 5.97]), [1.08, 0.91], atol=0.005)
    # His pseudo-critical temperature, 965 °R, from Fig. 2: a liquid of gravity 0.84 at
    # 60 °F whose bubble point there is 900 psia.
    tpc = oil._trube_tpc(np.array(0.84), np.array(900.0), stacklevel=1)
    assert float(tpc) == pytest.approx(965.0, abs=3.0)
    assert 594.0 / float(tpc) == pytest.approx(0.615, abs=0.002)


def test_straight_part_of_the_chart_as_read_in_his_first_example() -> None:
    """#152. Trube (1957), Example 1: ``cr pr = 0.047`` for ``pr > 4``, Tr = 0.79.

    The table read 0.049 at pr = 4, rising to 0.055 at pr = 10: up to 18 % above his
    reading, on a part of the chart that he calls straight. The lines traced from the
    figure give 0.047 to 0.050 between pr = 4 and 40. (The step of the example that
    reads the chart prints Tr = 0.83, where the step before it finds 626/790 = 0.79;
    0.047 is what the chart gives near 0.78, and 0.055 to 0.060 at 0.83.)
    """
    pr = np.array([4.0, 4.8, 6.76, 8.66, 10.0, 15.0, 20.0, 30.0, 40.0])
    product = 10.0 ** interp2(0.79, np.log10(pr), *CHART) * pr
    np.testing.assert_allclose(product, 0.047, rtol=0.07)
    assert product.min() == pytest.approx(0.0468, abs=3e-4)
    assert product.max() == pytest.approx(0.0501, abs=3e-4)


@pytest.mark.parametrize(
    ("tr", "knee", "level"), [(0.70, 5.0, 0.0324), (0.60, 8.0, 0.0212), (0.50, 12.0, 0.0157)]
)
def test_lines_of_the_chart_are_straight_beyond_their_knee(
    tr: float, knee: float, level: float
) -> None:
    """Trube (1957), Eq. 12: on the straight part of a line, ``cr pr`` is a constant.

    Printed so for the lines of Tr = 0.50, 0.60 and 0.70, up to the end of the chart at
    pr = 40. (The lines of 0.80 and 0.90 are printed a little steeper: their ``cr pr``
    falls by 6 and 16 % from pr = 5 to 40.) The table had these three 5 to 12 % higher
    from pr = 10 on, and the one of 0.70 falling by 7 % from 10 to 40.
    """
    pr = np.geomspace(knee, 40.0, 25)
    product = 10.0 ** interp2(tr, np.log10(pr), *CHART) * pr
    np.testing.assert_allclose(product, level, rtol=0.015)


def test_trube_compressibility_of_his_first_example() -> None:
    """Trube (1957), Example 1: 43 °API, 900 cu ft/bbl of gas of gravity 1.00, 166 °F.

    He finds Tr = 0.79 and a pseudo-critical pressure of about 520 psia, and calculates
    18.8, 13.4 and 10.4 (10⁻⁶ 1/psi) at 2,500, 3,515 and 4,505 psia, where 16.8, 13.6 and
    11.6 were measured. rodlift: Tr = 0.795, 531 psia, and 20.0, 14.6 and 11.3, which is
    7 to 9 % above his values (it reads the chart at its own Tr, on the line and not at
    the 0.047 that he rounds to), and 19 % above, 7 % above and 3 % below the measured
    ones. With the table before #152: 20.4, 15.1 and 12.2.
    """
    tr, ppc = oil._trube_state(
        np.array(166.0), np.array(43.0), np.array(1.0), np.array(900.0), stacklevel=1
    )
    assert float(tr) == pytest.approx(0.79, abs=0.01)
    assert float(ppc) == pytest.approx(520.0, rel=0.03)
    co = 1e6 * np.asarray(
        u.per_pa_to_per_psi(
            oil.oil_compressibility(
                u.psi_to_pa(np.array([2500.0, 3515.0, 4505.0])), u.degf_to_k(166.0), 43.0, 1.0,
                u.scf_per_stb_to_m3_per_m3(900.0), method="trube",
            )
        )
    )  # fmt: skip
    np.testing.assert_allclose(co, [18.8, 13.4, 10.4], rtol=0.10)
    np.testing.assert_allclose(co, [20.03, 14.59, 11.29], rtol=2e-3)
    np.testing.assert_allclose(co / np.array([16.8, 13.6, 11.6]), [1.19, 1.07, 0.97], atol=0.01)


# --------------------------------------------------------------------------- #
# Warnings
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("table", [False, True])
def test_compressibility_warns_the_caller_above_the_bubble_point_only(table: bool) -> None:
    """A cold heavy oil, whose Vazquez-Beggs compressibility is negative at 289 K."""
    oil_ = fluid(api=12.0, gas_sg=0.9, gor=10.0)
    pb = float(oil_.bubble_point(289.0))
    if table:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", CorrelationRangeWarning)
            oil_ = with_own_table(oil_, np.array([0.5, 1.0]) * pb, 289.0)
    with pytest.warns(CorrelationRangeWarning, match="negative") as record:
        oil_.properties(np.array([0.5 * pb, 2.0 * pb]), 289.0)
    assert {w.filename for w in record} == {__file__}
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        oil_.properties(np.array([0.2 * pb, 0.5 * pb]), 289.0)  # saturated: no warning


@pytest.mark.parametrize(
    ("api", "gas_sg", "rs", "match"),
    [
        (8.0, 0.55, 0.5, "clamped"),  # pseudo-critical pressure < 0, far beyond the chart
        (12.0, 1.3, 400.0, "Fig. 2"),  # bubble point outside Trube's Fig. 2
    ],
)
def test_trube_warnings_point_at_the_caller(
    api: float, gas_sg: float, rs: float, match: str
) -> None:
    with pytest.warns(CorrelationRangeWarning, match=match) as record:
        oil.oil_compressibility(20e6, 350.0, api, gas_sg, rs, method="trube")
    assert {w.filename for w in record} == {__file__}
