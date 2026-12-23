# rodlift from the command line

A command reads the well from a *case*, a file of TOML or of JSON. Write it once, check it,
and ask it every question. A part that a question does not need can be left out.

```toml title="well.toml"
format_version = 1

[fluid]
api = 30.0
gas_sg = 0.7
gor = "60 m3/m3"
water_cut = "40 %"

[well]
bottomhole_temperature = "70 degC"
surface_temperature = "25 degC"
wellhead_pressure = "0.5 MPa"     # absolute; a gauge pressure is "60 psig"
pipe = { type = "Pipe.vertical_well", depth = "1500 m", diameter = "2.441 in" }

[inflow]                          # fitted to one well test
type = "CompositeIPR.from_test"
reservoir_pressure = "9 MPa"
rate = "20 m3/d"
pressure = "5 MPa"
bubble_point = "12.233 MPa"
water_cut = "40 %"

[rod_pump.rods]
polished_rod_diameter = "1.25 in"
sections = [                      # top section first
    { length = "600 m", diameter = "0.875 in" },
    { length = "900 m", diameter = "0.75 in" },
]

[rod_pump.tubing]
inner_diameter = "2.441 in"
outer_diameter = "2.875 in"
anchored = true

[rod_pump.pump]
plunger_diameter = "1.75 in"
dead_space = "0.5 m"              # between the valves at the bottom of the stroke

[rod_pump.motion]                 # the API dimensions of the pumping unit
type = "PumpingUnit"
geometry = "class_i"
a = "111 in"
c = "96.05 in"
p = "114 in"
r = "37 in"
k = "151.34 in"
i = "96 in"
strokes_per_minute = "8 spm"
```

Write a unit with every quantity: a number alone is in SI. `rodlift case schema` writes the
JSON Schema of the format, with every field.

## Does the well flow?

```console
$ rodlift case check well.toml
valid: the case has fluid, well, inflow and rod_pump
$ rodlift nodal well.toml --units field
status: no_flow: the well does not flow
result
  relationship                  CompositeIPR
  rate                          0 bbl/d
...
$ echo $?
1
```

## What does it make with the pump?

The damping of the rods by the fluid is an input of every simulation, and not of the case:

```console
$ rodlift pump well.toml --damping-viscosity "5 cP" --units field
inputs
  damping_viscosity                 5 cP
result
  relationship                      CompositeIPR
  rate                              135.272 bbl/d
  intake_pressure                   668.841 psi
...
    status                          ok
    peak_polished_rod_load          12099.8 lbf
...
```

The slippage past the plunger is left out unless `--plunger-clearance` and
`--plunger-length` are given: say so in the answer.

## Can the unit and the rods carry it?

`rodlift checks` takes the intake pressure that `rodlift pump` found, and the designation of
the unit:

```console
$ rodlift checks well.toml --intake-pressure "668.8 psi" --damping-viscosity "5 cP" --unit-rating C-228D-213-86 --units field
...
    loading_percent             57.9538, 50.6082
...
    torque_loading_percent      69.9505
    structure_loading_percent   56.8066
...
```

## One pressure traverse, with a method by its name

```console
$ rodlift traverse well.toml --liquid-rate "130 bbl/d" --pressure "60 psig" --start outlet --method hagedorn_brown_modified --units field
inputs
  liquid_rate                   130 bbl/d
  pressure                      74.6959 psi
...
  end_pressure                  1377.31 psi
...
```

`--start outlet` marches from the wellhead down, and `--start inlet` from the bottom up. The
answer repeats the input as absolute pressure.

## Where does a method come from?

```console
$ rodlift methods inflow_relationship VogelIPR
...
references
...
```

## How a command answers

The exit status is 0 for a result that is `ok`, 1 for a result with another status, 2 for an
input that is refused, and 3 where the result could not be written or rodlift has a defect.
An exit status of 1 is not a failure of the command: the result says what happens in the well.

- `--json` writes one object: `status`, `methods`, `result` and `warnings` are its keys. The
  values are in SI unless `--units` says another: `--units field`, or
  `--units field,pressure=bar`.
- Warnings go to the standard error in the table, and into `warnings` in the JSON. Read them
  in both.
- `--card-csv FILE` and `--profile-csv FILE` write the curves to a file, to plot them.
