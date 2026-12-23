"""Exact kinematics of beam pumping units (four-bar linkage).

Polished-rod position, velocity, acceleration and torque factor of a beam pumping unit
from its dimensions, after the recommended practice of API Spec 11E [API11E]_,
Appendices B-D (as reproduced by Takacs [Takacs2015]_, §3.7.5), with velocities and
accelerations after Svinos [Svinos1983]_. The crank turns at constant speed.

Dimensions follow API Spec 11E (SI here, metres):

* ``a`` (A): saddle bearing to the polished-rod centreline (horsehead radius);
* ``c`` (C): saddle bearing to the equalizer bearing;
* ``p`` (P): effective pitman length;
* ``r`` (R): crank radius (to the crank-pin hole used);
* ``k`` (K): crankshaft centre to saddle bearing, ``sqrt(I² + (H − G)²)``;
* ``i`` (I): horizontal distance between the saddle bearing and the crankshaft.

Geometries:

* ``"class_i"``: rear-mounted Class I lever (conventional units, and phased-crank units
  of the same linkage, whose crank phase affects only the counterbalance torque);
* ``"class_iii"``: front-mounted Class III lever with crank counterbalance (phased-crank
  units);
* ``"air_balanced"``: front-mounted Class III lever with air counterbalance.

The crank angle θ of API Spec 11E is measured, viewed with the wellhead to the right,
clockwise from 12 o'clock for Class I, counter-clockwise from 6 o'clock for Class III
and clockwise from 6 o'clock for air-balanced units; that is also the rotation
direction assumed, unless ``reverse_rotation`` (allowed for Class I and air-balanced
units only). The motion interface used by :func:`rodlift.rodpump.simulate` measures the
crank angle from the bottom of the stroke in the direction of rotation instead
(:meth:`PumpingUnit.api_crank_angle` converts).

References
----------
.. [API11E] American Petroleum Institute (1994). *Specification for Pumping Units*,
   API Spec 11E, 17th ed., Appendices B-D.
.. [Svinos1983] Svinos, J.G. (1983). "Exact kinematic analysis of pumping units." Paper
   SPE 12201, SPE Annual Technical Conference and Exhibition, San Francisco.
.. [Takacs2015] Takacs, G. (2015). *Sucker-Rod Pumping Handbook*. Gulf Professional
   Publishing, Waltham, MA.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, NamedTuple, Protocol, TypeAlias, overload

import numpy as np

from rodlift._data import Input
from rodlift._echo import short
from rodlift._kinds import of_kind
from rodlift._typing import ArrayLike, FloatArray, FloatOrArray, as_array
from rodlift._validate import number_field, require_finite
from rodlift.exceptions import InvalidInputError

__all__ = ["PolishedRodMotion", "PumpingUnit", "UnitGeometry"]

UnitGeometry: TypeAlias = Literal["class_i", "class_iii", "air_balanced"]
"""Linkage geometry of a beam pumping unit (see the module description)."""

_TWO_PI = 2.0 * math.pi


class _Ops(NamedTuple):
    """Elementary functions of one backend: ``math`` for scalars, NumPy for arrays.

    The linkage formulas are written once against this interface, so scalar results are
    those of the ``math`` module and arrays are evaluated element by element in NumPy.
    """

    sqrt: Callable[[Any], Any]
    sin: Callable[[Any], Any]
    cos: Callable[[Any], Any]
    tan: Callable[[Any], Any]
    asin: Callable[[Any], Any]
    acos: Callable[[Any], Any]
    clip_unit: Callable[[Any], Any]  # clip to [-1, 1]
    sign: Callable[[Any], Any]  # 1 where > 0, -1 elsewhere


_MATH = _Ops(
    math.sqrt,
    math.sin,
    math.cos,
    math.tan,
    math.asin,
    math.acos,
    lambda v: max(-1.0, min(1.0, v)),
    lambda v: 1.0 if v > 0.0 else -1.0,
)
_NUMPY = _Ops(
    np.sqrt,
    np.sin,
    np.cos,
    np.tan,
    np.arcsin,
    np.arccos,
    lambda v: np.clip(v, -1.0, 1.0),
    lambda v: np.where(v > 0.0, 1.0, -1.0),
)


class PolishedRodMotion(Protocol):
    """What :func:`rodlift.rodpump.simulate` needs from a polished-rod motion.

    ``theta`` is the crank angle, rad, measured in the direction of rotation from the
    bottom of the stroke; positions are metres above the bottom of the stroke and
    velocities m/s, upward positive.
    """

    @property
    def stroke_length(self) -> float:
        """Polished-rod stroke, m."""
        ...

    @property
    def strokes_per_minute(self) -> float:
        """Pumping speed, strokes per minute."""
        ...

    @property
    def period(self) -> float:
        """Duration of one pumping cycle, s."""
        ...

    def position(self, theta: float) -> float:
        """Polished-rod position above the bottom of the stroke, m.

        Parameters
        ----------
        theta
            Crank angle from the bottom of the stroke in the direction of rotation, rad.

        Returns
        -------
        float
            Height of the polished rod above the bottom of the stroke, m (0 at
            ``theta = 0``, upward positive).
        """
        ...

    def velocity(self, theta: float) -> float:
        """Polished-rod velocity, m/s (upward positive).

        Parameters
        ----------
        theta
            Crank angle from the bottom of the stroke in the direction of rotation, rad.

        Returns
        -------
        float
            Polished-rod velocity, m/s (upward positive).
        """
        ...


@dataclass(frozen=True, slots=True, kw_only=True)
class PumpingUnit(Input):
    """A beam pumping unit described by its linkage dimensions (API Spec 11E).

    Attributes
    ----------
    geometry
        ``"class_i"``, ``"class_iii"`` or ``"air_balanced"`` (see the module description).
    a, c, p, r, k, i
        API Spec 11E dimensions A, C, P, R, K and I, m.
    strokes_per_minute
        Pumping speed (constant crank speed), strokes per minute.
    reverse_rotation
        Turn opposite to the API reference direction (Class I and air-balanced units
        only; Class III units must turn in the reference direction).

    Examples
    --------
    A conventional (Class I) C-228D-213-86 unit on its longest stroke, at 8 strokes/min
    (dimensions in inches, converted to metres):

    >>> import math
    >>> inch = 0.0254
    >>> unit = PumpingUnit(
    ...     geometry="class_i",
    ...     a=111 * inch, c=96.05 * inch, p=114 * inch, r=37 * inch, k=151.34 * inch,
    ...     i=96 * inch, strokes_per_minute=8.0,
    ... )
    >>> round(unit.stroke_length, 2), round(unit.stroke_length / inch, 1)  # m, in
    (2.24, 88.3)

    A quarter of a turn after the bottom of the stroke: position (m), torque factor (m)
    and velocity (m/s, upward positive):

    >>> round(unit.position(math.pi / 2), 2)
    1.32
    >>> round(unit.torque_factor(math.pi / 2), 2)
    1.04
    >>> round(unit.velocity(math.pi / 2), 2)
    0.87

    The upstroke takes a little more than half a turn of the crank (rad):

    >>> round(unit.upstroke_angle, 2)
    3.22
    """

    geometry: UnitGeometry
    a: float = field(metadata=of_kind("length"))
    c: float = field(metadata=of_kind("length"))
    p: float = field(metadata=of_kind("length"))
    r: float = field(metadata=of_kind("length"))
    k: float = field(metadata=of_kind("length"))
    i: float = field(metadata=of_kind("length"))
    strokes_per_minute: float = field(metadata=of_kind("pumping_speed"))
    reverse_rotation: bool = False

    def __post_init__(self) -> None:
        name: str = self.geometry
        if name not in ("class_i", "class_iii", "air_balanced"):
            msg = f"unknown geometry {short(name)}; valid: class_i, class_iii, air_balanced"
            raise InvalidInputError(msg)
        for label in ("a", "c", "p", "r", "k", "i", "strokes_per_minute"):
            number_field(self, label, positive=True, scaled=True)
        if self.i >= self.k:
            msg = "the horizontal offset i must be smaller than k"
            raise InvalidInputError(msg)
        # The crank turns fully only if the pitman-beam pair can span every distance
        # between the crank pin and the saddle bearing (k - r to k + r).
        c, p, r, k = self.c, self.p, self.r, self.k
        if not (r < k and abs(c - p) < k - r and k + r < c + p):
            msg = "these dimensions do not form a linkage in which the crank turns fully"
            raise InvalidInputError(msg)
        if self.reverse_rotation and self.geometry == "class_iii":
            msg = "Class III units with crank counterbalance turn in one direction only"
            raise InvalidInputError(msg)

    # ------------------------------------------------------------------ #
    # API Spec 11E closed forms (crank angle in the API reference direction)
    # ------------------------------------------------------------------ #
    @property
    def _phi(self) -> float:
        """Angle between the θ = 0 direction and K (B-2, C-2, D-2), rad."""
        base = math.asin(self.i / self.k)
        if self.geometry == "class_i":
            return base
        if self.geometry == "class_iii":
            return base + math.pi
        return math.pi - base

    def _psi_bottom_top(self) -> tuple[float, float]:
        c, k, p, r = self.c, self.k, self.p, self.r
        long_ = math.acos((c * c + k * k - (p + r) ** 2) / (2.0 * c * k))
        short = math.acos((c * c + k * k - (p - r) ** 2) / (2.0 * c * k))
        # Class I: bottom with the pitman and crank in line (P + R); Class III: P - R.
        return (long_, short) if self.geometry == "class_i" else (short, long_)

    def _linkage(self, theta_api: Any, ops: _Ops = _MATH) -> tuple[Any, Any]:
        """Beam angle ψ and torque factor TF (m) at an API crank angle (rad)."""
        a, c, p, r, k = self.a, self.c, self.p, self.r, self.k
        x = (theta_api - self._phi) % _TWO_PI
        cos_x, sin_x = ops.cos(x), ops.sin(x)
        j = ops.sqrt(k * k + r * r - 2.0 * k * r * cos_x)
        beta = ops.acos((c * c + p * p - k * k - r * r + 2.0 * k * r * cos_x) / (2.0 * c * p))
        chi = ops.acos((c * c + j * j - p * p) / (2.0 * c * j))
        rho = ops.asin(ops.clip_unit(r * sin_x / j))
        if self.geometry == "class_i":
            psi = chi - rho
            alpha = beta + psi - x
        elif self.geometry == "class_iii":
            psi = chi - rho
            alpha = x - psi - beta
        else:
            psi = chi + rho
            alpha = beta + psi + x
        return psi, a * r / c * ops.sin(alpha) / ops.sin(beta)

    def _api_angles(self) -> tuple[float, float]:
        """API crank angles at the bottom and the top of the stroke (Takacs Table 3.21)."""
        c, k, p, r = self.c, self.k, self.p, self.r

        def eps(arm: float) -> float:
            # Angle at the crankshaft in the triangle (K, C, arm).
            return math.acos((k * k + arm * arm - c * c) / (2.0 * k * arm))

        phi = self._phi
        if self.geometry == "class_i":
            bottom, top = phi - eps(p + r), phi + math.pi - eps(p - r)
        elif self.geometry == "class_iii":
            bottom, top = phi + math.pi - eps(p - r), phi - eps(p + r)
        else:
            bottom, top = phi - math.pi + eps(p - r), phi + eps(p + r)
        return bottom % _TWO_PI, top % _TWO_PI

    # ------------------------------------------------------------------ #
    # Public interface
    # ------------------------------------------------------------------ #
    @property
    def stroke_length(self) -> float:
        """Polished-rod stroke ``A |ψ_b − ψ_t|``, m."""
        psi_b, psi_t = self._psi_bottom_top()
        return self.a * abs(psi_b - psi_t)

    @property
    def period(self) -> float:
        """Duration of one pumping cycle, s."""
        return 60.0 / self.strokes_per_minute

    @property
    def angular_speed(self) -> float:
        """Crank angular speed, rad/s."""
        return _TWO_PI / self.period

    @property
    def bottom_crank_angle(self) -> float:
        """API crank angle at the bottom of the stroke (start of the upstroke), rad."""
        return self._api_angles()[0]

    @property
    def top_crank_angle(self) -> float:
        """API crank angle at the top of the stroke (start of the downstroke), rad."""
        return self._api_angles()[1]

    @property
    def upstroke_angle(self) -> float:
        """Crank rotation during the upstroke, rad (π for simple harmonic motion)."""
        bottom, top = self._api_angles()
        span = (top - bottom) % _TWO_PI
        return _TWO_PI - span if self.reverse_rotation else span

    def _evaluate(self, method: Callable[[Any, _Ops], Any], theta: ArrayLike) -> FloatOrArray:
        """Apply ``method`` with the ``math`` backend to scalars, with NumPy to arrays.

        A crank angle is finite: at NaN or infinity the linkage has no position.
        """
        x = as_array(theta, "theta")
        require_finite("theta", float(x) if x.ndim == 0 else x)
        if x.ndim == 0:
            return float(method(float(x), _MATH))
        return np.asarray(method(x, _NUMPY), dtype=np.float64)

    def _api_crank_angle(self, theta: Any, _ops: _Ops = _MATH) -> Any:
        sign = -1.0 if self.reverse_rotation else 1.0
        return (self.bottom_crank_angle + sign * theta) % _TWO_PI

    @overload
    def api_crank_angle(self, theta: float) -> float: ...
    @overload
    def api_crank_angle(self, theta: ArrayLike) -> FloatArray: ...
    def api_crank_angle(self, theta: ArrayLike) -> FloatOrArray:
        """API Spec 11E crank angle (rad) of the motion angle ``theta`` (rad from bottom).

        Parameters
        ----------
        theta
            Crank angle from the bottom of the stroke in the direction of rotation, rad
            (scalar or array).

        Returns
        -------
        float or ndarray
            Crank angle in the API Spec 11E convention of the unit's geometry (see the
            module description), rad, in [0, 2π).
        """
        return self._evaluate(self._api_crank_angle, theta)

    def _position(self, theta: Any, ops: _Ops) -> Any:
        psi, _ = self._linkage(self._api_crank_angle(theta), ops)
        psi_b, _ = self._psi_bottom_top()
        lever = 1.0 if self.geometry == "class_i" else -1.0
        return self.a * lever * (psi_b - psi)

    @overload
    def position(self, theta: float) -> float: ...
    @overload
    def position(self, theta: ArrayLike) -> FloatArray: ...
    def position(self, theta: ArrayLike) -> FloatOrArray:
        """Polished-rod position above the bottom of the stroke, m.

        ``theta`` (rad from the bottom of the stroke) may be a scalar or an array.

        Parameters
        ----------
        theta
            Crank angle from the bottom of the stroke in the direction of rotation, rad
            (scalar or array).

        Returns
        -------
        float or ndarray
            Height of the polished rod above the bottom of the stroke, m (0 at
            ``theta = 0``, upward positive).
        """
        return self._evaluate(self._position, theta)

    def _torque_factor(self, theta: Any, ops: _Ops) -> Any:
        _, tf = self._linkage(self._api_crank_angle(theta), ops)
        return -tf if self.reverse_rotation else tf

    @overload
    def torque_factor(self, theta: float) -> float: ...
    @overload
    def torque_factor(self, theta: ArrayLike) -> FloatArray: ...
    def torque_factor(self, theta: ArrayLike) -> FloatOrArray:
        """Torque factor ``(A R/C) sin α / sin β`` (API Spec 11E Eq. B-1), m.

        Torque on the crankshaft per unit polished-rod load; equal to the derivative of
        the polished-rod position with respect to the crank angle in the direction of
        rotation, so positive on the upstroke. ``theta`` may be a scalar or an array.

        Parameters
        ----------
        theta
            Crank angle from the bottom of the stroke in the direction of rotation, rad
            (scalar or array).

        Returns
        -------
        float or ndarray
            Torque factor, m (N·m of crankshaft torque per N of polished-rod load);
            positive on the upstroke, negative on the downstroke.
        """
        return self._evaluate(self._torque_factor, theta)

    @overload
    def velocity(self, theta: float) -> float: ...
    @overload
    def velocity(self, theta: ArrayLike) -> FloatArray: ...
    def velocity(self, theta: ArrayLike) -> FloatOrArray:
        """Polished-rod velocity ``TF ω``, m/s (upward positive); scalar or array ``theta``.

        Parameters
        ----------
        theta
            Crank angle from the bottom of the stroke in the direction of rotation, rad
            (scalar or array).

        Returns
        -------
        float or ndarray
            Polished-rod velocity at the unit's constant crank speed, m/s (upward
            positive).
        """
        return self.torque_factor(theta) * self.angular_speed

    def _acceleration(self, theta: Any, ops: _Ops) -> Any:
        # Where the crank and pitman align (a dead point) the last term of Svinos'
        # Eq. 23 is 0/0 with a finite limit: evaluate symmetrically just beside it.
        h = 1e-6
        if ops is _MATH:
            acc, s23 = self._acceleration_terms(theta, ops)
            if abs(s23) < 1e-9:
                return 0.5 * (
                    self._acceleration_terms(theta + h, ops)[0]
                    + self._acceleration_terms(theta - h, ops)[0]
                )
            return acc
        with np.errstate(divide="ignore", invalid="ignore"):
            acc, s23 = self._acceleration_terms(theta, ops)
        dead = np.abs(s23) < 1e-9
        if np.any(dead):
            td = np.broadcast_to(theta, np.shape(acc))[dead]
            acc = np.array(acc, dtype=np.float64)
            acc[dead] = 0.5 * (
                self._acceleration_terms(td + h, ops)[0] + self._acceleration_terms(td - h, ops)[0]
            )
        return acc

    def _acceleration_terms(self, theta: Any, ops: _Ops) -> tuple[Any, Any]:
        """Svinos' acceleration and ``sin(t2 − t3)`` (zero at a dead point)."""
        a, c, p, r, k = self.a, self.c, self.p, self.r, self.k
        theta_api = self._api_crank_angle(theta)
        offset = math.asin(self.i / k)
        omega = self.angular_speed
        if self.geometry == "class_i":
            t2, t2d, lever = _TWO_PI - theta_api + offset, -omega, 1.0
        elif self.geometry == "class_iii":
            t2, t2d, lever = math.pi - theta_api + offset, -omega, -1.0
        else:
            t2, t2d, lever = math.pi + theta_api + offset, omega, -1.0
        t2 %= _TWO_PI
        span = ops.sqrt(k * k + r * r - 2.0 * k * r * ops.cos(t2))
        sign = ops.sign(ops.sin(t2))
        cos_b = (span * span + k * k - r * r) / (2.0 * k * span)
        beta = sign * ops.acos(ops.clip_unit(cos_b))
        t3 = ops.acos((p * p + span * span - c * c) / (2.0 * p * span)) - beta
        t4 = ops.acos((p * p - c * c - span * span) / (2.0 * c * span)) - beta
        t3d = r * t2d / p * ops.sin(t4 - t2) / ops.sin(t3 - t4)
        t4d = r * t2d / c * ops.sin(t3 - t2) / ops.sin(t3 - t4)
        s23 = ops.sin(t2 - t3)
        if ops is _MATH and abs(s23) < 1e-9:
            return math.nan, s23
        # Svinos Eq. 23 with a constant crank speed (no angular acceleration term).
        t4dd = t4d * (-(t3d - t4d) / ops.tan(t3 - t4) + (t2d - t3d) / ops.tan(t2 - t3))
        # Reversing the rotation mirrors the position curve: same second derivative.
        return lever * a * t4dd, s23

    @overload
    def acceleration(self, theta: float) -> float: ...
    @overload
    def acceleration(self, theta: ArrayLike) -> FloatArray: ...
    def acceleration(self, theta: ArrayLike) -> FloatOrArray:
        """Polished-rod acceleration at constant crank speed (Svinos), m/s² (upward +).

        The vector-loop equations of Svinos [Svinos1983]_ with the crank-angle mappings
        of each geometry (for Class III units the rod moves opposite to Svinos' beam
        angle; for air-balanced units his crank angle runs counter to the API one).
        ``theta`` may be a scalar or an array.

        Parameters
        ----------
        theta
            Crank angle from the bottom of the stroke in the direction of rotation, rad
            (scalar or array).

        Returns
        -------
        float or ndarray
            Polished-rod acceleration at the unit's constant crank speed, m/s² (upward
            positive).
        """
        return self._evaluate(self._acceleration, theta)
