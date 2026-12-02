"""Compare the rod-pump simulator with golden reference data (SI units in the JSON)."""

from __future__ import annotations

import math
import warnings
from typing import Any

import numpy as np
import pytest

from refdata import load_reference, tolerance
from rodlift.exceptions import RodliftWarning
from rodlift.pvt import BlackOil, Correlations, Separator
from rodlift.rodpump import (
    Pump,
    RodPumpResult,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
    simulate,
)

CASES = load_reference("rodpump", "dynamometer")["cases"]

# Fluid model of the reference: Lasater Rs/pb, Standing Bo, Vazquez-Beggs compressibility,
# Beal / Chew-Connally viscosity, separator at standard conditions (101 325 Pa, 20 °C).
CORRELATIONS = Correlations(
    solution_gor="lasater",
    oil_fvf="standing",
    oil_compressibility="vazquez_beggs",
    dead_oil_viscosity="beal",
    live_oil_viscosity="chew_connally",
    undersaturated_oil_viscosity="beal",
)


def run_case(x: dict[str, Any]) -> RodPumpResult:
    ns = int(x["n_sections"])
    # Reference lists sections from the pump upward; RodString lists them from the top.
    sections = tuple(
        RodSection(length=x[f"rod_l{i}"], diameter=x[f"rod_d{i}"]) for i in range(ns, 0, -1)
    )
    rods = RodString(
        sections,
        polished_rod_diameter=x["polished_rod_d"],
        density=x["rod_density"],
        elastic_modulus=x["rod_e"],
    )
    tubing = Tubing(
        inner_diameter=x["tubing_id"],
        outer_diameter=x["tubing_od"],
        anchored=bool(x["anchored"]),
        elastic_modulus=x["tubing_e"],
    )
    pump = Pump(
        plunger_diameter=x["plunger_d"],
        dead_space=x["dead_space"],
        gas_separation_efficiency=x["separation"],
    )
    motion = SurfaceMotion(stroke_length=x["stroke"], strokes_per_minute=x["spm"])
    fluid = BlackOil(
        api=x["api"],
        gas_sg=x["gas_sg"],
        gor=x["gor"],
        water_cut=x["bsw"] / 100.0,
        water_sg=1.07,
        separator=Separator(101_325.0, 293.15),
        correlations=CORRELATIONS,
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        return simulate(
            rods,
            tubing,
            pump,
            motion,
            fluid,
            intake_pressure=x["intake_p"],
            wellhead_pressure=x["wellhead_p"],
            pump_temperature=x["pump_t"],
            surface_temperature=x["surface_t"],
            damping_viscosity=x["viscosity"],
            points_per_cycle=int(x["points"]),
            cycles=int(15.0 / motion.period + 1.0),  # the reference's fixed cycle count
        )


def _has_single_element_section(x: dict[str, Any]) -> bool:
    """Whether some rod section is shorter than two wave-travel distances per time step."""
    step = math.sqrt(x["rod_e"] / x["rod_density"]) * 60.0 / x["spm"] / int(x["points"])
    return any(x[f"rod_l{i}"] < 2.0 * step for i in range(1, int(x["n_sections"]) + 1))


def test_reference_covers_resolved_and_under_resolved_grids() -> None:
    flags = [_has_single_element_section(c["inputs"]) for c in CASES]
    assert 0 < sum(flags) < len(flags)


def _id(i: int, c: dict[str, Any]) -> str:
    x = c["inputs"]
    tag = "-tagging" if c["outputs"]["error"] == 2 else ""
    return f"{i}-{int(x['n_sections'])}taper-{'anch' if x['anchored'] else 'free'}{tag}"


@pytest.mark.parametrize("case", CASES, ids=[_id(i, c) for i, c in enumerate(CASES)])
def test_rodpump_matches_reference(case: dict[str, Any]) -> None:
    out, x = case["outputs"], case["inputs"]
    r = run_case(x)
    rtol, atol = tolerance("rodpump")
    if out["error"] == 2:
        # The plunger hits the standing valve: same event, same overshoot.
        assert r.status == "pump_tagging"
        assert r.min_valve_spacing <= 0.0
        assert r.min_valve_spacing == pytest.approx(out["min_valve_spacing"], abs=1e-4)
        return
    assert out["error"] == 0
    # The reference uses the same grid rule, so it also computes the cases in which a rod
    # section has a single element; rodlift returns the same numbers and marks them.
    assert r.status == ("under_resolved" if _has_single_element_section(x) else "ok")
    load_scale = float(np.max(np.abs(out["surface_load"])))
    np.testing.assert_allclose(r.surface_position, out["surface_position"], rtol=0, atol=1e-6)
    np.testing.assert_allclose(r.surface_load, out["surface_load"], rtol=0, atol=rtol * load_scale)
    stroke = float(np.ptp(out["pump_position"])) or 1.0
    np.testing.assert_allclose(
        r.pump_position, out["pump_position"], rtol=0, atol=rtol * stroke + atol
    )
    np.testing.assert_allclose(r.pump_load, out["pump_load"], rtol=0, atol=rtol * load_scale)
    # The envelope starts with the pump end, which the reference profile leaves out.
    assert r.depth[0] > r.depth[1]
    assert r.min_load[0] == pytest.approx(np.min(r.pump_load), rel=1e-9, abs=1e-6)
    assert r.max_load[0] == pytest.approx(np.max(r.pump_load), rel=1e-9, abs=1e-6)
    for key in ("depth", "min_load", "max_load"):
        np.testing.assert_allclose(getattr(r, key)[1:], out[key], rtol=0,
                                   atol=rtol * load_scale + atol, err_msg=key)  # fmt: skip
    for key in ("min_stress", "max_stress"):
        scale = float(np.max(np.abs(out["max_stress"])))
        np.testing.assert_allclose(
            getattr(r, key)[1:], out[key], rtol=0, atol=rtol * scale, err_msg=key
        )
    # A minimum over thousands of steps: single-precision noise reaches a few micrometres.
    assert r.min_valve_spacing == pytest.approx(out["min_valve_spacing"], rel=rtol, abs=1e-5)
    assert r.pump_displacement == pytest.approx(out["pump_displacement"], rel=rtol)
    assert r.liquid_rate == pytest.approx(out["liquid_rate"], rel=rtol)
