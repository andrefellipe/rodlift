"""Cross-checks against petropt: Standing's correlations and the z-factor.

`petropt <https://pypi.org/project/petropt/>`_ (MIT licence), the work of other authors,
has Standing's bubble point and solution gas-oil ratio and the z-factor of Dranchuk &
Abou-Kassem. Its functions take oil-field units (psia, °F, scf/STB); rodlift takes SI.
*Public cross-checks* in ``docs/verification.md`` gives the numbers, and says why its oil
formation volume factor is not compared.

The tests run where the package is installed (``uv run --group crosscheck pytest
tests/crosscheck``) and are skipped where it is not.
"""

from __future__ import annotations

import math

import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st

from rodlift import units
from rodlift.pvt import gas, oil

correlations = pytest.importorskip("petropt.correlations")


def _log_uniform(lo: float, hi: float) -> st.SearchStrategy[float]:
    return st.floats(math.log(lo), math.log(hi)).map(math.exp)


# Oils from heavy to light with their gases, at the temperatures and pressures of wells.
api_gravities = st.floats(15.0, 50.0)
gas_gravities = st.floats(0.56, 1.2)
temperatures = st.floats(290.0, 420.0)  # K
gas_oil_ratios = _log_uniform(2.0, 400.0)  # m³/m³
pressures = _log_uniform(3e5, 4e7)  # Pa


@settings(max_examples=200, deadline=None)
@given(rs=gas_oil_ratios, temperature=temperatures, api=api_gravities, gas_sg=gas_gravities)
@example(rs=100.0, temperature=350.0, api=35.0, gas_sg=0.75)
def test_bubble_point_of_standing(rs: float, temperature: float, api: float, gas_sg: float) -> None:
    theirs = correlations.standing_bubble_point(
        api=api,
        gas_sg=gas_sg,
        temp=units.k_to_degf(temperature),
        rs=units.m3_per_m3_to_scf_per_stb(rs),
    )
    # petropt returns no less than 14.7 psia, whatever the correlation gives for a heavy,
    # hot oil with little gas.
    assume(theirs > 14.7)
    ours = oil.bubble_point_pressure(rs, temperature, api, gas_sg, method="standing")
    assert ours == pytest.approx(units.psi_to_pa(theirs), rel=1e-10)


@settings(max_examples=200, deadline=None)
@given(pressure=pressures, temperature=temperatures, api=api_gravities, gas_sg=gas_gravities)
@example(pressure=2e7, temperature=350.0, api=35.0, gas_sg=0.75)
@example(pressure=4e7, temperature=290.0, api=50.0, gas_sg=1.2)  # the most gas: 0.0136 % apart
def test_solution_gor_of_standing(
    pressure: float, temperature: float, api: float, gas_sg: float
) -> None:
    # Standing's correlation is written for the bubble point, with the gas-oil ratio to the
    # power 0.83. rodlift's solution gas-oil ratio is its inverse, with the power 1/0.83:
    # the bubble point of petropt at that ratio is the pressure that rodlift started from.
    temp = units.k_to_degf(temperature)
    ours = oil.solution_gor(pressure, temperature, api, gas_sg, method="standing")
    back = correlations.standing_bubble_point(
        api=api, gas_sg=gas_sg, temp=temp, rs=units.m3_per_m3_to_scf_per_stb(ours)
    )
    assert units.psi_to_pa(back) == pytest.approx(pressure, rel=1e-10)
    # The solution gas-oil ratio of petropt has the power 1.2048, which is 1/0.83 = 1.204819
    # rounded: its value is lower by the factor ``(Rs/γg)^0.000016``, 0.014 % at most here.
    theirs = correlations.standing_rs(
        pressure=units.pa_to_psi(pressure), temp=temp, api=api, gas_sg=gas_sg
    )
    assert ours == pytest.approx(units.scf_per_stb_to_m3_per_m3(theirs), rel=1.5e-4)
    assert ours >= units.scf_per_stb_to_m3_per_m3(theirs)


@settings(max_examples=200, deadline=None)
@given(
    ppr=_log_uniform(0.01, 30.0).filter(lambda value: value < 30.0),
    tpr=st.floats(1.022, 3.0, exclude_min=True),
)
@example(ppr=2.0, tpr=1.5)
@example(ppr=1.5, tpr=1.0501)
@example(ppr=1.097, tpr=1.0221)  # where z changes fastest, on the isotherm nearest 1.022
@example(ppr=29.9, tpr=3.0)
def test_z_factor_of_dranchuk_and_abou_kassem(ppr: float, tpr: float) -> None:
    # One equation of state and two ways to its root: petropt steps in the reduced density
    # by Newton's method, from that of an ideal gas, until a step is shorter than 1e-12.
    # From Tpr = 1.022 up, where rodlift does not warn, the equation has one root.
    theirs = correlations.dranchuk_z_factor(ppr, tpr)
    assert gas.z_factor_dranchuk_abou_kassem(ppr, tpr) == pytest.approx(theirs, rel=1e-9)
