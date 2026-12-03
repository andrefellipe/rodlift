"""Pressure and temperature traverse along a pipe or well.

The pipe is divided into segments. Starting from a known pressure at one end, each
segment's pressure change is found by fixed-point iteration (Brill & Mukherjee 1999,
ch. 1): guess Δp, evaluate the fluid and flow conditions at the segment mid-point
(average pressure and temperature), compute the pressure gradient with the chosen
correlation, and repeat until the guess and the result agree. The iteration is
accelerated with secant steps and safeguarded by damping and bisection (see
``_Marcher.solve``).

References
----------
.. [BrillMukherjee1999] Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in
   Wells*. SPE Monograph Vol. 17, Richardson, TX.
.. [Flanigan1958] Flanigan, O. (1958). "Effect of uphill flow on pressure drop in design
   of two-phase gathering systems." *Oil & Gas J.*, 56(10), 132-141.
"""

from __future__ import annotations

import math
import warnings
from dataclasses import dataclass, field, replace
from typing import Final, Literal, TypeAlias

import numpy as np

from rodlift import units
from rodlift._typing import FloatArray
from rodlift._validate import check_pressure, check_temperature, require_count, require_finite
from rodlift.exceptions import (
    ConvergenceWarning,
    CorrelationDomainError,
    InvalidInputError,
    RodliftWarning,
)
from rodlift.flow import (
    CorrelationName,
    FlowRegime,
    FlowState,
    GradientResult,
    get_correlation,
    pressure_gradient,
)
from rodlift.flow._field import is_two_phase
from rodlift.flow.oil_water import LiquidDensityMethod
from rodlift.flow.patterns import FlowPattern, flow_pattern
from rodlift.pvt import BlackOil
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

# Correlations whose acceleration term is computed from the states at both segment ends.
_END_STATE_METHODS: Final = frozenset(
    {"dukler", "dukler_eaton", "dukler_hughmark", "dukler_minami", "eaton"}
)
_INITIAL_GRADIENT: Final = 0.2 * units.PSI / units.FT  # 0.2 psi/ft first guess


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
    require_finite("vsg", vsg)
    if vsg < 0.0:
        msg = f"vsg must be non-negative, got {vsg!r}"
        raise InvalidInputError(msg)
    v = vsg / units.FT
    return float(1.0 / (1.0 + 0.3264 * v**1.006))


@dataclass(frozen=True, slots=True, eq=False)
class TraverseResult:
    """Result of :func:`pressure_traverse`.

    Node arrays have one more element than segment arrays. Distances are measured from
    the pipe **inlet**; arrays are ordered in the marching direction (from the end where
    the pressure was given).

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
    status
        ``"ok"``; ``"below_atmospheric"`` if the pressure would fall below atmospheric
        before the end of the pipe, marching with the flow or against it down a
        descending pipe (arrays stop at the last valid node);
        ``"out_of_correlation_domain"`` if the correlation cannot be evaluated in some
        segment (:class:`~rodlift.exceptions.CorrelationDomainError`), or if the fluid
        model gives no finite properties at a pressure that the march reaches (arrays
        stop before it); ``"critical_flow"`` if the gradient of some segment was computed
        with the kinetic-energy group at its cap, i.e. the flow there is at or beyond
        critical (choked) flow and the conditions cannot exist in the pipe (see
        :attr:`rodlift.flow.GradientResult.critical_flow`; arrays stop before it);
        ``"not_converged"`` if some segment hit the iteration limit, or has
        no consistent pressure change because the gradient jumps across it (e.g. at a
        flow-regime boundary; the step then ends at the jump). The last estimate is
        kept. A stop is also reported with a
        :class:`~rodlift.exceptions.RodliftWarning`.
    """

    distance: FloatArray
    elevation: FloatArray
    pressure: FloatArray
    temperature: FloatArray
    holdup: FloatArray
    regime: tuple[FlowRegime, ...]
    friction: FloatArray
    elevation_gradient: FloatArray
    acceleration: FloatArray
    vsl: FloatArray
    vsg: FloatArray
    rho_l: FloatArray
    rho_g: FloatArray
    iterations: tuple[int, ...]
    status: TraverseStatus = "ok"
    pattern: tuple[FlowPattern, ...] | None = field(default=None)

    @property
    def complete(self) -> bool:
        """Whether the traverse reached the other end of the pipe.

        True for ``status`` ``"ok"`` or ``"not_converged"``.
        """
        return self.status in ("ok", "not_converged")

    @property
    def end_pressure(self) -> float:
        """Pressure at the last computed node, Pa.

        This is the pressure at the other end of the pipe only when :attr:`complete`;
        otherwise it is the pressure where the traverse stopped (see :attr:`status`).
        """
        return float(self.pressure[-1])


_Segment: TypeAlias = tuple[float, float, float, float, PipeSection]
"""(start distance, start elevation, end distance, end elevation, section)."""


def _segments(pipe: Pipe, segments: int) -> list[_Segment]:
    """Segments in inlet-to-outlet order; ``segments`` is distributed by length."""
    total = pipe.length
    out: list[_Segment] = []
    s = z = 0.0
    for sec in pipe.sections:
        n = max(1, round(segments * sec.length / total))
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
        relax = shiu_beggs_relaxation_distance(
            mass,
            diameter=pipe.sections[0].diameter,
            api=fluid.api,
            gas_sg=fluid.gas_sg,
            liquid_density=rho_liq_std,
        )
    elif model != "linear":
        msg = f"unknown temperature model: {model!r}"
        raise InvalidInputError(msg)
    return TemperatureProfile(inlet_temperature, outlet_temperature, pipe.length, pipe.rise, relax)


@dataclass(frozen=True, slots=True)
class _SegmentSolution:
    p_end: float
    gradient: GradientResult
    state: FlowState
    iterations: int
    status: TraverseStatus
    dp: float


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


@dataclass(frozen=True, slots=True)
class _Marcher:
    """Evaluates gradients and solves single segments (internal)."""

    fluid: BlackOil
    rates: Rates
    method: CorrelationName
    with_flow: bool
    pipe_length: float
    flanigan_rise: float
    liquid_viscosity_method: LiquidViscosityMethod
    liquid_density_method: LiquidDensityMethod
    tolerance: float
    max_iterations: int

    def state(self, p: float, t: float, sec: PipeSection) -> FlowState:
        """Flow state at a pressure and temperature of the march.

        The inputs of the traverse were checked before the march, so a state that cannot
        be built here is one at which the fluid model gives no finite properties (for
        example the z-factor far above its pressure range).
        """
        try:
            return flow_state(
                self.fluid,
                self.fluid.properties(p, t),
                self.rates,
                sec,
                p,
                t,
                liquid_viscosity_method=self.liquid_viscosity_method,
                liquid_density_method=self.liquid_density_method,
            )
        except InvalidInputError as exc:
            msg = (
                f"the fluid properties cannot be evaluated at {p:.4g} Pa and {t:.4g} K, "
                f"outside the range of the fluid model ({exc})"
            )
            raise _OutsideFluidModelError(msg) from exc

    def gradient(
        self, p0: float, p1: float, t0: float, t1: float, sec: PipeSection, dl: float
    ) -> tuple[GradientResult, FlowState]:
        """Gradient at the segment mid-point (average pressure and temperature)."""
        state = self.state(0.5 * (p0 + p1), 0.5 * (t0 + t1), sec)
        if self.method in _END_STATE_METHODS:
            end0, end1 = self.state(p0, t0, sec), self.state(p1, t1, sec)
            up, down = (end0, end1) if self.with_flow else (end1, end0)
            state = replace(state, upstream=up, downstream=down, segment_length=dl)
        result = pressure_gradient(state, method=self.method)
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

        Returns ``None`` when the converged pressure would be below atmospheric: marching
        with the flow, or against it on a descending pipe (where the pressure falls
        toward the inlet).

        If a trial whose gradient is flagged ``critical_flow`` sends the next trial to a
        pressure where the fluid model fails, the flagged trial is returned for the
        caller to stop the traverse.
        """
        sign = 1.0 if self.with_flow else -1.0
        # Trial pressures are kept above atmospheric; only a step that keeps asking for
        # more than that is reported. Against the flow the pressure normally rises, but
        # a negative gradient (downhill) makes it fall: ``dp`` is then negative.
        max_drop = p0 - units.P_STANDARD if self.with_flow else math.inf
        max_rise = math.inf if self.with_flow else p0 - units.P_STANDARD
        capped = 0
        result: GradientResult | None = None
        state: FlowState | None = None
        prev: tuple[float, float] | None = None  # previous (dp, h)
        lo = hi = math.nan  # bracket: h(lo) > 0 > h(hi)
        for n_it in range(1, self.max_iterations + 1):
            if dp >= max_drop or -dp >= max_rise:
                if min(max_drop, max_rise) <= 0.0 or capped >= 3:
                    return None
                dp = max_drop * (1.0 - 1e-6) if dp > 0 else -max_rise * (1.0 - 1e-6)
            p1 = p0 - sign * dp
            try:
                result, state = self.gradient(p0, p1, t0, t1, sec, dl)
            except InvalidInputError:
                if result is None or state is None or prev is None or not result.critical_flow:
                    raise
                # The capped gradient of the previous trial (it can be of tens of MPa/m)
                # put this one at a pressure outside the fluid model: report that trial.
                return _SegmentSolution(p0 - sign * prev[0], result, state, n_it, "ok", prev[0])
            dpc = result.total * dl
            capped = capped + 1 if dpc >= max_drop or -dpc >= max_rise else 0
            tol = self.tolerance * max(abs(dp), 1e-9)
            h = dpc - dp
            if abs(h) <= tol:
                return _SegmentSolution(p1, result, state, n_it, "ok", dp)
            if h > 0.0:
                lo = dp
            else:
                hi = dp
            bracketed = not (math.isnan(lo) or math.isnan(hi))
            if bracketed and abs(hi - lo) <= tol:
                # g jumps across the diagonal inside the bracket: no fixed point.
                return _SegmentSolution(p1, result, state, n_it, "not_converged", dp)
            dp, prev = _next_step(dp, h, prev, (lo, hi) if bracketed else None), (dp, h)
        if result is None or state is None:  # pragma: no cover - max_iterations >= 1
            msg = "no iteration was performed"
            raise RuntimeError(msg)
        return _SegmentSolution(
            p0 - sign * dp, result, state, self.max_iterations, "not_converged", dp
        )


def _check_inputs(
    *,
    liquid_rate: float,
    pressure: float,
    inlet_temperature: float,
    outlet_temperature: float,
    method: str,
    flanigan_rise: float,
    tolerance: float,
    max_iterations: int,
) -> None:
    """Validate the scalar inputs of :func:`pressure_traverse` (warn on suspicious units)."""
    require_finite("liquid_rate", liquid_rate, positive=True)
    require_finite("pressure", pressure, positive=True)
    require_finite("inlet_temperature", inlet_temperature, positive=True)
    require_finite("outlet_temperature", outlet_temperature, positive=True)
    require_finite("tolerance", tolerance, positive=True)
    require_finite("flanigan_rise", flanigan_rise)
    if flanigan_rise < 0.0:
        msg = "flanigan_rise must be non-negative"
        raise InvalidInputError(msg)
    if max_iterations < 1:
        msg = "max_iterations must be at least 1"
        raise InvalidInputError(msg)
    get_correlation(method)  # unknown names fail now, not only in two-phase segments
    check_pressure("pressure", pressure, stacklevel=4)
    check_temperature("inlet_temperature", inlet_temperature, stacklevel=4)
    check_temperature("outlet_temperature", outlet_temperature, stacklevel=4)


def pressure_traverse(
    pipe: Pipe,
    fluid: BlackOil,
    *,
    liquid_rate: float,
    pressure: float,
    inlet_temperature: float,
    outlet_temperature: float,
    start: Literal["inlet", "outlet"] = "inlet",
    method: CorrelationName = "beggs_brill",
    segments: int = 50,
    temperature_model: TemperatureModel = "linear",
    liquid_viscosity_method: LiquidViscosityMethod = "volumetric",
    liquid_density_method: LiquidDensityMethod = "no_slip",
    flanigan_rise: float = 0.0,
    flow_patterns: bool = False,
    tolerance: float = 1e-6,
    max_iterations: int = 200,
) -> TraverseResult:
    """Pressure and temperature along a pipe or well.

    Parameters
    ----------
    pipe
        Geometry, sections ordered from inlet (e.g. bottom of the well) to outlet.
    fluid
        Produced black-oil fluid (GOR and water cut define the stream).
    liquid_rate
        Stock-tank liquid rate (oil + water), m³/s.
    pressure
        Known absolute pressure at the ``start`` end, Pa.
    inlet_temperature, outlet_temperature
        Surrounding (geothermal) temperatures at the inlet and outlet, K.
    start
        ``"inlet"`` to march with the flow (e.g. from flowing bottomhole pressure to
        the wellhead), ``"outlet"`` to march against it (e.g. from wellhead pressure
        down to the bottom).
    method
        Pressure-gradient correlation (see :func:`rodlift.flow.available_correlations`).
    segments
        Approximate total number of segments (distributed over the sections by length).
    temperature_model
        ``"linear"`` or ``"shiu_beggs"`` (see
        :class:`rodlift.traverse.temperature.TemperatureProfile`).
    liquid_viscosity_method, liquid_density_method
        Oil-water mixing options.
    flanigan_rise
        Total uphill rise of a hilly, nominally horizontal pipeline, m. When positive,
        horizontal two-phase segments get Flanigan's hydrostatic term
        ``F_E ρ_L g · flanigan_rise / L`` [Flanigan1958]_.
    flow_patterns
        Also evaluate the mechanistic flow pattern in each segment.
    tolerance
        Relative convergence tolerance on each segment's pressure change.
    max_iterations
        Iteration limit per segment.

    Returns
    -------
    TraverseResult
        Pressure (Pa) and temperature (K) at the segment ends, and the holdup, flow
        regime, pressure-gradient components (Pa/m), superficial velocities (m/s) and
        phase densities (kg/m³) in each segment, ordered in the marching direction.
        Check ``status`` (or ``complete``): a traverse that stops early returns the
        part computed so far.

    Warns
    -----
    RodliftWarning
        When the traverse stops before the end of the pipe: the pressure would fall
        below atmospheric, the correlation cannot be evaluated, or the flow is at or
        beyond critical (see ``status`` in :class:`TraverseResult`).
    ConvergenceWarning
        When a segment does not converge (``status`` is ``"not_converged"``).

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
    14.35
    """
    _check_inputs(
        liquid_rate=liquid_rate,
        pressure=pressure,
        inlet_temperature=inlet_temperature,
        outlet_temperature=outlet_temperature,
        method=method,
        flanigan_rise=flanigan_rise,
        tolerance=tolerance,
        max_iterations=max_iterations,
    )
    require_count("segments", segments)
    where: str = start  # runtime check beyond the static Literal type
    if where not in ("inlet", "outlet"):
        msg = "start must be 'inlet' or 'outlet'"
        raise InvalidInputError(msg)

    profile = _temperature_profile(
        pipe, fluid, liquid_rate, temperature_model, inlet_temperature, outlet_temperature
    )
    segs = _segments(pipe, segments)
    if where == "outlet":
        # March from the outlet: reverse the order and the ends of every segment.
        segs = [(s1, z1, s0, z0, sec) for (s0, z0, s1, z1, sec) in reversed(segs)]
    marcher = _Marcher(
        fluid=fluid,
        rates=Rates.from_liquid(liquid_rate, fluid.water_cut),
        method=method,
        with_flow=where == "inlet",
        pipe_length=pipe.length,
        flanigan_rise=flanigan_rise,
        liquid_viscosity_method=liquid_viscosity_method,
        liquid_density_method=liquid_density_method,
        tolerance=tolerance,
        max_iterations=max_iterations,
    )

    nodes: dict[str, list[float]] = {
        "distance": [segs[0][0]],
        "elevation": [segs[0][1]],
        "pressure": [pressure],
        "temperature": [profile(segs[0][0])],
    }
    solutions: list[_SegmentSolution] = []
    status: TraverseStatus = "ok"
    dp = _INITIAL_GRADIENT * pipe.length / len(segs)
    for i, (s0, _z0, s1, z1, sec) in enumerate(segs, start=1):
        t1 = profile(s1)
        try:
            sol = marcher.solve(
                nodes["pressure"][-1], nodes["temperature"][-1], t1, sec, abs(s1 - s0), dp
            )
        except CorrelationDomainError as exc:
            status = "out_of_correlation_domain"
            warnings.warn(
                f"traverse stopped in segment {i} of {len(segs)}: {exc}",
                RodliftWarning,
                stacklevel=2,
            )
            break
        if sol is not None and sol.gradient.critical_flow:
            status = "critical_flow"
            warnings.warn(
                f"traverse stopped in segment {i} of {len(segs)}: the flow is at or "
                "beyond critical (choked) flow, where the kinetic-energy term of the "
                "pressure gradient is capped; the result ends where it stopped",
                RodliftWarning,
                stacklevel=2,
            )
            break
        if sol is None:
            status = "below_atmospheric"
            warnings.warn(
                f"traverse stopped in segment {i} of {len(segs)}: the pressure would fall "
                "below atmospheric; the result ends where it stopped",
                RodliftWarning,
                stacklevel=2,
            )
            break
        if sol.status == "not_converged":
            status = "not_converged"
            reason = (
                f"in {max_iterations} iterations"
                if sol.iterations >= max_iterations
                else "(the pressure gradient jumps across the solution, e.g. at a "
                "flow-regime change)"
            )
            warnings.warn(
                f"segment {i} did not converge {reason}", ConvergenceWarning, stacklevel=2
            )
        dp = sol.dp
        solutions.append(sol)
        for key, value in zip(nodes, (s1, z1, sol.p_end, t1), strict=True):
            nodes[key].append(value)

    def seg(values: list[float]) -> FloatArray:
        return np.asarray(values, dtype=float)

    return TraverseResult(
        distance=seg(nodes["distance"]),
        elevation=seg(nodes["elevation"]),
        pressure=seg(nodes["pressure"]),
        temperature=seg(nodes["temperature"]),
        holdup=seg([x.gradient.holdup for x in solutions]),
        regime=tuple(x.gradient.regime for x in solutions),
        friction=seg([x.gradient.friction for x in solutions]),
        elevation_gradient=seg([x.gradient.elevation for x in solutions]),
        acceleration=seg([x.gradient.acceleration for x in solutions]),
        vsl=seg([x.state.vsl for x in solutions]),
        vsg=seg([x.state.vsg for x in solutions]),
        rho_l=seg([x.state.rho_l for x in solutions]),
        rho_g=seg([x.state.rho_g for x in solutions]),
        iterations=tuple(x.iterations for x in solutions),
        status=status,
        pattern=tuple(flow_pattern(x.state) for x in solutions) if flow_patterns else None,
    )
