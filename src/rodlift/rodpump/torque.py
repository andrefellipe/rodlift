"""Gearbox torque and counterbalance of beam pumping units.

Net torque on the speed reducer at constant crank speed, after the torque-factor method
of API Spec 11E [API11E]_ (Appendices B-E) extended with the articulating inertia of the
beam by Gibbs [Gibbs1975]_, as reproduced and applied by Takacs [Takacs2015]_ (§4.6):

``T = TF(θ) · [F(θ) − SU + I_b a(θ)/A²] + T_CB(θ)``

* ``TF`` is the torque factor of :class:`~rodlift.rodpump.PumpingUnit` (positive on the
  upstroke), ``F`` the polished-rod load, ``SU`` the structural unbalance (force at the
  polished rod that holds the beam horizontal with the pitmans disconnected; positive
  downward, i.e. for a tail-heavy beam), ``I_b`` the moment of inertia of the beam,
  horsehead, equalizer and pitmans about the saddle bearing, ``a`` the polished-rod
  acceleration and ``A`` the horsehead radius.
* Crank counterbalance: ``T_CB = −s M sin(θ_API + τ)`` with the maximum counterbalance
  moment ``M``, the crank phase (offset) angle ``τ`` and ``s = −1`` for reverse rotation.
  ``τ`` is negative when the counterweights lag the crank pin (phased Class I units) and
  positive for Class III units with crank counterbalance. The sign is that of API Spec 11E's
  worked examples; its Eq. E-11 (and Takacs' Eqs. 4.97, 4.111) print ``sin(θ − τ)``.
* Air counterbalance: ``T_CB = −TF(θ) · CBE(θ)`` with a counterbalance effect at the
  polished rod that falls linearly with the rod position from the tank pressure at the
  bottom of the stroke to that at the top (API Spec 11E Appendix D; Takacs Eq. 4.105).

Torques are positive when the reducer drives the crank in its direction of rotation.
Rotary inertia (cranks, counterweights, gearing) vanishes at constant crank speed and is
not included; neither is the structural torque efficiency.

References
----------
.. [API11E] American Petroleum Institute (1994). *Specification for Pumping Units*,
   API Spec 11E, 17th ed.
.. [Gibbs1975] Gibbs, S.G. (1975). "Computing gearbox torque and motor loading for beam
   pumping units with consideration of inertia effects." *J. Pet. Technol.*, 27(9),
   1153-1159.
.. [Takacs2015] Takacs, G. (2015). *Sucker-Rod Pumping Handbook*. Gulf Professional
   Publishing, Waltham, MA.
"""

from __future__ import annotations

import math
from dataclasses import KW_ONLY, dataclass, field
from typing import Final, Generic, Literal, TypeAlias, overload

import numpy as np

from rodlift._data import Input
from rodlift._deprecate import keyword_only_fields
from rodlift._echo import short
from rodlift._kinds import of_kind
from rodlift._results import Result, read_only
from rodlift._typing import ArrayLike, FloatArray, FloatOrArray, ValueT_co, as_array, to_output
from rodlift._validate import number_field, require_finite, require_number, require_numbers
from rodlift.exceptions import InvalidInputError
from rodlift.rodpump.diagnose import DiagnosticResult
from rodlift.rodpump.kinematics import PumpingUnit
from rodlift.rodpump.simulate import RodPumpResult

__all__ = [
    "AirCounterbalance",
    "Counterbalance",
    "CrankCounterbalance",
    "TorqueAnalysis",
    "TorqueComponents",
    "gearbox_torque",
    "max_moment_from_cbe",
    "optimum_counterbalance",
    "permissible_load",
    "torque_analysis",
]

_CRITERIA: Final[tuple[str, ...]] = ("equal_peaks", "minimum_load_factor")
"""The criteria of :func:`optimum_counterbalance`."""


@dataclass(frozen=True, slots=True, kw_only=True)
class CrankCounterbalance(Input):
    """Counterweights on the cranks.

    Attributes
    ----------
    max_moment
        Maximum counterbalance moment about the crankshaft ``M``, N·m.
    phase
        Crank phase (offset) angle ``τ``, rad: 0 for conventional units, negative when
        the weights lag the crank pin, positive for Class III units.
    """

    max_moment: float = field(metadata=of_kind("torque"))
    phase: float = field(default=0.0, metadata=of_kind("angle"))

    def __post_init__(self) -> None:
        number_field(self, "max_moment")
        if self.max_moment < 0.0:
            msg = "max_moment must be non-negative"
            raise InvalidInputError(msg)
        number_field(self, "phase")


@dataclass(frozen=True, slots=True, kw_only=True)
class AirCounterbalance(Input):
    """Air cylinder of an air-balanced unit (API Spec 11E Appendix D).

    The counterbalance effect at the polished rod is ``m (p − p_u)`` with the tank gauge
    pressure ``p`` falling linearly with the rod position from ``bottom_pressure`` to
    ``top_pressure``.

    Attributes
    ----------
    area_factor
        Constant ``m`` (API "M"): effective piston area referred to the polished rod, m².
    unbalance_pressure
        Gauge pressure ``p_u`` (API "S") that balances the beam assembly, Pa.
    bottom_pressure, top_pressure
        Tank gauge pressures at the bottom and the top of the stroke, Pa.
    """

    area_factor: float = field(metadata=of_kind("area"))
    unbalance_pressure: float = field(metadata=of_kind("pressure_difference"))
    bottom_pressure: float = field(metadata=of_kind("pressure_difference"))
    top_pressure: float = field(metadata=of_kind("pressure_difference"))

    def __post_init__(self) -> None:
        number_field(self, "area_factor", positive=True)
        for name in ("unbalance_pressure", "bottom_pressure", "top_pressure"):
            number_field(self, name)

    @overload
    def effect(self, position_fraction: float) -> float: ...
    @overload
    def effect(self, position_fraction: ArrayLike) -> FloatArray: ...
    def effect(self, position_fraction: ArrayLike) -> FloatOrArray:
        """Counterbalance effect at the polished rod, N, at a rod position (0 to 1).

        ``position_fraction`` may be a scalar or an array.

        Parameters
        ----------
        position_fraction
            Polished-rod position above the bottom of the stroke as a fraction of the
            stroke length, dimensionless (0 at the bottom, 1 at the top).

        Returns
        -------
        float or ndarray
            Counterbalance effect ``m (p − p_u)``, N: the polished-rod load that the air
            cylinder balances at that position (positive when it opposes the rod load).
        """
        x = as_array(position_fraction, "position_fraction")
        p = self.bottom_pressure - (self.bottom_pressure - self.top_pressure) * x
        return to_output(self.area_factor * (p - self.unbalance_pressure))


Counterbalance: TypeAlias = CrankCounterbalance | AirCounterbalance
"""The counterbalance of a pumping unit: :class:`CrankCounterbalance` or
:class:`AirCounterbalance`."""


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True, eq=False, repr=False)
class TorqueComponents(Result, Generic[ValueT_co]):
    """Gearbox torque, N·m (positive: the reducer drives the crank).

    ``float`` fields at one crank angle; arrays of a common shape when
    :func:`gearbox_torque` is given arrays of crank angles or loads. To a type checker
    the class is ``TorqueComponents[float]`` or ``TorqueComponents[FloatArray]``.

    Attributes
    ----------
    rod
        From the polished-rod load and the structural unbalance, ``TF (F − SU)``.
    counterbalance
        From the counterweights or the air cylinder.
    articulating
        From the inertia of the beam assembly, ``TF I_b a/A²``.
    net
        Sum of the three.
    """

    _: KW_ONLY
    rod: ValueT_co = field(metadata=of_kind("torque"))
    counterbalance: ValueT_co = field(metadata=of_kind("torque"))
    articulating: ValueT_co = field(metadata=of_kind("torque"))
    net: ValueT_co = field(metadata=of_kind("torque"))

    def __post_init__(self) -> None:
        read_only(self)


def _check(unit: PumpingUnit, counterbalance: Counterbalance) -> None:
    if isinstance(counterbalance, AirCounterbalance) != (unit.geometry == "air_balanced"):
        msg = "air-balanced units need an AirCounterbalance, other units a CrankCounterbalance"
        raise InvalidInputError(msg)
    phased = isinstance(counterbalance, CrankCounterbalance) and counterbalance.phase != 0.0
    if phased and unit.reverse_rotation:
        msg = "units with a crank phase angle turn in their reference direction only"
        raise InvalidInputError(msg)


@overload
def _counterbalance_torque(
    unit: PumpingUnit, counterbalance: Counterbalance, theta: float, tf: float
) -> float: ...
@overload
def _counterbalance_torque(
    unit: PumpingUnit, counterbalance: Counterbalance, theta: ArrayLike, tf: FloatOrArray
) -> FloatArray: ...
def _counterbalance_torque(
    unit: PumpingUnit, counterbalance: Counterbalance, theta: ArrayLike, tf: FloatOrArray
) -> FloatOrArray:
    if isinstance(counterbalance, AirCounterbalance):
        fraction = unit.position(theta) / unit.stroke_length
        return -tf * counterbalance.effect(fraction)
    sign = -1.0 if unit.reverse_rotation else 1.0
    # Array-like is typed as an array; a number among it is a float at run time.
    angle: FloatOrArray = unit.api_crank_angle(theta) + counterbalance.phase
    sin = math.sin(angle) if isinstance(angle, float) else np.sin(angle)
    return -sign * counterbalance.max_moment * sin


@overload
def gearbox_torque(
    unit: PumpingUnit,
    counterbalance: Counterbalance,
    theta: float,
    load: float,
    *,
    structural_unbalance: float = ...,
    beam_inertia: float = ...,
) -> TorqueComponents[float]: ...
@overload
def gearbox_torque(
    unit: PumpingUnit,
    counterbalance: Counterbalance,
    theta: ArrayLike,
    load: ArrayLike,
    *,
    structural_unbalance: float = ...,
    beam_inertia: float = ...,
) -> TorqueComponents[FloatArray]: ...
def gearbox_torque(
    unit: PumpingUnit,
    counterbalance: Counterbalance,
    theta: ArrayLike,
    load: ArrayLike,
    *,
    structural_unbalance: float = 0.0,
    beam_inertia: float = 0.0,
) -> TorqueComponents:
    """Net gearbox torque at one or more crank angles (see the module description).

    ``theta`` and ``load`` may be scalars or arrays (broadcast together); the fields of
    the result are then ``float`` or arrays of the broadcast shape.

    Parameters
    ----------
    unit
        Pumping unit (its crank speed sets the articulating inertia torque).
    counterbalance
        :class:`CrankCounterbalance`, or :class:`AirCounterbalance` for air-balanced units.
    theta
        Crank angle from the bottom of the stroke in the direction of rotation, rad.
    load
        Polished-rod load, N.
    structural_unbalance
        ``SU``, N (positive downward; take the sign from the manufacturer). Not used for
        air-balanced units, whose ``unbalance_pressure`` plays its part.
    beam_inertia
        Moment of inertia of the beam, horsehead, equalizer and pitmans about the saddle
        bearing, kg·m² (0 neglects articulating inertia, as API Spec 11E does).

    Returns
    -------
    TorqueComponents
        Rod, counterbalance, articulating and net torque, N·m (positive when the reducer
        drives the crank in its direction of rotation).

    Raises
    ------
    InvalidInputError
        If the counterbalance is not of the unit's kind, or if a crank angle, a load or
        another number is NaN or infinite.

    Examples
    --------
    A conventional C-228D-213-86 unit with 250,000 in·lbf of counterbalance, a quarter
    of a turn after the bottom of the stroke, under a polished-rod load of 40 kN:

    >>> import math
    >>> from rodlift import units
    >>> inch, inlbf = units.INCH, units.IN_LBF
    >>> unit = PumpingUnit(
    ...     geometry="class_i",
    ...     a=111 * inch, c=96.05 * inch, p=114 * inch, r=37 * inch, k=151.34 * inch,
    ...     i=96 * inch, strokes_per_minute=8.0,
    ... )
    >>> weights = CrankCounterbalance(max_moment=250_000 * inlbf)
    >>> torque = gearbox_torque(unit, weights, math.pi / 2, 40_000.0)
    >>> round(torque.rod), round(torque.counterbalance), round(torque.net)  # N·m
    (41532, -28223, 13309)
    """
    _check(unit, counterbalance)
    require_finite("load", load)
    structural_unbalance = require_number("structural_unbalance", structural_unbalance)
    beam_inertia = require_number("beam_inertia", beam_inertia)
    f = to_output(as_array(load, "load"))
    # Array-like is typed as an array; a number among it is a float at run time.
    tf: FloatOrArray = unit.torque_factor(theta)
    su = 0.0 if isinstance(counterbalance, AirCounterbalance) else structural_unbalance
    rod = tf * (f - su)
    articulating: FloatOrArray = (
        tf * beam_inertia * unit.acceleration(theta) / unit.a**2 if beam_inertia else 0.0
    )
    cb: FloatOrArray = _counterbalance_torque(unit, counterbalance, theta, tf)
    if isinstance(rod, float) and isinstance(cb, float) and isinstance(articulating, float):
        return TorqueComponents(
            rod=rod, counterbalance=cb, articulating=articulating, net=rod + cb + articulating
        )
    rod, cb, articulating = (
        np.array(x, dtype=np.float64) for x in np.broadcast_arrays(rod, cb, articulating)
    )
    return TorqueComponents(
        rod=rod, counterbalance=cb, articulating=articulating, net=rod + cb + articulating
    )


def max_moment_from_cbe(
    unit: PumpingUnit,
    cbe: float,
    *,
    phase: float = 0.0,
    structural_unbalance: float = 0.0,
    api_crank_angle: float = math.pi / 2,
) -> float:
    """Maximum counterbalance moment from a measured counterbalance effect, N·m.

    ``M = TF (CBE − SU) / (s sin(θ_c + τ))`` [Takacs2015]_ (Eq. 4.99), where the counterbalance
    effect ``CBE`` (N) is the polished-rod load that balances the counterweights with the
    crank held at the API crank angle ``θ_c`` (usually 90° or 270°, in rad).

    Parameters
    ----------
    unit
        Pumping unit (crank-counterbalanced).
    cbe
        Counterbalance effect ``CBE`` measured at the polished rod, N.
    phase
        Crank phase (offset) angle ``τ``, rad (see :class:`CrankCounterbalance`).
    structural_unbalance
        ``SU``, N (positive downward; take the sign from the manufacturer).
    api_crank_angle
        Crank angle ``θ_c`` at which the effect was measured, rad, in the API Spec 11E
        convention of the unit's geometry (not from the bottom of the stroke).

    Returns
    -------
    float
        Maximum counterbalance moment ``M`` about the crankshaft, N·m.

    Raises
    ------
    InvalidInputError
        If ``unit`` is air-balanced, if a number is NaN or infinite, or if the
        counterweights exert no torque at ``api_crank_angle``.
    """
    if unit.geometry == "air_balanced":
        msg = (
            "an air-balanced unit has no crank counterweights to find the moment of: its "
            "counterbalance is the air pressure of an AirCounterbalance"
        )
        raise InvalidInputError(msg)
    cbe, phase, structural_unbalance, api_crank_angle = (
        require_number(name, value)
        for name, value in (
            ("cbe", cbe),
            ("phase", phase),
            ("structural_unbalance", structural_unbalance),
            ("api_crank_angle", api_crank_angle),
        )
    )
    sign = -1.0 if unit.reverse_rotation else 1.0
    theta = (sign * (api_crank_angle - unit.bottom_crank_angle)) % (2.0 * math.pi)
    denominator = sign * math.sin(api_crank_angle + phase)
    if abs(denominator) < 1e-6:
        msg = "the counterweights exert no torque at this crank angle"
        raise InvalidInputError(msg)
    return unit.torque_factor(theta) * (cbe - structural_unbalance) / denominator


def permissible_load(
    unit: PumpingUnit,
    counterbalance: Counterbalance,
    theta: float,
    rating: float,
    *,
    structural_unbalance: float = 0.0,
) -> tuple[float, float]:
    """Range of polished-rod loads (N) that keeps the gearbox torque within ``±rating``.

    The permissible-load envelope of Gault, as given by Takacs [Takacs2015]_ (Eqs.
    4.126-4.128, Example 4.20; both torque limits, p. 346). Inertia is neglected. Near the
    ends of the stroke, where the torque factor vanishes, the range is unbounded.

    Parameters
    ----------
    unit
        Pumping unit.
    counterbalance
        :class:`CrankCounterbalance`, or :class:`AirCounterbalance` for air-balanced units.
    theta
        Crank angle from the bottom of the stroke in the direction of rotation, rad.
    rating
        Peak torque rating of the gear reducer, N·m (positive).
    structural_unbalance
        ``SU``, N (positive downward; take the sign from the manufacturer). Not used for
        air-balanced units, whose ``unbalance_pressure`` plays its part.

    Returns
    -------
    tuple of float
        Lowest and highest polished-rod load at this crank angle, N, for which the net
        torque stays between ``−rating`` and ``+rating``; ``(-inf, inf)`` where the
        torque factor vanishes.

    Raises
    ------
    InvalidInputError
        If the counterbalance is not of the unit's kind, if ``theta`` or
        ``structural_unbalance`` is NaN or infinite, or if ``rating`` is not a positive
        finite number.
    """
    _check(unit, counterbalance)
    theta = require_number("theta", theta)
    rating = require_number("rating", rating, positive=True)
    structural_unbalance = require_number("structural_unbalance", structural_unbalance)
    tf = unit.torque_factor(theta)
    if abs(tf) < 1e-9 * unit.stroke_length:
        return -math.inf, math.inf
    su = 0.0 if isinstance(counterbalance, AirCounterbalance) else structural_unbalance
    cb = _counterbalance_torque(unit, counterbalance, theta, tf)
    upper = (rating - cb) / tf + su
    lower = (-rating - cb) / tf + su
    return min(lower, upper), max(lower, upper)


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True, eq=False, repr=False)
class TorqueAnalysis(Result):
    """Gearbox torque over a simulated pumping cycle, N·m.

    Attributes
    ----------
    theta
        Crank angle from the bottom of the stroke, rad (the card's points).
    rod, counterbalance, articulating, net
        Torque components at each point (see :class:`TorqueComponents`).
    peak, minimum
        Largest and smallest net torque.
    cyclic_load_factor
        RMS over mean net torque (Takacs Eq. 4.131); NaN when the mean is not positive.
    """

    _: KW_ONLY
    theta: FloatArray = field(metadata=of_kind("angle"))
    rod: FloatArray = field(metadata=of_kind("torque"))
    counterbalance: FloatArray = field(metadata=of_kind("torque"))
    articulating: FloatArray = field(metadata=of_kind("torque"))
    net: FloatArray = field(metadata=of_kind("torque"))
    peak: float = field(metadata=of_kind("torque"))
    minimum: float = field(metadata=of_kind("torque"))
    cyclic_load_factor: float = field(metadata=of_kind(None))

    def __post_init__(self) -> None:
        read_only(self)


def _require_simulated(result: object, *, keeps: str, instead: str) -> None:
    """Refuse a result that is not a simulated card, saying what was to be read of it.

    A result of :func:`~rodlift.rodpump.diagnose` holds the pump card and the loads along
    the string. The surface card and the speed that it was diagnosed from are inputs of
    ``diagnose`` and are not kept in it, so a function that reads them takes a result of
    :func:`~rodlift.rodpump.simulate` alone. Given a diagnosed card, such a function
    failed with ``AttributeError`` (issue #375); the check of a measured card is issue
    #352.
    """
    if isinstance(result, RodPumpResult):
        return
    if isinstance(result, DiagnosticResult):
        msg = (
            f"result is a card of diagnose, which does not keep {keeps}: give the result "
            f"of simulate (a RodPumpResult). {instead}"
        )
        raise InvalidInputError(msg)
    msg = f"result must be a RodPumpResult, got {short(result)}"
    raise InvalidInputError(msg)


def _card_angles(result: RodPumpResult, unit: PumpingUnit) -> FloatArray:
    """Crank angle of each point of the surface card, rad; refuses a card of another unit."""
    _require_simulated(
        result,
        keeps="the surface card and the motion that the torque is computed from",
        instead=(
            "The torque of a measured card comes from gearbox_torque, with its loads at "
            "their crank angles"
        ),
    )
    simulated = result.motion
    if isinstance(simulated, PumpingUnit) and simulated != unit:
        msg = (
            "the card was simulated with another pumping unit than the one given: the "
            "torque factors of this unit do not belong to its loads. Give result.motion "
            "as the unit, or simulate with this unit"
        )
        raise InvalidInputError(msg)
    # A card of a measured motion, or one built by hand, carries no unit: the stroke is
    # all that can be compared.
    stroke = float(np.nanmax(result.surface_position) - np.nanmin(result.surface_position))
    if abs(stroke - unit.stroke_length) > 0.01 * unit.stroke_length:
        msg = "the card was not simulated with this pumping unit (stroke lengths differ)"
        raise InvalidInputError(msg)
    if result.crank_angle is not None:
        return result.crank_angle
    # Equal steps from the bottom of the stroke: 0, 2π/n, ..., 2π(n − 1)/n.
    n = len(result.surface_load)
    return 2.0 * math.pi * np.arange(n) / n


def torque_analysis(
    result: RodPumpResult,
    unit: PumpingUnit,
    counterbalance: Counterbalance,
    *,
    structural_unbalance: float = 0.0,
    beam_inertia: float = 0.0,
) -> TorqueAnalysis:
    """Gearbox torque over the surface card of :func:`~rodlift.rodpump.simulate`.

    ``result`` must come from simulating with ``unit`` as the polished-rod motion. A
    result of :func:`~rodlift.rodpump.simulate` knows the motion it was simulated with
    (``result.motion``): a card of another pumping unit is refused, whatever its stroke.
    A card of a measured motion (:class:`~rodlift.rodpump.SurfaceMotion`) or one built by
    hand is accepted when its stroke is within 1 % of that of the unit, with the crank
    angles of the result (``crank_angle``). A result without them is read as a card
    sampled in equal steps from the bottom of the stroke, at ``0, 2π/n, …, 2π(n − 1)/n``
    for ``n`` points: its first point is the bottom. A result of
    :func:`~rodlift.rodpump.simulate` has its angles, which go from just after the bottom
    to ``2π``.

    Parameters
    ----------
    result
        Result of :func:`~rodlift.rodpump.simulate`: its surface card gives the
        polished-rod load (N) at equally spaced crank angles over one cycle.
    unit
        Pumping unit the card was simulated with.
    counterbalance
        :class:`CrankCounterbalance`, or :class:`AirCounterbalance` for air-balanced units.
    structural_unbalance
        ``SU``, N (positive downward; take the sign from the manufacturer). Not used for
        air-balanced units, whose ``unbalance_pressure`` plays its part.
    beam_inertia
        Moment of inertia of the beam, horsehead, equalizer and pitmans about the saddle
        bearing, kg·m² (0 neglects articulating inertia, as API Spec 11E does).

    Returns
    -------
    TorqueAnalysis
        Torque components at each point of the card, with the peak and minimum net
        torque, N·m (positive when the reducer drives the crank in its direction of
        rotation), and the cyclic load factor.

    Raises
    ------
    InvalidInputError
        If ``result`` is not a result of :func:`~rodlift.rodpump.simulate`: a card of
        :func:`~rodlift.rodpump.diagnose` does not keep its surface card, and
        :func:`gearbox_torque` takes the loads of a measured card at their crank angles.
        If the card was simulated with another pumping unit, or if its stroke is not
        within 1 % of that of ``unit``; or if ``structural_unbalance`` or
        ``beam_inertia`` is not a number.

    Examples
    --------
    The guide "Designing a rod-pumped well" (section "Can the pumping unit carry it?")
    runs the complete calculation: ``torque_analysis(result, unit,
    CrankCounterbalance(max_moment=moment))`` on the result of simulating with ``unit``.
    """
    structural_unbalance, beam_inertia = require_numbers(
        ("structural_unbalance", "beam_inertia"), structural_unbalance, beam_inertia
    )
    thetas = _card_angles(result, unit)
    parts = [
        gearbox_torque(
            unit,
            counterbalance,
            float(t),
            float(f),
            structural_unbalance=structural_unbalance,
            beam_inertia=beam_inertia,
        )
        for t, f in zip(thetas, result.surface_load, strict=True)
    ]
    net = np.array([p.net for p in parts])
    mean = float(np.nanmean(net))
    clf = float(np.sqrt(np.nanmean(net**2)) / mean) if mean > 0.0 else math.nan
    return TorqueAnalysis(
        theta=thetas,
        rod=np.array([p.rod for p in parts]),
        counterbalance=np.array([p.counterbalance for p in parts]),
        articulating=np.array([p.articulating for p in parts]),
        net=net,
        peak=float(np.nanmax(net)),
        minimum=float(np.nanmin(net)),
        cyclic_load_factor=clf,
    )


def optimum_counterbalance(
    result: RodPumpResult,
    unit: PumpingUnit,
    *,
    phase: float = 0.0,
    structural_unbalance: float = 0.0,
    beam_inertia: float = 0.0,
    criterion: Literal["equal_peaks", "minimum_load_factor"] = "equal_peaks",
) -> float:
    """Maximum counterbalance moment (N·m) that balances the unit for a simulated card.

    Criteria [Takacs2015]_ (§4.6.4):

    * ``"equal_peaks"``: equal peak net torques on the upstroke and the downstroke (field
      practice; Takacs Eqs. 4.129-4.130 linearise it, solved here exactly).
    * ``"minimum_load_factor"``: minimum cyclic load factor (Takacs Eq. 4.131); since
      the counterweight torque averages to zero over a cycle, this is the moment that
      minimises the RMS net torque, ``(1/π) ∫ T_rod s sin(θ + τ) dθ`` on the uniform grid,
      or 0 where that moment is negative: the mean square of the net torque is a
      parabola in the moment, so 0 is then the best moment that a crank can carry.

    Crank-counterbalanced units only.

    Parameters
    ----------
    result
        Result of :func:`~rodlift.rodpump.simulate` with ``unit`` as the polished-rod
        motion.
    unit
        Pumping unit the card was simulated with.
    phase
        Crank phase (offset) angle ``τ``, rad (see :class:`CrankCounterbalance`).
    structural_unbalance
        ``SU``, N (positive downward; take the sign from the manufacturer).
    beam_inertia
        Moment of inertia of the beam, horsehead, equalizer and pitmans about the saddle
        bearing, kg·m² (0 neglects articulating inertia, as API Spec 11E does).
    criterion
        ``"equal_peaks"`` or ``"minimum_load_factor"``.

    Returns
    -------
    float
        Maximum counterbalance moment ``M`` about the crankshaft, N·m (the
        ``max_moment`` of :class:`CrankCounterbalance`), never negative. With
        ``"equal_peaks"`` it is 0 when the upstroke peak does not exceed the downstroke
        peak without counterweights; with ``"minimum_load_factor"``, when the moment that
        minimises the RMS net torque is negative, as when the structural unbalance
        already offsets more than a light well needs.

    Raises
    ------
    InvalidInputError
        If ``criterion`` is not one of the two; if ``phase``, ``structural_unbalance`` or
        ``beam_inertia`` is not a number; if ``result`` is not a result of
        :func:`~rodlift.rodpump.simulate`, or its card is not of ``unit``, as in
        :func:`torque_analysis`; or if the unit is air-balanced, or turns in reverse with
        a ``phase`` that is not zero.

    Examples
    --------
    The guide "Designing a rod-pumped well" balances a unit for each candidate design:
    ``optimum_counterbalance(result, unit)`` followed by :func:`torque_analysis` with
    ``CrankCounterbalance(max_moment=...)``.
    """
    if criterion not in _CRITERIA:
        msg = f"criterion must be 'equal_peaks' or 'minimum_load_factor', got {short(criterion)}"
        raise InvalidInputError(msg)
    phase, structural_unbalance, beam_inertia = require_numbers(
        ("phase", "structural_unbalance", "beam_inertia"), phase, structural_unbalance, beam_inertia
    )
    base = torque_analysis(
        result,
        unit,
        CrankCounterbalance(max_moment=0.0, phase=phase),
        structural_unbalance=structural_unbalance,
        beam_inertia=beam_inertia,
    )
    sign = -1.0 if unit.reverse_rotation else 1.0
    g = np.array([sign * math.sin(unit.api_crank_angle(float(t)) + phase) for t in base.theta])
    loads = base.rod + base.articulating  # torque the counterweights must offset
    if criterion == "minimum_load_factor":
        # The mean square of the net torque is a parabola in the moment: over the moments
        # that a crank can carry, its smallest value is at the vertex or at 0.
        return max(0.0, float(np.sum(loads * g) / np.sum(g * g)))
    upstroke = base.theta <= unit.upstroke_angle

    def imbalance(moment: float) -> float:
        net = loads - moment * g
        return float(np.nanmax(net[upstroke]) - np.nanmax(net[~upstroke]))

    lo, hi = 0.0, float(np.nanmax(np.abs(loads)) / max(float(np.nanmax(np.abs(g))), 1e-12)) * 4.0
    if imbalance(lo) <= 0.0:
        return 0.0
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if imbalance(mid) > 0.0:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)
