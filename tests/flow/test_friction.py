"""Single-phase friction factors: scalar and array input, and their invariants."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rodlift.flow.friction import (
    fanning_friction_factor,
    moody_friction_factor,
    smooth_pipe_fanning,
)


def _log_uniform(lo: float, hi: float) -> st.SearchStrategy[float]:
    return st.floats(math.log(lo), math.log(hi)).map(math.exp)


REYNOLDS = np.array([50.0, 2000.0, 2100.0, 2200.0, 2300.0, 2400.0, 1e4, 1e5, 1e6, 1e8])
ROUGHNESS = np.array([0.0, 1e-5, 1e-3, 0.02, 0.0499, 0.05, 0.08])


FRICTION: dict[str, Callable[[Any, Any], Any]] = {
    "moody": moody_friction_factor,
    "fanning": fanning_friction_factor,
    "smooth": lambda re, _ed: smooth_pipe_fanning(re),
}


@pytest.mark.parametrize("name", FRICTION)
def test_array_matches_scalar(name: str) -> None:
    fn = FRICTION[name]
    re, ed = np.meshgrid(REYNOLDS, ROUGHNESS)
    out = fn(re, ed)
    expected = [fn(float(r), float(e)) for r, e in zip(re.ravel(), ed.ravel(), strict=True)]
    assert isinstance(out, np.ndarray)
    assert out.shape == re.shape
    np.testing.assert_allclose(out.ravel(), expected, rtol=1e-13, atol=0.0)


def test_scalar_input_returns_float_and_lists_broadcast() -> None:
    assert type(moody_friction_factor(1e5, 1e-4)) is float
    assert type(fanning_friction_factor(np.float64(1e5))) is float
    # An array of no dimensions is a number at run time, whatever its type says.
    of_no_dimensions: object = smooth_pipe_fanning(np.array(1e5))
    assert type(of_no_dimensions) is float
    out = fanning_friction_factor([1e4, 1e5], 1e-4)
    assert isinstance(out, np.ndarray)
    assert out.shape == (2,)


@pytest.mark.parametrize(
    "call",
    [
        lambda: moody_friction_factor([1e4, 0.0]),
        lambda: fanning_friction_factor([1e4, -1.0]),
        lambda: smooth_pipe_fanning([1e4, 0.0]),
        lambda: moody_friction_factor([1e4, 1e5], [0.0, -1e-3]),
    ],
)
def test_invalid_array_input_rejected(call: Callable[[], object]) -> None:
    with pytest.raises(ValueError, match="must be"):
        call()


def test_laminar_limits_differ() -> None:
    re = 2200.0  # between the two default limits
    assert fanning_friction_factor(re) == 16.0 / re
    assert moody_friction_factor(re) != 64.0 / re
    assert moody_friction_factor(re, laminar_limit=2300.0) == 4.0 * fanning_friction_factor(re)


@settings(max_examples=100, deadline=None)
@given(st.lists(_log_uniform(1.0, 2300.0).map(lambda r: min(r, 2300.0)), min_size=1, max_size=20))
def test_laminar_flow_is_16_over_re(reynolds: list[float]) -> None:
    re = np.array(reynolds)
    np.testing.assert_allclose(fanning_friction_factor(re, 1e-3), 16.0 / re, rtol=1e-15)
    np.testing.assert_allclose(smooth_pipe_fanning(re), 16.0 / re, rtol=1e-15)


@settings(max_examples=100, deadline=None)
@given(
    st.lists(_log_uniform(2400.0, 1e8), min_size=2, max_size=30),
    st.one_of(st.just(0.0), _log_uniform(1e-7, 0.1)),
)
def test_turbulent_fanning_decreases_with_reynolds(reynolds: list[float], ed: float) -> None:
    re = np.sort(np.array(reynolds))
    for f in (fanning_friction_factor(re, ed), smooth_pipe_fanning(re)):
        assert isinstance(f, np.ndarray)
        assert np.all(f > 0.0)
        assert np.all(np.diff(f) <= 1e-12 * f[:-1])


@settings(max_examples=100, deadline=None)
@given(
    st.lists(_log_uniform(2301.0, 1e8), min_size=1, max_size=20),
    st.one_of(st.just(0.0), _log_uniform(1e-7, 0.1)),
)
def test_moody_is_four_times_fanning_above_the_laminar_limit(
    reynolds: list[float], ed: float
) -> None:
    re = np.array(reynolds)
    np.testing.assert_array_equal(
        moody_friction_factor(re, ed), 4.0 * fanning_friction_factor(re, ed)
    )


def test_colebrook_reports_non_convergence(monkeypatch: pytest.MonkeyPatch) -> None:
    import rodlift.flow.friction as fr  # noqa: PLC0415
    from rodlift.exceptions import ConvergenceWarning  # noqa: PLC0415

    monkeypatch.setattr(fr, "_MAX_ITERATIONS", 1)
    with pytest.warns(ConvergenceWarning):
        fr._colebrook_array(np.array([1e5, 1e6]), np.array([1e-4, 1e-3]))
    with pytest.warns(ConvergenceWarning):
        fr._colebrook(1e5, 1e-4)
