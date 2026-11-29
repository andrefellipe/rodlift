# Verification status

Every correlation in rodlift cites its original publication, and is checked against an
independent reference implementation (see [Validation](validation.md)). Agreement with a
reference implementation shows that the code does what it is meant to do; it does not by
itself prove that each constant matches the printed paper. We are therefore checking the
constants, equation forms and chart digitisations against the original publications.

!!! warning "Alpha release"
    Until the items under *Being checked* are confirmed, treat results that depend on
    them with extra care. Corrections are listed in the [changelog](changelog.md).

## Confirmed

Confirmed against the original publication or against a published source that
reproduces the equations explicitly.

| Item | Source checked |
|---|---|
| Beggs & Brill revised flow-pattern boundaries (λ exponents −2.4684, −1.4516) and friction-ratio coefficient 0.01853 | Published reproduction of the Beggs & Brill equations |
| Duns & Ros mist-flow film roughness: ε/d = 0.0749 σ/(ρ_g v_sg² d) for N_we·N_μ ≤ 0.005, else 0.3713 σ/(ρ_g v_sg² d)·(N_we·N_μ)^0.302 | Published reproduction of the Duns & Ros equations (constants corrected in this release) |
| Orkiszewski bubble-rise velocity equations and the lower bounds of the liquid-distribution coefficient | Published reproduction |
| Hasan & Kabir annular entrainment correlation and Taylor-bubble coefficient (0.345, tubing) | Published reproduction |
| Barnea's annular transition: interfacial shear with the gas density, film Reynolds number ρ_L v_sL D/μ_L | Published reproduction |
| Guzhov et al. holdup and Eaton et al. holdup group | Published reproductions |
| Rod–fluid annulus damping model | Lea (1991), *SPE Production Engineering* 6(4), as reproduced in the open literature |
| Gibbs damping coefficient c = π a ν/(2L) with L the total rod length | Published reproduction and Gibbs' patent description |
| Bibliographic details of about 40 references | Publisher and DOI registries |

## Being checked

| Area | Item |
|---|---|
| Mukherjee & Brill | One downhill-stratified holdup coefficient; holdup bound; coefficient set for horizontal flow |
| Orkiszewski | Sign of the velocity term in the water-continuous liquid-distribution coefficient (v_m > 10 ft/s); oil-continuous sets |
| Hasan & Kabir | Churn-flow distribution coefficient; slug-flow friction form |
| Aziz, Govier & Fogarasi; Chierici et al. | Slug-flow friction term; bubble/slug boundary floor and bubble-Reynolds limits; transition gas density |
| Barnea; Taitel, Barnea & Dukler | Gas-core friction coefficient; downward-flow constants; bubble-existence margin |
| Beggs & Brill (Palmer corrections) | Holdup correction factors for inclined flow |
| Griffith et al. ("Pearson") | Flow-regime map and friction chart |
| Lockhart & Martinelli; Eaton et al.; Guzhov et al.; Olujić; Yocum; Chawla | Curve fits, chart coefficients and digitisations; Flanigan's velocity definition |
| Hagedorn & Brown; Duns & Ros; Poettmann & Carpenter; Baxendell & Thomas; Fancher & Brown | Chart digitisations |
| Oil properties | Temperature correction of oil specific gravity (source not found; to be replaced by a standard method); constants of the one-point viscosity method; two constants of the ASTM D341 low-viscosity extension; Lasater, Chew & Connally and Trube chart values |
| Water properties | Brine salinity corrections; water formation volume factor |
| Surface tension | Baker & Swerdloff and Hough et al. chart values |
| Temperature | Shiu & Beggs relaxation-distance coefficient |
| Rod pump | Default polished-rod motion coefficients (example set, source not documented); typical Gibbs damping factor; rod weight factor for couplings |

## Modelling choices

Where rodlift combines published pieces in its own way, it says so in the API
documentation. Notable cases:

- **Rod damping** adds Lea's viscous annulus term to Gibbs' coefficient; Lea presents
  them as alternatives. Set the fluid viscosity to zero for Gibbs damping alone.
- **Pipeline methods on slopes** (Dukler, Eaton, Lockhart & Martinelli, Oliemans,
  Olujić, Guzhov, Yocum) add a hydrostatic term from the method's holdup.
- **Pump displacement** is the plunger stroke relative to the pump barrel, so tubing
  stretch reduces it for unanchored tubing.
