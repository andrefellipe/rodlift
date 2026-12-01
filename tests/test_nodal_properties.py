"""Property-based check: a linear IPR and a linear outflow curve meet where algebra says."""

from __future__ import annotations

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from rodlift import units
from rodlift.inflow import LinearIPR
from rodlift.nodal import operating_point

PSI = units.PSI
BPD = units.BBL / 86_400.0


@settings(max_examples=100, deadline=None)
@given(
    reservoir=st.floats(500.0, 8000.0),  # psi
    pi=st.floats(0.05, 20.0),  # bbl/d/psi
    fraction=st.floats(0.0, 0.95),  # outflow pressure at zero rate / reservoir pressure
    resistance=st.floats(0.0, 10.0),  # psi per bbl/d
)
def test_linear_curves_meet_at_the_analytical_intersection(
    reservoir: float, pi: float, fraction: float, resistance: float
) -> None:
    # p_wf = p_r - q/J against p_out = p0 + R q: q = (p_r - p0) / (1/J + R).
    ipr = LinearIPR(reservoir * PSI, pi * BPD / PSI)
    p0, r = fraction * reservoir * PSI, resistance * PSI / BPD
    q = (ipr.reservoir_pressure - p0) / (1.0 / ipr.productivity_index + r)
    assume(q >= ipr.max_rate / 40)  # see test_crossing_below_the_first_scanned_rate
    result = operating_point(ipr, lambda q: p0 + r * q, tolerance=1e-9)
    assert result.status == "ok"
    assert result.rate == pytest.approx(q, rel=1e-8)
    assert result.pressure == pytest.approx(p0 + r * q, abs=1e-8 * ipr.reservoir_pressure)


@pytest.mark.xfail(
    strict=True,
    reason="operating_point scans from max_rate/points, not from 0, and misses a crossing "
    "below the first scanned rate (reports no_flow)",
)
def test_crossing_below_the_first_scanned_rate() -> None:
    # Inflow above outflow at q = 0; the curves cross at 62.5/6 bbl/d, below the first of
    # the 40 scanned rates (500/40 = 12.5 bbl/d).
    ipr = LinearIPR(500.0 * PSI, 1.0 * BPD / PSI)
    p0, r = 437.5 * PSI, 5.0 * PSI / BPD
    result = operating_point(ipr, lambda q: p0 + r * q)
    assert result.status == "ok"
    assert result.rate == pytest.approx(62.5 / 6.0 * BPD, rel=1e-6)
