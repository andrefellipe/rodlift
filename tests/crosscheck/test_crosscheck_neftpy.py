"""Cross-checks against neftpy: properties of the gas and of the oil.

`neftpy <https://github.com/unifloc/neftpy>`_ (BSD 3-Clause licence), the work of other
authors, has correlations of fluid properties. Its functions take metric units (MPa, K,
m³/m³, cP) and the specific gravity of the oil; rodlift takes SI and the API gravity. Each
test compares one correlation that both packages have in the same form, and says what
differs where the two do not agree to rounding. *Public cross-checks* in
``docs/verification.md`` gives the numbers, and names the functions of neftpy that are
another form of a correlation and are not compared.

The tests run where the package is installed (``uv run --group crosscheck pytest
tests/crosscheck``) and are skipped where it is not.
"""

from __future__ import annotations

import math
import warnings

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from rodlift import units
from rodlift.exceptions import CorrelationRangeWarning
from rodlift.pvt import gas, oil

neftpy_gas = pytest.importorskip("neftpy.upvt_gas")
neftpy_oil = pytest.importorskip("neftpy.upvt_oil")

MPA = 1e6  # Pa


def _log_uniform(lo: float, hi: float) -> st.SearchStrategy[float]:
    return st.floats(math.log(lo), math.log(hi)).map(math.exp)


# Oils from heavy to light with their gases, at the temperatures and pressures of wells.
api_gravities = st.floats(15.0, 50.0)
gas_gravities = st.floats(0.56, 1.2)
temperatures = st.floats(295.0, 419.0)  # K: the data of Beggs & Robinson are from 294.3 to 419.3
gas_oil_ratios = _log_uniform(2.0, 400.0)  # m³/m³
pressures = _log_uniform(3e5, 4e7)  # Pa
z_factors = st.floats(0.3, 1.2)


# --------------------------------------------------------------------------- #
# Gas
# --------------------------------------------------------------------------- #


@settings(max_examples=200, deadline=None)
@given(
    ppr=_log_uniform(0.01, 30.0).filter(lambda value: value < 30.0),
    tpr=st.floats(1.05, 3.0, exclude_min=True),
)
@example(ppr=2.0, tpr=1.5)
@example(ppr=1.5, tpr=1.0501)  # near the critical point, where z changes fastest
@example(ppr=29.9, tpr=3.0)
def test_z_factor_of_dranchuk_and_abou_kassem(ppr: float, tpr: float) -> None:
    # One equation of state and two ways to its root: neftpy looks for z by bisection
    # between 0.1 and 5, to an absolute 2e-12. At a reduced temperature of 1.05 and below
    # it holds the temperature at 1.05, so the comparison is above that.
    theirs = float(neftpy_gas.unf_zfactor_DAK(ppr, tpr))
    assert gas.z_factor_dranchuk_abou_kassem(ppr, tpr) == pytest.approx(theirs, rel=1e-9)


def _same_gas(gas_sg: float) -> float:
    """The specific gravity that gives neftpy the molar mass rodlift has for ``gas_sg``.

    rodlift takes 28.97 g/mol for air and neftpy 28.966: at the same gravity the molar
    masses of the two packages differ by 0.014 %.
    """
    return gas_sg * gas.AIR_MOLAR_MASS / float(neftpy_gas.M_AIR_KGMOL)


@settings(max_examples=200, deadline=None)
@given(pressure=pressures, temperature=temperatures, gas_sg=gas_gravities, z=z_factors)
@example(pressure=2e7, temperature=350.0, gas_sg=0.75, z=0.85)
def test_gas_density(pressure: float, temperature: float, gas_sg: float, z: float) -> None:
    # The law of real gases, with the z-factor given. What is compared is the molar gas
    # constant: rodlift has its first ten digits, 8.314462618 J/(mol K), and neftpy takes
    # that of SciPy, which has all of them in its recent versions: 2e-11 apart.
    theirs = float(neftpy_gas.unf_rho_gas_z_kgm3(pressure / MPA, temperature, _same_gas(gas_sg), z))
    assert gas.gas_density(pressure, temperature, gas_sg, z) == pytest.approx(theirs, rel=1e-9)


@settings(max_examples=200, deadline=None)
@given(pressure=pressures, temperature=temperatures, gas_sg=gas_gravities, z=z_factors)
@example(pressure=2e7, temperature=350.0, gas_sg=0.75, z=0.85)
def test_gas_viscosity_of_lee_gonzalez_and_eakin(
    pressure: float, temperature: float, gas_sg: float, z: float
) -> None:
    # The same constants in both packages, and the density of the gas from the z-factor
    # that is given. (neftpy has a second function, written in the density, with another
    # set of constants: that one is not compared.)
    theirs = neftpy_gas.unf_mu_gas_Lee_z_cP(pressure / MPA, temperature, _same_gas(gas_sg), z)
    ours = gas.gas_viscosity_lee(pressure, temperature, gas_sg, z)
    assert ours == pytest.approx(units.cp_to_pa_s(float(theirs)), rel=1e-8)


# --------------------------------------------------------------------------- #
# Oil
# --------------------------------------------------------------------------- #


@settings(max_examples=200, deadline=None)
@given(rs=gas_oil_ratios, temperature=temperatures, api=api_gravities, gas_sg=gas_gravities)
@example(rs=100.0, temperature=350.0, api=35.0, gas_sg=0.75)
@example(rs=2.7, temperature=295.0, api=43.0, gas_sg=1.0)  # below standard pressure
def test_bubble_point_and_solution_gor_of_glaso(
    rs: float, temperature: float, api: float, gas_sg: float
) -> None:
    theirs = MPA * float(
        neftpy_oil.unf_pb_Glaso_MPaa(temperature, rs, units.api_to_sg(api), gas_sg)
    )
    # rodlift returns no less than standard pressure, the bubble point of an oil without gas.
    ours = oil.bubble_point_pressure(rs, temperature, api, gas_sg, method="glaso")
    assert ours == pytest.approx(max(theirs, units.P_STANDARD), rel=1e-10)
    # Glasø's correlation is written for the bubble point. rodlift's solution gas-oil ratio
    # is its inverse: at the bubble point of neftpy it is the ratio that neftpy started from.
    back = oil.solution_gor(theirs, temperature, api, gas_sg, method="glaso")
    assert back == pytest.approx(rs, rel=1e-9)


@settings(max_examples=200, deadline=None)
@given(rs=gas_oil_ratios, temperature=temperatures, api=api_gravities, gas_sg=gas_gravities)
@example(rs=100.0, temperature=350.0, api=35.0, gas_sg=0.75)
def test_oil_formation_volume_factor_of_standing_and_of_glaso(
    rs: float, temperature: float, api: float, gas_sg: float
) -> None:
    gamma_oil = units.api_to_sg(api)
    theirs = float(neftpy_oil.unf_bo_saturated_Standing_m3m3(temperature, rs, gamma_oil, gas_sg))
    ours = oil.saturated_oil_fvf(rs, temperature, api, gas_sg, method="standing")
    assert ours == pytest.approx(theirs, rel=1e-12)
    theirs = float(neftpy_oil.unf_bo_saturated_Glaso_m3m3(temperature, rs, gamma_oil, gas_sg))
    ours = oil.saturated_oil_fvf(rs, temperature, api, gas_sg, method="glaso")
    assert ours == pytest.approx(theirs, rel=1e-12)


@settings(max_examples=200, deadline=None)
@given(
    pressure=pressures,
    temperature=temperatures,
    api=api_gravities,
    gas_sg=gas_gravities,
    rs=gas_oil_ratios,
)
@example(pressure=2e7, temperature=350.0, api=35.0, gas_sg=0.75, rs=100.0)
@example(pressure=2e7, temperature=300.0, api=15.0, gas_sg=1.1, rs=5.0)  # negative
def test_oil_compressibility_of_vazquez_and_beggs(
    pressure: float, temperature: float, api: float, gas_sg: float, rs: float
) -> None:
    # rodlift corrects the gravity of the gas to a separator at 100 psig, as the correlation
    # asks; neftpy takes the gravity as it is. With the separator of rodlift's default, at
    # that pressure, the correction is none and the two are the same expression.
    theirs = float(
        neftpy_oil.unf_compressibility_oil_VB_1Mpa(
            pressure / MPA, temperature, rs, units.api_to_sg(api), gas_sg
        )
    )
    with warnings.catch_warnings():
        # A heavy, cool oil with little gas is outside the data: the expression is negative
        # there, and both packages return it (rodlift with a warning).
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        ours = oil.oil_compressibility(pressure, temperature, api, gas_sg, rs)
    # The numerator is a sum of terms of both signs, each of some thousands. Where they
    # cancel, the last digits of the two sums differ: hence the absolute part, which is
    # 1e-10 of a numerator of one thousand.
    assert ours == pytest.approx(theirs / MPA, rel=1e-9, abs=1e-12 / pressure)


@settings(max_examples=200, deadline=None)
@given(temperature=temperatures, api=api_gravities, rs=gas_oil_ratios)
@example(temperature=350.0, api=35.0, rs=100.0)
def test_oil_viscosity_of_beggs_and_robinson(temperature: float, api: float, rs: float) -> None:
    # The oil without gas, then the oil with its gas from the value of rodlift. (neftpy has
    # the first in two forms: the other one is half a percent away, and is not compared.)
    theirs = float(neftpy_oil.unf_viscosity_deadoil_Beggs_cP(temperature, units.api_to_sg(api)))
    dead = oil.dead_oil_viscosity(temperature, api, method="beggs_robinson")
    assert dead == pytest.approx(units.cp_to_pa_s(theirs), rel=1e-10)
    theirs = float(neftpy_oil.unf_viscosity_saturatedoil_Beggs_cP(units.pa_s_to_cp(dead), rs))
    live = oil.live_oil_viscosity(dead, rs, method="beggs_robinson")
    assert live == pytest.approx(units.cp_to_pa_s(theirs), rel=1e-10)


@settings(max_examples=200, deadline=None)
@given(
    saturated_viscosity=_log_uniform(2e-4, 1.0),
    bubble_point=_log_uniform(1e6, 4e7),
    ratio=st.floats(1.0, 3.0),
)
@example(saturated_viscosity=1e-3, bubble_point=1.5e7, ratio=2.0)
@example(saturated_viscosity=1e-3, bubble_point=3e7, ratio=3.0)  # 90 MPa: the largest exponent
def test_undersaturated_oil_viscosity_of_vazquez_and_beggs(
    saturated_viscosity: float, bubble_point: float, ratio: float
) -> None:
    # The viscosity above the bubble point is that at the bubble point times (p/pb)^m, with
    # m = 2.6 p^1.187 10^(-3.9e-5 p - 5) in rodlift and 2.6 p^1.187 exp(-11.513 - 8.98e-5 p)
    # in neftpy (p in psia). The two are one expression with its constants rounded in two
    # ways: 5 ln 10 = 11.51293 and 3.9e-5 ln 10 = 8.98008e-5. They differ by 0.0075 % in m at
    # most. With m no more than 0.62, that is 0.0044 % of the viscosity at three times the
    # bubble point, the highest pressure here.
    pressure = ratio * bubble_point
    theirs = float(
        neftpy_oil.unf_viscosity_undersaturatedoil_VB_cP(
            pressure / MPA, bubble_point / MPA, units.pa_s_to_cp(saturated_viscosity)
        )
    )
    ours = oil.undersaturated_oil_viscosity(saturated_viscosity, pressure, bubble_point)
    assert ours == pytest.approx(units.cp_to_pa_s(theirs), rel=5e-5)
