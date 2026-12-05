"""Compare the mechanistic flow-pattern map with golden reference data (SI inputs).

Datasets in ``tests/reference/flow_patterns/``. The pattern must match exactly, except
for points so close to a transition boundary that a relative perturbation of 1e-4 in
v_SL, v_SG or D changes the prediction (single- versus double-precision arithmetic can
flip those); such points are counted and must stay rare. The continuous quantities
behind the map (equilibrium liquid level or film thickness, transition velocities) are
compared too.
"""

from __future__ import annotations

import dataclasses
import math
from typing import Any

import pytest

from refdata import PATTERNS, REFERENCE_DIR, load_reference
from rodlift.flow import FlowState
from rodlift.flow import patterns as fp

DATASETS = sorted(p.stem for p in (REFERENCE_DIR / "flow_patterns").glob("*.json"))
PERTURBATION = 1e-4
MAX_BOUNDARY_FRACTION = 0.005


def _state(x: dict[str, float]) -> FlowState:
    return FlowState(
        vsl=x["vsl"],
        vsg=x["vsg"],
        rho_l=x["denl"],
        rho_g=x["deng"],
        mu_l=x["visl"],
        mu_g=x["visg"],
        sigma=x["sigma"],
        diameter=x["dia"],
        roughness=x["e"],
        inclination=math.radians(x["ang"]),
    )


def _near_boundary(state: FlowState, rough: bool) -> bool:
    base = fp.flow_pattern(state, rough_wall=rough)
    for field in ("vsl", "vsg", "diameter"):
        for sign in (-1.0, 1.0):
            v = getattr(state, field) * (1.0 + sign * PERTURBATION)
            if fp.flow_pattern(dataclasses.replace(state, **{field: v}), rough_wall=rough) != base:
                return True
    return False


def test_datasets_cover_every_pattern() -> None:
    seen = {
        PATTERNS[c["outputs"]["pattern"]]
        for name in DATASETS
        for c in load_reference("flow_patterns", name)["cases"]
    }
    assert seen == set(fp.FlowPattern) - {fp.FlowPattern.SINGLE_PHASE}


@pytest.mark.parametrize("name", DATASETS)
def test_flow_pattern_matches_reference(name: str) -> None:
    data = load_reference("flow_patterns", name)
    rough = bool(data["rough_wall"])
    cases: list[dict[str, Any]] = data["cases"]
    boundary = []
    for i, c in enumerate(cases):
        s = _state(c["inputs"])
        got = fp.flow_pattern(s, rough_wall=rough)
        if got is PATTERNS[c["outputs"]["pattern"]]:
            continue
        assert _near_boundary(s, rough), (
            f"{name}[{i}]: got {got!r}, expected {PATTERNS[c['outputs']['pattern']]!r}"
        )
        boundary.append(i)
    assert len(boundary) <= MAX_BOUNDARY_FRACTION * len(cases), boundary


def _on_friction_jump(fl: fp._Fluid, vsl: float, vsg: float) -> bool:
    """Point lies on the laminar/turbulent friction discontinuity (Re = 2300)."""
    vm = vsl + vsg
    hg = vsg / vm
    re = fl.d * (fl.rho_l * (1 - hg) + fl.rho_g * hg) * vm / (fl.mu_l * (1 - hg) + fl.mu_g * hg)
    return abs(re / 2300.0 - 1.0) < 1e-6


@pytest.mark.parametrize("name", DATASETS)
def test_map_quantities_match_reference(name: str) -> None:
    data = load_reference("flow_patterns", name)
    rough = bool(data["rough_wall"])
    for i, c in enumerate(data["cases"]):
        x, o = c["inputs"], c["outputs"]
        s = _state(x)
        fl = fp._fluid(s, rough)
        if x["ang"] > 15.0:
            t = fp.upward_transitions(s, rough_wall=rough)
            assert t.vsg_annular == pytest.approx(o["vsg_annular"], rel=5e-6), i
            assert t.vsg_annular_min == pytest.approx(o["vsg_annular_min"], rel=5e-6), i
            if not _on_friction_jump(fl, t.vsl_dispersed, t.vsg_dispersed):
                assert t.vsl_dispersed == pytest.approx(o["vsl_dispersed"], rel=1e-4), i
                assert t.vsg_dispersed == pytest.approx(o["vsg_dispersed"], rel=1e-4), i
        elif x["ang"] > -89.9:
            level = fp.stratified_liquid_level(s, rough_wall=rough)
            assert level == pytest.approx(o["level"], abs=2e-6), i
        elif o["level"] > 0.0:
            dd = o["level"]
            holdup = fp._film_holdup(fl, s.vsl, s.vsg)
            assert holdup == pytest.approx(4.0 * (dd - dd * dd), abs=1e-5), i
