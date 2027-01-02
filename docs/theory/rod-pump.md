# Rod string and pump

This page states the model behind [`simulate`](../api/rodpump.md): the wave equation of
the rod string, its grid, the pump at its lower end, the damping, and the accuracy of
the result. The polished-rod motion at its upper end, and the torque that the loads put
on the gearbox, are in [Pumping unit and torque](pumping-unit.md).

## The wave equation

A sucker-rod string is long and thin, and a load put on one end travels along it as a
stress wave at the speed of sound in steel, in a time that is not short against the
pumping cycle. Gibbs (1963) modelled it with the damped wave equation in one dimension.
With the displacement $u(x, t)$ of the rod at the position $x$ along the string,

$$\rho A\,\frac{\partial^2 u}{\partial t^2}
  = \frac{\partial}{\partial x}\!\left(E A\,\frac{\partial u}{\partial x}\right) -
  c\,\rho A\,\frac{\partial u}{\partial t} ,$$

where $\rho$ and $E$ are the density and the elastic modulus of the rods, $A$ their
cross-section, which changes from one rod section to the next, and $c$ a damping
coefficient ([below](#damping)). Stress waves travel at $a = \sqrt{E/\rho}$. The axial
load is $F = E A\,\partial u/\partial x$.

**What is solved.** The equation has no weight and no fluid pressure in it. They are in
the string at rest, with the travelling valve open: at a point, the load at rest is the
weight of the rods below it, less the discharge pressure of the pump on the lower end of
the string and the pressure of the fluid in the tubing on each shoulder where the
diameter changes. The pressures are gauge, as a load cell at the surface reads them. The
wave equation is solved for the departure from that state, and the two are added. The
loads of the result are therefore the true axial loads in the rods, buoyancy included.

## The grid

The equation is solved with the explicit central-difference scheme on a staggered grid.
The string is divided into $M$ equal cells of length $\Delta x = L/M$. The velocities
$v_j$ are kept at the nodes $j = 0 \ldots M$ (the plunger is node 0 and the polished rod
node $M$) at the half time levels, and the loads $F_k$ in the cells $k = 0 \ldots M-1$
at the whole time levels. One time step $\Delta t$ is

$$m_j\,\frac{v_j^{+} - v_j^{-}}{\Delta t} + d_j\,\frac{v_j^{+} + v_j^{-}}{2}
  = F_j - F_{j-1}, \qquad
  F_k^{+} = F_k + \frac{\Delta t}{S_k}\left(v_{k+1}^{+} - v_k^{+}\right) ,$$

the first for the nodes inside the string and the second for every cell.

A change of rod diameter need not fall on a node. A cell can hold parts of several
sections, and its compliance, the mass of a node and its damping are integrals over
them, with the linear shape function $\varphi_j$ of the node:

$$S_k = \int_{cell} \frac{dx}{E A}, \qquad
  m_j = \int \rho A\,\varphi_j\,dx, \qquad
  d_j = \int c\,\rho A\,\varphi_j\,dx .$$

The mass and the static stretch of every section are then exact whatever its length, a
few metres of sinker bars included.

**Stability and the number of cells.** The scheme is stable while the Courant number
$a\,\Delta t/\Delta x$ does not exceed 1, and close to 1 it carries a stress wave with
hardly any numerical dispersion. So the time step is chosen first, as the period over
the number of points of a card, and the string gets the most cells that the limit
allows, $M = \lfloor L/(a\,\Delta t) \rfloor$. With the integrals above, the limit holds
for sections of any length: the largest natural frequency $\omega$ of a cell of length
$h$ satisfies $\omega^2 \le 4a^2/h^2$, and the scheme is stable for
$\omega\,\Delta t \le 2$. The rod string is one that a stress wave travels within a cycle,
$L \le a\,T$ with the period $T$: the string then has no more cells than the cycle has
points, and a longer one, which no well has, is refused.

**The default grid** is the smallest number of points per cycle that gives a time step
of at most 5 ms, at least 8 cells and at least 200 points
([`default_points_per_cycle`](../api/rodpump.md)).

## The polished rod

The upper node follows the motion of the pumping unit: its velocity over a step is the
difference of two polished-rod positions over $\Delta t$. The polished-rod load is the
load of the top cell plus the force that accelerates, and damps, the half cell above its
centre, with the acceleration and the velocity of the polished rod from three of its
positions.

## The pump

### The chamber

The lower node is the plunger: half a cell, pulled up by the load of the first cell and
down by the fluid load

$$F_f = (p_d - p_b)\,A_p ,$$

with the discharge pressure $p_d$ above the plunger, the pressure $p_b$ in the chamber
between the two valves, and the plunger area $A_p$. The fluid of the chamber changes
only through an open valve, and at every step the chamber is in one of three states:

1. **Travelling valve open.** The fluid would not fit in the chamber at the discharge
   pressure. $p_b = p_d$, and the fluid that does not fit leaves through the plunger.
2. **Standing valve open.** The fluid would not fill the chamber at the intake pressure
   $p_i$. $p_b = p_i$, and fluid comes in from the well.
3. **Both valves closed.** The chamber holds a fixed mass, and $p_b$ is the pressure at
   which that mass fills it.

The equation of motion of the plunger has one solution among the three, which is found
in closed form at every step; there is no iteration.

The length of the chamber follows the plunger and, when the tubing is not anchored, the
stretch of the tubing, which shortens as the rods take the fluid load from it: by
$(p_d - p_b)\,A_p\,L/(E_t A_t)$, with the modulus and the steel area of the tubing.

### The fluid between the valves

While both valves are closed the fluid keeps the composition that it had at the intake:
in the fraction of a second that its compression or its expansion lasts, no gas goes
into or out of solution (Takacs 2015, Sec. 6.4). Its free gas follows the gas law at
the temperature of the pump, and the oil and the water their compressibilities. Per
volume of stock-tank liquid, the volume of the fluid at a pressure $p$ is

$$v(p) = (1 - f_w)\,B_o \exp\!\left(-\int_{p_i}^{p} c_o\,dp\right) +
       f_w\,B_w\,e^{-c_w (p - p_i)} + G\,B_g(p) ,$$

with the volume factors $B_o$ and $B_w$ and the free gas $G$ (standard volume per volume
of stock-tank liquid, after the gas that a downhole separator sends up the casing) of
the intake, the water cut $f_w$, and the compressibility of the oil of the
[fluid model](fluid-properties.md#undersaturated-oil). It is the volume of a fixed mass
as a function of the pressure alone, so a chamber that follows it conserves mass.

The function is tabulated once for a run, at 257 pressures of equal ratio between the
intake and the discharge pressure, and taken as linear between them. In 1,500 fluids and
pump pressures drawn at random, with 5 to 800 m³/m³ of gas, the largest error of the
table, at the middle of one of its intervals, is 0.002 % for the median fluid and
0.022 % for the worst.

**What this gives.** With free gas, part of the downstroke compresses the fluid before
the travelling valve opens, and part of the upstroke expands what was left between the
valves before the standing valve opens: the pump takes in fluid over its *effective*
stroke only. With the valves $s_{\min}$ apart at their closest (`min_valve_spacing`),
the fluid left between them fills $s_{\min}\,v(p_i)/v(p_d)$ at the intake pressure. The
standing valve opens where the plunger has travelled $s_{\min}\,[v(p_i)/v(p_d) - 1]$ in
its barrel, and what it travels beyond that, in a cycle in which it rises once, is the
effective stroke. If the fluid can be compressed and expanded over the whole stroke
without reaching either pressure, no valve opens (`"not_pumping"`): the plunger travels
less than that. Where it has most of the stroke of the polished rod and the fluid, with
its free gas, takes more, the pump is gas-locked. Where the rods and the tubing stretch
under the fluid load by as much as the polished rod travels, the plunger has little of
the stroke, and the pump does not pump a liquid either. The warning of such a run gives
the two travels, and names neither cause. The liquid rate of the result is the liquid of
the fluid that comes in through the standing valve in a cycle, over the period, and the
effective stroke is that fluid as a length of the chamber at the intake pressure. In
some fast wells the plunger rises, falls back and rises again within one stroke of the
polished rod, and the pump takes in fluid on each rise: the effective stroke can then
pass the plunger stroke, by a few percent.

### The pump that fills partly

A well that supplies less than its pump displaces does not fill the barrel on the
upstroke. The rest of the barrel holds gas at a low pressure, whose compression delays
the opening of the travelling valve: a fluid pound (Takacs 2015, Sec. 6.4.2.3.1).
`simulate` takes it as the `fillage` $\phi$ of the pump: of the volume that the pump
takes in, at the intake pressure, the part that is the fluid of the well. The rest is
gas at that pressure and at the temperature of the pump, with the gravity of the free
gas of the fluid there. Where the fluid has no free gas at the intake, the gas has the
gravity of the first gas that is free at a lower pressure, the limit from below of the
[free-gas gravity](fluid-properties.md#the-gravity-of-the-free-and-of-the-dissolved-gas)
of the fluid model: $\gamma_{min}$, that of its lightest gas, where Katz's gravity of
the dissolved gas is above that of all the gas, and $\gamma_g$, that of all the gas,
where it is not. The fluid model reports $\gamma_g$ where no gas is free: with that
gravity the chamber would jump where the intake pressure passes the pressure of the
first free gas. A fluid without gas, of a GOR of 0 or water alone, has no gas to give
up: the gas has its `gas_sg`. It is compressed and expanded with the fluid, by the same
gas law, and the volume of what is between the valves is

$$v_\phi(p) = v(p) + \frac{1 - \phi}{\phi}\,v(p_i)\,\frac{B_g(p)}{B_g(p_i)} ,$$

per volume of stock-tank liquid as before, with the intake pressure $p_i$. With a
fillage of 1, the default, it is $v(p)$, and no number of a run changes.

The handbook compresses the gas of its sample case in this way (its Eq. 6.44): a plunger
of 2 in with a stroke of 144 in, half full of a liquid that does not compress, under a
gas of gravity 0.6 and with 1,600 psi above the plunger. With the deviation factor that
the handbook gives, Papay's, the equation has the plunger within 0.3 in of where the
chamber has it, at every pressure of the gas and for the five intake pressures of the
handbook's figure, 10 to 400 psi.

**What this gives.** On the downstroke the fluid load stays on the rods until the gas is
compressed to the discharge pressure, and then leaves them at once. In the sample case
the travelling valve opens with the plunger 88.4 in above the bottom of its stroke at an
intake pressure of 400 psi, where the handbook reads 87.5 in, and at 10 psi 0.4 in above
the liquid, where it reads about 0.5 in: the lower the intake pressure, the nearer to
the liquid. While the gas is compressed the plunger slows, and the rods above it can go
into compression, which the handbook notes "cannot usually be detected on the pump card;
only the variation of effective loads along the rod string gives a proper indication"
(p. 486). In the well of a test, with water, 0.3 MPa at the intake and 15 cm between the
valves, the effective load of the bottom rods goes 4.4 kN into compression at a fillage
of 0.8 (3.9 kN on the 400 points in a cycle of the test, in place of the 1,500 of the
default grid), and not below zero when the pump fills.
[`rod_string_loading`](../api/rodpump.md) reports it.

The liquid rate is the liquid of the fluid that comes in: of the volume taken in over
the effective stroke, the fillage's part. The effective stroke changes with the fillage
too. The gas left between the valves at the bottom of the stroke expands before the
standing valve opens, and the load that stays on the rods moves the stroke of the
plunger. In the well of [the guide](../rod-pump-simulation.md), a fillage of 0.6 leaves
46 % of the liquid, and a pump that fills too little is gas-locked. The result has the
`fillage` and the `liquid_fraction`, the liquid part of the volume taken in: the fillage
itself for a fluid without free gas at the intake, and less with free gas. The fillage
that is read from a pump card, the net stroke over the gross stroke, is another number:
the gas still in the barrel when the travelling valve opens makes it larger.

The gas of the fillage leaves the pump with the fluid. Where `simulate` computes the
discharge pressure, the tubing has that gas too, added to the gas of the fluid for every
volume of its oil. Water alone has no oil to count the gas by. The fluid of the tubing
is then given a trace of oil, a hundred-thousandth of its liquid, which carries the gas
and changes nothing else.

A very small fillage leaves next to no liquid in what flows up the tubing, and there the
traverse has a rule of its own: a flow with 0.1 % of liquid or less by volume is
computed as one phase, gas that carries its liquid without slip
([One phase](pressure-gradient.md#one-phase)), at any velocity of the gas. The limit is
met first at the wellhead, where the gas has expanded most, at a fillage of the order of
a thousandth of the ratio of the intake pressure to the wellhead pressure, and over the
whole tubing at a fillage a few per cent smaller. The discharge pressure then falls from
that of a tubing with liquid in it to that of a column of gas. In the well of the tests,
1,500 m of tubing with 1.5 MPa at the intake and 1 MPa at the wellhead, it is 14.9 MPa
when the pump fills, 11.9 MPa at a fillage of 0.0014, 7.0 MPa at 0.00134, with the upper
618 m computed as gas, and 1.14 MPa at 0.0013, with all of it, where the gas moves at
0.27 m/s. The last two numbers hold only if a gas that slow carries its liquid, which is
not checked ([Scope](../scope.md#multiphase-flow-and-traverses), *Gas with traces of
liquid*): `simulate` and `discharge_pressure` give the length computed so in a
`SimulationWarning`.

A pump that fills comes to the same rule where its fluid has that much gas of its own. A
thousand volumes of gas to one of liquid at the wellhead is a gas-liquid ratio of about a
thousand times the wellhead pressure in atmospheres: 2,900 m³/m³ for an oil without
water under 0.3 MPa, and 9,900 m³/m³ under 1 MPa. In a well of 1,500 m with 2 MPa at the
intake and 0.3 MPa at the wellhead, whose pump takes in all the gas of its fluid, the
discharge pressure is 8.1 MPa at a gas-oil ratio of 2,800 m³/m³, 4.5 MPa at 3,000, with
the upper 560 m computed as gas, and 0.35 MPa at 3,500, with all of the tubing, where
the gas moves at 1.3 m/s. The warning is the same, and so is what it says of the
pressure.

### The fluid load in time

The fluid load enters the equation of motion of the plunger implicitly, as a weighted
mean of its values one step ahead, now, and one and two steps back, with the weights
8/27, 12/27, 6/27 and 1/27. The mean is centred on the current time and of second order,
and the time step is not limited by the stiffness of a chamber full of liquid, which
holds the plunger all but still while the rods take up the load. With these weights an
error in that force is halved at every step. The symmetric weights 1/4, 1/2, 1/4 are
stable too, but leave such an error alternating in sign and growing.

### The plunger at the standing valve

The contact of the plunger and the standing valve is not modelled. A plunger that
reaches the valve is taken to pass it, and the run is that of the same pump with that
much more spacing between the valves. Below the standing valve the chamber is empty and
its bottom goes down with the plunger. The chamber then keeps that bottom: while it
takes in fluid and compresses it, and with the travelling valve open on the way down,
until the plunger is below the standing valve again. A travelling valve that closes a
second time above the standing valve, where the plunger is held for an instant on its
way down, so closes on the chamber of the pump with the standing valve lower.

A plunger that turns above the standing valve, in a cycle that follows one in which it
passed the valve, leaves nothing below the valve: the travelling valve closes there on
the chamber between the valves. Fluid left under it would take up the fluid load more
slowly, the next cycle would reach lower and empty the chamber, the one after it would
turn high again, and close to the spacing at which a pump starts to tag the two cycles
would take turns for ever. Which of the two a closing above the standing valve is, the
simulator finds by marching a copy of the model ahead from it, its chamber keeping its
bottom: the plunger of the copy is below the standing valve before its standing valve
opens, or the plunger has turned. It does so once in a descent. A run whose first cycles
pass the valve, and whose later ones do not, so ends with the chamber of the pump as it
is.

The result has the status `"pump_tagging"`, the distance, and no rate for the pump as it
is spaced.

## Damping

The coefficient $c$ is the sum of two parts.

**Gibbs' coefficient** (Gibbs 1963) stands for all the losses along the string with one
dimensionless factor $\nu$:

$$c_G = \frac{\pi\,a\,\nu}{2\,L} .$$

**The fluid between rods and tubing**, after Lea (1991): the laminar flow of a
Newtonian fluid of viscosity $\mu$ in the annulus between a moving rod and the tubing,
with the flow that the pressure drives. With the radius of the rod $r$, the inside
radius of the tubing $t$, $\ell = \ln(r/t)$, the areas of the rod $A_r$, of the annulus
$A_a$ and of the plunger $A_p$, and $s = \mu\,\pi\,(2r)/(\rho A_r)$,

$$k_1 = \frac{a_1 - b_1}{r\,\ell\,a_1}, \quad
  a_1 = (t^4 - r^4)\,\ell + (t^2 - r^2)^2, \quad
  b_1 = \left(2 r^2 \ell + t^2 - r^2\right)^2, \qquad
  k_2 = \frac{2\,(t^2 - r^2)\left(2 r^2 \ell + t^2 - r^2\right)}{r\,a_1} ,$$

$$c_{up} = c_G + \max\!\left[0,\; -s\left(k_1 - k_2\,\frac{A_p - A_r}{A_a}\right)\right],
  \qquad
  c_{down} = c_G + \max\!\left[0,\; -s\left(k_1 + k_2\,\frac{A_r}{A_a}\right)\right] .$$

The two differ because the plunger lifts the fluid column on the upstroke only. What
sets them apart in the simulator is the travelling valve, not the direction of the
plunger: closed, the plunger carries the column, which moves with it ($c_{up}$, also
while the fluid of the pump is compressed on the way down); open, the rods move through
fluid that only they displace ($c_{down}$).

Lea presents his model as an alternative to Gibbs' coefficient. rodlift adds the two, so
that Gibbs' factor stands for the losses that are not viscous, and a viscosity of zero
gives Gibbs' damping alone. Lea notes that his upstroke coefficient can be negative, for
a fluid column lifted faster than the rods; the annulus term is then zero, so that the
coefficient never falls below Gibbs' and varies continuously with the viscosity.

## The cycle that repeats

A run starts from the string at rest and goes on until its cycle repeats. After each
cycle the change is measured: of the surface loads against their range, and of the
effective plunger stroke and the smallest valve spacing against the polished-rod stroke.
The run stops when two conditions hold with the tolerance $10^{-3}$:

- the last cycle changed by no more than the tolerance;
- so would all the cycles to come together, if the changes went on shrinking as slowly
  as at their slowest in the last five cycles: $\delta\,r/(1 - r)$, with the last change
  $\delta$ and the largest ratio $r$ of a change to the one before it.

The second condition keeps a slowly drifting run going. A pump with much free gas close
to tagging can change by a part in a thousand per cycle for a hundred cycles and end a
tenth of its stroke away from where it was.

Nearly half of the runs of random wells come to their cycle from both sides in turn:
each cycle takes back a part of what the one before it changed. Most of them do so fast
enough for the two conditions. The slow ones are mostly pumps that tag, in which the
bottom that one cycle leaves is the chamber of the next, and a few runs go between two
cycles for ever. That happens where the travelling valve opens for an instant in every
other cycle, while the plunger is all but held on a chamber full of liquid and the rods
above it move: the rod-fluid damping follows the valve, and the two cycles differ by that
instant of the other damping. The changes of such a run from one cycle to the next
shrink slowly or not at all, and they do not add up. What can add up is what the run
changes over two cycles. So a run that is seen to take turns, each of the cycles that
the rule looks back on being nearer to the cycle two before it than to the one before
it, also stops when its changes over two cycles meet the two conditions and its last
cycle is within the tolerance of the one before it. Two cycles that are further apart
than the tolerance are not one result, and such a run goes on. A run that comes to its
cycle from one side keeps to its changes from cycle to cycle, which do add up: those
over two cycles can shrink fast for a few cycles while the run is still several
tolerances from its cycle.

A run that has not settled in 100 cycles ends with a `ConvergenceWarning`. A run covers
15 s of the well at least, whatever its cycle: from 400 strokes/min that is more than
100 cycles, and the number of cycles has to be given.

## Accuracy

The scheme is of second order where the solution is smooth. At the sharp corners that
the valves put on the loads the error falls in proportion to the time step. The table has
the errors of the default grid in random wells, against eight times its points:

| Wells | Error | Half of the wells within | Nine in ten within | Largest |
|---|---|---|---|---|
| Up to 10 strokes/min, rod string of 750 m or more (881 wells) | Peak load, of its value | 0.1 % | 0.3 % | 1.0 % |
| | Minimum load, of the range of the loads | 0.2 % | 0.4 % | 0.7 % |
| | Plunger stroke, of its value | 0.001 % | 0.005 % | 0.09 % |
| Faster wells or shorter strings (1,356 wells) | Peak load, of its value | 0.2 % | 0.7 % | 2.5 % |
| | Minimum load, of the range of the loads | 0.2 % | 0.7 % | 1.7 % |
| | Plunger stroke, of its value | 0.002 % | 0.02 % | 0.3 % |

The range of the loads is the peak less the minimum. The error of the minimum load is
given as a part of it because the minimum can be close to zero: the same error is then
several percent of the minimum itself (more than 2 % in one well in fifty of the first
group and in one in seven of the second). The wells have rod strings of 250 to 3,000 m in
one to three sections, 3.9 to 20 strokes/min, strokes of 0.8 to 6 m, with and without free
gas at the pump, half of them with a harmonic motion and half on a conventional unit. The
reference has an error too, an eighth of that of the default grid, so that the true
errors are about a seventh larger than those of the table.

Faster wells are less accurate because a step of 5 ms leaves them fewer points per cycle
(600 at 20 strokes/min), and short strings because they have fewer cells (the stress wave
travels about 26 m in a step). To check a result, double the points per cycle: the error
is roughly proportional to the time step, and the run time to the number of steps.

That is the error of the numerical method. Against a measured card, the model has what
it leaves out ([below](#what-the-model-does-not-do)) and its inputs, of which the
damping factor is the least known.

## The model in code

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

# The grid: the time step first, then the most cells within the stability limit.
a = rods.sound_speed
dt = motion.period / default_points_per_cycle(rods, motion)
cells = int(rods.length / (a * dt))
a                                              # speed of sound in the rods, m/s (about 5133)
dt                                             # time step, s (about 0.005)
cells                                          # (about 50)
a * dt / (rods.length / cells)                 # Courant number (about 0.99)

result = simulate(
    rods, tubing, pump, motion, fluid,
    intake_pressure=1.5e6, wellhead_pressure=1.0e6,
    pump_temperature=340.0, surface_temperature=300.0, damping_viscosity=0.01,
)

# The pump card spans the fluid load, (p_d - p_i) A_p.
fluid_load = (result.discharge_pressure - 1.5e6) * pump.area
np.ptp(result.pump_load) / fluid_load          # (about 1.000)


def work(position, load):
    """Work of one cycle, J: the area of a card."""
    x, f = np.append(position, position[0]), np.append(load, load[0])
    return float(np.sum(0.5 * (f[1:] + f[:-1]) * np.diff(x)))


# The damping takes the difference between the work at the surface and at the pump.
work(result.pump_position, result.pump_load) / work(result.surface_position, result.surface_load)  # (about 0.84)
```

## Reading a pump card

[`read_pump_card`](../api/rodpump_card.md) takes from a pump card the numbers that Gibbs
(2012) and Takacs (2015) read from one. The card is the load on the bottom rod against
the position of the plunger: that of `simulate`, or that of `diagnose`.

**The strokes.** The gross stroke $S_g$ is the difference of the two extreme positions of
the plunger (Takacs 2015, p. 478). The net stroke $S_n$ is "the distance traveled by the
pump from TV opening to the bottom of its stroke" (Gibbs 2012, p. 153), and the fillage
of the card is $S_n/S_g$ (his Eq. 4.4, as a fraction). With tubing that is not anchored
the three are those of the card in the barrel (below).

**The fluid load and the intake pressure.** The fluid load $F_f$ is the distance between
the two load lines of the card: the load with the travelling valve closed, at the end of
the upstroke, and with it open, at the end of the downstroke. With the discharge
pressure, which is given,

$$p_i = p_d - \frac{F_f}{A_p}$$

(Gibbs 2012, Eq. 4.18a, where the discharge pressure is $p_a$; Takacs 2015, Eq. 6.52).

**The gas and the liquid.** When the travelling valve opens, the gas that the pump took
in is still in the barrel, compressed. It is the gas that the barrel held at the top of
the stroke, at the intake pressure:

$$\frac{p_i\,(S_{gas} + S_g - S_n)}{z_i} = \frac{p_d\,S_{gas}}{z_d}, \qquad
  S_{gas} = -\frac{p_i\,(S_g - S_n)}{p_i - z_i\,p_d/z_d}, \qquad S_l = S_n - S_{gas}$$

(Gibbs 2012, p. 169, Eqs. 4.19 and 4.20), with the deviation factors of the gas at the
two pressures and at the temperature of the pump. $S_l$ is the liquid stroke, the part of
the net stroke that displaces liquid. The pressures are absolute; the example of the book
writes Eq. 4.19 with gauge pressures (p. 170).

**Tubing that is not anchored** stretches under the fluid load by $S_t = F_f\,L/(E_t A_t)$
(Takacs 2015, Eq. 6.36), and the plunger travels that much further relative to the casing
than in the barrel: for a full pump $S_n = S_g - S_t$, in which the two strokes are
"relative to the casing" (Gibbs 2012, Eq. 3.42). The card is referred to the barrel
before it is read, point by point: each position less the stretch of the tubing under the
load of its point, as the chamber of the simulator has it. The gross stroke, the net
stroke and the fillage of the reading are those of that card, so that a full pump has a
fillage of 1. The gross stroke of Eq. 3.42, the difference of the two extreme positions
as they were given, is the `plunger_travel` of the reading.

The books leave the load lines and the opening of the valve to the eye: the lines are
"estimated by the analyst and their correct placement requires some experience" (Takacs
2015, p. 478). The rules of the function are its own:

1. **The load lines.** The upper line is the median of the loads over the last tenth of
   the plunger's rise, and the lower line the median over the last tenth of its fall. A
   load counts only on its side of the middle of the loads of the card, and by the
   distance that the plunger travels at its point. That middle is the middle of the
   range of all the loads, unless a few loads far beyond a line, as one sample of a load
   cell or the blow of a plunger that tags, put it where it does not tell the loads of
   the two lines from each other. The function looks for that where the two tenths are
   flat and apart, their medians differing by more than eight times their two spreads
   together (the spread of a tenth is the median distance of its loads from their
   median), and the middle of the range is within an eighth of that difference of one
   of the two medians, or beyond it. There it reads the lines also with the middle of
   the range without its two ends: without the highest loads of the card that count,
   by the same distances, for less than half of the tenth of the rise, and without the
   lowest that count for less than half of the tenth of the fall. Where a line is then
   another, those lines are the reading, and the function reports it: the loads that
   were left out may be a line after all, that of a valve that opens within the last
   twentieth of a stroke, and the fluid load is then too small. Where the two
   tenths are not flat and apart, a line is held over little of its tenth, as that of a
   travelling valve that opens within the last tenth of the fall, and the range of all
   the loads is what tells it from the loads before it: there one load far beyond a
   line can still decide the reading.
2. **The opening of the valve.** The position on the way down at which the load has first
   come down to the lower line, within 2 % of the fluid load (an argument). The pressure
   in the barrel there is $p_d$ less that part of $F_f/A_p$, and the gas law is written
   with it in the place of $p_d$: the law holds at every point of the compression. The
   first such point is taken: one load of the fall that is at the lower line before the
   valve opens is read as the opening, and the function reports a card whose load is
   above the middle of the two lines again after it.
3. **The gas between the valves.** Eq. 4.19 is of a barrel in which the gas has risen
   above the liquid, or of a pump with no volume between its valves at the bottom of the
   stroke: whatever that volume is, no gas stays in it. Gibbs draws the barrel so, and
   notes: "In reality, the gas and liquid are mixed" (2012, p. 169). With the distance
   $d$ between the valves at the bottom of the stroke (`min_valve_spacing`), the
   function reads the chamber as one mixture, as the chamber of the simulator is:
   $S_g + d$ long at the top of the stroke and $S_n + d$ at the opening, with the gas
   law for all the gas that it holds. With $r = (p_i/z_i)/(p_d/z_d)$, the ratio of the
   densities of the gas at the two pressures (that of rule 2 in the place of $p_d$), the
   gas at the opening is $G = r\,(S_g - S_n)/(1 - r)$ long, whatever $d$ is: it is the
   $S_{gas}$ of Eq. 4.19. The plunger displaces the part $S_n/(S_n + d)$ of the mixture,
   so that $S_{gas} = G\,S_n/(S_n + d)$ and $S_l = S_n - S_{gas}$, and the gas
   $G\,d/(S_n + d)$ stays between the valves: the two readings of the liquid stroke
   differ by it. With $d = 0$, the default, this is Eq. 4.19.
4. **The condition.** A full pump from a fillage of 0.95. Below it, the fluid load over
   the largest that the pump can have, $A_p\,p_d$, tells a fluid pound (0.98 or more)
   from gas interference: "gas interference and fluid pound, therefore, can be
   distinguished on the basis of the actual pump intake pressure" (Takacs 2015, p. 484).
   That ratio is $1 - p_i/p_d$, so the limit is an intake pressure of 2 % of the
   discharge pressure; the handbook puts no number on it, and it says nothing of where
   the gas came from. Under a discharge pressure of less than fifty atmospheres,
   5.066 MPa, no card with one atmosphere or more at the intake is a fluid pound by
   it, and a pump that takes in only the free gas of its own fluid is one where its
   intake pressure is that low. The limits are arguments.

**What this gives.** With the deviation factors of the book (0.795 and 0.685), the
equations give the numbers of Gibbs's Example 4.5: 926 psi at the intake, a gas stroke
of 23.7 in and a liquid stroke of 33.2 in. The pressures of that example are gauge
pressures, 2,050 and 926 psi, and the book writes Eq. 4.19 with them as they are. A card
of the strokes and the fluid load of the example, read under 2,050 + 14.65 psi, gives
those 926 psi above the 14.65 and, with the deviation factors of rodlift (0.788 and
0.652), 22.6 in of gas and 34.3 in of liquid. On cards made from
the equations of the sample case of the handbook, the liquid is read at 72 in of the
stroke of 144 in wherever the valve is read, the card of 400 psi as gas interference and
that of 10 psi as a fluid pound. The card of a simulation gives back its intake pressure
and its stroke and, with the distance between the valves of the run, its liquid within
0.8 % for water and 1.6 % for oil with gas: the chamber of the reading is then that of
the simulator. [Scope and limitations](../scope.md#sucker-rod-pumping) says what the
reading does not tell: above all, what the intake pressure of a diagnosed card is worth.

## Related calculations

- **The pump card from a measured surface card** ([`diagnose`](../api/rodpump.md)). The
  measured position and load are the two boundary conditions at the top of the same
  wave equation, which is solved downwards: by the finite differences of Everitt and
  Jennings (1992), or by the Fourier series of Gibbs and Neely (1966). Both amplify the
  short waves of the position, which in a measured card are noise, so only its first 20
  harmonics are used.
- **Plunger slippage** ([`plunger_slippage`](../api/rodpump.md)). By default the
  equation of Patterson et al. (2007), fitted to tests with water, in bbl/d with the
  diameter $D$, the diametral clearance $C$ and the length of the plunger $L$ in inches,
  the pressure difference in psi, the viscosity in cP and $N$ strokes per minute:
  $q = 453\,(1 + 0.14\,N)\,D\,\Delta p\,C^{1.52}/(\mu L)$.
- **The intake pressure from a fluid level** ([`rodpump`](../api/rodpump.md)): the
  casinghead pressure plus the gas column and the gassy liquid column of the annulus,
  the latter after Hasan, Kabir and Rahman (1988).

## What the model does not do

- **The well is vertical, and the rods do not touch the tubing.** There is no Coulomb
  friction between rods and tubing, which matters in deviated wells.
- **The pump has no friction and no pressure loss through its valves**, and the plunger
  does not leak in `simulate` (slippage is a calculation of its own, which
  [`rod_pump_operating_point`](../api/nodal.md) takes off the rate).
- **The pressure above the plunger does not change during the cycle.** The fluid in the
  tubing is not a second wave equation: its inertia and its own pressure waves are left
  out, and its part in the damping is Lea's term.
- **The crank turns at a constant speed.** The motor slip and the inertia of the unit do
  not change the polished-rod motion.
- **The fluid in the chamber is uniform**, and no gas dissolves while the valves are
  closed.
- **A pump that fills partly holds its gas mixed with its fluid**, in the amount that
  `fillage` gives. There is no level of the liquid in the barrel and no impact of the
  plunger on it, no pump whose intake is choked, and no fillage that changes from one
  stroke to the next. Above a pump that fills very little, and above one that fills
  with a fluid that is nearly all gas, the tubing is computed as gas that carries its
  liquid, whether a gas that slow would carry it or not.

[Scope and limitations](../scope.md) says what each of these means in practice.

## References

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

Doty and Schmidt (1983, "An improved model for sucker rod pumping", *SPE J.*, 23(1),
33-41) describe a related formulation, by the method of characteristics.
