---
description: >-
  What changes for code written for an earlier release of rodlift, release by release:
  numbers, errors and warnings, and the names that are deprecated or removed.
---

# Upgrading

What changes for code that was written for an earlier release, with the newest release
first. Read down to the release that you have. Each section says which numbers move,
what is refused or reported that passed before, and which names change. The
[changelog](changelog.md) has every change of a release, under the number of its issue.

From 1.0.0 on, a public name is removed only in a new major version. What a 1.x release
deprecates works, with its warning, in every 1.x release, and is removed in 2.0
([Stability of the API](scope.md#stability-of-the-api)).

## Before you upgrade

Run your code with the release that you have, and let Python show every deprecation
warning:

```bash
python -W always::DeprecationWarning your_script.py
python -m pytest -W error::DeprecationWarning
```

Python shows a `DeprecationWarning` by default only when it comes from the script that
you run; `-W always::DeprecationWarning` also shows those from the modules that your
script imports. Each warning gives the file and line of your code that uses the old
form, and the message names its replacement and the release that removes it. pytest
lists the warnings of a test run at its end, and `-W error::DeprecationWarning` makes a
test that issues one fail.

A number that moves comes with no warning. Run a few of your own wells with the two
releases, and compare what they give.

## From 1.1.0 to 1.2.0

1.2.0 is not released yet: this is what has changed since 1.1.0. No public name is
removed. These changes move numbers:

- **The viscosity of an oil with little or no gas** (#531) is lower above its bubble
  point, and with it the friction of its flow. `BlackOil` does not take it above the
  viscosity that the oil has without its gas at the same pressure. In random oils
  without gas of 12 to 45 °API, at 1 to 50 MPa, it is lower by 23 % at the median and by
  92 % at most. An oil with 50 m³/m³ of gas or more has the viscosity that it had, up to
  50 MPa.
- **`dukler`** (#530, #298) reads its holdup chart in another way between two curves. In
  6,000 random level flows the holdup is lower by 3.5 % at the median, and the friction
  higher by 0.7 %.
- **`hasan_kabir`** (#528) has bubbly flow in some flows, mostly of liquid, that it took
  for annular. In one well of 3,000 m the pressure at the bottom is 30.1 MPa where it
  was 37.0 MPa.
- **`mukherjee_brill`** (#527) has no value for a viscous liquid with which its equation
  gives a pipe full of liquid: in a vertical pipe, from 89 mPa·s for an oil of 900 kg/m³
  with a surface tension of 30 mN/m. It raises `CorrelationDomainError` where it
  returned a holdup of 1, and a traverse stops there with the status
  `"out_of_correlation_domain"`. Take another method for such an oil.
- **The pump of a pumped-off well** (#110) is simulated as it fills. The `pump` of a
  `rod_pump_operating_point` has the loads and the cards of a pump that fills partly,
  where it had those of a full one. The rate and the pressures of the point are as
  before. Its status can be `"pump_tagging"` where it was `"pumped_off"`, and the other
  way. Such a point took one simulation, and takes 11 at the median.
- **A pump that tags** (#493) has other results where its travelling valve closes a
  second time on the way down. Of 455 pumps that tag in 4,000 random wells, the loads of
  65 move by more than 0.1 % of their range and those of 3 by more than 10 %. A pump
  that does not tag has the same results to the last digit.

Three more move little. A run whose cycles differ in turn ends sooner, with loads within
0.03 % of their range (#216). `"astm_d341"` moves by up to 5 × 10⁻⁸ (#490). And
`rodlift.pvt.oil.bubble_point_pressure` returns no less than standard pressure (#533).

What is refused or reported, where it passed before:

- **Errors.** `InvalidInputError` for an argument that is not possible in a function of
  one correlation of `rodlift.pvt`, such as a negative solution GOR, a viscosity of zero
  or an infinite value (#533), and for a `tolerance` of `operating_point` below
  2.2 × 10⁻¹⁶ (#534).
- **Warnings.** A `CorrelationRangeWarning`, with no change of number, from
  `aziz_govier_fogarasi`, the default method for wells, in mist flow (#526); from
  `guzhov` in a line of wet gas (#529); from `hasan_kabir` in annular flow with much
  liquid (#528); from `mukherjee_brill` for a liquid more viscous than that of its paper
  (#527); and from `oil.undersaturated_oil_viscosity` with the method of Vazquez & Beggs
  above a bubble point below 0.97 MPa (#531). A `SimulationWarning` where the tubing
  above a pump is computed as gas (#510). A `RodliftWarning` from a traverse for a
  `PVTTable` without a temperature, where the temperature changes by more than 10 K
  along the pipe (#532). Code that turns warnings into errors may meet them.
- **Warnings that have gone, or that read otherwise.** From a water cut of 0.99999 on,
  nothing is said of the oil (#524). `dukler` gives no `ConvergenceWarning` (#530). The
  warning of a pump that does not pump no longer has the words `gas lock` (#509).

Names and data:

- **`pump_stroke` of a diagnosis is `plunger_travel`** (#511).
  `DiagnosticResult.pump_stroke` works, with a `DeprecationWarning`, until 2.0. The JSON
  of the command and of the server has both keys until then.
- **The results of a pump have two fields more**, `fillage` and `liquid_fraction`
  (#110).
- **A case with a `PVTTable`** has the key `temperature` where 1.2.0 writes it, and
  1.1.0 refuses a case that has it (#532).

## From 1.0.0 to 1.1.0

No public name is removed or renamed. The numbers of `diagnose` move in their last
digits, with both of its methods: finite differences carry the load down the string
(#437), and the Fourier method takes its products in real arithmetic (#436). Four more
changes can reach a program that ran with 1.0.0:

- **Results.** `RodPumpResult.to_dict()["motion"]` has one key more, `"type"` (#381). A
  traverse that cannot meet its tolerance stops trying sooner, and the numbers of such a
  result, whose status is `"not_converged"`, can differ (#428). A fluid with an empty
  `viscosity_reference` is the fluid without one, where every method of the dead-oil
  viscosity that uses no measured point ended in an `IndexError` (#420).
- **Errors.** `InvalidInputError` for a rod string that a stress wave takes longer than
  one pumping cycle to travel, and from `simulate` for a pumping speed of 400
  strokes/min or more when `cycles` is not given (#435); for a length or a diameter of a
  pipe, and for a number of a rod pump, of its motion or of a surface card, below 1e-30
  or above 1e30 (#429); for an inflow relationship whose maximum rate is zero or
  infinite (#429); for a damping with which the numbers of `diagnose` at the pump are
  not finite, where it gave NaN (#429); and for a whole number beyond a float, where
  Python raised a `ValueError` or an `OverflowError` (#423). `CorrelationDomainError`
  where a correlation has no value at a state and the arithmetic of Python failed
  (#429), and from `simulate` for an intake pressure at which the fluid model has no
  value (#433).
- **Warnings.** `diagnose` gives a `UnitsWarning` or a `SimulationWarning` for a surface
  card that is probably a mistake (#434). A correlation that is outside its chart says
  so once for a traverse, with the range of what was read, where it said so at each step
  (#427). A traverse that stops trying to meet its tolerance says so with a
  `ConvergenceWarning` (#428).
- **Time and memory.** A diagnosis takes the memory of its card and not of its whole
  grid, with the same results to the last bit (#448). A long text is refused as a
  quantity or as the designation of a pumping unit in a time in proportion to its length
  (#461, #432).

## From 0.7.0 to 1.0.0

### What 1.0.0 removes

1.0.0 removes what 0.1.0 to 0.4.0 deprecated (#104). Each of these forms issued a
`DeprecationWarning` from the release that deprecated it on, and from 0.6.0 on the
warning said that the form is removed in 1.0 and named what replaces it. What 0.6.0
deprecated is not removed: it works, with its warning, in every 1.x release, and is
removed in 2.0 (the changelog lists it under *Deprecated* of 0.6.0).

| In 0.x | In 1.0 | Deprecated in |
|---|---|---|
| `simulate(..., fluid_viscosity=...)` | `damping_viscosity=...` | 0.3.0 |
| `rod_pump_operating_point(..., fluid_viscosity=...)` | `damping_viscosity=...` | 0.3.0 |
| `rod_pump_operating_point(..., liquid_viscosity=...)` | `slippage_viscosity=...` | 0.3.0 |
| `z_factor_dranchuk_abou_kassem(..., tol=..., max_iter=...)` | `tolerance=...`, `max_iterations=...` | 0.3.0 |
| `flow_state(..., props=...)` | `properties=...` | 0.3.0 |
| `AirCounterbalance(pressure_bottom=..., pressure_top=...)`, and the attributes of these names | `bottom_pressure`, `top_pressure` | 0.3.0 |
| `shiu_beggs_relaxation_distance` with the arguments after `mass_rate` by position | the same arguments by name: `shiu_beggs_relaxation_distance(mass_rate, diameter=..., api=..., ...)` | 0.3.0 |
| `minimum_points_per_cycle(rods, motion)` | Nothing: `simulate` resolves a rod section of any length. `default_points_per_cycle(rods, motion)` gives the number of points that it chooses. | 0.4.0 |
| `liquid_compressibility(fluid, pressure, temperature)` | Nothing: `simulate` no longer uses it. `rodlift.pvt.oil.oil_compressibility` gives the compressibility of the oil. | 0.4.0 |
| the method name `"vasquez_beggs"` | `"vazquez_beggs"`, the authors' spelling | 0.1.0 |
| the method name `"guzov_litvinov"` | `"guzhov_litvinov"` | 0.1.0 |
| the statuses `"under_resolved"` and `"plunger_not_converged"` of `RodPumpResult`, and `"plunger_not_converged"` of `RodPumpOperatingPoint` | Nothing: they have not been returned since 0.4.0. | 0.4.0 |

An old form fails as an unknown name or argument does, with no warning first:

- an argument by its old name, or an argument of `shiu_beggs_relaxation_distance` after
  `mass_rate` by position, raises `TypeError`;
- a removed function or attribute raises `AttributeError`, and `ImportError` in an
  `import`;
- an old method name raises `InvalidInputError`, whose message lists the valid names;
- a result built with a removed status raises `InvalidInputError`. A comparison such as
  `result.status == "under_resolved"` is never true, and `mypy --strict` reports it.

### The numbers that move

- **The default method for wells is `aziz_govier_fogarasi`** (#338), in the place of
  `hagedorn_brown_modified`, in `tubing_outflow`, in `discharge_pressure` and for the
  tubing in `SimulationOptions`. Where a pump lifts gas and no method is named, the
  discharge pressure rises and the loads with it: in *Designing a rod-pumped well* the
  peak polished-rod load is 10,960 lbf in the place of 10,347. To keep the method of
  0.7.0, name it: `method="hagedorn_brown_modified"` in the first two, and
  `options=SimulationOptions(tubing_correlation="hagedorn_brown_modified")` in `simulate` and `rod_pump_operating_point`.
  [Scope and limitations](scope.md) has the reasons, under *The default method for
  wells*.
- **The tubing of the rod pump has the roughness of every other pipe** (#283),
  4.572e-5 m in the place of 1.83e-4 m. In the simulations of eight wells the discharge
  pressure moved by 0.12 % at most; that of 1,000 m of 7/8 in rods in 2 7/8 in tubing
  falls by 0.11 % at 20 m³/d and by 8.42 % at 600. Pass `roughness=1.83e-4`, or
  `tubing_roughness` in `SimulationOptions`, to keep the roughness of 0.7.0.
- **`hagedorn_brown_modified` takes the acceleration term of Duns & Ros** (#270). Its
  numbers move where the gas moves fast: in a sample of 200 wells the bottomhole
  pressure falls by 3.4 % at most, and five traverses that stopped in critical flow at
  the wellhead now reach the bottom.
- **The Taylor bubble of `orkiszewski`, `orkiszewski_modified` and `chierici` rises at a
  root of its equation** (#274). In a viscous liquid the iteration stopped far from it,
  as at 1.73 times the root in an oil of 50 mPa·s, and the three methods change there.
- **A card without crank angles starts at the bottom of the stroke** (#309) in
  `torque_analysis` and `optimum_counterbalance`, which read it one step late. Give
  `crank_angle` to keep the reading of 0.7.0.

Three more move the fluid properties in their last digits (#334, #289, #396), and the
other results with them. A traverse through a change of flow pattern can move by up to
10⁻⁴ of its end pressure.

### What is refused or reported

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
  atmosphere is marched from its start (#302), and one whose pressure would rise above
  1 GPa stops with `"out_of_correlation_domain"` (#301).
- **Results of the rod pump.** The load envelope of `diagnose` has the form of that of
  `simulate`, with a change of rod diameter twice in `depth`, and
  `rod_string_loading(...).ok` can be true for a diagnosed card (#266).
  `optimum_counterbalance(criterion="minimum_load_factor")` returns 0 where it returned
  a negative moment (#280). The arrays of a `TorqueComponents` are read-only, and a
  `PVTTable` compares by value (#288).

## From 0.6.0 to 0.7.0

No name of the API was removed or renamed; `rodlift.units` gains converters. One change
moves numbers that every user sees:

- **Every rod-pump result changes a little** (#159). The rod-fluid damping now changes
  when a valve opens or closes, not from the next time step on. With the default time
  step the peak polished-rod load moves by 0.02 % of the load range or less in 99 of 100
  wells; with time steps much longer than the default the loads of a card move by up to
  2 % of their range.

The other changes refuse or report what passed before without a word:

- **Errors.** Measured viscosities that a method cannot use are refused with
  `InvalidInputError` when the fluid is created, where they gave NaN or an oil that
  thickens as it is heated: for `astm_d341` a point below 0.21 cSt and two points of
  which the hotter is not the less viscous (#203, #213); for `singh` a point at or below
  0.135 cSt, and a point measured above 100 °F with more than the highest viscosity of
  the equation there (#211).
- **Warnings.** A `CorrelationRangeWarning`, with no change of number, for a flow beyond
  the end of a chart in eight pressure-gradient methods and three holdup functions
  (#201, #217), for Minami & Brill's holdup below the gas velocities of its data (#218),
  for `astm_d341` beyond either end of its equation (#203, #212), and for a `singh`
  point not measured at 100 °F (#211). Code that turns warnings into errors may meet
  them.
- **Traverses.** Every pipe section ends at a node at its end, with no segment of no
  length (#197), and a traverse that cannot go on in the last sliver of a section ends
  there with its status, where it did not return (#215).

## From 0.5.0 to 0.6.0

Two changes cannot be announced by a warning, and code written for 0.5.0 runs on with
other numbers until it is checked:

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
  the renamed arguments and attributes that the changelog lists under *Deprecated*, warn
  and work until 2.0. What was deprecated up to 0.5.0 is removed in 1.0.
- **Private names.** Twelve undocumented helpers of the flow correlations and the
  constants `G` and `P_ATM` of four modules have a leading underscore.
- **Numbers.** The discharge pressure of a rod-pumped well with a viscous liquid in
  laminar flow rises (#147), and `rod_pump_operating_point` returns another point for a
  pump that tags (#129). Nothing else was meant to change a number.

The changelog has the changes of the releases before 0.6.0.
