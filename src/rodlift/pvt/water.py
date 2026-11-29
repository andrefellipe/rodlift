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
"""

from __future__ import annotations

from typing import Final

import numpy as np

from rodlift import units
from rodlift._interp import interp2
from rodlift._typing import ArrayLike, FloatOrArray, as_array, to_output

__all__ = ["salinity_ppm", "water_fvf", "water_gas_solubility", "water_viscosity"]

# Culberson & McKetta (1951): gas solubility in pure water [scf/STB] on a
# (pressure [psia], temperature [°F]) grid.
_CM_P: Final = np.array([14.7, 200.0, 1000.0, 3000.0, 10000.0])
_CM_T: Final = np.array([80.0, 160.0, 220.0, 340.0])
_CM_RW: Final = np.array(
    [
        [0.0, 0.0, 0.0, 0.0],
        [2.2, 1.5, 1.5, 1.0],
        [10.3, 7.4, 6.6, 8.9],
        [20.7, 15.5, 16.3, 25.1],
        [36.9, 31.0, 34.0, 56.9],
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


def salinity_ppm(water_sg: ArrayLike) -> FloatOrArray:
    """Approximate dissolved-solids content (ppm by weight) from water specific gravity.

    ``ppm = (γw − 1)·10⁶ / (0.54·γw)``.
    """
    sg = as_array(water_sg)
    return to_output((sg - 1.0) * 1.0e6 / (0.54 * sg))


def water_gas_solubility(
    pressure: ArrayLike, temperature: ArrayLike, water_sg: ArrayLike = 1.0
) -> FloatOrArray:
    """Solubility of natural gas in water or brine, m³/m³.

    Pure-water solubility from Culberson & McKetta [CulbersonMcKetta1951]_, corrected for
    salinity with the chart of Dodson & Standing [DodsonStanding1944]_. Chart values are
    interpolated bilinearly (linear extrapolation outside the chart).

    Parameters
    ----------
    pressure
        Absolute pressure, Pa.
    temperature
        Temperature, K.
    water_sg
        Water specific gravity (pure water = 1).
    """
    p = as_array(units.pa_to_psi(pressure))
    t = as_array(units.k_to_degf(temperature))
    rw_pure = interp2(p, t, _CM_P, _CM_T, _CM_RW)
    log_ratio = interp2(t, as_array(salinity_ppm(water_sg)), _SAL_T, _SAL_PPM, _SAL_LOGR)
    rw = rw_pure * 10.0**log_ratio
    return units.scf_per_stb_to_m3_per_m3(rw)


def water_fvf(pressure: ArrayLike, temperature: ArrayLike) -> FloatOrArray:
    """Water formation volume factor, m³/m³, from Gould [Gould1974]_.

    ``Bw = 1 + 1.2·10⁻⁴ ΔT + 10⁻⁶ ΔT² − 3.33·10⁻⁶ p`` with ΔT = T − 60 °F and p in psia,
    floored at 1.0.
    """
    p = as_array(units.pa_to_psi(pressure))
    dt = as_array(units.k_to_degf(temperature)) - 60.0
    bw = 1.0 + 1.2e-4 * dt + 1.0e-6 * dt**2 - 3.33e-6 * p
    return to_output(np.maximum(bw, 1.0))


def water_viscosity(temperature: ArrayLike, water_sg: ArrayLike = 1.0) -> FloatOrArray:
    """Viscosity of produced water at low pressure, Pa·s.

    Pure-water viscosity from Van Wingen [VanWingen1950]_,
    ``μ = exp(1.003 − 1.479·10⁻² T + 1.982·10⁻⁵ T²)`` cP with T in °F, multiplied by the
    salinity factor ``1 + 0.02·S`` — a linear fit to Frick's brine-viscosity chart
    [Frick1962]_ — where S is the salt content in weight percent, estimated as
    ``S = 100 (γw − 1) / (0.58 γw)``.
    """
    t = as_array(units.k_to_degf(temperature))
    sg = as_array(water_sg)
    mu_pure = np.exp(1.003 - 1.479e-2 * t + 1.982e-5 * t**2)
    salt_pct = 100.0 * (sg - 1.0) / (0.58 * sg)
    return units.cp_to_pa_s(mu_pure * (0.02 * salt_pct + 1.0))
