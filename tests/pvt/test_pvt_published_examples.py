"""Published worked examples of fluid properties.

They are those of Brill & Mukherjee (1999), Appendix B, and of Brill & Beggs (1991),
Chapter 2.

Example B.1 of the first (pp. 117-118) works out the black-oil properties of a 33 °API oil
and its gas at 1,700 psia and 180 °F, one after another, each from an equation of the
appendix with its numbers written in. A step is compared in two ways where the book allows
it:

* with the result that the book prints, to the figures that it prints;
* with the expression that the book writes, evaluated in full. rodlift then differs only by
  the rounding of the numbers that the book carries from one step to the next (a gas
  gravity of 0.672, 460 for 459.67), which is why those tolerances are a few parts in ten
  thousand, and a constant of rodlift that was off by 1 % would not pass.

The surface tension of the example is in ``test_fluid_limits.py``.

Two charts of the appendix have an example printed on them, with the reading that it gives:
two tests compare the equations that rodlift has for those charts with the readings.

The appendix works no example for the correlations of Glasø and of Kartoatmodjo & Schmidt,
for Beal's viscosity or for the viscosity above the bubble point. The last tests evaluate
those equations as the appendix prints them, number by number, beside rodlift. Where the
tolerance is not that of the arithmetic, the docstring says which rounding of the book it
covers. One test builds a gas with nitrogen, carbon dioxide or hydrogen sulfide from the
properties of Table B-1.

Chapter 2 of Brill & Beggs (1991) follows one well through its examples: an oil of 30 °API
with a gas of gravity 0.8 and a water with 10 % of dissolved solids, at 2,625 psia and
200 °F (Examples 2.1, 2.3, 2.4 and 2.6), and a sour gas at 2,000 psia and 150 °F (Examples
2.5 and 2.7). Their numbers are readings of charts, and what the examples compute from the
readings. rodlift has those charts as tables or as fitted equations, and is compared with
both kinds of number, to the accuracy of a reading. Example 2.2, on the compressibility of
the oil, is in ``test_pvt_properties.py``.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from rodlift import units as u
from rodlift.pvt import BlackOil, Correlations, FluidProperties, gas, oil, water
from rodlift.pvt.oil import Separator

# The data of Example B.1 (p. 117).
PRESSURE = u.psi_to_pa(1700.0)
TEMPERATURE = float(u.degf_to_k(180.0))
API = 33.0
GAS_SG = 0.75  # of the gas of a separator at 14.7 psia and 60 °F
SEPARATOR = Separator(pressure=u.psi_to_pa(14.7), temperature=float(u.degf_to_k(60.0)))
GOR = u.scf_per_stb_to_m3_per_m3(1000.0)

# What the example finds and carries on (pp. 117-118).
RS = 281.0  # scf/STBO
GAS_SG_100 = 0.672  # the gravity of the gas at a separator of 100 psig
FREE_GAS_SG = 0.70
Z = 0.853
OIL_DENSITY = 47.61  # lbm/ft³
GAS_DENSITY = 5.88  # lbm/ft³


@pytest.fixture(scope="module")
def example() -> FluidProperties[float]:
    """The fluid of the example at its state, with the correlations that the example uses."""
    fluid = BlackOil(
        api=API,
        gas_sg=GAS_SG,
        gor=GOR,
        separator=SEPARATOR,
        correlations=Correlations(solution_gor="vazquez_beggs", oil_fvf="vazquez_beggs"),
    )
    return fluid.properties(PRESSURE, TEMPERATURE)


def test_example_b1_solution_gas_oil_ratio(example: FluidProperties[float]) -> None:
    """Vazquez & Beggs: Eq. B-9 for the gravity of the gas, Eq. B-8 for an oil above 30 °API."""
    gravity = 0.75 * (1.0 + 5.912e-5 * 33.0 * 60.0 * math.log10(14.7 / 114.7))
    assert gravity == pytest.approx(GAS_SG_100, abs=5e-4)  # "(0.75)(0.896) = 0.672"
    written = 0.0178 * 0.672 * 1700.0**1.187 * math.exp(23.931 * 33.0 / (180.0 + 460.0))
    assert written == pytest.approx(RS, abs=0.5)  # "= 281 scf/STBO"

    ours = u.m3_per_m3_to_scf_per_stb(example.rs)
    assert ours == pytest.approx(RS, abs=0.5)
    assert ours == pytest.approx(written, rel=3e-4)


def test_example_b1_oil_formation_volume_factor(example: FluidProperties[float]) -> None:
    """Vazquez & Beggs, Eq. B-18 with the coefficients of Table B-3 (p. 106).

    The example writes 4.677 × 10⁻⁴ for the first coefficient, which is the value of the
    table for oils of 30 °API and below. For this oil the table has 4.670 × 10⁻⁴, and
    rodlift follows the table. The two differ by 0.0002 in the factor; the terms that the
    example prints (0.131 and 0.067) are those of either.
    """
    rest = (180.0 - 60.0) * (33.0 / 0.672) * (1.1e-5 + 1.337e-9 * 281.0)
    of_the_table = 1.0 + 4.670e-4 * 281.0 + rest
    as_written = 1.0 + 4.677e-4 * 281.0 + rest
    assert as_written - 1.0 == pytest.approx(0.131 + 0.067, abs=1e-3)  # "1.0 + 0.131 + 0.067"
    assert as_written - of_the_table == pytest.approx(0.0002, abs=5e-6)

    at_the_rs_of_the_book = oil.saturated_oil_fvf(
        u.scf_per_stb_to_m3_per_m3(RS),
        TEMPERATURE,
        API,
        GAS_SG,
        method="vazquez_beggs",
        separator=SEPARATOR,
    )
    assert at_the_rs_of_the_book == pytest.approx(of_the_table, rel=5e-5)
    # The book prints the sum as 1.197 bbl/STBO; its three terms add up to 1.198.
    assert example.bo == pytest.approx(1.197, abs=1.5e-3)


def test_example_b1_gravities_of_the_dissolved_and_of_the_free_gas(
    example: FluidProperties[float],
) -> None:
    """Katz's chart, "From Fig. B-10, γ_gd = 0.88", and the balance of Eq. B-35: 0.70."""
    assert example.dissolved_gas_sg == pytest.approx(0.88, abs=5e-3)  # read from a chart
    written = (1000.0 * 0.75 - 281.0 * 0.88) / (1000.0 - 281.0)
    assert written == pytest.approx(FREE_GAS_SG, abs=5e-3)
    assert example.free_gas_sg == pytest.approx(FREE_GAS_SG, abs=5e-3)
    # The same balance with the numbers of rodlift: the gas that is not dissolved is free.
    rs = u.m3_per_m3_to_scf_per_stb(example.rs)
    balance = (1000.0 * 0.75 - rs * example.dissolved_gas_sg) / (1000.0 - rs)
    assert example.free_gas_sg == pytest.approx(balance, rel=1e-12)


def test_example_b1_oil_density(example: FluidProperties[float]) -> None:
    """Eq. B-30: "(53.66 + 3.36)/1.197 = 47.61 lbm/ft³" (the quotient is 47.64)."""
    written = (62.4 * 0.86 + 0.0136 * 281.0 * 0.88) / 1.197
    assert written == pytest.approx(OIL_DENSITY, rel=1e-3)
    assert example.oil_density / u.LBM_PER_FT3 == pytest.approx(OIL_DENSITY, rel=2e-3)


def test_example_b1_pseudo_critical_properties() -> None:
    """Standing's curves for the free gas, Eqs. B-61 and B-60: 669 psia and 389 °R."""
    pressure = 677.0 + 15.0 * 0.7 - 37.5 * 0.7**2
    temperature = 168.0 + 325.0 * 0.7 - 12.5 * 0.7**2
    assert pressure == pytest.approx(669.0, abs=0.5)
    assert temperature == pytest.approx(389.0, abs=0.5)
    ours = gas.pseudo_critical_properties(FREE_GAS_SG)
    assert u.pa_to_psi(ours.pressure) == pytest.approx(pressure, rel=1e-12)
    assert ours.temperature * 1.8 == pytest.approx(temperature, rel=1e-12)


def test_example_b1_gas_deviation_factor(example: FluidProperties[float]) -> None:
    """ "From Fig. B-22, Z = 0.853" at T_pr = 1.65 and p_pr = 2.54 (Standing & Katz's chart).

    rodlift has the equation of Dranchuk & Abou-Kassem, a fit of that chart: 0.858 at the
    two rounded numbers of the book, and 0.855 at its own (1.643 and 2.541).
    """
    reduced_temperature = (180.0 + 460.0) / 389.0
    reduced_pressure = 1700.0 / 669.0
    assert reduced_temperature == pytest.approx(1.65, abs=5e-3)
    assert reduced_pressure == pytest.approx(2.54, abs=5e-3)
    assert gas.z_factor_dranchuk_abou_kassem(2.54, 1.65) == pytest.approx(Z, rel=7e-3)
    assert example.z == pytest.approx(Z, rel=3e-3)


def test_example_b1_gas_volume_factor_and_density() -> None:
    """Eqs. B-69 and B-59 at the Z of the book: 0.0091 ft³/scf and 5.88 lbm/ft³."""
    volume_factor = 0.0283 * 0.853 * (180.0 + 460.0) / 1700.0
    assert volume_factor == pytest.approx(0.0091, abs=5e-5)
    # 0.0283 is 14.7/520 = 0.02827 to three figures, and 460 is 459.67: 0.12 % together.
    assert gas.gas_fvf(PRESSURE, TEMPERATURE, Z) == pytest.approx(volume_factor, rel=2e-3)

    density = 2.7 * 0.7 * 1700.0 / (0.853 * (180.0 + 460.0))
    assert density == pytest.approx(GAS_DENSITY, abs=6e-3)
    # 2.7 is 28.96/10.73 to two figures (p. 114), and rodlift has 28.97 and 10.7316.
    ours = gas.gas_density(PRESSURE, TEMPERATURE, FREE_GAS_SG, Z) / u.LBM_PER_FT3
    assert ours == pytest.approx(density, rel=1.5e-3)


def test_example_b1_oil_viscosity(example: FluidProperties[float]) -> None:
    """Beggs & Robinson: 2.56 cp without gas (Eq. B-37) and 0.97 cp with it (Eq. B-40)."""
    x = 10.0 ** (3.0324 - 0.02023 * 33.0) / 180.0**1.163
    assert x == pytest.approx(0.552, abs=5e-4)
    dead = 10.0**x - 1.0
    assert dead == pytest.approx(2.56, abs=5e-3)
    ours = oil.dead_oil_viscosity(TEMPERATURE, API, method="beggs_robinson")
    assert u.pa_s_to_cp(ours) == pytest.approx(dead, rel=1e-9)

    # "b = 5.44(281 + 150)^-0.338 = 0.7", and the viscosity with the rounded 2.56 and 0.7.
    exponent = 5.44 * (281.0 + 150.0) ** -0.338
    assert exponent == pytest.approx(0.7, abs=5e-4)
    live = 10.715 * (281.0 + 100.0) ** -0.515 * 2.56**0.7
    assert live == pytest.approx(0.97, abs=5e-3)
    ours = oil.live_oil_viscosity(
        u.cp_to_pa_s(2.56), u.scf_per_stb_to_m3_per_m3(RS), method="beggs_robinson"
    )
    assert u.pa_s_to_cp(ours) == pytest.approx(live, rel=2e-4)
    assert u.pa_s_to_cp(example.oil_viscosity) == pytest.approx(0.97, abs=5e-3)


def test_example_b1_gas_viscosity(example: FluidProperties[float]) -> None:
    """Lee et al., Eqs. B-71 and B-72: K = 128.7, X = 5.243, Y = 1.351 and 0.016 cp."""
    molar_mass = 28.97 * 0.7
    assert molar_mass == pytest.approx(20.28, abs=5e-3)
    k = (9.4 + 0.02 * 20.28) * 640.0**1.5 / (209.0 + 19.0 * 20.28 + 640.0)
    x = 3.5 + 986.0 / 640.0 + 0.01 * 20.28
    y = 2.4 - 0.2 * x
    assert k == pytest.approx(128.7, rel=1e-3)  # the quotient is 128.62
    assert x == pytest.approx(5.243, abs=5e-4)
    assert y == pytest.approx(1.351, abs=5e-4)
    written = 1e-4 * k * math.exp(x * (5.88 / 62.4) ** y)
    assert written == pytest.approx(0.016, abs=5e-4)

    # At the density of the book, which is that of its Z: rodlift has 459.67 for 460.
    ours = gas.gas_viscosity_lee(PRESSURE, TEMPERATURE, FREE_GAS_SG, Z)
    assert u.pa_s_to_cp(ours) == pytest.approx(written, rel=5e-4)
    assert u.pa_s_to_cp(example.gas_viscosity) == pytest.approx(0.016, abs=5e-4)


def test_bubble_point_of_the_example_on_standings_chart() -> None:
    """Fig. B-5 (p. 106), the example printed on Standing's chart.

    "Bubblepoint pressure at 200°F of liquid with a gas/oil ratio (GOR) of 350 ft³/bbl, a
    gas gravity of 0.75, and a tank-oil gravity of 30°API ... The required pressure is
    found to be 1,930 psia." The equation that rodlift has (Eq. B-17) is Standing's fit of
    that chart, and gives 1,890 psia: 2 % below the reading.
    """
    written = 18.2 * ((350.0 / 0.75) ** 0.83 * 10.0 ** (0.00091 * 200.0 - 0.0125 * 30.0) - 1.4)
    ours = oil.bubble_point_pressure(
        u.scf_per_stb_to_m3_per_m3(350.0), float(u.degf_to_k(200.0)), 30.0, 0.75, method="standing"
    )
    assert u.pa_to_psi(ours) == pytest.approx(written, rel=1e-9)
    assert u.pa_to_psi(ours) == pytest.approx(1930.0, rel=0.025)


def test_formation_volume_factor_of_the_example_on_standings_chart() -> None:
    """Fig. B-9 (p. 108), the example printed on Standing's chart.

    "Formation volume at 200°F of bubblepoint liquid with a GOR of 350 ft³/bbl, a gas gravity
    of 0.75, and a tank-oil gravity of 30°API ... The formation volume is found to be 1.22
    bbl/bbl of tank oil." rodlift has Standing's fit of the chart as Brill & Beggs (1991)
    print it (p. 2-7, with F on p. 2-8), which gives 1.228: 0.7 % above the reading.
    """
    f = 350.0 * math.sqrt(0.75 / (141.5 / (131.5 + 30.0))) + 1.25 * 200.0
    written = 0.972 + 0.000147 * f**1.175
    ours = oil.saturated_oil_fvf(
        u.scf_per_stb_to_m3_per_m3(350.0), float(u.degf_to_k(200.0)), 30.0, 0.75, method="standing"
    )
    assert ours == pytest.approx(written, rel=1e-9)
    assert ours == pytest.approx(1.22, rel=0.01)


# --------------------------------------------------------------------------- #
# Correlations that the appendix works no example for, as it prints them
# --------------------------------------------------------------------------- #

AT_100_PSIG = Separator(pressure=u.psi_to_pa(114.7), temperature=float(u.degf_to_k(60.0)))
"""The separator at which the gravity of the gas needs no correction (Eqs. B-9 and B-13)."""

KARTOATMODJO_SCHMIDT = [
    # °API, and the numbers of Eq. B-12a (to 30 °API) or B-12b (above), p. 105
    (25.0, 0.05958, 0.7972, 1.0014, 13.1405),
    (35.0, 0.03150, 0.7587, 1.0937, 11.289),
]


@pytest.mark.parametrize(("api", "a", "b", "c", "d"), KARTOATMODJO_SCHMIDT)
def test_kartoatmodjo_schmidt_solution_gas_oil_ratio_as_printed(
    api: float, a: float, b: float, c: float, d: float
) -> None:
    """Eqs. B-12a and B-12b (p. 105) at 1,700 psia and 180 °F, for a gas of gravity 0.65.

    The book has 460 for 459.67, and prints the last number of Eq. B-12b as 11.289, where
    rodlift has 11.2895: together 0.06 % for the heavier oil and 0.08 % for the lighter.
    """
    written = a * 0.65**b * 1700.0**c * 10.0 ** (d * api / (180.0 + 460.0))
    ours = oil.solution_gor(
        u.psi_to_pa(1700.0),
        float(u.degf_to_k(180.0)),
        api,
        0.65,
        method="kartoatmodjo_schmidt",
        separator=AT_100_PSIG,
    )
    assert u.m3_per_m3_to_scf_per_stb(ours) == pytest.approx(written, rel=1.5e-3)


@pytest.mark.parametrize(("api", "a", "b", "c", "d"), KARTOATMODJO_SCHMIDT)
def test_kartoatmodjo_schmidt_gas_gravity_at_100_psig_as_printed(
    api: float, a: float, b: float, c: float, d: float
) -> None:
    """Eq. B-13 (p. 105), for the gas of a separator at 30 psia and 100 °F.

    The solution gas-oil ratio has the gravity at 100 psig to the power ``b`` and nothing
    else of the separator, so the ratio of two of them is that of Eq. B-13 to that power.
    """
    factor = 1.0 + 0.1595 * api**0.4078 * 100.0**-0.2466 * math.log10(30.0 / 114.7)
    separator = Separator(pressure=u.psi_to_pa(30.0), temperature=float(u.degf_to_k(100.0)))
    pressure, temperature = u.psi_to_pa(1700.0), float(u.degf_to_k(180.0))
    here = oil.solution_gor(
        pressure, temperature, api, 0.65, method="kartoatmodjo_schmidt", separator=separator
    )
    at_100_psig = oil.solution_gor(
        pressure, temperature, api, 0.65, method="kartoatmodjo_schmidt", separator=AT_100_PSIG
    )
    assert here / at_100_psig == pytest.approx(factor**b, rel=1e-9)


@pytest.mark.parametrize(
    ("api", "a", "b", "d", "power"),
    [(25.0, 0.05958, 0.7972, 13.1405, 0.9986), (35.0, 0.03150, 0.7587, 11.289, 0.9143)],
)
def test_kartoatmodjo_schmidt_bubble_point_as_printed(
    api: float, a: float, b: float, d: float, power: float
) -> None:
    """Eqs. B-29a and B-29b (p. 108) for 300 scf/STBO at 180 °F, and a gas of gravity 0.65.

    They are Eqs. B-12 solved for the pressure, with the power printed to four figures
    (0.9143 for 1/1.0937) besides the 460 and the 11.289 of those: 0.05 to 0.06 % here.
    """
    written = (300.0 / (a * 0.65**b * 10.0 ** (d * api / (180.0 + 460.0)))) ** power
    ours = oil.bubble_point_pressure(
        u.scf_per_stb_to_m3_per_m3(300.0),
        float(u.degf_to_k(180.0)),
        api,
        0.65,
        method="kartoatmodjo_schmidt",
        separator=AT_100_PSIG,
    )
    assert u.pa_to_psi(ours) == pytest.approx(written, rel=1.5e-3)


def test_kartoatmodjo_schmidt_formation_volume_factor_as_printed() -> None:
    """Eq. B-27 (p. 108), with the F of the line under it: 500 scf/STBO, 35 °API, 180 °F."""
    oil_sg = 141.5 / (131.5 + 35.0)
    f = 500.0**0.755 * 0.65**0.25 * oil_sg**-1.5 + 0.45 * 180.0
    written = 0.98496 + 0.0001 * f**1.5
    ours = oil.saturated_oil_fvf(
        u.scf_per_stb_to_m3_per_m3(500.0),
        float(u.degf_to_k(180.0)),
        35.0,
        0.65,
        method="kartoatmodjo_schmidt",
        separator=AT_100_PSIG,
    )
    assert ours == pytest.approx(written, rel=1e-9)


def test_glaso_bubble_point_and_solution_gas_oil_ratio_as_printed() -> None:
    """Eqs. B-22a and B-22b (pp. 106-107), and Eq. B-10 (p. 104) for the gas in solution.

    Eq. B-10 is Eq. B-22 solved for the gas-oil ratio, with the numbers of the solution
    printed to five figures (2.8869, 14.1811, 3.3093 and the power 1.2255): 0.02 % here.
    """
    temperature = float(u.degf_to_k(180.0))
    number = (500.0 / 0.75) ** 0.816 * 180.0**0.172 / 35.0**0.989
    log = math.log10(number)
    written = 10.0 ** (1.7669 + 1.7447 * log - 0.30218 * log**2)
    bubble_point = oil.bubble_point_pressure(
        u.scf_per_stb_to_m3_per_m3(500.0), temperature, 35.0, 0.75, method="glaso"
    )
    assert u.pa_to_psi(bubble_point) == pytest.approx(written, rel=1e-9)

    number = 10.0 ** (2.8869 - (14.1811 - 3.3093 * math.log10(2000.0)) ** 0.5)
    written = 0.75 * (35.0**0.989 / 180.0**0.172 * number) ** 1.2255
    in_solution = oil.solution_gor(u.psi_to_pa(2000.0), temperature, 35.0, 0.75, method="glaso")
    assert u.m3_per_m3_to_scf_per_stb(in_solution) == pytest.approx(written, rel=5e-4)


def test_glaso_formation_volume_factor_as_printed() -> None:
    """Eqs. B-21a to B-21c (p. 106): 500 scf/STBO, 35 °API, a gas of 0.75 and 180 °F."""
    number = 500.0 * (0.75 / (141.5 / (131.5 + 35.0))) ** 0.526 + 0.968 * 180.0
    log = math.log10(number)
    written = 1.0 + 10.0 ** (-6.58511 + 2.91329 * log - 0.27683 * log**2)
    ours = oil.saturated_oil_fvf(
        u.scf_per_stb_to_m3_per_m3(500.0), float(u.degf_to_k(180.0)), 35.0, 0.75, method="glaso"
    )
    assert ours == pytest.approx(written, rel=1e-9)


def test_glaso_dead_oil_viscosity_as_printed() -> None:
    """Eq. B-38 (p. 110) at 150 °F and 35 °API, inside the 50 to 300 °F and 20.1 to 48.1 °API
    of its data."""
    written = 3.141e10 * 150.0**-3.444 * math.log10(35.0) ** (10.313 * math.log10(150.0) - 36.447)
    ours = oil.dead_oil_viscosity(float(u.degf_to_k(150.0)), 35.0, method="glaso")
    assert u.pa_s_to_cp(ours) == pytest.approx(written, rel=1e-9)


@pytest.mark.parametrize(("fahrenheit", "api"), [(150.0, 35.0), (100.0, 20.0)])
def test_beal_dead_oil_viscosity_as_printed(fahrenheit: float, api: float) -> None:
    """Eq. B-36 (p. 109), the equation that Standing wrote for Beal's chart, T in °R.

    The book adds 460 to a temperature in °F (as in Example B.1), which is the 200 that
    rodlift adds to it: the two are the same expression.
    """
    rankine = fahrenheit + 460.0
    power = 10.0 ** (0.43 + 8.33 / api)
    written = (0.32 + 1.8e7 / api**4.53) * (360.0 / (rankine - 260.0)) ** power
    ours = oil.dead_oil_viscosity(float(u.degf_to_k(fahrenheit)), api, method="beal")
    assert u.pa_s_to_cp(ours) == pytest.approx(written, rel=1e-9)


def test_vazquez_beggs_viscosity_above_the_bubble_point_as_printed() -> None:
    """Eq. B-42 (p. 111): the oil of Example B.1 (0.97 cp at 1,700 psia) taken to 4,000 psia."""
    power = 2.6 * 4000.0**1.187 * 10.0 ** (-(3.9e-5) * 4000.0 - 5.0)
    written = 0.97 * (4000.0 / 1700.0) ** power
    ours = oil.undersaturated_oil_viscosity(
        u.cp_to_pa_s(0.97), u.psi_to_pa(4000.0), u.psi_to_pa(1700.0), method="vazquez_beggs"
    )
    assert u.pa_s_to_cp(ours) == pytest.approx(written, rel=1e-9)


@pytest.mark.parametrize(
    ("which", "molecular_weight", "critical_temperature", "critical_pressure", "rounding"),
    [
        ("y_n2", 28.01, 227.3, 493.0, 1e-4),
        ("y_co2", 44.01, 547.6, 1071.0, 1e-4),
        ("y_h2s", 34.08, 672.4, 1306.0, 6e-4),
    ],
)
def test_a_gas_with_one_of_the_other_gases_of_table_b1(
    which: str,
    molecular_weight: float,
    critical_temperature: float,
    critical_pressure: float,
    rounding: float,
) -> None:
    """Table B-1 (p. 103): nitrogen, carbon dioxide and hydrogen sulfide in a natural gas.

    A gas of 80 % of hydrocarbons of gravity 0.7 and 20 % of one of the three. Its gravity
    follows from the molecular weights of the table and that of air, 28.96 (p. 114). The
    hydrocarbons have the pseudo-critical properties of Eqs. B-60 and B-61, which are mixed
    with the critical temperature (°R) and pressure (psia) of the table, and corrected by
    Eqs. B-66 to B-68 (p. 116).

    rodlift has the gravities of the three gases to three figures (0.967, 1.52 and 1.18),
    and 493.1 psia where the table prints 493 for nitrogen: 0.005 % in the result, and
    0.05 % with hydrogen sulfide, whose gravity is 1.1768.
    """
    fraction = 0.2
    gravity = (1.0 - fraction) * 0.7 + fraction * molecular_weight / 28.96
    temperature = (1.0 - fraction) * (168.0 + 325.0 * 0.7 - 12.5 * 0.7**2)
    temperature += fraction * critical_temperature
    pressure = (1.0 - fraction) * (677.0 + 15.0 * 0.7 - 37.5 * 0.7**2)
    pressure += fraction * critical_pressure
    a = 0.0 if which == "y_n2" else fraction  # of hydrogen sulfide and carbon dioxide
    b = fraction if which == "y_h2s" else 0.0  # of hydrogen sulfide
    epsilon = 120.0 * (a**0.9 - a**1.6) + 15.0 * (b**0.5 - b**4.0)
    corrected_temperature = temperature - epsilon
    corrected_pressure = pressure * corrected_temperature / (temperature + b * (1.0 - b) * epsilon)

    ours = gas.pseudo_critical_properties(gravity, **{which: fraction})
    assert ours.temperature * 1.8 == pytest.approx(corrected_temperature, rel=rounding)
    assert u.pa_to_psi(ours.pressure) == pytest.approx(corrected_pressure, rel=rounding)


# --------------------------------------------------------------------------- #
# Brill & Beggs (1991), Chapter 2: one well followed through the examples
# --------------------------------------------------------------------------- #

WELL_PRESSURE = u.psi_to_pa(2625.0)  # the bubble point of the oil (Example 2.1, p. 2-9)
WELL_TEMPERATURE = float(u.degf_to_k(200.0))
WELL_API = 30.0
WELL_GAS_SG = 0.8
WELL_RS = u.scf_per_stb_to_m3_per_m3(530.0)  # read from Standing's chart, and carried on
BRINE_SG = 1.0 / (1.0 - 0.066)  # 10 % of dissolved solids, by the conversion of rodlift
SOUR_PRESSURE = u.psi_to_pa(2000.0)  # the gas of Example 2.5 (p. 2-45)
SOUR_TEMPERATURE = float(u.degf_to_k(150.0))


def test_example_2_1_solution_gas_oil_ratio_by_lasater() -> None:
    """Example 2.1 (pp. 2-9 and 2-10): Lasater's correlation, from its two charts.

    "p_b γ_g/T = (2,625)(0.8)/(460 + 200) = 3.182", at which the example reads a mole
    fraction of gas of 0.59 (Fig. 2.2). For the tank oil it reads a molecular weight of 330
    (Fig. 2.1). With the two it computes 507.1 scf/STBO, and then "Check: From Fig. 2.3,
    Rs = 500 scf/STBO", on the chart that has the whole correlation. rodlift has the two
    charts as tables, with 0.591 and 337 there, and finds 499 scf/STBO.
    """
    factor = 2625.0 * 0.8 / (460.0 + 200.0)
    assert factor == pytest.approx(3.182, abs=5e-4)
    written = (379.3 * 350.0 * 0.876 / 330.0) * (0.59 / 0.41) * 1.0
    assert written == pytest.approx(507.1, abs=0.05)

    mole_fraction = float(np.interp(factor, oil._LASATER_PF, oil._LASATER_YG))
    assert mole_fraction == pytest.approx(0.59, abs=5e-3)
    assert float(oil._lasater_mo(30.0)) == pytest.approx(330.0, rel=0.025)
    ours = u.m3_per_m3_to_scf_per_stb(
        oil.solution_gor(WELL_PRESSURE, WELL_TEMPERATURE, WELL_API, WELL_GAS_SG, method="lasater")
    )
    assert ours == pytest.approx(written, rel=0.02)  # the 2 % of the molecular weight
    assert ours == pytest.approx(500.0, rel=0.01)  # a reading to the nearest 10 scf/STBO
    # And back: the bubble point of an oil with the gas that the example computes.
    bubble_point = oil.bubble_point_pressure(
        u.scf_per_stb_to_m3_per_m3(507.1), WELL_TEMPERATURE, WELL_API, WELL_GAS_SG, method="lasater"
    )
    assert u.pa_to_psi(bubble_point) == pytest.approx(2625.0, rel=0.02)


def test_example_2_1_standing() -> None:
    """Example 2.1 (pp. 2-10 and 2-11): Standing's gas in solution and volume factor.

    The 1991 book writes Standing's equation with p_b/18 and finds 552.9 scf/STBO. rodlift
    has it as Brill & Mukherjee (1999) print it (Eq. B-6), with p/18.2 + 1.4: 552.0. Read
    from the chart (Fig. 2.4) it is 530 scf/STBO, which the example takes on to the volume
    factor: "= 1.327 bbl/STBO" by the equation, and 1.335 by the chart (Fig. 2.5).
    """
    group = 2625.0 / 18.0 * 10.0 ** (0.0125 * 30.0) / 10.0 ** (0.00091 * 200.0)
    written = 0.8 * 1.0 * group ** (1.0 / 0.83)
    assert written == pytest.approx(552.9, abs=0.05)
    ours = u.m3_per_m3_to_scf_per_stb(
        oil.solution_gor(WELL_PRESSURE, WELL_TEMPERATURE, WELL_API, WELL_GAS_SG, method="standing")
    )
    assert ours == pytest.approx(written, rel=2e-3)
    # The reading of the chart is 4 % below the equation, in the example as here.
    assert ours == pytest.approx(530.0, rel=0.045)

    f = 530.0 * (0.8 / 0.876) ** 0.5 + 1.25 * 200.0
    assert f == pytest.approx(756.5, abs=0.05)
    written = 0.972 + 0.000147 * 756.5**1.175
    assert written == pytest.approx(1.327, abs=5e-4)
    ours = oil.saturated_oil_fvf(
        WELL_RS, WELL_TEMPERATURE, WELL_API, WELL_GAS_SG, method="standing"
    )
    assert ours == pytest.approx(written, rel=1e-4)  # 0.876 is the gravity 0.8762 rounded
    # The reading of the chart is 0.6 % above the equation, in the example as here.
    assert ours == pytest.approx(1.335, rel=7e-3)


def test_example_2_3_water_with_dissolved_solids() -> None:
    """Example 2.3 (p. 2-27): the water of the well, "with 10% dissolved solids (100,000 ppm)".

    Gas in solution: "From Fig. 2.10: Rsw (pure water) = 14 scf/STBW", a factor of 0.65 for
    the solids (Fig. 2.11), and 9.1 scf/STBW. Volume factor: 1.029 bbl/STBW for pure water
    (Fig. 2.13), and for this water with its gas 1.032 by one pair of charts and 1.035 by
    another. rodlift has Gould's equation for the volume factor, which has neither the gas
    nor the solids in it: 1.028, within 0.2 % of the chart for pure water. The two other
    numbers are further, by what the equation leaves out.
    """
    assert water.salinity_ppm(BRINE_SG) == pytest.approx(100_000.0, rel=1e-9)
    pure = u.m3_per_m3_to_scf_per_stb(
        water.water_gas_solubility(WELL_PRESSURE, WELL_TEMPERATURE, 1.0)
    )
    brine = u.m3_per_m3_to_scf_per_stb(
        water.water_gas_solubility(WELL_PRESSURE, WELL_TEMPERATURE, BRINE_SG)
    )
    assert pure == pytest.approx(14.0, rel=0.03)
    assert brine / pure == pytest.approx(0.65, abs=0.01)
    assert brine == pytest.approx(9.1, rel=0.04)

    volume_factor = water.water_fvf(WELL_PRESSURE, WELL_TEMPERATURE)
    assert volume_factor == pytest.approx(1.029, rel=2e-3)
    assert volume_factor == pytest.approx(1.032, rel=5e-3)
    assert volume_factor == pytest.approx(1.035, rel=8e-3)


def test_example_2_4_densities() -> None:
    """Example 2.4 (p. 2-32): the oil and the water of the well at its bubble point.

    "From Fig. 2.18: at Rs = 530, API = 30°, γgd ≅ 0.79 (Since γgd < 0.8, use γgd = 0.8)",
    and with the 1.335 that Example 2.1 reads for the volume factor, 45.27 lbm/ft³. rodlift
    has 0.793 for that chart (Katz), holds it at the gravity of the gas as the example does,
    and has 1.325 for the volume factor, by Standing's equation and a little above the
    bubble point that the equation gives for 530 scf/STBO: 45.6 lbm/ft³.

    "From Fig. 2.19: ρw_sc = 67 lbm/ft³" for the water with 10 % of solids. The conversion
    that rodlift fitted to that chart gives 10.4 % for that density.
    """
    written = (0.876 * 62.4 + 0.80 * 0.0764 * 530.0 / 5.614) / 1.335
    assert written == pytest.approx(45.27, abs=0.01)  # "= 40.95 + 4.32"
    assert oil.dissolved_gas_sg_katz(WELL_API, WELL_RS) == pytest.approx(0.79, abs=5e-3)
    fluid = BlackOil(api=WELL_API, gas_sg=WELL_GAS_SG, gor=WELL_RS)
    state = fluid.properties(WELL_PRESSURE, WELL_TEMPERATURE)
    assert state.dissolved_gas_sg == pytest.approx(0.8, rel=1e-12)
    assert state.oil_density / u.LBM_PER_FT3 == pytest.approx(45.27, rel=0.01)

    assert water.salinity_ppm(67.0 / 62.4) == pytest.approx(100_000.0, rel=0.05)


def test_example_2_5_wichert_and_aziz_correction() -> None:
    """Example 2.5 (pp. 2-46 and 2-47): the correction for 10 % CO2 and 10 % H2S.

    "ε = 120 (0.2^0.9 - 0.2^1.6) + 15 (0.1^0.5 - 0.1^4.0) = 23.8", which takes the 422 °R
    and the 663 psia that the example reads from a chart to 398.2 °R and 622.4 psia.

    rodlift applies the correction to the pseudo-critical properties that it mixes from
    the hydrocarbons of the gas (80 % of it, of gravity 0.66) and the two other gases. The
    test mixes them in the same way, from the numbers that the module has for the two
    gases: only the correction, as the example writes it, is compared.
    """
    a, b = 0.10 + 0.10, 0.10
    epsilon = 120.0 * (a**0.9 - a**1.6) + 15.0 * (b**0.5 - b**4.0)
    assert epsilon == pytest.approx(23.8, abs=0.05)
    assert 422.0 - epsilon == pytest.approx(398.2, abs=0.05)
    corrected = 663.0 * (422.0 - epsilon) / (422.0 + b * (1.0 - b) * epsilon)
    assert corrected == pytest.approx(622.4, abs=0.1)

    fraction = 1.0 - 0.10 - 0.10  # of the hydrocarbons in the gas, by moles
    gravity = (0.80 - 0.10 * gas._SG_CO2 - 0.10 * gas._SG_H2S) / fraction
    assert gravity == pytest.approx(0.66, abs=5e-3)
    hydrocarbons = gas.pseudo_critical_properties(gravity)
    temperature = (
        fraction * hydrocarbons.temperature * 1.8 + 0.10 * gas._TC_CO2 + 0.10 * gas._TC_H2S
    )
    pressure = (
        fraction * u.pa_to_psi(hydrocarbons.pressure) + 0.10 * gas._PC_CO2 + 0.10 * gas._PC_H2S
    )
    ours = gas.pseudo_critical_properties(0.80, y_co2=0.10, y_h2s=0.10)
    assert ours.temperature * 1.8 == pytest.approx(temperature - epsilon, rel=1e-12)
    corrected = pressure * (temperature - epsilon) / (temperature + b * (1.0 - b) * epsilon)
    assert u.pa_to_psi(ours.pressure) == pytest.approx(corrected, rel=1e-12)


def test_example_2_5_deviation_factor_and_density_of_a_sour_gas() -> None:
    """Example 2.5 (pp. 2-45 to 2-47): a gas of gravity 0.80 with 10 % CO2 and 10 % H2S.

    The example reads the pseudo-critical properties of a gas of that gravity from a chart
    (663 psia and 422 °R, Fig. 2.20), and Standing & Katz's chart twice: 0.745 at the
    reduced pressure and temperature of those (3.02 and 1.45), and 0.788 at the ones that
    Wichert & Aziz's correction gives (3.21 and 1.53). By the charts of Robinson et al. it
    finds 0.791, and goes on with that: "= 0.00683 ft³/scf" and "= 8.949 lbm/ft³".

    rodlift has Dranchuk & Abou-Kassem's fit of Standing & Katz's chart, and Standing's
    curves for the pseudo-critical properties. For this gas it mixes those of the
    hydrocarbons with those of the two other gases before the correction (727 psia after
    it, where the example has 622.4): its factor is 0.795.
    """
    assert gas.z_factor_dranchuk_abou_kassem(3.02, 1.45) == pytest.approx(0.745, abs=1e-3)
    assert gas.z_factor_dranchuk_abou_kassem(3.21, 1.53) == pytest.approx(0.788, abs=2e-3)
    of_that_gravity = gas.pseudo_critical_properties(0.80)
    assert u.pa_to_psi(of_that_gravity.pressure) == pytest.approx(663.0, rel=5e-3)
    assert of_that_gravity.temperature * 1.8 == pytest.approx(422.0, rel=5e-3)

    ours = gas.z_factor(SOUR_PRESSURE, SOUR_TEMPERATURE, 0.80, y_co2=0.10, y_h2s=0.10)
    assert ours == pytest.approx(0.791, rel=0.01)
    assert ours == pytest.approx(0.788, rel=0.015)

    # 0.0283 is 14.7/520 to three figures, and 0.0764 the density of air in lbm/ft³.
    volume_factor = 0.0283 * 0.791 * 610.0 / 2000.0
    assert volume_factor == pytest.approx(0.00683, abs=5e-6)
    ours = gas.gas_fvf(SOUR_PRESSURE, SOUR_TEMPERATURE, 0.791)
    assert ours == pytest.approx(volume_factor, rel=2e-3)
    density = 0.8 * 0.0764 / 0.00683
    assert density == pytest.approx(8.949, abs=5e-3)
    ours = gas.gas_density(SOUR_PRESSURE, SOUR_TEMPERATURE, 0.80, 0.791) / u.LBM_PER_FT3
    assert ours == pytest.approx(density, rel=2e-3)


def test_example_2_6_viscosities() -> None:
    """Example 2.6 (p. 2-57): the viscosities of the oil and of the water of the well.

    Oil: with 3.0 cp for the oil without gas, and "From Fig. 2.29: A = 0.480, b = 0.675" on
    Chew & Connally's chart, "μo = (0.48)(3.0)^0.675 = 1.01 cp". The example does not say
    at which gas-oil ratio it reads the chart: the 530 scf/STBO that Examples 2.1 and 2.4
    carry on is taken here, where the table of rodlift has 0.483 and 0.681, and 1.02 cp.
    The 3.0 cp is what the example reads from Beal's chart (Fig. 2.27, p. 2-49), and the
    test takes it as given. At 30 °API the curves of that chart are at 2.5 cp for 190 °F and
    at 1.6 cp for 220 °F (traced on the page), so the chart has less than 2.5 cp at 200 °F.
    The equation that Standing wrote for the chart, ``beal`` in rodlift, has 2.3 cp.

    Water: "From Fig. 2.32: μw ≈ 0.32 cp", a ratio of 1.2 for its solids (Fig. 2.33), and
    0.39 cp. rodlift has 0.313 cp, 1.208 and 0.378 cp.
    """
    written = 0.48 * 3.0**0.675
    assert written == pytest.approx(1.01, abs=5e-3)
    assert float(np.interp(530.0, oil._CC_RS, oil._CC_A)) == pytest.approx(0.480, abs=5e-3)
    assert float(np.interp(530.0, oil._CC_RS, oil._CC_B)) == pytest.approx(0.675, abs=0.01)
    with_gas = oil.live_oil_viscosity(u.cp_to_pa_s(3.0), WELL_RS, method="chew_connally")
    assert u.pa_s_to_cp(with_gas) == pytest.approx(1.01, rel=0.025)
    without_gas = oil.dead_oil_viscosity(WELL_TEMPERATURE, WELL_API, method="beal")
    assert 1.6 < u.pa_s_to_cp(without_gas) < 2.5  # between the two curves of the chart

    fresh = u.pa_s_to_cp(water.water_viscosity(WELL_TEMPERATURE, 1.0))
    brine = u.pa_s_to_cp(water.water_viscosity(WELL_TEMPERATURE, BRINE_SG))
    assert fresh == pytest.approx(0.32, rel=0.03)
    assert brine / fresh == pytest.approx(1.2, rel=0.01)
    assert brine == pytest.approx(0.39, rel=0.04)


def test_example_2_7_gas_viscosity() -> None:
    """Example 2.7 (p. 2-63): Lee et al. for the gas of Example 2.5, at its factor of 0.791.

    "M = (0.8)(29) = 23.2", K = 117.96, X = 5.35, y = 1.33, a density of 0.1436 g/cm³ and
    "= 0.0177 cp". rodlift has 28.97 for the 29 of the example, and 459.67 for its 460.
    """
    k = (9.4 + 0.02 * 23.2) * 610.0**1.5 / (209.0 + 19.0 * 23.2 + 610.0)
    x = 3.5 + 986.0 / 610.0 + 0.01 * 23.2
    y = 2.4 - 0.2 * x
    density = 0.8 * 0.0764 * 520.0 * 2000.0 / (14.7 * 0.791 * 610.0 * 62.4)
    assert k == pytest.approx(117.96, abs=0.01)
    assert x == pytest.approx(5.35, abs=5e-3)
    assert y == pytest.approx(1.33, abs=5e-3)
    assert density == pytest.approx(0.1436, abs=1e-4)
    written = k * 1e-4 * math.exp(x * density**y)
    assert written == pytest.approx(0.0177, abs=5e-5)
    ours = gas.gas_viscosity_lee(SOUR_PRESSURE, SOUR_TEMPERATURE, 0.80, 0.791)
    assert u.pa_s_to_cp(ours) == pytest.approx(written, rel=2e-3)
