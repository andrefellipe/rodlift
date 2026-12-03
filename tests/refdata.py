"""Helpers for loading golden reference data and comparison tolerances."""

from __future__ import annotations

import dataclasses
import json
import tomllib
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from rodlift._typing import ArrayLike, as_array, to_output
from rodlift.pvt import BlackOil, FluidProperties, oil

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


class ReferenceBlackOil(BlackOil):
    """:class:`BlackOil` with the volume of the reference's oil above its bubble point.

    rodlift integrates the compressibility from the bubble point,
    ``Bo = Bob exp(−∫ co dp)``; the reference takes it at the pressure itself,
    ``Bo = Bob exp[co(p) (pb − p)]`` (Brill & Beggs 1991, p. 2-9b). With this fluid the
    reference data still check every other property and what is computed from them.
    The oil keeps its mass: its density follows its volume.
    """

    def properties(self, pressure: ArrayLike, temperature: ArrayLike) -> FluidProperties:
        props = super().properties(pressure, temperature)
        if self.gor <= 0.0 or self.pvt_table is not None:
            return props
        p, t = np.broadcast_arrays(as_array(pressure), as_array(temperature))
        pb = as_array(props.bubble_point)
        bob = as_array(
            oil.saturated_oil_fvf(
                self.gor,
                t,
                self.api,
                self.gas_sg,
                method=self.correlations.oil_fvf,
                separator=self.separator,
            )
        )
        co = np.nan_to_num(as_array(props.oil_compressibility))  # NaN where saturated
        bo = as_array(props.bo)
        reference = np.where(p >= pb, bob * np.exp(co * (pb - p)), bo)
        density = as_array(props.oil_density) * bo / reference
        return dataclasses.replace(props, bo=to_output(reference), oil_density=to_output(density))
