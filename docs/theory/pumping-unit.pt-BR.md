# Unidade de bombeio e torque

Esta página diz como o rodlift calcula o movimento que uma unidade de bombeio de viga dá
à haste polida, o torque que as cargas põem no seu redutor e as verificações de um
projeto que decorrem deles. O movimento é a condição de contorno superior da
[coluna de hastes](rod-pump.md).

## O movimento da haste polida

`simulate` recebe o movimento como função do ângulo da manivela $\theta$, medido a partir
do ponto inferior do curso no sentido de rotação. A manivela gira à velocidade constante
$\omega = 2\pi N/60$ para $N$ ciclos por minuto. Há duas maneiras de informá-lo.

### Uma série de Fourier

[`SurfaceMotion`](../api/rodpump.md) é a forma de Laine, Cole e Jennings (1989) para
unidades convencionais. A velocidade dividida por $\omega S$, com o curso $S$, é uma
série no ângulo da manivela,

$$T(\theta) = \sum_n \left(a_n \cos n\theta + b_n \sin n\theta\right), \qquad
  v = \omega\,S\,T(\theta), \qquad
  x = S\left[c_0 - \sum_n \left(\frac{b_n}{n}\cos n\theta -
      \frac{a_n}{n}\sin n\theta\right)\right] .$$

Os coeficientes padrão são a média desses autores, com seis termos, para unidades
convencionais. Eles seguem o movimento de uma unidade dada com diferença de 0,092 do
curso no pior caso e de 0,026 em média, e os autores os recomendam para trabalhos
preliminares. `SurfaceMotion.harmonic` é o movimento harmônico simples
$x = S\,(1 - \cos\theta)/2$.

### O mecanismo de uma unidade

[`PumpingUnit`](../api/rodpump.md) é o movimento exato de um mecanismo de quatro barras a
partir das dimensões da API Spec 11E: o raio da cabeça da unidade $A$, a distância $C$ do
mancal central ao mancal do equalizador, a biela $P$, o raio da manivela $R$, a
distância $K$ do eixo da manivela ao mancal central e a sua parte horizontal $I$. Com o
ângulo da manivela $\theta_{API}$ da especificação e $x = \theta_{API} - \varphi$, em que
$\varphi$ é a direção de $K$,

$$J = \sqrt{K^2 + R^2 - 2KR\cos x}, \qquad
  \beta = \arccos\frac{C^2 + P^2 - K^2 - R^2 + 2KR\cos x}{2\,C\,P}, \qquad
  \chi = \arccos\frac{C^2 + J^2 - P^2}{2\,C\,J}, \qquad
  \rho = \arcsin\frac{R \sin x}{J} .$$

O ângulo da viga $\psi$ e o ângulo $\alpha$ do fator de torque dependem da geometria:

| Geometria | $\varphi$ | $\psi$ | $\alpha$ |
|---|---|---|---|
| Classe I (convencional) | $\arcsin(I/K)$ | $\chi - \rho$ | $\beta + \psi - x$ |
| Classe III, contrabalanceio na manivela | $\arcsin(I/K) + \pi$ | $\chi - \rho$ | $x - \psi - \beta$ |
| Classe III, balanceada a ar | $\pi - \arcsin(I/K)$ | $\chi + \rho$ | $\beta + \psi + x$ |

A posição da haste polida acima do ponto inferior do seu curso e o fator de torque, o
torque no eixo da manivela por unidade de carga na haste polida, são

$$s = \pm A\,(\psi_b - \psi), \qquad
  TF = \frac{A\,R}{C}\,\frac{\sin\alpha}{\sin\beta} ,$$

com o sinal positivo para a Classe I, e $\psi_b$ o ângulo da viga no ponto inferior do
curso, onde a manivela e a biela estão alinhadas:
$\cos\psi_b = [C^2 + K^2 - (P \pm R)^2]/(2CK)$, com $P + R$ para a Classe I e $P - R$
para a Classe III.

O fator de torque é também a derivada da posição em relação ao ângulo da manivela, de
modo que a velocidade da haste polida é

$$v = TF\,\omega .$$

A aceleração é a de Svinos (1983, Eq. 23), obtida do laço vetorial do mecanismo, com
velocidade constante da manivela. Onde a manivela e a biela estão alinhadas, o seu
último termo é 0/0 com um limite finito, e ele é avaliado dos dois lados desse ponto.

As dimensões devem formar um mecanismo em que a manivela dá a volta completa ($R < K$,
$|C - P| < K - R$ e $K + R < C + P$); as demais são recusadas.

## O torque no redutor

O torque líquido no redutor de velocidade, com velocidade constante da manivela, é o do
método dos fatores de torque da API Spec 11E, com a inércia de articulação da viga
segundo Gibbs (1975), como Takacs (2015, Seç. 4.6) os aplica:

$$T_{net} = TF(\theta)\left[F(\theta) - SU + \frac{I_b\,a(\theta)}{A^2}\right] +
            T_{CB}(\theta) .$$

$F$ é a carga na haste polida, $SU$ o desbalanceio estrutural (a força na haste polida
que mantém a viga nivelada com as bielas desconectadas, positiva para baixo), $I_b$ o
momento de inércia da viga, da cabeça da unidade, do equalizador e das bielas em relação
ao mancal central, e $a$ a aceleração da haste polida. Um torque é positivo quando o
redutor aciona a manivela no seu sentido de rotação.

**Contrabalanceio na manivela.** Com o maior momento dos contrapesos $M$ e o ângulo de
fase $\tau$ das manivelas,

$$T_{CB} = -M \sin(\theta_{API} + \tau) ,$$

com o sinal oposto para uma unidade que gira no sentido inverso. $\tau$ é negativo quando
os contrapesos estão atrasados em relação ao pino da manivela. O sinal de $\tau$ aqui é o
dos exemplos resolvidos da API Spec 11E; a sua Eq. E-11 e as Eqs. 4.97 e 4.111 de Takacs
trazem impresso $\sin(\theta - \tau)$.

**Contrabalanceio a ar.** $T_{CB} = -TF(\theta)\,CBE(\theta)$, com um efeito de
contrabalanceio na haste polida que cai linearmente com a posição dela, da pressão do
tanque no ponto inferior do curso até a pressão no ponto superior (API Spec 11E,
Apêndice D; Takacs Eq. 4.105).

A inércia rotativa das manivelas, dos contrapesos e das engrenagens é nula com
velocidade constante da manivela e não está incluída. A eficiência da estrutura também
não.

### Balanceamento

[`optimum_counterbalance`](../api/rodpump.md) encontra o momento $M$ para uma carta
simulada por um de dois critérios (Takacs 2015, Seç. 4.6.4):

- **Picos iguais**: o maior torque líquido do curso ascendente é igual ao do curso
  descendente. As Eqs. 4.129 e 4.130 de Takacs linearizam a condição; aqui ela é
  resolvida exatamente.
- **Menor fator de carga cíclica.** O fator de carga cíclica é o valor quadrático médio
  do torque líquido dividido pela sua média (Takacs Eq. 4.131). O torque dos contrapesos
  tem média nula ao longo de um ciclo, de modo que esse é o momento que minimiza o valor
  quadrático médio. O quadrado médio é uma parábola em $M$: onde o seu vértice está em
  um momento negativo, como quando o desbalanceio estrutural já compensa mais do que
  um poço leve precisa, o momento é 0, o menor que uma manivela pode carregar.

[`permissible_load`](../api/rodpump.md) é a pergunta inversa: a faixa de cargas na haste
polida, em um ângulo da manivela, que mantém o torque líquido dentro da capacidade
nominal do redutor (Takacs Eqs. 4.126 a 4.128), sem inércia.

## Verificações de um projeto

**A coluna de hastes.** A tensão admissível de hastes de aço sob tração pulsante é a do
diagrama de Goodman modificado da API RP 11BR (Takacs 2015, Eq. 3.21):

$$S_a = SF\left(\frac{T}{4} + 0.5625\,S_{min}\right) ,$$

com o fator de serviço $SF$, a resistência mínima à tração $T$ do material da haste e a
menor tensão do ciclo $S_{min}$. Uma haste está carregada com segurança quando a sua
maior tensão não excede $S_a$. Duas variantes são para materiais fora dos graus da API:
$T/2.8 + 0.375\,S_{min}$ para hastes de alta resistência (Eq. 3.22) e
$T/2.3 + 0.375\,S_{min}$ para hastes com conexões premium (Eq. 3.23).

As tensões do diagrama são as tensões axiais reais. O diagrama não admite compressão,
que o rodlift avalia à parte, pela carga *efetiva*: a carga real mais a pressão do
fluido em torno da haste multiplicada pela área da seção dela. A carga real da haste de
fundo é negativa em todo curso descendente, porque a pressão da coluna de produção age
na sua extremidade inferior; essa é uma carga hidrostática, que não é capaz de flambar
uma haste. Uma haste tende a flambar onde a carga efetiva é negativa.

**A velocidade de bombeio.** Acima de uma velocidade crítica as hastes deixam de
acompanhar a descida da cabeça da unidade (Takacs 2015, Eq. 5.4, com o curso $S$ em
polegadas):

$$N_{cr} = C_u \sqrt{\frac{60{,}000}{S}} ,$$

com $C_u$ = 0,7 para unidades convencionais, 0,63 para unidades balanceadas a ar e 0,56
para unidades Classe III com contrabalanceio na manivela.

## As equações em código

```python
import numpy as np

from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    CrankCounterbalance, Pump, PumpingUnit, RodSection, RodString, Tubing, simulate,
    torque_analysis,
)

IN, INLB = 0.0254, 0.112984829
unit = PumpingUnit(
    geometry="class_i",
    a=111 * IN, c=96.05 * IN, p=114 * IN, r=37 * IN, k=151.34 * IN, i=96 * IN,
    strokes_per_minute=8.0,
)

# O fator de torque é a derivada da posição em relação ao ângulo da manivela.
theta, h = np.linspace(0.3, 6.0, 7), 1.0e-6
slope = (unit.position(theta + h) - unit.position(theta - h)) / (2 * h)
float(np.max(np.abs(slope - unit.torque_factor(theta))))      # m (cerca de 0.000000)

rods = RodString(
    (
        RodSection(length=600.0, diameter=0.875 * IN),
        RodSection(length=700.0, diameter=0.75 * IN),
    ),
    polished_rod_diameter=1.25 * IN,
)
result = simulate(
    rods,
    Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True),
    Pump(plunger_diameter=1.75 * IN, dead_space=0.5),
    unit,
    BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.4),
    intake_pressure=1.5e6, wellhead_pressure=1.0e6,
    pump_temperature=340.0, surface_temperature=300.0, damping_viscosity=0.01,
)
SU = 450 * 4.448                                               # N
torque = torque_analysis(
    result, unit, CrankCounterbalance(max_moment=250_000 * INLB), structural_unbalance=SU,
)

# O torque da carga das hastes, e a soma das partes.
rod = unit.torque_factor(torque.theta) * (result.surface_load - SU)
float(np.max(np.abs(torque.rod - rod)))                        # N·m (cerca de 0.0)
float(np.max(np.abs(torque.net - (torque.rod + torque.counterbalance + torque.articulating))))  # (cerca de 0.0)

# O fator de carga cíclica: valor quadrático médio dividido pela média.
float(np.sqrt(np.mean(torque.net**2)) / np.mean(torque.net)) / torque.cyclic_load_factor  # (cerca de 1.000)
```

## O que o modelo não faz

- A manivela gira a uma velocidade constante: sem escorregamento do motor e sem inércia
  das manivelas e dos contrapesos.
- A eficiência da estrutura e a das engrenagens não estão no torque.
- A série de `SurfaceMotion` é uma média de unidades convencionais; o movimento de uma
  unidade específica precisa das dimensões dela.

## Referências

- American Petroleum Institute (1994). *Specification for Pumping Units*, API Spec 11E,
  17th ed.
- American Petroleum Institute (2008). *Recommended Practice for Care and Handling of
  Sucker Rods*, API RP 11BR, 9th ed.
- Gibbs, S.G. (1975). "Computing gearbox torque and motor loading for beam pumping units
  with consideration of inertia effects." *J. Pet. Technol.*, 27(9), 1153-1159.
- Laine, R.E., Cole, D.G. and Jennings, J.W. (1989). "Harmonic polished rod motion."
  Paper SPE 19724, SPE Annual Technical Conference and Exhibition, San Antonio, Texas.
- Svinos, J.G. (1983). "Exact kinematic analysis of pumping units." Paper SPE 12201, SPE
  Annual Technical Conference and Exhibition, San Francisco.
- Takacs, G. (2015). *Sucker-Rod Pumping Handbook*. Gulf Professional Publishing,
  Waltham, MA.
