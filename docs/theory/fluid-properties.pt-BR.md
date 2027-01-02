# Propriedades dos fluidos

Esta página apresenta as equações do modelo black-oil de `rodlift.pvt`: o que
[`BlackOil.properties`](../api/black_oil.md) calcula a uma pressão e a uma temperatura, e
como. As correlações em si, cada uma com a equação do seu artigo, estão nas páginas da
API do [óleo](../api/oil.md), do [gás](../api/gas.md), da [água](../api/water.md) e da
[mistura líquida](../api/liquid.md); com o que cada uma foi conferida está no
[estado da verificação](../verification.md).

Dentro da biblioteca, cada correlação mantém as unidades do seu artigo. Nesta página, uma
equação dimensionalmente consistente é escrita sem unidades, e uma equação empírica
indica as unidades da sua fonte.

## O modelo

Um fluido black-oil é formado por três componentes, cada um definido em condições padrão
($p_{sc}$ = 101.325 Pa e $T_{sc}$ = 60 °F): óleo em condições de tanque, gás e água. A
uma pressão $p$ e a uma temperatura $T$, o óleo mantém parte do gás em solução, a água
mantém um pouco, e o restante é gás livre. O estado é descrito por razões de volume em
relação às condições padrão:

| Símbolo | Significado | Campo do resultado |
|---|---|---|
| $R_s$ | gás em solução no óleo, por volume de óleo em condições de tanque | `rs` |
| $B_o$ | volume do óleo com o seu gás, por volume de óleo em condições de tanque | `bo` |
| $R_w$ | gás em solução na água, por volume de água na superfície | `rw` |
| $B_w$ | volume da água, por volume na superfície | `bw` |
| $B_g$ | volume do gás livre, por volume em condições padrão | `bg` |
| $z$ | fator de compressibilidade do gás livre | `z` |

O fluido é dado pelo grau API do seu óleo (°API), pela densidade relativa do seu gás
$\gamma_g$ (ar = 1), pela razão gás-óleo de produção $R_p$ (`gor`, por volume de óleo em
condições de tanque), pela fração de água $f_w$ do líquido em condições de tanque, pela
densidade relativa da sua água $\gamma_w$ e, opcionalmente, pelas frações molares de N₂,
CO₂ e H₂S no gás. A densidade relativa do óleo é

$$\gamma_o = \frac{141.5}{131.5 + {}^\circ\mathrm{API}} .$$

## Gás

### Propriedades pseudocríticas

A pressão e a temperatura pseudocríticas da parte de hidrocarbonetos do gás são as de
Standing (1977) para gases naturais, em psia e °R:

$$p_{pc} = 677 + 15\,\gamma_{hc} - 37.5\,\gamma_{hc}^2, \qquad
  T_{pc} = 168 + 325\,\gamma_{hc} - 12.5\,\gamma_{hc}^2 ,$$

com a densidade relativa dos hidrocarbonetos sozinhos,

$$\gamma_{hc} = \frac{\gamma_g - 0.967\,y_{N_2} - 1.52\,y_{CO_2} - 1.18\,y_{H_2S}}
                     {1 - y_{N_2} - y_{CO_2} - y_{H_2S}} .$$

Os componentes não hidrocarbonetos entram pela regra de Kay (1936), uma média ponderada
pelas frações molares com as suas propriedades críticas (N₂: 493,1 psia, 227,3 °R; CO₂:
1071 psia, 547,6 °R; H₂S: 1306 psia, 672,4 °R), e o resultado é corrigido para os gases
ácidos segundo Wichert e Aziz (1972). Com $A = y_{CO_2} + y_{H_2S}$ e $B = y_{H_2S}$,

$$\varepsilon = 120\,(A^{0.9} - A^{1.6}) + 15\,(B^{0.5} - B^{4}), \qquad
  T'_{pc} = T_{pc} - \varepsilon, \qquad
  p'_{pc} = \frac{p_{pc}\,T'_{pc}}{T_{pc} + B\,(1 - B)\,\varepsilon} .$$

Um gás cujos hidrocarbonetos seriam mais leves que o metano ($\gamma_{hc}$ < 0,55) é
sinalizado com um `CorrelationRangeWarning`.

### Fator de compressibilidade

O fator $z$ é o de Dranchuk e Abou-Kassem (1975), uma equação de estado com onze
constantes ajustadas à carta de Standing e Katz. Com a pressão pseudorreduzida
$p_r = p/p'_{pc}$ e a temperatura pseudorreduzida $T_r = T/T'_{pc}$, e a massa
específica reduzida

$$\rho_r = \frac{0.27\,p_r}{z\,T_r} ,$$

ela se escreve

$$z = 1 + C_1\,\rho_r + C_2\,\rho_r^2 - C_3\,\rho_r^5 +
      C_4\,\rho_r^2\,(1 + A_{11}\rho_r^2)\,e^{-A_{11}\rho_r^2} ,$$

$$C_1 = A_1 + \frac{A_2}{T_r} + \frac{A_3}{T_r^3} + \frac{A_4}{T_r^4} + \frac{A_5}{T_r^5},
  \quad C_2 = A_6 + \frac{A_7}{T_r} + \frac{A_8}{T_r^2},
  \quad C_3 = A_9 \left(\frac{A_7}{T_r} + \frac{A_8}{T_r^2}\right),
  \quad C_4 = \frac{A_{10}}{T_r^3} ,$$

com $A_1 \ldots A_{11}$ = 0,3265; −1,0700; −0,5339; 0,01569; −0,05165; 0,5475; −0,7361;
0,1844; 0,1056; 0,6134; 0,7210.

**Método numérico.** A equação é implícita em $z$. O rodlift resolve

$$f(\rho_r) = \rho_r\,T_r\,z(\rho_r) - 0.27\,p_r = 0$$

para a massa específica reduzida. Abaixo de $T_r$ = 1,0217, calculado com as constantes,
uma isoterma da equação tem um trecho em que a pressão cai quando a massa específica
sobe, de modo que $f$ tem três raízes em algumas pressões; o gás é a menor delas. Onde
ela acaba, $z$ cai para a raiz densa entre pressões vizinhas (0,17 logo acima de
$T_r$ = 1,0 e 0,06 em 1,02); acima de 1,0217 $f$ tem uma só raiz. Por isso a função é primeiro avaliada em 600 massas específicas
em $(0, 3]$, a primeira mudança de sinal fornece um intervalo, e o método de Newton é
executado dentro dele: um passo que sai do intervalo, ou que encontra uma inclinação que
não é positiva, é substituído por uma bisseção. A iteração para quando a massa específica
varia menos de $10^{-12}$. Sem mudança de sinal não há raiz, $z$ é NaN e um
`ConvergenceWarning` informa isso.

**Faixa.** Os autores dão 1,0 < $T_r$ ≤ 3,0 e 0,2 ≤ $p_r$ < 30. Fora dela, e até
$T_r$ = 1,022 (o limite de uma só raiz, arredondado para cima), o valor é devolvido com
um `CorrelationRangeWarning`, exceto abaixo de $p_r$ = 0,2: todo termo
além de 1 traz uma potência da massa específica, de modo que $z \to 1$ à medida que a
pressão cai.

### Volume, massa específica e viscosidade

A lei dos gases fornece o fator volume-formação e a massa específica do gás livre, com a
massa molar do ar $M_{air}$ = 28,97 g/mol e a densidade relativa do gás livre
$\gamma_{gf}$ ([abaixo](#a-densidade-relativa-do-gas-livre-e-do-gas-dissolvido)):

$$B_g = \frac{p_{sc}}{T_{sc}}\,\frac{z\,T}{p}, \qquad
  \rho_g = \frac{p\,M_{air}\,\gamma_{gf}}{z\,R\,T} .$$

A viscosidade é a de Lee, Gonzalez e Eakin (1966), em cP com $T$ em °R, a massa
específica em g/cm³ e a massa molar $M = 28.97\,\gamma_{gf}$:

$$\mu_g = 10^{-4}\,K \exp\!\left(X \rho_g^{\,Y}\right), \quad
  K = \frac{(9.4 + 0.02\,M)\,T^{1.5}}{209 + 19\,M + T}, \quad
  X = 3.5 + \frac{986}{T} + 0.01\,M, \quad Y = 2.4 - 0.2\,X .$$

## Óleo

### Óleo saturado

O ponto de bolha $p_b(T)$ é a pressão na qual o óleo mantém em solução todo o gás
produzido: a correlação escolhida para a razão de solubilidade gás-óleo, resolvida para
a pressão em $R_s = R_p$. Ele não é tomado abaixo da pressão padrão, que é também o ponto
de bolha de um óleo sem gás.

Abaixo do ponto de bolha, $R_s$ é o valor da correlação em $p$ e $T$, mantido entre 0 e
$R_p$, e $B_o$ é o valor da correlação nesse $R_s$. As escolhas são as de
[`Correlations`](../api/black_oil.md):

| Propriedade | Métodos (o primeiro é o padrão) |
|---|---|
| $R_s$ e $p_b$ | Standing, Lasater, Vazquez e Beggs, Glasø, Kartoatmodjo e Schmidt |
| $B_o$, saturado | Standing, Vazquez e Beggs, Glasø, Kartoatmodjo e Schmidt |
| $c_o$ acima do ponto de bolha | Vazquez e Beggs, Trube |
| Viscosidade do óleo morto | Beggs e Robinson, Beal, Glasø, Egbogah e Ng (com e sem ponto de fluidez), Puttagunta, Miadonye e Singh, ASTM D341 por dois pontos medidos |
| Viscosidade com gás em solução | Beggs e Robinson, Chew e Connally |
| Viscosidade acima do ponto de bolha | Vazquez e Beggs, Beal |

Dados de laboratório substituem as correlações de $R_s$ e $B_o$ quando uma
[`PVTTable`](../api/black_oil.md) é informada: os dois são então interpolados na tabela,
na temperatura da sua amostra como em outras
([abaixo](#uma-tabela-de-laboratorio-em-outra-temperatura)).

### Óleo subsaturado

Acima do ponto de bolha, $R_s = R_p$ e o óleo é comprimido. A sua compressibilidade
isotérmica é $c_o = -(1/B_o)\,\partial B_o/\partial p$ (Trube 1957, Eq. 1), de modo que

$$B_o(p) = B_{ob}\,\exp\!\left(-\int_{p_b}^{p} c_o\,dp\right) ,$$

em que $B_{ob}$ é o valor saturado no ponto de bolha. Com o $c_o = A/p$ de Vazquez e
Beggs a integral é fechada, $B_o = B_{ob}\,(p_b/p)^A$; a carta de Trube é integrada
exatamente, célula a célula. Brill e Beggs (1991) e Brill e Mukherjee (1999, Eqs. B-16 e
B-19) escrevem $B_{ob}\exp[c_o\,(p_b - p)]$ com $c_o$ na própria pressão, o que vale
para uma compressibilidade que não muda com a pressão; para $c_o = A/p$ o expoente dessa
expressão é $(1 - p_b/p)/\ln(p/p_b)$ da integral, 0,82 em $p = 1.5\,p_b$.

As duas correlações foram ajustadas a óleos com gás, acima de uma pressão mínima
$p_{low}$ (126 psig para Vazquez e Beggs; a pressão pseudocrítica para Trube). Duas
regras as mantêm físicas fora dos seus dados:

- o valor $c$ da correlação não é tomado abaixo da compressibilidade do óleo sem gás,
  $c_{dead}$ ([`dead_oil_compressibility`](../api/oil.md)), porque o gás em solução
  torna um óleo mais compressível, e não menos;
- um óleo com pouco gás, cujo ponto de bolha está próximo da pressão atmosférica
  $p_{atm}$, é unido ao óleo sem gás linearmente no seu ponto de bolha:

$$c_o = (1 - w)\,c_{dead} + w\,\max(c,\,c_{dead}), \qquad
  w = \frac{p_b - p_{atm}}{p_{low} - p_{atm}} \ \text{ mantido entre 0 e 1.}$$

A integral é exata ao atravessar a pressão na qual $c$ cai até $c_{dead}$.

### Uma tabela de laboratório em outra temperatura

Uma tabela é o óleo em uma temperatura, a da sua amostra, e o óleo de um poço passa por
muitas: ao esfriar, ele encolhe e dissolve mais gás. Quando a tabela tem a sua
temperatura $T_t$ (`PVTTable(..., temperature=...)`), as correlações escolhidas dizem o
que muda entre $T_t$ e a temperatura $T$ do estado, e a tabela diz o resto. No que
segue, o índice $t$ marca um valor da tabela e $c$ um de uma correlação.

O gás em solução é o da tabela na pressão $p'$ em que a correlação tem o mesmo $R_s$ em
$T_t$, e o ponto de bolha se desloca do mesmo modo:

$$R_s(p, T) = R_{s,t}(p') , \quad R_{s,c}(p', T_t) = R_{s,c}(p, T) ; \qquad
  R_{s,c}(p_b, T) = R_{s,c}(p_{b,t}, T_t) .$$

As linhas acima do ponto de bolha continuam à mesma distância dele,
$p' = p_{b,t} + p - p_b$. O fator volume é o da tabela vezes a razão entre os da
correlação nas duas temperaturas, para o mesmo gás em solução:

$$B_o(p, T) = B_{o,t}(p')\,\frac{B_{o,c}(R_s, T)}{B_{o,c}(R_s, T_t)}
  \left(\frac{B_{o,t}(p')}{B_{ob,t}}\right)^{k - 1} , \qquad
  k = \frac{c_{dead}(T)}{c_{dead}(T_t)} .$$

O último fator é 1 até o ponto de bolha. Acima dele as linhas têm a compressão medida em
$T_t$, e o expoente torna a compressibilidade delas $k$ vezes maior: um óleo mais quente
é mais comprimido. Além da última linha segue a integral da seção acima, em $T$.

Em $T_t$ o óleo é a tabela, e uma tabela feita a partir das correlações as reproduz em
toda temperatura. Pergunta-se às correlações como um óleo muda com a temperatura, e não
como ele é: isso elas podem responder mesmo para um óleo a que não se ajustam. O gás que
um óleo de 60,8 °API retém a 140 e a 200 °F é um exemplo (Sage 1931): cada uma das cinco
correlações de $R_s$ dá a 140 °F pelo menos 35 % a mais em média, e cada uma leva a
tabela de 140 °F a menos de 9 % do gás a 200 °F em média, enquanto a tabela como está
tem 16 % a mais.

Uma tabela sem temperatura é usada como está em todas elas. Em um poço isso torna o óleo
leve demais e pobre demais em gás onde ele está mais frio que a sua amostra;
[`pressure_traverse`](../api/traverse.md) sinaliza isso quando a temperatura muda mais
de 10 K ao longo do tubo.

### Viscosidade

A viscosidade é construída em três etapas, cada uma com a sua própria escolha de
correlação: a viscosidade do óleo morto na temperatura, $\mu_{od}(T)$; o efeito do gás
em solução, $\mu_{os}(\mu_{od}, R_s)$; e, acima do ponto de bolha, o efeito da pressão,
$\mu_o(\mu_{os}, p, p_b)$.

O gás em solução torna o óleo menos viscoso. Por isso, acima do ponto de bolha, $\mu_o$
não fica acima da viscosidade que o mesmo óleo tem sem o seu gás nessa pressão,

$$\mu_{dead} = \mu_{od}\, e^{\alpha (p - p_{atm})} , \qquad
\alpha = 5.50318\times10^{-5} + 3.77163\times10^{-5}\, \mu_{od}^{0.278} ,$$

com $\mu_{od}$ em cP, as pressões em psi e $p_{atm}$ = 14,696 psia: a lei de Kouzel
(1965), como Fotias et al. (2022) a reproduzem. As correlações de $\mu_o$ foram
ajustadas a óleos com gás, e a de Vazquez e Beggs, uma potência de $p/p_b$, cresce sem
limite quando o gás tende a zero e $p_b$ à pressão atmosférica. Onde a correlação para o
gás em solução dá mais que $\mu_{od}$, como faz para um óleo muito pouco viscoso, o
limite é $\mu_{os}$.

### Massa específica

A massa específica do óleo decorre de um balanço de massa sobre um volume de óleo em
condições de tanque: a sua própria massa e a do gás dissolvido nele, no volume $B_o$
(Brill e Mukherjee 1999, Eqs. B-30 e B-31),

$$\rho_o = \frac{\rho_{w,sc}\,\gamma_o + \rho_{air,sc}\,R_s\,\gamma_{gd}}{B_o} ,$$

com a massa específica da água em condições padrão, $\rho_{w,sc}$ = 999,016 kg/m³, a do
ar como gás ideal, $\rho_{air,sc} = p_{sc} M_{air}/(R\,T_{sc})$ = 1,2229 kg/m³, e a
densidade relativa do gás dissolvido $\gamma_{gd}$.

## A densidade relativa do gás livre e do gás dissolvido

O gás livre é mais leve que o gás produzido, e o gás ainda em solução é mais pesado
(Brill e Mukherjee 1999, Seç. B.3.4; Brill e Beggs 1991, p. 2-28 a 2-29). Por unidade de
líquido produzido, o gás total é $G = (1 - f_w)\,R_p$, o gás em solução é
$G_d = (1 - f_w)\,R_s + f_w\,R_w$ e o gás livre é $G_f = G - G_d$. A densidade relativa
do gás dissolvido é lida na carta de Katz (1942), e a densidade relativa do gás livre
decorre do balanço de massa (Eq. B-35, aqui com o gás que a água mantém em solução):

$$\gamma_{gf} = \frac{G\,\gamma_g - G_d\,\gamma_{gd}}{G_f} .$$

Os livros limitam as duas densidades relativas: $\gamma_{gd} \ge \gamma_g$ (Eq. B-33) e
$\gamma_g \ge \gamma_{gf} \ge \gamma_{min}$ (Eq. B-34), em que $\gamma_{min}$ é a
densidade relativa do metano, 0,56, com os componentes não hidrocarbonetos do gás:
$\gamma_{min} = 0.56\,(1 - \sum y) + 0.967\,y_{N_2} + 1.52\,y_{CO_2} + 1.18\,y_{H_2S}$.
Um gás produzido mais leve que $\gamma_{min}$ é o seu próprio limite: o gás livre e o
dissolvido têm então a densidade relativa dele.

Nenhum dos dois livros limita $\gamma_{gd}$ por cima, e o valor da carta pode pedir um
gás livre mais leve que $\gamma_{min}$. Apenas elevar $\gamma_{gf}$ até o limite criaria
massa. Por isso o rodlift limita o gás dissolvido à maior densidade relativa para a qual
o balanço dá $\gamma_{gf} \ge \gamma_{min}$,

$$\gamma_{gd} \le \frac{G\,\gamma_g - \gamma_{min}\,G_f}{G_d} ,$$

de modo que as três condições valem juntas e a massa do gás é a do gás produzido em
qualquer pressão. Esse limite tende a $\gamma_g$ quando $R_s \to R_p$: a massa específica
do óleo é contínua no ponto de bolha. Onde não há gás livre, as duas densidades relativas
são $\gamma_g$. Quando o gás livre tende a nenhum, a sua densidade relativa é
$\gamma_{min}$ onde a da carta fica acima de $\gamma_g$, e $\gamma_g$ onde não fica: a
densidade relativa do gás de
[uma bomba que enche parcialmente](rod-pump.md#a-bomba-que-enche-parcialmente), onde
nenhum gás está livre na sua sucção.

## Água

- **Gás em solução.** $R_w$ é a solubilidade do metano em água pura de Culberson e
  McKetta (1951), corrigida para a salinidade com a carta de Dodson e Standing (1944);
  as duas cartas são interpoladas bilinearmente. A água não mantém em solução mais gás
  do que o óleo deixa: $R_w \le (1 - f_w)(R_p - R_s)/f_w$.
- **Fator volume-formação**, segundo Gould (1974), com $\Delta T = T - 60$ em °F e $p$
  em psia: $B_w = 1 + 1.2\times10^{-4}\,\Delta T + 10^{-6}\,\Delta T^2 - 3.33\times10^{-6}\,p$.
- **Viscosidade**, o ajuste de Brill e Beggs (1991) ao gráfico de Van Wingen (1950), em
  cP com $T$ em °F, multiplicado por um fator para os sólidos dissolvidos $S$
  (percentagem em peso):
  $\mu_w = \exp(1.003 - 1.479\times10^{-2}\,T + 1.982\times10^{-5}\,T^2)\,(1 + 0.5\,S/24)$.
  O ajuste é mantido no seu mínimo acima de 373 °F.
- **Salinidade** a partir da densidade relativa da água:
  $S = 100\,(\gamma_w - 1)/(0.66\,\gamma_w)$.
- **Massa específica**, como para o óleo:
  $\rho_w = (\rho_{w,sc}\,\gamma_w + \rho_{air,sc}\,R_w\,\gamma_{gd})/B_w$.

## O líquido de óleo e água

Onde um cálculo de escoamento precisa de um só líquido, a viscosidade e a tensão
superficial dele são misturadas com a fração de água $\lambda_w$ do líquido na pressão e
na temperatura:

- **Viscosidade.** Por padrão, a média em volume,
  $\mu_L = \mu_o (1 - \lambda_w) + \mu_w \lambda_w$. A opção `"woelflin"` é uma emulsão
  de água em óleo, $\mu_L = \mu_o\,v_r(\lambda_w)$ com a viscosidade relativa $v_r$ da
  curva de Woelflin (1942) para uma emulsão média até $\lambda_w$ = 0,6, o fim dos dados
  dele, e uma reta dali até a viscosidade da água.
- **Tensão superficial.** A do óleo contra o gás segundo Baker e Swerdloff (1956) e a da
  água segundo Hough, Rzasa e Wood (1951), em média por volume.

## As equações em código

Os balanços desta página podem ser conferidos com um resultado. Cada linha abaixo é a
diferença entre um campo do resultado e a sua equação:

```python
from rodlift.pvt import BlackOil

fluid = BlackOil(api=30.0, gas_sg=0.75, gor=90.0, water_cut=0.3)
p, T = 8.0e6, 350.0                       # Pa, K
s = fluid.properties(p, T)

R, M_AIR = 8.314462618, 28.97e-3          # J/(mol K), kg/mol
P_SC, T_SC = 101_325.0, (60.0 + 459.67) / 1.8
RHO_W, RHO_AIR = 999.016, P_SC * M_AIR / (R * T_SC)

s.gas_density - p * M_AIR * s.free_gas_sg / (s.z * R * T)        # kg/m³ (cerca de 0.0)
s.bg - P_SC / T_SC * s.z * T / p                                 # (cerca de 0.0)
s.oil_density - (RHO_W * fluid.oil_sg + RHO_AIR * s.rs * s.dissolved_gas_sg) / s.bo  # (cerca de 0.0)

# A massa do gás, livre e dissolvido, é a do gás produzido.
fw = fluid.water_cut
total = (1 - fw) * fluid.gor
dissolved = (1 - fw) * s.rs + fw * s.rw
free = total - dissolved
(free * s.free_gas_sg + dissolved * s.dissolved_gas_sg) / (total * fluid.gas_sg)  # (cerca de 1.000000)
```

## O que o modelo não faz

- É um modelo black-oil: a composição de cada fase não muda com a pressão além da
  densidade relativa do gás. Óleos voláteis e gases condensados precisam de um modelo
  composicional, que o rodlift não tem.
- O gás em solução na água tem a densidade relativa do gás em solução no óleo.
- $c_{dead}$ não muda com a pressão, como na norma de que ele vem; a
  [página da API](../api/black_oil.md) de `BlackOil.properties` diz o quanto isso se
  afasta em altas pressões.
- Uma correlação é um ajuste aos óleos dos seus autores. O rodlift reproduz cada uma
  como foi publicada. Onde a faixa publicada de uma correlação está programada, um
  estado fora dela é sinalizado (`CorrelationRangeWarning`); muitas correlações não têm
  essa verificação ([Escopo e limitações](../scope.md#propriedades-de-fluidos)), e o
  rodlift não pode dizer o quanto uma correlação se ajusta ao seu óleo. Dados medidos
  (`PVTTable`, as viscosidades medidas de `BlackOil`) têm precedência onde você os tem.

## Referências

- Baker, O. and Swerdloff, W. (1956). "Finding surface tension of hydrocarbon liquids."
  *Oil & Gas J.*, 54, 125.
- Brill, J.P. and Beggs, H.D. (1991). *Two-Phase Flow in Pipes*, 6th ed. University of
  Tulsa.
- Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in Wells*. SPE Monograph
  Vol. 17, Richardson, TX.
- Culberson, O.L. and McKetta, J.J. (1951). "Phase equilibria in hydrocarbon-water
  systems III: the solubility of methane in water at pressures to 10,000 psia."
  *Trans. AIME*, 192, 223-226.
- Dodson, C.R. and Standing, M.B. (1944). "Pressure-volume-temperature and solubility
  relations for natural-gas-water mixtures." *Drilling and Production Practice*, API.
- Dranchuk, P.M. and Abou-Kassem, J.H. (1975). "Calculation of Z factors for natural
  gases using equations of state." *J. Can. Pet. Technol.*, 14(3), 34-36.
- Fotias, S.P., Georgakopoulos, A. and Gaganis, V. (2022). "Workflows to optimally
  select undersaturated oil viscosity correlations for reservoir flow simulations."
  *Energies*, 15(24), 9320.
- Gould, T.L. (1974). "Vertical two-phase steam-water flow in geothermal wells."
  *J. Pet. Technol.*, 26(8), 833-842.
- Hough, E.W., Rzasa, M.J. and Wood, B.B. (1951). "Interfacial tensions at reservoir
  pressures and temperatures; apparatus and the water-methane system." *Trans. AIME*,
  192, 57-60.
- Katz, D.L. (1942). "Prediction of the shrinkage of crude oils." *Drilling and
  Production Practice*, API.
- Kay, W.B. (1936). "Density of hydrocarbon gases and vapors at high temperature and
  pressure." *Ind. Eng. Chem.*, 28(9), 1014-1019.
- Kouzel, B. (1965). "How pressure affects liquid viscosity." *Hydrocarbon Processing*,
  March 1965 (como reproduzido em Fotias et al. 2022).
- Lee, A.L., Gonzalez, M.H. and Eakin, B.E. (1966). "The viscosity of natural gases."
  *J. Pet. Technol.*, 18(8), 997-1000.
- Sage, B.H. (1931). "The determination of the solubility of natural gases in crude
  oils." Master's thesis, California Institute of Technology.
- Standing, M.B. (1977). *Volumetric and Phase Behavior of Oil Field Hydrocarbon
  Systems*. SPE, Dallas.
- Trube, A.S. (1957). "Compressibility of undersaturated hydrocarbon reservoir fluids."
  *Trans. AIME*, 210, 341-344.
- Van Wingen, N. (1950). "Viscosity of air, water, natural gas, crude oil and its
  associated gases at oil-field temperatures and pressures." *Secondary Recovery of Oil
  in the United States*, API, 127-132.
- Wichert, E. and Aziz, K. (1972). "Calculate Z's for sour gases." *Hydrocarbon
  Processing*, 51(5), 119-122.
- Woelflin, W. (1942). "The viscosity of crude-oil emulsions." *Drilling and Production
  Practice*, API, 148-153.

Os artigos das correlações do óleo estão listados na
[página da API do óleo](../api/oil.md).
