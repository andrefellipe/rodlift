"""Flow in an annulus: a pipe section with a string inside it."""

from __future__ import annotations

import math
import warnings
from typing import Any

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rodlift.exceptions import InvalidInputError, RodliftWarning
from rodlift.flow import (
    CorrelationName,
    FlowState,
    available_correlations,
    correlation_limits,
    pressure_gradient,
)
from rodlift.flow.friction import moody_friction_factor
from rodlift.pvt import BlackOil
from rodlift.traverse import Pipe, PipeSection, pressure_traverse

IN = 0.0254
TUBING, ROD = 2.441 * IN, 0.75 * IN
UP = math.pi / 2
DEAD_OIL = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.0)
LIVE_OIL = BlackOil(api=30.0, gas_sg=0.7, gor=100.0, water_cut=0.3)
FROM_WELLHEAD: dict[str, Any] = {
    "pressure": 1.0e6, "start": "outlet", "inlet_temperature": 340.0, "outlet_temperature": 300.0,
}  # fmt: skip


def section(
    length: float, diameter: float, rod: float = 0.0, roughness: float = 4.572e-5
) -> PipeSection:
    return PipeSection(
        length=length,
        inclination=UP,
        diameter=diameter,
        roughness=roughness,
        inner_string_diameter=rod,
    )


def annulus(length: float = 1500.0, rod: float = ROD, roughness: float = 4.572e-5) -> Pipe:
    return Pipe((section(length, TUBING, rod, roughness),))


# --------------------------------------------------------------------------- #
# Geometry
# --------------------------------------------------------------------------- #
def test_section_without_a_string_is_a_pipe() -> None:
    pipe = PipeSection(length=100.0, inclination=UP, diameter=0.062)
    assert pipe.inner_string_diameter == 0.0
    assert pipe.hydraulic_diameter == 0.062
    assert pipe.area == pytest.approx(math.pi * 0.062**2 / 4.0, rel=1e-15)


def test_annulus_area_and_hydraulic_diameter() -> None:
    """2.441 in tubing, 3/4 in rods: a pipe of the hydraulic diameter has 0.53 of the area."""
    ring = annulus().sections[0]
    assert ring.area == pytest.approx(math.pi * (TUBING**2 - ROD**2) / 4.0, rel=1e-15)
    assert ring.hydraulic_diameter == pytest.approx(TUBING - ROD, rel=1e-15)
    # Four times the area over the wetted perimeter.
    assert ring.hydraulic_diameter == pytest.approx(
        4.0 * ring.area / (math.pi * (TUBING + ROD)), rel=1e-14
    )
    pipe_of_hydraulic_diameter = math.pi * ring.hydraulic_diameter**2 / 4.0
    assert pipe_of_hydraulic_diameter / ring.area == pytest.approx(0.53, abs=0.005)


@pytest.mark.parametrize("rod", [-0.01, 0.062, 0.07, math.nan, math.inf])
def test_string_must_fit_inside_the_pipe(rod: float) -> None:
    with pytest.raises(InvalidInputError, match="inner_string_diameter"):
        section(100.0, 0.062, rod)


def test_roughness_is_checked_against_the_gap() -> None:
    section(100.0, 0.062, 0.060, roughness=1.0e-3)
    with pytest.raises(InvalidInputError, match="roughness"):
        section(100.0, 0.062, 0.060, roughness=3.0e-3)


# --------------------------------------------------------------------------- #
# The traverse
# --------------------------------------------------------------------------- #
def test_velocities_are_those_of_the_annulus_area() -> None:
    rate = 50.0 / 86400.0
    r = pressure_traverse(annulus(), DEAD_OIL, liquid_rate=rate, **FROM_WELLHEAD)
    plain = pressure_traverse(
        Pipe.vertical_well(1500.0, TUBING), DEAD_OIL, liquid_rate=rate, **FROM_WELLHEAD
    )
    assert r.status == plain.status == "ok"
    # The same stream through less area, in the segment at the wellhead, where the two
    # have the same pressure (further down the oil volume differs with the friction).
    ratio = TUBING**2 / (TUBING**2 - ROD**2)
    assert r.vsl[-1] / plain.vsl[-1] == pytest.approx(ratio, rel=1e-3)
    assert np.all(r.vsg == 0.0)


def test_friction_of_a_liquid_uses_the_hydraulic_diameter() -> None:
    """A single-phase liquid: f ρ v² / (2 d_h), with v over the annulus area."""
    light = BlackOil(api=45.0, gas_sg=0.7, gor=0.0, water_cut=0.0)
    rate = 400.0 / 86400.0
    ring = annulus(200.0).sections[0]
    r = pressure_traverse(
        Pipe((ring,)), light, liquid_rate=rate, method="beggs_brill", **FROM_WELLHEAD
    )
    # The state of the last segment, at its mid-point: the oil, compressed and heated on
    # the way down, has a different volume at each node.
    middle = float(np.mean(r.pressure[-2:])), float(np.mean(r.temperature[-2:]))
    properties = light.properties(*middle)
    density = float(properties.oil_density)
    velocity = rate * float(properties.bo) / ring.area
    d_h = ring.hydraulic_diameter
    reynolds = density * velocity * d_h / float(properties.oil_viscosity)
    assert reynolds > 1.0e4  # turbulent
    factor = float(moody_friction_factor(reynolds, ring.roughness / d_h))
    assert r.friction[-1] == pytest.approx(factor * density * velocity**2 / (2.0 * d_h), rel=0.01)
    assert r.vsl[-1] == pytest.approx(velocity, rel=1e-12)


def test_thin_string_changes_nothing() -> None:
    """A string of a hundredth of a millimetre: the pipe, within the area it takes."""
    kw: dict[str, Any] = {"liquid_rate": 40.0 / 86400.0, **FROM_WELLHEAD}
    plain = pressure_traverse(Pipe.vertical_well(1500.0, TUBING), LIVE_OIL, **kw)
    thin = pressure_traverse(annulus(rod=1.0e-5), LIVE_OIL, **kw)
    assert thin.end_pressure == pytest.approx(plain.end_pressure, rel=1e-3)


def test_annulus_is_neither_pipe_of_the_hydraulic_nor_of_the_equal_area_diameter() -> None:
    """A gassy stream at a low rate: the holdup follows the velocity, the friction the gap.

    The pipe of the hydraulic diameter has twice the velocities (less liquid holdup, a
    lighter column); the pipe of the same area has the right velocities and a wider gap.
    """
    gassy = BlackOil(api=30.0, gas_sg=0.7, gor=200.0, water_cut=0.3)
    kw: dict[str, Any] = {
        "liquid_rate": 5.0 / 86400.0, "method": "hagedorn_brown_modified", **FROM_WELLHEAD
    }  # fmt: skip
    ring = pressure_traverse(annulus(), gassy, **kw).end_pressure
    hydraulic = pressure_traverse(Pipe.vertical_well(1500.0, TUBING - ROD), gassy, **kw)
    equal_area = pressure_traverse(
        Pipe.vertical_well(1500.0, math.sqrt(TUBING**2 - ROD**2)), gassy, **kw
    )
    assert ring == pytest.approx(5.88e6, rel=0.01)
    assert hydraulic.end_pressure == pytest.approx(4.15e6, rel=0.01)
    assert equal_area.end_pressure == pytest.approx(6.36e6, rel=0.01)


def test_sections_of_different_strings_are_marched_in_turn() -> None:
    """A thick string at the bottom, a thin one above: each has its velocities."""
    pipe = Pipe(
        (
            section(300.0, TUBING, 1.5 * IN),
            section(1200.0, TUBING, 0.75 * IN),
        )
    )
    r = pressure_traverse(pipe, DEAD_OIL, liquid_rate=50.0 / 86400.0, **FROM_WELLHEAD)
    assert r.status == "ok"
    at_change = int(np.argmin(np.abs(r.distance - 300.0)))
    assert r.distance[at_change] == pytest.approx(300.0, abs=1e-9)
    # Results are listed from the inlet up: thick string first, thin one after it.
    below, above = r.vsl[at_change - 1], r.vsl[at_change]
    areas = (TUBING**2 - (0.75 * IN) ** 2) / (TUBING**2 - (1.5 * IN) ** 2)
    # But for the volume of the oil, which follows the pressure of each segment.
    assert below / above == pytest.approx(areas, rel=2e-3)


# --------------------------------------------------------------------------- #
# The correlations
# --------------------------------------------------------------------------- #
EATON_DIAMETERS = "developed in pipes of 2, 4 and 17 in"


def state(**kw: Any) -> FlowState:
    args: dict[str, Any] = {
        "vsl": 0.5, "vsg": 1.5, "rho_l": 850.0, "rho_g": 40.0, "mu_l": 3.0e-3, "mu_g": 1.5e-5,
        "sigma": 0.02, "diameter": 0.04, "roughness": 4.572e-5, "pressure": 5.0e6,
        "temperature": 330.0, "gas_sg": 0.7, "z": 0.9, "gas_liquid_ratio": 100.0,
        "liquid_sg_standard": 0.88, **kw,
    }  # fmt: skip
    return FlowState(**args)


def test_mass_rates_follow_the_flow_area() -> None:
    pipe, ring = state(), state(flow_area=3.0e-3)
    assert pipe.area == pytest.approx(math.pi * 0.04**2 / 4.0, rel=1e-15)
    assert ring.area == 3.0e-3
    assert ring.mass_flow_liquid == pytest.approx(850.0 * 0.5 * 3.0e-3, rel=1e-15)
    assert ring.mass_flow_gas == pytest.approx(40.0 * 1.5 * 3.0e-3, rel=1e-15)


def test_flow_area_of_the_pipe_changes_nothing() -> None:
    """Every correlation: the area of the circular pipe, given in so many words.

    Each method in the steepest pipe of its range of inclinations: a vertical well, or
    a line that rises at 45° or at 9°.
    """
    for method in available_correlations():
        steepest = correlation_limits(method).inclination[1]
        with warnings.catch_warnings():
            # A pipe of 40 mm is smaller than those of Eaton's tests.
            warnings.filterwarnings("ignore", f".*{EATON_DIAMETERS}", RodliftWarning)
            a = pressure_gradient(state(inclination=steepest), method=method)
            explicit = state(inclination=steepest, flow_area=math.pi * 0.04**2 / 4.0)
            b = pressure_gradient(explicit, method=method)
        assert b.total == pytest.approx(a.total, rel=1e-12), method
        assert b.holdup == pytest.approx(a.holdup, rel=1e-12), method


def test_correlations_based_on_the_mass_rate_see_the_flow_area() -> None:
    """Eaton's friction factor is correlated with the mass rates: more area, more of them."""
    level = {"inclination": 0.0, "diameter": 0.062}  # a pipe inside those of Eaton's tests
    a = pressure_gradient(state(**level), method="eaton")
    b = pressure_gradient(state(flow_area=2.0 * math.pi * 0.062**2 / 4.0, **level), method="eaton")
    assert b.friction != pytest.approx(a.friction, rel=1e-3)


@settings(max_examples=30, deadline=None)
@given(
    method=st.sampled_from(sorted(available_correlations())),
    rod=st.floats(0.3, 1.6),
    rate=st.floats(2.0, 150.0),
    gor=st.sampled_from([0.0, 40.0, 150.0]),
    water_cut=st.sampled_from([0.0, 0.5]),
)
def test_annulus_traverse_runs_with_every_correlation(
    method: CorrelationName, rod: float, rate: float, gor: float, water_cut: float
) -> None:
    """Any correlation, any string: velocities of the annulus area, finite gradients."""
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=gor, water_cut=water_cut)
    ring = section(1000.0, TUBING, rod * IN)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        r = pressure_traverse(
            Pipe((ring,)), fluid, liquid_rate=rate / 86400.0, method=method, **FROM_WELLHEAD
        )
    properties = fluid.properties(r.pressure[1:], r.temperature[1:])
    oil = rate / 86400.0 * (1.0 - water_cut)
    water = rate / 86400.0 * water_cut
    # Velocities at the mid-points of the steps, compared at their ends: a loose check.
    liquid = (oil * np.asarray(properties.bo) + water * np.asarray(properties.bw)) / ring.area
    np.testing.assert_allclose(r.vsl, liquid, rtol=0.05)
    assert np.all(np.isfinite(r.pressure))
    assert np.all(np.diff(r.pressure) < 0.0) or r.status != "ok"  # listed from the bottom up
