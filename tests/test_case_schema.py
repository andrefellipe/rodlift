"""The JSON Schema of a case says what rodlift reads (#381).

:func:`rodlift.case.schema` is generated from the classes, and so is the reader. These
tests hold the two to each other, with the check of ``tests/schema_check.py``:

- the schema is plain JSON of a few keywords, whose references all lead somewhere, with
  an object wherever a client expects a schema to be one;
- ``tests/case_schema.json`` is the schema, so that a change of it shows in a review;
- what an object writes is valid by the schema;
- the same data with every quantity in another unit of its kind, as text, as a value
  with its unit or as a column with one, are valid, and read to what
  :func:`rodlift.units.to_si` gives;
- data of a wrong form are refused by the schema and by the reader, both, but for the
  unit of the other viscosity at a measured point, which the reader alone can tell;
- the pattern of a quantity as text takes what :func:`rodlift.units.parse_quantity`
  reads, as Python runs it and as JavaScript does, where Node.js is installed.

The schema is part of the format, which is stable from its first release. After a
deliberate change, update the snapshot with::

    UPDATE_CASE_SCHEMA=1 uv run pytest tests/test_case_schema.py

and commit it with the change. A new field, a new unit or a new class adds to the
schema; an entry that is removed or changed breaks the data that users have written, and
needs a new version of the format (``rodlift.case.FORMAT_VERSION``).
"""

from __future__ import annotations

import copy
import dataclasses
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path as FilePath
from typing import Any, Final

import numpy as np
import pytest
from hypothesis import example, find, given, settings
from hypothesis import strategies as st

import rodlift
from input_strategies import AT_THE_ENDS, STRATEGIES
from rodlift import _data, units
from rodlift.case import FORMAT_VERSION, Case, schema
from rodlift.exceptions import InvalidInputError
from rodlift.pvt import BlackOil, Correlations
from rodlift.units import UNITS_BY_KIND, parse_quantity
from schema_check import (
    ANNOTATIONS,
    BOOLEAN_VALUED,
    KEYWORDS,
    Path,
    bare_booleans,
    check,
    keywords,
    subschemas,
)

SNAPSHOT: Final = FilePath(__file__).with_name("case_schema.json")
SCHEMA: Final = schema()
DEFINITIONS: Final[dict[str, Any]] = SCHEMA["$defs"]
CLASSES: Final[dict[str, type]] = {cls.__name__: cls for cls in _data.describable()} | {
    "Case": Case
}
FAMILIES: Final = {
    "InflowPerformance": ("LinearIPR", "VogelIPR", "FetkovichIPR", "WigginsIPR", "CompositeIPR"),
    "PolishedRodMotion": ("PumpingUnit", "SurfaceMotion"),
    "Counterbalance": ("CrankCounterbalance", "AirCounterbalance"),
}
#: The kinds of the numbers of the input classes and of the class methods that build them.
KINDS: Final = sorted(name for name in DEFINITIONS if name in UNITS_BY_KIND)
with_documentation: Final = pytest.mark.skipif(
    rodlift.__doc__ is None, reason="python -OO removes the documentation"
)


def as_text(data: object) -> str:
    """Plain data as the text of the snapshot."""
    return json.dumps(data, indent=1, ensure_ascii=False, allow_nan=False) + "\n"


def forms_of(name: str) -> list[str]:
    """The class ``name`` and the class methods that build it, as data name them."""
    return [name, *(method for method in _data._METHOD_KINDS if method.partition(".")[0] == name)]


def schema_of(name: str) -> dict[str, Any]:
    """The schema of the data that ``from_dict`` of the class ``name`` reads, or of a family.

    A class that a class method builds is described in any of its forms, as the schema
    describes it wherever an object of the class is held.
    """
    if name == "Case":
        return SCHEMA
    forms = forms_of(name)
    if name in FAMILIES or len(forms) == 1:
        return {"$ref": f"#/$defs/{name}"}
    return {"oneOf": [{"$ref": f"#/$defs/{form}"} for form in forms]}


def wrong(name: str, data: object) -> list[str]:
    """What the schema finds wrong in ``data`` as the data of the class ``name``."""
    return check(SCHEMA, schema_of(name), data)[0]


def reads(name: str, data: Any) -> bool:
    """Whether rodlift reads ``data`` as the data of the class ``name``."""
    try:
        CLASSES[name].from_dict(data)  # type: ignore[attr-defined]
    except InvalidInputError:
        return False
    return True


# --------------------------------------------------------------------------- #
# The schema itself
# --------------------------------------------------------------------------- #
def test_the_schema_is_plain_json_of_the_draft_2020_12() -> None:
    assert json.loads(as_text(SCHEMA)) == SCHEMA
    assert SCHEMA["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert SCHEMA["type"] == "object"
    assert SCHEMA["required"] == ["format_version"]
    assert SCHEMA["additionalProperties"] is False
    assert SCHEMA["properties"]["format_version"]["const"] == FORMAT_VERSION
    assert list(SCHEMA["properties"]) == [
        "$schema",
        "format_version",
        "fluid",
        "well",
        "inflow",
        "rod_pump",
        "options",
    ]
    # Each call builds the schema anew: a caller may change what it was given.
    changed = schema()
    changed["$defs"].clear()
    changed["properties"]["fluid"]["more"] = 1
    assert schema() == SCHEMA


@pytest.mark.stored_output
@with_documentation
def test_the_schema_is_the_one_of_the_snapshot() -> None:
    """A change of the schema is a change of the format, and is committed with it."""
    if os.environ.get("UPDATE_CASE_SCHEMA"):
        SNAPSHOT.write_text(as_text(SCHEMA), encoding="utf-8")
    stored = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    names = sorted(set(stored["$defs"]) | set(DEFINITIONS))
    differ = [name for name in names if stored["$defs"].get(name) != DEFINITIONS.get(name)]
    differ += [key for key in SCHEMA if key != "$defs" and stored.get(key) != SCHEMA[key]]
    assert not differ, (
        "The schema of a case differs from tests/case_schema.json in "
        f"{', '.join(differ)}. An entry that is removed or changed breaks the data that "
        "users have: it needs a new version of the format. If the change is deliberate, "
        "update the snapshot (see the module docstring)."
    )
    assert SNAPSHOT.read_text(encoding="utf-8") == as_text(SCHEMA)


def test_the_schema_uses_the_keywords_that_these_tests_know_and_no_other() -> None:
    assert keywords(SCHEMA) - ANNOTATIONS == KEYWORDS


def test_every_reference_leads_to_a_definition() -> None:
    references = {
        inner["$ref"].removeprefix("#/$defs/") for inner in subschemas(SCHEMA) if "$ref" in inner
    }
    assert all(
        inner["$ref"].startswith("#/$defs/") for inner in subschemas(SCHEMA) if "$ref" in inner
    )
    assert references <= set(DEFINITIONS)
    # What no other definition holds is what a case does not hold: it is defined for the
    # programs that take it by itself.
    assert set(DEFINITIONS) - references == {
        "Counterbalance",
        "Rates",
        "Rates.from_liquid",
        "RodPumpSystem",
        "SurfaceCard",
        "TemperatureProfile",
        "TemperatureProfile.for_pipe",
        "UnitRating",
    }


def test_a_schema_is_an_object_wherever_a_client_expects_one() -> None:
    """``true`` and ``false`` stand for a schema after ``additionalProperties`` and its kin alone.

    The tools of the server for AI assistants (#184) take these definitions as they are,
    and the Inspector of the Model Context Protocol counts a bare boolean in any other
    place as an error (:func:`schema_check.bare_booleans`).
    """
    assert bare_booleans(SCHEMA) == []


def test_the_check_of_bare_booleans_finds_each_place_that_the_inspector_counts() -> None:
    # A row closed by a bare false after the items that it names.
    row = {"type": "array", "prefixItems": [{"type": "number"}], "items": False, "minItems": 1}
    assert bare_booleans(row) == ["/items"]
    assert bare_booleans({"$defs": {"Row": {"anyOf": [row, {"type": "null"}]}}}) == [
        "/$defs/Row/anyOf/0/items"
    ]
    assert bare_booleans(True) == ["."]
    assert bare_booleans({"properties": {"any": True}, "not": False}) == [
        "/properties/any",
        "/not",
    ]
    assert bare_booleans({"prefixItems": [False], "items": [True]}) == [
        "/prefixItems/0",
        "/items/0",
    ]
    # Where a client takes them.
    closed = dict.fromkeys(BOOLEAN_VALUED, False)
    assert bare_booleans({"type": "object", **closed, "properties": {"inner": closed}}) == []


def test_a_row_takes_the_items_that_it_names_and_no_other() -> None:
    """A row, such as a measured (temperature, viscosity), has as many items as it names.

    The schema says so by ``minItems`` and ``maxItems``, and the reader refuses a row of
    another length too (``tests/test_case_data.py``).
    """
    rows = [inner for inner in subschemas(SCHEMA) if "prefixItems" in inner]
    assert rows
    for row in rows:
        count = len(row["prefixItems"])
        for length in range(count + 3):
            found = check(SCHEMA, row, [1.0] * length)[0]
            assert bool(found) is (length != count), (row, length, found)


def test_where_an_object_is_held_it_may_be_given_in_any_of_its_forms() -> None:
    held = {
        ("Well", "pipe"): "Pipe",
        ("TemperatureProfile.for_pipe", "pipe"): "Pipe",
        ("RodPumpSystem", "rods"): "RodString",
        ("RodPumpSystem", "fluid"): "BlackOil",
        ("RodPumpSystem", "motion"): "PolishedRodMotion",
        ("BlackOil", "separator"): "Separator",
    }
    for (owner, field), name in held.items():
        inside = dict(DEFINITIONS[owner]["properties"][field])
        inside.pop("description", None)
        assert inside == schema_of(name), (owner, field)
    assert "oneOf" in schema_of("Pipe")
    assert SCHEMA["properties"]["inflow"]["$ref"] == "#/$defs/InflowPerformance"
    assert SCHEMA["properties"]["well"]["$ref"] == "#/$defs/Well"


def test_every_class_every_class_method_every_family_and_every_kind_has_a_definition() -> None:
    classes = set(CLASSES) - {"Case"}
    assert set(DEFINITIONS) == (
        classes
        | set(_data._METHOD_KINDS)
        | set(FAMILIES)
        | set(KINDS)
        | {f"{kind}_unit" for kind in KINDS}
    )
    assert len(classes) == 27
    for name, members in FAMILIES.items():
        forms = [one["$ref"].removeprefix("#/$defs/") for one in DEFINITIONS[name]["oneOf"]]
        assert {form.partition(".")[0] for form in forms} == set(members)
        # In a family every form says its type: a class by a rule of the family, and a
        # class method by its own definition.
        for one in DEFINITIONS[name]["oneOf"]:
            form = one["$ref"].removeprefix("#/$defs/")
            assert ("type" in DEFINITIONS[form].get("required", [])) != (
                one.get("required") == ["type"]
            )


@pytest.mark.parametrize("name", sorted(set(DEFINITIONS) - set(FAMILIES) - set(UNITS_BY_KIND)))
def test_a_definition_of_an_object_names_its_type_and_closes_its_keys(name: str) -> None:
    definition = DEFINITIONS[name]
    if name.endswith("_unit"):
        kind = name.removesuffix("_unit")
        assert definition == {"enum": [*UNITS_BY_KIND[kind], *units._spellings(kind)]}
        return
    assert definition["type"] == "object"
    assert definition["additionalProperties"] is False
    assert definition["properties"]["type"] == {"const": name}
    assert set(definition.get("required", [])) <= set(definition["properties"])
    assert ("type" in definition.get("required", [])) == ("." in name)  # a class method


@with_documentation
def test_every_class_and_every_field_is_described() -> None:
    for name in sorted(set(DEFINITIONS) - set(UNITS_BY_KIND)):
        if name.endswith("_unit"):
            continue
        definition = DEFINITIONS[name]
        assert definition["description"].endswith("."), name
        for key, field in definition.get("properties", {}).items():
            if key != "type":
                assert field.get("description"), f"{name}.{key} has no description"
    for key, part in SCHEMA["properties"].items():
        assert part["description"], key
    text = as_text(SCHEMA)
    assert "``" not in text  # the marks of the documentation are not in the descriptions
    assert ":class:" not in text
    assert ":func:" not in text
    assert ":meth:" not in text


def without_descriptions(node: Any) -> Any:
    if isinstance(node, dict):
        return {k: without_descriptions(v) for k, v in node.items() if k != "description"}
    if isinstance(node, list):
        return [without_descriptions(item) for item in node]
    return node


def test_without_the_documentation_the_schema_says_the_same_of_the_form(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Python run with -OO removes the documentation, which the descriptions are read from."""
    monkeypatch.setattr(_data, "described", lambda _: ("", {}))
    _data._formats.cache_clear()
    try:
        bare = schema()
    finally:
        monkeypatch.undo()
        _data._formats.cache_clear()
    assert without_descriptions(bare) == without_descriptions(SCHEMA)
    assert "description" not in bare
    # What is left is what the format says in its own words: the kinds, the families and
    # the two keys of a case that are no part of it.
    described = {name for name, definition in bare["$defs"].items() if "description" in definition}
    assert described == set(KINDS) | set(FAMILIES)
    assert [key for key, part in bare["properties"].items() if "description" in part] == [
        "$schema",
        "format_version",
    ]
    assert all(
        "description" not in field
        for name in CLASSES
        if name != "Case"
        for field in bare["$defs"][name]["properties"].values()
    )
    assert schema() == SCHEMA  # and with it again, as it was


def test_the_defaults_of_the_schema_are_those_of_the_classes() -> None:
    for name, cls in CLASSES.items():
        if name == "Case":
            continue
        properties = DEFINITIONS[name]["properties"]
        for field in dataclasses.fields(cls):
            if not field.init:
                continue
            shown = properties[field.name].get("default", dataclasses.MISSING)
            if shown is dataclasses.MISSING:
                continue
            default = field.default
            assert shown == (list(default) if isinstance(default, tuple) else default)
            assert field.name not in DEFINITIONS[name].get("required", [])
        required = [
            field.name
            for field in dataclasses.fields(cls)
            if field.init
            and field.default is dataclasses.MISSING
            and field.default_factory is dataclasses.MISSING
        ]
        assert DEFINITIONS[name].get("required", []) == required


# --------------------------------------------------------------------------- #
# The text of a quantity
# --------------------------------------------------------------------------- #
def pattern_of(kind: str) -> str:
    """The pattern of the text of a quantity of ``kind``."""
    as_number, as_text_, as_mapping = DEFINITIONS[kind]["anyOf"]
    assert as_number == {"type": "number"}
    assert as_mapping["properties"]["unit"] == {"$ref": f"#/$defs/{kind}_unit"}
    assert as_mapping["properties"]["value"] == {"type": "number"}
    assert as_text_["type"] == "string"
    pattern: str = as_text_["pattern"]
    return pattern


def parses(text: str, kind: str) -> bool:
    try:
        parse_quantity(text, kind=kind)
    except InvalidInputError:
        return False
    return True


_PIECES: Final = (
    *("0", "7", "15", ".", "e", "E", "+", "-", "x", "٥", "_", "1", "%"),
    *(" ", "\t", "\n", "\x1f", "\x85", "\u00a0", "\ufeff"),
)


@pytest.mark.parametrize("kind", KINDS)
@given(data=st.data())
@settings(max_examples=60, deadline=None)
def test_the_pattern_of_a_kind_takes_the_text_that_parse_quantity_reads(
    kind: str, data: st.DataObject
) -> None:
    """The same texts are quantities for the schema and for rodlift, whatever they hold."""
    other = sorted({name for names in UNITS_BY_KIND.values() for name in names})
    pieces = (*_PIECES, *UNITS_BY_KIND[kind], *units._spellings(kind), *other)
    text = "".join(data.draw(st.lists(st.sampled_from(pieces), max_size=6)))
    assert bool(re.search(pattern_of(kind), text)) == parses(text, kind), repr(text)


@pytest.mark.parametrize("kind", KINDS)
def test_the_pattern_of_a_kind_takes_each_of_its_units(kind: str) -> None:
    pattern = re.compile(pattern_of(kind))  # which a program of another language reads too
    assert pattern.pattern.startswith("^")
    assert pattern.pattern.endswith("$")
    assert r"\d" not in pattern.pattern  # 0 to 9, for every program that reads it
    for unit in (*UNITS_BY_KIND[kind], *units._spellings(kind)):
        for text in (
            f"2.5 {unit}",
            f"  -2.5e-3\t{unit} ",
            f"+.5 {unit}",
            f"5. {unit}",
            f"7E2 {unit}",
        ):
            assert pattern.search(text), text
            assert parses(text, kind), text
        refused = [unit, f"2.5 {unit} x", f"2,5 {unit}", f"٥ {unit}", f"2.5{unit}2.5"]
        if unit.swapcase() != unit:  # a name is written exactly so: MPa is not mPa
            refused.append(f"2.5 {unit.swapcase()}")
        for text in refused:
            assert not pattern.search(text), text
            assert not parses(text, kind), text
    for text in ("2.5", "", " ", "2.5 furlong", "nan m", "inf m", "1_000 m", "0x10 m"):
        assert not pattern.search(text), text
        assert not parses(text, kind), text


#: What Python reads as white space, what JavaScript alone does, and two that neither does.
_SPACES: Final = (
    *re.findall(r"\s", "".join(map(chr, range(0x3001)))),
    "\ufeff",
    "\u200b",
    "\u180e",
)


def texts_of(kind: str) -> list[str]:
    """Quantities of ``kind`` as text and texts that are none, with each white space."""
    texts = ["", " ", "2.5", "2.5 furlong", "nan m", "inf m", "1_000 m", "0x10 m"]
    for unit in (*UNITS_BY_KIND[kind], *units._spellings(kind)):
        texts += [f"2.5 {unit}", f"-2.5e-3{unit}", unit, f"2,5 {unit}", f"2.5 {unit} x"]
        for space in _SPACES:
            texts += [
                f"{space}7E2 {unit}",
                f"+.5{space}{unit}",
                f"5. {unit}{space}",
                f".5 {unit[:1]}{space}{unit[1:]}",
                f"2{space}5 {unit}",
            ]
    return texts


@pytest.mark.parametrize("kind", KINDS)
def test_the_pattern_of_a_kind_takes_the_white_space_that_parse_quantity_takes(kind: str) -> None:
    pattern = re.compile(pattern_of(kind))
    for text in texts_of(kind):
        assert bool(pattern.search(text)) == parses(text, kind), repr(text)


def test_the_pattern_names_the_white_space_that_ecma_262_has_not() -> None:
    """A JSON Schema writes its patterns for ECMA-262, whose white space is not Python's."""
    every = "".join(map(chr, range(sys.maxunicode + 1)))
    python = set(re.findall(r"\s", every))
    # ECMA-262, "White Space" and "Line Terminators", which are what its \s takes: the
    # tab, the line tabulation, the form feed, the zero width no-break space and the space
    # separators of Unicode; the line feed, the carriage return, U+2028 and U+2029.
    separators = {char for char in every if unicodedata.category(char) == "Zs"}
    ecma = {"\t", "\x0b", "\x0c", "\ufeff", "\n", "\r", "\u2028", "\u2029"} | separators
    assert python - ecma == set("\x1c\x1d\x1e\x1f\x85")
    assert ecma - python == {"\ufeff"}
    assert _data._SPACE_PATTERN == r"[\s\u001c-\u001f\u0085]*"  # those five, by their names
    one = re.compile(_data._SPACE_PATTERN.removesuffix("*"))
    assert set(one.findall(every)) == python
    for kind in KINDS:
        assert pattern_of(kind).count(_data._SPACE_PATTERN) == 3
        assert r"\s" not in pattern_of(kind).replace(_data._SPACE_PATTERN, "")


_IN_JAVASCRIPT: Final = """
const fs = require("fs");
const { patterns, texts } = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const known = (flags) => {
  try { new RegExp("a", flags); return true; } catch (error) { return false; }
};
const taken = {};
for (const flags of ["", "u", "v"].filter(known)) {
  taken[flags] = {};
  for (const [kind, pattern] of Object.entries(patterns)) {
    const expression = new RegExp(pattern, flags);
    taken[flags][kind] = texts[kind].map((text) => expression.test(text));
  }
}
process.stdout.write(JSON.stringify(taken));
"""


def test_the_patterns_take_in_javascript_what_parse_quantity_reads(tmp_path: FilePath) -> None:
    """The patterns are regular expressions of ECMA-262, which Node.js runs."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    texts = {kind: texts_of(kind) for kind in KINDS}
    asked = {"patterns": {kind: pattern_of(kind) for kind in KINDS}, "texts": texts}
    (tmp_path / "asked.json").write_text(json.dumps(asked), encoding="utf-8")
    (tmp_path / "patterns.cjs").write_text(_IN_JAVASCRIPT, encoding="utf-8")
    run = subprocess.run(
        [node, "patterns.cjs", "asked.json"],
        cwd=tmp_path,
        capture_output=True,
        check=False,
        timeout=300,
    )
    assert run.returncode == 0, run.stderr.decode("utf-8", "replace")
    answers: dict[str, dict[str, list[bool]]] = json.loads(run.stdout)
    # Without a flag, with the flag of Unicode and, in an engine that has it, with the flag v.
    assert {"", "u"} <= set(answers) <= {"", "u", "v"}
    for flags, by_kind in answers.items():
        for kind in KINDS:
            for text, taken in zip(texts[kind], by_kind[kind], strict=True):
                if parses(text, kind):  # whatever rodlift reads is valid by the schema
                    assert taken, (flags, kind, text)
                else:  # and no more is, but with the white space of JavaScript alone
                    assert not taken or "\ufeff" in text, (flags, kind, text)


# --------------------------------------------------------------------------- #
# What is written is valid
# --------------------------------------------------------------------------- #
def test_there_is_a_strategy_for_every_class_that_has_a_description() -> None:
    assert set(STRATEGIES) == set(CLASSES)


@pytest.mark.parametrize("name", sorted(STRATEGIES))
@given(data=st.data())
@settings(max_examples=20, deadline=None)
def test_what_an_object_writes_is_valid_by_the_schema(name: str, data: st.DataObject) -> None:
    written = data.draw(STRATEGIES[name]).to_dict()
    assert wrong(name, written) == []
    for family, members in FAMILIES.items():
        if name in members:  # where a family stands, the object says its type
            assert written["type"] == name
            assert wrong(family, written) == []
            without = {key: value for key, value in written.items() if key != "type"}
            assert wrong(family, without)


def test_what_the_objects_at_the_ends_of_their_ranges_write_is_valid() -> None:
    for instance in AT_THE_ENDS:
        assert wrong(type(instance).__name__, instance.to_dict()) == [], instance


# --------------------------------------------------------------------------- #
# The same data in other units
# --------------------------------------------------------------------------- #
def at(data: Any, path: Path) -> Any:
    for part in path:
        data = data[part]
    return data


def put(data: Any, path: Path, value: object) -> None:
    at(data, path[:-1])[path[-1]] = value


#: The two kinds that a measured point of a fluid can hold, one of them in each fluid.
VISCOSITIES: Final = ("viscosity", "kinematic_viscosity")


def quantities(name: str, written: Any) -> dict[Path, str]:
    """Where the numbers of a kind of quantity are in what an object wrote, and their kinds."""
    found, marks = check(SCHEMA, schema_of(name), written)
    assert found == []
    kinds = dict(marks)
    assert len(kinds) == len(marks)
    for path, kind in kinds.items():
        # The schema cannot say which of the two viscosities a measured point holds: the
        # flag of the fluid does.
        if kind == "viscosity" and "viscosity_reference" in path:
            fluid = path[: path.index("viscosity_reference")]
            if at(written, fluid)["viscosity_reference_kinematic"]:
                kinds[path] = "kinematic_viscosity"
    return kinds


def unit_names(kind: str) -> list[str]:
    return [*UNITS_BY_KIND[kind], *units._spellings(kind)]


def between(unit: str, draw: st.DrawFn | Any) -> str:
    """What stands between a number and ``unit``: something, where the unit starts as a number."""
    blanks = ["", " ", "  ", "\t"] if unit[0] not in "0123456789.eE+-" else [" ", "  ", "\t"]
    chosen: str = draw(st.sampled_from(blanks))
    return chosen


@pytest.mark.parametrize("name", sorted(STRATEGIES))
@given(data=st.data())
@settings(max_examples=20, deadline=None)
def test_the_same_data_in_other_units_read_to_what_to_si_gives(
    name: str, data: st.DataObject
) -> None:
    written = data.draw(STRATEGIES[name]).to_dict()
    kinds = quantities(name, written)
    given_ = copy.deepcopy(written)
    expected = copy.deepcopy(written)
    # A list of numbers of one kind that is the value of a field is a column, which may
    # have one unit for all its numbers; a list inside a list is a row, which may not.
    columns = {
        path[:-1]
        for path in kinds
        if isinstance(path[-1], int)
        and isinstance(path[-2], str)
        and all(
            kinds.get((*path[:-1], index)) == kinds[path]
            for index in range(len(at(written, path[:-1])))
        )
    }
    for column in sorted(columns, key=repr):
        if not data.draw(st.booleans()):
            continue
        kind = kinds[(*column, 0)]
        unit = data.draw(st.sampled_from(unit_names(kind)))
        values = [
            float(v) for v in np.atleast_1d(units.from_si(at(written, column), unit, kind=kind))
        ]
        put(given_, column, {"value": values, "unit": unit})
        put(
            expected,
            column,
            [float(v) for v in np.atleast_1d(units.to_si(values, unit, kind=kind))],
        )
        for index in range(len(values)):
            del kinds[(*column, index)]
    for path, kind in sorted(kinds.items(), key=repr):
        form = data.draw(st.sampled_from(("number", "text", "mapping")))
        if form == "number":
            continue
        unit = data.draw(st.sampled_from(unit_names(kind)))
        value = float(units.from_si(at(written, path), unit, kind=kind))
        if form == "text":
            put(given_, path, f"{value!r}{between(unit, data.draw)}{unit}")
        else:
            put(given_, path, {"value": value, "unit": unit})
        put(expected, path, float(units.to_si(value, unit, kind=kind)))
    assert wrong(name, given_) == []
    again = CLASSES[name].from_dict(given_)  # type: ignore[attr-defined]
    assert again.to_dict() == expected


#: A class whose objects have numbers of each kind.
WHERE: Final = {
    "angle": "PipeSection",
    "area": "AirCounterbalance",
    "compressibility": "SimulationOptions",
    "density": "RodString",
    "force": "SurfaceCard",
    "fraction": "BlackOil",
    "gas_oil_ratio": "PVTTable",
    "kinematic_viscosity": "BlackOil",
    "length": "RodSection",
    "liquid_rate": "Rates",
    "pressure": "Separator",
    "pressure_difference": "AirCounterbalance",
    "productivity_index": "LinearIPR",
    "pumping_speed": "PumpingUnit",
    "stress": "Tubing",
    "surface_tension": "FlowState",
    "temperature": "Well",
    "torque": "UnitRating",
    "velocity": "FlowState",
    "viscosity": "BlackOil",
}


def test_every_kind_of_the_schema_is_a_kind_of_a_class_named_here() -> None:
    assert sorted(WHERE) == KINDS


@pytest.mark.parametrize("kind", KINDS)
def test_the_objects_of_the_tests_have_numbers_of_every_kind(kind: str) -> None:
    """The test of the other units writes numbers of every kind that an input class has."""
    name = WHERE[kind]
    found = find(
        STRATEGIES[name],
        lambda instance: kind in quantities(name, instance.to_dict()).values(),
        settings=settings(max_examples=500, deadline=None, database=None),
    )
    assert type(found) is CLASSES[name]


# --------------------------------------------------------------------------- #
# Data of a wrong form
# --------------------------------------------------------------------------- #
def required_of(name: str) -> list[str]:
    if name == "Case":
        return ["format_version"]
    required: list[str] = DEFINITIONS[name].get("required", [])
    return required


def a_unit_of_another_kind(kind: str, path: Path, data: st.DataObject) -> str:
    """A unit that neither the schema nor the reader takes for the number at ``path``."""
    own = set(unit_names(kind))
    if "viscosity_reference" in path and kind in VISCOSITIES:
        # The schema takes the units of both, and the reader those of the fluid's flag:
        # test_the_unit_of_the_other_viscosity_is_refused_by_the_reader_alone.
        own.update(*(unit_names(each) for each in VISCOSITIES))
    others = sorted({name for names in UNITS_BY_KIND.values() for name in names} - own)
    chosen: str = data.draw(st.sampled_from(others))
    return chosen


@pytest.mark.parametrize("name", sorted(STRATEGIES))
@given(data=st.data())
@settings(max_examples=20, deadline=None)
def test_data_of_a_wrong_form_are_refused_by_the_schema_and_by_the_reader(
    name: str, data: st.DataObject
) -> None:
    written = data.draw(STRATEGIES[name]).to_dict()
    kinds = quantities(name, written)
    broken = copy.deepcopy(written)
    ways = ["a key that is no field", "a type that is none"]
    if required_of(name):
        ways.append("a field left out")
    if kinds:
        ways += [
            "a number as text",
            "a flag for a number",
            "a unit of another kind",
            "a unit of another kind, as text",
            "a value without its unit",
            "a unit without its value",
            "a value that is text",
            "a value with its unit and more",
            "a unit with a space",
        ]
    way = data.draw(st.sampled_from(ways))
    if way == "a key that is no field":
        broken["not_a_field"] = 1.0
    elif way == "a type that is none":
        broken["type"] = "NotAClass"
    elif way == "a field left out":
        del broken[data.draw(st.sampled_from(required_of(name)))]
    else:
        path = data.draw(st.sampled_from(sorted(kinds, key=repr)))
        kind = kinds[path]
        value = at(written, path)
        unit = UNITS_BY_KIND[kind][0]
        other = a_unit_of_another_kind(kind, path, data)
        replacements: dict[str, object] = {
            "a number as text": repr(value),
            "a flag for a number": True,
            "a unit of another kind": {"value": value, "unit": other},
            "a unit of another kind, as text": f"{value!r} {other}",
            "a value without its unit": {"value": value},
            "a unit without its value": {"unit": unit},
            "a value that is text": {"value": repr(value), "unit": unit},
            "a value with its unit and more": {"value": value, "unit": unit, "more": 1},
            "a unit with a space": {"value": value, "unit": f" {unit}"},
        }
        put(broken, path, replacements[way])
    assert wrong(name, broken), way
    assert not reads(name, broken), way


@pytest.mark.parametrize("kinematic", [False, True])
def test_the_unit_of_the_other_viscosity_is_refused_by_the_reader_alone(kinematic: bool) -> None:
    """Which of the two viscosities a measured point holds is said by the flag of the fluid,
    beside the points, and the schema of the points cannot read it (#451)."""
    own = "kinematic_viscosity" if kinematic else "viscosity"
    points = ((310.0, 2.0e-5), (370.0, 5.0e-6)) if kinematic else ((310.0, 2.0e-2), (370.0, 5.0e-3))
    written = BlackOil(
        api=30.0,
        gas_sg=0.7,
        gor=60.0,
        correlations=Correlations(dead_oil_viscosity="astm_d341"),
        viscosity_reference=points,
        viscosity_reference_kinematic=kinematic,
    ).to_dict()
    path = ("viscosity_reference", 0, 1)
    assert quantities("BlackOil", written)[path] == own
    for unit in sorted({name for kind in UNITS_BY_KIND for name in unit_names(kind)}):
        kind = next((each for each in VISCOSITIES if unit in unit_names(each)), None)
        value = float(units.from_si(at(written, path), unit, kind=kind)) if kind else 1.0
        for given_ in ({"value": value, "unit": unit}, f"{value!r} {unit}"):
            fluid = copy.deepcopy(written)
            put(fluid, path, given_)
            assert (wrong("BlackOil", fluid) == []) is (kind in VISCOSITIES), given_
            assert reads("BlackOil", fluid) is (kind == own), given_


# --------------------------------------------------------------------------- #
# The forms of an object: its class, a class method, a member of a family
# --------------------------------------------------------------------------- #
_PIPE: Final = {"type": "Pipe.vertical_well", "depth": 1500.0, "diameter": "2.441 in"}
_TEST: Final = {"reservoir_pressure": "9 MPa", "rate": "20 m3/d", "pressure": "5 MPa"}
#: Data for each class method that data can name: the place that takes them, and the data.
BY_CLASS_METHOD: Final[dict[str, tuple[str, dict[str, Any]]]] = {
    "Pipe.vertical_well": ("Pipe", _PIPE),
    "Pipe.straight": (
        "Pipe",
        {"type": "Pipe.straight", "length": "1200 ft", "inclination": "90 deg", "diameter": 0.062},
    ),
    "Rates.from_liquid": (
        "Rates",
        {"type": "Rates.from_liquid", "liquid_rate": "20 m3/d", "water_cut": "40 %"},
    ),
    "TemperatureProfile.for_pipe": (
        "TemperatureProfile",
        {
            "type": "TemperatureProfile.for_pipe",
            "pipe": _PIPE,
            "inlet_temperature": "70 degC",
            "outlet_temperature": "25 degC",
            "relaxation_distance": {"value": [3000.0], "unit": "ft"},
        },
    ),
    "LinearIPR.from_test": ("InflowPerformance", {"type": "LinearIPR.from_test", **_TEST}),
    "VogelIPR.from_test": (
        "InflowPerformance",
        {"type": "VogelIPR.from_test", **_TEST, "flow_efficiency": 0.9},
    ),
    "FetkovichIPR.from_test": (
        "InflowPerformance",
        {"type": "FetkovichIPR.from_test", **_TEST, "exponent": 0.8},
    ),
    "FetkovichIPR.from_tests": (
        "InflowPerformance",
        {
            "type": "FetkovichIPR.from_tests",
            "reservoir_pressure": "9 MPa",
            "rates": {"value": [10.0, 20.0, 26.0], "unit": "m3/d"},
            "pressures": ["7.5 MPa", 5.0e6, {"value": 25.0, "unit": "bar"}],
        },
    ),
    "WigginsIPR.from_test": (
        "InflowPerformance",
        {
            "type": "WigginsIPR.from_test",
            "reservoir_pressure": "9 MPa",
            "oil_rate": "12 m3/d",
            "water_rate": "8 m3/d",
            "pressure": "5 MPa",
        },
    ),
    "CompositeIPR.from_test": (
        "InflowPerformance",
        {"type": "CompositeIPR.from_test", **_TEST, "bubble_point": "6 MPa", "water_cut": 0.4},
    ),
    "SurfaceMotion.harmonic": (
        "PolishedRodMotion",
        {"type": "SurfaceMotion.harmonic", "stroke_length": "100 in", "strokes_per_minute": 8},
    ),
}


def test_every_class_method_that_data_can_name_has_an_example_here() -> None:
    assert set(BY_CLASS_METHOD) == set(_data._METHOD_KINDS)


@pytest.mark.parametrize("method", sorted(BY_CLASS_METHOD))
def test_the_arguments_of_a_class_method_are_valid_and_are_read(method: str) -> None:
    place, data = BY_CLASS_METHOD[method]
    owner = method.partition(".")[0]
    assert wrong(place, data) == []
    assert wrong(owner, data) == []
    built = _data.read(tuple(CLASSES[name] for name in FAMILIES.get(place, (place,))), data)
    assert type(built).__name__ == owner
    assert CLASSES[owner].from_dict(data) == built  # type: ignore[attr-defined]
    # Its own data are those of the class: no class method is written.
    assert built.to_dict().get("type", owner) == owner
    assert wrong(place, built.to_dict()) == []
    # Without its type the arguments are read as fields, which they are not.
    without = {key: value for key, value in data.items() if key != "type"}
    assert wrong(place, without)
    with pytest.raises(InvalidInputError):
        _data.read(tuple(CLASSES[name] for name in FAMILIES.get(place, (place,))), without)
    # An argument that the class method does not have is refused by both.
    more = {**data, "not_an_argument": 1.0}
    assert wrong(place, more)
    with pytest.raises(
        InvalidInputError, match=f"{re.escape(method)} has no argument 'not_an_argument'"
    ):
        CLASSES[owner].from_dict(more)  # type: ignore[attr-defined]


@pytest.mark.parametrize("family", sorted(FAMILIES))
@given(data=st.data())
@settings(max_examples=30, deadline=None)
def test_in_a_family_the_type_says_which_class(family: str, data: st.DataObject) -> None:
    members = tuple(CLASSES[name] for name in FAMILIES[family])
    name = data.draw(st.sampled_from(FAMILIES[family]))
    written = data.draw(STRATEGIES[name]).to_dict()
    assert _data.read(members, written) == CLASSES[name].from_dict(written)  # type: ignore[attr-defined]
    without = {key: value for key, value in written.items() if key != "type"}
    assert CLASSES[name].from_dict(without).to_dict() == written  # type: ignore[attr-defined]
    assert wrong(name, without) == []
    # Where any class of the family may stand, the data say which.
    assert wrong(family, without)
    with pytest.raises(
        InvalidInputError, match=r"^type: is missing: it says what the fields describe"
    ):
        _data.read(members, without)
    other = next(member for member in FAMILIES[family] if member != name)
    renamed = {**written, "type": other}
    assert wrong(family, renamed)
    with pytest.raises(InvalidInputError):
        _data.read(members, renamed)
    # A class is not read where another class is expected, whatever its type says.
    assert wrong(other, written)
    with pytest.raises(InvalidInputError, match=f"^type: must be one of {other}"):
        CLASSES[other].from_dict(written)  # type: ignore[attr-defined]


@given(data=st.data())
@example(data=None)
@settings(max_examples=25, deadline=None)
def test_a_case_is_valid_with_any_of_its_parts(data: st.DataObject | None) -> None:
    case = Case() if data is None else data.draw(STRATEGIES["Case"])
    written = case.to_dict()
    assert wrong("Case", written) == []
    assert wrong("Case", {**written, "$schema": "https://example.org/case.schema.json"}) == []
    assert reads("Case", {**written, "$schema": "https://example.org/case.schema.json"})
    refused: tuple[dict[str, Any], ...] = (
        {"$schema": 1},
        {"format_version": 2},
        {"format_version": "1"},
        {"format_version": True},
        {"wells": {}},
    )
    for more in refused:
        assert wrong("Case", {**written, **more}), more
        assert not reads("Case", {**written, **more}), more
    without = {key: value for key, value in written.items() if key != "format_version"}
    assert wrong("Case", without)
    assert not reads("Case", without)
    if "rod_pump" in written:
        assert "fluid" not in written["rod_pump"]
        both = copy.deepcopy(written)
        both["rod_pump"]["fluid"] = written["fluid"]
        assert wrong("Case", both)
        assert not reads("Case", both)
    assert wrong("Case", {**written, "format_version": 1.0}) == []  # the integer 1, to JSON
    assert reads("Case", {**written, "format_version": 1.0})
