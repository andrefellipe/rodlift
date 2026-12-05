"""Temperatures along a pipe made of several sections.

The surroundings of a well follow its vertical depth, not its measured length, and
the fluid follows them section by section, each with its own relaxation distance.
"""

from __future__ import annotations

import math

import numpy as np
import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from rodlift import units as u
from rodlift.pvt import BlackOil
from rodlift.pvt.black_oil import AIR_DENSITY_STANDARD, WATER_DENSITY_STANDARD
from rodlift.traverse import (
    Pipe,
    PipeSection,
    TemperatureModel,
    TemperatureProfile,
    TraverseResult,
    pressure_traverse,
    shiu_beggs_relaxation_distance,
)

T_IN, T_OUT = float(u.degc_to_k(80.0)), float(u.degc_to_k(30.0))
FLUID = BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3)
RATE = 150.0 / 86400.0
UP, DOWN = 90.0, -90.0


def _section(length: float, degrees: float, diameter: float = 0.062) -> PipeSection:
    return PipeSection(length=length, inclination=math.radians(degrees), diameter=diameter)


def _pipe(*sections: tuple[float, float]) -> Pipe:
    """A pipe from the (length in m, inclination in degrees) of its sections."""
    return Pipe(tuple(_section(length, degrees) for length, degrees in sections))


def _profile(pipe: Pipe, relaxation: float | tuple[float, ...] | None = None) -> TemperatureProfile:
    return TemperatureProfile.for_pipe(
        pipe, inlet_temperature=T_IN, outlet_temperature=T_OUT, relaxation_distance=relaxation
    )


def _traverse(pipe: Pipe, model: TemperatureModel = "linear", segments: int = 20) -> TraverseResult:
    return pressure_traverse(
        pipe, FLUID, liquid_rate=RATE, pressure=22e6, start="inlet",
        inlet_temperature=T_IN, outlet_temperature=T_OUT, segments=segments,
        temperature_model=model,
    )  # fmt: skip


def _is_well(pipe: Pipe) -> bool:
    """The documented rule: the net rise is at least half of the height travelled."""
    travelled = sum(abs(s.rise) for s in pipe.sections)
    return travelled > 0.0 and 2.0 * abs(pipe.rise) >= travelled


def _elevation(pipe: Pipe, distance: float) -> float:
    z = 0.0
    for s in pipe.sections:
        if distance <= s.length:
            return z + distance * math.sin(s.inclination)
        distance -= s.length
        z += s.rise
    return z


# --------------------------------------------------------------------------- #
# Surroundings
# --------------------------------------------------------------------------- #
def test_surroundings_of_a_deviated_well_follow_the_vertical_depth() -> None:
    """Issue #71: 1,500 m at 30° from the horizontal, then 1,000 m vertical, 80 to 30 °C.

    The change of inclination is 750 m above the inlet, of the 1,750 m the well rises:
    the surroundings are there at 80 − 50 × 750/1750 = 58.57 °C. Interpolated along the
    2,500 m of pipe they would be at 50 °C, 8.57 K lower.
    """
    well = _pipe((1500.0, 30.0), (1000.0, UP))
    r = _traverse(well, segments=5)
    assert r.complete
    knee = int(np.argmin(np.abs(r.distance - 1500.0)))
    assert r.distance[knee] == pytest.approx(1500.0)
    assert r.elevation[knee] == pytest.approx(750.0)
    assert u.k_to_degc(r.temperature[knee]) == pytest.approx(80.0 - 50.0 * 750.0 / 1750.0)
    assert u.k_to_degc(r.temperature[knee]) == pytest.approx(58.571, abs=5e-4)
    # At every node the temperature is that of its elevation.
    assert r.temperature == pytest.approx(T_IN + (T_OUT - T_IN) * r.elevation / 1750.0)
    assert r.temperature[0] == T_IN
    assert r.temperature[-1] == T_OUT


def test_horizontal_part_of_a_well_is_at_the_temperature_of_its_depth() -> None:
    """A level lateral has one temperature; one that climbs to its toe is warmer at the heel."""
    level = _profile(_pipe((1000.0, 0.0), (400.0, 45.0), (1700.0, UP)))
    for s in (0.0, 250.0, 1000.0):
        assert level.surrounding(s) == pytest.approx(T_IN, abs=1e-12)
    assert level.surrounding(1400.0) == pytest.approx(
        T_IN + (T_OUT - T_IN) * (400.0 * math.sin(math.radians(45.0))) / level.rise
    )
    # Toe 20 m above the heel: the fluid flows down the lateral, into warmer rock.
    lateral = 20.0 / math.sin(math.radians(1.5))
    toe_up = _profile(_pipe((lateral, -1.5), (400.0, 45.0), (1700.0, UP)))
    gradient = (T_IN - T_OUT) / toe_up.rise
    assert toe_up.surrounding(lateral) == pytest.approx(T_IN + 20.0 * gradient)
    assert toe_up.surrounding(lateral) > T_IN
    assert toe_up.surrounding(toe_up.length) == T_OUT


def test_flowline_after_a_well_is_at_the_surface_temperature() -> None:
    """A level line after the wellhead: its surroundings are those of the surface.

    The fluid arrives warmer than them and cools along the line with the line's own
    relaxation distance: Brill & Mukherjee (1999), Eq. 2.113, with no inclination.
    Well: 2,000 m, A = 1,500 m, 50 K over 2,000 m. The fluid is 37.5 (1 − e^(−4/3)) =
    27.62 K above the surface temperature at the wellhead, and that times e^(−1500/800)
    = 4.23 K above it after 1,500 m of line with A = 800 m.
    """
    pipe = _pipe((2000.0, UP), (1500.0, 0.0))
    profile = _profile(pipe, relaxation=(1500.0, 800.0))
    for s in (2000.0, 2700.0, 3500.0):
        assert profile.surrounding(s) == pytest.approx(T_OUT, abs=1e-12)
    wellhead = 1500.0 * (50.0 / 2000.0) * (1.0 - math.exp(-2000.0 / 1500.0))
    assert profile(2000.0) - T_OUT == pytest.approx(wellhead)
    assert wellhead == pytest.approx(27.62, abs=5e-3)
    assert profile(3500.0) - T_OUT == pytest.approx(wellhead * math.exp(-1500.0 / 800.0))
    assert profile(3500.0) - T_OUT == pytest.approx(4.23, abs=5e-3)
    assert profile(2000.0 + 800.0) - T_OUT == pytest.approx(wellhead / math.e)


@pytest.mark.parametrize(
    "pipe",
    [
        _pipe((2000.0, 0.0)),
        _pipe((500.0, 0.0), (1500.0, 0.0)),
        _pipe((500.0, 5.0), (500.0, -5.0)),  # no net rise
        _pipe((800.0, 5.0), (700.0, -5.0), (500.0, 2.0)),  # 26 m of net rise over 148 m
    ],
    ids=["level", "level, two sections", "one hill", "hills"],
)
def test_pipeline_keeps_its_profile_along_the_length(pipe: Pipe) -> None:
    """A level pipe and a line over hills: linear with distance, the fluid with them."""
    assert not _is_well(pipe)
    for relaxation in (None, 600.0):
        profile = _profile(pipe, relaxation=relaxation)
        for fraction in (0.0, 0.2, 0.5, 0.9, 1.0):
            s = fraction * pipe.length
            expected = T_IN + (T_OUT - T_IN) * fraction
            assert profile.surrounding(s) == pytest.approx(expected, abs=1e-10)
            assert profile(s) == pytest.approx(expected, abs=1e-10)


def test_a_well_is_a_pipe_whose_net_rise_is_half_of_the_height_it_travels() -> None:
    """300 m up and 100 m down is still a well; 300 m up and 101 m down is a pipeline."""
    well = _pipe((300.0, UP), (100.0, DOWN))
    line = _pipe((300.0, UP), (101.0, DOWN))
    assert _is_well(well)
    assert not _is_well(line)
    # The top is 300 m above the inlet and the outlet 200 m: one and a half differences.
    assert _profile(well).surrounding(300.0) == pytest.approx(T_IN + 1.5 * (T_OUT - T_IN))
    assert _profile(line).surrounding(300.0) == pytest.approx(T_IN + (T_OUT - T_IN) * 300.0 / 401.0)
    # Downward flow counts the same way.
    assert _is_well(_pipe((300.0, DOWN), (100.0, UP)))
    assert _profile(_pipe((300.0, DOWN), (100.0, UP))).surrounding(300.0) == pytest.approx(
        T_IN + 1.5 * (T_OUT - T_IN)
    )


# --------------------------------------------------------------------------- #
# Fluid
# --------------------------------------------------------------------------- #
def _relaxation_distances(pipe: Pipe) -> tuple[float, ...]:
    """Shiu & Beggs' relaxation distance of each section, from its own diameter."""
    liquid_density = WATER_DENSITY_STANDARD * (
        FLUID.oil_sg * (1.0 - FLUID.water_cut) + FLUID.water_sg * FLUID.water_cut
    )
    oil_rate = RATE * (1.0 - FLUID.water_cut)
    mass_rate = liquid_density * RATE + AIR_DENSITY_STANDARD * FLUID.gas_sg * FLUID.gor * oil_rate
    return tuple(
        shiu_beggs_relaxation_distance(
            mass_rate, diameter=s.diameter, api=FLUID.api, gas_sg=FLUID.gas_sg,
            liquid_density=liquid_density,
        )
        for s in pipe.sections
    )  # fmt: skip


def test_relaxation_distance_of_each_section_comes_from_its_own_diameter() -> None:
    """The first section does not set the cooling of the whole well."""
    narrow, wide = 0.062, 0.1
    plain = Pipe.vertical_well(depth=2000.0, diameter=narrow)
    stub = Pipe((_section(2.0, UP, wide), _section(1998.0, UP, narrow)))
    at_wellhead = [_traverse(p, model="shiu_beggs").temperature[-1] for p in (plain, stub)]
    # 2 m of a wider pipe at the bottom leave the wellhead temperature where it was
    # (they moved it by 1.8 K when the first section stood for the whole well).
    assert at_wellhead[1] == pytest.approx(at_wellhead[0], abs=1e-5)
    # Half of the well in each diameter: the two halves cool at their own rates.
    well = Pipe((_section(1000.0, UP, narrow), _section(1000.0, UP, wide)))
    a_narrow, a_wide = _relaxation_distances(well)
    assert a_wide == pytest.approx(a_narrow * (wide / narrow) ** -0.2904)
    gradient = (T_IN - T_OUT) / 2000.0
    middle = a_narrow * gradient * (1.0 - math.exp(-1000.0 / a_narrow))
    top = a_wide * gradient + (middle - a_wide * gradient) * math.exp(-1000.0 / a_wide)
    r = _traverse(well, model="shiu_beggs", segments=2)
    assert r.distance == pytest.approx([0.0, 1000.0, 2000.0])
    assert r.temperature == pytest.approx(
        [T_IN, 0.5 * (T_IN + T_OUT) + middle, T_OUT + top], rel=1e-13
    )
    # The other way round the well cools differently: the order of the sections counts.
    swapped = Pipe((_section(1000.0, UP, wide), _section(1000.0, UP, narrow)))
    assert abs(_traverse(swapped, model="shiu_beggs").temperature[-1] - r.temperature[-1]) > 0.1


def test_profile_of_one_straight_section_is_the_closed_formula() -> None:
    """One section: T = T_e + A g (1 − e^(−z/A)), as before sections were followed."""
    length, a = 2000.0, 500.0
    gradient = (T_IN - T_OUT) / length
    for rise in (2000.0, 1000.0, -2000.0, 1e-9):
        by_hand = TemperatureProfile(
            inlet_temperature=T_IN,
            outlet_temperature=T_OUT,
            length=length,
            rise=rise,
            relaxation_distance=a,
        )
        pipe = Pipe.straight(length, math.asin(rise / length), 0.062)
        for z in (0.0, 1.0, 700.0, 2000.0):
            surroundings = T_IN + (T_OUT - T_IN) * (z / length)
            assert by_hand.surrounding(z) == surroundings
            assert by_hand(z) == surroundings + a * gradient * (1.0 - math.exp(-z / a))
            assert _profile(pipe, relaxation=a)(z) == by_hand(z)
    assert (
        TemperatureProfile(
            inlet_temperature=T_IN, outlet_temperature=T_OUT, length=length, rise=2000.0
        )(700.0)
        == T_IN + (T_OUT - T_IN) * 0.35
    )


def test_for_pipe_is_the_profile_of_the_sections_of_the_pipe() -> None:
    pipe = _pipe((1500.0, 30.0), (1000.0, UP))
    made = _profile(pipe, relaxation=(900.0, 400.0))
    assert made.sections == ((1500.0, pipe.sections[0].rise), (1000.0, 1000.0))
    assert made.length == 2500.0
    assert made.rise == pipe.rise
    by_hand = TemperatureProfile(
        inlet_temperature=T_IN,
        outlet_temperature=T_OUT,
        length=2500.0,
        rise=pipe.rise,
        relaxation_distance=(900.0, 400.0),
        sections=made.sections,
    )
    assert by_hand == made
    assert by_hand(1800.0) == made(1800.0)
    # One relaxation distance serves every section.
    assert _profile(pipe, relaxation=700.0)(2100.0) == _profile(pipe, relaxation=(700.0, 700.0))(
        2100.0
    )
    # A list is as good as a tuple.
    listed = TemperatureProfile.for_pipe(
        pipe, inlet_temperature=T_IN, outlet_temperature=T_OUT, relaxation_distance=[900.0, 400.0]
    )
    assert listed == made


def test_sections_must_describe_the_pipe() -> None:
    pairs = ((1500.0, 750.0), (1000.0, 1000.0))
    TemperatureProfile(
        inlet_temperature=T_IN, outlet_temperature=T_OUT, length=2500.0, rise=1750.0, sections=pairs
    )
    with pytest.raises(ValueError, match="add up to length"):
        TemperatureProfile(
            inlet_temperature=T_IN,
            outlet_temperature=T_OUT,
            length=2400.0,
            rise=1750.0,
            sections=pairs,
        )
    with pytest.raises(ValueError, match="add up to rise"):
        TemperatureProfile(
            inlet_temperature=T_IN,
            outlet_temperature=T_OUT,
            length=2500.0,
            rise=1700.0,
            sections=pairs,
        )
    with pytest.raises(ValueError, match="at least one"):
        TemperatureProfile(
            inlet_temperature=T_IN,
            outlet_temperature=T_OUT,
            length=2500.0,
            rise=1750.0,
            sections=(),
        )
    with pytest.raises(ValueError, match="section length"):
        TemperatureProfile(
            inlet_temperature=T_IN,
            outlet_temperature=T_OUT,
            length=1000.0,
            rise=1000.0,
            sections=((1500.0, 1500.0), (-500.0, -500.0)),
        )
    with pytest.raises(ValueError, match="section rise"):
        TemperatureProfile(
            inlet_temperature=T_IN,
            outlet_temperature=T_OUT,
            length=1000.0,
            rise=0.0,
            sections=((1000.0, math.nan),),
        )
    with pytest.raises(ValueError, match="cannot rise more than its length"):
        TemperatureProfile(
            inlet_temperature=T_IN,
            outlet_temperature=T_OUT,
            length=1000.0,
            rise=1200.0,
            sections=((1000.0, 1200.0),),
        )
    with pytest.raises(ValueError, match="one relaxation distance for each section"):
        TemperatureProfile(
            inlet_temperature=T_IN,
            outlet_temperature=T_OUT,
            length=2500.0,
            rise=1750.0,
            relaxation_distance=(500.0, 400.0, 300.0),
            sections=pairs,
        )
    with pytest.raises(ValueError, match="one relaxation distance for each section"):
        TemperatureProfile(
            inlet_temperature=T_IN,
            outlet_temperature=T_OUT,
            length=2500.0,
            rise=1750.0,
            relaxation_distance=(500.0, 400.0),
        )
    with pytest.raises(ValueError, match="relaxation_distance"):
        TemperatureProfile(
            inlet_temperature=T_IN,
            outlet_temperature=T_OUT,
            length=2500.0,
            rise=1750.0,
            relaxation_distance=(500.0, -400.0),
            sections=pairs,
        )
    with pytest.raises(ValueError, match="relaxation_distance"):
        TemperatureProfile(
            inlet_temperature=T_IN,
            outlet_temperature=T_OUT,
            length=2500.0,
            rise=1750.0,
            relaxation_distance=0.0,
        )


# --------------------------------------------------------------------------- #
# Properties
# --------------------------------------------------------------------------- #
_sections = st.tuples(st.floats(10.0, 3000.0), st.floats(-90.0, 90.0))
_pipes = st.lists(_sections, min_size=1, max_size=6).map(lambda items: _pipe(*items))
_wells = st.lists(
    st.tuples(st.floats(10.0, 3000.0), st.floats(-20.0, 90.0)), min_size=1, max_size=6
).map(lambda items: _pipe(*items))
_temperatures = st.floats(280.0, 420.0)
_fractions = st.floats(0.0, 1.0)


@settings(max_examples=200, deadline=None)
@given(pipe=_pipes, t_in=_temperatures, t_out=_temperatures, fraction=_fractions)
def test_surroundings_run_from_one_end_temperature_to_the_other(
    pipe: Pipe, t_in: float, t_out: float, fraction: float
) -> None:
    profile = TemperatureProfile.for_pipe(pipe, inlet_temperature=t_in, outlet_temperature=t_out)
    assert profile.surrounding(0.0) == t_in
    assert profile.surrounding(pipe.length) == pytest.approx(t_out, abs=1e-9)
    s = fraction * pipe.length
    if _is_well(pipe):
        # A function of the elevation alone: a geothermal gradient.
        expected = t_in + (t_out - t_in) * _elevation(pipe, s) / pipe.rise
        # No further from the end temperatures than half of their difference.
        slack = 0.5 * abs(t_out - t_in) + 1e-9
        assert min(t_in, t_out) - slack <= profile.surrounding(s) <= max(t_in, t_out) + slack
    else:
        expected = t_in + (t_out - t_in) * fraction
    assert profile.surrounding(s) == pytest.approx(expected, abs=1e-8)
    assert profile(s) == profile.surrounding(s)  # no relaxation distance: the fluid follows


@settings(max_examples=200, deadline=None)
@given(
    pipe=_wells,
    t_in=_temperatures,
    t_out=_temperatures,
    relaxation=st.lists(st.floats(50.0, 5000.0), min_size=6, max_size=6),
    fraction=st.floats(0.05, 0.95),
)
def test_fluid_of_a_well_solves_the_heat_balance_of_every_section(
    pipe: Pipe, t_in: float, t_out: float, relaxation: list[float], fraction: float
) -> None:
    """dT/ds = (T_e − T)/A in each section, from the surrounding temperature at the inlet."""
    assume(_is_well(pipe))
    distances = tuple(relaxation[: len(pipe.sections)])
    profile = TemperatureProfile.for_pipe(
        pipe, inlet_temperature=t_in, outlet_temperature=t_out, relaxation_distance=distances
    )
    assert profile(0.0) == t_in
    start = 0.0
    for section, a in zip(pipe.sections, distances, strict=True):
        s = start + fraction * section.length
        h = min(1e-4 * section.length, 0.05)
        slope = (profile(s + h) - profile(s - h)) / (2.0 * h)
        assert slope == pytest.approx((profile.surrounding(s) - profile(s)) / a, rel=1e-5, abs=1e-7)
        start += section.length
        # No jump where two sections meet (the slope there is some K/m at the most).
        if start < pipe.length:
            eps = 1e-12 * pipe.length
            assert profile(start + eps) == pytest.approx(profile(start - eps), abs=1e-6)


@settings(max_examples=200, deadline=None)
@given(
    pipe=_pipes,
    t_in=_temperatures,
    t_out=_temperatures,
    relaxation=st.none() | st.floats(50.0, 5000.0),
    cut=st.floats(0.05, 0.95),
    which=st.integers(0, 5),
    fraction=_fractions,
)
def test_cutting_a_section_in_two_changes_nothing(
    pipe: Pipe,
    t_in: float,
    t_out: float,
    relaxation: float | None,
    cut: float,
    which: int,
    fraction: float,
) -> None:
    """The profile belongs to the path of the pipe, not to the way it is described."""
    k = which % len(pipe.sections)
    whole = pipe.sections[k]
    first = PipeSection(
        length=cut * whole.length, inclination=whole.inclination, diameter=whole.diameter
    )
    second = PipeSection(
        length=whole.length - first.length,
        inclination=whole.inclination,
        diameter=whole.diameter,
    )
    split = Pipe((*pipe.sections[:k], first, second, *pipe.sections[k + 1 :]))
    assume(_is_well(pipe) == _is_well(split))  # the rule itself is not at stake here
    kwargs = {"inlet_temperature": t_in, "outlet_temperature": t_out}
    one = TemperatureProfile.for_pipe(pipe, relaxation_distance=relaxation, **kwargs)
    two = TemperatureProfile.for_pipe(split, relaxation_distance=relaxation, **kwargs)
    s = fraction * pipe.length
    assert two.surrounding(s) == pytest.approx(one.surrounding(s), abs=1e-8)
    assert two(s) == pytest.approx(one(s), abs=1e-8)
