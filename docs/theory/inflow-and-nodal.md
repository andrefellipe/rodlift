# Inflow and nodal analysis

This page states the inflow performance relationships of
[`rodlift.inflow`](../api/inflow.md) and how [`rodlift.nodal`](../api/nodal.md) finds
the rate at which a well works: of a flowing well, with the
[pressure traverse](pressure-gradient.md) of its tubing, and of a rod-pumped well, with
the [simulation of its pump](rod-pump.md).

## Inflow performance

An inflow performance relationship gives the stock-tank rate $q$ that the reservoir
delivers at a flowing bottomhole pressure $p_{wf}$, for an average reservoir pressure
$p_r$. The published curves are written with ratios of pressures and of rates, so they
do not depend on the units. Below, $x = p_{wf}/p_r$.

### Constant productivity index

For a liquid of one phase (above the bubble point, or water), the rate is proportional
to the drawdown:

$$q = J\,(p_r - p_{wf}) .$$

For steady radial flow, Darcy's law gives the productivity index from the properties of
the reservoir ([`radial_productivity_index`](../api/inflow.md)), in SI units:

$$J = \frac{2\pi\,k\,h}{\mu\,B\left[\ln(r_e/r_w) + s\right]} ,$$

with the permeability $k$, the net thickness $h$, the viscosity $\mu$ and the volume
factor $B$ of the liquid, the radii of the drainage area and of the wellbore, and the
skin $s$.

### Vogel's curve and Standing's flow efficiency

Below the bubble point gas comes out of solution in the reservoir, and the rate grows
less and less with the drawdown. For solution-gas drive reservoirs Vogel (1968) gave
the curve

$$\frac{q}{q_{max}} = V(x) = 1 - 0.2\,x - 0.8\,x^2 .$$

Standing (1970) extended it to damaged and stimulated wells with the flow efficiency
$FE$, the ratio of the ideal to the actual drawdown: the well flows like an undamaged
one at the pressure $p_r - FE\,(p_r - p_{wf})$,

$$q = q_{max}^{FE=1}\;V(x'), \qquad x' = 1 - FE\,(1 - x) .$$

For $FE > 1$ and pressures below $p_r\,(1 - 1/FE)$, $x'$ would be negative and Standing's
curves have no values. The rate is held at its maximum there, and a well test in that
zone, which cannot place the curve, gets a warning.

### Fetkovich's equation

Fetkovich (1973) applied the back-pressure equation of gas wells to oil wells:

$$q = C\left(p_r^2 - p_{wf}^2\right)^n = q_{max}\left(1 - x^2\right)^n .$$

One test gives $q_{max}$ for a chosen exponent. Two or more give both, by least squares
on the straight line of $\ln q$ against $\ln(p_r^2 - p_{wf}^2)$.

### The composite curve

For a reservoir above the bubble point $p_b$ that is drawn down below it, and for oil
with water, `CompositeIPR` is Brown's composite curve as Takacs (2015, Eqs. 2.53 to
2.60) gives it, for the liquid rate $q$, with the water cut $f_w$ and $f_o = 1 - f_w$:

- up to $q_b = J\,(p_r - p_b)$, and for water alone, the straight line
  $p_{wf} = p_r - q/J$;
- from $q_b$ to the maximum rate of the oil curve, $q_{o,max} = q_b + J\,p_b/1.8$, the
  straight line and Vogel's curve below the bubble point, weighted by the water cut:

    $$p_{wf} = f_w\left(p_r - \frac{q}{J}\right) +
      f_o\,\frac{p_b}{8}\left[-1 + \sqrt{81 - 80\,\frac{q - q_b}{q_{o,max} - q_b}}\,\right] ;$$

- beyond $q_{o,max}$, a straight line down to $p_{wf} = 0$.

The factor 1.8 makes the slope of Vogel's curve at the bubble point equal to that of the
straight line, and the expression in brackets is Vogel's curve solved for the pressure.

**The slope of the last part** is that of the curve where it ends, $(f_w + 9\,f_o)/J$,
so that the slope of the composite curve has no jump there. Takacs' Eq. 2.59 takes the
same slope numerically, as the secant of the curve over the last 0.1 % of $q_{o,max}$,
which is 2 % lower in his Example 2.15 and lower the further the reservoir pressure is
above the bubble point.

With no water the curve is the usual combination of a constant productivity index and
Vogel's curve. With a reservoir pressure below the bubble point, $p_b$ is replaced by
$p_r$. A test below the bubble point places the curve by bisection on $J$.

### Three phases

Wiggins (1994) gives one curve for the oil and one for the water of a well that
produces oil, water and gas:

$$\frac{q_o}{q_{o,max}} = 1 - 0.52\,x - 0.48\,x^2, \qquad
  \frac{q_w}{q_{w,max}} = 1 - 0.72\,x - 0.28\,x^2 .$$

## Nodal analysis

The production system is divided at a node. Upstream, the reservoir delivers a rate at
the pressure of the node; downstream, the well needs a pressure at the node to take that
rate to the surface. The well works where the two agree (Mach, Proaño and Brown 1979;
Brown and Lea 1985).

### A flowing well

The node is the bottom of the well. The inflow curve is $p_{wf}(q)$ of the relationship,
and the outflow curve the bottomhole pressure of a traverse down the tubing from the
wellhead pressure ([`tubing_outflow`](../api/nodal.md)), which has no value where the
traverse cannot reach the bottom.

[`operating_point`](../api/nodal.md) looks for the rate at which the difference
$g(q) = p_{inflow}(q) - p_{outflow}(q)$ changes sign:

1. $g$ is computed at 40 rates (by default) up to the maximum rate of the inflow curve.
2. The crossing of **highest rate** where $g$ goes from positive to negative is refined
   by bisection, to a relative tolerance of $10^{-6}$ on the rate. An outflow curve that
   first falls and then rises with the rate can cut the inflow curve twice, and only the
   higher rate is a stable operating point: there, a rate that is a little higher needs
   more pressure than the reservoir gives, and falls back. If $g$ is positive again at
   the maximum rate, that is a second stable state: the crossing is returned, and a
   diagnostic of the result names the second.
3. Without such a crossing, a well whose $g$ is positive at the maximum rate produces
   that rate once it flows: `"inflow_above_outflow"`, or `"ok"` if the curves meet
   there. At lower rates $g$ may be negative, as for a well that has to be unloaded
   before it flows.
4. If the outflow curve is above the inflow curve at every rate, lower rates are tried
   by halving the first one twenty times, before the well is reported as not flowing.
   An outflow curve that has a value at none of these rates is `"outflow_undefined"`.

A change of sign is not always an intersection. The result is `"ok"` only if the two
curves agree, at both ends of the last interval of the bisection, within 100 times the
tolerance times the reservoir pressure (0.01 % of it by default). Otherwise the status
says what was found: the outflow curve ends below the inflow curve
(`"outflow_undefined"`), one of the curves jumps (`"discontinuous"`), the inflow curve
is above the outflow curve at the maximum rate (`"inflow_above_outflow"`), or the
outflow curve is above the inflow curve at every rate (`"no_flow"`).

What the outflow curve reported at the rates of the search is in the `diagnostics` of
the result, each text once: a traverse that stopped, a state outside the range of a
correlation, a maximum rate of the inflow at which the liquid alone would flow at
100 m/s or more. They say why a search found no crossing. None of them is issued as a
warning, also where they concern the rate that is returned.

The tolerance is at least $2.2 \times 10^{-16}$, the distance from 1 to the next number
of double precision: two rates that a computer tells apart are $1.1 \times 10^{-16}$ to
$2.2 \times 10^{-16}$ of their size from each other, and the interval of a bisection
cannot close below that. So the search has a bound on its work: the outflow curve is
computed at the rates of step 1 and at no more than 75 others, the 20 of step 4 and the
steps of one bisection. The smallest numbers of double precision are a fixed distance
apart, $5 \times 10^{-324}$, and the tolerance of a rate below $2.5 \times 10^{-318}$ m³/s
(by default) is less than half of that, which a computer holds as zero: there the
bisection ends at two rates next to each other, a diagnostic of the result names them,
and the status follows from the same rule.

### A rod-pumped well

The node is the pump intake, as in Schmidt and Doty (1989). At an intake pressure $p$:

- the reservoir supplies $q_{inflow}(p + \Delta p)$, with the pressure $\Delta p$ of the
  fluid between the pump intake and the perforations;
- the pump delivers the stock-tank liquid of the fluid that it takes in over its
  effective stroke, from a [simulation](rod-pump.md#the-pump) at that intake pressure,
  less the slippage.

The delivery of the pump rises with the intake pressure, and the supply falls.
[`rod_pump_operating_point`](../api/nodal.md) finds the intake pressure where they agree
by bisection between the lowest intake pressure allowed and that of the static well,
$p_r - \Delta p$, to a relative tolerance of $10^{-3}$ on the rate. Every step of the
bisection is one simulation of the pump.

**Slippage.** The liquid that slips past the plunger on the upstroke comes back into the
barrel and fills part of it in place of fluid from the well. The volume $V$ that the
pump takes in per unit of time is shared between the two (Takacs 2015, Eq. 4.91), and
the liquid delivered falls in proportion to the volume that is left for the fluid of the
well:

$$q = q_{pump}\,\max\!\left(1 - \frac{q_{slip}}{V},\; 0\right) .$$

With free gas at the intake, a volume of slippage takes the place of that volume of gas
and liquid together, so the liquid delivered falls by less than the slippage.

The slippage of each simulation is that of the method chosen
([`plunger_slippage`](../api/rodpump.md)) under the pressure across its plunger, the
discharge pressure less the intake pressure tried. A method that takes the pumping speed
is given that of the motion. The laminar one is also given the stroke of the plunger in
its barrel in that simulation, for the drag of the moving plunger.

**A pumped-off well.** A pump that could lift more than the reservoir supplies at the
lowest intake pressure allowed has no such balance. The well then produces what the
reservoir supplies at that pressure, and the pump
[fills partly](rod-pump.md#the-pump-that-fills-partly): the rest of what it takes in is
gas at the intake pressure. The pump that fills delivers the supply or more, and a pump
with no fluid of the well in what it takes in delivers nothing. A second bisection, on
the fillage at that intake pressure, finds a fillage at which the delivery equals the
supply, and the pump of the result is the simulation at that fillage. The delivery need
not fall with the fillage at every step, so more than one fillage can balance the
reservoir, and the search returns one of them. The slippage is shared with the fluid of
the well as in a pump that fills.

The gas is taken at the intake pressure in any amount: there is no gas balance of the
annulus. It goes up the tubing with the fluid and lightens it: little where the level of
the well is at the pump, with an intake pressure of a few bar, and much where a lowest
intake pressure of several megapascals was asked for, since the gas that fills a volume
is roughly in proportion to its pressure. The fillage that would deliver the supply can
then leave the discharge pressure of the pump at or below its intake pressure. The well
would flow through the pump, which the simulator does not model: the point has no
fillage, and a warning says so. A reservoir that supplies very little comes to the same
by another way: at the fillage that would deliver so little, next to no liquid flows in
the tubing, and its traverse takes it as
[gas that carries its liquid](rod-pump.md#the-pump-that-fills-partly), with the pressure
of a column of gas above the pump. In a well with 4 MPa at the lowest and 1 MPa at the
wellhead, whose pump delivers 40 m³/d when it fills, a reservoir that supplies
0.12 m³/d has a fillage, 0.0040, and one that supplies 0.10 m³/d has none.

The point has no fillage in three more cases, each with its warning. The delivery can
jump past the supply between two neighbouring fillages. The simulator can have no run of
the pump at a fillage, as with a correlation of the tubing that has no value for that
much gas: such a fillage counts as one at which the pump delivers less than the supply,
and the search goes on above it; if it ends next to the fillages refused, the pump
returned is the one just above them, which delivers more than the supply, and what the
simulator reported at the fillage refused comes with its warnings. And a reservoir that
supplies next to nothing, none within the tolerance, is balanced by any pump that
delivers nothing: one through whose valves no fluid goes, or one that takes in no more
than the liquid that slips past its plunger. The search does not take such a pump for
that of the well.

**What else can be found.** The result is `"ok"` only for a balance of a pump that runs
normally. The other statuses:

- `"pumped_off"`: at the lowest intake pressure allowed the pump could lift more than
  the reservoir supplies. The well produces what the reservoir delivers there, with a
  pump that fills partly: the result has its `fillage`, and `pump` is the simulation of
  the pump filled so. Where no fillage was found the `fillage` is NaN, and `pump` is the
  simulation at which the search ended, or the one just above the fillages that the
  simulator refused.
- `"flowing"`: the balance is at an intake pressure not below the discharge pressure of
  the pump, where both valves stay open and the well flows through the pump. The rate is
  a lower bound.
- `"pump_tagging"`: the plunger reaches the standing valve at the balance, or in the
  pump of a pumped-off well as it fills. The point is that of the same pump with the
  valve spacing that it lacks.
- `"not_pumping"`: no fluid goes through the valves at any intake pressure up to the
  static pressure: the well does not produce.
- `"not_converged"`: the delivery jumps past the supply and no pressure balances them.

## The equations in code

```python
import math

from rodlift.inflow import (
    CompositeIPR, FetkovichIPR, LinearIPR, VogelIPR, WigginsIPR, radial_productivity_index,
)
from rodlift.nodal import operating_point

DAY = 86400.0

# Vogel's curve through a test of 100 m³/d at 12 MPa, in a reservoir at 20 MPa.
vogel = VogelIPR.from_test(20e6, 100 / DAY, pressure=12e6)
vogel.max_rate * DAY                                      # m³/d (about 168.9)
100 / (1 - 0.2 * 0.6 - 0.8 * 0.6**2)                      # the same by hand (about 168.9)

# Standing: a flow efficiency of 0.7 moves the pressure ratio from 0.6 to 0.72.
damaged = VogelIPR(20e6, 100 / DAY, flow_efficiency=0.7)
damaged.rate(12e6) * DAY                                  # m³/d (about 44.1)
100 * (1 - 0.2 * 0.72 - 0.8 * 0.72**2)                    # (about 44.1)

# Fetkovich with n = 1 at half the reservoir pressure, beside Vogel's curve.
FetkovichIPR(20e6, 1.0, exponent=1.0).rate(10e6)          # (about 0.75)
VogelIPR(20e6, 1.0).rate(10e6)                            # (about 0.70)

# The composite curve: q_b = J (p_r - p_b), q_o,max = q_b + J p_b / 1.8.
J = 2.0e-10                                               # m³/s/Pa
dry = CompositeIPR(25e6, J, bubble_point=15e6)
dry.bubble_point_rate * DAY                               # m³/d (about 172.8)
dry.max_oil_rate * DAY                                    # m³/d (about 316.8)
# Half-way down from the bubble point, Vogel's 0.7 of the rate below it.
(dry.rate(7.5e6) - dry.bubble_point_rate) / (dry.max_oil_rate - dry.bubble_point_rate)  # (about 0.700)
# With 40 % of water the last part has the slope (f_w + 9 f_o)/J.
wet = CompositeIPR(25e6, J, bubble_point=15e6, water_cut=0.4)
wet.slope * J                                             # (about 5.8)
wet.max_rate * DAY                                        # m³/d (about 324.7)

# Wiggins at half the reservoir pressure: oil and water.
WigginsIPR(20e6, 100 / DAY, max_water_rate=50 / DAY).rate(10e6) * DAY   # m³/d (about 90.5)
100 * (1 - 0.26 - 0.12) + 50 * (1 - 0.36 - 0.07)          # (about 90.5)

# Darcy's law for steady radial flow.
index = radial_productivity_index(
    permeability=5e-14, thickness=10.0, viscosity=2e-3, volume_factor=1.2,
    drainage_radius=300.0, wellbore_radius=0.1, skin=2.0,
)
index * 1e10                                              # 1e-10 m³/s/Pa (about 1.308)
2 * math.pi * 5e-14 * 10.0 / (2e-3 * 1.2 * (math.log(3000.0) + 2.0)) * 1e10   # (about 1.308)

# An operating point with an answer in closed form: two straight lines.
inflow = LinearIPR.from_test(20e6, 100 / DAY, pressure=12e6)
point = operating_point(inflow, lambda q: 6e6 + 2e9 * q)
point.rate * DAY                                          # m³/d (about 135.7)
(20e6 - 6e6) / (1 / inflow.productivity_index + 2e9) * DAY   # (about 135.7)
point.pressure / 1e6                                      # MPa (about 9.14)
```

[Getting started](../getting-started.md) draws the two curves of a flowing well, and
[Designing a rod-pumped well](../well-design.md) works through a rod-pumped one.

## What the model does not do

- **The inflow curves are for a stabilised well at one stage of depletion.** There is no
  transient flow, and no forecast of the reservoir pressure or of the curve in time.
- **The curves are for a vertical well in boundary-dominated flow.** No curve for
  horizontal wells is implemented.
- **A curve with a water cut is for that water cut.** `rod_pump_operating_point` refuses
  a composite curve made for another water cut than that of the fluid.
- **The fluid below the pump** enters as one pressure difference that the user gives; it
  is not computed from a traverse of the casing.
- **A well that flows through its pump is reported, not modelled.**
- **A pumped-off pump takes its gas at the intake pressure, in any amount.** No gas
  balance of the annulus limits it, and the level of the well does not change from one
  stroke to the next.
- **One operating point.** The lower of two intersections of a flowing well is not
  returned, and nothing is said of how the well gets from one state to another.

[Scope and limitations](../scope.md) says more.

## References

- Brown, K.E. (1984). *The Technology of Artificial Lift Methods*, Vol. 4. PennWell,
  Tulsa (the composite curve; as given by Takacs 2015).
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
