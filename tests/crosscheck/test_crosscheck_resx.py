"""Cross-check against ResX: the pump card from a surface card.

`ResX <https://github.com/shailesh2790/resx-engine>`_ (Apache License 2.0), the work of
another author, computes the pump card from a measured surface card with Gibbs' damped
wave equation, solved by Fourier series section by section: the method of
``diagnose(method="fourier")``. The two are given the same surface card, computed by
:func:`~rodlift.rodpump.simulate` for a uniform rod string and for two tapered ones, the
same damping coefficient and ResX's steel. *Public cross-checks* in
``docs/verification.md`` gives the numbers and the reasons for the differences.

ResX is not on PyPI. ``.github/workflows/crosscheck-resx.yml`` installs it from its
repository at the commit of ``requirements-resx.txt``, and the tests are skipped where it
is not installed::

    uv pip install -r tests/crosscheck/requirements-resx.txt
    uv run --no-sync pytest tests/crosscheck/test_crosscheck_resx.py
"""

from __future__ import annotations

import functools
import math

import numpy as np
import pytest

from rodlift import units
from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    Pump,
    PumpingUnit,
    RodPumpResult,
    RodSection,
    RodString,
    Tubing,
    diagnose,
    simulate,
)
from rodlift.typing import FloatArray

wave = pytest.importorskip("resx.rodpump.wave")
rodstring = pytest.importorskip("resx.rodpump.rodstring")

IN, FT, LBF, LBM = units.INCH, units.FT, units.LBF, units.LBM
SPM = 8.0
WELLHEAD = 1.0e6  # Pa

# ResX's steel: 490 lb/ft³ and 30.5 × 10⁶ psi, with no weight of couplings. Its speed of
# sound, sqrt(E g / ρ), takes g = 32.174 ft/s², which is not the standard 32.17405: the
# density that gives rodlift the same speed is larger by their ratio.
STEEL_DENSITY = 490.0 * LBM / FT**3
STEEL_MODULUS = 30.5e6 * units.PSI
RESX_GRAVITY = 32.174  # ft/s²
SAME_SPEED_DENSITY = STEEL_DENSITY * (9.80665 / FT) / RESX_GRAVITY
WATER = 62.4 * LBM / FT**3  # the water of ResX's specific gravities

# Rod sizes in eighths of an inch, as ResX takes them, and lengths in m: 1,300 m of 7/8 in,
# a taper of 1 in over 3/4 in, and one of 1 in, 7/8 in and 3/4 in.
STRINGS = {
    "7": ((7, 1300.0),),
    "8-6": ((8, 650.0), (6, 650.0)),
    "8-7-6": ((8, 400.0), (7, 450.0), (6, 450.0)),
}
DAMPING = (0.0, 0.4, 1.0)  # 1/s; 0.4 is ResX's default


def rods(name: str, density: float = STEEL_DENSITY) -> RodString:
    """A string of :data:`STRINGS`, of ResX's steel."""
    return RodString(
        tuple(RodSection(length=length, diameter=size / 8 * IN) for size, length in STRINGS[name]),
        polished_rod_diameter=1.25 * IN,
        density=density,
        elastic_modulus=STEEL_MODULUS,
        weight_factor=1.0,
    )


@functools.cache
def card(name: str) -> RodPumpResult:
    """The surface card of a well with a string of :data:`STRINGS`, from ``simulate``."""
    unit = PumpingUnit(
        geometry="class_i", a=111 * IN, c=96.05 * IN, p=114 * IN, r=37 * IN, k=151.34 * IN,
        i=96 * IN, strokes_per_minute=SPM,
    )  # fmt: skip
    return simulate(
        rods(name),
        Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True),
        Pump(plunger_diameter=1.75 * IN, dead_space=0.5),
        unit,
        BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.4),
        intake_pressure=1.5e6,
        wellhead_pressure=WELLHEAD,
        pump_temperature=340.0,
        surface_temperature=300.0,
        damping_viscosity=0.01,
    )


def resx_pump_card(name: str, damping: float) -> tuple[FloatArray, FloatArray]:
    """Pump position (m) and load (N) of ResX for the surface card of a string.

    ResX's buoyancy is that of a liquid of one specific gravity: the one whose column from
    the wellhead to the pump is the difference of the pressures that rodlift is given.
    """
    result = card(name)
    length = sum(length for _, length in STRINGS[name])
    gravity = (result.discharge_pressure - WELLHEAD) / (length * 9.80665) / WATER
    surface = wave.Card(result.surface_position / IN, result.surface_load / LBF, 60.0 / SPM)
    string = rodstring.RodString(
        [
            rodstring.RodSection(api_number=size, length_ft=length / FT)
            for size, length in STRINGS[name]
        ]
    )
    pump = wave.surface_to_downhole(
        surface, string, damping_per_s=damping, fluid_specific_gravity=gravity
    )
    return pump.position_in * IN, pump.load_lb * LBF


def rodlift_pump_card(
    name: str,
    damping: float,
    *,
    density: float = STEEL_DENSITY,
    wellhead: float = WELLHEAD,
    position_harmonics: int | None = None,
) -> tuple[FloatArray, FloatArray]:
    """Pump position (m) and load (N) of ``diagnose(method="fourier")``.

    Every harmonic of the load is kept, and of the position unless ``position_harmonics``
    says otherwise.
    """
    result = card(name)
    diagnosed = diagnose(
        rods(name, density),
        result.surface_position,
        result.surface_load,
        strokes_per_minute=SPM,
        discharge_pressure=result.discharge_pressure - WELLHEAD + wellhead,
        wellhead_pressure=wellhead,
        damping_coefficient=damping,
        method="fourier",
        fourier_terms=None,
        position_harmonics=position_harmonics,
    )
    return diagnosed.pump_position, diagnosed.pump_load


def differences(
    ours: tuple[FloatArray, FloatArray], theirs: tuple[FloatArray, FloatArray]
) -> tuple[float, float]:
    """Largest difference of the positions from their lowest points, over the stroke, and
    of the loads about their means, over the range of the load."""
    (position, load), (other_position, other_load) = ours, theirs
    stroke, span = float(np.ptp(position)), float(np.ptp(load))
    by_position = np.max(
        np.abs((position - np.min(position)) - (other_position - np.min(other_position)))
    )
    by_load = np.max(np.abs((load - load.mean()) - (other_load - other_load.mean())))
    return float(by_position) / stroke, float(by_load) / span


@pytest.mark.parametrize("position_harmonics", [None, 20])
@pytest.mark.parametrize("damping", DAMPING)
@pytest.mark.parametrize("name", STRINGS)
def test_the_pump_card_is_that_of_resx(
    name: str, damping: float, position_harmonics: int | None
) -> None:
    # At ResX's speed of sound the two transfers are the same to rounding: the position
    # from its lowest point and the load about its mean. With 20 harmonics of the
    # position, rodlift's default, too: the motion of a beam unit has no more.
    ours = rodlift_pump_card(
        name, damping, density=SAME_SPEED_DENSITY, position_harmonics=position_harmonics
    )
    by_position, by_load = differences(ours, resx_pump_card(name, damping))
    assert by_position < 1e-9
    assert by_load < 1e-8


@pytest.mark.parametrize("damping", DAMPING)
@pytest.mark.parametrize("name", STRINGS)
def test_the_steel_of_resx_as_it_is_written(name: str, damping: float) -> None:
    # Its g of 32.174 ft/s² in the speed of sound, and not in the weight or the stiffness.
    by_position, by_load = differences(
        rodlift_pump_card(name, damping), resx_pump_card(name, damping)
    )
    assert 1e-9 < by_position < 2e-7
    assert 1e-8 < by_load < 2e-6


@pytest.mark.parametrize("wellhead", [WELLHEAD, units.P_STANDARD])
@pytest.mark.parametrize("name", STRINGS)
def test_the_mean_load_differs_by_the_pressures_on_the_rods(name: str, wellhead: float) -> None:
    # rodlift's pump load is the true load on the bottom rod, which has the pressure at
    # the pump on its lower end; ResX's is the weight of the rods less that of the liquid
    # that they displace. And ResX has no wellhead pressure, which rodlift has on the
    # polished rod. The weights are the same, and so is the column of liquid.
    _, load = rodlift_pump_card(name, 0.4, wellhead=wellhead)
    _, other_load = resx_pump_card(name, 0.4)
    discharge = card(name).discharge_pressure - WELLHEAD + wellhead
    bottom = math.pi / 4 * (STRINGS[name][-1][0] / 8 * IN) ** 2
    polished = math.pi / 4 * (1.25 * IN) ** 2
    expected = -(discharge - units.P_STANDARD) * bottom + (wellhead - units.P_STANDARD) * polished
    assert float(load.mean() - other_load.mean()) == pytest.approx(
        expected, abs=1e-9 * float(np.ptp(load))
    )
    if name == "7" and wellhead == WELLHEAD:  # the number of docs/verification.md
        assert round(expected) == -4078
