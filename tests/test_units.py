"""Converters of force, torque and volumetric rate, and their factors (#102).

The published factors are those of NIST Special Publication 811 (2008 edition), *Guide
for the Use of the International System of Units (SI)*, Appendix B.8, "Factors for units
listed alphabetically", read on the web pages of NIST. A factor is printed there to seven
significant digits, or in bold when it is exact.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rodlift import units
from rodlift._typing import ArrayLike, FloatOrArray

Converter = Callable[[ArrayLike], FloatOrArray]

#: The new converters, to SI and back.
PAIRS: Final[dict[str, tuple[Converter, Converter]]] = {
    "lbf": (units.lbf_to_n, units.n_to_lbf),
    "in_lbf": (units.in_lbf_to_n_m, units.n_m_to_in_lbf),
    "m3_per_day": (units.m3_per_day_to_m3_per_s, units.m3_per_s_to_m3_per_day),
    "bbl_per_day": (units.bbl_per_day_to_m3_per_s, units.m3_per_s_to_bbl_per_day),
    "scf_per_day": (units.scf_per_day_to_m3_per_s, units.m3_per_s_to_scf_per_day),
}
#: The value in SI of one of each unit.
ONE: Final = {
    "lbf": units.LBF,
    "in_lbf": units.IN_LBF,
    "m3_per_day": units.M3_PER_DAY,
    "bbl_per_day": units.BBL_PER_DAY,
    "scf_per_day": units.SCF_PER_DAY,
}
pairs = pytest.mark.parametrize("unit", sorted(PAIRS))


# --------------------------------------------------------------------------- #
# Published factors
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("value", "digits", "power_of_ten"),
    [
        # "pound-force (lbf)" to "newton (N)": 4.448 222 E+00
        (units.lbf_to_n(1.0), "4.448 222", 0),
        # "pound-force inch (lbf · in)" to "newton meter (N · m)": 1.129 848 E-01
        (units.in_lbf_to_n_m(1.0), "1.129 848", -1),
        # "pound-force foot (lbf · ft)" to "newton meter (N · m)": 1.355 818 E+00.
        # A foot is twelve inches.
        (units.in_lbf_to_n_m(12.0), "1.355 818", 0),
        # "psi (pound-force per square inch) (lbf/in2)" to "pascal (Pa)": 6.894 757 E+03
        (units.PSI, "6.894 757", 3),
        # "barrel [for petroleum, 42 gallons (U.S.)] (bbl)" to "cubic meter (m3)":
        # 1.589 873 E-01. A barrel a day for a day.
        (units.m3_per_s_to_m3_per_day(units.bbl_per_day_to_m3_per_s(1.0)), "1.589 873", -1),
        # "gallon (U.S.) per day (gal/d)" to "cubic meter per second (m3/s)":
        # 4.381 264 E-08. The barrel of the row above is 42 of these gallons.
        (units.bbl_per_day_to_m3_per_s(1.0 / 42.0), "4.381 264", -8),
        # "cubic foot per second (ft3/s)" to "cubic meter per second (m3/s)":
        # 2.831 685 E-02. A day has 86,400 seconds (the row of the day, below).
        (units.scf_per_day_to_m3_per_s(86_400.0), "2.831 685", -2),
        # "cubic foot per minute (ft3/min)" to "cubic meter per second (m3/s)":
        # 4.719 474 E-04. A day has 1,440 minutes.
        (units.scf_per_day_to_m3_per_s(1_440.0), "4.719 474", -4),
    ],
)
def test_factors_of_nist_sp_811(value: float, digits: str, power_of_ten: int) -> None:
    """Each factor as printed, to half a unit of its seventh significant digit."""
    printed = float(digits.replace(" ", "")) * 10.0**power_of_ten
    assert value == pytest.approx(printed, rel=0.0, abs=0.5e-6 * 10.0**power_of_ten)


def test_exact_factors_of_nist_sp_811() -> None:
    # "day (d)" to "second (s)": 8.64 E+04, in bold.
    assert units.m3_per_s_to_m3_per_day(1.0) == 8.64e4
    assert units.m3_per_day_to_m3_per_s(8.64e4) == 1.0
    assert units.M3_PER_DAY == 1.0 / 8.64e4
    # Footnote 23, of the pound-force: "the exact conversion factor is
    # 4.448 221 615 260 5 E+00", the pound of 0.453 592 37 kg (footnote 22) at the
    # standard acceleration of gravity, 9.806 65 m/s².
    assert units.LBF == 4.4482216152605
    assert units.LBF == units.LBM * 9.80665
    assert units.LBM == 0.45359237


# --------------------------------------------------------------------------- #
# Identities
# --------------------------------------------------------------------------- #
def test_factors_follow_from_one_another() -> None:
    # A torque of one pound-force on an arm of one inch.
    assert units.IN_LBF == units.LBF * units.INCH
    # A pound-force on a square inch: the number that the pressure factor had before
    # the pound-force had a name, to the last bit.
    assert units.PSI == units.LBM * 9.80665 / units.INCH**2
    on_a_square_inch = units.PSI * units.INCH**2
    assert on_a_square_inch == pytest.approx(units.LBF, rel=1e-15)
    # A barrel a day.
    in_a_day = units.BBL_PER_DAY / units.M3_PER_DAY
    assert in_a_day == pytest.approx(units.BBL, rel=1e-15)
    # A standard cubic foot a day, and the cubic feet in a barrel.
    in_a_day = units.SCF_PER_DAY / units.M3_PER_DAY
    assert in_a_day == pytest.approx(units.FT3, rel=1e-15)
    ratio = units.SCF_PER_DAY / units.BBL_PER_DAY
    assert ratio == pytest.approx(units.SCF_PER_STB, rel=1e-15)


@pairs
def test_one_unit_is_its_factor(unit: str) -> None:
    to_si, from_si = PAIRS[unit]
    assert to_si(1.0) == pytest.approx(ONE[unit], rel=1e-15)
    assert from_si(ONE[unit]) == pytest.approx(1.0, rel=1e-15)
    assert to_si(0.0) == 0.0
    assert from_si(0.0) == 0.0


def test_a_gas_rate_over_an_oil_rate_is_a_gas_oil_ratio() -> None:
    """scf/d over bbl/d is scf/STB, and the three converters agree on it."""
    gas, oil = 120_000.0, 150.0  # scf/d and bbl/d: 800 scf/STB
    ratio = units.scf_per_day_to_m3_per_s(gas) / units.bbl_per_day_to_m3_per_s(oil)
    assert ratio == pytest.approx(units.scf_per_stb_to_m3_per_m3(gas / oil), rel=1e-14)


@pairs
def test_a_number_gives_a_float_and_an_array_gives_an_array(unit: str) -> None:
    for convert in PAIRS[unit]:
        assert type(convert(2.5)) is float
        assert type(convert(3)) is float  # a whole number is a number
        given_array = np.array([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]])
        kept = given_array.copy()
        array = convert(given_array)
        assert isinstance(array, np.ndarray)
        assert array.shape == (2, 3)
        assert np.array_equal(given_array, kept)  # the argument is left as it was
        assert array[1, 2] == convert(6.0)
        from_list = convert([1.0, 2.0])
        assert isinstance(from_list, np.ndarray)
        assert from_list.tolist() == [convert(1.0), convert(2.0)]


# --------------------------------------------------------------------------- #
# Properties
# --------------------------------------------------------------------------- #
#: A quantity of either sign over twenty-one decades, or none of it.
quantity = st.one_of(st.just(0.0), st.floats(1e-9, 1e12), st.floats(-1e12, -1e-9))


@pairs
@given(x=quantity, y=quantity)
@settings(max_examples=300, deadline=None)
def test_converters_are_inverse_and_linear(unit: str, x: float, y: float) -> None:
    to_si, from_si = PAIRS[unit]
    for convert, back in ((to_si, from_si), (from_si, to_si)):
        # At most four rounded operations there and back: a few units in the last place.
        assert back(convert(x)) == pytest.approx(x, rel=1e-15, abs=0.0)
        # A factor and nothing else: twice the quantity is twice the value, to the last
        # bit, the sign is kept, and the order of two quantities is kept.
        assert convert(2.0 * x) == 2.0 * convert(x)
        assert convert(-x) == -convert(x)
        assert (convert(x) > 0.0) == (x > 0.0)
        if x <= y:
            assert convert(x) <= convert(y)
