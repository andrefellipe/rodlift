"""Fluid behaviour at the pump intake and inside the pump chamber."""

from __future__ import annotations

from typing import Final

from rodlift._typing import FloatOrArray
from rodlift._validate import require_finite
from rodlift.pvt import BlackOil, FluidProperties
from rodlift.pvt import oil as _oil

__all__ = [
    "WATER_COMPRESSIBILITY",
    "free_gas_fraction",
    "liquid_compressibility",
    "surface_liquid_rate",
]

WATER_COMPRESSIBILITY: Final = 4.9e-10
"""Default isothermal compressibility of produced water, 1/Pa."""


def _f(x: FloatOrArray) -> float:
    return float(x)


def liquid_compressibility(
    fluid: BlackOil,
    pressure: float,
    temperature: float,
    *,
    water_compressibility: float = WATER_COMPRESSIBILITY,
) -> float:
    """Isothermal compressibility of the oil-water liquid, 1/Pa.

    Volume-weighted (by water cut) average of the oil compressibility — from the
    fluid's compressibility correlation evaluated with the oil's solution GOR at this
    pressure — and the water compressibility.
    """
    props = fluid.properties(pressure, temperature)
    rs = _f(props.rs)
    corr = fluid.correlations
    co = _f(
        _oil.oil_compressibility(
            pressure,
            temperature,
            fluid.api,
            fluid.gas_sg if fluid.gor > 0 else 0.0,
            rs,
            method=corr.oil_compressibility,
            separator=fluid.separator,
        )
    )
    fw = fluid.water_cut
    return max(co, 0.0) * (1.0 - fw) + water_compressibility * fw  # fitted co can be < 0


def _free_gas_per_liquid(props: FluidProperties, fluid: BlackOil, separation: float) -> float:
    """In-situ free-gas volume per in-situ liquid volume after downhole separation."""
    fw = fluid.water_cut
    rs, rw = _f(props.rs), _f(props.rw)
    bo, bw, bg = _f(props.bo), _f(props.bw), _f(props.bg)
    gas = max((fluid.gor - rs) * (1.0 - fw) - rw * fw, 0.0) * (1.0 - separation) * bg
    liquid = bo * (1.0 - fw) + bw * fw
    return gas / liquid


def free_gas_fraction(
    fluid: BlackOil, pressure: float, temperature: float, *, gas_separation_efficiency: float = 0.0
) -> float:
    """No-slip free-gas volume fraction entering the pump.

    Parameters
    ----------
    fluid
        Produced fluid.
    pressure, temperature
        Conditions at the pump intake (Pa, K).
    gas_separation_efficiency
        Downhole gas-separation efficiency (fraction of free gas vented to the casing).
    """
    if fluid.water_cut >= 1.0 - 1e-5:
        return 0.0
    props = fluid.properties(pressure, temperature)
    r = _free_gas_per_liquid(props, fluid, gas_separation_efficiency)
    return r / (1.0 + r)


def surface_liquid_rate(
    fluid: BlackOil,
    pressure: float,
    temperature: float,
    displacement: float,
    *,
    gas_separation_efficiency: float = 0.0,
) -> float:
    """Stock-tank liquid rate delivered by a pump displacement, m³/s.

    The displaced volume (``displacement``, m³/s at pump conditions) is shared between
    free gas and liquid; the liquid part is converted to stock-tank conditions.
    """
    require_finite("displacement", displacement)
    if displacement < 0.0:
        msg = f"displacement must be non-negative, got {displacement!r}"
        raise ValueError(msg)
    props = fluid.properties(pressure, temperature)
    r = _free_gas_per_liquid(props, fluid, gas_separation_efficiency)
    fw = fluid.water_cut
    liquid_fvf = _f(props.bo) * (1.0 - fw) + _f(props.bw) * fw
    return displacement / ((1.0 + r) * liquid_fvf)
