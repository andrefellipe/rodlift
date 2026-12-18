"""A check of data against a JSON Schema, for the keywords that the schema of a case uses.

rodlift depends on no program that validates a JSON Schema, and its tests add none: the
schema of :func:`rodlift.case.schema` is written with a few keywords of the draft 2020-12,
and this module has the meaning of each of them. :data:`KEYWORDS` lists them;
``tests/test_case_schema.py`` holds the schema to the list, so that a keyword that this
module does not know cannot enter the schema unchecked.

:func:`check` also says where the plain numbers of each kind of quantity are, which the
tests use to write the same data in other units, and :func:`bare_booleans` finds where a
schema is written ``true`` or ``false`` in a place where a client expects an object.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from typing import Any, Final, TypeAlias

from rodlift.units import UNITS_BY_KIND

__all__ = [
    "ANNOTATIONS",
    "BOOLEAN_VALUED",
    "KEYWORDS",
    "Path",
    "bare_booleans",
    "check",
    "keywords",
    "subschemas",
]

Path: TypeAlias = tuple[str | int, ...]
"""Where a value is in the data: the keys and the positions that lead to it."""
_Found: TypeAlias = tuple[list[str], list[tuple[Path, str]]]

#: The keywords that say nothing about whether the data are valid.
ANNOTATIONS: Final = frozenset({"$schema", "$defs", "title", "description", "default"})
#: The keywords whose meaning :func:`check` has.
KEYWORDS: Final = frozenset(
    {
        "$ref",
        "type",
        "const",
        "enum",
        "pattern",
        "anyOf",
        "oneOf",
        "properties",
        "required",
        "additionalProperties",
        "items",
        "prefixItems",
        "minItems",
        "maxItems",
    }
)


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


_TYPES: Final[dict[str, Callable[[Any], bool]]] = {
    "object": lambda value: isinstance(value, dict),
    "array": lambda value: isinstance(value, list),
    "string": lambda value: isinstance(value, str),
    "boolean": lambda value: isinstance(value, bool),
    "null": lambda value: value is None,
    "number": _is_number,
    # A number without a fractional part is an integer, however it is written.
    "integer": lambda value: _is_number(value) and float(value).is_integer(),
}


def _same(one: object, other: object) -> bool:
    """Equality as JSON has it: true is not 1, and 1 is 1.0."""
    if isinstance(one, bool) or isinstance(other, bool):
        return isinstance(one, bool) and isinstance(other, bool) and one == other
    if _is_number(one) and _is_number(other):
        return one == other
    if isinstance(one, list) and isinstance(other, list):
        return len(one) == len(other) and all(map(_same, one, other))
    if isinstance(one, dict) and isinstance(other, dict):
        return one.keys() == other.keys() and all(_same(one[key], other[key]) for key in one)
    return type(one) is type(other) and one == other


def subschemas(schema: object) -> Iterator[dict[str, Any]]:
    """``schema`` and every schema inside it."""
    if not isinstance(schema, dict):
        return  # true or false, which are schemas without keywords
    yield schema
    for keyword in ("properties", "$defs"):
        for inner in schema.get(keyword, {}).values():
            yield from subschemas(inner)
    for keyword in ("anyOf", "oneOf", "prefixItems"):
        for inner in schema.get(keyword, []):
            yield from subschemas(inner)
    for keyword in ("items", "additionalProperties"):
        yield from subschemas(schema.get(keyword))


def keywords(schema: object) -> set[str]:
    """Every keyword that ``schema`` uses, at any depth."""
    return {keyword for inner in subschemas(schema) for keyword in inner}


#: The keywords after which a client takes ``true`` or ``false`` for a schema.
BOOLEAN_VALUED: Final = frozenset(
    {"additionalProperties", "unevaluatedProperties", "additionalItems", "unevaluatedItems"}
)
# The keywords whose value is a schema, a list of schemas or a map of them, as the
# Inspector of the Model Context Protocol walks them (version 2.19.0).
_ONE_SCHEMA: Final = (
    "items",
    "contains",
    "not",
    "propertyNames",
    "if",
    "then",
    "else",
    *sorted(BOOLEAN_VALUED),
    "contentSchema",
)
_LIST_OF_SCHEMAS: Final = ("allOf", "anyOf", "oneOf", "prefixItems")
_MAP_OF_SCHEMAS: Final = (
    "properties",
    "patternProperties",
    "dependentSchemas",
    "dependencies",
    "$defs",
    "definitions",
)


def bare_booleans(schema: object, path: str = "", keyword: str | None = None) -> list[str]:
    """Where ``schema`` has ``true`` or ``false`` for a schema, and a client expects an object.

    Both are schemas in JSON Schema. The Inspector of the Model Context Protocol, with
    ``--strict``, takes them after the keywords of :data:`BOOLEAN_VALUED` alone, and counts
    one in any other place, the whole schema included, as an error: a client that expects
    an object there refuses the schema. Each place is written as the path of keys and
    positions that leads to it, ``"."`` for the whole schema.
    """
    if isinstance(schema, bool):
        return [] if keyword in BOOLEAN_VALUED else [path or "."]
    if not isinstance(schema, dict):
        return []
    found: list[str] = []
    for key in _MAP_OF_SCHEMAS:
        inner = schema.get(key)
        if isinstance(inner, dict):
            for name, one in inner.items():
                found += bare_booleans(one, f"{path}/{key}/{name}", key)
    for key in _LIST_OF_SCHEMAS:
        inner = schema.get(key)
        if isinstance(inner, list):
            for index, one in enumerate(inner):
                found += bare_booleans(one, f"{path}/{key}/{index}", key)
    for key in _ONE_SCHEMA:
        if key not in schema:
            continue
        inner = schema[key]
        if key == "items" and isinstance(inner, list):  # the form of the drafts before 2020-12
            for index, one in enumerate(inner):
                found += bare_booleans(one, f"{path}/{key}/{index}", key)
        else:
            found += bare_booleans(inner, f"{path}/{key}", key)
    return found


def check(root: dict[str, Any], schema: object, value: object, path: Path = ()) -> _Found:
    """What is wrong with ``value`` by ``schema``, and where its numbers of each kind are.

    ``root`` is the whole schema, which ``$ref`` reads its definitions from. The first of
    the two lists is empty for a valid value: each entry names a place and what the
    schema asks there. The second has, for valid data, the place of every plain number
    that the schema reads as a quantity, with its kind.
    """
    if schema is True:
        return [], []
    if schema is False:
        return [f"{_place(path)}: nothing may be here"], []
    assert isinstance(schema, dict), schema
    unknown = set(schema) - KEYWORDS - ANNOTATIONS
    assert not unknown, f"this check does not know the keywords {sorted(unknown)}"
    wrong: list[str] = []
    marks: list[tuple[Path, str]] = []
    for keyword, argument in schema.items():
        if keyword in ANNOTATIONS:
            continue
        found, numbers = _CHECKS[keyword](root, schema, argument, value, path)
        wrong += found
        marks += numbers
    return wrong, ([] if wrong else marks)


def _place(path: Path) -> str:
    return "".join(f"[{part}]" if isinstance(part, int) else f".{part}" for part in path) or "."


def _ref(root: Any, _: Any, argument: str, value: object, path: Path) -> _Found:
    start = "#/$defs/"
    assert argument.startswith(start), argument
    name = argument.removeprefix(start)
    wrong, marks = check(root, root["$defs"][name], value, path)
    if not wrong and name in UNITS_BY_KIND and _is_number(value):
        marks = [*marks, (path, name)]
    return wrong, marks


def _type(_: Any, __: Any, argument: str, value: object, path: Path) -> _Found:
    return ([] if _TYPES[argument](value) else [f"{_place(path)}: must be of type {argument}"]), []


def _const(_: Any, __: Any, argument: object, value: object, path: Path) -> _Found:
    return ([] if _same(argument, value) else [f"{_place(path)}: must be {argument!r}"]), []


def _enum(_: Any, __: Any, argument: list[Any], value: object, path: Path) -> _Found:
    known = any(_same(one, value) for one in argument)
    return ([] if known else [f"{_place(path)}: must be one of {argument!r}"]), []


def _pattern(_: Any, __: Any, argument: str, value: object, path: Path) -> _Found:
    if not isinstance(value, str) or re.search(argument, value):
        return [], []
    return [f"{_place(path)}: must match {argument}"], []


def _any_of(root: Any, _: Any, argument: list[Any], value: object, path: Path) -> _Found:
    for inner in argument:
        wrong, marks = check(root, inner, value, path)
        if not wrong:
            return [], marks
    return [f"{_place(path)}: must be valid by one of {len(argument)} schemas"], []


def _one_of(root: Any, _: Any, argument: list[Any], value: object, path: Path) -> _Found:
    found = (check(root, inner, value, path) for inner in argument)
    valid = [marks for wrong, marks in found if not wrong]
    if len(valid) != 1:
        count = f"must be valid by one schema of {len(argument)}, is by {len(valid)}"
        return [f"{_place(path)}: {count}"], []
    return [], valid[0]


def _properties(root: Any, _: Any, argument: dict[str, Any], value: object, path: Path) -> _Found:
    wrong: list[str] = []
    marks: list[tuple[Path, str]] = []
    if isinstance(value, dict):
        for name, inner in argument.items():
            if name in value:
                found, numbers = check(root, inner, value[name], (*path, name))
                wrong += found
                marks += numbers
    return wrong, marks


def _required(_: Any, __: Any, argument: list[str], value: object, path: Path) -> _Found:
    if not isinstance(value, dict):
        return [], []
    return [f"{_place(path)}: must have {name!r}" for name in argument if name not in value], []


def _additional(root: Any, schema: Any, argument: object, value: object, path: Path) -> _Found:
    wrong: list[str] = []
    marks: list[tuple[Path, str]] = []
    if isinstance(value, dict):
        for name in value:
            if name not in schema.get("properties", {}):
                found, numbers = check(root, argument, value[name], (*path, name))
                wrong += found
                marks += numbers
    return wrong, marks


def _items(root: Any, schema: Any, argument: object, value: object, path: Path) -> _Found:
    wrong: list[str] = []
    marks: list[tuple[Path, str]] = []
    if isinstance(value, list):
        for index in range(len(schema.get("prefixItems", [])), len(value)):
            found, numbers = check(root, argument, value[index], (*path, index))
            wrong += found
            marks += numbers
    return wrong, marks


def _prefix_items(root: Any, _: Any, argument: list[Any], value: object, path: Path) -> _Found:
    wrong: list[str] = []
    marks: list[tuple[Path, str]] = []
    if isinstance(value, list):
        for index, (inner, one) in enumerate(zip(argument, value, strict=False)):
            found, numbers = check(root, inner, one, (*path, index))
            wrong += found
            marks += numbers
    return wrong, marks


def _min_items(_: Any, __: Any, argument: int, value: object, path: Path) -> _Found:
    short = isinstance(value, list) and len(value) < argument
    return ([f"{_place(path)}: must have at least {argument} items"] if short else []), []


def _max_items(_: Any, __: Any, argument: int, value: object, path: Path) -> _Found:
    long = isinstance(value, list) and len(value) > argument
    return ([f"{_place(path)}: must have at most {argument} items"] if long else []), []


_CHECKS: Final[dict[str, Callable[[Any, Any, Any, object, Path], _Found]]] = {
    "$ref": _ref,
    "type": _type,
    "const": _const,
    "enum": _enum,
    "pattern": _pattern,
    "anyOf": _any_of,
    "oneOf": _one_of,
    "properties": _properties,
    "required": _required,
    "additionalProperties": _additional,
    "items": _items,
    "prefixItems": _prefix_items,
    "minItems": _min_items,
    "maxItems": _max_items,
}
assert set(_CHECKS) == KEYWORDS
