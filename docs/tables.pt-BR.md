# Uma tabela de poços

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
linha um status, e guarda em duas colunas o que o rodlift diz dela: os avisos do resultado,
e o erro no lugar de um resultado.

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

que imprime

```text
well  status  rate_bpd  pressure_psia
 A-1      ok     345.0         1362.0
 A-2 no_flow       0.0         1305.0
 A-3      ok     363.0         1311.0
 A-4   error       NaN            NaN
```

- **A-1** é surgente. **A-2** não é: em qualquer vazão, a coluna de produção pede mais
  pressão do que o reservatório dá. Isso é um resultado, com um status próprio e vazão
  zero.
- **A-3** tem um resultado e um aviso. O gás dele é mais leve que o metano, e assim é
  provável que a sua densidade relativa tenha sido digitada errada.
- **A-4** não tem resultado. A pressão do teste está acima da do reservatório, e a coluna
  `error` diz isso.

```python
print(points["warnings"][2])
print(points["error"][3])
```

que imprime

```text
the hydrocarbon part of the gas has a specific gravity of 0.5, below that of methane (0.554), the lightest hydrocarbon: its pseudo-critical properties are extrapolated. gas_sg is the specific gravity of the whole gas, with its non-hydrocarbon components
the test pressure must be at least 0 and below the reservoir pressure
```

Quatro coisas tornam isso seguro em uma tabela que ninguém leu linha por linha:

- **Leia `status` antes dos números.** A vazão de um poço com outro status que não `ok`
  não é para somar.
- **Só os erros do rodlift são capturados.** Outra exceção é um defeito do código, e deve
  parar o trabalho. Um valor que falta é um erro do rodlift: `gor must be finite`.
- **Os avisos são guardados, não silenciados.** O Python mostra um aviso uma vez para cada
  lugar do código, e assim uma tabela de mil poços imprimiria o primeiro e perderia os
  outros.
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

## No Databricks

O código acima precisa de uma linha a mais em um notebook, ou do mesmo pacote no painel
*Environment* dele. Diga a versão, para que uma tabela calculada de novo no ano que vem
tenha os mesmos números:

```text
%pip install rodlift==1.0.0
```

O que segue rodou lá em 23 de dezembro de 2026, em computação serverless com a versão 6 do
ambiente: Python 3.12.3, pandas 2.3.3, Spark 4.2.0 e rodlift 1.0.0.

**Meça antes de calcular um campo.** Lá, 120 poços levaram 72 s, com 16 partições e com 64.
Os primeiros 30 s foram a partida. Depois, uns dez poços rodaram por vez, e cada um levou
6 s, o dobro do tempo de um poço sozinho.

### Um cálculo no catálogo

Uma função do Unity Catalog dá um cálculo a quem escreve SQL, e a um agente que pode chamar
funções. O catálogo diz quem pode rodá-la (`GRANT EXECUTE`), e o rodlift é instalado só para
a função:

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

- **Os nomes e os comentários dizem as unidades.** São tudo o que um agente lê antes de
  chamar.
- **Um número digitado em uma consulta precisa do seu `D`**, e uma coluna, do tipo `DOUBLE`.
  O SQL toma `340.0` por um `DECIMAL`, que pode chegar à função como está, e o rodlift o
  recusa: `must be a number or an array of numbers`. `CAST(gor AS DOUBLE)` converte uma
  coluna.
- **Uma recusa interrompe a consulta inteira.** Basta uma linha com um número impossível ou que
  falta. Isso é certo para um número que alguém digitou, e errado para uma tabela.
- **Um SQL warehouse serverless precisa de um recurso que estava em *public preview* naquela
  data** para instalar um pacote da internet: *Enable networking for isolated workloads in
  Serverless SQL Warehouses* ([documentação da plataforma](https://docs.databricks.com/aws/en/udf/unity-catalog#custom-dependencies)). Estas
  funções rodaram em um notebook, que não precisa dele.

Para uma tabela, a função responde com um status, os avisos e o erro, como faz
`flowing_points`:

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

Ela dá aos quatro poços desta página as quatro respostas de `flowing_points`.

### O servidor para assistentes de IA, como um app

O [servidor para assistentes de IA](mcp.md#por-http) não guarda nada entre duas chamadas e
pode deixar que um gateway pergunte quem chama, o que uma plataforma dessas faz. Dois
arquivos em uma pasta são o app. O `requirements.txt`:

```text
rodlift-mcp==1.1.0
```

O `app.yaml`:

```yaml
command: ['rodlift-mcp', '--http', '--host', '0.0.0.0', '--allow-host', '*', '--no-token']
```

Este app rodou lá em 23 de dezembro de 2026, com uma versão do rodlift 1.1 anterior ao
lançamento. Um cliente listou as ferramentas, e uma chamada de `fluid_properties` levou
0,2 s. `--allow-host '*'` é necessário porque a plataforma chama o servidor por um nome só
dela: com o nome público do app no lugar dele, toda chamada foi recusada.

- **Dê ao app um nome que comece com `mcp-`**, pelo qual a plataforma sabe que ele é um
  servidor de ferramentas. Ele responde no endereço do app seguido de `/mcp`.
- **A plataforma pergunta quem chama.** Quem chama precisa da permissão *CAN USE* no app e
  de um token de OAuth; um pedido sem ele tem o status 401. O servidor não pede um token
  próprio, e não fica sabendo quem foi.
- **Um app é pago enquanto está ligado**, quer alguém o chame ou não.
