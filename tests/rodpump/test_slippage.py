"""Plunger slippage: published worked examples, test-well data and exact identities."""

from __future__ import annotations

import math
import warnings
from typing import Any

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rodlift import units
from rodlift.exceptions import CorrelationRangeWarning
from rodlift.rodpump import plunger_clearance, plunger_slippage
from rodlift.rodpump.slippage import SlippageMethod

BPD = units.BBL / 86_400.0
IN = units.INCH


def _field(
    d: float,
    c: float,
    length: float,
    dp: float,
    mu: float,
    method: SlippageMethod,
    spm: float | None = None,
    **kw: float,
) -> float:
    """Slippage in bbl/d from field-unit inputs (in, in, in, psi, cP)."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        q = plunger_slippage(
            plunger_diameter=d * IN,
            clearance=c * IN,
            plunger_length=length * IN,
            pressure_difference=dp * units.PSI,
            viscosity=mu * units.CP,
            method=method,
            strokes_per_minute=spm,
            **kw,
        )
    return float(q) / BPD


# --- Takacs (2015) Example 4.13, Table 4.2 -----------------------------------------------
# Water, 2.5 in pump, 48 in plunger, 3,000 psi, 6 SPM; clearances 0.003 and 0.010 in.
# Columns: catalogue formula (Eq. 4.85, = concentric laminar theory), Patterson et al.
# (2000) (Eq. 4.87) and Patterson et al. (2007) (Eq. 4.88). The printed values have
# three significant figures.
TAKACS_4_2 = [
    ("laminar", 0.003, 4.2),
    ("laminar", 0.010, 157.2),
    ("patterson_2000", 0.003, 19.9),
    ("patterson_2000", 0.010, 124.0),
    ("patterson_2007", 0.003, 19.1),
    ("patterson_2007", 0.010, 118.8),
]


@pytest.mark.parametrize(("method", "clearance", "expected"), TAKACS_4_2)
def test_takacs_example_4_13(method: SlippageMethod, clearance: float, expected: float) -> None:
    spm = 6.0 if method == "patterson_2007" else None
    q = _field(2.5, clearance, 48.0, 3000.0, 1.0, method, spm)
    assert q == pytest.approx(expected, rel=0.01, abs=0.05)


def test_takacs_robinson_reekstin_column_disagrees_with_its_equation() -> None:
    # Takacs' Table 4.2 prints 1.0 and 53.7 bbl/d for the modified Robinson-Reekstin
    # equation, about 3.9 times less than his own Eq. 4.86, which is Patterson &
    # Williams' (1998, p. 187) recommended equation; rodlift follows the equation.
    q3 = _field(2.5, 0.003, 48.0, 3000.0, 1.0, "robinson_reekstin")
    q10 = _field(2.5, 0.010, 48.0, 3000.0, 1.0, "robinson_reekstin")
    assert q3 == pytest.approx(7.0e6 * 2.5**0.7 * 3000.0 * 0.003**3.3 / 48.0, rel=1e-9)
    assert q10 / 53.7 == pytest.approx(3.89, rel=0.01)
    # Same clearance exponent as the table (the ratio of the two printed values).
    assert q10 / q3 == pytest.approx(53.7 / 1.0, rel=0.05)


# --- Patterson et al. (2007): test-well data, Table 1 -------------------------------------
# (pumping speed, average measured slippage bbl/d). 2.00 in pump, 0.009 in clearance,
# 48 in plunger, 1,576 psi, 0.76 cP; 1.50 in pump, 0.005 in, 48 in, 1,616 psi, 0.76 cP.
TABLE_1_2IN = [
    (9.73, 59.1), (9.74, 58.8), (8.25, 52.6), (6.93, 52.6), (5.03, 50.9), (1.82, 39.6),
    (0.80, 33.6), (0.70, 30.0), (0.60, 29.6), (9.72, 63.3), (9.71, 64.1), (8.22, 62.2),
    (6.90, 62.1), (5.01, 53.6), (12.97, 94.7), (12.95, 75.9), (15.47, 91.1), (12.92, 85.6),
]  # fmt: skip
TABLE_1_1P5IN = [
    (5.1, 20.0), (7.1, 21.0), (8.3, 28.0), (9.7, 25.0), (9.7, 24.1), (9.7, 22.6),
    (8.3, 22.9), (7.1, 21.4), (5.1, 19.4), (2.5, 16.9),
]  # fmt: skip


def test_patterson_2007_reproduces_test_well_data() -> None:
    # The paper: "the range of error to the predicted equation is +12 % to -20 %" for
    # the 2 in pump, and up to about 30 % (at the slowest speed) for the 1.5 in pump,
    # which was not used in the fit.
    for spm, measured in TABLE_1_2IN:
        q = _field(2.0, 0.009, 48.0, 1576.0, 0.76, "patterson_2007", spm)
        assert -0.21 <= (measured - q) / q <= 0.12
    for spm, measured in TABLE_1_1P5IN:
        q = _field(1.5, 0.005, 48.0, 1616.0, 0.76, "patterson_2007", spm)
        assert 0.0 <= (measured - q) / q <= 0.36


def test_patterson_2007_reduces_to_2000_at_base_speed() -> None:
    # "Equation 1 is reduced to Equation 2 at 6.6 SPM" (453 x 1.924 = 871.6 vs 870).
    q07 = _field(1.75, 0.006, 48.0, 2000.0, 1.0, "patterson_2007", 6.6)
    q00 = _field(1.75, 0.006, 48.0, 2000.0, 1.0, "patterson_2000")
    assert q07 == pytest.approx(q00, rel=0.002)


# --- Laminar theory -----------------------------------------------------------------------


def test_laminar_constants_of_rowlan_mccoy_lea() -> None:
    # q = 0.11655 S N D C + 83745 D C^3 dp / (mu L_ft), D the mean diameter
    # (Rowlan, McCoy & Lea 2012, Appendix); constants rounded to 5 figures.
    d, c, dm = 2.0, 0.002, 2.001
    static = _field(d, c, 12.0, 1000.0, 1.0, "laminar")
    moving = _field(d, c, 12.0, 1000.0, 1.0, "laminar", 6.0, stroke_length=144.0 * IN)
    assert static / (dm * c**3 * 1000.0 / 1.0) == pytest.approx(83745.0, rel=5e-4)
    assert (moving - static) / (144.0 * 6.0 * dm * c) == pytest.approx(0.11655, rel=5e-4)
    # Takacs Eq. 4.85 (plunger length in inches), quoted to 4 figures.
    assert static / (d * c**3 * 1000.0 / 12.0) == pytest.approx(1.006e6, rel=2e-3)


def test_laminar_pressure_flow_matches_exact_annulus() -> None:
    # Exact Poiseuille flow in a concentric annulus (radii a < b):
    # Q = pi dp / (8 mu L) [b^4 - a^4 - (b^2 - a^2)^2 / ln(b/a)]; the thin-gap formula
    # with the mean diameter is exact to second order in the gap.
    d, c, length, dp, mu = 0.04445, 1.5e-4, 1.2, 1.0e7, 1.0e-3
    a, b = d / 2.0, (d + c) / 2.0
    exact = (
        math.pi * dp / (8.0 * mu * length) * (b**4 - a**4 - (b**2 - a**2) ** 2 / math.log(b / a))
    )
    q = plunger_slippage(
        plunger_diameter=d,
        clearance=c,
        plunger_length=length,
        pressure_difference=dp,
        viscosity=mu,
        method="laminar",
    )
    assert q == pytest.approx(0.5 * exact, rel=(c / d) ** 2)


def test_laminar_eccentric_factor() -> None:
    # Fully eccentric plunger: 2.5 times the concentric pressure flow (Tao & Donovan).
    concentric = _field(1.75, 0.004, 36.0, 2000.0, 1.0, "laminar")
    eccentric = _field(1.75, 0.004, 36.0, 2000.0, 1.0, "laminar", eccentricity=1.0)
    half = _field(1.75, 0.004, 36.0, 2000.0, 1.0, "laminar", eccentricity=0.5)
    assert eccentric / concentric == pytest.approx(2.5, rel=1e-12)
    assert half / concentric == pytest.approx(1.375, rel=1e-12)


def test_laminar_drag_without_pressure() -> None:
    # Only the moving wall: half (upstroke) of pi D_m C U / 4 with U = 2 S N / 60.
    d, c, s, n = 0.0381, 1.0e-4, 2.5, 8.0
    q = plunger_slippage(
        plunger_diameter=d,
        clearance=c,
        plunger_length=1.2,
        pressure_difference=0.0,
        viscosity=1.0e-3,
        method="laminar",
        strokes_per_minute=n,
        stroke_length=s,
    )
    assert q == pytest.approx(0.5 * math.pi * (d + c / 2) * c * (2 * s * n / 60) / 4, rel=1e-12)


# --- General behaviour ----------------------------------------------------------------------

METHODS: list[SlippageMethod] = ["patterson_2007", "patterson_2000", "robinson_reekstin", "laminar"]


@pytest.mark.parametrize("method", METHODS)
def test_scaling(method: SlippageMethod) -> None:
    base = _field(
        1.75, 0.006, 48.0, 1500.0, 1.0, method, 8.0 if method == "patterson_2007" else None
    )
    spm = 8.0 if method == "patterson_2007" else None
    assert _field(1.75, 0.006, 48.0, 3000.0, 1.0, method, spm) == pytest.approx(2 * base)
    assert _field(1.75, 0.006, 48.0, 1500.0, 2.0, method, spm) == pytest.approx(base / 2)
    assert _field(1.75, 0.006, 96.0, 1500.0, 1.0, method, spm) == pytest.approx(base / 2)
    assert _field(1.75, 0.008, 48.0, 1500.0, 1.0, method, spm) > base


@pytest.mark.parametrize("method", METHODS)
def test_clearance_inverts_slippage(method: SlippageMethod) -> None:
    kw: dict[str, float] = {
        "plunger_diameter": 1.75 * IN,
        "plunger_length": 48 * IN,
        "pressure_difference": 1500 * units.PSI,
        "viscosity": 2 * units.CP,
    }
    extra: dict[str, float] = {}
    if method == "patterson_2007":
        extra = {"strokes_per_minute": 8.0}
    if method == "laminar":
        extra = {"strokes_per_minute": 8.0, "stroke_length": 2.5, "eccentricity": 0.5}
    c = 0.006 * IN
    q = plunger_slippage(clearance=c, method=method, **kw, **extra)
    assert plunger_clearance(q, method=method, **kw, **extra) == pytest.approx(c, rel=1e-10)


def test_clearance_design_for_five_percent() -> None:
    # Rowlan, McCoy & Lea (2012): pick the clearance that loses 5 % of the displacement.
    displacement = 400.0 * BPD
    c = plunger_clearance(
        0.05 * displacement,
        plunger_diameter=1.75 * IN,
        plunger_length=48 * IN,
        pressure_difference=1800 * units.PSI,
        viscosity=1 * units.CP,
        strokes_per_minute=8.0,
    )
    q = plunger_slippage(
        plunger_diameter=1.75 * IN,
        clearance=c,
        plunger_length=48 * IN,
        pressure_difference=1800 * units.PSI,
        viscosity=1 * units.CP,
        strokes_per_minute=8.0,
    )
    assert q == pytest.approx(0.05 * displacement, rel=1e-10)
    assert 0.004 < c / IN < 0.008  # within the commonly recommended fits


def test_range_warning() -> None:
    with pytest.warns(CorrelationRangeWarning, match="plunger_diameter"):
        plunger_slippage(
            plunger_diameter=2.5 * IN,
            clearance=0.005 * IN,
            plunger_length=48 * IN,
            pressure_difference=1e7,
            viscosity=1e-3,
            strokes_per_minute=6.0,
        )
    with pytest.warns(CorrelationRangeWarning, match="clearance"):
        plunger_clearance(
            1.0 * BPD,
            plunger_diameter=1.75 * IN,
            plunger_length=48 * IN,
            pressure_difference=1e7,
            viscosity=1e-3,
            strokes_per_minute=6.0,
        )


def test_invalid_inputs() -> None:
    kw: dict[str, Any] = {
        "plunger_diameter": 0.0445,
        "clearance": 1.5e-4,
        "plunger_length": 1.2,
        "pressure_difference": 1e7,
        "viscosity": 1e-3,
    }
    with pytest.raises(ValueError, match="needs strokes_per_minute"):
        plunger_slippage(**kw)
    with pytest.raises(ValueError, match="unknown"):
        plunger_slippage(**kw, method="nope")  # type: ignore[call-overload]
    with pytest.raises(ValueError, match="eccentricity applies"):
        plunger_slippage(**kw, method="patterson_2000", eccentricity=0.5)
    with pytest.raises(ValueError, match=r"in \[0, 1\]"):
        plunger_slippage(**kw, method="laminar", eccentricity=1.5)
    with pytest.raises(ValueError, match="stroke_length applies"):
        plunger_slippage(**kw, method="patterson_2007", strokes_per_minute=5, stroke_length=2)
    with pytest.raises(ValueError, match="or neither"):
        plunger_slippage(**kw, method="laminar", strokes_per_minute=5.0)
    with pytest.raises(ValueError, match="smaller than"):
        plunger_slippage(**{**kw, "clearance": 0.05}, method="patterson_2000")
    with pytest.raises(ValueError, match="pressure_difference must be >= 0"):
        plunger_slippage(**{**kw, "pressure_difference": -1.0}, method="patterson_2000")
    with pytest.raises(ValueError, match="strokes_per_minute must be >= 0"):
        plunger_slippage(**kw, strokes_per_minute=-1.0)
    with pytest.raises(ValueError, match="stroke_length must be >= 0"):
        plunger_slippage(**kw, method="laminar", strokes_per_minute=5.0, stroke_length=-1.0)
    with pytest.raises(ValueError, match="viscosity"):
        plunger_slippage(**{**kw, "viscosity": 0.0}, method="patterson_2000")
    clear = {k: v for k, v in kw.items() if k != "clearance"}
    with pytest.raises(ValueError, match="pressure_difference must be positive"):
        plunger_clearance(1e-5, **{**clear, "pressure_difference": 0.0}, method="patterson_2000")
    with pytest.raises(ValueError, match="cannot be reached"):
        plunger_clearance(1.0, **clear, method="patterson_2000")
    with pytest.raises(ValueError, match="slippage"):
        plunger_clearance(0.0, **clear, method="patterson_2000")


def test_arrays_broadcast() -> None:
    clearances = np.array([0.004, 0.006, 0.010]) * IN
    speeds = np.array([[4.0], [8.0]])
    q = plunger_slippage(
        plunger_diameter=1.75 * IN,
        clearance=clearances,
        plunger_length=48 * IN,
        pressure_difference=1500 * units.PSI,
        viscosity=1 * units.CP,
        strokes_per_minute=speeds,
    )
    assert isinstance(q, np.ndarray)
    assert q.shape == (2, 3)
    one = plunger_slippage(
        plunger_diameter=1.75 * IN,
        clearance=0.006 * IN,
        plunger_length=48 * IN,
        pressure_difference=1500 * units.PSI,
        viscosity=1 * units.CP,
        strokes_per_minute=8.0,
    )
    assert isinstance(one, float)
    assert q[1, 1] == pytest.approx(one)
    c = plunger_clearance(
        q,
        plunger_diameter=1.75 * IN,
        plunger_length=48 * IN,
        pressure_difference=1500 * units.PSI,
        viscosity=1 * units.CP,
        strokes_per_minute=speeds,
    )
    np.testing.assert_allclose(c, np.broadcast_to(clearances, (2, 3)), rtol=1e-9)


@settings(max_examples=200, deadline=None)
@given(
    method=st.sampled_from(METHODS),
    d=st.floats(1.0, 3.0),
    c=st.floats(0.001, 0.025),
    length=st.floats(24.0, 96.0),
    dp=st.floats(100.0, 5000.0),
    mu=st.floats(0.3, 100.0),
    spm=st.floats(1.0, 16.0),
)
def test_clearance_inverts_slippage_property(
    method: SlippageMethod, d: float, c: float, length: float, dp: float, mu: float, spm: float
) -> None:
    kw: dict[str, Any] = {
        "plunger_diameter": d * IN,
        "plunger_length": length * IN,
        "pressure_difference": dp * units.PSI,
        "viscosity": mu * units.CP,
        "method": method,
    }
    if method in ("patterson_2007", "laminar"):
        kw["strokes_per_minute"] = spm
    if method == "laminar":
        kw["stroke_length"] = 2.0
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        q = plunger_slippage(clearance=c * IN, **kw)
        wider = plunger_slippage(clearance=1.1 * c * IN, **kw)
        assert wider > q > 0.0
        assert plunger_clearance(q, **kw) == pytest.approx(c * IN, rel=1e-8)
