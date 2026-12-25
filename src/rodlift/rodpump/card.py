"""Reading a pump card: the strokes, the fluid load, the intake pressure and the condition.

A pump card is the load on the bottom rod against the position of the plunger over one
pumping cycle. :func:`~rodlift.rodpump.simulate` predicts one, and
:func:`~rodlift.rodpump.diagnose` computes one from a measured surface card.
:func:`read_pump_card` takes from a card the numbers that Gibbs [Gibbs2012]_ and Takacs
[Takacs2015]_ read from it:

* the **gross stroke** ``S_g``, "the difference of the two extreme positions of the
  plunger's travel" (Takacs p. 478);
* the **fluid load** ``F_f``, the distance between the two load lines of the card (Gibbs
  Fig. 4.8, p. 168), and with the discharge pressure ``p_a`` and the plunger area ``A_p``
  the **intake pressure** ``p_i = p_a − F_f/A_p`` (Gibbs Eq. 4.18a, p. 165; Takacs Eq.
  6.52, p. 498, is the same with the discharge pressure written out);
* the **net stroke** ``S_n``, "the distance traveled by the pump from TV opening to the
  bottom of its stroke" (Gibbs p. 153), and the **fillage** ``S_n/S_g`` (Gibbs Eq. 4.4,
  p. 154; Takacs p. 479);
* with the gravity of the gas and the temperature, the parts of the net stroke that gas
  and liquid take when the travelling valve opens. The gas that the pump holds at the top
  of the stroke, at the intake pressure, is the gas that it holds at the opening, at the
  discharge pressure: ``p_i (S_gas + S_g − S_n)/z_i = p_a S_gas/z_a`` (Gibbs p. 169).
  The **gas stroke** is ``S_gas = −p_i (S_g − S_n)/(p_i − z_i p_a/z_a)`` (Eq. 4.19) and
  the **liquid stroke** ``S_l = S_n − S_gas`` (Eq. 4.20);
* with tubing that is not anchored, the **stretch of the tubing** under the fluid load,
  ``S_t = F_f/k_t`` (Takacs Eq. 6.36, p. 473), where ``k_t = E A_t/L`` is the spring
  constant of tubing of one size. The plunger travels that much further relative to the
  casing than it does in the barrel: for a full pump ``S_n = S_g − S_t``, with the gross
  stroke relative to the casing (Gibbs Eq. 3.42, p. 95). The card is referred to the
  barrel before it is read, point by point: each position less the stretch of the tubing
  under the load of that point.

The books leave the lines and the opening of the valve to the eye: the lines are
"estimated by the analyst and their correct placement requires some experience" (Takacs
p. 478). The rules below are those of this module, and are not in the books:

* **The load lines.** The upper line is the median of the loads over the last tenth of
  the plunger's rise, and the lower line the median over the last tenth of its fall. A
  load counts only on its side of the middle of the card's range of loads, and by the
  distance that the plunger travels at its point. At the end of each stroke the load has
  settled; before it, the load of a simulated card still rings, and a pump that fills
  partly spends much of the fall on the compression of its gas.
* **The opening of the travelling valve.** The position, on the way down, at which the
  load has first come down to the lower line within a small part of the fluid load
  (``opening_load_fraction``, 2 % by default), on the straight line between two points
  of the card. The pressure in the pump there is the discharge pressure less that part
  of ``F_f/A_p``, and the gas law above is written with this pressure in the place of
  ``p_a``: it holds at every point of the compression.
* **The dead space.** The pump that Eq. 4.19 describes has no volume between its valves
  at the bottom of the stroke. With a dead space ``d`` the chamber is ``S_g + d`` long at
  the top of the stroke and ``S_n + d`` at the opening of the valve, and the same gas law
  is applied to all the gas that it holds. Of the mixture at the opening, the plunger
  displaces the length ``S_n``: its liquid is the liquid stroke, and ``S_gas`` is what is
  left of ``S_n``. With ``d = 0`` this is Eq. 4.19.
* **The condition.** A *full pump* where the fillage is ``full_pump_fillage`` (0.95) or
  more. Below it, the fluid load over the largest that the pump can have, ``A_p p_a``,
  tells a *fluid pound* (``fluid_pound_load_ratio``, 0.98, or more: there is next to no
  pressure in the barrel) from *gas interference*. This is what Takacs's sample case
  shows (pp. 481-484): "gas interference and fluid pound, therefore, can be distinguished
  on the basis of the actual pump intake pressure" (p. 484). Friction that the wave
  equation did not take from the card is reported apart, where the fluid load leaves no
  intake pressure, or where the lower load line is below the buoyancy line.

The loads are those of the cards of rodlift: true loads on the bottom rod, with the
buoyancy in them. With the travelling valve open and no friction the load is then not zero
but ``−(p_a − p_atm) A_r``, the pressure in the tubing on the lower end of the bottom rod.
This is the buoyancy line of the card, which ``rod_diameter`` gives; the difference of the
two load lines does not depend on it.

References
----------
.. [Gibbs2012] Gibbs, S.G. (2012). *Rod Pumping: Modern Methods of Design, Diagnosis and
   Surveillance*. ISBN 978-0-9849661-0-3.
.. [Takacs2015] Takacs, G. (2015). *Sucker-Rod Pumping Handbook*. Gulf Professional
   Publishing, Waltham, MA.
"""

from __future__ import annotations

import math
from dataclasses import KW_ONLY, dataclass, field
from typing import Final, Literal, TypeAlias

import numpy as np
from numpy.typing import NDArray

from rodlift import units
from rodlift._kinds import of_kind
from rodlift._report import report
from rodlift._results import Result
from rodlift._typing import ArrayLike, FloatArray, as_array
from rodlift._validate import (
    check_pressure,
    check_temperature,
    require_fraction,
    require_instance,
    require_number,
    require_scale,
)
from rodlift.exceptions import InvalidInputError, SimulationWarning
from rodlift.rodpump.annulus import _checked_gas, _Gas, _z
from rodlift.rodpump.model import Tubing

__all__ = ["PumpCardReading", "PumpCondition", "read_pump_card"]

PumpCondition: TypeAlias = Literal["full_pump", "gas_interference", "fluid_pound"]
"""What a pump card says of its pump: the values of :attr:`PumpCardReading.condition`."""
_Places: TypeAlias = NDArray[np.intp]
"""Points of a card by their index, or the place of each point in an order."""

_MIN_CARD_POINTS: Final = 8
_LINE_PART: Final = 0.10
"""Part of the plunger's rise, and of its fall, at whose end a load line is read."""
_P_ATM: Final = units.P_STANDARD
_NO_AREA: Final = 1.0e-3
"""Part of the rectangle of its ranges of position and load below which the work of a card
is none. The cards of the simulator for a pump whose valves do not open have between
−2.4 and +0.3 millionths of it, and those of a pump that delivers 0.04 or more."""
_ROUNDING: Final = 8.0 * float(np.finfo(float).eps)
"""A stroke in the barrel of this part of the largest position, or less, is the rounding of
the positions, and not a stroke."""


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class PumpCardReading(Result):
    """Result of :func:`read_pump_card`: what one pump card says. SI units.

    Attributes
    ----------
    gross_stroke
        Stroke of the plunger in the barrel, m: the difference of the two extreme
        positions of the card. With tubing that is not anchored, of the card referred to
        the barrel, which is ``plunger_travel`` less ``tubing_stretch`` where the plunger
        is at its top under the fluid load and at its bottom without it.
    net_stroke
        Distance from the opening of the travelling valve to the bottom of the stroke, m.
    fillage
        ``net_stroke/gross_stroke``, a fraction from 0 to 1.
    plunger_travel
        Travel of the plunger relative to the casing, m: the difference of the two extreme
        positions as they were given.
    tubing_stretch
        Stretch of the tubing under the fluid load, m. Zero where the tubing is anchored,
        and where none was given.
    upstroke_load, downstroke_load
        The two load lines of the card, N: the load on the bottom rod with the travelling
        valve closed at the end of the upstroke, and with it open at the end of the
        downstroke.
    fluid_load
        ``upstroke_load − downstroke_load``, N.
    fluid_load_ratio
        The fluid load over the largest that the pump can have, ``A_p p_a``: the fluid
        load with no pressure at the intake. Dimensionless. With 1 or more the intake
        pressure that the card gives is not positive.
    intake_pressure
        Pump intake pressure, ``p_a − F_f/A_p``, Pa (absolute).
    gas_stroke, liquid_stroke
        The parts of the net stroke that gas and liquid take when the travelling valve
        opens, m. NaN where ``gas_sg`` and ``pump_temperature`` were not given, and where
        the intake pressure is not positive.
    condition
        ``"full_pump"``, ``"gas_interference"`` or ``"fluid_pound"``.
    unaccounted_friction
        Whether the card holds loads that the pressures cannot give, as friction that the
        wave equation did not take out of it does: a fluid load that leaves no intake
        pressure (``fluid_load_ratio`` of 1 or more) or, where ``rod_diameter`` was
        given, a lower load line below the buoyancy line by more than
        ``opening_load_fraction`` of the fluid load.
    """

    _: KW_ONLY
    gross_stroke: float = field(metadata=of_kind("length"))
    net_stroke: float = field(metadata=of_kind("length"))
    fillage: float = field(metadata=of_kind("fraction"))
    plunger_travel: float = field(metadata=of_kind("length"))
    tubing_stretch: float = field(metadata=of_kind("length"))
    upstroke_load: float = field(metadata=of_kind("force"))
    downstroke_load: float = field(metadata=of_kind("force"))
    fluid_load: float = field(metadata=of_kind("force"))
    fluid_load_ratio: float = field(metadata=of_kind(None))
    intake_pressure: float = field(metadata=of_kind("pressure"))
    gas_stroke: float = field(metadata=of_kind("length"))
    liquid_stroke: float = field(metadata=of_kind("length"))
    condition: PumpCondition
    unaccounted_friction: bool


def _size(name: str, value: object, *, zero: bool = False) -> float:
    """``value`` as a float: one positive number of a size that the arithmetic holds.

    With ``zero`` it may be zero too.
    """
    number = require_number(name, value, positive=not zero)
    if number < 0.0:
        msg = f"{name} must not be negative, got {number!r}"
        raise InvalidInputError(msg)
    require_scale(name, number, zero=zero)
    return number


def _range(name: str, values: FloatArray, standing: str) -> float:
    """The difference of the extreme positions, or loads, of a card: more than nothing."""
    spread = float(np.ptp(values))
    if spread == 0.0:
        msg = f"{name} is the same at every point of the card: {standing}"
        raise InvalidInputError(msg)
    require_scale(f"the range of {name}", spread)
    return spread


def _checked_card(pump_position: ArrayLike, pump_load: ArrayLike) -> tuple[FloatArray, FloatArray]:
    """The positions and the loads of a pump card as arrays, checked."""
    position = as_array(pump_position, "pump_position")
    load = as_array(pump_load, "pump_load")
    if position.ndim != 1 or position.shape != load.shape or position.size < _MIN_CARD_POINTS:
        msg = (
            "pump_position and pump_load must be 1-D arrays of equal length "
            f"(>= {_MIN_CARD_POINTS})"
        )
        raise InvalidInputError(msg)
    if not (np.all(np.isfinite(position)) and np.all(np.isfinite(load))):
        msg = "the pump card must be finite (no NaN): pump_position and pump_load"
        raise InvalidInputError(msg)
    for name, values in (("pump_position", position), ("pump_load", load)):
        require_scale(f"the largest {name}", float(np.max(np.abs(values))), zero=True)
    _range("pump_position", position, "the plunger does not move")
    _range("pump_load", load, "there is no fluid load to read")
    return position, load


def _stretch_per_load(tubing: Tubing | None, pump_depth: float | None) -> float:
    """Stretch of the tubing for each newton that the plunger takes from it, m/N.

    The reciprocal of the spring constant of Takacs's Eq. 6.36, for tubing of one size
    from the surface to the pump: ``L/(E A_t)``. Zero for anchored tubing.
    """
    depth = None if pump_depth is None else _size("pump_depth", pump_depth)
    if tubing is None:
        if depth is not None:
            msg = "pump_depth is the length of the tubing that stretches: give the tubing too"
            raise InvalidInputError(msg)
        return 0.0
    require_instance("tubing", tubing, Tubing)
    if tubing.anchored:
        return 0.0
    if depth is None:
        msg = "tubing that is not anchored stretches over its length: give pump_depth, m"
        raise InvalidInputError(msg)
    return depth / (tubing.elastic_modulus * tubing.steel_area)


def _checked_gas_state(
    gas_sg: float | None,
    pump_temperature: float | None,
    y_n2: float,
    y_co2: float,
    y_h2s: float,
) -> tuple[float, _Gas] | None:
    """The temperature and the gas of the pump, checked; None where they were not given."""
    fractions = (
        require_number("y_n2", y_n2),
        require_number("y_co2", y_co2),
        require_number("y_h2s", y_h2s),
    )
    if gas_sg is None and pump_temperature is None:
        if any(fractions):
            msg = "y_n2, y_co2 and y_h2s describe the gas of gas_sg: give gas_sg too"
            raise InvalidInputError(msg)
        return None
    if gas_sg is None or pump_temperature is None:
        msg = (
            "gas_sg and pump_temperature are given together: the gas law needs both, and "
            "without them the card is read without its gas"
        )
        raise InvalidInputError(msg)
    temperature = _size("pump_temperature", pump_temperature)
    check_temperature("pump_temperature", temperature)
    return temperature, _checked_gas(_size("gas_sg", gas_sg), *fractions)


def _limits(
    opening_load_fraction: float, full_pump_fillage: float, fluid_pound_load_ratio: float
) -> tuple[float, float, float]:
    """The three limits of a reading as floats, each within what it can be."""
    part = require_number("opening_load_fraction", opening_load_fraction)
    if not 0.0 <= part < 1.0:
        msg = f"opening_load_fraction must be 0 or more and less than 1, got {part!r}"
        raise InvalidInputError(msg)
    full = require_number("full_pump_fillage", full_pump_fillage)
    require_fraction("full_pump_fillage", full)
    pound = require_number("fluid_pound_load_ratio", fluid_pound_load_ratio)
    require_fraction("fluid_pound_load_ratio", pound)
    return part, full, pound


def _places(first: FloatArray | _Places, second: FloatArray | _Places) -> _Places:
    """The place of each pair ``(first[i], second[i])`` among them, equal pairs at one place."""
    order = np.lexsort((second, first))
    a, b = first[order], second[order]
    places = np.empty(order.size, dtype=np.intp)
    places[order] = np.cumsum(np.append(False, (a[1:] != a[:-1]) | (b[1:] != b[:-1])))
    return places


def _first_start(position: FloatArray, load: FloatArray, starts: _Places) -> int:
    """Of several points at which a card may begin, the one whose card comes first.

    The cards that begin at each point are put in the order of their numbers: the
    position and the load of the first point, then of the second, and so on. Two points
    share a place only where their cards are the same. The places of all the points are
    found together, over twice as many points of the cards at each step, and so in
    ``log2`` of the number of points steps at most, each of them one sort.
    """
    place = _places(position, load)
    span = 1
    while span < position.size and np.unique(place[starts]).size < starts.size:
        place = _places(place, np.roll(place, -span))
        span *= 2
    return int(starts[np.argmin(place[starts])])


def _from_the_bottom(position: FloatArray, load: FloatArray) -> tuple[FloatArray, FloatArray]:
    """The card with the bottom of the stroke as its first point, wherever it began.

    The first point is the lowest one that the plunger leaves upward. Where it comes to
    its lowest position more than once, the same one of them is found whatever point the
    card was given from: the one whose card is the first in the order of its numbers.
    """
    lowest = np.min(position)
    starts = np.flatnonzero((position == lowest) & (np.roll(position, -1) > lowest))
    start = int(starts[0]) if starts.size == 1 else _first_start(position, load, starts)
    return np.roll(position, -start), np.roll(load, -start)


def _area(position: FloatArray, load: FloatArray) -> float:
    """The work of a card over its cycle, as a part of the rectangle of its ranges.

    A pump takes work from the rods: its card is travelled with the higher loads on the
    way up. One that is travelled the other way is upside down, or backwards in time, and
    is refused. The card is the one that begins at the bottom of its stroke, so that the
    sum is the same to the last bit wherever the card was given from.
    """
    work = float(np.sum(0.5 * (load + np.roll(load, -1)) * (np.roll(position, -1) - position)))
    part = work / (float(np.ptp(position)) * float(np.ptp(load)))
    if part < -_NO_AREA:
        msg = (
            f"the pump card is travelled the wrong way: its work over the cycle is {work:.4g} "
            "J, and a pump takes work from the rods. pump_position is positive upward, "
            "pump_load is tension, and the points are in their order in time"
        )
        raise InvalidInputError(msg)
    return part


def _weighted_median(values: FloatArray, weights: FloatArray) -> float:
    """The value at which half of the weight is reached, from the smallest value up."""
    order = np.argsort(values, kind="stable")
    reached = np.cumsum(weights[order])
    return float(values[order][int(np.searchsorted(reached, 0.5 * reached[-1]))])


def _load_lines(position: FloatArray, load: FloatArray, top: int) -> tuple[float, float]:
    """The upper and the lower load line of a card that begins at the bottom of its stroke.

    Each is the median of the loads over the last tenth of the plunger's way: up for the
    upper line, down for the lower one. A load counts only on its side of the middle of
    the range of the loads, and by the distance that the plunger travels at its point,
    half of the way from the point before and half of the way to the next one.
    """
    index = np.arange(position.size)
    step = np.abs(np.diff(position, append=position[:1]))
    weight = 0.5 * (step + np.roll(step, 1))
    height = (position - position[0]) / (position[top] - position[0])
    middle = 0.5 * (float(np.min(load)) + float(np.max(load)))
    rise = (index <= top) & (height > 1.0 - _LINE_PART) & (load > middle)
    fall = ((index >= top) | (index == 0)) & (height < _LINE_PART) & (load < middle)
    for found, line, side, stroke in (
        (rise, "upper", "above", "rise"),
        (fall, "lower", "below", "fall"),
    ):
        if not found.any():
            msg = (
                f"the {line} load line cannot be read: over the last tenth of the plunger's "
                f"{stroke} no value of pump_load is {side} the middle of its range, "
                f"{middle:.4g} N"
            )
            raise InvalidInputError(msg)
    return _weighted_median(load[rise], weight[rise]), _weighted_median(load[fall], weight[fall])


def _valve_opening(position: FloatArray, load: FloatArray, top: int, level: float) -> float:
    """Position at which the load, on the way down, is first at ``level`` or below it.

    On the straight line between the point before and that point, and never outside the
    two. The way down ends at the first point of the card, the bottom of the stroke.
    """
    way = np.append(position[top:], position[0])
    loads = np.append(load[top:], load[0])
    first = int(np.argmax(loads <= level))  # there is one: the lower line is a load of the fall
    if first == 0:
        return float(way[0])
    before, here = float(way[first - 1]), float(way[first])
    part = (float(loads[first - 1]) - level) / float(loads[first - 1] - loads[first])
    return min(max(before + part * (here - before), min(before, here)), max(before, here))


def _gas_and_liquid(
    gross_stroke: float, net_stroke: float, dead_space: float, density_ratio: float
) -> tuple[float, float]:
    """The gas stroke and the liquid stroke of a card (Gibbs's Eqs. 4.19 and 4.20).

    ``density_ratio`` is the density of the gas at the intake pressure over its density
    where the valve opens, ``(p_i/z_i)/(p_a/z_a)``. The chamber, ``gross_stroke +
    dead_space`` long at the top of the stroke, holds liquid and gas at the intake
    pressure; ``net_stroke + dead_space`` long at the opening, it holds the same liquid
    and the gas at ``density_ratio`` of its volume. Of that mixture the plunger displaces
    ``net_stroke``. NaN where the gas is no denser at the opening than at the intake.
    """
    if not density_ratio < 1.0:
        return math.nan, math.nan
    at_top, at_opening = gross_stroke + dead_space, net_stroke + dead_space
    liquid_held = (at_opening - density_ratio * at_top) / (1.0 - density_ratio)
    liquid = net_stroke * liquid_held / at_opening if net_stroke > 0.0 else 0.0
    return net_stroke - liquid, liquid


def read_pump_card(
    pump_position: ArrayLike,
    pump_load: ArrayLike,
    *,
    plunger_diameter: float,
    discharge_pressure: float,
    rod_diameter: float | None = None,
    tubing: Tubing | None = None,
    pump_depth: float | None = None,
    gas_sg: float | None = None,
    pump_temperature: float | None = None,
    y_n2: float = 0.0,
    y_co2: float = 0.0,
    y_h2s: float = 0.0,
    dead_space: float = 0.0,
    opening_load_fraction: float = 0.02,
    full_pump_fillage: float = 0.95,
    fluid_pound_load_ratio: float = 0.98,
) -> PumpCardReading:
    """Read a pump card: strokes, fluid load, intake pressure and the condition of the pump.

    The card is that of :func:`~rodlift.rodpump.simulate` (``pump_position`` and
    ``pump_load`` of its result), that of :func:`~rodlift.rodpump.diagnose`, or one of
    another program in the same form. The module says what is read and by which rules.

    Parameters
    ----------
    pump_position
        Position of the plunger over one cycle, m, positive upward. Its points are in
        their order in time; the card may begin at any point of the cycle, and its last
        point is followed by its first.
    pump_load
        Load on the bottom rod at the same points, N: tension positive, buoyancy included
        (a true load), as the cards of rodlift have it. A card of effective loads, which
        are zero with the travelling valve open, is read the same, with
        ``rod_diameter=0`` for its buoyancy line.
    plunger_diameter
        Diameter of the plunger, m.
    discharge_pressure
        Pressure above the plunger, ``p_a``, Pa (absolute): ``discharge_pressure`` of a
        simulation result, or :func:`~rodlift.rodpump.discharge_pressure`.
    rod_diameter
        Diameter of the rod on the plunger, the lowest section of the string, m. It gives
        the buoyancy line of the card, ``−(p_a − p_atm) A_r``, below which the lower load
        line says that the card holds friction; zero for a card of effective loads. By
        default the lower line is not looked at for this.
    tubing
        The tubing. Where it is not anchored, the card is referred to the barrel before
        it is read, and ``pump_depth`` is needed. By default the card is read as it is,
        as with anchored tubing.
    pump_depth
        Length of the tubing from the surface to the pump, m, along the well: the length
        that stretches where the tubing is not anchored.
    gas_sg
        Specific gravity of the free gas in the pump (air = 1). With
        ``pump_temperature`` it gives the gas stroke and the liquid stroke.
    pump_temperature
        Temperature in the pump, K.
    y_n2, y_co2, y_h2s
        Mole fractions of nitrogen, carbon dioxide and hydrogen sulfide in that gas, for
        its z-factor (:func:`rodlift.pvt.gas.z_factor`).
    dead_space
        Distance between the travelling and the standing valve with the plunger at the
        bottom of its stroke, m: ``min_valve_spacing`` of a simulation result. Zero, the
        default, is Gibbs's Eq. 4.19 as it is written.
    opening_load_fraction
        The travelling valve is read as open where the load, on the way down, is within
        this fraction of the fluid load of the lower load line: 0 or more, less than 1.
    full_pump_fillage
        Fillage from which the pump is read as full, a fraction from 0 to 1.
    fluid_pound_load_ratio
        ``fluid_load_ratio`` from which a pump that is not full is read as pounding
        fluid, and below which as held back by gas. From 0 to 1.

    Returns
    -------
    PumpCardReading
        The strokes, the load lines, the fluid load, the intake pressure, the gas and
        the liquid stroke, and the condition.

    Raises
    ------
    InvalidInputError
        The card is not two arrays of one length, of eight points or more and of finite
        numbers. The plunger does not move, or not in the barrel, or the load does not
        change. The card is travelled the wrong way, with the higher loads on the way
        down. A load line cannot be read: at the end of its stroke no load is on its side
        of the middle of the loads. A number is not one, or is beyond what it can be.
        ``pump_depth`` is given without ``tubing``, or tubing that is not anchored
        without ``pump_depth``. One of ``gas_sg`` and ``pump_temperature`` is given
        without the other, or a mole fraction without ``gas_sg``.

    Warns
    -----
    SimulationWarning
        The fluid load leaves no intake pressure: the load lines hold friction, or the
        discharge pressure or the plunger is not that of the card. The gas law cannot
        give the card: the travelling valve opens lower than gas alone would open it, and
        the gas and the liquid stroke are returned as the equations give them, the liquid
        stroke negative. The card has next to no area: neither valve opens (a gas lock),
        and its loads are not a fluid load. The travelling valve opens within the last
        tenth of the fall, where the lower load line is read: a pump that takes in next
        to nothing, and a line that may be too high.
    UnitsWarning
        ``discharge_pressure`` or ``pump_temperature`` looks like a value in another
        unit.
    CorrelationRangeWarning
        The z-factor of the gas was evaluated outside the range of its correlation.

    Examples
    --------
    A card of eight points, of a pump whose travelling valve opens half of the way down:

    >>> import numpy as np
    >>> from rodlift.rodpump import read_pump_card
    >>> position = np.array([0.0, 0.0, 1.0, 2.0, 1.5, 1.0, 0.5, 0.25])
    >>> load = np.array([0.0, 18e3, 18e3, 18e3, 9e3, 0.0, 0.0, 0.0])
    >>> reading = read_pump_card(
    ...     position, load, plunger_diameter=0.04445, discharge_pressure=12.0e6
    ... )
    >>> round(reading.fillage, 2), round(reading.intake_pressure / 1e6, 2)
    (0.51, 0.4)
    >>> reading.condition
    'gas_interference'
    """
    position, load = _checked_card(pump_position, pump_load)
    area = math.pi * _size("plunger_diameter", plunger_diameter) ** 2 / 4.0
    discharge = _size("discharge_pressure", discharge_pressure)
    check_pressure("discharge_pressure", discharge)
    rod = None if rod_diameter is None else _size("rod_diameter", rod_diameter, zero=True)
    stretch_per_load = _stretch_per_load(tubing, pump_depth)
    state = _checked_gas_state(gas_sg, pump_temperature, y_n2, y_co2, y_h2s)
    dead = _size("dead_space", dead_space, zero=True)
    part, full, pound = _limits(opening_load_fraction, full_pump_fillage, fluid_pound_load_ratio)

    in_barrel = position - stretch_per_load * load
    travel = float(np.ptp(position))
    if float(np.ptp(in_barrel)) <= _ROUNDING * float(np.max(np.abs(position))):
        msg = (
            f"the plunger of this card does not move in the barrel: all of its travel, "
            f"{travel:.4g} m, is the stretch of the tubing under the loads of the card, or "
            "within the rounding of pump_position"
        )
        raise InvalidInputError(msg)
    x, f = _from_the_bottom(in_barrel, load)
    area_part = _area(x, f)
    top = int(np.argmax(x))
    gross = float(x[top] - x[0])
    upper, lower = _load_lines(x, f, top)
    fluid_load = upper - lower
    net = _valve_opening(x, f, top, lower + part * fluid_load) - float(x[0])
    fillage = net / gross
    intake = discharge - fluid_load / area
    ratio = fluid_load / (area * discharge)

    gas_stroke = liquid_stroke = math.nan
    if intake <= 0.0:
        report(
            f"the fluid load of the card, {fluid_load:.4g} N, is {ratio:.3g} of the largest that "
            f"this plunger can have under this discharge pressure, {area * discharge:.4g} N: it "
            f"leaves an intake pressure of {intake:.4g} Pa. The load lines hold friction, or "
            "plunger_diameter or discharge_pressure is not that of the card",
            SimulationWarning,
        )
    elif state is not None:
        temperature, gas = state
        opening = discharge - part * fluid_load / area  # the pressure where the valve was read
        z_intake, z_opening = (float(z) for z in _z(np.array([intake, opening]), temperature, gas))
        density_ratio = (intake / z_intake) / (opening / z_opening)
        gas_stroke, liquid_stroke = _gas_and_liquid(gross, net, dead, density_ratio)
        if not liquid_stroke >= 0.0:
            report(
                f"the gas law does not give this card: gas at the intake pressure read, "
                f"{intake:.4g} Pa, that filled the pump at the top of the stroke would open "
                f"the travelling valve {density_ratio * (gross + dead) - dead:.4g} m above the "
                f"bottom, and the card opens it at {net:.4g} m. The liquid stroke is "
                f"{liquid_stroke:.4g} m: check dead_space, gas_sg, pump_temperature and "
                "discharge_pressure, and the lower load line of the card",
                SimulationWarning,
            )
    if area_part <= _NO_AREA:
        report(
            f"the pump card has next to no area: its work over the cycle is {area_part:.2g} of "
            "the rectangle of its ranges of position and load. Neither valve of such a pump "
            "opens (a gas lock), and what is read from its loads is not a fluid load",
            SimulationWarning,
        )
    elif fillage < _LINE_PART:
        report(
            f"the travelling valve opens {fillage:.3g} of the stroke above its bottom, within "
            "the last tenth of the fall, where the lower load line is read: the line may be "
            "too high, and the fluid load too small",
            SimulationWarning,
        )

    condition: PumpCondition = "gas_interference"
    if fillage >= full:
        condition = "full_pump"
    elif ratio >= pound:
        condition = "fluid_pound"
    friction = intake <= 0.0
    if rod is not None:
        buoyancy = -(discharge - _P_ATM) * math.pi * rod**2 / 4.0
        friction = friction or lower < buoyancy - part * fluid_load
    return PumpCardReading(
        gross_stroke=gross,
        net_stroke=net,
        fillage=fillage,
        plunger_travel=travel,
        tubing_stretch=stretch_per_load * fluid_load,
        upstroke_load=upper,
        downstroke_load=lower,
        fluid_load=fluid_load,
        fluid_load_ratio=ratio,
        intake_pressure=intake,
        gas_stroke=gas_stroke,
        liquid_stroke=liquid_stroke,
        condition=condition,
        unaccounted_friction=friction,
    )
