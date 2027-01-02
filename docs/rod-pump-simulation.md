# Simulating a rod pump

[Getting started](getting-started.md) runs the rod-pump simulation inside the search for
an operating point. This page runs it alone, at a pump intake pressure that is given, and
goes through what it takes and what it returns: the gas in the pump, a pump that fills
partly, the spacing of the valves, the slippage past the plunger, the motion of the
polished rod, the grid, the checks of the rods and of the pumping unit, and the reading
of a pump card. Its well is another one, with the pump at 1,300 m.

## The simulation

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

<!-- figure: simulation_cards -->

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
either valve: a gas lock. The run then has the `status` `"not_pumping"` instead of
`"ok"`, a rate of zero and a warning with two travels: what the plunger travels in its
barrel, and the travel that the fluid between the valves takes to go from the discharge
pressure to the intake pressure, where the standing valve opens. A pump whose rods and
tubing stretch under the fluid load by as much as the polished rod travels ends the same
way, and it does not pump a liquid either. The warning names neither cause, and no cure.
Where the plunger has most of the stroke and its fluid takes more, the pump is
gas-locked; where it has little of the stroke, the stretch has taken the rest; and a
pump can have something of each. The travel that the fluid takes is in proportion to the
smallest distance between the valves, which the warning gives, and it is smaller with
less free gas in the pump and at a higher intake pressure.

The last cycle of a run of a few given `cycles`, which starts from rest, need not be one
that repeats: its plunger can travel more than its fluid takes and the pump take nothing
in, or the pump can take fluid in and give none out. The warning then says that the
cycle is not one that repeats.

A pump can also take in gas that the fluid did not bring. Where the well supplies less
than the plunger displaces, the barrel fills partly with the fluid of the well, and the
rest of it holds gas from the annulus at the intake pressure. `fillage` is the part of
the volume taken in that is the fluid of the well:

```python
partly = simulate(
    rods, tubing, pump, motion, fluid,
    intake_pressure=1.5e6, wellhead_pressure=1.0e6,
    pump_temperature=340.0, surface_temperature=300.0, damping_viscosity=0.01,
    fillage=0.6,                 # of the volume that the pump takes in
)
partly.liquid_rate / units.M3_PER_DAY     # m³/d delivered (about 10.1)
partly.liquid_rate / result.liquid_rate   # of what the pump that fills delivers (about 46 %)
partly.liquid_fraction                    # liquid of the volume taken in (about 36 %)
partly.effective_pump_stroke              # m (about 1.61)
```

That gas is compressed with the free gas of the fluid before the travelling valve opens.
The load stays on the rods for more of the downstroke and then leaves them at once: with
little pressure at the intake, a fluid pound. The liquid falls by more than the fillage
here, because the effective stroke is shorter too: more gas is left between the valves
to expand on the upstroke.
[The pump that fills partly](theory/rod-pump.md#the-pump-that-fills-partly) has the
model, and `rod_pump_operating_point` finds the fillage of a pumped-off well, at which
the pump delivers what the reservoir supplies.

`dead_space` is the distance between the valves with the polished rod at the bottom of
its stroke and the rod string at rest. In operation the plunger travels below that
position, here by 11.9 cm, and `min_valve_spacing` is the distance left:

```python
pump.dead_space - result.min_valve_spacing   # plunger travel below the rest position, m (about 0.119)
```

With `dead_space=0.05` the plunger would reach the standing valve. The run says so with a
`SimulationWarning` ([Warnings](getting-started.md#warnings)), which is recorded here: the
`status` is `"pump_tagging"`, the rate has no value (NaN), and `min_valve_spacing` is
−0.042, the valve spacing that the pump lacks (4.2 cm).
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

<!-- numbers:
11.9 cm = 100 * (pump.dead_space - result.min_valve_spacing)
−0.042 = tagging.min_valve_spacing
4.2 cm = -100 * tagging.min_valve_spacing
-->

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

    <!-- figure: simulation_torque -->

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
    pump_card.plunger_travel / IN           # travel of the plunger, in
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

## Design checks

The rod stresses of a simulation go on the modified Goodman diagram (Grade D rods by
default), and its card against the ratings in a pumping unit's API designation. Here they
check `unit_result`, the run with the pumping unit of the note *Polished-rod motion*:

```python
from rodlift.rodpump import SERVICE_FACTORS, check_pumping_unit, rod_string_loading

SERVICE_FACTORS["D"]["salt_water"]   # 0.9
rods_check = rod_string_loading(
    unit_result, service_factor=SERVICE_FACTORS["D"]["salt_water"]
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

## Reading a pump card

`read_pump_card` takes from a pump card what an analyst reads from one: the strokes, the
fluid load, the intake pressure that the fluid load gives, and whether the pump is full,
held back by gas or pounding fluid. Here it reads the card of `result`, the first run of
this page:

```python
from rodlift.rodpump import read_pump_card

reading = read_pump_card(
    result.pump_position, result.pump_load,
    plunger_diameter=pump.plunger_diameter,
    discharge_pressure=result.discharge_pressure,
    gas_sg=fluid.gas_sg, pump_temperature=340.0,   # for the gas and the liquid stroke
    min_valve_spacing=result.min_valve_spacing,
)
reading.intake_pressure / 1e6   # MPa (about 1.50): the pressure of the run
reading.gross_stroke            # stroke of the plunger in the barrel, m (about 2.30)
reading.net_stroke              # from the opening of the travelling valve down, m (about 1.34)
reading.fillage                 # net stroke over gross stroke (about 58 %)
reading.liquid_stroke           # the part of the net stroke that is liquid, m (about 1.25)
reading.condition               # "gas_interference"
```

The fluid load is the distance between the two load lines of the card, and the intake
pressure is the discharge pressure less the fluid load over the area of the plunger
(Gibbs 2012). The travelling valve opens 1.34 m above the bottom of a stroke of 2.30 m:
that is the fillage of the card, 58 %, in a pump that takes in all the fluid that it can.
It is not the `fillage` of `simulate`, which is a part of the volume taken in: the card
of `partly`, the run with `fillage=0.6`, has a fillage of 31 %. Part of the net stroke is
still gas. With the gravity of the gas, the temperature and the distance between the
valves, the function gives the liquid stroke: 1.25 m here, against the 1.27 m of liquid
that the run takes in at the intake pressure. The distance is the smallest of the cycle,
`min_valve_spacing` of the result (0.38 m), and not `dead_space` of the pump, their
distance with the rods at rest (0.5 m). The run of a pump that tags has a negative one,
which the function refuses: the card of such a run is that of the same pump with the
valve spacing that it lacks, and is read with 0.

<!-- numbers:
1.34 m = reading.net_stroke
2.30 m = reading.gross_stroke
58 % = reading.fillage
31 % = read_pump_card(
    partly.pump_position, partly.pump_load, plunger_diameter=pump.plunger_diameter,
    discharge_pressure=partly.discharge_pressure).fillage
1.25 m = reading.liquid_stroke
1.27 m = result.effective_pump_stroke * result.liquid_fraction
0.38 m = result.min_valve_spacing
0.5 m = pump.dead_space
-->

A card that `diagnose` computed is read in the same way. That of `unit_result`, from the
note *Polished-rod motion*:

```python
measured = read_pump_card(
    pump_card.pump_position, pump_card.pump_load,
    plunger_diameter=pump.plunger_diameter,
    discharge_pressure=unit_result.discharge_pressure,
)
measured.intake_pressure / 1e6  # MPa (about 1.42): the run was made at 1.5
measured.fillage                # (about 57 %)
```

The intake pressure is a small difference of two large numbers: the fluid load of this
card is 0.7 % larger than that of the card of the run, and that is the 0.08 MPa.
[Scope and limitations](scope.md#sucker-rod-pumping) says what such a difference depends
on, and what the reading does not tell.
[The theory page](theory/rod-pump.md#reading-a-pump-card) has the equations, and the
rules by which the load lines and the opening of the valve are read.

<!-- numbers:
0.7 % = measured.fluid_load / read_pump_card(
    unit_result.pump_position, unit_result.pump_load,
    plunger_diameter=pump.plunger_diameter,
    discharge_pressure=unit_result.discharge_pressure).fluid_load - 1
0.08 MPa = (1.5e6 - measured.intake_pressure) / 1e6
-->
