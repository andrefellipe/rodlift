"""The calculations that a program asks of rodlift, as the command and the tool share them.

``rodlift._calculations`` has one function for each calculation of the command-line
program. These tests compare each with the direct call of the library, to the last
digit, and hold the form in which an answer is written: its keys, its quantities with
their units, its warnings.
"""

from __future__ import annotations

import dataclasses
import json
import math
import re
import warnings
from typing import Any

import numpy as np
import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st

import rodlift
from input_strategies import ABOVE_THE_POUR_POINT, fluids, just_above_its_pour_point
from rodlift import units
from rodlift._calculations import (
    FIELD_UNITS,
    Answer,
    Quantity,
    Units,
    case_check,
    case_schema,
    convert,
    fluid_properties,
    methods,
)
from rodlift._catalogue import CITATIONS, KINDS, with_what_they_cite
from rodlift._data import Given
from rodlift._validate import require_number
from rodlift.case import FORMAT_VERSION, Case, Well, schema
from rodlift.exceptions import (
    ConvergenceWarning,
    CorrelationDomainError,
    CorrelationRangeWarning,
    Diagnostic,
    InvalidInputError,
    RodliftError,
    UnitsWarning,
)
from rodlift.flow import correlation_limits
from rodlift.inflow import VogelIPR
from rodlift.pvt import BlackOil, Correlations, FluidProperties, PVTTable
from rodlift.traverse import Pipe
from tool_arguments import one_unit, unit_names

FLUID = BlackOil(api=30.0, gas_sg=0.7, gor=60.0, water_cut=0.4)
CASE = Case(fluid=FLUID)
PRESSURE, TEMPERATURE = 10.0e6, 350.0
FIELDS = [each.name for each in dataclasses.fields(FluidProperties)]


class EqualToAnything:
    """What is not text, and says that it is equal to whatever it is compared with."""

    def __eq__(self, other: object) -> bool:
        return True

    def __hash__(self) -> int:
        return 0

    def __repr__(self) -> str:
        return "what is no text"


def same(first: Any, second: Any) -> bool:
    """Whether two numbers are the same number: equal, or both without a value."""
    if first is None or second is None:
        return first is None and second is None
    return bool(first == second or (math.isnan(first) and math.isnan(second)))


# --------------------------------------------------------------------------- #
# The units of an answer
# --------------------------------------------------------------------------- #
def test_every_kind_of_quantity_has_an_oilfield_unit_of_its_own_list() -> None:
    assert list(FIELD_UNITS) == list(units.UNITS_BY_KIND)
    for kind, unit in FIELD_UNITS.items():
        assert unit in units.UNITS_BY_KIND[kind], kind


@pytest.mark.parametrize("kind", units.UNITS_BY_KIND)
def test_a_quantity_is_in_the_unit_of_the_library_unless_another_is_asked(kind: str) -> None:
    assert Units().of(kind) == units.UNITS_BY_KIND[kind][0]
    assert Units("field").of(kind) == FIELD_UNITS[kind]
    last = units.UNITS_BY_KIND[kind][-1]
    assert Units("field", {kind: last}).of(kind) == Units("si", {kind: last}).of(kind) == last


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("si", Units()),
        ("field", Units("field")),
        (" field ", Units("field")),
        ("pressure=MPa", Units("si", {"pressure": "MPa"})),
        ("field,pressure=bar", Units("field", {"pressure": "bar"})),
        ("pressure = kgf/cm2 , field", Units("field", {"pressure": "kgf/cm2"})),
        (
            "si,liquid_rate=m3/d,temperature=degC,fraction=%",
            Units("si", {"liquid_rate": "m3/d", "temperature": "degC", "fraction": "%"}),
        ),
    ],
)
def test_the_units_of_an_answer_are_read_from_a_text(text: str, expected: Units) -> None:
    read = Units.parse(text)
    assert (read.system, dict(read.by_kind)) == (expected.system, dict(expected.by_kind))


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            "metric",
            "units must be si or field, or kind=unit for one kind of quantity, with commas "
            "between them, got 'metric'",
        ),
        (
            "",
            "units must be si or field, or kind=unit for one kind of quantity, with commas "
            "between them, got ''",
        ),
        ("si,field", "units name one system, got si and field"),
        ("field,field", "units name one system, got field and field"),
        ("pressure=MPa,pressure=bar", "units name pressure twice"),
        (
            "pressure=m",
            "unit must be a unit of pressure, one of Pa, kPa, MPa, bar, psi, atm, kgf/cm2, psig, "
            "barg, kPag, kgf/cm2g, got 'm', which is a unit of length",
        ),
        (
            "presure=MPa",
            f"'presure' is not a kind of quantity: did you mean 'pressure'? the kinds are "
            f"{', '.join(units.UNITS_BY_KIND)}",
        ),
        (
            "=MPa",
            f"'' is not a kind of quantity: the kinds are {', '.join(units.UNITS_BY_KIND)}",
        ),
    ],
)
def test_units_of_another_form_are_refused(text: str, message: str) -> None:
    with pytest.raises(InvalidInputError) as refusal:
        Units.parse(text)
    assert str(refusal.value) == message


@pytest.mark.parametrize("text", [3, None, ["si"], b"si"])
def test_units_that_are_not_text_are_refused(text: Any) -> None:
    with pytest.raises(InvalidInputError) as refusal:
        Units.parse(text)
    assert str(refusal.value) == f"units must be text, as in 'field,pressure=bar', got {text!r}"


def test_a_long_text_of_units_is_refused_in_a_few_words() -> None:
    for text in ("k" * 100_000, "k" * 100_000 + "=MPa"):
        with pytest.raises(InvalidInputError) as refusal:
            Units.parse(text)
        assert len(str(refusal.value)) < 700


# --------------------------------------------------------------------------- #
# The form of an answer
# --------------------------------------------------------------------------- #
def test_an_answer_is_written_with_these_keys_in_this_order() -> None:
    written = Answer("fluid", {"bo": 1.2}).written()
    assert list(written) == [
        "rodlift", "format_version", "command", "status", "inputs", "methods", "result",
        "warnings",
    ]  # fmt: skip
    assert written == {
        "rodlift": rodlift.__version__,
        "format_version": FORMAT_VERSION,
        "command": "fluid",
        "status": "ok",
        "inputs": {},
        "methods": {},
        "result": {"bo": 1.2},
        "warnings": [],
    }


def test_a_status_that_is_not_ok_comes_with_its_message() -> None:
    said = Answer("fluid", status="no_flow").written()
    assert list(said)[3:5] == ["status", "message"]
    assert said["message"] == "the well does not flow"
    assert said["result"] is None
    own = Answer("fluid", status="no_flow", message="the well is dead").written()
    assert own["message"] == "the well is dead"


def test_a_quantity_is_written_in_the_unit_asked_for_with_its_name() -> None:
    answer = Answer("fluid", {"pressure": Quantity(PRESSURE, "pressure")})
    assert answer.written()["result"] == {"pressure": {"value": PRESSURE, "unit": "Pa"}}
    in_field = answer.written(Units("field"))["result"]["pressure"]
    assert in_field == {"value": units.from_si(PRESSURE, "psi", kind="pressure"), "unit": "psi"}
    in_bar = answer.written(Units.parse("field,pressure=barg"))["result"]["pressure"]
    assert in_bar == {"value": units.from_si(PRESSURE, "barg", kind="pressure"), "unit": "barg"}


def test_a_fraction_is_a_number_alone_unless_a_unit_is_named() -> None:
    answer = Answer("fluid", {"water_cut": Quantity(0.4, "fraction")})
    assert answer.written()["result"] == {"water_cut": 0.4}
    assert answer.written(Units("field"))["result"] == {"water_cut": 0.4}
    assert answer.written(Units.parse("fraction=%"))["result"] == {
        "water_cut": {"value": 40.0, "unit": "%"}
    }


def test_a_number_that_its_unit_cannot_hold_has_no_value_and_no_warning() -> None:
    # 1e308 K is a number in kelvin and beyond a float in degrees Fahrenheit; the warning of
    # NumPy for the overflow would be one more line that says nothing about the well.
    largest = 1.7976931348623157e308
    result = {
        "temperature": Quantity(1.0e308, "temperature"),
        "column": Quantity([300.0, -largest, largest], "temperature"),
        "pressure": Quantity(largest, "pressure"),
    }
    answer = Answer("fluid", result)
    assert answer.written()["result"]["temperature"] == {"value": 1.0e308, "unit": "K"}
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        written = answer.written(Units("si", {"temperature": "degF", "pressure": "Pa"}))
    assert written["result"] == {
        "temperature": {"value": None, "unit": "degF"},
        "column": {
            "value": [units.from_si(300.0, "degF", kind="temperature"), None, None],
            "unit": "degF",
        },
        "pressure": {"value": largest, "unit": "Pa"},
    }
    json.dumps(written, allow_nan=False)


def test_a_number_without_a_value_is_none_and_the_answer_is_strict_json() -> None:
    result = {
        "nan": math.nan,
        "infinite": -math.inf,
        "quantity": Quantity(math.nan, "pressure"),
        "none": Quantity(None, "length"),
        "column": Quantity([1.0, math.inf, None], "length"),
        "rows": [{"depth": Quantity(math.nan, "length")}, (1, math.nan)],
        "text": "ok",
        "flag": True,
        "count": 3,
    }
    written = Answer("fluid", result).written(Units("field"))["result"]
    assert written == {
        "nan": None,
        "infinite": None,
        "quantity": {"value": None, "unit": "psi"},
        "none": {"value": None, "unit": "ft"},
        "column": {"value": [units.from_si(1.0, "ft", kind="length"), None, None], "unit": "ft"},
        "rows": [{"depth": {"value": None, "unit": "ft"}}, [1, None]],
        "text": "ok",
        "flag": True,
        "count": 3,
    }
    json.dumps(written, allow_nan=False)


def test_a_warning_is_written_by_the_name_of_its_category_and_its_text() -> None:
    said = (Diagnostic(UnitsWarning, "first"), Diagnostic(ConvergenceWarning, "second"))
    assert Answer("fluid", warnings=said).written()["warnings"] == [
        {"category": "UnitsWarning", "message": "first"},
        {"category": "ConvergenceWarning", "message": "second"},
    ]


# --------------------------------------------------------------------------- #
# The fluid of a case at one state
# --------------------------------------------------------------------------- #
def test_the_fluid_of_a_case_is_what_the_library_gives_to_the_last_digit() -> None:
    direct = FLUID.properties(PRESSURE, TEMPERATURE)
    answer = fluid_properties(CASE, pressure=PRESSURE, temperature=TEMPERATURE)
    assert (answer.command, answer.status, answer.message, answer.warnings) == (
        "fluid",
        "ok",
        None,
        (),
    )
    assert list(answer.result) == FIELDS
    written = answer.written()
    for name in FIELDS:
        value = written["result"][name]
        number = value["value"] if isinstance(value, dict) else value
        expected = getattr(direct, name)
        assert same(number, None if math.isnan(expected) else expected), name
    assert written["inputs"] == {
        "pressure": {"value": PRESSURE, "unit": "Pa"},
        "temperature": {"value": TEMPERATURE, "unit": "K"},
    }
    assert written["methods"] == FLUID.correlations.to_dict()
    assert written["result"]["oil_compressibility"] == {"value": None, "unit": "1/Pa"}  # saturated


def test_the_fluid_in_oilfield_units_has_every_quantity_in_the_unit_of_its_kind() -> None:
    direct = FLUID.properties(PRESSURE, TEMPERATURE)
    written = fluid_properties(CASE, pressure=PRESSURE, temperature=TEMPERATURE).written(
        Units.parse("field,viscosity=mPa.s")
    )
    expected_units = {
        "bubble_point": "psi", "rs": "scf/STB", "oil_compressibility": "1/psi",
        "dead_oil_viscosity": "mPa.s", "oil_viscosity": "mPa.s", "oil_density": "lbm/ft3",
        "rw": "scf/STB", "water_viscosity": "mPa.s", "water_density": "lbm/ft3",
        "gas_viscosity": "mPa.s", "gas_density": "lbm/ft3",
    }  # fmt: skip
    kinds = {
        "bubble_point": "pressure", "rs": "gas_oil_ratio", "rw": "gas_oil_ratio",
        "oil_compressibility": "compressibility",
    }  # fmt: skip
    for name in FIELDS:
        value = written["result"][name]
        if name not in expected_units:
            assert value == getattr(direct, name), name  # a number without a unit
            continue
        unit = expected_units[name]
        assert value["unit"] == unit, name
        kind = kinds.get(name, "viscosity" if "viscosity" in name else "density")
        in_unit = units.from_si(getattr(direct, name), unit, kind=kind)
        assert same(value["value"], None if math.isnan(in_unit) else in_unit), name
    assert written["inputs"]["pressure"] == {
        "value": units.from_si(PRESSURE, "psi", kind="pressure"),
        "unit": "psi",
    }
    assert written["inputs"]["temperature"]["unit"] == "degF"


@pytest.mark.parametrize("kind", units.UNITS_BY_KIND)
def test_an_input_in_the_unit_in_which_it_was_given_has_the_number_that_was_given(
    kind: str,
) -> None:
    """In every unit, by every name of it: elsewhere the input is a conversion (issue #425)."""
    names = unit_names(kind)
    for unit in names:
        for number in (0.1, 0.3, 0.7, 1.0, 1.5, 7.0, 15.0, 30.0, 158.0, 2175.0):
            in_si = float(units.to_si(number, unit, kind=kind))
            answer = Answer("a", inputs={"it": Quantity(in_si, kind), "start": "inlet"})
            for shown in names:
                units_ = Units("si", {kind: shown})
                converted = answer.written(units_)["inputs"]
                found = answer.written(units_, given={"it": Given(number, unit)})["inputs"]
                if not one_unit(unit, shown, kind):
                    assert found == converted
                    continue
                as_given = number if shown == "1" else {"value": number, "unit": shown}
                assert found == {"it": as_given, "start": "inlet"}


def test_what_was_given_changes_an_input_that_is_a_quantity_and_nothing_else() -> None:
    answer = Answer(
        "a", {"pressure": Quantity(1.0e6, "pressure")}, inputs={"factor": 0.5, "file": "a.csv"}
    )
    given_ = {name: Given(2.0, "bar") for name in ("factor", "file", "pressure")}
    assert answer.written(Units("si", {"pressure": "bar"}), given=given_) == answer.written(
        Units("si", {"pressure": "bar"})
    )


WITH_A_POUR_POINT = BlackOil(
    api=30.0,
    gas_sg=0.7,
    gor=60.0,
    pour_point=280.0,
    correlations=Correlations(dead_oil_viscosity="egbogah_ng_pour_point"),
)


def test_a_temperature_just_above_a_pour_point_is_one_within_a_hundredth_of_a_kelvin() -> None:
    """The states that the test below leaves out, and no other."""
    assert ABOVE_THE_POUR_POINT == 0.01
    assert not just_above_its_pour_point(FLUID, 280.0)  # which has no pour point
    assert FLUID.pour_point is None
    for above, left_out in (
        (-1.0, False),
        (0.0, False),  # at the pour point and below it, the library refuses
        (5.0e-14, True),
        (1.0e-4, True),
        (0.009, True),
        (0.011, False),
        (140.0, False),
    ):
        assert just_above_its_pour_point(WITH_A_POUR_POINT, 280.0 + above) is left_out, above


@settings(max_examples=40, deadline=None)
@given(
    fluid=fluids(),
    pressure=st.floats(1.0e5, 6.0e7),
    temperature=st.floats(280.0, 420.0),
)
@example(fluid=WITH_A_POUR_POINT, pressure=1.5e7, temperature=280.0)  # refused: not above it
@example(fluid=WITH_A_POUR_POINT, pressure=1.5e7, temperature=280.00001)  # left out, see below
@example(fluid=WITH_A_POUR_POINT, pressure=1.5e7, temperature=280.02)
def test_any_fluid_at_any_state_is_what_the_library_gives(
    fluid: BlackOil, pressure: float, temperature: float
) -> None:
    """The same numbers, the same reports, the same refusal, as the direct call.

    Without the states just above a pour point, where the library has a defect of its
    own (see ``just_above_its_pour_point``).
    """
    assume(not just_above_its_pour_point(fluid, temperature))
    with warnings.catch_warnings(record=True) as direct_said:
        warnings.simplefilter("always")
        try:
            direct: FluidProperties[float] | RodliftError = fluid.properties(pressure, temperature)
        except RodliftError as error:
            direct = error
    if isinstance(direct, InvalidInputError):
        with pytest.raises(InvalidInputError) as refusal:
            fluid_properties(Case(fluid=fluid), pressure=pressure, temperature=temperature)
        assert str(refusal.value) == str(direct)
        return
    answer = fluid_properties(Case(fluid=fluid), pressure=pressure, temperature=temperature)
    assert {(said.category, said.message) for said in answer.warnings} == {
        (said.category, str(said.message)) for said in direct_said
    }
    assert len(set(answer.warnings)) == len(answer.warnings)
    if isinstance(direct, CorrelationDomainError):
        assert (answer.status, answer.message, answer.result) == (
            "out_of_correlation_domain", str(direct), None,
        )  # fmt: skip
        return
    assert not isinstance(direct, RodliftError)
    assert answer.status == "ok"
    result = answer.written()["result"]
    for name in FIELDS:
        number = result[name]["value"] if isinstance(result[name], dict) else result[name]
        expected = getattr(direct, name)
        assert same(number, expected if math.isfinite(expected) else None), name


def test_a_fluid_with_a_table_names_the_table_where_it_is_used() -> None:
    table = PVTTable(
        pressure=(1.0e6, 5.0e6, 9.0e6), rs=(10.0, 35.0, 60.0), bo=(1.05, 1.12, 1.19),
        bubble_point=9.0e6,
    )  # fmt: skip
    fluid = dataclasses.replace(FLUID, pvt_table=table)
    answer = fluid_properties(Case(fluid=fluid), pressure=5.0e6, temperature=TEMPERATURE)
    assert answer.methods == {
        **fluid.correlations.to_dict(),
        "solution_gor": "pvt_table",
        "oil_fvf": "pvt_table",
    }
    assert answer.result["rs"] == Quantity(35.0, "gas_oil_ratio")
    assert set(answer.methods) < set(KINDS)
    # A table with a temperature is moved from it by the correlations, and both are named.
    moved = dataclasses.replace(
        FLUID,
        pvt_table=dataclasses.replace(table, temperature=TEMPERATURE + 30.0),
        correlations=Correlations(solution_gor="lasater", oil_fvf="glaso"),
    )
    answer = fluid_properties(Case(fluid=moved), pressure=5.0e6, temperature=TEMPERATURE)
    assert answer.methods["solution_gor"] == "pvt_table, lasater"
    assert answer.methods["oil_fvf"] == "pvt_table, glaso"


def test_a_state_that_a_correlation_cannot_take_is_a_status_and_no_result() -> None:
    answer = fluid_properties(CASE, pressure=PRESSURE, temperature=250.0)
    with pytest.raises(CorrelationDomainError) as error:
        FLUID.properties(PRESSURE, 250.0)
    assert (answer.status, answer.result, answer.message) == (
        "out_of_correlation_domain", None, str(error.value),
    )  # fmt: skip
    written = answer.written()
    assert written["message"].startswith("Beggs-Robinson dead-oil viscosity has no finite value")
    assert written["inputs"]["temperature"] == {"value": 250.0, "unit": "K"}
    assert written["methods"]["dead_oil_viscosity"] == "beggs_robinson"


def test_what_was_reported_before_a_correlation_had_no_value_is_in_the_answer() -> None:
    with warnings.catch_warnings(record=True) as direct:
        warnings.simplefilter("always")
        with pytest.raises(CorrelationDomainError):
            FLUID.properties(2.0e9, 250.0)
    assert [each.category for each in direct] == [UnitsWarning]
    answer = fluid_properties(CASE, pressure=2.0e9, temperature=250.0)
    assert answer.status == "out_of_correlation_domain"
    assert answer.warnings == (Diagnostic(UnitsWarning, str(direct[0].message)),)
    assert answer.written()["warnings"] == [
        {"category": "UnitsWarning", "message": str(direct[0].message)}
    ]


def test_what_the_library_reports_is_in_the_answer_each_text_once() -> None:
    """Nothing is left as a warning of Python, which the test suite would take as an error."""
    answer = fluid_properties(CASE, pressure=2.0e9, temperature=TEMPERATURE)
    assert answer.status == "ok"
    assert [said.category for said in answer.warnings] == [
        UnitsWarning, CorrelationRangeWarning, ConvergenceWarning,
    ]  # fmt: skip
    assert answer.warnings[0].message == (
        "pressure = 2e+09 Pa is outside 5000-1e+09 Pa; rodlift expects absolute pressure in "
        "pascal (did you pass psi or bar?)"
    )
    with warnings.catch_warnings(record=True) as direct:
        warnings.simplefilter("always")
        FLUID.properties(2.0e9, TEMPERATURE)
    assert [str(said.message) for said in direct] == [said.message for said in answer.warnings]
    assert [said.category for said in direct] == [said.category for said in answer.warnings]


@pytest.mark.parametrize(
    ("case", "state", "message"),
    [
        (
            Case(),
            (PRESSURE, TEMPERATURE),
            "the case has no fluid, which the properties of a fluid needs",
        ),
        (CASE, (-1.0, TEMPERATURE), "pressure (Pa, absolute) and temperature (K) must be positive"),
        (CASE, (PRESSURE, 0.0), "pressure (Pa, absolute) and temperature (K) must be positive"),
        (CASE, ("1e7", TEMPERATURE), None),
        (CASE, (None, TEMPERATURE), None),
        (CASE, (True, TEMPERATURE), None),
        (CASE, ([1.0e7, 2.0e7], TEMPERATURE), None),
        (CASE, (np.array([1.0e7]), TEMPERATURE), None),
        (CASE, (math.nan, TEMPERATURE), None),
        (CASE, (PRESSURE, math.inf), None),
        (CASE, (PRESSURE, "hot"), None),
    ],
)
def test_a_fluid_that_cannot_be_computed_is_refused(
    case: Case, state: tuple[Any, Any], message: str | None
) -> None:
    if message is None:  # one finite number, in the words of the check of the library
        name, value = (
            ("pressure", state[0]) if state[1] == TEMPERATURE else ("temperature", state[1])
        )
        with pytest.raises(InvalidInputError) as expected:
            require_number(name, value)
        message = str(expected.value)
        assert message.startswith(f"{name} must be ")
    with pytest.raises(InvalidInputError) as refusal:
        fluid_properties(case, pressure=state[0], temperature=state[1])
    assert str(refusal.value) == message


# --------------------------------------------------------------------------- #
# The methods
# --------------------------------------------------------------------------- #
def test_the_kinds_of_method_come_with_their_methods_and_where_each_is_chosen() -> None:
    answer = methods()
    assert (answer.command, answer.status, dict(answer.inputs)) == ("methods", "ok", {})
    kinds = answer.written()["result"]["kinds"]
    assert list(kinds) == list(KINDS)
    for kind, described in kinds.items():
        assert list(described) == ["what", "methods", "chosen_in"]
        assert described["methods"] == list(KINDS[kind].names)
    assert kinds["solution_gor"]["chosen_in"][0] == {
        "where": "rodlift.pvt.Correlations",
        "argument": "solution_gor",
        "default": "standing",
        "in_a_case": "fluid.correlations.solution_gor",
    }
    assert kinds["pump_card"] == {
        "what": "pump card computed from a measured surface card",
        "methods": ["finite_difference", "fourier"],
        "chosen_in": [
            {
                "where": "rodlift.rodpump.diagnose",
                "argument": "method",
                "default": "finite_difference",
            }
        ],
    }
    defaults = {place["default"] for place in kinds["pressure_gradient"]["chosen_in"]}
    assert defaults == {"beggs_brill", "aziz_govier_fogarasi"}
    assert kinds["inflow_relationship"]["chosen_in"] == [  # and none by default
        {"where": "rodlift.case.Case", "argument": "inflow", "in_a_case": "inflow.type"},
        {"where": "rodlift.nodal.operating_point", "argument": "inflow"},
        {"where": "rodlift.nodal.rod_pump_operating_point", "argument": "inflow"},
    ]


@pytest.mark.parametrize("kind", KINDS)
def test_the_methods_of_a_kind_come_with_their_sources_and_the_references(kind: str) -> None:
    answer = methods(kind)
    assert dict(answer.inputs) == {"kind": kind}
    result = answer.written()["result"]
    assert list(result) == ["what", "methods", "chosen_in", "references"]
    assert list(result["methods"]) == list(KINDS[kind].names)
    cited: list[str] = []
    for name, described in result["methods"].items():
        assert described["sources"] == list(KINDS[kind].sources[name])
        cited += described["sources"]
    sources = list(dict.fromkeys(cited))
    listed = list(result["references"])
    assert listed[: len(sources)] == sources  # the sources of the methods first, in their order
    assert listed == list(with_what_they_cite(sources))
    assert all(result["references"][key] == CITATIONS[key] for key in listed)
    assert result == {**methods().written()["result"]["kinds"][kind], **result}


@pytest.mark.parametrize(
    ("kind", "name"), [(kind, name) for kind, entry in KINDS.items() for name in entry.names]
)
def test_no_list_of_references_names_one_that_it_does_not_have(kind: str, name: str) -> None:
    for answer in (methods(kind, name), methods(kind)):
        references = answer.written()["result"]["references"]
        for key, text in references.items():
            assert set(re.findall(r"\[(\w+)\]_", text)) <= set(references), key
    sources = KINDS[kind].sources[name]
    assert tuple(methods(kind, name).written()["result"]["references"])[: len(sources)] == sources


def test_a_flow_correlation_says_what_it_was_developed_for_and_its_inclinations() -> None:
    result = methods("pressure_gradient").written(Units.parse("angle=deg"))["result"]
    for name, described in result["methods"].items():
        limits = correlation_limits(name)
        assert list(described) == ["developed_for", "inclination", "sources"]
        assert described["developed_for"] == limits.developed_for
        low, high = (math.degrees(angle) for angle in limits.inclination)
        assert described["inclination"]["unit"] == "deg"
        assert described["inclination"]["value"] == pytest.approx([low, high], rel=1e-15)
    hagedorn = result["methods"]["hagedorn_brown"]
    assert hagedorn["developed_for"] == "upward flow in vertical wells"
    assert hagedorn["inclination"]["value"] == pytest.approx([45.0, 90.0], rel=1e-15)
    in_si = methods("pressure_gradient").written()["result"]["methods"]["hagedorn_brown"]
    assert in_si["inclination"] == {"value": [math.pi / 4, math.pi / 2], "unit": "rad"}
    assert list(methods("liquid_holdup").written()["result"]["methods"]["eaton"]) == ["sources"]


def test_an_inflow_relationship_says_what_it_is_for() -> None:
    described = methods("inflow_relationship").written()["result"]["methods"]
    assert list(described) == [
        "LinearIPR", "VogelIPR", "FetkovichIPR", "WigginsIPR", "CompositeIPR",
    ]  # fmt: skip
    assert all(list(each) == ["developed_for", "sources"] for each in described.values())
    vogel = methods("inflow_relationship", "VogelIPR").written()["result"]
    assert vogel["methods"]["VogelIPR"] == {
        "developed_for": "solution-gas drive below the bubble point, also in a damaged or a "
        "stimulated well",
        "sources": ["Vogel1968", "Standing1970"],
    }
    assert list(vogel["references"]) == ["Vogel1968", "Standing1970"]


def test_one_method_comes_with_its_own_references_alone() -> None:
    answer = methods("dead_oil_viscosity", "singh")
    assert dict(answer.inputs) == {"kind": "dead_oil_viscosity", "method": "singh"}
    result = answer.written()["result"]
    assert result["methods"] == {
        "singh": {"sources": ["Puttagunta1992", "MiadonyeDOrsay2014", "Santos2021"]}
    }
    assert list(result["references"]) == ["Puttagunta1992", "MiadonyeDOrsay2014", "Santos2021"]
    assert methods("liquid_viscosity", "volumetric").written()["result"]["references"] == {}
    # a reference that the text of a source cites comes after the sources
    glaso = methods("solution_gor", "glaso").written()["result"]
    assert glaso["methods"] == {"glaso": {"sources": ["Glaso1980"]}}
    assert list(glaso["references"]) == ["Glaso1980", "Paternina2017", "DiazReina2012", "Ramli"]
    assert "[Paternina2017]_" in glaso["references"]["Glaso1980"]


@pytest.mark.parametrize(
    ("kind", "name", "message"),
    [
        (
            "flow",
            None,
            f"'flow' is not a kind of method: there are {', '.join(KINDS)}",
        ),
        (
            "pressure_gradiant",
            None,
            f"'pressure_gradiant' is not a kind of method: did you mean 'pressure_gradient'? "
            f"there are {', '.join(KINDS)}",
        ),
        (
            "solution_gor",
            "standng",
            "'standng' is not a method of the kind solution_gor: did you mean 'standing'? there "
            "are standing, lasater, vazquez_beggs, glaso, kartoatmodjo_schmidt",
        ),
        (
            "pump_card",
            "k" * 100_000,
            f"'{'k' * 27}...{'k' * 28}' is not a method of the kind pump_card: there are "
            "finite_difference, fourier",
        ),
        (None, "standing", "a method is named with its kind"),
        (3, None, f"3 is not a kind of method: there are {', '.join(KINDS)}"),
        (
            EqualToAnything(),
            None,
            f"what is no text is not a kind of method: there are {', '.join(KINDS)}",
        ),
        (
            "pump_card",
            EqualToAnything(),
            "what is no text is not a method of the kind pump_card: there are finite_difference, "
            "fourier",
        ),
        (["flow"], None, f"['flow'] is not a kind of method: there are {', '.join(KINDS)}"),
        (
            "pump_card",
            {"fourier": 1},
            "{'fourier': 1} is not a method of the kind pump_card: there are finite_difference, "
            "fourier",
        ),
    ],
)
def test_a_kind_or_a_method_that_there_is_not_is_refused(
    kind: Any, name: Any, message: str
) -> None:
    with pytest.raises(InvalidInputError) as refusal:
        methods(kind, name)
    assert str(refusal.value) == message


# --------------------------------------------------------------------------- #
# A conversion
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("value", "unit", "to", "kind", "expected", "found"),
    [
        (2500.0, "psi", "MPa", None, units.psi_to_pa(2500.0) / 1.0e6, "pressure"),
        (1, "psi", "psig", None, units.from_si(units.PSI, "psig", kind="pressure"), "pressure"),
        (1.0, "%", "1", None, 0.01, "fraction"),
        (
            80.0,
            "degC",
            "degF",
            "temperature",
            units.k_to_degf(units.degc_to_k(80.0)),
            "temperature",
        ),
        (80.0, "degC", "degF", "temperature_difference", 144.0, "temperature_difference"),
        (60.0, "°C", "K", "temperature", units.degc_to_k(60.0), "temperature"),
        (2.441, "in", "mm", None, 2.441 * 25.4, "length"),
        (1.0, "MPa", "psi", "stress", 1.0e6 / units.PSI, "stress"),
        (0.0, "K", "degR", "temperature_difference", 0.0, "temperature_difference"),
    ],
)
def test_a_value_is_converted_as_the_units_of_the_library_convert_it(
    value: float, unit: str, to: str, kind: str | None, expected: float, found: str
) -> None:
    answer = convert(value, unit, to, kind=kind)
    assert (answer.command, answer.status) == ("convert", "ok")
    assert answer.result["unit"] == to
    assert answer.result["value"] == pytest.approx(expected, rel=1e-12, abs=1e-12)
    through = units.from_si(units.to_si(value, unit, kind=found), to, kind=found)
    assert answer.result["value"] == through
    assert dict(answer.inputs) == {"value": {"value": value, "unit": unit}, "kind": found}
    assert answer.written(Units("field"))["result"] == {"value": through, "unit": to}


@pytest.mark.parametrize(
    ("arguments", "kind", "message"),
    [
        (
            (80.0, "degC", "degF"),
            None,
            "'degC' to 'degF' is converted in one way as a temperature and in another as a "
            "temperature_difference: name the kind",
        ),
        (
            (1.0, "psi", "m"),
            None,
            "'psi' is a unit of pressure, pressure_difference and stress and 'm' is a unit of "
            "length: no kind of quantity has both",
        ),
        (
            (1.0, "psi", "MPa"),
            "length",
            "unit must be a unit of length, one of m, mm, cm, ft, in, got 'psi', which is a unit "
            "of pressure, of pressure_difference and of stress",
        ),
        (
            (1.0, "psi", "MPa"),
            "presure",
            f"'presure' is not a kind of quantity: did you mean 'pressure'? there are "
            f"{', '.join(units.UNITS_BY_KIND)}",
        ),
        ((math.nan, "psi", "MPa"), None, "value must be finite, got nan"),
        ((math.inf, "psi", "MPa"), None, "value must be finite, got inf"),
        ((True, "psi", "MPa"), None, "value must be one number, got True"),
        (("1", "psi", "MPa"), None, "value must be one number, got '1'"),
        (
            (10**400, "m", "ft"),
            None,
            f"value must be one number that a float can hold, got 1{'0' * 17}...{'0' * 19}",
        ),
        ((1.0, 3, "MPa"), None, "unit must be the name of a unit, as text, got 3"),
        ((1.0, "psi", ["MPa"]), None, "unit must be the name of a unit, as text, got ['MPa']"),
        (([1.0], "psi", "MPa"), None, "value must be one number, got [1.0]"),
        (
            (1.0, "psi", "MPa"),
            3,
            f"3 is not a kind of quantity: there are {', '.join(units.UNITS_BY_KIND)}",
        ),
        (
            (1.0e308, "MPa", "Pa"),
            None,
            "1e+308 MPa is too large a number to be written in Pa",
        ),
        (
            (-1.0e308, "degC", "degF"),
            "temperature",
            "-1e+308 degC is too large a number to be written in degF",
        ),
    ],
)
def test_a_conversion_that_has_no_meaning_is_refused(
    arguments: tuple[Any, Any, Any], kind: Any, message: str
) -> None:
    with pytest.raises(InvalidInputError) as refusal:
        convert(*arguments, kind=kind)
    assert str(refusal.value) == message


@pytest.mark.parametrize("position", [1, 2])
def test_a_name_that_is_no_unit_is_refused_with_the_units_that_there_are(position: int) -> None:
    arguments: list[Any] = [1.0, "psi", "MPa"]
    arguments[position] = "furlong"
    with pytest.raises(InvalidInputError) as refusal:
        convert(*arguments)
    assert str(refusal.value).startswith(
        "unit must be one of the units of rodlift, got 'furlong'; pressure: Pa, kPa, MPa, bar"
    )


KIND_AND_UNITS = [
    (kind, first, second)
    for kind, names in units.UNITS_BY_KIND.items()
    for first in names
    for second in names
]


@settings(max_examples=60, deadline=None)
@given(choice=st.sampled_from(KIND_AND_UNITS), value=st.floats(1.0e-3, 1.0e6))
def test_any_conversion_is_that_of_the_units_and_comes_back(
    choice: tuple[str, str, str], value: float
) -> None:
    kind, unit, to = choice
    there = convert(value, unit, to, kind=kind).result["value"]
    assert there == units.from_si(units.to_si(value, unit, kind=kind), to, kind=kind)
    back = convert(there, to, unit, kind=kind).result["value"]
    assert back == pytest.approx(value, rel=1e-9, abs=1e-6)


# --------------------------------------------------------------------------- #
# A case
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("what", "said"),
    [
        (None, "None"),
        (1.0, "1.0"),
        ("well.toml", "'well.toml'"),
        ({"fluid": 1}, "{'fluid': 1}"),
        (Case, "<class 'rodlift.case.Case'>"),
        (FLUID, None),  # a fluid and not a case; its text is long, and the message is not
        ("a" * 100_000, None),
    ],
)
def test_what_is_not_a_case_is_refused(what: Any, said: str | None) -> None:
    with pytest.raises(InvalidInputError) as of_the_fluid:
        fluid_properties(what, pressure=1.5e7, temperature=343.15)
    with pytest.raises(InvalidInputError) as of_the_check:
        case_check(what)
    message = str(of_the_fluid.value)
    assert str(of_the_check.value) == message
    assert message.startswith("case must be a Case, got ")
    assert len(message) < 400
    assert said is None or message == f"case must be a Case, got {said}"


def test_a_case_that_was_read_says_which_parts_it_has() -> None:
    assert case_check(Case()).result == {"parts": []}
    assert case_check(CASE).result == {"parts": ["fluid"]}
    well = Well(
        pipe=Pipe.vertical_well(depth=1500.0, diameter=0.062), bottomhole_temperature=343.15,
        surface_temperature=298.15,
    )  # fmt: skip
    inflow = VogelIPR(reservoir_pressure=9.0e6, max_rate_undamaged=1.0e-3)
    answer = case_check(Case(inflow=inflow, well=well, fluid=FLUID))
    assert (answer.command, answer.status) == ("case check", "ok")
    assert answer.written()["result"] == {"parts": ["fluid", "well", "inflow"]}


def test_the_schema_of_a_case_is_the_result_as_the_library_gives_it() -> None:
    answer = case_schema()
    assert (answer.command, answer.status) == ("case schema", "ok")
    assert answer.written()["result"] == schema()
    json.dumps(answer.written(), allow_nan=False)
