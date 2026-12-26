# rodlift

**Sucker-rod pumping, multiphase well flow and black-oil fluid properties in Python.**

[![CI](https://github.com/andrefellipe/rodlift/actions/workflows/ci.yml/badge.svg)](https://github.com/andrefellipe/rodlift/actions/workflows/ci.yml)
[![Coverage](https://codecov.io/gh/andrefellipe/rodlift/graph/badge.svg)](https://codecov.io/gh/andrefellipe/rodlift)
[![PyPI](https://img.shields.io/pypi/v/rodlift.svg)](https://pypi.org/project/rodlift/)
[![conda-forge](https://img.shields.io/conda/vn/conda-forge/rodlift.svg)](https://anaconda.org/conda-forge/rodlift)
[![Python](https://img.shields.io/pypi/pyversions/rodlift.svg)](https://pypi.org/project/rodlift/)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](https://github.com/andrefellipe/rodlift/blob/main/LICENSE)
[![Docs](https://img.shields.io/badge/docs-rodlift.andrefellipelabs.com-blue.svg)](https://rodlift.andrefellipelabs.com)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24734404.svg)](https://doi.org/10.5281/zenodo.24734404)
[![OpenSSF Best Practices](https://www.bestpractices.dev/projects/18224/badge)](https://www.bestpractices.dev/projects/18224)

Documentation: [English](https://rodlift.andrefellipelabs.com) · [Português (Brasil)](https://rodlift.andrefellipelabs.com/latest/pt-BR/)

> **Status: stable API.** Fluid properties, multiphase-flow correlations, pressure traverses,
> the rod-pump simulator and diagnostic model, inflow and nodal analysis are available. From
> 1.0 on, a public name is renamed or removed only in a new major version, after a deprecation
> ([Stability of the API](https://rodlift.andrefellipelabs.com/latest/scope/#stability-of-the-api)).
> Every method's evidence (original publication, published
> reproduction or worked example) is on the
> [verification page](https://rodlift.andrefellipelabs.com/latest/verification/), and its limits
> on [Scope and limitations](https://rodlift.andrefellipelabs.com/latest/scope/).

## Features

- **Black-oil PVT** – solution GOR and bubble point (Standing, Lasater, Vazquez–Beggs,
  Glasø, Kartoatmodjo–Schmidt), oil FVF, compressibility (Trube, Vazquez–Beggs), dead-,
  live- and undersaturated-oil viscosity (ASTM D341, Beal, Beggs–Robinson, Egbogah–Ng,
  Glasø, Singh, Chew–Connally), gas z-factor (Dranchuk–Abou-Kassem with Wichert–Aziz
  sour-gas correction), gas viscosity (Lee–Gonzalez–Eakin), water properties, emulsion
  viscosity and surface tension.
- **Multiphase flow** – 25 pressure-gradient correlations for vertical, inclined and
  horizontal pipes (Beggs–Brill, Hagedorn–Brown, Duns–Ros, Orkiszewski, Aziz et al.,
  Mukherjee–Brill, Hasan–Kabir, Dukler, Eaton, Lockhart–Martinelli and more), seven
  liquid-holdup correlations and mechanistic flow-pattern maps.
- **Pressure traverses** – pressure and temperature along wells and pipelines with any
  correlation, from either end, with steps chosen from an estimate of their error,
  Shiu–Beggs/Ramey temperatures and Flanigan's hilly-terrain correction.
- **Sucker-rod pumping** – predictive dynamometer cards (surface and downhole) from
  the damped wave equation, with pump-chamber gas and liquid compressibility, tubing
  stretch, rod–fluid damping, rod load and stress envelopes, and delivered liquid rate.
- **Diagnosis and design** – the pump card from a measured surface card (finite
  differences or Fourier series) and its reading (strokes, fluid load, intake pressure,
  fluid pound or gas interference), pumping-unit kinematics, gearbox torque and
  counterbalance, plunger slippage, and checks of the rods and the unit against their
  ratings.
- **Inflow and nodal analysis** – inflow performance curves (linear, Vogel, Fetkovich,
  composite, Wiggins) and the operating point of a flowing or a rod-pumped well.
- **A command-line program** – `rodlift`, installed with the library from version 1.1
  on: the fluid, the pressure traverse, the inflow and the operating point of a well
  written as a case file, the operating point, the simulation, the design checks and the
  diagnosis of its rod pump, the methods with their sources, units and the check of a
  case, as a short table or as JSON for a script or an AI agent.
- **A server for AI assistants** – `rodlift-mcp`, installed with the extra
  `rodlift[mcp]` or as `rodlift-mcp` itself from version 1.1 on, and as a bundle for
  Claude Desktop with each release: a server of the Model Context Protocol whose tools
  give a model the properties of a fluid, the pressure traverse, the inflow and the
  operating point of a flowing well, the operating point, the simulation, the design
  checks and the diagnosis of a rod pump, and the methods with their sources. Every
  quantity of a call carries its unit, so that the model does no arithmetic of its own.
- **Plots of the results** – `rodlift.plot`, installed with the extra `rodlift[plot]`
  from version 1.2 on: the dynamometer cards, the stresses along the rod string with
  their limits, the pressure traverse, the nodal curves and the gearbox torque, drawn
  with Matplotlib on axes of yours or on a new figure.
- **SI units everywhere**, with explicit converters for oilfield units in
  `rodlift.units`.
- **Vectorised PVT** – fluid-property functions accept scalars or NumPy arrays; flow
  correlations evaluate one `FlowState` at a time.
- **Typed** (`py.typed`, mypy-strict) and validated against published worked examples,
  a separately maintained reference implementation and other open-source packages; every
  method cites its original publication.

## Installation

```bash
pip install rodlift            # Python 3.11 or later
pip install "rodlift[mcp]"     # with the server for AI assistants, from version 1.1 on
pip install "rodlift[plot]"    # with the plots of the results, from version 1.2 on

conda install -c conda-forge rodlift    # the library, in a conda environment
```

## Quick start

```python
from rodlift import units
from rodlift.pvt import BlackOil, Correlations

fluid = BlackOil(
    api=30.0,
    gas_sg=0.75,
    gor=units.scf_per_stb_to_m3_per_m3(500),
    water_cut=0.3,
    correlations=Correlations(solution_gor="vazquez_beggs", oil_fvf="vazquez_beggs"),
)
props = fluid.properties(pressure=10e6, temperature=units.degf_to_k(180))
print(props.bubble_point, props.bo, props.oil_viscosity, props.z)
```

Individual correlations are plain functions:

```python
from rodlift.pvt import oil

rs = oil.solution_gor(8e6, 350.0, api=35, gas_sg=0.8, method="glaso")  # m³/m³
```

A rod pump at 1,300 m, simulated with the wave equation:

```python
from rodlift import units
from rodlift.pvt import BlackOil
from rodlift.rodpump import Pump, RodSection, RodString, SurfaceMotion, Tubing, simulate

IN = units.INCH  # one inch, in metres
result = simulate(
    RodString(
        (  # top section first
            RodSection(length=600.0, diameter=0.875 * IN),
            RodSection(length=700.0, diameter=0.75 * IN),
        ),
        polished_rod_diameter=1.25 * IN,
    ),
    Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True),
    Pump(plunger_diameter=1.75 * IN, dead_space=0.5),
    SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0),
    BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.4),
    intake_pressure=1.5e6, wellhead_pressure=1.0e6,     # Pa
    pump_temperature=340.0, surface_temperature=300.0,  # K
    damping_viscosity=0.01,                             # Pa·s
)
result.surface_position, result.surface_load   # surface card (m, N)
result.pump_position, result.pump_load         # pump card (m, N)
result.peak_polished_rod_load / 1e3            # kN (about 55.4)
result.liquid_rate / units.M3_PER_DAY          # m³/d delivered (about 21.8)
```

[Getting started](https://rodlift.andrefellipelabs.com/latest/getting-started/) follows
one well through the rest: the inflow curve fitted to a well test, the operating point of
the flowing well and its pressure traverse, the rod pump that balances with the reservoir,
the gearbox torque and the checks of the unit and of the rods, and the pump card
diagnosed from a surface card.

## Roadmap

1. Fluid properties (PVT) ✅
2. Multiphase-flow correlations ✅
3. Pressure and temperature traverses along wells and pipelines ✅
4. Sucker-rod pumping simulator ✅
5. Pumping-unit kinematics, gearbox torque and counterbalance, diagnostic analysis ✅
6. Plunger slippage, inflow performance and nodal analysis, design checks ✅

What comes next is in the
[milestones](https://github.com/andrefellipe/rodlift/milestones), one per release, and
in the [roadmap issue](https://github.com/andrefellipe/rodlift/issues/119), which says
what each release is for.

## Getting help

Ask questions and share what you do with rodlift in
[Discussions](https://github.com/andrefellipe/rodlift/discussions); report bugs in
[Issues](https://github.com/andrefellipe/rodlift/issues).
[SUPPORT.md](https://github.com/andrefellipe/rodlift/blob/main/SUPPORT.md) says what to
expect, [GOVERNANCE.md](https://github.com/andrefellipe/rodlift/blob/main/GOVERNANCE.md)
how decisions are made, and the documentation which
[versions of Python and NumPy](https://rodlift.andrefellipelabs.com/latest/scope/#supported-versions)
are supported.

## Contributing

See [CONTRIBUTING.md](https://github.com/andrefellipe/rodlift/blob/main/CONTRIBUTING.md). Bug reports and pull requests are welcome.

## AI assistance

rodlift is developed with AI assistance (Claude, by Anthropic): much of the code, tests
and documentation was drafted with it. The author makes the design decisions, checks each
method against its publication (see the
[verification page](https://rodlift.andrefellipelabs.com/latest/verification/)) and
reviews every change.

## License

Apache License 2.0 — see [LICENSE](https://github.com/andrefellipe/rodlift/blob/main/LICENSE).
