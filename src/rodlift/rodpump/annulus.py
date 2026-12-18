"""Casing-annulus pressures of a pumping well: pump intake pressure from the fluid level.

With the casing open to the tubing-casing annulus and no packer, the pump intake
pressure is the casinghead pressure plus the pressures of the gas column above the
dynamic fluid level and of the liquid column between the fluid level and the pump
(Takacs [Takacs2015]_, Eqs. 6.18 and 6.24):

``p_intake = p_c + Δp_gas + Δp_liquid``

* **Gas column**: the static gas gradient ``dp/dz = ρ_g g = p M g/(z R T)`` (Takacs Eq.
  2.47), marched in steps with the average z-factor and temperature of each step, Takacs
  Eq. 2.48 (``p₂ = p₁ exp(M g Δz/(z̄ R T̄))``, solved for the average pressure by
  successive substitution); the z-factor is that of :func:`rodlift.pvt.gas.z_factor`.
  One step is Takacs' hand procedure (his Example 2.10); a few tens of steps converge.
* **Liquid column**: ``dp/dz = g [ρ_L (1 − f_g) + ρ_g f_g]`` with the gas void fraction
  ``f_g`` of gas bubbling through the stagnant annular liquid after Hasan, Kabir & Rahman
  [HasanKabirRahman1988]_ (``1 − f_g`` is the "gradient correction factor"):

  - bubbly flow (their Eq. 27):
    ``f_g = v_sg / [(1.97 + 0.371 d_t/d_c)(v_sg + v_sl) + 1.50 (g σ (ρ_L − ρ_g)/ρ_L²)^¼]``;
  - slug flow (Eq. 28):
    ``f_g = v_sg / [(1.182 + 0.9 d_t/d_c)(v_sg + v_sl) +
    (0.30 + 0.22 d_t/d_c) sqrt(g (d_c − d_t)(ρ_L − ρ_g)/ρ_L)]``;
  - slug flow above the superficial gas velocity of Eq. 29 (``f_g`` = 0.25 in Eq. 27).

  ``v_sg`` is the local superficial gas velocity of the annular gas rate (the gas that
  leaves through the casinghead) and ``d_t``, ``d_c`` the tubing outside and casing
  inside diameters. Without gas flow the column is plain liquid. The model was fitted to
  air-water data in an 18 ft, 5 in column (tubing 0-3.5 in) at superficial gas velocities
  up to 1.6 ft/s; the authors note a further (churn) regime when ``f_g`` exceeds about
  0.55, which is not modelled.

The annular liquid is taken as one liquid of the given density; in steady pumping it is
usually oil, the water having separated below the pump (Takacs §6.2.3.2). Depths are true
vertical depths; the temperature is linear from the surface to the pump.

References
----------
.. [Takacs2015] Takacs, G. (2015). *Sucker-Rod Pumping Handbook*. Gulf Professional
   Publishing, Waltham, MA.
.. [HasanKabirRahman1988] Hasan, A.R., Kabir, C.S. and Rahman, R. (1988). "Predicting
   liquid gradient in a pumping-well annulus." *SPE Production Engineering*, 3(1),
   113-120.
"""

from __future__ import annotations

import math
from dataclasses import KW_ONLY, dataclass, field
from typing import Final, TypeAlias, overload

import numpy as np

from rodlift._deprecate import keyword_only_fields, renamed_arguments
from rodlift._kinds import of_kind
from rodlift._report import collect, report
from rodlift._results import Result
from rodlift._typing import ArrayLike, FloatArray, FloatOrArray, as_array, to_output
from rodlift._validate import (
    check_pressure,
    check_temperature,
    require_count,
    require_number,
)
from rodlift.exceptions import CorrelationRangeWarning, InvalidInputError
from rodlift.pvt import gas as _gas

_CALLER = 4
"""Stack level, counted in a public function of this module, of the line that called it.

One more than usual: the two functions that warn are wrapped by the decorator that still
accepts ``steps``, and the wrapper is a frame of its own. Until the warnings of the package
find the caller by themselves (issue #88).
"""

__all__ = [
    "AnnulusPressure",
    "annulus_void_fraction",
    "gas_column_pressure",
    "pump_intake_pressure",
]

_G: Final = 9.80665
_DEFAULT_SURFACE_TENSION: Final = 0.020
_INTAKE_NUMBERS: Final = (
    "casing_pressure", "fluid_level", "pump_depth", "gas_sg", "liquid_density",
    "surface_temperature", "pump_temperature", "annular_gas_rate", "surface_tension", "y_n2",
    "y_co2", "y_h2s",
)  # fmt: skip
_POSITIVE_INTAKE_NUMBERS: Final = ("casing_pressure", "surface_temperature", "pump_temperature")
"""Gas-oil surface tension used by default, N/m (the 20 dyn/cm typical of crudes quoted
by Hasan, Kabir & Rahman)."""


_Gas: TypeAlias = tuple[FloatArray, FloatArray, FloatArray, FloatArray]
"""A gas whose composition has been checked: its specific gravity and its mole fractions
of nitrogen, carbon dioxide and hydrogen sulfide."""


def _checked_gas(
    gas_sg: ArrayLike,
    y_n2: ArrayLike,
    y_co2: ArrayLike,
    y_h2s: ArrayLike,
) -> _Gas:
    """The gas of a public function, checked once (:func:`rodlift.pvt.gas.z_factor`)."""
    gas = (
        as_array(gas_sg, "gas_sg"),
        as_array(y_n2, "y_n2"),
        as_array(y_co2, "y_co2"),
        as_array(y_h2s, "y_h2s"),
    )
    _gas._check_composition(*gas)
    return gas


def _z(pressure: ArrayLike, temperature: ArrayLike, gas: _Gas) -> FloatArray:
    """z-factor; below Ppr = 0.2 (low casing pressures) without a range warning.

    Dranchuk & Abou-Kassem's published range starts at Ppr = 0.2, but the equation tends
    smoothly to the ideal gas (z → 1) as the pressure falls, which is where a casinghead
    gas column often lies. Temperatures outside the range still warn.
    """
    ppc, tpc = _gas._pseudo_critical(*gas)
    ppr, tpr = as_array(pressure) / ppc, as_array(temperature) / tpc
    with collect() as said:
        z = np.asarray(_gas.z_factor_dranchuk_abou_kassem(ppr, tpr), dtype=float)
    low_pressure_only = bool(np.all((tpr > 1.0) & (tpr <= 3.0) & (ppr < 30.0)))
    for category, message in said:
        if not (low_pressure_only and issubclass(category, CorrelationRangeWarning)):
            report(message, category)
    return z


@overload
def gas_column_pressure(
    surface_pressure: float,
    height: float,
    gas_sg: float,
    *,
    surface_temperature: float,
    bottom_temperature: float,
    segments: int = ...,
    y_n2: float = ...,
    y_co2: float = ...,
    y_h2s: float = ...,
) -> float: ...
@overload
def gas_column_pressure(
    surface_pressure: ArrayLike,
    height: ArrayLike,
    gas_sg: ArrayLike,
    *,
    surface_temperature: ArrayLike,
    bottom_temperature: ArrayLike,
    segments: int = ...,
    y_n2: ArrayLike = ...,
    y_co2: ArrayLike = ...,
    y_h2s: ArrayLike = ...,
) -> FloatArray: ...
@renamed_arguments(since="0.6.0", removal="2.0", steps="segments")
def gas_column_pressure(
    surface_pressure: ArrayLike,
    height: ArrayLike,
    gas_sg: ArrayLike,
    *,
    surface_temperature: ArrayLike,
    bottom_temperature: ArrayLike,
    segments: int = 20,
    y_n2: ArrayLike = 0.0,
    y_co2: ArrayLike = 0.0,
    y_h2s: ArrayLike = 0.0,
) -> FloatOrArray:
    """Pressure at the bottom of a static gas column, Pa (absolute).

    Takacs (2015) Eq. 2.48 applied over ``segments`` equal depth steps, each with the
    z-factor at its average pressure and temperature (see the module description).

    Parameters
    ----------
    surface_pressure
        Absolute pressure at the top of the column, Pa.
    height
        Vertical height of the column, m (zero returns the surface pressure).
    gas_sg
        Gas specific gravity (air = 1).
    surface_temperature, bottom_temperature
        Temperatures at the top and the bottom of the column (linear in between), K.
    segments
        Number of depth steps (1 reproduces Takacs' one-step hand calculation).
    y_n2, y_co2, y_h2s
        Mole fractions of non-hydrocarbon components. ``gas_sg`` is the gravity of the
        gas with them: :func:`rodlift.pvt.gas.pseudo_critical_properties` has what is
        refused and what is reported.

    Returns
    -------
    float or ndarray
        Absolute pressure at the bottom of the column, Pa (an array when any argument
        is an array, broadcast together).

    Examples
    --------
    Takacs (2015) Example 2.10: 4,500 ft, 300 psia, gas gravity 0.7, 100 °F at the
    surface and 180 °F at the bottom (332.7 psia by hand, 332.5 psia in 450 ft steps
    with z-factors read off the Standing-Katz chart):

    >>> from rodlift import units
    >>> p = gas_column_pressure(
    ...     300 * units.PSI, 4500 * units.FT, 0.7,
    ...     surface_temperature=units.degf_to_k(100), bottom_temperature=units.degf_to_k(180),
    ...     segments=10,
    ... )
    >>> round(p / units.PSI, 1)
    332.6
    """
    segments = require_count("segments", segments)
    p0, h = as_array(surface_pressure, "surface_pressure"), as_array(height, "height")
    t0, t1 = (
        as_array(surface_temperature, "surface_temperature"),
        as_array(bottom_temperature, "bottom_temperature"),
    )
    check_pressure("surface_pressure", p0)
    check_temperature("surface_temperature", t0)
    check_temperature("bottom_temperature", t1)
    if np.any(~(h >= 0.0)):
        msg = "height must be non-negative"
        raise InvalidInputError(msg)
    gas = _checked_gas(gas_sg, y_n2, y_co2, y_h2s)
    return to_output(_gas_column(p0, h, gas, t0, t1, segments))


def _gas_column(
    p0: FloatArray, h: FloatArray, gas: _Gas, t0: FloatArray, t1: FloatArray, steps: int
) -> FloatArray:
    """:func:`gas_column_pressure` of inputs that have been checked."""
    sg = gas[0]
    a = _gas.AIR_MOLAR_MASS * sg * _G / _gas.R_GAS  # K/m
    dz = h / steps
    dt = (t1 - t0) / steps
    p = np.array(np.broadcast_to(p0, np.broadcast(p0, h, t0, t1, sg).shape), dtype=float)
    for k in range(steps):
        t_avg = t0 + (k + 0.5) * dt
        p2 = p.copy()
        for _ in range(50):  # pragma: no branch - converges in a few iterations
            z = _z(0.5 * (p + p2), t_avg, gas)
            new = p * np.exp(a * dz / (z * t_avg))
            done = bool(np.all(np.abs(new - p2) <= 1e-12 * np.abs(new)))
            p2 = new
            if done:
                break
        p = p2
    return p


@overload
def annulus_void_fraction(
    superficial_gas_velocity: float,
    *,
    liquid_density: float,
    gas_density: float,
    surface_tension: float,
    tubing_outer_diameter: float,
    casing_inner_diameter: float,
    superficial_liquid_velocity: float = ...,
) -> float: ...
@overload
def annulus_void_fraction(
    superficial_gas_velocity: ArrayLike,
    *,
    liquid_density: ArrayLike,
    gas_density: ArrayLike,
    surface_tension: ArrayLike,
    tubing_outer_diameter: ArrayLike,
    casing_inner_diameter: ArrayLike,
    superficial_liquid_velocity: ArrayLike = ...,
) -> FloatArray: ...
def annulus_void_fraction(
    superficial_gas_velocity: ArrayLike,
    *,
    liquid_density: ArrayLike,
    gas_density: ArrayLike,
    surface_tension: ArrayLike,
    tubing_outer_diameter: ArrayLike,
    casing_inner_diameter: ArrayLike,
    superficial_liquid_velocity: ArrayLike = 0.0,
) -> FloatOrArray:
    """Gas void fraction of gas rising through the liquid in a tubing-casing annulus.

    Hasan, Kabir & Rahman (1988), Eqs. 27 (bubbly flow), 28 (slug flow) and 29 (the
    bubbly/slug transition at a void fraction of 0.25); see the module description. The
    gradient correction factor of the liquid column is ``1 − f_g``.

    As published, the void fraction is not continuous at the transition: it drops from
    0.25 (bubbly) to the slug-flow value, by up to about 0.09. Through this drop, a
    higher pressure (less gas volume) can give a slightly lighter liquid column.

    Parameters
    ----------
    superficial_gas_velocity
        Gas volume rate at local conditions over the annulus area, m/s (≥ 0).
    liquid_density, gas_density
        Densities at local conditions, kg/m³.
    surface_tension
        Gas-liquid surface tension, N/m.
    tubing_outer_diameter, casing_inner_diameter
        Annulus diameters, m (``0 ≤ d_t < d_c``; ``d_t = 0`` is a circular pipe).
    superficial_liquid_velocity
        Liquid velocity in the annulus, m/s (0 for the stagnant column of a pumping
        well).

    Returns
    -------
    float or ndarray
        Gas void fraction ``f_g`` (gas volume over total volume in the annulus), as a
        fraction 0-1 (an array when any argument is an array, broadcast together).
    """
    vsg, vsl = (
        as_array(superficial_gas_velocity, "superficial_gas_velocity"),
        as_array(superficial_liquid_velocity, "superficial_liquid_velocity"),
    )
    rho_l, rho_g, sigma = (
        as_array(liquid_density, "liquid_density"),
        as_array(gas_density, "gas_density"),
        as_array(surface_tension, "surface_tension"),
    )
    dt, dc = (
        as_array(tubing_outer_diameter, "tubing_outer_diameter"),
        as_array(casing_inner_diameter, "casing_inner_diameter"),
    )
    if np.any(~(vsg >= 0.0)) or np.any(~(vsl >= 0.0)):
        msg = "superficial velocities must be non-negative"
        raise InvalidInputError(msg)
    if np.any(~(rho_l > rho_g)) or np.any(~(rho_g >= 0.0)) or np.any(~(sigma > 0.0)):
        msg = "need liquid_density > gas_density >= 0 and surface_tension > 0"
        raise InvalidInputError(msg)
    if np.any(~(dt >= 0.0)) or np.any(~(dc > dt)):
        msg = "need 0 <= tubing_outer_diameter < casing_inner_diameter"
        raise InvalidInputError(msg)
    ratio = dt / dc
    rise = (_G * sigma * (rho_l - rho_g) / rho_l**2) ** 0.25  # Harmathy group, m/s
    a_bubbly = 1.97 + 0.371 * ratio
    bubbly = vsg / (a_bubbly * (vsg + vsl) + 1.50 * rise)  # Eq. 27
    taylor = (0.30 + 0.22 * ratio) * np.sqrt(_G * (dc - dt) * (rho_l - rho_g) / rho_l)
    slug = vsg / ((1.182 + 0.9 * ratio) * (vsg + vsl) + taylor)  # Eq. 28
    transition = (0.25 * a_bubbly * vsl + 0.375 * rise) / (1.0 - 0.25 * a_bubbly)  # Eq. 29
    return to_output(np.where(vsg <= transition, bubbly, slug))


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True)
class AnnulusPressure(Result):
    """Result of :func:`pump_intake_pressure`. Absolute pressures, Pa.

    Attributes
    ----------
    intake_pressure
        Pressure in the annulus at the pump depth.
    fluid_level_pressure
        Pressure at the bottom of the gas column (the gas-liquid interface).
    gradient_correction
        Mean gradient correction factor of the liquid column, ``Δp_liquid/(ρ_L g h)``
        (1 for gas-free liquid; NaN without a liquid column).
    """

    _: KW_ONLY
    intake_pressure: float = field(metadata=of_kind("pressure"))
    fluid_level_pressure: float = field(metadata=of_kind("pressure"))
    gradient_correction: float = field(metadata=of_kind(None))


@renamed_arguments(since="0.6.0", removal="2.0", steps="segments")
def pump_intake_pressure(
    casing_pressure: float,
    fluid_level: float,
    pump_depth: float,
    *,
    gas_sg: float,
    liquid_density: float,
    surface_temperature: float,
    pump_temperature: float,
    annular_gas_rate: float = 0.0,
    tubing_outer_diameter: float | None = None,
    casing_inner_diameter: float | None = None,
    surface_tension: float = _DEFAULT_SURFACE_TENSION,
    segments: int = 50,
    y_n2: float = 0.0,
    y_co2: float = 0.0,
    y_h2s: float = 0.0,
) -> AnnulusPressure:
    """Pump intake pressure from the dynamic fluid level in the casing annulus.

    ``p_intake = p_c + Δp_gas + Δp_liquid`` (see the module description): the gas column
    from the surface to the fluid level by :func:`gas_column_pressure`, and the liquid
    column from the fluid level to the pump marched in ``segments`` steps (second-order
    Runge-Kutta) with the void fraction of :func:`annulus_void_fraction` when gas flows
    up the annulus. A fluid level at or below the pump gives the gas-column pressure at
    the pump depth.

    Parameters
    ----------
    casing_pressure
        Absolute casinghead pressure, Pa.
    fluid_level
        Depth of the gas-liquid interface (e.g. from an acoustic survey), m.
    pump_depth
        Depth of the pump intake, m.
    gas_sg
        Specific gravity of the annular gas (air = 1).
    liquid_density
        Density of the gas-free annular liquid, kg/m³.
    surface_temperature, pump_temperature
        Temperatures at the surface and at the pump, K (linear in between).
    annular_gas_rate
        Gas rate vented through the casinghead, standard m³/s (0: gas-free liquid).
    tubing_outer_diameter, casing_inner_diameter
        Annulus diameters, m (needed when ``annular_gas_rate > 0``).
    surface_tension
        Gas-liquid surface tension, N/m.
    segments
        Depth steps of each column.
    y_n2, y_co2, y_h2s
        Mole fractions of non-hydrocarbon components of the gas. ``gas_sg`` is the
        gravity of the gas with them: :func:`rodlift.pvt.gas.pseudo_critical_properties`
        has what is refused and what is reported.

    Returns
    -------
    AnnulusPressure
        Absolute pressures at the pump depth and at the fluid level, Pa, and the mean
        gradient correction factor of the liquid column (dimensionless).

    Raises
    ------
    InvalidInputError
        If a number is NaN or infinite; if ``casing_pressure`` or a temperature is not
        positive; if the depths, the density, the gas rate, the surface tension or the
        diameters are out of their ranges; or if the gas is not one that can be.

    Examples
    --------
    Takacs (2015) Example 4.23 (negligible gas): 30 psig at the casinghead, fluid level
    at 1,449 ft, pump at 4,329 ft, oil of specific gravity 0.82 (1,055 psig with a
    0.002 psi/ft gas gradient; a 0.7 gravity gas gives about 1.3 psi less):

    >>> from rodlift import units
    >>> r = pump_intake_pressure(
    ...     (30 + 14.696) * units.PSI, 1449 * units.FT, 4329 * units.FT,
    ...     gas_sg=0.7, liquid_density=0.82 * 999.0,
    ...     surface_temperature=units.degf_to_k(70), pump_temperature=units.degf_to_k(120),
    ... )
    >>> round(r.intake_pressure / units.PSI - 14.696)
    1054
    """
    # One well: a value that is not known has no place, and an absolute pressure and
    # temperature are positive.
    (
        casing_pressure, fluid_level, pump_depth, gas_sg, liquid_density,
        surface_temperature, pump_temperature, annular_gas_rate, surface_tension, y_n2,
        y_co2, y_h2s,
    ) = (
        require_number(name, value, positive=name in _POSITIVE_INTAKE_NUMBERS)
        for name, value in zip(
            _INTAKE_NUMBERS,
            (
                casing_pressure, fluid_level, pump_depth, gas_sg, liquid_density,
                surface_temperature, pump_temperature, annular_gas_rate, surface_tension,
                y_n2, y_co2, y_h2s,
            ),
            strict=True,
        )
    )  # fmt: skip
    tubing_outer_diameter, casing_inner_diameter = (
        None if diameter is None else require_number(name, diameter, finite=False)
        for name, diameter in (
            ("tubing_outer_diameter", tubing_outer_diameter),
            ("casing_inner_diameter", casing_inner_diameter),
        )
    )
    if fluid_level < 0.0 or pump_depth <= 0.0:
        msg = "need fluid_level >= 0 and pump_depth > 0"
        raise InvalidInputError(msg)
    if liquid_density <= 0.0 or annular_gas_rate < 0.0 or surface_tension <= 0.0:
        msg = "need liquid_density > 0, annular_gas_rate >= 0 and surface_tension > 0"
        raise InvalidInputError(msg)
    segments = require_count("segments", segments)
    check_pressure("casing_pressure", casing_pressure)
    check_temperature("surface_temperature", surface_temperature)
    check_temperature("pump_temperature", pump_temperature)
    d_t = d_c = area = math.nan
    if annular_gas_rate > 0.0:
        if tubing_outer_diameter is None or casing_inner_diameter is None:
            msg = "annular_gas_rate > 0 needs tubing_outer_diameter and casing_inner_diameter"
            raise InvalidInputError(msg)
        d_t, d_c = tubing_outer_diameter, casing_inner_diameter
        if not 0.0 <= d_t < d_c < math.inf:
            msg = "need 0 <= tubing_outer_diameter < casing_inner_diameter (finite)"
            raise InvalidInputError(msg)
        area = math.pi / 4.0 * (d_c**2 - d_t**2)

    def temperature(z: float) -> float:
        return surface_temperature + (pump_temperature - surface_temperature) * z / pump_depth

    gas = _checked_gas(gas_sg, y_n2, y_co2, y_h2s)
    level = min(fluid_level, pump_depth)
    p_level = float(
        _gas_column(
            as_array(casing_pressure, "casing_pressure"),
            as_array(level),
            gas,
            as_array(surface_temperature, "surface_temperature"),
            as_array(temperature(level)),
            max(1, math.ceil(segments * level / pump_depth)),
        )
    )
    height = pump_depth - level
    if height <= 0.0:
        return AnnulusPressure(
            intake_pressure=p_level, fluid_level_pressure=p_level, gradient_correction=math.nan
        )

    def gradient(z: float, p: float) -> float:
        if annular_gas_rate == 0.0:
            return liquid_density * _G
        t = temperature(z)
        zf = float(_z(p, t, gas))
        rho_g = float(_gas._gas_density(p, t, gas_sg, zf))
        vsg = annular_gas_rate * float(_gas._gas_fvf(p, t, zf)) / area
        fg = float(
            annulus_void_fraction(
                vsg,
                liquid_density=liquid_density,
                gas_density=min(rho_g, 0.999 * liquid_density),
                surface_tension=surface_tension,
                tubing_outer_diameter=d_t,
                casing_inner_diameter=d_c,
            )
        )
        return _G * (liquid_density * (1.0 - fg) + rho_g * fg)

    dz = height / segments
    z, p = level, p_level
    for _ in range(segments):
        k1 = gradient(z, p)
        k2 = gradient(z + 0.5 * dz, p + 0.5 * dz * k1)
        p += dz * k2
        z += dz
    return AnnulusPressure(
        intake_pressure=p,
        fluid_level_pressure=p_level,
        gradient_correction=(p - p_level) / (liquid_density * _G * height),
    )
