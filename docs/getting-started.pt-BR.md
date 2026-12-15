# Primeiros passos

## Instalação

```bash
pip install rodlift
```

## Um fluido black-oil

```python
from rodlift import units
from rodlift.pvt import BlackOil, Correlations

fluid = BlackOil(
    api=30.0,
    gas_sg=0.75,
    gor=units.scf_per_stb_to_m3_per_m3(500),  # m³/m³
    water_cut=0.3,
    correlations=Correlations(solution_gor="vazquez_beggs", oil_fvf="vazquez_beggs"),
)

props = fluid.properties(pressure=10e6, temperature=units.degf_to_k(180))
props.bubble_point   # Pa
props.bo             # m³/m³
props.oil_viscosity  # Pa·s
```

`properties` aceita arrays, de modo que um perfil inteiro de pressão e temperatura é
calculado em uma única chamada:

```python
import numpy as np

p = np.linspace(1e6, 30e6, 100)
t = np.linspace(320.0, 370.0, 100)
profile = fluid.properties(p, t)
```

## Correlações individuais

```python
from rodlift.pvt import gas, oil

rs = oil.solution_gor(8e6, 350.0, api=35, gas_sg=0.8, method="glaso")  # m³/m³
z = gas.z_factor(15e6, 360.0, gas_sg=0.7, y_co2=0.05)
```

## Avisos

O rodlift avisa, em vez de falhar em silêncio. Todos os avisos derivam de
`rodlift.exceptions.RodliftWarning`:

- `CorrelationRangeWarning` — uma correlação cuja faixa publicada está programada foi
  usada fora dela (o valor é retornado mesmo assim). Muitas correlações não têm
  verificação de faixa.
- `ConvergenceWarning` — um método iterativo parou antes de atingir a tolerância.
- `UnitsWarning` — uma entrada parece estar na unidade errada (por exemplo, °C em vez
  de K): uma pressão fora de 5 kPa a 1 GPa, uma temperatura fora de 200 a 700 K ou, em
  um perfil de pressão, uma vazão de líquido que escoaria a 100 m/s ou mais. As funções
  de uma correlação verificam isso como o modelo de fluido, e recusam com
  `InvalidInputError` uma pressão, uma temperatura ou uma densidade que não seja
  positiva.
- `SimulationWarning` — o resultado de uma simulação de bombeio requer atenção (por
  exemplo, um pistão que alcança a válvula de pé, ou que quase não se move); veja o
  campo `status` do resultado. `diagnose` emite esse aviso para uma carta de superfície
  que não é um ciclo inteiro.
- o próprio `RodliftWarning` — um perfil de pressão parou antes do fim (veja o campo
  `status` do resultado), ou alguma outra entrada ou resultado é incomum.

Se preferir mais rigor, transforme os avisos em erros com o módulo padrão `warnings`:

```python
import warnings
from rodlift.exceptions import RodliftWarning

warnings.simplefilter("error", RodliftWarning)
```

## Um perfil de pressão { #a-pressure-traverse }

Pressão de fluxo no fundo de um poço vertical a partir da pressão na cabeça:

```python
from rodlift import units
from rodlift.pvt import BlackOil
from rodlift.traverse import Pipe, pressure_traverse

well = Pipe.vertical_well(depth=2000.0, diameter=0.062)  # m
fluid = BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3)

result = pressure_traverse(
    well,
    fluid,
    liquid_rate=300 * units.M3_PER_DAY,  # 300 m³/d de líquido em condições de tanque, em m³/s
    pressure=1.5e6,                      # pressão na cabeça do poço, Pa
    start="outlet",                      # marcha para baixo, contra o escoamento
    inlet_temperature=units.degc_to_k(80),
    outlet_temperature=units.degc_to_k(30),
    method="hagedorn_brown_modified",
    temperature_model="shiu_beggs",
)
result.end_pressure   # pressão de fluxo no fundo do poço, Pa
result.holdup         # holdup de líquido em cada segmento
result.pressure       # Pa nas extremidades dos segmentos, da entrada (fundo) à saída (cabeça)
```

As correlações não concordam quanto a essa pressão, e vale a pena saber em quanto
diferem para o poço em estudo. O mesmo perfil com quatro delas:

```python
methods = ("hagedorn_brown_modified", "beggs_brill", "duns_ros", "orkiszewski_modified")
profiles = {
    method: pressure_traverse(
        well, fluid, liquid_rate=300 / 86400, pressure=1.5e6, start="outlet",
        inlet_temperature=units.degc_to_k(80), outlet_temperature=units.degc_to_k(30),
        method=method, temperature_model="shiu_beggs",
    )
    for method in methods
}
[p.end_pressure for p in profiles.values()]   # Pa, uma para cada correlação
```

<!-- figure: traverse -->

As figuras desta página são desenhadas a partir das variáveis dos seus exemplos quando a
documentação é gerada: esta, a partir de `profiles`.

## Uma simulação de bombeio mecânico

Cartas dinamométricas preditivas, de superfície e de fundo:

```python
from rodlift import units
from rodlift.pvt import BlackOil
from rodlift.rodpump import Pump, RodSection, RodString, SurfaceMotion, Tubing, simulate

IN = units.INCH  # uma polegada, em metros
rods = RodString(
    (  # a seção de cima vem primeiro
        RodSection(length=600.0, diameter=0.875 * IN),
        RodSection(length=700.0, diameter=0.75 * IN),
    ),
    polished_rod_diameter=1.25 * IN,
)
tubing = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True)
pump = Pump(plunger_diameter=1.75 * IN, dead_space=0.5)
motion = SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0)
fluid = BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.4)

result = simulate(
    rods, tubing, pump, motion, fluid,
    intake_pressure=1.5e6,       # Pa
    wellhead_pressure=1.0e6,     # Pa
    pump_temperature=340.0,      # K
    surface_temperature=300.0,   # K
    damping_viscosity=0.01,        # Pa·s
)
result.surface_position, result.surface_load   # carta de superfície (m, N)
result.pump_position, result.pump_load         # carta de fundo (m, N)
result.peak_polished_rod_load                  # N
result.liquid_rate / units.M3_PER_DAY          # m³/d produzidos (cerca de 21.8)
result.pump_stroke                             # curso do pistão na camisa, m (cerca de 2.3)
result.effective_pump_stroke                   # a parte dele em que a bomba admite fluido, m (cerca de 2.1)
result.min_valve_spacing                       # menor distância entre as válvulas, m (cerca de 0.38)
```

<!-- figure: cards -->

A bomba só admite fluido em parte do seu curso. Nesta pressão de sucção, boa parte do
volume admitido é gás livre:

```python
from rodlift.rodpump import free_gas_fraction

free_gas_fraction(fluid, pressure=1.5e6, temperature=340.0)  # do volume na sucção (cerca de 39 %)
```

Esse gás precisa ser comprimido antes que a válvula de passeio abra, já bem dentro do
curso descendente; e o fluido que resta entre as válvulas volta a se expandir antes que a
válvula de pé abra, no começo do curso ascendente. `liquid_rate` é o líquido do fluido
que entra ao longo do curso efetivo. Enquanto as duas válvulas estão
fechadas, esse fluido mantém a composição que tinha na sucção: o gás livre segue a lei
dos gases e nada dele se dissolve, por falta de tempo (Takacs 2015).

Com mais gás livre, ou mais espaço entre as válvulas no fim do curso descendente
(`dead_space`), o fluido na bomba pode ser comprimido e expandido sem abrir nenhuma das
válvulas. A simulação tem então o `status` `"not_pumping"` em vez de `"ok"`, vazão nula e
um aviso que indica o bloqueio de gás.

`dead_space` é a distância entre as válvulas com a haste polida no fim do curso
descendente e a coluna de hastes em repouso. Em operação o pistão desce além dessa
posição, aqui 11,9 cm, e `min_valve_spacing` é a distância que resta:

```python
pump.dead_space - result.min_valve_spacing   # descida do pistão além da posição de repouso, m (cerca de 0.119)
```

Com `dead_space=0.05` o pistão alcançaria a válvula de pé. A simulação o diz com um
`SimulationWarning`, que o filtro de [Avisos](#avisos) transforma em erro, por isso ele é
registrado aqui: o `status` é `"pump_tagging"` (batida da bomba), a vazão não tem valor
(NaN) e `min_valve_spacing` vale −0,042, o espaçamento entre as válvulas que falta à
bomba (4,2 cm). `respaced_liquid_rate` é a vazão da bomba com esse espaçamento a mais:

```python
import warnings

with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    tagging = simulate(
        rods, tubing, Pump(plunger_diameter=1.75 * IN, dead_space=0.05), motion, fluid,
        intake_pressure=1.5e6, wellhead_pressure=1.0e6,
        pump_temperature=340.0, surface_temperature=300.0, damping_viscosity=0.01,
    )
[w.category.__name__ for w in caught]   # ["SimulationWarning"]
tagging.status                          # "pump_tagging"
tagging.min_valve_spacing               # m (cerca de -0.042)
tagging.respaced_liquid_rate / units.M3_PER_DAY   # m³/d, com o espaçamento corrigido (cerca de 24.2)
```

Parte do deslocamento volta pela folga do pistão no curso ascendente. Para uma folga de
0,006 in e um pistão de 48 in, com a equação de Patterson:

```python
from rodlift.rodpump import plunger_slippage

slip = plunger_slippage(
    plunger_diameter=1.75 * IN, clearance=0.006 * IN, plunger_length=48 * IN,
    pressure_difference=result.discharge_pressure - 1.5e6,  # descarga - sucção, Pa
    viscosity=0.01,              # viscosidade do líquido na bomba, Pa·s
    strokes_per_minute=8.0,
)
slip / result.pump_displacement  # fração do deslocamento perdida (cerca de 0.9 %)
```

`plunger_clearance` fornece a folga para um escorregamento escolhido, por exemplo 5 % do
deslocamento.

!!! note "Movimento da haste polida"
    `SurfaceMotion(...)` usa os coeficientes de Fourier médios publicados para unidades
    de bombeio convencionais (Laine, Cole & Jennings 1989), adequados para estudos
    preliminares; `SurfaceMotion.harmonic(...)` fornece o movimento harmônico simples.
    Para uma unidade específica, descreva-a pelas suas dimensões da API Spec 11E e
    passe-a como o movimento:

    ```python
    from rodlift.rodpump import PumpingUnit

    unit = PumpingUnit(
        geometry="class_i",  # convencional; "class_iii" ou "air_balanced"
        a=111 * IN, c=96.05 * IN, p=114 * IN, r=37 * IN, k=151.34 * IN, i=96 * IN,
        strokes_per_minute=8.0,
    )
    unit.stroke_length                      # m
    unit.torque_factor(1.0)                 # m, a 1 rad depois do ponto morto inferior
    unit_result = simulate(
        rods, tubing, pump, unit, fluid,
        intake_pressure=1.5e6, wellhead_pressure=1.0e6,
        pump_temperature=340.0, surface_temperature=300.0, damping_viscosity=0.01,
    )
    ```

    Com o contrabalanceio da unidade, obtém-se o torque no redutor ao longo do ciclo:

    ```python
    from rodlift.rodpump import CrankCounterbalance, optimum_counterbalance, torque_analysis

    torque = torque_analysis(
        unit_result, unit, CrankCounterbalance(max_moment=250_000 * units.IN_LBF),
        structural_unbalance=450 * units.LBF,  # 450 lbf, em N
    )
    torque.peak / units.IN_LBF              # pico do torque líquido, in·lbf
    optimum_counterbalance(unit_result, unit) / units.IN_LBF   # momento que iguala os picos, in·lbf
    ```

    <!-- figure: torque -->

    A figura mostra `torque.net` e as suas duas parcelas ao longo de uma volta da
    manivela: o torque da carga das hastes (`torque.rod`) e o dos contrapesos, que se
    opõe a ele.

    No sentido inverso, `diagnose` calcula a carta de fundo a partir de uma carta de
    superfície, por exemplo uma carta medida, dada como posição e carga igualmente
    espaçadas no tempo ao longo de um ciclo (aqui, a carta simulada):

    ```python
    from rodlift.rodpump import diagnose

    pump_card = diagnose(
        rods, unit_result.surface_position, unit_result.surface_load,
        strokes_per_minute=8.0, discharge_pressure=unit_result.discharge_pressure,
        wellhead_pressure=1.0e6,
    )
    pump_card.pump_stroke / IN              # percurso do pistão, in
    pump_card.pump_load                     # carga na haste de fundo ao longo do ciclo, N
    ```

    Uma posição medida traz ruído, que este cálculo amplificaria: 2 mm de ruído em uma
    carta de 1.500 pontos põem na carta de fundo um erro de 20 a 40 % da carga de
    fluido. Por isso `diagnose` usa apenas os 20 primeiros harmônicos da posição
    (`position_harmonics`), que contêm por inteiro o movimento de uma unidade de
    bombeio de viga, e a carga completa, cujo ruído não é amplificado. Aumente esse
    número para um movimento com reversões bruscas, como o de uma unidade de curso
    longo.

    A carta tem de ser exatamente um ciclo, e o ponto que vem depois do último é o
    primeiro. `diagnose` trata a carta como periódica: uma carta cortada 2 % antes do
    fim do ciclo deu uma carga de fundo errada em 16 % da carga de fluido no seu pior
    ponto. Um `SimulationWarning` relata a carta cujo último ponto não leva de volta ao
    primeiro, por 1 % de um ciclo ou mais, e a que contém mais de um ciclo.

Por padrão, a simulação continua até que a carta se repita de um ciclo para o outro; um
`ConvergenceWarning` informa quando isso não aconteceu.

!!! tip "Resolução da malha"
    Por padrão, `simulate` usa passos de tempo de no máximo 5 ms, e cada carta tem um
    ponto por passo:

    ```python
    from rodlift.rodpump import default_points_per_cycle

    default_points_per_cycle(rods, motion)   # passos de tempo por ciclo: 7.5 s / 5 ms (cerca de 1500)
    ```

    A coluna de hastes é dividida em células iguais, de acordo com o passo de tempo,
    quaisquer que sejam os comprimentos das suas seções; assim, uma seção de hastes de
    qualquer comprimento é resolvida, inclusive alguns metros de hastes pesadas (sinker
    bars). Com essa malha, as cargas máxima e mínima na haste polida ficam, na maioria
    dos poços, a poucos décimos de por cento dos valores obtidos com uma malha muito mais
    fina, e [menos próximas](theory/rod-pump.md#exatidao) acima de 10 ciclos/min e em
    colunas com menos de 750 m. Para conferir um resultado, reduza o passo de tempo à
    metade com
    `points_per_cycle=2 * default_points_per_cycle(rods, motion)`: o erro é
    aproximadamente proporcional ao passo de tempo, e o tempo de execução, ao número de
    passos.

### Verificações de projeto

As tensões nas hastes obtidas em uma simulação vão para o diagrama de Goodman modificado
(hastes Grau D por padrão), e a sua carta é comparada com as capacidades nominais da
designação API de uma unidade de bombeio. Aqui elas verificam `unit_result`, a simulação
com a unidade de bombeio da nota *Movimento da haste polida*:

```python
from rodlift.rodpump import SERVICE_FACTORS, check_pumping_unit, rod_string_loading

rods_check = rod_string_loading(
    unit_result, service_factor=SERVICE_FACTORS["D"]["salt_water"],  # 0.9
)
rods_check.loading_percent[0]   # seção de cima, % da tensão admissível (cerca de 68.3)
rods_check.loading_percent[1]   # seção de baixo, % (cerca de 63.4)
rods_check.in_compression    # (False, False): nenhuma seção entra em compressão efetiva
rods_check.ok                # True: dentro da tensão admissível, e sem seção em compressão

unit_check = check_pumping_unit("C-228D-213-86", unit_result)
unit_check.structure_loading_percent   # pico de carga na haste polida, % de 21,300 lbf (cerca de 57.0)
unit_check.critical_speed              # ciclos/min para este curso (cerca de 18.2)
```

Passe um resultado de `torque_analysis` como terceiro argumento para verificar também o
torque no redutor. O resultado de `simulate` sabe para qual coluna de hastes, qual
movimento e qual velocidade de bombeio ele foi calculado, de modo que nenhuma das duas
funções os pede de novo; uma coluna ou uma velocidade que não seja a do resultado é
recusada.

A verificação de Goodman usa a tensão real nas hastes. Já a compressão é avaliada pela
carga *efetiva*, a carga real mais a pressão local do fluido multiplicada pela área da
seção da haste: na extremidade inferior da coluna a carga real é negativa em todo curso
descendente (a pressão na coluna de produção empurra a ponta da haste), mas essa carga
hidrostática não é capaz de flambar uma haste, ao passo que uma carga efetiva negativa é.

Aqui a carga efetiva nunca fica negativa: seu menor valor ao longo da coluna é zero, na
bomba, enquanto a válvula de passeio está aberta. O gás livre na bomba amortece o
descarregamento: as hastes entregam a carga de fluido aos poucos, enquanto o gás é
comprimido.

A própria pressão de sucção pode vir de um nível de fluido medido por registro acústico:
pressão na cabeça do revestimento, coluna de gás e coluna de líquido no anular, aliviada
pelo gás que borbulha através dela:

```python
from rodlift.rodpump import pump_intake_pressure

pip = pump_intake_pressure(
    casing_pressure=4.0e5, fluid_level=900.0, pump_depth=1300.0,  # Pa (absoluta), m, m
    gas_sg=0.7, liquid_density=870.0,
    surface_temperature=300.0, pump_temperature=340.0,
    annular_gas_rate=2000 * units.M3_PER_DAY,  # m³/s padrão ventilados na cabeça do revestimento
    tubing_outer_diameter=2.875 * IN, casing_inner_diameter=6.184 * IN,
)
pip.intake_pressure       # Pa (cerca de 3.01e6)
pip.gradient_correction   # fator médio de correção do gradiente de líquido (cerca de 0.76)
```

## Desempenho do influxo e análise nodal

Uma curva de desempenho do influxo (IPR) fornece a vazão que o reservatório entrega a
uma dada pressão de fluxo no fundo do poço. Ajuste uma curva a um teste de produção;
aqui, a curva composta de Brown para óleo e água (índice de produtividade constante
acima do ponto de bolha e curva de Vogel abaixo dele):

```python
from rodlift.inflow import CompositeIPR

ipr = CompositeIPR.from_test(
    8.0e6, 30 * units.M3_PER_DAY,  # pressão do reservatório (Pa), vazão do teste (m³/s)
    pressure=5.0e6,                # pressão de fluxo do teste (Pa)
    bubble_point=6.0e6, water_cut=0.4,
)
ipr.rate(3.0e6) / units.M3_PER_DAY   # m³/d a 3 MPa (cerca de 45.8)
ipr.max_rate / units.M3_PER_DAY      # m³/d com pressão de fluxo nula
```

O poço com bombeio mecânico da seção anterior produz no ponto em que a vazão entregue
pela bomba, descontado o escorregamento no pistão, iguala o influxo;
`rod_pump_operating_point` encontra essa pressão de sucção da bomba (a bomba fica nos
canhoneados, a menos que se informe `pressure_below_pump`):

```python
from rodlift.nodal import rod_pump_operating_point

op = rod_pump_operating_point(
    ipr, rods, tubing, pump, motion, fluid,
    wellhead_pressure=1.0e6, pump_temperature=340.0, surface_temperature=300.0,
    damping_viscosity=0.01,
    plunger_clearance=0.006 * IN, plunger_length=48 * IN,
)
op.status                        # "ok": a vazão da bomba e o influxo coincidem aqui
op.rate / units.M3_PER_DAY       # m³/d (cerca de 37.4)
op.intake_pressure               # Pa
op.pump.peak_polished_rod_load   # N, a simulação no ponto de operação
op.pump.effective_pump_stroke / op.pump.pump_stroke   # pouco gás livre aqui (cerca de 0.99)
```

Confira `op.status`, ou `op.ok`: qualquer outro valor significa que o ponto devolvido não
é um equilíbrio entre a bomba como ela está e o reservatório (por exemplo `"pumped_off"`,
`"pump_tagging"`, `"not_pumping"` ou `"flowing"`). `op.raise_for_status()` levanta então
um `StatusError`, para o código que prefere uma exceção. Os avisos da simulação no ponto
devolvido são repassados.

Em um poço surgente, `operating_point` cruza a curva de influxo com a curva de pressão
requerida pela coluna de produção, construída a partir de perfis de pressão:

```python
from rodlift.inflow import VogelIPR
from rodlift.nodal import operating_point, tubing_outflow
from rodlift.traverse import Pipe

well = Pipe.vertical_well(depth=2000.0, diameter=2.441 * IN)
light_oil = BlackOil(api=35.0, gas_sg=0.7, gor=150.0, water_cut=0.2)
outflow = tubing_outflow(
    well, light_oil, wellhead_pressure=1.0e6,
    bottomhole_temperature=360.0, surface_temperature=300.0,
)
inflow = VogelIPR(22e6, 250 * units.M3_PER_DAY)
r = operating_point(inflow, outflow)
r.status                               # "ok": as duas curvas se encontram nesta vazão
r.rate / units.M3_PER_DAY, r.pressure  # m³/d e pressão de fluxo no fundo do poço, Pa
```

<!-- figure: nodal -->

Também aqui `r.status` só é `"ok"` quando há de fato uma interseção; `"no_flow"`,
`"inflow_above_outflow"`, `"outflow_undefined"` (a curva de pressão requerida não pôde
ser calculada até o cruzamento) e `"discontinuous"` dizem por que ela não existe. Com os
três últimos `r.rate` e `r.pressure` são NaN, e `r.last_rate` é onde a busca terminou.
[Resultados sem êxito](scope.md#resultados-sem-exito) lista todos os status e o que cada
resultado informa com cada um.

## Próximos passos

[Projeto de um poço com bombeio mecânico](well-design.md) reúne essas peças para um
poço, do teste de produção até a bomba, a coluna de hastes e a unidade de bombeio
verificadas.

As equações por trás dos cálculos desta página, com as suas hipóteses e a exatidão dos
métodos numéricos, estão nas páginas de teoria:
[propriedades dos fluidos](theory/fluid-properties.md),
[gradiente de pressão e perfil de pressão](theory/pressure-gradient.md),
[coluna de hastes e bomba](theory/rod-pump.md),
[unidade de bombeio e torque](theory/pumping-unit.md) e
[curva de influxo e análise nodal](theory/inflow-and-nodal.md).
