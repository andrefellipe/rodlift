"""Black-oil fluid model combining the oil, gas and water correlations.

:class:`BlackOil` describes a produced fluid (stock-tank oil, gas, water and their
ratios) plus the choice of correlations. :meth:`BlackOil.properties` evaluates every
phase property at given pressures and temperatures and returns a
:class:`FluidProperties` record, all in SI units.

Oil density and the split of the gas into free and dissolved gas follow Brill and
Mukherjee [BrillMukherjee1999]_, Secs. B.3.3-B.3.4 (Eqs. B-30 to B-35), also given by
Brill and Beggs [BrillBeggs1991]_, Secs. 2.9-2.10, pp. 2-28 to 2-30. Above the bubble
point the oil is compressed by the integral of its compressibility ([Trube1957]_,
[SpiveyValkoMcCain2007]_; see :meth:`BlackOil.properties`).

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
"""

from __future__ import annotations

import math
import warnings
from dataclasses import dataclass, field
from typing import Final

import numpy as np

from rodlift import units
from rodlift._interp import interp1, interp1_slope
from rodlift._methods import resolve
from rodlift._typing import ArrayLike, FloatArray, FloatOrArray, as_array, to_output
from rodlift._validate import check_pressure, check_temperature, require_finite
from rodlift.exceptions import CorrelationRangeWarning, InvalidInputError, RodliftWarning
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
"""Lower bound for free and dissolved gas gravity (pure methane is ≈0.554)."""
_TABLE_GOR_TOLERANCE: Final = 0.01
"""Relative difference between a PVT table's Rs at its bubble point and the producing
GOR above which the two are reported as inconsistent."""
_TABLE_BO_RISE: Final = 1e-9
"""Relative rise of a PVT table's Bo between two pressures above its bubble point from
which the table is reported: an undersaturated oil is compressed, and anything above
rounding is a rise."""


@dataclass(frozen=True, slots=True)
class Correlations:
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
            object.__setattr__(
                self, name, resolve(kind, getattr(self, name), literal, stacklevel=4)
            )


@dataclass(frozen=True, slots=True, eq=False)
class PVTTable:
    """Laboratory PVT data used instead of the Rs and Bo correlations.

    Values are interpolated linearly in pressure up to the bubble point (and
    extrapolated linearly below the first row). :class:`BlackOil` treats the oil above
    ``bubble_point`` as undersaturated: Rs is held at its bubble-point value, and Bo is
    interpolated only up to the last tabulated pressure (rows above the bubble point are
    measured undersaturated volumes), beyond which the oil is compressed by the integral
    of the oil-compressibility correlation from the last row (see
    :meth:`BlackOil.properties`). Rs is never taken below zero nor above the producing
    GOR of the fluid.

    Between the bubble point and the last row the compressibility of the oil is the
    slope of the table, ``−(1/Bo) dBo/dp`` of the interpolated Bo: constant but for the
    change of Bo between two rows, and with a step at each row. The pump chamber of
    :func:`rodlift.rodpump.simulate` compresses an oil taken in above the bubble point
    along the same volumes.

    The rows above the bubble point should be those of the undersaturated oil, whose
    volume factor falls with pressure, and the table should have a row at the bubble
    point: Bo is interpolated across it otherwise, and its peak is cut off. A table whose
    Bo rises above its bubble point is reported with a
    :class:`~rodlift.exceptions.RodliftWarning` when it is created; it is used as given,
    with a negative compressibility where Bo rises.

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
    """

    pressure: tuple[float, ...]
    rs: tuple[float, ...]
    bo: tuple[float, ...]
    bubble_point: float

    def __post_init__(self) -> None:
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
        require_finite("PVTTable.bubble_point", self.bubble_point, positive=True)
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
            warnings.warn(
                f"PVTTable.bo rises with pressure above the bubble point, from {bo[k]:.6g} "
                f"at {pressure[k]:.6g} Pa to {bo[k + 1]:.6g} at {pressure[k + 1]:.6g} Pa. "
                "Rows above the bubble point are taken as those of the undersaturated oil, "
                "whose volume factor falls with pressure: check the bubble point and the "
                "rows, and give the table a row at the bubble point",
                RodliftWarning,
                stacklevel=3,
            )


@dataclass(frozen=True, slots=True, eq=False)
class FluidProperties:
    """Phase properties at one or more (pressure, temperature) states. SI units.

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
        the correlation's value at the pressure, taken as zero where the fit is
        negative, joined to the compressibility of a dead oil for an oil with little or
        no gas (see :meth:`BlackOil.properties`). With a :class:`PVTTable` it is the
        slope of the table between the bubble point and the last row, and the
        correlation's value beyond. It is the slope of ``bo`` at every pressure above the
        bubble point. NaN where the oil is saturated.
    dead_oil_viscosity, oil_viscosity
        Dead-oil and in-situ oil viscosity, Pa·s.
    oil_density
        In-situ oil density, kg/m³.
    rw
        Gas solubility in water, m³/m³.
    bw
        Water formation volume factor, m³/m³.
    water_viscosity
        Water viscosity, Pa·s.
    water_density
        In-situ water density, kg/m³.
    free_gas_sg, dissolved_gas_sg
        Specific gravities (air = 1) of the free gas and of the gas dissolved in oil.
    z
        Free-gas compressibility factor.
    bg
        Gas formation volume factor, m³/m³.
    gas_viscosity
        Free-gas viscosity, Pa·s.
    gas_density
        Free-gas density, kg/m³.
    """

    bubble_point: FloatOrArray
    rs: FloatOrArray
    bo: FloatOrArray
    oil_compressibility: FloatOrArray
    dead_oil_viscosity: FloatOrArray
    oil_viscosity: FloatOrArray
    oil_density: FloatOrArray
    rw: FloatOrArray
    bw: FloatOrArray
    water_viscosity: FloatOrArray
    water_density: FloatOrArray
    free_gas_sg: FloatOrArray
    dissolved_gas_sg: FloatOrArray
    z: FloatOrArray
    bg: FloatOrArray
    gas_viscosity: FloatOrArray
    gas_density: FloatOrArray


@dataclass(frozen=True, slots=True)
class BlackOil:
    """A produced black-oil fluid.

    Attributes
    ----------
    api
        Stock-tank oil gravity, °API.
    gas_sg
        Specific gravity (air = 1) of the total gas liberated from the oil.
    gor
        Producing gas-oil ratio, standard m³ of gas per standard m³ of oil.
    water_cut
        Water fraction of the produced liquid at standard conditions (0-1).
    water_sg
        Water specific gravity (pure water = 1).
    y_n2, y_co2, y_h2s
        Mole fractions of non-hydrocarbon gases.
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
        them, so that they are never ignored silently.
    viscosity_reference_kinematic
        Whether ``viscosity_reference`` holds kinematic viscosities (m²/s).
    pvt_table
        Laboratory data replacing the Rs/Bo correlations and the bubble point. Its Rs
        at the bubble point should equal ``gor``; a difference of more than 1 % is
        reported with a :class:`~rodlift.exceptions.RodliftWarning` when the fluid is
        created (Rs is limited to ``gor`` in any case).

    Raises
    ------
    InvalidInputError
        If a value is outside its range; or if ``viscosity_reference`` or ``pour_point``
        does not match the dead-oil viscosity method of ``correlations`` (missing where
        the method needs it, or given where the method would not use it).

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

    api: float
    gas_sg: float
    gor: float
    water_cut: float = 0.0
    water_sg: float = 1.07
    y_n2: float = 0.0
    y_co2: float = 0.0
    y_h2s: float = 0.0
    separator: _oil.Separator = field(default_factory=_oil.Separator)
    correlations: Correlations = field(default_factory=Correlations)
    pour_point: float | None = None
    viscosity_reference: tuple[tuple[float, float], ...] | None = None
    viscosity_reference_kinematic: bool = False
    pvt_table: PVTTable | None = None

    def __post_init__(self) -> None:
        require_finite("api", self.api, positive=True)
        require_finite("gas_sg", self.gas_sg, positive=True)
        require_finite("water_sg", self.water_sg, positive=True)
        require_finite("gor", self.gor)
        impurities = (self.y_n2, self.y_co2, self.y_h2s)
        if (
            not all(math.isfinite(y) and 0.0 <= y < 1.0 for y in impurities)
            or sum(impurities) >= 1.0
        ):
            msg = "y_n2, y_co2 and y_h2s must be in [0, 1) and sum to less than 1"
            raise InvalidInputError(msg)
        if not 0.0 <= self.water_cut < 1.0:
            msg = "water_cut must be in [0, 1)"
            raise InvalidInputError(msg)
        if self.gor < 0.0:
            msg = "gor must be non-negative"
            raise InvalidInputError(msg)
        self._check_viscosity_data()
        if self.pvt_table is not None:
            tab = self.pvt_table
            rs_b = float(interp1(tab.bubble_point, tab.pressure, tab.rs))
            if abs(rs_b - self.gor) > _TABLE_GOR_TOLERANCE * max(rs_b, self.gor):
                warnings.warn(
                    f"the PVT table gives Rs = {rs_b:.6g} m³/m³ at its bubble point but "
                    f"the producing GOR is {self.gor:.6g} m³/m³; Rs is limited to the "
                    "range from 0 to the producing GOR",
                    RodliftWarning,
                    stacklevel=3,
                )

    def _check_viscosity_data(self) -> None:
        """Refuse measured viscosity data that the chosen correlation would not use.

        Measured viscosities and a pour point are used by three of the dead-oil
        viscosity methods only. Given to a fluid with another method they would be
        ignored without a word, and the correlation's value returned in their place.
        """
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
            _oil._check_reference_points(self.viscosity_reference)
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
            require_finite("pour_point", self.pour_point, positive=True)

    @property
    def oil_sg(self) -> float:
        """Stock-tank oil specific gravity (water = 1)."""
        return 141.5 / (131.5 + self.api)

    def bubble_point(self, temperature: ArrayLike) -> FloatOrArray:
        """Bubble-point pressure of the oil at the producing GOR, Pa.

        Returns standard pressure when the oil carries no gas, or when the correlation
        gives less (e.g. Standing's at a few scf/STB, where it turns negative). With a
        ``pvt_table``, its bubble point is returned at every temperature.

        Parameters
        ----------
        temperature
            Temperature, K (scalar or array).

        Returns
        -------
        float or ndarray
            Bubble-point pressure, Pa (absolute), with the shape of ``temperature``.

        Examples
        --------
        >>> from rodlift import units
        >>> from rodlift.pvt import BlackOil
        >>> fluid = BlackOil(api=30.0, gas_sg=0.75, gor=units.scf_per_stb_to_m3_per_m3(500))
        >>> round(fluid.bubble_point(units.degf_to_k(180)) / 1e6, 3)
        16.855
        """
        t = as_array(temperature)
        if self.pvt_table is not None:
            return to_output(np.full(t.shape, self.pvt_table.bubble_point))
        if self.gor <= 0.0:
            return to_output(np.full(t.shape, units.P_STANDARD))
        pb = _oil.bubble_point_pressure(
            self.gor,
            t,
            self.api,
            self.gas_sg,
            method=self.correlations.solution_gor,
            separator=self.separator,
        )
        return to_output(np.maximum(as_array(pb), units.P_STANDARD))

    # ------------------------------------------------------------------ #
    def _undersaturated_co(
        self,
        p: FloatArray,
        reference: FloatArray,
        bubble_point: FloatArray,
        t: FloatArray,
        rs: FloatArray | float,
        undersaturated: bool,
        *,
        stacklevel: int,
    ) -> tuple[FloatArray, FloatArray]:
        """Compressibility of an undersaturated oil and its integral from ``reference``.

        The oil has the solution GOR ``rs`` and the bubble point ``bubble_point``. Returns
        its compressibility at ``p`` and the integral of it from ``reference`` (the bubble
        point, or the last row of a PVT table) to ``p`` (dimensionless, 0 at and below
        ``reference``): the volume factor at ``p`` is that at ``reference`` times
        ``exp(−integral)``. The law is that of
        :func:`rodlift.pvt.oil._undersaturated_compression`. It is evaluated everywhere,
        but it only matters above the bubble point: the range warnings of the correlation
        are re-issued only if ``undersaturated`` (some state is). ``stacklevel`` is the
        one that points at the caller of :meth:`properties`. The pump chamber compresses
        its oil with this method too.
        """
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", CorrelationRangeWarning)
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
            for w in caught:
                warnings.warn(w.message, w.category, stacklevel=stacklevel)
        return co, integral

    def _rs_bo_table(
        self, tab: PVTTable, p: FloatArray, t: FloatArray, pb: FloatArray, *, stacklevel: int = 5
    ) -> tuple[FloatArray, ...]:
        """Rs, Bo and co from laboratory data (see :class:`PVTTable`).

        ``stacklevel`` is the one that points at the caller of :meth:`properties`. The
        pump chamber takes the Bo of an oil admitted above the bubble point from here.
        """
        saturated = p < pb
        # Rs is held at its bubble-point value, within what the fluid produces.
        rs = np.clip(interp1(np.minimum(p, pb), tab.pressure, tab.rs), 0.0, self.gor)
        # Bo: the table up to its last row or the bubble point, whichever is higher;
        # beyond that the oil is compressed from there, as on the correlation path.
        p_top = np.maximum(pb, max(tab.pressure))
        beyond = p >= p_top
        measured = np.minimum(p, p_top)
        bo_top = interp1(measured, tab.pressure, tab.bo)
        rs_b = np.clip(interp1(pb, tab.pressure, tab.rs), 0.0, self.gor)
        co, compression = self._undersaturated_co(
            p, p_top, pb, t, rs_b, bool(np.any(beyond)), stacklevel=stacklevel
        )
        bo = bo_top * np.exp(-compression)  # compression is 0 up to p_top
        # Up to the last row the oil follows the measured volumes, and its
        # compressibility is their slope; the correlation's is that of ``bo`` beyond.
        co = np.where(beyond, co, -interp1_slope(measured, tab.pressure, tab.bo) / bo_top)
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
                _oil.solution_gor(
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
            _oil.saturated_oil_fvf(
                rs_sat, t, self.api, self.gas_sg, method=c.oil_fvf, separator=self.separator
            )
        )
        co, compression = self._undersaturated_co(
            p, pb, pb, t, self.gor, bool(np.any(~saturated)), stacklevel=4
        )
        bob = as_array(
            _oil.saturated_oil_fvf(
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
        solution in water (R_w).

        Neither book gives an upper bound on γ_gd, so Katz's value can make
        ``R_s γ_gd > R_p γ_gt − 0.56 (R_p − R_s)``: Eq. B-35 then yields γ_gf < 0.56,
        and clipping γ_gf to 0.56 would create gas mass. It also makes the oil density
        of Eq. B-30 (with γ_gd) jump at the bubble point, where Eq. B-31 uses γ_gt. To
        satisfy Eqs. B-33 to B-35 together, γ_gd is limited to the largest value for
        which Eq. B-35 gives γ_gf ≥ 0.56. That limit tends to γ_gt as R_s → R_p, so γ_gd
        and the oil density are continuous at the bubble point. (γ_gf may still step
        there: just below pb the vanishing first gas is the lightest allowed, above pb
        there is no free gas and γ_gt is reported.) If γ_gt < 0.56 the bounds cannot
        all hold; γ_gd = γ_gt is then used, which conserves mass.
        """
        fw = self.water_cut
        fo = 1.0 - fw
        sgg = self.gas_sg
        total = fo * self.gor  # total gas, per unit of produced liquid
        dissolved = rs * fo + rw * fw  # gas in solution in oil and water
        free = total - dissolved
        sggd = as_array(_oil.dissolved_gas_sg_katz(self.api, rs))
        # Eq. B-33: γ_gd ≥ γ_gt and γ_gd ≥ 0.56.
        sggd = np.maximum(np.maximum(sggd, sgg), _MIN_GAS_SG)
        # Material-balance limit so that Eq. B-35 gives γ_gf ≥ 0.56 (Eq. B-34).
        safe = np.where(dissolved > 0.0, dissolved, 1.0)
        sggd_max = np.where(dissolved > 0.0, (total * sgg - _MIN_GAS_SG * free) / safe, np.inf)
        sggd = np.minimum(sggd, np.maximum(sggd_max, sgg))
        num = total * sgg - dissolved * sggd
        den = np.where(free <= 0.0, 1.0, free)
        # Eq. B-34: γ_gt ≥ γ_gf ≥ 0.56. Given the limit above this only guards round-off,
        # except for γ_gt < 0.56.
        sggf = np.maximum(np.minimum(num / den, sgg), _MIN_GAS_SG)
        all_dissolved = rs >= self.gor
        sggf = np.where(all_dissolved, sgg, sggf)
        sggd = np.where(all_dissolved, sgg, sggd)
        return sggf, sggd

    def _oil_viscosity(
        self, p: FloatArray, t: FloatArray, pb: FloatArray, rs: FloatArray
    ) -> tuple[FloatArray, FloatArray]:
        c = self.correlations
        mu_od = as_array(
            _oil.dead_oil_viscosity(
                t,
                self.api,
                method=c.dead_oil_viscosity,
                pour_point=self.pour_point,
                reference=self.viscosity_reference,
                kinematic=self.viscosity_reference_kinematic,
            )
        )
        mu_sat = as_array(_oil.live_oil_viscosity(mu_od, rs, method=c.live_oil_viscosity))
        mu = as_array(
            _oil.undersaturated_oil_viscosity(mu_sat, p, pb, method=c.undersaturated_oil_viscosity)
        )
        return mu_od, mu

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

        Notes
        -----
        Above the bubble point ``pb`` the oil is undersaturated: Rs is the producing GOR,
        and the oil is compressed from its volume factor at the bubble point, ``Bob``, by
        its isothermal compressibility ``co = −(1/Bo) dBo/dp`` ([Trube1957]_, Eq. 1),

        ``Bo = Bob exp(−∫ co dp)``, integrated from ``pb`` to the pressure,

        or from the last row of a :class:`PVTTable`, up to which Bo is the table's and
        ``co`` its slope. ``oil_compressibility`` is then the slope of ``bo`` at every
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

        ``co = (1 − w) c_dead + w max(c, 0)``, with ``w = (pb − p_atm)/(p_low − p_atm)``

        between 0 and 1, and ``c`` the correlation's value. An oil without gas
        (``gor = 0``) is the limit of one whose gas goes to zero: its bubble point is
        atmospheric pressure, its volume factor there that of the oil-FVF correlation
        without gas (the dead oil that any fluid leaves at atmospheric pressure), and it
        is compressed above it with ``c_dead``.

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
        check_pressure("pressure", pressure)
        check_temperature("temperature", temperature)
        p, t = np.broadcast_arrays(as_array(pressure), as_array(temperature))
        if np.any(p <= 0.0) or np.any(t <= 0.0):
            msg = "pressure (Pa, absolute) and temperature (K) must be positive"
            raise InvalidInputError(msg)
        pb = np.broadcast_to(as_array(self.bubble_point(t)), p.shape)

        rs, bo, co = self._rs_bo(p, t, pb)

        # Water
        fw = self.water_cut
        if fw > 0.0:
            rw = np.maximum(as_array(_water.water_gas_solubility(p, t, self.water_sg)), 0.0)
            # The water cannot dissolve more gas than is produced with it. For a tiny
            # water cut the cap overflows to inf, which leaves rw unchanged.
            with np.errstate(over="ignore"):
                rw = np.minimum(rw, (1.0 - fw) * (self.gor - rs) / fw)
            bw = as_array(_water.water_fvf(p, t))
        else:
            rw = np.zeros(p.shape)
            bw = np.ones(p.shape)

        if self.gor > 0.0:
            sggf, sggd = self._gas_gravities(rs, rw)
        else:
            sggf = np.full(p.shape, self.gas_sg)
            sggd = sggf

        # Free gas
        with warnings.catch_warnings():
            if self.gor <= 0.0:
                # No gas: its properties are reported for completeness only, and their
                # range warnings (thousands per simulation of a dead liquid) are noise.
                warnings.simplefilter("ignore", CorrelationRangeWarning)
            z = as_array(
                _gas.z_factor(p, t, sggf, y_n2=self.y_n2, y_co2=self.y_co2, y_h2s=self.y_h2s)
            )
        bg = as_array(_gas.gas_fvf(p, t, z))
        mu_g = as_array(_gas.gas_viscosity_lee(p, t, sggf, z))
        rho_g = as_array(_gas.gas_density(p, t, sggf, z))

        mu_od, mu_o = self._oil_viscosity(p, t, pb, rs)
        mu_w = as_array(_water.water_viscosity(t, self.water_sg))

        rho_o = (WATER_DENSITY_STANDARD * self.oil_sg + AIR_DENSITY_STANDARD * rs * sggd) / bo
        rho_w = WATER_DENSITY_STANDARD * self.water_sg / bw

        out = to_output
        return FluidProperties(
            bubble_point=out(pb.copy()),
            rs=out(rs),
            bo=out(bo),
            oil_compressibility=out(co),
            dead_oil_viscosity=out(mu_od),
            oil_viscosity=out(mu_o),
            oil_density=out(rho_o),
            rw=out(rw),
            bw=out(bw),
            water_viscosity=out(mu_w),
            water_density=out(rho_w),
            free_gas_sg=out(sggf),
            dissolved_gas_sg=out(sggd),
            z=out(z),
            bg=out(bg),
            gas_viscosity=out(mu_g),
            gas_density=out(rho_g),
        )
