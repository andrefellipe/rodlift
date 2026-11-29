"""Compare every flow correlation with its golden reference data (field units in JSON).

One dataset per correlation lives in ``tests/reference/flow/<name>.json``; tolerances
are ``[flow]`` / ``[flow.<name>]`` in ``tests/reference/tolerances.toml``.
"""

from __future__ import annotations

import warnings
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from refdata import REFERENCE_DIR, load_reference, tolerance
from rodlift import units as u
from rodlift.exceptions import RodliftWarning
from rodlift.flow import FlowState, get_correlation

DATASETS = sorted(p.stem for p in (REFERENCE_DIR / "flow").glob("*.json"))
PSI_FT = u.PSI / u.FT  # psi/ft -> Pa/m


def _state(x: dict[str, float], end: dict[str, float] | None = None, **ends: Any) -> FlowState:
    """Build a FlowState from field-unit inputs (optionally an end state)."""
    src = x if end is None else {**x, **end, "pma": end["p"]}
    return FlowState(
        vsl=src["vsl"] * u.FT,
        vsg=src["vsg"] * u.FT,
        rho_l=src["denl"] * u.LBM_PER_FT3,
        rho_g=src["deng"] * u.LBM_PER_FT3,
        mu_l=src["visl"] * u.CP,
        mu_g=src["visg"] * u.CP,
        sigma=src["tsupl"] * 1e-3,
        diameter=x["dia"] * u.FT,
        roughness=x["e"] * u.FT,
        inclination=x["ang"],
        pressure=src["pma"] * u.PSI,
        temperature=float(u.degf_to_k(x["tm"])),
        vso=x["vso"] * u.FT if end is None else None,
        vsw=x["vsw"] * u.FT if end is None else None,
        gas_sg=x["sgg"],
        z=x["z"],
        gas_liquid_ratio=float(u.scf_per_stb_to_m3_per_m3(x["rgl"])),
        segment_length=x["dh"] * u.FT,
        **ends,
    )


def build_state(case: dict[str, Any]) -> FlowState:
    x = case["inputs"]
    return _state(
        x,
        upstream=_state(x, case["upstream"]),
        downstream=_state(x, case["downstream"]),
    )


def _path(name: str) -> Path:
    return REFERENCE_DIR / "flow" / f"{name}.json"


@pytest.mark.parametrize("name", DATASETS)
def test_flow_correlation_matches_reference(name: str) -> None:
    cases = load_reference("flow", name)["cases"]
    assert cases, f"no cases in {_path(name)}"
    func = get_correlation(name)
    rtol, atol = tolerance("flow", name)
    got: dict[str, list[float]] = {
        k: [] for k in ("friction", "elevation", "acceleration", "holdup")
    }
    for c in cases:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RodliftWarning)
            r = func(build_state(c))
        got["friction"].append(r.friction / PSI_FT)
        got["elevation"].append(r.elevation / PSI_FT)
        got["acceleration"].append(r.acceleration / PSI_FT)
        got["holdup"].append(r.holdup)
    total_ref = np.array([abs(c["outputs"]["total"]) for c in cases])
    for key, values in got.items():
        ref = np.array([c["outputs"][key] for c in cases])
        act = np.array(values)
        # Gradient components are compared relative to the total gradient so that a
        # tiny component (e.g. acceleration) is not held to a relative tolerance.
        scale = np.ones_like(ref) if key == "holdup" else np.maximum(total_ref, np.abs(ref))
        err = np.abs(act - ref) - (atol + rtol * scale)
        bad = np.flatnonzero(err > 0)
        assert bad.size == 0, (
            f"{name}.{key}: {bad.size}/{len(cases)} cases outside tolerance; first "
            f"index {bad[0]}: got {act[bad[0]]!r}, expected {ref[bad[0]]!r}"
        )
