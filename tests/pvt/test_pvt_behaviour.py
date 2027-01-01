"""Input validation of the black-oil fluid."""

from __future__ import annotations

import copy
import math
import pickle
import re
import tracemalloc
import warnings
from dataclasses import replace
from typing import Any

import numpy as np
import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st

from rodlift.exceptions import (
    ConvergenceWarning,
    CorrelationDomainError,
    CorrelationRangeWarning,
    InvalidInputError,
    RodliftWarning,
    UnitsWarning,
)
from rodlift.pvt import BlackOil, Correlations, PVTTable, gas, oil
from rodlift.typing import FloatArray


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
NOT_AT_100F = "from a point that was not measured at 100 °F"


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
    with pytest.warns(CorrelationRangeWarning, match=NOT_AT_100F):
        got = float(one.properties(1.0e7, 300.0).dead_oil_viscosity)
    assert got == pytest.approx(0.5, rel=1e-9)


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


@pytest.mark.parametrize("empty", [(), [], np.empty((0, 2))], ids=["tuple", "list", "array"])
def test_a_reference_without_a_point_is_no_reference(empty: Any) -> None:
    """It used to end in an ``IndexError`` with a method that uses no measured point (#420)."""
    for method in ("beal", "beggs_robinson", "egbogah_ng", "glaso", "egbogah_ng_pour_point"):
        kw = {"pour_point": 280.0} if method == "egbogah_ng_pour_point" else {}
        without, fluid = _fluid(method, **kw), _fluid(method, viscosity_reference=empty, **kw)
        assert fluid.viscosity_reference is None
        assert (fluid, hash(fluid), repr(fluid)) == (without, hash(without), repr(without))
        assert fluid.to_dict() == without.to_dict()
        assert BlackOil.from_dict({**without.to_dict(), "viscosity_reference": []}) == without
    for method, points in (("astm_d341", 2), ("singh", 1)):
        with pytest.raises(InvalidInputError, match=rf"uses {points} measured point\(s\).*got 0"):
            _fluid(method, viscosity_reference=empty)
    with pytest.raises(InvalidInputError, match="there is no viscosity_reference"):
        _fluid(viscosity_reference=empty, viscosity_reference_kinematic=True)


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
    # The singh method has its own end, lower (0.135 cSt): this point is inside it.
    _fluid(
        "singh", viscosity_reference=((310.93, 0.5e-6),), viscosity_reference_kinematic=True
    ).properties(1.0e7, 350.0)


def test_astm_d341_returns_a_point_of_1_83_cst_without_a_word() -> None:
    """A measured point of 1.83 cSt, read at its own temperature: nothing is said.

    At 1.83 cSt a term of the equation falls to 10⁻¹⁰, and it was left out from there
    up. The inversion then went from one side of that step to the other, and the
    viscosity of the point came with a ``ConvergenceWarning`` (#490). A warning is an
    error in these tests.
    """
    points = ((393.84, 1.83e-6), (434.7, 0.89e-6))
    fluid = _fluid("astm_d341", viscosity_reference=points, viscosity_reference_kinematic=True)
    viscosity = float(fluid.properties(1.0e7, 393.84).dead_oil_viscosity)
    assert _in_cst(viscosity, 30.0, 393.84) == pytest.approx(1.83, rel=1e-10)
    alone = oil.dead_oil_viscosity(
        393.84, 30.0, method="astm_d341", reference=points, kinematic=True
    )
    assert float(alone) == viscosity
    # And among other temperatures, in an array.
    several = oil.dead_oil_viscosity(
        np.array([380.0, 393.84, 434.7]), 30.0, method="astm_d341", reference=points, kinematic=True
    )
    assert float(several[1]) == viscosity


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


def test_astm_d341_leaves_room_for_rounding_at_its_highest_viscosity() -> None:
    """2 × 10⁷ cSt and a part in 10⁹ of it more, for a viscosity converted from m²/s.

    A point just inside that room is taken without a word; one just beyond it is reported.
    """
    inside = ((300.0, 20.0 * (1.0 + 0.995e-9)), (350.0, 1.0))
    _fluid("astm_d341", viscosity_reference=inside, viscosity_reference_kinematic=True)
    beyond = ((300.0, 20.0 * (1.0 + 1.005e-9)), (350.0, 1.0))
    with pytest.warns(CorrelationRangeWarning, match=r"from a measured point above 2e\+07 cSt"):
        _fluid("astm_d341", viscosity_reference=beyond, viscosity_reference_kinematic=True)


# --------------------------------------------------------------------------- #
# The one-point method and the points that its equation can follow (#211)
# --------------------------------------------------------------------------- #
AT_100F = 310.93  # K, as the equation writes it
CST = 1.0e-6  # m²/s


def _singh_cst(point: tuple[float, float], temperature: float, api: float = 30.0) -> float:
    """Kinematic viscosity, cSt, at ``temperature`` from a kinematic point ``(K, cSt)``."""
    viscosity = oil.dead_oil_viscosity(
        temperature,
        api,
        method="singh",
        reference=((point[0], point[1] * CST),),
        kinematic=True,
    )
    return _in_cst(float(viscosity), api, temperature)


def _singh_curve(b: float, temperature: float) -> float:
    """The published equation, cSt: ``log10 ν = b (310.93/T)^S − 0.8696``."""
    return float(10.0 ** (b * (AT_100F / temperature) ** (0.28008 * b + 1.618) - 0.8696))


def test_singh_follows_a_thin_point_at_100f() -> None:
    """0.2 cSt at 100 °F has ``b = 0.1706``: the iteration left the logarithm and gave NaN."""
    assert _singh_cst((AT_100F, 0.2), AT_100F) == pytest.approx(0.2, rel=1e-12)
    b = math.log10(0.2) + 0.8696
    assert b == pytest.approx(0.1706, abs=5e-5)
    assert _singh_cst((AT_100F, 0.2), 330.0) == pytest.approx(_singh_curve(b, 330.0), rel=1e-9)
    assert 0.135 < _singh_cst((AT_100F, 0.2), 330.0) < 0.2


@pytest.mark.parametrize("temperature", [280.0, AT_100F, 410.0])
def test_singh_refuses_a_point_below_its_equation(temperature: float) -> None:
    """At ``10^−0.8696`` cSt and below, the logarithm of the equation has no value."""
    lowest = 10.0**-0.8696
    assert lowest == pytest.approx(0.135, abs=5e-4)
    said = "not above 0.135 cSt"
    for viscosity in (lowest, 0.13, 0.01):
        point = ((temperature, viscosity * CST),)
        with pytest.raises(InvalidInputError, match=said) as error:
            oil.dead_oil_viscosity(330.0, 30.0, method="singh", reference=point, kinematic=True)
        assert f"{temperature:g} K" in str(error.value)
        assert "'singh'" in str(error.value)
        with pytest.raises(InvalidInputError, match=said):
            _fluid("singh", viscosity_reference=point, viscosity_reference_kinematic=True)
    just_above = _singh_cst((AT_100F, lowest * (1.0 + 1e-9)), AT_100F)
    assert just_above == pytest.approx(lowest, rel=1e-8)
    # The viscosity is said in m²/s too.
    with pytest.raises(InvalidInputError, match=re.escape("0.13 cSt (1.3e-07 m²/s)")):
        oil.dead_oil_viscosity(
            330.0, 30.0, method="singh", reference=((temperature, 0.13 * CST),), kinematic=True
        )


def test_singh_refuses_a_hot_point_above_its_curves() -> None:
    """500 cSt at 410 K: no curve of the equation passes there, and the result was NaN.

    At 410 K the left side of the equation for ``b`` is largest at ``b = −1/(0.28008
    ln(310.93/410)) = 12.91``, where the viscosity is 146.5 cSt.
    """
    p1 = math.log(AT_100F / 410.0)
    b = -1.0 / (0.28008 * p1)
    highest = _singh_curve(b, 410.0)
    assert b == pytest.approx(12.91, abs=5e-3)
    assert highest == pytest.approx(146.5, abs=0.05)
    assert oil._singh_highest(410.0) == pytest.approx(highest, rel=1e-12)
    point = ((410.0, 500.0 * CST),)
    said = r"500 cSt \(0\.0005 m²/s\), above 146\.5\d* cSt"
    with pytest.raises(InvalidInputError, match=said) as error:
        oil.dead_oil_viscosity(330.0, 15.0, method="singh", reference=point, kinematic=True)
    assert "410 K" in str(error.value)
    assert "'singh'" in str(error.value)
    with pytest.raises(InvalidInputError, match="above 146"):
        BlackOil(
            api=15.0,
            gas_sg=0.7,
            gor=0.0,
            correlations=Correlations(dead_oil_viscosity="singh"),
            viscosity_reference=point,
            viscosity_reference_kinematic=True,
        )
    # Next to the highest viscosity: inside it the point is returned, outside it is refused.
    with pytest.warns(CorrelationRangeWarning, match=NOT_AT_100F):
        inside = _singh_cst((410.0, highest * (1.0 - 1e-9)), 410.0)
    assert inside == pytest.approx(highest, rel=1e-8)
    with pytest.raises(InvalidInputError, match="above 146"):
        _singh_cst((410.0, highest * (1.0 + 1e-9)), 410.0)


def test_singh_judges_a_dynamic_point_next_to_its_highest_viscosity() -> None:
    """At 410 K, a part in a thousand on either side of 146.5 cSt, in Pa·s for a 10 °API oil.

    The point is divided by the density of the oil at its temperature, from the specific
    gravity ``141.5/(131.5 + API)`` at 60 °F.
    """
    at_highest = 0.115 * oil._singh_highest(410.0) / _in_cst(0.115, 10.0, 410.0)  # Pa·s
    below = ((410.0, at_highest * (1.0 - 1e-3)),)
    with pytest.warns(CorrelationRangeWarning, match=NOT_AT_100F):
        oil.dead_oil_viscosity(410.0, 10.0, method="singh", reference=below)
    above = ((410.0, at_highest * (1.0 + 1e-3)),)
    with pytest.raises(InvalidInputError, match="above 146"):
        oil.dead_oil_viscosity(410.0, 10.0, method="singh", reference=above)
    # And so is the point of a fluid, when it is built: here a 30 °API oil.
    at_highest = 0.115 * oil._singh_highest(410.0) / _in_cst(0.115, 30.0, 410.0)
    _fluid("singh", viscosity_reference=((410.0, at_highest * (1.0 - 1e-3)),))
    with pytest.raises(InvalidInputError, match="above 146"):
        _fluid("singh", viscosity_reference=((410.0, at_highest * (1.0 + 1e-3)),))


def test_singh_highest_viscosity_past_1e300_cst_is_infinite() -> None:
    """Next to 100 °F the highest viscosity of a curve grows without end.

    Past 10³⁰⁰ cSt it is taken as infinite, and not raised to a power of ten that
    overflows: 10²⁹⁹ cSt at 312.2853 K, more than 10³⁰¹ at 312.2742 K, and 10 to the
    power of about 41,000 at 310.94 K.
    """
    assert math.log10(oil._singh_highest(312.2853)) == pytest.approx(299.0, abs=0.01)
    assert oil._singh_highest(312.2742) == math.inf
    assert oil._singh_highest(310.94) == math.inf


def test_singh_has_no_highest_viscosity_at_100f_or_below() -> None:
    assert oil._singh_highest(AT_100F) == math.inf
    assert oil._singh_highest(280.0) == math.inf
    assert oil._singh_highest(311.5) == math.inf  # 10^600 cSt: none that a float holds
    assert 1e40 < oil._singh_highest(320.0) < 1e45
    with pytest.warns(CorrelationRangeWarning, match=NOT_AT_100F):
        assert _singh_cst((280.0, 1.0e9), 280.0) == pytest.approx(1.0e9, rel=1e-9)


def test_singh_judges_a_dynamic_viscosity_by_its_kinematic_one() -> None:
    """A point in Pa·s is divided by the density of the oil at its temperature."""
    point = ((410.0, 0.115),)
    light, heavy = 45.0, 10.0
    assert _in_cst(0.115, light, 410.0) > 146.6 > 146.4 > _in_cst(0.115, heavy, 410.0)
    with pytest.warns(CorrelationRangeWarning, match=NOT_AT_100F):
        viscosity = oil.dead_oil_viscosity(410.0, heavy, method="singh", reference=point)
    assert float(viscosity) == pytest.approx(0.115, rel=1e-9)
    with pytest.raises(InvalidInputError, match="above 146"):
        oil.dead_oil_viscosity(410.0, light, method="singh", reference=point)
    with pytest.raises(InvalidInputError, match="above 146"):
        BlackOil(
            api=light,
            gas_sg=0.7,
            gor=0.0,
            correlations=Correlations(dead_oil_viscosity="singh"),
            viscosity_reference=point,
        )
    # With several gravities the point is refused for the one that it does not suit.
    with pytest.raises(InvalidInputError, match="above 146"):
        oil.dead_oil_viscosity(
            410.0, np.array([heavy, light, math.nan]), method="singh", reference=point
        )


@pytest.mark.parametrize("measured_at", [270.0, 300.0, 330.0, 380.0, 440.0])
def test_singh_takes_the_curve_that_joins_the_one_of_100f(measured_at: float) -> None:
    """A point of a curve gives that curve back, wherever on it the point was measured.

    The curve is the one of 13.5 cSt at 100 °F (``b = 2``). For a point measured above
    100 °F a second curve passes through it, with a larger ``b``; the method takes the
    first, which is the only one when the point is at 100 °F or below.
    """
    b = 2.0
    point = (measured_at, _singh_curve(b, measured_at))
    for temperature in (260.0, AT_100F, 350.0, 450.0):
        with pytest.warns(CorrelationRangeWarning, match=NOT_AT_100F):
            got = _singh_cst(point, temperature)
        assert got == pytest.approx(_singh_curve(b, temperature), rel=1e-9)


def test_singh_does_not_take_the_second_curve_of_a_hot_point() -> None:
    """At 400 K the curves of ``b = 9.607`` and ``b = 20`` meet, at 237 cSt: the first is taken.

    The first is found here by bisection below the ``b`` at which the curves turn, 14.17.
    """
    p1 = math.log(AT_100F / 400.0)
    turning = -1.0 / (0.28008 * p1)
    assert turning == pytest.approx(14.17, abs=5e-3)
    second = 20.0
    low, high = 1.0, turning
    for _ in range(100):
        middle = 0.5 * (low + high)
        if _singh_curve(middle, 400.0) < _singh_curve(second, 400.0):
            low = middle
        else:
            high = middle
    first = low
    assert first == pytest.approx(9.607, abs=5e-4)
    assert _singh_curve(first, 400.0) == pytest.approx(237.4, abs=0.05)
    assert _singh_curve(first, 400.0) == pytest.approx(_singh_curve(second, 400.0), rel=1e-12)
    with pytest.warns(CorrelationRangeWarning, match=NOT_AT_100F):
        got = _singh_cst((400.0, _singh_curve(second, 400.0)), AT_100F)
    assert got == pytest.approx(_singh_curve(first, AT_100F), rel=1e-9)
    assert got < 1e-9 * _singh_curve(second, AT_100F)


def test_singh_says_nothing_of_a_point_at_100f() -> None:
    """310.93 K as the equation writes it, and 100 °F or 37.78 °C as a conversion gives it."""
    for measured_at in (AT_100F, (100.0 + 459.67) / 1.8, 37.78 + 273.15):
        assert _singh_cst((measured_at, 25.0), 350.0) == pytest.approx(
            _singh_curve(math.log10(25.0) + 0.8696, 350.0), rel=2e-4
        )
    for measured_at in (AT_100F - 0.1, AT_100F + 0.1, 313.15):
        with pytest.warns(CorrelationRangeWarning, match=NOT_AT_100F) as caught:
            _singh_cst((measured_at, 25.0), 350.0)
        assert [w.filename for w in caught] == [__file__]
    # The room is 0.05 K, on either side: what a conversion needs, and no more.
    for measured_at in (AT_100F - 0.0498, AT_100F + 0.0498):
        _singh_cst((measured_at, 25.0), 350.0)
    for measured_at in (AT_100F - 0.0502, AT_100F + 0.0502):
        with pytest.warns(CorrelationRangeWarning, match=NOT_AT_100F):
            _singh_cst((measured_at, 25.0), 350.0)


@settings(max_examples=400, deadline=None)
@given(
    measured_at=st.floats(260.0, 450.0),
    log_viscosity=st.floats(math.log10(0.14), 6.0),
    temperature=st.floats(260.0, 450.0),
    api=st.floats(8.0, 60.0),
)
@pytest.mark.filterwarnings(
    "ignore:Singh dead-oil viscosity from a point:rodlift.exceptions.CorrelationRangeWarning"
)
def test_singh_has_a_value_for_every_point_that_it_accepts(
    measured_at: float, log_viscosity: float, temperature: float, api: float
) -> None:
    """Finite and positive, through the point, and falling with the temperature.

    Warnings are errors here: neither NumPy nor the iteration has anything to say.
    """
    measured = 10.0**log_viscosity
    assume(measured < oil._singh_highest(measured_at))
    point = (measured_at, measured)
    value = _singh_cst(point, temperature, api)
    assert math.isfinite(value)
    assert value > 10.0**-0.8696
    assert _singh_cst(point, measured_at, api) == pytest.approx(measured, rel=1e-8)
    warmer = _singh_cst(point, temperature + 5.0, api)
    assert warmer < value
    # The same number for the fluid, which accepts the point when it is created.
    fluid = BlackOil(
        api=api,
        gas_sg=0.7,
        gor=0.0,
        correlations=Correlations(dead_oil_viscosity="singh"),
        viscosity_reference=((measured_at, measured * CST),),
        viscosity_reference_kinematic=True,
    )
    of_fluid = float(fluid.properties(101325.0, temperature).dead_oil_viscosity)
    assert _in_cst(of_fluid, api, temperature) == pytest.approx(value, rel=1e-12)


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
    assert np.array_equal(_each_alone(ppr.ravel(), tpr.ravel()), expected.ravel())


def _each_alone(ppr: FloatArray, tpr: FloatArray, **options: Any) -> FloatArray:
    """The z-factor of each state, computed in a call of its own."""
    return np.array(
        [
            gas.z_factor_dranchuk_abou_kassem(float(pr), float(tr), **options)
            for pr, tr in zip(ppr, tpr, strict=True)
        ]
    )


@settings(max_examples=200, deadline=None)
@given(
    states=st.lists(
        st.tuples(
            # Up to densities beyond the last root, and with the isotherms of three roots.
            st.floats(1e-3, 35.0) | st.floats(35.0, 400.0) | st.just(math.nan),
            st.floats(1.0, 3.5) | st.floats(1.0, 1.0217) | st.just(math.nan),
        ),
        min_size=1,
        max_size=12,
    ),
    max_iterations=st.sampled_from([0, 1, 2, 3, 4, 100]),
)
@example(states=[(1.0, 1.5), (25.0, 1.2)], max_iterations=100)  # of the issue
def test_z_factor_does_not_depend_on_the_other_states(
    states: list[tuple[float, float]], max_iterations: int
) -> None:
    """To the last bit, whatever the others are and whether they converge (#334)."""
    ppr, tpr = np.array(states).T
    with warnings.catch_warnings(record=True) as together_said:
        warnings.simplefilter("always")
        together = gas.z_factor_dranchuk_abou_kassem(ppr, tpr, max_iterations=max_iterations)
    with warnings.catch_warnings(record=True) as alone_said:
        warnings.simplefilter("always")
        alone = _each_alone(ppr, tpr, max_iterations=max_iterations)
    np.testing.assert_array_equal(together, alone)  # takes NaN as equal to NaN
    # What is said of the array is what is said of one or other of its states.
    assert {str(w.message) for w in together_said} == {str(w.message) for w in alone_said}


NO_ROOT = (250.0, 1.5)  # denser than any root of the equation


@pytest.mark.parametrize(
    ("states", "max_iterations", "without_z"),
    [
        ([(2.0, 1.5), NO_ROOT, (8.0, 1.3)], 100, [False, True, False]),
        ([(2.0, 1.5), (8.0, 1.3)], 1, [False, False]),  # the estimate after one step
    ],
)
def test_z_factor_reports_a_state_of_an_array_that_is_not_solved(
    states: list[tuple[float, float]], max_iterations: int, without_z: list[bool]
) -> None:
    ppr, tpr = np.array(states).T
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)  # Ppr of 30 and more
        with pytest.warns(ConvergenceWarning, match="did not converge for some inputs"):
            z = gas.z_factor_dranchuk_abou_kassem(ppr, tpr, max_iterations=max_iterations)
    assert np.isnan(z).tolist() == without_z


def _counted_steps(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """A list that gets an item at each step of the solver, by either of its two paths."""
    taken: list[int] = []
    residual = gas._dak_residual

    def counted(*args: Any) -> Any:
        taken.append(1)
        return residual(*args)

    monkeypatch.setattr(gas, "_dak_residual", counted)
    return taken


def test_z_factor_of_an_array_takes_the_steps_of_its_slowest_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A state without a root, or without a pressure, does not keep the others going."""
    taken = _counted_steps(monkeypatch)
    rng = np.random.default_rng(5)
    ppr, tpr = rng.uniform(0.01, 29.0, 60), rng.uniform(1.05, 3.0, 60)
    alone = []
    for pr, tr in zip(ppr, tpr, strict=True):
        taken.clear()
        gas.z_factor_dranchuk_abou_kassem(float(pr), float(tr))
        alone.append(len(taken))
    assert min(alone) < max(alone) < 100  # 100 is the default of max_iterations
    taken.clear()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)
        gas.z_factor_dranchuk_abou_kassem([*ppr, NO_ROOT[0], math.nan], [*tpr, NO_ROOT[1], 1.5])
    assert len(taken) == max(alone)


@pytest.mark.parametrize(("tolerance", "most"), [(1e-12, 6), (0.0, 12)])
def test_z_factor_stops_at_the_root_that_it_has_found(
    tolerance: float, most: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """At the root the step is zero, and the solver took it for one out of the bracket.

    It bisected away and came back in about thirty steps: the slowest of these states took
    34, and 49 with a tolerance of zero. Now they take 4 and 8 (#396).
    """
    taken = _counted_steps(monkeypatch)
    rng = np.random.default_rng(5)
    ppr, tpr = 10.0 ** rng.uniform(-4.0, 1.46, 400), rng.uniform(1.05, 3.0, 400)
    by_path = []
    for solve in (gas._dak_single, gas.z_factor_dranchuk_abou_kassem):
        steps = []
        for pr, tr in zip(ppr, tpr, strict=True):
            taken.clear()
            solve(float(pr), float(tr), tolerance=tolerance)
            steps.append(len(taken))
        by_path.append(steps)
    assert by_path[0] == by_path[1]
    assert max(by_path[0]) <= most


def test_the_gas_of_a_fluid_does_not_depend_on_the_other_states() -> None:
    """The fluid of #334, of which 113 states differed by up to 1e-11 of z.

    On some Linux machines two still did when the z-factor no longer depended on the
    others: the gravity of the free gas came out of a power (#289).
    """
    fluid = BlackOil(api=32.0, gas_sg=0.75, gor=120.0)
    pressures = np.linspace(1.0e6, 3.0e7, 200)
    together = fluid.properties(pressures, 350.0)
    alone = [fluid.properties(float(p), 350.0) for p in pressures]
    for name in ("free_gas_sg", "z", "bg", "gas_density", "gas_viscosity"):
        np.testing.assert_array_equal(
            getattr(together, name), [getattr(state, name) for state in alone], err_msg=name
        )


# --------------------------------------------------------------------------- #
# What is frozen stays as it was made (issue #288)
# --------------------------------------------------------------------------- #
ROWS: dict[str, Any] = {
    "pressure": (1e5, 5e6, 1e7, 1.5e7),
    "rs": (0.0, 30.0, 60.0, 80.0),
    "bo": (1.05, 1.12, 1.2, 1.26),
}
POINTS = Correlations(dead_oil_viscosity="astm_d341")


def test_the_callers_arrays_edited_afterwards_change_nothing() -> None:
    """The table keeps numbers, not the caller's arrays: -5 is refused at creation."""
    pressure, rs, bo = (np.array(ROWS[name]) for name in ("pressure", "rs", "bo"))
    table = PVTTable(pressure=pressure, rs=rs, bo=bo, bubble_point=1.5e7)  # type: ignore[arg-type]
    fluid = BlackOil(api=30.0, gas_sg=0.75, gor=80.0, pvt_table=table)
    before = fluid.properties(5e6, 350.0)
    assert before.rs == 30.0
    for value in (70.0, -5.0):
        rs[1], bo[1], pressure[1] = value, 2.0, 6e6
        after = fluid.properties(5e6, 350.0)
        assert (after.rs, after.bo) == (before.rs, before.bo)
    assert table == PVTTable(**ROWS, bubble_point=1.5e7)


def test_viscosity_points_edited_afterwards_change_nothing() -> None:
    points = [(311.0, 5e-3), (366.0, 1.5e-3)]
    fluid = BlackOil(
        api=30.0,
        gas_sg=0.75,
        gor=80.0,
        correlations=POINTS,
        viscosity_reference=points,  # type: ignore[arg-type]
    )
    before = fluid.properties(1e6, 330.0).dead_oil_viscosity
    points[0] = (310.0, 5e-5)
    assert fluid.properties(1e6, 330.0).dead_oil_viscosity == before
    assert fluid.viscosity_reference == ((311.0, 5e-3), (366.0, 1.5e-3))
    assert len({fluid, replace(fluid)}) == 1  # it can be hashed


@pytest.mark.parametrize("make", [tuple, list, np.array], ids=["tuple", "list", "array"])
def test_tables_of_the_same_numbers_are_equal(make: Any) -> None:
    table = PVTTable(**ROWS, bubble_point=1.5e7)
    same = PVTTable(**{k: make(v) for k, v in ROWS.items()}, bubble_point=np.float64(1.5e7))
    assert same == table
    assert hash(same) == hash(table)
    assert len({table, same}) == 1
    assert table != PVTTable(**{**ROWS, "bo": (1.05, 1.12, 1.2, 1.27)}, bubble_point=1.5e7)
    assert table != PVTTable(**ROWS, bubble_point=2.0e7)
    with_temperature = PVTTable(**ROWS, bubble_point=1.5e7, temperature=370.0)
    assert with_temperature == replace(table, temperature=370)
    assert with_temperature != table
    assert with_temperature != replace(table, temperature=370.1)


def test_a_fluid_with_a_table_equals_its_pickle_and_its_copies() -> None:
    """A table was equal to itself only, so a fluid with one was equal to no copy of it."""
    fluid = BlackOil(
        api=30.0,
        gas_sg=0.75,
        gor=80.0,
        water_cut=0.3,
        pvt_table=PVTTable(**ROWS, bubble_point=1.5e7),
    )
    rebuilt = replace(fluid, pvt_table=PVTTable(**ROWS, bubble_point=1.5e7))
    for other in (
        pickle.loads(pickle.dumps(fluid)),
        copy.deepcopy(fluid),
        copy.copy(fluid),
        rebuilt,
    ):
        assert other == fluid
        assert hash(other) == hash(fluid)
    other_table = PVTTable(**{**ROWS, "rs": (0.0, 30.0, 61.0, 80.0)}, bubble_point=1.5e7)
    assert replace(fluid, pvt_table=other_table) != fluid


@st.composite
def table_rows(draw: st.DrawFn) -> dict[str, Any]:
    """Columns of a valid table of 2 to 8 rows, in any order."""
    n = draw(st.integers(2, 8))
    pressure = draw(st.lists(st.floats(1e5, 5e7), min_size=n, max_size=n, unique=True))
    rs = draw(st.lists(st.floats(0.0, 300.0), min_size=n, max_size=n))
    bo = draw(st.lists(st.floats(1.0, 2.5), min_size=n, max_size=n))
    return {"pressure": tuple(pressure), "rs": tuple(rs), "bo": tuple(bo)}


@settings(max_examples=60, deadline=None)
@given(rows=table_rows(), column=st.sampled_from(["pressure", "rs", "bo"]), row=st.integers(0, 7))
def test_a_table_equals_one_of_the_same_numbers_and_no_other(
    rows: dict[str, Any], column: str, row: int
) -> None:
    # At the highest pressure no row lies above the bubble point, so nothing is reported.
    bubble_point = max(rows["pressure"])
    table = PVTTable(**rows, bubble_point=bubble_point)
    for same in (
        PVTTable(**{k: np.array(v) for k, v in rows.items()}, bubble_point=bubble_point),  # type: ignore[arg-type]
        PVTTable(**{k: list(v) for k, v in rows.items()}, bubble_point=bubble_point),  # type: ignore[arg-type]
        pickle.loads(pickle.dumps(table)),
        copy.deepcopy(table),
    ):
        assert same == table
        assert hash(same) == hash(table)
    # The smallest change of one number, down for a pressure (so that no row rises above
    # the bubble point) and up for the others (so that none falls below zero).
    values = list(rows[column])
    i = row % len(values)
    values[i] = float(np.nextafter(values[i], 0.0 if column == "pressure" else math.inf))
    assume(len(set(values)) == len(values) or column != "pressure")
    other = PVTTable(**{**rows, column: tuple(values)}, bubble_point=bubble_point)
    assert other != table
