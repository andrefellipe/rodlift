"""Every number that a public function takes is a number (issue #287).

NumPy reads the text ``"8e6"`` as the number 8e6, ``None`` as NaN and ``True`` as 1, drops
the imaginary part of a complex number, and drops the mask of a masked array, so that a
masked value comes back as a value. rodlift refuses each of them with
:class:`~rodlift.exceptions.InvalidInputError`, whose message names the argument.

The public functions, methods and input classes are found by walking the package, as
``test_typing_overloads`` finds them; each is called here once with valid arguments and
then with each kind of non-number in each argument that takes numbers. A new function
fails :func:`test_every_function_that_takes_numbers_is_called_here` until it has a valid
call below.
"""

from __future__ import annotations

import dataclasses
import importlib
import inspect
import math
import pkgutil
import re
import sys
import warnings
from collections.abc import Callable
from typing import Any, Final

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import rodlift
import rodlift.plot
from rodlift import units
from rodlift._results import Result
from rodlift._typing import as_array
from rodlift.exceptions import InvalidInputError, RodliftWarning
from rodlift.flow import FlowState, GradientResult
from rodlift.flow.correlations import _REGISTERED, CorrelationLimits
from rodlift.flow.correlations.beggs_brill import beggs_brill
from rodlift.inflow import CompositeIPR, FetkovichIPR, LinearIPR, VogelIPR, WigginsIPR
from rodlift.nodal import operating_point
from rodlift.pvt import BlackOil, gas, liquid, oil
from rodlift.rodpump import (
    AirCounterbalance,
    CrankCounterbalance,
    Pump,
    PumpingUnit,
    RodSection,
    RodString,
    SimulationOptions,
    SurfaceMotion,
    Tubing,
    simulate,
)
from rodlift.traverse import Pipe, PipeSection, Rates, TemperatureProfile

IN = 0.0254
FLUID = BlackOil(api=30.0, gas_sg=0.75, gor=80.0, water_cut=0.3)
RODS = RodString((RodSection(length=1000.0, diameter=0.75 * IN),), polished_rod_diameter=1.25 * IN)
TUBING = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN)
FREE_TUBING = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=False)
PUMP = Pump(plunger_diameter=1.75 * IN, dead_space=0.5)
MOTION = SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0)
UNIT = PumpingUnit(
    geometry="class_i",
    a=111.0 * IN,
    c=96.05 * IN,
    p=114.0 * IN,
    r=37.0 * IN,
    k=151.34 * IN,
    i=96.0 * IN,
    strokes_per_minute=8.0,
)
CRANK = CrankCounterbalance(max_moment=3.0e4)
PIPE = Pipe.vertical_well(1000.0, 0.062)
SECTION = PipeSection(length=1000.0, inclination=math.pi / 2, diameter=0.062)
RATES = Rates.from_liquid(1.0e-3, 0.3)
CONDITIONS: dict[str, Any] = {
    "wellhead_pressure": 1.0e6,
    "pump_temperature": 340.0,
    "surface_temperature": 300.0,
    "damping_viscosity": 0.01,
}
INSTANCES: dict[str, Any] = {
    "AirCounterbalance": AirCounterbalance(
        area_factor=0.03, unbalance_pressure=5e5, bottom_pressure=2e6, top_pressure=1.8e6
    ),
    "BlackOil": FLUID,
    "CompositeIPR": CompositeIPR(20e6, 1e-9, bubble_point=12e6, water_cut=0.3),
    "CorrelationLimits": CorrelationLimits(inclination=(0.0, 1.0), developed_for="a test"),
    "FetkovichIPR": FetkovichIPR(20e6, 1e-3, exponent=0.8),
    "LinearIPR": LinearIPR(20e6, 1e-9),
    "PumpingUnit": UNIT,
    "SurfaceMotion": MOTION,
    "TemperatureProfile": TemperatureProfile.for_pipe(
        PIPE, inlet_temperature=350.0, outlet_temperature=300.0
    ),
    "VogelIPR": VogelIPR(20e6, 1e-3),
    "WigginsIPR": WigginsIPR(20e6, 1e-3, max_water_rate=5e-4),
}


def _result() -> Any:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        return simulate(
            RODS, TUBING, PUMP, UNIT, FLUID, intake_pressure=1.5e6, points_per_cycle=200,
            **CONDITIONS,
        )  # fmt: skip


RESULT = _result()
CARD = {"surface_position": RESULT.surface_position, "surface_load": RESULT.surface_load}
STATE: dict[str, Any] = {
    "vsl": 1.0, "vsg": 1.0, "rho_l": 900.0, "rho_g": 50.0, "mu_l": 1e-3, "mu_g": 1.5e-5,
    "sigma": 0.03, "diameter": 0.062, "roughness": 1e-5, "inclination": 1.5, "pressure": 5e6,
    "temperature": 330.0, "vso": 0.7, "vsw": 0.3, "gas_sg": 0.7, "z": 0.9,
    "gas_liquid_ratio": 50.0, "liquid_sg_standard": 0.9, "segment_length": 10.0,
    "flow_area": 3.0e-3, "friction_geometry": 16.0,
}  # fmt: skip


def _users_own(state: FlowState) -> GradientResult:  # a correlation of a user's
    return beggs_brill(state)


# The argument values of each function that returns a float or an array, by name.
VALUES: dict[str, Any] = {
    "api": 30.0, "b": 1.2, "bottom_temperature": 340.0, "bubble_point": 6e6, "c": 1e-9,
    "casing_inner_diameter": 0.15, "clearance": 1e-4, "dead_viscosity": 5e-3,
    "diameter_ratio": 0.5, "distance": 500.0, "drainage_radius": 300.0,
    "eccentricity": 0.0, "force": 1e4,
    "gas_density": 50.0, "gas_sg": 0.75, "height": 500.0, "liquid_density": 900.0,
    "min_stress": 5e7, "mu": 1e-3, "oil_viscosity": 2e-3, "p": 1e6, "permeability": 1e-13,
    "plunger_diameter": 0.0444, "plunger_length": 1.2, "position_fraction": 0.5,
    "pour_point": 260.0, "ppr": 2.0, "pressure": 8e6, "pressure_difference": 1e7, "r": 50.0,
    "rate": 5e-4, "relative_roughness": 1e-4, "reynolds": 1e5, "rho": 900.0, "rs": 50.0,
    "saturated_viscosity": 2e-3, "service_factor": 1.0, "sg": 0.876, "sigma": 0.03,
    "skin": 0.0, "slippage": 1e-5, "stroke_length": 2.5, "strokes_per_minute": 8.0,
    "superficial_gas_velocity": 0.1, "superficial_liquid_velocity": 0.0,
    "surface_pressure": 1e6, "surface_temperature": 300.0, "surface_tension": 0.03, "t": 300.0,
    "temperature": 350.0, "tensile_strength": 6.2e8, "theta": 1.0, "thickness": 10.0,
    "torque": 1e4, "torque_rating": 6e4, "tpr": 1.5, "tubing_outer_diameter": 0.073,
    "value": 150.0, "viscosity": 1e-3, "volume_factor": 1.2, "water_fraction": 0.3,
    "water_sg": 1.05, "water_viscosity": 5e-4, "wellbore_radius": 0.1, "x": 1.0, "y_co2": 0.0,
    "y_h2s": 0.0, "y_n2": 0.0, "z": 0.9, "laminar_limit": 2300.0, "friction_geometry": 16.0,
    "max_iterations": 100, "tolerance": 1e-12, "segments": 50,
}  # fmt: skip
# Arguments of one function that are not in VALUES: a method, and an argument left out by
# default that the method uses. The "laminar" method takes every argument of slippage.
SLIPPAGE: dict[str, Any] = {"method": "laminar", "strokes_per_minute": 8.0, "stroke_length": 2.5}
CALL_ARGUMENTS: dict[str, dict[str, Any]] = {
    "rodlift.units.to_si": {"unit": "psi"},
    "rodlift.units.from_si": {"unit": "psi"},
    "rodlift.pvt.oil.dead_oil_viscosity": {
        "method": "astm_d341",
        "reference": ((311.0, 5e-3), (366.0, 1.5e-3)),
    },
    "rodlift.rodpump.design.critical_pumping_speed": {"constant": 0.7},
    "rodlift.rodpump.slippage.plunger_clearance": SLIPPAGE,
    "rodlift.rodpump.slippage.plunger_slippage": SLIPPAGE,
}

# Every other public callable that takes a number: a valid call, as the bound callable
# and its arguments by name.
CALLS: dict[str, Callable[[], tuple[Callable[..., Any], dict[str, Any]]]] = {
    "rodlift.flow.correlations.CorrelationLimits.covers_inclination": lambda: (
        INSTANCES["CorrelationLimits"].covers_inclination,
        {"inclination": 0.5},
    ),
    "rodlift.flow.correlations.register_correlation": lambda: (
        register,
        {"inclination": (-1.0, 1.0)},
    ),
    "rodlift.flow.oil_water.in_situ_water_holdup": lambda: (
        rodlift.flow.oil_water.in_situ_water_holdup,
        OIL_WATER,
    ),
    "rodlift.flow.oil_water.liquid_mixture_density": lambda: (
        rodlift.flow.oil_water.liquid_mixture_density,
        OIL_WATER,
    ),
    "rodlift.case.SurfaceCard.__init__": lambda: (
        rodlift.case.SurfaceCard,
        {
            "position": tuple(RESULT.surface_position[::20].tolist()),
            "load": tuple(RESULT.surface_load[::20].tolist()),
            "strokes_per_minute": 8.0,
        },
    ),
    "rodlift.case.Well.__init__": lambda: (
        lambda **kw: rodlift.case.Well(pipe=PIPE, **kw),
        {
            "bottomhole_temperature": 350.0,
            "surface_temperature": 300.0,
            "wellhead_pressure": 1e6,
        },
    ),
    "rodlift.flow.state.FlowState.__init__": lambda: (FlowState, STATE),
    "rodlift.inflow.CompositeIPR.__init__": lambda: (
        CompositeIPR,
        {
            "reservoir_pressure": 20e6,
            "productivity_index": 1e-9,
            "bubble_point": 12e6,
            "water_cut": 0.3,
        },
    ),
    "rodlift.inflow.CompositeIPR.from_test": lambda: (
        CompositeIPR.from_test,
        {
            "reservoir_pressure": 20e6,
            "rate": 1e-3,
            "pressure": 15e6,
            "bubble_point": 12e6,
            "water_cut": 0.3,
        },
    ),
    "rodlift.inflow.FetkovichIPR.__init__": lambda: (
        FetkovichIPR,
        {"reservoir_pressure": 20e6, "max_rate": 1e-3, "exponent": 0.8},
    ),
    "rodlift.inflow.FetkovichIPR.from_test": lambda: (
        FetkovichIPR.from_test,
        {"reservoir_pressure": 20e6, "rate": 5e-4, "pressure": 15e6, "exponent": 0.8},
    ),
    "rodlift.inflow.FetkovichIPR.from_tests": lambda: (
        FetkovichIPR.from_tests,
        {"reservoir_pressure": 20e6, "rates": (3e-4, 6e-4), "pressures": (17e6, 12e6)},
    ),
    "rodlift.inflow.LinearIPR.__init__": lambda: (
        LinearIPR,
        {"reservoir_pressure": 20e6, "productivity_index": 1e-9},
    ),
    "rodlift.inflow.LinearIPR.from_test": lambda: (
        LinearIPR.from_test,
        {"reservoir_pressure": 20e6, "rate": 1e-3, "pressure": 15e6},
    ),
    "rodlift.inflow.VogelIPR.__init__": lambda: (
        VogelIPR,
        {"reservoir_pressure": 20e6, "max_rate_undamaged": 1e-3, "flow_efficiency": 0.9},
    ),
    "rodlift.inflow.VogelIPR.from_test": lambda: (
        VogelIPR.from_test,
        {"reservoir_pressure": 20e6, "rate": 5e-4, "pressure": 15e6, "flow_efficiency": 0.9},
    ),
    "rodlift.inflow.WigginsIPR.__init__": lambda: (
        WigginsIPR,
        {"reservoir_pressure": 20e6, "max_oil_rate": 1e-3, "max_water_rate": 5e-4},
    ),
    "rodlift.inflow.WigginsIPR.from_test": lambda: (
        WigginsIPR.from_test,
        {"reservoir_pressure": 20e6, "oil_rate": 5e-4, "water_rate": 2e-4, "pressure": 15e6},
    ),
    "rodlift.nodal.operating_point": lambda: (
        lambda **kw: rodlift.nodal.operating_point(
            INSTANCES["VogelIPR"], lambda q: 5e6 + 1e10 * q, **kw
        ),
        {"points": 40, "tolerance": 1e-6},
    ),
    "rodlift.nodal.rod_pump_operating_point": lambda: (
        lambda **kw: rodlift.nodal.rod_pump_operating_point(
            INSTANCES["VogelIPR"], RODS, TUBING, PUMP, MOTION, FLUID, **kw
        ),
        {
            **CONDITIONS,
            "pressure_below_pump": 0.0,
            "minimum_intake_pressure": 2e5,
            "plunger_clearance": 1e-4,
            "plunger_length": 1.2,
            "slippage_viscosity": 1e-3,
            "points_per_cycle": 200,
            "tolerance": 1e-3,
        },
    ),
    "rodlift.nodal.tubing_outflow": lambda: (  # the outflow at one rate, to compare
        lambda **kw: rodlift.nodal.tubing_outflow(PIPE, FLUID, **kw)(1e-3),
        {
            "wellhead_pressure": 1e6,
            "bottomhole_temperature": 350.0,
            "surface_temperature": 300.0,
            "segments": 10,
        },
    ),
    "rodlift.plot.cards": lambda: (  # the pump card of a diagnosis, with its surface card
        lambda **kw: rodlift.plot.cards(
            rodlift.rodpump.diagnose(
                RODS, **CARD, strokes_per_minute=8.0, discharge_pressure=8e6, wellhead_pressure=1e6
            ),
            **kw,
        ),
        dict(CARD),
    ),
    "rodlift.plot.nodal": lambda: (
        lambda **kw: rodlift.plot.nodal(
            INSTANCES["VogelIPR"],
            lambda q: 5e6 + 1e10 * q,
            rodlift.nodal.NodalResult(rate=5.0e-4, pressure=1.0e7),
            **kw,
        ),
        {"rates": [2.0e-4, 4.0e-4]},
    ),
    "rodlift.pvt.black_oil.BlackOil.__init__": lambda: (
        BlackOil,
        {
            "api": 30.0,
            "gas_sg": 0.75,
            "gor": 80.0,
            "water_cut": 0.3,
            "water_sg": 1.05,
            "y_n2": 0.01,
            "y_co2": 0.01,
            "y_h2s": 0.01,
            "pour_point": 260.0,
            "correlations": rodlift.pvt.Correlations(dead_oil_viscosity="egbogah_ng_pour_point"),
        },
    ),
    "rodlift.pvt.black_oil.BlackOil.properties": lambda: (
        FLUID.properties,
        {"pressure": 8e6, "temperature": 350.0},
    ),
    "rodlift.pvt.black_oil.PVTTable.__init__": lambda: (
        rodlift.pvt.PVTTable,
        {
            "pressure": (1e6, 5e6, 10e6),
            "rs": (10.0, 40.0, 80.0),
            "bo": (1.05, 1.15, 1.25),
            "bubble_point": 10e6,
        },
    ),
    "rodlift.pvt.gas.pseudo_critical_properties": lambda: (
        rodlift.pvt.gas.pseudo_critical_properties,
        {"gas_sg": 0.75, "y_n2": 0.0, "y_co2": 0.0, "y_h2s": 0.0},
    ),
    "rodlift.pvt.oil.Separator.__init__": lambda: (
        rodlift.pvt.oil.Separator,
        {"pressure": 8e5, "temperature": 290.0},
    ),
    "rodlift.rodpump.annulus.pump_intake_pressure": lambda: (
        rodlift.rodpump.pump_intake_pressure,
        {
            "casing_pressure": 5e5,
            "fluid_level": 800.0,
            "pump_depth": 1000.0,
            "gas_sg": 0.7,
            "liquid_density": 900.0,
            "surface_temperature": 300.0,
            "pump_temperature": 340.0,
            "annular_gas_rate": 1e-2,
            "tubing_outer_diameter": 0.073,
            "casing_inner_diameter": 0.15,
            "surface_tension": 0.02,
            "segments": 50,
            "y_n2": 0.0,
            "y_co2": 0.0,
            "y_h2s": 0.0,
        },
    ),
    "rodlift.rodpump.card.read_pump_card": lambda: (
        lambda **kw: rodlift.rodpump.read_pump_card(tubing=FREE_TUBING, **kw),
        {
            "pump_position": RESULT.pump_position,
            "pump_load": RESULT.pump_load,
            "plunger_diameter": 1.75 * IN,
            "discharge_pressure": RESULT.discharge_pressure,
            "rod_diameter": 0.75 * IN,
            "pump_depth": 1000.0,
            "gas_sg": 0.75,
            "pump_temperature": 340.0,
            "y_n2": 0.0,
            "y_co2": 0.0,
            "y_h2s": 0.0,
            "min_valve_spacing": 0.3,
            "opening_load_fraction": 0.02,
            "full_pump_fillage": 0.95,
            "fluid_pound_load_ratio": 0.98,
        },
    ),
    "rodlift.rodpump.damping.annulus_k1": lambda: (
        rodlift.rodpump.damping.annulus_k1,
        {"tubing_radius": 0.031, "rod_radius": 0.0095},
    ),
    "rodlift.rodpump.damping.annulus_k2": lambda: (
        rodlift.rodpump.damping.annulus_k2,
        {"tubing_radius": 0.031, "rod_radius": 0.0095},
    ),
    "rodlift.rodpump.damping.damping_coefficients": lambda: (
        rodlift.rodpump.damping_coefficients,
        {
            "sound_speed": 5000.0,
            "rod_length": 1000.0,
            "damping_factor": 0.05,
            "viscosity": 1e-2,
            "rod_diameter": 0.019,
            "rod_density": 7850.0,
            "tubing_inner_diameter": 0.062,
            "plunger_area": 1.5e-3,
        },
    ),
    "rodlift.rodpump.design.UnitRating.__init__": lambda: (
        rodlift.rodpump.UnitRating,
        {"torque_rating": 2.6e4, "structure_capacity": 9.6e4, "max_stroke": 2.2},
    ),
    "rodlift.rodpump.design.check_pumping_unit": lambda: (
        lambda **kw: rodlift.rodpump.check_pumping_unit("C-228D-213-86", RESULT, **kw),
        {"strokes_per_minute": 8.0},
    ),
    "rodlift.rodpump.design.rod_string_loading": lambda: (
        lambda **kw: rodlift.rodpump.rod_string_loading(RESULT, RODS, **kw),
        {"tensile_strength": 6.2e8, "service_factor": 1.0, "derating": 1.0},
    ),
    "rodlift.rodpump.diagnose.diagnose": lambda: (
        lambda **kw: rodlift.rodpump.diagnose(RODS, **kw),
        {
            **CARD,
            "strokes_per_minute": 8.0,
            "discharge_pressure": 8e6,
            "wellhead_pressure": 1e6,
            "damping_factor": 0.05,
            "damping_coefficient": 0.1,
            "fourier_terms": 10,
            "resample": 1,
            "position_harmonics": 20,
        },
    ),
    "rodlift.rodpump.diagnose.estimate_damping": lambda: (
        lambda **kw: rodlift.rodpump.estimate_damping(RODS, **kw),
        {
            **CARD,
            "strokes_per_minute": 8.0,
            "hydraulic_power": 500.0,
            "discharge_pressure": 8e6,
            "wellhead_pressure": 1e6,
            "tolerance": 1e-3,
            "max_iterations": 30,
            "position_harmonics": 20,
        },
    ),
    "rodlift.rodpump.intake.free_gas_fraction": lambda: (
        lambda **kw: rodlift.rodpump.free_gas_fraction(FLUID, **kw),
        {"pressure": 1.5e6, "temperature": 340.0, "gas_separation_efficiency": 0.5},
    ),
    "rodlift.rodpump.intake.pump_fluid": lambda: (
        lambda **kw: rodlift.rodpump.pump_fluid(FLUID, **kw),
        {"pressure": 1.5e6, "temperature": 340.0, "gas_separation_efficiency": 0.5},
    ),
    "rodlift.rodpump.intake.surface_liquid_rate": lambda: (
        lambda **kw: rodlift.rodpump.surface_liquid_rate(FLUID, **kw),
        {
            "pressure": 1.5e6,
            "temperature": 340.0,
            "displacement": 1e-3,
            "gas_separation_efficiency": 0.5,
        },
    ),
    "rodlift.rodpump.kinematics.PumpingUnit.__init__": lambda: (
        lambda **kw: PumpingUnit(geometry="class_i", **kw),
        {
            "a": 111.0 * IN,
            "c": 96.05 * IN,
            "p": 114.0 * IN,
            "r": 37.0 * IN,
            "k": 151.34 * IN,
            "i": 96.0 * IN,
            "strokes_per_minute": 8.0,
        },
    ),
    "rodlift.rodpump.model.Pump.__init__": lambda: (
        Pump,
        {"plunger_diameter": 0.0444, "dead_space": 0.5, "gas_separation_efficiency": 0.5},
    ),
    "rodlift.rodpump.model.RodSection.__init__": lambda: (
        RodSection,
        {"length": 1000.0, "diameter": 0.019},
    ),
    "rodlift.rodpump.model.RodString.__init__": lambda: (
        lambda **kw: RodString(RODS.sections, **kw),
        {
            "polished_rod_diameter": 0.032,
            "density": 7850.0,
            "elastic_modulus": 2.07e11,
            "weight_factor": 1.0868,
        },
    ),
    "rodlift.rodpump.model.SurfaceMotion.__init__": lambda: (
        SurfaceMotion,
        {
            "stroke_length": 2.5,
            "strokes_per_minute": 8.0,
            "cosine_coefficients": (0.5,),
            "sine_coefficients": (0.0,),
            "position_offset": 0.5,
        },
    ),
    "rodlift.rodpump.model.SurfaceMotion.harmonic": lambda: (
        SurfaceMotion.harmonic,
        {"stroke_length": 2.5, "strokes_per_minute": 8.0},
    ),
    "rodlift.rodpump.model.Tubing.__init__": lambda: (
        Tubing,
        {"inner_diameter": 0.062, "outer_diameter": 0.073, "elastic_modulus": 2.07e11},
    ),
    "rodlift.rodpump.simulate.discharge_pressure": lambda: (
        lambda **kw: rodlift.rodpump.discharge_pressure(RODS, TUBING, FLUID, **kw),
        {
            "liquid_rate": 1e-3,
            "wellhead_pressure": 1e6,
            "pump_temperature": 340.0,
            "surface_temperature": 300.0,
            "gas_separation_efficiency": 0.5,
            "intake_pressure": 1.5e6,
            "roughness": 1e-5,
        },
    ),
    "rodlift.rodpump.simulate.simulate": lambda: (
        lambda **kw: simulate(RODS, TUBING, PUMP, MOTION, FLUID, **kw),
        {
            **CONDITIONS,
            "intake_pressure": 1.5e6,
            "discharge_pressure": 8e6,
            "points_per_cycle": 200,
            "cycles": 2,
            "damping_factor": 0.05,
            "water_compressibility": 4.9e-10,
        },
    ),
    "rodlift.rodpump.system.SimulationOptions.__init__": lambda: (
        rodlift.rodpump.SimulationOptions,
        {
            "points_per_cycle": 200,
            "cycles": 2,
            "damping_factor": 0.05,
            "water_compressibility": 4.9e-10,
            "tubing_roughness": 1e-5,
        },
    ),
    "rodlift.rodpump.torque.AirCounterbalance.__init__": lambda: (
        AirCounterbalance,
        {
            "area_factor": 0.03,
            "unbalance_pressure": 5e5,
            "bottom_pressure": 2e6,
            "top_pressure": 1.8e6,
        },
    ),
    "rodlift.rodpump.torque.CrankCounterbalance.__init__": lambda: (
        CrankCounterbalance,
        {"max_moment": 3.0e4, "phase": 0.0},
    ),
    "rodlift.rodpump.torque.gearbox_torque": lambda: (
        lambda **kw: rodlift.rodpump.gearbox_torque(UNIT, CRANK, **kw),
        {
            "theta": np.linspace(0.0, 6.0, 5),
            "load": np.full(5, 5e4),
            "structural_unbalance": 0.0,
            "beam_inertia": 0.0,
        },
    ),
    "rodlift.rodpump.torque.max_moment_from_cbe": lambda: (
        lambda **kw: rodlift.rodpump.max_moment_from_cbe(UNIT, **kw),
        {"cbe": 4e4, "phase": 0.0, "structural_unbalance": 0.0, "api_crank_angle": 1.5},
    ),
    "rodlift.rodpump.torque.optimum_counterbalance": lambda: (
        lambda **kw: rodlift.rodpump.optimum_counterbalance(RESULT, UNIT, **kw),
        {"phase": 0.0, "structural_unbalance": 0.0, "beam_inertia": 0.0},
    ),
    "rodlift.rodpump.torque.permissible_load": lambda: (
        lambda **kw: rodlift.rodpump.permissible_load(UNIT, CRANK, **kw),
        {"theta": 1.0, "rating": 2.6e4, "structural_unbalance": 0.0},
    ),
    "rodlift.rodpump.torque.torque_analysis": lambda: (
        lambda **kw: rodlift.rodpump.torque_analysis(RESULT, UNIT, CRANK, **kw),
        {"structural_unbalance": 0.0, "beam_inertia": 0.0},
    ),
    "rodlift.traverse.geometry.Pipe.straight": lambda: (
        Pipe.straight,
        {"length": 1000.0, "inclination": 1.0, "diameter": 0.062, "roughness": 1e-5},
    ),
    "rodlift.traverse.geometry.Pipe.vertical_well": lambda: (
        Pipe.vertical_well,
        {"depth": 1000.0, "diameter": 0.062, "roughness": 1e-5},
    ),
    "rodlift.traverse.geometry.PipeSection.__init__": lambda: (
        PipeSection,
        {
            "length": 1000.0,
            "inclination": 1.0,
            "diameter": 0.15,
            "roughness": 1e-5,
            "inner_string_diameter": 0.073,
            "inner_string_eccentricity": 0.5,
        },
    ),
    "rodlift.traverse.march.flanigan_factor": lambda: (
        rodlift.traverse.flanigan_factor,
        {"vsg": 1.0},
    ),
    "rodlift.traverse.march.pressure_traverse": lambda: (
        lambda **kw: rodlift.traverse.pressure_traverse(PIPE, FLUID, **kw),
        {
            "liquid_rate": 1e-3,
            "pressure": 1e6,
            "inlet_temperature": 350.0,
            "outlet_temperature": 300.0,
            "segments": 10,
            "flanigan_rise": 0.0,
            "tolerance": 1e-6,
            "max_iterations": 200,
            "error_tolerance": 1e-4,
        },
    ),
    "rodlift.traverse.mixture.Rates.__init__": lambda: (Rates, {"oil": 7e-4, "water": 3e-4}),
    "rodlift.traverse.mixture.Rates.from_liquid": lambda: (
        Rates.from_liquid,
        {"liquid_rate": 1e-3, "water_cut": 0.3},
    ),
    "rodlift.traverse.mixture.flow_state": lambda: (
        lambda **kw: rodlift.traverse.flow_state(
            FLUID, FLUID.properties(5e6, 330.0), RATES, SECTION, **kw
        ),
        {"pressure": 5e6, "temperature": 330.0},
    ),
    "rodlift.traverse.temperature.TemperatureProfile.__init__": lambda: (
        TemperatureProfile,
        {
            "inlet_temperature": 350.0,
            "outlet_temperature": 300.0,
            "length": 1000.0,
            "rise": 0.0,
            "relaxation_distance": 200.0,
        },
    ),
    "rodlift.traverse.temperature.TemperatureProfile.for_pipe": lambda: (
        lambda **kw: TemperatureProfile.for_pipe(PIPE, **kw),
        {"inlet_temperature": 350.0, "outlet_temperature": 300.0, "relaxation_distance": 200.0},
    ),
    "rodlift.traverse.temperature.TemperatureProfile.surrounding": lambda: (
        INSTANCES["TemperatureProfile"].surrounding,
        {"distance": 500.0},
    ),
    "rodlift.traverse.temperature.shiu_beggs_relaxation_distance": lambda: (
        rodlift.traverse.shiu_beggs_relaxation_distance,
        {
            "mass_rate": 1.0,
            "diameter": 0.062,
            "api": 30.0,
            "gas_sg": 0.75,
            "liquid_density": 900.0,
            "wellhead_pressure": 1e6,
        },
    ),
}
OIL_WATER: dict[str, Any] = {
    "water_fraction": 0.3, "liquid_velocity": 1.0, "rho_oil": 850.0, "rho_water": 1000.0,
    "diameter": 0.062, "inclination": 1.5, "mu_liquid": 2e-3,
}  # fmt: skip


def register(**kw: Any) -> None:
    rodlift.flow.register_correlation("users_own", _users_own, **kw)
    _REGISTERED.clear()


# What these classes hold is made by rodlift: results, a record of what a correlation
# covers, and the protocols that a user's own objects follow.
NOT_INPUTS = frozenset(
    {
        "rodlift.flow.correlations.CorrelationLimits.__init__",
        "rodlift.inflow.InflowPerformance.pressure",
        "rodlift.inflow.InflowPerformance.rate",
        "rodlift.rodpump.damping.DampingCoefficients.__init__",
        "rodlift.rodpump.kinematics.PolishedRodMotion.position",
        "rodlift.rodpump.kinematics.PolishedRodMotion.velocity",
    }
)


def _public_callables() -> dict[str, Any]:
    """Every public function, method and constructor, by the name it is defined under."""
    found: dict[str, Any] = {}
    for info in pkgutil.walk_packages(rodlift.__path__, "rodlift."):
        if any(part.startswith("_") for part in info.name.split(".")):
            continue
        module = importlib.import_module(info.name)
        for name in getattr(module, "__all__", ()):
            member = inspect.getattr_static(module, name, None)
            candidates = [(name, member)]
            if inspect.isclass(member):
                if issubclass(member, Result):
                    continue
                candidates = [
                    (f"{name}.{key}", value)
                    for key, value in vars(member).items()
                    if not key.startswith("_") or key == "__init__"
                ]
            for label, member_of in candidates:
                plain = (
                    member_of.__func__
                    if isinstance(member_of, (staticmethod, classmethod))
                    else member_of
                )
                function = inspect.unwrap(plain) if callable(plain) else None
                if inspect.isfunction(function):
                    found[f"{function.__module__}.{label}"] = function
    return found


def _kind(annotation: object) -> str | None:
    """What an argument takes, from its annotation; None for what is not a number."""
    text = str(annotation)
    if "Callable" in text or text in ("bool", "str"):
        return None
    if "ArrayLike" in text:
        return "array"
    if text in ("int", "int | None"):
        return "count"
    if text in ("float", "float | None"):
        return "number"
    if "tuple[tuple[float" in text:
        return "pairs"
    if "tuple[float" in text or "Sequence[float]" in text:
        return "numbers"
    return None


def _number_arguments(function: Any) -> dict[str, tuple[str, bool]]:
    """The arguments that take numbers: their kind, and whether None is allowed."""
    arguments = {}
    for name, parameter in inspect.signature(function).parameters.items():
        kind = _kind(parameter.annotation)
        if kind is not None:
            optional = "None" in str(parameter.annotation) or parameter.default is None
            arguments[name] = (kind, optional)
    return arguments


PUBLIC = _public_callables()
TAKE_NUMBERS = {name: f for name, f in PUBLIC.items() if _number_arguments(f)}


def _by_name(name: str) -> dict[str, Any]:
    """The arguments of a function that returns a float or an array: every argument that
    takes numbers, from VALUES, but those left out by default, and CALL_ARGUMENTS."""
    given = CALL_ARGUMENTS.get(name, {})
    parameters = inspect.signature(PUBLIC[name]).parameters.items()
    return {
        argument: given.get(argument, VALUES.get(argument))
        for argument, parameter in parameters
        if argument in given or (_kind(parameter.annotation) and parameter.default is not None)
    }


def _vectorised_call(name: str) -> tuple[Callable[..., Any], dict[str, Any]]:
    function = PUBLIC[name]
    owner = function.__qualname__.split(".")[0] if "." in function.__qualname__ else None
    bound = getattr(INSTANCES[owner], function.__name__) if owner else function
    return bound, _by_name(name)


def _call(name: str) -> tuple[Callable[..., Any], dict[str, Any]]:
    """The callable and a valid set of its arguments that take numbers."""
    if name in CALLS:
        return CALLS[name]()
    return _vectorised_call(name)


def _vectorised() -> list[str]:
    return sorted(
        name
        for name, f in TAKE_NUMBERS.items()
        if f.__annotations__.get("return") == "FloatOrArray"
    )


def test_every_function_that_takes_numbers_is_called_here() -> None:
    vectorised = set(_vectorised())
    assert len(vectorised) >= 90
    missing = sorted(set(TAKE_NUMBERS) - vectorised - set(CALLS) - NOT_INPUTS)
    assert not missing, f"give these a valid call in CALLS: {missing}"
    assert not sorted(set(CALLS) - set(TAKE_NUMBERS)), "CALLS names what is not public"
    unknown = sorted({a for n in vectorised for a, v in _by_name(n).items() if v is None})
    assert not unknown, f"give these arguments a value in VALUES: {unknown}"


CASES = sorted(set(TAKE_NUMBERS) - NOT_INPUTS)


@pytest.mark.parametrize("name", CASES)
def test_the_valid_call_is_valid(name: str) -> None:
    function, kwargs = _call(name)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        warnings.simplefilter("ignore", DeprecationWarning)
        function(**kwargs)


# --------------------------------------------------------------------------- #
# What is not a number
# --------------------------------------------------------------------------- #
HUGE: Final = 10**5000
"""A whole number that no float holds, and of more digits than Python writes (4300)."""
ONE_NUMBER: dict[str, Callable[[Any], Any]] = {
    "text": str,
    "bytes": lambda v: str(v).encode(),
    "None": lambda v: None,
    "True": lambda v: True,
    "numpy True": lambda v: np.True_,
    "complex": complex,
    "numpy complex": np.complex128,
    "masked": np.ma.masked_array,
    "a huge number": lambda v: HUGE,
    "a huge negative number": lambda v: -HUGE,
}


def _arrays(value: Any) -> dict[str, Any]:
    """Arrays of what is not a number, of the shape of ``value`` (two for a number)."""
    values = np.ravel(value) if np.ndim(value) else np.array([value, value])
    numbers = values.tolist()
    return {
        "masked array": np.ma.masked_array(values, mask=[i == 0 for i in range(len(values))]),
        "array of text": np.array([str(x) for x in numbers]),
        "list with None": [*numbers[:-1], None],
        "list with True": [*numbers[:-1], True],
        "array of booleans": np.ones(len(numbers), dtype=bool),
        "array of complex": values + 0j,
        "list with a huge number": [*numbers[:-1], HUGE],
    }


COUNT: dict[str, Callable[[Any], Any]] = {
    "whole float": float,
    "float": lambda v: v + 0.5,
    "text": str,
    "None": lambda v: None,
    "True": lambda v: True,
    "numpy True": lambda v: np.True_,
    "a huge number": lambda v: HUGE,
    "a huge negative number": lambda v: -HUGE,
}
REFUSED = re.compile(r"number|integer|masked")
LONGEST: Final = 500
"""No refusal of a number has more characters, however long what was given is."""
#: The counts that are checked when a simulation uses them (*Scope and limitations*), of
#: which test_a_huge_count_of_the_options_is_refused_by_the_simulation.
CHECKED_LATER: Final = ("rodlift.rodpump.system.SimulationOptions.__init__",)


def _bad_values(kind: str, value: Any, optional: bool) -> dict[str, Any]:
    if kind == "array":  # one value, or an array of them
        first = np.ravel(value)[0].item() if np.ndim(value) else value
        bad = {**{k: make(first) for k, make in ONE_NUMBER.items()}, **_arrays(value)}
    elif kind == "count":
        bad = {k: make(value) for k, make in COUNT.items()}
    elif kind == "number":
        bad = {k: make(value) for k, make in ONE_NUMBER.items()}
    elif kind == "pairs":  # the first number of the first pair
        (first, *rest), *others = value
        bad = {k: ((make(first), *rest), *others) for k, make in ONE_NUMBER.items()}
    elif isinstance(value, (int, float)):  # one number, or one for each of several
        bad = {k: make(value) for k, make in ONE_NUMBER.items()}
    else:  # the first of several
        first, *rest = value
        bad = {k: type(value)([make(first), *rest]) for k, make in ONE_NUMBER.items()}
    if optional:
        bad.pop("None", None)
    return bad


def _is_refused_later(name: str, kind: str, label: str) -> bool:
    return name in CHECKED_LATER and kind == "count" and "huge" in label


ARGUMENTS = [
    (name, argument)
    for name in CASES
    for argument in _number_arguments(PUBLIC[name])
    if argument in _call(name)[1]
]


@pytest.mark.parametrize(
    ("name", "argument"), ARGUMENTS, ids=[f"{n.removeprefix('rodlift.')}:{a}" for n, a in ARGUMENTS]
)
def test_what_is_not_a_number_is_refused(name: str, argument: str) -> None:
    function, kwargs = _call(name)
    kind, optional = _number_arguments(PUBLIC[name])[argument]
    taken = []
    for label, bad in _bad_values(kind, kwargs[argument], optional).items():
        if _is_refused_later(name, kind, label):
            continue
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RodliftWarning)
            warnings.simplefilter("ignore", DeprecationWarning)
            try:
                function(**{**kwargs, argument: bad})
            except InvalidInputError as error:
                text = str(error)
                named = re.search(rf"\b{argument}\b", text) and REFUSED.search(text)
                if named and len(text) <= LONGEST:
                    continue
                taken.append(f"{label}: {text}")
            except Exception as error:  # what the test reports
                taken.append(f"{label}: {type(error).__name__}: {error}")
            else:
                taken.append(f"{label}: accepted")
    assert not taken, "\n".join(taken)


# --------------------------------------------------------------------------- #
# One number (issue #271)
# --------------------------------------------------------------------------- #
# An argument or a field of type ``float`` is one number. An array of one element there
# gave curves of shape (n, 1) in ``torque_analysis`` and a wrong counterbalance in
# ``optimum_counterbalance``; ``np.float32`` took a fluid's arithmetic down to single
# precision. Every such argument is found from its annotation, as above.
ONE = [
    (name, argument)
    for name, argument in ARGUMENTS
    if _number_arguments(PUBLIC[name])[argument][0] == "number"
]
ONE_IDS = [f"{n.removeprefix('rodlift.')}:{a}" for n, a in ONE]
NOT_ONE: dict[str, Callable[[float], Any]] = {
    "list of one": lambda v: [v],
    "tuple of one": lambda v: (v,),
    "array of one": lambda v: np.array([v]),
    "array of two": lambda v: np.array([v, v]),
    "array of one by one": lambda v: np.array([[v]]),
}


def _quietly(function: Callable[..., Any], kwargs: dict[str, Any]) -> Any:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        warnings.simplefilter("ignore", DeprecationWarning)
        return function(**kwargs)


def _same(a: Any, b: Any) -> bool:
    """Whether two results are the same to the bit, of the same types throughout."""
    if type(a) is not type(b):
        return False
    if isinstance(a, float):
        return a == b or (math.isnan(a) and math.isnan(b))
    if isinstance(a, np.ndarray):
        nan = a.dtype.kind in "fc"
        return a.shape == b.shape and a.dtype == b.dtype and np.array_equal(a, b, equal_nan=nan)
    if dataclasses.is_dataclass(a):
        return all(_same(getattr(a, f.name), getattr(b, f.name)) for f in dataclasses.fields(a))
    if isinstance(a, (tuple, list)):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b, strict=True))
    return bool(a == b)


@pytest.mark.parametrize(("name", "argument"), ONE, ids=ONE_IDS)
def test_an_array_is_not_one_number(name: str, argument: str) -> None:
    function, kwargs = _call(name)
    taken = []
    for label, make in NOT_ONE.items():
        try:
            _quietly(function, {**kwargs, argument: make(kwargs[argument])})
        except InvalidInputError as error:
            text = str(error)
            if re.search(rf"\b{argument}\b", text) and "one number" in text:
                continue
            taken.append(f"{label}: {text}")
        except Exception as error:  # what the test reports
            taken.append(f"{label}: {type(error).__name__}: {error}")
        else:
            taken.append(f"{label}: accepted")
    assert not taken, "\n".join(taken)


def _numbers_of_numpy(name: str, argument: str, first: float, put: Callable[[Any], Any]) -> None:
    """The number ``first``, put in ``argument`` by ``put``, as an array of no dimension
    and as a ``np.float32`` gives the result of the same ``float``.

    The same to the bit and of the same types, fields of the input classes included: a
    ``float32`` that stayed one would compute in single precision.
    """
    function, kwargs = _call(name)
    # A float32 of many digits, which single-precision arithmetic would round; the value
    # itself where one so near is refused (as where two numbers have to add up).
    single = np.float32(first * 1.001)
    try:
        _quietly(function, {**kwargs, argument: put(float(single))})
    except InvalidInputError:
        single = np.float32(first)
    for numpy_number, same_float in ((np.array(first), first), (single, float(single))):
        expected = _quietly(function, {**kwargs, argument: put(same_float)})
        result = _quietly(function, {**kwargs, argument: put(numpy_number)})
        assert _same(result, expected), f"{numpy_number!r} and {same_float!r} differ"


@pytest.mark.parametrize(("name", "argument"), ONE, ids=ONE_IDS)
def test_a_number_of_numpy_is_read_as_a_float(name: str, argument: str) -> None:
    _numbers_of_numpy(name, argument, _call(name)[1][argument], lambda x: x)


# The arguments that take several numbers, given as several: their first number.
SEVERAL = [
    (name, argument)
    for name, argument in ARGUMENTS
    if _number_arguments(PUBLIC[name])[argument][0] in ("numbers", "pairs")
    and not isinstance(_call(name)[1][argument], (int, float))
]


@pytest.mark.parametrize(
    ("name", "argument"), SEVERAL, ids=[f"{n.removeprefix('rodlift.')}:{a}" for n, a in SEVERAL]
)
def test_a_number_of_numpy_among_several_is_read_as_a_float(name: str, argument: str) -> None:
    value = _call(name)[1][argument]
    if _number_arguments(PUBLIC[name])[argument][0] == "pairs":
        (first, *rest), *others = value
        _numbers_of_numpy(name, argument, first, lambda x: ((x, *rest), *others))
    else:
        first, *rest = value
        _numbers_of_numpy(name, argument, first, lambda x: type(value)([x, *rest]))


def test_several_numbers_are_kept_as_floats() -> None:
    """Where the numbers are kept, they are kept as a tuple of floats, from an array too."""
    table = rodlift.pvt.PVTTable(
        pressure=np.array([1e6, 5e6, 10e6]),  # type: ignore[arg-type]
        rs=[np.float32(10.0), 40.0, 80.0],  # type: ignore[arg-type]
        bo=(1.05, np.array(1.15), 1.25),  # type: ignore[arg-type]
        bubble_point=np.array(10e6),  # type: ignore[arg-type]
    )
    motion = SurfaceMotion(
        stroke_length=2.5,
        strokes_per_minute=8.0,
        cosine_coefficients=[np.float32(0.5)],  # type: ignore[arg-type]
        sine_coefficients=np.array([0.0]),  # type: ignore[arg-type]
    )
    fluid = BlackOil(
        api=30.0,
        gas_sg=0.75,
        gor=80.0,
        water_cut=0.3,
        correlations=rodlift.pvt.Correlations(dead_oil_viscosity="astm_d341"),
        viscosity_reference=[(np.float32(311.0), 5e-3), (366.0, np.array(1.5e-3))],  # type: ignore[arg-type]
    )
    profile = TemperatureProfile(
        inlet_temperature=350.0,
        outlet_temperature=300.0,
        length=1000.0,
        relaxation_distance=np.array(200.0),  # type: ignore[arg-type]
    )
    sections = TemperatureProfile.for_pipe(
        Pipe((SECTION, SECTION)),
        inlet_temperature=350.0,
        outlet_temperature=300.0,
        relaxation_distance=(np.float32(150.0), np.array(250.0)),  # type: ignore[arg-type]
    )
    for numbers in (
        table.pressure,
        table.rs,
        table.bo,
        motion.cosine_coefficients,
        motion.sine_coefficients,
        *fluid.viscosity_reference,  # type: ignore[misc]
        sections.relaxation_distance,
    ):
        assert type(numbers) is tuple, numbers
        assert all(type(x) is float for x in numbers), numbers
    assert type(table.bubble_point) is float
    assert type(profile.relaxation_distance) is float
    assert len({table, motion, fluid, profile, sections}) == 5  # each can be hashed
    assert fluid.viscosity_reference == ((float(np.float32(311.0)), 5e-3), (366.0, 1.5e-3))


@settings(deadline=None)
@given(
    unbalance=st.floats(-2.0e4, 2.0e4) | st.integers(-20_000, 20_000),
    inertia=st.floats(0.0, 1.0e5),
)
def test_the_torque_of_one_number_of_any_type(unbalance: float, inertia: float) -> None:
    """The structural unbalance (N) and the beam inertia (kg·m²) as a float, an int, a
    NumPy float or an array of no dimension give one torque curve and one moment."""
    expected = rodlift.rodpump.torque_analysis(
        RESULT, UNIT, CRANK, structural_unbalance=float(unbalance), beam_inertia=inertia
    )
    moment = rodlift.rodpump.optimum_counterbalance(
        RESULT, UNIT, structural_unbalance=float(unbalance), beam_inertia=inertia
    )
    forms: tuple[Any, ...] = (unbalance, np.float64(unbalance), np.array(unbalance))
    for value in forms:
        analysis = rodlift.rodpump.torque_analysis(
            RESULT, UNIT, CRANK, structural_unbalance=value, beam_inertia=np.float64(inertia)
        )
        assert analysis.net.shape == RESULT.surface_load.shape
        assert np.array_equal(analysis.net, expected.net)
        zero_d: Any = np.array(inertia)
        assert moment == rodlift.rodpump.optimum_counterbalance(
            RESULT, UNIT, structural_unbalance=value, beam_inertia=zero_d
        )


def test_the_examples_of_issue_271() -> None:
    curves = rodlift.rodpump.torque_analysis(RESULT, UNIT, CRANK, structural_unbalance=100.0)
    zero_d: Any = np.array(100.0)  # one number at run time, an array to a type checker
    for value in (100, np.float64(100.0), zero_d):
        analysis = rodlift.rodpump.torque_analysis(
            RESULT, UNIT, CRANK, structural_unbalance=value, beam_inertia=0.0 * zero_d
        )
        assert analysis.net.shape == curves.net.shape == RESULT.surface_load.shape
        assert np.array_equal(analysis.net, curves.net)
    for criterion in ("equal_peaks", "minimum_load_factor"):
        moment = rodlift.rodpump.optimum_counterbalance(
            RESULT, UNIT, structural_unbalance=100.0, criterion=criterion
        )
        assert moment > 0.0
        assert moment == rodlift.rodpump.optimum_counterbalance(
            RESULT, UNIT, structural_unbalance=zero_d, criterion=criterion
        )
        with pytest.raises(InvalidInputError, match="structural_unbalance must be one number"):
            rodlift.rodpump.optimum_counterbalance(
                RESULT,
                UNIT,
                structural_unbalance=np.array([100.0]),  # type: ignore[arg-type]
                criterion=criterion,
            )
    with pytest.raises(InvalidInputError, match="reservoir_pressure must be one number"):
        LinearIPR(reservoir_pressure=np.array([2.0e7, 2.1e7]), productivity_index=1.0e-10)  # type: ignore[arg-type]
    with pytest.raises(InvalidInputError, match="reservoir_pressure must be one number"):
        VogelIPR(reservoir_pressure=np.array([2.0e7, 2.1e7]), max_rate_undamaged=2.0e-3)  # type: ignore[arg-type]
    with pytest.raises(InvalidInputError, match="constant must be one number"):
        rodlift.rodpump.critical_pumping_speed(2.0, constant=np.array([0.7]))  # type: ignore[call-overload]
    with pytest.raises(InvalidInputError, match="cbe must be one number"):
        rodlift.rodpump.max_moment_from_cbe(UNIT, np.array([4.0e4]))  # type: ignore[arg-type]
    rod = RodSection(length=np.float32(1000.3), diameter=np.array(0.019))  # type: ignore[arg-type]
    assert type(rod.length) is float
    assert type(rod.area) is float
    assert hash(rod) == hash(RodSection(length=float(np.float32(1000.3)), diameter=0.019))


def test_the_numbers_that_are_taken() -> None:
    """Integers and floats of Python and NumPy, in arrays and in sequences."""
    expected = oil.solution_gor(8e6, 350.0, 30.0, 0.75)
    for pressure in (8_000_000, np.float32(8e6), np.int64(8_000_000), np.array(8e6)):
        assert oil.solution_gor(pressure, 350.0, 30.0, 0.75) == expected
    for pressures in ([8e6, 8e6], (8_000_000, 8e6), np.array([8e6, 8e6], dtype=object)):
        assert np.array_equal(oil.solution_gor(pressures, 350.0, 30.0, 0.75), [expected] * 2)
    # An integer too large for NumPy's integers is a number all the same.
    assert as_array([2**64], "x")[0] == 2.0**64


def test_the_examples_of_issue_423() -> None:
    """The refusal of a number of over 4300 digits was a ``ValueError`` of Python."""
    with pytest.raises(InvalidInputError) as one:
        BlackOil(api=HUGE, gas_sg=0.7, gor=60.0)
    assert str(one.value) == (
        "api must be one number that a float can hold, got <an integer of about 5000 digits>"
    )
    inflow = LinearIPR(reservoir_pressure=2.0e7, productivity_index=1.0e-9)
    for points, said in (
        (-HUGE, "points must be at least 2, got <a negative integer of about 5000 digits>"),
        (
            HUGE,
            "points must be an integer that 64 bits hold, got <an integer of about 5000 digits>",
        ),
        (2**63, "points must be an integer that 64 bits hold, got 9223372036854775808"),
        (-3, "points must be at least 2, got -3"),
    ):
        with pytest.raises(InvalidInputError) as count:
            operating_point(inflow, lambda rate: 1.0e7 + 0.0 * rate, points=points)
        assert str(count.value) == said
    # A converter left a number beyond a float to an ``OverflowError`` of NumPy.
    beyond = "p must be a number that a float can hold, or an array of them, got"
    with pytest.raises(InvalidInputError) as alone:
        units.psi_to_pa(10**400)
    assert str(alone.value) == f"{beyond} 100000000000000000...0000000000000000000"
    with pytest.raises(InvalidInputError) as among:
        units.psi_to_pa([1.0, 2**64, -HUGE])
    assert str(among.value) == (
        f"{beyond} <a negative integer of about 5000 digits> among its values"
    )
    assert units.psi_to_pa(10**300) == 1e300 * units.PSI  # which a float holds


def test_a_number_that_python_was_told_not_to_write_is_refused_all_the_same() -> None:
    """The lowest limit that Python takes is 640 digits (``sys.set_int_max_str_digits``)."""
    limit = sys.get_int_max_str_digits()
    sys.set_int_max_str_digits(sys.int_info.str_digits_check_threshold)
    try:
        with pytest.raises(InvalidInputError, match="got <an integer of about 700 digits>"):
            BlackOil(api=10**700, gas_sg=0.7, gor=60.0)
        with pytest.raises(InvalidInputError, match="got <an integer of about 700 digits>"):
            units.psi_to_pa(10**700)
    finally:
        sys.set_int_max_str_digits(limit)


@pytest.mark.parametrize("name", ["cycles", "points_per_cycle"])
def test_a_huge_count_of_the_options_is_refused_by_the_simulation(name: str) -> None:
    options = SimulationOptions(**{name: HUGE})  # type: ignore[arg-type]
    with pytest.raises(InvalidInputError, match=rf"{name} must be .*<an integer of about 5000"):
        simulate(
            RODS, TUBING, PUMP, MOTION, FLUID, intake_pressure=2.0e6, options=options, **CONDITIONS
        )


def _option(name: str, argument: str) -> Callable[[object], object]:
    """A valid call of a function but for ``argument``, which is not a number."""
    function, kwargs = _call(name)
    return lambda value: function(**{**kwargs, argument: value})


#: What a caller chooses by a name, and what else is written into a message as it was given.
OPTIONS: Final[dict[str, Callable[[Any], object]]] = {
    "correlation": lambda v: rodlift.flow.pressure_gradient(FlowState(**STATE), method=v),
    "fluid property": _option("rodlift.pvt.oil.solution_gor", "method"),
    "unit": _option("rodlift.units.to_si", "unit"),
    "unit of a kind": lambda v: units.to_si(1.0, v, kind="length"),
    "kind": _option("rodlift.units.to_si", "kind"),
    "quantity": units.parse_quantity,
    "rod stress": _option("rodlift.rodpump.design.goodman_allowable_stress", "method"),
    "critical speed": lambda v: rodlift.rodpump.critical_pumping_speed(2.5, geometry=v),
    "pumping unit": lambda v: dataclasses.replace(UNIT, geometry=v),
    "slippage": _option("rodlift.rodpump.slippage.plunger_slippage", "method"),
    "diagnosis": _option("rodlift.rodpump.diagnose.diagnose", "method"),
    "criterion": _option("rodlift.rodpump.torque.optimum_counterbalance", "criterion"),
    "result": lambda v: rodlift.rodpump.torque_analysis(v, UNIT, CRANK),
    "temperature model": _option("rodlift.traverse.march.pressure_traverse", "temperature_model"),
    "limits of a correlation": lambda v: register(inclination=v),
    "one limit of a correlation": lambda v: register(inclination=(v, 0.0)),
    "inputs of a correlation": lambda v: register(required_inputs=v),
    "one input of a correlation": lambda v: register(required_inputs=(v,) * 1000),
    "words on a correlation": lambda v: register(developed_for=[v]),
    "flag of a correlation": lambda v: register(segment_ends=v),
    "name of a correlation": lambda v: rodlift.flow.register_correlation(v, _users_own),
    "correlation to remove": rodlift.flow.unregister_correlation,
    "measured points": lambda v: oil.dead_oil_viscosity(
        330.0,
        30.0,
        method="astm_d341",
        reference=((300.0, *([-1.0] * 10_000)), (350.0, 0.1)),  # type: ignore[call-overload]
    ),
}


@pytest.mark.parametrize(
    "value", [HUGE, -HUGE, "no name " * 10_000], ids=["huge", "negative", "text"]
)
@pytest.mark.parametrize("option", sorted(OPTIONS))
def test_a_refusal_writes_what_it_was_given_in_a_few_words(option: str, value: object) -> None:
    """A name comes with those that are valid, of which the units are the longest list."""
    with pytest.raises(InvalidInputError) as refused:
        OPTIONS[option](value)
    known = len(units._units_by_kind_text()) if option == "unit" else 0
    assert len(str(refused.value)) <= 2 * LONGEST + known


def test_a_masked_array_is_refused_with_the_way_to_pass_it() -> None:
    masked = np.ma.masked_array([8.0e6, 1.0e3, 9.0e6], mask=[False, True, False])
    with pytest.raises(InvalidInputError, match=r"pass pressure\.filled\(np\.nan\)"):
        FLUID.properties(masked, 350.0)
    filled = FLUID.properties(masked.filled(np.nan), 350.0)
    assert np.isnan(filled.rs[1])
    assert filled.rs[0] == FLUID.properties(8.0e6, 350.0).rs


def test_the_examples_of_the_issue() -> None:
    with pytest.raises(InvalidInputError, match="pressure must be a number"):
        FLUID.properties("8e6", 350.0)
    with pytest.raises(InvalidInputError, match="pressure must be a number"):
        oil.solution_gor("abc", 350.0, 30.0, 0.75)
    with pytest.raises(InvalidInputError, match="pressure must be a number"):
        FLUID.properties(None, 350.0)
    with pytest.raises(InvalidInputError, match="p must be a number"):
        units.psi_to_pa(None)
    with pytest.raises(InvalidInputError, match="water_fraction must be a number"):
        liquid.liquid_viscosity(2e-3, 5e-4, True)
    with pytest.raises(InvalidInputError, match="pressure must be a number"):
        gas.z_factor(np.array([8e6 + 1j]), 350.0, 0.75)
    with pytest.raises(InvalidInputError, match="water_cut must be one number"):
        BlackOil(api=30.0, gas_sg=0.75, gor=80.0, water_cut="0.3")  # type: ignore[arg-type]
    with pytest.raises(InvalidInputError, match="water_cut must be one number"):
        BlackOil(api=30.0, gas_sg=0.75, gor=80.0, water_cut=True)
    with pytest.raises(InvalidInputError, match="max_iterations must be an integer"):
        gas.z_factor_dranchuk_abou_kassem(2.0, 1.5, max_iterations=20.0)  # type: ignore[call-overload]
