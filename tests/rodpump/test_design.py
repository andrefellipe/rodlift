"""Rod-string and pumping-unit design checks: API RP 11BR, Takacs (2015), API Spec 11E."""

from __future__ import annotations

import math
import time
import warnings
from collections.abc import Sequence

import numpy as np
import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st

from rodlift import units
from rodlift.exceptions import InvalidInputError, RodliftWarning
from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    ROD_GRADE_TENSILE_STRENGTH,
    SERVICE_FACTORS,
    CrankCounterbalance,
    DiagnosticResult,
    Pump,
    PumpingUnit,
    RodPumpResult,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
    UnitRating,
    check_pumping_unit,
    critical_pumping_speed,
    diagnose,
    goodman_allowable_stress,
    optimum_counterbalance,
    parse_unit_designation,
    reducer_rating_speed,
    rod_string_loading,
    simulate,
    torque_analysis,
)
from rodlift.rodpump.design import GoodmanMethod

PSI, IN, FT = units.PSI, units.INCH, units.FT
LBF = 4.4482216152605
INLB = LBF * IN
T_D = ROD_GRADE_TENSILE_STRENGTH["D"]


def sa_psi(
    smin_psi: float, sf: float = 1.0, t: float = T_D, method: GoodmanMethod = "api"
) -> float:
    return (
        float(goodman_allowable_stress(smin_psi * PSI, t, service_factor=sf, method=method)) / PSI
    )


# --- Modified Goodman diagram ------------------------------------------------------------
def test_grades_and_service_factors() -> None:
    """API Spec 11B minimum tensile strengths and Brown's Table 3.14, as given by Takacs."""
    assert {k: round(v / PSI) for k, v in ROD_GRADE_TENSILE_STRENGTH.items()} == {
        "K": 90_000,
        "C": 90_000,
        "D": 115_000,
    }
    assert dict(SERVICE_FACTORS["C"]) == {
        "noncorrosive": 1.0,
        "salt_water": 0.65,
        "hydrogen_sulfide": 0.5,
    }
    assert dict(SERVICE_FACTORS["D"]) == {
        "noncorrosive": 1.0,
        "salt_water": 0.9,
        "hydrogen_sulfide": 0.7,
    }


def test_takacs_example_3_8() -> None:
    """1 in Grade D rods in salt water: S_a = 36,000 psi; 32,040 psi with slimhole couplings.

    The book rounds the stresses to S_max = 33,500 and S_min = 20,000 psi (loads 26,300
    and 15,700 lb over 0.785 in²); the full-size couplings pass, the slimhole ones fail.
    """
    assert sa_psi(20_000.0, sf=SERVICE_FACTORS["D"]["salt_water"]) == pytest.approx(36_000.0)
    rods = RodString((RodSection(length=1000.0, diameter=1.0 * IN),), polished_rod_diameter=IN)
    result = _envelope(np.array([1000.0, 0.0]), 15_700.0 * LBF, 26_300.0 * LBF)
    full = rod_string_loading(result, rods, service_factor=0.9)
    slim = rod_string_loading(result, rods, service_factor=0.9, derating=0.89)
    # Exact area 0.7854 in² instead of the book's 0.785: 33,486 and 19,990 psi.
    assert full.max_stress[0] / PSI == pytest.approx(33_500.0, rel=1e-3)
    assert full.allowable_stress[0] / PSI == pytest.approx(36_000.0, rel=1e-3)
    assert slim.allowable_stress[0] / PSI == pytest.approx(32_040.0, rel=1e-3)
    assert full.passed == (True,)
    assert full.ok
    assert slim.passed == (False,)
    assert not slim.ok
    assert full.loading_percent[0] == pytest.approx(100 * 33_486 / 35_994, rel=1e-3)


def test_api_rp_11br_section_4() -> None:
    """API RP 11BR (8th ed., 1989), Section 4, p. 10: the example of 4.4 and Fig. 4.1.

    Grade C rods with a minimum tensile strength of 90,000 psi (620 N/mm²) and a minimum
    stress of 15,000 psi (103 N/mm²): formula 2 gives 30,938 psi (213 N/mm²), which the
    document turns into the load of four sizes of rod with the areas that it prints.
    """
    strength = ROD_GRADE_TENSILE_STRENGTH["C"]
    assert strength / PSI == pytest.approx(90_000.0)
    allowable = sa_psi(15_000.0, t=strength)
    assert allowable == pytest.approx(30_937.5)  # printed as 30,938
    for area, load in ((0.307, 9_498), (0.442, 13_675), (0.601, 18_594), (0.785, 24_286)):
        # 5/8, 3/4, 7/8 and 1 in; the document multiplies the rounded stress.
        assert allowable * area == pytest.approx(load, abs=1.0)
    megapascal = 1.0e6  # 1 N/mm²
    metric = goodman_allowable_stress(103.0 * megapascal, 620.0 * megapascal)
    assert float(metric) / megapascal == pytest.approx(213.0, abs=0.1)
    # "The above values should then be adjusted by an appropriate service factor."
    assert sa_psi(15_000.0, sf=0.65, t=strength) == pytest.approx(0.65 * allowable)
    # Fig. 4.1: the line of S_A starts at T/4, rises by M = 0.5625, and meets the line of
    # the minimum stress at T/1.75, where the allowable range of formula 3 is spent.
    assert sa_psi(0.0, t=strength) == pytest.approx(90_000.0 / 4.0)
    assert sa_psi(1_000.0, t=strength) - sa_psi(0.0, t=strength) == pytest.approx(562.5)
    apex = 90_000.0 / 1.75
    assert sa_psi(apex, t=strength) - apex == pytest.approx(0.0, abs=1e-6)


# Takacs (2015) Exhibits 3.3, 3.4 and 3.6 (Examples 3.11, 3.12, 3.14): Grade D, SF = 0.9;
# per taper the printed minimum, maximum and allowable stress (psi) and the "SF" column,
# which is the actual service factor of Eq. 3.43. Printed to the psi and 4 decimals.
EXHIBITS = [
    (16_639, 29_220, 34_298, 0.7667),
    (12_079, 27_253, 31_990, 0.7667),
    (5_093, 24_240, 28_453, 0.7667),
    (15_296, 29_133, 33_619, 0.7799),
    (12_755, 28_018, 32_332, 0.7799),
    (9_630, 26_647, 30_750, 0.7799),
    (5_694, 24_920, 28_758, 0.7799),
    (12_230, 28_981, 32_067, 0.8134),
    (9_192, 27_559, 30_528, 0.8125),
    (4_536, 25_379, 28_171, 0.8108),
]


@pytest.mark.parametrize(("smin", "smax", "allow", "sf_act"), EXHIBITS)
def test_takacs_design_exhibits(smin: float, smax: float, allow: float, sf_act: float) -> None:
    sa = sa_psi(smin, sf=0.9)
    assert sa == pytest.approx(allow, abs=1.0)
    assert smax / (sa / 0.9) == pytest.approx(sf_act, abs=1e-4)


# Exhibit 3.5 (Neely's method, Example 3.13): S_min, S_max, modified stress, actual SF.
@pytest.mark.parametrize(
    ("smin", "smax", "smod", "sf_act"),
    [
        (12_590, 29_149, 22_067, 0.8135),
        (7_569, 26_250, 21_993, 0.7953),
        (1_696, 22_987, 22_033, 0.7739),
    ],
)
def test_takacs_exhibit_3_5(smin: float, smax: float, smod: float, sf_act: float) -> None:
    # Neely's modified stress (Eq. 3.33) is S_max less the SF = 1 line's slope term.
    assert smax - (sa_psi(smin) - sa_psi(0.0)) == pytest.approx(smod, abs=1.0)
    assert smax / sa_psi(smin) == pytest.approx(sf_act, abs=1e-4)


@pytest.mark.parametrize(
    ("method", "t_psi", "apex"),
    [
        ("api", 115_000.0, 1 / 1.75),
        ("high_strength", 140_000.0, 1 / 1.75),
        ("premium_connection", 125_000.0, 1 / 1.4375),
    ],
)
def test_goodman_line_identities(method: GoodmanMethod, t_psi: float, apex: float) -> None:
    """Intercepts of Takacs Eqs. 3.21-3.23 and where the SF = 1 line meets S_max = S_min."""
    t = t_psi * PSI
    divisor = {"api": 4.0, "high_strength": 2.8, "premium_connection": 2.3}[method]
    assert sa_psi(0.0, t=t, method=method) == pytest.approx(t_psi / divisor, rel=1e-12)
    s = apex * t_psi
    assert sa_psi(s, t=t, method=method) == pytest.approx(s, rel=1e-12)


def test_goodman_vectorised_and_validated() -> None:
    smin = np.array([0.0, 10_000.0, 20_000.0]) * PSI
    sa = goodman_allowable_stress(smin, T_D)
    assert isinstance(sa, np.ndarray)
    assert np.diff(sa) / PSI == pytest.approx([5625.0, 5625.0])
    assert isinstance(goodman_allowable_stress(0.0, T_D), float)
    with pytest.raises(ValueError, match="positive"):
        goodman_allowable_stress(0.0, T_D, service_factor=0.0)
    with pytest.raises(ValueError, match="unknown method"):
        goodman_allowable_stress(0.0, T_D, method="west")  # type: ignore[call-overload]


@given(
    smin=st.floats(-20e3, 80e3),
    ds=st.floats(1.0, 50e3),
    sf=st.floats(0.3, 1.2),
    dsf=st.floats(0.01, 0.5),
    method=st.sampled_from(["api", "high_strength", "premium_connection"]),
)
def test_allowable_stress_increases(
    smin: float, ds: float, sf: float, dsf: float, method: GoodmanMethod
) -> None:
    """S_a increases with the minimum stress and with the service factor."""
    base = sa_psi(smin, sf, method=method)
    assert sa_psi(smin + ds, sf, method=method) > base
    if base > 0.0:
        assert sa_psi(smin, sf + dsf, method=method) > base


def _envelope(
    depth: np.ndarray,
    lo: float | np.ndarray,
    hi: float | np.ndarray,
    effective: np.ndarray | None = None,
) -> RodPumpResult:
    """A RodPumpResult carrying only load envelopes (pump end first)."""
    n = len(depth)
    lo_a = np.broadcast_to(np.asarray(lo, dtype=float), (n,)).copy()
    hi_a = np.broadcast_to(np.asarray(hi, dtype=float), (n,)).copy()
    zeros = np.zeros(4)
    return RodPumpResult(
        surface_position=zeros, surface_load=zeros, pump_position=zeros, pump_load=zeros,
        depth=depth, min_load=lo_a, max_load=hi_a, min_stress=lo_a, max_stress=hi_a,
        min_valve_spacing=0.0, pump_displacement=0.0, liquid_rate=0.0, discharge_pressure=0.0,
        min_effective_load=effective,
    )  # fmt: skip


def test_tapered_string_sections_and_validation() -> None:
    rods = RodString(
        (
            RodSection(length=400.0, diameter=0.875 * IN),
            RodSection(length=600.0, diameter=0.75 * IN),
        ),
        polished_rod_diameter=1.25 * IN,
    )
    # Loads falling linearly from the surface; the junction node appears twice, as in
    # simulate() (pump end first).
    depth = np.array([1000.0, 700.0, 400.0, 400.0, 200.0, 0.0])
    hi = 20_000.0 * LBF * (1.0 - 0.6 * depth / 1000.0)
    lo = 0.5 * hi
    res = rod_string_loading(_envelope(depth, lo, hi), rods, tensile_strength=[T_D, T_D])
    assert res.top_depth == pytest.approx([0.0, 400.0])
    for k, sec in enumerate(rods.sections):
        top = 20_000.0 * LBF * (1.0 - 0.6 * res.top_depth[k] / 1000.0)
        assert res.max_stress[k] == pytest.approx(top / sec.area)  # the top is critical
        sa = goodman_allowable_stress(0.5 * top / sec.area, T_D)
        assert res.loading_percent[k] == pytest.approx(100.0 * top / sec.area / sa)
    assert res.in_compression == (False, False)
    # The same loads given surface first, as diagnose() does, give the same result.
    diag = DiagnosticResult(
        pump_position=np.zeros(2), pump_load=np.zeros(2), depth=depth[::-1], min_load=lo[::-1],
        max_load=hi[::-1], min_stress=lo[::-1], max_stress=hi[::-1], damping_coefficient=0.0,
        polished_rod_power=0.0, pump_power=0.0,
    )  # fmt: skip
    assert rod_string_loading(diag, rods).loading_percent == pytest.approx(res.loading_percent)
    # Compression at the pump end is reported and fails the check.
    lo_c = lo.copy()
    lo_c[0] = -500.0 * LBF
    comp = rod_string_loading(_envelope(depth, lo_c, hi), rods)
    assert comp.in_compression == (False, True)
    assert not comp.ok
    with pytest.raises(ValueError, match="one value per rod section"):
        rod_string_loading(_envelope(depth, lo, hi), rods, derating=[0.9])
    with pytest.raises(ValueError, match="lengths differ"):
        rod_string_loading(_envelope(depth * 2.0, lo, hi), rods)


def test_each_section_takes_the_point_on_its_own_side_of_a_shoulder() -> None:
    """A change of diameter appears twice in the envelope, with two different loads.

    simulate() gives the load just below the shoulder and the load just above it, which
    differ by the fluid pressure on the shoulder: by kilonewtons at the top of sinker
    bars. Each section is checked with the load in its own rods.
    """
    rods = RodString(
        (RodSection(length=400.0, diameter=0.75 * IN), RodSection(length=600.0, diameter=1.5 * IN)),
        polished_rod_diameter=1.25 * IN,
    )
    top, bars = rods.sections
    depth = np.array([1000.0, 700.0, 400.0, 400.0, 200.0, 0.0])  # pump end first
    lo = np.array([1.0, 2.0, 3.0, 13.0, 14.0, 15.0]) * 1e3
    # The load above the shoulder (index 3) is the larger one: taking it for the bars
    # would give 40 kN at their top instead of 30 kN.
    hi = np.array([10.0, 20.0, 30.0, 40.0, 39.0, 38.0]) * 1e3
    res = rod_string_loading(_envelope(depth, lo, hi), rods)
    assert res.max_stress == pytest.approx([40e3 / top.area, 30e3 / bars.area], rel=1e-15)
    assert res.min_stress == pytest.approx([13e3 / top.area, 3e3 / bars.area], rel=1e-15)
    # The load below the shoulder (index 2) is the larger one: taking it for the rods
    # above would give 50 kN at their bottom instead of 40 kN.
    hi[2] = 50e3
    res = rod_string_loading(_envelope(depth, lo, hi), rods)
    assert res.max_stress == pytest.approx([40e3 / top.area, 50e3 / bars.area], rel=1e-15)
    # The compression flag follows the same rule, in either order of the points.
    for index, expected in ((2, (False, True)), (3, (True, False))):
        effective = lo.copy()
        effective[index] = -1.0e3
        pump_first = _envelope(depth, lo, hi, effective)
        surface_first = _envelope(depth[::-1], lo[::-1], hi[::-1], effective[::-1])
        assert rod_string_loading(pump_first, rods).in_compression == expected
        assert rod_string_loading(surface_first, rods).in_compression == expected
    # An envelope with a single point at the shoulder, as one built by hand may have:
    # that point counts for both sections.
    once = [0, 1, 2, 4, 5]
    res = rod_string_loading(_envelope(depth[once], lo[once], hi[once]), rods)
    assert res.max_stress == pytest.approx([50e3 / top.area, 50e3 / bars.area], rel=1e-15)


# --- Compression: effective load ---------------------------------------------------------
TWO_TAPERS = RodString(
    (RodSection(length=600.0, diameter=0.875 * IN), RodSection(length=900.0, diameter=0.75 * IN)),
    polished_rod_diameter=1.25 * IN,
)
DEAD_OIL = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.4)


def _pumped(
    tubing_id: float,
    tubing_od: float,
    plunger: float,
    motion: SurfaceMotion,
    viscosity: float,
    discharge_pressure: float | None = None,
) -> RodPumpResult:
    r = simulate(
        TWO_TAPERS,
        Tubing(inner_diameter=tubing_id * IN, outer_diameter=tubing_od * IN, anchored=True),
        Pump(plunger_diameter=plunger * IN, dead_space=0.5),
        motion,
        DEAD_OIL,
        intake_pressure=1.5e6,
        wellhead_pressure=1.0e6,
        pump_temperature=340.0,
        surface_temperature=300.0,
        damping_viscosity=viscosity,
        discharge_pressure=discharge_pressure,
        points_per_cycle=400,
    )
    assert r.status == "ok"
    return r


def test_hydrostatic_load_on_the_rod_end_is_not_compression() -> None:
    """A healthy design: the true load at the bottom is negative, the effective load is not.

    On the downstroke the travelling valve is open and the bottom rod carries minus the
    discharge pressure (gauge) times its area, about -4.3 kN here, which used to be
    reported as compression and made every design fail.
    """
    r = _pumped(2.441, 2.875, 1.75, SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0), 0.01)
    area = TWO_TAPERS.sections[-1].area
    assert r.min_load[-1] == pytest.approx(-(r.discharge_pressure - units.P_STANDARD) * area)
    assert r.min_load[-1] < -4.0e3
    check = rod_string_loading(r, TWO_TAPERS)
    assert check.in_compression == (False, False)
    assert check.ok
    assert check.min_stress[1] * area > 0.0  # the most loaded point is the top of the taper
    # The effective load at the pump end is the fluid load on the plunger: never negative,
    # and exactly zero while the travelling valve is open.
    assert r.min_effective_load is not None
    assert r.min_effective_load.shape == r.min_load.shape
    assert r.min_effective_load[-1] == 0.0
    assert np.min(r.min_effective_load) == 0.0
    # Above the pump it is the true load plus the tubing pressure (gauge, like the loads)
    # on the rod section.
    k = int(np.argmin(np.abs(r.depth - 1200.0)))
    pressure = 1.0e6 + (r.discharge_pressure - 1.0e6) * r.depth[k] / TWO_TAPERS.length
    assert r.min_effective_load[k] == pytest.approx(
        r.min_load[k] + (pressure - units.P_STANDARD) * area
    )
    # The Goodman check itself is as before: true stresses, also where they are negative.
    by_true_load = rod_string_loading(_envelope(r.depth, r.min_load, r.max_load), TWO_TAPERS)
    for name in ("max_stress", "min_stress", "allowable_stress", "loading_percent"):
        np.testing.assert_array_equal(getattr(check, name), getattr(by_true_load, name))
    assert by_true_load.in_compression == (False, True)  # no pressure known: true load


def test_effective_compression_is_reported() -> None:
    """A large plunger pumped fast in a viscous oil: the rods are pushed down the hole.

    The drag on the falling rods exceeds their buoyant weight along the bottom taper, so
    its effective load turns negative well above the pump (the pump end itself stays at
    zero), and the design fails although the Goodman loading is evaluated as usual.
    """
    fast = SurfaceMotion(stroke_length=3.0, strokes_per_minute=12.0)
    r = _pumped(2.992, 3.5, 2.25, fast, 0.4, discharge_pressure=15.18e6)
    assert r.min_effective_load is not None
    assert r.min_effective_load[-1] == 0.0
    worst = int(np.argmin(r.min_effective_load))
    assert r.min_effective_load[worst] < -300.0
    assert 600.0 < r.depth[worst] < 1500.0
    check = rod_string_loading(r, TWO_TAPERS)
    assert check.in_compression == (False, True)
    assert not check.ok


def test_diagnosed_card_carries_the_effective_load() -> None:
    r = _pumped(2.441, 2.875, 1.75, SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0), 0.01)
    d = diagnose(
        TWO_TAPERS, r.surface_position, r.surface_load, strokes_per_minute=8.0,
        discharge_pressure=r.discharge_pressure, wellhead_pressure=1.0e6,
    )  # fmt: skip
    assert d.min_effective_load is not None
    # Gauge pressure of the linear tubing profile at each point (surface first), on the
    # area of its rod: the change of diameter at 600 m appears twice, above and below.
    gauge = 1.0e6 + (r.discharge_pressure - 1.0e6) * d.depth / TWO_TAPERS.length - 101_325.0
    (shoulder,) = np.flatnonzero(np.diff(d.depth) == 0.0)
    assert d.depth[shoulder] == pytest.approx(600.0)
    area = np.where(
        np.arange(d.depth.size) <= shoulder,
        TWO_TAPERS.sections[0].area,
        TWO_TAPERS.sections[1].area,
    )
    np.testing.assert_allclose(d.min_effective_load, d.min_load + gauge * area, rtol=1e-12)
    # The true load at the pump is negative by about the pressure on the rod end, and the
    # effective load there is far smaller in magnitude.
    assert d.min_load[-1] < -3.0e3
    assert abs(d.min_effective_load[-1]) < 0.3 * abs(d.min_load[-1])
    # Its lowest value, at the pump end, is -1.7 % of the fluid load: the error of the
    # diagnosed card, within its allowance.
    check = rod_string_loading(d, TWO_TAPERS)
    assert check.in_compression == (False, False)
    assert check.ok


def _simulated_and_diagnosed(
    rods: RodString,
    *,
    plunger: float = 1.75 * IN,
    motion: SurfaceMotion | None = None,
    fluid: BlackOil = DEAD_OIL,
    intake_pressure: float = 1.5e6,
    wellhead_pressure: float = 1.0e6,
    damping_factor: float = 0.05,
) -> tuple[RodPumpResult, DiagnosticResult]:
    """A well simulated on the default grid, with Gibbs' damping only, and its diagnosed card."""
    motion = motion or SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)  # e.g. a fluid outside a correlation
        r = simulate(
            rods,
            Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN),
            Pump(plunger_diameter=plunger, dead_space=1.5),
            motion,
            fluid,
            intake_pressure=intake_pressure,
            wellhead_pressure=wellhead_pressure,
            pump_temperature=340.0,
            surface_temperature=300.0,
            damping_viscosity=0.0,
            damping_factor=damping_factor,
        )
    d = diagnose(
        rods, r.surface_position, r.surface_load, strokes_per_minute=motion.strokes_per_minute,
        discharge_pressure=r.discharge_pressure, wellhead_pressure=wellhead_pressure,
        damping_factor=damping_factor,
    )  # fmt: skip
    return r, d


SINKER_BARS = RodString(
    (RodSection(length=1400.0, diameter=0.875 * IN), RodSection(length=100.0, diameter=1.5 * IN)),
    polished_rod_diameter=1.25 * IN,
)


@pytest.mark.parametrize("rods", [TWO_TAPERS, SINKER_BARS], ids=["tapers", "sinker bars"])
def test_a_diagnosed_card_is_checked_like_the_simulated_one(rods: RodString) -> None:
    """The two wells of issue #266: the check of the diagnosed card is that of the simulated one.

    Each change of diameter appears twice, with the loads in the rods above and below
    it, and the surface point is the load of the top rod, as in simulate(). Before, the
    diagnosed card had one point at the shoulder, which put the loading of these tapers
    0.2 and 0.7 points low and that of the sinker bars 4.5 points high, and the
    polished-rod load at the surface; and its bottom section was always in compression.
    """
    r, d = _simulated_and_diagnosed(rods)
    simulated, diagnosed = rod_string_loading(r), rod_string_loading(d, rods)
    assert simulated.ok
    assert diagnosed.in_compression == (False, False)
    assert diagnosed.ok
    # 0.03 and 0.10 points: the error of the two calculations.
    np.testing.assert_allclose(diagnosed.loading_percent, simulated.loading_percent, atol=0.2)
    (k,) = np.flatnonzero(np.diff(r.depth) == 0.0)
    (j,) = np.flatnonzero(np.diff(d.depth) == 0.0)
    assert d.depth[j] == r.depth[k]
    # Across the shoulder the load changes by the fluid pressure on it, as in simulate().
    for name in ("min_load", "max_load"):
        across = getattr(d, name)[j + 1] - getattr(d, name)[j]
        assert across == pytest.approx(getattr(r, name)[k + 1] - getattr(r, name)[k], rel=1e-9)
    # At the surface the load of the top rod, above the polished-rod load by the wellhead
    # pressure on the polished-rod shoulder.
    assert d.max_load[0] == pytest.approx(r.max_load[0], rel=1e-12)
    assert d.min_load[0] == pytest.approx(r.min_load[0], rel=1e-12)
    assert d.max_load[0] > float(np.max(r.surface_load)) + 300.0


def test_compression_of_a_diagnosed_card_allows_for_3_percent_of_its_fluid_load() -> None:
    """The allowance is 3 % of the range of the pump load, at every point of the string.

    A simulated envelope keeps the allowance for rounding alone: its effective load at the
    pump end is the fluid load on the plunger, zero when the travelling valve is open.
    """
    rods = RodString((RodSection(length=1000.0, diameter=0.875 * IN),), polished_rod_diameter=IN)
    depth = np.array([0.0, 500.0, 1000.0])
    lo, hi = np.array([3.0e4, 1.5e4, -4.0e3]), np.array([6.0e4, 4.0e4, 6.0e3])

    def diagnosed(effective: list[float]) -> DiagnosticResult:
        return DiagnosticResult(
            pump_position=np.linspace(0.0, 2.0, 8), pump_load=np.linspace(-4.0e3, 6.0e3, 8),
            depth=depth, min_load=lo, max_load=hi, min_stress=lo, max_stress=hi,
            damping_coefficient=0.1, polished_rod_power=1.0, pump_power=1.0,
            min_effective_load=np.array(effective),
        )  # fmt: skip

    # A fluid load of 10 kN: an allowance of 300 N.
    assert rod_string_loading(diagnosed([3.0e4, 2.0e4, -299.0]), rods).in_compression == (False,)
    assert rod_string_loading(diagnosed([3.0e4, 2.0e4, -301.0]), rods).in_compression == (True,)
    assert rod_string_loading(diagnosed([3.0e4, -299.0, 10.0]), rods).in_compression == (False,)
    assert rod_string_loading(diagnosed([3.0e4, -301.0, 10.0]), rods).in_compression == (True,)
    simulated = _envelope(depth[::-1], lo[::-1], hi[::-1], np.array([-299.0, 2.0e4, 3.0e4]))
    assert rod_string_loading(simulated, rods).in_compression == (True,)


def _a_sound_well_and_its_diagnosed_card(
    *,
    tapers: Sequence[float],
    top: float,
    bars: tuple[float, float] | None,
    plunger: float,
    stroke: float,
    spm: float,
    api: float,
    water_cut: float,
    wellhead: float,
    drawdown: float,
    damping: float,
) -> tuple[RodString, RodPumpResult, DiagnosticResult] | None:
    """A string of tapers, with or without sinker bars, whose pump lifts more than 100 kPa.

    None where the pump does not work as it should (its status), or where the simulated
    envelope has compression.
    """
    sections = [(x, max(top - 0.125 * k, 0.625)) for k, x in enumerate(tapers)]
    if bars is not None:
        sections.append(bars)
    rods = RodString(
        tuple(RodSection(length=x, diameter=d * IN) for x, d in sections),
        polished_rod_diameter=1.5 * IN,
    )
    # The hydrostatic gradient of the liquid is above 7.8 kPa/m.
    column = wellhead + 7.8e3 * rods.length
    intake = 0.2e6 + drawdown * max(column - 0.4e6, 0.0)
    r, d = _simulated_and_diagnosed(
        rods,
        plunger=plunger * IN,
        motion=SurfaceMotion(stroke_length=stroke, strokes_per_minute=spm),
        fluid=BlackOil(api=api, gas_sg=0.7, gor=0.0, water_cut=water_cut),
        intake_pressure=intake,
        wellhead_pressure=wellhead,
        damping_factor=damping,
    )
    if r.status != "ok" or any(rod_string_loading(r).in_compression):
        return None
    assert r.discharge_pressure - intake > 1e5
    assert np.count_nonzero(np.diff(d.depth) == 0.0) == len(sections) - 1
    return rods, r, d


def _depth_of_compression(d: DiagnosticResult) -> tuple[float, float, float]:
    """The largest effective compression of a diagnosed card, N, its fluid load, and the
    range of its surface load."""
    assert d.min_effective_load is not None
    return (
        -float(np.min(d.min_effective_load)),
        float(np.ptp(d.pump_load)),
        float(d.max_load[0] - d.min_load[0]),
    )


@pytest.mark.slow
@settings(max_examples=40, deadline=None)
@given(
    tapers=st.lists(st.floats(100.0, 1000.0), min_size=1, max_size=3),
    top=st.sampled_from([1.125, 1.0, 0.875, 0.75]),
    bars=st.one_of(
        st.none(), st.tuples(st.floats(30.0, 300.0), st.sampled_from([1.25, 1.375, 1.5, 1.625]))
    ),
    plunger=st.floats(1.06, 2.25),
    stroke=st.floats(0.6, 4.3),
    spm=st.floats(3.0, 14.0),
    api=st.floats(15.0, 45.0),
    water_cut=st.floats(0.0, 0.95),
    wellhead=st.floats(0.1e6, 2.5e6),
    drawdown=st.floats(0.0, 0.9),
    damping=st.floats(0.02, 0.3),
)
@example(
    tapers=[1400.0], top=0.875, bars=(100.0, 1.5), plunger=1.75, stroke=2.5, spm=8.0,
    api=30.0, water_cut=0.4, wellhead=1.0e6, drawdown=0.106, damping=0.05,
)  # fmt: skip
@example(  # 3.03 % of the fluid load: a draw that contradicted this test (issue #438)
    tapers=[100.0, 100.0], top=0.75, bars=(99.0, 1.625), plunger=1.5, stroke=2.0, spm=13.75,
    api=15.0, water_cut=0.0, wellhead=1.0e5, drawdown=0.75, damping=0.0625,
)  # fmt: skip
@example(  # 7.7 %: the worst that a search found, in a well with light fluid and heavy rods
    tapers=[307.752], top=0.75, bars=(200.365, 1.625), plunger=1.92285, stroke=4.3,
    spm=13.9663, api=41.1339, water_cut=0.931329, wellhead=1360140.0, drawdown=0.898097,
    damping=0.02,
)  # fmt: skip
def test_a_diagnosed_card_is_near_the_simulated_one_at_the_pump_end(
    tapers: list[float],
    top: float,
    bars: tuple[float, float] | None,
    plunger: float,
    stroke: float,
    spm: float,
    api: float,
    water_cut: float,
    wellhead: float,
    drawdown: float,
    damping: float,
) -> None:
    """Random wells without compression, simulated and then diagnosed.

    The loading of each section agrees within 1.5 points. Over 5,334 such wells the
    largest difference was 1.2 points, the same with both methods of diagnose(): it is
    the error of the simulated card on its default grid.

    The effective load of the diagnosed card is above minus 3 % of the fluid load and 2 %
    of the range of the surface load together: a search for the largest error, over 6,731
    wells, came to 0.45 of that. The allowance for the error is 3 % of the
    fluid load alone, so a flag can come from the error, and does so where it is larger.
    """
    well = _a_sound_well_and_its_diagnosed_card(
        tapers=tapers, top=top, bars=bars, plunger=plunger, stroke=stroke, spm=spm, api=api,
        water_cut=water_cut, wellhead=wellhead, drawdown=drawdown, damping=damping,
    )  # fmt: skip
    assume(well is not None)
    assert well is not None
    rods, r, d = well
    simulated, diagnosed = rod_string_loading(r), rod_string_loading(d, rods)
    np.testing.assert_allclose(diagnosed.loading_percent, simulated.loading_percent, atol=1.5)
    deepest, fluid_load, surface_range = _depth_of_compression(d)
    assert deepest < 0.03 * fluid_load + 0.02 * surface_range
    assert any(diagnosed.in_compression) == (deepest > 0.03 * fluid_load)


def test_the_error_of_a_diagnosed_card_can_flag_a_sound_well() -> None:
    """The well of the 7.7 % that the docstring of rod_string_loading gives (issue #438)."""
    well = _a_sound_well_and_its_diagnosed_card(
        tapers=[307.752], top=0.75, bars=(200.365, 1.625), plunger=1.92285, stroke=4.3,
        spm=13.9663, api=41.1339, water_cut=0.931329, wellhead=1360140.0, drawdown=0.898097,
        damping=0.02,
    )  # fmt: skip
    assert well is not None
    rods, simulated, diagnosed = well
    assert rod_string_loading(simulated).in_compression == (False, False)
    assert rod_string_loading(diagnosed, rods).in_compression == (False, True)
    deepest, fluid_load, surface_range = _depth_of_compression(diagnosed)
    assert deepest / fluid_load == pytest.approx(0.077, abs=0.001)
    assert surface_range / fluid_load == pytest.approx(9.0, abs=0.3)


@pytest.mark.slow
def test_the_error_of_a_diagnosed_card_flags_no_well_of_a_random_sample() -> None:
    """The allowance of 3 % is for the usual error, not for the worst (issue #438).

    Of 9,572 sound wells drawn as these are, evenly over their ranges, the error passed
    0.8 % of the fluid load in one of a hundred, and was 2.3 % at most.
    """
    draw = np.random.default_rng(438)
    errors: list[float] = []
    while len(errors) < 60:
        well = _a_sound_well_and_its_diagnosed_card(
            tapers=draw.uniform(100.0, 1000.0, draw.integers(1, 4)).tolist(),
            top=float(draw.choice([1.125, 1.0, 0.875, 0.75])),
            bars=(
                (draw.uniform(30.0, 300.0), float(draw.choice([1.25, 1.375, 1.5, 1.625])))
                if draw.random() < 0.6
                else None
            ),
            plunger=draw.uniform(1.06, 2.25),
            stroke=draw.uniform(0.6, 4.3),
            spm=draw.uniform(3.0, 14.0),
            api=draw.uniform(15.0, 45.0),
            water_cut=draw.uniform(0.0, 0.95),
            wellhead=draw.uniform(0.1e6, 2.5e6),
            drawdown=draw.uniform(0.0, 0.9),
            damping=draw.uniform(0.02, 0.3),
        )
        if well is None:
            continue
        rods, _, d = well
        assert not any(rod_string_loading(d, rods).in_compression)
        deepest, fluid_load, _ = _depth_of_compression(d)
        errors.append(deepest / fluid_load)
    assert np.median(errors) < 0.003
    assert max(errors) < 0.024


def test_effective_load_must_match_the_nodes() -> None:
    rods = RodString((RodSection(length=1000.0, diameter=1.0 * IN),), polished_rod_diameter=IN)
    depth = np.linspace(1000.0, 0.0, 11)
    with pytest.raises(ValueError, match="min_effective_load must have one value per node"):
        rod_string_loading(_envelope(depth, 1e4, 5e4, effective=np.zeros(3)), rods)


@settings(max_examples=200, deadline=None)
@given(
    lo=st.lists(st.floats(-2.0e4, 8.0e4), min_size=6, max_size=6),
    extra=st.lists(st.floats(0.0, 6.0e4), min_size=6, max_size=6),
    pressure_force=st.lists(st.floats(-1.0e4, 3.0e4), min_size=6, max_size=6),
)
def test_compression_follows_the_effective_load_only(
    lo: list[float], extra: list[float], pressure_force: list[float]
) -> None:
    """Goodman fields depend on the true loads, the compression flag on the effective load."""
    rods = RodString(
        (
            RodSection(length=400.0, diameter=0.875 * IN),
            RodSection(length=600.0, diameter=0.75 * IN),
        ),
        polished_rod_diameter=1.25 * IN,
    )
    depth = np.array([1000.0, 700.0, 400.0, 400.0, 200.0, 0.0])  # pump end first
    lo_a = np.array(lo)
    hi_a = lo_a + np.array(extra)
    effective = lo_a + np.array(pressure_force)
    plain = rod_string_loading(_envelope(depth, lo_a, hi_a), rods)
    check = rod_string_loading(_envelope(depth, lo_a, hi_a, effective), rods)
    for name in ("top_depth", "max_stress", "min_stress", "allowable_stress", "loading_percent"):
        np.testing.assert_array_equal(getattr(check, name), getattr(plain, name))
    rounding = 1e-9 * float(np.max(np.abs(hi_a)))
    top, bottom = effective[3:], effective[:3]  # each junction point on its own side
    assert check.in_compression == (
        bool(np.any(top < -rounding)),
        bool(np.any(bottom < -rounding)),
    )
    assert check.ok == (all(check.passed) and not any(check.in_compression))
    # Without the effective load the true load decides, as for hand-made envelopes.
    assert plain.in_compression == (
        bool(np.any(lo_a[3:] < -rounding)),
        bool(np.any(lo_a[:3] < -rounding)),
    )


# --- Pumping unit ------------------------------------------------------------------------
def test_unit_designations() -> None:
    """Takacs Example 3.15 and §3.7.4; API Spec 11E Table 2 (no geometry letter)."""
    r = parse_unit_designation("C-228D-213-86")
    assert r.torque_rating / INLB == pytest.approx(228_000.0, rel=1e-12)
    assert r.structure_capacity / LBF == pytest.approx(21_300.0, rel=1e-12)
    assert r.max_stroke / IN == pytest.approx(86.0, rel=1e-12)
    assert (r.geometry_letter, r.reduction_letter, r.unit_geometry) == ("C", "D", "class_i")
    m = parse_unit_designation("M-320D-213-120")
    assert (round(m.torque_rating / INLB), round(m.structure_capacity / LBF)) == (320_000, 21_300)
    assert (round(m.max_stroke / IN), m.unit_geometry) == (120, "class_iii")
    small = parse_unit_designation("6.4-32-16")
    assert (round(small.torque_rating / INLB), round(small.structure_capacity / LBF)) == (
        6_400,
        3_200,
    )
    assert small.geometry_letter == ""
    assert small.unit_geometry is None
    assert parse_unit_designation(" c 228D-213-100 ").max_stroke / IN == pytest.approx(100.0)
    assert parse_unit_designation("A-456D-305-120").unit_geometry == "air_balanced"
    assert parse_unit_designation("RM-640D-305-168").unit_geometry is None
    for bad in ("C-228D-213", "X-228D-213-86", "228D/213/86", ""):
        with pytest.raises(ValueError):  # noqa: PT011
            parse_unit_designation(bad)


#: Texts that are refused, with a run of white space in each place where one may stand.
RUNS = (
    "{}x", "C{}x", "C{}-x", "C-{}x", "C{}-{}x", "C-228D{}x", "C-228D-{}x", "C-228D{}-{}x",
    "C-228D-213{}x", "C-228D-213-{}x", "C-228D-213{}-{}x", "C-228D-213-86{}x",
)  # fmt: skip


@pytest.mark.parametrize("shape", RUNS)
def test_a_long_run_of_spaces_is_refused_in_proportion_to_its_length(shape: str) -> None:
    """Sixteen times the spaces took 256 times as long after the geometry letter (#432)."""

    def took(spaces: int) -> float:
        text, fastest = shape.replace("{}", " " * spaces), math.inf
        for _ in range(5):
            start = time.perf_counter()
            with pytest.raises(InvalidInputError, match="cannot read pumping-unit designation"):
                parse_unit_designation(text)
            fastest = min(fastest, time.perf_counter() - start)
        return fastest

    assert took(64_000) < 64.0 * took(4_000)  # 16 times in proportion, 256 as the square


def test_the_spaces_and_the_hyphen_after_the_letter_are_optional() -> None:
    expected = parse_unit_designation("C-228D-213-86")
    for between in ("", " ", "-", " -", "- ", " - ", "\t-  ", " " * 1000 + "-" + " " * 1000):
        assert parse_unit_designation(f"C{between}228D-213-86") == expected
    for between in ("--", "- -", " - - ", "_"):
        with pytest.raises(InvalidInputError, match="cannot read pumping-unit designation"):
            parse_unit_designation(f"C{between}228D-213-86")


def test_a_refused_designation_is_shown_in_a_few_words() -> None:
    with pytest.raises(InvalidInputError) as refused:
        parse_unit_designation("C" + " " * 40_000 + "x")
    assert str(refused.value) == (
        f"cannot read pumping-unit designation 'C{' ' * 26}...{' ' * 27}x', of 40002 characters "
        "(e.g. 'C-228D-213-86')"
    )
    with pytest.raises(InvalidInputError) as short:
        parse_unit_designation("C-228D-213")
    assert str(short.value) == (
        "cannot read pumping-unit designation 'C-228D-213' (e.g. 'C-228D-213-86')"
    )


# Takacs Table 5.5 (after Byrd): critical speeds of conventional units by stroke.
BYRD = [(64, 23.0), (74, 21.5), (86, 19.5), (100, 18.5), (120, 16.5), (144, 15.0), (168, 14.0)]


def test_critical_speed() -> None:
    """Takacs Eq. 5.4 and its constants; consistency with Byrd's table.

    Byrd's speeds follow the same N·sqrt(S) = const law (C between 0.735 and 0.755), so
    Eq. 5.4 with C = 0.7 lies a uniform 5-8 % below them.
    """
    s = np.array([x for x, _ in BYRD]) * IN
    n = np.asarray(critical_pumping_speed(s))
    assert n == pytest.approx(0.7 * np.sqrt(60_000.0 / (s / IN)), rel=1e-12)
    byrd = np.array([y for _, y in BYRD])
    c_byrd = byrd * np.sqrt(s / IN / 60_000.0)
    assert c_byrd == pytest.approx(np.full(7, 0.745), abs=0.011)
    assert np.all((n / byrd > 0.92) & (n / byrd < 0.96))
    s100 = 100 * IN
    conv = critical_pumping_speed(s100)
    assert critical_pumping_speed(s100, "air_balanced") / conv == pytest.approx(0.9)
    assert critical_pumping_speed(s100, "class_iii") / conv == pytest.approx(0.8)
    assert critical_pumping_speed(s100, constant=0.5) / conv == pytest.approx(0.5 / 0.7)
    with pytest.raises(ValueError, match="unknown geometry"):
        critical_pumping_speed(s100, "rotaflex")  # type: ignore[call-overload]


@given(s=st.floats(10.0, 400.0), ds=st.floats(0.1, 100.0))
def test_critical_speed_decreases_with_stroke(s: float, ds: float) -> None:
    assert critical_pumping_speed((s + ds) * IN) < critical_pumping_speed(s * IN)


def test_reducer_rating_speed() -> None:
    """API Spec 11E §4.4.3 (the 1994 text prints the 1824 size as 1,842,000 in-lb)."""
    sizes = [6.4, 25, 114, 228, 320, 456, 640, 912, 1280, 1824, 2560, 3648]
    expected = [20, 20, 20, 20, 20, 16, 16, 15, 14, 13, 11, 11]
    got = reducer_rating_speed(np.array(sizes) * 1000.0 * INLB)
    assert list(np.asarray(got)) == expected
    assert reducer_rating_speed(400_000 * INLB) == 16.0
    assert reducer_rating_speed(1_000_000 * INLB) == 15.0


def _card(peak: float, low: float, stroke: float) -> RodPumpResult:
    theta = np.linspace(0.0, 2 * np.pi, 8, endpoint=False)
    zeros = np.zeros(2)
    return RodPumpResult(
        surface_position=0.5 * stroke * (1.0 - np.cos(theta)),
        surface_load=0.5 * (peak + low) + 0.5 * (peak - low) * np.sin(theta + 0.3),
        pump_position=zeros, pump_load=zeros, depth=zeros, min_load=zeros, max_load=zeros,
        min_stress=zeros, max_stress=zeros, min_valve_spacing=0.0, pump_displacement=0.0,
        liquid_rate=0.0, discharge_pressure=0.0,
    )  # fmt: skip


def test_check_pumping_unit_loadings() -> None:
    card = _card(18_000.0 * LBF, 6_000.0 * LBF, 86.0 * IN)
    chk = check_pumping_unit("C-228D-213-86", card, strokes_per_minute=8.0)
    assert chk.structure_loading_percent == pytest.approx(
        100.0 * card.peak_polished_rod_load / (21_300 * LBF)
    )
    assert chk.stroke_loading_percent == pytest.approx(100.0, rel=1e-9)
    assert math.isnan(chk.torque_loading_percent)
    assert chk.critical_speed == pytest.approx(0.7 * math.sqrt(60_000 / 86.0))
    assert chk.rating_speed == 20.0
    assert chk.speed_loading_percent == pytest.approx(100.0 * 8.0 / chk.critical_speed)
    assert chk.ok
    # Unknown geometry: the reducer rating speed is the only speed limit.
    plain = check_pumping_unit(
        UnitRating(228e3 * INLB, 21_300 * LBF, 86 * IN), card, strokes_per_minute=25.0
    )
    assert math.isnan(plain.critical_speed)
    assert plain.speed_loading_percent == pytest.approx(125.0)
    assert not plain.ok
    assert not check_pumping_unit("C-228D-170-86", card).ok  # structure overloaded


@pytest.fixture(scope="module")
def example_4_12() -> tuple[PumpingUnit, RodString, RodPumpResult]:
    """Takacs Example 4.12 with the C-228D-213-86 unit at 8 SPM (see test_torque)."""
    u = PumpingUnit(
        geometry="class_i", a=111 * IN, c=96.05 * IN, p=114 * IN, r=37 * IN, k=151.34 * IN,
        i=96 * IN, strokes_per_minute=8.0,
    )  # fmt: skip
    rods = RodString(
        (
            RodSection(length=2268 * FT, diameter=0.875 * IN),
            RodSection(length=2226 * FT, diameter=0.75 * IN),
            RodSection(length=1506 * FT, diameter=0.625 * IN),
        ),
        polished_rod_diameter=1.25 * IN,
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        r = simulate(
            rods,
            Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True),
            Pump(plunger_diameter=1.75 * IN, dead_space=0.5),
            u,
            BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.99, water_sg=1.0),
            intake_pressure=101_325.0,
            wellhead_pressure=101_325.0,
            pump_temperature=300.0,
            surface_temperature=300.0,
            damping_viscosity=0.0,
            damping_factor=0.2,
            points_per_cycle=360,
        )
    return u, rods, r


def test_takacs_example_4_12_unit_and_rods(
    example_4_12: tuple[PumpingUnit, RodString, RodPumpResult],
) -> None:
    """The conventional unit of Example 4.12 is torque-overloaded when balanced.

    Takacs (§4.6.5, Fig. 4.40) finds the perfectly balanced C-228D-213-86 unit
    overloaded on both strokes; its peak polished-rod load (18,263 lb) is within the
    21,300 lb structure rating.
    """
    u, rods, r = example_4_12
    torque = torque_analysis(r, u, CrankCounterbalance(max_moment=optimum_counterbalance(r, u)))
    chk = check_pumping_unit("C-228D-213-86", r, torque, strokes_per_minute=8.0)
    assert chk.structure_loading_percent == pytest.approx(100 * 18_263 / 21_300, rel=0.01)
    assert chk.torque_loading_percent > 100.0
    # The exact stroke of this unit is 88 in (Takacs uses 88 in), 2.7 % above nominal.
    assert u.stroke_length / IN == pytest.approx(88.0, abs=0.5)
    assert chk.stroke_loading_percent == pytest.approx(
        100.0 * u.stroke_length / (86 * IN), rel=1e-4
    )
    assert chk.speed_loading_percent < 100.0
    assert not chk.ok
    assert check_pumping_unit("C-228D-213-86", r).ok  # without the torque analysis
    # Rod stresses: each section's worst node satisfies the Goodman relation used.
    load = rod_string_loading(r, rods, service_factor=0.9)
    sa = goodman_allowable_stress(load.min_stress, T_D, service_factor=0.9)
    assert load.allowable_stress == pytest.approx(sa)
    assert load.loading_percent == pytest.approx(100 * load.max_stress / sa)
    assert load.actual_service_factor == pytest.approx(0.009 * load.loading_percent)
    assert load.max_stress[0] == pytest.approx(
        r.peak_polished_rod_load / rods.sections[0].area, rel=0.01
    )


def test_input_checks() -> None:
    rods = RodString((RodSection(length=1000.0, diameter=1.0 * IN),), polished_rod_diameter=IN)
    result = _envelope(np.linspace(1000.0, 0.0, 11), 1e4, 5e4)
    with pytest.raises(ValueError, match="derating factors"):
        rod_string_loading(result, rods, derating=1.5)
    # Same length, but a 30 m middle section falls between the nodes (every 100 m).
    gap = RodString(
        tuple(RodSection(length=x, diameter=1.0 * IN) for x in (940.0, 30.0, 30.0)),
        polished_rod_diameter=IN,
    )
    with pytest.raises(ValueError, match="no nodes in a rod section"):
        rod_string_loading(result, gap)
    with pytest.raises(ValueError, match="stroke_length must be positive"):
        critical_pumping_speed(0.0)
    with pytest.raises(ValueError, match="torque_rating must be positive"):
        reducer_rating_speed(-1.0)
