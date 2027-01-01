"""Dynamic simulation of a sucker-rod pumping system (predictive dynamometer cards).

The rod string is modelled with Gibbs' damped one-dimensional wave equation
[Gibbs1963]_

``ρ A ∂²u/∂t² = ∂/∂x (E A ∂u/∂x) − c ρ A ∂u/∂t``

solved with the explicit central-difference scheme on a staggered grid: the velocities
at the grid nodes and half time levels, the loads in the cells between the nodes at whole
time levels. The string is divided into ``M = int(L / (a Δt))`` equal cells (``L`` = its
length, ``a`` = speed of sound in the rods, ``Δt = period / points_per_cycle``), the
most for which the Courant number ``a Δt / Δx`` does not exceed 1, the stability limit;
close to 1 the scheme carries stress waves with hardly any numerical dispersion. A
change of rod diameter need not fall on a node: the compliance of a cell is
``∫ dx / (E A)`` and the mass of a node ``∫ ρ A φ dx`` (``φ`` = the linear shape function
of the node), which keeps the mass and the static stretch of every section exact
whatever its length, and keeps the scheme stable [#stability]_. The scheme is second-order
accurate where the solution is smooth; at the sharp corners that the valves put on the
loads, the error falls in proportion to the time step. Doty & Schmidt
[DotySchmidt1983]_ describe a related formulation based on the method of
characteristics.

The upper boundary follows the polished-rod motion of the pumping unit; the lower
boundary is the pump. The fluid in its chamber changes only through an open valve: the
travelling valve opens when that fluid would not fit in the chamber at the discharge
pressure, the standing valve when it would not fill it at the intake pressure. While
both are closed the chamber holds a fixed mass, and its pressure is the one at which
that mass fills the chamber, whose length follows the plunger and — for unanchored
tubing — the stretch of the tubing. The fluid then keeps the composition it had at the
intake: its free gas is compressed and expanded by the gas law and none of it dissolves,
for lack of time ([Takacs2015]_, §6.4, Eq. 6.44); the oil and the water follow their
compressibilities. The plunger is the lowest node, a half cell on which the fluid load
acts; that load enters the equation of motion implicitly, so that the time step is not
limited by the stiffness of a chamber full of liquid.

The damping coefficient ``c`` has two values, for the two states of the travelling valve
(:mod:`rodlift.rodpump.damping`). The valve opens and closes inside a time step: where
the slack of the plunger (how far above its fluid the plunger would stand with the valve
open, the fluid at the discharge pressure), taken as linear in time between two time
levels, is zero. The damping of a step is that of each state for the time that it lasts,
so that a result changes without a jump when a valve event moves from one time step to
another.

.. [#stability] With one rod material, the largest natural frequency ``ω`` of a cell of
   length ``h`` satisfies ``ω² = (1/S)(1/m₋ + 1/m₊) ≤ 4 a² / h²`` (``S`` = its compliance,
   ``m₋`` and ``m₊`` = its contributions to the masses of its two nodes), by the
   Cauchy-Schwarz inequality; the scheme is stable for ``ω Δt ≤ 2``, hence for
   ``a Δt ≤ h``.

References
----------
.. [Gibbs1963] Gibbs, S.G. (1963). "Predicting the behavior of sucker-rod pumping
   systems." *J. Pet. Technol.*, 15(7), 769-778.
.. [DotySchmidt1983] Doty, D.R. and Schmidt, Z. (1983). "An improved model for sucker
   rod pumping." *SPE J.*, 23(1), 33-41.
.. [Takacs2015] Takacs, G. (2015). *Sucker-Rod Pumping Handbook*. Gulf Professional
   Publishing, Waltham, MA.
"""

from __future__ import annotations

import copy
import math
from collections import deque
from collections.abc import Sequence
from dataclasses import KW_ONLY, dataclass, field
from itertools import pairwise
from typing import Final, Literal, TypeAlias, get_args, overload

import numpy as np

from rodlift import units
from rodlift._deprecate import keyword_only_fields
from rodlift._kinds import of_kind
from rodlift._report import report
from rodlift._results import Result, read_only
from rodlift._status import raise_for_status, require_status
from rodlift._typing import FloatArray
from rodlift._validate import (
    check_pressure,
    check_temperature,
    require_count,
    require_finite,
    require_number,
    require_numbers,
    require_scale,
)
from rodlift.exceptions import (
    ConvergenceWarning,
    CorrelationDomainError,
    InvalidInputError,
    RodliftError,
    SimulationWarning,
)
from rodlift.flow import CorrelationMethod, FlowRegime
from rodlift.flow._field import SINGLE_PHASE_LIMIT
from rodlift.pvt import BlackOil
from rodlift.rodpump.damping import damping_coefficients
from rodlift.rodpump.intake import (
    WATER_COMPRESSIBILITY,
    _chamber_fluid,
    _with_gas_of_the_fillage,
    free_gas_fraction,
    pump_fluid,
)
from rodlift.rodpump.kinematics import PolishedRodMotion
from rodlift.rodpump.model import Pump, RodString, Tubing, _check_travel
from rodlift.rodpump.system import RodPumpSystem, SimulationOptions, _as_options, _as_system
from rodlift.traverse import Pipe, PipeSection, pressure_traverse
from rodlift.traverse.geometry import COMMERCIAL_STEEL_ROUGHNESS

__all__ = [
    "RodPumpResult",
    "RodPumpStatus",
    "default_points_per_cycle",
    "discharge_pressure",
    "simulate",
]

RodPumpStatus: TypeAlias = Literal["ok", "pump_tagging", "not_pumping"]
"""How :func:`simulate` ended: the values of :attr:`RodPumpResult.status`."""
_G: float = 9.80665
_DISCHARGE_ARGUMENTS = (
    "liquid_rate", "wellhead_pressure", "pump_temperature", "surface_temperature",
    "gas_separation_efficiency", "roughness", "fillage",
)  # fmt: skip
_SIMULATE_NUMBERS = (
    "intake_pressure", "wellhead_pressure", "pump_temperature", "surface_temperature",
    "damping_viscosity", "fillage",
)  # fmt: skip
_P_ATM: float = units.P_STANDARD


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True, eq=False, repr=False)
class RodPumpResult(Result):
    """Result of :func:`simulate` (last simulated cycle). SI units.

    Attributes
    ----------
    surface_position, surface_load
        Surface dynamometer card: polished-rod position (m) and load (N).
    pump_position, pump_load
        Downhole card: plunger position (m) and load on the bottom rod (N; tension
        positive, buoyancy included).
    depth
        Depth of the points of the load envelope, m, from the surface (0) down to the
        pump: the two ends of every rod section and the centres of the grid cells
        between them. A change of rod diameter appears twice, with the loads just above
        and just below it (they differ by the fluid pressure on the shoulder).
    min_load, max_load
        Minimum and maximum axial load at each depth (pump end included) during the
        last cycle, N. Like every array along the string, in the order of ``depth``.
    min_stress, max_stress
        Corresponding axial stresses, Pa.
    min_effective_load
        Minimum effective load at each depth, N: the true axial load ``min_load`` plus
        the tubing fluid pressure there (gauge) times the rod cross-section. The true
        load of a rod immersed in fluid includes the pressure on its lower end (at the
        pump, on the downstroke, minus the discharge pressure times the rod area), a
        hydrostatic load that cannot buckle it; a rod tends to buckle where the
        effective load is negative. The pressure is the simulator's linear profile from
        the wellhead to the discharge pressure, so the effective load at the pump end
        is the fluid load on the plunger and never negative: plunger friction and the
        pressure drop through the travelling valve are not modelled. ``None`` for a
        result built without it.
    min_valve_spacing
        Smallest distance between the travelling and standing valves in the last cycle,
        m: the spacing at rest (``dead_space`` of the pump) less the distance that the
        plunger travels below its position at rest, the overtravel at the bottom of its
        stroke. Negative if the plunger reaches the standing valve (status
        ``"pump_tagging"``): it would pass the valve by that distance, which is the
        valve spacing that the pump lacks (with that much more ``dead_space`` the
        plunger just reaches the valve).
    pump_displacement
        Volume swept per unit time by the plunger stroke relative to the pump barrel
        (``pump_stroke``; tubing stretch removed), at pump conditions, m³/s: the
        displacement of the pump. What the pump takes in, as a part of it, is the
        volumetric efficiency ``effective_pump_stroke / pump_stroke``. It is below 1
        with free gas in the pump, and it can be above 1 where the plunger rises more
        than once in a cycle, as in some fast wells: see ``effective_pump_stroke``. NaN
        for a tagging pump.
    liquid_rate
        Stock-tank liquid rate delivered, m³/s: the liquid of the fluid that comes in
        through the standing valve in a cycle, over the period. NaN for a tagging pump.
    discharge_pressure
        Pump discharge pressure used, Pa.
    fillage
        The ``fillage`` of the run: the fraction of the volume that the pump takes in,
        at the intake pressure, that is the fluid of the well. 1 for a pump that fills
        with that fluid; below 1 the rest is gas at the intake pressure (see
        :func:`simulate`). NaN for a result built without it.
    liquid_fraction
        Liquid part of the volume that the pump takes in, at the intake pressure, as a
        fraction 0-1: the oil and the water of the fluid admitted, over that fluid with
        its free gas and with the gas of the fillage. NaN for a result built without it.
    status
        ``"ok"``; ``"pump_tagging"`` if the plunger reaches the standing valve in the
        last cycle. The contact is not modelled: the run goes on as if the standing
        valve were lower by the distance that the plunger would pass it
        (``-min_valve_spacing``), so the cards and the load envelope are those of the
        same pump with that much more valve spacing, a pump that just clears the
        valve. ``pump_stroke``, ``effective_pump_stroke``, ``pump_displacement`` and
        ``liquid_rate`` are NaN, since the pump as it is spaced cannot run like that;
        those of the pump that was simulated are ``respaced_pump_stroke``,
        ``respaced_effective_pump_stroke`` and ``respaced_liquid_rate``. A
        :class:`~rodlift.exceptions.SimulationWarning` gives the distance. The first
        cycles of a run, which starts from rest, are not judged: they can reach lower
        than the periodic cycle does. ``"not_pumping"``
        if no fluid comes in through the standing valve in the last cycle, or none
        leaves through the travelling valve, so that the pump delivers nothing
        (``liquid_rate`` is 0; the cards are complete). In a cycle that repeats, the
        fluid between the valves is then compressed and expanded without reaching the
        discharge and the intake pressures. A gas-locked pump is one, whose plunger has
        most of the stroke and whose fluid, with its free gas, takes more of it; a pump
        whose rods and tubing stretch under the fluid load by as much as the polished rod
        travels is another, which does not pump a liquid either. The warning emitted
        gives the travel of the plunger in its barrel and the travel that the fluid
        between the valves takes to reach the intake pressure, and names neither a cause
        nor a cure.
    pump_stroke
        Plunger stroke relative to the pump barrel in the last cycle (gross stroke), m.
        NaN for a tagging pump, and for a result built without it.
    effective_pump_stroke
        Fluid that comes in through the standing valve during the last cycle, as a
        length of the pump chamber at the intake pressure (net stroke), m: the travel
        of the plunger with the standing valve open. Where the plunger rises once in
        the cycle, it is a part of ``pump_stroke``. The rest goes into expanding the
        fluid left between the valves until the chamber is down to the intake
        pressure; with free gas in the pump that can be a large part of the stroke. In
        some fast wells the plunger rises, falls back and rises again within one stroke
        of the polished rod, and the pump takes in fluid on more than one rise. The
        effective stroke can then pass ``pump_stroke`` by a few percent, and
        ``liquid_rate`` the liquid of ``pump_displacement`` in the same ratio. It is
        never more than all the rises of the plunger in the cycle, added. NaN for a
        tagging pump, and for a result built without it.
    respaced_pump_stroke, respaced_effective_pump_stroke, respaced_liquid_rate
        ``pump_stroke`` (m), ``effective_pump_stroke`` (m) and ``liquid_rate`` (m³/s) of
        the pump that was simulated: for a tagging pump, the same pump with the valve
        spacing that it lacks (``-min_valve_spacing`` more ``dead_space``), which is what
        the pump would deliver once it is spaced again. Equal to ``pump_stroke``,
        ``effective_pump_stroke`` and ``liquid_rate`` for a pump that does not tag. NaN
        for a result built without them. For a tagging pump, the pump that was
        simulated has no fluid left between its valves: where its plunger rises once in
        the cycle that repeats, it takes in over its whole stroke, and the two strokes
        are equal. Where the last cycle does not repeat the one before (``cycles``
        given, or within the tolerance of a run that ended by itself), they differ, and
        the effective stroke can be the larger one: both belong to one period of the
        polished rod, in which the plunger of such a cycle can take in the first fluid
        of its next upstroke besides that of its own.
    crank_angle
        Angle of the motion at each point of the cards, rad: the argument that
        :class:`~rodlift.rodpump.PolishedRodMotion` takes, from just after the bottom of
        the stroke to 2π, in equal steps. ``None`` for a result built without it.
    time
        Time of each point of the cards in the cycle, s: the crank turns at a constant
        speed, so it is ``crank_angle`` over 2π times the period. ``None`` for a result
        built without it.
    strokes_per_minute
        Pumping speed of the motion, strokes/min. NaN for a result built without it.
    stroke_length
        Stroke length of the motion, m. NaN for a result built without it.
    motion
        The polished-rod motion that was simulated (a pumping unit, or a measured
        motion). ``None`` for a result built without it.
    rods
        The rod string that was simulated. ``None`` for a result built without it.

    Notes
    -----
    ``ok`` and ``raise_for_status()`` are the same in every result of rodlift that has
    a ``status``; "Results that did not succeed" in *Scope* has the list of the status
    names and says which values are NaN for each.
    """

    _: KW_ONLY
    surface_position: FloatArray = field(metadata=of_kind("length"))
    surface_load: FloatArray = field(metadata=of_kind("force"))
    pump_position: FloatArray = field(metadata=of_kind("length"))
    pump_load: FloatArray = field(metadata=of_kind("force"))
    depth: FloatArray = field(metadata=of_kind("length"))
    min_load: FloatArray = field(metadata=of_kind("force"))
    max_load: FloatArray = field(metadata=of_kind("force"))
    min_stress: FloatArray = field(metadata=of_kind("stress"))
    max_stress: FloatArray = field(metadata=of_kind("stress"))
    min_valve_spacing: float = field(metadata=of_kind("length"))
    pump_displacement: float = field(metadata=of_kind("liquid_rate"))
    liquid_rate: float = field(metadata=of_kind("liquid_rate"))
    discharge_pressure: float = field(metadata=of_kind("pressure"))
    status: RodPumpStatus = "ok"
    min_effective_load: FloatArray | None = field(default=None, metadata=of_kind("force"))
    pump_stroke: float = field(default=math.nan, metadata=of_kind("length"))
    effective_pump_stroke: float = field(default=math.nan, metadata=of_kind("length"))
    respaced_pump_stroke: float = field(default=math.nan, metadata=of_kind("length"))
    respaced_effective_pump_stroke: float = field(default=math.nan, metadata=of_kind("length"))
    respaced_liquid_rate: float = field(default=math.nan, metadata=of_kind("liquid_rate"))
    crank_angle: FloatArray | None = field(default=None, metadata=of_kind("angle"))
    time: FloatArray | None = field(default=None, metadata=of_kind("time"))
    strokes_per_minute: float = field(default=math.nan, metadata=of_kind("pumping_speed"))
    stroke_length: float = field(default=math.nan, metadata=of_kind("length"))
    motion: PolishedRodMotion | None = None
    rods: RodString | None = None
    fillage: float = field(default=math.nan, metadata=of_kind("fraction"))
    liquid_fraction: float = field(default=math.nan, metadata=of_kind("fraction"))

    def __post_init__(self) -> None:
        require_status(self, get_args(RodPumpStatus))
        read_only(self)

    @property
    def ok(self) -> bool:
        """Whether the run is a normal pumping cycle: ``status`` is ``"ok"``."""
        return self.status == "ok"

    def raise_for_status(self) -> None:
        """Raise :class:`~rodlift.exceptions.StatusError` unless ``status`` is ``"ok"``."""
        raise_for_status(self)

    @property
    def peak_polished_rod_load(self) -> float:
        """Maximum polished-rod load, N."""
        return float(np.nanmax(self.surface_load))

    @property
    def minimum_polished_rod_load(self) -> float:
        """Minimum polished-rod load, N."""
        return float(np.nanmin(self.surface_load))


def discharge_pressure(
    rods: RodString,
    tubing: Tubing,
    fluid: BlackOil,
    *,
    liquid_rate: float,
    wellhead_pressure: float,
    pump_temperature: float,
    surface_temperature: float,
    gas_separation_efficiency: float = 0.0,
    intake_pressure: float | None = None,
    fillage: float = 1.0,
    method: CorrelationMethod = "aziz_govier_fogarasi",
    roughness: float = COMMERCIAL_STEEL_ROUGHNESS,
) -> float:
    """Pump discharge pressure from a flowing traverse down the tubing-rod annulus, Pa.

    The flow is that in the annulus between the tubing and the rods, one section for each
    section of the rod string: the velocities are those over the area of the annulus,
    and the correlation is evaluated with its hydraulic diameter (see
    :class:`~rodlift.traverse.PipeSection`). The rods are taken as centred in the tubing:
    where one phase flows in laminar flow, the friction is that of a concentric annulus
    (:func:`~rodlift.flow.friction.annulus_friction_geometry`). The fluid is the produced
    one less the gas
    vented downhole (see :func:`~rodlift.rodpump.pump_fluid`), which needs the pump
    ``intake_pressure`` (Pa) when ``gas_separation_efficiency`` is positive. A pump that
    fills partly (``fillage`` below 1) sends up the tubing the gas that filled the rest
    of its barrel, which needs the intake pressure as well. The traverse chooses its
    steps (see :func:`~rodlift.traverse.pressure_traverse`).

    Where no more than 0.1 % of the volume that flows in the tubing is liquid, the
    traverse takes the flow as one phase: gas that carries its liquid without slip
    (:func:`~rodlift.flow.single_phase_gradient`), at any velocity of the gas. Over
    that part of the tubing the pressure rises as in a column of gas, far less than in
    a tubing that holds liquid, and the pressure at the pump falls from the one to the
    other between two rates of gas that differ by a few per cent. A pump that fills
    very little reaches that rule, the gas of its fillage being nearly all that it
    sends up, and so does a pump that fills with a fluid of a very high gas-oil ratio,
    whose own gas leaves as little liquid in what flows: a gas-liquid ratio of about a
    thousand times the wellhead pressure in atmospheres. A
    :class:`~rodlift.exceptions.SimulationWarning` says so: the pressure holds only if
    the gas does carry the liquid.

    Parameters
    ----------
    rods
        Rod string; its total length is taken as the pump depth (vertical well), m.
    tubing
        Tubing string (its inside diameter bounds the flow area).
    fluid
        Produced fluid (water cut, GOR and correlations).
    liquid_rate
        Stock-tank liquid rate (oil + water) flowing up the tubing, m³/s.
    wellhead_pressure
        Tubing-head pressure, Pa (absolute).
    pump_temperature, surface_temperature
        Temperatures at the pump and at the surface (linear in between), K.
    gas_separation_efficiency
        Fraction of the free gas at the pump intake vented to the casing, 0-1.
    intake_pressure
        Pump intake pressure, Pa (absolute); needed only when
        ``gas_separation_efficiency`` is positive or ``fillage`` is below 1.
    fillage
        Fraction of the volume that the pump takes in, at the intake pressure, that is
        the fluid of the well, at least 1e-30 and at most 1 (see
        :func:`~rodlift.rodpump.simulate`). The rest is gas at the intake pressure, which
        goes up the tubing with the fluid: it is added to the gas of the fluid, with
        which the oil is in equilibrium at every pressure of the tubing. ``liquid_rate``
        is the liquid that the pump delivers with that fillage. Water alone carries no
        gas in the fluid model, and its traverse is the same at any fillage.
    method
        Pressure-gradient correlation (see :func:`rodlift.flow.available_correlations`).
        Default ``"aziz_govier_fogarasi"``, the closest of the methods for wells to
        measured slow wells. Its paper tests it in bubble and slug flow: where its map
        has mist flow, as in a fast well or in one with much gas at a low pressure, its
        pressure drop was too low in most of the measured wells that have it, and it
        warns (*Scope and limitations*, *Mist flow of Aziz, Govier & Fogarasi*).
    roughness
        Absolute roughness of the tubing wall, m (default: commercial steel, 0.0457 mm,
        :data:`~rodlift.traverse.geometry.COMMERCIAL_STEEL_ROUGHNESS`, as for any pipe).

    Returns
    -------
    float
        Pressure in the tubing at the pump depth, Pa (absolute).

    Raises
    ------
    InvalidInputError
        If ``gas_separation_efficiency`` is positive, or ``fillage`` below 1, without an
        ``intake_pressure``; if ``fillage`` is not above 0 and at most 1, or is below
        1e-30, where the gas for each volume of the fluid is more than the arithmetic
        holds; if ``fillage`` is below 1 and the ``intake_pressure`` is not a pressure
        (not positive, not finite, or beyond the numbers that the calculation holds,
        1e-30 to 1e30); or
        if the traverse stops before the pump depth (the message names the traverse
        status, e.g. ``"out_of_correlation_domain"``): its last pressure is then not
        the discharge pressure.
    CorrelationDomainError
        If ``fillage`` is below 1 and the fluid model has no gas volume at the
        ``intake_pressure``, as far above the pressures of a well.

    Warns
    -----
    SimulationWarning
        If part of the tubing was computed as gas that carries its liquid, no more than
        0.1 % of the volume that flows there being liquid: the message says over what
        length, and the largest velocity of the gas there.
    RodliftWarning
        Those of the traverse and of the fluid model, such as a
        :class:`~rodlift.exceptions.CorrelationRangeWarning`.

    Examples
    --------
    30 m³/d of a dead oil with 40 % water up 2⅞ in tubing around 7/8 in rods, pump at
    800 m:

    >>> from rodlift.pvt import BlackOil
    >>> from rodlift.rodpump import RodSection, RodString, Tubing
    >>> IN = 0.0254
    >>> rods = RodString(
    ...     (RodSection(length=800.0, diameter=0.875 * IN),), polished_rod_diameter=1.25 * IN
    ... )
    >>> tubing = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN)
    >>> fluid = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.4)
    >>> p = discharge_pressure(
    ...     rods, tubing, fluid,
    ...     liquid_rate=30.0 / 86400, wellhead_pressure=1.0e6,
    ...     pump_temperature=340.0, surface_temperature=300.0,
    ... )
    >>> round(p / 1e6, 2)  # MPa
    8.39
    """
    (
        liquid_rate, wellhead_pressure, pump_temperature, surface_temperature,
        gas_separation_efficiency, roughness, fillage,
    ) = require_numbers(
        _DISCHARGE_ARGUMENTS, liquid_rate, wellhead_pressure, pump_temperature,
        surface_temperature, gas_separation_efficiency, roughness, fillage,
    )  # fmt: skip
    _require_fillage(fillage)
    if intake_pressure is not None:
        intake_pressure = require_number("intake_pressure", intake_pressure, finite=False)
        if fillage < 1.0:
            # The gas of the fillage is computed at it: a value that is not a pressure is
            # refused here, by its name, as simulate() refuses it.
            require_finite("intake_pressure", intake_pressure, positive=True)
            require_scale("intake_pressure", intake_pressure)
    if gas_separation_efficiency > 0.0:
        if intake_pressure is None:
            msg = "intake_pressure is needed when gas_separation_efficiency is positive"
            raise InvalidInputError(msg)
        # Same fluid (all options, e.g. measured viscosities), less the vented free gas.
        tubing_fluid = pump_fluid(
            fluid,
            intake_pressure,
            pump_temperature,
            gas_separation_efficiency=gas_separation_efficiency,
        )
    else:
        tubing_fluid = fluid
    if fillage < 1.0:
        if intake_pressure is None:
            msg = "intake_pressure is needed when fillage is below 1"
            raise InvalidInputError(msg)
        tubing_fluid = _with_gas_of_the_fillage(
            tubing_fluid, intake_pressure, pump_temperature, fillage
        )
    _check_rods_fit(rods, tubing)
    depth = rods.length
    # The pipe goes from the pump up; the rod sections are listed from the top down.
    annulus = Pipe(
        tuple(
            PipeSection(
                length=section.length,
                inclination=math.pi / 2,
                diameter=tubing.inner_diameter,
                roughness=roughness,
                inner_string_diameter=section.diameter,
            )
            for section in reversed(rods.sections)
        )
    )
    r = pressure_traverse(
        annulus,
        tubing_fluid,
        liquid_rate=liquid_rate,
        pressure=wellhead_pressure,
        start="outlet",
        inlet_temperature=pump_temperature,
        outlet_temperature=surface_temperature,
        method=method,
    )
    if not r.complete:
        reached = float(r.distance[-1] - r.distance[0])
        msg = (
            f"the tubing traverse from the wellhead stopped before the pump (status "
            f"{r.status!r}, {reached:.4g} m of {depth:.4g} m, at {r.last_pressure:.4g} Pa): "
            "there is no discharge pressure for this rate and wellhead pressure"
        )
        if r.status == "out_of_correlation_domain":
            msg += (
                "; the pressure-gradient correlation or the fluid properties cannot be "
                "evaluated further down (the warning of the traverse says which), as when "
                "a very viscous oil needs more pressure than any pump gives"
            )
        raise InvalidInputError(msg)
    # The rule of the traverse for nearly one phase (rodlift.flow.single_phase_gradient),
    # to which the gas of a small fillage brings a tubing, and the gas of a fluid with a
    # very high gas-oil ratio that of a pump that fills (#510).
    as_gas = np.array([regime is FlowRegime.GAS for regime in r.regime])
    if as_gas.any():
        report(
            f"the tubing above the pump was computed as gas over "
            f"{float(np.sum(np.diff(r.distance)[as_gas])):.4g} m of its {depth:.4g} m: no "
            f"more than {100.0 * SINGLE_PHASE_LIMIT:g} % of the volume that flows there is "
            "liquid, and the traverse takes such a flow as gas that carries its liquid "
            "without slip, at any velocity of the gas (here "
            f"{float(np.max(r.vsg[as_gas])):.2g} m/s at most). Over that length the "
            "pressure rises as in a column of gas, far less than in a tubing that holds "
            f"liquid: the discharge pressure, {r.end_pressure:.4g} Pa, holds only if the "
            "gas does carry the liquid",
            SimulationWarning,
        )
    return r.end_pressure


_tubing_discharge_pressure = discharge_pressure  # simulate() has a parameter of that name


def _require_fillage(fillage: float) -> None:
    """Refuse a fillage that is not above 0 and at most 1 (NaN is refused too).

    And one too small for the arithmetic: the gas of the fillage is ``(1 − φ)/φ`` volumes
    for each volume of the fluid, which a float does not hold for the smallest of them
    (:func:`~rodlift._validate.require_scale`).
    """
    if not 0.0 < fillage <= 1.0:
        msg = f"fillage must be above 0 and at most 1, got {fillage!r}"
        raise InvalidInputError(msg)
    require_scale("fillage", fillage)


def _check_rods_fit(rods: RodString, tubing: Tubing) -> None:
    """Refuse a rod string with a section that does not fit inside the tubing."""
    widest = max(section.diameter for section in rods.sections)
    if widest >= tubing.inner_diameter:
        msg = (
            f"the rods do not fit in the tubing: a rod section is {widest:.4g} m in diameter "
            f"and the tubing {tubing.inner_diameter:.4g} m inside"
        )
        raise InvalidInputError(msg)


_MAX_POINTS_PER_CYCLE: Final = 25_000
"""Largest ``points_per_cycle`` accepted by :func:`simulate`."""
_DEFAULT_TIME_STEP: Final = 0.005
"""Largest time step of the default grid, s: short against the few hundredths of a second
in which the load on the plunger is picked up or released."""
_DEFAULT_MIN_CELLS: Final = 8
"""Fewest rod-string cells of the default grid (matters for very shallow wells)."""
_DEFAULT_MIN_POINTS: Final = 200
"""Fewest points per cycle of the default grid."""


def _cells(rods: RodString, period: float, points_per_cycle: int) -> int:
    """Number of equal cells along the rod string: the most with ``Δx ≥ a Δt``."""
    return int(rods.length / (rods.sound_speed * (period / points_per_cycle)) + 1e-9)


def default_points_per_cycle(rods: RodString, motion: PolishedRodMotion) -> int:
    """Number of time steps per pumping cycle that :func:`simulate` uses by default.

    The smallest number that gives a time step of at most 5 ms, at least 8 cells along
    the rod string and at least 200 points on the cards (at most 25,000).

    Up to 10 strokes/min, with a rod string of 750 m or more, nine wells in ten have the
    peak polished-rod load within 0.3 % of its value with eight times the points, the
    minimum load within 0.4 % of the range of the loads, and the plunger stroke within a
    hundredth of a percent. The largest errors in 881 random wells were 1.0 %, 0.7 % and
    0.09 %. Faster wells have fewer points per cycle and shorter strings fewer cells:
    there the loads of nine wells in ten are within 0.7 %, and the largest errors in
    1,356 wells were 2.5 % of the peak load, 1.7 % of the range of the loads on the
    minimum, and 0.3 % of the plunger stroke. Where the minimum load is small, its error
    can be several percent of its value. The error falls in proportion to the time step:
    twice the points halve it.

    Parameters
    ----------
    rods
        Rod string.
    motion
        Polished-rod motion (its period sets the time step).

    Returns
    -------
    int
        Time steps per cycle, which is also the number of points of each card.

    Examples
    --------
    A 1,500 m rod string at 8 strokes/min (a period of 7.5 s):

    >>> from rodlift.rodpump import RodSection, RodString, SurfaceMotion
    >>> IN = 0.0254
    >>> rods = RodString(
    ...     (
    ...         RodSection(length=600.0, diameter=0.875 * IN),
    ...         RodSection(length=900.0, diameter=0.75 * IN),
    ...     ),
    ...     polished_rod_diameter=1.25 * IN,
    ... )
    >>> default_points_per_cycle(rods, SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0))
    1500
    """
    period = motion.period
    travel_time = rods.length / rods.sound_speed
    points = max(
        _DEFAULT_MIN_POINTS,
        math.ceil(period / _DEFAULT_TIME_STEP - 1e-9),
        math.ceil(_DEFAULT_MIN_CELLS * period / travel_time - 1e-9),
    )
    return min(points, _MAX_POINTS_PER_CYCLE)


def _minimum_points(rods: RodString, period: float) -> int:
    """Smallest points per cycle with two cells along the rod string (at least 2)."""
    n = max(math.floor(2.0 * rods.sound_speed * period / rods.length) - 1, 2)
    while _cells(rods, period, n) < 2:
        n += 1
    return n


def _lumped_grid(
    edges: list[float],
    rho_a: list[float],
    e_a: list[float],
    damping: list[tuple[float, float]],
    cells: int,
) -> tuple[FloatArray, FloatArray, FloatArray, FloatArray]:
    """Node masses, cell compliances and node damping of a grid of equal cells.

    ``edges`` are the heights of the section ends above the pump (``edges[0] = 0``);
    ``rho_a``, ``e_a`` and ``damping`` (upstroke, downstroke coefficients, 1/s) hold one
    value per section. A cell may hold parts of several sections: its compliance is
    ``∫ dx / (E A)`` over the cell, and each part contributes ``∫ ρ A φ dx`` to the mass
    of the two nodes of the cell, ``φ`` being the linear shape function of the node
    (and ``∫ c ρ A φ dx`` to its damping). The total mass and the static stretch of
    every section are therefore exact for any section length.

    Returns ``(mass, compliance, damping_up, damping_down)``: kg per node, m/N per cell,
    kg/s per node.
    """
    length = edges[-1]
    dx = length / cells
    mass, comp = np.zeros(cells + 1), np.zeros(cells)
    d_up, d_down = np.zeros(cells + 1), np.zeros(cells + 1)
    k, last = 0, len(rho_a) - 1
    for c in range(cells):
        x0 = c * dx
        x1 = length if c == cells - 1 else (c + 1) * dx
        h = x1 - x0
        while True:
            lo, hi = max(x0, edges[k]), min(x1, edges[k + 1])
            if hi > lo:
                below = ((x1 - lo) ** 2 - (x1 - hi) ** 2) / (2.0 * h)
                above = ((hi - x0) ** 2 - (lo - x0) ** 2) / (2.0 * h)
                comp[c] += (hi - lo) / e_a[k]
                mass[c] += rho_a[k] * below
                mass[c + 1] += rho_a[k] * above
                d_up[c] += rho_a[k] * damping[k][0] * below
                d_up[c + 1] += rho_a[k] * damping[k][0] * above
                d_down[c] += rho_a[k] * damping[k][1] * below
                d_down[c + 1] += rho_a[k] * damping[k][1] * above
            if k == last or edges[k + 1] >= x1:
                break
            k += 1
    return mass, comp, d_up, d_down


_LOAD_WEIGHTS: Final = (8.0 / 27.0, 12.0 / 27.0, 6.0 / 27.0, 1.0 / 27.0)
"""Weights of the fluid load on the plunger one step ahead, now, and one and two steps back
in the equation of motion of the plunger node.

The mean is centred on the current time level (second-order accurate) and implicit, so
that the time step is not limited by the stiffness of the chamber. While both valves are
closed on a chamber full of liquid the plunger is all but held, and the fluid load is the
force that holds it; with these weights an error in that force is halved at every step
(the three roots of ``8 r³ + 12 r² + 6 r + 1`` are −1/2). The symmetric weights
1/4, 1/2, 1/4 are also stable, but leave such an error alternating in sign from step to
step, and growing."""


_CHAMBER_INTERVALS: Final = 256
"""Pressure intervals, of equal ratio, of the table of the chamber fluid's volume between
the intake and the discharge pressure. The volume is taken as linear in the pressure
inside each of them. In 1,500 fluids and pump pressures drawn at random, with 5 to
800 m³/m³ of gas, the largest error of the table, at the middle of one of its intervals,
is 0.002 % for the median fluid and 0.022 % for the worst."""


def _chamber_table(
    fluid: BlackOil,
    intake: float,
    discharge: float,
    temperature: float,
    water_compressibility: float,
    fillage: float = 1.0,
) -> tuple[FloatArray, FloatArray, float]:
    """Pressures (Pa), the volume of the chamber fluid at them, and its liquid fraction.

    ``fluid`` is the fluid admitted to the pump, with the gas that fills the rest of
    what the pump takes in when ``fillage`` is below 1; the volume is per unit volume of
    its stock-tank liquid (see :func:`rodlift.rodpump.intake._chamber_volume`). The
    pressures run from the intake to the discharge pressure in ``_CHAMBER_INTERVALS``
    intervals of equal ratio; there is a single entry when the intake is not below the
    discharge pressure, where both valves are open all the time. The volume never rises
    with the pressure. A volume that is not finite raises
    :class:`~rodlift.exceptions.CorrelationDomainError`, which names the lowest pressure
    at which the fluid model has no value: the run would march its cycles on NaN. The
    last number is the liquid part of the volume at the intake pressure.
    """
    if discharge > intake:
        steps = np.arange(_CHAMBER_INTERVALS + 1) / _CHAMBER_INTERVALS
        pressure = intake * (discharge / intake) ** steps
        pressure[-1] = discharge
    else:
        pressure = np.array([intake])
    volume, liquid_fraction = _chamber_fluid(
        fluid, pressure, temperature, water_compressibility, fillage
    )
    missing = ~np.isfinite(volume)
    if np.any(missing):
        first = int(np.argmax(missing))
        msg = (
            f"the fluid model has no value in the pump chamber at {pressure[first]:.6g} Pa, "
            f"between the intake pressure ({intake:.6g} Pa) and the discharge pressure "
            f"({discharge:.6g} Pa): the volume of the fluid there is "
            f"{float(volume[first])!r}. The warnings of the fluid model say where it failed"
        )
        raise CorrelationDomainError(msg)
    return pressure, np.minimum.accumulate(volume), liquid_fraction


class _RodModel:
    """State of the rod string and pump chamber on the staggered grid (internal).

    The string is divided into ``cells`` equal cells; node 0 is the plunger and node
    ``cells`` the polished rod. ``v`` holds the node velocities at the half time level
    and ``f`` the dynamic load of each cell at the whole time level: the true load less
    its value in the string at rest with the travelling valve open.
    """

    # The polished-rod positions of one cycle, as ``_run_cycles`` has them, and the time
    # step that is being taken: what the model needs to march a copy of itself ahead
    # (``_goes_on_below``). Without them, a travelling valve that closes above the
    # standing valve is taken to close on the way down.
    path: FloatArray | None = None
    at = 0

    def __init__(
        self,
        rods: RodString,
        tubing: Tubing,
        pump: Pump,
        fluid: BlackOil,
        *,
        dt: float,
        cells: int,
        pd: float,
        psuc: float,
        wellhead_pressure: float,
        pump_temperature: float,
        damping_viscosity: float,
        damping_factor: float,
        water_compressibility: float,
        fillage: float = 1.0,
    ) -> None:
        self.pump, self.dt, self.cells = pump, dt, cells
        self.pd, self.psuc = pd, psuc
        self.ap = pump.area
        self.ror = rods.density
        self.db = rods.length
        anc = 1.0 if tubing.anchored else 0.0
        self.stretch = (
            self.db * self.ap * (1.0 - anc) / (tubing.elastic_modulus * tubing.steel_area)
        )

        self.secs = list(reversed(rods.sections))  # from the pump upward
        self.area = [sec.area for sec in self.secs]
        self.edges = [0.0]
        for sec in self.secs:
            self.edges.append(self.edges[-1] + sec.length)
        self.edges[-1] = self.db
        damp = [
            damping_coefficients(
                sound_speed=rods.sound_speed,
                rod_length=self.db,
                damping_factor=damping_factor,
                viscosity=damping_viscosity,
                rod_diameter=sec.diameter,
                rod_density=self.ror,
                tubing_inner_diameter=tubing.inner_diameter,
                plunger_area=self.ap,
            )
            for sec in self.secs
        ]
        mass, comp, d_up, d_down = _lumped_grid(
            self.edges,
            [self.ror * a for a in self.area],
            [rods.elastic_modulus * a for a in self.area],
            [(d.upstroke, d.downstroke) for d in damp],
            cells,
        )
        self.dx = self.db / cells
        self.top_mass = float(mass[cells])
        self.load_step = dt / comp  # load change of a cell per unit of velocity difference
        # Coefficients of the equation of motion of the nodes for the two states of the
        # travelling valve. The rod-fluid damping differs between them: with the valve
        # closed the plunger carries the fluid column, which moves with it (the
        # "upstroke" coefficients); with the valve open the rods move through fluid that
        # only they displace (the "downstroke" coefficients).
        self._mass, self._d_up, self._d_down = mass, d_up, d_down
        self._up = self._node_coefficients(mass, d_up)
        self._down = self._node_coefficients(mass, d_down)

        self.p_col, self.static = self._static_loads(wellhead_pressure)

        # Chamber fluid: its volume per unit volume of stock-tank liquid at pressures
        # from the intake to the discharge pressure. In a pump that fills partly it has
        # the gas that fills the rest of what the pump takes in.
        pressure, volume, self.liquid_fraction = _chamber_table(
            fluid, psuc, pd, pump_temperature, water_compressibility, fillage
        )
        self.tab_p: list[float] = pressure.tolist()
        # Volume relative to the one at the highest pressure of the table (exactly 1 there).
        self.tab_w: list[float] = (volume / volume[-1]).tolist()
        self.tab_gap: list[float] = (pd - pressure).tolist()
        # Stock-tank liquid per unit volume of chamber fluid at that highest pressure.
        self.liquid = 1.0 / float(volume[-1])

        self.v = np.zeros(cells + 1)
        self.f = np.zeros(cells)
        self.vp = 0.0  # plunger velocity at the last half time level
        self.pb = float(pressure[-1])  # at rest the travelling valve is open
        self.valve_open = True  # the travelling valve, after the last step
        # What the last step found for the travelling valve (see ``step``): the slack of
        # the plunger, m, and the part of the second half of that step, in steps, during
        # which the valve was open.
        self.slack = 0.0
        self.open_after = 0.5
        self.stv = pump.dead_space - (pd - self.pb) * self.stretch
        self.u_pump = 0.0
        # Fluid in the chamber, measured by the length of chamber that it fills at the
        # highest pressure of the table (m). It changes only through an open valve.
        self.charge = self.stv
        # Bottom of the chamber, m above the standing valve: zero, the valve itself,
        # unless the plunger has passed it. The contact of the two is not modelled: a
        # plunger that goes below the standing valve takes the bottom of the chamber
        # down with it, and the chamber keeps that bottom while its valves are closed
        # and while it takes in fluid. With the travelling valve open above the standing
        # valve, where the bottom is does not change the pressure: it says what the
        # valve closes on if it closes there. A valve that closes for an instant on the
        # way down, the plunger going on below the standing valve, closes on the bottom
        # that the chamber has, as it does in the pump with the standing valve lower. A
        # valve that closes where the plunger turns, above the standing valve, closes on
        # the valve: the plunger does not tag there, and nothing is left in the chamber
        # that the pump as it is would not have. Which of the two a closing is, the
        # model finds by marching a copy of itself ahead (``_goes_on_below``). The run of
        # a pump that tags in every cycle is so that of the same pump with the standing
        # valve lower by the distance passed, a pump that does not tag, and that
        # distance is the spacing that the pump lacks.
        self.floor = 0.0
        # Whether the bottom is one that the chamber kept with the travelling valve open
        # above the standing valve (the plunger has not passed the valve since), and
        # whether the plunger is known to go on below the standing valve from where it
        # is: a copy of the model has been marched that far in this descent.
        self.kept = self.passes = False
        # What came in through the standing valve and what left through the travelling
        # valve since the last reset, in the same measure.
        self.admitted = self.discharged = 0.0
        self.fluid_load = (pd - self.pb) * self.ap  # the dynamic load on the plunger
        self.fluid_load_before = self.fluid_load  # one and two time levels back
        self.fluid_load_earlier = self.fluid_load
        self.top_load = 0.0  # dynamic load at the top of the string
        self.fmin = np.full(cells, np.inf)
        self.fmax = np.full(cells, -np.inf)
        # Section ends between cell centres: (cell below, weight of the cell above).
        self.ends = [self._between_centres(x) for x in self.edges[1:-1]]
        self.end_min = [math.inf] * len(self.ends)
        self.end_max = [-math.inf] * len(self.ends)
        self.top_min, self.top_max = math.inf, -math.inf
        self.pump_min, self.pump_max = math.inf, -math.inf

    def _static_loads(self, wellhead_pressure: float) -> tuple[list[float], list[float]]:
        """Tubing pressure at the section ends, and the load of each section at rest.

        The first list holds the fluid pressure in the tubing at the bottom of each
        section and at the top of the string (linear profile from the discharge to the
        wellhead pressure), Pa. The second holds the true load of each section in the
        string at rest with the travelling valve open, less the rod weight, N: the
        discharge pressure on the lower end of the rods and the fluid pressure on the
        shoulder at each change of diameter. The pressures that load the rods are gauge,
        as a load cell at the surface reads: atmospheric pressure acts all around the
        string and cancels.
        """
        pd = self.pd
        p_col = [pd]
        for sec in self.secs:
            p_col.append(p_col[-1] - (pd - wellhead_pressure) * sec.length / self.db)
        static = [-(pd - _P_ATM) * self.area[0]]
        for k in range(1, len(self.secs)):
            shoulder = (p_col[k] - _P_ATM) * (self.area[k] - self.area[k - 1])
            static.append(static[-1] - shoulder)
        return p_col, static

    def _node_coefficients(
        self, mass: FloatArray, damping: FloatArray
    ) -> tuple[FloatArray, FloatArray, float, float, float]:
        """Terms of ``m (v⁺ − v⁻)/Δt + d (v⁺ + v⁻)/2 = force`` solved for ``v⁺``.

        Returns the factors of ``v⁻`` and of the force for the interior nodes, the
        factors of ``v⁺`` and ``v⁻`` for the plunger node, and the damping coefficient
        (1/s) of the top node.
        """
        n, dt = self.cells, self.dt
        half = 0.5 * dt * damping / mass
        inner = slice(1, n)
        keep = (1.0 - half[inner]) / (1.0 + half[inner])
        gain = dt / (mass[inner] * (1.0 + half[inner]))
        ahead = float(mass[0] / dt * (1.0 + half[0]))
        behind = float(mass[0] / dt * (1.0 - half[0]))
        return keep, gain, ahead, behind, float(damping[n] / mass[n])

    def _between_centres(self, x: float) -> tuple[int, float]:
        """Cell pair whose centres enclose the height ``x``, and the upper cell's weight."""
        position = x / self.dx - 0.5
        below = min(max(math.floor(position), 0), self.cells - 2)
        return below, position - below

    # ------------------------------------------------------------------ #
    def _closed_valves(self, scale: float, pull: float, target: float) -> tuple[float, float]:
        """Chamber pressure and fluid volume at the new time level, both valves closed.

        The pressure ``p`` solves ``scale w(p) + pull (pd − p) = target``, the equation
        of motion of the plunger with its travel written as the change of the chamber
        length (``w`` = tabulated relative volume of the chamber fluid, linear between
        the entries). The left-hand side falls as ``p`` rises, and the caller has
        checked that the root lies between the intake and the discharge pressure.
        Returns ``(p, w(p))``.
        """
        tab_p, tab_w, gap = self.tab_p, self.tab_w, self.tab_gap
        low, high = 0, len(tab_p) - 1
        while high - low > 1:
            mid = (low + high) // 2
            if scale * tab_w[mid] + pull * gap[mid] > target:
                low = mid
            else:
                high = mid
        above = scale * tab_w[low] + pull * gap[low] - target
        below = target - scale * tab_w[high] - pull * gap[high]
        weight = min(max(above / (above + below), 0.0), 1.0) if above + below > 0.0 else 0.0
        return (
            tab_p[low] + weight * (tab_p[high] - tab_p[low]),
            tab_w[low] + weight * (tab_w[high] - tab_w[low]),
        )

    def _plunger(
        self, rhs: float, ahead: float
    ) -> tuple[float, float, float, float, float, bool, float]:
        """The plunger and its chamber one time step ahead.

        ``rhs`` and ``ahead`` are the right-hand side and the coefficient of the equation
        of motion of the plunger node, ``ahead · v = rhs − w (pd − p) ap``, with ``p``
        the chamber pressure one step ahead and ``w`` its weight in the fluid load. The
        chamber is then in one of three states, and the equation has a single solution
        among them: the travelling valve open (chamber at the discharge pressure, fluid
        leaving), the standing valve open (chamber at the intake pressure, fluid coming
        in), or both closed, the fluid then filling the chamber at the pressure that
        its volume law gives.

        Returns the plunger velocity, the valve spacing, the chamber pressure, the
        chamber content, the chamber bottom, whether the travelling valve is open, and
        the slack of the plunger: how far above its fluid the plunger would stand with
        the travelling valve open, the fluid at the discharge pressure (m). The valve is
        open where there is no slack, and what is below zero is the travel of the
        plunger that passes fluid through the valve. Nothing of the model is changed:
        ``step`` may solve a step twice.
        """
        dt, pd, ap, charge, floor = self.dt, self.pd, self.ap, self.charge, self.floor
        tab_p, tab_w = self.tab_p, self.tab_w
        w_ahead = _LOAD_WEIGHTS[0]
        # Chamber length at the new time level, were the plunger not to move and the
        # tubing to carry the whole fluid load.
        reach = self.u_pump + self.pump.dead_space
        highest = tab_p[-1]  # discharge pressure, or the intake pressure if that is higher
        vp = (rhs - w_ahead * (pd - highest) * ap) / ahead
        # The tubing shortens as the rods take the fluid load.
        length = reach + dt * vp - (pd - highest) * self.stretch
        slack = length - floor - charge
        if len(tab_p) == 1 or slack <= 0.0:
            # Travelling valve open: the fluid would not fit at the discharge pressure.
            # Below the standing valve the chamber is empty and its bottom goes down
            # with the plunger. Above it the chamber keeps the bottom that it has.
            pb = highest
            if not floor < 0.0 < length:
                floor = min(length, 0.0)
            return vp, length, pb, length - floor, floor, True, slack
        else:
            vp = (rhs - w_ahead * (pd - self.psuc) * ap) / ahead
            length = reach + dt * vp - (pd - self.psuc) * self.stretch
            if length - floor >= charge * tab_w[0]:
                # Standing valve open: the fluid would not fill the chamber at the
                # intake pressure.
                pb, filled = self.psuc, (length - floor) / tab_w[0]
            else:
                scale = ahead / dt
                pull = scale * self.stretch + w_ahead * ap
                pb, expansion = self._closed_valves(
                    scale * charge, pull, rhs + scale * (reach - floor)
                )
                length = floor + charge * expansion
                vp = (length + (pd - pb) * self.stretch - reach) / dt
                filled = charge
        return vp, length, pb, filled, floor, False, slack

    def _mixed(self, open_part: float) -> tuple[FloatArray, FloatArray, float, float, float]:
        """Node coefficients of a step during a part of which the travelling valve is open.

        ``open_part`` is that part, from 0 to 1. The rod-fluid damping of the step is the
        mean over it of the damping of the two valve states.
        """
        if open_part >= 1.0:
            return self._down
        if open_part <= 0.0:
            return self._up
        damping = self._d_up + open_part * (self._d_down - self._d_up)
        return self._node_coefficients(self._mass, damping)

    def step(self, p0: float, p1: float, p2: float) -> None:
        """Advance one time step.

        ``p0``, ``p1`` and ``p2`` are the polished-rod positions at the old time level,
        at the new one and one step later (the last one gives the acceleration of the
        top node, which the polished-rod load includes).
        """
        dt, n, v, f = self.dt, self.cells, self.v, self.f
        # The rod-fluid damping switches with the travelling valve, not with the
        # direction of the plunger: while the rods take up the fluid load the plunger is
        # held by its chamber, at rest or all but, and the valve is closed. The damping
        # of a step acts from half a step before the time level at which the step starts
        # to half a step after it, and it is that of the two valve states in proportion
        # to the time that each lasts: ``open_part`` of it with the valve open.
        was_open = self.valve_open
        open_part = self.open_after + (0.5 if was_open else 0.0)
        open_after = 0.5 if was_open else 0.0
        if open_part >= 1.0:
            keep, gain, ahead, behind, top_damping = self._down
        elif open_part <= 0.0:
            keep, gain, ahead, behind, top_damping = self._up
        else:
            keep, gain, ahead, behind, top_damping = self._mixed(open_part)

        # Plunger node: half a cell, pulled up by the load of the first cell and down by
        # the fluid load on the plunger. That load is taken implicitly, as a weighted
        # mean of its values one step ahead, now, and one and two steps back (see
        # _LOAD_WEIGHTS). It is solved before the other nodes, which it does not need:
        # it says whether the travelling valve opens or closes in this step.
        _, w_now, w_before, w_earlier = _LOAD_WEIGHTS
        pull = float(f[0])
        loads = (
            w_now * self.fluid_load
            + w_before * self.fluid_load_before
            + w_earlier * self.fluid_load_earlier
        )
        vp, stv, pb, filled, floor, is_open, slack = self._plunger(
            behind * self.vp + pull - loads, ahead
        )
        if is_open != was_open:
            # The valve changes state between this time level and the next: where the
            # slack of the plunger, taken as linear in time between the two, is zero.
            # Where the chamber fluid gives, the slack of a closed valve is what the
            # plunger still has to go down before the valve opens; where it does not, it
            # is in proportion to the fluid load that the rods still carry; and with the
            # valve open it is the travel of the plunger in a step. So one rule places
            # the opening and the closing. A cycle then follows the one before without a
            # jump when a valve event moves from one time step to the next, and the time
            # for which a valve is open, or closed, goes to nothing with the slack that
            # the plunger has in it.
            crossing = self.slack / (self.slack - slack)
            if was_open:
                open_part = self.open_after + min(crossing, 0.5)
                open_after = max(crossing - 0.5, 0.0)
            else:
                open_part = self.open_after + max(0.5 - crossing, 0.0)
                open_after = min(1.0 - crossing, 0.5)
            # The plunger again, with the damping of the step as it now is.
            keep, gain, ahead, behind, top_damping = self._mixed(open_part)
            vp, stv, pb, filled, floor, is_open, slack = self._plunger(
                behind * self.vp + pull - loads, ahead
            )
            if was_open and not is_open and self._turns():
                # The plunger once more, on the chamber between the valves. Its slack is
                # the same, and so is the place of the closing in the step.
                vp, stv, pb, filled, floor, is_open, slack = self._plunger(
                    behind * self.vp + pull - loads, ahead
                )
        self.stv, self.pb, self.floor, self.valve_open = stv, pb, floor, is_open
        self.slack, self.open_after = slack, open_after
        if is_open:
            self.kept = floor < 0.0 < stv
        if filled > self.charge:
            self.admitted += filled - self.charge
        else:
            self.discharged += self.charge - filled
        self.charge = filled

        inner = v[1:n]
        inner *= keep
        inner += gain * (f[1:] - f[:-1])
        v[n] = (p1 - p0) / dt

        now = self.fluid_load
        self.u_pump += dt * vp
        self.fluid_load_earlier, self.fluid_load_before = self.fluid_load_before, now
        self.fluid_load = (self.pd - self.pb) * self.ap
        self.vp = vp
        v[0] = vp

        f += self.load_step * (v[1:] - v[:-1])
        # Polished-rod load: the load of the top cell plus the force that accelerates
        # (and damps) the half cell above its centre.
        acceleration = (p2 - 2.0 * p1 + p0) / (dt * dt)
        velocity = (p2 - p0) / (2.0 * dt)
        self.top_load = float(f[n - 1]) + self.top_mass * (acceleration + top_damping * velocity)

    def _turns(self) -> bool:
        """Whether the plunger turns where its travelling valve closes in this step.

        It is asked where the valve closes above the standing valve, over a bottom of
        the chamber that is below it (``floor``). If the plunger turns there, the
        chamber is from now on the one between the valves: its bottom is the valve, and
        its content is what is above the valve. What was below the valve is counted
        with the fluid that left the chamber, as it is where the plunger passes the
        valve. A copy of the model is marched once in a descent: what it finds holds
        for every closing until the plunger is below the standing valve.
        """
        path = self.path
        if not self.kept or path is None:
            # The valve closes over the standing valve or below it: the descent is over.
            self.passes = False
            return False
        self.passes = self.passes or self._goes_on_below(path)
        if self.passes:
            return False
        self.discharged -= self.floor
        self.charge += self.floor
        self.floor, self.kept = 0.0, False
        return True

    def _goes_on_below(self, path: FloatArray) -> bool:
        """Whether a plunger whose valve closes goes on below the standing valve.

        The travelling valve closes in the step that is being taken, above the standing
        valve and over a bottom of the chamber that is below it. A copy of the model is
        marched ahead from that step, its chamber keeping its bottom, along the
        polished-rod positions ``path`` of the cycle. If its plunger is below the
        standing valve before its standing valve opens, the valve closed for an instant
        on the way down. If the standing valve opens first, or neither happens in one
        cycle, the plunger has turned.
        """
        n = len(path) - 2
        ahead = copy.copy(self)
        ahead.v, ahead.f, ahead.path = self.v.copy(), self.f.copy(), None
        for step in range(self.at, self.at + n):
            i = (step - 1) % n + 1
            _STEP(ahead, path[i - 1], path[i], path[i + 1])
            if ahead.stv < 0.0 or (not ahead.valve_open and ahead.pb == ahead.psuc):
                break
        return ahead.stv < 0.0

    def track_extremes(self) -> None:
        """Update the load envelope with the loads of the current time level."""
        f = self.f
        np.minimum(self.fmin, f, out=self.fmin)
        np.maximum(self.fmax, f, out=self.fmax)
        for i, (below, weight) in enumerate(self.ends):
            load = float(f[below]) + weight * float(f[below + 1] - f[below])
            self.end_min[i] = min(self.end_min[i], load)
            self.end_max[i] = max(self.end_max[i], load)
        self.top_min, self.top_max = (
            min(self.top_min, self.top_load),
            max(self.top_max, self.top_load),
        )
        self.pump_min = min(self.pump_min, self.fluid_load)
        self.pump_max = max(self.pump_max, self.fluid_load)

    def reset_extremes(self) -> None:
        """Start a new load envelope (each cycle is tracked on its own)."""
        self.fmin[:] = np.inf
        self.fmax[:] = -np.inf
        self.end_min = [math.inf] * len(self.ends)
        self.end_max = [-math.inf] * len(self.ends)
        self.top_min, self.top_max = math.inf, -math.inf
        self.pump_min, self.pump_max = math.inf, -math.inf

    @property
    def surface_load(self) -> float:
        """True load at the top of the rod string less the rod weight, N."""
        return self.static[-1] + self.top_load

    @property
    def pump_load(self) -> float:
        """True load on the bottom rod, N."""
        return self.static[0] + self.fluid_load

    # ------------------------------------------------------------------ #
    def rod_weight(self, polished_rod_diameter: float, weight_factor: float) -> float:
        """Rod weight in air less the wellhead pressure on the polished-rod shoulder, N."""
        a_pr = math.pi * polished_rod_diameter**2 / 4.0
        mass = sum(
            self.ror * a * weight_factor * sec.length
            for a, sec in zip(self.area, self.secs, strict=True)
        )
        return mass * _G - (self.p_col[-1] - _P_ATM) * (a_pr - self.area[-1])

    def profiles(self, weight_factor: float) -> dict[str, FloatArray]:
        """Load and stress envelopes along the string, from the surface down.

        The points are the two ends of every section (a change of diameter appears
        twice, with the rod area below and above it) and the centres of the cells
        between them.
        """
        ns, dx = len(self.secs), self.dx
        centres = (np.arange(self.cells) + 0.5) * dx
        weight_below = [0.0]  # rod weight (in fluid-free air) below each section end
        for k in range(ns):
            span = self.edges[k + 1] - self.edges[k]
            weight_below.append(
                weight_below[-1] + self.ror * self.area[k] * weight_factor * span * _G
            )
        height: list[float] = []
        lo: list[float] = []
        hi: list[float] = []
        area: list[float] = []

        def add(x: float, k: int, low: float, high: float) -> None:
            weight = (
                weight_below[k] + self.ror * self.area[k] * weight_factor * (x - self.edges[k]) * _G
            )
            height.append(x)
            lo.append(low + self.static[k] + weight)
            hi.append(high + self.static[k] + weight)
            area.append(self.area[k])

        tol = 1e-9 * self.db  # a cell centre that falls on a section end is that end
        for k in range(ns):
            if k == 0:
                add(0.0, 0, self.pump_min, self.pump_max)
            else:
                add(self.edges[k], k, self.end_min[k - 1], self.end_max[k - 1])
            inside = np.flatnonzero(
                (centres > self.edges[k] + tol) & (centres < self.edges[k + 1] - tol)
            )
            for c in inside:
                add(float(centres[c]), k, float(self.fmin[c]), float(self.fmax[c]))
            if k == ns - 1:
                add(self.db, k, self.top_min, self.top_max)
            else:
                add(self.edges[k + 1], k, self.end_min[k], self.end_max[k])
        x = np.asarray(height)
        depth = np.maximum(self.db - x, 0.0)
        low, high, areas = np.asarray(lo), np.asarray(hi), np.asarray(area)
        # Effective load: true load plus fluid pressure (gauge, as in the loads) times
        # rod area. At the pump end this is the fluid load on the plunger, (pd - pb) ap,
        # exactly (the pressure is written so that it is pd itself there), and it is
        # continuous across a change of diameter.
        p_top = self.p_col[-1]
        pressure = self.pd - _P_ATM - (self.pd - p_top) * x / self.db
        envelope = {
            "depth": depth,
            "min_load": low,
            "max_load": high,
            "min_stress": low / areas,
            "max_stress": high / areas,
            "min_effective_load": low + pressure * areas,
        }
        # The scheme counts its cells from the pump; the result runs from the surface
        # down, as the rod string is described and as ``diagnose`` reports.
        return {name: values[::-1].copy() for name, values in envelope.items()}


# The step of the model itself, for the copy that ``_RodModel._goes_on_below`` marches
# ahead: a class that extends the model to watch a run does not see those steps.
_STEP: Final = _RodModel.step


_MAX_CYCLES: Final = 100
"""Cap on the number of cycles when running to a periodic state."""
_SHORTEST_RUN: Final = 15.0
"""The time of the well, in seconds, that a run to a periodic state covers at least."""
_PERIODIC_TOL: Final = 1e-3
"""Tolerance of the default run on what its cycle still has to change before it is
periodic: the surface loads relative to their range, the effective plunger stroke and the
smallest valve spacing relative to the polished-rod stroke (see ``_is_periodic``)."""
_PERIODIC_CYCLES: Final = 5
"""Cycles over which the default run looks at how fast its changes shrink: the slowest of
them is what it expects of the cycles to come (see ``_is_periodic``)."""
_NO_FLOW: Final = 1e-9
"""Plunger travel with a valve open, as a fraction of the polished-rod stroke, at or below
which the valve counts as closed for the whole cycle."""


@dataclass(slots=True)
class _CycleRun:
    card: FloatArray  # rows: surface position, surface load, pump position, pump load
    previous: FloatArray  # surface loads of the cycle before the last
    status: RodPumpStatus  # "pump_tagging": the plunger passes the standing valve in the last cycle
    stroke: float  # plunger stroke relative to the barrel in the last cycle, m
    # Fluid that came in through the standing valve and that left through the travelling
    # valve in the last cycle, in the measure of the model's chamber content, m.
    admitted: float
    discharged: float
    min_valve_spacing: float  # smallest in the last cycle, m (negative: past the standing valve)
    cycle: int  # cycles simulated
    # Largest relative change over the last cycle (see ``_cycle_change``), and whether a
    # run that was to stop by itself did so before the largest number of cycles.
    change: float
    settled: bool


def _cycle_change(
    loads: FloatArray,
    earlier: FloatArray,
    taken_in_change: float,
    spacing_change: float,
    stroke_length: float,
) -> float:
    """How much a cycle differs from an earlier one, in the measure of the stop rule.

    The largest of three changes: that of the surface loads (``loads`` against
    ``earlier``, N) relative to their range, and those of the fluid taken in and of the
    smallest valve spacing (m) relative to the polished-rod stroke. The fluid taken in
    is counted as plunger travel at the intake pressure, and below the standing valve the
    spacing is the lowest point that the plunger reached. The surface card alone settles
    long before the pump chamber of a pump close to gas lock does.
    """
    return max(
        float(np.max(np.abs(loads - earlier))) / (float(np.ptp(loads)) or 1.0),
        abs(taken_in_change) / stroke_length,
        abs(spacing_change) / stroke_length,
    )


def _settles(changes: Sequence[float]) -> bool:
    """Whether the changes of the last cycles (the latest one last) leave nothing to come.

    Two conditions, both against ``_PERIODIC_TOL``. The last cycle changed by no more
    than the tolerance; and so will all the cycles to come together, if the changes go
    on shrinking as slowly as they did at their slowest in the cycles given:
    ``change · r / (1 − r)``, with ``r`` the largest ratio of a change to the one
    before it.

    The second condition keeps a slowly drifting run going: a pump with much free gas
    close to its tagging limit changes by a part in a thousand per cycle for a hundred
    cycles, and ends a tenth of its stroke away from where it was. The changes of such
    a run do not shrink evenly. Its drift slows down at once in the cycle in which the
    opening of a valve moves to another time step, and its surface loads can change by
    twice the trend in the cycle in which a steep part of the card does. The ratio of
    one change to the one before is then far below that of the run, for up to four
    cycles in the runs examined, and taken alone it ended runs up to 5 % of the stroke
    short of the periodic cycle (issue #153). Hence the slowest ratio of several cycles.

    A change a hundred times below the tolerance is accepted without the ratios
    (rounding, or a cycle that repeats only every other time).
    """
    change = changes[-1]
    if change <= 1e-2 * _PERIODIC_TOL:
        return True
    if change > _PERIODIC_TOL:
        return False
    slowest = 0.0
    for before, after in pairwise(changes):
        if not after < before:
            return False  # a change that does not shrink says nothing about what is to come
        slowest = max(slowest, after / before)
    return change * slowest / (1.0 - slowest) <= _PERIODIC_TOL


def _is_periodic(changes: Sequence[float], over_two: Sequence[float] = ()) -> bool:
    """Whether a run may stop, given the changes of its last cycles (the latest one last).

    ``changes`` holds the change of each cycle from the one before it, and ``over_two``
    that of each from the cycle two before it. A run stops on the first by the two
    conditions of ``_settles``.

    It also stops on the second by the same two conditions, if its last cycle is within
    the tolerance of the one before it and the run is seen to take turns: each of the
    cycles given is nearer to the cycle two before it than to the one before it. That is
    for the run whose cycles come to the periodic one from both sides in turn, or go
    between two cycles for ever. Nearly half of the runs of random wells do the first,
    most of them fast enough for the two conditions as they are. The slow ones are
    mostly pumps that tag, in which the bottom that one cycle leaves is the chamber of
    the next. The second happens where the travelling valve of such a pump opens for an
    instant in one cycle and not in the next, while the plunger is all but held and the
    rods above it move: the rod-fluid damping follows the valve, and the two cycles
    differ by that instant of the other damping (issue #216).

    The changes of such a run from one cycle to the next shrink slowly or not at all,
    and the two conditions hold of them late or never. Yet they do not add up: each
    takes back most of the one before it, and the cycle that the run is heading for lies
    between two that follow each other. What can add up is what the run changes over two
    cycles. At least two of those changes are needed, so that one is seen to shrink.

    A run that comes from one side is left to its changes from cycle to cycle, which do
    add up. Its changes over two cycles can shrink fast for a few cycles while it is far
    from its cycle: one pump with free gas, a thousandth of its dead space above its
    tagging limit, had the two conditions hold of them 4.7 tolerances away, eight cycles
    before its own changes ended it. A run that takes turns and loses half of each
    change or more is not seen to do so either, a cycle ``a (-r)^n`` being nearer to the
    one two before it only if ``r > 1/2``; the two conditions end that one as soon as
    its change is within the tolerance.
    """
    if _settles(changes):
        return True
    if changes[-1] > _PERIODIC_TOL or len(over_two) < 2:
        return False
    takes_turns = all(
        two < one for one, two in zip(reversed(changes), reversed(over_two), strict=False)
    )
    return takes_turns and _settles(over_two)


def _check_finite(run: _CycleRun) -> _CycleRun:
    """The run, if its cards and strokes are finite.

    A result is never ``"ok"`` without numbers, and the comparisons that would set
    another status are false for NaN: a run that is not finite raises
    :class:`~rodlift.exceptions.RodliftError`.
    """
    numbers = (run.stroke, run.admitted, run.discharged, run.min_valve_spacing)
    if not (np.all(np.isfinite(run.card)) and all(math.isfinite(float(x)) for x in numbers)):
        msg = (
            "the simulation gave cards that are not finite, from inputs that were checked: "
            "this is a defect of rodlift; please report it, with the call that gave it"
        )
        raise RodliftError(msg)
    return run


def _run_cycles(
    model: _RodModel,
    motion: PolishedRodMotion,
    points_per_cycle: int,
    n_min: int,
    n_max: int,
    *,
    adaptive: bool,
) -> _CycleRun:
    """March the rod model cycle by cycle; with ``adaptive``, stop once periodic."""
    n = points_per_cycle
    dtheta = 2.0 * math.pi / n
    # Polished-rod positions at the time levels of one cycle, with the level before the
    # first and the one after the last (the motion is periodic).
    position = np.empty(n + 2)
    position[1 : n + 1] = [motion.position(step * dtheta) for step in range(1, n + 1)]
    position[0], position[n + 1] = position[n], position[1]
    card = np.full((4, n), np.nan)
    previous = np.full(n, np.nan)
    # A plunger that passes the standing valve does not stop the run: it starts from
    # rest, and its first cycles can reach lower than the periodic cycle does, so only
    # the last cycle is judged. ``lowest`` is the lowest bottom that the plunger gave
    # the chamber in the cycle (see ``_RodModel.floor``): zero unless the plunger passed
    # the valve. A bottom that the chamber kept from the cycle before, with the
    # travelling valve open above the standing valve, is not one of the cycle: while
    # the chamber has such a bottom, what counts is where the plunger itself is.
    u_min, u_max, lowest = math.inf, -math.inf, 0.0
    stroke_length = float(np.ptp(position[1 : n + 1]))
    if not stroke_length > 0.0:
        msg = "the polished rod does not move: the motion has the same position at every angle"
        raise InvalidInputError(msg)
    # Fluid taken in and smallest valve spacing in the cycle before and in the one before
    # that, with the surface loads of the latter, and the changes of the last cycles from
    # each of the two (one more than the ratios that ``_is_periodic`` looks at).
    taken_in, spacing = math.nan, math.nan
    taken_in_earlier, spacing_earlier = math.nan, math.nan
    changes: deque[float] = deque(maxlen=_PERIODIC_CYCLES + 1)
    over_two: deque[float] = deque(maxlen=_PERIODIC_CYCLES + 1)
    settled = not adaptive
    cycle = 0
    model.path = position
    while cycle < n_max:
        cycle += 1
        earlier, previous = previous, card[1].copy()
        model.reset_extremes()
        model.admitted = model.discharged = 0.0
        u_min, u_max, lowest = math.inf, -math.inf, 0.0
        for step in range(1, n + 1):
            model.at = step
            model.step(position[step - 1], position[step], position[step + 1])
            stv = model.stv
            u_min, u_max = min(u_min, stv), max(u_max, stv)
            lowest = min(lowest, stv if model.kept else model.floor)
            model.track_extremes()
            card[:, step - 1] = (position[step], model.surface_load, model.u_pump, model.pump_load)
        # How much the cycle differs from the one before, and from the one before that
        # (the fluid taken in is in the measure of the model, at the highest pressure of
        # its table: ``tab_w[0]`` makes it plunger travel at the intake pressure).
        closest = lowest if lowest < 0.0 else u_min
        expansion = model.tab_w[0]
        if cycle > 1:
            changes.append(
                _cycle_change(
                    card[1],
                    previous,
                    (model.admitted - taken_in) * expansion,
                    closest - spacing,
                    stroke_length,
                )
            )
        if cycle > 2:
            over_two.append(
                _cycle_change(
                    card[1],
                    earlier,
                    (model.admitted - taken_in_earlier) * expansion,
                    closest - spacing_earlier,
                    stroke_length,
                )
            )
        taken_in_earlier, spacing_earlier = taken_in, spacing
        taken_in, spacing = model.admitted, closest
        if adaptive and cycle >= n_min and changes and _is_periodic(changes, over_two):
            settled = True
            break
    tagged = lowest < 0.0
    run = _CycleRun(
        card,
        previous,
        "pump_tagging" if tagged else "ok",
        stroke=u_max - u_min,
        admitted=model.admitted,
        discharged=model.discharged,
        # The chamber bottom is never above the plunger: where it went down, it is the
        # lowest point that the plunger reached.
        min_valve_spacing=lowest if tagged else u_min,
        cycle=cycle,
        change=changes[-1] if changes else math.inf,
        settled=settled,
    )
    return _check_finite(run)


def _check_speed(period: float) -> None:
    """Refuse the pumping speed at which a run to a periodic state has too many cycles.

    Such a run covers ``_SHORTEST_RUN`` at least, in whole cycles and one more, which from
    400 strokes/min are more than ``_MAX_CYCLES``. Nothing else would bound them (issue
    #435). A run whose cycles are given is not one of these.
    """
    alone = _SHORTEST_RUN / period + 1.0
    if alone < _MAX_CYCLES + 1:
        return
    cycles = f"{math.floor(alone)}" if alone < 1e9 else f"{alone:.3g}"
    msg = (
        f"at {60.0 / period:.4g} strokes/min a simulation would run {cycles} cycles, for the "
        f"{_SHORTEST_RUN:g} s of the well that it covers at least, and it runs {_MAX_CYCLES} "
        "at most by itself: check the pumping speed and its unit, or give the number of "
        "cycles to simulate (cycles)"
    )
    raise InvalidInputError(msg)


def _fewest_and_most_cycles(cycles: int | None, period: float) -> tuple[int, int]:
    """The cycles that a run has at least and at most: those given, or those of a run by itself."""
    if cycles is not None:
        return cycles, cycles
    _check_speed(period)
    return int(_SHORTEST_RUN / period + 1.0), _MAX_CYCLES


def _check_inputs(
    *,
    points_per_cycle: int | None,
    cycles: int | None,
    discharge_pressure: float | None,
    intake_pressure: float,
    wellhead_pressure: float,
    pump_temperature: float,
    surface_temperature: float,
    water_compressibility: float,
    damping_viscosity: float,
    damping_factor: float,
    fillage: float,
) -> tuple[float, float, float, float, float, float | None, float]:
    """Validate the scalar inputs of :func:`simulate` (warn on suspicious units).

    Returns the intake pressure, the wellhead pressure, the pump and the surface
    temperatures, the damping viscosity, the discharge pressure (None when not given)
    and the fillage, as floats.
    """
    if points_per_cycle is not None:
        require_count(
            "points_per_cycle", points_per_cycle, minimum=2, maximum=_MAX_POINTS_PER_CYCLE
        )
    if cycles is not None:
        require_count("cycles", cycles)
    (
        intake_pressure, wellhead_pressure, pump_temperature, surface_temperature,
        damping_viscosity, fillage,
    ) = require_numbers(
        _SIMULATE_NUMBERS, intake_pressure, wellhead_pressure, pump_temperature,
        surface_temperature, damping_viscosity, fillage,
    )  # fmt: skip
    _require_fillage(fillage)
    if discharge_pressure is not None:
        discharge_pressure = require_number("discharge_pressure", discharge_pressure, finite=False)
    for name, value in (
        ("intake_pressure", intake_pressure),
        ("wellhead_pressure", wellhead_pressure),
        ("pump_temperature", pump_temperature),
        ("surface_temperature", surface_temperature),
        ("water_compressibility", water_compressibility),
    ):
        require_finite(name, value, positive=True)
        require_scale(name, value)
    if discharge_pressure is not None:
        require_finite("discharge_pressure", discharge_pressure, positive=True)
        require_scale("discharge_pressure", discharge_pressure)
    for name, value in (
        ("damping_viscosity", damping_viscosity),
        ("damping_factor", damping_factor),
    ):
        require_finite(name, value)
        if value < 0.0:
            msg = f"{name} must be non-negative"
            raise InvalidInputError(msg)
        require_scale(name, value, zero=True)
    check_pressure("intake_pressure", intake_pressure)
    check_pressure("wellhead_pressure", wellhead_pressure)
    check_temperature("pump_temperature", pump_temperature)
    check_temperature("surface_temperature", surface_temperature)
    return (
        intake_pressure, wellhead_pressure, pump_temperature, surface_temperature,
        damping_viscosity, discharge_pressure, fillage,
    )  # fmt: skip


def _warn_about_result(
    status: RodPumpStatus,
    card: FloatArray,
    previous: FloatArray,
    stroke_length: float,
    cycles: tuple[int, int],
    *,
    free_gas: float,
    fillage: float,
    min_valve_spacing: float,
    pump_stroke: float,
    expansion: float,
    took_in: bool,
    drift: float | None,
) -> None:
    """Warn about results that are not a normal, periodic pumping cycle.

    ``previous`` holds the surface loads of the cycle before the last; ``cycles`` is
    ``(cycles simulated, largest number of cycles)``; ``min_valve_spacing`` is the
    smallest valve spacing of the last cycle, m, and ``drift`` the relative change of the
    last cycle of a run that was to stop by itself and did not (``None`` otherwise). The
    others are used for a pump that does not pump: ``free_gas`` is the gas fraction of
    what the pump takes in at the intake and ``fillage`` the fillage of the pump,
    ``pump_stroke`` the stroke of the plunger in its barrel in the last cycle, m,
    ``expansion`` the volume of the chamber fluid at the intake pressure over its volume
    at the discharge pressure, and ``took_in`` whether fluid came in through the standing
    valve in the last cycle.
    """
    cycle, n_cycles = cycles
    if status == "pump_tagging":
        report(
            f"the plunger reaches the standing valve in cycle {cycle}, the last one "
            f"simulated, and would pass it by {-min_valve_spacing:.3g} m: the pump lacks "
            "that much valve spacing (dead_space). The contact is not modelled: the cards "
            "and the load envelope are those of the same pump with the standing valve "
            "lower by that distance, and the pump displacement and the liquid rate of the "
            "pump as it is spaced have no value (NaN)",
            SimulationWarning,
        )
    if status == "not_pumping":
        # What the run shows, and neither a cause nor a cure (#509). A pump whose plunger
        # has most of the stroke and whose fluid takes more of it (a gas lock), a pump
        # whose rods and tubing stretch under the fluid load by as much as the polished
        # rod travels, which does not pump a liquid either, and a pump with something of
        # each all end here, and the status does not tell them apart. The two travels do.
        # The fluid that fills the chamber at its shortest, at the discharge pressure,
        # fills ``expansion`` times that length at the intake pressure: the standing valve
        # opens where the plunger has travelled the difference, and what it travels
        # beyond that is the effective stroke. The plunger of a cycle that repeats and
        # takes in nothing travels no more than that.
        again = "a run of more cycles says whether the pump pumps"
        if took_in:
            # Such a cycle leaves more fluid in the chamber than it found. None left on
            # the way down, so what it found is less than fits between the valves at
            # their closest, and it reaches the intake pressure in less travel than that
            # fluid takes: the two travels do not say where the standing valve opened.
            said = (
                "fluid came in through its standing valve in the last cycle and none left "
                f"through its travelling valve. That cycle is not one that repeats: {again}"
            )
        else:
            gas = "no free gas"
            if fillage < 1.0:  # not all of it is free gas of the fluid
                gas = (
                    f"{100.0 * free_gas:.3g} % gas by volume at the intake, at a fillage of "
                    f"{fillage:.3g}"
                )
            elif free_gas > 0.0:
                gas = f"{100.0 * free_gas:.3g} % free gas by volume at the intake"
            needed = min_valve_spacing * (expansion - 1.0)
            said = (
                "no fluid came in through its standing valve in the last cycle. The plunger "
                f"travels {pump_stroke:.3g} m in its barrel under a polished-rod stroke of "
                f"{stroke_length:.3g} m, and the fluid between the valves ({gas}), "
                f"{min_valve_spacing:.3g} m apart at their closest, takes {needed:.3g} m of "
                "plunger travel to go from the discharge pressure to the intake pressure, "
                "where the standing valve opens"
            )
            if pump_stroke > needed:
                # The valve stayed closed over more travel than that: the chamber held more
                # fluid than fits between the valves at their closest, and gave it out on
                # the way down. A run of a few given cycles can have such a cycle: it
                # starts from rest, with the chamber at the discharge pressure.
                said += (
                    ". The chamber held more fluid than that on the way up: the cycle is "
                    f"not one that repeats, and {again}"
                )
        report(f"the pump does not pump: {said}", SimulationWarning)
    if np.ptp(card[2]) < 0.01 * stroke_length:
        report(
            "the plunger hardly moves (stroke below 1 % of the polished-rod stroke): the "
            "fluid load exceeds what the rod string can lift; check the discharge pressure "
            "and the fluid viscosity",
            SimulationWarning,
        )
    if np.min(card[1]) < 0.0:
        report(
            "the polished-rod load becomes negative (rod string in compression at the "
            "surface, e.g. rod float with a viscous fluid)",
            SimulationWarning,
        )
    if drift is not None:
        report(
            f"the run did not become periodic in {cycle} cycles: the last one still differs "
            f"from the one before by {100.0 * drift:.2g} % (the largest of the changes of "
            "the surface loads, relative to their range, and of the effective plunger "
            "stroke and the smallest valve spacing, relative to the polished-rod stroke). "
            "The result is that of the last cycle and may be far from the periodic one, "
            "as for a pump with much free gas close to its tagging limit; pass cycles to "
            "run longer",
            ConvergenceWarning,
        )
    elif n_cycles > 1:
        change = float(np.max(np.abs(card[1] - previous)))
        if change > 0.01 * float(np.ptp(card[1])):
            report(
                f"the surface card changed by {change:.4g} N over the last cycle (more than "
                "1 % of the load range): not yet periodic; increase cycles",
                ConvergenceWarning,
            )


def _apparent_discharge_pressure(
    well: RodPumpSystem,
    options: SimulationOptions,
    *,
    intake_pressure: float,
    wellhead_pressure: float,
    pump_temperature: float,
    surface_temperature: float,
    fillage: float,
) -> float:
    """Discharge pressure for the apparent liquid rate of the pump, Pa.

    The rate is the full plunger displacement (polished-rod stroke) less the free gas at
    the intake, and less the gas that fills the rest of a pump that fills partly: an
    estimate made before the plunger stroke is known. That gas goes up the tubing with
    the fluid. A fluid model without
    a value there raises :class:`~rodlift.exceptions.CorrelationDomainError`: the traverse
    would refuse its ``liquid_rate``, which the caller of :func:`simulate` did not give.
    """
    pump, motion = well.pump, well.motion
    es = pump.gas_separation_efficiency
    alpha0 = free_gas_fraction(
        well.fluid, intake_pressure, pump_temperature, gas_separation_efficiency=es
    )
    if not math.isfinite(alpha0):
        msg = (
            f"the fluid model has no value at the pump intake ({intake_pressure:.6g} Pa, "
            f"{pump_temperature:.6g} K): the fraction of free gas there, from which the "
            f"discharge pressure is computed, is {alpha0!r}. The warnings of the fluid model "
            "say where it failed"
        )
        raise CorrelationDomainError(msg)
    q_apparent = pump.area * motion.stroke_length * motion.strokes_per_minute / 60.0
    liquid_rate = q_apparent * (1.0 - alpha0)
    if fillage < 1.0:
        liquid_rate *= fillage
    return _tubing_discharge_pressure(
        well.rods,
        well.tubing,
        well.fluid,
        liquid_rate=liquid_rate,
        wellhead_pressure=wellhead_pressure,
        pump_temperature=pump_temperature,
        surface_temperature=surface_temperature,
        gas_separation_efficiency=es,
        intake_pressure=intake_pressure,
        fillage=fillage,
        method=options.tubing_correlation,
        roughness=options.tubing_roughness,
    )


@overload
def simulate(
    system: RodPumpSystem,
    /,
    *,
    intake_pressure: float,
    wellhead_pressure: float,
    pump_temperature: float,
    surface_temperature: float,
    damping_viscosity: float,
    discharge_pressure: float | None = None,
    fillage: float = 1.0,
    points_per_cycle: int | None = None,
    cycles: int | None = None,
    damping_factor: float = 0.05,
    water_compressibility: float = WATER_COMPRESSIBILITY,
    options: SimulationOptions | None = None,
) -> RodPumpResult: ...
@overload
def simulate(
    rods: RodString,
    tubing: Tubing,
    pump: Pump,
    motion: PolishedRodMotion,
    fluid: BlackOil,
    *,
    intake_pressure: float,
    wellhead_pressure: float,
    pump_temperature: float,
    surface_temperature: float,
    damping_viscosity: float,
    discharge_pressure: float | None = None,
    fillage: float = 1.0,
    points_per_cycle: int | None = None,
    cycles: int | None = None,
    damping_factor: float = 0.05,
    water_compressibility: float = WATER_COMPRESSIBILITY,
    options: SimulationOptions | None = None,
) -> RodPumpResult: ...
def simulate(
    rods: RodString | RodPumpSystem,
    tubing: Tubing | None = None,
    pump: Pump | None = None,
    motion: PolishedRodMotion | None = None,
    fluid: BlackOil | None = None,
    *,
    intake_pressure: float,
    wellhead_pressure: float,
    pump_temperature: float,
    surface_temperature: float,
    damping_viscosity: float,
    discharge_pressure: float | None = None,
    fillage: float = 1.0,
    points_per_cycle: int | None = None,
    cycles: int | None = None,
    damping_factor: float = 0.05,
    water_compressibility: float = WATER_COMPRESSIBILITY,
    options: SimulationOptions | None = None,
) -> RodPumpResult:
    """Simulate the rod string, pump and surface motion and return dynamometer cards.

    The pump takes in the fluid that reaches its intake after downhole gas separation,
    free gas included. That gas is compressed before the travelling valve opens, and the
    fluid left between the valves expands again before the standing valve opens, so the
    pump takes in fluid over part of its stroke only (``effective_pump_stroke`` of the
    result), and ``liquid_rate`` is the liquid of that fluid. With enough gas, or enough
    room between the valves (``dead_space`` of the pump), neither valve opens: the
    result then has the status ``"not_pumping"`` and a rate of zero.

    A pump that fills partly, as in a well that supplies less than the plunger
    displaces, takes in gas besides the fluid of the well: with ``fillage`` below 1,
    that fraction of the volume taken in at the intake pressure is the fluid of the
    well, and the rest is gas at that pressure. The gas is compressed with the free gas
    of the fluid, and the travelling valve opens late in the downstroke, when the
    chamber has reached the discharge pressure: at a low intake pressure, just above
    the liquid (a fluid pound). :func:`~rodlift.nodal.rod_pump_operating_point` finds
    the fillage at which a pump delivers what the reservoir supplies.

    Parameters
    ----------
    rods, tubing, pump, motion
        System description (see :mod:`rodlift.rodpump.model`). In place of the five
        parts, the first argument may be a :class:`~rodlift.rodpump.RodPumpSystem`
        that holds them: ``simulate(system, intake_pressure=...)``.
    fluid
        Produced fluid (water cut, GOR and correlations).
    intake_pressure
        Pump intake pressure, Pa (absolute).
    wellhead_pressure
        Tubing-head pressure, Pa (absolute).
    pump_temperature, surface_temperature
        Temperatures at the pump and at the surface, K.
    damping_viscosity
        Viscosity of the fluid around the rods, Pa·s (rod-fluid shear damping).
    discharge_pressure
        Pump discharge pressure, Pa. If omitted it is computed with
        :func:`discharge_pressure` for the pump's apparent liquid rate: the full
        plunger displacement (polished-rod stroke) less the free gas at the intake, an
        estimate made before the plunger stroke and the oil shrinkage are known. For a
        consistent pair, pass the discharge pressure for the ``liquid_rate`` of a first
        run. With ``fillage`` below 1 the apparent rate is that fraction of it, and the
        gas of the fillage goes up the tubing with the fluid.
    fillage
        Fraction of the volume that the pump takes in, at the intake pressure, that is
        the fluid of the well: at least 1e-30 (the gas for each volume of the fluid is
        ``(1 − fillage)/fillage`` volumes), and at most 1, the default, for a pump that
        fills with that fluid. The rest is gas at the intake pressure and the pump
        temperature, which the pump draws from the annulus: gas of the gravity of the
        free gas of the intake, besides the gas of the fluid. Where the fluid has no
        free gas at the intake, it is gas of the gravity of the first gas that is free
        at a lower pressure, so that a run does not jump where the intake pressure
        passes the pressure of the first free gas: the lightest gas that the fluid
        model has (a gravity of 0.56 for a gas without non-hydrocarbon components), or
        all the gas of the fluid where the gas in solution is not heavier than all of
        it (a heavy oil, a heavy gas, much gas in solution). For a fluid without gas,
        of a GOR of 0 or water alone, it is gas of its ``gas_sg``. With a fluid that
        has no free gas at the intake, the fillage is the part of the barrel that is
        full of liquid at the top of the stroke, as in the sample case of Takacs (2015,
        p. 481); with free gas the liquid is a smaller part, the ``liquid_fraction`` of
        the result. The fillage that is read from a pump card, the net stroke over the
        gross stroke, is another number: the gas that is left when the travelling valve
        opens makes it larger.
    points_per_cycle
        Time steps per pumping cycle, which is also the number of points of each card
        (at most 25,000). Default: :func:`default_points_per_cycle`, a time step of at
        most 5 ms (1,500 points at 8 strokes/min). It says how far the loads are then
        from those of a finer grid: a few tenths of a percent in most wells, and more
        above 10 strokes/min and in rod strings shorter than 750 m. The error and the
        run time are roughly proportional to the time step and to its inverse,
        respectively: to check a result, double the points.
    cycles
        Number of cycles to simulate (the last one is returned). Default: run until
        the cycle is periodic, for at least the first whole number of cycles that lasts
        more than 15 s (3 cycles, 18 s, at 10 strokes/min) and at most 100 cycles. From
        400 strokes/min those 15 s are more than 100 cycles: at such a speed the number
        has to be given.
        Periodic means that the cycle differs from the one before by less than 0.1 %,
        and that the cycles to come would add less than 0.1 % more if the differences
        went on shrinking as slowly as they did at their slowest in the last five
        cycles: in the surface loads relative to their range, and in the effective
        plunger stroke and the smallest valve spacing relative to the polished-rod
        stroke. A run whose cycles differ from each other in turn, as those of a pump
        that tags can, is also periodic when its differences over two cycles meet the
        two conditions and its last cycle is within 0.1 % of the one before.
    damping_factor
        Gibbs' dimensionless damping factor.
    water_compressibility
        Isothermal compressibility of the water in the pump chamber, 1/Pa.
    options
        The numerical choices as one object, :class:`~rodlift.rodpump.SimulationOptions`:
        ``points_per_cycle``, ``cycles``, ``damping_factor`` and
        ``water_compressibility``, in place of the keywords of those names (which are
        then left out), and the correlation and the roughness of the tubing traverse
        that gives the discharge pressure when it is omitted.

    Returns
    -------
    RodPumpResult
        Surface and downhole cards of the last simulated cycle (positions in m, loads in
        N, counted from atmospheric pressure), the load and stress envelopes along the
        rod string (N, Pa), the plunger stroke and the part of it that takes in fluid
        (m), the pump displacement (m³/s at pump conditions), the liquid rate delivered
        (m³/s at stock-tank conditions), the discharge pressure used (Pa, absolute), the
        fillage and the liquid fraction of what the pump takes in, and the ``status`` of
        the run.

    Raises
    ------
    InvalidInputError
        For non-physical inputs; when a stress wave takes longer than one pumping cycle
        to travel the rod string (38 km of steel rods at 8 strokes/min); from 400
        strokes/min when ``cycles`` is not given; when ``points_per_cycle`` is too small
        to divide the rod string into two grid cells; and when the discharge pressure
        has to be computed but the tubing traverse cannot reach the pump (see
        :func:`discharge_pressure`). Also when a system is given together with one of
        its parts, or ``options`` together with one of the keywords that it holds.
    CorrelationDomainError
        If the fluid model has no value at a pressure of the pump chamber, from the
        intake to the discharge pressure: the message names the lowest such pressure,
        and the warnings of the fluid model say why, such as a z-factor that does not
        converge (at a discharge pressure of 900 MPa for a gassy oil). None was found
        in 4,000 random fluids with discharge pressures up to 80 MPa. Without
        ``discharge_pressure``, also if it has no value at the intake pressure, from
        which the discharge pressure is computed.
    RodliftError
        If the run gives cards that are not finite, which no checked input is known to
        do: a result is never ``"ok"`` without numbers. The error is a defect to
        report.

    Warns
    -----
    ConvergenceWarning
        If the run does not become periodic in 100 cycles, as can happen for a pump
        with much free gas close to its tagging limit; or, with ``cycles`` given, if
        the surface card still changes by more than 1 % of its load range over the
        last cycle. In both cases, increase ``cycles``.
    UnitsWarning
        If a pressure or temperature looks like psi/bar or °C/°F.
    SimulationWarning
        If the intake pressure is not below the discharge pressure; if the plunger
        reaches the standing valve or the pump does not pump (see ``status``); if the
        plunger hardly moves; if the polished-rod load becomes negative; or if the
        discharge pressure was computed with part of the tubing taken as gas that
        carries its liquid, as for a pump that fills very little or a fluid with a very
        high gas-oil ratio (see :func:`discharge_pressure`).
    CorrelationRangeWarning
        From the fluid-property correlations, for example when the fitted
        compressibility of a cool, heavy oil is negative (the oil is then compressed as
        its gas-free oil).

    Examples
    --------
    A 1.75 in pump at 800 m on a single-taper 7/8 in rod string, 2.5 m stroke at 5
    strokes/min, pumping a dead oil with 40 % water:

    >>> from rodlift.pvt import BlackOil
    >>> from rodlift.rodpump import Pump, RodSection, RodString, SurfaceMotion, Tubing
    >>> IN = 0.0254
    >>> rods = RodString(
    ...     (RodSection(length=800.0, diameter=0.875 * IN),), polished_rod_diameter=1.25 * IN
    ... )
    >>> tubing = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN)
    >>> pump = Pump(plunger_diameter=1.75 * IN, dead_space=0.5)
    >>> motion = SurfaceMotion(stroke_length=2.5, strokes_per_minute=5.0)
    >>> fluid = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.4)
    >>> result = simulate(
    ...     rods, tubing, pump, motion, fluid,
    ...     intake_pressure=1.5e6, wellhead_pressure=1.0e6,
    ...     pump_temperature=340.0, surface_temperature=300.0,
    ...     damping_viscosity=0.01,
    ... )
    >>> result.status
    'ok'
    >>> len(result.surface_load)  # points of each card: 12 s in steps of 5 ms
    2400
    >>> round(result.liquid_rate * 86400, 1)  # m³/d at stock-tank conditions
    26.0
    >>> round(result.peak_polished_rod_load / 1e3, 1)  # kN
    38.8
    """
    well = _as_system(rods, tubing, pump, motion, fluid)
    rods, tubing, pump, motion, fluid = well.rods, well.tubing, well.pump, well.motion, well.fluid
    options = _as_options(
        options,
        points_per_cycle=points_per_cycle,
        cycles=cycles,
        damping_factor=damping_factor,
        water_compressibility=water_compressibility,
    )
    points_per_cycle, cycles, damping_factor, water_compressibility = (
        options.points_per_cycle,
        options.cycles,
        options.damping_factor,
        options.water_compressibility,
    )
    _check_rods_fit(rods, tubing)
    (
        intake_pressure, wellhead_pressure, pump_temperature, surface_temperature,
        damping_viscosity, discharge_pressure, fillage,
    ) = _check_inputs(
        points_per_cycle=points_per_cycle,
        cycles=cycles,
        discharge_pressure=discharge_pressure,
        intake_pressure=intake_pressure,
        wellhead_pressure=wellhead_pressure,
        pump_temperature=pump_temperature,
        surface_temperature=surface_temperature,
        water_compressibility=water_compressibility,
        damping_viscosity=damping_viscosity,
        damping_factor=damping_factor,
        fillage=fillage,
    )  # fmt: skip
    es = pump.gas_separation_efficiency
    t_cycle = motion.period
    _check_travel(rods, t_cycle, "the pump")
    n_min, n_max = _fewest_and_most_cycles(cycles, t_cycle)
    if points_per_cycle is None:
        points_per_cycle = default_points_per_cycle(rods, motion)
    cells = _cells(rods, t_cycle, points_per_cycle)
    if cells < 2:
        needed = _minimum_points(rods, t_cycle)
        if needed > _MAX_POINTS_PER_CYCLE:
            msg = (
                f"the rod string ({rods.length:.4g} m) is too short for this pumping speed: "
                f"dividing it into two grid cells would take points_per_cycle = {needed}, "
                f"above the limit of {_MAX_POINTS_PER_CYCLE}"
            )
        else:
            msg = (
                f"points_per_cycle = {points_per_cycle} is too small for this rod string and "
                f"pumping speed: it needs at least {needed} to divide the string into two "
                "grid cells (the default, default_points_per_cycle(), is far larger)"
            )
        raise InvalidInputError(msg)
    dt = t_cycle / points_per_cycle

    pd = discharge_pressure
    if pd is None:
        pd = _apparent_discharge_pressure(
            well,
            options,
            intake_pressure=intake_pressure,
            wellhead_pressure=wellhead_pressure,
            pump_temperature=pump_temperature,
            surface_temperature=surface_temperature,
            fillage=fillage,
        )
    if intake_pressure >= pd:
        report(
            f"pump intake pressure ({intake_pressure:.4g} Pa) is not below the discharge "
            f"pressure ({pd:.4g} Pa): the well would flow without the pump",
            SimulationWarning,
        )

    model = _RodModel(
        rods,
        tubing,
        pump,
        # The chamber holds the fluid admitted after downhole separation.
        pump_fluid(fluid, intake_pressure, pump_temperature, gas_separation_efficiency=es),
        dt=dt,
        cells=cells,
        pd=pd,
        psuc=intake_pressure,
        wellhead_pressure=wellhead_pressure,
        pump_temperature=pump_temperature,
        damping_viscosity=damping_viscosity,
        damping_factor=damping_factor,
        water_compressibility=water_compressibility,
        fillage=fillage,
    )
    run = _run_cycles(model, motion, points_per_cycle, n_min, n_max, adaptive=cycles is None)
    card, previous, status = run.card, run.previous, run.status
    weight = model.rod_weight(rods.polished_rod_diameter, rods.weight_factor)
    card[1] += weight
    previous += weight
    prof = model.profiles(rods.weight_factor)
    # What the simulated pump does. The fluid comes in at the intake pressure, where the
    # chamber grows by its volume; its stock-tank liquid is what the pump delivers in the
    # cycle. A tagging run is that of the pump with the valve spacing that it lacks.
    stroke = float(run.stroke)
    at_intake = model.tab_w[0]
    effective = float(run.admitted * at_intake)
    rate = float(run.admitted * model.liquid * pump.area / t_cycle)
    if min(run.admitted, run.discharged) * at_intake <= _NO_FLOW * motion.stroke_length:
        effective = rate = 0.0
        if status == "ok":
            status = "not_pumping"
    respaced = (stroke, effective, rate)
    if status == "pump_tagging":  # the pump as it is spaced cannot run like that
        stroke = effective = rate = math.nan
    free_gas = 0.0
    if status == "not_pumping":
        # With the gas of a pump that fills partly, what the chamber itself took in.
        free_gas = (
            1.0 - model.liquid_fraction
            if fillage < 1.0
            else free_gas_fraction(
                fluid, intake_pressure, pump_temperature, gas_separation_efficiency=es
            )
        )
    _warn_about_result(
        status,
        card,
        previous,
        motion.stroke_length,
        (run.cycle, n_max),
        free_gas=free_gas,
        fillage=fillage,
        min_valve_spacing=float(run.min_valve_spacing),
        pump_stroke=respaced[0],
        expansion=at_intake,
        took_in=bool(run.admitted * at_intake > _NO_FLOW * motion.stroke_length),
        drift=None if run.settled else float(run.change),
    )
    # The angles that _run_cycles gave to the motion, one for each point of the cards.
    crank_angle = 2.0 * math.pi * np.arange(1, points_per_cycle + 1) / points_per_cycle
    return RodPumpResult(
        surface_position=card[0].copy(),
        surface_load=card[1].copy(),
        pump_position=card[2].copy(),
        pump_load=card[3].copy(),
        depth=prof["depth"],
        min_load=prof["min_load"],
        max_load=prof["max_load"],
        min_stress=prof["min_stress"],
        max_stress=prof["max_stress"],
        min_valve_spacing=float(run.min_valve_spacing),
        pump_displacement=stroke * pump.area / t_cycle,
        liquid_rate=rate,
        discharge_pressure=pd,
        status=status,
        min_effective_load=prof["min_effective_load"],
        pump_stroke=stroke,
        effective_pump_stroke=effective,
        respaced_pump_stroke=respaced[0],
        respaced_effective_pump_stroke=respaced[1],
        respaced_liquid_rate=respaced[2],
        crank_angle=crank_angle,
        time=crank_angle * (t_cycle / (2.0 * math.pi)),
        strokes_per_minute=motion.strokes_per_minute,
        stroke_length=motion.stroke_length,
        motion=motion,
        rods=rods,
        fillage=fillage,
        liquid_fraction=model.liquid_fraction,
    )
