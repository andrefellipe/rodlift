---
description: >-
  A calculation of rodlift for every well of a table: one function of its rows, with
  pandas on your machine and with Spark on a cluster.
---

# A table of wells, with pandas or Spark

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
        "well": ["A-1", "A-2", "A-3", "A-4", "A-5"],
        "api": [30.0, 30.0, 30.0, 30.0, 30.0],
        "gas_sg": [0.70, 0.70, 0.50, 0.70, 0.70],
        "gor_scf_stb": [340.0, 340.0, 340.0, 340.0, 340.0],
        "water_cut": [0.10, 0.40, 0.10, 0.10, 0.10],
        "depth_ft": [4900.0, 4900.0, 4900.0, 4900.0, 4900.0],
        "tubing_in": [2.441, 2.441, 2.441, 2.441, 2.441],
        "bottom_degf": [158.0, 158.0, 158.0, 158.0, 158.0],
        "surface_degf": [77.0, 77.0, 77.0, 77.0, 77.0],
        "wellhead_psia": [72.5, 72.5, 72.5, 72.5, 72.5],
        "reservoir_psia": [2175.0, 1305.0, 2175.0, 2175.0, 2175.0],
        "test_bpd": [365.0, 126.0, 365.0, 365.0, 133225.0],
        "test_psia": [1305.0, 725.0, 1305.0, 2300.0, 1305.0],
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
status, and keeps in two columns what rodlift says of it: the warnings, with what the
search of the operating point reported, and the error in the place of a result.

```python
import warnings

from rodlift.exceptions import RodliftError, RodliftWarning

RESULTS = ["well", "status", "rate", "pressure", "warnings", "error"]


def flowing_points(wells):
    """A row of results for each row of ``wells``, in SI units."""
    rows = []
    for well in wells.itertuples(index=False):
        row = dict.fromkeys(RESULTS) | {"well": well.well, "status": "error"}
        searched = []
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", RodliftWarning)
            try:
                point = flowing_point(well)
            except RodliftError as error:
                row["error"] = str(error)
            else:
                row |= {"status": point.status, "rate": point.rate, "pressure": point.pressure}
                searched = [each.message for each in point.diagnostics]
        texts = [str(each.message) for each in caught] + searched
        row["warnings"] = "\n".join(dict.fromkeys(texts)) or None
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
well            status  rate_bpd  pressure_psia
 A-1                ok     345.0         1362.0
 A-2           no_flow       0.0         1305.0
 A-3                ok     363.0         1311.0
 A-4             error       NaN            NaN
 A-5 outflow_undefined       NaN            NaN
```

- **A-1** flows. **A-2** does not: at any rate, the tubing needs more pressure than the
  reservoir gives. That is a result, with its own status and a rate of zero.
- **A-3** has a result and a warning. Its gas is lighter than methane, so its gravity was
  probably typed wrong.
- **A-4** has no result. The pressure of its test is above that of its reservoir, and the
  column `error` says so.
- **A-5** has a status and no rate. Its test has the 133,225 bbl of a whole year in the
  column of a rate per day. The search stopped where the flow in the tubing is choked,
  and the last text of its column `warnings` asks about the unit.

```python
print(points["warnings"][2])
print(points["error"][3])
print(points["warnings"][4].splitlines()[-1])
```

which prints

```text
the hydrocarbon part of the gas has a specific gravity of 0.5, below that of methane (0.554), the lightest hydrocarbon: its pseudo-critical properties are extrapolated. gas_sg is the specific gravity of the whole gas, with its non-hydrocarbon components
the test pressure must be at least 0 and below the reservoir pressure
the maximum rate of the inflow, 0.4173 m³/s, is a liquid velocity of 138 m/s in the widest section of the pipe, and the search goes through the rates up to it; rodlift expects rates in m³/s (was the inflow given in m³/d or bbl/d?)
```

Four things make this safe on a table that nobody has read row by row:

- **Read `status` before the numbers.** A rate of a well with another status than `ok` is
  not one to add up.
- **Only the errors of rodlift are caught.** Another exception is a defect of the code, and
  should stop the job. A missing value is an error of rodlift: `gor must be finite`.
- **The warnings are collected, not silenced.** Python shows a warning once for each place
  in the code, so a table of a thousand wells would print the first one and lose the
  rest. What a search reports is not issued at all: it is in the `diagnostics` of the
  result, and concerns a well with the status `ok` too, whose own rate may be outside
  the range of a method.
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

[rodlift on Databricks](databricks.md) has what this code measured on serverless compute,
a calculation as a function of Unity Catalog, and the server for AI assistants as an app.
