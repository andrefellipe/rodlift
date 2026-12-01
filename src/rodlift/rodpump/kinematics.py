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
  units such as the "Mark II" type);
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
from dataclasses import dataclass
from typing import Literal, Protocol, TypeAlias

from rodlift._validate import require_finite

__all__ = ["PolishedRodMotion", "PumpingUnit", "UnitGeometry"]

UnitGeometry: TypeAlias = Literal["class_i", "class_iii", "air_balanced"]
"""Linkage geometry of a beam pumping unit (see the module description)."""

_TWO_PI = 2.0 * math.pi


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
        """Polished-rod position above the bottom of the stroke, m."""
        ...

    def velocity(self, theta: float) -> float:
        """Polished-rod velocity, m/s (upward positive)."""
        ...


@dataclass(frozen=True, slots=True, kw_only=True)
class PumpingUnit:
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
    """

    geometry: UnitGeometry
    a: float
    c: float
    p: float
    r: float
    k: float
    i: float
    strokes_per_minute: float
    reverse_rotation: bool = False

    def __post_init__(self) -> None:
        name: str = self.geometry
        if name not in ("class_i", "class_iii", "air_balanced"):
            msg = f"unknown geometry {name!r}; valid: class_i, class_iii, air_balanced"
            raise ValueError(msg)
        for label in ("a", "c", "p", "r", "k", "i", "strokes_per_minute"):
            require_finite(label, getattr(self, label), positive=True)
        if self.i >= self.k:
            msg = "the horizontal offset i must be smaller than k"
            raise ValueError(msg)
        # The crank turns fully only if the pitman-beam pair can span every distance
        # between the crank pin and the saddle bearing (k - r to k + r).
        c, p, r, k = self.c, self.p, self.r, self.k
        if not (r < k and abs(c - p) < k - r and k + r < c + p):
            msg = "these dimensions do not form a linkage in which the crank turns fully"
            raise ValueError(msg)
        if self.reverse_rotation and self.geometry == "class_iii":
            msg = "Class III units with crank counterbalance turn in one direction only"
            raise ValueError(msg)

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

    def _linkage(self, theta_api: float) -> tuple[float, float]:
        """Beam angle ψ and torque factor TF (m) at an API crank angle (rad)."""
        a, c, p, r, k = self.a, self.c, self.p, self.r, self.k
        x = (theta_api - self._phi) % _TWO_PI
        cos_x, sin_x = math.cos(x), math.sin(x)
        j = math.sqrt(k * k + r * r - 2.0 * k * r * cos_x)
        beta = math.acos((c * c + p * p - k * k - r * r + 2.0 * k * r * cos_x) / (2.0 * c * p))
        chi = math.acos((c * c + j * j - p * p) / (2.0 * c * j))
        rho = math.asin(max(-1.0, min(1.0, r * sin_x / j)))
        if self.geometry == "class_i":
            psi = chi - rho
            alpha = beta + psi - x
        elif self.geometry == "class_iii":
            psi = chi - rho
            alpha = x - psi - beta
        else:
            psi = chi + rho
            alpha = beta + psi + x
        return psi, a * r / c * math.sin(alpha) / math.sin(beta)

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

    def api_crank_angle(self, theta: float) -> float:
        """API Spec 11E crank angle (rad) of the motion angle ``theta`` (rad from bottom)."""
        sign = -1.0 if self.reverse_rotation else 1.0
        return (self.bottom_crank_angle + sign * theta) % _TWO_PI

    def position(self, theta: float) -> float:
        """Polished-rod position above the bottom of the stroke, m."""
        psi, _ = self._linkage(self.api_crank_angle(theta))
        psi_b, _ = self._psi_bottom_top()
        lever = 1.0 if self.geometry == "class_i" else -1.0
        return self.a * lever * (psi_b - psi)

    def torque_factor(self, theta: float) -> float:
        """Torque factor ``(A R/C) sin α / sin β`` (API Spec 11E Eq. B-1), m.

        Torque on the crankshaft per unit polished-rod load; equal to the derivative of
        the polished-rod position with respect to the crank angle in the direction of
        rotation, so positive on the upstroke.
        """
        _, tf = self._linkage(self.api_crank_angle(theta))
        return -tf if self.reverse_rotation else tf

    def velocity(self, theta: float) -> float:
        """Polished-rod velocity ``TF ω``, m/s (upward positive)."""
        return self.torque_factor(theta) * self.angular_speed

    def acceleration(self, theta: float) -> float:
        """Polished-rod acceleration at constant crank speed (Svinos), m/s² (upward +).

        The vector-loop equations of Svinos [Svinos1983]_ with the crank-angle mappings
        of each geometry (for Class III units the rod moves opposite to Svinos' beam
        angle; for air-balanced units his crank angle runs counter to the API one).
        """
        a, c, p, r, k = self.a, self.c, self.p, self.r, self.k
        theta_api = self.api_crank_angle(theta)
        offset = math.asin(self.i / k)
        omega = self.angular_speed
        if self.geometry == "class_i":
            t2, t2d, lever = _TWO_PI - theta_api + offset, -omega, 1.0
        elif self.geometry == "class_iii":
            t2, t2d, lever = math.pi - theta_api + offset, -omega, -1.0
        else:
            t2, t2d, lever = math.pi + theta_api + offset, omega, -1.0
        t2 %= _TWO_PI
        span = math.sqrt(k * k + r * r - 2.0 * k * r * math.cos(t2))
        sign = 1.0 if math.sin(t2) > 0.0 else -1.0
        cos_b = (span * span + k * k - r * r) / (2.0 * k * span)
        beta = sign * math.acos(max(-1.0, min(1.0, cos_b)))
        t3 = math.acos((p * p + span * span - c * c) / (2.0 * p * span)) - beta
        t4 = math.acos((p * p - c * c - span * span) / (2.0 * c * span)) - beta
        t3d = r * t2d / p * math.sin(t4 - t2) / math.sin(t3 - t4)
        t4d = r * t2d / c * math.sin(t3 - t2) / math.sin(t3 - t4)
        # Svinos Eq. 23 with a constant crank speed (no angular acceleration term). Where
        # the crank and pitman align (t2 = t3, a dead point) the last term is 0/0 with a
        # finite limit: evaluate symmetrically just beside it.
        if abs(math.sin(t2 - t3)) < 1e-9:
            h = 1e-6
            return 0.5 * (self.acceleration(theta + h) + self.acceleration(theta - h))
        t4dd = t4d * (-(t3d - t4d) / math.tan(t3 - t4) + (t2d - t3d) / math.tan(t2 - t3))
        # Reversing the rotation mirrors the position curve: same second derivative.
        return lever * a * t4dd
