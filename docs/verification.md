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

Checked against Brill & Mukherjee (1999), *Multiphase Flow in Wells*, SPE Monograph 17,
which reproduces the original equations, Brill & Beggs (1991), *Two-Phase Flow in Pipes*,
or the original publication. Eighteen worked examples from the two books are part of the
test suite (`tests/flow/test_published_examples.py`).

| Item | Source checked |
|---|---|
| Duns & Ros dimensionless groups, mist-flow film roughness (Eqs. 4.49–4.50) and rough-wall friction factor (Eq. 4.51) | Brill & Mukherjee (1999) |
| Hagedorn & Brown chart abscissas, mixture viscosity, friction and acceleration terms; modified method | Brill & Mukherjee (1999); Example 4.2 |
| Orkiszewski bubble/slug boundary, bubble-rise velocity (Eqs. 4.67–4.70) and liquid-distribution coefficients (Eqs. 4.72–4.78); modified method (Eqs. 4.80–4.84) | Brill & Mukherjee (1999); Example 4.4 |
| Aziz, Govier & Fogarasi flow-pattern map, holdup and friction (Eqs. 4.85–4.102) | Brill & Mukherjee (1999); Example 4.5 |
| Chierici et al. slug flow (Eqs. 4.103–4.106) | Brill & Mukherjee (1999); Example 4.6 |
| Beggs & Brill coefficients, revised flow-pattern map, friction ratio, Palmer/Payne holdup factors | Brill & Mukherjee (1999); Example 4.7 |
| Mukherjee & Brill holdup coefficients, flow-pattern transitions, friction and friction-ratio table | Brill & Mukherjee (1999) |
| Taitel–Barnea–Dukler / Barnea flow-pattern transitions (bubble existence, bubble/slug, dispersed bubble, annular) | Brill & Mukherjee (1999), Eqs. 4.158–4.165 |
| Hasan & Kabir model: flow-pattern transitions, rise velocities, distribution parameters, friction terms, entrainment and annular-flow equations; deviated wells (bubble/slug boundary × cos θ, Taylor-bubble velocity × √cos θ (1 + sin θ)^1.2) | Hasan & Kabir (1988), vertical-well Appendix and deviated-well Table 2, and the authors' 1989 erratum |
| Rod–fluid annulus damping model | Lea (1991), *SPE Production Engineering* 6(4), as reproduced in the open literature |
| Gibbs damping coefficient c = π a ν/(2L) with L the total rod length | Published reproduction and Gibbs' patent description |
| Water formation volume factor (Gould), water viscosity (Van Wingen), brine-viscosity factor (fit to Frick's chart), gas solubility in water (Culberson & McKetta) with the salinity correction of Dodson & Standing, water surface tension (Hough et al.) | Brill & Mukherjee (1999), Appendix B |
| Beggs & Robinson and Glasø oil viscosities | Brill & Mukherjee (1999), Appendix B |
| Lasater charts, Standing, Vazquez & Beggs, Beal, Chew & Connally (to Rs = 1400 scf/STB), Trube charts, Katz dissolved-gas gravity and free-gas material balance, Baker & Swerdloff and gas–water surface tension, Lee et al. gas viscosity, gas pseudo-criticals and Wichert & Aziz, water viscosity and density | Brill & Beggs (1991), ch. 2; Examples 2.1–2.7 |
| Eaton et al., Dukler (Case II), Guzhov et al., Lockhart & Martinelli, Yocum, Oliemans, Hughmark, Beggs & Brill (horizontal): equations, curve fits and charts; Taitel & Dukler horizontal map; Flanigan's correction (superficial gas velocity) | Brill & Beggs (1991), *Two-Phase Flow in Pipes*, ch. 4–5; Examples 4.1–4.6 |
| Poettmann & Carpenter, Hagedorn & Brown, Duns & Ros, Orkiszewski, Aziz et al., Beggs & Brill: worked examples; Duns & Ros and Griffith & Wallis charts; Hagedorn & Brown ψ, Poettmann & Carpenter and Baxendell & Thomas charts (re-digitised); Shiu & Beggs relaxation distance | Brill & Beggs (1991), ch. 3 |
| Trube compressibility: procedure and Figs. 1–3 | Trube (1957); Brill & Beggs (1991), Example 2.2 |
| ASTM D341 viscosity–temperature equation, including the low-viscosity terms C–H | ASTM D341-17, Appendix X1 |
| Shiu & Beggs relaxation distance, both correlations (Set 1 reproduces the paper's example, A = 2085.7 ft) | Shiu & Beggs (1980), Table 2 |
| Griffith, Lau, Hon & Pearson ("Pearson"): slug/annular transition, slug and annular void fractions, friction with Thom's multiplier, drift coefficient and velocity-ratio charts | Griffith et al. (1973), MIT TR-81, Eqs. 2-5, Figs. 4 and 7, appendix example |
| Chawla holdup chart (holdup against ε and viscosity ratio), validity (horizontal and upward vertical flow, relative roughness ≤ 2.5·10⁻³) | Chawla (1969), *Chem.-Ing.-Tech.* 41, Abb. 1 |
| Griffith & Wallis Taylor-bubble coefficient C₁ (chart scale) and bubble slip velocity | Griffith & Wallis (1961) |
| Temperature correction of oil density (measured-viscosity methods): ASTM D1250-80 / API MPMS 11.1 crude-oil volume correction factor | The standard |
| Bibliographic details of about 40 references | Publisher and DOI registries |

## Being checked

| Area | Item |
|---|---|
| Griffith et al. ("Pearson") | Point-by-point digitisation of Thom's friction-multiplier chart (Fig. 6) |
| Olujić | Curve fits and chart digitisations |
| Chawla | Chart for the parameter ε (Chawla 1968, not obtained) |
| Hagedorn & Brown (CN_L above N_L = 0.1); Duns & Ros (F5–F7); Fancher & Brown; Dukler holdup and Guzhov friction-ratio chart edges | Chart digitisations differ by 5–10 % from the reproductions in Brill & Beggs (1991); to be settled against a second reproduction |
| Oil properties | Constants of the one-point viscosity method; Chew & Connally above Rs = 1400 scf/STB |
| Water properties | Finer digitisation of the gas-in-water solubility chart; one salinity conversion throughout |
| Rod pump | Default polished-rod motion coefficients (example set, source not documented); typical Gibbs damping factor; rod weight factor for couplings |

## Modelling choices

Where rodlift combines published pieces in its own way, it says so in the API
documentation. Notable cases:

- **Rod damping** adds Lea's viscous annulus term to Gibbs' coefficient; Lea presents
  them as alternatives. Set the fluid viscosity to zero for Gibbs damping alone.
- **Pipeline methods on slopes** (Dukler, Eaton, Lockhart & Martinelli, Oliemans,
  Olujić, Guzhov, Yocum) add a hydrostatic term from the method's holdup.
- **Hasan & Kabir in downward flow** is outside the model: slip uses its horizontal limit
  and a warning is issued.
- **Hasan & Kabir churn boundary** uses the Hewitt & Roberts curve given in the paper's
  Appendix at all pressures; the paper suggests Porteous' method below 10 atm.
- **Barnea's annular-flow transition** uses C = 0.046, n = 0.2 for the gas friction
  factor; the paper prints these values only for the liquid film.
- **Oliemans** uses the Lockhart & Martinelli holdup, which Brill & Beggs (1991) report
  worked best with the method; their worked example uses Eaton's holdup instead.
- **Pump displacement** is the plunger stroke relative to the pump barrel, so tubing
  stretch reduces it for unanchored tubing.
