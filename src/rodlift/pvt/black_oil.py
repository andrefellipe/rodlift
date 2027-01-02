"""Black-oil fluid model combining the oil, gas and water correlations.

:class:`BlackOil` describes a produced fluid (stock-tank oil, gas, water and their
ratios) plus the choice of correlations. :meth:`BlackOil.properties` evaluates every
phase property at given pressures and temperatures and returns a
:class:`FluidProperties` record, all in SI units.

Oil density and the split of the gas into free and dissolved gas follow Brill and
Mukherjee [BrillMukherjee1999]_, Secs. B.3.3-B.3.4 (Eqs. B-30 to B-35), also given by
Brill and Beggs [BrillBeggs1991]_, Secs. 2.9-2.10, pp. 2-28 to 2-30. Above the bubble
point the oil is compressed by the integral of its compressibility ([Trube1957]_,
[SpiveyValkoMcCain2007]_), which is not taken below that of the gas-free oil
([McCain1991]_, [Burgess2018]_, [Sharma1990]_), and its viscosity is not taken above that
of the gas-free oil ([Kouzel1965]_, [Fotias2022]_; see :meth:`BlackOil.properties`).

References
----------
.. [BrillBeggs1991] Brill, J.P. and Beggs, H.D. (1991). *Two-Phase Flow in Pipes*,
   6th ed. University of Tulsa.
.. [BrillMukherjee1999] Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in
   Wells*. SPE Monograph Vol. 17, Richardson, TX.
.. [Trube1957] Trube, A.S. (1957). "Compressibility of undersaturated hydrocarbon
   reservoir fluids." *Trans. AIME*, 210, 341-344.
.. [SpiveyValkoMcCain2007] Spivey, J.P., Valkó, P.P. and McCain, W.D. (2007).
   "Applications of the coefficient of isothermal compressibility to various reservoir
   situations with new correlations for each situation." *SPE Reservoir Evaluation &
   Engineering*, 10(1), 43-49. https://doi.org/10.2118/96415-PA
.. [McCain1991] McCain, W.D. Jr. (1991). "Reservoir-fluid property correlations: state
   of the art." *SPE Reservoir Engineering*, 6(2), 266-272.
   https://doi.org/10.2118/18571-PA
.. [Burgess2018] Burgess, W.A., Bamgbade, B.A. and Gamwo, I.K. (2018). "Experimental and
   predictive PC-SAFT modeling results for density and isothermal compressibility for
   two crude oil samples at elevated temperatures and pressures." *Fuel*, 218, 385-395.
   Accepted manuscript: https://www.osti.gov/biblio/1419429
.. [Sharma1990] Sharma, G.D. (1990). *Development of Effective Gas Solvents Including
   Carbon Dioxide for the Improved Recovery of West Sak Oil*. Final report
   DOE/FE/61114-2, University of Alaska Fairbanks (Tables 2 and 3).
   https://www.osti.gov/biblio/6934663
.. [Kouzel1965] Kouzel, B. (1965). "How pressure affects liquid viscosity." *Hydrocarbon
   Processing*, March 1965. Original not available: equation, constants and ranges as
   reproduced in [Fotias2022]_ (Tables 1 and 5).
.. [Fotias2022] Fotias, S.P., Georgakopoulos, A. and Gaganis, V. (2022). "Workflows to
   optimally select undersaturated oil viscosity correlations for reservoir flow
   simulations." *Energies*, 15(24), 9320. https://doi.org/10.3390/en15249320
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import KW_ONLY, dataclass, field, fields
from typing import Final, Generic, overload

import numpy as np

from rodlift import units
from rodlift._data import Input
from rodlift._deprecate import keyword_only_fields
from rodlift._interp import interp1, interp1_slope
from rodlift._kinds import of_kind
from rodlift._methods import resolve
from rodlift._report import collect, report
from rodlift._results import Result, frozen
from rodlift._typing import (
    ArrayLike,
    FloatArray,
    FloatOrArray,
    ValueT_co,
    as_array,
    is_one_number,
    to_output,
)
from rodlift._validate import (
    _P_MAX,
    _P_MIN,
    _T_MAX,
    _T_MIN,
    check_pressure,
    check_temperature,
    number_field,
    require_arguments,
    require_brine,
    require_finite,
    require_instance,
    require_number,
    require_shapes,
)
from rodlift.exceptions import (
    CorrelationDomainError,
    CorrelationRangeWarning,
    Diagnostic,
    InvalidInputError,
    RodliftError,
    RodliftWarning,
    UnitsWarning,
)
from rodlift.pvt import gas as _gas
from rodlift.pvt import oil as _oil
from rodlift.pvt import water as _water

__all__ = [
    "AIR_DENSITY_STANDARD",
    "WATER_DENSITY_STANDARD",
    "BlackOil",
    "Correlations",
    "FluidProperties",
    "PVTTable",
]

WATER_DENSITY_STANDARD: Final = 999.016
"""Density of pure water at 60 °F and 14.696 psia, kg/m³."""
AIR_DENSITY_STANDARD: Final = (
    units.P_STANDARD * _gas.AIR_MOLAR_MASS / (_gas.R_GAS * units.T_STANDARD)
)
"""Density of air at standard conditions (ideal gas), kg/m³."""

_MIN_GAS_SG: Final = 0.56
"""Lower bound for the gravity of the hydrocarbons in the free and in the dissolved gas
(pure methane is ≈0.554)."""
_NO_FREE_GAS: Final = 1e-12
"""Fraction of the produced gas below which the free gas is taken as none: what is left
of it by rounding when all the gas is in solution in the oil and in the water."""
_WATER_ALONE: Final = 1.0 - 1e-5
"""The water cut from which a liquid is water alone: what oil it has is a trace."""
_TABLE_GOR_TOLERANCE: Final = 0.01
"""Relative difference between a PVT table's Rs at its bubble point and the producing
GOR above which the two are reported as inconsistent."""
_TABLE_BO_RISE: Final = 1e-9
"""Relative rise of a PVT table's Bo between two pressures above its bubble point from
which the table is reported: an undersaturated oil is compressed, and anything above
rounding is a rise."""
_LEFT_TO_PROPERTIES: Final = (ArithmeticError, ValueError, TypeError, Warning, RodliftError)
"""What sends a single state from :meth:`BlackOil._single_state` back to
:meth:`BlackOil.properties`: an error of the fluid model, a warning that the caller
turned into an error, and what floats raise where arrays give ``inf`` or NaN (a division
by zero, an overflow, a complex power)."""


def _dissolved_sg_limit(
    total: float, free: FloatOrArray, dissolved: FloatOrArray, sgg: float, light: float
) -> FloatOrArray:
    """Gravity of the dissolved gas at which that of the free gas is ``light``.

    Eq. B-35 of Brill & Mukherjee (1999) solved for γ_gd (see
    :meth:`BlackOil._gas_gravities`); ``total``, ``free`` and ``dissolved`` are the gas
    per unit of produced liquid, and ``sgg`` the gravity of all of it.
    """
    return (total * sgg - light * free) / dissolved


def _free_gas_sg(
    total: float, free: FloatOrArray, dissolved: FloatOrArray, sgg: float, sggd: FloatOrArray
) -> FloatOrArray:
    """Gravity of the free gas by material balance (Eq. B-35 of Brill & Mukherjee 1999)."""
    return (total * sgg - dissolved * sggd) / free


def _states(pressure: ArrayLike, temperature: ArrayLike) -> tuple[FloatArray, FloatArray]:
    """The states of a call of :meth:`BlackOil.properties`, checked, as arrays of one shape."""
    require_shapes(pressure=pressure, temperature=temperature)
    p, t = np.broadcast_arrays(as_array(pressure, "pressure"), as_array(temperature, "temperature"))
    # Refused before anything is said of the units: a state that is not possible is
    # an error, and whoever turns warnings into errors is to see this one (#356).
    if np.any(p <= 0.0) or np.any(t <= 0.0):
        msg = "pressure (Pa, absolute) and temperature (K) must be positive"
        raise InvalidInputError(msg)
    check_pressure("pressure", pressure)
    check_temperature("temperature", temperature)
    return p, t


def _require_volume(liquid: str, fvf: FloatArray, p: FloatArray, t: FloatArray, why: str) -> None:
    """Refuse a state at which a liquid has no volume: its density has no value there.

    ``why`` names what gave the volume factor, and where it can come to this.
    """
    none = np.flatnonzero(np.ravel(fvf) <= 0.0)
    if none.size:
        first = none[0]
        msg = (
            f"no positive volume factor of the {liquid} at {p.ravel()[first]:.4g} Pa and "
            f"{t.ravel()[first]:.4g} K: {why}"
        )
        raise CorrelationDomainError(msg)


def _in_situ_density(
    sg: float, gas: FloatOrArray, gas_sg: FloatOrArray, fvf: FloatOrArray
) -> FloatOrArray:
    """Density of a liquid of standard gravity ``sg`` with its gas in solution, kg/m³.

    ``gas`` is the gas in solution (m³/m³), ``gas_sg`` its gravity and ``fvf`` the
    formation volume factor of the liquid.
    """
    return (WATER_DENSITY_STANDARD * sg + AIR_DENSITY_STANDARD * gas * gas_sg) / fvf


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True)
class Correlations(Input):
    """Choice of correlation for each black-oil property.

    See the corresponding functions in :mod:`rodlift.pvt.oil` for the options.

    Attributes
    ----------
    solution_gor
        Method for the solution gas-oil ratio and the bubble-point pressure
        (:func:`rodlift.pvt.oil.solution_gor`).
    oil_fvf
        Method for the saturated oil formation volume factor
        (:func:`rodlift.pvt.oil.saturated_oil_fvf`).
    oil_compressibility
        Method for the undersaturated oil compressibility
        (:func:`rodlift.pvt.oil.oil_compressibility`).
    dead_oil_viscosity
        Method for the dead-oil viscosity (:func:`rodlift.pvt.oil.dead_oil_viscosity`).
    live_oil_viscosity
        Method for the gas-saturated oil viscosity
        (:func:`rodlift.pvt.oil.live_oil_viscosity`).
    undersaturated_oil_viscosity
        Method for the oil viscosity above the bubble point
        (:func:`rodlift.pvt.oil.undersaturated_oil_viscosity`).
    """

    _: KW_ONLY
    solution_gor: _oil.SolutionGORMethod = "standing"
    oil_fvf: _oil.OilFVFMethod = "standing"
    oil_compressibility: _oil.OilCompressibilityMethod = "vazquez_beggs"
    dead_oil_viscosity: _oil.DeadOilViscosityMethod = "beggs_robinson"
    live_oil_viscosity: _oil.LiveOilViscosityMethod = "beggs_robinson"
    undersaturated_oil_viscosity: _oil.UndersaturatedViscosityMethod = "vazquez_beggs"

    def __post_init__(self) -> None:
        options = {
            "solution_gor": ("solution GOR", _oil.SolutionGORMethod),
            "oil_fvf": ("oil FVF", _oil.OilFVFMethod),
            "oil_compressibility": ("oil compressibility", _oil.OilCompressibilityMethod),
            "dead_oil_viscosity": ("dead-oil viscosity", _oil.DeadOilViscosityMethod),
            "live_oil_viscosity": ("live-oil viscosity", _oil.LiveOilViscosityMethod),
            "undersaturated_oil_viscosity": (
                "undersaturated viscosity",
                _oil.UndersaturatedViscosityMethod,
            ),
        }
        for name, (kind, literal) in options.items():
            # Unknown names fail here, not at the first evaluation; old spellings warn.
            object.__setattr__(self, name, resolve(kind, getattr(self, name), literal))


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True)
class PVTTable(Input):
    """Laboratory PVT data used instead of the Rs and Bo correlations.

    Values are interpolated linearly in pressure up to the bubble point (and
    extrapolated linearly below the first row). :class:`BlackOil` treats the oil above
    ``bubble_point`` as undersaturated: Rs is held at its bubble-point value, and Bo is
    interpolated only up to the last tabulated pressure (rows above the bubble point are
    measured undersaturated volumes), beyond which the oil is compressed by the integral
    of the oil-compressibility correlation from the last row (see
    :meth:`BlackOil.properties`). Rs is never taken below zero nor above the producing
    GOR of the fluid, and a pressure at which the extrapolated Bo is not positive is
    refused with :class:`~rodlift.exceptions.CorrelationDomainError`.

    Between the bubble point and the last row the compressibility of the oil is the
    slope of the table, ``−(1/Bo) dBo/dp`` of the interpolated Bo: constant but for the
    change of Bo between two rows, and with a step at each row. The pump chamber of
    :func:`rodlift.rodpump.simulate` compresses an oil taken in at the bubble point or
    above it along the same volumes. An oil taken in below it holds less gas than the oil
    of the rows, and is compressed by the oil-compressibility correlation: the results of
    a run step where its intake pressure passes the bubble point of the table, by as much
    as the two differ.

    A table is the oil at one temperature, that of the sample. Give it as ``temperature``,
    and at another temperature the chosen correlations of the fluid say how the oil
    differs from the table:

    * the gas in solution, by the ``solution_gor`` correlation: the oil holds at ``p`` what
      the table holds at the pressure where the correlation has the same Rs at the
      temperature of the table. The bubble point moves in the same way, and the rows above
      it stay as far above it;
    * the volume factor, by the ``oil_fvf`` correlation: that of the table is multiplied by
      the ratio of the correlation's at the two temperatures, for the same Rs;
    * the compression above the bubble point: that of the rows is multiplied by the ratio of
      the compressibilities of the gas-free oil at the two temperatures (API MPMS Chapter
      11.2.1; see :meth:`BlackOil.properties`).

    At its own temperature the oil is the table, to the last bit. Without a
    ``temperature`` the table is used as it is at every one, and
    :func:`~rodlift.traverse.pressure_traverse` reports that where the temperature changes
    by more than 10 K along the pipe. One table has one temperature: rodlift does not
    interpolate between the tables of several.

    The rows above the bubble point should be those of the undersaturated oil, whose
    volume factor falls with pressure, and the table should have a row at the bubble
    point: Bo is interpolated across it otherwise, and its peak is cut off. A table whose
    Bo rises above its bubble point is reported with a
    :class:`~rodlift.exceptions.RodliftWarning` when it is created; it is used as given,
    with a negative compressibility where Bo rises.

    The columns are kept as tuples of floats, whatever sequence of numbers they are given
    as, so that a change to the caller's array does not reach the table. Two tables
    compare by value: they are equal, and hash alike, when their columns, bubble points
    and temperatures are equal. Two fluids with equal tables are then equal, and a fluid
    equals its pickle and its deep copy.

    Attributes
    ----------
    pressure
        Absolute pressures, Pa.
    rs
        Solution gas-oil ratio at each pressure, m³/m³.
    bo
        Oil formation volume factor at each pressure, m³/m³.
    bubble_point
        Saturation pressure of the sample, Pa.
    temperature
        Temperature of the sample, K, or None to use the table as it is at every
        temperature.
    """

    _: KW_ONLY
    pressure: tuple[float, ...] = field(metadata=of_kind("pressure"))
    rs: tuple[float, ...] = field(metadata=of_kind("gas_oil_ratio"))
    bo: tuple[float, ...] = field(metadata=of_kind(None))
    bubble_point: float = field(metadata=of_kind("pressure"))
    temperature: float | None = field(default=None, metadata=of_kind("temperature"))

    def __post_init__(self) -> None:
        for name in ("pressure", "rs", "bo"):
            column = getattr(self, name)
            numbers = tuple(require_number(f"PVTTable.{name}", v, finite=False) for v in column)
            object.__setattr__(self, name, numbers)
        n = len(self.pressure)
        if n < 2 or len(self.rs) != n or len(self.bo) != n:
            msg = "PVTTable needs at least two points and equal-length columns"
            raise InvalidInputError(msg)
        if len(set(self.pressure)) != n:
            msg = "PVTTable pressures must be distinct"
            raise InvalidInputError(msg)
        require_finite("PVTTable.pressure", np.asarray(self.pressure, dtype=float), positive=True)
        require_finite("PVTTable.bo", np.asarray(self.bo, dtype=float), positive=True)
        require_finite("PVTTable.rs", np.asarray(self.rs, dtype=float))
        if min(self.rs) < 0.0:
            msg = f"PVTTable.rs must not be negative, got {min(self.rs)!r}"
            raise InvalidInputError(msg)
        number_field(self, "bubble_point", "PVTTable.bubble_point", positive=True)
        if self.temperature is not None:
            number_field(self, "temperature", "PVTTable.temperature", positive=True)
            check_temperature("PVTTable.temperature", self.temperature)
        # Above the bubble point the rows are those of an oil that is only compressed.
        order = np.argsort(self.pressure)
        rows = np.asarray(self.pressure, dtype=float)[order]
        above = rows > self.bubble_point
        pressure = np.concatenate(([self.bubble_point], rows[above]))
        bo = np.concatenate(
            (
                [float(interp1(self.bubble_point, self.pressure, self.bo))],
                np.asarray(self.bo, dtype=float)[order][above],
            )
        )
        rising = np.flatnonzero(np.diff(bo) > _TABLE_BO_RISE * bo[:-1])
        if rising.size:
            k = int(rising[0])
            report(
                f"PVTTable.bo rises with pressure above the bubble point, from {bo[k]:.6g} "
                f"at {pressure[k]:.6g} Pa to {bo[k + 1]:.6g} at {pressure[k + 1]:.6g} Pa. "
                "Rows above the bubble point are taken as those of the undersaturated oil, "
                "whose volume factor falls with pressure: check the bubble point and the "
                "rows, and give the table a row at the bubble point",
                RodliftWarning,
            )


def _moved_from(tab: PVTTable, t: FloatArray) -> float | None:
    """The temperature of a table from which it is moved to ``t``; None if it is used as it is."""
    own = tab.temperature
    return None if own is None or bool(np.all(t == own)) else own


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True, eq=False, repr=False)
class FluidProperties(Result, Generic[ValueT_co]):
    """Phase properties at one or more (pressure, temperature) states. SI units.

    A state whose pressure or temperature is NaN or infinite has NaN in every field.

    Every field is a ``float`` for one state and an array for an array of states. For a
    type checker the class is generic in the two: ``FluidProperties[float]`` is what
    :meth:`BlackOil.properties` returns for two numbers, and
    ``FluidProperties[FloatArray]`` for an array; ``FluidProperties`` alone holds one or
    the other.

    Attributes
    ----------
    bubble_point
        Bubble-point pressure of the oil at the producing GOR, Pa.
    rs
        Solution gas-oil ratio, m³/m³.
    bo
        Oil formation volume factor, m³/m³.
    oil_compressibility
        Isothermal compressibility of the undersaturated oil, ``−(1/Bo) dBo/dp``, 1/Pa:
        the correlation's value at the pressure, not taken below the compressibility of
        the gas-free (dead) oil, and joined to it for an oil with little or no gas (see
        :meth:`BlackOil.properties`). With a :class:`PVTTable` it is the slope of the
        table between the bubble point and the last row (at another temperature than that
        of the table, as :class:`PVTTable` says), and that value beyond. It is
        the slope of ``bo`` at every pressure above the bubble point. NaN where the oil
        is saturated.
    dead_oil_viscosity, oil_viscosity
        Dead-oil and in-situ oil viscosity, Pa·s. Above the bubble point the second is the
        chosen correlation's, not taken above the viscosity of the oil without its gas
        at the same pressure (see :meth:`BlackOil.properties`).
    oil_density
        In-situ oil density, kg/m³.
    rw
        Gas solubility in water, m³/m³.
    bw
        Water formation volume factor, m³/m³.
    water_viscosity
        Water viscosity, Pa·s.
    water_density
        In-situ water density, kg/m³, with the gas in solution in the water.
    free_gas_sg, dissolved_gas_sg
        Specific gravities (air = 1) of the free gas and of the gas in solution in the
        oil and in the water. Both are that of the produced gas where there is no free
        gas.
    z
        Free-gas compressibility factor.
    bg
        Gas formation volume factor, m³/m³.
    gas_viscosity
        Free-gas viscosity, Pa·s.
    gas_density
        Free-gas density, kg/m³.
    """

    _: KW_ONLY
    bubble_point: ValueT_co = field(metadata=of_kind("pressure"))
    rs: ValueT_co = field(metadata=of_kind("gas_oil_ratio"))
    bo: ValueT_co = field(metadata=of_kind(None))
    oil_compressibility: ValueT_co = field(metadata=of_kind("compressibility"))
    dead_oil_viscosity: ValueT_co = field(metadata=of_kind("viscosity"))
    oil_viscosity: ValueT_co = field(metadata=of_kind("viscosity"))
    oil_density: ValueT_co = field(metadata=of_kind("density"))
    rw: ValueT_co = field(metadata=of_kind("gas_oil_ratio"))
    bw: ValueT_co = field(metadata=of_kind(None))
    water_viscosity: ValueT_co = field(metadata=of_kind("viscosity"))
    water_density: ValueT_co = field(metadata=of_kind("density"))
    free_gas_sg: ValueT_co = field(metadata=of_kind(None))
    dissolved_gas_sg: ValueT_co = field(metadata=of_kind(None))
    z: ValueT_co = field(metadata=of_kind(None))
    bg: ValueT_co = field(metadata=of_kind(None))
    gas_viscosity: ValueT_co = field(metadata=of_kind("viscosity"))
    gas_density: ValueT_co = field(metadata=of_kind("density"))


def _pass_on(reports: Iterable[Diagnostic], *, ranges: bool = True) -> None:
    """Report again, to the caller of the fluid, what its correlations reported.

    Without ``ranges``, all but what they said of their ranges: that is noise for a phase
    that the fluid does not have, whose properties are there for completeness only.
    """
    for said in reports:
        if ranges or not issubclass(said.category, CorrelationRangeWarning):
            report(said.message, said.category)


_PROPERTY_FIELDS: Final = tuple(f.name for f in fields(FluidProperties))
"""The fields of :class:`FluidProperties`, in the order the path for one state computes them."""


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True)
class BlackOil(Input):
    """A produced black-oil fluid.

    Attributes
    ----------
    api
        Stock-tank oil gravity, °API.
    gas_sg
        Specific gravity (air = 1) of the total gas liberated from the oil, with its
        non-hydrocarbon components.
    gor
        Producing gas-oil ratio, standard m³ of gas per standard m³ of oil.
    water_cut
        Water fraction of the produced liquid at standard conditions, from 0 to 1. With
        1 the fluid is water alone: it produces no gas (``gor`` is per volume of oil),
        and the properties of the oil and of the gas are reported for completeness
        only, without their range warnings. From 0.99999 the oil is a trace, and its
        range warnings are left out as well.
    water_sg
        Specific gravity of the water relative to pure water at 60 °F, 1 or more. Its
        dissolved solids are found from it (see :func:`rodlift.pvt.water.salinity_ppm`).
    y_n2, y_co2, y_h2s
        Mole fractions of nitrogen, carbon dioxide and hydrogen sulfide in the gas. The
        free gas has the same fractions at every pressure.
    separator
        Separator conditions at which ``gas_sg`` was measured.
    correlations
        Correlation choices.
    pour_point
        Oil pour point, K. Needed by the dead-oil viscosity method
        ``"egbogah_ng_pour_point"`` and refused with any other, which would not use it.
    viscosity_reference
        Measured dead-oil viscosities ``((T_K, μ), ...)``, in Pa·s: two points at
        different temperatures for the method ``"astm_d341"``, one for ``"singh"``
        (see :func:`rodlift.pvt.oil.dead_oil_viscosity`). The method is chosen in
        ``correlations``; measured points are refused with a method that would not use
        them, so that they are never ignored silently, and ``"astm_d341"`` refuses a
        point below 0.21 cSt (2.1 × 10⁻⁷ m²/s), where its equation ends, and two points
        of which the hotter is not the less viscous. ``"singh"`` refuses a point through
        which its equation has no curve: one at or below 0.135 cSt, and one measured
        above 100 °F (310.93 K) with more than the highest viscosity of the equation at
        that temperature. An empty tuple is no reference, as ``None``.
    viscosity_reference_kinematic
        Whether ``viscosity_reference`` holds kinematic viscosities (m²/s).
    pvt_table
        Laboratory data replacing the Rs/Bo correlations and the bubble point. When the
        table has a temperature, those correlations say what changes from it to another
        (see :class:`PVTTable`). The Rs of the table at its bubble point should equal
        ``gor``; a difference of more than 1 % is reported with a
        :class:`~rodlift.exceptions.RodliftWarning` when the fluid is created (Rs is
        limited to ``gor`` in any case).

    Raises
    ------
    InvalidInputError
        If a value is outside its range, ``water_sg`` below 1 included; if
        ``separator``, ``correlations`` or ``pvt_table`` is not an object of its class;
        if the fluid produces gas and its
        non-hydrocarbon components alone weigh as much as the gas or more
        (``0.967 y_n2 + 1.52 y_co2 + 1.18 y_h2s >= gas_sg``); or if
        ``viscosity_reference`` or ``pour_point`` does not match the dead-oil viscosity
        method of ``correlations`` (missing where the method needs it, or given where
        the method would not use it); or, with the method ``"astm_d341"``, if a point
        of ``viscosity_reference`` is below 0.21 cSt (2.1 × 10⁻⁷ m²/s) or the hotter of
        its two points is not the less viscous.

    Warns
    -----
    CorrelationRangeWarning
        If the fluid produces gas and the hydrocarbon part of that gas is lighter than
        methane: ``gas_sg`` is the gravity of the whole gas, and the gravity of the
        hydrocarbons alone given with the fractions of the other components has their
        weight taken off twice (see
        :func:`rodlift.pvt.gas.pseudo_critical_properties`). It is said once, here, and
        not at each evaluation. If the fluid has water and ``water_sg`` is above 1.1882,
        where its dissolved solids pass the 24 % at which Frick's chart of the brine
        viscosity ends, and above 1.2071, where they pass the 26 % of the chart of brine
        density from which they are found: here too, once. Also if a point of
        ``viscosity_reference`` is above 2 × 10⁷ cSt (20 m²/s) with the method
        ``"astm_d341"``, the highest viscosity of its equation: here, and at each
        evaluation.
    RodliftWarning
        If the Rs of ``pvt_table`` at its bubble point and ``gor`` differ by more than
        1 %.

    Examples
    --------
    >>> from rodlift import units
    >>> from rodlift.pvt import BlackOil
    >>> fluid = BlackOil(api=30.0, gas_sg=0.75, gor=units.scf_per_stb_to_m3_per_m3(500))
    >>> props = fluid.properties(pressure=10e6, temperature=units.degf_to_k(180))
    >>> round(props.bo, 3)
    1.177
    >>> round(props.rs, 2), round(props.oil_density, 1)
    (47.88, 784.7)
    >>> round(fluid.bubble_point(units.degf_to_k(180)) / 1e6, 3)
    16.855

    Measured dead-oil viscosities, with the method that uses them:

    >>> from rodlift.pvt import Correlations
    >>> measured = BlackOil(
    ...     api=30.0,
    ...     gas_sg=0.75,
    ...     gor=0.0,
    ...     viscosity_reference=((300.0, 0.5), (350.0, 0.1)),
    ...     correlations=Correlations(dead_oil_viscosity="astm_d341"),
    ... )
    >>> round(float(measured.properties(1e7, 350.0).dead_oil_viscosity), 6)
    0.1
    """

    _: KW_ONLY
    api: float = field(metadata=of_kind(None))
    gas_sg: float = field(metadata=of_kind(None))
    gor: float = field(metadata=of_kind("gas_oil_ratio"))
    water_cut: float = field(default=0.0, metadata=of_kind("fraction"))
    water_sg: float = field(default=1.07, metadata=of_kind(None))
    y_n2: float = field(default=0.0, metadata=of_kind("fraction"))
    y_co2: float = field(default=0.0, metadata=of_kind("fraction"))
    y_h2s: float = field(default=0.0, metadata=of_kind("fraction"))
    separator: _oil.Separator = field(default_factory=_oil.Separator)
    correlations: Correlations = field(default_factory=Correlations)
    pour_point: float | None = field(default=None, metadata=of_kind("temperature"))
    viscosity_reference: tuple[tuple[float, float], ...] | None = field(
        default=None,
        metadata=of_kind(
            "temperature",
            "viscosity",
            when=("viscosity_reference_kinematic", ("temperature", "kinematic_viscosity")),
        ),
    )
    viscosity_reference_kinematic: bool = False
    pvt_table: PVTTable | None = None

    def __post_init__(self) -> None:
        number_field(self, "api", positive=True)
        number_field(self, "gas_sg", positive=True)
        require_brine("water_sg", number_field(self, "water_sg"))
        number_field(self, "gor")
        require_instance("separator", self.separator, _oil.Separator)
        require_instance("correlations", self.correlations, Correlations)
        if self.pvt_table is not None:
            require_instance("pvt_table", self.pvt_table, PVTTable)
        for name in ("water_cut", "y_n2", "y_co2", "y_h2s"):
            number_field(self, name, finite=False)
        impurities = (self.y_n2, self.y_co2, self.y_h2s)
        if (
            not all(math.isfinite(y) and 0.0 <= y < 1.0 for y in impurities)
            or sum(impurities) >= 1.0
        ):
            msg = "y_n2, y_co2 and y_h2s must be in [0, 1) and sum to less than 1"
            raise InvalidInputError(msg)
        if not 0.0 <= self.water_cut <= 1.0:
            msg = "water_cut must be in [0, 1]"
            raise InvalidInputError(msg)
        if self.gor < 0.0:
            msg = "gor must be non-negative"
            raise InvalidInputError(msg)
        sg_hc = None
        if self._produces_gas:
            composition = (as_array(x) for x in (self.gas_sg, *impurities))
            sg_hc = as_array(_gas._hydrocarbon_sg(*composition))
            _gas._require_hydrocarbon_sg(sg_hc)
        self._check_viscosity_data()

        # Every refusal is above and every report below: the caller hears nothing of a
        # fluid that is not created.
        if self.water_cut > 0.0:  # a fluid without water says nothing of its range
            salt_pct = _water._salt_percent(self.water_sg)
            for limit in (_water._SOLIDS_VISCOSITY_CHART, _water._SOLIDS_DENSITY_CHART):
                _water._report_solids(self.water_sg, salt_pct, limit)
        if sg_hc is not None:
            _gas._report_hydrocarbon_sg(sg_hc)
        if self.pour_point is not None:
            check_temperature("pour_point", self.pour_point)
        if self.pvt_table is not None:
            tab = self.pvt_table
            rs_b = float(interp1(tab.bubble_point, tab.pressure, tab.rs))
            if abs(rs_b - self.gor) > _TABLE_GOR_TOLERANCE * max(rs_b, self.gor):
                report(
                    f"the PVT table gives Rs = {rs_b:.6g} m³/m³ at its bubble point but "
                    f"the producing GOR is {self.gor:.6g} m³/m³; Rs is limited to the "
                    "range from 0 to the producing GOR",
                    RodliftWarning,
                )

    def _check_viscosity_data(self) -> None:
        """Refuse measured viscosity data that the chosen correlation would not use.

        Measured viscosities and a pour point are used by three of the dead-oil
        viscosity methods only. Given to a fluid with another method they would be
        ignored without a word, and the correlation's value returned in their place.
        """
        if self.viscosity_reference is not None and len(self.viscosity_reference) == 0:
            object.__setattr__(self, "viscosity_reference", None)  # no point, no reference
        method = self.correlations.dead_oil_viscosity
        points = _oil._REFERENCE_POINTS.get(method, 0)
        given = 0 if self.viscosity_reference is None else len(self.viscosity_reference)
        if given != points:
            if points == 0:
                msg = (
                    f"viscosity_reference is not used by the dead-oil viscosity method "
                    f"{method!r}: choose Correlations(dead_oil_viscosity='astm_d341') for "
                    "two measured points or 'singh' for one, or leave it out"
                )
            else:
                msg = (
                    f"the dead-oil viscosity method {method!r} uses {points} measured "
                    f"point(s) in viscosity_reference, got {given}"
                )
            raise InvalidInputError(msg)
        if self.viscosity_reference is not None:
            measured = _oil._check_reference_points("viscosity_reference", self.viscosity_reference)
            object.__setattr__(self, "viscosity_reference", measured)
            if method == "astm_d341":
                _oil._check_astm_points(
                    self.viscosity_reference, self.api, self.viscosity_reference_kinematic
                )
            else:  # "singh", the other method that uses measured points
                _oil._check_singh_point(
                    self.viscosity_reference, self.api, self.viscosity_reference_kinematic
                )
        if self.viscosity_reference_kinematic and self.viscosity_reference is None:
            msg = "viscosity_reference_kinematic is set, but there is no viscosity_reference"
            raise InvalidInputError(msg)
        uses_pour_point = method == "egbogah_ng_pour_point"
        if (self.pour_point is not None) != uses_pour_point:
            msg = (
                f"the dead-oil viscosity method {method!r} needs pour_point"
                if uses_pour_point
                else f"pour_point is not used by the dead-oil viscosity method {method!r}: "
                "choose Correlations(dead_oil_viscosity='egbogah_ng_pour_point'), or leave "
                "it out"
            )
            raise InvalidInputError(msg)
        if self.pour_point is not None:
            number_field(self, "pour_point", positive=True)

    @property
    def oil_sg(self) -> float:
        """Stock-tank oil specific gravity (water = 1)."""
        return 141.5 / (131.5 + self.api)

    @property
    def _produces_oil(self) -> bool:
        """Whether there is oil in the produced liquid (it is not water alone)."""
        return self.water_cut < 1.0

    @property
    def _is_water_alone(self) -> bool:
        """Whether the produced liquid is water, with a trace of oil at most."""
        return self.water_cut >= _WATER_ALONE

    @property
    def _produces_gas(self) -> bool:
        """Whether the fluid produces gas: the GOR is per volume of oil."""
        return self.gor > 0.0 and self._produces_oil

    @property
    def _lightest_gas_sg(self) -> float:
        """Gravity of the lightest gas that the fluid can hold, free or in solution.

        Brill & Mukherjee (1999), Eqs. B-33 and B-34, and Brill & Beggs (1991), p. 2-28,
        bound the gravity of the free and of the dissolved gas below by 0.56, that of
        methane, the lightest component of a natural gas. :meth:`properties` gives the
        free gas the non-hydrocarbon fractions of the produced gas, so the bound is on
        its hydrocarbons: ``0.56 (1 − Σy) + 0.967 y_N2 + 1.52 y_CO2 + 1.18 y_H2S``,
        which is 0.56 without them (0.635 with 2 % N₂, 5 % CO₂ and 3 % H₂S). A produced
        gas lighter than that cannot be split into a lighter and a heavier gas within
        the bounds: its own gravity is then the bound, and both parts have it.
        """
        y = self.y_n2 + self.y_co2 + self.y_h2s
        inert = float(_gas._inert_sg(self.y_n2, self.y_co2, self.y_h2s))
        return min(_MIN_GAS_SG * (1.0 - y) + inert, self.gas_sg)

    @overload
    def bubble_point(self, temperature: float) -> float: ...
    @overload
    def bubble_point(self, temperature: ArrayLike) -> FloatArray: ...
    def bubble_point(self, temperature: ArrayLike) -> FloatOrArray:
        """Bubble-point pressure of the oil at the producing GOR, Pa.

        Returns standard pressure when the oil carries no gas, or when the correlation
        gives less (e.g. Standing's at a few scf/STB, where it turns negative). With a
        ``pvt_table`` it is the bubble point of the table, moved with the temperature when
        the table has one (see :class:`PVTTable`), and the same at every temperature when
        it has none.

        Parameters
        ----------
        temperature
            Temperature, K (scalar or array).

        Returns
        -------
        float or ndarray
            Bubble-point pressure, Pa (absolute), with the shape of ``temperature``.

        Raises
        ------
        InvalidInputError
            If a temperature is not positive and finite, or if Kartoatmodjo & Schmidt is
            given a ``separator`` at 0 °F (255.37 K) or below.
        CorrelationDomainError
            If Vazquez & Beggs or Kartoatmodjo & Schmidt is given a ``separator`` at which
            the gas gravity that it corrects to 100 psig is not positive.

        Warns
        -----
        UnitsWarning
            If a temperature is outside 200 to 700 K, as one in °C or °F would be.
        CorrelationRangeWarning
            If the oil is outside the range of its solution-GOR correlation: a gas mole
            fraction beyond the end of Lasater's chart, for example.

        Examples
        --------
        >>> from rodlift import units
        >>> from rodlift.pvt import BlackOil
        >>> fluid = BlackOil(api=30.0, gas_sg=0.75, gor=units.scf_per_stb_to_m3_per_m3(500))
        >>> round(fluid.bubble_point(units.degf_to_k(180)) / 1e6, 3)
        16.855
        """
        require_arguments(temperature=temperature)
        return to_output(self._bubble_point(as_array(temperature, "temperature")))

    def _bubble_point_at(self, t: FloatArray) -> FloatArray:
        """The bubble point at temperatures that the caller has checked.

        :meth:`properties` and the pump chamber refuse a temperature that is not positive
        and say that one looks like °C or °F before they come here: the check of
        :meth:`bubble_point` would say it a second time. A subclass may have changed
        :meth:`bubble_point`, as any part of what the fluid does: it is asked through that
        method, and what the method says of the units is not passed on.
        """
        if type(self) is BlackOil:
            return self._bubble_point(t)
        with collect() as said:
            pb = as_array(self.bubble_point(t))
        _pass_on(report for report in said if not issubclass(report.category, UnitsWarning))
        return pb

    def _bubble_point(self, t: FloatArray) -> FloatArray:
        """What :meth:`bubble_point` computes, without its check of the temperature."""
        if self.pvt_table is not None:
            return self._table_bubble_point(self.pvt_table, t)
        if self.gor <= 0.0:
            return np.full(t.shape, units.P_STANDARD)
        pb = _oil._bubble_point_pressure(
            self.gor,
            t,
            self.api,
            self.gas_sg,
            method=self.correlations.solution_gor,
            separator=self.separator,
        )
        return as_array(np.maximum(as_array(pb), units.P_STANDARD))

    # ------------------------------------------------------------------ #
    # A laboratory table at another temperature than its own (see PVTTable)
    def _correlated_shift(
        self, tab: PVTTable, p: FloatArray, t: FloatArray | float, other: FloatArray | float
    ) -> FloatArray:
        """What to add to ``p`` at ``t`` for the pressure of the same Rs at ``other``.

        By the chosen correlation, whose Rs is not limited to the GOR here. It is 0 at the
        same temperature, to the last bit, and for a table of an oil without gas.
        """
        if not any(tab.rs):
            return np.zeros(p.shape)
        c = self.correlations
        oil = self.api, self.gas_sg
        rs = _oil._solution_gor(p, t, *oil, method=c.solution_gor, separator=self.separator)
        at_other, at_t = (
            _oil._bubble_point_pressure(
                rs, each, *oil, method=c.solution_gor, separator=self.separator
            )
            for each in (other, t)
        )
        return as_array(at_other) - as_array(at_t)

    def _table_bubble_point(self, tab: PVTTable, t: FloatArray) -> FloatArray:
        """Bubble point of the oil of a table at ``t``."""
        pb = np.full(t.shape, tab.bubble_point)
        own = _moved_from(tab, t)
        if own is None:
            return pb
        moved = pb + self._correlated_shift(tab, pb, own, t)
        return as_array(np.maximum(moved, min(tab.bubble_point, units.P_STANDARD)))

    def _table_pressures(
        self, tab: PVTTable, own: float, p: FloatArray, t: FloatArray, pb: FloatArray
    ) -> tuple[FloatArray, FloatArray]:
        """Where a table of the temperature ``own`` is read for ``p`` at ``t``.

        The second pressure is the bubble point of the table, which stands for ``pb``. Below
        it the table is read where the oil has the same Rs, by the correlation; above it, as
        far above the bubble point as the state is.
        """
        row_b = np.full(pb.shape, tab.bubble_point)
        same_rs = p + self._correlated_shift(tab, np.minimum(p, pb), t, own)
        return np.where(p < pb, np.clip(same_rs, 0.0, row_b), p - (pb - row_b)), row_b

    def _table_expansion(
        self, own: float, t: FloatArray, rs: FloatArray, compression: FloatArray
    ) -> tuple[FloatArray, FloatArray]:
        """What takes the Bo of a table of the temperature ``own`` to ``t``, and its slope.

        The first number multiplies Bo: the ratio of the correlation's volume factors of the
        oil saturated with ``rs``, and above the bubble point what the ``compression`` of the
        table, its Bo over that at its bubble point, changes by. The second multiplies the
        compressibility of the rows: the ratio of the compressibilities of the gas-free oil.
        """
        c = self.correlations
        bo, bo_own = (
            as_array(
                _oil._saturated_oil_fvf(
                    rs, each, self.api, self.gas_sg, method=c.oil_fvf, separator=self.separator
                )
            )
            for each in (t, own)
        )
        dead, dead_own = (
            _oil._dead_oil_compressibility_field(units.k_to_degf(each), self.api)
            for each in (t, own)
        )
        ratio = dead / dead_own
        return bo / bo_own * np.power(compression, ratio - 1.0), ratio

    def _last_row(self, tab: PVTTable, bubble_point: float) -> float:
        """Pressure of the last row of a table whose bubble point is ``bubble_point``."""
        last = max(tab.pressure)
        return last if tab.temperature is None else last + (bubble_point - tab.bubble_point)

    # ------------------------------------------------------------------ #
    def _undersaturated_co(
        self,
        p: FloatArray,
        reference: FloatArray,
        bubble_point: FloatArray,
        t: FloatArray,
        rs: FloatArray | float,
        undersaturated: bool,
    ) -> tuple[FloatArray, FloatArray]:
        """Compressibility of an undersaturated oil and its integral from ``reference``.

        The oil has the solution GOR ``rs`` and the bubble point ``bubble_point``. Returns
        its compressibility at ``p`` and the integral of it from ``reference`` (the bubble
        point, or the last row of a PVT table) to ``p`` (dimensionless, 0 at and below
        ``reference``): the volume factor at ``p`` is that at ``reference`` times
        ``exp(−integral)``. The law is that of
        :func:`rodlift.pvt.oil._undersaturated_compression`. It is evaluated everywhere,
        but it only matters above the bubble point: what the correlation reports of its
        range is passed on only if ``undersaturated`` (some state is). The pump chamber
        compresses its oil with this method too.
        """
        with collect() as said:
            co, integral = _oil._undersaturated_compression(
                p,
                reference,
                bubble_point,
                t,
                self.api,
                self.gas_sg,
                rs,
                method=self.correlations.oil_compressibility,
                separator=self.separator,
            )
        if undersaturated:
            _pass_on(said)
        return co, integral

    def _rs_bo_table(
        self,
        tab: PVTTable,
        p: FloatArray,
        t: FloatArray,
        pb: FloatArray,
    ) -> tuple[FloatArray, ...]:
        """Rs, Bo and co from laboratory data (see :class:`PVTTable`).

        The pump chamber takes the Bo of an oil admitted above the bubble point from here.
        """
        saturated = p < pb
        # The pressures at which the table is read for p and for pb: these themselves,
        # unless the table has another temperature.
        own = _moved_from(tab, t)
        row, row_b = (p, pb) if own is None else self._table_pressures(tab, own, p, t, pb)
        # Rs is held at its bubble-point value, within what the fluid produces.
        rs = np.clip(interp1(np.minimum(row, row_b), tab.pressure, tab.rs), 0.0, self.gor)
        # Bo: the table up to its last row or the bubble point, whichever is higher;
        # beyond that the oil is compressed from there, as on the correlation path.
        top = np.maximum(row_b, max(tab.pressure))
        p_top = top + (pb - row_b)
        beyond = p >= p_top
        measured = np.minimum(row, top)
        bo_top = interp1(measured, tab.pressure, tab.bo)
        why = "the PVT table, extrapolated beyond its rows, gives none there"
        _require_volume("oil", bo_top, p, t, why)
        rs_b = np.clip(interp1(row_b, tab.pressure, tab.rs), 0.0, self.gor)
        co, compression = self._undersaturated_co(p, p_top, pb, t, rs_b, bool(np.any(beyond)))
        # Up to the last row the oil follows the measured volumes, and its
        # compressibility is their slope; the correlation's is that of ``bo`` beyond.
        co_row = -interp1_slope(measured, tab.pressure, tab.bo) / bo_top
        bo = bo_top * np.exp(-compression)  # compression is 0 up to p_top
        if own is not None:
            bo_b = np.where(saturated, bo_top, interp1(row_b, tab.pressure, tab.bo))
            _require_volume("oil", bo_b, pb, t, why)
            expansion, ratio = self._table_expansion(own, t, rs, bo_top / bo_b)
            bo, co_row = bo * expansion, co_row * ratio
        co = np.where(beyond, co, co_row)
        return rs, bo, np.where(saturated, np.nan, co)

    def _rs_bo(self, p: FloatArray, t: FloatArray, pb: FloatArray) -> tuple[FloatArray, ...]:
        """Rs, Bo and co for saturated and undersaturated states."""
        c = self.correlations
        if self.pvt_table is not None:
            return self._rs_bo_table(self.pvt_table, p, t, pb)

        saturated = p < pb
        if self.gor <= 0.0:
            # No gas: the oil is the dead oil that any fluid leaves at atmospheric
            # pressure, its bubble point, and is compressed above it.
            rs_sat = np.zeros(p.shape)
        else:
            # Evaluated at min(p, pb): only the saturated values are used, and
            # correlations should not warn about pressures above the bubble point.
            rs_sat = as_array(
                _oil._solution_gor(
                    np.minimum(p, pb),
                    t,
                    self.api,
                    self.gas_sg,
                    method=c.solution_gor,
                    separator=self.separator,
                )
            )
            rs_sat = np.clip(rs_sat, 0.0, self.gor)
        bo_sat = as_array(
            _oil._saturated_oil_fvf(
                rs_sat, t, self.api, self.gas_sg, method=c.oil_fvf, separator=self.separator
            )
        )
        co, compression = self._undersaturated_co(p, pb, pb, t, self.gor, bool(np.any(~saturated)))
        bob = as_array(
            _oil._saturated_oil_fvf(
                self.gor, t, self.api, self.gas_sg, method=c.oil_fvf, separator=self.separator
            )
        )
        bo_under = bob * np.exp(-compression)  # compression is 0 up to the bubble point
        rs = np.where(saturated, rs_sat, self.gor)
        bo = np.where(saturated, bo_sat, bo_under)
        co = np.where(saturated, np.nan, co)
        return rs, bo, co

    def _gas_gravities(self, rs: FloatArray, rw: FloatArray) -> tuple[FloatArray, FloatArray]:
        """Free and dissolved gas gravity by material balance (dissolved gas: Katz).

        Brill & Mukherjee (1999), Sec. B.3.4, p. 109: the dissolved-gas gravity γ_gd
        comes from Katz's chart (Fig. B-10), bounded below by the total-gas gravity
        γ_gt and by 0.56 (Eq. B-33); the free-gas gravity follows from the material
        balance ``γ_gf = (R_p γ_gt − R_s γ_gd)/(R_p − R_s)`` (Eq. B-35) and must satisfy
        ``γ_gt ≥ γ_gf ≥ 0.56`` (Eq. B-34). Brill & Beggs (1991), pp. 2-28 to 2-29, give
        the same bounds and balance. Here the dissolved gas also includes the gas in
        solution in water (R_w), which has the gravity γ_gd too, and the bound of 0.56,
        the gravity of methane, is that of methane with the non-hydrocarbon components
        of the fluid, γ_min (:attr:`_lightest_gas_sg`).

        Neither book gives an upper bound on γ_gd, so Katz's value can make
        ``R_s γ_gd > R_p γ_gt − γ_min (R_p − R_s)``: Eq. B-35 then yields γ_gf < γ_min,
        and clipping γ_gf to γ_min would create gas mass. It also makes the oil density
        of Eq. B-30 (with γ_gd) jump at the bubble point, where Eq. B-31 uses γ_gt. To
        satisfy Eqs. B-33 to B-35 together, γ_gd is limited to the largest value for
        which Eq. B-35 gives γ_gf ≥ γ_min. That limit tends to γ_gt as R_s → R_p, so
        γ_gd and the oil density are continuous at the bubble point. (γ_gf may still
        step there: just below pb the vanishing first gas is the lightest allowed, above
        pb there is no free gas and γ_gt is reported.) Where there is no free gas, above
        the bubble point or where the water holds what the oil does not, all the gas is
        in solution with the gravity γ_gt, which is reported for both.
        """
        fw = self.water_cut
        fo = 1.0 - fw
        sgg = self.gas_sg
        light = self._lightest_gas_sg
        total = fo * self.gor  # total gas, per unit of produced liquid
        dissolved = rs * fo + rw * fw  # gas in solution in oil and water
        free = total - dissolved
        sggd = as_array(_oil._dissolved_gas_sg_katz(self.api, rs))
        # Eq. B-33: γ_gd ≥ γ_gt, which is not below γ_min.
        sggd = np.maximum(sggd, sgg)
        # Material-balance limit so that Eq. B-35 gives γ_gf ≥ γ_min (Eq. B-34).
        safe = np.where(dissolved > 0.0, dissolved, 1.0)
        limit = _dissolved_sg_limit(total, free, safe, sgg, light)
        sggd_max = np.where(dissolved > 0.0, limit, np.inf)
        sggd = np.minimum(sggd, np.maximum(sggd_max, sgg))
        no_free = free <= _NO_FREE_GAS * total
        den = np.where(no_free, 1.0, free)
        # Eq. B-34: γ_gt ≥ γ_gf ≥ γ_min. Given the limit above this only guards round-off.
        balance = _free_gas_sg(total, den, dissolved, sgg, sggd)
        sggf = np.maximum(np.minimum(balance, sgg), light)
        sggf = np.where(no_free, sgg, sggf)
        sggd = np.where(no_free, sgg, sggd)
        return sggf, sggd

    def _gas_gravities_point(self, rs: float, rw: float) -> tuple[float, float]:
        """:meth:`_gas_gravities` for one state: the same balance, with comparisons.

        Each comparison keeps a NaN as ``np.maximum`` and ``np.minimum`` do.
        """
        fw = self.water_cut
        fo = 1.0 - fw
        sgg = self.gas_sg
        total = fo * self.gor
        dissolved = rs * fo + rw * fw
        free = total - dissolved
        if free <= _NO_FREE_GAS * total:
            return float(sgg), float(sgg)
        light = self._lightest_gas_sg
        sggd = float(_oil._katz_field(self.api, rs / units.SCF_PER_STB))
        sggd = sgg if sggd < sgg else sggd
        if dissolved > 0.0:
            limit = float(_dissolved_sg_limit(total, free, dissolved, sgg, light))
            limit = sgg if limit < sgg else limit
            sggd = limit if limit < sggd or math.isnan(limit) else sggd
        sggf = float(_free_gas_sg(total, free, dissolved, sgg, sggd))
        sggf = sgg if sgg < sggf else sggf
        sggf = light if sggf < light else sggf
        return float(sggf), float(sggd)

    def _first_free_gas_sg(self, rs: float) -> float:
        """Gravity of the first free gas of the fluid, where its oil holds ``rs`` (m³/m³).

        The limit of the free-gas gravity of :meth:`_gas_gravities` as the free gas goes
        to none, which is one of two numbers. Where Katz's gravity of the dissolved gas
        is above that of all the gas, the limit on γ_gd holds, and it leaves the first
        free gas the lightest that the fluid can hold, γ_min
        (:attr:`_lightest_gas_sg`). Where it is not, γ_gd = γ_gt, and the balance gives
        the free gas the gravity of all the gas, γ_gt. Where no gas is free,
        :meth:`properties` reports γ_gt in both cases: the pump chamber asks here for the
        gas that is about to be free (:func:`rodlift.rodpump.intake._fillage_gas_sg`).
        """
        katz = float(_oil._katz_field(self.api, rs / units.SCF_PER_STB))
        return self._lightest_gas_sg if katz > self.gas_sg else float(self.gas_sg)

    def _oil_viscosity(
        self, p: FloatArray, t: FloatArray, pb: FloatArray, rs: FloatArray
    ) -> tuple[FloatArray, FloatArray]:
        """Dead-oil and in-situ oil viscosity."""
        c = self.correlations
        mu_od = as_array(
            _oil._dead_oil_viscosity(
                t,
                self.api,
                method=c.dead_oil_viscosity,
                pour_point=self.pour_point,
                reference=self.viscosity_reference,
                kinematic=self.viscosity_reference_kinematic,
            )
        )
        mu_sat = as_array(_oil._live_oil_viscosity(mu_od, rs, method=c.live_oil_viscosity))
        mu = _oil._oil_viscosity(mu_od, mu_sat, p, pb, method=c.undersaturated_oil_viscosity)
        return mu_od, as_array(mu)

    def _water_viscosity(self, t: FloatArray) -> FloatArray:
        """Water viscosity.

        A fluid without water says nothing of the range of the correlation: its water is
        reported for completeness only.
        """
        salt_pct = _water._salt_percent(self.water_sg)  # its range said once, when created
        with collect() as said:
            mu_w = as_array(
                units.cp_to_pa_s(_water._viscosity_field(as_array(units.k_to_degf(t)), salt_pct))
            )
        if self.water_cut > 0.0:
            _pass_on(said)
        return mu_w

    # ------------------------------------------------------------------ #
    def _single_state(self, p: float, t: float) -> FluidProperties[float] | None:
        """:meth:`properties` at one pressure and temperature, without its arrays.

        A traverse evaluates the fluid at one state at a time, hundreds of times, and
        most of the time of :meth:`properties` at one state goes into the arrays that it
        does not need there. This path gives the same numbers, bit for bit, in a fraction
        of that time:

        * it calls the same kernels, the functions ``_..._field`` of
          :mod:`rodlift.pvt.oil`, :mod:`rodlift.pvt.gas` and :mod:`rodlift.pvt.water`,
          with floats. Each equation is written once;
        * what :meth:`properties` does between them with ``np.where``, ``np.clip`` and
          the like is done here with comparisons, and the unit conversions with the same
          multiplications and divisions: all of them exact, or rounded the same way;
        * an operation that is not rounded exactly (a power, a logarithm, an
          exponential) is made by the same function of NumPy on the same values. The
          operator ``**`` is not one function: it is the power of the C library on a
          float or on a single number of NumPy, and NumPy's own, or a product for a
          square, on an array of several states. These need not round alike, so the
          kernels call ``np.power`` and ``np.sqrt`` and write a square as a product.

        ``tests/pvt/test_single_state.py`` holds the two paths to the same bits, also
        for a state among others in an array, and to the same warnings, and the kernels
        to that rule.

        Returns None for :meth:`properties` to take over, where it has more to do than
        to compute: a subclass, which may have changed any part of what it does, a PVT
        table, a pressure or a temperature that it refuses or reports, something to
        report other than the ranges of the compressibility and of the viscosities (a
        chart read beyond its end, the z-factor outside its range), an error, or a
        property that is not finite. What it reports of those ranges is reported here
        in the same way.
        """
        if type(self) is not BlackOil or self.pvt_table is not None:
            return None
        if not (_P_MIN <= p <= _P_MAX and _T_MIN <= t <= _T_MAX):
            return None
        p, t = float(p), float(t)
        p_f = p / units.PSI  # psia
        t_f = t * 1.8 - 459.67  # °F
        try:
            # Where NumPy would warn of a float (a division by zero, an overflow, a power
            # that is not real), it raises here, and the state is left to properties.
            with collect() as caught, np.errstate(divide="raise", over="raise", invalid="raise"):
                pb, rs_sat = self._single_saturation(p, t_f)
                if caught:  # for properties to report, or not at all
                    return None
                pb_f = pb / units.PSI
                rs, bo, co = self._single_oil_volume(p, pb, t_f, rs_sat)
                mu_od, mu_o = self._single_oil_viscosity(p_f, pb_f, t_f, rs)
                from_oil = len(caught)
                rw, bw, mu_w = self._single_water(p_f, t_f, rs)
                from_water = len(caught)
                gas = self._single_gas(p, t, rs, rw)
                if gas is None:
                    return None
                sggd = gas[1]
                rho_o = float(_in_situ_density(self.oil_sg, rs, sggd, bo))
                rho_w = float(_in_situ_density(self.water_sg, rw, sggd, bw))
        except _LEFT_TO_PROPERTIES:
            return None
        values = (pb, rs, bo, co, mu_od, mu_o, rho_o, rw, bw, mu_w, rho_w, *gas)
        if not math.isfinite(sum(values[:3]) + sum(values[4:])) or (math.isnan(co) is not (p < pb)):
            return None
        if caught:
            # Those of the oil are not reported for water alone, nor that of the water
            # viscosity without water; anything later, or of another kind, is left to
            # properties.
            if len(caught) > from_water or (from_oil and self._is_water_alone):
                return None
            if any(said.category is not CorrelationRangeWarning for said in caught):
                return None
            _pass_on(caught[: from_water if self.water_cut > 0.0 else from_oil])
        return FluidProperties(**dict(zip(_PROPERTY_FIELDS, values, strict=True)))

    def _single_saturation(self, p: float, t_f: float) -> tuple[float, float]:
        """Bubble point (Pa) and gas in solution on the saturation curve (m³/m³).

        ``p`` in Pa and ``t_f`` in °F. The kernels are given the fluid as
        :meth:`properties` gives it to them, here and in the methods that follow.
        """
        gor = float(self.gor)
        if gor <= 0.0:
            return units.P_STANDARD, 0.0
        method, api, sg, sep = self.correlations.solution_gor, self.api, self.gas_sg, self.separator
        psi, scf = units.PSI, units.SCF_PER_STB
        pb = float(_oil._pb_field(method, gor / scf, t_f, api, sg, sep)) * psi
        pb = units.P_STANDARD if pb < units.P_STANDARD else pb
        p_sat = p if p < pb else pb
        rs_sat = float(_oil._rs_field(method, p_sat / psi, t_f, api, sg, sep)) * scf
        return pb, 0.0 if rs_sat < 0.0 else gor if rs_sat > gor else rs_sat

    def _single_oil_volume(
        self, p: float, pb: float, t_f: float, rs_sat: float
    ) -> tuple[float, float, float]:
        """Gas in solution (m³/m³), volume factor and compressibility (1/Pa) of the oil.

        On the saturation curve below the bubble point ``pb``, where the compressibility
        is NaN, and compressed from it above. ``p`` and ``pb`` in Pa, ``t_f`` in °F.
        """
        method, api, sg, sep = self.correlations.oil_fvf, self.api, self.gas_sg, self.separator
        psi, scf = units.PSI, units.SCF_PER_STB
        if p < pb:
            return rs_sat, float(_oil._bo_field(method, rs_sat / scf, t_f, api, sg, sep)), math.nan
        gor = float(self.gor)
        gor_f = gor / scf
        co, compression = self._single_compression(p / psi, pb / psi, t_f, gor_f)
        bob = float(_oil._bo_field(method, gor_f, t_f, api, sg, sep))
        return gor, bob * float(np.exp(-compression)), co

    def _single_oil_viscosity(
        self, p_f: float, pb_f: float, t_f: float, rs: float
    ) -> tuple[float, float]:
        """Viscosity of the gas-free oil and of the oil, Pa·s (psia, °F and m³/m³)."""
        c = self.correlations
        cp = units.CP
        dead = _oil._dead_viscosity_field(
            c.dead_oil_viscosity,
            t_f,
            self.api,
            pour_point=self.pour_point,
            reference=self.viscosity_reference,
            kinematic=self.viscosity_reference_kinematic,
        )
        mu_od = cp * float(dead)
        live = _oil._live_viscosity_field(c.live_oil_viscosity, mu_od / cp, rs / units.SCF_PER_STB)
        mu_sat = cp * float(live)
        mu = _oil._oil_viscosity_field(
            c.undersaturated_oil_viscosity, mu_od / cp, mu_sat / cp, p_f, pb_f
        )
        return mu_od, cp * float(mu)

    def _single_water(self, p_f: float, t_f: float, rs: float) -> tuple[float, float, float]:
        """Gas in solution (m³/m³), volume factor and viscosity (Pa·s) of the water."""
        fw = self.water_cut
        salt = float(_water._salt_percent(self.water_sg))
        mu_w = units.CP * float(_water._viscosity_field(t_f, salt))
        if fw <= 0.0:
            return 0.0, 1.0, mu_w
        rw = _water._solubility_point(p_f, t_f, 1.0e4 * salt) * units.SCF_PER_STB
        held = (1.0 - fw) * (float(self.gor) - rs) / fw  # what the water can be given
        return held if held < rw else rw, float(_water._fvf_field(p_f, t_f)), mu_w

    def _single_gas(
        self, p: float, t: float, rs: float, rw: float
    ) -> tuple[float, float, float, float, float, float] | None:
        """Gravities of the free and of the dissolved gas, z, Bg, viscosity and density.

        None where :meth:`properties` has something to say about the z-factor: no root,
        or a state outside its range with a fluid that produces gas.
        """
        if self._produces_gas:
            sggf, sggd = self._gas_gravities_point(rs, rw)
        else:
            sggf = sggd = float(self.gas_sg)
        ppc, tpc = _gas._pseudo_critical_field(sggf, self.y_n2, self.y_co2, self.y_h2s)
        solved = _gas._dak_single(p / (float(ppc) * units.PSI), t / (float(tpc) / 1.8))
        if solved is None or (solved[1] and self._produces_gas):
            return None
        z = solved[0]
        bg = float(_gas._fvf_field(p, t, z))
        rho_g = float(_gas._density_field(p, t, sggf, z))
        mu_g = units.CP * float(_gas._lee_field(t * 1.8, sggf, rho_g * 1.0e-3))
        return sggf, sggd, z, bg, mu_g, rho_g

    def _single_compression(self, p: float, pb: float, t: float, rs: float) -> tuple[float, float]:
        """Compressibility of the oil above its bubble point (1/Pa) and its integral from it.

        What :func:`rodlift.pvt.oil._undersaturated_compression` does, for one state
        and in the units of the correlations: ``p`` and ``pb`` in psia, ``t`` in °F and
        ``rs`` in scf/STB.
        """
        dead = float(_oil._dead_oil_compressibility_field(t, self.api))
        co = dead
        integral = dead * ((pb if p < pb else p) - pb)
        if pb > _oil._P_ATM_PSI:  # the correlation only where it counts
            state = [as_array(x) for x in (p, t, self.api, self.gas_sg, rs, pb, dead)]
            c_l, i_l, low_l = _oil._compression_field(
                *state[:6],
                floor=state[6],
                method=self.correlations.oil_compressibility,
                separator=self.separator,
            )
            live, lowest = float(c_l), float(low_l)
            w = (pb - _oil._P_ATM_PSI) / (lowest - _oil._P_ATM_PSI)
            w = 0.0 if w < 0.0 else 1.0 if w > 1.0 else w
            co = (1.0 - w) * dead + w * (dead if live < dead else live)
            integral = (1.0 - w) * integral + w * float(i_l)
        return co / units.PSI, integral

    @overload
    def properties(self, pressure: float, temperature: float) -> FluidProperties[float]: ...
    @overload
    def properties(
        self, pressure: ArrayLike, temperature: ArrayLike
    ) -> FluidProperties[FloatArray]: ...
    def properties(self, pressure: ArrayLike, temperature: ArrayLike) -> FluidProperties:
        """Evaluate all phase properties.

        Parameters
        ----------
        pressure
            Absolute pressure, Pa (scalar or array).
        temperature
            Temperature, K (scalar or array, broadcast with ``pressure``).

        Returns
        -------
        FluidProperties
            Oil, water and gas properties in SI units; each field is a float for scalar
            inputs, otherwise an array with the broadcast shape of the inputs.

        Raises
        ------
        InvalidInputError
            If a pressure or a temperature is not positive, if their shapes do not go
            together, or if Kartoatmodjo & Schmidt is given a ``separator`` at 0 °F
            (255.37 K) or below.
        CorrelationDomainError
            If a correlation of the fluid has no finite value at a state: the dead-oil
            viscosity of Beggs & Robinson, written in °F, below 0 °F (255.37 K), for
            example; the volume factor of a liquid far above 1 GPa, where it falls to zero;
            or that of a :class:`PVTTable` extrapolated so far beyond its rows that it is
            not positive. Vazquez & Beggs and Kartoatmodjo & Schmidt have none at any state
            for a ``separator`` at which the gas gravity that they correct to 100 psig is
            not positive.

        Warns
        -----
        UnitsWarning
            If a pressure is outside 5 kPa to 1 GPa, or a temperature outside 200 to
            700 K: a value in other units than Pa and K.
        CorrelationRangeWarning
            If a state is outside the data or the range of a correlation of the fluid (a
            temperature below the data of a viscosity correlation, for example), each
            distinct warning once.
        ConvergenceWarning
            If an iteration of a correlation does not settle, such as the inversion of
            ASTM D341.

        Notes
        -----
        One state given as two plain numbers is evaluated without arrays, as a traverse
        needs it, and has the same values, to the last bit, as the same state in an
        array of any size. Many states cost less in one call than one at a time: in an
        array of a thousand, each takes about a tenth of the time of a state alone.

        Above the bubble point ``pb`` the oil is undersaturated: Rs is the producing GOR,
        and the oil is compressed from its volume factor at the bubble point, ``Bob``, by
        its isothermal compressibility ``co = −(1/Bo) dBo/dp`` ([Trube1957]_, Eq. 1),

        ``Bo = Bob exp(−∫ co dp)``, integrated from ``pb`` to the pressure,

        or from the last row of a :class:`PVTTable`, up to which Bo is the table's and
        ``co`` its slope (both as :class:`PVTTable` says at another temperature than that of
        the table). ``oil_compressibility`` is then the slope of ``bo`` at every
        pressure above the bubble point. With Vazquez and Beggs' ``co = A/p`` this is
        ``Bob (pb/p)**A``; Trube's chart is integrated exactly, cell by cell. Brill and
        Beggs [BrillBeggs1991]_ (pp. 2-9 to 2-9b) and Brill and Mukherjee
        [BrillMukherjee1999]_ (Eqs. B-16 and B-19) approximate it by
        ``Bob exp[co (pb − p)]``, with ``co`` at the pressure itself, for a
        compressibility that can be considered constant; for ``co = A/p`` that exponent
        is ``(1 − pb/p)/ln(p/pb)`` of the integral (0.82 at 1.5 ``pb``), and the
        exponential form needs a compressibility averaged over the pressures
        [SpiveyValkoMcCain2007]_.

        The correlations were fitted to oils with gas, at pressures above their lowest
        one, ``p_low``: 126 psig (0.97 MPa) for Vazquez and Beggs, and the
        pseudo-critical pressure for Trube, whose chart starts at a pseudo-reduced
        pressure of 1. An oil with little gas has its bubble point near atmospheric
        pressure ``p_atm``, where ``co = A/p`` would compress it several times as much as
        a dead oil. Its compressibility is therefore joined to that of a gas-free crude
        oil, ``c_dead`` (:func:`rodlift.pvt.oil.dead_oil_compressibility`), linearly in
        the bubble point:

        ``co = (1 − w) c_dead + w max(c, c_dead)``, with
        ``w = (pb − p_atm)/(p_low − p_atm)``

        between 0 and 1, and ``c`` the correlation's value. An oil without gas
        (``gor = 0``) is the limit of one whose gas goes to zero: its bubble point is
        atmospheric pressure, its volume factor there that of the oil-FVF correlation
        without gas (the dead oil that any fluid leaves at atmospheric pressure), and it
        is compressed above it with ``c_dead``.

        The correlation's value is not taken below ``c_dead``: gas in solution makes an
        oil more compressible, not less, and both correlations fall below the gas-free
        oil outside their data. Vazquez and Beggs' ``A`` is negative for a cool heavy oil
        with little gas (a :class:`~rodlift.exceptions.CorrelationRangeWarning` says
        so), and their ``A/p`` keeps falling with pressure, as Trube's chart does:
        McCain [McCain1991]_ finds their values "generally low, by as much as 50% at
        high pressures". A 30 °API oil with 89 m³/m³ of gas at 355 K has the
        correlation's value up to about 37 MPa, where it has fallen to ``c_dead``, and
        ``c_dead`` from there on. The integral is exact across that pressure for both
        correlations.

        ``c_dead`` is taken as independent of pressure, as in the standard it comes
        from, whose data end at 4.9 MPa. For a dead crude oil at 323 K, the equation
        that Burgess et al. [Burgess2018]_ fitted to their measured densities gives a
        compressibility that falls by 12 % up to 20 MPa and by 21 % up to 40 MPa: at
        such pressures ``c_dead`` is too large by about that much for an oil with little
        gas. An oil with more gas is more compressible than its gas-free oil: a
        19 °API oil with 17 to 37 m³/m³ of methane at 300 K, whose density Sharma
        [Sharma1990]_ measured up to 35 MPa, by 24 to 36 % of ``c_dead``.

        The viscosity above the bubble point is that of the chosen correlation, but not
        above the one that the same oil has without its gas at that pressure and
        temperature: gas in solution makes an oil less viscous, not more. An oil without
        gas has

        ``μ_dead = μ_od exp[α (p − p_atm)]``, with ``α = 5.50318e-5 + 3.77163e-5 μ_od**0.278``

        per psi, for its viscosity at atmospheric pressure, ``μ_od``, in cP: the law of
        Kouzel [Kouzel1965]_ as Fotias et al. [Fotias2022]_ reproduce it, from data of
        1.22 to 134 cP and 423 to 6,015 psi. The correlations were fitted to oils with
        gas. That of Vazquez and Beggs is a power of ``p/pb``, which has no limit as the
        gas goes to zero and ``pb`` to atmospheric pressure: alone it gives an oil
        without gas 3.9 times its viscosity at 20 MPa. Where the correlation for the gas
        in solution gives an oil more than its dead oil has, as it does for a very thin
        one, the limit is the viscosity at the bubble point. An oil without gas is the
        limit of one whose gas goes to zero.

        Examples
        --------
        >>> from rodlift import units
        >>> from rodlift.pvt import BlackOil
        >>> fluid = BlackOil(api=30.0, gas_sg=0.75, gor=units.scf_per_stb_to_m3_per_m3(500))
        >>> props = fluid.properties([5e6, 10e6, 30e6], units.degf_to_k(180))
        >>> [round(v, 2) for v in props.rs.tolist()]
        [21.21, 47.88, 89.05]
        >>> [round(v, 3) for v in props.bo.tolist()]
        [1.108, 1.177, 1.262]
        >>> round(float(props.z[1]), 4)
        0.8817
        """
        if is_one_number(pressure) and is_one_number(temperature):
            single = self._single_state(pressure, temperature)
            if single is not None:
                return single
        p, t = _states(pressure, temperature)
        # A state without a pressure or a temperature (NaN, or infinite) has no
        # properties. It is evaluated at a state of the same call that has both, so that
        # it adds no warning of its own, and every property is NaN there.
        missing = ~(np.isfinite(p) & np.isfinite(t))
        if np.all(missing):
            return FluidProperties(
                **{
                    f.name: frozen(to_output(np.full(p.shape, np.nan)))
                    for f in fields(FluidProperties)
                }
            )
        if np.any(missing):
            given = np.flatnonzero(~missing.ravel())[0]
            p = np.where(missing, p.ravel()[given], p)
            t = np.where(missing, t.ravel()[given], t)

        with collect() as said:
            pb = np.broadcast_to(self._bubble_point_at(t), p.shape)
            rs, bo, co = self._rs_bo(p, t, pb)
            mu_od, mu_o = self._oil_viscosity(p, t, pb, rs)
        # Water alone: the oil is reported for completeness only.
        _pass_on(said, ranges=not self._is_water_alone)

        # Water
        fw = self.water_cut
        if fw > 0.0:
            rw = as_array(
                _water._gas_solubility(
                    as_array(units.pa_to_psi(p)),
                    as_array(units.k_to_degf(t)),
                    as_array(1.0e4 * _water._salt_percent(self.water_sg)),
                )
            )
            # The water cannot dissolve more gas than is produced with it. For a tiny
            # water cut the cap overflows to inf, which leaves rw unchanged.
            with np.errstate(over="ignore"):
                rw = np.minimum(rw, (1.0 - fw) * (self.gor - rs) / fw)
            bw = as_array(_water._water_fvf(p, t))
        else:
            rw = np.zeros(p.shape)
            bw = np.ones(p.shape)
        mu_w = self._water_viscosity(t)

        if self._produces_gas:
            sggf, sggd = self._gas_gravities(rs, rw)
        else:
            sggf = np.full(p.shape, self.gas_sg)
            sggd = sggf.copy()

        # Free gas
        with collect() as said:
            # The composition was checked when the fluid was created.
            inert = (as_array(self.y_n2), as_array(self.y_co2), as_array(self.y_h2s))
            z = as_array(_gas._z_factor(p, t, sggf, *inert))
        # No gas: its properties are reported for completeness only, and what they say of
        # their ranges (thousands of times in a simulation of a dead liquid) is noise.
        _pass_on(said, ranges=self._produces_gas)
        bg = as_array(_gas._gas_fvf(p, t, z))
        mu_g = as_array(_gas._gas_viscosity_lee(p, t, sggf, z))
        rho_g = as_array(_gas._gas_density(p, t, sggf, z))

        # Far above the data of their correlations the volume factor of the oil falls to
        # zero, and that of the water below it.
        for liquid, fvf in (("oil", bo), ("water", bw)):
            why = "the pressure is far above the data of its correlation"
            _require_volume(liquid, fvf, p, t, why)
        # Each liquid carries the gas in solution in it: the gas that the water holds is
        # taken from the free gas, and its mass is the water's.
        rho_o = as_array(_in_situ_density(self.oil_sg, rs, sggd, bo))
        rho_w = as_array(_in_situ_density(self.water_sg, rw, sggd, bw))

        values = {
            "bubble_point": pb.copy(),
            "rs": rs,
            "bo": bo,
            "oil_compressibility": co,
            "dead_oil_viscosity": mu_od,
            "oil_viscosity": mu_o,
            "oil_density": rho_o,
            "rw": rw,
            "bw": bw,
            "water_viscosity": mu_w,
            "water_density": rho_w,
            "free_gas_sg": sggf,
            "dissolved_gas_sg": sggd,
            "z": z,
            "bg": bg,
            "gas_viscosity": mu_g,
            "gas_density": rho_g,
        }
        if np.any(missing):
            values = {name: np.where(missing, np.nan, v) for name, v in values.items()}
        # Read-only, as the arrays of every result (the floats of one state are floats).
        return FluidProperties(**{name: frozen(to_output(v)) for name, v in values.items()})
