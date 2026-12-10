"""Property-based checks: every correlation gives a physical answer over a wide range."""

from __future__ import annotations

import math
import warnings

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rodlift.exceptions import CorrelationDomainError, RodliftWarning
from rodlift.flow import FlowState, available_correlations, get_correlation


def _log_uniform(lo: float, hi: float) -> st.SearchStrategy[float]:
    return st.floats(math.log(lo), math.log(hi)).map(math.exp)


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
    inclination=st.floats(-math.pi / 2, math.pi / 2),
    gas_liquid_ratio=_log_uniform(1.0, 1e4),
    # What the method of Olujić needs for the speed of sound in the gas.
    temperature=st.floats(270.0, 420.0),
    z=st.floats(0.6, 1.1),
    gas_sg=st.floats(0.55, 1.3),
)


@pytest.mark.parametrize("method", available_correlations())
@settings(max_examples=60, deadline=None)
@given(state=states)
def test_correlation_is_finite_and_physical(method: str, state: FlowState) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        try:
            r = get_correlation(method)(state)
        except CorrelationDomainError:
            return  # documented: outside the method's domain
    assert all(math.isfinite(v) for v in (r.friction, r.elevation, r.acceleration))
    assert 0.0 <= r.holdup <= 1.0
    assert r.friction >= 0.0  # the flow is in the direction of the pipe
