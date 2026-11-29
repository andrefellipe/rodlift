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
