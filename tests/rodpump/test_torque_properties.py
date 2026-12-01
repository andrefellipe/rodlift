"""Property-based checks of the gearbox torque: identities, periodicity and balancing."""

from __future__ import annotations

import math

import numpy as np
import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from rodlift.rodpump import (
    CrankCounterbalance,
    PumpingUnit,
    RodPumpResult,
    gearbox_torque,
    optimum_counterbalance,
    torque_analysis,
)

IN = 0.0254
# API Spec 11E dimensions (A, C, P, R, K, I), in.
DIMS = {
    "class_i": (111.0, 96.05, 114.0, 37.0, 151.34, 96.0),
    "class_iii": (222.0, 186.0, 135.75, 31.5, 169.37, 124.0),
}


@st.composite
def units_(draw: st.DrawFn) -> PumpingUnit:
    geometry = draw(st.sampled_from(sorted(DIMS)))
    a, c, p, r, k, i = (x * IN for x in DIMS[geometry])
    return PumpingUnit(
        geometry=geometry,  # type: ignore[arg-type]
        a=a,
        c=c,
        p=p,
        r=r,
        k=k,
        i=i,
        strokes_per_minute=draw(st.floats(4.0, 12.0)),
        reverse_rotation=geometry == "class_i" and draw(st.booleans()),
    )


angles = st.floats(0.0, 2.0 * math.pi, exclude_max=True)
forces = st.floats(-5e4, 2e5)


@settings(max_examples=50, deadline=None)
@given(unit=units_(), theta=angles, su=st.floats(-1e4, 1e4))
def test_no_load_no_counterweights_leaves_the_structural_unbalance(
    unit: PumpingUnit, theta: float, su: float
) -> None:
    t = gearbox_torque(
        unit, CrankCounterbalance(max_moment=0.0), theta, 0.0, structural_unbalance=su
    )
    expected = -unit.torque_factor(theta) * su
    assert t.counterbalance == 0.0
    assert t.articulating == 0.0
    assert t.net == pytest.approx(expected, rel=1e-12, abs=1e-9)


@settings(max_examples=50, deadline=None)
@given(
    unit=units_(),
    theta=angles,
    load=forces,
    moment=st.floats(0.0, 1e5),
    phase=st.floats(-0.3, 0.3),
    su=st.floats(-1e4, 1e4),
    inertia=st.floats(0.0, 1e6),
)
def test_torque_is_periodic_in_the_crank_angle(
    unit: PumpingUnit,
    theta: float,
    load: float,
    moment: float,
    phase: float,
    su: float,
    inertia: float,
) -> None:
    cb = CrankCounterbalance(max_moment=moment, phase=0.0 if unit.reverse_rotation else phase)
    kw = {"structural_unbalance": su, "beam_inertia": inertia}
    t0 = gearbox_torque(unit, cb, theta, load, **kw)
    scale = float(np.abs(t0.rod) + np.abs(t0.counterbalance) + np.abs(t0.articulating)) + 1.0
    for turns in (1, -1, 3):
        t = gearbox_torque(unit, cb, theta + 2.0 * math.pi * turns, load, **kw)
        assert t.net == pytest.approx(t0.net, abs=1e-9 * scale)


def _card(unit: PumpingUnit, coefficients: list[float], mean: float) -> RodPumpResult:
    """A smooth synthetic surface card on the unit's own polished-rod motion."""
    n = 360
    theta = 2.0 * math.pi * np.arange(1, n + 1) / n
    position = np.array([unit.position(float(t)) for t in theta])
    load = np.full(n, mean)
    for k, (a, b) in enumerate(zip(coefficients[::2], coefficients[1::2], strict=True), start=1):
        load += a * np.cos(k * theta) + b * np.sin(k * theta)
    empty = np.zeros(1)
    return RodPumpResult(
        surface_position=position,
        surface_load=load,
        pump_position=position,
        pump_load=load,
        depth=empty,
        min_load=empty,
        max_load=empty,
        min_stress=empty,
        max_stress=empty,
        min_valve_spacing=0.0,
        pump_displacement=0.0,
        liquid_rate=0.0,
        discharge_pressure=0.0,
    )


@settings(max_examples=30, deadline=None)
@given(
    unit=units_(),
    coefficients=st.lists(st.floats(-2e4, 2e4), min_size=6, max_size=6),
    mean=st.floats(3e4, 1.5e5),
    su=st.floats(-5e3, 5e3),
)
def test_equal_peaks_counterbalance_equalises_the_peaks(
    unit: PumpingUnit, coefficients: list[float], mean: float, su: float
) -> None:
    card = _card(unit, coefficients, mean)
    m = optimum_counterbalance(card, unit, structural_unbalance=su)
    assume(m > 0.0)  # 0 when the downstroke peak already dominates without counterweights
    a = torque_analysis(card, unit, CrankCounterbalance(max_moment=m), structural_unbalance=su)
    up = a.theta <= unit.upstroke_angle
    scale = float(np.max(np.abs(a.rod)))
    assert float(np.max(a.net[up])) == pytest.approx(float(np.max(a.net[~up])), abs=1e-6 * scale)
