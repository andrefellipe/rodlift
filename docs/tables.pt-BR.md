---
description: >-
  Um cálculo do rodlift para cada poço de uma tabela: uma função das suas linhas, com o
  pandas na sua máquina e com o Spark em um cluster.
---

# Uma tabela de poços, com pandas ou Spark

Os dados de campo ficam em tabelas, com um poço ou um teste de poço em cada linha. Esta
página aplica um cálculo do rodlift a uma tabela dessas: uma função recebe as linhas e dá
uma linha de resultados para cada uma. Ela roda em uma tabela do pandas na sua máquina, e
em muitas máquinas com o [Apache Spark](https://spark.apache.org/). Uma linha que falha não
para as outras.

O rodlift não precisa do pandas nem do Spark, e não os instala.

## Um poço, a partir de uma linha

A tabela tem as unidades de campo, que os nomes das colunas dizem:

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

O rodlift recebe unidades do SI. As [conversões](units.md) recebem colunas inteiras, e
assim a tabela é convertida uma vez, antes de qualquer cálculo:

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

O cálculo de uma linha é o de [um poço surgente](getting-started.md#3-o-poco-surgente), e nada sabe de
tabelas:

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

## Todos os poços, aconteça o que acontecer com um

Na tabela de um campo, algumas linhas estão erradas. A função sobre a tabela dá a cada
linha um status, e guarda em duas colunas o que o rodlift diz dela: os avisos, com o que
a busca do ponto de operação informou, e o erro no lugar de um resultado.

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

que imprime

```text
well            status  rate_bpd  pressure_psia
 A-1                ok     345.0         1362.0
 A-2           no_flow       0.0         1305.0
 A-3                ok     363.0         1311.0
 A-4             error       NaN            NaN
 A-5 outflow_undefined       NaN            NaN
```

- **A-1** é surgente. **A-2** não é: em qualquer vazão, a coluna de produção pede mais
  pressão do que o reservatório dá. Isso é um resultado, com um status próprio e vazão
  zero.
- **A-3** tem um resultado e um aviso. O gás dele é mais leve que o metano, e assim é
  provável que a sua densidade relativa tenha sido digitada errada.
- **A-4** não tem resultado. A pressão do teste está acima da do reservatório, e a coluna
  `error` diz isso.
- **A-5** tem um status e não tem vazão. O teste dele tem os 133.225 bbl de um ano
  inteiro na coluna de uma vazão por dia. A busca parou onde o escoamento na coluna de
  produção é crítico, e o último texto da sua coluna `warnings` pergunta pela unidade.

```python
print(points["warnings"][2])
print(points["error"][3])
print(points["warnings"][4].splitlines()[-1])
```

que imprime

```text
the hydrocarbon part of the gas has a specific gravity of 0.5, below that of methane (0.554), the lightest hydrocarbon: its pseudo-critical properties are extrapolated. gas_sg is the specific gravity of the whole gas, with its non-hydrocarbon components
the test pressure must be at least 0 and below the reservoir pressure
the maximum rate of the inflow, 0.4173 m³/s, is a liquid velocity of 138 m/s in the widest section of the pipe, and the search goes through the rates up to it; rodlift expects rates in m³/s (was the inflow given in m³/d or bbl/d?)
```

Quatro coisas tornam isso seguro em uma tabela que ninguém leu linha por linha:

- **Leia `status` antes dos números.** A vazão de um poço com outro status que não `ok`
  não é para somar.
- **Só os erros do rodlift são capturados.** Outra exceção é um defeito do código, e deve
  parar o trabalho. Um valor que falta é um erro do rodlift: `gor must be finite`.
- **Os avisos são guardados, não silenciados.** O Python mostra um aviso uma vez para cada
  lugar do código, e assim uma tabela de mil poços imprimiria o primeiro e perderia os
  outros. O que uma busca informa não é emitido: está em `diagnostics` do resultado, e
  diz respeito também a um poço com o status `ok`, cuja própria vazão pode estar fora da
  faixa de um método.
- **Toda linha tem todas as colunas.** `dict.fromkeys` põe `None` onde uma linha não tem o
  que dizer. Sem isso, uma coluna de texto que nenhuma linha preenche guarda números (NaN),
  e o Spark a recusa.

## No Spark

O [`mapInPandas`](https://spark.apache.org/docs/latest/api/python/reference/pyspark.sql/api/pyspark.sql.DataFrame.mapInPandas.html)
dá a uma função as linhas de uma tabela do Spark como uma série de tabelas do pandas, nas
máquinas que as guardam, e recebe de volta uma série de tabelas do pandas:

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

**Veja quanto tempo leva uma linha.** Um ponto de operação são umas sessenta marchas de
pressão, cerca de um segundo para um poço desta página em um laptop. Disso seguem duas
coisas:

- O Spark dá a uma função 10.000 linhas por vez, o que seriam horas de trabalho antes do
  primeiro resultado. `in_pieces` devolve os resultados a cada 50 linhas.
- Uma tabela pequena fica em uma só partição, e uma máquina faria todo o trabalho.
  `repartition` distribui os poços: use um número de partições que seja algumas vezes o de
  processadores.

Um cálculo sem busca, como as propriedades de um fluido ou a vazão de uma
[relação de influxo](api/inflow.md), leva menos de um milésimo disso.

[O rodlift no Databricks](databricks.md) tem o que este código mediu em computação
serverless, um cálculo como função do Unity Catalog, e o servidor para assistentes de IA
como um app.
