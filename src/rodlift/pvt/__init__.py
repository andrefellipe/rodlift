"""Fluid properties (PVT) for black-oil systems.

Submodules
----------
:mod:`rodlift.pvt.oil`
    Solution GOR, bubble point, oil FVF, compressibility and viscosity correlations.
:mod:`rodlift.pvt.gas`
    Pseudo-critical properties, z-factor, gas FVF, density and viscosity.
:mod:`rodlift.pvt.water`
    Gas solubility in water, water FVF and viscosity.
:mod:`rodlift.pvt.liquid`
    Oil-water mixture viscosity and gas-liquid surface tension.

The :class:`BlackOil` model combines them into a single fluid description.
"""

from rodlift.pvt import gas, liquid, oil, water
from rodlift.pvt.black_oil import BlackOil, Correlations, FluidProperties, PVTTable
from rodlift.pvt.oil import Separator

__all__ = [
    "BlackOil",
    "Correlations",
    "FluidProperties",
    "PVTTable",
    "Separator",
    "gas",
    "liquid",
    "oil",
    "water",
]
