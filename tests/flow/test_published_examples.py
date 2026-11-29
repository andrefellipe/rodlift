"""Worked examples published in Brill & Mukherjee (1999), *Multiphase Flow in Wells*.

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
