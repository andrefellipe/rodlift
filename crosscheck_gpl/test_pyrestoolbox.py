"""rodlift beside pyResToolbox, a package under the GNU General Public License.

`pyResToolbox <https://github.com/mwburgoyne/pyResToolbox>`_ (GPL-3.0-or-later), the
work of another author, has some of the published methods that rodlift has. This file
calls it through its public functions and compares the numbers. It is kept apart from
the tests of rodlift on purpose (see ``README.md`` beside it): it is not in the
distributions of rodlift, pyResToolbox is not in ``pyproject.toml`` or ``uv.lock``, and
the workflow ``crosscheck-gpl.yml`` installs it for the run alone.

pyResToolbox takes oil-field units (psia, °F, scf/STB, mD, ft, cP); rodlift takes SI.
*Public cross-checks* in ``docs/verification.md`` gives the numbers and the reasons.
"""

from __future__ import annotations

import math

import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st
from pyrestoolbox import gas as their_gas
from pyrestoolbox import oil as their_oil

from rodlift import units
from rodlift.inflow import CompositeIPR, VogelIPR, radial_productivity_index
from rodlift.pvt import gas, oil

# pyResToolbox warns, with a UserWarning, outside the range of the data of a correlation.
# The states below go beyond some of those ranges on purpose: the equations are compared,
# not their fit to an oil.
pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_MD = 9.869233e-16  # m², one millidarcy
_STB_PER_DAY = 0.158987294928 / 86400.0  # m³/s


def _log_uniform(lo: float, hi: float) -> st.SearchStrategy[float]:
    return st.floats(math.log(lo), math.log(hi)).map(math.exp)


# Oils from heavy to light with their gases, at the temperatures and pressures of wells.
api_gravities = st.floats(15.0, 50.0)
gas_gravities = st.floats(0.56, 1.2)
temperatures = st.floats(290.0, 420.0)  # K
gas_oil_ratios = _log_uniform(2.0, 400.0)  # m³/m³
pressures = _log_uniform(3e5, 4e7)  # Pa


@settings(max_examples=300, deadline=None)
@given(
    ppr=_log_uniform(0.01, 30.0).filter(lambda value: value < 30.0),
    tpr=st.floats(1.05, 3.0, exclude_min=True),
)
@example(ppr=2.0, tpr=1.5)
@example(ppr=1.6127743594022221, tpr=1.07676838172341)  # 2.1e-6 apart, the most of a trial
def test_z_factor_of_dranchuk_and_abou_kassem(ppr: float, tpr: float) -> None:
    # The pseudo-critical properties are given to pyResToolbox, so that the equation of
    # state alone is compared. It steps in the reduced density by Newton's method until
    # a step is shorter than 1e-6; rodlift brackets the root and takes it to rounding.
    # Below Tpr = 1.05 pyResToolbox warns (its range of calibration), and near the critical
    # point of the equation its root is less exact: at ppr = 1.097, Tpr = 1.0221 its z is
    # higher than rodlift's by 3.3e-4 of it, where petropt agrees with rodlift to 1e-13
    # (tests/crosscheck/test_crosscheck_petropt.py goes down to 1.022).
    t_pc, p_pc = 400.0, 660.0  # °R and psia: any pair, they only scale the state
    theirs = their_gas.gas_z(
        p=ppr * p_pc, sg=0.7, degf=tpr * t_pc - 459.67, zmethod="DAK", tc=t_pc, pc=p_pc
    )
    assert gas.z_factor_dranchuk_abou_kassem(ppr, tpr) == pytest.approx(float(theirs), rel=1e-5)


def _lee_other_constants(t_r: float, molar_mass: float, rho_gcc: float) -> float:
    """Lee, Gonzalez & Eakin's viscosity, cp, with the constants of McCain (1990).

    Eqs. B-26 to B-29 of *The Properties of Petroleum Fluids*, 2nd ed.: the temperature
    in °R, the molar mass in g/mol and the density in g/cm³.
    """
    a = (9.379 + 0.01607 * molar_mass) * t_r**1.5 / (209.2 + 19.26 * molar_mass + t_r)
    b = 3.448 + 986.4 / t_r + 0.01009 * molar_mass
    c = 2.447 - 0.2224 * b
    return float(1.0e-4 * a * math.exp(b * rho_gcc**c))


@settings(max_examples=300, deadline=None)
@given(pressure=pressures, temperature=temperatures, gas_sg=gas_gravities)
@example(pressure=2e7, temperature=350.0, gas_sg=0.75)
@example(pressure=5064489.0, temperature=290.33, gas_sg=1.1706)  # a dense gas: 7.9 % below
def test_gas_viscosity_of_lee_gonzalez_and_eakin(
    pressure: float, temperature: float, gas_sg: float
) -> None:
    z = gas.z_factor(pressure, temperature, gas_sg)
    assume(math.isfinite(z))
    theirs = float(
        their_gas.gas_ug(
            p=units.pa_to_psi(pressure), sg=gas_sg, degf=units.k_to_degf(temperature), zee=z
        )
    )
    # The correlation is in print with two sets of constants. pyResToolbox has the set
    # that McCain gives: at rodlift's density of the gas, that set gives its number.
    rho_gcc = gas.gas_density(pressure, temperature, gas_sg, z) * 1.0e-3
    other = _lee_other_constants(units.k_to_degr(temperature), 28.97 * gas_sg, rho_gcc)
    assert other == pytest.approx(theirs, rel=1e-5)
    # rodlift has the rounded set (9.4, 0.02, 209, 19, 3.5, 986, 0.01, 2.4, 0.2), and the
    # two sets are apart by what follows: the most for a heavy, dense gas.
    ours = units.pa_s_to_cp(gas.gas_viscosity_lee(pressure, temperature, gas_sg, z))
    assert -0.09 < ours / theirs - 1.0 < 0.03


@settings(max_examples=300, deadline=None)
@given(rs=gas_oil_ratios, temperature=temperatures, api=api_gravities, gas_sg=gas_gravities)
@example(rs=100.0, temperature=350.0, api=35.0, gas_sg=0.75)
def test_bubble_point_of_standing(rs: float, temperature: float, api: float, gas_sg: float) -> None:
    theirs = their_oil.oil_pbub(
        api=api,
        degf=units.k_to_degf(temperature),
        rsb=units.m3_per_m3_to_scf_per_stb(rs),
        sg_g=gas_sg,
        pbmethod="STAN",
    )
    # pyResToolbox returns no less than the standard pressure, whatever the correlation
    # gives for a heavy, hot oil with little gas.
    assume(theirs > 14.7)
    ours = oil.bubble_point_pressure(rs, temperature, api, gas_sg, method="standing")
    assert ours == pytest.approx(units.psi_to_pa(theirs), rel=1e-10)


@settings(max_examples=300, deadline=None)
@given(
    rs_bubble=gas_oil_ratios,
    fraction=st.floats(0.05, 1.0),
    temperature=temperatures,
    api=api_gravities,
    gas_sg=gas_gravities,
)
@example(rs_bubble=100.0, fraction=0.5, temperature=350.0, api=35.0, gas_sg=0.75)
def test_solution_gor_of_standing(
    rs_bubble: float, fraction: float, temperature: float, api: float, gas_sg: float
) -> None:
    # pyResToolbox scales Standing's curve to pass through a given bubble point. Given
    # the bubble point of the correlation itself, the scale is 1 and the curve is
    # Standing's.
    bubble_point = oil.bubble_point_pressure(rs_bubble, temperature, api, gas_sg, method="standing")
    pressure = fraction * bubble_point
    assume(pressure > 1.1e5)
    theirs = their_oil.oil_rs(
        api=api,
        degf=units.k_to_degf(temperature),
        sg_sp=gas_sg,
        p=units.pa_to_psi(pressure),
        pb=units.pa_to_psi(bubble_point),
        rsb=units.m3_per_m3_to_scf_per_stb(rs_bubble),
        rsmethod="STAN",
        pbmethod="STAN",
    )
    ours = oil.solution_gor(pressure, temperature, api, gas_sg, method="standing")
    assert ours == pytest.approx(units.scf_per_stb_to_m3_per_m3(theirs), rel=1e-10)


@settings(max_examples=300, deadline=None)
@given(rs=gas_oil_ratios, temperature=temperatures, api=api_gravities, gas_sg=gas_gravities)
@example(rs=100.0, temperature=350.0, api=35.0, gas_sg=0.75)
def test_saturated_oil_fvf_of_standing(
    rs: float, temperature: float, api: float, gas_sg: float
) -> None:
    # Below the bubble point pyResToolbox takes the gas-oil ratio that it is given: the
    # pressures and the ratio at the bubble point only say that the oil is saturated.
    rs_field = units.m3_per_m3_to_scf_per_stb(rs)
    theirs = their_oil.oil_bo(
        p=1000.0,
        pb=2000.0,
        degf=units.k_to_degf(temperature),
        rs=rs_field,
        rsb=1.5 * rs_field,
        sg_o=units.api_to_sg(api),
        sg_g=gas_sg,
        bomethod="STAN",
    )
    # For a cold, heavy oil with little gas the correlation gives less than 1. rodlift
    # holds the factor at 1 there, and pyResToolbox goes on with the value.
    assume(theirs >= 1.0)
    ours = oil.saturated_oil_fvf(rs, temperature, api, gas_sg, method="standing")
    assert ours == pytest.approx(theirs, rel=1e-12)


@settings(max_examples=300, deadline=None)
@given(rs=gas_oil_ratios, temperature=temperatures, api=api_gravities)
@example(rs=100.0, temperature=350.0, api=35.0)
def test_oil_viscosity_of_beggs_and_robinson(rs: float, temperature: float, api: float) -> None:
    # Below the bubble point: the viscosity of the gas-free oil and that of the oil with
    # its gas, in one call of pyResToolbox.
    theirs = their_oil.oil_viso(
        p=1000.0,
        api=api,
        degf=units.k_to_degf(temperature),
        pb=2000.0,
        rs=units.m3_per_m3_to_scf_per_stb(rs),
    )
    # pyResToolbox holds the viscosity at 0.01 cp or above.
    assume(theirs > 0.01)
    dead = oil.dead_oil_viscosity(temperature, api, method="beggs_robinson")
    ours = oil.live_oil_viscosity(dead, rs, method="beggs_robinson")
    assert units.pa_s_to_cp(ours) == pytest.approx(theirs, rel=1e-10)


# A layer and a well in oil-field units, as pyResToolbox takes them.
permeabilities = _log_uniform(1.0, 2000.0)  # mD
thicknesses = _log_uniform(3.0, 300.0)  # ft
viscosities = _log_uniform(0.3, 50.0)  # cp
volume_factors = st.floats(1.0, 2.0)
wellbore_radii = st.floats(0.2, 0.6)  # ft
drainage_radii = _log_uniform(300.0, 5000.0)  # ft
skins = st.floats(-2.0, 10.0)


@settings(max_examples=300, deadline=None)
@given(
    permeability=permeabilities,
    thickness=thicknesses,
    viscosity=viscosities,
    volume_factor=volume_factors,
    wellbore_radius=wellbore_radii,
    drainage_radius=drainage_radii,
    skin=skins,
)
@example(
    permeability=50.0,
    thickness=30.0,
    viscosity=2.0,
    volume_factor=1.2,
    wellbore_radius=0.33,
    drainage_radius=1000.0,
    skin=2.0,
)
def test_productivity_index_of_radial_flow(
    permeability: float,
    thickness: float,
    viscosity: float,
    volume_factor: float,
    wellbore_radius: float,
    drainage_radius: float,
    skin: float,
) -> None:
    # pyResToolbox has the pseudo-steady state, ln(re/rw) − 0.75 + S, and rodlift the
    # steady state, ln(re/rw) + s: the same number with s = S − 0.75.
    reservoir, flowing = 3000.0, 2000.0  # psia
    rate = their_oil.oil_rate_radial(
        k=permeability,
        h=thickness,
        pr=reservoir,
        pwf=flowing,
        r_w=wellbore_radius,
        r_ext=drainage_radius,
        uo=viscosity,
        bo=volume_factor,
        S=skin,
    )
    theirs = float(rate) * _STB_PER_DAY / units.psi_to_pa(reservoir - flowing)
    ours = radial_productivity_index(
        permeability=permeability * _MD,
        thickness=units.ft_to_m(thickness),
        viscosity=units.cp_to_pa_s(viscosity),
        volume_factor=volume_factor,
        drainage_radius=units.ft_to_m(drainage_radius),
        wellbore_radius=units.ft_to_m(wellbore_radius),
        skin=skin - 0.75,
    )
    # pyResToolbox has the constant of the oil-field form rounded to 0.00708. It is
    # 0.0070819 from the units, 0.027 % more.
    assert ours / theirs - 1.0 == pytest.approx(2.655e-4, abs=1e-6)


@settings(max_examples=300, deadline=None)
@given(
    reservoir=st.floats(500.0, 6000.0),
    drawdown=st.floats(0.001, 0.995),
    bubble_point=st.floats(100.0, 7000.0),
)
@example(reservoir=3000.0, drawdown=0.6, bubble_point=2000.0)  # the test below the bubble point
@example(reservoir=3000.0, drawdown=0.2, bubble_point=2000.0)  # above it
@example(reservoir=1500.0, drawdown=0.6, bubble_point=2000.0)  # a saturated reservoir
def test_inflow_of_vogel_below_the_bubble_point(
    reservoir: float, drawdown: float, bubble_point: float
) -> None:
    # pyResToolbox has a straight line down to the bubble point and Vogel's curve below
    # it, and Vogel's curve alone for a reservoir at or below the bubble point: rodlift's
    # composite curve without water, and its curve of Vogel.
    flowing = reservoir * (1.0 - drawdown)
    layer = {"k": 50.0, "h": 30.0, "r_w": 0.33, "r_ext": 1000.0, "uo": 2.0, "bo": 1.2}
    index = float(their_oil.oil_rate_radial(pr=reservoir, pwf=reservoir - 1.0, **layer))
    theirs = float(
        their_oil.oil_rate_radial(pr=reservoir, pwf=flowing, vogel=True, pb=bubble_point, **layer)
    )
    # The rates stay in STB/d and the pressures in psia: the curves have no unit of their own.
    if reservoir > bubble_point:
        ours = CompositeIPR(reservoir, index, bubble_point=bubble_point).rate(flowing)
    else:
        ours = VogelIPR(reservoir, index * reservoir / 1.8).rate(flowing)
    assert ours == pytest.approx(theirs, rel=1e-9)
