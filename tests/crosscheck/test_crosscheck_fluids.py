"""Cross-checks against fluids: the friction factor and the method of Beggs & Brill.

`fluids <https://github.com/CalebBell/fluids>`_ (MIT licence), the work of another author,
has Colebrook's equation and the method of Beggs & Brill. Each test compares the two
packages where both follow the same rules, and names the flows that it leaves out because
they do not. *Public cross-checks* in ``docs/verification.md`` gives the reasons and the
numbers.

The tests run where the package is installed (``uv run --group crosscheck pytest
tests/crosscheck``) and are skipped where it is not.
"""

from __future__ import annotations

import math
import warnings

import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st

from rodlift.exceptions import CorrelationRangeWarning
from rodlift.flow import FlowState, pressure_gradient
from rodlift.flow.friction import moody_friction_factor

constants = pytest.importorskip("fluids.constants")
friction = pytest.importorskip("fluids.friction")
two_phase = pytest.importorskip("fluids.two_phase")

G: float = constants.g  # standard gravity, m/s²


def _log_uniform(lo: float, hi: float) -> st.SearchStrategy[float]:
    return st.floats(math.log(lo), math.log(hi)).map(math.exp)


# --------------------------------------------------------------------------- #
# Friction factor
# --------------------------------------------------------------------------- #


@settings(max_examples=300, deadline=None)
@given(
    reynolds=_log_uniform(2100.0, 1e9).filter(lambda value: value > 2100.0),
    relative_roughness=st.just(0.0) | _log_uniform(1e-9, 0.05).filter(lambda value: value < 0.05),
)
@example(reynolds=2100.0001, relative_roughness=0.0)
@example(reynolds=1e9, relative_roughness=0.0499)
@example(reynolds=72895.9, relative_roughness=0.0379625)  # the largest difference of 200,000
def test_moody_friction_factor_is_the_solution_of_colebrooks_equation(
    reynolds: float, relative_roughness: float
) -> None:
    # Above the laminar limit of rodlift (2100; fluids has 2040) and below a relative
    # roughness of 0.05, where rodlift goes over to the factor of Duns & Ros for very
    # rough walls. fluids solves the equation in two ways: by Clamond's iteration (its
    # default), and in closed form with Lambert's W function, or by a search on the
    # equation itself where that form overflows (a rough pipe at a high Reynolds number).
    ours = moody_friction_factor(reynolds, relative_roughness)
    assert ours == pytest.approx(friction.friction_factor(reynolds, relative_roughness), rel=1e-12)
    assert ours == pytest.approx(friction.Colebrook(reynolds, relative_roughness), rel=1e-10)


# --------------------------------------------------------------------------- #
# Beggs & Brill
# --------------------------------------------------------------------------- #

# Gas and liquid in oil-field pipes and lines, from slow, liquid-rich flows to fast, gas-rich
# ones, with thin and with very viscous liquids. The roughness is at most 0.045 of the diameter.
_FLOW = {
    "vsl": _log_uniform(1e-3, 10.0),
    "vsg": _log_uniform(1e-3, 50.0),
    "rho_l": st.floats(500.0, 1200.0),
    "rho_g": _log_uniform(0.5, 300.0),
    "mu_l": _log_uniform(1e-4, 3.0),
    "mu_g": st.floats(0.8e-5, 4.0e-5),
    "sigma": st.floats(0.002, 0.075),
    "diameter": st.floats(0.02, 0.5),
    "roughness": st.just(0.0) | _log_uniform(1e-7, 9e-4),
    "pressure": _log_uniform(1e5, 5e7),
}
horizontal_flows = st.builds(FlowState, inclination=st.just(0.0), **_FLOW)
_angles = st.floats(math.radians(1.0), math.pi / 2)
inclined_flows = st.builds(FlowState, inclination=_angles | _angles.map(lambda a: -a), **_FLOW)


def _example(vsl: float, vsg: float, *, diameter: float = 0.1, degrees: float = 0.0) -> FlowState:
    """A light oil and its gas at 4 MPa in a steel pipe, for the examples that are always run."""
    return FlowState(
        vsl=vsl, vsg=vsg, rho_l=850.0, rho_g=40.0, mu_l=2e-3, mu_g=1.5e-5, sigma=0.03,
        diameter=diameter, roughness=4.5e-5, inclination=math.radians(degrees), pressure=4e6,
    )  # fmt: skip


def _horizontal_holdups(lam: float, froude: float) -> tuple[float, float, float]:
    """Holdup of a horizontal pipe by the equations of the three patterns of the method.

    Segregated, intermittent and distributed, with the constants that both packages have.
    """
    return (
        0.98 * lam**0.4846 / froude**0.0868,
        0.845 * lam**0.5351 / froude**0.0173,
        1.065 * lam**0.5824 / froude**0.0609,
    )


def _same_rules(state: FlowState) -> bool:
    """Whether rodlift and fluids follow the same rules of the method in this flow.

    Three kinds of flow are left out:

    * a no-slip holdup of 0.001 or less, or of 0.999 or more: rodlift takes the flow as
      that of one phase, whatever the method;
    * a holdup equation of the method that gives more than 1 (slow flows with much
      liquid): rodlift holds the holdup at 1, and fluids goes on with the value;
    * a no-slip holdup of 0.0100 to 0.0101 at a Froude number of about 79, where the
      limits of the transition and of the distributed pattern overlap as published:
      rodlift takes the distributed pattern there, fluids the transition.
    """
    lam = state.no_slip_holdup
    froude = state.vm**2 / (G * state.diameter)
    return (
        0.001 < lam < 0.999
        and max(_horizontal_holdups(lam, froude)) <= 1.0
        and not (0.0100 <= lam <= 0.0102 and 78.0 <= froude <= 81.0)
    )


def _fluids_drop(state: FlowState, **changes: float | bool) -> float:
    """Pressure drop over one metre of pipe by the Beggs & Brill of fluids, Pa."""
    liquid, gas = state.mass_flow_liquid, state.mass_flow_gas
    arguments: dict[str, float | bool] = {
        "m": liquid + gas,
        "x": gas / (liquid + gas),
        "rhol": state.rho_l,
        "rhog": state.rho_g,
        "mul": state.mu_l,
        "mug": state.mu_g,
        "sigma": state.sigma,
        "P": state.pressure,
        "D": state.diameter,
        "angle": math.degrees(state.inclination),
        "roughness": state.roughness,
        "L": 1.0,
    }
    return float(two_phase.Beggs_Brill(**{**arguments, **changes}))


@settings(max_examples=300, deadline=None)
@given(state=horizontal_flows)
@example(state=_example(0.02, 1.0))  # segregated
@example(state=_example(0.1, 0.9))  # transition
@example(state=_example(1.0, 3.0))  # intermittent
@example(state=_example(4.0, 4.0))  # distributed
def test_beggs_brill_gradient_in_a_horizontal_pipe(state: FlowState) -> None:
    # fluids has the method with the revised map of flow patterns and the friction factor of
    # the pipe as it is: rodlift's ``beggs_brill_palmer``, whose two holdup factors of Payne
    # et al. are for inclined pipes only. In a horizontal pipe the two are the same method:
    # the map, the holdup of each pattern and its mix in the transition, the ratio of the
    # two-phase friction factor, Colebrook's equation and the acceleration term.
    assume(_same_rules(state))
    reynolds = state.rho_ns * state.vm * state.diameter / state.mu_ns
    assume(not 2040.0 <= reynolds <= 2100.0)  # laminar up to 2100 in rodlift, to 2040 in fluids
    ours = pressure_gradient(state, method="beggs_brill_palmer")
    assume(not ours.critical_flow)  # rodlift holds the kinetic-energy group at 0.95
    assert ours.total == pytest.approx(_fluids_drop(state), rel=1e-10)


def _fluids_holdup(state: FlowState) -> float:
    """The holdup that fluids uses in an inclined pipe, from two of its pressure drops.

    Its function returns the pressure drop and nothing else. The holdup of the method does
    not depend on the viscosities, and in laminar flow the friction term is proportional
    to them: twice the drop at one viscosity less the drop at twice that viscosity is the
    elevation term ``ρ_s g sin θ``, with ``ρ_s`` the density of the mixture at the holdup.
    """
    viscosity = state.rho_ns * state.vm * state.diameter / 2000.0  # Reynolds 2000, then 1000

    def drop(mu: float) -> float:
        return _fluids_drop(state, mul=mu, mug=mu, roughness=0.0, acceleration=False)

    elevation = 2.0 * drop(viscosity) - drop(2.0 * viscosity)
    rho_s = elevation / (G * math.sin(state.inclination))
    return (rho_s - state.rho_g) / (state.rho_l - state.rho_g)


@settings(max_examples=300, deadline=None)
@given(state=inclined_flows)
@example(state=_example(0.5, 2.0, diameter=0.062, degrees=90.0))  # a vertical well, intermittent
@example(state=_example(0.01, 0.5, diameter=0.15, degrees=30.0))  # uphill, segregated
@example(state=_example(1.0, 3.0, degrees=-50.0))  # downhill: 0.21, and 0.38 if horizontal
def test_beggs_brill_holdup_in_an_inclined_pipe(state: FlowState) -> None:
    # The inclination factor of the method: its constants for each pattern uphill, those of
    # downhill flow, and the mix of two patterns in the transition. rodlift's variant with
    # the revised map multiplies the holdup by 0.924 uphill, where it is not taken below the
    # no-slip holdup, and by 0.685 downhill (Payne et al.); fluids does not. Divided by its
    # factor, the holdup of rodlift is that of the method.
    assume(_same_rules(state))
    with warnings.catch_warnings():
        # In a descent the factor can leave no holdup: rodlift says so, and holds it at zero.
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        ours = pressure_gradient(state, method="beggs_brill_palmer").holdup
    if state.inclination > 0.0:
        assume(state.no_slip_holdup * (1.0 + 1e-9) < ours < 1.0)
        of_the_method = ours / 0.924
    else:
        assume(0.0 < ours < 1.0)
        of_the_method = ours / 0.685
    # Two constants are printed with three and four digits, and rodlift has them as printed:
    # 0.333 for the third of the inclination factor, which moves the holdups compared here
    # by 0.00054 at most, and 1.938 in the liquid velocity number (1.93773 from the units),
    # by 0.00033 at most.
    assert of_the_method == pytest.approx(_fluids_holdup(state), abs=1e-3)
