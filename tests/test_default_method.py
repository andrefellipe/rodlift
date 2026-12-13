"""The method for wells that is taken when none is named (issue #338).

``tubing_outflow``, ``discharge_pressure`` and the tubing of ``SimulationOptions`` take one
method, ``aziz_govier_fogarasi``: of the ten methods compared with the measured wells of
Aziz, Govier & Fogarasi (1972) and of Chierici, Ciucci & Sclocchi (1974), the closest in
the slow ones (*Scope and limitations*, *The default method for wells*). It was
``hagedorn_brown_modified``, which gives half the pressure of the others in a slow, gassy
well such as that of the issue.
"""

from __future__ import annotations

import inspect
from typing import Any

import pytest

from rodlift import units
from rodlift.nodal import tubing_outflow
from rodlift.pvt import BlackOil
from rodlift.rodpump import RodSection, RodString, SimulationOptions, Tubing, discharge_pressure
from rodlift.traverse import Pipe, pressure_traverse

DEFAULT = "aziz_govier_fogarasi"
IN = units.INCH
# The well of the issue: 20 m³/d of a 35 °API oil with 60 m³/m³ of gas, in 1,200 m of
# 62 mm tubing, at 0.5 MPa at the wellhead.
WELL = Pipe.vertical_well(depth=1200.0, diameter=0.062)
FLUID = BlackOil(api=35.0, gas_sg=0.75, gor=60.0, water_cut=0.0)
RATE, WELLHEAD = 20.0 / 86_400.0, 0.5e6  # m³/s, Pa
BOTTOM, TOP = units.degc_to_k(60.0), units.degc_to_k(30.0)  # K
FLOW: dict[str, Any] = {
    "liquid_rate": RATE, "pressure": WELLHEAD, "start": "outlet",
    "inlet_temperature": BOTTOM, "outlet_temperature": TOP,
}  # fmt: skip
OTHERS = (
    "orkiszewski", "orkiszewski_modified", "duns_ros", "mukherjee_brill", "hasan_kabir",
    "chierici", "beggs_brill",
)  # fmt: skip


def test_the_three_take_one_method() -> None:
    defaults = {
        "tubing_outflow": inspect.signature(tubing_outflow).parameters["method"].default,
        "discharge_pressure": inspect.signature(discharge_pressure).parameters["method"].default,
        "SimulationOptions": SimulationOptions().tubing_correlation,
    }
    assert defaults == dict.fromkeys(defaults, DEFAULT)


def test_the_default_is_the_method_named() -> None:
    outflow = tubing_outflow(
        WELL, FLUID, wellhead_pressure=WELLHEAD, bottomhole_temperature=BOTTOM,
        surface_temperature=TOP, segments=20,
    )  # fmt: skip
    named = tubing_outflow(
        WELL, FLUID, wellhead_pressure=WELLHEAD, bottomhole_temperature=BOTTOM,
        surface_temperature=TOP, segments=20, method=DEFAULT,
    )  # fmt: skip
    assert outflow(RATE) == named(RATE)
    rods = RodString(
        (RodSection(length=1200.0, diameter=0.875 * IN),), polished_rod_diameter=1.25 * IN
    )
    tubing = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN)
    pump: dict[str, Any] = {
        "liquid_rate": RATE, "wellhead_pressure": WELLHEAD, "pump_temperature": BOTTOM,
        "surface_temperature": TOP,
    }  # fmt: skip
    assert discharge_pressure(rods, tubing, FLUID, **pump) == discharge_pressure(
        rods, tubing, FLUID, **pump, method=DEFAULT
    )


def test_the_slow_gassy_well_of_the_issue() -> None:
    """The default is among the other methods there; the former one gives half of them.

    7.74 MPa at the bottom, against 6.87 to 9.20 MPa for the seven methods of ``OTHERS``,
    and 3.19 MPa for ``hagedorn_brown_modified``.
    """
    default = tubing_outflow(
        WELL, FLUID, wellhead_pressure=WELLHEAD, bottomhole_temperature=BOTTOM,
        surface_temperature=TOP,
    )(RATE)  # fmt: skip
    bottom = {
        method: pressure_traverse(WELL, FLUID, method=method, **FLOW).end_pressure
        for method in ("hagedorn_brown_modified", *OTHERS)
    }
    others = [bottom[method] for method in OTHERS]
    assert min(others) < default < max(others)
    assert default == pytest.approx(7.74e6, rel=1e-3)
    assert bottom["hagedorn_brown_modified"] < 0.5 * min(others)
