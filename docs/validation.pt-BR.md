# Validação

O rodlift é validado de quatro formas complementares.

## Dados de referência

Cada correlação é comparada com dados de referência gerados por uma implementação
mantida à parte, em precisão simples, das mesmas equações publicadas. Essa implementação
não é pública e não constitui evidência independente: ela foi corrigida junto com o
rodlift sempre que uma conferência com uma publicação encontrou um erro. Os seus dados
protegem contra regressões e erros de programação; que as equações são as publicadas é
demonstrado pelos exemplos resolvidos abaixo e pelas conferências com as fontes na
[página de verificação](verification.md). Os arquivos de dados
ficam em [`tests/reference/`](https://github.com/andrefellipe/rodlift/tree/main/tests/reference)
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
  de superfície e de fundo previstas) e os Exemplos 4.5 e 4.6, da API RP 11L
  (`tests/rodpump/test_rodpump_published_examples.py`).

## Outros pacotes de código aberto

Onde outro pacote de código aberto tem um método na mesma forma, o rodlift é comparado
com ele: o fator de atrito e o método de Beggs & Brill com o
[fluids](https://github.com/CalebBell/fluids); o fator z e correlações das propriedades
do gás e do óleo com o [neftpy](https://github.com/unifloc/neftpy) e o
[petropt](https://pypi.org/project/petropt/). Ao contrário dos dados de referência,
essas verificações não dependem de nada que não seja público, e qualquer pessoa pode
executá-las:

```bash
uv run --group crosscheck pytest tests/crosscheck
```

A maioria concorda em oito dígitos ou mais. Onde dois pacotes não concordam, a razão é
conhecida e está escrita: uma constante que um deles arredonda, um limite que só um
deles aplica. A [página de verificação](verification.md#public-cross-checks) traz a
tabela, as razões e os métodos para os quais nenhum pacote foi encontrado.

## Invariantes físicos

Testes baseados em propriedades (Hypothesis) verificam, entre outras coisas, que

- a pressão de bolha é a inversa exata da razão de solubilidade em todas as correlações;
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
  arrays, têm os valores do mesmo estado em um array, até o último bit, com os mesmos
  avisos e os mesmos erros, em todas as correlações do modelo black-oil.
