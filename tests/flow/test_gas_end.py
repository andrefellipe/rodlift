"""The gas end of two-phase flow: a gas that carries traces of liquid.

At a no-slip liquid fraction of at most 0.001 the gas and its liquid are computed as one
fluid without slip, whatever the method: density and velocity of the mixture, viscosity
of the gas. The liquid is a small part of the volume and may be a large part of the mass,
so it is not left out (#166). Just above that fraction the methods hold liquid back and
give more; *Scope and limitations* says how much, and the last test here keeps it true.
"""

from __future__ import annotations

import dataclasses
import math
import statistics
import warnings

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rodlift.exceptions import RodliftWarning
from rodlift.flow import (
    CorrelationName,
    FlowRegime,
    FlowState,
    GradientResult,
    available_correlations,
    get_correlation,
    pressure_gradient,
    single_phase_gradient,
)
from rodlift.flow.friction import moody_friction_factor

G = 9.80665
RHO_L = 850.0
MU_G = 1.2e-5
GAS_DENSITY = {0.1e6: 0.82, 0.2e6: 1.64, 1.0e6: 8.33, 5.0e6: 45.4}
"""Density (kg/m³) of a gas of gravity 0.75 at 320 K, by pressure (Pa)."""


def _state(
    liquid_fraction: float,
    *,
    vsg: float = 10.0,
    pressure: float = 1.0e6,
    rho_g: float | None = None,
    diameter: float = 0.062,
    inclination: float = math.pi / 2,
    mu_l: float = 2e-3,
) -> FlowState:
    """Gas at ``vsg`` in a steel pipe, with the given no-slip liquid fraction."""
    return FlowState(
        vsl=vsg * liquid_fraction / (1.0 - liquid_fraction),
        vsg=vsg,
        rho_l=RHO_L,
        rho_g=GAS_DENSITY[pressure] if rho_g is None else rho_g,
        mu_l=mu_l,
        mu_g=MU_G,
        sigma=0.025,
        diameter=diameter,
        roughness=4.572e-5,
        inclination=inclination,
        pressure=pressure,
        temperature=320.0,
        gas_sg=0.75,
        z=0.95,
        gas_liquid_ratio=5000.0,
        liquid_sg_standard=0.85,
    )


def _mixture(s: FlowState) -> tuple[float, float]:
    """Density (kg/m³) and velocity (m/s) of the gas and its liquid as one fluid."""
    vm = s.vsl + s.vsg
    return (s.rho_l * s.vsl + s.rho_g * s.vsg) / vm, vm


def _quiet(name: str, state: FlowState) -> GradientResult:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        return get_correlation(name)(state)


def test_gas_end_is_the_mixture_without_slip_with_the_viscosity_of_the_gas() -> None:
    s = _state(0.0008, inclination=math.radians(60.0))
    rho, vm = _mixture(s)
    f = moody_friction_factor(rho * vm * s.diameter / MU_G, s.roughness / s.diameter)
    friction = f * rho * vm**2 / (2.0 * s.diameter)
    elevation = rho * G * math.sin(math.radians(60.0))
    ek = rho * vm * s.vsg / s.pressure  # the gas expands, the liquid does not
    g = single_phase_gradient(s)
    assert g.friction == pytest.approx(friction, rel=1e-9)
    assert g.elevation == pytest.approx(elevation, rel=1e-9)
    assert g.total == pytest.approx((friction + elevation) / (1.0 - ek), rel=1e-6)
    assert g.acceleration == pytest.approx(g.total * ek, rel=1e-6)
    assert g.holdup == pytest.approx(0.0008, rel=1e-12)
    assert g.regime is FlowRegime.GAS
    assert not g.critical_flow


def test_gas_alone_does_not_see_the_properties_of_the_liquid() -> None:
    s = _state(0.0)
    g = single_phase_gradient(s)
    f = moody_friction_factor(s.rho_g * s.vsg * s.diameter / MU_G, s.roughness / s.diameter)
    assert g.friction == pytest.approx(f * s.rho_g * s.vsg**2 / (2.0 * s.diameter), rel=1e-9)
    assert g.elevation == pytest.approx(s.rho_g * G, rel=1e-9)
    assert g.holdup == 0.0
    assert g == single_phase_gradient(dataclasses.replace(s, rho_l=1000.0, mu_l=1.0))


def test_viscosity_of_the_liquid_is_not_in_the_gas_end() -> None:
    """The gas is the continuous phase: 0.1 % of a heavy oil does not thicken it."""
    assert single_phase_gradient(_state(0.0009, mu_l=1.0)) == single_phase_gradient(
        _state(0.0009, mu_l=1e-3)
    )


@pytest.mark.parametrize(
    ("pressure", "ratio"), [(5.0e6, 1.02), (1.0e6, 1.10), (0.2e6, 1.52), (0.1e6, 2.04)]
)
def test_weight_of_the_liquid_at_the_limit(pressure: float, ratio: float) -> None:
    """0.1 % of the volume: 2 % of the mass flux at 5 MPa, half of it at atmospheric pressure."""
    wet = single_phase_gradient(_state(0.001, pressure=pressure))
    dry = single_phase_gradient(_state(0.0, pressure=pressure))
    assert wet.elevation / dry.elevation == pytest.approx(ratio, abs=0.005)
    share = 1.0 - dry.elevation / wet.elevation * (1.0 - 0.001)  # liquid in the mass flux
    assert share == pytest.approx(1.0 - 1.0 / ratio, abs=0.005)
    # The friction rises by a little less: the Reynolds number rises with the mass flux.
    assert 0.9 * ratio < wet.friction / dry.friction < ratio


@pytest.mark.parametrize("name", available_correlations())
def test_every_method_hands_over_at_the_gas_end(name: CorrelationName) -> None:
    for inclination in (0.0, math.pi / 2):
        below = _state(0.001 * (1.0 - 1e-9), inclination=inclination)
        assert pressure_gradient(below, method=name) == single_phase_gradient(below)
    above = _quiet(name, _state(0.0011))
    assert above.regime is not FlowRegime.GAS


def test_liquid_brings_critical_flow_sooner() -> None:
    """``E_k = ρ_n v_m v_sg / p``: the same gas velocity, more mass to accelerate."""
    dry = _state(0.0, vsg=230.0, pressure=0.1e6, rho_g=1.2)
    wet = _state(0.0009, vsg=230.0, pressure=0.1e6, rho_g=1.2)
    assert not single_phase_gradient(dry).critical_flow  # E_k = 0.63
    g = single_phase_gradient(wet)  # E_k = 1.04
    assert g.critical_flow
    assert g.acceleration / g.total == pytest.approx(0.95, rel=1e-12)


FLOWS = st.fixed_dictionaries(
    {
        "vsg": st.floats(0.5, 60.0),
        "rho_g": st.floats(0.8, 150.0),
        "diameter": st.floats(0.03, 0.5),
        "inclination": st.floats(0.0, math.pi / 2),
    }
)


@settings(max_examples=200, deadline=None)
@given(flow=FLOWS, fraction=st.floats(1e-7, 1e-3))
def test_gas_end_conserves_the_mass_of_the_liquid(flow: dict[str, float], fraction: float) -> None:
    """The mass flux of the mixture is in the weight and in the friction."""
    s = _state(fraction, **flow)
    vm = s.vsl + s.vsg
    flux = s.rho_l * s.vsl + s.rho_g * s.vsg
    g = single_phase_gradient(s)
    assert g.elevation * vm == pytest.approx(flux * G * math.sin(s.inclination), rel=1e-9, abs=1e-9)
    f = moody_friction_factor(flux * s.diameter / MU_G, s.roughness / s.diameter)
    assert g.friction == pytest.approx(f * flux * vm / (2.0 * s.diameter), rel=1e-9)
    assert g.holdup == pytest.approx(fraction, rel=1e-9)


@settings(max_examples=200, deadline=None)
@given(flow=FLOWS, fraction=st.floats(1e-12, 1e-9))
def test_gas_end_tends_to_the_gas_alone(flow: dict[str, float], fraction: float) -> None:
    wet = single_phase_gradient(_state(fraction, **flow))
    dry = single_phase_gradient(_state(0.0, **flow))
    assert wet.friction == pytest.approx(dry.friction, rel=1e-5)
    assert wet.elevation == pytest.approx(dry.elevation, rel=1e-5, abs=1e-12)
    assert wet.total == pytest.approx(dry.total, rel=1e-5)


@settings(max_examples=200, deadline=None)
@given(flow=FLOWS, low=st.floats(0.0, 1e-3), high=st.floats(0.0, 1e-3))
def test_gas_end_gradient_rises_with_the_liquid(
    flow: dict[str, float], low: float, high: float
) -> None:
    """In a level or rising pipe, with the same gas velocity."""
    low, high = sorted((low, high))
    less = single_phase_gradient(_state(low, **flow))
    more = single_phase_gradient(_state(high, **flow))
    assert more.elevation >= less.elevation
    assert more.friction >= less.friction * (1.0 - 1e-12)
    assert more.total >= less.total * (1.0 - 1e-12)


STEP = {
    5.0e6: ((1.15, 1.75), (1.1, 1.5)),
    1.0e6: ((1.9, 5.6), (1.55, 1.95)),
    0.2e6: ((6.5, 22.5), (1.5, 2.2)),
}
"""By pressure (Pa): band of the median total gradient of a vertical pipe, and of the
median friction gradient of a level pipe, just above the limit over just below it."""


@pytest.mark.parametrize("pressure", STEP)
def test_step_that_is_left_at_the_gas_end(pressure: float) -> None:
    """The methods hold liquid back: just above the limit they give more than below it."""
    total_band, friction_band = STEP[pressure]
    for diameter, vsg in ((0.062, 10.0), (0.062, 3.0), (0.150, 5.0)):
        kw = {"vsg": vsg, "pressure": pressure, "diameter": diameter}
        below_v = single_phase_gradient(_state(0.0009, **kw))
        below_h = single_phase_gradient(_state(0.0009, inclination=0.0, **kw))
        total, friction, holdup = [], [], []
        for name in available_correlations():
            vertical = _quiet(name, _state(0.0011, **kw))
            total.append(vertical.total / below_v.total)
            holdup.append(vertical.holdup)
            level = _quiet(name, _state(0.0011, inclination=0.0, **kw))
            friction.append(level.friction / below_h.friction)
        assert total_band[0] < statistics.median(total) < total_band[1], (diameter, vsg)
        assert friction_band[0] < statistics.median(friction) < friction_band[1], (diameter, vsg)
        assert statistics.median(holdup) > 0.0011  # more liquid than flows in


@pytest.mark.parametrize("pressure", STEP)
def test_step_with_a_gas_five_times_faster_than_a_droplet_needs(pressure: float) -> None:
    """A fast gas brings the methods closer to no slip, and still not onto it.

    The velocity that lifts a droplet is that of Turner et al. (1969),
    ``5.46 [σ (ρ_L − ρ_g)/ρ_g²]^¼`` in SI units, without their adjustment of 20 %.
    """
    rho_g = GAS_DENSITY[pressure]
    vsg = 5.0 * 5.46 * (0.025 * (RHO_L - rho_g) / rho_g**2) ** 0.25
    below = single_phase_gradient(_state(0.0009, vsg=vsg, pressure=pressure))
    total = [
        _quiet(name, _state(0.0011, vsg=vsg, pressure=pressure)).total / below.total
        for name in available_correlations()
    ]
    assert 1.25 < statistics.median(total) < 1.75
