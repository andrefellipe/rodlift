# rodlift

**Sucker-rod pumping, multiphase well flow and black-oil fluid properties in Python.**

rodlift is an open-source library for production engineering. It provides the
standard industry correlations as plain, typed Python functions — each citing its
original publication — and composes them into higher-level models.
[Why rodlift](why.md) says what it is for and how it compares with other open tools.

!!! note "Status: stable API"
    Every part listed below is available. From version 1.0 on, a public name is renamed or
    removed only in a new major version, after a deprecation
    ([Stability of the API](scope.md#stability-of-the-api)); see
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
- **Validated.** Checked against published worked examples, a separately maintained
  reference implementation, other open-source packages (see [Validation](validation.md))
  and physical invariants with property-based tests.
- **Typed.** The package ships `py.typed` and passes `mypy --strict`.

## Roadmap

1. Fluid properties (PVT) — available
2. Multiphase-flow correlations — available
3. Pressure and temperature traverses — available
4. Sucker-rod pumping simulator — available
5. Pumping-unit kinematics, gearbox torque and counterbalance, diagnostic analysis
   (pump cards from measured surface cards) — available since 0.2.0
6. Plunger slippage, inflow performance and nodal analysis, design checks for the rods
   and the pumping unit — available since 0.3.0

What comes next is in the
[milestones](https://github.com/andrefellipe/rodlift/milestones), one per release, and
in the [roadmap issue](https://github.com/andrefellipe/rodlift/issues/119), which says
what each release is for.
