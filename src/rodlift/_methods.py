"""Method-name resolution shared by the public functions (internal)."""

from __future__ import annotations

import warnings
from collections.abc import Iterable
from typing import Any, Final, TypeVar, cast, get_args

from rodlift.exceptions import InvalidInputError

_M = TypeVar("_M", bound=str)

ALIASES: Final[dict[str, str]] = {
    "vasquez_beggs": "vazquez_beggs",  # the authors' name is Vazquez
    "guzov_litvinov": "guzhov_litvinov",  # one transliteration for both Guzhov methods
}
"""Deprecated method names and their replacements."""


def valid_names(options: Any) -> tuple[str, ...]:
    """Names allowed by a ``Literal`` alias (or any iterable of names)."""
    args = get_args(options)
    return tuple(args) if args else tuple(cast("Iterable[str]", options))


def resolve(kind: str, method: _M, options: Any, *, stacklevel: int = 3) -> _M:
    """Canonical method name.

    A deprecated spelling (see :data:`ALIASES`) is replaced with a
    :class:`DeprecationWarning`; an unknown name raises
    :class:`~rodlift.exceptions.InvalidInputError` listing the valid ones.
    """
    valid = valid_names(options)
    name: str = method
    if name in ALIASES and ALIASES[name] in valid:
        warnings.warn(
            f"{kind} method {name!r} is deprecated; use {ALIASES[name]!r}",
            DeprecationWarning,
            stacklevel=stacklevel,
        )
        return cast("_M", ALIASES[name])
    if name not in valid:
        msg = f"unknown {kind} method {name!r}; valid: {', '.join(valid)}"
        raise InvalidInputError(msg)
    return method
