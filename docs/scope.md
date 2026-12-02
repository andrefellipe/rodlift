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
- **Arrays.** The fluid-property functions and `BlackOil.properties` accept scalars or
  NumPy arrays. The flow correlations, traverses and the rod-pump simulator work on one
  state or one well at a time.

## Multiphase flow and traverses

- **Steady state.** Pressure gradients and traverses are steady-state; there is no
  transient (slugging, start-up, shut-in) model.
- **Correlations, not a mechanistic simulator.** The 25 pressure-gradient correlations
  are the published methods, each with its own regime of validity (vertical wells,
  pipelines, pipe sizes, fluids). Pipeline methods used on slopes add a hydrostatic term
  from their holdup, which their authors did not test. The mechanistic flow-pattern maps
  give a flow-pattern label only; they do not change the gradient of any correlation.
- **Temperatures** follow a linear profile or the Shiu & Beggs relaxation-distance
  model; there is no coupled energy balance.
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
  are not included.
- **Diagnostic analysis** (`diagnose`) computes the pump card and the rod-load profile
  from a measured surface card (position and load equally spaced in time over one
  cycle), by finite differences or Fourier series, with a damping coefficient that is
  given or estimated from the hydraulic power (`estimate_damping`). The damping is
  constant over the cycle and the rod string has one material; converting a
  load-versus-position card to a time series is left to the user.
- **Plunger slippage** (`plunger_slippage`, `plunger_clearance`) is a separate
  calculation from the empirical equations of Patterson et al. or laminar gap-flow
  theory; `simulate` does not subtract it from the delivered rate. The empirical
  equations were fitted to water tests with 1.5-2 in metal plungers; soft-packed
  plungers, worn or scored barrels and leaking valves are not modelled.
- **Design checks** (`rod_string_loading`, `check_pumping_unit`) compare a simulated or
  diagnosed card with the rod material and the pumping unit's ratings: the modified
  Goodman diagram for steel rods (API RP 11BR, with the high-strength and
  premium-connection variants given by Takacs), the API Spec 11E torque, structure and
  stroke ratings read from the unit designation, the critical pumping speed (Takacs
  Eq. 5.4) and the reducer rating speed. They check a given design; rodlift does not
  design taper lengths or select a unit. Fiberglass rods, slimhole-coupling derating
  tables and corrosion allowances other than the service factor are left to the user.
- **Pump intake pressure from a fluid level** (`pump_intake_pressure`): casinghead
  pressure, a stepwise static gas column and the annular liquid column, lightened by the
  gas bubbling through it after Hasan, Kabir & Rahman (1988). The liquid column has one
  density (no oil-water layering), and the churn regime above a void fraction of about
  0.55 is not modelled.
- **Not included yet:** prime-mover sizing, rod-string taper design.
- **Pump model.** Free gas and liquid compressibility in the pump chamber, downhole gas
  separation, anchored or unanchored tubing. The intake pressure is an input: a
  pumped-off well (fluid pound from a falling fluid level) is not modelled. Pump
  tagging is detected and stops the run.

## Inflow performance and nodal analysis

- **Empirical inflow relationships** (`rodlift.inflow`): constant productivity index,
  Vogel with Standing's flow efficiency, Fetkovich, Brown's composite curve and Wiggins'
  three-phase curves. They describe the present stage of depletion of a vertical well
  in boundary-dominated flow; transient flow, future performance, horizontal wells and
  gas wells are not covered.
- **Nodal analysis** (`rodlift.nodal`) finds a single operating point: for a flowing
  well at the bottom of the tubing (no chokes, flowline or separator), for a rod-pumped
  well at the pump intake, with the pump at the perforations or a fixed pressure
  difference between them. A pumped-off well is reported, not simulated (the pump would
  run partly empty).

## Numerical behaviour

- Results are computed in double precision and checked against a separately maintained
  single-precision reference implementation; agreement is a few parts in 10⁵.
- Iterative solvers report non-convergence with `ConvergenceWarning`; traverses and
  rod-pump runs that stop early report it with a warning and a `status` field.
- Inputs that look like the wrong units (for example °C instead of K) emit a
  `UnitsWarning`; non-physical inputs raise `InvalidInputError`, a subclass of
  `ValueError`. Rod-pump simulations that need attention emit `SimulationWarning`.

## Stability of the API

Until 1.0, rodlift may still rename or remove public functions and arguments, but never
silently: the old name keeps working for at least one release and emits a
`DeprecationWarning` that names the replacement, and the change is listed under
*Deprecated* in the changelog. From 1.0 on, the project follows semantic versioning:
breaking changes only in a new major version. Results may change in any release when a
bug is fixed or an equation is corrected; such changes are listed under *Fixed*.

## Use of results

rodlift is distributed under the Apache License 2.0, without warranty. Its results are
estimates from published correlations and simplified models; engineering decisions
should rest on field data and professional judgement.
