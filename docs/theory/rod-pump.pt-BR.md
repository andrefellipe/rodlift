# Coluna de hastes e bomba

Esta página apresenta o modelo por trás de [`simulate`](../api/rodpump.md): a equação da
onda da coluna de hastes, a sua malha, a bomba na sua extremidade inferior, o
amortecimento e a exatidão do resultado. O movimento da haste polida na sua extremidade
superior, e o torque que as cargas impõem ao redutor, estão em
[Unidade de bombeio e torque](pumping-unit.md).

## A equação da onda

Uma coluna de hastes de bombeio é longa e delgada, e uma carga aplicada a uma das suas
extremidades percorre a coluna como uma onda de tensão à velocidade do som no aço, em um
tempo que não é curto diante do ciclo de bombeio. Gibbs (1963) a modelou com a equação
da onda amortecida em uma dimensão. Com o deslocamento $u(x, t)$ da haste na posição $x$
ao longo da coluna,

$$\rho A\,\frac{\partial^2 u}{\partial t^2}
  = \frac{\partial}{\partial x}\!\left(E A\,\frac{\partial u}{\partial x}\right) -
  c\,\rho A\,\frac{\partial u}{\partial t} ,$$

em que $\rho$ e $E$ são a massa específica e o módulo de elasticidade das hastes, $A$ a
área da sua seção transversal, que muda de uma seção de hastes para a seguinte, e $c$ um
coeficiente de amortecimento ([abaixo](#amortecimento)). As ondas de tensão se propagam
a $a = \sqrt{E/\rho}$. A carga axial é $F = E A\,\partial u/\partial x$.

**O que é resolvido.** A equação não contém o peso nem a pressão do fluido. Eles estão
na coluna em repouso, com a válvula de passeio aberta: em um ponto, a carga em repouso é
o peso das hastes abaixo dele, menos a pressão de descarga da bomba sobre a extremidade
inferior da coluna e a pressão do fluido na coluna de produção sobre cada ressalto em
que o diâmetro muda. As pressões são manométricas, como uma célula de carga na
superfície as lê. A equação da onda é resolvida para o desvio em relação a esse estado,
e os dois são somados. As cargas do resultado são, portanto, as cargas axiais reais nas
hastes, com o empuxo incluído.

## A malha

A equação é resolvida com o esquema explícito de diferenças centrais em uma malha
deslocada. A coluna é dividida em $M$ células iguais de comprimento $\Delta x = L/M$. As
velocidades $v_j$ são guardadas nos nós $j = 0 \ldots M$ (o pistão é o nó 0 e a haste
polida o nó $M$) nos meios níveis de tempo, e as cargas $F_k$ nas células
$k = 0 \ldots M-1$ nos níveis de tempo inteiros. Um passo de tempo $\Delta t$ é

$$m_j\,\frac{v_j^{+} - v_j^{-}}{\Delta t} + d_j\,\frac{v_j^{+} + v_j^{-}}{2}
  = F_j - F_{j-1}, \qquad
  F_k^{+} = F_k + \frac{\Delta t}{S_k}\left(v_{k+1}^{+} - v_k^{+}\right) ,$$

a primeira para os nós no interior da coluna e a segunda para todas as células.

Uma mudança de diâmetro das hastes não precisa cair em um nó. Uma célula pode conter
partes de várias seções, e a sua flexibilidade, a massa de um nó e o seu amortecimento
são integrais sobre elas, com a função de forma linear $\varphi_j$ do nó:

$$S_k = \int_{cell} \frac{dx}{E A}, \qquad
  m_j = \int \rho A\,\varphi_j\,dx, \qquad
  d_j = \int c\,\rho A\,\varphi_j\,dx .$$

A massa e o alongamento estático de cada seção são então exatos qualquer que seja o seu
comprimento, inclusive alguns metros de hastes pesadas (sinker bars).

**Estabilidade e número de células.** O esquema é estável enquanto o número de Courant
$a\,\Delta t/\Delta x$ não passa de 1, e perto de 1 ele transporta uma onda de tensão
quase sem dispersão numérica. Por isso o passo de tempo é escolhido primeiro, como o
período dividido pelo número de pontos de uma carta, e a coluna recebe o maior número de
células que o limite permite, $M = \lfloor L/(a\,\Delta t) \rfloor$. Com as integrais
acima, o limite vale para seções de qualquer comprimento: a maior frequência natural
$\omega$ de uma célula de comprimento $h$ satisfaz $\omega^2 \le 4a^2/h^2$, e o esquema
é estável para $\omega\,\Delta t \le 2$. A coluna de hastes é uma que uma onda de tensão
percorre dentro de um ciclo, $L \le a\,T$ com o período $T$: a coluna não tem então mais
células do que o ciclo tem pontos, e uma mais longa, que nenhum poço tem, é recusada.

**A malha padrão** é o menor número de pontos por ciclo que dá um passo de tempo de no
máximo 5 ms, pelo menos 8 células e pelo menos 200 pontos
([`default_points_per_cycle`](../api/rodpump.md)).

## A haste polida

O nó superior segue o movimento da unidade de bombeio: a sua velocidade em um passo é a
diferença entre duas posições da haste polida dividida por $\Delta t$. A carga na haste
polida é a carga da célula de cima mais a força que acelera, e amortece, a meia célula
acima do seu centro, com a aceleração e a velocidade da haste polida obtidas de três das
suas posições.

## A bomba

### A câmara

O nó inferior é o pistão: meia célula, puxada para cima pela carga da primeira célula e
para baixo pela carga de fluido

$$F_f = (p_d - p_b)\,A_p ,$$

com a pressão de descarga $p_d$ acima do pistão, a pressão $p_b$ na câmara entre as duas
válvulas e a área do pistão $A_p$. O fluido da câmara só muda através de uma válvula
aberta, e a cada passo a câmara está em um de três estados:

1. **Válvula de passeio aberta.** O fluido não caberia na câmara à pressão de descarga.
   $p_b = p_d$, e o fluido que não cabe sai através do pistão.
2. **Válvula de pé aberta.** O fluido não encheria a câmara à pressão de sucção
   $p_i$. $p_b = p_i$, e entra fluido do poço.
3. **As duas válvulas fechadas.** A câmara contém uma massa fixa, e $p_b$ é a pressão em
   que essa massa a enche.

A equação do movimento do pistão tem uma única solução entre as três, que é encontrada
em forma fechada a cada passo; não há iteração.

O comprimento da câmara segue o pistão e, quando a coluna de produção não é ancorada, o
alongamento da coluna de produção, que encurta à medida que as hastes tiram dela a carga
de fluido: de $(p_d - p_b)\,A_p\,L/(E_t A_t)$, com o módulo de elasticidade e a área de
aço da coluna de produção.

### O fluido entre as válvulas

Enquanto as duas válvulas estão fechadas, o fluido mantém a composição que tinha na
sucção: na fração de segundo que dura a sua compressão ou a sua expansão, nenhum gás
entra em solução nem sai dela (Takacs 2015, Seç. 6.4). O seu gás livre segue a lei dos
gases à temperatura da bomba, e o óleo e a água as suas compressibilidades. Por volume
de líquido em condições de tanque, o volume do fluido a uma pressão $p$ é

$$v(p) = (1 - f_w)\,B_o \exp\!\left(-\int_{p_i}^{p} c_o\,dp\right) +
       f_w\,B_w\,e^{-c_w (p - p_i)} + G\,B_g(p) ,$$

com os fatores volume-formação $B_o$ e $B_w$ e o gás livre $G$ (volume padrão por volume
de líquido em condições de tanque, depois do gás que um separador de fundo manda pelo
revestimento) da sucção, a fração de água $f_w$ e a compressibilidade do óleo do
[modelo de fluido](fluid-properties.md#oleo-subsaturado). É o volume de uma massa fixa
em função apenas da pressão, de modo que uma câmara que o segue conserva a massa.

A função é tabelada uma vez por simulação, em 257 pressões de razão constante entre a
pressão de sucção e a de descarga, e tomada como linear entre elas. Em 1.500 fluidos e
pressões da bomba sorteados, com 5 a 800 m³/m³ de gás, o maior erro da tabela, no meio
de um dos seus intervalos, é de 0,002 % para o fluido mediano e de 0,022 % para o pior.

**O que isso dá.** Com gás livre, parte do curso descendente comprime o fluido antes que
a válvula de passeio abra, e parte do curso ascendente expande o que ficou entre as
válvulas antes que a válvula de pé abra: a bomba só admite fluido ao longo do seu curso
*efetivo*. Com as válvulas a uma distância $s_{\min}$ no ponto em que mais se aproximam
(`min_valve_spacing`), o fluido que fica entre elas ocupa $s_{\min}\,v(p_i)/v(p_d)$ à
pressão de sucção. A válvula de pé abre onde o pistão percorreu
$s_{\min}\,[v(p_i)/v(p_d) - 1]$ na camisa, e o que ele percorre além disso, em um ciclo
em que sobe uma só vez, é o curso efetivo. Se o fluido pode ser comprimido e expandido ao
longo de todo o curso sem alcançar nenhuma das duas pressões, nenhuma válvula abre
(`"not_pumping"`): o pistão percorre menos do que isso. Onde ele tem quase todo o curso
da haste polida e o fluido, com o seu gás livre, leva mais, a bomba está bloqueada por
gás. Onde as hastes e a coluna de produção se alongam, sob a carga de fluido, tanto
quanto a haste polida percorre, o pistão fica com pouco do curso, e a bomba também não
bombeia um líquido. O aviso de uma simulação assim dá os dois percursos, e não nomeia
nenhuma das duas causas. A vazão de líquido do resultado é o líquido do fluido que entra
pela válvula de pé em um ciclo, dividido pelo período, e o curso efetivo é esse fluido
como um comprimento da câmara na pressão de sucção. Em alguns poços rápidos o
pistão sobe, volta um pouco e sobe de novo dentro de um curso da haste polida, e a
bomba admite fluido a cada subida: o curso efetivo pode então passar o curso do
pistão, em alguns por cento.

### A bomba que enche parcialmente

Um poço que fornece menos do que a sua bomba desloca não enche a camisa no curso
ascendente. O resto da camisa fica com gás a baixa pressão, cuja compressão atrasa a
abertura da válvula de passeio: uma pancada de fluido (Takacs 2015, Seç. 6.4.2.3.1).
`simulate` recebe isso como o enchimento $\phi$ da bomba (`fillage`): do volume que a
bomba admite, na pressão de sucção, a parte que é o fluido do poço. O resto é gás nessa
pressão e na temperatura da bomba, com a densidade relativa do gás livre do fluido ali.
Onde o fluido não tem gás livre na sucção, o gás tem a densidade relativa do primeiro
gás que fica livre em uma pressão menor, o limite por baixo da
[densidade relativa do gás livre](fluid-properties.md#a-densidade-relativa-do-gas-livre-e-do-gas-dissolvido)
do modelo de fluido: $\gamma_{min}$, a do seu gás mais leve, onde a densidade relativa
do gás dissolvido de Katz fica acima da de todo o gás, e $\gamma_g$, a de todo o gás,
onde não fica. O modelo de fluido informa $\gamma_g$ onde nenhum gás está livre: com
essa densidade relativa a câmara teria um salto onde a pressão de sucção passa pela
pressão do primeiro gás livre. Um fluido sem gás, de RGO 0 ou só água, não tem gás para
liberar: o gás tem a sua `gas_sg`. Ele é comprimido e expandido com o fluido, pela mesma
lei dos gases, e o volume do que está entre as válvulas é

$$v_\phi(p) = v(p) + \frac{1 - \phi}{\phi}\,v(p_i)\,\frac{B_g(p)}{B_g(p_i)} ,$$

por volume de líquido em condições de tanque, como antes, com a pressão de sucção $p_i$.
Com um enchimento de 1, o padrão, ele é $v(p)$, e nenhum número de uma simulação muda.

O manual comprime assim o gás do seu caso de exemplo (a sua Eq. 6.44): um pistão de 2 in
com curso de 144 in, cheio pela metade de um líquido que não se comprime, sob um gás de
densidade relativa 0,6 e com 1.600 psi acima do pistão. Com o fator de compressibilidade
que o manual dá, o de Papay, a equação põe o pistão a menos de 0,3 in de onde a câmara o
põe, em todas as pressões do gás e para as cinco pressões de sucção da figura do manual,
de 10 a 400 psi.

**O que isso dá.** No curso descendente a carga de fluido fica nas hastes até que o gás
seja comprimido até a pressão de descarga, e então as deixa de uma vez. No caso de
exemplo a válvula de passeio abre com o pistão 88,4 in acima do fim do seu curso
descendente com uma pressão de sucção de 400 psi, onde o manual lê 87,5 in, e com 10 psi
0,4 in acima do líquido, onde ele lê cerca de 0,5 in: quanto menor a pressão de sucção,
mais perto do líquido. Enquanto o gás é comprimido o pistão perde velocidade, e as
hastes acima dele podem entrar em compressão, o que, segundo o manual, em geral não
aparece na carta de fundo: só a variação das cargas efetivas ao longo da coluna de
hastes o indica (p. 486). No poço de um teste, com água, 0,3 MPa na sucção e 15 cm entre
as válvulas, a carga efetiva do fundo da coluna de hastes chega a 4,4 kN de compressão
com um enchimento de 0,8 (3,9 kN nos 400 pontos por ciclo do teste, em vez dos 1.500 da
malha padrão), e não fica abaixo de zero quando a bomba enche.
[`rod_string_loading`](../api/rodpump.md) informa isso.

A vazão de líquido é o líquido do fluido que entra: do volume admitido ao longo do curso
efetivo, a parte do enchimento. O curso efetivo também muda com o enchimento. O gás que
fica entre as válvulas no fim do curso descendente se expande antes que a válvula de pé
abra, e a carga que fica nas hastes desloca o curso do pistão. No poço do
[guia](../rod-pump-simulation.md), um enchimento de 0,6 deixa 46 % do líquido, e uma
bomba que enche de menos fica bloqueada por gás. O resultado tem o `fillage` e a
`liquid_fraction`, a parte líquida do volume admitido: o próprio enchimento para um
fluido sem gás livre na sucção, e menos com gás livre. O enchimento que se lê em uma
carta de fundo, o curso útil sobre o curso total do pistão, é outro número: o gás que
ainda está na camisa quando a válvula de passeio abre o torna maior.

O gás do enchimento sai da bomba com o fluido. Onde `simulate` calcula a pressão de
descarga, a coluna de produção também tem esse gás, somado ao gás do fluido para cada
volume do seu óleo. A água sozinha não tem óleo pelo qual contar o gás. O fluido da
coluna de produção recebe então um traço de óleo, um centésimo de milésimo do seu
líquido, que carrega o gás e não muda mais nada.

Um enchimento muito pequeno deixa quase nenhum líquido no que sobe pela coluna de
produção, e ali o perfil de pressão tem uma regra própria: um escoamento com 0,1 % de
líquido ou menos em volume é calculado como uma só fase, gás que carrega o seu líquido
sem escorregamento ([Uma fase](pressure-gradient.md#uma-fase)), com qualquer velocidade
do gás. O limite é atingido primeiro na cabeça do poço, onde o gás mais se expandiu, com
um enchimento da ordem de um milésimo da razão entre a pressão de sucção e a pressão na
cabeça do poço, e em toda a coluna de produção com um enchimento alguns por cento menor.
A pressão de descarga cai então da de uma coluna de produção com líquido para a de uma
coluna de gás. No poço dos testes, 1.500 m de coluna de produção com 1,5 MPa na sucção e
1 MPa na cabeça do poço, ela é de 14,9 MPa quando a bomba enche, de 11,9 MPa com um
enchimento de 0,0014, de 7,0 MPa com 0,00134, com os 618 m superiores calculados como
gás, e de 1,14 MPa com 0,0013, com toda ela, onde o gás se move a 0,27 m/s. Os dois
últimos números só valem se um gás tão lento carrega o seu líquido, o que não é
verificado ([Escopo](../scope.md#escoamento-multifasico-e-perfis-de-pressao), *Gás com
traços de líquido*): `simulate` e `discharge_pressure` dão o comprimento calculado assim
em um `SimulationWarning`.

Uma bomba que enche chega à mesma regra onde o seu fluido tem ele mesmo tanto gás. Mil
volumes de gás para um de líquido na cabeça do poço são uma razão gás-líquido de cerca
de mil vezes a pressão na cabeça do poço em atmosferas: 2.900 m³/m³ para um óleo sem
água sob 0,3 MPa, e 9.900 m³/m³ sob 1 MPa. Em um poço de 1.500 m com 2 MPa na sucção e
0,3 MPa na cabeça do poço, cuja bomba admite todo o gás do seu fluido, a pressão de
descarga é de 8,1 MPa com uma razão gás-óleo de 2.800 m³/m³, de 4,5 MPa com 3.000, com
os 560 m superiores calculados como gás, e de 0,35 MPa com 3.500, com toda a coluna de
produção, onde o gás se move a 1,3 m/s. O aviso é o mesmo, e também o que ele diz da
pressão.

### A carga de fluido no tempo

A carga de fluido entra na equação do movimento do pistão de forma implícita, como uma
média ponderada dos seus valores um passo à frente, agora, e um e dois passos atrás, com
os pesos 8/27, 12/27, 6/27 e 1/27. A média é centrada no tempo atual e de segunda ordem,
e o passo de tempo não é limitado pela rigidez de uma câmara cheia de líquido, que
mantém o pistão quase parado enquanto as hastes assumem a carga. Com esses pesos, um
erro nessa força é reduzido à metade a cada passo. Os pesos simétricos 1/4, 1/2, 1/4
também são estáveis, mas deixam um erro desses alternando de sinal e crescendo.

### O pistão na válvula de pé

O contato entre o pistão e a válvula de pé não é modelado. Um pistão que alcança a
válvula é considerado como se passasse por ela, e a simulação é a da mesma bomba com
esse tanto a mais de espaçamento entre as válvulas. Abaixo da válvula de pé a câmara
está vazia e o seu fundo desce com o pistão. A câmara conserva então esse fundo:
enquanto admite fluido e o comprime, e com a válvula de passeio aberta na descida, até
que o pistão esteja de novo abaixo da válvula de pé. Uma válvula de passeio que fecha
uma segunda vez acima da válvula de pé, onde o pistão é retido por um instante na
descida, fecha assim sobre a câmara da bomba com a válvula de pé mais baixa.

Um pistão que inverte o movimento acima da válvula de pé, em um ciclo que sucede a um
ciclo em que passou pela válvula, não deixa nada abaixo dela: a válvula de passeio fecha
ali sobre a câmara entre as válvulas. O fluido deixado sob o pistão assumiria a carga de
fluido mais devagar, o ciclo seguinte desceria mais e esvaziaria a câmara, o ciclo
depois dele voltaria a inverter mais acima, e perto do espaçamento em que uma bomba
começa a bater os dois ciclos se alternariam para sempre. Qual dos dois é um fechamento
acima da válvula de pé, o simulador descobre avançando a partir dele uma cópia do
modelo, cuja câmara conserva o fundo: o pistão da cópia está abaixo da válvula de pé
antes que a válvula de pé dela abra, ou o pistão inverteu o movimento. Isso é feito uma
vez por descida. Uma simulação cujos primeiros ciclos passam pela válvula, e cujos
ciclos seguintes não passam, termina assim com a câmara da bomba como ela é.

O resultado tem o status `"pump_tagging"`, a distância, e nenhuma vazão para a bomba com
o espaçamento que ela tem.

## Amortecimento

O coeficiente $c$ é a soma de duas parcelas.

**O coeficiente de Gibbs** (Gibbs 1963) representa todas as perdas ao longo da coluna
com um único fator adimensional $\nu$:

$$c_G = \frac{\pi\,a\,\nu}{2\,L} .$$

**O fluido entre as hastes e a coluna de produção**, segundo Lea (1991): o escoamento
laminar de um fluido newtoniano de viscosidade $\mu$ no anular entre uma haste em
movimento e a coluna de produção, com o escoamento que a pressão impulsiona. Com o raio
da haste $r$, o raio interno da coluna de produção $t$, $\ell = \ln(r/t)$, as áreas da
haste $A_r$, do anular $A_a$ e do pistão $A_p$, e $s = \mu\,\pi\,(2r)/(\rho A_r)$,

$$k_1 = \frac{a_1 - b_1}{r\,\ell\,a_1}, \quad
  a_1 = (t^4 - r^4)\,\ell + (t^2 - r^2)^2, \quad
  b_1 = \left(2 r^2 \ell + t^2 - r^2\right)^2, \qquad
  k_2 = \frac{2\,(t^2 - r^2)\left(2 r^2 \ell + t^2 - r^2\right)}{r\,a_1} ,$$

$$c_{up} = c_G + \max\!\left[0,\; -s\left(k_1 - k_2\,\frac{A_p - A_r}{A_a}\right)\right],
  \qquad
  c_{down} = c_G + \max\!\left[0,\; -s\left(k_1 + k_2\,\frac{A_r}{A_a}\right)\right] .$$

Os dois diferem porque o pistão só eleva a coluna de fluido no curso ascendente. O que
os distingue no simulador é a válvula de passeio, e não o sentido do pistão: fechada, o
pistão carrega a coluna, que se move com ele ($c_{up}$, também enquanto o fluido da
bomba é comprimido na descida); aberta, as hastes se movem através de um fluido que só
elas deslocam ($c_{down}$).

Lea apresenta o seu modelo como uma alternativa ao coeficiente de Gibbs. O rodlift soma
os dois, de modo que o fator de Gibbs representa as perdas que não são viscosas, e uma
viscosidade nula dá apenas o amortecimento de Gibbs. Lea observa que o seu coeficiente
do curso ascendente pode ser negativo, para uma coluna de fluido elevada mais depressa
do que as hastes; o termo do anular é então nulo, de modo que o coeficiente nunca fica
abaixo do de Gibbs e varia continuamente com a viscosidade.

## O ciclo que se repete

Uma simulação parte da coluna em repouso e prossegue até o seu ciclo se repetir. Depois
de cada ciclo a mudança é medida: a das cargas na superfície em relação à diferença
entre a máxima e a mínima, e a do curso efetivo do pistão e do menor espaçamento entre
as válvulas em relação ao curso da haste polida. A simulação para quando duas condições
valem com a tolerância $10^{-3}$:

- o último ciclo mudou no máximo a tolerância;
- o mesmo valeria para todos os ciclos seguintes somados, se as mudanças continuassem a
  diminuir tão lentamente quanto no mais lento dos últimos cinco ciclos:
  $\delta\,r/(1 - r)$, com a última mudança $\delta$ e a maior razão $r$ entre uma
  mudança e a anterior.

A segunda condição mantém em andamento uma simulação que deriva lentamente. Uma bomba
com muito gás livre perto da batida pode mudar uma parte em mil por ciclo durante cem
ciclos e terminar a um décimo do seu curso de onde estava.

Quase metade das simulações de poços aleatórios chega ao seu ciclo pelos dois lados,
alternadamente: cada ciclo desfaz uma parte do que o anterior mudou. A maioria faz isso
depressa o bastante para as duas condições. As lentas são, na maior parte, bombas que
batem, nas quais o fundo que um ciclo deixa é a câmara do seguinte, e umas poucas
simulações ficam entre dois ciclos para sempre. Isso acontece onde a válvula de passeio
abre por um instante em um ciclo sim e outro não, enquanto o pistão está praticamente
retido sobre uma câmara cheia de líquido e as hastes acima dele se movem: o
amortecimento entre hastes e fluido acompanha a válvula, e os dois ciclos diferem por
esse instante do outro amortecimento. As mudanças de uma simulação assim, de um ciclo
para o seguinte, diminuem devagar ou não diminuem, e não se somam. O que pode se somar é
o que a simulação muda a cada dois ciclos. Por isso uma simulação em que se vê a
alternância, em que cada um dos ciclos que a regra examina está mais perto do ciclo de
dois ciclos antes do que do ciclo anterior, também para quando as suas mudanças a cada
dois ciclos atendem às duas condições e o seu último ciclo está dentro da tolerância em
relação ao anterior. Dois ciclos mais afastados do que a tolerância não são um
resultado, e uma simulação assim prossegue. Uma simulação que chega ao seu ciclo por um
lado só fica com as suas mudanças de um ciclo para o seguinte, que se somam: as de dois
em dois ciclos podem diminuir depressa por alguns ciclos enquanto ela ainda está a
várias tolerâncias do seu ciclo.

Uma simulação que não se estabilizou em 100 ciclos termina com um `ConvergenceWarning`.
Uma simulação cobre no mínimo 15 s do poço, qualquer que seja o seu ciclo: a partir de
400 ciclos/min isso são mais de 100 ciclos, e o número de ciclos precisa ser informado.

## Exatidão

O esquema é de segunda ordem onde a solução é suave. Nos cantos vivos que as válvulas
introduzem nas cargas, o erro cai na proporção do passo de tempo. A tabela traz os erros
da malha padrão em poços aleatórios, em relação a oito vezes os seus pontos:

| Poços | Erro | Metade dos poços até | Nove em dez até | Maior |
|---|---|---|---|---|
| Até 10 ciclos/min, coluna de hastes de 750 m ou mais (881 poços) | Carga máxima, do seu valor | 0,1 % | 0,3 % | 1,0 % |
| | Carga mínima, da faixa das cargas | 0,2 % | 0,4 % | 0,7 % |
| | Curso do pistão, do seu valor | 0,001 % | 0,005 % | 0,09 % |
| Poços mais rápidos ou colunas mais curtas (1.356 poços) | Carga máxima, do seu valor | 0,2 % | 0,7 % | 2,5 % |
| | Carga mínima, da faixa das cargas | 0,2 % | 0,7 % | 1,7 % |
| | Curso do pistão, do seu valor | 0,002 % | 0,02 % | 0,3 % |

A faixa das cargas é a máxima menos a mínima. O erro da carga mínima é dado como parte
dela porque a mínima pode ser próxima de zero: o mesmo erro é então de vários por cento
da própria mínima (mais de 2 % em um poço em cinquenta do primeiro grupo e em um em sete
do segundo). Os poços têm colunas de hastes de 250 a 3.000 m em uma a três seções, 3,9 a
20 ciclos/min, cursos de 0,8 a 6 m, com e sem gás livre na bomba, metade deles com um
movimento harmônico e metade com uma unidade convencional. A referência também tem um
erro, um oitavo do da malha padrão, de modo que os erros verdadeiros são cerca de um
sétimo maiores que os da tabela.

Os poços mais rápidos são menos exatos porque um passo de 5 ms lhes deixa menos pontos
por ciclo (600 a 20 ciclos/min), e as colunas curtas, porque têm menos células (a onda de
tensão percorre cerca de 26 m em um passo). Para conferir um resultado, dobre os pontos
por ciclo: o erro é aproximadamente proporcional ao passo de tempo, e o tempo de
execução, ao número de passos.

Esse é o erro do método numérico. Diante de uma carta medida, o modelo tem o que ele
deixa de fora ([abaixo](#o-que-o-modelo-nao-faz)) e os seus dados de entrada, dos quais
o fator de amortecimento é o menos conhecido.

## O modelo em código

```python
import numpy as np

from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    Pump, RodSection, RodString, SurfaceMotion, Tubing, default_points_per_cycle, simulate,
)

IN = 0.0254
rods = RodString(
    (
        RodSection(length=600.0, diameter=0.875 * IN),
        RodSection(length=700.0, diameter=0.75 * IN),
    ),
    polished_rod_diameter=1.25 * IN,
)
tubing = Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True)
pump = Pump(plunger_diameter=1.75 * IN, dead_space=0.5)
motion = SurfaceMotion(stroke_length=2.5, strokes_per_minute=8.0)
fluid = BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.4)

# A malha: primeiro o passo de tempo, depois o máximo de células no limite de estabilidade.
a = rods.sound_speed
dt = motion.period / default_points_per_cycle(rods, motion)
cells = int(rods.length / (a * dt))
a                                              # velocidade do som nas hastes, m/s (cerca de 5133)
dt                                             # passo de tempo, s (cerca de 0.005)
cells                                          # (cerca de 50)
a * dt / (rods.length / cells)                 # número de Courant (cerca de 0.99)

result = simulate(
    rods, tubing, pump, motion, fluid,
    intake_pressure=1.5e6, wellhead_pressure=1.0e6,
    pump_temperature=340.0, surface_temperature=300.0, damping_viscosity=0.01,
)

# A carta de fundo abrange a carga de fluido, (p_d - p_i) A_p.
fluid_load = (result.discharge_pressure - 1.5e6) * pump.area
np.ptp(result.pump_load) / fluid_load          # (cerca de 1.000)


def work(position, load):
    """Work of one cycle, J: the area of a card."""
    x, f = np.append(position, position[0]), np.append(load, load[0])
    return float(np.sum(0.5 * (f[1:] + f[:-1]) * np.diff(x)))


# O amortecimento consome a diferença entre o trabalho na superfície e o trabalho na bomba.
work(result.pump_position, result.pump_load) / work(result.surface_position, result.surface_load)  # (cerca de 0.84)
```

## A leitura de uma carta de fundo

[`read_pump_card`](../api/rodpump_card.md) tira de uma carta de fundo os números que
Gibbs (2012) e Takacs (2015) leem em uma. A carta é a carga na haste de fundo contra a
posição do pistão: a de `simulate`, ou a de `diagnose`.

**Os cursos.** O curso total $S_g$ é a diferença entre as duas posições extremas do
pistão (Takacs 2015, p. 478). O curso útil $S_n$ é "the distance traveled by the pump
from TV opening to the bottom of its stroke" (Gibbs 2012, p. 153), e o enchimento da
carta é $S_n/S_g$ (a Eq. 4.4 dele, como fração). Com a coluna de produção que não é
ancorada, os três são os da carta na camisa (abaixo).

**A carga de fluido e a pressão de sucção.** A carga de fluido $F_f$ é a distância entre
as duas linhas de carga da carta: a carga com a válvula de passeio fechada, no fim do
curso ascendente, e com ela aberta, no fim do curso descendente. Com a pressão de
descarga, que é dada,

$$p_i = p_d - \frac{F_f}{A_p}$$

(Gibbs 2012, Eq. 4.18a, em que a pressão de descarga é $p_a$; Takacs 2015, Eq. 6.52).

**O gás e o líquido.** Quando a válvula de passeio abre, o gás que a bomba admitiu ainda
está na camisa, comprimido. É o gás que a camisa continha no topo do curso, à pressão de
sucção:

$$\frac{p_i\,(S_{gas} + S_g - S_n)}{z_i} = \frac{p_d\,S_{gas}}{z_d}, \qquad
  S_{gas} = -\frac{p_i\,(S_g - S_n)}{p_i - z_i\,p_d/z_d}, \qquad S_l = S_n - S_{gas}$$

(Gibbs 2012, p. 169, Eqs. 4.19 e 4.20), com os fatores de compressibilidade do gás nas
duas pressões e na temperatura da bomba. $S_l$ é o curso de líquido, a parte do curso
útil que desloca líquido. As pressões são absolutas; o exemplo do livro escreve a
Eq. 4.19 com pressões manométricas (p. 170).

**A coluna de produção que não é ancorada** se alonga sob a carga de fluido em
$S_t = F_f\,L/(E_t A_t)$ (Takacs 2015, Eq. 6.36), e o pistão percorre esse tanto a mais em
relação ao revestimento do que na camisa: para uma bomba cheia, $S_n = S_g - S_t$, em que
os dois cursos são "relative to the casing" (Gibbs 2012, Eq. 3.42). A carta é referida à
camisa antes de ser lida, ponto a ponto: cada posição menos o alongamento da coluna sob a
carga do seu ponto, como na câmara do simulador. O curso total, o curso útil e o
enchimento da leitura são os dessa carta, de modo que uma bomba cheia tem um enchimento
de 1. O curso total da Eq. 3.42, a diferença entre as duas posições extremas como foram
dadas, é o `plunger_travel` da leitura.

Os livros deixam as linhas de carga e a abertura da válvula ao olho: as linhas são
"estimated by the analyst and their correct placement requires some experience" (Takacs
2015, p. 478). As regras da função são dela:

1. **As linhas de carga.** A linha superior é a mediana das cargas no último décimo da
   subida do pistão, e a linha inferior a mediana no último décimo da descida. Uma carga
   conta só do seu lado do meio das cargas da carta, e pela distância que o pistão
   percorre no seu ponto. Esse meio é o meio da faixa de todas as cargas, a não ser que
   algumas cargas muito além de uma linha, como uma amostra de uma célula de carga ou o
   golpe de um pistão que bate, o ponham onde ele não separa as cargas das duas linhas.
   A função procura isso onde os dois décimos são planos e afastados, com as medianas
   diferindo em mais de oito vezes as suas duas dispersões somadas (a dispersão de um
   décimo é a distância mediana das suas cargas à mediana delas), e o meio da faixa
   está a menos de um oitavo dessa diferença de uma das duas medianas, ou além dela. Ali
   ela lê as linhas também com o meio da faixa sem as suas duas pontas: sem as cargas
   mais altas da carta que contam, pelas mesmas distâncias, por menos da metade do
   décimo da subida, e sem as mais baixas que contam por menos da metade do décimo da
   descida. Onde uma linha é então outra, essas linhas são a leitura, e a função relata
   isso: as cargas que ficaram de fora podem ser, afinal, uma linha, a de uma válvula
   que abre no último vigésimo de um curso, e a carga de fluido é então pequena demais.
   Onde os dois décimos não são planos e afastados, uma linha ocupa pouco do seu
   décimo, como a de uma válvula de passeio que abre no último décimo da descida, e a
   faixa de todas as cargas é o que a separa das cargas anteriores: ali uma só carga
   muito além de uma linha ainda pode decidir a leitura.
2. **A abertura da válvula.** A posição, na descida, em que a carga chega pela primeira
   vez à linha inferior, a menos de 2 % da carga de fluido (um argumento). A pressão na
   camisa ali é $p_d$ menos essa parte de $F_f/A_p$, e a lei dos gases é escrita com ela
   no lugar de $p_d$: a lei vale em todo ponto da compressão. Toma-se o primeiro ponto
   assim: uma carga da descida que está na linha inferior antes de a válvula abrir é lida
   como a abertura, e a função relata uma carta cuja carga fica de novo acima do meio das
   duas linhas depois dele.
3. **O gás entre as válvulas.** A Eq. 4.19 é a de uma camisa em que o gás subiu acima do
   líquido, ou a de uma bomba sem volume entre as válvulas no fim do curso: seja qual for
   esse volume, nenhum gás fica nele. Gibbs desenha a camisa assim, e observa: "In
   reality, the gas and liquid are mixed" (2012, p. 169). Com a distância $d$ entre as
   válvulas no fim do curso (`min_valve_spacing`), a função lê a câmara como uma só
   mistura, como é a câmara do simulador: com o comprimento $S_g + d$ no topo do curso e
   $S_n + d$ na abertura, e a lei dos gases para todo o gás que ela contém. Com
   $r = (p_i/z_i)/(p_d/z_d)$, a razão entre as massas específicas do gás nas duas
   pressões (a da regra 2 no lugar de $p_d$), o gás na abertura tem o comprimento
   $G = r\,(S_g - S_n)/(1 - r)$, seja qual for $d$: é o $S_{gas}$ da Eq. 4.19. O pistão
   desloca a parte $S_n/(S_n + d)$ da mistura, de modo que
   $S_{gas} = G\,S_n/(S_n + d)$ e $S_l = S_n - S_{gas}$, e o gás $G\,d/(S_n + d)$ fica
   entre as válvulas: as duas leituras do curso de líquido diferem por ele. Com $d = 0$,
   o padrão, essa é a Eq. 4.19.
4. **A condição.** Bomba cheia a partir de um enchimento de 0,95. Abaixo dele, a carga
   de fluido sobre a maior que a bomba pode ter, $A_p\,p_d$, distingue a pancada de
   fluido (0,98 ou mais) da interferência de gás: "gas interference and fluid pound,
   therefore, can be distinguished on the basis of the actual pump intake pressure"
   (Takacs 2015, p. 484). Essa razão é $1 - p_i/p_d$; por isso o limite é uma pressão de
   sucção de 2 % da pressão de descarga. O manual não põe número nele, e ele nada diz de
   onde veio o gás. Sob uma pressão de descarga menor que cinquenta atmosferas,
   5,066 MPa, nenhuma carta com uma atmosfera ou mais na sucção é pancada de fluido por
   ele, e uma bomba que só admite o gás livre do próprio fluido é uma onde a sua pressão
   de sucção é baixa assim. Os limites são argumentos.

**O que isso dá.** Com os fatores de compressibilidade do livro (0,795 e 0,685), as
equações dão os números do Exemplo 4.5 de Gibbs: 926 psi na sucção, um curso de gás de
23,7 in e um curso de líquido de 33,2 in. As pressões desse exemplo são manométricas,
2.050 e 926 psi, e o livro escreve a Eq. 4.19 com elas como estão. Uma carta com os
cursos e a carga de fluido do exemplo, lida sob 2.050 + 14,65 psi, dá esses 926 psi acima
dos 14,65 e, com os fatores de compressibilidade do rodlift (0,788 e 0,652), 22,6 in de
gás e 34,3 in de líquido. Em cartas feitas
com as equações do exemplo do manual, o líquido é lido a 72 in do curso de 144 in onde
quer que a válvula seja lida, a carta de 400 psi como interferência de gás e a de 10 psi
como pancada de fluido. A carta de uma simulação devolve a sua pressão de sucção e o seu
curso e, com a distância entre as válvulas da simulação, o seu líquido dentro de 0,8 %
para água e de 1,6 % para óleo com gás: a câmara da leitura é então a do simulador.
[Escopo e limitações](../scope.md#bombeio-mecanico) diz o que a leitura
não diz: acima de tudo, o que vale a pressão de sucção de uma carta diagnosticada.

## Cálculos relacionados

- **A carta de fundo a partir de uma carta de superfície medida**
  ([`diagnose`](../api/rodpump.md)). A posição e a carga medidas são as duas condições
  de contorno no topo da mesma equação da onda, que é resolvida para baixo: pelas
  diferenças finitas de Everitt e Jennings (1992), ou pela série de Fourier de Gibbs e
  Neely (1966). As duas amplificam as ondas curtas da posição, que em uma carta medida
  são ruído, de modo que só os seus 20 primeiros harmônicos são usados.
- **Escorregamento no pistão** ([`plunger_slippage`](../api/rodpump.md)). Por padrão, a
  equação de Patterson et al. (2007), ajustada a testes com água, em bbl/d com o
  diâmetro $D$, a folga diametral $C$ e o comprimento do pistão $L$ em polegadas, a
  diferença de pressão em psi, a viscosidade em cP e $N$ ciclos por minuto:
  $q = 453\,(1 + 0.14\,N)\,D\,\Delta p\,C^{1.52}/(\mu L)$.
- **A pressão de sucção a partir de um nível de fluido**
  ([`rodpump`](../api/rodpump.md)): a pressão na cabeça do revestimento mais a coluna de
  gás e a coluna de líquido com gás do anular, esta última segundo Hasan, Kabir e Rahman
  (1988).

## O que o modelo não faz

- **O poço é vertical, e as hastes não tocam a coluna de produção.** Não há atrito de
  Coulomb entre as hastes e a coluna de produção, que é importante em poços desviados.
- **A bomba não tem atrito nem perda de pressão nas suas válvulas**, e o pistão não
  vaza em `simulate` (o escorregamento é um cálculo à parte, que
  [`rod_pump_operating_point`](../api/nodal.md) desconta da vazão).
- **A pressão acima do pistão não muda durante o ciclo.** O fluido na coluna de produção
  não é uma segunda equação da onda: a sua inércia e as suas próprias ondas de pressão
  ficam de fora, e a sua parte no amortecimento é o termo de Lea.
- **A manivela gira a velocidade constante.** O escorregamento do motor e a inércia da
  unidade não alteram o movimento da haste polida.
- **O fluido na câmara é uniforme**, e nenhum gás se dissolve enquanto as válvulas estão
  fechadas.
- **Uma bomba que enche parcialmente tem o seu gás misturado ao seu fluido**, na
  quantidade que `fillage` dá. Não há um nível de líquido na camisa nem o impacto do
  pistão sobre ele, nem uma bomba com a sucção obstruída, nem um enchimento que muda de
  um ciclo para o outro. Acima de uma bomba que enche muito pouco, e acima de uma que
  enche com um fluido que é quase só gás, a coluna de produção é calculada como gás que
  carrega o seu líquido, quer um gás tão lento o carregue ou não.

[Escopo e limitações](../scope.md) diz o que cada um desses pontos significa na prática.

## Referências

- Everitt, T.A. and Jennings, J.W. (1992). "An improved finite-difference calculation of
  downhole dynamometer cards for sucker-rod pumps." *SPE Production Engineering*, 7(1),
  121-127.
- Gibbs, S.G. (1963). "Predicting the behavior of sucker-rod pumping systems."
  *J. Pet. Technol.*, 15(7), 769-778.
- Gibbs, S.G. (2012). *Rod Pumping: Modern Methods of Design, Diagnosis and
  Surveillance*. ISBN 978-0-9849661-0-3.
- Gibbs, S.G. and Neely, A.B. (1966). "Computer diagnosis of down-hole conditions in
  sucker rod pumping wells." *J. Pet. Technol.*, 18(1), 91-98.
- Hasan, A.R., Kabir, C.S. and Rahman, R. (1988). "Predicting liquid gradient in a
  pumping-well annulus." *SPE Production Engineering*, 3(1), 113-120.
- Lea, J.F. (1991). "Modeling forces on a beam-pump system during pumping of highly
  viscous crude." *SPE Production Engineering*, 6(4), 420-426.
- Patterson, J.C., Chambliss, K., Rowlan, L. and Curfew, J. (2007). "Progress report #4
  on 'Fluid slippage in down-hole rod-drawn oil well pumps'." *Proc. 54th Southwestern
  Petroleum Short Course*, 45-59.
- Takacs, G. (2015). *Sucker-Rod Pumping Handbook*. Gulf Professional Publishing,
  Waltham, MA.

Doty e Schmidt (1983, "An improved model for sucker rod pumping", *SPE J.*, 23(1),
33-41) descrevem uma formulação relacionada, pelo método das características.
