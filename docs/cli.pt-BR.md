# O rodlift pela linha de comando

`pip install rodlift` instala um programa ao lado da biblioteca: `rodlift`. Um poço
entra como um arquivo, e um resultado sai como uma tabela curta para ler ou como JSON
para passar adiante, sem Python a escrever em volta. O programa serve a um engenheiro em
um terminal, a um script em outra linguagem, a uma tarefa agendada e a um agente de IA
que tem um shell, a quem [uma skill](skill.md) ensina a usá-lo. Um assistente que não tem um
recebe cálculos como ferramentas do [servidor do rodlift](mcp.md).

```bash
pip install rodlift
rodlift --help
```

`python -m rodlift` executa o mesmo programa com o Python em que o rodlift está
instalado, e `rodlift --version` escreve a versão. Todo comando tem `--help`, que termina
com um exemplo, e a [referência do programa](api/cli.md) (em inglês) lista os comandos
com os seus argumentos.

## O poço como um arquivo

Um comando lê o seu poço de um *caso*: um arquivo TOML ou JSON com o fluido, o poço, a
curva de influxo e o bombeio mecânico. Este é o poço de
[Primeiros passos](getting-started.md) como ele está anos depois, com o seu bombeio
mecânico, no arquivo de [Um poço como dados](case.md), que descreve o formato:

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

`rodlift case check` lê o arquivo como todo comando o lê, e diz quais partes o caso tem:

```console
$ rodlift case check well.toml
valid: the case has fluid, well, inflow and rod_pump
```

Um arquivo que não é um caso é recusado em uma linha, que começa pelo lugar do que está
errado. Neste arquivo um nome está escrito errado:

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

## O fluido em um estado

`rodlift fluid` dá as propriedades do fluido de um caso em uma pressão e uma
temperatura. Uma grandeza de uma opção traz a sua unidade, uma das
[unidades que o rodlift lê pelo nome](units.md#um-valor-com-o-nome-da-sua-unidade):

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

O óleo do arquivo é o óleo de *Primeiros passos*, e estes são os números do seu primeiro
passo: um ponto de bolha de 12,2 MPa e, a 15 MPa e 70 °C, um fator volume de formação do
óleo de 1,18 e uma viscosidade do óleo de 1,33 mPa·s. Os nomes são os campos de
[`FluidProperties`][rodlift.pvt.FluidProperties], onde a referência diz o que é cada um.
Em `methods` estão as correlações do fluido do caso. Um número que não tem valor no
estado é escrito `-`: a compressibilidade de um óleo abaixo do seu ponto de bolha é um
deles.

- **Uma pressão é absoluta**, como em todo o rodlift. Uma pressão manométrica é escrita
  com uma unidade manométrica, como em `--pressure "2000 psig"`.
- **Um valor que começa com um sinal de menos** é escrito com um espaço antes da sua
  unidade, `--temperature "-5 degC"`, ou depois de um sinal de igual,
  `--temperature=-5degC`.
- **Um número sozinho é recusado.** O programa não adivinha a unidade de
  `--pressure 150`.

## As unidades do resultado

Um resultado é escrito em unidades SI, que são as da biblioteca. `--units field` o
escreve em unidades de campo, e `kind=unit` dá a unidade de um tipo de grandeza, com
vírgulas entre os itens:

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

Os tipos de grandeza, e as unidades de cada um, são os da tabela de
[Unidades](units.md#um-valor-com-o-nome-da-sua-unidade).
`--units pressure=MPa,temperature=degC` muda esses dois tipos e mantém o SI nos outros.

## JSON para outro programa

Com `--json` um comando escreve um objeto JSON, em uma linha da saída padrão. Aqui
`python -m json.tool` o escreve em várias linhas:

```console
$ rodlift convert "2500 psi" --to MPa --json | python -m json.tool
{
    "rodlift": "1.1.0",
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

Todo comando escreve as mesmas chaves:

| Chave | O que ela guarda |
|---|---|
| `rodlift` | A versão do rodlift que calculou o resultado |
| `format_version` | A versão do formato dos dados, que é a de um [caso](case.md#a-versao-do-formato) |
| `command` | O comando |
| `status` | `"ok"`, ou o motivo pelo qual o cálculo não dá um resultado, ou dá só uma parte dele. Com um status que não é `"ok"`, uma chave `message` vem depois dele e diz o motivo em palavras |
| `inputs` | O que foi pedido ao comando, nas unidades do resultado. Uma grandeza que foi dada nessa mesma unidade tem o número que foi dado |
| `methods` | Os métodos que o cálculo usou, pelos seus nomes |
| `result` | O resultado. Uma grandeza é o seu `value` e a sua `unit`; um número sem unidade, como um fator volume de formação, é o número sozinho; um número sem valor é `null` |
| `warnings` | O que a biblioteca disse sobre o resultado: a `category` e a `message` de cada aviso |

- **A saída é JSON estrito.** Ela não tem `NaN` nem `Infinity`, que muitos
  interpretadores recusam, e nenhum caractere fora do ASCII.
- **Todos os dígitos.** Os números do JSON são os que a biblioteca calculou. A tabela os
  arredonda para seis algarismos significativos.
- **As unidades do JSON** são as da tabela: `--units` muda as duas.

## Os avisos e o código de saída

O que a biblioteca diz sobre um resultado, como uma temperatura fora dos dados de uma
correlação, faz parte do resultado. Com a tabela, cada aviso é uma linha da saída de erro
padrão, depois da tabela:

```console
$ rodlift fluid well.toml --pressure "15 MPa" --temperature "10 degC"
inputs
  pressure                      1.5e+07 Pa
  temperature                   283.15 K
...
warning: CorrelationRangeWarning: Beggs-Robinson dead-oil viscosity evaluated outside 70 to 295 °F (294.3 to 419.3 K), the temperatures of its data; below them it rises steeply (thousands of Pa·s for a heavy oil at 10 °C)
```

Com `--json` os avisos estão na lista `warnings` do objeto, e nada vai para a saída de
erro padrão.

Um `RuntimeWarning` entre eles diz que a aritmética do cálculo encontrou um estouro
numérico, uma divisão por zero ou um valor inválido. Um número do resultado pode então
não ter sentido: confira primeiro os valores do caso e as suas unidades.

O código de saída diz o que aconteceu:

| Código | Significado |
|---|---|
| 0 | O resultado está escrito, e o seu status é `"ok"`. |
| 1 | O cálculo foi feito, e o status do seu resultado é outro. O resultado é escrito mesmo assim. |
| 2 | A entrada foi recusada: a linha de comando, um arquivo que ela nomeia (um caso que não pode ser lido, uma saída que não pode ser escrita) ou um valor que a biblioteca não aceita. Uma linha da saída de erro padrão diz por quê, depois do modo de usar o comando quando o que foi recusado é a linha de comando. |
| 3 | Não foi possível escrever na saída padrão, o `rodlift mcp` não pode atender (porque o SDK do protocolo não está instalado, por exemplo), ou o rodlift tem um defeito. Uma linha da saída de erro padrão diz qual dos casos é, e a de um defeito pede que ele seja relatado. |

Um código 1 vem com o resultado que houver. A 20 °C abaixo de zero a correlação da
viscosidade do óleo morto não tem valor, e por isso o fluido não tem propriedades:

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

Um erro é uma linha, sem traceback. `--traceback` escreve o traceback antes da linha,
para o relato de um defeito.

## Um poço surgente

Quatro comandos calculam o escoamento do poço de um caso: `rodlift inflow` dá o que o
reservatório entrega, `rodlift traverse` a pressão ao longo da coluna de produção,
`rodlift temperature` as temperaturas ao longo dela, e `rodlift nodal` a vazão com que o
poço surge. O poço de `well.toml` tem bombeio mecânico por um motivo, que
`rodlift nodal` dá:

```console
$ rodlift nodal well.toml --units pressure=MPa,liquid_rate=m3/d
status: no_flow: the well does not flow
result
  relationship                  CompositeIPR
  rate                          0 m3/d
  pressure                      9 MPa
...
$ echo $?
1
```

Um poço que não surge é um resultado, e não um erro do programa: o resultado é escrito
com o seu status, e o código de saída é 1.

Anos antes, o mesmo poço surgia. Este arquivo o tem como os primeiros passos de
*Primeiros passos* o têm, com 10 % de água e um reservatório a 15 MPa:

```toml title="flowing.toml"
format_version = 1

[fluid]
api = 30.0
gas_sg = 0.7
gor = 60.0
water_cut = "10 %"

[well]
bottomhole_temperature = "70 degC"
surface_temperature = "25 degC"
wellhead_pressure = "0.5 MPa"
pipe = { type = "Pipe.vertical_well", depth = 1500.0, diameter = "2.441 in" }

[inflow]
type = "CompositeIPR.from_test"
reservoir_pressure = "15 MPa"
rate = "58 m3/d"
pressure = "9 MPa"
bubble_point = "12.233 MPa"
water_cut = "10 %"
```

`rodlift inflow` dá a vazão que o reservatório entrega a uma pressão de fluxo no fundo
do poço, ou com `--rate` a pressão em que ele entrega uma vazão. `rodlift nodal` dá o
ponto de operação: a vazão em que a pressão da curva de influxo é a pressão que a coluna
de produção requer.

```console
$ rodlift inflow flowing.toml --pressure "12 MPa" --units pressure=MPa,liquid_rate=m3/d
inputs
  pressure             12 MPa
result
  relationship         CompositeIPR
  reservoir_pressure   15 MPa
  max_rate             98.8514 m3/d
  pressure             12 MPa
  rate                 30.7785 m3/d
methods
  inflow_relationship  CompositeIPR
$ rodlift nodal flowing.toml --units pressure=MPa,liquid_rate=m3/d
result
  relationship                  CompositeIPR
  rate                          53.9992 m3/d
  pressure                      9.48843 MPa
...
methods
  inflow_relationship           CompositeIPR
  pressure_gradient             aziz_govier_fogarasi
...
```

Estes são os números de *Primeiros passos*: 30,8 m³/d a 12 MPa de um máximo de 99, e um
poço que surge com 54,0 m³/d e 9,5 MPa no seu fundo.

`rodlift traverse` marcha ao longo do tubo do caso a partir da ponta que `--start`
indica, onde a pressão é a de `--pressure`, e dá a pressão na outra ponta. Aqui ele vai
da cabeça do poço para baixo, na vazão do ponto de operação, com outra correlação do
gradiente de pressão que não a de um perfil de pressão sem `--method`:

```console
$ rodlift traverse flowing.toml --liquid-rate "54 m3/d" --pressure "0.5 MPa" --start outlet --method hagedorn_brown_modified --units pressure=MPa
inputs
  liquid_rate                   0.000625 m3/s
  pressure                      0.5 MPa
  start                         outlet
result
  end                           inlet
  end_pressure                  6.09429 MPa
  pressure_error                2177.58 Pa
...
methods
  pressure_gradient             hagedorn_brown_modified
...
```

- **A entrada e a saída** (`inlet` e `outlet`) são as pontas do tubo no sentido do
  escoamento: o fundo de um poço e a sua cabeça. A pressão de um perfil de pressão é a
  de `--pressure`, e a pressão na cabeça do poço do caso não é usada.
- **Um método por execução.** Uma opção que indica um método tem o padrão da função que
  o comando chama: `beggs_brill` em um perfil de pressão, que também serve a dutos, e
  `aziz_govier_fogarasi` na coluna de produção de `rodlift nodal`. Um comando não
  percorre os métodos, e um segundo método é uma segunda execução: este termina em
  6,1 MPa, onde o padrão termina em 8,1.
- **`pressure_error`** é a estimativa do erro que os passos da marcha deixam na pressão,
  e não o erro da correlação.
- **Uma marcha que para antes da outra ponta** tem um status que diz por quê, como
  `below_atmospheric`. O seu `end_pressure` não tem valor, e `last_pressure` e
  `last_distance` dizem onde ela parou.
  [Resultados sem êxito](scope.md#resultados-sem-exito) lista os status de todo cálculo.

## Um poço com bombeio mecânico

Cinco comandos calculam o bombeio mecânico de um caso: `rodlift pump` dá a vazão em que
a bomba e o reservatório concordam, `rodlift simulate` o ciclo de bombeio a uma pressão
de sucção que é dada, `rodlift checks` se as hastes e a unidade de bombeio suportam esse
ciclo, `rodlift diagnose` a carta de fundo de uma carta de superfície medida, e
`rodlift unit` o movimento da unidade de bombeio. `rodlift pump` encontra a pressão de
sucção em que a vazão entregue pela bomba, descontado o escorregamento no pistão, é o
que o reservatório entrega:

```console
$ rodlift pump well.toml --damping-viscosity "5 mPa.s" --plunger-clearance "0.004 in" --plunger-length "48 in" --card-csv cards.csv --units pressure=MPa,liquid_rate=m3/d,force=kN
inputs
  damping_viscosity                 0.005 Pa.s
  plunger_clearance                 0.0001016 m
  plunger_length                    1.2192 m
  card_csv                          cards.csv
result
  relationship                      CompositeIPR
  rate                              21.4085 m3/d
  intake_pressure                   4.63756 MPa
...
  pump
    status                          ok
    peak_polished_rod_load          53.8361 kN
    minimum_polished_rod_load       28.6817 kN
    stroke_length                   2.24399 m
    strokes_per_minute              8 1/min
    pump_stroke                     2.11751 m
...
    discharge_pressure              11.7738 MPa
...
methods
  inflow_relationship               CompositeIPR
  pressure_gradient                 aziz_govier_fogarasi
  plunger_slippage                  patterson_2007
...
the cards are written to cards.csv
```

Estes são os números de *Primeiros passos*: 21,4 m³/d a uma pressão de sucção de 4,6 MPa,
cargas na haste polida de 54 e 29 kN, e um pistão que percorre 2,12 m dos 2,24 m da haste
polida. A simulação nesse ponto é o bloco `pump`, com um status próprio. O arquivo tem a
carta de superfície e a carta de fundo, em todos os pontos do ciclo:

```console
$ head -n 1 cards.csv
surface_position (m),surface_load (kN),pump_position (m),pump_load (kN)
```

`rodlift checks` simula o ciclo a uma pressão de sucção que é dada, aqui a do ponto de
operação, e o verifica: as tensões das hastes no diagrama de Goodman modificado, o
torque no redutor com os contrapesos que igualam os seus dois picos, e a unidade diante
das capacidades nominais da sua designação API. O fator de serviço 0,9 é o de hastes
Grau D em água salgada:

```console
$ rodlift checks well.toml --intake-pressure "4.63756 MPa" --damping-viscosity "5 mPa.s" --unit-rating C-228D-213-86 --service-factor 0.9 --units force=kN,torque=kN.m,stress=MPa
inputs
  intake_pressure               4.63756e+06 Pa
  damping_viscosity             0.005 Pa.s
  service_factor                0.9
result
...
  rod_string
...
    loading_percent             64.4262, 56.1421
...
    in_compression              False, False
    ok                          True
  torque
    counterbalance              optimum
    max_moment                  51.1175 kN.m
    peak                        18.0789 kN.m
...
  pumping_unit
...
    torque_loading_percent      70.1805
    structure_loading_percent   56.8208
    stroke_loading_percent      102.728
...
    speed_loading_percent       43.8541
    ok                          True
...
```

O redutor está a 70 % da sua capacidade nominal, a estrutura a 57 %, o curso a 103 % dos
86 in nominais, a velocidade a 44 % da crítica, e as duas seções de hastes a 64 e 56 % da
sua tensão admissível: os números de *Primeiros passos* outra vez. Uma lista, como a de
`loading_percent`, tem um número para cada seção das hastes, de cima para baixo.

`rodlift diagnose` recebe a carta de superfície que um dinamômetro mediu, de um arquivo
CSV, com a velocidade de bombeio e a pressão na coluna de produção na bomba de quando ela
foi medida. O arquivo das cartas de `rodlift pump` é uma carta: aqui a carta simulada faz
as vezes da medida, como em *Primeiros passos*, e o pistão da carta de fundo devolvida
percorre o curso da simulação, pois a coluna de produção deste poço é ancorada:

```console
$ rodlift diagnose well.toml cards.csv --strokes-per-minute "8 spm" --discharge-pressure "11.7738 MPa" --wellhead-pressure "0.5 MPa" --units force=kN
inputs
  discharge_pressure   1.17738e+07 Pa
  wellhead_pressure    500000 Pa
result
  plunger_travel       2.11731 m
  peak_pump_load       7.77523 kN
  minimum_pump_load    -3.47738 kN
  damping_coefficient  0.268772 1/s
  polished_rod_power   2984.18 W
  pump_power           2521.2 W
  points               1500
methods
  pump_card            finite_difference
```

Com `--json` o percurso vem também sob `pump_stroke`, o seu nome até o rodlift 1.1, para
um programa que leia essa chave: o rodlift 2.0 escreve só `plunger_travel`. A tabela
deixa o nome antigo de fora.

`rodlift unit` dá o curso e o movimento da unidade de bombeio do caso, a partir das suas
dimensões. O curso é 3 % mais longo do que os 86 in nominais da designação, como
`stroke_loading_percent` disse:

```console
$ rodlift unit well.toml --units length=in,angle=deg
result
  stroke_length       88.3462 in
  period              7.5 s
  upstroke_angle      184.322 deg
  bottom_crank_angle  2.32436 deg
  top_crank_angle     186.646 deg
```

Uma bomba que não concorda com o reservatório é um resultado com o seu status. Aqui a
pressão de sucção não pode cair abaixo de 6 MPa, onde a bomba poderia elevar mais do que
o reservatório entrega:

```console
$ rodlift pump well.toml --damping-viscosity "5 mPa.s" --minimum-intake-pressure "6 MPa" --units pressure=MPa,liquid_rate=m3/d,force=kN
status: pumped_off: the pump could lift more than the reservoir supplies at the lowest intake pressure allowed
inputs
  damping_viscosity                 0.005 Pa.s
  minimum_intake_pressure           6 MPa
result
  relationship                      CompositeIPR
  rate                              15.712 m3/d
  intake_pressure                   6 MPa
  bottomhole_pressure               6 MPa
  slippage                          0 m3/d
  last_intake_pressure              6 MPa
  fillage                           0.616211
  liquid_fraction                   0.455986
  pump
    status                          ok
    peak_polished_rod_load          49.2852 kN
    minimum_polished_rod_load       31.3774 kN
    stroke_length                   2.24399 m
    strokes_per_minute              8 1/min
    pump_stroke                     2.19179 m
    effective_pump_stroke           2.06376 m
    pump_displacement               39.1818 m3/d
    liquid_rate                     15.7201 m3/d
    discharge_pressure              9.68529 MPa
...
$ echo $?
1
```

O poço produz os 15,7 m³/d que o reservatório fornece a 6 MPa, e a bomba enche
parcialmente: 62 % do que ela admite é o fluido do poço e o resto é gás nessa pressão.
`pump` é a simulação da bomba com esse enchimento.

- **O amortecimento das hastes** pelo fluido em volta delas vem da viscosidade de
  `--damping-viscosity`, que o caso não guarda: `rodlift pump`, `rodlift simulate` e
  `rodlift checks` precisam dela. `rodlift diagnose` recebe um fator de amortecimento ou
  um coeficiente de amortecimento no seu lugar.
- **O escorregamento no pistão** é calculado onde `--plunger-clearance` e
  `--plunger-length` são dados, e deixado de fora onde não são.
- **`rodlift simulate`** recebe a pressão de sucção como `rodlift checks`, e dá o ciclo
  que `rodlift pump` dá no seu bloco `pump`.
- **Uma bomba que enche parcialmente** é `--fillage` de `rodlift simulate` e de
  `rodlift checks`: a parte do volume que a bomba admite que é o fluido do poço, como
  `0.6` ou `"60 %"`, sendo o resto gás na pressão de sucção. Para o ciclo de um poço em
  pump-off, dê a eles a pressão de sucção e o enchimento que `rodlift pump` encontrou.
- **O contrabalanceio** de `rodlift checks` é, sem nenhuma opção, o de contrapesos na
  manivela cujo momento iguala os dois picos do torque. `--counterbalance-moment` dá o
  momento dos contrapesos, e `--counterbalance-phase` a sua fase, com o momento ou
  sozinha para os contrapesos dos dois picos iguais. Uma unidade balanceada a ar é
  balanceada pelo seu cilindro, que as quatro opções `--air-` dão; sem elas, o seu
  torque não é calculado.
- **As capacidades nominais de uma unidade** vêm da sua designação API Spec 11E, como
  `C-228D-213-86`: um redutor de 228.000 in·lbf, uma estrutura de 21.300 lbf e um curso
  de 86 in. Sem `--unit-rating` a unidade não é verificada diante de capacidades
  nominais.
- **Uma carta medida** é um arquivo CSV cuja primeira linha dá o nome das colunas
  `position` e `load`, cada uma com a sua unidade, como `position (m),load (N)`, e cujas
  outras linhas são os pontos de um ciclo, igualmente espaçados no tempo: de 8 a 25.000
  deles. Um arquivo das cartas de `rodlift pump` ou de `rodlift simulate` também é uma,
  pelas suas colunas `surface_position` e `surface_load`. Outras colunas não são lidas,
  nem linhas sem valor. Os campos são separados por vírgulas, o separador decimal é um
  ponto, e o texto é UTF-8. A carta é um arquivo, e não `-`: a entrada padrão pode ter o
  caso.
- **As pressões de um diagnóstico** são as das opções. A pressão de descarga é a pressão
  na coluna de produção na bomba, que um ponto de operação dá como `discharge_pressure`
  do seu bloco `pump`. A pressão na cabeça do poço é uma atmosfera padrão sem
  `--wellhead-pressure`, e não a do caso, do qual `rodlift diagnose` lê só as hastes.

## Perfis e curvas

O resultado de um comando é curto. Um perfil ao longo do tubo, uma curva, as cartas de
uma bomba, o seu torque ao longo do ciclo ou o ciclo da sua unidade vem onde uma opção o
pede: no resultado, ou em um arquivo CSV que a opção indica.

| Comando | No resultado | Em um arquivo |
|---|---|---|
| `rodlift traverse` | `--profile-points N`: N nós da marcha, ou todos os nós se ela tem menos | `--profile-csv FILE`: todos os nós da marcha, ou N deles com `--profile-points N` |
| `rodlift temperature` | `--profile-points N`: N pontos, igualmente espaçados ao longo do tubo | `--profile-csv FILE`, com `--profile-points N` |
| `rodlift inflow` | `--curve-points N`: N pontos da curva, em pressões igualmente espaçadas da pressão do reservatório até zero | `--curve-csv FILE`, com `--curve-points N` |
| `rodlift nodal` | `--curves`: a curva de influxo e a curva de pressão requerida, nas quarenta vazões que a busca percorre | `--curves-csv FILE` |
| `rodlift pump` | `--card-points N`: N pontos do ciclo da bomba no ponto de operação, ou todos os pontos se ele tem menos, com a sua carta de superfície e a sua carta de fundo | `--card-csv FILE`: todos os pontos do ciclo, ou N deles com `--card-points N` |
| `rodlift simulate` | `--card-points N`: N pontos do ciclo, ou todos os pontos se ele tem menos, com a carta de superfície e a carta de fundo | `--card-csv FILE`: todos os pontos do ciclo, ou N deles |
| `rodlift checks` | `--torque-points N`: N pontos do torque no redutor ao longo do ciclo, ou todos os pontos se o ciclo tem menos, com as suas duas parcelas | `--torque-csv FILE`: todos os pontos do ciclo, ou N deles |
| `rodlift diagnose` | `--card-points N`: N pontos da carta de fundo, ou todos os pontos se ela tem menos | `--card-csv FILE`: todos os pontos da carta, ou N deles |
| `rodlift unit` | `--cycle-points N`: o movimento em N ângulos da manivela, igualmente espaçados em uma volta | `--cycle-csv FILE`, com `--cycle-points N` |

No resultado, um perfil é uma tabela de colunas sob o seu nome. Este é o das
temperaturas ao longo do poço, com o modelo de Shiu e Beggs no lugar da linha reta entre
as duas temperaturas do caso:

```console
$ rodlift temperature flowing.toml --liquid-rate "54 m3/d" --temperature-model shiu_beggs --profile-points 4 --units temperature=degC
inputs
  liquid_rate          0.000625 m3/s
result
  relaxation_distance  265.847 m
  outlet_temperature   32.9471 degC
methods
  temperature_profile  shiu_beggs
profile
  distance (m)  surrounding_temperature (degC)  temperature (degC)
  0             70                              70
  500           55                              61.7594
  1000          40                              47.79
  1500          25                              32.9471
```

O fluido chega à cabeça do poço 8 °C mais quente do que o meio em volta dele. Com um
arquivo, o resultado não tem perfil, e indica o arquivo entre as suas entradas:

```console
$ rodlift traverse flowing.toml --liquid-rate "54 m3/d" --pressure "0.5 MPa" --start outlet --profile-csv profile.csv --units pressure=MPa
inputs
  liquid_rate                   0.000625 m3/s
  pressure                      0.5 MPa
  start                         outlet
  profile_csv                   profile.csv
result
  end                           inlet
  end_pressure                  8.10574 MPa
...
the profile is written to profile.csv
$ head -n 3 profile.csv
distance (m),elevation (m),pressure (MPa),temperature (K),holdup,regime
0.0,0.0,8.105740185095604,343.15,0.820470474590664,slug
18.08168381830569,18.08168381830569,7.9833196383044704,342.6075494854508,0.8145355583303676,slug
```

- **A primeira linha** dá o nome de cada coluna, com a sua unidade onde ela tem uma. As
  unidades são as do resultado, que `--units` muda.
- **Uma linha para cada ponto**, na ordem do resultado: da entrada de um tubo até a sua
  saída, e ao longo de um ciclo na ordem dos seus pontos. Um número tem todos os dígitos,
  como no JSON. Os campos são separados por
  vírgulas e o separador decimal é um ponto, em qualquer computador. Um número sem valor
  é um campo vazio.
- **O arquivo é substituído** se existir. Ele é escrito depois do cálculo, também para
  um resultado cujo status não é `"ok"`, com os pontos que houver. Um comando que é
  recusado não escreve nenhum arquivo, e um resultado sem a parte também não, como o de
  uma bomba cujo fluido está fora da faixa de uma correlação: um arquivo com esse nome
  fica como estava.
- **O nome de um arquivo**, e não `-`, já que a saída padrão tem o resultado. Nem o
  arquivo do caso, que ele substituiria, nem a carta de `rodlift diagnose`.
- **As curvas de `rodlift nodal`** são as da figura do terceiro passo de *Primeiros
  passos*: para cada vazão, a pressão da curva de influxo e a pressão que a coluna de
  produção requer.

## Os métodos e as suas fontes

Muitos cálculos do rodlift recebem um método publicado pelo seu nome. `rodlift methods`
lista os tipos de método, `rodlift methods KIND` os métodos de um tipo com as suas
fontes, e `rodlift methods KIND METHOD` um método. As relações de influxo também são um
tipo, `inflow_relationship`: os seus nomes são os que um caso escreve no `type` da sua
parte `inflow`.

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

- **`chosen in`** dá cada lugar em que um método do tipo é escolhido, com o padrão desse
  lugar. Para um arquivo de caso ele dá a chave: `fluid.correlations.solution_gor` é a
  chave `solution_gor` da tabela `[fluid.correlations]`.
- **As fontes** de um método são as publicações que a sua documentação cita, e as
  referências são escritas como a documentação as escreve, com as suas marcas: um título
  entre asteriscos, e outra referência como `[Key]_`. Uma referência que outra cita
  também está na lista.
- **Uma linha para cada item.** Uma linha não é quebrada, de modo que o `grep` encontra
  um método ou uma referência.

Os métodos do gradiente de pressão dizem também para que cada um foi desenvolvido, e as
inclinações do tubo em que ele é usado sem um aviso, a partir da horizontal e no sentido
do escoamento:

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
  BrillMukherjee1999  Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in Wells*. SPE Monograph Vol. 17, Richardson, TX.
```

## Converter uma grandeza

`rodlift convert` escreve uma grandeza em outra unidade do seu tipo, com os fatores de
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

Uma temperatura e uma diferença de temperaturas têm as mesmas unidades e são convertidas
de dois modos, e por isso o comando pergunta qual das duas se quer. A tabela arredonda o
resultado para dez algarismos significativos.

## O esquema de um caso

`rodlift case schema` descreve o [JSON Schema](case.md#o-esquema) de um caso em poucas
linhas, e escreve o esquema em si no arquivo que `--output` indica:

```console
$ rodlift case schema --output case.schema.json
title           A well as data for rodlift
dialect         https://json-schema.org/draft/2020-12/schema
format_version  1
parts           fluid, well, inflow, rod_pump, options
definitions     81
the schema is written to case.schema.json
```

`rodlift case schema --json` escreve o mesmo objeto dos outros comandos, com o esquema
como o seu `result`.

## De um script, de uma tarefa agendada ou de um agente

O caso pode vir pela entrada padrão, como JSON em UTF-8, quando a linha de comando tem
`-` no lugar do arquivo:

```json title="fluid.json"
{"format_version": 1, "fluid": {"api": 30.0, "gas_sg": 0.7, "gor": 60.0, "water_cut": 0.4}}
```

```console
$ rodlift case check - < fluid.json
valid: the case has fluid
```

Um programa em qualquer linguagem então não precisa de um arquivo: ele escreve o caso, lê
o objeto e olha o código de saída. Em Python:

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
answer["result"]["bubble_point"]["value"] / 1e6    # MPa (cerca de 12.2)
answer["result"]["bo"]                             # fator volume de formação do óleo, m³/m³ (cerca de 1.18)
```

Todo comando segue as mesmas regras, de modo que um programa pode contar com elas:

- **Um cálculo e nada mais.** Um comando lê o seu caso e escreve o seu resultado. Ele não
  escreve nenhum arquivo que uma opção não indique, não pergunta nada no terminal e não
  busca nada em uma rede.
- **O resultado na saída padrão, e só o resultado.** Uma tabela, ou com `--json` um
  objeto em uma linha. Os avisos e os erros vão para a saída de erro padrão, e um comando
  que é recusado não escreve nada na saída padrão.
- **Pequeno.** Um comando escreve o que um engenheiro citaria de um resultado. Um teste
  mantém a tabela e o JSON de todo comando abaixo de 15.000 caracteres. O que é mais
  longo só é escrito onde uma opção o pede: o esquema de um caso, um perfil, uma curva.
- **Ajuda que basta.** `rodlift --help` lista os comandos, e o `--help` de cada comando
  tem os seus argumentos e um exemplo, que os testes executam.
- **Sem abreviações.** Uma opção é escrita inteira: `--temp` é recusada, de modo que um
  script não quebra quando uma opção é acrescentada.
- **Estável.** Os comandos, os seus argumentos, as chaves do JSON e os códigos de saída
  fazem parte da API pública, e mudam como ela muda
  ([Estabilidade da API](scope.md#estabilidade-da-api)). As palavras de uma tabela e do
  `--help` são para uma pessoa, e podem mudar em qualquer versão: um programa lê o JSON.

## O servidor para assistentes de IA

`rodlift mcp` não é um cálculo: ele inicia o [servidor para assistentes de IA](mcp.md),
o comando `rodlift-mcp`, que fala o Model Context Protocol pela sua entrada e pela sua
saída padrão. Um assistente que não tem shell recebe o comando e chama os cálculos do
rodlift como ferramentas, que respondem com o JSON dos comandos desta página. O servidor
precisa do SDK do protocolo, que `pip install "rodlift[mcp]"` instala; sem ele,
`rodlift mcp` diz isso e termina com o código de saída 3.
