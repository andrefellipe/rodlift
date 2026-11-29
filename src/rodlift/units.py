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
=====================  ===============  ==========================

Dimensionless inputs keep their customary definitions: oil gravity in °API, gas
specific gravity relative to air, water specific gravity relative to pure water.

All functions accept scalars or array-likes and are exact inverses of each other.

Examples
--------
>>> from rodlift import units
>>> round(units.psi_to_pa(14.696), 1)
101325.4
>>> round(units.degf_to_k(60.0), 4)
288.7056
"""

from __future__ import annotations

from typing import Final

from rodlift._typing import ArrayLike, FloatOrArray, as_array, to_output

__all__ = [
    "BBL",
    "CP",
    "FT",
    "FT3",
    "INCH",
    "LBM",
    "LBM_PER_FT3",
    "PSI",
    "P_STANDARD",
    "SCF_PER_STB",
    "T_STANDARD",
    "api_to_sg",
    "bbl_per_stb_to_m3_per_m3",
    "cp_to_pa_s",
    "degc_to_k",
    "degf_to_degr",
    "degf_to_k",
    "degr_to_k",
    "dyn_per_cm_to_n_per_m",
    "ft3_per_scf_to_m3_per_m3",
    "ft_to_m",
    "in_to_m",
    "k_to_degc",
    "k_to_degf",
    "k_to_degr",
    "kg_per_m3_to_lbm_per_ft3",
    "lbm_per_ft3_to_kg_per_m3",
    "m3_per_m3_to_scf_per_stb",
    "m_to_ft",
    "m_to_in",
    "pa_s_to_cp",
    "pa_to_psi",
    "per_pa_to_per_psi",
    "per_psi_to_per_pa",
    "psi_to_pa",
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
PSI: Final = LBM * 9.80665 / INCH**2
"""One pound-force per square inch in pascals."""
CP: Final = 1.0e-3
"""One centipoise in pascal-seconds."""
LBM_PER_FT3: Final = LBM / FT3
"""One lbm/ft³ in kg/m³."""
SCF_PER_STB: Final = FT3 / BBL
"""One scf/STB in m³/m³."""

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
def psi_to_pa(p: ArrayLike) -> FloatOrArray:
    """Convert psi to Pa."""
    return to_output(as_array(p) * PSI)


def pa_to_psi(p: ArrayLike) -> FloatOrArray:
    """Convert Pa to psi."""
    return to_output(as_array(p) / PSI)


# --------------------------------------------------------------------------- #
# Temperature
# --------------------------------------------------------------------------- #
def degf_to_k(t: ArrayLike) -> FloatOrArray:
    """Convert °F to K."""
    return to_output((as_array(t) + 459.67) / 1.8)


def k_to_degf(t: ArrayLike) -> FloatOrArray:
    """Convert K to °F."""
    return to_output(as_array(t) * 1.8 - 459.67)


def degf_to_degr(t: ArrayLike) -> FloatOrArray:
    """Convert °F to °R."""
    return to_output(as_array(t) + 459.67)


def degr_to_k(t: ArrayLike) -> FloatOrArray:
    """Convert °R to K."""
    return to_output(as_array(t) / 1.8)


def k_to_degr(t: ArrayLike) -> FloatOrArray:
    """Convert K to °R."""
    return to_output(as_array(t) * 1.8)


def degc_to_k(t: ArrayLike) -> FloatOrArray:
    """Convert °C to K."""
    return to_output(as_array(t) + 273.15)


def k_to_degc(t: ArrayLike) -> FloatOrArray:
    """Convert K to °C."""
    return to_output(as_array(t) - 273.15)


# --------------------------------------------------------------------------- #
# Length
# --------------------------------------------------------------------------- #
def ft_to_m(x: ArrayLike) -> FloatOrArray:
    """Convert feet to metres."""
    return to_output(as_array(x) * FT)


def m_to_ft(x: ArrayLike) -> FloatOrArray:
    """Convert metres to feet."""
    return to_output(as_array(x) / FT)


def in_to_m(x: ArrayLike) -> FloatOrArray:
    """Convert inches to metres."""
    return to_output(as_array(x) * INCH)


def m_to_in(x: ArrayLike) -> FloatOrArray:
    """Convert metres to inches."""
    return to_output(as_array(x) / INCH)


# --------------------------------------------------------------------------- #
# Volume ratios
# --------------------------------------------------------------------------- #
def scf_per_stb_to_m3_per_m3(r: ArrayLike) -> FloatOrArray:
    """Convert a gas-oil ratio from scf/STB to m³/m³."""
    return to_output(as_array(r) * SCF_PER_STB)


def m3_per_m3_to_scf_per_stb(r: ArrayLike) -> FloatOrArray:
    """Convert a gas-oil ratio from m³/m³ to scf/STB."""
    return to_output(as_array(r) / SCF_PER_STB)


def bbl_per_stb_to_m3_per_m3(b: ArrayLike) -> FloatOrArray:
    """Convert a liquid formation volume factor (bbl/STB is already a volume ratio)."""
    return to_output(as_array(b) * 1.0)


def ft3_per_scf_to_m3_per_m3(b: ArrayLike) -> FloatOrArray:
    """Convert a gas formation volume factor (ft³/scf is already a volume ratio)."""
    return to_output(as_array(b) * 1.0)


# --------------------------------------------------------------------------- #
# Viscosity, compressibility, density, surface tension
# --------------------------------------------------------------------------- #
def cp_to_pa_s(mu: ArrayLike) -> FloatOrArray:
    """Convert centipoise to Pa·s."""
    return to_output(as_array(mu) * CP)


def pa_s_to_cp(mu: ArrayLike) -> FloatOrArray:
    """Convert Pa·s to centipoise."""
    return to_output(as_array(mu) / CP)


def per_psi_to_per_pa(c: ArrayLike) -> FloatOrArray:
    """Convert a compressibility from 1/psi to 1/Pa."""
    return to_output(as_array(c) / PSI)


def per_pa_to_per_psi(c: ArrayLike) -> FloatOrArray:
    """Convert a compressibility from 1/Pa to 1/psi."""
    return to_output(as_array(c) * PSI)


def lbm_per_ft3_to_kg_per_m3(rho: ArrayLike) -> FloatOrArray:
    """Convert lbm/ft³ to kg/m³."""
    return to_output(as_array(rho) * LBM_PER_FT3)


def kg_per_m3_to_lbm_per_ft3(rho: ArrayLike) -> FloatOrArray:
    """Convert kg/m³ to lbm/ft³."""
    return to_output(as_array(rho) / LBM_PER_FT3)


def dyn_per_cm_to_n_per_m(sigma: ArrayLike) -> FloatOrArray:
    """Convert dyn/cm to N/m."""
    return to_output(as_array(sigma) * 1.0e-3)


# --------------------------------------------------------------------------- #
# Oil gravity
# --------------------------------------------------------------------------- #
def api_to_sg(api: ArrayLike) -> FloatOrArray:
    """Convert oil gravity in °API to specific gravity at 60 °F (water = 1)."""
    return to_output(141.5 / (131.5 + as_array(api)))


def sg_to_api(sg: ArrayLike) -> FloatOrArray:
    """Convert oil specific gravity at 60 °F (water = 1) to °API."""
    return to_output(141.5 / as_array(sg) - 131.5)
