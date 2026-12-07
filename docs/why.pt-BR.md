# Por que o rodlift

## A necessidade

Um poço com bombeio mecânico é projetado e analisado com uma cadeia de métodos
publicados: as propriedades dos fluidos, a pressão ao longo da coluna de produção, o
influxo do reservatório, a equação da onda da coluna de hastes, a cinemática da unidade
de bombeio e o torque no seu redutor. Os métodos têm décadas e estão na literatura
aberta. As suas implementações, na maior parte, não: estão em programas comerciais, em
planilhas e em programas escritos dentro de empresas e universidades, que outra pessoa
não pode ler, testar nem usar como base.

Existem pacotes de código aberto para partes da cadeia, sobretudo para propriedades de
fluidos e para algumas correlações de gradiente de pressão, e um projeto tem modelos do
próprio sistema de bombeio mecânico, na forma de um conjunto de scripts
([abaixo](#outras-ferramentas-de-codigo-aberto)). Na busca descrita ali, não encontramos
nenhum pacote que possa ser instalado, ligue um modelo preditivo do bombeio mecânico ao
fluido, à coluna de produção e ao reservatório, e tenha testes que digam de onde vem
cada número.

O rodlift é essa cadeia na forma de uma biblioteca:

- cada método **como foi publicado**, com a fonte citada no código, e todo afastamento
  de uma fonte declarado ([situação da verificação](verification.md));
- **conferido** com os exemplos resolvidos das publicações, com uma implementação de
  referência mantida à parte e com identidades físicas ([Validação](validation.md));
- com **os seus limites escritos**: o que cada modelo deixa de fora, e o que acontece
  fora da faixa de uma correlação ([Escopo e limitações](scope.md));
- em **funções simples e objetos pequenos**, em unidades SI, tipados, sob a Licença
  Apache 2.0, com o NumPy como única dependência.

## Para quem

- **Engenheiros de produção** que querem calcular um perfil de pressão, um ponto de
  operação ou as cargas de um poço com bombeio mecânico em um script ou em um notebook,
  e ver o que foi calculado.
- **Estudantes e professores** de elevação artificial e de escoamento multifásico, que
  podem ler um método ao lado da sua publicação e executar os exemplos resolvidos dos
  livros.
- **Pesquisadores** que precisam de uma base que outros possam reproduzir: uma
  correlação nova ou um modelo novo comparado com os publicados, com o mesmo fluido e o
  mesmo poço
  ([a sua própria correlação](scope.md#a-sua-propria-correlacao-e-o-seu-perfil-de-temperatura)).
- **Desenvolvedores** de ferramentas de engenharia, que precisam dos cálculos como uma
  dependência testada e com licença permissiva.

## Outras ferramentas de código aberto

A tabela é o que encontramos e lemos em 06/12/2026: uma varredura dos nomes dos projetos
do PyPI por palavra-chave, uma busca nos repositórios públicos do GitHub, e os arquivos
publicados e os repositórios dos pacotes. Ela descreve a sobreposição com o rodlift, não
tudo o que cada pacote faz, e vários deles fazem coisas que o rodlift não faz. *Testes*
diz se o repositório público tem um conjunto de testes, não o que ele cobre. Se uma
linha estiver errada ou faltar uma ferramenta,
[abra uma issue](https://github.com/andrefellipe/rodlift/issues).

| Pacote | O que tem do assunto do rodlift | Licença | Linguagem | Testes |
|---|---|---|---|---|
| [fluids](https://github.com/CalebBell/fluids) 1.3.1 | Fatores de atrito e perda de carga bifásica em tubos, entre muito mais de mecânica dos fluidos para engenharia química | MIT | Python | Sim |
| [neftpy](https://github.com/unifloc/neftpy) 0.2 | Correlações de propriedades de óleo, gás e água | BSD 3-Clause | Python | Sim |
| [petropt](https://pypi.org/project/petropt/) 1.0.1 | Correlações de propriedades de fluidos, com curvas de declínio, cálculos volumétricos e análise de perfis | MIT | Python | O PyPI não indica um repositório público |
| [pvtlib](https://github.com/equinor/pvtlib) 1.17.0 | Viscosidade do gás; termodinâmica, mecânica dos fluidos e medição | MIT | Python | Sim |
| [psapy](https://github.com/orkahub/production_systems_analysis) 0.5 | Propriedades de fluidos, duas correlações de gradiente de pressão, curva de Vogel | MIT | Python | Um módulo de teste |
| [pyResToolbox](https://github.com/mwburgoyne/pyResToolbox) | Propriedades de fluidos e análise nodal, em um conjunto de ferramentas de engenharia de reservatórios | GPL-3.0-or-later | Python, com fontes em Rust | Sim |
| [PU](https://github.com/vkopey/PU) | Modelos de sistemas de bombeio mecânico em Python, Modelica e MapleSim: um conjunto de scripts, não um pacote que possa ser instalado | GPL-3.0 | Python 2, Modelica | Nenhum no repositório |
| **rodlift** | Propriedades de fluidos, 25 correlações de gradiente de pressão, perfis de pressão, influxo e análise nodal, o bombeio mecânico (preditivo e diagnóstico), cinemática da unidade de bombeio, torque e verificações de projeto | Apache-2.0 | Python | Sim: exemplos publicados, dados de referência, identidades e testes baseados em propriedades |

Duas consequências para quem usa:

- **Só para propriedades de fluidos e fatores de atrito**, os pacotes acima são
  alternativas, e alguns têm mais correlações de um tipo do que o rodlift. O rodlift tem
  as que o resto da sua cadeia precisa.
- **Para o poço como um sistema** (perfil de pressão, influxo, bomba, unidade) não
  encontramos outro pacote aberto com licença permissiva. Sob a GPL, o pyResToolbox tem
  análise nodal e o PU tem modelos do sistema de bombeio.

Os programas comerciais de bombeio mecânico e de análise nodal são as ferramentas da
indústria. O rodlift não é comparado com eles aqui: os seus métodos e resultados não
podem ser lidos nem executados sem uma licença.

## O que o rodlift não faz

- **É uma biblioteca, não um programa**: sem interface gráfica, sem banco de dados de
  poços, sem leitura de arquivos de dinamômetros ou de outros programas.
- **Só fluidos black-oil**: sem equação de estado e sem modelo composicional.
- **Regime permanente**: sem escoamento transiente na coluna de produção ou no
  reservatório.
- **Correlações publicadas, não um modelo mecanicista** de escoamento multifásico.
- **Bombeio mecânico de um poço vertical**: sem atrito entre hastes e coluna de
  produção, sem poços desviados. Nenhum outro método de elevação (gas lift, bombeio
  centrífugo submerso, bombeio por cavidades progressivas).
- **Sem otimização e sem projeto automático**: calcula o poço que recebe.

[Escopo e limitações](scope.md) tem a lista completa, modelo por modelo.
