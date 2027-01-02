# Primeiros passos

Esta página acompanha um poço, do seu fluido e do seu teste de produção até um bombeio
mecânico com as cargas verificadas e a carta diagnosticada. Cada bloco roda como está
escrito, depois dos blocos acima dele. Os números dos comentários são conferidos pela
suíte de testes, e as figuras são desenhadas a partir das variáveis dos exemplos quando a
documentação é gerada, pelos [gráficos](#8-graficos) do último passo.

## Instalação

```bash
pip install rodlift
```

Em um ambiente do conda, o pacote do
[conda-forge](https://anaconda.org/conda-forge/rodlift) é a mesma biblioteca:

```bash
conda install -c conda-forge rodlift
```

O rodlift requer Python 3.11 ou mais recente, e o NumPy é a sua única dependência. Os
[gráficos](#8-graficos) de `rodlift.plot` são desenhados com o Matplotlib, 3.8 ou mais
recente, que vem com o extra `plot`:

```bash
pip install "rodlift[plot]"
```

Qualquer Matplotlib a partir dessa versão serve, seja qual for a forma como foi instalado.

## O poço

Um poço vertical com os canhoneados a 1.500 m e coluna de produção de 2⅞ in. Ele produz
um óleo de 30 °API com 60 m³ de gás para cada m³ de óleo e, no início, 10 % de água, de
um reservatório a 70 °C para uma linha de produção a 0,5 MPa. As funções públicas recebem
e devolvem unidades do SI, e [`rodlift.units`](units.md) converte as demais:

```python
from rodlift import units

IN = units.INCH                # uma polegada, em metros
DAY = units.M3_PER_DAY         # um m³/d, em m³/s
DEPTH = 1500.0                 # m, até os canhoneados
RESERVOIR_TEMPERATURE = units.degc_to_k(70.0)  # K
SURFACE_TEMPERATURE = units.degc_to_k(25.0)    # K
WELLHEAD_PRESSURE = 0.5e6      # Pa, absoluta
```

## 1. O fluido

Um `BlackOil` guarda o que se conhece do fluido na superfície, e fornece as suas
propriedades em qualquer pressão e temperatura:

```python
from rodlift.pvt import BlackOil

fluid = BlackOil(api=30.0, gas_sg=0.7, gor=60.0, water_cut=0.10)  # RGO em m³/m³

state = fluid.properties(pressure=15.0e6, temperature=RESERVOIR_TEMPERATURE)
state.bubble_point / 1e6     # MPa (cerca de 12.2)
state.bo                     # fator volume de formação do óleo, m³/m³ (cerca de 1.18)
state.oil_viscosity * 1e3    # mPa·s (cerca de 1.33)
```

`properties` aceita arrays, de modo que o fluido ao longo de um poço inteiro é calculado
em uma única chamada:

```python
import numpy as np

pressure = np.linspace(WELLHEAD_PRESSURE, 9.5e6, 50)
temperature = np.linspace(SURFACE_TEMPERATURE, RESERVOIR_TEMPERATURE, 50)
along_the_well = fluid.properties(pressure, temperature)
along_the_well.rs[0], along_the_well.rs[-1]   # gás dissolvido, m³/m³, nas duas extremidades
```

Cada propriedade vem de uma correlação publicada. `Correlations` escolhe entre elas para
um fluido, e cada uma também é uma função por si só:

```python
from rodlift.pvt import Correlations, gas, oil

other = BlackOil(
    api=30.0, gas_sg=0.7, gor=60.0,
    correlations=Correlations(solution_gor="vazquez_beggs", oil_fvf="vazquez_beggs"),
)
rs = oil.solution_gor(8e6, 350.0, api=35, gas_sg=0.8, method="glaso")  # m³/m³
z = gas.z_factor(15e6, 360.0, gas_sg=0.7, y_co2=0.05)
```

## 2. O que o reservatório entrega

Uma curva de desempenho do influxo (IPR) fornece a vazão que o reservatório entrega a uma
dada pressão de fluxo no fundo do poço. O reservatório está a 15 MPa, e um teste deu
58 m³/d a 9 MPa. A curva composta de Brown para óleo e água é ajustada a ele: índice de
produtividade constante acima do ponto de bolha e, abaixo dele, a curva de Vogel para o
óleo e a reta para a água, ponderadas pela fração de água:

```python
from rodlift.inflow import CompositeIPR

inflow = CompositeIPR.from_test(
    15.0e6, 58 * DAY,  # pressão do reservatório (Pa), vazão do teste (m³/s)
    pressure=9.0e6,    # pressão de fluxo do teste (Pa)
    bubble_point=fluid.bubble_point(RESERVOIR_TEMPERATURE), water_cut=0.10,
)
inflow.rate(12.0e6) / DAY   # m³/d a 12 MPa (cerca de 30.8)
inflow.max_rate / DAY       # m³/d com pressão de fluxo nula (cerca de 99)
```

## 3. O poço surgente

A coluna de produção requer uma pressão no seu fundo para levar cada vazão até a cabeça
do poço. `tubing_outflow` constrói essa curva a partir de perfis de pressão, e
`operating_point` encontra onde ela cruza a curva de influxo:

```python
from rodlift.nodal import operating_point, tubing_outflow
from rodlift.traverse import Pipe

well = Pipe.vertical_well(depth=DEPTH, diameter=2.441 * IN)
outflow = tubing_outflow(
    well, fluid, wellhead_pressure=WELLHEAD_PRESSURE,
    bottomhole_temperature=RESERVOIR_TEMPERATURE, surface_temperature=SURFACE_TEMPERATURE,
)
r = operating_point(inflow, outflow)
r.status            # "ok": as duas curvas se encontram nesta vazão
r.rate / DAY        # m³/d (cerca de 54.0)
r.pressure / 1e6    # pressão de fluxo no fundo do poço, MPa (cerca de 9.5)
```

<!-- figure: nodal -->

O poço surge com 54 m³/d. Um ponto da curva de pressão requerida é um perfil de pressão:
uma marcha ao longo da coluna de produção, aqui da cabeça do poço para baixo, com uma
correlação de gradiente de pressão. As correlações não concordam quanto à pressão no
fundo, e vale a pena saber em quanto diferem para o poço em estudo. O perfil na vazão do
ponto de operação, com quatro delas:

```python
from rodlift.traverse import pressure_traverse

methods = ("aziz_govier_fogarasi", "duns_ros", "beggs_brill", "hagedorn_brown_modified")
profiles = {
    method: pressure_traverse(
        well, fluid, liquid_rate=r.rate, pressure=WELLHEAD_PRESSURE,
        start="outlet",  # marcha para baixo, contra o escoamento
        inlet_temperature=RESERVOIR_TEMPERATURE, outlet_temperature=SURFACE_TEMPERATURE,
        method=method,
    )
    for method in methods
}
profiles["aziz_govier_fogarasi"].end_pressure / 1e6     # MPa, a do ponto de operação (cerca de 9.5)
profiles["duns_ros"].end_pressure / 1e6                 # MPa (cerca de 9.0)
profiles["beggs_brill"].end_pressure / 1e6              # MPa (cerca de 8.1)
profiles["hagedorn_brown_modified"].end_pressure / 1e6  # MPa (cerca de 6.1)
profiles["beggs_brill"].holdup                          # holdup de líquido em cada segmento
```

<!-- figure: traverse -->

Este é um poço lento, com pressão baixa na cabeça, e aí os métodos ficam longe uns dos
outros. `tubing_outflow` e a simulação de bombeio mecânico usam `aziz_govier_fogarasi`
quando nenhum método é indicado: de dez métodos, foi o mais próximo das pressões medidas
nos poços lentos de dois conjuntos publicados. `pressure_traverse`, que também serve a
dutos, usa `beggs_brill`. [Escopo e limitações](scope.md) traz a comparação em *O método
padrão para poços*, e o seu conselho: onde houver pressões medidas, compare os métodos
com elas. Em um poço mais rápido, e em um com muito gás a baixa pressão, o padrão pode ter
escoamento em névoa no seu mapa, que o seu artigo não testa: aí a sua pressão ficou baixa
na maioria dos poços medidos, e ele avisa (*O escoamento em névoa de Aziz, Govier &
Fogarasi*, na mesma página).

## 4. Anos depois

A pressão do reservatório caiu para 9 MPa e a fração de água subiu para 40 %. Um novo
teste dá 20 m³/d a 5 MPa. Daqui em diante, `fluid` e `inflow` são os do poço como ele
está agora:

```python
import dataclasses

fluid = dataclasses.replace(fluid, water_cut=0.40)
inflow = CompositeIPR.from_test(
    9.0e6, 20 * DAY, pressure=5.0e6,
    bubble_point=fluid.bubble_point(RESERVOIR_TEMPERATURE), water_cut=0.40,
)
inflow.max_rate / DAY   # m³/d com pressão de fluxo nula (cerca de 31)

flowing = operating_point(
    inflow,
    tubing_outflow(
        well, fluid, wellhead_pressure=WELLHEAD_PRESSURE,
        bottomhole_temperature=RESERVOIR_TEMPERATURE, surface_temperature=SURFACE_TEMPERATURE,
    ),
)
flowing.status   # "no_flow": em toda vazão a coluna requer mais pressão do que o reservatório fornece
flowing.ok       # False
```

O poço não surge mais, e o resultado o diz no seu `status`. Um resultado do rodlift que
pode não ser uma resposta tem um: `"ok"` para um resultado que é o que foi pedido, e
outra palavra que diz por que ele não é. Em um poço surgente as outras são `"no_flow"`,
`"inflow_above_outflow"`, `"outflow_undefined"` (a curva de pressão requerida não pôde
ser calculada até o cruzamento) e `"discontinuous"`; com as três últimas `rate` e
`pressure` são NaN, e `last_rate` é onde a busca terminou. `ok` só é verdadeiro para
`"ok"`, e `raise_for_status()` levanta um `StatusError` nos demais casos, para o código
que prefere uma exceção. [Resultados sem êxito](scope.md#resultados-sem-exito) lista
todos os status e o que cada resultado informa com cada um.

O que a busca encontrou no caminho está em `flowing.diagnostics`: uma vazão que parece
estar em m³/d, um perfil de pressão que parou, um estado fora da faixa de um método.
Nada disso é emitido como aviso. Leia-o onde o status não é `"ok"`, e onde é: a própria
vazão do poço pode estar fora de uma faixa.

## 5. O bombeio mecânico

Uma bomba nos canhoneados, uma coluna de hastes de duas seções e uma unidade de bombeio
convencional descrita pelas suas dimensões API Spec 11E, a 8 ciclos/min. Um
`RodPumpSystem` guarda as cinco partes do poço:

```python
from rodlift.rodpump import Pump, PumpingUnit, RodPumpSystem, RodSection, RodString, Tubing

system = RodPumpSystem(
    rods=RodString(
        (  # a seção de cima vem primeiro
            RodSection(length=600.0, diameter=0.875 * IN),
            RodSection(length=900.0, diameter=0.75 * IN),
        ),
        polished_rod_diameter=1.25 * IN,
    ),
    tubing=Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True),
    pump=Pump(plunger_diameter=1.75 * IN, dead_space=0.5),
    motion=PumpingUnit(
        geometry="class_i",  # convencional; "class_iii" ou "air_balanced"
        a=111 * IN, c=96.05 * IN, p=114 * IN, r=37 * IN, k=151.34 * IN, i=96 * IN,
        strokes_per_minute=8.0,
    ),
    fluid=fluid,
)
system.motion.stroke_length   # curso da haste polida, m (cerca de 2.24)
```

Quanto mais a bomba rebaixa a sua pressão de sucção, mais o reservatório entrega e menos
a bomba admite em cada curso. `rod_pump_operating_point` encontra a pressão de sucção em
que a vazão entregue pela bomba, descontado o escorregamento no pistão, iguala o influxo.
A função roda a simulação pela equação da onda em cada pressão tentada, e devolve a do
ponto de operação (a bomba fica nos canhoneados, a menos que se informe
`pressure_below_pump`):

```python
from rodlift.nodal import rod_pump_operating_point

op = rod_pump_operating_point(
    inflow, system,
    wellhead_pressure=WELLHEAD_PRESSURE,
    pump_temperature=RESERVOIR_TEMPERATURE, surface_temperature=SURFACE_TEMPERATURE,
    damping_viscosity=0.005,                               # Pa·s, para o amortecimento entre hastes e fluido
    plunger_clearance=0.004 * IN, plunger_length=48 * IN,  # para o escorregamento
)
op.status                   # "ok": a vazão da bomba e o influxo coincidem aqui
op.rate / DAY               # m³/d (cerca de 21.4)
op.intake_pressure / 1e6    # MPa (cerca de 4.6)

result = op.pump            # a simulação no ponto de operação
result.surface_position, result.surface_load   # carta de superfície (m, N)
result.pump_position, result.pump_load         # carta de fundo (m, N)
result.peak_polished_rod_load / 1e3            # kN (cerca de 54)
result.minimum_polished_rod_load / 1e3         # kN (cerca de 29)
result.pump_stroke                             # curso do pistão na camisa, m (cerca de 2.12)
```

<!-- figure: cards -->

O poço volta a produzir 21 m³/d, 70 % do máximo que o reservatório poderia entregar.
Também aqui o `status` deve ser conferido: qualquer outro valor significa que o ponto
devolvido não é um equilíbrio entre o reservatório e a bomba como ela está, enchendo e
operando normalmente (por exemplo `"pumped_off"`, `"pump_tagging"`, `"not_pumping"` ou
`"flowing"`). Os avisos da simulação no ponto devolvido são repassados.

A carta de fundo não é um retângulo, e o gás é o motivo: nesta pressão de sucção, mais de
um terço do volume que a bomba admite é gás livre, que precisa ser comprimido antes que a
válvula de passeio abra, já bem dentro do curso descendente.

```python
from rodlift.rodpump import free_gas_fraction

free_gas_fraction(fluid, pressure=op.intake_pressure, temperature=RESERVOIR_TEMPERATURE)  # (cerca de 36 %)
result.effective_pump_stroke / result.pump_stroke  # parte do curso em que a bomba admite fluido (cerca de 94 %)
```

`simulate` roda o mesmo modelo com uma pressão de sucção que é dada.
[Simulação de bombeio mecânico](rod-pump-simulation.md) o percorre: o gás na bomba, o
espaçamento entre as válvulas, o escorregamento, o movimento da haste polida e a malha.

## 6. A unidade e as hastes suportam?

O torque no redutor ao longo do ciclo, com o contrabalanceio que iguala os seus dois
picos, e as capacidades nominais na designação API da unidade (C-228D-213-86: redutor de
228.000 in·lbf, estrutura de 21.300 lbf e curso nominal de 86 in):

```python
from rodlift.rodpump import (
    CrankCounterbalance, check_pumping_unit, optimum_counterbalance, torque_analysis,
)

unit = system.motion
moment = optimum_counterbalance(result, unit)  # N·m
torque = torque_analysis(result, unit, CrankCounterbalance(max_moment=moment))
unit_check = check_pumping_unit("C-228D-213-86", result, torque)
unit_check.torque_loading_percent      # redutor, % da capacidade nominal (cerca de 70)
unit_check.structure_loading_percent   # estrutura, % da capacidade nominal (cerca de 57)
unit_check.stroke_loading_percent      # curso, % dos 86 in nominais (cerca de 103)
unit_check.speed_loading_percent       # % da velocidade crítica (cerca de 44)
unit_check.ok                          # True: o curso pode passar do valor nominal em até 5 %
```

<!-- figure: torque -->

A figura mostra `torque.net` e as suas duas parcelas ao longo de uma volta da manivela: o
torque da carga das hastes (`torque.rod`) e o dos contrapesos, que se opõe a ele. A
velocidade crítica é aquela acima da qual as hastes não conseguiriam acompanhar a descida
da cabeça da unidade no curso descendente.

As tensões das hastes vão para o diagrama de Goodman modificado, aqui com o fator de
serviço da API para hastes Grau D em água salgada:

```python
from rodlift.rodpump import SERVICE_FACTORS, rod_string_loading

rods_check = rod_string_loading(result, service_factor=SERVICE_FACTORS["D"]["salt_water"])
rods_check.loading_percent[0]   # seção de cima, % da tensão admissível (cerca de 64)
rods_check.loading_percent[1]   # seção de baixo, % (cerca de 56)
rods_check.in_compression       # (False, False): nenhuma seção entra em compressão efetiva
rods_check.ok                   # True
```

<!-- figure: rod_loading -->

A figura mostra a maior e a menor tensão do ciclo ao longo da coluna
(`result.max_stress` e `result.min_stress`) e a tensão admissível de cada seção
(`rods_check.allowable_stress`), que é a do seu ponto mais carregado. As tensões sobem em
degrau a 600 m, onde começam as hastes mais finas: ali uma seção transversal menor
suporta a carga. Perto da bomba a menor tensão fica abaixo de zero: no curso descendente
a pressão na coluna de produção empurra a ponta das hastes. Essa é uma tensão real, e não
a compressão que `rods_check.in_compression` informa, que é avaliada pela carga efetiva.

A unidade e as hastes suportam este projeto.
[Projeto de um poço com bombeio mecânico](well-design.md) compara diâmetros de bomba e
velocidades de bombeio da mesma maneira, para escolher um.

## 7. Uma carta medida

Com o poço em operação, um dinamômetro mede a carta de superfície. `diagnose` calcula a
carta de fundo a partir dela, através da mesma coluna de hastes. A função recebe a posição
e a carga igualmente espaçadas no tempo ao longo de um ciclo. Aqui a carta simulada faz
as vezes da medida, de modo que a carta de fundo devolvida pode ser comparada com aquela
de que ela veio:

```python
from rodlift.rodpump import diagnose

card = diagnose(
    system.rods, result.surface_position, result.surface_load,
    strokes_per_minute=8.0, discharge_pressure=result.discharge_pressure,
    wellhead_pressure=WELLHEAD_PRESSURE,
)
card.plunger_travel             # percurso do pistão, m (cerca de 2.12)
card.pump_load                  # carga na haste de fundo ao longo do ciclo, N

fluid_load = np.ptp(result.pump_load)                       # N
np.abs(card.pump_load - result.pump_load).max() / fluid_load  # maior diferença (cerca de 1 %)
```

`read_pump_card` lê o que a carta de fundo diz, por exemplo a pressão de sucção que a sua
carga de fluido dá
([A leitura de uma carta de fundo](rod-pump-simulation.md#a-leitura-de-uma-carta-de-fundo)):

```python
from rodlift.rodpump import read_pump_card

reading = read_pump_card(
    card.pump_position, card.pump_load,
    plunger_diameter=system.pump.plunger_diameter,
    discharge_pressure=result.discharge_pressure,
)
reading.intake_pressure / 1e6   # MPa, onde o ponto de operação tem 4.6 (cerca de 4.6)
reading.fillage                 # curso útil sobre curso total da carta (cerca de 72 %)
reading.condition               # "gas_interference"
```

## 8. Gráficos

As figuras desta página são desenhadas por `rodlift.plot`, cada uma a partir do resultado
ao seu lado. Um gráfico recebe o que a biblioteca devolveu e devolve o `Axes` do
Matplotlib em que desenhou: o que recebeu em `ax`, ou o de uma figura nova.

```python
from rodlift import plot

plot.traverse(profiles["beggs_brill"], units={"pressure": "MPa"})
plot.cards(result, units={"force": "kN"})
plot.torque(torque, units={"angle": "deg", "torque": "kN.m"})
ax = plot.rod_loading(result, rods_check, units={"stress": "MPa"})
ax.get_xlabel(), ax.get_ylabel()    # ('Stress, MPa', 'Depth, m')

# A carta de fundo do diagnóstico, com a carta de superfície de que ela foi calculada.
plot.cards(card, surface_position=result.surface_position, surface_load=result.surface_load)
```

O quinto gráfico é `plot.nodal(inflow, outflow, r)`, com a curva de influxo, a curva de
pressão requerida e o resultado do passo 3: as duas curvas de um poço surgente e o seu
ponto de operação.

Os eixos estão em unidades do SI, a menos que `units` dê outra unidade para um tipo de
grandeza, pelos nomes de [`rodlift.units`](units.md). Os textos estão em inglês, e
`labels` substitui qualquer um deles. Um gráfico não define cores nem fontes: são as do
Matplotlib, ou as do seu estilo. As figuras deste site são esses gráficos nas cores do
site, com o nome de cada linha escrito junto à linha e, nas páginas em português, com os
textos em português.

Um gráfico não mostra nada e não deixa nenhuma figura aberta. Salve a figura, ou dê ao
gráfico o `Axes` de uma figura do `pyplot` para vê-la em uma janela:

<!-- skip-test -->
```python
ax.figure.savefig("rod-loading.png")

import matplotlib.pyplot as plt

figure, (left, right) = plt.subplots(1, 2)
plot.cards(result, ax=left)
plot.torque(torque, ax=right)
plt.show()
```

A [referência de `rodlift.plot`](api/plot.md) tem todos os argumentos.

## Avisos

O rodlift avisa, em vez de falhar em silêncio. Todos os avisos derivam de
`rodlift.exceptions.RodliftWarning`:

- `CorrelationRangeWarning` — uma correlação cuja faixa publicada está programada foi
  usada fora dela (o valor é retornado mesmo assim). Muitas correlações não têm
  verificação de faixa.
- `ConvergenceWarning` — um método iterativo parou antes de atingir a tolerância.
- `UnitsWarning` — uma entrada parece estar na unidade errada (por exemplo, °C em vez de
  K): uma pressão fora de 5 kPa a 1 GPa, uma temperatura fora de 200 a 700 K, em um
  perfil de pressão uma vazão de líquido que escoaria a 100 m/s ou mais ou, em uma carta
  de superfície, cargas que não sustentam as hastes ou um curso com uma aceleração acima
  da gravidade. As funções de uma correlação verificam isso como o modelo de fluido, e
  recusam com `InvalidInputError` um número que não é possível, como uma pressão negativa
  ou uma viscosidade igual a zero.
- `SimulationWarning` — o resultado de uma simulação de bombeio requer atenção (por
  exemplo, um pistão que alcança a válvula de pé, ou que quase não se move); veja o
  campo `status` do resultado. `diagnose` emite esse aviso para uma carta de superfície
  que não é um ciclo inteiro ou não está na ordem do tempo, e `read_pump_card` para uma
  carta de fundo cuja leitura requer atenção, como uma sem área.
- o próprio `RodliftWarning` — um perfil de pressão parou antes do fim (veja o campo
  `status` do resultado), ou alguma outra entrada ou resultado é incomum.

Se preferir mais rigor, transforme os avisos em erros com o módulo padrão `warnings`:

```python
import warnings
from rodlift.exceptions import RodliftWarning

warnings.simplefilter("error", RodliftWarning)
```

## Próximos passos

- [Simulação de bombeio mecânico](rod-pump-simulation.md): a simulação em detalhe, uma
  unidade de bombeio pelas suas dimensões, o seu torque e contrabalanceio, as
  verificações de um projeto e a carta de fundo a partir de uma medida.
- [Projeto de um poço com bombeio mecânico](well-design.md): a escolha de um diâmetro de
  bomba e de uma velocidade de bombeio para um poço, do teste de produção até a bomba, a
  coluna de hastes e a unidade de bombeio verificadas.
- [Um poço como dados](case.md): o poço desta página lido de um arquivo TOML ou JSON, e
  escrito como um.
- [Escopo e limitações](scope.md): o que os modelos cobrem, e o que não cobrem.

As equações por trás dos cálculos desta página, com as suas hipóteses e a exatidão dos
métodos numéricos, estão nas páginas de teoria:
[propriedades dos fluidos](theory/fluid-properties.md),
[gradiente de pressão e perfil de pressão](theory/pressure-gradient.md),
[coluna de hastes e bomba](theory/rod-pump.md),
[unidade de bombeio e torque](theory/pumping-unit.md) e
[curva de influxo e análise nodal](theory/inflow-and-nodal.md).
