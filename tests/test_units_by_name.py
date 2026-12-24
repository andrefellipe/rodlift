"""A value with the name of its unit, to SI and back (#380).

The published factors are those of NIST Special Publication 811 (2008 edition), *Guide
for the Use of the International System of Units (SI)*, Appendix B.8, "Factors for units
listed alphabetically", read on the web pages of NIST on 17 December 2026. A factor is
printed there to seven significant digits, or in bold when it is exact. The factor of
the square inch was read in Appendix B.9 of the same guide, under "Area and Second
Moment of Area".
"""

from __future__ import annotations

import itertools
import math
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Final

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rodlift import units
from rodlift._typing import ArrayLike, FloatOrArray
from rodlift.exceptions import InvalidInputError
from rodlift.units import UNITS_BY_KIND, from_si, parse_quantity, to_si

Converter = Callable[[ArrayLike], FloatOrArray]

#: Every unit, with its kind.
EVERY: Final = [(kind, unit) for kind, names in UNITS_BY_KIND.items() for unit in names]
every = pytest.mark.parametrize(("kind", "unit"), EVERY)

#: The names that the module converts with a function of its own, to SI and back.
FUNCTIONS: Final[dict[tuple[str, str], tuple[Converter, Converter]]] = {
    ("pressure", "psi"): (units.psi_to_pa, units.pa_to_psi),
    ("stress", "psi"): (units.psi_to_pa, units.pa_to_psi),
    ("temperature", "degC"): (units.degc_to_k, units.k_to_degc),
    ("temperature", "degF"): (units.degf_to_k, units.k_to_degf),
    ("temperature", "degR"): (units.degr_to_k, units.k_to_degr),
    ("length", "ft"): (units.ft_to_m, units.m_to_ft),
    ("length", "in"): (units.in_to_m, units.m_to_in),
    ("liquid_rate", "m3/d"): (units.m3_per_day_to_m3_per_s, units.m3_per_s_to_m3_per_day),
    ("liquid_rate", "bbl/d"): (units.bbl_per_day_to_m3_per_s, units.m3_per_s_to_bbl_per_day),
    ("gas_rate", "m3/d"): (units.m3_per_day_to_m3_per_s, units.m3_per_s_to_m3_per_day),
    ("gas_rate", "scf/d"): (units.scf_per_day_to_m3_per_s, units.m3_per_s_to_scf_per_day),
    ("gas_oil_ratio", "scf/STB"): (units.scf_per_stb_to_m3_per_m3, units.m3_per_m3_to_scf_per_stb),
    ("viscosity", "cP"): (units.cp_to_pa_s, units.pa_s_to_cp),
    ("density", "lbm/ft3"): (units.lbm_per_ft3_to_kg_per_m3, units.kg_per_m3_to_lbm_per_ft3),
    ("force", "lbf"): (units.lbf_to_n, units.n_to_lbf),
    ("torque", "in.lbf"): (units.in_lbf_to_n_m, units.n_m_to_in_lbf),
    ("compressibility", "1/psi"): (units.per_psi_to_per_pa, units.per_pa_to_per_psi),
}

#: Numbers that have no short form in binary, of both signs, and the zero.
AWKWARD: Final = np.array([0.0, 1.0, -1.0, 0.1, 1 / 3, 14.696, 2.441, 59.99, -40.0, 1234.5678e3])

#: The page of the units, in the two languages. A source distribution has no pages.
ROOT: Final = Path(__file__).resolve().parents[1]
PAGES: Final = [ROOT / "docs" / "units.md", ROOT / "docs" / "units.pt-BR.md"]

#: The four gauge pressures, each with the absolute unit that it is read in.
GAUGES: Final = {"psig": "psi", "barg": "bar", "kPag": "kPa", "kgf/cm2g": "kgf/cm2"}


# --------------------------------------------------------------------------- #
# Against the converters of the module, and the published factors
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(("kind", "unit"), sorted(FUNCTIONS))
def test_a_name_gives_what_the_function_of_the_unit_gives(kind: str, unit: str) -> None:
    """To the last bit, there and back, on numbers and on an array."""
    there, back = FUNCTIONS[kind, unit]
    assert np.array_equal(to_si(AWKWARD, unit, kind=kind), there(AWKWARD))
    assert np.array_equal(from_si(AWKWARD, unit, kind=kind), back(AWKWARD))
    for x in AWKWARD.tolist():
        assert to_si(x, unit, kind=kind) == there(x)
        assert from_si(x, unit, kind=kind) == back(x)


def test_surface_tension_is_the_function_of_the_module() -> None:
    """The module has dyn/cm to N/m, and not the way back."""
    assert np.array_equal(to_si(AWKWARD, "dyn/cm"), units.dyn_per_cm_to_n_per_m(AWKWARD))
    assert np.array_equal(to_si(AWKWARD, "mN/m"), units.dyn_per_cm_to_n_per_m(AWKWARD))


@pytest.mark.parametrize(
    ("kind", "unit", "digits", "power_of_ten"),
    [
        # "degree (angle) (°)" to "radian (rad)": 1.745 329 E-02
        ("angle", "deg", "1.745 329", -2),
        # "horsepower (550 ft · lbf/s) (hp)" to "watt (W)": 7.456 999 E+02
        ("power", "hp", "7.456 999", 2),
        # "horsepower (metric)" to "watt (W)": 7.354 988 E+02
        ("power", "cv", "7.354 988", 2),
        # "degree Fahrenheit (temperature interval) (°F)" to "kelvin (K)": 5.555 556 E-01
        ("temperature_difference", "degF", "5.555 556", -1),
        # "degree Rankine (temperature interval) (°R)" to "kelvin (K)": 5.555 556 E-01
        ("temperature_difference", "degR", "5.555 556", -1),
    ],
)
def test_factors_of_nist_sp_811(kind: str, unit: str, digits: str, power_of_ten: int) -> None:
    """Each factor as printed, to half a unit of its seventh significant digit."""
    printed = float(digits.replace(" ", "")) * 10.0**power_of_ten
    one = to_si(1.0, unit, kind=kind)
    assert one == pytest.approx(printed, rel=0.0, abs=0.5e-6 * 10.0**power_of_ten)


@pytest.mark.parametrize(
    ("kind", "unit", "printed"),
    [
        # "atmosphere, standard (atm)" to "pascal (Pa)": 1.013 25 E+05, in bold
        ("pressure", "atm", 1.01325e5),
        # "bar (bar)" to "pascal (Pa)": 1.0 E+05, in bold
        ("pressure", "bar", 1.0e5),
        # "kilogram-force per square centimeter (kgf/cm2)" to "pascal (Pa)": 9.806 65 E+04,
        # in bold
        ("pressure", "kgf/cm2", 9.80665e4),
        # "kilogram-force (kgf)" to "newton (N)": 9.806 65 E+00, in bold
        ("force", "kgf", 9.80665),
        # "centipoise (cP)" to "pascal second (Pa · s)": 1.0 E-03, in bold
        ("viscosity", "cP", 1.0e-3),
        # "foot per second (ft/s)" to "meter per second (m/s)": 3.048 E-01, in bold
        ("velocity", "ft/s", 3.048e-1),
        # "gram per cubic centimeter (g/cm3)" to "kilogram per cubic meter (kg/m3)":
        # 1.0 E+03, in bold
        ("density", "g/cm3", 1.0e3),
        # "degree Celsius (temperature interval) (°C)" to "kelvin (K)": 1.0 E+00, in bold
        ("temperature_difference", "degC", 1.0),
        # "square inch (in2)" to "square meter (m2)": 6.4516 E-04, in bold
        ("area", "in2", 6.4516e-4),
        # "centistokes (cSt)" to "meter squared per second (m2/s)": 1.0 E-06, in bold
        ("kinematic_viscosity", "cSt", 1.0e-6),
    ],
)
def test_exact_factors_of_nist_sp_811(kind: str, unit: str, printed: float) -> None:
    assert to_si(1.0, unit, kind=kind) == printed


def test_temperatures_of_nist_sp_811() -> None:
    """The three formulas of the table: T/K = t/°C + 273.15, (t/°F + 459.67)/1.8, (T/°R)/1.8."""
    assert to_si(0.0, "degC", kind="temperature") == 273.15
    assert to_si(-459.67, "degF", kind="temperature") == 0.0
    assert to_si(32.0, "degF", kind="temperature") == pytest.approx(273.15, rel=1e-15)
    assert to_si(491.67, "degR", kind="temperature") == pytest.approx(273.15, rel=1e-15)


def test_factors_follow_from_the_definitions() -> None:
    # A mechanical horsepower lifts 550 pounds-force by one foot in a second, and a metric
    # one 75 kilograms-force by one metre.
    assert to_si(1.0, "hp") == 550.0 * units.FT * units.LBF
    assert to_si(1.0, "cv") == 75.0 * to_si(1.0, "kgf")
    # A kilogram-force on a square centimetre, and the pound-force that is defined by the
    # same gravity.
    on_a_square_centimetre = to_si(1.0, "kgf") / to_si(1.0, "cm") ** 2
    assert to_si(1.0, "kgf/cm2", kind="pressure") == pytest.approx(
        on_a_square_centimetre, rel=1e-15
    )
    assert units.LBM * to_si(1.0, "kgf") == units.LBF
    # A standard atmosphere is the standard pressure of the module.
    assert to_si(1.0, "atm") == units.P_STANDARD
    # Half a turn.
    assert to_si(180.0, "deg") == math.pi
    # A square inch is an inch by an inch, and a square centimetre a hundredth of a metre
    # by a hundredth of a metre.
    assert to_si(1.0, "in2") == units.INCH**2
    assert to_si(1.0, "cm2") == pytest.approx(to_si(1.0, "cm") ** 2, rel=1e-15)
    # A thousand standard cubic feet, a pressure over a length, a rate over a pressure.
    assert to_si(1.0, "Mscf/d") == pytest.approx(to_si(1000.0, "scf/d"), rel=1e-15)
    assert to_si(1.0, "psi/ft") == pytest.approx(units.PSI / units.FT, rel=1e-15)
    per_psi = to_si(1.0, "bbl/d", kind="liquid_rate") / units.PSI
    assert to_si(1.0, "bbl/d/psi") == pytest.approx(per_psi, rel=1e-15)
    per_kpa = to_si(1.0, "m3/d", kind="liquid_rate") / 1.0e3
    assert to_si(1.0, "m3/d/kPa") == pytest.approx(per_kpa, rel=1e-15)
    # The prefixes.
    for kind, unit, factor in [
        ("pressure", "kPa", 1.0e3),
        ("pressure", "MPa", 1.0e6),
        ("stress", "MPa", 1.0e6),
        ("stress", "GPa", 1.0e9),
        ("pressure_difference", "kPa", 1.0e3),
        ("pressure_difference", "MPa", 1.0e6),
        ("area", "cm2", 1.0e-4),
        ("kinematic_viscosity", "mm2/s", 1.0e-6),
        ("length", "mm", 1.0e-3),
        ("length", "cm", 1.0e-2),
        ("force", "kN", 1.0e3),
        ("torque", "kN.m", 1.0e3),
        ("power", "kW", 1.0e3),
        ("viscosity", "mPa.s", 1.0e-3),
        ("surface_tension", "mN/m", 1.0e-3),
        ("pressure_gradient", "kPa/m", 1.0e3),
        ("fraction", "%", 1.0e-2),
    ]:
        assert to_si(1.0, unit, kind=kind) == factor


# --------------------------------------------------------------------------- #
# The list
# --------------------------------------------------------------------------- #
def test_the_first_unit_of_a_kind_is_the_one_of_the_library() -> None:
    first = {kind: names[0] for kind, names in UNITS_BY_KIND.items()}
    assert first == {
        "pressure": "Pa",
        "pressure_difference": "Pa",
        "temperature": "K",
        "temperature_difference": "K",
        "length": "m",
        "area": "m2",
        "liquid_rate": "m3/s",
        "gas_rate": "m3/s",
        "gas_oil_ratio": "m3/m3",
        "viscosity": "Pa.s",
        "kinematic_viscosity": "m2/s",
        "density": "kg/m3",
        "force": "N",
        "torque": "N.m",
        "stress": "Pa",
        "pumping_speed": "1/min",
        "time": "s",
        "damping_coefficient": "1/s",
        "power": "W",
        "angle": "rad",
        "fraction": "1",
        "compressibility": "1/Pa",
        "surface_tension": "N/m",
        "velocity": "m/s",
        "pressure_gradient": "Pa/m",
        "productivity_index": "m3/s/Pa",
    }
    for kind, unit in first.items():
        assert np.array_equal(to_si(AWKWARD, unit, kind=kind), AWKWARD)
        assert np.array_equal(from_si(AWKWARD, unit, kind=kind), AWKWARD)


@pytest.mark.skipif(not (ROOT / "docs").is_dir(), reason="no docs folder")
@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.name)
def test_the_table_of_the_page_is_the_list(page: Path) -> None:
    """A row of the table has a kind, its first unit and its other units, in their order."""
    rows: dict[str, tuple[str, ...]] = {}
    for line in page.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 3 and re.fullmatch(r"`[a-z_]+`", cells[0]):
            rows[cells[0].strip("`")] = tuple(re.findall(r"`([^`]+)`", cells[1] + cells[2]))
    assert rows == dict(UNITS_BY_KIND)
    assert list(rows) == list(UNITS_BY_KIND)


def test_the_list_cannot_be_changed() -> None:
    with pytest.raises(TypeError):
        UNITS_BY_KIND["length"] = ("m",)  # type: ignore[index]
    assert isinstance(UNITS_BY_KIND["length"], tuple)


def test_names_are_plain_text_and_the_other_spellings_stand_for_one_of_them() -> None:
    names = {unit for _, unit in EVERY}
    for name in names:
        assert name.isascii()
        assert name == name.strip()
        assert " " not in name
    aliases = units._ALIASES
    assert not set(aliases) & names
    assert set(aliases.values()) <= names


@pytest.mark.parametrize(
    ("other", "name", "kind"),
    [
        ("psia", "psi", "pressure"),
        ("kgf/cm²", "kgf/cm2", "pressure"),
        ("kgf/cm²g", "kgf/cm2g", "pressure"),
        ("°C", "degC", "temperature"),
        ("°F", "degF", "temperature_difference"),
        ("°R", "degR", "temperature"),
        ("m³/s", "m3/s", "gas_rate"),
        ("m³/d", "m3/d", "liquid_rate"),
        ("bpd", "bbl/d", "liquid_rate"),
        ("STB/d", "bbl/d", "liquid_rate"),
        ("m³/m³", "m3/m3", "gas_oil_ratio"),
        ("Pa·s", "Pa.s", "viscosity"),
        ("mPa·s", "mPa.s", "viscosity"),
        ("kg/m³", "kg/m3", "density"),
        ("g/cm³", "g/cm3", "density"),
        ("lbm/ft³", "lbm/ft3", "density"),
        ("N·m", "N.m", "torque"),
        ("kN·m", "kN.m", "torque"),
        ("in·lbf", "in.lbf", "torque"),
        ("spm", "1/min", "pumping_speed"),
        ("m³/s/Pa", "m3/s/Pa", "productivity_index"),
        ("m³/d/kPa", "m3/d/kPa", "productivity_index"),
        ("m²", "m2", "area"),
        ("cm²", "cm2", "area"),
        ("in²", "in2", "area"),
        ("m²/s", "m2/s", "kinematic_viscosity"),
        ("mm²/s", "mm2/s", "kinematic_viscosity"),
    ],
)
def test_another_spelling_is_the_same_unit(other: str, name: str, kind: str) -> None:
    assert np.array_equal(to_si(AWKWARD, other, kind=kind), to_si(AWKWARD, name, kind=kind))
    assert np.array_equal(from_si(AWKWARD, other, kind=kind), from_si(AWKWARD, name, kind=kind))
    assert to_si(2.5, f"  {other} ", kind=kind) == to_si(2.5, name, kind=kind)
    assert other in units._spellings(kind)


def test_psia_is_the_psi_of_a_pressure_and_of_nothing_else() -> None:
    """An absolute pressure is no stress and no difference of pressures."""
    assert to_si(1.0, "psia") == to_si(1.0, "psi", kind="pressure") == units.PSI
    assert parse_quantity("14.696 psia", kind="pressure") == to_si(14.696, "psi")
    for kind, names in (("stress", "Pa, MPa, GPa, psi"), ("pressure_difference", "Pa, kPa")):
        assert "psi" in UNITS_BY_KIND[kind]
        assert "psia" not in units._spellings(kind)
        refusal = (
            f"unit must be a unit of {kind}, one of {names}.*"
            "got 'psia', which is a unit of pressure$"
        )
        with pytest.raises(InvalidInputError, match=refusal):
            to_si(1.0, "psia", kind=kind)
        with pytest.raises(InvalidInputError, match=refusal):
            from_si(1.0, "psia", kind=kind)
    # Every other spelling is read in each kind that has its unit.
    for other, name in units._ALIASES.items():
        kinds = [kind for kind, names in UNITS_BY_KIND.items() if name in names]
        read = [kind for kind in kinds if other in units._spellings(kind)]
        assert read == (["pressure"] if other == "psia" else kinds)


def test_every_other_spelling_is_tried() -> None:
    """The list of the test above is the list of the module."""
    tried = test_another_spelling_is_the_same_unit.pytestmark[0].args[1]  # type: ignore[attr-defined]
    assert {(other, name) for other, name, _ in tried} == set(units._ALIASES.items())


# --------------------------------------------------------------------------- #
# Gauge pressure, and a name of two kinds
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("gauge", sorted(GAUGES))
def test_a_gauge_pressure_is_one_standard_atmosphere_above(gauge: str) -> None:
    absolute = GAUGES[gauge]
    read = np.array([0.0, 1.0, 150.0, 14.696, -5.0])
    assert np.array_equal(to_si(read, gauge), to_si(read, absolute, kind="pressure") + 101_325.0)
    assert to_si(0.0, gauge) == units.P_STANDARD
    assert from_si(units.P_STANDARD, gauge) == 0.0
    # A gauge pressure is not a stress.
    with pytest.raises(InvalidInputError, match="unit must be a unit of stress"):
        to_si(1.0, gauge, kind="stress")


def test_every_gauge_pressure_is_tried() -> None:
    assert set(GAUGES) == {unit for unit in UNITS_BY_KIND["pressure"] if unit.endswith("g")}


def test_a_difference_of_pressures_has_the_units_of_a_pressure_but_the_gauge_ones() -> None:
    """A rise of 100 psi is the same rise on the absolute scale and on the gauge one."""
    pressure = UNITS_BY_KIND["pressure"]
    difference = UNITS_BY_KIND["pressure_difference"]
    assert set(pressure) - set(difference) == {*GAUGES, "atm"}
    assert [unit for unit in pressure if unit in difference] == list(difference)
    for unit in difference:
        there = to_si(AWKWARD, unit, kind="pressure_difference")
        assert np.array_equal(there, to_si(AWKWARD, unit, kind="pressure"))
        assert np.array_equal(there, to_si(AWKWARD, unit))  # the name alone is enough
    for unit in (*GAUGES, "atm"):
        with pytest.raises(InvalidInputError, match="unit must be a unit of pressure_difference"):
            to_si(1.0, unit, kind="pressure_difference")


@pytest.mark.parametrize(
    "unit", ["Pa", "MPa", "psi", "K", "degR", "m3/s", "m3/d", "bbl/d", "in", "%", "1/min"]
)
def test_a_name_that_means_one_thing_needs_no_kind(unit: str) -> None:
    kinds = [kind for kind, names in UNITS_BY_KIND.items() if unit in names]
    for kind in kinds:
        assert np.array_equal(to_si(AWKWARD, unit), to_si(AWKWARD, unit, kind=kind))
        assert np.array_equal(from_si(AWKWARD, unit), from_si(AWKWARD, unit, kind=kind))


@pytest.mark.parametrize("unit", ["degC", "degF", "°C", "°F"])
@pytest.mark.parametrize("convert", [to_si, from_si])
def test_a_temperature_and_a_difference_of_temperatures_need_the_kind(
    convert: Callable[..., FloatOrArray], unit: str
) -> None:
    message = "is converted in one way as a temperature and in another as a temperature_difference"
    with pytest.raises(InvalidInputError, match=message):
        convert(20.0, unit)
    # Twenty degrees above the freezing point, and twenty degrees of difference.
    assert to_si(20.0, "degC", kind="temperature") == 293.15
    assert to_si(20.0, "degC", kind="temperature_difference") == 20.0
    assert to_si(36.0, "degF", kind="temperature_difference") == 20.0


def test_the_names_of_two_kinds_are_these() -> None:
    """A unit that two kinds convert differently is refused without the kind: only these."""
    refused = set()
    for _, unit in EVERY:
        try:
            to_si(1.0, unit)
        except InvalidInputError:
            refused.add(unit)
    assert refused == {"degC", "degF"}


# --------------------------------------------------------------------------- #
# What is refused
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("convert", [to_si, from_si])
def test_a_unit_of_another_kind_is_refused(convert: Callable[..., FloatOrArray]) -> None:
    with pytest.raises(InvalidInputError) as refusal:
        convert(2.441, "psi", kind="length")
    message = str(refusal.value)
    assert "unit must be a unit of length, one of m, mm, cm, ft, in, got 'psi'" in message
    assert message.endswith("which is a unit of pressure, of pressure_difference and of stress")
    # The kinds of the unit are listed: two of them, and one.
    with pytest.raises(
        InvalidInputError,
        match=r"got 'degC', which is a unit of temperature and of temperature_difference$",
    ):
        convert(20.0, "degC", kind="length")
    with pytest.raises(InvalidInputError, match=r"got 'bbl/d', which is a unit of liquid_rate$"):
        convert(20.0, "bbl/d", kind="length")
    with pytest.raises(InvalidInputError, match=r"got 'kg/cm2'$"):
        convert(20.0, "kg/cm2", kind="length")


@pytest.mark.parametrize("convert", [to_si, from_si])
@pytest.mark.parametrize("unit", ["kg/cm2", "PSI", "mpa", "lb/gal", "", "m 3/d", "psi a"])
def test_a_name_outside_the_list_is_refused(
    convert: Callable[..., FloatOrArray], unit: str
) -> None:
    with pytest.raises(InvalidInputError) as refusal:
        convert(1.0, unit)
    message = str(refusal.value)
    assert f"unit must be one of the units of rodlift, got {unit!r}" in message
    for kind, names in UNITS_BY_KIND.items():  # the whole list is in the message
        assert f"{kind}: {', '.join(names)}" in message
    with pytest.raises(InvalidInputError) as refusal:
        convert(1.0, unit, kind="density")
    assert str(refusal.value) == (
        f"unit must be a unit of density, one of kg/m3, g/cm3, lbm/ft3, got {unit!r}"
    )


@pytest.mark.parametrize("convert", [to_si, from_si])
@pytest.mark.parametrize("kind", ["lenght", "Pressure", "", 3, ("length",)])
def test_a_kind_outside_the_list_is_refused(
    convert: Callable[..., FloatOrArray], kind: object
) -> None:
    with pytest.raises(InvalidInputError) as refusal:
        convert(1.0, "m", kind=kind)
    message = str(refusal.value)
    assert message == f"kind must be one of {', '.join(UNITS_BY_KIND)}, got {kind!r}"


@pytest.mark.parametrize("convert", [to_si, from_si])
@pytest.mark.parametrize("unit", [None, 1, 2.5, b"psi", ["psi"]])
def test_a_unit_that_is_not_text_is_refused(
    convert: Callable[..., FloatOrArray], unit: object
) -> None:
    with pytest.raises(InvalidInputError, match="unit must be the name of a unit, as text"):
        convert(1.0, unit)
    with pytest.raises(InvalidInputError, match="unit must be the name of a unit, as text"):
        convert(1.0, unit, kind="pressure")


@pytest.mark.parametrize("convert", [to_si, from_si])
@pytest.mark.parametrize("value", ["150", None, True, [1.0, "2"], 1 + 2j])
def test_a_value_that_is_not_a_number_is_refused(
    convert: Callable[..., FloatOrArray], value: object
) -> None:
    with pytest.raises(InvalidInputError, match="value must be a number or an array of numbers"):
        convert(value, "psi")


# --------------------------------------------------------------------------- #
# Numbers and arrays
# --------------------------------------------------------------------------- #
@every
def test_a_number_gives_a_float_and_an_array_gives_an_array(kind: str, unit: str) -> None:
    for convert in (to_si, from_si):
        assert type(convert(2.5, unit, kind=kind)) is float
        assert type(convert(3, unit, kind=kind)) is float  # a whole number is a number
        given_array = np.array([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]])
        kept = given_array.copy()
        array = convert(given_array, unit, kind=kind)
        assert isinstance(array, np.ndarray)
        assert array is not given_array  # also for the unit of the library itself
        assert array.shape == (2, 3)
        assert np.array_equal(given_array, kept)  # the argument is left as it was
        assert array[1, 2] == convert(6.0, unit, kind=kind)
        from_list = convert([1.0, 2.0], unit, kind=kind)
        assert isinstance(from_list, np.ndarray)
        assert from_list.tolist() == [convert(1.0, unit, kind=kind), convert(2.0, unit, kind=kind)]


@every
def test_a_missing_value_stays_missing(kind: str, unit: str) -> None:
    assert math.isnan(to_si(math.nan, unit, kind=kind))
    assert math.isnan(from_si(math.nan, unit, kind=kind))
    array = to_si([1.0, math.nan], unit, kind=kind)
    assert np.isnan(array).tolist() == [False, True]


# --------------------------------------------------------------------------- #
# Properties
# --------------------------------------------------------------------------- #
#: A quantity of either sign over twenty-one decades, or none of it.
quantity = st.one_of(st.just(0.0), st.floats(1e-9, 1e12), st.floats(-1e12, -1e-9))
#: The units with an offset: a temperature in °C or °F, and the gauge pressures.
OFFSET: Final = {("temperature", "degC"), ("temperature", "degF")} | {
    ("pressure", gauge) for gauge in GAUGES
}


@every
@given(x=quantity, y=quantity)
@settings(max_examples=25, deadline=None)
def test_there_and_back_gives_the_value_again(kind: str, unit: str, x: float, y: float) -> None:
    there = to_si(x, unit, kind=kind)
    back = from_si(x, unit, kind=kind)
    if (kind, unit) in OFFSET:
        # The offset is added to the quantity and taken from it again: the rounding is
        # that of the larger of the two, and the offsets are below 1.1e5 in either unit.
        tolerance = 4.0e-16 * max(abs(x), abs(there), abs(back), 1.1e5)
        assert from_si(there, unit, kind=kind) == pytest.approx(x, rel=0.0, abs=tolerance)
        assert to_si(back, unit, kind=kind) == pytest.approx(x, rel=0.0, abs=tolerance)
    else:
        # A factor and nothing else: a few units in the last place there and back, twice
        # the quantity is twice the value to the last bit, and the sign is kept.
        assert from_si(there, unit, kind=kind) == pytest.approx(x, rel=1e-15, abs=0.0)
        assert to_si(back, unit, kind=kind) == pytest.approx(x, rel=1e-15, abs=0.0)
        for convert in (to_si, from_si):
            assert convert(2.0 * x, unit, kind=kind) == 2.0 * convert(x, unit, kind=kind)
            assert convert(-x, unit, kind=kind) == -convert(x, unit, kind=kind)
    # The order of two quantities is kept, in every unit.
    if x <= y:
        assert to_si(x, unit, kind=kind) <= to_si(y, unit, kind=kind)
        assert from_si(x, unit, kind=kind) <= from_si(y, unit, kind=kind)


@every
@given(values=st.lists(quantity, min_size=1, max_size=6))
@settings(max_examples=15, deadline=None)
def test_an_array_is_converted_value_by_value(kind: str, unit: str, values: list[float]) -> None:
    for convert in (to_si, from_si):
        array = convert(np.array(values), unit, kind=kind)
        assert array.tolist() == [convert(v, unit, kind=kind) for v in values]


# --------------------------------------------------------------------------- #
# A quantity as text
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("text", "kind", "value", "unit"),
    [
        ("150 psi", "pressure", 150.0, "psi"),
        ("150psi", None, 150.0, "psi"),
        ("  2.441   in ", "length", 2.441, "in"),
        ("60 °C", "temperature", 60.0, "degC"),
        ("-40 degF", "temperature", -40.0, "degF"),
        ("+1.5e3 m", "length", 1500.0, "m"),
        ("1E-3 Pa.s", "viscosity", 1.0e-3, "Pa.s"),
        (".5 %", "fraction", 0.5, "%"),
        ("35%", None, 35.0, "%"),
        ("5. bbl/d", "liquid_rate", 5.0, "bbl/d"),
        ("8 1/min", "pumping_speed", 8.0, "1/min"),
        ("0.35 1", "fraction", 0.35, "1"),
        ("3 kgf/cm2g", None, 3.0, "kgf/cm2g"),
        ("12 m3/d/kPa", None, 12.0, "m3/d/kPa"),
    ],
)
def test_a_quantity_as_text(text: str, kind: str | None, value: float, unit: str) -> None:
    read = parse_quantity(text, kind=kind)
    assert type(read) is float
    assert read == to_si(value, unit, kind=kind)


@pytest.mark.parametrize(
    "text",
    [
        "", "   ", "150", "psi", "psi 150", "1,5 m", "1 500 m", "0x10 m", "nan m", "inf Pa",
        "1e m", "١٥٠ psi", "1٥ m",
    ],
)  # fmt: skip
def test_a_text_that_is_not_a_quantity_is_refused(text: str) -> None:
    with pytest.raises(InvalidInputError):
        parse_quantity(text)


@pytest.mark.parametrize("text", ["", "150", "psi", "nan m", "-inf Pa", "1.5.2 m"])
def test_the_refusal_of_a_text_shows_the_form(text: str) -> None:
    message = f"a quantity must be a number followed by its unit, as in '150 psi', got {text!r}"
    with pytest.raises(InvalidInputError) as refusal:
        parse_quantity(text)
    if text == "1.5.2 m":  # a number, and then a unit that is not one
        assert "unit must be one of the units of rodlift, got '.2 m'" in str(refusal.value)
    else:
        assert str(refusal.value) == message


@pytest.mark.parametrize("text", [None, 150, 150.0, b"150 psi", ["150 psi"]])
def test_a_quantity_that_is_not_text_is_refused(text: object) -> None:
    with pytest.raises(InvalidInputError, match="a quantity must be a number followed by its unit"):
        parse_quantity(text)  # type: ignore[arg-type]


@pytest.mark.parametrize("text", ["151", "150", "1500", "0.351", "81/min", "2e31", "1e1"])
def test_no_digit_of_the_number_is_read_as_a_unit(text: str) -> None:
    """``1`` and ``1/min`` are units: a number without a unit is not a shorter number with one."""
    with pytest.raises(InvalidInputError):
        parse_quantity(text)
    with pytest.raises(InvalidInputError):
        parse_quantity(text, kind="fraction")
    with pytest.raises(InvalidInputError):
        parse_quantity(text, kind="pumping_speed")


#: Texts that are refused, with a run of white space in each place where one may stand.
RUNS = ("{}", "{}x", "1{}", "1{}x", "{}1 m x", "1 m{}x", "1 m{}x{}y", "1 m{}\nx", "1 m\n{}x")


@pytest.mark.parametrize("shape", RUNS)
def test_a_long_run_of_spaces_is_refused_in_proportion_to_its_length(shape: str) -> None:
    """Sixteen times the spaces took 256 times as long inside the unit (#461)."""

    def took(spaces: int) -> float:
        text, fastest = shape.replace("{}", " " * spaces), math.inf
        for _ in range(5):
            start = time.perf_counter()
            with pytest.raises(InvalidInputError):
                parse_quantity(text)
            fastest = min(fastest, time.perf_counter() - start)
        return fastest

    assert took(64_000) < 64.0 * took(4_000)  # 16 times in proportion, 256 as the square


def test_a_text_is_divided_as_the_shortest_unit_before_white_space_divides_it() -> None:
    """Every text of five of these parts: the unit ends where it did until 1.1 (#461)."""
    until_1_1 = re.compile(units._QUANTITY.pattern.replace(r"(\S(?:.*\S)?)", r"(\S.*?)"))
    assert until_1_1.pattern != units._QUANTITY.pattern
    parts = ("", " ", "\t ", "\n", "\N{NO-BREAK SPACE}", "1", ".5", "e3", "-", "m", "m3/d", "%")
    read = 0
    for some in itertools.product(parts, repeat=5):
        text = "".join(some)
        now, then = units._QUANTITY.fullmatch(text), until_1_1.fullmatch(text)
        assert (now and now.groups()) == (then and then.groups()), repr(text)
        read += now is not None
    assert read > 10_000


def test_a_quantity_as_text_is_checked_as_a_unit_is() -> None:
    with pytest.raises(InvalidInputError, match="unit must be a unit of length"):
        parse_quantity("150 psi", kind="length")
    with pytest.raises(InvalidInputError, match="pass the kind"):
        parse_quantity("60 °C")
    with pytest.raises(InvalidInputError, match="kind must be one of"):
        parse_quantity("60 °C", kind="temperatura")


@given(x=st.floats(-1e12, 1e12), spaces=st.integers(0, 3))
@settings(max_examples=200, deadline=None)
def test_a_number_as_python_writes_it_is_read_again(x: float, spaces: int) -> None:
    assert parse_quantity(f"{x!r}{' ' * spaces}m") == x
    assert parse_quantity(f"{x:.6e} ft") == to_si(float(f"{x:.6e}"), "ft")
