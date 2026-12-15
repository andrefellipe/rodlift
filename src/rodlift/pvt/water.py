"""Produced-water properties: gas solubility, formation volume factor, viscosity.

References
----------
.. [CulbersonMcKetta1951] Culberson, O.L. and McKetta, J.J. (1951). "Phase equilibria in
   hydrocarbon-water systems III — the solubility of methane in water at pressures to
   10,000 psia." *Trans. AIME*, 192, 223-226.
.. [Gould1974] Gould, T.L. (1974). "Vertical two-phase steam-water flow in geothermal
   wells." *J. Pet. Technol.*, 26(8), 833-842.
.. [VanWingen1950] Van Wingen, N. (1950). "Viscosity of air, water, natural gas, crude
   oil and its associated gases at oil-field temperatures and pressures."
   *Secondary Recovery of Oil in the United States*, API, 127-132.
.. [DodsonStanding1944] Dodson, C.R. and Standing, M.B. (1944). "Pressure-volume-
   temperature and solubility relations for natural-gas-water mixtures." *Drilling and
   Production Practice*, API.
.. [Frick1962] Frick, T.C. (ed.) (1962). *Petroleum Production Handbook*, Vol. II.
   McGraw-Hill / SPE.
.. [BrillMukherjee1999] Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in
   Wells*. SPE Monograph Vol. 17, Richardson, TX.
.. [BrillBeggs1991] Brill, J.P. and Beggs, H.D. (1991). *Two-Phase Flow in Pipes*,
   6th ed. University of Tulsa.
"""

from __future__ import annotations

from typing import Final, overload

import numpy as np

from rodlift import units
from rodlift._interp import interp2, interp2_point
from rodlift._report import report
from rodlift._typing import ArrayLike, FloatArray, FloatOrArray, as_array, to_output
from rodlift._validate import require_pressure, require_temperature
from rodlift.exceptions import CorrelationRangeWarning, InvalidInputError

__all__ = ["salinity_ppm", "water_fvf", "water_gas_solubility", "water_viscosity"]

# Culberson & McKetta (1951): gas solubility in pure water [scf/STB] on a
# (pressure [psia], temperature [°F]) grid, digitised from the chart as reproduced in
# Brill & Mukherjee (1999), Fig. B-15 (Brill & Beggs 1991, Fig. 2.10, agrees within 3 %
# from 1000 psia up; at 200 psia the two reproductions differ by up to 0.6 scf/STB).
_CM_P: Final = np.array(
    [14.7, 200.0, 600.0, 1000.0, 1500.0, 2000.0, 3000.0, 4000.0, 5000.0, 7000.0, 10000.0]
)
_CM_T: Final = np.array([80.0, 110.0, 150.0, 190.0, 230.0, 270.0, 310.0, 340.0])
_CM_RW: Final = np.array(
    [
        [0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00],
        [2.77, 1.94, 1.52, 1.23, 1.23, 1.15, 0.95, 0.83],
        [6.89, 5.51, 4.58, 3.91, 3.91, 4.10, 4.49, 4.75],
        [10.16, 8.38, 7.22, 6.60, 6.60, 7.05, 7.67, 8.70],
        [13.57, 11.50, 9.82, 9.36, 9.65, 10.65, 11.90, 13.80],
        [16.62, 13.81, 12.26, 11.64, 12.34, 13.83, 15.76, 17.90],
        [20.92, 17.58, 15.54, 15.52, 16.58, 18.67, 21.80, 24.60],
        [23.85, 20.92, 18.67, 18.75, 20.26, 22.96, 26.99, 30.40],
        [27.10, 23.74, 21.40, 21.48, 23.34, 26.72, 31.38, 35.40],
        [31.50, 28.71, 26.15, 26.06, 28.38, 32.76, 39.24, 44.80],
        [36.80, 33.55, 31.12, 31.38, 34.27, 40.40, 49.17, 57.30],
    ]
)
# Salinity correction: log10(Rw_brine / Rw_pure) on a (temperature [°F], ppm) grid.
_SAL_T: Final = np.array([70.0, 100.0, 150.0, 200.0, 250.0])
_SAL_PPM: Final = np.array([0.0, 300_000.0])
_SAL_LOGR: Final = np.array(
    [
        [0.0, -0.7472],
        [0.0, -0.6778],
        [0.0, -0.5850],
        [0.0, -0.5528],
        [0.0, -0.5228],
    ]
)


_CM_P_POINTS: Final = tuple(_CM_P.tolist())
_CM_T_POINTS: Final = tuple(_CM_T.tolist())
_CM_RW_POINTS: Final = tuple(tuple(row) for row in _CM_RW.tolist())
_SAL_T_POINTS: Final = tuple(_SAL_T.tolist())
_SAL_PPM_POINTS: Final = tuple(_SAL_PPM.tolist())
_SAL_LOGR_POINTS: Final = tuple(tuple(row) for row in _SAL_LOGR.tolist())
"""The two charts as :func:`rodlift._interp.interp2_point` takes them."""


@overload
def salinity_ppm(water_sg: float) -> float: ...
@overload
def salinity_ppm(water_sg: ArrayLike) -> FloatArray: ...
def salinity_ppm(water_sg: ArrayLike) -> FloatOrArray:
    """Approximate dissolved-solids content (ppm by weight) from water specific gravity.

    ``ppm = 10⁴ S`` with the weight percent ``S = 100 (γw − 1) / (0.66 γw)``, a fit to the
    brine density versus total dissolved solids chart after McCain, as reproduced in
    Brill & Beggs (1991), Fig. 2.19 (k = 0.65-0.67 for S = 6-25 %). The equation that
    McCain (1990, *The Properties of Petroleum Fluids*, 2nd ed., Eq. B-64) fits to his
    chart has k from 0.69 at 6 % to 0.64 at 25 %: for its density, this function finds
    4 % more solids at 6 % and 2 % less at 25 %.

    The curve of the chart ends at 26 % of solids and 75.0 lb/ft³, near a saturated
    brine: a heavier water, above a gravity of 1.2071 by this equation, is warned about.

    Parameters
    ----------
    water_sg
        Specific gravity of the water relative to pure water at 60 °F, 1 or more; scalar
        or array.

    Returns
    -------
    float or ndarray
        Total dissolved solids, ppm by weight (mg of salt per kg of brine).

    Raises
    ------
    InvalidInputError
        If a gravity is below 1, which would give less than no solids.

    Warns
    -----
    CorrelationRangeWarning
        If a gravity is above 1.2071, where the solids pass the 26 % at which the chart
        ends.

    Examples
    --------
    >>> from rodlift.pvt import water
    >>> round(water.salinity_ppm(1.07))
    99122
    """
    sg = as_array(water_sg, "water_sg")
    salt_pct = _brine_salt_percent(sg)
    _report_solids(sg, salt_pct, _SOLIDS_DENSITY_CHART)
    return to_output(1.0e4 * salt_pct)


def _salt_percent(sg: FloatOrArray) -> FloatArray:
    """Total dissolved solids, weight percent, from the water specific gravity."""
    return np.asarray(100.0 * (sg - 1.0) / (0.66 * sg), dtype=np.float64)


def _gravity_of(salt_pct: float) -> float:
    """The water specific gravity that has ``salt_pct`` weight percent of solids."""
    return 1.0 / (1.0 - 0.66 * salt_pct / 100.0)


_SOLIDS_DENSITY_CHART: Final = 26.0
"""Solids, weight percent, at which the curve of brine density that :func:`salinity_ppm`
fits ends (Brill & Beggs 1991, Fig. 2.19, after McCain), at 75.0 lb/ft³."""
_SOLIDS_VISCOSITY_CHART: Final = 24.0
"""Solids, weight percent, at which Frick's chart of the ratio of brine to pure-water
viscosity ends (Brill & Beggs 1991, Fig. 2.33)."""
_CHARTS: Final = {
    _SOLIDS_DENSITY_CHART: (
        "the dissolved solids found from water_sg are",
        "the chart of brine density that gives them (Brill & Beggs 1991, Fig. 2.19)",
    ),
    _SOLIDS_VISCOSITY_CHART: (
        "the brine viscosity is",
        "Frick's chart of its ratio to that of pure water (Brill & Beggs 1991, Fig. 2.33)",
    ),
}
"""What each limit on the solids bounds, and the chart where it is read."""


def _require_brine(sg: FloatOrArray) -> None:
    """Refuse a water specific gravity below 1; NaN, a missing value, passes."""
    values = np.atleast_1d(sg)
    below = values < 1.0
    if np.any(below):
        msg = (
            f"water_sg must be 1 or more, got {float(values[below][0])!r}: it is the "
            "specific gravity of the water relative to pure water at 60 °F, and its "
            "dissolved solids are found from how much heavier than pure water it is. For "
            "a liquid lighter than water, give an oil of that gravity (api)"
        )
        raise InvalidInputError(msg)


def _brine_salt_percent(sg: FloatOrArray) -> FloatArray:
    """The solids of the water specific gravity ``sg``, weight percent, checked."""
    _require_brine(sg)
    return _salt_percent(sg)


def _report_solids(sg: FloatOrArray, salt_pct: FloatOrArray, limit: float) -> None:
    """Warn if the solids of a gravity are above ``limit``, where a chart ends."""
    salt = np.atleast_1d(salt_pct)
    beyond = salt > limit
    if np.any(beyond):
        what, chart = _CHARTS[limit]
        first = int(np.flatnonzero(beyond)[0])
        report(
            f"{what} extrapolated: water_sg = {float(np.atleast_1d(sg)[first]):.4g} has "
            f"{float(salt[first]):.3g} % of dissolved solids, beyond the {limit:g} % "
            f"(water_sg {_gravity_of(limit):.4f}) at which {chart} ends",
            CorrelationRangeWarning,
        )


@overload
def water_gas_solubility(pressure: float, temperature: float, water_sg: float = ...) -> float: ...
@overload
def water_gas_solubility(
    pressure: ArrayLike, temperature: ArrayLike, water_sg: ArrayLike = ...
) -> FloatArray: ...
def water_gas_solubility(
    pressure: ArrayLike, temperature: ArrayLike, water_sg: ArrayLike = 1.0
) -> FloatOrArray:
    """Solubility of natural gas in water or brine, m³/m³.

    Pure-water solubility from Culberson & McKetta [CulbersonMcKetta1951]_, corrected for
    salinity with the chart of Dodson & Standing [DodsonStanding1944]_. Chart values are
    interpolated bilinearly (linear extrapolation outside the chart). The chart starts
    at atmospheric pressure, where the water holds no gas: the solubility is zero there
    and below, and wherever the extrapolation would take it below zero.

    The salinity is that of :func:`salinity_ppm`. The chart of Dodson & Standing goes to
    300,000 ppm (Brill & Beggs [BrillBeggs1991]_, Fig. 2.11), beyond the 26 % of solids
    of the chart of brine density from which the salinity is found: that one bounds the
    gravity, at 1.2071.

    Parameters
    ----------
    pressure
        Absolute pressure, Pa.
    temperature
        Temperature, K.
    water_sg
        Specific gravity of the water relative to pure water at 60 °F, 1 or more.

    Returns
    -------
    float or ndarray
        Gas in solution in the water, standard m³ of gas per standard m³ of water; never
        negative.

    Raises
    ------
    InvalidInputError
        If ``pressure`` or ``temperature`` is not positive, or a gravity is below 1.

    Warns
    -----
    CorrelationRangeWarning
        If a gravity is above 1.2071 (see :func:`salinity_ppm`).
    UnitsWarning
        If ``pressure`` is outside 5 kPa to 1 GPa, or ``temperature`` outside 200 to
        700 K: a value in other units than Pa and K.

    Examples
    --------
    >>> from rodlift.pvt import water
    >>> round(water.water_gas_solubility(10e6, 350.0, 1.05), 3)
    1.209
    >>> water.water_gas_solubility(50e3, 350.0, 1.05)
    0.0
    """
    require_pressure("pressure", pressure)
    require_temperature("temperature", temperature)
    p = as_array(units.pa_to_psi(as_array(pressure, "pressure")))
    t = as_array(units.k_to_degf(as_array(temperature, "temperature")))
    return _gas_solubility(p, t, as_array(salinity_ppm(water_sg)))


def _gas_solubility(p: FloatArray, t: FloatArray, ppm: FloatArray) -> FloatOrArray:
    """:func:`water_gas_solubility`, m³/m³, at ``p`` in psia and ``t`` in °F.

    ``ppm`` is the salinity, which the caller has checked: a :class:`BlackOil` says once,
    when it is created, what the water functions say at every evaluation.
    """
    rw_pure = interp2(p, t, _CM_P, _CM_T, _CM_RW)
    log_ratio = interp2(t, ppm, _SAL_T, _SAL_PPM, _SAL_LOGR)
    return units.scf_per_stb_to_m3_per_m3(_brine_solubility_field(rw_pure, log_ratio))


def _brine_solubility_field(rw_pure: FloatOrArray, log_ratio: FloatOrArray) -> FloatOrArray:
    """Gas solubility in brine, scf/STB, from that in pure water and the chart's ratio.

    For floats as for arrays, with the same bits (see ``BlackOil._single_state``).
    """
    return np.maximum(rw_pure * np.power(10.0, as_array(log_ratio)), 0.0)


def _solubility_point(p: float, t: float, ppm: float) -> float:
    """:func:`water_gas_solubility` at one state, scf/STB: ``p`` in psia, ``t`` in °F."""
    rw_pure = interp2_point(p, t, _CM_P_POINTS, _CM_T_POINTS, _CM_RW_POINTS)
    log_ratio = interp2_point(t, ppm, _SAL_T_POINTS, _SAL_PPM_POINTS, _SAL_LOGR_POINTS)
    return float(_brine_solubility_field(rw_pure, log_ratio))


@overload
def water_fvf(pressure: float, temperature: float) -> float: ...
@overload
def water_fvf(pressure: ArrayLike, temperature: ArrayLike) -> FloatArray: ...
def water_fvf(pressure: ArrayLike, temperature: ArrayLike) -> FloatOrArray:
    """Water formation volume factor, m³/m³, from Gould [Gould1974]_.

    ``Bw = 1 + 1.2·10⁻⁴ ΔT + 10⁻⁶ ΔT² − 3.33·10⁻⁶ p`` with ΔT = T − 60 °F and p in psia,
    as given by Brill & Mukherjee [BrillMukherjee1999]_, Eq. B-48 (whose first term is
    printed as 2.0: a volume factor is 1 at standard conditions).

    The factor is not limited to 1 or more. Water expands as the pressure drops, at
    every pressure (Brill & Beggs [BrillBeggs1991]_, p. 2-22): the last term is its
    compressibility, 3.33·10⁻⁶ per psi. Cold water under pressure therefore takes less
    volume than at the surface: 0.989 at 80 °F and 4,000 psia.

    Parameters
    ----------
    pressure
        Absolute pressure, Pa.
    temperature
        Temperature, K.

    Returns
    -------
    float or ndarray
        Water formation volume factor, m³/m³.

    Raises
    ------
    InvalidInputError
        If ``pressure`` or ``temperature`` is not positive.

    Warns
    -----
    UnitsWarning
        If ``pressure`` is outside 5 kPa to 1 GPa, or ``temperature`` outside 200 to
        700 K: a value in other units than Pa and K.

    Examples
    --------
    >>> from rodlift import units
    >>> from rodlift.pvt import water
    >>> p, t = units.psi_to_pa(4000.0), units.degf_to_k(80.0)
    >>> round(float(water.water_fvf(p, t)), 4)
    0.9895
    """
    require_pressure("pressure", pressure)
    require_temperature("temperature", temperature)
    return _water_fvf(pressure, temperature)


def _water_fvf(pressure: ArrayLike, temperature: ArrayLike) -> FloatOrArray:
    """:func:`water_fvf` without the checks of its inputs, for the package.

    The functions of the package that evaluate a fluid many times check its state
    once, and call this.
    """
    p = as_array(units.pa_to_psi(as_array(pressure, "pressure")))
    return to_output(
        as_array(_fvf_field(p, as_array(units.k_to_degf(as_array(temperature, "temperature")))))
    )


def _fvf_field(p: FloatOrArray, t: FloatOrArray) -> FloatOrArray:
    """Water formation volume factor at ``p`` in psia and ``t`` in °F."""
    dt = t - 60.0
    return 1.0 + 1.2e-4 * dt + 1.0e-6 * (dt * dt) - 3.33e-6 * p


# Fit of the average curve of Van Wingen's chart (Brill & Beggs 1991, p. 2-54):
# ln μ [cP] = A − B T + C T², T in °F. The points of the chart run from about 30 to
# 320 °F. The parabola has its minimum at B/(2C) = 373.1 °F, 0.173 cP.
_VW_A: Final = 1.003
_VW_B: Final = 1.479e-2
_VW_C: Final = 1.982e-5
_VW_T_MIN: Final = 30.0 - 1e-9
_VW_T_MAX: Final = 320.0 + 1e-9
_VW_T_FLAT: Final = _VW_B / (2.0 * _VW_C)


@overload
def water_viscosity(temperature: float, water_sg: float = ...) -> float: ...
@overload
def water_viscosity(temperature: ArrayLike, water_sg: ArrayLike = ...) -> FloatArray: ...
def water_viscosity(temperature: ArrayLike, water_sg: ArrayLike = 1.0) -> FloatOrArray:
    """Viscosity of produced water at low pressure, Pa·s.

    Pure-water viscosity from the chart of Van Wingen [VanWingen1950]_, as [BrillBeggs1991]_
    (p. 2-54) fit its average curve and [BrillMukherjee1999]_ (Eq. B-53) repeat it:
    ``μ = exp(1.003 − 1.479·10⁻² T + 1.982·10⁻⁵ T²)`` cP with T in °F. It is multiplied by
    the salinity factor ``1 + (0.5/24) S`` for Frick's brine-viscosity chart [Frick1962]_
    as printed by Brill & Beggs (1991) for about 220 °F, where S is the total dissolved
    solids in weight percent (see :func:`salinity_ppm`). The chart goes to 24 % of solids
    (Brill & Beggs, Fig. 2.33), a gravity of 1.1882.

    The points of the chart run from about 30 to 320 °F (272.0 to 433.2 K). The exponent
    of the fit is a parabola with its minimum at 373.1 °F (462.7 K, 189.5 °C), beyond
    which the fit would rise with temperature, as the viscosity of water does not. The
    viscosity is held at that minimum, 0.173 mPa·s for pure water, from there up. Hot
    water is thinner than that: the chart of Matthews and Russell ([BrillMukherjee1999]_,
    Fig. B-20), which ends at 400 °F, has about 0.12 mPa·s at 373 °F and 0.11 mPa·s at
    390 °F.

    Parameters
    ----------
    temperature
        Temperature, K.
    water_sg
        Specific gravity of the water relative to pure water at 60 °F, 1 or more.

    Returns
    -------
    float or ndarray
        Water viscosity, Pa·s.

    Raises
    ------
    InvalidInputError
        If ``temperature`` is not positive, or a gravity is below 1.

    Warns
    -----
    CorrelationRangeWarning
        If a temperature is outside 30 to 320 °F (272.0 to 433.2 K), the temperatures of
        the chart; if a gravity is above 1.1882, where the solids pass the 24 % at which
        Frick's chart ends.
    UnitsWarning
        If ``temperature`` is outside 200 to 700 K, as one in °C or °F would be.

    Examples
    --------
    >>> from rodlift.pvt import water
    >>> round(water.water_viscosity(350.0, 1.07) * 1e3, 3)
    0.471
    """
    require_temperature("temperature", temperature)
    t = as_array(units.k_to_degf(as_array(temperature, "temperature")))
    sg = as_array(water_sg, "water_sg")
    salt_pct = _brine_salt_percent(sg)
    _report_solids(sg, salt_pct, _SOLIDS_VISCOSITY_CHART)
    return units.cp_to_pa_s(_viscosity_field(t, salt_pct))


def _viscosity_field(
    t: FloatOrArray,
    salt_pct: FloatOrArray,
) -> FloatOrArray:
    """Water viscosity, cP, at ``t`` in °F with ``salt_pct`` weight percent of solids.

    For floats as for arrays, with the same bits (see ``BlackOil._single_state``).
    """
    if np.any((t < _VW_T_MIN) | (t > _VW_T_MAX)):
        # The same text for every state, so that a traverse says it once.
        report(
            "Van Wingen water viscosity evaluated outside 30 to 320 °F (272.0 to 433.2 K), "
            "the temperatures of its data; above 373.1 °F (462.7 K) it is held at the "
            "minimum of the fit, 0.173 mPa·s for pure water, and hot water is thinner",
            CorrelationRangeWarning,
        )
    held = np.minimum(t, _VW_T_FLAT)
    mu_pure = np.exp(_VW_A - _VW_B * held + _VW_C * (held * held))
    return mu_pure * (0.5 / 24.0 * salt_pct + 1.0)
