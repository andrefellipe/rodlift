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

rs = oil.solution_gor(8e6, 350.0, api=35, gas_sg=0.8, method="glaso")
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
  de K).
- o próprio `RodliftWarning` — um perfil de pressão ou uma simulação de bombeio parou
  antes do fim, ou um resultado é incomum (por exemplo, um pistão que quase não se
  move); veja o campo `status` do resultado.

Se preferir mais rigor, transforme os avisos em erros com o módulo padrão `warnings`:

```python
import warnings
from rodlift.exceptions import RodliftWarning

warnings.simplefilter("error", RodliftWarning)
```

## Um perfil de pressão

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
    liquid_rate=300 / 86400,           # 300 m³/d de líquido em condições de tanque, em m³/s
    pressure=1.5e6,                    # pressão na cabeça do poço, Pa
    start="outlet",                    # marcha para baixo, contra o escoamento
    inlet_temperature=units.degc_to_k(80),
    outlet_temperature=units.degc_to_k(30),
    method="hagedorn_brown_modified",
    temperature_model="shiu_beggs",
)
result.end_pressure   # pressão de fluxo no fundo do poço, Pa
result.holdup         # holdup de líquido em cada segmento
```

## Uma simulação de bombeio mecânico

Cartas dinamométricas preditivas, de superfície e de fundo:

```python
from rodlift.pvt import BlackOil
from rodlift.rodpump import Pump, RodSection, RodString, SurfaceMotion, Tubing, simulate

IN = 0.0254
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
    points_per_cycle=400,
)
result.surface_position, result.surface_load   # carta de superfície (m, N)
result.pump_position, result.pump_load         # carta de fundo (m, N)
result.peak_polished_rod_load                  # N
result.liquid_rate * 86400                     # m³/d produzidos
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
    result = simulate(
        rods, tubing, pump, unit, fluid,
        intake_pressure=1.5e6, wellhead_pressure=1.0e6,
        pump_temperature=340.0, surface_temperature=300.0, damping_viscosity=0.01,
    )
    ```

    Com o contrabalanceio da unidade, obtém-se o torque no redutor ao longo do ciclo:

    ```python
    from rodlift.rodpump import CrankCounterbalance, optimum_counterbalance, torque_analysis

    INLB = 0.112984829  # N·m por in-lb
    torque = torque_analysis(
        result, unit, CrankCounterbalance(max_moment=250_000 * INLB),
        structural_unbalance=450 * 4.448,  # N
    )
    torque.peak / INLB                      # pico do torque líquido, in-lb
    optimum_counterbalance(result, unit) / INLB   # momento que iguala os picos, in-lb
    ```

    No sentido inverso, `diagnose` calcula a carta de fundo a partir de uma carta de
    superfície, por exemplo uma carta medida, dada como posição e carga igualmente
    espaçadas no tempo ao longo de um ciclo (aqui, a carta simulada):

    ```python
    from rodlift.rodpump import diagnose

    pump_card = diagnose(
        rods, result.surface_position, result.surface_load,
        strokes_per_minute=8.0, discharge_pressure=result.discharge_pressure,
        wellhead_pressure=1.0e6,
    )
    pump_card.pump_stroke / IN              # curso bruto do pistão, in
    pump_card.pump_load                     # carga na haste de fundo ao longo do ciclo, N
    ```

Por padrão, a simulação continua até que a carta se repita de um ciclo para o outro; um
`ConvergenceWarning` informa quando isso não aconteceu.

### Verificações de projeto

As tensões nas hastes obtidas na simulação vão para o diagrama de Goodman modificado
(hastes Grau D por padrão), e a carta é comparada com as capacidades nominais da
designação API de uma unidade de bombeio:

```python
from rodlift.rodpump import SERVICE_FACTORS, check_pumping_unit, rod_string_loading

rods_check = rod_string_loading(
    result, rods, service_factor=SERVICE_FACTORS["D"]["salt_water"],  # 0.9
)
rods_check.loading_percent   # percentual da tensão admissível por seção, a de cima primeiro (69, 63)
rods_check.in_compression    # (False, True): as hastes de fundo são comprimidas no curso descendente

unit_check = check_pumping_unit("C-160D-173-100", result, strokes_per_minute=8.0)
unit_check.structure_loading_percent   # pico de carga na haste polida, % de 17,300 lbf (cerca de 69.5)
unit_check.critical_speed              # ciclos/min para este curso (cerca de 18.2)
```

Passe um resultado de `torque_analysis` como terceiro argumento para verificar também o
torque no redutor.

A própria pressão de sucção pode vir de um nível de fluido medido por registro acústico:
pressão na cabeça do revestimento, coluna de gás e coluna de líquido no anular, aliviada
pelo gás que borbulha através dela:

```python
from rodlift.rodpump import pump_intake_pressure

pip = pump_intake_pressure(
    casing_pressure=4.0e5, fluid_level=900.0, pump_depth=1300.0,  # Pa (absoluta), m, m
    gas_sg=0.7, liquid_density=870.0,
    surface_temperature=300.0, pump_temperature=340.0,
    annular_gas_rate=2000 / 86400,  # m³/s padrão ventilados na cabeça do revestimento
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
    8.0e6, 30 / 86400, 5.0e6,    # pressão do reservatório (Pa), vazão do teste (m³/s), pressão do teste (Pa)
    bubble_point=6.0e6, water_cut=0.4,
)
ipr.rate(3.0e6) * 86400          # m³/d a 3 MPa (cerca de 45.8)
ipr.max_rate * 86400             # m³/d com pressão de fluxo nula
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
op.rate * 86400                  # m³/d (cerca de 37.6)
op.intake_pressure               # Pa
op.pump.peak_polished_rod_load   # N, a simulação no ponto de operação
```

Em um poço surgente, `operating_point` cruza a curva de influxo com a curva de pressão
requerida pela coluna de produção, construída a partir de perfis de pressão:

```python
from rodlift.inflow import VogelIPR
from rodlift.nodal import operating_point, tubing_outflow
from rodlift.traverse import Pipe

well = Pipe.vertical_well(depth=2000.0, diameter=2.441 * IN)
oil = BlackOil(api=35.0, gas_sg=0.7, gor=150.0, water_cut=0.2)
outflow = tubing_outflow(
    well, oil, wellhead_pressure=1.0e6,
    bottom_temperature=360.0, surface_temperature=300.0,
)
r = operating_point(VogelIPR(22e6, 250 / 86400), outflow)
r.rate * 86400, r.pressure       # m³/d e pressão de fluxo no fundo do poço, Pa
```

!!! tip "Resolução da malha"
    O esquema numérico exige um espaçamento de malha de pelo menos a velocidade do som
    multiplicada pelo passo de tempo. Se uma seção de hastes ficar com menos de dois
    elementos, o rodlift avisa: aumente `points_per_cycle` (algumas centenas é o usual).

## Próximos passos

[Projeto de um poço com bombeio mecânico](well-design.md) reúne essas peças para um
poço, do teste de produção até a bomba, a coluna de hastes e a unidade de bombeio
verificadas.
