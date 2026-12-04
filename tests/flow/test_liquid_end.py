"""The liquid end of two-phase flow: each method just before single-phase flow takes over.

Single-phase flow takes over at a no-slip liquid fraction of 0.999. A method meets it
when its gradient with a fraction of 0.9989 is that of the liquid alone. Most do; those
that do not are listed in *Scope and limitations*, each with what is behind it, and these
tests keep that list true (#165).
"""

from __future__ import annotations

import math
import warnings

import pytest

from rodlift.exceptions import CorrelationRangeWarning, RodliftWarning
from rodlift.flow import (
    FlowState,
    GradientResult,
    available_correlations,
    get_correlation,
    single_phase_gradient,
)

FLOWS = {
    "A": (0.062, 0.5, 2e-3),
    "B": (0.062, 0.05, 50e-3),  # laminar
    "C": (0.100, 1.5, 5e-3),
    "D": (0.400, 0.3, 2e-3),
}
"""Diameter (m), liquid velocity (m/s) and liquid viscosity (Pa·s) of four flows."""
TURBULENT = ("A", "C", "D")

ENERGY_LOSS = ("poettmann_carpenter", "baxendell_thomas", "fancher_brown")
EXCEPTIONS = (
    *ENERGY_LOSS,
    "yocum",
    "olujic",
    "eaton",
    "dukler_eaton",
    "hagedorn_brown",
)
"""Methods that do not meet single-phase liquid flow in one of the four flows or more."""
MEETS = tuple(name for name in available_correlations() if name not in EXCEPTIONS)


def _state(flow: str, inclination: float, liquid_fraction: float = 0.9989) -> FlowState:
    """One of the four flows, in a smooth pipe at 5 MPa, with the given no-slip liquid fraction."""
    d, vsl, mu_l = FLOWS[flow]
    return FlowState(
        vsl=vsl,
        vsg=vsl * (1.0 - liquid_fraction) / liquid_fraction,
        rho_l=850.0,
        rho_g=40.0,
        mu_l=mu_l,
        mu_g=1.3e-5,
        sigma=0.025,
        diameter=d,
        roughness=0.0,
        inclination=inclination,
        pressure=5.0e6,
        temperature=330.0,
        gas_sg=0.7,
        z=0.9,
        gas_liquid_ratio=100.0,
        liquid_sg_standard=0.85,
    )


def _quiet(name: str, state: FlowState) -> GradientResult:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        return get_correlation(name)(state)


def _friction(name: str, flow: str) -> float:
    """Friction gradient in a level pipe, as a ratio to that of the liquid alone."""
    liquid = single_phase_gradient(_state(flow, 0.0, 1.0))
    return _quiet(name, _state(flow, 0.0)).friction / liquid.friction


def _total(name: str, flow: str) -> float:
    """Total gradient in a vertical pipe, as a ratio to that of the liquid alone."""
    liquid = single_phase_gradient(_state(flow, math.pi / 2, 1.0))
    return _quiet(name, _state(flow, math.pi / 2)).total / liquid.total


def _holdup(name: str, flow: str) -> float:
    return _quiet(name, _state(flow, math.pi / 2)).holdup


def test_the_list_of_methods_is_whole() -> None:
    assert len(MEETS) == 17
    assert set(EXCEPTIONS) <= set(available_correlations())


@pytest.mark.parametrize("name", MEETS)
def test_method_meets_single_phase_liquid(name: str) -> None:
    """Friction within 6 %, the gradient of a vertical pipe within 0.2 %, a full pipe.

    The Griffith, Lau, Hon & Pearson method in turbulent flow only: its friction factor
    does not follow the laminar law.
    """
    for flow in TURBULENT if name == "pearson" else FLOWS:
        assert _friction(name, flow) == pytest.approx(1.0, abs=0.06), flow
        assert _total(name, flow) == pytest.approx(1.0, abs=0.002), flow
        assert _holdup(name, flow) > 0.998, flow


@pytest.mark.parametrize("name", EXCEPTIONS)
def test_method_listed_as_an_exception_is_one(name: str) -> None:
    """If a method on the list comes to meet single-phase flow, the list is out of date."""
    off = [
        flow
        for flow in FLOWS
        if abs(_friction(name, flow) - 1.0) > 0.06 or abs(_total(name, flow) - 1.0) > 0.002
    ]
    assert off, name


@pytest.mark.parametrize("name", ENERGY_LOSS)
def test_energy_loss_factor_is_not_a_moody_factor(name: str) -> None:
    """Read from a chart against ``d v ρ``, whatever the viscosity of the liquid."""
    assert _friction(name, "B") > 9.0  # laminar flow
    assert _friction(name, "C") < 0.85  # the fastest of the four
    for flow in FLOWS:  # friction is a small part of the gradient of a well
        assert _total(name, flow) == pytest.approx(1.0, abs=0.06), flow


def test_yocum_below_a_froude_number_of_four() -> None:
    """The friction factor comes from the Froude-controlled chart, whatever the Reynolds number.

    The four flows are on that chart. In the fastest, with a Froude number squared of
    2.3, the chart happens to give the Moody factor.
    """
    froude = {flow: vsl**2 / (9.80665 * d) for flow, (d, vsl, _) in FLOWS.items()}
    assert max(froude.values()) == froude["C"] == pytest.approx(2.29, abs=0.01)
    assert _friction("yocum", "C") == pytest.approx(1.0, abs=0.02)
    assert _friction("yocum", "A") > 4.0
    assert _friction("yocum", "B") > 10.0
    assert _friction("yocum", "D") > 25.0


def test_olujic_at_low_velocities_is_in_its_region_of_separated_flow() -> None:
    """Below a liquid velocity of ``sqrt(ρ_L g d/ρ_g)/12`` however little gas flows."""
    slow = [
        flow
        for flow, (d, vsl, _) in FLOWS.items()
        if vsl < math.sqrt(850.0 / 40.0 * 9.80665 * d) / 12.0
    ]
    assert slow == ["B", "D"]
    assert _friction("olujic", "B") < 0.02
    assert _friction("olujic", "D") == pytest.approx(0.31, abs=0.02)
    for flow in "AC":
        assert _friction("olujic", flow) == pytest.approx(1.0, abs=0.03)


def test_pearson_in_laminar_flow_warns_and_is_far_below() -> None:
    with pytest.warns(CorrelationRangeWarning, match="liquid of this slug flow is laminar"):
        r = get_correlation("pearson")(_state("B", 0.0))
    assert r.friction < 0.1 * single_phase_gradient(_state("B", 0.0, 1.0)).friction


@pytest.mark.parametrize("name", ["eaton", "dukler_eaton"])
def test_eaton_holdup_chart_ends_before_a_full_pipe(name: str) -> None:
    for flow in FLOWS:
        assert _holdup(name, flow) == pytest.approx(0.9682, abs=1e-4)
    assert _total("dukler_eaton", "A") == pytest.approx(0.970, abs=2e-3)


def test_eaton_friction_chart_at_the_liquid_end() -> None:
    """On its straight line where the flow reaches it; the mixture's Moody factor below it."""
    assert _friction("eaton", "A") > 100.0
    assert _friction("eaton", "C") > 30.0
    for flow in "BD":
        assert _friction("eaton", flow) == pytest.approx(1.0, abs=5e-3)


def test_original_hagedorn_brown_holdup_is_below_a_full_pipe() -> None:
    holdups = [_holdup("hagedorn_brown", flow) for flow in FLOWS]
    assert 0.80 < min(holdups) < max(holdups) < 0.97
    assert min(_total("hagedorn_brown", flow) for flow in FLOWS) == pytest.approx(0.83, abs=0.01)
    assert _holdup("hagedorn_brown_modified", "D") > 0.998


def test_dukler_minami_reaches_a_full_pipe() -> None:
    """It ended at a holdup of 0.965, the equation held at the end of Eaton's chart (#165)."""
    for flow in FLOWS:
        assert _holdup("dukler_minami", flow) > 0.9999
        assert _total("dukler_minami", flow) == pytest.approx(1.0, abs=1.5e-3)
