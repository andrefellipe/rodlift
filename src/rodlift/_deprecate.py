"""Deprecations: old names and old forms that keep working, with one warning for all.

Every helper takes the release that deprecated the old form (``since``) and the release
that removes it (``removal``), and every warning has the same text::

    <the old form> is deprecated since rodlift <since> and will be removed in rodlift
    <removal>: <what to write instead>

A warning points at the first line outside the package, whatever the number of calls
inside it, so that the user sees the line to change and Python shows the warning once
for each such line.

=========================  ==========================================================
The change                 The helper
=========================  ==========================================================
a keyword argument         :func:`renamed_arguments`
positional to keyword      :func:`keyword_only_after` (a function),
                           :func:`keyword_only_fields` (a dataclass)
an attribute or property   :func:`renamed_attribute`
a dataclass field          :func:`renamed_field`
a method                   :func:`renamed_method`
a function or class that   :func:`deprecated`
goes away
a function, class or       :func:`deprecated_names` (the ``__getattr__`` of the module)
constant that is renamed,
moved or removed
a value of an argument     :func:`warn_deprecated`, as ``rodlift._methods`` does
=========================  ==========================================================
"""

from __future__ import annotations

import dataclasses
import enum
import functools
import importlib
import inspect
import numbers
import sys
import warnings
from collections.abc import Callable, Mapping
from typing import Any, ParamSpec, Self, TypeVar

P = ParamSpec("P")
R = TypeVar("R")
T = TypeVar("T")

_PACKAGE = __name__.partition(".")[0]


def _inside(module: str) -> bool:
    """Whether a module is part of rodlift, or the machinery of one of its classes.

    Judged by the name of the module and not by its file: the ``__init__`` that
    ``dataclass`` writes for a class of rodlift has no file, and it is not the user's line.
    Nor is the line of ``enum`` that looks a value up for ``FlowRegime(3)``.
    """
    return module in (_PACKAGE, "enum") or module.startswith(_PACKAGE + ".")


def message(old: str, instead: str, *, since: str, removal: str) -> str:
    """Text of the warning for the old form ``old`` and its replacement ``instead``."""
    return (
        f"{old} is deprecated since rodlift {since} and will be removed in rodlift "
        f"{removal}: {instead}"
    )


def warn_deprecated(old: str, instead: str, *, since: str, removal: str) -> None:
    """Emit the :class:`DeprecationWarning` of ``old`` at the first line outside rodlift.

    The place is given to :func:`warnings.warn_explicit` as it is, not as a number of
    frames to count: the count changes with every wrapper. The globals of the user's
    module are not passed on: Python 3.12 and 3.13 warn about those of a script, which
    has no import specification.
    """
    frame = sys._getframe(1)
    while frame.f_back is not None and _inside(frame.f_globals.get("__name__", "")):
        frame = frame.f_back
    warnings.warn_explicit(
        message(old, instead, since=since, removal=removal),
        DeprecationWarning,
        filename=frame.f_code.co_filename,
        lineno=frame.f_lineno,
        module=frame.f_globals.get("__name__", "<unknown>"),
        registry=frame.f_globals.setdefault("__warningregistry__", {}),
    )


def _name(func: Callable[..., Any]) -> str:
    return func.__qualname__.replace(".__init__", "")


def renamed_arguments(
    *, since: str, removal: str, **renames: str
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Accept the old keyword names ``old="new"`` with a :class:`DeprecationWarning`."""

    def decorate(func: Callable[P, R]) -> Callable[P, R]:
        name = _name(func)

        @functools.wraps(func)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            for old, new in renames.items():
                if old in kwargs:
                    if new in kwargs:
                        msg = f"{name}() got both {old!r} (deprecated) and {new!r}"
                        raise TypeError(msg)
                    warn_deprecated(
                        f"{name}({old}=...)", f"use {new}=...", since=since, removal=removal
                    )
                    kwargs[new] = kwargs.pop(old)
            return func(*args, **kwargs)

        return wrapper

    return decorate


def _positional_to_keyword(
    func: Callable[..., R], count: int, names: tuple[str, ...], since: str, removal: str
) -> Callable[..., R]:
    name = _name(func)

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> R:
        if len(args) > count:
            extra = args[count:]
            if len(extra) > len(names):
                msg = f"{name}() takes {count + len(names)} arguments"
                raise TypeError(msg)
            given = names[: len(extra)]
            for argument in given:
                if argument in kwargs:
                    msg = f"{name}() got {argument!r} by position and by keyword"
                    raise TypeError(msg)
            warn_deprecated(
                f"{name}() with {', '.join(given)} by position",
                f"pass {', '.join(f'{argument}=...' for argument in given)}",
                since=since,
                removal=removal,
            )
            kwargs.update(zip(given, extra, strict=True))
            args = args[:count]
        return func(*args, **kwargs)

    return wrapper


def keyword_only_after(
    count: int, *names: str, since: str, removal: str
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Accept, with a warning, the arguments ``names`` passed by position after ``count``.

    ``count`` is the number of arguments that stay positional (``self`` included, for a
    method) and ``names`` the keyword-only arguments in the order they had by position.
    """

    def decorate(func: Callable[P, R]) -> Callable[P, R]:
        return _positional_to_keyword(func, count, names, since, removal)

    return decorate


def keyword_only_fields(*, since: str, removal: str) -> Callable[[type[T]], type[T]]:
    """Accept, with a warning, the keyword-only fields of a dataclass passed by position.

    Goes above ``@dataclass``. The fields declared after ``KW_ONLY`` (or with
    ``kw_only=True``) are accepted by position in the order of their declaration, after
    the fields that stay positional: keep the order the fields had before the change.
    """

    def decorate(cls: type[T]) -> type[T]:
        fields = [f for f in dataclasses.fields(cls) if f.init]  # type: ignore[arg-type]
        positional = sum(not f.kw_only for f in fields)
        names = tuple(f.name for f in fields if f.kw_only)
        init = _positional_to_keyword(vars(cls)["__init__"], 1 + positional, names, since, removal)
        setattr(cls, "__init__", init)  # noqa: B010 - mypy refuses the assignment to a method
        return cls

    return decorate


def renamed_attribute(cls: type, old: str, new: str, *, since: str, removal: str) -> None:
    """Add a read-only property ``old`` that returns ``new`` with a warning."""

    def getter(self: Any) -> Any:
        warn_deprecated(f"{cls.__name__}.{old}", f"use {new}", since=since, removal=removal)
        return getattr(self, new)

    setattr(cls, old, property(getter, doc=f"Deprecated alias of :attr:`{new}`."))


def renamed_field(cls: type, old: str, new: str, *, since: str, removal: str) -> None:
    """Accept the old name ``old`` of the dataclass field ``new``: as argument and attribute."""
    init = renamed_arguments(since=since, removal=removal, **{old: new})(vars(cls)["__init__"])
    setattr(cls, "__init__", init)  # noqa: B010 - mypy refuses the assignment to a method
    renamed_attribute(cls, old, new, since=since, removal=removal)


def renamed_method(cls: type, old: str, new: str, *, since: str, removal: str) -> None:
    """Add the method ``old``, which calls ``new`` with a warning.

    ``new`` may be a method, a class method or a static method, and the alias is of the
    same kind. A subclass that overrides ``new`` is served by its own method.
    """
    raw = inspect.getattr_static(cls, new)
    wrapped = isinstance(raw, classmethod | staticmethod)
    function: Callable[..., Any] = raw.__func__ if wrapped else raw

    @functools.wraps(function)
    def alias(*args: Any, **kwargs: Any) -> Any:
        warn_deprecated(f"{cls.__name__}.{old}()", f"use {new}()", since=since, removal=removal)
        if isinstance(raw, staticmethod):
            return function(*args, **kwargs)
        return getattr(args[0], new)(*args[1:], **kwargs)

    alias.__name__ = old
    alias.__qualname__ = f"{cls.__qualname__}.{old}"
    alias.__doc__ = f"Deprecated alias of :meth:`{new}`."
    setattr(cls, old, type(raw)(alias) if wrapped else alias)


def deprecated(*, since: str, removal: str, instead: str) -> Callable[[T], T]:
    """Mark a function or a class that goes away: calling it warns.

    ``instead`` ends the warning: what to use, and why in a few words. A class warns
    when an instance is made; it stays a class, for ``isinstance`` and for subclasses.
    """

    def decorate(obj: T) -> T:
        if inspect.isclass(obj):
            init = vars(obj).get("__init__", object.__init__)

            @functools.wraps(init)
            def new_init(self: Any, *args: Any, **kwargs: Any) -> None:
                warn_deprecated(obj.__name__, instead, since=since, removal=removal)
                init(self, *args, **kwargs)

            setattr(obj, "__init__", new_init)  # noqa: B010 - as in keyword_only_fields
            return obj

        func: Callable[..., Any] = obj  # type: ignore[assignment]

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            warn_deprecated(f"{_name(func)}()", instead, since=since, removal=removal)
            return func(*args, **kwargs)

        return wrapper  # type: ignore[return-value]

    return decorate


class FormerIntEnum(enum.Enum):
    """An enumeration with names for values, which was an ``IntEnum`` up to 0.5.0.

    The value of a member is its name in lower case, and the number that it had is its
    place in the class, from 0. What a program did with the number still works,
    with a warning: ``Class(number)``, ``int(member)``, a member as an index, and a
    comparison with an integer. A member is hashed as its number was, so that it is
    still found in a dictionary or a set of numbers.

    ``str(member)`` and ``format(member)`` cannot warn: they gave the number and now
    give ``Class.NAME``.
    """

    _number: int
    _since: str
    _removal: str

    def __init_subclass__(cls, *, since: str, removal: str, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        cls._since, cls._removal = since, removal

    def __init__(self, _value: str) -> None:
        self._number = len(type(self).__members__)  # the members before this one

    def _warn(self, old: str, instead: str) -> None:
        cls = type(self)
        warn_deprecated(old, instead, since=cls._since, removal=cls._removal)

    @classmethod
    def _missing_(cls, value: object) -> Self | None:
        if not isinstance(value, numbers.Integral):
            return None
        for member in cls:
            if member._number == value:
                member._warn(
                    f"{cls.__name__}({int(value)})",
                    f"use {cls.__name__}.{member.name} or {cls.__name__}({member.value!r})",
                )
                return member
        return None

    def __int__(self) -> int:
        self._warn(
            f"the number of a {type(self).__name__}", "use the member, its name or its value"
        )
        return self._number

    __index__ = __int__

    def __hash__(self) -> int:
        return hash(self._number)

    def _compared(self, other: object) -> int | None:
        """The number to compare ``other`` by, or ``None`` if it is not a number."""
        if isinstance(other, enum.Enum) or not isinstance(other, numbers.Integral):
            return None
        name = type(self).__name__
        self._warn(f"the comparison of a {name} with an integer", f"compare it with a {name}")
        return int(other)

    def __eq__(self, other: object) -> bool:
        number = self._compared(other)
        return self is other if number is None else self._number == number

    def __ne__(self, other: object) -> bool:
        return not self == other

    def __lt__(self, other: object) -> bool:
        number = self._compared(other)
        return NotImplemented if number is None else self._number < number

    def __le__(self, other: object) -> bool:
        number = self._compared(other)
        return NotImplemented if number is None else self._number <= number

    def __gt__(self, other: object) -> bool:
        number = self._compared(other)
        return NotImplemented if number is None else self._number > number

    def __ge__(self, other: object) -> bool:
        number = self._compared(other)
        return NotImplemented if number is None else self._number >= number


def deprecated_names(
    module: str,
    *,
    since: str,
    removal: str,
    renamed: Mapping[str, str] | None = None,
    removed: Mapping[str, tuple[Any, str]] | None = None,
) -> Callable[[str], Any]:
    """Build the ``__getattr__`` of ``module`` for names that were renamed, moved or removed.

    ``renamed`` maps an old name to the new one: a name of the same module, or the full
    path of a name in another one (``"rodlift.pvt.oil.dead_oil_viscosity"``). The old
    name gives the same object, so a class keeps its identity. ``removed`` maps a name
    to its value and to the end of the warning (what to use instead). It serves functions,
    classes and constants alike, for ``module.old`` and for ``from module import old``.
    The old names stay out of ``__all__``.

    Define it where a type checker does not see it, or every misspelt name of the module
    would pass as ``Any``::

        if not TYPE_CHECKING:
            __getattr__ = deprecated_names(__name__, since="0.6.0", removal="2.0", ...)
    """
    renamed = dict(renamed or {})
    removed = dict(removed or {})

    def __getattr__(name: str) -> Any:  # noqa: N807 - it becomes the hook of a module
        if name in renamed:
            new = renamed[name]
            owner, _, attribute = new.rpartition(".")
            warn_deprecated(
                f"{module}.{name}",
                f"use {new if owner else f'{module}.{new}'}",
                since=since,
                removal=removal,
            )
            return getattr(
                importlib.import_module(owner) if owner else sys.modules[module], attribute
            )
        if name in removed:
            value, instead = removed[name]
            warn_deprecated(f"{module}.{name}", instead, since=since, removal=removal)
            return value
        msg = f"module {module!r} has no attribute {name!r}"
        raise AttributeError(msg)

    return __getattr__
