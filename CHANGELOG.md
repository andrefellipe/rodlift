# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- **Plots of the results** (#118): `rodlift.plot`, which comes with the extra `plot`
  (`pip install "rodlift[plot]"`, Matplotlib 3.8 or later). `cards` draws the surface
  card and the pump card of a simulation, or the pump card of a diagnosis, with the
  measured surface card where it is given; `rod_loading` the highest and the lowest stress
  along the rod string with the allowable stress of each section; `traverse` the pressure
  against the depth; `nodal` the inflow and the outflow curve with the operating point;
  and `torque` the net torque at the gearbox and its parts over the crank angle. Each
  takes what the library returned, draws on the Matplotlib `Axes` that it is given or on
  that of a new figure, and returns it. The axes are in SI units unless `units` names
  another unit by kind of quantity (`units={"length": "in", "force": "lbf"}`), the texts
  are in English unless `labels` replaces them, and no style is set. The library itself
  still requires NumPy alone: `import rodlift` does not import Matplotlib, and
  `import rodlift.plot` without it says how to install it. The figures of the guides are
  now drawn with these functions, and *Getting started* has one more, the stresses of
  the rods with their limits. In the English pages the angle of the torque figures is
  labelled "Crank angle, deg", the text of the package.
- **A pump that fills partly** (#110). `simulate` takes `fillage`: of the volume that the
  pump takes in, at the intake pressure, the part that is the fluid of the well, above 0
  and up to 1. The rest is gas at that pressure, of the gravity of the free gas of the
  fluid there. Where the fluid has no free gas at the intake, the gas has the gravity of
  the first gas that is free at a lower pressure, so that a run does not jump where the
  intake pressure passes that pressure (#523); for a fluid without gas it is the fluid's
  `gas_sg`. It is compressed with the fluid before the travelling valve opens, so
  the load stays on the rods late into the downstroke and leaves them at once: the
  fluid pound of a pumped-off well (Takacs 2015, Sec. 6.4.2.3.1). For the sample case of
  the handbook, a pump half full of liquid under a gas of gravity 0.6, the plunger is
  within 0.3 in of where its Eq. 6.44 has it in a stroke of 144 in, for intake pressures
  of 10 to 400 psi. The result has the `fillage` and the `liquid_fraction` of what the
  pump takes in. The gas goes up the tubing with the fluid, in the discharge pressure
  that `simulate` computes and in `discharge_pressure`, which takes `fillage` too. With
  water alone it does as well (#524), as in a gas well that is being dewatered, although
  the fluid model counts gas by the volume of oil. With a fillage of 1, the default, no
  number of a run changes.
- **A pump that fills very little says where its tubing is computed as gas** (#110).
  Where no more than 0.1 % of the volume that flows in the tubing above the pump is
  liquid, its traverse takes the flow as gas that carries its liquid, at any velocity
  of the gas, and the pressure rises there as in a column of gas. The gas of a small
  fillage brings a tubing to that rule: in a well of 1,500 m with 1.5 MPa at the intake
  and 1 MPa at the wellhead, the discharge pressure is 11.9 MPa at a fillage of 0.0014
  and 1.14 MPa at 0.0013. `simulate` and `discharge_pressure` report it with a
  `SimulationWarning` that gives the length computed so, the largest velocity of the
  gas there and the discharge pressure, which holds only if the gas does carry the
  liquid. A pump that fills is computed by the same rule where its fluid has that much
  gas of its own, as before, and has the same warning (#510, under *Changed*).
- **The fillage from the command line and for an AI assistant** (#110).
  `rodlift simulate` and `rodlift checks` take `--fillage`, as `0.6` or `"60 %"`, and
  the tools `rod_pump_simulate` and `rod_pump_design_checks` the argument `fillage`. The
  answers of `rodlift simulate` and `rodlift pump`, and of the tools `rod_pump_simulate`
  and `rod_pump_operating_point`, have `fillage` and `liquid_fraction`.
- **Reading a pump card** (#111). `read_pump_card` takes from a pump card, of `simulate`
  or of `diagnose`, what an analyst reads from one: the gross and the net stroke and the
  fillage, the two load lines and the fluid load, the intake pressure that the fluid load
  gives under the discharge pressure (Gibbs 2012, Eq. 4.18a) and, with the gravity of the
  gas and the temperature, the parts of the net stroke that gas and liquid take (his Eqs.
  4.19 and 4.20; with the distance between the valves, `min_valve_spacing`, for a chamber
  that holds its gas and its liquid as one mixture). With tubing that is not anchored the
  card is referred to the barrel first: the strokes and the fillage are those in the
  barrel, and the result has the travel of the plunger and the stretch of the tubing
  besides. The condition is a full pump, gas interference or a fluid pound, by limits that
  are arguments: by default a pump that is not full is read as pounding fluid where its
  intake pressure is 2 % of the discharge pressure or less. A flag tells friction that the
  card still holds. The function reports a fluid load that leaves no intake pressure, a
  card that the gas law cannot give, a gas whose z-factor is not found, a card without
  area (a gas lock, or a pump that delivers next to nothing), a valve that opens where the
  lower load line is read, a few loads far beyond a load line, as one sample of a load
  cell or the blow of a plunger that tags, which it leaves out of the reading of the
  lines (#522), a load that comes back after the point read as the opening of the
  valve, and a stroke that comes out longer in the barrel than the travel of the
  plunger. It refuses a card that gives work to the rods, as one that is travelled the
  wrong way does, or one diagnosed with more damping than the well has. *Scope* says what
  the reading does not tell: what the intake pressure of a diagnosed card is worth, what
  the limit of a fluid pound and the gas between the valves assume, and the cards of Table
  6.1 of Takacs (2015) that have no class. It is a function of Python: the command-line
  program and the server for AI assistants do not have it.
- **A laboratory table with the temperature of its sample** (#532). `PVTTable` takes
  `temperature`. Away from it the correlations of the fluid say how the oil differs from
  the table: `solution_gor` moves Rs, the bubble point and the rows above it along the
  pressure, and `oil_fvf` changes Bo with the temperature. At the temperature of the
  sample the fluid is the table, to the last bit, and a table made from the correlations
  is the correlations at every temperature. A table without a temperature is used as it
  is at every one, as before and with the same numbers, and `pressure_traverse` now
  reports it with a `RodliftWarning` where the temperature changes by more than 10 K
  along the pipe: an oil that cools shrinks and holds more gas. In a well of 2,200 m
  with 370 K at the bottom and 295 K at the wellhead, whose oil has a table made at
  370 K from the correlations, the bottomhole pressure is 7.40 MPa with the temperature,
  as with the correlations themselves, and 7.27 MPa without it. The field is in the case
  file and in the tools for AI assistants too, and the `methods` of an answer then name
  the correlation beside the table, as in `"pvt_table, standing"`. *Scope* has what this
  is worth against measurements.

### Changed

- **A water with a trace of oil says nothing of the oil** (#524). From a water cut of
  0.99999 `BlackOil` leaves out the warnings on the ranges of the oil's correlations, as
  it did at a water cut of 1. No number changes.
- **The pump of a pumped-off well is simulated as it fills** (#110). Where the pump
  could lift more than the reservoir supplies at the lowest intake pressure allowed,
  `rod_pump_operating_point` returned the simulation of the pump that fills, which
  delivers more than the well produces. It now finds, by bisection, the fillage at which
  the pump delivers what the reservoir supplies, and `pump` is the simulation of the
  pump filled so, with the loads and the cards of a pump that fills partly. The point
  has the `fillage` and the `liquid_fraction`; where the pump fills, they are 1 and the
  liquid fraction of the fluid. The rate and the pressures of the point are those of
  the reservoir at the lowest intake pressure, as before. The status is `"pumped_off"`,
  or `"pump_tagging"` if the pump that is returned tags, which is now judged on the pump
  as it fills: a point can be `"pump_tagging"` where it was `"pumped_off"`, and the
  other way. The warnings of the point are those of that simulation, so they can differ
  from those of the pump that fills, which `diagnostics` keeps with the others of the
  search. The gas that fills the rest of the pump is taken at the intake pressure in
  any amount, with no gas balance of the annulus, and it lightens the tubing. At a
  lowest intake pressure of several megapascals the pump can then deliver the supply
  only with the well flowing through it, which the simulator does not model: the point
  has no fillage (NaN), and a warning says why. So it is with a reservoir that supplies
  very little, whose tubing is computed as gas that carries its liquid: in a well with
  4 MPa at the lowest and 1 MPa at the wellhead, one that supplies 0.25 % of what the
  pump that fills delivers. The point has no fillage either where the delivery jumps
  past the supply; where the simulator has no run of the pump at the fillages next below
  those at which it delivers more than the supply, as with a tubing correlation that
  has no value for so much gas (a fillage that is refused does not end the search,
  which goes on above it, and what the simulator reported at it comes with the
  warnings of the point where the search ends next to it); and where the reservoir
  supplies next to nothing and the search ends at a fillage at which the pump delivers
  nothing, no fluid going through its valves or all that it takes in being the liquid
  that slips past its plunger. Each has its warning. In 1,412 pumped-off points of 353
  random wells, with supplies of 0.1 to 0.9 of what the pump that fills delivers, a
  fillage was found at 1,391. Of the others, 19 would flow, none of them with a lowest
  intake pressure below 3 MPa, and 2 had a jump. The status of 96 points changed. A
  point took one simulation, and it now takes 11 at the median, 14 or fewer in 95 % of
  the points and 31 at most. The warning of a pump that tags there names the fillage
  that was simulated, and that of a gas-locked pump that fills partly its gas.
- **`aziz_govier_fogarasi` warns in mist flow** (#526). The method is the default of
  `tubing_outflow`, of `discharge_pressure` and of the tubing of a rod-pump simulation.
  Its paper develops and tests it in single-phase, bubble and slug flow. In annular-mist
  flow it computes as Duns & Ros do, with no slip and the friction of the gas alone, but
  on a flow-pattern map of its own, which can have mist flow where most of the volume
  that flows is liquid. Of the 27 measured wells of Chierici et al., it has mist flow in
  seven, where its pressure drop is low by 16 % on average, and it is the closest of ten
  methods in the twenty others. It now gives a `CorrelationRangeWarning` in mist flow,
  with the no-slip liquid fraction of that flow; a traverse gives it once, with the
  lowest and the highest. No result changes. A well has mist flow on this map when it is
  fast, or when it has much gas and little pressure at the wellhead: the well of the
  example of `tubing_outflow` is warned from 260 m³/d (at 600 m³/d the method gives
  14.47 MPa at the bottom, where five others give 17.43 to 18.80 MPa), and a pumped well
  with 150 m³/m³ of gas and 0.3 MPa at the wellhead from 48 m³/d. `operating_point`
  keeps the warning in its `diagnostics`, and the curve of `tubing_outflow`, called on
  its own, says nothing, as before. Code that turns warnings into errors stops in such a
  well: name another method, or let this category pass. *Scope and limitations* has the
  comparison, under *Mist flow of Aziz, Govier & Fogarasi*. The map of the method has
  tests against the lines of its paper now, which hold twelve more constants of the
  module: 24 of its 42, in the table of *Verification*.
- **A pump that fills is told where its tubing is computed as gas** (#510). With a fluid
  that is nearly all gas, a gas-liquid ratio of about a thousand times the wellhead
  pressure in atmospheres, the tubing above a pump that fills comes to the rule of the
  traverse for gas with traces of liquid, and the discharge pressure falls from that of
  a tubing that holds liquid to that of a column of gas. So it was in 1.1.0, and the run
  did not say so: in a well of 1,500 m with 2 MPa at the intake and 0.3 MPa at the
  wellhead, whose pump takes in all the gas of its fluid, the discharge pressure is
  8.1 MPa at a gas-oil ratio of 2,800 m³/m³, 4.5 MPa at 3,000, with the upper 560 m of
  the tubing computed as gas, and 0.35 MPa from 3,500 on, with all of it. `simulate`
  and `discharge_pressure` now give such a run the `SimulationWarning` of a pump that
  fills very little: the length computed so, the largest velocity of the gas there
  (1.3 m/s in that well) and the discharge pressure, which holds only if the gas does
  carry the liquid. No number of a run changes. A run that had no warning in 1.1.0 can
  have this one, and so can the operating point that `rod_pump_operating_point` finds
  for such a well: a program that turns warnings into errors may meet it.

### Deprecated

- **`pump_stroke` of a diagnosis is `plunger_travel`** (#511). `diagnose` is not given the
  tubing, and the length that its result had as `pump_stroke` is the travel of the
  plunger relative to the ground, the range of `pump_position`. In the result of
  `simulate` the same name is the stroke in the barrel. With anchored tubing the two are
  one number. With tubing that is not anchored the travel is the longer, by the stretch
  of the tubing under the fluid load: 2.35 m against 2.26 m in a well of 1,300 m with
  2⅞ in tubing and a 1.75 in pump. The result of `diagnose` now has the travel as
  `plunger_travel`, the name that `read_pump_card` gives it, and
  `DiagnosticResult.pump_stroke` still returns it, with a `DeprecationWarning`, until
  2.0. `rodlift diagnose --json` and the tool `rod_pump_diagnose` write it under both
  keys until then, and the schema of the tool says which to read; the table of
  `rodlift diagnose` has the new name alone. `pump_stroke` of a simulation and of an
  operating point, in the library, in the commands and in the tools, is the stroke in
  the barrel as before.

### Fixed

- **`guzhov` warns in a line of wet gas, where its friction can be a hundredth of that of
  the gas alone** (#529). The friction of its stratified flow has the liquid fraction as
  a factor, and vanishes with the liquid. In a level line of 150 mm at 2 MPa with the gas
  at 3 m/s and 0.11 to 0.27 % of liquid it is 0.7 to 1.8 % of that of the gas alone, and
  a traverse of 10 km had a pressure drop of 0.6 kPa where others give 60 to 92 kPa, with
  the status `"ok"` and nothing said. The method now says so, with a
  `CorrelationRangeWarning` that gives the liquid fraction and that ratio. Brill & Beggs
  (1991, p. 4-35) write that it "should not be used for gas pipelines". No number of the
  method changes. *Scope and limitations* has an entry on it, and counts the steps of
  every method at its flow-pattern boundaries on one line more, that of a gas at 3 m/s.
- **The operating point of a rod pump takes the slippage method `"laminar"`** (#508).
  With the clearance and the length of a plunger, `rod_pump_operating_point` ended in an
  `InvalidInputError` at its first simulation for that method, and so did
  `rodlift pump --slippage-method laminar` and the tool `rod_pump_operating_point`: the
  search gave the method the pumping speed without the stroke of the plunger, and it
  takes the two together or neither. It is now given the stroke of the plunger in its
  barrel at each intake pressure tried. Its slippage therefore has the drag of the
  moving plunger besides the flow under the pressure across the plunger, as the
  equation of Rowlan, McCoy & Lea (2012) has. The three other methods are not changed.
- **A rod-pump run whose cycles differ in turn ends as periodic** (#216). The default
  run of some pumps that tag took its 100 cycles and ended with the
  `ConvergenceWarning` of a run that is not periodic, although each cycle was within
  0.1 % of the one before it. Its cycles went between two, 0.06 % of the range of the
  loads apart: the travelling valve opened for an instant in every other cycle, while
  the plunger was all but held at the top of the stroke, and the rod-fluid damping
  follows the valve. The stop rule read the differences from one cycle to the next,
  which did not shrink. It now reads the differences over two cycles as well, by the
  same two conditions, for a run that is seen to take turns, each of its last cycles
  being nearer to the cycle two before it than to the one before it, and whose last
  cycle is within 0.1 % of the one before. In 4,000 random wells, 6 runs are not
  periodic after 100 cycles where 9 were, 34 end sooner, by 1 to 86 cycles, and none
  later. No result of the others moves, and the peak and minimum loads of the 34 by at
  most 0.03 % of their range. The chamber of a pump that tags is not changed. The
  return of its bottom to the standing valve in one time step, which the issue named,
  is not the cause: with the bottom kept where the plunger left it, the well goes
  between the same two cycles.
- **The holdup of `dukler` does not step between two flows that hardly differ, and is not
  below the no-slip holdup** (#530, #298). The holdup chart of the method has curves for
  ten Reynolds numbers, up to 200,000, and one for an infinite one. rodlift read it in the
  Reynolds number itself, with the last curve at 10⁷. Read so, the chart gave more than
  one holdup for some flows of a light gas: with water and a gas of 1.2 kg/m³ at 8 m/s in
  a pipe of 100 mm, the holdup stepped from 0.0212 to 0.0162 and the friction by 18 %
  between two liquid rates that differ in the sixteenth digit, and a `ConvergenceWarning`
  came beside the step. Beyond 10⁷, as in a large line at high pressure, the holdup was
  below the no-slip one and could be 0.001. The chart is now read in the logarithm of the
  Reynolds number between its curves, and in the inverse from 200,000 to infinity. Each
  of its curves bears that out: read from its two neighbours it comes out 5 % off on
  average, where it was 20 %. **The results of `dukler` change for every flow between two
  curves.** In 6,000 random level flows the holdup is lower by 3.5 % at the median and by
  up to 33 % in 95 of 100, and the friction higher by 0.7 % at the median and by up to
  13 %. In the worked example of Brill & Beggs (1991), where the book reads 0.02, the
  holdup is 0.0209 and was 0.0232. `dukler` gives no `ConvergenceWarning` any more, nor a
  warning above a Reynolds number of 10⁷.
- **The warning of a pump that does not pump gives two travels, and names neither a
  cause nor a cure** (#509). With free gas in the fluid, the warning of a run with the
  status `"not_pumping"` named a gas lock and four cures: a smaller dead space, a longer
  stroke, a higher intake pressure and a gas separator. It did so also where the rods
  stretch under the fluid load by more than the polished rod travels: a pump that does
  not pump water either, and that neither a separator nor a hundredth of the dead space
  makes work. Without free gas it named the stretch of the tubing, also where the tubing
  is anchored. The warning now says what the run shows: `the pump does not pump: no
  fluid came in through its standing valve in the last cycle. The plunger travels
  0.0346 m in its barrel under a polished-rod stroke of 0.25 m, and the fluid between
  the valves (39.3 % free gas by volume at the intake), 0.498 m apart at their closest,
  takes 0.272 m of plunger travel to go from the discharge pressure to the intake
  pressure, where the standing valve opens`. A plunger with most of the stroke whose
  fluid takes more is a gas-locked pump; a plunger with little of the stroke has lost
  the rest to the stretch of the rods and of the tubing; and a pump can have something
  of each. The last cycle of a run of a few given `cycles` need not repeat: where its
  plunger travels more than its fluid takes and nothing comes in, or where fluid comes
  in and none leaves, the warning says that the cycle is not one that repeats, in place
  of `no fluid went through its valves`. The status, the result and the category of the
  warning (`SimulationWarning`) are as they were. A program that looked for the words
  `gas lock` or `went through its valves` in the message does not find them.
- **A pump that tags, and whose travelling valve closes a second time on the way down**
  (#493). The run of a pump that tags is that of the same pump with the standing valve
  lower by the distance that the plunger passes it, and `min_valve_spacing` and the
  `respaced_…` results are reported as that. It was not that run where the travelling
  valve closed again above the standing valve, the plunger being held for an instant
  on its way down: the valve closed there on the chamber between the two valves, which
  is shorter by the distance passed than the chamber of the pump with the valve lower.
  The chamber now keeps the bottom that the plunger left until the plunger is below the
  standing valve again. A valve that closes above the standing valve closes on that
  chamber if the plunger then goes on below the valve, which the simulator finds by
  marching a copy of the model ahead from the closing, once in a descent. Where the
  plunger turns there, as after a start-up that passed the valve, the pump is left its
  own chamber, as before. In 4,000 random wells 455 pumps tag, and the results of 124
  of them move: the loads of 65 by more than 0.1 % of their range, of 18 by more than
  1 % and of 3 by more than 10 % (41 % at most), `min_valve_spacing` of 16 by more than
  1 mm (53 mm at most), and `respaced_liquid_rate` of 9 by more than 0.1 % (2.6 % at
  most). No status changes, and the results of the 3,545 pumps that do not tag are the
  same to the last digit. With the standing valve lower by half the distance passed,
  the loads of 448 of the 453 pumps that still tag are within 10⁻⁴ of their range from
  those of the pump as it is spaced, where 363 were. One more of the 4,000 runs is
  periodic within 100 cycles: 5 are not, where 6 were. The copies are time steps more:
  none for a pump that never passes its standing valve, 6 % at the median of the 199
  default runs in which one is marched, 37 % at most, and 0.5 % of the time steps of
  the 4,000 runs together. *Scope* says what is left, under *Pumps that tag*: a valve
  that closes a second time below the standing valve, and pumps with free gas whose
  cycle that tags is another cycle than that of the pump with the valve lower.

- **`"astm_d341"`: a measured point of 1.83 cSt is returned without a `ConvergenceWarning`**
  (#490). The equation of ASTM D341 has six terms for thin oils, and each was left out
  above the viscosity at which it falls to 10⁻¹⁰: 8.23, 1.83, 0.76, 0.48, 0.31 and
  0.26 cSt. So the function `Z` of the equation had a step of that size at each of them. A
  measured point of exactly 1.83 cSt that was read at its own temperature fell inside a
  step, and so did one of 0.48 or of 0.26 cSt read a hair above its temperature: the
  dead-oil viscosity was right to 10⁻¹⁰ and came with the warning that the inversion did
  not converge. The equation now has every term at every viscosity, as the standard has
  it from 2 × 10⁷ down to 0.21 cSt. The viscosities of the method move a little: by less
  than 2 × 10⁻⁹ between the two measured points, and by up to 5 × 10⁻⁸ inside the range
  of the equation, where a line is followed far from two points that are close.

- **The functions of one correlation refuse every argument that is not possible**
  (#533). Those of `rodlift.pvt` checked the pressure, the temperature and the gravities,
  and nothing else. A negative solution GOR, a z-factor or a viscosity of zero or less
  and an infinite value gave a number without a meaning, NaN or a warning of NumPy;
  something else in the place of a `Separator` and arrays whose shapes do not go together
  gave an error of Python or of NumPy, or passed. Each is now an `InvalidInputError` that
  names the argument and comes before any warning on the units. So are shapes that do not
  go together in `BlackOil.properties`, and an infinite gravity in
  `rodlift.units.sg_to_api`. NaN, a value that is not known, is taken as before.
  `rodlift.pvt.oil.bubble_point_pressure` does not return less than standard pressure,
  0.1013 MPa, as the fluid model does not: for an oil of 30 °API without gas at 350 K it
  returned -0.18 MPa. No other result changes.
- **The pressure no longer thickens an oil with little or no gas without limit** (#531).
  Above the bubble point the default correlation of the oil viscosity, Vazquez & Beggs',
  is a power of pressure over bubble point, fitted to oils with gas. It multiplied the
  viscosity of any oil without gas by 1.8 at 10 MPa and by 3.9 at 20 MPa, and nothing
  said so: a 25 °API oil at 330 K went from 12.4 mPa·s at atmospheric pressure to
  48.4 mPa·s at 20 MPa. `BlackOil` now does not take the viscosity of an oil above the
  one that it has without its gas at the same pressure, by the exponential law of Kouzel
  (1965), which gives that oil 18.0 mPa·s. Two heavy oils without gas, given the
  viscosity measured at atmospheric pressure, have the 36 measured up to 10 MPa within
  2.4 % on average, where it was 24 %. **The viscosity of an oil with little or no gas
  is lower**, and with it the friction of its flow: in random oils without gas of 12 to
  45 °API, at 1 to 50 MPa, by 23 % at the median and by 92 % at most. With `"beal"` one
  in six of those oils moves, by 5 % at the median. An oil with 50 m³/m³ of gas or more
  has the viscosity that it had, up to 50 MPa. The function
  `oil.undersaturated_oil_viscosity` is the correlation alone, as before, and now gives
  a `CorrelationRangeWarning` for Vazquez & Beggs' above a bubble point below 126 psig
  (0.97 MPa), the lowest pressure of their data.
- **`hasan_kabir` asks whether a flow is bubbly before it takes it for annular flow**
  (#528). The method has annular flow where the gas is faster than a velocity that the
  fluids alone give (Hasan & Kabir 1988, Eq. 13), 1.5 m/s under a gas of 50 kg/m³, and
  that criterion was asked first. So, at the pressure of a well, a flow that is mostly
  liquid was computed as a gas core, with the friction of the core and without the
  weight of the film. The Appendix of the paper lists its criteria without an order; the
  two of bubbly flow are now asked first. A well of 3,000 m of 62 mm tubing with
  600 m³/d of a 38 °API oil, 250 m³/m³ of gas and 8 MPa at the wellhead has 30.1 MPa at
  the bottom, where it had 37.0 MPa and eight of the nine other methods for wells have
  26.9 to 29.7 MPa. Of 200,000 random flows, 2,587 that were annular are now bubbly, and
  the 197,413 others have the result that they had, to the last digit. Annular flow that
  is left with much liquid now says so: a `CorrelationRangeWarning` gives the thickness
  of the film where it is more than 0.05 of the diameter (a holdup above 0.2), the paper
  having the film of this flow at less than that. The gradient is then far from that of
  the other methods, on either side: 15.8 kPa/m in one flow where nine others have 3.0
  to 6.2 kPa/m, and 2.4 kPa/m in another where they have 3.7 to 4.9 kPa/m. A second
  warning says, in a rising pipe, that the holdup of annular flow is below the no-slip
  holdup. In the measured wells of the study the method is 6.1 % high on average in the
  12 wells of Chierici et al. with 150 m³/d of oil or more, where it was 13.9 % high.
  *Scope* has the numbers, under *Annular flow of Hasan & Kabir*.
- **`mukherjee_brill` has no value where its holdup equation gives a pipe full of liquid**
  (#527). The exponent of that equation rises with the square of the liquid viscosity
  number `N_L`, and from an `N_L` of 0.397 in a vertical pipe (0.15 to 0.40, by the
  inclination and the flow pattern) the equation gives a pipe full of liquid, or more
  than full, whatever the gas rate. The method returned a holdup of 1 there. It now raises
  `CorrelationDomainError`, as it did in stratified flow alone, and a traverse stops
  there with the status `"out_of_correlation_domain"`. For an oil of 900 kg/m³ with a
  surface tension of 30 mN/m, 0.397 is 89 mPa·s. Below that, a liquid with a larger
  `N_L` than the lube oil of the paper's tests at 60 °F, 0.117 (26 mPa·s for that oil),
  now gets a `CorrelationRangeWarning` with the `N_L` of the flow: the method gives
  more liquid than the others as `N_L` grows. With 5 % of liquid up a tubing of 62 mm,
  that oil at 87 mPa·s has a holdup of 0.95 and 8.5 kPa/m, where the highest of the
  nine other methods for wells has 3.2 kPa/m. No other result of the method changes.
  In the measured wells of the study, the method now has no value in six of the 27
  wells of Chierici et al., with oils of 8 to 13 °API, where it had none in one, and in
  one of the 44 of Aziz et al.: take another method for such an oil. *Scope* has the
  numbers, under *A viscous liquid in Mukherjee & Brill*. The lower limit of the
  holdup, the no-slip holdup in uphill and level flow, is that of the program of the
  method, which Brill & Beggs (1991) print: `rodlift methods` and the tool `methods` of
  the server for AI assistants list that book among the sources of the method.
- **`operating_point` returns whatever its `tolerance`, and with rates among the smallest
  numbers** (#534). Two numbers that double precision tells apart are 1.1 × 10⁻¹⁶ to
  2.2 × 10⁻¹⁶ of their size from each other, and the interval of a bisection cannot close
  to less. With a `tolerance` below that the search did not return. Between the two
  numbers it returned for some rates and not for others, and below them only where it
  had nothing to bisect. A `tolerance` below 2.2 × 10⁻¹⁶ (`sys.float_info.epsilon`) is
  now refused with an `InvalidInputError`. Nor did the search return where the curves
  cross among the smallest numbers, which are a fixed distance apart: at a rate below
  about 2.5 × 10⁻³¹⁸ m³/s with the default tolerance, and 2.5 × 10⁻³²⁴ m³/s divided by
  the tolerance with another. The bisection now ends there at two rates next to each
  other: a `ConvergenceWarning` among the `diagnostics` of the result names them, and
  the status is `"ok"` where the curves agree at both as the tolerance asks, and
  `"discontinuous"` where they do not. Whatever the tolerance, the outflow curve is
  computed at the rates of the scan and at no more than 75 others. No search that
  returned with a tolerance from 2.2 × 10⁻¹⁶ up has another result: 30,000 searches of
  curves in closed form, with the rates at which each computes its outflow curve, and
  300 with the tubing curves of the 25 correlations, are the same to the last digit.
  Neither the command line nor the server takes a tolerance: this is the Python API.
- **`rodlift methods` lists every place where a method is chosen** (#550), and so does
  the tool of the server. Three were left out: the two methods of the liquid that
  `rodlift.traverse.flow_state` takes, and that of
  `rodlift.flow.oil_water.in_situ_water_holdup`. The paper of Dukler, Wicks & Cleveland
  had two keys in the lists of references, and has one.

### Documentation

- **petrokit in the tables of *Why rodlift*** (#517). It is newer than the searches
  behind the tables. It has fluid properties, traverses with two pressure-gradient
  correlations and nodal analysis, with gas lift and more that rodlift does not have, and
  no rod pump.
- **The changelog page of the site has no heading "85)." in the middle of 0.6.0**
  (#557). The first sentence of its section *Deprecated* wrapped at the number of an
  issue, and the site takes a line that begins with `#` for a heading. The build now
  finds such a line.
- **The guide *Designing a rod-pumped well* takes the liquid of the annulus as oil**
  (#553), as it usually is in steady pumping. It had the density of a mixture with
  water, 950 kg/m³, with which the fluid level of its last section gives 459 psi at the
  pump. With the oil of its own fluid, 835 kg/m³, the same level gives 410 psi. In the
  same guide, 43 % of what the largest pump takes in is free gas, as its example
  computes, and not 45 % (#556).
- **The table of wells keeps what the search of an operating point reports** (#549).
  `operating_point` issues none of it as a warning: it is in the `diagnostics` of its
  result, also where the returned point itself is outside the range of a method, and the
  code of *A table of wells* and of *rodlift on Databricks* dropped it. Their column
  `warnings` has those texts now, and a fifth well, with the volume of a year in the
  place of a rate per day, shows one. *Getting started*, the theory of nodal analysis
  and *Scope and limitations* say where to read them.
- **The page *Verification status* marks the methods that have no reference data**
  (#555), with † in its tables. It said that every method is also checked against the
  reference implementation, which is so for the fluid properties, the flow correlations,
  the pressure traverses and the rod-pump simulator. The inflow relationships, nodal
  analysis, the torque, the design checks, the diagnosis and the reading of a card, the
  plunger slippage, the intake pressure from a fluid level and five smaller methods are
  checked against their publications alone.
- **The guide *Simulating a rod pump* has sections on a pumping unit by its dimensions,
  on the gearbox torque and its counterbalance, and on the pump card from a measured
  card** (#558). They were inside a note on the motion of the polished rod. The torque
  of its example was 135 % of the rating of the gearbox, with a counterbalance that is
  too light, and the page did not say so. It gives now the peak with that counterbalance
  and with the optimum one, 80 % of the rating, and the check of the pumping unit with
  each. Its moment for two equal peaks left out the structural unbalance that the torque
  had, and did not make them equal.
- **A new home page, and the menu in groups** (#559). The home page described the
  library of 0.3.0. It has now the install line, a rod pump simulated in one call with
  its two cards, what the package has today, with the command line and the server for AI
  assistants, and the way in for an engineer with a well, for a researcher and for a
  contributor. The menu, one list of 22 entries before, is in the groups *Guides*,
  *Command line and assistants*, *Theory and scope*, *API reference* and *Project*. The
  pages on case files and on tables of wells have titles that say so. The README names
  what the library has once, by its features.
- **A search leads to the documentation of the newest release** (#561). Every page of
  every version named itself as its canonical address, so a search could end on the page
  of an old release, or of the one that is not released. Each names the page under
  `latest` now, and the pages of the versions published so far are corrected too. The
  sitemap had a wrong address for the other language of every page; it is at the root of
  the site, with a `robots.txt`. Every page has a description of its own, and a link to
  it shows its title, its description and a picture.

### Internal

- **The development tools are those of January 2027** (#666): coverage 7.18.1, hypothesis
  6.179.0, mkdocs-material 9.8.3, mypy 2.5.0 and ruff 0.17.8. The numbers and the messages
  of the library are not changed. The new mypy reported 33 errors, sixteen of them for one
  wrong annotation: the function that finds the segments of a chart returns integers, and
  was annotated as one that returns floats. The pre-commit hooks run the same ruff.

- **The comparisons with the reference data notice a result that ends early** (#535). The
  library is not changed. The comparison of the pressure traverses compared the nodes
  that a traverse had with as many of the reference, and so it passed a traverse that had
  stopped after its first node: with every traverse cut to its first node, 197 of the 198
  cases passed. A traverse that the reference took to the end of the pipe now has to say
  `ok` and to have every node, and one that the reference stopped has to have the nodes
  of the reference at least. A new file of tests, `tests/test_reference_comparisons.py`,
  gives each of the five comparisons (fluid properties, flow correlations, flow patterns,
  traverses, rod pump) the results of rodlift with one thing wrong: a result that ends
  early, or a number that is off by twice the tolerance of its comparison. The comparison
  has to fail for each, and to pass with the same number off by half the tolerance. The
  file also says that every number which the reference has of a fluid property is
  compared in some test.

- **A run of tests that ends badly is no longer taken for a test that noticed a change**
  (#504). The library is not changed. `tests/mutation.py` runs sessions of pytest side by
  side, which shared a folder for temporary files. When two cleaned it up at the same
  moment, one could end with an error though its tests passed (pytest-dev/pytest#15435),
  and the constant that it was run for counted as noticed. Each copy of the project has a
  folder of its own now. A session that ends with an error and names no test is run once
  more, and if it ends so again the tool stops with what pytest printed. The mutation
  record has no constant that was counted in this way.

- **The workflow *Mutation* can try every change within its limit** (#512). The library
  is not changed. A run on request, which changes every constant of the fluid properties
  and of the flow correlations whatever the record says, could not end within the 150
  minutes of a job, and the record was written from runs on one computer. Each of its
  four jobs began with a run of every test, to see what runs each line. That run is now
  made once, in a job of its own, and the other jobs read what it found. The number of
  those jobs follows the time that the tests of the constants take, and a run on request
  can be asked for one file. The record has the number of constants of each file, so
  that one that no run has tried yet is not taken for one that is held.
  `tests/mutation.py` has the options for it (`--write-first-run`, `--first-run` and
  `--parts-of`), starts with the constants whose tests take longest and prints how long
  each of its stages took. What a first run found is refused when the project, Python, a
  package or the system is not the one that it was made from.

- **The weekly run of the CI draws new examples** (#487). The library is not changed.
  Where Hypothesis finds the variables of a CI server it loads settings of its own, with
  fixed examples and no limit of time for one, and the profiles of `tests/conftest.py`
  took them. So the weekly run, which gives every property test fifty times its
  examples, drew the same ones each week, where the guide said that it met the cases
  that a pull request seldom draws, and the 200 ms of an example were asked for on a
  contributor's machine alone. Every profile is now written out, and a test reads them
  with the variables of a CI and without them. A pull request and the build of a release
  keep fixed examples and no limit of time, so that a pull request fails for what it
  changes. The weekly run has a profile of its own, with new examples at every run, and
  a failure there prints the line that replays it. The command that gives a new
  property test fifty times its examples names that profile:
  `HYPOTHESIS_PROFILE=weekly HYPOTHESIS_EXAMPLES_FACTOR=50 uv run pytest tests/…`.

- **The record of what the tests hold is written again, and a stored output is not a
  test in it** (#492). The library is not changed. For every constant of the fluid
  properties and of the flow correlations, *Verification* says what notices the constant
  10 % and 1 % off: a test, the reference data alone, or nothing. A test that compares
  what the library gives with a stored copy of what it gave counted as a test there: the
  examples of a page of the guide, a recorded conversation, a snapshot of the public
  interface. Such a test fails with every constant that its output passes through,
  whether the value is the published one or not, so the record followed the pages. Five
  of the six constants that the weekly run of 19 December named had been held by the
  examples of two pages of the guide, and were not after the pages changed. These tests
  now count with the reference data. A test that counts the work of a calculation
  against a budget is not run on a change any more: a count is not a look at a number,
  and one such test held a point of a chart on macOS and not on Linux. The table is that
  of runs of the tool made on 25 and 26 December 2026, which tried every change: of
  3,178 constants a test holds 1,127, the reference data alone hold 1,420, and 631 can
  be changed at one of the two sizes with no test failing. The run made for 0.7.0, which
  counted a stored output as a test, had 785 of 3,165 held. The equations of the method
  of Orkiszewski that Brill & Mukherjee (1999) print have tests of their own now: the
  boundaries of bubble, slug and mist flow, the slip velocity of bubble flow, the
  friction of slug flow and the bounds of its liquid distribution coefficient.
  *Releases* in `CONTRIBUTING.md` has a step that reads the runs that the schedule
  started: the run of 19 December had no issue for six days.

- **The two tests that compare times hold on a busy machine** (#491). The library is not
  changed. The tests that a text with a long run of white space is refused in proportion
  to its length (#432, #461) timed the longer text five times and then the shorter one
  five times, and one of them failed once on a busy machine. They now time the two in
  turn, with the limit eight times away from both answers, and measure again before they
  fail. With the expressions as they were before the two fixes, they fail every time.

- **The build of the documentation finds a list item that begins in the middle of a
  line** (#515). The library is not changed. The entry of #491 began in the last line of
  the one before it, and the page *Changelog* showed the two as one, with a dash between
  them. The build compares the items that are written with those that come out, and a
  new item in the middle of a line counts in neither. It now warns of one that begins in
  bold.

- **The CI runs the tests in several processes, and measures the coverage in one job**
  (#536). The library is not changed. The jobs that run the whole suite were at their
  limits again. That of macOS, which runs it with five versions of Python in turn, took
  70 to 89 of its 90 minutes, and was cancelled at the limit in four runs of 31 December
  and 1 January. Every such job now runs the suite in as many processes as its runner
  has processors, with pytest-xdist, which the dependency group `test` names. The tests
  of a file stay in one process, in their order. The coverage is measured in the job
  that sends it to Codecov, of Linux with Python 3.12, and no longer in the nine other
  jobs of `test`. What it measures in several processes is what it measured in one, to
  the line and the branch. One job of the weekly workflow runs the suite in one process,
  as every job did: a test that depends on what a test of another file left behind fails
  there every week, or never. No system and no version of Python left the matrix.
  `uv run pytest` is one process as before, and takes the options of the jobs,
  `-n logical --dist loadfile`, when the whole suite is wanted sooner.
- **The numbers in the text of the guides are those of their examples** (#556): a
  comment of the page names the number and the expression that gives it, and the tests
  compare the two. They compare the numbers and the formulas of each Portuguese page
  with those of its English page too, and the values that a comment of an example states
  (`"ok"`, `True`).
- **The template of a pull request and the forms of an issue follow the guide** (#560).
  The library is not changed. The checklist of a pull request names the five checks, the
  snapshots of the interface, the Portuguese pages and the comparison with other
  packages, and the template has a section for the AI tools that were used. The form of
  a bug asks whether it was seen in Python, in the command or in a tool of the server,
  and a new issue offers Discussions for a question. *Contributing* says that an
  impossible input raises `InvalidInputError`, which is what the library raises. Tests
  hold the template and the forms.

## [1.1.0] - 2026-12-24

rodlift from a file, from a terminal and from an AI assistant. A well can be written as
data: a *case*, a file of TOML or of JSON in which a number comes with the name of its
unit (#380, #381). The command `rodlift` computes a case, with no Python to write
(#382, #383, #384). `rodlift-mcp` is a server of the Model Context Protocol, with which
an AI assistant calls the same calculations as tools (#184, #185, #186). The assistant
starts it, or it is served over HTTP (#187), and it comes as a bundle for Claude Desktop
(#385) and in the official registry of MCP servers. For one well, a command and a tool
write the same JSON: the version, the status, the inputs, the methods, the result with
the unit of each quantity, and the warnings. A skill tells a coding agent that has a
shell how to use the library and the command (#386). The documentation gains a page on
a table of wells, with pandas and with Apache Spark, and one on Databricks (#190).
rodlift is on conda-forge (#108). The library alone still needs NumPy and nothing else.

A server takes the calls of others, so the work of one call has a bound. A rod pump, a
traverse or a number far from any well ends in a refusal or in a status, where it took
minutes or gigabytes, or failed in the arithmetic of Python (#435, #448, #428, #429).
Whether a model uses the tools well is measured with questions whose answers are known:
with the tools, a model passed 45 of 45 conversations, and the same model without them
24 of 39 (#188).

**Upgrading from 1.0.0.** No public name is removed or renamed. The numbers of
`diagnose` move in their last digits, with both of its methods: finite differences carry
the load down the string (#437), and the Fourier method takes its products in real
arithmetic (#436). Four more changes can reach a program that ran with 1.0.0:

- **Results.** `RodPumpResult.to_dict()["motion"]` has one key more, `"type"` (#381). A
  traverse that cannot meet its tolerance stops trying sooner, and the numbers of such a
  result, whose status is `"not_converged"`, can differ (#428). A fluid with an empty
  `viscosity_reference` is the fluid without one, where every method of the dead-oil
  viscosity that uses no measured point ended in an `IndexError` (#420).
- **Errors.** `InvalidInputError` for a rod string that a stress wave takes longer than
  one pumping cycle to travel, and from `simulate` for a pumping speed of 400 strokes/min
  or more when `cycles` is not given (#435); for a length or a diameter of a pipe, and
  for a number of a rod pump, of its motion or of a surface card, below 1e-30 or above
  1e30 (#429); for an inflow relationship whose maximum rate is zero or infinite (#429);
  for a damping with which the numbers of `diagnose` at the pump are not finite, where
  it gave NaN (#429); and for a whole number beyond a float, where Python raised a
  `ValueError` or an `OverflowError` (#423). `CorrelationDomainError` where a correlation
  has no value at a state and the arithmetic of Python failed (#429), and from
  `simulate` for an intake pressure at which the fluid model has no value (#433).
- **Warnings.** `diagnose` gives a `UnitsWarning` or a `SimulationWarning` for a surface
  card that is probably a mistake (#434). A correlation that is outside its chart says so
  once for a traverse, with the range of what was read, where it said so at each step
  (#427). A traverse that stops trying to meet its tolerance says so with a
  `ConvergenceWarning` (#428).
- **Time and memory.** A diagnosis takes the memory of its card and not of its whole
  grid, with the same results to the last bit (#448). A long text is refused as a
  quantity or as the designation of a pumping unit in a time in proportion to its
  length (#461, #432).

### Added

- **A value with the name of its unit, to SI and back** (#380). `units.to_si(150.0,
  "psig", kind="pressure")` and `units.from_si` convert a value that comes with the name
  of its unit, from a file or from a table, and `units.parse_quantity("1500 bbl/d")`
  reads the two from one text. The names are a closed list, `units.UNITS_BY_KIND`, of 86
  units in 26 kinds of quantity, with the definitions of NIST SP 811. A unit of another
  kind than the one expected is refused, a gauge pressure (`psig`, `barg`, `kPag`,
  `kgf/cm2g`) is a unit of its own, and `degC` and `degF` need the kind, since a
  temperature has an offset and a difference of temperatures has none. The converters
  that the module had give the same numbers, to the last bit.
- **A well as data: the inputs from plain data and back, with a schema** (#381).
  `rodlift.case.load("well.toml")` reads a *case* from a file of TOML or of JSON: one
  well with its fluid, its pipe and its temperatures, its inflow relationship, its rod
  pump and the numerical options of the simulation, each of them optional. `loads` reads
  a text and `Case.from_dict` a dictionary. The keys are the fields of the classes. A
  number is in the SI unit of its field, or a value with the name of its unit, as
  `"2.441 in"` or `{"value": 2.441, "unit": "in"}`, in a unit of the kind of quantity
  that the field declares. `type` names the class where one of several can stand, or
  the class method that builds the object, as `Pipe.vertical_well` and
  `CompositeIPR.from_test`. The classes build and check what is read, so that a case
  gives the numbers that the same well gives in Python, and a refusal starts with the
  place in the data, as in `rod_pump.rods.sections[1].diameter: ...`, and is short
  whatever the data hold. A key that is not a field is refused, with the name that it
  may have meant. Every input object has `to_dict()` and `from_dict()`, and what the one
  writes the other reads as an equal object. `rodlift.case.schema()` gives the format as
  a JSON Schema, for an editor or for another program, and a case states the version of
  the format, `format_version = 1`. The module also has `Well`, the pipe of a well with
  its temperatures and its wellhead pressure, and `SurfaceCard`, a measured card. The new
  page *A well as data* of the documentation is the guide, and *Scope and limitations*
  says what the format leaves out.
- **A command-line program, `rodlift`** (#382). `pip install rodlift` installs the
  command `rodlift`, and `python -m rodlift` runs the same program: calculations for a
  well written as a case file, with no Python to write around them. A result is a short
  table, or with `--json` one JSON object on one line: the version of rodlift, the
  status, the inputs, the methods, the result with the unit of each quantity, and the
  warnings. `--units` writes a result in SI or in oilfield units, or in the unit that is
  named for a kind of quantity, as in `--units field,viscosity=cP`. The first commands
  are `rodlift fluid well.toml --pressure "15 MPa" --temperature "70 degC"`, the
  properties of the fluid of a case at one state; `rodlift methods`, the methods that
  are chosen by a name, with their sources and, for the correlations of the pressure
  gradient, what each one was developed for; `rodlift convert "2500 psi" --to MPa`;
  `rodlift case check`, whether a file is a valid case, with the place of what is wrong;
  and `rodlift case schema`, the JSON Schema of the format. A case can also come as JSON
  on the standard input. The exit status is 0 for a result that is ok, 1 for a result
  with another status, 2 for an input that is refused, with one line that says why, and
  3 where the result could not be written or rodlift has a defect. The commands, their
  arguments, the keys of the JSON and the exit statuses follow the rules of the public
  API. The new page *rodlift from the command line* of the documentation is the guide,
  the page *Command-line program* of the API reference lists the commands, and *Scope
  and limitations* says what the program leaves out.
- **A server for AI assistants, `rodlift-mcp`** (#184). `pip install "rodlift[mcp]"`
  installs the command `rodlift-mcp`, a server of the Model Context Protocol: a chat
  application or a coding agent starts it, and its model calls calculations of rodlift
  as tools. The model fills in the arguments, rodlift computes, and the answer is the
  JSON of the command-line program: the version, the status, the inputs, the methods,
  the result with the unit of each quantity, and the warnings. The first tools are
  `fluid_properties`, the properties of a black-oil fluid at one pressure and
  temperature, and `methods`, the methods that are chosen by a name, with their sources.
  Every quantity of a call carries the name of its unit, as
  `{"value": 2175, "unit": "psi"}`, and a number alone is refused: the model does no
  arithmetic with units, and no unit is taken for granted. A calculation without a
  result is an answer whose `status` says why, and arguments that are refused are an
  error of the tool with the message of the library. A tool reads no file, uses no
  network and keeps nothing between two calls. The server speaks on its standard input
  and output, and needs the SDK of the protocol (`mcp`, from 2.3 on), which the extra
  installs: the library alone still needs NumPy and nothing else. The names of the
  tools, their arguments, the keys of an answer and the statuses follow the rules of the
  public API, and the words of a description may change in any release.
  `rodlift.mcp.server()` builds the same server for a program that runs it in another
  way. The new page *rodlift from an AI assistant* of the documentation is the guide,
  the page *Server for AI assistants* of the API reference lists the tools, and *Scope
  and limitations* says what the server leaves out.
- **Tools for the flow of a well in the server for AI assistants** (#185). `rodlift-mcp`
  has four more tools. `pressure_traverse` gives the pressure at the other end of a well
  or of a flowline from the pressure at one end and the liquid rate, with the estimate of
  its error. `temperature_profile` gives the temperature of the fluid along the pipe and
  that of its surroundings. `inflow` gives the rate that a reservoir delivers at a
  flowing bottomhole pressure, the pressure for a rate and the maximum rate, for each
  inflow relationship. `operating_point` gives the rate and the bottomhole pressure at
  which a well flows, where its inflow meets the outflow of its tubing. A well is
  described once for all of them, as a case describes it: the parts `fluid`, `well` and
  `inflow`, every quantity with the name of its unit. A traverse that stopped before the
  end of the pipe, and a search that found no operating point, are answers whose
  `status` says so and whose result has where they stopped. The profile of a traverse,
  the temperatures along the pipe, the inflow curve and the two curves of an operating
  point come on request, at 100 points at most, and the pipe of one call has 50 sections
  at most. A warning that a traverse repeats at each of its steps, or a search at each
  of its rates, is in the answer once. *rodlift from an AI assistant* shows a well in a
  call, and *Scope and limitations* says what the tools leave out.
- **Tools for the rod pump in the server for AI assistants** (#186). `rodlift-mcp` has
  five more tools. `rod_pump_operating_point` gives the rate that a rod pump produces
  from a well and its pump intake pressure, where the delivery of the pump meets the
  inflow of the reservoir, with the pumping cycle at that point: the polished-rod loads,
  the stroke of the plunger and the part of it that takes in fluid. `rod_pump_simulate`
  gives the cycle at an intake pressure that is known. `rod_pump_design_checks` says
  whether the rods, the gear reducer and the structure of the pumping unit carry a
  simulated cycle: the stresses of each section of the rod string on the modified
  Goodman diagram, the gearbox torque with a counterbalance that is given or with the
  one that makes its two peaks equal, and the unit against the ratings of its API
  Spec 11E designation. `rod_pump_diagnose` gives the pump card of a measured surface
  card. `pumping_unit_kinematics` gives the stroke of a pumping unit from its
  dimensions, and its position, its velocity and its torque factor over one turn of the
  crank. The pump is one more part of the well of a call, `rod_pump`, as a case
  describes it, with `options` for the numerical choices of its simulation. A pump that
  is pumped off, one that tags, one that pumps nothing and a well that flows through its
  pump are answers whose `status` says so. The cards and the torque over the cycle come
  on request, at 100 points at most. The rod string of one call has 50 sections at most
  and a measured card 2,000 points. A simulation runs 100 cycles at most, and a rod
  string is one that a stress wave travels within a cycle of the pump: a pumping speed or
  a length far from any well is refused, as the library refuses it (#435). *rodlift from
  an AI assistant* shows a rod-pumped well in a call, and *Scope and limitations* says
  what the tools leave out.
- **Commands for the flow of a well in the command-line program** (#383). `rodlift` has
  four more commands, for a well written as a case file.
  `rodlift traverse well.toml --liquid-rate "50 m3/d" --pressure "0.5 MPa" --start outlet`
  gives the pressure at the other end of a well or of a flowline, with the estimate of
  its error; `rodlift temperature`, the temperature of the fluid along the pipe and that
  of its surroundings; `rodlift inflow well.toml --pressure "12 MPa"`, the rate that the
  reservoir delivers at a flowing bottomhole pressure, or with `--rate` the pressure for
  a rate, and the maximum rate; and `rodlift nodal well.toml`, the rate and the
  bottomhole pressure at which the well flows. `--method` and the other options that name
  a method have the defaults of the functions of the library, and a command computes with
  one method: a second one is a second run. A traverse that stopped before the end of
  the pipe, and a well that does not flow, are results whose `status` says so, with the
  exit status 1. A profile or a curve comes on request: `--profile-points`,
  `--curve-points` and `--curves` put it in the result, and `--profile-csv`,
  `--curve-csv` and `--curves-csv` write it to a CSV file, with the unit of each column
  in its first line and every digit of each number. A command has the arguments of the
  tool of the same calculation of the server for AI assistants, and for one well the two
  write the same JSON. *rodlift from the command line* shows the well of *Getting
  started* through the commands, and *Scope and limitations* says what they leave out.
- **Commands for the rod pump in the command-line program** (#384). `rodlift` has five
  more commands, for a rod-pumped well written as a case file.
  `rodlift pump well.toml --damping-viscosity "5 mPa.s"` gives the rate that the pump
  produces from the well and its pump intake pressure, with the pumping cycle at that
  point; `rodlift simulate`, the cycle at an intake pressure that is given;
  `rodlift checks`, whether the rods, the gear reducer and the structure of the pumping
  unit carry that cycle, with `--unit-rating C-228D-213-86` for the ratings of the unit
  and options for crank counterweights or an air cylinder;
  `rodlift diagnose well.toml card.csv`, the pump card of a surface card measured at a
  speed and a discharge pressure that are given; and `rodlift unit`, the stroke and the
  motion of the pumping unit of the case. A pump that is pumped off, one that tags, one that pumps nothing and
  a well that flows through its pump are results whose `status` says so, with the exit
  status 1. The cards, the torque over the cycle and the cycle of the unit come on
  request, in the result or in a CSV file (`--card-csv`, `--torque-csv`, `--cycle-csv`),
  and a file has every point of the cycle where no number is given. The measured card
  is a CSV file too, whose first line names the columns `position` and `load` with their
  units, of 8 to 25,000 points, where a tool takes 2,000. A command has the arguments of
  the tool of the same calculation, but for the counterbalance, the rods, the card and
  the pumping unit, which come from options, from the case and from a file, and for one
  well the two write the same JSON. *rodlift from the command line* shows the rod-pumped
  well of *Getting started* through the commands, and *Scope and limitations* says what
  they leave out.
- **The server for AI assistants by its own name, from the program and as a bundle**
  (#385). `pip install rodlift-mcp` installs the server, and `uvx rodlift-mcp` runs it
  without installing it first: `rodlift-mcp` is a distribution of the same version as
  rodlift, with the command and the SDK of the Model Context Protocol and no code of its
  own, and the extra `rodlift[mcp]` installs it. `pip install rodlift` installs neither.
  `rodlift mcp` starts the same server from the command-line program, and says how to
  install the SDK where it is not installed. Each release has the server as a bundle
  for Claude Desktop, `rodlift-X.Y.Z.mcpb`, with which the application installs
  `rodlift-mcp` of that version with uv; the format calls its servers of this type
  experimental. *rodlift from an AI assistant* says how to install the bundle.
- **The server for AI assistants over HTTP** (#187). `rodlift-mcp --http` serves the same
  tools at an address, with the transport *Streamable HTTP* of the protocol, for a client
  that calls a server instead of starting it, and for a team behind a gateway. It listens
  at this machine alone, asks for a token, which it makes for the run or takes from the
  environment variable `RODLIFT_MCP_TOKEN`, and refuses a web page and a name of the
  server that it was not given: `--host`, `--port`, `--allow-host`, `--allow-origin` and
  `--no-token` say otherwise. Behind a gateway that calls it by a name of its own,
  `--allow-host '*'` takes any name (#473). `rodlift.mcp.application()` is the same
  server as an ASGI application, for a service that somebody else runs. The guide has a
  section for it, and a new page, *Two conversations with an assistant*, shows what an
  assistant asked of the tools and what it replied. A release now publishes the server in
  the official registry of MCP servers, as `io.github.andrefellipe/rodlift`.
- **rodlift on conda-forge** (#108). `conda install -c conda-forge rodlift` installs the
  library in a conda environment, from version 1.0.0 on. The server for AI
  assistants comes from PyPI.
- **`diagnose` reports a surface card that is probably a mistake** (#434). A
  `UnitsWarning` for a pressure outside 5 kPa to 1 GPa, for a mean load below half of
  the weight of the rods in the fluid, as with loads in kN or lbf, and for a stroke that
  takes more than the acceleration of gravity, as with most positions in inches; a
  `SimulationWarning` for a polished rod that does not move, or that takes power out of
  the well, as with the points in the reverse order of time. `estimate_damping`,
  `rodlift diagnose` and the tool `rod_pump_diagnose` give them too. No number of a
  result has changed.
- **An answer repeats an input as it was given** (#425). The `inputs` of an answer of the
  command line and of the server have, for a quantity that is written in the unit in which
  it was given, the number that was given: 158 °F was written as 158.00000000000006, by its
  conversion to SI and back. No number of a result has changed.
- **The inflow relationships among the methods** (#430). `rodlift methods
  inflow_relationship`, and the tool `methods` of the server, list `LinearIPR`,
  `VogelIPR`, `FetkovichIPR`, `WigginsIPR` and `CompositeIPR` with what each is for and
  its sources. The answers of `rodlift inflow`, `rodlift nodal` and `rodlift pump` name
  the one of the well under `methods`, with the correlations.
- **A skill for coding agents** (#386). The folder `skills/rodlift` tells an agent that has
  a shell how to use the library and the command `rodlift`: which one answers which
  question, the units, the status and the warnings of a result, the name of the method, and
  what rodlift does not do. It is in the open format of agent skills, and each release has
  it as `rodlift-skill-X.Y.Z.zip`. The new page *rodlift from a coding agent* of the
  documentation says how to install it.

### Changed

- **A rod-pump result writes the class of its motion** (#381). An input object inside a
  result is written by its own `to_dict()`, so that its `from_dict` reads it again.
  `RodPumpResult.to_dict()["motion"]` has one key more for it, `"type"`, which is
  `"PumpingUnit"` or `"SurfaceMotion"`. Its other keys, and those of the rod string,
  are the same with the same values.
- **A rod pump far from any well is refused, where it took minutes or gigabytes** (#435).
  `simulate` and `diagnose`, and with them `rod_pump_operating_point` and
  `estimate_damping`, refuse with an `InvalidInputError` a rod string that a stress wave
  takes longer than one pumping cycle to travel: more than 38 km of steel rods at 8
  strokes/min, or 1,500 m of them at more than 205 strokes/min. `simulate` also refuses a
  pumping speed of 400 strokes/min or more when `cycles` is not given: the 15 s of the
  well that such a run covers at least are then more than the 100 cycles that it runs at
  most. No rod pump comes near these limits; a number in another unit can. Nothing
  bounded the work of such a call: a simulation at 100,000 strokes/min took twelve
  minutes, and a diagnosis with a rod string of 10⁹ km was stopped at 1.5 GB of memory,
  after less than a second. The results of every other well are the same.
- **A diagnosis takes the memory of its card, and not of its whole grid** (#448).
  `diagnose` and `estimate_damping` kept the displacement and the load of every node at
  every point of the cycle. A card of 25,000 points took from 0.6 GB, with the rod string
  of *Getting started*, to 2.3 GB, with 3,000 m of rods at 12 strokes/min. They now keep
  those of a node until the next ones are computed, and the same cards take 6 MB. The
  results are the same to the last bit, and finite differences take about half the time.
- **A traverse that cannot meet its tolerance says so sooner** (#428). A march that has
  kept 20 steps, at the smallest step, with an error estimate above the one that
  `error_tolerance` allows marches the rest of the pipe in equal segments, as it does at
  its bound of evaluations, and says it with a `ConvergenceWarning`. Its status was
  `"not_converged"` already. With numbers far from any well it went on for tens of
  thousands of steps: a traverse at a liquid velocity of 383 km/s took 37 s and takes 5 s,
  and an operating point that took forty minutes takes 6 s. The numbers of such a result
  can differ from those of 1.0.0. Every other traverse is the same.
- **A number far from any well ends in a refusal or in a status** (#429), where the
  arithmetic of Python failed with an `OverflowError`, a `ZeroDivisionError` or a
  `ValueError` that is not a `RodliftError`. A correlation of the package that has no
  value at a state raises `CorrelationDomainError`, and a traverse stops there with status
  `"out_of_correlation_domain"`, as at a rate of 1e160 m³/d. The map of flow patterns
  raises it too, as for a gas that is not lighter than the liquid. The lengths and the
  diameters of a pipe, and the numbers of a rod pump, of its motion and of a surface card,
  are refused below 1e-30 or above 1e30, by name. An inflow relationship whose maximum
  rate is zero or infinite is refused when it is built, and a `CompositeIPR` with a bubble
  point below the rounding of the reservoir pressure is its straight line. A `WigginsIPR`
  and a `CompositeIPR` have the same curve at rates of any size, where the square or a
  multiple of a rate was no number that a float holds (from 1e154 m³/s). `diagnose`
  refuses a damping with which the numbers at the pump are not finite, where it gave NaN,
  and its Fourier method takes a rod section of any length.
- **The server for AI assistants runs four calls at a time** (#187), and others wait for
  their turn, where forty could run. Python runs one of them at a time, and the heaviest
  simulations hold each other up: eight at once, on the finest grid, took seven times as
  long as one after another.
- **A traverse and a search say each thing once** (#427). A correlation that is outside
  its chart said so at each step, with the number of the step: a traverse with `eaton`
  gave 185 warnings, and gives 3. `eaton`, `lockhart_martinelli`, `poettmann_carpenter`,
  `baxendell_thomas` and `fancher_brown` now give the range of what was read, and say
  whether it is below or above the chart. Where the maximum rate of an inflow is far above
  what the tubing carries, as when it was given in m³/d, `operating_point` says so once in
  its `diagnostics`, about the inflow, and not at each of its rates.

### Fixed

- **A fluid with an empty `viscosity_reference`** (#420) is the fluid without one. An empty
  tuple or list, which is what a file of data holds where no viscosity was measured, ended
  in an `IndexError` with every dead-oil viscosity method that uses no measured point, the
  default among them. `"astm_d341"` and `"singh"`, which need one, refuse it as before.
- **A whole number beyond a float is refused by its name, whatever its digits** (#423). The
  refusal of a number of over 4300 digits ended in a `ValueError` of Python, which does not
  write one, and an argument that takes arrays, those of the converters of `rodlift.units`
  among them, gave an `OverflowError` for a number above 1.8 × 10³⁰⁸. Each is now an
  `InvalidInputError` with the name of the argument, and "an integer of about 5000 digits"
  in the place of the digits. A count of a calculation, such as `cycles` or `segments`, is
  one that 64 bits hold, and a larger one is refused. A refusal writes any long value in a
  few words: a text or an array of more than 60 characters comes without its middle.
- **A long text is refused at once as the designation of a pumping unit** (#432).
  `parse_unit_designation` divided a run of spaces after the geometry letter in every way
  before it refused the text, which took 7.6 s for 40,000 of them on a laptop, and wrote
  the whole text into its message. It now takes a time in proportion to the length, and
  shows the two ends of a long text with its length. Every designation is read as before.
- **A long text is refused at once as a quantity** (#461). `units.parse_quantity` tried a
  run of spaces inside the unit from each of its places before it refused the text, which
  took 3.1 s for 40,000 of them on a laptop. It now takes a time in proportion to the
  length. Every quantity is read as before.
- **`simulate` names the intake where the fluid has no value there** (#433). Without a
  discharge pressure, an intake pressure at which the fluid model has no value (900 MPa for
  a gassy oil) was refused with `liquid_rate must be finite, got nan`, an argument that
  `simulate` does not have. It is now the `CorrelationDomainError` that the pump chamber
  gives for such a pressure, with the pressure and the temperature of the intake.
- **A very short rod section does not change the pump card of the finite differences**
  (#437). `diagnose(..., method="finite_difference")` took the load in a section from its
  stretch, the difference of two displacements that agree in most of their digits when the
  section is short: a first section of 1e-12 m moved the pump stroke by 1.3 %, and one of
  1e-14 m by 7 %. The load is now carried down the string. The results of an ordinary
  string change in the last digits only.
- **A second run of a Fourier diagnosis gives the same numbers with NumPy 1.26** (#436).
  That NumPy rounds the product of two complex arrays by where it lies in memory, so two
  runs of `diagnose(..., method="fourier")` could differ in a last bit. The products are
  now taken in real arithmetic, and the numbers of the method change in their last digits.

### Documentation

- **A table of wells** (#190). A new page puts a calculation on a table with a well in each
  row: a function converts the units of its columns, computes each row, and keeps the
  error and the warnings of a row in columns of their own, so that a wrong row does not
  stop the others. It runs with pandas, and on Apache Spark with `mapInPandas`. rodlift
  needs neither.
- **rodlift on Databricks** (#190). A new page has what was run there, with the versions and
  the date: the table of wells on serverless compute, a calculation as a Python function of
  Unity Catalog with rodlift as its dependency, for a row and for a batch of rows, and the
  server for AI assistants as an app.
- **How long the list of tools of the server is** (#431). The page *rodlift from an AI
  assistant* says what the list costs a conversation: 700 tokens where the assistant looks
  a tool up when it needs it, as Claude Code does by itself, and 84,000 where it gives its
  model every tool from the start, of which 48,000 are the tools of the rod pump. The
  tools are not changed.
- **What the allowance of a diagnosed card is** (#438). `rod_string_loading` judges the
  compression of a card of `diagnose` with an allowance of 3 % of its fluid load, for the
  error of the diagnosis. Its docstring and *Scope and limitations* read as if that error
  were 2.4 % at most. It is so in random wells, on the default grid too, and a search for
  the largest found 7.7 %, where the fluid load is a small part of the loads of the rods:
  a flag on the bottom section can then come from the error alone. The check is not
  changed.
- **The paper, revised by its author** (#453). The library is not changed. The paper for
  the Journal of Open Source Software spells *license*, its summary and its research
  impact statement are shorter, and its AI usage disclosure names the uses of the
  assistant as drafting part of the code and the tests, comparing the code with the
  publications, and drafting the study of measured wells.
- **The DOI of the well study, in the paper and on the page *Validation*** (#441). The
  library is not changed. The study was released as 0.1.0 on 18 December 2026 and
  archived on Zenodo. The paper cites that release by its DOI, and the section
  *Measured wells* says that the numbers it quotes are those of that release, with its
  DOI.
- **The *Verification* page names the damping of the comparison with API RP 11L**
  (#405). The library is not changed. Examples 4.5 and 4.6 of Takacs (2015), which the
  handbook solves by API RP 11L, give no damping, and the tests of the rod pump take a
  damping factor of 0.1. The page said that rodlift's minimum polished-rod load is
  11–13 % lower because the wave equation gives a wider load range. The difference
  follows the factor that is assumed: the minimum load is 3 to 6 % lower with 0.05, 11 %
  lower with 0.1, and 17 to 26 % lower with 0.2. The page now says so, with a table of
  five results at the three factors, and a test computes the table again.
- **The paper shows the rod pump against a published example** (#403). The library is
  not changed. The paper for the Journal of Open Source Software gains a figure, the
  surface and pump cards of Example 4.12 of Takacs (2015) as rodlift computes them, with
  the two loads that the handbook gives, and says what rodlift gives for that example and
  for the two that the handbook solves by API RP 11L, where the result follows the
  damping factor that has to be assumed. `paper/figure.py` draws the figure from the code
  of the *Validation* page, and `tests/test_paper.py` computes the numbers again and
  compares the figure. The results of the study of measured wells take less of the
  paper. Its references gain the methods of Orkiszewski (1967) and of Duns & Ros (1963),
  which its table names, and the repository and the two articles of PU; those of fluids
  and of the handbook gain their DOIs.
- **The OpenSSF Best Practices badge, at the passing level** (#401). The library is not
  changed. The 67 criteria of this level ask what a project documents, how it keeps its
  versions and its changes, how it takes a report of a bug or of a vulnerability, how it
  builds and tests, and how it analyses and delivers its code. The answers of rodlift are
  public on [the page of its badge](https://www.bestpractices.dev/projects/18224), to
  which the new badge of the README links.
- **A count of points above those computed gives every point, and the texts say so** (#449).
  The nodes of a traverse and the points of a cycle or of a card are picked from those of
  the calculation: with `--card-points 5000`, a cycle of 1,500 points gives 1,500. The
  descriptions of five tools of the server, the help of five commands and the guides now
  say it. What a count gives has not changed.
- **A publication has one text wherever the API reference cites it** (#416). API Spec 11E,
  Brill & Mukherjee (1999) and Takacs (2015) had three, five and four, which differed in
  the publisher or in the section cited. The section is now in the sentence that cites
  it, and a test compares the references of every docstring.

### Internal

- **A job of a release that uploads can run a second time** (#484). The library is not
  changed. The release of 1.1.0 is the first that uploads two projects to PyPI and that
  adds files to its page on GitHub. A job that failed with a part of its files uploaded
  would fail again at the first of them, and a release cannot be made a second time.
  From its second attempt on, the upload to PyPI leaves the files that PyPI has. The
  bundle and the skill are added to the release where they are missing, and a file that
  is there is never replaced: at an empty file that an upload left when it did not end,
  the job stops and says so. The entry of the registry takes the SHA-256 of the bundle
  from the file of the release.
- **Questions with known answers for a model that has the tools** (#188). The library is
  not changed. The tests of the server show that a tool gives what the library computes,
  and not that a model picks the right tool, gives it the quantities of the user in their
  units and says the number that came back, with its warnings. `tests/assistant.py` puts
  15 questions, whose answers a test holds to the library, three times each to a model
  that has the tools and to the same model without them. It is run by hand, because a run
  costs money, and `tests/assistant_record.json` keeps the scores of a run with its date,
  its client and its model. On 23 December 2026, with `claude-opus-5-6` in Claude Code
  2.1.357: 45 of 45 conversations with the tools, and 24 of 39 without them. The skill for
  coding agents is measured with the same questions (#386): 44 of 45 with it, and 35 of
  45 with a shell alone.
- **A property test of the schema of a case holds for every unit** (#451). The library is
  not changed. A measured viscosity of the dead oil is dynamic or kinematic, as a flag of
  the fluid says, and the schema of the point takes the units of both; the reader takes
  those of the flag. The test expected the schema to refuse the unit of the other
  viscosity, and failed when Hypothesis drew one. A test of its own now holds what each
  of the two takes.
- **A property test of the warning of Minami & Brill's holdup holds for every flow** (#439).
  The library is not changed. The warning is given below a gas velocity number of 1.85,
  which the library computes with the published coefficient in field units, 1.938, and the
  test in SI units: the two are 0.015 % apart, and a flow that Hypothesis drew between them
  failed the test. The test now allows for the coefficient, and a new one holds the limit
  from both sides.
- **The jobs that run the whole suite have time limits with room** (#419). The library
  is not changed. In `ci.yml`, `lowest-deps` and `build` had 15 minutes, and `test` and
  `test-macos` 45; the build of a release had 20, and the weekly run with fifty times
  the examples 120. The suite has grown since these were set, and the same job has taken
  almost twice as long on one runner as on another: `lowest-deps` was cancelled at its
  limit as pytest wrote that its tests had passed, and `test-macos`, which runs the suite
  with five versions of Python, ended four seconds before its own. In every workflow, a
  job that runs the whole suite now has 45 minutes, and 90 where it runs it on Windows or
  more than once; the weekly run with fifty times the examples has 240. A test holds the
  rule for a job that is added later, and *Contributing* says what a job that was
  cancelled at its limit means. The workflow *Retry runner failures* leaves such a job
  alone, and the run with it: it had a runner, and may have hung. It had run one again,
  with a job of macOS that had had no runner.
- **Five more jobs run with what their steps install** (#410). The library is not
  changed. As the test jobs before #406, they installed one or two dependency groups,
  and then every development tool at their first `uv run`. `lint` in `ci.yml`, `docs`
  in `ci.yml` and `deploy` in `docs.yml` now keep the groups that they name, so the CI
  shows that these are enough to check the code and to build the site. The tests of a
  release and the weekly tests with fifty times the examples install every development
  tool in one step, as the test jobs do: what they run is not changed. A test holds every
  `uv run` of every workflow to what its job installs.
- **The dependency group of the documentation names ruff, which formats the signatures
  of the API pages** (#409). The library and the published pages are not changed.
  mkdocstrings wraps a signature that does not fit its line with ruff, and leaves it on
  one line where ruff is not installed, with a message that does not fail
  `mkdocs build --strict`. ruff was in the group `lint` alone, and the workflows built
  the pages with it because a `uv run` installs every development tool before it runs.
  With the group `docs` alone, 58 of the 145 pages came out in another form, with
  signatures of up to 824 characters on one line. The group now names ruff, and the
  build warns where ruff is missing, which fails the strict build.
- **The test jobs on Linux and Windows say what they install** (#406). The library is
  not changed. Their first step installed the dependency group of the tests alone, and
  their second, a `uv run` without `--no-sync`, installed every development tool before
  it ran pytest. The tests that read the documentation with its tools ran in these jobs
  for that reason alone, and nothing would have failed had they stopped running. The
  jobs now install every development tool in one step, fail where a tool of the
  documentation is missing, and run pytest with what is installed. A test holds that a
  step of `ci.yml` that runs pytest runs it with what its job installs, and
  *Contributing* says which jobs run with the tools of the documentation.

## [1.0.0] - 2026-12-15

The stable API. From this release on rodlift follows semantic versioning: a public name
or argument is renamed or removed only in a new major version, after a release in which
the old form still works and warns. What 0.1.0 to 0.4.0 deprecated is removed. The
review made before 0.7.0 opened 50 issues, and this release closes 34 of them: an input
that cannot describe a well is refused where it gave a number, a traverse that chooses
its steps has a bound on its work, and a calculation that did not succeed says so. The
default method for the tubing of a well was chosen against measured wells, in a study
that anyone can run. *Getting started* now follows one well from its fluid to a checked
rod pump. The documentation gains the design decisions of the project and how to
upgrade, and the repository a paper for the Journal of Open Source Software.

**Upgrading from 0.7.0.** The page *Upgrading to 1.0* of the documentation lists what is
removed (#104), what replaces each form, and how to find the old forms in your code.
Five changes move numbers:

- **The default method for wells is `aziz_govier_fogarasi`** (#338), in the place of
  `hagedorn_brown_modified`, in `tubing_outflow`, in `discharge_pressure` and for the
  tubing in `SimulationOptions`. Where a pump lifts gas and no method is named, the
  discharge pressure rises and the loads with it: in *Designing a rod-pumped well* the
  peak polished-rod load is 10,960 lbf in the place of 10,347. Name
  `method="hagedorn_brown_modified"`, or `tubing_correlation` in `SimulationOptions`, to
  keep the method of 0.7.0.
- **The tubing of the rod pump has the roughness of every other pipe** (#283), 4.572e-5 m
  in the place of 1.83e-4 m. In the simulations of eight wells the discharge pressure
  moved by 0.12 % at most; that of 1,000 m of 7/8 in rods in 2 7/8 in tubing falls by
  0.11 % at 20 m³/d and by 8.42 % at 600. Pass `roughness=1.83e-4`, or `tubing_roughness`
  in `SimulationOptions`, to keep the roughness of 0.7.0.
- **`hagedorn_brown_modified` takes the acceleration term of Duns & Ros** (#270). Its
  numbers move where the gas moves fast: in a sample of 200 wells the bottomhole pressure
  falls by 3.4 % at most, and five traverses that stopped in critical flow at the wellhead
  now reach the bottom.
- **The Taylor bubble of `orkiszewski`, `orkiszewski_modified` and `chierici` rises at a
  root of its equation** (#274). In a viscous liquid the iteration stopped far from it,
  as at 1.73 times the root in an oil of 50 mPa·s, and the three methods change there.
- **A card without crank angles starts at the bottom of the stroke** (#309) in
  `torque_analysis` and `optimum_counterbalance`, which read it one step late. Give
  `crank_angle` to keep the reading of 0.7.0.

Three more move the fluid properties in their last digits (#334, #289, #396), and the
other results with them. A traverse through a change of flow pattern can move by up to
10⁻⁴ of its end pressure.

The other changes refuse or report what passed before without a word:

- **Errors.** `InvalidInputError` for what is not a number (#287); for a list or an
  array where one number is meant (#271); for a water lighter than pure water and a
  separator that is not at a real state (#273); for a pressure, a temperature or a
  gravity that is not positive in the functions of one correlation of `rodlift.pvt`
  (#272); for NaN and infinity in the inputs of the rod pump and of the pumping unit
  (#281); for a `FlowState` that is not whole (#296); for what a correlation of your own
  returns, and for a function registered under a second name (#297); for fewer segments
  than sections, and for what the nodal searches cannot use (#306); for a water fraction
  outside 0 to 1 in `liquid_surface_tension` (#337); for a temperature that is not
  positive in `BlackOil.bubble_point` (#356); and for the result of `diagnose` in the
  checks that read a simulated card, which failed with `AttributeError` (#375).
  `CorrelationDomainError` for a pump chamber where the fluid model has no value (#278);
  for a separator at which the gas of Vazquez & Beggs or of Kartoatmodjo & Schmidt has
  no gravity at 100 psig (#336, #368); and for a pressure at which a liquid of the fluid
  has no positive volume factor, from about 3 GPa or below a steep `PVTTable` (#301).
- **Warnings.** A `CorrelationRangeWarning`, with no change of number, from
  `orkiszewski` where its slug density is below the no-slip density (#275), from the
  z-factor up to a pseudo-reduced temperature of 1.022 (#267), and for a water heavier
  than the charts of the brine (#273); and from `orkiszewski`, `orkiszewski_modified`
  and `chierici` below a bubble Reynolds number of 485 (#274). The functions of one
  correlation of `rodlift.pvt` give the `UnitsWarning` of the fluid model (#272), and so
  does `BlackOil.bubble_point` (#356); a traverse gives it for a liquid rate that would
  flow at 100 m/s or more (#301). `diagnose` and `estimate_damping` give a
  `SimulationWarning` for a card that is not one whole cycle (#276). Code that turns
  warnings into errors may meet them.
- **Traverses and nodal analysis.** `segments=n` gives exactly `n` segments (#306). A
  traverse that chooses its steps follows a change of flow regime in a few steps where
  it took thousands, and says so in the new `diagnostics` of its result; after 100,000
  evaluations of the gradient, and 1,000 more for each section of the pipe, it marches
  the rest in equal segments and ends as `"not_converged"` (#268, #326).
  `operating_point` returns `"inflow_above_outflow"` or `"outflow_undefined"` in two
  cases that were `"no_flow"` (#269). A traverse that starts below one standard
  atmosphere is marched from its start (#302), and one whose pressure would rise above 1
  GPa stops with `"out_of_correlation_domain"` (#301).
- **Results of the rod pump.** The load envelope of `diagnose` has the form of that of
  `simulate`, with a change of rod diameter twice in `depth`, and
  `rod_string_loading(...).ok` can be true for a diagnosed card (#266).
  `optimum_counterbalance(criterion="minimum_load_factor")` returns 0 where it returned a
  negative moment (#280). The arrays of a `TorqueComponents` are read-only, and a
  `PVTTable` compares by value (#288).

### Added

- **`rodlift.typing`** (#290), with `FloatArray` and `FloatOrArray`: the type aliases
  that the signatures of rodlift use and that *Scope and limitations* names, for the
  annotations of your own code. They were in the private `rodlift._typing` only.

### Changed

- **`hagedorn_brown_modified` takes the acceleration term of Duns & Ros** (#270). Its
  kinetic-energy group uses the no-slip density (Brill & Mukherjee 1999, Eq. 4.53)
  instead of the slip density: the fourth modification of the method in that book
  (p. 30), which says that the term of the original "was not used by Hagedorn and Brown
  to analyze their data and is known to overpredict acceleration". It was the default
  method of `tubing_outflow`, of `discharge_pressure` and of the tubing in
  `SimulationOptions` until #338 (below), so their numbers moved where the gas moves
  fast. Where it moves fast at the wellhead (much gas, a low wellhead pressure, a high
  rate), a traverse that the method stopped there in critical flow now reaches the
  bottom: the 5 such wells of the sample of 200 in *Scope and limitations*. In the other
  195 the bottomhole pressure falls by more than 0.1 % in 25, and by 3.4 % at most. In
  the rod-pump cases of the reference data, the discharge pressure moves by 0.011 % at
  most and the polished-rod load by 0.006 % of its largest value. `hagedorn_brown` keeps
  the term as published.
- **What is not a number is refused** (#287). Where a public function or an input class
  takes a number, text, `None`, a boolean, a complex number and a masked array raise
  `InvalidInputError`, whose message names the argument. NumPy read them as numbers:
  `oil.solution_gor("8e6", ...)` returned a solution GOR, `fluid.properties(None, ...)`
  NaN, `water_cut=True` was kept as a water cut of 1, a complex pressure lost its
  imaginary part with a `ComplexWarning`, and a masked array lost its mask, so that the
  masked values were computed as values. A missing value is NaN, as before: the message
  for a masked array says to pass `values.filled(np.nan)`. A count (`segments`,
  `max_iterations`, `points_per_cycle`, `cycles`) is an integer, so `20.0` is refused
  with `InvalidInputError` where it raised `TypeError` or was taken. A result made by
  hand or with `dataclasses.replace` takes only a status of its type, where
  `raise_for_status` raised `KeyError` for any other.
- **One number is one number** (#271). An argument or a field of type `float` takes one
  number, and refuses a list or an array with a dimension, even of one element, with
  `InvalidInputError`. An array of one element was taken by many of them: as the
  `structural_unbalance` or the `beam_inertia` of `torque_analysis` it gave curves of
  shape `(n, 1)`, and of `optimum_counterbalance` a moment computed over a table of `n`
  by `n` (191,854 N·m where 100.0 gives 39,526 N·m, and 0 with
  `criterion="minimum_load_factor"`); `LinearIPR` kept an array of two reservoir
  pressures, and `critical_pumping_speed` returned an array for its `constant`.
  Elsewhere such an array failed with an error of NumPy or of Python. An array of no
  dimension, `np.array(100.0)`, is one number everywhere, where the input classes
  refused it. The number is read as a Python `float`, and the input classes keep it as
  one: a `np.float32` given to `BlackOil` or `RodSection` was kept, and what was
  computed from it came out in single precision. A relaxation distance given as
  `np.array(200.0)` is taken, where it raised `TypeError`; the columns of a `PVTTable`,
  the coefficients of a `SurfaceMotion` and measured viscosity points are kept as tuples
  of floats.
- **A water is not lighter than pure water, and a separator is at a real state** (#273).
  `water_sg` below 1 raises `InvalidInputError`, in `BlackOil` and in the functions of
  `rodlift.pvt.water`: the solids of a water are found from how much heavier than pure
  water at 60 °F it is, and 0.99 gave −15,305 ppm, a lower viscosity and more gas in
  solution, and 0.5 a negative viscosity. A liquid lighter than water is an oil. Above a
  gravity of 1.1882 the solids pass the 24 % at which Frick's chart of the brine
  viscosity ends, and above 1.2071 the 26 % of the chart of brine density from which
  they are found: a `CorrelationRangeWarning` says so, once when a fluid with water is
  created and at each call of those functions. A `Separator` refuses a pressure or a
  temperature that is not positive and finite (at 0 Pa the bubble point of Vazquez &
  Beggs was one atmosphere, and NaN gave NaN), and gives the `UnitsWarning` of the
  state of a fluid. `BlackOil` refuses a `separator`, `correlations` or `pvt_table`
  that is not an object of its class, which failed later with an `AttributeError`.
- **The functions of one correlation check their state** (#272). The public functions
  of `rodlift.pvt.oil`, `gas`, `water` and `liquid` give the `UnitsWarning` of the
  fluid model for a pressure outside 5 kPa to 1 GPa or a temperature outside 200 to
  700 K, and refuse a pressure, a temperature or an oil or gas gravity that is not
  positive with `InvalidInputError`, as Getting started and *Scope and limitations*
  said they did. They took them: `oil.solution_gor(8e6, 77.0, ...)`, a temperature in
  °C, gave 165 m³/m³ where 350 K gives 48, a gas gravity of −0.8 gave −47.8 m³/m³, and
  `gas.gas_fvf(0.0, ...)` gave an infinity with a `RuntimeWarning` of NumPy. The
  `pour_point` of `dead_oil_viscosity` and of `BlackOil` is a temperature too.
  `units.sg_to_api` refuses a specific gravity that is not positive, and
  `units.api_to_sg` a gravity of −131.5 °API or less, which have no specific gravity.
  The fluid model, the traverse and the rod pump check a state once and evaluate the
  correlations without these checks, so a state is reported once and costs no more.
- **The rod pump refuses what it cannot compute with** (#281). In a calculation on one
  well a value that is not known has no place: `free_gas_fraction`,
  `surface_liquid_rate` and `pump_fluid` refuse a NaN or infinite pressure or
  temperature, which gave NaN (and `free_gas_fraction` 0 for water alone).
  `pump_intake_pressure` refuses NaN in its temperatures, gas gravity and fractions,
  which gave NaN without a word, and a temperature that is not positive (−5 K gave
  7.76 MPa); a casing pressure that is not positive is refused by its name, where it was
  refused as a pseudo-reduced pressure.
  A crank angle is finite: `PumpingUnit` and `SurfaceMotion` refuse NaN and infinity,
  and so `gearbox_torque` and `permissible_load`, which gave NaN. `max_moment_from_cbe`
  refuses NaN and infinity in its numbers, which gave NaN or −inf or raised
  `ValueError`, and an air-balanced unit, which has no crank counterweights.
  `check_pumping_unit` refuses a designation whose geometry letter is not that of the
  unit the card was simulated with: `A` gave the critical speed of an air-balanced unit
  for the card of a Class I unit. `annulus_k1` and `annulus_k2` need
  `0 < rod_radius < tubing_radius`: a rod wider than its tubing gave a factor of the
  other sign. `critical_pumping_speed` and `reducer_rating_speed` refuse an infinite
  size, `estimate_damping` a tolerance that is not positive (0 raised
  `ZeroDivisionError`), and `parse_unit_designation` what is not text. The tensile
  strength and the derating of `rod_string_loading` take an array of one value per
  section, as they took a list.
- **A `FlowState` is checked whole** (#296). `vso` and `vsw` are given together, or
  neither for a liquid that is all oil: `vsw` alone was read as that water beside all
  the liquid as oil, and `vso` alone as no water, so that `orkiszewski` took a liquid
  that is mostly water as oil-continuous and gave 6 % more gradient. `flow_area` must be
  positive and finite: 0 raised `ZeroDivisionError` or `ValueError`, NaN gave NaN, and
  a negative area a number. `upstream` and `downstream` must be `FlowState`s. A
  vertical angle has one tolerance, 10⁻⁶ rad, in `FlowState`, `PipeSection`,
  `register_correlation` and the ranges of the correlations, where the last three had
  10⁻⁹: π/2 rounded through single precision, which `FlowState` took, is now taken by
  `PipeSection`, and a method made for any inclination no longer says it is outside
  its range.
- **What a correlation of your own returns is checked** (#297). Its friction,
  elevation, acceleration and holdup must be finite numbers, the friction not negative
  and the holdup from 0 to 1, as those of the package's correlations; the regime a
  `FlowRegime` and `critical_flow` True or False. They went on into the traverse: a
  holdup of NaN or of 1.2, a negative friction or a regime that is text ended with the
  status `ok`; NaN or infinity in a term stopped it with a message about the fluid;
  arrays raised `ValueError` and text `TypeError`. A number of NumPy is returned as a
  `float`.
  `register_correlation` refuses a function that has a name already, of yours or of
  the package's: passed itself as `method=`, the function took the limits of its first
  name, and `beggs_brill` registered under a name of yours took that name. Register a
  wrapper, `lambda state: f(state)`, to use it with other limits. It also refuses a
  `required_inputs` that is not a tuple or a list (`"temperature"` was read letter by
  letter, `None` raised `TypeError`), a `developed_for` that is not text, and a
  `segment_ends` or `replace` that is not True or False (`"no"` was read as True).
- **The traverse keeps its count, and the nodal searches check what they are given**
  (#306). `segments=n` gives exactly `n` segments, at least one in each section, the
  rest shared in proportion to the lengths by the largest remainders: two sections of
  500 m in 5 segments gave 4, and in 7 gave 8. Fewer segments than sections are
  refused, by `tubing_outflow` too. A `TemperatureProfile` refuses a distance off the
  pipe (−500 m gave 375 K, NaN gave NaN) and takes an array of distances, which raised
  `TypeError`. `flow_state` refuses rates of another water cut than the fluid's: the
  state took its velocities from the rates and its gas-liquid ratio and liquid gravity
  from the fluid. `rod_pump_operating_point` refuses a `tolerance` that is not positive
  and finite, which searched to the end for nothing (or, infinite, took any rate), and
  with a pump below the perforations starts its search where the bottomhole pressure is
  zero if the minimum intake pressure is below that: the default minimum raised an
  error about a negative bottomhole pressure that the caller had not given.
  `operating_point` and `rod_pump_operating_point` refuse an inflow curve without
  `rate`, `pressure`, `max_rate` and `reservoir_pressure`, and `operating_point` an
  outflow curve that cannot be called, which raised `AttributeError` or `TypeError`.
- **The tubing of the rod pump has the roughness of every other pipe** (#283).
  `discharge_pressure` and `SimulationOptions.tubing_roughness` took 1.83e-4 m by
  default, four times the 4.572e-5 m (commercial steel) of `PipeSection`,
  `Pipe.vertical_well` and `Pipe.straight`, so one annulus had two discharge pressures.
  The five now take the new constant
  `rodlift.traverse.geometry.COMMERCIAL_STEEL_ROUGHNESS`, 4.572e-5 m. The discharge
  pressure of 1,000 m of 7/8 in rods in 2 7/8 in tubing falls by 0.11 % at 20 m³/d,
  0.44 % at 60, 2.66 % at 200 and 8.42 % at 600. In a simulation the change is smaller at
  the rates that a pump makes: in eight wells of 6 to 295 m³/d the discharge pressure
  moved by 0.12 % at most, the peak polished-rod load by 0.06 % and the rate by 0.05 %.
  Pass `roughness=1.83e-4` to keep the numbers of 0.7.0.
- **A card without crank angles starts at the bottom of the stroke** (#309).
  `torque_analysis`, and `optimum_counterbalance` with it, read a card built without
  `crank_angle` at the angles 0, 2π/n, …, 2π(n − 1)/n, the usual sampling of a periodic
  card, whose first point is the bottom of the stroke. They took 2π/n to 2π, the angles of
  a simulated card, and so read such a card one step late: in a card of 60 points the peak
  net torque was 19,352 N·m and the mean 3,801, where the card's own angles give 19,978
  and 4,106. A result of `simulate` has its angles and is read as before. Give
  `crank_angle` to keep the reading of 0.7.0.
- **The default method for wells is Aziz, Govier & Fogarasi** (#338). `tubing_outflow`,
  `discharge_pressure` and the tubing of `SimulationOptions` take `aziz_govier_fogarasi`
  where no method is named, in the place of `hagedorn_brown_modified`, which in a slow,
  gassy well gave half the pressure of the other methods: 3.19 MPa at the bottom of
  1,200 m of tubing with 20 m³/d of oil and 60 m³/m³ of gas, against 6.87 to 9.20 MPa for
  seven others and 7.74 MPa now. Against the measured wells of Aziz, Govier & Fogarasi
  (1972) and of Chierici, Ciucci & Sclocchi (1974), `aziz_govier_fogarasi` is the
  closest of ten methods in the first set, with the gas gravity and temperatures that it
  does not give taken as assumed, and in the wells of the second under 150 m³/d, where
  `hagedorn_brown_modified` is low by 15 % and 8 % on average (*Scope and limitations*,
  *The default method for wells*). Where the method is not
  named, the discharge pressure of a rod pump with gas rises, and the loads with it: in
  *Designing a rod-pumped well* the 2 in pump at 8 strokes/min makes 179.5 bbl/d in the
  place of 183.2, at an intake pressure of 562 psi in the place of 531, with a peak
  polished-rod load of 10,960 lbf in the place of 10,347. The reference data of the rod
  pump name their method and do not change. Name `method="hagedorn_brown_modified"`, or
  `tubing_correlation` in `SimulationOptions`, to keep the numbers of 0.7.0
  (*Upgrading to 1.0*).

### Removed

- **What was deprecated up to 0.5.0** (#104), as its warnings announced. These are the
  arguments `fluid_viscosity` of `simulate` and `rod_pump_operating_point`,
  `liquid_viscosity` of `rod_pump_operating_point`, `tol` and `max_iter` of
  `z_factor_dranchuk_abou_kassem` and `props` of `flow_state`; the fields and attributes
  `pressure_bottom` and `pressure_top` of `AirCounterbalance`; the arguments of
  `shiu_beggs_relaxation_distance` after `mass_rate` by position; the functions
  `minimum_points_per_cycle` and `liquid_compressibility`; the method names
  `"vasquez_beggs"` and `"guzov_litvinov"`; and the statuses `"under_resolved"` and
  `"plunger_not_converged"`, which have not been returned since 0.4.0. Each of them now
  fails as an unknown name or argument does. The new page *Upgrading to 1.0* of the
  documentation gives what replaces each one and how to find them in your code. What
  0.6.0 deprecated keeps working until 2.0.

### Fixed

- **Orkiszewski says where its slug density is below the no-slip density** (#275).
  The bounds of the method on its distribution coefficient do not keep the slug density
  at or above the no-slip density, at any mixture velocity, and `orkiszewski` now says
  so with a `CorrelationRangeWarning` that names `orkiszewski_modified`, which takes
  the no-slip density there (Brill & Mukherjee 1999, p. 38). Below the density of the
  gas, where rodlift holds the slug density at that of the gas and the friction at
  zero, the warning says that too; above the density of the liquid, where both methods
  hold it at that of the liquid, both warn. No number of the library changes. In a
  sample of 200 wells `orkiszewski` warns in 105, where its bottomhole pressure is below
  that of `orkiszewski_modified` by 3.2 % at the median and by 41 % at most. *Getting
  started* now compares `orkiszewski_modified`.
- **The rise velocity of the Taylor bubble of Orkiszewski and of Chierici et al. is a
  root of its equation** (#274). In a viscous liquid, where C₁ is read near the origin
  of the chart of Griffith & Wallis, the iteration stopped far from the root, or ended
  after twenty passes with a `ConvergenceWarning`, as at 1.73 times the root in an oil
  of 50 mPa·s. The iteration is kept where its value is within 1 % of the root, and the
  root is found by bisection elsewhere, so `orkiszewski`, `orkiszewski_modified` and
  `chierici` change only there. Below a bubble Reynolds number of 485, the lowest point
  measured on the chart of C₁, the three now say with a `CorrelationRangeWarning` that
  the bubble hardly rises, and name three methods that do not read the chart; the
  `ConvergenceWarning` is gone. In the sample of 200 wells of *Scope and limitations*,
  38 meet it, where the bottomhole pressure of `orkiszewski_modified` is below the
  median of the three by 14 % at the median. *Verification* gives how the scale of the
  chart was confirmed.
- **The z-factor says where it can jump** (#267). Below a pseudo-reduced temperature of
  1.0217 the equation of Dranchuk & Abou-Kassem gives three densities at some
  pressures, and the z-factor, taken at the smallest, falls to the dense root between
  two pressures that differ in the fifth digit: by up to 0.17, and the volume factor of
  the gas by about 40 % with it. Up to 1.022 it now says so with a
  `CorrelationRangeWarning`, where it said nothing above 1.0; no number changes. A gas
  of gravity 1.2 is in that band below 33.4 °C. The tests of the root and the
  comparison with petropt now start at 1.022.
- **`operating_point` finds the well that produces all that the reservoir gives**
  (#269). A well whose inflow curve was above its outflow curve from a low rate up to
  the maximum rate, but below it at the first rate scanned, was `"no_flow"`, at a rate
  of zero; it is now `"inflow_above_outflow"`, with the maximum rate in `last_rate`, as
  it was already when the first rate scanned was in the higher part. The verdict no
  longer depends on `points`. Such a curve is Standing's for a flow efficiency above 1,
  which ends above zero pressure, or one of the user's. Where the curves meet at a rate
  and the inflow curve is above the outflow curve again at the maximum rate, the
  crossing is returned as before, and a `Diagnostic` of the result now names the second
  stable state. An outflow curve that has a value at no rate is `"outflow_undefined"`,
  with `last_rate` NaN, where it was `"no_flow"`: nothing was computed. The *Returns*
  section of `operating_point` now says what the code returns.
- **A traverse that chooses its steps follows a change of flow regime, and its work is
  bounded** (#268, #326). Where the gradient on each side of a jump takes the pressure
  back across it, the pressure of the pipe stays at that of the jump, and the error
  estimate of a step held the jump, which the step does not cross: the steps stayed
  centimetres long, or shorter. A step whose solutions all end at the jump, and at whose
  end the jump still holds the pressure, is now judged by how well it follows it; a step
  that ends past where the pressure leaves the jump is shortened. A well of 400 m took
  3,588 steps and about 6 s, and takes 74 steps and 0.1 s; one of 2,000 m, marched from
  the wellhead down with `chierici` as `tubing_outflow` marches, took 23,528 steps and
  about a minute, and takes 296 steps and 0.6 s. Such a traverse is `"ok"`, and the new
  `diagnostics` of `TraverseResult` say where it followed a jump. A traverse evaluates
  the gradient at most 100,000 times and 1,000 more for each section of the pipe, then
  marches the rest in equal segments, with a `ConvergenceWarning` and the status
  `"not_converged"`; the most in 5,643 random traverses was 11,654. `error_tolerance` is
  at least 1e-12, and with chosen steps a segment is solved to it where it is tighter
  than `tolerance`, down to 1e-8. A segment of equal `segments` that holds a jump is
  kept, and said in `diagnostics`, when the error that the jump can cause is within
  `error_tolerance`; it was always `"not_converged"`. In 9,600 random traverses only two
  end pressures moved, by 83 and 29 Pa, each within its new estimate.
- **The check of a diagnosed card agrees with that of the simulated card** (#266). The
  bottom section of every card from `diagnose` was in compression, so
  `rod_string_loading(...).ok` was never true: the effective load at the pump end is
  zero while the travelling valve is open, and `diagnose` reaches it with the error of
  its solution of the wave equation, which leaves it slightly below zero. The
  compression check of a diagnosed card now allows for 3 % of its fluid load (the range
  of its pump load): compression shallower than that is not reported for it, and the
  error can hide some that is deeper. The largest error found in random wells whose
  pump lifts more than 100 kPa was 2.4 %, on cards with a time step of 5 ms or less, as
  on the default grid of `simulate`; at 10 ms it was 10 %. The load envelope of
  `diagnose` now has the form of that of `simulate`: a change of rod diameter appears
  twice in `depth` and in the arrays along the string, with the loads in the rods above
  and below the shoulder, which differ by the fluid pressure on it, and the surface
  point is the load of the top rod, where it was the polished-rod load. The loading of
  each section now takes the load in its own rods: in the two wells of the issue, that
  of a tapered string was 0.2 and 0.7 points low and that of sinker bars 13.5 % where
  the simulated card gives 9.0 %; they now differ by 0.03 and 0.10 points.
- **A pump chamber where the fluid model has no value is an error** (#278). `simulate`
  returned cards that were all NaN, with the status `"ok"`, when the fluid model had no
  finite value at a pressure of the pump chamber. That happened at a discharge pressure
  of 900 MPa, where the z-factor of a gassy oil does not converge. It now raises
  `CorrelationDomainError`, which names the lowest such pressure, before the run. A result
  is never `"ok"` with cards that are not finite: that would raise `RodliftError`, a
  defect to report. None of 4,000 random fluids with discharge pressures up to 80 MPa
  had a value missing.
- **The counterbalance of the smallest load factor is never negative** (#280).
  `optimum_counterbalance(criterion="minimum_load_factor")` returned a negative moment
  when the structural unbalance already offset more than a light well needs, and
  `CrankCounterbalance` refuses a negative moment, so the pattern of the docstring raised
  `InvalidInputError`. It now returns 0, the best moment that a crank can carry, as
  `"equal_peaks"` does: the mean square of the net torque is a parabola in the moment.
  In a 300 m well with a structural unbalance of 1,500 and 2,000 lbf it returned
  -1,598.9 and -4,075.4 N·m.
- **A PVT table compares by value, and the torque of arrays is read-only** (#288).
  `PVTTable` was equal to itself only, so a fluid with a table was not equal to its
  pickle or its deep copy; two tables of the same numbers are now equal and hash alike,
  and so are two fluids with such tables. The arrays of the `TorqueComponents` that
  `gearbox_torque` returns for arrays of crank angles or loads are read-only, as those
  of every other result (`torque.net[0] = 0.0` was accepted), and its text is the short
  one of the other results. A change to the caller's arrays or list after a `PVTTable`
  or a `BlackOil` with `viscosity_reference` is made does not reach the fluid: #271 keeps
  their numbers as tuples of floats.
- **`pseudo_critical_properties` and `gearbox_torque` give a type checker floats for
  numbers** (#290). Given numbers they return a `PseudoCritical` and a
  `TorqueComponents` of floats, as they did at run time, and given arrays a record of
  arrays; to a type checker each field was a float or an array, so
  `temperature: float = pseudo_critical_properties(0.7).temperature` failed
  `mypy --strict`. The two records are generic, as `FluidProperties` is:
  `PseudoCritical[float]` or `PseudoCritical[FloatArray]`. The protocol
  `InflowPerformance` keeps one signature for `rate` and `pressure`, so that a curve of
  your own needs one, and *Scope and limitations* now says so.
- **`liquid_surface_tension` takes a water fraction from 0 to 1** (#337). It carried
  its average of the oil and the water beyond them without a word: at 8 MPa, 350 K and
  35 °API a water fraction of 1.5 gave 0.0752 N/m, more than the water's 0.0543, and
  one of -0.5 gave -0.0085 N/m. A fraction outside 0 to 1, or one that is not a number,
  is now refused with `InvalidInputError`, as `liquid_viscosity` refuses it. The
  traverse does not change: the fractions that it computes are within 0 and 1.
- **Vazquez & Beggs refuse a separator at which the gas has no gravity at 100 psig**
  (#336). They correct the gravity of the gas to a separator at 100 psig by a factor
  that is zero or less at a separator far below 114.7 psia and hot. At 5 kPa and 400 K,
  for an oil of 30 °API, `solution_gor` gave -0.678 m³/m³ without a word, and a
  `BlackOil` gave a bubble point and a volume factor that were NaN, with a
  `RuntimeWarning` of NumPy. The four functions of the correlation that take a
  `separator`, and a `BlackOil` that uses one of them, now raise
  `CorrelationDomainError`, which names the separator, the oil and the factor, and a
  traverse with such a fluid stops where it starts, with `out_of_correlation_domain`.
  Where the factor is positive nothing changes.
- **Kartoatmodjo & Schmidt refuse a separator at which the gas has no gravity at
  100 psig** (#368). Below 114.7 psia, the factor that corrects the gas gravity to a
  separator at 100 psig is lower the colder the separator, and for one under vacuum and
  just above 0 °F it is zero or less: below 19 kPa at 256 K for an oil of 30 °API. The
  solution GOR, the bubble point and the volume factor of the correlation were NaN
  there, with a warning of NumPy. They now raise `CorrelationDomainError`, which names
  the separator, the oil and the factor, as Vazquez & Beggs do (#336). Their *Raises*,
  and that of `BlackOil.properties`, name it, and the refusal of a separator at 0 °F or
  below. A traverse with such a fluid stops where it starts, with
  `out_of_correlation_domain`. Where the factor is positive nothing changes.
- **A diagnosed card is refused by name where a simulated one is read** (#375).
  `check_pumping_unit`, `torque_analysis` and `optimum_counterbalance` read the surface
  card, the motion and the speed of a simulated card, which a result of `diagnose` does
  not keep. Given one, they failed with `AttributeError: 'DiagnosticResult' object has no
  attribute 'motion'`. They now raise `InvalidInputError`, which says what the result of
  `diagnose` does not keep and asks for the result of `simulate`; for the torque it names
  `gearbox_torque`, which takes the loads of a measured card at their crank angles.
  Anything else that is not a `RodPumpResult` is refused as `result` too. The check of a
  measured card against a unit is not there yet (#352), and `rod_string_loading` takes a
  diagnosed card as before.
- **An unknown `geometry` is called unknown by `check_pumping_unit`** (#357). With a card
  simulated with a pumping unit, `geometry="nope"` was refused as the geometry of another
  unit: "geometry = 'nope' names the geometry 'nope', but the card was simulated with a
  unit of geometry 'class_i'". With a card of a measured motion the same argument got
  `unknown geometry 'nope'; valid: class_i, air_balanced, class_iii`, the message of
  `critical_pumping_speed`. Every card now gets that message. A `geometry` that is not
  text gets it too: a list failed in `critical_pumping_speed` with `TypeError`.
- **`BlackOil.bubble_point` checks its temperature, and `BlackOil.properties` refuses
  before it warns** (#356). `bubble_point` checked nothing: a temperature of zero or below
  gave a bubble point (4,143,066 Pa at 0 K for an oil of 30 °API with 80 m³/m³ of a gas
  of gravity 0.7), and one in °C or °F gave no warning. It now raises `InvalidInputError`
  for a temperature that is not positive and issues a `UnitsWarning` for one outside 200
  to 700 K, as `oil.bubble_point_pressure` does. Its values do not change. `properties`
  said that a pressure of zero looks like one in psi (`UnitsWarning`) and then refused
  it. It now refuses first, so a program that turns warnings into errors gets the
  `InvalidInputError`.
- **An interrupted call no longer switches off the warnings of rodlift** (#305). A call
  that was interrupted, by Ctrl-C or by another exception raised from a signal handler,
  could leave in place the list in which a traverse or a search collects what its steps
  report. From then on, in that interpreter, nothing that rodlift reported reached the
  user: a traverse that stopped below atmospheric pressure said nothing. It depended on
  the moment of the interruption, and in the runs of the issue it took between 3 and
  3,710 interruptions of a long traverse. A collector now counts only while the function
  that started it is running, and what an interrupted call left behind is dropped by
  the next report.
- **`diagnose` reports a surface card that is not one whole cycle** (#276). It asks for
  a card over exactly one pumping cycle and did not check it. Both of its methods take
  the card as periodic, so a card that was cut before the end of the cycle, or that
  holds a cycle and a part of the next, was diagnosed with the jump from its last point
  to its first read as motion: with the last 2 % of the cycle missing, the pump load of
  a simulated well was wrong by 3 % of the fluid load (root mean square) and by 16 % at
  its worst point; with the last 10 % missing, by 16 % and 79 %. A `SimulationWarning`
  now reports a card whose last point does not lead back to its first, when 1 % of a
  cycle or more is missing or repeated between them, and a card in which the polished
  rod rises and falls more than once. `estimate_damping` reports it once. The check
  reads the position alone, and a jump has to stand out from the noise of the position
  to be reported. The first point repeated at the end is 0.5 % of the cycle in a card
  of 200 points, under what is reported, and 2 % in a card of 50 points. A card of
  fewer than 24 points is not checked. The docstring of `diagnose` says what the check
  does not see, what it can take for a jump, and what the number of points of a card
  costs. No number of a card that was diagnosed before changes.
- **No pressure of a traverse is below its limit, and a start below one atmosphere is
  marched** (#302). A traverse ends where its pressure would fall below one standard
  atmosphere. A segment that ran out of iterations was not held to that: a traverse of
  2,607 m³/d up a tubing of 50.6 mm ended at 38,591 Pa, 14 µm after a node at 345,456 Pa,
  and with a `max_iterations` of 1 to 20 the last pressure could be negative. It now
  stops at the node before. With a start below 101,325 Pa, as at a wellhead high above
  sea level, the size of the first step decided whether the traverse stopped there: down
  from the wellhead of a well of 1,000 m, 100 kPa gave a bottomhole pressure and 85 kPa
  gave `below_atmospheric`, and `tubing_outflow` gave NaN. Such a start is now its own
  limit: the traverse goes on where the pressure rises from it, and stops where it would
  fall below it, with a message that names the start pressure. With the default
  `max_iterations`, the traverses that start at one atmosphere or above keep their
  numbers, except where a segment ran out of iterations.
- **A traverse evaluates no pressure above 1 GPa, and a liquid rate in other units is
  named** (#301). A traverse against the flow put no limit on the pressures that it
  tried: the one that *Getting started* showed in 0.7, with its rate given in m³/d,
  evaluated the fluid at up to 2 × 10¹⁵ Pa and gave 39 warnings, of NumPy and of
  pressures that nobody had given, and none named the rate. A valid search for an
  operating point could give 108 warnings of NumPy. The trials are now held at 1 GPa, or
  at a start pressure above it, and a traverse whose pressure would rise further stops
  with `out_of_correlation_domain`. A liquid rate that alone would flow at 100 m/s or more in
  the widest section of the pipe gets a `UnitsWarning`. The states that a traverse tries
  no longer say anything of their units: the pressure, the temperatures and the rate are
  checked as they were given, and a `temperature_profile` also between its ends.
  `BlackOil.properties` raises `CorrelationDomainError` at a pressure at which a liquid
  has no positive volume factor, where it gave an infinite or a negative density: from
  about 3 GPa, and below the first row of a `PVTTable` so steep that its Bo,
  extrapolated, reaches zero. The other results move only where a trial of a traverse
  was above 1 GPa.
- **The z-factor of a state does not depend on the other states of the array** (#334).
  `z_factor_dranchuk_abou_kassem` stepped every state of an array until the last of them
  had converged, so the last digits of one state changed with the others: in an array of
  200 pressures 113 differed from the same pressure alone, by up to 10⁻¹¹ of z, and the
  volume factor, the density and the viscosity of the gas with them. Each state now stops
  at its own convergence and has the value that it has alone. The numbers of arrays move
  in those digits; those of a state alone, and of traverses, do not.
- **A fluid at one state has the numbers of the same state inside an array, to the last
  bit** (#289), as the documentation says. This held against an array of that state
  alone. Among others, the dead-oil viscosity of `astm_d341` and of `singh` depended on
  the other states or oils, by up to 10⁻¹¹, because their iterations went on until the
  last of them had converged, as that of the z-factor did (#334). And a power of a
  number is the C library's where that of an array is NumPy's, which changed the last
  digit of the water viscosity and of Glasø's volume factor here and there, and of more
  properties on some machines. Results move by about 10⁻¹⁵, and by up to 10⁻¹¹ for
  arrays of oils with `singh`. A state alone takes about 1 % more time.
- **The z-factor stays at the root that it has found** (#396). At the root the step of
  the solver of `z_factor_dranchuk_abou_kassem` is zero. It was taken for a step out of
  the bracket, and the solver bisected away and came back in up to thirty more. It came
  back to within its tolerance, which is absolute, and so less close at a low pressure:
  z was off by up to 5 × 10⁻¹¹ from a pseudo-reduced pressure of 0.2 up, and by up to
  6 × 10⁻⁸ at one of 10⁻⁴. It is now the root to the last digits, and the properties of
  200 states in an array take about 40 % less time. The other results move in their last
  digits. A traverse through a change of flow pattern can move by up to 10⁻⁴ of its end
  pressure, as it does when its start pressure changes in the last digits.
- **`BlackOil` refuses before it reports** (#397). A fluid with an impossible argument,
  such as a negative `gor`, could first warn of the range of its brine or of its gas and
  then raise `InvalidInputError`: the caller heard of a fluid that was not created, and a
  program that turns warnings into errors got the warning. Every argument is now checked
  before anything is reported. What a fluid reports when it is created, and the order, are
  the same.

### Documentation

- **The effective stroke is what the pump takes in, and it can pass the stroke** (#277).
  The documentation said that `effective_pump_stroke` is a part of `pump_stroke` in a
  cycle that repeats. In some fast wells the plunger rises, falls back and rises again
  within one stroke of the polished rod, and the pump takes in fluid on each rise. The
  effective stroke is then above the stroke, with the status `"ok"`, and `liquid_rate` is
  above the liquid of `pump_displacement` in the same ratio: a volumetric efficiency above
  100 %. In 4,800 random wells this happened in 5, all at 14.7 to 18.3 strokes/min, by up
  to 4.3 %. The numbers do not change: `pump_displacement` stays the volume that the
  stroke sweeps, and what a pump takes in stays bounded by all the rises of its plunger,
  added. The docstrings of `RodPumpResult`, *Verification* and the theory of the rod pump
  now say so, and the tests hold that bound in wells of 500 to 2,500 m at up to 20
  strokes/min, and one of the five wells.
- **Two flow regimes or patterns have no order** (#312). Since 0.6.0, `<`, `sorted` and
  `max` of two members of `FlowRegime` or `FlowPattern` raise `TypeError`, where in 0.5.0
  they compared the numbers, and neither a warning nor the changelog said so. The
  changelog of 0.6.0 now says it beside `str()`, `format()` and `json`, with the
  replacement, `key=list(FlowRegime).index`, and the docstrings of the two classes say
  that their members have no order.
- **Every number of the two guides is one that a test compares** (#307). *Getting
  started* and *Designing a rod-pumped well* quoted four numbers that the library does
  not give: the plunger travels 11.8 cm below its rest position (not 11.6), a pump with
  `dead_space=0.05` lacks 4.1 cm of spacing (not 4.0), the rods are at 67.8 and 62.9 % of
  their allowable stress (not 67 and 61), and 10 strokes/min add 11.7 bbl/d (not 11).
  Each of these numbers, and the free gas and the part of the stroke that the pump fills
  in both guides, now has a commented line that the test of the pages compares. The test
  reads a value with an exponent (`3.01e6`), fails on an `(about …)` that it cannot read,
  and compares the table that *Designing a rod-pumped well* prints with what its code
  prints. The design checks of *Getting started* say which run they check
  (`unit_result`, the run with the pumping unit), the fluid of its nodal example no
  longer takes the name of the module `oil`, and `rs` has its unit. The positions at which
  the valves of the pump open, which the page read from the card, are now described in
  words.
- **The docstrings say what the functions raise and warn of** (#309). The *Raises* and
  *Warns* sections of `liquid_holdup`, `pressure_gradient`, `pressure_traverse`,
  `BlackOil.properties`, `torque_analysis`, `plunger_slippage`, `plunger_clearance`,
  `tubing_outflow`, `operating_point`, `check_pumping_unit`, the `from_test` methods of
  the inflow relationships, `radial_productivity_index` and the oil correlations of
  `rodlift.pvt.oil` that take a `method` now name what they refuse and what they warn of:
  the warning of `"minami_brill"` in a slow flow, the warnings of the correlation itself
  in a traverse, the errors and unit warnings of the fluid model, an unknown method. A
  test calls each of them with an input that is refused and one that warns, and looks
  for the reason in the section. `DiagnosticResult.pump_stroke` is the travel of the
  plunger relative to the ground, not its stroke in the barrel that
  `RodPumpResult.pump_stroke` is; with unanchored tubing the two differ (*Getting
  started* called it the gross plunger stroke). The least run of
  `simulate` without `cycles` is the first whole number of cycles that lasts more than
  15 s (3 cycles at 10 strokes/min), where the docstring said 15 s plus one cycle.
- **The API reference shows the docstrings as they are written** (#310). A
  cross-reference such as `` :func:`simulate` `` was shown as text, with its role in
  front: each is now a link to the entry of its object, or code for an object of another
  package. The methods of `rodlift.rodpump.slippage` were a table of
  functions, a paragraph of `hasan_kabir` four rows of its exceptions, and a plus sign
  of two formulas (Eq. 28 of `rodlift.rodpump.annulus`, the eccentric annulus of
  `annulus_friction_geometry`) and the page of a reference of `guzhov` were lost to
  lists that Markdown read into them: they now read as written. Nine public type
  aliases (`CorrelationFunction`, `NodalStatus`, `OperatingPointStatus`,
  `BubblePointMethod`, `Counterbalance`, `DiagnosticMethod`, `RodPumpStatus`,
  `SlippageMethod`, `TraverseStatus`) and `rodlift.__version__` have an entry, the
  package `rodlift.pvt` an overview page, and the link from *Verification status* to
  *Getting started* reaches its section on the Portuguese site too. The build now fails
  on a cross-reference or a directive left as text, a name of an `__all__` without an
  entry, a missing anchor, and a citation without a reference, which it only printed.
- **The pages say what the code does** (#308). In the table of the constants that the
  tests hold, on *Verification*, the subtotals of the fluid properties and of the flow
  correlations were not the sums of their rows: 504 and 316 constants of the fluid
  properties are held by a test and by the reference data only (not 518 and 302), and
  281 and 1,317 of the flow correlations (not 285 and 1,313). A test now adds the table
  up. *Scope*: `check_pumping_unit` checks a simulated card, not a diagnosed one, whose
  result holds neither the surface card nor the speed; at rest `beggs_brill_palmer` has
  a holdup of 0.924 whatever the ratio of the rates, as long as the liquid is no more
  than that; the charts of `duns_ros` and the C₂ chart of `orkiszewski`,
  `orkiszewski_modified` and `chierici` are read beyond their ends with nothing said, and
  the page now names them; the 29 % of descending flows in which `beggs_brill` leaves no
  liquid says how the flows were drawn (1.2 to 1.3 % when they are drawn evenly); the
  descending line that the methods disagree on has its rate and its fluid; and below
  0 °F, where the example of `astm_d341` goes, the volume factor of an oil with little or
  no gas has no value. On the theory pages, the largest error of the table of the
  pump chamber is 0.002 % for the median fluid and 0.022 % for the worst of 1,500, where
  the page said 0.002 % for the gassiest fluids, and a produced gas lighter than methane is its own lower bound.
  *How to cite* no longer says that every function lists its publications: a unit
  converter has none. The figures of the Portuguese pages write their numbers with a
  decimal comma, and the counterbalance in them is *contrabalanceio*, as in the text.
- **The pump card is compared with another package** (#315). The rod pump had no check
  that anyone can run. `diagnose(method="fourier")` is now compared with
  [ResX](https://github.com/shailesh2790/resx-engine) (Apache License 2.0), which
  computes the pump card from a surface card by the same method: the surface cards of
  `simulate` for a uniform string and two tapered ones, at three dampings. The cards
  agree to nine digits once the value of g in ResX's speed of sound is taken out, and to
  1.4 × 10⁻⁶ of the range of the load with it. Their mean loads differ by the pressures
  that rodlift puts on the rods, which ResX does not, as the test computes them. ResX
  is not on PyPI: a workflow of its own installs it from its repository at a fixed
  commit, every week. The *Verification* page has the numbers under *A package
  installed from its repository*.
- **The design decisions, written down** (#107). A new page, *Design decisions*, gives
  the decisions that shape rodlift, each with what it is, why it was taken and what it
  costs: methods as published, SI at the boundary, the evidence of each method, work
  budgets in place of timings, the scheme of the rod-string solver, what is public,
  inputs refused or warned of and never clipped, and numbers or arrays with NumPy as
  the only dependency. CONTRIBUTING points to it.
- **The wells of Aziz, Govier & Fogarasi (1972) have absolute pressures** (#362).
  *The default method for wells*, in *Scope and limitations*, took the pressures of
  their Table 1 as gauge pressures, but the table heads the calculated bottomhole
  pressure "psia" and gives its error against the measured one. The numbers are now
  those of absolute pressures, with gauge pressures among the variations:
  `aziz_govier_fogarasi` is off by −2.5 % and 8.4 % in absolute value in the place of
  −2.2 % and 8.4 %, and `hagedorn_brown_modified` by −15.4 % and 18.3 % in the place of
  −14.6 % and 17.7 %. The conclusion is the same.
- **A study of the methods against measured wells** (#106). The repository
  [rodlift-well-study](https://github.com/andrefellipe/rodlift-well-study) runs the 25 pressure-gradient methods on the measured
  wells of Aziz, Govier & Fogarasi (1972) and Chierici, Ciucci & Sclocchi (1974), with
  the wells transcribed with their sources, the assumptions varied, and every result
  computed again by its CI. *Validation* has a section, *Measured wells*, that points to
  it, and *The default method for wells* in *Scope and limitations* links that section.
- **Hagedorn & Brown is not compared, and the page says why** (#366). *Verification
  status* said that no package under a permissive licence had the method in working
  order, where PressureDrop.jl and ResX, both under the Apache License 2.0, have it. It
  now says that none of the three packages compared has it, and why those two are not
  compared: they fit the charts with curves, and ResX computes its own fluid.
- **A paper for the Journal of Open Source Software** (#105). `paper/paper.md` and its
  bibliography describe rodlift in the sections that the journal asks for: what it does,
  the need, the other open-source tools, the design, its use in research and the AI
  assistance. The workflow *Paper* builds its PDF with the journal's action, and
  `tests/test_paper.py` checks its citations and sections. The journal asks for six
  months of public development before a submission.
- **The errors of Hagedorn & Brown beside those that the paper prints** (#371).
  *The default method for wells*, in *Scope and limitations*, gave the errors of
  `hagedorn_brown_modified` and `hagedorn_brown` in the wells of Aziz, Govier & Fogarasi
  (1972), 18.3 % and 41.2 % in absolute value, with nothing beside them, and the second
  could be read as a defect of rodlift. The paper prints errors of the method in 35 of
  those wells, 20.5 % on average, where the two are at 19.9 % and 44.6 %, and it takes
  them from Espanol, Holmes & Brown (1969), whose Hagedorn & Brown "was modified in two
  ways": they are the errors of a modified form of the method. The page now says so, and
  its item on the original method cites Lawson & Brill (1974), who ran it on 726 well
  tests. *Validation* says what the study of the measured wells finds against the errors
  that the papers print.
- **The verification page no longer calls Hagedorn & Brown a default** (#373). Under
  *Differences found*, the row on the chart tables of Hagedorn & Brown said that
  `hagedorn_brown_modified` is the default tubing correlation of the rod-pump simulation
  and of `tubing_outflow`. That was so up to 0.7.0. Since #338 the default for wells is
  `aziz_govier_fogarasi`, and the difference of that row reaches a result only where one
  of the two methods of Hagedorn & Brown is named. The row now says so, with a link to
  *The default method for wells*.
- **Getting started follows one well from its fluid to a checked rod pump** (#374). The
  page was a list of separate examples, with four fluids and three wells. It is now one
  workflow on one well: the fluid, the inflow curve fitted to a well test, the operating
  point of the flowing well and its pressure traverse with four correlations, the same
  well years later, when `operating_point` returns `"no_flow"` and the page says what a
  `status` is, the rod pump that balances with the reservoir, the gearbox torque with the
  checks of the unit and of the rods, and the pump card diagnosed from the surface card.
  The section on the rod-pump simulation (the gas in the pump, the spacing of the valves,
  the slippage, the motion of the polished rod, the grid and the design checks) is now a
  guide of its own, *Simulating a rod pump*, with its well and its numbers unchanged.
  Both pages have their Portuguese versions, and the tests compare every number that a
  comment quotes.
- **The accuracy of the default grid of `simulate` is stated for the wells in which it
  holds** (#282). The documentation said that the peak and the minimum polished-rod loads
  are typically within a few tenths of a percent of those of a much finer grid, with up
  to 1 % on the minimum load. That is so up to 10 strokes/min with a rod string of 750 m
  or more. Faster wells and shorter strings can be further off: by up to 2.5 % of the
  peak load, and by several percent of a small minimum load. The page on the theory of
  the rod pump now has a table of the errors of 2,237 random wells, and the docstring of
  `default_points_per_cycle` gives its figures. The grid and the results are the same.
- **A rod pump in the quick start of the README** (#311). The README, which is also the
  description of the project on PyPI, showed fluid properties alone. Its quick start gains
  a rod-pump simulation, with its cards, its peak polished-rod load and its liquid rate,
  and a sentence on the rest of the workflow with a link to *Getting started*. Six links
  to the documentation in `README.md`, `SUPPORT.md` and `GOVERNANCE.md` had no version in
  their address, and reached a page only through a script of the "Page not found" page.
  They now go to `/latest/`, and a test holds every such link to a version.

### Internal

- **The workflow that re-runs CI asks for its permission on its job** (#340). The library
  is not changed. `retry.yml` granted `actions: write` to the whole workflow; its one job
  now asks for it, and the workflow for nothing, as `scorecard.yml` does. This is the form
  to which the OpenSSF Scorecard gives its highest score for the permissions of a
  workflow.

## [0.7.0] - 2026-12-10

Theory, figures and public validation. Five theory pages, in English and Portuguese,
state the equations that the library computes, and the guides draw their figures from
their examples. Five methods are now checked against the publications themselves, the
fluid properties beside McCain's Appendix B, and the library against four open-source
packages; a mutation test measures which constants the tests hold. Those checks found
the defects fixed here: a traverse that never returned, segments of no length, measured
viscosities that gave NaN, and flows beyond the end of a chart with nothing said. A
new page says why rodlift exists and how it stands beside other open-source tools.

**Upgrading from 0.6.0.** No name of the API was removed or renamed; `rodlift.units`
gains converters. One change moves numbers that every user sees:

- **Every rod-pump result changes a little** (#159). The rod-fluid damping now changes
  when a valve opens or closes, not from the next time step on. With the default time
  step the peak polished-rod load moves by 0.02 % of the load range or less in 99 of
  100 wells; with time steps much longer than the default the loads of a card move by
  up to 2 % of their range.

The other changes refuse or report what passed before without a word:

- **Errors.** Measured viscosities that a method cannot use are refused with
  `InvalidInputError` when the fluid is created, where they gave NaN or an oil that
  thickens as it is heated: for `astm_d341` a point below 0.21 cSt and two points of
  which the hotter is not the less viscous (#203, #213); for `singh` a point at or
  below 0.135 cSt, and a point measured above 100 °F with more than the highest
  viscosity of the equation there (#211).
- **Warnings.** A `CorrelationRangeWarning`, with no change of number, for a flow beyond
  the end of a chart in eight pressure-gradient methods and three holdup functions
  (#201, #217), for Minami & Brill's holdup below the gas velocities of its data
  (#218), for `astm_d341` beyond either end of its equation (#203, #212), and for a
  `singh` point not measured at 100 °F (#211). Code that turns warnings into errors may
  meet them.
- **Traverses.** Every pipe section ends at a node at its end, with no segment of no
  length (#197), and a traverse that cannot go on in the last sliver of a section ends
  there with its status, where it did not return (#215).

### Added

- **Converters for force, torque and rates** (#102). `rodlift.units` gains `lbf_to_n`
  and `n_to_lbf`, `in_lbf_to_n_m` and `n_m_to_in_lbf`, and for a rate
  `m3_per_day_to_m3_per_s`, `bbl_per_day_to_m3_per_s` and `scf_per_day_to_m3_per_s` with
  their inverses. The factors are the constants `LBF`, `IN_LBF`, `M3_PER_DAY`,
  `BBL_PER_DAY` and `SCF_PER_DAY`, each the value of one unit in SI, like `PSI` and
  `INCH`. The guides use them where they wrote a factor by hand, and the *Units* page
  now lists length, force, torque and rates.

### Fixed

- **`dukler_minami` with next to no gas in a slow flow** (#218). Just before the flow
  becomes that of the liquid, the method gave a friction several times that of the
  liquid, with no warning: 5.6 times in a level pipe of 200 mm at 0.03 m/s with 0.11 %
  of gas. The holdup of Minami & Brill is fitted to gas velocity numbers of 1.85 to
  152.32. Below 1.85, `liquid_holdup(method="minami_brill")` and `dukler_minami` now
  issue a `CorrelationRangeWarning`. No number changes. The warning is also issued in
  slow flows in which the result is sound: it says that the holdup is beyond its data.
- **Measured viscosities below the range of ASTM D341** (#203). The method `astm_d341`
  draws its line through two measured points with an equation that ends at 0.21 cSt
  (2.1 × 10⁻⁷ m²/s; ASTM D341-17, X1.4.2). A point below that was reported with a
  `CorrelationRangeWarning` and then used all the same: the dead-oil viscosity was NaN,
  with a `RuntimeWarning` of NumPy and a `ConvergenceWarning`. Such a point is now
  refused with `InvalidInputError` when the fluid is created, and by
  `rodlift.pvt.oil.dead_oil_viscosity`, in a message that gives the limit. Two points
  inside the range, followed to a temperature at which their line passes below 0.21 cSt,
  give the value of the equation as before (it tends to 0.2062 cSt), now with a
  `CorrelationRangeWarning`, which was not issued there. No number changes.
- **A traverse could end a pipe section with segments of no length** (#197). A traverse
  that chooses its own steps (`segments=None`, the default) added up the steps of a
  section, and the sum can miss the length of the section by its rounding. What was
  left, 6 × 10⁻¹⁴ m in one example, was marched as one more step: two more nodes at the
  same distance, with gradients and holdups of a point, in 37 of 1,500 traverses drawn
  at random. Code that divides by the length of a segment divided by zero. The last
  step of a section now ends at the end of the section itself: every segment has a
  length, and every end of a section is a node to the last bit. The pressures are the
  same (in 4 of the 1,500 they moved in the last digits, by 1.3 × 10⁻¹² at most).
- **A valve that opened or closed changed the rod-fluid damping only from the next time
  step on** (#159). The damping around the rods has two values, for the travelling valve
  open and closed, and a whole time step had the one of the valve at its start, wherever
  in the step the valve opened or closed. With a viscous oil the two values are far
  apart, and the results jumped when an input moved a valve event to another time step:
  over 41 discharge pressures within 1 % (a 1,500 m well with 0.15 Pa·s around the rods)
  the liquid rate left a smooth curve by up to 12 times the difference between two
  neighbouring runs. A cycle could also differ from the one before by a step of the
  other damping, for ever: of 4,000 random wells, 20 were not periodic after 100 cycles,
  and in 11 of them this was the cause (seven took turns between exactly two cycles, up
  to 0.3 % apart in the measure of the stop rule). The damping of a step is now that of
  each valve state for the time that it lasts. The event lies where the slack of the
  plunger (how far above its fluid the plunger would stand with the travelling valve
  open) is zero, the slack taken as linear in time between two time levels. The scan
  above now stays within 0.02 of a difference from a smooth curve, and the 11 runs are
  periodic in 5 to 14 cycles. The other 9 still take 100 cycles and warn: five tag, two
  deliver nothing, and two have much free gas and cycles that take turns; eight of the
  nine do the same with a quarter of the time step. **Every rod-pump result changes**, a
  little with the default time step: in the 3,979 wells that settle before and after,
  the peak polished-rod load moves by 0.0003 % of the load range (median), 0.02 % or
  less in 99 of 100 and 0.09 % at most; the minimum load by 0.06 % or less in 99 of 100
  and 0.3 % at most; the liquid rate by 0.05 % or less in 99 of 100 (1.5 % in a well
  that delivers 0.014 m³/d). With a viscous oil the plunger stroke and the liquid rate
  are also closer to their values on a fine grid (0.15 Pa·s, 77 % of free gas at the
  intake: 0.0002 % off for the rate, where it was 0.017 %). A time step much longer than
  the default (`points_per_cycle`) moves more: in the 69 cases of the reference data,
  with steps of 17 to 115 ms, the loads of a card change by up to 2 % of their range,
  which is less than the distance of such a card from the card of a fine grid (2 to 5 %
  in the cases that move most). The rod-pump reference data were regenerated with the
  same rule in the reference implementation.
- **A flow beyond the end of a chart is now reported** (#201, #217). Eight
  pressure-gradient methods and three holdup functions gave a flow outside one of
  their charts the number of the end of the chart, or of a straight line beyond it,
  with nothing said. They now give a `CorrelationRangeWarning` that names the chart
  and its end, once for a traverse. No number changes; code that turns warnings into
  errors may meet the new ones.
    - *Held at the value of the end*: Eaton's holdup chart (`eaton`, `dukler_eaton`
      and the holdup `eaton`), Hughmark's curve (`dukler_hughmark` and the holdup
      `hughmark`) and the three charts of Hagedorn & Brown (`hagedorn_brown`, and
      `hagedorn_brown_modified` outside bubble flow).
    - *Extended in a straight line*: Dukler's holdup chart (`dukler` and the holdup
      `dukler`), Thom's friction multiplier in `pearson`, and Yocum's friction chart
      (`yocum`).
    - *The original method of Hagedorn & Brown* also warns where the holdup of its
      charts is below the no-slip holdup, which upward flow does not allow. In a
      sample of 200 wells that is the case in 87 % of them, and
      `hagedorn_brown_modified`, the default of the nodal and rod-pump functions,
      gives a bottomhole pressure 8 % higher at the median and more than twice as high
      in 16 %. At the rates of rod pumping, use `hagedorn_brown_modified`.
    *Scope and limitations* says what each method does at each end, how often the ends
    were met in 200 wells and 200 level lines, and which charts are still extended
    with nothing said (the holdup curve of Lockhart & Martinelli and Chawla's charts).
- **Measured viscosities that rise with the temperature** (#213). The method
  `astm_d341` followed two measured points of which the hotter was the more viscous, and
  returned an oil that thickens as it is heated, with no error and no warning. Such
  points, and two points of equal viscosity, are now refused with `InvalidInputError`
  when the fluid is created, and by `rodlift.pvt.oil.dead_oil_viscosity`, in a message
  that gives both points in cSt and names the likely causes (a viscosity in another
  unit, or two values exchanged). Points that fall with the temperature give the same
  numbers as before.
- **`astm_d341` above the highest viscosity of its equation** (#212). The equation of
  ASTM D341 is listed from 0.21 up to 2 × 10⁷ cSt (20 m²/s; ASTM D341-17, X1.4.2), and
  only the lower end was reported. A result above 2 × 10⁷ cSt, to which the line through
  two measured points leads far below their temperatures, now comes with a
  `CorrelationRangeWarning`, and so does a measured point above it, when the fluid is
  created and when it is evaluated. No number changes.
- **A traverse that never returned** (#215). `pressure_traverse` did not return when the
  flow could not go on within the last 2 × 10⁻⁸ of the pipe length before the end of a
  pipe section, as in a last section of that length with a much smaller diameter: the
  step that could not be solved was halved to the smallest step and then made the rest
  of the section again, for ever. With less than two smallest steps left in a section,
  that rest is now tried as one step, once, and the traverse ends there with its status
  (`critical_flow`, `below_atmospheric`, ...). Every other traverse takes the same
  steps as before.
- **One measured viscosity that the method `singh` could not follow** (#211). The
  one-point method solves its equation for the measured point. For a thin oil the
  iteration left the values for which the equation exists, and for a point measured
  hot there is often no solution at all: the dead-oil viscosity was NaN, with a
  `RuntimeWarning` of NumPy and a `ConvergenceWarning`, and the fluid was created
  without complaint (0.2 cSt measured at 100 °F; 500 cSt measured at 410 K; four of
  five points of 100 to 1,000 cSt measured at 400 to 425 K). Now a point that the
  equation can follow always has a value, and one that it cannot is refused with
  `InvalidInputError` when the fluid is created, and by
  `rodlift.pvt.oil.dead_oil_viscosity`: a point at or below 0.135 cSt
  (1.35 × 10⁻⁷ m²/s), and a point measured above 100 °F with more than the highest
  viscosity of the equation at that temperature (397 cSt at 400 K, 146.5 cSt at
  410 K), which the message gives. A point measured above 100 °F lies on two curves
  of the equation; rodlift takes the one that joins the single curve of a cooler
  point, as it did wherever it had a value. New: a point that was not measured at
  100 °F (310.93 K) now comes with a `CorrelationRangeWarning`, because the published
  equation takes its point there and the rest is rodlift's use of it. The original
  paper could not be read; the equation is as two later papers reproduce it. Values
  that existed move by 1 × 10⁻¹² of themselves at most.

### Documentation

- **API reference: a page for each module, tables of contents, and citations that are
  links** (#95, #156). `rodlift.rodpump` was one page with eleven modules and a hundred
  headings; each module of the rod pump, of the traverses and of the flow correlations
  now has a page of its own, listed with one line each on an overview page, and
  `rodlift.flow.single_phase`, which had none, has one. Every module and class begins
  with a table of its classes and functions. A citation such as `[BrillMukherjee1999]`
  is now a link to its reference, and the references are a list: before, 34 citations
  on eleven pages had lost their underscore and set the text after them in italics.
- **A segment with two answers** (#202). *Scope* says why a traverse from the wellhead
  down and one from its end pressure back up can differ by more than the tolerance of
  the solver when the segments are equal: where the gradient jumps with the pressure,
  the equation of the segment that holds the jump has two solutions. Besides a change
  of flow regime, the friction factor of `beggs_brill` jumps where the flow turns
  turbulent, at a Reynolds number of 2,000. No result changes.
- **The strokes of a cycle that does not repeat** (#214). `pump_stroke` and
  `effective_pump_stroke` are those of the last period of the polished rod, and the
  second is a part of the first in the cycle that repeats. A run ends within a
  tolerance of that cycle, or after the `cycles` asked for, and the plunger of a tagging
  pump, which takes in fluid from the first millimetre that it rises, can then start
  its next upstroke before the period ends: `respaced_effective_pump_stroke` is above
  `respaced_pump_stroke`, by 0.14 mm at most in the runs examined that ended by
  themselves and by up to 11 mm in runs of one to six cycles from rest. The API
  reference and the *Verification* page say so now. No number of the library changes.
- **Where the default run of `simulate` can stop before a pump tags** (#160). *Scope and
  limitations* named this limit of the stop rule; it now gives its measured extent. In
  some pumps with much free gas, a dead space up to 0.05 % below the one at which the
  plunger starts to tag (0.04 mm in the well that was studied) ends the default run at
  cycle 8 with the status `"ok"` and a peak polished-rod load of 57.9 kN, where the
  periodic cycle tags and has 61.9 kN. The rule is unchanged: stricter rules were
  measured, and none of them closes that band. For a pump that close to tagging, give
  `cycles`.
- **Where the pressure-gradient correlations jump, and what they do as the flow stops**
  (#97). *Scope and limitations* gains four entries, with numbers measured on all 25
  methods, and *Validation* says how they are tested:
    - *Steps at flow-pattern boundaries.* Along lines of constant velocity in a well, a
      level line and a descending line, the 13 methods with more than one flow pattern
      cross a boundary 178 times. The total gradient changes by more than 10 % at 49 of
      them and by more than half at 15, and the largest step of each method is listed.
      Another 45 steps of 1 % or more are inside one pattern, most of them where a
      friction factor goes from laminar to turbulent.
    - *The liquid end over a range of pipes and fluids.* With a part in a thousand of
      gas, eight methods stay within 0.7 % of the friction of the liquid alone in 6,000
      flows drawn at random. The entry says where the others leave it: the friction
      factor of a smooth pipe in a rough one, the laminar limits of 2,000, 2,100 and
      2,300, `duns_ros` at low Reynolds numbers, `lockhart_martinelli` and
      `dukler_minami`.
    - *Rates that go to zero.* What is left of the gradient is a weight at the holdup
      of the method. The entry says which methods go to a full pipe and which do not,
      and that the friction of `poettmann_carpenter`, `fancher_brown` and `yocum` does
      not vanish.
    - *Stratified flow of Mukherjee & Brill.* Its friction is about four times that of
      the liquid alone in a slow level pipe that is all but full, and tens of kPa/m in
      a descent with little liquid: in a descending line, compare the method with
      `beggs_brill_palmer`.
- **Checks that anyone can run** (#96). The reference data of rodlift come from an
  implementation that is not public. rodlift is now also compared with three open-source
  packages that have some of its methods in the same form:
  [fluids](https://github.com/CalebBell/fluids) for the friction factor and the method
  of Beggs & Brill, [neftpy](https://github.com/unifloc/neftpy) and
  [petropt](https://pypi.org/project/petropt/) for the z-factor and for correlations of
  Standing, Glasø, Vazquez & Beggs, Beggs & Robinson and Lee et al. Ten of the thirteen
  comparisons agree to eight digits or more. In the other three, one of the two packages
  has a rounded constant: 0.015 % at most in two properties of the oil, and less than
  0.001 in the liquid holdup of Beggs & Brill in an inclined pipe. The *Verification*
  page has the numbers and the reasons under *Public cross-checks*, with the flows in
  which rodlift and fluids follow different rules of Beggs & Brill, and the methods for
  which no package was found (Hagedorn & Brown among them). Run the comparisons with
  `uv run --group crosscheck pytest tests/crosscheck`.
- **A check against a package under the GPL** (#252). rodlift is also compared with
  [pyResToolbox](https://github.com/mwburgoyne/pyResToolbox) (GPL-3.0-or-later), apart
  from the test suite: the comparisons are in `crosscheck_gpl/`, outside the
  distributions of rodlift, the package is not a dependency and is not in `uv.lock`, and
  a workflow of its own installs it for the run, every week. Six of the eight
  comparisons agree to five digits or more, and five of them to nine or more: the
  z-factor, Standing's bubble point, solution gas-oil ratio and oil formation volume
  factor, the oil viscosity of Beggs & Robinson, and Vogel's curve alone and below a
  straight line. The productivity index of
  radial flow is 0.027 % above, by a rounded constant of the other package. The gas
  viscosity of Lee et al. is up to 7.9 % below and 2.1 % above: the correlation is in
  print with two sets of constants, and the two packages have one each. The
  *Verification* page has the numbers under *A package under the GPL*.
- **The modified Goodman diagram is checked against API RP 11BR itself** (#226).
  The formula and the figure of Section 4 of the 8th edition (1989) were read on the
  page, and the example of its paragraph 4.4 is a test: Grade C rods at a minimum
  stress of 15,000 psi may be loaded to 30,938 psi. Until now the diagram was cited
  as Takacs (2015) reproduces it. The *Verification* page also names the paragraph
  of API RP 11L that gives 16,300 ft/s for the speed of stress waves in a rod
  string. No result of rodlift changes.
- **Minami & Brill's holdup is checked against the paper itself** (#229). The
  general correlation of `liquid_holdup(method="minami_brill")` and of
  `dukler_minami` was cited as two later papers reproduce it. Its equation and its
  group were read in Minami & Brill (1987), and fifteen of the runs that the paper
  tabulates are a test: rodlift gives the holdup that the paper prints for each of
  them within 0.0005. The docstring now has the ranges of the data behind the
  equation, outside which rodlift does not warn. No result of rodlift changes.
- **The rod–fluid damping is checked against Lea's paper itself** (#231). The two
  annulus factors of `rodlift.rodpump.damping` are the shear stress on the rod of Lea
  (1991), his Eq. A-12 with the pressure term of his Eq. A-9, and tests now hold them
  to it: against the equations as printed, on both strokes, and against the plunger
  that the paper gives for no drag on the upstroke of its example (2.33 in.; rodlift
  has 2.34 in.). Until now the tests of the two factors checked that they were finite,
  and the paper was cited as reproduced elsewhere. The documentation says which of the
  forces of the paper the term has: the drag on the rod body, not the couplings or the
  plunger. No result of rodlift changes.
- **Hagedorn & Brown's method is compared with the paper itself** (#233). The four
  dimensionless groups, the abscissas of the three holdup charts, the mixture viscosity
  and the gradient equation of `hagedorn_brown` and `hagedorn_brown_modified` are those
  of Hagedorn & Brown (1965), and tests now hold them against its pages. The three chart
  tables are not quite the curves of its Figs. 9, 12 and 13: with the figures the holdup
  would be 0.003 to 0.02 higher and the pressure gradient, by an estimate, about 3 %
  higher where the charts set the holdup. The *Verification* page has the comparison,
  and how well a figure can be read, under *Differences found*. The tables are not
  changed here: no result of rodlift changes.
- **Mukherjee & Brill's method is compared with the paper itself** (#235). The four
  flow-pattern transitions, the holdup equation with its 18 coefficients, the
  friction of bubble, slug and annular flow and the model of stratified flow of
  `mukherjee_brill` are those of Mukherjee & Brill (1985), and tests now hold every
  constant of the method against its pages, with the worked example of Brill &
  Mukherjee (1999, Example 4.8). Two things in stratified flow are now said where
  they were not: rodlift adds the momentum balances of the two layers in a pipe of
  any diameter, where the paper chose the balance of the gas for its tests in a
  small pipe, and the wall shear is as the paper prints it, four times that of
  single-phase flow. Both decide what the method gives in a steep descent:
  *Verification* has an example under *Modelling choices*. And with little liquid
  in a descending pipe the stratified flow of `mukherjee_brill` is not physical, a
  layer of liquid at hundreds of metres per second and a friction to match, with
  no warning: the same entry has an example, and the entry of *Scope* on the
  stratified flow of the method now points to it. The docstring said that
  horizontal flow uses the downhill holdup coefficients; it uses those of uphill
  flow, as the paper has it. No result of rodlift changes.
- **Fluid properties beside McCain's Appendix B** (#237). The equations that McCain (1990)
  gives for the charts of *The Properties of Petroleum Fluids*, and eight of its worked
  examples, were evaluated beside rodlift. The z-factor, the adjustment for CO₂ and H₂S,
  Standing's bubble point, the compressibility and the viscosity of Vazquez & Beggs, and
  the viscosities of Ng & Egbogah and of Beggs & Robinson are the same equations. The
  *Verification* page has a table of the others with the difference of each: the gas
  viscosity of Lee et al., of which two sets of constants are in print (2.4 % apart on
  average, up to 7 %); Standing's oil formation volume factor, of which there are two
  forms (0.7 % apart at most); the pseudo-critical properties of a gas (Standing's curves
  here, Sutton's in the book); and the properties of water, which rodlift takes from
  charts and from Gould's equation. No number changes.
- **Figures in the guides, drawn from their examples** (#93). *Getting started* now shows
  what its examples compute: the pressure along the well for four correlations, the
  surface and pump cards, the gearbox torque over the cycle with its two parts, and the
  inflow and outflow curves with the operating point. *Validation* shows the cards of
  Example 4.12 of Takacs (2015) beside the two loads that the handbook gives, with the
  code that computes them. The figures are not files of the repository: each one is drawn
  when the documentation is built, from the variables of the example above it, so a figure
  always shows the result of the version that the page describes. They follow the light
  and the dark scheme of the site, and the Portuguese pages have them with Portuguese
  labels.
- **Theory pages: fluid properties, and pressure gradient and traverse** (#92). Two
  pages state the equations that the library computes, with their sources, their
  assumptions, the numerical methods and their accuracy. *Fluid properties*: the
  black-oil model, the pseudo-critical properties and the compressibility factor of the
  gas with the way its equation is solved, the oil below and above the bubble point, the
  balance that gives the gravity of the free and of the dissolved gas, the water and the
  liquid of oil and water. *Pressure gradient and traverse*: the local flow from the
  rates and the fluid, the three parts of the gradient, the friction factor, the
  temperature models, how a segment is solved, how the traverse chooses its steps from
  an error estimate, and where it stops. Each page checks some of its equations against
  a result in code, and says what the model does not do. The formulas are now rendered:
  the site loaded KaTeX and never called it.
- **Theory pages: rod string and pump, and pumping unit and torque** (#92). *Rod string
  and pump* states the wave equation and what it is solved for, the staggered grid with
  its integrals over rod sections of any length, the stability limit that sets the
  number of cells, the three states of the pump chamber and the volume law of the fluid
  between the valves, the weights of the fluid load in time, the two parts of the
  damping, the rule by which a run decides that its cycle repeats, and the accuracy of
  the default grid. *Pumping unit and torque* states the Fourier series of the
  polished-rod motion, the linkage of the three geometries with its torque factor, the
  net torque at the gearbox with crank and air counterbalance, the two ways of
  balancing, the modified Goodman diagram and the critical pumping speed. Both check
  equations against a simulated card in code and say what the model leaves out.
- **Theory page: inflow and nodal analysis** (#92). The inflow relationships as
  equations (constant productivity index and Darcy's law, Vogel with Standing's flow
  efficiency, Fetkovich, the composite curve with the slope of its last part, Wiggins),
  how the operating point of a flowing well is searched and when a change of sign is
  not an intersection, and how the rate of a rod-pumped well is found at the pump
  intake, with the share of the barrel that slippage takes and the meaning of every
  status. With this page the *Theory* group covers the library.
- **The theory pages in Portuguese** (#92). The five pages of the *Theory* group have a
  Portuguese version, with the same sections, formulas and examples, and the menu of
  the Portuguese site no longer marks the group as English only.
- **What the tests would notice** (#98). A test that runs a correlation does not always
  look at its numbers. Every constant of the fluid properties and of the flow
  correlations, 3,165 numbers of equations and points of digitised charts, was changed
  by 10 % and by 1 %, one at a time, to see whether a test fails. 785 are held by a
  test that anyone can check against its source (a published example, an identity, a
  property, another package); 1,633 more by the reference data only; and for 747 no
  test fails at one of the two sizes, most of them points of a chart where no test
  looks. The *Verification* page has the numbers by module under *Constants that the
  tests hold*. No result of rodlift changes.
- **Worked examples of fluid properties** (#98). Thirty-five tests from Brill & Mukherjee
  (1999), Appendix B, and Brill & Beggs (1991), Chapter 2: Example B.1 step by step, the
  equations of Glasø, of Kartoatmodjo & Schmidt and of Beal as the monograph prints them,
  its table of the critical properties of nitrogen, carbon dioxide and hydrogen sulfide,
  and Examples 2.1 and 2.3 to 2.7. They hold 27 constants that only the reference data
  held, or no test. The *Verification* page says where an example and rodlift differ,
  and why: the constants that the monograph rounds (Kartoatmodjo & Schmidt, 0.08 % at
  most), and the pseudo-critical pressure of a sour gas, which Example 2.5 reads for the
  gravity of the whole gas and rodlift mixes from its components (z = 0.795 for 0.788).
- **Project policies** (#103). `SUPPORT.md` says where to ask, what helps and what to
  expect from a project with one maintainer; `GOVERNANCE.md` says who decides and how.
  *Scope and limitations* has a section *Supported versions*: Python 3.11 to 3.15 and
  NumPy from 1.26, when a version is dropped, and that a minimum is raised only in a
  minor release, listed under *Changed*. The contributing guide says how pull requests
  are reviewed and merged (with a merge commit, not squashed, as has been the practice)
  and adds `test/` and `refactor/` to the kinds of branch. The roadmap of the README
  and of the home page points at the milestones. `CODE_OF_CONDUCT.md` holds the
  Contributor Covenant 2.1 in full, with the e-mail address for reports.
- **A page on why rodlift exists** (#94), in English and in Portuguese: the need that it
  answers and who it is for; tables of other open-source tools for fluid properties, for
  wells and for rod pumping (what each has of the subject, licence, language and tests,
  as found on 2026-12-06 and 2026-12-09), with the reasons for a new package; the
  choices of its design and what each costs; where the project stands; and what rodlift
  does not do.

### Internal

- **Reference data that say where they come from** (#101). Each of the 44 files of
  `tests/reference/` now has, beside its source, the date on which it was generated, a
  hash of the generator and the seed of its input cases; *Validation* explains the
  fields. The files were generated again for it, and every number in them is the one that
  was there.
- **A test that failed by chance** (#214). A property test of the rod pump asked that no
  pump takes in more fluid than its stroke sweeps, in runs of one to six cycles from
  rest, where that does not hold: about one pump in 4,000 drawn at random failed it,
  and with it the checks of a pull request that had not touched the pump. It asks now
  what holds for any cycle (a pump takes in no more than its plunger rises, all the
  rises of the cycle added), and the examples found are kept. The test of the
  reference wells, which run a fixed number of cycles, no longer compares the two
  strokes.
- **Limits and jump scans for every correlation** (#97). Each method is tested against
  the Darcy–Weisbach gradient of the liquid beyond the limit at which single-phase flow
  takes over, and against the liquid alone just before it over a range of velocities,
  pipes and fluids; as both rates go to zero; and along lines of constant velocity,
  where a walk finds every jump of the gradient and compares its place and size with
  `tests/flow/pattern_jumps.json`. A change of a method that moves a jump fails a test,
  and `CONTRIBUTING.md` says how to write the file again.
- **More of the project is checked by its CI** (#99). The library is not changed.
    - *The built package.* The tests that the source distribution holds run from it
      against the installed wheel in every pull request. Those that read the
      documentation or the workflows are skipped where the source distribution has
      none, so the tests pass from it.
    - *A weekly run* with the newest NumPy, pre-releases included, and with fifty times
      the examples of every property test (`HYPOTHESIS_EXAMPLES_FACTOR`).
    - *The pre-commit hooks* run on every pull request, and the one for large files
      looks at every file and not only at one that a commit adds.
    - *The workflows* are checked by zizmor, actionlint and shellcheck, and the
      repository by the OpenSSF Scorecard.
    - *The tools.* Every workflow installs the uv that its pinned action knows,
      `pyproject.toml` asks for uv 0.7.0 or newer, and the build backend is
      `hatchling>=1.27,<2`.
    - *The documentation* loads the three files of KaTeX with integrity hashes, and the
      alias `latest` moves only to the newest release, not to a patch of an older one.
- **Benchmarks** (#100). `tests/benchmarks.py` measures the seconds of the main entry
  points (a rod-pump simulation, the pressure traverses, the two operating points, and
  fluid properties on arrays), and a weekly workflow shows each time beside the last run
  and the median of the runs before it. The tests go on guarding speed by counting work;
  the times fail nothing. On the machine of a developer in December 2026: 19 ms for a
  simulation of three cycles, 9 to 29 ms for a traverse of a 2,000 m well, 0.6 s for an
  operating point.
- **Mutation testing of the constants** (#98). `tests/mutation.py` changes each constant
  of `rodlift.pvt` and of `rodlift.flow.correlations` in a copy of the project and runs
  the tests that can notice it; `tests/mutation_record.json` lists the constants that no
  test holds. The *Mutation* workflow repeats the run every week and fails when a
  constant is held less well than the record says. `coverage` is named in the `test`
  group, and the tests have a Hypothesis profile `mutation` with fixed examples.
  *Tests* in `CONTRIBUTING.md` says how to run the tool on one module.

## [0.6.0] - 2026-12-05

The API before 1.0. No equation changed but one (laminar friction in an annulus): this
release settles how the library is called and what it returns, so that 1.0 can keep it.
Results say when they did not succeed, carry what they were computed from, print short
and turn into plain data; inputs are checked by name; warnings point at your line; a
type checker follows a number or an array through 82 functions; and a correlation or a
temperature profile of your own goes in without a fork.

**Upgrading from 0.5.0.** Two changes cannot be announced by a warning, and code written
for 0.5.0 runs on with other numbers until it is checked:

- **Arrays along a well changed direction** (#82). The arrays by depth of a
  `RodPumpResult` now start at the surface (`min_load[-1]` is the load at the pump, not
  `min_load[0]`), and the arrays of a `TraverseResult` always run from the inlet to the
  outlet, also with `start="outlet"` (the given pressure is `pressure[-1]`, not
  `pressure[0]`).
- **A value without meaning is NaN** (#83). `TraverseResult.end_pressure` of a traverse
  that stopped early, the rates and strokes of a pump that tags, and the point of a
  nodal search that found none are NaN, where they were the last number of the
  calculation or 0. Check `result.ok`, or call `result.raise_for_status()`; what the
  calculation reached is in `last_pressure`, `last_rate` and `last_intake_pressure`.

The other changes say so when they meet old code:

- **Errors.** The arrays of a result are read-only (`ValueError` on assignment: take a
  copy). An input class given text, a boolean, a list or an array for a number raises
  `InvalidInputError` by name. `torque_analysis`, `check_pumping_unit` and
  `rod_string_loading` refuse another unit, speed or rod string than those of the
  result. `rod_pump_operating_point` refuses an inflow curve whose water cut is not the
  fluid's. A `FlowState` refuses NaN for an optional field, which is now `None`.
- **Enumerations.** `FlowRegime` and `FlowPattern` have names for values (`"slug"`), not
  numbers: `str()`, `format()` and `json` of a member change, two members have no order
  (`<`, `sorted` and `max` of them raise `TypeError`), and the other uses of the numbers
  still work with a `DeprecationWarning`.
- **Warnings.** Every warning points at the line of your code that called rodlift, and
  the text of the deprecation warnings changed. `operating_point` and
  `rod_pump_operating_point` keep what the trial points said in `diagnostics` and warn
  of the point returned only.
- **Deprecations.** Fields and arguments by position where the order says nothing, and
  the renamed arguments and attributes under *Deprecated*, warn and work until 2.0. What was deprecated up
  to 0.5.0 is removed in 1.0.
- **Private names.** Twelve undocumented helpers of the flow correlations and the
  constants `G` and `P_ATM` of four modules have a leading underscore.
- **Numbers.** The discharge pressure of a rod-pumped well with a viscous liquid in
  laminar flow rises (#147), and `rod_pump_operating_point` returns another point for a
  pump that tags (#129). Nothing else was meant to change a number.

### Added

- **`ok` and `raise_for_status()` on every result that has a `status`** (#83):
  `TraverseResult`, `RodPumpResult`, `NodalResult` and `RodPumpOperatingPoint`. `ok` is
  true when the status is `"ok"`, and `raise_for_status()` raises the new
  `rodlift.exceptions.StatusError` when it is not, for code that prefers an exception to a
  check: `pressure_traverse(...).raise_for_status()`. *Scope* lists every status name
  under "Results that did not succeed"; a name means the same in every result.
- **What a tagging pump would deliver with the valve spacing it lacks** (#129):
  `RodPumpResult.respaced_liquid_rate`, `respaced_pump_stroke` and
  `respaced_effective_pump_stroke`. The simulator has run that pump since 0.4.0, when
  the plunger reaches the standing valve; its delivery is now reported. For a pump that
  does not tag they are the rate and the strokes of the pump itself.

- **`diagnostics` on `RodPumpOperatingPoint` and `NodalResult`** (#88): what the
  simulations, or the outflow curve, reported at the trial points of the search, each
  distinct `rodlift.exceptions.Diagnostic` (a category and a message) once. Only what
  concerns the point returned is issued as warnings.
- **`rodlift.flow.required_inputs(name)`** (#84): the optional fields of a `FlowState`
  that a correlation needs (`temperature`, `z` and `gas_sg` for `olujic`,
  `gas_liquid_ratio` for `fancher_brown`).

- **A rod-pump result carries what was simulated** (#80). `RodPumpResult` has the
  `crank_angle` and the `time` of every point of its cards, the `strokes_per_minute`,
  the `stroke_length`, the `motion` and the `rods`. `rod_string_loading(result)` and
  `check_pumping_unit(rating, result)` no longer need the rod string and the speed.
- **A well as one object, and the numerical options as another** (#86). `simulate` and
  `rod_pump_operating_point` accept a `RodPumpSystem` (rods, tubing, pump, motion and
  fluid) in place of the five arguments, and a `SimulationOptions`. Through the options,
  `rod_pump_operating_point` now reaches the number of cycles, the damping factor and
  the correlation and roughness of the tubing traverse, which it could not pass on.
- **`pressure_traverse(..., rates=Rates(oil=..., water=...))`** (#86), in place of
  `liquid_rate`: the stream has the water cut of the rates.
- **Results that are easy to use** (#90). Every result has `to_dict()`, plain data
  ready for `json.dumps`. A result with arrays prints in a few lines (`repr` of a
  traverse was some 10,000 characters). `TraverseResult.nodes()` and `.segments()` give
  its values as columns of one length, ready for a table.

- **Your own pressure-gradient correlation** (#79). A function of a `FlowState` that
  returns a `GradientResult` is accepted as `method=` by `pressure_gradient`,
  `pressure_traverse`, `tubing_outflow` and `discharge_pressure`, and as
  `tubing_correlation` of `SimulationOptions`. `rodlift.flow.register_correlation(name,
  function, inclination=..., required_inputs=..., segment_ends=...)` gives it a name,
  the inclinations it was made for and the inputs it needs; `unregister_correlation`
  removes it. `available_correlations()` lists the registered names after the package's
  own.
- **Your own temperature profile** (#79). `pressure_traverse(...,
  temperature_profile=f)` takes a function of the distance from the inlet (m) that
  returns the temperature (K), in place of `inlet_temperature` and
  `outlet_temperature`: a measured log, or a `TemperatureProfile` built by hand.
- **A number returns a `float` and an array returns an array, for a type checker too**
  (#89). The 82 public functions and methods that take either now say so with
  overloads, the unit converters among them, so `t: float = units.degf_to_k(180.0)` and
  `BlackOil(gor=units.scf_per_stb_to_m3_per_m3(600), ...)` pass `mypy --strict`.
  `FluidProperties` is generic: `fluid.properties(8e6, 350.0).rs` is a `float`. A class
  that overrides `BlackOil.properties` with one signature is reported by a type checker
  until it has the two overloads; nothing changes at run time.

### Changed

- **The arrays of a result are read-only** (#90). An assignment to an array of a
  `TraverseResult`, a `RodPumpResult`, a `DiagnosticResult`, a `TorqueAnalysis`, a
  `RodStringLoading` or of the `FluidProperties` of an array of states raises
  `ValueError`. Take a copy to change it: `result.pressure.copy()`.
- **A card is not analysed with another unit, speed or rod string** (#80).
  `torque_analysis` refuses a pumping unit that is not the one the result was simulated
  with; it used to accept any unit of the same stroke, and gave a peak torque that was
  off. `check_pumping_unit` takes the speed from the result, so `speed_loading_percent`
  is no longer NaN when `strokes_per_minute` is left out, and it refuses another speed.
  `rod_string_loading` refuses another rod string.
- **The inflow curve and the fluid agree on the water cut** (#86).
  `rod_pump_operating_point` refuses a `CompositeIPR` whose `water_cut` is not that of
  the fluid: nothing compared the two.

- **Warnings point at your line, and filters are left alone** (#88). Every warning of
  rodlift is now issued at the line of your code that called the library, also from
  `simulate`, `z_factor` and the other functions where it pointed into the package, so
  Python's default filter shows it once for each such line. rodlift no longer changes the
  process-wide warning filters while it works, which lost or leaked warnings when two
  threads ran calculations at once. A traverse reports what the fluid and the
  correlation said in the order in which they first said it, the stop of the traverse
  last.
- **`operating_point` keeps what the outflow curve reports instead of warning** (#88). A
  curve of your own that issued rodlift's warnings at every trial rate now leaves them,
  once each, in the `diagnostics` of the result.
- **The optional fields of `FlowState` are `None` when not given** (#84), no longer NaN:
  `temperature`, `gas_sg`, `z`, `gas_liquid_ratio`, `liquid_sg_standard` and
  `segment_length`. A NaN given for one of them is refused. A correlation that lacks an
  input says which, and how to give it: `olujic` without `temperature`, `z` and `gas_sg`
  used to report accelerated flow, the wrong cause. For the correlations of Dukler and of
  Eaton, a `segment_length` without `upstream` or `downstream`, or the reverse, is
  refused, where the acceleration term used to be zero without a word; with none of the
  three it is zero, as documented.

- **A value that has no meaning is NaN, not a number that looks like a result** (#83).
  **No warning can announce this change: check code that reads these values without
  checking the `status`.** What the calculation did reach is under a new name.

    - `TraverseResult.end_pressure` is NaN for a traverse that stopped before the end of
      the pipe (`below_atmospheric`, `out_of_correlation_domain`, `critical_flow`). It
      was the pressure where the traverse stopped, which is now `last_pressure`.
    - `RodPumpResult.liquid_rate`, `pump_displacement`, `pump_stroke` and
      `effective_pump_stroke` are NaN for a pump that tags (`pump_tagging`). They were 0.
    - `NodalResult.rate` and `pressure` are NaN when the curves were not found to meet
      (`inflow_above_outflow`, `outflow_undefined`, `discontinuous`). They were the rate
      at which the search ended, which is now `last_rate`, and the inflow pressure there.
    - `RodPumpOperatingPoint.rate`, `intake_pressure` and `bottomhole_pressure` are NaN
      when no balance was found (`not_converged`). They were those of the intake pressure
      at which the search ended, which is now `last_intake_pressure`.

- **`rod_pump_operating_point` finds the balance of a pump that tags** (#129). When the
  plunger reaches the standing valve at the intake pressures where the pump would balance
  the reservoir, the search ended at the highest pressure at which it tags, where the
  plunger passes the valve by next to nothing. It now goes on below that pressure with the
  delivery of the pump with the valve spacing that it lacks, and returns the point of
  that pump, with the status `"pump_tagging"` as before: `intake_pressure` and `rate` are
  what the well would produce with `-pump.min_valve_spacing` more `dead_space`, and that
  number is the spacing to add. The warning gives it.

- **Arrays along a well run one way: from the surface down, and from the inlet to the
  outlet** (#82). **No warning can announce this change: check code that indexes these
  arrays.**

    - `RodPumpResult.depth`, `min_load`, `max_load`, `min_stress`, `max_stress` and
      `min_effective_load` of `simulate` now start at the surface and end at the pump, as
      the rod string is described and as `diagnose` reports. They started at the pump:
      the load at the pump was `min_load[0]` and is now `min_load[-1]`.
    - The arrays of a `TraverseResult` (`distance`, `pressure`, `temperature`, `holdup`,
      `regime` and the others) now always run from the inlet of the pipe to its outlet.
      With `start="outlet"` they ran from the outlet: the given pressure was
      `pressure[0]` and is now `pressure[-1]`. A traverse from `start="inlet"` is as it
      was, and so is `end_pressure`. The new field `start` and the property `end` say
      which end is which, and a traverse that stops early holds the part of the pipe
      next to its `start`.

- **A rod string of any number of sections** (#91). `RodString` took at most four; the
  simulator and the diagnostic have no such limit, and neither has the class now.
- **An input is one number, or it is refused by name** (#91). `BlackOil(api="32")` stored
  the text, and `pressure_traverse(liquid_rate=[...])` failed with a `TypeError` from
  inside. The fields of the input classes (`BlackOil`, `PipeSection`, `RodSection`,
  `RodString`, `Tubing`, `Pump`, `SurfaceMotion`, the pumping-unit and inflow classes)
  and the rate, pressure and temperatures of `pressure_traverse` now take one finite
  real number, and text, a boolean, a list or an array raises `InvalidInputError` with
  the name of the argument. Functions that work on arrays refuse text in them, which
  NumPy would have read as numbers.
- **Sections are kept as a tuple** (#91). `RodString([...])` and `Pipe([...])` accepted a
  list and could then not be hashed; the list is now kept as a tuple. What is not a
  section is refused: `Pipe(("x",))` was accepted.

- **Flow regimes and patterns have names for values** (#85). `FlowRegime` and
  `FlowPattern` are no longer integers: `FlowRegime.SLUG.value` is `"slug"`, and
  `FlowRegime("slug")` gives the member. `str()` and `format()` of a member now give
  `FlowRegime.SLUG` where they gave `3`, and `json` no longer writes a member as a
  number: write its `value`. Two members have no order: `FlowRegime.LIQUID <
  FlowRegime.SLUG`, and `sorted` or `max` of members, raise `TypeError`, where they
  compared the numbers, with no warning first. To sort them in the order of the class,
  give `key=list(FlowRegime).index`. (This sentence was added after the release, #312.)
  The numbers still work where a warning can say so (see *Deprecated*).
- **`CONVENTIONAL_UNIT_AVERAGE` has the names of the fields of `SurfaceMotion`** (#85), so
  that `SurfaceMotion(..., **CONVENTIONAL_UNIT_AVERAGE)` works: its keys are
  `cosine_coefficients`, `sine_coefficients` and `position_offset`. The keys `"a"`,
  `"b"` and `"c0"` are still found, with a warning, but a loop over the keys gets the
  new ones.

- **Deprecation warnings say when, and point at your line** (#78). Every
  `DeprecationWarning` of rodlift now has the same text, with the release that deprecated
  the old form and the release that removes it: *"simulate(fluid_viscosity=...) is
  deprecated since rodlift 0.3.0 and will be removed in rodlift 1.0: use
  damping_viscosity=..."*. Each one points at the line of your code that used the old
  form, however many functions of rodlift lie between that line and the warning, so
  Python shows it once for each such line. The forms that are deprecated did not change;
  code that matches the text of a warning has to follow the new text.

- **What is public, in one rule** (#87). A name is public when a module lists it in its
  `__all__`, and every such name is in the API reference; *Scope* says so under
  "Stability of the API". Twelve helpers of the flow correlations that were neither
  listed nor documented now have a leading underscore, among them `eaton_group`,
  `martinelli_parameter` and `superficial_gradients` of `rodlift.flow.holdup` and
  `bubble_rise_velocity` of `rodlift.flow.correlations.orkiszewski`, and so do the
  constants `G` and `P_ATM` of four modules. Code that imported one of them has to copy
  it: they were never part of the API, and they work in the units of their papers.

### Deprecated

Each of these still works, with a `DeprecationWarning`, and will be removed in 2.0
(#81, #85).

- **Fields and arguments by position, where their order says nothing** (#81). Pass them by
  name:

    - every field of `BlackOil`, `Correlations`, `PVTTable` and `TemperatureProfile`:
      `BlackOil(api=32.0, gas_sg=0.75, gor=80.0)` and no longer `BlackOil(32.0, 0.75, 80.0)`;
    - the fields after the first two of `VogelIPR`, `FetkovichIPR`, `CompositeIPR` and
      `WigginsIPR`, and the fields after `sections` of `RodString`;
    - the pressure of the test in the `from_test` of every inflow class and the
      `pressures` of `FetkovichIPR.from_tests`, and the `water_rate` of
      `WigginsIPR.from_test`: `VogelIPR.from_test(reservoir_pressure, rate, pressure=...)`;
    - the `roughness` of `Pipe.straight` and `Pipe.vertical_well`;
    - every field of a result class (`TraverseResult`, `RodPumpResult`, `FluidProperties`,
      `GradientResult` and the others), for code that builds one itself.

- `critical_pumping_speed(unit=...)` and `check_pumping_unit(unit=...)`: use
  `geometry=...`, the word that `PumpingUnit` uses. The type alias `CriticalSpeedUnit` is
  `UnitGeometry`.
- `UnitRating.geometry` and `UnitRating.reduction`, the letters of the API designation:
  use `geometry_letter` and `reduction_letter`. `UnitRating.critical_speed_unit` is now
  `unit_geometry`.
- `tubing_outflow(bottom_temperature=...)`: use `bottomhole_temperature=...`.
- `gas_column_pressure(steps=...)` and `pump_intake_pressure(steps=...)`: use
  `segments=...`, as `pressure_traverse` does.
- `SurfaceMotion(a=..., b=..., c0=...)` and the attributes of the same names: use
  `cosine_coefficients`, `sine_coefficients` and `position_offset`.
- A `FlowRegime` or a `FlowPattern` as a number: `FlowRegime(3)`, `int(regime)`, a member
  as an index, and a comparison with an integer such as `regime == 3`. Compare with the
  member (`regime is FlowRegime.SLUG`) or use its `value`.

### Fixed

- **Laminar friction in an annulus** (#147). A viscous liquid in the annulus between the
  tubing and the rods had the friction factor of a pipe of the hydraulic diameter,
  `64/Re`. In laminar flow that of a concentric annulus is higher: 94/Re for ⅞ in rods
  in 2⅞ in tubing, 47 % more. `discharge_pressure`, and so `simulate` when no discharge
  pressure is given, now use it where one phase flows in laminar flow; the discharge
  pressure of a well with a viscous dead oil rises by that part of its friction, and
  turbulent flow and the flow of gas and liquid together are as before.
  `rodlift.flow.friction.annulus_friction_geometry` gives the factor (Brill & Mukherjee
  1999, Eqs. 2.50 and 2.52 to 2.55, after Snyder & Goldstein 1965) for a string on the
  axis or off it, and `PipeSection(inner_string_eccentricity=...)` places the string for
  a traverse of your own: 0, the default, on the axis, and 1 on the wall, where the
  friction is lower than in a pipe. `FlowState` and `moody_friction_factor` take the
  factor as `friction_geometry`. Three of the equations of the monograph are corrected,
  with the evidence in the documentation of the function.

### Internal

- **The API snapshot covers every public module** (#87): 52 modules where it had 13, with
  the types of the arguments, of the results and of the fields. A test fails when a
  public module defines a name that is neither exported nor private, or exports one that
  the API reference does not show.
- **Deprecation helpers for the API changes of 0.6.0** (#78). `rodlift._deprecate` now
  also covers a function or a class that goes away, a function, a class or a constant
  that is renamed or moved, a renamed method, a renamed field of a dataclass, and fields
  of a dataclass that become keyword-only. What 0.6.0 deprecates will be removed in 2.0.

- **Instructions and shared settings for AI agents** (#182). `AGENTS.md` gives an agent
  the rules of the project on one page: the commands that must pass, how the work is
  organised, what a change needs before it is ready, and what only a maintainer does. It
  is a summary of `CONTRIBUTING.md`, and a test fails when the two stop matching. For
  Claude Code, `.claude/settings.json` refuses the plain forms of the commands that are a
  maintainer's (merging a pull request, pushing to `main` or pushing a tag, publishing a
  release or the package, changing the settings of the repository, handling credentials)
  and starts a hook that reads every shell command for them, also where one command holds
  another, and that refuses a push or a command of `gh` which leaves to the shell what it
  does. The hook reads the usual ways of writing a command, not every one that a shell
  accepts. They catch slips; what
  protects the project is the ruleset of `main` and the approval of each release on
  GitHub. The library is unchanged.

## [0.5.0] - 2026-12-04

Traverses, flow correlations and fluid properties, after a review of each against its
sources. A traverse now chooses its own steps, the tubing above a rod pump is the
annulus around its rods, and the oil above its bubble point is compressed by the
integral of its compressibility. **Most results change**, many by less than 1 % and
some by much, and code written for 0.4.0 should expect the following:

- **Traverses.** `pressure_traverse` and `tubing_outflow` take steps from an estimate
  of their error and return it as `pressure_error`. A result no longer has 51 points,
  and they are not evenly spaced. End pressures move by tens of kPa where a change of
  flow regime fell inside one of the 50 equal segments; pass `segments` for equal
  segments as before. In a pipe with more than one inclination or diameter the
  temperatures change: the surroundings of a well follow its vertical depth, and the
  Shiu & Beggs relaxation distance the diameter of each section.
- **Rod pump.** Results computed without a `discharge_pressure` change, by much with
  free gas in the tubing (5.9 against 4.2 MPa above the pump in one example): the flow
  area above the pump was half that of the annulus. The chamber of a pump that takes in
  oil with little or no gas is stiffer, and its plunger travels further (15.0 against
  14.4 cm below its position at rest in one example), so a pump spaced for the old
  figure can tag. A default run of a pump close to gas lock can end at another cycle.
- **Fluid properties.** Undersaturated oil has another volume factor (1.2421 against
  1.2451 in the example of its entry), and an oil with little or no gas is compressed
  as a dead crude oil. With `oil_compressibility="trube"` the compressibility is lower
  by up to 11 % over most of the chart, which was traced again, and by up to 27 % at
  its start. Water carries the gas dissolved in it and is compressed below a volume
  factor of 1; the free gas of a fluid with N₂, CO₂ or H₂S is heavier; the gas-oil
  surface tension is not taken below 1 mN/m; the water viscosity no longer rises above
  463 K. A fluid of water alone (`water_cut=1`) is accepted.
- **Flow correlations.** `beggs_brill_palmer` takes the friction factor of the pipe at
  its roughness (14 % more friction at the median of its reference cases), and a slow
  flow with much liquid is segregated on its map. `beggs_brill` and
  `beggs_brill_palmer` take the holdup of a descending pipe as published, which
  changes descending flows by much. `lockhart_martinelli` (also where both phases are
  viscous), `eaton`, `pearson` and `dukler_minami` change, mostly near the liquid end
  of two-phase flow. With every method, gas with traces of liquid keeps the mass of
  its liquid.
- **Errors.** `BlackOil` refuses measured viscosities or a pour point that the chosen
  dead-oil viscosity method does not use, where it ignored them, and a gas lighter
  than the N₂, CO₂ and H₂S that it is said to contain. Several inputs that gave a wrong
  number or a raw Python error raise `InvalidInputError` (the list is under *Inputs
  that slipped through*), and three dead-oil viscosity correlations raise
  `CorrelationDomainError` at 0 °F and below, where they have no value.
- **Warnings.** There are new `CorrelationRangeWarning`s, and code that turns warnings
  into errors will meet them: a correlation used outside its pipe inclinations, the
  default dead-oil viscosity outside 294 to 419 K (a cool wellhead is enough), the
  water viscosity outside 272 to 433 K, and others that the entries name. A traverse
  gives each distinct warning once, at the line that called it.
- **Speed.** One state of the fluid takes a sixth of the time, so a traverse that
  chooses its steps is quicker than one of 50 segments was: 9 to 26 ms against 31 to
  36 ms for a 2,000 m well with three methods, and 0.5 s against 1.8 s for
  `operating_point` with such a well.

Inflow curves change in the last interval of the composite curve only. The rod-string
solver, the diagnostic model and the design checks give the numbers that they gave.

### Fixed

- **Pressure traverses chose no steps of their own** (#68). A traverse used equal
  segments (50 by default) with one gradient per segment. That is second-order accurate
  where the gradient is smooth, but most correlations change the gradient abruptly at a
  change of flow regime, and wherever that falls inside a segment the result is off by
  the jump times part of the segment. The end pressure then moves in steps as the rate
  changes: in a 2,000 m well, by up to 27 kPa between rates 2 m³/d apart with Beggs and
  Brill and by up to 400 kPa with Hasan and Kabir, steps that a nodal solver can take
  for crossings. `pressure_traverse` now chooses its steps from an error estimate of
  each step (a step against its two halves, and a test of the gradients along the step
  for a jump), with steps of centimetres around a change of regime, and returns the sum
  of the estimates as `pressure_error`. In 887 random wells over all 25 correlations the
  error of the end pressure was 0.18 of that estimate at the median and above it in two
  (by up to 18 %): 0.3 kPa at the median and 4 kPa at most, against 0.2 kPa and 79 kPa
  with 50 equal segments. The same scan of rates now varies by at most 2 kPa. A traverse that cannot
  go on (critical flow, a pressure below atmospheric, a state outside the correlation)
  now stops where that happens, not at the last segment end before it. **Results of
  traverses without `segments`, and of `tubing_outflow`, change**, by tens of kPa where
  the equal segments were wrong; a traverse takes about 2.6 times as long as with 50
  segments. Pass `segments` for equal segments as before (the reference data use them).
- **The tubing above a rod pump had half its flow area** (#69). `discharge_pressure`,
  and with it `simulate` and `rod_pump_operating_point` when no discharge pressure is
  given, described the tubing as a pipe whose diameter was the tubing inner diameter
  less the diameter of the bottom rod section. That is the hydraulic diameter, right
  for friction, but the flow area of such a pipe is about half that of the annulus
  (2⅞ in tubing, ¾ in rods), so the velocities were twice too high; and the bottom rod
  section stood for the whole string, so that 1 cm of 1½ in sinker bars under ⅞ in and
  ¾ in rods raised the discharge pressure from 6.7 to 11.0 MPa in a 1,500 m well with
  gas. The tubing is now an annulus around each rod section, with the velocities of its
  true area and the hydraulic diameter for the correlation, and the traverse chooses
  its steps. **Rod-pump results computed without a `discharge_pressure` change.** In a
  1,500 m well with 2⅞ in tubing and ¾ in rods: without gas, 14.72 to 14.71 MPa at
  5 m³/d and 15.18 to 14.85 MPa at 100 m³/d; at a gas-oil ratio of 200 m³/m³, 4.15 to
  5.88 MPa at 5 m³/d (less velocity, more liquid holdup) and 8.21 to 6.47 MPa at
  100 m³/d (less friction). A string that ends in sinker bars no longer needs a
  `discharge_pressure` of its own.
- **The oil above the bubble point was compressed less than its compressibility says**
  (#70). `BlackOil` took the volume factor above the bubble point as
  `Bob exp[co (pb − p)]`, with the compressibility `co` at the pressure itself, the form
  that Brill & Beggs (1991) and Brill & Mukherjee (1999) print for a compressibility
  that can be considered constant. The correlations give the compressibility at a
  pressure, `−(1/Bo) dBo/dp` (Trube 1957), and the slope of that form is not it: for a
  32 °API oil with 80 m³/m³ of gas (gas gravity 0.75) at 350 K and 1.5 times its bubble
  point, `oil_compressibility` was 1.527e-9 1/Pa where `bo` fell at 1.018e-9 1/Pa. The
  pump chamber, which integrates the compressibility, compressed the oil it took in
  otherwise than the fluid model did. The oil is now compressed by the integral of its
  compressibility from the bubble point (from the last row of a `PVTTable`),
  `Bo = Bob exp(−∫ co dp)`, which is `Bob (pb/p)^A` for Vazquez & Beggs' `co = A/p`;
  Trube's chart is integrated exactly. `oil_compressibility` is unchanged, and is now
  the slope of `bo`. **Results with undersaturated oil change.** That oil's Bo goes from
  1.2451 to 1.2421. For oils of 20 to 40 °API with 20 to 200 m³/m³ of gas, between 320
  and 380 K, Bo is up to 1.5 % lower (Vazquez & Beggs) or 2.9 % (Trube) at twice the
  bubble point, and up to 3.7 % or 4.5 % at five times it (below 70 MPa), and the oil
  density rises in proportion. The reference traverses change by up to 0.6 % of their
  pressure change, and rod-pump discharge pressures by up to 0.4 %. An oil with little
  gas changes most, because its compressibility is integrated from near atmospheric
  pressure, where Vazquez & Beggs' `A/p` is large: a 1,500 m tubing traverse of a
  30 °API oil with almost no gas ends 2.5 % higher at 380 K (0.6 % at 340 K, and at
  most 0.2 % with 20 m³/m³ of gas). Such oils now have a compressibility of their own
  at low pressure (#124, below).
- **An oil with little or no gas was compressed as no oil is** (#124). The
  oil-compressibility correlations were fitted to oils with gas, above a lowest
  pressure: 126 psig for Vazquez & Beggs, a pseudo-reduced pressure of 1 for Trube. An
  oil with little gas has its bubble point near atmospheric pressure, where Vazquez &
  Beggs' `co = A/p` is far above the compressibility of a dead crude oil (1.9e-7
  against 1.1e-9 1/Pa for a 30 °API oil at 380 K): from there to 20 MPa that oil lost
  9.6 % of its volume, to a Bo of 0.978. An oil without gas (`gor=0`) had a constant
  volume instead, `Bo = 1`, without thermal expansion, while the pump chamber
  compressed it with Vazquez & Beggs' fit evaluated with no gas and a gas gravity of
  zero (1.0e-8 1/Pa at 1.5 MPa and 340 K). A trace of gas changed the results: at
  380 K and 1.5 MPa the oil density went from 875.3 to 851.5 kg/m³, and the rate of
  the example of `simulate` from 26.25 to 25.89 m³/d. The compressibility of a
  gas-free crude oil from API MPMS Chapter 11.2.1, new as
  `rodlift.pvt.oil.dead_oil_compressibility`, is now joined to the correlation,
  linearly in the bubble point from atmospheric pressure (all dead oil) to the
  correlation's lowest pressure (all correlation). An oil without gas is the limit of
  one whose gas goes to zero: its bubble point is atmospheric pressure, its volume there
  that of the oil-FVF correlation without gas (the thermal expansion of a dead crude
  oil, within 2.6 % of API MPMS Chapter 11.1 with the default correlation), and above
  it the oil is compressed as a dead crude oil. The pump chamber compresses its oil
  with the integral of the fluid model, Trube's chart included, which it took by the
  trapezoidal rule. **Results with gas-free and gas-poor oil change**; those with oils
  whose bubble point is above the correlation's lowest pressure do not. The 30 °API
  oil with almost no gas loses 2.2 % of its volume up to 20 MPa at 380 K; with or
  without its trace of gas, its density at 1.5 MPa is 809.8 kg/m³, and the rate of the
  `simulate` example 25.21 m³/d (26.04 at 340 K, against 26.60 for the gas-free oil).
  The liquid of a gas-free oil with 40 % water is compressed in the pump chamber by
  0.7 % between 1.5 and 11 MPa at 340 K, no longer by 2 %. The chamber is stiffer, and
  the plunger travels further: 15.0 cm below its position at rest in a 1,500 m well
  at 12 strokes/min, against 14.4 cm, so a pump spaced for the old figure can now tag.
- **The surroundings of a deviated well cooled along its measured length** (#71).
  `pressure_traverse` interpolated the temperature of the surroundings along the pipe,
  between the temperatures given for its two ends. A geothermal profile is linear in
  vertical depth (Brill & Mukherjee 1999, Eq. 2.104): in a well of 1,500 m at 30° from
  the horizontal and then 1,000 m vertical, from 80 to 30 °C, the surroundings at the
  change of inclination are at 58.6 °C, and were taken at 50.0 °C. The horizontal part
  of a well cooled along its length (by 16 K over a 1,000 m lateral at the bottom of a
  well 3,100 m long), and a flowline after the wellhead shared the gradient of the
  well (51 °C at the wellhead of a 2,000 m well with 1,500 m of line, for a surface at
  30 °C). The Shiu & Beggs relaxation distance, in turn, took its diameter from the
  first section of the pipe alone: 2 m of 0.1 m pipe under 1,998 m of 0.062 m tubing
  lowered the wellhead temperature by 2.0 K at 300 m³/d. The surroundings of a well now
  follow its elevation, and with `temperature_model="shiu_beggs"` the fluid follows
  Ramey's solution in each section (Shiu & Beggs 1980, Eq. 2), with the relaxation
  distance of that section's diameter. A pipe counts as a well when its net rise is at
  least half of the height it travels, up and down. A level pipe, and a line over
  hills, keep the profile along their length, and their fluid is at the temperature of
  the surroundings with either model; before, a line over hills got the well's
  relaxation for any net rise, however small, and none without one. **Results change
  for pipes with more than one inclination or diameter.** With the fluid, rate and
  method of the `pressure_traverse` example (300 m³/d, 1.5 MPa at the wellhead), the
  bottomhole pressure of the deviated well above goes from 12.63 to 12.42 MPa, and
  with the Shiu & Beggs model its wellhead temperature from 48.6 to 52.4 °C. A pipe of
  one straight section is unchanged to the last bit, and the tubing above a rod pump,
  vertical and of one size, to 1e-11.
- **A Trube warning pointed one call too far up** (#149). `oil_compressibility` with
  `method="trube"` attributed its warning about a pseudo-critical pressure clamped to
  the end of the chart to the caller of the code that called it. It now points at the
  call, as Trube's other warning does.
- **Measured viscosities and a pour point were ignored without a word** (#137).
  `BlackOil` takes measured dead-oil viscosities (`viscosity_reference`) and a pour
  point (`pour_point`), but only three dead-oil viscosity methods use them, and the
  method is chosen elsewhere, in `correlations`. With the default method the data were
  accepted and ignored: a fluid given 0.1 Pa·s measured at 350 K returned the
  correlation's 0.0038 Pa·s. `BlackOil` now raises `InvalidInputError` when the data do
  not match the method: measured points with a method other than `"astm_d341"` (two
  points) or `"singh"` (one point), a pour point with a method other than
  `"egbogah_ng_pour_point"`, the wrong number of points, or a method without the data
  it needs (reported when the fluid is built, no longer at the first property call).
  The message names the method to choose. **Code that passed such data and got the
  correlation's value now fails**: choose the method, or leave the data out. The points
  themselves are checked too (positive, finite, at different temperatures).

- **Inputs that slipped through** (#138). Each of these now raises
  `InvalidInputError` where it gave a wrong number or a raw Python error:
    - `free_gas_fraction` and `surface_liquid_rate` with a `gas_separation_efficiency`
      outside 0 to 1 (2.0 gave a free-gas fraction of 1.34 and a negative rate);
    - a `PVTTable` with NaN, negative or zero values in its columns or bubble point;
    - `BlackOil.properties` with a negative pressure or temperature (NaN properties);
    - `optimum_counterbalance` with an unknown `criterion` (taken for `"equal_peaks"`);
    - rods that do not fit in the tubing (`simulate`, `discharge_pressure`: the message
      was about a negative section diameter);
    - a `PipeSection` whose roughness is not smaller than its diameter;
    - a `FlowState` whose `vso` and `vsw` do not add up to `vsl`;
    - a polished-rod motion without travel (`ZeroDivisionError` in `simulate`);
    - counts that are not integers: `points_per_cycle`, `cycles`, `resample`,
      `fourier_terms`, `position_harmonics`, `points` and `segments` (a `TypeError` for
      some, silently accepted for others). A whole float such as `200.0` is refused too.
- **Oil-water holdup of a liquid at rest.** `in_situ_water_holdup` and
  `liquid_mixture_density` with the method `"mukhopadhyay"` raised `ZeroDivisionError`
  for a velocity of zero; they now return the input water fraction.
- **The units warning named the wrong value** (#138). For an array it reported the
  smallest element, not the one outside the range ("pressure = 1e+06 Pa is outside
  5000-1e+09 Pa"); it now reports the first value that is outside.

- **A traverse far outside the fluid model ended in "vsg must be finite"** (#123). A
  gas-free, very viscous oil pumped up a narrow annulus can need hundreds of MPa (its
  viscosity grows with the pressure, and the pressure with the viscosity). Near 1 GPa
  the gas z-factor has no solution, and the free-gas rate of a fluid without gas was
  computed as zero times a NaN volume factor. Now no free gas stays none, and a
  traverse that reaches a pressure at which the fluid model gives no finite properties
  stops there with the status `"out_of_correlation_domain"` and a warning that names
  the pressure. `discharge_pressure` and `simulate` then raise an `InvalidInputError`
  that says where the traverse stopped and why.
- **One irregular cycle could end a run far from its periodic cycle** (#153). Since
  0.4.0 the default run of `simulate` stops when its cycle changed by less than 0.1 %
  and the cycles to come would add less than 0.1 % more, if the changes went on
  shrinking as they do. "As they do" was the ratio of the last change to the one before
  it, and the changes of a pump close to gas lock do not shrink evenly: the drift of the
  run slows down at once in the cycle in which the opening of a valve moves to another
  time step, and the surface loads can change by twice the trend in the cycle in which
  a steep part of the card does. One such ratio ended the run. In a 1,830 m well with
  much free gas and 26.5 cm between the valves the run stopped at cycle 17 with the
  rate 0.36 % low; with 26.2 cm at cycle 36, with the rate 5.5 % low and the effective
  stroke short by 4.8 % of the polished-rod stroke, and no warning. The run now takes
  the slowest ratio of its last five cycles. Of 1,001 dead spaces between 26 and 27 cm
  in that well, 33 runs stopped more than twice the tolerance from the periodic cycle
  and 11 more than five times; now none does (the worst is 1.7 times). Of 4,000 random
  wells, 14 stopped more than 1.1 times the tolerance away, the worst 4.8 times; now 4,
  the worst 1.3 times. **Results of default runs of pumps close to gas lock change**,
  and more of them reach 100 cycles and give the `ConvergenceWarning`: 24 of the 1,001,
  of which 17 are not periodic by then, where 7 did. Runs that settle fast are not made
  longer: of the random wells 84 % take the same number of cycles and 9 % one more, 6 %
  more cycles in all. A pump within about 0.1 % of the dead space at which it starts to
  tag can still stop near a cycle that it would leave (#160), and a few runs never
  become periodic because the valves open and close at whole time steps (#159).
- **The valve spacing took no part in ending the run of a pump that does not tag**
  (#158). From one cycle to the next the default run compared the lowest point of the
  bottom of the pump chamber, which is zero for a plunger that stays clear of the
  standing valve, where the smallest valve spacing was meant and documented. It now
  compares the smallest valve spacing. No run of the 7,300 examined stops at another
  cycle for it.
- **A PVT table with rows above its bubble point: the compressibility reported, and the
  pump chamber, did not follow those rows** (#150). Between the bubble point and the
  last row Bo is the table's, but `FluidProperties.oil_compressibility` was the
  correlation's value, and the pump chamber compressed the oil with the correlation
  from the intake. A table with 1.30 at its bubble point (10 MPa) and 1.29 at 15 MPa
  has 1.296 at 12 MPa and falls there at 1.54e-9 1/Pa, where 2.65e-9 1/Pa was
  reported. The compressibility there is now the slope of the table, −(1/Bo) dBo/dp of
  the interpolated Bo, so it is the slope of `bo` at every pressure above the bubble
  point; the range warnings of the compressibility correlation are given only for
  pressures beyond the last row, where it is used. The chamber of a pump whose intake
  is between the bubble point and the last row follows the volume factor of the fluid
  model. **Results of `simulate` change for a fluid with such a table and such an
  intake**: with rows that fall by 1.0e-9 of the bubble-point Bo per pascal, an intake
  of 8 MPa and a discharge pressure of 16 MPa, the oil is compressed by 0.80 % where
  it was by 1.26 %; in a 1,500 m well the rate is 0.09 % higher and the peak
  polished-rod load 0.4 % higher. Fluids without a table, tables that end at their
  bubble point and intakes below the bubble point give the same results. A table whose
  Bo rises with pressure above its bubble point (rows that are not those of an
  undersaturated oil, or no row at the bubble point, where Bo is then interpolated
  across its peak) is now reported with a `RodliftWarning` when it is created; it is
  used as given, with a negative compressibility where Bo rises.
- **Trube's compressibility chart was read up to 13 % too high** (#152). The table that
  holds Fig. 1 of Trube (1957), the pseudo-reduced compressibility of an undersaturated
  oil against its pseudo-reduced pressure, lay above the printed lines: by up to 8 % up
  to a pseudo-reduced pressure of 7, and by 4 to 13 % from 8 on, where the lines of the
  chart are straight (a constant product c_r p_r, the paper's Eq. 12) and the table
  was not. Its first node was at a pseudo-reduced pressure of 1.56, although the chart
  starts at 1, where the extrapolated table was 4 to 30 % above the lines. The nine
  lines were traced again on the paper's chart and are read at 15 pressures from 1 to
  40, within about 2 % of the print. On the straight part of the line of Trube's
  Example 1 the product is now 0.047 to 0.050, where he reads 0.047 and the table had
  up to 0.055; his readings in Example 2 are reproduced within 4 %, as before.
  **Results with `oil_compressibility="trube"` change**: from 1.56 times the
  pseudo-critical pressure up, the compressibility is lower by up to 11 % (by 7 % in
  the median of the reference cases), and below that by up to 27 %; only where the
  lines of the highest temperatures are continued above the top of the chart is it up
  to 5 % higher. A 40 °API oil with 150 m³/m³ of gas at 370 K has 4 % less at its
  bubble point (20.6 MPa) and 10 % less at twice that pressure, where its volume factor
  is 0.4 % higher; a 30 °API oil with 80 m³/m³ at 350 K has 1 and 8 % less, and a volume
  factor 0.07 % higher. The pressures of the reference traverses that cross
  undersaturated oil move by up to 0.1 %, and a pump that takes its oil in above the
  bubble point, at 8 MPa, and discharges at 16 MPa keeps its rate and peak load within
  0.05 %. The default method (Vazquez & Beggs) is not affected. The *Verification* page
  now states the accuracy of the method against the compressibilities measured in the
  paper's two examples: within 20 %.
- **Fluid properties: limits that did not hold and a mass that was missing** (#74).
  Smaller corrections of `BlackOil` and of the property functions under it:
    - **Free gas of a fluid with N₂, CO₂ or H₂S.** The gas that an oil gives off first is
      its lightest, and its gravity was limited to 0.56, that of methane, whatever the
      gas contained. The free gas has the non-hydrocarbon fractions of the produced gas,
      so its hydrocarbons were taken lighter than methane: 0.48 with 2 % N₂, 5 % CO₂ and
      3 % H₂S, and 0.15 with 30 % CO₂. The limit is now methane with those components,
      0.56 (1 − Σy) + 0.967 y_N₂ + 1.52 y_CO₂ + 1.18 y_H₂S (0.635 and 0.848 for these two
      gases). A produced gas that is itself lighter than the limit is not split into a
      lighter and a heavier part: both have its gravity. Where the water holds all the
      gas that the oil has given off, none is free, and both gravities are those of the
      produced gas, as above the bubble point (the free gas, of which there is none, was
      reported with 0.56).
    - **A gas that cannot be.** `gas_sg` is the gravity of the whole gas, with its
      non-hydrocarbon components. A gas of 0.56 with 50 % CO₂, which alone weighs 0.76,
      was accepted (z = 0.986 at 5 MPa and 350 K); it now raises `InvalidInputError`. A
      gas whose hydrocarbons would be lighter than methane (0.56 with 30 % CO₂ leaves
      0.15 for them) is reported with a `CorrelationRangeWarning`: once when a fluid that
      produces gas is created, and by `z_factor`, `pseudo_critical_properties`,
      `gas_column_pressure` and `pump_intake_pressure`.
    - **A state without a pressure or a temperature.** For a NaN pressure
      `BlackOil.properties` gave NaN in some fields and numbers in others (the producing
      GOR as Rs, a viscosity of the oil, the gas gravities), with a warning that the
      z-factor had not converged. Every field of such a state is now NaN, nothing is
      warned, and the other states of the same call are not affected; a state that is
      impossible (a negative pressure) is still refused. `z_factor` gives NaN there
      without the warning, and `live_oil_viscosity` and `undersaturated_oil_viscosity`,
      which returned the viscosity they were given, give NaN.
    - **Water carries the gas dissolved in it.** The gas that the water holds was taken
      from the free gas, but its mass was not added to the water: the fluid in situ
      weighed up to 0.14 % less than what was produced (40 °API, 300 m³/m³, half water).
      The water density now includes it, as the oil density does, and the mass is
      conserved to round-off (at 20 MPa and 350 K: 1,054.3 kg/m³ where it was 1,052.4).
    - **The water volume factor is not limited to 1.** Gould's equation was cut off at 1,
      so cold water was not compressed at all: at 80 °F the limit acted from 841 psia up.
      It is now used as it is written: 0.989 at 80 °F and 4,000 psia, and 0.99995 at
      standard conditions, where it was 1.
    - **`water_gas_solubility` is never negative.** Below atmospheric pressure, where
      its chart starts with no gas, the extrapolation gave a negative solubility
      (−0.0098 m³/m³ at 50 kPa and 350 K); it is zero there.
    - **`water_cut = 1` is accepted.** A fluid of water alone had to be written as water
      with a trace of oil. `BlackOil.properties`, the pump chamber, `simulate` and
      `pressure_traverse` now take it: the results are those of the trace of oil (within
      1e-8), no gas is produced (the GOR counts the gas of the oil), and nothing is
      warned about an oil that is not there.
    - **Beggs and Robinson's dead-oil viscosity outside its data.** The correlation, the
      default, was fitted between 70 and 295 °F, and below that it rises steeply: at
      60 °F a 30 °API oil has 189 mPa·s, nine times what the other correlations give
      (Beal 21, Glasø 20, Egbogah and Ng 18), and a 15 °API oil at 10 °C has 460 Pa·s.
      It now warns (`CorrelationRangeWarning`) outside 70 to 295 °F, 294.3 to 419.3 K.
      The three correlations written in °F (this one, Glasø's and Egbogah and Ng's) have
      no finite value at 0 °F (−17.8 °C) and below, this one up to about 2 °F: they
      returned NaN or infinity there, with a NumPy warning, and now raise
      `CorrelationDomainError`, which stops a traverse with the status
      `"out_of_correlation_domain"`.
    - **Gas-oil surface tension at high pressure.** Baker and Swerdloff's chart of the
      reduction by dissolved gas ends at 2,800 psia, with 12 % of the dead-oil value.
      Beyond it the percentage was continued along the last segment of the chart, down
      to 2 % (0.5 to 0.7 mN/m, from 3,550 psia up). The tension is now not taken below
      1 mN/m, which it reaches at about 3,400 psia (24 MPa): gas and oil approach
      miscibility there, and the measurements reproduced by Brill and Beggs (1991) show
      about 1 mN/m at 3,000 psia.
    - **A traverse says once what the fluid reports.** A warning of the fluid model was
      repeated for every state that a traverse evaluated (159 times for a line that
      cools below 70 °F, with the new warning above), and pointed into the package.
      `pressure_traverse` now issues each distinct one once, at the line that called it.

    **Results change** for fluids with inert gases, for fluids with water, for
    pressures above 24 MPa, and warnings appear where there were none:

    - *Inert gases.* For a 35 °API oil with 150 m³/m³ of a 0.75 gas with 2 % N₂, 5 % CO₂
      and 3 % H₂S, at 350 K and 0.8 of its bubble point, the free gas has a gravity of
      0.635 (0.56 before), a z-factor of 0.893 (0.925) and a density of 125.1 kg/m³
      (106.5: 17 % more). The bottomhole pressure of a 2,000 m well with that fluid
      (100 m³/d, 8 MPa at the wellhead) rises by 0.2 to 0.4 % with three correlations.
      The gas of a fluid without these components, of gravity 0.56 or more, is as before.
    - *Water.* The pressures of a traverse with water rise by a few hundredths of a
      percent (14.354 → 14.359 MPa at the bottom of the documented 2,000 m well with
      30 % water), and by more where cold water is under pressure: 0.5 % for 3,000 m of
      water at 290 to 310 K. In the reference cases with water the traverse pressures
      move by 0.01 % in the median and 0.07 % at most; in the pump cases the discharge
      pressure rises by up to 0.18 %, the liquid rate falls by up to 0.26 %, the peak
      loads along the rod string move by −0.04 to +0.11 % and the minimum loads by up to
      44 N.
    - *Pressures above 24 MPa.* The gas-oil surface tension is 1 mN/m there, up to 88 %
      more than before. Of seven correlations in a 4,000 m well with 12 MPa at the
      wellhead, the bottomhole pressure moved with Duns and Ros (−0.26 %) and with Aziz
      et al. (+0.01 %).
    - *New warnings and errors.* A fluid with the default dead-oil viscosity that is
      evaluated below 21.1 °C (standard temperature, a cool wellhead or flowline) or
      above 146.1 °C now warns; `simulate`, `discharge_pressure` and `pressure_traverse`
      say it once. If the oil is that cold, choose another correlation
      (`Correlations(dead_oil_viscosity="beal")`) or give measured viscosities
      (`"astm_d341"`, `"singh"`). The values are unchanged. Compositions refused or
      reported are described above.

- **An oil with gas was less compressible than the same oil without it** (#154).
  Vazquez & Beggs' compressibility, `co = A/p`, has a negative `A` for a cool heavy
  oil with little gas, outside its data. `oil_compressibility` returns that value with
  a warning; `BlackOil` and the pump chamber took it as zero. An oil without gas has
  the compressibility of a dead crude oil (#124), so such an oil got stiffer as gas
  was added: at 15 °API, a gas gravity of 0.7, 290 K and 20 MPa it had 5.5e-10 1/Pa
  without gas, 1.4e-10 with 2 m³/m³, nothing at all from 3.5 to 35 m³/m³ (an
  incompressible oil) and 3.4e-10 with 60 m³/m³, where the fit is positive again. Gas
  in solution makes an oil more compressible, not less. Both correlations also fall
  with pressure, about as 1/p, and pass below the gas-free oil inside the pressures of
  their data; McCain (1991) finds Vazquez & Beggs' values "generally low, by as much
  as 50% at high pressures". The compressibility of an undersaturated oil is now not
  taken below that of its gas-free oil, `dead_oil_compressibility` (API MPMS Chapter
  11.2.1): `co = (1 − w) c_dead + w max(c, c_dead)`, with the weight `w` of #124. The
  integral that gives Bo is exact across the pressure at which the correlation meets
  the gas-free value, for `A/p` and for Trube's chart, and the compressibility
  reported is still the slope of `bo`. `oil_compressibility` returns the correlation's
  own value, as before, and the pump chamber follows the fluid model. Two published
  sets of measured densities support the choice (`docs/verification.md`): a 19 °API
  oil with 96 to 207 scf/STB of methane at 80 °F (Sharma 1990) is 24 to 36 % more
  compressible than the gas-free value, and the correlation alone gave 0 to 31 % of
  its measured compression; a gas-free bitumen of 1,018 kg/m³ (Saryazdi 2012), far
  beyond the densities of the standard's data, has the compressibility of its
  equation within −1.1 to +5.5 %. The gas-free value does not depend on the pressure,
  although that of a dead crude oil falls by about 12 % up to 20 MPa and 21 % up to
  40 MPa: a limit that is now documented (`docs/scope.md`; #163). **Results with
  undersaturated oil change** where the correlation's value was below that of the
  gas-free oil:
    - *Cool heavy oils.* That 15 °API oil with 3.5 m³/m³ of gas loses 1.0 % of its volume
      from its bubble point to 20 MPa, and none before. A 1,500 m well with it at 290 to
      300 K ends 0.3 % higher (19.03 → 19.09 MPa with 2 MPa at the wellhead; 22.67 →
      22.74 MPa with 20 m³/m³ of gas and 8 MPa). In the pump chamber the oil is
      compressed by 0.5 % between 1.5 and 11 MPa, where the plunger stood still while
      the load passed between the tubing and the rods: in a 1,500 m well the liquid rate
      rises by 0.08 %, the peak polished-rod load falls by 0.3 % and the minimum load by
      1.0 %.
    - *High pressures.* Vazquez & Beggs' correlation passes the gas-free value at about
      twice the bubble point (2.1 to 2.5 times for six oils of 22 to 45 °API), Trube's
      chart at 1.7 to 3.7 times. A 30 °API oil with 500 scf/STB of gas at 180 °F
      (bubble point 16.9 MPa) is as before up to 37 MPa; its Bo is 0.18 % lower at
      50 MPa, 0.5 % at 60 MPa and 1.4 % at 80 MPa. A 22 °API oil with 200 scf/STB at
      150 °F (bubble point 9.8 MPa) changes from 21 MPa on: 0.13 % at 30 MPa and 0.44 %
      at 40 MPa, and the bottomhole pressure of a 4,000 m well with it and 12 MPa at the
      wellhead rises by 0.10 % (45.98 → 46.03 MPa). The documented 2,000 m well is
      unchanged.
    - *Pump runs with oil taken in above its bubble point.* The chamber of a 30 °API oil
      with 5 m³/m³ of gas is compressed by 1.64 % between 1.5 and 11 MPa (1.62 % before),
      and the liquid rate of a 1,500 m well changes by 0.01 %.
    - *The warning* of a negative fit now ends with "BlackOil does not take it below
      that of the gas-free oil". The comparisons with the reference implementation,
      which takes the correlation as zero where it is negative, are made with that law
      and are unchanged.
- **Lockhart & Martinelli: the multiplier for viscous liquid with viscous gas** (#164).
  The liquid multiplier `φ_L(X)` is read from four fits, one for each combination of
  viscous and turbulent phases. One coefficient of the fit for two viscous phases had
  the wrong sign, so that this fit agreed with the chart near `X = 1` only: it gave
  377 at `X = 0.01` and 3.9 at `X = 100`, where the chart (Brill & Beggs 1991,
  Fig. 4.7) has about 105 and 1.1. A multiplier cannot rise again as its own phase is
  left alone in the pipe, as that one did. With the coefficient negative, as in the
  other three fits, the fit gives 105 and 1.09.
    - *Both phases viscous* (superficial Reynolds numbers up to 1,000). The friction
      gradient, `φ_L²` times that of the liquid alone, was 17 % too high at `X = 0.1` and
      at `X = 10`, 1.8 times too high at `X = 0.04` and 13 times at `X = 0.01`.
    - *Range of the fits.* Because of that fit, the three curves other than
      turbulent-turbulent were evaluated only up to `X = 10` and held there. The chart
      draws all four curves from 0.01 to 100, and the four fits are now evaluated over
      that range. For one viscous and one turbulent phase with `X` between 10 and 100
      the friction gradient is lower than before, by up to 55 % at `X = 100` (`φ_L²` 1.2
      where 2.6 to 2.8 was held).
    - The reference data of the method are regenerated with the same fits: 9 of its 300
      cases change, by 15 to 55 %.
- **Friction charts that end before single-phase flow: Lockhart & Martinelli and
  Eaton** (#73). A flow with a no-slip liquid fraction of at least 0.999 is computed as
  single-phase liquid, whatever the correlation. The charts of these two pipeline
  methods end before that, the end of each chart was held, and a traverse that crossed
  the bubble point saw the friction gradient jump.
    - *Lockhart & Martinelli.* Beyond the chart (`X` from 0.01 to 100) the liquid
      multiplier is now continued towards 1 with the form that Chisholm (1967) derived
      for these curves, `φ_L² = 1 + C/X + 1/X²`, with the constant that meets each fit at
      the end of the chart. The friction gradient is then
      `(dp/dL)_L + C sqrt[(dp/dL)_L (dp/dL)_g] + (dp/dL)_g`: that of the liquid alone as
      the gas vanishes, and that of the gas alone as the liquid vanishes, where it used
      to vanish with the liquid. Where single-phase flow takes over, the friction
      gradient was 2.6 to 2.8 times that of the liquid in four example flows (1.2 times
      after the correction above), and is now 1 to 3 % above it. In a level line of 8 km
      that crosses the bubble point the friction gradient went from 372 to 1,035 Pa/m at
      once and now rises smoothly from 372 Pa/m; the friction loss of the line falls from
      3.95 to 3.79 MPa. The warning outside the chart stays, with a new text.
    - *Eaton, below its friction chart.* With too little gas for the chart (an abscissa
      under 4,000) its first point was held: a friction factor of 7, where a Moody factor
      is 0.02 to 0.03, down to single-phase liquid. The friction factor there is now that
      of the homogeneous mixture, the Moody factor at the no-slip Reynolds number, which
      meets that of the liquid. In two of the four example flows the friction gradient
      where single-phase flow takes over was 5.8 and 338 times that of the liquid, and
      is now within 0.1 % of it.
    - *Eaton, on its friction chart: the jump stays, with a warning.* The chart has no
      limit of liquid alone. On its straight line, up to an abscissa of 7×10⁴, the
      friction factor falls from 7 to 0.07; Brill & Beggs (1991, pp. 4-35 and 4-37)
      report that this line is probably incorrect and that the correlation gives an
      extremely large friction factor as single-phase liquid is approached. rodlift
      takes the chart as it is drawn, and now says so: a state on the straight line
      gives a `CorrelationRangeWarning`. A traverse still sees the jump where the chart
      begins. In a 2,000 m well the friction gradient went from 13 to 3,720 Pa/m at the
      bubble point; it now stays at 13 Pa/m there and reaches 3,600 Pa/m 5 m further,
      where the abscissa passes 4,000 (end pressure 4.256 MPa, 4.249 before). In the
      level line above the chart applies from the bubble point on, and the friction
      gradient goes from 372 to 9,200 Pa/m as before. With little gas, choose another
      method.
    - The reference data are regenerated with the same rules: 18 of the 300 Lockhart &
      Martinelli cases change, by 0.3 to 18 %, and 2 of the 300 Eaton cases, where the
      friction gradient is now 1 % of what it was.
    - The other methods that do not meet the single-phase gradient there are listed in
      `docs/scope.md`, with what was measured (#165).
- **Beggs & Brill with the revised flow-pattern map: a slow flow with much liquid is
  segregated** (#76). On the revised map a flow is segregated when its no-slip liquid
  fraction is at least 0.01 and its Froude number is below the limit `L2` (Brill &
  Beggs 1991, p. 3-58; Brill & Mukherjee 1999, p. 42). `beggs_brill_palmer` also
  required a liquid fraction of at most 0.15, which neither book has: `L2` is 0.1
  there, the lowest Froude number of the drawn map, and slower flows with more liquid
  lie below its frame. Such a flow, slower than 0.27 m/s in a 75.9 mm tubing, fell to
  the rule of the transition region with a weight of the segregated holdup above 1,
  up to 1.07. It is now segregated. Over a grid of such flows the holdup is up to
  3.9 % lower and the total gradient in upward flow up to 3.8 % lower, and the
  reported regime is `STRATIFIED` where it was `TRANSITION`. One of the 300 reference
  cases of the method changes (holdup 0.841 to 0.835); the reference traverses do not.
  `beggs_brill`, with the original map, is not affected.
    - *The gas end of the single-phase rule: measured, not changed.* Below a no-slip
      liquid fraction of 0.001 the gradient is that of the gas alone. The liquid that is
      left out is at most 0.1 % of the volume, but 2 % of the mass flux at 5 MPa, 9 % at
      1 MPa, 34 % at 0.2 MPa and half of it at atmospheric pressure. It is the smaller
      part of the step there: just above the limit the median of the 25 methods gave 1.2
      to 1.7 times the gradient of the gas alone in a vertical pipe at 5 MPa and 10 to 31
      times at 0.2 MPa, mostly for the liquid that the methods hold back. `docs/scope.md`
      now says so, and the rule itself is the subject of #166.
    - *Also found.* `beggs_brill_palmer` applies the holdup factors of Payne et al.
      (1979), not their friction factor for rough pipes: its documentation now says so,
      and what to do about it is the subject of #167.
- **Inflow curves: the last interval of the composite curve, and a fit to a test below
  Standing's curve** (#75).
    - *`CompositeIPR.slope`.* Beyond the maximum oil rate the composite curve is a
      straight line with the slope of the curve where it ends. That slope was taken as
      Takacs' Eq. 2.59 gives it, as a secant of the curve over the last 0.1 % of the
      maximum oil rate. The secant is lower than the slope of the curve: by 1 to 2 % in a
      reservoir at or below its bubble point, and by more the further the reservoir
      pressure is above it, 8 % in its oil term at three times the bubble point and 21 %
      at ten times. With a bubble point under 1/556 of the reservoir pressure the secant
      reaches across the bubble point (with 30 % of water it is a fifth of the slope at
      1/1,000). The slope is now that of the curve, `(f_w + 9 f_o)/J`, and the slope of
      the composite curve has no jump at the maximum oil rate. In Takacs' Example 2.15
      it is 8.40 psi/bpd where the book prints 8.22, and the pressure at 820 bpd is
      252 psi where it prints 256. The maximum liquid rate is up to 0.33 % lower, and a
      pressure of the last interval lower by up to 0.65 % of the reservoir pressure.
    - *`VogelIPR.from_test` with a flow efficiency above 1.* Standing's curve for a flow
      efficiency `FE` above 1 ends at a flowing pressure of `1 − 1/FE` of the reservoir
      pressure, and below it the rate is held at its maximum. A test taken there was
      fitted without a word: the fitted maximum rate is then the test rate, whatever the
      test pressure. The fit now gives a `CorrelationRangeWarning`. Harrison's extension
      of the curves to those pressures was considered and is not implemented: it is an
      unpublished work, which Lekia & Evans (1990) report to underpredict the rates. A
      curve for a stimulated well below the end of Standing's is the subject of #168.
- **Water viscosity rose with temperature above 463 K** (#162). The water viscosity is
  the fit that Brill & Beggs (1991) made of the average curve of Van Wingen's chart,
  `μ = exp(1.003 − 1.479·10⁻² T + 1.982·10⁻⁵ T²)` cP with T in °F. Its exponent is a
  parabola with its minimum at 373.1 °F (462.7 K, 189.5 °C), so above that temperature
  the viscosity of water rose as it got hotter, to 0.28 mPa·s at 550 K and 0.58 mPa·s
  at 600 K, without a warning. It is now held at the minimum of the fit, 0.173 mPa·s
  for pure water, from that temperature up, and a temperature outside the points of
  the chart, about 30 to 320 °F (272.0 to 433.2 K), gives a `CorrelationRangeWarning`.
  A fluid without water says nothing, and a traverse says it once. Hot water is
  thinner than the held value (about 0.12 mPa·s at 373 °F on the chart of Matthews &
  Russell), and *Scope* now says that the fluid model is not made for thermal wells.
  **Results change above 462.7 K only**: the water viscosity is 2 % lower at 480 K,
  9 % at 500 K, 39 % at 550 K and 70 % at 600 K. The friction loss of a level line of
  5 km with water at 550 K falls by 2 %, and the bottomhole pressure of a 2,000 m well
  with water at 480 to 520 K by 0.015 %. **New warnings**: a fluid with water that is
  evaluated below 272.0 K or above 433.2 K.
- **Beggs & Brill held the holdup of a descending pipe at the no-slip holdup** (#173).
  The method gives the holdup of an inclined pipe as that of the horizontal pipe times
  an inclination factor, `H_L(θ) = H_L(0) ψ`, with two limits: `H_L(0)` is not below
  the no-slip holdup, and `C ≥ 0` in `ψ = 1 + C [sin(1.8θ) − 0.333 sin³(1.8θ)]` (Brill
  & Beggs 1991, Eqs. 3.80 to 3.84; Brill & Mukherjee 1999, Eqs. 4.114 to 4.117).
  rodlift also held `H_L(θ)` at the no-slip holdup, at every inclination. Uphill that
  did nothing, as `ψ ≥ 1` there. Downhill `ψ < 1`, and the limit raised the holdup of
  most descending flows: the liquid runs ahead of the gas in a descent, and the holdups
  that Beggs & Brill measured there are below the no-slip one (about 0.05 at −50° for a
  no-slip holdup of 0.156, in Fig. 4.18 of the monograph). `beggs_brill` and
  `beggs_brill_palmer` now take the holdup as published. Where the factor is zero or
  negative (little liquid, or a slow flow, far from the horizontal) the formula leaves
  no liquid in the pipe: the holdup is then zero, the hydrostatic term is that of the
  gas, the friction factor is the normalising one, and the method gives a
  `CorrelationRangeWarning`. (In the same figure the holdup measured with 1 % of liquid
  is next to zero from 35 to 55° below the horizontal.) **Results change in descending pipes only**, and there by
  much: 114 of the 154 descending reference cases of `beggs_brill` change, with a total
  gradient that moves by 23 % at the median, and 100 of the 140 of
  `beggs_brill_palmer`, by 28 %. Oil and gas at 1 m/s each in a 62 mm pipe at −30°: a
  holdup of 0.37 where it was 0.50. A line of 100 mm that falls 1,500 m at 30° with
  2 MPa at its inlet ends at 3.5 MPa, where it ended at 9.7 MPa; 2,000 m of tubing
  with flow downward at 18.6 MPa, where it was 19.3. A line that descends at 5° with
  the same stream is not changed. Level and rising pipes are not changed. The
  reference data of the two methods were regenerated. **New warning**: a descending
  flow that the inclination factor leaves with no holdup.
- **Liquid end of two-phase flow: three methods were read beyond what was published**
  (#165). Just before single-phase flow takes over (a no-slip liquid fraction of 0.999),
  ten of the 25 methods did not meet the gradient of the liquid alone. Each cause was
  sorted into the method as published, which stays and is now listed in *Scope and
  limitations*, or a reading of ours, which is changed. No method is blended with the
  single-phase gradient. The three that change:
    - `pearson` (Griffith, Lau, Hon & Pearson). The lowest curve of its chart of Thom's
      friction multiplier is that of 1 % of gas by mass, and that curve was used down to
      no gas, where the multiplier is 1 by its definition: 1.2 at a density ratio of 20,
      2.2 at 100 and 6.8 at 800. Below 1 % the multiplier now goes from the curve to 1 in
      proportion to the gas mass fraction. Where single-phase flow takes over, the
      friction was 21 to 28 % above that of the liquid in three turbulent flows and is
      now within 4 %. 45 of the 300 reference cases change, those with less than 1 % of
      gas by mass: the friction gradient by −17 % at the median (−62 to +1 %), the total
      gradient by −0.5 % (−19 to +0.1 %).
    - `dukler_minami`, and `liquid_holdup(method="minami_brill")`. Minami & Brill (1987)
      give their general equation "for any horizontal pipeline", with holdups from 0
      to 1. It was held at the end of Eaton's holdup chart, whose abscissa it uses, and
      gave 0.965 however little gas flowed. It now goes on to a full pipe. 25 of the 300
      reference cases change: a holdup of up to 0.999 where it was 0.965, and a friction
      gradient lower by up to 2.4 % (by 42 % in one case, where the Reynolds number of
      Dukler's friction factor crosses its laminar limit).
    - `eaton`. The friction chart has curves for pipes of 2, 4 and 17 in., and they were
      extended linearly to any diameter, without a word. Brill & Beggs (1991) advise
      against the method under 2 in. and report that a chart extended to 32 in. gave
      less pressure loss than the gas alone. A pipe outside those diameters now takes
      the curve of the nearest. In a line of 32 in. with gas at 10 m/s and 0.3 % of
      liquid the friction gradient was 18 Pa/m, two thirds of that of the gas alone; it
      is 35 Pa/m. 22 of the 300 reference cases change, those in pipes under 2 in.: a
      friction gradient lower by up to 5.3 %.

    What stays as published: the energy-loss factors of `poettmann_carpenter`,
    `baxendell_thomas` and `fancher_brown`, which are not Moody factors; Yocum's
    Froude-controlled friction chart; Olujić's region of separated flow at low liquid
    velocities; the friction factor of `pearson`, which is for turbulent flow; Eaton's
    holdup chart, which ends at 0.968, and the straight line of his friction chart; the
    original holdup of `hagedorn_brown`. The reference data of the three methods were
    regenerated; two of the 150 reference traverses move, by 0.005 % of the end pressure
    or less. **Results change** for `pearson` with less than 1 % of gas by mass, for the
    Minami & Brill holdup above 0.965 and for `eaton` in pipes under 2 in. or over 17 in.
    **New warnings** (`CorrelationRangeWarning`): `pearson` in slug flow with a laminar
    liquid (a Reynolds number of the mixture velocity with the liquid up to 2,100), where
    its authors expected a considerable error, and `eaton` in a pipe outside 2 to 17 in.
    (with a margin of 5 %).

- **Gas with traces of liquid: the liquid was left out of the gradient** (#166). At a
  no-slip liquid fraction of 0.001 or less every method hands over to single-phase gas,
  and that was the gas alone: its density, its velocity and its viscosity. The liquid
  is at most 0.1 % of the volume there, but 2 % of the mass flux at 5 MPa, 9 % at 1 MPa,
  34 % at 0.2 MPa and half of it at atmospheric pressure (a gas of gravity 0.75 at
  320 K, a liquid of 850 kg/m³). The gas now carries its liquid without slip:
  `single_phase_gradient` takes the density and the velocity of the mixture in the
  weight, the friction and the acceleration (`E_k = ρ_n v_m v_sg/p`), with the
  viscosity of the gas, which is the continuous phase, and reports the no-slip holdup
  where it reported zero. It is the mist flow of Duns & Ros as Brill & Mukherjee (1999,
  p. 34) give it, with the mass of the liquid in the friction too. Gas with no liquid
  is not changed, and neither is the liquid end. A gas well of 2,000 m and 62 mm with
  28,000 m³/d of gas, 2 m³/d of condensate and 1 MPa at the wellhead has 1.489 MPa at
  the bottom, where it had 1.460: the liquid is 6 % of its mass. The step at the
  hand-over is smaller and still there, as the methods hold back liquid that the gas
  does not carry; *Scope and limitations* has the measurements, and says that liquid
  loading is not checked. The reference implementation was changed in the same way,
  and 48 reference traverses of wet gas were added
  (`tests/reference/traverse/gas_end_traverse.json`), 36 of them below the limit in
  all or part of the pipe; rodlift agrees with all of them, and without the liquid
  those 36 are 0.3 to 9 % short in their pressure change. None of the 150 earlier
  traverses reaches the limit. **Results change** wherever the no-slip liquid fraction
  is above zero and at most 0.001: a gradient higher by the share of the liquid in the
  mass flux, critical flow reached at a lower gas velocity, and a holdup that is the
  no-slip one.
- **Documentation site: lists that did not come out as they were written** (#177). The
  site reads Markdown lists more strictly than GitHub does. The nested lists of the
  changelog, 45 items, came out as items of the outer list or as text with a dash in
  front, and in *Scope and limitations* the nine items after "Pipe inclinations of each
  correlation" were run into its last paragraph. The lists are rewritten in the form
  that the site takes, which `CONTRIBUTING.md` now gives, and the build of the
  documentation compares the lists of each page with their source and fails when they
  differ (`mkdocs_hooks.py`). The package is not changed.

### Changed

- **`beggs_brill_palmer` uses the roughness of the pipe** (#167). Brill & Mukherjee
  (1999, p. 43) report two modifications of Payne et al. (1979) to the method of Beggs &
  Brill: the holdup factors, 0.924 uphill and 0.685 downhill, and the normalising
  friction factor "from the Moody diagram ... for an appropriate value of relative
  roughness", because the method came from tests in smooth pipes and underpredicted the
  friction of a steel pipe. `beggs_brill_palmer` had the first and not the second: its
  friction did not depend on the roughness of the pipe. It now takes the Moody factor
  of the pipe at its roughness, the same as single-phase flow does, and reproduces the
  friction of the monograph's Example 4.7: a normalising factor of 0.0155 and
  1.17 psf/ft, where it had 0.0143 and 1.09. `beggs_brill` is the original method and
  keeps the smooth-pipe factor; its documentation and *Scope* now say that it does not
  use the roughness. **Results of `beggs_brill_palmer` change in every pipe that has a
  roughness**: 260 of the 300 reference cases of the method change, with a friction
  gradient 14 % higher at the median; it is 24 % higher in a level steel line of 100 mm
  (liquid at 1 m/s, gas at 5 m/s, 5 MPa), and nearly twice as high in the 16 in. gas
  line of Example 4.2 of Brill & Beggs (1991). The total gradient of a vertical tubing of 62 mm (0.5 and
  2 m/s) is 1.3 % higher. As the gas vanishes the friction gradient now meets that of
  the liquid alone, within 2 %, where it was 4 to 32 % below it in steel pipes. In a
  pipe given without roughness the gradient moves by less than 0.6 % above a Reynolds
  number of 2100 (the two smooth-pipe curves), and between 2000 and 2100 the flow is
  now laminar as in single-phase flow. The reference data of the method were
  regenerated.
- **A correlation used outside its pipe inclinations says so** (#72). Each method was
  made from tests at some inclinations, and until now only Hasan & Kabir said anything
  when used elsewhere: Hagedorn & Brown in an injection well, or Dukler's method in a
  vertical well, returned a gradient like any other. `pressure_gradient` and
  `pressure_traverse` now issue a `CorrelationRangeWarning` when a two-phase flow is at
  an inclination outside the range of the method (`correlation_limits`): 45° to 90°
  from the horizontal, in the direction of flow, for the methods made for wells; 0° to
  45° for those made for pipelines, and 0° to 9° for Guzhov; 0° to 90° for Griffith,
  Lau, Hon & Pearson; any inclination for Beggs & Brill (both variants) and Mukherjee &
  Brill. The text is one for each method and a traverse gives it once, at the line that
  called it. **No number changes**; the gradient is computed as before. The ranges are
  a convention of the package built on what Brill & Beggs (1991) report of the methods,
  and *Scope* gives the reasons and what to use in a descending pipe. Why it matters:
  in 2,000 m of tubing with flow downward (300 m³/d of liquid, 5 MPa at the top) nine
  of the eleven methods for upward flow in wells give 19.4 to 20.0 MPa at the bottom,
  where Mukherjee & Brill, whose tests included downward flow, give 17.6 MPa. Flow of
  one phase alone is single-phase flow and does not warn. Hasan & Kabir's own warning of downward flow is replaced by this one:
  the function `hasan_kabir` no longer warns when called directly, and through
  `pressure_gradient` the method now also warns in a pipe more than 45° from the
  vertical.
- **The fluid at one pressure and temperature takes a sixth of the time** (#77). A
  traverse evaluates the fluid at one state at a time, and `BlackOil.properties` did
  that with the arrays that it uses for many states: about 0.2 ms a state, 83 % of the
  time of a traverse. A pressure and a temperature given as two plain numbers now take a
  path without arrays, and so do `liquid_viscosity` and `liquid_surface_tension`, which
  a traverse calls at every point. **No number changes.** The two paths call the same
  equations, each written once, and give the same values to the last bit, the same
  warnings at the same lines and the same errors. The tests compare the two paths for
  every method of every property, and the scalars, arrays, traverses and operating
  points of this version were compared with those of the one before it. On one machine,
  a state of oil, water and gas goes from 223 to 29 µs below its bubble point and from
  215 to 41 µs above it, and `liquid_surface_tension` from 18 to 0.7 µs; a traverse of
  a 2,000 m well from 86 to 16 ms with `hagedorn_brown_modified`, from 48 to 9 ms with
  `beggs_brill` and from 99 to 27 ms with `duns_ros`; `operating_point` with such a
  well from 3.0 to 0.55 s. An array of 1,000 states takes 3.4 µs a state, where it took
  5.0. The path on arrays, at about its former cost, still serves a subclass of
  `BlackOil` (which may have changed any part of the calculation), a fluid with a
  `PVTTable`, a state outside 5 kPa to 1 GPa or 200 to 700 K, and a state at which it
  warns of a chart read beyond its end or of a z-factor outside its range. A fluid
  tabulated on a grid of pressures and temperatures, the other way considered, was not
  taken: reading a table would have changed the numbers. One error changes: a fraction
  (the water fraction of `liquid_viscosity`, for instance) given as an integer too large
  for a float is refused with `InvalidInputError`, like any other value outside 0 to 1,
  where it raised `OverflowError`.
- **Memory of `z_factor`** (#139). The search for the root scanned 600 densities for
  every state at once, 24 kB per state: 2.4 GB for 100,000 pressures. The states are
  now scanned in blocks, and the same call needs 77 MB and takes 0.4 s instead of
  0.7 s. The values are the same to the last bit.

### Added

- `correlation_limits(name)` in `rodlift.flow`: the pipe inclinations in which a
  pressure-gradient correlation is used without a warning, as a `CorrelationLimits`
  with `inclination` (lowest and highest angle, rad from the horizontal in the
  direction of flow), `developed_for` and `covers_inclination(angle)` (#72). The same
  record can later hold the other limits of a method.
- `PipeSection.inner_string_diameter`: the outside diameter of a string inside the pipe
  (rods in the tubing, or tubing in the casing). The section is then the annulus around
  it: `PipeSection.area` and `PipeSection.hydraulic_diameter` give its flow area and
  hydraulic diameter, and `pressure_traverse` uses them. `FlowState.flow_area` carries
  the area to the correlations that use mass rates.
- `TemperatureProfile.for_pipe(pipe, inlet_temperature=..., outlet_temperature=...,
  relaxation_distance=...)`: the temperatures along the sections of a pipe, as
  `pressure_traverse` takes them (#71). `TemperatureProfile` has a new field,
  `sections`, the `(length, rise)` of each straight section, and its
  `relaxation_distance` can be one value for each section.
- `error_tolerance`, an argument of `pressure_traverse`: the error allowed in each step,
  as a fraction of the pressure (default 1e-4), when the traverse chooses its steps.
- `TraverseResult.pressure_error`: the estimate of the error of the end pressure that
  the step size leaves, Pa (NaN with equal segments).

### Internal

- **A test that failed on some CI machines** (#171). A test of the integral of Trube's
  chart with a floor compared two numbers that are equal up to rounding, `475` and the
  same sum taken cell by cell, without an allowance: it failed by one unit in the last
  place where NumPy's vector routines round the other way, and with it the `lowest-deps`
  job of `main`. The comparison now allows a relative 1e-12. The function is unchanged.

## [0.4.0] - 2026-12-03

A new rod-pump simulator under the same functions. The rod string is solved on a grid
that resolves sections of any length, the pump chamber conserves mass, and the liquid
rate is the liquid that the pump really takes in. **Every rod-pump result changes**,
and code written for 0.3.1 should expect the following:

- **Numbers.** Loads move by up to a few percent (more for runs at the old default
  grid with short rod sections), and with free gas at the pump intake the liquid rate
  is lower: 22.2 against 24.8 m³/d with 39 % of free gas in one example, 5.6 against 9.2
  with 77 %.
- **Array lengths.** A default run has a time step of at most 5 ms, about 1,500 card
  points at 8 strokes/min where it had 200. Code that assumed 200 points, or that passed
  `points_per_cycle` to gain accuracy, should let the default work.
- **Statuses.** A pump through whose valves nothing goes is `"not_pumping"`, with a
  rate of zero. `"under_resolved"` and `"plunger_not_converged"` are no longer returned.
- **Pump tagging.** It is judged on the periodic cycle, not on the start of the run; a
  tagging run returns complete cards and a negative `min_valve_spacing`, the valve
  spacing that the pump lacks.
- **`diagnose`** uses the first 20 harmonics of the measured position by default, which
  keeps its noise out of the pump card; a clean card gives the same result as before.

The traverses, the flow correlations, the fluid properties, inflow and nodal analysis of
wells without a rod pump are unchanged.

### Fixed

- **Accuracy of the rod-string solver** (#61). The rod string is now solved on a staggered
  grid of equal cells at a Courant number of at most 1: velocities at the nodes, loads in
  the cells, and the plunger as an implicit half cell. A change of rod diameter may fall
  inside a cell, whose compliance and node masses are integrated exactly, so a rod
  section of any length is resolved and the status `"under_resolved"` of 0.3.1 no longer
  occurs. The previous scheme converged to the same solution, but slowly and
  erratically: on a 1,500 m two-taper string its peak polished-rod load was 3.9 % low at
  the old default of 200 steps per cycle and still 0.1 % off at 4,000 steps, and with
  100 m of sinker bars at the bottom it was wrong by tens of percent below about 800
  steps. The new scheme is within 0.07 % at 1,000 steps on the first string and within
  0.03 % on the second. **Every rod-pump result changes**, by up to a few percent in the
  loads for runs at the old default. The rod-pump reference data were regenerated with
  the same scheme in the reference implementation (69 cases).
- **Loads at a change of rod diameter.** The load envelope repeated the load just below
  a change of diameter for the point just above it, leaving out the fluid pressure on
  the shoulder (about 0.7 kN between 3/4 in and 7/8 in rods at a depth of 600 m). The two points
  now carry their own loads, and `rod_string_loading` gives each section the point on
  its side.
- **Pump chamber: a pressure law that conserves mass** (#62). While both valves are
  closed the chamber now holds a fixed mass of fluid at the composition it had at the
  intake: its free gas follows the gas law and none of it dissolves, for lack of time
  (Takacs 2015, Eq. 6.44), and the oil and the water follow their compressibilities. The
  volume of that fluid is tabulated against pressure once per run, and the chamber
  pressure is the one at which the fluid fills the chamber. Until now the pressure was
  advanced step by step with a compressibility that took the free-gas fraction from the
  equilibrium at each chamber pressure: as the pressure rose, gas left the calculation
  without leaving its volume behind, so the fluid was too stiff and gas interference
  was under-predicted. Between 1.5 and 12 MPa a 30 °API oil with 50 m³/m³ of gas changes
  volume 3.21 times; the earlier law gave 2.39. **Results with free gas in the pump
  change**: the valves open later (in the getting-started example the travelling valve
  at 42 % of the downstroke instead of 25 %), and the effective compression that the
  example showed in the rods is gone. Gas-free results change by tenths of a percent.
  The rod-pump reference data were regenerated with the same law in the reference
  implementation.
- **Liquid rate from the effective plunger stroke** (#63). `liquid_rate` was the liquid
  fraction of the gross displacement, as if the standing valve were open for the whole
  upstroke. It is now the liquid of the fluid that comes in through the standing valve:
  in a 1,500 m example 22.2 against 24.8 m³/d with 39 % of free gas at the intake, and
  5.6 against 9.2 m³/d with 77 %. `rod_pump_operating_point` uses that rate and takes
  the plunger slippage from the volume taken in over the effective stroke, so the
  operating points of gassy wells move to higher intake pressures and lower rates
  (183.5 against 187.1 bbl/d in the well-design guide).
- **A pump that does not pump was reported as `"ok"`, with a rate** (#63). When no fluid
  goes through the valves in the last cycle (a gas-locked pump, or a plunger travel
  taken up by the stretch of unanchored tubing), the result now has the status
  `"not_pumping"`, a rate of zero and a `SimulationWarning` that says which of the two
  it is. With the corrected chamber law this is no longer rare: a pump with 77 % of free
  gas at its intake and 1.5 m between the valves at the bottom of a 2.2 m stroke does
  not pump.
- **Gauge pressure on the lower end of the rods** (#65). The load at the pump end took
  the absolute discharge pressure, while the shoulders and the polished rod took gauge
  pressures. All loads rise by atmospheric pressure times the cross-section of the
  bottom rods (29 N for 3/4 in rods, 115 N for 1 1/2 in sinker bars), and `simulate`
  and `diagnose` now count the loads from the same static state.
- **`simulate` raised `ZeroDivisionError`** for a gas-free oil whose fitted
  compressibility is negative and taken as zero (a cool, heavy oil), without water and
  with anchored tubing: nothing in the chamber gives. Such a chamber is now solved like
  any other: the plunger stands still while the load passes between the tubing and the
  rods.
- **`diagnose` amplified the noise of a measured position** (#67). Both methods
  multiply a harmonic of the polished-rod position by its frequency, and with the
  default settings every harmonic of the card was used: 2 mm of noise on a card of
  1,000 to 1,500 points put an error of 8 to 44 % of the fluid load into the pump card,
  and made `estimate_damping` 5 % low, since the noise takes power out of the pump card
  as damping does. Both functions now use only the first 20 harmonics of the position
  by default (new argument `position_harmonics`; `None` uses the position as given),
  and all of the load, whose noise is not amplified. The same noise then leaves 0.1 to
  0.2 % in the pump card. The motion of a beam pumping unit is held within a billionth
  of its stroke by 20 harmonics, so the pump card of a clean card does not change (by
  1e-13 of the fluid load in the test well); for a motion with sharp reversals, as of
  a long-stroke unit, raise the number.
- **A run stopped as periodic while the pump was still drifting** (#128). The default
  run of `simulate` stopped when its surface loads changed by less than 0.1 % of their
  range in a cycle. For a pump with much free gas close to its tagging limit the surface
  card settles long before the pump chamber does: one such well changed by a part in a
  thousand per cycle for over a hundred cycles, and the run stopped after 22 of them
  with the liquid rate 10 % low, the valve spacing off by 2.3 cm and the peak load 1.7 %
  low, without a warning. The run now also compares the effective plunger stroke and
  the smallest valve spacing from cycle to cycle, and stops only when the cycles still
  to come would add less than the tolerance if the changes went on shrinking as they
  do. A run that reaches 100 cycles without that gives a `ConvergenceWarning`. Wells
  that settle fast are not affected: of 160 random runs 10 changed, by less than 0.1 %
  of the load range, at no cost in time.
- **The rod-fluid damping follows the travelling valve, not the direction of the
  plunger** (#127). The two sets of damping coefficients describe two flows in the
  tubing: with the travelling valve closed the plunger carries the fluid column, which
  moves with it, and with the valve open the rods move through fluid that only they
  displace. They were chosen by the sign of the plunger velocity. That gave the wrong
  set while the fluid in the chamber is compressed on the way down (the valve is still
  closed), and it made the results jump: a plunger held exactly at rest on its chamber
  while the rods take the fluid load kept the downstroke set, and one that crept up by
  a micrometre took the other, 0.2 % of the load range apart. **Every rod-pump result
  changes**: in 160 random runs the peak polished-rod load moves by 0.03 % (median) and
  by 0.3 % or less in nine of ten; with a viscous fluid (0.1 Pa·s) and free gas it moves
  by up to 4 %. The rod-pump reference data were regenerated with the same rule in the
  reference implementation.
- **Pump tagging is judged on the periodic cycle** (#64). `simulate` stopped at the
  first time step in which the plunger reached the standing valve, in any cycle. A run
  starts from rest, and at a high pumping speed its first cycles reach lower than the
  periodic cycle does: on a 1,500 m well at 12 strokes/min the plunger of a pump with
  15.5 cm between its valves travels 16.7 cm below its position at rest in the second
  cycle of the run and 14.2 cm in the periodic cycle, and the pump was reported as
  tagging because of a transient of the calculation. The run now goes on to the
  periodic cycle, and the status `"pump_tagging"` says that the plunger reaches the
  valve in the last cycle simulated. In the operating-point example of the tests the
  tagging limit moves from an intake pressure of 1.64 MPa to 1.44 MPa.

### Changed

- **Default resolution of `simulate` and `rod_pump_operating_point`.** `points_per_cycle`
  now defaults to `default_points_per_cycle(rods, motion)`: a time step of at most 5 ms
  (1,500 steps at 8 strokes/min), at least 8 cells along the rod string and at least 200
  points. With it the peak and minimum polished-rod loads are typically within a few
  tenths of a percent of their values on a much finer grid (up to 1 % on the minimum
  load in the wells tested). An explicit value keeps its
  meaning (one time step and one card point per value); code that passed one to gain
  accuracy can usually drop it. `rod_pump_operating_point` no longer raises for a coarse
  grid.
- **Points of the load envelope.** `depth`, `min_load`, `max_load`, `min_stress`,
  `max_stress` and `min_effective_load` of `RodPumpResult` now hold the pump end, the
  centres of the grid cells and the two ends of every rod section.
- **Speed of `simulate`.** The fluid properties are evaluated once per run, not at every
  time step with the valves closed. With 7.5 times the time steps of 0.3.1, a default
  run of a 1,300 m well at 8 strokes/min takes 0.04 s against 0.06 to 0.12 s, and the
  search of `rod_pump_operating_point` in the well-design guide 0.4 s against 1.1 s.
- **What a run with pump tagging returns** (#64). The contact of the plunger and the
  standing valve is not modelled. A plunger that reaches the valve now takes the bottom
  of the pump chamber down with it, so the run is that of the same pump with the
  standing valve lower by the distance passed. `min_valve_spacing` is that distance as
  a negative number, the valve spacing that the pump lacks: in 40 random wells the
  spacing to add for the plunger to clear the valve was within 0.4 % of it. Until now
  it was the fraction of a millimetre reached in the time step at which the run
  stopped. The cards and the load envelope are complete, those of the pump so spaced;
  they used to hold the values computed up to the contact and NaN after it.
  `pump_stroke`, `pump_displacement` and `liquid_rate` are still 0, and the warning
  gives the distance. A tagging run now takes as long as any other (it used to stop in
  its first or second cycle), so an operating-point search that crosses the tagging
  limit takes longer: 1.2 s against 0.9 s in the tagging example of the tests, both
  measured in this version.
- **`rod_pump_operating_point` gives its own warning for a pump that tags** where it
  would balance the reservoir (#64). The simulation that it returns is the one at the
  tagging limit, where the plunger just reaches the valve: its `min_valve_spacing` is
  about zero and does not say how much spacing the pump needs, and the warning now says
  so instead of repeating that of the simulation.
- **`min_valve_spacing` is the smallest valve spacing of the last cycle** (#64), like
  the cards and the load envelope. It was the smallest of the whole run, start-up
  included: up to 1.5 cm less in the reference cases.
- **`Pump.dead_space` is documented as what the simulator takes it for** (#64): the
  distance between the valves with the polished rod at the bottom of its stroke and the
  rod string at rest. In operation the plunger travels below that position, by 4 mm for
  800 m of rods at 5 strokes/min and by 18 cm for 2,500 m at 10 (unloaded strings),
  and `min_valve_spacing` is what is left. That travel is now a test against the
  analytical solution of the damped wave equation, of which Coberly's formula (Takacs
  2015, Eq. 4.14) is the leading term.
- **Rod-pump reference data**: regenerated with each of these changes made in the same
  way in the reference implementation (69 cases). The cases that tag are now compared
  over their whole cards.
- **Statuses that are no longer returned.** `"under_resolved"` and
  `"plunger_not_converged"` (see *Deprecated*): code that branches on them can drop the
  branch.
- **Plunger slippage in `rod_pump_operating_point` is documented for what it does**
  (#66). The liquid that leaks past the plunger fills part of the barrel in place of
  fluid from the well, so it comes off the volume that the pump takes in, as in Takacs
  (2015), Eq. 4.91; with free gas at the intake the liquid delivered falls by less than
  the slippage. No result changes: the review of 0.3.0 had taken this for an error. The
  handbook's Examples 4.14 (leakage) and 4.15 (free gas) are now tests.

### Internal

- **Release checks** (#136). The release workflow now refuses a tag that does not match
  `CITATION.cff` and a dated changelog section, or that is not on `main`, and installs
  the built wheel outside the source tree before publishing; a test keeps
  `pyproject.toml`, `uv.lock`, `CITATION.cff` and the changelog in step. CI no longer
  cancels the run of a commit of `main` when the next one is pushed.

### Deprecated

- `minimum_points_per_cycle`: a rod section of any length is now resolved at any
  `points_per_cycle`. Use `default_points_per_cycle`.
- `liquid_compressibility`: `simulate` no longer uses it. The fluid in the pump chamber
  is now compressed at the composition it has at the intake;
  `rodlift.pvt.oil.oil_compressibility` gives the compressibility of the oil for any
  solution GOR.
- The statuses `"under_resolved"` and `"plunger_not_converged"` of `RodPumpResult` (and
  `"plunger_not_converged"` of `RodPumpOperatingPoint`) are no longer returned: the grid
  resolves a rod section of any length, and the plunger equation is solved in closed
  form.

All will be removed in rodlift 1.0.

### Added

- `default_points_per_cycle(rods, motion)`: the number of time steps per cycle that
  `simulate` uses by default.
- `RodPumpResult.pump_stroke` and `RodPumpResult.effective_pump_stroke`: the plunger
  stroke relative to the pump barrel (gross stroke) and the part of it with the standing
  valve open, in which the pump takes in fluid (net stroke).
- The status `"not_pumping"` of `RodPumpResult` and of `RodPumpOperatingPoint`.
- `position_harmonics`, an argument of `diagnose` and `estimate_damping`: the number of
  harmonics of the polished-rod position that are used (default 20; `None` for all).

## [0.3.1] - 2026-12-02

Results that say what they are. A review of 0.3.0 found cases in which a traverse, a
rod-pump simulation or a nodal calculation returned a wrong or meaningless number with
the status `"ok"`. This release changes no physics: those cases now have their own status,
warning or error. Code that tests `status == "ok"` (or `complete`) keeps working and now
rejects them; code that ignores `status` should start checking it.

### Fixed

- **Flow beyond critical was reported as `"ok"`:** the kinetic-energy group of the
  acceleration term is capped at 0.95, so a traverse through flow that cannot exist
  returned a plausible number (e.g. 3.77 MPa at the inlet of a 300 m line discharging
  870 m/s of gas at 0.15 MPa). The numbers are unchanged, but a gradient computed at
  the cap now carries `GradientResult.critical_flow = True` (also from
  `pressure_gradient` and `single_phase_gradient`), and `pressure_traverse` stops in
  that segment with the new status `"critical_flow"` and a `RodliftWarning`;
  `TraverseResult.complete` is then false. A traverse against the flow that failed
  with *"vsg must be finite"*, because a capped trial gradient sent the next trial
  pressure outside the fluid model, stops with the same status.
- **Mukherjee & Brill with very viscous oils** raised `OverflowError` (a flow-pattern
  transition is a power of ten of the liquid viscosity number, which overflows above
  about 80; an 11 °API oil at 10 °C has 7400); it now raises `CorrelationDomainError`,
  so a traverse stops
  with status `"out_of_correlation_domain"`. Other raw errors found by testing all 25
  correlations with random valid states are domain errors too: a Mukherjee & Brill
  holdup that underflows to zero (vanishing liquid rates downhill;
  `ZeroDivisionError`, or *"Reynolds number must be positive"*), a gas that is not
  lighter than the liquid in Aziz, Govier & Fogarasi, Hasan & Kabir, Griffith, Lau,
  Hon & Pearson and Orkiszewski's slug flow (complex numbers, `ZeroDivisionError`),
  and Dukler and Guzhov called directly with so little gas that the holdup is 1
  (`pressure_gradient` already treated such states as single phase). The Duns & Ros
  holdup could exceed 1 by round-off; `rodlift.flow.holdup.dukler` divided by zero
  without gas and now returns 1.
- **`PVTTable` was extrapolated above its bubble point:** Rs kept rising past the
  producing GOR (120, 160 and 240 m³/m³ at 15, 20 and 30 MPa for a table ending at
  80 m³/m³ and 10 MPa) and Bo kept growing. Above the table's bubble point the oil is
  now undersaturated, as without a table: Rs is held at its bubble-point value, and Bo
  follows the table's rows up to the last one and the oil-compressibility correlation
  beyond it (`FluidProperties.oil_compressibility` is reported there). Rs is kept
  between zero and the producing GOR, also below the first row. A table whose Rs at the
  bubble point differs from `gor` by more than 1 % emits a `RodliftWarning` when the
  `BlackOil` is created.
- **z-factor range warning in normal operation:** `z_factor_dranchuk_abou_kassem` (and
  everything built on it) warned below a pseudo-reduced pressure of 0.2, about 0.9 MPa,
  where the equation tends smoothly to the ideal gas (z → 1) and where rod-pumped wells
  operate, so every low-pressure traverse emitted several `CorrelationRangeWarning`s.
  The warning is now given only for the pseudo-reduced temperature (≤ 1 or > 3) and for
  a pseudo-reduced pressure of 30 or more.

- **Under-resolved rod sections:** a rod section shorter than twice the distance a stress
  wave travels in a time step gets a single grid element, where the wave equation is not
  solved; `simulate` then returned loads and rates far from the solution (e.g. 103 kN and
  18.8 m³/d instead of 78 kN and 39.7 m³/d for a 100 m section of sinker bars at 200 points
  per cycle) with status `"ok"` and only a vague warning. Such a run now has the status
  `"under_resolved"` and a `SimulationWarning` that names the sections and the smallest
  `points_per_cycle` that resolves them; its numbers are unchanged. `points_per_cycle` may
  now be up to 25,000 (was 1000), enough for a single 25 ft rod at 4 strokes/min, and
  `rod_pump_operating_point` raises `InvalidInputError` instead of searching on such a grid.
- **Rod compression:** `rod_string_loading` reported `in_compression` wherever the true rod
  load was negative, which it is at the bottom of every string on the downstroke (the tubing
  pressure on the rod end), so healthy designs failed `ok`. Compression is now judged on the
  effective load (true load plus fluid pressure times rod cross-section). The Goodman
  loading is unchanged.
- **Nodal analysis, flowing wells:** `operating_point` returned `"ok"` where the curves do
  not meet: at the maximum inflow rate when the inflow curve is above the outflow curve
  everywhere, and at the last rate for which the outflow curve could be computed. It is now
  `"ok"` only if the curves agree within `100 × tolerance` times the reservoir pressure, and
  otherwise `"inflow_above_outflow"`, `"outflow_undefined"` or `"discontinuous"`.
- **Nodal analysis, rod-pumped wells:** `rod_pump_operating_point` treated a simulation that
  stopped (pump tagging) as a weak pump and returned `"ok"` at the edge of the tagging
  range, where the pump delivered more than the inflow; it also returned `"ok"` when the
  search had not converged or when the intake pressure was above the discharge pressure. It
  is now `"ok"` only for a balance at a simulation that is itself `"ok"`, and otherwise
  `"pump_tagging"`, `"plunger_not_converged"`, `"not_converged"` or `"flowing"`. The warnings
  of the simulation it returns are passed on (they were all suppressed).
- **Discharge pressure:** `discharge_pressure` returned the last pressure of a tubing
  traverse that had stopped before the pump (for example the wellhead pressure itself); it
  now raises `InvalidInputError` with the traverse status.
- **Pumping-unit designation in the guides:** the dimensions used in the guides and in the
  examples of `PumpingUnit` and `gearbox_torque` are those of a C-228D-213-86 unit, not of
  the C-160D-173-100 they were rated as. The guides now use the right designation, and
  their loadings changed accordingly.

### Added

- `minimum_points_per_cycle(rods, motion)`: the smallest `points_per_cycle` that gives
  every rod section two grid elements.
- `min_effective_load` on `RodPumpResult` and `DiagnosticResult`: the minimum effective
  load along the string, used by the compression check.

### Documentation

- **Reference implementation:** the README and the docs no longer call it "independent".
  It is a separately maintained, non-public implementation of the same equations, and the
  Validation page says what its data are evidence of and what they are not.
- **AI assistance** is stated in the README and in CONTRIBUTING; questions go to
  Discussions.
- **DOI:** releases are archived on Zenodo; the DOI `10.5281/zenodo.24734404` (all versions) is in
  `CITATION.cff`, the README and the *How to cite* page.

## [0.3.0] - 2026-12-01

Plunger slippage, inflow performance and nodal analysis, design checks for the rods and
the pumping unit, pump intake pressure from a fluid level, and documentation in
Portuguese. Some arguments are renamed: the old names keep working until 1.0 and emit a
`DeprecationWarning`. See *Breaking changes* for the few changes that need action.

### Breaking changes

- `discharge_pressure(..., gas_separation_efficiency=...)` with a positive efficiency now
  requires the pump `intake_pressure` (only the free gas at the intake can be
  separated); calls without it raise `ValueError`.

### Fixed

- **Downhole gas separation** removed a share of all the gas, dissolved gas included:
  the tubing above the pump carried `GOR × (1 − E_s)` (making the discharge pressure
  too high, e.g. by 7 % at a high intake pressure) and the pump chamber recomputed the
  separated free gas at every chamber pressure (too much gas when compressed). Only the
  free gas at the intake is now separated (`pump_fluid`), and the chamber and tubing
  carry the admitted fluid.
- **Rod–fluid damping** jumped to twice Gibbs' coefficient on the upstroke wherever
  Lea's annulus term was negative, so any non-zero viscosity changed the damping
  discontinuously; the annulus term is now floored at zero (both strokes).
- **Near-dead oil:** Standing's bubble point turned negative below a few scf/STB (NaN
  viscosity, failed traverses and simulations); `BlackOil.bubble_point` is now at least
  standard pressure.
- **Traverses against the flow down a descending pipe** could drive the pressure below
  zero and crash; they now stop with status `"below_atmospheric"`.
- **Pumping-unit acceleration** divided by zero at a dead point (crank and pitman
  aligned); the finite limit is used.
- **Heavy, cool, gas-poor oils:** a negative Vazquez-Beggs compressibility (outside its
  data) now warns and is floored at zero in `BlackOil` and the pump model; Trube's
  pseudo-critical properties are clamped to the chart instead of turning negative.
- **Holdups stay within [0, 1]:** Mukhopadhyay's oil-water fit and Chawla's chart are
  clipped, and Guzhov-Litvinov returns the no-slip value when the oil is not lighter
  than the water.
- **Input checks:** `pressure_gradient` rejects an unknown method also in single-phase
  flow; `PipeSection`, `Rates`, `TemperatureProfile`, `shiu_beggs_relaxation_distance`,
  `flanigan_factor`, `damping_coefficients`, `surface_liquid_rate` and the oil-water
  mixing functions reject NaN, negative or out-of-range inputs; `tubing_outflow` and
  `rod_pump_operating_point` report unit mistakes.
- **Gas-free fluids** no longer emit thousands of z-factor range warnings.
- **Nodal analysis:** `operating_point` reported `"no_flow"` when the curves crossed
  below the first scanned rate (a fortieth of the maximum inflow rate by default); it now
  also searches below it.
- `simulate` returned NumPy scalars for `liquid_rate`, `pump_displacement` and
  `min_valve_spacing`; they are plain `float` as annotated.
- **Tiny water cuts** (e.g. `1e-308`) no longer overflow in `BlackOil.properties`.
- **Lasater's chart end:** past the chart's last point (p·γg/T = 6.7, gas mole fraction
  0.85) the solution GOR and the bubble point were held at the chart's last value
  without a warning, so for heavy, gas-rich oils Rs below the bubble point stopped short
  of the producing GOR. They are still held there (no data beyond the chart), now with a
  `CorrelationRangeWarning`. `BlackOil` evaluates the saturated solution GOR only up to
  the bubble point, so pressures above it no longer trigger range warnings.
- **Oil density at the bubble point:** Katz's dissolved-gas gravity could exceed what the
  gas material balance allows, so the free-gas gravity was clipped (creating gas mass)
  and the oil density jumped at the bubble point (e.g. 699.5 → 674.6 kg/m³ for a
  35 °API oil). The dissolved-gas gravity is now limited so that Brill & Mukherjee's
  Eqs. B-33 to B-35 all hold; densities, gradients and pump results change slightly
  below the bubble point for gas-rich oils.

### Added

- **`InvalidInputError`** (a `RodliftError` and a `ValueError`), raised by all input
  checks, and **`SimulationWarning`** (a `RodliftWarning`) for rod-pump simulations that
  need attention; existing `except ValueError` and `RodliftWarning` filters still work.
- **API stability:** a snapshot test of the public API, the deprecation policy (Scope
  page) and a naming glossary (Units page).
- **Plunger slippage**: `plunger_slippage` gives the liquid leaking back past the plunger,
  averaged over the pumping cycle, from the Patterson et al. (2007) equation (default,
  with pumping speed), Patterson et al. (2000), the modified Robinson–Reekstin equation
  (Patterson & Williams 1998) or laminar gap-flow theory with plunger eccentricity and
  motion (Tao & Donovan 1955; Rowlan, McCoy & Lea 2012); `plunger_clearance` inverts it
  to choose a clearance; both accept arrays. Verified against Takacs (2015) Example 4.13
  and the 2007 test-well data.
- **Inflow performance** (`rodlift.inflow`): constant productivity index (and Darcy's
  radial productivity index), Vogel (1968) with Standing's (1970) flow efficiency,
  Fetkovich (1973) with a multi-rate fit, Brown's composite curve for oil and water, and
  Wiggins' (1994) three-phase curves; each fitted from a well test, with rate and
  pressure as inverse functions. Verified against Vogel's and Standing's examples and
  Takacs (2015) Examples 2.13–2.15.
- **Nodal analysis** (`rodlift.nodal`): `operating_point` intersects an inflow curve with
  an outflow curve (`tubing_outflow` builds one from pressure traverses);
  `rod_pump_operating_point` finds the pump intake pressure at which a rod pump's
  delivery, less plunger slippage, matches the inflow (Schmidt & Doty 1989).
- **Design checks** (`rodlift.rodpump`): `rod_string_loading` puts each rod section's
  stresses on the modified Goodman diagram (API RP 11BR and the premium-connection form;
  Takacs 2015, Eqs. 3.21–3.23) with grade tensile strengths and service factors;
  `parse_unit_designation` reads API Spec 11E designations, and `check_pumping_unit`
  compares a card (and its torque analysis) with the unit's structure, stroke, torque
  and speed ratings (`critical_pumping_speed`, Takacs Eq. 5.4; `reducer_rating_speed`,
  API Spec 11E §4.4.3). Reproduces Takacs' rod-string design exhibits.
- **Pump intake pressure from a fluid level** (`pump_intake_pressure`): casinghead
  pressure, gas column (`gas_column_pressure`) and the annular liquid column lightened by
  the gas flowing through it (`annulus_void_fraction`, Hasan, Kabir & Rahman 1988). Matches
  Takacs' worked examples within 1 psi.

### Deprecated

These names keep working with a `DeprecationWarning` and will be removed in 1.0:

- `simulate(fluid_viscosity=...)` and `rod_pump_operating_point(fluid_viscosity=...)`:
  use `damping_viscosity` (it is only used for the rod–fluid damping).
- `rod_pump_operating_point(liquid_viscosity=...)`: use `slippage_viscosity`.
- `z_factor_dranchuk_abou_kassem(tol=..., max_iter=...)`: use `tolerance` and
  `max_iterations`.
- `flow_state(props=...)`: use `properties`.
- `AirCounterbalance(pressure_bottom=..., pressure_top=...)` and the attributes of the
  same names: use `bottom_pressure` and `top_pressure`.
- `shiu_beggs_relaxation_distance`: all arguments after `mass_rate` are now
  keyword-only; passing them by position warns.

### Documentation

- **Versions:** the documentation site now keeps one copy per release, with a version
  selector in the header: `latest` is the newest release and `dev` follows the `main`
  branch. Addresses from before (such as `/scope/`) continue under `/latest/`.
- **Portuguese (pt-BR):** the guide pages are available in Brazilian Portuguese, with a
  language switch in the header. The API reference, the verification page and the
  changelog stay in English.
- **Docstrings:** every public function, method and class now documents each argument
  and return value with its SI unit (and sign convention where there is one), and the
  main entry points have runnable examples.
- **Designing a rod-pumped well**: a worked guide from the well test to a checked design
  (inflow curve, pump size and speed, gearbox and structure ratings, rod stresses, and the
  fluid-level check after start-up). Its examples run in the test suite.

### Changed

- Results and property records that hold arrays (`RodPumpResult`, `DiagnosticResult`,
  `TraverseResult`, `TorqueAnalysis`, `TorqueComponents`, `RodStringLoading`,
  `FluidProperties`, `PVTTable`) compare by identity: `==` used to raise "the truth value
  of an array is ambiguous".
- **Faster simulations and traverses:** `simulate` evaluates the pump-chamber fluid
  properties once per pressure in a run and updates the rod grid with array operations
  (about 3× faster, identical results); pressure traverses solve each segment with
  secant steps safeguarded by bisection (about 5× fewer iterations), which also makes
  `rod_pump_operating_point` about 4–5× faster. A segment across which the gradient
  jumps (e.g. at a flow-regime boundary) now ends at the jump with status
  `"not_converged"` instead of using up the iteration limit.
- **Arrays accepted everywhere:** the friction factors, `PumpingUnit` and
  `SurfaceMotion` kinematics, `AirCounterbalance.effect`, `gearbox_torque` and
  `radial_productivity_index` now accept arrays as well as scalars (scalar results are
  unchanged and still returned as `float`).

## [0.2.0] - 2026-11-30

Beam-pumping-unit kinematics, gearbox torque and diagnostic analysis. No breaking
changes.

### Added

- **Pumping-unit kinematics**: `PumpingUnit` gives the exact polished-rod position,
  velocity, acceleration and torque factor of a beam pumping unit from its API Spec 11E
  dimensions (Class I, Class III with crank counterbalance, air-balanced; either
  rotation where allowed), after API Spec 11E Appendices B–D and Svinos (1983).
  `simulate()` accepts it as the polished-rod motion (any `PolishedRodMotion`).
  Verified against Takacs (2015) Examples 3.16, 3.17 and 4.12.
- **Gearbox torque and counterbalance**: `gearbox_torque` and `torque_analysis` (net
  reducer torque over a simulated card, peak, minimum, cyclic load factor) with
  `CrankCounterbalance` (including the phase angle of phased-crank units) or
  `AirCounterbalance`, optional articulating beam inertia (Gibbs 1975);
  `permissible_load`, `max_moment_from_cbe` and `optimum_counterbalance` (equal peaks
  or minimum cyclic load factor). Verified against Gibbs (1975) Tables 1–2, Takacs
  (2015) Fig. 4.29 and API Spec 11E Appendix D.
- **Diagnostic analysis**: `diagnose` computes the pump card, plunger stroke, rod-load
  and stress envelopes and the card powers from a measured surface card, with Everitt &
  Jennings' (1992) finite differences or Gibbs & Neely's (1966) Fourier series;
  `estimate_damping` matches the pump-card power to the hydraulic power. Verified
  against exact solutions, round trips through `simulate`, and Everitt & Jennings'
  Case 1.

## [0.1.0] - 2026-11-30

First beta release. Every method has been checked against its original publication or
published reproductions, and the rod-pump simulator against published worked examples;
the remaining open items, none of them a default method, are listed on the
verification page. Breaking changes against 0.1.0a4 are listed below.

### Breaking changes

The API is settled before 0.1.0; update calls as follows.

| Before | Now |
|---|---|
| `pressure_traverse(pipe, fluid, rate, p, ...)` | `pressure_traverse(pipe, fluid, liquid_rate=rate, pressure=p, ...)` |
| `RodSection(600.0, 0.022)` | `RodSection(length=600.0, diameter=0.022)` |
| `Tubing(0.062, 0.073)`, `Pump(0.044, 0.5)` | `Tubing(inner_diameter=..., outer_diameter=...)`, `Pump(plunger_diameter=..., dead_space=...)` |
| `PipeSection(800.0, angle, 0.062)`, `SurfaceMotion(2.5, 8.0)` | keyword arguments (`length=`, `inclination=`, `diameter=`; `stroke_length=`, `strokes_per_minute=`) |
| `FlowState(...)` positional | keyword arguments only |
| `pressure_gradient(state, "dukler")`, `liquid_holdup(state, "eaton")` | `method="dukler"`, `method="eaton"` |
| `simulate(..., discharge=p)` | `simulate(..., discharge_pressure=p)` |
| `free_gas_fraction(..., separation=e)`, `surface_liquid_rate(..., separation=e)` | `gas_separation_efficiency=e` (as on `Pump`) |
| method `"vasquez_beggs"` | `"vazquez_beggs"` (the authors' spelling; the old name still works with a `DeprecationWarning`) |
| method `"guzov_litvinov"` | `"guzhov_litvinov"` (old name still works with a `DeprecationWarning`) |

Also: correlation and holdup method names are typed (`CorrelationName`,
`HoldupMethod`), so type checkers catch misspellings; unknown names raise
`ValueError` listing the valid ones, and `Correlations` checks its names when created.
`get_correlation` no longer documents `NotImplementedError` (all correlations exist).

### Added

- Rod-pump simulator checked against Takacs (2015), *Sucker-Rod Pumping Handbook*:
  predicted cards of Example 4.12 (peak load, polished-rod and hydraulic power within
  2 %) and the API RP 11L Examples 4.5 and 4.6 (plunger stroke and displacement within
  2 %, peak load within 4 %).
- Input validation: `BlackOil`, `FlowState` and `pressure_traverse` reject NaN,
  infinite or non-physical inputs, and an unknown correlation name fails at once.
- `UnitsWarning` when a pressure or temperature looks like psi/bar or °C/°F instead of
  Pa and K.
- `CorrelationDomainError` (a `ValueError`) for correlations that cannot be evaluated
  at the given conditions (Guzhov, Olujić, Mukherjee & Brill); a traverse then stops
  with status `"out_of_correlation_domain"`. `RodliftError` base class.
- `TraverseResult.complete`.
- `SurfaceMotion.harmonic()` (simple harmonic polished-rod motion) and
  `CONVENTIONAL_UNIT_AVERAGE`, the default Fourier coefficients, now traced to their
  source: the average for conventional units of Laine, Cole & Jennings (1989).
- Documentation: Scope and limitations page, How to cite page and `CITATION.cff`;
  the warnings section of Getting started lists every warning type.
- API reference: a page for warnings and errors; internal helpers are no longer listed.
- Property-based test: all 25 correlations give finite gradients and a holdup in
  [0, 1] over a wide range of states.

### Packaging and project

- Python 3.15 supported and tested; build backend `hatchling>=1.27`; the unused `units`
  extra (pint) is removed.
- CI: locked dependencies, documentation built on every pull request, a single
  `all-green` check, coverage upload once configured, actions pinned to commit SHAs
  and audited with zizmor. Releases check that the tag matches the package version and
  run the tests before building.
- Security policy (private vulnerability reporting), code of conduct, issue templates.

### Fixed

- **Checked against more original papers** (and changed where they differ):
    - Chierici, Ciucci & Sclocchi (1974): bubble/slug boundary 1.071 − 7.35 v_m²/(g d)
      with floor 0.18 (the reproduction used Orkiszewski's form), slip 24 cm/s,
      acceleration in every pattern, the authors' own mist-film constants, and the
      transition evaluated at the boundary gas rates with a modified gas density.
    - Yocum (1973): above N_f² = 4 the friction factor is Colebrook at the mixture
      Reynolds number, as in the paper; chart nodes re-digitised from the original.
    - Chew & Connally (1959): A and b from the authors' table (to Rs = 1600 scf/STB);
      the unsourced values above it are replaced by an extrapolation with a warning.
    - Aziz, Govier & Fogarasi (1972): no kinetic term in the transition, as in the
      authors' program.
    - Mukhopadhyay oil–water holdup (published as Mukherjee, Beggs & Brill 1981): the
      downhill equation's Froude exponent is 0.0965, not 0.2093 (the Reynolds exponent
      of the authors' alternative equation); downhill water holdup changes by
      N_Fr^0.11 (±25 % for N_Fr between 0.1 and 10).
    - Default polished-rod motion traced to Laine, Cole & Jennings (1989).
- **Charts settled against two reproductions**: Hagedorn & Brown CN_L (was 3–9 % low
  above N_L = 0.02), the rising limb of Duns & Ros F6, one column and one node of
  Thom's multiplier (Pearson), and the gas-in-water solubility grid (errors up to
  22 % with the coarse grid).
- Water: one salinity conversion (from Brill & Beggs' brine-density chart) instead of
  two unsourced constants; brine-viscosity factor as printed.
- Citations: Dukler holdup chart, Guzhov & Litvinov, Olujić reproductions, Fancher &
  Brown data range.

- Documentation no longer over-claims: array inputs are supported by the fluid-property
  functions only; range warnings exist only where a correlation's published range is
  coded; one status wording (alpha) throughout.

- Downward flow patterns checked against the Barnea, Shoham & Taitel (1982) papers:
  vertical downflow now has bubble flow in wide pipes and the maximum-packing line
  includes the bubble rise velocity; downward slopes to −10° (was −15°) use the
  near-horizontal model with the paper's Froude-number wave criterion and h_L/D = 0.35
  for annular flow. Only flow-pattern labels change, not pressure gradients.

- A traverse that crosses the bubble point no longer fails with Dukler or Eaton
  (division by zero at an all-liquid segment end).
- Every correlation called directly with a state without gas or without liquid uses the
  single-phase model.
- Mukherjee & Brill no longer overflows at large exponents.
- Physical bounds: Beggs & Brill and Pearson holdup at most 1; Orkiszewski slug density
  between the phase densities and friction not negative.
- Eaton's friction chart is read within its printed range (with a
  `CorrelationRangeWarning`) instead of being extrapolated.
- The rod-pump tubing traverse keeps every fluid option (e.g. measured viscosities).
- No overflow warning for saturated black-oil states.
- Silent results now warn: a traverse that stops early; a rod-pump run that stops early
  (card points not reached are NaN instead of an earlier cycle's values); a plunger that
  hardly moves; a negative polished-rod load.
- The rod load and stress envelopes include the pump end.
- `simulate()` runs until the card is periodic by default (it used a fixed 15 s, which
  left a transient at higher pumping speeds: up to 9 % on the minimum polished-rod load
  at 15 strokes/min); a `ConvergenceWarning` reports a card that is not yet periodic.

### Changed

- **Woelflin emulsion viscosity:** the emulsion inverts at 60 % water (the end of
  Woelflin's data, within the 60–70 % of Brill & Beggs 1991), not at 35 %, which had no
  source. Above 35 % water the liquid viscosity is therefore higher: it follows
  Woelflin's medium-emulsion curve up to 60 %, and blends toward water only above that
  (about 1.3× the previous value at 40 % water, 2.9× at 50 % and 6.7× at 60–80 %).
- Egbogah & Ng (pour-point form): one constant restored to its published value
  (0.9581957; effect below 10⁻⁵).
- Glasø, Kartoatmodjo & Schmidt, Egbogah & Ng, Dranchuk & Abou-Kassem, Woelflin and
  Minami & Brill checked against published reproductions; citations and evidence
  levels updated. Every method now has published evidence except the parts of Olujić
  listed on the verification page.

## [0.1.0a4] - 2026-11-29

Fourth pre-release: the Chawla, Olujić and one-point viscosity methods checked against
their original papers or published reproductions, the Lockhart & Martinelli fits limited
to the published range, and an evidence level for every method on the verification page.

### Added

- Verification page: the evidence each method has (original publication, a reproduction
  cited *apud*, or the reference implementation only), method by method.

### Changed

- The one-point dead-oil viscosity method (`singh`) is now verified through two
  independent reproductions of Puttagunta, Miadonye & Singh (1992); citations and
  documentation updated (no change in results).
- **Olujić** checked against two reproductions of the original (Awad 2007; Moreno Quibén
  2005): in the β region (bubble and plug flow) the mixture viscosity is the harmonic
  mean μ_L/[1 − x(1 − μ_L/μ_G)], as printed by Awad (was the quality-weighted arithmetic
  mean); β-region friction changes by −70 % to +20 %. The regions are now reported as
  bubble (β) and unknown (α, which spans wavy, slug and annular flow) instead of slug
  and annular. The documentation states which parts come only from the reference
  implementation.
- Lockhart & Martinelli: the curve fits are evaluated only within the range of the
  published curves (X = 0.01–100 for turbulent–turbulent flow, 0.01–10 otherwise, Brill &
  Beggs 1991, Fig. 4.7); beyond it φ_L is held at the end value with a warning. One fit
  diverged above X ≈ 10 (φ_L = 3.9 at X = 100 against about 1.1 on the chart).

- Chawla holdup checked against both original papers. The ε chart (Chawla 1968) was
  re-digitised: the old table had no nodes between ε-parameter values of 0.004 and 0.2
  and read up to 11 % low there, which made the holdup up to about 7 % low. The holdup
  chart (Chawla 1969) matched within 3 % up to ε ≈ 0.07; its ε = 0.1 node was re-read
  (was up to 6 % low). The documentation now states the method's limits.

## [0.1.0a3] - 2026-11-29

Third pre-release: Hasan & Kabir for deviated wells, and the Pearson method checked
against the original MIT report.

### Fixed

- **Pearson (Griffith et al. 1973)** checked against the original MIT report: the
  slug/annular transition is piecewise in the dimensionless liquid velocity (above 1.5,
  annular needs v_sg ≥ (7 + 0.06 ρ_L/ρ_G) v_sl in superficial velocities; below, the
  0.9 + 0.6 N_L line), and friction is the liquid-only value at the mixture mass flux
  divided by the liquid density (was the slip mixture density, overstating friction by
  ρ_L/ρ_s). The report's worked example is reproduced.

### Added

- Hasan & Kabir for **deviated wells** (Hasan & Kabir 1988, "Predicting multiphase flow
  behavior in a deviated well"): the bubble/slug boundary scales with cos θ and the
  Taylor-bubble rise velocity with √(cos θ)(1 + sin θ)^1.2, θ being the deviation from
  vertical; the other relations are unchanged, as in the paper. Previously only the
  hydrostatic term depended on inclination. Downward flow is outside the model and
  now warns.

## [0.1.0a2] - 2026-11-29

Second pre-release. Equations, constants and charts checked against Brill & Mukherjee
(1999), Brill & Beggs (1991), ASTM D341-17 and the original papers of Hasan & Kabir,
Trube, Shiu & Beggs, Barnea and Griffith & Wallis. Several results change; see below.

### Added

- `shiu_beggs_relaxation_distance(..., wellhead_pressure=...)`: the more accurate
  Set 1 correlation of Shiu & Beggs (1980) when the wellhead pressure is known.
- Worked examples of Brill & Beggs (1991), chapters 3 and 4, added as tests
  (12 examples, vertical wells and a gas pipeline).
- `orkiszewski_modified`: Orkiszewski's method with continuous liquid-distribution
  coefficients at v_m = 10 ft/s and the no-slip density floor in slug flow, as given by
  Brill & Mukherjee (1999), Eqs. 4.80–4.84.

### Changed

- Trube compressibility follows Trube's (1957) procedure: the pseudo-critical
  temperature comes from the oil gravity **and** its bubble-point pressure at 60 °F
  (Standing), and the pseudo-critical pressure from the gravity curve at that
  temperature. Both charts re-digitised from the original paper. Brill & Beggs
  Example 2.2 is reproduced within 6 % (was 20 %).
- Shiu & Beggs (Set 2) uses the printed constant 0.0149 (was e^−4.2051 = 0.014918).
- Beggs & Brill with Palmer factors: the 0.924 factor applies to uphill flow only;
  horizontal holdup is no longer corrected (Brill & Beggs 1991).
- Barnea's annular-flow transition uses the gas friction coefficients 0.046 and 0.2
  (was 0.042), the values used for the liquid film; Barnea (1986) does not print the
  gas values. The minimum gas velocity for annular flow decreases by about 5 %.
- The measured-viscosity dead-oil methods (`astm_d341`, `singh`) convert between
  dynamic and kinematic viscosity with the oil density from the ASTM D1250-80 /
  API MPMS 11.1 crude-oil volume correction factor, replacing an unsourced linear
  temperature correction of the oil specific gravity. The oil density changes by
  about 0.5 % for typical oils, and up to about 5 % for very light oils far from 60 °F.

### Fixed

- **Lockhart & Martinelli friction was too low by a factor φ_L** (about 4× at X = 1 and
  30× in a typical gas pipeline): the DeGance & Atherton curve fits give φ_L, and the
  multiplier is φ_L². The viscous/turbulent limit is now Re = 1000, and the single-phase
  gradients (also used by the Lockhart & Martinelli holdup) use the pipe's roughness
  instead of commercial steel. Brill & Beggs (1991) Example 4.5 is reproduced.
- Oliemans: friction factor at the pipe's relative roughness.
- ASTM D341 low-viscosity terms: two constants corrected to ASTM D341-17
  (2.65868 and −0.0038138; effect on viscosity below 10⁻⁵).
- **Charts re-digitised** from Brill & Beggs (1991): Hagedorn & Brown secondary
  correction ψ (was up to 0.09 low, i.e. holdup up to 6 % low), Poettmann & Carpenter
  (13-19 % low on the steep part), and the whole Baxendell & Thomas curve, which
  follows Poettmann & Carpenter at low rates (the friction factor was extrapolated
  there and up to 4× too low). The Poettmann & Carpenter chart now starts at
  d v ρ = 1.97 lbm/(ft·s), as published; lower values are extrapolated with a warning.
- **Free-gas gravity** below the bubble point is now the material-balance value, capped
  by the total gas gravity (Brill & Beggs 1991). Previously it was always set to the
  total gas gravity, overstating free-gas density and viscosity (by about 17 % in the
  book's example).
- **Trube compressibility chart**: the reduced-pressure node labelled 7 held the
  values of the Pr = 4 curve; both curves are now included. Undersaturated-oil
  compressibility from Trube changes by up to a factor of 2 for Pr between 3 and 10.
- Hasan & Kabir now follows the model summarised in the Appendix of the 1988 paper
  (with the 1989 erratum): the paper's own flow-pattern transitions (bubble/slug at
  f_g = 0.25, dispersed bubble, Hewitt & Roberts churn boundary, annular), churn-flow
  distribution parameter 1.15, slug/churn friction on ρ_L(1 − f_g) with the liquid
  Reynolds number, and bubble-flow equations for dispersed bubble flow.

## [0.1.0a1] - 2026-11-29

First public pre-release. Some constants are still being checked against the original
publications; see [Verification status](https://rodlift.andrefellipelabs.com/verification/).

### Fixed (verification)

- Duns & Ros mist-flow film-roughness constants (0.0749, 0.3713, exponent 0.302,
  threshold 0.005) — affects Duns & Ros, Orkiszewski, Aziz et al. and Chierici et al.
  in mist and transition flow.
- Corrections confirmed against Brill & Mukherjee (1999), *Multiphase Flow in Wells*:
  Aziz et al. slug-flow friction f ρ_L H_L v_m²/(2d); Chierici et al. bubble/slug
  boundary floor 0.13 and bubble-rise velocity v_b = 0.2 v_m + C₁√(gd) at high liquid
  Reynolds numbers; Beggs & Brill with Palmer factors keeps the uphill holdup at or
  above the no-slip holdup; Mukherjee & Brill uses the uphill coefficient set for
  horizontal flow; minimum diameter for bubble flow 19.01[…]^½ without margin.
- Worked examples 4.2–4.7 of Brill & Mukherjee (1999) added as tests.
- References: rod–fluid annulus damping now credited to Lea (1991); one-point
  viscosity method to Puttagunta, Miadonye & Singh (1992); corrected author name in
  Taitel, Barnea & Dukler (1980); salinity correction of gas solubility credited to
  Dodson & Standing (1944); completed pages and titles of several references.

### Added

- `rodlift.units`: SI/oilfield unit conversions and standard conditions.
- `rodlift.pvt.oil`: solution GOR and bubble point (Standing, Lasater, Vasquez–Beggs,
  Glasø, Kartoatmodjo–Schmidt), saturated oil FVF, undersaturated compressibility
  (Trube, Vasquez–Beggs), dead-oil viscosity (ASTM D341, Beal, Beggs–Robinson,
  Egbogah–Ng, Glasø, Singh), live-oil viscosity (Chew–Connally, Beggs–Robinson),
  undersaturated viscosity (Beal, Vasquez–Beggs), dissolved-gas gravity (Katz).
- `rodlift.pvt.gas`: pseudo-critical properties with Kay mixing and Wichert–Aziz
  correction, Dranchuk–Abou-Kassem z-factor, gas FVF, density and Lee viscosity.
- `rodlift.pvt.water`: gas solubility in brine, water FVF and viscosity.
- `rodlift.pvt.liquid`: oil–water viscosity (volumetric, Woelflin emulsion) and
  gas–liquid surface tension (Baker–Swerdloff, Hough et al.).
- `rodlift.pvt.BlackOil`: combined black-oil fluid model with optional laboratory PVT
  table.
- `rodlift.flow`: `FlowState` / `GradientResult` API, `pressure_gradient` dispatcher and
  single-phase gradient.
- 24 multiphase pressure-gradient correlations: Poettmann–Carpenter, Baxendell–Thomas,
  Fancher–Brown, Hagedorn–Brown (original and modified), Beggs–Brill (original and with
  Palmer's corrections), Orkiszewski, Duns–Ros, Chierici et al., Aziz–Govier–Fogarasi,
  Griffith et al. (Pearson), Mukherjee–Brill, Hasan–Kabir, Dukler (four holdup options),
  Eaton, Lockhart–Martinelli, Oliemans, Olujić, Guzhov and Yocum.
- `rodlift.flow.holdup`: seven liquid-holdup correlations.
- `rodlift.flow.patterns`: mechanistic flow-pattern prediction (Taitel–Dukler,
  Taitel–Barnea–Dukler, Barnea et al.) for all inclinations.
- `rodlift.flow.friction`: Colebrook / Duns–Ros rough-wall and smooth-pipe factors.
- `rodlift.flow.oil_water`: in-situ water holdup and liquid density of flowing oil–water
  mixtures (no slip, Guzov–Litvinov, Mukhopadhyay).
- `rodlift.traverse`: pressure and temperature traverses along wells and pipelines —
  multi-section geometry, marching with or against the flow with any correlation,
  linear or Shiu–Beggs/Ramey temperature profiles, Flanigan hilly-terrain correction,
  optional mechanistic flow patterns per segment.
- `rodlift.rodpump`: predictive sucker-rod pumping simulation — damped wave equation
  for tapered strings (up to four sections), Fourier polished-rod motion, pump chamber
  with liquid and gas compressibility and tubing stretch, rod–fluid viscous damping;
  surface and downhole dynamometer cards, load and stress envelopes, valve spacing,
  pump displacement and surface liquid rate.

[Unreleased]: https://github.com/andrefellipe/rodlift/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/andrefellipe/rodlift/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/andrefellipe/rodlift/compare/v0.7.0...v1.0.0
[0.7.0]: https://github.com/andrefellipe/rodlift/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/andrefellipe/rodlift/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/andrefellipe/rodlift/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/andrefellipe/rodlift/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/andrefellipe/rodlift/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/andrefellipe/rodlift/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/andrefellipe/rodlift/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/andrefellipe/rodlift/compare/v0.1.0a4...v0.1.0
[0.1.0a4]: https://github.com/andrefellipe/rodlift/compare/v0.1.0a3...v0.1.0a4
[0.1.0a3]: https://github.com/andrefellipe/rodlift/compare/v0.1.0a2...v0.1.0a3
[0.1.0a2]: https://github.com/andrefellipe/rodlift/compare/v0.1.0a1...v0.1.0a2
[0.1.0a1]: https://github.com/andrefellipe/rodlift/releases/tag/v0.1.0a1
