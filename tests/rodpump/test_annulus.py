"""Annulus pressures: Takacs (2015) examples, Hasan, Kabir & Rahman (1988), identities."""

from __future__ import annotations

import math
import warnings
from typing import Any

import numpy as np
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from rodlift import units
from rodlift.exceptions import CorrelationRangeWarning, InvalidInputError
from rodlift.rodpump import annulus_void_fraction, gas_column_pressure, pump_intake_pressure

PSI, FT, IN = units.PSI, units.FT, units.INCH


def F(t: float) -> float:
    """°F to K."""
    return float(units.degf_to_k(t))


P_ATM_PSI = 14.696
WATER = 998.8  # kg/m³: Takacs' 0.433 psi/ft water gradient


def gas_dp_psi(
    p_psia: float, h_ft: float, sg: float, t0_f: float, t1_f: float, segments: int = 20
) -> float:
    p = gas_column_pressure(
        p_psia * PSI,
        h_ft * FT,
        sg,
        surface_temperature=F(t0_f),
        bottom_temperature=F(t1_f),
        segments=segments,
    )
    return float(p) / PSI - p_psia


# --- Gas column (Takacs Eqs. 2.47-2.48) ---------------------------------------------------
def test_takacs_examples_2_10_and_2_11() -> None:
    """4,500 ft, 300 psia, gravity 0.7, 100-180 °F.

    Example 2.10 (one step, z = 0.952 read off the chart): 332.7 psia. Example 2.11 (450 ft
    steps): 332.5 psia. rodlift uses the Dranchuk & Abou-Kassem z-factor (z = 0.954 at the
    average conditions), within 0.2 psi.
    """
    assert gas_dp_psi(300.0, 4500.0, 0.7, 100.0, 180.0, segments=1) + 300 == pytest.approx(
        332.7, abs=0.25
    )
    assert gas_dp_psi(300.0, 4500.0, 0.7, 100.0, 180.0, segments=10) + 300 == pytest.approx(
        332.5, abs=0.1
    )


@pytest.mark.parametrize(
    ("p", "h", "sg", "t0", "t1", "book", "tol"),
    [
        # Chart temperature 70 °F + 1.6 °F/100 ft. Example 2.12 (7 psi/1,000 ft read at
        # 300 psia, gravity 0.7) is left out: on the chart's own temperature basis that
        # column weighs 7.8 psi/1,000 ft, a reading difference larger than the others.
        # Example 6.2: 6 and 16 psi/1,000 ft at 200 and 490 psi, gravity 0.8 (chart).
        (200.0, 2000.0, 0.8, 70.0, 102.0, 12.0, 1.0),
        (490.0, 3600.0, 0.8, 70.0, 127.6, 58.0, 2.0),
        # Example 6.3: 14 psi/1,000 ft at 450 psi, gravity 0.75, 80 °F throughout.
        (450.0, 4500.0, 0.75, 80.0, 80.0, 63.0, 1.0),
    ],
)
def test_takacs_gas_gradient_chart_examples(
    p: float, h: float, sg: float, t0: float, t1: float, book: float, tol: float
) -> None:
    """Gas-column pressures read with Takacs' gas-gradient chart (within chart reading)."""
    assert gas_dp_psi(p, h, sg, t0, t1) == pytest.approx(book, abs=tol)


def test_gas_column_identities() -> None:
    p0 = 2.0e6
    assert (
        gas_column_pressure(p0, 0.0, 0.7, surface_temperature=320.0, bottom_temperature=350.0) == p0
    )
    # Converges with the number of steps; ideal-gas limit at low pressure is barometric.
    a = gas_column_pressure(
        p0, 1500.0, 0.7, surface_temperature=320.0, bottom_temperature=320.0, segments=40
    )
    b = gas_column_pressure(
        p0, 1500.0, 0.7, surface_temperature=320.0, bottom_temperature=320.0, segments=80
    )
    assert a == pytest.approx(b, rel=1e-8)
    low = gas_column_pressure(
        2.0e4, 1000.0, 1.0, surface_temperature=300.0, bottom_temperature=300.0
    )
    expected = 2.0e4 * math.exp(28.97e-3 * 9.80665 * 1000.0 / (8.314462618 * 300.0))
    assert low == pytest.approx(expected, rel=2e-4)  # z ≈ 1 at 3 psia
    arr = gas_column_pressure(
        np.array([1e6, 2e6]), 1000.0, 0.7, surface_temperature=300.0, bottom_temperature=330.0
    )
    assert isinstance(arr, np.ndarray)
    assert arr.shape == (2,)
    with pytest.raises(ValueError, match="non-negative"):
        gas_column_pressure(p0, -1.0, 0.7, surface_temperature=300.0, bottom_temperature=300.0)


# --- Hasan, Kabir & Rahman (1988) ----------------------------------------------------------
AIR_WATER = {"liquid_density": 998.0, "gas_density": 1.2, "surface_tension": 0.0728}


def test_hkr_bubbly_slug_transition() -> None:
    """Eq. 29: f_g = 0.25 at the transition; about 0.4 ft/s for stagnant air-water.

    The paper quotes 0.4 ft/s [0.12 m/s] for a stagnant air-water column, and 0.42 ft/s
    [0.128 m/s] for d_t/d_c = 0.575 (Fig. 7); Eq. 29 with clean water's surface tension
    gives 0.396 and 0.443 ft/s.
    """
    x = (9.80665 * 0.0728 * (998.0 - 1.2) / 998.0**2) ** 0.25
    for ratio, quoted in ((0.0, 0.4), (0.575, 0.42)):
        a = 1.97 + 0.371 * ratio
        vt = 0.375 * x / (1.0 - 0.25 * a)
        assert vt / FT == pytest.approx(quoted, rel=0.06)
        fg = annulus_void_fraction(
            vt * (1 - 1e-12),
            tubing_outer_diameter=ratio * 5 * IN,
            casing_inner_diameter=5 * IN,
            **AIR_WATER,
        )
        assert fg == pytest.approx(0.25, rel=1e-9)


def test_hkr_bubbly_matches_fitted_constant() -> None:
    """Eq. 27's 1.50 (g σ Δρ/ρ²)^¼ term is the fitted B = 0.793 ft/s for air-water (Eq. 26)."""
    x = (9.80665 * 0.0728 * (998.0 - 1.2) / 998.0**2) ** 0.25
    assert 1.50 * x / FT == pytest.approx(0.793, rel=0.02)
    vsg = 0.2 * FT
    ratio = 1.5 / 5.0
    eq26 = vsg / ((1.97 + 0.371 * ratio) * vsg + 0.793 * FT)
    fg = annulus_void_fraction(
        vsg, tubing_outer_diameter=1.5 * IN, casing_inner_diameter=5 * IN, **AIR_WATER
    )
    assert fg == pytest.approx(eq26, rel=0.02)


def test_hkr_slug_flow_equation() -> None:
    """Eq. 28 above the transition, written out."""
    dt, dc, vsg = 2.875 * IN, 5.0 * IN, 1.0 * FT
    r = dt / dc
    taylor = (0.30 + 0.22 * r) * math.sqrt(9.80665 * (dc - dt) * (998.0 - 1.2) / 998.0)
    fg = annulus_void_fraction(vsg, tubing_outer_diameter=dt, casing_inner_diameter=dc, **AIR_WATER)
    assert fg == pytest.approx(vsg / ((1.182 + 0.9 * r) * vsg + taylor), rel=1e-12)
    assert (
        annulus_void_fraction(0.0, tubing_outer_diameter=dt, casing_inner_diameter=dc, **AIR_WATER)
        == 0.0
    )
    with pytest.raises(ValueError, match="tubing_outer_diameter"):
        annulus_void_fraction(vsg, tubing_outer_diameter=dc, casing_inner_diameter=dt, **AIR_WATER)


@given(
    v1=st.floats(0.0, 1.0),
    dv=st.floats(1e-4, 0.5),
    ratio=st.floats(0.0, 0.8),
)
def test_hkr_void_fraction_bounds_and_monotonic_within_regime(
    v1: float, dv: float, ratio: float
) -> None:
    dc = 5.0 * IN
    kw = {"tubing_outer_diameter": ratio * dc, "casing_inner_diameter": dc, **AIR_WATER}
    f1 = float(annulus_void_fraction(v1, **kw))
    f2 = float(annulus_void_fraction(v1 + dv, **kw))
    assert 0.0 <= f1 < 1.0
    x = (9.80665 * 0.0728 * (998.0 - 1.2) / 998.0**2) ** 0.25
    vt = 0.375 * x / (1.0 - 0.25 * (1.97 + 0.371 * ratio))
    if (v1 + dv <= vt) or (v1 > vt):  # same regime
        assert f2 > f1


# --- Pump intake pressure (Takacs Eqs. 6.18, 6.24) -----------------------------------------
def test_takacs_example_6_10() -> None:
    """Pump 6,500 ft, fluid level 5,000 ft, 300 psi casinghead, oil 0.85, gas 0.65.

    Takacs reads 7.5 psi/1,000 ft from his gas chart (37.5 psi) and gets 552 psi for the
    oil column. His printed sum (587.5 psi) leaves out the casinghead pressure; with it,
    300 + 37.5 + 552 = 889.5 psi. Chart temperatures (70 °F + 1.6 °F/100 ft).
    """
    r = pump_intake_pressure(
        (300 + P_ATM_PSI) * PSI,
        5000 * FT,
        6500 * FT,
        gas_sg=0.65,
        liquid_density=0.85 * WATER,
        surface_temperature=F(70),
        pump_temperature=F(70 + 0.016 * 6500),
    )
    assert r.fluid_level_pressure / PSI - (300 + P_ATM_PSI) == pytest.approx(37.5, abs=0.5)
    assert r.intake_pressure / PSI - P_ATM_PSI == pytest.approx(889.5, abs=1.0)
    assert r.gradient_correction == pytest.approx(1.0, rel=1e-12)


def test_takacs_example_4_23() -> None:
    """PIP = 30 + 0.002·1,449 + 0.433·0.82·(4,329 − 1,449) = 1,055 psi (Eq. 4.104).

    Takacs assumes a 0.002 psi/ft gas gradient; a 0.7 gravity gas at 30 psig weighs
    about 1.3 psi less over 1,449 ft.
    """
    r = pump_intake_pressure(
        (30 + P_ATM_PSI) * PSI,
        1449 * FT,
        4329 * FT,
        gas_sg=0.7,
        liquid_density=0.82 * WATER,
        surface_temperature=F(70),
        pump_temperature=F(120),
    )
    assert r.intake_pressure / PSI - P_ATM_PSI == pytest.approx(1055.0, abs=2.0)


# Hasan, Kabir & Rahman (1988) Table 2 (field example after Brownscombe): casing pressure
# (psig), gas-column length (ft), annular gas rate (Mcf/D) and the paper's BHP (psig) at
# 8,533 ft with liquid gradient 0.3628 psi/ft and annulus area 0.055 ft².
HKR_TABLE_2 = [
    (21.3, 2749.0, 7.11, 1999.5),
    (39.7, 2593.0, 6.96, 2099.5),
    (102.9, 2450.0, 8.35, 2235.7),
    (286.9, 3321.0, 10.69, 2137.9),
    (363.2, 3924.0, 0.02, 2103.4),
]


@pytest.mark.parametrize(("pc", "level", "q", "bhp"), HKR_TABLE_2)
def test_hkr_field_example(pc: float, level: float, q: float, bhp: float) -> None:
    """Consistency with the paper's field example, within 2 %.

    The paper does not give the gas gravity, the temperatures or the diameters; this test
    assumes gas gravity 0.85, 80 °F at the surface and 200 °F at depth, and 2 3/8 in
    tubing in a casing whose inside diameter gives the stated annulus area. The liquid
    column dominates; the HKR correction lowers the BHP by up to about 40 psi here.
    """
    dt = 2.375 * IN
    dc = math.sqrt(0.055 * FT**2 * 4.0 / math.pi + dt**2)
    r = pump_intake_pressure(
        (pc + P_ATM_PSI) * PSI,
        level * FT,
        8533 * FT,
        gas_sg=0.85,
        liquid_density=0.3628 / 0.433 * WATER,
        surface_temperature=F(80),
        pump_temperature=F(200),
        annular_gas_rate=q * 1e3 * FT**3 / 86_400.0,
        tubing_outer_diameter=dt,
        casing_inner_diameter=dc,
    )
    assert r.intake_pressure / PSI - P_ATM_PSI == pytest.approx(bhp, rel=0.02)
    assert r.gradient_correction <= 1.0


def test_intake_identities() -> None:
    kw = {
        "gas_sg": 0.7,
        "liquid_density": 850.0,
        "surface_temperature": 300.0,
        "pump_temperature": 340.0,
    }
    r = pump_intake_pressure(1.0e6, 500.0, 1500.0, **kw)  # type: ignore[arg-type]
    assert r.intake_pressure - r.fluid_level_pressure == pytest.approx(
        850.0 * 9.80665 * 1000.0, rel=1e-12
    )
    # Fluid level at or below the pump: the gas column reaches the pump.
    pumped_off = pump_intake_pressure(1.0e6, 1600.0, 1500.0, **kw)  # type: ignore[arg-type]
    assert pumped_off.intake_pressure == pumped_off.fluid_level_pressure
    assert math.isnan(pumped_off.gradient_correction)
    gas_only = gas_column_pressure(
        1.0e6, 1500.0, 0.7, surface_temperature=300.0, bottom_temperature=340.0, segments=50
    )
    assert pumped_off.intake_pressure == pytest.approx(gas_only, rel=1e-9)
    with pytest.raises(ValueError, match="needs tubing_outer_diameter"):
        pump_intake_pressure(1.0e6, 500.0, 1500.0, annular_gas_rate=0.01, **kw)  # type: ignore[arg-type]


@settings(max_examples=30, deadline=None)
@example(pc=2e5, dpc=1e4, level=0.0, q=0.013206960798606563)  # across Eq. 29
@given(
    pc=st.floats(2e5, 3e6),
    dpc=st.floats(1e4, 1e6),
    level=st.floats(0.0, 1400.0),
    q=st.floats(0.0, 0.05),
)
def test_intake_pressure_properties(pc: float, dpc: float, level: float, q: float) -> None:
    """Rises with the casing pressure; gas in the liquid column only lowers it."""
    kw = {
        "gas_sg": 0.7,
        "liquid_density": 850.0,
        "surface_temperature": 300.0,
        "pump_temperature": 340.0,
        "tubing_outer_diameter": 2.875 * IN,
        "casing_inner_diameter": 6.276 * IN,
        "segments": 20,
    }
    base = pump_intake_pressure(pc, level, 1500.0, annular_gas_rate=q, **kw)  # type: ignore[arg-type]
    higher = pump_intake_pressure(pc + dpc, level, 1500.0, annular_gas_rate=q, **kw)  # type: ignore[arg-type]
    dead = pump_intake_pressure(pc, level, 1500.0, **kw)  # type: ignore[arg-type]
    dead_higher = pump_intake_pressure(pc + dpc, level, 1500.0, **kw)  # type: ignore[arg-type]
    assert dead_higher.intake_pressure > dead.intake_pressure
    # With gas flowing, Hasan, Kabir & Rahman's void fraction drops (by up to 0.09) where
    # bubbly flow (Eq. 27) gives way to slug flow (Eq. 29): a higher casing pressure that
    # moves part of the column back into bubbly flow can lower the intake pressure, by at
    # most that jump times the liquid head.
    jump = 0.09 * kw["liquid_density"] * 9.80665 * (1500.0 - level)
    assert higher.intake_pressure > base.intake_pressure - jump
    assert base.intake_pressure <= dead.intake_pressure * (1 + 1e-12)
    assert 0.0 < base.gradient_correction <= 1.0 + 1e-12


def test_input_checks() -> None:
    with pytest.raises(ValueError, match="segments"):
        gas_column_pressure(
            1e6, 500.0, 0.7, surface_temperature=300.0, bottom_temperature=320.0, segments=0
        )
    flow = {"tubing_outer_diameter": 0.073, "casing_inner_diameter": 0.15, **AIR_WATER}
    with pytest.raises(ValueError, match="superficial velocities"):
        annulus_void_fraction(-0.1, **flow)
    with pytest.raises(ValueError, match="liquid_density > gas_density"):
        annulus_void_fraction(0.1, **{**flow, "gas_density": 2000.0})
    well: dict[str, Any] = {
        "casing_pressure": 5e5, "fluid_level": 800.0, "pump_depth": 1500.0, "gas_sg": 0.7,
        "liquid_density": 900.0, "surface_temperature": 300.0, "pump_temperature": 330.0,
    }  # fmt: skip
    for bad in ({"fluid_level": -1.0}, {"pump_depth": 0.0}):
        with pytest.raises(ValueError, match="fluid_level >= 0"):
            pump_intake_pressure(**{**well, **bad})
    with pytest.raises(ValueError, match="liquid_density > 0"):
        pump_intake_pressure(**{**well, "annular_gas_rate": -1.0})
    with pytest.raises(ValueError, match="segments"):
        pump_intake_pressure(**well, segments=0)
    with pytest.raises(ValueError, match="needs tubing_outer_diameter"):
        pump_intake_pressure(**well, annular_gas_rate=1e-3)
    with pytest.raises(ValueError, match="tubing_outer_diameter < casing_inner_diameter"):
        pump_intake_pressure(
            **well, annular_gas_rate=1e-3,
            tubing_outer_diameter=0.2, casing_inner_diameter=0.15,
        )  # fmt: skip


def test_gas_column_outside_the_quiet_z_factor_range() -> None:
    # A cold, dense gas column (pseudo-reduced temperature below 1): z still computed.
    with pytest.warns(CorrelationRangeWarning):
        p = gas_column_pressure(
            2e7, 300.0, 1.2, surface_temperature=250.0, bottom_temperature=255.0
        )
    assert float(p) > 2e7


def test_annulus_gas_is_checked_once_at_the_line_of_the_caller() -> None:
    """The gravity of the gas is that of the whole gas, with its inert gases (#74).

    A gravity of 0.56 with 30 % of carbon dioxide leaves hydrocarbons of 0.149, lighter
    than methane: said once for the column, however many steps it has, and not at all
    for a sour gas whose hydrocarbons are a natural gas. With 40 % the carbon dioxide
    alone weighs more than the gas.
    """
    column: dict[str, Any] = {"surface_temperature": 300.0, "bottom_temperature": 340.0}
    well: dict[str, Any] = {
        "liquid_density": 850.0, "surface_temperature": 300.0, "pump_temperature": 340.0,
        "annular_gas_rate": 0.05, "tubing_outer_diameter": 0.073, "casing_inner_diameter": 0.15,
    }  # fmt: skip
    with pytest.warns(CorrelationRangeWarning, match=r"gravity of 0\.149, below that of") as record:
        p = gas_column_pressure(2e6, 1000.0, 0.56, y_co2=0.3, segments=20, **column)
    assert [w.filename for w in record] == [__file__]
    assert float(p) == pytest.approx(2.1254e6, rel=1e-4)  # the value is as before
    with pytest.warns(CorrelationRangeWarning, match="hydrocarbon part of the gas") as record:
        pump_intake_pressure(2e6, 500.0, 1500.0, gas_sg=0.56, y_co2=0.3, **well)
    assert [w.filename for w in record] == [__file__]
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        gas_column_pressure(2e6, 1000.0, 0.7, y_co2=0.05, **column)
        pump_intake_pressure(2e6, 500.0, 1500.0, gas_sg=0.7, y_co2=0.05, **well)
    with pytest.raises(InvalidInputError, match="alone weigh as much as the gas or more"):
        gas_column_pressure(2e6, 1000.0, 0.56, y_co2=0.4, **column)
    with pytest.raises(InvalidInputError, match="alone weigh as much as the gas or more"):
        pump_intake_pressure(2e6, 500.0, 1500.0, gas_sg=0.56, y_co2=0.4, **well)
    with pytest.raises(InvalidInputError, match="mole fractions"):
        gas_column_pressure(2e6, 1000.0, 0.7, y_n2=-0.1, **column)
    with pytest.raises(InvalidInputError, match="mole fractions"):
        pump_intake_pressure(2e6, 500.0, 1500.0, gas_sg=0.7, y_co2=1.2, **well)
