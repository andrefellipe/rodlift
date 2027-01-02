---
description: >-
  A well as data: a TOML or JSON file with a unit beside a number, which rodlift reads
  into its objects, checks and writes back.
---

# Case files: a well as data

Python code describes a well with objects: a `BlackOil`, a `Pipe`, a `RodPumpSystem`. A
program that reads the well from a file, a notebook that keeps the well beside its
results, and a service that receives a well from another program need the same well as
data. A *case* is that: the parts of one well as a mapping, in TOML or in JSON, with the
names that the classes have. The classes build and check what is read, so that a case
gives the numbers that the same well gives in Python.

## A case

The well of [Getting started](getting-started.md), as it is years later with its rod
pump, in a file:

```toml title="well.toml"
format_version = 1

[fluid]
api = 30.0
gas_sg = 0.7
gor = 60.0                # m3/m3: a number alone is in the SI unit of its field
water_cut = "40 %"

[well]
bottomhole_temperature = "70 degC"
surface_temperature = "25 degC"
wellhead_pressure = "0.5 MPa"
pipe = { type = "Pipe.vertical_well", depth = 1500.0, diameter = "2.441 in" }

[inflow]
type = "CompositeIPR.from_test"
reservoir_pressure = "9 MPa"
rate = "20 m3/d"
pressure = "5 MPa"
bubble_point = "12.233 MPa"
water_cut = "40 %"

[rod_pump.rods]
polished_rod_diameter = "1.25 in"
sections = [              # top section first
    { length = 600.0, diameter = "0.875 in" },
    { length = 900.0, diameter = "0.75 in" },
]

[rod_pump.tubing]
inner_diameter = "2.441 in"
outer_diameter = "2.875 in"
anchored = true

[rod_pump.pump]
plunger_diameter = "1.75 in"
dead_space = 0.5

[rod_pump.motion]
type = "PumpingUnit"
geometry = "class_i"
a = "111 in"
c = "96.05 in"
p = "114 in"
r = "37 in"
k = "151.34 in"
i = "96 in"
strokes_per_minute = 8.0
```

`load` reads the file. The parts of the case are the objects that *Getting started*
builds, and the calculations take them as they take those:

```python
from rodlift import units
from rodlift.case import load
from rodlift.nodal import rod_pump_operating_point

case = load("well.toml")
case.fluid.water_cut                     # 0.4: a fraction, the unit of the field
case.well.bottomhole_temperature         # K (about 343.15)
case.well.pipe.sections[0].diameter      # m (about 0.0620014)
case.rod_pump.motion.stroke_length       # polished-rod stroke, m (about 2.24)

well = case.need("well")
op = rod_pump_operating_point(
    case.need("inflow"), case.need("rod_pump"),
    wellhead_pressure=well.wellhead_pressure,
    pump_temperature=well.bottomhole_temperature,
    surface_temperature=well.surface_temperature,
    damping_viscosity=0.005,             # Pa·s, for the rod-fluid damping
    plunger_clearance=0.004 * units.INCH, plunger_length=48 * units.INCH,
)
op.status                                # "ok"
op.rate / units.M3_PER_DAY               # m³/d (about 21.4)
op.intake_pressure / 1e6                 # MPa (about 4.6)
op.pump.peak_polished_rod_load / 1e3     # kN (about 54)
```

These are the numbers of that page. `loads(text, "toml")` and `loads(text, "json")` read
a text, and `Case.from_dict(data)` reads a dictionary that another program has parsed.

A case has five parts, each one optional:

| Part | Class | What it describes |
|---|---|---|
| `fluid` | [`BlackOil`][rodlift.pvt.BlackOil] | The produced fluid |
| `well` | [`Well`][rodlift.case.Well] | The pipe from the bottom of the well to the wellhead, the temperatures at its two ends and the wellhead pressure |
| `inflow` | [`LinearIPR`][rodlift.inflow.LinearIPR], [`VogelIPR`][rodlift.inflow.VogelIPR], [`FetkovichIPR`][rodlift.inflow.FetkovichIPR], [`WigginsIPR`][rodlift.inflow.WigginsIPR] or [`CompositeIPR`][rodlift.inflow.CompositeIPR] | What the reservoir delivers |
| `rod_pump` | [`RodPumpSystem`][rodlift.rodpump.RodPumpSystem] | The rod string, the tubing, the pump and the pumping unit, or the motion of the polished rod |
| `options` | [`SimulationOptions`][rodlift.rodpump.SimulationOptions] | The numerical choices of the rod-pump simulation |

- **The keys of a part are the fields of its class**, with the meaning, the unit and the
  default that the [API reference](api/case.md) gives for each. A key that is not a
  field is refused.
- **A calculation takes the parts that it needs.** `case.fluid` is `None` in a case
  without a fluid. `case.need("well")` returns the part, or raises `InvalidInputError`
  for a case that has none: with `by="a pressure traverse"` the message is `the case has
  no well, which a pressure traverse needs`.
- **The rod pump pumps the fluid of the case.** In the data, `rod_pump` has no `fluid`
  of its own, and a case with a rod pump has a fluid.
- **A case holds data and no calculation.** *Getting started* computes the bubble point
  of the inflow from the fluid, `fluid.bubble_point(RESERVOIR_TEMPERATURE)`. In a case
  it is a number: 12.233 MPa here.

<!-- numbers:
12.233 MPa = shown("bubble_point", of="well.toml")
-->

## Numbers and their units

A number alone is in the unit of rodlift for its field, the SI unit that the API
reference gives: a pressure in Pa, absolute; a temperature in K; a rate in m³/s. A value
in another unit carries the name of the unit, in one of two forms:

```python
from rodlift.pvt import BlackOil

fluid = BlackOil.from_dict(
    {
        "api": 30.0,
        "gas_sg": 0.7,
        "gor": "337 scf/STB",                         # as text: the number, then the unit
        "water_cut": {"value": 40.0, "unit": "%"},    # as a mapping, for a program
    }
)
fluid.gor         # m³/m³ (about 60.02)
fluid.water_cut   # a fraction (about 0.4)
```

- **The units are those of [`rodlift.units`](units.md#a-value-with-the-name-of-its-unit)**,
  with the same names and the same conversion: `"70 degC"` in a case is
  `units.to_si(70.0, "degC", kind="temperature")`, to the last bit.
- **Each field has its kind of quantity**, and takes the units of that kind alone. A
  diameter in `psi` is refused, with the units of a length in the message.
- **A pressure is absolute.** `"150 psig"` is read as a gauge pressure, to which one
  standard atmosphere is added. A field that is the reading of a gauge by its
  definition, as the tank pressures of an `AirCounterbalance`, takes the units of a
  difference of pressures: `psi` and `bar`, and not `psig`.
- **A list of numbers takes one unit for all of them**, as in
  `pressure = { value = [2.0, 6.0, 12.0], unit = "MPa" }` for a column of a `PVTTable`,
  or a unit with each number.
- **A field without a unit is a number alone**: the oil gravity in °API, a specific
  gravity, a count. A field that is a whole number, as `cycles`, takes `6` and `6.0` and
  refuses `6.5`, and also a whole number that 64 bits do not hold.
- **Every number is finite.** `nan` and `inf`, which TOML has, are refused, and so is a
  value that becomes infinite in the unit of rodlift.
- **A name is text and a choice is `true` or `false`**: `geometry = "class_i"`,
  `anchored = true`.

## Which class: `type`

Where one of several classes can stand, `type` names the class. The inflow of a case is
one of five, and the motion of a rod pump is a `PumpingUnit` or a `SurfaceMotion`. Where
one class alone can stand, as for `fluid`, `type` may be left out.

`type` also names a class method that builds the object, and the keys are then the
arguments of that method. The case above describes its pipe as a vertical well of one
diameter, and its inflow by a well test:

| `type` | The keys |
|---|---|
| `Pipe.vertical_well`, `Pipe.straight` | The arguments of [`Pipe.vertical_well`][rodlift.traverse.geometry.Pipe.vertical_well] and of [`Pipe.straight`][rodlift.traverse.geometry.Pipe.straight] |
| `LinearIPR.from_test`, `VogelIPR.from_test`, `FetkovichIPR.from_test`, `WigginsIPR.from_test`, `CompositeIPR.from_test` | The well test that gives the relationship: the reservoir pressure, a rate and its flowing pressure, and what else the class needs |
| `FetkovichIPR.from_tests` | Several tests, as lists |
| `SurfaceMotion.harmonic` | A stroke length and a pumping speed |

The case keeps the object and not the way in which it was described: the pipe above is
a `Pipe` of one section, and it is written as its sections.

## What is refused

A case that cannot be read raises `InvalidInputError`, and the message starts with the
place of what is wrong:

```python
from pathlib import Path

from rodlift.case import loads
from rodlift.exceptions import InvalidInputError

text = Path("well.toml").read_text(encoding="utf-8")
for right, wrong in [
    ('water_cut = "40 %"', 'watercut = "40 %"'),      # a key that is not a field
    ('"1.75 in"', '"1.75 psi"'),                      # a unit of another kind
    ('"0.75 in"', '"-0.75 in"'),                      # a value that the class refuses
    ("format_version = 1", "format_version = 2"),     # a version that this release does not know
]:
    try:
        loads(text.replace(right, wrong, 1), "toml")
    except InvalidInputError as error:
        print(error)
```

which prints

```text
fluid: BlackOil has no field 'watercut': did you mean 'water_cut'? it has api, gas_sg, gor, water_cut, water_sg, y_n2, y_co2, y_h2s, separator, correlations, pour_point, viscosity_reference, viscosity_reference_kinematic and pvt_table
rod_pump.pump.plunger_diameter: its unit must be a unit of length, one of m, mm, cm, ft, in, got 'psi', which is a unit of pressure, of pressure_difference and of stress
rod_pump.rods.sections[1].diameter: rod section diameter must be positive, got -0.019049999999999997
format_version: is 2, and this release of rodlift reads the version 1: a later release wrote these data, and reads them
```

- **The reader checks the form** of the data: the keys, the kind of each value and its
  unit. **The class checks the values**, as it does in Python code, and its message
  comes after the place, with the value in the unit of rodlift.
- **A refusal is short, whatever the data.** The reader writes a value into its message
  in a few words: a long text by its two ends, a long list by its first values. A
  message that a class, or the parser of TOML, made longer than 1000 characters comes
  without its middle.
- **`load` puts the name of the file first**: `well.toml: fluid: BlackOil has no field
  ...`. A text that is not valid TOML or JSON is refused with the line of what is wrong,
  and so is a JSON text with a key written twice, or with `NaN` or `Infinity`, and a
  text with a whole number of more digits than Python converts (4300, unless it is told
  otherwise).
- **A warning of a class reaches the caller**: a temperature of 70, which looks like °C
  where K is meant, gives the `UnitsWarning` that it gives in Python code.

## Writing a case

Every part has `to_dict()`, and the case too. What it gives is plain data, ready for
`json.dumps`, and reading it again gives an equal case:

```python
import json

from rodlift.case import Case

data = case.to_dict()
list(data)                                 # ["format_version", "fluid", "well", "inflow", "rod_pump"]
data["rod_pump"]["rods"]["sections"][1]    # {"length": 900.0, "diameter": 0.019049999999999997}
data["well"]["pipe"]["sections"][0]["inclination"]   # rad, upward (about 1.5708)

again = Case.from_dict(json.loads(json.dumps(data)))
again == case                              # True
```

- **Every field is written, in the unit of rodlift**: those that were left to their
  defaults too. What was written does not depend on the defaults of the release that
  reads it.
- **`type` is written where one of several classes can stand**, and it is the class:
  the inflow above is written as a `CompositeIPR` with its productivity index.
- **A case is written as JSON.** The standard library of Python reads TOML and does not
  write it, and rodlift has no dependency for that.
- **What has no description as data is not written.** `to_dict()` raises `TypeError` for
  a part that holds an object of a class of your own, such as a polished-rod motion or
  an inflow relationship, or a correlation that is given as a function and not by its
  name; and `ValueError` for a number that is NaN or infinite, or for a whole number
  that 64 bits do not hold.

## Every input object

A case is made of the input objects of rodlift, and each of them reads and writes itself
in the same way, with `from_dict` and `to_dict`:

```python
from rodlift.rodpump import PumpingUnit, RodString

unit = PumpingUnit.from_dict(
    {
        "geometry": "class_i",
        "a": "111 in", "c": "96.05 in", "p": "114 in",
        "r": "37 in", "k": "151.34 in", "i": "96 in",
        "strokes_per_minute": 8.0,
    }
)
unit == case.rod_pump.motion     # True

simulated = op.pump.to_dict()    # a result as data
RodString.from_dict(simulated["rods"]) == case.rod_pump.rods   # True
```

A result holds its inputs as they write themselves, so that the rod string and the
motion of a rod-pump result can be read again.

Some of the objects are not parts of a case, and are read and written on their own: a
measured card ([`SurfaceCard`][rodlift.case.SurfaceCard]), the counterbalances, the
rates of a traverse ([`Rates`][rodlift.traverse.Rates]) and a temperature profile.

## The schema

`schema()` gives the rules of a case as a [JSON Schema](https://json-schema.org/), for a
program that is not rodlift: an editor, which then completes the names and marks a key
that no class has; a check of a file before it is sent; a program that fills a case in.

```python
from rodlift.case import schema

rules = schema()
rules["$defs"]["RodSection"]["required"]    # ["length", "diameter"]
rules["$defs"]["length_unit"]["enum"]       # ["m", "mm", "cm", "ft", "in"]
_ = Path("case.schema.json").write_text(json.dumps(rules, indent=2), encoding="utf-8")
```

- **It says the form and not the ranges**: the keys of each class and which of them are
  required, the type of each value, the units of each kind of quantity, the names that
  `type` takes. A negative diameter is valid by the schema, and the class refuses it.
  Whatever rodlift reads is valid by the schema.
- **Each class has a definition**, under `$defs`, with the first sentences of its
  documentation, and so has each class method and each kind of quantity.
- **A case may name its schema** under the key `$schema`, where some editors look for
  it. rodlift checks that the key holds text, and reads no more of it.

## The version of the format

A case states the version of its format, `format_version = 1`. A release of rodlift
reads the versions that it knows and refuses another one by its number, as above. A
field, a unit, a class or a class method that a later release adds does not change the
version: a case that was valid stays valid.

## What a case does not hold

- **The arguments of a calculation that are not fields of a class.** The viscosity of
  the rod-fluid damping, and the fit and the length of the plunger for its slippage, are
  arguments of `rod_pump_operating_point` and of `simulate`, as in the example above.
- **A measured card and a counterbalance.** They are read and written on their own.
- **Results.** A result has `to_dict()`, and is not read again.
- **An object of a class of your own**, which has no description as data.
