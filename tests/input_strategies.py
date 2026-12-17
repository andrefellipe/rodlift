"""Valid objects of every input class, for the tests of the data that describe them.

One Hypothesis strategy for each class that has a description as plain data (#381), and
:data:`STRATEGIES`, which has them by the name of the class. The numbers are drawn
inside the range that each class accepts, away from its ends: a value that is written in
another unit and read again differs in its last bits, and must still be accepted.
:data:`AT_THE_ENDS` has objects with values at the ends, for the tests that keep the
numbers as they are.
"""

from __future__ import annotations

import itertools
import math
import typing
from typing import Any, Final

from hypothesis import strategies as st

from rodlift.case import Case, SurfaceCard, Well
from rodlift.flow import FlowState, available_correlations
from rodlift.inflow import CompositeIPR, FetkovichIPR, LinearIPR, VogelIPR, WigginsIPR
from rodlift.pvt import BlackOil, Correlations, PVTTable, Separator
from rodlift.rodpump import (
    AirCounterbalance,
    CrankCounterbalance,
    Pump,
    PumpingUnit,
    RodPumpSystem,
    RodSection,
    RodString,
    SimulationOptions,
    SurfaceMotion,
    Tubing,
    UnitRating,
)
from rodlift.traverse import Pipe, PipeSection, Rates, TemperatureProfile

IN: Final = 0.0254
#: API Spec 11E dimensions (A, C, P, R, K, I), in, of a unit of each geometry.
DIMENSIONS: Final = {
    "class_i": (111.0, 96.05, 114.0, 37.0, 151.34, 96.0),
    "class_iii": (222.0, 186.0, 135.75, 31.5, 169.37, 124.0),
    "air_balanced": (150.0, 80.0, 110.0, 36.0, 120.0, 80.0),
}
#: The dead-oil viscosity methods that take no measured data.
_NO_DATA: Final = ("beal", "beggs_robinson", "egbogah_ng", "glaso")
#: How far above the pour point of a fluid, K, a test first takes a temperature.
ABOVE_THE_POUR_POINT: Final = 0.01


def numbers(low: float, high: float) -> st.SearchStrategy[float]:
    """A finite float between ``low`` and ``high``."""
    return st.floats(low, high, allow_nan=False, allow_infinity=False)


def _choices(name: str) -> tuple[str, ...]:
    """The names that the field ``name`` of :class:`Correlations` takes."""
    names: tuple[str, ...] = typing.get_args(typing.get_type_hints(Correlations)[name])
    return names


separators: Final = st.builds(
    Separator, pressure=numbers(2.0e5, 5.0e6), temperature=numbers(280.0, 350.0)
)


@st.composite
def correlations(draw: st.DrawFn, dead_oil_viscosity: str | None = None) -> Correlations:
    """A choice of correlations, with a dead-oil viscosity method that takes no data."""
    dead = draw(st.sampled_from(_NO_DATA)) if dead_oil_viscosity is None else dead_oil_viscosity
    chosen = {
        name: draw(st.sampled_from(_choices(name)))
        for name in (
            "solution_gor",
            "oil_fvf",
            "oil_compressibility",
            "live_oil_viscosity",
            "undersaturated_oil_viscosity",
        )
    }
    return Correlations(dead_oil_viscosity=dead, **chosen)  # type: ignore[arg-type]


@st.composite
def pvt_tables(draw: st.DrawFn) -> PVTTable:
    """A table of three to six rows whose pressures, Rs and Bo all rise."""
    rows = draw(st.integers(3, 6))

    def rising(start: float, low: float, high: float) -> tuple[float, ...]:
        steps = draw(st.lists(numbers(low, high), min_size=rows, max_size=rows))
        return tuple(start + total for total in itertools.accumulate(steps))

    pressure = rising(0.0, 0.5e6, 3.0e6)
    return PVTTable(
        pressure=pressure,
        rs=rising(0.0, 5.0, 30.0),
        bo=rising(1.0, 0.01, 0.08),
        bubble_point=pressure[-1],
    )


def just_above_its_pour_point(fluid: BlackOil, temperature: float) -> bool:
    """Whether ``temperature``, K, is above the pour point of ``fluid`` by less than 0.01 K.

    The dead-oil viscosity of Egbogah and Ng that takes the pour point rises without
    bound as the temperature comes down to it. Up to a few ten-thousandths of a kelvin
    above the pour point, overflow warnings of NumPy leave the library, and nearest to
    it the viscosity that the library gives is infinite. Elsewhere it refuses a state at
    which a correlation has no finite value: this is a defect of the library, with an
    issue of its own. A test of something else leaves those states out with ``assume``.
    It keeps the pour point itself and what is below it, where the library refuses the
    temperature, and every state from 0.01 K above it.
    """
    pour_point = fluid.pour_point
    return pour_point is not None and 0.0 < temperature - pour_point < ABOVE_THE_POUR_POINT


@st.composite
def fluids(draw: st.DrawFn) -> BlackOil:
    """A black oil, with measured viscosities, a pour point or a table in some of them."""
    data = draw(
        st.sampled_from(("none", "none", "astm_d341", "kinematic", "singh", "pour_point", "table"))
    )
    given: dict[str, Any] = {}
    dead: str | None = None
    if data in ("astm_d341", "kinematic"):
        dead = "astm_d341"
        scale = 1.0e-3 if data == "kinematic" else 1.0  # m²/s for mPa·s of a light oil
        first = draw(numbers(4.0e-3, 2.0e-2)) * scale
        second = first * draw(numbers(0.1, 0.5))
        given["viscosity_reference"] = (
            (draw(numbers(300.0, 320.0)), first),
            (draw(numbers(350.0, 380.0)), second),
        )
        given["viscosity_reference_kinematic"] = data == "kinematic"
    elif data == "singh":
        dead = "singh"
        given["viscosity_reference"] = ((draw(numbers(300.0, 320.0)), draw(numbers(4e-3, 2e-2))),)
    elif data == "pour_point":
        dead = "egbogah_ng_pour_point"
        given["pour_point"] = draw(numbers(240.0, 280.0))
    elif data == "table":  # whose Rs at the bubble point is the producing gas-oil ratio
        given["pvt_table"] = draw(pvt_tables())
        given["gor"] = given["pvt_table"].rs[-1]
    given.setdefault("gor", draw(numbers(1.0, 300.0)))
    return BlackOil(
        api=draw(numbers(15.0, 45.0)),
        gas_sg=draw(numbers(0.7, 1.0)),  # with its other gases, above the gravity of methane
        water_cut=draw(numbers(0.01, 0.95)),
        water_sg=draw(numbers(1.001, 1.15)),
        y_n2=draw(numbers(0.001, 0.02)),
        y_co2=draw(numbers(0.001, 0.02)),
        y_h2s=draw(numbers(0.001, 0.02)),
        separator=draw(separators),
        correlations=draw(correlations(dead)),
        **given,
    )


@st.composite
def pipe_sections(draw: st.DrawFn) -> PipeSection:
    """A straight section, in some of them with a string inside it."""
    diameter = draw(numbers(0.03, 0.3))
    inside: dict[str, float] = {}
    if draw(st.booleans()):
        inside["inner_string_diameter"] = diameter * draw(numbers(0.2, 0.8))
        inside["inner_string_eccentricity"] = draw(numbers(0.01, 0.99))
    return PipeSection(
        length=draw(numbers(10.0, 3000.0)),
        inclination=draw(numbers(-1.5, 1.5)),
        diameter=diameter,
        roughness=draw(numbers(1.0e-7, 1.0e-3)),
        **inside,
    )


pipes: Final = st.builds(Pipe, st.lists(pipe_sections(), min_size=1, max_size=4).map(tuple))
rates: Final = st.builds(Rates, oil=numbers(1.0e-6, 1.0e-2), water=numbers(1.0e-6, 1.0e-2))


@st.composite
def temperature_profiles(draw: st.DrawFn) -> TemperatureProfile:
    """A profile of one stretch, or that of a pipe, with one relaxation distance or several."""
    inlet = draw(numbers(300.0, 420.0))
    outlet = draw(numbers(280.0, 320.0))
    if draw(st.booleans()):
        length = draw(numbers(10.0, 3000.0))
        return TemperatureProfile(
            inlet_temperature=inlet,
            outlet_temperature=outlet,
            length=length,
            rise=length * draw(numbers(-0.99, 0.99)),
            relaxation_distance=draw(st.none() | numbers(10.0, 5000.0)),
        )
    pipe = draw(pipes)
    several = st.lists(
        numbers(10.0, 5000.0), min_size=len(pipe.sections), max_size=len(pipe.sections)
    ).map(tuple)
    return TemperatureProfile.for_pipe(
        pipe,
        inlet_temperature=inlet,
        outlet_temperature=outlet,
        relaxation_distance=draw(st.none() | numbers(10.0, 5000.0) | several),
    )


wells: Final = st.builds(
    Well,
    pipe=pipes,
    bottomhole_temperature=numbers(300.0, 420.0),
    surface_temperature=numbers(280.0, 320.0),
    wellhead_pressure=st.none() | numbers(2.0e5, 5.0e6),
)

_reservoir_pressures: Final = numbers(5.0e6, 4.0e7)
linear_iprs: Final = st.builds(
    LinearIPR, reservoir_pressure=_reservoir_pressures, productivity_index=numbers(1e-11, 1e-8)
)
vogel_iprs: Final = st.builds(
    VogelIPR,
    reservoir_pressure=_reservoir_pressures,
    max_rate_undamaged=numbers(1.0e-5, 1.0e-2),
    flow_efficiency=numbers(0.5, 1.5),
)
fetkovich_iprs: Final = st.builds(
    FetkovichIPR,
    reservoir_pressure=_reservoir_pressures,
    max_rate=numbers(1.0e-5, 1.0e-2),
    exponent=numbers(0.5, 1.0),
)
wiggins_iprs: Final = st.builds(
    WigginsIPR,
    reservoir_pressure=_reservoir_pressures,
    max_oil_rate=numbers(1.0e-5, 1.0e-2),
    max_water_rate=numbers(1.0e-5, 1.0e-2),
)
composite_iprs: Final = st.builds(
    CompositeIPR,
    reservoir_pressure=_reservoir_pressures,
    productivity_index=numbers(1e-11, 1e-8),
    bubble_point=numbers(1.0e6, 3.0e7),
    water_cut=numbers(0.01, 0.99),
)
inflows: Final = st.one_of(linear_iprs, vogel_iprs, fetkovich_iprs, wiggins_iprs, composite_iprs)

rod_sections: Final = st.builds(
    RodSection, length=numbers(50.0, 2000.0), diameter=numbers(0.012, 0.03)
)
rod_strings: Final = st.builds(
    RodString,
    st.lists(rod_sections, min_size=1, max_size=4).map(tuple),
    polished_rod_diameter=numbers(0.025, 0.04),
    density=numbers(1500.0, 8500.0),
    elastic_modulus=numbers(4.0e10, 2.2e11),
    weight_factor=numbers(1.0, 1.2),
)


@st.composite
def tubings(draw: st.DrawFn) -> Tubing:
    """A tubing whose inner diameter is below its outer one."""
    outer = draw(numbers(0.05, 0.12))
    return Tubing(
        inner_diameter=outer * draw(numbers(0.7, 0.95)),
        outer_diameter=outer,
        anchored=draw(st.booleans()),
        elastic_modulus=draw(numbers(1.9e11, 2.2e11)),
    )


pumps: Final = st.builds(
    Pump,
    plunger_diameter=numbers(0.025, 0.09),
    dead_space=numbers(0.01, 2.0),
    gas_separation_efficiency=numbers(0.01, 0.99),
)


@st.composite
def pumping_units(draw: st.DrawFn) -> PumpingUnit:
    """A unit of one of the three geometries, with the dimensions of a real one."""
    geometry = draw(st.sampled_from(sorted(DIMENSIONS)))
    a, c, p, r, k, i = (x * IN for x in DIMENSIONS[geometry])
    return PumpingUnit(
        geometry=geometry,  # type: ignore[arg-type]
        a=a,
        c=c,
        p=p,
        r=r,
        k=k,
        i=i,
        strokes_per_minute=draw(numbers(2.0, 15.0)),
        reverse_rotation=geometry != "class_iii" and draw(st.booleans()),
    )


@st.composite
def surface_motions(draw: st.DrawFn) -> SurfaceMotion:
    """The motion of the default, a harmonic one, or one with coefficients of its own."""
    stroke = draw(numbers(0.5, 6.0))
    speed = draw(numbers(2.0, 15.0))
    which = draw(st.sampled_from(("default", "harmonic", "own")))
    if which == "default":
        return SurfaceMotion(stroke_length=stroke, strokes_per_minute=speed)
    if which == "harmonic":
        return SurfaceMotion.harmonic(stroke_length=stroke, strokes_per_minute=speed)
    terms = draw(st.integers(1, 4))
    coefficients = st.lists(numbers(-0.5, 0.5), min_size=terms, max_size=terms).map(tuple)
    return SurfaceMotion(
        stroke_length=stroke,
        strokes_per_minute=speed,
        cosine_coefficients=draw(coefficients),
        sine_coefficients=draw(coefficients),
        position_offset=draw(numbers(0.0, 1.0)),
    )


motions: Final = st.one_of(pumping_units(), surface_motions())
simulation_options: Final = st.builds(
    SimulationOptions,
    points_per_cycle=st.none() | st.integers(200, 2000),
    cycles=st.none() | st.integers(1, 10),
    damping_factor=numbers(0.0, 0.5),
    water_compressibility=numbers(3.0e-10, 6.0e-10),
    tubing_correlation=st.sampled_from(available_correlations()),
    tubing_roughness=numbers(1.0e-7, 1.0e-3),
)
crank_counterbalances: Final = st.builds(
    CrankCounterbalance, max_moment=numbers(1.0e3, 1.0e6), phase=numbers(-0.5, 0.5)
)
air_counterbalances: Final = st.builds(
    AirCounterbalance,
    area_factor=numbers(0.01, 0.1),
    unbalance_pressure=numbers(1.0e5, 1.0e6),
    bottom_pressure=numbers(1.0e6, 3.0e6),
    top_pressure=numbers(5.0e5, 2.5e6),
)
unit_ratings: Final = st.builds(
    UnitRating,
    torque_rating=numbers(5.0e3, 2.0e5),
    structure_capacity=numbers(2.0e4, 2.0e5),
    max_stroke=numbers(0.5, 6.0),
    geometry_letter=st.sampled_from(("", "C", "B", "A", "M", "RM")),
    reduction_letter=st.sampled_from(("", "D")),
)


@st.composite
def surface_cards(draw: st.DrawFn) -> SurfaceCard:
    """A card of 8 to 40 points."""
    points = draw(st.integers(8, 40))
    position: list[float] = draw(st.lists(numbers(0.0, 5.0), min_size=points, max_size=points))
    load: list[float] = draw(st.lists(numbers(-1.0e4, 2.0e5), min_size=points, max_size=points))
    return SurfaceCard(
        position=tuple(position), load=tuple(load), strokes_per_minute=draw(numbers(2.0, 15.0))
    )


@st.composite
def flow_states(draw: st.DrawFn, ends: bool = True) -> FlowState:
    """A state of flow, in some of them with the states at the two ends of its segment."""
    vsl = draw(numbers(0.01, 5.0))
    given: dict[str, Any] = {}
    if draw(st.booleans()):
        given["vso"] = vsl * draw(numbers(0.05, 0.95))
        given["vsw"] = vsl - given["vso"]
    if ends and draw(st.booleans()):
        given["upstream"] = draw(flow_states(ends=False))
        given["downstream"] = draw(flow_states(ends=False))
        given["segment_length"] = draw(numbers(1.0, 100.0))
    for name, low, high in (
        ("temperature", 280.0, 400.0),
        ("gas_sg", 0.6, 1.0),
        ("z", 0.5, 1.1),
        ("gas_liquid_ratio", 1.0, 500.0),
        ("liquid_sg_standard", 0.7, 1.1),
        ("flow_area", 1.0e-3, 5.0e-2),
    ):
        if draw(st.booleans()):
            given[name] = draw(numbers(low, high))
    return FlowState(
        vsl=vsl,
        vsg=draw(numbers(0.01, 20.0)),
        rho_l=draw(numbers(600.0, 1100.0)),
        rho_g=draw(numbers(1.0, 200.0)),
        mu_l=draw(numbers(2.0e-4, 0.5)),
        mu_g=draw(numbers(8.0e-6, 3.0e-5)),
        sigma=draw(numbers(1.0e-3, 0.07)),
        diameter=draw(numbers(0.03, 0.3)),
        roughness=draw(numbers(1.0e-7, 1.0e-3)),
        inclination=draw(numbers(-1.5, 1.5)),
        pressure=draw(numbers(2.0e5, 5.0e7)),
        friction_geometry=draw(numbers(16.0, 24.0)),
        **given,
    )


systems: Final = st.builds(
    RodPumpSystem,
    rods=rod_strings,
    tubing=tubings(),
    pump=pumps,
    motion=motions,
    fluid=fluids(),
)


@st.composite
def cases(draw: st.DrawFn) -> Case:
    """A case with some of its parts; the fluid of its rod pump is that of the case."""
    fluid = draw(st.none() | fluids())
    rod_pump = None
    if fluid is not None and draw(st.booleans()):
        rod_pump = RodPumpSystem(
            rods=draw(rod_strings),
            tubing=draw(tubings()),
            pump=draw(pumps),
            motion=draw(motions),
            fluid=fluid,
        )
    return Case(
        fluid=fluid,
        well=draw(st.none() | wells),
        inflow=draw(st.none() | inflows),
        rod_pump=rod_pump,
        options=draw(st.none() | simulation_options),
    )


#: A strategy for each class that has a description as data, by the name of the class.
STRATEGIES: Final[dict[str, st.SearchStrategy[Any]]] = {
    "AirCounterbalance": air_counterbalances,
    "BlackOil": fluids(),
    "Case": cases(),
    "CompositeIPR": composite_iprs,
    "Correlations": correlations(),
    "CrankCounterbalance": crank_counterbalances,
    "FetkovichIPR": fetkovich_iprs,
    "FlowState": flow_states(),
    "LinearIPR": linear_iprs,
    "PVTTable": pvt_tables(),
    "Pipe": pipes,
    "PipeSection": pipe_sections(),
    "Pump": pumps,
    "PumpingUnit": pumping_units(),
    "Rates": rates,
    "RodPumpSystem": systems,
    "RodSection": rod_sections,
    "RodString": rod_strings,
    "Separator": separators,
    "SimulationOptions": simulation_options,
    "SurfaceCard": surface_cards(),
    "SurfaceMotion": surface_motions(),
    "TemperatureProfile": temperature_profiles(),
    "Tubing": tubings(),
    "UnitRating": unit_ratings,
    "VogelIPR": vogel_iprs,
    "Well": wells,
    "WigginsIPR": wiggins_iprs,
}

#: Objects with values at the ends of what their classes accept, and with every default.
AT_THE_ENDS: Final[tuple[Any, ...]] = (
    BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.0),
    BlackOil(api=30.0, gas_sg=0.7, gor=60.0, water_cut=1.0, water_sg=1.0),
    Pipe.vertical_well(1500.0, 2.441 * IN),
    Pipe.straight(1200.0, inclination=-math.pi / 2, diameter=0.1, roughness=0.0),
    PipeSection(
        length=10.0,
        inclination=0.0,
        diameter=0.15,
        inner_string_diameter=0.073,
        inner_string_eccentricity=1.0,
    ),
    Rates(oil=0.0, water=1.0e-3),
    Rates.from_liquid(1.0e-3, 0.0),
    CompositeIPR(20.0e6, 1.0e-9, bubble_point=12.0e6, water_cut=0.0),
    CompositeIPR(20.0e6, 1.0e-9, bubble_point=12.0e6, water_cut=1.0),
    WigginsIPR(20.0e6, 0.0, max_water_rate=5.0e-4),
    Pump(plunger_diameter=0.0444, dead_space=0.5),
    Pump(plunger_diameter=0.0444, dead_space=0.5, gas_separation_efficiency=1.0),
    SimulationOptions(),
    SimulationOptions(damping_factor=0.0, tubing_correlation="my_own_correlation"),
    CrankCounterbalance(max_moment=0.0),
    Case(),
)
