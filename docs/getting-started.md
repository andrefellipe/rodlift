# Getting started

This page follows one well from its fluid and its well test to a rod pump whose loads are
checked and whose card is diagnosed. Each block runs as it is written, after the blocks
above it. The numbers in the comments are checked by the test suite, and the figures are
drawn from the variables of the examples when the documentation is built, by the
[plots](#8-plots) of the last step.

## Installation

```bash
pip install rodlift
```

In a conda environment, the package of
[conda-forge](https://anaconda.org/conda-forge/rodlift) is the same library:

```bash
conda install -c conda-forge rodlift
```

rodlift needs Python 3.11 or later, and NumPy is its only dependency. The
[plots](#8-plots) of `rodlift.plot` are drawn with Matplotlib, 3.8 or later, which comes
with the extra `plot`:

```bash
pip install "rodlift[plot]"
```

Any Matplotlib from that version on serves, however it was installed.

## The well

A vertical well with its perforations at 1,500 m and a tubing of 2⅞ in. It produces a
30 °API oil with 60 m³ of gas for each m³ of oil and, at first, 10 % of water, from a
reservoir at 70 °C into a flowline at 0.5 MPa. Public functions take and return SI units,
and [`rodlift.units`](units.md) converts the others:

```python
from rodlift import units

IN = units.INCH                # one inch, in metres
DAY = units.M3_PER_DAY         # one m³/d, in m³/s
DEPTH = 1500.0                 # m, to the perforations
RESERVOIR_TEMPERATURE = units.degc_to_k(70.0)  # K
SURFACE_TEMPERATURE = units.degc_to_k(25.0)    # K
WELLHEAD_PRESSURE = 0.5e6      # Pa, absolute
```

## 1. The fluid

A `BlackOil` holds what is known of the fluid at the surface, and gives its properties at
any pressure and temperature:

```python
from rodlift.pvt import BlackOil

fluid = BlackOil(api=30.0, gas_sg=0.7, gor=60.0, water_cut=0.10)  # GOR in m³/m³

state = fluid.properties(pressure=15.0e6, temperature=RESERVOIR_TEMPERATURE)
state.bubble_point / 1e6     # MPa (about 12.2)
state.bo                     # oil volume factor, m³/m³ (about 1.18)
state.oil_viscosity * 1e3    # mPa·s (about 1.33)
```

`properties` broadcasts over arrays, so the fluid along a whole well is a single call:

```python
import numpy as np

pressure = np.linspace(WELLHEAD_PRESSURE, 9.5e6, 50)
temperature = np.linspace(SURFACE_TEMPERATURE, RESERVOIR_TEMPERATURE, 50)
along_the_well = fluid.properties(pressure, temperature)
along_the_well.rs[0], along_the_well.rs[-1]   # dissolved gas, m³/m³, at the two ends
```

Each property comes from a published correlation. `Correlations` chooses among them for a
fluid, and each one is also a function of its own:

```python
from rodlift.pvt import Correlations, gas, oil

other = BlackOil(
    api=30.0, gas_sg=0.7, gor=60.0,
    correlations=Correlations(solution_gor="vazquez_beggs", oil_fvf="vazquez_beggs"),
)
rs = oil.solution_gor(8e6, 350.0, api=35, gas_sg=0.8, method="glaso")  # m³/m³
z = gas.z_factor(15e6, 360.0, gas_sg=0.7, y_co2=0.05)
```

## 2. What the reservoir delivers

An inflow performance relationship gives the rate that the reservoir delivers at a flowing
bottomhole pressure. The reservoir is at 15 MPa, and a test gave 58 m³/d at 9 MPa. Brown's
composite curve for oil and water is fitted to it: a constant productivity index above
the bubble point and, below it, Vogel's curve for the oil and the straight line for the
water, weighted by the water cut:

```python
from rodlift.inflow import CompositeIPR

inflow = CompositeIPR.from_test(
    15.0e6, 58 * DAY,  # reservoir pressure (Pa), rate of the test (m³/s)
    pressure=9.0e6,    # flowing pressure of the test (Pa)
    bubble_point=fluid.bubble_point(RESERVOIR_TEMPERATURE), water_cut=0.10,
)
inflow.rate(12.0e6) / DAY   # m³/d at 12 MPa (about 30.8)
inflow.max_rate / DAY       # m³/d at zero flowing pressure (about 99)
```

## 3. The flowing well

The tubing needs a pressure at its bottom to carry each rate to the wellhead.
`tubing_outflow` builds that curve from pressure traverses, and `operating_point` finds
where it meets the inflow curve:

```python
from rodlift.nodal import operating_point, tubing_outflow
from rodlift.traverse import Pipe

well = Pipe.vertical_well(depth=DEPTH, diameter=2.441 * IN)
outflow = tubing_outflow(
    well, fluid, wellhead_pressure=WELLHEAD_PRESSURE,
    bottomhole_temperature=RESERVOIR_TEMPERATURE, surface_temperature=SURFACE_TEMPERATURE,
)
r = operating_point(inflow, outflow)
r.status            # "ok": the two curves meet at this rate
r.rate / DAY        # m³/d (about 54.0)
r.pressure / 1e6    # flowing bottomhole pressure, MPa (about 9.5)
```

<!-- figure: nodal -->

The well flows at 54 m³/d. One point of the outflow curve is a pressure traverse: a march
along the tubing, here from the wellhead down, with a pressure-gradient correlation. The
correlations do not agree on the pressure at the bottom, and it is worth knowing by how
much for the well at hand. The traverse at the rate of the operating point, with four of
them:

<!-- numbers:
54 m³/d = r.rate / DAY
-->

```python
from rodlift.traverse import pressure_traverse

methods = ("aziz_govier_fogarasi", "duns_ros", "beggs_brill", "hagedorn_brown_modified")
profiles = {
    method: pressure_traverse(
        well, fluid, liquid_rate=r.rate, pressure=WELLHEAD_PRESSURE,
        start="outlet",  # march down, against the flow
        inlet_temperature=RESERVOIR_TEMPERATURE, outlet_temperature=SURFACE_TEMPERATURE,
        method=method,
    )
    for method in methods
}
profiles["aziz_govier_fogarasi"].end_pressure / 1e6     # MPa, that of the operating point (about 9.5)
profiles["duns_ros"].end_pressure / 1e6                 # MPa (about 9.0)
profiles["beggs_brill"].end_pressure / 1e6              # MPa (about 8.1)
profiles["hagedorn_brown_modified"].end_pressure / 1e6  # MPa (about 6.1)
profiles["beggs_brill"].holdup                          # liquid holdup of each segment
```

<!-- figure: traverse -->

This is a slow well with a low wellhead pressure, and there the methods are far apart.
`tubing_outflow` and the rod-pump simulation take `aziz_govier_fogarasi` where no method
is named: of ten methods, it was the closest to the measured pressures of the slow wells
of two published sets. `pressure_traverse`, which also serves pipelines, takes
`beggs_brill`. [Scope and limitations](scope.md) gives the comparison under *The default
method for wells*, and its advice: where measured pressures exist, compare the methods
with them. In a faster well, and in one with much gas at a low pressure, the default may
have mist flow on its map, which its paper does not test: there its pressure was low in
most of the measured wells, and it warns (*Mist flow of Aziz, Govier & Fogarasi*, on the
same page).

## 4. Years later

The reservoir pressure has fallen to 9 MPa and the water cut has risen to 40 %. A new test
gives 20 m³/d at 5 MPa. From here on, `fluid` and `inflow` are those of the well as it is
now:

```python
import dataclasses

fluid = dataclasses.replace(fluid, water_cut=0.40)
inflow = CompositeIPR.from_test(
    9.0e6, 20 * DAY, pressure=5.0e6,
    bubble_point=fluid.bubble_point(RESERVOIR_TEMPERATURE), water_cut=0.40,
)
inflow.max_rate / DAY   # m³/d at zero flowing pressure (about 31)

flowing = operating_point(
    inflow,
    tubing_outflow(
        well, fluid, wellhead_pressure=WELLHEAD_PRESSURE,
        bottomhole_temperature=RESERVOIR_TEMPERATURE, surface_temperature=SURFACE_TEMPERATURE,
    ),
)
flowing.status   # "no_flow": at every rate the tubing needs more pressure than the reservoir gives
flowing.ok       # False
```

The well no longer flows, and the result says so in its `status`. A result of rodlift
that may not be an answer has one: `"ok"` for a result that is what was asked, and
another word that says why it is not. For a flowing well the others are `"no_flow"`,
`"inflow_above_outflow"`, `"outflow_undefined"` (the outflow curve could not be computed
up to the crossing) and `"discontinuous"`; with the last three `rate` and `pressure` are
NaN, and `last_rate` is where the search ended. `ok` is true for `"ok"` alone, and
`raise_for_status()` raises a `StatusError` otherwise, for code that prefers an
exception. [Results that did not succeed](scope.md#results-that-did-not-succeed) lists
every status and what each result reports with it.

What the search met on its way is in `flowing.diagnostics`: a rate that looks like one
in m³/d, a traverse that stopped, a state outside the range of a method. None of it is
issued as a warning. Read it where the status is not `"ok"`, and where it is: the rate
of the well itself may be outside a range.

## 5. A rod pump

A pump at the perforations, a rod string of two sections, and a conventional pumping
unit described by its API Spec 11E dimensions, at 8 strokes/min. A `RodPumpSystem` holds
the five parts of the well:

```python
from rodlift.rodpump import Pump, PumpingUnit, RodPumpSystem, RodSection, RodString, Tubing

system = RodPumpSystem(
    rods=RodString(
        (  # top section first
            RodSection(length=600.0, diameter=0.875 * IN),
            RodSection(length=900.0, diameter=0.75 * IN),
        ),
        polished_rod_diameter=1.25 * IN,
    ),
    tubing=Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True),
    pump=Pump(plunger_diameter=1.75 * IN, dead_space=0.5),
    motion=PumpingUnit(
        geometry="class_i",  # conventional; "class_iii" or "air_balanced"
        a=111 * IN, c=96.05 * IN, p=114 * IN, r=37 * IN, k=151.34 * IN, i=96 * IN,
        strokes_per_minute=8.0,
    ),
    fluid=fluid,
)
system.motion.stroke_length   # polished-rod stroke, m (about 2.24)
```

The lower the pump draws its intake pressure, the more the reservoir delivers and the
less the pump takes in with each stroke. `rod_pump_operating_point` finds the intake
pressure at which the pump's delivery, less the slippage past its plunger, equals the
inflow. It runs the wave-equation simulation at each trial pressure, and returns the one
at the operating point (the pump is set at the perforations unless `pressure_below_pump`
is given):

```python
from rodlift.nodal import rod_pump_operating_point

op = rod_pump_operating_point(
    inflow, system,
    wellhead_pressure=WELLHEAD_PRESSURE,
    pump_temperature=RESERVOIR_TEMPERATURE, surface_temperature=SURFACE_TEMPERATURE,
    damping_viscosity=0.005,                               # Pa·s, for the rod-fluid damping
    plunger_clearance=0.004 * IN, plunger_length=48 * IN,  # for the slippage
)
op.status                   # "ok": the pump's delivery and the inflow agree here
op.rate / DAY               # m³/d (about 21.4)
op.intake_pressure / 1e6    # MPa (about 4.6)

result = op.pump            # the simulation at the operating point
result.surface_position, result.surface_load   # surface card (m, N)
result.pump_position, result.pump_load         # pump card (m, N)
result.peak_polished_rod_load / 1e3            # kN (about 54)
result.minimum_polished_rod_load / 1e3         # kN (about 29)
result.pump_stroke                             # plunger stroke in the barrel, m (about 2.12)
```

<!-- figure: cards -->

The well is back at 21 m³/d, 70 % of what the reservoir could deliver at most. Here too
the `status` is to be checked: any other value means that the point returned is not a
balance of the reservoir and the pump as it is, filling and running normally (for
example `"pumped_off"`, `"pump_tagging"`, `"not_pumping"` or `"flowing"`). The warnings
of the simulation at the returned point are passed on.

The pump card is not a rectangle, and the gas is why: at this intake pressure more than a
third of the volume that the pump takes in is free gas, which has to be compressed before
the travelling valve opens, well into the downstroke.

```python
from rodlift.rodpump import free_gas_fraction

free_gas_fraction(fluid, pressure=op.intake_pressure, temperature=RESERVOIR_TEMPERATURE)  # (about 36 %)
result.effective_pump_stroke / result.pump_stroke  # part of the stroke that takes in fluid (about 94 %)
```

<!-- numbers:
21 m³/d = op.rate / DAY
70 % = op.rate / inflow.max_rate
-->

`simulate` runs the same model at an intake pressure that is given.
[Simulating a rod pump](rod-pump-simulation.md) goes through it: the gas in the pump, the
spacing of the valves, the slippage, the motion of the polished rod and the grid.

## 6. Can the unit and the rods carry it?

The gearbox torque over the cycle, with the counterbalance that makes its two peaks
equal, and the ratings in the API designation of the unit (C-228D-213-86: a gearbox of
228,000 in·lbf, a structure of 21,300 lbf and a nominal stroke of 86 in):

```python
from rodlift.rodpump import (
    CrankCounterbalance, check_pumping_unit, optimum_counterbalance, torque_analysis,
)

unit = system.motion
moment = optimum_counterbalance(result, unit)  # N·m
torque = torque_analysis(result, unit, CrankCounterbalance(max_moment=moment))
unit_check = check_pumping_unit("C-228D-213-86", result, torque)
unit_check.torque_loading_percent      # gearbox, % of its rating (about 70)
unit_check.structure_loading_percent   # structure, % of its rating (about 57)
unit_check.stroke_loading_percent      # stroke, % of the nominal 86 in (about 103)
unit_check.speed_loading_percent       # % of the critical speed (about 44)
unit_check.ok                          # True: the stroke may pass its nominal value by 5 %
```

<!-- figure: torque -->

The figure shows `torque.net` with its two parts over one turn of the crank: the torque
of the rod load (`torque.rod`) and that of the counterweights, which opposes it. The
critical speed is the speed above which the rods could not follow the falling horsehead
on the downstroke.

The stresses of the rods go on the modified Goodman diagram, here with the API service
factor for Grade D rods in salt water:

```python
from rodlift.rodpump import SERVICE_FACTORS, rod_string_loading

rods_check = rod_string_loading(result, service_factor=SERVICE_FACTORS["D"]["salt_water"])
rods_check.loading_percent[0]   # top section, % of the allowable stress (about 64)
rods_check.loading_percent[1]   # bottom section, % (about 56)
rods_check.in_compression       # (False, False): no section goes into effective compression
rods_check.ok                   # True
```

<!-- figure: rod_loading -->

The figure shows the highest and the lowest stress of the cycle along the string
(`result.max_stress` and `result.min_stress`), and the allowable stress of each section
(`rods_check.allowable_stress`), which is that of its most heavily loaded point. The
stresses step up at 600 m, where the thinner rods begin: a smaller cross-section carries
the load there. Near the pump the lowest stress is below zero: on the downstroke the
pressure in the tubing pushes on the end of the rods. That is a true stress, and not the
compression that `rods_check.in_compression` reports, which is judged on the effective
load.

The unit and the rods carry this design. [Designing a rod-pumped well](well-design.md)
compares pump sizes and pumping speeds in the same way, to choose one.

## 7. A measured card

Once the well runs, a dynamometer measures the surface card. `diagnose` computes the pump
card from it, through the same rod string. It takes the position and the load equally
spaced in time over one cycle. Here the simulated card stands for the measured one, so
the pump card that comes back can be compared with the one it was made from:

```python
from rodlift.rodpump import diagnose

card = diagnose(
    system.rods, result.surface_position, result.surface_load,
    strokes_per_minute=8.0, discharge_pressure=result.discharge_pressure,
    wellhead_pressure=WELLHEAD_PRESSURE,
)
card.plunger_travel             # travel of the plunger, m (about 2.12)
card.pump_load                  # load on the bottom rod over the cycle, N

fluid_load = np.ptp(result.pump_load)                       # N
np.abs(card.pump_load - result.pump_load).max() / fluid_load  # largest difference (about 1 %)
```

`read_pump_card` reads what the pump card says, for example the intake pressure that its fluid
load gives
([Reading a pump card](rod-pump-simulation.md#reading-a-pump-card)):

```python
from rodlift.rodpump import read_pump_card

reading = read_pump_card(
    card.pump_position, card.pump_load,
    plunger_diameter=system.pump.plunger_diameter,
    discharge_pressure=result.discharge_pressure,
)
reading.intake_pressure / 1e6   # MPa, where the operating point has 4.6 (about 4.6)
reading.fillage                 # net stroke over gross stroke of the card (about 72 %)
reading.condition               # "gas_interference"
```

## 8. Plots

The figures of this page are drawn by `rodlift.plot`, each from the result beside it. A
plot takes what the library returned and returns the Matplotlib `Axes` that it drew on:
the one that it is given as `ax`, or that of a new figure.

```python
from rodlift import plot

plot.traverse(profiles["beggs_brill"], units={"pressure": "MPa"})
plot.cards(result, units={"force": "kN"})
plot.torque(torque, units={"angle": "deg", "torque": "kN.m"})
ax = plot.rod_loading(result, rods_check, units={"stress": "MPa"})
ax.get_xlabel(), ax.get_ylabel()    # ('Stress, MPa', 'Depth, m')

# The pump card of the diagnosis, with the surface card that it was computed from.
plot.cards(card, surface_position=result.surface_position, surface_load=result.surface_load)
```

The fifth plot is `plot.nodal(inflow, outflow, r)`, with the inflow, the outflow and the
result of step 3: the two curves of a flowing well and its operating point.

The axes are in SI units unless `units` names another unit for a kind of quantity, by the
names of [`rodlift.units`](units.md). The texts are in English, and `labels` replaces any
of them. A plot sets no colours and no fonts: they are those of Matplotlib, or of your
style. The figures of this site are these plots in the colours of the site, with the name
of each line written at the line.

A plot shows nothing and keeps no figure open. Save its figure, or give the plot the
`Axes` of a figure of `pyplot` to see it in a window:

<!-- skip-test -->
```python
ax.figure.savefig("rod-loading.png")

import matplotlib.pyplot as plt

figure, (left, right) = plt.subplots(1, 2)
plot.cards(result, ax=left)
plot.torque(torque, ax=right)
plt.show()
```

The [reference of `rodlift.plot`](api/plot.md) has every argument.

## Warnings

rodlift warns instead of failing silently. All warnings derive from
`rodlift.exceptions.RodliftWarning`:

- `CorrelationRangeWarning` — a correlation whose published range is coded was used
  outside it (the value is still returned). Many correlations have no range check.
- `ConvergenceWarning` — an iterative solver stopped before its tolerance.
- `UnitsWarning` — an input looks like the wrong units (e.g. °C instead of K): a
  pressure outside 5 kPa to 1 GPa, a temperature outside 200 to 700 K, in a traverse a
  liquid rate that would flow at 100 m/s or more or, in a surface card, loads that do
  not carry the rods or a stroke that takes more than the acceleration of gravity. The
  functions of one correlation check it as the fluid model does, and refuse a number
  that is not possible, such as a negative pressure or a viscosity of zero, with
  `InvalidInputError`.
- `SimulationWarning` — the result of a rod-pump run needs attention (e.g. a plunger
  that reaches the standing valve, or one that hardly moves); see the result's `status`.
  `diagnose` issues it for a surface card that is not one whole cycle or not in the
  order of time, and `read_pump_card` for a pump card whose reading needs attention,
  such as one without area.
- `RodliftWarning` itself — a traverse stopped early (see the result's `status`), or
  some other input or result is unusual.

Turn them into errors with the standard `warnings` module if you prefer strictness:

```python
import warnings
from rodlift.exceptions import RodliftWarning

warnings.simplefilter("error", RodliftWarning)
```

## Next steps

- [Simulating a rod pump](rod-pump-simulation.md): the simulation in detail, a pumping
  unit by its dimensions, its torque and counterbalance, the checks of a design, and the
  pump card from a measured one.
- [Designing a rod-pumped well](well-design.md): the choice of a pump size and a pumping
  speed for one well, from the well test to a checked pump, rod string and pumping unit.
- [A well as data](case.md): the well of this page read from a file of TOML or of JSON,
  and written as one.
- [Scope and limitations](scope.md): what the models cover, and what they do not.

The equations behind the calculations of this page, with their assumptions and the
accuracy of the numerical methods, are in the theory pages:
[fluid properties](theory/fluid-properties.md),
[pressure gradient and traverse](theory/pressure-gradient.md),
[rod string and pump](theory/rod-pump.md),
[pumping unit and torque](theory/pumping-unit.md) and
[inflow and nodal analysis](theory/inflow-and-nodal.md).
