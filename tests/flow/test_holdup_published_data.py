"""Published data for a holdup correlation: the runs of Minami & Brill (1987).

Minami, K. and Brill, J.P. (1987). "Liquid holdup in wet-gas pipelines." *SPE Production
Engineering*, February 1987, pp. 36-44. Tables 1 and 2 (pp. 38-39) have the 111 runs of
the paper, with air and kerosene or water in a horizontal pipe of 3.068-in. inside
diameter: the superficial velocities, the average pressure and temperature, the measured
holdup, and the holdup that each of the two correlations of the paper predicts.
"Correlation 2" is the general one (Eq. 5), which rodlift has as ``minami_brill``.
"""

from __future__ import annotations

import dataclasses
import math

import pytest

from rodlift import units as u
from rodlift.flow import FlowState
from rodlift.flow import holdup as hu

# A sample of the two tables, with both liquids and over the whole range of the predicted
# holdup: run 41 has the smallest of the 111 predictions and run 150 the largest.
# run: (liquid, v_sg ft/s, v_sL ft/s, pressure psia, temperature °F, holdup by Correlation 2)
RUNS: dict[int, tuple[str, float, float, float, float, float]] = {
    2: ("kerosene", 1.808, 0.102, 91.2, 118.0, 0.3305),
    5: ("kerosene", 18.812, 0.181, 45.7, 113.0, 0.0870),
    9: ("kerosene", 15.360, 1.845, 55.3, 104.0, 0.2550),
    24: ("kerosene", 5.599, 0.569, 94.0, 93.0, 0.3119),
    37: ("kerosene", 21.175, 3.120, 66.8, 89.0, 0.2561),
    41: ("kerosene", 48.716, 0.019, 53.3, 114.0, 0.0071),
    47: ("kerosene", 48.537, 0.100, 55.3, 117.0, 0.0249),
    55: ("kerosene", 2.006, 0.185, 84.4, 116.0, 0.3700),
    105: ("water", 34.824, 0.295, 51.2, 116.0, 0.0611),
    106: ("water", 46.907, 0.027, 53.9, 117.0, 0.0088),
    109: ("water", 15.884, 1.844, 58.1, 116.0, 0.2380),
    119: ("water", 47.590, 0.110, 55.7, 100.0, 0.0255),
    122: ("water", 20.081, 2.956, 71.8, 108.0, 0.2459),
    137: ("water", 5.209, 0.560, 77.1, 106.0, 0.3061),
    150: ("water", 1.578, 0.174, 76.5, 96.0, 0.3964),
}


def _state(liquid: str, vsg: float, vsl: float, pressure: float, temperature: float) -> FlowState:
    """The conditions of a run, with the property equations of the paper (p. 37, T in °F)."""
    if liquid == "kerosene":
        density = 62.4 * (0.83756 - 0.000395 * temperature)  # lbm/ft³
        viscosity = 4.955 * math.exp(-0.0111 * temperature)  # cp
        tension = 33.62 - 0.06452 * temperature  # dynes/cm
    else:
        density = 62.4  # "assumed constant"
        viscosity = 2.15 * math.exp(-0.0112 * temperature)
        tension = 79.14 - 0.09259 * temperature
    return FlowState(
        vsl=vsl * u.FT,
        vsg=vsg * u.FT,
        rho_l=density * u.LBM_PER_FT3,
        # The paper has no equation for its air, and the group of Eq. 1 has no property of
        # the gas: these two are nominal (the last test).
        rho_g=5.0,
        mu_g=1.8e-5,
        mu_l=viscosity * u.CP,
        sigma=tension * 1.0e-3,
        diameter=3.068 * u.INCH,
        inclination=0.0,
        pressure=pressure * u.PSI,
    )


@pytest.mark.parametrize("run", RUNS, ids=[f"run{number}" for number in RUNS])
def test_minami_brill_run(run: int) -> None:
    """The holdup that the paper prints for one of its runs, by its general correlation.

    Within 0.0005 of holdup. The tables print the velocities to 0.001 ft/s, the pressure
    to 0.1 psia and the temperature to a degree, and that rounding alone can move the
    holdup of a run of this sample by up to 0.0006 (run 2, whose liquid velocity is
    0.102 ft/s). The largest difference is 0.0004, on that run.
    """
    liquid, vsg, vsl, pressure, temperature, predicted = RUNS[run]
    state = _state(liquid, vsg, vsl, pressure, temperature)
    assert hu.minami_brill(state) == pytest.approx(predicted, abs=5e-4)


def test_minami_brill_does_not_read_the_gas() -> None:
    """Eq. 1 has no property of the gas: the nominal air of the runs changes nothing."""
    state = _state(*RUNS[9][:5])
    other = dataclasses.replace(state, rho_g=2.0 * state.rho_g, mu_g=0.5 * state.mu_g)
    assert hu.minami_brill(other) == hu.minami_brill(state)
