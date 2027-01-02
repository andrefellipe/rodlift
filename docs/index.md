# rodlift

**Sucker-rod pumping, multiphase well flow and black-oil fluid properties in Python.**

rodlift is an open-source library for production engineering. From the fluid, the
equipment and the reservoir of an oil well it computes the pressure along the tubing,
the rate at which the well flows or pumps, the loads on the rods and on the pumping
unit, and the card at the pump. Each method is implemented as it was published, and
names its source. [Why rodlift](why.md) says what the library is for and how it compares
with other open tools.

It needs Python 3.11 or later, and NumPy is its only dependency:

```bash
pip install rodlift
```

## A rod pump in one call

A pump at 1,300 m, on rods of two diameters:

```python
from rodlift import units
from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    Pump, RodSection, RodString, SurfaceMotion, Tubing, simulate,
)

IN = units.INCH  # one inch, in metres
rods = RodString(
    (  # top section first
        RodSection(length=600.0, diameter=0.875 * IN),
        RodSection(length=700.0, diameter=0.75 * IN),
    ),
    polished_rod_diameter=1.25 * IN,
)
result = simulate(
    rods,
    Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True),
    Pump(plunger_diameter=1.75 * IN, dead_space=0.5),
    SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0),
    BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.4),
    intake_pressure=1.5e6, wellhead_pressure=1.0e6,     # Pa
    pump_temperature=340.0, surface_temperature=300.0,  # K
    damping_viscosity=0.01,                             # Pa·s
)
print(f"{result.liquid_rate / units.M3_PER_DAY:.1f} m³/d")
print(f"{result.peak_polished_rod_load / 1e3:.1f} kN")
```

which prints the liquid that the pump delivers and the highest load on the polished rod:

```text
21.8 m³/d
55.4 kN
```

<!-- figure: home_cards -->

The result has both cards of the figure: the load on the polished rod over one cycle,
and the load at the pump, with the gas in its chamber. The wave equation of the rods
connects them.

## Three ways in

### You have a well

[Getting started](getting-started.md) follows one well in Python, from its fluid and its
well test to a rod pump whose loads are checked. The guides after it go further: [the
simulation](rod-pump-simulation.md), [the choice of a pump and a speed](well-design.md),
[a table of many wells](tables.md). Without writing Python, [the command
`rodlift`](cli.md) takes a well from [a case file](case.md), and [an AI
assistant](mcp.md) can make the calculations in a conversation.

### You study methods, or publish with them

[Validation](validation.md) compares the methods with published examples, with other
packages and with measured wells. [Verification status](verification.md) has the source
and the evidence of each one, and the theory pages its equations. [Scope and
limitations](scope.md) says what the models leave out, and [How to cite](citing.md) what
to cite.

### You want to change something

[CONTRIBUTING.md](https://github.com/andrefellipe/rodlift/blob/main/CONTRIBUTING.md) has
the steps, and [Design decisions](design.md) the reasons for what the library is. What
comes next is in the [milestones](https://github.com/andrefellipe/rodlift/milestones),
one per release, and in the [roadmap
issue](https://github.com/andrefellipe/rodlift/issues/119), which says what each release
is for.

## What it has

- **Fluids**: the properties of a black oil with its gas and its water, from published
  correlations that you choose.
- **Flow in wells and pipelines**: 25 correlations for the pressure gradient, and the
  pressure and the temperature along a pipe, from either end.
- **Rod pumps**: the cards, the rate and the loads from the wave equation; the pump card
  from a measured surface card; the torque at the gearbox; the slippage; and the checks
  of the rods and of the pumping unit.
- **The whole well**: inflow curves, and the operating point of a flowing or of a
  rod-pumped well.
- **Around the library**: the command `rodlift`; the server `rodlift-mcp`, which gives
  the calculations to an AI assistant by the Model Context Protocol; and
  [plots](getting-started.md#8-plots) of the results.

## What you can rely on

- **Published physics.** Every method implements the equations of its publication. Where
  rodlift departs from them or combines them in its own way, the documentation says so
  ([Verification status](verification.md)).
- **Checks.** Worked examples of the publications, a separately maintained reference
  implementation, other open-source packages, and physical identities with
  property-based tests ([Validation](validation.md)).
- **SI units everywhere** in the public functions, with converters for the units of the
  field in [`rodlift.units`](units.md).
- **A stable interface.** From version 1.0 on, a public name is renamed or removed only
  in a new major version, after a deprecation ([Stability of the
  API](scope.md#stability-of-the-api)).
- **Arrays and types.** The fluid properties take numbers or NumPy arrays; the flow
  correlations, the traverses and the rod pump work on one state or one well at a time.
  The package ships `py.typed` and passes `mypy --strict`.
