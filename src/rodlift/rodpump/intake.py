"""Fluid behaviour at the pump intake and inside the pump chamber."""

from __future__ import annotations

import dataclasses
import math
from typing import Final

import numpy as np
from numpy.typing import NDArray

from rodlift import units
from rodlift._report import collect
from rodlift._typing import FloatArray, FloatOrArray, as_array
from rodlift._validate import require_fraction, require_number
from rodlift.exceptions import CorrelationDomainError, InvalidInputError
from rodlift.pvt import BlackOil, FluidProperties
from rodlift.pvt import gas as _gas
from rodlift.pvt.black_oil import _NO_FREE_GAS, _WATER_ALONE

__all__ = [
    "WATER_COMPRESSIBILITY",
    "free_gas_fraction",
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


def _free_gas_per_liquid(props: FluidProperties, fluid: BlackOil, separation: float) -> float:
    """In-situ free-gas volume per in-situ liquid volume after downhole separation."""
    fw = fluid.water_cut
    rs, rw = _f(props.rs), _f(props.rw)
    bo, bw, bg = _f(props.bo), _f(props.bw), _f(props.bg)
    gas = max((fluid.gor - rs) * (1.0 - fw) - rw * fw, 0.0) * (1.0 - separation) * bg
    liquid = bo * (1.0 - fw) + bw * fw
    return gas / liquid


def _chamber_volume(
    fluid: BlackOil,
    pressure: FloatArray,
    temperature: float,
    water_compressibility: float,
    fillage: float = 1.0,
) -> FloatArray:
    """Volume of the pump-chamber fluid per unit volume of its stock-tank liquid, m³/m³.

    ``fluid`` is the fluid admitted to the pump and ``pressure`` an increasing array of
    chamber pressures (Pa) whose first value is the intake pressure ``p_i``. While both
    valves are closed the fluid keeps the composition it has at the intake: in the
    fraction of a second that the compression or the expansion lasts no gas goes into or
    out of solution ([Takacs2015]_, §6.4, Eq. 6.44). Its free gas follows the real-gas
    law at the pump temperature, the oil the compressibility ``c_o`` with which
    :class:`~rodlift.pvt.BlackOil` compresses an undersaturated oil of its solution GOR
    (its bubble point is the intake pressure, or that of the fluid if lower), the water
    its own compressibility ``c_w``:

    ``v(p) = (1 − f_w) B_o exp(−∫ c_o dp) + f_w B_w exp(−c_w (p − p_i)) + G B_g(p)``

    with the volume factors ``B_o`` and ``B_w`` and the free gas ``G`` (standard volume
    per unit volume of stock-tank liquid) of the intake, and ``f_w`` the water cut. It
    is the volume of a fixed mass of fluid as a function of pressure alone, so a chamber
    that follows it conserves mass.

    A pump that fills partly takes in gas besides that fluid. Of the volume that comes
    in at the intake pressure, the fraction ``fillage`` (``φ``) is the fluid above, and
    the rest is gas at that pressure, of the gravity of the free gas of the intake, or of
    the first gas that is free below the intake pressure where none is free there
    (:func:`_fillage_gas_sg`). It is compressed like the free gas of the fluid, and none
    of it goes into solution:

    ``v_φ(p) = v(p) + v(p_i) (1 − φ)/φ · B_g(p)/B_g(p_i)``

    The gas of gas interference and the low-pressure gas of a fluid pound are so one
    gas, at different intake pressures ([Takacs2015]_, §6.4.2.3.1, pp. 479-487).

    An oil taken in above its bubble point is the oil of the fluid model, and its volume
    factor in the chamber is that of the model at every pressure. With a
    :class:`~rodlift.pvt.PVTTable` whose rows go above the bubble point this is the
    table up to its last row, and the integral from there. An oil taken in below the
    bubble point holds less gas than the oil of those rows, and only the correlation
    describes its compression.

    References
    ----------
    .. [Takacs2015] Takacs, G. (2015). *Sucker-Rod Pumping Handbook*. Gulf Professional
       Publishing, Waltham, MA.
    """
    return _chamber_fluid(fluid, pressure, temperature, water_compressibility, fillage)[0]


def _chamber_fluid(
    fluid: BlackOil,
    pressure: FloatArray,
    temperature: float,
    water_compressibility: float,
    fillage: float = 1.0,
) -> tuple[FloatArray, float]:
    """The volume of the pump-chamber fluid, and the liquid part of it at the intake.

    The volume is that of :func:`_chamber_volume`, which says what the fluid is. The
    second number is the oil and the water of the fluid at the intake pressure over
    that volume there: the liquid fraction of what the pump takes in, between 0 and 1.
    """
    intake = float(pressure[0])
    props = fluid.properties(intake, temperature)
    fw = fluid.water_cut
    rs = _f(props.rs)
    volume = fw * _f(props.bw) * np.exp(-water_compressibility * (pressure - intake))
    # Water alone has no oil, whose correlations would warn about nothing, and no gas
    # of its own.
    if fw < 1.0:
        # The oil admitted is saturated at the intake, or is the fluid's own
        # undersaturated oil if its bubble point is lower.
        # The temperature was checked by the properties above: not a second time here.
        fluid_bubble_point = _f(fluid._bubble_point_at(as_array(temperature)))
        table = fluid.pvt_table
        if table is not None and (
            fluid_bubble_point <= intake < fluid._last_row(table, fluid_bubble_point)
        ):
            # The undersaturated oil of the table: its measured volumes, as in the fluid
            # model, and the correlation beyond the last row.
            state = np.full(pressure.shape, 1.0)
            oil = fluid._rs_bo_table(
                table, pressure, temperature * state, fluid_bubble_point * state
            )[1]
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
    liquid = float(volume[0])
    gas_fvf: FloatArray | None = None
    if fw < 1.0:
        free = max((fluid.gor - rs) * (1.0 - fw) - _f(props.rw) * fw, 0.0)
        if free > 0.0:
            gas_fvf = _free_gas_fvf(fluid, _f(props.free_gas_sg), pressure, temperature)
            volume = volume + free * gas_fvf
    # Of the fluid, at the intake; of what the pump takes in, the fillage's share of it
    # (so that a fluid without free gas has the fillage itself, to the last bit).
    liquid_fraction = liquid / float(volume[0])
    if fillage < 1.0:
        gas_sg = _fillage_gas_sg(fluid, props, intake, temperature)
        if gas_fvf is None or gas_sg != _f(props.free_gas_sg):
            gas_fvf = _free_gas_fvf(fluid, gas_sg, pressure, temperature)
        at_intake = float(volume[0])
        volume = volume + at_intake * ((1.0 - fillage) / fillage) * (gas_fvf / gas_fvf[0])
        liquid_fraction *= fillage
    return np.asarray(volume, dtype=float), liquid_fraction


def _free_gas_fvf(
    fluid: BlackOil, gas_sg: float, pressure: FloatArray, temperature: float
) -> FloatArray:
    """Volume factor of a gas of the chamber at its pressures, m³/m³.

    ``gas_sg`` is the gravity that the gas has at the intake, that of the free gas of
    the fluid there or that of the gas of the fillage (:func:`_fillage_gas_sg`): it
    keeps that gravity, has the non-hydrocarbon components of the gas of the fluid, and
    follows the real-gas law at the pump temperature.
    """
    # The composition of the gas was checked when the fluid was created.
    gas = (gas_sg, fluid.y_n2, fluid.y_co2, fluid.y_h2s)
    z = _gas._z_factor(pressure, as_array(temperature), *(as_array(x) for x in gas))
    return np.asarray(_gas._gas_fvf(pressure, temperature, z), dtype=float)


def _gas_is_free(fluid: BlackOil, rs: FloatOrArray, rw: FloatOrArray) -> NDArray[np.bool_]:
    """Whether the fluid has free gas where its oil holds ``rs`` and its water ``rw`` (m³/m³).

    As the fluid model tells it, by the operations of
    :meth:`~rodlift.pvt.BlackOil._gas_gravities`: what rounding leaves of the produced
    gas, when all of it is in solution, is not free gas.
    """
    fw = fluid.water_cut
    fo = 1.0 - fw
    total = fo * fluid.gor
    free = total - (rs * fo + rw * fw)
    return np.asarray(free > _NO_FREE_GAS * total)


_FIRST_GAS_STATES: Final = 64
"""Pressures at which :func:`_fillage_gas_sg` asks the fluid in one pass of its search."""
_FIRST_GAS_PASSES: Final = 8
"""Passes of that search at most. Each one leaves a 64th of the interval of the one
before, in the logarithm of the pressure: after eight, from the standard pressure to a
thousand times it, less than a part in 10¹³ of the pressure."""


def _fillage_gas_sg(
    fluid: BlackOil, props: FluidProperties, pressure: float, temperature: float
) -> float:
    """Gravity of the gas that fills the rest of a pump that fills partly (air = 1).

    ``props`` are the properties of ``fluid`` at the intake, ``pressure`` (Pa) and
    ``temperature`` (K). Where the fluid has free gas there, the gas of the fillage is
    that gas, with the gravity that the fluid model gives it.

    Where it has none, the gas is the first that the fluid gives up as the pressure
    falls from the intake, at the pump temperature: the limit from below of the gravity
    above, so that the chamber does not jump where the intake pressure passes the
    pressure of the first free gas. (The fluid model reports the gravity of all the gas
    where none is free, and the first free gas is the lightest that the fluid can hold
    wherever Katz's gravity of the gas in solution is above that of all the gas: see
    :meth:`~rodlift.pvt.BlackOil._first_free_gas_sg`.) That gravity follows from the gas
    that the oil holds where the first gas is free: all the produced gas without water,
    and less with water, which holds part of what the oil has given up. The pressure of
    the first free gas is looked for only where it decides, and down to the standard
    pressure, below which the water holds no gas: the oil holds there no more than at
    the intake, and where that and an oil without gas give the same gravity, that is
    the answer. A fluid of which no gas is free at the standard pressure has an oil that
    holds all the gas, at the intake as well.

    A fluid without gas, of a GOR of 0 or water alone, has no gas to give up: the gas of
    the fillage has its ``gas_sg``, which is then the gravity of the gas of the annulus.
    """
    rs = _f(props.rs)
    if not fluid._produces_gas or _gas_is_free(fluid, rs, _f(props.rw)):
        return _f(props.free_gas_sg)
    first = fluid._first_free_gas_sg(rs)
    if fluid.water_cut <= 0.0 or fluid._first_free_gas_sg(0.0) == first:
        return first
    low, high = units.P_STANDARD, pressure
    for _ in range(_FIRST_GAS_PASSES):
        states = np.geomspace(low, high, _FIRST_GAS_STATES + 1)[:-1]
        with collect():
            # What the fluid says of states that the pump does not see is not passed on.
            there = fluid.properties(states, temperature)
        held = as_array(there.rs)
        free = np.flatnonzero(_gas_is_free(fluid, held, as_array(there.rw)))
        if free.size == 0:
            break
        top = int(free[-1])  # the highest of these pressures with free gas
        low = float(states[top])
        if top + 1 < states.size:
            high = float(states[top + 1])
            first = fluid._first_free_gas_sg(float(held[top + 1]))
        if fluid._first_free_gas_sg(float(held[top])) == first:
            break
    return first


def _with_gas_of_the_fillage(
    fluid: BlackOil, pressure: float, temperature: float, fillage: float
) -> BlackOil:
    """The fluid that a pump that fills partly sends up the tubing.

    ``fluid`` is the fluid admitted to the pump, ``pressure`` and ``temperature`` are the
    conditions at its intake, and ``fillage`` is below 1. The gas that fills the rest of
    the barrel (see :func:`_chamber_volume`) leaves through the travelling valve with the
    fluid, and is added to its producing GOR, per volume of stock-tank oil: up the tubing
    it is the gas of the fluid, in equilibrium with its oil and its water. Water alone
    has no oil to count the gas by. It is given a trace, a hundred-thousandth of the
    liquid, which carries the gas and changes nothing else: the fluid model has nothing
    to say of the oil of such a fluid. A fluid model without a gas volume at the intake
    raises :class:`~rodlift.exceptions.CorrelationDomainError`: the fluid would otherwise
    be refused for a GOR that is not a number, which the caller did not give.
    """
    fw = fluid.water_cut
    props = fluid.properties(pressure, temperature)
    liquid = _f(props.bo) * (1.0 - fw) + _f(props.bw) * fw
    at_intake = liquid * (1.0 + _free_gas_per_liquid(props, fluid, 0.0))
    gas_sg = _fillage_gas_sg(fluid, props, pressure, temperature)
    bg = _f(props.bg)
    if gas_sg != _f(props.free_gas_sg):
        # No gas is free at the intake: the gas of the fillage is not the gas whose
        # volume factor the fluid model reports there.
        bg = float(_free_gas_fvf(fluid, gas_sg, np.array([pressure]), temperature)[0])
    # Standard volume of the gas of the fillage per unit volume of stock-tank liquid.
    gas = at_intake * ((1.0 - fillage) / fillage) / bg
    if not math.isfinite(gas):
        msg = (
            f"the fluid model has no value at the pump intake ({pressure:.6g} Pa, "
            f"{temperature:.6g} K): the gas that fills the rest of the pump there, which "
            f"goes up the tubing, is {gas!r} standard volumes for each volume of "
            "stock-tank liquid. The warnings of the fluid model say where it failed"
        )
        raise CorrelationDomainError(msg)
    if fluid._is_water_alone:
        gor, fw = (fluid.gor * (1.0 - fw) + gas) / (1.0 - _WATER_ALONE), _WATER_ALONE
    else:
        gor = fluid.gor + gas / (1.0 - fw)
    with collect():
        # What the fluid says when its GOR is no longer that of its PVT table is not
        # passed on, as in pump_fluid: the table keeps its solution gas, and the rest of
        # the gas is free.
        return dataclasses.replace(fluid, gor=gor, water_cut=fw)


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
        free gas at the intake, a dead oil, or water alone, which is a water cut of
        0.99999 or more).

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
    if gas_separation_efficiency == 0.0 or fluid.gor <= 0.0 or fluid._is_water_alone:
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
        after separation, as a fraction 0-1 (0 for water alone, a water cut of 0.99999
        or more).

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
    if fluid._is_water_alone:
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
