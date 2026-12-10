"""Behavioural tests for the Orkiszewski, Duns & Ros, Chierici and Aziz et al. methods."""

from __future__ import annotations

import dataclasses
import math
import warnings
from typing import Any

import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st

from rodlift.exceptions import CorrelationRangeWarning
from rodlift.flow import FlowRegime, FlowState, GradientResult, get_correlation
from rodlift.flow._field import G_FT, RE_FIELD, FieldState, to_field
from rodlift.flow.correlations import orkiszewski as ork

NAMES = ["orkiszewski", "duns_ros", "chierici", "aziz_govier_fogarasi"]


_BASE = FlowState(
    vsl=1.0,
    vsg=1.0,
    rho_l=850.0,
    rho_g=40.0,
    mu_l=3e-3,
    mu_g=1.5e-5,
    sigma=0.025,
    diameter=0.0762,
    roughness=4.6e-5,
    pressure=5e6,
)


def _state(vsl: float, vsg: float, **kw: Any) -> FlowState:
    return dataclasses.replace(_BASE, vsl=vsl, vsg=vsg, **kw)


def _run(name: str, state: FlowState) -> GradientResult:
    return get_correlation(name)(state)


def _said(name: str, state: FlowState) -> tuple[GradientResult, list[str]]:
    """The result of a method and the texts of the range warnings that it issued."""
    with warnings.catch_warnings(record=True) as said:
        warnings.simplefilter("always")
        result = _run(name, state)
    texts = [str(w.message) for w in said if issubclass(w.category, CorrelationRangeWarning)]
    return result, texts


ORKISZEWSKI_SAYS: tuple[str, ...] = (ork._BELOW_NO_SLIP, ork._BELOW_GAS, ork._ABOVE_LIQUID)
"""What Orkiszewski's slug flow says where its slug density leaves its bounds."""
SLOW_BUBBLE = frozenset(ork._SLOW_BUBBLE.values())
"""What the slug flow of Orkiszewski and of Chierici et al. says in a viscous liquid (#274)."""


def _said_of_the_slug_density(name: str, state: FlowState) -> tuple[GradientResult, list[str]]:
    """As :func:`_said`, without what is said of the rise of the bubble."""
    result, texts = _said(name, state)
    return result, [text for text in texts if text not in SLOW_BUBBLE]


@pytest.mark.parametrize("name", NAMES)
def test_low_gas_rate_is_bubble_flow(name: str) -> None:
    s = _state(1.0, 0.05)
    r = _run(name, s)
    assert r.regime == FlowRegime.BUBBLE
    assert s.no_slip_holdup <= r.holdup <= 1.0
    if name == "chierici":  # Eq. 2: acceleration in every pattern
        assert 0.0 < r.acceleration < 1e-3 * r.total
    else:
        assert r.acceleration == 0.0
    assert r.friction > 0.0
    assert r.elevation == pytest.approx(
        (r.holdup * s.rho_l + (1 - r.holdup) * s.rho_g) * 9.80665, rel=1e-12
    )


@pytest.mark.parametrize("name", NAMES)
def test_intermediate_gas_rate_is_slug_flow(name: str) -> None:
    s = _state(0.5, 1.0)
    r, said = _said(name, s)
    assert r.regime == FlowRegime.SLUG
    assert 0.0 < r.holdup < 1.0
    if name == "orkiszewski":
        # A negative distribution coefficient puts the slug density below the no-slip
        # density, at 4.9 ft/s, and the method says so.
        assert r.holdup < s.no_slip_holdup
        assert said == [ork._BELOW_NO_SLIP]
    else:
        assert r.holdup > s.no_slip_holdup
        assert said == []
    if name == "chierici":
        assert 0.0 < r.acceleration < 1e-2 * r.total
    else:
        assert r.acceleration == 0.0


@pytest.mark.parametrize("name", NAMES)
def test_high_gas_rate_is_mist_flow_without_slip(name: str) -> None:
    s = _state(0.02, 40.0)
    r = _run(name, s)
    assert r.regime == FlowRegime.ANNULAR
    assert r.holdup == pytest.approx(s.no_slip_holdup, rel=1e-12)
    assert r.acceleration > 0.0
    assert r.friction > 0.0


def _bisect_regime_change(name: str, lo: float, hi: float, vsl: float) -> float:
    """Gas velocity at which the reported regime changes between lo and hi."""
    r_lo = _run(name, _state(vsl, lo)).regime
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if _run(name, _state(vsl, mid)).regime == r_lo:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


@pytest.mark.parametrize("name", NAMES)
def test_gradient_continuous_across_transition_boundaries(name: str) -> None:
    """Slug -> transition and transition -> mist boundaries do not jump."""
    # Along this line Orkiszewski's slug density is below the no-slip density, and it says
    # so (tested below); here only the continuity is looked at.
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", "Orkiszewski: the slug density", CorrelationRangeWarning)
        _continuous_across_transition_boundaries(name)


def _continuous_across_transition_boundaries(name: str) -> None:
    vsl = 0.1
    grid = [0.5 * 1.02**k for k in range(320)]  # 0.5 ... ~280 m/s
    regimes = [_run(name, _state(vsl, v)).regime for v in grid]
    edges = [
        (grid[k], grid[k + 1])
        for k in range(len(grid) - 1)
        if regimes[k] != regimes[k + 1] and FlowRegime.TRANSITION in regimes[k : k + 2]
    ]
    assert len(edges) == 2
    for lo, hi in edges:
        v = _bisect_regime_change(name, lo, hi, vsl)
        below = _run(name, _state(vsl, v * (1 - 1e-9)))
        above = _run(name, _state(vsl, v * (1 + 1e-9)))
        assert below.regime != above.regime
        if name == "aziz_govier_fogarasi":
            # The authors' program adds the kinetic term in mist flow only.
            assert above.total - above.acceleration == pytest.approx(
                below.total - below.acceleration, rel=1e-5
            )
        else:
            assert above.total == pytest.approx(below.total, rel=1e-5)
        assert above.holdup == pytest.approx(below.holdup, abs=1e-5)


@pytest.mark.parametrize("name", NAMES)
def test_elevation_scales_with_inclination(name: str) -> None:
    s = _state(0.5, 2.0)
    vertical = _run(name, s)
    tilted = _run(name, dataclasses.replace(s, inclination=math.radians(60.0)))
    assert tilted.elevation == pytest.approx(vertical.elevation * math.sin(math.radians(60.0)))
    assert tilted.holdup == pytest.approx(vertical.holdup)


def test_chierici_bubble_flow_differs_from_orkiszewski_as_published() -> None:
    """Chierici et al. (1974): slip 24 cm/s (Orkiszewski 0.8 ft/s) and Eq. 2 acceleration."""
    s = _state(2.0, 0.1)
    a = _run("orkiszewski", s)
    b = _run("chierici", s)
    assert a.regime == b.regime == FlowRegime.BUBBLE
    assert b.holdup < a.holdup  # smaller slip: gas stays longer, so less liquid holdup
    assert b.acceleration > 0.0 == a.acceleration


def test_chierici_slug_holdup_from_bubble_rise_velocity() -> None:
    """H_L = 1 - v_sg/(v_m + v_b) implies 0 < v_b, i.e. H_L > no-slip holdup."""
    s = _state(1.0, 4.0)
    r = _run("chierici", s)
    assert r.regime == FlowRegime.SLUG
    vb = s.vsg / (1.0 - r.holdup) - s.vm
    # High liquid Reynolds number: v_b = 0.2 v_m + 0.35 sqrt(g d)  (Eq. 4.106 in
    # Brill & Mukherjee 1999, after Chierici et al.)
    assert vb == pytest.approx(0.2 * s.vm + 0.35 * math.sqrt(9.80665 * s.diameter), rel=0.02)


def test_duns_ros_small_diameter_number_has_no_bubble_flow() -> None:
    # N_d = 120.872 d[ft] sqrt(rho_l[lbm/ft3] / sigma[dyn/cm]) < 15.7
    s = _state(1.0, 0.05, diameter=0.0381, rho_l=750.0, sigma=0.07)
    assert _run("duns_ros", s).regime == FlowRegime.SLUG
    assert _run("duns_ros", dataclasses.replace(s, diameter=0.1)).regime == FlowRegime.BUBBLE


def test_orkiszewski_continuous_phase_changes_slug_gradient() -> None:
    oil = _state(0.5, 2.0, vso=0.4, vsw=0.1)
    water = _state(0.5, 2.0, vso=0.1, vsw=0.4)
    r_oil, said_oil = _said("orkiszewski", oil)
    r_water, said_water = _said("orkiszewski", water)
    assert r_oil.regime == r_water.regime == FlowRegime.SLUG
    assert r_oil.total != pytest.approx(r_water.total, rel=1e-3)
    assert set(said_oil + said_water) <= set(ORKISZEWSKI_SAYS)


def test_aziz_high_liquid_rate_has_no_transition_region() -> None:
    """For N_y >= 4 slug flow goes directly to mist at N_x = 26.5."""
    regimes = {_run("aziz_govier_fogarasi", _state(3.0, vsg)).regime for vsg in range(1, 60)}
    assert FlowRegime.TRANSITION not in regimes
    assert {FlowRegime.SLUG, FlowRegime.ANNULAR} <= regimes


# --------------------------------------------------------------------------- #
# Orkiszewski, modified (Brill & Mukherjee 1999, Eqs. 4.80-4.84)
# --------------------------------------------------------------------------- #
FT = 0.3048


def _slug_state(vm_fts: float, *, water: bool, rho_g: float = 40.0) -> FlowState:
    vm = vm_fts * FT
    vsl, vsg = 0.6 * vm, 0.4 * vm
    return _state(vsl, vsg, rho_g=rho_g, vso=0.0 if water else vsl, vsw=vsl if water else 0.0)


@pytest.mark.parametrize("water", [False, True])
def test_orkiszewski_modified_is_continuous_at_10_fts(water: bool) -> None:
    below = _run("orkiszewski_modified", _slug_state(10.0 - 1e-6, water=water))
    above = _run("orkiszewski_modified", _slug_state(10.0 + 1e-6, water=water))
    assert below.regime == above.regime == FlowRegime.SLUG
    assert above.total == pytest.approx(below.total, rel=1e-4)


@pytest.mark.parametrize("water", [False, True])
def test_orkiszewski_modified_density_not_below_no_slip(water: bool) -> None:
    for vm in (3.0, 8.0, 12.0, 25.0):
        s = _slug_state(vm, water=water)
        r = _run("orkiszewski_modified", s)
        if r.regime == FlowRegime.SLUG:
            assert r.holdup >= s.no_slip_holdup - 1e-12


def test_orkiszewski_modified_equals_original_when_no_modification_applies() -> None:
    """Below 10 ft/s with the slip density above the no-slip one, both methods agree."""
    s = _state(0.3, 0.5, rho_g=10.0, diameter=0.1524)
    a, b = _run("orkiszewski", s), _run("orkiszewski_modified", s)
    assert a.regime == FlowRegime.SLUG
    assert a.holdup > s.no_slip_holdup
    assert b.total == pytest.approx(a.total, rel=1e-12)


# --------------------------------------------------------------------------- #
# Orkiszewski: where the slug density leaves its bounds (#275)
# --------------------------------------------------------------------------- #
G = 9.80665

BELOW_NO_SLIP = _state(0.5, 1.0)
"""Oil-continuous slug at 4.9 ft/s: Γ = −0.18, the slug density below the no-slip one."""
BELOW_GAS = FlowState(
    vsl=0.12, vsg=7.5, rho_l=875.0, rho_g=11.0, mu_l=1.8e-3, mu_g=1.5e-5, sigma=0.03,
    diameter=0.062, roughness=4.6e-5, pressure=1.34e6, vso=0.024, vsw=0.096,
)  # fmt: skip
"""The state of #275: water-continuous slug at 25 ft/s, the slug density below the gas's."""
NO_FRICTION = FlowState(
    vsl=0.035, vsg=5.2, rho_l=895.0, rho_g=34.0, mu_l=2.4e-3, mu_g=1.5e-5, sigma=0.05,
    diameter=0.076, roughness=4.6e-5, pressure=3.9e6, vso=0.0175, vsw=0.0175,
)  # fmt: skip
"""Water-continuous slug at 17 ft/s whose friction would be negative."""
ABOVE_LIQUID = FlowState(
    vsl=2.4, vsg=0.9, rho_l=835.0, rho_g=105.0, mu_l=0.44, mu_g=1.5e-5, sigma=0.03,
    diameter=0.0402, roughness=4.6e-5, pressure=1.2e7, vso=2.16, vsw=0.24,
)  # fmt: skip
"""A viscous oil (440 mPa·s) in 40 mm tubing: a positive Γ, the slug density above the liquid's."""


def test_orkiszewski_below_the_no_slip_density_is_kept_and_said() -> None:
    r, said = _said("orkiszewski", BELOW_NO_SLIP)
    assert said == [ork._BELOW_NO_SLIP]
    assert 0.0 < r.holdup < BELOW_NO_SLIP.no_slip_holdup
    assert r.friction > 0.0
    m, said_m = _said("orkiszewski_modified", BELOW_NO_SLIP)
    assert said_m == []
    assert m.holdup == pytest.approx(BELOW_NO_SLIP.no_slip_holdup, rel=1e-12)


@pytest.mark.parametrize(
    ("state", "no_friction"), [(BELOW_GAS, False), (NO_FRICTION, True)], ids=["issue", "friction"]
)
def test_orkiszewski_below_the_density_of_the_gas_is_held_and_said(
    state: FlowState, no_friction: bool
) -> None:
    r, said = _said("orkiszewski", state)
    assert r.regime is FlowRegime.SLUG
    assert said == [ork._BELOW_GAS]
    assert r.holdup == 0.0
    assert r.elevation == pytest.approx(state.rho_g * G, rel=1e-9)
    assert (r.friction == 0.0) is no_friction
    # Above 10 ft/s the modified method has a Γ of its own (Brill & Mukherjee 1999,
    # Eqs. 4.80-4.82), and in these two states its slug density is not below the no-slip one.
    m, said_m = _said("orkiszewski_modified", state)
    assert said_m == []
    assert m.holdup >= state.no_slip_holdup
    assert m.friction > 0.0


@pytest.mark.parametrize("name", ["orkiszewski", "orkiszewski_modified"])
def test_orkiszewski_above_the_density_of_the_liquid_is_held_and_said(name: str) -> None:
    r, said = _said(name, ABOVE_LIQUID)
    assert r.regime is FlowRegime.SLUG
    # In an oil of 440 mPa·s the Taylor bubble hardly rises as well (#274).
    assert said == [ork._SLOW_BUBBLE["orkiszewski"], ork._ABOVE_LIQUID]
    assert r.holdup == 1.0
    assert r.elevation == pytest.approx(ABOVE_LIQUID.rho_l * G, rel=1e-9)


def _log_uniform(lo: float, hi: float) -> st.SearchStrategy[float]:
    return st.floats(math.log(lo), math.log(hi)).map(math.exp)


@st.composite
def _vertical_flows(draw: st.DrawFn) -> FlowState:
    vsl, water_cut = draw(_log_uniform(0.01, 3.0)), draw(st.floats(0.0, 1.0))
    return FlowState(
        vsl=vsl, vsg=draw(_log_uniform(0.05, 30.0)), rho_l=draw(st.floats(750.0, 1050.0)),
        rho_g=draw(_log_uniform(1.0, 200.0)), mu_l=draw(_log_uniform(5e-4, 1.0)), mu_g=1.5e-5,
        sigma=draw(_log_uniform(0.01, 0.06)), diameter=draw(_log_uniform(0.04, 0.12)),
        roughness=4.6e-5, pressure=draw(_log_uniform(3e5, 2e7)),
        vso=vsl * (1.0 - water_cut), vsw=vsl * water_cut,
    )  # fmt: skip


@settings(max_examples=300, deadline=None)
@given(state=_vertical_flows())
@example(state=BELOW_NO_SLIP)
@example(state=BELOW_GAS)
@example(state=NO_FRICTION)
@example(state=ABOVE_LIQUID)
def test_orkiszewski_holds_its_slug_density_only_where_it_says_so(state: FlowState) -> None:
    """Each bound on the slug density comes with its warning, and no warning without one."""
    r, said = _said_of_the_slug_density("orkiszewski", state)
    assume(r.regime is FlowRegime.SLUG)
    lam = state.no_slip_holdup
    assert len(said) <= 1
    if said == [ork._ABOVE_LIQUID]:
        assert r.holdup == 1.0
    elif said == [ork._BELOW_GAS]:
        assert r.holdup == 0.0
    elif said == [ork._BELOW_NO_SLIP]:
        assert 0.0 <= r.holdup < lam + 1e-12
        assert r.friction >= 0.0
    else:
        assert said == []
        assert lam - 1e-12 <= r.holdup <= 1.0
        assert r.friction >= 0.0
    if r.friction == 0.0:
        assert said == [ork._BELOW_GAS]
    # The modified method takes the no-slip density, and holds only at the liquid's.
    m, said_m = _said_of_the_slug_density("orkiszewski_modified", state)
    assert said_m in ([], [ork._ABOVE_LIQUID])
    assert m.holdup >= lam - 1e-12
    if said_m:
        assert m.holdup == 1.0


# --------------------------------------------------------------------------- #
# The Taylor bubble of Orkiszewski and of Chierici et al. in a viscous liquid (#274)
# --------------------------------------------------------------------------- #
VISCOUS = FlowState(
    vsl=0.05, vsg=0.5, rho_l=850.0, rho_g=10.0, mu_l=50e-3, mu_g=1.2e-5, sigma=0.03,
    diameter=0.062, roughness=4.6e-5, pressure=1.0e6,
)  # fmt: skip
"""The state of #274: an oil of 50 mPa·s in tubing of 62 mm, slug flow."""
STEP = FlowState(
    vsl=2.05, vsg=0.328, rho_l=850.0, rho_g=20.0, mu_l=2.63e-3, mu_g=1.5e-5, sigma=0.03,
    diameter=0.0506, roughness=4.6e-5, pressure=2.0e6,
)  # fmt: skip
"""N_ReL = 38,900: Orkiszewski's equations have no fixed point; v_b steps across N_Reb = 8000."""


def _extension(name: str) -> str:
    return "chierici" if name == "chierici" else "orkiszewski"


def _rise(state: FlowState, extension: str) -> tuple[float, float, list[str]]:
    """The rise velocity (ft/s), its bubble Reynolds number and what is said on the way."""
    s = to_field(state)
    with warnings.catch_warnings(record=True) as said:
        warnings.simplefilter("always")
        vb = ork._bubble_rise_velocity(s, extension)  # type: ignore[arg-type]
    return vb, RE_FIELD * s.rho_l * vb * s.d / s.mu_l, [str(w.message) for w in said]


@pytest.mark.parametrize(
    ("name", "slug_says"),
    [
        ("orkiszewski", [ork._BELOW_GAS]),
        ("orkiszewski_modified", []),
        ("chierici", []),
    ],
)
def test_slug_flow_of_a_viscous_liquid_says_that_the_bubble_hardly_rises(
    name: str, slug_says: list[str]
) -> None:
    light, said_light = _said(name, dataclasses.replace(VISCOUS, mu_l=2e-3))
    r, said = _said(name, VISCOUS)
    assert light.regime is r.regime is FlowRegime.SLUG
    assert said_light == []
    assert said == [ork._SLOW_BUBBLE[_extension(name)], *slug_says]
    # The holdup of the slug falls with the bubble: from 0.34 and 0.46 to no more than 0.1.
    assert light.holdup > 0.3
    assert r.holdup < 0.1


def test_the_methods_that_the_warning_names_keep_the_gradient_of_the_viscous_liquid() -> None:
    """3.9 to 4.2 kPa/m, where the three methods of the chart give 0.1 to 0.9 kPa/m."""
    for name in ("aziz_govier_fogarasi", "hasan_kabir", "duns_ros"):
        r, said = _said(name, VISCOUS)
        assert said == []
        assert 3.85e3 < r.total < 4.25e3, name
    for name in ("orkiszewski", "orkiszewski_modified", "chierici"):
        assert 0.09e3 < _said(name, VISCOUS)[0].total < 0.9e3, name


@pytest.mark.parametrize("extension", ["orkiszewski", "chierici"])
def test_the_rise_velocity_of_a_viscous_liquid_is_a_root(extension: str) -> None:
    """The twenty passes of the substitution end without it; the bisection finds it."""
    vb, reb, said = _rise(VISCOUS, extension)
    s = to_field(VISCOUS)
    assert ork._rise_velocity_pass(s, vb, extension) == pytest.approx(vb, rel=1e-9)  # type: ignore[arg-type]
    # The iteration of 0.7.0: damped substitution from 0.35 √(g d), with the 1 % test of
    # the ratio of two passes, for twenty passes.
    old = 0.35 * math.sqrt(G_FT * s.d)
    for _ in range(ork._MAX_ITER):
        passed = ork._rise_velocity_pass(s, old, extension)  # type: ignore[arg-type]
        assert abs(old / passed - 1.0) > ork._RATIO_TOL
        old = 0.5 * (passed + old)
    assert old / vb == pytest.approx(1.73, rel=0.01)
    assert 0.0 < reb < ork._C1_LOWEST_POINT
    assert said == [ork._SLOW_BUBBLE[extension]]


def test_the_rise_velocity_without_a_fixed_point_is_at_the_step() -> None:
    """Above N_ReL = 6000, Eq. 4.68 above N_Reb = 8000 and Eq. 4.69 below it miss each other."""
    s = to_field(STEP)
    vb, reb, said = _rise(STEP, "orkiszewski")
    at_step = vb * 8000.0 / reb
    below = ork._rise_velocity_pass(s, at_step * (1.0 - 1e-9), "orkiszewski")
    above = ork._rise_velocity_pass(s, at_step * (1.0 + 1e-9), "orkiszewski")
    assert below > at_step > above  # no fixed point on either side
    assert reb == pytest.approx(8000.0, rel=0.01)
    assert said == []


def _guess(s: FieldState, bubble_reynolds: float) -> float:
    """The rise velocity of a bubble Reynolds number ``ρ_L v_b d/μ_L``, ft/s."""
    return bubble_reynolds * s.mu_l / (RE_FIELD * s.rho_l * s.d)


@pytest.mark.parametrize("bubble_reynolds", [1000.0, 3015.0, 5000.0, 8040.0, 20000.0])
def test_above_a_liquid_reynolds_number_of_6000_the_rise_velocity_is_that_of_eqs_4_67_to_4_70(
    bubble_reynolds: float,
) -> None:
    """Brill & Mukherjee (1999), p. 37, in their units: ft/s, cP, lbm/ft³ and ft.

    Eq. 4.67 up to N_Reb = 3000, Eq. 4.68 from 8000, and Eq. 4.69 with Eq. 4.70 between.
    The states just above 3000 and 8000 tell the three apart at their bounds.
    """
    s = to_field(STEP)
    n_rel = RE_FIELD * s.rho_l * s.vm * s.d / s.mu_l
    root_gd = math.sqrt(G_FT * s.d)
    if bubble_reynolds <= 3000.0:
        expected = (0.546 + 8.74e-6 * n_rel) * root_gd  # Eq. 4.67
    elif bubble_reynolds >= 8000.0:
        expected = (0.35 + 8.74e-6 * n_rel) * root_gd  # Eq. 4.68
    else:
        v_bs = (0.251 + 8.74e-6 * n_rel) * root_gd  # Eq. 4.70
        expected = 0.5 * (v_bs + math.sqrt(v_bs**2 + 13.59 * s.mu_l / (s.rho_l * math.sqrt(s.d))))
    assert n_rel > 6000.0
    passed = ork._rise_velocity_pass(s, _guess(s, bubble_reynolds), "orkiszewski")
    assert passed == pytest.approx(expected, rel=1e-12)


def test_below_a_liquid_reynolds_number_of_6000_c2_above_8000_is_that_of_the_last_curve() -> None:
    """Fig. 4.12 of Brill & Mukherjee (1999, p. 37) ends with the curve "N_Reb = 8,000+".

    At N_ReL = 3000, a row of the table, and N_Reb = 8040: C2 is that of the curve of 8000,
    and C1 is 0.35, its value beyond the end of its table (N_Reb = 4540).
    """
    s = to_field(STEP)
    vm = 3000.0 * s.mu_l / (RE_FIELD * s.rho_l * s.d)
    s = dataclasses.replace(s, vsl=0.4 * vm, vsg=0.6 * vm)
    c2 = ork._C2[ork._C2_REL.index(3000.0)][ork._C2_REB.index(8000.0)]
    passed = ork._rise_velocity_pass(s, _guess(s, 8040.0), "orkiszewski")
    assert passed == pytest.approx(0.35 * c2 * math.sqrt(G_FT * s.d), rel=1e-12)


def test_above_a_liquid_reynolds_number_of_6000_orkiszewski_says_nothing_of_the_chart_of_c1() -> (
    None
):
    """An oil of 200 mPa·s: the bubble rises below the chart on either side of N_ReL = 6000.

    Below 6000 the rise velocity is read on the chart of C1, which says so; above it, Eqs.
    4.67 to 4.70 do not read the chart, and there is nothing to say.
    """
    for reynolds, says in ((5999.0, True), (6001.0, False)):
        vm = reynolds * 0.2 / (850.0 * 0.062)
        state = dataclasses.replace(VISCOUS, vsl=0.4 * vm, vsg=0.6 * vm, mu_l=0.2)
        _, reb, said = _rise(state, "orkiszewski")
        assert reb < ork._C1_LOWEST_POINT
        assert said == ([ork._SLOW_BUBBLE["orkiszewski"]] if says else [])


@pytest.mark.parametrize(
    ("diameter", "viscosity"),
    [(0.0506, 12.6e-3), (0.062, 17.1e-3), (0.076, 23.2e-3), (0.1005, 35.3e-3)],
)
def test_in_a_still_liquid_the_bubble_rises_below_the_chart_from_a_viscosity(
    diameter: float, viscosity: float
) -> None:
    """In tubing of 2⅜ to 4½ in., an oil of 850 kg/m³ that barely flows (C2 = 1)."""
    for mu, below_the_chart in ((0.99 * viscosity, False), (1.01 * viscosity, True)):
        state = dataclasses.replace(
            VISCOUS, vsl=5e-4, vsg=5e-4, rho_l=850.0, mu_l=mu, diameter=diameter
        )
        _, reb, said = _rise(state, "orkiszewski")
        assert (reb < ork._C1_LOWEST_POINT) is below_the_chart, mu
        assert bool(said) is below_the_chart


@pytest.mark.parametrize(
    ("extension", "steps"),
    [("orkiszewski", {20e-3: 1.26, 50e-3: 119.0}), ("chierici", {20e-3: 1.93, 50e-3: 353.0})],
)
def test_the_rise_velocity_of_a_viscous_liquid_steps_at_a_liquid_reynolds_number_of_6000(
    extension: str, steps: dict[float, float]
) -> None:
    """Above 6000 Orkiszewski's equations do not read C1, and Chierici et al. read it faster.

    An oil of 850 kg/m³ in tubing of 62 mm; the liquid Reynolds number is ``ρ_L v_m d/μ_L``.
    """
    for mu, step in steps.items():
        on_either_side = []
        for reynolds in (5999.0, 6001.0):
            vm = reynolds * mu / (850.0 * 0.062)
            state = dataclasses.replace(VISCOUS, vsl=0.4 * vm, vsg=0.6 * vm, mu_l=mu)
            on_either_side.append(_rise(state, extension)[0])
        below, above = on_either_side
        assert above / below == pytest.approx(step, rel=0.01), mu


@settings(max_examples=300, deadline=None)
@given(state=_vertical_flows(), extension=st.sampled_from(["orkiszewski", "chierici"]))
@example(state=VISCOUS, extension="orkiszewski")
@example(state=VISCOUS, extension="chierici")
@example(state=ABOVE_LIQUID, extension="orkiszewski")
@example(state=STEP, extension="orkiszewski")
def test_the_rise_velocity_is_within_1_percent_of_a_root_at_any_viscosity(
    state: FlowState, extension: str
) -> None:
    """v_b solves v_b = F(v_b) within 1 %; the warning comes where C1 is read below its points."""
    s = to_field(state)
    vb, reb, said = _rise(state, extension)

    def rises_faster_than(v: float) -> bool:
        return ork._rise_velocity_pass(s, v, extension) > v  # type: ignore[arg-type]

    assert rises_faster_than(0.99 * vb)
    assert not rises_faster_than(1.01 * vb)
    reads_c1 = extension == "chierici" or RE_FIELD * s.rho_l * s.d * s.vm / s.mu_l < 6000.0
    slow = reads_c1 and reb < ork._C1_LOWEST_POINT
    assert said == ([ork._SLOW_BUBBLE[extension]] if slow else [])
