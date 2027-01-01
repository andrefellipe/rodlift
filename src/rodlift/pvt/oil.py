"""Black-oil properties: solution GOR, bubble point, FVF, compressibility, viscosity.

Every correlation is implemented in the units of its original publication and
wrapped so that the public functions take and return SI units:

* pressure in Pa (absolute), temperature in K;
* gas-oil ratios in standard m³ of gas per standard m³ of oil;
* formation volume factors in m³/m³; compressibility in 1/Pa; viscosity in Pa·s.

Oil gravity is given in °API and gas gravity relative to air. All functions accept
scalars or arrays (broadcast together).

References
----------
.. [Standing1947] Standing, M.B. (1947). "A pressure-volume-temperature correlation for
   mixtures of California oils and gases." *Drilling and Production Practice*, API,
   275-287.
.. [Standing1977] Standing, M.B. (1977). *Volumetric and Phase Behavior of Oil Field
   Hydrocarbon Systems*. SPE, Dallas.
.. [Lasater1958] Lasater, J.A. (1958). "Bubble point pressure correlation."
   *Trans. AIME*, 213, 379-381.
.. [VazquezBeggs1980] Vazquez, M. and Beggs, H.D. (1980). "Correlations for fluid
   physical property prediction." *J. Pet. Technol.*, 32(6), 968-970.
.. [Glaso1980] Glasø, Ø. (1980). "Generalized pressure-volume-temperature
   correlations." *J. Pet. Technol.*, 32(5), 785-795.
   Bubble point, Rs and FVF constants as reproduced in [Paternina2017]_ and
   [DiazReina2012]_ (FVF: [Paternina2017]_ and [Ramli]_).
.. [Paternina2017] Paternina Vergara, A.P. and Sierra Pérez, J.D. (2017). Undergraduate
   thesis, Universidad Industrial de Santander, eqs. 29-30, 40-41, 46-47, 61.
.. [DiazReina2012] Díaz Reina, C.A. and Pedraza Velandia, J.J. (2012). *Análisis de
   sensibilidades para correlaciones PVT: aplicación a aceites negros*. Undergraduate
   thesis, Universidad Industrial de Santander, eqs. 3.27-3.28, 3.52-3.53, 3.59.
.. [Ramli] Ramli, N. *Development of Fluid Properties Correlation for Malaysian Crude*.
   Final-year project report, UTP (Malaysia), eqs. 2.17-2.20, 2.30-2.32.
.. [Kartoatmodjo1994] Kartoatmodjo, T. and Schmidt, Z. (1994). "Large data bank
   improves crude physical property correlations." *Oil & Gas J.*, 92(27), 51-55.
   Rs/bubble-point constants as reproduced in [DiazReina2012]_ and [Ramli]_; the
   separator correction in [Paternina2017]_ and the FVF in [Ramli]_ (one reproduction
   each).
.. [Trube1957] Trube, A.S. (1957). "Compressibility of undersaturated hydrocarbon
   reservoir fluids." *Trans. AIME*, 210, 341-344.
.. [Katz1942] Katz, D.L. (1942). "Prediction of the shrinkage of crude oils."
   *Drilling and Production Practice*, API.
.. [Beal1946] Beal, C. (1946). "The viscosity of air, water, natural gas, crude oil and
   its associated gases at oil field temperatures and pressures." *Trans. AIME*, 165,
   94-115.
.. [BeggsRobinson1975] Beggs, H.D. and Robinson, J.R. (1975). "Estimating the viscosity
   of crude oil systems." *J. Pet. Technol.*, 27(9), 1140-1141.
.. [EgbogahNg1990] Egbogah, E.O. and Ng, J.T. (1990). "An improved temperature-viscosity
   correlation for crude oil systems." *J. Pet. Sci. Eng.*, 4(3), 197-200.
   Original not available: constants of the form without pour point as reproduced in
   two independent PVT references; those of the pour-point form in one. McCain (1990,
   *The Properties of Petroleum Fluids*, 2nd ed., Eq. B-53) prints the form without pour
   point with the same constants, and names for it Ng, J.T.H. and Egbogah, E.O. (1983),
   paper 83-34-32 of the Petroleum Society of CIM.
.. [ChewConnally1959] Chew, J. and Connally, C.A. (1959). "A viscosity correlation for
   gas-saturated crude oils." *Trans. AIME*, 216, 23-25.
.. [Puttagunta1992] Puttagunta, V.R., Miadonye, A. and Singh, B. (1992).
   "Viscosity-temperature correlation for prediction of kinematic viscosity of
   conventional petroleum liquids." *Chem. Eng. Res. Des.*, 70(A6), 627-631. Equation
   and constants as reproduced in [MiadonyeDOrsay2014]_ and [Santos2021]_.
.. [MiadonyeDOrsay2014] Miadonye, A. and D'Orsay, L. (2014). "Erratum to: Correlation
   for estimating the effects of temperature on the viscosity of light hydrocarbon
   solvents." *J. Mater. Eng. Perform.*, 23(4). doi:10.1007/s11665-013-0692-y.
.. [Santos2021] Santos, S.M., Maciel, M.R.W. and Fregolente, L.V. (2021). "Kinematic
   viscosity prediction guide: reviewing and evaluating empirical models for diesel
   fractions, and biodiesel-diesel blends according to the temperature and feedstock."
   Research Square preprint, doi:10.21203/rs.3.rs-312015/v1.
.. [ASTMD341] ASTM D341-17. *Standard Practice for Viscosity-Temperature Charts for
   Liquid Petroleum Products*, Appendix X1 (Eq. X1.2). ASTM International.
.. [ASTMD1250] ASTM D1250-80 / API MPMS Chapter 11.1 (1980). *Petroleum Measurement
   Tables*, Volume X (Background, Development and Program Documentation), generalized
   crude oils (Tables 5A/6A). ASTM International / American Petroleum Institute.
.. [API1121] API MPMS Chapter 11.2.1 (1984). *Compressibility Factors for Hydrocarbons:
   0-90° API Gravity Range*, and its metric version 11.2.1M, reprinted in ISO 9770:1989,
   Annex A. The same factor is the scaled compressibility factor of API MPMS Chapter
   11.1-2004, Addendum 1 (2007, Eq. 17) and Addendum 2 (2019, worked examples in C.7
   and Appendix G). American Petroleum Institute, Washington, DC.
.. [Saryazdi2012] Saryazdi, F. (2012). *Density Prediction for Mixtures of Heavy Oil and
   Solvents*. MSc thesis, University of Calgary (Table B-1).
.. [Burgess2018] Burgess, W.A., Bamgbade, B.A. and Gamwo, I.K. (2018). "Experimental and
   predictive PC-SAFT modeling results for density and isothermal compressibility for
   two crude oil samples at elevated temperatures and pressures." *Fuel*, 218, 385-395.
   Accepted manuscript: https://www.osti.gov/biblio/1419429
.. [BrillMukherjee1999] Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in
   Wells*. SPE Monograph Vol. 17, Richardson, TX.
.. [Kouzel1965] Kouzel, B. (1965). "How pressure affects liquid viscosity." *Hydrocarbon
   Processing*, March 1965. Original not available: equation, constants and ranges as
   reproduced in [Fotias2022]_ (Tables 1 and 5).
.. [Fotias2022] Fotias, S.P., Georgakopoulos, A. and Gaganis, V. (2022). "Workflows to
   optimally select undersaturated oil viscosity correlations for reservoir flow
   simulations." *Energies*, 15(24), 9320. https://doi.org/10.3390/en15249320
.. [Motahhari2013] Motahhari, H. (2013). *Development of Viscosity Model for Petroleum
   Industry Applications*. PhD thesis, University of Calgary (Tables E.1 to E.6).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Final, Literal, TypeAlias, overload

import numpy as np

from rodlift import units
from rodlift._data import Input
from rodlift._echo import short
from rodlift._interp import interp1, interp2, loglog_integral
from rodlift._kinds import of_kind
from rodlift._methods import resolve
from rodlift._report import report
from rodlift._typing import ArrayLike, FloatArray, FloatOrArray, as_array, to_output
from rodlift._validate import (
    check_pressure,
    check_temperature,
    number_field,
    require_arguments,
    require_instance,
    require_number,
)
from rodlift.exceptions import (
    ConvergenceWarning,
    CorrelationDomainError,
    CorrelationRangeWarning,
    InvalidInputError,
)

__all__ = [
    "BubblePointMethod",
    "DeadOilViscosityMethod",
    "LiveOilViscosityMethod",
    "OilCompressibilityMethod",
    "OilFVFMethod",
    "Separator",
    "SolutionGORMethod",
    "UndersaturatedViscosityMethod",
    "bubble_point_pressure",
    "dead_oil_compressibility",
    "dead_oil_viscosity",
    "dissolved_gas_sg_katz",
    "live_oil_viscosity",
    "oil_compressibility",
    "saturated_oil_fvf",
    "solution_gor",
    "undersaturated_oil_viscosity",
]

SolutionGORMethod: TypeAlias = Literal[
    "standing", "lasater", "vazquez_beggs", "glaso", "kartoatmodjo_schmidt"
]
"""Correlations available for solution gas-oil ratio and bubble-point pressure."""
BubblePointMethod: TypeAlias = SolutionGORMethod
"""Correlations available for the bubble-point pressure: those of
:data:`SolutionGORMethod`."""
OilFVFMethod: TypeAlias = Literal["standing", "vazquez_beggs", "glaso", "kartoatmodjo_schmidt"]
"""Correlations available for the saturated oil formation volume factor."""
OilCompressibilityMethod: TypeAlias = Literal["trube", "vazquez_beggs"]
"""Correlations available for undersaturated oil compressibility."""
DeadOilViscosityMethod: TypeAlias = Literal[
    "astm_d341",
    "beal",
    "beggs_robinson",
    "egbogah_ng_pour_point",
    "egbogah_ng",
    "glaso",
    "singh",
]
"""Correlations available for dead-oil viscosity."""
LiveOilViscosityMethod: TypeAlias = Literal["chew_connally", "beggs_robinson"]
"""Correlations available for the effect of dissolved gas on oil viscosity."""
UndersaturatedViscosityMethod: TypeAlias = Literal["beal", "vazquez_beggs"]
"""Correlations available for oil viscosity above the bubble point."""


@dataclass(frozen=True, slots=True)
class Separator(Input):
    """Separator conditions at which the gas gravity was measured.

    Used by the Vazquez-Beggs and Kartoatmodjo-Schmidt correlations to normalise the
    gas gravity to a 100 psig separator. The defaults (114.7 psia, 60 °F) make that
    normalisation a no-op. Below 114.7 psia and above 0 °F the factor of Vazquez-Beggs
    lowers the gas gravity, and a separator far below that pressure and hot takes it to
    zero, as at 5.4 kPa and 400 K for an oil of 30 °API: its functions then raise
    :class:`~rodlift.exceptions.CorrelationDomainError`. The factor of
    Kartoatmodjo-Schmidt lowers it below 114.7 psia too, and most for a cold separator:
    one under vacuum and just above 0 °F takes it to zero, as at 19 kPa and 256 K for an
    oil of 30 °API, with the same error.

    Attributes
    ----------
    pressure
        Separator pressure, Pa (absolute).
    temperature
        Separator temperature, K. Must be above 0 °F for Kartoatmodjo-Schmidt.

    Raises
    ------
    InvalidInputError
        If the pressure or the temperature is not a positive, finite number.

    Warns
    -----
    UnitsWarning
        If the pressure is outside 5 kPa to 1 GPa or the temperature outside 200 to
        700 K, as for the state of a fluid: a pressure in psi or bar, or a gauge pressure
        given as an absolute one; a temperature in °C or °F.
    """

    pressure: float = field(default=114.7 * units.PSI, metadata=of_kind("pressure"))
    temperature: float = field(default=units.T_STANDARD, metadata=of_kind("temperature"))

    def __post_init__(self) -> None:
        number_field(self, "pressure", "Separator.pressure", positive=True)
        number_field(self, "temperature", "Separator.temperature", positive=True)
        check_pressure("Separator.pressure", self.pressure)
        check_temperature("Separator.temperature", self.temperature)


_DEFAULT_SEPARATOR: Final = Separator()
_WATER_DENSITY_60F: Final = 999.016
"""Density of pure water at 60 °F, kg/m³."""
_P_ATM_PSI: Final = float(units.pa_to_psi(units.P_STANDARD))
"""Standard (atmospheric) pressure, psia: the bubble point of an oil without gas."""


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _field_pt(pressure: ArrayLike, temperature: ArrayLike) -> tuple[FloatArray, FloatArray]:
    """Convert (Pa, K) to (psia, °F)."""
    p, t = as_array(pressure, "pressure"), as_array(temperature, "temperature")
    return as_array(units.pa_to_psi(p)), as_array(units.k_to_degf(t))


def _sep_field(sep: Separator) -> tuple[float, float]:
    return float(units.pa_to_psi(sep.pressure)), float(units.k_to_degf(sep.temperature))


def _gas_sg_100_vazquez(gas_sg: FloatOrArray, api: FloatOrArray, sep: Separator) -> FloatArray:
    """The gas gravity of Vazquez & Beggs at a separator of 100 psig (114.7 psia).

    The factor is below 1 for a separator below 114.7 psia and above 0 °F, or above
    114.7 psia and below 0 °F, and zero or less for one far from both: the gas gravity
    then has no meaning, and the solution GOR would be negative.
    :class:`~rodlift.exceptions.CorrelationDomainError` there; an API gravity that is NaN
    gives NaN.
    """
    p_sep, t_sep = _sep_field(sep)
    factor = np.asarray(1.0 + 5.912e-5 * api * t_sep * np.log10(p_sep / 114.7))
    if np.any(factor <= 0.0):  # False for NaN
        worst = int(np.nanargmin(factor))
        msg = (
            f"Vazquez-Beggs has no value for a separator at {sep.pressure:.5g} Pa and "
            f"{sep.temperature:.5g} K with an oil of "
            f"{float(np.broadcast_to(api, factor.shape).flat[worst]):.5g} °API: the gas "
            "gravity that it corrects to a separator at 100 psig is not positive (the "
            f"factor 1 + 5.912e-5·API·T·log10(p/114.7), in °F and psia, is "
            f"{float(factor.flat[worst]):.4g})"
        )
        raise CorrelationDomainError(msg)
    return np.asarray(gas_sg * factor, dtype=np.float64)


def _gas_sg_100_kartoatmodjo(gas_sg: FloatOrArray, api: FloatOrArray, sep: Separator) -> FloatArray:
    """The gas gravity of Kartoatmodjo & Schmidt at a separator of 100 psig (114.7 psia).

    The factor is below 1 for a separator below 114.7 psia, and its power of the
    separator's temperature in °F grows without bound as the temperature falls to 0 °F:
    for a separator under vacuum and just above 0 °F the factor is zero or less, and the
    gas gravity has no meaning. :class:`~rodlift.exceptions.CorrelationDomainError`
    there; at 0 °F or below the power has no value, and the separator is refused with
    :class:`~rodlift.exceptions.InvalidInputError`. An API gravity that is NaN gives NaN.
    """
    p_sep, t_sep = _sep_field(sep)
    if t_sep <= 0.0:
        msg = "Kartoatmodjo-Schmidt requires a separator temperature above 0 °F"
        raise InvalidInputError(msg)
    factor = np.asarray(
        1.0 + 0.1595 * np.power(api, 0.4078) * np.power(t_sep, -0.2466) * np.log10(p_sep / 114.7)
    )
    if np.any(factor <= 0.0):  # False for NaN
        worst = int(np.nanargmin(factor))
        msg = (
            f"Kartoatmodjo-Schmidt has no value for a separator at {sep.pressure:.5g} Pa "
            f"and {sep.temperature:.5g} K with an oil of "
            f"{float(np.broadcast_to(api, factor.shape).flat[worst]):.5g} °API: the gas "
            "gravity that it corrects to a separator at 100 psig is not positive (the "
            "factor 1 + 0.1595·API^0.4078·T^-0.2466·log10(p/114.7), in °F and psia, is "
            f"{float(factor.flat[worst]):.4g})"
        )
        raise CorrelationDomainError(msg)
    return np.asarray(gas_sg * factor, dtype=np.float64)


def _unknown(kind: str, method: str) -> InvalidInputError:  # pragma: no cover
    # Unreachable in practice: the public functions check the method name on entry.
    return InvalidInputError(f"unknown {kind} method: {method!r}")


# Lasater (1958): bubble-point pressure factor (p·γg/T) versus gas mole fraction,
# and effective molecular weight of tank oil versus API gravity.
_LASATER_YG: Final = np.array(
    [0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70,
     0.75, 0.80, 0.85]
)  # fmt: skip
_LASATER_PF: Final = np.array(
    [0.17, 0.30, 0.43, 0.58, 0.75, 0.94, 1.19, 1.47, 1.74, 2.10, 2.70, 3.29, 3.80, 4.30,
     4.90, 5.70, 6.70]
)  # fmt: skip
_LASATER_API: Final = np.array([52.114, 44.306, 38.303, 33.107, 28.681, 23.676, 18.860, 14.867])
_LASATER_MO: Final = np.array([151.59, 200.74, 251.42, 303.12, 350.84, 402.01, 452.66, 488.73])


def _lasater_mo(api: FloatOrArray) -> FloatArray:
    return interp1(api, _LASATER_API, _LASATER_MO)


# --------------------------------------------------------------------------- #
# Solution gas-oil ratio
# --------------------------------------------------------------------------- #
def _rs_field(
    method: str,
    p: FloatOrArray,
    t: FloatOrArray,
    api: FloatOrArray,
    sg: FloatOrArray,
    sep: Separator,
) -> FloatArray:
    """Solution GOR in scf/STB from p [psia], t [°F]."""
    if method == "standing":
        # Standing prints the exponent as 1.2048, i.e. 1/0.83 rounded; the exact value
        # keeps this the inverse of the bubble-point equation.
        x = 0.0125 * api - 0.00091 * t
        return np.asarray(sg * np.power((p / 18.2 + 1.4) * np.power(10.0, x), 1.0 / 0.83))
    if method == "lasater":
        sgo = 141.5 / (131.5 + api)
        pf = p * sg / (t + 459.67)
        if np.any(pf > _LASATER_PF[-1]):
            report(
                "Lasater: p·γg/T beyond the end of the chart (6.7, gas mole fraction 0.85); "
                "the solution GOR is held at the chart's last value",
                CorrelationRangeWarning,
            )
        pf = np.clip(pf, 0.0, _LASATER_PF[-1])
        yg = np.where(pf < 0.17, pf / 3.4, interp1(pf, _LASATER_PF, _LASATER_YG))
        return np.asarray(132755.0 * sgo / _lasater_mo(api) * yg / (1.0 - yg))
    if method == "vazquez_beggs":
        sg100 = _gas_sg_100_vazquez(sg, api, sep)
        heavy = api <= 30.0
        c1 = np.where(heavy, 0.0362, 0.0178)
        c2 = np.where(heavy, 1.0937, 1.1870)
        c3 = np.where(heavy, 25.7240, 23.9310)
        return np.asarray(c1 * sg100 * np.power(p, c2) * np.exp(c3 * api / (t + 459.67)))
    if method == "glaso":
        # Exact inverse of Glasø's bubble-point equation (see _pb_field); Glasø's paper
        # prints the rounded form 2.8869 - (14.1811 - 3.3093 log p)^0.5.
        ga, gb, gc = 0.30218, 1.7447, 1.7669
        x = (gb - np.sqrt(gb * gb + 4.0 * ga * (gc - np.log10(p)))) / (2.0 * ga)
        return np.asarray(
            sg
            * np.power(np.power(api, 0.989) / np.power(t, 0.172) * np.power(10.0, x), 1.0 / 0.816)
        )
    if method == "kartoatmodjo_schmidt":
        sg100 = _gas_sg_100_kartoatmodjo(sg, api, sep)
        heavy = api <= 30.0
        a = np.where(heavy, 0.05958, 0.03150)
        b = np.where(heavy, 0.7972, 0.7587)
        c = np.where(heavy, 1.0014, 1.0937)
        d = np.where(heavy, 13.1405, 11.2895)
        return np.asarray(
            a * np.power(sg100, b) * np.power(p, c) * np.power(10.0, d * api / (t + 459.67))
        )
    raise _unknown("solution GOR", method)


@overload
def solution_gor(
    pressure: float,
    temperature: float,
    api: float,
    gas_sg: float,
    *,
    method: SolutionGORMethod = ...,
    separator: Separator = ...,
) -> float: ...
@overload
def solution_gor(
    pressure: ArrayLike,
    temperature: ArrayLike,
    api: ArrayLike,
    gas_sg: ArrayLike,
    *,
    method: SolutionGORMethod = ...,
    separator: Separator = ...,
) -> FloatArray: ...
def solution_gor(
    pressure: ArrayLike,
    temperature: ArrayLike,
    api: ArrayLike,
    gas_sg: ArrayLike,
    *,
    method: SolutionGORMethod = "standing",
    separator: Separator = _DEFAULT_SEPARATOR,
) -> FloatOrArray:
    """Solution gas-oil ratio of saturated oil, m³/m³.

    The value is the gas in solution at ``pressure`` when the oil is saturated (i.e.
    for pressures at or below the bubble point). It is not limited by the producing
    GOR; :class:`rodlift.pvt.BlackOil` applies that limit.

    Parameters
    ----------
    pressure
        Absolute pressure, Pa.
    temperature
        Temperature, K.
    api
        Stock-tank oil gravity, °API.
    gas_sg
        Gas specific gravity (air = 1).
    method
        ``"standing"`` [Standing1947]_, ``"lasater"`` [Lasater1958]_,
        ``"vazquez_beggs"`` [VazquezBeggs1980]_, ``"glaso"`` [Glaso1980]_ or
        ``"kartoatmodjo_schmidt"`` [Kartoatmodjo1994]_.
    separator
        Separator conditions (Vazquez-Beggs and Kartoatmodjo-Schmidt only).

    Returns
    -------
    float or ndarray
        Solution GOR, standard m³ gas per standard m³ oil.

    Raises
    ------
    InvalidInputError
        If ``pressure``, ``temperature``, ``api`` or ``gas_sg`` is not positive and
        finite, if their shapes do not go together, if ``method`` is unknown or
        ``separator`` is not a :class:`Separator`, or, with
        ``method="kartoatmodjo_schmidt"``, if the ``separator`` is at 0 °F (255.37 K) or
        below.
    CorrelationDomainError
        With ``method="vazquez_beggs"`` or ``"kartoatmodjo_schmidt"``, if the gas
        gravity that it corrects to a separator at 100 psig is not positive: at a
        ``separator`` far below 114.7 psia and hot for Vazquez & Beggs, and under vacuum
        and just above 0 °F for Kartoatmodjo & Schmidt.

    Warns
    -----
    UnitsWarning
        If ``pressure`` is outside 5 kPa to 1 GPa, or ``temperature`` outside 200 to
        700 K: a value in other units than Pa and K.

    Examples
    --------
    >>> from rodlift import units
    >>> from rodlift.pvt import oil
    >>> t = units.degf_to_k(180.0)
    >>> round(oil.solution_gor(10e6, t, 30.0, 0.75), 2)
    47.88
    >>> rs = oil.solution_gor([5e6, 10e6], t, 30.0, 0.75, method="vazquez_beggs")
    >>> [round(v, 2) for v in rs.tolist()]
    [21.72, 46.36]
    """
    require_instance("separator", separator, Separator)
    require_arguments(pressure=pressure, temperature=temperature, api=api, gas_sg=gas_sg)
    return _solution_gor(pressure, temperature, api, gas_sg, method=method, separator=separator)


def _solution_gor(
    pressure: ArrayLike,
    temperature: ArrayLike,
    api: ArrayLike,
    gas_sg: ArrayLike,
    *,
    method: SolutionGORMethod = "standing",
    separator: Separator = _DEFAULT_SEPARATOR,
) -> FloatOrArray:
    """:func:`solution_gor` without the checks of its inputs, for the package.

    The functions of the package that evaluate a fluid many times check its state
    once, and call this.
    """
    method = resolve("solution GOR", method, SolutionGORMethod)
    p, t = _field_pt(pressure, temperature)
    rs = _rs_field(method, p, t, as_array(api, "api"), as_array(gas_sg, "gas_sg"), separator)
    return units.scf_per_stb_to_m3_per_m3(rs)


# --------------------------------------------------------------------------- #
# Bubble-point pressure
# --------------------------------------------------------------------------- #
def _pb_field(
    method: str,
    rs: FloatOrArray,
    t: FloatOrArray,
    api: FloatOrArray,
    sg: FloatOrArray,
    sep: Separator,
) -> FloatArray:
    """Bubble-point pressure in psia from Rs [scf/STB], t [°F]."""
    if method == "standing":
        a = 0.00091 * t - 0.0125 * api
        return np.asarray(18.2 * (np.power(rs / sg, 0.83) * np.power(10.0, a) - 1.4))
    if method == "lasater":
        sgo = 141.5 / (131.5 + api)
        yg = rs / (rs + 132755.0 * sgo / _lasater_mo(api))
        if np.any(yg > _LASATER_YG[-1]):
            report(
                "Lasater: gas mole fraction beyond the end of the chart (0.85); the bubble "
                "point is held at the chart's last value and the solution GOR below it "
                "does not reach the producing GOR",
                CorrelationRangeWarning,
            )
        yg = np.clip(yg, 0.0, _LASATER_YG[-1])
        pf = np.where(yg < 0.05, 3.4 * yg, interp1(yg, _LASATER_YG, _LASATER_PF))
        return np.asarray(pf * (t + 459.67) / sg)
    if method == "vazquez_beggs":
        sg100 = _gas_sg_100_vazquez(sg, api, sep)
        heavy = api <= 30.0
        c1 = np.where(heavy, 0.0362, 0.0178)
        c2 = np.where(heavy, 1.0937, 1.1870)
        c3 = np.where(heavy, 25.7240, 23.9310)
        return np.asarray(np.power(rs / (c1 * sg100 * np.exp(c3 * api / (t + 459.67))), 1.0 / c2))
    if method == "glaso":
        pb_star = np.power(rs / sg, 0.816) * np.power(t, 0.172) / np.power(api, 0.989)
        lg = np.log10(pb_star)
        return np.asarray(np.power(10.0, 1.7669 + 1.7447 * lg - 0.30218 * (lg * lg)))
    if method == "kartoatmodjo_schmidt":
        sg100 = _gas_sg_100_kartoatmodjo(sg, api, sep)
        heavy = api <= 30.0
        a = np.where(heavy, 0.05958, 0.03150)
        b = np.where(heavy, 0.7972, 0.7587)
        c = np.where(heavy, 1.0014, 1.0937)
        d = np.where(heavy, 13.1405, 11.2895)
        return np.asarray(
            np.power(
                rs / (a * np.power(sg100, b) * np.power(10.0, d * api / (t + 459.67))), 1.0 / c
            )
        )
    raise _unknown("bubble-point", method)


@overload
def bubble_point_pressure(
    rs: float,
    temperature: float,
    api: float,
    gas_sg: float,
    *,
    method: BubblePointMethod = ...,
    separator: Separator = ...,
) -> float: ...
@overload
def bubble_point_pressure(
    rs: ArrayLike,
    temperature: ArrayLike,
    api: ArrayLike,
    gas_sg: ArrayLike,
    *,
    method: BubblePointMethod = ...,
    separator: Separator = ...,
) -> FloatArray: ...
def bubble_point_pressure(
    rs: ArrayLike,
    temperature: ArrayLike,
    api: ArrayLike,
    gas_sg: ArrayLike,
    *,
    method: BubblePointMethod = "standing",
    separator: Separator = _DEFAULT_SEPARATOR,
) -> FloatOrArray:
    """Bubble-point pressure for a given solution GOR, Pa (absolute).

    Each method is the exact inverse of the corresponding :func:`solution_gor`
    correlation down to standard pressure, 14.696 psia, where an oil without gas has its
    bubble point. Where the equation gives less the result is that pressure: Standing's
    turns negative for an oil with a few scf/STB of gas.

    Parameters
    ----------
    rs
        Solution (or producing) gas-oil ratio, m³/m³.
    temperature
        Temperature, K.
    api
        Stock-tank oil gravity, °API.
    gas_sg
        Gas specific gravity (air = 1).
    method
        See :func:`solution_gor`.
    separator
        Separator conditions (Vazquez-Beggs and Kartoatmodjo-Schmidt only).

    Returns
    -------
    float or ndarray
        Bubble-point pressure, Pa (absolute); standard pressure where ``rs`` is zero.

    Raises
    ------
    InvalidInputError
        If ``rs`` is negative, if ``temperature``, ``api`` or ``gas_sg`` is not positive,
        if one of them is infinite, if their shapes do not go together, if ``method`` is
        unknown or ``separator`` is not a :class:`Separator`, or, with
        ``method="kartoatmodjo_schmidt"``, if the ``separator`` is at 0 °F (255.37 K) or
        below.
    CorrelationDomainError
        With ``method="vazquez_beggs"`` or ``"kartoatmodjo_schmidt"``, if the gas
        gravity that it corrects to a separator at 100 psig is not positive: at a
        ``separator`` far below 114.7 psia and hot for Vazquez & Beggs, and under vacuum
        and just above 0 °F for Kartoatmodjo & Schmidt.

    Warns
    -----
    UnitsWarning
        If ``temperature`` is outside 200 to 700 K, as one in °C or °F would be.

    Examples
    --------
    >>> from rodlift import units
    >>> from rodlift.pvt import oil
    >>> rs = units.scf_per_stb_to_m3_per_m3(500.0)
    >>> pb = oil.bubble_point_pressure(rs, units.degf_to_k(180.0), 30.0, 0.75)
    >>> round(pb / 1e6, 3)
    16.855
    """
    require_instance("separator", separator, Separator)
    require_arguments(rs=rs, temperature=temperature, api=api, gas_sg=gas_sg)
    with np.errstate(divide="ignore"):  # Glasø's has the logarithm of Rs, which may be zero
        pb = _bubble_point_pressure(
            rs, temperature, api, gas_sg, method=method, separator=separator
        )
    return to_output(np.maximum(as_array(pb), units.P_STANDARD))


def _bubble_point_pressure(
    rs: ArrayLike,
    temperature: ArrayLike,
    api: ArrayLike,
    gas_sg: ArrayLike,
    *,
    method: BubblePointMethod = "standing",
    separator: Separator = _DEFAULT_SEPARATOR,
) -> FloatOrArray:
    """:func:`bubble_point_pressure` without the checks of its inputs, for the package.

    The functions of the package that evaluate a fluid many times check its state
    once, and call this.
    """
    method = resolve("bubble-point", method, BubblePointMethod)
    rs_f = as_array(units.m3_per_m3_to_scf_per_stb(as_array(rs, "rs")))
    t = as_array(units.k_to_degf(as_array(temperature, "temperature")))
    pb = _pb_field(method, rs_f, t, as_array(api, "api"), as_array(gas_sg, "gas_sg"), separator)
    return units.psi_to_pa(pb)


# --------------------------------------------------------------------------- #
# Saturated oil formation volume factor
# --------------------------------------------------------------------------- #
def _bo_field(
    method: str,
    rs: FloatOrArray,
    t: FloatOrArray,
    api: FloatOrArray,
    sg: FloatOrArray,
    sep: Separator,
) -> FloatArray:
    sgo = 141.5 / (131.5 + api)
    if method == "standing":
        f = rs * np.sqrt(sg / sgo) + 1.25 * t
        bo = 0.972 + 0.000147 * np.power(f, 1.175)
    elif method == "vazquez_beggs":
        sg100 = _gas_sg_100_vazquez(sg, api, sep)
        d = (t - 60.0) * (api / sg100)
        heavy = api <= 30.0
        c1 = np.where(heavy, 4.677e-4, 4.670e-4)
        c2 = np.where(heavy, 1.751e-5, 1.100e-5)
        c3 = np.where(heavy, -1.811e-8, 1.337e-9)
        bo = 1.0 + c1 * rs + c2 * d + c3 * rs * d
    elif method == "glaso":
        y = rs * np.power(sg / sgo, 0.526) + 0.968 * t
        yl = np.log10(y)
        bo = 1.0 + np.power(10.0, -6.58511 + 2.91329 * yl - 0.27683 * (yl * yl))
    elif method == "kartoatmodjo_schmidt":
        sg100 = _gas_sg_100_kartoatmodjo(sg, api, sep)
        f = np.power(rs, 0.755) * np.power(sg100, 0.25) * np.power(sgo, -1.5) + 0.45 * t
        bo = 0.98496 + 0.0001 * np.power(f, 1.5)
    else:
        raise _unknown("oil FVF", method)
    return np.asarray(np.maximum(bo, 1.0))


@overload
def saturated_oil_fvf(
    rs: float,
    temperature: float,
    api: float,
    gas_sg: float,
    *,
    method: OilFVFMethod = ...,
    separator: Separator = ...,
) -> float: ...
@overload
def saturated_oil_fvf(
    rs: ArrayLike,
    temperature: ArrayLike,
    api: ArrayLike,
    gas_sg: ArrayLike,
    *,
    method: OilFVFMethod = ...,
    separator: Separator = ...,
) -> FloatArray: ...
def saturated_oil_fvf(
    rs: ArrayLike,
    temperature: ArrayLike,
    api: ArrayLike,
    gas_sg: ArrayLike,
    *,
    method: OilFVFMethod = "standing",
    separator: Separator = _DEFAULT_SEPARATOR,
) -> FloatOrArray:
    """Formation volume factor of saturated oil, m³/m³.

    Results are floored at 1.0 (oil cannot shrink below stock-tank volume).

    Parameters
    ----------
    rs
        Solution gas-oil ratio, m³/m³.
    temperature
        Temperature, K.
    api
        Stock-tank oil gravity, °API.
    gas_sg
        Gas specific gravity (air = 1).
    method
        ``"standing"`` (form given by [BrillMukherjee1999]_), ``"vazquez_beggs"``
        [VazquezBeggs1980]_, ``"glaso"`` [Glaso1980]_ or ``"kartoatmodjo_schmidt"``
        [Kartoatmodjo1994]_.
    separator
        Separator conditions (Vazquez-Beggs and Kartoatmodjo-Schmidt only).

    Returns
    -------
    float or ndarray
        Oil formation volume factor, m³ at ``temperature`` and the saturation pressure
        per standard m³ of stock-tank oil.

    Raises
    ------
    InvalidInputError
        If ``rs`` is negative, if ``temperature``, ``api`` or ``gas_sg`` is not positive,
        if one of them is infinite, if their shapes do not go together, if ``method`` is
        unknown or ``separator`` is not a :class:`Separator`, or, with
        ``method="kartoatmodjo_schmidt"``, if the ``separator`` is at 0 °F (255.37 K) or
        below.
    CorrelationDomainError
        With ``method="vazquez_beggs"`` or ``"kartoatmodjo_schmidt"``, if the gas
        gravity that it corrects to a separator at 100 psig is not positive: at a
        ``separator`` far below 114.7 psia and hot for Vazquez & Beggs, and under vacuum
        and just above 0 °F for Kartoatmodjo & Schmidt.

    Warns
    -----
    UnitsWarning
        If ``temperature`` is outside 200 to 700 K, as one in °C or °F would be.

    Examples
    --------
    >>> from rodlift import units
    >>> from rodlift.pvt import oil
    >>> rs = units.scf_per_stb_to_m3_per_m3(500.0)
    >>> round(oil.saturated_oil_fvf(rs, units.degf_to_k(180.0), 30.0, 0.75), 3)
    1.289
    """
    require_instance("separator", separator, Separator)
    require_arguments(rs=rs, temperature=temperature, api=api, gas_sg=gas_sg)
    return _saturated_oil_fvf(rs, temperature, api, gas_sg, method=method, separator=separator)


def _saturated_oil_fvf(
    rs: ArrayLike,
    temperature: ArrayLike,
    api: ArrayLike,
    gas_sg: ArrayLike,
    *,
    method: OilFVFMethod = "standing",
    separator: Separator = _DEFAULT_SEPARATOR,
) -> FloatOrArray:
    """:func:`saturated_oil_fvf` without the checks of its inputs, for the package.

    The functions of the package that evaluate a fluid many times check its state
    once, and call this.
    """
    method = resolve("oil FVF", method, OilFVFMethod)
    rs_f = as_array(units.m3_per_m3_to_scf_per_stb(as_array(rs, "rs")))
    t = as_array(units.k_to_degf(as_array(temperature, "temperature")))
    return to_output(
        _bo_field(method, rs_f, t, as_array(api, "api"), as_array(gas_sg, "gas_sg"), separator)
    )


# --------------------------------------------------------------------------- #
# Undersaturated oil compressibility
# --------------------------------------------------------------------------- #
_VB_LOWEST_PRESSURE: Final = 126.0 + 14.696
"""Lowest pressure of the data of Vazquez and Beggs, psia (126 psig).

Of their compressibility as two secondary sources reproduce it, 141 to 9,515 psia, and of
their viscosity above the bubble point ([BrillMukherjee1999]_, Sec. B.3.5.3, p. 111). The
paper's own table was not obtained.
"""
# Trube (1957) Fig. 3: pseudo-critical temperature [°R] and pressure [psia] of
# undersaturated oil vs its specific gravity at 60 °F (digitised from the paper).
_TRUBE_SG: Final = np.array(
    [
        0.61,
        0.62,
        0.63,
        0.64,
        0.65,
        0.66,
        0.67,
        0.68,
        0.69,
        0.70,
        0.71,
        0.72,
        0.73,
        0.74,
        0.75,
        0.76,
        0.77,
        0.78,
        0.79,
        0.80,
        0.81,
        0.82,
        0.83,
        0.84,
        0.85,
        0.86,
        0.87,
        0.88,
        0.89,
    ]
)
_TRUBE_TPC: Final = np.array(
    [
        752.2,
        759.8,
        766.1,
        771.7,
        777.2,
        782.7,
        788.7,
        795.2,
        802.3,
        810.2,
        818.7,
        828,
        837.8,
        848.1,
        859,
        870.4,
        882.3,
        894.8,
        908.2,
        922.7,
        938.9,
        957.5,
        979.2,
        1005.3,
        1037.3,
        1077.3,
        1128.1,
        1193.2,
        1277.9,
    ]
)
_TRUBE_PPC: Final = np.array(
    [
        549.9,
        547.3,
        544.5,
        541.5,
        538.2,
        534.6,
        530.5,
        526.1,
        521.3,
        516,
        510.3,
        504.2,
        497.6,
        490.5,
        482.9,
        474.6,
        465.6,
        455.9,
        445.2,
        433.4,
        420.4,
        406,
        389.7,
        371.5,
        351,
        327.7,
        301.2,
        271.2,
        236.9,
    ]
)
# Trube (1957) Fig. 2: Tpc [°R] = slope·log10(p_b,60) + intercept for each specific gravity
# at 60 °F; lines straight to < 1 °R over the printed bubble-point range [psia].
_TRUBE2_SG: Final = np.array(
    [
        0.66,
        0.68,
        0.70,
        0.72,
        0.74,
        0.76,
        0.78,
        0.80,
        0.82,
        0.84,
        0.86,
    ]
)
_TRUBE2_SLOPE: Final = np.array(
    [
        -269.01,
        -258.39,
        -243.55,
        -221.56,
        -206.22,
        -180.94,
        -157.21,
        -134.15,
        -116.83,
        -103.64,
        -88.82,
    ]
)
_TRUBE2_INTERCEPT: Final = np.array(
    [
        1608.01,
        1596.56,
        1572.59,
        1522.25,
        1489.74,
        1428.11,
        1371.47,
        1317.9,
        1286.6,
        1272.94,
        1261.22,
    ]
)
_TRUBE2_PB_MIN: Final = np.array(
    [
        878,
        728,
        728,
        665,
        625,
        587,
        547,
        414,
        372,
        253,
        168,
    ]
)
_TRUBE2_PB_MAX: Final = np.array(
    [
        3303,
        4169,
        4854,
        4360,
        3881,
        3916,
        3951,
        2940,
        2459,
        2074,
        1600,
    ]
)
# Trube (1957) Fig. 1: log10 of the pseudo-reduced compressibility on a (Tr, log10 pr)
# grid. The nine lines of the figure were traced on the paper's chart and read at 15
# pseudo-reduced pressures from 1, where the chart starts, to 40, where its lines end:
# within about 2 % of the printed lines, and within 1 % of them between two nodes. The
# lines for Tr of 0.95 and more leave the chart through its top (cr = 0.1) at pr = 1.5,
# 2.6 and 3.1; the nodes above it continue each line straight on the log-log axes. The
# line for Tr = 0.50 is level from pr = 1 to 1.25 within the reading (-2.455 at both):
# its first node is one unit higher, so that every line falls with the pressure.
_TRUBE_TR: Final = np.array([1.1, 1.0, 0.95, 0.90, 0.80, 0.70, 0.60, 0.50, 0.40])
_TRUBE_LOGPR: Final = np.log10(
    [1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0, 15.0, 20.0, 40.0]
)
_TRUBE_LOGCR: Final = np.array(
    [
        [-0.064, -0.187, -0.776, -1.344, -1.652, -1.857, -2.169, -2.454, -2.738],  # pr = 1
        [-0.251, -0.376, -0.904, -1.355, -1.658, -1.870, -2.181, -2.455, -2.745],  # pr = 1.25
        [-0.403, -0.529, -1.011, -1.374, -1.674, -1.894, -2.197, -2.464, -2.755],  # pr = 1.5
        [-0.644, -0.772, -1.175, -1.429, -1.717, -1.944, -2.230, -2.489, -2.783],  # pr = 2
        [-0.830, -0.960, -1.303, -1.488, -1.763, -1.993, -2.262, -2.514, -2.807],  # pr = 2.5
        [-0.983, -1.115, -1.407, -1.550, -1.811, -2.037, -2.293, -2.538, -2.828],  # pr = 3
        [-1.222, -1.349, -1.563, -1.667, -1.902, -2.115, -2.344, -2.582, -2.863],  # pr = 4
        [-1.381, -1.515, -1.678, -1.769, -1.984, -2.191, -2.403, -2.623, -2.893],  # pr = 5
        [-1.499, -1.640, -1.772, -1.856, -2.056, -2.265, -2.466, -2.663, -2.920],  # pr = 6
        [-1.655, -1.810, -1.911, -1.993, -2.184, -2.388, -2.572, -2.743, -2.969],  # pr = 8
        [-1.768, -1.926, -2.020, -2.096, -2.288, -2.488, -2.671, -2.817, -3.012],  # pr = 10
        [-1.860, -2.015, -2.104, -2.184, -2.370, -2.568, -2.752, -2.886, -3.052],  # pr = 12
        [-1.975, -2.121, -2.211, -2.291, -2.472, -2.666, -2.850, -2.979, -3.110],  # pr = 15
        [-2.117, -2.259, -2.346, -2.423, -2.600, -2.791, -2.974, -3.104, -3.204],  # pr = 20
        [-2.466, -2.590, -2.675, -2.748, -2.915, -3.095, -3.279, -3.408, -3.503],  # pr = 40
    ]
).T  # shape (len(_TRUBE_TR), len(_TRUBE_LOGPR))


def _trube_tpc(
    sg60: FloatArray,
    pb60: FloatArray,
) -> FloatArray:
    """Pseudo-critical temperature [°R] from Trube's Fig. 2.

    Uses gravity and bubble point at 60 °F, interpolated linearly in gravity between the
    printed lines; Fig. 3 (gravity only) outside the gravity range of Fig. 2 or without
    a bubble point.
    """
    sg60, pb60 = np.broadcast_arrays(as_array(sg60), as_array(pb60))
    fig3 = interp1(sg60, _TRUBE_SG, _TRUBE_TPC)
    inside = (sg60 >= _TRUBE2_SG[0]) & (sg60 <= _TRUBE2_SG[-1]) & (pb60 > 0.0)
    i = np.clip(((sg60 - _TRUBE2_SG[0]) / 0.02).astype(int), 0, len(_TRUBE2_SG) - 2)
    x = np.log10(np.where(pb60 > 0.0, pb60, 1.0))
    t_lo = _TRUBE2_SLOPE[i] * x + _TRUBE2_INTERCEPT[i]
    t_hi = _TRUBE2_SLOPE[i + 1] * x + _TRUBE2_INTERCEPT[i + 1]
    w = (sg60 - _TRUBE2_SG[i]) / (_TRUBE2_SG[i + 1] - _TRUBE2_SG[i])
    outside_lines = inside & (
        (pb60 < np.minimum(_TRUBE2_PB_MIN[i], _TRUBE2_PB_MIN[i + 1]))
        | (pb60 > np.maximum(_TRUBE2_PB_MAX[i], _TRUBE2_PB_MAX[i + 1]))
    )
    if np.any(outside_lines):
        report(
            "bubble-point pressure outside Trube's Fig. 2; the lines are extrapolated",
            CorrelationRangeWarning,
        )
    return np.asarray(np.where(inside, t_lo + w * (t_hi - t_lo), fig3))


def _trube_state(
    t: FloatArray,
    api: FloatArray,
    sg: FloatArray,
    rs: FloatArray,
) -> tuple[FloatArray, FloatArray]:
    """Reduced temperature and pseudo-critical pressure (psia) of Trube's charts.

    ``t`` in °F, ``rs`` in scf/STB. Neither depends on the pressure: the compressibility
    of the undersaturated oil at any pressure ``p`` is ``cr(tr, p/ppc)/ppc``, with ``cr``
    read from Trube's Fig. 1.
    """
    sgo = 141.5 / (131.5 + api)
    # Apparent liquid density of the dissolved gas (Katz), lbm/ft³.
    slope = 94.75 - 33.93 * np.log10(api)
    rho_app = 38.52 * np.power(10.0, -0.00326 * api) + slope * np.log10(sg)
    m_gas = 0.0764 * sg * rs
    m_oil = 350.3 * sgo
    sg60 = (m_gas + m_oil) / (5.615 + m_gas / rho_app) / 62.4
    tpc = _trube_tpc(
        sg60,
        _pb_field("standing", rs, np.full_like(sg60, 60.0), api, sg, _DEFAULT_SEPARATOR),
    )
    ppc = interp1(tpc, _TRUBE_TPC, _TRUBE_PPC)
    bad = ~(ppc > 0.0)
    if np.any(bad):
        # Far beyond the chart (heavy, gas-poor oils) the extrapolated pseudo-critical
        # pressure turns negative: use the chart's end instead.
        report(
            "Trube: pseudo-critical properties far outside the chart; clamped to its end",
            CorrelationRangeWarning,
        )
        tpc = np.where(bad, np.clip(tpc, np.min(_TRUBE_TPC), np.max(_TRUBE_TPC)), tpc)
        ppc = interp1(tpc, _TRUBE_TPC, _TRUBE_PPC)
    return np.asarray((t + 459.67) / tpc), np.asarray(ppc)


def _compression_field(
    p: FloatArray,
    t: FloatArray,
    api: FloatArray,
    sg: FloatArray,
    rs: FloatArray,
    p_ref: FloatArray | None,
    *,
    floor: FloatArray | float = 0.0,
    method: OilCompressibilityMethod,
    separator: Separator,
) -> tuple[FloatArray, FloatArray, FloatArray]:
    """Oil compressibility at ``p`` (1/psi, as fitted) and its integral from ``p_ref``.

    Field units: ``p`` and ``p_ref`` in psia, ``t`` in °F, ``rs`` in scf/STB. The
    integral is that of the compressibility not taken below ``floor`` (1/psi, not
    negative), ``max(co, floor)``, and runs from ``p_ref`` to ``max(p, p_ref)``
    (dimensionless; zero without ``p_ref``). Both methods give it exactly.
    Vazquez-Beggs' ``co = A/p`` meets the floor at the pressure ``A/floor``: it
    integrates to ``max(A, 0) ln(u/p_ref) + floor (p − u)``, with ``u`` that pressure
    kept between ``p_ref`` and ``p``. Trube's chart, linear on log-log axes between its
    lines, is integrated cell by cell (:func:`rodlift._interp.loglog_integral`). The
    third value is the lowest pressure of the correlation, psia: that of Vazquez and
    Beggs' data, and the pseudo-critical pressure for Trube, whose chart starts at a
    pseudo-reduced pressure of 1.
    """
    if method == "trube":
        tr, ppc = _trube_state(t, api, sg, rs)
        cr = np.power(10.0, interp2(tr, np.log10(p / ppc), _TRUBE_TR, _TRUBE_LOGPR, _TRUBE_LOGCR))
        co = np.asarray(cr / ppc)
        if p_ref is None:
            return co, np.zeros(co.shape), ppc
        # co dp = cr dpr along the isotherm: ppc and tr do not depend on the pressure.
        top = np.maximum(p, p_ref)
        integral = loglog_integral(
            tr, p_ref / ppc, top / ppc, _TRUBE_TR, _TRUBE_LOGPR, _TRUBE_LOGCR,
            floor=floor * ppc,
        )  # fmt: skip
        return co, integral, ppc
    if method == "vazquez_beggs":
        sg100 = _gas_sg_100_vazquez(sg, api, separator)
        a = -1433.0 + 5.0 * rs + 17.2 * t - 1180.0 * sg100 + 12.61 * api  # 1e5 co p
        co = np.asarray(a / (p * 1.0e5))
        lowest = np.full(co.shape, _VB_LOWEST_PRESSURE)
        # The fit turns negative for heavy, cool, gas-poor oils (outside its data). The
        # published value is returned; BlackOil and the pump model do not take it below
        # the compressibility of the gas-free oil.
        if np.any(co < 0.0):
            report(
                "Vazquez-Beggs oil compressibility is negative here (heavy, cool, gas-poor "
                "oil outside the correlation's data); BlackOil does not take it below that "
                "of the gas-free oil",
                CorrelationRangeWarning,
            )
        if p_ref is None:
            return co, np.zeros(co.shape), lowest
        top = np.maximum(p, p_ref)
        a_pos = np.maximum(a, 0.0) / 1.0e5
        low = as_array(floor)
        # Pressure at which A/p has fallen to the floor (never, without a floor).
        meets = np.where(low > 0.0, a_pos / np.where(low > 0.0, low, 1.0), np.inf)
        u = np.clip(meets, p_ref, top)
        integral = a_pos * np.log(u / p_ref) + low * (top - u)
        return co, np.asarray(integral), lowest
    raise _unknown("oil compressibility", method)


def _undersaturated_compression(
    pressure: ArrayLike,
    reference: ArrayLike,
    bubble_point: ArrayLike,
    temperature: ArrayLike,
    api: ArrayLike,
    gas_sg: ArrayLike,
    rs: ArrayLike,
    *,
    method: OilCompressibilityMethod,
    separator: Separator,
) -> tuple[FloatArray, FloatArray]:
    """Compressibility of an undersaturated oil and its integral from ``reference``.

    The volume of an undersaturated oil follows from its compressibility, the tangent
    value ``co = −(1/V) dV/dp`` at constant temperature ([Trube1957]_, Eq. 1): from a
    ``reference`` pressure (the bubble point) to ``pressure``,
    ``Bo = Bo(reference) · exp(−∫ co dp)``.

    The compressibility is that of the correlation (:func:`oil_compressibility`), not
    taken below that of the gas-free oil ``c_dead``
    (:func:`dead_oil_compressibility`), for an oil whose ``bubble_point`` is at or above
    the lowest pressure ``p_low`` of the correlation (see :func:`_compression_field`),
    and ``c_dead`` for an oil whose bubble point is atmospheric pressure. In between,
    the two are joined linearly in the bubble point,
    ``co = (1 − w) c_dead + w max(c, c_dead)`` with
    ``w = (p_b − p_atm)/(p_low − p_atm)``: the correlations were fitted to oils with gas,
    at pressures above ``p_low``, and their ``A/p``-like rise at low pressure would
    compress an oil with little gas several times as much as a dead oil. ``w`` does not
    depend on the pressure, so the integral is that of each law, weighted.

    The floor is there because gas in solution makes an oil more compressible, not
    less, while the correlations fall below the gas-free oil outside their data:
    Vazquez and Beggs' turns negative for a cool heavy oil with little gas, and both
    fall about as ``1/p`` with pressure (see :meth:`rodlift.pvt.BlackOil.properties`).

    Returns
    -------
    tuple of ndarray
        The compressibility at ``pressure``, 1/Pa, and its integral from ``reference``
        to ``max(pressure, reference)``, dimensionless (0 at and below ``reference``).
    """
    p, t = _field_pt(pressure, temperature)
    p_ref = as_array(units.pa_to_psi(reference))
    pb = as_array(units.pa_to_psi(bubble_point))
    api_a = as_array(api)
    rs_f = as_array(units.m3_per_m3_to_scf_per_stb(rs))
    dead = as_array(_dead_oil_compressibility_field(t, api_a))
    shape = np.broadcast_shapes(p.shape, t.shape, p_ref.shape, pb.shape, api_a.shape, rs_f.shape)
    co = np.broadcast_to(dead, shape).copy()
    integral = np.broadcast_to(dead * (np.maximum(p, p_ref) - p_ref), shape).copy()
    # The correlation only where it counts: a gas-free oil is not evaluated with it.
    live = np.broadcast_to(pb > _P_ATM_PSI, shape)
    if np.any(live):
        args = (p, t, api_a, as_array(gas_sg), rs_f, p_ref, pb)
        p_l, t_l, api_l, sg_l, rs_l, ref_l, pb_l = (np.broadcast_to(a, shape)[live] for a in args)
        dead_l = co[live]
        c_l, i_l, low_l = _compression_field(
            p_l, t_l, api_l, sg_l, rs_l, ref_l, floor=dead_l, method=method,
            separator=separator, )  # fmt: skip
        # low_l is well above atmospheric pressure (Trube's pseudo-critical pressures are
        # above 200 psia).
        w_l = np.clip((pb_l - _P_ATM_PSI) / (low_l - _P_ATM_PSI), 0.0, 1.0)
        co[live] = (1.0 - w_l) * dead_l + w_l * np.maximum(c_l, dead_l)
        integral[live] = (1.0 - w_l) * integral[live] + w_l * i_l
    return as_array(units.per_psi_to_per_pa(co)), integral


@overload
def oil_compressibility(
    pressure: float,
    temperature: float,
    api: float,
    gas_sg: float,
    rs: float,
    *,
    method: OilCompressibilityMethod = ...,
    separator: Separator = ...,
) -> float: ...
@overload
def oil_compressibility(
    pressure: ArrayLike,
    temperature: ArrayLike,
    api: ArrayLike,
    gas_sg: ArrayLike,
    rs: ArrayLike,
    *,
    method: OilCompressibilityMethod = ...,
    separator: Separator = ...,
) -> FloatArray: ...
def oil_compressibility(
    pressure: ArrayLike,
    temperature: ArrayLike,
    api: ArrayLike,
    gas_sg: ArrayLike,
    rs: ArrayLike,
    *,
    method: OilCompressibilityMethod = "vazquez_beggs",
    separator: Separator = _DEFAULT_SEPARATOR,
) -> FloatOrArray:
    """Isothermal compressibility of undersaturated oil, 1/Pa.

    Parameters
    ----------
    pressure
        Absolute pressure (above the bubble point), Pa.
    temperature
        Temperature, K.
    api
        Stock-tank oil gravity, °API.
    gas_sg
        Gas specific gravity (air = 1).
    rs
        Solution gas-oil ratio of the undersaturated oil (equal to the GOR at the
        bubble point), m³/m³.
    method
        ``"trube"`` [Trube1957]_ (chart, with the Katz apparent gas density
        [Katz1942]_) or ``"vazquez_beggs"`` [VazquezBeggs1980]_.
    separator
        Separator conditions (Vazquez-Beggs only).

    Returns
    -------
    float or ndarray
        Oil compressibility at the given pressure, 1/Pa: the tangent value
        ``−(1/V) dV/dp`` at constant temperature, as the correlation gives it.
        :class:`~rodlift.pvt.BlackOil` integrates it above the bubble point, does not
        take it below :func:`dead_oil_compressibility` and joins it to that value for an
        oil with little gas (see :meth:`~rodlift.pvt.BlackOil.properties`). The
        Vazquez-Beggs value can be negative outside the range of its data (a warning is
        issued).

    Raises
    ------
    InvalidInputError
        If ``pressure``, ``temperature``, ``api`` or ``gas_sg`` is not positive, if
        ``rs`` is negative, if one of them is infinite, if their shapes do not go
        together, if ``method`` is unknown, or if ``separator`` is not a
        :class:`Separator`.
    CorrelationDomainError
        With ``method="vazquez_beggs"``, if the gas gravity that it corrects to a
        separator at 100 psig is not positive, as at a ``separator`` far below
        114.7 psia and hot.

    Warns
    -----
    CorrelationRangeWarning
        Vazquez-Beggs when the result is negative; Trube when the inputs fall outside
        the charts.
    UnitsWarning
        If ``pressure`` is outside 5 kPa to 1 GPa, or ``temperature`` outside 200 to
        700 K: a value in other units than Pa and K.

    Notes
    -----
    Trube's Fig. 1 is held as a table of its nine lines (pseudo-reduced temperatures of
    0.40 to 1.10), traced on the paper's chart and read at 15 pseudo-reduced pressures
    from 1 to 40, where the chart starts and ends. It is read linearly on the chart's
    log-log axes, between its lines and beyond them. The lines for a pseudo-reduced
    temperature of 0.95 and more leave the chart through its top, at a pseudo-reduced
    compressibility of 0.1, and are continued straight above it.

    The two examples of the paper compare the method with five measured
    compressibilities: Trube's own values are 12 % above to 10 % below them, and those
    of this function 19 % above to 9 % below.
    """
    require_instance("separator", separator, Separator)
    require_arguments(pressure=pressure, temperature=temperature, api=api, gas_sg=gas_sg, rs=rs)
    return _oil_compressibility(
        pressure, temperature, api, gas_sg, rs, method=method, separator=separator
    )


def _oil_compressibility(
    pressure: ArrayLike,
    temperature: ArrayLike,
    api: ArrayLike,
    gas_sg: ArrayLike,
    rs: ArrayLike,
    *,
    method: OilCompressibilityMethod = "vazquez_beggs",
    separator: Separator = _DEFAULT_SEPARATOR,
) -> FloatOrArray:
    """:func:`oil_compressibility` without the checks of its inputs, for the package.

    The functions of the package that evaluate a fluid many times check its state
    once, and call this.
    """
    method = resolve("oil compressibility", method, OilCompressibilityMethod)
    p, t = _field_pt(pressure, temperature)
    co, _, _ = _compression_field(
        p,
        t,
        as_array(api, "api"),
        as_array(gas_sg, "gas_sg"),
        as_array(units.m3_per_m3_to_scf_per_stb(as_array(rs, "rs"))),
        None,
        method=method,
        separator=separator,
    )
    return units.per_psi_to_per_pa(co)


def _dead_oil_compressibility_field(t: FloatOrArray, api: FloatOrArray) -> FloatArray:
    """Compressibility of gas-free crude oil, 1/psi, at ``t`` in °F (see the public one)."""
    rho60 = 141.5 / (131.5 + api) * _WATER_DENSITY_60F
    f = np.exp(-1.9947 + 0.00013427 * t + (793920.0 + 2326.0 * t) / (rho60 * rho60))
    return np.asarray(f * 1.0e-5)


@overload
def dead_oil_compressibility(temperature: float, api: float) -> float: ...
@overload
def dead_oil_compressibility(temperature: ArrayLike, api: ArrayLike) -> FloatArray: ...
def dead_oil_compressibility(temperature: ArrayLike, api: ArrayLike) -> FloatOrArray:
    """Isothermal compressibility of gas-free (dead) crude oil, 1/Pa.

    The compressibility factor of hydrocarbon liquids of API MPMS Chapter 11.2.1
    [API1121]_,

    ``F = exp[−1.9947 + 0.00013427 t + (793920 + 2326 t)/ρ₆₀²]``,

    with ``t`` in °F and ``ρ₆₀`` the density of the oil at 60 °F in kg/m³; the
    compressibility is ``F`` 10⁻⁵ per psi. Its data are seven stabilized crude oils
    (825 to 891 kg/m³ at 15 °C, 4 to 77 °C, up to 3.5 MPa), five gasolines and seven
    gas oils: 681 to 934 kg/m³, 0 to 150 °C and up to 4.9 MPa in all. The standard
    covers 638 to 1,074 kg/m³, −30 to 90 °C and up to 10.3 MPa, with an uncertainty of
    ±6.5 % (95 %) within its data. The standard corrects a volume from the equilibrium
    pressure ``p_e`` (the bubble point, or atmospheric pressure) to ``p`` by
    ``1 − F 10⁻⁵ (p − p_e)``. rodlift takes ``F`` 10⁻⁵ as the compressibility at every
    pressure and integrates it, ``exp[−F 10⁻⁵ (p − p_e)]``: the two differ by about
    ``(F 10⁻⁵ (p − p_e))²/2``, less than 0.1 % of the volume up to 20 MPa for 15 to
    45 °API below 420 K. :class:`~rodlift.pvt.BlackOil` compresses an oil without gas
    with it, joins it to the correlation of an oil with little gas, and does not take
    the compressibility of an oil with gas below it (see
    :meth:`~rodlift.pvt.BlackOil.properties`).

    Beyond the densities of its data the equation still holds for a bitumen: the
    densities that Saryazdi [Saryazdi2012]_ measured on a gas-free bitumen of
    1,018 kg/m³ at 60 °F (7.4 °API) from 0.1 to 10 MPa give mean compressibilities of
    5.0 to 7.9 (10⁻¹⁰ 1/Pa) between 19 and 125 °C, and the equation is 1.1 % below to
    5.5 % above them. Its value does not depend on the pressure, while the
    compressibility of a dead crude oil falls as the pressure rises: by 12 % up to
    20 MPa and by 21 % up to 40 MPa at 323 K, with the equation that Burgess et al.
    [Burgess2018]_ fitted to their measured densities. The standard itself notes that
    the mean compressibility could fall by about 0.00073 % per kPa.

    Parameters
    ----------
    temperature
        Temperature, K.
    api
        Stock-tank oil gravity, °API.

    Returns
    -------
    float or ndarray
        Compressibility of the oil, ``−(1/V) dV/dp`` at constant temperature, 1/Pa.

    Raises
    ------
    InvalidInputError
        If ``temperature`` or ``api`` is not positive and finite, or if their shapes do
        not go together.

    Warns
    -----
    UnitsWarning
        If ``temperature`` is outside 200 to 700 K, as one in °C or °F would be.

    Examples
    --------
    >>> from rodlift import units
    >>> from rodlift.pvt import oil
    >>> c = oil.dead_oil_compressibility(units.degf_to_k(224.0), 30.0)
    >>> print(f"{float(units.per_pa_to_per_psi(c)) * 1e6:.2f}")  # 10⁻⁶ per psi
    7.80
    """
    require_arguments(temperature=temperature, api=api)
    t = as_array(units.k_to_degf(as_array(temperature, "temperature")))
    return units.per_psi_to_per_pa(
        to_output(_dead_oil_compressibility_field(t, as_array(api, "api")))
    )


# --------------------------------------------------------------------------- #
# Dissolved-gas gravity (Katz)
# --------------------------------------------------------------------------- #
@overload
def dissolved_gas_sg_katz(api: float, rs: float) -> float: ...
@overload
def dissolved_gas_sg_katz(api: ArrayLike, rs: ArrayLike) -> FloatArray: ...
def dissolved_gas_sg_katz(api: ArrayLike, rs: ArrayLike) -> FloatOrArray:
    """Specific gravity of the gas dissolved in oil, after Katz [Katz1942]_.

    ``γ_gd = (API + 12.5)/50 − 3.5715·10⁻⁶ · API · Rs`` with Rs in scf/STB.
    The caller is responsible for any lower bound (see :class:`rodlift.pvt.BlackOil`).

    Parameters
    ----------
    api
        Stock-tank oil gravity, °API.
    rs
        Solution gas-oil ratio, m³/m³.

    Returns
    -------
    float or ndarray
        Dissolved-gas specific gravity (air = 1), dimensionless.

    Raises
    ------
    InvalidInputError
        If ``api`` is not positive, if ``rs`` is negative, if one of them is infinite, or
        if their shapes do not go together.
    """
    require_arguments(api=api, rs=rs)
    return _dissolved_gas_sg_katz(api, rs)


def _dissolved_gas_sg_katz(api: ArrayLike, rs: ArrayLike) -> FloatOrArray:
    """:func:`dissolved_gas_sg_katz` without the checks of its inputs, for the package.

    The functions of the package that evaluate a fluid many times check its state
    once, and call this.
    """
    api_a = as_array(api, "api")
    rs_f = as_array(units.m3_per_m3_to_scf_per_stb(as_array(rs, "rs")))
    return to_output(as_array(_katz_field(api_a, rs_f)))


def _katz_field(api: FloatOrArray, rs: FloatOrArray) -> FloatOrArray:
    """Gravity of the dissolved gas from ``rs`` in scf/STB (see the public function)."""
    return (api + 12.5) / 50.0 - 3.5715e-6 * api * rs


# --------------------------------------------------------------------------- #
# Dead-oil viscosity
# --------------------------------------------------------------------------- #
def _sg_at_temperature(sgo: FloatOrArray, t: FloatOrArray) -> FloatArray:
    """Oil density at temperature ``t`` [°F] relative to water at 60 °F.

    Volume correction factor of ASTM D1250 / API MPMS 11.1 (1980) for generalized crude
    oils [ASTMD1250]_: ``VCF = exp[−α ΔT (1 + 0.8 α ΔT)]`` with ΔT = t − 60 °F and
    ``α = 341.0957/ρ₆₀²`` per °F, ρ₆₀ in kg/m³.
    """
    rho60 = sgo * _WATER_DENSITY_60F
    alpha = 341.0957 / (rho60 * rho60)
    dt = t - 60.0
    return np.asarray(sgo * np.exp(-alpha * dt * (1.0 + 0.8 * alpha * dt)))


_ASTM_NU_MIN: Final = 0.21 * (1.0 - 1e-9)
"""Lowest kinematic viscosity, cSt, of the complete equation of ASTM D341 ([ASTMD341]_,
X1.4.2: it applies from 2 × 10⁷ down to 0.21 cSt), with room for the rounding of a viscosity
that was converted from m²/s or returned by the inversion of the equation. Just below the
limit ``Z`` falls steeply: it is 1 at 0.2062 cSt, where its double logarithm ends, and
negative at 0.2 cSt."""

_ASTM_NU_MAX: Final = 2.0e7 * (1.0 + 1e-9)
"""Highest kinematic viscosity, cSt, of the equation of ASTM D341 ([ASTMD341]_, X1.4.2),
with the same room for rounding. The equation has a value above it, and the line through
two points is followed there, with a warning."""


def _astm_z(nu: FloatArray) -> FloatArray:
    """ASTM D341 ``Z(ν) = ν + 0.7 + C − D + E − F + G − H`` (Eq. X1.2).

    Every term at every viscosity: the complete equation applies from 2 × 10⁷ down to
    0.21 cSt (X1.4.2). A term that is left out above a viscosity gives ``Z`` a step there,
    however small the term is by then, and the inversion does not end inside a step. Far
    above the viscosities at which a term matters it underflows to zero by itself.
    """
    c = np.exp(-1.14883 - 2.65868 * nu)
    d = np.exp(-0.0038138 - 12.5645 * nu)
    e = np.exp(5.46491 - 37.6289 * nu)
    f = np.exp(13.0458 - 74.6851 * nu)
    g = np.exp(37.4619 - 192.643 * nu)
    h = np.exp(80.4945 - 400.468 * nu)
    return np.asarray(nu + 0.7 + c - d + e - f + g - h)


def _astm_dz(nu: FloatArray) -> FloatArray:
    """The slope ``dZ/dν`` of ``_astm_z``, with every term as there."""
    c = -2.65868 * np.exp(-1.14883 - 2.65868 * nu)
    d = -12.5645 * np.exp(-0.0038138 - 12.5645 * nu)
    e = -37.6289 * np.exp(5.46491 - 37.6289 * nu)
    f = -74.6851 * np.exp(13.0458 - 74.6851 * nu)
    g = -192.643 * np.exp(37.4619 - 192.643 * nu)
    h = -400.468 * np.exp(80.4945 - 400.468 * nu)
    return np.asarray(1.0 + c - d + e - f + g - h)


def _astm_nu_from_z(
    z: FloatArray,
) -> FloatArray:
    """Invert ``Z(ν)`` by Newton's method (ν in cSt).

    A state that has converged keeps its viscosity while the others go on, so that its
    value does not depend on them.
    """
    nu = np.maximum(z - 0.7, 0.21)
    active = np.ones(np.shape(nu), dtype=bool)
    for _ in range(100):
        step = (_astm_z(nu) - z) / _astm_dz(nu)
        nu_new = np.maximum(nu - step, 0.5 * (nu + 0.2))
        done = np.abs(nu_new - nu) <= 1e-12 * np.maximum(nu, 1.0)
        nu = np.where(active, nu_new, nu)
        active &= ~done
        if not np.any(active):
            return np.asarray(nu)
    report("ASTM D341 inversion did not converge", ConvergenceWarning)
    return np.asarray(nu)


def _astm_d341_interp(
    nu1: FloatArray,
    t1_r: FloatOrArray,
    nu2: FloatArray,
    t2_r: FloatOrArray,
    t_r: FloatOrArray,
) -> FloatArray:
    """Kinematic viscosity at ``t_r`` from two points, ASTM D341 (absolute temperatures).

    The two points are at 0.21 cSt or above (``_refuse_below_astm``), so the double
    logarithm has a value at both. The straight line through them is followed beyond
    them too. On the side of the low viscosities ``Z`` tends to 1 and the viscosity to
    0.2062 cSt, below the 0.21 cSt at which the equation ends: a value below that limit
    is the one of the equation, returned with a warning. So is a value above 2 × 10⁷ cSt,
    the other end of the equation, and a value from a measured point above it.
    """
    ll1 = np.log10(np.log10(_astm_z(nu1)))
    ll2 = np.log10(np.log10(_astm_z(nu2)))
    b = (ll1 - ll2) / (np.log10(t2_r) - np.log10(t1_r))
    a = ll1 + b * np.log10(t1_r)
    z = np.power(10.0, np.power(10.0, a - b * np.log10(t_r)))
    nu = _astm_nu_from_z(np.asarray(z))
    if not _point_above_astm(nu1, nu2) and np.any(nu > _ASTM_NU_MAX):
        report(
            "ASTM D341 dead-oil viscosity evaluated above 2e+07 cSt (20 m²/s), the highest "
            "viscosity of its equation: the line through the measured points was followed "
            "to a temperature far below them, where the oil may no longer flow",
            CorrelationRangeWarning,
        )
    if np.any(nu < _ASTM_NU_MIN):
        report(
            "ASTM D341 dead-oil viscosity evaluated below 0.21 cSt (2.1e-07 m²/s), where "
            "its equation ends; from there it hardly falls with the temperature (it tends "
            "to 0.2062 cSt)",
            CorrelationRangeWarning,
        )
    return nu


def _point_above_astm(nu_first: FloatArray, nu_second: FloatArray) -> bool:
    """Say that a measured point is above the equation of ASTM D341, if one is.

    ``nu_first`` and ``nu_second`` are the kinematic viscosities of the points, cSt. The
    equation is listed up to 2 × 10⁷ cSt ([ASTMD341]_, X1.4.2). It has a value above
    that, so the point is used; a viscosity so high is more likely one in another unit.
    """
    above = bool(np.any(nu_first > _ASTM_NU_MAX) or np.any(nu_second > _ASTM_NU_MAX))
    if above:
        report(
            "ASTM D341 dead-oil viscosity from a measured point above 2e+07 cSt (20 m²/s), "
            "the highest viscosity of its equation: is the viscosity of the point in "
            "another unit?",
            CorrelationRangeWarning,
        )
    return above


def _reference_cst(point: tuple[float, float], sgo: FloatOrArray, kinematic: bool) -> FloatArray:
    """Kinematic viscosity, cSt, of a measured point ``(temperature in K, viscosity)``.

    A dynamic viscosity (Pa·s) is divided by the density of the oil at the temperature
    of the point, from its specific gravity ``sgo`` at 60 °F.
    """
    t_ref_k, visc = point
    if kinematic:
        return as_array(visc * 1.0e6)
    t_ref_f = as_array(units.k_to_degf(t_ref_k))
    return as_array(visc / units.CP / _sg_at_temperature(sgo, t_ref_f))


def _refuse_below_astm(point: tuple[float, float], nu: FloatArray) -> None:
    """Refuse a measured point whose kinematic viscosity ``nu``, cSt, ASTM D341 cannot use.

    Below 0.21 cSt the equation does not apply ([ASTMD341]_, X1.4.2), and from 0.2062 cSt
    down its double logarithm has no value: no line passes through such a point.
    """
    below = nu < _ASTM_NU_MIN
    if np.any(below):
        lowest = float(np.min(nu[below]))
        msg = (
            f"the reference point at {point[0]:g} K has a kinematic viscosity of "
            f"{lowest:.6g} cSt ({lowest * 1.0e-6:.6g} m²/s), below 0.21 cSt (2.1e-07 m²/s), "
            "where the equation of ASTM D341 ends: the method 'astm_d341' cannot use it"
        )
        raise InvalidInputError(msg)


def _refuse_rising_astm(
    points: tuple[tuple[float, float], ...], nu_first: FloatArray, nu_second: FloatArray
) -> None:
    """Refuse two measured points of which the hotter is not the less viscous.

    ``nu_first`` and ``nu_second`` are their kinematic viscosities, cSt. The line of ASTM
    D341 through such points rises with the temperature, or is level, which no liquid
    petroleum product does: one of the viscosities is in another unit, or the two were
    exchanged.
    """
    (t_first, _), (t_second, _) = points
    hot_first = t_first > t_second
    nu_hot, nu_cold = (nu_first, nu_second) if hot_first else (nu_second, nu_first)
    wrong = nu_hot >= nu_cold
    if np.any(wrong):
        hot, cold = float(nu_hot[wrong].flat[0]), float(nu_cold[wrong].flat[0])
        msg = (
            f"the reference point at {max(t_first, t_second):g} K has a kinematic viscosity "
            f"of {hot:.6g} cSt and the one at {min(t_first, t_second):g} K of {cold:.6g} cSt: "
            "the viscosity of an oil falls as it is heated, and the method 'astm_d341' "
            "cannot use two points of which the hotter is not the less viscous (is one of "
            "them in another unit, or are the two exchanged?)"
        )
        raise InvalidInputError(msg)


def _check_astm_points(
    reference: tuple[tuple[float, float], ...], api: float, kinematic: bool
) -> None:
    """Refuse the measured points of a fluid that ASTM D341 cannot use, when it is built."""
    sgo = 141.5 / (131.5 + api)
    in_cst = [_reference_cst(point, sgo, kinematic) for point in reference]
    for point, nu in zip(reference, in_cst, strict=True):
        _refuse_below_astm(point, nu)
    _refuse_rising_astm(reference, in_cst[0], in_cst[1])
    _point_above_astm(in_cst[0], in_cst[1])


_SINGH_SLOPE: Final = 0.28008
_SINGH_INTERCEPT: Final = 1.618
_SINGH_SHIFT: Final = 0.8696
_SINGH_T_K: Final = 310.93
"""Constants of the one-point equation: ``log10 ν = b (310.93/T)^S − 0.8696`` with
``S = 0.28008 b + 1.618`` ([MiadonyeDOrsay2014]_, [Santos2021]_)."""

_SINGH_NU_MIN: Final = 10.0**-_SINGH_SHIFT
"""Kinematic viscosity, cSt, at and below which the equation has no curve (0.135 cSt)."""

_SINGH_AT_100F: Final = 0.05
"""How far from 310.93 K, in K, a measured point is still taken to be at 100 °F."""


def _singh_highest(t1_k: float) -> float:
    """Highest kinematic viscosity, cSt, that the equation reaches at ``t1_k`` above 100 °F.

    The measured point gives ``ln b + (0.28008 b + 1.618) ln(310.93/T₁) = ln(log10 ν₁ +
    0.8696)``. Above 310.93 K the left side has a largest value, at ``b = −1/(0.28008
    ln(310.93/T₁))``. At or below 310.93 K it has none, and the result is infinite.
    """
    p1 = math.log(_SINGH_T_K / t1_k)
    if p1 >= 0.0:
        return math.inf
    exponent = -math.exp(_SINGH_INTERCEPT * p1 - 1.0) / (_SINGH_SLOPE * p1) - _SINGH_SHIFT
    return math.pow(10.0, exponent) if exponent < 300.0 else math.inf


def _refuse_beyond_singh(point: tuple[float, float], nu: FloatArray) -> None:
    """Refuse a measured point whose kinematic viscosity ``nu``, cSt, the method cannot use.

    At 0.135 cSt (``10^−0.8696``) and below, the logarithm of the equation has no value
    at any temperature. For a point measured above 100 °F the curves of the equation
    have a highest viscosity (:func:`_singh_highest`), and no curve passes through a
    point above it.
    """
    thin = nu <= _SINGH_NU_MIN
    if np.any(thin):
        lowest = float(np.min(nu[thin]))
        msg = (
            f"the reference point at {point[0]:g} K has a kinematic viscosity of "
            f"{lowest:.6g} cSt ({lowest * 1.0e-6:.6g} m²/s), not above 0.135 cSt "
            "(1.35e-07 m²/s), where the one-point equation ends: the method 'singh' "
            "cannot use it"
        )
        raise InvalidInputError(msg)
    highest = _singh_highest(point[0])
    thick = nu > highest
    if np.any(thick):
        worst = float(np.max(nu[thick]))
        msg = (
            f"the reference point at {point[0]:g} K has a kinematic viscosity of "
            f"{worst:.6g} cSt ({worst * 1.0e-6:.6g} m²/s), above {highest:.6g} cSt, the "
            "highest that a curve of the one-point equation reaches at that temperature "
            "(a point measured above 100 °F has such a limit): the method 'singh' cannot "
            "use it"
        )
        raise InvalidInputError(msg)


def _check_singh_point(
    reference: tuple[tuple[float, float], ...], api: float, kinematic: bool
) -> None:
    """Refuse the measured point of a fluid that the one-point method cannot use."""
    sgo = 141.5 / (131.5 + api)
    _refuse_beyond_singh(reference[0], _reference_cst(reference[0], sgo, kinematic))


def _singh_kinematic(
    nu1: FloatArray,
    t1_c: FloatOrArray,
    t_c: FloatOrArray,
) -> FloatArray:
    """One-point kinematic viscosity (cSt) of Puttagunta et al., temperatures in °C.

    ``log10 ν = b (310.93/T)^S − 0.8696`` with ``S = 0.28008 b + 1.618`` and T in K, as
    reproduced in [MiadonyeDOrsay2014]_ and [Santos2021]_; for a measured point at
    37.78 °C (100 °F), ``b = log10 ν₁ + 0.8696``.

    A point at another temperature is not in the published form: ``b`` is then the
    solution of the same equation for the measured point, which is said with a warning.
    Below 100 °F there is one solution. Above it there are two, and the lower one is
    taken: it is the one that joins the single solution as the temperature of the point
    comes down to 100 °F. The point is one that the equation can follow
    (:func:`_refuse_beyond_singh`).

    The left side of the equation for ``b`` rises and is concave up to the solution, and
    Newton's method from a point below the solution stays below it: no pass leaves the
    values for which the logarithm exists.
    """
    slope, intercept, shift = _SINGH_SLOPE, _SINGH_INTERCEPT, _SINGH_SHIFT
    t1_k = t1_c + 273.15
    if np.any(np.abs(t1_k - _SINGH_T_K) > _SINGH_AT_100F):
        report(
            "Singh dead-oil viscosity from a point that was not measured at 100 °F "
            "(310.93 K): the published equation takes its point there, and for another "
            "temperature the same equation is solved for the point",
            CorrelationRangeWarning,
        )
    y = np.log10(nu1) + shift
    p1 = np.log(_SINGH_T_K / t1_k)
    lny = np.log(y)
    # Below the solution: the equation at this value is lny + slope p1 (b - y) <= lny.
    b = np.asarray(y * np.exp(-np.maximum(p1, 0.0) * (slope * y + intercept)))
    # A point that is solved keeps its ``b`` while the others go on.
    active = np.ones(b.shape, dtype=bool)
    for _ in range(100):
        fb = np.log(b) + (slope * b + intercept) * p1 - lny
        b_new = b - fb / (1.0 / b + slope * p1)
        # Next to the highest viscosity of a hot point the two solutions meet, and the
        # passes end on the rounding of the equation and not on the size of the step.
        done = (np.abs(b_new - b) <= 1e-12) | (np.abs(fb) <= 1e-15)
        b = np.where(active, b_new, b)
        active &= ~done
        if not np.any(active):
            break
    else:
        report("Singh viscosity iteration did not converge", ConvergenceWarning)
    s = slope * b + intercept
    return np.asarray(np.power(10.0, b * np.power(_SINGH_T_K / (t_c + 273.15), s) - shift))


def _clamp_api(
    api: FloatOrArray,
    name: str,
) -> FloatArray:
    if np.any(api < 10.0):
        report(
            f"{name} dead-oil viscosity is not valid below 10 °API; 11 °API is used instead",
            CorrelationRangeWarning,
        )
    return np.asarray(np.where(api < 10.0, 11.0, api))


_FAHRENHEIT_METHODS: Final = {
    "beggs_robinson": "Beggs-Robinson",
    "egbogah_ng": "Egbogah-Ng",
    "glaso": "Glasø",
}
"""Dead-oil viscosity correlations written in the temperature in °F, and their names."""


def _fahrenheit_viscosity(method: str, t: FloatOrArray, api: FloatArray) -> FloatArray:
    """Dead-oil viscosity, cP, of a correlation written in the temperature ``t`` in °F.

    Beggs-Robinson, Egbogah-Ng and Glasø are a power or a logarithm of that temperature,
    which has no value at or below 0 °F (255.37 K), and the first two overflow just
    above it: :class:`~rodlift.exceptions.CorrelationDomainError` there. A temperature
    or a gravity that is NaN gives NaN instead.
    """
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        if method == "beggs_robinson":
            x = np.power(10.0, 3.0324 - 0.02023 * api) * np.power(t, -1.163)
            mu_cp = np.power(10.0, x) - 1.0
        elif method == "egbogah_ng":
            mu_cp = (
                np.power(10.0, np.power(10.0, 1.8653 - 0.025086 * api - 0.5644 * np.log10(t))) - 1.0
            )
        else:
            mu_cp = (
                3.141e10
                * np.power(t, -3.444)
                * np.power(np.log10(api), 10.313 * np.log10(t) - 36.447)
            )
    undefined = ~np.isfinite(mu_cp) & ~np.isnan(t) & ~np.isnan(api)
    if np.any(undefined):
        worst = float(units.degf_to_k(np.max(np.broadcast_to(t, undefined.shape)[undefined])))
        msg = (
            f"{_FAHRENHEIT_METHODS[method]} dead-oil viscosity has no finite value at "
            f"{worst:.5g} K: it is written in the temperature in °F, which must be above "
            "0 °F (255.37 K), and is meant for the temperatures of its data, far above that"
        )
        raise CorrelationDomainError(msg)
    return np.asarray(mu_cp)


_BR_T_MIN: Final = 70.0 - 1e-9
_BR_T_MAX: Final = 295.0 + 1e-9
"""Lowest and highest temperature of the dead-oil viscosities that Beggs and Robinson
fitted, °F (Brill & Mukherjee 1999, p. 110), with room for the rounding of a temperature
that was converted to kelvin and back."""

_REFERENCE_POINTS: Final = {"astm_d341": 2, "singh": 1}
"""Measured viscosity points that each dead-oil viscosity method uses."""


def _check_reference_points(
    name: str, points: tuple[tuple[float, float], ...]
) -> tuple[tuple[float, float], ...]:
    """Measured viscosity points as floats; refused unless positive, finite and distinct."""
    checked = []
    for point in points:
        values = [require_number(name, value, finite=False) for value in point]
        if len(values) != 2 or not all(math.isfinite(x) and x > 0.0 for x in values):
            msg = (
                "a reference viscosity point is (temperature in K, viscosity), both "
                f"positive and finite; got {short(point)}"
            )
            raise InvalidInputError(msg)
        checked.append((values[0], values[1]))
    temperatures = [t for t, _ in checked]
    if len(set(temperatures)) != len(temperatures):
        msg = f"reference viscosity points need different temperatures, got {short(temperatures)}"
        raise InvalidInputError(msg)
    return tuple(checked)


def _points_used(
    method: str, reference: tuple[tuple[float, float], ...] | None
) -> tuple[tuple[float, float], ...]:
    """The measured points that ``method`` uses, checked."""
    needed = _REFERENCE_POINTS[method]
    if reference is None or len(reference) < needed:
        msg = f"method {method!r} needs {needed} reference viscosity point(s)"
        raise InvalidInputError(msg)
    return _check_reference_points("reference", reference[:needed])


@overload
def dead_oil_viscosity(
    temperature: float,
    api: float,
    *,
    method: DeadOilViscosityMethod = ...,
    pour_point: float | None = ...,
    reference: tuple[tuple[float, float], ...] | None = ...,
    kinematic: bool = ...,
) -> float: ...
@overload
def dead_oil_viscosity(
    temperature: ArrayLike,
    api: ArrayLike,
    *,
    method: DeadOilViscosityMethod = ...,
    pour_point: ArrayLike | None = ...,
    reference: tuple[tuple[float, float], ...] | None = ...,
    kinematic: bool = ...,
) -> FloatArray: ...
def dead_oil_viscosity(
    temperature: ArrayLike,
    api: ArrayLike,
    *,
    method: DeadOilViscosityMethod = "beggs_robinson",
    pour_point: ArrayLike | None = None,
    reference: tuple[tuple[float, float], ...] | None = None,
    kinematic: bool = False,
) -> FloatOrArray:
    """Viscosity of gas-free (dead) oil at atmospheric pressure, Pa·s.

    Parameters
    ----------
    temperature
        Temperature, K.
    api
        Stock-tank oil gravity, °API.
    method
        * ``"astm_d341"`` – interpolation/extrapolation between two measured points
          with the ASTM D341 viscosity-temperature equation [ASTMD341]_. Requires
          ``reference`` with two points of 0.21 cSt (2.1 × 10⁻⁷ m²/s) or more, the lowest
          kinematic viscosity of the equation (X1.4.2 of the standard). The line through
          the points is followed beyond them. Where it passes below 0.21 cSt the equation
          is at its end: the viscosity hardly falls further (it tends to 0.2062 cSt), and
          the value is returned with a warning. So is a value above 2 × 10⁷ cSt
          (20 m²/s), the highest viscosity of the equation, to which the line leads far
          below the temperatures of the points.
        * ``"beal"`` – Beal's chart [Beal1946]_ as fitted by Standing [Standing1977]_.
        * ``"beggs_robinson"`` – [BeggsRobinson1975]_, fitted to 460 dead-oil
          viscosities measured between 70 and 295 °F (294.3 to 419.3 K) on oils of 16 to
          58 °API ([BrillMukherjee1999]_, p. 110). Below those temperatures it rises
          steeply: thousands of Pa·s for a heavy oil at 10 °C.
        * ``"egbogah_ng_pour_point"`` – Egbogah & Ng [EgbogahNg1990]_ correlation using
          the pour point; requires ``pour_point``.
        * ``"egbogah_ng"`` – Egbogah & Ng's refit of Beggs-Robinson [EgbogahNg1990]_.
        * ``"glaso"`` – [Glaso1980]_.
        * ``"singh"`` – one-point kinematic-viscosity method of Puttagunta, Miadonye &
          Singh [Puttagunta1992]_ (equation and constants as reproduced in
          [MiadonyeDOrsay2014]_ and [Santos2021]_; the original was not read). Requires
          ``reference`` with one point (only the first is used). The published form
          takes the point at 100 °F (310.93 K). For a point at another temperature the
          same equation is solved for the point, which is not in the publication and is
          said with a warning. A point measured above 100 °F lies on two curves of the
          equation: the one with the lower viscosity at 100 °F is taken, which joins the
          single curve of a point at 100 °F or below. The equation has no curve through
          a point at or below 0.135 cSt, nor through a point measured above 100 °F with
          more than the highest viscosity of its curves at that temperature (2 × 10⁸ cSt
          at 350 K, 397 cSt at 400 K, 12 cSt at 450 K): such a point is refused.
    pour_point
        Oil pour point, K (``"egbogah_ng_pour_point"`` only).
    reference
        Measured dead-oil viscosities as ``((temperature_K, viscosity), ...)``.
        Viscosities are dynamic in Pa·s, or kinematic in m²/s when ``kinematic=True``.
    kinematic
        Whether the ``reference`` viscosities are kinematic.

    Returns
    -------
    float or ndarray
        Dead-oil dynamic viscosity, Pa·s.

    Warns
    -----
    CorrelationRangeWarning
        For the empirical correlations (Beal, Beggs-Robinson, Egbogah-Ng and Glasø) when
        API < 10; the value 11 °API is used instead. For Beggs-Robinson also outside
        the temperatures of its data, 70 to 295 °F (294.3 to 419.3 K). For
        ``"astm_d341"`` where the result is below 0.21 cSt or above 2 × 10⁷ cSt, the
        ends of its equation, and for a measured point above 2 × 10⁷ cSt. For
        ``"singh"`` with a point that was not measured at 100 °F (310.93 K, within
        0.05 K).
    UnitsWarning
        If ``temperature`` or ``pour_point`` is outside 200 to 700 K, as one in °C or °F
        would be.

    Raises
    ------
    InvalidInputError
        If ``temperature``, ``api`` or ``pour_point`` is not positive and finite, if their
        shapes do not go together, or if ``method`` is unknown.
        If required inputs are missing, or the temperature is not above the pour point.
        For ``"astm_d341"``, if a measured point is below 0.21 cSt (2.1 × 10⁻⁷ m²/s),
        or if the hotter of the two points is not the less viscous.
        For ``"singh"``, if the measured point is not above 0.135 cSt (1.35 × 10⁻⁷ m²/s)
        or, measured above 100 °F, is above the highest viscosity of the equation there.
    CorrelationDomainError
        For Beggs-Robinson, Egbogah-Ng and Glasø where they have no finite value: at
        and below 0 °F (255.37 K), and for the first two just above it. They are
        written in the temperature in °F.

    Examples
    --------
    >>> from rodlift import units
    >>> from rodlift.pvt import oil
    >>> t = units.degf_to_k(180.0)
    >>> round(oil.dead_oil_viscosity(t, 30.0) * 1e3, 3)
    3.313
    >>> round(oil.dead_oil_viscosity(t, 30.0, method="glaso") * 1e3, 3)
    3.13
    """
    if pour_point is None:
        require_arguments(temperature=temperature, api=api)
    else:
        require_arguments(temperature=temperature, api=api, pour_point=pour_point)
    return _dead_oil_viscosity(
        temperature,
        api,
        method=method,
        pour_point=pour_point,
        reference=reference,
        kinematic=kinematic,
    )


def _dead_oil_viscosity(
    temperature: ArrayLike,
    api: ArrayLike,
    *,
    method: DeadOilViscosityMethod = "beggs_robinson",
    pour_point: ArrayLike | None = None,
    reference: tuple[tuple[float, float], ...] | None = None,
    kinematic: bool = False,
) -> FloatOrArray:
    """:func:`dead_oil_viscosity` without the checks of its inputs, for the package.

    The functions of the package that evaluate a fluid many times check its state
    once, and call this.
    """
    method = resolve("dead-oil viscosity", method, DeadOilViscosityMethod)
    t = as_array(units.k_to_degf(as_array(temperature, "temperature")))
    mu_cp = _dead_viscosity_field(
        method,
        t,
        as_array(api, "api"),
        pour_point=pour_point,
        reference=reference,
        kinematic=kinematic,
    )
    return units.cp_to_pa_s(mu_cp)


def _dead_viscosity_field(
    method: str,
    t: FloatOrArray,
    api: FloatOrArray,
    *,
    pour_point: ArrayLike | None,
    reference: tuple[tuple[float, float], ...] | None,
    kinematic: bool,
) -> FloatOrArray:
    """Dead-oil viscosity, cP, at ``t`` in °F (see :func:`dead_oil_viscosity`).

    For floats as for arrays, with the same bits (see ``BlackOil._single_state``).
    """
    if method in ("astm_d341", "singh"):
        reference = _points_used(method, reference)
        sgo = 141.5 / (131.5 + api)
        sgo_t = _sg_at_temperature(sgo, t)
        nu1 = _reference_cst(reference[0], sgo, kinematic)
        t1 = as_array(units.k_to_degf(reference[0][0]))
        if method == "astm_d341":
            nu2 = _reference_cst(reference[1], sgo, kinematic)
            t2 = as_array(units.k_to_degf(reference[1][0]))
            _refuse_below_astm(reference[0], nu1)
            _refuse_below_astm(reference[1], nu2)
            _refuse_rising_astm(reference, *np.broadcast_arrays(nu1, nu2))
            nu = _astm_d341_interp(nu1, t1 + 459.67, nu2, t2 + 459.67, t + 459.67)
        else:
            _refuse_beyond_singh(reference[0], nu1)
            nu = _singh_kinematic(nu1, (t1 - 32.0) / 1.8, (t - 32.0) / 1.8)
        return nu * sgo_t
    if method == "beal":
        a_api = _clamp_api(api, "Beal")
        a = np.power(10.0, 0.43 + 8.33 / a_api)
        return (0.32 + 1.8e7 / np.power(a_api, 4.53)) * np.power(360.0 / (t + 200.0), a)
    if method in _FAHRENHEIT_METHODS:
        a_api = _clamp_api(api, _FAHRENHEIT_METHODS[method])
        mu_cp = _fahrenheit_viscosity(method, t, a_api)
        if method == "beggs_robinson" and np.any((t < _BR_T_MIN) | (t > _BR_T_MAX)):
            report(
                "Beggs-Robinson dead-oil viscosity evaluated outside 70 to 295 °F (294.3 "
                "to 419.3 K), the temperatures of its data; below them it rises steeply "
                "(thousands of Pa·s for a heavy oil at 10 °C)",
                CorrelationRangeWarning,
            )
        return mu_cp
    if method == "egbogah_ng_pour_point":
        if pour_point is None:
            msg = "method 'egbogah_ng_pour_point' needs pour_point"
            raise InvalidInputError(msg)
        tp = as_array(units.k_to_degc(pour_point))
        tc = (t - 32.0) / 1.8
        if np.any(tc <= tp):
            msg = "temperature must be above the pour point for Egbogah-Ng"
            raise InvalidInputError(msg)
        sgo = 141.5 / (131.5 + api)
        a = -1.7095 - 0.0087917 * tp + 2.7523 * sgo
        b = -1.2943 + 0.0033214 * tp + 0.9581957 * sgo
        return np.power(10.0, np.power(10.0, a + b * np.log10(tc - tp))) - 1.0
    raise _unknown("dead-oil viscosity", method)


# --------------------------------------------------------------------------- #
# Live (saturated) oil viscosity
# --------------------------------------------------------------------------- #
# Chew & Connally (1959), Table 3: smoothed A and b versus Rs [scf/STB], 0-1600.
_CC_RS: Final = np.array(
    [0.0, 50.0, 100.0, 200.0, 300.0, 400.0, 600.0, 800.0, 1000.0, 1200.0, 1400.0, 1600.0]
)  # fmt: skip
_CC_A: Final = np.array(
    [1.000, 0.898, 0.820, 0.703, 0.621, 0.550, 0.447, 0.373, 0.312, 0.273, 0.251, 0.234]
)  # fmt: skip
_CC_B: Final = np.array(
    [1.000, 0.931, 0.884, 0.811, 0.761, 0.721, 0.660, 0.615, 0.578, 0.548, 0.522, 0.498]
)  # fmt: skip
_CC_RS_MAX: Final = 1600.0
"""Largest Rs of Chew & Connally's Table 3, scf/STB."""
_CC_RS_LIMIT: Final = 2500.0
"""Rs beyond which the extrapolated A and b are held constant, scf/STB."""


@overload
def live_oil_viscosity(
    dead_viscosity: float,
    rs: float,
    *,
    method: LiveOilViscosityMethod = ...,
) -> float: ...
@overload
def live_oil_viscosity(
    dead_viscosity: ArrayLike,
    rs: ArrayLike,
    *,
    method: LiveOilViscosityMethod = ...,
) -> FloatArray: ...
def live_oil_viscosity(
    dead_viscosity: ArrayLike,
    rs: ArrayLike,
    *,
    method: LiveOilViscosityMethod = "beggs_robinson",
) -> FloatOrArray:
    """Viscosity of gas-saturated oil, Pa·s.

    Parameters
    ----------
    dead_viscosity
        Dead-oil viscosity at the same temperature, Pa·s.
    rs
        Solution gas-oil ratio, m³/m³.
    method
        ``"chew_connally"`` [ChewConnally1959]_ (``μ = A μ_od^b`` with A and b from the
        authors' Table 3, Rs 0-1600 scf/STB; extrapolated linearly above, as Brill &
        Beggs (1991) allow "with caution", and held constant above 2500 scf/STB) or
        ``"beggs_robinson"`` [BeggsRobinson1975]_.

    Returns
    -------
    float or ndarray
        Gas-saturated oil viscosity, Pa·s (the dead-oil viscosity where ``rs`` is zero;
        NaN where ``rs`` is NaN).

    Raises
    ------
    InvalidInputError
        If ``dead_viscosity`` is not positive, if ``rs`` is negative, if one of them is
        infinite, if their shapes do not go together, or if ``method`` is unknown.

    Warns
    -----
    CorrelationRangeWarning
        Chew & Connally with Rs above 1600 scf/STB.
    """
    require_arguments(dead_viscosity=dead_viscosity, rs=rs)
    return _live_oil_viscosity(dead_viscosity, rs, method=method)


def _live_oil_viscosity(
    dead_viscosity: ArrayLike,
    rs: ArrayLike,
    *,
    method: LiveOilViscosityMethod = "beggs_robinson",
) -> FloatOrArray:
    """:func:`live_oil_viscosity` without the checks of its inputs, for the package.

    The functions of the package that evaluate a fluid many times check its state
    once, and call this.
    """
    method = resolve("live-oil viscosity", method, LiveOilViscosityMethod)
    mu_od = as_array(units.pa_s_to_cp(as_array(dead_viscosity, "dead_viscosity")))
    rs_f = as_array(units.m3_per_m3_to_scf_per_stb(as_array(rs, "rs")))
    return units.cp_to_pa_s(_live_viscosity_field(method, mu_od, rs_f))


def _live_viscosity_field(
    method: str,
    mu_od: FloatOrArray,
    rs: FloatOrArray,
) -> FloatArray:
    """Gas-saturated oil viscosity, cP, from that of the dead oil in cP and Rs in scf/STB.

    For floats as for arrays, with the same bits (see ``BlackOil._single_state``).
    """
    if method == "chew_connally":
        if np.any(rs > _CC_RS_MAX):
            report(
                "Chew & Connally used above Rs = 1600 scf/STB (the end of its table); "
                "A and b are extrapolated",
                CorrelationRangeWarning,
            )
        rs_t = np.minimum(rs, _CC_RS_LIMIT)
        a = interp1(rs_t, _CC_RS, _CC_A)
        b = interp1(rs_t, _CC_RS, _CC_B)
    elif method == "beggs_robinson":
        a = 10.715 * np.power(rs + 100.0, -0.515)
        b = 5.44 * np.power(rs + 150.0, -0.338)
    else:
        raise _unknown("live-oil viscosity", method)
    return np.where(rs > 0.0, a * np.power(mu_od, b), np.where(np.isnan(rs), np.nan, mu_od))


@overload
def undersaturated_oil_viscosity(
    saturated_viscosity: float,
    pressure: float,
    bubble_point: float,
    *,
    method: UndersaturatedViscosityMethod = ...,
) -> float: ...
@overload
def undersaturated_oil_viscosity(
    saturated_viscosity: ArrayLike,
    pressure: ArrayLike,
    bubble_point: ArrayLike,
    *,
    method: UndersaturatedViscosityMethod = ...,
) -> FloatArray: ...
def undersaturated_oil_viscosity(
    saturated_viscosity: ArrayLike,
    pressure: ArrayLike,
    bubble_point: ArrayLike,
    *,
    method: UndersaturatedViscosityMethod = "vazquez_beggs",
) -> FloatOrArray:
    """Viscosity of oil above its bubble point, Pa·s.

    For ``pressure <= bubble_point`` the saturated viscosity is returned unchanged.
    Where the pressure or the bubble point is NaN the viscosity is NaN.

    Parameters
    ----------
    saturated_viscosity
        Oil viscosity at the bubble point, Pa·s.
    pressure
        Absolute pressure, Pa.
    bubble_point
        Bubble-point pressure, Pa.
    method
        ``"beal"`` [Beal1946]_ (equation as given by [Standing1977]_) or
        ``"vazquez_beggs"`` [VazquezBeggs1980]_, a power of ``pressure / bubble_point``.

    Returns
    -------
    float or ndarray
        Oil viscosity at ``pressure``, Pa·s.

    Notes
    -----
    This is the law as published. Both laws were fitted to oils with gas, and can give an
    oil with little gas more than the viscosity that it has without any.
    :class:`rodlift.pvt.BlackOil` does not take that value
    (:meth:`~rodlift.pvt.BlackOil.properties`).

    Raises
    ------
    InvalidInputError
        If ``saturated_viscosity``, ``pressure`` or ``bubble_point`` is not positive and
        finite, if their shapes do not go together, or if ``method`` is unknown.

    Warns
    -----
    CorrelationRangeWarning
        Vazquez & Beggs above a bubble point below 126 psig (0.97 MPa), the lowest
        pressure of their data.
    UnitsWarning
        If ``pressure`` or ``bubble_point`` is outside 5 kPa to 1 GPa, as one in psi or
        bar would be.
    """
    require_arguments(
        saturated_viscosity=saturated_viscosity, pressure=pressure, bubble_point=bubble_point
    )
    method = resolve("undersaturated viscosity", method, UndersaturatedViscosityMethod)
    mu_ob = as_array(units.pa_s_to_cp(as_array(saturated_viscosity, "saturated_viscosity")))
    p = as_array(units.pa_to_psi(as_array(pressure, "pressure")))
    pb = as_array(units.pa_to_psi(as_array(bubble_point, "bubble_point")))
    if method == "vazquez_beggs" and np.any((pb < _VB_LOWEST_PRESSURE) & (p > pb)):
        report(
            "Vazquez & Beggs' viscosity above a bubble point below 126 psig (0.97 MPa), the "
            "lowest pressure of their data: it grows as a power of pressure over bubble point, "
            "beyond that of the oil without gas",
            CorrelationRangeWarning,
        )
    return units.cp_to_pa_s(_undersaturated_viscosity_field(method, mu_ob, p, pb))


def _oil_viscosity(
    dead_viscosity: FloatArray,
    saturated_viscosity: FloatArray,
    pressure: FloatArray,
    bubble_point: FloatArray,
    *,
    method: UndersaturatedViscosityMethod,
) -> FloatOrArray:
    """Viscosity of the oil of a :class:`~rodlift.pvt.BlackOil`, Pa·s, at any pressure.

    From those of its dead oil at atmospheric pressure and of its saturated oil, Pa·s.
    """
    method = resolve("undersaturated viscosity", method, UndersaturatedViscosityMethod)
    mu_od = as_array(units.pa_s_to_cp(dead_viscosity))
    mu_sat = as_array(units.pa_s_to_cp(saturated_viscosity))
    p = as_array(units.pa_to_psi(pressure))
    pb = as_array(units.pa_to_psi(bubble_point))
    return units.cp_to_pa_s(_oil_viscosity_field(method, mu_od, mu_sat, p, pb))


def _oil_viscosity_field(
    method: str, mu_od: FloatOrArray, mu_sat: FloatOrArray, p: FloatOrArray, pb: FloatOrArray
) -> FloatArray:
    """Oil viscosity, cP, at ``p`` from those of the dead and of the saturated oil (cP, psia).

    Above the bubble point ``pb`` the value of ``method``, but not more than the oil
    without its gas has at the same pressure. Where the correlation for the gas in
    solution gives more than the dead oil, as it does for a very thin one, the limit is
    the viscosity at the bubble point. For floats as for arrays, with the same bits (see
    ``BlackOil._single_state``).
    """
    mu = _undersaturated_viscosity_field(method, mu_sat, p, pb)
    return np.minimum(mu, np.maximum(_gas_free_viscosity_field(mu_od, p), mu_sat))


def _gas_free_viscosity_field(mu_od: FloatOrArray, p: FloatOrArray) -> FloatArray:
    """Viscosity, cP, of an oil without gas at ``p`` (psia) from that at atmospheric pressure.

    The exponential law of [Kouzel1965]_, whose data are of 1.22 to 134 cP and 423 to
    6,015 psi. For floats as for arrays, with the same bits.
    """
    per_psi = 5.50318e-5 + 3.77163e-5 * np.power(mu_od, 0.278)
    with np.errstate(over="ignore"):  # infinite, and no limit, at a pressure of no oil field
        return mu_od * np.exp(per_psi * (p - _P_ATM_PSI))


def _undersaturated_viscosity_field(
    method: str, mu_ob: FloatOrArray, p: FloatOrArray, pb: FloatOrArray
) -> FloatArray:
    """Oil viscosity, cP, at ``p`` from that at the bubble point ``pb`` (cP, psia).

    For floats as for arrays, with the same bits (see ``BlackOil._single_state``).
    """
    if method == "beal":
        beal = 0.024 * np.power(mu_ob, 1.6) + 0.038 * np.power(mu_ob, 0.56)
        mu = mu_ob + beal * (p - pb) / 1000.0
    elif method == "vazquez_beggs":
        m = 2.6 * np.power(p, 1.187) * np.power(10.0, -3.9e-5 * p - 5.0)
        mu = mu_ob * np.power(p / pb, m)
    else:
        raise _unknown("undersaturated viscosity", method)
    mu = np.where(p > pb, mu, mu_ob)
    # Without a pressure or a bubble point the oil is neither above it nor below.
    return np.where(np.isnan(p) | np.isnan(pb), np.nan, mu)
