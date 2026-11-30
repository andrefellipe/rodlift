"""Worked examples published in Brill & Mukherjee (1999) and Brill & Beggs (1991).

All examples use the well of Example 3.2: vertical 6-in. tubing (d = 0.5 ft,
ε = 0.00006 ft), v_sL = 3.97 ft/s, v_sg = 3.86 ft/s, ρ_L = 47.61 lbm/ft³,
ρ_g = 5.88 lbm/ft³, μ_L = 0.97 cP, μ_g = 0.016 cP, σ = 8.41 dyn/cm, p = 1700 psia.
The book neglects the kinetic-energy term and reads several charts by eye, so the
comparison uses friction + elevation and a 1.5 % tolerance.
"""

from __future__ import annotations

import pytest

from rodlift import units as u
from rodlift.flow import FlowRegime, FlowState, get_correlation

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
    # Palmer's factors apply only uphill/downhill: identical to the book's horizontal case.
    "beggs_brill_palmer-horizontal": (BB_HORIZONTAL, 0.13, 0.00236, 0.04),
    "dukler": (BB_HORIZONTAL, None, 0.00447, 0.04),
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
