# Verification status

Every correlation in rodlift cites its original publication, and is checked against an
independent reference implementation (see [Validation](validation.md)). Agreement with a
reference implementation shows that the code does what it is meant to do; it does not by
itself prove that each constant matches the printed paper. We are therefore checking the
constants, equation forms and chart digitisations against the original publications.

!!! warning "Alpha release"
    Until the items under *Being checked* are confirmed, treat results that depend on
    them with extra care. Corrections are listed in the [changelog](changelog.md).

## Evidence by method

The strongest evidence each method has, from best to weakest:

- **✅ Original** — checked against the original publication.
- **📗 Reproduction** — checked against a book or paper that reproduces the method
  (cited *apud*), usually with a published worked example reproduced as a test.
- **⚙️ Implementation** — the original could not be obtained; the method agrees with an
  independent reference implementation and is physically consistent, but its constants
  or charts have not been checked against a publication.

Every method is also checked against the independent reference implementation
([Validation](validation.md)).

### Pressure-gradient correlations

| Method | Evidence | Checked against |
|---|---|---|
| `poettmann_carpenter`, `baxendell_thomas` | 📗 | Brill & Beggs (1991), charts re-digitised; worked example |
| `fancher_brown` | 📗 | Brill & Beggs (1991) chart (within 3–9 %) |
| `hagedorn_brown`, `hagedorn_brown_modified` | 📗 | Brill & Mukherjee (1999), Brill & Beggs (1991); worked examples |
| `duns_ros` | 📗 | Brill & Mukherjee (1999), Brill & Beggs (1991); worked examples |
| `orkiszewski` | 📗 | Brill & Mukherjee (1999), Brill & Beggs (1991); worked examples; Griffith & Wallis (1961) original for the bubble-rise chart |
| `orkiszewski_modified` | ✅ | Brill & Mukherjee (1999), Eqs. 4.80–4.84, where it is published |
| `aziz_govier_fogarasi` | 📗 | Brill & Mukherjee (1999), Brill & Beggs (1991); worked examples |
| `chierici` | 📗 | Brill & Mukherjee (1999); worked example |
| `beggs_brill`, `beggs_brill_palmer` | 📗 | Brill & Mukherjee (1999), Brill & Beggs (1991); worked examples |
| `mukherjee_brill` | 📗 | Brill & Mukherjee (1999) |
| `hasan_kabir` | ✅ | Hasan & Kabir (1988), vertical and deviated-well papers, and the 1989 erratum |
| `pearson` | ✅ | Griffith, Lau, Hon & Pearson (1973), MIT report; its worked example |
| `dukler`, `dukler_eaton`, `dukler_hughmark` | 📗 | Brill & Beggs (1991); worked example |
| `dukler_minami` | 📗 | Dukler part as above; Minami & Brill (1987) general holdup apud García et al. (2005) and Mathure (2010) |
| `eaton`, `guzhov`, `yocum`, `oliemans` | 📗 | Brill & Beggs (1991); worked examples |
| `lockhart_martinelli` | 📗 | Brill & Beggs (1991): curves, range of the fits, worked example |
| `olujic` | 📗 / ⚙️ | Region equations apud Awad (2007) and Moreno Quibén (2005); region boundary, holdup and Mach limit from the reference implementation only |

### Holdup methods (`liquid_holdup`)

| Method | Evidence | Checked against |
|---|---|---|
| `chawla` | ✅ | Chawla (1968, 1969): both charts |
| `lockhart_martinelli`, `eaton`, `dukler`, `hughmark`, `beggs_brill` | 📗 | Brill & Beggs (1991) |
| `minami_brill` | 📗 | Minami & Brill (1987) apud García et al. (2005), Mathure (2010) (general correlation; the wet-gas one is not implemented) |

### Fluid properties

| Property and method | Evidence | Checked against |
|---|---|---|
| Solution GOR / bubble point: `standing`, `lasater`, `vazquez_beggs` | 📗 | Brill & Beggs (1991); worked examples |
| Solution GOR / bubble point: `glaso`, `kartoatmodjo_schmidt` | 📗 | Glasø (1980) and Kartoatmodjo & Schmidt (1994) apud two university theses each (see the API references); the Kartoatmodjo & Schmidt separator correction in one |
| Oil FVF: `standing`, `vazquez_beggs` | 📗 | Brill & Beggs (1991) |
| Oil FVF: `glaso`, `kartoatmodjo_schmidt` | 📗 | Glasø apud two theses; Kartoatmodjo & Schmidt apud one |
| Oil compressibility: `trube` | ✅ | Trube (1957); Brill & Beggs (1991) Example 2.2 |
| Oil compressibility: `vazquez_beggs` | 📗 | Brill & Beggs (1991) |
| Dead-oil viscosity: `astm_d341` | ✅ | ASTM D341-17 |
| Dead-oil viscosity: `beal`, `beggs_robinson`, `glaso` | 📗 | Brill & Mukherjee (1999), Brill & Beggs (1991) |
| Dead-oil viscosity: `egbogah_ng` | 📗 | Egbogah & Ng (1990) apud two independent PVT references |
| Dead-oil viscosity: `egbogah_ng_pour_point` | 📗 | One reproduction of all constants (one constant corrected to it) |
| Dead-oil viscosity: `singh` | 📗 | Puttagunta et al. (1992) apud Miadonye & D'Orsay (2014) and Santos et al. (2021): equation and all three constants |
| Live-oil viscosity: `chew_connally`, `beggs_robinson` | 📗 | Brill & Beggs (1991); worked example |
| Undersaturated viscosity: `beal`, `vazquez_beggs` | 📗 | Brill & Beggs (1991) |
| Oil density vs temperature | ✅ | ASTM D1250-80 / API MPMS 11.1 |
| Gas: Lee et al. viscosity, pseudo-criticals, Wichert & Aziz | 📗 | Brill & Beggs (1991); worked examples |
| Gas: Dranchuk & Abou-Kassem z-factor | 📗 | Dranchuk & Abou-Kassem (1975) apud Londono et al. (2002) and Mahmud et al. (2018): all 11 constants |
| Water properties, surface tension | 📗 | Brill & Mukherjee (1999), Brill & Beggs (1991) |
| Emulsion viscosity (`woelflin`) | 📗 | Woelflin's (1942) medium-emulsion curve apud Hall (1992) and Silva et al. (2022); inversion at 60 % water from Brill & Beggs (1991) |
| Oil–water slip in traverses (`guzhov_litvinov`, `mukhopadhyay`) | ⚙️ | Originals not obtained (a Russian journal article and a Tulsa M.S. thesis); reference implementation only. The default `no_slip` needs no source |

### Wells and rod pump

| Item | Evidence | Checked against |
|---|---|---|
| Shiu & Beggs relaxation distance | ✅ | Shiu & Beggs (1980); its worked example |
| Flanigan hilly-terrain factor | 📗 | Brill & Beggs (1991) |
| Rod-pump simulator (damped wave equation, plunger and valve model) | 📗 | Takacs (2015), *Sucker-Rod Pumping Handbook*: predictive Example 4.12 (peak load, minimum load, polished-rod and hydraulic power, pump stroke within 2–5 %) and API RP 11L Examples 4.5–4.6 (plunger stroke and displacement within 2 %, peak load within 4 %; see below) |
| Gibbs wave-equation damping; rod–fluid damping | 📗 | Gibbs' coefficient c = π v_s ν/(2L) as Takacs (2015), Eq. 4.52; Lea (1991) as reproduced in the open literature |
| Default polished-rod motion (`CONVENTIONAL_UNIT_AVERAGE`) | ✅ | Laine, Cole & Jennings (1989), SPE 19724: all 13 average coefficients for conventional units and the Fourier form; with them the simulator also reproduces the conventional-unit examples above. `SurfaceMotion.harmonic` gives simple harmonic motion |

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
| Downward-flow pattern maps: smooth/wavy liquid Froude number 1.5, h_L/D = 0.35 for annular flow, droplet-atomisation stratified/annular boundary and turbulent-breakup dispersed-bubble line on slopes; falling-film annular flow, maximum-packing line with the bubble rise velocity and bubble flow in wide pipes in vertical downflow; near-horizontal model down to −10° | Barnea, Shoham & Taitel (1982), *Chem. Eng. Sci.* 37(5), both papers (inclined, Eqs. 1–6; vertical, Eqs. 1–21) |
| Hasan & Kabir model: flow-pattern transitions, rise velocities, distribution parameters, friction terms, entrainment and annular-flow equations; deviated wells (bubble/slug boundary × cos θ, Taylor-bubble velocity × √cos θ (1 + sin θ)^1.2) | Hasan & Kabir (1988), vertical-well Appendix and deviated-well Table 2, and the authors' 1989 erratum |
| Rod–fluid annulus damping model | Lea (1991), *SPE Production Engineering* 6(4), as reproduced in the open literature |
| Gibbs damping coefficient c = π a ν/(2L) with L the total rod length | Takacs (2015), Eq. 4.52; Gibbs' patent description |
| Rod weight with couplings (factor 1.0868 on the steel body weight) | Takacs (2015), Table 3.9 and Eq. 3.10 (9 % added at 487.5 lb/ft³): the same weight per length within 0.2 % |
| Rod-pump simulator: surface and pump cards, loads, polished-rod and hydraulic power, plunger stroke and displacement | Takacs (2015), Examples 4.5, 4.6 and 4.12 (`tests/rodpump/test_rodpump_published_examples.py`). Against the API RP 11L examples the minimum polished-rod load is 7–12 % lower: the wave equation gives a wider load range than the RP 11L chart correlation |
| Water formation volume factor (Gould), water viscosity (Van Wingen), brine-viscosity factor (fit to Frick's chart), gas solubility in water (Culberson & McKetta) with the salinity correction of Dodson & Standing, water surface tension (Hough et al.) | Brill & Mukherjee (1999), Appendix B |
| Beggs & Robinson and Glasø oil viscosities | Brill & Mukherjee (1999), Appendix B |
| Lasater charts, Standing, Vazquez & Beggs, Beal, Chew & Connally (to Rs = 1400 scf/STB), Trube charts, Katz dissolved-gas gravity and free-gas material balance, Baker & Swerdloff and gas–water surface tension, Lee et al. gas viscosity, gas pseudo-criticals and Wichert & Aziz, water viscosity and density | Brill & Beggs (1991), ch. 2; Examples 2.1–2.7 |
| Eaton et al., Dukler (Case II), Guzhov et al., Lockhart & Martinelli, Yocum, Oliemans, Hughmark, Beggs & Brill (horizontal): equations, curve fits and charts; Taitel & Dukler horizontal map; Flanigan's correction (superficial gas velocity) | Brill & Beggs (1991), *Two-Phase Flow in Pipes*, ch. 4–5; Examples 4.1–4.6 |
| Poettmann & Carpenter, Hagedorn & Brown, Duns & Ros, Orkiszewski, Aziz et al., Beggs & Brill: worked examples; Duns & Ros and Griffith & Wallis charts; Hagedorn & Brown ψ, Poettmann & Carpenter and Baxendell & Thomas charts (re-digitised); Shiu & Beggs relaxation distance | Brill & Beggs (1991), ch. 3 |
| Trube compressibility: procedure and Figs. 1–3 | Trube (1957); Brill & Beggs (1991), Example 2.2 |
| ASTM D341 viscosity–temperature equation, including the low-viscosity terms C–H | ASTM D341-17, Appendix X1 |
| Shiu & Beggs relaxation distance, both correlations (Set 1 reproduces the paper's example, A = 2085.7 ft) | Shiu & Beggs (1980), Table 2 |
| Griffith, Lau, Hon & Pearson ("Pearson"): slug/annular transition, slug and annular void fractions, friction with Thom's multiplier, drift coefficient and velocity-ratio charts | Griffith et al. (1973), MIT TR-81, Eqs. 2-5, Figs. 4 and 7, appendix example |
| Chawla method: two-phase parameter and its definitions, ε chart (re-digitised), holdup chart, validity limits | Chawla (1968), *Forsch. Ing.-Wes.* 34, Bild 12; Chawla (1969), *Chem.-Ing.-Tech.* 41, Abb. 1 |
| Griffith & Wallis Taylor-bubble coefficient C₁ (chart scale) and bubble slip velocity | Griffith & Wallis (1961) |
| Temperature correction of oil density (measured-viscosity methods): ASTM D1250-80 / API MPMS 11.1 crude-oil volume correction factor | The standard |
| Bibliographic details of about 40 references | Publisher and DOI registries |

## Being checked

| Area | Item |
|---|---|
| Griffith et al. ("Pearson") | Point-by-point digitisation of Thom's friction-multiplier chart (Fig. 6) |
| Olujić | Region boundary, holdup, roughness correction and Mach limit (not in the available reproductions); two constants on which the reproductions disagree |
| Hagedorn & Brown (CN_L above N_L = 0.1); Duns & Ros (F5–F7); Fancher & Brown; Dukler holdup and Guzhov friction-ratio chart edges | Chart digitisations differ by 5–10 % from the reproductions in Brill & Beggs (1991); to be settled against a second reproduction |
| Oil properties | Chew & Connally above Rs = 1400 scf/STB |
| Water properties | Finer digitisation of the gas-in-water solubility chart; one salinity conversion throughout |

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
- **Inclined downward dispersed bubbles** are also capped by the maximum-packing void
  fraction 0.52, a limit the inclined-flow paper does not state (it comes from the
  vertical-downflow paper).
- **Barnea's annular-flow transition** uses C = 0.046, n = 0.2 for the gas friction
  factor; the paper prints these values only for the liquid film.
- **Oliemans** uses the Lockhart & Martinelli holdup, which Brill & Beggs (1991) report
  worked best with the method; their worked example uses Eaton's holdup instead.
- **Pump displacement** is the plunger stroke relative to the pump barrel, so tubing
  stretch reduces it for unanchored tubing.
