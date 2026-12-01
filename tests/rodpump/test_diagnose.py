"""Diagnostic analysis against exact solutions, the predictive simulator and published data."""

from __future__ import annotations

import itertools
import math
import warnings

import numpy as np
import pytest

from rodlift.exceptions import CorrelationRangeWarning
from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    DiagnosticMethod,
    Pump,
    RodPumpResult,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
    diagnose,
    estimate_damping,
    simulate,
)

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
        assert d.pump_stroke == pytest.approx(np.ptp(r.pump_position), rel=0.005)
        assert d.max_load[0] == pytest.approx(r.peak_polished_rod_load)
        cards[method] = d.pump_load
    assert np.max(np.abs(cards["fourier"] - cards["finite_difference"])) < 0.002 * fluid_load


@pytest.mark.slow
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
    hanging = weight - gauge(rods.length) * secs[-1].area
    z = 0.0
    for upper, lower in itertools.pairwise(secs):
        z += upper.length
        hanging -= gauge(z) * (upper.area - lower.area)
    hanging -= (pwh - P_ATM) * (math.pi * rods.polished_rod_diameter**2 / 4 - secs[0].area)
    d = diagnose(
        rods,
        np.zeros(64),
        np.full(64, hanging),
        strokes_per_minute=10.0,
        discharge_pressure=pd,
        wellhead_pressure=pwh,
    )
    assert d.pump_load == pytest.approx(np.full(64, -(pd - P_ATM) * secs[-1].area), abs=1e-6)
    assert d.pump_stroke == pytest.approx(0.0, abs=1e-12)
    assert np.all(np.diff(d.max_load) < 0.0)  # load falls with depth: weight below shrinks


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
    assert d.pump_stroke / IN == pytest.approx(48.5, abs=1.5)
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
    with pytest.raises(ValueError, match="hydraulic power"):
        estimate_damping(
            rods, y, f, hydraulic_power=1.0, strokes_per_minute=10.0, discharge_pressure=1e7
        )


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
