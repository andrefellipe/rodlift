"""The count of segments, the distances of a temperature profile, the water cut of a
state, and what the two searches of an operating point are given (#306)."""

from __future__ import annotations

import itertools
import math
from typing import Any

import numpy as np
import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from rodlift import units
from rodlift.exceptions import CorrelationRangeWarning, InvalidInputError
from rodlift.inflow import LinearIPR, VogelIPR
from rodlift.nodal import operating_point, rod_pump_operating_point, tubing_outflow
from rodlift.pvt import BlackOil
from rodlift.rodpump import Pump, PumpingUnit, RodSection, RodString, Tubing
from rodlift.traverse import (
    Pipe,
    PipeSection,
    Rates,
    TemperatureProfile,
    flow_state,
    pressure_traverse,
)
from rodlift.traverse.march import _segment_counts

IN, PSI, BPD = units.INCH, units.PSI, units.BBL_PER_DAY
FLUID = BlackOil(api=32.0, gas_sg=0.75, gor=60.0, water_cut=0.5)


def _pipe(*lengths: float) -> Pipe:
    return Pipe(
        tuple(
            PipeSection(length=length, inclination=math.pi / 2, diameter=0.062)
            for length in lengths
        )
    )


# --------------------------------------------------------------------------- #
# Segments
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("lengths", "segments", "counts"),
    [
        ((500.0, 500.0), 5, [3, 2]),  # a tie goes to the section nearer the inlet
        ((500.0, 500.0), 7, [4, 3]),
        ((300.0, 300.0, 300.0), 40, [14, 13, 13]),
        ((1.0, 1999.0), 2, [1, 1]),
        ((1.0, 1.0, 1998.0), 3, [1, 1, 1]),
        ((100.0, 900.0), 10, [1, 9]),
        ((0.1, 0.1, 999.8), 4, [1, 1, 2]),
        ((1000.0,), 7, [7]),
    ],
)
def test_the_segments_are_shared_by_the_largest_remainders(
    lengths: tuple[float, ...], segments: int, counts: list[int]
) -> None:
    """The first four of the issue gave 4, 8, 39 and 3 segments (#306)."""
    assert _segment_counts(lengths, segments) == counts


@given(
    lengths=st.lists(st.floats(0.01, 5000.0), min_size=1, max_size=8),
    extra=st.integers(0, 300),
)
@example(lengths=[1.0, 1.0, 1.0], extra=0)
@example(lengths=[1.0, 1e-2, 5000.0, 1e-2], extra=1)
@example(  # lengths an ulp apart: the shorter took the tie when the shares were rounded
    lengths=[2203.9439685112984, 4999.999999999999, 5000.0, 5000.0, 1840.4113646245094],
    extra=172,
)
def test_a_count_of_segments_is_kept(lengths: list[float], extra: int) -> None:
    """Exactly ``segments``, at least one in each section, a longer section never fewer
    than a shorter one; and where every share is at least one, the floor or the
    ceiling of the share."""
    segments = len(lengths) + extra
    counts = _segment_counts(lengths, segments)
    assert sum(counts) == segments
    assert min(counts) >= 1
    for i, j in itertools.combinations(range(len(lengths)), 2):
        longer, shorter = (i, j) if lengths[i] >= lengths[j] else (j, i)
        if lengths[longer] > lengths[shorter]:
            assert counts[longer] >= counts[shorter]
    total = sum(lengths)
    shares = [segments * length / total for length in lengths]
    if min(shares) >= 1.0:
        for count, share in zip(counts, shares, strict=True):
            assert math.floor(share) - 1e-9 <= count <= math.ceil(share) + 1e-9


@pytest.mark.parametrize(
    ("lengths", "segments"), [((500.0, 500.0), 5), ((300.0, 300.0, 300.0), 40), ((1.0, 1999.0), 2)]
)
def test_a_traverse_has_the_segments_asked_for(lengths: tuple[float, ...], segments: int) -> None:
    pipe = _pipe(*lengths)
    result = pressure_traverse(
        pipe, FLUID, liquid_rate=100 * BPD, pressure=1.5e6, start="outlet", segments=segments,
        inlet_temperature=350.0, outlet_temperature=300.0,
    )  # fmt: skip
    assert len(result.distance) == segments + 1
    steps = np.diff(result.distance)
    start = 0.0
    for length, count in zip(lengths, _segment_counts(lengths, segments), strict=True):
        inside = (result.distance[:-1] >= start - 1e-9) & (result.distance[:-1] < start + length)
        assert np.count_nonzero(inside) == count
        assert np.allclose(steps[inside], length / count, rtol=1e-12)
        start += length


@pytest.mark.parametrize(("lengths", "segments"), [((1.0, 1999.0), 1), ((100.0,) * 4, 2)])
def test_fewer_segments_than_sections_are_refused(
    lengths: tuple[float, ...], segments: int
) -> None:
    pipe = _pipe(*lengths)
    text = f"segments must be at least the number of sections of the pipe, {len(lengths)}"
    with pytest.raises(InvalidInputError, match=text):
        pressure_traverse(
            pipe, FLUID, liquid_rate=1e-3, pressure=1.5e6, segments=segments,
            inlet_temperature=350.0, outlet_temperature=300.0,
        )  # fmt: skip
    with pytest.raises(InvalidInputError, match=text):  # at once, not at the first rate
        tubing_outflow(
            pipe, FLUID, wellhead_pressure=1e6, bottomhole_temperature=350.0,
            surface_temperature=300.0, segments=segments,
        )  # fmt: skip


# --------------------------------------------------------------------------- #
# A temperature profile
# --------------------------------------------------------------------------- #
WELL = Pipe(
    (
        PipeSection(length=1500.0, inclination=math.radians(30.0), diameter=0.062),
        PipeSection(length=1000.0, inclination=math.pi / 2, diameter=0.062),
    )
)
PROFILES = {
    "linear": TemperatureProfile(
        inlet_temperature=350.0, outlet_temperature=300.0, length=1000.0, rise=1000.0
    ),
    "relaxed": TemperatureProfile.for_pipe(
        WELL, inlet_temperature=353.15, outlet_temperature=303.15, relaxation_distance=300.0
    ),
    "relaxed by section": TemperatureProfile.for_pipe(
        WELL,
        inlet_temperature=353.15,
        outlet_temperature=303.15,
        relaxation_distance=(200.0, 900.0),
    ),
}


@pytest.mark.parametrize("name", PROFILES)
@pytest.mark.parametrize("beyond", [-1.0, 1e-6, math.nan, math.inf, -math.inf])
def test_a_distance_off_the_pipe_is_refused(name: str, beyond: float) -> None:
    """−500 m gave 375 K, 5,000 m 100 K, NaN NaN and infinity −inf (#306)."""
    profile = PROFILES[name]
    distance = profile.length * (1.0 + beyond) if beyond > 0.0 else beyond
    for function in (profile, profile.surrounding):
        with pytest.raises(InvalidInputError, match="distance must be on the pipe, from 0 to"):
            function(distance)
        with pytest.raises(InvalidInputError, match="distance must be on the pipe"):
            function(np.array([0.0, distance, 10.0]))


@pytest.mark.parametrize("name", PROFILES)
def test_the_ends_of_the_pipe_are_on_it(name: str) -> None:
    profile = PROFILES[name]
    assert profile.surrounding(0.0) == profile.inlet_temperature
    assert profile.surrounding(profile.length) == profile.outlet_temperature
    assert profile(profile.length * (1.0 + 1e-12)) == pytest.approx(profile(profile.length))


@pytest.mark.parametrize("name", PROFILES)
@given(fractions=st.lists(st.floats(0.0, 1.0), min_size=1, max_size=40))
def test_an_array_of_distances_is_each_distance(name: str, fractions: list[float]) -> None:
    """An array raised TypeError (#306); each element is the value at that distance."""
    profile = PROFILES[name]
    distances = np.array(fractions) * profile.length
    for function in (profile, profile.surrounding):
        values = function(distances)
        assert isinstance(values, np.ndarray)
        assert values.shape == distances.shape
        one_by_one = np.array([function(float(d)) for d in distances])
        np.testing.assert_allclose(values, one_by_one, rtol=1e-14, atol=0.0)


def test_the_shapes_of_distances() -> None:
    profile = PROFILES["relaxed"]
    for one in (np.array(100.0), np.float32(100.0), 100):
        value: object = profile(one)
        assert type(value) is float
    grid = np.linspace(0.0, profile.length, 12).reshape(3, 4)
    assert profile(grid).shape == (3, 4)
    assert profile([0.0, 500.0]).shape == (2,)
    assert profile(np.array([])).shape == (0,)
    with pytest.raises(InvalidInputError, match="distance must be a number or an array"):
        profile("500")


# --------------------------------------------------------------------------- #
# The water cut of a state
# --------------------------------------------------------------------------- #
SECTION = PipeSection(length=1000.0, inclination=math.pi / 2, diameter=0.062)


@pytest.mark.parametrize(("of_rates", "of_fluid"), [(0.8, 0.2), (0.2, 0.8), (0.0, 0.5), (0.5, 1.0)])
def test_rates_of_another_water_cut_are_refused(of_rates: float, of_fluid: float) -> None:
    """The state took its velocities from the rates and its gas-liquid ratio and liquid
    gravity from the fluid (#306)."""
    fluid = BlackOil(api=32.0, gas_sg=0.75, gor=100.0, water_cut=of_fluid)
    rates = Rates.from_liquid(100 * BPD, of_rates)
    with pytest.raises(
        InvalidInputError,
        match=rf"the rates have a water cut of {of_rates!r} and the fluid one of {of_fluid!r}",
    ):
        flow_state(fluid, fluid.properties(5e6, 330.0), rates, SECTION, 5e6, 330.0)


@given(water_cut=st.floats(0.0, 1.0), liquid_rate=st.floats(1e-9, 1.0))
@example(water_cut=0.3, liquid_rate=1e-3)
@example(water_cut=1.0, liquid_rate=1e-9)
def test_rates_of_the_fluid_are_taken(water_cut: float, liquid_rate: float) -> None:
    """Rates made from the water cut of the fluid, and the same rates written out."""
    fluid = BlackOil(api=32.0, gas_sg=0.75, gor=100.0, water_cut=water_cut)
    properties = fluid.properties(5e6, 330.0)
    rates = Rates.from_liquid(liquid_rate, fluid.water_cut)
    state = flow_state(fluid, properties, rates, SECTION, 5e6, 330.0)
    assert state.gas_liquid_ratio == fluid.gor * (1.0 - water_cut)
    written = Rates(oil=liquid_rate - liquid_rate * water_cut, water=liquid_rate * water_cut)
    assert flow_state(fluid, properties, written, SECTION, 5e6, 330.0).vsw == pytest.approx(
        state.vsw, rel=1e-12, abs=0.0
    )


# --------------------------------------------------------------------------- #
# Operating points
# --------------------------------------------------------------------------- #
INFLOW = LinearIPR.from_test(20e6, 100 / 86400, pressure=12e6)


def outflow(q: float) -> float:
    return 6e6 + 2e9 * q


class WithoutPressure:
    """An inflow curve with no ``pressure`` method."""

    reservoir_pressure = 20e6
    max_rate = 1e-3

    def rate(self, pressure: float) -> float:
        return self.max_rate * (1.0 - pressure / self.reservoir_pressure)


@pytest.mark.parametrize(
    ("inflow", "lacking"),
    [
        (1.0, "float has no rate and no pressure and no max_rate and no reservoir_pressure"),
        (None, "NoneType has no rate and no pressure"),
        (WithoutPressure(), "WithoutPressure has no pressure$"),
    ],
)
def test_an_inflow_curve_that_is_not_one_is_refused(inflow: Any, lacking: str) -> None:
    """A number or None raised AttributeError (#306)."""
    with pytest.raises(InvalidInputError, match=rf"^inflow must be .*; {lacking}"):
        operating_point(inflow, outflow)
    with pytest.raises(InvalidInputError, match=rf"^inflow must be .*; {lacking}"):
        rod_pump_operating_point(inflow, *WELL_PARTS, **CONDITIONS)


@pytest.mark.parametrize("curve", [1.0, None, "tubing"])
def test_an_outflow_curve_that_cannot_be_called_is_refused(curve: Any) -> None:
    """A number raised TypeError (#306)."""
    with pytest.raises(InvalidInputError, match=r"^outflow must be a function of the rate"):
        operating_point(INFLOW, curve)
    assert operating_point(INFLOW, outflow).ok


RODS = RodString(
    (RodSection(length=480.0, diameter=0.875 * IN), RodSection(length=720.0, diameter=0.75 * IN)),
    polished_rod_diameter=1.25 * IN,
)
TUBING = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True)
UNIT = PumpingUnit(
    geometry="class_i", a=111 * IN, c=96.05 * IN, p=114 * IN, r=37 * IN, k=151.34 * IN,
    i=96 * IN, strokes_per_minute=10.0,
)  # fmt: skip
WELL_PARTS = (RODS, TUBING, Pump(plunger_diameter=2.75 * IN, dead_space=0.5), UNIT, FLUID)
CONDITIONS: dict[str, Any] = {
    "wellhead_pressure": 100 * PSI,
    "pump_temperature": 330.0,
    "surface_temperature": 300.0,
    "damping_viscosity": 0.005,
    "points_per_cycle": 60,
}


@pytest.mark.parametrize("tolerance", [0.0, -1.0, math.nan, math.inf])
def test_a_tolerance_that_is_not_positive_and_finite_is_refused(tolerance: float) -> None:
    """0, −1 and NaN searched to the end for nothing; infinity took any rate (#306)."""
    ipr = VogelIPR.from_test(1500 * PSI, 150 * BPD, pressure=800 * PSI)
    with pytest.raises(InvalidInputError, match="tolerance must be"):
        rod_pump_operating_point(ipr, *WELL_PARTS, tolerance=tolerance, **CONDITIONS)


# Nearly without gas, so that the pump draws the intake down; outside the data of the
# compressibility of Vazquez & Beggs, which says so.
GAS_POOR = BlackOil(api=32.0, gas_sg=0.75, gor=1.0, water_cut=0.5)


@pytest.mark.parametrize("minimum", [units.P_STANDARD, 0.2e6, 0.1e6])
def test_a_pump_below_the_perforations_starts_where_the_bottom_is_at_zero(
    minimum: float,
) -> None:
    """With the pump 0.2 MPa below the perforations the default minimum gave a
    bottomhole pressure of −98,675 Pa and an error about it (#306). A pump that can
    lift more than the reservoir supplies is pumped off there, at the open flow."""
    ipr = VogelIPR.from_test(1500 * PSI, 5 * BPD, pressure=800 * PSI)
    with pytest.warns(CorrelationRangeWarning, match="Vazquez-Beggs oil compressibility"):
        point = rod_pump_operating_point(
            ipr, *WELL_PARTS[:-1], GAS_POOR, pressure_below_pump=-0.2e6,
            minimum_intake_pressure=minimum, **CONDITIONS,
        )  # fmt: skip
    assert point.status == "pumped_off"
    assert point.intake_pressure == 0.2e6
    assert point.bottomhole_pressure == 0.0
    assert point.rate == ipr.max_rate


def test_a_minimum_above_the_zero_of_the_bottom_is_kept() -> None:
    ipr = VogelIPR.from_test(1500 * PSI, 5 * BPD, pressure=800 * PSI)
    point = rod_pump_operating_point(
        ipr, *WELL_PARTS[:-1], GAS_POOR, pressure_below_pump=-0.2e6,
        minimum_intake_pressure=0.3e6, **CONDITIONS,
    )  # fmt: skip
    assert point.status == "pumped_off"
    assert point.intake_pressure == 0.3e6
    assert point.bottomhole_pressure == pytest.approx(0.1e6)
    # The pump fills partly there (#110), and the gas of its fillage goes up the tubing.
    # With that gas the compressibility of the oil is not negative there, so the simulation
    # that is returned says nothing. That of the pump that fills did, which the search keeps.
    assert 0.2 < point.fillage < 0.28
    (said,) = {d.message for d in point.diagnostics if d.category is CorrelationRangeWarning}
    assert "Vazquez-Beggs oil compressibility" in said
