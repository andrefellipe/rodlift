# Curva de influxo e análise nodal

Esta página apresenta as curvas de desempenho do influxo de
[`rodlift.inflow`](../api/inflow.md) e como [`rodlift.nodal`](../api/nodal.md) encontra
a vazão em que um poço trabalha: a de um poço surgente, com o
[perfil de pressão](pressure-gradient.md) da sua coluna de produção, e a de um poço com
bombeio mecânico, com a [simulação da sua bomba](rod-pump.md).

## Desempenho do influxo

Uma curva de desempenho do influxo (IPR) fornece a vazão em condições de tanque $q$ que
o reservatório entrega a uma pressão de fluxo no fundo do poço $p_{wf}$, para uma
pressão média do reservatório $p_r$. As curvas publicadas são escritas com razões de
pressões e de vazões, de modo que não dependem das unidades. Abaixo, $x = p_{wf}/p_r$.

### Índice de produtividade constante

Para um líquido de uma só fase (acima do ponto de bolha, ou água), a vazão é
proporcional ao diferencial de pressão:

$$q = J\,(p_r - p_{wf}) .$$

Para o escoamento radial permanente, a lei de Darcy fornece o índice de produtividade a
partir das propriedades do reservatório
([`radial_productivity_index`](../api/inflow.md)), em unidades SI:

$$J = \frac{2\pi\,k\,h}{\mu\,B\left[\ln(r_e/r_w) + s\right]} ,$$

com a permeabilidade $k$, a espessura líquida $h$, a viscosidade $\mu$ e o fator
volume-formação $B$ do líquido, os raios da área de drenagem e do poço, e o fator de
película $s$.

### Curva de Vogel e eficiência de fluxo de Standing

Abaixo do ponto de bolha o gás sai de solução no reservatório, e a vazão cresce cada vez
menos com o diferencial de pressão. Para reservatórios com mecanismo de gás em solução,
Vogel (1968) apresentou a curva

$$\frac{q}{q_{max}} = V(x) = 1 - 0.2\,x - 0.8\,x^2 .$$

Standing (1970) a estendeu a poços danificados e estimulados com a eficiência de fluxo
$FE$, a razão entre o diferencial de pressão ideal e o real: o poço produz como um poço
sem dano na pressão $p_r - FE\,(p_r - p_{wf})$,

$$q = q_{max}^{FE=1}\;V(x'), \qquad x' = 1 - FE\,(1 - x) .$$

Para $FE > 1$ e pressões abaixo de $p_r\,(1 - 1/FE)$, $x'$ seria negativo e as curvas de
Standing não têm valores. A vazão é mantida no seu máximo ali, e um teste de produção
nessa zona, que não consegue posicionar a curva, recebe um aviso.

### Equação de Fetkovich

Fetkovich (1973) aplicou a poços de óleo a equação de contrapressão dos poços de gás:

$$q = C\left(p_r^2 - p_{wf}^2\right)^n = q_{max}\left(1 - x^2\right)^n .$$

Um teste fornece $q_{max}$ para um expoente escolhido. Dois ou mais fornecem os dois,
por mínimos quadrados na reta de $\ln q$ em função de $\ln(p_r^2 - p_{wf}^2)$.

### A curva composta

Para um reservatório acima do ponto de bolha $p_b$ cuja pressão de fluxo é rebaixada
abaixo dele, e para óleo com água, `CompositeIPR` é a curva composta de Brown como
Takacs (2015, Eqs. 2.53 a 2.60) a apresenta, para a vazão de líquido $q$, com a fração
de água $f_w$ e $f_o = 1 - f_w$:

- até $q_b = J\,(p_r - p_b)$, e para a água sozinha, a reta
  $p_{wf} = p_r - q/J$;
- de $q_b$ até a vazão máxima da curva do óleo, $q_{o,max} = q_b + J\,p_b/1.8$, a
  reta e a curva de Vogel abaixo do ponto de bolha, ponderadas pela fração de água:

    $$p_{wf} = f_w\left(p_r - \frac{q}{J}\right) +
      f_o\,\frac{p_b}{8}\left[-1 + \sqrt{81 - 80\,\frac{q - q_b}{q_{o,max} - q_b}}\,\right] ;$$

- além de $q_{o,max}$, uma reta que desce até $p_{wf} = 0$.

O fator 1,8 torna a inclinação da curva de Vogel no ponto de bolha igual à da reta, e a
expressão entre colchetes é a curva de Vogel resolvida para a pressão.

**A inclinação do último trecho** é a da curva onde ela termina, $(f_w + 9\,f_o)/J$,
de modo que a inclinação da curva composta não tem salto ali. A Eq. 2.59 de Takacs toma
a mesma inclinação numericamente, como a secante da curva no último 0,1 % de
$q_{o,max}$, que é 2 % menor no seu Exemplo 2.15 e tanto menor quanto mais a pressão do
reservatório está acima do ponto de bolha.

Sem água, a curva é a combinação usual de um índice de produtividade constante com a
curva de Vogel. Com a pressão do reservatório abaixo do ponto de bolha, $p_b$ é
substituído por $p_r$. Um teste abaixo do ponto de bolha posiciona a curva por bisseção
em $J$.

### Três fases

Wiggins (1994) apresenta uma curva para o óleo e uma para a água de um poço que produz
óleo, água e gás:

$$\frac{q_o}{q_{o,max}} = 1 - 0.52\,x - 0.48\,x^2, \qquad
  \frac{q_w}{q_{w,max}} = 1 - 0.72\,x - 0.28\,x^2 .$$

## Análise nodal

O sistema de produção é dividido em um nó. A montante, o reservatório entrega uma vazão
na pressão do nó; a jusante, o poço precisa de uma pressão no nó para levar essa vazão
até a superfície. O poço trabalha onde os dois coincidem (Mach, Proaño e Brown 1979;
Brown e Lea 1985).

### Um poço surgente

O nó é o fundo do poço. A curva de influxo é $p_{wf}(q)$ da relação de influxo, e a
curva de pressão requerida é a pressão de fundo de um perfil de pressão calculado coluna
de produção abaixo a partir da pressão na cabeça do poço
([`tubing_outflow`](../api/nodal.md)), que não tem valor onde o perfil não consegue
chegar ao fundo.

[`operating_point`](../api/nodal.md) procura a vazão em que a diferença
$g(q) = p_{inflow}(q) - p_{outflow}(q)$ muda de sinal:

1. $g$ é calculada em 40 vazões (por padrão) até a vazão máxima da curva de influxo.
2. O cruzamento de **maior vazão** em que $g$ passa de positiva a negativa é refinado
   por bisseção, até uma tolerância relativa de $10^{-6}$ na vazão. Uma curva de pressão
   requerida que primeiro cai e depois sobe com a vazão pode cortar a curva de influxo
   duas vezes, e só a vazão mais alta é um ponto de operação estável: ali, uma vazão um
   pouco maior precisa de mais pressão do que o reservatório fornece, e volta a cair. Se
   $g$ volta a ser positiva na vazão máxima, esse é um segundo estado estável: o
   cruzamento é devolvido, e um diagnóstico do resultado cita o segundo.
3. Sem um cruzamento assim, um poço cuja $g$ é positiva na vazão máxima produz essa
   vazão quando surge: `"inflow_above_outflow"`, ou `"ok"` se as curvas se encontram
   ali. Em vazões menores $g$ pode ser negativa, como em um poço que precisa ser
   descarregado antes de surgir.
4. Se a curva de pressão requerida fica acima da curva de influxo em todas as vazões,
   vazões menores são tentadas, dividindo a primeira pela metade vinte vezes, antes que
   o poço seja dado como não surgente. Uma curva de pressão requerida que não tem valor
   em nenhuma dessas vazões é `"outflow_undefined"`.

Uma mudança de sinal nem sempre é uma interseção. O resultado só é `"ok"` se as duas
curvas coincidem, nas duas extremidades do último intervalo da bisseção, dentro de 100
vezes a tolerância vezes a pressão do reservatório (0,01 % dela por padrão). Caso
contrário, o status diz o que foi encontrado: a curva de pressão requerida termina
abaixo da curva de influxo (`"outflow_undefined"`), uma das curvas salta
(`"discontinuous"`), a curva de influxo fica acima da curva de pressão requerida na
vazão máxima (`"inflow_above_outflow"`), ou a curva de pressão requerida fica acima da
curva de influxo em todas as vazões (`"no_flow"`).

O que a curva de pressão requerida informou nas vazões da busca está em `diagnostics` do
resultado, cada texto uma só vez: um perfil de pressão que parou, um estado fora da
faixa de uma correlação, uma vazão máxima do influxo em que só o líquido escoaria a
100 m/s ou mais. Eles dizem por que uma busca não encontrou um cruzamento. Nenhum deles
é emitido como aviso, também onde dizem respeito à vazão retornada.

A tolerância é de pelo menos $2.2 \times 10^{-16}$, a distância de 1 ao número seguinte
em precisão dupla: duas vazões que um computador distingue estão a $1.1 \times 10^{-16}$
a $2.2 \times 10^{-16}$ do seu tamanho uma da outra, e o intervalo de uma bisseção não
se fecha abaixo disso. Assim a busca tem um limite de trabalho: a curva de pressão
requerida é calculada nas vazões do passo 1 e em no máximo 75 outras, as 20 do passo 4 e
os passos de uma bisseção. Os menores números da precisão dupla ficam a uma distância
fixa um do outro, $5 \times 10^{-324}$, e a tolerância de uma vazão abaixo de
$2.5 \times 10^{-318}$ m³/s (por padrão) é menos da metade disso, o que um computador
guarda como zero: ali a bisseção termina em duas vazões vizinhas, um diagnóstico do
resultado as cita, e o status segue a mesma regra.

### Um poço com bombeio mecânico

O nó é a sucção da bomba, como em Schmidt e Doty (1989). A uma pressão de sucção $p$:

- o reservatório fornece $q_{inflow}(p + \Delta p)$, com a pressão $\Delta p$ do
  fluido entre a sucção da bomba e os canhoneados;
- a bomba entrega o líquido em condições de tanque do fluido que ela admite ao longo do
  seu curso efetivo, obtido de uma [simulação](rod-pump.md#a-bomba) nessa pressão de
  sucção, descontado o escorregamento.

A vazão entregue pela bomba sobe com a pressão de sucção, e a fornecida pelo
reservatório cai. [`rod_pump_operating_point`](../api/nodal.md) encontra a pressão de
sucção em que elas coincidem por bisseção entre a menor pressão de sucção permitida e a
do poço estático, $p_r - \Delta p$, até uma tolerância relativa de $10^{-3}$ na vazão.
Cada passo da bisseção é uma simulação da bomba.

**Escorregamento.** O líquido que escorrega pelo pistão no curso ascendente volta para a
camisa e ocupa parte dela no lugar do fluido do poço. O volume $V$ que a bomba admite
por unidade de tempo é dividido entre os dois (Takacs 2015, Eq. 4.91), e o líquido
entregue cai na proporção do volume que resta para o fluido do poço:

$$q = q_{pump}\,\max\!\left(1 - \frac{q_{slip}}{V},\; 0\right) .$$

Com gás livre na sucção, um volume de escorregamento toma o lugar desse volume de gás e
líquido juntos, de modo que o líquido entregue cai menos do que o escorregamento.

O escorregamento de cada simulação é o do método escolhido
([`plunger_slippage`](../api/rodpump.md)) sob a diferença de pressão no seu pistão, a
pressão de descarga menos a pressão de sucção tentada. Um método que usa a velocidade de
bombeio recebe a do movimento. O laminar recebe também o curso do pistão na camisa nessa
simulação, para o arrasto do pistão em movimento.

**Um poço em pump-off.** Uma bomba que poderia elevar mais do que o reservatório fornece
na menor pressão de sucção permitida não tem esse equilíbrio. O poço produz então o que
o reservatório fornece nessa pressão, e a bomba
[enche parcialmente](rod-pump.md#a-bomba-que-enche-parcialmente): o resto do que ela
admite é gás na pressão de sucção. A bomba que enche entrega essa vazão ou mais, e uma
bomba sem fluido do poço no que ela admite não entrega nada. Uma segunda bisseção, no
enchimento nessa pressão de sucção, encontra um enchimento em que a vazão entregue é
igual à fornecida, e a bomba do resultado é a simulação com esse enchimento. A vazão
entregue não precisa cair com o enchimento a cada passo, de modo que mais de um
enchimento pode equilibrar o reservatório, e a busca devolve um deles. O escorregamento
é dividido com o fluido do poço como em uma bomba que enche.

O gás é tomado na pressão de sucção em qualquer quantidade: não há balanço de gás do
anular. Ele sobe pela coluna de produção com o fluido e a deixa mais leve: pouco onde o
nível do poço está na bomba, com uma pressão de sucção de alguns bar, e muito onde foi
pedida uma menor pressão de sucção de vários megapascals, já que o gás que enche um
volume é aproximadamente proporcional à sua pressão. O enchimento que entregaria a
vazão fornecida pode então deixar a pressão de descarga da bomba igual à sua pressão de
sucção ou abaixo dela. O poço surgiria através da bomba, o que o simulador não modela: o
ponto não tem enchimento, e um aviso diz isso. Um reservatório que fornece muito pouco
chega ao mesmo por outro caminho: com o enchimento que entregaria tão pouco, quase nenhum
líquido escoa na coluna de produção, e o seu perfil de pressão a trata como
[gás que carrega o seu líquido](rod-pump.md#a-bomba-que-enche-parcialmente), com a
pressão de uma coluna de gás acima da bomba. Em um poço com 4 MPa na menor pressão de
sucção e 1 MPa na cabeça do poço, cuja bomba entrega 40 m³/d quando enche, um
reservatório que fornece 0,12 m³/d tem um enchimento, 0,0040, e um que fornece
0,10 m³/d não tem nenhum.

O ponto não tem enchimento em mais três casos, cada um com o seu aviso. A vazão entregue
pode saltar por cima da fornecida entre dois enchimentos vizinhos. O simulador pode não
ter uma simulação da bomba com um enchimento, como com uma correlação da coluna de
produção que não tem valor para tanto gás: um enchimento assim conta como um em que a
bomba entrega menos do que a vazão fornecida, e a busca continua acima dele; se ela
termina junto aos enchimentos recusados, a bomba devolvida é a de logo acima deles, que
entrega mais do que a vazão fornecida, e o que o simulador avisou no enchimento
recusado vem com os avisos dela. E um reservatório que não fornece quase nada, nada
dentro da tolerância, é equilibrado por qualquer bomba que não entrega nada: uma por
cujas válvulas nenhum fluido passa, ou uma que não admite mais do que o líquido que
escorrega pelo seu pistão. A busca não toma uma bomba assim pela do poço.

**O que mais pode ser encontrado.** O resultado só é `"ok"` para um equilíbrio de uma
bomba que opera normalmente. Os outros status:

- `"pumped_off"`: na menor pressão de sucção permitida, a bomba poderia elevar mais do
  que o reservatório fornece. O poço produz o que o reservatório entrega ali, com uma
  bomba que enche parcialmente: o resultado tem o seu `fillage`, e `pump` é a simulação
  da bomba com esse enchimento. Onde nenhum enchimento foi encontrado o `fillage` é NaN,
  e `pump` é a simulação em que a busca terminou, ou a de logo acima dos enchimentos
  que o simulador recusou.
- `"flowing"`: o equilíbrio está em uma pressão de sucção não inferior à pressão de
  descarga da bomba, em que as duas válvulas ficam abertas e o poço surge através da
  bomba. A vazão é um limite inferior.
- `"pump_tagging"`: o pistão alcança a válvula de pé no equilíbrio, ou na bomba de um
  poço em pump-off com o enchimento que ela tem. O ponto é o da mesma bomba com o
  espaçamento entre as válvulas que lhe falta.
- `"not_pumping"`: nenhum fluido passa pelas válvulas em nenhuma pressão de sucção até a
  pressão estática: o poço não produz.
- `"not_converged"`: a vazão entregue salta por cima da fornecida e nenhuma pressão as
  equilibra.

## As equações em código

```python
import math

from rodlift.inflow import (
    CompositeIPR, FetkovichIPR, LinearIPR, VogelIPR, WigginsIPR, radial_productivity_index,
)
from rodlift.nodal import operating_point

DAY = 86400.0

# Curva de Vogel por um teste de 100 m³/d a 12 MPa, em um reservatório a 20 MPa.
vogel = VogelIPR.from_test(20e6, 100 / DAY, pressure=12e6)
vogel.max_rate * DAY                                      # m³/d (cerca de 168.9)
100 / (1 - 0.2 * 0.6 - 0.8 * 0.6**2)                      # o mesmo à mão (cerca de 168.9)

# Standing: uma eficiência de fluxo de 0.7 leva a razão de pressões de 0.6 para 0.72.
damaged = VogelIPR(20e6, 100 / DAY, flow_efficiency=0.7)
damaged.rate(12e6) * DAY                                  # m³/d (cerca de 44.1)
100 * (1 - 0.2 * 0.72 - 0.8 * 0.72**2)                    # (cerca de 44.1)

# Fetkovich com n = 1 na metade da pressão do reservatório, ao lado da curva de Vogel.
FetkovichIPR(20e6, 1.0, exponent=1.0).rate(10e6)          # (cerca de 0.75)
VogelIPR(20e6, 1.0).rate(10e6)                            # (cerca de 0.70)

# A curva composta: q_b = J (p_r - p_b), q_o,max = q_b + J p_b / 1.8.
J = 2.0e-10                                               # m³/s/Pa
dry = CompositeIPR(25e6, J, bubble_point=15e6)
dry.bubble_point_rate * DAY                               # m³/d (cerca de 172.8)
dry.max_oil_rate * DAY                                    # m³/d (cerca de 316.8)
# A meio caminho abaixo do ponto de bolha, o 0.7 de Vogel da vazão abaixo dele.
(dry.rate(7.5e6) - dry.bubble_point_rate) / (dry.max_oil_rate - dry.bubble_point_rate)  # (cerca de 0.700)
# Com 40 % de água o último trecho tem a inclinação (f_w + 9 f_o)/J.
wet = CompositeIPR(25e6, J, bubble_point=15e6, water_cut=0.4)
wet.slope * J                                             # (cerca de 5.8)
wet.max_rate * DAY                                        # m³/d (cerca de 324.7)

# Wiggins na metade da pressão do reservatório: óleo e água.
WigginsIPR(20e6, 100 / DAY, max_water_rate=50 / DAY).rate(10e6) * DAY   # m³/d (cerca de 90.5)
100 * (1 - 0.26 - 0.12) + 50 * (1 - 0.36 - 0.07)          # (cerca de 90.5)

# Lei de Darcy para o escoamento radial permanente.
index = radial_productivity_index(
    permeability=5e-14, thickness=10.0, viscosity=2e-3, volume_factor=1.2,
    drainage_radius=300.0, wellbore_radius=0.1, skin=2.0,
)
index * 1e10                                              # 1e-10 m³/s/Pa (cerca de 1.308)
2 * math.pi * 5e-14 * 10.0 / (2e-3 * 1.2 * (math.log(3000.0) + 2.0)) * 1e10   # (cerca de 1.308)

# Um ponto de operação com resposta em forma fechada: duas retas.
inflow = LinearIPR.from_test(20e6, 100 / DAY, pressure=12e6)
point = operating_point(inflow, lambda q: 6e6 + 2e9 * q)
point.rate * DAY                                          # m³/d (cerca de 135.7)
(20e6 - 6e6) / (1 / inflow.productivity_index + 2e9) * DAY   # (cerca de 135.7)
point.pressure / 1e6                                      # MPa (cerca de 9.14)
```

[Primeiros passos](../getting-started.md) traça as duas curvas de um poço surgente, e
[Projeto de um poço com bombeio mecânico](../well-design.md) percorre o caso de um poço
com bombeio mecânico.

## O que o modelo não faz

- **As curvas de influxo são para um poço estabilizado em um estágio de depleção.** Não
  há escoamento transiente, nem previsão da pressão do reservatório ou da curva no
  tempo.
- **As curvas são para um poço vertical em regime dominado pelas fronteiras.** Nenhuma
  curva para poços horizontais está implementada.
- **Uma curva com uma fração de água vale para essa fração de água.**
  `rod_pump_operating_point` recusa uma curva composta feita para uma fração de água que
  não é a do fluido.
- **O fluido abaixo da bomba** entra como uma única diferença de pressão que o usuário
  informa; ela não é calculada a partir de um perfil de pressão no revestimento.
- **Um poço que surge através da sua bomba é sinalizado, não modelado.**
- **Uma bomba em pump-off toma o seu gás na pressão de sucção, em qualquer
  quantidade.** Nenhum balanço de gás do anular o limita, e o nível do poço não muda de
  um ciclo para o outro.
- **Um único ponto de operação.** A menor de duas interseções de um poço surgente não é
  devolvida, e nada é dito sobre como o poço passa de um estado a outro.

[Escopo e limitações](../scope.md) diz mais.

## Referências

- Brown, K.E. (1984). *The Technology of Artificial Lift Methods*, Vol. 4. PennWell,
  Tulsa (a curva composta; como apresentada por Takacs 2015).
- Brown, K.E. and Lea, J.F. (1985). "Nodal systems analysis of oil and gas wells."
  *J. Pet. Technol.*, 37(10), 1751-1763.
- Fetkovich, M.J. (1973). "The isochronal testing of oil wells." Paper SPE 4529, 48th
  SPE Annual Fall Meeting, Las Vegas.
- Mach, J., Proaño, E. and Brown, K.E. (1979). "A nodal approach for applying systems
  analysis to the flowing and artificial lift oil or gas well." Paper SPE 8025.
- Schmidt, Z. and Doty, D.R. (1989). "System analysis for sucker-rod pumping."
  *SPE Production Engineering*, 4(2), 125-130.
- Standing, M.B. (1970). "Inflow performance relationships for damaged wells producing
  by solution-gas drive." *J. Pet. Technol.*, 22(11), 1399-1400.
- Takacs, G. (2015). *Sucker-Rod Pumping Handbook*. Gulf Professional Publishing,
  Waltham, MA.
- Vogel, J.V. (1968). "Inflow performance relationships for solution-gas drive wells."
  *J. Pet. Technol.*, 20(1), 83-92.
- Wiggins, M.L. (1994). "Generalized inflow performance relationships for three-phase
  flow." *SPE Reservoir Engineering*, 9(3), 181-182.
