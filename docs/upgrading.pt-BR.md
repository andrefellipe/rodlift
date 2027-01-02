---
description: >-
  O que muda para um código escrito para uma versão anterior do rodlift, versão por
  versão: números, erros e avisos, e os nomes que são descontinuados ou removidos.
---

# Atualização

O que muda para um código escrito para uma versão anterior, com a versão mais nova
primeiro. Leia até a versão que você tem. Cada seção diz quais números mudam, o que é
recusado ou sinalizado e antes passava, e quais nomes mudam. O [histórico de
mudanças](changelog.md) tem todas as mudanças de uma versão, com o número da sua issue.

A partir da 1.0.0, um nome público só é removido em uma nova versão principal. O que uma
versão 1.x descontinua funciona, com o seu aviso, em todas as versões 1.x, e é removido
na 2.0 ([Estabilidade da API](scope.md#estabilidade-da-api)).

## Antes de atualizar

Execute o seu código com a versão que você tem, e deixe o Python mostrar todos os avisos
de descontinuação:

```bash
python -W always::DeprecationWarning your_script.py
python -m pytest -W error::DeprecationWarning
```

Por padrão, o Python só mostra um `DeprecationWarning` que vem do script que você
executa; `-W always::DeprecationWarning` mostra também os dos módulos que o seu script
importa. Cada aviso dá o arquivo e a linha do seu código que usa a forma antiga, e a
mensagem indica o substituto e a versão que a remove. O pytest lista os avisos de uma
execução dos testes no fim, e `-W error::DeprecationWarning` faz falhar o teste que
emite um deles.

Um número que muda vem sem aviso. Execute alguns poços seus com as duas versões, e
compare o que elas dão.

## Da 1.1.0 para a 1.2.0 { #from-110-to-120 }

A 1.2.0 ainda não foi lançada: isto é o que mudou desde a 1.1.0. Nenhum nome público é
removido. Estas mudanças alteram números:

- **A viscosidade de um óleo com pouco ou nenhum gás** (#531) é menor acima do seu ponto
  de bolha, e com ela o atrito do seu escoamento. O `BlackOil` não a toma acima da
  viscosidade que o óleo tem sem o seu gás, à mesma pressão. Em óleos aleatórios sem gás
  de 12 a 45 °API, a 1 a 50 MPa, ela é menor em 23 % na mediana e em 92 % no máximo. Um
  óleo com 50 m³/m³ de gás ou mais tem a viscosidade que tinha, até 50 MPa.
- **O `dukler`** (#530, #298) lê a sua carta de holdup de outro modo entre duas curvas.
  Em 6.000 escoamentos aleatórios em nível, o holdup é menor em 3,5 % na mediana, e o
  atrito maior em 0,7 %.
- **O `hasan_kabir`** (#528) tem escoamento em bolhas em alguns escoamentos, na maior
  parte líquidos, que ele tomava por anulares. Em um poço de 3.000 m a pressão no fundo
  é de 30,1 MPa onde era de 37,0 MPa.
- **O `mukherjee_brill`** (#527) não tem valor para um líquido viscoso com o qual a sua
  equação dá um tubo cheio de líquido: em um tubo vertical, a partir de 89 mPa·s para um
  óleo de 900 kg/m³ com uma tensão superficial de 30 mN/m. Ele levanta
  `CorrelationDomainError` onde devolvia um holdup de 1, e um perfil de pressão para ali
  com o status `"out_of_correlation_domain"`. Use outro método para um óleo assim.
- **A bomba de um poço em pump-off** (#110) é simulada como ela enche. A `pump` de um
  `rod_pump_operating_point` tem as cargas e as cartas de uma bomba que enche em parte,
  onde tinha as de uma bomba cheia. A vazão e as pressões do ponto são as de antes. O
  seu status pode ser `"pump_tagging"` onde era `"pumped_off"`, e o contrário. Um ponto
  assim custava uma simulação, e custa 11 na mediana.
- **Uma bomba em que o pistão alcança a válvula de pé** (#493) tem outros resultados
  onde a sua válvula de passeio fecha uma segunda vez na descida. De 455 bombas assim em
  4.000 poços aleatórios, as cargas de 65 mudam em mais de 0,1 % da sua faixa e as de 3
  em mais de 10 %. As outras bombas têm os mesmos resultados até o último dígito.

Outras três mudam pouco. Uma execução cujos ciclos se alternam termina antes, com cargas
a até 0,03 % da sua faixa (#216). O `"astm_d341"` muda em até 5 × 10⁻⁸ (#490). E
`rodlift.pvt.oil.bubble_point_pressure` não devolve menos que a pressão padrão (#533).

O que é recusado ou sinalizado, onde antes passava:

- **Erros.** `InvalidInputError` para um argumento que não é possível em uma função de
  uma só correlação de `rodlift.pvt`, como uma razão de solubilidade negativa, uma
  viscosidade zero ou um valor infinito (#533), e para uma `tolerance` de
  `operating_point` abaixo de 2,2 × 10⁻¹⁶ (#534).
- **Avisos.** Um `CorrelationRangeWarning`, sem mudança de número, do
  `aziz_govier_fogarasi`, o método padrão para poços, em escoamento em névoa (#526); do
  `guzhov` em uma linha de gás úmido (#529); do `hasan_kabir` em escoamento anular com
  muito líquido (#528); do `mukherjee_brill` para um líquido mais viscoso que o do seu
  artigo (#527); e de `oil.undersaturated_oil_viscosity` com o método de Vazquez & Beggs
  acima de um ponto de bolha abaixo de 0,97 MPa (#531). Um `SimulationWarning` onde a
  coluna de produção acima de uma bomba é calculada como gás (#510). Um `RodliftWarning`
  de um perfil de pressão para uma `PVTTable` sem temperatura, onde a temperatura muda
  em mais de 10 K ao longo do tubo (#532). Um código que transforma avisos em erros pode
  encontrá-los.
- **Avisos que saíram, ou que dizem outra coisa.** A partir de uma fração de água de
  0,99999, nada é dito do óleo (#524). O `dukler` não dá nenhum `ConvergenceWarning`
  (#530). O aviso de uma bomba que não bombeia não tem mais as palavras `gas lock`
  (#509).

Nomes e dados:

- **O `pump_stroke` de um diagnóstico é `plunger_travel`** (#511).
  `DiagnosticResult.pump_stroke` funciona, com um `DeprecationWarning`, até a 2.0. O
  JSON do comando e o do servidor têm as duas chaves até lá.
- **Os resultados de uma bomba têm mais dois campos**, `fillage` e `liquid_fraction`
  (#110).
- **Um caso com uma `PVTTable`** tem a chave `temperature` quando é a 1.2.0 que o
  escreve, e a 1.1.0 recusa um caso que a tem (#532).

## Da 1.0.0 para a 1.1.0 { #from-100-to-110 }

Nenhum nome público é removido ou renomeado. Os números de `diagnose` mudam nos seus
últimos dígitos, com os seus dois métodos: as diferenças finitas levam a carga ao longo
da coluna (#437), e o método de Fourier faz os seus produtos em aritmética real (#436).
Mais quatro mudanças podem alcançar um programa que rodava com a 1.0.0:

- **Resultados.** `RodPumpResult.to_dict()["motion"]` tem uma chave a mais, `"type"`
  (#381). Um perfil de pressão que não consegue cumprir a sua tolerância desiste antes,
  e os números de um resultado assim, cujo status é `"not_converged"`, podem diferir
  (#428). Um fluido com um `viscosity_reference` vazio é o fluido sem ele, onde todo
  método da viscosidade do óleo morto que não usa nenhum ponto medido terminava em um
  `IndexError` (#420).
- **Erros.** `InvalidInputError` para uma coluna de hastes que uma onda de tensão leva
  mais de um ciclo de bombeio para percorrer, e de `simulate` para uma velocidade de
  bombeio de 400 ciclos/min ou mais quando `cycles` não é dado (#435); para um
  comprimento ou um diâmetro de um tubo, e para um número de um bombeio mecânico, do seu
  movimento ou de uma carta de superfície, abaixo de 1e-30 ou acima de 1e30 (#429); para
  uma curva de influxo cuja vazão máxima é zero ou infinita (#429); para um
  amortecimento com o qual os números de `diagnose` na bomba não são finitos, onde ele
  dava NaN (#429); e para um número inteiro além de um float, onde o Python levantava um
  `ValueError` ou um `OverflowError` (#423). `CorrelationDomainError` onde uma
  correlação não tem valor em um estado e a aritmética do Python falhava (#429), e de
  `simulate` para uma pressão de sucção em que o modelo do fluido não tem valor (#433).
- **Avisos.** `diagnose` dá um `UnitsWarning` ou um `SimulationWarning` para uma carta
  de superfície que é provavelmente um engano (#434). Uma correlação que está fora da
  sua carta o diz uma vez para um perfil de pressão, com a faixa do que foi lido, onde o
  dizia a cada passo (#427). Um perfil de pressão que desiste de cumprir a sua
  tolerância o diz com um `ConvergenceWarning` (#428).
- **Tempo e memória.** Um diagnóstico ocupa a memória da sua carta e não a de toda a sua
  malha, com os mesmos resultados até o último bit (#448). Um texto longo é recusado
  como uma quantidade ou como a designação de uma unidade de bombeio em um tempo
  proporcional ao seu comprimento (#461, #432).

## Da 0.7.0 para a 1.0.0 { #from-070-to-100 }

### O que a 1.0.0 remove

A 1.0.0 remove o que as versões 0.1.0 a 0.4.0 descontinuaram (#104). Cada uma destas
formas emitia um `DeprecationWarning` desde a versão que a descontinuou, e desde a 0.6.0
o aviso dizia que a forma é removida na 1.0 e indicava o que a substitui. O que a 0.6.0
descontinuou não é removido: funciona, com o seu aviso, em todas as versões 1.x, e é
removido na 2.0 (o histórico de mudanças o lista em *Deprecated* da 0.6.0).

| Na 0.x | Na 1.0 | Descontinuado na |
|---|---|---|
| `simulate(..., fluid_viscosity=...)` | `damping_viscosity=...` | 0.3.0 |
| `rod_pump_operating_point(..., fluid_viscosity=...)` | `damping_viscosity=...` | 0.3.0 |
| `rod_pump_operating_point(..., liquid_viscosity=...)` | `slippage_viscosity=...` | 0.3.0 |
| `z_factor_dranchuk_abou_kassem(..., tol=..., max_iter=...)` | `tolerance=...`, `max_iterations=...` | 0.3.0 |
| `flow_state(..., props=...)` | `properties=...` | 0.3.0 |
| `AirCounterbalance(pressure_bottom=..., pressure_top=...)`, e os atributos com esses nomes | `bottom_pressure`, `top_pressure` | 0.3.0 |
| `shiu_beggs_relaxation_distance` com os argumentos depois de `mass_rate` por posição | os mesmos argumentos pelo nome: `shiu_beggs_relaxation_distance(mass_rate, diameter=..., api=..., ...)` | 0.3.0 |
| `minimum_points_per_cycle(rods, motion)` | Nada: `simulate` resolve uma seção de hastes de qualquer comprimento. `default_points_per_cycle(rods, motion)` dá o número de pontos que ele escolhe. | 0.4.0 |
| `liquid_compressibility(fluid, pressure, temperature)` | Nada: `simulate` não a usa mais. `rodlift.pvt.oil.oil_compressibility` dá a compressibilidade do óleo. | 0.4.0 |
| o nome de método `"vasquez_beggs"` | `"vazquez_beggs"`, a grafia dos autores | 0.1.0 |
| o nome de método `"guzov_litvinov"` | `"guzhov_litvinov"` | 0.1.0 |
| os status `"under_resolved"` e `"plunger_not_converged"` de `RodPumpResult`, e `"plunger_not_converged"` de `RodPumpOperatingPoint` | Nada: não são devolvidos desde a 0.4.0. | 0.4.0 |

Uma forma antiga falha como falha um nome ou um argumento desconhecido, sem um aviso
antes:

- um argumento pelo nome antigo, ou um argumento de `shiu_beggs_relaxation_distance`
  depois de `mass_rate` por posição, levanta `TypeError`;
- uma função ou um atributo removido levanta `AttributeError`, e `ImportError` em um
  `import`;
- um nome de método antigo levanta `InvalidInputError`, cuja mensagem lista os nomes
  válidos;
- um resultado construído com um status removido levanta `InvalidInputError`. Uma
  comparação como `result.status == "under_resolved"` nunca é verdadeira, e o
  `mypy --strict` a aponta.

### Os números que mudam

- **O método padrão para poços é o `aziz_govier_fogarasi`** (#338), no lugar do
  `hagedorn_brown_modified`, em `tubing_outflow`, em `discharge_pressure` e para a
  coluna de produção em `SimulationOptions`. Onde uma bomba eleva gás e nenhum método é
  indicado, a pressão de descarga aumenta, e com ela as cargas: em *Projeto de um poço
  com bombeio mecânico* a carga máxima na haste polida é de 10.960 lbf no lugar de
  10.347. Para manter o método da 0.7.0, indique-o: `method="hagedorn_brown_modified"`
  nas duas primeiras, e
  `options=SimulationOptions(tubing_correlation="hagedorn_brown_modified")` em `simulate` e `rod_pump_operating_point`.
  [Escopo e limitações](scope.md) tem as razões, em *O método padrão para poços*.
- **A coluna de produção do bombeio mecânico tem a rugosidade de qualquer outro tubo**
  (#283), 4,572e-5 m no lugar de 1,83e-4 m. Nas simulações de oito poços a pressão de
  descarga mudou em 0,12 % no máximo; a de 1.000 m de hastes de 7/8 in em uma coluna de
  2 7/8 in cai em 0,11 % a 20 m³/d e em 8,42 % a 600. Passe `roughness=1.83e-4`, ou
  `tubing_roughness` em `SimulationOptions`, para manter a rugosidade da 0.7.0.
- **O `hagedorn_brown_modified` usa o termo de aceleração de Duns & Ros** (#270). Os
  seus números mudam onde o gás é rápido: em uma amostra de 200 poços a pressão no fundo
  cai em 3,4 % no máximo, e cinco perfis de pressão que paravam em escoamento crítico na
  cabeça do poço agora chegam ao fundo.
- **A bolha de Taylor do `orkiszewski`, do `orkiszewski_modified` e do `chierici` sobe
  em uma raiz da sua equação** (#274). Em um líquido viscoso a iteração parava longe
  dela, como a 1,73 vez a raiz em um óleo de 50 mPa·s, e os três métodos mudam ali.
- **Uma carta sem ângulos da manivela começa no ponto morto inferior** (#309) em
  `torque_analysis` e em `optimum_counterbalance`, que a liam com um passo de atraso. Dê
  `crank_angle` para manter a leitura da 0.7.0.

Mais três mudam as propriedades do fluido nos seus últimos dígitos (#334, #289, #396), e
com elas os outros resultados. Um perfil de pressão que passa por uma mudança de padrão
de escoamento pode mudar em até 10⁻⁴ da sua pressão final.

### O que é recusado ou sinalizado

- **Erros.** `InvalidInputError` para o que não é um número (#287); para uma lista ou um
  array onde um só número é esperado (#271); para uma água mais leve que a água pura e
  um separador que não está em um estado real (#273); para uma pressão, uma temperatura
  ou uma densidade que não é positiva nas funções de uma só correlação de `rodlift.pvt`
  (#272); para NaN e infinito nas entradas do bombeio mecânico e da unidade de bombeio
  (#281); para um `FlowState` que não está completo (#296); para o que uma correlação
  sua devolve, e para uma função registrada com um segundo nome (#297); para menos
  segmentos que seções, e para o que as buscas nodais não podem usar (#306); para uma
  fração de água fora de 0 a 1 em `liquid_surface_tension` (#337); para uma temperatura
  que não é positiva em `BlackOil.bubble_point` (#356); e para o resultado de `diagnose`
  nas verificações que leem uma carta simulada, que falhavam com `AttributeError`
  (#375). `CorrelationDomainError` para uma câmara da bomba onde o modelo do fluido não
  tem valor (#278); para um separador no qual o gás de Vazquez & Beggs ou o de
  Kartoatmodjo & Schmidt não tem densidade a 100 psig (#336, #368); e para uma pressão
  em que um líquido do fluido não tem fator de volume positivo, a partir de cerca de 3
  GPa ou abaixo de uma `PVTTable` íngreme (#301).
- **Avisos.** Um `CorrelationRangeWarning`, sem mudança de número, do `orkiszewski` onde
  a sua massa específica em golfadas está abaixo da massa específica sem escorregamento
  (#275), do fator z até uma temperatura pseudorreduzida de 1,022 (#267), e para uma
  água mais pesada que as cartas da água salgada (#273); e do `orkiszewski`, do
  `orkiszewski_modified` e do `chierici` abaixo de um número de Reynolds da bolha de 485
  (#274). As funções de uma só correlação de `rodlift.pvt` dão o `UnitsWarning` do
  modelo do fluido (#272), e também `BlackOil.bubble_point` (#356); um perfil de pressão
  o dá para uma vazão de líquido que escoaria a 100 m/s ou mais (#301). `diagnose` e
  `estimate_damping` dão um `SimulationWarning` para uma carta que não é um ciclo
  inteiro (#276). Um código que transforma avisos em erros pode encontrá-los.
- **Perfis de pressão e análise nodal.** `segments=n` dá exatamente `n` segmentos
  (#306). Um perfil de pressão que escolhe os seus passos segue uma mudança de padrão de
  escoamento em poucos passos onde levava milhares, e o diz no novo `diagnostics` do seu
  resultado; depois de 100.000 avaliações do gradiente, e mais 1.000 para cada seção do
  tubo, ele percorre o resto em segmentos iguais e termina como `"not_converged"` (#268,
  #326). `operating_point` devolve `"inflow_above_outflow"` ou `"outflow_undefined"` em
  dois casos que eram `"no_flow"` (#269). Um perfil de pressão que começa abaixo de uma
  atmosfera padrão é percorrido desde o seu início (#302), e um cuja pressão subiria
  acima de 1 GPa para com `"out_of_correlation_domain"` (#301).
- **Resultados do bombeio mecânico.** As cargas máximas e mínimas ao longo das hastes de
  `diagnose` têm a forma das de `simulate`, com uma mudança de diâmetro das hastes duas
  vezes em `depth`, e `rod_string_loading(...).ok` pode ser verdadeiro para uma carta
  diagnosticada (#266). `optimum_counterbalance(criterion="minimum_load_factor")`
  devolve 0 onde devolvia um momento negativo (#280). Os arrays de um `TorqueComponents`
  são somente para leitura, e uma `PVTTable` se compara por valor (#288).

## Da 0.6.0 para a 0.7.0 { #from-060-to-070 }

Nenhum nome da API foi removido ou renomeado; `rodlift.units` ganha conversores. Uma
mudança altera números que todo usuário vê:

- **Todo resultado de bombeio mecânico muda um pouco** (#159). O amortecimento das
  hastes no fluido agora muda quando uma válvula abre ou fecha, e não a partir do passo
  de tempo seguinte. Com o passo de tempo padrão, a carga máxima na haste polida muda em
  0,02 % da faixa das cargas ou menos em 99 de 100 poços; com passos de tempo muito
  maiores que o padrão, as cargas de uma carta mudam em até 2 % da sua faixa.

As outras mudanças recusam ou sinalizam o que antes passava sem uma palavra:

- **Erros.** Viscosidades medidas que um método não pode usar são recusadas com
  `InvalidInputError` quando o fluido é criado, onde davam NaN ou um óleo que engrossa
  ao ser aquecido: para o `astm_d341`, um ponto abaixo de 0,21 cSt e dois pontos dos
  quais o mais quente não é o menos viscoso (#203, #213); para o `singh`, um ponto a
  0,135 cSt ou abaixo, e um ponto medido acima de 100 °F com mais que a maior
  viscosidade da equação ali (#211).
- **Avisos.** Um `CorrelationRangeWarning`, sem mudança de número, para um escoamento
  além do fim de uma carta em oito métodos de gradiente de pressão e três funções de
  holdup (#201, #217), para o holdup de Minami & Brill abaixo das velocidades de gás dos
  seus dados (#218), para o `astm_d341` além de qualquer das pontas da sua equação
  (#203, #212), e para um ponto do `singh` que não foi medido a 100 °F (#211). Um código
  que transforma avisos em erros pode encontrá-los.
- **Perfis de pressão.** Toda seção do tubo termina em um nó na sua ponta, sem nenhum
  segmento sem comprimento (#197), e um perfil de pressão que não consegue seguir na
  última lasca de uma seção termina ali com o seu status, onde não retornava (#215).

## Da 0.5.0 para a 0.6.0 { #from-050-to-060 }

Duas mudanças não podem ser anunciadas por um aviso, e um código escrito para a 0.5.0
segue rodando com outros números até ser verificado:

- **Os arrays ao longo de um poço mudaram de sentido** (#82). Os arrays por profundidade
  de um `RodPumpResult` agora começam na superfície (`min_load[-1]` é a carga na bomba,
  e não `min_load[0]`), e os arrays de um `TraverseResult` vão sempre da entrada para a
  saída, também com `start="outlet"` (a pressão dada é `pressure[-1]`, e não
  `pressure[0]`).
- **Um valor sem sentido é NaN** (#83). `TraverseResult.end_pressure` de um perfil de
  pressão que parou antes do fim, as vazões e os cursos de uma bomba em que o pistão
  alcança a válvula de pé, e o ponto de uma busca nodal que não encontrou nenhum são
  NaN, onde eram o último número do cálculo ou 0. Verifique `result.ok`, ou chame
  `result.raise_for_status()`; o que o cálculo alcançou está em `last_pressure`,
  `last_rate` e `last_intake_pressure`.

As outras mudanças o dizem quando encontram um código antigo:

- **Erros.** Os arrays de um resultado são somente para leitura (`ValueError` em uma
  atribuição: faça uma cópia). Uma classe de entrada que recebe um texto, um booleano,
  uma lista ou um array no lugar de um número levanta `InvalidInputError` com o nome do
  campo. `torque_analysis`, `check_pumping_unit` e `rod_string_loading` recusam outra
  unidade, velocidade ou coluna de hastes que não as do resultado.
  `rod_pump_operating_point` recusa uma curva de influxo cuja fração de água não é a do
  fluido. Um `FlowState` recusa NaN em um campo opcional, que agora é `None`.
- **Enumerações.** `FlowRegime` e `FlowPattern` têm nomes como valores (`"slug"`), e não
  números: `str()`, `format()` e `json` de um membro mudam, dois membros não têm ordem
  (`<`, `sorted` e `max` deles levantam `TypeError`), e os outros usos dos números ainda
  funcionam com um `DeprecationWarning`.
- **Avisos.** Todo aviso aponta para a linha do seu código que chamou o rodlift, e o
  texto dos avisos de descontinuação mudou. `operating_point` e
  `rod_pump_operating_point` guardam em `diagnostics` o que os pontos tentados disseram,
  e avisam só do ponto devolvido.
- **Descontinuações.** Campos e argumentos por posição onde a ordem não diz nada, e os
  argumentos e atributos renomeados que o histórico de mudanças lista em *Deprecated*,
  avisam e funcionam até a 2.0. O que foi descontinuado até a 0.5.0 é removido na 1.0.
- **Nomes privados.** Doze funções auxiliares não documentadas das correlações de
  escoamento e as constantes `G` e `P_ATM` de quatro módulos têm um sublinhado no
  início.
- **Números.** A pressão de descarga de um poço com bombeio mecânico com um líquido
  viscoso em escoamento laminar aumenta (#147), e `rod_pump_operating_point` devolve
  outro ponto para uma bomba em que o pistão alcança a válvula de pé (#129). Nada mais
  devia mudar um número.

O histórico de mudanças tem as mudanças das versões anteriores à 0.6.0.
