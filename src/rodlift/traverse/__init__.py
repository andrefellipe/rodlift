"""Pressure and temperature traverses along wells and pipelines.

Examples
--------
>>> from rodlift import units
>>> from rodlift.pvt import BlackOil
>>> from rodlift.traverse import Pipe, pressure_traverse
>>> well = Pipe.vertical_well(depth=2000.0, diameter=0.062)
>>> fluid = BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3)
>>> r = pressure_traverse(
...     well, fluid, liquid_rate=300 / 86400, pressure=1.5e6, start="outlet",
...     inlet_temperature=units.degc_to_k(80), outlet_temperature=units.degc_to_k(30),
...     method="hagedorn_brown_modified", segments=40,
... )
>>> r.status
'ok'
"""

from rodlift.traverse.geometry import Pipe, PipeSection
from rodlift.traverse.march import (
    TraverseResult,
    TraverseStatus,
    flanigan_factor,
    pressure_traverse,
)
from rodlift.traverse.mixture import Rates, flow_state
from rodlift.traverse.temperature import (
    TemperatureModel,
    TemperatureProfile,
    shiu_beggs_relaxation_distance,
)

__all__ = [
    "Pipe",
    "PipeSection",
    "Rates",
    "TemperatureModel",
    "TemperatureProfile",
    "TraverseResult",
    "TraverseStatus",
    "flanigan_factor",
    "flow_state",
    "pressure_traverse",
    "shiu_beggs_relaxation_distance",
]
