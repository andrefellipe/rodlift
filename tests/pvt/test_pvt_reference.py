"""Compare the PVT layer against golden reference data (field units in the JSON)."""

from __future__ import annotations

import warnings
from collections import defaultdict
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest

from refdata import ReferenceBlackOil, assert_close, load_reference, tolerance
from rodlift import units as u
from rodlift.exceptions import CorrelationRangeWarning
from rodlift.pvt import (
    BlackOil,
    Correlations,
    FluidProperties,
    Separator,
    gas,
    liquid,
    oil,
    water,
)

FloatArr = np.ndarray[Any, np.dtype[np.float64]]


def _cases_by(dataset: str, key: str) -> dict[str, list[dict[str, Any]]]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for case in load_reference("pvt", dataset)["cases"]:
        groups[case[key]].append(case)
    return dict(groups)


def _col(cases: list[dict[str, Any]], section: str, name: str) -> FloatArr:
    return np.array([c[section][name] for c in cases], dtype=float)


def _sep(c: dict[str, Any]) -> Separator:
    return Separator(
        pressure=float(u.psi_to_pa(c["inputs"]["p_sep"])),
        temperature=float(u.degf_to_k(c["inputs"]["t_sep"])),
    )


# --------------------------------------------------------------------------- #
# Oil
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("method", sorted(_cases_by("solution_gor", "method")))
def test_solution_gor(method: oil.SolutionGORMethod) -> None:
    cases = _cases_by("solution_gor", "method")[method]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)  # cases past chart ends
        got = _solution_gor(cases, method)
    assert_close(got, _col(cases, "outputs", "rs"), *tolerance("solution_gor"), method)


def _solution_gor(cases: list[dict[str, Any]], method: oil.SolutionGORMethod) -> list[Any]:
    return [
        u.m3_per_m3_to_scf_per_stb(
            oil.solution_gor(
                u.psi_to_pa(c["inputs"]["p"]),
                u.degf_to_k(c["inputs"]["t"]),
                c["inputs"]["api"],
                c["inputs"]["gas_sg"],
                method=method,
                separator=_sep(c),
            )
        )
        for c in cases
    ]


@pytest.mark.parametrize("method", sorted(_cases_by("bubble_point", "method")))
def test_bubble_point(method: oil.BubblePointMethod) -> None:
    cases = _cases_by("bubble_point", "method")[method]
    got = [
        u.pa_to_psi(
            oil.bubble_point_pressure(
                u.scf_per_stb_to_m3_per_m3(c["inputs"]["rs"]),
                u.degf_to_k(c["inputs"]["t"]),
                c["inputs"]["api"],
                c["inputs"]["gas_sg"],
                method=method,
                separator=_sep(c),
            )
        )
        for c in cases
    ]
    assert_close(got, _col(cases, "outputs", "pb"), *tolerance("bubble_point"), method)


@pytest.mark.parametrize("method", sorted(_cases_by("oil_fvf", "method")))
def test_oil_fvf(method: oil.OilFVFMethod) -> None:
    cases = _cases_by("oil_fvf", "method")[method]
    got = [
        oil.saturated_oil_fvf(
            u.scf_per_stb_to_m3_per_m3(c["inputs"]["rs"]),
            u.degf_to_k(c["inputs"]["t"]),
            c["inputs"]["api"],
            c["inputs"]["gas_sg"],
            method=method,
            separator=_sep(c),
        )
        for c in cases
    ]
    assert_close(got, _col(cases, "outputs", "bo"), *tolerance("oil_fvf"), method)


@pytest.mark.parametrize("method", sorted(_cases_by("oil_compressibility", "method")))
def test_oil_compressibility(method: oil.OilCompressibilityMethod) -> None:
    cases = _cases_by("oil_compressibility", "method")[method]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        got = [
            u.per_pa_to_per_psi(
                oil.oil_compressibility(
                    u.psi_to_pa(c["inputs"]["p"]),
                    u.degf_to_k(c["inputs"]["t"]),
                    c["inputs"]["api"],
                    c["inputs"]["gas_sg"],
                    u.scf_per_stb_to_m3_per_m3(c["inputs"]["rs"]),
                    method=method,
                    separator=_sep(c),
                )
            )
            for c in cases
        ]
    assert_close(got, _col(cases, "outputs", "co"), *tolerance("oil_compressibility"), method)


def _visc_groups() -> dict[tuple[str, str, str], list[dict[str, Any]]]:
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for c in load_reference("pvt", "oil_viscosity")["cases"]:
        groups[(c["dead_method"], c["live_method"], c["undersaturated_method"])].append(c)
    return dict(groups)


@pytest.mark.parametrize("methods", sorted(_visc_groups()), ids="-".join)
def test_oil_viscosity(methods: tuple[str, str, str]) -> None:
    dead, live, under = methods
    cases = _visc_groups()[methods]
    mu_dead, mu = [], []
    for c in cases:
        x = c["inputs"]
        t = u.degf_to_k(x["t"])
        ref = (
            (float(u.degf_to_k(x["t1"])), float(u.cp_to_pa_s(x["vis1"]))),
            (float(u.degf_to_k(x["t2"])), float(u.cp_to_pa_s(x["vis2"]))),
        )
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", CorrelationRangeWarning)
            md = oil.dead_oil_viscosity(  # type: ignore[call-overload]
                t,
                x["api"],
                method=dead,
                pour_point=u.degc_to_k(x["pour_point"]),
                reference=ref,
            )
        ms = oil.live_oil_viscosity(  # type: ignore[call-overload]
            md,
            u.scf_per_stb_to_m3_per_m3(x["rs"]),
            method=live,
        )
        mo = oil.undersaturated_oil_viscosity(  # type: ignore[call-overload]
            ms,
            u.psi_to_pa(x["p"]),
            u.psi_to_pa(x["pb"]),
            method=under,
        )
        mu_dead.append(u.pa_s_to_cp(md))
        mu.append(u.pa_s_to_cp(mo))
    variant = dead if dead in ("astm_d341", "singh") else None
    rtol, atol = tolerance("oil_viscosity", variant)
    label = "/".join(methods)
    assert_close(mu_dead, _col(cases, "outputs", "mu_dead"), rtol, atol, label + " dead")
    assert_close(mu, _col(cases, "outputs", "mu"), rtol, atol, label)


# --------------------------------------------------------------------------- #
# Gas
# --------------------------------------------------------------------------- #
def test_z_factor_and_bg() -> None:
    cases = load_reference("pvt", "z_factor")["cases"]
    ppr, tpr = _col(cases, "inputs", "ppr"), _col(cases, "inputs", "tpr")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        z = np.asarray(gas.z_factor_dranchuk_abou_kassem(ppr, tpr))
    ref_z = _col(cases, "outputs", "z")
    sub = tpr <= 1.0
    assert sub.any()
    assert (~sub).any()
    assert_close(z[~sub], ref_z[~sub], *tolerance("z_factor"), "z, Tpr > 1")
    assert_close(z[sub], ref_z[sub], *tolerance("z_factor", "subcritical"), "z, Tpr <= 1")

    p, t = _col(cases, "inputs", "p"), _col(cases, "inputs", "t")
    bg = gas.gas_fvf(u.psi_to_pa(p), u.degf_to_k(t), ref_z)
    assert_close(bg, _col(cases, "outputs", "bg"), *tolerance("z_factor"), "Bg")


def test_gas_viscosity() -> None:
    cases = load_reference("pvt", "gas_viscosity")["cases"]
    mu = gas.gas_viscosity_lee(
        u.psi_to_pa(_col(cases, "inputs", "p")),
        u.degf_to_k(_col(cases, "inputs", "t")),
        _col(cases, "inputs", "gas_sg"),
        _col(cases, "inputs", "z"),
    )
    assert_close(u.pa_s_to_cp(mu), _col(cases, "outputs", "mu"), *tolerance("gas_viscosity"))


# --------------------------------------------------------------------------- #
# Water and liquid mixture
# --------------------------------------------------------------------------- #
def test_water_solubility_and_fvf() -> None:
    cases = load_reference("pvt", "water_rw_bw")["cases"]
    p = u.psi_to_pa(_col(cases, "inputs", "p"))
    t = u.degf_to_k(_col(cases, "inputs", "t"))
    sg = _col(cases, "inputs", "water_sg")
    rw = u.m3_per_m3_to_scf_per_stb(water.water_gas_solubility(p, t, sg))
    rtol, atol = tolerance("water_rw_bw")
    assert_close(rw, _col(cases, "outputs", "rw"), rtol, atol, "Rw")
    assert_close(water.water_fvf(p, t), _col(cases, "outputs", "bw"), rtol, atol, "Bw")


def test_water_viscosity() -> None:
    cases = load_reference("pvt", "water_viscosity")["cases"]
    t = _col(cases, "inputs", "t")
    sg = _col(cases, "inputs", "water_sg")
    # Eight of the cases are above the 320 °F of the chart, and all of them below the
    # minimum of the fit, up to which the fit is used as it is printed. Six are above a
    # gravity of 1.1882, where the solids pass the 24 % of Frick's chart.
    assert 320.0 < float(np.max(t)) < 373.0
    assert np.count_nonzero(sg > 1.1882) == 6
    with pytest.warns(CorrelationRangeWarning) as said:
        mu = water.water_viscosity(u.degf_to_k(t), sg)
    assert sorted(str(w.message)[:20] for w in said) == [
        "Van Wingen water vis",
        "the brine viscosity ",
    ]
    assert_close(u.pa_s_to_cp(mu), _col(cases, "outputs", "mu"), *tolerance("water_viscosity"))


@pytest.mark.parametrize("method", ["volumetric", "woelflin"])
def test_liquid_viscosity(method: liquid.LiquidViscosityMethod) -> None:
    cases = _cases_by("liquid_viscosity", "method")[method]
    mu = liquid.liquid_viscosity(
        u.cp_to_pa_s(_col(cases, "inputs", "mu_oil")),
        u.cp_to_pa_s(_col(cases, "inputs", "mu_water")),
        _col(cases, "inputs", "water_fraction"),
        method=method,
    )
    assert_close(
        u.pa_s_to_cp(mu), _col(cases, "outputs", "mu"), *tolerance("liquid_viscosity"), method
    )


def test_surface_tension() -> None:
    cases = load_reference("pvt", "surface_tension")["cases"]
    sigma = liquid.liquid_surface_tension(
        u.psi_to_pa(_col(cases, "inputs", "p")),
        u.degf_to_k(_col(cases, "inputs", "t")),
        _col(cases, "inputs", "api"),
        _col(cases, "inputs", "water_fraction"),
    )
    assert_close(
        np.asarray(sigma) * 1e3, _col(cases, "outputs", "sigma"), *tolerance("surface_tension")
    )


# --------------------------------------------------------------------------- #
# Black-oil model (end to end)
# --------------------------------------------------------------------------- #
def _fluid_key(c: dict[str, Any]) -> str:
    return repr(sorted((k, repr(v)) for k, v in c["fluid"].items()))


def _black_oil_groups() -> list[list[dict[str, Any]]]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in load_reference("pvt", "black_oil")["cases"]:
        groups[_fluid_key(c)].append(c)
    return list(groups.values())


_FIELD_CONVERSIONS: dict[str, Callable[[FluidProperties], Any]] = {
    "pb": lambda p: u.pa_to_psi(p.bubble_point),
    "rs": lambda p: u.m3_per_m3_to_scf_per_stb(p.rs),
    "bo": lambda p: p.bo,
    "co": lambda p: u.per_pa_to_per_psi(p.oil_compressibility),
    "mu_dead": lambda p: u.pa_s_to_cp(p.dead_oil_viscosity),
    "mu_oil": lambda p: u.pa_s_to_cp(p.oil_viscosity),
    "rw": lambda p: u.m3_per_m3_to_scf_per_stb(p.rw),
    "bw": lambda p: p.bw,
    "mu_water": lambda p: u.pa_s_to_cp(p.water_viscosity),
    "free_gas_sg": lambda p: p.free_gas_sg,
    "dissolved_gas_sg": lambda p: p.dissolved_gas_sg,
    "z": lambda p: p.z,
    "bg": lambda p: p.bg,
    "mu_gas": lambda p: u.pa_s_to_cp(p.gas_viscosity),
}
_GAS_FIELDS = {"z", "bg", "mu_gas"}
_SKIPPED_WITHOUT_GAS = _GAS_FIELDS


@pytest.mark.parametrize(
    "cases", _black_oil_groups(), ids=lambda cs: cs[0]["fluid"]["correlations"]["solution_gor"]
)
def test_black_oil(cases: list[dict[str, Any]]) -> None:
    f = cases[0]["fluid"]
    kwargs: dict[str, Any] = {
        "api": f["api"],
        "gas_sg": f["gas_sg"],
        "gor": float(u.scf_per_stb_to_m3_per_m3(f["gor"])),
        "water_cut": f["water_cut"],
        "water_sg": f["water_sg"],
        "y_n2": f["y_n2"],
        "y_co2": f["y_co2"],
        "y_h2s": f["y_h2s"],
        "separator": Separator(
            pressure=float(u.psi_to_pa(f["p_sep"])), temperature=float(u.degf_to_k(f["t_sep"]))
        ),
        "correlations": Correlations(**f["correlations"]),
    }
    p = u.psi_to_pa(_col(cases, "inputs", "p"))
    t = u.degf_to_k(_col(cases, "inputs", "t"))
    # The reference's oil volume above the bubble point; rodlift's own is checked below.
    props = ReferenceBlackOil(**kwargs).properties(p, t)
    rtol, atol = tolerance("black_oil")
    saturated = np.asarray(props.bubble_point) > np.asarray(p)
    for name, conv in _FIELD_CONVERSIONS.items():
        if f["gor"] <= 0.0 and name in _SKIPPED_WITHOUT_GAS:
            continue
        got = np.asarray(conv(props), dtype=float)
        ref = _col(cases, "outputs", name)
        if name == "co":  # only defined above the bubble point
            mask = ~saturated & (f["gor"] > 0.0)
            got, ref = got[mask], ref[mask]
        assert_close(got, ref, rtol, atol, name)
    if f["gor"] > 0.0 and f["correlations"]["oil_compressibility"] == "vazquez_beggs":
        # With co = A/p the reference's Bo = Bob exp[co (pb - p)] gives Bob, and rodlift
        # compresses it by the integral of co from the bubble point, where co is not
        # taken below the compressibility of the gas-free oil: Bo = Bob (pb/p)^A up to
        # the pressure at which A/p has fallen to it, and Bob (pb/u)^A exp[-c (p - u)]
        # beyond that pressure u.
        above = ~saturated
        x = _col(cases, "inputs", "p")[above]  # psia
        pb, co, bo = (_col(cases, "outputs", name)[above] for name in ("pb", "co", "bo"))
        assert np.all(pb >= 126.0 + 14.696)  # no oil joined to the gas-free one here
        a = np.maximum(co * x, 0.0)
        gas_free = oil.dead_oil_compressibility(np.asarray(t)[above], f["api"])
        dead = np.asarray(u.per_pa_to_per_psi(gas_free))
        meets = np.clip(a / dead, pb, x)
        compression = a * np.log(meets / pb) + dead * (x - meets)
        integrated = bo * np.exp(-compression - co * (pb - x))
        own = np.asarray(BlackOil(**kwargs).properties(p, t).bo, dtype=float)[above]
        assert_close(own, integrated, rtol, atol, "bo of rodlift")
