"""The public API matches its stored snapshot, so changes to it are always deliberate.

``tests/public_api.json`` lists every public name of rodlift with its arguments (name,
kind, default) or fields. A removed or changed entry breaks users' code: it needs a
deprecation first (see ``rodlift._deprecate`` and CONTRIBUTING). After a deliberate
change, update the snapshot with::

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
import types
import typing
from pathlib import Path
from typing import Any

SNAPSHOT = Path(__file__).with_name("public_api.json")
MODULES = [
    "rodlift",
    "rodlift.exceptions",
    "rodlift.units",
    "rodlift.pvt",
    "rodlift.pvt.oil",
    "rodlift.pvt.gas",
    "rodlift.pvt.water",
    "rodlift.pvt.liquid",
    "rodlift.flow",
    "rodlift.traverse",
    "rodlift.rodpump",
    "rodlift.inflow",
    "rodlift.nodal",
]
_PLAIN = (bool, int, float, str, type(None))


def _default(value: Any) -> str:
    if value is inspect.Parameter.empty:
        return ""
    return repr(value) if isinstance(value, _PLAIN) else type(value).__name__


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
        out.append(f"{p.name}:{p.kind.name}" + (f"={default}" if default else ""))
    return out


def _describe(obj: Any) -> Any:
    origin = typing.get_origin(obj)
    if origin is typing.Literal:
        return {"literal": [str(a) for a in typing.get_args(obj)]}
    if origin in (typing.Union, types.UnionType):
        return {"union": sorted(getattr(a, "__name__", str(a)) for a in typing.get_args(obj))}
    if inspect.isclass(obj):
        if issubclass(obj, enum.Enum):
            return {"enum": [m.name for m in obj]}
        if issubclass(obj, BaseException):
            return {"bases": [b.__name__ for b in obj.__bases__]}
        entry: dict[str, Any] = {}
        if dataclasses.is_dataclass(obj):
            entry["fields"] = [f.name for f in dataclasses.fields(obj)]
        entry["init"] = _signature(obj)
        members: dict[str, Any] = {}
        for name, member in inspect.getmembers(obj):
            if name.startswith("_"):
                continue
            if isinstance(inspect.getattr_static(obj, name), property):
                members[name] = "property"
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


def _flatten(tree: Any, prefix: str = "") -> dict[str, str]:
    if isinstance(tree, dict):
        out: dict[str, str] = {}
        for key, value in tree.items():
            out.update(_flatten(value, f"{prefix}.{key}" if prefix else key))
        return out
    return {prefix: json.dumps(tree)}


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
