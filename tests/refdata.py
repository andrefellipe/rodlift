"""Helpers for loading golden reference data and comparison tolerances."""

from __future__ import annotations

import json
import tomllib
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

REFERENCE_DIR = Path(__file__).parent / "reference"


@cache
def _tolerances() -> dict[str, Any]:
    with (REFERENCE_DIR / "tolerances.toml").open("rb") as fh:
        return tomllib.load(fh)


def tolerance(dataset: str, variant: str | None = None) -> tuple[float, float]:
    """Return ``(rtol, atol)`` for a dataset (and optional sub-variant)."""
    tol = _tolerances()
    entry: dict[str, Any] = dict(tol["default"])
    entry.update({k: v for k, v in tol.get(dataset, {}).items() if not isinstance(v, dict)})
    if variant is not None:
        entry.update(tol.get(dataset, {}).get(variant, {}))
    return float(entry["rtol"]), float(entry["atol"])


@cache
def load_reference(layer: str, name: str) -> dict[str, Any]:
    """Load ``tests/reference/<layer>/<name>.json``."""
    with (REFERENCE_DIR / layer / f"{name}.json").open() as fh:
        data: dict[str, Any] = json.load(fh)
    return data


def assert_close(
    actual: npt.ArrayLike,
    expected: npt.ArrayLike,
    rtol: float,
    atol: float,
    label: str = "",
) -> None:
    """``numpy.testing.assert_allclose`` with a readable worst-case message."""
    a = np.asarray(actual, dtype=float)
    e = np.asarray(expected, dtype=float)
    np.testing.assert_allclose(a, e, rtol=rtol, atol=atol, err_msg=label)
