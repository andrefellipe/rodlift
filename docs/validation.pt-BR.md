# Validação

O rodlift é validado de cinco formas complementares, e os seus métodos são
comparados com poços medidos.

## Dados de referência

As propriedades dos fluidos, as correlações de escoamento, os perfis de pressão e o
simulador do bombeio mecânico são comparados com dados de referência gerados por uma
implementação mantida à parte, em precisão simples, das mesmas equações publicadas. Essa
implementação não é pública e não constitui evidência independente: ela foi corrigida
junto com o rodlift sempre que uma conferência com uma publicação encontrou um erro. Os
seus dados protegem contra regressões e erros de programação; que as equações são as
publicadas é demonstrado pelos exemplos resolvidos abaixo e pelas conferências com as
fontes na [página de verificação](verification.md), que marca os métodos sem esses
dados, como as relações de influxo e o torque na caixa de redução. Os arquivos de dados
ficam em
[`tests/reference/`](https://github.com/andrefellipe/rodlift/tree/main/tests/reference)
(entradas e saídas em unidades de campo), e as tolerâncias de cada conjunto de dados, em
`tests/reference/tolerances.toml`. Como a referência roda em precisão simples, espera-se
uma concordância de algumas partes em 10⁵.

| Conjunto de dados | Casos |
|---|---|
| Razão de solubilidade (5 correlações) | 600 |
| Pressão de bolha (5 correlações) | 600 |
| Fator volume-formação do óleo (4 correlações) | 480 |
| Compressibilidade do óleo (2 correlações) | 240 |
| Viscosidade do óleo (7 de óleo morto × 4 combinações de óleo vivo/subsaturado) | 840 |
| Fator z e fator volume-formação do gás | 420 |
| Viscosidade do gás | 120 |
| Solubilidade, fator volume-formação e viscosidade da água | 240 |
| Viscosidade e tensão superficial do líquido | 360 |
| Modelo black-oil, de ponta a ponta | 288 |
| Correlações de escoamento multifásico (25 correlações × ~300 estados) | 7.495 |
| Mapas de padrões de escoamento (ascendente, quase horizontal, descendente, parede rugosa) | 5.100 |
| Perfis de pressão (poços e dutos, todas as 25 correlações, nos dois sentidos) | 150 |
| Perfis de pressão de gás úmido (fração de líquido sem escorregamento de 0,001 ou menos em todo o tubo ou em parte dele, todas as 25 correlações) | 48 |
| Simulações de bombeio mecânico (1 a 4 seções de hastes, coluna ancorada ou não, com e sem gás, batida da bomba, bombas que não bombeiam) | 69 |

Cada arquivo diz, nas primeiras linhas, de onde vem:

- `source`: a implementação de referência, e se ela rodou em precisão simples;
- `generated`: a data em que o arquivo foi escrito;
- `generator`: os 16 primeiros dígitos de um hash SHA-256 de tudo aquilo de que os
  números dependem, isto é, a implementação de referência com as correções aplicadas a
  ela e o programa que sorteia os casos e a executa. Dois arquivos com o mesmo hash vêm
  do mesmo estado da referência;
- `seed`: a semente do gerador aleatório (`default_rng`, do NumPy) que sorteou os casos
  de entrada. Os arquivos de propriedades de fluidos têm a mesma semente, porque são
  sorteados um após o outro de uma única sequência; cada um dos demais tem a sua.

As entradas de cada caso estão no próprio arquivo, de modo que uma comparação não precisa
do hash nem da semente. Eles dizem qual estado da referência produziu o arquivo, e que os
casos foram sorteados, não escolhidos. Os arquivos não são editados à mão: um mantenedor
os regenera, e `tests/test_reference_provenance.py` confere que cada um tem esses campos.

As próprias comparações são testadas. `tests/test_reference_comparisons.py` entrega a cada
uma os resultados do rodlift com um único erro, um resultado que termina antes do fim ou
um número fora por duas vezes a tolerância, e a comparação tem de falhar.

## Exemplos resolvidos publicados

Exemplos resolvidos dos livros e artigos que reproduzem os métodos fazem parte da suíte
de testes; a [página de verificação](verification.md) os lista método por método.

- Escoamento multifásico: Brill & Mukherjee (1999) e Brill & Beggs (1991)
  (`tests/flow/test_published_examples.py`).
- Propriedades de fluidos: o Exemplo B.1 de Brill & Mukherjee (1999) e os Exemplos 2.1 a
  2.7 de Brill & Beggs (1991). As correlações para as quais o primeiro não traz exemplo
  resolvido (Glasø, Kartoatmodjo & Schmidt, Beal) são avaliadas como ele as imprime, ao
  lado do rodlift (`tests/pvt/test_pvt_published_examples.py`, e
  `test_pvt_properties.py` para o Exemplo 2.2).
- Bombeio mecânico: Takacs (2015), *Sucker-Rod Pumping Handbook*, Exemplo 4.12 (cartas
  de superfície e de fundo previstas), e, da API RP 11L, os Exemplos 4.5 e 4.6
  (`tests/rodpump/test_rodpump_published_examples.py`).

O Exemplo 4.12 do manual é um poço de 6.000 ft com três diâmetros de hastes, pistão de
1,75 in e curso de 88 in a 8 ciclos por minuto, bombeando água. Ele traz uma carga máxima
na haste polida de 18.263 lbf, e a sua Fig. 4.11 mostra uma carga mínima de cerca de
6.200 lbf. O mesmo poço no rodlift:

```python
from rodlift.pvt import BlackOil
from rodlift.rodpump import Pump, RodSection, RodString, SurfaceMotion, Tubing, simulate

IN, FT, LBF = 0.0254, 0.3048, 4.4482216152605
rods = RodString(
    (
        RodSection(length=2268 * FT, diameter=0.875 * IN),
        RodSection(length=2226 * FT, diameter=0.75 * IN),
        RodSection(length=1506 * FT, diameter=0.625 * IN),
    ),
    polished_rod_diameter=1.25 * IN,
)
example = simulate(
    rods,
    Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True),
    Pump(plunger_diameter=1.75 * IN, dead_space=0.5),
    SurfaceMotion(stroke_length=88 * IN, strokes_per_minute=8.0),
    BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.99, water_sg=1.0),  # água
    intake_pressure=101_325.0, wellhead_pressure=101_325.0,
    pump_temperature=300.0, surface_temperature=300.0,
    damping_viscosity=0.0, damping_factor=0.2,
)
published_peak, published_minimum = 18_263, 6_200  # lbf
example.peak_polished_rod_load / LBF / 1000      # milhares de lbf (cerca de 18.3)
example.minimum_polished_rod_load / LBF / 1000   # milhares de lbf (cerca de 6.2)
```

<!-- figure: handbook -->

A figura é desenhada a partir de `example` quando a documentação é gerada, nas unidades
do manual, com as duas cargas dele em linhas tracejadas.

## Outros pacotes de código aberto

Onde outro pacote de código aberto tem um método na mesma forma, o rodlift é comparado
com ele: o fator de atrito e o método de Beggs & Brill com o
[fluids](https://github.com/CalebBell/fluids); o fator z e correlações das propriedades
do gás e do óleo com o [neftpy](https://github.com/unifloc/neftpy) e o
[petropt](https://pypi.org/project/petropt/). Alguns dos mesmos métodos são
comparados com o [pyResToolbox](https://github.com/mwburgoyne/pyResToolbox), um pacote
sob a GPL, e a carta de fundo a partir de uma carta de superfície com o
[ResX](https://github.com/shailesh2790/resx-engine), cada um em uma execução à parte
que instala o pacote. Ao contrário dos dados de referência, essas verificações não
dependem de nada que não seja público, e qualquer pessoa pode executá-las:

```bash
uv run --group crosscheck pytest tests/crosscheck
```

A maioria concorda em oito dígitos ou mais. Onde dois pacotes não concordam, a razão é
conhecida e está escrita: uma constante que um deles arredonda, um limite que só um
deles aplica. A [página de verificação](verification.md#public-cross-checks) traz a
tabela, as razões e os métodos que não são comparados, com o porquê.

## Invariantes físicos

Testes baseados em propriedades (Hypothesis) verificam, entre outras coisas, que

- a pressão de bolha é a inversa exata da razão de solubilidade em todas as correlações,
  até a pressão padrão, a menor pressão de bolha;
- a razão de solubilidade cresce com a pressão, e o fator volume-formação do óleo
  saturado nunca fica abaixo de 1;
- acima do ponto de bolha, o fator volume-formação do óleo cai exatamente à
  compressibilidade informada, −d ln B_o/dp = c_o, e é o mesmo quer o óleo seja
  comprimido a partir do ponto de bolha, quer a partir da última linha de uma tabela PVT
  com os seus próprios valores;
- um óleo sem gás é o limite de um cujo gás tende a zero: o mesmo ponto de bolha, fator
  volume-formação, massa específica e compressibilidade;
- a raiz de Dranchuk–Abou-Kassem satisfaz a equação de estado até a precisão da máquina,
  e z → 1 quando a pressão → 0;
- o modelo black-oil é contínuo no ponto de bolha e nunca dissolve mais gás do que o
  produzido;
- uma pressão e uma temperatura dadas como números simples, que são calculadas sem
  arrays, têm os valores do mesmo estado em um array, sozinho ou entre outros, até o
  último bit, com os mesmos avisos e os mesmos erros, em todas as correlações do modelo
  black-oil.

## Limites e saltos das correlações de escoamento

Os exemplos publicados testam cada uma das 25 correlações de gradiente de pressão em
poucos pontos de operação. Três conjuntos de testes olham para onde os métodos terminam
e para o que há entre esses pontos. O que eles encontraram está em
[Escopo e limitações](scope.md#escoamento-multifasico-e-perfis-de-pressao).

- **Limites monofásicos.** Além das frações de líquido em que o escoamento monofásico
  assume, cada método fornece o gradiente de Darcy–Weisbach do líquido sozinho, ou do
  gás com o líquido que ele carrega, quaisquer que sejam o tubo, os fluidos e a
  inclinação. Logo antes do lado do líquido, o atrito e o gradiente total de cada
  método são comparados com os do líquido sozinho em uma faixa de velocidades, tubos e
  fluidos (`tests/flow/test_liquid_end.py`, `tests/flow/test_gas_end.py`).
- **Uma coluna em repouso.** Quando as duas vazões tendem a zero em uma razão fixa, o
  gradiente que resta é o peso do líquido e do gás com o holdup do método, nos 25
  métodos, e o atrito e a aceleração somem em 22 deles
  (`tests/flow/test_column_at_rest.py`).
- **Saltos.** Cada método é percorrido ao longo de linhas de velocidade constante do
  líquido ou do gás em um poço vertical, em uma linha horizontal e em uma linha
  descendente. A varredura encontra cada fronteira entre dois padrões de escoamento e
  cada salto de 1 % ou mais do gradiente dentro de um padrão: 178 fronteiras, 45 saltos
  dentro de um padrão e 220 passagens para o escoamento monofásico. As posições e os
  tamanhos ficam guardados em
  [`tests/flow/pattern_jumps.json`](https://github.com/andrefellipe/rodlift/blob/main/tests/flow/pattern_jumps.json),
  e um teste compara o arquivo com o código, de modo que uma mudança de um método que
  desloque um salto, ou mude o seu tamanho, não passa despercebida
  (`tests/flow/test_pattern_jumps.py`).

## Poços medidos

As conferências acima mostram que o rodlift calcula cada método como ele foi publicado.
Quão perto um método chega de poços reais é outra pergunta, que um repositório próprio
responde: o [rodlift-well-study](https://github.com/andrefellipe/rodlift-well-study) (em inglês) roda os 25 métodos de gradiente de
pressão nos poços medidos de dois artigos, Aziz, Govier & Fogarasi (1972, 48 poços) e
Chierici, Ciucci & Sclocchi (1974, 31 casos), com o rodlift instalado como um usuário o
instala. Ele guarda os poços como transcritos dos artigos, com as suas fontes e como
foram conferidos, as hipóteses que os artigos deixam em aberto e as suas variações, e os
resultados de cada perfil de pressão, que a sua CI calcula de novo. Qualquer pessoa pode
rodá-lo:

```bash
git clone https://github.com/andrefellipe/rodlift-well-study
cd rodlift-well-study
uv run python -m study check
```

Os dois artigos também trazem, para cada poço, os erros dos programas da sua época, e o
estudo compara o rodlift com eles. O `aziz_govier_fogarasi` dá os erros que Aziz et al.
trazem para o seu próprio método: 8,4 % em valor absoluto na média, onde o artigo tem
8,9 %, e os dois erros de um poço diferem em 1,0 ponto na mediana, embora o artigo não
dê a densidade relativa do gás nem as temperaturas. Dois programas da época não
concordam melhor: para o método de Orkiszewski, o de Aziz et al. e o de Espanol, Holmes
& Brown (1969) diferem em 2,8 pontos na mediana em 35 desses poços, onde o `orkiszewski`
fica a 2,6 pontos do primeiro. O `chierici` não fica tão perto dos erros que Chierici et
al. trazem, 6,4 % contra 4,4 % com uma diferença mediana de 3,4 pontos: o fluido do
estudo não é ajustado aos óleos que o artigo mediu. Esses números são os da versão 0.1.0
do estudo, arquivada no Zenodo como
[10.5281/zenodo.25386603](https://doi.org/10.5281/zenodo.25386603).

Os 27 poços de Chierici et al. que produzem pela coluna têm de 7 a 1.092 m³/d de óleo,
e os dez métodos para poços não ficam na mesma ordem nos lentos e nos demais. O erro da
queda de pressão calculada, na média e em valor absoluto, em %, a partir dos resultados
de cada poço naquela versão (`results/chierici.csv`, com os menores diâmetros
internos):

| Método | 15 poços com menos de 150 m³/d de óleo | 12 poços com 150 m³/d ou mais | os 7 dos 12 com escoamento em névoa | os 5 dos 12 sem ele |
|---|---|---|---|---|
| `aziz_govier_fogarasi` | −0,6 / 3,7 | −8,7 / 11,2 | −16,3 / 16,3 | +2,0 / 4,1 |
| `chierici` | −1,1 / 4,0 | +7,4 / 9,3 | +11,4 / 13,1 | +1,8 / 4,1 |
| `hasan_kabir` | −1,4 / 4,1 | +13,9 / 19,8 | +22,7 / 31,0 | +1,5 / 4,1 |
| `duns_ros` | −2,5 / 4,3 | +6,5 / 8,9 | +10,0 / 13,1 | +1,6 / 3,0 |
| `mukherjee_brill` | −4,4 / 5,4 | +2,3 / 7,9 | +4,9 / 10,9 | −1,3 / 3,8 |
| `beggs_brill` | −3,9 / 5,5 | +5,1 / 10,1 | +9,5 / 14,4 | −0,9 / 4,0 |
| `orkiszewski_modified` | −5,2 / 7,0 | +0,8 / 9,0 | +3,1 / 11,8 | −2,4 / 5,1 |
| `orkiszewski` | −5,4 / 7,3 | −5,6 / 12,6 | −1,9 / 13,9 | −10,9 / 10,9 |
| `hagedorn_brown_modified` | −7,8 / 9,6 | +0,9 / 8,6 | +3,2 / 11,3 | −2,3 / 4,9 |
| `hagedorn_brown` | −26,9 / 26,9 | −7,7 / 14,8 | −2,8 / 14,9 | −14,6 / 14,6 |

Os poços com escoamento em névoa são os sete em que o `aziz_govier_fogarasi` tem esse
padrão de escoamento no seu mapa, e avisa disso desde a 1.2.0 (poços 9, 11, 12, 13, 19,
20 e 21); o `mukherjee_brill` para em um dos 15 poços lentos, fora do seu domínio. No
conjunto de Aziz et al., 40 dos 44 poços que o artigo não põe em dúvida produzem menos
de 80 m³/d de óleo, e os outros quatro de 175 a 294 m³/d: neles o `aziz_govier_fogarasi`
erra em −0,5 % na média e em 11,2 % em valor absoluto, o quarto dos dez (8,3 a 19,0 %).

O que o estudo encontrou para os métodos para poços, e para os erros que o primeiro
artigo traz com o nome de Hagedorn & Brown, está em *O método padrão para poços*, em
[Escopo e limitações](scope.md#escoamento-multifasico-e-perfis-de-pressao), e o que a
tabela acima diz do padrão, em *O escoamento em névoa de Aziz, Govier & Fogarasi*, na
mesma página.

Dois dos dez métodos têm outros números desde a 1.2.0, pelo que está naquela página em
*Escoamento anular de Hasan & Kabir* e em *Um líquido viscoso em Mukherjee & Brill*. O
`hasan_kabir` fica em +6,1 / 11,6 nos 12 poços mais rápidos e em +9,3 / 16,9 nos 7 com
escoamento em névoa, e nos quatro poços mais rápidos de Aziz et al., em que era o mais
distante dos dez, erra em 13,1 % em valor absoluto. O `mukherjee_brill` para em seis dos
15 poços lentos, fica em −6,8 / 6,8 nos outros nove, e para também em um dos quatro.
