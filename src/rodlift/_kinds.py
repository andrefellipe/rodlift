"""The kind of quantity of a field, declared with the field (internal).

A field of an input or of a result class that holds a number, or numbers, says what kind
of quantity they are, in the metadata of the dataclass field::

    length: float = field(metadata=of_kind("length"))
    weight_factor: float = field(default=1.0868, metadata=of_kind(None))

The kind is a key of :data:`rodlift.units.UNITS_BY_KIND`, whose first unit is the unit of
the field, or ``None`` for a number without a unit: a ratio, a factor, a count, a value
on a scale of its own such as °API. From this one declaration come the units in which a
value may be given when the object is read from plain data, and the JSON Schema of the
format (``rodlift._data``). ``tests/test_kinds.py`` holds that every number of a public
input or result class has one.

A field that holds rows of numbers of several kinds names one kind for each column, and
a field whose kind depends on a flag of the same object says so::

    sections: ... = field(default=None, metadata=of_kind("length", "length"))
    viscosity_reference: ... = field(
        default=None,
        metadata=of_kind(
            "temperature",
            "viscosity",
            when=("viscosity_reference_kinematic", ("temperature", "kinematic_viscosity")),
        ),
    )

A field that takes a limited number of values says how many, which the class checks and
the schema repeats::

    position: tuple[float, ...] = field(metadata=of_kind("length", count=(8, 25_000)))

A named tuple has no metadata for its fields: :func:`declare` says their kinds after the
class.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any, Final, TypeAlias

from rodlift.units import UNITS_BY_KIND

__all__ = ["Kind", "count_of", "declare", "declared", "kind_of", "kinds_of", "of_kind", "switch_of"]

Kind: TypeAlias = str | tuple[str | None, ...] | None
"""One kind for every number of a field, or one for each column of its rows."""

_KIND: Final = "kind"
_WHEN: Final = "kind_when"
_COUNT: Final = "count"
_DECLARED: Final[dict[type, Mapping[str, Kind]]] = {}
"""The kinds of the fields of the named tuples, which have no metadata to hold them."""


def _checked(names: tuple[str | None, ...]) -> Kind:
    if not names:
        msg = "of_kind() takes the kind of the field, or None for a number without a unit"
        raise TypeError(msg)
    for name in names:
        if name is not None and name not in UNITS_BY_KIND:
            msg = f"{name!r} is not a kind of rodlift.units.UNITS_BY_KIND"
            raise ValueError(msg)
    return names[0] if len(names) == 1 else names


def of_kind(
    *names: str | None,
    when: tuple[str, tuple[str | None, ...]] | None = None,
    count: tuple[int, int] | None = None,
) -> Mapping[str, Any]:
    """The metadata of a field whose numbers are of the kind ``names``.

    One name for a field of numbers of one kind, and one for each column of a field of
    rows. ``when`` is ``(flag, names)``: the kinds of the field in an object whose field
    ``flag`` is true. ``count`` is the fewest and the most values that the field takes.
    """
    metadata: dict[str, Any] = {_KIND: _checked(names)}
    if when is not None:
        flag, other = when
        metadata[_WHEN] = (flag, _checked(other))
    if count is not None:
        metadata[_COUNT] = count
    return MappingProxyType(metadata)


def declare(cls: type, **kinds: str | None) -> None:
    """Say the kind of each field of the named tuple ``cls``, by its name."""
    names = getattr(cls, "_fields", ())
    if set(kinds) != set(names):
        msg = f"{cls.__name__} has the fields {', '.join(names)}, got {', '.join(kinds)}"
        raise TypeError(msg)
    _DECLARED[cls] = MappingProxyType({name: _checked((kind,)) for name, kind in kinds.items()})


def kinds_of(cls: type) -> Mapping[str, Kind] | None:
    """The kinds declared for the fields of a named tuple: ``None`` if none were."""
    return _DECLARED.get(cls)


def declared(field: dataclasses.Field[Any]) -> bool:
    """Whether the field says what kind of quantity it holds."""
    return _KIND in field.metadata


def kind_of(field: dataclasses.Field[Any]) -> Kind:
    """The kind that the field declares: ``None`` for one that declares none."""
    kind: Kind = field.metadata.get(_KIND)
    return kind


def switch_of(field: dataclasses.Field[Any]) -> tuple[str, Kind] | None:
    """The flag that changes the kind of the field and the kind with it, if there is one."""
    switch: tuple[str, Kind] | None = field.metadata.get(_WHEN)
    return switch


def count_of(field: dataclasses.Field[Any]) -> tuple[int, int] | None:
    """The fewest and the most values that the field takes, if it says so."""
    count: tuple[int, int] | None = field.metadata.get(_COUNT)
    return count
