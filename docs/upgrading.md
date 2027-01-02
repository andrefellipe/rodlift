---
description: >-
  What rodlift 1.0 removes of the forms that the versions 0.1.0 to 0.4.0 deprecated, and
  what to write in their place.
---

# Upgrading to 1.0

rodlift 1.0 removes what 0.1.0 to 0.4.0 deprecated. Each of these forms has issued a
`DeprecationWarning` since the release that deprecated it, and since 0.6.0 the warning
says that the form is removed in 1.0 and names what replaces it. What 0.6.0 deprecated
is not removed: it keeps working, with its warning, in every 1.x release, and is removed
in 2.0 (the [changelog](changelog.md) lists it under *Deprecated* of 0.6.0).

## Find the old forms in your code

Before you upgrade, run your code with the release that you have, and let Python show
every deprecation warning:

```bash
python -W always::DeprecationWarning your_script.py
python -m pytest -W error::DeprecationWarning
```

Python shows a `DeprecationWarning` by default only when it comes from the script that
you run; `-W always::DeprecationWarning` also shows those from the modules that your
script imports. Each warning gives the file and line of your code that uses the old
form, and the message names its replacement. pytest lists the warnings of a test run at
its end, and `-W error::DeprecationWarning` makes a test that issues one fail. A warning
that says "will be removed in rodlift 1.0" needs a change before you upgrade; one that
says 2.0 can wait.

## What is removed

| In 0.x | In 1.0 | Deprecated in |
|---|---|---|
| `simulate(..., fluid_viscosity=...)` | `damping_viscosity=...` | 0.3.0 |
| `rod_pump_operating_point(..., fluid_viscosity=...)` | `damping_viscosity=...` | 0.3.0 |
| `rod_pump_operating_point(..., liquid_viscosity=...)` | `slippage_viscosity=...` | 0.3.0 |
| `z_factor_dranchuk_abou_kassem(..., tol=..., max_iter=...)` | `tolerance=...`, `max_iterations=...` | 0.3.0 |
| `flow_state(..., props=...)` | `properties=...` | 0.3.0 |
| `AirCounterbalance(pressure_bottom=..., pressure_top=...)`, and the attributes of these names | `bottom_pressure`, `top_pressure` | 0.3.0 |
| `shiu_beggs_relaxation_distance` with the arguments after `mass_rate` by position | the same arguments by name: `shiu_beggs_relaxation_distance(mass_rate, diameter=..., api=..., ...)` | 0.3.0 |
| `minimum_points_per_cycle(rods, motion)` | Nothing: `simulate` resolves a rod section of any length. `default_points_per_cycle(rods, motion)` gives the number of points that it chooses. | 0.4.0 |
| `liquid_compressibility(fluid, pressure, temperature)` | Nothing: `simulate` no longer uses it. `rodlift.pvt.oil.oil_compressibility` gives the compressibility of the oil. | 0.4.0 |
| the method name `"vasquez_beggs"` | `"vazquez_beggs"`, the authors' spelling | 0.1.0 |
| the method name `"guzov_litvinov"` | `"guzhov_litvinov"` | 0.1.0 |
| the statuses `"under_resolved"` and `"plunger_not_converged"` of `RodPumpResult`, and `"plunger_not_converged"` of `RodPumpOperatingPoint` | Nothing: they have not been returned since 0.4.0. | 0.4.0 |

## What an old form does in 1.0

It fails as an unknown name or argument does, with no warning first:

- an argument by its old name, or an argument of `shiu_beggs_relaxation_distance` after
  `mass_rate` by position, raises `TypeError`;
- a removed function or attribute raises `AttributeError`, and `ImportError` in an
  `import`;
- an old method name raises `InvalidInputError`, whose message lists the valid names;
- a result built with a removed status raises `InvalidInputError`. A comparison such as
  `result.status == "under_resolved"` is never true, and `mypy --strict` reports it.

## The other changes of 1.0

This page lists what 1.0 removes. The [changelog](changelog.md) lists every other change
of 1.0, among them those that change a number or a default.

One of them changes the numbers of code that names no method for the tubing:
`tubing_outflow`, `discharge_pressure` and `SimulationOptions` take
`aziz_govier_fogarasi` where 0.x took `hagedorn_brown_modified`. In a slow, gassy well
the pressure at the pump is higher, and with it the fluid load on the rods
([Scope and limitations](scope.md), *The default method for wells*). To keep the
numbers of 0.x, name the method: `method="hagedorn_brown_modified"` in the first two,
and `options=SimulationOptions(tubing_correlation="hagedorn_brown_modified")` in
`simulate` and `rod_pump_operating_point`.
