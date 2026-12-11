"""Unit conversions between SI and oilfield units.

rodlift works in SI units internally and in its public API:

=====================  ===============  ==========================
Quantity               SI unit          Common oilfield unit
=====================  ===============  ==========================
pressure               Pa (absolute)    psia
temperature            K                °F (°R for absolute)
gas-oil ratio          m³/m³            scf/STB
formation volume fac.  m³/m³            bbl/STB (rb/STB)
gas FVF                m³/m³            ft³/scf
viscosity              Pa·s             cP
compressibility        1/Pa             1/psi
density                kg/m³            lbm/ft³
surface tension        N/m              dyn/cm
length                 m                ft, in
force                  N                lbf
torque                 N·m              in·lbf
liquid rate            m³/s             m³/d, bbl/d
gas rate               m³/s (standard)  m³/d, scf/d
=====================  ===============  ==========================

Dimensionless inputs keep their customary definitions: oil gravity in °API, gas
specific gravity relative to air, water specific gravity relative to pure water.

All functions accept scalars or array-likes and are exact inverses of each other.

The factors themselves are constants of the module (``PSI``, ``INCH``, ``LBF``,
``BBL_PER_DAY`` and the others listed below). Each is the value of one unit in SI:
multiply by it to go to SI and divide by it to come back.

Examples
--------
>>> from rodlift import units
>>> round(units.psi_to_pa(14.696), 1)
101325.4
>>> round(units.degf_to_k(60.0), 4)
288.7056
>>> round(150.0 * units.BBL_PER_DAY / units.M3_PER_DAY, 2)  # 150 bbl/d in m³/d
23.85
>>> round(40_000.0 / units.LBF)  # 40 kN in lbf
8992
"""

from __future__ import annotations

from typing import Final, overload

import numpy as np

from rodlift._typing import ArrayLike, FloatArray, FloatOrArray, as_array, to_output
from rodlift._validate import require_gravity
from rodlift.exceptions import InvalidInputError

__all__ = [
    "BBL",
    "BBL_PER_DAY",
    "CP",
    "FT",
    "FT3",
    "INCH",
    "IN_LBF",
    "LBF",
    "LBM",
    "LBM_PER_FT3",
    "M3_PER_DAY",
    "PSI",
    "P_STANDARD",
    "SCF_PER_DAY",
    "SCF_PER_STB",
    "T_STANDARD",
    "api_to_sg",
    "bbl_per_day_to_m3_per_s",
    "bbl_per_stb_to_m3_per_m3",
    "cp_to_pa_s",
    "degc_to_k",
    "degf_to_degr",
    "degf_to_k",
    "degr_to_k",
    "dyn_per_cm_to_n_per_m",
    "ft3_per_scf_to_m3_per_m3",
    "ft_to_m",
    "in_lbf_to_n_m",
    "in_to_m",
    "k_to_degc",
    "k_to_degf",
    "k_to_degr",
    "kg_per_m3_to_lbm_per_ft3",
    "lbf_to_n",
    "lbm_per_ft3_to_kg_per_m3",
    "m3_per_day_to_m3_per_s",
    "m3_per_m3_to_scf_per_stb",
    "m3_per_s_to_bbl_per_day",
    "m3_per_s_to_m3_per_day",
    "m3_per_s_to_scf_per_day",
    "m_to_ft",
    "m_to_in",
    "n_m_to_in_lbf",
    "n_to_lbf",
    "pa_s_to_cp",
    "pa_to_psi",
    "per_pa_to_per_psi",
    "per_psi_to_per_pa",
    "psi_to_pa",
    "scf_per_day_to_m3_per_s",
    "scf_per_stb_to_m3_per_m3",
    "sg_to_api",
]

# --------------------------------------------------------------------------- #
# Exact conversion factors (to SI)
# --------------------------------------------------------------------------- #
FT: Final = 0.3048
"""One international foot in metres."""
INCH: Final = 0.0254
"""One inch in metres."""
FT3: Final = FT**3
"""One cubic foot in cubic metres."""
BBL: Final = 42.0 * 231.0 * INCH**3
"""One US oil barrel (42 US gallons) in cubic metres."""
LBM: Final = 0.45359237
"""One pound-mass in kilograms."""
LBF: Final = LBM * 9.80665
"""One pound-force in newtons: the weight of one pound-mass at standard gravity."""
IN_LBF: Final = LBF * INCH
"""One inch pound-force (in·lbf), the oilfield unit of torque, in newton metres."""
PSI: Final = LBF / INCH**2
"""One pound-force per square inch in pascals."""
CP: Final = 1.0e-3
"""One centipoise in pascal-seconds."""
LBM_PER_FT3: Final = LBM / FT3
"""One lbm/ft³ in kg/m³."""
SCF_PER_STB: Final = FT3 / BBL
"""One scf/STB in m³/m³."""
_DAY: Final = 86_400.0  # s
M3_PER_DAY: Final = 1.0 / _DAY
"""One cubic metre per day in m³/s."""
BBL_PER_DAY: Final = BBL / _DAY
"""One barrel per day in m³/s."""
SCF_PER_DAY: Final = FT3 / _DAY
"""One standard cubic foot per day in standard m³/s."""

# --------------------------------------------------------------------------- #
# Standard conditions (petroleum industry, US): 14.696 psia and 60 °F.
# --------------------------------------------------------------------------- #
P_STANDARD: Final = 101_325.0
"""Standard pressure, Pa (14.696 psia)."""
T_STANDARD: Final = (60.0 + 459.67) / 1.8
"""Standard temperature, K (60 °F)."""


# --------------------------------------------------------------------------- #
# Pressure
# --------------------------------------------------------------------------- #
@overload
def psi_to_pa(p: float) -> float: ...
@overload
def psi_to_pa(p: ArrayLike) -> FloatArray: ...
def psi_to_pa(p: ArrayLike) -> FloatOrArray:
    """Convert psi to Pa.

    Parameters
    ----------
    p
        Pressure, psi (scalar or array).

    Returns
    -------
    float or ndarray
        Pressure, Pa.

    Examples
    --------
    >>> from rodlift.units import psi_to_pa
    >>> round(psi_to_pa(1000.0), 1)
    6894757.3
    """
    return to_output(as_array(p, "p") * PSI)


@overload
def pa_to_psi(p: float) -> float: ...
@overload
def pa_to_psi(p: ArrayLike) -> FloatArray: ...
def pa_to_psi(p: ArrayLike) -> FloatOrArray:
    """Convert Pa to psi.

    Parameters
    ----------
    p
        Pressure, Pa (scalar or array).

    Returns
    -------
    float or ndarray
        Pressure, psi.
    """
    return to_output(as_array(p, "p") / PSI)


# --------------------------------------------------------------------------- #
# Temperature
# --------------------------------------------------------------------------- #
@overload
def degf_to_k(t: float) -> float: ...
@overload
def degf_to_k(t: ArrayLike) -> FloatArray: ...
def degf_to_k(t: ArrayLike) -> FloatOrArray:
    """Convert °F to K.

    Parameters
    ----------
    t
        Temperature, °F (scalar or array).

    Returns
    -------
    float or ndarray
        Temperature, K.

    Examples
    --------
    >>> from rodlift.units import degf_to_k
    >>> [round(v, 2) for v in degf_to_k([32.0, 212.0]).tolist()]
    [273.15, 373.15]
    """
    return to_output((as_array(t, "t") + 459.67) / 1.8)


@overload
def k_to_degf(t: float) -> float: ...
@overload
def k_to_degf(t: ArrayLike) -> FloatArray: ...
def k_to_degf(t: ArrayLike) -> FloatOrArray:
    """Convert K to °F.

    Parameters
    ----------
    t
        Temperature, K (scalar or array).

    Returns
    -------
    float or ndarray
        Temperature, °F.
    """
    return to_output(as_array(t, "t") * 1.8 - 459.67)


@overload
def degf_to_degr(t: float) -> float: ...
@overload
def degf_to_degr(t: ArrayLike) -> FloatArray: ...
def degf_to_degr(t: ArrayLike) -> FloatOrArray:
    """Convert °F to °R.

    Parameters
    ----------
    t
        Temperature, °F (scalar or array).

    Returns
    -------
    float or ndarray
        Absolute temperature, °R.
    """
    return to_output(as_array(t, "t") + 459.67)


@overload
def degr_to_k(t: float) -> float: ...
@overload
def degr_to_k(t: ArrayLike) -> FloatArray: ...
def degr_to_k(t: ArrayLike) -> FloatOrArray:
    """Convert °R to K.

    Parameters
    ----------
    t
        Absolute temperature, °R (scalar or array).

    Returns
    -------
    float or ndarray
        Temperature, K.
    """
    return to_output(as_array(t, "t") / 1.8)


@overload
def k_to_degr(t: float) -> float: ...
@overload
def k_to_degr(t: ArrayLike) -> FloatArray: ...
def k_to_degr(t: ArrayLike) -> FloatOrArray:
    """Convert K to °R.

    Parameters
    ----------
    t
        Temperature, K (scalar or array).

    Returns
    -------
    float or ndarray
        Absolute temperature, °R.
    """
    return to_output(as_array(t, "t") * 1.8)


@overload
def degc_to_k(t: float) -> float: ...
@overload
def degc_to_k(t: ArrayLike) -> FloatArray: ...
def degc_to_k(t: ArrayLike) -> FloatOrArray:
    """Convert °C to K.

    Parameters
    ----------
    t
        Temperature, °C (scalar or array).

    Returns
    -------
    float or ndarray
        Temperature, K.
    """
    return to_output(as_array(t, "t") + 273.15)


@overload
def k_to_degc(t: float) -> float: ...
@overload
def k_to_degc(t: ArrayLike) -> FloatArray: ...
def k_to_degc(t: ArrayLike) -> FloatOrArray:
    """Convert K to °C.

    Parameters
    ----------
    t
        Temperature, K (scalar or array).

    Returns
    -------
    float or ndarray
        Temperature, °C.
    """
    return to_output(as_array(t, "t") - 273.15)


# --------------------------------------------------------------------------- #
# Length
# --------------------------------------------------------------------------- #
@overload
def ft_to_m(x: float) -> float: ...
@overload
def ft_to_m(x: ArrayLike) -> FloatArray: ...
def ft_to_m(x: ArrayLike) -> FloatOrArray:
    """Convert feet to metres.

    Parameters
    ----------
    x
        Length, ft (scalar or array).

    Returns
    -------
    float or ndarray
        Length, m.
    """
    return to_output(as_array(x, "x") * FT)


@overload
def m_to_ft(x: float) -> float: ...
@overload
def m_to_ft(x: ArrayLike) -> FloatArray: ...
def m_to_ft(x: ArrayLike) -> FloatOrArray:
    """Convert metres to feet.

    Parameters
    ----------
    x
        Length, m (scalar or array).

    Returns
    -------
    float or ndarray
        Length, ft.
    """
    return to_output(as_array(x, "x") / FT)


@overload
def in_to_m(x: float) -> float: ...
@overload
def in_to_m(x: ArrayLike) -> FloatArray: ...
def in_to_m(x: ArrayLike) -> FloatOrArray:
    """Convert inches to metres.

    Parameters
    ----------
    x
        Length, in (scalar or array).

    Returns
    -------
    float or ndarray
        Length, m.
    """
    return to_output(as_array(x, "x") * INCH)


@overload
def m_to_in(x: float) -> float: ...
@overload
def m_to_in(x: ArrayLike) -> FloatArray: ...
def m_to_in(x: ArrayLike) -> FloatOrArray:
    """Convert metres to inches.

    Parameters
    ----------
    x
        Length, m (scalar or array).

    Returns
    -------
    float or ndarray
        Length, in.
    """
    return to_output(as_array(x, "x") / INCH)


# --------------------------------------------------------------------------- #
# Force and torque
# --------------------------------------------------------------------------- #
@overload
def lbf_to_n(force: float) -> float: ...
@overload
def lbf_to_n(force: ArrayLike) -> FloatArray: ...
def lbf_to_n(force: ArrayLike) -> FloatOrArray:
    """Convert pounds-force to newtons.

    Parameters
    ----------
    force
        Force, lbf (scalar or array).

    Returns
    -------
    float or ndarray
        Force, N.

    Examples
    --------
    >>> from rodlift.units import lbf_to_n
    >>> round(lbf_to_n(21_300.0))  # the structure of a C-228D-213-86 unit
    94747
    """
    return to_output(as_array(force, "force") * LBF)


@overload
def n_to_lbf(force: float) -> float: ...
@overload
def n_to_lbf(force: ArrayLike) -> FloatArray: ...
def n_to_lbf(force: ArrayLike) -> FloatOrArray:
    """Convert newtons to pounds-force.

    Parameters
    ----------
    force
        Force, N (scalar or array).

    Returns
    -------
    float or ndarray
        Force, lbf.
    """
    return to_output(as_array(force, "force") / LBF)


@overload
def in_lbf_to_n_m(torque: float) -> float: ...
@overload
def in_lbf_to_n_m(torque: ArrayLike) -> FloatArray: ...
def in_lbf_to_n_m(torque: ArrayLike) -> FloatOrArray:
    """Convert inch pounds-force to newton metres.

    Parameters
    ----------
    torque
        Torque, in·lbf (scalar or array). The rating of a speed reducer is given in
        thousands of them: 228 for a C-228D-213-86 unit.

    Returns
    -------
    float or ndarray
        Torque, N·m.

    Examples
    --------
    >>> from rodlift.units import in_lbf_to_n_m
    >>> round(in_lbf_to_n_m(228_000.0))
    25761
    """
    return to_output(as_array(torque, "torque") * IN_LBF)


@overload
def n_m_to_in_lbf(torque: float) -> float: ...
@overload
def n_m_to_in_lbf(torque: ArrayLike) -> FloatArray: ...
def n_m_to_in_lbf(torque: ArrayLike) -> FloatOrArray:
    """Convert newton metres to inch pounds-force.

    Parameters
    ----------
    torque
        Torque, N·m (scalar or array).

    Returns
    -------
    float or ndarray
        Torque, in·lbf.
    """
    return to_output(as_array(torque, "torque") / IN_LBF)


# --------------------------------------------------------------------------- #
# Volumetric rate
# --------------------------------------------------------------------------- #
@overload
def m3_per_day_to_m3_per_s(rate: float) -> float: ...
@overload
def m3_per_day_to_m3_per_s(rate: ArrayLike) -> FloatArray: ...
def m3_per_day_to_m3_per_s(rate: ArrayLike) -> FloatOrArray:
    """Convert cubic metres per day to cubic metres per second.

    Parameters
    ----------
    rate
        Volumetric rate of liquid or of gas, m³/d (scalar or array).

    Returns
    -------
    float or ndarray
        Volumetric rate, m³/s.

    Examples
    --------
    >>> from rodlift.units import m3_per_day_to_m3_per_s
    >>> m3_per_day_to_m3_per_s(43.2)
    0.0005
    """
    return to_output(as_array(rate, "rate") / _DAY)


@overload
def m3_per_s_to_m3_per_day(rate: float) -> float: ...
@overload
def m3_per_s_to_m3_per_day(rate: ArrayLike) -> FloatArray: ...
def m3_per_s_to_m3_per_day(rate: ArrayLike) -> FloatOrArray:
    """Convert cubic metres per second to cubic metres per day.

    Parameters
    ----------
    rate
        Volumetric rate of liquid or of gas, m³/s (scalar or array).

    Returns
    -------
    float or ndarray
        Volumetric rate, m³/d.
    """
    return to_output(as_array(rate, "rate") * _DAY)


@overload
def bbl_per_day_to_m3_per_s(rate: float) -> float: ...
@overload
def bbl_per_day_to_m3_per_s(rate: ArrayLike) -> FloatArray: ...
def bbl_per_day_to_m3_per_s(rate: ArrayLike) -> FloatOrArray:
    """Convert barrels per day to cubic metres per second.

    Parameters
    ----------
    rate
        Volumetric rate of liquid, bbl/d (scalar or array).

    Returns
    -------
    float or ndarray
        Volumetric rate, m³/s.

    Examples
    --------
    >>> from rodlift.units import bbl_per_day_to_m3_per_s
    >>> round(bbl_per_day_to_m3_per_s(150.0), 7)
    0.000276
    """
    return to_output(as_array(rate, "rate") * BBL_PER_DAY)


@overload
def m3_per_s_to_bbl_per_day(rate: float) -> float: ...
@overload
def m3_per_s_to_bbl_per_day(rate: ArrayLike) -> FloatArray: ...
def m3_per_s_to_bbl_per_day(rate: ArrayLike) -> FloatOrArray:
    """Convert cubic metres per second to barrels per day.

    Parameters
    ----------
    rate
        Volumetric rate of liquid, m³/s (scalar or array).

    Returns
    -------
    float or ndarray
        Volumetric rate, bbl/d.
    """
    return to_output(as_array(rate, "rate") / BBL_PER_DAY)


@overload
def scf_per_day_to_m3_per_s(rate: float) -> float: ...
@overload
def scf_per_day_to_m3_per_s(rate: ArrayLike) -> FloatArray: ...
def scf_per_day_to_m3_per_s(rate: ArrayLike) -> FloatOrArray:
    """Convert standard cubic feet per day to standard cubic metres per second.

    The two volumes are at the same standard conditions, those of rodlift
    (:data:`P_STANDARD` and :data:`T_STANDARD`): the volume and the time are converted,
    and no correction is made from one definition of standard conditions to another.

    Parameters
    ----------
    rate
        Gas rate at standard conditions, scf/d (scalar or array). A rate in Mscf/d is a
        thousand times that number.

    Returns
    -------
    float or ndarray
        Gas rate at standard conditions, m³/s.

    Examples
    --------
    >>> from rodlift.units import scf_per_day_to_m3_per_s
    >>> round(scf_per_day_to_m3_per_s(50_000.0), 5)  # 50 Mscf/d
    0.01639
    """
    return to_output(as_array(rate, "rate") * SCF_PER_DAY)


@overload
def m3_per_s_to_scf_per_day(rate: float) -> float: ...
@overload
def m3_per_s_to_scf_per_day(rate: ArrayLike) -> FloatArray: ...
def m3_per_s_to_scf_per_day(rate: ArrayLike) -> FloatOrArray:
    """Convert standard cubic metres per second to standard cubic feet per day.

    The two volumes are at the same standard conditions (see
    :func:`scf_per_day_to_m3_per_s`).

    Parameters
    ----------
    rate
        Gas rate at standard conditions, m³/s (scalar or array).

    Returns
    -------
    float or ndarray
        Gas rate at standard conditions, scf/d.
    """
    return to_output(as_array(rate, "rate") / SCF_PER_DAY)


# --------------------------------------------------------------------------- #
# Volume ratios
# --------------------------------------------------------------------------- #
@overload
def scf_per_stb_to_m3_per_m3(r: float) -> float: ...
@overload
def scf_per_stb_to_m3_per_m3(r: ArrayLike) -> FloatArray: ...
def scf_per_stb_to_m3_per_m3(r: ArrayLike) -> FloatOrArray:
    """Convert a gas-oil ratio from scf/STB to m³/m³.

    Parameters
    ----------
    r
        Gas-oil ratio, scf/STB (scalar or array).

    Returns
    -------
    float or ndarray
        Gas-oil ratio, standard m³ of gas per standard m³ of oil.

    Examples
    --------
    >>> from rodlift.units import scf_per_stb_to_m3_per_m3
    >>> round(scf_per_stb_to_m3_per_m3(500.0), 3)
    89.054
    """
    return to_output(as_array(r, "r") * SCF_PER_STB)


@overload
def m3_per_m3_to_scf_per_stb(r: float) -> float: ...
@overload
def m3_per_m3_to_scf_per_stb(r: ArrayLike) -> FloatArray: ...
def m3_per_m3_to_scf_per_stb(r: ArrayLike) -> FloatOrArray:
    """Convert a gas-oil ratio from m³/m³ to scf/STB.

    Parameters
    ----------
    r
        Gas-oil ratio, standard m³ of gas per standard m³ of oil (scalar or array).

    Returns
    -------
    float or ndarray
        Gas-oil ratio, scf/STB.
    """
    return to_output(as_array(r, "r") / SCF_PER_STB)


@overload
def bbl_per_stb_to_m3_per_m3(b: float) -> float: ...
@overload
def bbl_per_stb_to_m3_per_m3(b: ArrayLike) -> FloatArray: ...
def bbl_per_stb_to_m3_per_m3(b: ArrayLike) -> FloatOrArray:
    """Convert a liquid formation volume factor (bbl/STB is already a volume ratio).

    Parameters
    ----------
    b
        Liquid formation volume factor, bbl/STB (scalar or array).

    Returns
    -------
    float or ndarray
        Liquid formation volume factor, m³/m³ (numerically unchanged).
    """
    return to_output(as_array(b, "b") * 1.0)


@overload
def ft3_per_scf_to_m3_per_m3(b: float) -> float: ...
@overload
def ft3_per_scf_to_m3_per_m3(b: ArrayLike) -> FloatArray: ...
def ft3_per_scf_to_m3_per_m3(b: ArrayLike) -> FloatOrArray:
    """Convert a gas formation volume factor (ft³/scf is already a volume ratio).

    Parameters
    ----------
    b
        Gas formation volume factor, ft³/scf (scalar or array).

    Returns
    -------
    float or ndarray
        Gas formation volume factor, m³/m³ (numerically unchanged).
    """
    return to_output(as_array(b, "b") * 1.0)


# --------------------------------------------------------------------------- #
# Viscosity, compressibility, density, surface tension
# --------------------------------------------------------------------------- #
@overload
def cp_to_pa_s(mu: float) -> float: ...
@overload
def cp_to_pa_s(mu: ArrayLike) -> FloatArray: ...
def cp_to_pa_s(mu: ArrayLike) -> FloatOrArray:
    """Convert centipoise to Pa·s.

    Parameters
    ----------
    mu
        Dynamic viscosity, cP (scalar or array).

    Returns
    -------
    float or ndarray
        Dynamic viscosity, Pa·s.
    """
    return to_output(as_array(mu, "mu") * CP)


@overload
def pa_s_to_cp(mu: float) -> float: ...
@overload
def pa_s_to_cp(mu: ArrayLike) -> FloatArray: ...
def pa_s_to_cp(mu: ArrayLike) -> FloatOrArray:
    """Convert Pa·s to centipoise.

    Parameters
    ----------
    mu
        Dynamic viscosity, Pa·s (scalar or array).

    Returns
    -------
    float or ndarray
        Dynamic viscosity, cP.
    """
    return to_output(as_array(mu, "mu") / CP)


@overload
def per_psi_to_per_pa(c: float) -> float: ...
@overload
def per_psi_to_per_pa(c: ArrayLike) -> FloatArray: ...
def per_psi_to_per_pa(c: ArrayLike) -> FloatOrArray:
    """Convert a compressibility from 1/psi to 1/Pa.

    Parameters
    ----------
    c
        Compressibility, 1/psi (scalar or array).

    Returns
    -------
    float or ndarray
        Compressibility, 1/Pa.
    """
    return to_output(as_array(c, "c") / PSI)


@overload
def per_pa_to_per_psi(c: float) -> float: ...
@overload
def per_pa_to_per_psi(c: ArrayLike) -> FloatArray: ...
def per_pa_to_per_psi(c: ArrayLike) -> FloatOrArray:
    """Convert a compressibility from 1/Pa to 1/psi.

    Parameters
    ----------
    c
        Compressibility, 1/Pa (scalar or array).

    Returns
    -------
    float or ndarray
        Compressibility, 1/psi.
    """
    return to_output(as_array(c, "c") * PSI)


@overload
def lbm_per_ft3_to_kg_per_m3(rho: float) -> float: ...
@overload
def lbm_per_ft3_to_kg_per_m3(rho: ArrayLike) -> FloatArray: ...
def lbm_per_ft3_to_kg_per_m3(rho: ArrayLike) -> FloatOrArray:
    """Convert lbm/ft³ to kg/m³.

    Parameters
    ----------
    rho
        Density, lbm/ft³ (scalar or array).

    Returns
    -------
    float or ndarray
        Density, kg/m³.
    """
    return to_output(as_array(rho, "rho") * LBM_PER_FT3)


@overload
def kg_per_m3_to_lbm_per_ft3(rho: float) -> float: ...
@overload
def kg_per_m3_to_lbm_per_ft3(rho: ArrayLike) -> FloatArray: ...
def kg_per_m3_to_lbm_per_ft3(rho: ArrayLike) -> FloatOrArray:
    """Convert kg/m³ to lbm/ft³.

    Parameters
    ----------
    rho
        Density, kg/m³ (scalar or array).

    Returns
    -------
    float or ndarray
        Density, lbm/ft³.
    """
    return to_output(as_array(rho, "rho") / LBM_PER_FT3)


@overload
def dyn_per_cm_to_n_per_m(sigma: float) -> float: ...
@overload
def dyn_per_cm_to_n_per_m(sigma: ArrayLike) -> FloatArray: ...
def dyn_per_cm_to_n_per_m(sigma: ArrayLike) -> FloatOrArray:
    """Convert dyn/cm to N/m.

    Parameters
    ----------
    sigma
        Surface tension, dyn/cm (scalar or array).

    Returns
    -------
    float or ndarray
        Surface tension, N/m.
    """
    return to_output(as_array(sigma, "sigma") * 1.0e-3)


# --------------------------------------------------------------------------- #
# Oil gravity
# --------------------------------------------------------------------------- #
@overload
def api_to_sg(api: float) -> float: ...
@overload
def api_to_sg(api: ArrayLike) -> FloatArray: ...
def api_to_sg(api: ArrayLike) -> FloatOrArray:
    """Convert oil gravity in °API to specific gravity at 60 °F (water = 1).

    Parameters
    ----------
    api
        Oil gravity, °API (scalar or array).

    Returns
    -------
    float or ndarray
        Oil specific gravity at 60 °F (water = 1), dimensionless.

    Raises
    ------
    InvalidInputError
        If a gravity is at or below -131.5 °API, where the specific gravity would be
        infinite or not positive.

    Examples
    --------
    >>> from rodlift.units import api_to_sg
    >>> round(api_to_sg(30.0), 4)
    0.8762
    """
    a = as_array(api, "api")
    if np.any(a <= -131.5):
        first = float(np.atleast_1d(a)[np.atleast_1d(a) <= -131.5][0])
        msg = f"api must be above -131.5, where the specific gravity is infinite, got {first!r}"
        raise InvalidInputError(msg)
    return to_output(141.5 / (131.5 + a))


@overload
def sg_to_api(sg: float) -> float: ...
@overload
def sg_to_api(sg: ArrayLike) -> FloatArray: ...
def sg_to_api(sg: ArrayLike) -> FloatOrArray:
    """Convert oil specific gravity at 60 °F (water = 1) to °API.

    Parameters
    ----------
    sg
        Oil specific gravity at 60 °F (water = 1), dimensionless (scalar or array).

    Returns
    -------
    float or ndarray
        Oil gravity, °API.

    Raises
    ------
    InvalidInputError
        If a specific gravity is not positive.
    """
    require_gravity("sg", sg)
    return to_output(141.5 / as_array(sg, "sg") - 131.5)
