"""Pipe inclinations of each correlation, and the warning outside them (#72).

The ranges are those of ``rodlift.flow.correlation_limits``. They follow what Brill &
Beggs (1991) report of the methods: none of the methods made for upward flow in wells
can be used for downward flow (p. 3-80); the vertical methods are taken to directional
wells on the assumption that the holdup does not depend on the inclination (p. 5-3);
and the horizontal methods are used for pipelines that depart little from the
horizontal, with no pressure recovered in the descending sections (p. 5-12).
"""

from __future__ import annotations

import math
import warnings

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rodlift.exceptions import CorrelationRangeWarning, InvalidInputError
from rodlift.flow import (
    CorrelationLimits,
    FlowState,
    available_correlations,
    correlation_limits,
    get_correlation,
    pressure_gradient,
)

OUTSIDE = "outside its range of pipe inclinations"

# method: (lowest, highest) inclination in degrees from the horizontal, with the flow.
RANGES: dict[str, tuple[float, float]] = {
    "poettmann_carpenter": (45.0, 90.0),
    "baxendell_thomas": (45.0, 90.0),
    "fancher_brown": (45.0, 90.0),
    "hagedorn_brown": (45.0, 90.0),
    "hagedorn_brown_modified": (45.0, 90.0),
    "beggs_brill": (-90.0, 90.0),
    "beggs_brill_palmer": (-90.0, 90.0),
    "orkiszewski": (45.0, 90.0),
    "orkiszewski_modified": (45.0, 90.0),
    "duns_ros": (45.0, 90.0),
    "chierici": (45.0, 90.0),
    "aziz_govier_fogarasi": (45.0, 90.0),
    "pearson": (0.0, 90.0),
    "mukherjee_brill": (-90.0, 90.0),
    "hasan_kabir": (45.0, 90.0),
    "dukler": (0.0, 45.0),
    "dukler_eaton": (0.0, 45.0),
    "dukler_hughmark": (0.0, 45.0),
    "dukler_minami": (0.0, 45.0),
    "eaton": (0.0, 45.0),
    "lockhart_martinelli": (0.0, 45.0),
    "olujic": (0.0, 45.0),
    "guzhov": (0.0, 9.0),
    "yocum": (0.0, 45.0),
    "oliemans": (0.0, 45.0),
}
LIMITED = sorted(name for name, (low, high) in RANGES.items() if (low, high) != (-90.0, 90.0))


def _state(degrees: float, *, vsl: float = 1.0, vsg: float = 1.0) -> FlowState:
    """Oil and gas in a 62 mm pipe at 5 MPa, half of each by volume."""
    return FlowState(
        vsl=vsl,
        vsg=vsg,
        rho_l=850.0,
        rho_g=40.0,
        mu_l=2e-3,
        mu_g=1.5e-5,
        sigma=0.025,
        diameter=0.062,
        roughness=4.572e-5,
        inclination=math.radians(degrees),
        pressure=5.0e6,
        temperature=330.0,
        gas_sg=0.7,
        z=0.9,
        gas_liquid_ratio=100.0,
        liquid_sg_standard=0.85,
    )


def _said(state: FlowState, method: str) -> list[str]:
    """What ``pressure_gradient`` says of the inclination (other warnings left out)."""
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        pressure_gradient(state, method=method)
    return [str(w.message) for w in record if OUTSIDE in str(w.message)]


def test_every_correlation_has_its_range() -> None:
    assert set(RANGES) == set(available_correlations())
    for name in available_correlations():
        limits = correlation_limits(name)
        assert isinstance(limits, CorrelationLimits)
        low, high = (math.degrees(angle) for angle in limits.inclination)
        assert (low, high) == pytest.approx(RANGES[name], abs=1e-9), name
        assert -90.0 <= low <= high <= 90.0
        assert limits.developed_for


def test_unknown_correlation_has_no_limits() -> None:
    with pytest.raises(InvalidInputError, match="unknown correlation 'beggs'; valid: "):
        correlation_limits("beggs")


def test_the_ends_of_a_range_are_inside_it() -> None:
    wells = correlation_limits("hagedorn_brown")
    assert wells.covers_inclination(math.pi / 2)
    assert wells.covers_inclination(math.pi / 4)
    assert wells.covers_inclination(math.radians(45.0))  # not lost to rounding
    assert not wells.covers_inclination(math.radians(44.9))
    assert not wells.covers_inclination(0.0)
    assert not wells.covers_inclination(-math.pi / 2)
    lines = correlation_limits("dukler")
    assert lines.covers_inclination(0.0)
    assert lines.covers_inclination(math.radians(45.0))
    assert not lines.covers_inclination(math.radians(-0.1))
    assert not lines.covers_inclination(math.pi / 2)
    assert correlation_limits("guzhov").covers_inclination(math.radians(9.0))
    assert not correlation_limits("guzhov").covers_inclination(math.radians(9.5))
    for name in ("beggs_brill", "beggs_brill_palmer", "mukherjee_brill"):
        assert correlation_limits(name).covers_inclination(-math.pi / 2)


@given(method=st.sampled_from(sorted(RANGES)), where=st.floats(0.0, 1.0))
@settings(max_examples=200, deadline=None)
def test_inside_its_range_a_method_says_nothing(method: str, where: float) -> None:
    low, high = RANGES[method]
    assert _said(_state(low + where * (high - low)), method) == []


@pytest.mark.parametrize("method", LIMITED)
def test_outside_its_range_a_method_says_so_in_one_text(method: str) -> None:
    """Below and above the range, the same words: a traverse can say them once."""
    low, high = RANGES[method]
    outside = [angle for angle in (-90.0, -30.0, low - 0.5, high + 0.5, 90.0)
               if not low <= angle <= high and -90.0 <= angle <= 90.0]  # fmt: skip
    assert len(outside) >= 2
    texts = {text for angle in outside for text in _said(_state(angle), method)}
    assert len(texts) == 1
    (text,) = texts
    limits = correlation_limits(method)
    assert text == (
        f"{method} was developed for {limits.developed_for} and is used here {OUTSIDE}, "
        f"{low:g}° to {high:g}° from the horizontal in the direction of flow"
    )
    for angle in outside:
        # Whatever else the method says of this flow (the holdup of hagedorn_brown here
        # is below the no-slip one), it says this once, at the line of the caller.
        with warnings.catch_warnings(record=True) as record:
            warnings.simplefilter("always")
            pressure_gradient(_state(angle), method=method)
        (about_the_inclination,) = [w for w in record if OUTSIDE in str(w.message)]
        assert about_the_inclination.category is CorrelationRangeWarning
        assert about_the_inclination.filename == __file__


@pytest.mark.parametrize("method", ["hagedorn_brown", "duns_ros", "dukler", "eaton"])
def test_single_phase_flow_says_nothing(method: str) -> None:
    """Liquid alone, or nearly: the gradient is not that of the method."""
    for vsg in (0.0, 0.0005):
        assert _said(_state(-90.0, vsg=vsg), method) == []
    assert _said(_state(-90.0, vsl=0.0005), method) == []


@pytest.mark.parametrize("method", LIMITED)
def test_the_correlation_itself_computes_without_a_word(method: str) -> None:
    """The functions of the registry are the methods; the range is said by the callers."""
    state = _state(-90.0 if RANGES[method][0] >= 0.0 else 0.0)
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        direct = get_correlation(method)(state)
    assert not [w for w in record if OUTSIDE in str(w.message)]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        assert pressure_gradient(state, method=method) == direct
