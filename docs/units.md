---
description: >-
  Every public function of rodlift takes and returns SI units: how a value in another
  unit goes in and comes out, and the names of the arguments and the results.
---

# Units

All public functions use SI units. Dimensionless inputs keep their customary
definitions: oil gravity in °API, gas specific gravity relative to air and water
specific gravity relative to pure water.

| Quantity | SI unit | Oilfield unit |
|---|---|---|
| pressure | Pa (absolute) | psia |
| temperature | K | °F |
| gas-oil ratio | m³/m³ | scf/STB |
| formation volume factor | m³/m³ | bbl/STB, ft³/scf |
| viscosity | Pa·s | cP |
| compressibility | 1/Pa | 1/psi |
| density | kg/m³ | lbm/ft³ |
| surface tension | N/m | dyn/cm |
| length, diameter | m | ft, in |
| force, load | N | lbf |
| torque | N·m | in·lbf |
| liquid rate | m³/s | m³/d, bbl/d |
| gas rate at standard conditions | m³/s | m³/d, scf/d |

Standard conditions are 14.696 psia (101 325 Pa) and 60 °F (288.71 K).

Use the converters in [`rodlift.units`](api/units.md), for example
`units.psi_to_pa`, `units.degf_to_k`, `units.lbf_to_n` and
`units.bbl_per_day_to_m3_per_s`. Each factor is also a constant of the module, the value
of one unit in SI (`units.PSI`, `units.INCH`, `units.LBF`, `units.IN_LBF`,
`units.M3_PER_DAY`, `units.BBL_PER_DAY` and others): multiply by it to go to SI and
divide by it to come back, as in `150 * units.BBL_PER_DAY` and
`rate / units.M3_PER_DAY`.

## A value with the name of its unit

A value that comes from a file, from a table or from an AI assistant has the name of its
unit with it. `units.to_si` takes the value and the name and returns the value in the
unit that rodlift works in, and `units.from_si` goes back:

```python
from rodlift import units

units.to_si(2.441, "in", kind="length")                 # m (about 0.0620014)
units.to_si(150.0, "psig", kind="pressure") / 1e6       # MPa, absolute (about 1.13554)
units.from_si(288.15, "degC", kind="temperature")       # °C (about 15.0)
units.parse_quantity("1500 bbl/d", kind="liquid_rate")  # m³/s (about 0.002760196)
```

The names are a closed list, `units.UNITS_BY_KIND`, in which every unit belongs to a
kind of quantity. The first unit of each kind is the one of the public functions.

| Kind | Unit of rodlift | Other units |
|---|---|---|
| `pressure` | `Pa` | `kPa`, `MPa`, `bar`, `psi`, `atm`, `kgf/cm2`; gauge: `psig`, `barg`, `kPag`, `kgf/cm2g` |
| `pressure_difference` | `Pa` | `kPa`, `MPa`, `bar`, `psi`, `kgf/cm2` |
| `temperature` | `K` | `degC`, `degF`, `degR` |
| `temperature_difference` | `K` | `degC`, `degF`, `degR` |
| `length` | `m` | `mm`, `cm`, `ft`, `in` |
| `area` | `m2` | `cm2`, `in2` |
| `liquid_rate` | `m3/s` | `m3/d`, `bbl/d` |
| `gas_rate` | `m3/s` | `m3/d`, `scf/d`, `Mscf/d` |
| `gas_oil_ratio` | `m3/m3` | `scf/STB` |
| `viscosity` | `Pa.s` | `mPa.s`, `cP` |
| `kinematic_viscosity` | `m2/s` | `mm2/s`, `cSt` |
| `density` | `kg/m3` | `g/cm3`, `lbm/ft3` |
| `force` | `N` | `kN`, `lbf`, `kgf` |
| `torque` | `N.m` | `kN.m`, `in.lbf` |
| `stress` | `Pa` | `MPa`, `GPa`, `psi` |
| `pumping_speed` | `1/min` |  |
| `time` | `s` |  |
| `damping_coefficient` | `1/s` |  |
| `power` | `W` | `kW`, `hp`, `cv` |
| `angle` | `rad` | `deg` |
| `fraction` | `1` | `%` |
| `compressibility` | `1/Pa` | `1/psi` |
| `surface_tension` | `N/m` | `mN/m`, `dyn/cm` |
| `velocity` | `m/s` | `ft/s` |
| `pressure_gradient` | `Pa/m` | `kPa/m`, `psi/ft` |
| `productivity_index` | `m3/s/Pa` | `m3/d/kPa`, `bbl/d/psi` |

- **The kind is a check.** With `kind="length"`, a diameter given in `psi` is refused
  before anything is computed, and the message lists the units of a length. Without a
  kind the name alone decides.
- **A temperature and a difference of temperatures are two kinds.** 20 °C is 293.15 K
  as a temperature and 20 K as a difference, so `degC` and `degF` are refused when no
  kind is given.
- **A gauge pressure is a unit of its own.** `psi` is absolute, as in `units.psi_to_pa`.
  `psig`, `barg`, `kPag` and `kgf/cm2g` add one standard atmosphere (101 325 Pa), and not
  the pressure of the air where the gauge was read.
- **A difference of pressures has no gauge.** A pressure that rises by 100 psi rises by
  the same on either scale, so `pressure_difference` takes the units of a pressure but
  the gauge ones and `atm`.
- **A name is written exactly as in the table**: `MPa` is not `mPa`. A few other
  spellings are read as well: `°C`, `°F` and `°R`; `³` and `²` for the powers and `·` for
  the dot (`m³/d`, `kgf/cm²`, `N·m`); `psia` for the `psi` of a pressure, which is
  absolute (a stress and a difference of pressures are in `psi`); `bpd` and `STB/d` for
  `bbl/d`; `spm` for `1/min`. Any other name is refused: expressions are not read, so
  `kg/cm2` and `lb/gal` are not units here.
- **The definitions**, from NIST Special Publication 811: `atm` is the standard
  atmosphere, 101 325 Pa; `kgf` is 9.806 65 N; `hp` is the mechanical horsepower,
  550 ft·lbf/s (745.70 W), and `cv` the metric one, 75 kgf·m/s (735.50 W); `cSt` is the
  centistokes, 1 mm²/s, and `in2` the square inch, 6.4516 cm². `Mscf/d` is a thousand
  standard cubic feet per day. A pumping speed stays in strokes per minute, the unit
  that the functions of the rod pump take.

`units.parse_quantity` reads a number and its unit from one text, `"150 psi"` or
`"35%"`: a decimal number with a point and without separators of thousands, then the
name.

A whole well is read in the same way, from a file in which each value has the unit that
its field takes: [A well as data](case.md).

## Names of arguments and results

Arguments are spelled out (`intake_pressure`, `surface_temperature`, `tolerance`,
`max_iterations`), with the qualifier first: `wellhead_pressure`, `casing_pressure`,
`bottom_pressure`. The exceptions are the standard symbols of the field, used as in the
textbooks:

| Name | Meaning |
|---|---|
| `api` | oil gravity, °API |
| `gas_sg`, `water_sg` | specific gravity of the gas (air = 1) and the water (pure water at 60 °F = 1; 1 or more) |
| `gor` | producing gas-oil ratio, m³/m³ |
| `rs`, `rw` | gas in solution in the oil and the water, m³/m³ |
| `bo`, `bw`, `bg` | formation volume factors, m³/m³ |
| `z` | gas compressibility factor |
| `vsl`, `vsg` | superficial liquid and gas velocities, m/s |
| `rho_l`, `rho_g`, `mu_l`, `mu_g`, `sigma` | liquid and gas density, viscosity; surface tension |

Some names look alike but mean different things:

- `water_cut` is the water fraction of the stock-tank liquid; `water_fraction` is a
  volume fraction of the liquid at the conditions in the pipe.
- `damping_factor` is the dimensionless damping of the wave equation; a
  `damping_coefficient` is in 1/s.
- `damping_viscosity` is the viscosity used for the rod–fluid damping and
  `slippage_viscosity` the one used for plunger slippage; fluid properties themselves
  come from the black-oil model.
- `fillage` of `simulate` is, of the volume that the pump takes in, the part that is the
  fluid of the well; the `fillage` of a pump card (`read_pump_card`) is its net stroke
  over its gross stroke.
- `net_stroke` of a pump card is the travel of the plunger from the opening of the
  travelling valve to the bottom of the stroke; `effective_pump_stroke` of a simulation
  is its travel with the standing valve open, which is the longer of the two where the
  pump holds gas: on the way down the plunger compresses all the gas of the pump before
  the travelling valve opens, and on the way up only the gas between the valves expands
  before the standing valve does.
- `pump_stroke` of a simulation is the stroke of the plunger in the barrel, the
  `gross_stroke` of its pump card; `plunger_travel` of a diagnosis, which is not given
  the tubing, is the travel of the plunger relative to the ground, the `plunger_travel`
  of its pump card. With tubing that is not anchored the travel is longer than the
  stroke in the barrel by the stretch of the tubing. Up to rodlift 1.1 the travel of a
  diagnosis had the name `pump_stroke` too: that name still gives it until 2.0, with a
  `DeprecationWarning`.
- `dead_space` of a pump is the distance between its valves with the rods at rest;
  `min_valve_spacing`, of a simulation result and of `read_pump_card`, is the smallest
  distance between them in the cycle, which is shorter by the overtravel of the plunger.
