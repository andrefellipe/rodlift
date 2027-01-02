---
description: >-
  The command rodlift: the fluid, the operating point, the rod pump and the curves of a
  well, from a case file to a table or to JSON, without Python.
---

# rodlift from the command line

`pip install rodlift` installs a program beside the library: `rodlift`. A well goes in as
a file, and a result comes out as a short table to read or as JSON to pass on, with no
Python to write around it. The program is for an engineer at a terminal, for a script in
another language, for a scheduled job, and for an AI agent that has a shell, which
[a skill](skill.md) teaches to use it. An assistant that has none is given calculations as
tools by [the server of rodlift](mcp.md).

```bash
pip install rodlift
rodlift --help
```

`python -m rodlift` runs the same program with the Python that has rodlift installed,
and `rodlift --version` writes the version. Every command has `--help`, which ends with
an example, and the [reference of the program](api/cli.md) lists the commands with their
arguments.

## The well as a file

A command reads its well from a *case*: a file of TOML or of JSON with the fluid, the
well, the inflow and the rod pump. This is the well of
[Getting started](getting-started.md) as it is years later, with its rod pump, in the
file of [A well as data](case.md), which describes the format:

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

`rodlift case check` reads the file as every command reads it, and says which parts the
case has:

```console
$ rodlift case check well.toml
valid: the case has fluid, well, inflow and rod_pump
```

A file that is not a case is refused in one line, which begins with the place of what is
wrong. In this file a name is misspelled:

```toml title="typo.toml"
format_version = 1

[fluid]
api = 30.0
gas_sg = 0.7
gor = 60.0
watercut = "40 %"
```

```console
$ rodlift case check typo.toml
rodlift case check: error: typo.toml: fluid: BlackOil has no field 'watercut': did you mean 'water_cut'? it has api, gas_sg, gor, water_cut, water_sg, y_n2, y_co2, y_h2s, separator, correlations, pour_point, viscosity_reference, viscosity_reference_kinematic and pvt_table
$ echo $?
2
```

## The fluid at one state

`rodlift fluid` gives the properties of the fluid of a case at one pressure and
temperature. A quantity of an option carries its unit, one of the
[units that rodlift reads by name](units.md#a-value-with-the-name-of-its-unit):

```console
$ rodlift fluid well.toml --pressure "15 MPa" --temperature "70 degC"
inputs
  pressure                      1.5e+07 Pa
  temperature                   343.15 K
result
  bubble_point                  1.22334e+07 Pa
  rs                            60 m3/m3
  bo                            1.18327
  oil_compressibility           1.68085e-09 1/Pa
  dead_oil_viscosity            0.00447885 Pa.s
  oil_viscosity                 0.00133356 Pa.s
  oil_density                   783.137 kg/m3
  rw                            0 m3/m3
  bw                            1.01412
  water_viscosity               0.000521364 Pa.s
  water_density                 1054.06 kg/m3
  free_gas_sg                   0.7
  dissolved_gas_sg              0.7
  z                             0.817069
  bg                            0.00656013
  gas_viscosity                 1.75517e-05 Pa.s
  gas_density                   130.485 kg/m3
methods
  solution_gor                  standing
  oil_fvf                       standing
  oil_compressibility           vazquez_beggs
  dead_oil_viscosity            beggs_robinson
  live_oil_viscosity            beggs_robinson
  undersaturated_oil_viscosity  vazquez_beggs
```

The oil of the file is the oil of *Getting started*, and these are the numbers of its
first step: a bubble point of 12.2 MPa and, at 15 MPa and 70 °C, an oil volume factor of
1.18 and an oil viscosity of 1.33 mPa·s. The names are the fields of
[`FluidProperties`][rodlift.pvt.FluidProperties], where the reference says what each one
is. Under `methods` are the correlations of the fluid of the case. A number that has no
value at the state is written `-`: the compressibility of an oil below its bubble point
is one.

<!-- numbers:
12.2 MPa = shown("bubble_point") / 1e6
1.18 = shown("bo")
1.33 mPa·s = shown("oil_viscosity") * 1e3
-->

- **A pressure is absolute**, as everywhere in rodlift. A gauge pressure is written with
  a gauge unit, as in `--pressure "2000 psig"`.
- **A value that begins with a minus sign** is written with a space before its unit,
  `--temperature "-5 degC"`, or after an equals sign, `--temperature=-5degC`.
- **A number alone is refused.** The program does not guess the unit of `--pressure 150`.

## The units of the result

A result is written in SI units, which are those of the library. `--units field` writes
it in oilfield units, and `kind=unit` gives the unit of one kind of quantity, with commas
between the items:

```console
$ rodlift fluid well.toml --pressure "15 MPa" --temperature "70 degC" --units field,viscosity=cP
inputs
  pressure                      2175.57 psi
  temperature                   158 degF
result
  bubble_point                  1774.3 psi
  rs                            336.875 scf/STB
  bo                            1.18327
  oil_compressibility           1.15891e-05 1/psi
  dead_oil_viscosity            4.47885 cP
...
```

The kinds of quantity, and the units of each, are those of the table of
[Units](units.md#a-value-with-the-name-of-its-unit).
`--units pressure=MPa,temperature=degC` changes those two kinds and keeps SI for the
others.

## JSON for another program

With `--json` a command writes one JSON object, on one line of the standard output. Here
`python -m json.tool` writes it on several lines:

```console
$ rodlift convert "2500 psi" --to MPa --json | python -m json.tool
{
    "rodlift": "1.1.0",
    "format_version": 1,
    "command": "convert",
    "status": "ok",
    "inputs": {
        "value": {
            "value": 2500.0,
            "unit": "psi"
        },
        "kind": "pressure"
    },
    "methods": {},
    "result": {
        "value": 17.236893232920902,
        "unit": "MPa"
    },
    "warnings": []
}
```

Every command writes the same keys:

| Key | What it holds |
|---|---|
| `rodlift` | The version of rodlift that computed the result |
| `format_version` | The version of the format of the data, which is that of a [case](case.md#the-version-of-the-format) |
| `command` | The command |
| `status` | `"ok"`, or the reason why the calculation gives no result, or a part of one. With another status than `"ok"`, a key `message` comes after it and says the reason in words |
| `inputs` | What the command was asked, in the units of the result. A quantity that was given in that same unit has the number that was given |
| `methods` | The methods that the calculation used, by their names |
| `result` | The result. A quantity is its `value` and its `unit`; a number without a unit, such as a volume factor, is the number alone; a number without a value is `null` |
| `warnings` | What the library said about the result: the `category` and the `message` of each warning |

- **The output is strict JSON.** It has no `NaN` and no `Infinity`, which many parsers
  refuse, and no character outside ASCII.
- **Every digit.** The numbers of the JSON are those that the library computed. The
  table rounds them to six significant figures.
- **The units of the JSON** are those of the table: `--units` changes both.

## Warnings and the exit status

What the library says about a result, such as a temperature outside the data of a
correlation, is part of the result. With the table, each warning is one line of the
standard error, after the table:

```console
$ rodlift fluid well.toml --pressure "15 MPa" --temperature "10 degC"
inputs
  pressure                      1.5e+07 Pa
  temperature                   283.15 K
...
warning: CorrelationRangeWarning: Beggs-Robinson dead-oil viscosity evaluated outside 70 to 295 °F (294.3 to 419.3 K), the temperatures of its data; below them it rises steeply (thousands of Pa·s for a heavy oil at 10 °C)
```

With `--json` the warnings are in the list `warnings` of the object, and nothing goes to
the standard error.

The exit status says what happened:

| Status | Meaning |
|---|---|
| 0 | The result is written, and its status is `"ok"`. |
| 1 | The calculation ran, and the status of its result is another one. The result is still written. |
| 2 | The input was refused: the command line, a file that it names (a case that cannot be read, an output that cannot be written), or a value that the library does not take. One line of the standard error says why, after the usage of the command where the command line is what was refused. |
| 3 | The standard output could not be written to, or rodlift has a defect. One line of the standard error says which, and that of a defect asks for a report. |

A status of 1 comes with the result that there is. At 20 °C below zero the correlation of
the dead-oil viscosity has no value, and so the fluid has no properties:

```console
$ rodlift fluid well.toml --pressure "15 MPa" --temperature "-20 degC"
status: out_of_correlation_domain: Beggs-Robinson dead-oil viscosity has no finite value at 253.15 K: it is written in the temperature in °F, which must be above 0 °F (255.37 K), and is meant for the temperatures of its data, far above that
inputs
  pressure                      1.5e+07 Pa
  temperature                   253.15 K
methods
  solution_gor                  standing
  oil_fvf                       standing
  oil_compressibility           vazquez_beggs
  dead_oil_viscosity            beggs_robinson
  live_oil_viscosity            beggs_robinson
  undersaturated_oil_viscosity  vazquez_beggs
$ echo $?
1
```

An error is one line, without a traceback. `--traceback` writes the traceback before the
line, for the report of a defect.

## A flowing well

Four commands compute the flow of the well of a case: `rodlift inflow` gives what the
reservoir delivers, `rodlift traverse` the pressure along the tubing, `rodlift
temperature` the temperatures along it, and `rodlift nodal` the rate at which the well
flows. The well of `well.toml` has a rod pump for a reason, which `rodlift nodal` gives:

```console
$ rodlift nodal well.toml --units pressure=MPa,liquid_rate=m3/d
status: no_flow: the well does not flow
result
  relationship                  CompositeIPR
  rate                          0 m3/d
  pressure                      9 MPa
...
$ echo $?
1
```

A well that does not flow is a result, and not an error of the program: the result is
written with its status, and the exit status is 1.

Years before, the same well flowed. This file has it as the first steps of
*Getting started* have it, with 10 % of water and a reservoir at 15 MPa:

```toml title="flowing.toml"
format_version = 1

[fluid]
api = 30.0
gas_sg = 0.7
gor = 60.0
water_cut = "10 %"

[well]
bottomhole_temperature = "70 degC"
surface_temperature = "25 degC"
wellhead_pressure = "0.5 MPa"
pipe = { type = "Pipe.vertical_well", depth = 1500.0, diameter = "2.441 in" }

[inflow]
type = "CompositeIPR.from_test"
reservoir_pressure = "15 MPa"
rate = "58 m3/d"
pressure = "9 MPa"
bubble_point = "12.233 MPa"
water_cut = "10 %"
```

`rodlift inflow` gives the rate that the reservoir delivers at a flowing bottomhole
pressure, or with `--rate` the pressure at which it delivers a rate. `rodlift nodal`
gives the operating point: the rate at which the pressure of the inflow curve is the
pressure that the tubing needs.

```console
$ rodlift inflow flowing.toml --pressure "12 MPa" --units pressure=MPa,liquid_rate=m3/d
inputs
  pressure             12 MPa
result
  relationship         CompositeIPR
  reservoir_pressure   15 MPa
  max_rate             98.8514 m3/d
  pressure             12 MPa
  rate                 30.7785 m3/d
methods
  inflow_relationship  CompositeIPR
$ rodlift nodal flowing.toml --units pressure=MPa,liquid_rate=m3/d
result
  relationship                  CompositeIPR
  rate                          53.9992 m3/d
  pressure                      9.48843 MPa
...
methods
  inflow_relationship           CompositeIPR
  pressure_gradient             aziz_govier_fogarasi
...
```

These are the numbers of *Getting started*: 30.8 m³/d at 12 MPa of a maximum of 99, and
a well that flows at 54.0 m³/d with 9.5 MPa at its bottom.

<!-- numbers:
30.8 m³/d = shown("rate", of="rodlift inflow")
99 = shown("max_rate")
54.0 m³/d = shown("rate", of="rodlift nodal")
9.5 MPa = shown("pressure", of="rodlift nodal")
6.1 MPa = shown("end_pressure", of="--method hagedorn_brown_modified")
8.1 = shown("end_pressure", of="--profile-csv")
-->

`rodlift traverse` marches along the pipe of the case from the end that `--start` names,
where the pressure is that of `--pressure`, and gives the pressure at the other end. Here
it goes from the wellhead down, at the rate of the operating point, with another
correlation of the pressure gradient than that of a traverse without `--method`:

```console
$ rodlift traverse flowing.toml --liquid-rate "54 m3/d" --pressure "0.5 MPa" --start outlet --method hagedorn_brown_modified --units pressure=MPa
inputs
  liquid_rate                   0.000625 m3/s
  pressure                      0.5 MPa
  start                         outlet
result
  end                           inlet
  end_pressure                  6.09429 MPa
  pressure_error                2177.58 Pa
...
methods
  pressure_gradient             hagedorn_brown_modified
...
```

- **The inlet and the outlet** are the ends of the pipe in the direction of flow: the
  bottom of a well and its wellhead. The pressure of a traverse is that of `--pressure`,
  and the wellhead pressure of the case is not used.
- **One method in a run.** An option that names a method has the default of the function
  that the command calls: `beggs_brill` for a traverse, which also serves pipelines, and
  `aziz_govier_fogarasi` for the tubing of `rodlift nodal`. A command does not loop over
  the methods, and a second method is a second run: this one ends at 6.1 MPa, where the
  default ends at 8.1.
- **`pressure_error`** is the estimate of the error that the steps of the march leave
  in the pressure, and not the error of the correlation.
- **A march that stops before the other end** has a status that says why, such as
  `below_atmospheric`. Its `end_pressure` has no value, and `last_pressure` and
  `last_distance` say where it stopped.
  [Results that did not succeed](scope.md#results-that-did-not-succeed) lists the
  statuses of every calculation.

## A rod-pumped well

Five commands compute the rod pump of a case: `rodlift pump` gives the rate at which the
pump and the reservoir agree, `rodlift simulate` the pumping cycle at an intake pressure
that is given, `rodlift checks` whether the rods and the pumping unit carry that cycle,
`rodlift diagnose` the pump card of a measured surface card, and `rodlift unit` the
motion of the pumping unit. `rodlift pump` finds the intake pressure at which the
delivery of the pump, less the slippage past its plunger, is what the reservoir
delivers:

```console
$ rodlift pump well.toml --damping-viscosity "5 mPa.s" --plunger-clearance "0.004 in" --plunger-length "48 in" --card-csv cards.csv --units pressure=MPa,liquid_rate=m3/d,force=kN
inputs
  damping_viscosity                 0.005 Pa.s
  plunger_clearance                 0.0001016 m
  plunger_length                    1.2192 m
  card_csv                          cards.csv
result
  relationship                      CompositeIPR
  rate                              21.4085 m3/d
  intake_pressure                   4.63756 MPa
...
  pump
    status                          ok
    peak_polished_rod_load          53.8361 kN
    minimum_polished_rod_load       28.6817 kN
    stroke_length                   2.24399 m
    strokes_per_minute              8 1/min
    pump_stroke                     2.11751 m
...
    discharge_pressure              11.7738 MPa
...
methods
  inflow_relationship               CompositeIPR
  pressure_gradient                 aziz_govier_fogarasi
  plunger_slippage                  patterson_2007
...
the cards are written to cards.csv
```

These are the numbers of *Getting started*: 21.4 m³/d at an intake pressure of 4.6 MPa,
polished-rod loads of 54 and 29 kN, and a plunger that travels 2.12 m of the 2.24 m of
the polished rod. The simulation at that point is the block `pump`, with a status of its
own. The file has the surface card and the pump card, at every point of the cycle:

<!-- numbers:
21.4 m³/d = shown("rate")
4.6 MPa = shown("intake_pressure")
54 = shown("peak_polished_rod_load")
29 kN = shown("minimum_polished_rod_load")
2.12 m = shown("pump_stroke")
2.24 m = shown("stroke_length")
-->

```console
$ head -n 1 cards.csv
surface_position (m),surface_load (kN),pump_position (m),pump_load (kN)
```

`rodlift checks` simulates the cycle at an intake pressure that is given, here that of
the operating point, and checks it: the stresses of the rods on the modified Goodman
diagram, the gearbox torque with the counterweights that make its two peaks equal, and
the unit against the ratings of its API designation. The service factor 0.9 is that of
Grade D rods in salt water:

```console
$ rodlift checks well.toml --intake-pressure "4.63756 MPa" --damping-viscosity "5 mPa.s" --unit-rating C-228D-213-86 --service-factor 0.9 --units force=kN,torque=kN.m,stress=MPa
inputs
  intake_pressure               4.63756e+06 Pa
  damping_viscosity             0.005 Pa.s
  service_factor                0.9
result
...
  rod_string
...
    loading_percent             64.4262, 56.1421
...
    in_compression              False, False
    ok                          True
  torque
    counterbalance              optimum
    max_moment                  51.1175 kN.m
    peak                        18.0789 kN.m
...
  pumping_unit
...
    torque_loading_percent      70.1805
    structure_loading_percent   56.8208
    stroke_loading_percent      102.728
...
    speed_loading_percent       43.8541
    ok                          True
...
```

The gearbox is at 70 % of its rating, the structure at 57 %, the stroke at 103 % of the
nominal 86 in, the speed at 44 % of the critical one, and the two sections of rods at 64
and 56 % of their allowable stress: the numbers of *Getting started* again. A list, as
that of `loading_percent`, has one number for each section of the rods, from the top.

<!-- numbers:
70 % of its rating = shown("torque_loading_percent") / 100
57 % = shown("structure_loading_percent") / 100
103 % = shown("stroke_loading_percent") / 100
44 % = shown("speed_loading_percent") / 100
64 = shown("loading_percent")
56 % = shown("loading_percent", 2) / 100
3 % longer = shown("stroke_loading_percent") / 100 - 1
-->

`rodlift diagnose` takes the surface card that a dynamometer measured, from a CSV file,
with the pumping speed and the pressure in the tubing at the pump when it was measured.
The file of the cards of `rodlift pump` is a card: here the simulated card stands for a
measured one, as in *Getting started*, and the plunger of the pump card that comes back
travels the stroke of the simulation, the tubing of this well being anchored:

```console
$ rodlift diagnose well.toml cards.csv --strokes-per-minute "8 spm" --discharge-pressure "11.7738 MPa" --wellhead-pressure "0.5 MPa" --units force=kN
inputs
  discharge_pressure   1.17738e+07 Pa
  wellhead_pressure    500000 Pa
result
  plunger_travel       2.11731 m
  peak_pump_load       7.77523 kN
  minimum_pump_load    -3.47738 kN
  damping_coefficient  0.268772 1/s
  polished_rod_power   2984.18 W
  pump_power           2521.2 W
  points               1500
methods
  pump_card            finite_difference
```

With `--json` the travel is under `pump_stroke` as well, its name up to rodlift 1.1, for
a program that reads that key: rodlift 2.0 writes `plunger_travel` alone. The table
leaves the old name out.

`rodlift unit` gives the stroke and the motion of the pumping unit of the case, from its
dimensions. The stroke is 3 % longer than the nominal 86 in of the designation, as
`stroke_loading_percent` said:

```console
$ rodlift unit well.toml --units length=in,angle=deg
result
  stroke_length       88.3462 in
  period              7.5 s
  upstroke_angle      184.322 deg
  bottom_crank_angle  2.32436 deg
  top_crank_angle     186.646 deg
```

A pump that does not agree with the reservoir is a result with its status. Here the
intake pressure may not fall below 6 MPa, where the pump could lift more than the
reservoir delivers:

```console
$ rodlift pump well.toml --damping-viscosity "5 mPa.s" --minimum-intake-pressure "6 MPa" --units pressure=MPa,liquid_rate=m3/d,force=kN
status: pumped_off: the pump could lift more than the reservoir supplies at the lowest intake pressure allowed
inputs
  damping_viscosity                 0.005 Pa.s
  minimum_intake_pressure           6 MPa
result
  relationship                      CompositeIPR
  rate                              15.712 m3/d
  intake_pressure                   6 MPa
  bottomhole_pressure               6 MPa
  slippage                          0 m3/d
  last_intake_pressure              6 MPa
  fillage                           0.616211
  liquid_fraction                   0.455986
  pump
    status                          ok
    peak_polished_rod_load          49.2852 kN
    minimum_polished_rod_load       31.3774 kN
    stroke_length                   2.24399 m
    strokes_per_minute              8 1/min
    pump_stroke                     2.19179 m
    effective_pump_stroke           2.06376 m
    pump_displacement               39.1818 m3/d
    liquid_rate                     15.7201 m3/d
    discharge_pressure              9.68529 MPa
...
$ echo $?
1
```

The well produces the 15.7 m³/d that the reservoir supplies at 6 MPa, and the pump
fills partly: 62 % of what it takes in is the fluid of the well and the rest is gas at
that pressure. `pump` is the simulation of the pump filled so.

<!-- numbers:
15.7 m³/d = shown("rate")
62 % = shown("fillage")
-->

- **The damping of the rods** by the fluid around them comes from the viscosity of
  `--damping-viscosity`, which the case does not hold: `rodlift pump`,
  `rodlift simulate` and `rodlift checks` need it. `rodlift diagnose` takes a damping
  factor or a damping coefficient in its place.
- **The slippage past the plunger** is computed where `--plunger-clearance` and
  `--plunger-length` are given, and left out where they are not.
- **`rodlift simulate`** takes the intake pressure as `rodlift checks` does, and gives
  the cycle that `rodlift pump` gives in its block `pump`.
- **A pump that fills partly** is `--fillage` of `rodlift simulate` and of
  `rodlift checks`: the part of the volume that the pump takes in that is the fluid of
  the well, as `0.6` or `"60 %"`, the rest being gas at the intake pressure. For the
  cycle of a pumped-off well, give them the intake pressure and the fillage that
  `rodlift pump` found.
- **The counterbalance** of `rodlift checks` is, without an option, that of crank
  counterweights whose moment makes the two peaks of the torque equal.
  `--counterbalance-moment` gives the moment of the counterweights, and
  `--counterbalance-phase` their phase, with the moment or alone for the counterweights
  of the two equal peaks. An air-balanced unit is balanced by its cylinder, which the
  four options `--air-` give; without them, its torque is not computed.
- **The ratings of a unit** come from its API Spec 11E designation, as
  `C-228D-213-86`: a gearbox of 228,000 in·lbf, a structure of 21,300 lbf and a stroke
  of 86 in. Without `--unit-rating` the unit is not checked against ratings.
- **A measured card** is a CSV file whose first line names the columns `position` and
  `load`, each with its unit, as `position (m),load (N)`, and whose other lines are the
  points of one cycle, equally spaced in time: from 8 to 25,000 of them. A file of the
  cards of `rodlift pump` or of `rodlift simulate` is one too, by its columns
  `surface_position` and `surface_load`. Other columns are not read, nor lines without
  a value. The fields are separated by commas, the decimal mark is a point, and the text
  is UTF-8. The card is a file, and not `-`: the standard input can have the case.
- **The pressures of a diagnosis** are those of the options. The discharge pressure is
  the pressure in the tubing at the pump, which an operating point gives as
  `discharge_pressure` of its block `pump`. The wellhead pressure is one standard
  atmosphere without `--wellhead-pressure`, and not that of the case, of which
  `rodlift diagnose` reads the rods alone.

## Profiles and curves

The result of a command is short. A profile along the pipe, a curve, the cards of a pump,
its torque over the cycle or the cycle of its unit comes where an option asks for it: in
the result, or in a CSV file that the option names.

| Command | In the result | In a file |
|---|---|---|
| `rodlift traverse` | `--profile-points N`: N nodes of the march, or every node where it has fewer | `--profile-csv FILE`: every node of the march, or N of them with `--profile-points N` |
| `rodlift temperature` | `--profile-points N`: N points, equally spaced along the pipe | `--profile-csv FILE`, with `--profile-points N` |
| `rodlift inflow` | `--curve-points N`: N points of the curve, at pressures equally spaced from the reservoir pressure down to zero | `--curve-csv FILE`, with `--curve-points N` |
| `rodlift nodal` | `--curves`: the inflow curve and the outflow curve, at the forty rates that the search scans | `--curves-csv FILE` |
| `rodlift pump` | `--card-points N`: N points of the cycle of the pump at the operating point, or every point where it has fewer, with its surface card and its pump card | `--card-csv FILE`: every point of the cycle, or N of them with `--card-points N` |
| `rodlift simulate` | `--card-points N`: N points of the cycle, or every point where it has fewer, with the surface card and the pump card | `--card-csv FILE`: every point of the cycle, or N of them |
| `rodlift checks` | `--torque-points N`: N points of the gearbox torque over the cycle, or every point where the cycle has fewer, with its two parts | `--torque-csv FILE`: every point of the cycle, or N of them |
| `rodlift diagnose` | `--card-points N`: N points of the pump card, or every point where it has fewer | `--card-csv FILE`: every point of the card, or N of them |
| `rodlift unit` | `--cycle-points N`: the motion at N crank angles, equally spaced over a turn | `--cycle-csv FILE`, with `--cycle-points N` |

In the result, a profile is a table of columns under its name. This one is of the
temperatures along the well, with the model of Shiu and Beggs in the place of the
straight line between the two temperatures of the case:

```console
$ rodlift temperature flowing.toml --liquid-rate "54 m3/d" --temperature-model shiu_beggs --profile-points 4 --units temperature=degC
inputs
  liquid_rate          0.000625 m3/s
result
  relaxation_distance  265.847 m
  outlet_temperature   32.9471 degC
methods
  temperature_profile  shiu_beggs
profile
  distance (m)  surrounding_temperature (degC)  temperature (degC)
  0             70                              70
  500           55                              61.7594
  1000          40                              47.79
  1500          25                              32.9471
```

The fluid reaches the wellhead 8 °C warmer than the ground around it. With a file, the
result has no profile, and it names the file among its inputs:

<!-- numbers:
8 °C warmer = shown("outlet_temperature") - 25
-->

```console
$ rodlift traverse flowing.toml --liquid-rate "54 m3/d" --pressure "0.5 MPa" --start outlet --profile-csv profile.csv --units pressure=MPa
inputs
  liquid_rate                   0.000625 m3/s
  pressure                      0.5 MPa
  start                         outlet
  profile_csv                   profile.csv
result
  end                           inlet
  end_pressure                  8.10574 MPa
...
the profile is written to profile.csv
$ head -n 3 profile.csv
distance (m),elevation (m),pressure (MPa),temperature (K),holdup,regime
0.0,0.0,8.105740185095604,343.15,0.820470474590664,slug
18.08168381830569,18.08168381830569,7.9833196383044704,342.6075494854508,0.8145355583303676,slug
```

- **The first line** names each column, with its unit where it has one. The units are
  those of the result, which `--units` changes.
- **One line for each point**, in the order of the result: from the inlet of a pipe to
  its outlet, and over a cycle in the order of its points. A number has every digit, as
  in the JSON. The fields are separated by
  commas and the decimal mark is a point, on every computer. A number without a value
  is an empty field.
- **The file is replaced** if it exists. It is written after the calculation, also for
  a result whose status is not `"ok"`, with the points that there are. A command that is
  refused writes no file, and so does a result without the part, as that of a pump whose
  fluid is outside the range of a correlation: a file of that name is left as it was.
- **The name of a file**, and not `-`, since the standard output has the result. Nor
  the file of the case, which it would replace, nor the card of `rodlift diagnose`.
- **The curves of `rodlift nodal`** are those of the figure of the third step of
  *Getting started*: for each rate, the pressure of the inflow curve and the pressure
  that the tubing needs.

## The methods and their sources

Many calculations of rodlift take a published method by its name. `rodlift methods`
lists the kinds of method, `rodlift methods KIND` the methods of one kind with their
sources, and `rodlift methods KIND METHOD` one method. The inflow relationships are a kind
too, `inflow_relationship`: their names are those that a case writes in the `type` of its
part `inflow`.

```console
$ rodlift methods solution_gor
solution_gor: solution gas-oil ratio and bubble-point pressure of an oil
  chosen in rodlift.pvt.Correlations(solution_gor="standing"), in a case fluid.correlations.solution_gor
  chosen in rodlift.pvt.oil.solution_gor(method="standing")
  chosen in rodlift.pvt.oil.bubble_point_pressure(method="standing")

method                sources
standing              Standing1947
lasater               Lasater1958
vazquez_beggs         VazquezBeggs1980
glaso                 Glaso1980
kartoatmodjo_schmidt  Kartoatmodjo1994

references
  Standing1947      Standing, M.B. (1947). "A pressure-volume-temperature correlation for mixtures of California oils and gases." *Drilling and Production Practice*, API, 275-287.
  Lasater1958       Lasater, J.A. (1958). "Bubble point pressure correlation." *Trans. AIME*, 213, 379-381.
  VazquezBeggs1980  Vazquez, M. and Beggs, H.D. (1980). "Correlations for fluid physical property prediction." *J. Pet. Technol.*, 32(6), 968-970.
  Glaso1980         Glasø, Ø. (1980). "Generalized pressure-volume-temperature correlations." *J. Pet. Technol.*, 32(5), 785-795. Bubble point, Rs and FVF constants as reproduced in [Paternina2017]_ and [DiazReina2012]_ (FVF: [Paternina2017]_ and [Ramli]_).
  Kartoatmodjo1994  Kartoatmodjo, T. and Schmidt, Z. (1994). "Large data bank improves crude physical property correlations." *Oil & Gas J.*, 92(27), 51-55. Rs/bubble-point constants as reproduced in [DiazReina2012]_ and [Ramli]_; the separator correction in [Paternina2017]_ and the FVF in [Ramli]_ (one reproduction each).
  Paternina2017     Paternina Vergara, A.P. and Sierra Pérez, J.D. (2017). Undergraduate thesis, Universidad Industrial de Santander, eqs. 29-30, 40-41, 46-47, 61.
  DiazReina2012     Díaz Reina, C.A. and Pedraza Velandia, J.J. (2012). *Análisis de sensibilidades para correlaciones PVT: aplicación a aceites negros*. Undergraduate thesis, Universidad Industrial de Santander, eqs. 3.27-3.28, 3.52-3.53, 3.59.
  Ramli             Ramli, N. *Development of Fluid Properties Correlation for Malaysian Crude*. Final-year project report, UTP (Malaysia), eqs. 2.17-2.20, 2.30-2.32.
```

- **`chosen in`** gives each place where a method of the kind is chosen, with the
  default of that place. For a case file it gives the key:
  `fluid.correlations.solution_gor` is the key `solution_gor` of the table
  `[fluid.correlations]`.
- **The sources** of a method are the publications that its documentation cites, and
  the references are written as the documentation writes them, with its marks: a title
  between asterisks, and another reference as `[Key]_`. A reference that another one
  cites is in the list too.
- **One line for each item.** A line is not wrapped, so that `grep` finds a method or a
  reference.

The methods of the pressure gradient also say what each one was developed for, and the
pipe inclinations in which it is used without a warning, from the horizontal and in the
direction of flow:

```console
$ rodlift methods pressure_gradient hagedorn_brown --units angle=deg
pressure_gradient: pressure gradient of gas and liquid flowing together in a pipe
  chosen in rodlift.traverse.pressure_traverse(method="beggs_brill")
  chosen in rodlift.flow.pressure_gradient(method="beggs_brill")
  chosen in rodlift.nodal.tubing_outflow(method="aziz_govier_fogarasi")
  chosen in rodlift.rodpump.discharge_pressure(method="aziz_govier_fogarasi")
  chosen in rodlift.rodpump.SimulationOptions(tubing_correlation="aziz_govier_fogarasi"), in a case options.tubing_correlation

method          developed for                  inclination   sources
hagedorn_brown  upward flow in vertical wells  45 to 90 deg  HagedornBrown1965, BrillMukherjee1999

references
  HagedornBrown1965   Hagedorn, A.R. and Brown, K.E. (1965). "Experimental study of pressure gradients occurring during continuous two-phase flow in small-diameter vertical conduits." *J. Pet. Technol.*, 17(4), 475-484.
  BrillMukherjee1999  Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in Wells*. SPE Monograph Vol. 17, Richardson, TX.
```

## Converting a quantity

`rodlift convert` writes a quantity in another unit of its kind, with the factors of
[`rodlift.units`](units.md):

```console
$ rodlift convert "2500 psi" --to MPa
17.23689323 MPa
$ rodlift convert "80 degC" --to degF
rodlift convert: error: 'degC' to 'degF' is converted in one way as a temperature and in another as a temperature_difference: name the kind
$ rodlift convert "80 degC" --to degF --kind temperature
176 degF
$ rodlift convert "80 degC" --to degF --kind temperature_difference
144 degF
```

A temperature and a difference of temperatures have the same units and are converted in
two ways, and so the command asks which of the two is meant. The table rounds the result
to ten significant figures.

## The schema of a case

`rodlift case schema` describes the [JSON Schema](case.md#the-schema) of a case in a few
lines, and writes the schema itself to the file that `--output` names:

```console
$ rodlift case schema --output case.schema.json
title           A well as data for rodlift
dialect         https://json-schema.org/draft/2020-12/schema
format_version  1
parts           fluid, well, inflow, rod_pump, options
definitions     81
the schema is written to case.schema.json
```

`rodlift case schema --json` writes the same object as the other commands, with the
schema as its `result`.

## From a script, a scheduled job or an agent

The case can come on the standard input, as JSON in UTF-8, where the command line has
`-` in the place of the file:

```json title="fluid.json"
{"format_version": 1, "fluid": {"api": 30.0, "gas_sg": 0.7, "gor": 60.0, "water_cut": 0.4}}
```

```console
$ rodlift case check - < fluid.json
valid: the case has fluid
```

A program in any language then needs no file: it writes the case, reads the object and
looks at the exit status. In Python:

```python
import json
import subprocess
import sys

case = {"format_version": 1, "fluid": {"api": 30.0, "gas_sg": 0.7, "gor": 60.0, "water_cut": 0.4}}
command = ["fluid", "-", "--pressure", "15 MPa", "--temperature", "70 degC", "--json"]
ran = subprocess.run(
    [sys.executable, "-m", "rodlift", *command],
    input=json.dumps(case), capture_output=True, text=True, check=False,
)
answer = json.loads(ran.stdout)
ran.returncode                                     # 0
answer["status"]                                   # "ok"
answer["result"]["bubble_point"]["value"] / 1e6    # MPa (about 12.2)
answer["result"]["bo"]                             # oil volume factor, m³/m³ (about 1.18)
```

Every command follows the same rules, so that a program can rely on them:

- **A calculation and nothing else.** A command reads its case and writes its result. It
  writes no file that an option does not name, asks nothing on the terminal and fetches
  nothing from a network.
- **The result on the standard output, and only the result.** A table, or with `--json`
  one object on one line. Warnings and errors go to the standard error, and a command
  that is refused writes nothing on the standard output.
- **Small.** A command writes what an engineer would quote of a result. A test holds the
  table and the JSON of every command below 15,000 characters. What is longer is written
  only where an option asks for it: the schema of a case, a profile, a curve.
- **Help that is enough.** `rodlift --help` lists the commands, and the `--help` of each
  command has its arguments and one example, which the tests run.
- **No abbreviations.** An option is written whole: `--temp` is refused, so that a
  script does not break when an option is added.
- **Stable.** The commands, their arguments, the keys of the JSON and the exit statuses
  are part of the public API, and change as it does
  ([Stability of the API](scope.md#stability-of-the-api)). The words of a table and of
  `--help` are for a person, and may change in any release: a program reads the JSON.

## The server for AI assistants

`rodlift mcp` is no calculation: it starts the [server for AI assistants](mcp.md), the
command `rodlift-mcp`, which speaks the Model Context Protocol on its standard input and
output. An assistant that has no shell is given the command, and calls the calculations
of rodlift as tools, which answer with the JSON of the commands of this page. The server
needs the SDK of the protocol, which `pip install "rodlift[mcp]"` installs; without it,
`rodlift mcp` says so and exits with the status 3.
