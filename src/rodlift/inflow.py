"""Inflow performance: the rate a well receives from the reservoir at a bottomhole pressure.

An inflow performance relationship (IPR) gives the stock-tank rate ``q`` that flows into
the well at a flowing bottomhole pressure ``p_wf`` for a given average reservoir pressure
``p_r``. Every class here has ``rate(p_wf)``, its inverse ``pressure(q)`` (both accept scalars or
arrays), the maximum
rate (at ``p_wf = 0``) and a ``from_test`` constructor that fits the relationship to a
stabilised well test. Pressures are absolute, in Pa; rates in m³/s at stock-tank
conditions (the published relationships use ratios of pressures and rates, so they are
indifferent to the units).

* :class:`LinearIPR` — constant productivity index, for single-phase liquid inflow
  (above the bubble point, or water) [Takacs2015]_, §2.4, Eq. 2.51.
* :class:`VogelIPR` — Vogel's [Vogel1968]_ curve for solution-gas drive below the bubble
  point, ``q/q_max = 1 − 0.2 x − 0.8 x²`` with ``x = p_wf/p_r``, with Standing's
  [Standing1970]_ flow efficiency for damaged or stimulated wells.
* :class:`FetkovichIPR` — Fetkovich's [Fetkovich1973]_ back-pressure equation
  ``q = C (p_r² − p_wf²)^n``, fitted to multi-rate tests.
* :class:`CompositeIPR` — Brown's [Brown1984]_ composite curve for oil and water (constant
  productivity index above the bubble point, Vogel below it, weighted by the water cut)
  as given by Takacs [Takacs2015]_, §2.4, Eqs. 2.53-2.62, with the slope of its last
  interval taken as the derivative of the curve where it begins; with no water it is the
  usual combination of a constant productivity index and Vogel's curve for
  undersaturated reservoirs.
* :class:`WigginsIPR` — Wiggins' [Wiggins1994]_ separate generalized curves for oil and
  water in three-phase flow.

:func:`radial_productivity_index` gives the productivity index of steady radial flow
from the reservoir properties (Darcy's law).

References
----------
.. [Vogel1968] Vogel, J.V. (1968). "Inflow performance relationships for solution-gas
   drive wells." *J. Pet. Technol.*, 20(1), 83-92.
.. [Standing1970] Standing, M.B. (1970). "Inflow performance relationships for damaged
   wells producing by solution-gas drive." *J. Pet. Technol.*, 22(11), 1399-1400.
.. [LekiaEvans1990] Lekia, S.D.L. and Evans, R.D. (1990). "Generalized inflow
   performance relationship for stimulated wells." *J. Can. Pet. Technol.*, 29(6).
   doi:10.2118/90-06-07. Not available to us but for the introduction that its public
   record gives.
.. [Fetkovich1973] Fetkovich, M.J. (1973). "The isochronal testing of oil wells." Paper
   SPE 4529, 48th SPE Annual Fall Meeting, Las Vegas.
.. [Wiggins1994] Wiggins, M.L. (1994). "Generalized inflow performance relationships for
   three-phase flow." *SPE Reservoir Engineering*, 9(3), 181-182.
.. [Brown1984] Brown, K.E. (1984). *The Technology of Artificial Lift Methods*, Vol. 4.
   PennWell, Tulsa (composite IPR; apud Takacs 2015).
.. [Takacs2015] Takacs, G. (2015). *Sucker-Rod Pumping Handbook*. Gulf Professional
   Publishing, Waltham, MA.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import KW_ONLY, dataclass, field
from typing import Protocol, overload

import numpy as np

from rodlift._data import Input
from rodlift._deprecate import keyword_only_after, keyword_only_fields
from rodlift._kinds import of_kind
from rodlift._report import report
from rodlift._typing import ArrayLike, FloatArray, FloatOrArray, as_array, to_output
from rodlift._validate import number_field, require_finite, require_number
from rodlift.exceptions import CorrelationRangeWarning, InvalidInputError

__all__ = [
    "CompositeIPR",
    "FetkovichIPR",
    "InflowPerformance",
    "LinearIPR",
    "VogelIPR",
    "WigginsIPR",
    "radial_productivity_index",
]


class InflowPerformance(Protocol):
    """Interface shared by the inflow performance relationships."""

    @property
    def reservoir_pressure(self) -> float:
        """Average reservoir pressure, Pa."""
        ...

    @property
    def max_rate(self) -> float:
        """Rate at zero flowing bottomhole pressure (absolute open flow), m³/s."""
        ...

    def rate(self, pressure: ArrayLike) -> FloatOrArray:
        """Stock-tank rate at a flowing bottomhole pressure, m³/s.

        Parameters
        ----------
        pressure
            Flowing bottomhole pressure, Pa (absolute), scalar or array.

        Returns
        -------
        float or ndarray
            Stock-tank rate, m³/s; a ``float`` for a scalar pressure.
        """
        ...

    def pressure(self, rate: ArrayLike) -> FloatOrArray:
        """Flowing bottomhole pressure at a stock-tank rate, Pa.

        Parameters
        ----------
        rate
            Stock-tank rate, m³/s, scalar or array.

        Returns
        -------
        float or ndarray
            Flowing bottomhole pressure, Pa (absolute); a ``float`` for a scalar rate.
        """
        ...


def _check_pwf(pressure: float, reservoir_pressure: float) -> float:
    require_finite("pressure", pressure)
    if not 0.0 <= pressure <= reservoir_pressure:
        msg = (
            f"flowing bottomhole pressure {pressure!r} Pa must be between 0 and the "
            f"reservoir pressure {reservoir_pressure!r} Pa"
        )
        raise InvalidInputError(msg)
    return pressure / reservoir_pressure


def _check_rate(rate: float, max_rate: float) -> None:
    require_finite("rate", rate)
    if not 0.0 <= rate <= max_rate * (1.0 + 1e-12):
        msg = f"rate {rate!r} m³/s must be between 0 and the maximum rate {max_rate!r} m³/s"
        raise InvalidInputError(msg)


def _check_test(
    reservoir_pressure: float, rate: float, pressure: float
) -> tuple[float, float, float]:
    """The reservoir pressure, the rate and the pressure of a test, as floats."""
    reservoir_pressure = require_number("reservoir_pressure", reservoir_pressure, positive=True)
    rate = require_number("test rate", rate, positive=True)
    pressure = require_number("test pressure", pressure)
    if not 0.0 <= pressure < reservoir_pressure:
        msg = "the test pressure must be at least 0 and below the reservoir pressure"
        raise InvalidInputError(msg)
    return reservoir_pressure, rate, pressure


def _check_max_rate(max_rate: float) -> None:
    """Refuse a relationship whose maximum rate is not a positive number that a float holds."""
    if not 0.0 < max_rate < math.inf:
        msg = (
            f"the maximum rate of this inflow would be {max_rate!r} m³/s, which is no rate: "
            "check its pressures and rates, or its productivity index, with their units"
        )
        raise InvalidInputError(msg)


def _max_rate_of_test(rate: float, share: float) -> float:
    """The maximum rate of which the rate of a test is ``share``, which can round to zero."""
    max_rate = rate / share if share > 0.0 else math.inf
    _check_max_rate(max_rate)
    return max_rate


def _near_one(size: float, *numbers: float) -> list[float]:
    """``numbers`` times the power of two that brings ``size`` between 0.5 and 1.

    It changes no digit of a number, so what is calculated from their ratios is the same
    to the last bit; and their squares and their multiples stay within the numbers that a
    float holds, whatever the size of the rates.
    """
    exponent = -math.frexp(size)[1]
    return [math.ldexp(number, exponent) for number in numbers]


def _vogel(x: float) -> float:
    """Vogel's dimensionless rate q/q_max at x = p_wf/p_r."""
    return 1.0 - 0.2 * x - 0.8 * x * x


def _vogel_inverse(u: float) -> float:
    """X = p_wf/p_r at the dimensionless rate u = q/q_max (Takacs Eq. 2.54 form)."""
    return 0.125 * (-1.0 + math.sqrt(max(81.0 - 80.0 * u, 1.0)))


def _each(fn: Callable[[float], FloatOrArray], x: ArrayLike, name: str) -> FloatOrArray:
    """Apply a scalar method element by element to an array (the argument ``name``)."""
    values = as_array(x, name)
    out: FloatArray = np.vectorize(lambda v: float(fn(float(v))), otypes=[np.float64])(values)
    return out


@overload
def radial_productivity_index(
    *,
    permeability: float,
    thickness: float,
    viscosity: float,
    volume_factor: float,
    drainage_radius: float,
    wellbore_radius: float,
    skin: float = ...,
) -> float: ...
@overload
def radial_productivity_index(
    *,
    permeability: ArrayLike,
    thickness: ArrayLike,
    viscosity: ArrayLike,
    volume_factor: ArrayLike,
    drainage_radius: ArrayLike,
    wellbore_radius: ArrayLike,
    skin: ArrayLike = ...,
) -> FloatArray: ...
def radial_productivity_index(
    *,
    permeability: ArrayLike,
    thickness: ArrayLike,
    viscosity: ArrayLike,
    volume_factor: ArrayLike,
    drainage_radius: ArrayLike,
    wellbore_radius: ArrayLike,
    skin: ArrayLike = 0.0,
) -> FloatOrArray:
    """Productivity index of steady radial liquid flow, m³/s/Pa (stock-tank rate).

    ``J = 2π k h / (μ B [ln(r_e/r_w) + s])`` (Darcy's law; Takacs Eq. 2.50, which has
    no skin, reads ``0.00708 k h / (μ B ln(r_e/r_w))`` in field units). Every argument
    may be a scalar or an array (broadcast together); the result is a ``float`` when all
    are scalars.

    Parameters
    ----------
    permeability
        Effective permeability to the liquid, m².
    thickness
        Net pay thickness, m.
    viscosity
        Liquid viscosity, Pa·s.
    volume_factor
        Liquid formation volume factor, m³/m³.
    drainage_radius, wellbore_radius
        Radii of the drainage area and of the wellbore, m.
    skin
        Dimensionless skin factor.

    Returns
    -------
    float or ndarray
        Productivity index ``J``, m³/s/Pa (stock-tank rate per unit drawdown).

    Raises
    ------
    InvalidInputError
        If the permeability, the thickness, the viscosity, the volume factor or a
        radius is not positive and finite, ``skin`` is not finite, or
        ``ln(drainage_radius / wellbore_radius) + skin`` is not positive.

    Examples
    --------
    A 10 m thick layer of about 50 mD (5e-14 m²) producing a 2 mPa·s oil:

    >>> from rodlift.inflow import radial_productivity_index
    >>> j = radial_productivity_index(
    ...     permeability=5e-14, thickness=10.0, viscosity=2e-3, volume_factor=1.2,
    ...     drainage_radius=300.0, wellbore_radius=0.1, skin=2.0,
    ... )
    >>> round(float(j) * 1e10, 3)  # 1e-10 m³/s/Pa
    1.308
    """
    for name, value in (
        ("permeability", permeability),
        ("thickness", thickness),
        ("viscosity", viscosity),
        ("volume_factor", volume_factor),
        ("drainage_radius", drainage_radius),
        ("wellbore_radius", wellbore_radius),
    ):
        require_finite(name, value, positive=True)
    require_finite("skin", skin)
    k, h, mu, b = (as_array(v) for v in (permeability, thickness, viscosity, volume_factor))
    ratio = as_array(drainage_radius) / as_array(wellbore_radius)
    # math.log for scalars keeps their results identical to the scalar formula.
    log_ratio = math.log(float(ratio)) if ratio.ndim == 0 else np.log(ratio)
    denominator = log_ratio + as_array(skin)
    if np.any(denominator <= 0.0):
        msg = "ln(drainage_radius / wellbore_radius) + skin must be positive"
        raise InvalidInputError(msg)
    return to_output(2.0 * math.pi * k * h / (mu * b * denominator))


@dataclass(frozen=True, slots=True)
class LinearIPR(Input):
    """Constant productivity index: ``q = J (p_r − p_wf)``.

    Attributes
    ----------
    reservoir_pressure
        Average reservoir pressure, Pa.
    productivity_index
        Productivity index ``J``, m³/s/Pa.

    Examples
    --------
    >>> from rodlift.inflow import LinearIPR
    >>> ipr = LinearIPR.from_test(20e6, 100 / 86400, pressure=12e6)  # 100 m³/d at 12 MPa
    >>> round(float(ipr.rate(8e6)) * 86400, 1)  # m³/d
    150.0
    >>> round(float(ipr.pressure(150 / 86400)) / 1e6, 2)  # MPa
    8.0
    >>> round(float(ipr.max_rate) * 86400, 1)  # m³/d
    250.0
    """

    reservoir_pressure: float = field(metadata=of_kind("pressure"))
    productivity_index: float = field(metadata=of_kind("productivity_index"))

    def __post_init__(self) -> None:
        number_field(self, "reservoir_pressure", positive=True)
        number_field(self, "productivity_index", positive=True)
        _check_max_rate(self.max_rate)

    @classmethod
    @keyword_only_after(3, "pressure", since="0.6.0", removal="2.0")
    def from_test(cls, reservoir_pressure: float, rate: float, *, pressure: float) -> LinearIPR:
        """Fit to a test rate (m³/s) at a flowing bottomhole pressure (Pa).

        Parameters
        ----------
        reservoir_pressure
            Average reservoir pressure, Pa (absolute).
        rate
            Stock-tank rate measured in the test, m³/s (positive).
        pressure
            Flowing bottomhole pressure of the test, Pa (absolute), below the reservoir
            pressure.

        Returns
        -------
        LinearIPR
            Relationship with the productivity index ``rate / (reservoir_pressure − pressure)``,
            m³/s/Pa.

        Raises
        ------
        InvalidInputError
            If ``reservoir_pressure`` or ``rate`` is not positive, or ``pressure`` is
            not at least 0 and below ``reservoir_pressure``.
        """
        reservoir_pressure, rate, pressure = _check_test(reservoir_pressure, rate, pressure)
        return cls(reservoir_pressure, rate / (reservoir_pressure - pressure))

    @property
    def max_rate(self) -> float:
        """Absolute open flow, m³/s."""
        return self.productivity_index * self.reservoir_pressure

    @overload
    def rate(self, pressure: float) -> float: ...
    @overload
    def rate(self, pressure: ArrayLike) -> FloatArray: ...
    def rate(self, pressure: ArrayLike) -> FloatOrArray:
        """Rate at a flowing bottomhole pressure, m³/s.

        Parameters
        ----------
        pressure
            Flowing bottomhole pressure, Pa (absolute), scalar or array, between 0 and the
            reservoir pressure.

        Returns
        -------
        float or ndarray
            Stock-tank rate, m³/s; a ``float`` for a scalar pressure.
        """
        if np.ndim(pressure):
            return _each(self.rate, pressure, "pressure")
        pressure = float(as_array(pressure, "pressure"))
        _check_pwf(pressure, self.reservoir_pressure)
        return self.productivity_index * (self.reservoir_pressure - pressure)

    @overload
    def pressure(self, rate: float) -> float: ...
    @overload
    def pressure(self, rate: ArrayLike) -> FloatArray: ...
    def pressure(self, rate: ArrayLike) -> FloatOrArray:
        """Flowing bottomhole pressure at a rate, Pa.

        Parameters
        ----------
        rate
            Stock-tank rate, m³/s, scalar or array, between 0 and ``max_rate``.

        Returns
        -------
        float or ndarray
            Flowing bottomhole pressure, Pa (absolute); a ``float`` for a scalar rate.
        """
        if np.ndim(rate):
            return _each(self.pressure, rate, "rate")
        rate = float(as_array(rate, "rate"))
        _check_rate(rate, self.max_rate)
        return max(self.reservoir_pressure - rate / self.productivity_index, 0.0)


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True)
class VogelIPR(Input):
    """Vogel's curve with Standing's flow efficiency.

    ``q = q_max · V(x')`` with ``V(x) = 1 − 0.2 x − 0.8 x²`` and
    ``x' = 1 − FE (1 − p_wf/p_r)``: a well with flow efficiency ``FE`` (ratio of the
    ideal to the actual drawdown; below 1 for a damaged well, above 1 for a stimulated
    one) flows like an undamaged well at the pressure ``p_r − FE (p_r − p_wf)``
    [Standing1970]_. ``FE = 1`` is Vogel's curve. For ``FE > 1`` and pressures where
    ``x'`` would be negative, below ``p_r (1 − 1/FE)``, Standing's curves give no values;
    the rate is then held at ``q_max``. A well test in that zone cannot place the curve:
    :meth:`from_test` warns of it. (Harrison's extension of the curves to those
    pressures is an unpublished work, reported to underpredict the rates
    [LekiaEvans1990]_, and is not implemented.)

    Attributes
    ----------
    reservoir_pressure
        Average reservoir pressure, Pa, at or below the bubble point.
    max_rate_undamaged
        Maximum oil rate of the well with a flow efficiency of 1 (Standing's
        normalisation), m³/s.
    flow_efficiency
        Standing's flow efficiency ``FE``.

    Examples
    --------
    A well tested at 100 m³/d of oil with a flowing bottomhole pressure of 12 MPa, in a
    reservoir at 20 MPa:

    >>> from rodlift.inflow import VogelIPR
    >>> ipr = VogelIPR.from_test(20e6, 100 / 86400, pressure=12e6)
    >>> round(float(ipr.max_rate) * 86400, 1)  # m³/d
    168.9
    >>> round(float(ipr.rate(8e6)) * 86400, 1)  # m³/d at 8 MPa
    133.8
    >>> round(float(ipr.pressure(100 / 86400)) / 1e6, 2)  # MPa, back at the test point
    12.0
    """

    reservoir_pressure: float = field(metadata=of_kind("pressure"))
    max_rate_undamaged: float = field(metadata=of_kind("liquid_rate"))
    _: KW_ONLY
    flow_efficiency: float = field(default=1.0, metadata=of_kind(None))

    def __post_init__(self) -> None:
        number_field(self, "reservoir_pressure", positive=True)
        number_field(self, "max_rate_undamaged", positive=True)
        number_field(self, "flow_efficiency", positive=True)
        _check_max_rate(self.max_rate)

    @classmethod
    @keyword_only_after(3, "pressure", since="0.6.0", removal="2.0")
    def from_test(
        cls,
        reservoir_pressure: float,
        rate: float,
        *,
        pressure: float,
        flow_efficiency: float = 1.0,
    ) -> VogelIPR:
        """Fit to a test oil rate (m³/s) at a flowing bottomhole pressure (Pa).

        Parameters
        ----------
        reservoir_pressure
            Average reservoir pressure, Pa (absolute).
        rate
            Stock-tank oil rate measured in the test, m³/s (positive).
        pressure
            Flowing bottomhole pressure of the test, Pa (absolute), below the reservoir
            pressure.
        flow_efficiency
            Standing's flow efficiency ``FE`` of the well (1 for an undamaged well).

        Returns
        -------
        VogelIPR
            Relationship whose curve passes through the test point (``max_rate_undamaged`` in
            m³/s).

        Raises
        ------
        InvalidInputError
            If ``reservoir_pressure`` or ``rate`` is not positive, or ``pressure`` is
            not at least 0 and below ``reservoir_pressure``, or ``flow_efficiency`` is
            not positive.

        Warns
        -----
        CorrelationRangeWarning
            If ``flow_efficiency`` is above 1 and the test pressure is below
            ``reservoir_pressure (1 − 1/flow_efficiency)``, where Standing's curve has
            no values and the rate is held at its maximum. The fitted maximum rate is
            then the test rate, whatever the test pressure: the well gives more than
            that at a lower pressure, and less than the curve says at a higher one.
        """
        reservoir_pressure, rate, pressure = _check_test(reservoir_pressure, rate, pressure)
        flow_efficiency = require_number("flow_efficiency", flow_efficiency, positive=True)
        x = pressure / reservoir_pressure
        equivalent = 1.0 - flow_efficiency * (1.0 - x)
        if equivalent < -1e-12:
            report(
                f"the test pressure is {x:.3g} of the reservoir pressure, and Standing's "
                f"curve for a flow efficiency of {flow_efficiency:.3g} has no values below "
                f"{1.0 - 1.0 / flow_efficiency:.3g} of it; the rate is held at its maximum "
                "there, so the fitted maximum rate is the test rate",
                CorrelationRangeWarning,
            )
        u = _vogel(max(equivalent, 0.0))
        return cls(reservoir_pressure, _max_rate_of_test(rate, u), flow_efficiency=flow_efficiency)

    def _equivalent(self, x: float) -> float:
        return max(1.0 - self.flow_efficiency * (1.0 - x), 0.0)

    @property
    def max_rate(self) -> float:
        """Oil rate at zero flowing bottomhole pressure, m³/s."""
        return self.max_rate_undamaged * _vogel(self._equivalent(0.0))

    @overload
    def rate(self, pressure: float) -> float: ...
    @overload
    def rate(self, pressure: ArrayLike) -> FloatArray: ...
    def rate(self, pressure: ArrayLike) -> FloatOrArray:
        """Oil rate at a flowing bottomhole pressure, m³/s.

        Parameters
        ----------
        pressure
            Flowing bottomhole pressure, Pa (absolute), scalar or array, between 0 and the
            reservoir pressure.

        Returns
        -------
        float or ndarray
            Stock-tank oil rate, m³/s; a ``float`` for a scalar pressure.
        """
        if np.ndim(pressure):
            return _each(self.rate, pressure, "pressure")
        pressure = float(as_array(pressure, "pressure"))
        x = _check_pwf(pressure, self.reservoir_pressure)
        return self.max_rate_undamaged * _vogel(self._equivalent(x))

    @overload
    def pressure(self, rate: float) -> float: ...
    @overload
    def pressure(self, rate: ArrayLike) -> FloatArray: ...
    def pressure(self, rate: ArrayLike) -> FloatOrArray:
        """Flowing bottomhole pressure at an oil rate, Pa.

        Where the rate is reached over a range of pressures (``FE > 1`` at
        ``q_max``), the highest of them.

        Parameters
        ----------
        rate
            Stock-tank oil rate, m³/s, scalar or array, between 0 and ``max_rate``.

        Returns
        -------
        float or ndarray
            Flowing bottomhole pressure, Pa (absolute); a ``float`` for a scalar rate.
        """
        if np.ndim(rate):
            return _each(self.pressure, rate, "rate")
        rate = float(as_array(rate, "rate"))
        _check_rate(rate, self.max_rate)
        x_eq = _vogel_inverse(rate / self.max_rate_undamaged)
        x = 1.0 - (1.0 - x_eq) / self.flow_efficiency
        return max(x, 0.0) * self.reservoir_pressure


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True)
class FetkovichIPR(Input):
    """Fetkovich's back-pressure equation, ``q = q_max (1 − (p_wf/p_r)²)^n``.

    This is ``q = C (p_r² − p_wf²)^n`` with ``C = q_max / p_r^(2n)``; ``n = 1`` is
    Fetkovich's form of Vogel's curve, and his tests gave ``n`` between about 0.5 and 1.

    Attributes
    ----------
    reservoir_pressure
        Average reservoir pressure, Pa.
    max_rate
        Absolute open flow ``q_max``, m³/s.
    exponent
        Back-pressure exponent ``n``.
    """

    reservoir_pressure: float = field(metadata=of_kind("pressure"))
    max_rate: float = field(metadata=of_kind("liquid_rate"))
    _: KW_ONLY
    exponent: float = field(default=1.0, metadata=of_kind(None))

    def __post_init__(self) -> None:
        number_field(self, "reservoir_pressure", positive=True)
        number_field(self, "max_rate", positive=True)
        number_field(self, "exponent", positive=True)

    @classmethod
    @keyword_only_after(3, "pressure", since="0.6.0", removal="2.0")
    def from_test(
        cls, reservoir_pressure: float, rate: float, *, pressure: float, exponent: float = 1.0
    ) -> FetkovichIPR:
        """Fit ``q_max`` to one test with a given exponent.

        Parameters
        ----------
        reservoir_pressure
            Average reservoir pressure, Pa (absolute).
        rate
            Stock-tank rate measured in the test, m³/s (positive).
        pressure
            Flowing bottomhole pressure of the test, Pa (absolute), below the reservoir
            pressure.
        exponent
            Back-pressure exponent ``n``, dimensionless (positive).

        Returns
        -------
        FetkovichIPR
            Relationship whose curve passes through the test point (``max_rate`` in m³/s).

        Raises
        ------
        InvalidInputError
            If ``reservoir_pressure`` or ``rate`` is not positive, or ``pressure`` is
            not at least 0 and below ``reservoir_pressure``, or ``exponent`` is not
            positive.
        """
        reservoir_pressure, rate, pressure = _check_test(reservoir_pressure, rate, pressure)
        exponent = require_number("exponent", exponent, positive=True)
        x = pressure / reservoir_pressure
        max_rate = _max_rate_of_test(rate, (1.0 - x * x) ** exponent)
        return cls(reservoir_pressure, max_rate, exponent=exponent)

    @classmethod
    @keyword_only_after(3, "pressures", since="0.6.0", removal="2.0")
    def from_tests(
        cls, reservoir_pressure: float, rates: Sequence[float], *, pressures: Sequence[float]
    ) -> FetkovichIPR:
        """Fit ``q_max`` and ``n`` to two or more tests (least squares on log q vs log Δp²).

        Parameters
        ----------
        reservoir_pressure
            Average reservoir pressure, Pa (absolute).
        rates
            Stock-tank rates measured in the tests, m³/s (positive).
        pressures
            Flowing bottomhole pressure of each test, Pa (absolute), below the reservoir
            pressure and not all equal; same length as ``rates``.

        Returns
        -------
        FetkovichIPR
            Relationship with the fitted ``max_rate`` (m³/s) and ``exponent``.

        Raises
        ------
        InvalidInputError
            If there are fewer than two tests, or ``rates`` and ``pressures`` differ in
            length; if a test is refused as in :meth:`from_test`; or if all the tests
            are at one pressure.
        """
        if len(rates) != len(pressures) or len(rates) < 2:
            msg = "from_tests needs at least two (rate, pressure) pairs of equal length"
            raise InvalidInputError(msg)
        reservoir_pressure = require_number("reservoir_pressure", reservoir_pressure, positive=True)
        tests = [
            _check_test(
                reservoir_pressure,
                require_number("rates", q, finite=False),
                require_number("pressures", p, finite=False),
            )
            for q, p in zip(rates, pressures, strict=True)
        ]
        xs = [p / reservoir_pressure for _, _, p in tests]
        log_dp = np.log([1.0 - x * x for x in xs])
        if float(np.ptp(log_dp)) == 0.0:
            msg = "from_tests needs tests at different pressures"
            raise InvalidInputError(msg)
        n, log_qmax = np.polyfit(log_dp, np.log([q for _, q, _ in tests]), 1)
        return cls(reservoir_pressure, float(np.exp(log_qmax)), exponent=float(n))

    @overload
    def rate(self, pressure: float) -> float: ...
    @overload
    def rate(self, pressure: ArrayLike) -> FloatArray: ...
    def rate(self, pressure: ArrayLike) -> FloatOrArray:
        """Rate at a flowing bottomhole pressure, m³/s.

        Parameters
        ----------
        pressure
            Flowing bottomhole pressure, Pa (absolute), scalar or array, between 0 and the
            reservoir pressure.

        Returns
        -------
        float or ndarray
            Stock-tank rate, m³/s; a ``float`` for a scalar pressure.
        """
        if np.ndim(pressure):
            return _each(self.rate, pressure, "pressure")
        pressure = float(as_array(pressure, "pressure"))
        x = _check_pwf(pressure, self.reservoir_pressure)
        return float(self.max_rate * (1.0 - x * x) ** self.exponent)

    @overload
    def pressure(self, rate: float) -> float: ...
    @overload
    def pressure(self, rate: ArrayLike) -> FloatArray: ...
    def pressure(self, rate: ArrayLike) -> FloatOrArray:
        """Flowing bottomhole pressure at a rate, Pa.

        Parameters
        ----------
        rate
            Stock-tank rate, m³/s, scalar or array, between 0 and ``max_rate``.

        Returns
        -------
        float or ndarray
            Flowing bottomhole pressure, Pa (absolute); a ``float`` for a scalar rate.
        """
        if np.ndim(rate):
            return _each(self.pressure, rate, "rate")
        rate = float(as_array(rate, "rate"))
        _check_rate(rate, self.max_rate)
        u = min(rate / self.max_rate, 1.0)
        return self.reservoir_pressure * math.sqrt(1.0 - u ** (1.0 / self.exponent))


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True)
class CompositeIPR(Input):
    """Brown's composite curve for oil and water, as given by Takacs Eqs. 2.53-2.60.

    * Above the bubble point ``p_b`` (rates up to ``q_b = J (p_r − p_b)``), and for water
      alone, the productivity index ``J`` holds: ``p_wf = p_r − q/J``.
    * Between ``q_b`` and the maximum oil rate ``q_o,max = q_b + J p_b / 1.8``:
      ``p_wf = f_w (p_r − q/J) + f_o · 0.125 p_b (−1 + √(81 − 80 (q − q_b)/(q_o,max − q_b)))``,
      the water cut ``f_w`` weighting the straight line and Vogel's curve below the
      bubble point.
    * Above ``q_o,max`` a straight line continues with the slope of the curve at
      ``q_o,max``, ``(f_w + 9 f_o)/J``, down to ``p_wf = 0`` (see :attr:`slope`).

    With no water it is the usual combination of a constant productivity index above the
    bubble point and Vogel's curve below it. If the reservoir pressure is below the bubble
    point, ``p_b`` is replaced by the reservoir pressure (``q_b = 0``).

    Attributes
    ----------
    reservoir_pressure
        Average reservoir pressure, Pa.
    productivity_index
        Productivity index ``J`` of the straight part, m³/s/Pa (liquid).
    bubble_point
        Bubble-point pressure at reservoir temperature, Pa.
    water_cut
        Water fraction of the produced liquid, 0-1.
    """

    reservoir_pressure: float = field(metadata=of_kind("pressure"))
    productivity_index: float = field(metadata=of_kind("productivity_index"))
    _: KW_ONLY
    bubble_point: float = field(metadata=of_kind("pressure"))
    water_cut: float = field(default=0.0, metadata=of_kind("fraction"))

    def __post_init__(self) -> None:
        number_field(self, "reservoir_pressure", positive=True)
        number_field(self, "productivity_index", positive=True)
        number_field(self, "bubble_point", positive=True)
        number_field(self, "water_cut")
        if not 0.0 <= self.water_cut <= 1.0:
            msg = f"water_cut must be in [0, 1], got {self.water_cut!r}"
            raise InvalidInputError(msg)
        _check_max_rate(self.max_rate)

    @classmethod
    @keyword_only_after(3, "pressure", since="0.6.0", removal="2.0")
    def from_test(
        cls,
        reservoir_pressure: float,
        rate: float,
        *,
        pressure: float,
        bubble_point: float,
        water_cut: float = 0.0,
    ) -> CompositeIPR:
        """Fit the productivity index to a test liquid rate (m³/s) at a pressure (Pa).

        A test above the bubble point gives ``J`` directly (Takacs' Case One); otherwise
        ``J`` is found by iteration (Cases Two and Three).

        Parameters
        ----------
        reservoir_pressure
            Average reservoir pressure, Pa (absolute).
        rate
            Stock-tank liquid rate (oil + water) measured in the test, m³/s (positive).
        pressure
            Flowing bottomhole pressure of the test, Pa (absolute), below the reservoir
            pressure.
        bubble_point
            Bubble-point pressure at reservoir temperature, Pa (absolute).
        water_cut
            Water fraction of the produced liquid, 0-1.

        Returns
        -------
        CompositeIPR
            Relationship whose curve passes through the test point (``productivity_index``
            in m³/s/Pa).

        Raises
        ------
        InvalidInputError
            If ``reservoir_pressure`` or ``rate`` is not positive, or ``pressure`` is
            not at least 0 and below ``reservoir_pressure``, ``bubble_point`` is not
            positive, or ``water_cut`` is outside 0 to 1.
        """
        reservoir_pressure, rate, pressure = _check_test(reservoir_pressure, rate, pressure)
        j = rate / (reservoir_pressure - pressure)
        shape = {"bubble_point": bubble_point, "water_cut": water_cut}
        probe = cls(reservoir_pressure, j, **shape)
        if pressure >= probe._pb:
            return probe
        # The flowing pressure at the test rate rises with J: bisect on a log scale.
        lo, hi = j, j
        while cls(reservoir_pressure, hi, **shape)._p(rate) < pressure:
            hi *= 2.0
        exponent = math.frexp(j)[1]
        for _ in range(100):
            mid = math.ldexp(math.sqrt(math.prod(_near_one(j, lo, hi))), exponent)
            if cls(reservoir_pressure, mid, **shape)._p(rate) < pressure:
                lo = mid
            else:
                hi = mid
        fitted = math.ldexp(math.sqrt(math.prod(_near_one(j, lo, hi))), exponent)
        return cls(reservoir_pressure, fitted, **shape)

    @property
    def _pb(self) -> float:
        return min(self.bubble_point, self.reservoir_pressure)

    @property
    def bubble_point_rate(self) -> float:
        """Liquid rate ``q_b`` at a flowing pressure equal to the bubble point, m³/s."""
        return self.productivity_index * (self.reservoir_pressure - self._pb)

    @property
    def max_oil_rate(self) -> float:
        """Maximum rate ``q_o,max`` of the oil curve (Takacs Eq. 2.58), m³/s."""
        return self.bubble_point_rate + self.productivity_index * self._pb / 1.8

    def _curve(self, q: float) -> float:
        """Eq. 2.54 between q_b and q_o,max."""
        qb, qmax = self.bubble_point_rate, self.max_oil_rate
        fw = self.water_cut
        # Vogel's part of the curve has no width where the bubble point is below the rounding
        # of the reservoir pressure: it is at its end.
        beyond, width = _near_one(qmax, q - qb, qmax - qb)
        along = 80.0 * beyond / width if width > 0.0 else 80.0
        oil = 0.125 * self._pb * (-1.0 + math.sqrt(max(81.0 - along, 1.0)))
        return fw * (self.reservoir_pressure - q / self.productivity_index) + (1.0 - fw) * oil

    @property
    def slope(self) -> float:
        """Pressure drop per unit rate beyond ``q_o,max``, Pa/(m³/s).

        The slope of the curve of Eq. 2.54 where it ends, at ``q_o,max``:
        ``(f_w + 9 f_o)/J``, so that the slope of the composite curve has no jump there.
        Takacs' Eq. 2.59 takes the same slope numerically, as the secant of that curve
        over the last 0.1 % of ``q_o,max``. The secant is 2 % lower in his Example 2.15
        (8.22 against 8.40 psi/bpd), and lower the further the reservoir pressure is
        above the bubble point: 8 % in its oil term at three times the bubble point and
        21 % at ten times, and beyond 556 times it reaches across the bubble point.
        """
        return (9.0 - 8.0 * self.water_cut) / self.productivity_index

    @property
    def max_rate(self) -> float:
        """Maximum liquid rate (Takacs Eq. 2.60), m³/s."""
        qmax = self.max_oil_rate
        return qmax + self._curve(qmax) / self.slope

    def _p(self, rate: float) -> float:
        qb, qmax = self.bubble_point_rate, self.max_oil_rate
        if rate <= qb or self.water_cut == 1.0:
            return max(self.reservoir_pressure - rate / self.productivity_index, 0.0)
        if rate <= qmax:
            return self._curve(rate)
        return max(self._curve(qmax) - (rate - qmax) * self.slope, 0.0)

    @overload
    def pressure(self, rate: float) -> float: ...
    @overload
    def pressure(self, rate: ArrayLike) -> FloatArray: ...
    def pressure(self, rate: ArrayLike) -> FloatOrArray:
        """Flowing bottomhole pressure at a liquid rate, Pa.

        Parameters
        ----------
        rate
            Stock-tank liquid rate (oil + water), m³/s, scalar or array, between 0 and
            ``max_rate``.

        Returns
        -------
        float or ndarray
            Flowing bottomhole pressure, Pa (absolute); a ``float`` for a scalar rate.
        """
        if np.ndim(rate):
            return _each(self.pressure, rate, "rate")
        rate = float(as_array(rate, "rate"))
        _check_rate(rate, self.max_rate)
        return self._p(rate)

    @overload
    def rate(self, pressure: float) -> float: ...
    @overload
    def rate(self, pressure: ArrayLike) -> FloatArray: ...
    def rate(self, pressure: ArrayLike) -> FloatOrArray:
        """Liquid rate at a flowing bottomhole pressure, m³/s (the inverse of ``pressure``).

        Parameters
        ----------
        pressure
            Flowing bottomhole pressure, Pa (absolute), scalar or array, between 0 and the
            reservoir pressure.

        Returns
        -------
        float or ndarray
            Stock-tank liquid rate (oil + water), m³/s; a ``float`` for a scalar pressure.
        """
        if np.ndim(pressure):
            return _each(self.rate, pressure, "pressure")
        pressure = float(as_array(pressure, "pressure"))
        _check_pwf(pressure, self.reservoir_pressure)
        lo, hi = 0.0, self.max_rate
        while hi - lo > 1e-14 * self.max_rate:
            mid = 0.5 * lo + 0.5 * hi  # and not half their sum, which a float may not hold
            if mid in (lo, hi):  # no number between them, near the smallest that there are
                break
            if self._p(mid) > pressure:
                lo = mid
            else:
                hi = mid
        return 0.5 * lo + 0.5 * hi


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True)
class WigginsIPR(Input):
    """Wiggins' generalized curves for oil and water in three-phase flow.

    ``q_o/q_o,max = 1 − 0.52 x − 0.48 x²`` and ``q_w/q_w,max = 1 − 0.72 x − 0.28 x²``
    with ``x = p_wf/p_r`` [Wiggins1994]_; :meth:`rate` returns the liquid rate
    ``q_o + q_w``.

    Attributes
    ----------
    reservoir_pressure
        Average reservoir pressure, Pa.
    max_oil_rate, max_water_rate
        Rates of each phase at zero flowing pressure, m³/s.
    """

    reservoir_pressure: float = field(metadata=of_kind("pressure"))
    max_oil_rate: float = field(metadata=of_kind("liquid_rate"))
    _: KW_ONLY
    max_water_rate: float = field(default=0.0, metadata=of_kind("liquid_rate"))

    def __post_init__(self) -> None:
        number_field(self, "reservoir_pressure", positive=True)
        number_field(self, "max_oil_rate")
        number_field(self, "max_water_rate")
        if self.max_oil_rate < 0.0 or self.max_water_rate < 0.0 or self.max_rate == 0.0:
            msg = "the maximum rates must be >= 0 and not both zero"
            raise InvalidInputError(msg)
        _check_max_rate(self.max_rate)

    @classmethod
    @keyword_only_after(3, "water_rate", "pressure", since="0.6.0", removal="2.0")
    def from_test(
        cls, reservoir_pressure: float, oil_rate: float, *, water_rate: float, pressure: float
    ) -> WigginsIPR:
        """Fit both curves to the oil and water rates (m³/s) of one test.

        Parameters
        ----------
        reservoir_pressure
            Average reservoir pressure, Pa (absolute).
        oil_rate, water_rate
            Stock-tank oil and water rates measured in the test, m³/s (non-negative, not
            both zero).
        pressure
            Flowing bottomhole pressure of the test, Pa (absolute), below the reservoir
            pressure.

        Returns
        -------
        WigginsIPR
            Relationship whose oil and water curves pass through the test point
            (``max_oil_rate`` and ``max_water_rate`` in m³/s).

        Raises
        ------
        InvalidInputError
            If ``oil_rate`` or ``water_rate`` is negative, or both are zero; if
            ``reservoir_pressure`` is not positive, or the test pressure is not at least
            0 and below it.
        """
        oil_rate = require_number("oil_rate", oil_rate)
        water_rate = require_number("water_rate", water_rate)
        reservoir_pressure, _, pressure = _check_test(
            reservoir_pressure, oil_rate + water_rate, pressure
        )
        x = pressure / reservoir_pressure
        if oil_rate < 0.0 or water_rate < 0.0:
            msg = "oil_rate and water_rate must be >= 0"
            raise InvalidInputError(msg)
        return cls(
            reservoir_pressure,
            oil_rate / (1.0 - 0.52 * x - 0.48 * x * x),
            max_water_rate=water_rate / (1.0 - 0.72 * x - 0.28 * x * x),
        )

    @property
    def max_rate(self) -> float:
        """Liquid rate at zero flowing pressure, m³/s."""
        return self.max_oil_rate + self.max_water_rate

    @overload
    def oil_rate(self, pressure: float) -> float: ...
    @overload
    def oil_rate(self, pressure: ArrayLike) -> FloatArray: ...
    def oil_rate(self, pressure: ArrayLike) -> FloatOrArray:
        """Oil rate at a flowing bottomhole pressure, m³/s.

        Parameters
        ----------
        pressure
            Flowing bottomhole pressure, Pa (absolute), scalar or array, between 0 and the
            reservoir pressure.

        Returns
        -------
        float or ndarray
            Stock-tank oil rate, m³/s; a ``float`` for a scalar pressure.
        """
        if np.ndim(pressure):
            return _each(self.oil_rate, pressure, "pressure")
        pressure = float(as_array(pressure, "pressure"))
        x = _check_pwf(pressure, self.reservoir_pressure)
        return self.max_oil_rate * (1.0 - 0.52 * x - 0.48 * x * x)

    @overload
    def water_rate(self, pressure: float) -> float: ...
    @overload
    def water_rate(self, pressure: ArrayLike) -> FloatArray: ...
    def water_rate(self, pressure: ArrayLike) -> FloatOrArray:
        """Water rate at a flowing bottomhole pressure, m³/s.

        Parameters
        ----------
        pressure
            Flowing bottomhole pressure, Pa (absolute), scalar or array, between 0 and the
            reservoir pressure.

        Returns
        -------
        float or ndarray
            Stock-tank water rate, m³/s; a ``float`` for a scalar pressure.
        """
        if np.ndim(pressure):
            return _each(self.water_rate, pressure, "pressure")
        pressure = float(as_array(pressure, "pressure"))
        x = _check_pwf(pressure, self.reservoir_pressure)
        return self.max_water_rate * (1.0 - 0.72 * x - 0.28 * x * x)

    @overload
    def rate(self, pressure: float) -> float: ...
    @overload
    def rate(self, pressure: ArrayLike) -> FloatArray: ...
    def rate(self, pressure: ArrayLike) -> FloatOrArray:
        """Liquid rate at a flowing bottomhole pressure, m³/s.

        Parameters
        ----------
        pressure
            Flowing bottomhole pressure, Pa (absolute), scalar or array, between 0 and the
            reservoir pressure.

        Returns
        -------
        float or ndarray
            Stock-tank liquid rate (oil + water), m³/s; a ``float`` for a scalar pressure.
        """
        if np.ndim(pressure):
            return _each(self.rate, pressure, "pressure")
        pressure = float(as_array(pressure, "pressure"))
        return self.oil_rate(pressure) + self.water_rate(pressure)

    @overload
    def pressure(self, rate: float) -> float: ...
    @overload
    def pressure(self, rate: ArrayLike) -> FloatArray: ...
    def pressure(self, rate: ArrayLike) -> FloatOrArray:
        """Flowing bottomhole pressure at a liquid rate, Pa.

        Parameters
        ----------
        rate
            Stock-tank liquid rate (oil + water), m³/s, scalar or array, between 0 and
            ``max_rate``.

        Returns
        -------
        float or ndarray
            Flowing bottomhole pressure, Pa (absolute); a ``float`` for a scalar rate.
        """
        if np.ndim(rate):
            return _each(self.pressure, rate, "rate")
        rate = float(as_array(rate, "rate"))
        _check_rate(rate, self.max_rate)
        qmax = self.max_rate
        qo, qw, c = _near_one(qmax, self.max_oil_rate, self.max_water_rate, rate - qmax)
        a = 0.48 * qo + 0.28 * qw  # q = Q - b x - a x², solved for x in [0, 1]
        b = 0.52 * qo + 0.72 * qw
        x = 2.0 * (-c) / (b + math.sqrt(b * b - 4.0 * a * c))
        return min(max(x, 0.0), 1.0) * self.reservoir_pressure
