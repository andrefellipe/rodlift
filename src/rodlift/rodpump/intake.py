"""Fluid behaviour at the pump intake and inside the pump chamber."""

from __future__ import annotations

import dataclasses
import warnings
from typing import Final

from rodlift._typing import FloatOrArray
from rodlift._validate import require_finite
from rodlift.exceptions import InvalidInputError, RodliftWarning
from rodlift.pvt import BlackOil, FluidProperties
from rodlift.pvt import oil as _oil

__all__ = [
    "WATER_COMPRESSIBILITY",
    "free_gas_fraction",
    "liquid_compressibility",
    "pump_fluid",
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

    Parameters
    ----------
    fluid
        Produced fluid (its water cut weights the two liquids).
    pressure
        Absolute pressure, Pa.
    temperature
        Temperature, K.
    water_compressibility
        Isothermal compressibility of the water, 1/Pa.

    Returns
    -------
    float
        Isothermal compressibility of the liquid at ``pressure`` and ``temperature``,
        1/Pa (an oil compressibility below zero is taken as zero).
    """
    props = fluid.properties(pressure, temperature)
    return _liquid_compressibility(props, fluid, pressure, temperature, water_compressibility)


def _liquid_compressibility(
    props: FluidProperties,
    fluid: BlackOil,
    pressure: float,
    temperature: float,
    water_compressibility: float,
) -> float:
    """:func:`liquid_compressibility` from already evaluated fluid properties."""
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


def pump_fluid(
    fluid: BlackOil, pressure: float, temperature: float, *, gas_separation_efficiency: float
) -> BlackOil:
    """Fluid admitted to the pump after downhole gas separation.

    Only gas that is free at the pump intake can be separated: the separator vents the
    fraction ``gas_separation_efficiency`` of the free gas up the casing, and the gas
    still dissolved in the oil and water stays with the liquid. The returned fluid is
    ``fluid`` with its producing GOR lowered by the vented gas,
    ``R' = R − E_s · (free gas per stock-tank oil)``, i.e. ``R' = R_s + (1 − E_s)(R − R_s)``
    for oil alone (a material balance of the gas). The gas gravity is kept: in the
    black-oil correlations it also sets the solution GOR, so a mass-balanced gravity
    would change the dissolved gas; the free gas in the pump then differs from
    ``(1 − E_s)`` times the intake value by about 1 % (its gravity split shifts
    slightly). It is the fluid that
    goes through the pump and up the tubing; its free gas at any pressure is then in
    equilibrium with the gas admitted.

    Parameters
    ----------
    fluid
        Produced fluid.
    pressure, temperature
        Conditions at the pump intake (Pa absolute, K).
    gas_separation_efficiency
        Fraction of the free gas at the intake vented to the casing, 0-1.

    Returns
    -------
    BlackOil
        ``fluid`` with its producing GOR (standard m³/m³ of stock-tank oil) lowered by
        the vented gas; ``fluid`` itself when no gas is vented (zero efficiency, no
        free gas at the intake, a dead oil or water alone).

    Examples
    --------
    Venting 60 % of the free gas at a 1.5 MPa, 340 K intake:

    >>> from rodlift.pvt import BlackOil
    >>> fluid = BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.4)
    >>> admitted = pump_fluid(fluid, 1.5e6, 340.0, gas_separation_efficiency=0.6)
    >>> round(admitted.gor, 1)
    11.3
    """
    if not 0.0 <= gas_separation_efficiency <= 1.0:
        msg = "gas_separation_efficiency must be in [0, 1]"
        raise InvalidInputError(msg)
    fw = fluid.water_cut
    if gas_separation_efficiency == 0.0 or fluid.gor <= 0.0 or fw >= 1.0 - 1e-5:
        return fluid
    props = fluid.properties(pressure, temperature)
    free = max((fluid.gor - _f(props.rs)) * (1.0 - fw) - _f(props.rw) * fw, 0.0)
    vented = gas_separation_efficiency * free / (1.0 - fw)
    if vented <= 0.0:
        return fluid
    with warnings.catch_warnings():
        # A PVT table then holds more solution gas than the admitted fluid carries, on
        # purpose: Rs is limited to the lowered GOR.
        warnings.simplefilter("ignore", RodliftWarning)
        return dataclasses.replace(fluid, gor=fluid.gor - vented)


def free_gas_fraction(
    fluid: BlackOil, pressure: float, temperature: float, *, gas_separation_efficiency: float = 0.0
) -> float:
    """No-slip free-gas volume fraction entering the pump.

    Parameters
    ----------
    fluid
        Produced fluid.
    pressure, temperature
        Conditions at the pump intake (Pa absolute, K).
    gas_separation_efficiency
        Downhole gas-separation efficiency (fraction of free gas vented to the casing),
        0-1.

    Returns
    -------
    float
        Free-gas volume over the total (gas + oil + water) volume at intake conditions,
        after separation, as a fraction 0-1 (0 for water alone).

    Examples
    --------
    >>> from rodlift.pvt import BlackOil
    >>> fluid = BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.4)
    >>> round(free_gas_fraction(fluid, 1.5e6, 340.0), 2)
    0.39
    >>> round(free_gas_fraction(fluid, 1.5e6, 340.0, gas_separation_efficiency=0.6), 2)
    0.21
    """
    if fluid.water_cut >= 1.0 - 1e-5:
        return 0.0
    props = fluid.properties(pressure, temperature)
    return _free_gas_fraction(props, fluid, gas_separation_efficiency)


def _free_gas_fraction(props: FluidProperties, fluid: BlackOil, separation: float) -> float:
    """:func:`free_gas_fraction` from already evaluated fluid properties."""
    r = _free_gas_per_liquid(props, fluid, separation)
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

    Parameters
    ----------
    fluid
        Produced fluid (before downhole separation).
    pressure, temperature
        Conditions at the pump intake (Pa absolute, K).
    displacement
        Volume displaced by the pump per unit time, m³/s at pump conditions (≥ 0), e.g.
        ``pump_displacement`` of :class:`~rodlift.rodpump.RodPumpResult`.
    gas_separation_efficiency
        Fraction of the free gas at the intake vented to the casing, 0-1.

    Returns
    -------
    float
        Liquid rate (oil + water) at stock-tank conditions, m³/s.

    Examples
    --------
    A displacement of 40 m³/d, without and with a downhole gas separator:

    >>> from rodlift.pvt import BlackOil
    >>> fluid = BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.4)
    >>> q = surface_liquid_rate(fluid, 1.5e6, 340.0, 40.0 / 86400)
    >>> round(q * 86400, 1)  # m³/d
    23.4
    >>> q = surface_liquid_rate(
    ...     fluid, 1.5e6, 340.0, 40.0 / 86400, gas_separation_efficiency=0.6
    ... )
    >>> round(q * 86400, 1)
    30.6
    """
    require_finite("displacement", displacement)
    if displacement < 0.0:
        msg = f"displacement must be non-negative, got {displacement!r}"
        raise InvalidInputError(msg)
    props = fluid.properties(pressure, temperature)
    r = _free_gas_per_liquid(props, fluid, gas_separation_efficiency)
    fw = fluid.water_cut
    liquid_fvf = _f(props.bo) * (1.0 - fw) + _f(props.bw) * fw
    return displacement / ((1.0 + r) * liquid_fvf)
