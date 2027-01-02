---
description: >-
  O rodlift no Databricks: todos os poços de uma tabela no Spark, um cálculo como função
  do Unity Catalog, e o servidor para assistentes de IA como um app.
---

# O rodlift no Databricks

O rodlift é um pacote Python com uma dependência, o NumPy, e um cálculo não guarda nada
entre duas chamadas. Ele roda onde o Databricks roda Python: em computação serverless, nos
workers do Apache Spark, dentro de uma função do Unity Catalog e atrás de um app. Esta
página mostra três modos de usá-lo lá, com o que foi medido em cada um:

- [um cálculo para cada linha de uma tabela](#todos-os-pocos-de-uma-tabela), em um
  notebook ou em um job;
- [um cálculo como função do Unity Catalog](#um-calculo-no-catalogo), para quem escreve
  SQL, e para um agente que pode chamar funções;
- [o servidor para assistentes de IA](#o-servidor-para-assistentes-de-ia-como-um-app), como
  um app.

O rodlift não precisa de nada disso, e não instala nada disso.

## O que foi rodado

| | Como rodou em 23 de dezembro de 2026 |
| --- | --- |
| Workspace | Azure Databricks, nível Premium |
| Computação | Serverless, com a versão 6 do ambiente: Python 3.12.3, pandas 2.3.3, Spark 4.2.0 |
| rodlift | 1.0.0, do PyPI |

Um tempo desta página é o de uma execução naquele dia, e a plataforma não promete nenhum
deles. Onde um recurso estava em *preview* naquela data, a página diz.

## Todos os poços de uma tabela

O código de [Uma tabela de poços](tables.md#no-spark) roda em um notebook como está, depois
de uma linha a mais, ou com o mesmo pacote no painel *Environment* do notebook. Diga a
versão, para que uma tabela calculada de novo no ano que vem tenha os mesmos números:

```text
%pip install rodlift==1.0.0
```

**Meça antes de calcular um campo.** No workspace, 120 poços levaram 72 s, com 16 partições
e com 64. Os primeiros 30 s foram a partida. Depois, uns dez poços rodaram por vez, e cada
um levou 6 s, o dobro do tempo de um poço sozinho.

## Um cálculo no catálogo

Uma [função Python do Unity Catalog](https://docs.databricks.com/aws/en/udf/unity-catalog) dá um cálculo a quem
escreve SQL, e a um agente que pode chamar funções. O catálogo diz quem pode rodá-la
(`GRANT EXECUTE`), e a cláusula `ENVIRONMENT` dela instala o rodlift só para a função:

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
- **Em um SQL warehouse serverless, um pacote da internet precisa de um recurso que estava
  em *Public Preview* naquela data**: *Enable networking for isolated workloads in
  Serverless SQL Warehouses* ([documentação da plataforma](https://docs.databricks.com/aws/en/udf/unity-catalog#custom-dependencies)).
  As funções desta página rodaram em um notebook em computação serverless, que não precisa
  dele.

Para uma tabela, a função responde com um status, os avisos e o erro, como faz a
`flowing_points` de [Uma tabela de poços](tables.md#todos-os-pocos-aconteca-o-que-acontecer-com-um):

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

Ela dá aos cinco poços daquela página as cinco respostas de `flowing_points`. No
workspace ela foi executada sem `searched`, que é mais novo.

### Um lote de linhas por vez

As funções acima calculam uma linha a cada chamada. O catálogo também aceita uma
[função em lote](https://docs.databricks.com/aws/en/udf/python-batch-udf), cujo *handler*
recebe as linhas em lotes, com uma `Series` do pandas para cada parâmetro. As funções do
rodlift aceitam arrays, de modo que um lote é um cálculo só:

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

Uma consulta a chama como chama a outra. Um job em computação serverless, em 24 de dezembro
de 2026 (UTC), somou cada função sobre uma tabela de 100.000 fluidos, três vezes. A função
de uma linha levou 4,6 s, esta 1,2 s, e a soma das quatro colunas sem função alguma 0,9 s:
cada tempo é a mediana das suas três rodadas. Nas primeiras 1.000 linhas, as duas funções
deram os mesmos números até o último dígito. A primeira consulta que chamou uma função
levou 21 s.

## O servidor para assistentes de IA, como um app

O [servidor para assistentes de IA](mcp.md#por-http) não guarda nada entre duas chamadas e
pode deixar que um gateway pergunte quem chama, o que o [Databricks Apps](https://docs.databricks.com/aws/en/dev-tools/databricks-apps/)
faz. Dois arquivos em uma pasta são o app. O `requirements.txt`:

```text
rodlift-mcp==1.1.0
```

O `app.yaml`:

```yaml
command: ['rodlift-mcp', '--http', '--host', '0.0.0.0', '--allow-host', '*', '--no-token']
```

O app rodou no mesmo dia, com uma versão do rodlift 1.1 anterior ao lançamento. Um cliente
listou as ferramentas, e uma chamada de `fluid_properties` levou 0,2 s. `--allow-host '*'`
é necessário porque a plataforma chama o servidor por um nome só dela: com o nome público
do app no lugar dele, toda chamada foi recusada.

- **Dê ao app um nome que comece com `mcp-`**, pelo qual a plataforma sabe que ele é um
  servidor de ferramentas. Ele responde no endereço do app seguido de `/mcp`.
- **A plataforma pergunta quem chama.** Quem chama precisa da permissão *CAN USE* no app e
  de um token de OAuth; um pedido sem ele tem o status 401. O servidor não pede um token
  próprio, e não fica sabendo quem foi.
- **Um app é pago enquanto está ligado**, quer alguém o chame ou não.
