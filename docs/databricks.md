---
description: >-
  rodlift on Databricks: every well of a table on Spark, a calculation as a function of
  Unity Catalog, and the server for AI assistants as an app.
---

# rodlift on Databricks

rodlift is a Python package with one dependency, NumPy, and a calculation keeps nothing
between two calls. It runs wherever Databricks runs Python: on serverless compute, on the
workers of Apache Spark, inside a function of Unity Catalog and behind an app. This page
shows three ways to use it there, with what was measured in each:

- [a calculation for every row of a table](#every-well-of-a-table), in a notebook or a job;
- [a calculation as a function of Unity Catalog](#a-calculation-in-the-catalog), for
  whoever writes SQL, and for an agent that may call functions;
- [the server for AI assistants](#the-server-for-ai-assistants-as-an-app), as an app.

rodlift needs none of this, and installs none of it.

## What was run

| | As run on 23 December 2026 |
| --- | --- |
| Workspace | Azure Databricks, Premium tier |
| Compute | Serverless, with version 6 of the environment: Python 3.12.3, pandas 2.3.3, Spark 4.2.0 |
| rodlift | 1.0.0, from PyPI |

A time on this page is that of one run on that day, and the platform promises none of
them. Where a feature was in preview on that date, the page says so.

## Every well of a table

The code of [A table of wells](tables.md#on-spark) runs in a notebook as it is, after one
line more, or with the same package in the *Environment* pane of the notebook. Give the
version, so that a table computed again next year has the same numbers:

```text
%pip install rodlift==1.0.0
```

**Measure before you compute a field.** On the workspace, 120 wells took 72 s, with 16
partitions and with 64. The first 30 s were the start. Some ten wells then ran at a time,
and each took 6 s, twice the time of a well alone.

## A calculation in the catalog

A [Python function of Unity Catalog](https://docs.databricks.com/aws/en/udf/unity-catalog) gives a calculation to
whoever writes SQL, and to an agent that may call functions. The catalog says who may run
it (`GRANT EXECUTE`), and its `ENVIRONMENT` clause installs rodlift for the function alone:

```sql
CREATE FUNCTION wells.bubble_point_psia(
  api DOUBLE COMMENT 'Gravity of the stock-tank oil, degrees API',
  gas_sg DOUBLE COMMENT 'Specific gravity of the gas, air = 1',
  gor_scf_stb DOUBLE COMMENT 'Producing gas-oil ratio, scf/STB',
  temperature_degf DOUBLE COMMENT 'Temperature, degrees F'
)
RETURNS DOUBLE
LANGUAGE PYTHON
DETERMINISTIC
COMMENT 'Bubble-point pressure of a black oil, psia, by the correlation of Standing'
ENVIRONMENT (dependencies = '["rodlift==1.0.0"]', environment_version = '6')
AS $$
from rodlift import units
from rodlift.pvt import BlackOil

gor = units.scf_per_stb_to_m3_per_m3(gor_scf_stb)
fluid = BlackOil(api=api, gas_sg=gas_sg, gor=gor)
return units.pa_to_psi(fluid.bubble_point(units.degf_to_k(temperature_degf)))
$$
```

```sql
SELECT wells.bubble_point_psia(30.0D, 0.7D, 340.0D, 158.0D)
```

```text
1788.1450927314406
```

- **The names and the comments carry the units.** They are all that an agent reads before
  it calls.
- **A number typed in a query needs its `D`**, and a column the type `DOUBLE`. SQL takes
  `340.0` for a `DECIMAL`, which can reach the function as it is, and rodlift refuses it:
  `must be a number or an array of numbers`. `CAST(gor AS DOUBLE)` converts a column.
- **A refusal stops the whole query.** One row with an impossible or a missing number is
  enough. That is right for a number that somebody typed, and wrong for a table.
- **On a serverless SQL warehouse, a package from the internet needs a feature that was in
  Public Preview on that date**: *Enable networking for isolated workloads in Serverless
  SQL Warehouses* ([documentation of the platform](https://docs.databricks.com/aws/en/udf/unity-catalog#custom-dependencies)).
  The functions of this page were run from a notebook on serverless compute, which does
  not need it.

For a table, the function answers with a status, the warnings and the error, as the
`flowing_points` of [A table of wells](tables.md#every-well-whatever-happens-to-one) does:

```sql
CREATE FUNCTION wells.flowing_point(
  api DOUBLE, gas_sg DOUBLE, gor_scf_stb DOUBLE, water_cut DOUBLE,
  depth_ft DOUBLE, tubing_in DOUBLE, bottom_degf DOUBLE, surface_degf DOUBLE,
  wellhead_psia DOUBLE, reservoir_psia DOUBLE, test_bpd DOUBLE, test_psia DOUBLE
)
RETURNS STRUCT<
  status STRING, rate_bpd DOUBLE, pressure_psia DOUBLE, warnings STRING, error STRING
>
LANGUAGE PYTHON
DETERMINISTIC
COMMENT 'Rate and flowing bottomhole pressure of a well that flows through a vertical
tubing. Read the status before the numbers: only ok has a rate that can be used.'
ENVIRONMENT (dependencies = '["rodlift==1.0.0"]', environment_version = '6')
AS $$
import warnings

from rodlift import units
from rodlift.exceptions import RodliftError, RodliftWarning
from rodlift.inflow import CompositeIPR
from rodlift.nodal import operating_point, tubing_outflow
from rodlift.pvt import BlackOil
from rodlift.traverse import Pipe


def compute():
    gor = units.scf_per_stb_to_m3_per_m3(gor_scf_stb)
    fluid = BlackOil(api=api, gas_sg=gas_sg, gor=gor, water_cut=water_cut)
    bottom = units.degf_to_k(bottom_degf)
    inflow = CompositeIPR.from_test(
        units.psi_to_pa(reservoir_psia),
        units.bbl_per_day_to_m3_per_s(test_bpd),
        pressure=units.psi_to_pa(test_psia),
        bubble_point=fluid.bubble_point(bottom),
        water_cut=water_cut,
    )
    depth, diameter = units.ft_to_m(depth_ft), units.in_to_m(tubing_in)
    outflow = tubing_outflow(
        Pipe.vertical_well(depth=depth, diameter=diameter),
        fluid,
        wellhead_pressure=units.psi_to_pa(wellhead_psia),
        bottomhole_temperature=bottom,
        surface_temperature=units.degf_to_k(surface_degf),
    )
    return operating_point(inflow, outflow)


row = dict.fromkeys(["status", "rate_bpd", "pressure_psia", "warnings", "error"])
searched = []
with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always", RodliftWarning)
    try:
        point = compute()
    except RodliftError as error:
        row |= {"status": "error", "error": str(error)}
    else:
        row["status"] = point.status
        row["rate_bpd"] = float(units.m3_per_s_to_bbl_per_day(point.rate))
        row["pressure_psia"] = float(units.pa_to_psi(point.pressure))
        searched = [each.message for each in point.diagnostics]
texts = [str(each.message) for each in caught] + searched
row["warnings"] = "\n".join(dict.fromkeys(texts)) or None
return row
$$
```

```sql
SELECT well, point.*
FROM (
  SELECT well, wells.flowing_point(
    api, gas_sg, gor_scf_stb, water_cut, depth_ft, tubing_in, bottom_degf, surface_degf,
    wellhead_psia, reservoir_psia, test_bpd, test_psia
  ) AS point
  FROM wells.tests
)
ORDER BY well
```

It gives the five wells of that page the five answers of `flowing_points`. On the
workspace it ran without `searched`, which is newer.

### A batch of rows at a time

The functions above compute one row at each call. The catalog also takes a
[batch function](https://docs.databricks.com/aws/en/udf/python-batch-udf), whose handler
receives the rows in batches, with a pandas `Series` for each parameter. The functions of
rodlift take arrays, so a batch is one calculation:

```sql
CREATE FUNCTION wells.bubble_points_psia(
  api DOUBLE COMMENT 'Gravity of the stock-tank oil, degrees API',
  gas_sg DOUBLE COMMENT 'Specific gravity of the gas, air = 1',
  gor_scf_stb DOUBLE COMMENT 'Producing gas-oil ratio, scf/STB',
  temperature_degf DOUBLE COMMENT 'Temperature, degrees F'
)
RETURNS DOUBLE
LANGUAGE PYTHON
DETERMINISTIC
COMMENT 'Bubble-point pressure of a black oil, psia, by the correlation of Standing'
PARAMETER STYLE PANDAS
HANDLER 'bubble_points'
ENVIRONMENT (dependencies = '["rodlift==1.0.0"]', environment_version = '6')
AS $$
import pandas as pd
from rodlift import units
from rodlift.pvt import oil


def bubble_points(batches):
    for api, gas_sg, gor_scf_stb, temperature_degf in batches:
        pressure = oil.bubble_point_pressure(
            units.scf_per_stb_to_m3_per_m3(gor_scf_stb.to_numpy()),
            units.degf_to_k(temperature_degf.to_numpy()),
            api.to_numpy(),
            gas_sg.to_numpy(),
        )
        yield pd.Series(units.pa_to_psi(pressure))
$$
```

A query calls it as it calls the other. A job on serverless compute, on 24 December 2026
(UTC), summed each function over a table of 100,000 fluids, three times. The function of a
row took 4.6 s, this one 1.2 s, and the sum of the four columns with no function 0.9 s:
each is the median of its three runs. On the first 1,000 rows, the two functions gave the
same numbers to the last digit. The first query that called a function took 21 s.

## The server for AI assistants, as an app

The [server for AI assistants](mcp.md#over-http) keeps nothing between two calls and can
leave it to a gateway to ask who calls, which [Databricks Apps](https://docs.databricks.com/aws/en/dev-tools/databricks-apps/)
does. Two files in a folder are the app. `requirements.txt`:

```text
rodlift-mcp==1.1.0
```

`app.yaml`:

```yaml
command: ['rodlift-mcp', '--http', '--host', '0.0.0.0', '--allow-host', '*', '--no-token']
```

The app was run on the same day, with a build of rodlift 1.1 from before its release. A
client listed the tools, and a call of `fluid_properties` took 0.2 s. `--allow-host '*'`
is needed because the platform calls the server by a name of its own: with the public
name of the app instead, every call was refused.

- **Give the app a name that begins with `mcp-`**, by which the platform knows it for a
  server of tools. It answers at the address of the app followed by `/mcp`.
- **The platform asks who calls.** A caller needs the permission *CAN USE* on the app and a
  token of OAuth; a request without one has status 401. The server asks for no token of its
  own, and does not learn who it was.
- **An app is paid for while it runs**, whether anybody calls it or not.
