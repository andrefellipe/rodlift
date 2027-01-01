"""Behavioural tests for the Orkiszewski, Duns & Ros, Chierici and Aziz et al. methods."""

from __future__ import annotations

import dataclasses
import math
import warnings
from typing import Any

import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st

from rodlift import units
from rodlift.exceptions import CorrelationRangeWarning
from rodlift.flow import FlowRegime, FlowState, GradientResult, get_correlation
from rodlift.flow._field import G_FT, RE_FIELD, FieldState, to_field
from rodlift.flow.correlations import aziz_govier_fogarasi as agf
from rodlift.flow.correlations import orkiszewski as ork
from rodlift.flow.friction import moody_friction_factor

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
    r, said = _said(name, s)
    # Aziz et al. leave mist flow to Duns & Ros, and the method says so (tested below).
    assert said == (_mist_says(s) if name == AZIZ else [])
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
    # so, as Aziz et al. say that a flow is mist flow (both tested below); here only the
    # continuity is looked at.
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", "Orkiszewski: the slug density", CorrelationRangeWarning)
        warnings.filterwarnings(
            "ignore", "Aziz, Govier & Fogarasi: annular-mist flow", CorrelationRangeWarning
        )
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


@pytest.mark.parametrize(
    ("name", "slip"),
    [
        ("orkiszewski", 0.8 * 0.3048),
        ("orkiszewski_modified", 0.8 * 0.3048),
        ("hagedorn_brown_modified", 0.8 * 0.3048),
        ("chierici", 0.24),
    ],
)
@pytest.mark.parametrize(("vsl", "vsg"), [(1.0, 0.02), (0.5, 0.05), (2.0, 0.1), (0.1, 0.01)])
def test_in_bubble_flow_the_gas_is_faster_than_the_liquid_by_the_slip_velocity(
    name: str, slip: float, vsl: float, vsg: float
) -> None:
    """The holdup of bubble flow is the root of ``vsg / (1 - H) - vsl / H = vs``.

    Brill & Mukherjee (1999), Eq. 4.35, p. 33, of which the holdup of Eq. 4.60 is the
    root. The slip velocity ``vs`` is a constant of the method: 0.8 ft/s for Orkiszewski
    (p. 36), whose bubble flow the modified method of Hagedorn & Brown takes, and 24 cm/s
    for Chierici et al. (1974). The two numbers of the root, the half and the four of a
    quadratic equation, were held only by outputs that the library had written (#492).
    """
    s = _state(vsl, vsg)
    r = _run(name, s)
    assert r.regime == FlowRegime.BUBBLE
    assert r.holdup > s.no_slip_holdup
    assert s.vsg / (1.0 - r.holdup) - s.vsl / r.holdup == pytest.approx(slip, rel=1e-9)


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
    """For N_y >= 4 slug flow goes directly to mist at N_x = 26.5, and mist says so."""
    states = [_state(3.0, vsg) for vsg in range(1, 60)]
    found = [_said("aziz_govier_fogarasi", state) for state in states]
    regimes = {result.regime for result, _ in found}
    assert FlowRegime.TRANSITION not in regimes
    assert {FlowRegime.SLUG, FlowRegime.ANNULAR} <= regimes
    for state, (result, said) in zip(states, found, strict=True):
        assert said == (_mist_says(state) if result.regime is FlowRegime.ANNULAR else [])


# --------------------------------------------------------------------------- #
# Aziz, Govier & Fogarasi: mist flow (issue #526)
# --------------------------------------------------------------------------- #
AZIZ = "aziz_govier_fogarasi"
FAST_LIQUID = FlowState(
    vsl=3.0, vsg=1.9, rho_l=800.0, rho_g=50.0, mu_l=1e-3, mu_g=1.5e-5, sigma=0.02,
    diameter=0.062, roughness=4.6e-5, pressure=7e6,
)  # fmt: skip
"""The flow of issue #526: an oil at 3 m/s in 62 mm tubing, just past the end of slug flow."""
MAP_EDGE = 0.001
"""How far to each side of a boundary of the map of Aziz et al. a flow is put.

A number of the groups of the map that is 1 % off moves a point by 0.25 % (those under
the fourth root) or by 0.33 % (the density of air, under the cube root), and a boundary
that is 1 % off moves by 1 %: each more than this, so that one of the two flows of a test
changes sides.
"""


def _aziz_map(state: FlowState) -> tuple[float, float]:
    """N_x and N_y of the map of Aziz et al. (1972, p. 39), with the numbers of Example 4.5.

    Brill & Mukherjee (1999, p. 40): the velocities in ft/s, the densities in lbm/ft³ and
    the surface tension in dyn/cm, scaled to air (0.0764 lbm/ft³) and to water (62.4
    lbm/ft³ and 72 dyn/cm).
    """
    s = to_field(state)
    y = (72.0 * s.rho_l / (62.4 * s.sigma)) ** 0.25
    return s.vsg * (s.rho_g / 0.0764) ** (1.0 / 3.0) * y, s.vsl * y


def _on_the_map_of_aziz(nx: float, ny: float) -> FlowState:
    """The fluids and the pipe of ``FAST_LIQUID`` at a point of the map.

    N_x is proportional to the velocity of the gas and N_y to that of the liquid.
    """
    at_nx, at_ny = _aziz_map(FAST_LIQUID)
    return dataclasses.replace(
        FAST_LIQUID, vsl=FAST_LIQUID.vsl * ny / at_ny, vsg=FAST_LIQUID.vsg * nx / at_nx
    )


def _mist_says(state: FlowState) -> list[str]:
    """What the method says of a mist flow: its text, with the no-slip liquid fraction."""
    return [agf._MIST.format(state.vsl / (state.vsl + state.vsg))]


def test_the_map_of_aziz_at_the_flow_of_example_4_5() -> None:
    """Brill & Mukherjee (1999, p. 40) print N_x = 26.25 and N_y = 6.35 for their well."""
    example = FlowState(
        vsl=3.97 * units.FT, vsg=3.86 * units.FT, rho_l=47.61 * units.LBM_PER_FT3,
        rho_g=5.88 * units.LBM_PER_FT3, mu_l=0.97 * units.CP, mu_g=0.016 * units.CP,
        sigma=8.41e-3, diameter=0.5 * units.FT, roughness=0.00006 * units.FT,
        pressure=1700.0 * units.PSI,
    )  # fmt: skip
    nx, ny = _aziz_map(example)
    assert nx == pytest.approx(26.25, abs=0.005)
    assert ny == pytest.approx(6.35, abs=0.005)
    assert _said(AZIZ, example) == (_run(AZIZ, example), [])  # slug flow, 1 % from mist


def test_aziz_mist_with_a_fast_liquid_is_warned_at_the_line_of_the_caller() -> None:
    """The flow of issue #526, at N_x = 28 and N_y = 13: mist flow, said once.

    Three parts in five of the volume that flows are liquid (3 m/s of 4.9), and the
    text says so.
    """
    nx, ny = _aziz_map(FAST_LIQUID)
    assert (round(nx), round(ny)) == (28, 13)
    with pytest.warns(CorrelationRangeWarning) as record:
        mist = _run(AZIZ, FAST_LIQUID)
    assert [str(w.message) for w in record] == _mist_says(FAST_LIQUID)
    assert str(record[0].message).startswith(
        "Aziz, Govier & Fogarasi: annular-mist flow, with a no-slip liquid fraction of 0.61. "
    )
    assert [w.filename for w in record] == [__file__]
    assert mist.regime is FlowRegime.ANNULAR


def test_aziz_mist_with_a_fast_liquid_has_less_friction_than_its_liquid() -> None:
    """What the warning is for: past N_x = 26.5 the friction is that of the gas alone.

    The liquid flowing alone at 3 m/s has 1,187 Pa/m of friction. With the gas at 1.7 m/s
    the flow is slug flow, with 2,004 Pa/m; with the gas at 1.9 m/s it is mist flow, with
    130 Pa/m, and the gradient is 37 % lower.
    """
    alone = _run(AZIZ, dataclasses.replace(FAST_LIQUID, vsg=0.0))
    slug = _run(AZIZ, dataclasses.replace(FAST_LIQUID, vsg=1.7))  # it says nothing
    mist, said = _said(AZIZ, FAST_LIQUID)
    assert said == _mist_says(FAST_LIQUID)
    assert (alone.regime, slug.regime, mist.regime) == (
        FlowRegime.LIQUID, FlowRegime.SLUG, FlowRegime.ANNULAR,
    )  # fmt: skip
    assert slug.friction > 1.5 * alone.friction
    assert mist.friction < 0.15 * alone.friction
    assert mist.total < 0.65 * slug.total


@pytest.mark.stored_output
def test_the_numbers_of_the_fast_liquid_in_the_documentation() -> None:
    """*Scope and limitations* gives the frictions of the flow of the issue, and the step.

    It also says where mist flow begins for this liquid on two maps: at 1.8 m/s of gas on
    that of Aziz et al., and at 123 m/s on that of Duns & Ros.
    """
    alone = _run(AZIZ, dataclasses.replace(FAST_LIQUID, vsg=0.0))
    slug = _run(AZIZ, dataclasses.replace(FAST_LIQUID, vsg=1.7))
    mist, _ = _said(AZIZ, FAST_LIQUID)
    assert alone.friction == pytest.approx(1187.0, abs=0.5)  # Pa/m
    assert slug.friction == pytest.approx(2004.0, abs=0.5)
    assert mist.friction == pytest.approx(130.0, abs=0.5)
    assert 1.0 - mist.total / slug.total == pytest.approx(0.37, abs=0.005)
    ends = ((AZIZ, 1.79), (AZIZ, 1.81), ("duns_ros", 123.0), ("duns_ros", 123.5))  # m/s of gas
    patterns = [
        _said(name, dataclasses.replace(FAST_LIQUID, vsg=vsg))[0].regime for name, vsg in ends
    ]
    assert patterns == [
        FlowRegime.SLUG, FlowRegime.ANNULAR, FlowRegime.TRANSITION, FlowRegime.ANNULAR
    ]  # fmt: skip


@pytest.mark.parametrize("ny", [4.0 * (1.0 + MAP_EDGE), 6.35, 13.0, 40.0])
def test_aziz_mist_with_a_fast_liquid_begins_at_n_x_of_26_5(ny: float) -> None:
    """With N_y above 4, slug flow to N_x = 26.5 and the mist flow that is warned from it."""
    slug, mist = (_on_the_map_of_aziz(26.5 * (1.0 + side * MAP_EDGE), ny) for side in (-1.0, 1.0))
    below, above = _said(AZIZ, slug), _said(AZIZ, mist)
    assert (below[0].regime, below[1]) == (FlowRegime.SLUG, [])
    assert (above[0].regime, above[1]) == (FlowRegime.ANNULAR, _mist_says(mist))


def test_aziz_has_no_transition_from_n_y_of_4() -> None:
    """At N_x = 27.3: the transition just below N_y = 4, and mist flow just above it.

    N_y = 4 is a liquid at 4 ft/s (1.22 m/s) for water, whose surface tension and density
    scale the map, and at 0.936 m/s for the oil of ``FAST_LIQUID``, which is 244 m³/d in
    its tubing of 62 mm. N_x = 27.3 is between the 26.5 of the fast side and the N_3 of
    the slow one, 28.2 there: the flow leaves the transition, which says nothing, for
    mist flow, which is said.
    """
    assert _aziz_map(dataclasses.replace(FAST_LIQUID, vsl=0.936))[1] == pytest.approx(
        4.0, abs=0.002
    )
    assert 0.936 * math.pi / 4.0 * 0.062**2 * 86_400.0 == pytest.approx(244.0, abs=0.5)
    water = dataclasses.replace(FAST_LIQUID, vsl=4.0 * units.FT, rho_l=62.4 * units.LBM_PER_FT3)
    assert _aziz_map(dataclasses.replace(water, sigma=0.072))[1] == pytest.approx(4.0, rel=1e-6)
    slow, fast = (_on_the_map_of_aziz(27.3, 4.0 * (1.0 + side * MAP_EDGE)) for side in (-1.0, 1.0))
    below, above = _said(AZIZ, slow), _said(AZIZ, fast)
    assert (below[0].regime, below[1]) == (FlowRegime.TRANSITION, [])
    assert (above[0].regime, above[1]) == (FlowRegime.ANNULAR, _mist_says(fast))


@pytest.mark.parametrize("nx", [30.0, 90.0, 300.0])
def test_aziz_mist_is_said_on_both_sides_of_n_y_of_4(nx: float) -> None:
    """Above N_3 (28.2 at N_y = 4) the flow is mist flow whatever the liquid rate, and said."""
    for side in (-1.0, 1.0):
        state = _on_the_map_of_aziz(nx, 4.0 * (1.0 + side * MAP_EDGE))
        result, said = _said(AZIZ, state)
        assert (result.regime, said) == (FlowRegime.ANNULAR, _mist_says(state))


@pytest.mark.parametrize("ny", [0.1, 2.0, 4.0 * (1.0 - MAP_EDGE)])
def test_aziz_below_n_y_of_4_slug_flow_a_transition_and_mist_flow(ny: float) -> None:
    """Slug flow to N_2 = 8.6 + 3.8 N_y, a transition to N_3 = 70 (100 N_y)^-0.152, then mist.

    The boundaries are those of the authors' program (``XLSF`` and ``XLFM`` in the
    listing of the paper, p. 47); at N_y = 2 they are 16.2 and 31.3. Between them the
    gradient goes from that of slug flow to that of mist flow and nothing is said; mist
    flow is said from N_3.
    """
    n2, n3 = 8.6 + 3.8 * ny, 70.0 * (100.0 * ny) ** -0.152
    edges = [n2 * (1.0 - MAP_EDGE), n2 * (1.0 + MAP_EDGE), n3 * (1.0 - MAP_EDGE)]
    found = [_said(AZIZ, _on_the_map_of_aziz(nx, ny)) for nx in edges]
    assert [result.regime for result, _ in found] == [
        FlowRegime.SLUG, FlowRegime.TRANSITION, FlowRegime.TRANSITION,
    ]  # fmt: skip
    assert [said for _, said in found] == [[], [], []]
    mist = _on_the_map_of_aziz(n3 * (1.0 + MAP_EDGE), ny)
    result, said = _said(AZIZ, mist)
    assert (result.regime, said) == (FlowRegime.ANNULAR, _mist_says(mist))


# --------------------------------------------------------------------------- #
# Orkiszewski, modified (Brill & Mukherjee 1999, Eqs. 4.80-4.84)
# --------------------------------------------------------------------------- #
FT = 0.3048
EDGE = 0.002
"""How far to each side of a published boundary a flow is put, as a part of the boundary.

A number of the boundary that is 1 % off moves it by more than this in one of the flows
of its test, which then has the other pattern.
"""


@pytest.mark.parametrize("name", ["orkiszewski", "orkiszewski_modified", "hagedorn_brown_modified"])
@pytest.mark.parametrize("vm_fts", [0.5, 0.935, 3.0])
def test_bubble_flow_ends_at_the_gas_fraction_of_griffith_and_wallis(
    name: str, vm_fts: float
) -> None:
    """Bubble flow up to a no-slip gas fraction of ``L_B = 1.071 - 0.2218 v_m²/d``, at least 0.13.

    Brill & Mukherjee (1999), Eqs. 4.58 and 4.59, p. 36, with the velocity in ft/s and the
    diameter in ft. In the 3 in pipe of these tests the boundary is 0.849 at 0.5 ft/s and
    0.295 at 0.935 ft/s, and at 3 ft/s it is the 0.13 that it is not allowed below. What
    the methods say of their slug flow there is tested elsewhere.
    """
    boundary = max(1.071 - 0.2218 * vm_fts**2 / (_BASE.diameter / FT), 0.13)
    vm = vm_fts * FT

    def regime(gas_fraction: float) -> FlowRegime:
        return _said(name, _state(vm * (1.0 - gas_fraction), vm * gas_fraction))[0].regime

    assert regime(boundary * (1.0 - EDGE)) == FlowRegime.BUBBLE
    beyond = FlowRegime.UNKNOWN if name == "hagedorn_brown_modified" else FlowRegime.SLUG
    assert regime(boundary * (1.0 + EDGE)) == beyond


@pytest.mark.parametrize("name", ["orkiszewski", "orkiszewski_modified"])
@pytest.mark.parametrize("liquid_velocity_number", [0.2, 10.0])
def test_slug_flow_ends_and_mist_flow_starts_at_the_boundaries_of_duns_and_ros(
    name: str, liquid_velocity_number: float
) -> None:
    """Slug flow up to ``N_gv = 50 + 36 N_Lv``, mist flow from ``N_gv = 75 + 84 N_Lv^0.75``.

    Brill & Mukherjee (1999), Eqs. 4.32b and 4.32c, p. 33, which Orkiszewski took (p. 36),
    with the velocity numbers of Eqs. 4.3 and 4.4, ``N = v (ρ_L / (g σ))^(1/4)``. Between
    the two boundaries the gradient is interpolated. The 50 and the 75 move a boundary
    most at a low liquid velocity number, the 36, the 84 and the exponent at a high one.
    """
    group = (_BASE.rho_l / (G * _BASE.sigma)) ** 0.25
    vsl = liquid_velocity_number / group

    def regime(gas_velocity_number: float) -> FlowRegime:
        return _said(name, _state(vsl, gas_velocity_number / group))[0].regime

    slug_ends = 50.0 + 36.0 * liquid_velocity_number
    mist_starts = 75.0 + 84.0 * liquid_velocity_number**0.75
    assert regime(slug_ends * (1.0 - EDGE)) == FlowRegime.SLUG
    assert regime(slug_ends * (1.0 + EDGE)) == FlowRegime.TRANSITION
    assert regime(mist_starts * (1.0 - EDGE)) == FlowRegime.TRANSITION
    assert regime(mist_starts * (1.0 + EDGE)) == FlowRegime.ANNULAR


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
def test_modified_distribution_coefficient_meets_the_one_below_10_fts(water: bool) -> None:
    """Eqs. 4.80 to 4.82 of Brill & Mukherjee (1999), p. 38, take away the step at 10 ft/s.

    The test above is at a flow whose slug density is below the no-slip one, where the
    modified method has the same no-slip density on both sides. Here a liquid of 10 mPa·s
    in 35 mm tubing has a positive distribution coefficient: the slug density is above
    the no-slip one, neither lower bound holds it, and the gradient is that of the
    coefficient on both sides. Orkiszewski's own equations step there (Fig. 4.13).
    """

    def total(name: str, vm_fts: float) -> float:
        vsl, vsg = 0.6 * vm_fts * FT, 0.4 * vm_fts * FT
        s = _state(
            vsl,
            vsg,
            diameter=0.035,
            mu_l=10e-3,
            vso=0.0 if water else vsl,
            vsw=vsl if water else 0.0,
        )
        r = _run(name, s)
        assert r.regime == FlowRegime.SLUG
        assert s.no_slip_holdup + 0.1 < r.holdup < 0.9
        return r.total

    below, above = 10.0 * (1.0 - 1e-9), 10.0 * (1.0 + 1e-9)
    modified = total("orkiszewski_modified", below)
    assert total("orkiszewski_modified", above) == pytest.approx(modified, rel=1e-7)
    assert total("orkiszewski", below) == pytest.approx(modified, rel=1e-12)
    assert total("orkiszewski", above) != pytest.approx(modified, rel=5e-3)


@pytest.mark.parametrize("name", ["orkiszewski", "orkiszewski_modified"])
@pytest.mark.parametrize(
    "state",
    [
        pytest.param(_state(0.3, 0.5, rho_g=10.0, diameter=0.1524), id="6 in pipe"),
        pytest.param(_state(1.8, 1.2, diameter=0.035, mu_l=10e-3), id="35 mm tubing"),
    ],
)
def test_slug_friction_is_that_of_eq_4_79_with_the_slug_density_of_eq_4_63(
    name: str, state: FlowState
) -> None:
    """``f ρ_L v_m²/(2d) [(v_SL + v_b)/(v_m + v_b) + Γ]``, with ``f`` at ``ρ_L v_m d/μ_L``.

    Brill & Mukherjee (1999), Eq. 4.79, p. 38. By Eq. 4.63 (p. 36) the bracket times
    ``ρ_L`` is the slug density less ``ρ_g v_Sg/(v_m + v_b)``, and the slug density is that
    of the holdup returned (Eq. 3.22). The elevation gradient is that density times g.
    """
    r = _run(name, state)
    assert r.regime == FlowRegime.SLUG
    assert r.holdup > state.no_slip_holdup
    vm, d = state.vm, state.diameter
    vb = ork._bubble_rise_velocity(to_field(state), "orkiszewski") * FT
    slug_density = r.holdup * state.rho_l + (1.0 - r.holdup) * state.rho_g
    f = moody_friction_factor(state.rho_l * vm * d / state.mu_l, state.roughness / d)
    in_the_bracket = slug_density - state.rho_g * state.vsg / (vm + vb)
    assert r.friction == pytest.approx(f * vm**2 / (2.0 * d) * in_the_bracket, rel=1e-12)
    assert r.elevation == pytest.approx(slug_density * G, rel=1e-12)


def test_modified_orkiszewski_at_the_no_slip_density_has_the_friction_of_eq_4_83() -> None:
    """``f ρ_n v_m²/(2d)`` with ``f`` at ``ρ_n v_m d/μ_n``.

    Brill & Mukherjee (1999), Eqs. 4.83 and 4.84, p. 38, for a slug density below the
    no-slip one. The elevation gradient is the no-slip density times g.
    """
    s = BELOW_NO_SLIP
    r = _run("orkiszewski_modified", s)
    assert r.regime == FlowRegime.SLUG
    assert r.holdup == pytest.approx(s.no_slip_holdup, rel=1e-12)
    f = moody_friction_factor(s.rho_ns * s.vm * s.diameter / s.mu_ns, s.roughness / s.diameter)
    assert r.friction == pytest.approx(f * s.rho_ns * s.vm**2 / (2.0 * s.diameter), rel=1e-12)
    assert r.elevation == pytest.approx(s.rho_ns * G, rel=1e-12)


@pytest.mark.parametrize("name", ["orkiszewski", "orkiszewski_modified"])
def test_below_10_fts_the_distribution_coefficient_is_not_below_minus_0_065_vm(name: str) -> None:
    """``Γ ≥ -0.065 v_m`` for a mixture velocity below 10 ft/s, in ft/s.

    Brill & Mukherjee (1999), Eq. 4.77, p. 37. At 2 ft/s in the 3 in pipe the coefficient
    of Eq. 4.74 is -0.25, below the bound of -0.13, and the slug density is that of
    Eq. 4.63 with the bound in the place of the coefficient.
    """
    s = _state(FT, FT)
    r = _run(name, s)
    assert r.regime == FlowRegime.SLUG
    field = to_field(s)
    assert ork._distribution_coefficient(field) < -0.065 * 2.0
    vb = ork._bubble_rise_velocity(field, "orkiszewski") * FT
    slug_density = r.holdup * s.rho_l + (1.0 - r.holdup) * s.rho_g
    without = (s.rho_l * (s.vsl + vb) + s.rho_g * s.vsg) / (s.vm + vb)
    assert (slug_density - without) / s.rho_l == pytest.approx(-0.065 * 2.0, rel=1e-9)


@pytest.mark.parametrize(
    ("water", "pipe"),
    [
        pytest.param(False, {}, id="oil in the 3 in pipe"),
        pytest.param(
            True, {"diameter": 0.254, "mu_l": 1e-3, "rho_l": 1000.0}, id="water in a 10 in pipe"
        ),
    ],
)
def test_above_10_fts_the_distribution_coefficient_is_not_below_the_bound_of_eq_4_78(
    water: bool, pipe: dict[str, float]
) -> None:
    """``Γ ≥ -v_b/(v_m + v_b) (1 - ρ_s/ρ_L)`` for a mixture velocity above 10 ft/s.

    Brill & Mukherjee (1999), Eq. 4.78, p. 37. The slug density of the bound is taken as
    that of Eq. 4.63 at the coefficient before the bound, which is how the library reads
    the equation. A thousandth above 10 ft/s the coefficient of oil in the 3 in pipe
    (Eq. 4.75) is -0.14 and the bound -0.09. That of water in a 10 in pipe (Eq. 4.73) is
    -0.80 and the bound -0.69: the bound of Eq. 4.77, ``-0.065 v_m``, which is for a
    velocity below 10 ft/s, would be -0.65 there and is not applied. In both the slug
    density is then below the no-slip one, and the original method says so.
    """
    vm_fts = 10.0 * (1.0 + 1e-3)
    vsl = 0.6 * vm_fts * FT
    s = _state(vsl, 0.4 * vm_fts * FT, vso=0.0 if water else vsl, vsw=vsl if water else 0.0, **pipe)
    r, said = _said("orkiszewski", s)
    assert r.regime == FlowRegime.SLUG
    assert said == [ork._BELOW_NO_SLIP]
    field = to_field(s)
    coefficient = ork._distribution_coefficient(field)
    vb = ork._bubble_rise_velocity(field, "orkiszewski") * FT
    without = (s.rho_l * (s.vsl + vb) + s.rho_g * s.vsg) / (s.vm + vb)
    bound = -vb / (s.vm + vb) * (1.0 - (without + s.rho_l * coefficient) / s.rho_l)
    assert coefficient < bound < 0.0
    assert (coefficient < -0.065 * vm_fts) == water
    slug_density = r.holdup * s.rho_l + (1.0 - r.holdup) * s.rho_g
    assert (slug_density - without) / s.rho_l == pytest.approx(bound, rel=1e-9)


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


@st.composite
def _flows_on_the_map_of_aziz(draw: st.DrawFn) -> FlowState:
    """A liquid and a gas in tubing, at a point of the map of Aziz et al.

    The point is drawn evenly in the logarithms of N_x and N_y, so that a flow with a
    fast liquid is as likely as one with a slow one.
    """
    like = FlowState(
        vsl=1.0, vsg=1.0, rho_l=draw(st.floats(650.0, 1100.0)),
        rho_g=draw(_log_uniform(1.0, 250.0)), mu_l=draw(_log_uniform(2e-4, 1.0)), mu_g=1.5e-5,
        sigma=draw(_log_uniform(1e-3, 0.07)), diameter=draw(_log_uniform(0.03, 0.2)),
        roughness=4.6e-5, pressure=draw(_log_uniform(2e5, 5e7)),
    )  # fmt: skip
    at_nx, at_ny = _aziz_map(like)
    nx, ny = draw(_log_uniform(0.1, 400.0)), draw(_log_uniform(0.05, 60.0))
    return dataclasses.replace(like, vsl=ny / at_ny, vsg=nx / at_nx)


@settings(max_examples=300, deadline=None)
@given(state=_flows_on_the_map_of_aziz())
@example(state=FAST_LIQUID)
@example(state=dataclasses.replace(FAST_LIQUID, vsg=1.7))
def test_aziz_has_the_friction_of_its_liquid_where_the_paper_develops_it(state: FlowState) -> None:
    """Less friction than the liquid alone comes only outside bubble and slug flow.

    In the two patterns that the paper develops, the friction is at least that of the
    liquid flowing alone in the pipe. Mist flow is said, with the share of the liquid,
    and nothing else is. Where the liquid is fast (N_y above 4) the rest of the map is
    mist flow: on that side a friction below that of the liquid never comes unsaid.
    """
    _, ny = _aziz_map(state)
    assume(abs(ny / 4.0 - 1.0) > 1e-9)  # not where the rounding of N_y decides the side
    result, said = _said(AZIZ, state)
    assert said == (_mist_says(state) if result.regime is FlowRegime.ANNULAR else [])
    if result.regime in (FlowRegime.BUBBLE, FlowRegime.SLUG):
        alone = _run(AZIZ, dataclasses.replace(state, vsg=0.0))
        assert result.friction >= alone.friction * (1.0 - 1e-9)
    elif ny > 4.0:
        assert result.regime is FlowRegime.ANNULAR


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
