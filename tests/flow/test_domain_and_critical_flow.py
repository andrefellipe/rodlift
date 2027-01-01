"""Critical-flow flag and correlation domains: no raw arithmetic errors, no silent cap."""

from __future__ import annotations

import dataclasses
import math
import warnings
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rodlift.exceptions import (
    CorrelationDomainError,
    CorrelationRangeWarning,
    InvalidInputError,
    RodliftWarning,
)
from rodlift.flow import (
    CorrelationName,
    FlowRegime,
    FlowState,
    available_correlations,
    get_correlation,
    holdup,
    pressure_gradient,
    single_phase_gradient,
)
from rodlift.flow._field import EK_MAX, kinetic_acceleration, to_field
from rodlift.flow.correlations._common import duns_ros_mist
from rodlift.pvt import BlackOil
from rodlift.traverse import Pipe, PipeSection, Rates, flow_state, pressure_traverse

BASE: dict[str, Any] = {
    "rho_l": 850.0, "rho_g": 60.0, "mu_l": 2e-3, "mu_g": 1.5e-5, "sigma": 0.025,
    "diameter": 0.0762, "pressure": 8e6,
}  # fmt: skip


def _log_uniform(lo: float, hi: float) -> st.SearchStrategy[float]:
    return st.floats(math.log(lo), math.log(hi)).map(math.exp)


# --------------------------------------------------------------------------- #
# Critical flow: the cap on the kinetic-energy group is reported
# --------------------------------------------------------------------------- #
def test_kinetic_acceleration_reports_the_cap() -> None:
    # Below the cap: dp/dz = (elevation + friction)/(1 - E_k), unchanged, no flag.
    assert kinetic_acceleration(3.0, 1.0, 0.5) == (8.0, 4.0, False)
    assert kinetic_acceleration(3.0, 1.0, 0.0) == (4.0, 0.0, False)
    assert kinetic_acceleration(3.0, 1.0, math.nextafter(EK_MAX, 0.0))[2] is False
    # At and beyond the cap: the capped value, flagged.
    total = 4.0 / (1.0 - EK_MAX)
    assert kinetic_acceleration(3.0, 1.0, EK_MAX) == (total, total - 4.0, True)
    assert kinetic_acceleration(3.0, 1.0, 7.0) == (total, total - 4.0, True)


# 400 m/s of gas at 1.5 bar: far beyond what a pipe can carry.
CHOKED = FlowState(
    vsl=1.0, vsg=400.0, rho_l=800.0, rho_g=1.6, mu_l=1e-3, mu_g=1.1e-5, sigma=0.02,
    diameter=0.05, pressure=1.5e5, inclination=math.pi / 2, gas_liquid_ratio=500.0,
    liquid_sg_standard=0.8,
)  # fmt: skip


@pytest.mark.parametrize(
    "method",
    [
        "hagedorn_brown", "hagedorn_brown_modified", "beggs_brill", "beggs_brill_palmer",
        "mukherjee_brill", "duns_ros", "orkiszewski", "chierici", "hasan_kabir",
    ],
)  # fmt: skip
def test_pressure_gradient_flags_flow_beyond_critical(method: CorrelationName) -> None:
    with warnings.catch_warnings():
        # So much gas is off the charts of Hagedorn & Brown, which the method says.
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        g = pressure_gradient(CHOKED, method=method)
        assert get_correlation(method)(CHOKED) == g
    assert g.critical_flow
    # The capped gradient itself is unchanged: E_k = acceleration / total = 0.95.
    assert g.acceleration / g.total == pytest.approx(EK_MAX, rel=1e-12)
    # Ordinary conditions are not flagged.
    normal = FlowState(vsl=1.0, vsg=2.0, **BASE)
    with warnings.catch_warnings():
        # Hasan & Kabir have annular flow there, with a thick film, which the method says.
        warnings.filterwarnings("ignore", "Hasan & Kabir: annular flow", CorrelationRangeWarning)
        assert not pressure_gradient(normal, method=method).critical_flow


def test_correlations_without_a_kinetic_term_are_never_flagged() -> None:
    for method in ("poettmann_carpenter", "lockhart_martinelli", "dukler", "eaton"):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RodliftWarning)  # chart ends
            g = pressure_gradient(CHOKED, method=method)
        assert not g.critical_flow


def test_transitions_carry_the_flag_of_their_mist_part() -> None:
    # Duns & Ros: the transition interpolates a mist gradient that includes the kinetic
    # term; Aziz et al. drop that term in the transition, so nothing is capped there.
    seen: set[tuple[str, bool]] = set()
    for pressure, rho_g in ((1.05e5, 1.1), (1e6, 11.0)):
        for vsg in (10.0, 20.0, 40.0, 60.0, 80.0, 120.0, 160.0, 240.0):
            state = dataclasses.replace(CHOKED, vsl=3.0, vsg=vsg, pressure=pressure, rho_g=rho_g)
            s = to_field(state)
            g = pressure_gradient(state, method="duns_ros")
            if g.regime == FlowRegime.TRANSITION:
                lm = 75.0 + 84.0 * s.n_lv**0.75
                mist = duns_ros_mist(dataclasses.replace(s, rho_g=s.rho_g * s.n_gv / lm))
                assert g.critical_flow == mist.critical_flow
                seen.add(("duns_ros", g.critical_flow))
    assert seen == {("duns_ros", True), ("duns_ros", False)}
    # A rarefied gas puts Aziz's transition where its mist part is at the cap.
    state = dataclasses.replace(CHOKED, vsl=0.3, vsg=20.0, pressure=1e3, rho_g=0.01)
    assert duns_ros_mist(to_field(state)).critical_flow
    g = pressure_gradient(state, method="aziz_govier_fogarasi")
    assert g.regime == FlowRegime.TRANSITION
    assert g.acceleration == 0.0
    assert not g.critical_flow


def test_single_phase_gas_flags_flow_beyond_critical() -> None:
    gas = FlowState(vsl=0.0, vsg=300.0, **{**BASE, "rho_g": 1.2, "pressure": 1.0e5})
    g = single_phase_gradient(gas)  # E_k = ρ v²/p = 1.08
    assert g.critical_flow
    assert g.acceleration / g.total == pytest.approx(EK_MAX, rel=1e-12)
    assert pressure_gradient(gas, method="beggs_brill").critical_flow
    assert not single_phase_gradient(dataclasses.replace(gas, vsg=30.0)).critical_flow
    liquid = FlowState(vsl=300.0, vsg=0.0, **BASE)
    assert not single_phase_gradient(liquid).critical_flow


states = st.builds(
    FlowState,
    vsl=_log_uniform(1e-3, 30.0),
    vsg=_log_uniform(1e-3, 2000.0),
    rho_l=st.floats(600.0, 1100.0),
    rho_g=_log_uniform(0.8, 250.0),
    mu_l=_log_uniform(2e-4, 0.5),
    mu_g=_log_uniform(8e-6, 4e-5),
    sigma=_log_uniform(0.005, 0.08),
    diameter=_log_uniform(0.025, 0.3),
    roughness=_log_uniform(1e-6, 1e-3),
    pressure=_log_uniform(1.1e5, 4e7),
    inclination=st.floats(0.0, math.pi / 2),
)


@pytest.mark.parametrize("method", ["hagedorn_brown", "beggs_brill"])
@settings(max_examples=200, deadline=None)
@given(state=states)
def test_flag_is_set_exactly_when_the_kinetic_group_reaches_the_cap(
    method: CorrelationName, state: FlowState
) -> None:
    """Both methods use ``E_k = ρ_s v_m v_sg / p`` with the slip density of their holdup."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        g = get_correlation(method)(state)
    rho_s = state.rho_l * g.holdup + state.rho_g * (1.0 - g.holdup)
    ek = rho_s * state.vm * state.vsg / state.pressure
    if abs(ek - EK_MAX) > 1e-9:  # away from round-off at the threshold
        assert g.critical_flow == (ek > EK_MAX)
    without = g.friction + g.elevation
    if g.critical_flow:
        assert g.acceleration == pytest.approx(without * EK_MAX / (1.0 - EK_MAX), rel=1e-9)
    else:
        # Not capped: the published expression, to round-off.
        assert g.acceleration == pytest.approx(without * ek / (1.0 - ek), rel=1e-6, abs=1e-9)


@settings(max_examples=200, deadline=None)
@given(state=states)
def test_modified_hagedorn_brown_takes_the_kinetic_group_of_duns_and_ros(
    state: FlowState,
) -> None:
    """``E_k = ρ_n v_m v_sg / p`` with the no-slip density outside bubble flow (#270).

    Brill & Mukherjee (1999), Eq. 4.53, which their fourth modification of the method puts
    in the place of the term of Eq. 4.9 (p. 30). Griffith's bubble flow has no
    acceleration term.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        g = get_correlation("hagedorn_brown_modified")(state)
    without = g.friction + g.elevation
    if g.regime is FlowRegime.BUBBLE:
        assert g.acceleration == 0.0
        assert not g.critical_flow
        return
    lam = state.vsl / state.vm
    ek = (state.rho_l * lam + state.rho_g * (1.0 - lam)) * state.vm * state.vsg / state.pressure
    if abs(ek - EK_MAX) > 1e-9:
        assert g.critical_flow == (ek > EK_MAX)
    expected = without * min(ek, EK_MAX) / (1.0 - min(ek, EK_MAX))
    assert g.acceleration == pytest.approx(expected, rel=1e-6, abs=1e-9)


def test_gassy_well_that_only_the_original_hagedorn_brown_stops_at_the_wellhead() -> None:
    """2,240 m of 50.6 mm tubing, 63 m³/d of a 33 °API oil with 535 m³/m³ of gas and 0.5 MPa
    at the wellhead (#270).

    At the wellhead the slip density of the charts is many times the no-slip density, so
    the kinetic-energy group of the original method, with the first, reaches its cap, and
    that of the modified one, with the second, does not. The bottomhole pressure of the
    modified method is that of the script of the issue, 6.282 MPa.
    """
    pipe = Pipe.vertical_well(depth=2240.0, diameter=0.0506)
    fluid = BlackOil(api=33.0, gas_sg=0.88, gor=535.0)
    flow: dict[str, Any] = {
        "liquid_rate": 63.0 / 86400.0, "pressure": 0.5e6, "start": "outlet",
        "inlet_temperature": 342.0, "outlet_temperature": 294.0,
    }  # fmt: skip
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)  # cold oil, the ψ chart
        modified = pressure_traverse(pipe, fluid, method="hagedorn_brown_modified", **flow)
        with pytest.warns(RodliftWarning, match="critical"):
            original = pressure_traverse(pipe, fluid, method="hagedorn_brown", **flow)
    assert modified.status == "ok"
    assert modified.end_pressure == pytest.approx(6.282e6, rel=1e-3)
    assert original.status == "critical_flow"
    assert original.pressure.size == 1  # it stops at the wellhead itself


# --------------------------------------------------------------------------- #
# Correlation domains
# --------------------------------------------------------------------------- #
def test_mukherjee_brill_viscous_oil_is_a_domain_error() -> None:
    # A very viscous cold oil: N_L is about 260 and the bubble-slug transition,
    # 10^(... + 3.695 N_L), exceeded the largest float (OverflowError).
    viscous = FlowState(
        vsl=0.15, vsg=0.02, rho_l=990.0, rho_g=25.0, mu_l=60.0, mu_g=1.1e-5, sigma=0.03,
        diameter=0.1, pressure=3e6, inclination=0.0,
    )  # fmt: skip
    with pytest.raises(CorrelationDomainError, match=r"transition cannot be evaluated: .* N_L"):
        pressure_gradient(viscous, method="mukherjee_brill")
    # With 0.5 Pa·s N_L is 2.2: the transitions have their values, and the holdup equation
    # has none in a level pipe from an N_L of 0.403 (issue #527; a pipe full of liquid
    # before, whatever the gas rate).
    with pytest.raises(CorrelationDomainError, match="holdup equation has no holdup"):
        pressure_gradient(dataclasses.replace(viscous, mu_l=0.5), method="mukherjee_brill")
    # A moderately viscous oil is still evaluated: 20 mPa·s, an N_L of 0.09.
    g = pressure_gradient(dataclasses.replace(viscous, mu_l=0.02), method="mukherjee_brill")
    assert math.isfinite(g.total)


def test_mukherjee_brill_vanishing_holdup_is_a_domain_error() -> None:
    # Downward flow with almost no liquid: the holdup equation underflows to zero
    # (ZeroDivisionError in the annular friction ratio and in the stratified geometry).
    trickle = FlowState(
        vsl=5e-7, vsg=175.0, rho_l=1175.0, rho_g=37.0, mu_l=1.5e-5, mu_g=7e-5, sigma=0.014,
        diameter=0.04, roughness=7e-5, inclination=-math.pi / 2, pressure=1.6e5,
    )  # fmt: skip
    with pytest.raises(CorrelationDomainError, match="holdup vanishes"):
        get_correlation("mukherjee_brill")(trickle)
    stratified = FlowState(
        vsl=2.35e-7, vsg=2.7e-5, rho_l=792.0, rho_g=0.77, mu_l=1.55e-3, mu_g=1.5e-5,
        sigma=0.029, diameter=0.48, inclination=-0.409, pressure=1.4e5,
    )  # fmt: skip
    with pytest.raises(CorrelationDomainError, match="holdup vanishes"):
        get_correlation("mukherjee_brill")(stratified)
    # A liquid layer too thin to have a hydraulic diameter ("Reynolds number must be
    # positive" before).
    thin_layer = FlowState(
        vsl=3.7e-5, vsg=0.0114, rho_l=926.0, rho_g=16.1, mu_l=0.0158, mu_g=1.14e-5,
        sigma=0.0317, diameter=0.0548, inclination=-0.01134, pressure=1.43e6,
    )  # fmt: skip
    with pytest.raises(CorrelationDomainError, match="holdup vanishes"):
        get_correlation("mukherjee_brill")(thin_layer)


@pytest.mark.parametrize(
    "method",
    ["aziz_govier_fogarasi", "hasan_kabir", "pearson", "orkiszewski", "orkiszewski_modified"],
)
@pytest.mark.parametrize("ratio", [1.0, 1.2])
def test_gas_not_lighter_than_the_liquid_is_a_domain_error(
    method: CorrelationName, ratio: float
) -> None:
    # A black-oil model can return a gas denser than a light oil at very high pressure;
    # roots of ρ_L − ρ_g then gave complex numbers, and the slug holdup divided by zero.
    inverted = FlowState(
        vsl=0.5, vsg=0.4, rho_l=400.0, rho_g=400.0 * ratio, mu_l=2e-4, mu_g=8e-5,
        sigma=5e-4, diameter=0.06, pressure=4e7,
    )  # fmt: skip
    with pytest.raises(CorrelationDomainError, match="gas lighter than the liquid"):
        get_correlation(method)(inverted)


@pytest.mark.parametrize("method", ["dukler", "dukler_hughmark", "guzhov"])
def test_no_gas_to_round_off_is_a_domain_error_when_called_directly(
    method: CorrelationName,
) -> None:
    # v_sg so small that the no-slip holdup rounds to 1: the slip density divided by
    # 1 − H_L = 0. pressure_gradient treats such a state as single-phase liquid.
    trace = FlowState(vsl=2e-3, vsg=2e-21, inclination=0.0, **BASE)
    assert trace.no_slip_holdup == 1.0
    with warnings.catch_warnings():
        # So slow a flow is below the start of Hughmark's curve, which its holdup says.
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        with pytest.raises(CorrelationDomainError, match=r"single.phase"):
            get_correlation(method)(trace)
    assert pressure_gradient(trace, method=method).regime == FlowRegime.LIQUID
    assert holdup.dukler(trace) == 1.0


def test_duns_ros_holdup_does_not_exceed_one_by_round_off() -> None:
    trace = FlowState(
        vsl=0.027130976883092937, vsg=2.7507414972815125e-21, rho_l=1060.2909891836402,
        rho_g=4.588613612592269, mu_l=14443.56198148937, mu_g=1.0757982572584333e-05,
        sigma=0.06959651876524324, diameter=0.1710434639802298,
        roughness=5.1461378287054914e-05, inclination=-math.pi / 2, pressure=643557.273337473,
    )  # fmt: skip
    assert get_correlation("duns_ros")(trace).holdup <= 1.0


_INCLINATIONS = st.sampled_from([0.0, math.pi / 2, -math.pi / 2]) | st.floats(
    -math.pi / 2, math.pi / 2
)


@st.composite
def black_oil_states(draw: st.DrawFn) -> FlowState:
    """A physically valid stream in a pipe, built as a traverse builds it.

    Includes very viscous cold oils, dead oils, light gas-rich oils at high pressure,
    tiny and huge rates, and horizontal, upward and downward pipes.
    """
    water_cut = draw(st.just(0.0) | st.floats(0.0, 0.99))
    fluid = BlackOil(
        api=draw(st.floats(8.0, 55.0)),
        gas_sg=draw(st.floats(0.56, 1.3)),
        gor=draw(st.just(0.0) | _log_uniform(0.5, 5000.0)),
        water_cut=water_cut,
    )
    pressure = draw(_log_uniform(1.02e5, 6e7))
    temperature = draw(st.floats(275.0, 420.0))
    section = PipeSection(
        length=100.0,
        inclination=draw(_INCLINATIONS),
        diameter=draw(_log_uniform(0.02, 0.5)),
        roughness=draw(st.just(0.0) | _log_uniform(1e-6, 1e-3)),
    )
    rates = Rates.from_liquid(draw(_log_uniform(1e-8, 1.0)), water_cut)

    def at(p: float) -> FlowState:
        return flow_state(fluid, fluid.properties(p, temperature), rates, section, p, temperature)

    state = at(pressure)
    if draw(st.booleans()):  # segment ends, for the methods that use them
        state = dataclasses.replace(
            state,
            upstream=at(pressure * draw(st.floats(1.0, 1.5))),
            downstream=at(max(pressure * draw(st.floats(0.5, 1.0)), 1.02e5)),
            segment_length=draw(_log_uniform(0.1, 1000.0)),
        )
    return state


@pytest.mark.parametrize("method", available_correlations())
@settings(max_examples=120, deadline=None)
@given(data=st.data())
def test_correlations_raise_only_documented_errors(
    method: CorrelationName, data: st.DataObject
) -> None:
    """Any valid state gives a physical result or a documented rodlift error.

    No ``OverflowError``, ``ZeroDivisionError``, ``TypeError`` (complex numbers) or bare
    ``ValueError`` (``math domain error``), through ``pressure_gradient`` or directly.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        try:
            state = data.draw(black_oil_states())
        except InvalidInputError:
            return  # the fluid model itself rejects the conditions
        for evaluate in (lambda s: pressure_gradient(s, method=method), get_correlation(method)):
            try:
                g = evaluate(state)
            except (CorrelationDomainError, InvalidInputError):
                continue
            assert all(math.isfinite(v) for v in (g.friction, g.elevation, g.acceleration))
            assert 0.0 <= g.holdup <= 1.0
            assert isinstance(g.critical_flow, bool)
