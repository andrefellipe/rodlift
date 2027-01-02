"""Oil-water liquid mixture properties: viscosity and gas-liquid surface tension.

References
----------
.. [Woelflin1942] Woelflin, W. (1942). "The viscosity of crude-oil emulsions."
   *Drilling and Production Practice*, API, 148-153.
.. [Hall1992] Hall, A.R.W. (1992). *Multiphase Flow of Oil, Water and Gas in Horizontal
   Pipes*. PhD thesis, Imperial College London, §3.3.2.
.. [Silva2022] Silva, Souza and Ahón (2022). "Predicting emulsion viscosity using
   artificial intelligence." SPE Brazil Flow Assurance Technology Congress, Table 2.
.. [BakerSwerdloff1956] Baker, O. and Swerdloff, W. (1956). "Finding surface tension of
   hydrocarbon liquids." *Oil & Gas J.*, 54, 125.
.. [HoughRzasa1951] Hough, E.W., Rzasa, M.J. and Wood, B.B. (1951). "Interfacial tensions
   at reservoir pressures and temperatures; apparatus and the water-methane system."
   *Trans. AIME*, 192, 57-60.
.. [BrillBeggs1991] Brill, J.P. and Beggs, H.D. (1991). *Two-Phase Flow in Pipes*,
   6th ed. University of Tulsa.
"""

from __future__ import annotations

import math
from typing import Final, Literal, TypeAlias, overload

import numpy as np

from rodlift import units
from rodlift._interp import interp1, interp1_point
from rodlift._methods import resolve
from rodlift._typing import ArrayLike, FloatArray, FloatOrArray, as_array, is_one_number, to_output
from rodlift._validate import require_arguments
from rodlift.exceptions import InvalidInputError

__all__ = [
    "LiquidViscosityMethod",
    "gas_oil_surface_tension",
    "gas_water_surface_tension",
    "liquid_surface_tension",
    "liquid_viscosity",
]

LiquidViscosityMethod: TypeAlias = Literal["volumetric", "woelflin"]
"""Mixing rules for oil-water viscosity."""

# Woelflin (1942) relative emulsion viscosity versus water fraction: the "medium"
# emulsion curve (within ~10 % of the fits of Hall 1992 and Silva et al. 2022 for water
# fractions 0.2-0.6). Woelflin's data end at 0.6; the 0.7 entry is never used.
_WOELFLIN_FW: Final = np.array([0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7])
_WOELFLIN_VR: Final = np.array([1.0, 1.2, 2.0, 3.0, 4.2, 8.0, 15.0, 46.0])
# Inversion to water-continuous: end of Woelflin's data (60 % brine), within the 60-70 %
# given by Brill & Beggs (1991).
_WOELFLIN_INVERSION: Final = 0.60
_WOELFLIN_FW_POINTS: Final[tuple[float, ...]] = tuple(_WOELFLIN_FW.tolist())
_WOELFLIN_VR_POINTS: Final[tuple[float, ...]] = tuple(_WOELFLIN_VR.tolist())
"""The same curve as floats, for one state (:func:`rodlift._interp.interp1_point`)."""


def _volumetric_field(mu_o: FloatOrArray, mu_w: FloatOrArray, fw: FloatOrArray) -> FloatOrArray:
    """Volume-fraction weighted viscosity of oil and water."""
    return mu_o * (1.0 - fw) + mu_w * fw


def _woelflin_field(
    mu_o: FloatOrArray, mu_w: FloatOrArray, fw: FloatOrArray, vr: FloatOrArray
) -> tuple[FloatOrArray, FloatOrArray]:
    """Viscosity of the emulsion, and of the liquid beyond the inversion.

    ``vr`` is the relative viscosity of the emulsion, read at the water fraction ``fw``
    or at the inversion, whichever is lower. The first value holds up to the inversion
    and the second beyond it.
    """
    mu_em = vr * mu_o
    per = (1.0 - fw) / (1.0 - _WOELFLIN_INVERSION)
    return mu_em, mu_em * per + mu_w * (1.0 - per)


def _viscosity_point(method: str, mu_o: float, mu_w: float, fw: float) -> float:
    """:func:`liquid_viscosity` for one state, Pa·s, with the same bits.

    Not finite where the arrays have something to say that floats do not (NumPy warns
    of an overflow and of an undefined operation), which is left to them.
    """
    if method == "volumetric":
        return float(_volumetric_field(mu_o, mu_w, fw))
    below = _WOELFLIN_INVERSION if fw > _WOELFLIN_INVERSION else fw
    vr = interp1_point(below, _WOELFLIN_FW_POINTS, _WOELFLIN_VR_POINTS)
    emulsion, beyond = _woelflin_field(mu_o, mu_w, fw, vr)
    if not (math.isfinite(emulsion) and math.isfinite(beyond)):
        return math.nan
    return float(beyond if fw > _WOELFLIN_INVERSION else emulsion)


@overload
def liquid_viscosity(
    oil_viscosity: float,
    water_viscosity: float,
    water_fraction: float,
    *,
    method: LiquidViscosityMethod = ...,
) -> float: ...
@overload
def liquid_viscosity(
    oil_viscosity: ArrayLike,
    water_viscosity: ArrayLike,
    water_fraction: ArrayLike,
    *,
    method: LiquidViscosityMethod = ...,
) -> FloatArray: ...
def liquid_viscosity(
    oil_viscosity: ArrayLike,
    water_viscosity: ArrayLike,
    water_fraction: ArrayLike,
    *,
    method: LiquidViscosityMethod = "volumetric",
) -> FloatOrArray:
    """Viscosity of an oil-water mixture, Pa·s.

    Parameters
    ----------
    oil_viscosity, water_viscosity
        Phase viscosities, Pa·s.
    water_fraction
        Volume fraction of water in the liquid (0-1).
    method
        * ``"volumetric"`` – volume-fraction weighted average (no emulsion).
        * ``"woelflin"`` – water-in-oil emulsion after Woelflin [Woelflin1942]_ (his
          "medium" emulsion curve, as reproduced in [Hall1992]_ and [Silva2022]_) up to a
          water fraction of 0.60, the end of his data and within the 60-70 % inversion
          range given by Brill & Beggs (1991); above that, a linear blend between the
          emulsion viscosity at 0.60 and pure water (a modelling choice).

    Returns
    -------
    float or ndarray
        Mixture viscosity, Pa·s.

    Raises
    ------
    InvalidInputError
        If ``oil_viscosity`` or ``water_viscosity`` is not positive and finite, if
        ``water_fraction`` is not within 0 to 1, if their shapes do not go together, or if
        ``method`` is unknown.

    Examples
    --------
    >>> from rodlift.pvt import liquid
    >>> round(liquid.liquid_viscosity(5e-3, 0.5e-3, 0.3) * 1e3, 3)
    3.65
    >>> round(liquid.liquid_viscosity(5e-3, 0.5e-3, 0.3, method="woelflin") * 1e3, 3)
    15.0
    """
    require_arguments(
        oil_viscosity=oil_viscosity, water_viscosity=water_viscosity, water_fraction=water_fraction
    )
    return _liquid_viscosity(oil_viscosity, water_viscosity, water_fraction, method=method)


def _liquid_viscosity(
    oil_viscosity: ArrayLike,
    water_viscosity: ArrayLike,
    water_fraction: ArrayLike,
    *,
    method: LiquidViscosityMethod = "volumetric",
) -> FloatOrArray:
    """:func:`liquid_viscosity` without the checks of its inputs, for the package.

    The functions of the package that evaluate a fluid many times check its state
    once, and call this.
    """
    method = resolve("liquid viscosity", method, LiquidViscosityMethod)
    name: str = method
    if (
        is_one_number(oil_viscosity)
        and is_one_number(water_viscosity)
        and is_one_number(water_fraction)
    ):  # one state: the same arithmetic without the arrays, so the same bits
        single = _viscosity_point(
            name, float(oil_viscosity), float(water_viscosity), float(water_fraction)
        )
        if math.isfinite(single):
            return single
    mu_o, mu_w, fw = (
        as_array(oil_viscosity, "oil_viscosity"),
        as_array(water_viscosity, "water_viscosity"),
        as_array(water_fraction, "water_fraction"),
    )
    if name == "volumetric":
        return to_output(as_array(_volumetric_field(mu_o, mu_w, fw)))
    if name == "woelflin":
        vr = interp1(np.minimum(fw, _WOELFLIN_INVERSION), _WOELFLIN_FW, _WOELFLIN_VR)
        mu_em, blended = _woelflin_field(mu_o, mu_w, fw, vr)
        return to_output(np.where(fw > _WOELFLIN_INVERSION, blended, mu_em))
    msg = f"unknown liquid viscosity method: {method!r}"  # pragma: no cover - checked on entry
    raise InvalidInputError(msg)  # pragma: no cover


# Baker & Swerdloff pressure correction (% of the atmospheric value) vs pressure [psia].
_BS_P: Final = np.array([0.0, 200.0, 400.0, 600.0, 1000.0, 1400.0, 2200.0, 2800.0])
_BS_PCT: Final = np.array([100.0, 86.0, 73.0, 63.0, 48.0, 37.0, 20.0, 12.0])
_MIN_GAS_OIL_TENSION: Final = 1.0
"""Lowest gas-oil surface tension, dyn/cm (see :func:`gas_oil_surface_tension`)."""
# Hough et al. water-gas surface tension [dyn/cm] at 74 °F and 280 °F vs pressure [psia].
_HR_P: Final = np.array(
    [0.0, 1000.0, 2000.0, 3000.0, 4000.0, 5000.0, 6000.0, 7000.0, 8000.0, 9000.0]
)
_HR_74: Final = np.array([75.0, 63.0, 59.0, 57.0, 54.0, 52.0, 52.0, 51.0, 50.0, 49.0])
_HR_280: Final = np.array([53.0, 46.0, 40.0, 33.0, 26.0, 21.0, 21.0, 22.0, 23.0, 24.0])
_BS_P_POINTS: Final[tuple[float, ...]] = tuple(_BS_P.tolist())
_BS_PCT_POINTS: Final[tuple[float, ...]] = tuple(_BS_PCT.tolist())
_HR_P_POINTS: Final[tuple[float, ...]] = tuple(_HR_P.tolist())
_HR_74_POINTS: Final[tuple[float, ...]] = tuple(_HR_74.tolist())
_HR_280_POINTS: Final[tuple[float, ...]] = tuple(_HR_280.tolist())
"""The same charts as floats, for one state (:func:`rodlift._interp.interp1_point`)."""


def _gas_oil_field(tc: FloatOrArray, api: FloatOrArray, pct: FloatOrArray) -> FloatOrArray:
    """Gas-oil surface tension of Baker & Swerdloff, dyn/cm, before its lower limit.

    ``tc`` is the temperature in °F, held within 68 to 100, and ``pct`` the percentage
    of the dead-oil value that the pressure leaves.
    """
    s68 = 39.0 - 0.2571 * api
    s100 = 37.5 - 0.2571 * api
    s_dead = s68 - (tc - 68.0) * (s68 - s100) / 32.0
    return s_dead * pct / 100.0


def _gas_water_field(tc: FloatOrArray, s74: FloatOrArray, s280: FloatOrArray) -> FloatOrArray:
    """Gas-water surface tension of Hough et al., dyn/cm.

    ``tc`` is the temperature in °F, held within 74 to 280, and ``s74`` and ``s280`` the
    values of the two curves at the pressure.
    """
    return s74 + (tc - 74.0) * (s280 - s74) / 206.0


def _mixed_tension_field(fw: FloatOrArray, s_o: FloatOrArray, s_w: FloatOrArray) -> FloatOrArray:
    """Volume-fraction weighted surface tension of oil and water against the gas."""
    return (1.0 - fw) * s_o + fw * s_w


def _surface_tension_point(pressure: float, temperature: float, api: float, fw: float) -> float:
    """:func:`liquid_surface_tension` for one state, N/m, with the same bits.

    The equations are those of the functions above, with floats; the charts are read
    with :func:`rodlift._interp.interp1_point` and the limits are comparisons. Not finite
    where the arrays have something to say that floats do not (NumPy warns of an
    overflow and of an undefined operation), which is left to them.
    """
    p = pressure / units.PSI
    t = temperature * 1.8 - 459.67
    if not math.isfinite(p + t + api + fw):
        return math.nan
    tc = 68.0 if t < 68.0 else 100.0 if t > 100.0 else t
    s_o = _gas_oil_field(tc, api, interp1_point(p, _BS_P_POINTS, _BS_PCT_POINTS))
    if not math.isfinite(s_o):
        return math.nan
    s_o = _MIN_GAS_OIL_TENSION if s_o < _MIN_GAS_OIL_TENSION else s_o
    tc = 74.0 if t < 74.0 else 280.0 if t > 280.0 else t
    s_w = _gas_water_field(
        tc,
        interp1_point(p, _HR_P_POINTS, _HR_74_POINTS),
        interp1_point(p, _HR_P_POINTS, _HR_280_POINTS),
    )
    return float(_mixed_tension_field(fw, s_o * 1.0e-3, s_w * 1.0e-3))


@overload
def gas_oil_surface_tension(pressure: float, temperature: float, api: float) -> float: ...
@overload
def gas_oil_surface_tension(
    pressure: ArrayLike, temperature: ArrayLike, api: ArrayLike
) -> FloatArray: ...
def gas_oil_surface_tension(
    pressure: ArrayLike, temperature: ArrayLike, api: ArrayLike
) -> FloatOrArray:
    """Gas-oil surface tension from Baker & Swerdloff [BakerSwerdloff1956]_, N/m.

    The dead-oil value is interpolated between 68 °F and 100 °F (held constant outside
    that range) and reduced for dissolved gas with the pressure-correction chart, a
    percentage of the dead-oil value that falls with the pressure.

    The chart ends at 2,800 psia (19.3 MPa), with 12 %. Beyond it the percentage is
    continued along its last segment, which Brill & Beggs [BrillBeggs1991]_ (p. 2-65)
    allow as long as it stays positive, and the tension is not taken below 1 mN/m
    (1 dyn/cm): that is reached at about 3,400 psia (24 MPa). Gas and oil approach
    miscibility at high pressure, where the tension between them vanishes: the
    measurements that the same book shows (Fig. 2.39, after Katz et al.) give about
    1 mN/m at 3,000 psia and nothing above about 5,000 psia, and it quotes those authors
    for 2 mN/m or less from 3,000 psia up (p. 2-66). The flow correlations divide by the
    surface tension, so it is kept at this small value and not taken to zero.

    Parameters
    ----------
    pressure
        Absolute pressure, Pa.
    temperature
        Temperature, K.
    api
        Stock-tank oil gravity, °API.

    Returns
    -------
    float or ndarray
        Gas-oil surface tension, N/m; never below 0.001 (1 mN/m).

    Raises
    ------
    InvalidInputError
        If ``pressure``, ``temperature`` or ``api`` is not positive and finite, or if their
        shapes do not go together.

    Warns
    -----
    UnitsWarning
        If ``pressure`` is outside 5 kPa to 1 GPa, or ``temperature`` outside 200 to
        700 K: a value in other units than Pa and K.

    Examples
    --------
    >>> from rodlift import units
    >>> from rodlift.pvt import liquid
    >>> t = units.degf_to_k(180.0)
    >>> sigma = liquid.gas_oil_surface_tension(units.psi_to_pa([1700.0, 5000.0]), t, 33.0)
    >>> [round(v * 1e3, 2) for v in sigma.tolist()]
    [8.89, 1.0]
    """
    require_arguments(pressure=pressure, temperature=temperature, api=api)
    return _gas_oil_surface_tension(pressure, temperature, api)


def _gas_oil_surface_tension(
    pressure: ArrayLike, temperature: ArrayLike, api: ArrayLike
) -> FloatOrArray:
    """:func:`gas_oil_surface_tension` without the checks of its inputs, for the package.

    The functions of the package that evaluate a fluid many times check its state
    once, and call this.
    """
    p = as_array(units.pa_to_psi(as_array(pressure, "pressure")))
    t = as_array(units.k_to_degf(as_array(temperature, "temperature")))
    tc = np.clip(t, 68.0, 100.0)
    pct = interp1(p, _BS_P, _BS_PCT)  # continued along its last segment
    sigma = np.maximum(_gas_oil_field(tc, as_array(api, "api"), pct), _MIN_GAS_OIL_TENSION)
    return units.dyn_per_cm_to_n_per_m(sigma)


@overload
def gas_water_surface_tension(pressure: float, temperature: float) -> float: ...
@overload
def gas_water_surface_tension(pressure: ArrayLike, temperature: ArrayLike) -> FloatArray: ...
def gas_water_surface_tension(pressure: ArrayLike, temperature: ArrayLike) -> FloatOrArray:
    """Gas-water surface tension from Hough et al. [HoughRzasa1951]_, N/m.

    Linear in temperature between the 74 °F and 280 °F curves (held constant outside).

    Parameters
    ----------
    pressure
        Absolute pressure, Pa.
    temperature
        Temperature, K.

    Returns
    -------
    float or ndarray
        Gas-water surface tension, N/m.

    Raises
    ------
    InvalidInputError
        If ``pressure`` or ``temperature`` is not positive and finite, or if their shapes
        do not go together.

    Warns
    -----
    UnitsWarning
        If ``pressure`` is outside 5 kPa to 1 GPa, or ``temperature`` outside 200 to
        700 K: a value in other units than Pa and K.
    """
    require_arguments(pressure=pressure, temperature=temperature)
    return _gas_water_surface_tension(pressure, temperature)


def _gas_water_surface_tension(pressure: ArrayLike, temperature: ArrayLike) -> FloatOrArray:
    """:func:`gas_water_surface_tension` without the checks of its inputs, for the package.

    The functions of the package that evaluate a fluid many times check its state
    once, and call this.
    """
    p = as_array(units.pa_to_psi(as_array(pressure, "pressure")))
    t = as_array(units.k_to_degf(as_array(temperature, "temperature")))
    s74 = interp1(p, _HR_P, _HR_74)
    s280 = interp1(p, _HR_P, _HR_280)
    tc = np.clip(t, 74.0, 280.0)
    return units.dyn_per_cm_to_n_per_m(_gas_water_field(tc, s74, s280))


@overload
def liquid_surface_tension(
    pressure: float, temperature: float, api: float, water_fraction: float
) -> float: ...
@overload
def liquid_surface_tension(
    pressure: ArrayLike, temperature: ArrayLike, api: ArrayLike, water_fraction: ArrayLike
) -> FloatArray: ...
def liquid_surface_tension(
    pressure: ArrayLike, temperature: ArrayLike, api: ArrayLike, water_fraction: ArrayLike
) -> FloatOrArray:
    """Gas-liquid surface tension of an oil-water mixture, N/m.

    Volume-fraction weighted average of :func:`gas_oil_surface_tension` and
    :func:`gas_water_surface_tension`.

    Parameters
    ----------
    pressure
        Absolute pressure, Pa.
    temperature
        Temperature, K.
    api
        Stock-tank oil gravity, °API.
    water_fraction
        Volume fraction of water in the liquid (0-1).

    Returns
    -------
    float or ndarray
        Gas-liquid surface tension, N/m.

    Raises
    ------
    InvalidInputError
        If ``pressure``, ``temperature`` or ``api`` is not positive and finite, if
        ``water_fraction`` is not within 0 to 1, or if their shapes do not go together.

    Warns
    -----
    UnitsWarning
        If ``pressure`` is outside 5 kPa to 1 GPa, or ``temperature`` outside 200 to
        700 K: a value in other units than Pa and K.
    """
    require_arguments(
        pressure=pressure, temperature=temperature, api=api, water_fraction=water_fraction
    )
    return _liquid_surface_tension(pressure, temperature, api, water_fraction)


def _liquid_surface_tension(
    pressure: ArrayLike, temperature: ArrayLike, api: ArrayLike, water_fraction: ArrayLike
) -> FloatOrArray:
    """:func:`liquid_surface_tension` without the checks of its inputs, for the package.

    The functions of the package that evaluate a fluid many times check its state
    once, and call this.
    """
    if (
        is_one_number(pressure)
        and is_one_number(temperature)
        and is_one_number(api)
        and is_one_number(water_fraction)
    ):  # one state, as at each point of a traverse
        single = _surface_tension_point(
            float(pressure), float(temperature), float(api), float(water_fraction)
        )
        if math.isfinite(single):
            return single
    fw = as_array(water_fraction, "water_fraction")
    s_o = as_array(_gas_oil_surface_tension(pressure, temperature, api))
    s_w = as_array(_gas_water_surface_tension(pressure, temperature))
    return to_output(as_array(_mixed_tension_field(fw, s_o, s_w)))
