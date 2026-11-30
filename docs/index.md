# rodlift

**Sucker-rod pumping, multiphase well flow and black-oil fluid properties in Python.**

rodlift is an open-source library for production engineering. It provides the
standard industry correlations as plain, typed Python functions — each citing its
original publication — and composes them into higher-level models.

!!! note "Status: beta"
    All four layers are available. The API may still change before version 1.0; see
    [Scope and limitations](scope.md) for what the models cover.

## Design principles

- **SI units everywhere** in the public API, with explicit converters for oilfield
  units in [`rodlift.units`](units.md).
- **Published physics.** Every method implements the equations of its publication;
  where rodlift departs from them or combines them in its own way, the documentation
  says so ([verification status](verification.md)).
- **Vectorised fluid properties.** The PVT functions accept scalars or NumPy arrays;
  flow correlations, traverses and the rod-pump simulator work on one state or well at
  a time.
- **Validated.** Checked against published worked examples, an independent reference
  implementation (see [Validation](validation.md)) and physical invariants with
  property-based tests.
- **Typed.** The package ships `py.typed` and passes `mypy --strict`.

## Roadmap

1. Fluid properties (PVT) — available
2. Multiphase-flow correlations — available
3. Pressure and temperature traverses — available
4. Sucker-rod pumping simulator — available

Planned next: plunger slippage, and inflow performance with nodal analysis. Exact
pumping-unit kinematics, gearbox torque with counterbalance, and diagnostic analysis
(pump cards from measured surface cards) are available in the development version.