# rodlift from the command line

`pip install rodlift` installs a program beside the library: `rodlift`. A well goes in as
a file, and a result comes out as a short table to read or as JSON to pass on, with no
Python to write around it. The program is for an engineer at a terminal, for a script in
another language, for a scheduled job, and for an AI agent that has a shell. An assistant
that has none is given calculations as tools by
[the server of rodlift](mcp.md).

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
    "rodlift": "1.0.0",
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
| `inputs` | What the command was asked, in the units of the result |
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

## The methods and their sources

Many calculations of rodlift take a published method by its name. `rodlift methods`
lists the kinds of method, `rodlift methods KIND` the methods of one kind with their
sources, and `rodlift methods KIND METHOD` one method:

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
  BrillMukherjee1999  Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in Wells*. SPE Monograph 17, Society of Petroleum Engineers, Richardson, TX.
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
  table and the JSON of every command below 15,000 characters, but for the schema of a
  case, which is written only where it is asked for.
- **Help that is enough.** `rodlift --help` lists the commands, and the `--help` of each
  command has its arguments and one example, which the tests run.
- **No abbreviations.** An option is written whole: `--temp` is refused, so that a
  script does not break when an option is added.
- **Stable.** The commands, their arguments, the keys of the JSON and the exit statuses
  are part of the public API, and change as it does
  ([Stability of the API](scope.md#stability-of-the-api)). The words of a table and of
  `--help` are for a person, and may change in any release: a program reads the JSON.
