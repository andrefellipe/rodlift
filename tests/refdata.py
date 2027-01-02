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

from rodlift import units
from rodlift._report import collect, report
from rodlift._typing import ArrayLike, FloatArray, as_array, to_output
from rodlift.flow import FlowRegime
from rodlift.flow.patterns import FlowPattern
from rodlift.pvt import BlackOil, FluidProperties, oil

REFERENCE_DIR = Path(__file__).parent / "reference"

PATTERNS = tuple(FlowPattern)
"""The flow pattern of each number of the reference files (its place in the class)."""
REGIMES = tuple(FlowRegime)
"""The flow regime of each number that the classes had up to 0.5.0."""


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
    """:class:`BlackOil` with the reference's oil under pressure.

    rodlift integrates the compressibility from the bubble point,
    ``Bo = Bob exp(−∫ co dp)``; the reference takes it at the pressure itself,
    ``Bo = Bob exp[co(p) (pb − p)]`` (Brill & Beggs 1991, p. 2-9b). The reference also
    uses the compressibility correlation itself, not taken below zero, where rodlift
    does not take it below the compressibility of a dead oil and joins it to that for
    an oil with little gas. It gives an oil without gas a
    constant volume, ``Bo = 1``, which its pump chamber compresses with Vazquez & Beggs'
    correlation evaluated with no gas and a gas gravity of zero. Its viscosity above the
    bubble point is that of the correlation, which rodlift does not take above the
    viscosity of the oil without its gas. With this fluid the reference data still check
    every other property and what is computed from them. The oil keeps its mass: its
    density follows its volume.
    """

    def _oil_viscosity(
        self, p: FloatArray, t: FloatArray, pb: FloatArray, rs: FloatArray
    ) -> tuple[FloatArray, FloatArray]:
        dead, _ = super()._oil_viscosity(p, t, pb, rs)
        c = self.correlations
        with collect():  # said above
            saturated = oil.live_oil_viscosity(dead, rs, method=c.live_oil_viscosity)
        mu = oil._undersaturated_viscosity_field(
            c.undersaturated_oil_viscosity,
            as_array(units.pa_s_to_cp(saturated)),
            as_array(units.pa_to_psi(p)),
            as_array(units.pa_to_psi(pb)),
        )
        return dead, as_array(units.cp_to_pa_s(mu))

    def _undersaturated_co(
        self,
        p: FloatArray,
        reference: FloatArray,
        bubble_point: FloatArray,
        t: FloatArray,
        rs: FloatArray | float,
        undersaturated: bool,
    ) -> tuple[FloatArray, FloatArray]:
        gas_free = self.gor <= 0.0
        with collect() as said:
            co, integral, _ = oil._compression_field(
                as_array(units.pa_to_psi(p)),
                as_array(units.k_to_degf(t)),
                as_array(self.api),
                as_array(0.0 if gas_free else self.gas_sg),
                as_array(units.m3_per_m3_to_scf_per_stb(rs)),
                as_array(units.pa_to_psi(reference)),
                floor=0.0,  # rodlift's own: the compressibility of the gas-free oil
                method="vazquez_beggs" if gas_free else self.correlations.oil_compressibility,
                separator=self.separator,
            )
        if undersaturated:
            for category, message in said:
                report(message, category)
        return np.maximum(as_array(units.per_psi_to_per_pa(co)), 0.0), integral

    # One signature for the three of the base class: this fluid is built for the tests.
    def properties(  # type: ignore[override]
        self, pressure: ArrayLike, temperature: ArrayLike
    ) -> FluidProperties:
        props: FluidProperties = super().properties(pressure, temperature)
        if self.pvt_table is not None:
            return props
        p, t = np.broadcast_arrays(as_array(pressure), as_array(temperature))
        bo = as_array(props.bo)
        if self.gor <= 0.0:
            reference = np.ones(p.shape)
        else:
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
            reference = np.where(p >= pb, bob * np.exp(co * (pb - p)), bo)
        density = as_array(props.oil_density) * bo / reference
        return dataclasses.replace(props, bo=to_output(reference), oil_density=to_output(density))
