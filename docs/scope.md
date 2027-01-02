---
description: >-
  What the models of rodlift cover and where they stop: fluid properties, multiphase
  flow, sucker-rod pumping, inflow and nodal analysis.
---

# Scope and limitations

rodlift implements published, mostly empirical, production-engineering methods. This
page says what the models cover and where they stop, so that results are used within
their limits. The [verification page](verification.md) shows, method by method, how
each one has been checked.

## Fluid properties

- **Black-oil model only.** Oil, gas and water are described by stock-tank gravities,
  the producing gas-oil ratio and water cut. There is no compositional (equation of
  state) model, no condensate or volatile-oil treatment and no wax or asphaltene model.
- **Empirical correlations.** Each correlation was fitted to a particular data set. Where
  the published range of a correlation is coded, using it outside that range emits a
  `CorrelationRangeWarning`; many correlations have no range check, so staying close to
  the conditions they were developed for is the user's responsibility.
- **Laboratory PVT tables** (`PVTTable`) replace the Rs and Bo correlations up to the
  table's bubble point; they are not extrapolated above it. There the oil is
  undersaturated: Rs is held at its bubble-point value, and Bo follows the table's own
  rows up to the last one; beyond it the oil is compressed by the integral of the
  oil-compressibility correlation from the last row. Between the bubble point and the
  last row the compressibility reported is the slope of the table, −(1/Bo) dBo/dp of
  the interpolated Bo, and the pump chamber compresses an oil taken in above the bubble
  point along the same rows. Those rows should be the ones of the undersaturated oil,
  and the table should have a row at the bubble point: a table whose Bo rises with
  pressure above its bubble point is reported with a `RodliftWarning` when it is
  created, and used as given. Rs is kept
  between zero and the producing GOR; a table whose Rs at the bubble point differs from
  the producing GOR by more than 1 % is reported with a `RodliftWarning` when the fluid
  is created.
- **A laboratory table is the oil at one temperature**, that of its sample, and a well
  has many: an oil that cools shrinks and holds more gas. With the temperature of the
  sample, `PVTTable(..., temperature=...)`, the chosen correlations of Rs and Bo say
  what changes between it and another one: the oil holds what the table holds at the
  pressure where the correlation has the same Rs at the temperature of the table, the
  bubble point and the rows above it move with it, and Bo changes as that of the
  correlation does. This is worth what the correlation is worth for the oil at hand: for
  one light oil of 140 °F taken to 200 °F the gas in solution is 1 to 9 % off on
  average, by the correlation, where the table as it is has 16 % too much ([Modelling
  choices](verification.md#modelling-choices)). A table without a temperature is used as
  it is at every one, as until version 1.1. `pressure_traverse` reports it with a
  `RodliftWarning` where the temperature changes by more than 10 K along the pipe; 10 K
  below its sample an oil is about 1 % denser than the table says. `BlackOil` does not
  report it, since it is given one state at a time. One table has one temperature:
  rodlift does not interpolate between the tables of several.
- **A pump steps at the bubble point of a laboratory table.** The pump chamber
  compresses an oil taken in at the bubble point of its table or above it along the rows
  of the table. An oil taken in below it holds less gas than the oil of those rows, and
  a table has no rows for it above the intake pressure: the chamber compresses it by the
  oil-compressibility correlation. The two do not meet at the bubble point, so the
  results of a run step where its intake pressure passes it, by as much as the
  correlation is from the rows. For an oil of 32 °API that shrinks by 1.2 % from 6 to
  18 MPa along its table and by 2.0 % by the correlation, the rate of four pumps steps
  by 0.4 to 1.1 % at 6 MPa, and the peak polished-rod load by 0.5 to 2.9 %. Without a
  table nothing steps.
- **Oil with little or no gas.** The oil-compressibility correlations were fitted to
  oils with gas, above a lowest pressure. An oil whose bubble point is near atmospheric
  pressure has its compressibility joined to that of a gas-free crude oil (API MPMS
  Chapter 11.2.1); an oil without gas is the limit of one whose gas goes to zero, and
  is compressed from atmospheric pressure as a dead crude oil.
- **Oil compressibility below that of the gas-free oil.** Gas in solution makes an oil
  more compressible, so above the bubble point the compressibility of the oil is not
  taken below that of its gas-free oil (API MPMS Chapter 11.2.1). The correlations go
  below it outside their data. Vazquez and Beggs' is negative for a cool heavy oil
  with little gas, and emits a `CorrelationRangeWarning`. Both fall with pressure and
  pass the gas-free value, without a warning: Vazquez and Beggs' at about twice the
  bubble point (37 MPa for a 30 °API oil with 89 m³/m³ of gas at 355 K), Trube's
  chart at 1.7 to 3.7 times it for the oils tried. The gas-free value does not depend
  on the pressure, while the compressibility of a dead crude oil falls by about 12 %
  up to 20 MPa and 21 % up to 40 MPa: at such pressures it is that much too large for
  an oil with little gas. A measured compressibility can be given as rows of a
  `PVTTable` above its bubble point.
- **Viscosity of an oil with little or no gas.** Gas in solution makes an oil less
  viscous, so above the bubble point the viscosity of the oil is not taken above the one
  that it has without its gas, which grows with the pressure by the exponential law of
  Kouzel (1965). The correlations were fitted to oils with gas. The default one, Vazquez
  and Beggs', is a power of pressure over bubble point: alone it makes a 25 °API oil
  without gas 3.9 times as viscous at 20 MPa and 330 K as at atmospheric pressure
  (48.4 mPa·s for 12.4), and with the limit it has 18.0 mPa·s. No warning says where the
  limit acts. It is a limit and no more: with 5 m³/m³ of gas the same oil still has the
  18.0 mPa·s that it has without any, where Beal's correlation, which is linear in the
  pressure, gives 12.1 (`Correlations(undersaturated_oil_viscosity="beal")`). Kouzel's
  law was fitted to oils of 1.22 to 134 mPa·s. It gives oils of 800 to 1,300 mPa·s 13 to
  14 % too much at 10 MPa, and for one of 5,000 mPa·s it is above the default
  correlation, which is itself 18 % too high there. The function
  `oil.undersaturated_oil_viscosity` is the correlation alone, and gives a
  `CorrelationRangeWarning` for Vazquez and Beggs' above a bubble point below 126 psig
  (0.97 MPa), the lowest pressure of their data.
- **Dead-oil viscosity of a cold oil.** The default correlation, Beggs and Robinson's,
  was fitted between 70 and 295 °F (21 to 146 °C). Below that it rises steeply: at
  60 °F a 30 °API oil has nine times the viscosity that Beal's or Glasø's correlation
  gives, and a 15 °API oil at 10 °C has 460 Pa·s. It therefore emits a
  `CorrelationRangeWarning` outside those temperatures, which include the standard
  temperature and a cool wellhead or flowline. For a cold oil, choose another
  correlation (`Correlations(dead_oil_viscosity="beal")`) or give measured viscosities.
  The three correlations written in °F (Beggs and Robinson, Glasø, Egbogah and Ng) have
  no finite value at 0 °F (−17.8 °C) and below, Beggs and Robinson's up to about 2 °F,
  and raise `CorrelationDomainError` there.
- **Measured viscosities of a very thin oil.** The method `astm_d341` draws the line of
  ASTM D341-17 through two measured viscosities. The equation of the standard applies
  from 2 × 10⁷ down to 0.21 cSt (2.1 × 10⁻⁷ m²/s), and has no value from 0.2062 cSt down:
  a measured point below 0.21 cSt is refused with `InvalidInputError` when the fluid is
  created. Two points inside the range can still be followed to a temperature at which
  their line passes below 0.21 cSt. The result is then that of the equation at its end,
  which hardly falls with the temperature any more (it tends to 0.2062 cSt), and comes
  with a `CorrelationRangeWarning`.
- **Measured viscosities of an oil that hardly flows.** The same equation is listed up
  to 2 × 10⁷ cSt (20 m²/s). It has a value above that, and the line of `astm_d341` is
  followed there: a result above 2 × 10⁷ cSt comes with a `CorrelationRangeWarning`, and
  so does a measured point above it, when the fluid is created and at each evaluation.
  The line reaches such values far below the temperatures of the points (10,000 cSt at
  300 K and 200 cSt at 350 K give 4.9 × 10⁷ cSt at 250 K), where an oil may be below its
  pour point, of which the method knows nothing, and where the volume factor of an oil
  with little or no gas has no value (below 0 °F, 255 K). The temperatures of the charts
  of the standard are not a limit of their own here.
- **Measured viscosities that do not fall with the temperature.** Two measured points
  of which the hotter is not the less viscous are refused with `InvalidInputError` by
  `astm_d341`, when the fluid is created: their line would rise with the temperature,
  or be level, and the likely cause is a viscosity in another unit or two values
  exchanged. The points are compared as kinematic viscosities, in which the line is
  drawn, so that two dynamic viscosities that fall by less than the density of the oil
  does are refused too.
- **One measured viscosity away from 100 °F.** The method `singh` draws the curve of
  Puttagunta, Miadonye & Singh (1992) through one measured viscosity. The published
  equation takes the point at 100 °F (310.93 K). For a point at another temperature
  rodlift solves the same equation for the point, which is not in the publication, and
  says so with a `CorrelationRangeWarning`. A point measured above 100 °F lies on two
  curves of the equation, and rodlift takes the one with the lower viscosity at 100 °F:
  it is the one that joins the single curve of a point at 100 °F or below. The curves
  have a highest viscosity at each temperature above 100 °F: 2 × 10⁸ cSt at 350 K,
  397 cSt at 400 K and 12 cSt at 450 K. A point above it, or one at 0.135 cSt
  (1.35 × 10⁻⁷ m²/s) or below at any temperature, is on no curve and is refused with
  `InvalidInputError` when the fluid is created. The equation and its constants are
  taken from two later papers that reproduce them; the original was not read, so a
  range that it may state is not applied.
- **Gas with N₂, CO₂ or H₂S.** `gas_sg` is the gravity of the whole produced gas, with
  these components. The model does not follow the composition of the gas: the free gas
  has the produced gas's fractions of them at every pressure, and is never lighter than
  methane with them. A gas whose hydrocarbons would be lighter than methane is reported
  with a `CorrelationRangeWarning`, and one whose non-hydrocarbon components alone
  weigh as much as the gas is refused.
- **The z-factor of a gas near its pseudo-critical temperature.** Below a
  pseudo-reduced temperature of 1.0217, computed from the constants of Dranchuk &
  Abou-Kassem, an isotherm of their equation has a stretch in which the pressure falls
  as the density rises, so that some pressures have three densities. The z-factor is
  taken at the smallest while there is one, and where it ends z falls to the dense
  root, between pressures that differ in the fifth digit: by 0.17 just above a
  pseudo-reduced temperature of 1.0, 0.13 at 1.01 and 0.06 at 1.02. No choice of root
  would remove the jump, since the equation has no single value there. The volume
  factor, the density and the viscosity of the gas jump with it: a gas of gravity 1.2,
  in that band below 33.4 °C, has at 303.0 K (29.85 °C) a volume factor 41 % smaller at
  4.519 MPa than at 4.518 MPa. The z-factor warns up to 1.022, the limit rounded up,
  with that reason, which is above the published range (from 1.0); a traverse passes the
  warning on, and says nothing more.
- **Water.** The water volume factor is Gould's equation, a function of pressure and
  temperature only (not of the salinity or of the gas in solution); cold water under
  pressure has a factor below 1. The water density includes the gas dissolved in the
  water, which is taken from the free gas. A fluid can be water alone (`water_cut = 1`):
  it then produces no gas, because the gas-oil ratio counts the gas of the oil. From a
  water cut of 0.99999 the oil is taken as a trace: nothing is said of the ranges of its
  correlations, and a pump is taken to have no free gas of the fluid at its intake and
  none to separate.
- **Brine.** `water_sg` is the specific gravity of the water relative to pure water at
  60 °F, and its dissolved solids are found from how much heavier than pure water it
  is, with one constant fitted to the chart of brine density of McCain (Brill & Beggs
  1991, Fig. 2.19). A gravity below 1 would have less than no solids, and is refused; a
  liquid lighter than water is an oil. The charts that take the solids end at 24 %
  (Frick's ratio of brine to pure-water viscosity, Fig. 2.33), a gravity of 1.1882, and
  at 26 % (the chart of density itself), 1.2071. A fluid with water above them says so
  once, when it is created, with a `CorrelationRangeWarning`; the functions of
  `rodlift.pvt.water` say it at each call.
- **Hot water.** The water viscosity is the fit of Van Wingen's chart by Brill & Beggs
  (1991), whose points run from about 30 to 320 °F (272 to 433 K); a temperature
  outside them is reported with a `CorrelationRangeWarning`. The fit has its minimum at
  373 °F (463 K, 190 °C), and the viscosity is held there from that temperature up, at
  0.173 mPa·s for pure water: the fit itself would rise again. Hot water is thinner
  than that, about 0.12 mPa·s at 373 °F and 0.11 mPa·s at 390 °F on the chart of
  Matthews & Russell (Brill & Mukherjee 1999, Fig. B-20). The fluid model is not made
  for thermal wells.
- **Gas-oil surface tension at high pressure.** Baker and Swerdloff's chart ends at
  2,800 psia (19 MPa). Beyond it the tension is continued along the last segment of
  the chart and held at 1 mN/m from about 24 MPa up. Gas and oil approach miscibility
  there, which a black-oil model does not describe, and the flow correlations divide
  by the surface tension.
- **States without a pressure or a temperature.** A NaN or infinite pressure or
  temperature gives NaN in every property of that state, without a warning; zero and
  negative values raise `InvalidInputError`.
- **Arrays.** The fluid-property functions and `BlackOil.properties` accept scalars or
  NumPy arrays. The flow correlations, traverses and the rod-pump simulator work on one
  state or one well at a time. A pressure and a temperature given to
  `BlackOil.properties` as two plain numbers have the values of the same state in an
  array, to the last bit, whatever the other states of the array are. Many states cost
  less in one call than one at a time: in an array of a thousand, each takes about a
  tenth of the time of a state alone.

## Multiphase flow and traverses

- **Steady state.** Pressure gradients and traverses are steady-state; there is no
  transient (slugging, start-up, shut-in) model.
- **Correlations, not a mechanistic simulator.** The 25 pressure-gradient correlations
  are the published methods, each with its own regime of validity (vertical wells,
  pipelines, pipe sizes, fluids). Pipeline methods used on slopes add a hydrostatic term
  from their holdup, which their authors did not test. The mechanistic flow-pattern maps
  give a flow-pattern label only; they do not change the gradient of any correlation.
- **Pipe inclinations of each correlation.** Each method was made from tests at some
  inclinations. `correlation_limits` gives the range in which a method is used without
  a warning, as angles from the horizontal in the direction of flow:

    - 45° to 90°, upward flow within 45° of the vertical, for the methods made for
      wells: Poettmann & Carpenter, Baxendell & Thomas, Fancher & Brown, Hagedorn &
      Brown (both), Duns & Ros, Orkiszewski (both), Chierici, Aziz, Govier & Fogarasi,
      and Hasan & Kabir;
    - 0° to 90° for Griffith, Lau, Hon & Pearson, a method for upward flow in inclined
      and vertical pipes;
    - 0° to 45°, level and rising pipes, for the methods made for pipelines: Dukler
      with each of its four holdups, Eaton, Lockhart & Martinelli, Olujić, Yocum and
      Oliemans; and 0° to 9° for Guzhov, the inclinations of its tests;
    - any inclination, upward or downward, for Beggs & Brill (both variants) and
      Mukherjee & Brill, made from tests at every angle.

    Outside its range a method still gives a gradient, with a `CorrelationRangeWarning`,
    once in a traverse. Flow of one phase alone is single-phase flow whatever the
    method, and says nothing. An angle up to 10⁻⁶ rad beyond ±90° is vertical (90°
    rounded through single precision is 4.4 × 10⁻⁸ rad beyond it), alike for a
    `FlowState`, a `PipeSection` and the range of each method. The 45° between the methods for wells and those for
    pipelines is a convention of this package, not a limit of any paper, and a method
    is not exact on one side of it and wrong on the other. A method for vertical wells
    is taken to a deviated well with the vertical distance in the hydrostatic term, as
    if the holdup did not depend on the inclination; Brill & Beggs (1991) report that
    15 to 20° from the vertical the holdup can already be considerably greater than in
    a vertical pipe, and that for a well 64° from the vertical on average the methods
    for horizontal flow are the more reasonable choice. No method made for upward flow
    applies to downward flow, where the liquid tends to run ahead of the gas and the
    holdup is in most cases below the no-slip one. In an injection well or a descending
    line the methods for wells and for pipelines take the holdup of upward or of
    horizontal flow, usually too high for a descent, and overestimate the pressure that
    the descent gives back. For a descending pipe use `beggs_brill`,
    `beggs_brill_palmer` or `mukherjee_brill`, whose tests included downward flow, with
    the caution of Brill & Beggs that the prediction of descending flow is "somewhat
    questionable" (and see *Stratified flow of Mukherjee & Brill*, below). For a
    pipeline over hills use a level pipe with `flanigan_rise`,
    which counts the rises and no recovery of pressure in the descents.

- **The default method for wells.** `tubing_outflow`, `discharge_pressure` and the
  tubing of `SimulationOptions` take `aziz_govier_fogarasi` where no method is named.
  Ten methods (`hagedorn_brown`, `hagedorn_brown_modified`, `orkiszewski`,
  `orkiszewski_modified`, `duns_ros`, `aziz_govier_fogarasi`, `chierici`,
  `hasan_kabir`, `beggs_brill` and `mukherjee_brill`) were compared with two published
  sets of measured flowing wells, by the mean error of the computed pressure, signed and
  in absolute value:

    - Aziz, Govier & Fogarasi (1972, Table 1), the bottomhole pressure of 48 vertical
      oil wells, 38 of them Espanol's. Of the 44 that the paper does not question, 40
      produce less than 80 m³/d of oil, from 1,190 to 3,800 m, with 30 to 500 m³/m³ of
      gas. `aziz_govier_fogarasi` is off by −2.5 % on average and by 8.4 % in absolute
      value (the paper gives 8.9 % for its method in these wells),
      `hagedorn_brown_modified` by −15.4 % and 18.3 %, `hagedorn_brown` by −40.2 % and
      41.2 %, and six others by 8.5 to 10.4 % in absolute value; `mukherjee_brill` has
      no value in one of the wells and is off by 10.3 % in the 43 others (*A viscous
      liquid in Mukherjee & Brill*, below). The paper also
      prints errors of Hagedorn & Brown, in the 35 of these wells that are Espanol's:
      20.5 % in absolute value, where `hagedorn_brown_modified` is at 19.9 % and
      `hagedorn_brown` at 44.6 %. It takes them from Espanol, Holmes & Brown (1969,
      paper SPE 2553, [doi:10.2118/2553-MS](https://doi.org/10.2118/2553-MS)), whose
      Hagedorn & Brown "was modified in two ways": the holdup was corrected to that of
      no slippage, and the correlation of Griffith & Wallis was included. So the errors
      printed under the name of the method are those of a modified form of it, and
      `hagedorn_brown_modified`, another program of a modified form, gives them on
      average, not well by well. The method as published is far from them; in 43 of
      the 44 wells it warns that the holdup of its charts is below the no-slip holdup,
      the weakness that the modified forms correct
      (*The original method of Hagedorn & Brown in slow wells*, below). In the 8 wells
      with 2.1 MPa (300 psi) or less at the wellhead, `hagedorn_brown_modified` is 34 %
      low on average, and `aziz_govier_fogarasi` 4.2 %. The table gives no gas gravity
      and no temperature: they were taken as 0.75, 32 °C at the wellhead and 21 °C plus
      2.7 °C per 100 m at the bottom. Its pressures are absolute: it heads the
      bottomhole pressure that its method calculates "psia", and gives the error of
      that pressure against the measured one. With a gas gravity of 0.65 or 0.90, gauge
      pressures, 1.8 or 3.6 °C per 100 m, or 49 °C at the wellhead,
      `aziz_govier_fogarasi` stays the closest of the ten (8.1 to 8.8 %), but for a gas
      gravity of 0.65, where `chierici` is closer by 0.02 point, and of 0.90, where
      `beggs_brill` is closer by 0.02 point; `hagedorn_brown_modified` stays the
      farthest but for `hagedorn_brown` (15.7 to 20.2 %). These are the wells on which
      the authors tested their method. In the four of the 44 that produce more (wells
      24, 27, 45 and 47, with 175 to 294 m³/d of oil) `aziz_govier_fogarasi` is the
      fourth of the nine that have a value in all four (`mukherjee_brill` has none in
      well 24), −0.5 % on average and 11.2 % in absolute value, where `orkiszewski` is
      at 8.3 %.
    - Chierici, Ciucci & Sclocchi (1974, Tables 1 and 2), the pressure drop of 27 wells
      that flow up tubing (four more flow up the annulus and are left out), from 2,150
      to 3,300 m, with 7 to 1,092 m³/d of oil. The fluid is the `BlackOil` of the API
      gravity, separator gas gravity, GOR and water cut of the tables, not fitted to
      their bubble points, formation volume factors and viscosities. The tubing is given
      by its nominal size: 2⅞ in was taken as 2.441 in inside, and 3½ and 5 in at two
      inside diameters each, which move the means below by 0.8 point at most. Over the
      27 wells, `duns_ros` and `chierici` are the closest, by 6.3 and 6.4 % in absolute
      value, `aziz_govier_fogarasi` is at 7.1 % and `hagedorn_brown_modified` at 9.2 %;
      `mukherjee_brill` has no value in six of the eight wells with oils of 8 to
      13 °API, and is at 7.4 % in the 21 others (*A viscous liquid in Mukherjee &
      Brill*, below). In the
      15 wells with less than 150 m³/d of oil `aziz_govier_fogarasi` is the closest,
      −0.6 % on average and 3.7 % in absolute value, against −7.8 % and 9.6 % for
      `hagedorn_brown_modified`; in the 8 of them with an oil of 20 °API or more,
      −1.3 % and 3.7 % against −14.4 % and 14.7 %. In the 12 wells with 150 m³/d or
      more it is the seventh (the eighth with the larger inside diameters), −8.7 % on
      average and 11.2 % in absolute value, where `mukherjee_brill`,
      `hagedorn_brown_modified` and `duns_ros` are at 7.9 to 8.9 %.

    `chierici` and `hasan_kabir` come close behind `aziz_govier_fogarasi` in the slow
    wells of both sets. In a faster well, and in one with much gas and little pressure
    at the wellhead, the default may have mist flow on its map, which its paper does
    not test: its pressure was low in most of the measured wells that have it, and it
    says so with a warning (*Mist flow of Aziz, Govier & Fogarasi*, below). Before
    1.0.0 the default was `hagedorn_brown_modified`, which
    in a slow, gassy well can give half the pressure of the other methods: 3.19 MPa at
    the bottom of 1,200 m of 62 mm tubing with 20 m³/d of a 35 °API oil and 60 m³/m³ of
    gas, at 0.5 MPa at the wellhead, against 6.87 to 9.20 MPa for seven other methods
    and 7.74 MPa for `aziz_govier_fogarasi`. A discharge pressure that is too low is a
    fluid load on the rods that is too light, the wrong side to err on in a design.
    Seventy-one wells, deeper than most rod-pumped wells, do not settle the choice for
    every field: where measured pressures exist, compare the methods with them, and
    name one with `method=` or `tubing_correlation=`. The comparison, with all 25
    methods, is a study that anyone can run again:
    [Measured wells](validation.md#measured-wells).

- **Mist flow of Aziz, Govier & Fogarasi.** The paper of `aziz_govier_fogarasi` sets
  out to develop a method for "the single phase, the bubble and the slug flow patterns"
  and leaves the others to another paper (Aziz, Govier & Fogarasi 1972, p. 38), and the
  table of its test wells gives the share of the depth of each well in those three
  patterns. In annular-mist flow the method computes as Duns & Ros do, which Brill &
  Mukherjee (1999, p. 40) say the authors recommended: no slip between the phases, and
  the friction of the gas alone on a wall that the liquid film roughens, whatever the
  share of the liquid. It is a model of a flow in which "the liquid is transported
  mainly as small droplets" (*Gas with traces of liquid*, below), but the flow pattern
  is that of the paper's own map, which can have mist flow with far less gas than the
  map of Duns & Ros has. An oil of 800 kg/m³ that flows at 3 m/s in 62 mm tubing, with
  a gas of 50 kg/m³ and a surface tension of 20 mN/m, is in mist flow from 1.8 m/s of
  gas on this map, and from 123 m/s on theirs. At 1.9 m/s of gas, with three fifths of
  the volume that flows still liquid, the friction is 130 Pa/m: a ninth of the
  1,187 Pa/m of the liquid flowing alone, where the slug flow at 1.7 m/s has
  2,004 Pa/m, and the gradient is 37 % below that of the slug flow. Where the liquid is
  as fast as that (`N_y` of 4 or more: 0.94 m/s for this oil, 1.22 m/s for water) the
  map has no transition between slug and mist flow, and mist flow begins at
  `N_x = 26.5` whatever the liquid rate.

    The measured wells of *The default method for wells* show what comes of it. The
    method has mist flow in 7 of the 27 wells of Chierici et al. (wells 9, 11, 12, 13,
    19, 20 and 21, with 350 to 1,092 m³/d of oil; well 9 has none with the larger inside
    diameter of its tubing), and its pressure drop is low in every one of them: by 5.7
    to 34.8 %, and by 16.3 % on average, which puts it and `hasan_kabir` (16.9 %) at the
    end of the ten methods there, where `mukherjee_brill`, the closest, is off by 10.9 %
    in absolute value. (In wells 9 and 19 the nine other methods are low as well, and in
    well 13 they are 33 to 49 % high.) In the 20 wells without mist flow it is the
    closest of the ten, 0.0 % on average and 3.8 % in absolute value, and in the 5 of
    them with 150 m³/d or more it is off by +2.0 % and 4.1 %: the rate alone does not
    make it low. Of the wells of Aziz et al., it has mist flow in three of the four
    faster ones (27, 45 and 47), where it is off by −21.1, −2.3 and +0.3 %. The paper's
    table has no mist flow in them: the program printed with the paper computes with the
    surface tension of water, and with it wells 45 and 47 are in slug flow in rodlift as
    well ([Modelling choices](verification.md#modelling-choices)).

    So `aziz_govier_fogarasi` gives a `CorrelationRangeWarning` in mist flow, with the
    share of the liquid in the volume that flows (the no-slip liquid fraction; a
    traverse gives the lowest and the highest of its mist flow). In those ten wells it
    was 0.26 to 0.82, and it is 0.61 in the example above: the smaller it is, the closer
    the flow is to the one that the model describes. The warning does not come in the
    transition between slug and mist flow, where the gradient is between those of the
    two: three of the measured wells have it, one of Chierici et al. and two of Aziz et
    al., and of the ten methods `aziz_govier_fogarasi` is the closest in the first, the
    second and the fifth in the others.

    In the well of the example of `tubing_outflow` (2,000 m of 62 mm tubing, a 32 °API
    oil with 30 % of water and 80 m³/m³ of gas, 1.5 MPa at the wellhead) the method
    gives 15.50 MPa at the bottom at 100 m³/d, and the warning comes from 260 m³/d.
    What it is worth depends on how much of the tubing is in mist flow. At 300 m³/d it
    is the upper 210 m, and the 14.93 MPa of the method are among the results of
    `duns_ros`, `chierici`, `hagedorn_brown_modified`, `beggs_brill` and
    `mukherjee_brill` (14.36 to 16.01 MPa). At 600 m³/d it is the upper 810 m, with
    0.23 to 0.53 of the volume there as liquid, and the method gives 14.47 MPa where
    the five give 17.43 to 18.80 MPa: less than at 100 m³/d. With a straight-line
    inflow from 22 MPa that gives 600 m³/d at 16 MPa, the operating point is at
    703.9 m³/d, and at 461.9 to 531.6 m³/d with the five others.

    A well does not have to be fast for it: gas at a low pressure is fast on its own.
    The same fluid pumped from 1,200 m up the annulus of 2⅞ in tubing and 7/8 in rods,
    at 1.0 MPa at the wellhead, is warned from 174 m³/d, and at 300 m³/d the discharge
    pressure is 6.90 MPa, against 9.02 to 9.99 MPa for the five other methods. With
    150 m³/m³ of gas and 0.3 MPa at the wellhead it is warned from 48 m³/d, and at
    100 m³/d, with the liquid at less than half a metre per second, the discharge
    pressure is 2.34 MPa, against 3.94 to 6.15 MPa. A discharge pressure that is too
    low is a fluid load on the rods that is too light.

    Where the warning comes, compare the result with that of another method (`method=`
    or `tubing_correlation=`) or with a measured pressure; a `pressure_traverse` gives
    the flow regime of each segment, `ANNULAR` in mist flow. `operating_point` keeps
    the warning in its `diagnostics`; the curve of `tubing_outflow`, called on its own,
    does not warn. Brill & Mukherjee (1999, p. 40) report that Al-Najjar & Al-Soof had
    better results with the method of Aziz et al. on the flow-pattern map of Duns &
    Ros. That paper was not read for rodlift, which does not have that form of the
    method.

- **Beggs & Brill in a steep descent.** In a descending pipe the holdup of `beggs_brill`
  and `beggs_brill_palmer` is that of the horizontal pipe times an inclination factor
  below 1, lowest about 50° below the horizontal, and it may be below the no-slip
  holdup, as it was in the tests of the method. With little liquid, or a slow flow, far
  from the horizontal, the factor is zero or negative: the formula leaves no liquid in
  the pipe. The holdup is then taken as zero, which leaves the hydrostatic term of the
  gas alone and the friction of the no-slip mixture, with a `CorrelationRangeWarning`.
  With `beggs_brill` that was the case in 29 % of 20,000 descending flows of an oil or
  of a water, drawn at random: 0.5 to 90° below the horizontal, drawn evenly, and pipes
  of 50 to 400 mm, liquid at 0.01 to 5 m/s and gas at 0.03 to 20 m/s, each drawn evenly
  in its logarithm. Drawn evenly in their values, which leaves few slow flows and few
  small pipes, it was 1.2 to 1.3 %. The holdup of such a flow is small, a thin and fast
  layer of liquid (next to zero in one test of the method, with 1 % of liquid, from 35
  to 55° below the horizontal), but it is not zero, so the pressure that the descent
  gives back is underestimated there, the more so the more liquid the flow carries. The
  methods for descending pipes are far apart in a steep descent: a line of 100 mm and
  3,000 m that falls 1,500 m at 30°, with 300 m³/d of liquid (an oil of 32 °API with 30
  % of water and 80 m³/m³ of gas) and 2 MPa and 320 K at its inlet and 300 K at its end,
  ends at 3.5 MPa with `beggs_brill`, 2.5 MPa with `beggs_brill_palmer` and 0.3 MPa with
  `mukherjee_brill`. The last is the answer of that method's model of stratified flow,
  which its sources leave open in two ways: the same line ends at 4.1 MPa or at 2.2 MPa
  with the other readings of them (*Mukherjee & Brill, stratified flow* under [Modelling
  choices](verification.md#modelling-choices)).
- **Stratified flow of Mukherjee & Brill.** In stratified flow, which the method has in
  level and descending pipes, the gradient comes from the momentum balances of the two
  layers added together, with the wall shear of each layer as `f ρ v²/2`, where `f` is
  the Moody factor of the layer and the velocity of the liquid is `v_sL/H_L` (Brill &
  Mukherjee 1999, Eqs. 4.144 and 4.152 to 4.157). Two things follow, neither with a
  warning:
    - *A pipe all but full of liquid.* The wall shear of a pipe with a Moody factor is
      `f ρ v²/8`, so the friction of the method is about four times that of the liquid
      alone: 3.8 to 4.7 times in level pipes with a part in a thousand of gas, where the
      method has stratified flow in one flow of five, all of them slower than 0.18 m/s
      (*The liquid end over a range of pipes and fluids*, below).
    - *A descent with little liquid.* The holdup of the correlation is small there, the
      velocity of the liquid layer comes out high, and the friction with it. In a line
      of 100 mm that descends at 30°, with the liquid at 0.03 m/s, the layer has 7.5 m/s
      and the friction is 2.8 kPa/m with the gas at 0.1 m/s; with the gas at 6.4 m/s
      they are 66 m/s and 87 kPa/m, and just above it annular flow takes over with
      0.07 kPa/m. With less liquid the friction grows further: the gradient is above
      10⁸ Pa/m with the liquid between 0.0003 and 0.0046 m/s and the gas at 0.1 m/s,
      and below that the method raises `CorrelationDomainError`. With the liquid at 3 m/s
      the friction is 4 to 5 kPa/m, four times that of `beggs_brill_palmer`.

    In a descending line, compare the gradient of `mukherjee_brill` with that of
    `beggs_brill_palmer` before relying on it. What the paper prints, and what it leaves
    open, is in the entry of *Modelling choices* named above.

- **A viscous liquid in Mukherjee & Brill.** The holdup of the method is
  `exp[(C₁ + C₂ sin θ + C₃ sin² θ + C₄ N_L²) N_gv^C₅ / N_Lv^C₆]` (Mukherjee & Brill 1985,
  Eq. 10), and `C₄` is positive: the bracket rises with the square of the liquid
  viscosity number `N_L`, and where it reaches zero the equation gives a pipe full of
  liquid, whatever the rates of the gas and of the liquid, and beyond it more than
  full. That is at an `N_L` of 0.397 in a vertical pipe and 0.403 in a level one (0.384
  at the least, at 33° from the horizontal), and in a descending pipe at 0.15 to 0.22
  in stratified flow and 0.18 to 0.23 in the other flow patterns. From there the
  equation has no holdup, and `mukherjee_brill` raises `CorrelationDomainError`. For an
  oil of 900 kg/m³ with a surface tension of 30 mN/m, an `N_L` of 0.397 is 89 mPa·s.

    The liquids of the tests of the paper were a kerosene and a lube oil, of 2 and 29 cp
    at 60 °F, the one temperature at which the paper gives their properties: an `N_L`
    of 0.010 and 0.117. With a larger `N_L` than 0.117 (26 mPa·s for the oil above) the
    method emits a `CorrelationRangeWarning` with the `N_L` of the flow, and the more
    viscous the liquid, the further its holdup is above that of the other methods. With
    the liquid at 0.1 m/s and gas of 20 kg/m³ at 2 m/s up a tubing of 62 mm, so that
    5 % of what flows is liquid, the oil above at 2.2, 26, 45, 67 and 87 mPa·s (an `N_L`
    of 0.01, 0.117, 0.20, 0.30 and 0.39) has a holdup of 0.23, 0.26, 0.34, 0.53 and
    0.95 and a gradient of 2.4, 2.8, 3.6, 4.9 and 8.5 kPa/m, where the highest of the
    nine other methods for wells, `beggs_brill`, has 3.1 to 3.2 kPa/m.

    In the measured wells of the study (*The default method for wells*, above) the
    method has no value in six of the eight wells of Chierici et al. with oils of 8 to
    13 °API, and in one of the 44 of Aziz et al. Up to 1.1 it took a pipe full of
    liquid where its equation ends, and the releases 0.1.0 and 0.2.0 of the study, which
    run rodlift 1.0.0, have it so: off by 1.1 to 5.3 % of the measured pressure drop in
    five of those six wells, and 26 % above the measured pressure in the well of Aziz
    et al. The nine other methods for wells have a value in every well of the two sets:
    for a liquid that `mukherjee_brill` refuses or warns of, take one of them.

- **No critical-flow model.** In the correlations that include the acceleration term,
  the gradient is divided by `1 − E_k`, which vanishes at critical (choked) flow; the
  kinetic-energy group `E_k` is capped at 0.95. A gradient computed at the cap is not a
  prediction of the correlation: the result carries `critical_flow = True`, and a
  traverse stops there with status `"critical_flow"` and a `RodliftWarning`. Chokes and
  flow through restrictions are not modelled. Which density the group takes decides
  how soon the cap is met: see *The acceleration term of Hagedorn & Brown*, below.
- **Outside a correlation's domain** the correlation raises `CorrelationDomainError`
  instead of returning a number, and a traverse stops there with status
  `"out_of_correlation_domain"`: the Guzhov friction chart, accelerated flow for Olujić,
  Mukherjee & Brill for a viscous liquid (a liquid viscosity number from 0.15 to 0.40,
  by the inclination and the flow pattern: *A viscous liquid in Mukherjee & Brill*,
  above) or a vanishing liquid rate downhill, and the methods built on a bubble-rise
  velocity (Aziz, Govier & Fogarasi; Hasan & Kabir; Griffith, Lau, Hon & Pearson;
  Orkiszewski's slug flow) when the fluid model returns a gas that is not lighter than
  the liquid. A traverse stops with the same status where the fluid model itself gives
  no finite properties, as for the gas z-factor near 1 GPa.
- **Numbers far from any well.** The methods compute with floating-point numbers, and a
  rate in another unit or a file that was written wrong can put them where a square is
  too large for one or a difference is zero. A correlation of the package has no value
  there: `pressure_gradient` raises `CorrelationDomainError`, and a traverse stops with
  status `"out_of_correlation_domain"`. An error that a correlation of your own raises is
  passed on as it is. The lengths and the diameters of a pipe, and the numbers of a rod
  pump and of a surface card, are refused below 10⁻³⁰ or above 10³⁰ in the units of
  rodlift, with an `InvalidInputError` that names the number; one that may be zero is
  refused above 10³⁰ alone. An inflow relationship whose maximum rate is zero or infinite
  in floating-point numbers is refused too, and so is a diagnosis whose damping makes
  the wave grow beyond them.
- **The lowest pressure of a traverse** is one standard atmosphere, 101,325 Pa, or the
  start pressure where that is lower, as at a wellhead high above sea level. A traverse
  whose pressure would fall below it stops there with status `"below_atmospheric"`, and
  no pressure of the result is below it. A start below one atmosphere is marched like
  any other where the pressure rises from it. The limit is not an argument: a line that
  ends in a vessel under vacuum can be marched from the vessel, against the flow, and
  not toward it.
- **The highest pressure of a traverse** is 1 GPa, or the start pressure where that is
  higher. A traverse whose pressure would rise above it stops there with status
  `"out_of_correlation_domain"`: the correlations of the fluid were fitted far below it,
  and above it the volume factors of the liquids fall to zero. The fluid is not
  evaluated at any pressure beyond the two limits.
- **Pipe roughness and Beggs & Brill.** The original method (`beggs_brill`) takes the
  friction factor of a smooth pipe, as its tests were made in smooth pipes, and does not
  use the roughness of the pipe. In a steel pipe its friction gradient is below that of
  the liquid alone as the gas vanishes, by 4 to 32 % in flows at a relative roughness
  of 0.0001 to 0.0024, and in a gas line at a high Reynolds number it is about half of
  what the roughness gives. `beggs_brill_palmer` takes the Moody factor of the pipe at
  its roughness, as Payne et al. (1979) recommended after tests in a steel pipe, and
  meets the friction of the liquid alone. For a steel pipe, prefer it.
- **Steps at flow-pattern boundaries.** A method that tells flow patterns apart is one
  set of equations in each pattern, and the sets were not made to meet: at a boundary
  the gradient changes at once. The test suite walks every method along seven lines of
  constant velocity (the liquid at 0.03, 0.3 and 3 m/s with the gas from 10⁻⁵ to
  50 m/s, and the gas at 0.1, 1, 3 and 10 m/s with the liquid from 10⁻⁵ to 10 m/s)
  with an oil of 850 kg/m³ and 2 mPa·s in a vertical well of 62 mm at 5 MPa, a level
  line of 150 mm and a line of 100 mm that descends at 30°, both at 2 MPa, each method
  in the pipes of its range of inclinations. The 13 methods with more than one pattern
  cross a boundary 204 times. At 85 of them the total gradient changes by less than
  1 % of the larger of its two values, at 54 by more than 10 %, and at 18 by more than
  half (in the descent, where friction and weight have opposite signs, as a fraction
  of the sum of their magnitudes). The largest step of each method:
    - 7.5 % in `duns_ros`, 11 % in `olujic`, 16 % in `orkiszewski` and
      `orkiszewski_modified`, and 19 % in `chierici`;
    - 28 % in `beggs_brill_palmer` and 38 % in `beggs_brill`, both in the well, and
      39 % in `aziz_govier_fogarasi`, from slug to annular-mist flow with the liquid at
      3 m/s (*Mist flow of Aziz, Govier & Fogarasi*, above);
    - 68 % in `pearson`, from slug to annular flow, and 77 % in
      `hagedorn_brown_modified`, where the bubble flow of Griffith takes over from the
      charts;
    - 79 % in `hasan_kabir`, from churn to annular flow, whose weight term is that of
      the gas core with its droplets and leaves out the film (*Annular flow of Hasan &
      Kabir*, below);
    - in `mukherjee_brill`, 21 % in the well, 69 % in the level line and all of the
      gradient in the descent (*Stratified flow of Mukherjee & Brill*, above);
    - in `guzhov`, 99.5 % of the friction, from stratified to slug flow in a line of gas
      with 0.27 % of liquid (*`guzhov` in a line of wet gas*, below), and up to 16 %
      with more liquid.

    Inside one pattern, and in the methods with a single one, the gradient has steps of
    its own: 50 of 1 % or more on the same lines (smaller ones are not looked for). At
    31 of them a Reynolds number passes a limit. The friction factor of the mixture, of
    a layer or of one phase goes from laminar to turbulent at 2,000, 2,100 or 2,300,
    which is 35 to 42 % of the friction of a slow flow in the level line in ten
    methods, or a phase of `lockhart_martinelli` changes its class at 1,000, with up to
    36 %. The other 19 are where two pieces of a chart or of an equation meet: all of
    the friction where Eaton's chart begins (*Eaton's friction chart with little gas*,
    below), half of it in `yocum` at a Froude number squared of 4, 8 % in `orkiszewski`
    at a mixture velocity of 10 ft/s, and 1 to 4 % in the annular flow of
    `aziz_govier_fogarasi` and of `hasan_kabir` and in `dukler_hughmark`.
    `orkiszewski_modified` has no step at 10 ft/s; it has steps of 2 to 49 % where its
    slug density meets the no-slip density and its friction becomes that of the mixture
    without slip (Brill & Mukherjee 1999, Eqs. 4.83 and 4.84).

    A traverse that crosses one of these has a different gradient on its two sides,
    and a small change of a rate can move the crossing along the pipe. Position and
    size of every step, and of the 251 places where single-phase flow takes over on
    those lines (141 of them with more than 10 %; see the next entries), are in
    [`tests/flow/pattern_jumps.json`](https://github.com/andrefellipe/rodlift/blob/main/tests/flow/pattern_jumps.json),
    which a test compares with the code, so that a change of a method that moves one
    is seen.

- **Where single-phase flow takes over.** A flow with a no-slip liquid fraction of at
  least 0.999, or of at most 0.001, is computed as the flow of the liquid alone, or of
  the gas with the liquid that it carries (*Gas with traces of liquid*, below),
  whatever the correlation. A published method is not altered near that limit, and the
  two are not blended over a band of liquid fraction: the gradient of a correlation
  need not meet the single-phase one there, and a traverse that crosses the bubble
  point may see a step.
- **The liquid end, method by method.** Just before single-phase flow takes over (a
  no-slip liquid fraction of 0.9989), in four flows in smooth pipes (a liquid at 0.05 to
  1.5 m/s in pipes of 62 to 400 mm, one of them laminar), 17 of the 25 methods meet the
  liquid alone: the friction gradient of a level pipe within 6 % (13 of them within
  3 %), the total gradient of a vertical pipe within 0.2 %. Lockhart & Martinelli's is
  one of them: beyond its chart (a Martinelli parameter of 0.01 to 100) the multiplier
  is continued towards 1 with the form of Chisholm (1967), so that the friction
  gradient becomes that of the phase that is left. So are the Griffith, Lau, Hon &
  Pearson method in turbulent flow, whose multiplier goes to 1 below the lowest curve
  of its chart (1 % of gas by mass), and Dukler's friction with the holdup of Minami &
  Brill, whose equation goes on to a full pipe. Just before that end the last of these
  is not to be trusted in slow flow: the holdup comes much closer to 1 than the gas
  leaves the flow, Dukler's density divides by what is left for the gas, and the
  friction is several times that of the liquid (5.6 times in a pipe of 200 mm at
  0.03 m/s with 0.11 % of gas). The data of the holdup begin at a gas velocity number
  of 1.85, and below it `minami_brill` and `dukler_minami` issue a
  `CorrelationRangeWarning`. In a rough pipe `beggs_brill` does not
  meet it (*Pipe roughness and Beggs & Brill*, above). The others are as their authors
  published them:
    - *Energy-loss factors* (`poettmann_carpenter`, `baxendell_thomas`,
      `fancher_brown`). The factor is read from a chart against the product of
      diameter, velocity and density. It is not a Moody factor, and the viscosity of
      the liquid is not in it: 10 to 22 times the friction of the liquid in the laminar
      flow, and from a third of it to 3 times in the others. In a well the friction is
      a small part, and the total gradient is within 5 %.
    - *`yocum`.* Below a Froude number squared, `v_m²/(g d)`, of 4 the friction factor
      comes from the author's chart for lines of 6 and 8 in., whatever the Reynolds
      number: 4.7, 11 and 28 times the friction of the liquid in three of the flows,
      and the same in the fourth, where the chart happens to give a Moody factor.
    - *`olujic`.* With a liquid slower than `sqrt(ρ_L g d/ρ_g)/12` (0.3 to 0.8 m/s in
      these pipes) the method is in its region of wavy, slug and annular flow however
      little gas flows, and the friction of that region does not tend to that of the
      liquid: 1 % and 31 % of it in the two slow flows. The boundary between the two
      regions is one of the parts not yet checked against the original article
      ([Verification](verification.md)).
    - *`pearson` in laminar flow.* The friction factor of the method, `0.184 Re^-0.2`,
      is for turbulent flow: 7 % of the friction of the liquid in the laminar flow. In
      slug flow with a Reynolds number of the mixture velocity with the liquid up to
      2,100 the method warns (`CorrelationRangeWarning`); its authors expected a
      considerable error there.
    - *Eaton's holdup chart* (`eaton`, `dukler_eaton`) ends at a holdup of 0.968: the
      pipe is never full, so the hydrostatic term of a rising pipe is 3 % low there,
      and Dukler's friction 4 to 6 % high. The two methods say that the chart has
      ended (*The ends of the charts*, below).
    - *`eaton`, friction.* On the straight line of its chart, 41 and 180 times the
      friction of the liquid in the two flows that reach it there (*Eaton's friction
      chart with little gas*, below).
    - *`hagedorn_brown`.* The original holdup charts give 0.82 to 0.97 there, below
      the no-slip holdup, which the method says, and a total gradient up to 17 % low.
      `hagedorn_brown_modified`, which does not let the holdup below the no-slip one,
      meets the liquid (*The original method of Hagedorn & Brown in slow wells*,
      below).
- **The liquid end over a range of pipes and fluids.** The four flows of the entry
  above are in smooth pipes. In 6,000 flows drawn at random (mixture velocities of 0.02
  to 10 m/s, pipes of 40 to 300 mm with a roughness of 1 to 300 µm, liquids of 0.3 to
  200 mPa·s and 650 to 1,100 kg/m³, gases of 2 to 200 kg/m³), with the same part in a
  thousand of gas, eight of those 17 methods stay with the liquid alone all over it:
  `hagedorn_brown_modified`, `orkiszewski`, `orkiszewski_modified`, `chierici`,
  `aziz_govier_fogarasi`, `hasan_kabir`, `guzhov` and `oliemans`, with the friction
  gradient of a level pipe within 0.7 % and the total gradient at the steepest
  inclination of their range within 0.3 %. `beggs_brill_palmer` is within 2 % and
  0.2 %. The friction of `lockhart_martinelli` is up to 17 % above that of the liquid
  alone, more than 5 % above it in one flow of eleven: the form of Chisholm takes its
  multiplier to 1 as the inverse of the Martinelli parameter, which is 150 to 8,200 in
  these flows. The others leave the liquid alone in a part of the range:
    - *Friction factors of a smooth pipe.* Dukler's friction (`dukler`,
      `dukler_hughmark`, `dukler_minami`) and the Griffith, Lau, Hon & Pearson method
      take the friction factor of a smooth pipe, as `beggs_brill` does. In the rough
      pipes of the sample their friction is down to 39 % of that of the liquid alone
      (a relative roughness of 0.004 at a Reynolds number of 10⁶ gives 41 %).
    - *The laminar limit.* The Moody factor of the liquid alone is laminar up to a
      Reynolds number of 2,100. Dukler's friction is laminar up to 2,300, with 57 to
      62 % of the friction of the liquid alone between the two; `beggs_brill` is
      turbulent from 2,000, with 154 to 161 % between the two. Within about a part in a
      thousand of 2,100, any method, the eight above too, can be on the other side of
      the limit from the liquid alone.
    - *`duns_ros`.* The method has a friction curve of its own at low Reynolds
      numbers, which leaves the laminar line before 2,100: up to 1.7 times the friction
      of the liquid alone just below 2,100, 0.93 to 1.05 times from there to 4,000, and
      within 3 % above.
    - *`mukherjee_brill` in a slow level pipe.* The method is in stratified flow there,
      with about four times the friction of the liquid alone (*Stratified flow of
      Mukherjee & Brill*, above). In a vertical pipe it meets the liquid within 0.2 %.
    - *`dukler_minami`.* More than 5 % above the friction of the liquid alone in one
      flow of six, all of them at 2 m/s or less, and up to 11 times it: its holdup
      comes much closer to 1 than the no-slip one, and Dukler's density of the mixture
      divides the gas term by the gas fraction of the pipe.
- **Gas with traces of liquid.** At a no-slip liquid fraction of 0.001 or less the
  gas and the liquid that it carries are computed as one fluid without slip, whatever
  the correlation: the density and the velocity of the mixture in the weight, the
  friction and the acceleration, with the viscosity of the gas. It is the mist flow of
  Duns & Ros (1963), in which "the liquid is transported mainly as small droplets"
  (Brill & Mukherjee 1999), with the mass of the liquid in the friction too. The
  holdup reported is the no-slip one, and the flow regime is `GAS`. The liquid is at
  most 0.1 % of the volume, but more of the mass the lower the pressure: with a gas of
  gravity 0.75 at 320 K and a liquid of 850 kg/m³, 2 % of the mass flux at 5 MPa, 9 %
  at 1 MPa, 34 % at 0.2 MPa and half of it at atmospheric pressure, which makes the
  weight 1.02, 1.1, 1.5 and 2 times that of the gas alone. Two things are not in it:
    - *The liquid that the gas does not carry.* No slip is the least liquid that a
      rising pipe can hold. The methods hold more of it back, and do not meet this
      limit. Just above it, in three flows of gas at 3 to 10 m/s, the median of the 25
      methods gave a total gradient in a vertical pipe of 1.2 to 1.7 times that just
      below it at 5 MPa, 2.0 to 5.5 times at 1 MPa and 7 to 22 times at 0.2 MPa, and a
      friction gradient in a level pipe of 1.2 to 1.5, 1.6 to 1.9 and 1.6 to 2.1 times.
      A faster gas brings them closer: 1.3 to 1.7 times in the vertical pipe at five
      times the velocity that lifts a droplet (Turner et al. 1969). A traverse whose
      liquid fraction falls through 0.001 at low pressure therefore sees the gradient
      fall at once.
    - *Liquid loading.* It is not checked that the gas is fast enough to carry the
      liquid. A gas well that is slow enough to load up with liquid is computed as if
      it lifted all of it, and its bottomhole pressure comes out too low. rodlift is
      not made for gas wells.
- **`guzhov` in a line of wet gas.** The friction of its stratified flow has the no-slip
  liquid fraction as a factor (Brill & Beggs 1991, Eqs. 4.14 and 4.15): it vanishes with
  the liquid, where that of the gas alone should be left. A gas with less than 0.42 % of
  liquid can be in that flow, at a Froude number of 4 or more, and the method then says
  so, with a `CorrelationRangeWarning` that gives the liquid fraction and the friction as
  a multiple of that of the gas alone. In a level line of 150 mm at 2 MPa with the gas at
  3 m/s, 0.11 to 0.27 % of liquid has a friction of 0.05 to 0.13 Pa/m, where the gas
  alone has 7.4 Pa/m and the median of eleven other methods is 13 to 14 Pa/m. With 0.3 %
  of liquid the flow is slug flow, with 29 Pa/m and no warning. Over 10 km of that line,
  6 m³/d of a condensate with 12,000 m³/m³ of gas make a pressure drop of 0.6 kPa, and
  12 m³/d one of 690 kPa, where `beggs_brill_palmer`, `oliemans` and
  `lockhart_martinelli` give 60 to 92 kPa and 218 to 360 kPa. From a comparison with the
  friction factors of 296 measured flows, Brill & Beggs (1991, pp. 4-33 to 4-35)
  conclude that the method "should not be used for gas pipelines".
- **Rates that go to zero.** No method is a model of a pipe at rest, where gas and
  liquid part, and a flow with both velocities zero is refused. A well that produces
  little comes close to it. As both rates go to zero at a fixed ratio (no-slip liquid
  fractions of 0.1, 0.5 and 0.9 in a pipe of 62 mm at the steepest inclination of each
  method), what is left of the gradient is a weight, that of the liquid and the gas at
  the holdup of the method. Friction and acceleration vanish with the velocity in 22
  of the 25 methods (about a millionth of the weight of the liquid at the most, at a
  mixture velocity of 10⁻⁴ m/s), and the holdup goes one of four ways:
    - *A full pipe*, the gas rising through liquid that stands:
      `hagedorn_brown_modified`, `beggs_brill`, `orkiszewski`, `orkiszewski_modified`,
      `duns_ros`, `chierici`, `aziz_govier_fogarasi`, `pearson`, `hasan_kabir`,
      `dukler_minami` and `guzhov` (which has no value with nine parts of gas in ten);
      `mukherjee_brill` too, slowly (0.97 to 0.99 at 10⁻⁸ m/s).
    - *A value below a full pipe*: the end of the holdup chart, 0.968, in `eaton` and
      `dukler_eaton` whatever the ratio; 0.924 in `beggs_brill_palmer`, its factor for
      uphill flow on a full pipe, whatever the ratio up to that much liquid; and a value
      that the ratio of the rates sets, with equal parts of gas and liquid 0.91 in
      `dukler`, 0.94 in `dukler_hughmark`, 0.62 in `lockhart_martinelli` and `oliemans`,
      and 0.53 in `olujic`.
    - *The no-slip holdup*, in the methods that have none of their own:
      `poettmann_carpenter`, `baxendell_thomas`, `fancher_brown` and `yocum`.
    - *0.049 in `hagedorn_brown`*, the first point of its holdup chart, whatever the
      ratio: less liquid than flows in, which the method says.
      `hagedorn_brown_modified` does not go below the no-slip holdup.

    In three methods the friction does not vanish, because a chart is continued beyond
    its end. The energy-loss factor of `poettmann_carpenter` and of `fancher_brown` is
    continued along the last segment of its chart, with a `CorrelationRangeWarning`, and
    rises faster than the velocity squared falls: with equal parts of gas and liquid
    the friction term of `poettmann_carpenter` is 0.14 of the weight of the liquid at
    0.01 m/s and 0.86 at 10⁻⁸ m/s, and that of `fancher_brown` is 2.8 times that weight
    at 0.01 m/s and 12,000 times at 10⁻⁴ m/s. (`baxendell_thomas` is continued too,
    less steeply, and goes to rest.) The friction of `yocum` stays at 0.6 to 4.3 % of
    the weight of the liquid whatever the velocity: on the first segment of its chart,
    and below it, where the method warns, the factor is nearly as the inverse of the
    velocity squared.

- **The ends of the charts.** A chart ends where the data of its authors ended, and a
  flow can be beyond it. What rodlift does there is in the description of each method,
  and these methods also say it, with a `CorrelationRangeWarning` that names the chart
  and its end in the same words for every such flow, so that a traverse says it once:
    - *Held at the value of the end.* Eaton's holdup chart (`eaton`, `dukler_eaton`):
      a holdup of 0.009 below a holdup group of 0.001 and of 0.968 above one of 10.
      Hughmark's curve of the flow factor (`dukler_hughmark`): 0.11 below `Z` = 1 and
      0.98 above 100. The three charts of Hagedorn & Brown (`hagedorn_brown`, and
      `hagedorn_brown_modified` outside bubble flow): outside liquid viscosity
      numbers of 0.002 to 0.49, outside abscissas of the holdup chart of 2.3×10⁻⁶ to
      5.2×10⁻³, and above an abscissa of the secondary correction of 0.089.
    - *Extended in a straight line.* Dukler's holdup chart (`dukler`): below a
      Reynolds number of 100 and below a no-slip liquid fraction of 0.001. Thom's
      friction multiplier in the Griffith, Lau, Hon & Pearson method (`pearson`): with a
      liquid less than 5.3 or more than 794 times as dense as the gas. Yocum's friction
      chart (`yocum`): below a Froude number squared, `v_m²/(g d)`, of 0.02.

    The holdup curve of Lockhart & Martinelli (`lockhart_martinelli`, `oliemans`) is not
    one of them. It ends at a Martinelli parameter of 10 with a holdup of 0.57, and its
    last segment is continued with nothing said, to a full pipe at a parameter of 48.
    Nor are the two charts of Chawla's holdup, which are extended in straight lines. Nor
    are the charts of Duns & Ros (`duns_ros`), whose end segments are continued with
    nothing said. F1 begins at a liquid viscosity number of 0.0042 and F2 to F7 near
    0.002, and water is near or below that: 0.0026 at 1 mPa·s, 0.0008 at 0.3 mPa·s (with
    a surface tension of 0.06 N/m). A warning below F1 would come with every flow of
    water. Nor is the C₂ chart of Griffith & Wallis in `orkiszewski`,
    `orkiszewski_modified` and `chierici`, which is read at its curve of a bubble
    Reynolds number of 3,000 below it and at that of 8,000 above it.

- **How often an end is met.** Counted in 200 vertical wells and 200 level lines drawn
  at random, which the test suite keeps: wells of 800 to 3,500 m with tubing of 2⅜ to
  4½ in., 0.3 to 4 MPa at the wellhead and 5 to 800 m³/d of liquid in tubing of 2⅞ in.
  (in proportion to the area in the others); lines of 200 m to 10 km of 2 to 12 in.,
  with 0.2 to 3 MPa at the outlet and 20 to 1,500 m³/d in a line of 4 in.; oils of 15
  to 45 °API with 10 to 600 m³/m³ of gas and up to 95 % of water.
    - *Lines.* The start of Yocum's chart in 26 of the 200 (13 %), slow lines with
      little gas. The end of Eaton's holdup chart in 18 with `eaton` (9 %) and in 15
      with `dukler_eaton`, lines with little gas. Dukler's chart below a Reynolds
      number of 100 in 10 (5 %) and Hughmark's curve below `Z` = 1 in 4 (2 %), slow
      lines of heavy oil. The other ends in none.
    - *Wells.* The start of Thom's chart in 24 of the 200 (12 %), where the gas is
      dense at the bottom. The original method of Hagedorn & Brown marches 195 of the
      wells (in the other five the flow at the wellhead is critical for it), and the
      modified one all 200 (*The acceleration term of Hagedorn & Brown*, below). The
      original one leaves the chart of the viscosity number in 35 of its wells (18 %),
      the holdup chart at its end in 49 (25 %) and the chart of the secondary
      correction in 1; the modified one in 23 of its wells, none and 5.
- **The original method of Hagedorn & Brown in slow wells.** The holdup of its charts
  is "often" below the no-slip holdup, which upward flow does not allow: the liquid
  would travel faster than the gas. Brill & Mukherjee (1999, p. 30) replace it there
  with the no-slip holdup, which is what `hagedorn_brown_modified` does (it also takes
  Griffith's holdup in bubble flow). `hagedorn_brown` is the method as published, and
  says so where it happens, with a `CorrelationRangeWarning`: in 170 of the 195 wells
  of the sample above that it marches (87 %). In those 195 wells the bottomhole
  pressure of the modified method is 8 % above that of the original at the median,
  more than 10 % above in 86 wells (44 %) and more than twice it in 32 (16 %), 8.8 MPa
  against 2.1 MPa in a well of 15 m³/d in tubing of 4½ in. The slower the well, the
  larger the difference: a median of about 60 % in the wells under 20 m³/d (as in
  tubing of 2⅞ in.) and of 1.4 % in those over 150 m³/d. It is below that of the
  original in 22 wells (11 %), by 3.3 % at most, where its acceleration term is the
  smaller (next item): wells with more gas, 300 m³/m³ at the median against 68 in the
  others. Against measured wells, Lawson & Brill (1974,
  [doi:10.2118/4267-PA](https://doi.org/10.2118/4267-PA)), who ran the method on 726
  well tests with its charts extended as their appendix lists, find that it
  "overpredicts pressure loss for heavier oils and underpredicts pressure loss for
  lighter oils" (p. 910). Of the two, use `hagedorn_brown_modified` at the rates of rod
  pumping; *The default method for wells*, above, compares both with measured wells,
  and with the errors that Aziz et al. (1972) print for the method.
- **The acceleration term of Hagedorn & Brown.** The books print the method with the
  kinetic-energy group of the slip density, `E_k = ρ_s v_m v_sg / p` (Brill & Mukherjee
  1999, Eqs. 4.8 and 4.9), and say of that term that it "was not used by Hagedorn and
  Brown to analyze their data and is known to overpredict acceleration" (p. 30). Where
  the gas moves fast at the wellhead (much gas, a low wellhead pressure, a high rate),
  the holdup of the charts stays far above the no-slip holdup, the slip density is
  many times the no-slip one, and `hagedorn_brown`, which keeps the term, stops the
  traverse there in critical flow. It does so in 5 of the 200 wells of the sample
  above, all at the wellhead itself, where the gas moves at 33 to 102 m/s, the no-slip
  holdup is 0.02 to 0.05 and that of the charts 0.40 to 0.66.
  `hagedorn_brown_modified` takes the term of Duns & Ros, with the no-slip density
  (Eq. 4.53), which is the fourth modification of the same page, and marches all 200.
- **Orkiszewski's slug density below the no-slip density.** The lower bounds of the
  method on its distribution coefficient Γ (Brill & Mukherjee 1999, Eqs. 4.77 and 4.78)
  do not keep the slug density at or above the no-slip density: the liquid would travel
  faster than the gas. Brill & Mukherjee (p. 38) say that Γ "can become too large a
  negative number for high flow rates corresponding to large values of v_m", and replace
  the slug density there with the no-slip density, and the friction with that of the
  mixture without slip: that is `orkiszewski_modified`. It happens below 10 ft/s as
  well, where the bound is `Γ ≥ −0.065 v_m`, as in an oil-continuous slug at 4.9 ft/s in
  tubing of 3 in. `orkiszewski` keeps the method as published and says so with a
  `CorrelationRangeWarning`: in 105 of the 200 wells of the sample above. In 6 of
  them the slug density falls below the density of the gas as well. There it is held at
  that of the gas, and the friction, which is negative only there, at zero, and the
  method says that too. In the 105 wells the bottomhole pressure of `orkiszewski` is
  below that of `orkiszewski_modified`: by 3.2 % at the median, by more than 10 % in 21
  wells and by 41 % at most, 1.8 MPa against 3.1 MPa in a well of 254 m³/d in tubing of
  3 in. Where the method says nothing the two agree at the median and differ by 4.3 %
  at most, above 10 ft/s, where the modified method has its own equations for Γ. With
  viscous liquids a large positive Γ can put the slug density above that of the liquid;
  both methods then hold it at the density of the liquid, a holdup of 1, and say so
  (none of the 200 wells meets it). Where `orkiszewski` warns, use
  `orkiszewski_modified`.
- **The Taylor bubble of Orkiszewski and of Chierici et al. in viscous liquids.** In
  slug flow both methods take the holdup from the rise velocity of the Taylor bubble,
  `v_b = C₁ C₂ √(g d)`, with C₁ read from the chart of Griffith & Wallis (1961, Fig. 8)
  at the bubble Reynolds number `ρ_L v_b d / μ_L`. The chart was measured with air and
  water down to a bubble Reynolds number of 485, a point of Dumitrescu's at C₁ = 0.2,
  and is drawn from there to the origin through no measurement. In a viscous liquid the
  bubble Reynolds number falls below 485, and C₁ and the rise velocity towards zero: the
  bubble hardly rises, and the holdup of the slug falls to about the no-slip holdup. In
  an oil of 850 kg/m³ that barely flows, this happens from 12.6 mPa·s in tubing of
  2⅜ in., 17.1 mPa·s in 2⅞ in., 23.2 mPa·s in 3½ in. and 35.3 mPa·s in 4½ in.
  `orkiszewski`, `orkiszewski_modified` and `chierici` say so there with a
  `CorrelationRangeWarning`. In an oil of 50 mPa·s in tubing of 62 mm, with 0.05 m/s of
  liquid and 0.5 m/s of gas, the three give 0.1 to 0.9 kPa/m, and `aziz_govier_fogarasi`,
  `hasan_kabir` and `duns_ros`, which do not read the chart, 3.9 to 4.2 kPa/m. Of the 200
  wells of the sample above, 38 meet it. In them the bottomhole pressure of
  `orkiszewski_modified` is below the median of those three methods by 14 % at the
  median, by more than 25 % in 12 wells and by 51 % at most; in the other 162 wells it is
  within 0.8 % of it at the median. The three themselves agree within 1.7 % of their
  median, at the median, in both groups. Above a liquid Reynolds number of 6,000, where
  the chart of C₂ ends, Orkiszewski's equations do not read C₁, and the extension of
  Chierici et al. adds 0.2 v_m to it, so that the rise velocity steps there: in an oil
  of 850 kg/m³ in tubing of 62 mm by a factor of 1.26 with `orkiszewski` and 1.93 with
  `chierici` at 20 mPa·s, and of 119 and 353 at 50 mPa·s. Where they warn, use one of
  the three methods named.
- **Annular flow of Hasan & Kabir.** The method has annular flow where the gas is faster
  than `3.1 [σ g (ρ_L − ρ_g)/ρ_g²]^¼` (Hasan & Kabir 1988, Eq. 13), whatever the rate of
  the liquid: "about 50 ft/sec [15 m/s]" for air and water at standard conditions, and
  1.5 m/s under a gas of 50 kg/m³, with an oil of 800 kg/m³ and a surface tension of
  20 mN/m. Its equations of that pattern are those of the gas core with its droplets, in
  a pipe that the core fills: the film "is typically less than 5% of the tube diameter,
  thus introducing little error even if it is neglected in calculating tube diameter"
  (p. 269). At the pressure of a well, a flow that is mostly liquid has a gas that fast.
  `hasan_kabir` asks the two criteria of bubbly flow first (a void fraction of bubbly
  flow below 0.25, or below 0.52 in a liquid fast enough to break the bubbles up) and
  has annular flow where neither is met: with that oil at 3 m/s in tubing of 62 mm, the
  flow is one of dispersed bubbles up to 5.2 m/s of that gas. The Appendix of the paper
  lists the criteria without an order. Up to 1.1 that of annular flow was asked first,
  and a well of 3,000 m of that tubing with 600 m³/d of a 38 °API oil, 250 m³/m³ of gas
  and 8 MPa at the wellhead had 37.0 MPa at the bottom. It has 30.1 MPa now, where eight
  of the nine other methods for wells have 26.9 to 29.7 MPa and `aziz_govier_fogarasi`
  has 21.3 MPa.

    The flows that stay annular can still have much liquid. The friction factor of the
    film in the paper, `1 + 300 δ/d = 1 + 75 (1 − f_g)` (Eqs. 38 and 39), makes the film
    a quarter of the holdup: where the holdup is above 0.2 the film is thicker than the
    5 % of the paper, and the method emits a `CorrelationRangeWarning` with the
    thickness. For two given fluids that is one no-slip holdup, whatever the gas
    velocity: 0.12 with the oil and the gas above. The gradient is then far from that of
    the other methods, on either side. With the oil above at 2 m/s and the gas at 5 m/s,
    a film of 0.080 of the diameter, it is 15.8 kPa/m, 87 % of it friction, where the
    nine other methods for wells have 3.0 to 6.2 kPa/m. With the oil at 1 m/s and the
    gas at 1.54 m/s, a film of 0.094, it is 2.4 kPa/m where they have 3.7 to 4.9 kPa/m:
    the weight is that of the core, without the film. In this second flow the holdup,
    0.377, is also below the no-slip holdup, 0.394, with which the liquid would rise
    faster than the gas: in a rising pipe the method emits a second
    `CorrelationRangeWarning` there. In the well above, the last 16 m below the wellhead
    are annular, with a film of 0.084 to 0.086 of the diameter and a gradient of 22 to
    23 kPa/m, three times the 7.6 kPa/m of the dispersed bubbles just below them.

    In the measured wells of the study (*The default method for wells*, above) the order
    of the criteria moves the pressure of `hasan_kabir` in three of the 44 wells of Aziz
    et al. and in nine of the 27 of Chierici et al. Of the wells that move, nine come
    closer to the measured pressure and three go further from it. Over the 27 the method
    is off by 7.4 % in absolute value, where it was off by 11.1 %; in the 12 of them
    with 150 m³/d of oil or more, where the nine are, it is 6.1 % high on average, where
    it was 13.9 % high, and 49 % high at the most, in the well of 1,092 m³/d, where it
    was 76 % high. Over the 44 it is off by 8.6 % in absolute value, where it was off by
    9.1 %. The releases 0.1.0 and 0.2.0 of the study, which run rodlift 1.0.0, have the
    numbers of before. With the new order the method gives the first warning in five of
    the 27 wells, the one of 1,092 m³/d among them, and in one of the 44, and the second
    in three of the 27.

- **Eaton's friction chart with little gas.** The chart has no limit of liquid alone.
  On its straight line, from an abscissa of about 4,000 to 7×10⁴, the friction factor
  falls from 7 to 0.07, where a Moody factor is 0.02 to 0.03. Brill & Beggs (1991)
  report that this line is probably incorrect and that the correlation gives an
  extremely large friction factor as single-phase liquid is approached. rodlift takes
  the chart as it is drawn, with a `CorrelationRangeWarning` on the straight line, and
  below the chart, where there is too little gas for it to have a line, uses the
  friction factor of the homogeneous mixture, which meets that of the liquid. A
  traverse that crosses the bubble point therefore sees the friction gradient jump
  where the chart begins: from 13 to 3,600 Pa/m in a 2,000 m well, a few metres above
  the bubble point, and from 372 to 9,200 Pa/m in a level line. With little gas,
  choose another method.
- **Eaton's method outside the pipes of its tests.** The friction chart has a curve for
  each of the three diameters of the tests, 2, 4 and 17 in. (51, 102 and 432 mm), and
  rodlift interpolates between them. A smaller pipe takes the curve of 2 in. and a
  larger one that of 17 in., with a `CorrelationRangeWarning` (the diameters have a
  margin of 5 %, so that tubing of 2⅜ in., 1.995 in. inside, is taken as a pipe of
  2 in.). Brill & Beggs (1991) advise against the method in pipes under 2 in. and ask
  for care above 17 in.: a chart extended to 32 in. gave less pressure loss than the
  gas alone. The curves are not extended for that reason. Extended linearly in
  diameter, they give 18 Pa/m in a line of 32 in. with gas at 10 m/s and 40 kg/m³ and
  0.3 % of liquid, two thirds of the friction of the gas alone; the curve of 17 in.
  gives 35 Pa/m.
- **Dukler's holdup with a light gas.** With a gas of about 1 kg/m³, as near the
  atmospheric pressure, the holdup of `dukler` can fall as the liquid rate rises. In a
  level pipe of 100 mm with water, and a gas of 1.2 kg/m³ at 8 m/s, it goes from 0.022
  at 0.05 m/s of liquid to 0.016 at 0.077 m/s, and rises from there on. That is in the
  holdup chart: more liquid takes the flow to a curve of a higher Reynolds number, whose
  holdup is lower, and with a light gas this outweighs the rise along each curve. The
  friction rises all along, and with a gas of 3 kg/m³ the holdup does too. Up to 1.1 the
  chart was read in another way between its curves: the holdup of this flow stepped down
  by 24 % at 0.0767 m/s, and that of a large line at high pressure could be below the
  no-slip holdup ([Modelling choices](verification.md#modelling-choices)).
- **Temperatures** come from the temperatures of the surroundings at the two ends of
  the pipe. The fluid is at the temperature of the surroundings, or follows it with
  the Shiu & Beggs relaxation distance of each section; there is no coupled energy
  balance. In a well the surroundings follow the vertical depth, with one geothermal
  gradient between the two ends. In a level pipe, and in a line over hills (a pipe
  whose net rise is less than half of the height it travels, up and down), they
  follow the distance along the pipe, and the fluid is at their temperature.
- **Step size.** A traverse chooses its steps from an estimate of the error of each
  step, short ones around a change of flow regime, where the gradient of most
  correlations jumps, and reports the sum of the estimates (`pressure_error`). That
  is the error left by the step size, not the error of the correlation. With equal
  segments (`segments=...`) a jump inside a segment costs accuracy, and the end
  pressure moves in steps as the rate changes: by up to 400 kPa between neighbouring
  rates in one example with 50 segments, against 2 kPa with the default. Such a
  segment is kept when the jump changes its pressure change by no more than
  `error_tolerance` of the pressure, and is `"not_converged"` otherwise. Where the
  pressure stays at a change of regime along the pipe, the chosen steps follow it in
  steps of metres. A traverse that chooses its steps evaluates the gradient at most
  100,000 times and 1,000 more for each section of the pipe, and then marches the rest
  in equal segments, with a warning.
- **A segment with two answers.** Where the gradient jumps with the pressure, the
  equation of a segment that holds the jump can have two solutions, and a traverse finds
  the one on the side from which it comes. A traverse from the wellhead down and one from
  its end pressure back up then differ in that segment, by the jump times its length. A
  change of flow regime is such a jump. So is the friction factor of `beggs_brill`,
  which is 64/Re up to a Reynolds number of 2,000 and that of a smooth pipe above it:
  0.032 and 0.049 there. In one example, a well of 300 m in 30 equal segments, the way
  back up ends 4.5 kPa below the 500 kPa of the wellhead, all of it in the segment at
  the wellhead; with the steps that the traverse chooses itself it ends 39 Pa below,
  within the error that it reports.
- **Single pipe.** A traverse follows one pipe or well from end to end; there are no
  networks, chokes or artificial-lift devices inside it.

## Sucker-rod pumping

- **Predictive model of a vertical well.** The damped wave equation with viscous
  damping (Gibbs) and an optional rod–fluid annulus term (Lea). Coulomb (mechanical)
  friction, deviated or crooked wells and fluid inertia are not modelled.
- **Polished-rod motion**: either the exact kinematics of a beam pumping unit from its
  API Spec 11E dimensions (`PumpingUnit`: Class I, Class III with crank counterbalance
  and air-balanced units, at constant crank speed), or a Fourier series in the crank
  angle (`SurfaceMotion`). The default Fourier coefficients are Laine, Cole &
  Jennings' (1989) average for conventional units, within about 9 % of the stroke of a
  particular unit at worst (3 % on average); `SurfaceMotion.harmonic` gives simple
  harmonic motion. Varying crank speed (motor slip) is not modelled, and the unit's
  dimensions must be supplied: rodlift ships no catalogue of commercial units.
- **Gearbox torque** (`torque_analysis`, `gearbox_torque`) follows the API torque-factor
  method with crank or air counterbalance and, optionally, the articulating inertia of
  the beam; rotary inertia (a varying crank speed) and the structural torque efficiency
  are not included. `torque_analysis` and `optimum_counterbalance` take a simulated card
  and refuse a diagnosed one, which does not keep its surface card; `gearbox_torque`
  takes the loads of a measured card at their crank angles.
- **Diagnostic analysis** (`diagnose`) computes the pump card and the rod-load profile
  from a measured surface card (position and load equally spaced in time over one
  cycle), by finite differences or Fourier series, with a damping coefficient that is
  given or estimated from the hydraulic power (`estimate_damping`). The damping is
  constant over the cycle and the rod string has one material; converting a
  load-versus-position card to a time series is left to the user. Only the first 20
  harmonics of the measured position are used by default, to keep its noise out of
  the pump card; the load is used as measured. The card is taken as periodic.
  `diagnose` reports one that is not a whole cycle: more than one cycle, or a last
  point that does not lead back to the first, by 1 % of a cycle or more. It reads the
  position alone, and a jump has to stand out from the noise of the position and from
  the reversals of the motion to be reported. Whether the points are equally spaced in
  time is not checked, and a card of fewer than 24 points is not checked for its cycle.
- **The units and the order of a surface card.** `diagnose` also reports a card whose
  mean load is below half of the weight of the rods in the fluid, such as one in kN or
  lbf; a stroke that would accelerate the polished rod more than gravity, such as most
  in inches; and a polished rod that does not move, or that takes power out of the well,
  as with the points in the reverse order of time. It does not see a position in feet,
  loads that are too large, or the reverse order in the card of a well that does not
  pump. A pump that gives power to the rods is not reported: with an assumed damping it
  is common in wells that hardly pump.
- **Reading a pump card** (`read_pump_card`) takes from a pump card, of `simulate` or of
  `diagnose`, the gross and the net stroke, the fillage, the two load lines and the fluid
  load, the intake pressure that the fluid load gives under a discharge pressure that is
  given, the gas and the liquid stroke, and one of three conditions: a full pump, gas
  interference or a fluid pound (Gibbs 2012; Takacs 2015). The books leave the load lines
  and the opening of the travelling valve to the eye of the analyst. The rules by which
  the function reads them are its own, and
  [the theory page](theory/rod-pump.md#reading-a-pump-card) states them. What the reading
  does not tell:
    - *The intake pressure is a small difference of two large numbers.* The card of a
      simulation gives back the intake pressure of the run. Through `diagnose`, on the
      runs of a test with 0.3, 1.5 and 3 MPa at the intake, the fluid load was read 0.6
      to 1.1 % too large and the intake pressure 0.06 to 0.11 MPa too low: the simulator
      has the damping of the rods in the fluid (`damping_viscosity`), which the
      diagnosis does not take out of the card, and with next to none of it the fluid
      loads agreed within 0.02 %. It is the error that Gibbs names: "the analyst will
      read a fluid load that is too large, and this will result in a computed pump
      intake pressure that is too low" (2012, p. 180). The damping factor of the
      diagnosis counts for more: on a run with water and 3 MPa at the intake, each 0.01
      between it and the factor of the simulation moved the fluid load by 1.7 % and the
      intake pressure by 0.15 MPa. Too little damping in the diagnosis gives a larger
      fluid load and a lower intake pressure. A measured card has the friction of its
      well besides.
    - *The discharge pressure is given*: `discharge_pressure` of a simulation, or the
      function of that name. The procedure of Gibbs (2012, pp. 166-172), which finds it
      together with the intake pressure, is not implemented.
    - *The liquid stroke depends on where the gas is taken to be* (`min_valve_spacing`).
      The equation of Gibbs (2012, Eq. 4.19) is of a barrel in which the gas has risen
      above the liquid, or of a pump with no volume between its valves at the bottom of
      the stroke: no gas stays there. The book draws the barrel so, and says of it: "In
      reality, the gas and liquid are mixed" (p. 169). Given the distance between the
      valves, the function reads the chamber as one mixture, as the chamber of
      `simulate` is, and part of the gas stays between the valves; with zero, the
      default, it is the equation as it is written. The two liquid strokes differ by
      the gas that stays, and the function does not know which of the two a pump is
      nearer to. The simulated cards of the tests are of a chamber that is one mixture:
      they show how far apart the two assumptions are, and not how far either is from a
      well. Of a pump with 0.35 to 0.49 m between its valves at the bottom of a stroke
      of 2.1 to 2.4 m, the equation as it is written gave 1.6 to 1.8 % less liquid than
      the run with water where `simulate` had a `fillage` of 0.5, and 4.5 to 5.4 % less
      with 0.3, under 0.3 MPa at the intake; 8.3 to 8.6 % and 35 to 36 % less under 3
      MPa; and 2.5 to 74 % less with oil and gas. With the distance of the run, the
      liquid came back within 0.8 % with water and 1.6 % with oil and gas: the reading
      and the simulator make the same chamber. The distance is `min_valve_spacing` of a
      simulation result, and not `dead_space` of the pump, the spacing with the rods at
      rest; for a measured card it is that spacing less the overtravel of the plunger,
      where it is known. The compression of the liquid and the gas that goes into
      solution in it are left out.
    - *A fluid pound and gas interference are told apart by the intake pressure alone.*
      The fluid load as a part of the largest that the pump can have is 1 less the
      intake pressure over the discharge pressure, so the limit (0.98 by default, an
      argument) is an intake pressure of 2 % of the discharge pressure: below it a pump
      that is not full is read as pounding fluid, wherever its gas came from, and above
      it as held back by gas. The handbook gives the principle and no number (Takacs
      2015, p. 484). Under a discharge pressure of less than fifty atmospheres, 5.066
      MPa, no card with one atmosphere or more at the intake is read as a fluid
      pound: in a test, a well of 300 m that is pumped off, with 0.11 MPa at the intake
      of a pump half full under 3.4 MPa, reads as gas interference. And a pump whose
      only gas is the free gas of its own fluid reads as a fluid pound where its intake
      pressure is that low: an oil with 3 m³/m³ of gas at 0.2 MPa, under 11 MPa. A
      fluid load that is read 1 % too large can take a card across the limit, as it did
      with one run of the tests, diagnosed by either method. A choked pump is not told
      from a pumped-off one: its cards "are very similar to cards found in pumped-off
      conditions" (Takacs 2015, p. 487).
    - *With tubing that is not anchored, the strokes are those in the barrel.* The card
      is referred to the barrel before it is read, and `gross_stroke`, `net_stroke` and
      `fillage` are those of that card, not of the positions as they were given: a full
      pump has a fillage of 1. The difference of the two extreme positions as they were
      given is `plunger_travel`, which is the gross stroke "relative to the casing" of
      Gibbs (2012, Eq. 3.42): over it, the net stroke of a full pump is short by the
      stretch of the tubing (in a test 0.10 m in 2.25 m, which leaves 0.954, and 0.948
      with the fillage of the card, 0.993). The card has to be one of tubing that
      stretches. Where the stroke in the barrel comes out longer than the travel by
      more than the points of the card are apart at the two ends of that travel, the
      function says so: at the highest position and at the lowest, the distance to the
      farther of the two points next to it, the two added. A card shows no more of an
      end of its travel than that: in a test, a card of sixty points of tubing that
      does stretch came out 14 µm longer, where the two distances add to 50 mm, and
      nothing is said of it. The card of a full pump in anchored tubing is one that
      comes out longer, by the stretch of the tubing where its load comes on and off
      with the plunger at rest, as on a card of straight lines. Not every such card
      does: of the whole cards of three runs of a pump of water, that at 800 m came out
      5 mm longer and was reported, and those at 300 and at 500 m came out 0.4 mm
      shorter, where the tubing would stretch 2 and 6 mm. And the fewer the points of a
      card, the farther they are apart, and the more it can come out longer with
      nothing said: the card of a run at 1,500 m, of 400 points, came out 63 mm longer
      and was reported, also with every fourth of its points; with every tenth, forty
      points, it came out 54 to 65 mm longer from each of the ten points at which the
      count can begin, and was reported from seven of them, the two distances adding
      to 67 to 104 mm from the three others. The card of a pump that is not full gives
      no such sign.
    - *Leaks and mechanical faults have no class.* Of the twenty cards of Table 6.1 of
      the handbook (Takacs 2015, pp. 489-490), the function reads the ideal card, the
      full pump with unaccounted friction (as a flag, which needs `rod_diameter` for the
      buoyancy line of a card of true loads), the slight and the severe fluid pound, the
      well pumped off and gas interference. It does not read plunger tagging, a tubing
      anchor that slips, a bent or sticking barrel, a worn or split barrel, a sticking
      plunger, a gas-locked pump, a choked pump, a travelling valve or pump that leaks
      or leaks badly, a standing valve that leaks or leaks badly, a worn-out pump, the
      delayed closing of the travelling valve, or a hole in the barrel or a plunger that
      pulls out of it. Such a card is read as one of the three conditions all the same.
    - *Loads far beyond a load line.* One sample of a load cell that is not as the
      others, or the blow of a plunger that tags, can lie more than a fluid load beyond
      a load line. Where the loads of the last tenth of the rise and those of the last
      tenth of the fall are flat and apart, as on the card of a pump whose valves open
      before the last tenth of a stroke, such loads neither make a line nor move one.
      The function reads the lines without the highest loads of the card that count
      for less than half of the last tenth of the rise, and without the lowest that
      count for less than half of the last tenth of the fall, by the distance that the
      plunger travels at their points, and reports it with a `SimulationWarning` that
      gives the range of the loads and the range that was read. On the cards of the
      twenty runs of a test with anchored tubing (water, and oil with gas; fillages of
      1 to 0.3), one load or three, 1.1 to 30 fluid loads beyond a line next to the
      end of its stroke, or one in the middle of the rise, left the reading as it was,
      to the last digit. Four things remain. Loads that count for half of a tenth or
      more are loads as the others: the function does not tell a plunger that rests on
      its tag that long, or one sample in the middle of the stroke of a card of few
      points (0.63 of the tenth of the rise on a card of 40 points), from a load line,
      and reads it as one or refuses the card. Tubing that is not anchored stretches
      under the load of each point, so that a load far beyond a line also moves its
      point in the barrel: on the twenty runs of the test with such tubing, which
      stretches by 0.34 to 0.49 of a tenth of the stroke under one fluid load, the
      reading was as it was with loads 1.1 and 1.5 fluid loads beyond a line, and the
      card was refused, as one without a load line, with 3. And where the two tenths
      are not flat and apart, a line is held over little of its tenth, and the range
      of all the loads is what tells it from the loads before it: there one load far
      beyond a line can still be read as the line. Such is the card of a travelling
      valve that opens within the last tenth of the fall, which is reported as it
      comes: on that of a run whose valve opens 0.04 of the stroke above the bottom,
      one load 1.1 fluid loads above the upper line gave a fluid load 1.6 times that
      of the run, and the warning of a fluid load that leaves no intake pressure with
      it. Last, the loads that were left out may be a load line after all. On a card
      drawn with a load of 6 kN that comes off to 3 kN at the top of the stroke, and to
      none 0.017 of the stroke above its bottom, over a third of the last tenth of the
      fall, the function took the 3 kN for the lower line, a fluid load of half, where
      the middle of the range of all the loads gives the whole, and with 5.7 kN in the
      place of the 3 kN a fluid load of 0.3 kN: it cannot tell those last loads from
      the blow of a plunger that tags, and its warning says that the fluid load is too
      small if they are a line. The cards of four runs of a test whose valve opens
      0.014 to 0.057 of the stroke above its bottom, as `simulate` gives them and as
      `diagnose` computes them, were not read so: the load before the opening is that
      of a compression, and not flat.
    - *What is reported, and what is refused.* A card without area gets a
      `SimulationWarning`: that of a pump whose valves do not open, and that of a pump
      that delivers next to nothing, such as a run of a test that delivered 9 litres a
      day and whose card had 0.0005 of the rectangle of its ranges of position and load
      (the limit is 0.001). What is read from the loads of such a card may not be a
      fluid load. That warning is for the card of a simulation, and is not to be
      expected from that of a diagnosis, where the work that is left in the card follows
      the damping factor: on the gas-locked run of the tests by 0.023 of the rectangle
      for each 0.01 of the factor, so that the limit of the warning is 0.0004 of the
      factor to either side. The card of that run had next to no area with a factor of
      0.052. With the factor of the run, 0.05, it had 0.004 of the rectangle and was
      read, as a card whose travelling valve opens in the last tenth of the fall, where
      the lower load line is read, which gets a `SimulationWarning` too. With 0.06 it
      gave work to the rods. Such a card is refused: it is travelled the wrong way, or
      it is the card of a diagnosis with more damping than the well has, as can be that
      of a well that hardly pumps. A load of the fall that is above the middle of the
      two load lines again, after the point that was read as the opening of the
      travelling valve, gets a `SimulationWarning`: the opening is the first point of
      the fall at the lower line, so that one load that is not as the others can be
      read as it, and the net stroke too long. Where the loads that follow such a point
      are below the middle already, nothing is said. A card that has no load line, such
      as one whose load is off before the top of the stroke, is refused.
- **What a simulation and a diagnosis take.** Both divide the rod string into cells that a
  stress wave crosses in one step of time. The cells are as many as the steps that a wave
  takes along the string: more with a longer string and with a higher pumping speed.
  `simulate` and `diagnose` refuse, with an `InvalidInputError`, a rod string that a wave
  takes longer to travel than the cycle of the pump, or of the card, lasts: at 8
  strokes/min, more than 38 km of steel rods, and with 1,500 m of them, more than 205
  strokes/min. The grid then has no more cells than the cycle has points (times
  `resample` in a diagnosis). A wave travels the rod string of *Getting started* in 0.04
  of its cycle, and one of 5,000 m at 20 strokes/min in 0.32. A run without `cycles`
  covers 15 s of the well at least and 100 cycles at most, and from 400 strokes/min the
  first is more than the second: `simulate` then refuses the speed, unless `cycles` is
  given. In 1.0 nothing bounded this work: a simulation at 100,000 strokes/min took
  twelve minutes, and a diagnosis with a rod string of 10⁹ km was stopped at 1.5 GB of
  memory, after less than a second.
- **Plunger slippage** (`plunger_slippage`, `plunger_clearance`) is a separate
  calculation from the empirical equations of Patterson et al. or laminar gap-flow
  theory; `simulate` does not subtract it from the delivered rate.
  `rod_pump_operating_point` does: the leaked liquid fills part of the barrel in place
  of fluid from the well, so it comes off the volume that the pump takes in (Takacs
  2015, Eq. 4.91), and with free gas at the intake the liquid delivered falls by less
  than the slippage. The leak does not enter the simulated chamber, so its help in
  compressing the gas is not counted. The empirical equations were fitted to water
  tests with 1.5-2 in metal plungers; soft-packed plungers, worn or scored barrels and
  leaking valves are not modelled.
- **Design checks** (`rod_string_loading`, `check_pumping_unit`) compare a card with the
  rod material and the pumping unit's ratings: `rod_string_loading` a simulated or a
  diagnosed card, and `check_pumping_unit` a simulated one, because it reads the surface
  card and the pumping speed, which a result of `diagnose` does not hold. The checks are
  the modified Goodman diagram for steel rods (API RP 11BR, with the high-strength and
  premium-connection variants given by Takacs), the API Spec 11E torque, structure and
  stroke ratings read from the unit designation, the critical pumping speed (Takacs Eq.
  5.4) and the reducer rating speed. They check a given design; rodlift does not design
  taper lengths or select a unit. Fiberglass rods, slimhole-coupling derating
  tables and corrosion allowances other than the service factor are left to the user.
  Rod compression is judged on the effective load (true load plus fluid pressure times
  rod cross-section); the simulator has no plunger friction or valve pressure drop, so
  buckling caused by them at the bottom of the string is not predicted. A diagnosed card
  reaches the effective load at the pump end, zero while the travelling valve is open,
  with the error of its solution of the wave equation, so its check allows for 3 % of
  its fluid load: compression shallower than that is not reported, and the error can
  hide some that is deeper (up to 5.9 % of the fluid load in random wells). The
  allowance was set from random wells simulated on the default grid, or on a finer one,
  whose cards had a time step of 5 ms or less: the error reached 2.4 % of the fluid
  load, and 2.3 % in 9,572 more of them. It is not a limit, and a flag on the bottom
  section can come from the error alone: on a coarser card (it reached 10 % at 10 ms),
  and where the fluid load is a small part of the loads of the rods. A search for the
  largest error found 7.7 %, in a well whose fluid load is a ninth of the range of its
  surface load. On a coarse card the finite differences with `resample=4`, or the
  Fourier method, err less than the default.
- **Pump intake pressure from a fluid level** (`pump_intake_pressure`): casinghead
  pressure, a stepwise static gas column and the annular liquid column, lightened by the
  gas bubbling through it after Hasan, Kabir & Rahman (1988). The liquid column has one
  density (no oil-water layering), and the churn regime above a void fraction of about
  0.55 is not modelled.
- **Not included yet:** prime-mover sizing, rod-string taper design.
- **Pump model.** The chamber takes in the fluid that reaches the intake after downhole
  gas separation, as a uniform mixture, and conserves its mass while both valves are
  closed; the tubing is anchored or not. With the valves closed the fluid keeps the
  composition it had at the intake: its free gas follows the gas law and none of it
  dissolves in the fraction of a second that the compression lasts (Takacs 2015), and
  the oil is compressed as `BlackOil` compresses an oil above its bubble point, by the
  integral of the fluid's oil-compressibility correlation (joined, for an oil with
  little or no gas, to the compressibility of a dead crude oil). The liquid rate is the liquid taken in over the effective plunger stroke; a pump through
  whose valves no fluid goes, such as a gas-locked pump, has the status
  `"not_pumping"`. Not modelled: gas and liquid separating inside the barrel, the
  plunger slippage that feeds a gas-locked pump, pressure drops and leaks at the
  valves. A pump that fills partly (`fillage`) takes in gas at the intake pressure
  besides the fluid of the well, mixed with it as its free gas is: its travelling valve
  opens late in the downstroke, as in a fluid pound (Takacs 2015, Sec. 6.4.2.3.1). That
  gas goes up the tubing with the fluid. With water alone, which has no oil to count the
  gas by, a trace of oil carries it, a hundred-thousandth of the liquid. With a fillage
  so small that somewhere in the tubing no more than 0.1 % of the volume that flows is
  liquid, that part of the tubing is computed as gas
  with traces of liquid ([Multiphase flow and traverses](#multiphase-flow-and-traverses)),
  with no check that the gas carries the liquid, and the discharge pressure falls
  towards that of a column of gas: in a well of 1,500 m with 1.5 MPa at the intake and
  1 MPa at the wellhead, from 11.9 MPa at a fillage of 0.0014 to 1.14 MPa at 0.0013. A
  pump that fills is computed by the same rule where its fluid has that much gas of its
  own, a gas-liquid ratio of about a thousand times the wellhead pressure in
  atmospheres: in a well of 1,500 m with 2 MPa at the intake and 0.3 MPa at the
  wellhead, whose pump takes in all the gas of its fluid, the discharge pressure is
  8.1 MPa at a gas-oil ratio of 2,800 m³/m³, 4.5 MPa at 3,000 and 0.35 MPa at 3,500.
  For the one and for the other, a `SimulationWarning` gives the length computed so.
  The fillage is an input, as the intake pressure is, and it is that of what the
  pump takes in: not the net stroke over the gross stroke of a pump card (the `fillage`
  that `read_pump_card` gives). The gravity of the gas of the fillage is not an input:
  it is that of the free gas of the fluid at the intake. Where none is free there, it is
  that of the first gas that is free at a lower pressure, so that a run is the same on
  the two sides of the pressure of the first free gas: the lightest gas of the fluid
  model, or all the gas of the fluid where Katz's gravity of the dissolved gas is not
  above that of all the gas (a heavy oil, a heavy gas, much gas in solution). A fluid
  without gas, of a GOR of 0 or water alone, has gas of its `gas_sg` in the barrel, which
  is then the gravity of the gas of the annulus. A fluid with gas, however little, has
  the gas that it gives up first: a run with a GOR of 0 and one with a trace of gas can
  so differ, by as much as the z-factors of the two gases do at the pressures of the
  pump.
  Not modelled: a level of the liquid in the barrel and the impact of the plunger on it,
  a pump whose intake is choked, and a fluid level that falls from stroke to stroke. A
  plunger that reaches the standing valve in
  the periodic cycle is reported (`"pump_tagging"`), with the valve spacing that the
  pump lacks; the impact itself is not modelled.
- **Pumps that tag.** A plunger that reaches the standing valve is taken to pass it, and
  the run is that of the same pump with the standing valve lower by the distance passed
  ([The plunger at the standing valve](theory/rod-pump.md#the-plunger-at-the-standing-valve)).
  So the run of a pump that tags does not depend on how much spacing it lacks. Of 4,000
  random wells 455 tag. With the standing valve lower by half the distance that the
  plunger passes it, and sixty cycles of each, the loads of 448 of the 453 that still
  tag are within 10⁻⁴ of their range from those of the pump as it is spaced, and the
  furthest is 3.9 % from them (in 1.1: 363 of the 453, and 31 %). Of the five, two have
  a travelling valve that closes a second time below the standing valve: it closes on
  an empty chamber, where the pump with the valve lower has fluid under its plunger (22
  of the 455 have such a closing). The cycles of the other three still change after
  sixty. In 106 of the 455 the travelling valve closes a second time above the standing
  valve, on the way down. To tell that from a plunger that turns there, the simulator
  marches a copy of the model ahead from the closing, once in a descent, which costs
  time steps: none for a pump that never passes its standing valve, 6 % more at the
  median of the 199 default runs in which a copy is marched, 37 % at most (a valve that
  closes at the top of the stroke), and 0.5 % of the time steps of the 4,000 runs
  together. The pump with the standing valve lower by the whole distance, which just
  clears its valve, is not always on the cycle of the run that tags: with free gas that
  can be another cycle (see *Periodic cycle*). Simulated itself, it is within 10⁻⁴ of
  the load range of the run that tags in 379 of the 455 (in 1.1: 302), among them all
  40 without gas, and more than 1 % from it in 50, in 46 of which it has spacing to
  spare, up to 28 cm.
- **Rod grid.** The rod string is divided into equal cells sized by the time step, and a
  change of rod diameter may fall inside a cell: a rod section of any length is
  resolved. The default time step is at most 5 ms (`default_points_per_cycle`). With it,
  up to 10 strokes/min and with a rod string of 750 m or more, nine wells in ten have
  the peak polished-rod load within 0.3 % of its value with eight times the points, the
  minimum load within 0.4 % of the range of the loads, and the plunger stroke within a
  hundredth of a percent (at most 1.0 %, 0.7 % and 0.09 % in 881 random wells). Faster
  wells have fewer points per cycle and shorter strings fewer cells: there the loads of
  nine wells in ten are within 0.7 %, and the errors reach 2.5 % of the peak load and
  1.7 % of the range of the loads on the minimum, which can be several percent of a
  small minimum load ([Accuracy](theory/rod-pump.md#accuracy)). To check a result,
  double the points per cycle: that halves the error. The scheme is second-order
  accurate where the solution is smooth; at the sharp corners that the valves put on the
  loads, the error falls in proportion to the time step. A valve opens or closes inside
  a time step, and the rod-fluid damping, which differs between the two states of the
  travelling valve, is that of each state for the time that it lasts: a result changes
  without a jump when an input moves a valve event to another time step.
- **Periodic cycle.** A run starts with the rod string at rest and, unless `cycles` is
  given, goes on until the cycle repeats: until it differs from the one before by less
  than 0.1 % (the surface loads relative to their range; the effective plunger stroke
  and the smallest valve spacing relative to the polished-rod stroke), and the cycles to
  come would add less than 0.1 % more if the differences went on shrinking as slowly as
  at their slowest in the last five cycles. Nearly half of the runs come to their cycle
  from both sides in turn, slowly in some pumps that tag, and a few go between two
  cycles for ever: the travelling valve opens for an instant in every other cycle while
  the plunger is all but held, and the rod-fluid damping follows the valve. The
  differences of such a run from one cycle to the next shrink slowly or not at all, so
  a run that is seen to take turns, each of the cycles that the rule looks back on
  being nearer to the cycle two before it than to the one before it, is also judged by
  its differences over two cycles: it stops when those meet the two conditions and its
  last cycle is within 0.1 % of the one before, and its result is then within 0.1 % of
  both cycles. Half of the wells tested take 6 cycles or fewer and
  nine in ten 12 or fewer. A pump with much free gas takes tens of cycles close to gas
  lock, or to the dead space at which its plunger starts to tag, and a run that is not
  periodic after 100 cycles ends with a `ConvergenceWarning` (5 of 4,000 random wells,
  four of them tagging or gas-locked; two of the five go between two cycles that are
  further apart than 0.1 %). The rule knows only the cycles of
  the run, and next to the dead space at which the plunger starts to tag that is not
  always enough. In some pumps with much free gas (12 of 257 random wells with a
  gas-oil ratio of 50 m³/m³ or more) the cycle that tags is another cycle, not the
  continuation of the one that does not. Just below that dead space such a run first
  comes close to the cycle of a pump that does not tag, changes by one to four parts in
  ten thousand in each of the next 50 to 300 cycles, and then goes over to the cycle
  that tags. A default run can stop on the way, with the status `"ok"` and no warning.
  In the well where this was studied (1,473 m, unanchored tubing, a 2¼ in plunger,
  0.26 MPa at the intake) it does so for dead spaces up to 0.05 % below the limit, a
  band of 0.04 mm: the run stops at cycle 8 with a peak polished-rod load of 57.9 kN,
  where the periodic cycle has 61.9 kN and a plunger that passes the standing valve by
  14 mm. From 0.07 % below the limit on, the default run reaches the periodic cycle.
  No rule that reads the last cycles closes the band: the nearer the dead space is to
  the limit, the longer the run stays near the first cycle, without bound. Stricter
  rules were measured; they cured a part of the cases at 2 to 26 % more cycles in
  random wells, and the rule was kept. Away from the band it holds: in 4,740 runs of
  395 such wells, with dead spaces 0.02 % to 20 % above the one at which 60 cycles first
  tag, none that stopped without a warning was more than five times the tolerance from
  its cycle after 500 cycles. For a pump that close to tagging, give `cycles`.
- **Discharge pressure.** When it is not given, the pump discharge pressure comes from a
  pressure traverse of the annulus between the tubing and the rods, one section for each
  section of the rod string. The velocities are those over the area of the annulus, and
  the correlation is evaluated with its hydraulic diameter (tubing inner diameter less
  rod diameter) in the place of the pipe diameter. Couplings, rod guides and the motion
  of the rods are left out. In the laminar flow of one phase the friction factor is that
  of a concentric annulus, up to 1.5 times that of a pipe of the hydraulic diameter; the
  rods are taken as centred, and where they lie against the tubing the friction is
  lower than that (see `PipeSection.inner_string_eccentricity` for a traverse of your
  own). For a very viscous oil, where friction is a large part of the pressure and the
  couplings and the motion of the rods count, pass a measured or separately computed
  `discharge_pressure`. The wall of the tubing has the roughness of commercial steel,
  0.0457 mm, as every pipe of rodlift (`COMMERCIAL_STEEL_ROUGHNESS`); for another wall,
  give `roughness` to `discharge_pressure`, or `SimulationOptions.tubing_roughness` to
  `simulate`.

## Inflow performance and nodal analysis

- **Empirical inflow relationships** (`rodlift.inflow`): constant productivity index,
  Vogel with Standing's flow efficiency, Fetkovich, Brown's composite curve and Wiggins'
  three-phase curves. They describe the present stage of depletion of a vertical well in
  boundary-dominated flow; transient flow, future performance, horizontal wells and gas
  wells are not covered. Standing's curves for a flow efficiency `FE` above 1 end at a
  flowing pressure of `1 − 1/FE` of the reservoir pressure, a third of it for a flow
  efficiency of 1.5: below it the rate is held at its maximum, and a fit to a well test
  taken there says so with a `CorrelationRangeWarning`. In nodal analysis such a curve
  can stay above the outflow curve up to its maximum rate: the well then produces that
  rate, and the operating point says so with `inflow_above_outflow`. Harrison's
  extension of the curves to those pressures is an unpublished work, which Lekia & Evans
  (1990) report to underpredict the rates; it is not implemented.
- **Nodal analysis** (`rodlift.nodal`) finds a single operating point: for a flowing
  well at the bottom of the tubing (no chokes, flowline or separator), for a rod-pumped
  well at the pump intake, with the pump at the perforations or a fixed pressure
  difference between them. A pumped-off well has the status `"pumped_off"`, with the
  rate that the reservoir supplies at the lowest intake pressure allowed and the
  simulation of the pump at the fillage at which it delivers that rate. The gas that
  fills the rest of the pump is taken at that pressure in any amount: there is no gas
  balance of the annulus, so the tubing can hold more gas than the well produces, and it
  is the lighter for it. That matters little at the intake pressure of a level that is
  at the pump and much at a lowest pressure of several megapascals: with 6 MPa for the
  well of [the command line](cli.md), the pump fills to 62 % and its discharge pressure
  is 9.7 MPa, against 11.6 MPa when it fills. The point has no fillage in four cases,
  and a warning says which:
    - the pump would deliver the supply only with the well flowing through it;
    - the delivery jumps past the supply as the fillage falls;
    - the simulator has no run of the pump at the fillages next below those at which it
      delivers more than the supply, as with a tubing correlation that has no value for
      so much gas. A fillage that the simulator refuses does not end the search, which
      goes on above it. What the simulator reported there is in the `diagnostics` of
      the point, and where the search ends next to such a fillage it is a warning of
      the point too, as the command line and the tools give it;
    - the reservoir supplies next to nothing there, within the tolerance, and the search
      ends at a fillage at which the pump delivers nothing: no fluid goes through its
      valves, or it takes in no more than the liquid that slips past its plunger. The
      pump delivers nothing at any such fillage, and none of them is that of the well.

    A reservoir that supplies very little can be of the first case with a tubing that is
    computed as gas with traces of liquid, as said of the pump above. In a well of 1,300
    m with 98 % of water, 4 MPa at the lowest and 1 MPa at the wellhead, whose pump
    delivers 40 m³/d when it fills, the pump fills to 0.40 % for a reservoir that
    supplies 0.12 m³/d, with 9.0 MPa above it; for one that supplies 0.10 m³/d the point
    has no fillage, the tubing being computed as gas over its whole length, with a
    discharge pressure of 1.1 MPa. More than one fillage can balance a reservoir, and
    one of them is returned: the delivery does not fall with the fillage everywhere. In
    8 of 400 random wells it rises somewhere as the fillage falls, between two
    neighbouring fillages of twelve. In one of them, a pump that is close to gas lock on
    a long string, it was 8 times that of the pump that fills at a fillage of 0.35,
    where the plunger travels 1.04 m in place of 0.70 m and comes within 0.03 m of the
    standing valve in place of 0.11 m; at a fillage of 0.3 that pump tags, and with the
    valve spacing that it lacks it would deliver 14 times what the pump that fills does.
    A result is `"ok"` only where the two sides actually agree; curves that do not meet,
    an outflow curve that cannot be computed up to the crossing and a well that would
    flow through the pump are reported by their own `status`, not simulated further. For
    a pump that tags where it would balance the reservoir, the point returned is that of
    the same pump with the valve spacing that it lacks, with the status `"pump_tagging"`
    and that spacing ([Results that did not succeed](#results-that-did-not-succeed)).

## Numerical behaviour

- Results are computed in double precision and checked against a separately maintained
  single-precision reference implementation; agreement is a few parts in 10⁵.
- Iterative solvers report non-convergence with `ConvergenceWarning`; traverses and
  rod-pump runs that stop early report it with a warning and a `status` field.
- What the fluid model or a correlation reports of one state of a traverse (a temperature
  outside its data, a flow outside its chart) it reports of most of them:
  `pressure_traverse` issues each such warning once, at the line that called it. A
  warning that has the number read at each state has the range of the numbers.
- Every warning of rodlift is issued at the line of your code that called the library,
  so Python's default filter shows it once for each such line. The library does not
  change the warning filters, which belong to the whole process: calculations in several
  threads keep their warnings apart.
- A search that runs a calculation many times (`operating_point`,
  `rod_pump_operating_point`) keeps what its points reported in the `diagnostics` of the
  result, each distinct category and message once, and a number that was read at many
  points as the range. `rod_pump_operating_point` also issues as warnings what concerns
  the point that it returns. `operating_point` issues none of it: read its `diagnostics`
  for a point with the status `"ok"` too. A maximum rate of the inflow far above what
  the pipe carries, such as one in m³/d, is one entry about the inflow.
- Inputs that look like the wrong units (for example °C instead of K) emit a
  `UnitsWarning`; non-physical inputs raise `InvalidInputError`, a subclass of
  `ValueError`. A traverse also reports a liquid rate that alone would flow at 100 m/s
  or more in the widest section of the pipe, such as one in m³/d, and says nothing of
  the units of the states that it tries on its way. Rod-pump simulations that need
  attention emit `SimulationWarning`, and so do the diagnosis of a surface card that
  is not one whole cycle or not in the order of time, and the reading of a pump card
  that needs attention (`read_pump_card`: a card without area, a fluid load that leaves
  no intake pressure, a valve that opens where the lower load line is read, loads far
  beyond a load line that were left out of the reading of the lines, a load that
  comes back after the point read as the opening of the valve, a card that the gas law
  cannot give, a gas whose z-factor is not found, a stroke that comes out longer in the
  barrel than the travel of the plunger). The functions of one correlation
  in `rodlift.pvt` check what they are given. A pressure outside 5 kPa to 1 GPa or a
  temperature outside 200 to 700 K is reported, as by the fluid model. A pressure, a
  temperature, an oil or gas gravity, a z-factor or a viscosity that is not positive is
  refused, and so are a negative solution GOR, an infinite value, shapes that do not go
  together and a `separator` that is not a `Separator`. NaN, a value that is not known,
  is taken and gives NaN. When the fluid model, a traverse or a
  rod-pump calculation evaluates them, the state is checked once, by the calculation.
- In the rod pump a value that is not known has no place. The state at the pump intake
  (`free_gas_fraction`, `surface_liquid_rate`, `pump_fluid`, `pump_intake_pressure`,
  `discharge_pressure`), a crank angle (of `gearbox_torque`, `permissible_load`,
  `max_moment_from_cbe` and the motions `PumpingUnit` and `SurfaceMotion`) and the
  other numbers of the torque functions raise `InvalidInputError` when they are NaN or
  infinite.
- **A number is a number.** Where a function takes numbers it takes an `int`, a
  `float`, a NumPy integer or float, or an array or a list of them. Text (even
  `"8e6"`), `None`, a boolean, a complex number and a masked array raise
  `InvalidInputError`, whose message names the argument. A missing value is NaN: pass a
  masked array as `values.filled(np.nan)`. A count (`segments`, `max_iterations`,
  `points_per_cycle`, `cycles`) is an integer, and `20.0` is refused.
- **One number is one number.** An argument or a field of type `float` (`api`,
  `wellhead_pressure`, `structural_unbalance`) takes one number, or an array of no
  dimension that holds one, such as `np.array(100.0)`. A list or an array with a
  dimension raises `InvalidInputError` there, even of one element. The number is read as
  a Python `float`, and the input classes keep it as one, so that a `np.float32` is
  computed in double precision. Where several numbers are kept, as in the columns of a
  `PVTTable`, they are kept as a tuple of floats.

## Working with results

- **A result prints in a few lines.** `repr` gives the numbers in full, an array by its
  length and its range, and a long tuple by its length.
- **The arrays of a result are read-only**, as the result itself is frozen: an assignment
  to one of them raises `ValueError`. Take a copy to change it:
  `pressure = result.pressure.copy()`.
- **`to_dict()`** gives every field as plain data, ready for `json.dumps`: lists for
  arrays, names for flow regimes, a dictionary for a result inside the result, and
  `None` for a number that is NaN or infinite, since JSON has neither. An input object
  inside the result is written as its own `to_dict()` writes it, so that its
  `from_dict` reads it again, and field by field if it has no description as data.
- **A traverse as two tables.** A `TraverseResult` has values at its nodes and values in
  the segments between them, one less. `result.nodes()` and `result.segments()` give each
  set as columns of one length, with the distances of the two ends of every segment;
  `pandas.DataFrame(result.nodes())` is a table. rodlift does not depend on pandas.
- **A rod-pump result knows what was simulated**: the crank angle and the time of every
  point of its cards, the pumping speed, the stroke length, the motion and the rod
  string. `torque_analysis`, `check_pumping_unit` and `rod_string_loading` read them
  from the result, and refuse a pumping unit, a speed or a rod string that is not the
  one of the result. `check_pumping_unit` refuses too a designation whose geometry
  letter (or a `geometry`) is not that of the unit the card was simulated with: `A`
  for a card of a Class I unit. A card of a measured motion carries no unit, and takes
  any letter.
- **Types that follow the values.** The package is typed, and a script that uses it
  passes `mypy --strict`: a function that takes a number or an array returns a `float`
  for numbers and an array for an array, for the type checker as at run time, and
  `fluid.properties(p, t)` is a `FluidProperties[float]` or a
  `FluidProperties[FloatArray]`, as `pseudo_critical_properties` and `gearbox_torque`
  return a `PseudoCritical` and a `TorqueComponents` of floats or of arrays. A type
  checker takes a value that it does not know to be a number for an array: annotate as
  `float` what is one. A class of your own that overrides `BlackOil.properties` needs
  the same two overloads, or a `# type: ignore[override]`. The protocol
  `InflowPerformance` is the exception: it has one signature, so that a curve of your
  own needs one, and a function that takes any curve gets a `FloatOrArray` from its
  `rate` and `pressure`. `FloatArray` and `FloatOrArray` are in `rodlift.typing`, for
  the annotations of your own code.
- **A well as one object.** `simulate` and `rod_pump_operating_point` take the rods, the
  tubing, the pump, the motion and the fluid one by one, or a `RodPumpSystem` that holds
  the five. The numerical choices (points of a cycle, number of cycles, damping factor,
  correlation and roughness of the tubing traverse) go in a `SimulationOptions`.
- **The water cut is said once.** `rod_pump_operating_point` refuses an inflow curve
  that has a water cut of its own (`CompositeIPR`) when it is not that of the fluid.
  `pressure_traverse` takes a liquid rate, with the water cut of the fluid, or `rates`
  of oil and water, whose water cut is then that of the stream.

## A well as data

Every input object reads and writes itself as plain data, with `from_dict` and
`to_dict`, and `rodlift.case` reads a whole well from a file of TOML or of JSON.
[A well as data](case.md) is the guide. What the format takes, and what it leaves out:

- **Inputs, and not what a calculation is asked.** A case has a fluid, a well, an inflow
  relationship, a rod pump and the numerical options of its simulation. The arguments
  of a function that are not fields of a class are not in it: the viscosity of the
  rod-fluid damping, the fit and the length of the plunger, the pressure below the
  pump. A measured card and a counterbalance are read and written on their own, and are
  not parts of a case.
- **The classes of rodlift.** An object of a class of your own (a polished-rod motion,
  an inflow relationship, a subclass of an input class) and a correlation that is given
  as a function have no description as data: `to_dict()` raises `TypeError`. A
  correlation that you registered is written by its name, and the program that reads
  the name has to register it before it calculates.
- **Finite numbers.** JSON has neither NaN nor infinity. The `to_dict()` of an input
  raises `ValueError` for one, where that of a result writes `None`, and the reader
  refuses one in every field. That includes the fields of a `SimulationOptions`, which
  Python code checks when a simulation uses them, and not when the object is built.
- **A count may be written as `6.0`.** JSON does not tell `6.0` from `6`, so the reader
  takes either for a field that is a whole number. In Python code `6.0` is refused
  there.
- **A whole number is one that 64 bits hold.** Python code can build a
  `SimulationOptions` with a larger one, which the simulation refuses. The reader refuses
  it, and `to_dict()` raises `ValueError` for an object that has one.
- **A closed list of units**, that of `rodlift.units`, and no expressions: `"2.441 in"`
  is read and `"2.441 inches"` is refused.
- **TOML and JSON are read, and JSON is written.** A case is written with `to_dict()`
  and `json.dumps`; there is no writer of TOML.
- **The schema says the form of the data.** What the classes check of the values, and
  of one field against another, is not in it: a case that is valid by the schema can be
  refused when it is read. A case that is read is valid by the schema.
- **The format has a version**, 1, which a case states. A field, a unit, a class or a
  class method that a later release adds does not change it.

## The command-line program

`pip install rodlift` installs the program `rodlift`, which gives calculations as
commands for a well written as a case file. [rodlift from the command line](cli.md) is
the guide, and the [reference of the program](api/cli.md) lists the commands. What the
program does, and what it leaves out:

- **The fluid, the flow and the rod pump of a well.** The fluid of a case at one state,
  the pressure traverse, the temperatures along the pipe, the inflow and the operating
  point of a flowing well, the operating point, the simulation, the design checks and
  the diagnosis of a rod pump, the motion of its pumping unit, the methods that are
  chosen by a name with their sources, the conversion of a quantity, and the check and
  the schema of a case file.
- **One well, one state, one rate and one method in a run.** `rodlift fluid` takes one
  pressure and one temperature, `rodlift traverse` one liquid rate and one correlation,
  and `rodlift convert` one number. A range of them, a second method or a second well is
  a loop in a shell, or an array or a loop in Python. No command reads many wells in one
  run. The pump, the rods and the speed of a rod pump are fields of its case, and so a
  study of designs is a case for each design.
- **The options of a command are the arguments of its tool.** A command takes the case
  and the choice of the methods, as the tool of the same calculation does. What that
  tool leaves to the functions of the library, the command leaves too (*Not every option
  of a function*, [below](#the-server-for-ai-assistants)). Some arguments of a tool are
  given otherwise: the counterbalance of `rodlift checks` by two options of crank
  counterweights or by four of an air cylinder, where the tool takes an object, and the
  ratings of a unit by its designation alone; the rods of `rodlift diagnose` and the
  pumping unit of `rodlift unit` are those of the case, and the measured card is a CSV
  file.
- **A profile, a curve, the cards and a cycle on request, in the result or in a CSV
  file.** The profile of a traverse has nodes of its march, chosen evenly by their
  order, and not a point at each depth that is asked for. The two curves of an operating
  point are at the 40 rates that its search scans. The cards of a rod pump and its
  gearbox torque have points of the cycle, chosen evenly by their order too, and the
  cycle of a unit is at crank angles spread evenly over a turn. An option takes from 2
  to 10,000 points, where a tool takes 100 at most. Where no number is given, a file has
  every node of the march or every point of the cycle; the cycle of a unit has no points
  of its own, and its file needs the number. A result without its part, as that of a
  pump whose fluid is outside the range of a correlation, writes no file, and a file of
  that name is left as it was. A CSV file has commas between its fields and a point as
  the decimal mark, on every computer: a spreadsheet program that expects another form
  must be told so when it opens the file. The file is written after the calculation, and
  so a name that cannot be written is refused only then.
- **A measured card in one form.** `rodlift diagnose` reads one cycle at points equally
  spaced in time, from 8 to 25,000 of them, where a tool takes 2,000: a CSV file whose
  first line names the columns `position` and `load`, each with its unit, or the columns
  `surface_position` and `surface_load` of the cards that `rodlift simulate` writes. The
  program does not read the files of a dynamometer in other forms, and does not cut one
  cycle out of a longer record.
- **A unit with every quantity of the command line.** A number alone is refused there,
  where a case file takes it as SI. The units are the closed list of `rodlift.units`.
- **SI or oilfield units for a result**, and the unit that is named for a kind of
  quantity. A unit cannot be named for one field alone.
- **The ranges of a method are listed for the pressure gradient alone.** Its
  correlations declare what they were developed for (`correlation_limits`). The methods
  of the other kinds are listed with their sources, and their ranges are in this page
  and in their warnings.
- **The words of a table and of `--help` may change in any release.** They are for a
  person. A program reads the JSON, whose keys are held with the commands, their
  arguments and the exit statuses ([Stability of the API](#stability-of-the-api)).
- **English.** The program writes its tables, its help and its errors in English, as
  the library writes its messages.

## The server for AI assistants

`pip install "rodlift[mcp]"`, or `pip install rodlift-mcp`, installs the command
`rodlift-mcp`, a server of the Model Context Protocol that gives calculations to an AI
assistant as tools. `rodlift mcp` of the command-line program starts the same server,
and each release has it as a bundle for Claude Desktop.
[rodlift from an AI assistant](mcp.md) is the guide, and the
[reference of the tools](api/mcp.md) lists them. What the server does, and what it leaves
out:

- **The fluid, the flow and the rod pump, and not every calculation.** The properties of
  a fluid at one state, the pressure traverse, the temperatures along a pipe, the inflow,
  the operating point of a flowing well, and the methods that are chosen by a name with
  their sources. Of the rod pump: its operating point, the simulation at an intake
  pressure that is known, the checks of the rods and of the unit, the pump card of a
  measured card, and the motion of a pumping unit. The pump intake pressure from a fluid
  level (`pump_intake_pressure`), the free gas at the intake, the slippage past a plunger
  by itself, the damping that a card gives (`estimate_damping`), the reading of a pump
  card (`read_pump_card`) and the loads that a gear reducer permits (`permissible_load`)
  have no tool: they are called from Python.
- **One state, one well and one rate for a call.** `fluid_properties` takes one pressure
  and one temperature, `pressure_traverse` one liquid rate, and `rod_pump_simulate` one
  intake pressure. A range of them is as many calls, or an array or a loop in Python.
- **Not every option of a function.** The tools of flow take the fluid, the well, the
  inflow, and the choice of the methods. The rates of the three phases in the place of a
  liquid rate, a measured temperature log, the rises of a pipeline over hills
  (`flanigan_rise`), the mechanistic flow pattern of each segment, the segments of a
  march, its tolerances and its limit of iterations, and the points and the tolerance of
  the search of an operating point are arguments of the functions of the library alone.
  So are, for the rod pump, the inertia of the beam in the gearbox torque
  (`beam_inertia`), the criterion of the optimum counterbalance, which is that of equal
  peaks, a tensile strength and a derating for each section of the rod string, the
  harmonics of the position, the Fourier terms and the resampling of a diagnosis, and the
  tolerance of the search of the operating point of a pump. The motion of a pumping unit
  has its position, its velocity and its torque factor, and not its acceleration
  (`PumpingUnit.acceleration`). A method is one of those that `methods` lists: a function
  of your own in the place of a correlation, and a correlation that a program registered,
  are not taken.
- **The checks of a design are of a simulated cycle.** `rod_pump_design_checks` simulates
  the pump at the intake pressure that it is given, and checks that cycle. The torque
  needs a pumping unit as the motion of the polished rod, and for an air-balanced unit
  its counterbalance. The rods of a measured card are not checked: `rod_pump_diagnose`
  gives the pump card, and `rod_string_loading` of a diagnosis is called from Python.
- **A profile and a curve on request, at 100 points at most.** The profile of a traverse
  has nodes of its march, chosen evenly by their order, and not a point at each depth
  that is asked for. The two curves of an operating point are at the 40 rates that its
  search scans. The cards of a simulation, the pump card of a diagnosis and the torque
  of a cycle are points of the cycle, chosen evenly by their order: the loads and the
  strokes of the answer are those of the whole cycle.
- **A pipe of 50 sections at most**, and a rod string of as many. A survey with more
  stations is joined into fewer sections, or the calculation is run from Python.
- **A measured card of 2,000 points at most**, and of 8 at least. A card with more is
  given with fewer points, equally spaced in time over the cycle, or diagnosed from
  Python.
- **A simulation of 100 cycles at most.** The options of a simulation ask for no more.
  Without them a simulation runs until its cycle repeats: for 100 cycles at most, or for
  the 15 s of the well that it simulates at least, which are more cycles from 400
  strokes/min. At such a speed a call is refused unless its options give the cycles.
- **A rod string that a stress wave travels within a cycle.** The library takes no other
  in a simulation or a diagnosis ([Sucker-rod pumping](#sucker-rod-pumping), *What a
  simulation and a diagnosis take*). A tool makes this refusal, and that of a pumping
  speed from 400 strokes/min, before it computes, and names the argument.
- **A warning once.** Some warnings of the library name a place, such as the step of a
  traverse that did not converge, or where a traverse of a search stopped, and there can
  be many of them. An answer has the first of the warnings that differ only in their
  numbers, where the library gives them all. The warnings of the operating point of a rod pump are those of the
  simulation at the point that is returned: what the simulations on the way said is
  left out, and so are the diagnostics of the search.
- **No limit on the time of a call.** An operating point is some sixty traverses: about a
  second for the well of *Getting started*. With numbers far from any well a traverse can
  take what the bound of the library on its own work allows, which is tens of seconds,
  and an operating point can be sixty of those: the slowest that was found, in a pipe of
  39 m of diameter, took 73 s on a laptop. The operating point of a rod pump is some ten
  simulations of its cycle, and 31 at most: less than a second for the pump of *Getting
  started*, and two minutes with the finest grid and the most cycles that the options of a
  simulation take, or six and a half with a rod string of 50 sections. The heaviest
  simulation that the bounds of a call leave, on that grid with a rod string of 50
  sections that a stress wave travels in one cycle, took two minutes, and a search can be
  31 of those. The server does not stop a calculation. A server whose assistant closes its
  input while a call is being computed ends when that calculation does; a signal ends it
  at once.
- **A unit with every quantity of a call.** A number alone is refused, and so is a text
  such as `"15 MPa"`, where a case file takes both. The units are the closed list of
  `rodlift.units`.
- **SI or oilfield units for an answer**, and the unit that is named for a kind of
  quantity. A unit cannot be named for one field alone.
- **Nothing is read, kept or fetched.** A call carries its fluid and its well: the
  server opens no file, remembers no earlier call and uses no network.
- **One token at most, and no users.** An assistant starts the server as a process on its
  own machine, or calls it over HTTP, which `--http` serves. Over HTTP it refuses a web
  page and a name that it was not given, and asks for a token that is the same for
  everybody. Who calls, how often, and the encryption of the connection are the work of
  a gateway before it ([Over HTTP](mcp.md#over-http)).
- **Four calls at a time**, by either way, while others wait for their turn. A request
  over HTTP has 1 MiB at most.
- **Tools alone.** The server has no prompts and no resources of the protocol.
- **A call of 10,000 values at most**, counted over its arguments, and an answer whose
  text a test holds below 25,000 bytes.
- **It does not choose the inputs.** A model reads them from a conversation, and can
  read them wrong. The answer repeats the inputs that were used, so that they can be
  checked.
- **The words that a model reads may change in any release**: the title and the
  description of a tool, those of its arguments, and the instructions of the server.
  The names of the tools, their arguments, the keys of an answer and the statuses are
  held ([Stability of the API](#stability-of-the-api)).
- **English.** The descriptions, the messages and the warnings are in English, as those
  of the library.

## Your own correlation and temperature profile

- **A pressure-gradient correlation of your own** is a function of a `FlowState` that
  returns a `GradientResult`, in SI units. Pass it as `method=` wherever a correlation
  is chosen by name, or give it a name with `rodlift.flow.register_correlation`, which
  also takes the pipe inclinations it was made for and the optional fields of the state
  that it reads. The package calls it for two-phase states only, checks what the state
  holds before the call and what the function returns after it, and marches, warns and
  reports with it as with one of its own. What it returns holds finite numbers, a
  friction that is not negative and a holdup from 0 to 1, as the package's own give;
  anything else is refused with the name of the correlation and of the field. A
  function has one name, which it brings when it is passed itself as `method=`: a
  second name, or a name for a function of the package, is refused, and a wrapper
  (`lambda state: f(state)`) registers it with other limits. The registry belongs to
  the running program.
- **A temperature profile of your own** is a function of the distance from the inlet of
  the pipe (m) that returns the temperature of the fluid there (K):
  `pressure_traverse(..., temperature_profile=f)` in place of the two temperatures. A
  measured log, interpolated, is one; a `TemperatureProfile` built by hand is another.
  A `TemperatureProfile` gives the temperature on the pipe only, from 0 to its length,
  at one distance or at an array of them; a distance off the pipe raises
  `InvalidInputError`.
- **The fluid is a `BlackOil`.** A fluid model of your own is not an extension point of
  1.0: a table of laboratory data goes in through `PVTTable`.

## Results that did not succeed

A calculation that ran and did not succeed returns its result, with a `status` that says
why. It does not raise: an exception is for an input that cannot describe a well
(`InvalidInputError`). Four results have a status: `TraverseResult`, `RodPumpResult`,
`NodalResult` and `RodPumpOperatingPoint`. Each of them has

- `status`, a name from the list below: `"ok"` for a calculation that succeeded;
- `ok`, which is true when the status is `"ok"`;
- `raise_for_status()`, which raises `StatusError` when it is not, for code that prefers
  an exception: `pressure_traverse(...).raise_for_status()`.

A result made by hand or with `dataclasses.replace` takes only a status of its type:
another raises `InvalidInputError`.

A value that has no meaning with a status is NaN, so that it cannot be taken for a
result. What the calculation did reach is under a name that says so:

| Result | Status | NaN | In its place |
|---|---|---|---|
| `TraverseResult` | `below_atmospheric`, `out_of_correlation_domain`, `critical_flow` | `end_pressure` | `last_pressure`, the pressure where the traverse stopped; the arrays hold the part of the pipe that was computed |
| `RodPumpResult` | `pump_tagging` | `pump_stroke`, `effective_pump_stroke`, `pump_displacement`, `liquid_rate` | `respaced_pump_stroke`, `respaced_effective_pump_stroke`, `respaced_liquid_rate`: those of the same pump with the valve spacing that it lacks |
| `NodalResult` | `inflow_above_outflow`, `outflow_undefined`, `discontinuous` | `rate`, `pressure` | `last_rate`, the rate at which the search ended (NaN for an outflow curve that has a value at no rate) |
| `RodPumpOperatingPoint` | `not_converged` | `rate`, `intake_pressure`, `bottomhole_pressure` | `last_intake_pressure`, the intake pressure at which the search ended |

The `fillage` and the `liquid_fraction` of the operating point of a pumped-off well are
NaN where no fillage was found at which the pump delivers what the reservoir supplies:
a warning says why, and names the fillage of the simulation that `pump` is: the last
one tried or, where the simulator refused the fillages below it, the lowest one at
which the pump delivers more than the supply. The status of such a well is
`pumped_off`, or `pump_tagging` if the pump that is returned tags.

With every other status the values have a meaning, which the documentation of the result
gives: a traverse that is `not_converged` reached the end of the pipe with its last
estimate, a pump that is `not_pumping` delivers a rate of zero, a well with `no_flow`
has a rate of zero at its reservoir pressure, and the operating point of a pump that
tags is that of the same pump with the valve spacing that it lacks. The curve of
`tubing_outflow` is NaN at a rate at which its traverse does not reach the bottom of the
well.

A `RodPumpResult` whose status is `"ok"` holds finite cards, strokes and rate. Where the
fluid model has no value at a pressure of the pump chamber, such as a z-factor that does
not converge, `simulate` raises `CorrelationDomainError` and names the pressure.

A name means the same in every result that has it:

| Status | Meaning |
|---|---|
| `ok` | The calculation succeeded |
| `below_atmospheric` | The pressure would fall below atmospheric before the end of the pipe |
| `out_of_correlation_domain` | The correlation or the fluid model cannot be evaluated at conditions that the calculation reaches |
| `critical_flow` | The flow is at or beyond critical (choked) flow |
| `not_converged` | An iteration ended without reaching its tolerance |
| `no_flow` | The well does not flow |
| `inflow_above_outflow` | The inflow curve lies above the outflow curve at the maximum rate of the inflow, which the well produces once it flows |
| `outflow_undefined` | The outflow curve ends while it is still below the inflow curve, or has a value at no rate |
| `discontinuous` | One curve jumps past the other, so that they do not meet |
| `pump_tagging` | The plunger reaches the standing valve: the pump lacks valve spacing |
| `not_pumping` | No fluid goes through the valves of the pump |
| `pumped_off` | The pump could lift more than the reservoir supplies at the lowest intake pressure allowed |
| `flowing` | The well flows through the pump, which the simulator does not model |

## Stability of the API

The public API is what the [API reference](api/units.md) shows: the names that a module
lists in its `__all__`. A name that is not there is private, also when it has no leading
underscore, and can change in any release. The command-line program is public as the
names are: its commands, their arguments, the keys of the JSON that they write and the
exit statuses, which the [reference of the program](api/cli.md) lists. A command or an
argument is renamed or removed as a function or an argument is. A key of the JSON that
is given another name is written under both names, with one number, until the major
version that removes the old one: no warning reaches the program that reads it, and the
changelog says it under *Deprecated*. The
[server for AI assistants](mcp.md) is public in the same way: the names of its tools,
their arguments, the keys of an answer and the statuses, which the
[reference of the tools](api/mcp.md) lists. The words that a model reads of a tool, its
title and its descriptions, are not held: they may change in any release.

From 1.0 on, rodlift follows semantic versioning: a breaking change comes only in a new
major version. A public function or argument is renamed or removed only there, and never
silently: the old name keeps working for at least one release and emits a
`DeprecationWarning` that names the replacement, and the change is listed under
*Deprecated* in the changelog. The warning says in which release the name was deprecated
and in which it will be removed, and it points at the line of your code that uses the
name. What was deprecated up to 0.5.0 was removed in 1.0, and
[Upgrading](upgrading.md#from-070-to-100) lists it with what replaces it; what 0.6.0 and
1.2.0 deprecated keeps working in every 1.x release and is removed in 2.0. Python shows
a `DeprecationWarning` only for code run as a script;
`python -W error::DeprecationWarning` turns each of them into an error, which finds them
all. Results may change in any release when a bug is fixed or an equation is corrected;
such changes are listed under *Fixed*.

## Supported versions

- **Python.** rodlift supports Python 3.11 to 3.15, and each is tested on Linux,
  Windows and macOS for every pull request. It follows the life cycle of Python
  ([status of Python versions](https://devguide.python.org/versions/)): a version is
  dropped in the first minor release of rodlift after it reaches its end of life, and a
  new one is added once NumPy supports it.
- **NumPy.** The oldest NumPy that is supported is the one that `pyproject.toml` names,
  today 1.26, and the test suite runs with it for every pull request, besides the
  newest. NumPy is the only dependency of the library.
- **The SDK of the Model Context Protocol** is needed by the
  [server for AI assistants](mcp.md) alone: the distribution `rodlift-mcp`, which the
  extra `mcp` installs, requires the package `mcp` in its version 2, from 2.3 on, and
  rodlift of its own version. The tests of the server run with 2.3.0 for every pull
  request.
- **Raising a minimum** is a change that a user has to know of: it is made in a minor
  release, never in a patch release, and listed under *Changed* in the changelog.
- **rodlift itself.** Fixes are made on the latest release. There are no maintenance
  branches for older ones: to get a fix, update.
- **Operating systems.** Linux, Windows and macOS, as GitHub's runners provide them.
  rodlift is pure Python, and nothing in it depends on the system.

## Use of results

rodlift is distributed under the Apache License 2.0, without warranty. Its results are
estimates from published correlations and simplified models; engineering decisions
should rest on field data and professional judgement.
