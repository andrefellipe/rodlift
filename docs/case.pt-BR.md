---
description: >-
  Um poço como dados: um arquivo TOML ou JSON com a unidade ao lado do número, que o
  rodlift lê para os seus objetos, verifica e escreve de volta.
---

# Arquivos de caso: um poço como dados

O código em Python descreve um poço com objetos: um `BlackOil`, um `Pipe`, um
`RodPumpSystem`. Um programa que lê o poço de um arquivo, um notebook que guarda o poço
ao lado dos seus resultados e um serviço que recebe um poço de outro programa precisam
do mesmo poço como dados. Um *caso* é isso: as partes de um poço como um dicionário, em
TOML ou em JSON, com os nomes que as classes têm. As classes constroem e verificam o que
é lido, de modo que um caso dá os números que o mesmo poço dá em Python.

## Um caso

O poço de [Primeiros passos](getting-started.md), como ele está anos depois, com o seu
bombeio mecânico, em um arquivo:

```toml title="well.toml"
format_version = 1

[fluid]
api = 30.0
gas_sg = 0.7
gor = 60.0                # m3/m3: um número sozinho está na unidade SI do seu campo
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
sections = [              # a seção de cima vem primeiro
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

`load` lê o arquivo. As partes do caso são os objetos que *Primeiros passos* constrói, e
os cálculos as recebem como recebem aqueles:

```python
from rodlift import units
from rodlift.case import load
from rodlift.nodal import rod_pump_operating_point

case = load("well.toml")
case.fluid.water_cut                     # 0.4: uma fração, a unidade do campo
case.well.bottomhole_temperature         # K (cerca de 343.15)
case.well.pipe.sections[0].diameter      # m (cerca de 0.0620014)
case.rod_pump.motion.stroke_length       # curso da haste polida, m (cerca de 2.24)

well = case.need("well")
op = rod_pump_operating_point(
    case.need("inflow"), case.need("rod_pump"),
    wellhead_pressure=well.wellhead_pressure,
    pump_temperature=well.bottomhole_temperature,
    surface_temperature=well.surface_temperature,
    damping_viscosity=0.005,             # Pa·s, para o amortecimento entre hastes e fluido
    plunger_clearance=0.004 * units.INCH, plunger_length=48 * units.INCH,
)
op.status                                # "ok"
op.rate / units.M3_PER_DAY               # m³/d (cerca de 21.4)
op.intake_pressure / 1e6                 # MPa (cerca de 4.6)
op.pump.peak_polished_rod_load / 1e3     # kN (cerca de 54)
```

São os números daquela página. `loads(text, "toml")` e `loads(text, "json")` leem um
texto, e `Case.from_dict(data)` lê um dicionário que outro programa já interpretou.

Um caso tem cinco partes, todas opcionais:

| Parte | Classe | O que ela descreve |
|---|---|---|
| `fluid` | [`BlackOil`][rodlift.pvt.BlackOil] | O fluido produzido |
| `well` | [`Well`][rodlift.case.Well] | O tubo do fundo do poço até a cabeça, as temperaturas nas suas duas extremidades e a pressão na cabeça do poço |
| `inflow` | [`LinearIPR`][rodlift.inflow.LinearIPR], [`VogelIPR`][rodlift.inflow.VogelIPR], [`FetkovichIPR`][rodlift.inflow.FetkovichIPR], [`WigginsIPR`][rodlift.inflow.WigginsIPR] ou [`CompositeIPR`][rodlift.inflow.CompositeIPR] | O que o reservatório entrega |
| `rod_pump` | [`RodPumpSystem`][rodlift.rodpump.RodPumpSystem] | A coluna de hastes, a coluna de produção, a bomba e a unidade de bombeio, ou o movimento da haste polida |
| `options` | [`SimulationOptions`][rodlift.rodpump.SimulationOptions] | As escolhas numéricas da simulação do bombeio mecânico |

- **As chaves de uma parte são os campos da sua classe**, com o significado, a unidade e
  o valor padrão que a [referência da API](api/case.md) dá para cada um. Uma chave que
  não é um campo é recusada.
- **Um cálculo toma do caso as partes de que precisa.** `case.fluid` é `None` em um caso sem
  fluido. `case.need("well")` devolve a parte, ou levanta `InvalidInputError` em um caso
  que não a tem: com `by="a pressure traverse"` a mensagem é `the case has no well,
  which a pressure traverse needs`.
- **O bombeio mecânico bombeia o fluido do caso.** Nos dados, `rod_pump` não tem um `fluid`
  próprio, e um caso com bombeio mecânico tem um fluido.
- **Um caso guarda dados, e nenhum cálculo.** *Primeiros passos* calcula o ponto de
  bolha da curva de influxo a partir do fluido,
  `fluid.bubble_point(RESERVOIR_TEMPERATURE)`. Em um caso ele é um número: 12,233 MPa
  aqui.

## Os números e as suas unidades

Um número sozinho está na unidade do rodlift para o seu campo, a unidade SI que a
referência da API dá: uma pressão em Pa, absoluta; uma temperatura em K; uma vazão em
m³/s. Um valor em outra unidade traz o nome da unidade, em uma de duas formas:

```python
from rodlift.pvt import BlackOil

fluid = BlackOil.from_dict(
    {
        "api": 30.0,
        "gas_sg": 0.7,
        "gor": "337 scf/STB",                         # como texto: o número, depois a unidade
        "water_cut": {"value": 40.0, "unit": "%"},    # como dicionário, para um programa
    }
)
fluid.gor         # m³/m³ (cerca de 60.02)
fluid.water_cut   # uma fração (cerca de 0.4)
```

- **As unidades são as de [`rodlift.units`](units.md#um-valor-com-o-nome-da-sua-unidade)**,
  com os mesmos nomes e a mesma conversão: `"70 degC"` em um caso é
  `units.to_si(70.0, "degC", kind="temperature")`, até o último bit.
- **Cada campo tem o seu tipo de grandeza**, e só aceita as unidades desse tipo. Um
  diâmetro em `psi` é recusado, com as unidades de comprimento na mensagem.
- **Uma pressão é absoluta.** `"150 psig"` é lido como uma pressão manométrica, à qual
  se soma uma atmosfera padrão. Um campo que é, por definição, a leitura de um
  manômetro, como as pressões do tanque de um `AirCounterbalance`, aceita as unidades de
  uma diferença de pressões: `psi` e `bar`, e não `psig`.
- **Uma lista de números aceita uma unidade para todos eles**, como em
  `pressure = { value = [2.0, 6.0, 12.0], unit = "MPa" }` para uma coluna de um
  `PVTTable`, ou uma unidade com cada número.
- **Um campo sem unidade é um número sozinho**: o grau API do óleo, uma densidade
  relativa, uma contagem. Um campo que é um número inteiro, como `cycles`, aceita `6` e
  `6.0` e recusa `6.5`, e também um número inteiro que não cabe em 64 bits.
- **Todo número é finito.** `nan` e `inf`, que o TOML tem, são recusados, e também um
  valor que se torna infinito na unidade do rodlift.
- **Um nome é um texto e uma escolha é `true` ou `false`**: `geometry = "class_i"`,
  `anchored = true`.

## Qual classe: `type`

Onde cabe uma de várias classes, `type` dá o nome da classe. A curva de influxo de um
caso é de uma de cinco, e o movimento de um bombeio mecânico é um `PumpingUnit` ou um
`SurfaceMotion`. Onde só cabe uma classe, como em `fluid`, `type` pode ser omitido.

`type` também dá o nome de um método de classe que constrói o objeto, e as chaves são
então os argumentos desse método. O caso acima descreve o seu tubo como um poço
vertical de um só diâmetro, e a sua curva de influxo por um teste de produção:

| `type` | As chaves |
|---|---|
| `Pipe.vertical_well`, `Pipe.straight` | Os argumentos de [`Pipe.vertical_well`][rodlift.traverse.geometry.Pipe.vertical_well] e de [`Pipe.straight`][rodlift.traverse.geometry.Pipe.straight] |
| `LinearIPR.from_test`, `VogelIPR.from_test`, `FetkovichIPR.from_test`, `WigginsIPR.from_test`, `CompositeIPR.from_test` | O teste de produção que dá a curva: a pressão do reservatório, uma vazão e a sua pressão de fluxo, e o que mais a classe requer |
| `FetkovichIPR.from_tests` | Vários testes, como listas |
| `SurfaceMotion.harmonic` | Um curso e uma velocidade de bombeio |

O caso guarda o objeto, e não a forma como ele foi descrito: o tubo acima é um `Pipe`
de um trecho, e é escrito como os seus trechos.

## O que é recusado

Um caso que não pode ser lido levanta `InvalidInputError`, e a mensagem começa pelo
lugar do que está errado:

```python
from pathlib import Path

from rodlift.case import loads
from rodlift.exceptions import InvalidInputError

text = Path("well.toml").read_text(encoding="utf-8")
for right, wrong in [
    ('water_cut = "40 %"', 'watercut = "40 %"'),      # uma chave que não é um campo
    ('"1.75 in"', '"1.75 psi"'),                      # uma unidade de outro tipo
    ('"0.75 in"', '"-0.75 in"'),                      # um valor que a classe recusa
    ("format_version = 1", "format_version = 2"),     # uma versão que esta versão do rodlift não conhece
]:
    try:
        loads(text.replace(right, wrong, 1), "toml")
    except InvalidInputError as error:
        print(error)
```

que imprime

```text
fluid: BlackOil has no field 'watercut': did you mean 'water_cut'? it has api, gas_sg, gor, water_cut, water_sg, y_n2, y_co2, y_h2s, separator, correlations, pour_point, viscosity_reference, viscosity_reference_kinematic and pvt_table
rod_pump.pump.plunger_diameter: its unit must be a unit of length, one of m, mm, cm, ft, in, got 'psi', which is a unit of pressure, of pressure_difference and of stress
rod_pump.rods.sections[1].diameter: rod section diameter must be positive, got -0.019049999999999997
format_version: is 2, and this release of rodlift reads the version 1: a later release wrote these data, and reads them
```

- **O leitor verifica a forma** dos dados: as chaves, o tipo de cada valor e a sua
  unidade. **A classe verifica os valores**, como faz no código em Python, e a mensagem
  dela vem depois do lugar, com o valor na unidade do rodlift.
- **Uma recusa é curta, quaisquer que sejam os dados.** O leitor escreve um valor na
  mensagem em poucas palavras: um texto longo pelas duas pontas, uma lista longa pelos
  primeiros valores. Uma mensagem que uma classe, ou o analisador de TOML, fez com mais
  de 1000 caracteres vem sem o meio.
- **`load` põe o nome do arquivo na frente**: `well.toml: fluid: BlackOil has no field
  ...`. Um texto que não é TOML ou JSON válido é recusado com a linha do que está
  errado, e também um texto JSON com uma chave escrita duas vezes, ou com `NaN` ou
  `Infinity`, e um texto com um número inteiro de mais dígitos do que o Python converte
  (4300, a menos que se diga outra coisa a ele).
- **Um aviso de uma classe chega a quem chamou**: uma temperatura de 70, que parece
  estar em °C onde se espera K, dá o `UnitsWarning` que dá no código em Python.

## Escrever um caso

Toda parte tem `to_dict()`, e o caso também. O que ele devolve são dados simples,
prontos para `json.dumps`, e lê-los de novo dá um caso igual:

```python
import json

from rodlift.case import Case

data = case.to_dict()
list(data)                                 # ["format_version", "fluid", "well", "inflow", "rod_pump"]
data["rod_pump"]["rods"]["sections"][1]    # {"length": 900.0, "diameter": 0.019049999999999997}
data["well"]["pipe"]["sections"][0]["inclination"]   # rad, para cima (cerca de 1.5708)

again = Case.from_dict(json.loads(json.dumps(data)))
again == case                              # True
```

- **Todo campo é escrito, na unidade do rodlift**: também os que ficaram com o valor
  padrão. O que foi escrito não depende dos valores padrão da versão que o lê.
- **`type` é escrito onde cabe uma de várias classes**, e é a classe: a curva de influxo
  acima é escrita como um `CompositeIPR` com o seu índice de produtividade.
- **Um caso é escrito como JSON.** A biblioteca padrão do Python lê TOML e não o
  escreve, e o rodlift não tem uma dependência para isso.
- **O que não tem descrição como dados não é escrito.** `to_dict()` levanta `TypeError`
  para uma parte que guarda um objeto de uma classe sua, como um movimento da haste
  polida ou uma curva de influxo, ou uma correlação que é dada como uma função e não
  pelo seu nome; e `ValueError` para um número que é NaN ou infinito, ou para um número
  inteiro que não cabe em 64 bits.

## Todo objeto de entrada

Um caso é feito dos objetos de entrada do rodlift, e cada um deles se lê e se escreve
da mesma maneira, com `from_dict` e `to_dict`:

```python
from rodlift.rodpump import PumpingUnit, RodString

unit = PumpingUnit.from_dict(
    {
        "geometry": "class_i",
        "a": "111 in", "c": "96.05 in", "p": "114 in",
        "r": "37 in", "k": "151.34 in", "i": "96 in",
        "strokes_per_minute": 8.0,
    }
)
unit == case.rod_pump.motion     # True

simulated = op.pump.to_dict()    # um resultado como dados
RodString.from_dict(simulated["rods"]) == case.rod_pump.rods   # True
```

Um resultado guarda as suas entradas como elas se escrevem, de modo que a coluna de
hastes e o movimento de um resultado do bombeio mecânico podem ser lidos de novo.

Alguns dos objetos não são partes de um caso, e são lidos e escritos sozinhos: uma
carta medida ([`SurfaceCard`][rodlift.case.SurfaceCard]), os contrabalanceios, as vazões
de um perfil de pressão ([`Rates`][rodlift.traverse.Rates]) e um perfil de temperatura.

## O esquema

`schema()` dá as regras de um caso como um [JSON Schema](https://json-schema.org/), para
um programa que não é o rodlift: um editor, que então completa os nomes e marca uma
chave que nenhuma classe tem; uma verificação de um arquivo antes de ele ser enviado; um
programa que preenche um caso.

```python
from rodlift.case import schema

rules = schema()
rules["$defs"]["RodSection"]["required"]    # ["length", "diameter"]
rules["$defs"]["length_unit"]["enum"]       # ["m", "mm", "cm", "ft", "in"]
_ = Path("case.schema.json").write_text(json.dumps(rules, indent=2), encoding="utf-8")
```

- **Ele diz a forma, e não as faixas**: as chaves de cada classe e quais delas são
  obrigatórias, o tipo de cada valor, as unidades de cada tipo de grandeza, os nomes que
  `type` aceita. Um diâmetro negativo é válido pelo esquema, e a classe o recusa. Tudo o
  que o rodlift lê é válido pelo esquema.
- **Cada classe tem uma definição**, em `$defs`, com as primeiras frases da sua
  documentação, e também cada método de classe e cada tipo de grandeza.
- **Um caso pode dar o nome do seu esquema** na chave `$schema`, onde alguns editores o
  procuram. O rodlift verifica que a chave contém um texto, e não lê mais nada dela.

## A versão do formato

Um caso declara a versão do seu formato, `format_version = 1`. Uma versão do rodlift lê
as versões do formato que conhece e recusa outra pelo seu número, como acima. Um campo,
uma unidade, uma classe ou um método de classe que uma versão posterior acrescenta não
muda a versão do formato: um caso que era válido continua válido.

## O que um caso não guarda

- **Os argumentos de um cálculo que não são campos de uma classe.** A viscosidade do
  amortecimento entre hastes e fluido, e a folga e o comprimento do pistão para o seu
  escorregamento, são argumentos de `rod_pump_operating_point` e de `simulate`, como no
  exemplo acima.
- **Uma carta medida e um contrabalanceio.** Eles são lidos e escritos sozinhos.
- **Resultados.** Um resultado tem `to_dict()`, e não é lido de novo.
- **Um objeto de uma classe sua**, que não tem descrição como dados.
