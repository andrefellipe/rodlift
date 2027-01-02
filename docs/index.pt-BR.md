# rodlift

**Bombeio mecânico, escoamento multifásico em poços e propriedades de fluidos black-oil em Python.**

O rodlift é uma biblioteca de código aberto para engenharia de produção de petróleo. A
partir do fluido, dos equipamentos e do reservatório de um poço, ela calcula a pressão
ao longo da coluna de produção, a vazão com que o poço flui ou é bombeado, as cargas nas
hastes e na unidade de bombeio e a carta na bomba. Cada método é implementado como foi
publicado e cita a sua fonte. [Por que o rodlift](why.md) diz para que a biblioteca
serve e como ela se compara com outras ferramentas abertas.

Ela precisa do Python 3.11 ou mais recente, e o NumPy é a sua única dependência:

```bash
pip install rodlift
```

!!! info "Sobre esta tradução"
    As páginas de guia e de teoria estão traduzidas. A [referência da API](api/black_oil.md), a
    página de [verificação](verification.md) e o [histórico de mudanças](changelog.md)
    estão em inglês, assim como os nomes das funções e dos argumentos.

## Um bombeio mecânico em uma chamada

Uma bomba a 1.300 m, com hastes de dois diâmetros:

```python
from rodlift import units
from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    Pump, RodSection, RodString, SurfaceMotion, Tubing, simulate,
)

IN = units.INCH  # uma polegada, em metros
rods = RodString(
    (  # a seção de cima primeiro
        RodSection(length=600.0, diameter=0.875 * IN),
        RodSection(length=700.0, diameter=0.75 * IN),
    ),
    polished_rod_diameter=1.25 * IN,
)
result = simulate(
    rods,
    Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True),
    Pump(plunger_diameter=1.75 * IN, dead_space=0.5),
    SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0),
    BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.4),
    intake_pressure=1.5e6, wellhead_pressure=1.0e6,     # Pa
    pump_temperature=340.0, surface_temperature=300.0,  # K
    damping_viscosity=0.01,                             # Pa·s
)
print(f"{result.liquid_rate / units.M3_PER_DAY:.1f} m³/d")
print(f"{result.peak_polished_rod_load / 1e3:.1f} kN")
```

que imprime o líquido que a bomba entrega e a maior carga na haste polida:

```text
21.8 m³/d
55.4 kN
```

<!-- figure: home_cards -->

O resultado tem as duas cartas da figura: a carga na haste polida ao longo de um ciclo e
a carga na bomba, com o gás na sua câmara. A equação da onda das hastes liga uma à
outra.

## Três caminhos

### Você tem um poço

[Primeiros passos](getting-started.md) acompanha um poço em Python, do seu fluido e do
seu teste de produção até um bombeio mecânico com as cargas verificadas. Os guias
seguintes vão além: [a simulação](rod-pump-simulation.md), [a escolha de uma bomba e de
uma velocidade](well-design.md), [uma tabela de muitos poços](tables.md). Sem escrever
Python, [o comando `rodlift`](cli.md) recebe um poço de [um arquivo de caso](case.md), e
[um assistente de IA](mcp.md) pode fazer os cálculos em uma conversa.

### Você estuda métodos, ou publica com eles

[Validação](validation.md) compara os métodos com exemplos publicados, com outros
pacotes e com poços medidos. A [situação da verificação](verification.md) tem a fonte e
a evidência de cada um, e as páginas de teoria, as suas equações. [Escopo e
limitações](scope.md) diz o que os modelos deixam de fora, e [Como citar](citing.md), o
que citar.

### Você quer mudar alguma coisa

O [CONTRIBUTING.md](https://github.com/andrefellipe/rodlift/blob/main/CONTRIBUTING.md)
(em inglês) tem os passos, e [Decisões de projeto](design.md), as razões do que a
biblioteca é. O que vem a seguir está nos
[marcos](https://github.com/andrefellipe/rodlift/milestones) do repositório, um por
versão, e na [issue do roteiro](https://github.com/andrefellipe/rodlift/issues/119), que
diz para que serve cada versão (em inglês).

## O que ela tem

- **Fluidos**: as propriedades de um óleo black-oil com o seu gás e a sua água, por
  correlações publicadas que você escolhe.
- **Escoamento em poços e dutos**: 25 correlações para o gradiente de pressão, e a
  pressão e a temperatura ao longo de um duto, a partir de qualquer das pontas.
- **Bombeio mecânico**: as cartas, a vazão e as cargas pela equação da onda; a carta de
  fundo a partir de uma carta de superfície medida; o torque no redutor; o
  escorregamento; e as verificações das hastes e da unidade de bombeio.
- **O poço inteiro**: curvas de influxo, e o ponto de operação de um poço surgente ou
  com bombeio mecânico.
- **Em volta da biblioteca**: o comando `rodlift`; o servidor `rodlift-mcp`, que oferece
  os cálculos a um assistente de IA pelo Model Context Protocol; e
  [gráficos](getting-started.md#8-graficos) dos resultados.

## Com o que você pode contar

- **Física publicada.** Cada método implementa as equações da sua publicação. Onde o
  rodlift se afasta delas ou as combina de forma própria, a documentação informa
  ([situação da verificação](verification.md)).
- **Conferências.** Exemplos resolvidos das publicações, uma implementação de referência
  mantida à parte, outros pacotes de código aberto, e identidades físicas com testes
  baseados em propriedades ([Validação](validation.md)).
- **Unidades SI** em todas as funções públicas, com conversores para as unidades de
  campo em [`rodlift.units`](units.md).
- **Uma interface estável.** A partir da versão 1.0, um nome público só é renomeado ou
  removido em uma nova versão principal, depois de uma descontinuação ([Estabilidade da
  API](scope.md#estabilidade-da-api)).
- **Arrays e tipos.** As propriedades dos fluidos aceitam números ou arrays NumPy; as
  correlações de escoamento, os perfis de pressão e o bombeio mecânico trabalham com um
  estado ou um poço por vez. O pacote inclui `py.typed` e passa no `mypy --strict`.
