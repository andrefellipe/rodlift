# Getting started

## Installation

```bash
pip install --pre rodlift
```

rodlift is currently in alpha, so `--pre` is needed.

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

rs = oil.solution_gor(8e6, 350.0, api=35, gas_sg=0.8, method="glaso")
z = gas.z_factor(15e6, 360.0, gas_sg=0.7, y_co2=0.05)
```

## Warnings

Correlations used outside the range they were developed for emit a
`rodlift.exceptions.CorrelationRangeWarning` and still return a value. Turn them into
errors with the standard `warnings` module if you prefer strictness:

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
    liquid_rate=300 / 86400,           # 300 m³/d of stock-tank liquid, in m³/s
    pressure=1.5e6,                    # wellhead pressure, Pa
    start="outlet",                    # march down, against the flow
    inlet_temperature=units.degc_to_k(80),
    outlet_temperature=units.degc_to_k(30),
    method="hagedorn_brown_modified",
    temperature_model="shiu_beggs",
)
result.end_pressure   # flowing bottomhole pressure, Pa
result.holdup         # liquid holdup per segment
```

## A sucker-rod pumping simulation

Predictive surface and downhole dynamometer cards:

```python
from rodlift.pvt import BlackOil
from rodlift.rodpump import Pump, RodSection, RodString, SurfaceMotion, Tubing, simulate

IN = 0.0254
rods = RodString(
    (RodSection(length=600.0, diameter=0.875 * IN), RodSection(length=700.0, diameter=0.75 * IN)),  # top section first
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
    fluid_viscosity=0.01,        # Pa·s
    points_per_cycle=400,
)
result.surface_position, result.surface_load   # surface card (m, N)
result.pump_position, result.pump_load         # downhole card (m, N)
result.peak_polished_rod_load                  # N
result.liquid_rate * 86400                     # m³/d delivered
```

!!! tip "Grid resolution"
    The scheme needs a grid spacing of at least the speed of sound times the time step.
    If a rod section ends up with fewer than two elements, rodlift warns: increase
    `points_per_cycle` (a few hundred is typical).
