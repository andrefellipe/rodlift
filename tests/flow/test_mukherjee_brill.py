"""Mukherjee & Brill's method against the pages of the paper.

Mukherjee, H. and Brill, J.P. (1985), "Pressure drop correlations for inclined two-phase
flow", *J. Energy Resour. Technol.* 107(4), 549-554. The paper has the pressure balance
and the friction factor (Eqs. 1 to 5, p. 550), the four flow-pattern transitions (Eqs. 6
to 9, p. 551), the holdup equation and its eighteen coefficients (Eq. 10 and Table 1,
p. 551), the friction of bubble and slug flow (Eq. 14, p. 552), stratified flow (Eqs. 15
to 27, pp. 552 and 553), and the friction of annular flow (Table 2 and the six steps
below it, p. 553). The equations and the tables below were read on the pages themselves.

The paper gives the four transitions, and not the order in which they are asked. That
order is the flow chart of Brill & Mukherjee (1999), *Multiphase Flow in Wells*, Fig. 4.19
(p. 45), whose Example 4.8 (p. 46) is the one worked example of the method.

The program of the method is printed in Brill & Beggs (1991), *Two-Phase Flow in Pipes*,
6th ed., Appendix A.1 (pp. A-18i to A-18l). It has the one limit of the holdup that the
paper does not give: for an angle of zero or more, a holdup below the no-slip holdup is
set to it (p. A-18i). It has no upper limit (p. A-18l).

Four things are rodlift's and not the paper's, and the tests say where:

- stratified flow takes the sum of the momentum balances of the two layers (Eq. 17) in a
  pipe of any diameter; the paper chose the balance of the gas (Eq. 15) for its own
  calculations, of tests in a pipe of 1.5 in., and gives the sum for large pipes and for
  a shear between the layers that is not known;
- the friction-factor ratio of annular flow is interpolated on the logarithm of the holdup
  ratio, the axis of Fig. 4 (the paper says "interpolated"), and is 1 beyond the table;
- uphill and level the holdup is at least the no-slip holdup, as in the program, and
  where the bracket of Eq. 10 is not negative, which is from a liquid viscosity number of
  0.15 to 0.40, rodlift has no value: the equation gives a pipe full of liquid there, or
  more than full, whatever the gas rate (the program computes on with it);
- the friction factor is that of the library, which is laminar up to a Reynolds number of
  2,100 where the paper has 2,000 (Eq. 3).

``docs/verification.md`` has them under *Modelling choices*.
"""

from __future__ import annotations

import math
import re
import warnings
from dataclasses import replace
from itertools import pairwise

import pytest
from hypothesis import assume, given, reject, settings
from hypothesis import strategies as st

from rodlift import units as u
from rodlift._interp import interp1
from rodlift.exceptions import (
    CorrelationDomainError,
    CorrelationRangeWarning,
    RodliftWarning,
)
from rodlift.flow import CorrelationName, FlowRegime, FlowState, pressure_gradient
from rodlift.flow._field import FieldGradient, FieldState, to_field
from rodlift.flow.correlations import mukherjee_brill as mb
from rodlift.flow.friction import moody_friction_factor
from rodlift.flow.state import GradientResult
from rodlift.pvt import BlackOil
from rodlift.traverse import Pipe, pressure_traverse

PSI_PER_FT = u.PSI / u.FT
PA_PER_M = PSI_PER_FT / 144.0  # of a gradient in lbf/ft² per ft
G = 9.80665  # m/s²
G_FT = G / u.FT  # ft/s², and g_c in lbm·ft/(lbf·s²)
REYNOLDS = u.LBM / u.FT / u.CP  # ρ v d / μ for lbm/ft³, ft/s, ft and cP

# Table 1 (p. 551): C1 to C6 of Eq. 10.
UPHILL_AND_HORIZONTAL = (-0.380113, 0.129875, -0.119788, 2.343227, 0.475686, 0.288657)
DOWNHILL_STRATIFIED = (-1.330282, 4.808139, 4.171584, 56.262268, 0.079951, 0.504887)
DOWNHILL_OTHER = (-0.516644, 0.789805, 0.551627, 15.519214, 0.371771, 0.393952)

# Table 2 (p. 553): the holdup ratio H_R = λ_L / H_L and the friction-factor ratio f_R.
TABLE_2 = [
    (0.01, 1.00),
    (0.20, 0.98),
    (0.30, 1.20),
    (0.40, 1.25),
    (0.50, 1.30),
    (0.70, 1.25),
    (1.00, 1.00),
    (10.00, 1.00),
]

# The well of Example 3.2 of Brill & Mukherjee (1999), which Example 4.8 uses.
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

# The two liquids of the tests of the paper at 60 °F (p. 549): the viscosity in cp, the
# density in lbm/ft³ and the surface tension in dyn/cm.
KEROSENE = (2.0, 51.0, 26.0)
LUBE_OIL = (29.0, 53.0, 35.0)

# How far from a transition, as a fraction of it, the flow pattern is asked on each side.
BESIDE = 2.0e-4


# --------------------------------------------------------------------------- #
# The paper, written here from its pages
# --------------------------------------------------------------------------- #
def bubble_slug_uphill(s: FieldState) -> float:
    """Eq. 6: the liquid velocity number above which uphill flow is bubble flow."""
    sin_t = math.sin(s.theta)
    exponent = math.log10(s.n_gv) + 0.940 + 0.074 * sin_t - 0.855 * sin_t**2 + 3.695 * s.n_l
    return float(10.0**exponent)


def slug_annular(s: FieldState) -> float:
    """Eq. 7: the gas velocity number above which the flow is annular mist."""
    return float(10.0 ** (1.401 - 2.694 * s.n_l + 0.521 * s.n_lv**0.329))


def bubble_slug_downhill(s: FieldState) -> float:
    """Eq. 8: the gas velocity number of the bubble/slug transition, downhill and level."""
    sin_t = math.sin(s.theta)
    log_lv = math.log10(s.n_lv)
    exponent = (
        0.431 + 1.132 * sin_t - 3.003 * s.n_l - 1.138 * log_lv * sin_t - 0.429 * log_lv**2 * sin_t
    )
    return float(10.0**exponent)


def stratified_boundary(s: FieldState) -> float:
    """Eq. 9: the liquid velocity number below which downhill flow is stratified."""
    sin_t = math.sin(s.theta)
    exponent = (
        0.321
        - 0.017 * s.n_gv
        - 4.267 * sin_t
        - 2.972 * s.n_l
        - 0.033 * math.log10(s.n_gv) ** 2
        - 3.925 * sin_t**2
    )
    return float(10.0**exponent)


def flow_pattern(s: FieldState) -> FlowRegime:
    """The flow chart of Brill & Mukherjee (1999), Fig. 4.19, with Eqs. 6 to 9."""
    if s.n_gv > slug_annular(s):
        return FlowRegime.ANNULAR
    if s.theta > 0.0:
        return FlowRegime.BUBBLE if s.n_lv > bubble_slug_uphill(s) else FlowRegime.SLUG
    if abs(s.theta) > math.radians(30.0):
        if not s.n_gv > bubble_slug_downhill(s):
            return FlowRegime.BUBBLE
        return FlowRegime.SLUG if s.n_lv > stratified_boundary(s) else FlowRegime.STRATIFIED
    if not s.n_lv > stratified_boundary(s):
        return FlowRegime.STRATIFIED
    return FlowRegime.SLUG if s.n_gv > bubble_slug_downhill(s) else FlowRegime.BUBBLE


def holdup_equation(s: FieldState, coefficients: tuple[float, ...]) -> float:
    """Eq. 10."""
    c1, c2, c3, c4, c5, c6 = coefficients
    sin_t = math.sin(s.theta)
    group = (c1 + c2 * sin_t + c3 * sin_t**2 + c4 * s.n_l**2) * s.n_gv**c5 / s.n_lv**c6
    return math.exp(group)


def table_1(s: FieldState, pattern: FlowRegime) -> tuple[float, ...]:
    """The set of Table 1 for the direction and the pattern of the flow."""
    if s.theta >= 0.0:
        return UPHILL_AND_HORIZONTAL
    return DOWNHILL_STRATIFIED if pattern is FlowRegime.STRATIFIED else DOWNHILL_OTHER


def holdup(s: FieldState, pattern: FlowRegime) -> float:
    """Eq. 10 with the set of Table 1 for the direction and the pattern of the flow.

    The lower limit is that of the program: uphill and level, the holdup is not below the
    no-slip one.
    """
    h_l = holdup_equation(s, table_1(s, pattern))
    return max(h_l, s.lam) if s.theta >= 0.0 else h_l


def full_pipe(theta: float, coefficients: tuple[float, ...]) -> float:
    """The liquid viscosity number at which the bracket of Eq. 10 is zero, at an angle in rad.

    C1 + C2 sin θ + C3 sin² θ + C4 N_L² = 0. From there the equation gives a holdup of 1 or
    more, whatever the two velocity numbers.
    """
    c1, c2, c3, c4, _, _ = coefficients
    sin_t = math.sin(theta)
    return math.sqrt(-(c1 + c2 * sin_t + c3 * sin_t**2) / c4)


def friction_factor_ratio(holdup_ratio: float) -> float:
    """Table 2 between its rows, on the logarithm of the holdup ratio; its ends beyond them."""
    if holdup_ratio <= TABLE_2[0][0]:
        return TABLE_2[0][1]
    for (x0, f0), (x1, f1) in pairwise(TABLE_2):
        if holdup_ratio <= x1:
            return f0 + (f1 - f0) * math.log10(holdup_ratio / x0) / math.log10(x1 / x0)
    return TABLE_2[-1][1]


def colebrook(reynolds: float, relative_roughness: float) -> float:
    """Eq. 4, as the paper writes Colebrook's equation, by repeated substitution."""
    f = 0.02
    for _ in range(100):
        inner = 2.0 * relative_roughness + 18.7 / (reynolds * math.sqrt(f))
        f = (1.74 - 2.0 * math.log10(inner)) ** -2
    return f


def stratified_flow(
    s: FieldState, h_l: float, *, gas_alone: bool = False, shear_divisor: float = 2.0
) -> tuple[float, float]:
    """Friction and elevation of stratified flow in lbf/ft² per ft, with Eqs. 18 to 27.

    As the paper prints it and rodlift has it: the sum of the balances of the two layers
    (Eq. 17), with a wall shear of f ρ v² / (2 g_c) (Eqs. 26 and 27). ``gas_alone`` is the
    balance of the gas (Eq. 15) without the shear between the layers, for which the paper
    has no equation: Eq. 4.145 of Brill & Mukherjee (1999). A ``shear_divisor`` of 8 is
    the wall shear of single-phase flow with the Moody factor (Eq. 2).
    """
    low, high = 0.0, 2.0 * math.pi  # Eq. 20 for the angle δ that the liquid subtends
    for _ in range(200):
        delta = 0.5 * (low + high)
        if (delta - math.sin(delta)) / (2.0 * math.pi) < h_l:
            low = delta
        else:
            high = delta
    delta = 0.5 * (low + high)
    area = math.pi * s.d**2 / 4.0
    area_l = h_l * area  # Eq. 20
    area_g = area - area_l  # Eq. 21
    perimeter = math.pi * s.d
    perimeter_g = (1.0 - delta / (2.0 * math.pi)) * perimeter  # Eq. 23
    perimeter_l = perimeter - perimeter_g  # Eq. 22
    half = math.sin(delta / 2.0)
    d_l = s.d * (delta - math.sin(delta)) / (delta + 2.0 * half)  # Eq. 24
    d_g = s.d * (2.0 * math.pi - (delta - math.sin(delta))) / (2.0 * math.pi - delta + 2.0 * half)
    v_l = s.vsl / h_l
    v_g = s.vsg / (1.0 - h_l)
    f_l = moody_friction_factor(REYNOLDS * d_l * v_l * s.rho_l / s.mu_l, s.ed)
    f_g = moody_friction_factor(REYNOLDS * d_g * v_g * s.rho_g / s.mu_g, s.ed)
    shear_l = f_l * s.rho_l * v_l**2 / (shear_divisor * G_FT)  # Eq. 26
    shear_g = f_g * s.rho_g * v_g**2 / (shear_divisor * G_FT)  # Eq. 27
    if gas_alone:
        return shear_g * perimeter_g / area_g, s.rho_g * math.sin(s.theta)
    friction = (shear_l * perimeter_l + shear_g * perimeter_g) / area
    elevation = (s.rho_l * area_l + s.rho_g * area_g) * math.sin(s.theta) / area
    return friction, elevation


# --------------------------------------------------------------------------- #
# States
# --------------------------------------------------------------------------- #
def state_of(n_lv: float, n_gv: float, n_l: float, angle: float) -> FlowState:
    """A state with the three groups of the method, at an angle in degrees.

    The groups are those of the nomenclature of the paper (p. 550): a velocity times
    (ρ_L / (g σ))^¼, and μ_L (g / (ρ_L σ³))^¼, which is printed there without its g.
    """
    rho_l, sigma = 800.0, 0.030
    velocity = (G * sigma / rho_l) ** 0.25
    return FlowState(
        vsl=n_lv * velocity,
        vsg=n_gv * velocity,
        rho_l=rho_l,
        rho_g=25.0,
        mu_l=n_l / (G / (rho_l * sigma**3)) ** 0.25,
        mu_g=1.5e-5,
        sigma=sigma,
        diameter=0.0381,
        roughness=4.572e-5,
        pressure=3.0e6,
        inclination=math.radians(angle),
    )


def with_n_l(state: FlowState, n_l: float) -> FlowState:
    """The state with the liquid viscosity number of rodlift at a value."""
    return replace(state, mu_l=state.mu_l * n_l / to_field(state).n_l)


def liquid_of_the_paper(viscosity: float, density: float, surface_tension: float) -> FlowState:
    """A liquid in cp, lbm/ft³ and dyn/cm, with air in the pipe of 1.5 in. of the tests."""
    return FlowState(
        vsl=0.3,
        vsg=1.5,
        rho_l=density * u.LBM_PER_FT3,
        rho_g=4.0,
        mu_l=viscosity * u.CP,
        mu_g=1.8e-5,
        sigma=surface_tension * 1.0e-3,
        diameter=1.5 * u.INCH,
        roughness=4.572e-5,
        pressure=3.5e5,
        inclination=math.radians(90.0),
    )


def pattern_at(
    state: FlowState, *, n_lv: float | None = None, n_gv: float | None = None
) -> FlowRegime:
    """The flow pattern of rodlift with the liquid or the gas velocity number set to a value."""
    s = to_field(state)
    vsl = state.vsl if n_lv is None else state.vsl * n_lv / s.n_lv
    vsg = state.vsg if n_gv is None else state.vsg * n_gv / s.n_gv
    return mb.mukherjee_brill(replace(state, vsl=vsl, vsg=vsg)).regime


def _log_uniform(lo: float, hi: float) -> st.SearchStrategy[float]:
    return st.floats(math.log(lo), math.log(hi)).map(math.exp)


STATES = st.builds(
    FlowState,
    vsl=_log_uniform(0.003, 5.0),
    vsg=_log_uniform(0.01, 40.0),
    rho_l=st.floats(600.0, 1100.0),
    rho_g=st.floats(2.0, 150.0),
    mu_l=_log_uniform(2.0e-4, 0.05),
    mu_g=st.floats(1.0e-5, 3.0e-5),
    sigma=st.floats(0.005, 0.07),
    diameter=st.floats(0.03, 0.2),
    roughness=st.sampled_from([0.0, 1.5e-5, 4.572e-5]),
    pressure=_log_uniform(5.0e5, 3.0e7),
    inclination=st.sampled_from([90.0, 60.0, 20.0, 0.0, -5.0, -30.0, -31.0, -60.0, -90.0]).map(
        math.radians
    ),
)


def quietly(state: FlowState) -> GradientResult:
    """The result of rodlift without its report of a viscous liquid, which has tests below."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", CorrelationRangeWarning)
        return mb.mukherjee_brill(state)


def computed(state: FlowState) -> GradientResult:
    """The result of rodlift, or no example where the method has no answer."""
    try:
        return quietly(state)
    except CorrelationDomainError:
        reject()


# --------------------------------------------------------------------------- #
# Table 1 and Eq. 10
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("table", "printed"),
    [
        (mb._C_UPHILL, UPHILL_AND_HORIZONTAL),
        (mb._C_DOWN_STRATIFIED, DOWNHILL_STRATIFIED),
        (mb._C_DOWN_OTHER, DOWNHILL_OTHER),
    ],
    ids=["uphill and horizontal", "downhill stratified", "downhill other"],
)
def test_holdup_coefficients_are_those_of_table_1(
    table: tuple[float, ...], printed: tuple[float, ...]
) -> None:
    assert table == printed


@settings(max_examples=300, deadline=None)
@given(state=STATES)
def test_the_holdup_is_eq_10_with_the_set_of_the_flow(state: FlowState) -> None:
    """Uphill and level one set; downhill one for stratified flow and one for the rest."""
    result = computed(state)
    s = to_field(state)
    assert result.holdup == pytest.approx(holdup(s, result.regime), rel=1e-12)


def test_level_flow_has_the_holdup_of_uphill_flow_and_the_patterns_of_downhill_flow() -> None:
    """Table 1 says "Uphill and Horizontal Flow"; the chart says "downhill & horizontal"."""
    level = state_of(1.0, 0.5, 0.01, 0.0)
    result = mb.mukherjee_brill(level)
    assert result.regime is FlowRegime.STRATIFIED  # there is no stratified flow uphill
    assert mb.mukherjee_brill(replace(level, inclination=1.0e-9)).regime is FlowRegime.SLUG
    s = to_field(level)
    assert result.holdup == pytest.approx(holdup_equation(s, UPHILL_AND_HORIZONTAL), rel=1e-12)
    assert result.holdup != pytest.approx(holdup_equation(s, DOWNHILL_STRATIFIED), rel=0.5)


@pytest.mark.parametrize("angle", [90.0, 45.0, 0.0])
def test_uphill_and_level_the_holdup_is_not_below_the_no_slip_holdup(angle: float) -> None:
    """The one limit of the program (Brill & Beggs 1991, p. A-18i), where Eq. 10 is below it."""
    state = state_of(100.0, 1.0, 0.01, angle)
    s = to_field(state)
    assert holdup_equation(s, UPHILL_AND_HORIZONTAL) < 0.93 < 0.99 < s.lam
    assert mb.mukherjee_brill(state).holdup == pytest.approx(s.lam, rel=1e-12)


@pytest.mark.parametrize("angle", [-1.0, -45.0, -90.0])
def test_downhill_the_holdup_of_eq_10_has_no_lower_limit(angle: float) -> None:
    """The program asks for an angle of zero or more: a descent keeps a holdup below it."""
    state = state_of(100.0, 1.0, 0.01, angle)
    s = to_field(state)
    equation = holdup_equation(s, DOWNHILL_OTHER)
    assert equation < 0.93 < 0.99 < s.lam
    assert mb.mukherjee_brill(state).holdup == pytest.approx(equation, rel=1e-12)


# --------------------------------------------------------------------------- #
# A viscous liquid: where Eq. 10 ends
# --------------------------------------------------------------------------- #
def test_the_liquids_of_the_paper_and_the_liquid_that_is_reported() -> None:
    """The lube oil at 60 °F has N_L = 0.117 and the kerosene 0.0102 (p. 549).

    The paper gives the properties of its liquids at that one temperature, and its tests
    ran from 18 to 132 °F: the largest N_L of its data is not in it. rodlift reports a
    liquid with a larger N_L than the lube oil at 60 °F, and none up to it: the lube oil
    itself has the number of the method to the last bit.
    """
    lube_oil = liquid_of_the_paper(*LUBE_OIL)
    assert to_field(lube_oil).n_l == mb._N_L_LUBE_OIL
    assert f"{mb._N_L_LUBE_OIL:.4f}" == "0.1175"
    assert to_field(liquid_of_the_paper(*KEROSENE)).n_l == pytest.approx(0.0102, abs=0.00005)
    mb.mukherjee_brill(lube_oil)  # says nothing
    mb.mukherjee_brill(replace(lube_oil, mu_l=0.999 * lube_oil.mu_l))  # nor a thinner one
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        mb.mukherjee_brill(replace(lube_oil, mu_l=1.001 * lube_oil.mu_l))
    assert [w.category for w in record] == [CorrelationRangeWarning]
    assert [w.filename for w in record] == [__file__]
    assert str(record[0].message) == (
        "Mukherjee & Brill: liquid viscosity number N_L = 0.118 is above 0.117, that of the "
        "lube oil of the paper's tests at 60 °F. The holdup of the method rises with N_L "
        "whatever the gas rate, and its equation has no holdup from an N_L of 0.15 to 0.40, "
        "by the inclination and the flow pattern"
    )


@pytest.mark.parametrize(
    ("coefficients", "angle", "n_l"),
    [
        (UPHILL_AND_HORIZONTAL, 90.0, 0.397),
        (UPHILL_AND_HORIZONTAL, 33.0, 0.384),
        (UPHILL_AND_HORIZONTAL, 0.0, 0.403),
        (DOWNHILL_STRATIFIED, -0.001, 0.154),
        (DOWNHILL_STRATIFIED, -35.0, 0.220),
        (DOWNHILL_STRATIFIED, -90.0, 0.187),
        (DOWNHILL_OTHER, -0.001, 0.182),
        (DOWNHILL_OTHER, -46.0, 0.227),
        (DOWNHILL_OTHER, -90.0, 0.221),
    ],
)
def test_the_viscosity_number_at_which_eq_10_gives_a_full_pipe(
    coefficients: tuple[float, ...], angle: float, n_l: float
) -> None:
    """The zero of the bracket of Eq. 10 for each set of Table 1: the numbers of the pages."""
    assert full_pipe(math.radians(angle), coefficients) == pytest.approx(n_l, abs=0.0005)


@pytest.mark.parametrize(
    ("coefficients", "steepest", "lowest", "highest"),
    [
        (UPHILL_AND_HORIZONTAL, 90.0, (0.384, 33.0), (0.403, 0.0)),
        (DOWNHILL_STRATIFIED, -90.0, (0.154, 0.0), (0.220, -35.0)),
        (DOWNHILL_OTHER, -90.0, (0.182, 0.0), (0.227, -46.0)),
    ],
    ids=["uphill and horizontal", "downhill stratified", "downhill other"],
)
def test_that_viscosity_number_over_the_inclinations_of_a_set(
    coefficients: tuple[float, ...],
    steepest: float,
    lowest: tuple[float, float],
    highest: tuple[float, float],
) -> None:
    """Every inclination has one, between 0.15 and 0.40: the two numbers of the report.

    The two sets of downhill flow are asked from 0.001° below the horizontal: a level pipe
    has the set of uphill flow.
    """
    level = 0.0 if steepest > 0.0 else -0.001
    angles = [level + (steepest - level) * step / 9000 for step in range(9001)]
    numbers = [full_pipe(math.radians(angle), coefficients) for angle in angles]
    for (n_l, angle), found in ((lowest, min(numbers)), (highest, max(numbers))):
        assert found == pytest.approx(n_l, abs=0.0005)
        assert angles[numbers.index(found)] == pytest.approx(angle, abs=0.5)
    assert 0.15 < min(numbers) < max(numbers) < 0.405
    assert "from an N_L of 0.15 to 0.40, by the inclination" in mb._VISCOUS


@pytest.mark.parametrize(
    ("angle", "n_lv", "n_gv", "pattern", "coefficients"),
    [
        (90.0, 10.0, 0.1, FlowRegime.BUBBLE, UPHILL_AND_HORIZONTAL),
        (90.0, 1.0, 2.0, FlowRegime.SLUG, UPHILL_AND_HORIZONTAL),
        (90.0, 1.0, 40.0, FlowRegime.ANNULAR, UPHILL_AND_HORIZONTAL),
        (33.0, 1.0, 2.0, FlowRegime.SLUG, UPHILL_AND_HORIZONTAL),
        (0.0, 0.05, 1.0, FlowRegime.STRATIFIED, UPHILL_AND_HORIZONTAL),
        (0.0, 3.0, 0.1, FlowRegime.BUBBLE, UPHILL_AND_HORIZONTAL),
        (0.0, 3.0, 3.0, FlowRegime.SLUG, UPHILL_AND_HORIZONTAL),
        (0.0, 1.0, 40.0, FlowRegime.ANNULAR, UPHILL_AND_HORIZONTAL),
        (-5.0, 0.05, 1.0, FlowRegime.STRATIFIED, DOWNHILL_STRATIFIED),
        (-35.0, 2.0, 3.0, FlowRegime.STRATIFIED, DOWNHILL_STRATIFIED),
        (-90.0, 0.2, 1.0, FlowRegime.STRATIFIED, DOWNHILL_STRATIFIED),
        (-5.0, 5.0, 0.1, FlowRegime.BUBBLE, DOWNHILL_OTHER),
        (-5.0, 5.0, 3.0, FlowRegime.SLUG, DOWNHILL_OTHER),
        (-46.0, 1.0, 40.0, FlowRegime.ANNULAR, DOWNHILL_OTHER),
        (-90.0, 10.0, 0.05, FlowRegime.BUBBLE, DOWNHILL_OTHER),
        (-90.0, 1.0, 3.0, FlowRegime.SLUG, DOWNHILL_OTHER),
    ],
)
def test_the_method_has_no_holdup_from_the_zero_of_the_bracket_of_eq_10(
    angle: float, n_lv: float, n_gv: float, pattern: FlowRegime, coefficients: tuple[float, ...]
) -> None:
    """Just below it a pipe all but full of liquid, with the report; from it, no value.

    In every flow pattern, with the set of Table 1 of the flow: a level pipe has that of
    uphill flow in stratified flow too.
    """
    limit = full_pipe(math.radians(angle), coefficients)
    state = state_of(n_lv, n_gv, 0.05, angle)
    below = with_n_l(state, limit * (1.0 - 1.0e-6))
    s = to_field(below)
    assert flow_pattern(s) is pattern
    assert table_1(s, pattern) is coefficients
    with pytest.warns(CorrelationRangeWarning, match=r"is above 0\.117, that of the lube oil"):
        result = mb.mukherjee_brill(below)
    assert result.regime is pattern
    assert result.holdup == pytest.approx(holdup(s, pattern), rel=1e-12)
    assert 0.9999 < result.holdup < 1.0

    beyond = with_n_l(state, limit * (1.0 + 1.0e-6))
    assert flow_pattern(to_field(beyond)) is pattern
    with pytest.raises(CorrelationDomainError) as refused:
        mb.mukherjee_brill(beyond)
    assert str(refused.value) == (
        "Mukherjee-Brill holdup equation has no holdup at a liquid viscosity number N_L of "
        f"{to_field(beyond).n_l:.3g}: from an N_L of {limit:.3g}, at this inclination and in "
        "this flow pattern, its exponent is not negative and the pipe is full of liquid "
        "whatever the gas rate"
    )


@pytest.mark.parametrize("angle", [90.0, 45.0, 0.0, -10.0, -30.0, -90.0])
def test_across_the_zero_of_the_bracket_a_flow_has_a_holdup_below_1_or_no_value(
    angle: float,
) -> None:
    """The liquid viscosities next to the zero, one floating-point number after another.

    Where the bracket is 0.0 the equation gives exp(0), a holdup of exactly 1, and the
    method has no value there either: "not negative". In this flow ``N_gv^C5 / N_Lv^C6``
    is above 3, so that the smallest bracket below zero still leaves the holdup a few of
    the last digits below 1, and a holdup of 1 could only come from a bracket of exactly
    zero. Which of the flows has a viscosity with such a bracket depends on the rounding:
    where the test was written (macOS on arm64) those at 45°, -10°, -30° and -90° have one
    among these viscosities, and those at 90° and 0° have none.
    """
    coefficients = UPHILL_AND_HORIZONTAL if angle >= 0.0 else DOWNHILL_OTHER
    limit = full_pipe(math.radians(angle), coefficients)
    state = with_n_l(state_of(1.0, 40.0, 0.05, angle), limit)
    s = to_field(state)
    assert flow_pattern(s) is FlowRegime.ANNULAR
    assert s.n_gv ** coefficients[4] / s.n_lv ** coefficients[5] > 3.0
    viscosity = state.mu_l
    for _ in range(64):
        viscosity = math.nextafter(viscosity, 0.0)
    refused: list[bool] = []
    for _ in range(129):
        try:
            result = quietly(replace(state, mu_l=viscosity))
        except CorrelationDomainError:
            refused.append(True)
        else:
            assert result.holdup < 1.0
            refused.append(False)
        viscosity = math.nextafter(viscosity, math.inf)
    assert refused == sorted(refused)  # a holdup below 1, then no value
    assert refused[0] is False
    assert refused[-1] is True


@pytest.mark.parametrize(("n_lv", "n_gv"), [(1.0, 2.0), (1.0, 40.0), (0.3, 8.0)])
@pytest.mark.parametrize("angle", [90.0, 33.0, 0.0])
def test_the_holdup_rises_with_the_viscosity_number_to_a_full_pipe(
    angle: float, n_lv: float, n_gv: float
) -> None:
    """Eq. 10 against N_L at one gas and one liquid rate, from the kerosene to its end.

    Uphill and level one set of Table 1 serves every flow pattern, so the holdup rises
    without a step where the pattern changes. It is that of the equation all the way: in
    these flows it is above the no-slip holdup from the start.
    """
    limit = full_pipe(math.radians(angle), UPHILL_AND_HORIZONTAL)
    shares = (0.025, 0.1, 0.2, 0.29, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.99, 0.999999)
    found = []
    for share in shares:
        state = with_n_l(state_of(n_lv, n_gv, 0.05, angle), share * limit)
        result = quietly(state)
        assert result.holdup == pytest.approx(holdup(to_field(state), result.regime), rel=1e-12)
        found.append(result.holdup)
    assert found == sorted(found)
    assert len(set(found)) == len(found)
    assert found[0] < 0.9 * found[-1]
    assert 0.9999 < found[-1] < 1.0


@pytest.mark.stored_output
def test_the_viscous_oil_of_the_scope_page() -> None:
    """*Scope*: liquid at 0.1 m/s and gas at 2 m/s up a tubing of 62 mm, against N_L.

    An oil of 900 kg/m³ with 30 mN/m, for which an N_L of 0.117 is 26 mPa·s and one of
    0.397 is 89 mPa·s, and gas of 20 kg/m³: 5 % of what flows is liquid. With 2.2, 26, 45,
    67 and 87 mPa·s (an N_L of 0.01, 0.117, 0.20, 0.30 and 0.39) the holdup of the method
    is 0.23, 0.26, 0.34, 0.53 and 0.95 and its gradient 2.4, 2.8, 3.6, 4.9 and 8.5 kPa/m.
    The highest of the nine other methods for wells is that of ``beggs_brill`` at each of
    them, 3.1 to 3.2 kPa/m.
    """
    others: tuple[CorrelationName, ...] = (
        "hagedorn_brown", "hagedorn_brown_modified", "orkiszewski", "orkiszewski_modified",
        "duns_ros", "aziz_govier_fogarasi", "chierici", "hasan_kabir", "beggs_brill",
    )  # fmt: skip
    tubing = FlowState(
        vsl=0.1,
        vsg=2.0,
        rho_l=900.0,
        rho_g=20.0,
        mu_l=0.01,
        mu_g=1.2e-5,
        sigma=0.03,
        diameter=0.062,
        roughness=4.572e-5,
        pressure=2.0e6,
    )
    assert tubing.vsl / (tubing.vsl + tubing.vsg) == pytest.approx(0.05, abs=0.005)
    assert with_n_l(tubing, mb._N_L_LUBE_OIL).mu_l == pytest.approx(0.026, abs=0.0005)
    vertical = full_pipe(math.radians(90.0), UPHILL_AND_HORIZONTAL)
    assert with_n_l(tubing, vertical).mu_l == pytest.approx(0.089, abs=0.0005)
    expected = {  # N_L: mPa·s and its last digit, the holdup, Pa/m
        0.01: (2.2, 0.1, 0.233, 2390.0),
        0.117: (26.0, 1.0, 0.265, 2803.0),
        0.20: (45.0, 1.0, 0.337, 3574.0),
        0.30: (67.0, 1.0, 0.535, 4917.0),
        0.39: (87.0, 1.0, 0.948, 8463.0),
    }
    for n_l, (viscosity, digit, h_l, gradient) in expected.items():
        state = with_n_l(tubing, n_l)
        assert state.mu_l / 1.0e-3 == pytest.approx(viscosity, abs=0.5 * digit)
        result = quietly(state)
        assert result.holdup == pytest.approx(h_l, abs=0.0005)
        assert result.total == pytest.approx(gradient, abs=0.5)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", CorrelationRangeWarning)  # the ends of charts
            rest = {name: pressure_gradient(state, method=name).total for name in others}
        assert max(rest, key=lambda name: rest[name]) == "beggs_brill"
        assert 3140.0 < rest["beggs_brill"] < 3220.0


def test_stratified_flow_needs_a_layer_of_gas() -> None:
    """Eq. 10 is below 1 where it has a holdup; one that rounds to 1 has no gas velocity."""
    s = to_field(state_of(0.5, 2.0, 0.01, -30.0))
    with pytest.raises(CorrelationDomainError, match="no gas layer at a holdup of 1"):
        mb._stratified(s, 1.0)


VISCOUS_WELL = Pipe.vertical_well(1500.0, 0.062)
IN_THE_REPORT = r"N_L = (0\.\d+) to (0\.\d+) is above 0\.117, that of the lube oil"


def test_a_traverse_reports_a_viscous_oil_once_with_the_range_of_its_viscosity_number() -> None:
    """An oil of 26 °API that cools to 305 K on its way up: the states of a well, one report."""
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        result = pressure_traverse(
            VISCOUS_WELL,
            BlackOil(api=26.0, gas_sg=0.75, gor=50.0, water_cut=0.0),
            liquid_rate=40.0 / 86400.0,
            pressure=1.0e6,
            start="outlet",
            inlet_temperature=340.0,
            outlet_temperature=305.0,
            method="mukherjee_brill",
        )
    assert result.status == "ok"
    assert [w.category for w in record] == [CorrelationRangeWarning]
    assert [w.filename for w in record] == [__file__]
    found = re.search(IN_THE_REPORT, str(record[0].message))
    assert found is not None
    lowest, highest = (float(number) for number in found.groups())
    vertical = full_pipe(math.radians(90.0), UPHILL_AND_HORIZONTAL)
    assert mb._N_L_LUBE_OIL < lowest < highest < vertical


def test_a_traverse_stops_where_the_oil_is_too_viscous_for_eq_10() -> None:
    """An oil of 22 °API that cools to 300 K: the well is computed up to where N_L is 0.397."""
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        result = pressure_traverse(
            VISCOUS_WELL,
            BlackOil(api=22.0, gas_sg=0.75, gor=50.0, water_cut=0.0),
            liquid_rate=40.0 / 86400.0,
            pressure=12.0e6,
            start="inlet",
            inlet_temperature=345.0,
            outlet_temperature=300.0,
            method="mukherjee_brill",
        )
    assert result.status == "out_of_correlation_domain"
    assert not result.complete
    assert 0.0 < abs(float(result.distance[-1] - result.distance[0])) < 1500.0
    assert [w.category for w in record] == [CorrelationRangeWarning, RodliftWarning]
    assert [w.filename for w in record] == [__file__, __file__]
    found = re.search(IN_THE_REPORT, str(record[0].message))
    assert found is not None
    assert found.group(2) == "0.397"
    stopped = (
        r"traverse stopped \d+(\.\d+)? m from its start: Mukherjee-Brill holdup equation has "
        r"no holdup at a liquid viscosity number N_L of 0\.397: from an N_L of 0\.397, "
    )
    assert re.match(stopped, str(record[1].message))


@settings(max_examples=500, deadline=None)
@given(state=STATES)
def test_a_liquid_is_refused_or_reported_by_its_viscosity_number_alone(state: FlowState) -> None:
    """No value from the zero of the bracket of Eq. 10; below it, the report above 0.117.

    The set of Table 1 is that of the flow pattern of the chart, which every state has.
    The states go to an N_L of 0.95, so on both sides of every zero.
    """
    s = to_field(state)
    limit = full_pipe(s.theta, table_1(s, flow_pattern(s)))
    assume(abs(s.n_l / limit - 1.0) > 1.0e-9)
    assume(abs(s.n_l / mb._N_L_LUBE_OIL - 1.0) > 1.0e-9)
    refused = ""
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        try:
            mb.mukherjee_brill(state)
        except CorrelationDomainError as error:
            refused = str(error)
    said = [str(w.message) for w in record]
    if s.n_l > limit:
        assert "holdup equation has no holdup" in refused
        assert said == []
    else:
        assert "holdup equation has no holdup" not in refused
        assert said == ([mb._VISCOUS.format(s.n_l)] if s.n_l > mb._N_L_LUBE_OIL else [])
        assert [w.filename for w in record] == [__file__] * len(said)


# --------------------------------------------------------------------------- #
# Eqs. 6 to 9 and the flow chart
# --------------------------------------------------------------------------- #
@settings(max_examples=500, deadline=None)
@given(state=STATES)
def test_the_flow_pattern_is_that_of_the_chart(state: FlowState) -> None:
    result = computed(state)
    assert result.regime is flow_pattern(to_field(state))


@pytest.mark.parametrize("angle", [90.0, 30.0, 0.0, -30.0, -45.0, -90.0])
@pytest.mark.parametrize(("n_lv", "n_l"), [(0.3, 0.004), (4.0, 0.06), (30.0, 0.11)])
def test_slug_and_annular_mist_flow_meet_at_eq_7(angle: float, n_lv: float, n_l: float) -> None:
    """The same at every angle, and sooner with a more viscous liquid."""
    state = state_of(n_lv, 1.0, n_l, angle)
    limit = slug_annular(to_field(state))
    assert pattern_at(state, n_gv=limit * (1.0 + BESIDE)) is FlowRegime.ANNULAR
    assert pattern_at(state, n_gv=limit * (1.0 - BESIDE)) is not FlowRegime.ANNULAR


@pytest.mark.parametrize("angle", [90.0, 45.0, 10.0])
@pytest.mark.parametrize(("n_gv", "n_l"), [(0.2, 0.004), (2.0, 0.06), (8.0, 0.11)])
def test_bubble_and_slug_flow_meet_at_eq_6_uphill(angle: float, n_gv: float, n_l: float) -> None:
    state = state_of(1.0, n_gv, n_l, angle)
    limit = bubble_slug_uphill(to_field(state))
    assert pattern_at(state, n_lv=limit * (1.0 + BESIDE)) is FlowRegime.BUBBLE
    assert pattern_at(state, n_lv=limit * (1.0 - BESIDE)) is FlowRegime.SLUG


@pytest.mark.parametrize(
    ("angle", "n_lv", "n_l"),
    [
        (-90.0, 12.0, 0.004),
        (-90.0, 30.0, 0.06),
        (-45.0, 25.0, 0.004),
        (-45.0, 40.0, 0.11),
        (-10.0, 25.0, 0.004),
        (-10.0, 40.0, 0.06),
        (0.0, 3.0, 0.004),
        (0.0, 20.0, 0.11),
    ],
)
def test_bubble_and_slug_flow_meet_at_eq_8_downhill(angle: float, n_lv: float, n_l: float) -> None:
    state = state_of(n_lv, 1.0, n_l, angle)
    limit = bubble_slug_downhill(to_field(state))
    assert pattern_at(state, n_gv=limit * (1.0 + BESIDE)) is FlowRegime.SLUG
    assert pattern_at(state, n_gv=limit * (1.0 - BESIDE)) is FlowRegime.BUBBLE


@pytest.mark.parametrize("n_lv", [0.5, 5.0, 50.0])
def test_in_level_flow_the_transition_of_eq_8_is_one_gas_velocity_number(n_lv: float) -> None:
    """ "In horizontal flow this transition becomes a function of viscosity only" (p. 551)."""
    s = to_field(state_of(n_lv, 1.0, 0.02, 0.0))
    assert bubble_slug_downhill(s) == pytest.approx(10.0 ** (0.431 - 3.003 * s.n_l), rel=1e-12)


@pytest.mark.parametrize(
    ("angle", "n_gv", "n_l", "above"),
    [
        (0.0, 0.2, 0.004, FlowRegime.BUBBLE),
        (0.0, 12.0, 0.06, FlowRegime.SLUG),
        (-10.0, 0.5, 0.004, FlowRegime.BUBBLE),
        (-10.0, 30.0, 0.004, FlowRegime.SLUG),
        (-30.0, 0.3, 0.06, FlowRegime.BUBBLE),
        (-30.0, 20.0, 0.004, FlowRegime.SLUG),
        (-45.0, 25.0, 0.004, FlowRegime.SLUG),
        (-45.0, 25.0, 0.06, FlowRegime.SLUG),
        (-90.0, 8.0, 0.004, FlowRegime.SLUG),
        (-90.0, 30.0, 0.004, FlowRegime.SLUG),
    ],
)
def test_stratified_flow_ends_at_eq_9(
    angle: float, n_gv: float, n_l: float, above: FlowRegime
) -> None:
    state = state_of(1.0, n_gv, n_l, angle)
    limit = stratified_boundary(to_field(state))
    assert pattern_at(state, n_lv=limit * (1.0 + BESIDE)) is above
    assert pattern_at(state, n_lv=limit * (1.0 - BESIDE)) is FlowRegime.STRATIFIED


def test_the_chart_asks_the_two_downhill_transitions_in_another_order_beyond_30_degrees() -> None:
    """Little gas and little liquid: stratified to 30° below the horizontal, bubble beyond."""
    assert mb.mukherjee_brill(state_of(1.0, 0.5, 0.01, -30.0)).regime is FlowRegime.STRATIFIED
    assert mb.mukherjee_brill(state_of(1.0, 0.5, 0.01, -30.1)).regime is FlowRegime.BUBBLE


def test_the_groups_are_those_of_the_nomenclature() -> None:
    """rodlift has them with the constants of oilfield units, rounded to four figures."""
    s = to_field(state_of(3.0, 7.0, 0.05, 90.0))
    assert s.n_lv == pytest.approx(3.0, rel=3e-4)
    assert s.n_gv == pytest.approx(7.0, rel=3e-4)
    assert s.n_l == pytest.approx(0.05, rel=3e-4)


# --------------------------------------------------------------------------- #
# Friction: Eqs. 3 and 4, Eq. 14, Table 2
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("relative_roughness", [0.0, 1.0e-5, 1.2e-4, 1.0e-3, 1.0e-2, 0.049])
@pytest.mark.parametrize("reynolds", [2101.0, 1.0e4, 3.15e5, 1.0e7, 1.0e8])
def test_the_friction_factor_is_that_of_eq_4(reynolds: float, relative_roughness: float) -> None:
    """The paper writes Colebrook's equation with 1.74 and 18.7: the same within 0.2 %."""
    factor = moody_friction_factor(reynolds, relative_roughness)
    assert factor == pytest.approx(colebrook(reynolds, relative_roughness), rel=2e-3)


@pytest.mark.parametrize(("holdup_ratio", "ratio"), TABLE_2)
def test_friction_factor_ratio_at_the_rows_of_table_2(holdup_ratio: float, ratio: float) -> None:
    """The table of rodlift has the logarithms of the holdup ratios to four figures."""
    value = interp1(math.log10(holdup_ratio), mb._LOG_HR, mb._F_R)
    assert float(value) == pytest.approx(ratio, abs=1e-4)


@pytest.mark.parametrize("holdup_ratio", [1.0e-6, 0.001, 0.005, 20.0, 1.0e4])
def test_friction_factor_ratio_beyond_table_2_is_that_of_its_ends(holdup_ratio: float) -> None:
    """1.00 at both: the node that rodlift adds at 0.001 keeps it from rising below 0.01."""
    assert len(mb._LOG_HR) == len(mb._F_R) == len(TABLE_2) + 1
    value = interp1(math.log10(holdup_ratio), mb._LOG_HR, mb._F_R)
    assert float(value) == pytest.approx(1.0, abs=1e-12)


@settings(max_examples=300, deadline=None)
@given(state=STATES)
def test_the_gradient_of_bubble_slug_and_annular_flow_in_the_units_of_the_paper(
    state: FlowState,
) -> None:
    """Eq. 14 with the density of the mixture, step 6 of annular flow with the no-slip one.

    The elevation has the density of the mixture in both (Eq. 1), and the acceleration is
    that of Eq. 1: the fraction ρ_m v_m v_sg / (g_c p) of the whole gradient.
    """
    result = computed(state)
    assume(result.regime is not FlowRegime.STRATIFIED)
    s = to_field(state)
    h_l = holdup(s, result.regime)
    mixture = s.rho_l * h_l + s.rho_g * (1.0 - h_l)  # lbm/ft³
    factor = moody_friction_factor(s.re_ns, s.ed)
    if result.regime is FlowRegime.ANNULAR:
        factor *= friction_factor_ratio(s.lam / h_l)
        friction = factor * s.rho_ns * s.vm**2 / (2.0 * G_FT * s.d)
    else:
        friction = factor * mixture * s.vm**2 / (2.0 * G_FT * s.d)
    elevation = mixture * math.sin(s.theta)
    # The table of annular flow has its logarithms to four figures; the rest is exact.
    within = 1e-4 if result.regime is FlowRegime.ANNULAR else 1e-12
    assert result.friction / PSI_PER_FT == pytest.approx(friction / 144.0, rel=within)
    assert result.elevation / PSI_PER_FT == pytest.approx(elevation / 144.0, rel=1e-12, abs=1e-15)
    kinetic = mixture * s.vm * s.vsg / (G_FT * 144.0 * s.p)
    assume(not result.critical_flow)
    total = (friction + elevation) / 144.0 / (1.0 - kinetic)
    # In a descent the two terms have opposite signs: the tolerance is on their sizes.
    size = (abs(friction) + abs(elevation)) / 144.0 / (1.0 - kinetic)
    assert result.total / PSI_PER_FT == pytest.approx(total, abs=within * size)


# --------------------------------------------------------------------------- #
# Stratified flow: Eqs. 17 to 27
# --------------------------------------------------------------------------- #
@settings(max_examples=300, deadline=None)
@given(
    n_lv=_log_uniform(0.05, 15.0),
    n_gv=_log_uniform(0.05, 40.0),
    n_l=_log_uniform(0.003, 0.1),
    angle=st.sampled_from([0.0, -2.0, -10.0, -30.0, -45.0, -70.0, -90.0]),
)
def test_stratified_flow_is_the_sum_of_the_two_momentum_balances(
    n_lv: float, n_gv: float, n_l: float, angle: float
) -> None:
    """Eq. 17, with the geometry of Eqs. 18 to 25 and the wall shear of Eqs. 26 and 27.

    The paper has no acceleration in stratified flow (Eq. 1). Its own choice for the pipe
    of its tests is Eq. 15, the balance of the gas alone, which rodlift does not have.
    """
    state = state_of(n_lv, n_gv, n_l, angle)
    result = computed(state)
    assume(result.regime is FlowRegime.STRATIFIED)
    friction, elevation = stratified_flow(to_field(state), result.holdup)
    assert result.friction / PSI_PER_FT == pytest.approx(friction / 144.0, rel=1e-9)
    assert result.elevation / PSI_PER_FT == pytest.approx(elevation / 144.0, rel=1e-9, abs=1e-15)
    assert result.acceleration == 0.0


def test_the_wall_shear_of_stratified_flow_is_as_printed() -> None:
    """Eqs. 26 and 27 print f ρ v² / (2 g_c) "where f_L and f_g are Moody friction factors".

    With the Moody factor of Eq. 3 (64 / N_Re), the shear at the wall of a pipe is
    f ρ v² / (8 g_c): that is Eq. 2. A pipe with next to no liquid in it therefore has four
    times the friction of its gas, and rodlift has the equations as the paper and Brill &
    Mukherjee (1999, Eqs. 4.152 and 4.153) print them.
    """
    gas = to_field(replace(state_of(1.0, 20.0, 0.01, 0.0), roughness=0.0))
    s = replace(gas, vsl=1.0e-20)  # ft/s: a film that does not move
    gradient = mb._stratified(s, 1.0e-12)
    reynolds = REYNOLDS * s.d * s.vsg * s.rho_g / s.mu_g
    single_phase = moody_friction_factor(reynolds, 0.0) * s.rho_g * s.vsg**2 / (2.0 * G_FT * s.d)
    assert gradient.friction == pytest.approx(4.0 * single_phase / 144.0, rel=1e-3)


# A pipe of 100 mm, 30° below the horizontal: the example of *Modelling choices*.
STEEP_DESCENT = FlowState(
    vsl=0.4,
    vsg=2.0,
    rho_l=850.0,
    rho_g=20.0,
    mu_l=2.0e-3,
    mu_g=1.5e-5,
    sigma=0.03,
    diameter=0.1,
    roughness=4.572e-5,
    pressure=2.0e6,
    inclination=math.radians(-30.0),
)


def test_three_readings_of_stratified_flow_in_a_steep_descent() -> None:
    """The example of *Modelling choices* in ``docs/verification.md``.

    A pipe of 100 mm, 30° below the horizontal, with liquid at 0.4 m/s and gas at 2 m/s.
    The holdup is 0.14, so the liquid layer runs at 2.8 m/s. As rodlift has the model, the
    pressure falls by 291 Pa/m along the flow: the friction of that layer at the wall is
    more than its weight gives back. With the wall shear of single-phase flow in the same
    sum the pressure rises by 442 Pa/m, and with the balance of the gas, without the shear
    between the layers, by 66 Pa/m.
    """
    state = STEEP_DESCENT
    result = mb.mukherjee_brill(state)
    assert result.regime is FlowRegime.STRATIFIED
    assert result.holdup == pytest.approx(0.1445, abs=0.00005)
    assert state.vsl / result.holdup == pytest.approx(2.77, abs=0.005)
    assert result.friction == pytest.approx(976.9, abs=0.05)
    assert result.elevation == pytest.approx(-686.2, abs=0.05)
    assert result.total == pytest.approx(290.7, abs=0.05)
    s = to_field(state)
    single_phase_shear = stratified_flow(s, result.holdup, shear_divisor=8.0)
    assert sum(single_phase_shear) * PA_PER_M == pytest.approx(-442.0, abs=0.05)
    gas_alone = stratified_flow(s, result.holdup, gas_alone=True)
    assert sum(gas_alone) * PA_PER_M == pytest.approx(-65.6, abs=0.05)


def test_with_little_liquid_the_layer_of_the_sum_is_faster_than_it_can_be() -> None:
    """Stratified flow as rodlift has it, where the holdup of Eq. 10 is very small.

    The numbers of *Scope* and of *Modelling choices*. In the sum of the two balances
    the liquid runs at its superficial velocity over the holdup. In the pipe above, with
    liquid at 0.02 m/s and gas at 5 m/s, the holdup of Eq. 10 is 0.00008: the layer is at
    250 m/s, and the pressure falls by 0.68 MPa in a metre. With liquid at 0.05 m/s and gas
    at 3 m/s it is at 15 m/s, and the pressure falls by 9 kPa in a metre. Neither is
    physical, and rodlift issues no warning (one would be an error in this test). The
    balance of the gas, without the shear between the layers, gives a fall of 70 Pa/m
    in the first flow and a rise of 39 Pa/m in the second.
    """
    little = replace(STEEP_DESCENT, vsl=0.02, vsg=5.0)
    result = mb.mukherjee_brill(little)
    assert result.regime is FlowRegime.STRATIFIED
    assert result.holdup == pytest.approx(7.90e-5, rel=2e-3)
    assert little.vsl / result.holdup == pytest.approx(253.0, rel=2e-3)
    assert result.total == pytest.approx(6.81e5, rel=2e-3)
    gas_alone = stratified_flow(to_field(little), result.holdup, gas_alone=True)
    assert sum(gas_alone) * PA_PER_M == pytest.approx(69.6, abs=0.1)

    less_so = replace(STEEP_DESCENT, vsl=0.05, vsg=3.0)
    result = mb.mukherjee_brill(less_so)
    assert result.regime is FlowRegime.STRATIFIED
    assert result.holdup == pytest.approx(0.003315, rel=2e-3)
    assert less_so.vsl / result.holdup == pytest.approx(15.08, rel=2e-3)
    assert result.total == pytest.approx(9042.0, rel=2e-3)
    gas_alone = stratified_flow(to_field(less_so), result.holdup, gas_alone=True)
    assert sum(gas_alone) * PA_PER_M == pytest.approx(-39.1, abs=0.1)


def test_the_steep_descent_of_the_scope_page(monkeypatch: pytest.MonkeyPatch) -> None:
    """*Scope*: a line of 100 mm that falls 1,500 m at 30° ends at 3.5, 2.5 and 0.3 MPa.

    It carries 300 m³/d of liquid with 30 % of water and 80 m³/m³ of gas, from 2 MPa and
    320 K at its inlet to 300 K at its end. With ``mukherjee_brill`` the flow is stratified
    from the inlet to 2,630 m of the 3,000, and the pressure at the end is that of the
    model of stratified flow: 4.1 MPa with the wall shear of single-phase flow in the same
    sum, and 2.2 MPa with the balance of the gas, without the shear between the layers.
    """
    fluid = BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3)
    pipe = Pipe.straight(3000.0, math.radians(-30.0), 0.1)

    def end_pressure(method: CorrelationName) -> float:
        result = pressure_traverse(
            pipe,
            fluid,
            liquid_rate=300.0 / 86400.0,
            pressure=2.0e6,
            start="inlet",
            inlet_temperature=320.0,
            outlet_temperature=300.0,
            method=method,
        )
        assert result.status == "ok"
        if method == "mukherjee_brill":
            layered = [regime is FlowRegime.STRATIFIED for regime in result.regime]
            assert layered[0]  # one pattern for each segment, between two nodes
            assert float(result.distance[1:][layered][-1]) > 2600.0
        return result.end_pressure / 1.0e6

    def reading(*, gas_alone: bool = False, shear_divisor: float = 2.0) -> object:
        def stratified(s: FieldState, h_l: float) -> FieldGradient:
            friction, elevation = stratified_flow(
                s, h_l, gas_alone=gas_alone, shear_divisor=shear_divisor
            )
            return FieldGradient(
                friction / 144.0, elevation / 144.0, 0.0, h_l, FlowRegime.STRATIFIED
            )

        return stratified

    assert end_pressure("beggs_brill") == pytest.approx(3.51, abs=0.01)
    assert end_pressure("beggs_brill_palmer") == pytest.approx(2.52, abs=0.01)
    assert end_pressure("mukherjee_brill") == pytest.approx(0.34, abs=0.01)
    monkeypatch.setattr(mb, "_stratified", reading())
    assert end_pressure("mukherjee_brill") == pytest.approx(0.34, abs=0.01)
    monkeypatch.setattr(mb, "_stratified", reading(shear_divisor=8.0))
    assert end_pressure("mukherjee_brill") == pytest.approx(4.08, abs=0.01)
    monkeypatch.setattr(mb, "_stratified", reading(gas_alone=True))
    assert end_pressure("mukherjee_brill") == pytest.approx(2.24, abs=0.01)


# --------------------------------------------------------------------------- #
# The worked example
# --------------------------------------------------------------------------- #
def test_example_4_8_step_by_step() -> None:
    """Brill & Mukherjee (1999), Example 4.8 (p. 46): the vertical well of Example 3.2.

    N_gv = 11.54, N_Lv = 11.87 and N_L = 0.0118. The slug/annular transition is at 350.8,
    so the flow is not annular mist; the exponent of Eq. 6 is 1.2648 and the transition
    at 18.40, so it is slug flow. The holdup is 0.560, the Reynolds number 3.15 × 10⁵ and
    the friction factor 0.0155 "for ε/d = 0.00012". The friction is 0.864 psf/ft and the
    elevation 29.249 psf/ft (with a liquid density rounded to 47.6 lbm/ft³), 0.209 psi/ft
    together. The example leaves the acceleration out.
    """
    s = to_field(EXAMPLE)
    assert s.n_gv == pytest.approx(11.54, abs=0.005)
    assert s.n_lv == pytest.approx(11.87, abs=0.005)
    assert s.n_l == pytest.approx(0.0118, abs=0.00005)
    assert slug_annular(s) == pytest.approx(350.8, abs=0.05)
    assert math.log10(bubble_slug_uphill(s)) == pytest.approx(1.2648, abs=0.0003)
    assert bubble_slug_uphill(s) == pytest.approx(18.40, abs=0.015)
    result = mb.mukherjee_brill(EXAMPLE)
    assert result.regime is FlowRegime.SLUG
    assert result.holdup == pytest.approx(0.560, abs=0.0005)
    assert s.re_ns == pytest.approx(3.15e5, rel=0.002)
    assert s.ed == pytest.approx(0.00012, rel=1e-12)
    assert moody_friction_factor(s.re_ns, s.ed) == pytest.approx(0.0155, abs=0.00005)
    assert 144.0 * result.friction / PSI_PER_FT == pytest.approx(0.864, abs=0.001)
    assert 144.0 * result.elevation / PSI_PER_FT == pytest.approx(29.249, abs=0.015)
    assert (result.friction + result.elevation) / PSI_PER_FT == pytest.approx(0.209, abs=0.0005)
