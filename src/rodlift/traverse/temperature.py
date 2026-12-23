"""Flowing-temperature profiles along a pipe.

References
----------
.. [ShiuBeggs1980] Shiu, K.C. and Beggs, H.D. (1980). "Predicting temperatures in
   flowing oil wells." *J. Energy Resour. Technol.*, 102(1), 2-11.
.. [Ramey1962] Ramey, H.J. Jr. (1962). "Wellbore heat transmission." *J. Pet. Technol.*,
   14(4), 427-435.
.. [BrillMukherjee1999] Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in
   Wells*. SPE Monograph Vol. 17, Richardson, TX.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import KW_ONLY, dataclass, field
from typing import Literal, TypeAlias, TypeGuard, cast, overload

import numpy as np

from rodlift import units
from rodlift._data import Input
from rodlift._deprecate import keyword_only_fields
from rodlift._kinds import of_kind
from rodlift._typing import ArrayLike, FloatArray, FloatOrArray, as_array
from rodlift._validate import number_field, require_finite, require_number
from rodlift.exceptions import InvalidInputError
from rodlift.traverse.geometry import Pipe

__all__ = ["TemperatureModel", "TemperatureProfile", "shiu_beggs_relaxation_distance"]

TemperatureModel: TypeAlias = Literal["linear", "shiu_beggs"]
"""``"linear"``: fluid at the surrounding (geothermal) temperature; ``"shiu_beggs"``:
Ramey-type transient profile with Shiu & Beggs' relaxation distance."""


def _several(value: object) -> TypeGuard[Iterable[float]]:
    """Whether a relaxation distance is given as several values, one for each section.

    Text, a masked array and an array of no dimension are not: the first two are refused
    as one value would be, and the last is one value.
    """
    if isinstance(value, np.ndarray) and value.ndim == 0:
        return False
    return isinstance(value, Iterable) and not isinstance(value, (str, bytes, np.ma.MaskedArray))


def shiu_beggs_relaxation_distance(
    mass_rate: float,
    *,
    diameter: float,
    api: float,
    gas_sg: float,
    liquid_density: float,
    wellhead_pressure: float | None = None,
) -> float:
    """Relaxation distance of Shiu & Beggs [ShiuBeggs1980]_, m.

    Without the wellhead pressure, Table 2 Set 2 of the paper:
    ``A = 0.0149 w^0.5253 d^-0.2904 API^0.2608 γ_g^4.4146 ρ_L^2.9303``. With it, the
    more accurate Set 1:
    ``A = 0.0063 w^0.4882 d^-0.3476 p_wh^0.2219 API^0.2519 γ_g^4.7240 ρ_L^2.9150``.
    Units in the formulas: ``w`` in lbm/s, ``d`` in inches, ``p_wh`` in psig and
    ``ρ_L`` in lbm/ft³ (``A`` in ft).

    Parameters
    ----------
    mass_rate
        Total mass flow rate, kg/s.
    diameter
        Tubing inside diameter, m.
    api
        Stock-tank oil gravity, °API.
    gas_sg
        Gas specific gravity (air = 1).
    liquid_density
        Stock-tank liquid density, kg/m³.
    wellhead_pressure
        Flowing wellhead pressure, Pa absolute (optional; selects Set 1). Must be
        above atmospheric pressure.

    Returns
    -------
    float
        Relaxation distance ``A``, m.

    Examples
    --------
    The worked example of Shiu & Beggs (1980): 9.329 lbm/s, 3-in. tubing, 24 °API,
    γ_g = 0.7, ρ_L = 56.781 lbm/ft³ and 150 psig give A = 2085.7 ft.

    >>> from rodlift import units as u
    >>> a = shiu_beggs_relaxation_distance(
    ...     9.329 * u.LBM, diameter=3.0 * u.INCH, api=24.0, gas_sg=0.7,
    ...     liquid_density=56.781 * u.LBM_PER_FT3, wellhead_pressure=(150.0 + 14.696) * u.PSI)
    >>> round(a / u.FT, 1)
    2085.7
    """
    mass_rate, diameter, api, gas_sg, liquid_density = (
        require_number(name, value, positive=True)
        for name, value in (
            ("mass_rate", mass_rate),
            ("diameter", diameter),
            ("api", api),
            ("gas_sg", gas_sg),
            ("liquid_density", liquid_density),
        )
    )
    if wellhead_pressure is not None:
        wellhead_pressure = require_number("wellhead_pressure", wellhead_pressure, positive=True)
    w = mass_rate / units.LBM
    d_in = diameter / units.INCH
    rho = liquid_density / units.LBM_PER_FT3
    p_g = 0.0
    if wellhead_pressure is not None:
        p_g = wellhead_pressure / units.PSI - 14.696
        if p_g <= 0.0:
            msg = "wellhead_pressure must be above atmospheric pressure"
            raise InvalidInputError(msg)
    try:
        if wellhead_pressure is None:
            a_ft = 0.0149 * w**0.5253 * d_in**-0.2904 * api**0.2608 * gas_sg**4.4146 * rho**2.9303
        else:
            a_ft = (
                0.0063
                * w**0.4882
                * d_in**-0.3476
                * p_g**0.2219
                * api**0.2519
                * gas_sg**4.7240
                * rho**2.9150
            )
    except OverflowError:
        a_ft = math.inf
    distance = float(a_ft * units.FT)
    if not 0.0 < distance < math.inf:
        msg = (
            "the relaxation distance of Shiu and Beggs has no value that a number of the "
            f"computer can hold at a mass rate of {mass_rate:.4g} kg/s, a diameter of "
            f"{diameter:.4g} m, {api:.4g} °API, a gas gravity of {gas_sg:.4g} and a liquid of "
            f"{liquid_density:.4g} kg/m³: check them, with their units"
        )
        raise InvalidInputError(msg)
    return distance


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True)
class TemperatureProfile(Input):
    """Surrounding and flowing temperatures as functions of distance from the pipe inlet.

    The surrounding temperature runs from ``inlet_temperature`` at the inlet to
    ``outlet_temperature`` at the outlet:

    - in a **well** it is linear in elevation, a geothermal gradient
      ([BrillMukherjee1999]_ Eq. 2.104): points at the same depth have the same
      temperature, whatever the measured length of the well between them;
    - in a **level pipe**, and in one that runs **up and down**, it is linear in the
      distance along the pipe.

    A pipe is taken for a well when its net rise is at least half of the height it
    travels, up and down, over its sections. A pipe that only climbs, or only descends,
    is always one; so are a well whose horizontal part undulates and a well followed by
    a level flowline. A line over hills that ends near the elevation of its start is
    not: a profile in elevation would send its hills far beyond the two temperatures.
    In a well the surroundings stay within half of the temperature difference beyond
    either end.

    Without a ``relaxation_distance`` the fluid is at the surrounding temperature. With
    one, ``A``, the fluid of a well enters at the surrounding temperature and follows
    Ramey's solution [Ramey1962]_ section by section ([ShiuBeggs1980]_ Eq. 2):

    ``T(s) = T_e(s) + A g + (T(s_0) − T_e(s_0) − A g) e^{−(s − s_0)/A}``,

    where ``s`` is the distance from the inlet, ``s_0`` the start of the section,
    ``T_e`` the surrounding temperature and ``g`` the rate at which it falls per unit
    distance along the section: the geothermal gradient times the sine of the
    inclination ([BrillMukherjee1999]_ Eq. 2.113). In the first section that is
    ``T_e(s) + A g (1 − e^{−s/A})`` ([ShiuBeggs1980]_ Eq. 4). Each section has its
    own ``A``. The fluid of a pipe that is not a well is at the surrounding temperature.

    Attributes
    ----------
    inlet_temperature, outlet_temperature
        Surrounding temperature at the inlet and outlet, K.
    length
        Pipe length, m.
    rise
        Net elevation gain from inlet to outlet, m (0 for horizontal pipes).
    relaxation_distance
        Ramey relaxation distance, m: one value, or one for each section. ``None``
        means the fluid is always at the surrounding temperature.
    sections
        ``(length, rise)`` of each straight section of the pipe, from inlet to outlet,
        m. Default: one straight section, of ``length`` and ``rise``. See
        :meth:`for_pipe`.

    Examples
    --------
    A well of 1,500 m at 30° from the horizontal and then 1,000 m vertical, from 80 to
    30 °C. The change of inclination is 750 m above the inlet, of the 1,750 m the well
    rises, so the surroundings are there at 80 − 50 × 750/1750 °C:

    >>> import math
    >>> from rodlift import units
    >>> from rodlift.traverse import Pipe, PipeSection, TemperatureProfile
    >>> well = Pipe((
    ...     PipeSection(length=1500.0, inclination=math.radians(30.0), diameter=0.062),
    ...     PipeSection(length=1000.0, inclination=math.pi / 2, diameter=0.062),
    ... ))
    >>> profile = TemperatureProfile.for_pipe(
    ...     well, inlet_temperature=units.degc_to_k(80), outlet_temperature=units.degc_to_k(30))
    >>> round(float(units.k_to_degc(profile.surrounding(1500.0))), 2)
    58.57
    """

    _: KW_ONLY
    inlet_temperature: float = field(metadata=of_kind("temperature"))
    outlet_temperature: float = field(metadata=of_kind("temperature"))
    length: float = field(metadata=of_kind("length"))
    rise: float = field(default=0.0, metadata=of_kind("length"))
    relaxation_distance: float | tuple[float, ...] | None = field(
        default=None, metadata=of_kind("length")
    )
    sections: tuple[tuple[float, float], ...] | None = field(
        default=None, kw_only=True, metadata=of_kind("length", "length")
    )

    def __post_init__(self) -> None:
        number_field(self, "inlet_temperature", positive=True)
        number_field(self, "outlet_temperature", positive=True)
        number_field(self, "length", positive=True)
        number_field(self, "rise")
        count = 1
        if self.sections is not None:
            sections = tuple((float(length), float(rise)) for length, rise in self.sections)
            object.__setattr__(self, "sections", sections)
            self._check_sections(sections)
            count = len(sections)
        relaxation = self.relaxation_distance
        if relaxation is None:
            return
        if not _several(relaxation):
            number_field(self, "relaxation_distance", positive=True)
            return
        distances = tuple(
            require_number("relaxation_distance", a, finite=False) for a in relaxation
        )
        object.__setattr__(self, "relaxation_distance", distances)
        if len(distances) != count:
            msg = (
                "relaxation_distance takes one value, or one relaxation distance for each "
                f"section: got {len(distances)} for {count}"
            )
            raise InvalidInputError(msg)
        require_finite("relaxation_distance", distances, positive=True)

    def _check_sections(self, sections: tuple[tuple[float, float], ...]) -> None:
        if not sections:
            msg = "sections needs at least one (length, rise)"
            raise InvalidInputError(msg)
        for length, rise in sections:
            require_finite("section length", length, positive=True)
            require_finite("section rise", rise)
            if abs(rise) > length * (1.0 + 1e-9):
                msg = f"a section cannot rise more than its length: {rise!r} m in {length!r} m"
                raise InvalidInputError(msg)
        total = sum(length for length, _ in sections)
        if not math.isclose(total, self.length, rel_tol=1e-9):
            msg = f"the sections must add up to length: {total!r} m against {self.length!r} m"
            raise InvalidInputError(msg)
        net = sum(rise for _, rise in sections)
        if not math.isclose(net, self.rise, rel_tol=1e-9, abs_tol=1e-9 * self.length):
            msg = f"the sections must add up to rise: {net!r} m against {self.rise!r} m"
            raise InvalidInputError(msg)

    @classmethod
    def for_pipe(
        cls,
        pipe: Pipe,
        *,
        inlet_temperature: float,
        outlet_temperature: float,
        relaxation_distance: float | Sequence[float] | None = None,
    ) -> TemperatureProfile:
        """The profile along the sections of a pipe.

        Parameters
        ----------
        pipe
            The pipe, whose sections give the lengths and rises.
        inlet_temperature, outlet_temperature
            Surrounding temperature at the inlet and outlet, K.
        relaxation_distance
            Ramey relaxation distance, m: one value, or one for each section of the
            pipe. Default: ``None``, the fluid is at the surrounding temperature.

        Returns
        -------
        TemperatureProfile
            The profile, with the ``length``, ``rise`` and ``sections`` of the pipe.
        """
        return cls(
            inlet_temperature=inlet_temperature,
            outlet_temperature=outlet_temperature,
            length=pipe.length,
            rise=pipe.rise,
            # The profile makes a tuple of several values, and refuses text.
            relaxation_distance=cast("float | tuple[float, ...] | None", relaxation_distance),
            sections=tuple((s.length, s.rise) for s in pipe.sections),
        )

    def _walk(self) -> Iterator[_Section]:
        """The sections from the inlet, each with the temperatures at its start.

        Each is ``(last, start, length, t_e0, t_e1, ahead, relaxation)``: whether it is
        the last, the distance of its start (m), its length (m), the surrounding
        temperatures at its start and end (K), the fluid minus the surrounding
        temperature at its start (K) and the relaxation distance (m) or ``None``.
        """
        sections = self.sections or ((self.length, self.rise),)
        net = sum(rise for _, rise in sections)
        travelled = sum(abs(rise) for _, rise in sections)
        # A well: the surroundings follow the elevation. Otherwise, the distance.
        well = travelled > 0.0 and 2.0 * abs(net) >= travelled
        span = net if well else sum(length for length, _ in sections)
        relaxation = self.relaxation_distance if well else None
        t_in, t_out = self.inlet_temperature, self.outlet_temperature
        last = len(sections) - 1
        start = 0.0  # distance of the start of the section
        covered = 0.0  # elevation (or distance) of the end of the section
        t_e0 = t_in  # surrounding temperature at the start of the section
        ahead = 0.0  # fluid minus surrounding temperature at the start of the section
        for i, (length, rise) in enumerate(sections):
            covered += rise if well else length
            t_e1 = t_out if i == last else t_in + (t_out - t_in) * (covered / span)
            a = relaxation[i] if isinstance(relaxation, tuple) else relaxation
            yield (i == last, start, length, t_e0, t_e1, ahead, a)
            # The section crossed to its end.
            t_e, t = _section_at(length, length, t_e0, t_e1, ahead, a)
            start += length
            t_e0 = t_e1
            ahead = t - t_e

    def _check_distance(self, distance: FloatOrArray) -> None:
        """Refuse a distance that is not on the pipe (NaN included)."""
        slack = 1e-9 * self.length  # the sum of the sections, rounded
        if type(distance) is float:  # a traverse's: no NumPy
            if -slack <= distance <= self.length + slack:
                return
            first = distance
        else:
            inside = (distance >= -slack) & (distance <= self.length + slack)
            if np.all(inside):
                return
            first = float(np.asarray(distance)[~inside].flat[0])
        msg = (
            f"distance must be on the pipe, from 0 to {self.length!r} m from the inlet, "
            f"got {first!r}"
        )
        raise InvalidInputError(msg)

    def _temperatures(self, distance: float) -> tuple[float, float]:
        """Surrounding and fluid temperatures at ``distance`` m from the inlet, K."""
        self._check_distance(distance)
        for last, start, length, t_e0, t_e1, ahead, a in self._walk():
            # The section of the point: the first that ends at or beyond it.
            if last or distance <= start + length:
                return _section_at(distance - start, length, t_e0, t_e1, ahead, a)
        raise AssertionError  # pragma: no cover - the last section returns

    def _temperature_arrays(self, distance: FloatArray) -> tuple[FloatArray, FloatArray]:
        """:meth:`_temperatures` for an array of distances, with NumPy."""
        self._check_distance(distance)
        table = list(self._walk())
        start, length, t_e0, t_e1, ahead = (
            np.array([section[k] for section in table]) for k in range(1, 6)
        )
        i = np.searchsorted((start + length)[:-1], distance, side="left")
        along = distance - start[i]
        t_e = t_e0[i] + (t_e1[i] - t_e0[i]) * (along / length[i])
        if table[0][6] is None:
            return t_e, t_e.copy()
        a = np.array([section[6] for section in table])[i]
        decay = np.exp(-along / a)
        t = t_e + a * ((t_e0[i] - t_e1[i]) / length[i]) * (1.0 - decay) + ahead[i] * decay
        return t_e, t

    def _at(self, distance: ArrayLike, which: int) -> FloatOrArray:
        if type(distance) is float:  # a traverse's
            return self._temperatures(distance)[which]
        values = as_array(distance, "distance")
        if values.ndim == 0:
            return self._temperatures(float(values))[which]
        return self._temperature_arrays(values)[which]

    @overload
    def surrounding(self, distance: float) -> float: ...
    @overload
    def surrounding(self, distance: ArrayLike) -> FloatArray: ...
    def surrounding(self, distance: ArrayLike) -> FloatOrArray:
        """Surrounding temperature at ``distance`` m from the inlet, K.

        Parameters
        ----------
        distance
            Distance from the pipe inlet, measured along the pipe, m: one number or an
            array, from 0 to ``length``.

        Returns
        -------
        float or ndarray
            Surrounding (geothermal) temperature at that distance, K; a ``float`` for one
            distance.

        Raises
        ------
        InvalidInputError
            If a distance is not a number, or not on the pipe (NaN included).
        """
        return self._at(distance, 0)

    @overload
    def __call__(self, distance: float) -> float: ...
    @overload
    def __call__(self, distance: ArrayLike) -> FloatArray: ...
    def __call__(self, distance: ArrayLike) -> FloatOrArray:
        """Fluid temperature at ``distance`` m from the inlet, K.

        Parameters
        ----------
        distance
            Distance from the pipe inlet, measured along the pipe, m: one number or an
            array, from 0 to ``length``.

        Returns
        -------
        float or ndarray
            Fluid temperature at that distance, K; a ``float`` for one distance.

        Raises
        ------
        InvalidInputError
            If a distance is not a number, or not on the pipe (NaN included).
        """
        return self._at(distance, 1)


# A section of a profile, with the temperatures at its start (TemperatureProfile._walk).
_Section: TypeAlias = tuple[bool, float, float, float, float, float, float | None]


def _section_at(
    along: float, length: float, t_e0: float, t_e1: float, ahead: float, a: float | None
) -> tuple[float, float]:
    """Surrounding and fluid temperatures ``along`` m into a section, K."""
    t_e = t_e0 + (t_e1 - t_e0) * (along / length)
    t = t_e
    if a is not None:
        decay = math.exp(-along / a)
        t += a * ((t_e0 - t_e1) / length) * (1.0 - decay)
        if ahead != 0.0:
            t += ahead * decay
    return t_e, t
