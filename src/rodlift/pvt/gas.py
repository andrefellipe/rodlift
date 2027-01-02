"""Natural-gas properties: pseudo-critical properties, z-factor, FVF, density, viscosity.

All public functions use SI units (Pa, K, kg/m³, Pa·s) and accept scalars or arrays.

References
----------
.. [Standing1977] Standing, M.B. (1977). *Volumetric and Phase Behavior of Oil Field
   Hydrocarbon Systems*. SPE, Dallas.
.. [WichertAziz1972] Wichert, E. and Aziz, K. (1972). "Calculate Z's for sour gases."
   *Hydrocarbon Processing*, 51(5), 119-122.
.. [Kay1936] Kay, W.B. (1936). "Density of hydrocarbon gases and vapors at high
   temperature and pressure." *Ind. Eng. Chem.*, 28(9), 1014-1019.
.. [DAK1975] Dranchuk, P.M. and Abou-Kassem, J.H. (1975). "Calculation of Z factors for
   natural gases using equations of state." *J. Can. Pet. Technol.*, 14(3), 34-36.
   Constants and equation as reproduced in [Londono2002]_ (Eq. 10) and [Mahmud2018]_.
.. [Londono2002] Londono, F.E., Archer, R.A. and Blasingame, T.A. (2002). "Simplified
   correlations for hydrocarbon gas viscosity and gas density." SPE 75721.
.. [Mahmud2018] Mahmud, W.M., Elmabrouk, S. and Sbiga, H.M. (2018). "Sensitivity
   analysis of the gas compressibility factor." *Proc. IEOM International Conference*,
   Bandung, Table 1.
.. [Lee1966] Lee, A.L., Gonzalez, M.H. and Eakin, B.E. (1966). "The viscosity of natural
   gases." *J. Pet. Technol.*, 18(8), 997-1000.
.. [McCain1990] McCain, W.D. Jr. (1990). *The Properties of Petroleum Fluids*, 2nd ed.
   PennWell Books, Tulsa. Appendix B: the equation of [DAK1975]_ with the same constants
   (Eqs. B-10 and B-11), and that of [Lee1966]_ with other constants (Eqs. B-26 to B-29).
"""

from __future__ import annotations

import math
from typing import Final, Generic, NamedTuple, cast, overload

import numpy as np
from numpy.typing import NDArray

from rodlift import units
from rodlift._kinds import declare
from rodlift._report import report
from rodlift._typing import ArrayLike, FloatArray, FloatOrArray, ValueT_co, as_array, to_output
from rodlift._validate import require_arguments, require_count, require_number, require_shapes
from rodlift.exceptions import ConvergenceWarning, CorrelationRangeWarning, InvalidInputError

__all__ = [
    "AIR_MOLAR_MASS",
    "R_GAS",
    "PseudoCritical",
    "gas_density",
    "gas_fvf",
    "gas_viscosity_lee",
    "pseudo_critical_properties",
    "z_factor",
    "z_factor_dranchuk_abou_kassem",
]

R_GAS: Final = 8.314462618
"""Universal gas constant, J/(mol·K)."""
AIR_MOLAR_MASS: Final = 28.97e-3
"""Molar mass of air, kg/mol."""

# Critical properties of non-hydrocarbon components (°R, psia).
_TC_N2, _PC_N2 = 227.3, 493.1
_TC_CO2, _PC_CO2 = 547.6, 1071.0
_TC_H2S, _PC_H2S = 672.4, 1306.0
# Their specific gravities (air = 1): molar mass over that of air.
_SG_N2, _SG_CO2, _SG_H2S = 0.967, 1.52, 1.18
_MIN_HYDROCARBON_SG: Final = 0.55
"""Gravity of the hydrocarbon part of a gas below which the gas is reported: methane,
the lightest hydrocarbon, has 0.554."""


class PseudoCritical(NamedTuple, Generic[ValueT_co]):
    """Pseudo-critical pressure (Pa) and temperature (K) of a gas mixture.

    Both are a ``float`` for one gas and arrays for an array of gases: to a type checker
    the class is ``PseudoCritical[float]`` or ``PseudoCritical[FloatArray]``, as
    :func:`pseudo_critical_properties` is given numbers or arrays.

    Attributes
    ----------
    pressure
        Pseudo-critical pressure, Pa (absolute).
    temperature
        Pseudo-critical temperature, K.
    """

    pressure: ValueT_co
    temperature: ValueT_co


declare(PseudoCritical, pressure="pressure", temperature="temperature")


def _check_fractions(y_n2: FloatArray, y_co2: FloatArray, y_h2s: FloatArray) -> None:
    total = y_n2 + y_co2 + y_h2s
    if np.any((y_n2 < 0) | (y_co2 < 0) | (y_h2s < 0)) or np.any(total >= 1.0):
        msg = "mole fractions must be non-negative and sum to less than 1"
        raise InvalidInputError(msg)


def _standing_pc_field(sg: FloatOrArray) -> tuple[FloatOrArray, FloatOrArray]:
    """Standing (1977) natural-gas pseudo-criticals; returns (psia, °R)."""
    ppc = 677.0 + 15.0 * sg - 37.5 * (sg * sg)
    tpc = 168.0 + 325.0 * sg - 12.5 * (sg * sg)
    return ppc, tpc


def _inert_sg(y_n2: FloatOrArray, y_co2: FloatOrArray, y_h2s: FloatOrArray) -> FloatOrArray:
    """What the non-hydrocarbon components add to the specific gravity of a gas."""
    return _SG_N2 * y_n2 + _SG_CO2 * y_co2 + _SG_H2S * y_h2s


def _hydrocarbon_sg(
    sg: FloatOrArray, y_n2: FloatOrArray, y_co2: FloatOrArray, y_h2s: FloatOrArray
) -> FloatOrArray:
    """Specific gravity of the hydrocarbon part of a gas of gravity ``sg``."""
    y_nhc = y_n2 + y_co2 + y_h2s
    return (sg - _SG_N2 * y_n2 - _SG_CO2 * y_co2 - _SG_H2S * y_h2s) / (1.0 - y_nhc)


def _require_hydrocarbon_sg(sg_hc: FloatArray) -> None:
    """Refuse a gas whose hydrocarbon part has no weight.

    ``gas_sg`` is the gravity of the whole gas. One who gives the gravity of the
    hydrocarbons alone together with the fractions of the other components has their
    weight taken off twice: the hydrocarbon part comes out lighter than methane, the
    lightest hydrocarbon (:func:`_report_hydrocarbon_sg`), or with no weight at all.
    """
    if np.any(sg_hc <= 0.0):
        msg = (
            "the non-hydrocarbon components (y_n2, y_co2, y_h2s) alone weigh as much as "
            "the gas or more: gas_sg is the specific gravity of the whole gas, with them"
        )
        raise InvalidInputError(msg)


def _report_hydrocarbon_sg(sg_hc: FloatArray) -> None:
    """Warn of a gas whose hydrocarbon part is lighter than the lightest hydrocarbon."""
    light = sg_hc < _MIN_HYDROCARBON_SG
    if np.any(light):
        report(
            f"the hydrocarbon part of the gas has a specific gravity of "
            f"{float(np.min(sg_hc[light])):.3g}, below that of methane (0.554), the "
            "lightest hydrocarbon: its pseudo-critical properties are extrapolated. "
            "gas_sg is the specific gravity of the whole gas, with its non-hydrocarbon "
            "components",
            CorrelationRangeWarning,
        )


def _check_composition(
    sg: FloatArray,
    y_n2: FloatArray,
    y_co2: FloatArray,
    y_h2s: FloatArray,
) -> None:
    """Check the fractions of the non-hydrocarbon gases and the hydrocarbons they leave.

    A function of the package that evaluates a gas many times checks it once, here, and
    then uses :func:`_pseudo_critical` or :func:`_z_factor`.
    """
    _check_fractions(y_n2, y_co2, y_h2s)
    sg_hc = as_array(_hydrocarbon_sg(sg, y_n2, y_co2, y_h2s))
    _require_hydrocarbon_sg(sg_hc)
    _report_hydrocarbon_sg(sg_hc)


def _pseudo_critical_field(
    sg: FloatOrArray, y_n2: FloatOrArray, y_co2: FloatOrArray, y_h2s: FloatOrArray
) -> tuple[FloatOrArray, FloatOrArray]:
    """Pseudo-criticals in field units (psia, °R), with sour/inert corrections.

    For floats as for arrays, with the same bits (see ``BlackOil._single_state``).
    """
    y_nhc = y_n2 + y_co2 + y_h2s
    # Gravity of the hydrocarbon fraction only.
    sg_hc = _hydrocarbon_sg(sg, y_n2, y_co2, y_h2s)
    ppc_hc, tpc_hc = _standing_pc_field(sg_hc)
    # Kay's mixing rule with the non-hydrocarbon components.
    ppc = (1.0 - y_nhc) * ppc_hc + y_n2 * _PC_N2 + y_co2 * _PC_CO2 + y_h2s * _PC_H2S
    tpc = (1.0 - y_nhc) * tpc_hc + y_n2 * _TC_N2 + y_co2 * _TC_CO2 + y_h2s * _TC_H2S
    # Wichert-Aziz correction for acid gases.
    a = y_co2 + y_h2s
    b = y_h2s
    eps = 120.0 * (np.power(a, 0.9) - np.power(a, 1.6)) + 15.0 * (np.sqrt(b) - np.power(b, 4.0))
    tpc_c = tpc - eps
    ppc_c = ppc * tpc_c / (tpc + b * (1.0 - b) * eps)
    return ppc_c, tpc_c


@overload
def pseudo_critical_properties(
    gas_sg: float, y_n2: float = ..., y_co2: float = ..., y_h2s: float = ...
) -> PseudoCritical[float]: ...
@overload
def pseudo_critical_properties(
    gas_sg: ArrayLike, y_n2: ArrayLike = ..., y_co2: ArrayLike = ..., y_h2s: ArrayLike = ...
) -> PseudoCritical[FloatArray]: ...
def pseudo_critical_properties(
    gas_sg: ArrayLike,
    y_n2: ArrayLike = 0.0,
    y_co2: ArrayLike = 0.0,
    y_h2s: ArrayLike = 0.0,
) -> PseudoCritical:
    """Pseudo-critical pressure and temperature of a natural gas.

    Uses Standing's natural-gas correlation [Standing1977]_ for the hydrocarbon fraction.
    When N₂, CO₂ or H₂S are present, the hydrocarbon gravity is isolated, the
    non-hydrocarbon critical properties are mixed in with Kay's rule [Kay1936]_, and the
    result is corrected for acid gases with Wichert and Aziz [WichertAziz1972]_.

    Parameters
    ----------
    gas_sg
        Gas specific gravity (air = 1), including the non-hydrocarbon components.
    y_n2, y_co2, y_h2s
        Mole fractions of nitrogen, carbon dioxide and hydrogen sulfide.

    Returns
    -------
    PseudoCritical
        ``(pressure [Pa], temperature [K])``.

    Raises
    ------
    InvalidInputError
        If ``gas_sg`` is not positive and finite; if a mole fraction is negative or they
        sum to 1 or more; if the shapes do not go together; or if the non-hydrocarbon
        components alone weigh as much as the gas or more
        (``0.967 y_n2 + 1.52 y_co2 + 1.18 y_h2s >= gas_sg``).

    Warns
    -----
    CorrelationRangeWarning
        If the hydrocarbon part of the gas,
        ``(gas_sg − 0.967 y_n2 − 1.52 y_co2 − 1.18 y_h2s)/(1 − y_n2 − y_co2 − y_h2s)``,
        has a specific gravity below 0.55: no hydrocarbon gas is lighter than methane
        (0.554), and Standing's correlation is extrapolated. It is what comes of giving
        the gravity of the hydrocarbons alone as ``gas_sg``.

    Examples
    --------
    >>> from rodlift.pvt import gas
    >>> pc = gas.pseudo_critical_properties(0.7)
    >>> round(pc.pressure / 1e6, 3), round(pc.temperature, 1)
    (4.613, 216.3)
    """
    require_arguments(gas_sg=gas_sg, y_n2=y_n2, y_co2=y_co2, y_h2s=y_h2s)
    sg = as_array(gas_sg, "gas_sg")
    n2, co2, h2s = as_array(y_n2, "y_n2"), as_array(y_co2, "y_co2"), as_array(y_h2s, "y_h2s")
    _check_composition(sg, n2, co2, h2s)
    return _pseudo_critical(sg, n2, co2, h2s)


def _pseudo_critical(
    sg: FloatArray, y_n2: FloatArray, y_co2: FloatArray, y_h2s: FloatArray
) -> PseudoCritical:
    """Pseudo-critical pressure (Pa) and temperature (K), composition not checked."""
    ppc, tpc = _pseudo_critical_field(sg, y_n2, y_co2, y_h2s)
    return PseudoCritical(units.psi_to_pa(ppc), units.degr_to_k(tpc))


# --------------------------------------------------------------------------- #
# Dranchuk & Abou-Kassem z-factor
# --------------------------------------------------------------------------- #
_DAK: Final = (
    0.3265, -1.0700, -0.5339, 0.01569, -0.05165,
    0.5475, -0.7361, 0.1844, 0.1056, 0.6134, 0.7210,
)  # fmt: skip
_DAK_SINGLE_VALUED: Final = 1.022
"""Pseudo-reduced temperature above which the equation gives one density for a pressure.

Below 1.0217, computed from the eleven constants, an isotherm has a stretch in which the
pressure falls as the density rises, so that some pressures have three densities; above
it the pressure rises with the density everywhere. Rounded up."""
_DAK_THREE_DENSITIES: Final = (
    "Dranchuk-Abou-Kassem z-factor evaluated at Tpr <= 1.022 (its published range is 1.0 < "
    "Tpr <= 3.0, Ppr < 30): below Tpr = 1.0217 the equation gives three densities at some "
    "pressures, and the z-factor, taken at the smallest, can jump between neighbouring "
    "pressures"
)
_DAK_OUTSIDE: Final = "Dranchuk-Abou-Kassem z-factor evaluated outside 1.0 < Tpr <= 3.0, Ppr < 30"


def _dak_terms(tr: FloatOrArray) -> tuple[FloatOrArray, ...]:
    """Coefficients of the equation at a pseudo-reduced temperature, a float or an array."""
    a1, a2, a3, a4, a5, a6, a7, a8, a9, a10, _ = _DAK
    t2, t3 = tr * tr, np.power(tr, 3)
    c1 = a1 + a2 / tr + a3 / t3 + a4 / np.power(tr, 4) + a5 / np.power(tr, 5)
    c2 = a6 + a7 / tr + a8 / t2
    c3 = a9 * (a7 / tr + a8 / t2)
    c4 = a10 / t3
    return c1, c2, c3, c4


def _dak_z(
    rho: FloatOrArray,
    r2: FloatOrArray,
    k: FloatOrArray,
    e: FloatOrArray,
    c: tuple[FloatOrArray, ...],
) -> FloatOrArray:
    """Compressibility factor of the equation at the reduced density ``rho``.

    ``r2`` is ``rho**2``, ``k`` is ``1 + A11 rho**2`` and ``e`` is ``exp(−A11 rho**2)``:
    the scan of the root has them ready for its densities.
    """
    c1, c2, c3, c4 = c
    return 1.0 + c1 * rho + c2 * r2 - c3 * r2 * r2 * rho + c4 * r2 * k * e


def _dak_residual(
    rho: FloatOrArray, tr: FloatOrArray, pr: FloatOrArray, c: tuple[FloatOrArray, ...]
) -> tuple[FloatOrArray, FloatOrArray]:
    """Residual ``f(rho) = rho*Tr*z(rho) - 0.27*Pr`` and its derivative."""
    c1, c2, c3, c4 = c
    a11 = _DAK[10]
    r2 = rho * rho
    e = np.exp(-a11 * r2)
    z = _dak_z(rho, r2, 1.0 + a11 * r2, e, c)
    f = rho * tr * z - 0.27 * pr
    dz = (
        c1
        + 2.0 * c2 * rho
        - 5.0 * c3 * r2 * r2
        + c4 * e * (2.0 * rho + 4.0 * a11 * r2 * rho - 2.0 * a11 * rho * r2 * (1.0 + a11 * r2))
    )
    df = tr * (z + rho * dz)
    return f, df


_SCAN_BLOCK: Final = 2048
"""States scanned at a time for the bracket of the root: the scan evaluates the equation
at 600 densities for each of them, 10 MB per block and intermediate array."""
_SCAN_RHO: Final = np.linspace(0.0, 3.0, 601)[1:]
"""Reduced densities at which the equation is scanned."""
_SCAN_RHO2: Final = _SCAN_RHO * _SCAN_RHO
_SCAN_K: Final = 1.0 + _DAK[10] * _SCAN_RHO2
_SCAN_E: Final = np.exp(-_DAK[10] * _SCAN_RHO2)
"""What :func:`_dak_z` takes besides the densities of the scan."""
for _scan in (_SCAN_RHO, _SCAN_RHO2, _SCAN_K, _SCAN_E):
    _scan.setflags(write=False)


def _dak_scan(pr: FloatOrArray, tr: FloatOrArray, c: tuple[FloatOrArray, ...]) -> NDArray[np.bool_]:
    """Whether the residual is not negative at each density of the scan (last axis)."""
    z = _dak_z(_SCAN_RHO, _SCAN_RHO2, _SCAN_K, _SCAN_E, c)
    return np.asarray(_SCAN_RHO * tr * z - 0.27 * pr >= 0.0)


def _dak_bracket(
    pr: FloatArray, tr: FloatArray, c: tuple[FloatArray, ...]
) -> tuple[FloatArray, FloatArray, NDArray[np.bool_]]:
    """Bracket of the smallest root in reduced density, and whether there is one.

    The equation is scanned on 600 densities in (0, 3]. The states are taken in blocks,
    so that the memory needed does not grow with their number.
    """
    grid = _SCAN_RHO
    flat_p, flat_t = pr.ravel(), tr.ravel()
    flat_c = tuple(ci.ravel() for ci in c)
    lo, hi = np.empty(flat_p.size), np.empty(flat_p.size)
    found = np.empty(flat_p.size, dtype=bool)
    for start in range(0, flat_p.size, _SCAN_BLOCK):
        block = slice(start, start + _SCAN_BLOCK)
        sign_change = _dak_scan(
            flat_p[block, None], flat_t[block, None], tuple(ci[block, None] for ci in flat_c)
        )
        found[block] = sign_change.any(axis=-1)
        k = np.argmax(sign_change, axis=-1)
        hi[block] = grid[k]
        lo[block] = np.where(k > 0, grid[np.maximum(k - 1, 0)], 0.0)
    return lo.reshape(pr.shape), hi.reshape(pr.shape), found.reshape(pr.shape)


@overload
def z_factor_dranchuk_abou_kassem(
    ppr: float, tpr: float, *, tolerance: float = ..., max_iterations: int = ...
) -> float: ...
@overload
def z_factor_dranchuk_abou_kassem(
    ppr: ArrayLike, tpr: ArrayLike, *, tolerance: float = ..., max_iterations: int = ...
) -> FloatArray: ...
def z_factor_dranchuk_abou_kassem(
    ppr: ArrayLike, tpr: ArrayLike, *, tolerance: float = 1e-12, max_iterations: int = 100
) -> FloatOrArray:
    """Gas compressibility factor from Dranchuk & Abou-Kassem [DAK1975]_.

    The 11-constant equation of state fitted to the Standing-Katz chart is solved for
    the reduced density. The *smallest* positive root (the vapour root) is located by a
    coarse scan and refined with safeguarded Newton iterations.

    Below ``tpr = 1.0217`` an isotherm of the equation has a stretch in which the pressure
    falls as the density rises, so that some pressures have three densities. The smallest
    is taken while there is one, and where it ends z jumps to the dense root: by 0.17
    just above ``tpr = 1.0``, 0.13 at 1.01 and 0.06 at 1.02, between pressures that differ
    in the fifth digit. No choice of root would remove the jump. Above 1.0217 the
    equation has one density for each pressure.

    A `CorrelationRangeWarning` is issued for ``tpr <= 1.022`` (the limit above, rounded
    up), and outside ``tpr <= 3.0`` and ``ppr < 30``. [McCain1990]_ (p. 510) gives the
    range ``1.0 < tpr <= 3.0`` from ``ppr = 0.2`` up, and a second one, ``ppr < 1.0``
    for ``0.7 < tpr < 1.0``, in which this function warns as well.

    Parameters
    ----------
    ppr
        Pseudo-reduced pressure (> 0).
    tpr
        Pseudo-reduced temperature (> 0).
    tolerance
        Absolute tolerance on the reduced density.
    max_iterations
        Maximum Newton iterations of each state. A state stops at its own convergence, so
        its z does not depend on the other states of the array.

    Returns
    -------
    float or ndarray
        Compressibility factor z. NaN where ``ppr`` or ``tpr`` is NaN.

    Raises
    ------
    InvalidInputError
        If ``ppr`` or ``tpr`` is not positive and finite, or if their shapes do not go
        together.

    Warns
    -----
    CorrelationRangeWarning
        For Tpr ≤ 1.022, where z can jump between neighbouring pressures, and for
        Tpr > 3.0 or Ppr ≥ 30, outside the published range 1.0 < Tpr ≤ 3.0,
        0.2 ≤ Ppr < 30. No warning is given below Ppr = 0.2: the equation is a
        virial-type expansion in the reduced density that tends to the ideal gas
        (z → 1) as the pressure tends to zero, so it stays accurate there.
    ConvergenceWarning
        If no root is found.
    """
    require_shapes(ppr=ppr, tpr=tpr)
    pr, tr = np.broadcast_arrays(as_array(ppr, "ppr"), as_array(tpr, "tpr"))
    tolerance = require_number("tolerance", tolerance, finite=False)
    max_iterations = require_count("max_iterations", max_iterations, minimum=0)
    pr = pr.astype(np.float64, copy=True)
    tr = tr.astype(np.float64, copy=True)
    if np.any((pr <= 0) | (tr <= 0) | (pr == math.inf) | (tr == math.inf)):
        msg = "pseudo-reduced pressure and temperature must be positive and finite"
        raise InvalidInputError(msg)
    # No lower limit on Ppr: every term of the equation beyond z = 1 carries a power of
    # the reduced density, so z -> 1 smoothly as the pressure falls (ideal gas). A state
    # at or below the limit of one density says that, which names the published range.
    three = tr <= _DAK_SINGLE_VALUED
    if np.any(three):
        report(_DAK_THREE_DENSITIES, CorrelationRangeWarning)
    if np.any(~three & ((tr > 3.0) | (pr >= 30.0))):
        report(_DAK_OUTSIDE, CorrelationRangeWarning)
    c = cast("tuple[FloatArray, ...]", _dak_terms(tr))

    lo, hi, found = _dak_bracket(pr, tr, c)

    # Safeguarded Newton inside [lo, hi]. A state that has converged keeps its density
    # while the others go on: another step would move its last digits, and its z would
    # depend on the other states of the array. Each density tried becomes an end of the
    # bracket and the step from it points inwards, so a step too small to change it is the
    # root found, and not a step out of the bracket: bisecting there would leave the root.
    rho = 0.5 * (lo + hi)
    active = found.copy()
    for _ in range(max_iterations):
        f, df = _dak_residual(rho, tr, pr, c)
        lo = np.where(f < 0.0, rho, lo)
        hi = np.where(f >= 0.0, rho, hi)
        with np.errstate(divide="ignore", invalid="ignore"):
            step = np.where(df > 0.0, f / df, np.inf)
        new = rho - step
        outside = ~np.isfinite(new) | ((new != rho) & ((new <= lo) | (new >= hi)))
        new = np.where(outside, 0.5 * (lo + hi), new)
        change = np.abs(new - rho)
        rho = np.where(active, new, rho)
        active &= ~(change <= tolerance)
        if not np.any(active):
            break

    # A state without a pressure or a temperature has no root to converge to: z is NaN.
    if not np.all((found & ~active) | np.isnan(pr) | np.isnan(tr)):
        report(
            "Dranchuk-Abou-Kassem z-factor did not converge for some inputs",
            ConvergenceWarning,
        )
    z = np.where(found, 0.27 * pr / (rho * tr), np.nan)
    return to_output(z)


def _dak_single(
    pr: float, tr: float, *, tolerance: float = 1e-12, max_iterations: int = 100
) -> tuple[float, bool] | None:
    """:func:`z_factor_dranchuk_abou_kassem` at one state, without its arrays.

    The same scan, the same Newton steps and the same arithmetic, so the same bits as
    that state in an array of any size.
    Returns z and whether the state is one for which that function warns. None where it
    has something else to say: a pseudo-reduced pressure or temperature that is not
    positive, no root, or no convergence.
    """
    if not (pr > 0.0 and tr > 0.0):
        return None
    outside = tr <= _DAK_SINGLE_VALUED or tr > 3.0 or pr >= 30.0
    c = _dak_terms(tr)
    sign_change = _dak_scan(pr, tr, c)
    if not sign_change.any():
        return None
    k = int(np.argmax(sign_change))
    hi = float(_SCAN_RHO[k])
    lo = float(_SCAN_RHO[k - 1]) if k > 0 else 0.0
    rho = 0.5 * (lo + hi)
    for _ in range(max_iterations):
        residual, slope = _dak_residual(rho, tr, pr, c)
        f, df = float(residual), float(slope)
        if f < 0.0:
            lo = rho
        if f >= 0.0:
            hi = rho
        new = rho - (f / df if df > 0.0 else math.inf)
        if not math.isfinite(new) or (new != rho and (new <= lo or new >= hi)):
            new = 0.5 * (lo + hi)
        converged = abs(new - rho) <= tolerance
        rho = float(new)
        if converged:
            return float(0.27 * pr / (rho * tr)), outside
    return None


@overload
def z_factor(
    pressure: float,
    temperature: float,
    gas_sg: float,
    *,
    y_n2: float = ...,
    y_co2: float = ...,
    y_h2s: float = ...,
) -> float: ...
@overload
def z_factor(
    pressure: ArrayLike,
    temperature: ArrayLike,
    gas_sg: ArrayLike,
    *,
    y_n2: ArrayLike = ...,
    y_co2: ArrayLike = ...,
    y_h2s: ArrayLike = ...,
) -> FloatArray: ...
def z_factor(
    pressure: ArrayLike,
    temperature: ArrayLike,
    gas_sg: ArrayLike,
    *,
    y_n2: ArrayLike = 0.0,
    y_co2: ArrayLike = 0.0,
    y_h2s: ArrayLike = 0.0,
) -> FloatOrArray:
    """Gas compressibility factor at pressure and temperature.

    Combines :func:`pseudo_critical_properties` with
    :func:`z_factor_dranchuk_abou_kassem`.

    Parameters
    ----------
    pressure
        Absolute pressure, Pa.
    temperature
        Temperature, K.
    gas_sg
        Gas specific gravity (air = 1).
    y_n2, y_co2, y_h2s
        Mole fractions of non-hydrocarbon components.

    Returns
    -------
    float or ndarray
        Compressibility factor z, dimensionless. NaN where the pressure or the
        temperature is NaN.

    Raises
    ------
    InvalidInputError
        If ``pressure`` or ``temperature`` is not positive and finite; and as
        :func:`pseudo_critical_properties`.

    Warns
    -----
    CorrelationRangeWarning
        As :func:`pseudo_critical_properties` (a gas whose hydrocarbon part is lighter
        than methane) and :func:`z_factor_dranchuk_abou_kassem`.
    UnitsWarning
        If ``pressure`` is outside 5 kPa to 1 GPa, or ``temperature`` outside 200 to
        700 K: a value in other units than Pa and K.

    Examples
    --------
    >>> from rodlift.pvt import gas
    >>> round(gas.z_factor(10e6, 350.0, 0.7), 3)
    0.86
    >>> round(gas.z_factor(10e6, 350.0, 0.7, y_co2=0.05), 3)
    0.877
    """
    require_arguments(
        pressure=pressure,
        temperature=temperature,
        gas_sg=gas_sg,
        y_n2=y_n2,
        y_co2=y_co2,
        y_h2s=y_h2s,
    )
    sg = as_array(gas_sg, "gas_sg")
    n2, co2, h2s = as_array(y_n2, "y_n2"), as_array(y_co2, "y_co2"), as_array(y_h2s, "y_h2s")
    _check_composition(sg, n2, co2, h2s)
    return _z_factor(
        as_array(pressure, "pressure"), as_array(temperature, "temperature"), sg, n2, co2, h2s
    )


def _z_factor(
    p: FloatArray,
    t: FloatArray,
    sg: FloatArray,
    y_n2: FloatArray,
    y_co2: FloatArray,
    y_h2s: FloatArray,
) -> FloatOrArray:
    """:func:`z_factor` of a gas whose composition has been checked."""
    ppc, tpc = _pseudo_critical(sg, y_n2, y_co2, y_h2s)
    return z_factor_dranchuk_abou_kassem(p / ppc, t / tpc)


@overload
def gas_fvf(pressure: float, temperature: float, z: float) -> float: ...
@overload
def gas_fvf(pressure: ArrayLike, temperature: ArrayLike, z: ArrayLike) -> FloatArray: ...
def gas_fvf(pressure: ArrayLike, temperature: ArrayLike, z: ArrayLike) -> FloatOrArray:
    """Gas formation volume factor, reservoir m³ per standard m³.

    ``Bg = (p_sc / T_sc) · z T / p`` with standard conditions 14.696 psia and 60 °F
    (see :data:`rodlift.units.P_STANDARD`, :data:`rodlift.units.T_STANDARD`).

    Parameters
    ----------
    pressure
        Absolute pressure, Pa.
    temperature
        Temperature, K.
    z
        Gas compressibility factor at ``pressure`` and ``temperature``, dimensionless.

    Returns
    -------
    float or ndarray
        Gas formation volume factor, m³/m³.

    Raises
    ------
    InvalidInputError
        If ``pressure``, ``temperature`` or ``z`` is not positive and finite, or if their
        shapes do not go together.

    Warns
    -----
    UnitsWarning
        If ``pressure`` is outside 5 kPa to 1 GPa, or ``temperature`` outside 200 to
        700 K: a value in other units than Pa and K.

    Examples
    --------
    >>> from rodlift.pvt import gas
    >>> round(gas.gas_fvf(10e6, 350.0, 0.9), 5)
    0.01106
    """
    require_arguments(pressure=pressure, temperature=temperature, z=z)
    return _gas_fvf(pressure, temperature, z)


def _gas_fvf(pressure: ArrayLike, temperature: ArrayLike, z: ArrayLike) -> FloatOrArray:
    """:func:`gas_fvf` without the checks of its inputs, for the package.

    The functions of the package that evaluate a fluid many times check its state
    once, and call this.
    """
    p, t, za = (
        as_array(pressure, "pressure"),
        as_array(temperature, "temperature"),
        as_array(z, "z"),
    )
    return to_output(as_array(_fvf_field(p, t, za)))


def _fvf_field(p: FloatOrArray, t: FloatOrArray, z: FloatOrArray) -> FloatOrArray:
    """Gas formation volume factor at ``p`` in Pa and ``t`` in K."""
    return units.P_STANDARD / units.T_STANDARD * z * t / p


@overload
def gas_density(pressure: float, temperature: float, gas_sg: float, z: float) -> float: ...
@overload
def gas_density(
    pressure: ArrayLike, temperature: ArrayLike, gas_sg: ArrayLike, z: ArrayLike
) -> FloatArray: ...
def gas_density(
    pressure: ArrayLike, temperature: ArrayLike, gas_sg: ArrayLike, z: ArrayLike
) -> FloatOrArray:
    """Gas density from the real-gas law, kg/m³: ``ρ = p M / (z R T)``.

    The molar mass is ``M = gas_sg`` times :data:`AIR_MOLAR_MASS`.

    Parameters
    ----------
    pressure
        Absolute pressure, Pa.
    temperature
        Temperature, K.
    gas_sg
        Gas specific gravity (air = 1).
    z
        Gas compressibility factor at ``pressure`` and ``temperature``, dimensionless.

    Returns
    -------
    float or ndarray
        Gas density, kg/m³.

    Raises
    ------
    InvalidInputError
        If ``pressure``, ``temperature``, ``gas_sg`` or ``z`` is not positive and finite,
        or if their shapes do not go together.

    Warns
    -----
    UnitsWarning
        If ``pressure`` is outside 5 kPa to 1 GPa, or ``temperature`` outside 200 to
        700 K: a value in other units than Pa and K.

    Examples
    --------
    >>> from rodlift.pvt import gas
    >>> round(gas.gas_density(10e6, 350.0, 0.7, 0.9), 2)
    77.43
    """
    require_arguments(pressure=pressure, temperature=temperature, gas_sg=gas_sg, z=z)
    return _gas_density(pressure, temperature, gas_sg, z)


def _gas_density(
    pressure: ArrayLike, temperature: ArrayLike, gas_sg: ArrayLike, z: ArrayLike
) -> FloatOrArray:
    """:func:`gas_density` without the checks of its inputs, for the package.

    The functions of the package that evaluate a fluid many times check its state
    once, and call this.
    """
    p, t, sg, za = (
        as_array(pressure, "pressure"),
        as_array(temperature, "temperature"),
        as_array(gas_sg, "gas_sg"),
        as_array(z, "z"),
    )
    return to_output(as_array(_density_field(p, t, sg, za)))


def _density_field(
    p: FloatOrArray, t: FloatOrArray, sg: FloatOrArray, z: FloatOrArray
) -> FloatOrArray:
    """Gas density, kg/m³, at ``p`` in Pa and ``t`` in K."""
    return p * AIR_MOLAR_MASS * sg / (z * R_GAS * t)


@overload
def gas_viscosity_lee(pressure: float, temperature: float, gas_sg: float, z: float) -> float: ...
@overload
def gas_viscosity_lee(
    pressure: ArrayLike, temperature: ArrayLike, gas_sg: ArrayLike, z: ArrayLike
) -> FloatArray: ...
def gas_viscosity_lee(
    pressure: ArrayLike, temperature: ArrayLike, gas_sg: ArrayLike, z: ArrayLike
) -> FloatOrArray:
    """Gas viscosity from Lee, Gonzalez and Eakin [Lee1966]_, Pa·s.

    The constants are those that Brill & Beggs (1991) and Brill & Mukherjee (1999) print
    for the correlation: ``9.4``, ``0.02``, ``209``, ``19``; ``3.5``, ``986``, ``0.01``;
    ``2.4``, ``0.2``. [McCain1990]_ prints others for the same paper (``9.379``,
    ``0.01607``, ``209.2``, ``19.26``; ``3.448``, ``986.4``, ``0.01009``; ``2.447``,
    ``0.2224``), with which the viscosity is up to 7 % higher for a gas of gravity 1.0
    (2.4 % apart on average for gravities of 0.55 to 1.0; see the Verification page).

    Parameters
    ----------
    pressure
        Absolute pressure, Pa.
    temperature
        Temperature, K.
    gas_sg
        Gas specific gravity (air = 1).
    z
        Gas compressibility factor at ``pressure`` and ``temperature``.

    Returns
    -------
    float or ndarray
        Gas viscosity, Pa·s.

    Raises
    ------
    InvalidInputError
        If ``pressure``, ``temperature``, ``gas_sg`` or ``z`` is not positive and finite,
        or if their shapes do not go together.

    Warns
    -----
    UnitsWarning
        If ``pressure`` is outside 5 kPa to 1 GPa, or ``temperature`` outside 200 to
        700 K: a value in other units than Pa and K.
    """
    require_arguments(pressure=pressure, temperature=temperature, gas_sg=gas_sg, z=z)
    return _gas_viscosity_lee(pressure, temperature, gas_sg, z)


def _gas_viscosity_lee(
    pressure: ArrayLike, temperature: ArrayLike, gas_sg: ArrayLike, z: ArrayLike
) -> FloatOrArray:
    """:func:`gas_viscosity_lee` without the checks of its inputs, for the package.

    The functions of the package that evaluate a fluid many times check its state
    once, and call this.
    """
    t_r = as_array(units.k_to_degr(as_array(temperature, "temperature")))
    sg = as_array(gas_sg, "gas_sg")
    rho_gcc = as_array(_gas_density(pressure, temperature, gas_sg, z)) * 1.0e-3
    return to_output(as_array(_lee_field(t_r, sg, rho_gcc) * units.CP))


def _lee_field(t_r: FloatOrArray, sg: FloatOrArray, rho_gcc: FloatOrArray) -> FloatOrArray:
    """Gas viscosity, cP, at ``t_r`` in °R and a density of ``rho_gcc`` g/cm³.

    For floats as for arrays, with the same bits (see ``BlackOil._single_state``).
    """
    m = 1.0e3 * AIR_MOLAR_MASS * sg  # g/mol
    k = (9.4 + 0.02 * m) * np.power(t_r, 1.5) / (209.0 + 19.0 * m + t_r)
    x = 3.5 + 986.0 / t_r + 0.01 * m
    y = 2.4 - 0.2 * x
    return 1.0e-4 * k * np.exp(x * np.power(rho_gcc, y))
