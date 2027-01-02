"""Numbers far from any well: a refusal or a status, and no exception of Python's arithmetic.

The flow correlations, the march of a traverse, the inflow curves and the rod pump compute
with the floats of Python, which raise ``OverflowError`` where a power is too large and
``ZeroDivisionError`` where a difference vanishes. Until 1.1 a caller of the library got
that exception (issue #429); now the calculation ends as the others do that have no result.
"""

from __future__ import annotations

import math
import re
import sys
import warnings
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

import rodlift.traverse.march as march
from rodlift import units
from rodlift.exceptions import CorrelationDomainError, InvalidInputError, RodliftError
from rodlift.flow import (
    FlowState,
    GradientResult,
    available_correlations,
    patterns,
    pressure_gradient,
)
from rodlift.inflow import CompositeIPR, FetkovichIPR, LinearIPR, VogelIPR, WigginsIPR
from rodlift.nodal import operating_point, tubing_outflow
from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    DiagnosticMethod,
    Pump,
    PumpingUnit,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
    diagnose,
    estimate_damping,
    simulate,
)
from rodlift.traverse import Pipe, PipeSection, pressure_traverse, shiu_beggs_relaxation_distance

IN = units.INCH
DAY = units.M3_PER_DAY
WELL: dict[str, float] = {
    "depth": 1500.0, "diameter": 2.441 * IN, "inclination": math.pi / 2, "string": 0.0,
    "api": 30.0, "gas_sg": 0.7, "gor": 60.0, "water_cut": 0.10,
    "rate": 20.0 * DAY, "pressure": 0.5e6, "inlet": 343.15, "outlet": 298.15,
}  # fmt: skip
INFLOW: dict[str, float] = {
    "reservoir": 9.0e6, "test_rate": 20.0 * DAY, "test_pressure": 5.0e6, "index": 1.0e-10,
    "bubble_point": 8.0e6, "exponent": 0.8, "efficiency": 0.9, "water_cut": 0.10, "share": 0.5,
}  # fmt: skip
ROD_PUMP: dict[str, float] = {
    "length": 1500.0, "rod": 0.75 * IN, "polished": 1.25 * IN, "density": 7850.0,
    "modulus": 2.07e11, "weight": 1.0868, "inside": 2.441 * IN, "outside": 2.875 * IN,
    "steel": 2.07e11, "plunger": 1.75 * IN, "dead_space": 0.3, "stroke": 2.5, "speed": 8.0,
    "coefficient": 0.5, "intake": 2.0e6, "wellhead": 1.0e6, "discharge": 1.177e7,
    "viscosity": 5.0e-3, "factor": 0.05, "compressibility": 4.5e-10, "bottom": 343.0,
    "top": 300.0, "position": 1.2, "load": 4.0e4, "damping": 0.5,
}  # fmt: skip


def pipe(w: dict[str, float]) -> Pipe:
    return Pipe(
        (
            PipeSection(
                length=w["depth"],
                inclination=w["inclination"],
                diameter=w["diameter"],
                roughness=0.0,
                inner_string_diameter=w["string"],
            ),
        )
    )


def oil(w: dict[str, float]) -> BlackOil:
    return BlackOil(api=w["api"], gas_sg=w["gas_sg"], gor=w["gor"], water_cut=w["water_cut"])


def traverse(change: dict[str, float], **options: Any) -> str:
    w = {**WELL, **change}
    return pressure_traverse(
        pipe(w), oil(w), liquid_rate=w["rate"], pressure=w["pressure"],
        inlet_temperature=w["inlet"], outlet_temperature=w["outlet"],
        **{"start": "outlet", **options},
    ).status  # fmt: skip


def point(
    inflow: Any, change: dict[str, float] | None = None, *, tolerance: float = 1e-6, **options: Any
) -> str:
    w = {**WELL, **(change or {})}
    outflow = tubing_outflow(
        pipe(w), oil(w), wellhead_pressure=w["pressure"], bottomhole_temperature=w["inlet"],
        surface_temperature=w["outlet"], **options,
    )  # fmt: skip
    return operating_point(inflow, outflow, points=5, tolerance=tolerance).status


def string(w: dict[str, float]) -> RodString:
    return RodString(
        (RodSection(length=w["length"], diameter=w["rod"]),),
        polished_rod_diameter=w["polished"],
        density=w["density"],
        elastic_modulus=w["modulus"],
        weight_factor=w["weight"],
    )


def pumped(change: dict[str, float], **options: Any) -> str:
    w = {**ROD_PUMP, **change}
    return simulate(
        string(w),
        Tubing(inner_diameter=w["inside"], outer_diameter=w["outside"], elastic_modulus=w["steel"]),
        Pump(plunger_diameter=w["plunger"], dead_space=w["dead_space"]),
        SurfaceMotion(
            stroke_length=w["stroke"], strokes_per_minute=w["speed"],
            cosine_coefficients=(0.0,), sine_coefficients=(w["coefficient"],), position_offset=0.5,
        ),
        oil(WELL),
        intake_pressure=w["intake"], wellhead_pressure=w["wellhead"],
        discharge_pressure=w["discharge"], pump_temperature=w["bottom"],
        surface_temperature=w["top"], damping_viscosity=w["viscosity"],
        damping_factor=w["factor"], water_compressibility=w["compressibility"], **options,
    ).status  # fmt: skip


THETA = np.arange(48) * (2.0 * math.pi / 48)


def diagnosed(change: dict[str, float], **options: Any) -> str:
    w = {**ROD_PUMP, **change}
    r = diagnose(
        string(w),
        w["position"] * (1.0 - np.cos(THETA)),
        w["load"] * (1.0 + 0.25 * np.sin(THETA)),
        strokes_per_minute=w["speed"],
        discharge_pressure=w["discharge"],
        wellhead_pressure=w["wellhead"],
        damping_coefficient=w["damping"],
        **options,
    )
    for numbers in (r.pump_position, r.pump_load, r.min_load, r.max_load, r.min_stress):
        assert np.all(np.isfinite(numbers))
    return "ok"


def quietly(call: Callable[[], str]) -> str:
    """The status of a call, or ``"refused"`` with the message of the refusal."""
    with warnings.catch_warnings():
        # Of rodlift, and those of NumPy from the arrays of the fluid model.
        warnings.simplefilter("ignore")
        try:
            return call()
        except InvalidInputError as error:
            return f"refused: {error}"


BEYOND = "is beyond the numbers that the calculation holds, from 1e-30 to 1e+30"
CompositeAt = CompositeIPR.from_test
THE_CALLS_OF_THE_ISSUE: dict[str, tuple[Callable[[], str], str]] = {
    "a rate of 1e160 m3/d": (lambda: traverse({"rate": 1e160 * DAY}), "out_of_correlation_domain"),
    "a rate of 1e-300 m3/d": (
        lambda: traverse({"rate": 1e-300 * DAY}, method="beggs_brill"),
        "out_of_correlation_domain",
    ),
    "a rate of 1e300 m3/d": (
        lambda: traverse({"rate": 1e300 * DAY}, method="hagedorn_brown"),
        "out_of_correlation_domain",
    ),
    "a gas-oil ratio": (lambda: traverse({"gor": 1e300}), "out_of_correlation_domain"),
    "a diameter of 1e300 m": (
        lambda: traverse({"diameter": 1e300}),
        f"section diameter = 1e+300 {BEYOND}",
    ),
    "a diameter of 1e100 m": (
        lambda: traverse({"diameter": 1e100}, method="beggs_brill"),
        f"section diameter = 1e+100 {BEYOND}",
    ),
    "a pipe of 5e-324 m": (
        lambda: traverse({"depth": 5e-324}),
        f"section length = 5e-324 {BEYOND}",
    ),
    "a gas gravity": (
        lambda: traverse({"gas_sg": 1e300}, temperature_model="shiu_beggs"),
        "the relaxation distance of Shiu and Beggs has no value",
    ),
    "an index of 1e-300 m3/d/kPa": (
        lambda: point(LinearIPR(9.0e6, 1e-300 * DAY / 1e3), method="beggs_brill"),
        "outflow_undefined",
    ),
    "an index of 1e300 m3/d/kPa": (
        lambda: point(LinearIPR(9.0e6, 1e300 * DAY / 1e3)),
        "outflow_undefined",
    ),
    "rods of 1e-300 m": (
        lambda: pumped({"rod": 1e-300}),
        f"rod section diameter = 1e-300 {BEYOND}",
    ),
    "tubing of 1e300 m": (
        lambda: pumped({"outside": 1e300}),
        f"tubing outer_diameter = 1e+300 {BEYOND}",
    ),
    "a polished rod of 1e300 m": (
        lambda: pumped({"polished": 1e300}),
        f"polished_rod_diameter = 1e+300 {BEYOND}",
    ),
    "a plunger of 1e300 m": (
        lambda: pumped({"plunger": 1e300}),
        f"plunger_diameter = 1e+300 {BEYOND}",
    ),
    "a rod string of 1e-320 m": (
        lambda: pumped({"length": 1e-320}),
        f"rod section length = 1e-320 {BEYOND}",
    ),
    "a viscosity of 1e308 Pa s": (
        lambda: pumped({"viscosity": 1e308}),
        "damping_viscosity = 1e+308 is beyond the numbers that the calculation holds, from 0 to",
    ),
    "a diagnosis of rods of 1e300 m": (
        lambda: diagnosed({"rod": 1e300}),
        f"rod section diameter = 1e+300 {BEYOND}",
    ),
    "a diagnosis with a polished rod of 1e300 m": (
        lambda: diagnosed({"polished": 1e300}),
        f"polished_rod_diameter = 1e+300 {BEYOND}",
    ),
    "a diagnosis at 1e-300 strokes/min": (
        lambda: diagnosed({"speed": 1e-300}),
        f"strokes_per_minute = 1e-300 {BEYOND}",
    ),
    "a diagnosis at 1e300 strokes/min": (
        lambda: diagnosed({"speed": 1e300}),
        f"strokes_per_minute = 1e+300 {BEYOND}",
    ),
    "a diagnosis at 1.2e19 strokes/min": (
        lambda: diagnosed({"speed": 1.2e19}),
        "a stress wave takes 0.2921 s to travel this rod string (1500 m)",
    ),
}
"""The two tables of issue #429, but for the rows of ``CompositeIPR``, which has a value."""


@pytest.mark.parametrize("name", THE_CALLS_OF_THE_ISSUE)
def test_a_number_far_from_any_well_ends_in_a_status_or_in_a_refusal(name: str) -> None:
    call, expected = THE_CALLS_OF_THE_ISSUE[name]
    said = quietly(call)
    assert said == expected or said.startswith(f"refused: {expected}"), said


# --------------------------------------------------------------------------- #
# The gradient of a flow
# --------------------------------------------------------------------------- #
STATE = FlowState(
    vsl=1.0, vsg=2.0, rho_l=850.0, rho_g=60.0, mu_l=2e-3, mu_g=1.5e-5, sigma=0.025,
    diameter=0.0762, pressure=8e6, temperature=330.0, z=0.9, gas_sg=0.7, gas_liquid_ratio=100.0,
)  # fmt: skip


def at_a_state(change: dict[str, Any]) -> FlowState:
    return replace(STATE, **change)


@pytest.mark.parametrize("method", available_correlations())
@pytest.mark.parametrize("velocity", [1e-300, 1e160, 1e300])
def test_a_method_without_a_number_at_a_state_says_so(method: str, velocity: float) -> None:
    """Whatever it is that fails: an overflow, a division by zero or the logarithm of zero."""
    state = replace(STATE, vsl=velocity, vsg=velocity)
    state = replace(state, upstream=state, downstream=state, segment_length=10.0)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            result = pressure_gradient(state, method=method)
        except CorrelationDomainError:
            return
    assert math.isfinite(result.total)


def test_the_error_names_the_method_the_state_and_what_to_check() -> None:
    fast = replace(STATE, vsl=1e160, vsg=1e160)
    with pytest.raises(CorrelationDomainError) as refused:
        pressure_gradient(fast, method="beggs_brill")
    assert str(refused.value) == (
        "beggs_brill has no value at superficial velocities of 1e+160 m/s of a liquid of 850 "
        "kg/m³ and 1e+160 m/s of a gas of 60 kg/m³, in a diameter of 0.0762 m at 8e+06 Pa: its "
        "arithmetic fails there. Check the rate, the fluid and the diameter, with their units"
    )
    assert isinstance(refused.value.__cause__, OverflowError)


@pytest.mark.parametrize(
    ("change", "cause"),
    [
        ({"vsl": 1e160}, OverflowError),  # a square that is too large raises
        ({"vsl": 1.7e308}, type(None)),  # a product that is too large is infinite
        ({"vsl": 1e-3, "rho_l": 1e307}, ValueError),  # math domain error
    ],
)
def test_the_gradient_of_one_phase_without_a_number_says_so(
    change: dict[str, float], cause: type[object]
) -> None:
    state = at_a_state({**change, "vsg": 0.0})
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with pytest.raises(CorrelationDomainError) as refused:
            pressure_gradient(state)
    assert str(refused.value).startswith("the pressure gradient of one phase has no value at ")
    assert isinstance(refused.value.__cause__, cause)


def test_an_error_that_a_method_raises_itself_keeps_its_words() -> None:
    dense = replace(STATE, rho_g=900.0)
    with pytest.raises(CorrelationDomainError, match="needs a gas lighter than the liquid"):
        pressure_gradient(dense, method="aziz_govier_fogarasi")
    with pytest.raises(InvalidInputError, match="temperature"):
        pressure_gradient(replace(STATE, temperature=None), method="olujic")


@pytest.mark.parametrize("error", [ZeroDivisionError, OverflowError, ValueError])
def test_what_a_correlation_of_the_users_raises_is_theirs(error: type[Exception]) -> None:
    """A defect of a function that is not rodlift's is not taken for the end of its domain."""

    def broken(state: FlowState) -> GradientResult:
        raise error("of mine")

    with pytest.raises(error, match=r"^of mine$"):
        pressure_gradient(STATE, method=broken)
    with pytest.raises(error, match=r"^of mine$"):
        traverse({}, method=broken)


def test_a_fluid_whose_state_has_no_number_ends_the_traverse(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The arithmetic of the state itself, before that of the correlation."""

    def fails(*args: Any, **kwargs: Any) -> Any:
        raise ZeroDivisionError("float division by zero")

    monkeypatch.setattr(march, "flow_state", fails)
    assert quietly(partial(traverse, {})) == "out_of_correlation_domain"


@pytest.mark.parametrize(
    ("change", "cause"),
    [
        ({"vsl": 1e200, "vsg": 1e200}, OverflowError),
        ({"rho_g": 5e-324}, ZeroDivisionError),
        ({"rho_l": 60.0}, ZeroDivisionError),  # a gas as heavy as the liquid
        ({"rho_l": 10.0}, ValueError),  # and one that is heavier
    ],
)
def test_the_map_of_flow_patterns_without_a_number_says_so(
    change: dict[str, float], cause: type[Exception]
) -> None:
    state = at_a_state({**change, "inclination": math.pi / 2})
    with pytest.raises(CorrelationDomainError) as refused:
        patterns.flow_pattern(state)
    assert str(refused.value).startswith("the map of flow patterns has no value at superficial ")
    assert isinstance(refused.value.__cause__, cause)
    # A refusal of its own is passed on as it is.
    with pytest.raises(InvalidInputError, match=r"^Reynolds number must be positive$"):
        patterns.flow_pattern(replace(STATE, inclination=0.0, vsl=1e-320, vsg=1e-322))


# --------------------------------------------------------------------------- #
# The inflow curves
# --------------------------------------------------------------------------- #
def test_a_composite_curve_without_a_width_is_its_straight_line() -> None:
    """The bubble point is below the rounding of the reservoir pressure: no curve is left."""
    for reservoir, bubble_point in ((1e36, 1e7), (9.0e6, 1e-12)):
        for water_cut in (0.0, 0.1, 1.0):
            ipr = CompositeIPR.from_test(
                reservoir, 20.0 * DAY, pressure=0.5 * reservoir, bubble_point=bubble_point,
                water_cut=water_cut,
            )  # fmt: skip
            line = LinearIPR.from_test(reservoir, 20.0 * DAY, pressure=0.5 * reservoir)
            assert ipr.max_rate == pytest.approx(line.max_rate, rel=1e-12)
            for share in (0.0, 0.25, 0.5, 0.9):
                rate = share * line.max_rate
                assert ipr.pressure(rate) == pytest.approx(line.pressure(rate), rel=1e-12)
                assert ipr.rate(line.pressure(rate)) == pytest.approx(
                    rate, rel=1e-9, abs=1e-9 * line.max_rate
                )
            assert ipr.pressure(ipr.max_rate) == pytest.approx(0.0, abs=1e-9 * reservoir)


def test_the_rate_of_a_composite_curve_is_found_among_the_smallest_numbers() -> None:
    """The bisection ended when its interval was small, and between two neighbours never."""
    ipr = CompositeIPR(1.0, 5e-322, bubble_point=0.5, water_cut=0.2)
    assert ipr.max_rate < 1e-321
    assert 0.0 < ipr.rate(0.6) <= ipr.max_rate


NO_RATE = "the maximum rate of this inflow would be "


@pytest.mark.parametrize(
    ("build", "rate"),
    [
        (lambda: LinearIPR(1e300, 1e300), "inf"),
        (lambda: LinearIPR(1e-300, 1e-300), "0.0"),
        (lambda: VogelIPR(9e6, 5e-324, flow_efficiency=0.1), "0.0"),
        (lambda: VogelIPR.from_test(9e6, 1e300, pressure=9e6 * (1.0 - 1e-15)), "inf"),
        (lambda: FetkovichIPR.from_test(9e6, 1.0, pressure=5e6, exponent=1e10), "inf"),
        (lambda: CompositeIPR(1e300, 1e300, bubble_point=1e7), "nan"),
        (lambda: CompositeIPR(1e-300, 1e-300, bubble_point=1e7), "0.0"),
        (lambda: WigginsIPR(9e6, 1.7e308, max_water_rate=1.7e308), "inf"),
        (lambda: VogelIPR.from_test(9e6, 1.0, pressure=5e6, flow_efficiency=1e-20), "inf"),
    ],
)
def test_an_inflow_whose_maximum_rate_is_no_number_is_refused(
    build: Callable[[], object], rate: str
) -> None:
    with pytest.raises(InvalidInputError) as refused:
        build()
    assert str(refused.value) == (
        f"{NO_RATE}{rate} m³/s, which is no rate: check its pressures and rates, or its "
        "productivity index, with their units"
    )


def test_a_test_at_the_pressure_next_to_that_of_the_reservoir_has_a_curve() -> None:
    """The share of a test in the maximum rate is above zero at the pressure next below it."""
    for reservoir in (9.0e6, 1.0e7, 2.0e7, 12_345_678.9, 3.3e6, 7.7e6):
        beside = math.nextafter(reservoir, 0.0)
        for ipr in (
            VogelIPR.from_test(reservoir, 1e-4, pressure=beside),
            FetkovichIPR.from_test(reservoir, 1e-4, pressure=beside),
            WigginsIPR.from_test(reservoir, 1e-4, water_rate=0.0, pressure=beside),
            WigginsIPR.from_test(reservoir, 0.0, water_rate=1e-4, pressure=beside),
        ):
            assert 1e8 < ipr.max_rate < 1e13


def test_a_relaxation_distance_that_is_no_number_is_refused() -> None:
    given_too: dict[str, float] = {"diameter": 0.062, "api": 30.0, "liquid_density": 870.0}
    for gas_sg, wellhead in ((1e300, None), (1e300, 1e6), (1e-300, None), (1e-300, 1e6)):
        with pytest.raises(InvalidInputError) as refused:
            shiu_beggs_relaxation_distance(
                5.0, gas_sg=gas_sg, wellhead_pressure=wellhead, **given_too
            )
        assert str(refused.value) == (
            "the relaxation distance of Shiu and Beggs has no value that a number of the computer "
            f"can hold at a mass rate of 5 kg/s, a diameter of 0.062 m, 30 °API, a gas gravity of "
            f"{gas_sg:.4g} and a liquid of 870 kg/m³: check them, with their units"
        )


# --------------------------------------------------------------------------- #
# The bounds of the numbers of a pipe and of a rod pump
# --------------------------------------------------------------------------- #
def unit(change: dict[str, float]) -> PumpingUnit:
    dimensions: dict[str, Any] = {"a": 2.8, "c": 2.4, "p": 2.9, "r": 0.94, "k": 3.8, "i": 2.4}
    return PumpingUnit(geometry="class_i", **{"strokes_per_minute": 8.0, **dimensions, **change})


POSITIVE = {
    "depth": "section length", "diameter": "section diameter", "length": "rod section length",
    "rod": "rod section diameter", "polished": "polished_rod_diameter", "density": "rod density",
    "modulus": "rod elastic_modulus", "weight": "weight_factor", "inside": "tubing inner_diameter",
    "steel": "tubing elastic_modulus", "plunger": "plunger_diameter", "dead_space": "dead_space",
    "stroke": "stroke_length", "speed": "strokes_per_minute", "intake": "intake_pressure",
    "wellhead": "wellhead_pressure", "discharge": "discharge_pressure",
    "bottom": "pump_temperature", "top": "surface_temperature",
    "compressibility": "water_compressibility",
}  # fmt: skip


@pytest.mark.parametrize("field", POSITIVE)
def test_the_bounds_of_a_positive_number(field: str) -> None:
    """At a bound the number is taken, and just beyond it refused, by its name."""
    call: Callable[..., str] = traverse if field in WELL else pumped
    said = f"refused: {POSITIVE[field]} = "
    small, large = math.nextafter(1e-30, 0.0), math.nextafter(1e30, math.inf)
    if field == "inside":  # the outside diameter is above it
        assert quietly(partial(call, {field: small})).startswith(f"{said}{small!r} {BEYOND}")
        beyond = {field: large, "outside": 1e40}
        assert quietly(partial(call, beyond)).startswith(f"{said}{large!r} {BEYOND}")
        return
    for value in (small, large):
        assert quietly(partial(call, {field: value})) == (
            f"{said}{value!r} {BEYOND}: check its value and its unit"
        )
    quick: dict[str, int] = {"segments": 5}
    if call is pumped:
        quick = {"points_per_cycle": 50, "cycles": 1}
    for value in (1e-30, 1e30):
        assert BEYOND not in quietly(partial(call, {field: value}, **quick))


FROM_ZERO = "is beyond the numbers that the calculation holds, from 0 to 1e+30"


def test_a_number_that_may_be_zero_may_be_as_near_to_it_as_a_float_is() -> None:
    """What the fit of a motion leaves of a coefficient that is zero is a number like 1e-35."""
    for field in ("viscosity", "factor", "coefficient"):
        for value in (5e-324, 1e-35):
            said = quietly(partial(pumped, {field: value}, points_per_cycle=200, cycles=1))
            assert "beyond the numbers" not in said
    for field, name in (
        ("viscosity", "damping_viscosity"), ("factor", "damping_factor"),
        ("coefficient", "a Fourier coefficient"),
    ):  # fmt: skip
        said = quietly(partial(pumped, {field: 1.1e30}))
        assert said.startswith(f"refused: {name} = 1.1e+30 {FROM_ZERO}")
    assert quietly(lambda: pumped({"coefficient": -1.1e30})).startswith(
        f"refused: a Fourier coefficient = 1.1e+30 {FROM_ZERO}"
    )


def test_the_bounds_of_a_diagnosis_and_of_a_pumping_unit() -> None:
    for field, name in (
        ("position", "the largest surface_position"), ("load", "the largest surface_load"),
        ("damping", "the damping coefficient"),
    ):  # fmt: skip
        assert quietly(partial(diagnosed, {field: 1e31})).startswith(f"refused: {name} = ")
        assert quietly(partial(diagnosed, {field: 0.0})) == "ok"
    for field in ("speed", "discharge", "wellhead"):
        for value in (1e-31, 1e31):
            said = quietly(partial(diagnosed, {field: value}))
            assert said.startswith(f"refused: {POSITIVE[field]} = {value!r} {BEYOND}")
    for field in ("a", "c", "p", "r", "k", "i", "strokes_per_minute"):
        for value in (1e-31, 1e31):
            with pytest.raises(InvalidInputError, match=f"^{field} = {re.escape(repr(value))} is"):
                unit({field: value})


def test_a_damping_that_a_card_does_not_give_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """The secant divided by the change of the power, and the first step by the stroke."""
    # A pump whose power does not answer to the damping.
    monkeypatch.setattr(
        sys.modules["rodlift.rodpump.diagnose"],
        "diagnose",
        lambda *_, **__: SimpleNamespace(pump_power=2000.0),
    )

    def damping(position: Any) -> float:
        return estimate_damping(
            string(ROD_PUMP), position, 4.0e4 + 1.0e4 * np.sin(THETA), strokes_per_minute=8.0,
            discharge_pressure=1.177e7, hydraulic_power=1000.0,
        )  # fmt: skip

    with pytest.raises(InvalidInputError, match=r"^damping estimate did not converge$"):
        damping(1.2 * (1.0 - np.cos(THETA)))
    for still in (np.zeros(48), 1e-170 * (1.0 - np.cos(THETA))):
        with pytest.raises(InvalidInputError, match=r"^the polished rod does not move in the surf"):
            damping(still)


@pytest.mark.parametrize("method", ["fourier", "finite_difference"])
@pytest.mark.parametrize("length", [1e-9, 1e-12, 1e-14, 1e-30])
def test_a_section_of_rods_without_a_length_to_speak_of_changes_nothing(
    length: float, method: DiagnosticMethod
) -> None:
    """The Fourier method looked for the nodes of a section by their depth, and found none.

    The finite differences took the load in a section from its stretch, which has no digits
    left in a short one: 2.134 m of pump stroke with a first section of 1e-14 m, and not
    1.988 m, in the string of issue #437.
    """
    card = 1.2 * (1.0 - np.cos(THETA)), 4.0e4 + 1.0e4 * np.sin(THETA)

    def at_the_pump(rods: RodString) -> Any:
        return diagnose(
            rods, *card, strokes_per_minute=8.0, discharge_pressure=1.177e7, method=method
        )

    upper = RodSection(length=600.0, diameter=0.875 * IN)
    lower = RodSection(length=900.0, diameter=0.75 * IN)
    whole = replace(string(ROD_PUMP), sections=(upper, lower))
    plain = at_the_pump(whole)
    sliver = RodSection(length=length, diameter=0.75 * IN)
    for sections in ((sliver, upper, lower), (upper, sliver, lower), (upper, lower, sliver)):
        r = at_the_pump(replace(whole, sections=sections))
        assert len(r.depth) == len(plain.depth) + 2  # its node, and the change of section
        np.testing.assert_allclose(r.pump_load, plain.pump_load, rtol=0.0, atol=1e-4)  # N
        np.testing.assert_allclose(r.pump_position, plain.pump_position, rtol=0.0, atol=1e-9)
        assert r.pump_power == pytest.approx(plain.pump_power, rel=1e-9)


@pytest.mark.parametrize("method", ["fourier", "finite_difference"])
def test_a_string_without_a_length_to_speak_of_moves_as_the_polished_rod(
    method: DiagnosticMethod,
) -> None:
    alone = diagnose(
        string({**ROD_PUMP, "length": 1e-12}), 1.2 * (1.0 - np.cos(THETA)),
        4.0e4 + 1.0e4 * np.sin(THETA), strokes_per_minute=8.0, discharge_pressure=1.177e7,
        method=method,
    )  # fmt: skip
    np.testing.assert_allclose(np.ptp(alone.pump_position), 2.4, rtol=1e-9)


def test_a_diagnosis_without_finite_numbers_is_refused() -> None:
    """With a damping far from any well the Fourier method gave NaN, and said nothing."""
    assert quietly(lambda: diagnosed({"damping": 1e6}, method="fourier")) == (
        "refused: with a damping coefficient of 1e+06 1/s this card and this rod string give no "
        "finite numbers at the pump: check the damping, the card and the sections of the "
        "string, with their units"
    )


# --------------------------------------------------------------------------- #
# Any number in any place
# --------------------------------------------------------------------------- #
EXTREMES = (0.0, 5e-324, 1e-300, 1e-160, 1e-12, 1e36, 1e160, 1e300, 1.7e308)


ANY_NUMBER = st.one_of(
    st.sampled_from(EXTREMES),
    st.floats(-323.0, 308.0).map(lambda x: 10.0**x),
    st.floats(-31.0, 31.0).map(lambda x: 10.0**x),
)
"""Anything that a float holds from zero up."""


def anywhere(base: dict[str, float]) -> st.SearchStrategy[dict[str, float]]:
    """One to three of the numbers, each anything that a float holds from zero up."""
    return st.dictionaries(st.sampled_from(sorted(base)), ANY_NUMBER, min_size=1, max_size=3)


def ends_well(call: Callable[[], str]) -> None:
    """A status or an error of rodlift: any other exception fails the test."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            call()
        except RodliftError as error:
            said = str(error)
        else:
            return
    assert "this is a defect of rodlift" not in said


@settings(max_examples=250, deadline=None)
@given(
    change=anywhere(WELL),
    method=st.sampled_from(available_correlations()),
    start=st.sampled_from(("inlet", "outlet")),
    model=st.sampled_from(("linear", "shiu_beggs")),
    patterns=st.booleans(),
)
def test_a_traverse_ends_well_whatever_its_numbers(
    change: dict[str, float], method: str, start: str, model: str, patterns: bool
) -> None:
    options = {"start": start, "temperature_model": model, "flow_patterns": patterns}
    ends_well(lambda: traverse(change, method=method, segments=12, **options))


def an_inflow(kind: str, change: dict[str, float]) -> Any:
    w = {**INFLOW, **change}
    p, q = w["reservoir"], w["test_rate"]
    if kind == "linear":
        return LinearIPR(p, w["index"])
    if kind == "vogel":
        return VogelIPR.from_test(
            p, q, pressure=w["test_pressure"], flow_efficiency=w["efficiency"]
        )
    if kind == "fetkovich":
        return FetkovichIPR.from_test(p, q, pressure=w["test_pressure"], exponent=w["exponent"])
    if kind == "composite":
        return CompositeIPR(p, w["index"], bubble_point=w["bubble_point"], water_cut=w["water_cut"])
    if kind == "composite of a test":
        return CompositeIPR.from_test(
            p, q, pressure=w["test_pressure"], bubble_point=w["bubble_point"],
            water_cut=w["water_cut"],
        )  # fmt: skip
    return WigginsIPR.from_test(p, q, water_rate=q * w["water_cut"], pressure=w["test_pressure"])


KINDS = ("linear", "vogel", "fetkovich", "composite", "composite of a test", "wiggins")


@settings(max_examples=400, deadline=None)
@example(change={"index": 1.7e308, "reservoir": 1.0, "share": 0.0}, kind="composite")
@given(change=anywhere(INFLOW), kind=st.sampled_from(KINDS))
def test_an_inflow_ends_well_whatever_its_numbers(change: dict[str, float], kind: str) -> None:
    def call() -> str:
        ipr = an_inflow(kind, change)
        share = min({**INFLOW, **change}["share"], 1.0)
        most = ipr.max_rate
        assert 0.0 < most < math.inf
        assert 0.0 <= ipr.pressure(share * most) < math.inf
        assert 0.0 <= ipr.rate(share * ipr.reservoir_pressure) <= most * (1.0 + 1e-9)
        return "ok"

    ends_well(call)


SHARES = (0.0, 0.1, 0.5, 0.62, 0.9, 1.0)


@pytest.mark.parametrize(
    ("rates", "pressures"),  # as powers of two, whose quotient a float holds too
    [(0, 0), (-900, 0), (-550, 0), (-200, 0), (200, 0), (550, 0), (900, 0), (1023, 400),
     (-550, 400), (-900, -400), (550, -400), (0, 400), (0, -400)],
)  # fmt: skip
@pytest.mark.parametrize("kind", KINDS)
def test_an_inflow_is_the_same_at_every_size_of_its_rates_and_pressures(
    kind: str, rates: int, pressures: int
) -> None:
    """A power of two changes no digit: neither do the curves, whose equations are of ratios.

    A square of a rate beyond 1e154 m³/s, or below 1e-154, is no number that a float holds,
    and neither is eighty times a rate beyond 2e306 m³/s.
    """

    def curve(q: float, p: float) -> list[float]:
        index, bubble_point = 1.0e-10 * q / p, 8.0e6 * p
        ipr = an_inflow(kind, {
            "reservoir": 9.0e6 * p, "test_rate": 2.5e-4 * q, "test_pressure": 5.0e6 * p,
            "index": index, "bubble_point": bubble_point,
        })  # fmt: skip
        at = [ipr.rate(share * ipr.reservoir_pressure) / q for share in SHARES]
        return [*at, *(ipr.pressure(share * ipr.max_rate) / p for share in SHARES)]

    assert curve(2.0**rates, 2.0**pressures) == curve(1.0, 1.0)


@settings(max_examples=60, deadline=None)
@given(
    well=anywhere(WELL),
    inflow=anywhere(INFLOW),
    kind=st.sampled_from(KINDS),
    method=st.sampled_from(available_correlations()),
    tolerance=ANY_NUMBER,
)
def test_an_operating_point_ends_well_whatever_its_numbers(
    well: dict[str, float], inflow: dict[str, float], kind: str, method: str, tolerance: float
) -> None:
    ends_well(lambda: point(an_inflow(kind, inflow), well, method=method, segments=4))
    ends_well(lambda: point(an_inflow(kind, {}), well, method=method, segments=4))
    ends_well(lambda: point(an_inflow(kind, inflow), {}, method=method, segments=4))
    ends_well(
        lambda: point(an_inflow(kind, {}), {}, method=method, segments=4, tolerance=tolerance)
    )


@settings(max_examples=300, deadline=None)
@example({"test_rate": 5e-324}, "vogel", 0.3, 0.0, 5, 1e-6)
@example({"test_rate": 1e-320}, "fetkovich", 0.3, 0.0, 40, 1e-6)
@example({"test_rate": 1e-318}, "wiggins", 0.3, 0.1, 5, sys.float_info.epsilon)
@example(
    {"test_rate": 1e-319, "reservoir": 1.0, "test_pressure": 0.5}, "composite of a test",
    0.5, 0.0, 3, 1e-6,
)  # fmt: skip
@example({"index": 5e-324, "reservoir": 1.0}, "linear", 0.3, 0.0, 5, 1e-6)
@example({"index": 1e-320, "reservoir": 1.0, "bubble_point": 0.5}, "composite", 0.1, 0.0, 5, 1e-6)
@example({}, "linear", 0.3, 0.1, 5, 1.2e-16)
@example({}, "vogel", 0.3, 0.1, 5, 5e-324)
@given(
    inflow=anywhere(INFLOW),
    kind=st.sampled_from(KINDS),
    start=ANY_NUMBER,  # outflow pressure at zero rate / reservoir pressure
    rise=ANY_NUMBER,  # its rise up to the maximum rate / reservoir pressure
    points=st.integers(2, 40),
    tolerance=ANY_NUMBER,
)
def test_an_operating_point_of_curves_in_closed_form_ends_well_whatever_its_numbers(
    inflow: dict[str, float], kind: str, start: float, rise: float, points: int, tolerance: float
) -> None:
    """The outflow is a straight line, which has a value at every rate: the search bisects.

    Until 1.2 it did not end with a tolerance below the distance between two floats, nor
    between two of the smallest floats (issue #534). The line counts the rates asked of
    it, and fails a search that asks for more than its 75 beyond the scan.
    """

    def call() -> str:
        ipr = an_inflow(kind, inflow)
        asked: list[float] = []

        def outflow(rate: float) -> float:
            asked.append(rate)
            assert len(asked) <= points + 75, "the search asks for more rates than its bound"
            return float((start + rise * (rate / ipr.max_rate)) * ipr.reservoir_pressure)

        return operating_point(ipr, outflow, points=points, tolerance=tolerance).status

    ends_well(call)


@settings(max_examples=150, deadline=None)
@given(change=anywhere(ROD_PUMP))
def test_a_simulation_and_a_diagnosis_end_well_whatever_their_numbers(
    change: dict[str, float],
) -> None:
    ends_well(lambda: pumped(change, points_per_cycle=400, cycles=2))
    ends_well(lambda: diagnosed(change))
    ends_well(lambda: diagnosed(change, method="fourier"))
