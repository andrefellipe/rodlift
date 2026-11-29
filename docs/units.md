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

Standard conditions are 14.696 psia (101 325 Pa) and 60 °F (288.71 K).

Use the converters in [`rodlift.units`](api/units.md), for example
`units.psi_to_pa`, `units.degf_to_k` and `units.scf_per_stb_to_m3_per_m3`.
