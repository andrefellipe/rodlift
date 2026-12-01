"""Dynamic simulation of a sucker-rod pumping system (predictive dynamometer cards).

The rod string is modelled with Gibbs' damped one-dimensional wave equation
[Gibbs1963]_

``ρ A ∂²u/∂t² = ∂/∂x (E A ∂u/∂x) − c ρ A ∂u/∂t``

solved here with an explicit finite-difference scheme on a grid with ``Δx ≥ a Δt``
(``a`` = speed of sound in the rods); Doty & Schmidt [DotySchmidt1983]_ describe a
related formulation based on the method of characteristics. The upper boundary
follows the polished-rod motion of the pumping unit; the lower boundary is the pump,
whose chamber pressure follows from a volume balance of the liquid, the free gas and —
for unanchored tubing — the tubing stretch, bounded by the intake and discharge
pressures through the standing and travelling valves.

References
----------
.. [Gibbs1963] Gibbs, S.G. (1963). "Predicting the behavior of sucker-rod pumping
   systems." *J. Pet. Technol.*, 15(7), 769-778.
.. [DotySchmidt1983] Doty, D.R. and Schmidt, Z. (1983). "An improved model for sucker
   rod pumping." *SPE J.*, 23(1), 33-41.
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, Literal, TypeAlias

import numpy as np

from rodlift import units
from rodlift._deprecate import renamed_arguments
from rodlift._typing import FloatArray
from rodlift._validate import check_pressure, check_temperature, require_finite
from rodlift.exceptions import ConvergenceWarning, InvalidInputError, SimulationWarning
from rodlift.flow import CorrelationName
from rodlift.pvt import BlackOil
from rodlift.rodpump.damping import damping_coefficients
from rodlift.rodpump.intake import (
    WATER_COMPRESSIBILITY,
    _free_gas_fraction,
    _liquid_compressibility,
    free_gas_fraction,
    pump_fluid,
    surface_liquid_rate,
)
from rodlift.rodpump.kinematics import PolishedRodMotion
from rodlift.rodpump.model import Pump, RodString, Tubing
from rodlift.traverse import Pipe, pressure_traverse

__all__ = ["RodPumpResult", "RodPumpStatus", "discharge_pressure", "simulate"]

RodPumpStatus: TypeAlias = Literal["ok", "pump_tagging", "plunger_not_converged"]
G: float = 9.80665
P_ATM: float = units.P_STANDARD


@dataclass(frozen=True, slots=True, eq=False)
class RodPumpResult:
    """Result of :func:`simulate` (last simulated cycle). SI units.

    Attributes
    ----------
    surface_position, surface_load
        Surface dynamometer card: polished-rod position (m) and load (N).
    pump_position, pump_load
        Downhole card: plunger position (m) and load on the bottom rod (N; tension
        positive, buoyancy included).
    depth
        Depth of the rod-string grid points, m (pump end first).
    min_load, max_load
        Minimum and maximum axial load at each depth (pump end included) during the
        last cycle, N.
    min_stress, max_stress
        Corresponding axial stresses, Pa.
    min_valve_spacing
        Smallest distance between the travelling and standing valves, m.
    pump_displacement
        Volume swept per unit time by the plunger stroke relative to the pump barrel
        (tubing stretch removed), at pump conditions, m³/s.
    liquid_rate
        Stock-tank liquid rate delivered, m³/s.
    discharge_pressure
        Pump discharge pressure used, Pa.
    status
        ``"ok"``; ``"pump_tagging"`` if the plunger hits the standing valve;
        ``"plunger_not_converged"`` if the plunger boundary condition could not be
        solved. The card arrays hold the values computed until the problem occurred
        (NaN after it), and a :class:`~rodlift.exceptions.SimulationWarning` is emitted.
    """

    surface_position: FloatArray
    surface_load: FloatArray
    pump_position: FloatArray
    pump_load: FloatArray
    depth: FloatArray
    min_load: FloatArray
    max_load: FloatArray
    min_stress: FloatArray
    max_stress: FloatArray
    min_valve_spacing: float
    pump_displacement: float
    liquid_rate: float
    discharge_pressure: float
    status: RodPumpStatus = "ok"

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
    method: CorrelationName = "hagedorn_brown_modified",
    roughness: float = 1.83e-4,
) -> float:
    """Pump discharge pressure from a flowing traverse down the tubing-rod annulus, Pa.

    The tubing flow is computed with the hydraulic diameter of the annulus around the
    bottom rod section and the gas left after downhole separation (see
    :func:`~rodlift.rodpump.pump_fluid`), which needs the pump ``intake_pressure`` (Pa)
    when ``gas_separation_efficiency`` is positive.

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
        ``gas_separation_efficiency`` is positive.
    method
        Pressure-gradient correlation (see :func:`rodlift.flow.available_correlations`).
    roughness
        Absolute roughness of the flow conduit, m.

    Returns
    -------
    float
        Pressure in the tubing at the pump depth, Pa (absolute).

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
    8.5
    """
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
    depth = rods.length
    hydraulic = tubing.inner_diameter - rods.sections[-1].diameter
    segments = min(max(int(depth / units.FT / 328.0), 1), 99)
    r = pressure_traverse(
        Pipe.vertical_well(depth, hydraulic, roughness),
        tubing_fluid,
        liquid_rate=liquid_rate,
        pressure=wellhead_pressure,
        start="outlet",
        inlet_temperature=pump_temperature,
        outlet_temperature=surface_temperature,
        method=method,
        segments=segments,
    )
    return r.end_pressure


_tubing_discharge_pressure = discharge_pressure  # simulate() has a parameter of that name


def _root(
    func: Callable[[float], float], x1: float, x2: float, tol: float, max_iter: int = 30
) -> float | None:
    """Secant iteration with a bisection safeguard when the root is bracketed."""
    y1 = func(x1)
    if abs(y1) < tol:
        return x1
    y2 = func(x2)
    if abs(y2) < tol:
        return x2
    for _ in range(max_iter):
        x3 = 0.5 * (x1 + x2) if y1 * y2 < 0 else (x1 * y2 - x2 * y1) / (y2 - y1)
        y3 = func(x3)
        if abs(y3) < tol or abs(x3 - x2) < tol:
            return x3
        if y3 * y1 < 0:
            x2, y2 = x3, y3
        elif y2 * y3 < 0:
            x1, y1 = x3, y3
        else:
            x1, y1, x2, y2 = x2, y2, x3, y3
    return None


class _RodModel:
    """Finite-difference state of the rod string and pump chamber (internal).

    Sections are indexed from the pump (0) upward; each section ``k`` has nodes
    ``0..m[k]`` and the top node of a section coincides with the bottom node of the next.
    """

    def __init__(
        self,
        rods: RodString,
        tubing: Tubing,
        pump: Pump,
        fluid: BlackOil,
        *,
        dt: float,
        pd: float,
        psuc: float,
        wellhead_pressure: float,
        pump_temperature: float,
        damping_viscosity: float,
        damping_factor: float,
        water_compressibility: float,
    ) -> None:
        self.fluid, self.pump, self.dt = fluid, pump, dt
        self.pd, self.psuc, self.t_pump = pd, psuc, pump_temperature
        self.water_compressibility = water_compressibility
        self.ap = pump.area
        self.er, self.ror = rods.elastic_modulus, rods.density
        self.db = rods.length
        anc = 1.0 if tubing.anchored else 0.0
        self.stretch = (
            self.db * self.ap * (1.0 - anc) / (tubing.elastic_modulus * tubing.steel_area)
        )

        self.secs = list(reversed(rods.sections))
        self.area = [sec.area for sec in self.secs]
        ds_min = rods.sound_speed * dt
        self.m = [max(int(sec.length / ds_min), 1) for sec in self.secs]
        self.ds = [sec.length / mk for sec, mk in zip(self.secs, self.m, strict=True)]
        self.damp = [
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
        # Fluid pressure in the tubing at the bottom of each section (linear profile).
        self.p_col = [pd]
        for sec in self.secs:
            self.p_col.append(self.p_col[-1] - (pd - wellhead_pressure) * sec.length / self.db)

        # At rest; loads from the fluid pressure acting on the area changes.
        self.f0 = [np.zeros(mk + 1) for mk in self.m]
        self.v0 = [np.zeros(mk + 1) for mk in self.m]
        f_res, prev_area = 0.0, 0.0
        for k in range(len(self.secs)):
            f_res -= (self.p_col[k] - P_ATM) * (self.area[k] - prev_area)
            prev_area = self.area[k]
            self.f0[k][:] = f_res
        self.f1 = [a.copy() for a in self.f0]
        self.v1 = [a.copy() for a in self.v0]
        self.fmin = [np.full(mk + 1, np.inf) for mk in self.m]
        self.fmax = [np.full(mk + 1, -np.inf) for mk in self.m]
        self.pb = pd
        self.stv = pump.dead_space
        self.u_pump = 0.0
        # Chamber-fluid terms by chamber pressure (the temperature is fixed). The
        # chamber pressure often sits exactly at the intake or discharge pressure, so
        # most time steps repeat an earlier PVT evaluation.
        self._fluid_cache: dict[float, tuple[float, float]] = {}

    # ------------------------------------------------------------------ #
    def update_velocities(self, surface_velocity: float) -> None:
        """New velocities at interior nodes, junctions and the surface."""
        ns, dt = len(self.secs), self.dt
        self.v1[-1][-1] = surface_velocity
        upstroke = self.v0[0][0] >= 0.0  # damping switches with the plunger direction
        for k in range(ns):
            c = self.damp[k].upstroke if upstroke else self.damp[k].downstroke
            coef = dt / (self.ror * self.area[k] * self.ds[k])
            f0, v0, mk = self.f0[k], self.v0[k], self.m[k]
            self.v1[k][1:mk] = (coef * (f0[2:] - f0[:-2]) + (2.0 - c * dt) * v0[1:mk]) / (
                2.0 + c * dt
            )
        for k in range(ns - 1):  # section junctions: momentum-weighted average
            wl, wu = self.area[k] / self.ds[k], self.area[k + 1] / self.ds[k + 1]
            vj = (wl * self.v1[k][self.m[k] - 1] + wu * self.v1[k + 1][1]) / (wl + wu)
            self.v1[k][self.m[k]] = vj
            self.v1[k + 1][0] = vj

    def fluid_terms(self, pressure: float) -> tuple[float, float]:
        """Liquid compressibility (1/Pa) and free-gas fraction in the pump chamber.

        Same values as :func:`liquid_compressibility` and :func:`free_gas_fraction`,
        from a single evaluation of the fluid properties.
        """
        props = self.fluid.properties(pressure, self.t_pump)
        kl = _liquid_compressibility(
            props, self.fluid, pressure, self.t_pump, self.water_compressibility
        )
        # The chamber fluid is already the admitted (post-separation) fluid.
        al = _free_gas_fraction(props, self.fluid, 0.0)
        return kl, al

    def chamber_fluid(self, pressure: float) -> tuple[float, float]:
        """:meth:`fluid_terms`, memoised on the exact pressure for this run."""
        terms = self._fluid_cache.get(pressure)
        if terms is None:
            terms = self._fluid_cache[pressure] = self.fluid_terms(pressure)
        return terms

    def _chamber_pressure(self, vp: float, kl: float, al: float) -> float:
        """Pump-chamber pressure after the plunger moves with velocity ``vp``."""
        du = 0.5 * (vp + self.v0[0][0]) * self.dt
        compliance = self.stretch + kl * self.stv * (1.0 - al) + self.stv * al / self.pb
        # Travelling valve caps the pressure at discharge, standing valve floors it at
        # intake; with intake above discharge the intake wins.
        return float(max(min(self.pb - du / compliance, self.pd), self.psuc))

    def solve_plunger(self) -> bool:
        """Plunger velocity and chamber pressure; ``False`` if no solution was found."""
        kl, al = self.chamber_fluid(self.pb)
        a0, ds0, pd, ap = self.area[0], self.ds[0], self.pd, self.ap
        f_prev = (pd - self.pb) * ap - pd * a0

        def residual(vp: float) -> float:
            f_new = (pd - self._chamber_pressure(vp, kl, al)) * ap - pd * a0
            return float(self.v1[0][1] - (f_new - f_prev) * ds0 / (self.er * a0 * self.dt) - vp)

        vs = self.v1[-1][-1]
        vp = _root(residual, vs - 0.1, vs + 0.1, 1e-6)
        if vp is None:
            return False
        self.v1[0][0] = vp
        self.u_pump += 0.5 * (vp + self.v0[0][0]) * self.dt
        self.pb = self._chamber_pressure(vp, kl, al)
        self.stv = self.u_pump + self.pump.dead_space - (pd - self.pb) * self.stretch
        self.f1[0][0] = (pd - self.pb) * ap - pd * a0
        return True

    def update_loads(self, *, track_extremes: bool) -> None:
        """New loads from the velocity gradients; then advance the time level."""
        ns, dt = len(self.secs), self.dt
        for k in range(ns):
            stiff = self.er * self.area[k] * dt / self.ds[k]
            f0, f1, v1, mk = self.f0[k], self.f1[k], self.v1[k], self.m[k]
            f1[1:mk] = 0.5 * stiff * (v1[2:] - v1[:-2]) + f0[1:mk]
            f1[mk] = stiff * (v1[mk] - v1[mk - 1]) + f0[mk]
            if k < ns - 1:
                stiff_u = self.er * self.area[k + 1] * dt / self.ds[k + 1]
                vu = self.v1[k + 1]
                self.f1[k + 1][0] = stiff_u * (vu[1] - vu[0]) + self.f0[k + 1][0]
            if track_extremes:
                lo = 0 if k == 0 else 1  # the pump end is a node of the bottom section
                self.fmin[k][lo:] = np.minimum(self.fmin[k][lo:], f1[lo:])
                self.fmax[k][lo:] = np.maximum(self.fmax[k][lo:], f1[lo:])
        for k in range(ns):
            self.f0[k][:] = self.f1[k]
            self.v0[k][:] = self.v1[k]

    def reset_extremes(self) -> None:
        """Start a new load envelope (each cycle is tracked on its own)."""
        for k in range(len(self.secs)):
            self.fmin[k][:] = np.inf
            self.fmax[k][:] = -np.inf

    # ------------------------------------------------------------------ #
    def rod_weight(self, polished_rod_diameter: float, weight_factor: float) -> float:
        """Rod weight in air less the wellhead pressure on the polished-rod shoulder, N."""
        a_pr = math.pi * polished_rod_diameter**2 / 4.0
        mass = sum(
            self.ror * a * weight_factor * sec.length
            for a, sec in zip(self.area, self.secs, strict=True)
        )
        return mass * G - (self.p_col[-1] - P_ATM) * (a_pr - self.area[-1])

    def profiles(self, weight_factor: float) -> dict[str, FloatArray]:
        """Load and stress envelopes along the string (pump end first)."""
        out: dict[str, list[float]] = {
            k: [] for k in ("depth", "min_load", "max_load", "min_stress", "max_stress")
        }
        z, below = self.db, 0.0
        ns = len(self.secs)
        lo, hi = self.fmin[0][0], self.fmax[0][0]  # pump end
        for key, val in zip(out, (z, lo, hi, lo / self.area[0], hi / self.area[0]), strict=True):
            out[key].append(val)
        for k in range(ns):
            for i in range(1, self.m[k] + 1):
                z -= self.ds[k]
                below += self.ror * self.area[k] * weight_factor * self.ds[k] * G
                lo, hi = self.fmin[k][i] + below, self.fmax[k][i] + below
                for key, val in zip(
                    out, (max(z, 0.0), lo, hi, lo / self.area[k], hi / self.area[k]), strict=True
                ):
                    out[key].append(val)
            if k < ns - 1:  # same point just above the junction (next section's area)
                lo, hi = out["min_load"][-1], out["max_load"][-1]
                for key, val in zip(
                    out,
                    (out["depth"][-1], lo, hi, lo / self.area[k + 1], hi / self.area[k + 1]),
                    strict=True,
                ):
                    out[key].append(val)
        return {key: np.asarray(val, dtype=float) for key, val in out.items()}


_MAX_CYCLES: Final = 100
"""Cap on the number of cycles when running to a periodic state."""
_PERIODIC_TOL: Final = 1e-3
"""Largest change of the surface loads over a cycle, relative to their range, at which
the default run stops."""


@dataclass(slots=True)
class _CycleRun:
    card: FloatArray  # rows: surface position, surface load, pump position, pump load
    previous: FloatArray  # surface loads of the cycle before the last
    status: RodPumpStatus
    stroke: float  # plunger stroke relative to the barrel in the last cycle, m
    min_valve_spacing: float
    cycle: int
    step: int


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
    dtheta = 2.0 * math.pi / points_per_cycle
    card = np.full((4, points_per_cycle), np.nan)
    previous = np.full(points_per_cycle, np.nan)
    status: RodPumpStatus = "ok"
    stv_min, u_min, u_max = math.inf, math.inf, -math.inf
    cycle = step = 0
    while cycle < n_max:
        cycle += 1
        previous = card[1].copy()
        model.reset_extremes()
        u_min, u_max = math.inf, -math.inf
        for step in range(1, points_per_cycle + 1):
            theta = step * dtheta
            model.update_velocities(motion.velocity(theta))
            if not model.solve_plunger():
                status = "plunger_not_converged"
                break
            u_min, u_max = min(u_min, model.stv), max(u_max, model.stv)
            stv_min = min(stv_min, model.stv)
            if model.stv <= 0.0:
                status = "pump_tagging"
                break
            model.update_loads(track_extremes=True)
            card[:, step - 1] = (
                motion.position(theta),
                model.f1[-1][-1],
                model.u_pump,
                model.f1[0][0],
            )
        if status != "ok":
            card[:, step - 1 :] = np.nan  # the rest belongs to an earlier cycle
            break
        if adaptive and cycle >= n_min:
            change = float(np.max(np.abs(card[1] - previous)))
            if change <= _PERIODIC_TOL * float(np.ptp(card[1])):
                break
    return _CycleRun(card, previous, status, u_max - u_min, stv_min, cycle, step)


def _check_inputs(
    *,
    points_per_cycle: int,
    cycles: int | None,
    discharge_pressure: float | None,
    intake_pressure: float,
    wellhead_pressure: float,
    pump_temperature: float,
    surface_temperature: float,
    water_compressibility: float,
    damping_viscosity: float,
    damping_factor: float,
) -> None:
    """Validate the scalar inputs of :func:`simulate` (warn on suspicious units)."""
    if not 2 <= points_per_cycle <= 1000:
        msg = "points_per_cycle must be between 2 and 1000"
        raise InvalidInputError(msg)
    if cycles is not None and cycles < 1:
        msg = "cycles must be at least 1"
        raise InvalidInputError(msg)
    for name, value in (
        ("intake_pressure", intake_pressure),
        ("wellhead_pressure", wellhead_pressure),
        ("pump_temperature", pump_temperature),
        ("surface_temperature", surface_temperature),
        ("water_compressibility", water_compressibility),
    ):
        require_finite(name, value, positive=True)
    if discharge_pressure is not None:
        require_finite("discharge_pressure", discharge_pressure, positive=True)
    for name, value in (
        ("damping_viscosity", damping_viscosity),
        ("damping_factor", damping_factor),
    ):
        require_finite(name, value)
        if value < 0.0:
            msg = f"{name} must be non-negative"
            raise InvalidInputError(msg)
    check_pressure("intake_pressure", intake_pressure, stacklevel=4)
    check_pressure("wellhead_pressure", wellhead_pressure, stacklevel=4)
    check_temperature("pump_temperature", pump_temperature, stacklevel=4)
    check_temperature("surface_temperature", surface_temperature, stacklevel=4)


def _warn_about_result(
    status: RodPumpStatus,
    card: FloatArray,
    previous: FloatArray,
    stroke_length: float,
    where: tuple[int, int, int],
) -> None:
    """Warn about results that are not a normal, periodic pumping cycle.

    ``previous`` holds the surface loads of the cycle before the last; ``where`` is
    ``(cycle, step, number of cycles)`` when the run ended.
    """
    cycle, step, n_cycles = where
    if status != "ok":
        what = {
            "pump_tagging": "the plunger hit the standing valve",
            "plunger_not_converged": "the plunger boundary condition could not be solved",
        }[status]
        warnings.warn(
            f"simulation stopped in cycle {cycle} of {n_cycles} (step {step}): {what}; "
            "points not reached are NaN and the pump displacement is 0",
            SimulationWarning,
            stacklevel=3,
        )
        return
    if np.ptp(card[2]) < 0.01 * stroke_length:
        warnings.warn(
            "the plunger hardly moves (stroke below 1 % of the polished-rod stroke): the "
            "fluid load exceeds what the rod string can lift; check the discharge pressure "
            "and the fluid viscosity",
            SimulationWarning,
            stacklevel=3,
        )
    if np.min(card[1]) < 0.0:
        warnings.warn(
            "the polished-rod load becomes negative (rod string in compression at the "
            "surface, e.g. rod float with a viscous fluid)",
            SimulationWarning,
            stacklevel=3,
        )
    if n_cycles > 1:
        change = float(np.max(np.abs(card[1] - previous)))
        if change > 0.01 * float(np.ptp(card[1])):
            warnings.warn(
                f"the surface card changed by {change:.4g} N over the last cycle (more than "
                "1 % of the load range): not yet periodic; increase cycles",
                ConvergenceWarning,
                stacklevel=3,
            )


@renamed_arguments(fluid_viscosity="damping_viscosity")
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
    points_per_cycle: int = 200,
    cycles: int | None = None,
    damping_factor: float = 0.05,
    water_compressibility: float = WATER_COMPRESSIBILITY,
) -> RodPumpResult:
    """Simulate the rod string, pump and surface motion and return dynamometer cards.

    Parameters
    ----------
    rods, tubing, pump, motion
        System description (see :mod:`rodlift.rodpump.model`).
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
        run.
    points_per_cycle
        Time steps per pumping cycle (also the number of card points).
    cycles
        Number of cycles to simulate (the last one is returned). Default: run until
        the surface card is periodic (its loads change by less than 0.1 % of their
        range over a cycle), at least 15 s plus one cycle and at most 100 cycles.
    damping_factor
        Gibbs' dimensionless damping factor.
    water_compressibility
        Isothermal compressibility of water, 1/Pa.

    Returns
    -------
    RodPumpResult
        Surface and downhole cards of the last simulated cycle (positions in m, loads in
        N), the load and stress envelopes along the rod string (N, Pa), the pump
        displacement (m³/s at pump conditions), the liquid rate delivered (m³/s at
        stock-tank conditions), the discharge pressure used (Pa, absolute) and the
        ``status`` of the run.

    Warns
    -----
    ConvergenceWarning
        If the surface card still changes by more than 1 % of its load range over the
        last cycle (increase ``cycles``).
    UnitsWarning
        If a pressure or temperature looks like psi/bar or °C/°F.
    SimulationWarning
        If the intake pressure is not below the discharge pressure; if the simulation
        stops early (see ``status``); if the plunger hardly moves; or if the
        polished-rod load becomes negative.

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
    ...     damping_viscosity=0.01, cycles=4, points_per_cycle=200,
    ... )
    >>> result.status
    'ok'
    >>> round(result.liquid_rate * 86400, 1)  # m³/d at stock-tank conditions
    26.6
    >>> round(result.peak_polished_rod_load / 1e3, 1)  # kN
    38.0
    """
    _check_inputs(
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
    )
    es = pump.gas_separation_efficiency
    t_cycle = motion.period
    n_min = cycles if cycles is not None else int(15.0 / t_cycle + 1.0)
    n_max = cycles if cycles is not None else max(n_min, _MAX_CYCLES)
    dt = t_cycle / points_per_cycle

    if discharge_pressure is None:
        alpha0 = free_gas_fraction(
            fluid, intake_pressure, pump_temperature, gas_separation_efficiency=es
        )
        q_apparent = pump.area * motion.stroke_length * motion.strokes_per_minute / 60.0
        pd = _tubing_discharge_pressure(
            rods,
            tubing,
            fluid,
            liquid_rate=q_apparent * (1.0 - alpha0),
            wellhead_pressure=wellhead_pressure,
            pump_temperature=pump_temperature,
            surface_temperature=surface_temperature,
            gas_separation_efficiency=es,
            intake_pressure=intake_pressure,
        )
    else:
        pd = discharge_pressure
    if intake_pressure >= pd:
        warnings.warn(
            f"pump intake pressure ({intake_pressure:.4g} Pa) is not below the discharge "
            f"pressure ({pd:.4g} Pa): the well would flow without the pump",
            SimulationWarning,
            stacklevel=2,
        )

    model = _RodModel(
        rods,
        tubing,
        pump,
        # The chamber holds the fluid admitted after downhole separation; its free gas at
        # any chamber pressure is in equilibrium with the gas admitted.
        pump_fluid(fluid, intake_pressure, pump_temperature, gas_separation_efficiency=es),
        dt=dt,
        pd=pd,
        psuc=intake_pressure,
        wellhead_pressure=wellhead_pressure,
        pump_temperature=pump_temperature,
        damping_viscosity=damping_viscosity,
        damping_factor=damping_factor,
        water_compressibility=water_compressibility,
    )
    if min(model.m) < 2:
        warnings.warn(
            "time step too large for the rod grid: some rod sections have no interior "
            "points (damping is then ineffective); increase points_per_cycle",
            SimulationWarning,
            stacklevel=2,
        )
    run = _run_cycles(model, motion, points_per_cycle, n_min, n_max, adaptive=cycles is None)
    card, previous, status = run.card, run.previous, run.status
    weight = model.rod_weight(rods.polished_rod_diameter, rods.weight_factor)
    card[1] += weight
    previous += weight
    prof = model.profiles(rods.weight_factor)
    displacement = float(run.stroke * pump.area / t_cycle) if status == "ok" else 0.0
    _warn_about_result(status, card, previous, motion.stroke_length, (run.cycle, run.step, n_max))
    rate = surface_liquid_rate(
        fluid, intake_pressure, pump_temperature, displacement, gas_separation_efficiency=es
    )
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
        pump_displacement=displacement,
        liquid_rate=rate,
        discharge_pressure=pd,
        status=status,
    )
