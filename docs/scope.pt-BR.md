---
description: >-
  O que os modelos do rodlift cobrem e onde eles param: propriedades dos fluidos,
  escoamento multifásico, bombeio mecânico, influxo e análise nodal.
---

# Escopo e limitações

O rodlift implementa métodos publicados de engenharia de produção, em sua maioria
empíricos. Esta página diz o que os modelos cobrem e onde eles param, para que os
resultados sejam usados dentro dos seus limites. A [página de verificação](verification.md)
mostra, método por método, como cada um foi conferido.

## Propriedades de fluidos

- **Somente modelo black-oil.** Óleo, gás e água são descritos pelas densidades em
  condições de tanque, pela razão gás-óleo de produção e pela fração de água (BSW). Não
  há modelo composicional (equação de estado), nem tratamento de condensado ou de óleo
  volátil, nem modelo de parafinas ou asfaltenos.
- **Correlações empíricas.** Cada correlação foi ajustada a um conjunto de dados
  específico. Onde a faixa publicada de uma correlação está programada, usá-la fora
  dessa faixa emite um `CorrelationRangeWarning`; muitas correlações não têm verificação
  de faixa, e cabe ao usuário manter-se próximo das condições para as quais elas foram
  desenvolvidas.
- **Tabelas PVT de laboratório** (`PVTTable`): substituem as correlações de Rs e Bo até
  o ponto de bolha da tabela e não são extrapoladas acima dele. Acima do ponto de bolha
  o óleo é subsaturado: Rs é mantido no valor do ponto de bolha, e Bo segue as linhas da
  própria tabela até a última; além dela, o óleo é comprimido pela integral da
  correlação de compressibilidade do óleo a partir da última linha. Entre o ponto de
  bolha e a última linha, a compressibilidade informada é a inclinação da tabela,
  −(1/Bo) dBo/dp do Bo interpolado, e a câmara da bomba comprime pelas mesmas linhas o
  óleo admitido acima do ponto de bolha. Essas linhas devem ser as do óleo subsaturado,
  e a tabela deve ter uma linha no ponto de bolha: uma tabela cujo Bo cresce com a
  pressão acima do ponto de bolha é sinalizada com um `RodliftWarning` quando é criada,
  e usada como foi dada.
  Rs fica sempre entre zero e a RGO de produção; uma tabela cujo Rs no ponto de bolha
  difere da RGO de produção em mais de 1 % é sinalizada com um `RodliftWarning` quando
  o fluido é criado.
- **Uma tabela de laboratório é o óleo em uma temperatura**, a da sua amostra, e um poço
  tem muitas: um óleo que esfria encolhe e retém mais gás. Com a temperatura da amostra,
  `PVTTable(..., temperature=...)`, as correlações escolhidas de Rs e Bo dizem o que
  muda entre ela e outra: o óleo retém o que a tabela retém na pressão em que a
  correlação tem o mesmo Rs na temperatura da tabela, o ponto de bolha e as linhas acima
  dele se deslocam junto, e Bo muda como o da correlação. Isso vale o que a correlação
  vale para o óleo em questão: para um óleo leve levado de 140 °F a 200 °F, o gás em
  solução fica errado em 1 a 9 % em média, conforme a correlação, e a tabela como está
  tem 16 % a mais ([Modelling choices](verification.md#modelling-choices)). Uma tabela
  sem temperatura é usada como está em todas elas, como até a versão 1.1.
  `pressure_traverse` sinaliza isso com um `RodliftWarning` quando a temperatura muda
  mais de 10 K ao longo do tubo; 10 K abaixo da sua amostra, um óleo é cerca de 1 % mais
  denso do que a tabela diz. `BlackOil` não sinaliza, pois recebe um estado de cada vez.
  Uma tabela tem uma temperatura: o rodlift não interpola entre as tabelas de várias.
- **Uma bomba dá um salto no ponto de bolha de uma tabela de laboratório.** A câmara da
  bomba comprime um óleo admitido no ponto de bolha da sua tabela, ou acima dele, pelas
  linhas da tabela. Um óleo admitido abaixo dele retém menos gás que o óleo dessas
  linhas, e uma tabela não tem linhas para ele acima da pressão de sucção: a câmara o
  comprime pela correlação de compressibilidade do óleo. As duas não se encontram no
  ponto de bolha, de modo que os resultados de uma simulação dão um salto onde a pressão
  de sucção passa por ele, do tamanho da distância entre a correlação e as linhas. Para
  um óleo de 32 °API que encolhe 1,2 % de 6 a 18 MPa pela sua tabela e 2,0 % pela
  correlação, a vazão de quatro bombas dá um salto de 0,4 a 1,1 % em 6 MPa, e a carga
  máxima na haste polida, um de 0,5 a 2,9 %. Sem uma tabela não há salto.
- **Óleo com pouco ou nenhum gás.** As correlações de compressibilidade do óleo foram
  ajustadas a óleos com gás, acima de uma pressão mínima. Um óleo cujo ponto de bolha
  está próximo da pressão atmosférica tem a sua compressibilidade unida à de um óleo
  cru sem gás (API MPMS, Capítulo 11.2.1); um óleo sem gás é o limite de um cujo gás
  tende a zero, e é comprimido a partir da pressão atmosférica como um óleo morto.
- **Compressibilidade do óleo abaixo da do óleo sem gás.** O gás em solução torna o
  óleo mais compressível; por isso, acima do ponto de bolha, a compressibilidade do
  óleo não fica abaixo da do seu óleo sem gás (API MPMS, Capítulo 11.2.1). As
  correlações ficam abaixo dela fora dos seus dados. A de Vazquez e Beggs é negativa
  para um óleo pesado e frio com pouco gás, e emite um `CorrelationRangeWarning`. As
  duas caem com a pressão e passam pelo valor do óleo sem gás, sem aviso: a de Vazquez
  e Beggs em cerca de duas vezes o ponto de bolha (37 MPa para um óleo de 30 °API com
  89 m³/m³ de gás a 355 K), a carta de Trube em 1,7 a 3,7 vezes o ponto de bolha dos
  óleos testados. O valor do óleo sem gás não depende da pressão, enquanto a
  compressibilidade de um óleo morto cai cerca de 12 % até 20 MPa e 21 % até 40 MPa:
  nessas pressões ele é grande demais, nessa proporção, para um óleo com pouco gás.
  Uma compressibilidade medida pode ser dada como linhas de uma `PVTTable` acima do
  ponto de bolha.
- **Viscosidade de um óleo com pouco ou nenhum gás.** O gás em solução torna o óleo
  menos viscoso; por isso, acima do ponto de bolha, a viscosidade do óleo não fica acima
  da que ele tem sem o seu gás, que cresce com a pressão pela lei exponencial de Kouzel
  (1965). As correlações foram ajustadas a óleos com gás. A padrão, a de Vazquez e
  Beggs, é uma potência da pressão sobre o ponto de bolha: sozinha, ela torna um óleo de
  25 °API sem gás 3,9 vezes mais viscoso a 20 MPa e 330 K do que à pressão atmosférica
  (48,4 mPa·s em vez de 12,4), e com o limite ele tem 18,0 mPa·s. Nenhum aviso diz onde
  o limite atua. Ele é um limite e nada mais: com 5 m³/m³ de gás, o mesmo óleo ainda tem
  os 18,0 mPa·s que tem sem gás nenhum, enquanto a correlação de Beal, linear na
  pressão, dá 12,1 (`Correlations(undersaturated_oil_viscosity="beal")`). A lei de
  Kouzel foi ajustada a óleos de 1,22 a 134 mPa·s. Ela dá a óleos de 800 a 1.300 mPa·s
  de 13 a 14 % a mais a 10 MPa, e para um de 5.000 mPa·s fica acima da correlação
  padrão, que já é 18 % alta demais ali. A função `oil.undersaturated_oil_viscosity` é a
  correlação sozinha, e emite um `CorrelationRangeWarning` para a de Vazquez e Beggs
  acima de um ponto de bolha abaixo de 126 psig (0,97 MPa), a menor pressão dos dados
  deles.
- **Viscosidade do óleo morto de um óleo frio.** A correlação padrão, a de Beggs e
  Robinson, foi ajustada entre 70 e 295 °F (21 a 146 °C). Abaixo disso ela cresce muito
  depressa: a 60 °F, um óleo de 30 °API tem nove vezes a viscosidade dada pela
  correlação de Beal ou pela de Glasø, e um óleo de 15 °API a 10 °C tem 460 Pa·s. Por
  isso ela emite um `CorrelationRangeWarning` fora dessas temperaturas, que incluem a
  temperatura padrão e uma cabeça de poço ou uma linha de produção frias. Para um óleo
  frio, escolha outra correlação (`Correlations(dead_oil_viscosity="beal")`) ou informe
  viscosidades medidas. As três correlações escritas em °F (Beggs e Robinson, Glasø,
  Egbogah e Ng) não têm valor finito a 0 °F (−17,8 °C) e abaixo disso, e a de Beggs e
  Robinson até cerca de 2 °F; nesses casos elas levantam `CorrelationDomainError`.
- **Viscosidades medidas de um óleo pouco viscoso.** O método `astm_d341` traça a reta
  da ASTM D341-17 por duas viscosidades medidas. A equação da norma vale de 2 × 10⁷ até
  0,21 cSt (2,1 × 10⁻⁷ m²/s) e não tem valor de 0,2062 cSt para baixo: um ponto medido
  abaixo de 0,21 cSt é recusado com `InvalidInputError` quando o fluido é criado. Dois
  pontos dentro da faixa ainda podem ser seguidos até uma temperatura em que a reta
  deles passa abaixo de 0,21 cSt. O resultado é então o da equação no seu fim, que quase
  não cai mais com a temperatura (tende a 0,2062 cSt), e vem com um
  `CorrelationRangeWarning`.
- **Viscosidades medidas de um óleo que quase não escoa.** A mesma equação é listada
  até 2 × 10⁷ cSt (20 m²/s). Ela tem valor acima disso, e a reta do `astm_d341` é
  seguida até lá: um resultado acima de 2 × 10⁷ cSt vem com um
  `CorrelationRangeWarning`, e um ponto medido acima disso também, quando o fluido é
  criado e a cada avaliação. A reta chega a esses valores muito abaixo das temperaturas
  dos pontos (10.000 cSt a 300 K e 200 cSt a 350 K dão 4,9 × 10⁷ cSt a 250 K), onde um
  óleo pode estar abaixo do seu ponto de fluidez, do qual o método nada sabe, e onde o
  fator volume-formação de um óleo com pouco ou nenhum gás não tem valor (abaixo de
  0 °F, 255 K). As
  temperaturas das cartas da norma não são um limite à parte aqui.
- **Viscosidades medidas que não caem com a temperatura.** Dois pontos medidos em que o
  mais quente não é o menos viscoso são recusados com `InvalidInputError` pelo
  `astm_d341`, quando o fluido é criado: a reta deles subiria com a temperatura, ou
  seria horizontal, e a causa provável é uma viscosidade em outra unidade ou dois
  valores trocados. Os pontos são comparados como viscosidades cinemáticas, em que a
  reta é traçada, de modo que duas viscosidades dinâmicas que caem menos do que a massa
  específica do óleo também são recusadas.
- **Uma viscosidade medida fora de 100 °F.** O método `singh` traça a curva de
  Puttagunta, Miadonye & Singh (1992) por uma viscosidade medida. A equação publicada
  toma o ponto a 100 °F (310,93 K). Para um ponto em outra temperatura, rodlift resolve
  a mesma equação para o ponto, o que não está na publicação, e avisa com um
  `CorrelationRangeWarning`. Um ponto medido acima de 100 °F está sobre duas curvas da
  equação, e rodlift toma a de menor viscosidade a 100 °F: é a que se junta à curva
  única de um ponto a 100 °F ou abaixo. As curvas têm uma viscosidade máxima em cada
  temperatura acima de 100 °F: 2 × 10⁸ cSt a 350 K, 397 cSt a 400 K e 12 cSt a 450 K.
  Um ponto acima dela, ou um ponto com 0,135 cSt (1,35 × 10⁻⁷ m²/s) ou menos em
  qualquer temperatura, não está sobre nenhuma curva e é recusado com
  `InvalidInputError` quando o fluido é criado. A equação e as suas constantes vêm de
  dois artigos posteriores que as reproduzem; o original não foi lido, de modo que uma
  faixa que ele porventura estabeleça não é aplicada.
- **Gás com N₂, CO₂ ou H₂S.** `gas_sg` é a densidade relativa de todo o gás produzido,
  com esses componentes. O modelo não acompanha a composição do gás: o gás livre tem as
  frações deles do gás produzido em qualquer pressão, e nunca é mais leve que o metano
  com eles. Um gás cujos hidrocarbonetos seriam mais leves que o metano é sinalizado
  com um `CorrelationRangeWarning`, e um gás cujos componentes não hidrocarbonetos
  pesam, sozinhos, tanto quanto o gás é recusado.
- **O fator z de um gás perto da sua temperatura pseudocrítica.** Abaixo de uma
  temperatura pseudorreduzida de 1,0217, calculada com as constantes de Dranchuk &
  Abou-Kassem, uma isoterma da equação deles tem um trecho em que a pressão cai quando
  a massa específica sobe, de modo que algumas pressões têm três massas específicas. O
  fator z é tomado na menor enquanto ela existe, e onde ela acaba z cai para a raiz
  densa, entre pressões que diferem no quinto dígito: 0,17 logo acima de uma
  temperatura pseudorreduzida de 1,0, 0,13 em 1,01 e 0,06 em 1,02. Nenhuma escolha de
  raiz eliminaria o salto, pois a equação não tem um único valor ali. O fator
  volume-formação, a massa específica e a viscosidade do gás saltam junto: um gás de
  densidade relativa 1,2, nessa faixa abaixo de 33,4 °C, tem a 303,0 K (29,85 °C) um
  fator volume-formação 41 % menor a 4,519 MPa que a 4,518 MPa. O fator z avisa até
  1,022, o limite arredondado para cima, com esse motivo, o que fica acima da faixa
  publicada (a partir de 1,0); um perfil de pressão repassa o aviso e não diz mais nada.
- **Água.** O fator volume-formação da água é a equação de Gould, função apenas da
  pressão e da temperatura (não da salinidade nem do gás em solução); a água fria sob
  pressão tem fator menor que 1. A massa específica da água inclui o gás dissolvido
  nela, que é retirado do gás livre. Um fluido pode ser só água (`water_cut = 1`): nesse
  caso ele não produz gás, porque a razão gás-óleo conta o gás do óleo. A partir de um
  corte de água de 0,99999 o óleo é tratado como um traço: nada é dito das faixas das
  suas correlações, e supõe-se que a bomba não tem gás livre do fluido na sucção nem gás
  a separar.
- **Água salgada.** `water_sg` é a densidade relativa da água em relação à água pura a
  60 °F, e os seus sólidos dissolvidos são obtidos de quanto ela é mais pesada que a
  água pura, com uma constante ajustada ao gráfico de massa específica da água salgada
  de McCain (Brill & Beggs 1991, Fig. 2.19). Uma densidade abaixo de 1 teria menos que
  nenhum sólido, e é recusada; um líquido mais leve que a água é um óleo. Os gráficos
  que recebem os sólidos terminam em 24 % (a razão de Frick entre as viscosidades da
  água salgada e da água pura, Fig. 2.33), uma densidade de 1,1882, e em 26 % (o
  próprio gráfico de massa específica), 1,2071. Um fluido com água acima delas o diz uma vez,
  quando é criado, com um `CorrelationRangeWarning`; as funções de `rodlift.pvt.water`
  o dizem a cada chamada.
- **Água quente.** A viscosidade da água é o ajuste do gráfico de Van Wingen feito por
  Brill & Beggs (1991), cujos pontos vão de cerca de 30 a 320 °F (272 a 433 K); uma
  temperatura fora deles é informada com um `CorrelationRangeWarning`. O ajuste tem o
  seu mínimo em 373 °F (463 K, 190 °C), e a viscosidade é mantida nele dessa
  temperatura em diante, 0,173 mPa·s para a água pura: o próprio ajuste voltaria a
  subir. A água quente é menos viscosa do que isso, cerca de 0,12 mPa·s a 373 °F e
  0,11 mPa·s a 390 °F no gráfico de Matthews & Russell (Brill & Mukherjee 1999,
  Fig. B-20). O modelo de fluido não foi feito para poços térmicos.
- **Tensão superficial gás-óleo em alta pressão.** O gráfico de Baker e Swerdloff
  termina em 2.800 psia (19 MPa). Além dele, a tensão segue o último segmento do
  gráfico e é mantida em 1 mN/m de cerca de 24 MPa em diante. Ali o gás e o óleo se
  aproximam da miscibilidade, que um modelo black-oil não descreve, e as correlações de
  escoamento dividem pela tensão superficial.
- **Estados sem pressão ou sem temperatura.** Uma pressão ou uma temperatura NaN ou
  infinita dá NaN em todas as propriedades daquele estado, sem aviso; valores nulos e
  negativos levantam `InvalidInputError`.
- **Arrays.** As funções de propriedades de fluidos e `BlackOil.properties` aceitam
  escalares ou arrays NumPy. As correlações de escoamento, os perfis de pressão e o
  simulador de bombeio mecânico trabalham com um estado ou um poço por vez. Uma pressão
  e uma temperatura passadas a `BlackOil.properties` como dois números simples têm os
  valores do mesmo estado em um array, até o último bit, quaisquer que sejam os outros
  estados do array. Muitos estados custam menos em uma só chamada do que um por vez: em
  um array de mil, cada um leva cerca de um décimo do tempo de um estado sozinho.

## Escoamento multifásico e perfis de pressão

- **Regime permanente.** Os gradientes e os perfis de pressão são de regime permanente;
  não há modelo transiente (golfadas severas, partida, fechamento do poço).
- **Correlações, e não um simulador mecanicista.** As 25 correlações de gradiente de
  pressão são os métodos publicados, cada um com a sua faixa de validade (poços
  verticais, dutos, diâmetros, fluidos). Os métodos para dutos, quando usados em trechos
  inclinados, somam um termo hidrostático calculado com o seu holdup, o que os seus
  autores não testaram. Os mapas mecanicistas de padrões de escoamento fornecem apenas o
  nome do padrão; eles não alteram o gradiente de nenhuma correlação.
- **Inclinações do tubo em cada correlação.** Cada método foi feito a partir de ensaios
  em certas inclinações. `correlation_limits` fornece a faixa em que um método é usado
  sem aviso, em ângulos a partir da horizontal no sentido do escoamento:

    - 45° a 90°, escoamento ascendente a até 45° da vertical, para os métodos feitos
      para poços: Poettmann & Carpenter, Baxendell & Thomas, Fancher & Brown, Hagedorn &
      Brown (os dois), Duns & Ros, Orkiszewski (os dois), Chierici, Aziz, Govier &
      Fogarasi, e Hasan & Kabir;
    - 0° a 90° para Griffith, Lau, Hon & Pearson, um método para escoamento ascendente
      em tubos inclinados e verticais;
    - 0° a 45°, tubos horizontais e ascendentes, para os métodos feitos para dutos:
      Dukler com cada um dos seus quatro holdups, Eaton, Lockhart & Martinelli, Olujić,
      Yocum e Oliemans; e 0° a 9° para Guzhov, as inclinações dos seus ensaios;
    - qualquer inclinação, ascendente ou descendente, para Beggs & Brill (as duas
      variantes) e Mukherjee & Brill, feitos a partir de ensaios em todos os ângulos.

    Fora da sua faixa, um método ainda fornece um gradiente, com um
    `CorrelationRangeWarning`, uma só vez em um perfil de pressão. O escoamento de uma
    fase sozinha é escoamento monofásico, qualquer que seja o método, e não gera aviso.
    Um ângulo até 10⁻⁶ rad além de ±90° é vertical (90° arredondado em precisão simples
    fica 4,4 × 10⁻⁸ rad além), igualmente para um `FlowState`, uma `PipeSection` e a
    faixa de cada método.
    Os 45° entre os métodos para poços e os métodos para dutos são uma convenção deste
    pacote, não um limite de algum artigo, e um método não é exato de um lado e errado
    do outro. Um método para poços verticais é levado a um poço desviado com a distância
    vertical no termo hidrostático, como se o holdup não dependesse da inclinação; Brill
    & Beggs (1991) relatam que a 15 ou 20° da vertical o holdup já pode ser bem maior do
    que em um tubo vertical, e que, para um poço a 64° da vertical em média, os métodos
    para escoamento horizontal são a escolha mais razoável. Nenhum método feito para
    escoamento ascendente se aplica ao escoamento descendente, em que o líquido tende a
    andar à frente do gás e o holdup fica, na maioria dos casos, abaixo do holdup sem
    escorregamento. Em um poço de injeção ou em uma linha descendente, os métodos para
    poços e para dutos usam o holdup do escoamento ascendente ou do horizontal, em geral
    alto demais para uma descida, e superestimam a pressão que a descida devolve. Para
    um tubo descendente use `beggs_brill`, `beggs_brill_palmer` ou `mukherjee_brill`,
    cujos ensaios incluíram o escoamento descendente, com a ressalva de Brill & Beggs de
    que a previsão do escoamento descendente é "um tanto questionável" (e veja
    *Escoamento estratificado de Mukherjee & Brill*, abaixo). Para um duto em terreno
    acidentado use um tubo horizontal com `flanigan_rise`, que conta as subidas e
    nenhuma recuperação de pressão nas descidas.

- **O método padrão para poços.** `tubing_outflow`, `discharge_pressure` e a coluna de
  `SimulationOptions` usam o `aziz_govier_fogarasi` quando nenhum método é indicado.
  Dez métodos (`hagedorn_brown`, `hagedorn_brown_modified`, `orkiszewski`,
  `orkiszewski_modified`, `duns_ros`, `aziz_govier_fogarasi`, `chierici`,
  `hasan_kabir`, `beggs_brill` e `mukherjee_brill`) foram comparados com dois conjuntos
  publicados de poços surgentes medidos, pelo erro médio da pressão calculada, com sinal
  e em valor absoluto:

    - Aziz, Govier & Fogarasi (1972, Tabela 1), a pressão de fundo de 48 poços verticais
      de óleo, 38 deles de Espanol. Dos 44 que o artigo não põe em dúvida, 40 produzem
      menos de 80 m³/d de óleo, de 1.190 a 3.800 m, com 30 a 500 m³/m³ de gás. O
      `aziz_govier_fogarasi` erra em −2,5 % na média e em 8,4 % em valor absoluto (o
      artigo dá 8,9 % para o seu método nesses poços), o `hagedorn_brown_modified` em
      −15,4 % e 18,3 %, o `hagedorn_brown` em −40,2 % e 41,2 %, e outros seis em
      8,5 a 10,4 % em valor absoluto; o `mukherjee_brill` não tem valor em um dos poços
      e erra em 10,3 % nos outros 43 (*Um líquido viscoso em Mukherjee & Brill*,
      abaixo). O artigo também traz erros de Hagedorn & Brown,
      nos 35 desses poços que são de Espanol: 20,5 % em valor absoluto, onde o
      `hagedorn_brown_modified` fica em 19,9 % e o `hagedorn_brown` em 44,6 %. Ele os
      toma de Espanol, Holmes & Brown (1969, artigo SPE 2553,
      [doi:10.2118/2553-MS](https://doi.org/10.2118/2553-MS)), cujo Hagedorn & Brown
      "foi modificado de duas maneiras": o holdup foi corrigido para o de escoamento
      sem escorregamento, e a correlação de Griffith & Wallis foi incluída. Os erros
      que o artigo traz com o nome do método são, portanto, os de uma forma modificada
      dele, e o `hagedorn_brown_modified`, outro programa de uma forma modificada, os
      dá na média, não poço a poço. O método como foi publicado fica longe deles; em
      43 dos 44 poços ele avisa que o holdup das suas cartas está abaixo do holdup sem
      escorregamento, a fraqueza que as formas modificadas corrigem
      (*O método original de Hagedorn & Brown em poços lentos*, abaixo). Nos 8 poços
      com 2,1 MPa (300 psi) ou menos na cabeça do poço, o `hagedorn_brown_modified`
      fica 34 % abaixo na média, e o
      `aziz_govier_fogarasi` 4,2 %. A tabela não dá a densidade relativa do gás nem as
      temperaturas: foram tomadas como 0,75, 32 °C na cabeça do poço e 21 °C mais
      2,7 °C por 100 m no fundo. As suas pressões são absolutas: ela intitula "psia" a
      pressão de fundo que o seu método calcula, e dá o erro dessa pressão em relação à
      medida. Com uma densidade relativa do gás de 0,65 ou 0,90, pressões
      manométricas, 1,8 ou 3,6 °C por 100 m, ou 49 °C na cabeça do poço, o
      `aziz_govier_fogarasi` continua o mais próximo dos dez (8,1 a 8,8 %), exceto com
      a densidade de 0,65, em que o `chierici` fica mais perto por 0,02 ponto, e com a
      de 0,90, em que o `beggs_brill` fica mais perto por 0,02 ponto; o
      `hagedorn_brown_modified` continua o mais distante depois do `hagedorn_brown`
      (15,7 a 20,2 %). São os poços em que os autores testaram o seu método. Nos
      quatro dos 44 que produzem mais (poços 24, 27, 45 e 47, com 175 a 294 m³/d de
      óleo), o `aziz_govier_fogarasi` é o quarto dos nove que têm valor nos quatro (o
      `mukherjee_brill` não tem no poço 24), −0,5 % na média e 11,2 % em valor absoluto,
      onde o `orkiszewski` fica em 8,3 %.
    - Chierici, Ciucci & Sclocchi (1974, Tabelas 1 e 2), a queda de pressão de 27 poços
      que produzem pela coluna (outros quatro produzem pelo anular e ficam de fora), de
      2.150 a 3.300 m, com 7 a 1.092 m³/d de óleo. O fluido é o `BlackOil` do grau API,
      da densidade relativa do gás no separador, da RGO e da fração de água das tabelas,
      sem ajuste aos seus pontos de bolha, fatores volume-formação e viscosidades. A
      coluna é dada pelo diâmetro nominal: a de 2⅞ pol. foi tomada com 2,441 pol. de
      diâmetro interno, e as de 3½ e 5 pol. com dois diâmetros internos cada, o que muda
      as médias abaixo em no máximo 0,8 ponto. Nos 27 poços, `duns_ros` e `chierici`
      são os mais próximos, com 6,3 e 6,4 % em valor absoluto, o `aziz_govier_fogarasi`
      fica em 7,1 % e o `hagedorn_brown_modified` em 9,2 %; o `mukherjee_brill` não tem
      valor em seis dos oito poços com óleos de 8 a 13 °API, e fica em 7,4 % nos outros
      21 (*Um líquido viscoso em Mukherjee & Brill*, abaixo). Nos 15 poços com menos de
      150 m³/d de óleo, o `aziz_govier_fogarasi` é o mais próximo, −0,6 % na média e
      3,7 % em valor absoluto, contra −7,8 % e 9,6 % do `hagedorn_brown_modified`; nos
      8 deles com óleo de 20 °API ou mais, −1,3 % e 3,7 % contra −14,4 % e 14,7 %. Nos
      12 poços com 150 m³/d ou mais ele é o sétimo (o oitavo com os maiores diâmetros
      internos), −8,7 % na média e 11,2 % em valor absoluto, onde `mukherjee_brill`,
      `hagedorn_brown_modified` e `duns_ros` ficam em 7,9 a 8,9 %.

    O `chierici` e o `hasan_kabir` vêm logo atrás do `aziz_govier_fogarasi` nos poços
    lentos dos dois conjuntos. Em um poço mais rápido, e em um com muito gás e pouca
    pressão na cabeça do poço, o padrão pode ter escoamento em névoa no seu mapa, que o
    seu artigo não testa: a sua pressão ficou baixa na maioria dos poços medidos que o
    têm, e ele o diz com um aviso (*O escoamento em névoa de Aziz, Govier & Fogarasi*,
    abaixo). Antes da 1.0.0 o padrão era o `hagedorn_brown_modified`,
    que em um poço lento e com gás pode dar metade da pressão dos outros métodos:
    3,19 MPa no fundo de 1.200 m de coluna de 62 mm com 20 m³/d de um óleo de 35 °API e
    60 m³/m³ de gás, a 0,5 MPa na cabeça do poço, contra 6,87 a 9,20 MPa de sete outros
    métodos e 7,74 MPa do `aziz_govier_fogarasi`. Uma pressão de descarga baixa demais é
    uma carga de fluido leve demais nas hastes, o lado errado para errar em um projeto.
    Setenta e um poços, mais profundos que a maioria dos poços com bombeio mecânico, não
    decidem a escolha para todo campo: onde houver pressões medidas, compare os métodos
    com elas, e indique um com `method=` ou `tubing_correlation=`. A comparação, com os
    25 métodos, é um estudo que qualquer pessoa pode rodar de novo:
    [Poços medidos](validation.md#pocos-medidos).

- **O escoamento em névoa de Aziz, Govier & Fogarasi.** O artigo do
  `aziz_govier_fogarasi` propõe-se a desenvolver um método para os padrões de
  escoamento monofásico, em bolhas e em golfadas, e deixa os demais para outro artigo
  (Aziz, Govier & Fogarasi 1972, p. 38), e a tabela dos seus poços de teste dá a parcela
  da profundidade de cada poço nesses três padrões. No escoamento anular-névoa o método
  calcula como Duns & Ros, o que, segundo Brill & Mukherjee (1999, p. 40), os autores
  recomendaram: sem escorregamento entre as fases, e com o atrito do gás sozinho em uma
  parede que o filme de líquido torna rugosa, qualquer que seja a parcela do líquido. É
  um modelo de um escoamento em que o líquido é transportado principalmente como
  pequenas gotas (*Gás com traços de líquido*, abaixo), mas o padrão de escoamento é o
  do mapa do próprio artigo, que pode ter névoa com muito menos gás que o mapa de Duns
  & Ros. Um óleo de 800 kg/m³ que escoa a 3 m/s em uma coluna de 62 mm, com um gás de
  50 kg/m³ e uma tensão superficial de 20 mN/m, está em névoa a partir de 1,8 m/s de gás
  neste mapa, e de 123 m/s no deles. A 1,9 m/s de gás, com três quintos do volume que
  escoa ainda líquidos, o atrito é de 130 Pa/m: um nono dos 1.187 Pa/m do líquido
  escoando sozinho, onde o escoamento em golfadas a 1,7 m/s tem 2.004 Pa/m, e o
  gradiente fica 37 % abaixo do das golfadas. Onde o líquido é rápido assim (`N_y` de 4
  ou mais: 0,94 m/s para esse óleo, 1,22 m/s para a água), o mapa não tem transição
  entre golfadas e névoa, e a névoa começa em `N_x = 26.5` qualquer que seja a vazão de
  líquido.

    Os poços medidos de *O método padrão para poços* mostram o resultado. O método tem
    escoamento em névoa em 7 dos 27 poços de Chierici et al. (poços 9, 11, 12, 13, 19,
    20 e 21, com 350 a 1.092 m³/d de óleo; o poço 9 não o tem com o maior diâmetro
    interno da sua coluna), e a sua queda de pressão fica baixa em todos eles: em 5,7 a
    34,8 %, e em 16,3 % na média, o que o deixa, com o `hasan_kabir` (16,9 %), no fim
    dos dez métodos ali, onde o `mukherjee_brill`, o mais próximo, erra em 10,9 % em
    valor absoluto. (Nos poços 9 e 19 os outros nove métodos também ficam baixos, e no
    poço 13 eles ficam 33 a 49 % acima.) Nos 20 poços sem névoa ele é o mais próximo dos
    dez, 0,0 % na média e 3,8 % em valor absoluto, e nos 5 deles com 150 m³/d ou mais
    ele erra em +2,0 % e 4,1 %: a vazão sozinha não o deixa baixo. Dos poços de Aziz et
    al., ele tem névoa em três dos quatro mais rápidos (27, 45 e 47), onde erra em
    −21,1, −2,3 e +0,3 %. A tabela do artigo não tem névoa neles: o programa impresso
    com o artigo calcula com a tensão superficial da água, e com ela os poços 45 e 47
    ficam em golfadas também no rodlift
    ([Modelling choices](verification.md#modelling-choices)).

    Por isso o `aziz_govier_fogarasi` emite um `CorrelationRangeWarning` no escoamento
    em névoa, com a parcela do líquido no volume que escoa (a fração de líquido sem
    escorregamento; um perfil de pressão dá a menor e a maior da sua névoa). Nesses dez
    poços ela ficou entre 0,26 e 0,82, e é de 0,61 no exemplo acima: quanto menor, mais
    perto o escoamento está daquele que o modelo descreve. O aviso não vem na transição
    entre golfadas e névoa, em que o gradiente fica entre os dos dois padrões: três dos
    poços medidos a têm, um de Chierici et al. e dois de Aziz et al., e dos dez métodos
    o `aziz_govier_fogarasi` é o mais próximo no primeiro, o segundo e o quinto nos
    outros.

    No poço do exemplo de `tubing_outflow` (2.000 m de coluna de 62 mm, um óleo de
    32 °API com 30 % de água e 80 m³/m³ de gás, 1,5 MPa na cabeça do poço) o método dá
    15,50 MPa no fundo a 100 m³/d, e o aviso vem a partir de 260 m³/d. O quanto ele
    pesa depende de quanto da coluna está em névoa. A 300 m³/d são os 210 m de cima, e
    os 14,93 MPa do método ficam entre os resultados de `duns_ros`, `chierici`,
    `hagedorn_brown_modified`, `beggs_brill` e `mukherjee_brill` (14,36 a 16,01 MPa). A
    600 m³/d são os 810 m de cima, com 0,23 a 0,53 do volume ali como líquido, e o
    método dá 14,47 MPa onde os cinco dão 17,43 a 18,80 MPa: menos que a 100 m³/d. Com
    uma curva de influxo reta a partir de 22 MPa que dá 600 m³/d a 16 MPa, o ponto de
    operação fica em 703,9 m³/d, e em 461,9 a 531,6 m³/d com os outros cinco.

    Um poço não precisa ser rápido para isso: o gás a baixa pressão já é rápido
    sozinho. O mesmo fluido bombeado de 1.200 m pelo anular entre uma coluna de 2⅞ pol.
    e hastes de 7/8 pol., a 1,0 MPa na cabeça do poço, recebe o aviso a partir de
    174 m³/d, e a 300 m³/d a pressão de descarga é de 6,90 MPa, contra 9,02 a 9,99 MPa
    dos outros cinco métodos. Com 150 m³/m³ de gás e 0,3 MPa na cabeça do poço ele o
    recebe a partir de 48 m³/d, e a 100 m³/d, com o líquido a menos de meio metro por
    segundo, a pressão de descarga é de 2,34 MPa, contra 3,94 a 6,15 MPa. Uma pressão
    de descarga baixa demais é uma carga de fluido leve demais nas hastes.

    Onde o aviso vier, compare o resultado com o de outro método (`method=` ou
    `tubing_correlation=`) ou com uma pressão medida; um `pressure_traverse` dá o regime
    de escoamento de cada segmento, `ANNULAR` na névoa. `operating_point` guarda o
    aviso nos seus `diagnostics`; a curva de `tubing_outflow`, chamada sozinha, não
    avisa. Brill & Mukherjee (1999, p. 40) relatam que Al-Najjar & Al-Soof tiveram
    resultados melhores com o método de Aziz et al. no mapa de padrões de escoamento
    de Duns & Ros. Esse artigo não foi lido para o rodlift, que não tem essa forma do
    método.

- **Beggs & Brill em uma descida íngreme.** Em um tubo descendente, o holdup de
  `beggs_brill` e de `beggs_brill_palmer` é o do tubo horizontal multiplicado por um
  fator de inclinação menor que 1, mínimo a cerca de 50° abaixo da horizontal, e pode
  ficar abaixo do holdup sem escorregamento, como ficou nos ensaios do método. Com pouco
  líquido, ou com um escoamento lento, longe da horizontal, o fator é nulo ou negativo:
  a fórmula não deixa líquido no tubo. O holdup é então tomado como zero, o que deixa o
  termo hidrostático do gás sozinho e o atrito da mistura sem escorregamento, com um
  `CorrelationRangeWarning`. Com o `beggs_brill`, esse foi o caso em 29 % de 20.000
  escoamentos descendentes de um óleo ou de uma água, sorteados: de 0,5 a 90° abaixo da
  horizontal, sorteados por igual, e tubos de 50 a 400 mm, líquido de 0,01 a 5 m/s e gás
  de 0,03 a 20 m/s, cada um sorteado por igual no seu logaritmo. Sorteados por igual nos
  seus valores, o que deixa poucos escoamentos lentos e poucos tubos pequenos, foi de
  1,2 a 1,3 %. O holdup de um escoamento assim é pequeno, uma camada fina e rápida de
  líquido (quase zero em um ensaio do método, com 1 % de líquido, de 35 a 55° abaixo da
  horizontal), mas não é zero, de modo que a pressão que a descida devolve fica
  subestimada ali, tanto mais quanto mais líquido o escoamento leva. Os métodos para
  tubos descendentes ficam muito distantes entre si em uma descida íngreme: uma linha de
  100 mm e 3.000 m que desce 1.500 m a 30°, com 300 m³/d de líquido (um óleo de 32 °API
  com 30 % de água e 80 m³/m³ de gás) e 2 MPa e 320 K na entrada e 300 K no fim, termina
  com 3,5 MPa com `beggs_brill`, 2,5 MPa com `beggs_brill_palmer` e 0,3 MPa com
  `mukherjee_brill`. O último é a resposta do modelo de escoamento estratificado desse
  método, que as suas fontes deixam em aberto de duas maneiras: a mesma linha termina
  com 4,1 MPa ou com 2,2 MPa nas outras leituras delas (*Mukherjee & Brill, stratified
  flow* em [Modelling choices](verification.md#modelling-choices)).
- **Escoamento estratificado de Mukherjee & Brill.** No escoamento estratificado, que o
  método tem em tubos horizontais e descendentes, o gradiente vem dos balanços de
  quantidade de movimento das duas camadas somados, com a tensão na parede de cada
  camada como `f ρ v²/2`, em que `f` é o fator de Moody da camada e a velocidade do
  líquido é `v_sL/H_L` (Brill & Mukherjee 1999, Eqs. 4.144 e 4.152 a 4.157). Duas coisas
  decorrem disso, nenhuma com aviso:
    - *Um tubo quase cheio de líquido.* A tensão na parede de um tubo com um fator de
      Moody é `f ρ v²/8`, de modo que o atrito do método é cerca de quatro vezes o do
      líquido sozinho: de 3,8 a 4,7 vezes em tubos horizontais com uma parte de gás em
      mil, onde o método tem escoamento estratificado em um escoamento a cada cinco,
      todos mais lentos que 0,18 m/s (*O lado do líquido em uma faixa de tubos e
      fluidos*, abaixo).
    - *Uma descida com pouco líquido.* O holdup da correlação é pequeno nessa condição,
      a velocidade da camada de líquido sai alta, e o atrito com ela. Em uma linha de
      100 mm que desce a 30°, com o líquido a 0,03 m/s, a camada tem 7,5 m/s e o atrito
      é de 2,8 kPa/m com o gás a 0,1 m/s; com o gás a 6,4 m/s são 66 m/s e 87 kPa/m, e
      logo acima o escoamento anular assume com 0,07 kPa/m. Com menos líquido o atrito
      cresce ainda mais: o gradiente passa de 10⁸ Pa/m com o líquido entre 0,0003 e
      0,0046 m/s e o gás a 0,1 m/s, e abaixo disso o método levanta
      `CorrelationDomainError`. Com o líquido a 3 m/s o atrito é de 4 a 5 kPa/m, quatro
      vezes o do `beggs_brill_palmer`.

    Em uma linha descendente, compare o gradiente do `mukherjee_brill` com o do
    `beggs_brill_palmer` antes de confiar nele. O que o artigo traz impresso, e o que
    ele deixa em aberto, está na entrada de *Modelling choices* citada acima.

- **Um líquido viscoso em Mukherjee & Brill.** O holdup do método é
  `exp[(C₁ + C₂ sin θ + C₃ sin² θ + C₄ N_L²) N_gv^C₅ / N_Lv^C₆]` (Mukherjee & Brill 1985,
  Eq. 10), e `C₄` é positivo: o colchete cresce com o quadrado do número de viscosidade
  do líquido `N_L`, e onde ele chega a zero a equação dá um tubo cheio de líquido,
  quaisquer que sejam as vazões do gás e do líquido, e além desse ponto mais do que
  cheio. Isso ocorre com um `N_L` de 0,397 em um tubo vertical e de 0,403 em um
  horizontal (0,384 no mínimo, a 33° da horizontal), e em um tubo descendente com 0,15
  a 0,22 no escoamento estratificado e 0,18 a 0,23 nos outros padrões de escoamento. A
  partir daí a equação não tem holdup, e o `mukherjee_brill` levanta
  `CorrelationDomainError`. Para um óleo de 900 kg/m³ com tensão superficial de
  30 mN/m, um `N_L` de 0,397 corresponde a 89 mPa·s.

    Os líquidos dos ensaios do artigo foram um querosene e um óleo lubrificante, de 2 e
    29 cp a 60 °F, a única temperatura em que o artigo dá as propriedades deles: um
    `N_L` de 0,010 e de 0,117. Com um `N_L` maior que 0,117 (26 mPa·s para o óleo
    acima) o método emite um `CorrelationRangeWarning` com o `N_L` do escoamento, e
    quanto mais viscoso o líquido, mais o seu holdup fica acima do dos outros métodos.
    Com o líquido a 0,1 m/s e gás de 20 kg/m³ a 2 m/s subindo por uma coluna de 62 mm,
    de modo que 5 % do que escoa é líquido, o óleo acima com 2,2, 26, 45, 67 e
    87 mPa·s (um `N_L` de 0,01, 0,117, 0,20, 0,30 e 0,39) tem um holdup de 0,23, 0,26,
    0,34, 0,53 e 0,95 e um gradiente de 2,4, 2,8, 3,6, 4,9 e 8,5 kPa/m, onde o mais alto
    dos outros nove métodos para poços, o `beggs_brill`, tem de 3,1 a 3,2 kPa/m.

    Nos poços medidos do estudo (*O método padrão para poços*, acima), o método não tem
    valor em seis dos oito poços de Chierici et al. com óleos de 8 a 13 °API, e em um
    dos 44 de Aziz et al. Até a versão 1.1 ele tomava um tubo cheio de líquido onde a
    sua equação termina, e as versões 0.1.0 e 0.2.0 do estudo, que rodam o rodlift
    1.0.0, o têm assim: com erro de 1,1 a 5,3 % da queda de pressão medida em cinco
    desses seis poços, e 26 % acima da pressão medida no poço de Aziz et al. Os outros
    nove métodos para poços têm valor em todos os poços dos dois conjuntos: para um
    líquido que o `mukherjee_brill` recusa ou sobre o qual avisa, use um deles.

- **Não há modelo de escoamento crítico.** Nas correlações que incluem o termo de
  aceleração, o gradiente é dividido por `1 − E_k`, que se anula no escoamento crítico
  (blocado); o grupo de energia cinética `E_k` é limitado a 0,95. Um gradiente calculado
  nesse limite não é uma previsão da correlação: o resultado traz
  `critical_flow = True`, e o perfil de pressão é interrompido ali com o status
  `"critical_flow"` e um `RodliftWarning`. Chokes e escoamento através de restrições não
  são modelados. A massa específica que entra no grupo decide quão cedo o limite é
  atingido: veja *O termo de aceleração de Hagedorn & Brown*, abaixo.
- **Fora do domínio de uma correlação**, ela levanta `CorrelationDomainError` em vez de
  devolver um número, e o perfil de pressão é interrompido ali com o status
  `"out_of_correlation_domain"`: a carta de atrito de Guzhov, o escoamento acelerado em
  Olujić, Mukherjee & Brill com um líquido viscoso (número de viscosidade do líquido a
  partir de 0,15 a 0,40, conforme a inclinação e o padrão de escoamento: *Um líquido
  viscoso em Mukherjee & Brill*, acima) ou com vazão de líquido quase nula em trecho
  descendente, e
  os métodos baseados em uma velocidade de ascensão de bolhas (Aziz, Govier & Fogarasi;
  Hasan & Kabir; Griffith, Lau, Hon & Pearson; o escoamento em golfadas de Orkiszewski)
  quando o modelo de fluido devolve um gás que não é mais leve que o líquido. O perfil é
  interrompido com o mesmo status onde o próprio modelo de fluido não fornece
  propriedades finitas, como o fator z do gás perto de 1 GPa.
- **Números longe de qualquer poço.** Os métodos calculam com números de ponto flutuante,
  e uma vazão em outra unidade ou um arquivo escrito errado pode levá-los para onde um
  quadrado é grande demais para um deles ou uma diferença é zero. Uma correlação do pacote
  não tem valor ali: `pressure_gradient` levanta `CorrelationDomainError`, e um perfil de
  pressão para com o status `"out_of_correlation_domain"`. Um erro que uma correlação sua
  levanta é passado adiante como ele é. Os comprimentos e os diâmetros de um tubo, e os
  números de um bombeio mecânico e de uma carta de superfície, são recusados abaixo de
  10⁻³⁰ ou acima de 10³⁰ nas unidades do rodlift, com um `InvalidInputError` que diz o
  nome do número; um que pode ser zero é recusado apenas acima de 10³⁰. Uma relação de
  influxo cuja vazão máxima é zero ou infinita em ponto flutuante também é recusada, e
  assim é um diagnóstico cujo amortecimento faz a onda crescer além deles.
- **A menor pressão de um perfil** é uma atmosfera padrão, 101.325 Pa, ou a pressão
  inicial onde ela é menor, como na cabeça de um poço muito acima do nível do mar. Um
  perfil cuja pressão cairia abaixo dela para ali com o status `"below_atmospheric"`, e
  nenhuma pressão do resultado fica abaixo dela. Com uma pressão inicial abaixo de uma
  atmosfera o perfil é calculado como qualquer outro onde a pressão sobe a partir dela.
  O limite não é um argumento: uma linha que termina em um vaso sob vácuo pode ser
  calculada a partir do vaso, contra o escoamento, e não na direção dele.
- **A maior pressão de um perfil** é 1 GPa, ou a pressão inicial onde ela é maior. Um
  perfil cuja pressão subiria acima dela para ali com o status
  `"out_of_correlation_domain"`: as correlações do fluido foram ajustadas muito abaixo
  dela, e acima dela os fatores volume-formação dos líquidos caem a zero. O fluido não é
  avaliado em nenhuma pressão além dos dois limites.
- **Rugosidade do tubo e Beggs & Brill.** O método original (`beggs_brill`) usa o fator
  de atrito de um tubo liso, porque os seus ensaios foram feitos em tubos lisos, e não
  usa a rugosidade do tubo. Em um tubo de aço o seu gradiente de atrito fica abaixo do
  gradiente do líquido sozinho quando o gás desaparece, de 4 a 32 % em escoamentos com
  rugosidade relativa de 0,0001 a 0,0024, e em uma linha de gás com número de Reynolds
  alto ele é cerca de metade do que a rugosidade dá. O `beggs_brill_palmer` usa o fator
  de Moody do tubo na sua rugosidade, como Payne et al. (1979) recomendaram depois de
  ensaios em um tubo de aço, e encontra o atrito do líquido sozinho. Para um tubo de
  aço, prefira-o.
- **Degraus nas fronteiras entre padrões de escoamento.** Um método que distingue
  padrões de escoamento é um conjunto de equações em cada padrão, e os conjuntos não
  foram feitos para coincidir: em uma fronteira o gradiente muda de uma vez. A suíte de
  testes percorre cada método ao longo de sete linhas de velocidade constante (o líquido
  a 0,03, 0,3 e 3 m/s com o gás de 10⁻⁵ a 50 m/s, e o gás a 0,1, 1, 3 e 10 m/s com o
  líquido de 10⁻⁵ a 10 m/s) com um óleo de 850 kg/m³ e 2 mPa·s em um poço vertical de
  62 mm a 5 MPa, em uma linha horizontal de 150 mm e em uma linha de 100 mm que desce a
  30°, as duas a 2 MPa, cada método nos tubos da sua faixa de inclinações. Os 13 métodos
  com mais de um padrão cruzam uma fronteira 204 vezes. Em 85 delas o gradiente total
  muda menos de 1 % do maior dos seus dois valores, em 54 mais de 10 %, e em 18 mais da
  metade (na descida, onde o atrito e o peso têm sinais opostos, como fração da soma dos
  seus módulos). O maior degrau de cada método:
    - 7,5 % no `duns_ros`, 11 % no `olujic`, 16 % no `orkiszewski` e no
      `orkiszewski_modified`, e 19 % no `chierici`;
    - 28 % no `beggs_brill_palmer` e 38 % no `beggs_brill`, os dois no poço, e 39 % no
      `aziz_govier_fogarasi`, de golfadas para anular-névoa com o líquido a 3 m/s
      (*O escoamento em névoa de Aziz, Govier & Fogarasi*, acima);
    - 68 % no `pearson`, de golfadas para anular, e 77 % no `hagedorn_brown_modified`,
      onde o escoamento em bolhas de Griffith assume no lugar das cartas;
    - 79 % no `hasan_kabir`, do regime agitado (churn) para o anular, cujo termo de peso
      é o do núcleo de gás com as suas gotas e deixa o filme de fora (*Escoamento anular
      de Hasan & Kabir*, abaixo);
    - no `mukherjee_brill`, 21 % no poço, 69 % na linha horizontal e todo o gradiente na
      descida (*Escoamento estratificado de Mukherjee & Brill*, acima);
    - no `guzhov`, 99,5 % do atrito, de estratificado para golfadas em uma linha de gás
      com 0,27 % de líquido (*O `guzhov` em uma linha de gás úmido*, abaixo), e até 16 %
      com mais líquido.

    Dentro de um mesmo padrão, e nos métodos com um só, o gradiente tem degraus
    próprios: 50 de 1 % ou mais nas mesmas linhas (os menores não são procurados). Em 31
    deles um número de Reynolds passa por um limite. O fator de atrito da mistura, de
    uma camada ou de uma fase passa de laminar a turbulento em 2.000, 2.100 ou 2.300, o
    que dá de 35 a 42 % do atrito de um escoamento lento na linha horizontal em dez
    métodos, ou uma fase do `lockhart_martinelli` muda de classe em 1.000, com até 36 %.
    Os outros 19 ficam onde dois trechos de uma carta ou de uma equação se encontram:
    todo o atrito onde a carta de Eaton começa (*A carta de atrito de Eaton com pouco
    gás*, abaixo), metade dele no `yocum` com um número de Froude ao quadrado de 4, 8 %
    no `orkiszewski` com uma velocidade da mistura de 10 ft/s, e de 1 a 4 % no
    escoamento anular do `aziz_govier_fogarasi` e do `hasan_kabir` e no
    `dukler_hughmark`. O `orkiszewski_modified` não tem degrau em 10 ft/s; tem degraus de
    2 a 49 % onde a sua massa específica de golfadas encontra a massa específica sem
    escorregamento e o seu atrito passa a ser o da mistura sem escorregamento (Brill &
    Mukherjee 1999, Eqs. 4.83 e 4.84).

    Um perfil de pressão que cruza um deles tem um gradiente diferente de cada lado, e
    uma pequena mudança de uma vazão pode deslocar o cruzamento ao longo do tubo. A
    posição e o tamanho de cada degrau, e dos 251 pontos em que o escoamento monofásico
    assume nessas linhas (141 deles com mais de 10 %; veja os itens seguintes), estão em
    [`tests/flow/pattern_jumps.json`](https://github.com/andrefellipe/rodlift/blob/main/tests/flow/pattern_jumps.json),
    que um teste compara com o código, de modo que uma mudança de um método que desloque
    um deles é vista.

- **Onde o escoamento monofásico assume.** Um escoamento com fração de líquido sem
  escorregamento de pelo menos 0,999, ou de no máximo 0,001, é calculado como o
  escoamento do líquido sozinho, ou do gás com o líquido que ele carrega (*Gás com
  traços de líquido*, abaixo), qualquer que seja a correlação. Um método publicado não
  é alterado perto desse limite, e os dois não são combinados em uma faixa de fração de
  líquido: o gradiente de uma correlação não precisa coincidir com o monofásico nesse
  ponto, e um perfil de pressão que cruza o ponto de bolha pode ver um degrau.
- **O lado do líquido, método a método.** Logo antes de o escoamento monofásico assumir
  (fração de líquido sem escorregamento de 0,9989), em quatro escoamentos em tubos lisos
  (um líquido a velocidades de 0,05 a 1,5 m/s em tubos de 62 a 400 mm, um deles
  laminar), 17 dos 25 métodos coincidem com o líquido sozinho: o gradiente de atrito de
  um tubo horizontal a 6 % ou menos (13 deles a 3 % ou menos), o gradiente total de um
  tubo vertical a 0,2 % ou menos. O de Lockhart & Martinelli é um deles: além da sua
  carta (parâmetro de Martinelli de 0,01 a 100) o multiplicador é prolongado em direção
  a 1 com a forma de Chisholm (1967), de modo que o gradiente de atrito se torna o da
  fase que resta. Também o são o método de Griffith, Lau, Hon & Pearson em escoamento
  turbulento, cujo multiplicador vai a 1 abaixo da curva mais baixa da sua carta (1 %
  de gás em massa), e o atrito de Dukler com o holdup de Minami & Brill, cuja equação
  segue até o tubo cheio. Pouco antes desse extremo este último não é confiável em
  escoamento lento: o holdup chega muito mais perto de 1 do que o gás deixa o
  escoamento, a massa específica de Dukler divide pelo que resta para o gás, e o atrito
  fica várias vezes o do líquido (5,6 vezes em um tubo de 200 mm a 0,03 m/s com 0,11 %
  de gás). Os dados do holdup começam em um número de velocidade do gás de 1,85, e
  abaixo dele `minami_brill` e `dukler_minami` emitem um `CorrelationRangeWarning`. Em
  um tubo rugoso o `beggs_brill` não coincide (*Rugosidade
  do tubo e Beggs & Brill*, acima). Os demais são como seus autores os publicaram:
    - *Fatores de perda de energia* (`poettmann_carpenter`, `baxendell_thomas`,
      `fancher_brown`). O fator é lido em uma carta em função do produto de diâmetro,
      velocidade e massa específica. Não é um fator de Moody, e a viscosidade do
      líquido não entra nele: de 10 a 22 vezes o atrito do líquido no escoamento
      laminar, e de um terço dele a 3 vezes nos outros. Em um poço o atrito é uma
      parcela pequena, e o gradiente total fica a 5 % ou menos.
    - *`yocum`.* Abaixo de um número de Froude ao quadrado, `v_m²/(g d)`, de 4 o fator
      de atrito vem da carta do autor para linhas de 6 e 8 pol., qualquer que seja o
      número de Reynolds: 4,7, 11 e 28 vezes o atrito do líquido em três dos
      escoamentos, e o mesmo no quarto, onde a carta por acaso dá um fator de Moody.
    - *`olujic`.* Com o líquido mais lento que `sqrt(ρ_L g d/ρ_g)/12` (de 0,3 a
      0,8 m/s nesses tubos) o método fica na sua região de escoamento ondulado, em
      golfadas e anular por menos gás que escoe, e o atrito dessa região não tende ao
      do líquido: 1 % e 31 % dele nos dois escoamentos lentos. A fronteira entre as
      duas regiões é uma das partes ainda não conferidas com o artigo original
      ([Verificação](verification.md)).
    - *`pearson` em escoamento laminar.* O fator de atrito do método, `0.184 Re^-0.2`,
      é para escoamento turbulento: 7 % do atrito do líquido no escoamento laminar. Em
      golfadas, com número de Reynolds da velocidade da mistura com o líquido de até
      2.100, o método avisa (`CorrelationRangeWarning`); seus autores esperavam um
      erro considerável nessa condição.
    - *Carta de holdup de Eaton* (`eaton`, `dukler_eaton`): termina em um holdup de
      0,968. O tubo nunca fica cheio, de modo que o termo hidrostático de um tubo
      ascendente fica 3 % abaixo nesse ponto, e o atrito de Dukler de 4 a 6 % acima.
      Os dois métodos avisam que a carta terminou (*Os fins das cartas*, abaixo).
    - *`eaton`, atrito.* Na reta da sua carta, 41 e 180 vezes o atrito do líquido nos
      dois escoamentos que chegam a ela nesse ponto (*A carta de atrito de Eaton com
      pouco gás*, abaixo).
    - *`hagedorn_brown`.* As cartas de holdup originais dão de 0,82 a 0,97 nesse
      ponto, abaixo do holdup sem escorregamento, o que o método avisa, e um gradiente
      total até 17 % abaixo. O `hagedorn_brown_modified`, que não deixa o holdup
      abaixo do valor sem escorregamento, coincide com o líquido (*O método original
      de Hagedorn & Brown em poços lentos*, abaixo).
- **O lado do líquido em uma faixa de tubos e fluidos.** Os quatro escoamentos do item
  acima são em tubos lisos. Em 6.000 escoamentos sorteados (velocidades da mistura de
  0,02 a 10 m/s, tubos de 40 a 300 mm com rugosidade de 1 a 300 µm, líquidos de 0,3 a
  200 mPa·s e de 650 a 1.100 kg/m³, gases de 2 a 200 kg/m³), com a mesma parte de gás em
  mil, oito daqueles 17 métodos ficam com o líquido sozinho em toda ela:
  `hagedorn_brown_modified`, `orkiszewski`, `orkiszewski_modified`, `chierici`,
  `aziz_govier_fogarasi`, `hasan_kabir`, `guzhov` e `oliemans`, com o gradiente de
  atrito de um tubo horizontal a 0,7 % ou menos e o gradiente total na inclinação mais
  íngreme da sua faixa a 0,3 % ou menos. O `beggs_brill_palmer` fica a 2 % e a 0,2 %. O
  atrito do `lockhart_martinelli` fica até 17 % acima do atrito do líquido sozinho, mais
  de 5 % acima em um escoamento a cada onze: a forma de Chisholm leva o seu
  multiplicador a 1 com o inverso do parâmetro de Martinelli, que é de 150 a 8.200
  nesses escoamentos. Os demais se afastam do líquido sozinho em uma parte da faixa:
    - *Fatores de atrito de tubo liso.* O atrito de Dukler (`dukler`, `dukler_hughmark`,
      `dukler_minami`) e o método de Griffith, Lau, Hon & Pearson usam o fator de atrito
      de um tubo liso, como o `beggs_brill`. Nos tubos rugosos da amostra o seu atrito
      chega a 39 % do atrito do líquido sozinho (uma rugosidade relativa de 0,004 com
      número de Reynolds de 10⁶ dá 41 %).
    - *O limite laminar.* O fator de Moody do líquido sozinho é laminar até um número de
      Reynolds de 2.100. O atrito de Dukler é laminar até 2.300, com 57 a 62 % do atrito
      do líquido sozinho entre os dois; o `beggs_brill` é turbulento a partir de 2.000,
      com 154 a 161 % entre os dois. A cerca de uma parte em mil de 2.100, qualquer
      método, inclusive os oito acima, pode ficar do outro lado do limite em relação ao
      líquido sozinho.
    - *`duns_ros`.* O método tem uma curva de atrito própria em números de Reynolds
      baixos, que deixa a reta laminar antes de 2.100: até 1,7 vez o atrito do líquido
      sozinho logo abaixo de 2.100, de 0,93 a 1,05 vez daí até 4.000, e a 3 % ou menos
      acima.
    - *`mukherjee_brill` em um tubo horizontal lento.* O método fica em escoamento
      estratificado nessa condição, com cerca de quatro vezes o atrito do líquido
      sozinho (*Escoamento estratificado de Mukherjee & Brill*, acima). Em um tubo
      vertical coincide com o líquido a 0,2 % ou menos.
    - *`dukler_minami`.* Mais de 5 % acima do atrito do líquido sozinho em um escoamento
      a cada seis, todos a 2 m/s ou menos, e até 11 vezes esse atrito: o seu holdup fica
      muito mais perto de 1 do que o holdup sem escorregamento, e a massa específica da
      mistura de Dukler divide o termo do gás pela fração de gás no tubo.
- **Gás com traços de líquido.** Com fração de líquido sem escorregamento de 0,001 ou
  menos, o gás e o líquido que ele carrega são calculados como um só fluido, sem
  escorregamento, qualquer que seja a correlação: a massa específica e a velocidade da
  mistura no peso, no atrito e na aceleração, com a viscosidade do gás. É o escoamento
  em névoa de Duns & Ros (1963), em que o líquido é transportado principalmente como
  pequenas gotas (Brill & Mukherjee 1999), com a massa do líquido também no atrito. O
  holdup informado é o sem escorregamento, e o regime de escoamento é `GAS`. O líquido
  é no máximo 0,1 % do volume, mas uma parcela maior da massa quanto menor a pressão:
  com um gás de densidade relativa 0,75 a 320 K e um líquido de 850 kg/m³, 2 % da vazão
  mássica a 5 MPa, 9 % a 1 MPa, 34 % a 0,2 MPa e metade dela à pressão atmosférica, o
  que deixa o peso em 1,02, 1,1, 1,5 e 2 vezes o do gás sozinho. Duas coisas ficam de
  fora:
    - *O líquido que o gás não carrega.* Sem escorregamento, o tubo ascendente tem o
      mínimo de líquido que pode ter. Os métodos retêm mais líquido, e não coincidem
      com esse limite. Logo acima dele, em três escoamentos de gás a velocidades de 3 a
      10 m/s, a mediana dos 25 métodos deu um gradiente total em tubo vertical de 1,2 a
      1,7 vez o de logo abaixo a 5 MPa, de 2,0 a 5,5 vezes a 1 MPa e de 7 a 22 vezes a
      0,2 MPa, e um gradiente de atrito em tubo horizontal de 1,2 a 1,5, de 1,6 a 1,9 e
      de 1,6 a 2,1 vezes. Um gás mais rápido os aproxima: de 1,3 a 1,7 vez no tubo
      vertical com cinco vezes a velocidade que sustenta uma gota (Turner et al. 1969).
      Um perfil de pressão cuja fração de líquido cai abaixo de 0,001 em baixa pressão
      vê, portanto, o gradiente cair de uma vez.
    - *Acúmulo de líquido.* Não se verifica se o gás é rápido o bastante para carregar
      o líquido. Um poço de gás lento o bastante para acumular líquido é calculado como
      se elevasse todo ele, e a pressão de fundo calculada fica baixa demais. O rodlift
      não foi feito para poços de gás.
- **O `guzhov` em uma linha de gás úmido.** O atrito do seu escoamento estratificado tem
  a fração de líquido sem escorregamento como fator (Brill & Beggs 1991, Eqs. 4.14 e
  4.15): some junto com o líquido, onde deveria restar o do gás sozinho. Um gás com
  menos de 0,42 % de líquido pode estar nesse escoamento, com um número de Froude de 4
  ou mais, e então o método avisa, com um `CorrelationRangeWarning` que dá a fração de
  líquido e o atrito como múltiplo do atrito do gás sozinho. Em uma linha horizontal de
  150 mm a 2 MPa com o gás a 3 m/s, de 0,11 a 0,27 % de líquido dão um atrito de 0,05 a
  0,13 Pa/m, onde o gás sozinho tem 7,4 Pa/m e a mediana de onze outros métodos vai de
  13 a 14 Pa/m. Com 0,3 % de líquido o escoamento é em golfadas, com 29 Pa/m e sem
  aviso. Em 10 km dessa linha, 6 m³/d de um condensado com 12.000 m³/m³ de gás causam
  uma queda de pressão de 0,6 kPa, e 12 m³/d uma de 690 kPa, onde
  `beggs_brill_palmer`, `oliemans` e `lockhart_martinelli` dão de 60 a 92 kPa e de 218 a
  360 kPa. De uma comparação com os fatores de atrito de 296 escoamentos medidos, Brill
  & Beggs (1991, pp. 4-33 a 4-35) concluem que o método não deve ser usado em gasodutos.
- **Vazões que tendem a zero.** Nenhum método é um modelo de um tubo em repouso, onde
  gás e líquido se separam, e um escoamento com as duas velocidades nulas é recusado. Um
  poço que produz pouco chega perto disso. Quando as duas vazões tendem a zero em uma
  razão fixa (frações de líquido sem escorregamento de 0,1, 0,5 e 0,9 em um tubo de
  62 mm na inclinação mais íngreme de cada método), o que resta do gradiente é um peso,
  o do líquido e do gás com o holdup do método. O atrito e a aceleração somem com a
  velocidade em 22 dos 25 métodos (cerca de um milionésimo do peso do líquido, no
  máximo, com velocidade da mistura de 10⁻⁴ m/s), e o holdup segue um de quatro
  caminhos:
    - *Tubo cheio*, o gás subindo através de líquido parado: `hagedorn_brown_modified`,
      `beggs_brill`, `orkiszewski`, `orkiszewski_modified`, `duns_ros`, `chierici`,
      `aziz_govier_fogarasi`, `pearson`, `hasan_kabir`, `dukler_minami` e `guzhov` (que
      não tem valor com nove partes de gás em dez); também o `mukherjee_brill`, devagar
      (de 0,97 a 0,99 a 10⁻⁸ m/s).
    - *Um valor abaixo do tubo cheio*: o fim da carta de holdup, 0,968, no `eaton` e no
      `dukler_eaton`, qualquer que seja a razão; 0,924 no `beggs_brill_palmer`, o seu
      fator para escoamento ascendente aplicado ao tubo cheio, qualquer que seja a razão
      até essa fração de líquido; e um valor que a razão entre as vazões define, com
      partes iguais de gás e de líquido 0,91 no `dukler`, 0,94 no `dukler_hughmark`,
      0,62 no `lockhart_martinelli` e no `oliemans`, e 0,53 no `olujic`.
    - *O holdup sem escorregamento*, nos métodos que não têm um holdup próprio:
      `poettmann_carpenter`, `baxendell_thomas`, `fancher_brown` e `yocum`.
    - *0,049 no `hagedorn_brown`*, o primeiro ponto da sua carta de holdup, qualquer que
      seja a razão: menos líquido do que entra, o que o método avisa. O
      `hagedorn_brown_modified` não fica abaixo do holdup sem escorregamento.

    Em três métodos o atrito não some, porque uma carta é prolongada além do seu fim. O
    fator de perda de energia do `poettmann_carpenter` e do `fancher_brown` é prolongado
    ao longo do último segmento da sua carta, com um `CorrelationRangeWarning`, e sobe
    mais depressa do que o quadrado da velocidade cai: com partes iguais de gás e de
    líquido, o termo de atrito do `poettmann_carpenter` é 0,14 do peso do líquido a
    0,01 m/s e 0,86 a 10⁻⁸ m/s, e o do `fancher_brown` é 2,8 vezes esse peso a 0,01 m/s
    e 12.000 vezes a 10⁻⁴ m/s. (O `baxendell_thomas` também é prolongado, com menos
    inclinação, e vai ao repouso.) O atrito do `yocum` fica entre 0,6 e 4,3 % do peso do
    líquido qualquer que seja a velocidade: no primeiro segmento da sua carta, e abaixo
    dele, onde o método avisa, o fator varia quase com o inverso do quadrado da
    velocidade.

- **Os fins das cartas.** Uma carta termina onde terminaram os dados dos seus autores, e
  um escoamento pode estar além dela. O que o rodlift faz nesse caso está na descrição
  de cada método, e estes métodos também avisam, com um `CorrelationRangeWarning` que
  nomeia a carta e o seu fim com as mesmas palavras para todo escoamento nessa
  condição, de modo que um perfil de pressão avisa uma só vez:
    - *Mantido no valor do fim.* A carta de holdup de Eaton (`eaton`, `dukler_eaton`):
      holdup de 0,009 abaixo de um grupo de holdup de 0,001 e de 0,968 acima de 10. A
      curva do fator de escoamento de Hughmark (`dukler_hughmark`): 0,11 abaixo de
      `Z` = 1 e 0,98 acima de 100. As três cartas de Hagedorn & Brown
      (`hagedorn_brown`, e `hagedorn_brown_modified` fora do escoamento em bolhas):
      fora de números de viscosidade do líquido de 0,002 a 0,49, fora de abscissas da
      carta de holdup de 2,3×10⁻⁶ a 5,2×10⁻³, e acima de uma abscissa da correção
      secundária de 0,089.
    - *Prolongado em linha reta.* A carta de holdup de Dukler (`dukler`): abaixo de um
      número de Reynolds de 100 e abaixo de uma fração de líquido sem escorregamento de
      0,001. O multiplicador de atrito de Thom no método de Griffith, Lau, Hon &
      Pearson (`pearson`): com um líquido menos de 5,3 ou mais de 794 vezes mais denso
      que o gás. A carta de atrito de Yocum (`yocum`): abaixo de um número de Froude
      ao quadrado, `v_m²/(g d)`, de 0,02.

    A curva de holdup de Lockhart & Martinelli (`lockhart_martinelli`, `oliemans`) não é
    uma delas. Ela termina em um parâmetro de Martinelli de 10, com holdup de 0,57, e o
    seu último segmento é prolongado sem aviso, até o tubo cheio em um parâmetro de 48.
    Também não o são as duas cartas do holdup de Chawla, prolongadas em linha reta. Nem
    as cartas de Duns & Ros (`duns_ros`), cujos segmentos das pontas são prolongados sem
    aviso. A F1 começa em um número de viscosidade do líquido de 0,0042 e as F2 a F7
    perto de 0,002, e a água fica perto disso ou abaixo: 0,0026 a 1 mPa·s, 0,0008 a 0,3
    mPa·s (com tensão superficial de 0,06 N/m). Um aviso abaixo da F1 viria com todo
    escoamento de água. Nem a carta de C₂ de Griffith & Wallis no `orkiszewski`, no
    `orkiszewski_modified` e no `chierici`, que é lida na sua curva de número de
    Reynolds da bolha de 3.000 abaixo dela e na de 8.000 acima dela.

- **Com que frequência se chega a um fim.** Contado em 200 poços verticais e 200 linhas
  horizontais sorteados, que a suíte de testes guarda: poços de 800 a 3.500 m com
  colunas de 2⅜ a 4½ pol., de 0,3 a 4 MPa na cabeça e de 5 a 800 m³/d de líquido em
  coluna de 2⅞ pol. (na proporção da área nas outras); linhas de 200 m a 10 km, de 2 a
  12 pol., com 0,2 a 3 MPa na saída e de 20 a 1.500 m³/d em uma linha de 4 pol.; óleos
  de 15 a 45 °API com 10 a 600 m³/m³ de gás e até 95 % de água.
    - *Linhas.* O início da carta de Yocum em 26 das 200 (13 %), linhas lentas com
      pouco gás. O fim da carta de holdup de Eaton em 18 com o `eaton` (9 %) e em 15
      com o `dukler_eaton`, linhas com pouco gás. A carta de Dukler abaixo de um
      número de Reynolds de 100 em 10 (5 %) e a curva de Hughmark abaixo de `Z` = 1 em
      4 (2 %), linhas lentas de óleo pesado. Os outros fins em nenhuma.
    - *Poços.* O início da carta de Thom em 24 dos 200 (12 %), onde o gás é denso no
      fundo. O método original de Hagedorn & Brown percorre 195 dos poços (nos outros
      cinco o escoamento na cabeça é crítico para ele), e o modificado todos os 200
      (*O termo de aceleração de Hagedorn & Brown*, abaixo). O original sai da carta
      do número de viscosidade em 35 dos seus poços (18 %), da carta de holdup pelo
      seu fim em 49 (25 %) e da carta da correção secundária em 1; o modificado em 23
      dos seus poços, nenhum e 5.
- **O método original de Hagedorn & Brown em poços lentos.** O holdup das suas cartas
  fica com frequência abaixo do holdup sem escorregamento, o que o escoamento
  ascendente não permite: o líquido andaria mais depressa que o gás. Brill & Mukherjee
  (1999, p. 30) o substituem nesse caso pelo holdup sem escorregamento, que é o que o
  `hagedorn_brown_modified` faz (ele também usa o holdup de Griffith no escoamento em
  bolhas). O `hagedorn_brown` é o método como foi publicado, e avisa onde isso
  acontece, com um `CorrelationRangeWarning`: em 170 dos 195 poços da amostra acima
  que ele percorre (87 %). Nesses 195 poços a pressão de fundo do método modificado
  fica 8 % acima da do original na mediana, mais de 10 % acima em 86 poços (44 %) e
  mais que o dobro em 32 (16 %), 8,8 MPa contra 2,1 MPa em um poço de 15 m³/d com
  coluna de 4½ pol. Quanto mais lento o poço, maior a diferença: mediana de cerca de
  60 % nos poços com menos de 20 m³/d (como em coluna de 2⅞ pol.) e de 1,4 % nos de mais
  de 150 m³/d. Ela fica abaixo da do original em 22 poços (11 %), em no máximo 3,3 %,
  onde o seu termo de aceleração é o menor (próximo item): poços com mais gás, 300
  m³/m³ na mediana contra 68 nos outros. Contra poços medidos, Lawson & Brill (1974,
  [doi:10.2118/4267-PA](https://doi.org/10.2118/4267-PA)), que rodaram o método em 726
  testes de poços com as suas cartas estendidas como o apêndice deles lista, concluem
  que ele "superestima a perda de pressão para os óleos mais pesados e subestima a
  perda de pressão para os óleos mais leves" (p. 910). Dos dois, use o
  `hagedorn_brown_modified` nas vazões do bombeio mecânico;
  *O método padrão para poços*, acima, compara os dois com poços medidos, e com os
  erros que Aziz et al. (1972) trazem para o método.
- **O termo de aceleração de Hagedorn & Brown.** Os livros trazem o método com o grupo
  de energia cinética da massa específica com escorregamento, `E_k = ρ_s v_m v_sg / p`
  (Brill & Mukherjee 1999, Eqs. 4.8 e 4.9), e dizem desse termo que ele "was not used
  by Hagedorn and Brown to analyze their data and is known to overpredict
  acceleration" (p. 30). Onde o gás anda depressa na cabeça do poço (muito gás, pressão
  de cabeça baixa, vazão alta), o holdup das cartas fica muito acima do holdup sem
  escorregamento, a massa específica com escorregamento é muitas vezes a sem
  escorregamento, e o `hagedorn_brown`, que mantém o termo, interrompe ali o perfil de
  pressão em escoamento crítico. Isso acontece em 5 dos 200 poços da amostra acima,
  todos na própria cabeça, onde o gás anda a 33 a 102 m/s, o holdup sem escorregamento
  é de 0,02 a 0,05 e o das cartas de 0,40 a 0,66. O `hagedorn_brown_modified` usa o
  termo de Duns & Ros, com a massa específica sem escorregamento (Eq. 4.53), que é a
  quarta modificação da mesma página, e percorre todos os 200.
- **A massa específica da golfada de Orkiszewski abaixo da sem escorregamento.** Os
  limites inferiores do método para o seu coeficiente de distribuição Γ (Brill &
  Mukherjee 1999, Eqs. 4.77 e 4.78) não mantêm a massa específica da golfada igual ou
  acima da sem escorregamento: o líquido andaria mais depressa que o gás. Brill &
  Mukherjee (p. 38) dizem que Γ "can become too large a negative number for high flow
  rates corresponding to large values of v_m", e substituem ali a massa específica da
  golfada pela sem escorregamento, e o atrito pelo da mistura sem escorregamento: é o
  `orkiszewski_modified`. Isso acontece também abaixo de 10 ft/s, onde o limite é
  `Γ ≥ −0.065 v_m`, como numa golfada com óleo contínuo a 4,9 ft/s em coluna de 3 pol.
  O `orkiszewski` mantém o método como foi publicado e avisa, com um
  `CorrelationRangeWarning`: em 105 dos 200 poços da amostra acima. Em 6 deles a
  massa específica da golfada fica também abaixo da do gás. Ali ela é mantida na do
  gás, e o atrito, que só ali é negativo, em zero, e o método também avisa isso. Nos
  105 poços a pressão de fundo do `orkiszewski` fica abaixo da do
  `orkiszewski_modified`: 3,2 % na mediana, mais de 10 % em 21 poços e no máximo 41 %,
  1,8 MPa contra 3,1 MPa em um poço de 254 m³/d com coluna de 3 pol. Onde o método não
  avisa, os dois concordam na mediana e diferem em no máximo 4,3 %, acima de 10 ft/s,
  onde o método modificado tem as suas próprias equações para Γ. Com líquidos viscosos
  um Γ positivo grande pode pôr a massa específica da golfada acima da do líquido; os
  dois métodos a mantêm então na do líquido, um holdup de 1, e avisam (nenhum dos 200
  poços chega a isso). Onde o `orkiszewski` avisa, use o `orkiszewski_modified`.
- **A bolha de Taylor de Orkiszewski e de Chierici et al. em líquidos viscosos.** No
  escoamento em golfadas os dois métodos tiram o holdup da velocidade de ascensão da bolha
  de Taylor, `v_b = C₁ C₂ √(g d)`, com C₁ lido na carta de Griffith & Wallis (1961,
  Fig. 8) no número de Reynolds da bolha `ρ_L v_b d / μ_L`. A carta foi medida com ar e
  água até um número de Reynolds da bolha de 485, um ponto de Dumitrescu em C₁ = 0,2, e
  dali é traçada até a origem sem nenhuma medição. Num líquido viscoso o número de
  Reynolds da bolha fica abaixo de 485, e C₁ e a velocidade de ascensão vão a zero: a
  bolha quase não sobe, e o holdup da golfada cai a cerca do holdup sem escorregamento.
  Num óleo de 850 kg/m³ que quase não escoa, isso acontece a partir de 12,6 mPa·s em
  coluna de 2⅜ pol., 17,1 mPa·s em 2⅞ pol., 23,2 mPa·s em 3½ pol. e 35,3 mPa·s em
  4½ pol. O `orkiszewski`, o `orkiszewski_modified` e o `chierici` avisam ali, com um
  `CorrelationRangeWarning`. Num óleo de 50 mPa·s em coluna de 62 mm, com 0,05 m/s de
  líquido e 0,5 m/s de gás, os três dão 0,1 a 0,9 kPa/m, e o `aziz_govier_fogarasi`, o
  `hasan_kabir` e o `duns_ros`, que não leem a carta, 3,9 a 4,2 kPa/m. Dos 200 poços da
  amostra acima, 38 chegam a isso. Neles a pressão de fundo do `orkiszewski_modified`
  fica abaixo da mediana desses três métodos: 14 % na mediana, mais de 25 % em 12 poços
  e no máximo 51 %; nos outros 162 poços ela fica a 0,8 % dela na mediana. Os próprios
  três concordam a 1,7 % da sua mediana, na mediana, nos dois grupos. Acima de um número
  de Reynolds do líquido de 6.000, onde a carta de C₂ termina, as equações de
  Orkiszewski não leem C₁, e a extensão de Chierici et al. soma 0,2 v_m a ele, de modo
  que a velocidade de ascensão dá um degrau ali: num óleo de 850 kg/m³ em coluna de
  62 mm, um fator de 1,26 no `orkiszewski` e de 1,93 no `chierici` a 20 mPa·s, e de 119
  e 353 a 50 mPa·s. Onde eles avisam, use um dos três métodos citados.
- **Escoamento anular de Hasan & Kabir.** O método tem escoamento anular onde o gás é
  mais rápido que `3.1 [σ g (ρ_L − ρ_g)/ρ_g²]^¼` (Hasan & Kabir 1988, Eq. 13), qualquer
  que seja a vazão do líquido: "cerca de 50 ft/s [15 m/s]" para ar e água nas condições
  padrão, e 1,5 m/s sob um gás de 50 kg/m³, com um óleo de 800 kg/m³ e tensão
  superficial de 20 mN/m. As suas equações desse padrão são as do núcleo de gás com as
  suas gotas, em um tubo que o núcleo preenche: o filme "é tipicamente menor que 5 % do
  diâmetro do tubo, o que introduz pouco erro mesmo quando ele é desprezado no cálculo
  do diâmetro do tubo" (p. 269). Na pressão de um poço, um escoamento que é quase todo
  líquido tem um gás com essa velocidade. O `hasan_kabir` pergunta primeiro pelos dois
  critérios do escoamento em bolhas (uma fração de gás do escoamento em bolhas abaixo de
  0,25, ou abaixo de 0,52 em um líquido rápido o bastante para quebrar as bolhas) e tem
  escoamento anular onde nenhum dos dois é atendido: com esse óleo a 3 m/s em coluna de
  62 mm, o escoamento é de bolhas dispersas até 5,2 m/s desse gás. O Apêndice do artigo
  lista os critérios sem uma ordem. Até a versão 1.1 o do escoamento anular era
  perguntado primeiro, e um poço de 3.000 m dessa coluna com 600 m³/d de um óleo de
  38 °API, 250 m³/m³ de gás e 8 MPa na cabeça do poço tinha 37,0 MPa no fundo. Ele tem
  30,1 MPa agora, onde oito dos nove outros métodos para poços têm 26,9 a 29,7 MPa e o
  `aziz_govier_fogarasi` tem 21,3 MPa.

    Os escoamentos que continuam anulares ainda podem ter muito líquido. O fator de
    atrito do filme no artigo, `1 + 300 δ/d = 1 + 75 (1 − f_g)` (Eqs. 38 e 39), faz do
    filme um quarto do holdup: onde o holdup passa de 0,2 o filme é mais espesso que os
    5 % do artigo, e o método emite um `CorrelationRangeWarning` com a espessura. Para
    dois fluidos dados isso é um só holdup sem escorregamento, qualquer que seja a
    velocidade do gás: 0,12 com o óleo e o gás acima. O gradiente fica então longe do
    dos outros métodos, para um lado ou para o outro. Com o óleo acima a 2 m/s e o gás a
    5 m/s, um filme de 0,080 do diâmetro, ele é de 15,8 kPa/m, 87 % dele de atrito, onde
    os nove outros métodos para poços têm 3,0 a 6,2 kPa/m. Com o óleo a 1 m/s e o gás a
    1,54 m/s, um filme de 0,094, ele é de 2,4 kPa/m onde eles têm 3,7 a 4,9 kPa/m: o
    peso é o do núcleo, sem o filme. Nesse segundo escoamento o holdup, 0,377, também
    fica abaixo do holdup sem escorregamento, 0,394, com o qual o líquido subiria mais
    rápido que o gás: em um tubo ascendente o método emite ali um segundo
    `CorrelationRangeWarning`. No poço acima, os últimos 16 m abaixo da cabeça do poço
    são anulares, com um filme de 0,084 a 0,086 do diâmetro e um gradiente de 22 a
    23 kPa/m, três vezes os 7,6 kPa/m das bolhas dispersas logo abaixo deles.

    Nos poços medidos do estudo (*O método padrão para poços*, acima) a ordem dos
    critérios muda a pressão do `hasan_kabir` em três dos 44 poços de Aziz et al. e em
    nove dos 27 de Chierici et al. Dos poços que mudam, nove ficam mais perto da pressão
    medida e três mais longe dela. Nos 27 o método erra 7,4 % em valor absoluto, onde
    errava 11,1 %; nos 12 deles com 150 m³/d de óleo ou mais, onde estão os nove, ele
    fica 6,1 % acima na média, onde ficava 13,9 % acima, e no máximo 49 % acima, no poço
    de 1.092 m³/d, onde ficava 76 % acima. Nos 44 ele erra 8,6 % em valor absoluto, onde
    errava 9,1 %. As versões 0.1.0 e 0.2.0 do estudo, que rodam o rodlift 1.0.0, têm os
    números de antes. Com a nova ordem o método dá o primeiro aviso em cinco dos 27
    poços, o de 1.092 m³/d entre eles, e em um dos 44, e o segundo em três dos 27.

- **A carta de atrito de Eaton com pouco gás.** A carta não tem um limite para o
  escoamento só de líquido. Na sua reta, de uma abscissa de cerca de 4.000 até 7×10⁴, o
  fator de atrito cai de 7 para 0,07, onde um fator de Moody é de 0,02 a 0,03. Brill &
  Beggs (1991) relatam que essa reta provavelmente está incorreta e que a correlação
  fornece um fator de atrito extremamente alto quando o escoamento se aproxima do
  líquido monofásico. O rodlift usa a carta como ela foi traçada, com um
  `CorrelationRangeWarning` na reta, e abaixo da carta, onde o gás é pouco demais para
  que ela tenha uma linha, usa o fator de atrito da mistura homogênea, que coincide com
  o do líquido. Um perfil de pressão que cruza o ponto de bolha vê, portanto, o
  gradiente de atrito saltar onde a carta começa: de 13 para 3.600 Pa/m em um poço de
  2.000 m, poucos metros acima do ponto de bolha, e de 372 para 9.200 Pa/m em uma linha
  horizontal. Com pouco gás, escolha outro método.
- **O método de Eaton fora dos tubos dos seus ensaios.** A carta de atrito tem uma curva
  para cada um dos três diâmetros dos ensaios, 2, 4 e 17 pol. (51, 102 e 432 mm), e o
  rodlift interpola entre elas. Um tubo menor usa a curva de 2 pol. e um maior a de
  17 pol., com um `CorrelationRangeWarning` (os diâmetros têm uma margem de 5 %, de
  modo que uma coluna de 2⅜ pol., com 1,995 pol. de diâmetro interno, é tomada como um
  tubo de 2 pol.). Brill & Beggs (1991) desaconselham o método em tubos com menos de
  2 pol. e pedem cuidado acima de 17 pol.: uma carta prolongada até 32 pol. deu menos
  perda de carga que o gás sozinho. Por isso as curvas não são prolongadas.
  Prolongadas linearmente no diâmetro, elas dão 18 Pa/m em uma linha de 32 pol. com
  gás a 10 m/s e 40 kg/m³ e 0,3 % de líquido, dois terços do atrito do gás sozinho; a
  curva de 17 pol. dá 35 Pa/m.
- **O holdup de Dukler com um gás leve.** Com um gás de cerca de 1 kg/m³, como perto da
  pressão atmosférica, o holdup do `dukler` pode cair quando a vazão de líquido sobe. Em
  um tubo horizontal de 100 mm com água, e um gás de 1,2 kg/m³ a 8 m/s, ele vai de 0,022
  com 0,05 m/s de líquido a 0,016 com 0,077 m/s, e sobe a partir daí. Isso está na carta
  de holdup: mais líquido leva o escoamento a uma curva de número de Reynolds maior,
  cujo holdup é menor, e com um gás leve isso pesa mais do que a subida ao longo de cada
  curva. O atrito sobe o tempo todo, e com um gás de 3 kg/m³ o holdup também. Até a
  versão 1.1 a carta era lida de outro modo entre as suas curvas: o holdup deste
  escoamento dava um salto de −24 % em 0,0767 m/s, e o de uma linha grande a alta
  pressão podia ficar abaixo do holdup sem escorregamento ([Modelling
  choices](verification.md#modelling-choices)).
- **As temperaturas** vêm das temperaturas do meio nas duas extremidades do tubo. O
  fluido está à temperatura do meio, ou a acompanha com a distância de relaxação de
  Shiu & Beggs de cada trecho; não há balanço de energia acoplado. Em um poço o meio
  segue a profundidade vertical, com um único gradiente geotérmico entre as duas
  extremidades. Em um tubo horizontal, e em uma linha em terreno acidentado (um tubo
  cujo desnível entre as extremidades é menor que a metade da altura que ele percorre,
  subindo e descendo), o meio segue a distância ao longo do tubo, e o fluido está à
  temperatura dele.
- **Tamanho do passo.** O perfil escolhe os seus passos a partir de uma estimativa do
  erro de cada passo, com passos curtos em torno de uma mudança de regime de
  escoamento, onde o gradiente da maioria das correlações dá um salto, e informa a soma
  das estimativas (`pressure_error`). Esse é o erro devido ao tamanho do passo, não o
  erro da correlação. Com segmentos iguais (`segments=...`), um salto dentro de um
  segmento custa precisão, e a pressão final varia em degraus quando a vazão muda: até
  400 kPa entre vazões vizinhas em um exemplo com 50 segmentos, contra 2 kPa com o
  padrão. Um segmento assim é mantido quando o salto muda a sua variação de pressão em
  no máximo `error_tolerance` da pressão, e é `"not_converged"` caso contrário. Onde a
  pressão fica em uma mudança de regime ao longo do tubo, os passos escolhidos a seguem
  em passos de metros. Um perfil que escolhe os seus passos avalia o gradiente no máximo
  100.000 vezes, e mais 1.000 para cada trecho do tubo, e depois marcha o resto em
  segmentos iguais, com um aviso.
- **Um segmento com duas respostas.** Onde o gradiente dá um salto com a pressão, a
  equação de um segmento que contém o salto pode ter duas soluções, e o perfil encontra
  a do lado de onde ele vem. Um perfil calculado da cabeça do poço para baixo e outro
  de volta, a partir da pressão final do primeiro, diferem então nesse segmento, pelo
  salto vezes o comprimento dele. Uma mudança de regime de escoamento é um salto desses.
  O fator de atrito de `beggs_brill` é outro: ele é 64/Re até um número de Reynolds de
  2.000 e o de um tubo liso acima disso, 0,032 e 0,049 nesse ponto. Em um exemplo, um
  poço de 300 m em 30 segmentos iguais, o caminho de volta termina 4,5 kPa abaixo dos
  500 kPa da cabeça do poço, tudo no segmento da cabeça; com os passos que o próprio
  perfil escolhe, ele termina 39 Pa abaixo, dentro do erro que ele informa.
- **Um único tubo.** Um perfil percorre um tubo ou um poço de uma ponta à outra; não há
  redes, chokes nem equipamentos de elevação artificial dentro dele.

## Bombeio mecânico

- **Modelo preditivo de um poço vertical.** A equação da onda amortecida, com
  amortecimento viscoso (Gibbs) e um termo opcional para o anular entre as hastes e o
  fluido (Lea). Não são modelados o atrito de Coulomb (mecânico), os poços desviados ou
  tortuosos e a inércia do fluido.
- **Movimento da haste polida**: ou a cinemática exata de uma unidade de bombeio de viga
  a partir das suas dimensões da API Spec 11E (`PumpingUnit`: Classe I, Classe III com
  contrabalanceio na manivela e unidades balanceadas a ar, com velocidade constante da
  manivela), ou uma série de Fourier no ângulo da manivela (`SurfaceMotion`). Os
  coeficientes de Fourier padrão são a média de Laine, Cole & Jennings (1989) para
  unidades convencionais, com diferença de até cerca de 9 % do curso em relação a uma
  unidade específica (3 % em média); `SurfaceMotion.harmonic` fornece o movimento
  harmônico simples. A variação da velocidade da manivela (escorregamento do motor) não
  é modelada, e as dimensões da unidade precisam ser informadas: o rodlift não traz
  catálogo de unidades comerciais.
- **Torque no redutor** (`torque_analysis`, `gearbox_torque`): segue o método dos
  fatores de torque da API, com contrabalanceio na manivela ou a ar e, opcionalmente, a
  inércia de articulação da viga; a inércia rotativa (velocidade variável da manivela) e
  a eficiência de torque da estrutura não estão incluídas. `torque_analysis` e
  `optimum_counterbalance` recebem uma carta simulada e recusam uma carta diagnosticada,
  que não guarda a sua carta de superfície; `gearbox_torque` recebe as cargas de uma
  carta medida nos seus ângulos de manivela.
- **Análise diagnóstica** (`diagnose`): calcula a carta de fundo e o perfil de cargas
  nas hastes a partir de uma carta de superfície medida (posição e carga igualmente
  espaçadas no tempo ao longo de um ciclo), por diferenças finitas ou por série de
  Fourier, com um coeficiente de amortecimento informado ou estimado a partir da
  potência hidráulica (`estimate_damping`). O amortecimento é constante ao longo do
  ciclo e a coluna de hastes tem um único material; a conversão de uma carta de carga
  versus posição em uma série temporal fica a cargo do usuário. Por padrão, apenas os 20
  primeiros harmônicos da posição medida são usados, para que o ruído dela não chegue à
  carta de fundo; a carga é usada como medida. A carta é tratada como periódica.
  `diagnose` relata a que não é um ciclo inteiro: mais de um ciclo, ou um último ponto
  que não leva de volta ao primeiro, por 1 % de um ciclo ou mais. Ela lê apenas a
  posição, e um salto precisa se destacar do ruído da posição e das reversões do
  movimento para ser relatado. Não se verifica se os pontos estão igualmente espaçados
  no tempo, e uma carta de menos de 24 pontos não tem o seu ciclo verificado.
- **As unidades e a ordem de uma carta de superfície.** `diagnose` também relata uma
  carta cuja carga média fica abaixo da metade do peso das hastes no fluido, como uma em
  kN ou lbf; um curso que aceleraria a haste polida mais que a gravidade, como a maioria
  dos cursos em polegadas; e uma haste polida que não se move, ou que tira potência do
  poço, como com os pontos na ordem inversa do tempo. A função não vê uma posição em
  pés, cargas grandes demais, nem a ordem inversa na carta de um poço que não bombeia.
  Uma bomba que dá potência às hastes não é relatada: com um amortecimento suposto, isso
  é comum em poços que quase não bombeiam.
- **A leitura de uma carta de fundo** (`read_pump_card`) tira de uma carta de fundo, de
  `simulate` ou de `diagnose`, o curso total e o curso útil, o enchimento, as duas linhas
  de carga e a carga de fluido, a pressão de sucção que a carga de fluido dá sob uma
  pressão de descarga que é dada, o curso de gás e o de líquido, e uma de três condições:
  bomba cheia, interferência de gás ou pancada de fluido (Gibbs 2012; Takacs 2015). Os
  livros deixam as linhas de carga e a abertura da válvula de passeio ao olho do
  analista. As regras pelas quais a função as lê são dela, e
  [a página de teoria](theory/rod-pump.md#a-leitura-de-uma-carta-de-fundo) as enuncia. O
  que a leitura não diz:
    - *A pressão de sucção é uma diferença pequena entre dois números grandes.* A carta
      de uma simulação devolve a pressão de sucção da simulação. Por `diagnose`, nas
      simulações de um teste com 0,3, 1,5 e 3 MPa na sucção, a carga de fluido foi lida
      0,6 a 1,1 % acima e a pressão de sucção 0,06 a 0,11 MPa abaixo: o simulador tem o
      amortecimento das hastes no fluido (`damping_viscosity`), que o diagnóstico não
      tira da carta, e com quase nada dele as cargas de fluido concordaram dentro de
      0,02 %. É o erro que Gibbs aponta: "the analyst will read a fluid load that is too
      large, and this will result in a computed pump intake pressure that is too low"
      (2012, p. 180). O fator de amortecimento do diagnóstico pesa mais: em uma
      simulação com água e 3 MPa na sucção, cada 0,01 entre ele e o fator da simulação
      moveu a carga de fluido em 1,7 % e a pressão de sucção em 0,15 MPa. Amortecimento
      de menos no diagnóstico dá uma carga de fluido maior e uma pressão de sucção
      menor. Uma carta medida tem, além disso, o atrito do seu poço.
    - *A pressão de descarga é dada*: `discharge_pressure` de uma simulação, ou a função
      desse nome. O procedimento de Gibbs (2012, pp. 166-172), que a encontra junto com
      a pressão de sucção, não está implementado.
    - *O curso de líquido depende de onde se supõe que o gás está* (`min_valve_spacing`).
      A equação de Gibbs (2012, Eq. 4.19) é a de uma camisa em que o gás subiu acima do
      líquido, ou a de uma bomba sem volume entre as válvulas no fim do curso: nenhum gás
      fica ali. O livro desenha a camisa assim, e diz dela: "In reality, the gas and
      liquid are mixed" (p. 169). Dada a distância entre as válvulas, a função lê a
      câmara como uma só mistura, como é a câmara de `simulate`, e parte do gás fica
      entre as válvulas; com zero, o padrão, vale a equação como está escrita. Os dois
      cursos de líquido diferem pelo gás que fica, e a função não sabe de qual dos dois
      uma bomba está mais perto. As cartas simuladas dos testes são de uma câmara que é
      uma só mistura: mostram quanto as duas hipóteses se afastam uma da outra, e não
      quanto qualquer delas se afasta de um poço. De uma bomba com 0,35 a 0,49 m entre
      as válvulas no fim de um curso de 2,1 a 2,4 m, a equação como está escrita deu
      1,6 a 1,8 % menos líquido do que a simulação com água onde `simulate` tinha um
      `fillage` de 0,5, e 4,5 a 5,4 % menos com 0,3, sob 0,3 MPa na sucção; 8,3 a 8,6 %
      e 35 a 36 % menos sob 3 MPa; e 2,5 a 74 % menos com óleo e gás. Com a distância
      da simulação, o líquido voltou dentro de 0,8 % com água e de 1,6 % com óleo e gás:
      a leitura e o simulador fazem a mesma câmara. A distância é `min_valve_spacing`
      do resultado de uma simulação, e não `dead_space` da bomba, o espaçamento com as
      hastes em repouso; para uma carta medida, é esse espaçamento menos a descida do
      pistão além da posição de repouso, onde ela é conhecida. A compressão do líquido
      e o gás que entra em solução nele ficam de fora.
    - *Pancada de fluido e interferência de gás são distinguidas só pela pressão de
      sucção.* A carga de fluido como parte da maior que a bomba pode ter é 1 menos a
      pressão de sucção sobre a pressão de descarga; por isso o limite (0,98 por padrão,
      um argumento) é uma pressão de sucção de 2 % da pressão de descarga: abaixo dela,
      uma bomba que não está cheia é lida como em pancada de fluido, de onde quer que
      tenha vindo o seu gás, e acima dela como em interferência de gás. O manual dá o
      princípio e nenhum número (Takacs 2015, p. 484). Sob uma pressão de descarga
      menor que cinquenta atmosferas, 5,066 MPa, nenhuma carta com uma atmosfera ou
      mais na sucção é lida como pancada de fluido: em um teste, um poço de 300 m em
      pump-off, com 0,11 MPa na sucção de uma bomba cheia pela metade sob 3,4 MPa, é
      lido como interferência de gás. E uma bomba cujo único gás é o gás livre do
      próprio fluido é lida como pancada de fluido onde a sua pressão de sucção é baixa
      assim: um óleo com 3 m³/m³ de gás a 0,2 MPa, sob 11 MPa. Uma carga de fluido lida
      1 % acima pode levar uma carta para o outro lado do limite, como levou uma
      simulação dos testes, diagnosticada por qualquer dos dois métodos. Uma bomba com
      a sucção restringida não é distinguida de uma em pump-off: as suas cartas "are
      very similar to cards found in pumped-off conditions" (Takacs 2015, p. 487).
    - *Com a coluna de produção que não é ancorada, os cursos são os da camisa.* A carta
      é referida à camisa antes de ser lida, e `gross_stroke`, `net_stroke` e `fillage`
      são os dessa carta, e não os das posições como foram dadas: uma bomba cheia tem
      um enchimento de 1. A diferença entre as duas posições extremas como foram dadas é
      `plunger_travel`, que é o curso total "relative to the casing" de Gibbs (2012,
      Eq. 3.42): sobre ele, o curso útil de uma bomba cheia fica menor pelo alongamento
      da coluna (em um teste, 0,10 m em 2,25 m, o que deixa 0,954, e 0,948 com o
      enchimento da carta, 0,993). A carta tem de ser a de uma coluna que se alonga.
      Onde o curso na camisa sai maior que o percurso do pistão por mais do que a
      distância entre os pontos da carta nos dois extremos desse percurso, a função
      avisa: na posição mais alta e na mais baixa, a distância até o mais afastado dos
      dois pontos vizinhos, as duas somadas. Uma carta não mostra de um extremo do seu
      percurso mais do que isso: em um teste, uma carta de sessenta pontos de uma coluna
      que se alonga saiu 14 µm maior, onde as duas distâncias somam 50 mm, e nada é dito
      dela. A carta de uma bomba cheia em coluna ancorada é uma que sai maior, pelo
      alongamento da coluna onde a sua carga entra e sai com o pistão parado, como em
      uma carta de linhas retas. Nem toda carta assim sai: das cartas inteiras de três
      simulações de uma bomba de água, a de 800 m saiu 5 mm maior e recebeu o aviso, e
      as de 300 e de 500 m saíram 0,4 mm menores, onde a coluna se alongaria 2 e 6 mm. E
      quanto menos pontos tem uma carta, mais afastados eles ficam, e mais ela pode sair
      maior sem que nada seja dito: a carta de uma simulação a 1.500 m, de 400 pontos,
      saiu 63 mm maior e recebeu o aviso, também com um ponto a cada quatro; com um a
      cada dez, quarenta pontos, saiu de 54 a 65 mm maior a partir de cada um dos dez
      pontos em que a contagem pode começar, e recebeu o aviso a partir de sete deles,
      as duas distâncias somando de 67 a 104 mm a partir dos outros três. A carta de uma
      bomba que não está cheia não dá esse sinal.
    - *Vazamentos e falhas mecânicas não têm classe.* Das vinte cartas da Tabela 6.1 do
      manual (Takacs 2015, pp. 489-490), a função lê a carta ideal, a bomba cheia com
      atrito não contabilizado (como um indicador, que precisa de `rod_diameter` para a
      linha de empuxo de uma carta de cargas reais), a pancada de fluido leve e a
      severa, o poço em pump-off e a interferência de gás. Ela não lê o pistão que bate,
      a âncora da coluna que escorrega, a camisa torta ou que prende, a camisa gasta ou
      rachada, o pistão que prende, a bomba com bloqueio de gás, a bomba com a sucção
      restringida, a válvula de passeio ou a bomba que vaza, pouco ou muito, a válvula
      de pé que vaza, pouco ou muito, a bomba gasta, o fechamento atrasado da válvula
      de passeio, nem o furo na camisa ou o pistão que sai dela. Uma carta dessas é
      lida, mesmo assim, como uma das três condições.
    - *Cargas muito além de uma linha de carga.* Uma amostra de uma célula de carga que
      não é como as outras, ou o golpe de um pistão que bate, pode ficar mais de uma
      carga de fluido além de uma linha de carga. Onde as cargas do último décimo da
      subida e as do último décimo da descida são planas e afastadas, como na carta de
      uma bomba cujas válvulas abrem antes do último décimo de um curso, essas cargas
      não fazem uma linha nem movem uma. A função lê as linhas sem as cargas mais altas
      da carta que contam por menos da metade do último décimo da subida, e sem as mais
      baixas que contam por menos da metade do último décimo da descida, pela distância
      que o pistão percorre nos seus pontos, e relata isso com um `SimulationWarning`
      que dá a faixa das cargas e a faixa que foi lida. Nas cartas das vinte simulações
      de um teste com a coluna de produção ancorada (água, e óleo com gás; enchimentos
      de 1 a 0,3), uma carga ou três, de 1,1 a 30 cargas de fluido além de uma linha
      junto ao fim do seu curso, ou uma no meio da subida, deixaram a leitura como
      era, até o último dígito. Quatro coisas permanecem. Cargas que contam por metade de
      um décimo ou mais são cargas como as outras: a função não distingue de uma linha
      de carga um pistão que fica apoiado na batida por tanto tempo, nem uma amostra no
      meio do curso de uma carta de poucos pontos (0,63 do décimo da subida em uma
      carta de 40 pontos), e a lê como uma linha ou recusa a carta. Uma coluna de
      produção que não é ancorada alonga-se sob a carga de cada ponto, de modo que uma
      carga muito além de uma linha também move o seu ponto na camisa: nas vinte
      simulações do teste com uma coluna assim, que se alonga de 0,34 a 0,49 de um
      décimo do curso sob uma carga de fluido, a leitura ficou como era com cargas de
      1,1 e 1,5 cargas de fluido além de uma linha, e a carta foi recusada, como uma
      sem linha de carga, com 3. E onde os dois décimos não são planos e afastados, uma
      linha ocupa pouco do seu décimo, e a faixa de todas as cargas é o que a separa
      das cargas anteriores: ali uma só carga muito além de uma linha ainda pode ser
      lida como a linha. Assim é a carta de uma válvula de passeio que abre no último
      décimo da descida, que é relatada como vem: na de uma simulação cuja válvula abre
      0,04 do curso acima do fundo, uma carga de 1,1 cargas de fluido acima da linha
      superior deu uma carga de fluido 1,6 vezes a da simulação, e com ela o aviso de
      uma carga de fluido que não deixa pressão de sucção. Por fim, as cargas que
      ficaram de fora podem ser, afinal, uma linha de carga. Em uma carta desenhada com
      uma carga de 6 kN que cai para 3 kN no topo do curso, e para nenhuma a 0,017 do
      curso acima do fundo, em um terço do último décimo da descida, a função tomou os
      3 kN pela linha inferior, metade da carga de fluido, onde o meio da faixa de
      todas as cargas dá a carga inteira, e com 5,7 kN no lugar dos 3 kN uma carga de
      fluido de 0,3 kN: ela não distingue essas últimas cargas do golpe de um pistão
      que bate, e o seu aviso diz que a carga de fluido é pequena demais se elas são
      uma linha. As cartas de quatro simulações de um teste cuja válvula abre de 0,014
      a 0,057 do curso acima do fundo, como `simulate` as dá e como `diagnose` as
      calcula, não foram lidas assim: a carga antes da abertura é a de uma compressão,
      e não é plana.
    - *O que é relatado e o que é recusado.* Uma carta sem área recebe um
      `SimulationWarning`: a de uma bomba cujas válvulas não abrem, e a de uma bomba que
      quase nada produz, como uma simulação de um teste que produziu 9 litros por dia
      e cuja carta tinha 0,0005 do retângulo das suas faixas de posição e de carga (o
      limite é 0,001). O que se lê das cargas de uma carta assim pode não ser uma carga
      de fluido. Esse aviso é para a carta de uma simulação, e não é de se esperar na de
      um diagnóstico, em que o trabalho que resta na carta segue o fator de
      amortecimento: na simulação com bloqueio de gás dos testes, 0,023 do retângulo
      para cada 0,01 do fator, de modo que o limite do aviso é 0,0004 do fator para
      cada lado. A carta dessa simulação ficou quase sem área com um fator de 0,052.
      Com o fator da simulação, 0,05, ela tinha 0,004 do retângulo e foi lida, como uma
      carta cuja válvula de passeio abre no último décimo da descida, onde a linha de
      carga inferior é lida, o que também recebe um `SimulationWarning`. Com 0,06 ela
      deu trabalho às hastes. Uma carta assim é recusada: ela é percorrida no sentido
      errado, ou é a carta de um diagnóstico com mais amortecimento do que o poço tem,
      como pode ser a de um poço que quase não bombeia. Uma carga da descida que fica de
      novo acima do meio das duas linhas de carga, depois do ponto lido como a abertura
      da válvula de passeio, recebe um `SimulationWarning`: a abertura é o primeiro
      ponto da descida na linha inferior, de modo que uma carga que não é como as
      outras pode ser lida como ela, e o curso útil ficar longo demais. Onde as cargas
      que seguem um ponto assim já estão abaixo do meio, nada é dito. Uma carta que não
      tem linha de carga, como uma cuja carga cai antes do topo do curso, é recusada.
- **O que uma simulação e um diagnóstico aceitam.** Os dois dividem a coluna de hastes em
  células que uma onda de tensão atravessa em um passo de tempo. As células são tantas
  quantos os passos que uma onda leva ao longo da coluna: mais com uma coluna mais longa e
  com uma velocidade de bombeio maior. O `simulate` e o `diagnose` recusam, com um
  `InvalidInputError`, uma coluna de hastes que uma onda leva mais tempo para percorrer do
  que dura o ciclo da bomba, ou da carta: a 8 ciclos/min, mais de 38 km de hastes de aço,
  e com 1.500 m delas, mais de 205 ciclos/min. A malha não tem então mais células do que
  o ciclo tem pontos (vezes `resample` em um diagnóstico). Uma onda percorre a coluna de
  hastes de *Primeiros passos* em 0,04 do seu ciclo, e uma de 5.000 m a 20 ciclos/min em
  0,32. Uma simulação sem `cycles` cobre 15 s do poço no mínimo e 100 ciclos no máximo, e
  a partir de 400 ciclos/min o primeiro é mais do que o segundo: o `simulate` recusa então
  a velocidade, a menos que `cycles` seja informado. Na versão 1.0 nada limitava esse
  trabalho: uma simulação a 100.000 ciclos/min levou doze minutos, e um diagnóstico com
  uma coluna de hastes de 10⁹ km foi interrompido com 1,5 GB de memória, depois de menos
  de um segundo.
- **Escorregamento no pistão** (`plunger_slippage`, `plunger_clearance`): é um cálculo
  à parte, pelas equações empíricas de Patterson et al. ou pela teoria do escoamento
  laminar em folgas; `simulate` não o subtrai da vazão entregue.
  `rod_pump_operating_point` subtrai: o líquido que escorrega ocupa parte da camisa no
  lugar do fluido do poço, de modo que ele sai do volume que a bomba admite (Takacs
  2015, Eq. 4.91), e, com gás livre na sucção, a vazão de líquido entregue cai menos do
  que o escorregamento. O escorregamento não entra na câmara simulada, de modo que a
  sua ajuda na compressão do gás não é contada. As equações empíricas foram ajustadas a
  testes com água e pistões metálicos de 1,5 a 2 in; pistões com anéis ou copos, camisas
  gastas ou riscadas e válvulas com vazamento não são modelados.
- **Verificações de projeto** (`rod_string_loading`, `check_pumping_unit`): comparam uma
  carta com o material das hastes e com as capacidades nominais da unidade de bombeio: o
  `rod_string_loading`, uma carta simulada ou diagnosticada, e o `check_pumping_unit`,
  uma carta simulada, porque lê a carta de superfície e a velocidade de bombeio, que um
  resultado de `diagnose` não guarda. As verificações são o diagrama de Goodman
  modificado para hastes de aço (API RP 11BR, com as variantes de alta resistência e de
  conexões premium apresentadas por Takacs), as capacidades de torque, de estrutura e de
  curso da API Spec 11E, lidas da designação da unidade, a velocidade crítica de bombeio
  (Takacs, Eq. 5.4) e a velocidade nominal do redutor. Elas verificam um projeto dado; o
  rodlift não dimensiona os comprimentos das seções de hastes nem seleciona a unidade.
  Hastes de fibra de vidro, tabelas de redução para luvas slimhole e margens de corrosão
  além do fator de serviço ficam a cargo do usuário. A compressão nas hastes é avaliada
  pela carga efetiva (carga real mais a pressão do fluido multiplicada pela área da
  seção da haste); o simulador não tem atrito no pistão nem perda de carga nas válvulas,
  de modo que a flambagem causada por eles na extremidade inferior da coluna não é
  prevista. Uma carta diagnosticada chega à carga efetiva na extremidade da bomba, nula
  enquanto a válvula de passeio está aberta, com o erro da sua solução da equação da
  onda; por isso a sua verificação admite 3 % da sua carga de fluido: uma compressão
  menor que isso não é apontada, e o erro pode esconder alguma maior (até 5,9 % da carga
  de fluido em poços aleatórios). A margem foi fixada a partir de poços aleatórios
  simulados na malha padrão, ou em uma mais fina, cujas cartas tinham passo de tempo de
  5 ms ou menos: o erro chegou a 2,4 % da carga de fluido, e a 2,3 % em outros 9.572
  deles. Ela não é um limite, e a indicação de compressão na seção inferior pode vir só
  do erro: numa carta mais grossa (a 10 ms ele chegou a 10 %), e onde a carga de fluido
  é uma parte pequena das cargas das hastes. Uma busca pelo maior erro encontrou 7,7 %,
  em um poço cuja carga de fluido é um nono da variação da sua carga na superfície. Numa
  carta grossa, as diferenças finitas com `resample=4`, ou o método de Fourier, erram
  menos que o padrão.
- **Pressão de sucção da bomba a partir do nível de fluido** (`pump_intake_pressure`):
  pressão na cabeça do revestimento, coluna estática de gás calculada por trechos e
  coluna de líquido no anular, aliviada pelo gás que borbulha através dela, segundo
  Hasan, Kabir & Rahman (1988). A coluna de líquido tem uma única massa específica (sem
  separação entre óleo e água), e o regime agitado (churn), acima de uma fração de
  vazios de cerca de 0,55, não é modelado.
- **Ainda não incluídos:** dimensionamento do motor e projeto das seções da coluna de
  hastes.
- **Modelo da bomba.** A câmara admite o fluido que chega à sucção depois da separação
  de gás no fundo, como mistura homogênea, e conserva a sua massa enquanto as duas
  válvulas estão fechadas; a coluna de produção é ancorada ou não. Com as válvulas
  fechadas, o fluido mantém a composição que tinha na sucção: o gás livre segue a lei dos
  gases e nada dele se dissolve na fração de segundo que dura a compressão (Takacs
  2015), e o óleo é comprimido como `BlackOil` comprime um óleo acima do ponto de
  bolha, pela integral da correlação de compressibilidade do óleo do fluido (unida, para
  um óleo com pouco ou nenhum gás, à compressibilidade de um óleo morto). A vazão de líquido é o líquido admitido ao longo do curso efetivo do pistão;
  uma bomba por cujas válvulas não passa fluido, como uma bomba bloqueada por gás, tem o
  status `"not_pumping"`. Não são modelados: a segregação de gás e líquido dentro da
  camisa, o escorregamento pelo pistão que realimenta uma bomba bloqueada por gás, perdas
  de pressão e vazamentos nas válvulas. Uma bomba que enche parcialmente (`fillage`)
  admite gás na pressão de sucção além do fluido do poço, misturado a ele como o seu gás
  livre: a sua válvula de passeio abre tarde no curso descendente, como em uma pancada de
  fluido (Takacs 2015, Seç. 6.4.2.3.1). Esse gás sobe pela coluna de produção com o
  fluido. Com água sozinha, que não tem óleo pelo qual contar o gás, quem o carrega é um
  traço de óleo, um centésimo de milésimo do líquido. Com um enchimento tão pequeno
  que, em algum trecho da coluna de produção, no máximo 0,1 % do volume que escoa é
  líquido, esse trecho é calculado como gás com traços de líquido
  ([Escoamento multifásico e perfis de pressão](#escoamento-multifasico-e-perfis-de-pressao)),
  sem verificar se o gás carrega o líquido, e a pressão de descarga cai em direção à de
  uma coluna de gás: em um poço de 1.500 m com 1,5 MPa na sucção e 1 MPa na cabeça do
  poço, de 11,9 MPa com um enchimento de 0,0014 para 1,14 MPa com 0,0013. Uma bomba que
  enche é calculada pela mesma regra onde o seu fluido tem ele mesmo tanto gás, uma
  razão gás-líquido de cerca de mil vezes a pressão na cabeça do poço em atmosferas: em
  um poço de 1.500 m com 2 MPa na sucção e 0,3 MPa na cabeça do poço, cuja bomba admite
  todo o gás do seu fluido, a pressão de descarga é de 8,1 MPa com uma razão gás-óleo
  de 2.800 m³/m³, de 4,5 MPa com 3.000 e de 0,35 MPa com 3.500. Para uma e para a
  outra, um `SimulationWarning` dá o comprimento calculado assim. O
  enchimento é um dado de entrada, como a pressão de sucção, e é o do que a bomba admite:
  não o curso útil sobre o curso total de uma carta de fundo
  (o `fillage` que `read_pump_card` dá). A densidade relativa do gás do enchimento não é
  um dado de entrada: é a do gás livre do fluido na sucção. Onde nenhum está livre ali,
  é a do primeiro gás que fica livre em uma pressão menor, de modo que uma simulação é a
  mesma dos dois lados da pressão do primeiro gás livre: o gás mais leve do modelo de
  fluido, ou todo o gás do fluido onde a densidade relativa do gás dissolvido de Katz
  não fica acima da de todo o gás (um óleo pesado, um gás pesado, muito gás em solução).
  Um fluido sem gás, de RGO 0 ou só água, tem na camisa gás da sua `gas_sg`, que é então
  a densidade relativa do gás do anular. Um fluido com gás, por pouco que seja, tem o gás
  que ele libera primeiro: uma simulação com RGO 0 e outra com um traço de gás podem
  assim diferir, tanto quanto diferem os fatores z dos dois gases nas pressões da bomba.
  Não são modelados: um nível
  de líquido na camisa e o impacto do pistão sobre ele, uma bomba com a sucção obstruída
  e um nível de fluido que cai de um ciclo para o outro. Um
  pistão que alcança a válvula de pé no ciclo periódico é indicado (`"pump_tagging"`,
  batida da bomba), com o espaçamento entre as válvulas que falta à bomba; o impacto em
  si não é modelado.
- **Bombas que batem.** Um pistão que alcança a válvula de pé é tratado como se
  passasse por ela, e a simulação é a da mesma bomba com a válvula de pé mais baixa na
  distância ultrapassada
  ([O pistão na válvula de pé](theory/rod-pump.md#o-pistao-na-valvula-de-pe)). Assim,
  a simulação de uma bomba que bate não depende de quanto espaçamento lhe falta. De
  4.000 poços aleatórios, 455 batem. Com a válvula de pé mais baixa em metade da
  distância que o pistão a ultrapassa, e sessenta ciclos de cada uma, as cargas de 448
  das 453 que continuam batendo diferem das cargas da bomba com o espaçamento que ela
  tem em menos de 10⁻⁴ da sua faixa, e as da mais distante em 3,9 % (na versão 1.1:
  363 das 453, e 31 %). Das cinco, duas têm uma válvula de passeio que fecha uma
  segunda vez abaixo da válvula de pé: ela fecha sobre uma câmara vazia, onde a bomba
  com a válvula mais baixa tem fluido sob o pistão (22 das 455 têm um fechamento
  assim). Os ciclos das outras três ainda mudam depois de sessenta. Em 106 das 455 a
  válvula de passeio fecha uma segunda vez acima da válvula de pé, na descida. Para
  distinguir isso de um pistão que inverte o movimento ali, o simulador avança uma
  cópia do modelo a partir do fechamento, uma vez em cada descida, o que custa passos
  de tempo: nenhum para uma bomba que nunca passa da sua válvula de pé, 6 % a mais na
  mediana das 199 simulações padrão em que uma cópia é avançada, 37 % no máximo (uma
  válvula que fecha no topo do curso) e 0,5 % dos passos de tempo das 4.000 simulações
  juntas. A bomba com a válvula de pé mais baixa na distância inteira, que passa rente
  à sua válvula, nem sempre está no ciclo da simulação que bate: com gás livre esse
  pode ser outro ciclo (ver *Ciclo periódico*). Simulada ela mesma, fica a menos de
  10⁻⁴ da faixa das cargas da simulação que bate em 379 das 455 (na versão 1.1: 302),
  entre elas todas as 40 sem gás, e a mais de 1 % em 50, em 46 das quais tem
  espaçamento de sobra, até 28 cm.
- **Malha das hastes.** A coluna de hastes é dividida em células iguais, dimensionadas
  pelo passo de tempo, e uma mudança de diâmetro das hastes pode cair dentro de uma
  célula: uma seção de hastes de qualquer comprimento é resolvida. O passo de tempo
  padrão é de no máximo 5 ms (`default_points_per_cycle`). Com ele, até 10 ciclos/min e
  com uma coluna de hastes de 750 m ou mais, nove poços em dez têm a carga máxima na
  haste polida a até 0,3 % do seu valor com oito vezes os pontos, a carga mínima a até
  0,4 % da faixa das cargas, e o curso do pistão a até um centésimo de por cento (no
  máximo 1,0 %, 0,7 % e 0,09 % em 881 poços aleatórios). Os poços mais rápidos têm menos
  pontos por ciclo, e as colunas mais curtas, menos células: neles as cargas de nove
  poços em dez ficam a até 0,7 %, e os erros chegam a 2,5 % da carga máxima e, na
  mínima, a 1,7 % da faixa das cargas, o que pode ser vários por cento de uma carga
  mínima pequena ([Exatidão](theory/rod-pump.md#exatidao)). Para conferir um resultado,
  dobre os pontos por ciclo: isso reduz o erro à metade. O esquema tem precisão de
  segunda ordem onde a solução é suave; nos cantos vivos que as válvulas introduzem nas
  cargas, o erro cai na proporção do passo de tempo. Uma válvula abre ou fecha dentro de
  um passo de tempo, e o amortecimento entre as hastes e o fluido, que difere entre os
  dois estados da válvula de passeio, é o de cada estado pelo tempo que ele dura: um
  resultado muda sem salto quando um dado de entrada desloca um evento de válvula para
  outro passo de tempo.
- **Ciclo periódico.** Uma simulação parte da coluna de hastes em repouso e, salvo
  quando `cycles` é informado, prossegue até o ciclo se repetir: até que ele difira do
  anterior em menos de 0,1 % (as cargas na superfície em relação à diferença entre a
  máxima e a mínima; o curso efetivo do pistão e o menor espaçamento entre as válvulas
  em relação ao curso da haste polida) e que os ciclos seguintes somem menos de 0,1 % a
  mais, caso as diferenças continuem a diminuir tão lentamente quanto no mais lento dos
  últimos cinco ciclos. Quase metade das simulações chega ao seu ciclo pelos dois lados,
  alternadamente, devagar em algumas bombas que batem, e umas poucas ficam entre dois
  ciclos para sempre: a válvula de passeio abre por um instante em um ciclo sim e outro
  não, enquanto o pistão está praticamente retido, e o amortecimento entre hastes e
  fluido acompanha a válvula. As diferenças de uma simulação assim, de um ciclo para o
  seguinte, diminuem devagar ou não diminuem, e por isso uma simulação em que se vê a
  alternância, em que cada um dos ciclos que a regra examina está mais perto do ciclo de
  dois ciclos antes do que do ciclo anterior, também é julgada pelas suas diferenças a
  cada dois ciclos: para quando essas atendem às duas condições e o seu último ciclo
  difere do anterior em menos de 0,1 %, e o seu resultado fica então a menos de 0,1 %
  dos dois ciclos. Metade dos poços testados leva 6 ciclos ou menos, e nove em
  cada dez, 12 ou menos. Uma bomba com muito gás livre leva dezenas de ciclos perto do
  bloqueio de gás, ou do espaçamento (`dead_space`) em que o pistão passa a alcançar a
  válvula de pé, e uma simulação que não é periódica depois de 100 ciclos termina com um
  `ConvergenceWarning` (5 de 4.000 poços aleatórios, quatro deles com batida da bomba ou
  bloqueio de gás; duas das cinco ficam entre dois ciclos que diferem em mais de 0,1 %).
  A regra só conhece os ciclos já simulados, e junto do
  espaçamento em que o pistão passa a alcançar a válvula de pé isso nem sempre basta. Em
  algumas bombas com muito gás livre (12 de 257 poços aleatórios com razão gás-óleo de
  50 m³/m³ ou mais) o ciclo com batida é outro ciclo, e não a continuação do ciclo sem
  batida. Logo abaixo desse espaçamento, a simulação primeiro se aproxima do ciclo de
  uma bomba que não bate, muda de uma a quatro partes em dez mil em cada um dos 50 a
  300 ciclos seguintes e então passa ao ciclo com batida. Uma simulação padrão pode
  parar no caminho, com o status `"ok"` e sem aviso. No poço em que isso foi estudado
  (1.473 m, coluna de produção não ancorada, pistão de 2¼ in, 0,26 MPa na sucção) isso
  acontece para espaçamentos até 0,05 % abaixo do limite, uma faixa de 0,04 mm: a
  simulação para no ciclo 8 com pico de carga na haste polida de 57,9 kN, enquanto o
  ciclo periódico tem 61,9 kN e um pistão que passa 14 mm da válvula de pé. A partir de
  0,07 % abaixo do limite, a simulação padrão chega ao ciclo periódico. Nenhuma regra
  que leia os últimos ciclos fecha essa faixa: quanto mais perto do limite está o
  espaçamento, mais tempo a simulação fica junto do primeiro ciclo, sem limite. Regras
  mais rigorosas foram medidas; curaram parte dos casos com 2 a 26 % mais ciclos em
  poços aleatórios, e a regra foi mantida. Fora da faixa ela vale: em 4.740 simulações
  de 395 poços como esses, com espaçamentos de 0,02 % a 20 % acima daquele em que 60
  ciclos passam a bater, nenhuma das que pararam sem aviso ficou a mais de cinco vezes a
  tolerância do seu ciclo depois de 500 ciclos. Para uma bomba tão perto da batida,
  informe `cycles`.
- **Pressão de descarga.** Quando não é informada, a pressão de descarga da bomba vem de
  um perfil de pressão no anular entre a coluna de produção e as hastes, com um trecho
  para cada seção da coluna de hastes. As velocidades são as da área do anular, e a
  correlação é avaliada com o diâmetro hidráulico dele (diâmetro interno da coluna menos
  o diâmetro das hastes) no lugar do diâmetro do tubo. Luvas, guias de hastes e o
  movimento das hastes ficam de fora. No escoamento laminar de uma só fase, o fator de
  atrito é o de um anular concêntrico, até 1,5 vez o de um tubo com o diâmetro
  hidráulico; as hastes são consideradas centralizadas, e onde elas encostam na coluna o
  atrito é menor do que esse (veja `PipeSection.inner_string_eccentricity` para um
  perfil de pressão próprio). Para um óleo muito viscoso, em que o atrito é grande parte
  da pressão e as luvas e o movimento das hastes pesam, informe uma `discharge_pressure`
  medida ou calculada à parte. A parede da coluna tem a rugosidade do aço comercial,
  0,0457 mm, como todo tubo do rodlift (`COMMERCIAL_STEEL_ROUGHNESS`); para outra parede,
  informe `roughness` a `discharge_pressure`, ou `SimulationOptions.tubing_roughness` a
  `simulate`.

## Desempenho do influxo e análise nodal

- **Relações empíricas de influxo** (`rodlift.inflow`): índice de produtividade
  constante, Vogel com a eficiência de fluxo de Standing, Fetkovich, a curva composta de
  Brown e as curvas trifásicas de Wiggins. Elas descrevem o estágio atual de depleção de
  um poço vertical em regime dominado pelas fronteiras; o regime transiente, o
  desempenho futuro, os poços horizontais e os poços de gás não são cobertos. As curvas
  de Standing para uma eficiência de fluxo `FE` acima de 1 terminam em uma pressão de
  fluxo no fundo do poço de `1 − 1/FE` da pressão do reservatório, um terço dela para
  uma eficiência de fluxo de 1,5: abaixo disso a vazão é mantida no seu máximo, e um
  ajuste a um teste de produção feito nessa zona avisa disso com um
  `CorrelationRangeWarning`. Na análise nodal, uma curva assim pode ficar acima da curva
  de pressão requerida até a sua vazão máxima: o poço produz então essa vazão, e o ponto
  de operação diz isso com `inflow_above_outflow`. A extensão de Harrison das curvas
  para essas pressões é um trabalho não publicado, que segundo Lekia & Evans (1990)
  subestima as vazões; ela não está implementada.
- **Análise nodal** (`rodlift.nodal`): encontra um único ponto de operação. Em um poço
  surgente, na extremidade inferior da coluna de produção (sem chokes, linha de
  surgência ou separador); em um poço com bombeio mecânico, na sucção da bomba, com a
  bomba nos canhoneados ou com uma diferença de pressão fixa entre eles. Um poço em
  pump-off tem o status `"pumped_off"`, com a vazão que o reservatório fornece na menor
  pressão de sucção permitida e a simulação da bomba com o enchimento em que ela entrega
  essa vazão. O gás que enche o resto da bomba é tomado nessa pressão em qualquer
  quantidade: não há balanço de gás do anular, de modo que a coluna de produção pode
  ter mais gás do que o poço produz, e fica mais leve por isso. Isso importa pouco na
  pressão de sucção de um nível que está na bomba e muito em uma menor pressão de
  vários megapascals: com 6 MPa para o poço da [linha de comando](cli.md), a bomba enche
  até 62 % e a sua pressão de descarga é de 9,7 MPa, contra 11,6 MPa quando ela enche.
  O ponto não tem enchimento em quatro casos, e um aviso diz qual:
    - a bomba só entregaria a vazão fornecida com o poço surgindo através dela;
    - a vazão entregue salta por cima da fornecida quando o enchimento cai;
    - o simulador não tem uma simulação da bomba nos enchimentos logo abaixo daqueles em
      que ela entrega mais do que a vazão fornecida, como com uma correlação da coluna
      de produção que não tem valor para tanto gás. Um enchimento que o simulador recusa
      não encerra a busca, que continua acima dele. O que o simulador avisou ali está
      nos `diagnostics` do ponto, e onde a busca termina junto a um enchimento assim é
      também um aviso do ponto, como a linha de comando e as ferramentas o dão;
    - o reservatório não fornece quase nada ali, dentro da tolerância, e a busca termina
      em um enchimento em que a bomba não entrega nada: nenhum fluido passa pelas suas
      válvulas, ou ela não admite mais do que o líquido que escorrega pelo seu pistão. A
      bomba não entrega nada em nenhum enchimento assim, e nenhum deles é o do poço.

    Um reservatório que fornece muito pouco pode cair no primeiro caso com uma coluna de
    produção calculada como gás com traços de líquido, como dito acima para a bomba. Em
    um poço de 1.300 m com 98 % de água, 4 MPa na menor pressão de sucção e 1 MPa na
    cabeça do poço, cuja bomba entrega 40 m³/d quando enche, a bomba enche até 0,40 %
    para um reservatório que fornece 0,12 m³/d, com 9,0 MPa acima dela; para um que
    fornece 0,10 m³/d o ponto não tem enchimento, a coluna de produção sendo calculada
    como gás em todo o seu comprimento, com uma pressão de descarga de 1,1 MPa.
    Mais de um enchimento pode equilibrar um reservatório, e um deles é devolvido: a
    vazão entregue não cai com o enchimento em toda parte. Em 8 de 400 poços aleatórios
    ela sobe em algum trecho quando o enchimento cai, entre dois enchimentos vizinhos de
    doze. Em um deles, uma bomba perto do bloqueio por gás em uma coluna longa, ela
    chegou a 8 vezes a da bomba que enche com um enchimento de 0,35, em que o pistão
    percorre 1,04 m em vez de 0,70 m e chega a 0,03 m da válvula de pé em vez de 0,11 m;
    com um enchimento de 0,3 essa bomba bate, e com o espaçamento entre as válvulas que
    lhe falta ela entregaria 14 vezes o que a bomba que enche entrega. Um resultado só é
    `"ok"` onde os dois lados de fato coincidem; curvas que não se encontram, uma curva
    de pressão requerida que não pode ser calculada até o cruzamento e um poço que
    surgiria através da bomba são sinalizados pelo seu próprio `status`, sem simulação
    adicional. Para uma bomba que bate onde equilibraria o reservatório, o ponto
    devolvido é o da mesma bomba com o espaçamento entre as válvulas que lhe falta, com
    o status `"pump_tagging"` e esse espaçamento
    ([Resultados sem êxito](#resultados-sem-exito)).

## Comportamento numérico

- Os resultados são calculados em precisão dupla e conferidos com uma implementação de
  referência mantida à parte, em precisão simples; a concordância é de algumas partes em
  10⁵.
- Os métodos iterativos sinalizam a falta de convergência com `ConvergenceWarning`; os
  perfis de pressão e as simulações de bombeio que param antes do fim sinalizam isso com
  um aviso e um campo `status`.
- O que o modelo de fluido informa sobre um estado de um perfil de pressão (uma
  temperatura fora dos dados de uma correlação, por exemplo) ele informa sobre a maioria
  deles: `pressure_traverse` emite cada um desses avisos uma só vez, na linha que o
  chamou. Um aviso que tem o número lido em cada estado traz a faixa dos números.
- Todo aviso do rodlift é emitido na linha do seu código que chamou a biblioteca, de
  modo que o filtro padrão do Python o mostra uma vez para cada uma dessas linhas. A
  biblioteca não altera os filtros de avisos, que pertencem ao processo inteiro:
  cálculos em várias threads mantêm seus avisos separados.
- Uma busca que executa um cálculo muitas vezes (`operating_point`,
  `rod_pump_operating_point`) guarda o que os seus pontos informaram em `diagnostics` do
  resultado, cada categoria e mensagem distintas uma só vez, e um número lido em muitos
  pontos como a faixa deles. `rod_pump_operating_point` também emite como avisos o que
  diz respeito ao ponto que retorna. `operating_point` não emite nada disso: leia os
  seus `diagnostics` também para um ponto com o status `"ok"`. Uma vazão máxima do
  influxo muito acima da que o tubo carrega, como uma em m³/d, é uma só entrada, sobre o
  influxo.
- Entradas que parecem estar na unidade errada (por exemplo, °C em vez de K) emitem um
  `UnitsWarning`; entradas não físicas levantam `InvalidInputError`, uma subclasse de
  `ValueError`. Um perfil de pressão também relata uma vazão de líquido que sozinha
  escoaria a 100 m/s ou mais na seção mais larga do tubo, como uma em m³/d, e nada diz
  das unidades dos estados que experimenta no caminho. Simulações de bombeio mecânico
  que pedem atenção emitem `SimulationWarning`, e também o diagnóstico de uma carta de
  superfície que não é um ciclo inteiro ou não está na ordem do tempo, e a leitura de
  uma carta de fundo que pede atenção (`read_pump_card`: uma carta sem área, uma carga
  de fluido que não deixa pressão de sucção, uma válvula que abre onde a linha de carga
  inferior é lida, cargas muito além de uma linha de carga que ficaram fora da leitura
  das linhas, uma carga que volta depois do ponto lido como a abertura da válvula,
  uma carta que a lei dos gases não dá, um gás cujo fator de compressibilidade não é
  encontrado, um curso que sai maior na camisa do que o percurso do pistão). As funções
  de uma correlação em `rodlift.pvt` verificam o que recebem. Uma pressão fora de 5 kPa a
  1 GPa ou uma temperatura fora de 200 a 700 K é relatada, como pelo modelo de fluido.
  Uma pressão, uma temperatura, uma densidade do óleo ou do gás, um fator de
  compressibilidade ou uma viscosidade que não seja positiva é recusada, e também uma
  razão de solubilidade negativa, um valor infinito, arrays cujas dimensões não combinam
  e um `separator` que não é um `Separator`. NaN, um valor que não se conhece, é aceito e
  dá NaN. Quando o modelo de
  fluido, um perfil de pressão ou um cálculo de bombeio as avalia, o estado é verificado
  uma vez, pelo cálculo.
- No bombeio mecânico um valor que não se conhece não tem lugar. O estado na admissão
  da bomba (`free_gas_fraction`, `surface_liquid_rate`, `pump_fluid`,
  `pump_intake_pressure`, `discharge_pressure`), um ângulo da manivela (de
  `gearbox_torque`, `permissible_load`, `max_moment_from_cbe` e dos movimentos
  `PumpingUnit` e `SurfaceMotion`) e os demais números das funções de torque levantam
  `InvalidInputError` quando são NaN ou infinitos.
- **Um número é um número.** Onde uma função recebe números, ela recebe um `int`, um
  `float`, um inteiro ou um float do NumPy, ou um array ou uma lista deles. Texto (mesmo
  `"8e6"`), `None`, um booleano, um número complexo e um masked array levantam
  `InvalidInputError`, cuja mensagem nomeia o argumento. Um valor ausente é NaN: passe
  um masked array como `values.filled(np.nan)`. Uma contagem (`segments`,
  `max_iterations`, `points_per_cycle`, `cycles`) é um inteiro, e `20.0` é recusado.
- **Um número onde se espera um.** Um argumento ou um campo do tipo `float` (`api`,
  `wellhead_pressure`, `structural_unbalance`) recebe um número, ou um array sem
  dimensão que guarde um, como `np.array(100.0)`. Uma lista ou um array com dimensão
  levanta `InvalidInputError` ali, mesmo de um elemento. O número é lido como um `float`
  do Python, e as classes de entrada o guardam assim, de modo que um `np.float32` é
  calculado em precisão dupla. Onde vários números são guardados, como nas colunas de
  uma `PVTTable`, eles são guardados como uma tupla de floats.

## Trabalhando com os resultados

- **Um resultado é impresso em poucas linhas.** `repr` mostra os números por inteiro, um
  array pelo seu comprimento e pela sua faixa, e uma tupla longa pelo seu comprimento.
- **Os arrays de um resultado são somente leitura**, assim como o próprio resultado é
  imutável: uma atribuição a um deles levanta `ValueError`. Faça uma cópia para alterá-lo:
  `pressure = result.pressure.copy()`.
- **`to_dict()`** devolve todos os campos como dados simples, prontos para `json.dumps`:
  listas para arrays, nomes para regimes de escoamento, um dicionário para um resultado
  dentro do resultado, e `None` para um número que é NaN ou infinito, pois o JSON não
  tem nenhum dos dois. Um objeto de entrada dentro do resultado é escrito como o seu
  próprio `to_dict()` o escreve, de modo que o seu `from_dict` o lê de novo, e campo a
  campo se ele não tem descrição como dados.
- **Um perfil de pressão como duas tabelas.** Um `TraverseResult` tem valores nos nós e
  valores nos segmentos entre eles, um a menos. `result.nodes()` e `result.segments()`
  devolvem cada conjunto como colunas de um só comprimento, com as distâncias das duas
  extremidades de cada segmento; `pandas.DataFrame(result.nodes())` é uma tabela. O
  rodlift não depende do pandas.
- **Um resultado de bombeio sabe o que foi simulado**: o ângulo da manivela e o tempo de
  cada ponto das suas cartas, a velocidade de bombeio, o curso, o movimento e a coluna de
  hastes. `torque_analysis`, `check_pumping_unit` e `rod_string_loading` os leem do
  resultado, e recusam uma unidade de bombeio, uma velocidade ou uma coluna de hastes
  que não seja a do resultado. `check_pumping_unit` recusa também uma designação cuja
  letra de geometria (ou uma `geometry`) não seja a da unidade com que a carta foi
  simulada: `A` para a carta de uma unidade Classe I. A carta de um movimento medido
  não traz unidade, e aceita qualquer letra.
- **Tipos que acompanham os valores.** O pacote é tipado, e um script que o usa passa em
  `mypy --strict`: uma função que recebe um número ou um array devolve um `float` para
  números e um array para um array, tanto para o verificador de tipos quanto na
  execução, e `fluid.properties(p, t)` é um `FluidProperties[float]` ou um
  `FluidProperties[FloatArray]`, assim como `pseudo_critical_properties` e
  `gearbox_torque` devolvem um `PseudoCritical` e um `TorqueComponents` de floats ou de
  arrays. Um verificador de tipos toma por array um valor que ele não sabe ser um
  número: anote como `float` o que é um. Uma classe sua que sobrescreve
  `BlackOil.properties` precisa das mesmas duas sobrecargas, ou de um
  `# type: ignore[override]`. O protocolo `InflowPerformance` é a exceção: ele tem uma
  só assinatura, para que uma curva sua precise de uma só, e uma função que recebe
  qualquer curva obtém um `FloatOrArray` de seus `rate` e `pressure`. `FloatArray` e
  `FloatOrArray` estão em `rodlift.typing`, para as anotações do seu próprio código.
- **Um poço como um só objeto.** `simulate` e `rod_pump_operating_point` recebem as
  hastes, a coluna de produção, a bomba, o movimento e o fluido um a um, ou um
  `RodPumpSystem` que contém os cinco. As escolhas numéricas (pontos por ciclo, número
  de ciclos, fator de amortecimento, correlação e rugosidade do perfil de pressão na
  coluna de produção) vão em um `SimulationOptions`.
- **A fração de água é dita uma só vez.** `rod_pump_operating_point` recusa uma curva de
  afluxo que tem a sua própria fração de água (`CompositeIPR`) quando ela não é a do
  fluido. `pressure_traverse` recebe uma vazão de líquido, com a fração de água do
  fluido, ou `rates` de óleo e de água, cuja fração de água é então a da corrente.

## Um poço como dados

Todo objeto de entrada se lê e se escreve como dados simples, com `from_dict` e
`to_dict`, e `rodlift.case` lê um poço inteiro de um arquivo TOML ou JSON.
[Um poço como dados](case.md) é o guia. O que o formato aceita, e o que ele deixa de
fora:

- **Entradas, e não o que se pede a um cálculo.** Um caso tem um fluido, um poço, uma
  curva de influxo, um bombeio mecânico e as opções numéricas da sua simulação. Os
  argumentos de uma função que não são campos de uma classe não estão nele: a
  viscosidade do amortecimento entre hastes e fluido, a folga e o comprimento do pistão,
  a pressão abaixo da bomba. Uma carta medida e um contrabalanceio são lidos e escritos
  sozinhos, e não são partes de um caso.
- **As classes do rodlift.** Um objeto de uma classe sua (um movimento da haste polida,
  uma curva de influxo, uma subclasse de uma classe de entrada) e uma correlação que é
  dada como uma função não têm descrição como dados: `to_dict()` levanta `TypeError`.
  Uma correlação que você registrou é escrita pelo seu nome, e o programa que lê o nome
  precisa registrá-la antes de calcular.
- **Números finitos.** O JSON não tem NaN nem infinito. O `to_dict()` de uma entrada
  levanta `ValueError` para um deles, onde o de um resultado escreve `None`, e o leitor
  recusa um deles em todo campo. Isso inclui os campos de um `SimulationOptions`, que o
  código em Python verifica quando uma simulação os usa, e não quando o objeto é
  construído.
- **Uma contagem pode ser escrita como `6.0`.** O JSON não distingue `6.0` de `6`; por
  isso o leitor aceita os dois em um campo que é um número inteiro. No código em Python
  `6.0` é recusado ali.
- **Um número inteiro é um que cabe em 64 bits.** O código em Python pode
  construir um `SimulationOptions` com um maior, que a simulação recusa. O leitor o
  recusa, e `to_dict()` levanta `ValueError` para um objeto que tem um.
- **Uma lista fechada de unidades**, a de `rodlift.units`, e nenhuma expressão:
  `"2.441 in"` é lido e `"2.441 inches"` é recusado.
- **TOML e JSON são lidos, e JSON é escrito.** Um caso é escrito com `to_dict()` e
  `json.dumps`; não há um escritor de TOML.
- **O esquema diz a forma dos dados.** O que as classes verificam dos valores, e de um
  campo em relação a outro, não está nele: um caso válido pelo esquema pode ser recusado
  quando é lido. Um caso que é lido é válido pelo esquema.
- **O formato tem uma versão**, 1, que um caso declara. Um campo, uma unidade, uma
  classe ou um método de classe que uma versão posterior do rodlift acrescenta não a
  muda.

## O programa de linha de comando

`pip install rodlift` instala o programa `rodlift`, que dá cálculos como comandos para um
poço escrito como um arquivo de caso. [O rodlift pela linha de comando](cli.md) é o guia,
e a [referência do programa](api/cli.md) lista os comandos. O que o programa faz, e o
que ele deixa de fora:

- **O fluido, o escoamento e o bombeio mecânico de um poço.** O fluido de um caso em um
  estado, o perfil de pressão, as temperaturas ao longo do tubo, o influxo e o ponto de
  operação de um poço surgente, o ponto de operação, a simulação, as verificações de
  projeto e o diagnóstico de um bombeio mecânico, o movimento da sua unidade de bombeio,
  os métodos que são escolhidos por um nome com as suas fontes, a conversão de uma
  grandeza, e a verificação e o esquema de um arquivo de caso.
- **Um poço, um estado, uma vazão e um método por execução.** `rodlift fluid` recebe uma
  pressão e uma temperatura, `rodlift traverse` uma vazão de líquido e uma correlação, e
  `rodlift convert` um número. Uma faixa deles, um segundo método ou um segundo poço é um
  laço em um shell, ou um array ou um laço em Python. Nenhum comando lê vários poços em
  uma execução. A bomba, as hastes e a velocidade de um bombeio mecânico são campos do
  seu caso, e por isso um estudo de projetos é um caso para cada projeto.
- **As opções de um comando são os argumentos da sua ferramenta.** Um comando recebe o
  caso e a escolha dos métodos, como a ferramenta do mesmo cálculo. O que essa
  ferramenta deixa para as funções da biblioteca, o comando deixa também (*Nem toda
  opção de uma função*, [abaixo](#o-servidor-para-assistentes-de-ia)). Alguns argumentos
  de uma ferramenta são dados de outro modo: o contrabalanceio de `rodlift checks` por
  duas opções de contrapesos na manivela ou por quatro de um cilindro a ar, onde a
  ferramenta recebe um objeto, e as capacidades nominais de uma unidade só pela sua
  designação; as hastes de `rodlift diagnose` e a unidade de bombeio de `rodlift unit`
  são as do caso, e a carta medida é um arquivo CSV.
- **Um perfil, uma curva, as cartas e um ciclo quando pedidos, no resultado ou em um
  arquivo CSV.** Um perfil de pressão dá como perfil nós da sua marcha, escolhidos por
  igual pela sua ordem, e não um ponto em cada profundidade que se pede. As duas curvas
  de um ponto de operação estão nas 40 vazões que a sua busca percorre. As cartas de um
  bombeio mecânico e o seu torque no redutor têm pontos do ciclo, escolhidos por igual
  pela sua ordem também, e o ciclo de uma unidade está em ângulos da manivela espalhados
  por igual em uma volta. Uma opção recebe de 2 a 10.000 pontos, onde uma ferramenta
  recebe 100 no máximo. Quando nenhum número é dado, um arquivo tem todos os nós da
  marcha ou todos os pontos do ciclo; o ciclo de uma unidade não tem pontos próprios, e
  o seu arquivo precisa do número. Um resultado sem a sua parte, como o de uma bomba cujo
  fluido está fora da faixa de uma correlação, não escreve arquivo, e um arquivo com esse
  nome fica como estava. Um arquivo CSV tem vírgulas entre os seus campos e um ponto como
  separador decimal, em qualquer computador: a um programa de planilhas que espera outra
  forma é preciso dizê-lo quando ele abre o arquivo. O arquivo é escrito depois do
  cálculo, e por isso um nome que não pode ser escrito só é recusado então.
- **Uma carta medida em uma só forma.** `rodlift diagnose` lê um ciclo em pontos
  igualmente espaçados no tempo, de 8 a 25.000 deles, onde uma ferramenta recebe 2.000:
  um arquivo CSV cuja primeira linha nomeia as colunas `position` e `load`, cada uma com
  a sua unidade, ou as colunas `surface_position` e `surface_load` das cartas que
  `rodlift simulate` escreve. O programa não lê os arquivos de um dinamômetro em outras
  formas, e não recorta um ciclo de um registro mais longo.
- **Uma unidade com toda grandeza da linha de comando.** Um número sozinho é recusado
  ali, onde um arquivo de caso o toma como SI. As unidades são a lista fechada de
  `rodlift.units`.
- **Unidades SI ou de campo para um resultado**, e a unidade que é indicada para um tipo
  de grandeza. Uma unidade não pode ser indicada para um só campo.
- **As faixas de um método só são listadas para o gradiente de pressão.** As suas
  correlações declaram para que foram desenvolvidas (`correlation_limits`). Os métodos
  dos outros tipos são listados com as suas fontes, e as suas faixas estão nesta página
  e nos seus avisos.
- **As palavras de uma tabela e do `--help` podem mudar em qualquer versão.** Elas são
  para uma pessoa. Um programa lê o JSON, cujas chaves são guardadas com os comandos, os
  seus argumentos e os códigos de saída ([Estabilidade da API](#estabilidade-da-api)).
- **Inglês.** O programa escreve as suas tabelas, a sua ajuda e os seus erros em inglês,
  como a biblioteca escreve as suas mensagens.

## O servidor para assistentes de IA

`pip install "rodlift[mcp]"`, ou `pip install rodlift-mcp`, instala o comando
`rodlift-mcp`, um servidor do Model Context Protocol que dá cálculos a um assistente de
IA como ferramentas. `rodlift mcp`, do programa de linha de comando, inicia o mesmo
servidor, e cada versão publicada o tem como um bundle para o Claude Desktop.
[O rodlift por um assistente de IA](mcp.md) é o guia, e a
[referência das ferramentas](api/mcp.md) as lista. O que o servidor faz, e o que ele
deixa de fora:

- **O fluido, o escoamento e o bombeio mecânico, e não todos os cálculos.** As
  propriedades de um fluido em um estado, o perfil de pressão, as temperaturas ao longo
  de um tubo, o influxo, o ponto de operação de um poço surgente, e os métodos que são
  escolhidos por um nome com as suas fontes. Do bombeio mecânico: o seu ponto de
  operação, a simulação com uma pressão de sucção conhecida, as verificações das hastes
  e da unidade, a carta de fundo de uma carta medida, e o movimento de uma unidade de
  bombeio. A pressão de sucção a partir de um nível de fluido (`pump_intake_pressure`),
  o gás livre na sucção, o escorregamento no pistão sozinho, o amortecimento que uma
  carta dá (`estimate_damping`), a leitura de uma carta de fundo (`read_pump_card`) e as
  cargas que um redutor permite (`permissible_load`) não têm ferramenta: são chamados
  em Python.
- **Um estado, um poço e uma vazão por chamada.** `fluid_properties` recebe uma pressão
  e uma temperatura, `pressure_traverse` uma vazão de líquido, e `rod_pump_simulate` uma
  pressão de sucção. Uma faixa delas são outras tantas chamadas, ou um array ou um laço
  em Python.
- **Nem toda opção de uma função.** As ferramentas de escoamento recebem o fluido, o
  poço, o influxo, e a escolha dos métodos. As vazões das três fases no lugar de uma
  vazão de líquido, um perfil de temperatura medido, as subidas de uma linha em terreno
  acidentado (`flanigan_rise`), o padrão de escoamento mecanicista de cada segmento, os
  segmentos de uma marcha, as suas tolerâncias e o seu limite de iterações, e os pontos e
  a tolerância da busca de um ponto de operação são argumentos só das funções da
  biblioteca. Também o são, para o bombeio mecânico, a inércia da viga no torque no
  redutor (`beam_inertia`), o critério do contrabalanceio ótimo, que é o dos picos
  iguais, uma resistência à tração e um fator de redução para cada seção da coluna de
  hastes, os harmônicos da posição, os termos de Fourier e a reamostragem de um
  diagnóstico, e a tolerância da busca do ponto de operação de uma bomba. O movimento de
  uma unidade de bombeio tem a sua posição, a sua velocidade e o seu fator de torque, e
  não a sua aceleração (`PumpingUnit.acceleration`). Um método é um dos que `methods`
  lista: uma função sua no lugar de uma correlação, e uma correlação que um programa
  registrou, não são aceitas.
- **As verificações de um projeto são de um ciclo simulado.** `rod_pump_design_checks`
  simula a bomba com a pressão de sucção que recebe, e verifica esse ciclo. O torque
  precisa de uma unidade de bombeio como movimento da haste polida, e para uma unidade
  balanceada a ar do seu contrabalanceio. As hastes de uma carta medida não são
  verificadas: `rod_pump_diagnose` dá a carta de fundo, e `rod_string_loading` de um
  diagnóstico é chamada em Python.
- **Um perfil e uma curva quando pedidos, em 100 pontos no máximo.** O perfil de um
  perfil de pressão tem nós da sua marcha, escolhidos por igual pela sua ordem, e não um
  ponto em cada profundidade que se pede. As duas curvas de um ponto de operação estão
  nas 40 vazões que a sua busca percorre. As cartas de uma simulação, a carta de fundo
  de um diagnóstico e o torque de um ciclo são pontos do ciclo, escolhidos por igual
  pela sua ordem: as cargas e os cursos da resposta são os do ciclo inteiro.
- **Um tubo de 50 trechos no máximo**, e uma coluna de hastes de outras tantas seções.
  Um levantamento com mais estações é reunido em menos trechos, ou o cálculo é feito em
  Python.
- **Uma carta medida de 2.000 pontos no máximo**, e de 8 no mínimo. Uma carta com mais é
  dada com menos pontos, igualmente espaçados no tempo ao longo do ciclo, ou
  diagnosticada em Python.
- **Uma simulação de 100 ciclos no máximo.** As opções de uma simulação não pedem mais.
  Sem elas uma simulação roda até que o seu ciclo se repita: por 100 ciclos no máximo, ou
  pelos 15 s do poço que simula no mínimo, que são mais ciclos a partir de 400
  ciclos/min. Nessa velocidade uma chamada é recusada, a menos que as suas opções deem os
  ciclos.
- **Uma coluna de hastes que uma onda de tensão percorre dentro de um ciclo.** A
  biblioteca não aceita outra em uma simulação nem em um diagnóstico
  ([Bombeio mecânico](#bombeio-mecanico), *O que uma simulação e um diagnóstico
  aceitam*). Uma ferramenta faz essa recusa, e a de uma velocidade de bombeio a partir de
  400 ciclos/min, antes de calcular, e diz qual é o argumento.
- **Um aviso uma vez.** Alguns avisos da biblioteca dizem um lugar, como o passo de um
  perfil de pressão que não convergiu, ou onde parou um perfil de uma busca, e podem ser
  muitos. Uma resposta tem o primeiro dos avisos que só diferem nos seus números, onde a
  biblioteca dá todos. Os avisos do ponto de operação de um bombeio mecânico são
  os da simulação no ponto que é devolvido: o que as simulações do caminho disseram fica
  de fora, e também os diagnósticos da busca.
- **Nenhum limite para o tempo de uma chamada.** Um ponto de operação são uns sessenta
  perfis de pressão: cerca de um segundo para o poço de *Primeiros passos*. Com números
  longe de qualquer poço um perfil de pressão pode levar o que permite o limite que a
  biblioteca põe ao seu próprio trabalho, que são dezenas de segundos, e um ponto de
  operação pode ser sessenta deles: o mais lento que se encontrou, em um tubo de 39 m de
  diâmetro, levou 73 s em um laptop.
  O ponto de operação de um bombeio mecânico são umas dez simulações do seu ciclo, e 31
  no máximo: menos de um segundo para a bomba de *Primeiros passos*, e dois minutos com a
  malha mais fina e o maior número de ciclos que as opções de uma simulação aceitam, ou
  seis e meio com uma coluna de hastes de 50 seções. A simulação mais pesada que os
  limites de uma chamada deixam, nessa malha com uma coluna de hastes de 50 seções que
  uma onda de tensão percorre em um ciclo, levou dois minutos, e uma busca pode ser 31
  delas. O servidor não interrompe um cálculo. Um servidor cujo assistente fecha a sua
  entrada enquanto uma chamada é calculada termina quando esse cálculo termina; um sinal o
  encerra na hora.
- **Uma unidade com toda grandeza de uma chamada.** Um número sozinho é recusado, e
  também um texto como `"15 MPa"`, onde um arquivo de caso aceita os dois. As unidades
  são a lista fechada de `rodlift.units`.
- **Unidades SI ou de campo para uma resposta**, e a unidade que é indicada para um tipo
  de grandeza. Uma unidade não pode ser indicada para um só campo.
- **Nada é lido, guardado ou buscado.** Uma chamada leva o seu fluido e o seu poço: o
  servidor não abre nenhum arquivo, não se lembra de uma chamada anterior e não usa
  nenhuma rede.
- **Um token no máximo, e nenhum usuário.** Um assistente inicia o servidor como um
  processo na sua própria máquina, ou o chama por HTTP, que `--http` serve. Por HTTP ele
  recusa uma página da web e um nome que não lhe foi dado, e pede um token que é o mesmo
  para todos. Quem chama, com que frequência, e a cifra da conexão são trabalho de um
  gateway na frente dele ([Por HTTP](mcp.md#por-http)).
- **Quatro chamadas por vez**, por qualquer dos dois caminhos, enquanto as outras esperam a
  sua. Um pedido por HTTP tem 1 MiB no máximo.
- **Só ferramentas.** O servidor não tem prompts nem recursos do protocolo.
- **Uma chamada de 10.000 valores no máximo**, contados nos seus argumentos, e uma
  resposta cujo texto um teste mantém abaixo de 25.000 bytes.
- **Ele não escolhe as entradas.** Um modelo as lê de uma conversa, e pode lê-las
  errado. A resposta repete as entradas que foram usadas, para que possam ser
  conferidas.
- **As palavras que um modelo lê podem mudar em qualquer versão**: o título e a
  descrição de uma ferramenta, os dos seus argumentos, e as instruções do servidor. Os
  nomes das ferramentas, os seus argumentos, as chaves de uma resposta e os status são
  guardados ([Estabilidade da API](#estabilidade-da-api)).
- **Inglês.** As descrições, as mensagens e os avisos estão em inglês, como os da
  biblioteca.

## A sua própria correlação e o seu perfil de temperatura

- **Uma correlação de gradiente de pressão sua** é uma função de um `FlowState` que
  devolve um `GradientResult`, em unidades SI. Passe-a como `method=` onde quer que uma
  correlação seja escolhida pelo nome, ou dê a ela um nome com
  `rodlift.flow.register_correlation`, que também recebe as inclinações de tubo para as
  quais ela foi feita e os campos opcionais do estado que ela lê. O pacote a chama apenas
  para estados bifásicos, confere o que o estado contém antes da chamada e o que a
  função devolve depois dela, e integra, avisa e informa com ela como com uma das suas.
  O que ela devolve contém números finitos, um atrito que não é negativo e um holdup de
  0 a 1, como dão as correlações do pacote; qualquer outra coisa é recusada com o nome
  da correlação e do campo. Uma função tem um só nome, que ela traz quando é passada ela
  mesma como `method=`: um segundo nome, ou um nome para uma função do pacote, é
  recusado, e uma função que a envolve (`lambda state: f(state)`) a registra com outros
  limites. O registro pertence ao programa em execução.
- **Um perfil de temperatura seu** é uma função da distância desde a entrada do tubo (m)
  que devolve a temperatura do fluido ali (K):
  `pressure_traverse(..., temperature_profile=f)` no lugar das duas temperaturas. Um
  perfil medido, interpolado, é um deles; um `TemperatureProfile` construído à mão é
  outro. Um `TemperatureProfile` dá a temperatura somente sobre o tubo, de 0 ao seu
  comprimento, em uma distância ou em um array delas; uma distância fora do tubo gera
  `InvalidInputError`.
- **O fluido é um `BlackOil`.** Um modelo de fluido seu não é um ponto de extensão da
  versão 1.0: uma tabela de dados de laboratório entra por `PVTTable`.

## Resultados sem êxito

Um cálculo que foi executado e não teve êxito devolve o seu resultado, com um `status`
que diz por quê. Ele não levanta exceção: uma exceção é para um dado de entrada que não
pode descrever um poço (`InvalidInputError`). Quatro resultados têm um status:
`TraverseResult`, `RodPumpResult`, `NodalResult` e `RodPumpOperatingPoint`. Cada um deles
tem

- `status`, um nome da lista abaixo: `"ok"` para um cálculo que teve êxito;
- `ok`, verdadeiro quando o status é `"ok"`;
- `raise_for_status()`, que levanta `StatusError` quando não é, para o código que prefere
  uma exceção: `pressure_traverse(...).raise_for_status()`.

Um resultado feito à mão ou com `dataclasses.replace` só aceita um status do seu tipo:
outro levanta `InvalidInputError`.

Um valor que não tem significado com um status é NaN, para que não seja tomado por um
resultado. O que o cálculo chegou a alcançar fica sob um nome que diz isso:

| Resultado | Status | NaN | No lugar |
|---|---|---|---|
| `TraverseResult` | `below_atmospheric`, `out_of_correlation_domain`, `critical_flow` | `end_pressure` | `last_pressure`, a pressão onde o perfil parou; os vetores guardam o trecho do tubo que foi calculado |
| `RodPumpResult` | `pump_tagging` | `pump_stroke`, `effective_pump_stroke`, `pump_displacement`, `liquid_rate` | `respaced_pump_stroke`, `respaced_effective_pump_stroke`, `respaced_liquid_rate`: os da mesma bomba com o espaçamento entre as válvulas que lhe falta |
| `NodalResult` | `inflow_above_outflow`, `outflow_undefined`, `discontinuous` | `rate`, `pressure` | `last_rate`, a vazão em que a busca terminou (NaN para uma curva de pressão requerida sem valor em nenhuma vazão) |
| `RodPumpOperatingPoint` | `not_converged` | `rate`, `intake_pressure`, `bottomhole_pressure` | `last_intake_pressure`, a pressão de sucção em que a busca terminou |

O `fillage` e a `liquid_fraction` do ponto de operação de um poço em pump-off são NaN
onde não foi encontrado um enchimento em que a bomba entrega o que o reservatório
fornece: um aviso diz por quê e dá o enchimento da simulação que `pump` é: o último
tentado ou, onde o simulador recusou os enchimentos abaixo dele, o menor em que a bomba
entrega mais do que a vazão fornecida. O status de um poço assim é `pumped_off`, ou
`pump_tagging` se a bomba devolvida toca a válvula de pé.

Com qualquer outro status os valores têm significado, dado na documentação do resultado:
um perfil `not_converged` chegou ao fim do tubo com a sua última estimativa, uma bomba
`not_pumping` entrega vazão nula, um poço com `no_flow` tem vazão nula na pressão do
reservatório, e o ponto de operação de uma bomba que bate é o da mesma bomba com o
espaçamento entre as válvulas que lhe falta. A curva de `tubing_outflow` é NaN em uma
vazão na qual o seu perfil não chega ao fundo do poço.

Um `RodPumpResult` com o status `"ok"` tem cartas, cursos e vazão finitos. Onde o modelo
de fluido não tem valor em uma pressão da câmara da bomba, como um fator z que não
converge, `simulate` levanta `CorrelationDomainError` e diz a pressão.

Um nome significa o mesmo em todos os resultados que o têm:

| Status | Significado |
|---|---|
| `ok` | O cálculo teve êxito |
| `below_atmospheric` | A pressão cairia abaixo da atmosférica antes do fim do tubo |
| `out_of_correlation_domain` | A correlação ou o modelo de fluido não pode ser avaliado em condições que o cálculo alcança |
| `critical_flow` | O escoamento está no regime crítico (bloqueado) ou além dele |
| `not_converged` | Uma iteração terminou sem atingir a sua tolerância |
| `no_flow` | O poço não produz por surgência |
| `inflow_above_outflow` | A curva de influxo fica acima da curva de pressão requerida na vazão máxima do influxo, que o poço produz quando surge |
| `outflow_undefined` | A curva de pressão requerida termina ainda abaixo da curva de influxo, ou não tem valor em nenhuma vazão |
| `discontinuous` | Uma curva salta por cima da outra, de modo que não se encontram |
| `pump_tagging` | O pistão alcança a válvula de pé: falta espaçamento entre as válvulas da bomba |
| `not_pumping` | Nenhum fluido passa pelas válvulas da bomba |
| `pumped_off` | A bomba poderia elevar mais do que o reservatório fornece na menor pressão de sucção permitida |
| `flowing` | O poço surge através da bomba, o que o simulador não modela |

## Estabilidade da API

A API pública é o que a [referência da API](api/units.md) mostra: os nomes que um módulo
lista no seu `__all__`. Um nome que não está lá é privado, mesmo sem o sublinhado
inicial, e pode mudar em qualquer versão. O programa de linha de comando é público como
os nomes são: os seus comandos, os argumentos deles, as chaves do JSON que eles escrevem
e os códigos de saída, que a [referência do programa](api/cli.md) lista. Um comando ou um
argumento é renomeado ou removido como uma função ou um argumento é. Uma chave do JSON
que recebe outro nome é escrita sob os dois nomes, com um só número, até a versão
principal que remove o antigo: nenhum aviso chega ao programa que a lê, e o histórico de
mudanças o diz em *Deprecated*. O
[servidor para assistentes de IA](mcp.md) é público do mesmo modo: os nomes das suas
ferramentas, os argumentos delas, as chaves de uma resposta e os status, que a
[referência das ferramentas](api/mcp.md) lista. As palavras que um modelo lê de uma
ferramenta, o seu título e as suas descrições, não são guardadas: podem mudar em
qualquer versão.

A partir da versão 1.0, o rodlift segue o versionamento semântico: uma mudança
incompatível só vem em uma nova versão principal. Uma função ou um argumento público só é
renomeado ou removido nela, e nunca em silêncio: o nome antigo continua funcionando por
pelo menos uma versão e emite um `DeprecationWarning` que indica o substituto, e a mudança
é listada em *Deprecated* no histórico de mudanças. O aviso diz em que versão o nome foi
descontinuado e em que versão será removido, e aponta para a linha do seu código que usa o
nome. O que foi descontinuado até a 0.5.0 foi removido na 1.0, e
[Atualização](upgrading.md#from-070-to-100) o lista com o que o substitui; o que a 0.6.0
e a 1.2.0 descontinuaram continua funcionando em todas as versões 1.x e é removido na
2.0. O Python só mostra um `DeprecationWarning` para código executado como script;
`python -W error::DeprecationWarning` transforma cada um deles em erro, o que encontra
todos. Os resultados podem mudar em qualquer versão quando um erro é corrigido ou uma
equação é retificada; essas mudanças são listadas em *Fixed*.

## Versões suportadas

- **Python.** O rodlift suporta o Python da versão 3.11 à 3.15, e cada uma é testada em
  Linux, Windows e macOS a cada pull request. Ele acompanha o ciclo de vida do Python
  ([situação das versões do Python](https://devguide.python.org/versions/)): uma versão
  é abandonada na primeira versão secundária do rodlift depois que ela chega ao fim da
  vida, e uma nova é incluída assim que o NumPy a suporta.
- **NumPy.** O NumPy mais antigo suportado é o que o `pyproject.toml` indica, hoje o
  1.26, e o conjunto de testes é executado com ele a cada pull request, além do mais
  novo. O NumPy é a única dependência da biblioteca.
- **O SDK do Model Context Protocol** só é necessário ao
  [servidor para assistentes de IA](mcp.md): a distribuição `rodlift-mcp`, que o extra
  `mcp` instala, requer o pacote `mcp` na sua versão 2, a partir da 2.3, e o rodlift da
  sua própria versão. Os testes do servidor são executados com a 2.3.0 a cada pull
  request.
- **Elevar um mínimo** é uma mudança que o usuário precisa conhecer: é feita em uma
  versão secundária, nunca em uma versão de correção, e listada em *Changed* no
  histórico de mudanças.
- **O próprio rodlift.** As correções são feitas na versão mais recente. Não há ramos
  de manutenção para as anteriores: para receber uma correção, atualize.
- **Sistemas operacionais.** Linux, Windows e macOS, como os executores do GitHub os
  oferecem. O rodlift é Python puro, e nada nele depende do sistema.

## Uso dos resultados

O rodlift é distribuído sob a Licença Apache 2.0, sem garantias. Os seus resultados são
estimativas obtidas com correlações publicadas e modelos simplificados; as decisões de
engenharia devem se apoiar em dados de campo e no julgamento profissional.
