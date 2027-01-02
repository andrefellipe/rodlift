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

The extra `mcp` installs `rodlift-mcp`, a distribution of the same version that has the
command and the SDK of the protocol, which the server needs, and no code of its own:
`pip install rodlift-mcp` installs the same. The library alone still needs NumPy and
nothing else. The package of conda-forge is the library without the server, which comes
from PyPI. An assistant that has a shell can also run the
[command-line program](cli.md), which gives the same answers, and [a skill](skill.md)
teaches it how; the server is for the assistants that have none.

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

This file was tried on 24 December 2026 with Claude Desktop 19.56994.1, on macOS, with
`rodlift-mcp` installed by `uv tool install`, which puts the command in `~/.local/bin`:
the application found it there, and a question in a chat was answered by the tool
`fluid_properties`.

Others take it on a command line, as Claude Code does:

```bash
claude mcp add rodlift -- rodlift-mcp
```

This command was tried on 24 December 2026 with Claude Code 2.1.357: `claude mcp list`
then found the server connected.

- **Where the assistant does not find the command**, give its whole path, which
  `which rodlift-mcp` writes (`where rodlift-mcp` on Windows). An application that is
  not started from a terminal often does not search the folders that the terminal
  searches.
- **Without installing anything first**, [uv](https://docs.astral.sh/uv/) runs the
  server from a temporary environment: the command is `uvx`, with the argument
  `rodlift-mcp`.
- **Say which version**, where the assistant keeps the command: `uvx rodlift-mcp@X.Y.Z`,
  or `pip install rodlift-mcp==X.Y.Z`. A new version then comes when you ask for it, and
  a calculation that is repeated is made by the same code.
- **`rodlift mcp`**, of the [command-line program](cli.md), and
  **`python -m rodlift.mcp`** start the same server with the Python that has rodlift
  installed. Where the SDK is not installed, they say how to install it.

Started at a terminal, the command waits for the messages of an assistant and says so.
Ctrl-C stops it.

### A bundle for Claude Desktop

From version 1.1 on, each [release](https://github.com/andrefellipe/rodlift/releases) of
rodlift has among its files `rodlift-X.Y.Z.mcpb`: the server as a bundle of the format
[MCPB](https://github.com/modelcontextprotocol/mcpb), which Claude Desktop installs from
the file, on macOS and on Windows: open the file, drag it into the window of the
application, or choose it in *Settings > Extensions > Advanced settings > Install
Extension…*. The bundle has no code of rodlift. It names `rodlift-mcp` of its own
version, and its manifest has the server of the type `uv`, which the format added in
its version 0.4 and calls experimental: the application installs what the bundle names
with [uv](https://docs.astral.sh/uv/), and needs no Python of yours. GitHub shows the
SHA-256 of each file of a release beside it.

The bundle was tried on 24 December 2026 with Claude Desktop 19.56994.1, on macOS: the
application found the uv installed on the machine, made an environment with a Python of
its own, and listed the tools of the server, one of which answered a question in a
chat. Install the bundle or write the configuration file, not both: with the bundle
installed, even turned off, version 19.28495.1 of the application took the server
`rodlift` of the configuration file for the bundle, and could not start it.

## Over HTTP

A server on the standard streams belongs to the one assistant that started it, on the same
machine. With `--http` the command serves the same tools at an address, over the transport
*Streamable HTTP* of the protocol, for clients that call a server instead of starting it:

```bash
rodlift-mcp --http
```

```text
rodlift-mcp: the server answers at http://127.0.0.1:8000/mcp. Ctrl-C stops it, twice at once.
rodlift-mcp: a client sends the header Authorization: Bearer <the token>
rodlift-mcp: with the token of this run. RODLIFT_MCP_TOKEN sets one that stays.
```

- **On your own machine, prefer the standard streams.** Nothing else on the machine can
  reach a server that has no address. HTTP is for an assistant that cannot start a
  process, and for several that share one server.
- **It asks for a token.** The command makes one for each run and shows it, or takes that
  of the environment variable `RODLIFT_MCP_TOKEN`, which it does not show: at least 16
  letters, digits and `- . _ ~ + /`. A request without it has status 401.
- **It listens at `127.0.0.1` alone**, which no other machine reaches. `--host` and
  `--port` say another address.
- **It answers to the names that it knows.** A request that calls the server by a name
  that `--allow-host` did not give has status 421, but for those of the machine to itself.
- **No web page can call it** but those that you name. A browser says in the header
  `Origin` which page a request comes from, and such a request has status 403 unless
  `--allow-origin` gives that page, as `--allow-origin https://wells.example.com`. A
  page that you visit could otherwise use a server on your machine. To the browser of a
  page that you name, the server also says that the page may call it and read its
  answers (CORS). Such a page sends the token too, so whoever opens the page can read
  it.

Claude Code takes the address and the token on a command line:

```bash
claude mcp add --transport http rodlift http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer $RODLIFT_MCP_TOKEN"
```

This command was tried on 24 December 2026 with Claude Code 2.1.357: `claude mcp list`
then found the server connected, and with another token it said that the server had
rejected the header. The [two conversations with an assistant](conversations.md) went
over HTTP.

### For a team

One server can answer a team, behind a gateway that the team already has: a reverse proxy,
an API gateway, or the platform that runs its services. The work is divided between them.

- **The gateway asks who calls**, encrypts the connection, and holds how often a person
  may call. The server does none of the three. It knows one token at most, which is the
  same for everybody.
- **The server holds what one call can cost**: the [bounds of a call](#the-rules-that-every-tool-follows),
  a request of 1 MiB at most, and four calls at a time, while others wait for their turn.
  More at once would not be faster: Python runs one of them at a time.

Behind such a gateway, on a machine or in a container of its own:

```bash
rodlift-mcp --http --host 0.0.0.0 --allow-host wells.example.com --no-token
```

- `--allow-host` is the name by which the clients call the server, if the gateway passes
  it on, or the one that the gateway uses. The server does not start at every address of
  a machine without it. Where that name is not known beforehand, `--allow-host '*'` takes
  any: that is right only where nobody reaches the server but through the gateway.
- `--no-token` is right where nobody reaches the server but through the gateway.
  Otherwise give the two the same `RODLIFT_MCP_TOKEN`.
- **Let a call take some minutes** before the gateway gives it up, and let it pass a
  stream on as it comes: the server sends a sign of life every 15 s while a client of the
  protocol waits. A calculation whose client has gone away still runs to its end.
- **Run as many as you need.** The server keeps nothing between two requests, so any
  number of its processes can answer behind one address, in any order.
- **To stop it**, send the signal `SIGTERM`, as a container is stopped. The server takes
  no more requests, answers the calls that run, and ends. A second signal ends it at once.
- **What a call has is not kept and not logged.** The log has the names of servers and
  pages that were refused, and the traceback of a defect, which can show an argument.

### In a service of your own

`rodlift.mcp.application()` is the same server as an [ASGI](https://asgi.readthedocs.io)
application. A server of ASGI runs it by itself, as in
`uvicorn --factory rodlift.mcp:application`, and a service can have it beside its own
pages. The service then runs the lifespan of the application too, which an application
that is mounted does not run by itself:

```python
from contextlib import asynccontextmanager

from starlette.applications import Starlette
from starlette.routing import Mount

from rodlift.mcp import application

tools = application(allowed_hosts=["wells.example.com"])


@asynccontextmanager
async def lifespan(service):
    async with tools.router.lifespan_context(tools):
        yield


# the tools are at /rodlift/mcp
service = Starlette(routes=[Mount("/rodlift", app=tools)], lifespan=lifespan)
```

It asks for a token only if you give one, as `application(token=...)`: the service is what
asks who calls.

## The tools

| Tool | What it gives |
|---|---|
| `fluid_properties` | The properties of a black-oil fluid at one pressure and temperature: the bubble point, and the gas in solution, the volume factor, the density and the viscosity of each phase |
| `pressure_traverse` | The pressure at the other end of a well or of a flowline, from the pressure at one end and the liquid rate, with the estimate of its error; the profile along the pipe on request |
| `temperature_profile` | The temperature of the fluid along a well or a flowline, and that of its surroundings |
| `inflow` | The rate that a reservoir delivers at a flowing bottomhole pressure, the pressure for a rate and the maximum rate, for each inflow relationship; the curve on request |
| `operating_point` | The rate and the flowing bottomhole pressure of a flowing well, where the inflow of the reservoir meets the outflow of the tubing; the two curves on request |
| `rod_pump_operating_point` | The rate that a rod pump produces from a well and its pump intake pressure, where the delivery of the pump meets the inflow of the reservoir, with the loads and the strokes of the cycle there; the surface card and the pump card on request |
| `rod_pump_simulate` | One pumping cycle of a rod pump at a known intake pressure: the polished-rod loads, the stroke of the plunger and the rate that the pump delivers; the two cards on request |
| `rod_pump_design_checks` | Whether the rods, the gear reducer and the structure of the pumping unit carry a simulated cycle: the rod stresses on the modified Goodman diagram, the gearbox torque, and the unit against the ratings of its API designation; the torque over the cycle on request |
| `rod_pump_diagnose` | The pump card that a measured surface card gives, with the travel of the plunger and the loads on the bottom rod |
| `pumping_unit_kinematics` | The stroke that the dimensions of a pumping unit give; the position, the velocity and the torque factor over one turn of the crank on request |
| `methods` | The published methods that rodlift chooses by a name, such as the correlation for a viscosity or the inflow relationship of a well, with their sources |

The [reference of the tools](api/mcp.md) lists them with the description that a model
reads and with their arguments. [Two conversations with an assistant](conversations.md)
show them at work, with the calls that the assistant made.

### The length of the list

An assistant tells its model which tools there are, with the description of each and of its
arguments. This list is long: a tool that takes a well describes its fluid and its pipe,
with the units of each quantity, and the protocol has no place for what several tools
share. What that costs depends on the assistant. Claude Code 2.1.357, on 2026-12-23, had
this in the first request of a conversation:

| How the assistant gives the tools to its model | Tokens |
|:--|--:|
| By their names, and a tool in full when the model looks it up, which is its own setting | 700 |
| All of them in full, from the start | 84,000 |

In the second case, switch off the tools that you do not use, where your assistant lets
you: the five of the rod pump and its unit are 48,000 of those tokens, and
`rod_pump_operating_point`, the longest, 17,000. The schemas of the answers are not among
them: that assistant does not give them to its model.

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
  "rodlift": "1.1.0",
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
| `command` | The calculation, by its name. The command of this name of the [command-line program](cli.md) gives the same answer: `fluid`, `traverse`, `temperature`, `inflow`, `nodal`, `pump`, `simulate`, `checks`, `diagnose`, `unit` and `methods` |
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
  place to see that the state is the one that was meant. A quantity that is written in
  the unit in which it was given has the number that was given. In another unit it is a
  conversion, with every digit.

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
  "rodlift": "1.1.0",
  "format_version": 1,
  "command": "nodal",
  "status": "ok",
  "inputs": {},
  "methods": {
    "inflow_relationship": "CompositeIPR",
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

## A rod-pumped well in a call

Years later the well of *Getting started* no longer flows, and gets a rod pump. The pump
is one more part of the case, `rod_pump`: the rod string from the surface down, the
tubing, the pump, and the motion of the polished rod, which is here a pumping unit by its
dimensions. Asked what the pump produces, a model calls `rod_pump_operating_point` with
the four parts, the viscosity that damps the rods, and the fit of the plunger in its
barrel:

```json title="pump-call.json"
{
  "name": "rod_pump_operating_point",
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
        "value": 9,
        "unit": "MPa"
      },
      "rate": {
        "value": 20,
        "unit": "m3/d"
      },
      "pressure": {
        "value": 5,
        "unit": "MPa"
      },
      "bubble_point": {
        "value": 12.23,
        "unit": "MPa"
      },
      "water_cut": {
        "value": 40,
        "unit": "%"
      }
    },
    "rod_pump": {
      "rods": {
        "sections": [
          {
            "length": {
              "value": 600,
              "unit": "m"
            },
            "diameter": {
              "value": 0.875,
              "unit": "in"
            }
          },
          {
            "length": {
              "value": 900,
              "unit": "m"
            },
            "diameter": {
              "value": 0.75,
              "unit": "in"
            }
          }
        ],
        "polished_rod_diameter": {
          "value": 1.25,
          "unit": "in"
        }
      },
      "tubing": {
        "inner_diameter": {
          "value": 2.441,
          "unit": "in"
        },
        "outer_diameter": {
          "value": 2.875,
          "unit": "in"
        },
        "anchored": true
      },
      "pump": {
        "plunger_diameter": {
          "value": 1.75,
          "unit": "in"
        },
        "dead_space": {
          "value": 0.5,
          "unit": "m"
        }
      },
      "motion": {
        "type": "PumpingUnit",
        "geometry": "class_i",
        "a": {
          "value": 111,
          "unit": "in"
        },
        "c": {
          "value": 96.05,
          "unit": "in"
        },
        "p": {
          "value": 114,
          "unit": "in"
        },
        "r": {
          "value": 37,
          "unit": "in"
        },
        "k": {
          "value": 151.34,
          "unit": "in"
        },
        "i": {
          "value": 96,
          "unit": "in"
        },
        "strokes_per_minute": {
          "value": 8,
          "unit": "1/min"
        }
      }
    },
    "damping_viscosity": {
      "value": 5,
      "unit": "mPa.s"
    },
    "plunger_clearance": {
      "value": 0.004,
      "unit": "in"
    },
    "plunger_length": {
      "value": 48,
      "unit": "in"
    },
    "units": {
      "pressure": "MPa",
      "liquid_rate": "m3/d",
      "force": "kN"
    }
  }
}
```

```json title="pump-answer.json"
{
  "rodlift": "1.1.0",
  "format_version": 1,
  "command": "pump",
  "status": "ok",
  "inputs": {
    "damping_viscosity": {
      "value": 0.005,
      "unit": "Pa.s"
    },
    "plunger_clearance": {
      "value": 0.0001016,
      "unit": "m"
    },
    "plunger_length": {
      "value": 1.2191999999999998,
      "unit": "m"
    }
  },
  "methods": {
    "inflow_relationship": "CompositeIPR",
    "pressure_gradient": "aziz_govier_fogarasi",
    "plunger_slippage": "patterson_2007",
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
      "value": 21.408494551309374,
      "unit": "m3/d"
    },
    "intake_pressure": {
      "value": 4.637563623046875,
      "unit": "MPa"
    },
    "bottomhole_pressure": {
      "value": 4.637563623046875,
      "unit": "MPa"
    },
    "slippage": {
      "value": 0.26103915567003616,
      "unit": "m3/d"
    },
    "last_intake_pressure": {
      "value": 4.637563623046875,
      "unit": "MPa"
    },
    "fillage": 1.0,
    "liquid_fraction": 0.6428097177033889,
    "pump": {
      "status": "ok",
      "peak_polished_rod_load": {
        "value": 53.836069833927965,
        "unit": "kN"
      },
      "minimum_polished_rod_load": {
        "value": 28.681690874286925,
        "unit": "kN"
      },
      "stroke_length": {
        "value": 2.243993677346874,
        "unit": "m"
      },
      "strokes_per_minute": {
        "value": 8.0,
        "unit": "1/min"
      },
      "pump_stroke": {
        "value": 2.1175098160345827,
        "unit": "m"
      },
      "effective_pump_stroke": {
        "value": 1.9921496006475377,
        "unit": "m"
      },
      "pump_displacement": {
        "value": 37.853960386685316,
        "unit": "m3/d"
      },
      "liquid_rate": {
        "value": 21.578726740773753,
        "unit": "m3/d"
      },
      "discharge_pressure": {
        "value": 11.773815365771227,
        "unit": "MPa"
      },
      "min_valve_spacing": {
        "value": 0.4131642467179832,
        "unit": "m"
      },
      "respaced_pump_stroke": {
        "value": 2.1175098160345827,
        "unit": "m"
      },
      "respaced_effective_pump_stroke": {
        "value": 1.9921496006475377,
        "unit": "m"
      },
      "respaced_liquid_rate": {
        "value": 21.578726740773753,
        "unit": "m3/d"
      },
      "fillage": 1.0,
      "liquid_fraction": 0.6428097177033889,
      "points_per_cycle": 1500
    }
  },
  "warnings": []
}
```

The well is back at 21.4 m³/d with 4.6 MPa at the intake of the pump, between a peak
polished-rod load of 54 kN and a minimum of 29 kN, as in *Getting started*. `pump` is the
simulation at that intake pressure, with a `status` of its own.

- **Three tools simulate the pump.** `rod_pump_operating_point` searches the intake
  pressure at which the pump delivers what the reservoir supplies. `rod_pump_simulate`
  runs one cycle at an intake pressure that is known, as from a fluid level, and takes no
  `inflow`. `rod_pump_design_checks` simulates in the same way, and says whether the
  rods, the gear reducer and the structure of the unit carry that cycle: for the checks at
  the operating point, it is given the `intake_pressure` of the answer above.
- **Of `well`, the wellhead pressure and the two temperatures.** The pump is at the depth
  of the rod string, in a vertical tubing, and `bottomhole_temperature` is taken at the
  pump. The pipe of the well is not read. `options` has the numerical choices of the
  simulation, as in a case.
- **A status is a result.** With `pumped_off`, `flowing`, `pump_tagging` and
  `not_pumping`, the answer has the point that the library returns with each, which the
  description of the tool explains. With `not_converged` the rate and the pressures of
  the point are `null`.
- **A pump that fills partly.** With `pumped_off` the answer has the `fillage` at which
  the pump delivers what the reservoir supplies: the part of what it takes in that is
  the fluid of the well, the rest being gas at the intake pressure. `pump` is the
  simulation of the pump filled so. `rod_pump_simulate` and `rod_pump_design_checks`
  take a `fillage` too: for the cycle and the checks of that point, they are given its
  `intake_pressure` and its `fillage`.
- **The cards and the torque come on request.** `card_points` asks for the surface card
  and the pump card, and `torque_points` for the torque over the cycle: 100 points at
  most, spread evenly over those of the cycle, and every point of a cycle that has fewer.
  The loads and the strokes of an answer are of the whole cycle, which has 1,500 points
  here.
- **The unit by its designation.** `rod_pump_design_checks` takes `unit_rating` as the API
  designation of the unit, as `"C-228D-213-86"`, or as its three ratings, each with its
  unit. `service_factor` and `derating` are numbers without a unit.
- **A measured card is the one large argument.** `rod_pump_diagnose` takes a rod string
  and a surface card of 8 to 2,000 points, and gives the pump card. A column of the card
  is best one object with its values and their unit, as
  `{"value": [0.0, 0.31, …], "unit": "m"}`: with a unit for each point, a card of
  1,700 points holds more than the 10,000 values of a call. The cards of a simulation
  come back at 100 points at most, and so this tool is for a card that was measured.
- **A pumping unit by itself.** `pumping_unit_kinematics` takes the geometry, the six
  dimensions and the speed of a unit. It gives the stroke, and on request the position of
  the polished rod, its velocity and the torque factor over one turn of the crank.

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
  "rodlift": "1.1.0",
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
  It reads no file, writes none, fetches nothing from a network and keeps nothing between
  two calls: the same arguments give the same answer. Every tool says so to the
  assistant, in the annotations of the protocol (read-only, closed world).
- **No arithmetic with units for the model.** A quantity comes with its unit, and the
  answer has the unit of every value.
- **The method and the version in every answer.** `methods` names the published method
  behind each choice, the tool `methods` gives its source, and `rodlift` is the version
  that computed.
- **Warnings are part of the answer.** What the library says about a result, such as a
  pressure outside the data of a correlation, is in the list `warnings`. So is an
  overflow, a division by zero or an invalid value in its arithmetic, with the category
  `RuntimeWarning`: a number of the result can then be meaningless, and the values given
  and their units are the first thing to check.
- **Small.** An answer has what an engineer would quote of a result, and a profile, a
  curve, a card or the torque of a cycle only on request, with 100 points at most. A
  warning that a traverse repeats at each of its steps, or a search at each of its rates,
  comes once. A test holds the text of the answers below 25,000 bytes, where one client
  cuts the result of a tool at 25,000 tokens.
- **Bounded.** One call is one calculation of one well. Its arguments hold 10,000 values
  at most, the pipe of its well 50 sections, and so does the rod string of its pump. A
  measured card has 2,000 points at most. A simulation runs 100 cycles at most: its
  options ask for no more, and a pumping speed from 400 strokes/min, at which a
  simulation runs more by itself, is refused unless the options give the cycles. The rod
  string of a simulation or of a diagnosis is one that a stress wave travels within a
  cycle of the pump, which at 8 strokes/min is a string of 38 km at most: the grid of the
  calculation then has no more cells than the cycle has points.
- **Stable.** The names of the tools, their arguments, the keys of an answer and the
  statuses are part of the public API, and change as it does
  ([Stability of the API](scope.md#stability-of-the-api)). The words of a description
  are for a model, and may change in any release.

## What the server does not do

- **Not every calculation.** This release has the fluid at one state, the pressure
  traverse, the temperatures, the inflow, the operating point of a flowing well, the rod
  pump and the list of the methods. Of the rod pump it has the operating point, the
  simulation at an intake pressure, the checks of a design, the pump card of a measured
  card and the motion of a pumping unit. The pump intake pressure from a fluid level in
  the annulus, the free gas at the intake, the slippage past a plunger by itself, the
  damping that a card gives and the loads that a gear reducer permits are functions of
  the library without a tool: they are called from Python.
- **Not every option.** A tool takes what a question usually gives. The rates of the
  three phases in the place of a liquid rate, a measured temperature log, the number of
  segments of a march and its tolerances are arguments of the functions of the library,
  and of no tool. So are, for the rod pump, the inertia of the beam in the gearbox
  torque, the other criterion of the optimum counterbalance, a grade of rods for each
  section of the string, the harmonics that a diagnosis keeps of a card, and the
  tolerance of the search of an operating point.
- **No limit on the time of a call.** A traverse of a well such as that of this page
  takes some hundredths of a second, and an operating point about a second. With numbers
  far from any well, such as a rate a million times too large in a correlation for
  pipelines, a march can take what the bound of the library on its own work allows, and
  an operating point is some sixty marches: on a laptop, the slowest traverse that was
  found took some 20 s, and the slowest operating point 73 s. The operating
  point of the rod pump of this page is ten simulations of its cycle, in less than a
  second. The options of a simulation can ask for a grid of 25,000 points in a cycle and
  for 100 cycles: one such simulation took 13 s, and the operating point of this page two
  minutes with them, or six and a half with a rod string of 50 sections. A search that
  ends without a balance runs 31 simulations, which is the most. The heaviest simulation
  that the bounds of a call leave, on that grid with a rod string of 50 sections that a
  stress wave travels in one cycle, took two minutes. The server does not stop a
  calculation that it began. When the assistant, or a script, closes the input of the
  server, the server answers the calls that it has read, those that wait for their turn
  included, and ends. It ends earlier where nobody reads any more: at the first answer
  that it cannot write. A signal ends it at once. Over HTTP the calculation goes on when
  its client goes away, and so do those that wait behind it.
- **It does not choose the numbers.** The model reads the gravity of the oil and the
  pressure from the conversation, and it can read them wrong. The tool makes the
  calculation right, and the answer shows the inputs that it used.
- **It does not write the reply.** The model writes the sentence that the user reads. A
  number in it is worth what it is worth when it is the number of the answer.
- **No well is kept.** There is no file and no memory of an earlier call: every call
  carries its fluid and its well.
- **It does not know who calls.** Over HTTP it asks for one token, the same for everybody,
  and the connection is not encrypted. Users, their rights and the encryption are the work
  of [what stands before it](#for-a-team).
- **Tools alone.** The server offers no prompts and no resources of the protocol.
- **English.** The descriptions, the messages and the warnings are in English, as those
  of the library.

## The log of the server

The standard output of the server belongs to the protocol. What is for a person goes to
the standard error, which an assistant usually keeps in a log of its own: a line that
says why the server cannot start, the traceback of a defect, and a warning of Python that
is not of rodlift. An error of the arithmetic, such as an overflow, is there with the
line that computed it, and in the answer too. In normal use the server writes nothing
there.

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

[`rodlift.mcp`](api/mcp.md#the-python-module) describes the three functions of the module.
