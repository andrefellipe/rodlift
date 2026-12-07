"""The liquid end of two-phase flow: each method just before single-phase flow takes over.

Single-phase flow takes over at a no-slip liquid fraction of 0.999. A method meets it
when its gradient with a fraction of 0.9989 is that of the liquid alone. Most do; those
that do not are listed in *Scope and limitations*, each with what is behind it, and these
tests keep that list true (#165).

The first part takes four flows in smooth pipes. The second takes flows drawn from a
range of velocities, pipes, roughnesses and fluids (#97): beyond the limit every method
is the Darcy-Weisbach gradient of the liquid, eight methods stay with it just before
the limit wherever they are taken, and the others leave it in a part of the range that
*Scope and limitations* names.
"""

from __future__ import annotations

import math
import warnings

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from rodlift.exceptions import CorrelationRangeWarning, RodliftWarning
from rodlift.flow import (
    CorrelationName,
    FlowRegime,
    FlowState,
    GradientResult,
    available_correlations,
    correlation_limits,
    get_correlation,
    pressure_gradient,
    single_phase_gradient,
)
from rodlift.flow.friction import moody_friction_factor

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


# Over a range of velocities, pipes and fluids (#97).

G = 9.80665


def _log_uniform(low: float, high: float) -> st.SearchStrategy[float]:
    return st.floats(math.log(low), math.log(high)).map(math.exp)


RANGE = {
    "velocity": (0.02, 10.0),
    "rho_l": (650.0, 1100.0),
    "rho_g": (2.0, 200.0),
    "mu_l": (3e-4, 0.2),
    "mu_g": (1e-5, 3e-5),
    "sigma": (0.008, 0.07),
    "diameter": (0.04, 0.3),
    "roughness": (1e-6, 3e-4),
    "pressure": (3e5, 3e7),
}
"""Mixture velocity (m/s), densities (kg/m³), viscosities (Pa·s), surface tension (N/m),
diameter and roughness of the pipe (m) and pressure (Pa) of the flows that are drawn.
*Scope and limitations* gives the same range."""
flows = st.fixed_dictionaries(
    {
        key: st.floats(low, high) if key == "rho_l" else _log_uniform(low, high)
        for key, (low, high) in RANGE.items()
    }
)


def _flow(flow: dict[str, float], inclination: float, liquid_fraction: float = 0.9989) -> FlowState:
    velocity = flow["velocity"]
    return FlowState(
        vsl=velocity * liquid_fraction,
        vsg=velocity * (1.0 - liquid_fraction),
        rho_l=flow["rho_l"],
        rho_g=flow["rho_g"],
        mu_l=flow["mu_l"],
        mu_g=flow["mu_g"],
        sigma=flow["sigma"],
        diameter=flow["diameter"],
        roughness=flow["roughness"],
        inclination=inclination,
        pressure=flow["pressure"],
        temperature=330.0,
        gas_sg=0.7,
        z=0.9,
        gas_liquid_ratio=100.0,
        liquid_sg_standard=0.85,
    )


def _steepest(name: CorrelationName) -> float:
    """The steepest inclination of the range of a method, rad."""
    return correlation_limits(name).inclination[1]


def _ratios(name: CorrelationName, flow: dict[str, float]) -> tuple[float, float, float]:
    """Friction of a level pipe and total gradient at the steepest inclination of the
    method, as ratios to those of the liquid alone, and the holdup."""
    method = get_correlation(name)
    steepest = _steepest(name)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        level, steep = method(_flow(flow, 0.0)), method(_flow(flow, steepest))
    friction = level.friction / single_phase_gradient(_flow(flow, 0.0, 1.0)).friction
    total = steep.total / single_phase_gradient(_flow(flow, steepest, 1.0)).total
    return friction, total, steep.holdup


def _a_flow(**changes: float) -> dict[str, float]:
    """Water-like liquid at 1 m/s in a steel pipe of 100 mm, with what is changed."""
    flow = {"velocity": 1.0, "rho_l": 850.0, "rho_g": 40.0, "mu_l": 1e-3, "mu_g": 1.3e-5}
    flow |= {"sigma": 0.025, "diameter": 0.1, "roughness": 4.6e-5, "pressure": 5.0e6}
    return flow | changes


def _reynolds(flow: dict[str, float]) -> float:
    return flow["rho_l"] * flow["velocity"] * flow["diameter"] / flow["mu_l"]


def _away_from_the_laminar_limit(flow: dict[str, float]) -> bool:
    """More than 0.5 % from a Reynolds number of 2,100.

    The friction factor of the liquid alone jumps there, and the Reynolds number of a
    method with a part in a thousand of gas is that much smaller or larger than that of
    the liquid alone: between 2,099.5 and 2,102.3 one of the two was laminar and the
    other was not, in four flows of the ten methods that are compared below.
    """
    return abs(_reynolds(flow) / 2100.0 - 1.0) > 0.005


@pytest.mark.parametrize("name", available_correlations())
@settings(max_examples=40, deadline=None)
@given(
    flow=flows,
    gas=st.one_of(st.just(0.0), _log_uniform(1e-12, 9.9e-4)),
    inclination=st.floats(-math.pi / 2, math.pi / 2),
)
def test_method_beyond_the_limit_is_the_darcy_weisbach_gradient_of_the_liquid(
    name: CorrelationName, flow: dict[str, float], gas: float, inclination: float
) -> None:
    """With a part in a thousand of gas or less, whatever the method and the inclination.

    The gradient is that of the liquid at its own superficial velocity: the Moody factor
    at the roughness of the pipe, the weight of the liquid, no acceleration.
    """
    state = _flow(flow, inclination, 1.0 - gas)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)  # outside the inclinations of a method
        r = pressure_gradient(state, method=name)
    reynolds = state.rho_l * state.vsl * state.diameter / state.mu_l
    factor = float(moody_friction_factor(reynolds, state.roughness / state.diameter))
    friction = factor * state.rho_l * state.vsl**2 / (2.0 * state.diameter)
    assert r.regime is FlowRegime.LIQUID
    assert r.friction == pytest.approx(friction, rel=1e-9)
    assert r.elevation == pytest.approx(state.rho_l * G * math.sin(inclination), rel=1e-9, abs=1e-9)
    assert r.acceleration == 0.0
    assert r.holdup == 1.0


STAYS = (
    "hagedorn_brown_modified",
    "orkiszewski",
    "orkiszewski_modified",
    "chierici",
    "aziz_govier_fogarasi",
    "hasan_kabir",
    "guzhov",
    "oliemans",
)
"""Methods that meet the liquid alone wherever in the range they are taken."""


@pytest.mark.parametrize("name", STAYS)
@settings(max_examples=150, deadline=None)
@given(flow=flows)
def test_method_stays_with_the_liquid_over_the_range(
    name: CorrelationName, flow: dict[str, float]
) -> None:
    """Friction within 1.3 %, the gradient at the steepest inclination within 0.6 %.

    In 6,000 flows of the range the friction of the eight was 0.9971 to 1.0063 times that
    of the liquid alone (both ends are Guzhov's) and the total gradient 0.9973 to
    1.0010 times, with a holdup of 0.9989 or more.
    """
    assume(_away_from_the_laminar_limit(flow))
    friction, total, holdup = _ratios(name, flow)
    assert friction == pytest.approx(1.0, abs=0.013)
    assert total == pytest.approx(1.0, abs=0.006)
    assert holdup > 0.998


@pytest.mark.parametrize(
    "name",
    ["hagedorn_brown_modified", "orkiszewski", "orkiszewski_modified", "chierici", "guzhov"],
)
def test_a_part_in_a_thousand_of_gas_can_put_a_flow_below_the_laminar_limit(
    name: CorrelationName,
) -> None:
    """A liquid alone at a Reynolds number of 2,100.3 is turbulent; the method is not.

    Its friction is then 0.62 times that of the liquid alone. At 2,085 and at 2,115 the
    two are on the same side of the limit.
    """
    at_the_limit = _a_flow(mu_l=850.0 * 1.0 * 0.1 / 2100.3)
    assert not _away_from_the_laminar_limit(at_the_limit)
    assert _ratios(name, at_the_limit)[0] == pytest.approx(0.62, abs=0.01)
    for reynolds in (2085.0, 2115.0):
        beside = _a_flow(mu_l=850.0 * 1.0 * 0.1 / reynolds)
        assert _away_from_the_laminar_limit(beside)
        assert _ratios(name, beside)[0] == pytest.approx(1.0, abs=0.013), reynolds


@settings(max_examples=150, deadline=None)
@given(flow=flows)
def test_beggs_brill_palmer_is_near_the_liquid_over_the_range(flow: dict[str, float]) -> None:
    """Friction 0.9989 to 1.0191 times in the 6,000 flows, the total 0.9989 to 1.0012.

    The friction of the method is that of the mixture without slip times a factor of its
    own. Where the method has a full pipe that factor is still 1.02 with a part in a
    thousand of gas, and it goes to 1 with the gas.
    """
    assume(_away_from_the_laminar_limit(flow))
    friction, total, holdup = _ratios("beggs_brill_palmer", flow)
    assert 0.997 < friction < 1.04
    assert total == pytest.approx(1.0, abs=0.004)
    assert holdup > 0.998


@settings(max_examples=150, deadline=None)
@given(flow=flows)
def test_lockhart_martinelli_is_above_the_liquid_by_what_its_multiplier_has(
    flow: dict[str, float],
) -> None:
    """Friction 1.001 to 1.174 times in the 6,000 flows, above 1.05 in one of eleven.

    With a part in a thousand of gas the Martinelli parameter of those flows is 150 to
    8,200. The chart ends at 100, and beyond it the multiplier of the liquid goes to 1
    as the inverse of the parameter does, from what the chart has at its end: 1.09 to
    1.16 times below a parameter of 200, 1.03 at the most above 1,000. The total
    gradient at 45°, the steepest of the range of the method, is 1.000 to 1.017 times.
    """
    assume(_away_from_the_laminar_limit(flow))
    friction, total, holdup = _ratios("lockhart_martinelli", flow)
    assert 1.0 < friction < 1.35
    assert 0.999 < total < 1.035
    assert holdup > 0.998


SMOOTH_PIPE = ("beggs_brill", "dukler", "dukler_hughmark", "dukler_minami", "pearson")
"""Methods of the 17 with the friction factor of a smooth pipe."""


@pytest.mark.parametrize("name", SMOOTH_PIPE)
def test_method_with_a_smooth_pipe_factor_is_below_the_liquid_in_a_rough_pipe(
    name: CorrelationName,
) -> None:
    """A Reynolds number of 10⁶ at a relative roughness of 0.004: 0.41 times.

    In the same flow in a smooth pipe the five are within 0.5 % of the liquid alone. In
    the 6,000 flows, whose relative roughness goes up to 0.0075, the lowest was 0.39.
    """
    rough = _a_flow(velocity=8.0, mu_l=4e-4, diameter=0.06, roughness=2.4e-4)
    assert _reynolds(rough) == pytest.approx(1.02e6, rel=0.01)
    assert _ratios(name, rough)[0] == pytest.approx(0.406, abs=0.005)
    assert _ratios(name, rough | {"roughness": 0.0})[0] == pytest.approx(1.0, abs=0.01)


@pytest.mark.parametrize("name", ["dukler", "dukler_hughmark", "dukler_minami"])
def test_friction_of_dukler_is_laminar_up_to_a_reynolds_number_of_2300(
    name: CorrelationName,
) -> None:
    """The Moody factor of the liquid alone is turbulent from 2,100 on: 0.60 times at 2,200.

    At 2,000 and at 2,400 in a smooth pipe the three are within 0.8 % of the liquid
    alone, but for `dukler_minami` at 2,400, which is 2.2 % above it.
    """
    between = _a_flow(mu_l=850.0 * 1.0 * 0.1 / 2200.0)
    assert _reynolds(between) == pytest.approx(2200.0)
    assert _ratios(name, between)[0] == pytest.approx(0.60, abs=0.01)
    for reynolds in (2000.0, 2400.0):
        outside = _a_flow(mu_l=850.0 * 1.0 * 0.1 / reynolds, roughness=0.0)
        within = 0.045 if name == "dukler_minami" else 0.015
        assert _ratios(name, outside)[0] == pytest.approx(1.0, abs=within), reynolds


def test_friction_of_beggs_brill_is_turbulent_from_a_reynolds_number_of_2000() -> None:
    """The Moody factor of the liquid alone is laminar up to 2,100: 1.56 times at 2,050.

    `beggs_brill_palmer`, with the Moody factor, is 1.02 times there as elsewhere.
    """
    between = _a_flow(mu_l=850.0 * 1.0 * 0.1 / 2050.0, roughness=0.0)
    assert _ratios("beggs_brill", between)[0] == pytest.approx(1.56, abs=0.03)
    assert _ratios("beggs_brill_palmer", between)[0] == pytest.approx(1.0, abs=0.04)


def test_friction_curve_of_duns_ros_leaves_the_moody_factor_at_low_reynolds_numbers() -> None:
    """0.93 to 1.69 times below a Reynolds number of 2,600 in the 6,000 flows.

    Above 4,000 it was 0.971 to 1.008 times. The largest are just below 2,100, where
    the liquid alone is laminar and the curve of the method is not.
    """
    just_below = _a_flow(velocity=1.2, rho_l=730.0, mu_l=0.117, diameter=0.275)
    assert _reynolds(just_below) == pytest.approx(2059.0, rel=0.01)
    assert _ratios("duns_ros", just_below)[0] == pytest.approx(1.66, abs=0.03)
    turbulent = _a_flow()
    assert _reynolds(turbulent) == pytest.approx(85_000.0)
    assert _ratios("duns_ros", turbulent)[0] == pytest.approx(1.0, abs=0.03)


def test_mukherjee_brill_in_a_slow_level_pipe_is_in_stratified_flow() -> None:
    """Friction 4.0 times that of the liquid alone at 0.03 m/s in a pipe of 70 mm.

    Of the 6,000 flows 1,156 were more than 1 % above the liquid, up to 4.7 times: all
    of them in the stratified flow of the method, at 0.18 m/s or less. In a vertical
    pipe the method meets the liquid: a total gradient of 0.9989 to 1.0002 times.
    """
    slow = _a_flow(velocity=0.03, mu_l=7e-4, diameter=0.07)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        level = get_correlation("mukherjee_brill")(_flow(slow, 0.0))
    assert level.regime is FlowRegime.STRATIFIED
    friction, total, _ = _ratios("mukherjee_brill", slow)
    assert friction == pytest.approx(4.0, abs=0.1)
    assert total == pytest.approx(1.0, abs=0.002)
    fast = _a_flow(velocity=1.0)
    assert _ratios("mukherjee_brill", fast)[0] == pytest.approx(1.0, abs=0.002)


def test_dukler_minami_in_slow_flow_is_many_times_the_liquid() -> None:
    """5.6 times the friction of the liquid alone at 0.03 m/s in a pipe of 200 mm (#218).

    The holdup of Minami & Brill comes much closer to a full pipe than the no-slip one
    does (a gas fraction of 2.4 × 10⁻⁸ against 1.1 × 10⁻³ in that flow), and Dukler's
    density of the mixture divides the gas term by it. Of the 6,000 flows 944 were more
    than 5 % above the liquid, up to 11 times, all of them at 2 m/s or less. With the
    holdup of Dukler's own chart the same flow is within 1 %.
    """
    flow = _a_flow(velocity=0.03, rho_g=160.0, mu_l=2e-3, diameter=0.2)
    friction, total, holdup = _ratios("dukler_minami", flow)
    assert friction == pytest.approx(5.6, rel=0.02)
    assert total == pytest.approx(1.0, abs=0.002)
    assert 1.0 - holdup == pytest.approx(2.4e-8, rel=0.05)
    assert _ratios("dukler", flow)[0] == pytest.approx(1.0, abs=0.01)
    faster = flow | {"velocity": 0.3}
    assert _ratios("dukler_minami", faster)[0] == pytest.approx(1.13, abs=0.02)
