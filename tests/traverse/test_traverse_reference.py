"""Compare pressure traverses with golden reference data (field units in the JSON)."""

from __future__ import annotations

import math
import warnings
from typing import Any

import numpy as np
import pytest

from refdata import PATTERNS, ReferenceBlackOil, load_reference, tolerance
from rodlift import units as u
from rodlift.exceptions import RodliftWarning
from rodlift.pvt import Correlations, Separator
from rodlift.traverse import Pipe, TraverseResult, pressure_traverse

CASES = load_reference("traverse", "gradient_traverse")["cases"]
GAS_END = load_reference("traverse", "gas_end_traverse")["cases"]
"""Wet gas: a no-slip liquid fraction at or below 0.001 in all or part of the pipe."""
P_ATM = u.pa_to_psi(u.P_STANDARD)


def _run(x: dict[str, Any]) -> TraverseResult:
    bsw = x["bsw"] / 100.0
    fluid = ReferenceBlackOil(  # the reference's oil volume above the bubble point
        api=x["api"],
        gas_sg=x["sgg"],
        gor=float(u.scf_per_stb_to_m3_per_m3(x["rgl"] / (1.0 - bsw))),
        water_cut=bsw,
        water_sg=x["sgw"],
        y_n2=x["yn2"],
        y_co2=x["yco2"],
        y_h2s=x["yh2s"],
        separator=Separator(
            pressure=float(u.psi_to_pa(x["psep"])), temperature=float(u.degf_to_k(x["tsep"]))
        ),
        correlations=Correlations(**x["correlations"]),
    )
    pipe = Pipe.straight(
        length=x["comp"] * u.FT,
        inclination=math.radians(x["angv"]),
        diameter=x["dtub"] * u.INCH,
        roughness=x["e"] * u.FT,
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        return pressure_traverse(
            pipe,
            fluid,
            liquid_rate=x["ql"] * u.BBL / 86400.0,
            pressure=float(u.psi_to_pa(x["pic"] + P_ATM)),
            inlet_temperature=float(u.degf_to_k(x["tbase"])),
            outlet_temperature=float(u.degf_to_k(x["ttopo"])),
            start=x["start"],
            method=x["method"],
            segments=x["segments"],
            temperature_model=x["temperature_model"],
            liquid_viscosity_method=x["liquid_viscosity_method"],
            liquid_density_method=x["liquid_density_method"],
            flanigan_rise=x["sumh"] * u.FT if x["flanigan"] else 0.0,
            flow_patterns=True,
            tolerance=1e-10,
        )


def _id(case: dict[str, Any]) -> str:
    x = case["inputs"]
    return f"{x['method']}-{x['start']}-{x['angv']:.0f}deg"


@pytest.mark.parametrize(
    "case",
    [
        # Dukler's chart holdup is iterated in every segment: the slowest method.
        pytest.param(c, id=_id(c), marks=[pytest.mark.slow] * (c["inputs"]["method"] == "dukler"))
        for c in CASES
    ]
    + [pytest.param(c, id=f"gas-end-{_id(c)}-{i % 2}") for i, c in enumerate(GAS_END)],
)
def test_traverse_matches_reference(case: dict[str, Any]) -> None:
    x, out = case["inputs"], case["outputs"]
    nodes = out["nodes"]
    whole = x["segments"] + 1  # the nodes of a traverse that reached the other end
    r = _run(x)
    if out["iexit"] == 0:
        # The reference reached the other end of the pipe. So does rodlift, and says so.
        assert len(nodes) == whole
        assert r.status == "ok"
        assert r.complete
    else:
        nodes = nodes[:-1]  # last node is an extrapolation to zero pressure
        # The reference stops as soon as a *trial* pressure drops below atmospheric;
        # rodlift only stops if the converged pressure does. Either it stopped too, or
        # it reached the end barely above atmospheric.
        assert r.status == "below_atmospheric" or (
            r.status == "ok" and r.end_pressure < 3 * u.P_STANDARD
        )
    # Every node of the reference is compared, and a traverse that has fewer has failed
    # here: one that reached the end has them all, and one that stopped did not stop
    # before the reference did (#535).
    if r.status == "ok":
        assert len(r.pressure) == whole
    assert len(r.pressure) >= len(nodes)
    n = len(nodes)
    # The reference lists its nodes as it marches; the result runs from the inlet.
    march = slice(None) if r.start == "inlet" else slice(None, None, -1)
    rtol, atol = tolerance("traverse")
    p_ref = np.array([nd["p"] for nd in nodes]) + P_ATM
    p_got = u.pa_to_psi(r.pressure[march][:n])
    # Pressure: relative to the total pressure change, so that accumulated float32
    # differences over the traverse are judged against the quantity of interest.
    dp_total = max(abs(p_ref[-1] - p_ref[0]), 1.0)
    err = np.abs(p_got - p_ref)
    assert np.all(err <= atol + rtol * dp_total), (
        f"pressure: max error {err.max():.4g} psi of total change {dp_total:.4g} psi"
    )
    t_ref = np.array([nd["t"] for nd in nodes])
    np.testing.assert_allclose(u.k_to_degf(r.temperature[march][:n]), t_ref, atol=1e-3, err_msg="T")
    hl_ref = np.array([nd["hl"] for nd in nodes[1:]])
    np.testing.assert_allclose(r.holdup[march][: n - 1], hl_ref, atol=50 * rtol, err_msg="holdup")
    assert r.pattern is not None
    pat_ref = [nd["pattern"] for nd in nodes[1:]]
    mismatched = sum(
        a is not PATTERNS[b] for a, b in zip(r.pattern[march][: n - 1], pat_ref, strict=True)
    )
    assert mismatched <= 1, f"flow pattern differs in {mismatched} segments"
