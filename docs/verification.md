---
description: >-
  What each method of rodlift is checked against: published examples, exact solutions,
  reference data and other packages, with the differences found and the open items.
---

# Verification status

Every method in rodlift cites its original publication. The fluid properties, the flow
correlations, the pressure traverses and the rod-pump simulator are also checked against
a separately maintained reference implementation (see [Validation](validation.md)).
Agreement with a reference implementation shows that the code does what it is meant to
do; it does not by itself prove that each constant matches the printed paper. The
constants, equation forms and chart digitisations have therefore also been checked
against the original publications or, where those could not be obtained, against
published reproductions.

!!! note "Open items"
    A few parts could not yet be checked because their sources are not available. None
    of them concerns a default method; they are listed with their possible effect under
    [*Open items*](#open-items). A difference that a check found and the code still has
    is under [*Differences found*](#differences-found). Corrections are listed in the
    [changelog](changelog.md).

## Evidence by method

The strongest evidence each method has, from best to weakest:

- **✅ Original** — checked against the original publication.
- **📗 Reproduction** — checked against a book or paper that reproduces the method
  (cited *apud*), usually with a published worked example reproduced as a test.
- **⚙️ Implementation** — the original could not be obtained; the method agrees with the
  reference implementation and is physically consistent, but its constants
  or charts have not been checked against a publication.

The methods are also checked against the data of the reference implementation
([Validation](validation.md)), but for those with the mark **†** in the column
*Evidence*, for which there are none. Those that another open-source package has in the
same form are compared with that package as well
([Public cross-checks](#public-cross-checks)).

### Pressure-gradient correlations

| Method | Evidence | Checked against |
|---|---|---|
| `poettmann_carpenter`, `baxendell_thomas` | 📗 | Brill & Beggs (1991), charts re-digitised; worked example |
| `fancher_brown` | ✅ | Fancher & Brown (1963): the three GLR-band curves, friction-factor and abscissa definitions; chart nodes within digitising accuracy (typically 1–6 %) |
| `hagedorn_brown`, `hagedorn_brown_modified` | 📗 / ✅ | Brill & Mukherjee (1999), Brill & Beggs (1991); worked examples. Hagedorn & Brown (1965) on the page: the four groups, the abscissas of the three charts, the mixture viscosity and the gradient equation are those of the paper. Its three figures were compared with the chart tables, which differ from them by more than a figure can be read: see [*Differences found*](#differences-found) |
| `duns_ros` | 📗 | Brill & Mukherjee (1999), Brill & Beggs (1991) and Maurer Engineering (1994, F5–F7 and the low-Reynolds f1 curve "after Ros"); worked examples |
| `orkiszewski` | 📗 | Brill & Mukherjee (1999), Brill & Beggs (1991); worked examples; Griffith & Wallis (1961) original for the bubble-rise chart |
| `orkiszewski_modified` | ✅ | Brill & Mukherjee (1999), Eqs. 4.80–4.84, where it is published |
| `aziz_govier_fogarasi` | ✅ | Aziz, Govier & Fogarasi (1972) and their program listing (flow map, bubble and slug flow as one of the paper's two published slug options, transition); Brill & Mukherjee (1999), Brill & Beggs (1991) worked examples. The paper develops and tests single-phase, bubble and slug flow: mist flow is that of Duns & Ros on the paper's own map, and the method warns in it ([Scope and limitations](scope.md), *Mist flow of Aziz, Govier & Fogarasi*) |
| `chierici` | ✅ | Chierici, Ciucci & Sclocchi (1974): all equations (the bubble/slug boundary, slip velocity, acceleration, mist film and transition were corrected to it); Brill & Mukherjee (1999) worked example |
| `beggs_brill`, `beggs_brill_palmer` | 📗 | Brill & Mukherjee (1999), Brill & Beggs (1991); worked examples |
| `mukherjee_brill` | ✅ | Mukherjee & Brill (1985) on the page: the four flow-pattern transitions (Eqs. 6–9), the holdup equation and its 18 coefficients (Eq. 10, Table 1), the friction of bubble, slug and annular flow (Eq. 14, Table 2) and stratified flow (Eqs. 17–27). The order of the transitions is the flow chart of Brill & Mukherjee (1999), Fig. 4.19, and their Example 4.8 is reproduced. In stratified flow the paper leaves a choice, and prints a wall shear that is not that of its own Eq. 2; with little liquid in a descending pipe the result is not physical: see *Mukherjee & Brill, stratified flow* under *Modelling choices*. The one limit of the holdup, the no-slip holdup in uphill and level flow, is that of the program of the method, printed in Brill & Beggs (1991), Appendix A.1 |
| `hasan_kabir` | ✅ | Hasan & Kabir (1988), vertical and deviated-well papers, and the 1989 erratum. The Appendix gives the criteria of the flow patterns without an order: the two of bubbly flow are asked before that of annular flow (*Modelling choices*, below) |
| `pearson` | ✅ | Griffith, Lau, Hon & Pearson (1973), MIT report; its worked example |
| `dukler`, `dukler_eaton`, `dukler_hughmark` | ✅ / 📗 | Case II friction against Dukler, Wicks & Cleveland (1964) (Eqs. 27–31, 35); the holdup chart of `dukler` is not in that paper and is checked against its reproduction in Brill & Beggs (1991), which does not say how to read between its curves (*Modelling choices*); worked example |
| `dukler_minami` | ✅ | Case II friction as above; the general holdup of Minami & Brill (1987), checked against the paper (`minami_brill`, below) |
| `yocum` | ✅ | Yocum (1973): chart re-digitised from Fig. 7, and the Reynolds-number-controlled region above N_f² = 4 (Eqs. 8A, 9); Brill & Beggs (1991) worked example |
| `eaton`, `oliemans` | 📗 | Brill & Beggs (1991); worked examples. Eaton's friction chart against Fig. 4.1: its first point, the straight line to 7×10⁴ and the end of a curve |
| `guzhov` | 📗 | Brill & Beggs (1991), worked example; holdup equation also apud Carraretto et al. (2020), *Fluids* 5(3), 101 |
| `lockhart_martinelli` | 📗 | Brill & Beggs (1991): the four fits of the liquid multiplier against the chart (Fig. 4.7) at its two ends, X = 0.01 and 100, and falling to 1 with their own phase over its whole range; worked example. Beyond the chart: the form of Chisholm (1967), continuous with each fit at both ends, and the limits of each phase alone |
| `olujic` | 📗 / ⚙️ | Region equations apud Awad (2007) and Moreno Quibén (2005), which differ in three constants (rodlift follows Awad); region boundary, holdup, roughness correction and Mach limit from the reference implementation only |

### Holdup methods (`liquid_holdup`)

| Method | Evidence | Checked against |
|---|---|---|
| `chawla` | ✅ † | Chawla (1968, 1969): both charts |
| `lockhart_martinelli`, `eaton`, `dukler`, `hughmark` | 📗 | Brill & Beggs (1991) |
| `beggs_brill` | 📗 † | Brill & Beggs (1991) |
| `minami_brill` | ✅ | Minami & Brill (1987): the general correlation (Eq. 5) on the group of Eq. 1, checked on the page, and the holdup that Tables 1 and 2 print for fifteen of the runs of the paper, within 0.0005. The paper does not define the dimensionless numbers or the base pressure of the group: they are those of `eaton`. Also in García et al. (2005) and Mathure (2010). The wet-gas correlation of the paper (Eqs. 2 and 3) is not implemented |

### Fluid properties

| Property and method | Evidence | Checked against |
|---|---|---|
| Solution GOR / bubble point: `standing`, `lasater`, `vazquez_beggs` | 📗 | Brill & Beggs (1991), Example 2.1: Lasater's two charts (499 scf/STBO, for the 507 that the example computes from its readings and the 500 that it reads from a third chart) and Standing (552.0 for 552.9: the example has `p/18` where rodlift has `p/18.2 + 1.4`). Brill & Mukherjee (1999), Example B.1: Vazquez & Beggs (281 scf/STBO); the example printed on Standing's chart (Fig. B-5): the equation is 2 % below the reading |
| Solution GOR / bubble point: `glaso`, `kartoatmodjo_schmidt` | 📗 | Brill & Mukherjee (1999), each equation evaluated as printed beside rodlift: Glasø's bubble point (Eq. B-22: equal) and its inverse (Eq. B-10, with its numbers printed to five figures: within 0.02 %); Kartoatmodjo & Schmidt (Eqs. B-12, B-13 and B-29: within 0.08 %, where the monograph prints 11.289 for the 11.2895 of rodlift, and 460 for 459.67). Glasø (1980) and Kartoatmodjo & Schmidt (1994) apud two university theses each (see the API references); the Kartoatmodjo & Schmidt separator correction in one |
| Oil FVF: `standing`, `vazquez_beggs` | 📗 | Brill & Beggs (1991), p. 2-7 and Example 2.1 (Standing: 1.327, which is 0.6 % below the 1.335 that the example reads from the chart). Brill & Mukherjee (1999), Example B.1 with Table B-3 (Vazquez & Beggs: 1.197); the example printed on Standing's chart (Fig. B-9): the equation is 0.7 % above the reading |
| Oil FVF: `glaso`, `kartoatmodjo_schmidt` | 📗 | Brill & Mukherjee (1999), Eqs. B-21 and B-27, evaluated as printed beside rodlift (equal); Glasø apud two theses; Kartoatmodjo & Schmidt apud one |
| Oil compressibility: `trube` | ✅ | Trube (1957), Figs. 1–3 and Examples 1 and 2; Brill & Beggs (1991) Example 2.2 |
| Oil compressibility: `vazquez_beggs` | 📗 | Brill & Beggs (1991); McCain (1991, Eq. 11), who finds its values low at high pressure (see "Oil compressibility not below that of the gas-free oil" under Modelling choices) |
| Dead-oil compressibility (`dead_oil_compressibility`) | ✅ † | API MPMS 11.1-2004, Addenda 1 (Eq. 17) and 2 (the scaled compressibility factor; its worked examples reproduced to 12 digits); the metric form of API MPMS 11.2.1M as reprinted in ISO 9770:1989, Annex A (the two forms agree within 0.2 %). Beyond the densities of its data (681 to 934 kg/m³): 1.1 % below to 5.5 % above the mean compressibility of a gas-free bitumen of 1,018 kg/m³ between 0.1 and 10 MPa, from its densities measured at 19 to 125 °C (Saryazdi 2012, Table B-1) |
| Dead-oil viscosity: `astm_d341` | ✅ | ASTM D341-17; the lowest viscosity of its equation, 0.21 cSt (X1.4.2), below which a measured point is refused and a result is reported, and the highest, 2 × 10⁷ cSt, above which a measured point and a result are reported |
| Dead-oil viscosity: `beal`, `beggs_robinson`, `glaso` | 📗 | Brill & Mukherjee (1999): Example B.1 (Beggs & Robinson: 2.56 cp), and Eqs. B-36 (Beal's chart, as Standing wrote it) and B-38 (Glasø) evaluated as printed beside rodlift (equal); Brill & Beggs (1991); the temperatures of Beggs & Robinson's data, 70 to 295 °F, outside which it warns (Brill & Mukherjee, p. 110) |
| Dead-oil viscosity: `egbogah_ng` | 📗 | Egbogah & Ng (1990) apud two independent PVT references |
| Dead-oil viscosity: `egbogah_ng_pour_point` | 📗 | One reproduction of all constants (one constant corrected to it) |
| Dead-oil viscosity: `singh` | 📗 | Puttagunta et al. (1992) apud Miadonye & D'Orsay (2014) and Santos et al. (2021): equation and all three constants, for a point at 100 °F. A point at another temperature is rodlift's own use of the equation (it warns): the curve through the point, the lower of the two for a point measured above 100 °F, and the points that are on no curve, which are refused |
| Live-oil viscosity: `chew_connally`, `beggs_robinson` | 📗 | Brill & Beggs (1991), Example 2.6 (Chew & Connally: 1.02 cp for the 1.01 of the example, at the 530 scf/STBO that Examples 2.1 and 2.4 carry on); Brill & Mukherjee (1999), Example B.1 (Beggs & Robinson: 0.97 cp) |
| Undersaturated viscosity: `beal`, `vazquez_beggs` | 📗 | Brill & Beggs (1991); Brill & Mukherjee (1999), Eq. B-42 (Vazquez & Beggs), evaluated as printed beside rodlift (equal). The limit that `BlackOil` has for them: Kouzel (1965) apud Fotias et al. (2022), and the viscosities that Motahhari (2013) measured for oils without gas (see "Oil viscosity not above that of the gas-free oil" under Modelling choices) |
| Oil density vs temperature | ✅ | ASTM D1250-80 / API MPMS 11.1 |
| Gas: Lee et al. viscosity, pseudo-criticals, Wichert & Aziz | 📗 | Brill & Beggs (1991), Examples 2.5 and 2.7: the correction of Wichert & Aziz as the example writes it (ε = 23.8 for 10 % CO₂ and 10 % H₂S), Standing's curves within 0.5 % of what the example reads from the chart (663 psia and 422 °R), Lee et al. (0.0177 cp). For the sour gas of the example rodlift has z = 0.795, and the example 0.788 and 0.791: it corrects the pseudo-critical pressure that it reads for a gas of that gravity, and rodlift the one that it mixes from the hydrocarbons and the two other gases. Brill & Mukherjee (1999): Example B.1 (669 psia and 389 °R; 0.016 cp); the critical properties of N₂, CO₂ and H₂S of Table B-1 (those of rodlift, which has 493.1 psia for the 493 of the table) and the correction of Eqs. B-66 to B-68, in a gas with 20 % of each (within 0.05 %: rodlift has the gravities of the three gases to three figures) |
| Gas: Dranchuk & Abou-Kassem z-factor | 📗 | Dranchuk & Abou-Kassem (1975) apud Londono et al. (2002) and Mahmud et al. (2018): all 11 constants |
| Water properties, surface tension | 📗 | Brill & Mukherjee (1999), Brill & Beggs (1991): gas-in-water solubility re-digitised (11 × 8 nodes), one salinity conversion from the brine-density chart (Fig. 2.19, whose curve ends at 26 % of solids), brine-viscosity factor as printed (Fig. 2.33, to 24 %), with a warning beyond either end; Examples 2.3, 2.4 and 2.6 of Brill & Beggs for a water with 10 % of solids at 2,625 psia and 200 °F (gas in solution 9.4 scf/STBW for 9.1, viscosity 0.38 cp for 0.39, volume factor 1.028 for the 1.029 of the chart for pure water); the gas-oil surface tension of Example B.1 of Brill & Mukherjee within 6 % (8.9 mN/m for the 8.41 read from the charts there) |
| Emulsion viscosity (`woelflin`) | 📗 | Woelflin's (1942) medium-emulsion curve apud Hall (1992) and Silva et al. (2022); inversion at 60 % water from Brill & Beggs (1991) |
| Oil–water slip `mukhopadhyay` | ✅ | Mukherjee, Beggs & Brill (1981), the journal version of the thesis: Eqs. 18 and 20 (one exponent corrected to it) and the Froude number; the viscosity used in its Reynolds number is not yet confirmed (a page of the available copy is missing) |
| Oil–water slip `guzhov_litvinov` | ⚙️ | Original not obtained (a Russian journal article, whose bibliographic record and abstract were checked); constants from the reference implementation only. The default `no_slip` needs no source |

### Fluid properties beside McCain (1990)

McCain's *The Properties of Petroleum Fluids* (2nd ed., 1990) gives in its Appendix B the
equations behind its charts, and many are correlations that rodlift has. Each was written
as the book prints it and evaluated beside rodlift, with eight worked examples of the book
(`tests/pvt/test_mccain_1990.py`). Where the two are the same equation they agree to the
rounding of the arithmetic. Where they are not, the difference is given here, and nothing
in rodlift was changed for it.

| Property | McCain (1990) | rodlift beside it |
|---|---|---|
| z-factor, Dranchuk & Abou-Kassem | Eqs. B-10, B-11 (p. 510); Example 6-3 | The same equation and constants: the z-factor is its root to 10⁻⁹ over 0.2 ≤ ppr < 30, 1.0 < Tpr ≤ 3.0. Below Tpr = 1.0217, computed from these constants, an isotherm has three roots at some pressures and z jumps where the smallest ends (*Scope and limitations*); above it one root, and z continuous in the pressure (tested from 1.022, where the warning ends). At the state of the example it gives 0.856 for the 0.855 read from the chart |
| Range of that equation | p. 510 | The book adds "ppr < 1.0 for 0.7 < Tpr < 1.0". rodlift warns for every Tpr at or below 1.0, and returns the root of the equation there too |
| Pseudo-critical properties of a gas | Eqs. B-15, B-16 (p. 512), of Sutton; Example 6-3 | rodlift has Standing's curves. For the gas of gravity 0.818 of the example: 664 psia and 425 °R for 647 and 406, and with them z = 0.823 for 0.855 (−3.8 %) |
| Adjustment for CO₂ and H₂S, Wichert & Aziz | Eqs. 3-44, 3-45, B-17; Example 3-12 | The same, to the rounding of the arithmetic. Eq. B-17 gives 19.94 °R for the 19.9 of the example |
| Gas viscosity, Lee et al. | Eqs. B-26 to B-29 (pp. 514–515); Example 6-11 | Other constants (below). rodlift is 6.9 % below to 1.9 % above the equations of the book, 2.4 % away on average, for gravities of 0.55 to 1.0, 100 to 340 °F and 14.7 to 8,000 psia. In the example (0.0182 cp from two charts) the book's equations give 0.0183 and rodlift 0.0180 |
| Bubble point, Standing | Eqs. B-37, B-38 (p. 519) | The same, to 10⁻¹² |
| Oil formation volume factor, Standing | Eqs. B-47, B-48 (p. 522) | Another form of the equation (below): rodlift is 0.04 to 0.74 % above it |
| Oil compressibility, Vazquez & Beggs | Eq. B-49 (p. 522) | The same, to 10⁻¹² |
| Dead-oil viscosity, `egbogah_ng` | Eq. B-53 (p. 523) | The same, to 10⁻¹², from 10 °API up. Below 10 °API rodlift takes 11 °API with a warning (197 cp at 8 °API and 150 °F, where the equation gives 538 cp); the book gives the data of the equation as 5 to 58 °API |
| Viscosity of an oil with gas, Beggs & Robinson | Eqs. B-54 to B-56 (pp. 523–524) | The same, to 10⁻¹² |
| Viscosity above the bubble point, Vazquez & Beggs | Eqs. B-57, B-58 (p. 524) | The book writes the power with e and rounds two constants: 1.2 × 10⁻⁴ at most |
| Water formation volume factor | Eqs. B-62, B-63 (p. 525); Example 16-5 | rodlift has Gould's equation: 1.013 for the 1.022 of the example (−0.9 %), and from 1.05 % below to 0.45 % above the equations of the book over 100 to 300 °F and 1,000 to 5,000 psia |
| Brine density and the solids of a water | Eq. B-64 (p. 525), Fig. 16-8 (p. 449); Examples 16-6, 16-7 | rodlift goes from the gravity to the solids with one constant, 0.66: 7.02 % for the brine of the examples, which has 6.8 %. For the density of Eq. B-64 it finds 4.7 % more solids at 5 %, and 2.4 % less at 25 %. The curve of Fig. 16-8, which the equation fits, ends at 26.0 % and 75.1 lb/ft³ (measured on the page against its grid); rodlift warns above 26 % of solids, a gravity of 1.2071 |
| Methane in pure water | Eqs. B-65 to B-68 (p. 526); Example 16-8 | rodlift has the chart as a table. Its 64 points from 1,000 psia up are 9.5 % below to 10.1 % above the equations, which fit the chart "to within five percent"; 2.9 % away on average, and 50 within 5 %. In the example: 16.1 scf/STB for 15.7 |
| Correction of that solubility for solids | Eq. B-69 (p. 526); Example 16-8 | Within 0.6 % of the equation at 70, 100, 200 and 250 °F with 30 % of solids, and 4.0 % above it at 150 °F (0.260 for 0.250). In the example: a ratio of 0.733 for 0.74, and 11.8 scf/STB for 11.6 |
| Water viscosity | Example 16-11 (p. 458) | 0.467 cp for the brine of the example at 165 °F: 6 % above its 0.44 cp at atmospheric pressure, and 5 % below its 0.49 cp at 3,176 psia, since rodlift has no effect of pressure |

Two of these are equations with the same name and other numbers:

- **Lee, Gonzalez & Eakin.** The book prints `K = (9.379 + 0.01607 M) T^1.5 / (209.2 +
  19.26 M + T)`, `X = 3.448 + 986.4/T + 0.01009 M` and `Y = 2.447 − 0.2224 X`. rodlift has
  `(9.4 + 0.02 M) T^1.5 / (209 + 19 M + T)`, `3.5 + 986/T + 0.01 M` and `2.4 − 0.2 X`, as
  Brill & Beggs (1991) and Brill & Mukherjee (1999) print them. All three name the paper
  of 1966, which was not read.
- **Standing's oil formation volume factor.** The book prints `0.9759 + 12 × 10⁻⁵ F^1.2`,
  as Brill & Mukherjee (1999, Eq. B-15) do. rodlift has `0.972 + 0.000147 F^1.175`, the
  form of Brill & Beggs (1991), with the same `F`.

### Wells and rod pump

| Item | Evidence | Checked against |
|---|---|---|
| Shiu & Beggs relaxation distance (`shiu_beggs_relaxation_distance`) | ✅ | Shiu & Beggs (1980); its worked example |
| Laminar friction in an annulus (`annulus_friction_geometry`, used by `single_phase_gradient` through `PipeSection.inner_string_eccentricity`) | ✅ † | Brill & Mukherjee (1999), Section 2.5.1: Eq. 2.50 for a concentric annulus, Eqs. 2.52–2.55 for an eccentric one, with three corrections to the printed equations (`coth` for `cosh` and `1/(η₀ − ηᵢ)` in Eq. 2.53, `2e` for `2Ke` in Eq. 2.55), each given with its evidence in the function. Snyder & Goldstein (1965), Eq. 4c, for the third. A numerical solution of the flow agrees within 2 parts in 10⁴ for diameter ratios of 0.1 to 5/6 and eccentricities of 0.1 to 0.95; Fig. 2.6 of the monograph and Fig. 8 of the paper within the reading of the curves, except the paper's curve for a ratio of 5/6 beyond an eccentricity of about 0.7 |
| Temperatures along the sections of a well (`TemperatureProfile`: surroundings linear in vertical depth, Ramey's solution in each section) | ✅ | Shiu & Beggs (1980), Eqs. 2 and 4; Brill & Mukherjee (1999), Eqs. 2.104 and 2.113; the heat balance of each section checked numerically. The pipes of the reference data have one section |
| Flanigan hilly-terrain factor (`flanigan_factor`) | 📗 | Brill & Beggs (1991) |
| Rod-pump simulator (`simulate`: damped wave equation, plunger and valve model) | 📗 | Takacs (2015), *Sucker-Rod Pumping Handbook*: predictive Example 4.12 (peak load within 1 %; minimum load, polished-rod and hydraulic power and pump stroke within 3–5 %) and API RP 11L Examples 4.5–4.6, which give no damping (with a damping factor of 0.1: plunger stroke and displacement within 2 %, peak load within 4 %; the differences with three factors are under [*The examples solved by API RP 11L*](#the-examples-solved-by-api-rp-11l)). The numerical scheme is checked separately (`tests/rodpump/test_rodpump_grid.py`): by grid convergence on seven wells, with rod sections as short as 20 m and with up to 77 % of free gas at the pump intake (at the default grid the peak and minimum polished-rod loads are within 0.4 % and 1 % of their values at four times the points, the plunger stroke within 0.007 %, and the error of the whole card falls in proportion to the time step); and against the analytical solution of the diagnostic model, Gibbs & Neely's Fourier series, which returns the simulated pump card from the simulated surface card within 0.06 % of the fluid load (RMS) and 0.001 % of the plunger stroke. The pump chamber has its own tests (`tests/rodpump/test_pump_chamber.py`): the volume of its fluid against Takacs (2015), Eq. 6.44 (the free gas admitted follows the gas law, and none of it dissolves while the valves are closed) and against the fluid's own properties at the intake; the mass in the chamber is constant while both valves are closed; the liquid rate is the liquid that comes in through the standing valve; and a pump whose chamber cannot be compressed to the discharge pressure delivers nothing (the comparison of Takacs' Sec. 3.2.6.3.1, there for gas alone). A pump that fills partly (`fillage`, `tests/rodpump/test_pump_fillage.py`) is checked on the sample case of Takacs (2015), Sec. 6.4.2.3.1 (p. 481 and Fig. 6.33): a plunger of 2 in, half full of a liquid that does not compress, under a gas of gravity 0.6. For its five intake pressures, 10 to 400 psi, the plunger is within 0.3 in of where Eq. 6.44 has it in the 144 in of its stroke, at every pressure of the gas, with the deviation factor that the handbook gives (Papay's, its Eq. 2.28, checked on its Example 2.7); the travelling valve opens at 88.4 in at 400 psi, where the handbook reads 87.5 in and its equation gives 88.7 in, and 0.4 in above the liquid at 10 psi ("about 0.5 in"); and in a whole run the load on the plunger is that of Eq. 6.45 (3,770 and 4,995 lb) and leaves the rods where the volume law says. The gas of the fillage is gas at the intake by the public `z_factor` and `gas_fvf`, of the gravity of the free gas there and, where none is free, of the first gas that is free at a lower pressure: the limit of the fluid model's free-gas gravity as the free gas goes to none, held on five fluids and by a property test, and read from the fluid model a millionth below the pressure of the first free gas of ten fluids (with water, which holds part of the gas, with non-hydrocarbon components and with a PVT table). On the two sides of that pressure the chamber and the GOR that goes up the tubing are the same within a part in 100,000 for nine of those fluids and within a part in 10,000 for any fluid (a property test), and the surface card of a run within 0.01 % of the range of its loads. A fillage of 1 changes no bit of a run, the liquid delivered is the fillage's part of the liquid of the volume taken in for any fluid and pump (a property test), and the tubing has that gas as more gas of the fluid. A tubing that its traverse computed as gas says so, with the length: in the well of the tests the discharge pressure is 11.9 MPa at a fillage of 0.0014 and 1.14 MPa at 0.0013, where all of the tubing is computed so. The travel of the plunger below its position at rest is checked on an unloaded string in harmonic motion, against the analytical solution of the damped wave equation, (S/2)(1/\|cos kL\| − 1) at each end of the stroke (within 0.006 %; Coberly's formula, Takacs' Eq. 4.14, is its leading term), and a run whose plunger passes the standing valve has the cards of the same pump with the valves further apart by the distance passed |
| Gibbs wave-equation damping, rod–fluid damping (`damping_coefficients`) | 📗 / ✅ | Gibbs' coefficient c = π v_s ν/(2L) as Takacs (2015), Eq. 4.52. The rod–fluid term against Lea (1991), Appendix A, on the page: its two factors are the shear stress of Eq. A-12 with the pressure term of Eq. A-9, exactly; the mean velocity of the fluid on each stroke is that of Eqs. A-7a and A-7b; and for the example of the paper the drag on the rods vanishes on the upstroke at a plunger of 2.34 in. ("almost zero" at 2.33 in., p. 422). The coefficients of its Appendix B (Eq. B-5) are not reproduced: they add the couplings, the pressure on the plunger and the plunger in its barrel, with data that the paper does not print |
| Pumping-unit kinematics (`PumpingUnit`): position, torque factor, top/bottom crank angles, velocity, acceleration | ✅ † | API Spec 11E (1994), Appendices B–D; Svinos (1983), SPE 12201; Takacs (2015) Examples 3.16 and 3.17 (every column of Exhibit 3.7 within half a unit of the last printed digit) and Example 4.12 end to end (peak load within 0.5 %). Takacs' reproduction of Svinos needs sign corrections for Class III units, and its acceleration-from-torque-factor formula is incomplete; rodlift checks both against the exact derivatives of the position |
| Diagnostic analysis (`diagnose`, `estimate_damping`) | ✅ † | Gibbs & Neely (1966) Eqs. 1–8 (Fourier method, written as a transfer of harmonic amplitudes); Everitt & Jennings (1992) Eq. 3 (finite differences, stability limit Eq. 9) and the energy balance of their Eq. 10 / Fig. 12. Exact damped-wave solutions; a string at rest; rigid-rod limit; energy conservation without damping; round trips through `simulate` for uniform and tapered strings (both methods agree to 0.2 % of the fluid load; the residual is the predictive model's time step and shrinks with it); the load envelope in the form of that of `simulate` (two points at a change of diameter, the top rod at the surface): in 5,334 random wells of one to four sections, with tapers and sinker bars, simulated and then diagnosed with either method, the stress loading of each section agreed with that of the simulated envelope within 1.2 points. The effective load at the pump end, zero while the travelling valve is open, comes out below zero by the error of the diagnosed card: at most 2.4 % of the fluid load in the wells that lift more than 100 kPa, on cards with a time step of 5 ms or less (10 % at 10 ms). The compression check of a diagnosed card allows for 3 % of the fluid load: of the 4,865 wells whose simulated envelope has no compression, one diagnosed card is in compression, that of a pump that lifts 7 kPa against a fluid load of 23 N; of the 735 sections in compression in the simulated envelopes, 220 are not reported on the diagnosed card, all but five of them shallower than 3 % of the fluid load (a property test checks random wells); the warning for a surface card that is not one whole cycle, measured on the cards of five simulated wells and on six computed motions (three beam units, a harmonic motion, one of two harmonics and a long-stroke unit): none of 229,824 whole cards of 8 to 5,000 points was reported, and three of 1,216,000 whole cards of 24 to 3,000 points with 0.1 to 10 mm of noise in the position; every one of 2,088,895 cards of a beam unit or of a harmonic motion, of 50 points or more, that had lost its last 3 to 30 % was reported (property tests draw more of each kind), and the Notes of `diagnose` say what the check does not see; damping recovered within 3 %; Everitt & Jennings Case 1 (pump stroke and fluid load read off their Fig. 4). The published cards are figures only. Refinements over the printed scheme (periodic time series, central damping difference, second-order end formulas) are documented in the module |
| Reading a pump card (`read_pump_card`) | ✅ † | Gibbs (2012) Eqs. 4.4, 4.18a, 4.19 and 4.20 with the numbers of his Example 4.5, read on the pages (pp. 167-170): 94.1 in, 56.9 in and 1,986 lb on a 1.5 in pump under 2,050 psi give 926 psi and, with his deviation factors of 0.795 and 0.685, a gas stroke of 23.7 in and a liquid stroke of 33.2 in. The two pressures are gauge pressures, with which the book writes Eq. 4.19 (its Eq. 4.3, on the same page, adds 14.65 psi to the 2,050), and the function takes absolute ones: a card of those strokes and that load, read under 2,050 + 14.65 psi, gives the 926 psi above the 14.65 and, with the deviation factors of rodlift (0.788 and 0.652), 22.6 and 34.3 in. Takacs (2015), the sample case of Sec. 6.4.2.3.1 (pp. 481-484), on cards made from his Eqs. 6.44 and 6.45 with the deviation factors of rodlift: the fluid loads of 3,770, 4,398, 4,869 and 4,995 lb at 400, 200, 50 and 10 psi, and the largest, 5,027 lb; the liquid at 72 in of the stroke of 144 in, wherever on the compression the valve is read; the valve of the card of 400 psi at 88.4 in, where the handbook reads 87.5 in; gas interference at 400 psi (a fluid load of 0.75 of the largest) and a fluid pound at 10 psi (0.994). Cards of `simulate` at fillages of 1 to 0.3, with water and with oil and gas, tubing anchored and not: the intake pressure of the run to nine digits and its plunger stroke to twelve, the lower load line on the buoyancy line, the stretch of the tubing (Takacs Eq. 6.36; Gibbs Eq. 3.42), and the liquid of the run within 0.8 % (water) and 1.6 % (oil and gas) with the distance between the valves of the run, the chamber of the reading being then that of the simulator; the two liquid strokes, with that distance and without it, differ by the gas that stays between the valves, to the rounding. The limit of a fluid pound as an intake pressure: the class changes at 2 % of the discharge pressure, a pumped-off well of 300 m reads as gas interference and a pump with the free gas of its own fluid alone, at 0.2 MPa under 11 MPa, as a fluid pound. Through `diagnose`, by either method: within 0.02 % where the run has next to no damping of the rods in the fluid; with it, a fluid load 0.6 to 1.1 % too large and an intake pressure 0.06 to 0.11 MPa too low; and 1.7 % and 0.15 MPa for each 0.01 between the damping factors of the run and of the diagnosis; a card diagnosed with four times the damping of its run is refused as one that gives work to the rods. Properties: the same reading to the last bit wherever the card begins, also where the plunger comes to its lowest position several times; loads, discharge pressure and stiffness of the tubing doubled; twice the points within a step of the card; any two lists of numbers are read or refused; the card of tubing that stretches is not reported as longer in the barrel than the travel of the plunger, and is shorter wherever that stretch is more than its points are apart at the two ends of the travel; and the gas law of one mixture between the valves, with any distance between them. Loads far beyond a load line: a full pump drawn by hand, with one load and with three, 1.05 to 1.1 fluid loads beyond a line within its last tenth or in the middle of the rise, and the forty cards of `simulate`, with loads 1.1 to 30 fluid loads beyond a line, are read as the card without them, to the last bit, and the reading says what it left out (with tubing that is not anchored up to 1.5 fluid loads, the card being refused with 3); on a card whose two tenths are more than eight times their ranges apart, the points that hold less than half of either tenth take any loads, and each line stays between the loads of its tenth that were not changed; the lines are those that the middle of all the loads gives wherever the reading does not say otherwise; and no card that the gas law draws, with any space between the valves and a valve that opens anywhere or not at all, is read without the ends of the range of its loads, nor are three runs of `simulate` that do not pump, nor the cards of four runs whose valve opens next to the last twentieth of the fall, as simulated and as `diagnose` computes them. What the rule cannot tell is held too: a card whose load comes off in two steps, the second over a third of the last tenth of the fall, is read with the first step as its lower line, and the reading says that its fluid load is too small if the loads that it left out are a line. The limits that the texts state, each from both sides: a pump read as full from a fillage of 0.95, a card without area below 0.001 of its rectangle, a load that comes back looked for down to the last tenth of the fall and against the middle of the two load lines, loads far beyond a line left out from less than half of the way of a tenth, from tenths more than eight times their spreads apart and from a middle of all the loads within an eighth of the way of a median, and a stroke reported as longer than the travel from what the points of the card are apart at its two ends (on a card of straight lines, from the depth at which the tubing stretches that much; on a card with one point at each end, the same from whichever of its points the card is given; and on a card of forty points, which lacks the report from three of the ten points at which the count of its points can begin). The load lines, the opening of the valve at the first load of the fall on the lower line, the chamber as one mixture between its valves, the strokes and the fillage of tubing that is not anchored as those of the card referred to the barrel (the difference of the two extreme positions as given is `plunger_travel`, the gross stroke of Gibbs's Eq. 3.42) and the limits of the conditions are rules of rodlift, not of the books ([Scope and limitations](scope.md)) |
| Plunger slippage (`plunger_slippage`, `plunger_clearance`) | ✅ † | Patterson & Williams (1998) p. 187, Patterson et al. (2000) and (2007) Eq. 1, checked on the page; Takacs (2015) Example 4.13, Table 4.2 (catalogue, 2000 and 2007 columns within the printed digits); the 2007 test-well data of their Table 1 (within the paper's stated error band, −20 % to +12 % for the 2 in pump); the 2007 equation reduces to the 2000 one at 6.6 strokes/min. Laminar theory: the exact concentric-annulus solution, Tao & Donovan's eccentricity factor (2.5 when fully eccentric) and Rowlan, McCoy & Lea's (2012) constants 83,745 and 0.11655 (within 0.03 %); the 1978 catalogue formula (1.006×10⁶, apud Takacs Eq. 4.85) is the concentric case. Takacs' Table 4.2 prints the modified Robinson–Reekstin column about 3.9 times below his own Eq. 4.86; rodlift follows the equation, which is Patterson & Williams'. Slippage in the delivered rate (`rod_pump_operating_point`): the leaked liquid fills part of the barrel in place of fluid from the well, Takacs (2015) Eq. 4.91 and Example 4.14 (88 % with the leak, 96 % without, exactly); the slippage of an operating point by the laminar method is that of Rowlan, McCoy & Lea's equation with the stroke of the plunger of the simulation (within 0.05 %) |
| Inflow performance (`rodlift.inflow`) | ✅ † | Vogel (1968) Eq. 1 and his example (162 and 146 B/D); Standing (1970) Eq. 1 and his flow-efficiency curves (FE = 0.6 example, the FE = 0.7 and 1.3 tables within the chart reading); Fetkovich (1973) Eq. 4 and Table 1 (well 3 within 1.5 %); Wiggins (1994) Eqs. 1–2; Takacs (2015) Examples 2.13–2.15 (productivity index, Vogel, and Brown's composite curve, every printed value within rounding up to the maximum oil rate; beyond it the slope is that of the curve where it ends, 8.40 psi/bpd where Eq. 2.59 takes a secant and prints 8.22, and the pressure at 820 bpd is 252 psi where the book prints 256); Takacs' Cases Two and Three solved by iteration; the composite curve reduces to the generalized Vogel curve without water and to a straight line with water only; Darcy's radial productivity index matches the field constant 0.00708. Brown's (1984) composite method apud Takacs |
| Nodal analysis (`rodlift.nodal`) | ✅ † | Procedure of Mach, Proaño & Brown (1979), Brown & Lea (1985), and for rod pumps Schmidt & Doty (1989) (node at the pump intake). Exact intersection of straight-line curves; highest crossing of an outflow curve that first falls and then rises; the maximum rate for a well whose inflow curve is above its outflow curve from a low rate up to that rate, at any number of rates scanned (a property test); the search at any size of its rates and with any tolerance that it takes, down to the distance between two floats (a property test: the outflow curve at no more than 75 rates beyond the scan, and `"ok"` only where the curves agree as the tolerance asks), and the same search, digit for digit, with the rates 2⁹⁰⁰ times larger or smaller; a rod-pump operating point reproduced by an independent simulation at its intake pressure; a pumped-off well at the fillage at which its pump delivers what the reservoir supplies at the lowest intake pressure, within the tolerance asked, in real runs and, with a stand-in for the simulator, for any behaviour of the pump (a property test: at most 31 simulations, and no fillage where the delivery jumps past the supply, where the well would flow through the pump, where the simulator refuses the fillages next below those that deliver more, or where a pump that does not pump meets a reservoir that supplies next to nothing). Stock-tank liquid of a displaced volume with free gas (`surface_liquid_rate`, `free_gas_fraction`): Takacs (2015) Eq. 4.92 and Example 4.15 (58.9 % with the example's own fluid properties; 60.3 % with rodlift's, whose solution gas at 314.7 psia is 39.6 scf/STB against the example's 34.5 at 300 psi) |
| Gearbox torque and counterbalance (`gearbox_torque`, `torque_analysis`, `permissible_load`, `max_moment_from_cbe`, `optimum_counterbalance`) | ✅ † | API Spec 11E (1994), Appendices B–E; Gibbs (1975), Eqs. 1 and 10 and Tables 1–2 (torque factors of a second unit and the complete torque analysis, every row within table rounding); Takacs (2015) Eq. 4.99, Example 4.18 articulating inertia (Fig. 4.29), air counterbalance as in API Appendix D. The phase-angle term is `sin(θ + τ)` as API's worked numbers require (its Eq. E-11 and Takacs' copy print `sin(θ − τ)`). Permissible-load envelope (Gault) apud Takacs (2015) |
| Modified Goodman diagram (`goodman_allowable_stress`, `rod_string_loading`) | ✅ † | API RP 11BR (8th ed., 1989), Section 4: formula 2 and Fig. 4.1, checked on the page, and the example of paragraph 4.4 (30,938 psi, and its load on four sizes of rod). The high-strength and premium-connection variants (Eqs. 3.22–3.23), the grade strengths (§3.5.2.3) and Brown's service factors (Table 3.14) are as Takacs (2015) gives them; his Eq. 3.21 is the formula of the API; Example 3.8 (36,000 psi; slimhole derating fails the section) and every taper of Exhibits 3.3–3.6 (allowable stress within 1 psi, actual service factor of Eq. 3.43 and Neely's modified stress within the printed digits); line intercepts and apexes exactly |
| Pumping-unit ratings (`parse_unit_designation`, `critical_pumping_speed`, `reducer_rating_speed`, `check_pumping_unit`) | ✅ / 📗 † | API Spec 11E (1994) Table 2 designations and §4.4.3 rating speeds (the 1824 size, printed there as 1,842,000 in-lb, follows the standard's size tables); Takacs (2015) §3.7.4 and Example 3.15; critical speed Eq. 5.4 with its three constants (from a manufacturer's catalogue, apud Takacs), consistent with Byrd's Table 5.5 (same N·√S law, C = 0.735–0.755); Example 4.12 end to end (peak polished-rod load at 86 % of the 21,300 lbf structure rating, the balanced conventional unit torque-overloaded as Takacs finds) |
| Pump intake pressure from a fluid level (`pump_intake_pressure`, `gas_column_pressure`, `annulus_void_fraction`) | ✅ / 📗 † | Static gas column: Takacs (2015) Eqs. 2.47–2.48 and Examples 2.10–2.11 (within 0.2 psi), the gas-chart Examples 6.2 and 6.3 (within chart reading); intake pressure: Takacs Examples 4.23 and 6.10 (Example 6.10's printed sum omits the casinghead pressure; with it, 889.5 psi, matched within 1 psi). Gassy liquid column: Hasan, Kabir & Rahman (1988) Eqs. 27–29 checked on the page (the bubbly/slug transition of about 0.4 ft/s for air–water, the fitted 0.793 ft/s constant), and their field example (Table 2) within 2 % with an assumed gas gravity, temperatures and tubing size, which the paper does not give |
| Default polished-rod motion (`SurfaceMotion`, with `CONVENTIONAL_UNIT_AVERAGE`) | ✅ | Laine, Cole & Jennings (1989), SPE 19724: all 13 average coefficients for conventional units and the Fourier form; with them the simulator also reproduces the conventional-unit examples above. `SurfaceMotion.harmonic` gives simple harmonic motion |

## Public cross-checks

The reference implementation is not public. Where another open-source package has a
method in the same form, the tests of
[`tests/crosscheck/`](https://github.com/andrefellipe/rodlift/tree/main/tests/crosscheck)
compare rodlift with it, on random states over the ranges that each test names. Anyone
can run them:

```bash
uv run --group crosscheck pytest tests/crosscheck
```

The packages are [fluids](https://github.com/CalebBell/fluids) (MIT licence),
[neftpy](https://github.com/unifloc/neftpy) (BSD 3-Clause) and
[petropt](https://pypi.org/project/petropt/) (MIT), in the versions of `uv.lock`: 1.3.1,
0.2 and 1.0.1 when the checks were written. They are the work of other authors. These
tests use only packages under a permissive licence; a package under the GPL is compared
apart from them ([below](#a-package-under-the-gpl)), and so is one that is not on PyPI
([further below](#a-package-installed-from-its-repository)).

| Method | In rodlift | Compared with | Largest relative difference that the test accepts |
|---|---|---|---|
| Friction factor: Colebrook's equation, above a Reynolds number of 2100 and below a relative roughness of 0.05 | `moody_friction_factor` | fluids: `friction_factor` (Clamond's iteration) and `Colebrook` (a closed form, or a search on the equation where that form overflows) | 10⁻¹² and 10⁻¹⁰ |
| Beggs & Brill, pressure gradient in a horizontal pipe: the revised map of flow patterns, the holdup of each pattern and of the transition, the two-phase friction factor, the acceleration | `pressure_gradient(method="beggs_brill_palmer")` | fluids: `Beggs_Brill` | 10⁻¹⁰ |
| Beggs & Brill, liquid holdup in an inclined pipe, uphill and downhill: the inclination factor | The same, its holdup divided by the factor of Payne et al. | fluids: `Beggs_Brill`, the holdup taken from two of its pressure drops in laminar flow | 0.001 in the holdup: two printed constants (below) |
| z-factor of Dranchuk & Abou-Kassem, at a pseudo-reduced temperature above 1.022 (neftpy: above 1.05, below which it holds the temperature at 1.05) and up to 3, and a pseudo-reduced pressure from 0.01 to 30 | `z_factor_dranchuk_abou_kassem` | neftpy: `unf_zfactor_DAK` (bisection in z); petropt: `dranchuk_z_factor` (Newton's method in the density) | 10⁻⁹ |
| Gas density at a given z-factor | `gas_density` | neftpy: `unf_rho_gas_z_kgm3` | 10⁻⁹, at the same molar mass (below) |
| Gas viscosity of Lee, Gonzalez & Eakin | `gas_viscosity_lee` | neftpy: `unf_mu_gas_Lee_z_cP` | 10⁻⁸, at the same molar mass |
| Bubble point of Glasø, with standard pressure where it is less, and the solution gas-oil ratio as its inverse | `bubble_point_pressure`, `solution_gor` | neftpy: `unf_pb_Glaso_MPaa` | 10⁻¹⁰ and 10⁻⁹ |
| Bubble point of Standing, above 14.7 psia | `bubble_point_pressure` | petropt: `standing_bubble_point` | 10⁻¹⁰ |
| Solution gas-oil ratio of Standing | `solution_gor` | petropt: `standing_bubble_point`, which gives back the pressure, and `standing_rs` | 10⁻¹⁰, and 1.5 × 10⁻⁴: a rounded exponent (below) |
| Oil formation volume factor of Standing and of Glasø | `saturated_oil_fvf` | neftpy: `unf_bo_saturated_Standing_m3m3`, `unf_bo_saturated_Glaso_m3m3` | 10⁻¹² |
| Oil compressibility of Vazquez & Beggs | `oil_compressibility` | neftpy: `unf_compressibility_oil_VB_1Mpa` | 10⁻⁹ |
| Oil viscosity of Beggs & Robinson, without gas and with it | `dead_oil_viscosity`, `live_oil_viscosity` | neftpy: `unf_viscosity_deadoil_Beggs_cP`, `unf_viscosity_saturatedoil_Beggs_cP` | 10⁻¹⁰ |
| Oil viscosity above the bubble point, Vazquez & Beggs, up to three times the bubble point | `undersaturated_oil_viscosity` | neftpy: `unf_viscosity_undersaturatedoil_VB_cP` | 5 × 10⁻⁵: rounded constants (below) |

Where a difference is not that of rounding, or a test leaves some flows out, the two
packages follow different rules:

- **Two printed constants of Beggs & Brill.** rodlift has 0.333 in the inclination factor
  and 1.938 in the liquid velocity number, as Brill & Mukherjee (1999) print them
  (Eq. 4.116 and p. 30). fluids has one third and the value that follows from the units,
  1.93773. As printed, the two constants move the holdups that the test compares by up
  to 0.00054 and 0.00033. With the values of fluids put into a copy of rodlift, the
  holdups of 74,000 random inclined flows agreed with those of fluids to 4 × 10⁻¹³.
- **Holdup factors of Payne et al.** `beggs_brill_palmer` multiplies the holdup of an
  inclined pipe by 0.924 uphill, where it does not take it below the no-slip holdup, and
  by 0.685 downhill. fluids does not: the holdups are compared before the factor, and the
  pressure gradients in a horizontal pipe, which has no factor.
- **A holdup above 1.** In a slow flow with much liquid the holdup equations of Beggs &
  Brill give more than 1 for a horizontal pipe. rodlift holds the holdup at 1, and fluids
  goes on with the value. These flows are left out.
- **Laminar flow.** The friction factor is 64/Re up to a Reynolds number of 2100 in
  rodlift and of 2040 in fluids. Flows between the two are left out.
- **Critical flow.** rodlift holds the kinetic-energy group of Beggs & Brill at 0.95 and
  reports critical flow; fluids has no such limit. These flows are left out.
- **Two limits that overlap.** For a no-slip holdup of 0.0100 to 0.0101 at a Froude
  number near 79, the published limits of the transition and of the distributed pattern
  both hold. rodlift takes the distributed pattern there and fluids the transition, and
  the pressure gradients were 7 % apart in the one flow of a trial that fell there. These
  flows are left out.
- **One phase.** With a no-slip holdup of 0.001 or less, or of 0.999 or more, rodlift
  takes the flow as that of one phase, whatever the method. These flows are left out.
- **The molar mass of air.** 28.97 g/mol in rodlift and 28.966 in neftpy: 0.014 % in the
  density of a gas of the same specific gravity. The gas density and viscosity are
  compared at the same molar mass.
- **The exponent of Standing's solution gas-oil ratio.** The correlation is written for
  the bubble point, with the gas-oil ratio to the power 0.83. rodlift inverts it with the
  power 1/0.83 = 1.204819, and petropt with 1.2048: its ratio is lower by up to 0.014 %.
- **The exponent of Vazquez & Beggs' viscosity.** rodlift has it as
  `2.6 p^1.187 10^(−3.9e-5 p − 5)` and neftpy as `2.6 p^1.187 exp(−11.513 − 8.98e-5 p)`,
  with p in psia: one expression with its constants rounded in two ways, up to 0.0075 %
  apart, which is 0.0044 % of the viscosity at three times the bubble point.

Not compared:

- **Hagedorn & Brown.** None of the three packages has it. Two others under the Apache
  License 2.0 have it, and they are not compared:
  [PressureDrop.jl](https://github.com/jnoynaert/PressureDrop.jl) 1.0.7, in Julia, whose
  `HagedornAndBrown` gives the pressure drop of one segment of pipe, and ResX
  ([below](#a-package-installed-from-its-repository)), whose `hagedorn_brown_gradient`
  computes the fluid at the state with its own correlations and takes a surface tension
  of 30 dyn/cm. Both have the first two modifications of `hagedorn_brown_modified`, the
  bubble flow of Griffith & Wallis and a holdup no lower than the no-slip holdup, and no
  term of acceleration. Both read the three charts from fitted curves, where rodlift
  interpolates tables of points of the curves. A difference from rodlift would be one of
  the fits, and for ResX one of the fluid, before it would be one of the method.
- **`beggs_brill`.** fluids has the revised map of flow patterns and the friction factor
  of the pipe as it is, which are those of `beggs_brill_palmer`; the original map and the
  smooth-pipe friction factor of `beggs_brill` have no counterpart in it.
- **Other forms of a correlation.** Standing's oil formation volume factor in petropt
  (another published form of it), Standing's bubble point and solution gas-oil ratio in
  neftpy (restated in metric units, with rounded constants), its pseudo-critical
  properties (rounded: 1.6 % in the pressure), its second forms of the viscosities of
  Beggs & Robinson and of Lee et al., and the Lockhart & Martinelli of fluids (Chisholm's
  constants, where rodlift has fits of the original curves).

### A package under the GPL

[pyResToolbox](https://github.com/mwburgoyne/pyResToolbox) (GPL-3.0-or-later), the work
of another author, has some of the same methods. It is compared in
[`crosscheck_gpl/`](https://github.com/andrefellipe/rodlift/tree/main/crosscheck_gpl),
which is not in the distributions of rodlift: the package is not a dependency, it is not
in `uv.lock`, and a workflow of its own installs it for the run, every week. Only its
public functions are called. The version was 3.10.2 when the checks were written, and
they pass with its compiled functions and with those in Python. To run them:

```bash
uv pip install -r crosscheck_gpl/requirements.txt
uv run --no-sync pytest crosscheck_gpl
```

| Method | In rodlift | Compared with | Largest relative difference that the test accepts |
|---|---|---|---|
| z-factor of Dranchuk & Abou-Kassem, at a pseudo-reduced temperature above 1.05 and up to 3, and a pseudo-reduced pressure from 0.01 to 30 | `z_factor_dranchuk_abou_kassem` | `gas.gas_z`, given the pseudo-critical properties (Newton's method in the density, to a step of 10⁻⁶) | 10⁻⁵; 2.1 × 10⁻⁶ was the most in a trial of 4,000 states. Not below 1.05, where pyResToolbox warns and, near the critical point of the equation, stops short of the root |
| Gas viscosity of Lee, Gonzalez & Eakin | `gas_viscosity_lee` | `gas.gas_ug`, given the z-factor | 9 % below to 3 % above: another set of constants (below) |
| Bubble point of Standing, above 14.7 psia | `bubble_point_pressure` | `oil.oil_pbub` | 10⁻¹⁰ |
| Solution gas-oil ratio of Standing | `solution_gor` | `oil.oil_rs`, given the bubble point of the correlation | 10⁻¹⁰ |
| Oil formation volume factor of Standing, at 1 or above | `saturated_oil_fvf` | `oil.oil_bo`, below the bubble point | 10⁻¹² |
| Oil viscosity of Beggs & Robinson with its gas, above 0.01 cp | `dead_oil_viscosity`, `live_oil_viscosity` | `oil.oil_viso`, below the bubble point | 10⁻¹⁰ |
| Productivity index of radial flow | `radial_productivity_index` | `oil.oil_rate_radial` | 0.027 % above, within 10⁻⁶: a rounded constant (below) |
| Vogel's curve, and a straight line above the bubble point with Vogel's curve below it | `VogelIPR`, `CompositeIPR` without water | `oil.oil_rate_radial` with its Vogel option | 10⁻⁹ |

- **Two sets of constants of Lee, Gonzalez & Eakin.** rodlift has the rounded set (9.4,
  0.02, 209, 19, 3.5, 986, 0.01, 2.4, 0.2) and pyResToolbox the set that McCain (1990)
  gives in *The Properties of Petroleum Fluids* (Eqs. B-26 to B-29). With McCain's
  constants at rodlift's density of the gas, the test gets the number of pyResToolbox to
  10⁻⁵. Between the two sets, rodlift was 7.9 % below to 2.1 % above in a trial of
  6,000 gases with a specific gravity of 0.56 to 1.2, at 290 to 420 K and 0.3 to 40 MPa;
  the largest differences are those of a heavy gas at a high density, and below
  100 kg/m³ rodlift was 2.9 % below to 2.1 % above.
- **The constant of the productivity index.** pyResToolbox has the constant of the
  oil-field form rounded to 0.00708, and rodlift has SI units throughout: 0.0070819 in
  those units, 0.027 % more. pyResToolbox has the pseudo-steady state, with
  ln(r_e/r_w) − 0.75 + S; rodlift has the steady state, and is given a skin of S − 0.75.
- **Limits.** pyResToolbox returns no less than the standard pressure for a bubble point
  and no less than 0.01 cp for a viscosity, and rodlift holds the oil formation volume
  factor at 1. The states at those limits are left out.

Not compared with it:

- **Pseudo-critical properties.** pyResToolbox has those of Sutton and of Piper, McCain
  & Corredor, and rodlift those of Standing.
- **Hagedorn & Brown and Beggs & Brill.** They are inside its calculation of a well,
  with its own fluid properties, and no public function gives the pressure gradient of
  a flow at one state.
- **The oil above the bubble point.** Its viscosity there is that of Petrosky & Farshad
  and its formation volume factor comes from another compressibility; rodlift has the
  methods of Vazquez & Beggs and of Trube there.

[vkopey/PU](https://github.com/vkopey/PU) (GPL-3.0), models of sucker-rod pumping, was
read as well. It is a set of scripts for Python 2, not a package that can be installed.
Its simulation models the rod string with abstract automata and its other formulas are
approximate peak loads: neither is a method of rodlift, and nothing is compared.

### A package installed from its repository

[ResX](https://github.com/shailesh2790/resx-engine) (Apache License 2.0), the work of
another author, computes the pump card from a surface card with Gibbs' damped wave
equation, solved by Fourier series section by section: the method of
`diagnose(method="fourier")`. It is not on PyPI and it is not in `uv.lock`. A workflow
of its own installs it from its repository, at the commit of
[`tests/crosscheck/requirements-resx.txt`](https://github.com/andrefellipe/rodlift/blob/main/tests/crosscheck/requirements-resx.txt),
for the run, every week, and the other jobs skip the test. The commit was `e9ba470` of
5 December 2026 when the check was written. To run it:

```bash
uv pip install -r tests/crosscheck/requirements-resx.txt
uv run --no-sync pytest tests/crosscheck/test_crosscheck_resx.py
```

The two are given the same surface card, computed by `simulate` at 8 strokes a minute
for 1,300 m of rods: of 7/8 in, of 1 in over 3/4 in, and of 1 in, 7/8 in and 3/4 in.
The rods are of ResX's steel (490 lb/ft³ and 30.5 × 10⁶ psi, with no couplings). The
damping coefficient, the c of ρA(∂²u/∂t² + c ∂u/∂t) in both, is 0, 0.4 or 1 s⁻¹. rodlift
keeps every harmonic of the load (`fourier_terms=None`), as ResX does.

| Method | In rodlift | Compared with | Largest relative difference that the test accepts |
|---|---|---|---|
| Pump card from a surface card, by Gibbs' wave equation in Fourier series, through a uniform or a tapered string: the position from its lowest point, over the stroke, and the load about its mean, over its range | `diagnose(method="fourier")`, with every harmonic of the position and with the default of 20 | `rodpump.wave.surface_to_downhole` | 10⁻⁹ in the position and 10⁻⁸ in the load, at ResX's speed of sound (below); 1.2 × 10⁻¹² and 5.6 × 10⁻¹⁰ were the most in the test |
| The same, with ResX's steel as it is written | `diagnose(method="fourier")` | The same | 2 × 10⁻⁷ and 2 × 10⁻⁶; 1.1 × 10⁻⁷ and 1.4 × 10⁻⁶ were the most |
| The mean of the pump load | `diagnose(method="fourier")` | The same | 10⁻⁹ of the range of the load, from the difference of the pressures on the rods (below) |

The two packages differ in three things, each of which the test takes out or computes:

- **The speed of sound in the steel.** ResX takes it as the square root of E g/ρ, with
  g = 32.174 ft/s², and its weights and stiffnesses need no g. rodlift has the square
  root of E/ρ in SI units, the same as with the standard 32.17405 ft/s²: its speed is
  7.5 × 10⁻⁷ larger. With rodlift given a density larger by the ratio of the two values
  of g, the cards agree to rounding.
- **The load.** rodlift's pump load is the true load on the bottom rod: the pressure of
  the liquid at the pump acts on its lower end, and the wellhead pressure on the
  shoulder of the polished rod. ResX's is the weight of the rods in a liquid of one
  specific gravity, with no pressure at the wellhead. Given the specific gravity of the
  column between the two pressures that rodlift is given (0.909 for the rods of
  7/8 in), the means differ by two forces of the pressures above the atmosphere: that
  at the pump on the bottom rod, less that at the wellhead on the polished rod.
  rodlift's is 4,131 N lower for the rods of 7/8 in, out of a range of 17,263 N at a
  damping of 0.4 s⁻¹.
- **The position.** rodlift's pump position is relative, with its lowest point at 0.
  ResX's is the surface position less the stretch of each section under its mean
  tension: its lowest point is 0.374 to 0.377 m below that of the surface for the rods
  of 7/8 in, by the damping. The test compares the positions from their lowest points.

Not compared:

- **Surface cards from pump cards.** ResX sends a pump card that is drawn up the rod
  string; rodlift's `simulate` computes the pump card from the pump and its fluid, and
  has no such input.
- **The method of finite differences**, rodlift's default for `diagnose`, which ResX
  does not have. Its agreement with the Fourier method is a test of rodlift
  (`tests/rodpump/test_diagnose.py`).

The pump card from a surface card is the only method of the rod pump and of the pumping
unit with a public cross-check.

## Constants that the tests hold

A test that runs a correlation does not always look at its numbers. To find out which
numbers the tests look at, every constant of the fluid properties (`rodlift.pvt`) and of
the flow correlations (`rodlift.flow.correlations`) was changed, one at a time, by 10 %
and then by 1 %, and the tests were run on each change
([`tests/mutation.py`](https://github.com/andrefellipe/rodlift/blob/main/tests/mutation.py)).
The constants are the numbers of the equations and the points of the digitised charts,
3,192 in all. For each of them the run says what notices the change:

- **a test** that anyone can check against its source: a published example, an identity
  or a limit, a property, a comparison with another package
  ([Public cross-checks](#public-cross-checks));
- **the reference data only**: no such test fails, and a comparison with the reference
  data does ([Validation](validation.md)), or one with a stored copy of what the library
  gave: the example of a docstring, an output that a page of the guide shows, a recorded
  conversation, a snapshot of the public interface, the file of the jumps of the flow
  correlations. The constant is guarded against a slip, by numbers whose source is not
  public or that the library wrote itself;
- **no test**: every test passes with the constant changed.

A constant is *held* when a test of the first kind fails at both sizes. The tests that
count the work of a calculation against a budget are not run on a change: a count is not
a look at a number.

| Module | Constants | Held by a test | By the reference data only | By no test at 1 % | By no test at 10 % |
|---|---:|---:|---:|---:|---:|
| `pvt/black_oil.py` | 34 | 26 | 0 | 0 | 8 |
| `pvt/gas.py` | 77 | 74 | 1 | 1 | 1 |
| `pvt/liquid.py` | 91 | 48 | 39 | 2 | 2 |
| `pvt/oil.py` | 695 | 367 | 177 | 54 | 97 |
| `pvt/water.py` | 139 | 69 | 66 | 0 | 4 |
| **Fluid properties** | 1,036 | 584 | 283 | 57 | 112 |
| `flow/correlations/__init__.py` | 11 | 11 | 0 | 0 | 0 |
| `flow/correlations/_common.py` | 26 | 11 | 13 | 1 | 1 |
| `flow/correlations/aziz_govier_fogarasi.py` | 42 | 24 | 10 | 0 | 8 |
| `flow/correlations/beggs_brill.py` | 75 | 64 | 7 | 1 | 3 |
| `flow/correlations/chierici.py` | 34 | 6 | 21 | 0 | 7 |
| `flow/correlations/dukler.py` | 16 | 16 | 0 | 0 | 0 |
| `flow/correlations/duns_ros.py` | 619 | 10 | 396 | 41 | 172 |
| `flow/correlations/eaton.py` | 84 | 26 | 56 | 1 | 1 |
| `flow/correlations/guzhov.py` | 89 | 26 | 58 | 0 | 5 |
| `flow/correlations/hagedorn_brown.py` | 172 | 92 | 79 | 1 | 0 |
| `flow/correlations/hasan_kabir.py` | 62 | 51 | 11 | 0 | 0 |
| `flow/correlations/lockhart_martinelli.py` | 32 | 12 | 16 | 4 | 0 |
| `flow/correlations/mukherjee_brill.py` | 88 | 85 | 0 | 0 | 3 |
| `flow/correlations/oliemans.py` | 5 | 5 | 0 | 0 | 0 |
| `flow/correlations/olujic.py` | 67 | 10 | 48 | 1 | 8 |
| `flow/correlations/orkiszewski.py` | 211 | 103 | 60 | 3 | 45 |
| `flow/correlations/pearson.py` | 252 | 26 | 145 | 10 | 71 |
| `flow/correlations/poettmann_carpenter.py` | 200 | 13 | 165 | 7 | 15 |
| `flow/correlations/yocum.py` | 71 | 15 | 13 | 1 | 42 |
| **Flow correlations** | 2,156 | 606 | 1,098 | 71 | 381 |
| **All** | 3,192 | 1,190 | 1,381 | 128 | 493 |

More than a third of the constants are held by a test: more than half of those of the
fluid properties and about a quarter of those of the flow correlations. Of all the
constants, 43 % are held by the reference data only. Two constants in three (2,046) are
in tables of eight numbers or more, which are the digitised charts and the tables of
coefficients, and there the tests look least: fewer than one in six is held (321), and
542 can be changed at one of the two sizes without a test failing. A test reads a chart
at a few points, and a point away from them moves unseen. Most of the constants that no
test notices are in the method of Duns & Ros, which is mostly charts (213 of the 619
numbers of its module), in Trube's charts of oil compressibility (129), in the S columns
of Griffith et al. (`pearson`, 58) and in the C₂ chart of Griffith & Wallis
(`orkiszewski`, 45). Of the other 1,146 constants, which are the numbers of the
equations, 869 are held.

Among the tests of the first kind, 44 compare with a number that was taken from a run of
the library and not from a source, such as the pressure at the end of a traverse or the
number of simulations of a search. In the runs of December one of them was the first
test to fail for 232 of the 1,127 constants that were held then. For those the table may
say too much: the run stops at the first test that fails, and does not say whether
another test would have held the constant.

The table is that of runs of the tool on 25 and 26 December 2026, between versions 1.1.0
and 1.2.0, which tried every change. Seven rows are those of later runs, of
1 January 2027, made with the changes that moved them:

- `aziz_govier_fogarasi`, whose flow-pattern map got tests of its own: 24 of its 42
  constants are held, where 12 were;
- `mukherjee_brill`, which got its limit for a viscous liquid: 85 of its 88 constants
  are held, where 79 of 84 were;
- `hasan_kabir`, whose flow-pattern map got tests of its own: 51 of its 62 constants are
  held, where 28 of 58 were;
- `guzhov`, whose stratified flow got tests of its own: 26 of its 89 constants are held,
  where 13 of 88 were;
- `pvt/oil.py`, which got a law for the viscosity of an oil without gas: 367 of its 695
  constants are held, where 361 of 692 were;
- `pvt/black_oil.py`, where a table got the temperature of its sample, and water alone
  the gas of a partly filled pump: 26 of its 34 constants are held, where 23 of 31 were;
- `pvt/water.py`, from which the check of the specific gravity moved: 69 of its 139
  constants are held, where 69 of 140 were.

The list of the constants that are not held is
[`tests/mutation_record.json`](https://github.com/andrefellipe/rodlift/blob/main/tests/mutation_record.json).
A constant in it is not known to be wrong: nothing that is public would show it if it
were. The run is repeated every week, and fails when a constant is held less well than
the list says, so that a new constant arrives with a test that holds it
([Tests](https://github.com/andrefellipe/rodlift/blob/main/CONTRIBUTING.md#tests) in the
contributing guide). The summary of that run has the table of the day.

What the measure does not say:

- **Whether the number is the published one.** A constant that is held is one that a
  test would notice at 1 %. That the test has the right number is the matter of the
  tables above.
- **Other kinds of error.** One number is multiplied by a factor. The run does not
  exchange two numbers, change a sign, or change a whole number such as an exponent
  written as `2`.
- **Every way a test can depend on a number.** Running every test on every change would
  take more than a hundred hours of processor time, so the run tries the tests that can
  notice a change: those that run the constant, those that use a value which their file
  or a shared fixture computed with it, and those of a file of tests that reads it by
  its name. In the run made for version 0.7.0, every test was run on every change for
  one constant in thirty: the verdicts were the same.

## Confirmed

Checked against Brill & Mukherjee (1999), *Multiphase Flow in Wells*, SPE Monograph 17,
which reproduces the original equations, Brill & Beggs (1991), *Two-Phase Flow in Pipes*,
or the original publication. Nineteen worked examples from the two books are part of the
test suite (`tests/flow/test_published_examples.py`).

The worked examples of fluid properties of the two books are tests as well: Example B.1
of the monograph, and Examples 2.1 and 2.3 to 2.7 of Brill & Beggs
(`tests/pvt/test_pvt_published_examples.py`).

| Item | Source checked |
|---|---|
| Duns & Ros dimensionless groups, mist-flow film roughness (Eqs. 4.49–4.50) and rough-wall friction factor (Eq. 4.51) | Brill & Mukherjee (1999) |
| Hagedorn & Brown chart abscissas, mixture viscosity, friction and acceleration terms; modified method | Brill & Mukherjee (1999); Example 4.2 |
| Hagedorn & Brown CN_L chart and the rising limb of the Duns & Ros F6 chart (mean of the two reproductions, which agree within 1.3 % and 0.01–0.1 respectively); Duns & Ros F5 and F7 (the code matches Brill & Mukherjee; Brill & Beggs differ by 4–8 % at high N_L) | Brill & Mukherjee (1999), Figs. 4.3 and 4.9; Brill & Beggs (1991), ch. 3. Brill & Beggs' Hagedorn & Brown example reads CN_L about 4 % below its own chart |
| Hagedorn & Brown: the four groups (Eq. 14), the abscissas of the three charts (pp. 479 and 482), the mixture viscosity (Eq. 8), and the elevation and friction terms of the gradient equation (Eqs. 1 and 2, with the Reynolds number of Eq. 12), whose printed constants rodlift gives within 0.1 %. For the pressure p_a of the holdup chart the paper says "atmospheric"; the 14.7 psia are those of Brill & Mukherjee's Example 4.2. The acceleration term is the kinetic-energy group of Brill & Mukherjee, where the paper has the change of v_m²/2g_c along an increment of depth; the book says that the paper did not use this term to analyse its data, and the modified method takes that of Duns & Ros (row *Acceleration term of Hagedorn & Brown*, below) | Hagedorn & Brown (1965), *J. Pet. Technol.* 17(4), 475–484 (`tests/flow/test_hagedorn_brown_charts.py`) |
| Orkiszewski bubble/slug boundary, bubble-rise velocity (Eqs. 4.67–4.70) and liquid-distribution coefficients (Eqs. 4.72–4.78); modified method (Eqs. 4.80–4.84), and the slug density below the no-slip density that it replaces (p. 38) | Brill & Mukherjee (1999); Example 4.4 |
| Aziz, Govier & Fogarasi flow-pattern map, holdup and friction (Eqs. 4.85–4.102) | Brill & Mukherjee (1999); Example 4.5 |
| Chierici et al. slug flow (Eqs. 4.103–4.106) | Brill & Mukherjee (1999); Example 4.6 |
| Beggs & Brill coefficients, friction ratio, the two modifications of Payne et al. (holdup factors, and the normalising friction factor at the roughness of the pipe); the revised flow-pattern map: its four limits, the inequalities of each pattern and the weights of the transition region | Brill & Mukherjee (1999), the map in Eqs. 4.110–4.113 and 4.118–4.119, the modifications on p. 43; Brill & Beggs (1991), pp. 3-58 to 3-61; Example 4.7 (holdup, friction factor and the two gradients) |
| Mukherjee & Brill holdup coefficients, flow-pattern transitions and the flow chart that orders them (Fig. 4.19), friction and friction-ratio table | Brill & Mukherjee (1999); Example 4.8 |
| Mukherjee & Brill on the pages of the paper: the transitions (Eqs. 6–9), the holdup equation and the 18 coefficients of Table 1 (Eq. 10), bubble and slug flow (Eq. 14), annular flow (Table 2 and the six steps below it), stratified flow (Eqs. 17–27), the elevation and the acceleration (Eq. 1). The paper writes Colebrook's equation with 1.74 and 18.7 (Eq. 4): the friction factor of rodlift within 0.2 % | Mukherjee & Brill (1985) |
| Taitel–Barnea–Dukler / Barnea flow-pattern transitions (bubble existence, bubble/slug, dispersed bubble, annular) | Brill & Mukherjee (1999), Eqs. 4.158–4.165 |
| Downward-flow pattern maps: smooth/wavy liquid Froude number 1.5, h_L/D = 0.35 for annular flow, droplet-atomisation stratified/annular boundary and turbulent-breakup dispersed-bubble line on slopes; falling-film annular flow, maximum-packing line with the bubble rise velocity and bubble flow in wide pipes in vertical downflow; near-horizontal model down to −10° | Barnea, Shoham & Taitel (1982), *Chem. Eng. Sci.* 37(5), both papers (inclined, Eqs. 1–6; vertical, Eqs. 1–21) |
| Hasan & Kabir model: flow-pattern transitions, rise velocities, distribution parameters, friction terms, entrainment and annular-flow equations; deviated wells (bubble/slug boundary × cos θ, Taylor-bubble velocity × √cos θ (1 + sin θ)^1.2); the film of annular flow, a quarter of the holdup by the film friction factor (Eqs. 38 and 39), against the thickness that the text gives for it (p. 269) | Hasan & Kabir (1988), vertical-well Appendix and deviated-well Table 2, and the authors' 1989 erratum |
| Rod–fluid annulus damping model | Lea (1991), *SPE Production Engineering* 6(4), Appendix A: Eqs. A-4, A-7, A-9 and A-12 (`tests/rodpump/test_rod_fluid_damping.py`) |
| Gibbs damping coefficient c = π a ν/(2L) with L the total rod length | Takacs (2015), Eq. 4.52; Gibbs' patent description |
| Rod weight with couplings (factor 1.0868 on the steel body weight) | Takacs (2015), Table 3.9 and Eq. 3.10 (9 % added at 487.5 lb/ft³): the same weight per length within 0.2 % |
| Rod-pump simulator: surface and pump cards, loads, polished-rod and hydraulic power, plunger stroke and displacement | Takacs (2015), Examples 4.5, 4.6 and 4.12 (`tests/rodpump/test_rodpump_published_examples.py`). Examples 4.5 and 4.6 are solved by API RP 11L and give no damping: with the factor of 0.1 of the tests the minimum polished-rod load is 11 % lower, and the differences follow the factor ([*The examples solved by API RP 11L*](#the-examples-solved-by-api-rp-11l)) |
| Water formation volume factor (Gould; Eq. B-48, whose first term is printed as 2.0 where a volume factor of 1 at standard conditions needs 1.0), water viscosity (Van Wingen's chart as fitted by Brill & Beggs 1991, p. 2-54 and Fig. 2.32; Eq. B-53), brine-viscosity factor (fit to Frick's chart), gas solubility in water (Culberson & McKetta) with the salinity correction of Dodson & Standing, water surface tension (Hough et al.) | Brill & Mukherjee (1999), Appendix B |
| Beggs & Robinson and Glasø oil viscosities | Brill & Mukherjee (1999), Appendix B |
| Lasater charts, Standing, Vazquez & Beggs, Beal, Chew & Connally (Table 3 of the original, to Rs = 1600 scf/STB), Trube charts, Katz dissolved-gas gravity and free-gas material balance, Baker & Swerdloff and gas–water surface tension, Lee et al. gas viscosity, gas pseudo-criticals and Wichert & Aziz, water viscosity and density | Brill & Beggs (1991), ch. 2; Examples 2.1–2.7 |
| Eaton et al., Dukler (Case II), Guzhov et al., Lockhart & Martinelli, Yocum, Oliemans, Hughmark, Beggs & Brill (horizontal): equations, curve fits and charts; Taitel & Dukler horizontal map; Flanigan's correction (superficial gas velocity) | Brill & Beggs (1991), *Two-Phase Flow in Pipes*, ch. 4–5; Examples 4.1–4.6 |
| Poettmann & Carpenter, Hagedorn & Brown, Duns & Ros, Orkiszewski, Aziz et al., Beggs & Brill: worked examples; Duns & Ros and Griffith & Wallis charts; Hagedorn & Brown ψ, Poettmann & Carpenter and Baxendell & Thomas charts (re-digitised); Shiu & Beggs relaxation distance | Brill & Beggs (1991), ch. 3 |
| Trube compressibility: procedure and Figs. 1–3 (the nine lines of Fig. 1 traced on the paper's chart), and what the paper's two examples read from Fig. 1 | Trube (1957), Examples 1 and 2; Brill & Beggs (1991), Example 2.2 |
| ASTM D341 viscosity–temperature equation, including the low-viscosity terms C–H | ASTM D341-17, Appendix X1 |
| Shiu & Beggs relaxation distance, both correlations (Set 1 reproduces the paper's example, A = 2085.7 ft) | Shiu & Beggs (1980), Table 2 |
| Flowing temperature of a section whose fluid enters at another temperature than its surroundings (Ramey's equation as written for producing wells) | Shiu & Beggs (1980), Eq. 2, and Eq. 4 for a fluid that enters at their temperature |
| Surrounding temperature linear in vertical depth, and the flowing temperature of an inclined section | Brill & Mukherjee (1999), Eqs. 2.104 and 2.113 |
| Griffith, Lau, Hon & Pearson ("Pearson"): slug/annular transition, slug and annular void fractions, friction with Thom's multiplier, drift coefficient and velocity-ratio charts | Griffith et al. (1973), MIT TR-81, Eqs. 2-5, Figs. 4, 6 (traced point by point) and 7, appendix example. The liquid of the example is 4.4 times as dense as the gas, beyond the start of Fig. 6 as it is drawn (5.3): the report reads a multiplier of 1.3 there, and the line that rodlift extends gives 1.02, two parts in a thousand of the gradient of the example |
| Ends of the charts beyond which a method warns: the holdup charts of Eaton and of Dukler, Hughmark's curve of the flow factor, the three charts of Hagedorn & Brown, Thom's multiplier, Yocum's friction chart | Brill & Beggs (1991), Figs. 4.2, 4.4, 4.11 and 3.6 to 3.8 (the last three are Figs. 4.2 to 4.4 of Brill & Mukherjee 1999); Griffith et al. (1973), Fig. 6; Yocum (1973), Fig. 7 |
| Holdup of the charts of Hagedorn & Brown below the no-slip holdup: not possible in upward flow, and replaced with the no-slip holdup in the modified method | Brill & Mukherjee (1999), p. 30 |
| Acceleration term of Hagedorn & Brown: the kinetic-energy group of the slip density in the original method, which "was not used by Hagedorn and Brown to analyze their data and is known to overpredict acceleration"; the group of Duns & Ros, with the no-slip density, in the modified method (the fourth modification of the page). The third modification of the page, Duns & Ros in mist and transition flow, is not taken: the book gives it no physical justification | Brill & Mukherjee (1999), p. 30 and Eqs. 4.8, 4.9, 4.52 and 4.53 |
| Chawla method: two-phase parameter and its definitions, ε chart (re-digitised), holdup chart, validity limits | Chawla (1968), *Forsch. Ing.-Wes.* 34, Bild 12; Chawla (1969), *Chem.-Ing.-Tech.* 41, Abb. 1 |
| Griffith & Wallis Taylor-bubble coefficient C₁ and bubble slip velocity. The scale of the chart of C₁: Fig. 8 prints its abscissa as "N_Reb × 10" with the exponent lost. Read in thousands, its three lowest circles, which have the C₁ of the authors' runs in still water at 10 °C in pipes of ½, ¾ and 1 in. (Fig. 3: 0.30, 0.34 and 0.35), give the three runs one viscosity, 1.25 to 1.33 mPa·s, that of water between 10 and 15 °C (1.37 and 1.22 mPa·s by `water_viscosity`); read in hundreds or in ten-thousands, ten times that or a tenth of it. rodlift reads the chart in thousands | Griffith & Wallis (1961), Figs. 3 and 8 |
| Temperature correction of oil density (measured-viscosity methods): ASTM D1250-80 / API MPMS 11.1 crude-oil volume correction factor | The standard |
| Factors of `rodlift.units` for force, torque and rates: the pound-force (with its exact value), the pound-force inch and foot, the psi, the barrel of 42 US gallons a day and the cubic foot a second, to the seven digits printed | NIST SP 811 (2008), Appendix B.8 |
| Bibliographic details of about 40 references | Publisher and DOI registries |

### The examples solved by API RP 11L

Examples 4.5 and 4.6 of Takacs (2015, pp. 264–267) are solved by the procedure of API
RP 11L, and they give no damping. The procedure has none to set: its charts correlate
the runs of an electric analog model, for which "normal downhole friction due to viscous
damping is assumed" (pp. 258–259). The damping factor of the wave equation is then a
choice of the comparison, and the tests take 0.1
(`tests/rodpump/test_rodpump_published_examples.py`). The table has the difference of
rodlift from the printed result, with the set-up of the tests and three factors:

| Example | Damping factor | Plunger stroke | Pump displacement | Peak load | Minimum load | Polished-rod power |
|:--|--:|--:|--:|--:|--:|--:|
| 4.5 | 0.05 | −0.5 % | −0.1 % | −1.2 % | −3.2 % | −15.0 % |
| | 0.1 | −1.7 % | −1.3 % | +0.9 % | −11.4 % | −5.7 % |
| | 0.2 | −3.1 % | −2.6 % | +5.0 % | −25.7 % | +13.1 % |
| 4.6 | 0.05 | +0.9 % | +0.9 % | +1.4 % | −6.0 % | −14.4 % |
| | 0.1 | −0.3 % | −0.3 % | +2.7 % | −11.2 % | −4.6 % |
| | 0.2 | −2.3 % | −2.3 % | +4.4 % | −17.0 % | +14.0 % |

With each of the three factors the plunger stroke and the pump displacement are within
about 3 % of the printed values, and the peak load within about 5 %: these are what the
comparison checks. The minimum load and the polished-rod power follow the factor. The
minimum load is 3 to 6 % lower with 0.05, the default of `simulate`; 11 % lower with
0.1; and 17 to 26 % lower with 0.2, the factor that the handbook gives for its
Example 4.12. The power is 14 to 15 % lower with 0.05, and 13 to 14 % higher with 0.2.
None of the three factors gives both as printed, and the comparison of these two cannot
be closer than the damping is known.

## Differences found

Where a check against the source found a difference that the code still has. Correcting
one changes results, so each is decided on its own.

| Method | Difference | Source | Effect |
|---|---|---|---|
| `hagedorn_brown`, `hagedorn_brown_modified` | The three chart tables against the curves of the figures, read on a scan of the paper. ψ: within 0.01 up to an abscissa of 0.04, then lower, by 0.021 where the curve ends (0.089). H_L/ψ: lower throughout, by 0.002 to 0.008 below an abscissa of 10⁻⁵ and by 0.014 to 0.023 above 10⁻⁴. CN_L: higher, by 1.1 % on average and 2.4 % at most. A figure is read to 0.005 (0.01 on the steepest part of ψ) and CN_L to 1.3 %: the reprints of the figures in Brill & Beggs (1991) and Brill & Mukherjee (1999) give the same curves that closely | Hagedorn & Brown (1965), Figs. 9, 12 and 13 (`tests/flow/test_hagedorn_brown_charts.py`) | An estimate, with the readings of the figures in place of the tables: the chart holdup is higher by 0.003 to 0.02, and by up to 0.04 where ψ is largest; the pressure gradient is higher by about 3 % (1 to 5 % in nine of ten states of a tubing) wherever the charts set the holdup. The bottomhole pressure of a 2,000 m well of 62 mm that carries 300 m³/d of a 32 °API oil with 80 m³/m³ of gas and 30 % of water to 1.5 MPa at the wellhead is 1 % higher, and with more gas 3 to 4 %. Neither method is a default since 1.0.0: where no method is named, the tubing of the rod-pump simulation, `discharge_pressure` and `tubing_outflow` take `aziz_govier_fogarasi` ([Scope and limitations](scope.md), *The default method for wells*), so the difference reaches a result only where one of the two is named |

## Open items

Parts not yet checked against a published source, because the source could not be
obtained. They affect only the methods named, none of which is a default.

| Method | Not yet checked | Missing source | Possible effect |
|---|---|---|---|
| `olujic` | Boundary between the two flow regions, holdup, roughness correction and Mach limit; three constants on which the two reproductions disagree | Olujić (1985), *Chemical Engineering* 92(13), 45–50 | Unknown near the region boundary (the other region's equation may be used); the region equations themselves are verified. With little gas the boundary becomes a liquid velocity, `sqrt(ρ_L g d/ρ_g)/12`: slower flows are in the region of separated flow, whose friction is 1 % and 31 % of that of the liquid alone in two flows at the liquid end ([Scope](scope.md)) |
| `liquid_density_method="mukhopadhyay"` | Mixture viscosity in the Reynolds number | A page (Eqs. 7–10) missing from the available copy of Mukherjee, Beggs & Brill (1981) | Small: about 5 % uphill and 15 % downhill in water holdup for a factor-2 difference in viscosity |
| `liquid_density_method="guzhov_litvinov"` | The constants 18.9 and 0.16 | Guzhov & Litvinov (1979), in Russian | Unknown |
| `duns_ros` | F5 and F7 at high N_L, where the two reproductions differ by 4–8 % (rodlift follows Brill & Mukherjee, consistent with a third reproduction) | Duns & Ros (1963) | Up to 4–8 % in one slip factor in slug flow, much less in the gradient |
| `guzhov` | Edges of the friction-ratio table | Guzhov et al. (1967) | Small, at the table edges only |
| `dukler` | Holdup chart at Re 10,000–25,000 and no-slip holdup ≤ 0.02 (hidden behind labels in the reproduction) | The pipeline design manual the chart comes from | Small, in very wet-gas flow only |

## Modelling choices

Where rodlift combines published pieces in its own way, it says so in the API
documentation. Notable cases:

- **Rod damping** adds Lea's viscous annulus term to Gibbs' coefficient; Lea presents
  them as alternatives. Set the fluid viscosity to zero for Gibbs damping alone.
  Where Lea's upstroke term would be negative (a large plunger in a narrow annulus), it
  is set to zero, so the damping never falls below Gibbs' value and changes continuously
  with the viscosity. Of the forces that Lea lumps into his coefficients (his Eq. B-5),
  the term has the drag on the rod body only: not the couplings, nor the plunger in its
  barrel, nor the pressure that the friction of the flow puts on the plunger.
- **Gas separated downhole** is taken from the free gas at the pump intake only; the gas
  still dissolved stays with the liquid. The pump chamber and the tubing above it carry
  the admitted fluid (its GOR lowered by the vented gas, gas gravity unchanged).
- **Rod inertia and stiffness** use the bare steel density and E = 30×10⁶ psi: the wave
  speed is about 5,130 m/s (16,840 ft/s). The coupling factor 1.0868 adds to the rod
  weight but not to the inertia, and API RP 11L's rod constants correspond to
  E ≈ 30.7×10⁶ psi; published practice often quotes about 16,300 ft/s including the
  couplings (API RP 11L, 4th ed., 1988, paragraph A10, printed in its errata of
  October 1, 1988, which has about 17,000 ft/s for the theoretical value; Takacs 2015,
  §4.3.2). Adding the coupling mass to the inertia does not improve the
  agreement with Takacs' worked examples (some quantities closer, the RP 11L minimum
  loads farther), so the bare-steel values are kept; both can be changed through
  `RodString(density=..., elastic_modulus=..., weight_factor=...)`.
- **Pipeline methods on slopes** (Dukler, Eaton, Lockhart & Martinelli, Oliemans,
  Olujić, Guzhov, Yocum) add a hydrostatic term from the method's holdup.
- **Pipe inclinations of each correlation** (`correlation_limits`). The ranges are a
  convention of rodlift: no paper gives a limit in degrees, except the 9° from the
  horizontal of the tests of Guzhov et al. (Brill & Beggs 1991, p. 5-19). They follow
  what Brill & Beggs report. The methods for vertical wells are taken to directional
  wells with the vertical distance in the hydrostatic term, which "assumes ... that
  liquid holdup is independent of pipe inclination angle", an assumption that Beggs &
  Brill found invalid, and for a well 64° from the vertical on average "it would be
  more reasonable to assume that horizontal correlations would apply" (p. 5-3). "None
  of the vertical flow correlations developed specifically for upward flow can be used
  for downward flow" (p. 3-80). The horizontal methods "can be used for pipelines with
  small deviations from horizontal", but "pressure recovery in the downhill sections
  must be ignored" (p. 5-12), since "the holdup correlations developed for horizontal
  flow do not apply" there (p. 5-32). rodlift therefore takes 45° to 90° upward for
  the methods for wells and 0° to 45° upward for those for pipelines, and warns
  outside; it still computes there, with the hydrostatic term of the method's holdup,
  where the books would ignore the recovery of a descent. Griffith, Lau, Hon & Pearson
  give their drift coefficient for pipes from horizontal to vertical, and are taken
  from 0° to 90°. Guzhov's holdup for descending sections (Eqs. 5.22 and 5.23 of the
  same book) is not implemented, so the method is taken from 0° to 9°. The single-phase
  handover and the correlation functions themselves (`get_correlation`) do not warn.
- **Beggs & Brill, normalising friction factor.** The original method takes the
  smooth-pipe curve, `f_n = 1/[2 log(Re/(4.5223 log Re − 3.8215))]²`, and `64/Re` below
  a Reynolds number of 2000 (Brill & Beggs 1991, Eq. 3.87): `beggs_brill` does not use
  the roughness of the pipe. Brill & Mukherjee (1999, p. 43) report two modifications
  of Payne et al. (1979), and `beggs_brill_palmer` has both: the holdup factors, and
  the normalising factor "from the Moody diagram ... for an appropriate value of
  relative roughness", which is the Moody factor of single-phase flow in this package
  (Colebrook's equation, laminar up to a Reynolds number of 2100). Their Example 4.7
  reads 0.0155 at a relative roughness of 0.00012 and has a friction gradient of
  1.17 psf/ft; rodlift has 0.01550 and 1.176, and had 1.088 with the smooth-pipe curve.
  The paper of Payne et al. itself was not obtained: its public record has the
  introduction only.
- **Beggs & Brill, holdup of a descending pipe.** The holdup of the inclined pipe is
  `H_L(θ) = H_L(0) ψ`, and the two books give two limits: `H_L(0) ≥ λ_L`, and `C ≥ 0`
  in `ψ = 1 + C [sin(1.8θ) − 0.333 sin³(1.8θ)]` (Brill & Beggs 1991, Eqs. 3.80 to 3.84;
  Brill & Mukherjee 1999, Eqs. 4.114 to 4.117). Brill & Mukherjee add one for the
  factor of Payne et al. in uphill flow, which is not to take the holdup below `λ_L`
  (after Eq. 4.127). Neither limits the holdup of a descending pipe at `λ_L`, and
  rodlift does not: there `ψ < 1`, lowest about 50° below the horizontal, and the
  holdup may be below the no-slip one, as it is in the tests of the method (Brill &
  Mukherjee 1999, Fig. 4.18: about 0.05 and 0.09 at −50° for no-slip holdups of 0.156
  and 0.164) and as Brill & Beggs say of downward flow ("in most cases the liquid
  holdup is less than the no-slip holdup", section 3.10). Where `ψ ≤ 0` the formula
  gives a holdup of zero or less. The books say nothing of that case. rodlift takes
  the holdup as zero there, since a holdup is a fraction (in the same figure the
  holdup measured with a no-slip holdup of 0.010 is next to zero from 35 to 55° below
  the horizontal), and the friction-factor ratio at its
  limit of 1 (the ratio is a function of `λ_L/H_L²`, and tends to 1 as that grows
  without bound), so that the gradient has no jump where the holdup vanishes; and it
  warns. In the transition region the segregated and the intermittent holdups are each
  taken as a fraction before the interpolation.
- **Orkiszewski, a slug density outside its bounds.** The lower bounds of the method on
  its distribution coefficient Γ (Brill & Mukherjee 1999, Eqs. 4.77 and 4.78) do not
  keep the slug density between the no-slip density and the density of the liquid.
  Between the density of the gas and the no-slip density `orkiszewski` is left as
  published, and warns; `orkiszewski_modified` takes the no-slip density there, as
  Brill & Mukherjee do (p. 38). Below the density of the gas rodlift holds the slug
  density at it, and the friction, which is negative only there, at zero; above the
  density of the liquid, which a large positive Γ gives with viscous liquids, at that
  of the liquid. Brill & Mukherjee give no rule for either case (Orkiszewski's paper
  was not read): both are rodlift's, and the method warns wherever one acts
  ([Scope and limitations](scope.md), *Orkiszewski's slug density below the no-slip
  density*).
- **Orkiszewski and Chierici et al., the rise velocity of the Taylor bubble.** The rise
  velocity solves `v_b = C₁ C₂ √(g d)`, whose coefficients are read at the bubble
  Reynolds number of `v_b` itself, and Brill & Mukherjee (1999, p. 37) find it by
  substitution "until convergence is achieved". rodlift keeps the damped substitution of
  its reference implementation, which stops where two passes agree within 1 %, where the
  root lies within 1 % of the value that it returns, and finds the root by bisection
  elsewhere. Where C₁ is read near the origin of its chart, in a viscous liquid, a pass
  gives nearly the same multiple of every guess, so that the test passes far from the root,
  or twenty passes end without it, as at 1.73 times the root in an oil of 50 mPa·s. On the
  charts, and on the extension of Chierici et al., the root is unique: below it
  a pass gives more than the guess, and above it less. Orkiszewski's equations above a
  liquid Reynolds number of 6,000 are three steps in the bubble Reynolds number, and can
  have no fixed point, where Eq. 4.69 below a bubble Reynolds number of 8,000 and Eq. 4.68
  above it miss each other by a few per cent, or two, a few tenths of a per cent apart
  where Eq. 4.67 and Eq. 4.69 overlap at 3,000; the rise velocity is then within 1 % of
  the step. Below a bubble
  Reynolds number of 485, the lowest point measured on the chart of C₁ apart from its
  origin (one of Dumitrescu's, at C₁ = 0.2), the methods warn
  ([Scope and limitations](scope.md), *The Taylor bubble of Orkiszewski and of Chierici
  et al. in viscous liquids*).
- **Mukherjee & Brill, stratified flow.** The paper writes a momentum balance for each
  of the two layers (Mukherjee & Brill 1985, Eqs. 15 and 16). Either gives the
  pressure gradient where the shear between the layers "is known or negligible", and
  the paper has no equation for that shear. For its own calculations, of tests in a
  pipe of 1.5 in., it chose the balance of the gas, which without the shear between
  the layers is Eq. 4.145 of Brill & Mukherjee (1999), "for smaller-diameter pipes".
  "For large diameter pipes", and where that shear "is not known and cannot be
  neglected", the paper adds the two balances, so that the shear cancels (Eq. 17;
  Eq. 4.144 of the monograph). Neither source says where a pipe becomes large.
  `mukherjee_brill` has the sum for every diameter. The wall shear of each layer is as
  both sources print it, `f ρ v²/2` with "Moody friction factors" (Eqs. 26 and 27;
  Eqs. 4.152 and 4.153). With the friction factor of the paper's own Eqs. 2 and 3,
  which is `64/Re` in laminar flow, the shear at the wall of a pipe is `f ρ v²/8`: as
  printed, a pipe with next to no liquid has four times the friction of its gas. No
  worked example of stratified flow was found that shows which is meant, so the
  equations stay as printed. What the two choices mean shows in a steep descent,
  where the sum weighs the fall of the liquid against the friction of a thin, fast
  layer. In a pipe of 100 mm, 30° below the horizontal, with liquid at 0.4 m/s
  (850 kg/m³, 2 mPa·s) and gas at 2 m/s (20 kg/m³), the holdup is 0.14 and the layer
  runs at 2.8 m/s: the pressure falls by 291 Pa/m along the flow as implemented, rises
  by 442 Pa/m with the wall shear of single-phase flow in the same sum, and rises by
  66 Pa/m with the balance of the gas and no shear between the layers. The line of
  [Scope](scope.md) that falls 1,500 m ends at 0.3 MPa as implemented, at 4.1 MPa with
  the wall shear of single-phase flow in the sum, and at 2.2 MPa with the balance of
  the gas. With little liquid the result of the sum is not physical, whichever the
  wall shear. The sum gives the liquid its superficial velocity over the holdup, and
  the holdup of Eq. 10 can be very small: in the same pipe with liquid at 0.02 m/s and
  gas at 5 m/s it is 0.00008, the layer runs at 250 m/s, and the pressure falls by
  0.68 MPa in a metre, without a warning. The balance of the gas gives a fall of
  70 Pa/m there.
- **Mukherjee & Brill, what the paper leaves open.** The paper gives the four
  transitions between flow patterns and not the order in which they are asked: that is
  the flow chart of Brill & Mukherjee (1999, Fig. 4.19). The friction-factor ratio of
  annular flow is "interpolated" from the eight rows of the paper's Table 2: rodlift
  interpolates on the logarithm of the holdup ratio, the axis of the paper's Fig. 4,
  and takes 1.00, the value at both ends of the table, beyond them. The holdup
  equation has no limits in the paper. In uphill and horizontal flow rodlift takes at
  least the no-slip holdup, which is the one limit of the program of the method that
  Brill & Beggs (1991, Appendix A.1) print. The program has no upper limit: where the
  equation gives a pipe full of liquid, or more than full, it computes on. The
  equation does so from a liquid viscosity number that the rates do not change, and
  rodlift has no value there. The paper gives the properties of its two liquids at
  60 °F, and its tests ran from 18 to 132 °F, so the largest viscosity number of its
  data is not in it: rodlift warns above that of the lube oil at 60 °F, 0.117 ([Scope
  and limitations](scope.md), *A viscous liquid in Mukherjee & Brill*). The paper of
  1983 on the holdup correlations, which the paper of 1985 cites for them, was not read.
  The friction factor is the Moody
  factor of single-phase flow in this package, which is laminar up to a Reynolds
  number of 2100 where the paper has 2000 (Eq. 3).
- **Charts that end before single-phase flow.** The Lockhart & Martinelli chart covers
  a Martinelli parameter `X` of 0.01 to 100. Beyond it the liquid multiplier is
  continued with the form that Chisholm (1967) derived for these curves,
  `φ_L² = 1 + C/X + 1/X²`, with the `C` that meets each fit at the end of the chart: 18
  to 30 at `X = 100` and 10 to 66 at `X = 0.01`. (The four fits have 5 to 16 at
  `X = 1`; Chisholm's constants for the whole curves are 5 to 20.) The friction
  gradient is then `(dp/dL)_L + C sqrt[(dp/dL)_L (dp/dL)_g] + (dp/dL)_g`: that of the
  liquid alone as the gas vanishes, that of the gas alone as the liquid vanishes. Below
  Eaton's friction chart, which starts at an abscissa of about 4,000, the friction
  factor is the Moody factor of the homogeneous mixture. The chart itself is taken as
  it is drawn, straight line included (see [Scope](scope.md)).
- **The liquid end of each method.** Where a method does not meet single-phase liquid
  flow ([Scope](scope.md) lists them), the cause was sorted into the method as published,
  which is kept and documented, or a reading of ours beyond what was published, which
  was changed. No method is blended with the single-phase gradient. Three readings were
  changed:
    - *Thom's multiplier in the Griffith, Lau, Hon & Pearson method.* The chart of the
      report (Fig. 6) has curves from 1 to 100 % of gas by mass. The multiplier is the
      friction of the mixture over that of the liquid alone at the same mass flux, so it
      is 1 with no gas. Below the curve of 1 % it is taken from that curve to 1 in
      proportion to the gas mass fraction, as the multiplier of a homogeneous flow,
      `1 + x (ρ_L/ρ_g − 1)`, goes. The curve of 1 % has 1.0 to 6.8 at density ratios of
      5 to 800, where a homogeneous flow has 1.04 to 8.9; held down to no gas, it left
      that much of a step. The friction factor is `0.184 Re^-0.2`, as Brill & Beggs
      (1991, Eqs. 5.10 and 5.11) give it. The report asks only for the factor of "pure
      liquid ... flowing in the pipe at the mixture mass velocity", leaves out
      roughness, and says of laminar flow that "the error under these conditions would
      be considerable": rodlift warns there, by the criterion of the report (a Reynolds
      number of the mixture velocity with the density and viscosity of the liquid) at
      the laminar limit of its Moody factor, 2,100, and in slug flow only, as "in
      annular flow the film is almost always effectively turbulent".
    - *Minami & Brill's holdup.* The authors give their general equation "for any
      horizontal pipeline (0 < y_L < 1.0)". It was held at the end of Eaton's chart,
      whose abscissa it uses (a group of 10), where it gives 0.965. It is now evaluated
      at the group itself and tends to 1 as the gas vanishes. The start of the chart,
      0.001, still bounds the group: the equation has no value below 0.0001.
    - *Diameters of Eaton's friction chart.* The chart has curves for 2, 4 and 17 in.
      Outside them the curve of the nearest diameter is used, with a warning, in place
      of a linear extension, which gives the anomaly that Brill & Beggs (1991, p. 4-37)
      report for 32 in. The margin of 5 % on the two diameters is a choice of rodlift.
- **Gas with traces of liquid.** At a no-slip liquid fraction of 0.001 or less the flow
  is not that of a published two-phase method, and the rule is rodlift's own: one fluid
  with the density `ρ_n` and the velocity `v_m` of the mixture and the viscosity of the
  gas, a Moody friction factor at `ρ_n v_m d/μ_g`, and the kinetic-energy group
  `E_k = ρ_n v_m v_sg/p`, in which the gas expands and the liquid does not. It follows
  the mist flow of Duns & Ros as Brill & Mukherjee (1999, p. 34, Eqs. 4.45 and 4.46)
  give it, "nearly a no-slip condition between the phases", with the no-slip density
  in the elevation term and the Reynolds number of the gas, and departs from it in
  the friction: Duns & Ros take the density and the velocity of the gas with the
  roughness of the liquid film, and here it is the mass flux of the mixture on the
  wall of the pipe as it is. The viscosity is that of the gas because the gas is the
  continuous phase: a suspension as dilute as 0.1 % has the viscosity of its carrier
  within 0.3 % (Einstein's `1 + 2.5 φ`), where a volume-weighted mean would give 80
  times that of the gas with 0.1 % of an oil of 1 Pa·s. Before 0.5.0 the liquid was
  left out there. The two implementations of the rule are compared in 48 traverses of
  wet gas ([Validation](validation.md)), of which 33 are wholly below the limit and 3
  cross it; without the liquid, those 36 are 0.3 to 9 % short of the reference in
  their pressure change.
- **Last interval of the composite inflow curve.** Beyond the maximum oil rate the
  curve is a straight line with the slope of the curve where it ends, `(f_w + 9 f_o)/J`
  for a water cut `f_w`, an oil fraction `f_o` and a productivity index `J`. Takacs
  (2015, Eq. 2.59) takes that slope as a secant of the curve over the last 0.1 % of the
  maximum oil rate, which is 1 to 2 % lower in a reservoir at or below its bubble
  point, and lower the further the reservoir pressure is above it: 8 % in its oil term
  at three times the bubble point and 21 % at ten times. With the slope of the curve
  the maximum liquid rate is up to 0.33 % lower.
- **Temperatures of a pipe with several sections**: a traverse is given the
  temperature of the surroundings at the two ends of the pipe only. In a well it is
  taken as linear in elevation between them, one geothermal gradient (Brill & Mukherjee
  1999, Eq. 2.104), so that a horizontal part is at one temperature and a flowline
  after the wellhead at that of the surface. In a level pipe there is no elevation to
  follow, and in a line over hills that ends near the elevation of its start a profile
  in elevation would send the hills far beyond the two temperatures: there it is
  linear in the distance along the pipe, and the fluid is at that temperature with
  either temperature model. The line between the two is rodlift's own: a pipe is a well
  when its net rise is at least half of the height it travels, up and down, over its
  sections, which keeps the surroundings within half of the temperature difference
  beyond either end. A well with an undulating horizontal part is one; so is any pipe
  that only climbs, however gently, so a flowline that climbs at two slopes takes
  the temperature difference in proportion to the height gained. Two temperatures
  cannot describe a well followed by a line that climbs or descends far from the
  wellhead: run the two as separate traverses. With the Shiu & Beggs model the fluid
  follows Ramey's solution in each section (Shiu & Beggs 1980, Eq. 2; Brill &
  Mukherjee 1999, Eq. 2.113), entering it at the temperature at which it left the one
  before, with a relaxation distance from the section's own diameter. Shiu & Beggs
  fitted one relaxation distance to each well, from its temperature at the surface;
  one for each section is rodlift's extension to a pipe of several sizes, and to a
  level line after the wellhead, which their wells did not have.
- **Hasan & Kabir in downward flow** is outside the model: slip uses its horizontal limit
  and the warning of a method outside its inclinations is issued.
- **Hasan & Kabir churn boundary** uses the Hewitt & Roberts curve given in the paper's
  Appendix at all pressures; the paper suggests Porteous' method below 10 atm. The text
  of the paper ends the curve at `ρ_L v_sL² = 3,300 lbm/(ft·s²)` (Eq. 9), beyond which
  "the existing flow pattern is either dispersed bubbly or annular" (p. 265); the
  Appendix gives it without that end, and rodlift follows the Appendix, so that a
  faster liquid that is neither bubbly nor annular by their criteria is slug or churn
  flow.
- **Hasan & Kabir: the order of the flow-pattern criteria.** The Appendix of the paper
  gives one criterion for each pattern and no order among them, and so does the
  deviated-well paper (its Eqs. 4 to 7). That of annular flow is a gas velocity alone
  (Eq. 13), which a dense gas reaches in a flow that is bubbly by the criteria of bubbly
  flow. rodlift asks the two criteria of bubbly flow first, then that of annular flow,
  then the curve between slug and churn flow. The paper has the transition to annular
  flow "from churn or slug flow" and writes Eq. 13 for a void fraction that "approaches
  unity" (p. 266), where its bubbly flow has one below 0.25, or below 0.52 with
  dispersed bubbles. Up to 1.1 the criterion of annular flow was asked first
  ([Scope and limitations](scope.md), *Annular flow of Hasan & Kabir*).
- **Chew & Connally above Rs = 1600 scf/STB** (the end of the authors' table): A and b
  are extrapolated along the last tabulated segment, as Brill & Beggs (1991) allow "with
  caution", held constant above 2500 scf/STB, and a warning is issued.
- **Annulus void fraction** (Hasan, Kabir & Rahman 1988) is used as published,
  including its drop at the bubbly/slug transition (Eq. 29): the void fraction falls
  from 0.25 to the slug-flow value (by up to about 0.09), so the pump intake pressure
  from a fluid level can fall slightly when the casing pressure rises across it.
- **Chierici mist flow**: the paper gives no bound on the liquid-film thickness;
  rodlift limits it to a quarter of the diameter.
- **Dissolved-gas gravity**: Katz's chart value (Brill & Mukherjee 1999, Eq. B-33) is
  limited so that the free-gas material balance (Eq. B-35) gives γ_gf ≥ 0.56 (Eq. B-34);
  the books give no upper limit. The limit tends to the total-gas gravity at the bubble
  point, so the oil density no longer jumps there (by about 4 % for a 35 °API oil with
  150 m³/m³ of gas) and gas mass is conserved. The 0.56 of those equations is the
  gravity of methane, the lightest component of a natural gas. The free gas keeps the
  N₂, CO₂ and H₂S fractions of the produced gas, so rodlift applies the limit to its
  hydrocarbons: 0.56 (1 − Σy) + 0.967 y_N₂ + 1.52 y_CO₂ + 1.18 y_H₂S, and never above
  the gravity of the produced gas. The gas dissolved in the water, which the balance
  of the books does not include, is counted with the gas dissolved in the oil, at the
  same gravity, and its mass is part of the water density: the fluid in situ weighs
  what was produced, at every pressure.
- **Water viscosity beyond its chart**: the fit of Van Wingen's chart (Brill & Beggs
  1991, p. 2-54) is an exponential of a parabola in the temperature, with its minimum
  at 373.1 °F (462.7 K), and the points of the chart end at 320 °F. Up to the minimum
  the fit is used as it is printed; from there up the viscosity is held at the minimum,
  0.173 mPa·s for pure water, where the fit would rise to 0.28 mPa·s at 550 K and
  0.58 mPa·s at 600 K. Outside 30 to 320 °F the function gives a
  `CorrelationRangeWarning`. The chart of Matthews & Russell (Brill & Mukherjee 1999,
  Fig. B-20) reads 0.15 mPa·s at 320 °F, 0.12 at 373 °F and 0.11 at 390 °F for fresh
  water, where the fit has 0.18, 0.17 and the held 0.17.
- **Gas-oil surface tension beyond the chart**: Baker & Swerdloff's reduction for
  dissolved gas ends at 2,800 psia, with 12 % of the dead-oil value. Brill & Beggs
  (1991, p. 2-65) allow the chart to be continued while it stays positive; its last
  segment reaches zero at 3,700 psia. The measurements that they reproduce (Fig. 2.39,
  after Katz et al.) show about 1 mN/m at 3,000 psia and no tension above about
  5,000 psia, where gas and oil are miscible. rodlift continues the last segment and
  keeps 1 mN/m from where that is reached (about 3,400 psia, 24 MPa): the flow
  correlations divide by the surface tension, and a black-oil model has no miscible
  state.
- **Oil above the bubble point**: the compressibility correlations give the isothermal
  compressibility at a pressure, c_o = −(1/B_o) dB_o/dp (Trube 1957, Eq. 1), so the oil
  formation volume factor is B_o = B_ob exp(−∫ c_o dp), integrated from the bubble point
  (from the last row of a `PVTTable`, up to which B_o is the table's and c_o the slope
  of its rows), and its slope is the compressibility reported.
  With Vazquez & Beggs' c_o = A/p it is B_ob (p_b/p)^A; Trube's chart is integrated
  exactly. Brill & Beggs (1991, pp. 2-9 to 2-9b) and Brill & Mukherjee (1999, Eqs. B-16
  and B-19) approximate it by B_ob exp[c_o(p) (p_b − p)], for a compressibility that "can
  be considered" constant. With c_o = A/p that form compresses the oil less (its exponent
  is (1 − p_b/p)/ln(p/p_b) of the integral, 0.82 at 1.5 p_b), and its slope is not the
  compressibility reported; Spivey, Valkó & McCain (2007) explain that the exponential
  form needs a compressibility averaged over the pressures. The pump chamber compresses
  its oil the same way.
- **Oil with little or no gas**: the compressibility correlations were fitted to oils
  with gas, at pressures above their lowest one, p_low: 126 psig (0.97 MPa) for Vazquez &
  Beggs (the lowest pressure of their compressibility data as two secondary sources
  reproduce it; the paper's own table was not obtained), the pseudo-critical pressure for
  Trube, whose chart starts at a pseudo-reduced pressure of 1. An oil with little gas has
  its bubble point near atmospheric pressure, where c_o = A/p is large: integrated from
  there, it compressed a 30 °API oil with almost no gas by 9.6 % from atmospheric
  pressure to 20 MPa at 380 K. Its compressibility is therefore joined to that of a
  gas-free crude oil, the compressibility factor of API MPMS Chapter 11.2.1, linearly in
  the bubble point (weight 0 at atmospheric pressure, 1 at p_low), and the same oil is
  now compressed by 2.2 %. No published rule for such a join was found; this one is
  continuous in the gas content and leaves the correlations unchanged within their
  data. An oil without gas (`gor=0`) is the limit of one whose gas goes to zero: its
  bubble point is atmospheric pressure, its volume factor there that of the oil-FVF
  correlation without gas (the dead oil that any fluid leaves at atmospheric pressure),
  and it is compressed above it as a dead crude oil. That volume factor is the thermal
  expansion of a dead crude oil of ASTM D1250-80 / API MPMS 11.1 within 2.6 % (Standing),
  3.8 % (Kartoatmodjo & Schmidt), 4.0 % (Vazquez & Beggs) and 6.0 % (Glasø) for 15 to
  45 °API and 300 to 420 K. Until 0.5.0 a gas-free oil had a constant volume
  (B_o = 1, no thermal expansion: 13 % too small at 45 °API and 420 K), while the pump
  chamber compressed it with Vazquez & Beggs' correlation evaluated with no gas and a
  gas gravity of zero, about ten times a dead oil's compressibility.
- **Oil compressibility not below that of the gas-free oil**: gas in solution makes an
  oil more compressible, not less, and both correlations go below the gas-free oil
  outside their data. Vazquez & Beggs' A is negative for a cool heavy oil with little
  gas, and their A/p falls with pressure, as Trube's chart does: McCain (1991, p. 267)
  finds their values "generally low, by as much as 50% at high pressures", and notes
  that the paper gives no temperature range for its data. Until 0.5.0 a negative value
  was taken as zero, and a cool heavy oil got stiffer as gas was added: at 15 °API, a
  gas gravity of 0.7, 290 K and 20 MPa, 5.5·10⁻¹⁰ 1/Pa without gas, nothing from 3.5 to
  35 m³/m³ of gas (an incompressible oil), and 3.4·10⁻¹⁰ 1/Pa with 60 m³/m³. The
  compressibility is now c_o = (1 − w) c_dead + w max(c, c_dead), with c the
  correlation's value, c_dead the compressibility factor of API MPMS Chapter 11.2.1
  and w the weight of the item above. The integral is exact across the pressure at
  which the correlation meets c_dead: A/c_dead for Vazquez & Beggs, and cell by cell
  for Trube's chart. Two sets of measured densities support it. A 19 °API oil
  recombined with 96 to 207 scf/STB of methane, measured at 80 °F from four bubble
  points up to 5,015 psia (Sharma 1990, Table 3), has mean compressibilities of 5.2 to
  5.7 (10⁻⁶ 1/psi), larger with more gas: Vazquez & Beggs' correlation gives 0 to 31 %
  of that compression, and c_dead, 4.16, gives 73 to 81 %. A gas-free bitumen of
  1,018 kg/m³, far beyond the 934 kg/m³ at which the data of the standard end, has
  the compressibility of its equation within −1.1 to +5.5 % (Saryazdi 2012, Table B-1;
  0.1 to 10 MPa, 19 to 125 °C). No warning is issued where the correlation is positive
  and below c_dead, which a typical oil reaches inside the pressures of the
  correlations' data: at 37 MPa for a 30 °API oil with 500 scf/STB at 180 °F, whose
  volume factor at 60 MPa is 0.5 % smaller than the correlation alone gives. The limit
  of this choice is that c_dead does not depend on the pressure, as in the standard,
  whose data end at 4.9 MPa and which notes that the mean compressibility "could
  possibly decrease by about 0.00073 percent per kilopascal". The equation fitted by
  Burgess, Bamgbade & Gamwo (2018) to the measured densities of a dead crude oil gives
  a compressibility that falls by 12 % up to 20 MPa and by 21 % up to 40 MPa at 323 K:
  at such pressures c_dead is that much too large for an oil with little gas. The pump
  chamber compresses its oil the same way.
- **Oil viscosity not above that of the gas-free oil**: gas in solution makes an oil
  less viscous, and both correlations for the undersaturated oil go above the gas-free
  oil outside their data. Those of Vazquez & Beggs are of oils with 90.3 scf/STB of gas
  and more, at 141 to 9,515 psia (Brill & Mukherjee 1999, Sec. B.3.5.3), and their μ_ob
  (p/p_b)^m multiplies the viscosity of any oil without gas by 1.8 at 10 MPa and by 3.9
  at 20 MPa. Above the bubble point the viscosity is now min[μ, max(μ_dead, μ_ob)], with
  μ the value of the correlation, μ_ob the viscosity at the bubble point and μ_dead =
  μ_od exp[α (p − p_atm)] that of the same oil without its gas, where α = 5.50318·10⁻⁵ +
  3.77163·10⁻⁵ μ_od^0.278 per psi and μ_od, in cP, is the dead-oil viscosity. This is
  the law of Kouzel (1965), from data of 1.22 to 134 cP and 423 to 6,015 psi, as Fotias,
  Georgakopoulos & Gaganis (2022, *Energies* 15(24), 9320, Tables 1 and 5) reproduce it;
  the paper itself was not obtained. Its two coefficients are 0.0239 and 0.01638 in base
  10 and per 1,000 psi, which speaks for the print. The maximum is there because the
  correlations for the gas in solution give a very thin oil more than its dead oil has.
  Measured viscosities support the law (Motahhari 2013, PhD thesis, University of
  Calgary, Tables E.4 to E.6). Of two heavy oils without gas, nine isotherms start at
  8.6 to 187 mPa·s at 0.1 MPa: their 36 values from 2.5 to 10 MPa are 2.4 % off on
  average and 10 % at most, where the correlation of Vazquez & Beggs alone is 24 % off
  on average and 41 to 56 % too high at 10 MPa. The others lie outside the data of the
  law: from 800 to 5,000 mPa·s the result is 13 to 18 % too high at 10 MPa, and a
  condensate of 0.35 mPa·s is within 4 %. A join like that of the compressibility was
  tried and not taken: with a weight that grows linearly with the bubble point, up to 1
  at 141 psia, the viscosity at a given pressure rises with the gas content, up to 2.5
  times that of the oil without gas. The limit has no parameter of its own, is
  continuous in the pressure and in the gas content, and does not act on an oil with
  50 m³/m³ of gas or more up to 50 MPa (60,000 random oils of 12 to 45 °API). It is not
  a correlation for an oil with a little gas, for which the default one can still give
  as much as the gas-free oil has.
- **A laboratory table away from its temperature**: a `PVTTable` is the oil at the
  temperature of its sample, and until 1.1.0 it was used as it is at every one. Where it
  has its `temperature`, T_t, the chosen correlations say how the oil at T differs from
  it. They are asked for differences and ratios between the two temperatures and not for
  values, so that any table is given back at T_t, to the last bit, and a table made from
  the correlations is the correlations at every temperature. R_s is that of the table at
  p + p_c(R, T_t) − p_c(R, T), with p_c(R, T) the bubble point of the correlation for R
  and R the value that it has at p and T; the bubble point of the table moves by the
  same difference at its own R, and not below atmospheric pressure. McCain (1990, pp.
  322-323) brings a table of correlations to a measured bubble point in this way, by one
  difference of pressure for every row. B_o is that of the table times the ratio of the
  correlation's at T and at T_t for the same R_s. The rows above the bubble point stay
  as far above it, and their compressibility is multiplied by the ratio of those of the
  gas-free oil at T and at T_t (API MPMS Chapter 11.2.1). Two sets of measurements
  support this. Sage (1931, Figs. 10 and 11) dissolved the gas of a well in its oil, of
  60.8 °API, at 140 and at 200 °F. The table of 140 °F has 16.3 % too much gas at 200 °F
  as it is, on average from 454 to 1,928 psig; with its temperature it is 1.0 % too much
  with Standing's correlation, 4.8 % with Lasater's and 7.1 % with Glasø's, and 5.1 %
  too little with Vazquez & Beggs' and 8.5 % with Kartoatmodjo & Schmidt's. The
  correlations themselves give this oil 35 to 111 % too much gas at 140 °F. Motahhari
  (2013, PhD thesis, University of Calgary, Tables E.4 and E.6) measured the densities
  of a heavy oil and of a condensate without gas from 25 to 175 °C. At 5 MPa the volumes
  of the table of 100 °C are up to 5.1 % off for the heavy oil as they are, and 12.8 %
  for the condensate; with the temperature they are nearer at each temperature with each
  of the four correlations, and up to 1.9 and 6.8 % off with the default one,
  Standing's, up to 3.8 and 8.8 % with the least accurate. The compression from the
  first pressure to 10 MPa is up to 0.38 and 3.20 % of the volume off as it is, and up
  to 0.07 and 1.25 % with the temperature. The ratio of the chosen compressibility
  correlation's values, each at its bubble point, was tried for the rows and not taken:
  for oils with 5 to 20 m³/m³ of gas Vazquez & Beggs' value at 25 °C is 5 to 24 % of
  that at 100 °C, while four oils with at most 1.9 % of gas by mass had, at 19 to 25 °C,
  61 to 84 % of their compressibility at 100 °C (the same thesis, with Tables E.19 and
  E.20, between 5 and 10 MPa). A table without a temperature is still used as it is.
  `pressure_traverse` reports it where the temperature changes by more than 10 K along
  the pipe: 10 K below its temperature it gives 4.4 % too little gas in solution at the
  same pressure, a bubble point 3.9 % too high and a density of the oil 0.9 % too low
  (the medians of 297 oils drawn at random, with the default correlations).
- **Trube's compressibility chart** (Trube 1957, Fig. 1) is held as a table of its nine
  lines, for pseudo-reduced temperatures of 0.40 to 1.10, traced on the paper's chart
  and read at 15 pseudo-reduced pressures from 1 to 40, where the chart starts and
  ends: within about 2 % of the printed lines. It is read linearly on the chart's
  log-log axes, and the chart says nothing beyond its edges, where rodlift continues
  each line straight: below a pseudo-reduced pressure of 1, beyond 40, beyond the first
  and the last line, and above the top of the chart (a pseudo-reduced compressibility of
  0.1), through which the lines of 0.95, 1.00 and 1.10 leave it at pseudo-reduced
  pressures of 1.5, 2.6 and 3.1. The table reproduces what the paper's examples read:
  0.00637, 0.00519 and 0.00386 against Trube's 0.0064, 0.0053 and 0.0040 (Example 2),
  and a product c_r p_r of 0.047 to 0.050 on the straight part of the line of his
  Example 1, where he reads 0.047; Brill & Beggs (1991, Example 2.2) read 0.01 where
  the table has 0.0097. The same examples give the accuracy to expect of the method.
  Against the five compressibilities measured in them, Trube's own values are 12 %
  above to 10 % below; rodlift's are 19 %, 7 % above and 3 % below in Example 1 (by its
  own route from the oil and gas gravities and the gas-oil ratio, which finds a
  pseudo-reduced temperature of 0.795 and a pseudo-critical pressure of 531 psia where
  he has 0.79 and 520), and 8 % above and 9 % below in Example 2 (at his pseudo-reduced
  temperature and pressure, since that example starts from a measured gradient of the
  reservoir liquid).
- **Dukler's holdup chart, between its curves.** Brill & Beggs (1991, Fig. 4.4) give the
  chart with curves for ten Reynolds numbers, from 100 to 200,000, and one for an
  infinite Reynolds number, and do not say how to read between them. rodlift reads it in
  the logarithm of the Reynolds number between two of the ten, which are 2 to 5 times
  apart, and in its inverse from 200,000 on, so that the last curve is met at infinity.
  The chart bears this out: each of the nine curves that have a neighbour on both sides,
  left out and read from the two at the ten liquid fractions of the table below 1, comes
  out 5 % off on average and 15 % at most. Up to 1.1 the chart was read in the Reynolds
  number itself, with the last curve at 10⁷: 20 % off on average and 102 % at most, and
  a holdup below the no-slip one beyond 10⁷. In the worked example of the book the
  Reynolds number is 7.4 million, and the holdup is read from the curve of an infinite
  one, 0.02 (p. 4-15): rodlift has 0.0209, and had 0.0232.
- **Dukler's holdup, one solution.** The Reynolds number of the chart depends on the
  holdup, which the book finds by trial and error, "Agreement within 5% is considered
  close enough" (p. 4-13). rodlift solves the equation. With the reading above it has
  one solution unless the gas is lighter than 1.2×10⁻⁴ of the liquid. More than one
  takes a slope `-d ln H/d ln Re` above 1, and the chart has that only between the
  curves of 100,000 and 200,000, at liquid fractions of 0.003 to 0.01, where it is 1.03
  at most. With the reading of before there was more than one in some flows near the
  atmospheric pressure, and the holdup stepped from one to another.
- **Dukler friction factor** in laminar flow uses 16/Re; the paper gives only the
  turbulent smooth-pipe equation.
- **Aziz, Govier & Fogarasi slug flow** uses the paper's Eqs. 9–10 and 24 (also the form
  reproduced by Brill & Mukherjee), not its alternative slug-unit form (Eqs. 22, 24a)
  that the authors' program uses.
- **Aziz, Govier & Fogarasi surface tension**: the two groups of the flow-pattern map,
  the rise velocities of bubble and slug flow and the film of mist flow take the surface
  tension of the liquid and its gas at the flowing conditions, as the paper defines σ
  (p. 39) and as Example 4.5 of Brill & Mukherjee (1999) computes. The program printed
  with the paper does not: it reads one surface tension for each well, and the
  subroutines of the density and of the friction (`DENS1`, `FRIC1`) set `SIGMA = 0.162`
  before they use it, in lbm/s², which is 73.5 mN/m, the surface tension of water. As a
  subroutine is given the variable itself and not a copy of it, the subroutine of the
  map (`REGM1`) has the value of the data at the first point of a well at most. Both
  groups of the map have σ to the power −¼: an oil and its gas at 2 mN/m are 2.5 times
  further along both axes than with the surface tension of water, and mist flow comes
  with less than half the gas. rodlift has mist flow in wells 27, 45 and 47 of the
  paper's Table 1, which has none. In a computation made for this page, with 73.5 mN/m
  in the whole method, wells 45 and 47 were in slug flow over their whole depth, as the
  table has them. Well 27 kept mist flow at its top, and had free gas down to its
  bottom, where the table has single-phase flow over 60 % of the depth: the reason was
  not found ([Scope and limitations](scope.md), *Mist flow of Aziz, Govier & Fogarasi*).
- **Diagnostic damping**: Everitt & Jennings' closed-form damping coefficient (their
  Eq. 10, also in Takacs 2015) divides by √2·π where an energy balance of a string in
  simple harmonic motion gives π²/2, so it is about 11 % high; `estimate_damping` uses the
  energy balance itself (their iteration), solved by a secant method, and the closed
  form only as a starting value.
- **Optimum counterbalance**: the sources give two criteria with different results for the
  same well (equal up- and downstroke peak torques, and minimum cyclic load factor);
  `optimum_counterbalance` offers both, equal peaks by default and solved exactly rather
  than with the published linearisation.
- **Inclined downward dispersed bubbles** are also capped by the maximum-packing void
  fraction 0.52, a limit the inclined-flow paper does not state (it comes from the
  vertical-downflow paper).
- **Barnea's annular-flow transition** uses C = 0.046, n = 0.2 for the gas friction
  factor; the paper prints these values only for the liquid film.
- **Oliemans** uses the Lockhart & Martinelli holdup, which Brill & Beggs (1991) report
  worked best with the method; their worked example uses Eaton's holdup instead.
- **Flow in an annulus** (`PipeSection.inner_string_diameter`, used for the tubing-rod
  annulus by `discharge_pressure`): the superficial velocities and the mass rates are
  those of the true flow area, and each correlation is evaluated with the hydraulic
  diameter in the place of the pipe diameter, for friction and for its holdup and
  flow-pattern groups alike. This is the usual way to apply pipe correlations to an
  annulus; none of them was developed for one. One thing is put back: in the laminar
  flow of one phase the friction factor is that of an annulus
  (`annulus_friction_geometry`: 1.47 times that of a pipe of the hydraulic diameter for
  ⅞ in rods on the axis of 2⅞ in tubing, 0.68 times for rods that lie on its wall).
  The string is on the axis unless `inner_string_eccentricity` says otherwise, and
  `discharge_pressure` takes the rods as centred: real rods are neither centred nor on
  the wall along a whole well, and couplings and guides are left out. Turbulent flow
  and the flow of gas and liquid together use the hydraulic diameter alone.
- **A string that nearly touches the wall, or a very narrow annulus.** The series of
  the eccentric annulus cannot be summed at an eccentricity of 1 or for a diameter
  ratio near 1. From an eccentricity of 0.999 the friction-geometry parameter goes in a
  straight line to its limit for a string on the wall, and above a diameter ratio of
  0.998 the limit of a narrow gap is used, `24/(1 + 3e²/2)`. Both limits are derived
  from the equations of the monograph and are not in it; each is within 1 part in 10⁶
  of the series.
- **Pump displacement** is the plunger stroke relative to the pump barrel, so tubing
  stretch reduces it for unanchored tubing. The liquid rate comes from the effective
  stroke, the part of it with the standing valve open.
- **Fluid in the pump chamber**: Takacs (2015) describes the compression of the free gas
  alone, over an incompressible liquid. rodlift adds the compressibility of the oil
  (that of an undersaturated oil whose bubble point is the intake pressure) and of the
  water, takes the same law for the expansion of the fluid left between the valves on
  the upstroke, and treats gas and liquid as a uniform mixture.
- **A pump that fills partly**: the fluid pound of the handbook has low-pressure gas over
  the liquid in the barrel, and its pump fillage is the net stroke over the gross stroke
  of a card (Takacs 2015, p. 479). The `fillage` of rodlift is of what the pump takes in:
  the part of that volume, at the intake pressure, that is the fluid of the well, with
  the rest as gas mixed with it. For a liquid without free gas at a low intake pressure
  the two are one number, the 50 % of the handbook's sample case; with free gas in the
  fluid, or at a higher intake pressure, the card reads more than the barrel holds of
  liquid, as the handbook says of its Fig. 6.34 (p. 484). The gas has the gravity of the
  free gas of the fluid at the intake, and it goes up the tubing with the fluid. In the
  search of an operating point it is there in any amount: there is no gas balance of the
  annulus.
- **Pump tagging**: the contact of the plunger and the standing valve is not modelled.
  `dead_space` is the valve spacing with the polished rod at the bottom of its stroke
  and the rod string at rest; a plunger that travels further than that below its
  position at rest takes the bottom of the pump chamber down with it, so the run is
  that of the same pump with the standing valve lower by the distance passed, which
  `min_valve_spacing` reports as a negative number, with the status `"pump_tagging"`.
  The rate and the stroke of the pump as it is spaced are then NaN, and those of the
  simulated pump are reported as `respaced_liquid_rate` and `respaced_pump_stroke`. Only the last cycle is judged: a run starts from rest, and its
  first cycles can reach lower than the periodic cycle does. The chamber keeps its
  bottom until the plunger is below the standing valve again, so a travelling valve
  that closes a second time on the way down closes on the chamber of the pump with the
  valve lower. One that closes where the plunger turns above the standing valve, as
  after a start-up that passed the valve, closes on the chamber between the valves
  (*The plunger at the standing valve* in [Rod string and pump](theory/rod-pump.md)).
- **Strokes of a period**: `pump_stroke` is the range of the plunger positions in the
  last cycle, a period of the polished rod from one bottom of its stroke to the next, and
  `effective_pump_stroke` and the liquid rate are the fluid that came in during that
  period. What a pump takes in is never more than its plunger rises in the period, all
  the rises added, which the tests hold for any run: of the well of the tests, and of
  wells of 500 to 2,500 m at 5 to 20 strokes/min. Where the plunger rises once in a cycle
  that repeats, the period holds what that rise takes in, wherever it is cut, and the
  effective stroke is a part of the stroke: all of it for the pump that is simulated in
  place of a tagging pump, which has no fluid left between its valves.
- **A plunger that rises more than once in a cycle**: in some fast wells the plunger
  rises, falls back and rises again within one stroke of the polished rod, and with ideal
  valves the pump takes in fluid on each rise. The effective stroke is then above the
  stroke in the cycle that repeats, and the liquid rate above the liquid of
  `pump_displacement` in the same ratio: a volumetric efficiency above 100 %, with the
  status `"ok"` and no warning of it. `pump_displacement` stays the volume that the stroke
  sweeps, the usual displacement of a pump. In 4,800 random wells of 200 to 4,000 m, at 2
  to 20 strokes/min and with strokes of 0.6 to 5 m (3,563 of them `"ok"`), this happened
  in 5, all at 14.7 to 18.3 strokes/min and with no free gas at the pump (two of them
  with the warning of a polished-rod load below zero, the other three with none). Each
  plunger rose over the stroke and a second time by 56 to 251 mm, four of them by a few
  millimetres more besides, and the effective stroke was 1.00002 to 1.043 times the
  stroke, the same after 300 cycles. One of these wells is in the tests, at 1.030 times
  its stroke.
- **Strokes of a cycle that does not repeat**: a run ends within a tolerance of the cycle
  that repeats, or after the `cycles` asked for. Its plunger then turns lower or higher,
  sooner or later than a period before, and a plunger with nothing under it takes in
  fluid from the first millimetre that it rises: the period can hold the first fluid of
  the next upstroke besides that of its own, and `respaced_effective_pump_stroke` is then
  above `respaced_pump_stroke`. In the well of the tests (1,500 m, a 2.5 m stroke), with
  a gas-oil ratio of 5 to 20 m³/m³ and 0.4 to 0.7 MPa at the intake, that happened in
  110 of 7,510 tagging runs of one to six cycles from rest, by up to 11 mm, and in 35 of
  2,442 tagging runs that ended by themselves, by 0.14 mm at most, a difference that goes
  away as the run goes on. With up to 200 m³/m³ and up to 6 MPa it happened in 7 of 6,973
  tagging runs of one to six cycles and in none of 1,179 that ended by themselves. It did
  not happen with no gas (1,647 tagging runs), nor in a pump of that well that does not
  tag (32,896 runs).
- **A pump that does not pump**: the status `"not_pumping"` is that of a last cycle in
  which no fluid comes in through the standing valve, or none leaves through the
  travelling valve. A gas-locked pump ends there, and so does a pump whose rods and
  tubing stretch under the fluid load by as much as the polished rod travels, which does
  not pump a liquid either; a pump can have something of each, and the status does not
  tell them apart. The warning therefore names neither a cause nor a cure. It gives the
  travel of the plunger in its barrel, and the travel that the fluid left between the
  valves at their closest takes to go from the discharge pressure to the intake
  pressure, where the standing valve opens: `min_valve_spacing` times the ratio of the
  volumes of that fluid at the two pressures, less one (*The fluid between the valves*
  in [Rod string and pump](theory/rod-pump.md)). In a cycle that repeats, a plunger that
  travels less than that takes in nothing, and what a plunger that rises once travels
  beyond it is the effective stroke. The tests hold both for any fluid, dead space,
  fillage and stroke in the well of the tests, within the tolerance at which a run ends;
  and between two dead spaces 0.02 mm apart, of which one pumps and the other does not,
  the two travels differ by less than 0.1 mm. A cycle that does not repeat can differ,
  as in a run of a few given `cycles`, which starts from rest with the chamber at the
  discharge pressure. Its plunger can travel more than that and take nothing in, where
  the chamber held more fluid on the way up than fits between the valves at their
  closest, and gave it out on the way down; or the pump can take fluid in and give none
  out. The warning says of either that the cycle is not one that repeats. In 4,000
  pumps drawn at random on the rods of the tests, at 4 to 16 strokes/min, the run that
  ends by itself did not pump in 1,818, each with a plunger that travelled less than its
  fluid takes. Of their 16,000 runs of one to four cycles from rest, 7,354 did not pump:
  in 73 of these (58 after one cycle) the plunger travelled more than its fluid takes,
  and in none did fluid come in. A run in which it does is in the tests.
- **Loads** are counted from atmospheric pressure: the fluid pressure on the lower end
  of the rods, on the shoulders at the changes of rod diameter and on the polished rod
  is gauge, which is what a load cell at the surface reads.
