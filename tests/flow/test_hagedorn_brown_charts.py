"""The holdup charts of Hagedorn & Brown against the figures and equations of their paper.

Hagedorn, A.R. and Brown, K.E. (1965), "Experimental study of pressure gradients occurring
during continuous two-phase flow in small-diameter vertical conduits", *J. Pet. Technol.*
17(4), 475-484. The liquid holdup of the method is the product of two readings: the holdup
factor over ψ (Fig. 13) and the secondary correction factor ψ (Fig. 9). The abscissa of
Fig. 13 holds a third reading, the coefficient ``CN_L`` of the viscosity number (Fig. 12).
The three figures are on p. 481, the four groups of their abscissas are Eq. 14 (p. 479),
and steps 5 and 6 of the procedure (p. 482) say how they are read.

The points of the figures below were read on a scan of the paper. Each curve was followed
along its line, and a point got its two values from the tick marks of the opposite axes,
weighted by its place between them: a scanned figure is not quite a rectangle. Brill &
Beggs (1991, Figs. 3.6 to 3.8) and Brill & Mukherjee (1999, Fig. 4.2) print the same
curves, and the same reading of them gives the same points within 0.005 in ψ (0.010 on
its steepest part, near 0.03), 0.005 in the holdup factor and 1.3 % in ``CN_L``. A figure
is read that well.

The tables of rodlift are further from the figures than that. The tolerances below are
what the tables meet, not what a reading can give: ``docs/verification.md`` has the
differences that were measured.
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from rodlift import units as u
from rodlift.flow import FlowState
from rodlift.flow.correlations import hagedorn_brown as hb
from rodlift.flow.friction import moody_friction_factor

PSI_PER_FT = u.PSI / u.FT

# The flows of these tests leave the charts and go below the no-slip holdup, which the
# method reports (``tests/flow/test_chart_ends.py``): here the numbers are compared.
pytestmark = pytest.mark.filterwarnings(
    "ignore:Hagedorn & Brown:rodlift.exceptions.CorrelationRangeWarning"
)

# Fig. 9: N_GV N_L^0.380 / N_D^2.14 against ψ. The curve ends at 0.089.
FIG_9 = [
    (0.015, 1.028),
    (0.0175, 1.059),
    (0.02, 1.099),
    (0.0225, 1.154),
    (0.025, 1.225),
    (0.0275, 1.321),
    (0.03, 1.397),
    (0.0325, 1.471),
    (0.035, 1.524),
    (0.0375, 1.567),
    (0.04, 1.596),
    (0.045, 1.650),
    (0.05, 1.688),
    (0.055, 1.720),
    (0.06, 1.746),
    (0.065, 1.766),
    (0.07, 1.784),
    (0.075, 1.800),
    (0.08, 1.812),
    (0.085, 1.821),
    (0.089, 1.829),
]
# Fig. 12: N_L against CN_L, away from the plotted points that cover the line.
FIG_12 = [
    (0.0025, 0.00197),
    (0.003, 0.00201),
    (0.004, 0.00207),
    (0.005, 0.00214),
    (0.007, 0.00226),
    (0.01, 0.00241),
    (0.015, 0.00264),
    (0.02, 0.00286),
    (0.025, 0.00305),
    (0.03, 0.00326),
    (0.035, 0.00346),
    (0.05, 0.00414),
    (0.06, 0.00466),
    (0.07, 0.00517),
    (0.08, 0.00565),
    (0.1, 0.00652),
    (0.16, 0.00832),
    (0.2, 0.00920),
    (0.25, 0.01000),
    (0.3, 0.01050),
    (0.35, 0.01090),
]
# Fig. 13: (N_LV / N_GV^0.575) (p/p_a)^0.10 (CN_L / N_D) against the holdup factor over ψ.
FIG_13 = [
    (3.0e-6, 0.065),
    (4.0e-6, 0.080),
    (5.0e-6, 0.092),
    (7.0e-6, 0.117),
    (1.0e-5, 0.143),
    (1.5e-5, 0.169),
    (2.0e-5, 0.185),
    (3.0e-5, 0.203),
    (4.0e-5, 0.225),
    (5.0e-5, 0.245),
    (7.0e-5, 0.282),
    (1.0e-4, 0.328),
    (1.5e-4, 0.392),
    (2.0e-4, 0.445),
    (3.0e-4, 0.529),
    (4.0e-4, 0.598),
    (5.0e-4, 0.649),
    (7.0e-4, 0.738),
    (1.0e-3, 0.815),
    (1.5e-3, 0.883),
    (2.0e-3, 0.921),
    (3.0e-3, 0.959),
    (4.0e-3, 0.974),
    (5.0e-3, 0.983),
]

# What the tables of rodlift meet. A figure is read to 0.005, and CN_L to 1.3 %.
PSI_WITHIN = 0.012  # up to an abscissa of 0.04
PSI_WITHIN_BEYOND = 0.025  # beyond it the table is the lower one, by 0.021 where it ends
CNL_WITHIN = 0.03  # of the reading: the table is the higher one, by 1 % on average
HOLDUP_FACTOR_WITHIN = 0.025  # the table is the lower one, by 0.013 on average

P_ATMOSPHERIC = 14.7  # psia: the paper says "atmospheric"; Brill & Mukherjee, Example 4.2

# The well of Brill & Mukherjee (1999), Examples 3.2 and 4.2 (p. 31): 6-in. tubing,
# v_SL = 3.97 ft/s, v_Sg = 3.86 ft/s, ρ_L = 47.61 lbm/ft³, μ_L = 0.97 cP, μ_g = 0.016 cP,
# σ = 8.41 dyn/cm, p = 1,700 psia. The gas density is that of
# tests/flow/test_published_examples.py; no group has it.
EXAMPLE = FlowState(
    vsl=3.97 * u.FT,
    vsg=3.86 * u.FT,
    rho_l=47.61 * u.LBM_PER_FT3,
    rho_g=5.88 * u.LBM_PER_FT3,
    mu_l=0.97 * u.CP,
    mu_g=0.016 * u.CP,
    sigma=8.41e-3,
    diameter=0.5 * u.FT,
    roughness=0.00006 * u.FT,
    pressure=1700.0 * u.PSI,
)


def groups(state: FlowState) -> tuple[float, float, float, float]:
    """``N_LV``, ``N_GV``, ``N_D`` and ``N_L`` by Eq. 14 of the paper, in its units."""
    density = state.rho_l / u.LBM_PER_FT3  # lbm/ft³
    tension = state.sigma * 1.0e3  # dyn/cm
    return (
        1.938 * (state.vsl / u.FT) * (density / tension) ** 0.25,
        1.938 * (state.vsg / u.FT) * (density / tension) ** 0.25,
        120.872 * (state.diameter / u.FT) * math.sqrt(density / tension),
        0.15726 * (state.mu_l / u.CP) * (1.0 / (density * tension**3)) ** 0.25,
    )


def holdup_factor_abscissa(state: FlowState, cn_l: float) -> float:
    """The abscissa of Fig. 13 (step 5 of the procedure, and the left side of Eq. 15)."""
    n_lv, n_gv, n_d, _ = groups(state)
    pressure = state.pressure / u.PSI / P_ATMOSPHERIC
    return float(n_lv / n_gv**0.575 * pressure**0.1 * cn_l / n_d)


def psi_abscissa(state: FlowState) -> float:
    """The abscissa of Fig. 9 (step 6 of the procedure)."""
    _, n_gv, n_d, n_l = groups(state)
    return float(n_gv * n_l**0.380 / n_d**2.14)


def psi_table(abscissa: float) -> float:
    return hb._interp_clamped(hb._PSI_X, hb._PSI_Y, abscissa)


def cn_l_table(n_l: float) -> float:
    return float(10.0 ** hb._interp_clamped(hb._CNL_X, hb._CNL_Y, math.log10(n_l)))


def holdup_factor_table(abscissa: float) -> float:
    return hb._interp_clamped(hb._HL_X, hb._HL_Y, math.log10(1.0e5 * abscissa))


def chart_holdup(state: FlowState) -> float:
    """``ψ (H_L/ψ)`` read from the tables at the groups of the paper, and no more than 1."""
    abscissa = holdup_factor_abscissa(state, cn_l_table(groups(state)[3]))
    return min(holdup_factor_table(abscissa) * psi_table(psi_abscissa(state)), 1.0)


def _log_uniform(lo: float, hi: float) -> st.SearchStrategy[float]:
    return st.floats(math.log(lo), math.log(hi)).map(math.exp)


STATES = st.builds(
    FlowState,
    vsl=_log_uniform(1e-3, 10.0),
    vsg=_log_uniform(1e-3, 50.0),
    rho_l=st.floats(600.0, 1100.0),
    rho_g=_log_uniform(0.8, 250.0),
    mu_l=_log_uniform(2e-4, 0.5),
    mu_g=_log_uniform(8e-6, 4e-5),
    sigma=_log_uniform(0.005, 0.08),
    diameter=_log_uniform(0.025, 0.3),
    roughness=_log_uniform(1e-6, 1e-3),
    pressure=_log_uniform(2e5, 4e7),
)


# --------------------------------------------------------------------------- #
# The three figures
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(("abscissa", "psi"), FIG_9)
def test_secondary_correction_factor_against_fig_9(abscissa: float, psi: float) -> None:
    within = PSI_WITHIN if abscissa <= 0.04 else PSI_WITHIN_BEYOND
    assert psi_table(abscissa) == pytest.approx(psi, abs=within)


@pytest.mark.parametrize(("n_l", "cn_l"), FIG_12)
def test_viscosity_number_coefficient_against_fig_12(n_l: float, cn_l: float) -> None:
    assert cn_l_table(n_l) == pytest.approx(cn_l, rel=CNL_WITHIN)


@pytest.mark.parametrize(("abscissa", "holdup_factor"), FIG_13)
def test_holdup_factor_against_fig_13(abscissa: float, holdup_factor: float) -> None:
    assert holdup_factor_table(abscissa) == pytest.approx(holdup_factor, abs=HOLDUP_FACTOR_WITHIN)


def test_the_tables_rise_as_the_curves_of_the_figures_do() -> None:
    for abscissas, values in (
        (hb._PSI_X, hb._PSI_Y),
        (hb._CNL_X, hb._CNL_Y),
        (hb._HL_X, hb._HL_Y),
    ):
        assert len(abscissas) == len(values)
        assert np.all(np.diff(abscissas) > 0.0)
        assert np.all(np.diff(values) > 0.0)


def test_psi_is_one_where_the_curve_of_fig_9_begins() -> None:
    """The curve leaves ψ = 1 near an abscissa of 0.01; below it there is no correction."""
    assert (hb._PSI_X[0], hb._PSI_Y[0]) == (0.0108, 1.0)
    assert psi_table(0.0) == psi_table(0.0108) == 1.0


# --------------------------------------------------------------------------- #
# The groups and the abscissas
# --------------------------------------------------------------------------- #
def test_the_groups_of_eq_14_in_the_example_of_the_monograph() -> None:
    """Brill & Mukherjee (1999), Example 4.2 (p. 31): the groups and the two readings."""
    n_lv, n_gv, n_d, n_l = groups(EXAMPLE)
    assert n_lv == pytest.approx(11.87, abs=0.005)
    assert n_gv == pytest.approx(11.54, abs=0.005)
    assert n_d == pytest.approx(143.8, abs=0.05)
    assert n_l == pytest.approx(0.0118, abs=0.00005)
    # "From Fig. 4.3, N_LC = 0.0024": Fig. 12 of the paper gives 0.00250 there, and the
    # table of rodlift 0.00252.
    assert cn_l_table(n_l) == pytest.approx(0.0024, abs=0.00015)
    # With 0.0024 the abscissa of Fig. 13 is 7.81e-5, and "H_L/ψ = 0.3": Fig. 13 of the
    # paper gives 0.295 there, and the table of rodlift 0.280.
    assert holdup_factor_abscissa(EXAMPLE, 0.0024) == pytest.approx(7.81e-5, rel=1e-3)
    assert holdup_factor_table(7.81e-5) == pytest.approx(0.3, abs=0.025)


@settings(max_examples=200, deadline=None)
@given(state=STATES)
def test_the_holdup_is_the_product_of_the_two_readings(state: FlowState) -> None:
    """``H_L = ψ (H_L/ψ)``, read at the groups of Eq. 14 (steps 5 and 6, p. 482)."""
    assert hb.hagedorn_brown(state).holdup == pytest.approx(chart_holdup(state), rel=1e-9)


@settings(max_examples=100, deadline=None)
@given(factor=_log_uniform(0.05, 20.0))
def test_the_velocities_count_as_one_ratio_where_psi_is_one(factor: float) -> None:
    """``N_LV / N_GV^0.575``: the exponent that the paper found (p. 479)."""
    other = replace(EXAMPLE, vsg=EXAMPLE.vsg * factor, vsl=EXAMPLE.vsl * factor**0.575)
    assert psi_abscissa(other) < hb._PSI_X[0]
    holdup = hb.hagedorn_brown(EXAMPLE).holdup
    assert holdup < 1.0
    assert hb.hagedorn_brown(other).holdup == pytest.approx(holdup, rel=1e-12)


@settings(max_examples=100, deadline=None)
@given(factor=_log_uniform(0.1, 10.0))
def test_the_pressure_counts_to_the_power_one_tenth(factor: float) -> None:
    """``(p/p_a)^0.1``: the exponent that the paper found (p. 479)."""
    other = replace(EXAMPLE, pressure=EXAMPLE.pressure * factor, vsl=EXAMPLE.vsl / factor**0.1)
    holdup = hb.hagedorn_brown(EXAMPLE).holdup
    assert hb.hagedorn_brown(other).holdup == pytest.approx(holdup, rel=1e-12)


# --------------------------------------------------------------------------- #
# The gradient equation
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("gas", [0.3, 1.0, 3.86, 12.0])
def test_the_gradient_equation_in_the_units_of_the_paper(gas: float) -> None:
    """Eq. 1 without its last term, with Eqs. 2, 8 and 12 (pp. 477 and 478).

    ``144 Δp/Δh = ρ_m + f q_L² M² / (2.9652e11 D⁵ ρ_m)``: ``q_L`` is the liquid rate in
    B/D and ``M`` the mass of oil, water and gas that goes with a barrel of liquid, so
    that ``q_L M`` is the mass rate in lbm/D. The friction factor is that of the Moody
    diagram (Fig. 4) at the Reynolds number of Eq. 12, ``0.022 q_L M / (D μ_L^H_L
    μ_g^(1-H_L))``. The two constants are printed to five and to two figures.
    """
    state = replace(EXAMPLE, vsg=gas * u.FT)
    result = hb.hagedorn_brown(state)
    diameter = state.diameter / u.FT
    density_l, density_g = state.rho_l / u.LBM_PER_FT3, state.rho_g / u.LBM_PER_FT3
    area = math.pi * diameter**2 / 4.0
    mass_rate = 86400.0 * area * (density_l * state.vsl + density_g * state.vsg) / u.FT  # q_L M
    holdup = result.holdup
    density = density_l * holdup + density_g * (1.0 - holdup)  # Eq. 2
    viscosity = (state.mu_l / u.CP) ** holdup * (state.mu_g / u.CP) ** (1.0 - holdup)  # Eq. 8
    reynolds = 2.2e-2 * mass_rate / (diameter * viscosity)  # Eq. 12
    factor = float(moody_friction_factor(reynolds, state.roughness / state.diameter))
    friction = factor * mass_rate**2 / (2.9652e11 * diameter**5 * density)
    assert result.elevation / PSI_PER_FT == pytest.approx(density / 144.0, rel=1e-12)
    assert result.friction / PSI_PER_FT == pytest.approx(friction / 144.0, rel=2e-3)
