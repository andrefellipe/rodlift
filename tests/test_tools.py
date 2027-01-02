"""The calculations of rodlift as tools that an AI assistant calls (#184, #185).

``rodlift._tools`` has each tool as plain data and a plain function: its name, its title,
its description, the JSON Schema of its arguments and of its answer, and :func:`call`,
which runs it. Nothing here needs the SDK of the Model Context Protocol: the server that
publishes these tools is tested in ``tests/test_mcp.py``. These tests hold:

- ``tests/mcp.json``, the snapshot of what a model reads: the instructions of the server,
  and the name, the title, the description and the two schemas of every tool;
- the form of the schemas, in the few keywords that ``tests/schema_check.py`` knows, and
  what the clients ask of a name, of a description and of the names of the arguments;
- the answer of a tool against the direct call of the library, to the last digit, and
  against the schema of the answer;
- the rule of the units: a quantity comes with its unit, the schema says so and the
  reader refuses anything else;
- what the schema of the arguments refuses, the tool refuses, in the words of the
  library, and nothing else leaves a call but an answer or that refusal;
- the bound on the arguments of one call, and the work of one call.

What is particular to the tools of flow is in ``tests/test_tools_flow.py``, and
``tests/tool_arguments.py`` has the arguments of each of them that the tests here change.

The descriptions are part of the interface: a model reads them as instructions. After a
deliberate change, update the snapshot with::

    UPDATE_MCP_SNAPSHOT=1 uv run pytest tests/test_tools.py

and commit it with the change, so that the difference shows in the review.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import math
import os
import re
import subprocess
import sys
import warnings
from collections.abc import Iterator
from pathlib import Path as FilePath
from typing import Any, Final

import numpy as np
import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

import rodlift
from input_strategies import fluids, just_above_its_pour_point
from rodlift import _tools, units
from rodlift._calculations import (
    FIELD_UNITS,
    Answer,
    Quantity,
    Units,
    _written,
    fluid_properties,
    methods,
)
from rodlift._catalogue import KINDS
from rodlift._data import SchemaBuilder
from rodlift._report import collect, distinct
from rodlift._tools import (
    ANNOTATIONS,
    INSTRUCTIONS,
    MOST_POINTS,
    MOST_VALUES,
    TOOLS,
    call,
    input_schema,
    output_schema,
    reference,
    text_of,
)
from rodlift.case import FORMAT_VERSION, Case, _read_parts, schema
from rodlift.exceptions import (
    ConvergenceWarning,
    CorrelationRangeWarning,
    InvalidInputError,
    RodliftWarning,
    UnitsWarning,
)
from rodlift.pvt import BlackOil, Correlations, FluidProperties
from rodlift.units import UNITS_BY_KIND
from schema_check import ANNOTATIONS as SAYING_NOTHING
from schema_check import KEYWORDS, Path, bare_booleans, check, keywords, subschemas
from tool_arguments import (
    VALID_FLOW,
    VALID_ROD_PUMP,
    at,
    put,
    quantity,
    quantity_in,
    shown_units,
    unit_names,
    with_units,
    written_as_given,
)

SNAPSHOT: Final = FilePath(__file__).with_name("mcp.json")
CASE_SCHEMA: Final = schema()
INPUTS: Final = {name: input_schema(tool) for name, tool in TOOLS.items()}
OUTPUTS: Final = {name: output_schema(tool) for name, tool in TOOLS.items()}
with_documentation: Final = pytest.mark.skipif(
    rodlift.__doc__ is None, reason="python -OO removes the documentation"
)

FLUID: Final = BlackOil(api=30.0, gas_sg=0.7, gor=60.0, water_cut=0.4)
FLUID_GIVEN: Final[dict[str, Any]] = {
    "api": 30.0,
    "gas_sg": 0.7,
    "gor": {"value": 60.0, "unit": "m3/m3"},
    "water_cut": 0.4,
}
PRESSURE, TEMPERATURE = 10.0e6, 350.0
STATE: Final[dict[str, Any]] = {
    "pressure": {"value": 100.0, "unit": "bar"},
    "temperature": {"value": 350.0, "unit": "K"},
}
ARGUMENTS: Final[dict[str, Any]] = {"fluid": FLUID_GIVEN, **STATE}
#: A state at which the default correlation for the viscosity of the dead oil has no value.
TOO_COLD: Final = {"value": 250.0, "unit": "K"}
#: A pressure beyond the data of two correlations, at which the fluid still has numbers.
VERY_HIGH: Final = {"value": 2.0e9, "unit": "Pa"}


def as_text(data: object) -> str:
    """Plain data as the text of the snapshot."""
    return json.dumps(data, indent=1, ensure_ascii=False, allow_nan=False) + "\n"


def current() -> dict[str, Any]:
    """What the snapshot holds: what a model reads of the server and of every tool."""
    return {"instructions": INSTRUCTIONS, "annotations": dict(ANNOTATIONS), "tools": reference()}


def wrong_arguments(name: str, arguments: object) -> list[str]:
    """What the schema of the arguments of the tool ``name`` finds wrong in ``arguments``."""
    return check(INPUTS[name], INPUTS[name], arguments)[0]


def wrong_answer(name: str, written: object) -> list[str]:
    """What the schema of the answer of the tool ``name`` finds wrong in ``written``."""
    return check(OUTPUTS[name], OUTPUTS[name], written)[0]


def refusal(name: str, arguments: object) -> str:
    """The words with which the tool ``name`` refuses ``arguments``."""
    with pytest.raises(InvalidInputError) as refused:
        call(name, arguments)
    return str(refused.value)


# --------------------------------------------------------------------------- #
# The snapshot: what a model reads
# --------------------------------------------------------------------------- #
@pytest.mark.stored_output
@with_documentation
def test_what_a_model_reads_is_what_the_snapshot_holds() -> None:
    text = as_text(current())
    if os.environ.get("UPDATE_MCP_SNAPSHOT"):
        SNAPSHOT.write_text(text, encoding="utf-8", newline="\n")
    assert SNAPSHOT.read_text(encoding="utf-8") == text, (
        "the instructions, a description or a schema of a tool changed: if it is meant, "
        "update tests/mcp.json with UPDATE_MCP_SNAPSHOT=1 uv run pytest tests/test_tools.py"
    )


def test_the_reference_lists_the_tools_in_their_order_with_every_argument() -> None:
    listed = reference()
    assert list(listed) == list(TOOLS) == [
        "fluid_properties", "pressure_traverse", "temperature_profile", "inflow",
        "operating_point", "rod_pump_operating_point", "rod_pump_simulate",
        "rod_pump_design_checks", "rod_pump_diagnose", "pumping_unit_kinematics", "methods",
    ]  # fmt: skip
    for name, tool in TOOLS.items():
        entry = listed[name]
        assert tool.name == name
        assert (entry["title"], entry["description"]) == (tool.title, tool.description)
        assert entry["input_schema"] == INPUTS[name]
        assert entry["output_schema"] == OUTPUTS[name]
        names = [each["name"] for each in entry["arguments"]]
        assert names == list(INPUTS[name]["properties"])
        assert names[-1] == "units"  # which every tool takes, after its own
        required = [each["name"] for each in entry["arguments"] if each["required"]]
        assert required == INPUTS[name].get("required", [])


@with_documentation
def test_every_argument_says_what_it_is() -> None:
    for name, entry in reference().items():
        for argument in entry["arguments"]:
            said = INPUTS[name]["properties"][argument["name"]]["description"]
            assert argument["description"] == said
            assert said.endswith("."), (name, argument["name"])


def test_a_count_of_points_says_whether_an_answer_can_have_fewer() -> None:
    """Where the points are picked from those computed, and only there (#449)."""
    picked = {
        ("pressure_traverse", "profile_points"): "every node where the march has fewer",
        ("rod_pump_operating_point", "card_points"): "every point where the cycle has fewer",
        ("rod_pump_simulate", "card_points"): "every point where the cycle has fewer",
        ("rod_pump_design_checks", "torque_points"): "every point where the cycle has fewer",
        ("rod_pump_diagnose", "card_points"): "every point where the card has fewer",
    }
    counts = {
        (name, argument.name): argument.description
        for name, tool in TOOLS.items()
        for argument in tool.arguments
        if argument.name.endswith("_points")
    }
    assert len(counts) == 8
    for place, said in counts.items():
        what = f", or {picked[place]}" if place in picked else ""
        assert f", from 2 to {MOST_POINTS}{what}. Without it, " in said, place


@pytest.mark.parametrize("kind", [None, *UNITS_BY_KIND])
def test_a_number_of_a_result_is_valid_by_its_schema_in_every_unit_of_its_kind(
    kind: str | None,
) -> None:
    """The schema of a number is held to the function that writes the number.

    A fraction is the one kind that is a number alone in SI and a value with its unit in
    another, and no answer of today's tools has one.
    """
    root = {"$defs": dict(_tools._DEFINITIONS)}
    schema = _tools._of_a_kind(kind)
    alone, with_unit = 0.4, {"value": 0.4, "unit": "Pa"}
    if kind is None:
        assert check(root, schema, _written(alone, Units()))[0] == []
        assert check(root, schema, _written(None, Units()))[0] == []
        assert check(root, schema, with_unit)[0] != []
        return
    names = UNITS_BY_KIND[kind]
    shown = [Units(), Units("field"), *(Units("si", {kind: unit}) for unit in names)]
    forms = set()
    for units_of_the_answer in shown:
        for value in (alone, None):
            written = _written(Quantity(value, kind), units_of_the_answer)
            assert check(root, schema, written)[0] == [], (kind, units_of_the_answer, written)
            forms.add(type(written) in (float, type(None)))
    # A number alone is written for a kind whose first unit is "1", and for no other.
    assert forms == ({True, False} if names[0] == "1" else {False})
    assert (check(root, schema, alone)[0] == []) is (names[0] == "1")
    assert check(root, schema, {"value": alone})[0] != []  # a value without its unit


def wipe(data: Any) -> None:
    """Empty every object and every list of ``data``, the innermost first."""
    if isinstance(data, dict | list):
        for value in list(data.values()) if isinstance(data, dict) else list(data):
            wipe(value)
        data.clear()


@pytest.mark.parametrize("name", TOOLS)
def test_a_schema_that_was_given_out_is_not_the_one_given_next(name: str) -> None:
    """Whatever a caller does to a schema, at any depth, the next one is whole."""
    tool = TOOLS[name]
    for build in (input_schema, output_schema):
        kept = copy.deepcopy(build(tool))
        given_out = build(tool)
        wipe(given_out)
        assert given_out == {}
        assert build(tool) == kept
    said = copy.deepcopy(reference())
    wipe(reference())
    assert reference() == said
    assert said[name]["output_schema"]["properties"]["warnings"]["items"]["required"] == [
        "category",
        "message",
    ]


# --------------------------------------------------------------------------- #
# What the clients ask of a tool
# --------------------------------------------------------------------------- #
#: The characters of a name, as the specification of the protocol and one client have them.
NAME: Final = re.compile(r"[A-Za-z0-9_.-]+")
#: Where one client cuts the instructions of a server and the description of a tool.
LONGEST_TEXT: Final = 4096
#: The longest name of a tool that the criteria of one directory take.
LONGEST_NAME: Final = 64


@pytest.mark.parametrize("name", TOOLS)
def test_the_name_the_title_and_the_description_are_what_a_client_takes(name: str) -> None:
    tool = TOOLS[name]
    assert NAME.fullmatch(name)
    assert len(name) <= LONGEST_NAME
    assert tool.title
    assert tool.title[0].isupper()
    assert not tool.title.endswith(".")
    assert 0 < len(tool.description) < LONGEST_TEXT
    assert tool.description.endswith(".")
    assert "\n" not in tool.description


def test_the_instructions_fit_where_a_client_cuts_them() -> None:
    assert 0 < len(INSTRUCTIONS) < LONGEST_TEXT
    for name in TOOLS:
        assert len(as_text(INPUTS[name]["properties"]["units"]["description"])) < LONGEST_TEXT


def test_every_tool_says_that_it_only_computes() -> None:
    assert dict(ANNOTATIONS) == {
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    }


@pytest.mark.parametrize("name", TOOLS)
def test_the_description_names_what_the_tool_needs_and_what_it_may_answer(name: str) -> None:
    tool = TOOLS[name]
    for status in tool.statuses:
        if len(tool.statuses) > 1:
            assert status in tool.description, status
    for argument in tool.arguments:
        if argument.required and argument.name != "units":
            assert argument.name in tool.description, argument.name
    if name == "fluid_properties":  # the tool of the fluid says what a fluid needs
        for needed in INPUTS[name]["$defs"]["BlackOil"]["required"]:
            assert f"({needed})" in tool.description, needed


def test_the_gauge_units_that_a_description_names_are_those_of_the_library() -> None:
    gauge = [name for name in UNITS_BY_KIND["pressure"] if name.endswith("g")]
    assert list(_tools._GAUGE) == gauge == ["psig", "barg", "kPag", "kgf/cm2g"]
    assert f"({', '.join(gauge)})" in TOOLS["fluid_properties"].description
    for name in UNITS_BY_KIND["pressure"]:
        zero = float(units.to_si(0.0, name, kind="pressure"))
        assert zero == (units.P_STANDARD if name in gauge else 0.0), name


# --------------------------------------------------------------------------- #
# The schemas
# --------------------------------------------------------------------------- #
SCHEMAS: Final = [
    pytest.param(schemas[name], id=f"{name}-{which}")
    for name in TOOLS
    for which, schemas in (("arguments", INPUTS), ("answer", OUTPUTS))
]


def references(data: object) -> Iterator[str]:
    """Every ``$ref`` of a schema, at any depth."""
    for inner in subschemas(data):
        if "$ref" in inner:
            yield inner["$ref"]


@pytest.mark.parametrize("data", SCHEMAS)
def test_a_schema_is_plain_json_of_the_keywords_that_these_tests_know(data: Any) -> None:
    assert json.loads(json.dumps(data, allow_nan=False)) == data
    assert keywords(data) <= KEYWORDS | SAYING_NOTHING
    assert "$schema" not in data  # the draft 2020-12, which the protocol takes where none is named
    assert data["type"] == "object"
    assert data["additionalProperties"] is False
    # What one client does not send on to its model as it is: a choice at the root.
    assert not {"anyOf", "oneOf", "allOf"} & set(data)


@pytest.mark.parametrize("data", SCHEMAS)
def test_a_schema_is_an_object_wherever_a_client_expects_one(data: Any) -> None:
    """The rule of the Inspector of the Model Context Protocol on a bare true or false.

    The workflow *Inspector* runs it with ``--strict``, which counts a bare boolean where
    a schema object is expected as an error (:func:`schema_check.bare_booleans`).
    """
    assert bare_booleans(data) == []


@pytest.mark.parametrize("data", SCHEMAS)
def test_every_reference_leads_to_a_definition_and_every_definition_is_used(data: Any) -> None:
    used = set(references(data))
    assert all(name.startswith("#/$defs/") for name in used)
    assert {name.removeprefix("#/$defs/") for name in used} == set(data.get("$defs", {}))


@pytest.mark.parametrize("name", TOOLS)
def test_the_names_of_the_arguments_are_names_that_a_client_takes(name: str) -> None:
    for argument in INPUTS[name]["properties"]:
        assert NAME.fullmatch(argument)
        assert len(argument) <= LONGEST_NAME


def test_a_part_of_a_case_has_the_schema_of_the_case_with_the_units_required() -> None:
    """The same classes, fields, descriptions and names of methods; another form of a quantity."""
    given_ = INPUTS["fluid_properties"]
    assert given_["properties"]["fluid"] == CASE_SCHEMA["properties"]["fluid"]
    for name, definition in given_["$defs"].items():
        whole = CASE_SCHEMA["$defs"][name]
        if name in UNITS_BY_KIND:
            continue  # a kind of quantity: see the next test
        if name.removesuffix("_unit") in UNITS_BY_KIND:
            assert definition == whole  # the same units, with their other spellings
            continue
        assert set(definition["properties"]) == set(whole["properties"])
        for field, said in definition["properties"].items():
            other = whole["properties"][field]
            without = {key: value for key, value in said.items() if key != "default"}
            assert without == {key: value for key, value in other.items() if key != "default"}
            if "default" in other and said["default"] != other["default"]:
                # A default that is a quantity is written as its value is: with its unit.
                assert said["default"]["value"] == other["default"]
                assert said["default"]["unit"] in {names[0] for names in UNITS_BY_KIND.values()}


@pytest.mark.parametrize("name", TOOLS)
def test_a_quantity_of_the_arguments_is_a_value_with_a_unit_of_its_kind(name: str) -> None:
    definitions = INPUTS[name].get("$defs", {})
    for kind in (kind for kind in definitions if kind in UNITS_BY_KIND):
        with_unit = {
            "type": "object",
            "properties": {"value": {"type": "number"}, "unit": {"$ref": f"#/$defs/{kind}_unit"}},
            "required": ["value", "unit"],
            "additionalProperties": False,
        }
        definition = dict(definitions[kind])
        described = definition.pop("description")
        if UNITS_BY_KIND[kind][0] == "1":  # a fraction, which is a number
            assert definition == {"anyOf": [{"type": "number"}, with_unit]}
            assert described.endswith("a number, or a value with its unit.")
        else:
            assert definition == with_unit
            assert described.endswith("a value with its unit.")
        assert definitions[f"{kind}_unit"] == {"enum": unit_names(kind)}


def test_a_default_of_the_arguments_is_valid_by_its_own_schema() -> None:
    builder = SchemaBuilder(units_required=True)
    builder.define_all()
    root = {"$defs": builder.definitions}
    found = 0
    for definition in builder.definitions.values():
        for said in definition.get("properties", {}).values():
            if "default" not in said:
                continue
            found += 1
            rest = {key: value for key, value in said.items() if key != "default"}
            assert check(root, rest, said["default"])[0] == []
    assert found > 40


@pytest.mark.parametrize("name", TOOLS)
def test_units_takes_the_system_and_the_kinds_of_quantity_of_the_answer(name: str) -> None:
    tool = TOOLS[name]
    said = INPUTS[name]["properties"]["units"]
    assert said["type"] == "object"
    assert said["additionalProperties"] is False
    assert list(said["properties"]) == ["system", *tool.kinds]
    assert said["properties"]["system"] == {"enum": ["si", "field"], "default": "si"}
    for kind in tool.kinds:
        assert said["properties"][kind] == {"$ref": f"#/$defs/{kind}_unit"}
        assert kind in said["description"]
    assert "required" not in said


def test_the_kinds_of_quantity_of_the_fluid_are_those_of_its_result_and_of_its_state() -> None:
    answer = fluid_properties(Case(fluid=FLUID), pressure=PRESSURE, temperature=TEMPERATURE)
    of_the_answer = {
        value.kind
        for value in (*answer.result.values(), *answer.inputs.values())
        if isinstance(value, Quantity)
    }
    assert of_the_answer >= {"pressure", "temperature", "viscosity", "density"}
    # In the order of the units of the library, which is that of the argument ``units``.
    assert list(TOOLS["fluid_properties"].kinds) == [
        kind for kind in UNITS_BY_KIND if kind in of_the_answer
    ]


@pytest.mark.parametrize("name", TOOLS)
def test_the_answer_has_the_same_keys_for_every_tool(name: str) -> None:
    tool = TOOLS[name]
    said = OUTPUTS[name]
    assert list(said["properties"]) == [
        "rodlift", "format_version", "command", "status", "message", "inputs", "methods",
        "result", "warnings",
    ]  # fmt: skip
    assert said["required"] == [key for key in said["properties"] if key != "message"]
    assert said["properties"]["command"]["const"] == tool.command
    assert said["properties"]["status"]["enum"] == list(tool.statuses)
    assert set(tool.statuses) <= set(rodlift._status.MEANINGS)
    assert tool.statuses[0] == "ok"
    result = said["properties"]["result"]
    may_be_null = {"type": "null"} in result.get("anyOf", [])
    assert may_be_null == bool(tool.no_result)
    others = set(tool.statuses) - {"ok"}
    assert set(tool.no_result) <= others
    described = result.get("description", "")
    for status in tool.no_result:  # the description says with which statuses it is null
        every_other = set(tool.no_result) == others and "the status is not ok" in described
        assert status in described or every_other, status


@with_documentation
def test_every_number_of_the_result_of_the_fluid_may_have_no_value() -> None:
    """JSON has no NaN: a number without a value is null, and the schema says that it may be."""
    said = OUTPUTS["fluid_properties"]
    result = said["properties"]["result"]["anyOf"][0]
    fields = [each.name for each in dataclasses.fields(FluidProperties)]
    assert list(result["properties"]) == result["required"] == fields
    number, quantity = said["$defs"]["number"], said["$defs"]["quantity"]
    assert number["anyOf"] == [{"type": "number"}, {"type": "null"}]
    assert quantity["properties"] == {
        "value": {"$ref": "#/$defs/number"},
        "unit": {"type": "string"},
    }
    written = fluid_properties(
        Case(fluid=FLUID), pressure=PRESSURE, temperature=TEMPERATURE
    ).written()["result"]
    for name in fields:
        field = dict(result["properties"][name])
        assert field.pop("description")
        reference_ = "quantity" if isinstance(written[name], dict) else "number"
        assert field == {"$ref": f"#/$defs/{reference_}"}, name


# --------------------------------------------------------------------------- #
# The answer of a tool is that of the library
# --------------------------------------------------------------------------- #
def test_the_fluid_at_one_state_is_what_the_library_gives_to_the_last_digit() -> None:
    direct = FLUID.properties(PRESSURE, TEMPERATURE)
    written = call("fluid_properties", ARGUMENTS)
    assert wrong_answer("fluid_properties", written) == []
    assert list(written) == [
        "rodlift", "format_version", "command", "status", "inputs", "methods", "result",
        "warnings",
    ]  # fmt: skip
    assert (written["rodlift"], written["format_version"]) == (rodlift.__version__, FORMAT_VERSION)
    assert (written["command"], written["status"], written["warnings"]) == ("fluid", "ok", [])
    assert written["inputs"] == {
        "pressure": {"value": PRESSURE, "unit": "Pa"},
        "temperature": {"value": TEMPERATURE, "unit": "K"},
    }
    assert written["methods"] == FLUID.correlations.to_dict()
    for each in dataclasses.fields(FluidProperties):
        value = written["result"][each.name]
        number = value["value"] if isinstance(value, dict) else value
        expected = getattr(direct, each.name)
        assert number == (expected if math.isfinite(expected) else None), each.name
    assert written["result"]["oil_compressibility"] == {"value": None, "unit": "1/Pa"}  # saturated
    assert written["result"]["bubble_point"]["unit"] == "Pa"


def test_the_answer_is_the_one_of_the_calculation_that_the_command_line_runs() -> None:
    expected = fluid_properties(
        Case(fluid=FLUID), pressure=PRESSURE, temperature=TEMPERATURE
    ).written(Units.parse("field,viscosity=mPa.s"))
    written = call(
        "fluid_properties", {**ARGUMENTS, "units": {"system": "field", "viscosity": "mPa.s"}}
    )
    assert written == expected
    assert written["result"]["bubble_point"]["unit"] == "psi"
    assert written["result"]["oil_viscosity"]["unit"] == "mPa.s"
    assert written["inputs"]["temperature"]["unit"] == "degF"
    assert wrong_answer("fluid_properties", written) == []


@pytest.mark.parametrize(
    ("given_", "expected"),
    [
        (None, Units()),
        ({}, Units()),
        ({"system": "si"}, Units()),
        ({"system": "field"}, Units("field")),
        ({"pressure": "bar"}, Units("si", {"pressure": "bar"})),
        (
            {"system": "field", "pressure": "kgf/cm²", "temperature": "°C"},
            Units("field", {"pressure": "kgf/cm²", "temperature": "°C"}),
        ),
        ({"pressure": "psig"}, Units("si", {"pressure": "psig"})),
    ],
)
def test_units_names_the_system_and_the_unit_of_a_kind(given_: Any, expected: Units) -> None:
    arguments = ARGUMENTS if given_ is None else {**ARGUMENTS, "units": given_}
    assert wrong_arguments("fluid_properties", arguments) == []
    direct = fluid_properties(Case(fluid=FLUID), pressure=PRESSURE, temperature=TEMPERATURE)
    assert call("fluid_properties", arguments) == direct.written(expected)


def test_an_answer_repeats_an_input_as_it_was_given() -> None:
    """158 °F was written as 158.00000000000006 (issue #425)."""
    asked = {"pressure": quantity(230, "psig"), "temperature": quantity(158, "°F")}
    shown = {"pressure": "psig", "temperature": "degF"}
    written = call("fluid_properties", {"fluid": ARGUMENTS["fluid"], **asked, "units": shown})
    assert written["inputs"] == {
        "pressure": {"value": 230.0, "unit": "psig"},
        "temperature": {"value": 158.0, "unit": "degF"},
    }
    direct = fluid_properties(
        Case(fluid=FLUID),
        pressure=units.to_si(230.0, "psig", kind="pressure"),
        temperature=units.to_si(158.0, "degF", kind="temperature"),
    ).written(Units("si", shown))
    assert direct["inputs"] != written["inputs"]  # what a conversion of the state gives
    assert {**written, "inputs": direct["inputs"]} == direct


def _is_a_quantity(value: object) -> bool:
    return isinstance(value, dict) and set(value) == {"value", "unit"}


def _changed_on_its_way(value: float, unit: str, kind: str) -> float:
    """A number near ``value`` that a conversion to SI and back changes in a last digit."""
    near = (float(f"{value * (1.0 + step / 1000.0):.6g}") for step in range(500))
    return next(
        n for n in near if units.from_si(units.to_si(n, unit, kind=kind), unit, kind=kind) != n
    )


@pytest.mark.parametrize(
    ("name", "arguments", "asked"),
    [
        (name, arguments, asked)
        for name, several in {**VALID_FLOW, **VALID_ROD_PUMP}.items()
        for arguments in several
        for asked, value in arguments.items()
        if _is_a_quantity(value)
    ],
)
def test_every_tool_repeats_every_input_as_it_was_given(
    name: str, arguments: dict[str, Any], asked: str
) -> None:
    unit = arguments[asked]["unit"]
    kinds = [kind for kind in TOOLS[name].kinds if unit in unit_names(kind)]
    try:
        number = _changed_on_its_way(arguments[asked]["value"], unit, kinds[0])
    except StopIteration:  # as with cP: every number comes back as it went
        number = arguments[asked]["value"]
    given_ = {**arguments, asked: quantity(number, unit), "units": dict.fromkeys(kinds, unit)}
    written = call(name, given_)
    assert written["inputs"][asked] == {"value": number, "unit": unit}
    assert wrong_answer(name, written) == []


def test_in_oilfield_units_every_kind_of_the_answer_has_its_unit() -> None:
    written = call("fluid_properties", {**ARGUMENTS, "units": {"system": "field"}})
    found = {
        value["unit"]
        for part in ("inputs", "result")
        for value in written[part].values()
        if isinstance(value, dict)
    }
    assert found == {FIELD_UNITS[kind] for kind in TOOLS["fluid_properties"].kinds}


@settings(max_examples=60, deadline=None)
@given(
    data=st.data(),
    fluid=fluids(),
    pressure=st.floats(1.0e5, 6.0e7),
    temperature=st.floats(280.0, 420.0),
    units_=shown_units("fluid_properties"),
)
def test_any_fluid_in_any_units_is_what_the_library_gives(
    data: st.DataObject,
    fluid: BlackOil,
    pressure: float,
    temperature: float,
    units_: tuple[dict[str, str] | None, Units],
) -> None:
    """The same answer as the calculation on the fluid that ``to_si`` makes of the data.

    Without the states just above a pour point, where the library has a defect of its
    own (see ``just_above_its_pour_point``): the test below has the two sides of them.
    """
    fluid_given, fluid_in_si = with_units(fluid.to_dict(), data.draw)
    pressure_given, pressure_in_si = quantity_in(data.draw, pressure, "pressure")
    temperature_given, temperature_in_si = quantity_in(data.draw, temperature, "temperature")
    arguments = {"fluid": fluid_given, "pressure": pressure_given, "temperature": temperature_given}
    if units_[0] is not None:
        arguments["units"] = units_[0]
    assert wrong_arguments("fluid_properties", arguments) == []
    with collect() as said:  # what the fluid reports when it is built
        read = BlackOil.from_dict(fluid_in_si)
    assume(not just_above_its_pour_point(read, temperature_in_si))
    try:
        direct: Answer | InvalidInputError = fluid_properties(
            Case(fluid=read), pressure=pressure_in_si, temperature=temperature_in_si
        )
    except InvalidInputError as error:
        direct = error
    if isinstance(direct, InvalidInputError):
        assert refusal("fluid_properties", arguments) == str(direct)
        return
    direct = dataclasses.replace(direct, warnings=distinct([*said, *direct.warnings]))
    written = call("fluid_properties", arguments)
    assert written == written_as_given(direct, units_[1], arguments)
    assert wrong_answer("fluid_properties", written) == []
    assert written["status"] in TOOLS["fluid_properties"].statuses
    assert json.loads(text_of(written)) == written


def test_a_state_that_the_library_refuses_is_refused_in_its_words() -> None:
    """After the arguments are read: the temperature of an oil at its pour point.

    And 0.02 K above the pour point, the first of the temperatures that the property
    test above takes there, the answer of the library.
    """
    pour_point = {
        "pour_point": {"value": 280.0, "unit": "K"},
        "correlations": {"dead_oil_viscosity": "egbogah_ng_pour_point"},
    }
    at_it = {
        "fluid": {**FLUID_GIVEN, **pour_point},
        "pressure": STATE["pressure"],
        "temperature": {"value": 280.0, "unit": "K"},
    }
    assert wrong_arguments("fluid_properties", at_it) == []  # nothing that a schema sees
    assert refusal("fluid_properties", at_it) == (
        "temperature must be above the pour point for Egbogah-Ng"
    )
    fluid = dataclasses.replace(
        FLUID,
        pour_point=280.0,
        correlations=Correlations(dead_oil_viscosity="egbogah_ng_pour_point"),
    )
    assert not just_above_its_pour_point(fluid, 280.02)
    above = {**at_it, "temperature": {"value": 280.02, "unit": "K"}}
    direct = fluid_properties(Case(fluid=fluid), pressure=PRESSURE, temperature=280.02)
    assert direct.status == "ok"
    assert call("fluid_properties", above) == direct.written()


def test_a_state_that_a_correlation_cannot_take_is_a_status_and_no_result() -> None:
    """The case that does not succeed: an answer, valid by its schema, and not an error."""
    arguments = {**ARGUMENTS, "temperature": TOO_COLD}
    written = call("fluid_properties", arguments)
    direct = fluid_properties(Case(fluid=FLUID), pressure=PRESSURE, temperature=250.0)
    assert written == direct.written()
    assert (written["status"], written["result"]) == ("out_of_correlation_domain", None)
    assert written["message"].startswith("Beggs-Robinson dead-oil viscosity has no finite value")
    assert list(written)[:5] == ["rodlift", "format_version", "command", "status", "message"]
    assert written["methods"]["dead_oil_viscosity"] == "beggs_robinson"
    assert wrong_answer("fluid_properties", written) == []
    assert json.loads(text_of(written)) == written


def test_what_the_library_reports_is_in_the_answer_and_is_no_warning_of_python() -> None:
    """Warnings are errors in these tests: one that left the call would fail this one."""
    written = call("fluid_properties", {**ARGUMENTS, "pressure": VERY_HIGH})
    direct = fluid_properties(Case(fluid=FLUID), pressure=2.0e9, temperature=TEMPERATURE)
    assert written["status"] == "ok"
    assert written["warnings"] == [
        {"category": said.category.__name__, "message": said.message} for said in direct.warnings
    ]
    assert [said["category"] for said in written["warnings"]] == [
        "UnitsWarning", "CorrelationRangeWarning", "ConvergenceWarning",
    ]  # fmt: skip
    assert wrong_answer("fluid_properties", written) == []


def test_what_is_reported_while_the_arguments_are_read_is_in_the_answer() -> None:
    """A table whose gas in solution at the bubble point is not the producing gas-oil ratio."""
    table = {
        "pressure": {"value": [10.0, 50.0, 90.0], "unit": "bar"},
        "rs": {"value": [10.0, 35.0, 60.0], "unit": "m3/m3"},
        "bo": [1.05, 1.12, 1.19],
        "bubble_point": {"value": 90.0, "unit": "bar"},
    }
    fluid = {**FLUID_GIVEN, "gor": {"value": 80.0, "unit": "m3/m3"}, "pvt_table": table}
    arguments = {"fluid": fluid, **STATE, "pressure": {"value": 50.0, "unit": "bar"}}
    assert wrong_arguments("fluid_properties", arguments) == []
    with pytest.warns(RodliftWarning, match="the PVT table gives Rs = 60 m³/m³") as direct:
        BlackOil.from_dict(
            {
                **FLUID.to_dict(),
                "gor": 80.0,
                "pvt_table": {
                    "pressure": [1.0e6, 5.0e6, 9.0e6],
                    "rs": [10.0, 35.0, 60.0],
                    "bo": [1.05, 1.12, 1.19],
                    "bubble_point": 9.0e6,
                },
            }
        )
    written = call("fluid_properties", arguments)
    assert written["warnings"][0] == {
        "category": "RodliftWarning",
        "message": str(direct[0].message),
    }
    assert written["methods"]["solution_gor"] == "pvt_table"
    assert written["result"]["rs"] == {"value": 35.0, "unit": "m3/m3"}


def test_what_the_reading_and_the_calculation_both_report_is_written_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``warnings`` has each text once, whichever part of a call reported it."""
    table = {
        "pressure": {"value": [10.0, 50.0, 90.0], "unit": "bar"},
        "rs": {"value": [10.0, 35.0, 60.0], "unit": "m3/m3"},
        "bo": [1.05, 1.12, 1.19],
        "bubble_point": {"value": 90.0, "unit": "bar"},
    }
    fluid = {**FLUID_GIVEN, "gor": {"value": 80.0, "unit": "m3/m3"}, "pvt_table": table}
    arguments = {"fluid": fluid, **STATE, "pressure": {"value": 50.0, "unit": "bar"}}
    once = call("fluid_properties", arguments)

    def repeating(case: Case, *, pressure: float, temperature: float) -> Answer:
        answer = fluid_properties(case, pressure=pressure, temperature=temperature)
        assert case.fluid is not None
        with collect() as again:  # what the reading of the fluid reported, once more
            BlackOil.from_dict(case.fluid.to_dict())
        assert [said.message for said in again] == [once["warnings"][0]["message"]]
        return dataclasses.replace(answer, warnings=(*answer.warnings, *again, *again))

    monkeypatch.setattr(_tools, "fluid_properties", repeating)
    assert call("fluid_properties", arguments) == once
    assert len(once["warnings"]) == len({said["message"] for said in once["warnings"]}) >= 1


def test_a_rod_pump_is_read_with_the_unit_of_every_quantity_too() -> None:
    """No tool takes a rod pump yet: the reading that one will use is held here."""

    def with_unit(value: float, unit: str) -> dict[str, Any]:
        return {"value": value, "unit": unit}

    as_a_file = {
        "rods": {
            "sections": [
                {"length": 600.0, "diameter": "0.875 in"},
                {"length": 900.0, "diameter": "0.75 in"},
            ],
            "polished_rod_diameter": "1.25 in",
        },
        "tubing": {"inner_diameter": "2.441 in", "outer_diameter": "2.875 in", "anchored": True},
        "pump": {"plunger_diameter": "1.75 in", "dead_space": 0.5},
        "motion": {
            "type": "SurfaceMotion.harmonic",
            "stroke_length": "86 in",
            "strokes_per_minute": 8,
        },
    }
    with_units = {
        "rods": {
            "sections": [
                {"length": with_unit(600.0, "m"), "diameter": with_unit(0.875, "in")},
                {"length": with_unit(900.0, "m"), "diameter": with_unit(0.75, "in")},
            ],
            "polished_rod_diameter": with_unit(1.25, "in"),
        },
        "tubing": {
            "inner_diameter": with_unit(2.441, "in"),
            "outer_diameter": with_unit(2.875, "in"),
            "anchored": True,
        },
        "pump": {"plunger_diameter": with_unit(1.75, "in"), "dead_space": with_unit(0.5, "m")},
        "motion": {
            "type": "SurfaceMotion.harmonic",
            "stroke_length": with_unit(86.0, "in"),
            "strokes_per_minute": with_unit(8.0, "1/min"),
        },
    }
    in_a_file = _read_parts({"fluid": FLUID.to_dict(), "rod_pump": as_a_file})
    in_a_call = _read_parts({"fluid": FLUID_GIVEN, "rod_pump": with_units}, units_required=True)
    assert in_a_call == in_a_file
    assert in_a_call["rod_pump"].fluid == FLUID
    with pytest.raises(InvalidInputError) as refusal:
        _read_parts({"fluid": FLUID_GIVEN, "rod_pump": as_a_file}, units_required=True)
    assert str(refusal.value) == (
        "rod_pump.rods.sections[0].length: must be a value with its unit, as "
        "{'value': 2.5, 'unit': 'mm'}, got 600.0"
    )
    with pytest.raises(InvalidInputError) as refusal:
        _read_parts({"rod_pump": with_units}, units_required=True)
    assert str(refusal.value) == (
        "rod_pump: a rod pump pumps the fluid of the case, which has no fluid"
    )


@pytest.mark.parametrize("kind", [None, *KINDS])
def test_the_methods_are_what_the_calculation_gives(kind: str | None) -> None:
    arguments = {} if kind is None else {"kind": kind}
    assert wrong_arguments("methods", arguments) == []
    written = call("methods", arguments)
    assert written == methods(kind).written()
    assert wrong_answer("methods", written) == []
    assert json.loads(text_of(written)) == written
    if kind is None:
        assert written == call("methods") == call("methods", None)
        assert list(written["result"]["kinds"]) == list(KINDS)
        return
    for name in KINDS[kind].names:
        one = call("methods", {"kind": kind, "method": name})
        assert one == methods(kind, name).written()
        assert wrong_answer("methods", one) == []
        assert list(one["result"]["methods"]) == [name]


def test_the_inclinations_of_a_flow_correlation_are_in_the_unit_asked_for() -> None:
    in_si = call("methods", {"kind": "pressure_gradient", "method": "beggs_brill"})
    assert in_si["result"]["methods"]["beggs_brill"]["inclination"] == {
        "value": [-math.pi / 2, math.pi / 2],
        "unit": "rad",
    }
    for asked in ({"system": "field"}, {"angle": "deg"}):
        written = call(
            "methods", {"kind": "pressure_gradient", "method": "beggs_brill", "units": asked}
        )
        assert written["result"]["methods"]["beggs_brill"]["inclination"] == {
            "value": [-90.0, 90.0],
            "unit": "deg",
        }
        assert wrong_answer("methods", written) == []


#: Where one client cuts the result of a tool, in tokens. A token is one byte at least.
MOST_TOKENS: Final = 25_000


def test_no_answer_is_longer_than_a_client_reads() -> None:
    """Counted in bytes, which are no fewer than the tokens of a text."""
    sizes = {"every kind": len(text_of(call("methods")).encode())}
    for kind in KINDS:
        sizes[kind] = len(text_of(call("methods", {"kind": kind})).encode())
    in_any_unit = {"system": "field", "viscosity": "mPa.s", "gas_oil_ratio": "m³/m³"}
    fluid = call("fluid_properties", {**ARGUMENTS, "units": in_any_unit})
    sizes["fluid"] = len(text_of(fluid).encode())
    assert max(sizes.values()) < MOST_TOKENS, sizes
    assert max(sizes, key=lambda name: sizes[name]) == "pressure_gradient"


def test_the_list_of_the_tools_is_no_longer_than_it_was() -> None:
    """What a client that loads every tool puts before its model, counted in characters.

    A tool that takes a part of a case has the schema of that part among its own: the
    list of the protocol has a schema for each tool, and no field for what several tools
    share. So the fluid is written seven times, the well six, and the inflow, the rod pump
    and the options of its simulation three times each. The list was 102,344 characters
    when the tools of flow came, of which 71,031 are the schemas of the arguments, and
    235,709 when those of the rod pump came, of which 165,958. The fillage of a pump that
    fills partly, which two tools take and three give, brought it from 236,016 to 238,686
    (#110), and the travel of the plunger of a diagnosis under its own name, beside the key
    that it had before, to 239,168 (#511). The temperature of a table of the fluid, which
    is among the arguments of seven brought it to 240,498 (#532). It grows on purpose, with
    this number.

    A client that gives its model the names, and a tool when it is looked up, had 700
    tokens of it at the start of a conversation, and one that gives every tool had 84,000
    (docs/mcp.md, measured on 2026-12-23). The words that only a reader of Python needs,
    such as the name of a function or the SI unit of a number that comes with its own, are
    some 5 % of the arguments (#431).
    """
    sizes = {
        name: {
            key: len(json.dumps(entry[key], ensure_ascii=False, separators=(",", ":")))
            for key in ("title", "description", "input_schema", "output_schema")
        }
        for name, entry in reference().items()
    }
    total = sum(sum(each.values()) for each in sizes.values())
    assert total <= 240_800, sizes
    largest = max(sizes, key=lambda name: sizes[name]["input_schema"])
    assert largest == "rod_pump_operating_point"
    written = {
        part: sum(part in {each.name for each in tool.arguments} for tool in TOOLS.values())
        for part in ("fluid", "well", "inflow", "rod_pump", "options")
    }
    assert written == {"fluid": 7, "well": 6, "inflow": 3, "rod_pump": 3, "options": 3}
    assert len(INSTRUCTIONS) <= 1600


def test_the_text_of_an_answer_is_its_json_and_nothing_else() -> None:
    """One line, with the letters of a name as they are written, and no NaN."""
    written = call("methods", {"kind": "dead_oil_viscosity"})
    text = text_of(written)
    assert json.loads(text) == written
    assert text == json.dumps(written, ensure_ascii=False, allow_nan=False)
    assert "\n" not in text
    assert {"Ø", "é"} <= set(text)  # of the names of authors, in the references
    assert "\\u" not in text
    with pytest.raises(ValueError, match="Out of range float values are not JSON compliant"):
        text_of({"value": math.nan})


# --------------------------------------------------------------------------- #
# A quantity comes with its unit
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("where", "value", "said"),
    [
        (
            ("pressure",),
            100.0,
            "pressure: must be a value with its unit, as {'value': 2.5, 'unit': 'kPa'}, got 100.0",
        ),
        (
            ("pressure",),
            "100 bar",
            "pressure: must be a value with its unit, as {'value': 2.5, 'unit': 'kPa'}, "
            "got '100 bar'",
        ),
        (
            ("temperature",),
            350,
            "temperature: must be a value with its unit, as {'value': 2.5, 'unit': 'degC'}, "
            "got 350",
        ),
        (
            ("fluid", "gor"),
            60.0,
            "fluid.gor: must be a value with its unit, as {'value': 2.5, 'unit': 'scf/STB'}, "
            "got 60.0",
        ),
        (
            ("fluid", "gor"),
            "60 m3/m3",
            "fluid.gor: must be a value with its unit, as {'value': 2.5, 'unit': 'scf/STB'}, "
            "got '60 m3/m3'",
        ),
        (
            ("fluid", "water_cut"),
            "40 %",
            "fluid.water_cut: must be a number, or a value with its unit, as "
            "{'value': 2.5, 'unit': '%'}, got '40 %'",
        ),
        (
            ("fluid", "pour_point"),
            260.0,
            "fluid.pour_point: must be a value with its unit, as {'value': 2.5, 'unit': 'degC'}, "
            "got 260.0",
        ),
        (
            ("pressure",),
            {"value": 100.0},
            "pressure: a value with its unit has the keys 'value' and 'unit': this one has no unit",
        ),
        (
            ("pressure",),
            {"value": 100.0, "unit": "bar", "gauge": False},
            "pressure: a value with its unit has the keys 'value' and 'unit': this one has also "
            "'gauge'",
        ),
        (
            ("pressure",),
            {"value": "100", "unit": "bar"},
            "pressure.value: must be one number, got '100'",
        ),
        (
            ("pressure",),
            {"value": [100.0], "unit": "bar"},
            "pressure.value: must be one number, got [100.0]",
        ),
        (
            ("pressure",),
            {"value": 100.0, "unit": " bar"},
            "pressure.unit: must be the name of a unit alone, got ' bar'",
        ),
        (
            ("pressure",),
            {"value": 100.0, "unit": "m"},
            "pressure.unit: must be a unit of pressure, one of Pa, kPa, MPa, bar, psi, atm, "
            "kgf/cm2, psig, barg, kPag, kgf/cm2g, got 'm', which is a unit of length",
        ),
        (
            ("temperature",),
            {"value": 80.0, "unit": "C"},
            "temperature.unit: must be a unit of temperature, one of K, degC, degF, degR, got 'C'",
        ),
        (
            ("fluid", "pvt_table"),
            {
                "pressure": [1.0e6, 5.0e6, 9.0e6],
                "rs": {"value": [10.0, 35.0, 60.0], "unit": "m3/m3"},
                "bo": [1.05, 1.12, 1.19],
                "bubble_point": {"value": 90.0, "unit": "bar"},
            },
            "fluid.pvt_table.pressure[0]: must be a value with its unit, as "
            "{'value': 2.5, 'unit': 'kPa'}, got 1000000.0",
        ),
        (
            ("fluid", "pvt_table"),
            {
                "pressure": 9.0e6,
                "rs": {"value": [10.0, 35.0, 60.0], "unit": "m3/m3"},
                "bo": [1.05, 1.12, 1.19],
                "bubble_point": {"value": 90.0, "unit": "bar"},
            },
            "fluid.pvt_table.pressure: must be numbers with their unit, as "
            "{'value': [...], 'unit': ...}, got 9000000.0",
        ),
    ],
)
def test_a_quantity_without_its_unit_is_refused_by_the_schema_and_by_the_tool(
    where: tuple[str, ...], value: Any, said: str
) -> None:
    arguments = copy.deepcopy(ARGUMENTS)
    put(arguments, where, value)
    assert wrong_arguments("fluid_properties", arguments) != []
    assert refusal("fluid_properties", arguments) == said


@pytest.mark.parametrize(
    "water_cut", [0.4, 0, 1, {"value": 40.0, "unit": "%"}, {"value": 0.4, "unit": "1"}]
)
def test_a_fraction_is_a_number_or_a_value_with_its_unit(water_cut: Any) -> None:
    arguments = {**ARGUMENTS, "fluid": {**FLUID_GIVEN, "water_cut": water_cut}}
    assert wrong_arguments("fluid_properties", arguments) == []
    written = call("fluid_properties", arguments)
    expected = float(water_cut) if isinstance(water_cut, int | float) else 0.4
    fluid = dataclasses.replace(FLUID, water_cut=expected)
    direct = fluid_properties(Case(fluid=fluid), pressure=PRESSURE, temperature=TEMPERATURE)
    assert written == direct.written()


def test_a_gauge_pressure_is_read_above_one_atmosphere() -> None:
    gauge = call("fluid_properties", {**ARGUMENTS, "pressure": {"value": 100.0, "unit": "barg"}})
    absolute = float(units.to_si(100.0, "barg", kind="pressure"))
    assert absolute == 100.0e5 + units.P_STANDARD
    assert gauge["inputs"]["pressure"] == {"value": absolute, "unit": "Pa"}
    direct = fluid_properties(Case(fluid=FLUID), pressure=absolute, temperature=TEMPERATURE)
    assert gauge == direct.written()


def test_the_file_of_a_case_still_takes_a_number_in_the_unit_of_the_library() -> None:
    """What the tools ask of a quantity, they ask alone: the format of a case is as it was."""
    case = Case.from_dict({"format_version": FORMAT_VERSION, "fluid": FLUID.to_dict()})
    assert case.fluid == FLUID
    in_text = {**FLUID.to_dict(), "gor": "60 m3/m3", "water_cut": "40 %"}
    assert Case.from_dict({"format_version": FORMAT_VERSION, "fluid": in_text}).fluid == FLUID
    assert BlackOil.from_dict(FLUID.to_dict()) == FLUID


# --------------------------------------------------------------------------- #
# What is refused, in the words of the library
# --------------------------------------------------------------------------- #
ALL: Final = "fluid, pressure, temperature and units"
EVERY_TOOL: Final = (
    "fluid_properties, pressure_traverse, temperature_profile, inflow, operating_point, "
    "rod_pump_operating_point, rod_pump_simulate, rod_pump_design_checks, rod_pump_diagnose, "
    "pumping_unit_kinematics and methods"
)
KINDS_OF_METHOD: Final = ", ".join(KINDS)


def refused(name: str, arguments: Any, said: str) -> Any:
    """Arguments that the schema of the tool refuses, and what the tool says of them."""
    return pytest.param(name, arguments, said, True)


def beyond_a_schema(name: str, arguments: Any, said: str) -> Any:
    """Arguments that only the library can refuse: a schema of these keywords takes them."""
    return pytest.param(name, arguments, said, False)


@pytest.mark.parametrize(
    ("name", "arguments", "said", "by_the_schema"),
    [
        refused(
            "fluid_properties",
            [1, 2],
            f"the arguments of fluid_properties must be an object with {ALL}, got [1, 2]",
        ),
        refused(
            "fluid_properties",
            "fluid",
            f"the arguments of fluid_properties must be an object with {ALL}, got 'fluid'",
        ),
        refused(
            "fluid_properties",
            {1: 2},
            f"the arguments of fluid_properties must be an object with {ALL}, got {{1: 2}}",
        ),
        refused(
            "fluid_properties",
            {},
            "fluid, pressure and temperature are missing: fluid_properties needs fluid, "
            "pressure and temperature",
        ),
        refused(
            "fluid_properties",
            {"fluid": FLUID_GIVEN, "pressure": STATE["pressure"]},
            "temperature is missing: fluid_properties needs fluid, pressure and temperature",
        ),
        refused(
            "fluid_properties",
            {**ARGUMENTS, "temperatures": STATE["temperature"]},
            "fluid_properties has no argument 'temperatures': did you mean 'temperature'? "
            f"it has {ALL}",
        ),
        refused(
            "fluid_properties",
            {**ARGUMENTS, "case": {}},
            f"fluid_properties has no argument 'case': it has {ALL}",
        ),
        refused(
            "fluid_properties",
            {**ARGUMENTS, "well": {}},
            f"fluid_properties has no argument 'well': it has {ALL}",
        ),
        refused(
            "fluid_properties",
            {**ARGUMENTS, "units": None},
            "units: must not be null: an argument that is not given is left out",
        ),
        refused(
            "fluid_properties",
            {**ARGUMENTS, "fluid": None},
            "fluid: must not be null: an argument that is not given is left out",
        ),
        refused(
            "fluid_properties",
            {**ARGUMENTS, "fluid": [FLUID_GIVEN]},
            "fluid: must be a mapping with the fields of a BlackOil, got [{'api': 30.0, "
            "'gas_sg': 0.7, 'gor': {'unit': 'm3/m3', 'value': 60.0}, 'water_cut': 0.4}]",
        ),
        refused(
            "fluid_properties",
            {**ARGUMENTS, "fluid": {**FLUID_GIVEN, "gravity": 30.0}},
            "fluid: BlackOil has no field 'gravity': it has api, gas_sg, gor, water_cut, "
            "water_sg, y_n2, y_co2, y_h2s, separator, correlations, pour_point, "
            "viscosity_reference, viscosity_reference_kinematic and pvt_table",
        ),
        refused(
            "fluid_properties",
            {**ARGUMENTS, "fluid": {"gas_sg": 0.7}},
            "fluid: api and gor are missing: BlackOil needs api, gas_sg and gor",
        ),
        beyond_a_schema(
            "fluid_properties",
            {**ARGUMENTS, "fluid": {**FLUID_GIVEN, "api": -5.0}},
            "fluid.api: api must be positive, got -5.0",
        ),
        beyond_a_schema(
            "fluid_properties",
            {**ARGUMENTS, "pressure": {"value": -1.0, "unit": "bar"}},
            "pressure (Pa, absolute) and temperature (K) must be positive",
        ),
        beyond_a_schema(  # which JSON cannot write, and a client of the protocol cannot send
            "fluid_properties",
            {**ARGUMENTS, "pressure": {"value": math.inf, "unit": "bar"}},
            "pressure: data hold finite numbers, neither NaN nor infinity, got "
            "{'unit': 'bar', 'value': inf}",
        ),
        beyond_a_schema(  # a number of JSON that has no value in the unit of the library
            "fluid_properties",
            {**ARGUMENTS, "pressure": {"value": 1.0e308, "unit": "bar"}},
            "pressure: data hold finite numbers, neither NaN nor infinity, got "
            "{'unit': 'bar', 'value': 1e+308}",
        ),
        refused(
            "fluid_properties",
            {**ARGUMENTS, "units": "field"},
            "units: must be an object with system (si or field) and the unit of a kind of "
            "quantity (pressure, temperature, gas_oil_ratio, viscosity, density and "
            "compressibility), got 'field'",
        ),
        refused(
            "fluid_properties",
            {**ARGUMENTS, "units": {"system": "metric"}},
            "units.system: must be si or field, got 'metric'",
        ),
        refused(
            "fluid_properties",
            {**ARGUMENTS, "units": {"system": ["si"]}},
            "units.system: must be si or field, got ['si']",
        ),
        refused(
            "fluid_properties",
            {**ARGUMENTS, "units": {"system": None}},
            "units.system: must be si or field, got null",
        ),
        refused(
            "fluid_properties",
            {**ARGUMENTS, "units": {"length": "ft"}},
            "units: fluid_properties writes no quantity of the kind length: it takes system, "
            "pressure, temperature, gas_oil_ratio, viscosity, density and compressibility",
        ),
        refused(
            "fluid_properties",
            {**ARGUMENTS, "units": {"presure": "bar"}},
            "units: 'presure' is not a kind of quantity: did you mean 'pressure'? it takes "
            "system, pressure, temperature, gas_oil_ratio, viscosity, density and "
            "compressibility",
        ),
        refused(
            "fluid_properties",
            {**ARGUMENTS, "units": {"pressure": "ft"}},
            "units.pressure: must be a unit of pressure, one of Pa, kPa, MPa, bar, psi, atm, "
            "kgf/cm2, psig, barg, kPag, kgf/cm2g, got 'ft', which is a unit of length",
        ),
        refused(
            "fluid_properties",
            {**ARGUMENTS, "units": {"pressure": 3}},
            "units.pressure: must be the name of a unit, as text, got 3",
        ),
        refused(
            "fluid_properties",
            {**ARGUMENTS, "units": {"pressure": None}},
            "units.pressure: must be the name of a unit, as text, got null",
        ),
        refused(
            "fluid_properties",
            {**ARGUMENTS, "units": {"pressure": "bar "}},
            "units.pressure: must be the name of a unit alone, got 'bar '",
        ),
        refused(
            "methods",
            {"kind": "viscosity"},
            "'viscosity' is not a kind of method: did you mean 'liquid_viscosity'? there are "
            f"{KINDS_OF_METHOD}",
        ),
        refused(
            "methods",
            {"kind": ["oil_fvf"]},
            f"['oil_fvf'] is not a kind of method: there are {KINDS_OF_METHOD}",
        ),
        beyond_a_schema(  # the names of the methods of a kind are those of that kind
            "methods",
            {"kind": "oil_fvf", "method": "standings"},
            "'standings' is not a method of the kind oil_fvf: did you mean 'standing'? there "
            "are standing, vazquez_beggs, glaso, kartoatmodjo_schmidt",
        ),
        beyond_a_schema(  # one argument that asks for another
            "methods",
            {"method": "standing"},
            "a method is named with its kind",
        ),
        refused(
            "methods",
            {"kind": None},
            "kind: must not be null: an argument that is not given is left out",
        ),
        refused(
            "methods",
            {"kinds": "oil_fvf"},
            "methods has no argument 'kinds': did you mean 'kind'? it has kind, method and units",
        ),
        refused(
            "methods",
            {"units": {"pressure": "bar"}},
            "units: methods writes no quantity of the kind pressure: it takes system and angle",
        ),
    ],
)
def test_arguments_that_are_not_those_of_the_tool_are_refused(
    name: str, arguments: Any, said: str, by_the_schema: bool
) -> None:
    """In the words of the library, which name the argument: no error of Python."""
    assert refusal(name, arguments) == said
    assert (wrong_arguments(name, arguments) != []) == by_the_schema


def test_no_arguments_are_arguments_that_name_nothing() -> None:
    """The protocol may leave the arguments of a call out: the tool reads none."""
    assert refusal("fluid_properties", None) == refusal("fluid_properties", {})
    assert call("methods", None) == call("methods", {}) == call("methods")


@pytest.mark.parametrize(
    ("name", "said"),
    [
        ("fluid", f"'fluid' is not a tool of rodlift: there are {EVERY_TOOL}"),
        (
            "fluid_propertys",
            "'fluid_propertys' is not a tool of rodlift: did you mean 'fluid_properties'? "
            f"there are {EVERY_TOOL}",
        ),
        (None, f"None is not a tool of rodlift: there are {EVERY_TOOL}"),
        (3, f"3 is not a tool of rodlift: there are {EVERY_TOOL}"),
        (
            ["methods"],
            f"['methods'] is not a tool of rodlift: there are {EVERY_TOOL}",
        ),
    ],
)
def test_a_name_that_is_no_tool_is_refused(name: Any, said: str) -> None:
    assert refusal(name, {}) == said


def test_a_long_name_is_refused_in_a_few_words() -> None:
    for name, arguments in (("x" * 100_000, {}), ("methods", {"y" * 100_000: 1})):
        assert len(refusal(name, arguments)) < 400
    assert len(refusal("methods", {"kind": "z" * 100_000})) <= 1000
    assert len(refusal("methods", {"units": {"angle": "w" * 100_000}})) < 400


#: Names of units, and what is nearly one: of the kinds of the fluid, of others, misspelled.
NEARLY_UNITS: Final = [
    *(name for kind in ("pressure", "temperature", "gas_oil_ratio", "fraction", "angle")
      for name in unit_names(kind)),
    "m", "ft", "cP", "kg/m3", " bar", "bar ", "Bar", "PSI", "bar\n", "degf", "", "1/Pa",
]  # fmt: skip

#: A value with a unit, which is a quantity of some kind, or nearly one.
NEARLY_QUANTITIES: Final = st.fixed_dictionaries(
    {
        "value": st.sampled_from([0, 1, 0.4, 60.0, 350.0, 100.0, -1.0, 1.0e308, True, "1", None])
        | st.lists(st.sampled_from([1.0, 2.0, 3.0]), max_size=3),
        "unit": st.sampled_from(NEARLY_UNITS),
    }
)

#: Plain data of any form, as a client may send them in the place of anything.
ANYTHING: Final = st.recursive(
    st.none()
    | st.booleans()
    | st.integers(-3, 400)
    | st.floats(allow_nan=False, allow_infinity=False, width=32)
    | st.sampled_from(["si", "field", "standing", "oil_fvf", "100 bar", "0.4", "40 %", "60 m3/m3"])
    | st.sampled_from(NEARLY_UNITS)
    | NEARLY_QUANTITIES
    | st.text(max_size=4),
    lambda inner: (
        st.lists(inner, max_size=3)
        | st.dictionaries(
            st.sampled_from(
                ["value", "unit", "system", "pressure", "angle", "type", "api", "gor", "kind"]
            )
            | st.text(max_size=3),
            inner,
            max_size=3,
        )
    ),
    max_leaves=8,
)


def answer_or_refusal(name: str, arguments: object) -> dict[str, Any] | InvalidInputError:
    """What a call gives, where a test puts any number in the place of a pressure.

    At a state far from any well, as a temperature of 3 K, the correlations of the fluid
    let warnings of NumPy through before the library refuses the state or answers it.
    That is a defect of the library, #417, and these tests are about the form of the
    arguments: here, and here alone, NumPy may warn.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        try:
            return call(name, arguments)
        except InvalidInputError as error:
            return error


def places(data: Any, path: Path = ()) -> Iterator[Path]:
    """Every place of plain data where something stands."""
    if isinstance(data, dict):
        for key, value in data.items():
            yield (*path, key)
            yield from places(value, (*path, key))
    elif isinstance(data, list):
        for index, value in enumerate(data):
            yield (*path, index)
            yield from places(value, (*path, index))


VALID: Final[dict[str, list[dict[str, Any]]]] = {
    "fluid_properties": [
        ARGUMENTS,
        {
            **ARGUMENTS,
            "fluid": {
                **FLUID_GIVEN,
                "separator": {
                    "pressure": {"value": 100.0, "unit": "psig"},
                    "temperature": {"value": 60.0, "unit": "degF"},
                },
                "correlations": {"solution_gor": "vazquez_beggs", "oil_fvf": "vazquez_beggs"},
                "y_co2": {"value": 2.0, "unit": "%"},
                "pvt_table": {
                    "pressure": {"value": [10.0, 50.0, 90.0], "unit": "bar"},
                    "rs": [
                        {"value": 10.0, "unit": "m3/m3"},
                        {"value": 35.0, "unit": "m3/m3"},
                        {"value": 60.0, "unit": "m3/m3"},
                    ],
                    "bo": [1.05, 1.12, 1.19],
                    "bubble_point": {"value": 90.0, "unit": "bar"},
                },
            },
            "units": {"system": "field", "viscosity": "cP"},
        },
    ],
    "methods": [
        {},
        {"kind": "oil_fvf"},
        {"kind": "pressure_gradient", "method": "beggs_brill", "units": {"angle": "deg"}},
    ],
    **VALID_FLOW,
    **VALID_ROD_PUMP,
}


@pytest.mark.parametrize("name", TOOLS)
def test_the_arguments_that_these_tests_change_are_valid_and_are_answered(name: str) -> None:
    for arguments in VALID[name]:
        assert wrong_arguments(name, arguments) == []
        assert wrong_answer(name, call(name, arguments)) == []


@settings(max_examples=300, deadline=None)
@given(data=st.data(), name=st.sampled_from(sorted(TOOLS)), anything=ANYTHING)
def test_what_the_schema_refuses_the_tool_refuses_and_nothing_else_leaves_a_call(
    data: st.DataObject, name: str, anything: Any
) -> None:
    """Anything in the place of anything: an answer, or the refusal of the library."""
    arguments = copy.deepcopy(data.draw(st.sampled_from(VALID[name])))
    where = data.draw(st.sampled_from([(), *places(arguments)]))
    if not where:
        arguments = {} if anything is None else anything  # no arguments name nothing
    elif data.draw(st.booleans()):
        put(arguments, where, anything)
    else:  # one more key, beside those that there are
        holder = at(arguments, where[:-1])
        if isinstance(holder, dict):
            holder[data.draw(st.sampled_from(["more", "units", "value", "unit", "kind"]))] = (
                anything
            )
        else:
            holder.append(anything)
    refused_by_the_schema = wrong_arguments(name, arguments) != []
    written = answer_or_refusal(name, arguments)
    if isinstance(written, InvalidInputError):
        assert 0 < len(str(written)) <= 1000
        return
    assert not refused_by_the_schema, arguments
    assert wrong_answer(name, written) == []
    assert json.loads(text_of(written)) == written


#: Where a quantity, or the name of a unit, stands in the second of the valid arguments.
WHERE_A_UNIT_IS: Final[tuple[Path, ...]] = (
    ("pressure",),
    ("temperature",),
    ("fluid", "gor"),
    ("fluid", "water_cut"),
    ("fluid", "y_co2"),
    ("fluid", "separator", "pressure"),
    ("fluid", "separator", "temperature"),
    ("fluid", "pvt_table", "pressure"),
    ("fluid", "pvt_table", "rs", 1),
    ("fluid", "pvt_table", "bubble_point"),
    ("units", "viscosity"),
    ("units", "system"),
    ("pressure", "unit"),
    ("temperature", "value"),
)


@settings(max_examples=300, deadline=None)
@given(
    where=st.sampled_from(WHERE_A_UNIT_IS),
    nearly=NEARLY_QUANTITIES
    | st.sampled_from(NEARLY_UNITS)
    | st.sampled_from([0.4, 1, 60.0, 350.0, "100 bar", "40 %", True, None]),
)
def test_what_is_nearly_a_quantity_is_taken_or_refused_as_the_schema_says(
    where: Path, nearly: Any
) -> None:
    """A unit of another kind, a name that is nearly one, a number alone: where a unit belongs."""
    arguments = copy.deepcopy(VALID["fluid_properties"][1])
    put(arguments, where, nearly)
    refused_by_the_schema = wrong_arguments("fluid_properties", arguments) != []
    written = answer_or_refusal("fluid_properties", arguments)
    if isinstance(written, InvalidInputError):
        # What a schema of these keywords cannot refuse is a number that the library has
        # no use for: it names the number, or the rows of the table that it is in.
        if not refused_by_the_schema:
            assert not isinstance(nearly, str), (where, nearly, str(written))
        return
    assert not refused_by_the_schema, (where, nearly)
    assert wrong_answer("fluid_properties", written) == []


# --------------------------------------------------------------------------- #
# Bounded work
# --------------------------------------------------------------------------- #
def test_the_arguments_of_one_call_hold_so_many_values_and_no_more() -> None:
    """The root, ``units``, the list and its numbers: each counts for one."""
    at_the_limit = {"units": {"system": [0] * (MOST_VALUES - 3)}}
    assert _tools._count(at_the_limit) == MOST_VALUES
    assert refusal("methods", at_the_limit).startswith("units.system: must be si or field, got ")
    one_more = {"units": {"system": [0] * (MOST_VALUES - 2)}}
    assert refusal("methods", one_more) == (
        f"the arguments of methods hold more than {MOST_VALUES} values, which is the most that "
        "one call takes: every number, text, list and object counts"
    )
    assert MOST_VALUES == 10_000


def test_a_table_of_laboratory_data_is_far_from_the_bound() -> None:
    rows = 300
    pressures = [float(row + 1) for row in range(rows)]
    table = {
        "pressure": {"value": pressures, "unit": "bar"},
        "rs": {"value": [0.2 * p for p in pressures], "unit": "m3/m3"},
        "bo": [1.0 + 0.0005 * p for p in pressures],
        "bubble_point": {"value": float(rows), "unit": "bar"},
    }
    fluid = {**FLUID_GIVEN, "gor": {"value": 0.2 * rows, "unit": "m3/m3"}, "pvt_table": table}
    arguments = {"fluid": fluid, **STATE}
    assert _tools._count(arguments) < MOST_VALUES // 10
    written = call("fluid_properties", arguments)
    assert written["status"] == "ok"
    assert written["result"]["rs"] == {"value": 20.0, "unit": "m3/m3"}


def test_what_is_too_deep_is_counted_and_refused_without_an_error_of_python() -> None:
    deep: Any = 0
    for _ in range(50_000):
        deep = [deep]
    assert _tools._count({"kind": deep}) == MOST_VALUES + 1
    assert refusal("methods", {"kind": deep}).startswith("the arguments of methods hold more than")
    shallow: Any = 0
    for _ in range(5000):
        shallow = {"pvt_table": shallow}
    assert _tools._count(shallow) < MOST_VALUES
    message = refusal("fluid_properties", {**ARGUMENTS, "fluid": {**FLUID_GIVEN, **shallow}})
    assert message.startswith("fluid.pvt_table: ")


def test_one_call_builds_the_fluid_once_and_asks_for_its_properties_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The work of one call is that of one state, and is counted, not timed."""
    built: list[BlackOil] = []
    asked: list[tuple[float, float]] = []
    build, properties = BlackOil.__post_init__, BlackOil.properties

    def counted_build(self: BlackOil) -> None:
        built.append(self)
        build(self)

    def counted_properties(self: BlackOil, pressure: Any, temperature: Any) -> Any:
        asked.append((pressure, temperature))
        return properties(self, pressure, temperature)

    monkeypatch.setattr(BlackOil, "__post_init__", counted_build)
    monkeypatch.setattr(BlackOil, "properties", counted_properties)
    written = call("fluid_properties", ARGUMENTS)
    assert written["status"] == "ok"
    assert len(built) == 1
    assert asked == [(PRESSURE, TEMPERATURE)]


def test_the_same_arguments_give_the_same_answer_and_are_not_changed() -> None:
    for name, examples in VALID.items():
        for arguments in examples:
            kept = copy.deepcopy(arguments)
            first = call(name, arguments)
            assert call(name, arguments) == first
            assert arguments == kept


# --------------------------------------------------------------------------- #
# Warnings: those of the library, and those of two calls at once
# --------------------------------------------------------------------------- #
def test_the_warnings_of_a_call_are_in_its_answer_where_another_collects() -> None:
    """A tool that is called inside a block that collects keeps its warnings to its answer."""
    with collect() as outside:
        written = call("fluid_properties", {**ARGUMENTS, "pressure": VERY_HIGH})
    assert [said["category"] for said in written["warnings"]] == [
        UnitsWarning.__name__,
        CorrelationRangeWarning.__name__,
        ConvergenceWarning.__name__,
    ]
    assert outside == []


def test_an_error_of_the_arithmetic_is_in_the_answer_and_is_not_hidden(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Once for each kind in the answer, whose reader does not see the warnings of a process.

    It stays a warning too, of each line that computed: it is a defect of the library, which
    should have refused the state, and another test of a tool fails on it.
    """

    def with_errors(case: Case, *, pressure: float, temperature: float) -> Answer:
        for far in (1e308, 1e307):
            np.float64(far) * np.float64(far)
            np.log(np.array([1.0, -far]))
        np.array([1.0]) / np.array([0.0])
        with np.errstate(divide="ignore"):  # a place that expects it, and says so
            np.log(np.float64(0.0))
        return fluid_properties(case, pressure=pressure, temperature=temperature)

    expected = call("fluid_properties", ARGUMENTS)
    monkeypatch.setattr(_tools, "fluid_properties", with_errors)
    before = np.geterr()
    with pytest.warns(RuntimeWarning) as log:
        written = call("fluid_properties", ARGUMENTS)
    assert np.geterr() == before
    met = [
        f"{kind} encountered in the arithmetic of the calculation, so that a number of the "
        "result can be meaningless: check the values given and their units"
        for kind in ("overflow", "invalid value", "divide by zero")
    ]
    said = [{"category": "RuntimeWarning", "message": each} for each in met]
    assert written == {**expected, "warnings": said}
    assert [(str(each.message), each.filename) for each in log] == [
        (met[k], __file__) for k in (0, 1, 0, 1, 2)
    ]


def test_another_warning_of_python_is_not_in_the_answer_and_is_not_hidden(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """That of a deprecation says nothing of the result: it stays a warning."""

    def with_a_deprecation(case: Case, *, pressure: float, temperature: float) -> Answer:
        warnings.warn("another package will change", DeprecationWarning, stacklevel=1)
        return fluid_properties(case, pressure=pressure, temperature=temperature)

    expected = call("fluid_properties", ARGUMENTS)
    monkeypatch.setattr(_tools, "fluid_properties", with_a_deprecation)
    with pytest.warns(DeprecationWarning, match="another package will change"):
        written = call("fluid_properties", ARGUMENTS)
    assert written == expected
    assert written["warnings"] == []


# --------------------------------------------------------------------------- #
# The module needs no SDK
# --------------------------------------------------------------------------- #
def test_the_tools_are_imported_without_the_sdk_of_the_protocol() -> None:
    code = (
        "import sys\n"
        "sys.modules['mcp'] = None  # as where the SDK is not installed\n"
        "import rodlift._tools as tools\n"
        "tools.reference()\n"
        "written = tools.call('methods', {'kind': 'oil_fvf'})\n"
        "assert written['status'] == 'ok'\n"
        "loaded = sorted(name for name in ('mcp', 'pydantic', 'anyio', 'jsonschema')\n"
        "                if sys.modules.get(name) is not None)\n"
        "print(loaded)\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert (done.returncode, done.stdout.strip(), done.stderr) == (0, "[]", "")
