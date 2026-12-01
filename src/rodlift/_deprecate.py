"""Deprecated argument names and positional arguments (removed at 1.0)."""

from __future__ import annotations

import functools
import warnings
from collections.abc import Callable
from typing import Any, ParamSpec, TypeVar

P = ParamSpec("P")
R = TypeVar("R")

REMOVAL = "1.0"


def _warn(message: str, stacklevel: int) -> None:
    warnings.warn(
        f"{message}; the old form will be removed in rodlift {REMOVAL}",
        DeprecationWarning,
        stacklevel=stacklevel,
    )


def renamed_arguments(**renames: str) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Accept the old keyword names ``old=new`` with a :class:`DeprecationWarning`."""

    def decorate(func: Callable[P, R]) -> Callable[P, R]:
        name = func.__qualname__.replace(".__init__", "")

        @functools.wraps(func)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            for old, new in renames.items():
                if old in kwargs:
                    if new in kwargs:
                        msg = f"{name}() got both {old!r} (deprecated) and {new!r}"
                        raise TypeError(msg)
                    _warn(f"{name}(): {old!r} is renamed {new!r}", 3)
                    kwargs[new] = kwargs.pop(old)
            return func(*args, **kwargs)

        return wrapper

    return decorate


def keyword_only_after(count: int, *names: str) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Accept, with a warning, the arguments ``names`` passed positionally after ``count``."""

    def decorate(func: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> R:
            if len(args) > count:
                extra = args[count:]
                if len(extra) > len(names):
                    msg = f"{func.__qualname__}() takes {count + len(names)} arguments"
                    raise TypeError(msg)
                _warn(
                    f"{func.__qualname__}(): pass {', '.join(names[: len(extra)])} by keyword",
                    3,
                )
                kwargs.update(zip(names, extra, strict=False))
                args = args[:count]
            return func(*args, **kwargs)

        return wrapper

    return decorate


def renamed_attribute(cls: type, old: str, new: str) -> None:
    """Add a read-only property ``old`` that returns ``new`` with a warning."""

    def getter(self: Any) -> Any:
        _warn(f"{cls.__name__}.{old} is renamed {new}", 3)
        return getattr(self, new)

    setattr(cls, old, property(getter, doc=f"Deprecated alias of :attr:`{new}`."))
