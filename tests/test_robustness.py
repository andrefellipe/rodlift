"""Regression tests for edge cases found in a numerical-robustness review."""

from __future__ import annotations

import math
import warnings

import numpy as np
import pytest

from rodlift.exceptions import CorrelationRangeWarning, UnitsWarning
from rodlift.flow import FlowState, pressure_gradient
from rodlift.flow.holdup import liquid_holdup
from rodlift.flow.oil_water import in_situ_water_holdup, liquid_mixture_density
from rodlift.inflow import VogelIPR
from rodlift.nodal import tubing_outflow
from rodlift.pvt import BlackOil, oil
from rodlift.pvt.liquid import liquid_viscosity
from rodlift.rodpump import PumpingUnit, damping_coefficients, surface_liquid_rate
from rodlift.traverse import Pipe, PipeSection, Rates, TemperatureProfile, pressure_traverse
from rodlift.traverse.march import flanigan_factor
from rodlift.traverse.temperature import shiu_beggs_relaxation_distance


def test_nearly_dead_oil_has_a_physical_bubble_point() -> None:
    # Standing's bubble point turns negative below a few scf/STB.
    fluid = BlackOil(api=32.0, gas_sg=0.99, gor=0.34)
    assert float(fluid.bubble_point(300.0)) >= 101_325.0
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)  # gas z at 1 bar
        props = fluid.properties(1e5, 300.0)
    assert math.isfinite(float(props.oil_viscosity))


def test_traverse_against_the_flow_down_a_descending_pipe_stops_cleanly() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        r = pressure_traverse(
            Pipe.straight(3000.0, -math.pi / 6, 0.1),
            BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3),
            liquid_rate=300 / 86400,
            pressure=1.5e6,
            start="outlet",
            inlet_temperature=330.0,
            outlet_temperature=300.0,
            method="hagedorn_brown_modified",
        )
    assert r.status == "below_atmospheric"
    assert np.all(r.pressure >= 101_325.0 * (1 - 1e-9))


def test_acceleration_is_finite_at_a_dead_point() -> None:
    unit = PumpingUnit(
        geometry="class_i",
        a=2.9039,
        c=2.9427,
        p=3.8279,
        r=1.0384,
        k=2.9718,
        i=2.5429,
        strokes_per_minute=8.0,
    )
    h = 1e-4
    for theta in (0.0, 2 * math.pi):
        a = unit.acceleration(theta)
        numeric = (
            (unit.velocity(theta + h) - unit.velocity(theta - h)) / (2 * h) * unit.angular_speed
        )
        assert math.isfinite(a)
        assert a == pytest.approx(numeric, rel=1e-3, abs=1e-6)
    for thetas in (np.array([0.0, 1.0, 2 * math.pi]), np.array([1.0, 2.0])):
        np.testing.assert_allclose(
            unit.acceleration(thetas), [unit.acceleration(float(x)) for x in thetas], rtol=1e-12
        )


def test_compressibility_of_heavy_gas_poor_oil() -> None:
    with pytest.warns(CorrelationRangeWarning):
        assert float(oil.oil_compressibility(3e6, 300.0, 20.0, 0.9, 0.9)) < 0.0  # published fit
    with pytest.warns(CorrelationRangeWarning):
        co = float(oil.oil_compressibility(3e6, 300.0, 15.0, 1.0, 0.5, method="trube"))
    assert math.isfinite(co)
    assert co > 0.0
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        props = BlackOil(api=20.0, gas_sg=0.9, gor=5.0).properties(5e6, 300.0)
    assert float(props.oil_compressibility) >= 0.0  # floored in the black-oil model


def test_holdups_stay_physical() -> None:
    hw = in_situ_water_holdup(
        0.868, 0.557, 890.0, 1000.5,
        diameter=0.0876, inclination=-math.radians(60), mu_liquid=0.0164, method="mukhopadhyay",
    )  # fmt: skip
    assert 0.0 <= hw <= 1.0
    # Oil heavier than water: no buoyant slip.
    assert in_situ_water_holdup(
        0.5, 0.5, 1010.0, 1000.0,
        diameter=0.1, inclination=1.0, mu_liquid=1e-3, method="guzhov_litvinov",
    ) == pytest.approx(0.5)  # fmt: skip
    s = FlowState(
        vsl=0.113, vsg=0.006, rho_l=653.0, rho_g=208.0, mu_l=0.28, mu_g=1.5e-5,
        sigma=0.03, diameter=0.0762, pressure=5e6,
    )  # fmt: skip
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        assert liquid_holdup(s, method="chawla") <= 1.0


def test_inputs_are_validated() -> None:
    single = FlowState(
        vsl=1.0, vsg=0.0, rho_l=900.0, rho_g=1.0, mu_l=1e-3, mu_g=1e-5,
        sigma=0.03, diameter=0.1, pressure=1e6,
    )  # fmt: skip
    from rodlift._validate import require_finite  # noqa: PLC0415

    with pytest.raises(ValueError, match="x must be finite"):
        require_finite("x", [1.0, math.nan])
    with pytest.raises(ValueError, match="nope"):
        pressure_gradient(single, method="nope")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="length"):
        PipeSection(length=math.nan, inclination=0.0, diameter=0.1)
    with pytest.raises(ValueError, match="oil rate"):
        Rates(oil=-1.0, water=0.0)
    with pytest.raises(ValueError, match="water_cut"):
        Rates.from_liquid(1e-3, water_cut=2.0)
    with pytest.raises(ValueError, match="inlet_temperature"):
        TemperatureProfile(-5.0, 300.0, 100.0)
    with pytest.raises(ValueError, match="vsg"):
        flanigan_factor(-1.0)
    with pytest.raises(ValueError, match="mass_rate"):
        shiu_beggs_relaxation_distance(
            -1.0, diameter=0.07, api=30.0, gas_sg=0.7, liquid_density=800.0
        )
    with pytest.raises(ValueError, match="water_fraction"):
        liquid_viscosity(1e-3, 5e-4, 2.0)
    with pytest.raises(ValueError, match="water_fraction"):
        liquid_mixture_density(
            2.0, 1.0, 850.0, 1000.0, diameter=0.1, inclination=0.0, mu_liquid=1e-3
        )
    with pytest.raises(ValueError, match="sound_speed"):
        damping_coefficients(
            sound_speed=-1.0, rod_length=1000.0, damping_factor=0.05, viscosity=0.0,
            rod_diameter=0.02, rod_density=7850.0, tubing_inner_diameter=0.06,
            plunger_area=1e-3,
        )  # fmt: skip
    good = {
        "sound_speed": 5000.0, "rod_length": 1000.0, "damping_factor": 0.05, "viscosity": 0.0,
        "rod_diameter": 0.02, "rod_density": 7850.0, "tubing_inner_diameter": 0.06,
        "plunger_area": 1e-3,
    }  # fmt: skip
    with pytest.raises(ValueError, match="viscosity must be non-negative"):
        damping_coefficients(**{**good, "viscosity": -1.0})
    with pytest.raises(ValueError, match="must exceed rod_diameter"):
        damping_coefficients(**{**good, "tubing_inner_diameter": 0.02})
    with pytest.raises(ValueError, match="displacement"):
        surface_liquid_rate(BlackOil(api=30.0, gas_sg=0.7, gor=0.0), 2e6, 330.0, -1.0)


def test_outflow_reports_unit_mistakes() -> None:
    fluid = BlackOil(api=35.0, gas_sg=0.7, gor=150.0, water_cut=0.2)
    with pytest.warns(UnitsWarning, match="wellhead_pressure"):
        tubing_outflow(
            Pipe.vertical_well(2000.0, 0.062),
            fluid,
            wellhead_pressure=200.0,  # psi typed as Pa
            bottom_temperature=360.0,
            surface_temperature=300.0,
        )
    assert VogelIPR(2e7, 1e-3).max_rate > 0.0


def test_dead_liquid_properties_emit_no_gas_warnings() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.5).properties(
            np.linspace(1e5, 2e7, 50), 340.0
        )


def test_more_input_checks() -> None:
    from rodlift.exceptions import ConvergenceWarning, InvalidInputError  # noqa: PLC0415
    from rodlift.flow.patterns import stratified_liquid_level  # noqa: PLC0415
    from rodlift.pvt import PVTTable, gas  # noqa: PLC0415
    from rodlift.pvt.oil import Separator, dead_oil_viscosity, solution_gor  # noqa: PLC0415

    with pytest.raises(InvalidInputError, match="unknown oil-water holdup method"):
        in_situ_water_holdup(
            0.5, 0.5, 850.0, 1000.0, diameter=0.1, inclination=1.0, mu_liquid=1e-3,
            method="nope",  # type: ignore[arg-type]
        )  # fmt: skip
    one_phase = FlowState(
        vsl=1.0, vsg=0.0, rho_l=900.0, rho_g=1.0, mu_l=1e-3, mu_g=1e-5,
        sigma=0.03, diameter=0.1, pressure=1e6, inclination=0.0,
    )  # fmt: skip
    with pytest.raises(InvalidInputError, match="both phases"):
        stratified_liquid_level(one_phase)
    vertical = FlowState(
        vsl=1.0, vsg=1.0, rho_l=900.0, rho_g=10.0, mu_l=1e-3, mu_g=1e-5,
        sigma=0.03, diameter=0.1, pressure=1e6, inclination=math.pi / 2,
    )  # fmt: skip
    with pytest.raises(InvalidInputError, match="roughness"):
        FlowState(
            vsl=1.0, vsg=1.0, rho_l=900.0, rho_g=10.0, mu_l=1e-3, mu_g=1e-5,
            sigma=0.03, diameter=0.1, pressure=1e6, roughness=-1.0,
        )  # fmt: skip
    with pytest.raises(InvalidInputError, match="vertical pipe"):
        stratified_liquid_level(vertical)
    with pytest.raises(InvalidInputError, match="at least two points"):
        PVTTable(pressure=(1e6,), rs=(10.0,), bo=(1.1,), bubble_point=1e6)
    with pytest.raises(InvalidInputError, match="gor must be non-negative"):
        BlackOil(api=30.0, gas_sg=0.7, gor=-1.0)
    with pytest.raises(InvalidInputError, match="must be positive"):
        gas.z_factor_dranchuk_abou_kassem(-1.0, 1.5)
    with pytest.warns(ConvergenceWarning):
        gas.z_factor_dranchuk_abou_kassem(2.0, 1.5, max_iterations=1)
    with pytest.raises(InvalidInputError, match="unknown liquid viscosity method"):
        liquid_viscosity(1e-3, 5e-4, 0.5, method="nope")  # type: ignore[arg-type]
    cold = Separator(pressure=7e5, temperature=250.0)  # below 0 °F
    with pytest.raises(InvalidInputError, match="above 0 °F"):
        solution_gor(5e6, 330.0, 30.0, 0.7, method="kartoatmodjo_schmidt", separator=cold)
    with pytest.raises(InvalidInputError, match="reference viscosity"):
        dead_oil_viscosity(330.0, 30.0, method="astm_d341")
