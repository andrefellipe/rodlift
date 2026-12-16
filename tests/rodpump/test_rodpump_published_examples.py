"""Rod-pump simulator against worked examples of Takacs (2015), *Sucker-Rod Pumping Handbook*.

* Example 4.12 is a predictive wave-equation calculation (the same kind of model as
  :func:`rodlift.rodpump.simulate`) for a conventional unit with damping factor 0.2.
* Examples 4.5 and 4.6 are API RP 11L calculations (chart correlations of an
  electric-analog model of a conventional unit, for which "normal downhole friction due
  to viscous damping is assumed", pp. 258-259). They give no damping, so the factor of
  the wave equation is a choice of this comparison: 0.1. The minimum polished-rod load
  and the polished-rod power follow the factor, and have a wider tolerance: the
  differences with 0.05, 0.1 and 0.2 are ``RP_11L_DIFFERENCES``, the table of
  ``docs/verification.md``, which a test of its own computes again.
* Examples 4.14 and 4.15 are volumetric efficiencies of the pump: the stock-tank liquid
  that a displaced volume holds when part of it is taken by leaked liquid (Eq. 4.91) or
  by free gas (Eq. 4.92), which is what :func:`rodlift.rodpump.surface_liquid_rate`
  computes.

All cases use the default (conventional-unit) polished-rod motion, the default grid of
the simulator (a time step of 5 ms), a fluid of the stated specific gravity, no annulus
viscosity (Gibbs damping only, as in the examples), and in the RP 11L cases the discharge
and intake pressures implied by the stated fluid level.

Takacs, G. (2015). *Sucker-Rod Pumping Handbook: Production Engineering Fundamentals
and Long-Stroke Rod Pumping*. Gulf Professional Publishing, Waltham, MA.
"""

from __future__ import annotations

import dataclasses
import warnings
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from rodlift import units
from rodlift.exceptions import RodliftWarning
from rodlift.pvt import BlackOil, PVTTable
from rodlift.rodpump import (
    Pump,
    RodPumpResult,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
    free_gas_fraction,
    simulate,
    surface_liquid_rate,
)

IN, FT, LBF, HP, PSI, ATM = 0.0254, 0.3048, 4.4482216152605, 745.69987, 6894.757, 101_325.0
BPD = 0.158987294928 / 86400.0
TUBING_ID, TUBING_OD = 2.441 * IN, 2.875 * IN


def _trapezoid(y: Any, x: Any) -> float:
    """Trapezoidal integral of y dx (NumPy renamed its own between 1.26 and 2.0)."""
    y, x = np.asarray(y, dtype=float), np.asarray(x, dtype=float)
    return float(np.sum(0.5 * (y[1:] + y[:-1]) * np.diff(x)))


def _fluid(sg: float) -> BlackOil:
    """Dead liquid of the given specific gravity: water with a trace of oil, or an oil
    where the liquid is lighter than water, which a water never is."""
    if sg < 1.0:
        return BlackOil(api=141.5 / sg - 131.5, gas_sg=0.7, gor=0.0)
    return BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.99, water_sg=sg)


def _run(
    rods: RodString, *, anchored: bool, plunger_in: float, stroke_in: float, spm: float,
    sg: float, damping: float, **kw: Any,
) -> tuple[RodPumpResult, float]:  # fmt: skip
    motion = SurfaceMotion(stroke_length=stroke_in * IN, strokes_per_minute=spm)
    tubing, pump = (
        Tubing(inner_diameter=TUBING_ID, outer_diameter=TUBING_OD, anchored=anchored),
        Pump(plunger_diameter=plunger_in * IN, dead_space=0.5),
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)  # gas properties of a dead liquid
        r = simulate(
            rods, tubing, pump, motion, _fluid(sg),
            pump_temperature=300.0, surface_temperature=300.0, damping_viscosity=0.0,
            damping_factor=damping, **kw,
        )  # fmt: skip
    assert r.status == "ok"
    prhp = abs(float(_trapezoid(r.surface_load, r.surface_position))) / motion.period / HP
    return r, prhp


@pytest.mark.slow
def test_example_4_12_predictive_cards() -> None:
    """Example 4.12 (Fig. 4.11): 6,000 ft, three tapers, 1.75 in plunger, 88 in x 8 SPM."""
    rods = RodString(
        (
            RodSection(length=2268 * FT, diameter=0.875 * IN),
            RodSection(length=2226 * FT, diameter=0.75 * IN),
            RodSection(length=1506 * FT, diameter=0.625 * IN),
        ),
        polished_rod_diameter=1.25 * IN,
    )
    r, prhp = _run(
        rods, anchored=True, plunger_in=1.75, stroke_in=88.0, spm=8.0, sg=1.0, damping=0.2,
        intake_pressure=ATM, wellhead_pressure=ATM,
    )  # fmt: skip
    hydraulic = r.pump_displacement * (r.discharge_pressure - ATM) / HP
    # Printed to the pound: 18,319 lb here, and about 18,340 lb on a grid 16 times finer.
    assert r.peak_polished_rod_load / LBF == pytest.approx(18_263, rel=0.01)
    assert r.minimum_polished_rod_load / LBF == pytest.approx(6_200, rel=0.05)  # Fig. 4.11
    assert prhp == pytest.approx(9.7, rel=0.03)
    assert hydraulic == pytest.approx(7.7, rel=0.03)
    assert 58.0 < np.ptp(r.pump_position) / IN < 62.0  # "slightly" below 62 in


# What the handbook prints for the two examples that it solves by API RP 11L: plunger
# stroke (in), pump displacement (bpd), peak and minimum polished-rod loads (lb) and
# polished-rod power (hp).
RP_11L = {
    "4.5": {"stroke": 101.8, "pd": 265.7, "pprl": 11_678, "mprl": 3_443, "prhp": 11.9},
    "4.6": {"stroke": 98.0, "pd": 178.5, "pprl": 15_661, "mprl": 5_834, "prhp": 12.8},
}

# rodlift against those numbers with three damping factors, percent, in the same order:
# the table of *The examples solved by API RP 11L* in ``docs/verification.md``.
RP_11L_DIFFERENCES = {
    ("4.5", 0.05): (-0.5, -0.1, -1.2, -3.2, -15.0),
    ("4.5", 0.1): (-1.7, -1.3, 0.9, -11.4, -5.7),
    ("4.5", 0.2): (-3.1, -2.6, 5.0, -25.7, 13.1),
    ("4.6", 0.05): (0.9, 0.9, 1.4, -6.0, -14.4),
    ("4.6", 0.1): (-0.3, -0.3, 2.7, -11.2, -4.6),
    ("4.6", 0.2): (-2.3, -2.3, 4.4, -17.0, 14.0),
}

VERIFICATION = Path(__file__).parents[2] / "docs" / "verification.md"


def _rp_11l(case: str, damping: float) -> dict[str, float]:
    """An example by API RP 11L as rodlift computes it with a damping factor, in the units
    of the handbook."""
    if case == "4.5":  # unanchored, three tapers, SG 0.95, level 4,800 ft of 5,000 ft
        depth, level, sg, whp, anchored, plunger = 5000.0, 4800.0, 0.95, 0.0, False, 1.5
        rods = RodString(
            (
                RodSection(length=0.423 * depth * FT, diameter=0.75 * IN),
                RodSection(length=0.404 * depth * FT, diameter=0.625 * IN),
                RodSection(length=0.173 * depth * FT, diameter=0.5 * IN),
            ),
            polished_rod_diameter=1.25 * IN,
        )
    else:  # anchored, two tapers, SG 1.0, level 7,000 ft of 7,500 ft, 100 psi WHP
        depth, level, sg, whp, anchored, plunger = 7500.0, 7000.0, 1.0, 100.0, True, 1.25
        rods = RodString(
            (
                RodSection(length=2850 * FT, diameter=0.75 * IN),
                RodSection(length=4650 * FT, diameter=0.625 * IN),
            ),
            polished_rod_diameter=1.25 * IN,
        )
    gradient = 0.433 * sg * PSI / FT  # Pa/m
    wellhead = ATM + whp * PSI
    r, prhp = _run(
        rods, anchored=anchored, plunger_in=plunger, stroke_in=120.0, spm=10.0, sg=sg,
        damping=damping, intake_pressure=ATM + gradient * (depth - level) * FT,
        wellhead_pressure=wellhead, discharge_pressure=wellhead + gradient * depth * FT,
    )  # fmt: skip
    net_stroke = r.pump_displacement / (np.pi * (plunger * IN) ** 2 / 4.0) * 60.0 / 10.0
    return {
        "stroke": net_stroke / IN,
        "pd": r.pump_displacement / BPD,
        "pprl": r.peak_polished_rod_load / LBF,
        "mprl": r.minimum_polished_rod_load / LBF,
        "prhp": prhp,
    }


@pytest.mark.parametrize("case", ["4.5", "4.6"])
@pytest.mark.slow
def test_api_rp_11l_examples(case: str) -> None:
    """With a damping factor of 0.1, which is not of the examples: they give none."""
    expected, got = RP_11L[case], _rp_11l(case, 0.1)
    assert got["stroke"] == pytest.approx(expected["stroke"], rel=0.02)
    assert got["pd"] == pytest.approx(expected["pd"], rel=0.02)
    assert got["pprl"] == pytest.approx(expected["pprl"], rel=0.04)
    assert got["prhp"] == pytest.approx(expected["prhp"], rel=0.08)
    # The minimum load follows the damping factor: with 0.1 it is lower than RP 11L's.
    assert got["mprl"] == pytest.approx(expected["mprl"], rel=0.15)
    assert got["mprl"] < expected["mprl"]


@pytest.mark.parametrize(("case", "damping"), list(RP_11L_DIFFERENCES))
@pytest.mark.slow
def test_the_examples_by_rp_11l_follow_the_damping_factor(case: str, damping: float) -> None:
    """The differences that ``docs/verification.md`` prints for three damping factors.

    The page prints them to 0.1 %, and each is held to that digit: within 0.06, which is
    half the digit and 0.01 for the arithmetic of another machine. When a change to the
    simulator moves one, the table of the page and ``RP_11L_DIFFERENCES`` move with it.
    """
    expected, got = RP_11L[case], _rp_11l(case, damping)
    differences = [100.0 * (got[name] / expected[name] - 1.0) for name in expected]
    assert differences == pytest.approx(RP_11L_DIFFERENCES[case, damping], abs=0.06)


@pytest.mark.skipif(not VERIFICATION.is_file(), reason="no docs folder")
def test_the_verification_page_has_the_differences_of_the_three_factors() -> None:
    """The table of *The examples solved by API RP 11L*, and what the page says of it."""
    text = VERIFICATION.read_text(encoding="utf-8")
    section = text.split("### The examples solved by API RP 11L", 1)[1].split("\n## ", 1)[0]
    rows = [line for line in section.splitlines() if line.startswith("| ")][1:]
    assert rows, "the table is not where the test looks for it"
    printed: dict[tuple[str, float], tuple[float, ...]] = {}
    case = ""
    for row in rows:
        first, damping, *cells = [cell.strip() for cell in row.strip("|").split("|")]
        case = first or case
        assert all(cell.endswith(" %") for cell in cells), row
        numbers = tuple(float(cell.removesuffix(" %").replace("−", "-")) for cell in cells)
        # A difference is printed with its sign, and the minus is the typographic one.
        assert [cell[0] for cell in cells] == ["−" if n < 0 else "+" for n in numbers], row
        printed[case, float(damping)] = numbers
    assert printed == RP_11L_DIFFERENCES

    # The sentences under the table, from its numbers.
    said = " ".join(section.split())
    stroke, displacement, peak, minimum, power = (
        {key: row[column] for key, row in RP_11L_DIFFERENCES.items()} for column in range(5)
    )
    cases = ("4.5", "4.6")
    assert "the pump displacement are within about 3 % of the printed values" in said
    assert round(max(abs(v) for v in (*stroke.values(), *displacement.values()))) == 3
    assert "the peak load within about 5 %" in said
    assert round(max(abs(v) for v in peak.values())) == 5
    assert "The minimum load is 3 to 6 % lower with 0.05" in said
    assert sorted(round(-minimum[case, 0.05]) for case in cases) == [3, 6]
    assert "11 % lower with 0.1" in said
    assert {round(-minimum[case, 0.1]) for case in cases} == {11}
    assert "17 to 26 % lower with 0.2" in said
    assert sorted(round(-minimum[case, 0.2]) for case in cases) == [17, 26]
    assert "The power is 14 to 15 % lower with 0.05" in said
    assert sorted(round(-power[case, 0.05]) for case in cases) == [14, 15]
    assert "13 to 14 % higher with 0.2" in said
    assert sorted(round(power[case, 0.2]) for case in cases) == [13, 14]
    # At each factor one of the two is more than 10 % away.
    assert "None of the three factors gives both as printed" in said
    assert all(max(abs(minimum[key]), abs(power[key])) > 10.0 for key in RP_11L_DIFFERENCES)


# --------------------------------------------------------------------------- #
# Volumetric efficiency of the pump (Sec. 4.5.3)
# --------------------------------------------------------------------------- #
def test_example_4_14_volumetric_efficiency_with_pump_leakage() -> None:
    """500 STB/d of oil and 100 of water, Bo = 1.05, Bw = 1.00, 58 bpd of leakage.

    Eq. 4.91: the pump displaces the oil, the water and the leaked liquid, 683 bpd, and
    its volumetric efficiency is 88 %; the same displacement without the leak would
    deliver 655.7 STB/d, 96 %.
    """
    # An oil whose volume factor is 1.05 with all its gas in solution, and water where
    # its volume factor is 1.00: at 71 °F and the pressure at which Gould's equation,
    # 1 + 1.2e-4 (T - 60) + 1e-6 (T - 60)² - 3.33e-6 p, gives 1 (433 psia).
    table = PVTTable(pressure=(1.0e6, 3.0e6), rs=(40.0, 40.0), bo=(1.05, 1.05), bubble_point=1.0e6)
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=40.0, water_cut=100 / 600, pvt_table=table)
    temperature = float(units.degf_to_k(71.0))
    pressure = float(units.psi_to_pa((1.2e-4 * 11.0 + 1.0e-6 * 11.0**2) / 3.33e-6))
    props = fluid.properties(pressure, temperature)
    assert float(props.bo) == 1.05
    assert float(props.bw) == pytest.approx(1.0, abs=1e-12)
    assert free_gas_fraction(fluid, pressure, temperature) == 0.0
    displacement = (500 * 1.05 + 100 * 1.00 + 58) * BPD
    assert displacement / BPD == pytest.approx(683.0)
    delivered = surface_liquid_rate(fluid, pressure, temperature, displacement - 58 * BPD)
    assert delivered / BPD == pytest.approx(600.0, rel=1e-9)
    assert delivered / displacement == pytest.approx(0.88, abs=0.005)
    without_leak = surface_liquid_rate(fluid, pressure, temperature, displacement)
    assert without_leak / BPD == pytest.approx(655.7, abs=0.05)
    assert without_leak / displacement == pytest.approx(0.96, abs=0.005)


def test_example_4_15_volumetric_efficiency_with_all_the_gas_pumped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """1,000 STB/d of oil, 100 of water, 100 scf/bbl of gas, 150 °F, 300 psi: 58.9 %.

    Eq. 4.92 with the fluid properties of the example gives its 58.9 % to the printed
    digits. With rodlift's own properties at 314.7 psia the result is 60.3 %: the example
    takes Standing's solution gas at 300 psi and in a shortened form (34.5 scf/STB,
    against 39.6), and a different z-factor (0.969 against 0.974).
    """
    oil, water, glr = 1000.0, 100.0, 100.0  # STB/d, STB/d, scf per bbl of liquid
    fluid = BlackOil(
        api=30.0,
        gas_sg=0.6,
        gor=float(units.scf_per_stb_to_m3_per_m3(glr * (oil + water) / oil)),
        water_cut=water / (oil + water),
    )
    pressure, temperature = 314.7 * PSI, float(units.degf_to_k(150.0))
    own = fluid.properties(pressure, temperature)
    efficiency = surface_liquid_rate(fluid, pressure, temperature, 1.0)
    assert efficiency == pytest.approx(0.603, abs=0.001)
    assert efficiency == pytest.approx(0.589, rel=0.03)
    assert units.m3_per_m3_to_scf_per_stb(float(own.rs)) == pytest.approx(39.6, abs=0.1)
    assert float(own.bo) == pytest.approx(1.053, abs=0.003)
    assert float(own.bw) == pytest.approx(1.018, abs=0.001)
    assert float(own.z) == pytest.approx(0.969, abs=0.006)

    # The example's own values: Rs = 34.5 scf/STB, Bo = 1.053, Bw = 1.018 and
    # Bg = 0.053 cu ft/scf (a ratio of volumes, the same number in m³/m³).
    printed = dataclasses.replace(
        own, rs=units.scf_per_stb_to_m3_per_m3(34.5), bo=1.053, bw=1.018, bg=0.053, rw=0.0
    )
    monkeypatch.setattr(BlackOil, "properties", lambda self, p, t: printed)
    assert surface_liquid_rate(fluid, pressure, temperature, 1.0) == pytest.approx(
        0.589, abs=0.0005
    )
    # The same number from the free-gas fraction: liquid volume over total volume, over
    # the liquid volume factor.
    liquid_fvf = (oil * 1.053 + water * 1.018) / (oil + water)
    gas = free_gas_fraction(fluid, pressure, temperature)
    assert gas == pytest.approx(0.382, abs=0.001)
    assert (1.0 - gas) / liquid_fvf == pytest.approx(0.589, abs=0.0005)
