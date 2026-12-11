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
