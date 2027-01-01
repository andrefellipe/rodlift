"""The method for wells that is taken when none is named (issue #338).

``tubing_outflow``, ``discharge_pressure`` and the tubing of ``SimulationOptions`` take one
method, ``aziz_govier_fogarasi``: of the ten methods compared with the measured wells of
Aziz, Govier & Fogarasi (1972) and of Chierici, Ciucci & Sclocchi (1974), the closest in
the slow ones (*Scope and limitations*, *The default method for wells*). It was
``hagedorn_brown_modified``, which gives half the pressure of the others in a slow, gassy
well such as that of the issue.

In a fast well, and in one with much gas and little pressure at the wellhead, its map
has mist flow, which its paper does not test and where its pressure was low in most of
the measured wells that have it: there it says so, with the share of the liquid in the
flow, and the three functions pass that on (issue #526).
"""

from __future__ import annotations

import inspect
import warnings
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest

from rodlift import units
from rodlift.exceptions import CorrelationRangeWarning
from rodlift.flow import FlowRegime
from rodlift.flow.correlations import aziz_govier_fogarasi as agf
from rodlift.inflow import LinearIPR
from rodlift.nodal import operating_point, tubing_outflow
from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    Pump,
    RodSection,
    RodString,
    SimulationOptions,
    SurfaceMotion,
    Tubing,
    discharge_pressure,
    simulate,
)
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


# --------------------------------------------------------------------------- #
# Mist flow of the default (issue #526)
# --------------------------------------------------------------------------- #
# The well of the example of tubing_outflow: 2,000 m of 62 mm tubing, a 32 °API oil with
# 30 % of water and 80 m³/m³ of gas, at 1.5 MPa at the wellhead.
FAST_WELL = Pipe.vertical_well(depth=2000.0, diameter=0.062)
FAST_FLUID = BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3)
FAST_WELLHEAD = 1.5e6  # Pa
FAST_BOTTOM, FAST_TOP = units.degc_to_k(80.0), units.degc_to_k(30.0)  # K
FIVE_OTHERS = ("duns_ros", "chierici", "hagedorn_brown_modified", "beggs_brill", "mukherjee_brill")
INFLOW = LinearIPR.from_test(22e6, 600.0 / 86_400.0, pressure=16e6)
# Two pumped wells of 1,200 m, whose fluid goes up the annulus of 2⅞ in tubing and 7/8 in
# rods: the fluid above at 1.0 MPa at the wellhead, and one with more gas (150 m³/m³) at
# 0.3 MPa.
PUMPED_RODS = RodString(
    (RodSection(length=1200.0, diameter=0.875 * IN),), polished_rod_diameter=1.25 * IN
)
PUMPED_TUBING = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN)
PUMPED_BOTTOM, PUMPED_TOP = units.degc_to_k(60.0), units.degc_to_k(30.0)  # K
GASSY_FLUID = BlackOil(api=32.0, gas_sg=0.75, gor=150.0, water_cut=0.3)
GASSY: dict[str, Any] = {"fluid": GASSY_FLUID, "wellhead_pressure": 0.3e6}
BEFORE, AFTER = agf._MIST.split("{:.2g}")
"""What the default says of mist flow, before and after the share of the liquid."""


def _fast_well(rate_m3d: float, method: str = DEFAULT) -> float:
    """Pressure at the bottom of the fast well at a liquid rate in m³/d, Pa."""
    return pressure_traverse(
        FAST_WELL, FAST_FLUID, liquid_rate=rate_m3d / 86_400.0, pressure=FAST_WELLHEAD,
        start="outlet", inlet_temperature=FAST_BOTTOM, outlet_temperature=FAST_TOP, method=method,
    ).end_pressure  # fmt: skip


def _length_in_mist_flow(rate_m3d: float) -> float:
    """Length of the tubing of the fast well that the default has in mist flow, m."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        profile = pressure_traverse(
            FAST_WELL, FAST_FLUID, liquid_rate=rate_m3d / 86_400.0, pressure=FAST_WELLHEAD,
            start="outlet", inlet_temperature=FAST_BOTTOM, outlet_temperature=FAST_TOP,
            method=DEFAULT,
        )  # fmt: skip
    in_mist = np.array([regime is FlowRegime.ANNULAR for regime in profile.regime])
    return float(np.abs(np.diff(profile.distance))[in_mist].sum())


def _fast_outflow(**named: Any) -> Callable[[float], float]:
    """The outflow curve of the fast well, with the default method unless one is named."""
    return tubing_outflow(
        FAST_WELL, FAST_FLUID, wellhead_pressure=FAST_WELLHEAD,
        bottomhole_temperature=FAST_BOTTOM, surface_temperature=FAST_TOP, **named,
    )  # fmt: skip


def _pumped(
    rate_m3d: float,
    *,
    fluid: BlackOil = FAST_FLUID,
    wellhead_pressure: float = 1.0e6,
    **named: Any,
) -> float:
    """Discharge pressure of a pumped well at a liquid rate in m³/d, Pa."""
    return discharge_pressure(
        PUMPED_RODS, PUMPED_TUBING, fluid, liquid_rate=rate_m3d / 86_400.0,
        wellhead_pressure=wellhead_pressure, pump_temperature=PUMPED_BOTTOM,
        surface_temperature=PUMPED_TOP, **named,
    )  # fmt: skip


def _with_the_others(rate_m3d: float, **well: Any) -> list[float]:
    """Discharge pressures of a pumped well by the five other methods, Pa."""
    return [_pumped(rate_m3d, method=method, **well) for method in FIVE_OTHERS]


def _shares(texts: list[str]) -> list[str]:
    """The share of the liquid in each report of mist flow: a number, or ``low to high``."""
    assert all(said.startswith(BEFORE) and said.endswith(AFTER) for said in texts), texts
    return [said[len(BEFORE) : len(said) - len(AFTER)] for said in texts]


def _among(value: float, others: list[float]) -> bool:
    """Whether a pressure is among those of other methods, or within 5 % of their ends."""
    return 0.95 * min(others) < value < 1.05 * max(others)


def test_a_fast_well_is_reported_once_at_the_line_of_the_caller() -> None:
    """At 600 m³/d the upper 810 m of the tubing are in mist flow: the traverse says it once.

    What it says has the lowest and the highest share of the liquid in that flow.
    """
    with pytest.warns(CorrelationRangeWarning) as record:
        _fast_well(600.0)
    assert [w.filename for w in record] == [__file__]
    (share,) = _shares([str(w.message) for w in record])
    low, high = (float(end) for end in share.split(" to "))
    assert 0.0 < low < high < 1.0


@pytest.mark.parametrize("rate_m3d", [100.0, 200.0])
def test_the_same_well_says_nothing_where_it_is_slow(rate_m3d: float) -> None:
    """No part of the tubing has mist flow, and the default is among the other methods."""
    default = _fast_well(rate_m3d)  # a warning would be an error
    assert _among(default, [_fast_well(rate_m3d, method) for method in FIVE_OTHERS])


def test_where_it_is_reported_the_default_is_below_the_other_methods() -> None:
    """Its curve falls as the rate rises, where those of five other methods rise.

    With a flat inflow the two curves then meet far from where those of the others do.
    """
    with pytest.warns(CorrelationRangeWarning):
        default = _fast_well(600.0)
    assert default < 0.9 * min(_fast_well(600.0, method) for method in FIVE_OTHERS)
    assert default < _fast_well(100.0)


def test_the_operating_point_keeps_what_the_default_says() -> None:
    """The curve alone says nothing; the search keeps the report once in its diagnostics."""
    outflow = _fast_outflow()
    outflow(600.0 / 86_400.0)  # a warning would be an error
    point = operating_point(INFLOW, outflow)
    assert point.status == "ok"
    assert [said.category for said in point.diagnostics] == [CorrelationRangeWarning]
    assert len(_shares([said.message for said in point.diagnostics])) == 1
    others = [operating_point(INFLOW, _fast_outflow(method=method)) for method in FIVE_OTHERS]
    assert [(other.status, other.diagnostics) for other in others] == [("ok", ())] * len(others)
    assert float(point.rate) > 1.2 * max(float(other.rate) for other in others)


def test_the_discharge_pressure_of_a_fast_pumped_well_is_reported() -> None:
    """300 m³/d up the annulus of the tubing and the rods: said once, and below the others.

    At 100 m³/d the default says nothing and is among the five other methods.
    """
    with pytest.warns(CorrelationRangeWarning) as record:
        default = _pumped(300.0)
    assert [w.filename for w in record] == [__file__]
    assert len(_shares([str(w.message) for w in record])) == 1
    assert default < 0.85 * min(_with_the_others(300.0))
    assert _among(_pumped(100.0), _with_the_others(100.0))


def test_a_gassy_pumped_well_is_reported_at_an_ordinary_rate() -> None:
    """With much gas and little pressure at the wellhead, the gas alone is fast enough.

    100 m³/d, a liquid at less than half a metre per second, with 150 m³/m³ of gas and
    0.3 MPa at the wellhead: mist flow at the top of the tubing, said once, and a
    discharge pressure far below those of the five other methods. At 20 m³/d the default
    says nothing and is among them.
    """
    with pytest.warns(CorrelationRangeWarning) as record:
        default = _pumped(100.0, **GASSY)
    assert [w.filename for w in record] == [__file__]
    assert len(_shares([str(w.message) for w in record])) == 1
    assert default < 0.7 * min(_with_the_others(100.0, **GASSY))
    assert _among(_pumped(20.0, **GASSY), _with_the_others(20.0, **GASSY))


def test_a_simulation_passes_on_what_the_default_of_its_tubing_says() -> None:
    """``simulate`` computes the discharge pressure with the method of its options.

    A large pump at 12 strokes a minute, in a well with 100 m³/m³ of gas and 0.3 MPa at
    the wellhead: the default of ``SimulationOptions`` has mist flow at the top of the
    tubing and the simulation says so, once, at the line of its caller. With another
    method named it says nothing.
    """
    well: dict[str, Any] = {
        "intake_pressure": 4.0e6, "wellhead_pressure": 0.3e6, "pump_temperature": PUMPED_BOTTOM,
        "surface_temperature": PUMPED_TOP, "damping_viscosity": 0.01,
    }  # fmt: skip
    system = (
        PUMPED_RODS,
        Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True),
        Pump(plunger_diameter=2.25 * IN, dead_space=0.5),
        SurfaceMotion(stroke_length=4.27, strokes_per_minute=12.0),
        BlackOil(api=32.0, gas_sg=0.75, gor=100.0, water_cut=0.3),
    )
    with pytest.warns(CorrelationRangeWarning) as record:
        simulate(*system, **well)
    assert [w.filename for w in record] == [__file__]
    assert len(_shares([str(w.message) for w in record])) == 1
    simulate(*system, **well, options=SimulationOptions(tubing_correlation="duns_ros"))


@pytest.mark.stored_output
def test_the_numbers_of_the_fast_well_in_the_documentation() -> None:
    """What *Scope and limitations* and the changelog give for this well.

    The default gives 15.50 MPa at 100 m³/d and is reported from 260 m³/d. At 300 m³/d,
    with the upper 210 m of the tubing in mist flow, it gives 14.93 MPa, among the five
    other methods (14.36 to 16.01 MPa); at 600 m³/d, with the upper 810 m in mist flow
    and 0.23 to 0.53 of the volume there as liquid, 14.47 MPa, where the five give 17.43
    to 18.80 MPa. With the inflow of ``INFLOW`` the operating point is at 703.9 m³/d,
    and at 461.9 to 531.6 m³/d with the others.
    """
    assert _fast_well(100.0) == pytest.approx(15.50e6, rel=1e-3)
    _fast_well(259.0)  # a warning would be an error
    with pytest.warns(CorrelationRangeWarning) as first:
        _fast_well(260.0)
    assert _shares([str(w.message) for w in first]) == ["0.23"]
    with pytest.warns(CorrelationRangeWarning):
        slower = _fast_well(300.0)
    assert slower == pytest.approx(14.93e6, rel=1e-3)
    others = [_fast_well(300.0, method) for method in FIVE_OTHERS]
    assert min(others) == pytest.approx(14.36e6, rel=1e-3)
    assert max(others) == pytest.approx(16.01e6, rel=1e-3)
    with pytest.warns(CorrelationRangeWarning) as record:
        default = _fast_well(600.0)
    assert _shares([str(w.message) for w in record]) == ["0.23 to 0.53"]
    assert default == pytest.approx(14.47e6, rel=1e-3)
    others = [_fast_well(600.0, method) for method in FIVE_OTHERS]
    assert min(others) == pytest.approx(17.43e6, rel=1e-3)
    assert max(others) == pytest.approx(18.80e6, rel=1e-3)
    assert _length_in_mist_flow(300.0) == pytest.approx(213.5, abs=2.0)
    assert _length_in_mist_flow(600.0) == pytest.approx(809.0, abs=2.0)
    point = operating_point(INFLOW, _fast_outflow())
    assert float(point.rate) * 86_400.0 == pytest.approx(703.9, abs=0.05)
    rates = [
        float(operating_point(INFLOW, _fast_outflow(method=method)).rate) * 86_400.0
        for method in FIVE_OTHERS
    ]
    assert min(rates) == pytest.approx(461.9, abs=0.05)
    assert max(rates) == pytest.approx(531.6, abs=0.05)


@pytest.mark.stored_output
def test_the_numbers_of_the_pumped_wells_in_the_documentation() -> None:
    """What *Scope and limitations* gives for the two pumped wells.

    With 80 m³/m³ of gas and 1.0 MPa at the wellhead: reported from 174 m³/d, and
    6.90 MPa at 300 m³/d, with 0.16 to 0.34 of the volume as liquid in the mist flow,
    where the five other methods give 9.02 to 9.99 MPa. With 150 m³/m³ and 0.3 MPa:
    reported from 48 m³/d, and 2.34 MPa at 100 m³/d, with 0.027 to 0.094 of the volume as
    liquid, where the five give 3.94 to 6.15 MPa.
    """
    found = []
    for well, silent, first, rate in (({}, 173.0, 174.0, 300.0), (GASSY, 47.0, 48.0, 100.0)):
        _pumped(silent, **well)  # a warning would be an error
        with pytest.warns(CorrelationRangeWarning) as begins:
            _pumped(first, **well)
        with pytest.warns(CorrelationRangeWarning) as record:
            default = _pumped(rate, **well)
        others = _with_the_others(rate, **well)
        found.append(
            (
                _shares([str(w.message) for w in begins]),
                _shares([str(w.message) for w in record]),
                round(default / 1e6, 2),
                round(min(others) / 1e6, 2),
                round(max(others) / 1e6, 2),
            )
        )
    assert found == [
        (["0.16"], ["0.16 to 0.34"], 6.90, 9.02, 9.99),
        (["0.027"], ["0.027 to 0.094"], 2.34, 3.94, 6.15),
    ]
