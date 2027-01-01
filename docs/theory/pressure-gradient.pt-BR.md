# Gradiente de pressão e perfil de pressão

Esta página diz como o rodlift calcula a pressão ao longo de um tubo ou de um poço: o
escoamento local a partir do fluido e das vazões, o gradiente de pressão, a temperatura
e o método numérico de [`pressure_traverse`](../api/traverse.md) com a sua exatidão. As
equações de cada correlação de gradiente estão nas
[páginas da API das correlações](../api/flow_correlations.md), e aquilo com que cada uma
foi conferida está na [situação da verificação](../verification.md).

## O escoamento local

Um perfil de pressão leva vazões constantes de óleo e de água em condições de tanque,
$q_o$ e $q_w$. Em uma pressão e uma temperatura, o [modelo de fluido](fluid-properties.md)
fornece os fatores volume-formação e o gás em solução, e os volumes que escoam ali são

$$q_L = q_o B_o + q_w B_w, \qquad
  q_g = \left[(R_p - R_s)\,q_o - R_w\,q_w\right] B_g ,$$

sendo o segundo nulo onde os líquidos retêm todo o gás. Com a área $A$ aberta ao
escoamento, as velocidades superficiais, a velocidade da mistura e a fração de líquido
do escoamento sem escorregamento são

$$v_{sL} = \frac{q_L}{A}, \qquad v_{sg} = \frac{q_g}{A}, \qquad
  v_m = v_{sL} + v_{sg}, \qquad \lambda_L = \frac{v_{sL}}{v_m} ,$$

e a massa específica e a viscosidade da mistura sem escorregamento são
$\rho_n = \rho_L \lambda_L + \rho_g (1 - \lambda_L)$ e
$\mu_n = \mu_L \lambda_L + \mu_g (1 - \lambda_L)$.

O líquido é um só fluido para as correlações gás-líquido. A sua viscosidade e a sua
tensão superficial são misturadas com a fração de água do líquido,
$\lambda_w = q_w B_w / q_L$
([o líquido de óleo e água](fluid-properties.md#o-liquido-de-oleo-e-agua)), e a sua massa
específica é

$$\rho_L = \rho_o\,(1 - H_w) + \rho_w\,H_w ,$$

em que o holdup de água do líquido $H_w$ é $\lambda_w$ por padrão. As opções
`"guzhov_litvinov"` e `"mukhopadhyay"` deixam a água escorregar no óleo, de modo que
$H_w$ difere de $\lambda_w$.

Em um anular, o diâmetro das correlações é o diâmetro hidráulico, a diferença entre os
dois diâmetros, com a área entre eles. Essa é a maneira usual de aplicar correlações de
tubos a um anular, e ela deixa de fora o que é particular a um anular; só o escoamento
laminar de uma fase tem aqui a sua própria solução (veja
[fator de atrito](#fator-de-atrito)).

## O gradiente

O rodlift informa um gradiente como a pressão perdida por unidade de comprimento no
sentido do escoamento, $-dp/dL$ em Pa/m, em três parcelas:

$$-\frac{dp}{dL} = \left(\frac{dp}{dL}\right)_{el} + \left(\frac{dp}{dL}\right)_{f} +
                   \left(\frac{dp}{dL}\right)_{acc} .$$

A parcela de elevação é positiva onde o escoamento sobe, e a parcela de atrito sempre se
opõe ao escoamento. A inclinação $\theta$ é medida a partir da horizontal no sentido do
escoamento, de $-\pi/2$ (vertical, para baixo) a $+\pi/2$ (vertical, para cima).

### Uma fase

Onde a fração de líquido $\lambda_L$ é 0,999 ou mais o escoamento é de líquido, e onde
ela é 0,001 ou menos ele é de gás, qualquer que seja a correlação escolhida. Com a massa
específica $\rho$, a velocidade $v$, o fator de atrito de Moody $f$ e o diâmetro $d$,

$$\left(\frac{dp}{dL}\right)_{el} = \rho\,g \sin\theta, \qquad
  \left(\frac{dp}{dL}\right)_{f} = \frac{f\,\rho\,v^2}{2\,d} .$$

Para o líquido, $\rho$, $v$ e a viscosidade são os do líquido, e a parcela de aceleração
é nula. Para o gás, o gás e os traços de líquido que ele carrega são um só fluido sem
escorregamento: $\rho = \rho_n$ e $v = v_m$, de modo que a massa do líquido não se
perde, com a viscosidade do gás. Um gás se expande à medida que a sua pressão cai, e a
parcela de aceleração vem do grupo de energia cinética $E_k$:

$$E_k = \frac{\rho_n\,v_m\,v_{sg}}{p}, \qquad
  -\frac{dp}{dL} = \frac{(dp/dL)_{el} + (dp/dL)_{f}}{1 - E_k} .$$

### Gás e líquido

Entre esses dois limites o gradiente é o da correlação escolhida. Cada uma tem o seu
próprio holdup de líquido $H_L$, a fração do tubo que o líquido ocupa, que é maior que
$\lambda_L$ quando o gás anda mais depressa que o líquido; o seu próprio termo de
atrito; e o seu próprio tratamento da aceleração. Os métodos, e as inclinações para as
quais foram desenvolvidos:

| Desenvolvidos para | Métodos |
|---|---|
| Escoamento ascendente em poços (45° a 90°) | `poettmann_carpenter`, `baxendell_thomas`, `fancher_brown`, `hagedorn_brown`, `hagedorn_brown_modified`, `orkiszewski`, `orkiszewski_modified`, `duns_ros`, `chierici`, `aziz_govier_fogarasi`, `hasan_kabir` |
| Escoamento ascendente, inclinado e vertical (0° a 90°) | `pearson` |
| Qualquer inclinação (−90° a 90°) | `beggs_brill`, `beggs_brill_palmer`, `mukherjee_brill` |
| Dutos (0° a 45°) | `dukler`, `dukler_eaton`, `dukler_hughmark`, `dukler_minami`, `eaton`, `lockhart_martinelli`, `olujic`, `yocum`, `oliemans` |
| Dutos a até 9° da horizontal, não de gás úmido | `guzhov` |

Um perfil de pressão que usa um método em uma inclinação fora da sua faixa diz isso uma
só vez, com um `CorrelationRangeWarning`. As faixas são as de
[`correlation_limits`](../api/flow_correlations.md).

### Escoamento crítico

Quando $E_k$ se aproxima de 1 o gradiente cresce sem limite: a mistura atinge a
velocidade em que uma variação de pressão não se propaga mais para montante, e um
escoamento assim não pode existir ao longo de um tubo. $E_k$ é limitado a 0,95, e um
gradiente calculado nesse limite é sinalizado (`critical_flow`). Ele não é uma previsão
da correlação, e um perfil de pressão é interrompido ali com o status
`"critical_flow"`.

### Fator de atrito

O fator de atrito de Moody $f$ é uma função do número de Reynolds $Re$ e da rugosidade
relativa $\varepsilon/d$ ([`moody_friction_factor`](../api/flow_friction.md)):

- **Escoamento laminar**, até $Re$ = 2.100: $f = 64/Re$. Em um anular $f = 4F/Re$ com o
  número de Reynolds no diâmetro hidráulico, em que $F$ vem da solução exata do
  escoamento laminar entre dois cilindros, com o mesmo eixo ou não
  ([`annulus_friction_geometry`](../api/flow_friction.md)); $F$ = 16 para um tubo.
- **Escoamento turbulento**: a equação de Colebrook (1939),

    $$\frac{1}{\sqrt{f}} = -2 \log_{10}\!\left(\frac{\varepsilon/d}{3.7} +
                            \frac{2.51}{Re\,\sqrt{f}}\right) ,$$

    resolvida pelo método de Newton para $1/\sqrt{f}$ até que o passo seja menor que
    $10^{-13}$ do valor.

- **Paredes muito rugosas**, $\varepsilon/d \ge 0.05$: a extensão de Duns e Ros (1963),
  $f = 4\left[\left(4 \log_{10}(0.27\,\varepsilon/d)\right)^{-2} +
  0.067\,(\varepsilon/d)^{1.73}\right]$.

Algumas correlações prescrevem um fator de atrito próprio, que as suas páginas da API
fornecem.

## Temperatura

As propriedades do fluido precisam de uma temperatura em cada ponto. Há três maneiras de
fornecê-la.

**O meio.** Por padrão o fluido está à temperatura do meio que o cerca, que vai da
temperatura dada na entrada à da saída: linearmente com a elevação em um poço, um
gradiente geotérmico (Brill e Mukherjee 1999, Eq. 2.104), e linearmente com a distância
ao longo de um tubo horizontal ou de uma linha em terreno acidentado. Um tubo é tomado
por um poço quando o seu desnível entre as extremidades é pelo menos a metade da altura
que ele percorre, subindo e descendo.

**Uma distância de relaxação.** Com `temperature_model="shiu_beggs"` o fluido de um poço
entra à temperatura do meio e depois fica atrasado em relação a ele. Em cada trecho
reto, com a distância $s$ desde a entrada, o início do trecho $s_0$, a temperatura do
meio $T_e$ e a taxa $g_T$ com que ela cai ao longo do trecho (o gradiente geotérmico
vezes $\sin\theta$; Brill e Mukherjee 1999, Eq. 2.113), a solução de Ramey (1962) é
(Shiu e Beggs 1980, Eq. 2)

$$T(s) = T_e(s) + A\,g_T + \left[T(s_0) - T_e(s_0) - A\,g_T\right] e^{-(s - s_0)/A} .$$

A distância de relaxação $A$ é a correlação de Shiu e Beggs (1980, Tabela 2), em ft com
a vazão mássica $w$ em lbm/s, o diâmetro $d$ em polegadas, a pressão na cabeça do poço
$p_{wh}$ em psig e a massa específica do líquido em condições de tanque $\rho_L$ em
lbm/ft³:

$$A = 0.0063\,w^{0.4882}\,d^{-0.3476}\,p_{wh}^{0.2219}\,
      {}^\circ\mathrm{API}^{0.2519}\,\gamma_g^{4.7240}\,\rho_L^{2.9150} ,$$

ou, sem a pressão na cabeça do poço,
$A = 0.0149\,w^{0.5253}\,d^{-0.2904}\,{}^\circ\mathrm{API}^{0.2608}\,\gamma_g^{4.4146}\,
\rho_L^{2.9303}$. Cada trecho tem o seu próprio $A$, a partir do seu diâmetro.

**Um perfil seu.** Uma função da distância desde a entrada, por exemplo um perfil de
temperatura medido, substitui os dois.

Nos três casos a temperatura não depende da pressão que está sendo calculada: o perfil
de pressão resolve apenas a pressão. Não há balanço de energia do fluido e, portanto,
não há resfriamento de um gás que se expande.

## O perfil de pressão

### Um segmento

A pressão é conhecida em uma extremidade do tubo, e a marcha parte dali, no sentido do
escoamento ou contra ele. Em um segmento de comprimento $\Delta L$ a variação de pressão
é o gradiente no meio do segmento vezes o seu comprimento, e o gradiente depende da
pressão ali. Com a pressão $p_0$ no início do segmento e a temperatura $\bar{T}$ no seu
meio, a variação de pressão $\Delta p$ resolve

$$\Delta p = g(\Delta p) = \left(-\frac{dp}{dL}\right)_{\,\bar{p},\,\bar{T}} \Delta L,
  \qquad \bar{p} = p_0 \mp \tfrac{1}{2}\,\Delta p ,$$

com o sinal de menos quando a marcha segue o escoamento. Essa é a iteração em um
segmento de Brill e Mukherjee (1999, cap. 1), protegida contra os casos em que a
substituição simples falha:

1. A primeira estimativa é o gradiente do último segmento (0,2 psi/ft no início), e a
   primeira atualização é a substituição $\Delta p \leftarrow g(\Delta p)$.
2. As atualizações seguintes são passos de secante em
   $h(\Delta p) = g(\Delta p) - \Delta p$, limitados a oito vezes $|h|$ além da última
   tentativa.
3. Depois que $h$ foi visto com os dois sinais, a raiz está cercada por um intervalo: um
   passo que sairia do intervalo, ou que segue uma tentativa que não reduziu $|h|$ à
   metade, é uma bisseção.
4. Uma tentativa que não reduziu $|h|$ antes de haver um intervalo é seguida pela
   atualização amortecida
   $\Delta p \leftarrow \tfrac{1}{2}\left(g(\Delta p) + \Delta p\right)$.

O segmento está resolvido quando $|h| \le 10^{-6}\,|\Delta p|$ (`tolerance`); quando o
perfil de pressão escolhe os seus passos, até `error_tolerance` onde esta é menor, mas
não abaixo de $10^{-8}$. Se o intervalo se fecha até essa largura enquanto $|h|$
continua grande, $g$ salta por cima da solução, como pode acontecer onde o regime de
escoamento muda dentro do segmento, e não há variação de pressão que satisfaça a
equação. O segmento termina então onde a pressão no seu meio é a do salto, e o salto de
$h$ através do intervalo, o salto do gradiente vezes o comprimento do segmento, é o erro
que isso pode causar na sua variação de pressão. Com segmentos iguais, o segmento é
mantido quando esse erro está dentro do permitido, `error_tolerance` da pressão, e o
resultado diz onde estão esses segmentos em `diagnostics`; senão, ele é informado como
`"not_converged"`. Com passos escolhidos, quem o julga é a estimativa do erro do passo.

### Os passos

A regra do ponto médio é de segunda ordem onde o gradiente é suave: dividir os segmentos
ao meio divide por quatro o erro da pressão final. Através de um salto do gradiente, em
uma mudança de regime de escoamento, ela é apenas de primeira ordem, onde quer que o
salto caia dentro de um segmento, e com segmentos iguais a pressão final varia então em
pequenos degraus quando a vazão ou a pressão inicial desloca o salto de um segmento para
o seguinte.

Por isso, por padrão, o perfil de pressão escolhe os seus passos. Cada passo é resolvido
uma vez inteiro, e de novo como duas metades, que são o resultado. O seu erro é estimado
como

$$e = \frac{|p_{2} - p_{1}|}{3} +
    \frac{\Delta L}{4}\cdot\frac{3}{2}\left(\left|g_a - \left[g_0 + \tfrac{1}{3}(g_b - g_0)\right]\right| +
    \left|g_b - \left[g_a + \tfrac{2}{3}(g_1 - g_a)\right]\right|\right) + r_a + r_b ,$$

em que $p_1$ e $p_2$ são as pressões finais do passo inteiro e das duas metades; $g_0$,
$g_a$, $g_b$ e $g_1$ são os gradientes de atrito e de elevação no início, nos meios das
duas metades e no fim do passo; e $r_a$, $r_b$ são o que o método de solução do segmento
deixou de $|h|$ nas duas metades. O primeiro termo é a estimativa usual para um método
de segunda ordem. O segundo mede quanto os quatro gradientes se afastam de uma reta: é o
tamanho de um salto dentro do passo, onde quer que ele esteja, vezes um quarto do passo.
Ele está ali porque um passo longo pode se assentar do outro lado de uma mudança de
regime e, mesmo assim, concordar com as suas metades.

Onde o gradiente de cada lado de um salto leva a pressão de volta através dele, a
pressão do tubo fica na do salto, que se desloca ao longo do tubo com a temperatura e a
elevação: em um poço de 400 m, de 68 a 337 m ao longo da fronteira entre o escoamento
segregado e o intermitente de Beggs e Brill. O passo inteiro e as suas metades terminam
então todos no salto, os seus gradientes alternam entre os dois lados dele, e o que o
método de solução deixou de $|h|$ é de novo o salto: nenhum dos dois é um erro de uma
pressão que o próprio salto fixa. O erro de um passo assim é só o primeiro termo, que
mede quão bem o passo segue a pressão do salto, e o resultado diz onde em
`diagnostics`. A pressão fica no salto enquanto ele se desloca ao longo do tubo a uma
taxa entre os gradientes dos seus dois lados, e sai dele onde a taxa sai dessa faixa.
Cada um dos três segmentos só vê isso no seu meio; por isso, um passo só é tomado como
um que segue o salto se o salto ainda mantém a pressão no fim do passo: uma parábola
pelas pressões do salto nos meios dos três segmentos dá a pressão do salto ali e a taxa
com que ele se desloca, e o gradiente é avaliado dos dois lados dessa pressão. O erro de
um passo em cujo fim a pressão já saiu do salto é estimado pelos dois termos, e o passo
é encurtado até terminar perto de onde a pressão sai.

Um passo é aceito quando $e \le \epsilon\,\min(p_0, p_{end})$, com $\epsilon$ =
`error_tolerance` ($10^{-4}$ por padrão). O passo seguinte, e um passo que é tentado de
novo, tem o comprimento

$$\Delta L_{new} = 0.9 \left(\frac{\epsilon\,p}{e}\right)^{1/3} \Delta L ,$$

que cresce no máximo quatro vezes depois de um passo aceito e encolhe para entre um
décimo e a metade depois de um passo recusado. O primeiro passo de um trecho do tubo é
um dezesseis avos do seu comprimento, nenhum passo abrange dois trechos, e nenhum passo
é mais curto que $10^{-8}$ do tubo. Os passos encolhem até centímetros onde o tubo
atravessa uma mudança de regime de escoamento e voltam a crescer depois dela.
`error_tolerance` é no mínimo $10^{-12}$: abaixo disso, o erro de um passo se aproxima do
arredondamento da pressão em dupla precisão.

Um perfil de pressão que escolhe os seus passos avalia o gradiente no máximo 100.000
vezes, e mais 1.000 para cada trecho do tubo; um passo custa três soluções de um
segmento, de algumas avaliações cada. Nesse limite, ele marcha o resto do tubo em
segmentos iguais, de no máximo um dezesseis avos de um trecho, sem uma estimativa do seu
erro, e o diz com um aviso; o status é `"not_converged"` e `pressure_error` é NaN. Em
5.643 perfis de pressão aleatórios com passos escolhidos, com todas as correlações, o
máximo foi de 11.654 avaliações.

Ele faz o mesmo depois de 20 passos mantidos, no menor passo, com uma estimativa de erro
acima da que `error_tolerance` permite. O resultado é `"not_converged"` desde o primeiro
deles, e onde o menor passo é longo demais em toda parte, como em uma vazão que nenhum
tubo conduz, outros milhares não mudam nada disso. Em 3.800 perfis de pressão aleatórios
de poços comuns, nenhum manteve mais de dois.

`segments=n` pede segmentos iguais, para nós em posições fixas: exatamente `n`, ao
menos um em cada seção do tubo, o restante repartido entre as seções na proporção dos
seus comprimentos (pelos maiores restos), e iguais dentro de uma seção.

### Onde um perfil de pressão para

Um passo que não pode ser resolvido é dividido ao meio antes que o perfil de pressão
desista, de modo que ele para onde o tubo não permite o escoamento e não onde um passo
longo foi longe demais. O resultado contém então a parte calculada até ali e um status
diferente de `"ok"`:

| Status | Significado |
|---|---|
| `"below_atmospheric"` | a pressão cairia abaixo de uma atmosfera padrão antes do fim, ou abaixo da pressão inicial onde ela é menor |
| `"critical_flow"` | o grupo de energia cinética atingiu o seu limite |
| `"out_of_correlation_domain"` | a correlação, ou o modelo de fluido, não tem valor em um estado da marcha |
| `"not_converged"` | um segmento, ou a estimativa do erro no menor passo, não atingiu a sua tolerância; um salto dentro de um segmento igual pode causar mais erro do que `error_tolerance` permite; ou o perfil de pressão atingiu o seu limite de trabalho |

### Exatidão

`pressure_error` do resultado é a soma das estimativas dos passos. É uma estimativa e
não um limite superior: em 887 poços aleatórios, com todas as correlações, o erro da
pressão final foi 0,18 dela na mediana e ficou acima dela em dois poços, em até 18 %.
Com a tolerância padrão, a pressão final de um poço de 2.000 m fica tipicamente a 1 ou
2 kPa do valor convergido. Onde a pressão segue um salto, os erros dos passos não se
somam, já que o salto fixa a pressão de novo a cada passo, e a soma exagera o erro: no
poço de 400 m acima ela é de 1.469 Pa, e a pressão final fica a 32 Pa da de uma
tolerância mil vezes menor.

Esse é o erro do método numérico. O erro do resultado em relação a uma pressão medida é
o da correlação e o das propriedades do fluido, que é muito maior, e difere de uma
correlação para outra no mesmo poço:

```python
from rodlift import units
from rodlift.pvt import BlackOil
from rodlift.traverse import Pipe, pressure_traverse

well = Pipe.vertical_well(depth=2000.0, diameter=0.062)  # m
fluid = BlackOil(api=32.0, gas_sg=0.75, gor=80.0, water_cut=0.3)
case = dict(
    liquid_rate=300 / 86400, pressure=1.5e6, start="outlet",
    inlet_temperature=units.degc_to_k(80), outlet_temperature=units.degc_to_k(30),
)
hb = pressure_traverse(well, fluid, method="hagedorn_brown_modified", **case)
bb = pressure_traverse(well, fluid, method="beggs_brill", **case)
hb.end_pressure / 1e6            # MPa no fundo (cerca de 14.4)
bb.end_pressure / 1e6            # MPa (cerca de 15.3)
hb.pressure_error / 1e3          # kPa, a estimativa do erro numérico (cerca de 5.4)
```

[Escopo e limitações](../scope.md) compara dez dos métodos com dois conjuntos publicados
de poços medidos, em *O método padrão para poços*.

### Um duto em terreno acidentado

Um duto que é horizontal em média não recupera nas suas descidas a coluna de líquido que
ele gasta nas suas subidas. `flanigan_rise`, a soma das subidas $\sum h$ de uma linha de
comprimento $L$, soma o termo de Flanigan (1958) ao gradiente de elevação de cada
segmento horizontal com gás e líquido:

$$\left(\frac{dp}{dL}\right)_{el} = F_E\,\rho_L\,g\,\frac{\sum h}{L}, \qquad
  F_E = \frac{1}{1 + 0.3264\,v_{sg}^{1.006}} \quad (v_{sg} \text{ em ft/s}) .$$

## O que o modelo não faz

- O escoamento é de regime permanente. As golfadas no tempo, a partida e o fechamento
  do poço ficam fora dele.
- A temperatura é dada ou segue o meio; não há balanço de energia.
- O padrão de escoamento de uma correlação vem do mapa dela, traçado para tubos. Em um
  anular, só o diâmetro hidráulico representa a geometria.
- Uma correlação é um ajuste aos tubos, aos fluidos e às vazões dos seus autores.
  [Escopo e limitações](../scope.md) diz mais sobre os limites.

## Referências

- Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in Wells*. SPE Monograph
  Vol. 17, Richardson, TX.
- Colebrook, C.F. (1939). "Turbulent flow in pipes, with particular reference to the
  transition region between the smooth and rough pipe laws." *J. Inst. Civil Eng.*,
  11(4), 133-156.
- Duns, H. Jr. and Ros, N.C.J. (1963). "Vertical flow of gas and liquid mixtures in
  wells." *Proc. 6th World Petroleum Congress*, Frankfurt, 451-465.
- Flanigan, O. (1958). "Effect of uphill flow on pressure drop in design of two-phase
  gathering systems." *Oil & Gas J.*, 56(10), 132-141.
- Ramey, H.J. Jr. (1962). "Wellbore heat transmission." *J. Pet. Technol.*, 14(4),
  427-435.
- Shiu, K.C. and Beggs, H.D. (1980). "Predicting temperatures in flowing oil wells."
  *J. Energy Resour. Technol.*, 102(1), 2-11.

Os artigos das correlações de gradiente estão listados nas suas
[páginas da API](../api/flow_correlations.md).
