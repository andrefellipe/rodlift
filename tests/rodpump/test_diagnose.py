"""Diagnostic analysis against exact solutions, the predictive simulator and published data."""

from __future__ import annotations

import itertools
import math
import tracemalloc
import warnings
from typing import Any

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from rodlift.exceptions import (
    CorrelationRangeWarning,
    RodliftWarning,
    SimulationWarning,
    UnitsWarning,
)
from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    DiagnosticMethod,
    Pump,
    PumpingUnit,
    RodPumpResult,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
    diagnose,
    estimate_damping,
    simulate,
)
from rodlift.rodpump.diagnose import _first_harmonics, _product

IN, FT, LBF, PSI, G = 0.0254, 0.3048, 4.4482216152605, 6894.757, 9.80665
P_ATM = 101_325.0
E_STEEL = 30.5e6 * PSI


def rods_of(*sections: tuple[float, float], modulus: float = E_STEEL) -> RodString:
    """Rod string from (length ft, diameter in) pairs, surface first."""
    return RodString(
        tuple(RodSection(length=lf * FT, diameter=d * IN) for lf, d in sections),
        polished_rod_diameter=1.25 * IN,
        elastic_modulus=modulus,
    )


def run(
    rods: RodString, *, plunger: float, spm: float, stroke: float, nu: float, points: int = 400
) -> tuple[RodPumpResult, float]:
    """Water well with the pump at the fluid level; returns the result and pd."""
    pd = P_ATM + 1000.0 * G * rods.length
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        r = simulate(
            rods,
            Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN),
            Pump(plunger_diameter=plunger * IN, dead_space=3.0),
            SurfaceMotion(stroke_length=stroke * IN, strokes_per_minute=spm),
            BlackOil(api=10.0, gas_sg=0.7, gor=0.0, water_cut=0.999),
            intake_pressure=P_ATM + 2e5,
            wellhead_pressure=P_ATM,
            pump_temperature=320.0,
            surface_temperature=300.0,
            damping_viscosity=0.0,  # Gibbs damping only, equal on both strokes
            discharge_pressure=pd,
            points_per_cycle=points,
            damping_factor=nu,
        )
    assert r.status == "ok"
    return r, pd


WELLS = {
    "uniform": ((2000.0, 0.75),),
    "two tapers": ((3000.0, 0.875), (2000.0, 0.75)),
    "three tapers": ((1475.0, 1.0), (1650.0, 0.875), (5400.0, 0.75)),
}
CASES = [
    ("uniform", 2.5, 15.0, 54.0, 0.1, 0.012),
    ("two tapers", 2.0, 10.0, 90.0, 0.3, 0.008),
    ("three tapers", 1.5, 15.4, 74.0, 0.1, 0.03),
]


@pytest.mark.parametrize(("well", "plunger", "spm", "stroke", "nu", "rms_tol"), CASES)
@pytest.mark.slow
def test_round_trip_with_the_predictive_model(
    well: str, plunger: float, spm: float, stroke: float, nu: float, rms_tol: float
) -> None:
    """The pump card of a simulated well comes back from its surface card.

    The residual is the predictive model's discretisation error (it shrinks as its time
    step is refined; the diagnostic methods agree with each other far more closely).
    """
    rods = rods_of(*WELLS[well])
    r, pd = run(rods, plunger=plunger, spm=spm, stroke=stroke, nu=nu)
    fluid_load = (pd - P_ATM - 2e5) * math.pi * (plunger * IN) ** 2 / 4
    cards = {}
    for method in ("finite_difference", "fourier"):
        d = diagnose(
            rods,
            r.surface_position,
            r.surface_load,
            strokes_per_minute=spm,
            discharge_pressure=pd,
            damping_factor=nu,
            method=method,
        )
        error = d.pump_load - r.pump_load
        assert np.sqrt(np.mean(error**2)) < rms_tol * fluid_load
        assert d.plunger_travel == pytest.approx(np.ptp(r.pump_position), rel=0.005)
        assert d.max_load[0] == pytest.approx(r.peak_polished_rod_load)
        cards[method] = d.pump_load
    assert np.max(np.abs(cards["fourier"] - cards["finite_difference"])) < 0.002 * fluid_load


@pytest.mark.slow
@pytest.mark.parametrize("anchored", [True, False])
def test_a_diagnosis_gives_the_travel_of_the_plunger_and_not_its_stroke(anchored: bool) -> None:
    """Relative to the ground: with unanchored tubing, more than the stroke in the barrel.

    The well of the docstring of ``DiagnosticResult.plunger_travel`` (#309). The stroke
    in the barrel is ``pump_stroke`` of a simulation, and the travel had that name too
    up to 1.1 (#511): ``tests/test_deprecations.py`` has what the old name still does.
    """
    rods = RodString(
        (
            RodSection(length=600.0, diameter=0.875 * IN),
            RodSection(length=700.0, diameter=0.75 * IN),
        ),
        polished_rod_diameter=1.25 * IN,
    )
    unit = PumpingUnit(
        geometry="class_i", a=111 * IN, c=96.05 * IN, p=114 * IN, r=37 * IN, k=151.34 * IN,
        i=96 * IN, strokes_per_minute=8.0,
    )  # fmt: skip
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        simulated = simulate(
            rods,
            Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=anchored),
            Pump(plunger_diameter=1.75 * IN, dead_space=0.5),
            unit,
            BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.4),
            intake_pressure=1.5e6,
            wellhead_pressure=1.0e6,
            pump_temperature=340.0,
            surface_temperature=300.0,
            damping_viscosity=0.01,
        )
    assert simulated.status == "ok"
    diagnosed = diagnose(
        rods,
        simulated.surface_position,
        simulated.surface_load,
        strokes_per_minute=8.0,
        discharge_pressure=simulated.discharge_pressure,
    )
    travel = float(np.ptp(simulated.pump_position))
    assert diagnosed.plunger_travel == float(np.ptp(diagnosed.pump_position))
    assert diagnosed.plunger_travel == pytest.approx(travel, abs=0.001)
    if anchored:
        assert simulated.pump_stroke == pytest.approx(travel, abs=1e-9)
    else:
        assert round(travel, 2) == 2.04
        assert round(simulated.pump_stroke, 2) == 1.95


def test_round_trip_converges_with_the_predictive_time_step() -> None:
    rods = rods_of(*WELLS["uniform"])
    errors = []
    for points in (200, 800):
        r, pd = run(rods, plunger=2.5, spm=15.0, stroke=54.0, nu=0.1, points=points)
        d = diagnose(
            rods,
            r.surface_position,
            r.surface_load,
            strokes_per_minute=15.0,
            discharge_pressure=pd,
            damping_factor=0.1,
        )
        errors.append(float(np.sqrt(np.mean((d.pump_load - r.pump_load) ** 2))))
    assert errors[1] < 0.5 * errors[0]


def exact_card(
    rods: RodString, c: float, period: float, n: int, x: float
) -> tuple[np.ndarray, np.ndarray]:
    """Damped travelling-wave solution of a uniform rod: (displacement down, load) at x."""
    t = np.arange(n) * period / n
    a2 = rods.elastic_modulus / rods.density
    ea = rods.elastic_modulus * rods.sections[0].area
    u = np.zeros(n)
    f = np.zeros(n)
    for harmonic, (amp_a, amp_b) in {1: (0.4 + 0.1j, 0.35 - 0.2j), 3: (0.02j, 0.03)}.items():
        w = 2 * math.pi * harmonic / period
        lam = np.sqrt((w**2 - 1j * c * w) / a2)
        e = np.exp(1j * w * t)
        up, down = amp_a * np.exp(1j * lam * x), amp_b * np.exp(-1j * lam * x)
        u += np.real((up + down) * e)
        f += np.real(ea * 1j * lam * (up - down) * e)
    return u, f


@pytest.mark.parametrize(
    ("method", "resample", "tol"),
    [("finite_difference", 1, 2e-3), ("finite_difference", 4, 2e-4), ("fourier", 1, 1e-9)],
)
def test_exact_damped_solution(method: DiagnosticMethod, resample: int, tol: float) -> None:
    rods = rods_of((4000.0, 0.875))
    c, spm, n = 0.8, 10.0, 240
    period = 60.0 / spm
    pd = P_ATM + 1.2e7
    area = rods.sections[0].area
    weight = rods.density * rods.weight_factor * G * area * rods.length
    u0, f0 = exact_card(rods, c, period, n, 0.0)
    u_l, f_l = exact_card(rods, c, period, n, rods.length)
    with pytest.warns(SimulationWarning, match=r"takes 755\.9 W out of the well"):  # no pump
        d = diagnose(
            rods,
            -u0,
            f0 + weight - (pd - P_ATM) * area,
            strokes_per_minute=spm,
            discharge_pressure=pd,
            damping_coefficient=c,
            method=method,
            resample=resample,
        )
    scale = float(np.ptp(f_l))
    assert np.max(np.abs(d.pump_load - (f_l - (pd - P_ATM) * area))) < tol * scale
    position = -u_l - np.min(-u_l)
    assert np.max(np.abs(d.pump_position - position)) < tol * np.ptp(position)


def test_static_string_hangs_on_the_pump_pressure() -> None:
    """At rest the bottom rod carries only the pressure on its end (tapered string).

    Static polished-rod load computed independently: rod weight in air (with the weight
    factor) less the pressure on the pump end, on each taper shoulder and on the
    polished-rod shoulder, with a linear tubing-pressure profile.
    """
    rods = rods_of(*WELLS["three tapers"])
    pd, pwh = P_ATM + 2.0e7, P_ATM + 1.0e6
    secs = rods.sections

    def gauge(z: float) -> float:
        return pwh + (pd - pwh) * z / rods.length - P_ATM

    weight = sum(rods.density * rods.weight_factor * G * s.area * s.length for s in secs)
    top_rod = weight - gauge(rods.length) * secs[-1].area
    z = 0.0
    for upper, lower in itertools.pairwise(secs):
        z += upper.length
        top_rod -= gauge(z) * (upper.area - lower.area)
    shoulder = (pwh - P_ATM) * (math.pi * rods.polished_rod_diameter**2 / 4 - secs[0].area)
    hanging = top_rod - shoulder
    with pytest.warns(SimulationWarning, match="polished rod does not move"):
        d = diagnose(
            rods,
            np.zeros(64),
            np.full(64, hanging),
            strokes_per_minute=10.0,
            discharge_pressure=pd,
            wellhead_pressure=pwh,
        )
    assert d.pump_load == pytest.approx(np.full(64, -(pd - P_ATM) * secs[-1].area), abs=1e-6)
    assert d.plunger_travel == pytest.approx(0.0, abs=1e-12)
    # At the surface the load of the top rod, which the wellhead pressure on the shoulder
    # of the polished rod makes larger than the polished-rod load.
    assert d.min_load[0] == d.max_load[0] == pytest.approx(top_rod, rel=1e-12)
    assert d.max_stress[0] == pytest.approx(top_rod / secs[0].area, rel=1e-12)
    # Each change of diameter appears twice; the load below the shoulder is larger by the
    # pressure on it. Elsewhere the load falls with depth, as the weight below shrinks.
    ends = np.flatnonzero(np.diff(d.depth) == 0.0).tolist()
    z = 0.0
    for j, (upper, lower) in zip(ends, itertools.pairwise(secs), strict=True):
        z += upper.length
        assert d.depth[j] == pytest.approx(z, rel=1e-12)
        step = gauge(z) * (upper.area - lower.area)
        assert d.max_load[j + 1] - d.max_load[j] == pytest.approx(step, rel=1e-9)
        assert d.max_stress[j] == pytest.approx(d.max_load[j] / upper.area, rel=1e-12)
        assert d.max_stress[j + 1] == pytest.approx(d.max_load[j + 1] / lower.area, rel=1e-12)
        # The effective load is the same on both sides.
        assert d.min_effective_load is not None
        assert d.min_effective_load[j + 1] == pytest.approx(d.min_effective_load[j], rel=1e-12)
    assert np.all(np.delete(np.diff(d.max_load), ends) < 0.0)


def test_rigid_rods_carry_the_inertia_and_damping_forces() -> None:
    rods = rods_of((3000.0, 0.875), modulus=1e16)
    spm, n, c = 12.0, 360, 0.5
    w = 2 * math.pi * spm / 60
    t = np.arange(n) * 60 / spm / n
    y = 0.8 * np.sin(w * t)
    load = 6e4 + 1e4 * np.cos(w * t)
    pd = P_ATM + 1e7
    d = diagnose(
        rods, y, load, strokes_per_minute=spm, discharge_pressure=pd, damping_coefficient=c
    )
    area = rods.sections[0].area
    mass = rods.density * area * rods.length
    static = rods.density * rods.weight_factor * G * area * rods.length
    expected = load - static - mass * (-(w**2) * y + c * 0.8 * w * np.cos(w * t))
    assert d.pump_load == pytest.approx(expected, abs=1e-3 * 1e4)


@pytest.mark.slow
def test_undamped_rods_conserve_energy() -> None:
    # Without damping the wave equation conserves energy over a cycle for any periodic
    # surface card: the card of a (converged) damped run serves as input.
    rods = rods_of(*WELLS["two tapers"])
    r, pd = run(rods, plunger=2.0, spm=10.0, stroke=90.0, nu=0.05)
    d = diagnose(
        rods,
        r.surface_position,
        r.surface_load,
        strokes_per_minute=10.0,
        discharge_pressure=pd,
        damping_factor=0.0,
    )
    assert d.pump_power == pytest.approx(d.polished_rod_power, rel=2e-3)


@pytest.mark.slow
def test_damping_from_the_energy_balance() -> None:
    """Everitt and Jennings' energy balance recovers the simulated damping."""
    rods = rods_of(*WELLS["two tapers"])
    r, pd = run(rods, plunger=2.0, spm=10.0, stroke=90.0, nu=0.3)
    period = 6.0
    velocity = (np.roll(r.pump_position, -1) - np.roll(r.pump_position, 1)) / (2 * period / 400)
    hydraulic = float(np.mean(r.pump_load * velocity))  # power delivered at the pump
    c = estimate_damping(
        rods,
        r.surface_position,
        r.surface_load,
        strokes_per_minute=10.0,
        hydraulic_power=hydraulic,
        discharge_pressure=pd,
    )
    true = math.pi * rods.sound_speed * 0.3 / (2 * rods.length)
    assert c == pytest.approx(true, rel=0.03)


@pytest.mark.slow
def test_everitt_jennings_case_1() -> None:
    """Case 1 (Table 1): 2,000 ft of 3/4-in rods, 2.5-in pump, 15 SPM, 54-in stroke, c = 1/s.

    Their Fig. 4 pump card: gross stroke about 48-49 in, fluid load about 4,280 lbf (read
    off the figure). The unit's dimensions are not given; an average conventional motion
    is used.
    """
    rods = rods_of(*WELLS["uniform"])
    nu = 2 * rods.length * 1.0 / (math.pi * rods.sound_speed)
    r, pd = run(rods, plunger=2.5, spm=15.0, stroke=54.0, nu=nu)
    d = diagnose(
        rods,
        r.surface_position,
        r.surface_load,
        strokes_per_minute=15.0,
        discharge_pressure=pd,
        damping_coefficient=1.0,
    )
    assert d.plunger_travel / IN == pytest.approx(48.5, abs=1.5)
    buoyancy = (pd - P_ATM) * rods.sections[-1].area
    plateau = float(np.median(np.sort(d.pump_load)[-100:])) + buoyancy
    assert plateau / LBF == pytest.approx(4280, rel=0.05)


def test_invalid_inputs() -> None:
    rods = rods_of(*WELLS["uniform"])
    y, f = np.zeros(16), np.zeros(16)
    with pytest.raises(ValueError, match="equal length"):
        diagnose(rods, y, f[:8], strokes_per_minute=10.0, discharge_pressure=1e7)
    with pytest.raises(ValueError, match="finite"):
        diagnose(rods, np.full(16, np.nan), f, strokes_per_minute=10.0, discharge_pressure=1e7)
    with pytest.raises(ValueError, match="method"):
        diagnose(rods, y, f, method="spline", strokes_per_minute=10.0, discharge_pressure=1e7)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="at least 1"):
        diagnose(rods, y, f, resample=0, strokes_per_minute=10.0, discharge_pressure=1e7)
    with pytest.raises(ValueError, match="non-negative"):
        diagnose(
            rods, y, f, damping_coefficient=-1.0, strokes_per_minute=10.0, discharge_pressure=1e7
        )
    with pytest.raises(ValueError, match="position_harmonics must be at least 1"):
        diagnose(rods, y, f, position_harmonics=0, strokes_per_minute=10.0, discharge_pressure=1e7)
    with (
        pytest.warns(UnitsWarning, match="mean load of the surface card, 0 N"),
        pytest.warns(SimulationWarning, match="polished rod does not move"),
        pytest.raises(ValueError, match="hydraulic power"),
    ):
        estimate_damping(
            rods, y, f, hydraulic_power=1.0, strokes_per_minute=10.0, discharge_pressure=1e7
        )


@pytest.mark.parametrize("method", ["finite_difference", "fourier"])
def test_a_second_run_of_a_diagnosis_gives_the_same_numbers_to_the_last_bit(
    method: DiagnosticMethod,
) -> None:
    """The card of issue #436, which Hypothesis found: NumPy 1.26 gave two pump powers."""
    rods = RodString(
        (RodSection(length=50.0, diameter=0.015625), RodSection(length=57.0, diameter=0.015625)),
        polished_rod_diameter=0.03125, density=2120.0, elastic_modulus=4.0e10, weight_factor=1.0,
    )  # fmt: skip
    kept, powers = [], set()
    for turn in range(200):
        kept.append(np.empty(turn % 7 + 1))  # so that the arrays of a run lie elsewhere
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RodliftWarning)  # it is the card of no well
            found = diagnose(
                rods,
                np.array([0.0] * 7 + [1.0, 1.0] + [0.0] * 14),
                np.zeros(23),
                strokes_per_minute=2.0,
                discharge_pressure=1.0e6,
                method=method,
            )
        powers.add(found.pump_power)
    assert len(powers) == 1


def test_a_product_of_complex_amplitudes_is_that_of_their_parts() -> None:
    a, b = np.array([3.0 + 4.0j, 1.5 - 2.0j, 0.0j]), np.array([2.0 - 1.0j, 1.0j, 5.0 + 1.0j])
    assert _product(a, b).tolist() == [10.0 + 5.0j, 2.0 + 1.5j, 0.0j]


#: The well and the card of issue #434: eight points, of no well.
SHORT_CARD: dict[str, Any] = {
    "surface_position": np.array([0.0, 0.4, 1.2, 2.0, 2.4, 2.0, 1.2, 0.4]),
    "surface_load": np.array([30.0, 45.0, 50.0, 52.0, 50.0, 35.0, 30.0, 29.0]) * 1e3,
    "strokes_per_minute": 8.0,
    "discharge_pressure": 11.77e6,
}
TWO_SECTIONS = RodString(
    (RodSection(length=600.0, diameter=0.022225), RodSection(length=900.0, diameter=0.01905)),
    polished_rod_diameter=0.03175,
)
PRESSURE = (
    " Pa is outside 5000-1e+09 Pa; rodlift expects absolute pressure in pascal (did you pass "
    "psi or bar?)"
)
LOADS = (
    " N, is less than half of the weight of the rods in the fluid, 3.713e+04 N, which hangs on "
    "the polished rod; rodlift expects loads in newtons (did you pass kN, lbf or kgf?)"
)
BACKWARDS = (
    "the polished rod takes 4773 W out of the well in the surface card, and in a pumped well it "
    "brings power in: the points are not in their order in time, or the position is not "
    "positive upward"
)
STILL = (
    "the polished rod does not move in the surface card: the pump card is the stretch of the "
    "rods under the loads alone. Check surface_position"
)
_POSITION, _LOAD = SHORT_CARD["surface_position"], SHORT_CARD["surface_load"]
MISTAKES: dict[str, tuple[dict[str, Any], type[Warning], str]] = {
    "no motion": ({"surface_position": 0.0 * _POSITION}, SimulationWarning, STILL),
    "no motion, off zero": ({"surface_position": 0.0 * _POSITION + 1.7}, SimulationWarning, STILL),
    "discharge in psi": (
        {"discharge_pressure": 1700.0}, UnitsWarning, f"discharge_pressure = 1700{PRESSURE}",
    ),
    "wellhead in psi": (
        {"wellhead_pressure": 50.0}, UnitsWarning, f"wellhead_pressure = 50{PRESSURE}",
    ),
    "loads in kN": (
        {"surface_load": _LOAD / 1e3}, UnitsWarning,
        f"the mean load of the surface card, 40.12{LOADS}",
    ),
    "loads in lbf": (
        {"surface_load": _LOAD / LBF}, UnitsWarning,
        f"the mean load of the surface card, 9020{LOADS}",
    ),
    "position in inches": (
        {"surface_position": _POSITION / IN}, UnitsWarning,
        "a stroke of 94.49 m in the surface card, at 8 strokes a minute, takes an acceleration "
        "of 33.2 m/s², above that of gravity, which the rods do not follow downward; rodlift "
        "expects the position in metres (did you pass inches or feet?)",
    ),
    "backwards in time": (
        {"surface_position": _POSITION[::-1], "surface_load": _LOAD[::-1]},
        SimulationWarning, BACKWARDS,
    ),
    "positive downward": ({"surface_position": -_POSITION}, SimulationWarning, BACKWARDS),
}  # fmt: skip


@pytest.mark.parametrize("method", ["finite_difference", "fourier"])
@pytest.mark.parametrize("mistake", [None, *MISTAKES])
def test_a_card_that_is_probably_a_mistake_is_reported(
    mistake: str | None, method: DiagnosticMethod
) -> None:
    """One warning for each mistake, and none for the card as it is (issue #434)."""
    change, category, said = MISTAKES[mistake] if mistake else ({}, None, None)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        diagnose(TWO_SECTIONS, **{**SHORT_CARD, **change}, method=method)
    assert [(each.category, str(each.message)) for each in caught] == (
        [(category, said)] if mistake else []
    )


def test_a_refused_card_is_refused_without_a_warning() -> None:
    wrong = {**SHORT_CARD, **MISTAKES["loads in kN"][0], "discharge_pressure": 1700.0}
    with pytest.raises(ValueError, match="non-negative"):
        diagnose(TWO_SECTIONS, **wrong, damping_coefficient=-1.0)


def test_a_damping_estimate_reports_a_mistake_once() -> None:
    """The card is diagnosed at every damping that is tried."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        estimate_damping(
            TWO_SECTIONS, **{**SHORT_CARD, "wellhead_pressure": 50.0}, hydraulic_power=3000.0
        )
    assert [str(each.message) for each in caught] == [f"wellhead_pressure = 50{PRESSURE}"]


@pytest.mark.parametrize(
    ("mean", "gravities", "work", "said"),
    [
        (0.51, 0.99, -0.009, None),
        (0.49, 0.99, -0.009, "the mean load of the surface card"),
        (0.51, 1.01, -0.009, "above that of gravity"),
        (0.51, 0.99, -0.011, "out of the well"),
    ],
)
def test_where_a_card_begins_to_be_reported(
    mean: float, gravities: float, work: float, said: str | None
) -> None:
    """Rods in a fluid of no weight, at the pressure of the atmosphere, in a harmonic motion.

    ``mean`` is the mean load, as a part of the weight of the rods; ``gravities`` the
    largest acceleration of the polished rod, in that of gravity; and ``work`` the work of
    a cycle, as a part of the range of the load times the stroke.
    """
    rods = rods_of((4000.0, 0.875))
    weight = rods.density * rods.weight_factor * G * rods.sections[0].area * rods.length
    turn = np.linspace(0.0, 2.0 * math.pi, 720, endpoint=False)
    stroke, omega = 2.4, math.sqrt(2.0 * gravities * G / 2.4)
    lead = math.asin(4.0 * work / math.pi)  # the load's, before the position
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        found = diagnose(
            rods,
            0.5 * stroke * (1.0 - np.cos(turn)),
            mean * weight - 1e3 * np.cos(turn + lead),
            strokes_per_minute=60.0 * omega / (2.0 * math.pi),
            discharge_pressure=P_ATM,
            wellhead_pressure=P_ATM,
        )
    assert found.polished_rod_power * 2.0 * math.pi / omega == pytest.approx(
        work * 2e3 * stroke, rel=1e-3
    )
    assert len(caught) == (said is not None)
    assert said is None or said in str(caught[0].message)


@pytest.mark.slow
def test_truncated_fourier_series_and_odd_sampling() -> None:
    """Fewer harmonics smooth the card; an odd number of samples resamples exactly."""
    rods = rods_of(*WELLS["uniform"])
    r, pd = run(rods, plunger=2.5, spm=15.0, stroke=54.0, nu=0.1)

    def card(
        y: np.ndarray, f: np.ndarray, method: DiagnosticMethod, terms: int | None, resample: int
    ) -> np.ndarray:
        d = diagnose(
            rods,
            y,
            f,
            strokes_per_minute=15.0,
            discharge_pressure=pd,
            damping_factor=0.1,
            method=method,
            fourier_terms=terms,
            resample=resample,
        )
        return d.pump_load

    full = card(r.surface_position, r.surface_load, "fourier", None, 1)
    smooth = card(r.surface_position, r.surface_load, "fourier", 15, 1)
    assert np.ptp(np.diff(smooth)) < np.ptp(np.diff(full))  # sharp corners are rounded
    assert np.sqrt(np.mean((smooth - full) ** 2)) < 0.03 * np.ptp(full)
    odd_y, odd_f = r.surface_position[:-1:2], r.surface_load[:-1:2]  # 199 points
    a = card(odd_y, odd_f, "finite_difference", None, 3)
    b = card(odd_y, odd_f, "fourier", None, 1)
    assert np.max(np.abs(a - b)) < 0.01 * np.ptp(b)


@pytest.mark.slow
def test_damping_estimate_reports_non_convergence() -> None:
    rods = rods_of(*WELLS["uniform"])
    r, pd = run(rods, plunger=2.5, spm=15.0, stroke=54.0, nu=0.1)
    with pytest.raises(ValueError, match="converge"):
        estimate_damping(
            rods,
            r.surface_position,
            r.surface_load,
            strokes_per_minute=15.0,
            hydraulic_power=1e3,
            discharge_pressure=pd,
            max_iterations=0,
        )


@pytest.mark.parametrize(
    ("method", "resample"), [("finite_difference", 1), ("finite_difference", 3), ("fourier", 1)]
)
def test_the_envelope_ends_at_the_extremes_of_the_pump_card(
    method: DiagnosticMethod, resample: int
) -> None:
    """The loads of the envelope are those at the points of the card, whatever the steps."""
    phase = 2.0 * math.pi * np.arange(40) / 40
    card = diagnose(
        rods_of(*WELLS["two tapers"]), 1.2 * (1.0 - np.cos(phase)),
        6.0e4 + 2.0e4 * np.tanh(4.0 * np.sin(phase)), strokes_per_minute=10.0,
        discharge_pressure=1.5e7, method=method, resample=resample,
    )  # fmt: skip
    assert card.min_load[-1] == np.min(card.pump_load) < np.max(card.pump_load)
    assert card.max_load[-1] == np.max(card.pump_load)
    assert np.all(card.min_load < card.max_load)


# --------------------------------------------------------------------------- #
# The memory of a diagnosis (issue #448)
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("method", ["finite_difference", "fourier"])
def test_the_memory_of_a_diagnosis_does_not_grow_with_its_nodes(method: DiagnosticMethod) -> None:
    """It was arrays of nodes by points: 0.6 GB for the longer of these by finite differences.

    The bound is in cards, of one number of 8 bytes for each point: a diagnosis takes some
    28 of them, whatever the length of the rod string.
    """
    points = 25_000  # the most that a measured card has
    phase = 2.0 * math.pi * np.arange(points) / points
    position, load = 1.2 * (1.0 - np.cos(phase)), 30.0e3 + 12.0e3 * np.sin(phase)
    peaks, nodes = [], []
    for length in (100.0, 1500.0):
        rods = RodString(
            (RodSection(length=length, diameter=0.75 * IN),), polished_rod_diameter=1.25 * IN
        )
        tracemalloc.start()
        try:
            card = diagnose(
                rods, position, load, strokes_per_minute=8.0, discharge_pressure=1.0e7,
                method=method,
            )  # fmt: skip
            peaks.append(tracemalloc.get_traced_memory()[1] / position.nbytes)
        finally:
            tracemalloc.stop()
        nodes.append(len(card.depth))
    assert nodes == [66, 976]
    assert max(peaks) < 40.0
    assert abs(peaks[1] - peaks[0]) < 2.0


# --------------------------------------------------------------------------- #
# Noise in the measured position
# --------------------------------------------------------------------------- #
@pytest.fixture(scope="module")
def measured() -> tuple[RodString, RodPumpResult, float]:
    """A 1,500 m two-taper well sampled at 1,000 points per cycle, as a dynamometer would."""
    rods = rods_of(*WELLS["two tapers"])
    r, pd = run(rods, plunger=2.0, spm=10.0, stroke=90.0, nu=0.3, points=1000)
    return rods, r, pd


def _pump_load_error(result: RodPumpResult, load: np.ndarray) -> float:
    """RMS difference from the simulated pump card, as a fraction of the fluid load."""
    fluid_load = float(np.ptp(result.pump_load))
    return float(np.sqrt(np.mean((load - result.pump_load) ** 2))) / fluid_load


@pytest.mark.slow
@pytest.mark.parametrize(("method", "amplified"), [("finite_difference", 0.05), ("fourier", 0.15)])
def test_noise_in_the_position_is_kept_out_of_the_pump_card(
    measured: tuple[RodString, RodPumpResult, float], method: DiagnosticMethod, amplified: float
) -> None:
    """2 mm of noise in the polished-rod position: 0.1 % of the fluid load in the pump card.

    Used as given, the same position puts 8 % (finite differences) or 20 % (Fourier
    series) of the fluid load into the pump card: both methods multiply a harmonic of
    the position by its frequency.
    """
    rods, r, pd = measured
    noise = np.random.default_rng(0).normal(0.0, 0.002, r.surface_position.size)
    kw: dict[str, Any] = {
        "strokes_per_minute": 10.0, "discharge_pressure": pd, "damping_factor": 0.3,
        "method": method,
    }  # fmt: skip
    clean = diagnose(rods, r.surface_position, r.surface_load, **kw)
    noisy = diagnose(rods, r.surface_position + noise, r.surface_load, **kw)
    as_given = diagnose(
        rods, r.surface_position + noise, r.surface_load, position_harmonics=None, **kw
    )
    assert _pump_load_error(r, clean.pump_load) < 3e-4
    assert _pump_load_error(r, noisy.pump_load) < 3e-3
    assert _pump_load_error(r, as_given.pump_load) > amplified
    assert noisy.plunger_travel == pytest.approx(clean.plunger_travel, rel=1e-3)
    assert noisy.pump_power == pytest.approx(clean.pump_power, rel=2e-3)
    assert as_given.pump_power < 0.99 * clean.pump_power  # the noise looks like damping


@pytest.mark.slow
def test_clean_card_is_not_changed_by_the_default(
    measured: tuple[RodString, RodPumpResult, float],
) -> None:
    """The motion of a pumping unit is in its first harmonics: nothing is lost."""
    rods, r, pd = measured
    kw: dict[str, Any] = {
        "strokes_per_minute": 10.0,
        "discharge_pressure": pd,
        "damping_factor": 0.3,
    }
    default = diagnose(rods, r.surface_position, r.surface_load, **kw)
    as_given = diagnose(rods, r.surface_position, r.surface_load, position_harmonics=None, **kw)
    scale = float(np.ptp(r.pump_load))
    assert np.max(np.abs(default.pump_load - as_given.pump_load)) < 1e-9 * scale
    assert np.max(np.abs(default.pump_position - as_given.pump_position)) < 1e-12


@pytest.mark.slow
def test_noise_in_the_load_is_not_amplified(
    measured: tuple[RodString, RodPumpResult, float],
) -> None:
    """1 % of the fluid load as noise at the surface is under 1 % at the pump."""
    rods, r, pd = measured
    fluid_load = float(np.ptp(r.pump_load))
    noise = np.random.default_rng(1).normal(0.0, 0.01 * fluid_load, r.surface_load.size)
    d = diagnose(
        rods, r.surface_position, r.surface_load + noise,
        strokes_per_minute=10.0, discharge_pressure=pd, damping_factor=0.3,
    )  # fmt: skip
    assert _pump_load_error(r, d.pump_load) < 0.01


@pytest.mark.slow
def test_damping_estimate_from_a_noisy_position(
    measured: tuple[RodString, RodPumpResult, float],
) -> None:
    """Noise in the position takes power out of the pump card, like damping: 5 % in c."""
    rods, r, pd = measured
    n = r.surface_position.size
    velocity = (np.roll(r.pump_position, -1) - np.roll(r.pump_position, 1)) / (2 * 6.0 / n)
    hydraulic = float(np.mean(r.pump_load * velocity))
    noisy = r.surface_position + np.random.default_rng(2).normal(0.0, 0.002, n)
    kw: dict[str, Any] = {
        "strokes_per_minute": 10.0,
        "hydraulic_power": hydraulic,
        "discharge_pressure": pd,
    }
    true = math.pi * rods.sound_speed * 0.3 / (2 * rods.length)
    assert estimate_damping(rods, noisy, r.surface_load, **kw) == pytest.approx(true, rel=5e-3)
    as_given = estimate_damping(rods, noisy, r.surface_load, position_harmonics=None, **kw)
    assert as_given < 0.97 * true


def test_twenty_harmonics_hold_the_motion_of_a_beam_unit() -> None:
    """Three unit geometries: within a billionth of the stroke."""
    theta = 2.0 * math.pi * np.arange(2000) / 2000
    dims = {
        "class_i": (111.0, 96.05, 114.0, 37.0, 151.34, 96.0),
        "class_iii": (222.0, 186.0, 135.75, 31.5, 169.37, 124.0),
        "air_balanced": (150.0, 80.0, 110.0, 36.0, 120.0, 80.0),
    }
    for geometry, (a, c, p, r, k, i) in dims.items():
        unit = PumpingUnit(
            geometry=geometry,  # type: ignore[arg-type]
            a=a * IN, c=c * IN, p=p * IN, r=r * IN, k=k * IN, i=i * IN,
            strokes_per_minute=10.0,
        )  # fmt: skip
        position = np.asarray(unit.position(theta), dtype=float)
        kept = _first_harmonics(position, 20)
        assert np.max(np.abs(kept - position)) < 1e-9 * unit.stroke_length
        assert np.max(np.abs(_first_harmonics(position, 5) - position)) > 1e-5 * unit.stroke_length


@given(
    amplitudes=st.lists(st.floats(-1.0, 1.0), min_size=1, max_size=12),
    phase=st.floats(0.0, 6.0),
    mean=st.floats(-5.0, 5.0),
    extra=st.integers(0, 30),
    points=st.sampled_from([64, 101, 400]),
)
def test_first_harmonics_keep_what_they_should(
    amplitudes: list[float], phase: float, mean: float, extra: int, points: int
) -> None:
    """A series of K harmonics is unchanged by K or more, and the mean always stays."""
    theta = 2.0 * math.pi * np.arange(points) / points
    k = len(amplitudes)
    series = np.full(points, mean)
    for j, a in enumerate(amplitudes):
        series = series + a * np.cos((j + 1) * theta + phase)
    kept = _first_harmonics(series, k + extra)
    np.testing.assert_allclose(kept, series, rtol=0, atol=1e-12)
    np.testing.assert_allclose(_first_harmonics(series, None), series, rtol=0, atol=0)
    # Fewer harmonics: the mean and the first ones, and the same again if repeated.
    fewer = _first_harmonics(series, 1)
    assert float(np.mean(fewer)) == pytest.approx(float(np.mean(series)), abs=1e-12)
    expected = mean + amplitudes[0] * np.cos(theta + phase)
    np.testing.assert_allclose(fewer, expected, rtol=0, atol=1e-12)
    np.testing.assert_allclose(_first_harmonics(fewer, 1), fewer, rtol=0, atol=1e-12)
