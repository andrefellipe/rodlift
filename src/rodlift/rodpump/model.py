"""Description of a sucker-rod pumping system: rods, tubing, pump and surface motion.

References
----------
.. [LaineColeJennings1989] Laine, R.E., Cole, D.G. and Jennings, J.W. (1989). "Harmonic
   polished rod motion." Paper SPE 19724, SPE Annual Technical Conference and
   Exhibition, San Antonio, Texas.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator, Mapping
from dataclasses import KW_ONLY, dataclass, field
from types import MappingProxyType
from typing import Any, Final, overload

import numpy as np

from rodlift._data import Input
from rodlift._deprecate import keyword_only_fields, renamed_field, warn_deprecated
from rodlift._kinds import of_kind
from rodlift._typing import ArrayLike, FloatArray, FloatOrArray, as_array
from rodlift._validate import (
    as_sections,
    number_field,
    require_finite,
    require_number,
    require_scale,
)
from rodlift.exceptions import InvalidInputError

__all__ = [
    "CONVENTIONAL_UNIT_AVERAGE",
    "Pump",
    "RodSection",
    "RodString",
    "SurfaceMotion",
    "Tubing",
]

_STEEL_E = 30.0e6 * 6894.757293168361  # 30e6 psi in Pa
_STEEL_RHO = 7850.0
_LONGEST_TRAVEL: Final = 1.0
"""The longest that a stress wave takes to travel a rod string, in pumping cycles.

A simulation and a diagnosis divide the rod string into cells that a stress wave crosses in
one step of time, so that the cells are as many as the steps that a wave takes along the
string. Up to this travel they are no more than the points of the cycle, or of the card;
beyond it nothing would bound them, nor the memory and the time that they take (issue
#435). A wave travels 1,500 m of steel rods in 0.04 of a cycle at 8 strokes/min, and
5,000 m in 0.32 of one at 20 strokes/min."""


@dataclass(frozen=True, slots=True, kw_only=True)
class RodSection(Input):
    """One section of a (tapered) rod string.

    Attributes
    ----------
    length
        Section length, m.
    diameter
        Rod body diameter, m.
    """

    length: float = field(metadata=of_kind("length"))
    diameter: float = field(metadata=of_kind("length"))

    def __post_init__(self) -> None:
        number_field(self, "length", "rod section length", positive=True, scaled=True)
        number_field(self, "diameter", "rod section diameter", positive=True, scaled=True)

    @property
    def area(self) -> float:
        """Cross-sectional area, m²."""
        return math.pi * self.diameter**2 / 4.0


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True)
class RodString(Input):
    """A rod string of one or more sections, listed from the **surface down** to the pump.

    Attributes
    ----------
    sections
        Rod sections, top (polished rod end) first: any number of them. A list is taken
        and kept as a tuple.
    polished_rod_diameter
        Polished-rod diameter, m (buoyancy correction at the wellhead).
    density
        Rod material density, kg/m³.
    elastic_modulus
        Young's modulus of the rod material, Pa.
    weight_factor
        Ratio of the actual rod weight to the weight of the rod bodies alone, to account
        for couplings and upset ends (default 1.0868: with the default steel density the
        weight per length is within 0.2 % of Takacs' (2015) API rod data, which add 9 %
        to the body weight of steel at 487.5 lb/ft³).
    """

    sections: tuple[RodSection, ...]
    _: KW_ONLY
    polished_rod_diameter: float = field(metadata=of_kind("length"))
    density: float = field(default=_STEEL_RHO, metadata=of_kind("density"))
    elastic_modulus: float = field(default=_STEEL_E, metadata=of_kind("stress"))
    weight_factor: float = field(default=1.0868, metadata=of_kind(None))

    def __post_init__(self) -> None:
        object.__setattr__(self, "sections", as_sections("sections", self.sections, RodSection))
        if not self.sections:
            msg = "a rod string needs at least one section"
            raise InvalidInputError(msg)
        number_field(self, "polished_rod_diameter", positive=True, scaled=True)
        number_field(self, "density", "rod density", positive=True, scaled=True)
        number_field(self, "elastic_modulus", "rod elastic_modulus", positive=True, scaled=True)
        number_field(self, "weight_factor", positive=True, scaled=True)

    @property
    def length(self) -> float:
        """Total length (pump setting depth), m."""
        return sum(s.length for s in self.sections)

    @property
    def sound_speed(self) -> float:
        """Speed of stress waves in the rod material, m/s."""
        return math.sqrt(self.elastic_modulus / self.density)


def _check_travel(rods: RodString, period: float, whose: str) -> None:
    """Refuse the rod string that a stress wave does not travel in one cycle of ``period``.

    ``whose`` says whose cycle it is, for the message: the pump, or the card.
    """
    if rods.length <= _LONGEST_TRAVEL * rods.sound_speed * period:
        return
    travel = rods.length / rods.sound_speed
    msg = (
        f"a stress wave takes {travel:.4g} s to travel this rod string ({rods.length:.4g} m), "
        f"which is more than the cycle of {whose} ({period:.4g} s at {60.0 / period:.4g} "
        "strokes/min), and the calculation takes a rod string that a wave travels within a "
        "cycle: check the lengths of its sections and the pumping speed, with their units"
    )
    raise InvalidInputError(msg)


@dataclass(frozen=True, slots=True, kw_only=True)
class Tubing(Input):
    """Production tubing.

    Attributes
    ----------
    inner_diameter, outer_diameter
        Tubing diameters, m.
    anchored
        Whether the tubing is anchored at the pump (no tubing stretch).
    elastic_modulus
        Young's modulus of the tubing material, Pa.
    """

    inner_diameter: float = field(metadata=of_kind("length"))
    outer_diameter: float = field(metadata=of_kind("length"))
    anchored: bool = True
    elastic_modulus: float = field(default=_STEEL_E, metadata=of_kind("stress"))

    def __post_init__(self) -> None:
        number_field(self, "inner_diameter", "tubing inner_diameter", finite=False)
        number_field(self, "outer_diameter", "tubing outer_diameter", finite=False)
        if not 0 < self.inner_diameter < self.outer_diameter < math.inf:
            msg = "tubing needs 0 < inner_diameter < outer_diameter (finite)"
            raise InvalidInputError(msg)
        number_field(self, "inner_diameter", "tubing inner_diameter", scaled=True)
        number_field(self, "outer_diameter", "tubing outer_diameter", scaled=True)
        number_field(self, "elastic_modulus", "tubing elastic_modulus", positive=True, scaled=True)

    @property
    def flow_area(self) -> float:
        """Inside area, m²."""
        return math.pi * self.inner_diameter**2 / 4.0

    @property
    def steel_area(self) -> float:
        """Metal cross-sectional area, m²."""
        return math.pi * (self.outer_diameter**2 - self.inner_diameter**2) / 4.0


@dataclass(frozen=True, slots=True, kw_only=True)
class Pump(Input):
    """Downhole (insert or tubing) pump.

    Attributes
    ----------
    plunger_diameter
        Plunger diameter, m.
    dead_space
        Distance between the travelling and standing valves with the polished rod at the
        bottom of its stroke and the rod string at rest, m: the pump as it is spaced,
        with the unit stopped and no fluid load on the rods. In operation the plunger
        travels below that position, because the inertia of the rods stretches them at
        the bottom of the stroke (the overtravel: millimetres in a shallow, slow well,
        tens of centimetres in a deep, fast one), so the valves come closer than this:
        ``min_valve_spacing`` of the simulation result gives the distance left, and the
        status ``"pump_tagging"`` says that there is none (``min_valve_spacing`` is then
        negative: the spacing that the pump lacks). The fluid left between the valves at
        the discharge pressure expands on the upstroke before the pump takes in more:
        with free gas in the pump, the larger the dead space, the shorter the effective
        stroke, until neither valve opens (a gas lock).
    gas_separation_efficiency
        Fraction of the free gas at the pump intake that is separated and vented
        up the casing (0-1).
    """

    plunger_diameter: float = field(metadata=of_kind("length"))
    dead_space: float = field(metadata=of_kind("length"))
    gas_separation_efficiency: float = field(default=0.0, metadata=of_kind("fraction"))

    def __post_init__(self) -> None:
        number_field(self, "plunger_diameter", positive=True, scaled=True)
        number_field(self, "dead_space", positive=True, scaled=True)
        number_field(self, "gas_separation_efficiency", finite=False)
        if not 0.0 <= self.gas_separation_efficiency <= 1.0:
            msg = "gas_separation_efficiency must be in [0, 1]"
            raise InvalidInputError(msg)

    @property
    def area(self) -> float:
        """Plunger area, m²."""
        return math.pi * self.plunger_diameter**2 / 4.0


# Fourier coefficients of the normalised polished-rod velocity of a conventional
# crank-balanced pumping unit (6 harmonics).
_CONV_A = (0.0078489, 0.012368, -0.017086, -0.002505, -0.000555, -0.000123)
_CONV_B = (0.4973054, 0.0630766, 0.0071585, 0.0014288, -0.000832, -0.000070)
_CONV_C0 = 0.5314016

_COEFFICIENT_NAMES: Final[Mapping[str, str]] = MappingProxyType(
    {"a": "cosine_coefficients", "b": "sine_coefficients", "c0": "position_offset"}
)
"""Names of the coefficients of :class:`SurfaceMotion` up to 0.5.0, and their names now."""


class _Coefficients(Mapping[str, Any]):
    """A set of coefficients under the field names of :class:`SurfaceMotion`.

    A key of 0.5.0 (``"a"``, ``"b"``, ``"c0"``) is still found, with a warning; the
    keys listed are the current ones, so that ``SurfaceMotion(**coefficients)`` is silent.
    """

    def __init__(self, values: Mapping[str, Any]) -> None:
        self._values = MappingProxyType(dict(values))

    def __getitem__(self, key: str) -> Any:
        if key in _COEFFICIENT_NAMES:
            new = _COEFFICIENT_NAMES[key]
            warn_deprecated(
                f"the key {key!r} of the coefficients", f"use {new!r}", since="0.6.0", removal="2.0"
            )
            return self._values[new]
        return self._values[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)

    def __repr__(self) -> str:
        return repr(dict(self._values))


CONVENTIONAL_UNIT_AVERAGE: Final[Mapping[str, Any]] = _Coefficients(
    {
        "cosine_coefficients": _CONV_A,
        "sine_coefficients": _CONV_B,
        "position_offset": _CONV_C0,
    }
)
"""Default Fourier coefficients of :class:`SurfaceMotion`, under its field names: the
average set for conventional (Class I) pumping units of Laine, Cole & Jennings
[LaineColeJennings1989]_ (summary table of average Fourier coefficients)."""


@dataclass(frozen=True, slots=True, kw_only=True)
class SurfaceMotion(Input):
    """Polished-rod motion described by a Fourier series in the crank angle θ.

    Normalised velocity ``T(θ) = Σ aₙ cos nθ + bₙ sin nθ``; polished-rod velocity
    ``v = ω S T(θ)`` and position ``x = S [c₀ − Σ ((bₙ/n) cos nθ − (aₙ/n) sin nθ)]``,
    with stroke length ``S`` and angular speed ``ω = 2π N/60``; θ = 0 at the bottom of
    the stroke. This is the form of Laine, Cole & Jennings [LaineColeJennings1989]_ for
    Class I units turning in the standard direction.

    The default coefficients (:data:`CONVENTIONAL_UNIT_AVERAGE`) are those authors'
    six-term average over conventional units; they approximate a given unit's motion
    within 0.092 of the stroke at worst (0.026 on average), and the authors recommend
    average coefficients for preliminary work and unit-specific ones for final design.
    With them the simulator reproduces Takacs' (2015) conventional-unit Examples 4.5,
    4.6 and 4.12. :meth:`harmonic` gives simple harmonic motion.

    Attributes
    ----------
    stroke_length
        Polished-rod stroke, m.
    strokes_per_minute
        Pumping speed, strokes per minute.
    cosine_coefficients, sine_coefficients
        Fourier coefficients ``aₙ`` and ``bₙ`` of the normalised velocity, dimensionless
        (equal length).
    position_offset
        The offset ``c₀`` of the position, as a fraction of the stroke, that puts the
        bottom of the stroke at zero.

    Examples
    --------
    A 2.5 m stroke at 8 strokes/min with the default (average conventional-unit)
    coefficients: position (m) half a turn after the bottom of the stroke and velocity
    (m/s, upward positive) a quarter of a turn after it.

    >>> import math
    >>> motion = SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0)
    >>> round(motion.position(math.pi), 2)
    2.5
    >>> round(motion.velocity(math.pi / 2), 2)
    0.99
    >>> motion.period  # s
    7.5
    """

    stroke_length: float = field(metadata=of_kind("length"))
    strokes_per_minute: float = field(metadata=of_kind("pumping_speed"))
    cosine_coefficients: tuple[float, ...] = field(default=_CONV_A, metadata=of_kind(None))
    sine_coefficients: tuple[float, ...] = field(default=_CONV_B, metadata=of_kind(None))
    position_offset: float = field(default=_CONV_C0, metadata=of_kind(None))

    def __post_init__(self) -> None:
        number_field(self, "stroke_length", positive=True, scaled=True)
        number_field(self, "strokes_per_minute", positive=True, scaled=True)
        for name in ("cosine_coefficients", "sine_coefficients"):
            numbers = tuple(require_number(name, c, finite=False) for c in getattr(self, name))
            object.__setattr__(self, name, numbers)
        number_field(self, "position_offset", finite=False)
        coefficients = (*self.cosine_coefficients, *self.sine_coefficients, self.position_offset)
        if not all(math.isfinite(c) for c in coefficients):
            msg = "Fourier coefficients must be finite"
            raise InvalidInputError(msg)
        for c in coefficients:
            require_scale("a Fourier coefficient", abs(c), zero=True)
        if len(self.cosine_coefficients) != len(self.sine_coefficients):
            msg = "Fourier coefficient lists must have equal length"
            raise InvalidInputError(msg)

    @classmethod
    def harmonic(cls, *, stroke_length: float, strokes_per_minute: float) -> SurfaceMotion:
        """Simple harmonic polished-rod motion, ``x = S (1 − cos θ)/2``.

        Parameters
        ----------
        stroke_length
            Polished-rod stroke ``S``, m.
        strokes_per_minute
            Pumping speed, strokes per minute.

        Returns
        -------
        SurfaceMotion
            Motion with the single harmonic ``a₁ = 0``, ``b₁ = 0.5`` and the offset ``c₀ = 0.5``.

        Examples
        --------
        Mid-stroke position (m) and peak velocity ``ω S/2`` (m/s) a quarter of a turn
        after the bottom of the stroke:

        >>> import math
        >>> motion = SurfaceMotion.harmonic(stroke_length=2.5, strokes_per_minute=8.0)
        >>> round(motion.position(math.pi / 2), 2)
        1.25
        >>> round(motion.velocity(math.pi / 2), 2)
        1.05
        """
        return cls(
            stroke_length=stroke_length,
            strokes_per_minute=strokes_per_minute,
            cosine_coefficients=(0.0,),
            sine_coefficients=(0.5,),
            position_offset=0.5,
        )

    @property
    def period(self) -> float:
        """Duration of one pumping cycle, s."""
        return 60.0 / self.strokes_per_minute

    @property
    def angular_speed(self) -> float:
        """Crank angular speed, rad/s."""
        return 2.0 * math.pi / self.period

    def _series(self, theta: ArrayLike, *, integral: bool) -> FloatOrArray:
        """``T(θ)``, or its integral term ``Σ (bₙ/n) cos nθ − (aₙ/n) sin nθ``.

        Scalars are evaluated with ``math``, arrays element by element with NumPy. A crank
        angle is finite: at NaN or infinity the motion has no position.
        """
        x = as_array(theta, "theta")
        require_finite("theta", float(x) if x.ndim == 0 else x)
        t: Any = float(x) if x.ndim == 0 else x
        cos: Callable[[Any], Any] = math.cos if x.ndim == 0 else np.cos
        sin: Callable[[Any], Any] = math.sin if x.ndim == 0 else np.sin
        terms = enumerate(
            zip(self.cosine_coefficients, self.sine_coefficients, strict=True), start=1
        )
        if integral:
            total = sum(bn / n * cos(n * t) - an / n * sin(n * t) for n, (an, bn) in terms)
        else:
            total = sum(an * cos(n * t) + bn * sin(n * t) for n, (an, bn) in terms)
        if x.ndim == 0:
            return float(total)
        return np.broadcast_to(total, x.shape).astype(np.float64)

    @overload
    def normalised_velocity(self, theta: float) -> float: ...
    @overload
    def normalised_velocity(self, theta: ArrayLike) -> FloatArray: ...
    def normalised_velocity(self, theta: ArrayLike) -> FloatOrArray:
        """``T(θ)`` (scalar or array ``theta``).

        Parameters
        ----------
        theta
            Crank angle from the bottom of the stroke, rad (scalar or array).

        Returns
        -------
        float or ndarray
            Normalised velocity ``T = v/(ω S)``, dimensionless: the derivative of the
            position with respect to the crank angle per unit stroke (upward positive).
        """
        return self._series(theta, integral=False)

    @overload
    def velocity(self, theta: float) -> float: ...
    @overload
    def velocity(self, theta: ArrayLike) -> FloatArray: ...
    def velocity(self, theta: ArrayLike) -> FloatOrArray:
        """Polished-rod velocity at crank angle ``theta``, m/s (upward positive).

        ``theta`` (rad from the bottom of the stroke) may be a scalar or an array.

        Parameters
        ----------
        theta
            Crank angle from the bottom of the stroke, rad (scalar or array).

        Returns
        -------
        float or ndarray
            Polished-rod velocity ``ω S T(θ)``, m/s (upward positive).
        """
        return self.angular_speed * self.stroke_length * self.normalised_velocity(theta)

    @overload
    def position(self, theta: float) -> float: ...
    @overload
    def position(self, theta: ArrayLike) -> FloatArray: ...
    def position(self, theta: ArrayLike) -> FloatOrArray:
        """Polished-rod position above the bottom of the stroke, m (scalar or array θ).

        Parameters
        ----------
        theta
            Crank angle from the bottom of the stroke, rad (scalar or array).

        Returns
        -------
        float or ndarray
            Height of the polished rod above the bottom of the stroke, m (upward
            positive; 0 at ``theta = 0`` when ``position_offset`` is chosen accordingly).
        """
        return self.stroke_length * (self.position_offset - self._series(theta, integral=True))


renamed_field(SurfaceMotion, "a", "cosine_coefficients", since="0.6.0", removal="2.0")
renamed_field(SurfaceMotion, "b", "sine_coefficients", since="0.6.0", removal="2.0")
renamed_field(SurfaceMotion, "c0", "position_offset", since="0.6.0", removal="2.0")
