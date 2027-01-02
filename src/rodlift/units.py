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

All functions accept scalars or array-likes, and the two converters of a unit are
inverses of each other to the rounding of floating point.

The factors themselves are constants of the module (``PSI``, ``INCH``, ``LBF``,
``BBL_PER_DAY`` and the others listed below). Each is the value of one unit in SI:
multiply by it to go to SI and divide by it to come back.

A value that comes with the name of its unit, from a file or from a table, is converted
by :func:`to_si` and :func:`from_si`, and a text such as ``"150 psi"`` by
:func:`parse_quantity`. The names are a closed list, :data:`UNITS_BY_KIND`, in which
every unit belongs to a kind of quantity (a pressure, a length, a liquid rate).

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
>>> round(units.to_si(2.441, "in", kind="length"), 6)
0.062001
>>> round(units.from_si(288.15, "degC", kind="temperature"), 2)
15.0
>>> units.UNITS_BY_KIND["length"]
('m', 'mm', 'cm', 'ft', 'in')
>>> units.UNITS_BY_KIND["gas_rate"]
('m3/s', 'm3/d', 'scf/d', 'Mscf/d')
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, overload

import numpy as np

from rodlift._echo import short
from rodlift._typing import ArrayLike, FloatArray, FloatOrArray, as_array, to_output
from rodlift._validate import require_positive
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
    "UNITS_BY_KIND",
    "api_to_sg",
    "bbl_per_day_to_m3_per_s",
    "bbl_per_stb_to_m3_per_m3",
    "cp_to_pa_s",
    "degc_to_k",
    "degf_to_degr",
    "degf_to_k",
    "degr_to_k",
    "dyn_per_cm_to_n_per_m",
    "from_si",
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
    "parse_quantity",
    "per_pa_to_per_psi",
    "per_psi_to_per_pa",
    "psi_to_pa",
    "scf_per_day_to_m3_per_s",
    "scf_per_stb_to_m3_per_m3",
    "sg_to_api",
    "to_si",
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
        If a specific gravity is not positive and finite.
    """
    require_positive("sg", sg)
    return to_output(141.5 / as_array(sg, "sg") - 131.5)


# --------------------------------------------------------------------------- #
# Units by name
# --------------------------------------------------------------------------- #
_Convert = Callable[[FloatArray], FloatArray]


@dataclass(frozen=True, eq=False)
class _Unit:
    """One unit of one kind of quantity: how its values go to SI and come back.

    Two names are the same unit when they hold the same object, which is how a name
    that belongs to two kinds (``Pa`` is a pressure and a stress) is known to mean one
    thing, and ``degC`` (a temperature, or a difference of temperatures) two.
    """

    to_si: _Convert
    from_si: _Convert


def _times(factor: float) -> _Unit:
    """A unit worth ``factor`` in SI."""
    return _Unit(lambda v: v * factor, lambda v: v / factor)


def _over(divisor: float) -> _Unit:
    """A unit of which ``divisor`` make one in SI."""
    return _Unit(lambda v: v / divisor, lambda v: v * divisor)


def _gauge(factor: float) -> _Unit:
    """A pressure read by a gauge: above one standard atmosphere, :data:`P_STANDARD`."""
    return _Unit(lambda v: v * factor + P_STANDARD, lambda v: (v - P_STANDARD) / factor)


_KGF: Final = 9.80665
"""One kilogram-force in newtons: the weight of one kilogram at standard gravity."""
_KGF_PER_CM2: Final = 98_066.5
"""One kilogram-force per square centimetre in pascals."""
_HP: Final = 550.0 * FT * LBF
"""One mechanical horsepower, 550 ft·lbf/s, in watts."""
_CV: Final = 75.0 * _KGF
"""One metric horsepower, 75 kgf·m/s, in watts."""

_SI: Final = _times(1.0)
_KILO: Final = _times(1.0e3)
_MEGA: Final = _times(1.0e6)
_PSI: Final = _times(PSI)
_BAR: Final = _times(1.0e5)
_KGF_CM2: Final = _times(_KGF_PER_CM2)
_MICRO: Final = _over(1.0e6)  # mm²/s and cSt
_PER_DAY: Final = _over(_DAY)
_MILLI: Final = _times(1.0e-3)  # cP and dyn/cm, as cp_to_pa_s and dyn_per_cm_to_n_per_m
_RANKINE: Final = _over(1.8)  # an absolute scale: a temperature and a difference alike

_UNITS: Final[dict[str, dict[str, _Unit]]] = {
    "pressure": {
        "Pa": _SI,
        "kPa": _KILO,
        "MPa": _MEGA,
        "bar": _BAR,
        "psi": _PSI,
        "atm": _times(P_STANDARD),
        "kgf/cm2": _KGF_CM2,
        "psig": _gauge(PSI),
        "barg": _gauge(1.0e5),
        "kPag": _gauge(1.0e3),
        "kgf/cm2g": _gauge(_KGF_PER_CM2),
    },
    "pressure_difference": {
        "Pa": _SI,
        "kPa": _KILO,
        "MPa": _MEGA,
        "bar": _BAR,
        "psi": _PSI,
        "kgf/cm2": _KGF_CM2,
    },
    "temperature": {
        "K": _SI,
        "degC": _Unit(lambda v: v + 273.15, lambda v: v - 273.15),
        "degF": _Unit(lambda v: (v + 459.67) / 1.8, lambda v: v * 1.8 - 459.67),
        "degR": _RANKINE,
    },
    "temperature_difference": {
        "K": _SI,
        "degC": _times(1.0),
        "degF": _over(1.8),
        "degR": _RANKINE,
    },
    "length": {
        "m": _SI,
        "mm": _over(1.0e3),
        "cm": _over(1.0e2),
        "ft": _times(FT),
        "in": _times(INCH),
    },
    "area": {
        "m2": _SI,
        "cm2": _over(1.0e4),
        "in2": _times(6.4516e-4),
    },
    "liquid_rate": {
        "m3/s": _SI,
        "m3/d": _PER_DAY,
        "bbl/d": _times(BBL_PER_DAY),
    },
    "gas_rate": {
        "m3/s": _SI,
        "m3/d": _PER_DAY,
        "scf/d": _times(SCF_PER_DAY),
        "Mscf/d": _times(1.0e3 * SCF_PER_DAY),
    },
    "gas_oil_ratio": {
        "m3/m3": _SI,
        "scf/STB": _times(SCF_PER_STB),
    },
    "viscosity": {
        "Pa.s": _SI,
        "mPa.s": _MILLI,
        "cP": _MILLI,
    },
    "kinematic_viscosity": {
        "m2/s": _SI,
        "mm2/s": _MICRO,
        "cSt": _MICRO,
    },
    "density": {
        "kg/m3": _SI,
        "g/cm3": _KILO,
        "lbm/ft3": _times(LBM_PER_FT3),
    },
    "force": {
        "N": _SI,
        "kN": _KILO,
        "lbf": _times(LBF),
        "kgf": _times(_KGF),
    },
    "torque": {
        "N.m": _SI,
        "kN.m": _KILO,
        "in.lbf": _times(IN_LBF),
    },
    "stress": {
        "Pa": _SI,
        "MPa": _MEGA,
        "GPa": _times(1.0e9),
        "psi": _PSI,
    },
    "pumping_speed": {
        "1/min": _SI,
    },
    "time": {
        "s": _SI,
    },
    "damping_coefficient": {
        "1/s": _SI,
    },
    "power": {
        "W": _SI,
        "kW": _KILO,
        "hp": _times(_HP),
        "cv": _times(_CV),
    },
    "angle": {
        "rad": _SI,
        "deg": _times(math.pi / 180.0),
    },
    "fraction": {
        "1": _SI,
        "%": _over(1.0e2),
    },
    "compressibility": {
        "1/Pa": _SI,
        "1/psi": _over(PSI),
    },
    "surface_tension": {
        "N/m": _SI,
        "mN/m": _MILLI,
        "dyn/cm": _MILLI,
    },
    "velocity": {
        "m/s": _SI,
        "ft/s": _times(FT),
    },
    "pressure_gradient": {
        "Pa/m": _SI,
        "kPa/m": _KILO,
        "psi/ft": _times(PSI / FT),
    },
    "productivity_index": {
        "m3/s/Pa": _SI,
        "m3/d/kPa": _times(M3_PER_DAY / 1.0e3),
        "bbl/d/psi": _times(BBL_PER_DAY / PSI),
    },
}

_ALIASES: Final[dict[str, str]] = {
    "psia": "psi",
    "kgf/cm²": "kgf/cm2",
    "kgf/cm²g": "kgf/cm2g",
    "°C": "degC",
    "°F": "degF",
    "°R": "degR",
    "m³/s": "m3/s",
    "m³/d": "m3/d",
    "bpd": "bbl/d",
    "STB/d": "bbl/d",
    "m³/m³": "m3/m3",
    "Pa·s": "Pa.s",
    "mPa·s": "mPa.s",
    "kg/m³": "kg/m3",
    "g/cm³": "g/cm3",
    "lbm/ft³": "lbm/ft3",
    "N·m": "N.m",
    "kN·m": "kN.m",
    "in·lbf": "in.lbf",
    "spm": "1/min",
    "m³/s/Pa": "m3/s/Pa",
    "m³/d/kPa": "m3/d/kPa",
    "m²": "m2",
    "cm²": "cm2",
    "in²": "in2",
    "m²/s": "m2/s",
    "mm²/s": "mm2/s",
}
"""Other spellings that field data use, each with the name that it stands for."""

_ALIAS_KINDS: Final[Mapping[str, tuple[str, ...]]] = MappingProxyType({"psia": ("pressure",)})
"""The spellings that stand for their unit in some of its kinds only.

``psia`` says that a pressure is absolute, which neither a stress nor a difference of
pressures is: it is read where a pressure is expected, and nowhere else.
"""

UNITS_BY_KIND: Final[Mapping[str, tuple[str, ...]]] = MappingProxyType(
    {kind: tuple(names) for kind, names in _UNITS.items()}
)
"""The names of the units that :func:`to_si` and :func:`from_si` take, by kind of quantity.

The first unit of each kind is the one that the functions of rodlift take and return:
``Pa`` for a pressure, ``K`` for a temperature, ``m3/s`` for a rate, and ``1/min``,
strokes per minute, for a pumping speed. A pressure is absolute, but for the four names
that end in ``g`` (``psig``, ``barg``, ``kPag``, ``kgf/cm2g``), which are gauge pressures.
"""

# The number is an atomic group: it is taken whole, and no digit of it is left to be
# read as a unit ("151" is not 15 with the unit "1"). Its digits are 0 to 9, which every
# program that reads the same text agrees on. The unit ends with a character that is no
# white space: as the shortest text before the last run of it, each run inside a text was
# tried from each of its places before the text was refused, in a time that grew with the
# square of its length (#461).
_QUANTITY: Final = re.compile(
    r"\s*((?>[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?))\s*(\S(?:.*\S)?)\s*"
)


def _spellings(kind: str) -> tuple[str, ...]:
    """The other spellings of the units of ``kind``, which are read beside their names."""
    names = _UNITS[kind]
    return tuple(
        other
        for other, name in _ALIASES.items()
        if name in names and kind in _ALIAS_KINDS.get(other, (kind,))
    )


def _units_by_kind_text() -> str:
    """Every name, kind by kind, for the message that refuses a name."""
    return "; ".join(f"{kind}: {', '.join(names)}" for kind, names in UNITS_BY_KIND.items())


def _find_unit(unit: object, kind: object) -> _Unit:
    """The unit that ``unit`` names, as a quantity of ``kind`` when one is given."""
    if kind is not None and (not isinstance(kind, str) or kind not in _UNITS):
        msg = f"kind must be one of {', '.join(_UNITS)}, got {short(kind)}"
        raise InvalidInputError(msg)
    if not isinstance(unit, str):
        msg = f"unit must be the name of a unit, as text, got {short(unit)}"
        raise InvalidInputError(msg)
    name = unit.strip()
    only = _ALIAS_KINDS.get(name)
    name = _ALIASES.get(name, name)
    found = {
        k: names[name]
        for k, names in _UNITS.items()
        if name in names and (only is None or k in only)
    }
    if kind is not None:
        if kind in found:
            return found[kind]
        kinds = list(found)
        named = " and of ".join([", of ".join(kinds[:-1]), kinds[-1]] if kinds[1:] else kinds)
        other = f", which is a unit of {named}" if found else ""
        msg = (
            f"unit must be a unit of {kind}, one of {', '.join(UNITS_BY_KIND[kind])}, "
            f"got {short(unit)}{other}"
        )
        raise InvalidInputError(msg)
    if not found:
        msg = (
            f"unit must be one of the units of rodlift, got {short(unit)}; {_units_by_kind_text()}"
        )
        raise InvalidInputError(msg)
    first = next(iter(found.values()))
    if any(other is not first for other in found.values()):
        msg = (
            f"unit {unit!r} is converted in one way as a {' and in another as a '.join(found)}: "
            f"pass the kind"
        )
        raise InvalidInputError(msg)
    return first


@overload
def to_si(value: float, unit: str, *, kind: str | None = None) -> float: ...
@overload
def to_si(value: ArrayLike, unit: str, *, kind: str | None = None) -> FloatArray: ...
def to_si(value: ArrayLike, unit: str, *, kind: str | None = None) -> FloatOrArray:
    """Convert a value in the unit named ``unit`` to the unit that rodlift works in.

    The names are those of :data:`UNITS_BY_KIND`, written exactly so (``MPa`` is not
    ``mPa``), and a few other spellings of them: ``°C``, ``°F`` and ``°R``, ``³`` and
    ``²`` for the powers, ``·`` for the dot of a product, ``psia`` for the ``psi`` of a
    pressure, ``bpd`` and ``STB/d`` for ``bbl/d``, ``spm`` for ``1/min``. A name outside
    the list is refused: there is no reading of expressions such as ``kg/cm2`` or
    ``lb/gal``.

    Parameters
    ----------
    value
        The quantity, in the unit ``unit`` (scalar or array).
    unit
        Name of the unit of ``value``.
    kind
        Kind of quantity that ``value`` is, one of the keys of :data:`UNITS_BY_KIND`
        (``"pressure"``, ``"length"``, ``"liquid_rate"``, ...). A unit of another kind is
        refused, which is how a diameter given in ``psi`` is caught. When it is omitted
        the name alone decides, and a name that is converted in two ways is refused:
        ``degC`` and ``degF`` are a temperature, with an offset, and a difference of
        temperatures, without one.

    Returns
    -------
    float or ndarray
        The quantity in the first unit of its kind: Pa (absolute, for a pressure), K, m,
        m², m³/s, m³/m³, Pa·s, m²/s, kg/m³, N, N·m, s, 1/s, W, rad, a fraction of 1,
        1/Pa, N/m, m/s, Pa/m, m³/s/Pa, and strokes per minute for a pumping speed.

    Raises
    ------
    InvalidInputError
        If ``unit`` is not a name of the list, is not a unit of ``kind``, or is
        converted in two ways and no ``kind`` is given; if ``kind`` is not a kind; if
        ``value`` is not a number or an array of numbers.

    Notes
    -----
    A gauge pressure (``psig``, ``barg``, ``kPag``, ``kgf/cm2g``) is taken above one
    standard atmosphere, :data:`P_STANDARD`, and not above the pressure of the air where
    the gauge was read. A difference of pressures (``kind="pressure_difference"``) has
    the units of a pressure but those and ``atm``. ``atm`` is the standard atmosphere,
    101 325 Pa; ``kgf`` is the weight of one kilogram at standard gravity, 9.806 65 N;
    ``hp`` is the mechanical horsepower, 550 ft·lbf/s, and ``cv`` the metric one,
    75 kgf·m/s; ``cSt`` is the centistokes, 1 mm²/s. ``Mscf/d`` is a thousand standard
    cubic feet per day. The factors are those of [NISTSP811]_.

    References
    ----------
    .. [NISTSP811] Thompson, A. and Taylor, B.N. (2008). *Guide for the Use of the
       International System of Units (SI)*, NIST Special Publication 811, 2008 edition,
       Appendix B.8, "Factors for units listed alphabetically", and Appendix B.9 for
       the square inch.

    Examples
    --------
    >>> from rodlift.units import to_si
    >>> round(to_si(150.0, "psig", kind="pressure"))
    1135539
    >>> to_si([1500.0, 2000.0], "bbl/d").round(6).tolist()
    [0.00276, 0.00368]
    >>> to_si(35.0, "%", kind="fraction")
    0.35
    """
    found = _find_unit(unit, kind)
    return to_output(found.to_si(as_array(value, "value")))


@overload
def from_si(value: float, unit: str, *, kind: str | None = None) -> float: ...
@overload
def from_si(value: ArrayLike, unit: str, *, kind: str | None = None) -> FloatArray: ...
def from_si(value: ArrayLike, unit: str, *, kind: str | None = None) -> FloatOrArray:
    """Convert a value from the unit that rodlift works in to the unit named ``unit``.

    The inverse of :func:`to_si`, with the same names and the same rules.

    Parameters
    ----------
    value
        The quantity, in the first unit of its kind in :data:`UNITS_BY_KIND`: Pa
        (absolute), K, m, m³/s, ... (scalar or array).
    unit
        Name of the unit wanted.
    kind
        Kind of quantity that ``value`` is, as in :func:`to_si`.

    Returns
    -------
    float or ndarray
        The quantity in the unit ``unit``.

    Raises
    ------
    InvalidInputError
        As :func:`to_si`.

    Examples
    --------
    >>> from rodlift.units import from_si
    >>> round(from_si(101_325.0, "psig", kind="pressure"), 12)
    0.0
    >>> from_si([0.0254, 0.3048], "in", kind="length").round(12).tolist()
    [1.0, 12.0]
    """
    found = _find_unit(unit, kind)
    return to_output(found.from_si(as_array(value, "value")))


def parse_quantity(text: str, *, kind: str | None = None) -> float:
    """Read a number followed by the name of its unit, such as ``"150 psi"``.

    Parameters
    ----------
    text
        A decimal number, with a point and without separators of thousands (``1500``,
        ``2.441``, ``-3.5e-4``), then the name of a unit as :func:`to_si` takes it. The
        space between the two may be left out.
    kind
        Kind of quantity expected, as in :func:`to_si`.

    Returns
    -------
    float
        The quantity in the first unit of its kind in :data:`UNITS_BY_KIND`.

    Raises
    ------
    InvalidInputError
        If ``text`` is not a number followed by a unit, and as :func:`to_si` for the
        unit and the kind.

    Examples
    --------
    >>> from rodlift.units import parse_quantity
    >>> parse_quantity("1500 m", kind="length")
    1500.0
    >>> round(parse_quantity("60 °C", kind="temperature"), 2)
    333.15
    >>> parse_quantity("35%")
    0.35
    """
    match = _QUANTITY.fullmatch(text) if isinstance(text, str) else None
    if match is None:
        msg = (
            f"a quantity must be a number followed by its unit, as in '150 psi', got {short(text)}"
        )
        raise InvalidInputError(msg)
    return to_si(float(match.group(1)), match.group(2), kind=kind)
