# rodlift from an AI assistant

An AI assistant can call the calculations of rodlift as *tools*. `rodlift-mcp` is a server
of the [Model Context Protocol](https://modelcontextprotocol.io) (MCP), a protocol
through which a chat application or a coding agent is given tools: the assistant starts
the server, reads the list of its tools, and its model calls one when a question needs
it. The model fills in the arguments from the conversation, rodlift computes, and the
answer comes back with the method that was used, its status and its warnings.

The model then does no arithmetic. It does not write a correlation from memory, and it
does not convert a unit: a quantity goes in with the unit that the user gave.

```bash
pip install "rodlift[mcp]"
rodlift-mcp --version
```

The extra `mcp` adds the SDK of the protocol, which the server needs. The library alone
still needs NumPy and nothing else. An assistant that has a shell can also run the
[command-line program](cli.md), which gives the same answers; the server is for the
assistants that have none.

## Starting the server

The server speaks on its standard input and output, and so it is the assistant that
starts it, as a process on the machine where the assistant runs. You give the assistant
the command. Many of them take it as JSON, in the form that Claude Desktop reads from its
`claude_desktop_config.json`:

```json title="claude_desktop_config.json"
{
  "mcpServers": {
    "rodlift": {
      "command": "rodlift-mcp"
    }
  }
}
```

Others take it on a command line, as Claude Code does:

```bash
claude mcp add rodlift -- rodlift-mcp
```

- **Where the assistant does not find the command**, give its whole path, which
  `which rodlift-mcp` writes (`where rodlift-mcp` on Windows). An application that is
  not started from a terminal often does not search the folders that the terminal
  searches.
- **Without installing anything first**, [uv](https://docs.astral.sh/uv/) runs the
  server from a temporary environment: the command is `uvx`, with the arguments
  `--from`, `rodlift[mcp]` and `rodlift-mcp`.
- **`python -m rodlift.mcp`** runs the same server with the Python that has rodlift
  installed.

Started at a terminal, the command waits for the messages of an assistant and says so.
Ctrl-C stops it.

## The tools

| Tool | What it gives |
|---|---|
| `fluid_properties` | The properties of a black-oil fluid at one pressure and temperature: the bubble point, and the gas in solution, the volume factor, the density and the viscosity of each phase |
| `pressure_traverse` | The pressure at the other end of a well or of a flowline, from the pressure at one end and the liquid rate, with the estimate of its error; the profile along the pipe on request |
| `temperature_profile` | The temperature of the fluid along a well or a flowline, and that of its surroundings |
| `inflow` | The rate that a reservoir delivers at a flowing bottomhole pressure, the pressure for a rate and the maximum rate, for each inflow relationship; the curve on request |
| `operating_point` | The rate and the flowing bottomhole pressure of a flowing well, where the inflow of the reservoir meets the outflow of the tubing; the two curves on request |
| `methods` | The published methods that rodlift chooses by a name, such as the correlation for a viscosity, with their sources |

The [reference of the tools](api/mcp.md) lists them with the description that a model
reads and with their arguments.

## A call and its answer

Asked for the properties of the oil of [Getting started](getting-started.md) at 15 MPa
and 70 °C, a model calls `fluid_properties` with the fluid and the state:

```json title="call.json"
{
  "name": "fluid_properties",
  "arguments": {
    "fluid": {
      "api": 30,
      "gas_sg": 0.7,
      "gor": {
        "value": 60,
        "unit": "m3/m3"
      },
      "water_cut": {
        "value": 40,
        "unit": "%"
      }
    },
    "pressure": {
      "value": 15,
      "unit": "MPa"
    },
    "temperature": {
      "value": 70,
      "unit": "degC"
    },
    "units": {
      "pressure": "MPa",
      "temperature": "degC",
      "viscosity": "mPa.s"
    }
  }
}
```

`fluid` has the form of the fluid of a [case](case.md): the same names, and the same
choice of the correlations. The answer is one JSON object:

```json title="answer.json"
{
  "rodlift": "1.0.0",
  "format_version": 1,
  "command": "fluid",
  "status": "ok",
  "inputs": {
    "pressure": {
      "value": 15.0,
      "unit": "MPa"
    },
    "temperature": {
      "value": 70.0,
      "unit": "degC"
    }
  },
  "methods": {
    "solution_gor": "standing",
    "oil_fvf": "standing",
    "oil_compressibility": "vazquez_beggs",
    "dead_oil_viscosity": "beggs_robinson",
    "live_oil_viscosity": "beggs_robinson",
    "undersaturated_oil_viscosity": "vazquez_beggs"
  },
  "result": {
    "bubble_point": {
      "value": 12.233358803417365,
      "unit": "MPa"
    },
    "rs": {
      "value": 60.0,
      "unit": "m3/m3"
    },
    "bo": 1.1832654751160834,
    "oil_compressibility": {
      "value": 1.6808499999999992e-09,
      "unit": "1/Pa"
    },
    "dead_oil_viscosity": {
      "value": 4.47884859790194,
      "unit": "mPa.s"
    },
    "oil_viscosity": {
      "value": 1.3335563377918471,
      "unit": "mPa.s"
    },
    "oil_density": {
      "value": 783.136899118601,
      "unit": "kg/m3"
    },
    "rw": {
      "value": 0.0,
      "unit": "m3/m3"
    },
    "bw": 1.014119365000376,
    "water_viscosity": {
      "value": 0.5213642455343526,
      "unit": "mPa.s"
    },
    "water_density": {
      "value": 1054.0644000024631,
      "unit": "kg/m3"
    },
    "free_gas_sg": 0.7,
    "dissolved_gas_sg": 0.7,
    "z": 0.8170686273143134,
    "bg": 0.006560134609212541,
    "gas_viscosity": {
      "value": 0.017551733776260167,
      "unit": "mPa.s"
    },
    "gas_density": {
      "value": 130.48514443379509,
      "unit": "kg/m3"
    }
  },
  "warnings": []
}
```

These are the numbers of the first step of *Getting started*: a bubble point of
12.2 MPa, an oil volume factor of 1.18 and an oil viscosity of 1.33 mPa·s.

| Key | What it holds |
|---|---|
| `rodlift` | The version of rodlift that computed the answer |
| `format_version` | The version of the format of the data, which is that of a [case](case.md#the-version-of-the-format) |
| `command` | The calculation, by its name. The command of this name of the [command-line program](cli.md) gives the same answer, where the program has it: it has `fluid` and `methods`, and not yet those of the other tools |
| `status` | `"ok"`, or the reason why the calculation did not give what was asked. With another status than `"ok"`, a key `message` comes after it and says the reason in words |
| `inputs` | What the tool was asked, in the units of the answer |
| `methods` | The methods that the calculation used, by their names |
| `result` | The result. A quantity is its `value` and its `unit`; a number without a unit, such as a volume factor, is the number alone; a number without a value is `null` |
| `warnings` | What the library said about the result: the `category` and the `message` of each warning |

- **The keys are those of the JSON of the command line**
  ([JSON for another program](cli.md#json-for-another-program)), and the numbers are
  those that the library computed, with every digit.
- **The answer comes twice**, as the protocol asks: as structured content, which a
  client can check against the schema of the tool, and as text, which is the same JSON
  on one line. No sentence is written beside it.
- **`inputs` is there to be checked.** It is what rodlift understood of the call: the
  place to see that the state is the one that was meant.

## A quantity carries its unit

Every quantity of a call is a value with the name of its unit, as
`{"value": 15, "unit": "MPa"}`. The units are those that
[rodlift reads by name](units.md#a-value-with-the-name-of-its-unit), a closed list for
each kind of quantity, and the schema of a tool gives the list to the model.

- **A number alone is refused**, and so is a text such as `"15 MPa"`. A file of a case
  takes a number alone as SI, which suits a person who writes a file. A model that left
  a unit out would be read as SI without a word, and so a tool takes no unit for
  granted.
- **A unit of another kind is refused**: a pressure in `m` is an error that says so.
- **A fraction is a number**, such as a water cut of `0.4`, or a value with its unit, as
  `{"value": 40, "unit": "%"}`.
- **A pressure is absolute**, as everywhere in rodlift. A gauge pressure has a gauge
  unit: `psig`, `barg`, `kPag` or `kgf/cm2g`.
- **The units of the answer** are SI. The argument `units` changes them:
  `{"system": "field"}` writes the answer in oilfield units, and a kind of quantity
  names the unit of that kind, as `"pressure": "MPa"` in the call above.

## A well in a call

The tools of flow take a well as a [case](case.md) describes it, in three parts: `fluid`,
`well` and `inflow`, each under the name and in the form of that part of a case. `well` has
the pipe, from the bottom of the well to its wellhead, the temperatures of the surroundings
at the two ends, and the wellhead pressure. Asked at which rate the well of *Getting
started* flows, a model calls `operating_point` with the three:

```json title="well-call.json"
{
  "name": "operating_point",
  "arguments": {
    "fluid": {
      "api": 30,
      "gas_sg": 0.7,
      "gor": {
        "value": 60,
        "unit": "m3/m3"
      },
      "water_cut": {
        "value": 10,
        "unit": "%"
      }
    },
    "well": {
      "pipe": {
        "type": "Pipe.vertical_well",
        "depth": {
          "value": 1500,
          "unit": "m"
        },
        "diameter": {
          "value": 2.441,
          "unit": "in"
        }
      },
      "bottomhole_temperature": {
        "value": 70,
        "unit": "degC"
      },
      "surface_temperature": {
        "value": 25,
        "unit": "degC"
      },
      "wellhead_pressure": {
        "value": 0.5,
        "unit": "MPa"
      }
    },
    "inflow": {
      "type": "CompositeIPR.from_test",
      "reservoir_pressure": {
        "value": 15,
        "unit": "MPa"
      },
      "rate": {
        "value": 58,
        "unit": "m3/d"
      },
      "pressure": {
        "value": 9,
        "unit": "MPa"
      },
      "bubble_point": {
        "value": 12.23,
        "unit": "MPa"
      },
      "water_cut": {
        "value": 10,
        "unit": "%"
      }
    },
    "units": {
      "pressure": "MPa",
      "liquid_rate": "m3/d"
    }
  }
}
```

The bubble point of the inflow is the one that `fluid_properties` gave for this oil. The
answer has the keys of every answer:

```json title="well-answer.json"
{
  "rodlift": "1.0.0",
  "format_version": 1,
  "command": "nodal",
  "status": "ok",
  "inputs": {},
  "methods": {
    "pressure_gradient": "aziz_govier_fogarasi",
    "temperature_profile": "linear",
    "liquid_viscosity": "volumetric",
    "liquid_density": "no_slip",
    "solution_gor": "standing",
    "oil_fvf": "standing",
    "oil_compressibility": "vazquez_beggs",
    "dead_oil_viscosity": "beggs_robinson",
    "live_oil_viscosity": "beggs_robinson",
    "undersaturated_oil_viscosity": "vazquez_beggs"
  },
  "result": {
    "relationship": "CompositeIPR",
    "rate": {
      "value": 53.99848144047943,
      "unit": "m3/d"
    },
    "pressure": {
      "value": 9.488471286972125,
      "unit": "MPa"
    },
    "last_rate": {
      "value": 53.99848144047943,
      "unit": "m3/d"
    },
    "outflow_pressure": {
      "value": 9.488470091491674,
      "unit": "MPa"
    },
    "outflow_evaluations": 56
  },
  "warnings": []
}
```

The well flows at 54.0 m³/d with 9.5 MPa at its bottom, as in *Getting started*.
`outflow_pressure` is the pressure that the tubing needs at that rate, by one more
traverse: it agrees with `pressure`, that of the inflow curve, and so the two curves meet
there. The search computed the outflow curve 56 times, each time by one pressure traverse.

- **The parts are the same in every tool.** `pressure_traverse` takes `fluid` and
  `well`, `temperature_profile` takes `well`, and `inflow` takes `inflow`. A call keeps
  nothing for the next one, and so each call carries its parts.
- **The pipe is written from the bottom up**: its sections in the direction of flow,
  each with its length, its inclination from the horizontal and its diameter. A
  flowline is a `well` too, with its inlet in the place of the bottom.
- **A profile and a curve come on request.** An answer has the numbers that an engineer
  would quote. `profile_points`, `curve_points` and `curves` ask for the pressure along
  the pipe, the temperatures, the inflow curve and the two curves of the operating
  point.
- **The correlation is in the answer.** `operating_point` takes `aziz_govier_fogarasi`
  where none is named and `pressure_traverse` takes `beggs_brill`, as the functions of
  the library do, and the correlations do not give the same pressure: the four traverses
  of *Getting started* end between 6.1 and 9.5 MPa. `methods` lists them with the flow
  that each was developed for.
- **A calculation that stopped has a result all the same.** A traverse that runs out of
  pressure has the status `below_atmospheric`: its `end_pressure` is `null`, and
  `last_pressure` and `last_distance` say where it stopped. For the well of *Getting
  started* years later, `operating_point` has the status `no_flow` and a rate of 0.

## An answer without a result, and an error

A calculation that ran and has no result says so in `status`. At 250 K the default
correlation for the viscosity of the dead oil has no value, and so the fluid has no
properties:

```json title="cold-call.json"
{
  "name": "fluid_properties",
  "arguments": {
    "fluid": {
      "api": 30,
      "gas_sg": 0.7,
      "gor": {
        "value": 60,
        "unit": "m3/m3"
      },
      "water_cut": {
        "value": 40,
        "unit": "%"
      }
    },
    "pressure": {
      "value": 15,
      "unit": "MPa"
    },
    "temperature": {
      "value": 250,
      "unit": "K"
    }
  }
}
```

```json title="cold-answer.json"
{
  "rodlift": "1.0.0",
  "format_version": 1,
  "command": "fluid",
  "status": "out_of_correlation_domain",
  "message": "Beggs-Robinson dead-oil viscosity has no finite value at 250 K: it is written in the temperature in °F, which must be above 0 °F (255.37 K), and is meant for the temperatures of its data, far above that",
  "inputs": {
    "pressure": {
      "value": 15000000.0,
      "unit": "Pa"
    },
    "temperature": {
      "value": 250.0,
      "unit": "K"
    }
  },
  "methods": {
    "solution_gor": "standing",
    "oil_fvf": "standing",
    "oil_compressibility": "vazquez_beggs",
    "dead_oil_viscosity": "beggs_robinson",
    "live_oil_viscosity": "beggs_robinson",
    "undersaturated_oil_viscosity": "vazquez_beggs"
  },
  "result": null,
  "warnings": []
}
```

This is an answer and not an error: the model reads why in `message`, and can say it or
ask for another correlation.

Arguments that rodlift refuses come back as an error of the tool, with the message of the
library, which begins with the place of what is wrong. Here the pressure has no unit:

```json title="wrong-call.json"
{
  "name": "fluid_properties",
  "arguments": {
    "fluid": {
      "api": 30,
      "gas_sg": 0.7,
      "gor": {
        "value": 60,
        "unit": "m3/m3"
      },
      "water_cut": {
        "value": 40,
        "unit": "%"
      }
    },
    "pressure": 2175,
    "temperature": {
      "value": 158,
      "unit": "degF"
    }
  }
}
```

```json title="wrong-error.json"
{
  "isError": true,
  "content": [
    {
      "type": "text",
      "text": "pressure: must be a value with its unit, as {'value': 2.5, 'unit': 'kPa'}, got 2175"
    }
  ]
}
```

An assistant passes such an error to its model, so that it corrects the call and repeats
it. The message has no traceback. A defect of rodlift is an error too, with a message
that asks for a report; its traceback goes to the log of the server.

## The rules that every tool follows

- **A calculation and nothing else.** A tool reads its arguments and returns its answer.
  It reads no file, writes none, fetches nothing from a network and keeps nothing
  between two calls: the same arguments give the same answer. Every tool says so to the
  assistant, in the annotations of the protocol (read-only, closed world).
- **No arithmetic with units for the model.** A quantity comes with its unit, and the
  answer has the unit of every value.
- **The method and the version in every answer.** `methods` names the published method
  behind each choice, the tool `methods` gives its source, and `rodlift` is the version
  that computed.
- **Warnings are part of the answer.** What the library says about a result, such as a
  pressure outside the data of a correlation, is in the list `warnings`.
- **Small.** An answer has what an engineer would quote of a result, and a profile or a
  curve only on request, with 100 points at most. A warning that a traverse repeats at
  each of its steps, or a search at each of its rates, comes once. A test holds the text
  of the answers below 25,000 bytes, where one client cuts the result of a tool at
  25,000 tokens.
- **Bounded.** One call is one calculation of one well. Its arguments hold 10,000 values
  at most, and the pipe of its well 50 sections.
- **Stable.** The names of the tools, their arguments, the keys of an answer and the
  statuses are part of the public API, and change as it does
  ([Stability of the API](scope.md#stability-of-the-api)). The words of a description
  are for a model, and may change in any release.

## What the server does not do

- **Not every calculation.** This release has the fluid at one state, the pressure
  traverse, the temperatures, the inflow, the operating point of a flowing well and the
  list of the methods. The simulation of a rod pump has no tool: it is called from
  Python.
- **Not every option.** A tool takes what a question usually gives. The rates of the
  three phases in the place of a liquid rate, a measured temperature log, the number of
  segments of a march and its tolerances are arguments of the functions of the library,
  and of no tool.
- **No limit on the time of a call.** A traverse of a well such as that of this page takes
  some hundredths of a second, and an operating point about a second. With numbers far
  from any well, such as a rate a million times too large in a correlation for pipelines,
  a march can take what the bound of the library on its own work allows, and an operating
  point is some sixty marches: on a laptop, the slowest traverse that was found took some
  40 s, and the slowest operating point forty minutes. The server does not stop a
  calculation that it began. When the assistant closes the server during one, the server
  ends when the calculation does; a signal ends it at once.
- **It does not choose the numbers.** The model reads the gravity of the oil and the
  pressure from the conversation, and it can read them wrong. The tool makes the
  calculation right, and the answer shows the inputs that it used.
- **It does not write the reply.** The model writes the sentence that the user reads. A
  number in it is worth what it is worth when it is the number of the answer.
- **No well is kept.** There is no file and no memory of an earlier call: every call
  carries its fluid and its well.
- **The standard input and output alone.** The assistant starts the server on its own
  machine. This release has no server that listens on a network.
- **Tools alone.** The server offers no prompts and no resources of the protocol.
- **English.** The descriptions, the messages and the warnings are in English, as those
  of the library.

## The log of the server

The standard output of the server belongs to the protocol. What is for a person goes to
the standard error, which an assistant usually keeps in a log of its own: a line that
says why the server cannot start, the traceback of a defect, and a warning of Python that
is not of rodlift. In normal use the server writes nothing there.

`rodlift-mcp --version` writes the version of rodlift and that of the SDK, which a
report of a problem should have.

## From Python

`rodlift.mcp.server()` returns the server for a program that runs it in another way than
the command does. With the client of the SDK, a test or a script calls the tools in its
own process, and reads what a model reads. This is the call of this page:

```python
import asyncio
import json
from pathlib import Path

from mcp import Client

from rodlift.mcp import server

call = json.loads(Path("call.json").read_text(encoding="utf-8"))


async def ask() -> dict:
    async with Client(server()) as client:
        result = await client.call_tool(call["name"], call["arguments"])
    return result.structured_content


answer = asyncio.run(ask())
answer["status"]                             # "ok"
answer["result"]["bubble_point"]["value"]    # MPa (about 12.2)
answer["result"]["bo"]                       # oil volume factor, m³/m³ (about 1.18)
answer["result"]["oil_viscosity"]["value"]   # mPa·s (about 1.33)
```

[`rodlift.mcp`](api/mcp.md#the-python-module) describes the two functions of the module.
