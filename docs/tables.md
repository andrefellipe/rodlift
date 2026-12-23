# A table of wells

Field data live in tables, with a well or a well test in each row. This page puts a
calculation of rodlift on such a table: a function takes the rows and gives a row of
results for each. It runs on a pandas table on your machine, and on many machines with
[Apache Spark](https://spark.apache.org/). A row that fails does not stop the others.

rodlift needs neither pandas nor Spark, and does not install them.

## One well, from one row

The table has the units of the field, which its columns name:

```python
import pandas as pd

table = pd.DataFrame(
    {
        "well": ["A-1", "A-2", "A-3", "A-4"],
        "api": [30.0, 30.0, 30.0, 30.0],
        "gas_sg": [0.70, 0.70, 0.50, 0.70],
        "gor_scf_stb": [340.0, 340.0, 340.0, 340.0],
        "water_cut": [0.10, 0.40, 0.10, 0.10],
        "depth_ft": [4900.0, 4900.0, 4900.0, 4900.0],
        "tubing_in": [2.441, 2.441, 2.441, 2.441],
        "bottom_degf": [158.0, 158.0, 158.0, 158.0],
        "surface_degf": [77.0, 77.0, 77.0, 77.0],
        "wellhead_psia": [72.5, 72.5, 72.5, 72.5],
        "reservoir_psia": [2175.0, 1305.0, 2175.0, 2175.0],
        "test_bpd": [365.0, 126.0, 365.0, 365.0],
        "test_psia": [1305.0, 725.0, 1305.0, 2300.0],
    }
)
```

rodlift takes SI units. The [conversions](units.md) take whole columns, so the table is
converted once, before any calculation:

```python
from rodlift import units


def in_si(table):
    """The table with the units of the field in SI units, under names without a unit."""
    return pd.DataFrame(
        {
            "well": table["well"],
            "api": table["api"],
            "gas_sg": table["gas_sg"],
            "gor": units.scf_per_stb_to_m3_per_m3(table["gor_scf_stb"]),
            "water_cut": table["water_cut"],
            "depth": units.ft_to_m(table["depth_ft"]),
            "tubing_diameter": units.in_to_m(table["tubing_in"]),
            "bottom_temperature": units.degf_to_k(table["bottom_degf"]),
            "surface_temperature": units.degf_to_k(table["surface_degf"]),
            "wellhead_pressure": units.psi_to_pa(table["wellhead_psia"]),
            "reservoir_pressure": units.psi_to_pa(table["reservoir_psia"]),
            "test_rate": units.bbl_per_day_to_m3_per_s(table["test_bpd"]),
            "test_pressure": units.psi_to_pa(table["test_psia"]),
        }
    )
```

The calculation of one row is that of
[one flowing well](getting-started.md#3-the-flowing-well), and knows nothing of tables:

```python
from rodlift.inflow import CompositeIPR
from rodlift.nodal import operating_point, tubing_outflow
from rodlift.pvt import BlackOil
from rodlift.traverse import Pipe


def flowing_point(well):
    """The rate and the flowing bottomhole pressure of a well, from its row in SI units."""
    fluid = BlackOil(
        api=well.api, gas_sg=well.gas_sg, gor=well.gor, water_cut=well.water_cut
    )
    inflow = CompositeIPR.from_test(
        well.reservoir_pressure,
        well.test_rate,
        pressure=well.test_pressure,
        bubble_point=fluid.bubble_point(well.bottom_temperature),
        water_cut=well.water_cut,
    )
    outflow = tubing_outflow(
        Pipe.vertical_well(depth=well.depth, diameter=well.tubing_diameter),
        fluid,
        wellhead_pressure=well.wellhead_pressure,
        bottomhole_temperature=well.bottom_temperature,
        surface_temperature=well.surface_temperature,
    )
    return operating_point(inflow, outflow)
```

## Every well, whatever happens to one

In a table of a field, some rows are wrong. The function on the table gives each row a
status, and keeps in two columns what rodlift says of it: the warnings of its result, and
the error in the place of a result.

```python
import warnings

from rodlift.exceptions import RodliftError, RodliftWarning

RESULTS = ["well", "status", "rate", "pressure", "warnings", "error"]


def flowing_points(wells):
    """A row of results for each row of ``wells``, in SI units."""
    rows = []
    for well in wells.itertuples(index=False):
        row = dict.fromkeys(RESULTS) | {"well": well.well, "status": "error"}
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", RodliftWarning)
            try:
                point = flowing_point(well)
            except RodliftError as error:
                row["error"] = str(error)
            else:
                row |= {"status": point.status, "rate": point.rate, "pressure": point.pressure}
        row["warnings"] = "\n".join(dict.fromkeys(str(each.message) for each in caught)) or None
        rows.append(row)
    return pd.DataFrame(rows, columns=RESULTS)


points = flowing_points(in_si(table))
in_field_units = pd.DataFrame(
    {
        "well": points["well"],
        "status": points["status"],
        "rate_bpd": units.m3_per_s_to_bbl_per_day(points["rate"]).round(0),
        "pressure_psia": units.pa_to_psi(points["pressure"]).round(0),
    }
)
print(in_field_units.to_string(index=False))
```

which prints

```text
well  status  rate_bpd  pressure_psia
 A-1      ok     345.0         1362.0
 A-2 no_flow       0.0         1305.0
 A-3      ok     363.0         1311.0
 A-4   error       NaN            NaN
```

- **A-1** flows. **A-2** does not: at any rate, the tubing needs more pressure than the
  reservoir gives. That is a result, with its own status and a rate of zero.
- **A-3** has a result and a warning. Its gas is lighter than methane, so its gravity was
  probably typed wrong.
- **A-4** has no result. The pressure of its test is above that of its reservoir, and the
  column `error` says so.

```python
print(points["warnings"][2])
print(points["error"][3])
```

which prints

```text
the hydrocarbon part of the gas has a specific gravity of 0.5, below that of methane (0.554), the lightest hydrocarbon: its pseudo-critical properties are extrapolated. gas_sg is the specific gravity of the whole gas, with its non-hydrocarbon components
the test pressure must be at least 0 and below the reservoir pressure
```

Four things make this safe on a table that nobody has read row by row:

- **Read `status` before the numbers.** A rate of a well with another status than `ok` is
  not one to add up.
- **Only the errors of rodlift are caught.** Another exception is a defect of the code, and
  should stop the job. A missing value is an error of rodlift: `gor must be finite`.
- **The warnings are collected, not silenced.** Python shows a warning once for each place
  in the code, so a table of a thousand wells would print the first one and lose the rest.
- **Every row has every column.** `dict.fromkeys` puts `None` where a row has nothing to
  say. Without it, a column of text that no row fills holds numbers (NaN), and Spark
  refuses it.

## On Spark

[`mapInPandas`](https://spark.apache.org/docs/latest/api/python/reference/pyspark.sql/api/pyspark.sql.DataFrame.mapInPandas.html)
gives a function the rows of a Spark table as a series of pandas tables, on the machines
that hold them, and takes a series of pandas tables back:

<!-- skip-test -->
```python
def in_pieces(batches):
    for batch in batches:
        for first in range(0, len(batch), 50):
            yield flowing_points(in_si(batch.iloc[first : first + 50]))


schema = (
    "well string, status string, rate double, pressure double, warnings string, error string"
)
wells = spark.createDataFrame(table)  # or spark.read.table("catalog.schema.wells")
points = wells.repartition(64).mapInPandas(in_pieces, schema=schema)
points.write.saveAsTable("catalog.schema.flowing_points")
```

**Mind how long a row takes.** An operating point is some sixty pressure traverses, about
one second for a well of this page on a laptop. Two things follow:

- Spark gives a function 10,000 rows at a time, which would be hours of work before the
  first result. `in_pieces` gives its results back every 50 rows.
- A small table sits in one partition, and one machine would do all the work.
  `repartition` spreads the wells: take a number of partitions that is some times that of
  the processors.

A calculation without a search, such as the properties of a fluid or the rate of an
[inflow relationship](api/inflow.md), takes less than a thousandth of that.

## On Databricks

The code above needs one line more in a notebook, or the same package in its *Environment*
pane. Give the version, so that a table computed again next year has the same numbers:

```text
%pip install rodlift==1.0.0
```

What follows was run there on 23 December 2026, on serverless compute with version 6 of
the environment: Python 3.12.3, pandas 2.3.3, Spark 4.2.0 and rodlift 1.0.0.

**Measure before you compute a field.** There, 120 wells took 72 s, with 16 partitions and
with 64. The first 30 s were the start. Some ten wells then ran at a time, and each took
6 s, twice the time of a well alone.

### A calculation in the catalog

A function of Unity Catalog gives a calculation to whoever writes SQL, and to an agent that
may call functions. The catalog says who may run it (`GRANT EXECUTE`), and rodlift is
installed for the function alone:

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
- **A serverless SQL warehouse needs a feature that was in public preview on that date** to
  install a package from the internet: *Enable networking for isolated workloads in
  Serverless SQL Warehouses* ([documentation of the platform](https://docs.databricks.com/aws/en/udf/unity-catalog#custom-dependencies)).
  These functions were run from a notebook, which does not need it.

For a table, the function answers with a status, the warnings and the error, as
`flowing_points` does:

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
    point = operating_point(inflow, outflow)
    return {
        "status": point.status,
        "rate_bpd": float(units.m3_per_s_to_bbl_per_day(point.rate)),
        "pressure_psia": float(units.pa_to_psi(point.pressure)),
    }


row = dict.fromkeys(["status", "rate_bpd", "pressure_psia", "warnings", "error"])
with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always", RodliftWarning)
    try:
        row |= compute()
    except RodliftError as error:
        row |= {"status": "error", "error": str(error)}
row["warnings"] = "\n".join(dict.fromkeys(str(each.message) for each in caught)) or None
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

It gives the four wells of this page the four answers of `flowing_points`.

### The server for AI assistants, as an app

The [server for AI assistants](mcp.md#over-http) keeps nothing between two calls and can
leave it to a gateway to ask who calls, which such a platform does. Two files in a folder
are the app. `requirements.txt`:

```text
rodlift-mcp==1.1.0
```

`app.yaml`:

```yaml
command: ['rodlift-mcp', '--http', '--host', '0.0.0.0', '--allow-host', '*', '--no-token']
```

This app was run there on 23 December 2026, with a build of rodlift 1.1 from before its
release. A client listed the tools, and a call of `fluid_properties` took 0.2 s.
`--allow-host '*'` is needed because the platform calls the server by a name of its own:
with the public name of the app instead, every call was refused.

- **Give the app a name that begins with `mcp-`**, by which the platform knows it for a
  server of tools. It answers at the address of the app followed by `/mcp`.
- **The platform asks who calls.** A caller needs the permission *CAN USE* on the app and a
  token of OAuth; a request without one has status 401. The server asks for no token of its
  own, and does not learn who it was.
- **An app is paid for while it runs**, whether anybody calls it or not.
