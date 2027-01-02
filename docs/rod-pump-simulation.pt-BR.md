---
description: >-
  Um bombeio mecânico simulado com o rodlift: as cartas dinamométricas, a unidade de
  bombeio pelas suas dimensões, o seu torque e o seu contrabalanceio, as verificações de
  projeto, e a carta de fundo a partir de uma carta medida.
---

# Simulação de bombeio mecânico

[Primeiros passos](getting-started.md) executa a simulação de bombeio mecânico dentro da
busca de um ponto de operação. Esta página a executa sozinha, com uma pressão de sucção da
bomba que é dada, e percorre o que ela recebe e o que devolve: o gás na bomba, uma bomba
que enche parcialmente, o espaçamento entre as válvulas, o escorregamento no pistão, o
movimento da haste polida e a malha. As seções depois da simulação tratam de uma unidade
de bombeio pelas suas dimensões, do seu torque e contrabalanceio, das verificações de um
projeto, da carta de fundo a partir de uma medida e do que se lê em uma carta de fundo.
O poço desta página é outro, com a bomba a 1.300 m.

## A simulação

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

<!-- figure: simulation_cards -->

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
válvulas: um bloqueio de gás. A simulação tem então o `status` `"not_pumping"` em vez de
`"ok"`, vazão nula e um aviso com dois percursos: o que o pistão percorre na camisa, e o
percurso que o fluido entre as válvulas leva para ir da pressão de descarga à pressão de
sucção, onde a válvula de pé abre. Uma bomba cujas hastes e coluna de produção se
alongam, sob a carga de fluido, tanto quanto a haste polida percorre termina do mesmo
modo, e também não bombeia um líquido. O aviso não nomeia nenhuma das duas causas, nem
uma solução. Onde o pistão tem quase todo o curso e o seu fluido leva mais, a bomba está
bloqueada por gás; onde ele tem pouco do curso, o alongamento ficou com o resto; e uma
bomba pode ter um pouco de cada. O percurso que o fluido leva é proporcional à menor
distância entre as válvulas, que o aviso informa, e é menor com menos gás livre na bomba
e com uma pressão de sucção mais alta.

O último ciclo de uma simulação com poucos ciclos dados (`cycles`), que parte do repouso,
pode não ser um ciclo que se repete: o pistão pode percorrer mais do que o seu fluido
leva sem que a bomba admita nada, ou a bomba pode admitir fluido e não descarregar
nenhum. O aviso diz então que o ciclo não é um que se repete.

Uma bomba também pode admitir gás que o fluido não trouxe. Onde o poço fornece menos do
que o pistão desloca, a camisa enche parcialmente com o fluido do poço, e o resto dela
fica com gás do anular na pressão de sucção. `fillage` é a parte do volume admitido que
é o fluido do poço:

```python
partly = simulate(
    rods, tubing, pump, motion, fluid,
    intake_pressure=1.5e6, wellhead_pressure=1.0e6,
    pump_temperature=340.0, surface_temperature=300.0, damping_viscosity=0.01,
    fillage=0.6,                 # do volume que a bomba admite
)
partly.liquid_rate / units.M3_PER_DAY     # m³/d entregues (cerca de 10.1)
partly.liquid_rate / result.liquid_rate   # do que a bomba que enche entrega (cerca de 46 %)
partly.liquid_fraction                    # líquido do volume admitido (cerca de 36 %)
partly.effective_pump_stroke              # m (cerca de 1.61)
```

Esse gás é comprimido com o gás livre do fluido antes que a válvula de passeio abra. A
carga fica nas hastes por mais tempo no curso descendente e então as deixa de uma vez:
com pouca pressão na sucção, uma pancada de fluido. Aqui o líquido cai mais do que o
enchimento, porque o curso efetivo também é mais curto: fica mais gás entre as válvulas
para se expandir no curso ascendente.
[A bomba que enche parcialmente](theory/rod-pump.md#a-bomba-que-enche-parcialmente) tem o
modelo, e `rod_pump_operating_point` encontra o enchimento de um poço em pump-off, com o
qual a bomba entrega o que o reservatório fornece.

`dead_space` é a distância entre as válvulas com a haste polida no fim do curso
descendente e a coluna de hastes em repouso. Em operação o pistão desce além dessa
posição, aqui 11,9 cm, e `min_valve_spacing` é a distância que resta:

```python
pump.dead_space - result.min_valve_spacing   # descida do pistão além da posição de repouso, m (cerca de 0.119)
```

Com `dead_space=0.05` o pistão alcançaria a válvula de pé. A simulação o diz com um
`SimulationWarning` ([Avisos](getting-started.md#avisos)), que é registrado aqui: o
`status` é `"pump_tagging"` (batida da bomba), a vazão não tem valor (NaN) e
`min_valve_spacing` vale −0,042, o espaçamento entre as válvulas que falta à bomba
(4,2 cm). `respaced_liquid_rate` é a vazão da bomba com esse espaçamento a mais:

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
    preliminares; `SurfaceMotion.harmonic(...)` fornece o movimento harmônico simples. O
    movimento de uma unidade específica vem das
    [suas dimensões](#uma-unidade-de-bombeio-pelas-suas-dimensoes).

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

## Uma unidade de bombeio pelas suas dimensões

`PumpingUnit` é o movimento de uma unidade específica, a partir das dimensões que a API
Spec 11E nomeia: o raio da cabeça da unidade `a`, a distância `c` do mancal central ao
mancal do equalizador, a biela `p`, o raio da manivela `r`, e a distância `k` do eixo da
manivela ao mancal central, com a sua parte horizontal `i`. Ele toma o lugar do
`SurfaceMotion`:

```python
from rodlift.rodpump import PumpingUnit

unit = PumpingUnit(
    geometry="class_i",  # convencional; "class_iii" ou "air_balanced"
    a=111 * IN, c=96.05 * IN, p=114 * IN, r=37 * IN, k=151.34 * IN, i=96 * IN,
    strokes_per_minute=8.0,
)
unit.stroke_length                      # m (cerca de 2.24)
unit.torque_factor(1.0)                 # m, a 1 rad depois do ponto morto inferior (cerca de 1.14)
unit_result = simulate(
    rods, tubing, pump, unit, fluid,
    intake_pressure=1.5e6, wellhead_pressure=1.0e6,
    pump_temperature=340.0, surface_temperature=300.0, damping_viscosity=0.01,
)
```

O fator de torque é o torque no eixo da manivela por unidade de carga na haste polida.
[Unidade de bombeio e torque](theory/pumping-unit.md) traz as equações desta seção e da
próxima.

## Torque no redutor e contrabalanceio

`torque_analysis` fornece o torque no redutor ao longo do ciclo de `unit_result`, com o
contrabalanceio da unidade. Aqui o momento máximo dos contrapesos é de 250.000 in·lbf, e
a unidade é uma C-228D-213-86, com um redutor de 228.000 in·lbf:

```python
from rodlift.rodpump import (
    CrankCounterbalance, optimum_counterbalance, parse_unit_designation, torque_analysis,
)

rating = parse_unit_designation("C-228D-213-86")
unbalance = 450 * units.LBF             # desbalanceio estrutural da unidade, 450 lbf, em N
torque = torque_analysis(
    unit_result, unit, CrankCounterbalance(max_moment=250_000 * units.IN_LBF),
    structural_unbalance=unbalance,
)
torque.peak / units.IN_LBF              # pico do torque líquido, in·lbf (cerca de 3.08e5)
torque.peak / rating.torque_rating      # da capacidade do redutor (cerca de 135 %)
torque.minimum / units.IN_LBF           # o menor torque líquido, no curso descendente, in·lbf (cerca de -1.52e5)
```

<!-- figure: simulation_torque -->

A figura mostra `torque.net` e as suas duas parcelas ao longo de uma volta da manivela:
o torque da carga das hastes (`torque.rod`) e o dos contrapesos, que se opõe a ele.
Estes contrapesos são leves demais para o poço. O torque líquido tem o seu pico no curso
ascendente, acima da capacidade do redutor, e fica abaixo de zero no curso descendente,
em que as hastes, ao descer, giram a manivela. `optimum_counterbalance` fornece o
momento com o qual os dois cursos têm o mesmo pico:

```python
moment = optimum_counterbalance(unit_result, unit, structural_unbalance=unbalance)
moment / units.IN_LBF                   # momento máximo dos contrapesos, in·lbf (cerca de 3.95e5)
balanced = torque_analysis(
    unit_result, unit, CrankCounterbalance(max_moment=moment), structural_unbalance=unbalance,
)
balanced.peak / units.IN_LBF            # o pico dos dois cursos, in·lbf (cerca de 1.82e5)
balanced.peak / rating.torque_rating    # da capacidade do redutor (cerca de 80 %)
```

O fabricante da unidade informa o desbalanceio estrutural, com o seu sinal. As duas
funções o recebem: um momento calculado sem ele não iguala os dois picos.

## Verificações de projeto

As tensões nas hastes obtidas em uma simulação vão para o diagrama de Goodman modificado
(hastes Grau D por padrão), e a sua carta e o seu torque são comparados com as
capacidades nominais da designação API de uma unidade de bombeio. Aqui as duas
verificações são de `unit_result`, a simulação com a unidade de bombeio das seções
acima:

```python
from rodlift.rodpump import SERVICE_FACTORS, check_pumping_unit, rod_string_loading

SERVICE_FACTORS["D"]["salt_water"]   # 0.9
rods_check = rod_string_loading(
    unit_result, service_factor=SERVICE_FACTORS["D"]["salt_water"]
)
rods_check.loading_percent[0]   # seção de cima, % da tensão admissível (cerca de 68.3)
rods_check.loading_percent[1]   # seção de baixo, % (cerca de 63.4)
rods_check.in_compression    # (False, False): nenhuma seção entra em compressão efetiva
rods_check.ok                # True: dentro da tensão admissível, e sem seção em compressão

unit_check = check_pumping_unit(rating, unit_result, balanced)
unit_check.torque_loading_percent      # pico do torque líquido, % de 228,000 in·lbf (cerca de 79.7)
unit_check.structure_loading_percent   # pico de carga na haste polida, % de 21,300 lbf (cerca de 57.0)
unit_check.critical_speed              # ciclos/min para este curso (cerca de 18.2)
unit_check.ok                          # True
check_pumping_unit(rating, unit_result, torque).ok   # False: o torque com 250,000 in·lbf
```

`check_pumping_unit` também aceita a própria designação no lugar de `rating`. O torque
pode ser omitido: `torque_loading_percent` fica então sem valor (NaN), e `ok` nada diz
do redutor. O resultado de `simulate` sabe para qual coluna de hastes, qual movimento e
qual velocidade de bombeio ele foi calculado, de modo que nenhuma das duas funções os
pede de novo; uma coluna ou uma velocidade que não seja a do resultado é recusada.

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

## Da carta medida à carta de fundo

`diagnose` faz o caminho inverso: a partir de uma carta de superfície, por exemplo uma
carta medida, calcula a carta de fundo. Ele recebe a posição e a carga igualmente
espaçadas no tempo ao longo de um ciclo. Aqui elas são as da carta simulada de
`unit_result`:

```python
from rodlift.rodpump import diagnose

pump_card = diagnose(
    rods, unit_result.surface_position, unit_result.surface_load,
    strokes_per_minute=8.0, discharge_pressure=unit_result.discharge_pressure,
    wellhead_pressure=1.0e6,
)
pump_card.plunger_travel / IN           # percurso do pistão, in (cerca de 80.3)
pump_card.pump_load                     # carga na haste de fundo ao longo do ciclo, N
```

Uma posição medida traz ruído, que este cálculo amplificaria: 2 mm de ruído em uma carta
de 1.500 pontos põem na carta de fundo um erro de 20 a 40 % da carga de fluido. Por isso
`diagnose` usa apenas os 20 primeiros harmônicos da posição (`position_harmonics`), que
contêm por inteiro o movimento de uma unidade de bombeio de viga, e a carga completa,
cujo ruído não é amplificado. Aumente esse número para um movimento com reversões
bruscas, como o de uma unidade de curso longo.

A carta tem de ser exatamente um ciclo, e o ponto que vem depois do último é o primeiro.
`diagnose` trata a carta como periódica: uma carta cortada 2 % antes do fim do ciclo deu
uma carga de fundo errada em 16 % da carga de fluido no seu pior ponto. Um
`SimulationWarning` relata a carta cujo último ponto não leva de volta ao primeiro, por
1 % de um ciclo ou mais, e a que contém mais de um ciclo.

## A leitura de uma carta de fundo

`read_pump_card` tira de uma carta de fundo o que um analista lê nela: os cursos, a carga
de fluido, a pressão de sucção que a carga de fluido dá, e se a bomba está cheia, com
interferência de gás ou com pancada de fluido. Aqui ela lê a carta de `result`, a
primeira simulação desta página:

```python
from rodlift.rodpump import read_pump_card

reading = read_pump_card(
    result.pump_position, result.pump_load,
    plunger_diameter=pump.plunger_diameter,
    discharge_pressure=result.discharge_pressure,
    gas_sg=fluid.gas_sg, pump_temperature=340.0,   # para o curso de gás e o de líquido
    min_valve_spacing=result.min_valve_spacing,
)
reading.intake_pressure / 1e6   # MPa (cerca de 1.50): a pressão da simulação
reading.gross_stroke            # curso do pistão na camisa, m (cerca de 2.30)
reading.net_stroke              # da abertura da válvula de passeio para baixo, m (cerca de 1.34)
reading.fillage                 # curso útil sobre curso total (cerca de 58 %)
reading.liquid_stroke           # a parte do curso útil que é líquido, m (cerca de 1.25)
reading.condition               # "gas_interference"
```

A carga de fluido é a distância entre as duas linhas de carga da carta, e a pressão de
sucção é a pressão de descarga menos a carga de fluido dividida pela área do pistão
(Gibbs 2012). A válvula de passeio abre 1,34 m acima do fim de um curso de 2,30 m: esse é
o enchimento da carta, 58 %, em uma bomba que admite todo o fluido que consegue. Ele não
é o `fillage` de `simulate`, que é uma parte do volume admitido: a carta de `partly`, a
simulação com `fillage=0.6`, tem um enchimento de 31 %. Parte do curso útil ainda é gás.
Com a densidade do gás, a temperatura e a distância entre as válvulas, a função dá o
curso de líquido: 1,25 m aqui, contra o 1,27 m de líquido que a simulação admite à
pressão de sucção. A distância é a menor do ciclo, `min_valve_spacing` do resultado
(0,38 m), e não `dead_space` da bomba, a distância com as hastes em repouso (0,5 m). A
simulação de uma bomba que bate tem um valor negativo, que a função recusa: a carta de
uma simulação assim é a da mesma bomba com o espaçamento entre as válvulas que lhe
falta, e é lida com 0.

Uma carta que `diagnose` calculou é lida do mesmo modo. A da seção acima:

```python
measured = read_pump_card(
    pump_card.pump_position, pump_card.pump_load,
    plunger_diameter=pump.plunger_diameter,
    discharge_pressure=unit_result.discharge_pressure,
)
measured.intake_pressure / 1e6  # MPa (cerca de 1.42): a simulação foi feita a 1.5
measured.fillage                # (cerca de 57 %)
```

A pressão de sucção é uma diferença pequena entre dois números grandes: a carga de fluido
desta carta é 0,7 % maior que a da carta da simulação, e isso é o 0,08 MPa.
[Escopo e limitações](scope.md#bombeio-mecanico) diz do que uma diferença dessas depende,
e o que a leitura não diz.
[A página de teoria](theory/rod-pump.md#a-leitura-de-uma-carta-de-fundo) tem as
equações, e as regras pelas quais as linhas de carga e a abertura da válvula são lidas.
