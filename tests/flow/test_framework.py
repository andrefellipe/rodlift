"""Tests for the flow framework: state, friction factors, single phase, registry."""

from __future__ import annotations

import math
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from rodlift.flow import (
    FlowRegime,
    FlowState,
    GradientResult,
    available_correlations,
    get_correlation,
    pressure_gradient,
    single_phase_gradient,
)
from rodlift.flow.friction import (
    fanning_friction_factor,
    moody_friction_factor,
    smooth_pipe_fanning,
)

BASE: dict[str, Any] = {
    "rho_l": 850.0, "rho_g": 60.0, "mu_l": 2e-3, "mu_g": 1.5e-5, "sigma": 0.025,
    "diameter": 0.0762, "pressure": 8e6,
}  # fmt: skip


# --------------------------------------------------------------------------- #
# Friction factors
# --------------------------------------------------------------------------- #
@given(re=st.floats(4e3, 1e8), ed=st.floats(0.0, 0.049))
def test_colebrook_residual_is_zero(re: float, ed: float) -> None:
    f = moody_friction_factor(re, ed)
    residual = 1 / math.sqrt(f) + 2 * math.log10(ed / 3.7 + 2.51 / (re * math.sqrt(f)))
    assert abs(residual) < 1e-10


def test_friction_known_values() -> None:
    assert moody_friction_factor(1000.0) == pytest.approx(0.064)
    # Smooth pipe, Re = 1e5: Moody chart / Colebrook ≈ 0.01799
    assert moody_friction_factor(1e5, 0.0) == pytest.approx(0.0180, rel=1e-3)
    # Fully rough limit (von Kármán): 1/sqrt(f) = -2 log10(ε/3.7D)
    f = moody_friction_factor(1e12, 0.01)
    assert 1 / math.sqrt(f) == pytest.approx(-2 * math.log10(0.01 / 3.7), rel=1e-4)
    assert fanning_friction_factor(1e5) == pytest.approx(moody_friction_factor(1e5) / 4)
    assert smooth_pipe_fanning(1e5) == pytest.approx(0.0014 + 0.125 * 1e5**-0.32)
    assert smooth_pipe_fanning(1000.0) == pytest.approx(0.016)


def test_rough_wall_extension_continuous_enough() -> None:
    below = moody_friction_factor(1e7, 0.0499)
    above = moody_friction_factor(1e7, 0.05)
    assert above == pytest.approx(below, rel=0.05)


def test_friction_rejects_bad_input() -> None:
    with pytest.raises(ValueError, match="Reynolds"):
        moody_friction_factor(0.0)
    with pytest.raises(ValueError, match="roughness"):
        moody_friction_factor(1e5, -1e-3)
    with pytest.raises(ValueError, match="Reynolds"):
        smooth_pipe_fanning(-1.0)


# --------------------------------------------------------------------------- #
# FlowState
# --------------------------------------------------------------------------- #
def test_state_derived_quantities() -> None:
    s = FlowState(vsl=1.0, vsg=3.0, **BASE)
    assert s.vm == 4.0
    assert s.no_slip_holdup == 0.25
    assert s.rho_ns == pytest.approx(0.25 * 850 + 0.75 * 60)
    assert s.mass_flow_liquid == pytest.approx(850 * 1.0 * s.area)
    assert s.relative_roughness == 0.0


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"vsl": -1.0, "vsg": 1.0}, "non-negative"),
        ({"vsl": 0.0, "vsg": 0.0}, "positive"),
        ({"vsl": 1.0, "vsg": 1.0, "diameter": 0.0}, "diameter"),
        ({"vsl": 1.0, "vsg": 1.0, "inclination": 2.0}, "inclination"),
    ],
)
def test_state_validation(kwargs: dict[str, float], match: str) -> None:
    with pytest.raises(ValueError, match=match):
        FlowState(**{**BASE, **kwargs})


def test_gradient_total() -> None:
    g = GradientResult(friction=1.0, elevation=2.0, acceleration=0.5, holdup=0.3)
    assert g.total == 3.5
    assert g.regime is FlowRegime.UNKNOWN


# --------------------------------------------------------------------------- #
# Single phase
# --------------------------------------------------------------------------- #
def test_single_phase_liquid_matches_darcy_weisbach() -> None:
    s = FlowState(vsl=2.0, vsg=0.0, roughness=4.5e-5, **BASE)
    g = single_phase_gradient(s)
    re = 850 * 2.0 * 0.0762 / 2e-3
    f = moody_friction_factor(re, 4.5e-5 / 0.0762)
    assert g.friction == pytest.approx(f * 850 * 2.0**2 / (2 * 0.0762), rel=1e-9)
    assert g.elevation == pytest.approx(850 * 9.80665, rel=1e-9)
    assert g.acceleration == 0.0
    assert g.holdup == 1.0
    assert g.regime is FlowRegime.LIQUID


def test_single_phase_gas_has_acceleration_and_horizontal_no_elevation() -> None:
    s = FlowState(vsl=0.0, vsg=30.0, inclination=0.0, **BASE)
    g = single_phase_gradient(s)
    assert g.regime is FlowRegime.GAS
    assert g.holdup == 0.0
    assert g.elevation == pytest.approx(0.0, abs=1e-12)
    assert g.acceleration > 0.0


def test_pressure_gradient_dispatches_single_phase() -> None:
    s = FlowState(vsl=1.0, vsg=1e-6, **BASE)
    assert pressure_gradient(s, method="beggs_brill").regime is FlowRegime.LIQUID


# --------------------------------------------------------------------------- #
# Registry
# --------------------------------------------------------------------------- #
def test_registry() -> None:
    assert "beggs_brill" in available_correlations()
    with pytest.raises(ValueError, match="unknown correlation"):
        get_correlation("nope")


def test_downhill_elevation_is_negative() -> None:
    up = pressure_gradient(FlowState(vsl=1.0, vsg=2.0, inclination=0.5, **BASE))
    down = pressure_gradient(FlowState(vsl=1.0, vsg=2.0, inclination=-0.5, **BASE))
    assert up.elevation > 0 > down.elevation
