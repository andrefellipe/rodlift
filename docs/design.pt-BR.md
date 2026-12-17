# Decisões de projeto

As decisões que dão forma ao rodlift: o que cada uma é, por que foi tomada e o que ela
custa. As regras que decorrem delas para uma contribuição estão no
[CONTRIBUTING](https://github.com/andrefellipe/rodlift/blob/main/CONTRIBUTING.md) (em
inglês), e os limites dos métodos em [Escopo e limitações](scope.md).

## Métodos como publicados

**O quê.** Todo método vem de um artigo, de uma norma ou de um livro-texto, e é
implementado como foi publicado. Um erro de impressão só é corrigido com evidência (um
exemplo resolvido, uma errata, uma segunda reprodução), dada no código e na sua
documentação. Nada proprietário entra: nem coeficientes, nem dados, nem código que não
possam ser publicados sob a Apache License 2.0.

**Por quê.** Assim o usuário pode conferir qualquer número com a sua fonte, e um
resultado do rodlift é um resultado do método que ele nomeia. Onde o rodlift combina
peças publicadas de um jeito seu, a documentação da API diz isso, e a
[página de verificação](verification.md#modelling-choices) lista os casos notáveis.

**O que custa.** Um método guarda os defeitos da sua publicação. Onde um livro modificou
um método, o modificado é um método à parte, ao lado do original: o
`hagedorn_brown_modified` e o `orkiszewski_modified` usam modificações que Brill &
Mukherjee (1999) dão, e o `hagedorn_brown` e o `orkiszewski` ficam como publicados, com
um `CorrelationRangeWarning` onde encontram o defeito que a modificação remove
([Escopo e limitações](scope.md)).

## SI na fronteira

**O quê.** As funções públicas recebem e devolvem unidades SI: Pa (absoluta), K, m,
m³/s, kg/m³, Pa·s. As grandezas sem dimensão mantêm as suas definições usuais: °API e as
densidades relativas do gás e da água. Dentro de uma função a equação é escrita nas
unidades do seu artigo, com as suas constantes como impressas.

**Por quê.** Um só sistema de unidades para todo argumento: o resultado de uma função
entra em outra como está, e nenhuma função tem um argumento para as suas unidades. Por
dentro, a equação pode ser lida linha a linha junto ao artigo.

**O que custa.** Um valor em unidades de campo é o deslize mais provável, e passa como um
número. Um valor que parece estar nas unidades erradas (°C no lugar de K, psi no lugar
de Pa) recebe um `UnitsWarning`, e o [`rodlift.units`](units.md) tem os conversores e o
valor de cada unidade de campo em SI.

## A evidência de cada método

**O quê.** A [página de verificação](verification.md) dá, método a método, a conferência
mais forte que ele teve: com a publicação original, com um livro ou um artigo que o
reproduz, ou só com a implementação de referência, onde não se conseguiu o original. Ela
lista o que ainda não pôde ser conferido, com o seu efeito possível, e as diferenças que
uma conferência encontrou e que o código ainda tem.

**Por quê.** A concordância com a implementação de referência mostra que o código faz o
que deve fazer, não que cada constante é a do artigo. Essa implementação não é uma
evidência independente: ela foi corrigida junto com o rodlift sempre que uma conferência
com uma publicação encontrou um erro ([Validação](validation.md)). Por isso se diz, para
cada método, com qual fonte ele foi conferido, para que o usuário possa pesar isso.

**O que custa.** Um método conferido com uma reprodução carrega os erros da reprodução, e
diz isso pelo seu nível. Uma conferência só encontra o que ela olha: uma
[rodada de mutação](verification.md#constants-that-the-tests-hold) muda cada constante
por vez e diz quais testes percebem a mudança.

## Orçamentos de trabalho, não tempos

**O quê.** A velocidade do `simulate`, dos perfis de pressão e das buscas de ponto de
operação é guardada pela contagem do seu trabalho: avaliações das propriedades do fluido,
iterações de um resolvedor, avaliações de uma curva de pressão requerida
(`tests/test_work_budgets.py`). Cada orçamento é a contagem medida quando o seu teste foi
escrito, mais uma margem de cerca de 25 %. Os tempos são medidos à parte, uma vez por
semana, e não reprovam nada.

**Por quê.** Um tempo varia de uma máquina para outra, e de uma execução para outra na
mesma máquina: um teste de tempo falha ao acaso, ou tem uma margem larga demais para ver
uma regressão. Uma contagem é a mesma em toda máquina. Ela pegou as regressões que
importavam: antes das acelerações de dezembro de 2026 os perfis de pressão precisavam de
4,6 a 5,2 vezes mais iterações, e até a 0.4.0 o `simulate` avaliava as propriedades do
fluido a cada passo de tempo com as válvulas fechadas, 2.761 vezes na execução do teste
contra uma vez hoje.

**O que custa.** Uma mudança que deixa cada unidade de trabalho mais lenta, e não mais
numerosa, passa pelos orçamentos. Os tempos semanais existem para isso, e uma afirmação
sobre velocidade em um pull request vem com uma tabela deles. Uma mudança que precisa de
mais trabalho aumenta o seu orçamento no mesmo pull request e diz por quê.

## O resolvedor da coluna de hastes

**O quê.** O `simulate` resolve a equação da onda amortecida de Gibbs (1963) pelo esquema
explícito de diferenças centrais em uma malha deslocada: as velocidades nos nós, as
cargas nas células, todas as células de um mesmo comprimento. O passo de tempo vem
primeiro, dos pontos por ciclo, e a coluna recebe o maior número de células que mantém o
número de Courant em 1 ou menos. Uma mudança de diâmetro da haste pode cair dentro de uma
célula, cuja flexibilidade e massas nodais são integrais sobre as seções que ela contém
([Coluna de hastes e bomba](theory/rod-pump.md#a-malha)).

**Por quê.** O esquema é estável com um número de Courant até 1, e perto de 1 ele carrega
uma onda de tensão quase sem dispersão numérica. Com as integrais, uma seção de qualquer
comprimento, entre elas alguns metros de hastes pesadas, tem a sua massa e o seu
alongamento estático exatos, e a malha não precisa de um nó em cada mudança de diâmetro.
O esquema da 0.3 convergia para a mesma solução, mas devagar e de forma errática: em uma
coluna de 1.500 m em duas seções, a sua carga máxima na haste polida ficava 3,9 % abaixo
no seu padrão de 200 passos por ciclo e ainda 0,1 % fora com 4.000, e com 100 m de hastes
pesadas no fundo ela errava em dezenas por cento abaixo de cerca de 800 passos. Este fica
a 0,07 % com 1.000 passos na primeira coluna (0.4.0, issue #61).

**O que custa.** As válvulas põem cantos vivos nas cargas, onde o erro cai só na proporção
do passo de tempo. Com a malha padrão, as cargas máxima e mínima na haste polida ficam,
na maioria dos poços, a poucos décimos de por cento das de uma malha muito mais fina, e
menos próximas acima de 10 ciclos/min e em colunas com menos de 750 m; dobrar os pontos
por ciclo confere um resultado ([Exatidão](theory/rod-pump.md#exatidao)). O `diagnose`,
que parte de uma carta de superfície medida, resolve a mesma equação para baixo, pelas
diferenças finitas de Everitt & Jennings (1992) ou pela série de Fourier de Gibbs & Neely
(1966).

## O que é público

**O quê.** Um nome é público quando está no `__all__` de um módulo cujo nome não começa
com sublinhado; a referência da API mostra exatamente esses. Todo nome público, com os
seus argumentos, os seus tipos, os seus valores padrão e os campos de uma classe, é
guardado por um registro (`tests/public_api.json`). Um nome público só é renomeado ou
removido depois de pelo menos uma versão em que a forma antiga funciona e emite um
`DeprecationWarning` que nomeia o substituto. Da 1.0 em diante, o rodlift segue o
versionamento semântico.

**Por quê.** O Python não consegue esconder um nome, então o que o usuário pode usar com
segurança precisa ser dito; a lista do `__all__` diz isso, e o registro faz de toda
mudança dela uma mudança deliberada, que reprova um teste até que o registro seja escrito
de novo. O aviso dá ao usuário uma versão para mudar, apontado para a linha do seu
código.

**O que custa.** Os números não ficam congelados com os nomes: um resultado pode mudar em
qualquer versão em que um defeito é corrigido ou uma equação é acertada, e o histórico de
mudanças o lista em *Fixed* ([Estabilidade da API](scope.md#estabilidade-da-api)). Um
número correto vale mais que o mesmo número de novo.

## Recusar, avisar ou relatar, nunca cortar

**O quê.** Uma entrada que não pode descrever um poço (um diâmetro negativo, uma fração
de água acima de 1, um valor que não é um número) levanta `InvalidInputError`. Uma
entrada fora da faixa de um método recebe um aviso: `CorrelationRangeWarning`,
`UnitsWarning` ou `ConvergenceWarning`. Um cálculo que rodou e não teve sucesso devolve o
seu resultado com um `status` que diz por quê, e NaN em cada valor que então não tem
sentido. Nenhuma entrada é cortada sem aviso.

**Por quê.** Uma entrada cortada dá os números de um poço diferente do descrito, e nada
neles mostra isso. Um status guarda o que o cálculo alcançou, que uma exceção jogaria
fora: a parte do tubo que um perfil de pressão calculou, a vazão em que uma busca parou
([Resultados sem êxito](scope.md#resultados-sem-exito)). Uma
função que roda outras muitas vezes reúne os avisos delas e repassa, uma vez, o que diz
respeito ao seu próprio resultado, para que um perfil de centenas de estados diga uma
coisa uma vez.

**O que custa.** O usuário precisa ler o status: `ok` é verdadeiro só para `"ok"`, e
`raise_for_status()` transforma qualquer outro status em uma exceção, para o código que
prefere uma.

## Números ou arrays, e uma só dependência

**O quê.** Uma função recebe números ou arrays e devolve a mesma forma, calculada por
operações do NumPy e não por um laço sobre os elementos. O NumPy é a única dependência.
Para o fluido em uma pressão e uma temperatura, que um perfil de pressão pede milhares de
vezes, o `BlackOil.properties`, o `liquid_viscosity` e o `liquid_surface_tension` têm um
segundo caminho, que não monta arrays e devolve os números do caminho com arrays até o
último bit, com os mesmos avisos e erros.

**Por quê.** Um estudo sobre uma faixa de entradas é uma só chamada. Uma só dependência
deixa o rodlift fácil de instalar e de manter instalado. O segundo caminho leva cerca de
um sexto do tempo do caminho com arrays.

**O que custa.** Cada equação das propriedades do fluido é escrita uma só vez, em um
núcleo que os dois caminhos chamam, e um teste compara os dois caminhos, número a número
e aviso a aviso
([CONTRIBUTING](https://github.com/andrefellipe/rodlift/blob/main/CONTRIBUTING.md#fluid-properties-at-one-state),
em inglês).

## As classes são o formato dos dados

**O quê.** Um poço como dados tem as chaves que as classes têm como campos. Um
[caso](case.md) é lido pelos construtores que o código em Python chama, e escrito a
partir dos campos que os objetos guardam. Um campo que guarda um número declara o seu
tipo de grandeza uma só vez, ao lado do seu tipo, e a leitura de um valor com a sua
unidade, a escrita, o JSON Schema e a verificação das unidades documentadas vêm todos
dessa declaração. TOML e JSON são lidos com a biblioteca padrão.

**Por quê.** Uma segunda descrição das entradas, como um esquema escrito à mão ou um
conjunto de modelos ao lado das classes, teria de acompanhar toda mudança em uma classe,
e cedo ou tarde ficaria diferente dela. Com uma só descrição, os valores de um caso são
verificados pelo código que os verifica em Python, com as mesmas mensagens, e um campo
novo está no formato quando está na classe. Um programa que lê um arquivo e um programa
que recebe um poço de outro programa obtêm então os números que o código em Python
obtém. Nenhuma dependência foi acrescentada.

**O que custa.** Os nomes do formato são os nomes da API: um campo que muda de nome
quebra arquivos como quebra código, de modo que o formato fica sujeito à regra da API
pública. O formato não diz mais do que as classes dizem, e os argumentos de um cálculo
que não são campos de uma classe não estão em um caso. O esquema diz a forma dos dados,
e não as faixas dos valores, que os construtores verificam. As unidades são uma lista
fechada.

## Um comando é uma função que devolve dados

**O quê.** O [programa de linha de comando](cli.md) está no pacote, escrito com o
`argparse` da biblioteca padrão. Atrás de cada comando há uma função que recebe um caso e
devolve dados simples: o status, as entradas, os métodos, o resultado com o tipo de cada
grandeza, e os avisos. O programa lê a linha de comando, chama a função e escreve o que
ela devolve, como uma tabela ou como JSON. Os seus comandos, os argumentos deles, as
chaves do JSON e os códigos de saída são públicos, e um registro os guarda
(`tests/cli.json`); o seu módulo é privado.

**Por quê.** Um engenheiro com um poço em um arquivo, um script em outra linguagem e um
agente de IA com um shell obtêm os números que o código em Python obtém, porque o comando
chama o código que o Python chama: os testes comparam cada resultado com a chamada
direta, até o último dígito. Os dados ficam separados do modo como são escritos, de modo
que outra porta de entrada, como um servidor para os assistentes que não têm um shell,
chama as mesmas funções e devolve os mesmos dados. Nenhuma dependência foi acrescentada,
e assim não há um extra cuja falta um comando teria de explicar.

**O que custa.** O `argparse` não escreve o autocompletar de um shell, e a sua ajuda muda
com a versão do Python, de modo que as palavras da ajuda não são guardadas como os
argumentos são. Um comando dá um resultado de um cálculo: um estudo sobre muitos poços é
um laço em um shell, ou algumas linhas de Python. Todo comando é mais uma coisa pública:
um argumento que muda de nome quebra um script como quebra código.

## Uma ferramenta não dá nenhuma unidade por certa

**O quê.** O [servidor para assistentes de IA](mcp.md) está no pacote, atrás do extra
`mcp`: o SDK do Model Context Protocol só é instalado para o servidor, e `import rodlift`
nunca o importa. Uma ferramenta é a função que está atrás de um comando do programa de
linha de comando, e a sua resposta é o JSON desse comando. Os seus argumentos são partes
de um [caso](case.md) com os seus nomes, lidas pelo leitor de um caso com uma diferença:
toda grandeza leva o nome da sua unidade, e um número sozinho, que um arquivo de caso
toma como SI, é recusado. O esquema que um modelo recebe é escrito a partir das classes
de entrada, como o esquema de um caso, e um registro o guarda com todas as descrições
(`tests/mcp.json`).

**Por quê.** Uma pessoa que escreve um arquivo de caso escolheu as suas unidades e pode
lê-las de novo. Um modelo preenche um argumento a partir de uma conversa em que a pressão
era de 2.175 psi, e um número sozinho seria lido como pascals sem uma palavra: a resposta
estaria errada e não pareceria. Com a unidade exigida, o esquema diz o que uma ferramenta
precisa, uma chamada sem unidade volta com o lugar do que falta, e a resposta repete as
entradas que usou. Um só formato para um comando e para uma ferramenta é um só formato a
documentar e a manter estável, e os testes comparam a resposta de uma ferramenta com a
chamada direta, até o último dígito. Uma descrição é tudo o que um modelo sabe de uma
ferramenta, de modo que uma palavra mudada é uma mudança a revisar, que o registro
mostra.

**O que custa.** O extra traz o SDK e o que o SDK precisa, em versões que o rodlift não
escolhe, e um protocolo que muda mais depressa do que uma correlação: os testes do
servidor são executados com o SDK mais antigo que o extra permite e com o do `uv.lock`.
Um fluido copiado de um arquivo de caso, onde um número sozinho é SI, precisa receber as
suas unidades antes que uma ferramenta o aceite: os mesmos dados têm duas formas. Uma
faixa de estados são outras tantas chamadas. Toda ferramenta é mais uma coisa pública, e
a sua descrição é lida por um modelo que nenhum teste do rodlift executa.
