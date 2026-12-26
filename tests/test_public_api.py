"""The public API matches its stored snapshot, so changes to it are always deliberate.

**The rule.** A name is public when it is listed in the ``__all__`` of a module whose
name has no leading underscore, and every such name is shown in the API reference
(``docs/api``). Everything else is private, whether its name starts with an underscore
or not: a module that has ``__all__`` exports nothing more. The tests of this file hold
the rule:

- every module without a leading underscore has ``__all__``;
- what such a module defines is in its ``__all__`` or starts with an underscore;
- every public name is in the API reference, on the page of its module or of a package
  that exports it;
- ``tests/public_api.json`` lists every public name of every such module with its
  arguments (name, kind, type, default), the type it returns, or its fields and their
  types.

A removed or changed entry breaks users' code: it needs a deprecation first (see
``rodlift._deprecate`` and CONTRIBUTING). After a deliberate change, update the
snapshot with::

    UPDATE_API_SNAPSHOT=1 uv run pytest tests/test_public_api.py

and commit it with the change, so the difference shows up in the review.
"""

from __future__ import annotations

import dataclasses
import enum
import importlib
import inspect
import json
import os
import pkgutil
import re
import types
import typing
from pathlib import Path
from typing import Any

import numpy as np
import pytest

import rodlift

SNAPSHOT = Path(__file__).with_name("public_api.json")
API_PAGES = Path(__file__).parent.parent / "docs" / "api"
_PLAIN = (bool, int, float, str, type(None))


def public_modules() -> list[str]:
    """Every module of the package whose path has no leading underscore."""
    names = ["rodlift"] + [m.name for m in pkgutil.walk_packages(rodlift.__path__, "rodlift.")]
    return sorted(n for n in names if not any(part.startswith("_") for part in n.split(".")))


MODULES = public_modules()


def _default(value: Any) -> str:
    if value is inspect.Parameter.empty:
        return ""
    if isinstance(value, enum.Enum):
        return f"{type(value).__name__}.{value.name}"
    return repr(value) if isinstance(value, _PLAIN) else type(value).__name__


def _annotation(value: Any) -> str:
    """An annotation as it is written in the source (the modules postpone them)."""
    if value is inspect.Parameter.empty:
        return ""
    if isinstance(value, typing.ForwardRef):  # a NamedTuple, before Python 3.14
        return value.__forward_arg__
    if isinstance(value, str):
        return value
    if typing.get_origin(value) in (typing.Union, types.UnionType):
        # Written the same by every Python: 3.14 prints Union[A, B] as A | B.
        return " | ".join(_annotation(member) for member in typing.get_args(value))
    return inspect.formatannotation(value)


def _signature(obj: Any) -> list[str] | str:
    try:
        sig = inspect.signature(obj)
    except (TypeError, ValueError):
        return "<no signature>"
    out = []
    for p in sig.parameters.values():
        if p.name in ("self", "cls"):
            continue
        default = _default(p.default)
        out.append(
            f"{p.name}:{p.kind.name}:{_annotation(p.annotation)}"
            + (f"={default}" if default else "")
        )
    if not inspect.isclass(obj):
        out.append(f"-> {_annotation(sig.return_annotation)}")
    return out


def _arguments(alias: Any) -> list[Any]:
    """The arguments of a parameterised type, and theirs, depth first."""
    found = []
    for argument in typing.get_args(alias):
        found += [argument, *_arguments(argument)]
    return found


def _array_of(alias: Any) -> str | None:
    """``"array of float64"`` for a NumPy array type, spelled alike by NumPy 1 and 2.

    NumPy 2 makes ``NDArray`` a ``type`` statement: ``NDArray[np.float64]`` has that alias
    for its origin and the scalar type for its argument. NumPy 1 has the array class for
    its origin and the scalar type inside its ``dtype``.
    """
    origin = typing.get_origin(alias)
    if origin is None:
        return None
    aliased = typing.get_origin(getattr(origin, "__value__", None))
    if np.ndarray not in (origin, aliased):
        return None
    scalars = [a for a in _arguments(alias) if inspect.isclass(a) and issubclass(a, np.generic)]
    return f"array of {scalars[0].__name__}" if scalars else "array"


def _describe(obj: Any) -> Any:
    origin = typing.get_origin(obj)
    if origin is typing.Literal:
        return {"literal": [str(a) for a in typing.get_args(obj)]}
    if (array := _array_of(obj)) is not None:
        return array
    if origin in (typing.Union, types.UnionType):
        kinds = (_array_of(a) or getattr(a, "__name__", str(a)) for a in typing.get_args(obj))
        return {"union": sorted(kinds)}
    if inspect.isclass(obj):
        if issubclass(obj, enum.Enum):
            return {"enum": [f"{m.name}={m.value!r}" for m in obj]}
        if issubclass(obj, BaseException):
            return {"bases": [b.__name__ for b in obj.__bases__]}
        entry: dict[str, Any] = {}
        if dataclasses.is_dataclass(obj):
            entry["fields"] = [f"{f.name}:{_annotation(f.type)}" for f in dataclasses.fields(obj)]
        entry["init"] = _signature(obj)
        members: dict[str, Any] = {}
        for name, member in inspect.getmembers(obj):
            if name.startswith("_"):
                continue
            static = inspect.getattr_static(obj, name)
            if isinstance(static, property):
                returns = inspect.signature(static.fget).return_annotation if static.fget else ""
                members[name] = f"property -> {_annotation(returns)}"
            elif callable(member):
                members[name] = _signature(member)
        entry["members"] = members
        return entry
    if callable(obj):
        return _signature(obj)
    return type(obj).__name__


def current_api() -> dict[str, Any]:
    api: dict[str, Any] = {}
    for module_name in MODULES:
        module = importlib.import_module(module_name)
        api[module_name] = {
            name: _describe(getattr(module, name)) for name in sorted(module.__all__)
        }
    return api


def _defined_here(module: types.ModuleType) -> list[str]:
    """Names without a leading underscore that the module itself defines."""
    source = inspect.getsource(module)
    names = []
    for name, value in vars(module).items():
        if name.startswith("_") or isinstance(value, types.ModuleType):
            continue
        if inspect.isfunction(value) or inspect.isclass(value):
            if value.__module__ == module.__name__:
                names.append(name)
        elif re.search(rf"^{name}\b\s*(:[^=\n]*)?=", source, flags=re.MULTILINE):
            names.append(name)  # a constant or a type alias assigned at the top level
    return names


def test_every_public_module_says_what_it_exports() -> None:
    for module_name in MODULES:
        module = importlib.import_module(module_name)
        assert hasattr(module, "__all__"), f"{module_name} has no __all__"
        exported = list(module.__all__)
        assert len(exported) == len(set(exported)), f"{module_name}.__all__ repeats a name"
        missing = [name for name in exported if not hasattr(module, name)]
        assert not missing, f"{module_name}.__all__ lists names it does not have: {missing}"


def test_what_a_public_module_defines_is_exported_or_private() -> None:
    stray = {
        module_name: unlisted
        for module_name in MODULES
        if (module := importlib.import_module(module_name))
        and (unlisted := sorted(set(_defined_here(module)) - set(module.__all__)))
    }
    assert not stray, (
        "Names that are neither in __all__ nor private. Add them to __all__ (and to the "
        f"snapshot), or give them a leading underscore: {stray}"
    )


# A source distribution holds the tests without the documentation.
@pytest.mark.skipif(not API_PAGES.is_dir(), reason="no docs folder")
def test_every_public_name_is_in_the_api_reference() -> None:
    documented = set()
    for page in API_PAGES.glob("*.md"):
        documented |= set(re.findall(r"^::: (\S+)", page.read_text(encoding="utf-8"), re.MULTILINE))
    unknown = sorted(documented - set(MODULES))
    assert not unknown, f"the API reference shows modules that are not public: {unknown}"
    shown = {
        id(getattr(importlib.import_module(module_name), name))
        for module_name in documented
        for name in importlib.import_module(module_name).__all__
    }
    hidden = {
        module_name: missing
        for module_name in MODULES
        if module_name not in documented
        and (module := importlib.import_module(module_name))
        and (
            missing := sorted(
                name
                for name in module.__all__
                if name != "__version__"
                and not isinstance(getattr(module, name), types.ModuleType)
                and id(getattr(module, name)) not in shown
            )
        )
    }
    assert not hidden, f"public names that no page of docs/api shows: {hidden}"


def _flatten(tree: Any, prefix: str = "") -> dict[str, str]:
    if isinstance(tree, dict):
        out: dict[str, str] = {}
        for key, value in tree.items():
            out.update(_flatten(value, f"{prefix}.{key}" if prefix else key))
        return out
    return {prefix: json.dumps(tree)}


@pytest.mark.stored_output
def test_public_api_matches_snapshot() -> None:
    api = current_api()
    if os.environ.get("UPDATE_API_SNAPSHOT"):
        SNAPSHOT.write_text(json.dumps(api, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    stored = _flatten(json.loads(SNAPSHOT.read_text(encoding="utf-8")))
    now = _flatten(api)
    removed = sorted(k for k in stored if k not in now)
    changed = sorted(k for k in stored if k in now and stored[k] != now[k])
    added = sorted(k for k in now if k not in stored)
    lines = [f"removed: {k}" for k in removed]
    lines += [f"changed: {k}\n  was {stored[k]}\n  now {now[k]}" for k in changed]
    lines += [f"added:   {k}" for k in added]
    assert not lines, (
        "The public API differs from tests/public_api.json. Removed or changed entries "
        "break users' code and need a deprecation first; if the change is deliberate, "
        "update the snapshot (see the module docstring).\n" + "\n".join(lines)
    )
