"""Compare the rod-pump simulator with golden reference data (SI units in the JSON)."""

from __future__ import annotations

import math
import warnings
from typing import Any

import numpy as np
import pytest

from refdata import ReferenceBlackOil, load_reference, tolerance
from rodlift import units
from rodlift.exceptions import RodliftWarning
from rodlift.pvt import BlackOil, Correlations, Separator
from rodlift.rodpump import (
    Pump,
    RodPumpResult,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
    free_gas_fraction,
    pump_fluid,
    simulate,
)
from rodlift.traverse import Pipe, pressure_traverse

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
    fluid = ReferenceBlackOil(  # the reference's oil volume above the bubble point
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
        discharge = reference_discharge_pressure(x, rods, tubing, pump, motion, fluid)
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
            discharge_pressure=discharge,
            points_per_cycle=int(x["points"]),
            cycles=int(15.0 / motion.period + 1.0),  # the reference's fixed cycle count
        )


def reference_discharge_pressure(
    x: dict[str, float],
    rods: RodString,
    tubing: Tubing,
    pump: Pump,
    motion: SurfaceMotion,
    fluid: BlackOil,
) -> float:
    """Discharge pressure as the reference computes it, Pa.

    The reference takes the tubing as a pipe whose diameter is the hydraulic diameter
    around the bottom rod section (flow area and all), in equal segments of about 100 m.
    ``discharge_pressure`` uses the annulus around each rod section and chooses its
    steps, so the pressure of the reference is computed here and given to ``simulate``;
    its comparison with the reference data checks the traverse and the fluid model. Its
    tubing has the roughness of the reference, 1.83e-4 m, four times that of commercial
    steel, which ``discharge_pressure`` takes by default (issue #283).
    """
    separation = pump.gas_separation_efficiency
    apparent = pump.area * motion.stroke_length * motion.strokes_per_minute / 60.0
    alpha = free_gas_fraction(
        fluid, x["intake_p"], x["pump_t"], gas_separation_efficiency=separation
    )
    in_tubing = (
        pump_fluid(fluid, x["intake_p"], x["pump_t"], gas_separation_efficiency=separation)
        if separation > 0.0
        else fluid
    )
    depth = rods.length
    traverse = pressure_traverse(
        Pipe.vertical_well(
            depth, tubing.inner_diameter - rods.sections[-1].diameter, roughness=1.83e-4
        ),
        in_tubing,
        liquid_rate=apparent * (1.0 - float(alpha)),
        pressure=x["wellhead_p"],
        start="outlet",
        inlet_temperature=x["pump_t"],
        outlet_temperature=x["surface_t"],
        method="hagedorn_brown_modified",
        segments=min(max(int(depth / units.FT / 328.0), 1), 99),
    )
    assert traverse.complete
    return traverse.end_pressure


def _id(i: int, c: dict[str, Any]) -> str:
    x, out = c["inputs"], c["outputs"]
    tag = "-tagging" if out["error"] == 2 else "-not-pumping" if out["not_pumping"] else ""
    return f"{i}-{int(x['n_sections'])}taper-{'anch' if x['anchored'] else 'free'}{tag}"


# The reference closes a travelling valve above the standing valve on the chamber between
# the two valves, whatever the plunger does after it. rodlift closes it on the chamber of
# the pump with the standing valve lower when the plunger goes on below the valve from
# there (issue #493). One case has such a closing: in number 63 the valve closes for six
# steps, nine steps before the end of the second and last cycle, and a third cycle would
# begin below the standing valve. The polished-rod load of the case is then up to
# 6.4e-5 of the peak load from the reference, and every other number of the case within
# the tolerance. The entry is the case and the point of the card at which the valve
# closes.
SECOND_CLOSING = {63: 141}


@pytest.mark.parametrize(
    ("index", "case"), list(enumerate(CASES)), ids=[_id(i, c) for i, c in enumerate(CASES)]
)
def test_rodpump_matches_reference(index: int, case: dict[str, Any]) -> None:
    out, x = case["outputs"], case["inputs"]
    r = run_case(x)
    rtol, atol = tolerance("rodpump")
    # 0: a normal run (a pump through whose valves nothing goes is one, and is compared
    # like the rest); 2: the plunger passes the standing valve in the last cycle. The
    # cards and the envelope are then those of the same pump with the standing valve
    # lower by the distance passed, and are compared like those of any other run.
    assert out["error"] in (0, 2)
    tagging = out["error"] == 2
    assert r.status == (
        "pump_tagging" if tagging else "not_pumping" if out["not_pumping"] else "ok"
    )
    # Single-precision traverse in the reference.
    assert r.discharge_pressure == pytest.approx(out["discharge_pressure"], rel=rtol)
    load_scale = float(np.max(np.abs(out["surface_load"])))
    stroke = float(np.ptp(out["pump_position"])) or 1.0
    np.testing.assert_allclose(r.surface_position, out["surface_position"], rtol=0, atol=1e-6)
    closing = SECOND_CLOSING.get(index)
    np.testing.assert_allclose(
        r.surface_load[:closing], out["surface_load"][:closing], rtol=0, atol=rtol * load_scale
    )
    if closing is not None:
        # From the closing on, the chamber of the reference is the shorter one. The
        # departure is there, which says that the reference has not been given the rule,
        # and it is less than the tolerance once more.
        departure = np.max(np.abs(r.surface_load[closing:] - out["surface_load"][closing:]))
        assert rtol * load_scale < departure < 2.0 * rtol * load_scale
    np.testing.assert_allclose(
        r.pump_position, out["pump_position"], rtol=0, atol=rtol * stroke + atol
    )
    np.testing.assert_allclose(r.pump_load, out["pump_load"], rtol=0, atol=rtol * load_scale)
    # The envelope runs from the surface down and ends with the pump end. The reference
    # profile runs from the pump up and leaves the pump end out: ``[-2::-1]`` of ours.
    assert r.depth[-1] > r.depth[-2]
    assert r.min_load[-1] == pytest.approx(np.min(r.pump_load), rel=1e-9, abs=1e-6)
    assert r.max_load[-1] == pytest.approx(np.max(r.pump_load), rel=1e-9, abs=1e-6)
    # Same points in both: the depths differ only by the single precision of the reference
    # data (about 0.1 mm at 2 km), so they get an absolute tolerance in metres.
    np.testing.assert_allclose(r.depth[-2::-1], out["depth"], rtol=0, atol=1e-3, err_msg="depth")
    for key in ("min_load", "max_load"):
        np.testing.assert_allclose(getattr(r, key)[-2::-1], out[key], rtol=0,
                                   atol=rtol * load_scale + atol, err_msg=key)  # fmt: skip
    for key in ("min_stress", "max_stress"):
        scale = float(np.max(np.abs(out["max_stress"])))
        np.testing.assert_allclose(
            getattr(r, key)[-2::-1], out[key], rtol=0, atol=rtol * scale, err_msg=key
        )
    # The smallest valve spacing of the last cycle, negative when the plunger passes the
    # standing valve (and then the distance passed). A minimum over the steps of a
    # cycle: single-precision noise reaches a few micrometres.
    assert r.min_valve_spacing == pytest.approx(out["min_valve_spacing"], rel=rtol, abs=1e-5)
    assert (r.min_valve_spacing < 0.0) == tagging
    if tagging:
        # The pump as it is spaced cannot run like that: its stroke and its delivery have
        # no value (the reference gives zeros). Those of the pump with the spacing it
        # lacks, which is the pump that was simulated, are under names of their own.
        assert out["pump_displacement"] == out["liquid_rate"] == 0.0
        own = (r.pump_displacement, r.liquid_rate, r.pump_stroke, r.effective_pump_stroke)
        assert all(math.isnan(value) for value in own)
        # The fluid taken in is not compared with the stroke here: the runs have the
        # cycle count of the reference, their last cycle need not repeat the one
        # before, and the pump can then take in more than its stroke sweeps (issue
        # #214). test_pump_chamber.py holds what bounds it.
        assert r.respaced_pump_stroke > 0.0
        assert r.respaced_effective_pump_stroke >= 0.0
        assert r.respaced_liquid_rate >= 0.0
        assert (r.respaced_liquid_rate > 0.0) == (r.respaced_effective_pump_stroke > 0.0)
        return
    assert (r.respaced_pump_stroke, r.respaced_effective_pump_stroke, r.respaced_liquid_rate) == (
        r.pump_stroke,
        r.effective_pump_stroke,
        r.liquid_rate,
    )
    assert r.pump_displacement == pytest.approx(out["pump_displacement"], rel=rtol)
    # Gross stroke: the displacement over the plunger area and the pumping speed. The
    # effective stroke is a difference of two valve spacings, and the rate follows it:
    # their tolerances are those of the gross stroke and of the gross displacement.
    gross = out["pump_displacement"] * (60.0 / x["spm"]) / (math.pi * x["plunger_d"] ** 2 / 4.0)
    assert r.pump_stroke == pytest.approx(gross, rel=rtol)
    assert r.effective_pump_stroke == pytest.approx(
        out["effective_pump_stroke"], rel=rtol, abs=rtol * gross
    )
    assert r.liquid_rate == pytest.approx(
        out["liquid_rate"], rel=rtol, abs=rtol * out["pump_displacement"]
    )
