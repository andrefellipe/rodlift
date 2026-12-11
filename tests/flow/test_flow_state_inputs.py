"""What a ``FlowState`` takes: the oil-water split, the flow area, the two ends and the
vertical angle (#296)."""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Iterator
from typing import Any

import numpy as np
import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from rodlift._validate import ANGLE_SLACK
from rodlift.exceptions import InvalidInputError
from rodlift.flow import (
    FlowState,
    GradientResult,
    available_correlations,
    correlation_limits,
    get_correlation,
    pressure_gradient,
    register_correlation,
    unregister_correlation,
)
from rodlift.traverse import PipeSection

STATE: dict[str, Any] = {
    "vsl": 1.0, "vsg": 2.0, "rho_l": 950.0, "rho_g": 60.0, "mu_l": 2e-3, "mu_g": 1.5e-5,
    "sigma": 0.03, "diameter": 0.0762, "pressure": 8e6,
}  # fmt: skip
LEVEL: dict[str, Any] = {**STATE, "inclination": 0.0, "gas_liquid_ratio": 100.0}
# π/2 rounded through single precision, 4.4e-8 rad above π/2.
SINGLE = float(np.float32(math.pi / 2))


# --------------------------------------------------------------------------- #
# The oil-water split
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("name", ["orkiszewski", "orkiszewski_modified"])
def test_a_correlation_reads_the_split_given(name: str) -> None:
    """A liquid that is 70 % water is read as such, not as oil (#296)."""
    method = get_correlation(name)
    split = method(FlowState(vso=0.3, vsw=0.7, **STATE)).total
    oil = method(FlowState(**STATE)).total
    assert split < 0.97 * oil  # water-continuous: less gradient than oil-continuous
    assert method(FlowState(vso=0.7, vsw=0.3, **STATE)).total == oil


@pytest.mark.parametrize("given_alone", [{"vsw": 0.7}, {"vso": 0.3}])
def test_one_velocity_alone_is_refused_before_a_correlation(given_alone: dict[str, Any]) -> None:
    with pytest.raises(InvalidInputError, match="vso and vsw are given together"):
        get_correlation("orkiszewski")(FlowState(**given_alone, **STATE))


# --------------------------------------------------------------------------- #
# The flow area
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("area", [0.0, -1.0, -0.0, math.nan, math.inf, -math.inf])
def test_a_flow_area_that_is_not_positive_and_finite_is_refused(area: float) -> None:
    """0 raised ZeroDivisionError or ValueError, NaN gave NaN, -1 a number (#296)."""
    with pytest.raises(InvalidInputError, match="flow_area must be positive and finite"):
        FlowState(flow_area=area, **LEVEL)


@pytest.mark.parametrize("name", ["eaton", "oliemans", "baxendell_thomas", "dukler"])
def test_a_positive_flow_area_is_taken(name: str) -> None:
    """The area of an annulus (tubing of 76.2 mm about a rod of 22.2 mm), at the
    steepest inclination of the method."""
    area = math.pi / 4 * (0.0762**2 - 0.0222**2)
    steepest = correlation_limits(name).inclination[1]
    state = FlowState(
        flow_area=area, **{**LEVEL, "diameter": 0.0762 - 0.0222, "inclination": steepest}
    )
    assert state.area == area
    assert math.isfinite(get_correlation(name)(state).total)


# --------------------------------------------------------------------------- #
# The two ends of a segment
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("end", ["upstream", "downstream"])
@pytest.mark.parametrize(
    "value",
    ["x", 1.0, {"pressure": 7e6}, PipeSection(length=1.0, diameter=0.0762, inclination=0.0)],
)
def test_an_end_that_is_not_a_flow_state_is_refused(end: str, value: object) -> None:
    ends: dict[str, Any] = {end: value}
    with pytest.raises(InvalidInputError, match=f"{end} must be a FlowState"):
        FlowState(**ends, segment_length=10.0, **LEVEL)


@pytest.mark.parametrize("end", ["upstream", "downstream"])
def test_an_end_that_is_a_flow_state_is_taken(end: str) -> None:
    other = FlowState(**{**LEVEL, "pressure": 7.9e6, "vsg": 2.02})
    ends: dict[str, Any] = {end: other}
    state = FlowState(**ends, segment_length=10.0, **LEVEL)
    assert getattr(state, end) is other
    assert math.isfinite(get_correlation("dukler")(state).acceleration)


# --------------------------------------------------------------------------- #
# A vertical angle
# --------------------------------------------------------------------------- #
def beggs_brill_again(state: FlowState) -> GradientResult:
    """Beggs & Brill, as a function of the user's: the package's own has its name."""
    return get_correlation("beggs_brill")(state)


@pytest.fixture
def any_inclination() -> Iterator[str]:
    """A correlation of the user's, made for every inclination, for the test only."""
    name = "made_for_any_inclination"
    register_correlation(
        name,
        beggs_brill_again,
        inclination=(-math.pi / 2, math.pi / 2),
        developed_for="flow at any inclination",
    )
    yield name
    unregister_correlation(name)


@pytest.mark.parametrize("sign", [1.0, -1.0])
def test_a_vertical_angle_through_single_precision_is_vertical_everywhere(sign: float) -> None:
    """``FlowState`` took it, ``PipeSection`` refused it, and a method made for every
    inclination said it was outside its range (#296). Warnings are errors here."""
    angle = sign * SINGLE
    assert abs(angle) > math.pi / 2
    PipeSection(length=100.0, diameter=0.0762, inclination=angle)
    state = FlowState(inclination=angle, **STATE)
    vertical = FlowState(inclination=sign * math.pi / 2, **STATE)
    for name in ("beggs_brill", "beggs_brill_palmer", "mukherjee_brill"):
        got = pressure_gradient(state, method=name).total
        assert got == pytest.approx(pressure_gradient(vertical, method=name).total, rel=1e-6)


@pytest.mark.parametrize("name", available_correlations())
def test_every_range_takes_its_ends_through_single_precision(name: str) -> None:
    for end in correlation_limits(name).inclination:
        assert correlation_limits(name).covers_inclination(float(np.float32(end)))


@given(beyond=st.floats(-4 * ANGLE_SLACK, 4 * ANGLE_SLACK), sign=st.sampled_from([1.0, -1.0]))
@example(beyond=ANGLE_SLACK, sign=1.0)
@example(beyond=ANGLE_SLACK * 1.0001, sign=-1.0)
@example(beyond=SINGLE - math.pi / 2, sign=-1.0)
def test_the_three_places_agree_on_a_vertical_angle(beyond: float, sign: float) -> None:
    """An angle near ±π/2 is taken by ``FlowState``, ``PipeSection`` and
    ``register_correlation`` alike, and is inside the range of a method made for every
    inclination, or refused by all and outside it (#296)."""
    angle = sign * (math.pi / 2 + beyond)
    takes = []
    for build in (
        lambda: FlowState(inclination=angle, **STATE),
        lambda: PipeSection(length=100.0, diameter=0.0762, inclination=angle),
        lambda: register_correlation(
            "near_vertical",
            beggs_brill_again,
            inclination=(min(0.0, angle), max(0.0, angle)),
            developed_for="a test",
            replace=True,
        ),
    ):
        try:
            build()
        except InvalidInputError:
            takes.append(False)
        else:
            takes.append(True)
    if takes[2]:
        unregister_correlation("near_vertical")
    covered = correlation_limits("beggs_brill").covers_inclination(angle)
    assert takes == [covered] * 3
    assert covered == (abs(angle) <= math.pi / 2 + ANGLE_SLACK)


def test_a_range_of_every_inclination_covers_a_rounded_vertical(any_inclination: str) -> None:
    limits = correlation_limits(any_inclination)
    assert limits.covers_inclination(SINGLE)
    assert limits.covers_inclination(-SINGLE)
    assert not limits.covers_inclination(math.pi / 2 + 2 * ANGLE_SLACK)


@pytest.mark.parametrize("angle", [math.nan, math.inf, -math.inf, math.pi / 2 + 2e-6, -2.0])
def test_an_angle_beyond_the_vertical_is_refused_alike(angle: float) -> None:
    with pytest.raises(InvalidInputError, match="inclination must be within"):
        FlowState(inclination=angle, **STATE)
    with pytest.raises(InvalidInputError, match="inclination must be"):
        PipeSection(length=100.0, diameter=0.0762, inclination=angle)


def test_a_state_and_its_replacement_are_checked_alike() -> None:
    """``dataclasses.replace`` builds a new state, which is checked as one built anew."""
    state = FlowState(vso=0.3, vsw=0.7, **STATE)
    with pytest.raises(InvalidInputError, match="given together"):
        dataclasses.replace(state, vso=None)
    with pytest.raises(InvalidInputError, match="flow_area"):
        dataclasses.replace(state, flow_area=0.0)
