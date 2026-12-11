"""rodlift beside McCain (1990): the equations of Appendix B and eight worked examples.

McCain, W.D. Jr. (1990). *The Properties of Petroleum Fluids*, 2nd ed. PennWell Books,
Tulsa. Appendix B (pp. 509-533) gives the equations behind the charts of the book, and
many of them are correlations that rodlift has. Each is written here as the book prints
it, with its number and its page, and evaluated beside rodlift:

* where the two are the same equation they agree to the rounding of the arithmetic, and a
  constant of rodlift that was off by 1 % would not pass;
* where the book prints other constants or another form, or fits an equation to a chart
  that rodlift has as a table, the test holds the difference that was found. The
  *Verification* page says what each of them is.

The worked examples follow a dry gas of gravity 0.818 at 2,100 psig and 220 °F (Examples
6-3 and 6-11), a sour gas (Example 3-12) and a brine with 6.8 % of dissolved solids at
3,176 psia and 165 °F (Examples 16-5 to 16-8 and 16-11). Their numbers are readings of
the charts of the book, to two or three figures.

The comparisons are made on fixed grids, so that a difference that is held is the same in
every run.
"""

from __future__ import annotations

import warnings
from collections.abc import Sequence

import numpy as np
import pytest

from rodlift import units as u
from rodlift._typing import FloatArray
from rodlift.exceptions import CorrelationRangeWarning
from rodlift.pvt import gas, oil, water


def grid(*axes: Sequence[float]) -> tuple[FloatArray, ...]:
    """Every combination of the values of some axes, as one array for each axis."""
    return tuple(np.asarray(axis, dtype=np.float64) for axis in np.meshgrid(*axes, indexing="ij"))


# --------------------------------------------------------------------------- #
# Gas
# --------------------------------------------------------------------------- #
# The eleven constants of Eq. B-10 (p. 510), A1 to A11.
A = (
    0.3265, -1.0700, -0.5339, 0.01569, -0.05165,
    0.5475, -0.7361, 0.1844, 0.1056, 0.6134, 0.7210,
)  # fmt: skip

# The dry gas of Example 6-3 (p. 169), which Example 6-11 carries on (p. 185).
DRY_GAS_SG = 0.818
DRY_GAS_PRESSURE = u.psi_to_pa(2100.0 + 14.7)
DRY_GAS_TEMPERATURE = float(u.degf_to_k(220.0))
DRY_GAS_Z = 0.855  # read from the chart of Standing & Katz (p. 170)


def z_of_the_book(density: FloatArray, temperature: FloatArray) -> FloatArray:
    """Eq. B-10 (p. 510): z at a pseudo-reduced density and a pseudo-reduced temperature."""
    a1, a2, a3, a4, a5, a6, a7, a8, a9, a10, a11 = A
    t, rho = temperature, density
    return np.asarray(
        1.0
        + (a1 + a2 / t + a3 / t**3 + a4 / t**4 + a5 / t**5) * rho
        + (a6 + a7 / t + a8 / t**2) * rho**2
        - a9 * (a7 / t + a8 / t**2) * rho**5
        + a10 * (1.0 + a11 * rho**2) * (rho**2 / t**3) * np.exp(-a11 * rho**2)
    )


def lee_of_the_book(rankine: FloatArray, molar_mass: FloatArray, density: FloatArray) -> FloatArray:
    """Eqs. B-26 to B-29 (pp. 514-515): gas viscosity, cp, at a density in g/cm³."""
    a = (9.379 + 0.01607 * molar_mass) * rankine**1.5 / (209.2 + 19.26 * molar_mass + rankine)
    b = 3.448 + 986.4 / rankine + 0.01009 * molar_mass
    c = 2.447 - 0.2224 * b
    return np.asarray(a * np.exp(b * density**c) * 1.0e-4)


def test_the_z_factor_is_the_root_of_the_equation_of_the_book() -> None:
    """Eqs. B-10 and B-11 (p. 510), with the eleven constants that the book prints.

    Over the range that the book gives first, "0.2 ≤ ppr < 30 for 1.0 < Tpr ≤ 3.0": with
    the pseudo-reduced density of Eq. B-11 for the z-factor of rodlift, Eq. B-10 gives
    that z-factor back. A constant of rodlift that was off by 1 % moves the root by far
    more than the tolerance. rodlift warns up to Tpr = 1.022, where z can jump between
    neighbouring pressures; it is a root of the equation there too.
    """
    temperature, pressure = grid(
        np.linspace(1.01, 3.0, 40).tolist(), np.geomspace(0.2, 29.9, 60).tolist()
    )
    with pytest.warns(CorrelationRangeWarning, match="three densities"):
        z = gas.z_factor_dranchuk_abou_kassem(pressure, temperature)
    density = 0.27 * pressure / (z * temperature)  # Eq. B-11
    assert z == pytest.approx(z_of_the_book(density, temperature), rel=1e-9)
    assert float(np.max(density)) > 2.4  # the term with the exponential is at work


def test_the_z_factor_warns_outside_the_first_range_of_the_book() -> None:
    """The range of Eq. B-10 (p. 510), which has two parts.

    "The range of applicability is 0.2 ≤ ppr < 30 for 1.0 < Tpr ≤ 3.0 and ppr < 1.0 for
    0.7 < Tpr < 1.0". rodlift warns outside the first part, whatever the pressure: in the
    second part too, where the book has the equation apply. Its root is that of the
    equation there as well. From Tpr = 1.0 to 1.022 it warns too, with the reason: the
    equation gives three densities at some pressures there. Below ppr = 0.2 rodlift does
    not warn: the equation tends to the ideal gas.
    """
    inside = gas.z_factor_dranchuk_abou_kassem(
        np.array([0.2, 29.9, 0.01]), np.array([1.023, 3.0, 2.0])
    )
    assert inside == pytest.approx([0.9310, 1.8226, 0.9996], abs=1e-4)  # and no warning

    for ppr, tpr in ((30.0, 2.0), (5.0, 3.01)):
        with pytest.warns(CorrelationRangeWarning, match="outside 1.0 < Tpr <= 3.0, Ppr < 30"):
            gas.z_factor_dranchuk_abou_kassem(ppr, tpr)

    # Up to Tpr = 1.022 the text gives the published range and the reason, once a state.
    for ppr, tpr in ((0.2, 1.01), (5.0, 1.0), (30.0, 1.0)):
        with warnings.catch_warnings(record=True) as said:
            warnings.simplefilter("always")
            gas.z_factor_dranchuk_abou_kassem(ppr, tpr)
        assert [str(w.message) for w in said] == [gas._DAK_THREE_DENSITIES], (ppr, tpr)
    assert "published range is 1.0 < Tpr <= 3.0, Ppr < 30" in gas._DAK_THREE_DENSITIES

    with pytest.warns(CorrelationRangeWarning, match="three densities"):
        z = gas.z_factor_dranchuk_abou_kassem(0.1, 0.9)  # in the second part of the range
    density, temperature = np.array(0.27 * 0.1 / (z * 0.9)), np.array(0.9)
    assert z == pytest.approx(float(z_of_the_book(density, temperature)), rel=1e-9)
    assert z == pytest.approx(0.948, abs=5e-4)


def test_example_6_3_z_factor_of_a_dry_gas() -> None:
    """Example 6-3 (pp. 169-170): z = 0.855, read from the chart of Standing & Katz.

    A dry gas of gravity 0.818 at 220 °F and 2,100 psig. "Tpc = 406°R and ppc = 647 psia"
    are read from Fig. 3-11, which the book drew with the equations of Sutton (Eqs. B-15
    and B-16, p. 512). Then "Tpr = (220 + 460)°R/406°R = 1.68" and ppr = 3.27, and
    "z = 0.855, Figure 3-7". The quotient is 1.675, and 1.677 with the 405.6 °R of
    Eq. B-16. The equation of Dranchuk & Abou-Kassem gives 0.856 at the state that the
    book prints, and 0.854 at 1.675. The gas formation volume factor of the example,
    0.00138 res bbl/scf, has a base pressure of 14.65 psia (p. 169) where rodlift has
    14.696 psia: 0.3 %.

    rodlift has Standing's curves for the pseudo-critical properties, not Sutton's. They
    give 664 psia and 425 °R for this gas, and with them z = 0.823, which is 3.8 % below
    the example: see *Fluid properties beside McCain (1990)* on the Verification page.
    """
    critical_pressure = 756.8 - 131.0 * 0.818 - 3.6 * 0.818**2  # Eq. B-15
    critical_temperature = 169.2 + 349.5 * 0.818 - 74.0 * 0.818**2  # Eq. B-16
    assert critical_pressure == pytest.approx(647.0, abs=0.5)
    assert critical_temperature == pytest.approx(406.0, abs=0.5)
    reduced_temperature, reduced_pressure = (220.0 + 460.0) / 406.0, (2100.0 + 14.7) / 647.0
    assert reduced_temperature == pytest.approx(1.675, abs=5e-4)  # printed as 1.68
    assert reduced_pressure == pytest.approx(3.27, abs=0.005)
    assert gas.z_factor_dranchuk_abou_kassem(3.27, 1.68) == pytest.approx(0.856, abs=5e-4)
    assert gas.z_factor_dranchuk_abou_kassem(3.27, 1.675) == pytest.approx(0.854, abs=5e-4)
    assert gas.z_factor_dranchuk_abou_kassem(3.27, 1.68) == pytest.approx(DRY_GAS_Z, abs=0.002)

    volume_factor = gas.gas_fvf(DRY_GAS_PRESSURE, DRY_GAS_TEMPERATURE, DRY_GAS_Z)
    barrels_per_scf = volume_factor / u.m3_per_m3_to_scf_per_stb(1.0)
    assert barrels_per_scf == pytest.approx(0.00138, rel=0.004)

    ours = gas.pseudo_critical_properties(DRY_GAS_SG)
    assert u.pa_to_psi(ours.pressure) == pytest.approx(664.2, abs=0.05)
    assert u.k_to_degr(ours.temperature) == pytest.approx(425.5, abs=0.05)
    z = gas.z_factor(DRY_GAS_PRESSURE, DRY_GAS_TEMPERATURE, DRY_GAS_SG)
    assert z == pytest.approx(0.823, abs=5e-4)
    assert z / DRY_GAS_Z - 1.0 == pytest.approx(-0.038, abs=0.001)


def test_example_6_11_viscosity_of_a_dry_gas() -> None:
    """Example 6-11 (pp. 185-186): 0.0182 cp for the gas of Example 6-3.

    "μg1 = 0.01216 cp at 220°F and one atm" from the chart of Carr et al. (Fig. 6-8),
    times the ratio 1.50 of Fig. 6-9, a chart for which the book gives the equations of
    Lee et al. (Eqs. B-26 to B-29). At the z = 0.855 of the example those equations give
    0.0183 cp as the book prints them, 0.7 % above the example, and 0.0180 cp with the
    constants of rodlift, 1.4 % below it.
    """
    of_the_example = 0.01216 * 1.50
    assert of_the_example == pytest.approx(0.0182, abs=5e-5)

    density = gas.gas_density(DRY_GAS_PRESSURE, DRY_GAS_TEMPERATURE, DRY_GAS_SG, DRY_GAS_Z)
    printed = lee_of_the_book(
        np.array(u.k_to_degr(DRY_GAS_TEMPERATURE)),
        np.array(1.0e3 * gas.AIR_MOLAR_MASS * DRY_GAS_SG),
        np.array(density * 1.0e-3),
    )
    assert float(printed) == pytest.approx(0.01832, abs=1e-5)
    assert float(printed) == pytest.approx(0.0182, rel=0.01)

    ours = gas.gas_viscosity_lee(DRY_GAS_PRESSURE, DRY_GAS_TEMPERATURE, DRY_GAS_SG, DRY_GAS_Z)
    assert u.pa_s_to_cp(ours) == pytest.approx(0.01795, abs=1e-5)
    assert u.pa_s_to_cp(ours) == pytest.approx(0.0182, rel=0.02)


def test_the_two_sets_of_constants_of_lee_gonzalez_and_eakin() -> None:
    """Eqs. B-26 to B-29 (pp. 514-515) have other constants than rodlift has.

    The book, which names the paper of 1966 for them:
    ``A = (9.379 + 0.01607 Ma) T^1.5 / (209.2 + 19.26 Ma + T)``,
    ``B = 3.448 + 986.4/T + 0.01009 Ma`` and ``C = 2.447 − 0.2224 B``. rodlift, with Brill &
    Beggs (1991, Example 2.7) and Brill & Mukherjee (1999, Eqs. B-71 and B-72), who name
    the same paper: ``(9.4 + 0.02 M) T^1.5 / (209 + 19 M + T)``, ``3.5 + 986/T + 0.01 M`` and
    ``2.4 − 0.2 X``. The paper itself was not read.

    For gases of gravity 0.55 to 1.0, at 100 to 340 °F and 14.7 to 8,000 psia, rodlift is
    between 6.9 % below the equations of the book (a gas of gravity 1.0 at 100 °F and
    4,000 psia) and 1.9 % above them (the same gas at 14.7 psia), and 2.4 % away on
    average. At 14.7 psia it is 1.2 to 1.9 % above.
    """
    gravity, fahrenheit, psia = grid(
        [0.55, 0.6, 0.7, 0.8, 1.0],
        [100.0, 150.0, 200.0, 250.0, 300.0, 340.0],
        [14.7, 500.0, 1000.0, 2000.0, 4000.0, 6000.0, 8000.0],
    )
    pressure, temperature = u.psi_to_pa(psia), u.degf_to_k(fahrenheit)
    z = gas.z_factor(pressure, temperature, gravity)
    density = gas.gas_density(pressure, temperature, gravity, z) * 1.0e-3  # g/cm³
    ours = u.pa_s_to_cp(gas.gas_viscosity_lee(pressure, temperature, gravity, z))
    printed = lee_of_the_book(fahrenheit + 459.67, 1.0e3 * gas.AIR_MOLAR_MASS * gravity, density)
    difference = ours / printed - 1.0

    lowest, highest = int(np.argmin(difference)), int(np.argmax(difference))
    assert difference.flat[lowest] == pytest.approx(-0.069, abs=0.001)
    assert (gravity.flat[lowest], fahrenheit.flat[lowest], psia.flat[lowest]) == (
        1.0,
        100.0,
        4000.0,
    )
    assert difference.flat[highest] == pytest.approx(0.019, abs=0.001)
    assert (gravity.flat[highest], fahrenheit.flat[highest], psia.flat[highest]) == (
        1.0,
        100.0,
        14.7,
    )
    assert np.abs(difference).mean() == pytest.approx(0.024, abs=0.001)
    assert float(np.min(difference[:, :, 0])) == pytest.approx(0.012, abs=0.001)


def test_example_3_12_adjustment_for_carbon_dioxide_and_hydrogen_sulfide() -> None:
    """Example 3-12 (pp. 120-121), with Eqs. 3-44, 3-45 and B-17 (p. 512).

    A gas with 4.91 % of hydrogen sulfide, 11.01 % of carbon dioxide and 0.51 % of
    nitrogen. Its pseudo-critical properties by composition are 506.2 °R and 707.3 psia.
    "ε = 19.9°R, Figure 3-12", and Eq. B-17, "the equation underlying Figure 3-12", gives
    19.94. Then T'pc = 486.3 °R and p'pc = 678 psia.

    rodlift applies the same adjustment to the pseudo-critical properties that it mixes
    from the hydrocarbons of the gas and the three other gases. The test mixes them in
    the same way for a gas of gravity 0.9 with the fractions of the example, from the
    numbers that the module has for the three gases: only the adjustment, as the book
    writes it, is compared.
    """
    h2s, co2, n2 = 0.0491, 0.1101, 0.0051
    a, b = co2 + h2s, h2s
    epsilon = 120.0 * (a**0.9 - a**1.6) + 15.0 * (b**0.5 - b**4)  # Eq. B-17
    assert epsilon == pytest.approx(19.9, abs=0.05)
    adjusted_temperature = 506.2 - 19.9  # Eq. 3-44
    assert adjusted_temperature == pytest.approx(486.3, abs=0.05)
    adjusted = 707.3 * 486.3 / (506.2 + b * (1.0 - b) * 19.9)  # Eq. 3-45
    assert adjusted == pytest.approx(678.0, abs=0.5)

    fraction = 1.0 - h2s - co2 - n2  # of the hydrocarbons in the gas, by moles
    gravity = (0.9 - h2s * gas._SG_H2S - co2 * gas._SG_CO2 - n2 * gas._SG_N2) / fraction
    hydrocarbons = gas.pseudo_critical_properties(gravity)
    temperature = (
        fraction * u.k_to_degr(hydrocarbons.temperature)
        + h2s * gas._TC_H2S
        + co2 * gas._TC_CO2
        + n2 * gas._TC_N2
    )
    pressure = (
        fraction * u.pa_to_psi(hydrocarbons.pressure)
        + h2s * gas._PC_H2S
        + co2 * gas._PC_CO2
        + n2 * gas._PC_N2
    )
    ours = gas.pseudo_critical_properties(0.9, y_n2=n2, y_co2=co2, y_h2s=h2s)
    assert u.k_to_degr(ours.temperature) == pytest.approx(temperature - epsilon, rel=1e-12)
    adjusted = pressure * (temperature - epsilon) / (temperature + b * (1.0 - b) * epsilon)
    assert u.pa_to_psi(ours.pressure) == pytest.approx(adjusted, rel=1e-12)


# --------------------------------------------------------------------------- #
# Oil
# --------------------------------------------------------------------------- #
def oils() -> tuple[FloatArray, FloatArray, FloatArray, FloatArray]:
    """Solution gas-oil ratios (scf/STB), temperatures (°F), °API and gas gravities."""
    rs, fahrenheit, api, gravity = grid(
        [50.0, 200.0, 500.0, 1000.0, 2000.0],
        [100.0, 180.0, 260.0, 325.0],
        [15.0, 25.0, 35.0, 45.0],
        [0.6, 0.75, 0.9, 1.2],
    )
    return rs, fahrenheit, api, gravity


def test_standing_bubble_point_as_printed() -> None:
    """Eqs. B-37 and B-38 (p. 519): "accurate to within 15 percent for temperatures to 325°F"."""
    rs, fahrenheit, api, gravity = oils()
    correlating_number = (rs / gravity) ** 0.83 * 10.0 ** (0.00091 * fahrenheit - 0.0125 * api)
    printed = 18.2 * (correlating_number - 1.4)
    assert float(np.min(printed)) > 100.0  # psia
    ours = oil.bubble_point_pressure(
        u.scf_per_stb_to_m3_per_m3(rs), u.degf_to_k(fahrenheit), api, gravity
    )
    assert u.pa_to_psi(ours) == pytest.approx(printed, rel=1e-12)


def test_standing_formation_volume_factor_in_the_other_form() -> None:
    """Eqs. B-47 and B-48 (p. 522): another form of Standing's equation than rodlift has.

    The book: ``Bob = 0.9759 + 12(10⁻⁵) CN^1.2`` with ``CN = Rs (γg/γSTO)^0.5 + 1.25 T``,
    "accurate to within five percent for temperatures to 325°F". Brill & Mukherjee (1999,
    Eq. B-15) print the same. rodlift has ``0.972 + 0.000147 F^1.175`` with the same F,
    which is the form of Brill & Beggs (1991, p. 2-7). Over correlating numbers of 164 to
    2,853 the form of rodlift is the higher of the two, by 0.04 to 0.74 %; the largest
    difference is near 1,050.
    """
    rs, fahrenheit, api, gravity = oils()
    stock_tank_oil = 141.5 / (131.5 + api)
    correlating_number = rs * (gravity / stock_tank_oil) ** 0.5 + 1.25 * fahrenheit
    printed = 0.9759 + 12.0e-5 * correlating_number**1.2
    ours = oil.saturated_oil_fvf(
        u.scf_per_stb_to_m3_per_m3(rs), u.degf_to_k(fahrenheit), api, gravity
    )
    difference = ours / printed - 1.0

    assert float(np.min(correlating_number)) == pytest.approx(164.0, abs=0.5)
    assert float(np.max(correlating_number)) == pytest.approx(2853.0, abs=0.5)
    assert float(np.min(difference)) == pytest.approx(0.0004, abs=1e-4)
    assert float(np.max(difference)) == pytest.approx(0.0074, abs=1e-4)
    assert correlating_number.flat[np.argmax(difference)] == pytest.approx(1065.0, abs=0.5)


def test_vazquez_beggs_compressibility_as_printed() -> None:
    """Eq. B-49 (p. 522): the compressibility of an oil above its bubble point.

    The gas gravity of the equation is that "of separator gas at separator pressure of
    100 psig", which is the separator that rodlift assumes when none is given.
    """
    rs, fahrenheit, api, gravity = grid(
        [300.0, 600.0, 1200.0], [150.0, 220.0, 300.0], [20.0, 30.0, 40.0], [0.65, 0.8, 0.95]
    )
    psia = 3000.0
    a1, a2, a3, a4, a5, a6 = -1433.0, 5.0, 17.2, -1180.0, 12.61, 1.0e5
    printed = (a1 + a2 * rs + a3 * fahrenheit + a4 * gravity + a5 * api) / (a6 * psia)
    assert float(np.min(printed)) > 5.0e-6  # 1/psi
    ours = oil.oil_compressibility(
        u.psi_to_pa(psia),
        u.degf_to_k(fahrenheit),
        api,
        gravity,
        u.scf_per_stb_to_m3_per_m3(rs),
        method="vazquez_beggs",
    )
    assert u.per_pa_to_per_psi(ours) == pytest.approx(printed, rel=1e-12)


def dead_oil_of_the_book(api: FloatArray, fahrenheit: FloatArray) -> FloatArray:
    """Eq. B-53 (p. 523): the viscosity of a gas-free oil at atmospheric pressure, cp."""
    return np.asarray(
        10.0 ** (10.0 ** (1.8653 - 0.025086 * api - 0.5644 * np.log10(fahrenheit))) - 1.0
    )


def test_ng_and_egbogah_dead_oil_viscosity_as_printed() -> None:
    """Eq. B-53 (p. 523), for which the book names the paper of Ng & Egbogah (1983).

    Over 10 to 58 °API and 60 to 175 °F, the temperatures of its data by the book.
    """
    api, fahrenheit = grid(
        np.linspace(10.0, 58.0, 13).tolist(), np.linspace(60.0, 175.0, 6).tolist()
    )
    ours = oil.dead_oil_viscosity(u.degf_to_k(fahrenheit), api, method="egbogah_ng")
    assert u.pa_s_to_cp(ours) == pytest.approx(dead_oil_of_the_book(api, fahrenheit), rel=1e-12)


def test_below_10_api_rodlift_leaves_the_equation_of_ng_and_egbogah() -> None:
    """The gravities of Eq. B-53 (p. 523): rodlift stops at 10 °API, the book at 5.

    "This equation is based on data with ranges of 5 to 58°API and 60 to 175°F". rodlift
    takes 11 °API for an oil below 10 °API, with a warning: 197 cp at 150 °F for an oil of
    8 °API, where Eq. B-53 gives 538 cp.
    """
    with pytest.warns(CorrelationRangeWarning, match="not valid below 10 °API; 11 °API is used"):
        ours = oil.dead_oil_viscosity(u.degf_to_k(150.0), 8.0, method="egbogah_ng")
    at_11 = float(dead_oil_of_the_book(np.array(11.0), np.array(150.0)))
    at_8 = float(dead_oil_of_the_book(np.array(8.0), np.array(150.0)))
    assert u.pa_s_to_cp(ours) == pytest.approx(at_11, rel=1e-12)
    assert at_11 == pytest.approx(197.0, abs=0.5)
    assert at_8 == pytest.approx(538.0, abs=0.5)


def test_beggs_robinson_viscosity_with_gas_as_printed() -> None:
    """Eqs. B-54 to B-56 (pp. 523-524): the viscosity of an oil with gas in solution."""
    dead, rs = grid([0.5, 2.0, 10.0, 100.0], [20.0, 100.0, 500.0, 1000.0, 2000.0])
    a = 10.715 * (rs + 100.0) ** -0.515
    b = 5.44 * (rs + 150.0) ** -0.338
    ours = oil.live_oil_viscosity(
        u.cp_to_pa_s(dead), u.scf_per_stb_to_m3_per_m3(rs), method="beggs_robinson"
    )
    assert u.pa_s_to_cp(ours) == pytest.approx(a * dead**b, rel=1e-12)


def test_vazquez_beggs_viscosity_above_the_bubble_point_with_rounded_constants() -> None:
    """Eqs. B-57 and B-58 (p. 524): the power is written with e where rodlift has 10.

    The book: ``B = C1 p^C2 EXP(C3 + C4 p)`` with C3 = −11.513 and C4 = −8.98 × 10⁻⁵.
    rodlift, with Brill & Mukherjee (1999, Eq. B-42): ``2.6 p^1.187 10^(−3.9 × 10⁻⁵ p − 5)``,
    and 5 ln 10 = 11.5129, 3.9 × 10⁻⁵ ln 10 = 8.9801 × 10⁻⁵. The rounding of the book is
    7 × 10⁻⁵ in the power, and up to 1.2 × 10⁻⁴ in the viscosity over bubble points of 500
    to 5,000 psia and pressures up to 9,500 psig, the highest of the data by the book.
    """
    bubble_point, part = grid(
        [500.0, 1000.0, 2000.0, 3000.0, 5000.0], np.linspace(0.02, 1.0, 50).tolist()
    )
    psia = bubble_point + part * (9500.0 + 14.7 - bubble_point)
    c1, c2, c3, c4 = 2.6, 1.187, -11.513, -8.98e-5
    power = c1 * psia**c2 * np.exp(c3 + c4 * psia)
    printed = 1.3 * (psia / bubble_point) ** power
    ours = u.pa_s_to_cp(
        oil.undersaturated_oil_viscosity(
            u.cp_to_pa_s(1.3), u.psi_to_pa(psia), u.psi_to_pa(bubble_point), method="vazquez_beggs"
        )
    )
    difference = ours / printed - 1.0

    assert float(np.max(printed / 1.3)) > 5.0  # the viscosity grows fivefold on the way
    assert float(np.min(difference)) > 0.0
    assert float(np.max(difference)) == pytest.approx(1.2e-4, abs=1e-5)
    with_ten = c1 * psia**c2 * 10.0 ** (-3.9e-5 * psia - 5.0)
    assert with_ten / power - 1.0 == pytest.approx(7.0e-5, abs=5e-6)


# --------------------------------------------------------------------------- #
# Water
# --------------------------------------------------------------------------- #
# The brine of Examples 16-5 to 16-8 and 16-11: 6.8 % of solids, 3,176 psia and 165 °F.
BRINE_PRESSURE = u.psi_to_pa(3176.0)
BRINE_TEMPERATURE = float(u.degf_to_k(165.0))
BRINE_SOLIDS = 6.8  # weight percent
BRINE_SG = 65.40 / 62.368  # Example 16-7 (p. 450)


def brine_density_of_the_book(solids: FloatArray) -> FloatArray:
    """Eq. B-64 (p. 525): brine density at 14.7 psia and 60 °F, lb/ft³, at a weight percent."""
    return np.asarray(62.368 + 0.438603 * solids + 1.60074e-3 * solids**2)


def methane_in_water_of_the_book(psia: FloatArray, fahrenheit: FloatArray) -> FloatArray:
    """Eqs. B-65 to B-68 (p. 526): methane in solution in pure water, scf/STB."""
    t = fahrenheit
    a = 8.15839 - 6.12265e-2 * t + 1.91663e-4 * t**2 - 2.1654e-7 * t**3
    b = 1.01021e-2 - 7.44241e-5 * t + 3.05553e-7 * t**2 - 2.94883e-10 * t**3
    c = -9.02505 + 0.130237 * t - 8.53425e-4 * t**2 + 2.34122e-6 * t**3 - 2.37049e-9 * t**4
    return np.asarray(a + b * psia + c * 1.0e-7 * psia**2)


def salinity_ratio_of_the_book(solids: float, fahrenheit: float) -> float:
    """Eq. B-69 (p. 526): gas in solution in a brine over that in pure water."""
    return float(10.0 ** (-0.0840655 * solids * fahrenheit**-0.285854))


def water_volume_factor_of_the_book(psia: FloatArray, fahrenheit: FloatArray) -> FloatArray:
    """Eqs. B-62 and B-63 (p. 525) in Eq. 16-1 (p. 446): the formation volume factor of water."""
    p, t = psia, fahrenheit
    with_temperature = -1.0001e-2 + 1.33391e-4 * t + 5.50654e-7 * t**2
    with_pressure = (
        -1.95301e-9 * p * t - 1.72834e-13 * p**2 * t - 3.58922e-7 * p - 2.25341e-10 * p**2
    )
    return np.asarray((1.0 + with_pressure) * (1.0 + with_temperature))


def test_examples_16_6_and_16_7_density_and_gravity_of_a_brine() -> None:
    """Examples 16-6 and 16-7 (pp. 449-450): 65.40 lb/cu ft and a gravity of 1.049.

    "ρw = 65.40 lb/cu ft at 14.65 psia and 60°F, 6.8% solids, Figure 16-8", and Eq. B-64,
    which "fits Figure 16-8 to within 0.1%", gives 65.42. Then "γw = 65.40 lb/cu ft/62.368
    lb/cu ft = 1.049". rodlift goes the other way, from the gravity of a water to its
    solids: 7.02 % for that gravity, where the example has 6.8 %.
    """
    printed = float(brine_density_of_the_book(np.array(BRINE_SOLIDS)))
    assert printed == pytest.approx(65.42, abs=0.005)
    assert printed == pytest.approx(65.40, rel=1e-3)
    gravity = 65.40 / 62.368
    assert gravity == pytest.approx(1.049, abs=5e-4)
    assert water.salinity_ppm(gravity) == pytest.approx(70_240.0, abs=10.0)


def test_the_solids_of_a_water_of_known_gravity() -> None:
    """Eq. B-64 (p. 525) beside the conversion of rodlift, ``S = 100 (γw − 1)/(0.66 γw)``.

    For the density that Eq. B-64 gives a brine, rodlift finds 4.7 % more solids than the
    brine has at 5 %, 1.1 % more at 15 % and 2.4 % less at 25 %. In ``γw − 1 = k γw S/100``
    the book has k from 0.689 at 6 % to 0.644 at 25 %, and rodlift 0.66 throughout.
    """
    solids = np.array([5.0, 6.0, 10.0, 15.0, 20.0, 25.0])
    gravity = brine_density_of_the_book(solids) / 62.368
    ours = water.salinity_ppm(gravity) / 1.0e4
    assert ours / solids - 1.0 == pytest.approx(
        [0.047, 0.044, 0.029, 0.011, -0.007, -0.024], abs=6e-4
    )
    k = (gravity - 1.0) / (gravity * solids / 100.0)
    assert k[1] == pytest.approx(0.689, abs=5e-4)
    assert k[-1] == pytest.approx(0.644, abs=5e-4)
    assert np.all(np.diff(k) < 0.0)


def test_example_16_5_water_formation_volume_factor() -> None:
    """Example 16-5 (pp. 447-448): Bw = 1.022 at 3,176 psia and 165 °F.

    "ΔVwT = 0.027 at 165°F, Figure 16-6" and "ΔVwp = −0.0047 at 3176 psia and 165°F,
    Figure 16-7", which Eqs. B-62 and B-63 give as well. The book says of its correlation
    that it agrees "with the limited published experimental data to within one percent".
    rodlift has Gould's equation: 1.013 at that state, 0.9 % below the example, and
    between 1.05 % below and 0.45 % above the equations of the book from 100 to 300 °F and
    1,000 to 5,000 psia.
    """
    printed = float(water_volume_factor_of_the_book(np.array(3176.0), np.array(165.0)))
    assert printed == pytest.approx(1.022, abs=5e-4)
    ours = water.water_fvf(BRINE_PRESSURE, BRINE_TEMPERATURE)
    assert ours == pytest.approx(1.013, abs=5e-4)
    assert ours / 1.022 - 1.0 == pytest.approx(-0.009, abs=5e-4)

    fahrenheit, psia = grid(
        np.linspace(100.0, 300.0, 21).tolist(), np.linspace(1000.0, 5000.0, 21).tolist()
    )
    difference = water.water_fvf(u.psi_to_pa(psia), u.degf_to_k(fahrenheit)) / (
        water_volume_factor_of_the_book(psia, fahrenheit)
    )
    assert float(np.min(difference)) - 1.0 == pytest.approx(-0.0105, abs=5e-4)
    assert float(np.max(difference)) - 1.0 == pytest.approx(0.0045, abs=5e-4)


def test_methane_in_pure_water_the_chart_of_rodlift_beside_the_equations_of_the_book() -> None:
    """Eqs. B-65 to B-68 (p. 526) at the points of rodlift's table of the same chart.

    The chart is that of Culberson & McKetta (Fig. 16-10 of the book). The equations fit
    it "to within five percent for the full range of temperature and for pressures from
    1000 to 10,000 psia. Do not use these equations at pressures below 1000 psia."
    rodlift has the chart as a table, traced on another reproduction of it. Its 64 points
    from 1,000 psia up are between 9.5 % below the equations (1,000 psia and 310 °F: 7.67
    for 8.47 scf/STB) and 10.1 % above them (2,000 psia and 80 °F: 16.62 for 15.09), and
    2.9 % away on average; 50 are within 5 %, and 62 within 8 %.
    """
    psia, fahrenheit = grid(
        [1000.0, 1500.0, 2000.0, 3000.0, 4000.0, 5000.0, 7000.0, 10000.0],
        [80.0, 110.0, 150.0, 190.0, 230.0, 270.0, 310.0, 340.0],
    )
    printed = methane_in_water_of_the_book(psia, fahrenheit)
    ours = u.m3_per_m3_to_scf_per_stb(
        water.water_gas_solubility(u.psi_to_pa(psia), u.degf_to_k(fahrenheit))
    )
    difference = ours / printed - 1.0

    assert ours == pytest.approx(water._CM_RW[3:, :], rel=1e-12)  # the points of the table
    assert float(np.min(difference)) == pytest.approx(-0.095, abs=0.001)
    assert (ours[0, 6], printed[0, 6]) == pytest.approx((7.67, 8.47), abs=0.005)
    assert float(np.max(difference)) == pytest.approx(0.101, abs=0.001)
    assert (ours[2, 0], printed[2, 0]) == pytest.approx((16.62, 15.09), abs=0.005)
    assert np.abs(difference).mean() == pytest.approx(0.029, abs=0.001)
    assert np.count_nonzero(np.abs(difference) <= 0.05) == 50
    assert np.count_nonzero(np.abs(difference) <= 0.08) == 62


@pytest.mark.parametrize(
    ("fahrenheit", "with_30_percent", "with_10_percent"),
    [
        (70.0, 0.0035, 0.0012),
        (100.0, -0.0038, -0.0013),
        (150.0, 0.0402, 0.0132),
        (200.0, 0.0042, 0.0014),
        (250.0, -0.0057, -0.0019),
    ],
)
def test_the_correction_for_solids_beside_the_equation_of_the_book(
    fahrenheit: float, with_30_percent: float, with_10_percent: float
) -> None:
    """Eq. B-69 (p. 526) at the five temperatures of rodlift's table of the same chart.

    The chart is Fig. 16-11 of the book, and its equation "fits Figure 16-11 to within
    three percent". rodlift has, for each temperature, the logarithm of the ratio at
    300,000 ppm, and takes it in proportion to the solids. At 70, 100, 200 and 250 °F the
    ratio of rodlift at 30 % of solids is within 0.6 % of the equation. At 150 °F it is
    4.0 % above it: 0.260 for 0.250. With 10 % of solids the difference there is 1.3 %.

    30 % is beyond the 26 % at which the chart of brine density ends (Fig. 16-8 of the
    book), from which rodlift finds the solids of a gravity: it says so.
    """
    pressure, temperature = u.psi_to_pa(3000.0), u.degf_to_k(fahrenheit)
    pure = water.water_gas_solubility(pressure, temperature)
    for solids, difference in ((30.0, with_30_percent), (10.0, with_10_percent)):
        gravity = 1.0 / (1.0 - 0.0066 * solids)  # by the conversion of rodlift
        with warnings.catch_warnings(record=True) as said:
            warnings.simplefilter("always")
            assert water.salinity_ppm(gravity) == pytest.approx(1.0e4 * solids, rel=1e-12)
            ours = water.water_gas_solubility(pressure, temperature, gravity) / pure
        assert [str(w.message).partition(":")[0] for w in said] == [
            "the dissolved solids found from water_sg are extrapolated"
        ] * (2 if solids > 26.0 else 0)
        printed = salinity_ratio_of_the_book(solids, fahrenheit)
        assert ours / printed - 1.0 == pytest.approx(difference, abs=1e-4)


def test_example_16_8_gas_in_solution_in_a_brine() -> None:
    """Example 16-8 (pp. 450-451): 11.6 scf/STB in the brine at 3,176 psia and 165 °F.

    "Rsw = 15.7 scf/STB of pure water at 3176 psia and 165°F, Figure 16-10", then
    "Adjustment = 0.74 for 6.8% brine, Figure 16-11" and "Rsw = (15.7)(0.74) = 11.6
    scf/STB". The equations of the book give 15.6 and 0.737. rodlift reads 16.1 scf/STB in
    its table for pure water, 2.5 % above the example, and for a water of the gravity of
    Example 16-7 a ratio of 0.733 and 11.8 scf/STB, 1.7 % above the example.
    """
    of_the_example = 15.7 * 0.74
    assert of_the_example == pytest.approx(11.6, abs=0.05)
    printed = float(methane_in_water_of_the_book(np.array(3176.0), np.array(165.0)))
    assert printed == pytest.approx(15.6, abs=0.05)
    assert salinity_ratio_of_the_book(BRINE_SOLIDS, 165.0) == pytest.approx(0.7365, abs=1e-4)

    pure = u.m3_per_m3_to_scf_per_stb(water.water_gas_solubility(BRINE_PRESSURE, BRINE_TEMPERATURE))
    brine = u.m3_per_m3_to_scf_per_stb(
        water.water_gas_solubility(BRINE_PRESSURE, BRINE_TEMPERATURE, BRINE_SG)
    )
    assert pure == pytest.approx(16.1, abs=0.05)
    assert pure / 15.7 - 1.0 == pytest.approx(0.025, abs=0.001)
    assert brine / pure == pytest.approx(0.733, abs=5e-4)
    assert brine == pytest.approx(11.8, abs=0.05)
    assert brine / 11.6 - 1.0 == pytest.approx(0.017, abs=0.001)


def test_example_16_11_viscosity_of_a_brine() -> None:
    """Example 16-11 (p. 458): 0.44 cp at atmospheric pressure, 0.49 cp at 3,176 psia.

    "μw1 = 0.44 cp at 165°F and 6.8 wt % solids, Figure 16-16", then "μw/μw1 = 1.12 at
    3176 psia, Figure 16-17" and "μw = (0.44)(1.12) = 0.49 cp". rodlift has the viscosity
    of water at low pressure, from another chart: 0.467 cp for a water of the gravity of
    Example 16-7, which is 6 % above the first number of the example. It has no effect of
    pressure, and so is 5 % below the second.
    """
    of_the_example = 0.44 * 1.12
    assert of_the_example == pytest.approx(0.49, abs=0.005)
    ours = u.pa_s_to_cp(water.water_viscosity(BRINE_TEMPERATURE, BRINE_SG))
    assert ours == pytest.approx(0.467, abs=5e-4)
    assert ours / 0.44 - 1.0 == pytest.approx(0.062, abs=0.001)
    assert ours / 0.49 - 1.0 == pytest.approx(-0.047, abs=0.001)
