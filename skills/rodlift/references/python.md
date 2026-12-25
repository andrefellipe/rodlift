# rodlift in Python

Every public function takes and returns SI units, and pressures are absolute. `rodlift.units`
converts: by a constant, by a function, or by the name of a unit.

```python
from rodlift import units

units.to_si(200.0, "psig", kind="pressure")          # Pa, absolute (about 1.480e6)
units.from_si(9.5e6, "psi", kind="pressure")         # psi (about 1378)
58 * units.M3_PER_DAY                                # m³/s (about 0.000671)
units.degc_to_k(70.0)                                # K (about 343.15)
```

## A flowing well

```python
from rodlift.inflow import CompositeIPR
from rodlift.nodal import operating_point, tubing_outflow
from rodlift.pvt import BlackOil
from rodlift.traverse import Pipe

IN, DAY = units.INCH, units.M3_PER_DAY
BOTTOM, SURFACE = units.degc_to_k(70.0), units.degc_to_k(25.0)

fluid = BlackOil(api=30.0, gas_sg=0.7, gor=60.0, water_cut=0.10)  # GOR in m³/m³
inflow = CompositeIPR.from_test(
    15.0e6, 58 * DAY, pressure=9.0e6,  # reservoir pressure, and the rate and pressure of a test
    bubble_point=fluid.bubble_point(BOTTOM), water_cut=0.10,
)
pipe = Pipe.vertical_well(depth=1500.0, diameter=2.441 * IN)
outflow = tubing_outflow(
    pipe, fluid, wellhead_pressure=0.5e6,
    bottomhole_temperature=BOTTOM, surface_temperature=SURFACE,
)
point = operating_point(inflow, outflow)
point.raise_for_status()   # StatusError where the well does not flow
point.rate / DAY           # m³/d (about 54.0)
point.pressure / 1e6       # MPa (about 9.5)
```

`pressure_traverse(...)` is one point of that curve, and `method=` chooses its correlation.
`correlations=Correlations(...)` chooses those of the fluid.

## A rod-pumped well

```python
import dataclasses

from rodlift.nodal import rod_pump_operating_point
from rodlift.rodpump import Pump, PumpingUnit, RodPumpSystem, RodSection, RodString, Tubing

later = dataclasses.replace(fluid, water_cut=0.40)
inflow = CompositeIPR.from_test(
    9.0e6, 20 * DAY, pressure=5.0e6, bubble_point=later.bubble_point(BOTTOM), water_cut=0.40
)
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
        geometry="class_i",  # conventional
        a=111 * IN, c=96.05 * IN, p=114 * IN, r=37 * IN, k=151.34 * IN, i=96 * IN,
        strokes_per_minute=8.0,
    ),
    fluid=later,
)
op = rod_pump_operating_point(
    inflow, system,
    wellhead_pressure=0.5e6, pump_temperature=BOTTOM, surface_temperature=SURFACE,
    damping_viscosity=0.005,  # Pa·s, for the damping of the rods by the fluid
)
op.status                                 # "ok"; or "pumped_off", "pump_tagging", "flowing"...
op.rate / DAY                             # m³/d (about 21.5)
op.intake_pressure / 1e6                  # MPa (about 4.6)
op.pump.peak_polished_rod_load / 1e3      # kN (about 54)
```

`op.pump` is the simulation at that point, with the two cards: `surface_position` and
`surface_load`, `pump_position` and `pump_load`. With `"pumped_off"` the pump fills
partly: `op.fillage` is the part of what it takes in that is the fluid of the well, and
`op.pump` the simulation at that fillage, as `simulate(..., fillage=op.fillage)` gives.

## Do the unit and the rods carry it?

```python
from rodlift.rodpump import (
    CrankCounterbalance, check_pumping_unit, optimum_counterbalance, rod_string_loading,
    torque_analysis,
)

moment = optimum_counterbalance(op.pump, system.motion)  # N·m
torque = torque_analysis(op.pump, system.motion, CrankCounterbalance(max_moment=moment))
unit = check_pumping_unit("C-228D-213-86", op.pump, torque)
unit.torque_loading_percent                       # gearbox, % of its rating (about 70)
rod_string_loading(op.pump).loading_percent[0]    # top section, % (about 58)
```

`ok` is true where every check passes. The loading is in percent of what is allowed, so more
than 100 is an overload.

## A well from a file

`rodlift.case.load("well.toml")` reads the file that the commands read, and gives the same
objects: `case.fluid`, `case.well`, `case.inflow` and `case.rod_pump`.

## Warnings and errors

- A `rodlift.exceptions.RodliftWarning` is part of the result: collect it with
  `warnings.catch_warnings(record=True)` and report it. `CorrelationRangeWarning` is a method
  used outside its range, `UnitsWarning` an input that is probably in another unit, and
  `SimulationWarning` a run of a rod pump that needs attention.
- `rodlift.exceptions.InvalidInputError` is an input that cannot describe a well: correct the
  input, and do not catch the error to go on.
- A function on many wells: loop over the wells and keep the `status` of each. The fluid
  properties and the inflow also take NumPy arrays in one call.
