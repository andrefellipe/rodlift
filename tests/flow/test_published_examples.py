"""Worked examples published in Brill & Mukherjee (1999) and Brill & Beggs (1991).

All examples use the well of Example 3.2: vertical 6-in. tubing (d = 0.5 ft,
ε = 0.00006 ft), v_sL = 3.97 ft/s, v_sg = 3.86 ft/s, ρ_L = 47.61 lbm/ft³,
ρ_g = 5.88 lbm/ft³, μ_L = 0.97 cP, μ_g = 0.016 cP, σ = 8.41 dyn/cm, p = 1700 psia.
The book neglects the kinetic-energy term and reads several charts by eye, so the
comparison uses friction + elevation and a 1.5 % tolerance.
"""

from __future__ import annotations

import math

import pytest

from rodlift import units as u
from rodlift.flow import FlowRegime, FlowState, get_correlation
from rodlift.flow.friction import moody_friction_factor

PSI_PER_FT = u.PSI / u.FT

EXAMPLE_3_2 = FlowState(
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
    vso=3.97 * u.FT,
    vsw=0.0,
)

# method: (example, regime, holdup or None, pressure gradient psi/ft)
PUBLISHED = {
    "hagedorn_brown_modified": ("4.2", None, 0.507, 0.193),
    "duns_ros": ("4.3", FlowRegime.BUBBLE, 0.559, 0.208),
    "orkiszewski": ("4.4", FlowRegime.SLUG, None, 0.226),
    "aziz_govier_fogarasi": ("4.5", FlowRegime.SLUG, 0.639, 0.232),
    "chierici": ("4.6", FlowRegime.SLUG, 0.642, 0.233),
    "beggs_brill_palmer": ("4.7", None, 0.530, 0.203),
    "mukherjee_brill": ("4.8", FlowRegime.SLUG, 0.560, 0.209),
}


@pytest.mark.parametrize(
    ("method", "expected"), PUBLISHED.items(), ids=[f"Ex{v[0]}-{k}" for k, v in PUBLISHED.items()]
)
def test_brill_mukherjee_example(
    method: str, expected: tuple[str, FlowRegime | None, float | None, float]
) -> None:
    _, regime, holdup, gradient = expected
    r = get_correlation(method)(EXAMPLE_3_2)
    if regime is not None:
        assert r.regime == regime
    if holdup is not None:
        assert r.holdup == pytest.approx(holdup, abs=0.005)
    assert (r.friction + r.elevation) / PSI_PER_FT == pytest.approx(gradient, rel=0.015)


def test_example_4_7_friction_with_the_factor_of_the_pipe() -> None:
    """Example 4.7 reads the normalising factor at the roughness of the tubing (#167).

    Brill & Mukherjee (1999, p. 44): a Reynolds number of 3.15 × 10⁵, "from Fig. 2.2 for
    ε/d = 0.00012, f_n = 0.0155", a friction ratio of 1.473, a friction factor of 0.0228
    and a friction gradient of 1.17 psf/ft, with 28.00 psf/ft of elevation. The
    smooth-pipe curve of the original method has 0.0143 there, and 1.09 psf/ft.
    """
    reynolds = 1488.0 * 27.04 * 7.83 * 0.5 / 0.50
    assert reynolds == pytest.approx(3.15e5, rel=0.002)
    f_n = moody_friction_factor(reynolds, 0.00012)
    assert f_n == pytest.approx(0.0155, abs=0.00005)
    assert 1.473 * f_n == pytest.approx(0.0228, abs=0.00005)
    r = get_correlation("beggs_brill_palmer")(EXAMPLE_3_2)
    assert 144.0 * r.friction / PSI_PER_FT == pytest.approx(1.17, rel=0.01)
    assert 144.0 * r.elevation / PSI_PER_FT == pytest.approx(28.00, rel=0.002)


# --------------------------------------------------------------------------- #
# Brill & Beggs (1991), *Two-Phase Flow in Pipes*, 6th ed.
# --------------------------------------------------------------------------- #
# Vertical well of chapter 3 (pp. 3-10 ff.): d = 0.249 ft, ε/d = 0.0006, p = 720 psia.
BB_VERTICAL = FlowState(
    vsl=2.65 * u.FT,
    vsg=4.09 * u.FT,
    rho_l=56.6 * u.LBM_PER_FT3,
    rho_g=2.84 * u.LBM_PER_FT3,
    mu_l=18.0 * u.CP,
    mu_g=0.018 * u.CP,
    sigma=30.0e-3,
    diameter=0.249 * u.FT,
    roughness=0.0006 * 0.249 * u.FT,
    pressure=720.0 * u.PSI,
    vso=2.65 * u.FT,
    vsw=0.0,
)

# Horizontal pipeline of Example 4.1: 16-in. line, ε = 0.0006 ft, p = 2500 psia.
BB_HORIZONTAL = FlowState(
    vsl=0.264 * u.FT,
    vsg=12.867 * u.FT,
    rho_l=42.45 * u.LBM_PER_FT3,
    rho_g=13.66 * u.LBM_PER_FT3,
    mu_l=1.359 * u.CP,
    mu_g=0.0233 * u.CP,
    sigma=4.608e-3,
    diameter=1.333 * u.FT,
    roughness=0.0006 * u.FT,
    pressure=2500.0 * u.PSI,
    inclination=0.0,
    vso=0.264 * u.FT,
    vsw=0.0,
)

# method: (state, holdup or None, gradient psi/ft, relative tolerance)
BB_PUBLISHED = {
    "poettmann_carpenter": (BB_VERTICAL, None, 0.176, 0.015),
    # The book's example reads CN_L = 0.0055, about 4 % below its own chart, which both
    # reproductions of the chart agree on (rodlift: 0.00575): holdup 0.541, gradient +3 %.
    "hagedorn_brown": (BB_VERTICAL, 0.520, 0.222, 0.035),
    "duns_ros": (BB_VERTICAL, 0.527, 0.233, 0.015),
    "orkiszewski": (BB_VERTICAL, None, 0.191, 0.015),
    "aziz_govier_fogarasi": (BB_VERTICAL, 0.547, 0.244, 0.015),
    "beggs_brill": (BB_VERTICAL, 0.512, 0.232, 0.015),
    "eaton": (BB_HORIZONTAL, 0.09, 0.0029, 0.04),
    "beggs_brill-horizontal": (BB_HORIZONTAL, 0.13, 0.00236, 0.04),
    "dukler": (BB_HORIZONTAL, 0.02, 0.00447, 0.04),
    "guzhov": (BB_HORIZONTAL, 0.216, 0.0106, 0.04),
    "lockhart_martinelli": (BB_HORIZONTAL, None, 0.0077, 0.04),
    # The book averages the 6- and 8-in. friction curves; the method uses the 8-in. one.
    "yocum": (BB_HORIZONTAL, None, 0.0036, 0.07),
}


@pytest.mark.parametrize(("key", "expected"), BB_PUBLISHED.items(), ids=list(BB_PUBLISHED))
def test_brill_beggs_example(
    key: str, expected: tuple[FlowState, float | None, float, float]
) -> None:
    state, holdup, gradient, rel = expected
    r = get_correlation(key.split("-", maxsplit=1)[0])(state)
    if holdup is not None:
        tol = 0.025 if key == "hagedorn_brown" else 0.012  # see the CN_L note above
        assert r.holdup == pytest.approx(holdup, abs=tol)
    assert (r.friction + r.elevation) / PSI_PER_FT == pytest.approx(gradient, rel=rel)


def test_dukler_example_is_next_to_the_last_curve_of_the_chart() -> None:
    """Example 4.3 of Brill & Beggs (1991), p. 4-15: "From Fig. 4.4 for N_Rek ≈ ∞, H_L = 0.02",
    at a Reynolds number of 7.4 × 10⁶. The last curve has 0.0206 at the fraction of the
    example, and a reading that placed it at a Reynolds number of 10⁷ gave 0.0232 (#298)."""
    found = get_correlation("dukler")(BB_HORIZONTAL).holdup
    assert found == pytest.approx(0.02, rel=0.05)
    assert BB_HORIZONTAL.no_slip_holdup == pytest.approx(0.0201, abs=1e-4)
    assert found > 0.0206


def test_horizontal_example_with_the_modifications_of_payne() -> None:
    """Example 4.2 of Brill & Beggs (1991) with the modifications of Payne et al. (#167).

    The book works the example with the original method: a holdup of 0.13 and
    0.00236 psi/ft. The holdup factors apply uphill and downhill only, so the holdup of
    this horizontal line is the book's. The friction, which is the whole gradient here, is
    higher by the ratio of the Moody factor of the line (ε/d = 0.00045) to the smooth-pipe
    factor of the original method, 1.94 at its no-slip Reynolds number of 7.4 × 10⁶.
    """
    s = BB_HORIZONTAL
    vm = s.vsl + s.vsg
    lam = s.vsl / vm
    reynolds = (
        (lam * s.rho_l + (1.0 - lam) * s.rho_g)
        * vm
        * s.diameter
        / (lam * s.mu_l + (1.0 - lam) * s.mu_g)
    )
    assert reynolds == pytest.approx(7.4e6, rel=0.01)
    smooth = 1.0 / (2.0 * math.log10(reynolds / (4.5223 * math.log10(reynolds) - 3.8215))) ** 2
    ratio = moody_friction_factor(reynolds, s.roughness / s.diameter) / smooth
    assert ratio == pytest.approx(1.94, abs=0.01)
    original = get_correlation("beggs_brill")(s)
    modified = get_correlation("beggs_brill_palmer")(s)
    assert modified.holdup == pytest.approx(0.13, abs=0.012)
    assert modified.holdup == pytest.approx(original.holdup, rel=1e-12)
    assert modified.friction == pytest.approx(original.friction * ratio, rel=1e-9)
    assert modified.friction / PSI_PER_FT == pytest.approx(0.00236 * ratio, rel=0.04)
