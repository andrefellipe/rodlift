"""Pressure and temperature traverse along a pipe or well.

The pipe is divided into segments. Starting from a known pressure at one end, each
segment's pressure change is found by fixed-point iteration (Brill & Mukherjee 1999,
ch. 1): guess Δp, evaluate the fluid and flow conditions at the segment mid-point
(average pressure and temperature), compute the pressure gradient with the chosen
correlation, and repeat until the guess and the result agree. The iteration is
accelerated with secant steps and safeguarded by damping and bisection (see
``_Marcher.solve``).

By default the traverse chooses the segments itself, from an estimate of the error of
each step (see ``_march_adaptive``): long where the gradient varies slowly, a fraction
of a metre where it jumps, as at a change of flow regime. A march with equal segments
is second-order accurate where the gradient is smooth, but only first-order across a
jump, wherever it falls inside a segment: its end pressure moves in steps as the rate
or the pressure at the start moves the jump from one segment to the next. Equal
segments remain available (``segments``).

References
----------
.. [BrillMukherjee1999] Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in
   Wells*. SPE Monograph Vol. 17, Richardson, TX.
.. [Flanigan1958] Flanigan, O. (1958). "Effect of uphill flow on pressure drop in design
   of two-phase gathering systems." *Oil & Gas J.*, 56(10), 132-141.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import KW_ONLY, dataclass, field, replace
from fractions import Fraction
from typing import Any, Final, Literal, NamedTuple, TypeAlias, get_args

import numpy as np

from rodlift import units
from rodlift._deprecate import keyword_only_fields
from rodlift._echo import short
from rodlift._kinds import of_kind
from rodlift._report import collect, repeat, report, report_reading
from rodlift._results import Result, frozen, read_only
from rodlift._status import raise_for_status, require_status
from rodlift._typing import FloatArray
from rodlift._validate import (
    _P_MAX,
    _T_MAX,
    _T_MIN,
    check_pressure,
    check_temperature,
    require_count,
    require_number,
)
from rodlift.exceptions import (
    ConvergenceWarning,
    CorrelationDomainError,
    CorrelationRangeWarning,
    Diagnostic,
    InvalidInputError,
    RodliftWarning,
    UnitsWarning,
)
from rodlift.flow import (
    CorrelationMethod,
    FlowRegime,
    FlowState,
    GradientResult,
    _gradient,
)
from rodlift.flow._field import is_two_phase
from rodlift.flow.correlations import _Entry, _entry
from rodlift.flow.oil_water import LiquidDensityMethod
from rodlift.flow.patterns import FlowPattern, flow_pattern
from rodlift.pvt import BlackOil, FluidProperties
from rodlift.pvt.black_oil import AIR_DENSITY_STANDARD, WATER_DENSITY_STANDARD
from rodlift.pvt.liquid import LiquidViscosityMethod
from rodlift.traverse.geometry import Pipe, PipeSection
from rodlift.traverse.mixture import Rates, flow_state
from rodlift.traverse.temperature import (
    TemperatureModel,
    TemperatureProfile,
    shiu_beggs_relaxation_distance,
)

__all__ = ["TraverseResult", "TraverseStatus", "flanigan_factor", "pressure_traverse"]

TraverseStatus: TypeAlias = Literal[
    "ok", "below_atmospheric", "not_converged", "out_of_correlation_domain", "critical_flow"
]
"""How :func:`pressure_traverse` ended: the values of :attr:`TraverseResult.status`."""

_INITIAL_GRADIENT: Final = 0.2 * units.PSI / units.FT  # 0.2 psi/ft first guess
_TABLE_TEMPERATURES: Final = 10.0
"""Difference of temperature along a pipe, K, above which a PVT table without one is
reported. A typical oil is about 1 % denser 10 K below the temperature of its table."""
_VELOCITY_OF_ANOTHER_UNIT: Final = 100.0
"""Velocity of the stock-tank liquid alone, m/s, from which a rate is reported as one in
other units than m³/s. Liquids are pumped and produced at a few m/s, and 1 m³/d given
where m³/s is asked is 330 m/s in a tubing of 62 mm."""


def flanigan_factor(vsg: float) -> float:
    """Flanigan's elevation factor ``F_E = 1/(1 + 0.3264 v_sg^1.006)``, v_sg in ft/s.

    Fraction of the static liquid head that is not recovered in uphill sections of a
    near-horizontal gas-liquid pipeline [Flanigan1958]_. ``vsg`` is given in m/s.

    Parameters
    ----------
    vsg
        Superficial gas velocity, m/s (non-negative).

    Returns
    -------
    float
        Elevation factor ``F_E``, dimensionless (1 at zero gas velocity, falling toward
        0 as the gas velocity rises).
    """
    vsg = require_number("vsg", vsg)
    if vsg < 0.0:
        msg = f"vsg must be non-negative, got {vsg!r}"
        raise InvalidInputError(msg)
    v = vsg / units.FT
    return float(1.0 / (1.0 + 0.3264 * v**1.006))


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True, eq=False, repr=False)
class TraverseResult(Result):
    """Result of :func:`pressure_traverse`.

    Node arrays have one more element than segment arrays. Distances are measured from
    the pipe **inlet**, and every array runs from the inlet toward the outlet, whichever
    end the pressure was given at (``start``): two traverses of one pipe line up. A
    traverse that stops early holds the part of the pipe next to its ``start``. When the
    traverse chooses its steps the segments have different lengths, short ones around a
    change of flow regime.

    Attributes
    ----------
    distance
        Distance of each node from the inlet, m.
    elevation
        Elevation of each node relative to the inlet, m.
    pressure
        Absolute pressure at each node, Pa.
    temperature
        Temperature at each node, K.
    holdup, regime
        Liquid holdup and flow regime in each segment.
    friction, elevation_gradient, acceleration
        Pressure-gradient components in each segment, Pa/m.
    vsl, vsg, rho_l, rho_g
        Mid-segment superficial velocities (m/s) and phase densities (kg/m³).
    pattern
        Mechanistic flow pattern in each segment (only when requested).
    iterations
        Fixed-point iterations used in each segment.
    start
        End of the pipe where the pressure was given and the march began: ``"inlet"``
        or ``"outlet"``. The march ends at the other one (:attr:`end`).
    pressure_error
        Estimate of the error of the pressure at the last computed node (the one of
        :attr:`last_pressure`), Pa: the sum of the error estimates of the steps, when
        the traverse chose them (NaN with equal ``segments``, and when the traverse
        reached its bound of work and marched the rest of the pipe in equal segments;
        see ``status``). It is the error left by the step size, not that of the
        correlation. A sum, it can overstate the error of a traverse of many steps: where
        the pressure follows a jump of the gradient the errors of the steps do not add
        up.
    status
        ``"ok"``; ``"below_atmospheric"`` if the pressure would fall below one standard
        atmosphere (101,325 Pa) before the end of the pipe, or below the start pressure
        where that is lower, marching with the flow or against it down a descending pipe
        (arrays stop at the last valid node);
        ``"out_of_correlation_domain"`` if the correlation cannot be evaluated in some
        segment (:class:`~rodlift.exceptions.CorrelationDomainError`), if the fluid
        model gives no finite properties at a pressure that the march reaches, or if the
        pressure would rise above 1 GPa, or above a start pressure that is higher (arrays
        stop before it); ``"critical_flow"`` if the gradient of some segment was computed
        with the kinetic-energy group at its cap, i.e. the flow there is at or beyond
        critical (choked) flow and the conditions cannot exist in the pipe (see
        :attr:`rodlift.flow.GradientResult.critical_flow`; arrays stop before it);
        ``"not_converged"`` if some segment hit the iteration limit; if the gradient
        jumps across the solution of a segment (e.g. at a flow-regime boundary; the
        segment then ends where the pressure at its middle is that of the jump) and the
        error that this can cause, the jump of the gradient times the length of the
        segment, is more than ``error_tolerance`` allows (equal segments); if a chosen
        step keeps an error estimate above the tolerance at the smallest step size; or
        if a traverse that chooses its steps reached its bound of work, 100,000
        evaluations of the gradient and 1,000 more for each section of the pipe, and
        marched the rest in equal segments. The last estimate is kept. A stop is also
        reported with a :class:`~rodlift.exceptions.RodliftWarning`.
    diagnostics
        What the traverse says of its result without a warning, each a
        :class:`~rodlift.exceptions.Diagnostic`: the stretches of the pipe where the
        gradient jumps across the solution of segments, as at a change of flow regime,
        and the segments were kept because the error that the jump can cause in them is
        within the one allowed (``error_tolerance``). Empty for most traverses.

    Notes
    -----
    ``ok`` and ``raise_for_status()`` are the same in every result of rodlift that has
    a ``status``; "Results that did not succeed" in *Scope* has the list of the status
    names and says which values are NaN for each.
    """

    _: KW_ONLY
    distance: FloatArray = field(metadata=of_kind("length"))
    elevation: FloatArray = field(metadata=of_kind("length"))
    pressure: FloatArray = field(metadata=of_kind("pressure"))
    temperature: FloatArray = field(metadata=of_kind("temperature"))
    holdup: FloatArray = field(metadata=of_kind("fraction"))
    regime: tuple[FlowRegime, ...]
    friction: FloatArray = field(metadata=of_kind("pressure_gradient"))
    elevation_gradient: FloatArray = field(metadata=of_kind("pressure_gradient"))
    acceleration: FloatArray = field(metadata=of_kind("pressure_gradient"))
    vsl: FloatArray = field(metadata=of_kind("velocity"))
    vsg: FloatArray = field(metadata=of_kind("velocity"))
    rho_l: FloatArray = field(metadata=of_kind("density"))
    rho_g: FloatArray = field(metadata=of_kind("density"))
    iterations: tuple[int, ...] = field(metadata=of_kind(None))
    status: TraverseStatus = "ok"
    pattern: tuple[FlowPattern, ...] | None = field(default=None)
    pressure_error: float = field(default=math.nan, metadata=of_kind("pressure_difference"))
    start: Literal["inlet", "outlet"] = "inlet"
    diagnostics: tuple[Diagnostic, ...] = ()

    def __post_init__(self) -> None:
        require_status(self, get_args(TraverseStatus))
        read_only(self)

    def nodes(self) -> dict[str, FloatArray]:
        """What the traverse has at the nodes, as columns of one length.

        Returns
        -------
        dict
            ``distance`` (m), ``elevation`` (m), ``pressure`` (Pa) and ``temperature``
            (K) of each node, from the inlet toward the outlet: the arrays of the
            result. ``pandas.DataFrame(result.nodes())`` is a table of them.
        """
        return {
            "distance": self.distance,
            "elevation": self.elevation,
            "pressure": self.pressure,
            "temperature": self.temperature,
        }

    def segments(self) -> dict[str, Any]:
        """What the traverse has in the segments, as columns of one length.

        Returns
        -------
        dict
            One entry for each segment, from the inlet toward the outlet:
            ``inlet_distance`` and ``outlet_distance``, the distances of its two nodes
            (m), and ``length`` (m); then ``holdup``, ``regime``, ``friction``,
            ``elevation_gradient``, ``acceleration``, ``vsl``, ``vsg``, ``rho_l``,
            ``rho_g`` and ``iterations`` as in the result, and ``pattern`` when the
            traverse was asked for it. One less than the nodes.
            ``pandas.DataFrame(result.segments())`` is a table of them.
        """
        columns: dict[str, Any] = {
            "inlet_distance": frozen(self.distance[:-1]),
            "outlet_distance": frozen(self.distance[1:]),
            "length": frozen(np.diff(self.distance)),
        }
        for name in (
            "holdup", "regime", "friction", "elevation_gradient", "acceleration",
            "vsl", "vsg", "rho_l", "rho_g", "iterations",
        ):  # fmt: skip
            columns[name] = getattr(self, name)
        if self.pattern is not None:
            columns["pattern"] = self.pattern
        return columns

    @property
    def end(self) -> Literal["inlet", "outlet"]:
        """End of the pipe that the march goes toward: the one opposite to ``start``."""
        return "outlet" if self.start == "inlet" else "inlet"

    @property
    def complete(self) -> bool:
        """Whether the traverse reached the other end of the pipe.

        True for ``status`` ``"ok"`` or ``"not_converged"``.
        """
        return self.status in ("ok", "not_converged")

    @property
    def ok(self) -> bool:
        """Whether the traverse reached the other end and converged: ``status`` is ``"ok"``."""
        return self.status == "ok"

    def raise_for_status(self) -> None:
        """Raise :class:`~rodlift.exceptions.StatusError` unless ``status`` is ``"ok"``."""
        raise_for_status(self)

    @property
    def end_pressure(self) -> float:
        """Pressure at the :attr:`end` of the pipe, Pa; NaN if the traverse stopped before it.

        The last element of ``pressure`` for a traverse that started at the inlet, the
        first for one that started at the outlet, when the traverse is :attr:`complete`.
        A traverse that stopped early has no pressure at the end of the pipe: the
        pressure where it stopped is :attr:`last_pressure`.
        """
        return self.last_pressure if self.complete else math.nan

    @property
    def last_pressure(self) -> float:
        """Pressure at the last computed node, Pa.

        The last node of the march: the last element of ``pressure`` for a traverse that
        started at the inlet, the first for one that started at the outlet. It is the
        pressure at the :attr:`end` of the pipe when the traverse is :attr:`complete`,
        and the pressure where the traverse stopped otherwise (see :attr:`status`).
        """
        return float(self.pressure[-1 if self.start == "inlet" else 0])


_Segment: TypeAlias = tuple[float, float, float, float, PipeSection]
"""(start distance, start elevation, end distance, end elevation, section)."""


def _segment_counts(lengths: Sequence[float], segments: int) -> list[int]:
    """How many of ``segments`` equal segments each section of these lengths gets.

    Exactly ``segments`` in all, at least one in each section, and the rest in
    proportion to the lengths by the largest remainders (Hamilton's method): a section
    whose share is below one gets one, and the others share what is left, until every
    share is one or more. The shares are exact fractions, so that a longer section never
    gets fewer segments than a shorter one; between sections of the same length the one
    nearer the inlet comes first. ``segments`` is at least the number of sections.
    """
    exact = [Fraction(length) for length in lengths]
    small: set[int] = set()  # the sections given one segment
    while True:
        # Never empty: the shares add up to ``seats``, at least the sections left.
        rest = [i for i in range(len(exact)) if i not in small]
        seats = segments - len(small)
        total = sum(exact[i] for i in rest)
        share = {i: seats * exact[i] / total for i in rest}
        below = {i for i in rest if share[i] < 1}
        if not below:
            break
        small |= below
    counts = [1] * len(exact)
    for i in rest:
        counts[i] = math.floor(share[i])
    left = seats - sum(counts[i] for i in rest)
    for i in sorted(rest, key=lambda i: (counts[i] - share[i], i))[:left]:
        counts[i] += 1
    return counts


def _check_segments(segments: int, pipe: Pipe) -> None:
    """Refuse a count of segments that is not an integer, or below one for each section."""
    require_count("segments", segments)
    if segments < len(pipe.sections):
        msg = (
            f"segments must be at least the number of sections of the pipe, "
            f"{len(pipe.sections)}, for one segment in each; got {segments!r}"
        )
        raise InvalidInputError(msg)


def _segments(pipe: Pipe, segments: int | None) -> list[_Segment]:
    """Segments in inlet-to-outlet order, ``segments`` of them or the sections with None."""
    lengths = [sec.length for sec in pipe.sections]
    counts = [1] * len(lengths) if segments is None else _segment_counts(lengths, segments)
    out: list[_Segment] = []
    s = z = 0.0
    for sec, n in zip(pipe.sections, counts, strict=True):
        out.extend(
            (
                s + sec.length * k / n,
                z + sec.rise * k / n,
                s + sec.length * (k + 1) / n,
                z + sec.rise * (k + 1) / n,
                sec,
            )
            for k in range(n)
        )
        s += sec.length
        z += sec.rise
    return out


class _GivenProfile:
    """A temperature profile of the caller's: what it returns is checked at every call.

    Unit mistakes are reported for the two ends of the pipe when the profile is taken,
    and, where the ends look right, once for the first place between them that does not
    (:meth:`report_between`, after the march).
    """

    def __init__(self, given: Callable[[float], float], length: float) -> None:
        self._given = given
        self._outside: tuple[float, float] | None = None  # the first distance and its K
        check_temperature("temperature_profile at the inlet", self(0.0))
        check_temperature("temperature_profile at the outlet", self(length))
        self._ends_look_right = self._outside is None

    def __call__(self, distance: float) -> float:
        value: object = self._given(distance)
        try:
            kelvin = float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            kelvin = math.nan
        if not (math.isfinite(kelvin) and kelvin > 0.0):
            msg = (
                f"temperature_profile returned {value!r} at {distance:.6g} m from the inlet: "
                "it must return a temperature in K, positive and finite"
            )
            raise InvalidInputError(msg)
        if self._outside is None and not _T_MIN <= kelvin <= _T_MAX:
            self._outside = distance, kelvin
        return kelvin

    def report_between(self) -> None:
        """Report the first temperature between the ends that looks like °C or °F."""
        if self._ends_look_right and self._outside is not None:
            distance, kelvin = self._outside
            check_temperature(f"temperature_profile at {distance:.6g} m from the inlet", kelvin)


def _profile(
    pipe: Pipe,
    fluid: BlackOil,
    liquid_rate: float,
    model: str,
    ends: tuple[float | None, float | None],
    given: Callable[[float], float] | None,
) -> Callable[[float], float]:
    """The temperature along the pipe: from the two temperatures, or the caller's own."""
    inlet_temperature, outlet_temperature = ends
    if given is None:
        if inlet_temperature is None or outlet_temperature is None:
            msg = "give inlet_temperature and outlet_temperature, or temperature_profile"
            raise InvalidInputError(msg)
        inlet_temperature = require_number("inlet_temperature", inlet_temperature, positive=True)
        outlet_temperature = require_number("outlet_temperature", outlet_temperature, positive=True)
        check_temperature("inlet_temperature", inlet_temperature)
        check_temperature("outlet_temperature", outlet_temperature)
        return _temperature_profile(
            pipe, fluid, liquid_rate, model, inlet_temperature, outlet_temperature
        )
    if inlet_temperature is not None or outlet_temperature is not None:
        msg = (
            "give temperature_profile or inlet_temperature and outlet_temperature, not "
            "both: the profile is the temperature at every distance"
        )
        raise InvalidInputError(msg)
    if model != "linear":
        msg = (
            f"temperature_model = {model!r} is not used with temperature_profile, which is "
            "the temperature of the fluid itself"
        )
        raise InvalidInputError(msg)
    candidate: object = given  # checked at run time, whatever its type
    if not callable(candidate):
        msg = (
            "temperature_profile must be a function of the distance from the inlet, got "
            f"{type(candidate).__name__}"
        )
        raise InvalidInputError(msg)

    return _GivenProfile(given, pipe.length)


def _temperature_profile(
    pipe: Pipe,
    fluid: BlackOil,
    liquid_rate: float,
    model: str,
    inlet_temperature: float,
    outlet_temperature: float,
) -> TemperatureProfile:
    relax = None
    if model == "shiu_beggs":
        oil_rate = liquid_rate * (1.0 - fluid.water_cut)
        liquid_sg = fluid.oil_sg * (1 - fluid.water_cut) + fluid.water_sg * fluid.water_cut
        rho_liq_std = WATER_DENSITY_STANDARD * liquid_sg
        mass = (
            rho_liq_std * liquid_rate + AIR_DENSITY_STANDARD * fluid.gas_sg * fluid.gor * oil_rate
        )
        # One relaxation distance for each section, from the pipe's own inside diameter
        # there (with a string inside, the fluid still loses its heat through the pipe).
        relax = tuple(
            shiu_beggs_relaxation_distance(
                mass,
                diameter=section.diameter,
                api=fluid.api,
                gas_sg=fluid.gas_sg,
                liquid_density=rho_liq_std,
            )
            for section in pipe.sections
        )
    elif model != "linear":
        msg = f"unknown temperature model: {short(model)}"
        raise InvalidInputError(msg)
    return TemperatureProfile.for_pipe(
        pipe,
        inlet_temperature=inlet_temperature,
        outlet_temperature=outlet_temperature,
        relaxation_distance=relax,
    )


@dataclass(frozen=True, slots=True)
class _SegmentSolution:
    p_end: float
    gradient: GradientResult
    state: FlowState
    iterations: int
    status: TraverseStatus
    dp: float
    residual: float = 0.0  # |g(dp) − dp| left by the solver, Pa
    # Where the gradient jumps across the solution, so that no pressure change agrees
    # with it: the jump of g(dp) there, the jump of the gradient times the length, Pa.
    # Zero for a segment that has a solution.
    jump: float = 0.0


def _next_step(
    x: float, h: float, prev: tuple[float, float] | None, bracket: tuple[float, float] | None
) -> float:
    """Next trial ``dp`` after evaluating ``h = g(x) − x`` (see :meth:`_Marcher.solve`).

    ``prev`` is the previous ``(x, h)``; ``bracket`` two trials where ``h`` has
    opposite signs, if known.
    """
    if prev is None:
        return x + h  # plain substitution
    x0, h0 = prev
    if bracket is not None:
        a, b = min(bracket), max(bracket)
        # Secant inside the bracket while |h| shrinks fast; otherwise bisect (also the
        # way to locate a jump of g across the diagonal).
        if abs(h) < 0.5 * abs(h0) and x != x0 and h != h0:
            step = x - h * (x - x0) / (h - h0)
            if a < step < b:
                return step
        return 0.5 * (a + b)
    if abs(h) >= abs(h0) or x == x0 or h == h0:
        return x + 0.5 * h  # not contracting: damped substitution
    step = x - h * (x - x0) / (h - h0)
    # Limit the extrapolation (|g'| close to 1 makes the secant ill-conditioned).
    limit = 8.0 * abs(h)
    return x + max(-limit, min(limit, step - x))


class _OutsideFluidModelError(CorrelationDomainError, InvalidInputError):
    """A state of the march at which the fluid model gives no finite properties.

    It is both: the traverse stops with ``"out_of_correlation_domain"``, and the
    segment solver, which retries a trial pressure that its own capped step threw
    outside the fluid model, still sees an invalid input.
    """


class _AboveCeilingError(CorrelationDomainError):
    """A segment whose pressure would rise above the ceiling of the march (internal)."""

    def __init__(self, ceiling: float) -> None:
        super().__init__(
            f"the pressure would rise above {ceiling:.6g} Pa, where no fluid of the model is "
            "described; the result ends where it stopped"
        )


class _Room(NamedTuple):
    """The pressure changes that keep a segment between the limits of its march (internal).

    A change ``dp`` is positive where the pressure falls with the flow, or rises against
    it: ``low`` and ``high`` are its values at the two limits.
    """

    low: float
    high: float
    with_flow: bool
    ceiling: float

    def left_by(self, change: float) -> bool:
        """Whether a change takes the pressure to one of the limits or beyond it."""
        return change >= self.high or change <= self.low

    def above(self, change: float) -> bool:
        """Whether a change that leaves the room does so at the ceiling."""
        return (change >= self.high) is not self.with_flow

    def held(self, change: float) -> float:
        """A change that leaves the room, taken back to just within the limit."""
        return (self.high if change >= self.high else self.low) * (1.0 - 1e-6)

    def refuse_above(self, change: float) -> None:
        """Raise the error of the ceiling, if it is there that a change leaves the room."""
        if self.above(change):
            raise _AboveCeilingError(self.ceiling)


@dataclass(slots=True)
class _Work:
    """What a traverse has computed so far (internal)."""

    evaluations: int = 0  # of the pressure gradient


@dataclass(frozen=True, slots=True)
class _Marcher:
    """Evaluates gradients and solves single segments (internal)."""

    fluid: BlackOil
    rates: Rates
    correlation: _Entry
    with_flow: bool
    pipe_length: float
    flanigan_rise: float
    liquid_viscosity_method: LiquidViscosityMethod
    liquid_density_method: LiquidDensityMethod
    tolerance: float
    max_iterations: int
    work: _Work = field(default_factory=_Work)
    floor: float = units.P_STANDARD
    """Lowest pressure of the march, Pa: one standard atmosphere, or the pressure of the
    start where that is lower."""
    ceiling: float = _P_MAX
    """Highest pressure of the march, Pa: the upper end of the range that the package
    takes for a pressure in Pa, or the pressure of the start where that is higher."""

    def properties(self, p: float, t: float) -> FluidProperties:
        """Properties of the fluid at a pressure and temperature of the march."""
        return self.fluid.properties(p, t)

    def state(self, p: float, t: float, sec: PipeSection) -> FlowState:
        """Flow state at a pressure and temperature of the march.

        The inputs of the traverse were checked before the march, so a state that cannot
        be built here is one at which the fluid model gives no finite properties (for
        example the z-factor far above its pressure range).
        """
        try:
            return flow_state(
                self.fluid,
                self.properties(p, t),
                self.rates,
                sec,
                p,
                t,
                liquid_viscosity_method=self.liquid_viscosity_method,
                liquid_density_method=self.liquid_density_method,
            )
        except (InvalidInputError, ArithmeticError) as exc:
            msg = (
                f"the fluid properties cannot be evaluated at {p:.4g} Pa and {t:.4g} K, "
                f"outside the range of the fluid model ({exc})"
            )
            raise _OutsideFluidModelError(msg) from exc

    def at(self, p: float, t: float, sec: PipeSection) -> float:
        """Friction and elevation gradient at a point of a section, Pa/m."""
        result, _ = self.gradient(p, p, t, t, sec, 1.0)
        return _smooth_part(result)

    def gradient(
        self, p0: float, p1: float, t0: float, t1: float, sec: PipeSection, dl: float
    ) -> tuple[GradientResult, FlowState]:
        """Gradient at the segment mid-point (average pressure and temperature)."""
        self.work.evaluations += 1
        state = self.state(0.5 * (p0 + p1), 0.5 * (t0 + t1), sec)
        if self.correlation.segment_ends:
            end0, end1 = self.state(p0, t0, sec), self.state(p1, t1, sec)
            up, down = (end0, end1) if self.with_flow else (end1, end0)
            state = replace(state, upstream=up, downstream=down, segment_length=dl)
        result, outside = _gradient(state, self.correlation)
        if outside is not None:  # the method is outside its inclinations
            report(outside, CorrelationRangeWarning)
        two_phase = is_two_phase(state.no_slip_holdup)
        if self.flanigan_rise > 0.0 and sec.inclination == 0.0 and two_phase:
            extra = (
                flanigan_factor(state.vsg)
                * state.rho_l
                * 9.80665
                * self.flanigan_rise
                / self.pipe_length
            )
            result = replace(result, elevation=result.elevation + extra)
        return result, state

    def solve(
        self, p0: float, t0: float, t1: float, sec: PipeSection, dl: float, dp: float
    ) -> _SegmentSolution | None:
        """Solve ``dp = g(dp)`` for the segment pressure change.

        ``g(dp)`` is the pressure change computed with the gradient at the mid-point of
        the trial step. The first update is a plain substitution ``dp ← g(dp)``; later
        ones are secant steps on ``h(dp) = g(dp) − dp``. Once ``h`` changes sign the
        root is bracketed and a step leaving the bracket is replaced by bisection; a
        step that would not reduce ``|h|`` falls back to the damped update
        ``dp ← (g(dp) + dp)/2``. When the bracket shrinks below the tolerance while
        ``|h|`` stays large, ``g`` jumps across the diagonal (e.g. at a flow-regime
        boundary) and has no fixed point: the segment is reported ``"not_converged"``
        at the jump.

        Returns ``None`` when the converged pressure would be below the floor of the
        march (one atmosphere, or the pressure of its start where that is lower):
        marching with the flow, or against it on a descending pipe (where the pressure
        falls toward the inlet). Raises ``CorrelationDomainError`` when it would be above
        the ceiling, where the fluid model describes no fluid: marching against the flow,
        or with it down a descending pipe. Every trial is held between the two. At the
        limit of iterations it returns its last estimate, ``"not_converged"``; where that
        estimate is beyond the floor or the ceiling, the trial there decides: no solution
        if it asks for a pressure beyond it too. (A trial flagged ``critical_flow`` stops
        the traverse, whatever the pressure returned with it.)

        If a trial whose gradient is flagged ``critical_flow`` sends the next trial above
        the ceiling, or to a pressure where the fluid model fails, the flagged trial is
        returned for the caller to stop the traverse.
        """
        sign = 1.0 if self.with_flow else -1.0
        # Trial pressures are kept between the floor and the ceiling of the march; only a
        # step that keeps asking for more than that is reported.
        room = self._room(p0)
        capped = 0
        result: GradientResult | None = None
        state: FlowState | None = None
        flagged: _SegmentSolution | None = None  # the previous trial, at critical flow
        prev: tuple[float, float] | None = None  # previous (dp, h)
        lo = hi = math.nan  # bracket: h(lo) > 0 > h(hi)
        h_lo = h_hi = math.nan
        for n_it in range(1, self.max_iterations + 1):
            if room.left_by(dp):
                if flagged is not None and room.above(dp):
                    return flagged  # its capped gradient can be of tens of MPa/m
                if capped >= 3:
                    room.refuse_above(dp)
                    return None
                dp = room.held(dp)
            p1 = p0 - sign * dp
            try:
                result, state = self.gradient(p0, p1, t0, t1, sec, dl)
            except InvalidInputError:
                if flagged is None:
                    raise
                # The capped gradient of the previous trial put this one at a pressure
                # outside the fluid model: report that trial.
                return flagged
            flagged = (
                _SegmentSolution(p1, result, state, n_it, "ok", dp)
                if result.critical_flow
                else None
            )
            dpc = result.total * dl
            capped = capped + 1 if room.left_by(dpc) else 0
            tol = self.tolerance * max(abs(dp), 1e-9)
            h = dpc - dp
            if abs(h) <= tol:
                return _SegmentSolution(p1, result, state, n_it, "ok", dp, abs(h))
            if h > 0.0:
                lo, h_lo = dp, h
            else:
                hi, h_hi = dp, h
            bracketed = not (math.isnan(lo) or math.isnan(hi))
            if bracketed and abs(hi - lo) <= tol:
                # g jumps across the diagonal inside the bracket: no fixed point. Its
                # jump there is h(lo) − h(hi), to within the width of the bracket.
                return _SegmentSolution(
                    p1, result, state, n_it, "not_converged", dp, abs(h), h_lo - h_hi
                )
            dp, prev = _next_step(dp, h, prev, (lo, hi) if bracketed else None), (dp, h)
        if result is None or state is None or prev is None:  # pragma: no cover
            msg = "no iteration was performed"  # max_iterations >= 1
            raise RuntimeError(msg)
        # The limit of iterations. ``dp`` is the next trial, the best estimate that the
        # solver has, and the loop has not held it. (After a flagged trial the traverse
        # stops, and its pressure is not used.)
        if flagged is None and room.left_by(dp):
            return self._at_the_limit(room, p0, t0, t1, sec, dl, dp)
        return _SegmentSolution(
            p0 - sign * dp, result, state, self.max_iterations, "not_converged", dp, abs(prev[1])
        )

    def _at_the_limit(
        self,
        room: _Room,
        p0: float,
        t0: float,
        t1: float,
        sec: PipeSection,
        dl: float,
        dp: float,
    ) -> _SegmentSolution | None:
        """The last estimate of a segment out of iterations, where it leaves the ``room``.

        As the loop would go on: the trial at the limit. If that one asks for a pressure
        beyond it too, none within it is seen to solve the segment.
        """
        dp = room.held(dp)
        p1 = p0 - (1.0 if self.with_flow else -1.0) * dp
        result, state = self.gradient(p0, p1, t0, t1, sec, dl)
        dpc = result.total * dl
        if room.left_by(dpc):
            room.refuse_above(dpc)
            return None
        return _SegmentSolution(
            p1, result, state, self.max_iterations, "not_converged", dp, abs(dpc - dp)
        )

    def _room(self, p0: float) -> _Room:
        """What the pressure can change by from ``p0``.

        No node of a march is beyond its limits, so that ``low`` is not positive and
        ``high`` not negative.
        """
        fall, rise = p0 - self.floor, self.ceiling - p0
        low, high = (-rise, fall) if self.with_flow else (-fall, rise)
        return _Room(low, high, self.with_flow, self.ceiling)


_Node: TypeAlias = tuple[float, float, float, float]
"""(distance from the inlet, elevation, pressure, temperature)."""

_STOP_REASON: Final = {
    "critical_flow": (
        "the flow is at or beyond critical (choked) flow, where the kinetic-energy term "
        "of the pressure gradient is capped; the result ends where it stopped"
    ),
    "below_atmospheric": (
        "the pressure would fall below atmospheric; the result ends where it stopped"
    ),
}


def _below_floor(floor: float) -> str:
    """Why a march stops at its floor: one atmosphere, or a start that is below it."""
    if floor < units.P_STANDARD:
        return (
            f"the pressure would fall below that of the start of the traverse, {floor:.6g} "
            "Pa, which is below one standard atmosphere; the result ends where it stopped"
        )
    return _STOP_REASON["below_atmospheric"]


@dataclass(slots=True)
class _March:
    """Nodes and segment solutions of a march, its status and its error estimate."""

    nodes: dict[str, list[float]]
    solutions: list[_SegmentSolution]
    status: TraverseStatus = "ok"
    error: float = math.nan
    # Segments across which the gradient jumps, kept as within the error allowed: the
    # distances of their two ends.
    jumps: list[tuple[float, float]] = field(default_factory=list)
    beyond: int = 0  # steps kept with an error estimate above the one allowed

    @classmethod
    def at(cls, node: _Node) -> _March:
        keys = ("distance", "elevation", "pressure", "temperature")
        return cls({key: [value] for key, value in zip(keys, node, strict=True)}, [])

    def append(self, node: _Node, solution: _SegmentSolution) -> None:
        for values, value in zip(self.nodes.values(), node, strict=True):
            values.append(value)
        self.solutions.append(solution)


def _try_segment(
    marcher: _Marcher, p0: float, t0: float, t1: float, sec: PipeSection, dl: float, dp: float
) -> tuple[_SegmentSolution | None, TraverseStatus | None, str]:
    """Solve a segment; the solution, or the status and the reason with which it stops."""
    try:
        sol = marcher.solve(p0, t0, t1, sec, dl, dp)
    except CorrelationDomainError as exc:
        return None, "out_of_correlation_domain", str(exc)
    if sol is None:
        return None, "below_atmospheric", _below_floor(marcher.floor)
    if sol.gradient.critical_flow:
        return None, "critical_flow", _STOP_REASON["critical_flow"]
    return sol, None, ""


def _march_equal(
    marcher: _Marcher,
    segs: list[_Segment],
    start: _Node,
    profile: Callable[[float], float],
    error_tolerance: float,
    *,
    march: _March | None = None,
    dp: float | None = None,
) -> _March:
    """One solution per segment of equal length (within each pipe section).

    A segment across which the gradient jumps has no pressure change that agrees with
    it; it ends where the pressure at its middle is that of the jump (see
    ``_Marcher.solve``). Wherever the pressure of the pipe meets the jump in it, the end
    of the segment is then off by at most half the jump of its pressure change, the
    jump of the gradient times the length (``_SegmentSolution.jump``). The segment is
    kept as within its tolerance when that jump is within ``error_tolerance`` times the
    pressure, the allowance of a step of the march with chosen steps, and it is
    ``"not_converged"`` otherwise.

    ``march`` is a march to go on with, from its last node, and ``dp`` the first guess
    of the pressure change of the first segment.
    """
    if march is None:
        march = _March.at(start)
    if dp is None:
        dp = _INITIAL_GRADIENT * marcher.pipe_length / len(segs)
    for i, (s0, _z0, s1, z1, sec) in enumerate(segs, start=1):
        t1 = profile(s1)
        p0 = march.nodes["pressure"][-1]
        sol, stop, reason = _try_segment(
            marcher, p0, march.nodes["temperature"][-1], t1, sec, abs(s1 - s0), dp
        )
        if sol is None:
            march.status = stop or "ok"
            report(
                f"traverse stopped in segment {i} of {len(segs)}: {reason}",
                RodliftWarning,
            )
            break
        if sol.status == "not_converged":
            where = (
                f"segment {i} of {len(segs)}, {abs(s0 - start[0]):.6g} to "
                f"{abs(s1 - start[0]):.6g} m from the start of the traverse,"
            )
            allowed = error_tolerance * min(p0, sol.p_end)
            if sol.jump == 0.0:
                march.status = "not_converged"
                report(
                    f"{where} did not converge in {marcher.max_iterations} iterations",
                    ConvergenceWarning,
                )
            elif sol.jump > allowed:
                march.status = "not_converged"
                report(
                    f"{where} did not converge: the pressure gradient jumps across the "
                    f"solution (e.g. at a flow-regime change), and the jump changes the "
                    f"pressure change of the segment by {sol.jump:.3g} Pa, more than the "
                    f"{allowed:.3g} Pa allowed (error_tolerance); shorter segments allow "
                    "for it",
                    ConvergenceWarning,
                )
            else:
                march.jumps.append((s0, s1))
        dp = sol.dp
        march.append((s1, z1, sol.p_end, t1), sol)
    return march


def _smooth_part(gradient: GradientResult) -> float:
    """Friction and elevation gradient, Pa/m: what a segment and a point have in common.

    Some correlations take the acceleration term from the two ends of a segment, so a
    gradient evaluated at a point does not have it.
    """
    return gradient.friction + gradient.elevation


def _still_at_jump(
    marcher: _Marcher,
    p0: float,
    t_end: float,
    sec: PipeSection,
    step: float,
    solutions: tuple[_SegmentSolution, _SegmentSolution, _SegmentSolution],
) -> bool:
    """Whether the jump that a step follows still holds the pressure at its end.

    The pressure stays at a jump of the gradient while the jump moves along the pipe at
    a rate between the gradients on its two sides: the gradient on the side of the
    start of the step takes the pressure faster than the jump moves, that on the other
    side slower, and both take it back to the jump. It leaves the jump where the rate
    leaves that range. The whole step and its two halves (``solutions``) each hold the
    jump at its middle, where it was in range, so the pressure leaves it, if at all,
    after three quarters of the step; and their ends do not show it, because each ends
    where the pressure at its middle is that of the jump.

    So the rate is tested at the end of the step. The three middles give the pressure of
    the jump at a quarter, a half and three quarters of the step; a parabola through
    them gives the pressure of the jump at the end and the rate at which it moves there.
    The gradient is evaluated on the two sides of that pressure, at a distance from it
    beyond what the parabola leaves uncertain. The test is made in the pressure change
    from the start of the step, which grows with the gradient both with the flow and
    against it.
    """
    full, first, second = solutions
    a, b, c = 0.5 * first.dp, 0.5 * full.dp, first.dp + 0.5 * second.dp
    jump = a - 3.0 * b + 3.0 * c  # pressure change from the start to the jump at the end
    rate = (1.5 * a - 4.0 * b + 2.5 * c) / (0.25 * step)  # at which the jump moves, Pa/m
    width = 4.0 * max(
        abs(a - 2.0 * b + c),  # the curvature of the parabola
        abs(jump - (first.dp + second.dp)),  # how far the end of the step is from it
        4.0 * marcher.tolerance * abs(full.dp),  # what the solvers left of the middles
    )
    sign = 1.0 if marcher.with_flow else -1.0
    near, far = p0 - sign * (jump - width), p0 - sign * (jump + width)
    on_near_side, _ = marcher.gradient(near, near, t_end, t_end, sec, 1.0)
    on_far_side, _ = marcher.gradient(far, far, t_end, t_end, sec, 1.0)
    return on_far_side.total <= rate <= on_near_side.total


def _step_error(
    ends: tuple[float, float],
    full: _SegmentSolution,
    first: _SegmentSolution,
    second: _SegmentSolution,
    step: float,
    *,
    follows: bool,
) -> float:
    """Error estimate of a step solved as two halves, Pa.

    Two parts, both of third order in the step where the gradient is smooth, plus what
    the solvers of the two halves left unsolved.

    The first is a third of the difference between the step and its two halves (the
    mid-point rule is of second order).

    The second is for a gradient that jumps, as at a change of flow regime, which the
    first does not always see. A regime that sets in with a higher gradient at a higher
    pressure sustains itself, so the equation of a long step can have two solutions,
    and a step that settles in the new regime before the change is as consistent with
    its halves as any other. And a half whose mid-point lies just before the change
    keeps the old gradient to its end. So the gradient is also evaluated at the two
    ends of the step (``ends``), and the four values along the step (start, the two
    halves, end) are tested for a jump: each of the two middle ones against the line
    through its neighbours. The two deviations add up to the size of a jump wherever
    it lies, and the pressure is uncertain by that jump times a quarter of the step.

    A step whose whole and two halves all hold a jump (``_SegmentSolution.jump``), and
    at whose end the jump still holds the pressure (``_still_at_jump``), follows it
    (``follows``). The gradient on each side of the jump takes the pressure back across
    it, so the pressure of the pipe stays at the pressure of the jump, which moves
    along the pipe with the temperature and the elevation; and each of the three
    segments ends where the pressure at its middle is that of the jump. The pressure of
    the step is then that of the jump, not that of either gradient, and the second
    part, and what the solvers left, which is the jump again, say nothing of its error.
    The first part alone is the estimate: a march that has strayed from the pressure of
    the jump has the whole step and its halves end on its two sides. A step at whose
    end the pressure has left the jump is estimated as any other, so that it is
    shortened until it ends near where the pressure leaves.
    """
    difference = abs(second.p_end - full.p_end)
    if follows:
        return difference / 3.0
    g0, g1 = ends
    gf, gs = _smooth_part(first.gradient), _smooth_part(second.gradient)
    # Positions 0, 1/4, 3/4 and 1 of the step.
    jump = 1.5 * (abs(gf - (g0 + (gs - g0) / 3.0)) + abs(gs - (gf + (g1 - gf) * 2.0 / 3.0)))
    return difference / 3.0 + jump * 0.25 * step + first.residual + second.residual


_Step: TypeAlias = tuple[_SegmentSolution, _SegmentSolution, _SegmentSolution, float, bool]
"""A step solved whole and as its two halves, the gradient at its end, and whether it
follows a jump to its end."""


def _solve_step(
    marcher: _Marcher,
    p0: float,
    temperatures: tuple[float, float, float],
    sec: PipeSection,
    step: float,
    dp: float,
) -> tuple[_Step | None, _SegmentSolution | None, TraverseStatus | None, str]:
    """Solve a step whole and as two halves, and evaluate the gradient at its end.

    ``temperatures`` are those at the start, the middle and the end of the step. Returns
    the solved step, or ``None`` with the first half if that one could be solved, the
    status with which the march would stop and the reason.
    """
    t0, t_mid, t_end = temperatures
    full, stop, reason = _try_segment(marcher, p0, t0, t_end, sec, step, dp)
    if full is None:
        return None, None, stop, reason
    first, stop, reason = _try_segment(marcher, p0, t0, t_mid, sec, 0.5 * step, 0.5 * full.dp)
    if first is None:
        return None, None, stop, reason
    second, stop, reason = _try_segment(
        marcher, first.p_end, t_mid, t_end, sec, 0.5 * step, 0.5 * full.dp
    )
    if second is None:
        return None, first, stop, reason
    try:
        g_end = marcher.at(second.p_end, t_end, sec)
    except CorrelationDomainError as exc:
        return None, first, "out_of_correlation_domain", str(exc)
    follows = full.jump > 0.0 and first.jump > 0.0 and second.jump > 0.0
    if follows:
        try:
            follows = _still_at_jump(marcher, p0, t_end, sec, step, (full, first, second))
        except CorrelationDomainError:
            follows = False  # estimated as any step, which shortens it if it must
    return (full, first, second, g_end, follows), None, None, ""


def _stopped(march: _March, start: _Node, status: TraverseStatus, reason: str) -> _March:
    """End a march before the end of the pipe, with its status and a warning."""
    march.status = status
    where = abs(march.nodes["distance"][-1] - start[0])
    report(f"traverse stopped {where:.6g} m from its start: {reason}", RodliftWarning)
    return march


_FIRST_STEP: Final = 1.0 / 16.0
"""First step of a pipe section, as a fraction of its length."""
_SMALLEST_STEP: Final = 1.0e-8
"""Smallest step, as a fraction of the pipe length."""
_SAFETY: Final = 0.9
"""Factor on the step that the error estimate would just allow."""
_EVALUATIONS: Final = 100_000
"""Evaluations of the gradient that a march with chosen steps may make, and
``_EVALUATIONS_PER_SECTION`` more for each section of the pipe; it marches the rest of
the pipe in equal segments when it has made them. Its traverses take some hundreds in
most wells, and up to about 12,000 in 2,800 random traverses of the review of 0.7.0."""
_EVALUATIONS_PER_SECTION: Final = 1_000
_STEPS_BEYOND: Final = 20
"""Steps that a march with chosen steps may keep with an error estimate above the one
allowed, which it does at the smallest step alone. With that many it marches the rest of
the pipe in equal segments: its result is ``"not_converged"`` already, and where the
smallest step is too long everywhere, some 23,000 of them went into 0.4 m of a pipe (issue
#428). In 3,800 random traverses of ordinary wells none kept more than two."""
_SMALLEST_ERROR_TOLERANCE: Final = 1e-12
"""Below it the error of a step nears the rounding of the pressure (2.2e-16 of it)."""
_TIGHTEST_SEGMENT: Final = 1e-8
"""Tolerance of a segment below which the solver meets the rounding of the gradient: the
holdups that some correlations iterate (Dukler's, Eaton's) move it by up to 3e-9 of the
pressure change, which the solver would take for a jump."""


def _segment_tolerance(tolerance: float, error_tolerance: float) -> float:
    """Tolerance of the segments of a march with chosen steps.

    What the solver leaves of a segment, ``tolerance`` times its pressure change, is part
    of the error of a step. Where ``error_tolerance`` is the smaller, the segments are
    solved to it, so that it is the method and not the solver that sets the steps; but
    not below ``_TIGHTEST_SEGMENT``.
    """
    return min(tolerance, max(error_tolerance, _TIGHTEST_SEGMENT))


def _march_rest(
    marcher: _Marcher,
    march: _March,
    sections: list[_Segment],
    start: _Node,
    profile: Callable[[float], float],
    error_tolerance: float,
    gradient: float,
    step: float,
    why: str,
) -> _March:
    """The rest of the pipe in equal segments, from the last node of ``march``.

    ``sections`` begins with the one that the last node is in. Each section is divided
    into segments of a sixteenth of its length, the first step of the march with chosen
    steps, or less: what is left of the first section into as many as it needs.
    ``gradient`` is the pressure gradient of the last step, Pa/m, for the first guess,
    and ``step`` its length, m; ``why`` says what the march with chosen steps came to.
    """
    s_last, z_last = march.nodes["distance"][-1], march.nodes["elevation"][-1]
    rest: list[_Segment] = []
    for k, (s0, z0, s1, z1, sec) in enumerate(sections):
        a, b = (s_last, z_last) if k == 0 else (s0, z0)
        n = max(1, math.ceil(abs(s1 - a) / (_FIRST_STEP * abs(s1 - s0)) - 1e-9))
        ends = [(a + (s1 - a) * m / n, b + (z1 - b) * m / n) for m in range(n)] + [(s1, z1)]
        rest += [(*ends[m], *ends[m + 1], sec) for m in range(n)]
    left = sum(abs(s1 - s0) for s0, _, s1, _, _ in rest)
    report(
        f"the traverse {why} {abs(s_last - start[0]):.6g} m from its start, where its "
        f"steps were {step:.3g} m long; the remaining {left:.6g} m are marched in "
        f"{len(rest)} equal segments, without an estimate of their error",
        ConvergenceWarning,
    )
    march.status = "not_converged"
    march.error = math.nan
    first = abs(rest[0][2] - rest[0][0])
    return _march_equal(
        marcher, rest, start, profile, error_tolerance, march=march, dp=gradient * first
    )


def _keep(
    march: _March,
    start: _Node,
    nodes: tuple[tuple[float, float, float], tuple[float, float, float]],
    halves: tuple[_SegmentSolution, _SegmentSolution],
    error: float,
    allowed: float,
) -> None:
    """Add a step to the march: its two halves, ending at the two ``nodes``.

    The nodes are the distance, elevation and temperature of the middle and of the end
    of the step. A step kept with an error estimate above the one ``allowed`` (at the
    smallest step) makes the march ``"not_converged"``; the halves of one kept within
    it that hold a jump are noted in ``march.jumps``.
    """
    a = march.nodes["distance"][-1]
    (mid, end), (first, second) = nodes, halves
    if error > allowed:
        march.status = "not_converged"
        march.beyond += 1
        report(
            f"a step of {abs(end[0] - a):.3g} m, {abs(mid[0] - start[0]):.6g} m from the start "
            f"of the traverse, keeps an error estimate of {error:.3g} Pa (allowed: "
            f"{allowed:.3g} Pa)",
            ConvergenceWarning,
        )
    else:
        ends = ((a, mid[0], first), (mid[0], end[0], second))
        march.jumps += [(s0, s1) for s0, s1, half in ends if half.jump > 0.0]
    march.append((mid[0], mid[1], first.p_end, mid[2]), first)
    march.append((end[0], end[1], second.p_end, end[2]), second)
    march.error += error


def _out_of_work(marcher: _Marcher, march: _March, bound: int) -> str:
    """What ends the choice of the steps of a march, for its report; empty where nothing does."""
    if marcher.work.evaluations >= bound:
        return f"reached its bound of {bound:,} evaluations of the pressure gradient"
    if march.beyond >= _STEPS_BEYOND:
        return f"kept {march.beyond} steps with an error estimate above the one allowed, the last"
    return ""


def _march_adaptive(
    marcher: _Marcher,
    sections: list[_Segment],
    start: _Node,
    profile: Callable[[float], float],
    error_tolerance: float,
) -> _March:
    """Steps chosen so that the error estimate of each stays within the tolerance.

    A step is solved once, and again as two halves (which are the result), and its
    error is estimated from the two (see ``_step_error``). It is accepted when the
    estimate is within ``error_tolerance`` times the pressure, and the next one is
    sized from it. Steps therefore shrink around a change of flow regime, to
    centimetres, and grow again after it. A step that cannot be solved (critical flow,
    a pressure below atmospheric, a state outside the correlation or the fluid model) is
    halved too, so that the traverse stops where the pipe does not allow the flow, not
    where a long step overshot. The halving ends at the smallest step, or at what is left
    of the section when that is less than two smallest steps, which is marched as one
    step or not at all. A step never straddles two pipe sections, and the last
    one of a section ends at the end of the section itself, not at the sum of the steps:
    that sum can fall short of the length by its rounding, which would be marched as
    one more step, of no length.

    The work is bounded: after ``_EVALUATIONS`` evaluations of the gradient, and
    ``_EVALUATIONS_PER_SECTION`` more for each section of the pipe, or after
    ``_STEPS_BEYOND`` steps kept with an error estimate above the one allowed, the rest is
    marched in equal segments (``_march_rest``), and the march is ``"not_converged"``.
    """
    march = _March.at(start)
    march.error = 0.0
    smallest = _SMALLEST_STEP * marcher.pipe_length
    gradient = _INITIAL_GRADIENT
    bound = _EVALUATIONS + _EVALUATIONS_PER_SECTION * len(sections)
    for k, (s0, z0, s1, z1, sec) in enumerate(sections):
        span = abs(s1 - s0)
        done, step = 0.0, max(_FIRST_STEP * span, smallest)
        # Gradient at the node where the section starts (a new diameter or inclination
        # gives a new one).
        try:
            g_start = marcher.at(march.nodes["pressure"][-1], march.nodes["temperature"][-1], sec)
        except CorrelationDomainError as exc:
            return _stopped(march, start, "out_of_correlation_domain", str(exc))
        while done < span:
            why = _out_of_work(marcher, march, bound)
            if why:
                return _march_rest(
                    marcher,
                    march,
                    sections[k:],
                    start,
                    profile,
                    error_tolerance,
                    gradient,
                    max(step, smallest),
                    why,
                )
            # With less than two smallest steps left, the least step is all that is
            # left: half of it would leave a sliver, and is not tried.
            left = span - done
            least = left if left < 2.0 * smallest else smallest
            step = min(max(step, least), left)
            last = left - step < smallest  # no sliver left for a step of its own
            if last:
                step = left
            p0, t0 = march.nodes["pressure"][-1], march.nodes["temperature"][-1]

            def node(fraction: float) -> tuple[float, float, float]:
                """Distance, elevation and temperature at a fraction of the section."""
                s = s0 + fraction * (s1 - s0)  # noqa: B023 - used inside this iteration only
                return s, z0 + fraction * (z1 - z0), profile(s)  # noqa: B023

            mid = node((done + 0.5 * step) / span)
            end = (s1, z1, profile(s1)) if last else node((done + step) / span)
            solved, first, stop, reason = _solve_step(
                marcher, p0, (t0, mid[2], end[2]), sec, step, gradient * step
            )
            if solved is None:
                if step > least:
                    step = max(0.5 * step, least)
                    continue
                if first is not None:  # the first half holds: keep it
                    march.append((mid[0], mid[1], first.p_end, mid[2]), first)
                    march.error += first.residual
                return _stopped(march, start, stop or "ok", reason)
            full, first, second, g_end, follows = solved
            error = _step_error((g_start, g_end), full, first, second, step, follows=follows)
            allowed = error_tolerance * min(p0, second.p_end)
            if error > allowed and step > least:
                factor = _SAFETY * (allowed / error) ** (1.0 / 3.0)
                step = max(step * min(max(factor, 0.1), 0.5), least)
                continue
            _keep(march, start, (mid, end), (first, second), error, allowed)
            done = span if last else done + step
            gradient = second.dp / (0.5 * step)
            g_start = g_end
            grow = _SAFETY * (allowed / error) ** (1.0 / 3.0) if error > 0.0 else 4.0
            step *= min(max(grow, 0.2), 4.0)
    return march


def _jumps_kept(jumps: list[tuple[float, float]], origin: float) -> tuple[Diagnostic, ...]:
    """What the result says of the segments that hold a jump and were kept: one note.

    ``jumps`` are the distances of their two ends, in the order of the march, and
    ``origin`` that of the start of the march. Where the flow regime flickers, segments
    that hold the jump alternate with segments that do not, so the note gives the
    stretch from the first to the last.
    """
    if not jumps:
        return ()
    n, (a, b) = len(jumps), (abs(jumps[0][0] - origin), abs(jumps[-1][1] - origin))
    return (
        Diagnostic(
            RodliftWarning,
            f"the pressure gradient jumps across the solution of {n} "
            f"segment{'s' if n > 1 else ''} between {a:.6g} and {b:.6g} m from the start of "
            "the traverse, as at a change of flow regime. Each ends where the pressure at "
            "its middle is that of the jump, and the error that this can cause is within "
            "the error allowed (error_tolerance)",
        ),
    )


def _report_table_without_temperature(fluid: BlackOil, temperature: Sequence[float]) -> None:
    """Say that a PVT table was used as it is at all the temperatures of a pipe."""
    table = fluid.pvt_table
    if table is None or table.temperature is not None or fluid.water_cut >= 1.0:
        return
    change = max(temperature) - min(temperature)
    if change > _TABLE_TEMPERATURES:
        report_reading(
            "the PVT table of the fluid has no temperature, and its Rs, Bo and bubble point "
            "were used as they are all along a pipe whose temperature changes by {:.3g} K, "
            "while an oil that cools shrinks and holds more gas: give the table the "
            "temperature of its sample, PVTTable(..., temperature=...)",
            RodliftWarning,
            change,
        )


def _stream(
    fluid: BlackOil, liquid_rate: float | None, rates: Rates | None
) -> tuple[BlackOil, float]:
    """The fluid and the liquid rate of the stream, from ``liquid_rate`` or from ``rates``."""
    if rates is None:
        if liquid_rate is None:
            msg = "give liquid_rate or rates"
            raise InvalidInputError(msg)
        return fluid, liquid_rate
    if liquid_rate is not None:
        msg = "give liquid_rate or rates: one of the two, not both"
        raise InvalidInputError(msg)
    liquid = rates.oil + rates.water
    if not liquid > 0.0:
        msg = "rates must have oil or water: both are zero"
        raise InvalidInputError(msg)
    water_cut = rates.water / liquid
    if water_cut != fluid.water_cut:
        fluid = replace(fluid, water_cut=water_cut)
    return fluid, liquid


_EXPECTS_RATES: Final = "rodlift expects rates in m³/s (did you pass m³/d or bbl/d?)"
"""The end of the warning about a rate, by which a search of an operating point knows it."""


def _check_rate(name: str, liquid_rate: float, pipe: Pipe) -> None:
    """Warn if a liquid rate in m³/s looks like one in m³/d or bbl/d."""
    area = max(section.area for section in pipe.sections)  # not that of a restriction
    velocity = liquid_rate / area
    if velocity >= _VELOCITY_OF_ANOTHER_UNIT:
        report_reading(
            f"{name} = {{:.4g}} m³/s is a liquid velocity of {{:.3g}} m/s in the widest "
            f"section of the pipe ({area:.3g} m²); {_EXPECTS_RATES}",
            UnitsWarning,
            liquid_rate,
            velocity,
        )


def _check_inputs(
    *,
    liquid_rate: float,
    pressure: float,
    flanigan_rise: float,
    tolerance: float,
    max_iterations: int,
) -> tuple[float, float, float, float]:
    """Validate the scalar inputs of :func:`pressure_traverse` (warn on suspicious units).

    Returns the liquid rate, the pressure, the Flanigan rise and the tolerance as floats.
    """
    # One well at one rate: an array of rates or of pressures is refused here by name.
    liquid_rate = require_number("liquid_rate", liquid_rate, positive=True)
    pressure = require_number("pressure", pressure, positive=True)
    tolerance = require_number("tolerance", tolerance, positive=True)
    flanigan_rise = require_number("flanigan_rise", flanigan_rise)
    if flanigan_rise < 0.0:
        msg = "flanigan_rise must be non-negative"
        raise InvalidInputError(msg)
    require_count("max_iterations", max_iterations)
    check_pressure("pressure", pressure)
    return liquid_rate, pressure, flanigan_rise, tolerance


def pressure_traverse(
    pipe: Pipe,
    fluid: BlackOil,
    *,
    liquid_rate: float | None = None,
    pressure: float,
    inlet_temperature: float | None = None,
    outlet_temperature: float | None = None,
    rates: Rates | None = None,
    temperature_profile: Callable[[float], float] | None = None,
    start: Literal["inlet", "outlet"] = "inlet",
    method: CorrelationMethod = "beggs_brill",
    segments: int | None = None,
    temperature_model: TemperatureModel = "linear",
    liquid_viscosity_method: LiquidViscosityMethod = "volumetric",
    liquid_density_method: LiquidDensityMethod = "no_slip",
    flanigan_rise: float = 0.0,
    flow_patterns: bool = False,
    tolerance: float = 1e-6,
    max_iterations: int = 200,
    error_tolerance: float = 1e-4,
) -> TraverseResult:
    """Pressure and temperature along a pipe or well.

    Parameters
    ----------
    pipe
        Geometry, sections ordered from inlet (e.g. bottom of the well) to outlet.
    fluid
        Produced black-oil fluid (GOR and water cut define the stream).
    liquid_rate
        Stock-tank liquid rate (oil + water), m³/s, of a stream with the water cut of
        the fluid. Either this or ``rates``.
    rates
        Stock-tank oil and water rates, m³/s (:class:`Rates`), in place of
        ``liquid_rate``. The stream then has the water cut of these rates, whatever
        that of ``fluid``: the traverse is that of the same fluid with that water cut.
    pressure
        Known absolute pressure at the ``start`` end, Pa.
    inlet_temperature, outlet_temperature
        Surrounding (geothermal) temperatures at the inlet and outlet, K. Between them
        the surroundings of a well follow its vertical depth, and those of a level
        pipe or of a line over hills the distance along it (see
        :class:`rodlift.traverse.temperature.TemperatureProfile`). Both, or
        ``temperature_profile``.
    temperature_profile
        Temperature of the fluid along the pipe, in place of the two temperatures: a
        function of the distance from the inlet (m) that returns the temperature there
        (K). A measured temperature log, interpolated, is one; so is a
        :class:`~rodlift.traverse.TemperatureProfile` that you built, for example
        ``TemperatureProfile(inlet_temperature=..., outlet_temperature=...,
        length=pipe.length)`` for surroundings that follow the distance along the pipe
        whatever its elevations. The function is called at the nodes of the traverse
        and at points between them, any number of times.
    start
        ``"inlet"`` to march with the flow (e.g. from flowing bottomhole pressure to
        the wellhead), ``"outlet"`` to march against it (e.g. from wellhead pressure
        down to the bottom).
    method
        Pressure-gradient correlation: a name (see
        :func:`rodlift.flow.available_correlations`), or a function
        ``f(state) -> GradientResult`` of your own (see
        :func:`rodlift.flow.register_correlation`).
    segments
        Number of segments, exactly: at least one in each section of the pipe, the rest
        shared by the sections in proportion to their lengths (by the largest
        remainders), and equal within a section. At least the number of sections.
        Default: ``None``, the traverse chooses its steps from ``error_tolerance``,
        which is the better choice unless the nodes are wanted at fixed places.
    temperature_model
        ``"linear"``: the fluid is at the surrounding temperature. ``"shiu_beggs"``:
        the fluid of a well follows it with the relaxation distance of Shiu & Beggs,
        one for each section of the pipe, from its diameter (see
        :class:`rodlift.traverse.temperature.TemperatureProfile`). Not with
        ``temperature_profile``, which is the temperature of the fluid itself.
    liquid_viscosity_method, liquid_density_method
        Oil-water mixing options.
    flanigan_rise
        Total uphill rise of a hilly, nominally horizontal pipeline, m. When positive,
        horizontal two-phase segments get Flanigan's hydrostatic term
        ``F_E ρ_L g · flanigan_rise / L`` [Flanigan1958]_.
    flow_patterns
        Also evaluate the mechanistic flow pattern in each segment.
    tolerance
        Relative convergence tolerance on each segment's pressure change. When the
        traverse chooses its steps, a segment is solved to ``error_tolerance`` where
        that is smaller, down to 1e-8: what the solver leaves is then not taken for an
        error of the step.
    max_iterations
        Iteration limit per segment.
    error_tolerance
        Error allowed in each step when the traverse chooses its steps (``segments``
        not given), as a fraction of the pressure there. The estimates of the steps
        add up to ``pressure_error`` of the result. It is an estimate, not a bound: in
        887 random wells over all correlations the error of the end pressure was 0.18
        of it at the median and above it in two (by up to 18 %). With the default of
        1e-4 the end pressure of a 2,000 m well is typically within 1 to 2 kPa. At
        least 1e-12. Such a traverse evaluates the pressure gradient at most 100,000
        times and 1,000 more for each section of the pipe; it then marches the rest in
        equal segments (see ``status`` in :class:`TraverseResult`). With equal
        ``segments``, the error allowed in a segment across whose solution the gradient
        jumps, as at a change of flow regime: the jump of the gradient times the length
        of the segment, as a fraction of the pressure.

    Returns
    -------
    TraverseResult
        Pressure (Pa) and temperature (K) at the segment ends, and the holdup, flow
        regime, pressure-gradient components (Pa/m), superficial velocities (m/s) and
        phase densities (kg/m³) in each segment, all from the inlet toward the outlet
        whichever end the march starts at. Check ``status`` (or ``complete``): a
        traverse that stops early returns the part computed so far, next to ``start``.

    Raises
    ------
    InvalidInputError
        If the inputs cannot be used: ``liquid_rate`` and ``rates`` both given or
        neither, a rate or a ``pressure`` that is not positive, an unknown ``method`` or
        ``temperature_model``, a ``start`` other than ``"inlet"`` and ``"outlet"``,
        ``segments`` fewer than the sections of the pipe, a ``tolerance`` or an
        ``error_tolerance`` that is not positive (or ``error_tolerance`` below 1e-12), a
        negative ``flanigan_rise``; neither the two temperatures nor
        ``temperature_profile``, or both, or a profile that is not a function or returns
        a temperature that is not positive.

    Warns
    -----
    UnitsWarning
        If ``pressure`` is outside 5 kPa to 1 GPa, or a temperature (the two given, or
        the profile at an end of the pipe or between them) outside 200 to 700 K, or if the
        liquid rate alone is a velocity of 100 m/s or more in the widest section of
        the pipe: a value in other units than Pa, K and m³/s.
    RodliftWarning
        When the traverse stops before the end of the pipe: the pressure would fall
        below one standard atmosphere (or below a ``pressure`` that is lower), the
        correlation cannot be evaluated, or the flow is at or beyond critical (see
        ``status`` in :class:`TraverseResult`). Also when the temperature changes by more
        than 10 K along the pipe and the :class:`~rodlift.pvt.PVTTable` of the fluid has
        none: it was used as it is all along.
    ConvergenceWarning
        When a segment does not converge, when a step keeps an error estimate above the
        tolerance at the smallest step size, or when the traverse reaches its bound of
        work (``status`` is ``"not_converged"``).
    CorrelationRangeWarning
        What the fluid model reports of the pressures and temperatures of the traverse
        (a temperature outside the data of a viscosity correlation, for example): each
        warning once, however many of the states it concerns, and one that has the number
        read at a state with the range of the numbers. Also, once, when
        a section with two-phase flow is at an inclination outside the range of the
        correlation (:func:`rodlift.flow.correlation_limits`): a method made for upward
        flow in wells in a descending or nearly level pipe, or a method made for
        horizontal pipelines in a descending or steep one. And what the correlation
        itself reports where the flow is beyond the charts or the data that it was
        built from, as ``hagedorn_brown`` and ``yocum`` do in a slow flow: each warning
        once, in the same way.

    Examples
    --------
    Flowing bottomhole pressure of a 2000 m vertical well producing 300 m³/d of liquid
    against a wellhead pressure of 1.5 MPa:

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
    >>> round(float(r.end_pressure) / 1e6, 2)  # MPa, at the bottom of the well
    14.36
    """
    fluid, liquid_rate = _stream(fluid, liquid_rate, rates)
    correlation = _entry(method)  # an unknown name fails now, not in a two-phase segment
    liquid_rate, pressure, flanigan_rise, tolerance = _check_inputs(
        liquid_rate=liquid_rate,
        pressure=pressure,
        flanigan_rise=flanigan_rise,
        tolerance=tolerance,
        max_iterations=max_iterations,
    )
    _check_rate("liquid_rate" if rates is None else "oil + water of rates", liquid_rate, pipe)
    if segments is not None:
        _check_segments(segments, pipe)
    error_tolerance = require_number("error_tolerance", error_tolerance, positive=True)
    if error_tolerance < _SMALLEST_ERROR_TOLERANCE:
        msg = (
            f"error_tolerance must be at least {_SMALLEST_ERROR_TOLERANCE:g}, got "
            f"{error_tolerance!r}: a smaller error in a step nears the rounding of the "
            "pressure in double precision, 2.2e-16 of it, which the estimate of the error "
            "does not tell apart"
        )
        raise InvalidInputError(msg)
    where: str = start  # runtime check beyond the static Literal type
    if where not in ("inlet", "outlet"):
        msg = "start must be 'inlet' or 'outlet'"
        raise InvalidInputError(msg)

    profile = _profile(
        pipe,
        fluid,
        liquid_rate,
        temperature_model,
        (inlet_temperature, outlet_temperature),
        temperature_profile,
    )
    # Equal segments, or the pipe sections themselves for the steps to be chosen in.
    segs = _segments(pipe, segments)
    if where == "outlet":
        # March from the outlet: reverse the order and the ends of every segment.
        segs = [(s1, z1, s0, z0, sec) for (s0, z0, s1, z1, sec) in reversed(segs)]
    marcher = _Marcher(
        fluid=fluid,
        rates=Rates.from_liquid(liquid_rate, fluid.water_cut),
        correlation=correlation,
        with_flow=where == "inlet",
        pipe_length=pipe.length,
        flanigan_rise=flanigan_rise,
        liquid_viscosity_method=liquid_viscosity_method,
        liquid_density_method=liquid_density_method,
        tolerance=tolerance
        if segments is not None
        else _segment_tolerance(tolerance, error_tolerance),
        max_iterations=max_iterations,
        floor=min(units.P_STANDARD, pressure),
        ceiling=max(_P_MAX, pressure),
    )

    start_node = (segs[0][0], segs[0][1], pressure, profile(segs[0][0]))
    # A march evaluates the fluid and the correlation at hundreds of states, and what
    # they have to say of one (a temperature outside the data of a correlation, for
    # example) they say of most: each distinct thing is reported once, in the order in
    # which it was first said, with the range of the numbers that it has.
    with collect() as said:
        if segments is None:
            march = _march_adaptive(marcher, segs, start_node, profile, error_tolerance)
        else:
            march = _march_equal(marcher, segs, start_node, profile, error_tolerance)
    # What was given is checked above, under the name of its argument. The states of the
    # march are not the caller's: what they say of their units is left out.
    repeat(each for each in said if each.category is not UnitsWarning)
    nodes, solutions, status = march.nodes, march.solutions, march.status
    _report_table_without_temperature(fluid, nodes["temperature"])
    if isinstance(profile, _GivenProfile):
        profile.report_between()

    # The march runs from ``start``; the result always runs from the inlet.
    order = slice(None) if where == "inlet" else slice(None, None, -1)

    def seg(values: list[float]) -> FloatArray:
        return np.asarray(values, dtype=float)[order]

    return TraverseResult(
        distance=seg(nodes["distance"]),
        elevation=seg(nodes["elevation"]),
        pressure=seg(nodes["pressure"]),
        temperature=seg(nodes["temperature"]),
        holdup=seg([x.gradient.holdup for x in solutions]),
        regime=tuple(x.gradient.regime for x in solutions)[order],
        friction=seg([x.gradient.friction for x in solutions]),
        elevation_gradient=seg([x.gradient.elevation for x in solutions]),
        acceleration=seg([x.gradient.acceleration for x in solutions]),
        vsl=seg([x.state.vsl for x in solutions]),
        vsg=seg([x.state.vsg for x in solutions]),
        rho_l=seg([x.state.rho_l for x in solutions]),
        rho_g=seg([x.state.rho_g for x in solutions]),
        iterations=tuple(x.iterations for x in solutions)[order],
        status=status,
        pattern=tuple(flow_pattern(x.state) for x in solutions)[order] if flow_patterns else None,
        pressure_error=march.error,
        start=start,
        diagnostics=_jumps_kept(march.jumps, start_node[0]),
    )
