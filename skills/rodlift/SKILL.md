---
name: rodlift
description: >-
  Computes oil-well production with rodlift, a Python library and command-line program of
  published petroleum-engineering methods. Use when the user asks about black-oil fluid
  properties (bubble point, solution GOR, formation volume factor, viscosity, z-factor),
  well inflow (IPR, Vogel, Fetkovich, productivity index), the pressure drop or the
  temperature along tubing or a pipeline (Beggs and Brill, Hagedorn and Brown, Duns and
  Ros), nodal analysis, or sucker-rod pumping: beam pumping units, rod strings,
  dynamometer cards, gearbox torque, polished-rod loads, pump intake pressure. Also use
  when code imports rodlift or a file is a rodlift case. Not for gas lift, electric
  submersible pumps, reservoir simulation or drilling.
license: Apache-2.0
compatibility: Needs Python 3.11 or later and a shell. rodlift is installed from PyPI or conda-forge.
metadata:
  rodlift: "1.1.0"
---

# Computing a well with rodlift

rodlift has the published methods of production engineering, each checked against its
source. Take every number from a calculation of rodlift. Do not write a correlation from
memory, and do not estimate a result.

## Before the first calculation

- `rodlift --version` says whether it is installed, and which version. If it is not,
  install it as the project installs its packages (`pip install rodlift`, or
  `conda install -c conda-forge rodlift`).
- This skill was written with the version in its `metadata`. Where the installed one
  differs, `rodlift COMMAND --help` and Python's `help()` are right and this text is not.
- Do not guess the name of a function, an argument, a unit or a method: look it up there,
  or with `rodlift methods`.

## Command or Python

- **The command** for one well and one question. The well is a file, each quantity has its
  unit, and `--json` writes one object. See
  [references/command-line.md](references/command-line.md).
- **Python** for many wells, a search, a plot, or a calculation inside a program. See
  [references/python.md](references/python.md).

| Question | Command | Python |
|---|---|---|
| Fluid properties at a pressure and a temperature | `rodlift fluid` | `rodlift.pvt.BlackOil` |
| Rate at a flowing pressure, maximum rate | `rodlift inflow` | `rodlift.inflow.CompositeIPR`, `rodlift.inflow.VogelIPR` |
| Pressure at the other end of a tubing or a pipeline | `rodlift traverse` | `rodlift.traverse.pressure_traverse` |
| Temperature along a well | `rodlift temperature` | `rodlift.traverse.TemperatureProfile` |
| Does the well flow, and at what rate | `rodlift nodal` | `rodlift.nodal.operating_point` |
| Rate of a rod-pumped well | `rodlift pump` | `rodlift.nodal.rod_pump_operating_point` |
| Loads, strokes and cards at a pump intake pressure | `rodlift simulate` | `rodlift.rodpump.simulate` |
| Do the gearbox, the structure and the rods carry it | `rodlift checks` | `rodlift.rodpump.check_pumping_unit`, `rodlift.rodpump.rod_string_loading` |
| The pump card behind a measured surface card | `rodlift diagnose` | `rodlift.rodpump.diagnose` |
| Stroke and motion of a pumping unit | `rodlift unit` | `rodlift.rodpump.PumpingUnit` |
| Which methods there are, with their sources | `rodlift methods` | |
| A quantity in another unit | `rodlift convert` | `rodlift.units.to_si`, `rodlift.units.from_si` |

## Rules for every answer

1. **Units.** Python functions take and return SI: Pa, K, m, m³/s, N. The command takes
   the unit that the user gave, as `"150 psi"`; do not convert it yourself.
2. **Pressures are absolute.** A reading of a gauge is not: write it as `"200 psig"` to
   the command. Where the user does not say which one a wellhead pressure is, say which
   you took.
3. **Read `status` before a number.** Only `ok` is a result to quote. Any other status is
   the answer: `no_flow` means that the well does not flow, `pump_tagging` that the plunger
   hits the standing valve. In Python, use `result.ok` or `result.raise_for_status()`.
   A NaN is a value that has no meaning, not a zero.
4. **Tell the user every warning**, with what it means for the number. Do not silence one
   to make the output clean. A `UnitsWarning` usually means that a unit is wrong: check
   it, and compute again.
5. **Name the method**, and its source: `rodlift methods KIND METHOD` gives it. A default
   is a choice and not the best method for every well. The correlations for pressure drop
   can differ by tens of percent, so where a measured pressure exists, compare several of
   them with it.
6. **Say what you assumed.** An input that the user did not give is named with the value
   that you took for it.

## What rodlift does not do

Say so when the question needs one of these, and do not make up a result:

- gas lift, electric submersible pumps, progressing cavity pumps;
- compositional fluids, condensates, volatile oils;
- transient flow, in the well or in the reservoir;
- chokes and other restrictions;
- horizontal wells and gas wells as inflow;
- rod pumping of a deviated well, or friction between rods and tubing;
- the choice of a pump, a rod taper or a pumping unit: it checks the design that it is
  given. Compare several designs instead;
- the dimensions of commercial pumping units: ask the user for those of the manufacturer.

## Where to read more

The documentation of version X.Y.Z is at `https://rodlift.andrefellipelabs.com/X.Y/`:
`scope/` for the limits of each model, `verification/` for how each method was checked,
`units/` and `case/` for the units and the file of a well.
