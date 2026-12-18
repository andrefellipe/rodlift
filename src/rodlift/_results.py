"""What the result objects of rodlift share: a short text, read-only arrays, plain data.

A result class is a frozen dataclass made with ``repr=False`` that inherits from
:class:`Result`. One that holds arrays calls :func:`read_only` in its ``__post_init__``.
"""

from __future__ import annotations

import dataclasses
import enum
import math
from collections.abc import Mapping
from typing import Any, Final, TypeVar

import numpy as np

from rodlift._data import Input

__all__ = ["Result", "frozen", "read_only"]

T = TypeVar("T")
R = TypeVar("R", bound="Result")

# A sequence longer than this is told by its length in the text of a result.
_SHOWN_WHOLE: Final = 6


def _brief(value: object) -> str:
    """One field of a result in a few characters."""
    if isinstance(value, np.ndarray):
        if value.size == 0:
            return "<0 values>"
        if value.dtype.kind != "f":
            return f"<{value.size} values>"
        finite = value[np.isfinite(value)]
        if finite.size == 0:
            return f"<{value.size} values, none finite>"
        return f"<{value.size} values from {finite.min():.6g} to {finite.max():.6g}>"
    if isinstance(value, tuple) and len(value) > _SHOWN_WHOLE:
        return f"<{len(value)} items>"
    return repr(value)


def _fields(value: Any) -> Any:
    """A dataclass as plain data: an input as it writes itself, another field by field."""
    if isinstance(value, Input):
        try:
            return value.to_dict()
        except (TypeError, ValueError):
            pass  # it holds what has no description as data: a motion of the user's, a NaN
    return {f.name: _plain(getattr(value, f.name)) for f in dataclasses.fields(value)}


def _plain(value: object) -> Any:
    """``value`` as what JSON has: dict, list, str, int, float, bool and None."""
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, bool | np.bool_):
        return bool(value)
    if isinstance(value, enum.Enum):
        return _plain(value.value)
    if isinstance(value, int | np.integer):
        return int(value)
    if isinstance(value, float | np.floating):
        return float(value) if math.isfinite(value) else None
    if isinstance(value, np.ndarray):
        return [_plain(item) for item in value.tolist()]
    if isinstance(value, type):
        return value.__name__
    if isinstance(value, Result):
        return value.to_dict()
    if dataclasses.is_dataclass(value):
        return _fields(value)
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, tuple) and hasattr(value, "_asdict"):  # a named tuple
        return {key: _plain(item) for key, item in value._asdict().items()}
    if isinstance(value, tuple | list):
        return [_plain(item) for item in value]
    return repr(value)  # an object of the user's, a motion for example


class Result:
    """Base of the result classes: a short text and plain data."""

    __slots__ = ()

    def __repr__(self) -> str:
        """The scalars in full; an array by its length and range, a long tuple by its length."""
        fields = dataclasses.fields(self)  # type: ignore[arg-type]
        shown = ", ".join(f"{f.name}={_brief(getattr(self, f.name))}" for f in fields if f.repr)
        return f"{type(self).__name__}({shown})"

    def to_dict(self) -> dict[str, Any]:
        """Every field as plain data, ready for ``json.dumps``. SI units, as the fields.

        Returns
        -------
        dict
            One entry for each field, by its name. An array or a tuple is a list; a
            flow regime or pattern is its name in lower case (``"slug"``); a result
            inside this one is a dict of its own fields, and an input object (a rod
            string, a pumping unit) is what its own ``to_dict()`` gives; a number that
            is NaN or infinite is ``None``, since JSON has neither. An object of your
            own that is not a dataclass (a motion, for example) is the text of its
            ``repr``.
        """
        fields = dataclasses.fields(self)  # type: ignore[arg-type]
        return {f.name: _plain(getattr(self, f.name)) for f in fields}

    def __reduce__(self) -> tuple[Any, ...]:
        """Copy and pickle through the constructor, so that the arrays stay read-only."""
        fields = dataclasses.fields(self)  # type: ignore[arg-type]
        return _rebuild, (type(self), {f.name: getattr(self, f.name) for f in fields})


def _rebuild(cls: type[R], fields: dict[str, Any]) -> R:
    """A result from its fields, with read-only arrays (what a pickle calls)."""
    return cls(**{name: frozen(value) for name, value in fields.items()})


def read_only(result: object) -> None:
    """Make the arrays of a frozen result read-only (for its ``__post_init__``).

    Each array is replaced with a read-only view, so that an array given by the caller
    stays writable in the caller's hands.
    """
    for f in dataclasses.fields(result):  # type: ignore[arg-type]
        value = getattr(result, f.name)
        if isinstance(value, np.ndarray) and value.flags.writeable:
            object.__setattr__(result, f.name, frozen(value))


def frozen(value: T) -> T:
    """A read-only view of an array; anything else as it is."""
    if isinstance(value, np.ndarray) and value.flags.writeable:
        view = value.view()
        view.flags.writeable = False
        return view
    return value
