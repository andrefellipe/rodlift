"""Input validation of the black-oil fluid."""

from __future__ import annotations

import math
import re
import tracemalloc
from typing import Any

import numpy as np
import pytest

from rodlift.exceptions import (
    CorrelationDomainError,
    CorrelationRangeWarning,
    InvalidInputError,
    UnitsWarning,
)
from rodlift.pvt import BlackOil, Correlations, gas, oil


@pytest.mark.parametrize(
    "kw",
    [
        {"api": math.nan},
        {"api": -5.0},
        {"gas_sg": 0.0},
        {"water_sg": math.inf},
        {"gor": math.nan},
        {"y_co2": 1.2},
        {"y_n2": 0.5, "y_co2": 0.6},
    ],
)
def test_black_oil_rejects_bad_inputs(kw: dict[str, Any]) -> None:
    args: dict[str, Any] = {"api": 30.0, "gas_sg": 0.7, "gor": 100.0, "water_cut": 0.2, **kw}
    with pytest.raises(ValueError, match=r"must|sum"):
        BlackOil(**args)


@pytest.mark.filterwarnings("ignore::RuntimeWarning")  # the misread values give NaN
@pytest.mark.filterwarnings("ignore::rodlift.exceptions.RodliftWarning")
def test_black_oil_units_warning() -> None:
    fluid = BlackOil(api=30.0, gas_sg=0.7, gor=100.0, water_cut=0.2)
    # 60 °F given as kelvin: the warning, and then the dead-oil viscosity correlation has
    # no value there (it was NaN with a NumPy warning before #74).
    with (
        pytest.warns(UnitsWarning, match="kelvin"),
        pytest.raises(CorrelationDomainError, match=r"no finite value at 60 K"),
    ):
        fluid.properties(5e6, 60.0)
    with pytest.warns(UnitsWarning, match="pascal"):
        fluid.properties(1500.0, 330.0)


def test_deprecated_method_names_still_work() -> None:
    from rodlift.pvt import Correlations, oil  # noqa: PLC0415

    with pytest.warns(DeprecationWarning, match="vazquez_beggs"):
        c = Correlations(oil_compressibility="vasquez_beggs")  # type: ignore[arg-type]
    assert c.oil_compressibility == "vazquez_beggs"
    with pytest.warns(DeprecationWarning, match="vazquez_beggs"):
        old = oil.solution_gor(2e7, 350.0, 30.0, 0.7, method="vasquez_beggs")  # type: ignore[call-overload]
    assert old == oil.solution_gor(2e7, 350.0, 30.0, 0.7, method="vazquez_beggs")


def test_unknown_method_lists_valid_names() -> None:
    from rodlift.pvt import Correlations  # noqa: PLC0415

    with pytest.raises(ValueError, match="valid: standing, lasater"):
        Correlations(solution_gor="nope")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("rs", "a", "b"), [(50.0, 0.898, 0.931), (400.0, 0.550, 0.721), (1600.0, 0.234, 0.498)]
)
def test_chew_connally_matches_table_3(rs: float, a: float, b: float) -> None:
    """Chew & Connally (1959), Table 3: μ = A μ_od^b."""
    from rodlift import units  # noqa: PLC0415
    from rodlift.pvt import oil  # noqa: PLC0415

    mu_od = units.cp_to_pa_s(10.0)
    mu = oil.live_oil_viscosity(mu_od, units.scf_per_stb_to_m3_per_m3(rs), method="chew_connally")
    assert units.pa_s_to_cp(mu) == pytest.approx(a * 10.0**b, rel=1e-9)


def test_chew_connally_warns_above_its_table() -> None:
    from rodlift import units  # noqa: PLC0415
    from rodlift.pvt import oil  # noqa: PLC0415

    with pytest.warns(CorrelationRangeWarning, match="1600"):
        oil.live_oil_viscosity(1e-3, units.scf_per_stb_to_m3_per_m3(2000.0), method="chew_connally")


def test_gas_solubility_in_water_chart_reading() -> None:
    """Brill & Beggs (1991), Example 2.3: about 14 scf/STB at 2625 psia and 200 °F."""
    from rodlift import units  # noqa: PLC0415
    from rodlift.pvt import water  # noqa: PLC0415

    rw = water.water_gas_solubility(units.psi_to_pa(2625.0), units.degf_to_k(200.0), 1.0)
    assert units.m3_per_m3_to_scf_per_stb(rw) == pytest.approx(14.0, rel=0.05)


# --------------------------------------------------------------------------- #
# Measured viscosities and pour point: used, or refused
# --------------------------------------------------------------------------- #
TWO_POINTS = ((300.0, 0.5), (350.0, 0.1))


def _fluid(method: str = "beggs_robinson", **kw: object) -> BlackOil:
    correlations = Correlations(dead_oil_viscosity=method)  # type: ignore[arg-type]
    return BlackOil(api=30.0, gas_sg=0.7, gor=0.0, correlations=correlations, **kw)  # type: ignore[arg-type]


def test_measured_viscosities_are_returned_at_their_temperatures() -> None:
    """With the method that uses them, the fluid has the viscosities that were measured."""
    fluid = _fluid("astm_d341", viscosity_reference=TWO_POINTS)
    for temperature, viscosity in TWO_POINTS:
        got = float(fluid.properties(1.0e7, temperature).dead_oil_viscosity)
        assert got == pytest.approx(viscosity, rel=1e-9)
    one = _fluid("singh", viscosity_reference=TWO_POINTS[:1])
    assert float(one.properties(1.0e7, 300.0).dead_oil_viscosity) == pytest.approx(0.5, rel=1e-9)


@pytest.mark.parametrize(
    "method", ["beal", "beggs_robinson", "egbogah_ng", "glaso", "egbogah_ng_pour_point"]
)
def test_measured_viscosities_are_refused_by_a_method_that_would_ignore_them(method: str) -> None:
    """They used to be accepted and ignored: 0.0038 Pa·s where 0.1 Pa·s was measured."""
    kw = {"pour_point": 280.0} if method == "egbogah_ng_pour_point" else {}
    without = float(_fluid(method, **kw).properties(1.0e7, 350.0).dead_oil_viscosity)
    assert without < 0.02  # far from the 0.1 Pa·s measured at this temperature
    with pytest.raises(InvalidInputError, match="viscosity_reference is not used") as error:
        _fluid(method, viscosity_reference=TWO_POINTS, **kw)
    assert "astm_d341" in str(error.value)
    assert "singh" in str(error.value)


@pytest.mark.parametrize("method", ["beggs_robinson", "astm_d341", "singh"])
def test_pour_point_is_refused_by_a_method_that_would_ignore_it(method: str) -> None:
    kw = {"viscosity_reference": TWO_POINTS[: {"astm_d341": 2, "singh": 1}.get(method, 0)] or None}
    with pytest.raises(InvalidInputError, match="pour_point is not used") as error:
        _fluid(method, pour_point=280.0, **kw)
    assert "egbogah_ng_pour_point" in str(error.value)


def test_method_that_needs_measured_data_says_so_when_the_fluid_is_built() -> None:
    with pytest.raises(InvalidInputError, match="uses 2 measured point"):
        _fluid("astm_d341")
    with pytest.raises(InvalidInputError, match=r"uses 2 measured point\(s\).*got 1"):
        _fluid("astm_d341", viscosity_reference=TWO_POINTS[:1])
    with pytest.raises(InvalidInputError, match=r"uses 2 measured point\(s\).*got 3"):
        _fluid("astm_d341", viscosity_reference=(*TWO_POINTS, (400.0, 0.03)))
    with pytest.raises(InvalidInputError, match=r"uses 1 measured point\(s\).*got 2"):
        _fluid("singh", viscosity_reference=TWO_POINTS)
    with pytest.raises(InvalidInputError, match="needs pour_point"):
        _fluid("egbogah_ng_pour_point")
    with pytest.raises(InvalidInputError, match="there is no viscosity_reference"):
        _fluid(viscosity_reference_kinematic=True)


@pytest.mark.parametrize(
    "points",
    [
        ((300.0, 0.5), (300.0, 0.1)),  # the same temperature twice
        ((300.0, -0.5), (350.0, 0.1)),
        ((300.0, 0.5), (350.0, 0.0)),
        ((math.nan, 0.5), (350.0, 0.1)),
        ((300.0, 0.5), (350.0, math.inf)),
        ((-10.0, 0.5), (350.0, 0.1)),
        ((300.0, 0.5, 1.0), (350.0, 0.1)),
    ],
)
def test_measured_points_are_checked(points: tuple[tuple[float, ...], ...]) -> None:
    with pytest.raises(InvalidInputError, match="reference viscosity point"):
        _fluid("astm_d341", viscosity_reference=points)
    with pytest.raises(InvalidInputError, match="reference viscosity point"):
        oil.dead_oil_viscosity(330.0, 30.0, method="astm_d341", reference=points)  # type: ignore[call-overload]


# ASTM D341-17, X1.4.2: the complete equation applies from 2 × 10⁷ down to 0.21 cSt.
ASTM_LOWEST = 0.21e-6  # m²/s


def test_astm_d341_refuses_a_point_below_its_equation() -> None:
    """It used to warn and go on: NaN with a warning of NumPy and one of the inversion."""
    points = ((300.0, 0.5e-6), (350.0, 0.2e-6))
    said = r"at 350 K has a kinematic viscosity of 0\.2 cSt \(2e-07 m²/s\), below 0\.21 cSt"
    with pytest.raises(InvalidInputError, match=said) as error:
        _fluid("astm_d341", viscosity_reference=points, viscosity_reference_kinematic=True)
    assert "'astm_d341' cannot use it" in str(error.value)
    with pytest.raises(InvalidInputError, match=said):
        oil.dead_oil_viscosity(330.0, 30.0, method="astm_d341", reference=points, kinematic=True)
    # The first point is judged like the second, wherever it is in temperature.
    with pytest.raises(InvalidInputError, match=r"at 350 K has a kinematic viscosity of 0\.1 cSt"):
        _fluid(
            "astm_d341",
            viscosity_reference=((350.0, 0.1e-6), (300.0, 0.5e-6)),
            viscosity_reference_kinematic=True,
        )


def _in_cst(viscosity: float, api: float, temperature: float) -> float:
    """Kinematic viscosity, cSt, of ``viscosity`` in Pa·s of an oil at ``temperature`` in K."""
    sg = oil._sg_at_temperature(141.5 / (131.5 + api), temperature * 1.8 - 459.67)
    return viscosity / 1.0e-3 / float(sg)


def test_astm_d341_judges_a_dynamic_viscosity_by_its_kinematic_one() -> None:
    """A point in Pa·s is divided by the density of the oil at its temperature."""
    points = ((300.0, 4.0e-4), (350.0, 1.7e-4))
    light, heavy = 45.0, 20.0  # °API: the second point is 0.223 and 0.190 cSt
    in_cst = _in_cst(1.7e-4, heavy, 350.0)
    assert in_cst < 0.21 < _in_cst(1.7e-4, light, 350.0)
    accepted = oil.dead_oil_viscosity(350.0, light, method="astm_d341", reference=points)
    assert accepted == pytest.approx(1.7e-4, rel=1e-9)
    assert BlackOil(
        api=light,
        gas_sg=0.7,
        gor=0.0,
        correlations=Correlations(dead_oil_viscosity="astm_d341"),
        viscosity_reference=points,
    ).properties(1.0e7, 350.0).dead_oil_viscosity == pytest.approx(1.7e-4, rel=1e-9)
    said = re.escape(f"kinematic viscosity of {in_cst:.6g} cSt")
    with pytest.raises(InvalidInputError, match=said):
        BlackOil(
            api=heavy,
            gas_sg=0.7,
            gor=0.0,
            correlations=Correlations(dead_oil_viscosity="astm_d341"),
            viscosity_reference=points,
        )
    # With several gravities the point is refused for the one that it does not suit.
    with pytest.raises(InvalidInputError, match=said):
        oil.dead_oil_viscosity(
            330.0, np.array([light, heavy, math.nan]), method="astm_d341", reference=points
        )


def test_astm_d341_takes_a_point_at_the_end_of_its_equation() -> None:
    """0.21 cSt itself is inside, as SI writes it: the point is returned without a word."""
    points = ((300.0, 0.5e-6), (350.0, ASTM_LOWEST))
    fluid = _fluid("astm_d341", viscosity_reference=points, viscosity_reference_kinematic=True)
    viscosity = float(fluid.properties(1.0e7, 350.0).dead_oil_viscosity)
    assert _in_cst(viscosity, 30.0, 350.0) == pytest.approx(0.21, rel=1e-9)
    # The singh method has no such limit in its equation, and is not given one here.
    _fluid(
        "singh", viscosity_reference=((310.93, 0.5e-6),), viscosity_reference_kinematic=True
    ).properties(1.0e7, 350.0)


def test_astm_d341_refuses_points_whose_viscosity_rises_with_temperature() -> None:
    """It used to follow them: an oil that thickens as it is heated, without a word."""
    points = ((300.0, 5.0e-6), (350.0, 8.0e-6))
    said = (
        r"at 350 K has a kinematic viscosity of 8 cSt and the one at 300 K of 5 cSt: .* "
        r"the hotter is not the less viscous"
    )
    with pytest.raises(InvalidInputError, match=said):
        _fluid("astm_d341", viscosity_reference=points, viscosity_reference_kinematic=True)
    with pytest.raises(InvalidInputError, match=said):
        oil.dead_oil_viscosity(330.0, 30.0, method="astm_d341", reference=points, kinematic=True)
    # The same two points in the other order are the same two points.
    with pytest.raises(InvalidInputError, match=said):
        _fluid("astm_d341", viscosity_reference=points[::-1], viscosity_reference_kinematic=True)
    # Two points of one viscosity are a level line, which is refused as well.
    level = ((300.0, 5.0e-6), (350.0, 5.0e-6))
    with pytest.raises(InvalidInputError, match="of 5 cSt and the one at 300 K of 5 cSt"):
        _fluid("astm_d341", viscosity_reference=level, viscosity_reference_kinematic=True)
    # The points that fall are used as before, in either order.
    falling = ((300.0, 8.0e-6), (350.0, 5.0e-6))
    forward = oil.dead_oil_viscosity(
        330.0, 30.0, method="astm_d341", reference=falling, kinematic=True
    )
    backward = oil.dead_oil_viscosity(
        330.0, 30.0, method="astm_d341", reference=falling[::-1], kinematic=True
    )
    assert forward == pytest.approx(backward, rel=1e-12)
    assert _in_cst(forward, 30.0, 330.0) == pytest.approx(6.0, rel=0.05)


def test_astm_d341_judges_the_fall_of_a_dynamic_viscosity_by_its_kinematic_one() -> None:
    """The line is drawn in cSt: a dynamic viscosity that falls less than the density."""
    points = ((300.0, 5.0e-3), (350.0, 4.99e-3))
    cold, hot = _in_cst(5.0e-3, 30.0, 300.0), _in_cst(4.99e-3, 30.0, 350.0)
    assert hot > cold
    said = re.escape(f"of {hot:.6g} cSt and the one at 300 K of {cold:.6g} cSt")
    with pytest.raises(InvalidInputError, match=said):
        _fluid("astm_d341", viscosity_reference=points)
    # With several gravities the points are judged for each of them.
    with pytest.raises(InvalidInputError, match=said):
        oil.dead_oil_viscosity(
            330.0, np.array([30.0, math.nan]), method="astm_d341", reference=points
        )


def test_astm_d341_says_when_its_line_is_followed_above_its_equation() -> None:
    """ASTM D341-17, X1.4.2: the equation is listed up to 2 × 10⁷ cSt. Nothing was said."""
    points = ((300.0, 1.0e4 * 1.0e-6), (350.0, 2.0e2 * 1.0e-6))  # 10,000 and 200 cSt

    def read(temperature: float) -> float:
        return float(
            oil.dead_oil_viscosity(
                temperature, 10.0, method="astm_d341", reference=points, kinematic=True
            )
        )

    # At 255 K the line is at 1.4 × 10⁷ cSt: nothing is said (a warning is an error here).
    assert _in_cst(read(255.0), 10.0, 255.0) == pytest.approx(1.447e7, rel=1e-3)
    with pytest.warns(CorrelationRangeWarning, match=r"evaluated above 2e\+07 cSt") as said:
        high = read(250.0)
    assert len(said) == 1
    assert "far below them" in str(said[0].message)
    # The number is that of the equation, as before.
    assert _in_cst(high, 10.0, 250.0) == pytest.approx(4.863e7, rel=1e-3)


def test_astm_d341_says_when_a_measured_point_is_above_its_equation() -> None:
    """A point above 2 × 10⁷ cSt is used, and reported where the fluid is made and read."""
    points = ((300.0, 30.0), (350.0, 1.0))  # m²/s: 3 × 10⁷ and 10⁶ cSt
    said = r"from a measured point above 2e\+07 cSt \(20 m²/s\).*another unit"
    with pytest.warns(CorrelationRangeWarning, match=said) as made:
        fluid = _fluid("astm_d341", viscosity_reference=points, viscosity_reference_kinematic=True)
    assert len(made) == 1
    with pytest.warns(CorrelationRangeWarning, match=said) as read:
        viscosity = float(fluid.properties(1.0e7, 350.0).dead_oil_viscosity)
    assert len(read) == 1  # the point, and not also the result
    assert _in_cst(viscosity, 30.0, 350.0) == pytest.approx(1.0e6, rel=1e-9)
    # A point at the limit itself is inside, as SI writes it.
    at_limit = ((300.0, 20.0), (350.0, 1.0))
    _fluid("astm_d341", viscosity_reference=at_limit, viscosity_reference_kinematic=True)


def test_function_takes_data_that_its_method_does_not_use() -> None:
    """The method and the data are given in the same call there: nothing is hidden."""
    plain = oil.dead_oil_viscosity(330.0, 30.0, method="beggs_robinson")
    with_data = oil.dead_oil_viscosity(
        330.0, 30.0, method="beggs_robinson", pour_point=280.0, reference=TWO_POINTS
    )
    assert with_data == plain
    with pytest.raises(InvalidInputError, match="pour_point must be"):
        _fluid("egbogah_ng_pour_point", pour_point=-5.0)


# --------------------------------------------------------------------------- #
# z-factor of many states
# --------------------------------------------------------------------------- #
def test_z_factor_memory_does_not_grow_with_the_number_of_states() -> None:
    """The scan for the root took 24 kB per state: 1.2 GB for these 50,000."""
    pressure = np.linspace(1.0e6, 6.0e7, 50_000)
    tracemalloc.start()
    try:
        z = np.asarray(gas.z_factor(pressure, 350.0, gas_sg=0.7))
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert z.shape == pressure.shape
    assert np.all((z > 0.5) & (z < 1.6))
    assert peak < 150e6


@pytest.mark.parametrize("block", [1, 7, 10**9])
def test_z_factor_does_not_depend_on_the_size_of_the_blocks(
    block: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """States are scanned in blocks; each state gets the root it would get alone."""
    rng = np.random.default_rng(5)
    ppr = rng.uniform(0.01, 29.0, (4, 60))
    tpr = rng.uniform(1.05, 3.0, (4, 60))
    expected = np.asarray(gas.z_factor_dranchuk_abou_kassem(ppr, tpr))
    monkeypatch.setattr(gas, "_SCAN_BLOCK", block)
    assert np.array_equal(gas.z_factor_dranchuk_abou_kassem(ppr, tpr), expected)
    alone = gas.z_factor_dranchuk_abou_kassem(float(ppr[2, 17]), float(tpr[2, 17]))
    assert alone == expected[2, 17]
