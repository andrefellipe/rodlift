# Getting started

## Installation

```bash
pip install rodlift
```

## A black-oil fluid

```python
from rodlift import units
from rodlift.pvt import BlackOil, Correlations

fluid = BlackOil(
    api=30.0,
    gas_sg=0.75,
    gor=units.scf_per_stb_to_m3_per_m3(500),  # m³/m³
    water_cut=0.3,
    correlations=Correlations(solution_gor="vazquez_beggs", oil_fvf="vazquez_beggs"),
)

props = fluid.properties(pressure=10e6, temperature=units.degf_to_k(180))
props.bubble_point   # Pa
props.bo             # m³/m³
props.oil_viscosity  # Pa·s
```

`properties` broadcasts over arrays, so a whole pressure/temperature profile is a
single call:

```python
import numpy as np

p = np.linspace(1e6, 30e6, 100)
t = np.linspace(320.0, 370.0, 100)
profile = fluid.properties(p, t)
```

## Individual correlations

```python
from rodlift.pvt import gas, oil

rs = oil.solution_gor(8e6, 350.0, api=35, gas_sg=0.8, method="glaso")  # m³/m³
z = gas.z_factor(15e6, 360.0, gas_sg=0.7, y_co2=0.05)
```

## Warnings

rodlift warns instead of failing silently. All warnings derive from
`rodlift.exceptions.RodliftWarning`:

- `CorrelationRangeWarning` — a correlation whose published range is coded was used
  outside it (the value is still returned). Many correlations have no range check.
- `ConvergenceWarning` — an iterative solver stopped before its tolerance.
- `UnitsWarning` — an input looks like the wrong units (e.g. °C instead of K): a
  pressure outside 5 kPa to 1 GPa, a temperature outside 200 to 700 K or, in a traverse,
  a liquid rate that would flow at 100 m/s or more. The functions of one correlation
  check it as the fluid model does, and refuse a pressure, a temperature or a gravity
  that is not positive with `InvalidInputError`.
- `SimulationWarning` — the result of a rod-pump run needs attention (e.g. a plunger
  that reaches the standing valve, or one that hardly moves); see the result's `status`.
  `diagnose` issues it for a surface card that is not one whole cycle.
- `RodliftWarning` itself — a traverse stopped early (see the result's `status`), or
  some other input or result is unusual.

Turn them into errors with the standard `warnings` module if you prefer strictness:

```python
import warnings
from rodlift.exceptions import RodliftWarning

warnings.simplefilter("error", RodliftWarning)
```

## A pressure traverse

Flowing bottomhole pressure of a vertical well from its wellhead pressure:

```python
from rodlift import units
from rodlift.pvt import BlackOil
from rodlift.traverse import Pipe, pressure_traverse

well = Pipe.vertical_well(depth=2000.0, diameter=0.062)  # m
fluid = BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3)

result = pressure_traverse(
    well,
    fluid,
    liquid_rate=300 * units.M3_PER_DAY,  # 300 m³/d of stock-tank liquid, in m³/s
    pressure=1.5e6,                      # wellhead pressure, Pa
    start="outlet",                      # march down, against the flow
    inlet_temperature=units.degc_to_k(80),
    outlet_temperature=units.degc_to_k(30),
    method="hagedorn_brown_modified",
    temperature_model="shiu_beggs",
)
result.end_pressure   # flowing bottomhole pressure, Pa
result.holdup         # liquid holdup per segment
result.pressure       # Pa at the segment ends, from the inlet (bottom) to the outlet (wellhead)
```

The correlations do not agree on that pressure, and it is worth knowing by how much for
the well at hand. The same traverse with four of them:

```python
methods = ("hagedorn_brown_modified", "beggs_brill", "duns_ros", "orkiszewski_modified")
profiles = {
    method: pressure_traverse(
        well, fluid, liquid_rate=300 / 86400, pressure=1.5e6, start="outlet",
        inlet_temperature=units.degc_to_k(80), outlet_temperature=units.degc_to_k(30),
        method=method, temperature_model="shiu_beggs",
    )
    for method in methods
}
[p.end_pressure for p in profiles.values()]   # Pa, one for each correlation
```

<!-- figure: traverse -->

The figures of this page are drawn from the variables of its examples when the
documentation is built: this one from `profiles`.

## A sucker-rod pumping simulation

Predictive surface and downhole dynamometer cards:

```python
from rodlift import units
from rodlift.pvt import BlackOil
from rodlift.rodpump import Pump, RodSection, RodString, SurfaceMotion, Tubing, simulate

IN = units.INCH  # one inch, in metres
rods = RodString(
    (  # top section first
        RodSection(length=600.0, diameter=0.875 * IN),
        RodSection(length=700.0, diameter=0.75 * IN),
    ),
    polished_rod_diameter=1.25 * IN,
)
tubing = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True)
pump = Pump(plunger_diameter=1.75 * IN, dead_space=0.5)
motion = SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0)
fluid = BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.4)

result = simulate(
    rods, tubing, pump, motion, fluid,
    intake_pressure=1.5e6,       # Pa
    wellhead_pressure=1.0e6,     # Pa
    pump_temperature=340.0,      # K
    surface_temperature=300.0,   # K
    damping_viscosity=0.01,        # Pa·s
)
result.surface_position, result.surface_load   # surface card (m, N)
result.pump_position, result.pump_load         # downhole card (m, N)
result.peak_polished_rod_load                  # N
result.liquid_rate / units.M3_PER_DAY          # m³/d delivered (about 21.8)
result.pump_stroke                             # plunger stroke in the barrel, m (about 2.3)
result.effective_pump_stroke                   # the part of it that takes in fluid, m (about 2.1)
result.min_valve_spacing                       # smallest distance between the valves, m (about 0.38)
```

<!-- figure: cards -->

The pump takes in fluid over part of its stroke only. At this intake pressure much of the
volume that it takes in is free gas:

```python
from rodlift.rodpump import free_gas_fraction

free_gas_fraction(fluid, pressure=1.5e6, temperature=340.0)  # of the volume at the intake (about 39 %)
```

That gas has to be compressed before the travelling valve opens, well into the
downstroke; and the fluid left between the valves expands again before the standing
valve opens, early in the upstroke. `liquid_rate` is the liquid of the fluid that comes
in over the effective stroke. While both valves are
closed that fluid keeps the composition it had at the intake: its free gas follows the
gas law and none of it dissolves, for lack of time (Takacs 2015).

With more free gas, or more room between the valves at the bottom of the stroke
(`dead_space`), the fluid in the pump can be compressed and expanded without opening
either valve. The run then has the `status` `"not_pumping"` instead of `"ok"`, a rate of
zero and a warning that names the gas lock.

`dead_space` is the distance between the valves with the polished rod at the bottom of
its stroke and the rod string at rest. In operation the plunger travels below that
position, here by 11.9 cm, and `min_valve_spacing` is the distance left:

```python
pump.dead_space - result.min_valve_spacing   # plunger travel below the rest position, m (about 0.119)
```

With `dead_space=0.05` the plunger would reach the standing valve. The run says so with a
`SimulationWarning`, which the filter of [Warnings](#warnings) turns into an error, so it
is recorded here: the `status` is `"pump_tagging"`, the rate has no value (NaN), and
`min_valve_spacing` is −0.042, the valve spacing that the pump lacks (4.2 cm).
`respaced_liquid_rate` is the rate of the pump with that much more spacing:

```python
import warnings

with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    tagging = simulate(
        rods, tubing, Pump(plunger_diameter=1.75 * IN, dead_space=0.05), motion, fluid,
        intake_pressure=1.5e6, wellhead_pressure=1.0e6,
        pump_temperature=340.0, surface_temperature=300.0, damping_viscosity=0.01,
    )
[w.category.__name__ for w in caught]   # ["SimulationWarning"]
tagging.status                          # "pump_tagging"
tagging.min_valve_spacing               # m (about -0.042)
tagging.respaced_liquid_rate / units.M3_PER_DAY   # m³/d, respaced (about 24.2)
```

Part of the displacement leaks back past the plunger on the upstroke. For a 0.006 in
clearance and a 48 in plunger, with the Patterson equation:

```python
from rodlift.rodpump import plunger_slippage

slip = plunger_slippage(
    plunger_diameter=1.75 * IN, clearance=0.006 * IN, plunger_length=48 * IN,
    pressure_difference=result.discharge_pressure - 1.5e6,  # discharge - intake, Pa
    viscosity=0.01,              # liquid viscosity at the pump, Pa·s
    strokes_per_minute=8.0,
)
slip / result.pump_displacement  # fraction of the displacement lost (about 0.9 %)
```

`plunger_clearance` gives the clearance for a chosen slippage, for example 5 % of the
displacement.

!!! note "Polished-rod motion"
    `SurfaceMotion(...)` uses the published average Fourier coefficients for
    conventional pumping units (Laine, Cole & Jennings 1989), fine for preliminary
    work; `SurfaceMotion.harmonic(...)` gives simple harmonic motion. For a particular
    unit, describe it with its API Spec 11E dimensions instead and pass it as the
    motion:

    ```python
    from rodlift.rodpump import PumpingUnit

    unit = PumpingUnit(
        geometry="class_i",  # conventional; "class_iii" or "air_balanced"
        a=111 * IN, c=96.05 * IN, p=114 * IN, r=37 * IN, k=151.34 * IN, i=96 * IN,
        strokes_per_minute=8.0,
    )
    unit.stroke_length                      # m
    unit.torque_factor(1.0)                 # m, at 1 rad after the bottom of the stroke
    unit_result = simulate(
        rods, tubing, pump, unit, fluid,
        intake_pressure=1.5e6, wellhead_pressure=1.0e6,
        pump_temperature=340.0, surface_temperature=300.0, damping_viscosity=0.01,
    )
    ```

    With the unit's counterbalance, the gearbox torque over the cycle follows:

    ```python
    from rodlift.rodpump import CrankCounterbalance, optimum_counterbalance, torque_analysis

    torque = torque_analysis(
        unit_result, unit, CrankCounterbalance(max_moment=250_000 * units.IN_LBF),
        structural_unbalance=450 * units.LBF,  # 450 lbf, in N
    )
    torque.peak / units.IN_LBF              # peak net torque, in·lbf
    optimum_counterbalance(unit_result, unit) / units.IN_LBF   # moment for equal peaks, in·lbf
    ```

    <!-- figure: torque -->

    The figure shows `torque.net` with its two parts over one turn of the crank: the
    torque of the rod load (`torque.rod`) and that of the counterweights, which opposes
    it.

    Going the other way, `diagnose` computes the pump card from a surface card, for
    example a measured one, given as position and load equally spaced in time over one
    cycle (here the simulated card):

    ```python
    from rodlift.rodpump import diagnose

    pump_card = diagnose(
        rods, unit_result.surface_position, unit_result.surface_load,
        strokes_per_minute=8.0, discharge_pressure=unit_result.discharge_pressure,
        wellhead_pressure=1.0e6,
    )
    pump_card.pump_stroke / IN              # travel of the plunger, in
    pump_card.pump_load                     # load on the bottom rod over the cycle, N
    ```

    A measured position carries noise, which this calculation would amplify: 2 mm of
    it on a card of 1,500 points puts an error of 20 to 40 % of the fluid load into the
    pump card. `diagnose` therefore uses only the first 20 harmonics of the position
    (`position_harmonics`), which hold the motion of a beam pumping unit completely,
    and all of the load, whose noise is not amplified. Raise the number for a motion
    with sharp reversals, such as that of a long-stroke unit.

    The card has to be exactly one cycle, and the point that follows its last one is its
    first. `diagnose` takes it as periodic: a card that was cut 2 % before the end of the
    cycle gave a pump load that was wrong by 16 % of the fluid load at its worst point.
    A `SimulationWarning` reports a card whose last point does not lead back to its
    first, by 1 % of a cycle or more, and one that holds more than one cycle.

The default run continues until the card repeats from one cycle to the next; a
`ConvergenceWarning` says when it did not.

!!! tip "Grid resolution"
    By default `simulate` takes time steps of at most 5 ms, and each card has one point
    per step:

    ```python
    from rodlift.rodpump import default_points_per_cycle

    default_points_per_cycle(rods, motion)   # time steps per cycle: 7.5 s / 5 ms (about 1500)
    ```

    The rod string is divided into equal cells to match the time step, whatever the
    lengths of its sections, so a rod section of any length is resolved, a few metres of
    sinker bars included. With this grid the peak and minimum polished-rod loads are
    within a few tenths of a percent of their values on a much finer grid in most wells,
    and [less close](theory/rod-pump.md#accuracy) above 10 strokes/min and in strings
    shorter than 750 m. To check a result, halve the time step with
    `points_per_cycle=2 * default_points_per_cycle(rods, motion)`: the error is roughly
    proportional to the time step, and the run time to the number of steps.

### Design checks

The rod stresses of a simulation go on the modified Goodman diagram (Grade D rods by
default), and its card against the ratings in a pumping unit's API designation. Here they
check `unit_result`, the run with the pumping unit of the note *Polished-rod motion*:

```python
from rodlift.rodpump import SERVICE_FACTORS, check_pumping_unit, rod_string_loading

rods_check = rod_string_loading(
    unit_result, service_factor=SERVICE_FACTORS["D"]["salt_water"],  # 0.9
)
rods_check.loading_percent[0]   # top section, % of the allowable stress (about 68.3)
rods_check.loading_percent[1]   # bottom section, % (about 63.4)
rods_check.in_compression    # (False, False): no section goes into effective compression
rods_check.ok                # True: within the allowable stress, and no section in compression

unit_check = check_pumping_unit("C-228D-213-86", unit_result)
unit_check.structure_loading_percent   # peak polished-rod load, % of 21,300 lbf (about 57.0)
unit_check.critical_speed              # strokes/min for this stroke (about 18.2)
```

Pass a `torque_analysis` result as the third argument to check the gearbox torque too.
The result of `simulate` knows the rod string, the motion and the pumping speed that it
was computed for, so neither function asks for them again; a string or a speed that is
not the one of the result is refused.

The Goodman check uses the true stress in the rods. Compression is judged on the
*effective* load, the true load plus the local fluid pressure times the rod
cross-section: at the bottom of the string the true load is negative on every downstroke
(the tubing pressure pushes on the rod end), but that hydrostatic load cannot buckle a
rod, whereas a negative effective load can.

Here the effective load never becomes negative: its smallest value along the string is
zero, at the pump, while the travelling valve is open. The free gas in the pump cushions
the unloading: the rods give up the fluid load gradually, while the gas is compressed.

The intake pressure itself can come from an acoustic fluid level: casinghead pressure,
gas column and the annular liquid column, lightened by the gas bubbling through it:

```python
from rodlift.rodpump import pump_intake_pressure

pip = pump_intake_pressure(
    casing_pressure=4.0e5, fluid_level=900.0, pump_depth=1300.0,  # Pa (absolute), m, m
    gas_sg=0.7, liquid_density=870.0,
    surface_temperature=300.0, pump_temperature=340.0,
    annular_gas_rate=2000 * units.M3_PER_DAY,  # standard m³/s vented at the casinghead
    tubing_outer_diameter=2.875 * IN, casing_inner_diameter=6.184 * IN,
)
pip.intake_pressure       # Pa (about 3.01e6)
pip.gradient_correction   # mean liquid-gradient correction factor (about 0.76)
```

## Inflow performance and nodal analysis

An inflow performance relationship gives the rate the reservoir delivers at a flowing
bottomhole pressure. Fit one to a well test, here Brown's composite curve for oil and
water (a constant productivity index above the bubble point, Vogel's curve below it):

```python
from rodlift.inflow import CompositeIPR

ipr = CompositeIPR.from_test(
    8.0e6, 30 * units.M3_PER_DAY,  # reservoir pressure (Pa), test rate (m³/s)
    pressure=5.0e6,                # flowing pressure of the test (Pa)
    bubble_point=6.0e6, water_cut=0.4,
)
ipr.rate(3.0e6) / units.M3_PER_DAY   # m³/d at 3 MPa (about 45.8)
ipr.max_rate / units.M3_PER_DAY      # m³/d at zero flowing pressure
```

The rod-pumped well of the previous section produces where the pump's delivery, less
plunger slippage, equals the inflow; `rod_pump_operating_point` finds that pump intake
pressure (the pump is set at the perforations unless `pressure_below_pump` is given):

```python
from rodlift.nodal import rod_pump_operating_point

op = rod_pump_operating_point(
    ipr, rods, tubing, pump, motion, fluid,
    wellhead_pressure=1.0e6, pump_temperature=340.0, surface_temperature=300.0,
    damping_viscosity=0.01,
    plunger_clearance=0.006 * IN, plunger_length=48 * IN,
)
op.status                        # "ok": the pump's delivery and the inflow agree here
op.rate / units.M3_PER_DAY       # m³/d (about 37.4)
op.intake_pressure               # Pa
op.pump.peak_polished_rod_load   # N, the simulation at the operating point
op.pump.effective_pump_stroke / op.pump.pump_stroke   # little free gas here (about 0.99)
```

Check `op.status`, or `op.ok`: any other value means the point returned is not a balance
of the pump as it is and the reservoir (for example `"pumped_off"`, `"pump_tagging"`,
`"not_pumping"` or `"flowing"`). `op.raise_for_status()` raises a `StatusError` then, for
code that prefers an exception. The warnings of the simulation at the returned point are
passed on.

For a flowing well, `operating_point` intersects the inflow curve with the tubing's
outflow curve, built from pressure traverses:

```python
from rodlift.inflow import VogelIPR
from rodlift.nodal import operating_point, tubing_outflow
from rodlift.traverse import Pipe

well = Pipe.vertical_well(depth=2000.0, diameter=2.441 * IN)
light_oil = BlackOil(api=35.0, gas_sg=0.7, gor=150.0, water_cut=0.2)
outflow = tubing_outflow(
    well, light_oil, wellhead_pressure=1.0e6,
    bottomhole_temperature=360.0, surface_temperature=300.0,
)
inflow = VogelIPR(22e6, 250 * units.M3_PER_DAY)
r = operating_point(inflow, outflow)
r.status                               # "ok": the two curves meet at this rate
r.rate / units.M3_PER_DAY, r.pressure  # m³/d and flowing bottomhole pressure, Pa
```

<!-- figure: nodal -->

Here too `r.status` is `"ok"` only for a true intersection; `"no_flow"`,
`"inflow_above_outflow"`, `"outflow_undefined"` (the outflow curve could not be computed
up to the crossing) and `"discontinuous"` say why there is none. With the last three
`r.rate` and `r.pressure` are NaN, and `r.last_rate` is where the search ended.
[Results that did not succeed](scope.md#results-that-did-not-succeed) lists every status
and what each result reports with it.

## Next steps

[Designing a rod-pumped well](well-design.md) puts these pieces together for one well,
from the well test to a checked pump, rod string and pumping unit.

The equations behind the calculations of this page, with their assumptions and the
accuracy of the numerical methods, are in the theory pages:
[fluid properties](theory/fluid-properties.md),
[pressure gradient and traverse](theory/pressure-gradient.md),
[rod string and pump](theory/rod-pump.md),
[pumping unit and torque](theory/pumping-unit.md) and
[inflow and nodal analysis](theory/inflow-and-nodal.md).
