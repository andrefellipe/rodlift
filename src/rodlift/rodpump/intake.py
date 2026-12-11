"""Fluid behaviour at the pump intake and inside the pump chamber."""

from __future__ import annotations

import dataclasses
from typing import Final

import numpy as np

from rodlift._deprecate import deprecated
from rodlift._report import collect
from rodlift._typing import FloatArray, FloatOrArray, as_array
from rodlift._validate import require_fraction, require_number, require_numbers
from rodlift.exceptions import InvalidInputError
from rodlift.pvt import BlackOil, FluidProperties
from rodlift.pvt import gas as _gas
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


def _intake_state(
    pressure: float, temperature: float, gas_separation_efficiency: float
) -> tuple[float, float, float]:
    """The state at the intake and the separation, as finite numbers.

    NaN or infinity is refused, as by :func:`~rodlift.rodpump.pump_intake_pressure` and
    :func:`~rodlift.rodpump.discharge_pressure`: a calculation on one well has no value
    that is not known.
    """
    return (
        require_number("pressure", pressure),
        require_number("temperature", temperature),
        require_number("gas_separation_efficiency", gas_separation_efficiency),
    )


def _f(x: FloatOrArray) -> float:
    return float(x)


@deprecated(
    since="0.4.0",
    removal="1.0",
    instead="simulate() compresses the fluid in the pump chamber at its intake composition "
    "and no longer uses it; rodlift.pvt.oil.oil_compressibility() gives the compressibility "
    "of the oil",
)
def liquid_compressibility(
    fluid: BlackOil,
    pressure: float,
    temperature: float,
    *,
    water_compressibility: float = WATER_COMPRESSIBILITY,
) -> float:
    """Isothermal compressibility of the oil-water liquid, 1/Pa.

    .. deprecated:: 0.4.0
        :func:`~rodlift.rodpump.simulate` no longer uses this function: since 0.4.0 the
        fluid in the pump chamber is compressed at the composition it has at the intake,
        the oil with the solution GOR of the intake pressure and not of each chamber
        pressure. :func:`rodlift.pvt.oil.oil_compressibility` gives the compressibility
        of the oil for any solution GOR. This function will be removed in rodlift 1.0.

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
    pressure, temperature, water_compressibility = require_numbers(
        ("pressure", "temperature", "water_compressibility"),
        pressure,
        temperature,
        water_compressibility,
    )
    props = fluid.properties(pressure, temperature)
    co = _f(
        _oil._oil_compressibility(
            pressure,
            temperature,
            fluid.api,
            fluid.gas_sg if fluid.gor > 0 else 0.0,
            _f(props.rs),
            method=fluid.correlations.oil_compressibility,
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


def _chamber_volume(
    fluid: BlackOil, pressure: FloatArray, temperature: float, water_compressibility: float
) -> FloatArray:
    """Volume of the pump-chamber fluid per unit volume of its stock-tank liquid, m³/m³.

    ``fluid`` is the fluid admitted to the pump and ``pressure`` an increasing array of
    chamber pressures (Pa) whose first value is the intake pressure ``p_i``. While both
    valves are closed the fluid keeps the composition it has at the intake: in the
    fraction of a second that the compression or the expansion lasts no gas goes into
    or out of solution [Takacs2015]_. Its free gas follows the real-gas law at the pump
    temperature, the oil the compressibility ``c_o`` with which
    :class:`~rodlift.pvt.BlackOil` compresses an undersaturated oil of its solution GOR
    (its bubble point is the intake pressure, or that of the fluid if lower), the water
    its own compressibility ``c_w``:

    ``v(p) = (1 − f_w) B_o exp(−∫ c_o dp) + f_w B_w exp(−c_w (p − p_i)) + G B_g(p)``

    with the volume factors ``B_o`` and ``B_w`` and the free gas ``G`` (standard volume
    per unit volume of stock-tank liquid) of the intake, and ``f_w`` the water cut. It
    is the volume of a fixed mass of fluid as a function of pressure alone, so a chamber
    that follows it conserves mass.

    An oil taken in above its bubble point is the oil of the fluid model, and its volume
    factor in the chamber is that of the model at every pressure. With a
    :class:`~rodlift.pvt.PVTTable` whose rows go above the bubble point this is the
    table up to its last row, and the integral from there. An oil taken in below the
    bubble point holds less gas than the oil of those rows, and only the correlation
    describes its compression.

    References
    ----------
    .. [Takacs2015] Takacs, G. (2015). *Sucker-Rod Pumping Handbook*. Gulf Professional
       Publishing. Sec. 6.4 (gas interference), Eq. 6.44.
    """
    intake = float(pressure[0])
    props = fluid.properties(intake, temperature)
    fw = fluid.water_cut
    rs = _f(props.rs)
    volume = fw * _f(props.bw) * np.exp(-water_compressibility * (pressure - intake))
    if fw >= 1.0:
        # Water alone: no oil, whose correlations would warn about nothing, and no gas.
        return np.asarray(volume, dtype=float)
    # The oil admitted is saturated at the intake, or is the fluid's own undersaturated
    # oil if its bubble point is lower.
    fluid_bubble_point = _f(fluid.bubble_point(temperature))
    table = fluid.pvt_table
    if table is not None and fluid_bubble_point <= intake < max(table.pressure):
        # The undersaturated oil of the table: its measured volumes, as in the fluid
        # model, and the correlation beyond the last row.
        state = np.full(pressure.shape, 1.0)
        oil = fluid._rs_bo_table(table, pressure, temperature * state, fluid_bubble_point * state)[
            1
        ]
    else:
        bubble_point = min(intake, fluid_bubble_point)
        _, integral = fluid._undersaturated_co(
            pressure,
            np.asarray(intake),
            np.asarray(bubble_point),
            np.asarray(temperature),
            rs,
            True,
        )
        oil = _f(props.bo) * np.exp(-integral)
    volume = (1.0 - fw) * oil + volume
    free = max((fluid.gor - rs) * (1.0 - fw) - _f(props.rw) * fw, 0.0)
    if free > 0.0:
        # The composition of the gas was checked when the fluid was created.
        gas = (_f(props.free_gas_sg), fluid.y_n2, fluid.y_co2, fluid.y_h2s)
        z = _gas._z_factor(pressure, as_array(temperature), *(as_array(x) for x in gas))
        volume = volume + free * np.asarray(_gas._gas_fvf(pressure, temperature, z), dtype=float)
    return np.asarray(volume, dtype=float)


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

    Raises
    ------
    InvalidInputError
        If ``pressure`` or ``temperature`` is not a finite number, or
        ``gas_separation_efficiency`` is not within 0 to 1.

    Examples
    --------
    Venting 60 % of the free gas at a 1.5 MPa, 340 K intake:

    >>> from rodlift.pvt import BlackOil
    >>> fluid = BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.4)
    >>> admitted = pump_fluid(fluid, 1.5e6, 340.0, gas_separation_efficiency=0.6)
    >>> round(admitted.gor, 1)
    11.3
    """
    pressure, temperature, gas_separation_efficiency = _intake_state(
        pressure, temperature, gas_separation_efficiency
    )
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
    with collect():
        # A PVT table then holds more solution gas than the admitted fluid carries, on
        # purpose: Rs is limited to the lowered GOR, and what the fluid says of it is
        # not passed on.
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

    Raises
    ------
    InvalidInputError
        If ``pressure`` or ``temperature`` is not a finite number, or
        ``gas_separation_efficiency`` is not within 0 to 1.

    Examples
    --------
    >>> from rodlift.pvt import BlackOil
    >>> fluid = BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.4)
    >>> round(free_gas_fraction(fluid, 1.5e6, 340.0), 2)
    0.39
    >>> round(free_gas_fraction(fluid, 1.5e6, 340.0, gas_separation_efficiency=0.6), 2)
    0.21
    """
    pressure, temperature, gas_separation_efficiency = _intake_state(
        pressure, temperature, gas_separation_efficiency
    )
    require_fraction("gas_separation_efficiency", gas_separation_efficiency)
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

    Raises
    ------
    InvalidInputError
        If ``pressure``, ``temperature`` or ``displacement`` is not a finite number,
        ``displacement`` is negative, or ``gas_separation_efficiency`` is not within 0
        to 1.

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
    pressure, temperature, gas_separation_efficiency = _intake_state(
        pressure, temperature, gas_separation_efficiency
    )
    displacement = require_number("displacement", displacement)
    require_fraction("gas_separation_efficiency", gas_separation_efficiency)
    if displacement < 0.0:
        msg = f"displacement must be non-negative, got {displacement!r}"
        raise InvalidInputError(msg)
    props = fluid.properties(pressure, temperature)
    r = _free_gas_per_liquid(props, fluid, gas_separation_efficiency)
    fw = fluid.water_cut
    liquid_fvf = _f(props.bo) * (1.0 - fw) + _f(props.bw) * fw
    return displacement / ((1.0 + r) * liquid_fvf)
