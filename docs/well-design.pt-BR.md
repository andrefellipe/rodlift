# Projeto de um poço com bombeio mecânico

Este guia percorre o projeto de um poço com bombeio mecânico do início ao fim: o que o
reservatório consegue entregar, que diâmetro de bomba e que velocidade de bombeio
alcançam essa vazão, e se as hastes e a unidade de bombeio suportam as cargas. Cada
etapa usa uma função pública do rodlift, e a suíte de testes confere cada número que um
exemplo dá, nos comentários e no texto.

O poço: bomba assentada a 1.200 m (3.937 ft), coluna de produção de 2⅞ in ancorada perto
da bomba, óleo de 32 °API com 50 % de água e um teste de produção de 150 bbl/d com
pressão de fluxo no fundo de 800 psi e pressão estática do reservatório de 1.500 psi.

## 1. O que o reservatório consegue entregar

A curva de influxo de Vogel, ajustada ao teste, fornece a vazão para qualquer pressão de
fundo. Aqui ela é usada para o líquido total, a prática usual em poços bombeados que
produzem água:

```python
from rodlift import units
from rodlift.inflow import VogelIPR
from rodlift.pvt import BlackOil

IN, PSI = units.INCH, units.PSI
BPD = units.BBL_PER_DAY  # m³/s por bbl/d
LBF = units.LBF  # N por lbf

fluid = BlackOil(api=32.0, gas_sg=0.75, gor=60.0, water_cut=0.5)  # RGO em m³/m³
ipr = VogelIPR.from_test(1500 * PSI, 150 * BPD, pressure=800 * PSI)
ipr.max_rate / BPD               # bbl/d com pressão de fundo nula (cerca de 225)
```

Portanto, o poço produz no máximo cerca de 225 bbl/d, e só com a pressão de sucção da
bomba rebaixada até perto de zero.

## 2. A coluna de hastes, a coluna de produção e a unidade de bombeio

Uma coluna de hastes Grau D com duas seções (⅞ in sobre ¾ in), a coluna de produção e
uma unidade de bombeio convencional (Classe I), descrita pelas suas dimensões da API
Spec 11E:

```python
from rodlift.rodpump import PumpingUnit, RodSection, RodString, Tubing

rods = RodString(
    (
        RodSection(length=480.0, diameter=0.875 * IN),
        RodSection(length=720.0, diameter=0.75 * IN),
    ),
    polished_rod_diameter=1.25 * IN,
)
tubing = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True)


def pumping_unit(strokes_per_minute: float) -> PumpingUnit:
    return PumpingUnit(
        geometry="class_i",
        a=111 * IN, c=96.05 * IN, p=114 * IN, r=37 * IN, k=151.34 * IN, i=96 * IN,
        strokes_per_minute=strokes_per_minute,
    )


pumping_unit(8.0).stroke_length / IN   # curso da haste polida, in (cerca de 88.3)
```

## 3. Diâmetro da bomba e velocidade de bombeio

Para cada diâmetro de pistão e cada velocidade candidatos, `rod_pump_operating_point`
encontra a pressão de sucção da bomba em que a vazão entregue pela bomba, descontado o
escorregamento no pistão, iguala o que o reservatório fornece. A função roda a simulação
pela equação da onda em cada pressão tentada, de modo que as cargas mostradas adiante
vêm da mesma simulação:

```python
from rodlift.nodal import rod_pump_operating_point
from rodlift.rodpump import Pump


conditions = dict(
    wellhead_pressure=100 * PSI,
    pump_temperature=330.0,         # K
    surface_temperature=300.0,      # K
    damping_viscosity=0.005,          # Pa·s, para o amortecimento entre hastes e fluido
    pressure_below_pump=30 * PSI,   # líquido entre a bomba e os canhoneados
    plunger_clearance=0.004 * IN,   # folga diametral, para o escorregamento
    plunger_length=48 * IN,
)
designs = {}
for diameter, speed in [(1.5, 8.0), (1.75, 8.0), (2.0, 8.0), (2.0, 10.0)]:
    pump = Pump(plunger_diameter=diameter * IN, dead_space=0.5)
    op = rod_pump_operating_point(
        ipr, rods, tubing, pump, pumping_unit(speed), fluid, **conditions
    )
    designs[diameter, speed] = op
    print(f"{diameter} in, {speed:4.1f} spm: {op.rate / BPD:5.1f} bbl/d, "
          f"intake {op.intake_pressure / PSI:4.0f} psi")
```

que imprime (`spm` são ciclos por minuto, e `intake` é a pressão de sucção)

```text
1.5 in,  8.0 spm: 135.5 bbl/d, intake  857 psi
1.75 in,  8.0 spm: 162.8 bbl/d, intake  686 psi
2.0 in,  8.0 spm: 179.5 bbl/d, intake  562 psi
2.0 in, 10.0 spm: 192.8 bbl/d, intake  447 psi
```

Uma bomba pequena deixa a pressão de sucção alta e boa parte do potencial do poço sem
uso. O pistão de 2 in a 10 ciclos/min é o que mais produz, cerca de 193 bbl/d; a curva
de influxo vai se achatando em direção ao seu máximo de 225 bbl/d, de modo que bombas
maiores acrescentariam pouco.

Quanto menor a pressão de sucção, maior a parcela de gás livre no que entra na bomba:
43 % do volume a 447 psi, contra 19 % a 857 psi. Esse gás é comprimido antes que a
válvula de passeio abra, e o que resta entre as válvulas se expande antes que a válvula
de pé abra; assim, a bomba admite fluido em 91 % do seu curso no último projeto, contra
97,9 % no primeiro. As vazões acima são o líquido que entra ao longo desse curso efetivo:

```python
from rodlift.rodpump import free_gas_fraction

first, last = designs[1.5, 8.0], designs[2.0, 10.0]
free_gas_fraction(fluid, pressure=last.intake_pressure, temperature=330.0)   # (cerca de 43 %)
free_gas_fraction(fluid, pressure=first.intake_pressure, temperature=330.0)  # (cerca de 19 %)
last.pump.effective_pump_stroke / last.pump.pump_stroke     # (cerca de 91 %)
first.pump.effective_pump_stroke / first.pump.pump_stroke   # (cerca de 97.9 %)
```

Cada resultado informa o seu `status`: `"ok"` significa que a vazão entregue pela bomba
e o influxo coincidem na pressão de sucção devolvida, e qualquer outro valor diz por que
não coincidem (poço em pump-off, bomba que bate, poço que surgiria). `op.ok` só é
verdadeiro para `"ok"`, e [Resultados sem êxito](scope.md#resultados-sem-exito) lista os
demais. A função também repassa os avisos da simulação no ponto que devolve.

## 4. A unidade de bombeio suporta?

O contrabalanceio que iguala os picos de torque dos cursos ascendente e descendente, o
torque no redutor ao longo do ciclo e as capacidades nominais da unidade, lidas da sua
designação API Spec 11E (C-228D-213-86: redutor de 228.000 in·lbf, estrutura de
21.300 lbf e curso máximo nominal de 86 in; o curso exato do furo mais externo da
manivela é o de 88,3 in calculado acima):

```python
from rodlift.rodpump import (
    CrankCounterbalance, check_pumping_unit, optimum_counterbalance, torque_analysis,
)


def check_unit(diameter: float, speed: float):
    result = designs[diameter, speed].pump  # a simulação no ponto de operação
    unit = pumping_unit(speed)
    moment = optimum_counterbalance(result, unit)
    torque = torque_analysis(result, unit, CrankCounterbalance(max_moment=moment))
    return check_pumping_unit("C-228D-213-86", result, torque)


fast = check_unit(2.0, 10.0)
fast.torque_loading_percent      # redutor, % da capacidade nominal (cerca de 76.4)
fast.speed_loading_percent       # % da velocidade crítica (cerca de 55)
```

A 10 ciclos/min o redutor trabalha a cerca de três quartos da sua capacidade nominal e
a unidade opera a 55 % da velocidade crítica: dentro das capacidades. A 8 ciclos/min a
mesma bomba produz 179 bbl/d, 7 % a menos, com o redutor a 71 % da sua capacidade:

```python
1 - designs[2.0, 8.0].rate / designs[2.0, 10.0].rate     # vazão que se deixa de produzir (cerca de 7 %)
(designs[2.0, 10.0].rate - designs[2.0, 8.0].rate) / BPD  # a mesma, em bbl/d (cerca de 13.3)
slow = check_unit(2.0, 8.0)
slow.torque_loading_percent      # redutor, % da capacidade nominal (cerca de 71)
slow.structure_loading_percent   # estrutura, % da capacidade nominal (cerca de 51.5)
slow.speed_loading_percent       # % da velocidade crítica (cerca de 44)
```

A velocidade crítica é aquela acima da qual as hastes não conseguiriam acompanhar a
descida da cabeça da unidade no curso descendente; a 44 % dela, a unidade está longe
desse limite. O projeto aqui fica com a bomba de 2 in a 8 ciclos/min: os últimos 13,3 bbl/d
custariam 25 % mais ciclos e, com eles, mais desgaste das hastes, da bomba e do redutor
(os 10 ciclos/min continuam disponíveis, dentro das capacidades, se a produção adicional
compensar):

```python
op = designs[2.0, 8.0]
op.status                        # "ok": bomba e reservatório em equilíbrio
op.rate / BPD                    # bbl/d (cerca de 179.5)
op.intake_pressure / PSI         # psi (cerca de 562)
op.slippage / BPD                # escorregamento no pistão, bbl/d (cerca de 1.6)
result = op.pump
result.surface_load.max() / LBF  # pico de carga na haste polida, lbf (cerca de 10960)
result.effective_pump_stroke / result.pump_stroke   # parte do curso em que a bomba admite fluido (cerca de 93.5 %)
```

## 5. As hastes suportam?

`rod_string_loading` coloca as tensões máxima e mínima de cada seção no diagrama de
Goodman modificado, aqui com o fator de serviço da API para hastes Grau D em água
salgada:

```python
from rodlift.rodpump import SERVICE_FACTORS, rod_string_loading

rod_check = rod_string_loading(
    result, service_factor=SERVICE_FACTORS["D"]["salt_water"]
)
rod_check.loading_percent[0]     # seção de cima, % da tensão admissível (cerca de 61)
rod_check.loading_percent[1]     # seção de baixo, % (cerca de 57)
rod_check.in_compression         # (False, False): nenhuma seção entra em compressão efetiva
```

As duas seções ficam bem abaixo de 100 %, e nenhuma entra em compressão. A verificação
de Goodman usa a tensão real nas hastes; já a compressão é avaliada pela carga efetiva,
a carga real mais a pressão local do fluido multiplicada pela área da seção da haste.
No curso descendente a carga real nas hastes de fundo é negativa, porque a pressão na
coluna de produção empurra a ponta da haste, mas essa carga hidrostática não é capaz de
flambá-las. Uma carga efetiva negativa seria: hastes pesadas (sinker bars) ou uma seção
de fundo mais pesada são as soluções usuais quando `in_compression` acusa uma seção.

## 6. Depois da partida: conferência com o nível de fluido

Com o poço em operação, um registro acústico fornece o nível de fluido no anular.
`pump_intake_pressure` o converte em pressão de sucção (pressão na cabeça do
revestimento, coluna de gás e coluna de líquido no anular, aliviada pelo gás que sobe
pelo anular) para comparar com o projeto. O líquido dessa coluna costuma ser óleo,
embora o poço produza 50 % de água: no bombeio em regime permanente, a água já se
separou abaixo da bomba (Takacs 2015, Seção 6.2.3.2). O fluido do projeto dá a massa
específica dele, aqui na metade da coluna:

```python
from rodlift.rodpump import pump_intake_pressure

annulus = fluid.properties(pressure=230 * PSI, temperature=326.0)  # na metade da coluna
annulus.oil_density              # kg/m³ (cerca de 835)
survey = pump_intake_pressure(
    casing_pressure=50 * PSI,
    fluid_level=900.0,               # m a partir da superfície
    pump_depth=1200.0,               # m
    gas_sg=0.75,
    liquid_density=annulus.oil_density,
    surface_temperature=300.0,
    pump_temperature=330.0,
)
survey.intake_pressure / PSI     # psi (cerca de 410)
```

Aqui o registro dá cerca de 410 psi, contra os 562 psi do projeto: a bomba rebaixa o
poço mais do que o previsto. Uma pressão de sucção bem acima do valor de projeto
indicaria que a bomba não está entregando o esperado (bomba gasta, interferência de gás,
vazamento); uma pressão próxima dele confirma o projeto. `rodlift.rodpump.diagnose`
transforma então uma carta de superfície medida em uma carta de fundo, para descobrir
qual é o caso.
