"""Reading a pump card: the strokes, the fluid load, the intake pressure and the condition.

A pump card is the load on the bottom rod against the position of the plunger over one
pumping cycle. :func:`~rodlift.rodpump.simulate` predicts one, and
:func:`~rodlift.rodpump.diagnose` computes one from a measured surface card.
:func:`read_pump_card` takes from a card the numbers that Gibbs [Gibbs2012]_ and Takacs
[Takacs2015]_ read from it:

* the **gross stroke** ``S_g``, "the difference of the two extreme positions of the
  plunger's travel" (Takacs p. 478). With tubing that is not anchored it is read in the
  barrel, on the card referred to it (the last item of this list), and is not the
  difference of the two extreme positions of the card as it was given;
* the **fluid load** ``F_f``, the distance between the two load lines of the card (Gibbs
  Fig. 4.8, p. 168), and with the discharge pressure ``p_a`` and the plunger area ``A_p``
  the **intake pressure** ``p_i = p_a − F_f/A_p`` (Gibbs Eq. 4.18a, p. 165; Takacs Eq.
  6.52, p. 498, is the same with the discharge pressure written out);
* the **net stroke** ``S_n``, "the distance traveled by the pump from TV opening to the
  bottom of its stroke" (Gibbs p. 153), and the **fillage** ``S_n/S_g`` (Gibbs Eq. 4.4,
  p. 154; Takacs p. 479). With tubing that is not anchored both are those of the card
  referred to the barrel: a full pump has a fillage of 1, and its net stroke over the
  travel of the plunger is less than that by the stretch of the tubing;
* with the gravity of the gas and the temperature, the parts of the net stroke that gas
  and liquid take when the travelling valve opens. The gas that the pump holds at the top
  of the stroke, at the intake pressure, is the gas that it holds at the opening, at the
  discharge pressure: ``p_i (S_gas + S_g − S_n)/z_i = p_a S_gas/z_a`` (Gibbs p. 169).
  The **gas stroke** is ``S_gas = −p_i (S_g − S_n)/(p_i − z_i p_a/z_a)`` (Eq. 4.19) and
  the **liquid stroke** ``S_l = S_n − S_gas`` (Eq. 4.20). The pressures of this law are
  absolute, as all those of this module are; the example of the book writes Eq. 4.19
  with gauge pressures (Example 4.5, p. 170);
* with tubing that is not anchored, the **stretch of the tubing** under the fluid load,
  ``S_t = F_f/k_t`` (Takacs Eq. 6.36, p. 473), where ``k_t = E A_t/L`` is the spring
  constant of tubing of one size. The plunger travels that much further relative to the
  casing than it does in the barrel: for a full pump ``S_n = S_g − S_t``, in which the
  two are "net liquid stroke and gross stroke relative to the casing" (Gibbs Eq. 3.42,
  p. 95). The card is referred to the barrel before it is read, point by point: each
  position less the stretch of the tubing under the load of that point. The gross stroke
  of the reading is then the stroke in the barrel. The gross stroke of Eq. 3.42, the
  difference of the two extreme positions of the card as it was given, is its **travel
  of the plunger**.

The books leave the lines and the opening of the valve to the eye: the lines are
"estimated by the analyst and their correct placement requires some experience" (Takacs
p. 478). The rules below are those of this module, and are not in the books:

* **The load lines.** The upper line is the median of the loads over the last tenth of
  the plunger's rise, and the lower line the median over the last tenth of its fall. A
  load counts only on its side of the middle of the card's range of loads, and by the
  distance that the plunger travels at its point. At the end of each stroke the load has
  settled; before it, the load of a simulated card still rings, and a pump that fills
  partly spends much of the fall on the compression of its gas. A few loads far beyond a
  line, as one of a load cell or the blow of a plunger that tags, do not make that
  middle. Where the two tenths are flat and apart (their medians differ by more than eight
  times their two spreads together, the spread of a tenth being the median distance of
  its loads from their median) and the middle of the range is within an eighth of that
  difference of one of the two medians, or beyond it, the lines are read with the range
  without the highest loads of the card that are held over less than half of the way of
  the tenth of the rise, and without the lowest that are held over less than half of the
  way of the tenth of the fall. Where a line is then another, that reading is the one
  returned, and the function reports it. Where the two tenths are not flat and apart, a
  line is held over little of its tenth, as that of a travelling valve that opens within
  the last tenth of the fall, and the whole range is what tells it from the other loads:
  there one load far beyond a line can still decide the reading.
* **The opening of the travelling valve.** The position, on the way down, at which the
  load has first come down to the lower line within a small part of the fluid load
  (``opening_load_fraction``, 2 % by default), on the straight line between two points
  of the card. The pressure in the pump there is the discharge pressure less that part
  of ``F_f/A_p``, and the gas law above is written with this pressure in the place of
  ``p_a``: it holds at every point of the compression. The first such point is taken,
  so that one load of the fall that is at the lower line before the valve opens is read
  as its opening. The function reports a card whose load is above the middle of the two
  load lines again after that point and before the last tenth of the fall (above the
  load of the opening itself, where ``opening_load_fraction`` is more than a half).
* **Positions that are one but for the rounding.** A top of the stroke that falls between
  two points of a card puts the two at one height, and a plunger at a constant speed has
  points at exact tenths of its stroke. Measured from elsewhere, such positions are
  rounded otherwise, and the one that was the higher may be the lower. Positions that
  differ by no more than their rounding are read as one, and none of these rules turns on
  less than that: of two points at the top the first is the top, a point with a tenth of
  the stroke to go is not within the last tenth, and a pump whose fillage is
  ``full_pump_fillage`` but for the last bit is full. So the reading does not depend on
  where the position is measured from.
* **The gas between the valves.** Between its valves a pump has a volume at the bottom of
  the stroke, ``d`` long (``min_valve_spacing``). Eq. 4.19 holds with any such volume in
  which no gas stays, as in a barrel in which the gas has risen above the liquid, which
  is how Gibbs draws it: "In reality, the gas and liquid are mixed, but showing them as
  segregated phases (free gas and liquid) helps visualize the process" (p. 169). This
  module reads the chamber as one mixture, as the chamber of the simulator is: ``S_g +
  d`` long at the top of the stroke and ``S_n + d`` at the opening of the valve, with
  the same gas law for all the gas that it holds. At the opening that gas is ``G = r
  (S_g − S_n)/(1 − r)`` long, whatever ``d`` is, where ``r = (p_i/z_i)/(p_a/z_a)`` is its
  density at the intake over its density there. Of the mixture the plunger displaces
  the length ``S_n``: ``S_gas = G S_n/(S_n + d)``, and the rest of ``G`` stays between
  the valves. With ``d = 0``, the default, ``S_gas = G`` is Eq. 4.19. The two readings
  of the liquid stroke differ by the gas that stays, ``G d/(S_n + d)``.
* **The condition.** A *full pump* where the fillage is ``full_pump_fillage`` (0.95) or
  more. Below it, the fluid load over the largest that the pump can have, ``A_p p_a``,
  tells a *fluid pound* (``fluid_pound_load_ratio``, 0.98, or more) from *gas
  interference*. That ratio is ``1 − p_i/p_a``, so the limit is one on the intake
  pressure as a part of the discharge pressure: 2 % of it or less by default. The gas of
  the barrel is pressed into about that part of its volume before the valve opens, and
  with so little of it the plunger is at the liquid when the load comes off. This is
  what Takacs's sample case shows (pp. 481-484): "gas interference and fluid pound,
  therefore, can be distinguished on the basis of the actual pump intake pressure" (p.
  484). The handbook puts no number on that pressure, and the limit says nothing of
  where the gas came from. Under a discharge pressure of less than fifty atmospheres
  (5.066 MPa) no card whose intake pressure is one atmosphere or more is read as a
  fluid pound; and a pump that takes in no more than the free gas of its own fluid is
  read as one where its intake pressure is below the limit. Friction that the wave
  equation did not take from the card is reported apart, where the fluid load leaves no
  intake pressure, or where the lower load line is below the buoyancy line by more than
  ``opening_load_fraction`` of the fluid load.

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
_Chosen: TypeAlias = NDArray[np.bool_]
"""Points of a card by whether each of them is one: those of a tenth of a stroke."""

_MIN_CARD_POINTS: Final = 8
_LINE_PART: Final = 0.10
"""Part of the plunger's rise, and of its fall, at whose end a load line is read."""
_APART: Final = 8.0
"""The last tenth of the rise and that of the fall are flat and apart where their medians
differ by more than this many times their two spreads together, the spread of a tenth
being the median distance of its loads from their median. Half of the way of each tenth,
or more, is then held by loads within one part in this many of that difference of its
median: a middle of the loads that is farther than that from both medians has those loads
on its two sides.

The number leaves alone the cards of a pump with gas, whose last tenth of the fall is the
end of a compression and not a line. The tests of this module draw such cards from the gas
law, and take them from runs of the simulator that do not pump: none is read without the
ends of the range of its loads. With 6 some would be: a run of 60 points a cycle whose
tenths are 6.0 times their spreads apart, and the middle of whose loads is 0.15 of the way
from the lower median to the upper one (issue #522)."""
_P_ATM: Final = units.P_STANDARD
_NO_AREA: Final = 1.0e-3
"""Part of the rectangle of its ranges of position and load below which a card is read as
one without area. A pump whose valves do not open has such a card: that of the gas-locked
run of the tests of this module has a millionth of the rectangle. So has a pump that
delivers next to nothing: a run of the simulator that delivers 9 litres a day, of a pump
of 1.25 in at 2,500 m, has 0.0005 of it. The forty runs that those tests read with their
data, whose ``fillage`` is 0.3 or more, have 0.18 or more."""
_ROUNDING: Final = 8.0 * float(np.finfo(float).eps)
"""Two positions of a card that differ by this part of the largest one, or less, can be one
position but for the rounding, and are read as one; and a difference of two loads of this
part of the largest load, or less, is the rounding of the loads."""
_LEAST_STROKE: Final = 16.0
"""A stroke in the barrel of this many times the rounding of its positions, or less, is not
read: a tenth of it is hardly more than the rounding."""


@dataclass(frozen=True, slots=True)
class PumpCardReading(Result):
    """Result of :func:`read_pump_card`: what one pump card says. SI units.

    Attributes
    ----------
    gross_stroke
        Stroke of the plunger in the barrel, m: the difference of the two extreme
        positions of the card, which is ``pump_stroke`` of a simulation result. With
        tubing that is not anchored, of the card referred to the barrel, and not of the
        positions as they were given: it is ``plunger_travel`` less ``tubing_stretch``
        where the plunger is at its top under the fluid load and at its bottom without
        it.
    net_stroke
        Distance from the opening of the travelling valve to the bottom of the stroke, m,
        in the barrel. It is not ``effective_pump_stroke`` of a simulation result, the
        travel of the plunger with the standing valve open: with gas in the pump the net
        stroke of the card is the shorter of the two.
    fillage
        ``net_stroke/gross_stroke``, a fraction from 0 to 1: of the card in the barrel,
        so that tubing that stretches does not lower it.
    plunger_travel
        Travel of the plunger relative to the casing, m: the difference of the two extreme
        positions as they were given, which is ``plunger_travel`` of a diagnosis, and the
        gross stroke of Gibbs's Eq. 3.42. Equal to ``gross_stroke`` with anchored tubing,
        and where no tubing was given.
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
        opens, m. NaN where ``gas_sg`` and ``pump_temperature`` were not given, where the
        intake pressure is not positive, where the z-factor of the gas was not found, and
        where the gas is no denser at the opening of the valve than at the intake.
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
    found together: one sort of the points themselves, and then one sort for each step,
    over twice as many points of the cards as at the step before, and so ``log2`` of the
    number of points steps at most.
    """
    place = _places(position, load)
    span = 1
    while span < position.size and np.unique(place[starts]).size < starts.size:
        place = _places(place, np.roll(place, -span))
        span *= 2
    return int(starts[np.argmin(place[starts])])


def _as_one(position: FloatArray, rounding: float) -> FloatArray:
    """The positions of a card, where those that are one but for the ``rounding`` are equal.

    The top of a stroke that falls between two points puts them at one height. Measured
    from elsewhere they are rounded otherwise: the one that was the higher is then the
    lower, or is the same. What is read from a card must not turn on that. Each position
    becomes the lowest of those that no gap of more than the rounding parts from it.
    """
    order = np.argsort(position, kind="stable")
    ordered = position[order]
    first = np.append(True, np.diff(ordered) > rounding)
    one = np.empty_like(position)
    one[order] = ordered[first][np.cumsum(first) - 1]
    return one


def _in_the_barrel(
    position: FloatArray, stretch: FloatArray
) -> tuple[FloatArray, FloatArray, float]:
    """The positions of the plunger, the same in the barrel, and the rounding of both, m.

    The barrel is higher by ``stretch`` at each point. In each of the two, positions that
    are one but for the rounding are equal. A plunger that does not move in the barrel by
    more than that is refused.
    """
    rounding = _ROUNDING * float(np.max(np.abs(position)) + np.max(np.abs(stretch)))
    position = _as_one(position, rounding)
    in_barrel = _as_one(position - stretch, rounding)
    if float(np.ptp(in_barrel)) <= _LEAST_STROKE * rounding:
        msg = (
            f"the plunger of this card does not move in the barrel: all of its travel, "
            f"{np.ptp(position):.4g} m, is the stretch of the tubing under the loads of the "
            "card, or within the rounding of pump_position"
        )
        raise InvalidInputError(msg)
    return position, in_barrel, rounding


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


def _within_a_tenth(way: FloatArray, stroke: float, rounding: float) -> _Chosen:
    """Whether the plunger has less than a tenth of its ``stroke`` to go, with ``way`` left, m.

    Not where it has that tenth but for the ``rounding`` of a position.
    """
    return np.asarray(_LINE_PART * stroke - way > rounding)


def _area(position: FloatArray, load: FloatArray) -> float:
    """The work of a card over its cycle, as a part of the rectangle of its ranges.

    A pump takes work from the rods: its card is travelled with the higher loads on the
    way up. One that gives work to them is refused. It is travelled the other way, upside
    down or backwards in time; or it is the card of a diagnosis whose damping is more than
    that of the well, which takes more work out of the surface card than the rods lost on
    their way. The card is the one that begins at the bottom of its stroke, so that the
    sum is the same to the last bit wherever the card was given from.
    """
    work = float(np.sum(0.5 * (load + np.roll(load, -1)) * (np.roll(position, -1) - position)))
    part = work / (float(np.ptp(position)) * float(np.ptp(load)))
    if part < -_NO_AREA:
        msg = (
            f"the pump card gives work to the rods: its work over the cycle is {work:.4g} J, "
            "and a pump takes work from them. Either the card is travelled the wrong way "
            "(pump_position is positive upward, pump_load is tension, and the points are in "
            "their order in time), or it is the card of a diagnosis with more damping than the "
            "well has, as can be that of a well that hardly pumps: a lower damping factor "
            "leaves more work in the card"
        )
        raise InvalidInputError(msg)
    return part


def _first_to_hold(weights: FloatArray, part: float, rounding: float) -> int:
    """The first place at which the ``weights`` up to it hold ``part``, m, or more of them.

    Each weight is the half of two ways between points, and is right to the ``rounding``
    of a position. A sum that is short of ``part`` by that much for each weight holds it.
    """
    return int(np.searchsorted(np.cumsum(weights), part - weights.size * rounding))


def _weighted_median(values: FloatArray, weights: FloatArray, rounding: float) -> float:
    """The value at which half of the weight is reached, from the smallest value up."""
    order = np.argsort(values, kind="stable")
    half = 0.5 * float(np.sum(weights))
    return float(values[order][_first_to_hold(weights[order], half, rounding)])


def _range_that_is_held(
    load: FloatArray, weight: FloatArray, rounding: float, *, below: float, above: float
) -> tuple[float, float]:
    """The range of the loads without those at its two ends that hold too little weight.

    Its lower end is the lowest load such that the loads at it or below it hold the
    weight ``below`` or more, and its upper end the highest load such that the loads at
    it or above it hold the weight ``above`` or more.
    """
    order = np.argsort(load, kind="stable")
    ordered, held = load[order], weight[order]
    low = ordered[_first_to_hold(held, below, rounding)]
    high = ordered[::-1][_first_to_hold(held[::-1], above, rounding)]
    return float(low), float(high)


def _lines_about(
    middle: float,
    load: FloatArray,
    weight: FloatArray,
    rounding: float,
    tenths: tuple[_Chosen, _Chosen],
) -> tuple[float | None, float | None]:
    """The upper and the lower load line for one middle of the loads.

    Each is the median of the loads of its tenth, that of the rise and that of the fall,
    that are on its side of the middle, by their weights; None where no load of the tenth
    is there.
    """
    rise = tenths[0] & (load > middle)
    fall = tenths[1] & (load < middle)
    return (
        _weighted_median(load[rise], weight[rise], rounding) if rise.any() else None,
        _weighted_median(load[fall], weight[fall], rounding) if fall.any() else None,
    )


def _load_lines(
    position: FloatArray, load: FloatArray, top: int, rounding: float
) -> tuple[float, float]:
    """The upper and the lower load line of a card that begins at the bottom of its stroke.

    Each is the median of the loads over the last tenth of the plunger's way: up for the
    upper line, down for the lower one. A load counts only on its side of the middle of
    the range of the loads, and by the distance that the plunger travels at its point,
    half of the way from the point before and half of the way to the next one.

    The range is that of all the loads of the card, unless a few of them put its middle
    where it does not part the two tenths. Where the two are flat and apart (``_APART``)
    and that middle is not farther than one part in ``_APART`` of the difference of their
    medians from both, the lines are read also with the range without the highest loads
    of the card that hold less than half of the way of the tenth of the rise, and without
    the lowest that hold less than half of the way of the tenth of the fall. Where a line
    is then another, those lines are the ones returned, and that is reported.

    So, of a card whose loads are all between those of its two tenths, the two apart by
    more than ``_APART`` times their two ranges together, the loads can be changed at
    points that hold, together, less than half of the way of either tenth, wherever they
    are and to whatever: each line is still a load between the lowest and the highest of
    its tenth that were not changed. Where the two tenths are not flat and apart, a line
    is held over little of its tenth, and the lowest loads of the fall, or the highest of
    the rise, are that line: nothing tells them from loads that are not as the others.
    """
    index = np.arange(position.size)
    step = np.abs(np.diff(position, append=position[:1]))
    weight = 0.5 * (step + np.roll(step, 1))
    gross = float(position[top] - position[0])
    rising = (index <= top) & _within_a_tenth(position[top] - position, gross, rounding)
    falling = ((index >= top) | (index == 0)) & _within_a_tenth(
        position - position[0], gross, rounding
    )
    lowest, highest = float(np.min(load)), float(np.max(load))
    low, high = lowest, highest
    middle = of_all = 0.5 * (lowest + highest)
    lines = _lines_about(middle, load, weight, rounding, (rising, falling))
    above = _weighted_median(load[rising], weight[rising], rounding)
    below = _weighted_median(load[falling], weight[falling], rounding)
    apart = above - below
    spread = _weighted_median(
        np.abs(load[rising] - above), weight[rising], rounding
    ) + _weighted_median(np.abs(load[falling] - below), weight[falling], rounding)
    if apart > _APART * spread and not below + apart / _APART < of_all < above - apart / _APART:
        low, high = _range_that_is_held(
            load,
            weight,
            rounding,
            below=0.5 * float(np.sum(weight[falling])),
            above=0.5 * float(np.sum(weight[rising])),
        )
        held = 0.5 * (low + high)
        others = _lines_about(held, load, weight, rounding, (rising, falling))
        if others != lines:
            lines, middle = others, held
    left_out = middle != of_all
    upper, lower = lines
    if upper is None or lower is None:
        line, side, stroke = (
            ("upper", "above", "rise") if upper is None else ("lower", "below", "fall")
        )
        msg = (
            f"the {line} load line cannot be read: over the last tenth of the plunger's "
            f"{stroke} no value of pump_load is {side} the middle of its range, "
            f"{middle:.4g} N"
        )
        if left_out:
            msg += (
                f": the range of {low:.4g} to {high:.4g} N, without the loads at its ends "
                "that are held over less than half of the way of a tenth"
            )
        raise InvalidInputError(msg)
    if left_out:
        report(
            f"the loads of the card go from {lowest:.4g} to {highest:.4g} N, while those of "
            f"the last tenth of the plunger's rise are about {above:.4g} N and those of the "
            f"last tenth of its fall about {below:.4g} N: the middle of that range, "
            f"{of_all:.4g} N, does not tell the ones from the others, and the load lines were "
            f"read with the middle of the range of {low:.4g} to {high:.4g} N, which leaves "
            "out, at each end, the loads that are held over less than half of the way of a "
            "tenth. A load that is not as the others, as one of a load cell or the blow of a "
            "plunger that tags, is not a load line. If the loads that were left out are a "
            "load line after all, that of a valve that opens within the last twentieth of a "
            "stroke, the fluid load of this reading is too small",
            SimulationWarning,
        )
    return upper, lower


def _valve_opening(
    position: FloatArray, load: FloatArray, top: int, level: float
) -> tuple[float, int]:
    """Position at which the load, on the way down, is first at ``level`` or below it.

    On the straight line between the point before and that point, and never outside the
    two. The way down ends at the first point of the card, the bottom of the stroke. With
    the position, the place of that point in the card: the number of its points if it is
    the bottom of the stroke.
    """
    way = np.append(position[top:], position[0])
    loads = np.append(load[top:], load[0])
    first = int(np.argmax(loads <= level))  # there is one: the lower line is a load of the fall
    if first == 0:
        return float(way[0]), top
    before, here = float(way[first - 1]), float(way[first])
    part = (float(loads[first - 1]) - level) / float(loads[first - 1] - loads[first])
    opening = min(max(before + part * (here - before), min(before, here)), max(before, here))
    return opening, top + first


def _load_comes_back(
    position: FloatArray, load: FloatArray, *, top: int, opened: int, level: float, rounding: float
) -> bool:
    """Whether a load of the fall is above ``level`` again after the valve was read as open.

    From the point ``opened`` of the card on, until the plunger is within the last tenth
    of its fall: there the lower load line is read, and a load above the middle does not
    count for it.
    """
    way, stroke = position[opened:] - position[0], float(position[top] - position[0])
    low = np.flatnonzero(_within_a_tenth(way, stroke, rounding))
    end = int(low[0]) if low.size else way.size
    return bool(np.any(load[opened:][:end] > level))


def _gas_and_liquid(
    gross_stroke: float, net_stroke: float, min_valve_spacing: float, density_ratio: float
) -> tuple[float, float]:
    """The gas stroke and the liquid stroke of a card (Gibbs's Eqs. 4.19 and 4.20).

    ``density_ratio`` is the density of the gas at the intake pressure over its density
    where the valve opens, ``r = (p_i/z_i)/(p_a/z_a)``. The chamber, ``gross_stroke +
    min_valve_spacing`` long at the top of the stroke, holds liquid and gas at the intake
    pressure; ``net_stroke + min_valve_spacing`` long at the opening, it holds the same
    liquid and the gas at ``r`` of its volume, which is then ``r (gross_stroke −
    net_stroke)/(1 − r)`` long whatever the spacing is. Of that mixture the plunger
    displaces ``net_stroke``: the gas stroke is that part of the gas, and the liquid
    stroke the rest of the net stroke. NaN where the gas is no denser at the opening than
    at the intake.
    """
    if not density_ratio < 1.0:
        return math.nan, math.nan
    if net_stroke == 0.0:
        return 0.0, 0.0
    gas_held = density_ratio * (gross_stroke - net_stroke) / (1.0 - density_ratio)
    gas = gas_held * (net_stroke / (net_stroke + min_valve_spacing))
    return gas, net_stroke - gas


def _gas_strokes(
    state: tuple[float, _Gas],
    *,
    intake: float,
    opening: float,
    gross: float,
    net: float,
    spacing: float,
    rounding: float,
) -> tuple[float, float]:
    """The gas and the liquid stroke of a card whose gas is known, and what is said of them.

    ``opening`` is the pressure in the pump where the travelling valve was read as open,
    and ``spacing`` the distance between the valves at the bottom of the stroke. A pump
    that holds gas alone has no liquid stroke, which is that but for the ``rounding``.
    """
    temperature, gas = state
    z_intake, z_opening = (float(z) for z in _z(np.array([intake, opening]), temperature, gas))
    if math.isnan(z_intake) or math.isnan(z_opening):
        report(
            "the gas and the liquid stroke are not given: the z-factor of the gas was not "
            f"found at the intake pressure read, {intake:.4g} Pa, or at the pressure where the "
            f"travelling valve opens, {opening:.4g} Pa (it came out as {z_intake:.4g} and "
            f"{z_opening:.4g}), which a warning of the z-factor says too: check gas_sg, "
            "pump_temperature and discharge_pressure",
            SimulationWarning,
        )
        return math.nan, math.nan
    density_ratio = (intake / z_intake) / (opening / z_opening)
    gas_stroke, liquid_stroke = _gas_and_liquid(gross, net, spacing, density_ratio)
    if abs(liquid_stroke) <= rounding:
        return net, 0.0
    if math.isnan(liquid_stroke):
        report(
            "the gas and the liquid stroke are not given: the gas law needs a gas that is "
            "denser where the travelling valve opens than at the intake, and the density of "
            f"this gas at the intake pressure read, {intake:.6g} Pa, is {density_ratio:.6g} of "
            f"its density at the {opening:.6g} Pa of the opening. The card has next to no fluid "
            "load under this discharge pressure: check discharge_pressure and the loads of the "
            "card",
            SimulationWarning,
        )
    elif liquid_stroke < 0.0:
        report(
            f"the gas law does not give this card: gas at the intake pressure read, "
            f"{intake:.4g} Pa, that filled the pump at the top of the stroke would open the "
            f"travelling valve {density_ratio * (gross + spacing) - spacing:.4g} m above the "
            f"bottom, and the card opens it at {net:.4g} m. The liquid stroke is "
            f"{liquid_stroke:.4g} m: check min_valve_spacing, gas_sg, pump_temperature and "
            "discharge_pressure, and the lower load line of the card",
            SimulationWarning,
        )
    return gas_stroke, liquid_stroke


def _below_buoyancy(
    lower: float, load: FloatArray, discharge: float, rod: float, *, allowed: float
) -> bool:
    """Whether the lower load line is below the buoyancy line of the card.

    By more than ``allowed``, a load, and than the rounding of the loads. The buoyancy
    line is the pressure of the tubing on the lower end of a rod of the diameter ``rod``.
    """
    buoyancy = -(discharge - _P_ATM) * math.pi * rod**2 / 4.0
    return lower < buoyancy - allowed - _ROUNDING * float(np.max(np.abs(load)))


def _apart_at_the_ends(position: FloatArray) -> float:
    """How far the points of a card are apart at the two ends of the plunger's travel.

    The sum of two distances, one at the highest position and one at the lowest: from that
    position to the one before it in the card or to the one after it, whichever is the
    farther. A card shows no more of an end of the travel than that, and so no more of
    the difference between the travel and the stroke in a barrel that follows the load.
    """
    before, after = np.roll(position, 1), np.roll(position, -1)
    to_the_next = np.maximum(np.abs(position - before), np.abs(position - after))
    return float(
        np.max(to_the_next[position == np.max(position)])
        + np.max(to_the_next[position == np.min(position)])
    )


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
    min_valve_spacing: float = 0.0,
    opening_load_fraction: float = 0.02,
    full_pump_fillage: float = 0.95,
    fluid_pound_load_ratio: float = 0.98,
) -> PumpCardReading:
    """Read a pump card: strokes, fluid load, intake pressure and the condition of the pump.

    The card is that of :func:`~rodlift.rodpump.simulate` (``pump_position`` and
    ``pump_load`` of its result), that of :func:`~rodlift.rodpump.diagnose`, or one of
    another program in the same form. The fillage is the net stroke over the gross stroke
    (Gibbs 2012, Eq. 4.4), and the intake pressure the discharge pressure less the fluid
    load over the area of the plunger (his Eq. 4.18a; Takacs 2015, Eq. 6.52). The gas and
    the liquid stroke are those of Gibbs's Eqs. 4.19 and 4.20, and the stretch of tubing
    that is not anchored that of Takacs's Eq. 6.36. The load lines, the opening of the
    valve and the condition are read by rules of this module, which its text states with
    the equations.

    Parameters
    ----------
    pump_position
        Position of the plunger over one cycle, m, positive upward, measured from any
        level. Its points are in their order in time; the card may begin at any point of
        the cycle, and its last point is followed by its first.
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
        it is read, and ``pump_depth`` is needed: the gross stroke, the net stroke and
        the fillage are then those of the card in the barrel, and ``plunger_travel`` is
        the difference of the two extreme positions as they were given. By default the
        card is read as it is, as with anchored tubing.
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
    min_valve_spacing
        Smallest distance between the travelling and the standing valve in the cycle, m,
        with the plunger at the bottom of its stroke: ``min_valve_spacing`` of a
        simulation result. It is not ``dead_space`` of a
        :class:`~rodlift.rodpump.Pump`, their distance with the rods at rest: the
        plunger of a pump that runs comes lower than that by its overtravel, and for a
        measured card the distance is the spacing at rest less that overtravel, where it
        is known. The run of a pump that tags (``"pump_tagging"``) has a negative one,
        the valve spacing that the pump lacks, which is refused here: the card of such a
        run is that of the same pump with that spacing, whose plunger just reaches the
        valve, and is read with 0. With a distance the chamber is read as one mixture of
        gas and liquid, as the chamber of the simulator is, and part of the gas stays
        between the valves. Zero, the default, is Gibbs's Eq. 4.19 as it is written,
        which holds, whatever the distance is, for a barrel in which the gas has risen
        above the liquid, so that none of it stays there.
    opening_load_fraction
        The travelling valve is read as open where the load, on the way down, is within
        this fraction of the fluid load of the lower load line: 0 or more, less than 1.
    full_pump_fillage
        Fillage from which the pump is read as full, a fraction from 0 to 1.
    fluid_pound_load_ratio
        ``fluid_load_ratio`` from which a pump that is not full is read as pounding
        fluid, and below which as held back by gas. From 0 to 1. The ratio is 1 less the
        intake pressure over the discharge pressure: with 0.98, a fluid pound is an
        intake pressure of 2 % of the discharge pressure or less, whatever the gas of
        the pump came from, and under a discharge pressure of less than 5.066 MPa no card
        whose intake pressure is one atmosphere or more is read as one.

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
        change. The card gives work to the rods: it is travelled the wrong way, with the
        higher loads on the way down, or it is the card of a diagnosis with more damping
        than the well has, as can be that of a well that hardly pumps. A load line cannot
        be read: at the end of its stroke no load is on its side of the middle of the
        loads. A number is not one, or is beyond what it can be. ``pump_depth`` is given
        without ``tubing``, or tubing that is not anchored without ``pump_depth``. One of
        ``gas_sg`` and ``pump_temperature`` is given without the other, or a mole
        fraction without ``gas_sg``.

    Warns
    -----
    SimulationWarning
        The fluid load leaves no intake pressure: the load lines hold friction, or the
        discharge pressure or the plunger is not that of the card. The gas law cannot
        give the card: the travelling valve opens lower than gas alone would open it, and
        the gas and the liquid stroke are returned as the equations give them, the liquid
        stroke negative. The z-factor of the gas was not found, or the gas is no denser
        where the valve opens than at the intake, as with next to no fluid load: the gas
        and the liquid stroke are NaN. The card has next to no area: neither valve opens
        (a gas lock), or the pump delivers next to nothing, and its loads may not be a
        fluid load. A few loads far beyond a load line, as one of a load cell or the blow
        of a plunger that tags, put the middle of the loads where it does not tell the
        loads of the two lines from each other: the lines were read with the range of the
        loads without those at its ends that are held over less than half of the way of a
        tenth, and if these are a load line, of a valve that opens within the last
        twentieth of a stroke, the fluid load is too small. The travelling valve opens
        within the last tenth of the fall, where the lower load line is read: a pump that
        takes in next to nothing, and a line that may be too high. A load of the fall is
        above the middle of the two load lines again after the point that was read as the
        opening of the valve: that point may be one load that is not as the others, and
        the net stroke too long. With tubing that is not anchored, the stroke in the
        barrel comes out longer than the travel of the plunger by more than the points of
        the card are apart at the two ends of the travel: the card is not one of tubing
        that stretches, or it was referred to the barrel already.
    UnitsWarning
        ``discharge_pressure`` or ``pump_temperature`` looks like a value in another
        unit.
    CorrelationRangeWarning
        The z-factor of the gas was evaluated outside the range of its correlation.
    ConvergenceWarning
        The z-factor of the gas was not found at the intake pressure that the card
        gives, or at the pressure where the valve opens
        (:func:`rodlift.pvt.gas.z_factor`).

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
    spacing = _size("min_valve_spacing", min_valve_spacing, zero=True)
    part, full, pound = _limits(opening_load_fraction, full_pump_fillage, fluid_pound_load_ratio)

    position, in_barrel, rounding = _in_the_barrel(position, stretch_per_load * load)
    travel = float(np.ptp(position))
    x, f = _from_the_bottom(in_barrel, load)
    area_part = _area(x, f)
    top = int(np.argmax(x))
    gross = float(x[top] - x[0])
    upper, lower = _load_lines(x, f, top, rounding)
    fluid_load = upper - lower
    opening_position, opened = _valve_opening(x, f, top, lower + part * fluid_load)
    net = opening_position - float(x[0])
    net = net if net > rounding else 0.0  # the valve opens at the bottom of the stroke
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
        gas_stroke, liquid_stroke = _gas_strokes(
            state,
            intake=intake,
            opening=discharge - part * fluid_load / area,
            gross=gross,
            net=net,
            spacing=spacing,
            rounding=rounding,
        )
    if area_part <= _NO_AREA:
        report(
            f"the pump card has next to no area: its work over the cycle is {area_part:.2g} of "
            "the rectangle of its ranges of position and load. That is the card of a pump "
            "whose valves do not open (a gas lock), or of one that delivers next to nothing, "
            "and what is read from its loads may not be a fluid load",
            SimulationWarning,
        )
    elif _LINE_PART * gross - net > rounding:
        report(
            f"the travelling valve opens {fillage:.3g} of the stroke above its bottom, within "
            "the last tenth of the fall, where the lower load line is read: the line may be "
            "too high, and the fluid load too small",
            SimulationWarning,
        )
    # The level is the middle of the two load lines, or the load at which the valve is read
    # as open where that is the higher one: the loads that follow the opening on their way
    # down to the middle have not come back.
    level = lower + max(part, 0.5) * fluid_load
    if _load_comes_back(x, f, top=top, opened=opened, level=level, rounding=rounding):
        report(
            f"after the point that was read as the opening of the travelling valve, {net:.4g} "
            "m above the bottom of the stroke, a load of the way down is above the middle of "
            f"the two load lines again, {0.5 * (upper + lower):.4g} N: that point may be one "
            "load that is not as the others, and the net stroke too long",
            SimulationWarning,
        )
    # Never with anchored tubing: the two are one number. A card of tubing that stretches,
    # of points that are far apart, can come out longer by what it does not show of its ends.
    apart = _apart_at_the_ends(position)
    if gross - travel > apart:
        report(
            f"the stroke of the plunger in the barrel, {gross:.4g} m, comes out "
            f"{gross - travel:.3g} m longer than its travel, {travel:.4g} m, which is more than "
            f"the points of the card are apart at the two ends of the travel, {apart:.3g} m: "
            "with tubing that is not anchored the barrel follows the load, and the stroke in "
            "it is the shorter one. The card is not one of tubing that stretches, or it was "
            "referred to the barrel already",
            SimulationWarning,
        )

    condition: PumpCondition = "gas_interference"
    if full * gross - net <= rounding:
        condition = "full_pump"
    elif ratio >= pound:
        condition = "fluid_pound"
    friction = intake <= 0.0 or (
        rod is not None and _below_buoyancy(lower, load, discharge, rod, allowed=part * fluid_load)
    )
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
