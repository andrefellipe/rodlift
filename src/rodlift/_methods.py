"""Method-name resolution shared by the public functions (internal)."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, TypeVar, cast, get_args

from rodlift._echo import short
from rodlift.exceptions import InvalidInputError

_M = TypeVar("_M", bound=str)


def valid_names(options: Any) -> tuple[str, ...]:
    """Names allowed by a ``Literal`` alias (or any iterable of names)."""
    args = get_args(options)
    return tuple(args) if args else tuple(cast("Iterable[str]", options))


def resolve(kind: str, method: _M, options: Any) -> _M:
    """Canonical method name.

    An unknown name raises :class:`~rodlift.exceptions.InvalidInputError` listing the
    valid ones.
    """
    valid = valid_names(options)
    name: str = method
    if name not in valid:
        msg = f"unknown {kind} method {short(name)}; valid: {', '.join(valid)}"
        raise InvalidInputError(msg)
    return method
