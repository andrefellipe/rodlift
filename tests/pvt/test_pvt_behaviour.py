"""Input validation of the black-oil fluid."""

from __future__ import annotations

import math
from typing import Any

import pytest

from rodlift.exceptions import UnitsWarning
from rodlift.pvt import BlackOil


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
    with pytest.warns(UnitsWarning, match="kelvin"):
        fluid.properties(5e6, 60.0)
    with pytest.warns(UnitsWarning, match="pascal"):
        fluid.properties(1500.0, 330.0)


def test_deprecated_method_names_still_work() -> None:
    from rodlift.pvt import Correlations, oil  # noqa: PLC0415

    with pytest.warns(DeprecationWarning, match="vazquez_beggs"):
        c = Correlations(oil_compressibility="vasquez_beggs")  # type: ignore[arg-type]
    assert c.oil_compressibility == "vazquez_beggs"
    with pytest.warns(DeprecationWarning, match="vazquez_beggs"):
        old = oil.solution_gor(2e7, 350.0, 30.0, 0.7, method="vasquez_beggs")  # type: ignore[arg-type]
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
    from rodlift.exceptions import CorrelationRangeWarning  # noqa: PLC0415
    from rodlift.pvt import oil  # noqa: PLC0415

    with pytest.warns(CorrelationRangeWarning, match="1600"):
        oil.live_oil_viscosity(1e-3, units.scf_per_stb_to_m3_per_m3(2000.0), method="chew_connally")


def test_gas_solubility_in_water_chart_reading() -> None:
    """Brill & Beggs (1991), Example 2.3: about 14 scf/STB at 2625 psia and 200 °F."""
    from rodlift import units  # noqa: PLC0415
    from rodlift.pvt import water  # noqa: PLC0415

    rw = water.water_gas_solubility(units.psi_to_pa(2625.0), units.degf_to_k(200.0), 1.0)
    assert units.m3_per_m3_to_scf_per_stb(rw) == pytest.approx(14.0, rel=0.05)
