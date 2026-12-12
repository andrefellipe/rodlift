# Pumping unit and torque

This page states how rodlift computes the motion that a beam pumping unit gives the
polished rod, the torque that the loads put on its gearbox, and the checks of a design
that follow from them. The motion is the upper boundary of the
[rod string](rod-pump.md).

## The motion of the polished rod

`simulate` takes the motion as a function of the crank angle $\theta$, measured from the
bottom of the stroke in the direction of rotation. The crank turns at the constant
speed $\omega = 2\pi N/60$ for $N$ strokes per minute. There are two ways to give it.

### A Fourier series

[`SurfaceMotion`](../api/rodpump.md) is the form of Laine, Cole and Jennings (1989) for
conventional units. The velocity over $\omega S$, with the stroke $S$, is a series in
the crank angle,

$$T(\theta) = \sum_n \left(a_n \cos n\theta + b_n \sin n\theta\right), \qquad
  v = \omega\,S\,T(\theta), \qquad
  x = S\left[c_0 - \sum_n \left(\frac{b_n}{n}\cos n\theta -
      \frac{a_n}{n}\sin n\theta\right)\right] .$$

The default coefficients are those authors' average of six terms over conventional
units. They follow the motion of a given unit within 0.092 of the stroke at worst and
0.026 on average, and the authors recommend them for preliminary work.
`SurfaceMotion.harmonic` is the simple harmonic motion $x = S\,(1 - \cos\theta)/2$.

### The linkage of a unit

[`PumpingUnit`](../api/rodpump.md) is the exact motion of a four-bar linkage from the
dimensions of API Spec 11E: the horsehead radius $A$, the distance $C$ from the saddle
bearing to the equalizer bearing, the pitman $P$, the crank radius $R$, the distance $K$
from the crankshaft to the saddle bearing and its horizontal part $I$. With the crank
angle $\theta_{API}$ of the specification and $x = \theta_{API} - \varphi$, where
$\varphi$ is the direction of $K$,

$$J = \sqrt{K^2 + R^2 - 2KR\cos x}, \qquad
  \beta = \arccos\frac{C^2 + P^2 - K^2 - R^2 + 2KR\cos x}{2\,C\,P}, \qquad
  \chi = \arccos\frac{C^2 + J^2 - P^2}{2\,C\,J}, \qquad
  \rho = \arcsin\frac{R \sin x}{J} .$$

The angle of the beam $\psi$ and the angle $\alpha$ of the torque factor depend on the
geometry:

| Geometry | $\varphi$ | $\psi$ | $\alpha$ |
|---|---|---|---|
| Class I (conventional) | $\arcsin(I/K)$ | $\chi - \rho$ | $\beta + \psi - x$ |
| Class III, crank counterbalance | $\arcsin(I/K) + \pi$ | $\chi - \rho$ | $x - \psi - \beta$ |
| Class III, air balanced | $\pi - \arcsin(I/K)$ | $\chi + \rho$ | $\beta + \psi + x$ |

The position of the polished rod above the bottom of its stroke and the torque factor,
the torque at the crankshaft per unit of load on the polished rod, are

$$s = \pm A\,(\psi_b - \psi), \qquad
  TF = \frac{A\,R}{C}\,\frac{\sin\alpha}{\sin\beta} ,$$

with the plus sign for Class I, and $\psi_b$ the angle of the beam at the bottom of the
stroke, where the crank and the pitman are in line:
$\cos\psi_b = [C^2 + K^2 - (P \pm R)^2]/(2CK)$, with $P + R$ for Class I and $P - R$ for
Class III.

The torque factor is also the derivative of the position with respect to the crank
angle, so the velocity of the polished rod is

$$v = TF\,\omega .$$

The acceleration is that of Svinos (1983, Eq. 23), from the vector loop of the linkage,
at a constant crank speed. Where the crank and the pitman are in line its last term is
0/0 with a finite limit, and it is evaluated on both sides of that point.

The dimensions must form a linkage in which the crank turns fully ($R < K$,
$|C - P| < K - R$ and $K + R < C + P$); others are refused.

## The torque at the gearbox

The net torque on the speed reducer at a constant crank speed is that of the
torque-factor method of API Spec 11E, with the articulating inertia of the beam after
Gibbs (1975), as Takacs (2015, Sec. 4.6) applies them:

$$T_{net} = TF(\theta)\left[F(\theta) - SU + \frac{I_b\,a(\theta)}{A^2}\right] +
            T_{CB}(\theta) .$$

$F$ is the polished-rod load, $SU$ the structural unbalance (the force at the polished
rod that holds the beam level with the pitmans disconnected, positive downwards), $I_b$
the moment of inertia of the beam, the horsehead, the equalizer and the pitmans about
the saddle bearing, and $a$ the acceleration of the polished rod. A torque is positive
when the reducer drives the crank in its direction of rotation.

**Crank counterbalance.** With the largest moment of the counterweights $M$ and the
phase angle $\tau$ of the cranks,

$$T_{CB} = -M \sin(\theta_{API} + \tau) ,$$

with the opposite sign for a unit that turns in reverse. $\tau$ is negative when the
counterweights lag the crank pin. The sign of $\tau$ here is that of the worked examples
of API Spec 11E; its Eq. E-11, and Eqs. 4.97 and 4.111 of Takacs, print
$\sin(\theta - \tau)$.

**Air counterbalance.** $T_{CB} = -TF(\theta)\,CBE(\theta)$, with a counterbalance
effect at the polished rod that falls linearly with its position, from the pressure of
the tank at the bottom of the stroke to that at the top (API Spec 11E, Appendix D;
Takacs Eq. 4.105).

The rotary inertia of the cranks, the counterweights and the gears is zero at a constant
crank speed and is not included. Neither is the efficiency of the structure.

### Balancing

[`optimum_counterbalance`](../api/rodpump.md) finds the moment $M$ for a simulated card
by one of two criteria (Takacs 2015, Sec. 4.6.4):

- **Equal peaks**: the largest net torque of the upstroke equals that of the downstroke.
  Takacs' Eqs. 4.129 and 4.130 linearise the condition; here it is solved exactly.
- **Smallest cyclic load factor.** The cyclic load factor is the root mean square of the
  net torque over its mean (Takacs Eq. 4.131). The torque of the counterweights averages
  to zero over a cycle, so this is the moment that minimises the root mean square. The
  mean square is a parabola in $M$: where its vertex is at a negative moment, as when
  the structural unbalance already offsets more than a light well needs, the moment is 0,
  the smallest that a crank can carry.

[`permissible_load`](../api/rodpump.md) is the reverse question: the range of
polished-rod loads at a crank angle that keeps the net torque within the rating of the
reducer (Takacs Eqs. 4.126 to 4.128), without inertia.

## Checks of a design

**The rod string.** The allowable stress of steel rods under pulsating tension is that
of the modified Goodman diagram of API RP 11BR (Takacs 2015, Eq. 3.21):

$$S_a = SF\left(\frac{T}{4} + 0.5625\,S_{min}\right) ,$$

with the service factor $SF$, the minimum tensile strength $T$ of the rod material and
the smallest stress of the cycle $S_{min}$. A rod is safely loaded when its largest
stress does not exceed $S_a$. Two variants are for materials outside the API grades:
$T/2.8 + 0.375\,S_{min}$ for high-strength rods (Eq. 3.22) and $T/2.3 + 0.375\,S_{min}$
for rods with premium connections (Eq. 3.23).

The stresses of the diagram are the true axial stresses. The diagram does not admit
compression, which rodlift judges apart, on the *effective* load: the true load plus the
pressure of the fluid around the rod times its cross-section. The true load of the
bottom rod is negative on every downstroke, because the pressure of the tubing acts on
its lower end; that is a hydrostatic load, which cannot buckle a rod. A rod tends to
buckle where the effective load is negative.

**The pumping speed.** Above a critical speed the rods no longer follow the horsehead on
its way down (Takacs 2015, Eq. 5.4, with the stroke $S$ in inches):

$$N_{cr} = C_u \sqrt{\frac{60{,}000}{S}} ,$$

with $C_u$ = 0.7 for conventional units, 0.63 for air-balanced units and 0.56 for
Class III units with crank counterbalance.

## The equations in code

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

# The torque factor is the derivative of the position with respect to the crank angle.
theta, h = np.linspace(0.3, 6.0, 7), 1.0e-6
slope = (unit.position(theta + h) - unit.position(theta - h)) / (2 * h)
float(np.max(np.abs(slope - unit.torque_factor(theta))))      # m (about 0.000000)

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

# The torque of the rod load, and the sum of the parts.
rod = unit.torque_factor(torque.theta) * (result.surface_load - SU)
float(np.max(np.abs(torque.rod - rod)))                        # N·m (about 0.0)
float(np.max(np.abs(torque.net - (torque.rod + torque.counterbalance + torque.articulating))))  # (about 0.0)

# The cyclic load factor: root mean square over mean.
float(np.sqrt(np.mean(torque.net**2)) / np.mean(torque.net)) / torque.cyclic_load_factor  # (about 1.000)
```

## What the model does not do

- The crank turns at a constant speed: no motor slip, and no inertia of the cranks and
  the counterweights.
- The efficiency of the structure and of the gears is not in the torque.
- The series of `SurfaceMotion` is an average of conventional units; the motion of a
  particular unit needs its dimensions.

## References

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
