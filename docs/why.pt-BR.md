# Por que o rodlift

O rodlift é uma biblioteca dos métodos publicados com que se projeta e se analisa um
poço de petróleo com bombeio mecânico: as propriedades dos fluidos, o escoamento na
coluna de produção, o influxo do reservatório, e a coluna de hastes, a bomba e a
unidade de bombeio. Esta página diz a que necessidade ele responde, para quem é, como
fica ao lado de outras ferramentas de código aberto, como foi projetado, em que ponto
está hoje e o que não faz.

## A necessidade

O bombeio mecânico é a forma mais antiga de elevar o petróleo de um poço e a que tem
mais instalações no mundo (Takacs 2015, pp. 3 e 9). Um poço com bombeio mecânico é
projetado e analisado com uma cadeia de métodos publicados: as propriedades dos
fluidos, a pressão ao longo da coluna de produção, o influxo do reservatório, a equação
da onda da coluna de hastes, a cinemática da unidade de bombeio e o torque no seu
redutor. Os métodos têm décadas e estão na literatura aberta. As suas implementações,
na maior parte, não: estão em programas comerciais, em planilhas e em programas
escritos dentro de empresas e universidades, que outra pessoa não pode ler, testar nem
usar como base.

Para a pesquisa e para o ensino isso tem um custo. Um estudo que compara uma correlação
nova com as publicadas, ou que precisa das cargas em uma coluna de hastes, ou executa
um programa cujas equações não pode mostrar, ou escreve os métodos de novo a partir dos
artigos. Os artigos não resolvem tudo: alguns desses métodos estão impressos com
constantes diferentes ou com curvas diferentes em uma fonte e em outra, e um método
escrito de novo fica com uma delas, muitas vezes sem dizer qual. O que encontramos
desse tipo ao conferir cada método está na
[página de verificação](verification.md#differences-found).

Existe software de código aberto para partes da cadeia: para propriedades de fluidos,
para correlações de gradiente de pressão, para o perfil de pressão de um poço e a sua
análise nodal. Para o bombeio mecânico há menos. Dos projetos que encontramos e lemos
([abaixo](#outras-ferramentas-de-codigo-aberto)), três modelam a coluna de hastes ou o
sistema de bombeio: um tem a equação da onda da coluna de hastes, para calcular uma
carta de fundo a partir de uma carta de superfície medida; um é um conjunto de scripts
para Python 2 e Modelica; e um é o código de um artigo, publicado sem licença. Em
nenhum deles, e em nenhum dos outros repositórios sobre bombeio mecânico que as buscas
devolveram, encontramos um pacote que um programa possa instalar e importar com um
modelo que prevê: a bomba com as suas válvulas e o seu gás, movida pela cinemática da
unidade, no fluido e no escoamento do seu poço.

O rodlift é esse modelo e a sua cadeia, na forma de uma biblioteca:

- cada método **como foi publicado**, com a fonte citada no código e os afastamentos
  conhecidos de uma fonte declarados ([situação da verificação](verification.md));
- **conferido** com os exemplos resolvidos das publicações, com uma implementação de
  referência mantida à parte e com outros pacotes de código aberto, onde eles têm o
  mesmo método, e com identidades físicas ([Validação](validation.md));
- com **os seus limites escritos**: o que cada modelo deixa de fora, e o que acontece
  fora da faixa de uma correlação ([Escopo e limitações](scope.md));
- em **funções simples e objetos pequenos**, em unidades SI, tipados, sob a Licença
  Apache 2.0, com o NumPy como única dependência.

## Para quem

- **Pesquisadores** que precisam de uma base que outros possam reproduzir: uma
  correlação nova ou um modelo novo comparado com os publicados, com o mesmo fluido e o
  mesmo poço
  ([a sua própria correlação](scope.md#a-sua-propria-correlacao-e-o-seu-perfil-de-temperatura));
  cartas dinamométricas calculadas para condições conhecidas, nas quais experimentar um
  método de diagnóstico; um estudo que outra pessoa possa executar de novo, com a versão
  usada citada pelo seu DOI ([Como citar](citing.md)).
- **Engenheiros de produção** que querem calcular um perfil de pressão, um ponto de
  operação ou as cargas de um poço com bombeio mecânico em um script ou em um notebook,
  e ver o que foi calculado.
- **Estudantes e professores** de elevação artificial e de escoamento multifásico, que
  podem ler um método ao lado da sua publicação e executar os exemplos resolvidos dos
  livros.
- **Desenvolvedores** de ferramentas de engenharia, que precisam dos cálculos como uma
  dependência testada e com licença permissiva.

## Outras ferramentas de código aberto

As tabelas são o que encontramos e lemos em 06/12/2026 e 09/12/2026, e o petrokit, que é
mais novo, em 31/12/2026:

- uma varredura dos nomes dos projetos do PyPI por palavra-chave;
- buscas nos repositórios públicos do GitHub, por palavras (sucker rod, rod pump, beam
  pump, dynamometer card, artificial lift, nodal analysis, multiphase flow, pressure
  traverse, os nomes das correlações mais conhecidas, propriedades black-oil, engenharia
  de petróleo e de produção) e pelos tópicos que os repositórios dão a si mesmos;
- uma busca nos artigos do *Journal of Open Source Software* pelas mesmas palavras;
- e os repositórios, os arquivos publicados e a documentação de cada projeto.

Elas listam os projetos que podem ser instalados como um pacote ou um suplemento, e os
três que têm mais do bombeio mecânico. As buscas também devolvem muitos notebooks,
scripts isolados e aplicações web para um só cálculo, e muitos repositórios que
classificam cartas dinamométricas por aprendizado de máquina ou calculam uma carta de
fundo a partir de uma carta de superfície para um poço; eles não estão listados. Uma
linha descreve a sobreposição com o rodlift, não tudo o que um projeto faz, e a maioria
deles faz coisas que o rodlift não faz. *Testes* diz se o repositório público tem um
conjunto de testes, não o que ele cobre. Uma busca por palavras não encontra o que tem
outro nome: se uma linha estiver errada ou faltar uma ferramenta,
[abra uma issue](https://github.com/andrefellipe/rodlift/issues).

### Propriedades de fluidos e escoamento em tubos

| Projeto | O que tem do assunto do rodlift | Licença | Linguagem | Testes |
|---|---|---|---|---|
| [fluids](https://github.com/CalebBell/fluids) 1.3.1 | Fatores de atrito e perda de carga bifásica em tubos, entre muito mais de mecânica dos fluidos para engenharia química | MIT | Python | Sim |
| [neftpy](https://github.com/unifloc/neftpy) 0.2 | Correlações de propriedades de óleo, gás e água | BSD 3-Clause | Python | Sim |
| [petropt](https://pypi.org/project/petropt/) 1.0.1 | Correlações de propriedades de fluidos, com curvas de declínio, cálculos volumétricos e análise de perfis | MIT | Python | O PyPI não indica um repositório público |
| [pvtlib](https://github.com/equinor/pvtlib) 1.17.0 | Viscosidade do gás; termodinâmica, mecânica dos fluidos e medição | MIT | Python | Sim |
| [NeqSim](https://github.com/equinor/neqsim) | Propriedades de fluidos por equações de estado e simulação de processos, com escoamento multifásico em tubos por Beggs & Brill e por um modelo de dois fluidos | Apache-2.0 | Java, com uma interface para Python | Sim |

### Poços: perfis de pressão, influxo e análise nodal

| Projeto | O que tem do assunto do rodlift | Licença | Linguagem | Testes |
|---|---|---|---|---|
| [PressureDrop.jl](https://github.com/jnoynaert/PressureDrop.jl) 1.0.7 | Perfis de pressão e de temperatura de um poço por Beggs & Brill e por Hagedorn & Brown, com as suas próprias correlações de propriedades de fluidos, para a análise de gas lift (Noynaert 2019) | Apache-2.0 | Julia | Sim |
| [pyResToolbox](https://github.com/mwburgoyne/pyResToolbox) 3.10.2 | Propriedades de fluidos, e análise nodal com quatro correlações de gradiente de pressão, em um conjunto de ferramentas de engenharia de reservatórios | GPL-3.0-or-later | Python, com fontes em Rust | Sim |
| [ResX](https://github.com/shailesh2790/resx-engine) 0.1.0 | Propriedades de fluidos, perfis de pressão por Beggs & Brill e por Hagedorn & Brown, e análise nodal, entre muito mais de engenharia de produção (redes de gás, gas lift, curvas de declínio, garantia de escoamento); o seu módulo de bombeio mecânico está na tabela seguinte. Instalado a partir do seu repositório | Apache-2.0 | Python | Sim |
| [petrokit](https://github.com/MatinShahin/petrokit) 0.5.0 | Propriedades de fluidos, perfis de pressão por Beggs & Brill e por Hagedorn & Brown, curvas de influxo e análise nodal, entre muito mais de engenharia de petróleo (gas lift, bombeio centrífugo submerso, reservatórios, perfuração, testes de poços, perfilagem e economia) | MIT | Python | Sim |
| [psapy](https://github.com/orkahub/production_systems_analysis) 0.5 | Propriedades de fluidos, duas correlações de gradiente de pressão, curva de Vogel | MIT | Python | Um módulo de teste |
| [nodanapy](https://github.com/EverJRamosI/nodanapy) 1.0.2 | Curvas de influxo (Vogel, Fetkovich, Darcy) e curvas de pressão requerida por Hagedorn & Brown, Beggs & Brill e Gray | LGPL-3.0 | Python | Nenhum no repositório |
| [rNodal](https://github.com/f0nzie/rNodal) | Curvas de pressão requerida por Hagedorn & Brown, Duns & Ros, Fancher & Brown e Poettmann & Carpenter. Instalado a partir do seu repositório, alterado pela última vez em 2019 | GPL-2 | R | Sim |
| [Unifloc VBA](https://github.com/unifloc/unifloc_vba) 7.58 | Propriedades black-oil, escoamento multifásico em tubos e poços (Beggs & Brill, Ansari, um modelo unificado), chokes, bombeio centrífugo submerso e gas lift | MIT | VBA, como um suplemento do Excel | Nenhum encontrado no repositório |
| [unifloc_py](https://github.com/unifloc/unifloc_py) | Propriedades de fluidos, o método de Beggs & Brill, e modelos de poços e do reservatório. Instalado a partir do seu repositório, alterado pela última vez em 2020 | MIT | Python | Sim |
| [ManyWells](https://github.com/solution-seeker-as/manywells) | Um modelo drift-flux em regime permanente de um poço vertical, entre um modelo de influxo e um modelo de choke, feito para gerar conjuntos de dados (Grimstad et al. 2026). Instalado a partir do seu repositório | CC BY-NC 4.0 | Python | Nenhum encontrado no repositório |

### Bombeio mecânico

| Projeto | O que tem do assunto do rodlift | Licença | Linguagem | Testes |
|---|---|---|---|---|
| [ResX](https://github.com/shailesh2790/resx-engine) 0.1.0 | A equação da onda da coluna de hastes por série de Fourier, para o diagnóstico: a carta de fundo a partir de uma carta de superfície medida, e cartas de superfície a partir de cartas de fundo que são desenhadas (um retângulo e as suas distorções) e movidas em movimento harmônico; um classificador de cartas | Apache-2.0 | Python | Sim |
| [PU](https://github.com/vkopey/PU) | Modelos de sistemas de bombeio mecânico em Python, Modelica e MapleSim: um conjunto de scripts, não um pacote que possa ser instalado | GPL-3.0 | Python 2, Modelica | Nenhum no repositório |
| [USTAR-Artificial-Lift](https://github.com/BYU-PRISM/USTAR-Artificial-Lift) | Os scripts de um estudo do controle automático de um poço com bombeio mecânico (Hansen et al. 2019): a coluna de hastes, o mecanismo da unidade, o reservatório e o nível de fluido no anular como as equações de um otimizador | Nenhuma | Python | Nenhum no repositório |
| **rodlift** 1.1.0 | A coluna de hastes, a bomba e a unidade como um só modelo que prevê: cartas de superfície e de fundo, cargas, torque e vazão. A carta de fundo a partir de uma carta de superfície medida, o escorregamento pelo pistão, e verificações das hastes e da unidade contra as suas capacidades. Em volta deles, propriedades de fluidos black-oil, 25 correlações de gradiente de pressão, perfis de pressão, curvas de influxo e o ponto de operação de um poço surgente ou com bombeio mecânico | Apache-2.0 | Python | Sim: exemplos publicados, dados de referência, identidades, testes baseados em propriedades e comparações com outros pacotes |

Os programas comerciais de bombeio mecânico e de análise nodal são as ferramentas da
indústria. O rodlift não é comparado com eles aqui: os seus métodos e resultados não
podem ser lidos nem executados sem uma licença.

### Por que um pacote novo

O que as tabelas dizem a quem usa, e por que o rodlift foi escrito e não acrescentado a
um desses projetos:

- **Só para propriedades de fluidos e fatores de atrito**, os pacotes da primeira tabela
  são alternativas. Alguns têm mais correlações de um tipo do que o rodlift, e o NeqSim
  tem equações de estado, que o rodlift não tem. O rodlift tem as propriedades de que o
  resto da sua cadeia precisa.
- **Para um poço surgente ou com gas lift**, o PressureDrop.jl tem o perfil de pressão e
  a análise das válvulas de gas lift, e o ResX, o petrokit e, sob a GPL, o pyResToolbox
  têm o perfil de pressão e o ponto de operação, com chokes e mais coisas que o rodlift
  não tem. O rodlift tem 25 correlações de gradiente de pressão, onde a documentação de
  cada um dos quatro cita de duas a quatro, e não tem gas lift.
- **Para um poço com bombeio mecânico**, os três projetos da última tabela são o que
  encontramos. O PU é um conjunto de scripts para Python 2 e Modelica sob a GPL, e os
  scripts de Hansen et al. não têm licença: nenhum dos dois poderia ser a base de uma
  biblioteca para Python 3 com licença permissiva. O ResX é o mais próximo do rodlift na
  licença e no objetivo, e o seu repositório é seis semanas mais antigo. Ele é mais
  amplo, e no bombeio mecânico parte da carta medida: lê a carta com a equação da onda,
  e as cartas de fundo que ele envia pela coluna de hastes são desenhadas, não
  calculadas. Não encontramos nele um modelo da bomba nem da unidade de bombeio. O
  rodlift é mais estreito e parte do poço, para prever a carta.
- **A bomba precisa do seu fluido e do seu poço.** No rodlift a câmara da bomba comprime
  o óleo e o gás do mesmo modelo black-oil que o perfil de pressão usa, a pressão de
  descarga é um perfil de pressão do anular entre as hastes e a coluna de produção, e o
  ponto de operação põe a bomba diante da curva de influxo. As partes foram projetadas
  juntas, em um só sistema de unidades.
- **A licença.** O rodlift é feito para ser uma dependência de qualquer programa,
  inclusive os fechados da indústria, e por isso está sob a Licença Apache 2.0. Código
  sob a GPL, a LGPL ou uma licença não comercial não pode fazer parte dele, o que é o
  caso do pyResToolbox, do rNodal, do nodanapy, do PU e do ManyWells.
- **O registro das evidências.** Para cada método o rodlift guarda com qual publicação
  cada constante foi conferida, as diferenças encontradas e o que ainda não foi
  conferido ([situação da verificação](verification.md)). Esse registro é feito
  enquanto um método é escrito, e impõe regras ao código, como as unidades do artigo
  dentro de uma função e um gráfico guardado como os pontos lidos nele, que são mais
  fáceis de manter em um pacote feito para elas do que de levar para outro.

O rodlift usa os outros pacotes onde pode, como conferência. Os seus testes comparam os
seus números com os do fluids, do neftpy e do petropt, e com os do pyResToolbox e do
ResX em execuções à parte; onde dois pacotes diferem, a razão está escrita
([Public cross-checks](verification.md#public-cross-checks)). Para a bomba, o único
método encontrado que poderia ser comparado é a carta de fundo a partir de uma carta de
superfície medida, que o ResX também calcula. Dada a mesma carta, os dois concordam em
nove dígitos quando se desconta o valor de g que o ResX usa na velocidade do som, e
as suas cargas médias diferem pelas pressões que o rodlift põe nas hastes. O resto da
bomba e a unidade de bombeio ainda não têm uma conferência assim.

## Como foi projetado

Cada escolha tem um custo, que é dito com ela.

- **As unidades do artigo dentro de uma função, SI em toda fronteira pública.** Uma
  equação mantém as constantes que a sua publicação imprime, para que o código possa
  ser posto ao lado da página; a função converte nas suas bordas. O custo é uma
  conversão em cada método, e o [`rodlift.units`](units.md) para quem pensa em unidades
  de campo.
- **Funções primeiro.** Uma correlação é uma função de números ou de arrays. Os objetos
  são pequenos e imutáveis (um fluido, uma coluna de hastes, uma unidade de bombeio, um
  resultado), e não há um modelo de poço que seja alterado passo a passo. Isso custa
  alguma conveniência, e um cálculo pode ser lido nos argumentos da sua chamada.
- **Uma dependência.** O rodlift precisa do NumPy e de nada mais: os métodos numéricos
  que ele usa, como o perfil de pressão cujos passos são escolhidos por uma estimativa
  do erro, são dele. É mais código para testar, em troca de uma instalação com pouco
  que possa quebrar e de métodos numéricos que dizem como terminaram.
- **Arrays onde um método é uma só fórmula, um estado por vez onde ele se ramifica.** As
  propriedades de fluidos recebem arrays. Uma correlação de gradiente de pressão, que
  pode ter de escolher um padrão de escoamento, avalia um estado. Um perfil de pressão
  pede o fluido em um estado milhares de vezes, e por isso um estado tem um segundo
  caminho. São dois caminhos a manter iguais: os testes prendem o segundo aos números
  do primeiro para aquele estado sozinho, bit a bit, e guardam a velocidade contando o
  trabalho, não medindo o tempo.
- **Um cálculo que falha devolve um resultado.** As regras são três. Uma entrada que
  não pode descrever um poço gera um erro. Um valor fora da faixa programada de uma
  correlação recebe um aviso e não é cortado em silêncio. Um cálculo que foi executado
  e não teve êxito devolve o que alcançou, com um `status` que diz por quê e NaN onde
  um número não teria significado
  ([Resultados sem êxito](scope.md#resultados-sem-exito)). O custo é que quem chama
  tem de ler o status e os avisos. As regras ainda não valem em todo lugar: muitas
  correlações não têm verificação de faixa
  ([Escopo e limitações](scope.md#propriedades-de-fluidos)), e, do que a revisão feita
  antes da versão 0.7.0 encontrou, algumas correlações ainda cortam um resultado em
  silêncio e algumas funções ainda aceitam uma entrada que deveriam recusar
  ([abaixo](#em-que-ponto-esta)).
- **Como publicado, com os afastamentos declarados.** Onde um método original e uma
  forma posterior dele estão ambos em uso, os dois estão lá com os seus próprios nomes
  (`beggs_brill` e `beggs_brill_palmer`, `hagedorn_brown` e `hagedorn_brown_modified`).
  Onde o rodlift junta peças publicadas de um modo próprio, a documentação informa
  ([Modelling choices](verification.md#modelling-choices)).

## Em que ponto está

- **É jovem.** O repositório é público desde 29/11/2026. O projeto tem um mantenedor, e
  [como as decisões são tomadas](https://github.com/andrefellipe/rodlift/blob/main/GOVERNANCE.md)
  está escrito.
- **É desenvolvido com assistência de IA** (Claude, da Anthropic): grande parte do
  código, dos testes e da documentação foi redigida com ela. O autor toma as decisões
  de projeto, confere os métodos com as suas publicações e revisa toda mudança
  ([AI assistance](https://github.com/andrefellipe/rodlift/blob/main/CONTRIBUTING.md#ai-assistance)).
- **A API é estável, e os números não estão congelados.** A partir da versão 1.0, um
  nome público só é renomeado ou removido em uma nova versão principal, com uma
  descontinuação antes
  ([Estabilidade da API](scope.md#estabilidade-da-api)). Os resultados mudam quando um
  defeito é corrigido, e o [histórico de mudanças](changelog.md) diz quais.
- **Nem todo método está conferido com o seu original.** Cada um tem a evidência mais
  forte que foi possível obter, e a página diz qual: a publicação original, um livro
  que a reproduz, ou só a implementação de referência
  ([Evidence by method](verification.md#evidence-by-method),
  [Open items](verification.md#open-items)).
- **Os defeitos conhecidos são issues abertas.** Antes da versão 0.7.0 a biblioteca
  inteira foi revisada de novo, com assistência de IA: o que os métodos devolvem com
  entradas aleatórias e nos seus limites, os métodos numéricos, a verificação das
  entradas e a documentação. Não foi uma segunda conferência dos métodos com as suas
  fontes: as fontes foram lidas de novo só para alguns dos achados. Ela abriu 50
  issues. A versão 1.0.0 fecha 34 delas, entre elas as da verificação das entradas, do
  trabalho de um perfil de pressão e dos status dos resultados; as outras 16 eram
  [issues](https://github.com/andrefellipe/rodlift/issues) abertas quando ela foi
  publicada, e as notas da versão indicam as que um usuário tem mais chance de encontrar.
- **Uso em pesquisa.** Não conhecemos nenhuma publicação que tenha usado o rodlift até
  agora. Toda versão é arquivada com um DOI ([Como citar](citing.md)). Se você usar o
  rodlift em um artigo, em uma tese ou em um curso, conte-nos nas
  [Discussions](https://github.com/andrefellipe/rodlift/discussions).

## O que o rodlift não faz

- **Sem interface gráfica**: uma biblioteca, um programa de linha de comando
  ([O rodlift pela linha de comando](cli.md)) e um servidor para assistentes de IA
  ([O rodlift por um assistente de IA](mcp.md)); sem banco de dados de poços, sem
  leitura de arquivos de dinamômetros ou de outros programas: uma carta medida chega
  ao `rodlift diagnose` como um arquivo CSV de posições e cargas.
- **Só fluidos black-oil**: sem equação de estado e sem modelo composicional.
- **Regime permanente**: sem escoamento transiente na coluna de produção ou no
  reservatório.
- **Correlações publicadas, não um modelo mecanicista** de escoamento multifásico.
- **Bombeio mecânico de um poço vertical**: sem atrito entre hastes e coluna de
  produção, sem poços desviados. Nenhum outro método de elevação (gas lift, bombeio
  centrífugo submerso, bombeio por cavidades progressivas).
- **Sem otimização e sem projeto automático**: calcula o poço que recebe.

[Escopo e limitações](scope.md) tem a lista completa, modelo por modelo.

## Referências

- Grimstad, B., Lundby, E. e Andersson, H. (2026). "ManyWells: Simulation of multiphase
  flow in thousands of wells." *Geoenergy Science and Engineering*, 257, 214226.
  [doi:10.1016/j.geoen.2025.214226](https://doi.org/10.1016/j.geoen.2025.214226)
- Hansen, B., Tolbert, B., Vernon, C. e Hedengren, J.D. (2019). "Model predictive
  automatic control of sucker rod pump system with simulation case study." *Computers &
  Chemical Engineering*, 121, 265-284.
  [doi:10.1016/j.compchemeng.2018.08.018](https://doi.org/10.1016/j.compchemeng.2018.08.018)
- Noynaert, J. (2019). "PressureDrop.jl: Pressure traverses and gas lift analysis for
  oil & gas wells." *Journal of Open Source Software*, 4(43), 1642.
  [doi:10.21105/joss.01642](https://doi.org/10.21105/joss.01642)
- Takacs, G. (2015). *Sucker-Rod Pumping Handbook*. Gulf Professional Publishing,
  Waltham, MA.
