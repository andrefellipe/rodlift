"""Property-based checks: every stand-alone holdup method returns a physical fraction."""

from __future__ import annotations

import dataclasses
import math

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from rodlift.flow import FlowState
from rodlift.flow.holdup import HOLDUP_METHODS, liquid_holdup


def _log_uniform(lo: float, hi: float) -> st.SearchStrategy[float]:
    return st.floats(math.log(lo), math.log(hi)).map(math.exp)


# Horizontal gas-liquid flow over the range of oil-field pipes and lines.
states = st.builds(
    FlowState,
    vsl=_log_uniform(1e-3, 10.0),
    vsg=_log_uniform(1e-3, 50.0),
    rho_l=st.floats(600.0, 1100.0),
    rho_g=_log_uniform(0.8, 250.0),
    mu_l=_log_uniform(2e-4, 0.5),
    mu_g=_log_uniform(8e-6, 4e-5),
    sigma=_log_uniform(0.005, 0.08),
    diameter=_log_uniform(0.025, 0.3),
    roughness=_log_uniform(1e-6, 1e-3),
    pressure=_log_uniform(2e5, 4e7),
    inclination=st.just(0.0),
)

# Methods documented to return at least the no-slip holdup: Beggs & Brill limits to
# [λ_L, 1]; Hughmark's H_L = 1 - K (1 - λ_L) with 0 < K(Z) < 1 on Z in [1, 100]; the curve
# of an infinite Reynolds number, the lowest of Dukler's chart, is nowhere below λ_L.
AT_LEAST_NO_SLIP = {"beggs_brill", "hughmark", "dukler"}
# Lower limits stated in the docstrings or charts.
LOWER_LIMIT = {"dukler": 0.001, "eaton": 0.0091}


# Chawla's second chart ends at a viscosity ratio μ_L/μ_G of 4000 and ε = 0.5; linear
# extrapolation beyond it would give H_L > 1 for viscous oils (here μ_L/μ_G ≈ 6700),
# so the holdup is capped at 1.
CHAWLA_ABOVE_ONE = FlowState(
    vsl=0.1, vsg=0.01, rho_l=850.0, rho_g=50.0, mu_l=0.1, mu_g=1.5e-5, sigma=0.03,
    diameter=0.1, roughness=4.6e-5, inclination=0.0,
)  # fmt: skip
METHODS = list(HOLDUP_METHODS)


# Over this range the charts of Hughmark, Eaton and Dukler are left at their ends, which
# their holdups say (``tests/flow/test_chart_ends.py``): the fraction is one there too.
# The states also go below the gas velocities of the data of Minami & Brill, which it
# reports.
@pytest.mark.filterwarnings("ignore::rodlift.exceptions.CorrelationRangeWarning")
@pytest.mark.parametrize("method", METHODS)
@settings(max_examples=60, deadline=None)
@given(state=states)
@example(state=CHAWLA_ABOVE_ONE)
def test_holdup_is_a_volume_fraction(method: str, state: FlowState) -> None:
    hl = liquid_holdup(state, method=method)  # type: ignore[arg-type]
    assert math.isfinite(hl)
    assert 0.0 < hl <= 1.0
    if method in AT_LEAST_NO_SLIP:
        assert hl >= state.no_slip_holdup * (1.0 - 1e-12)
    if method in LOWER_LIMIT:
        assert hl >= LOWER_LIMIT[method] * (1.0 - 1e-12)


@pytest.mark.parametrize("method", HOLDUP_METHODS)
@given(state=states)
@settings(max_examples=10, deadline=None)
def test_single_phase_limits(method: str, state: FlowState) -> None:
    liquid = dataclasses.replace(state, vsg=0.0)
    gas = dataclasses.replace(state, vsl=0.0)
    assert liquid_holdup(liquid, method=method) == 1.0  # type: ignore[arg-type]
    assert liquid_holdup(gas, method=method) == 0.0  # type: ignore[arg-type]
