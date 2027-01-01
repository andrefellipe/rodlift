# Pressure gradient and traverse

This page states how rodlift computes the pressure along a pipe or a well: the local
flow from the fluid and the rates, the pressure gradient, the temperature, and the
numerical method of [`pressure_traverse`](../api/traverse.md) with its accuracy. The
equations of each gradient correlation are in the
[API pages of the correlations](../api/flow_correlations.md), and what each was checked
against in the [verification status](../verification.md).

## The local flow

A traverse carries constant stock-tank rates of oil and water, $q_o$ and $q_w$. At a
pressure and a temperature the [fluid model](fluid-properties.md) gives the volume
factors and the gas in solution, and the volumes that flow there are

$$q_L = q_o B_o + q_w B_w, \qquad
  q_g = \left[(R_p - R_s)\,q_o - R_w\,q_w\right] B_g ,$$

the second being zero where the liquids hold all the gas. With the area $A$ open to the
flow, the superficial velocities, the velocity of the mixture and the liquid fraction of
the flow without slip are

$$v_{sL} = \frac{q_L}{A}, \qquad v_{sg} = \frac{q_g}{A}, \qquad
  v_m = v_{sL} + v_{sg}, \qquad \lambda_L = \frac{v_{sL}}{v_m} ,$$

and the density and the viscosity of the mixture without slip are
$\rho_n = \rho_L \lambda_L + \rho_g (1 - \lambda_L)$ and
$\mu_n = \mu_L \lambda_L + \mu_g (1 - \lambda_L)$.

The liquid is one fluid for the gas-liquid correlations. Its viscosity and its surface
tension are mixed with the water fraction of the liquid, $\lambda_w = q_w B_w / q_L$
([the liquid of oil and water](fluid-properties.md#the-liquid-of-oil-and-water)), and its
density is

$$\rho_L = \rho_o\,(1 - H_w) + \rho_w\,H_w ,$$

where the water holdup of the liquid $H_w$ is $\lambda_w$ by default. The options
`"guzhov_litvinov"` and `"mukhopadhyay"` let the water slip in the oil, so that $H_w$
differs from $\lambda_w$.

In an annulus the diameter of the correlations is the hydraulic diameter, the difference
of the two diameters, with the area between them. That is the usual way to apply pipe
correlations to an annulus, and it leaves out what is particular to one; only the
laminar flow of one phase has its own solution here (see
[friction factor](#friction-factor)).

## The gradient

rodlift reports a gradient as the pressure lost per unit length in the direction of the
flow, $-dp/dL$ in Pa/m, in three parts:

$$-\frac{dp}{dL} = \left(\frac{dp}{dL}\right)_{el} + \left(\frac{dp}{dL}\right)_{f} +
                   \left(\frac{dp}{dL}\right)_{acc} .$$

The elevation part is positive where the flow goes uphill, and the friction part always
opposes the flow. The inclination $\theta$ is measured from the horizontal in the
direction of the flow, from $-\pi/2$ (vertical, downwards) to $+\pi/2$ (vertical,
upwards).

### One phase

Where the liquid fraction $\lambda_L$ is 0.999 or more the flow is liquid, and where it
is 0.001 or less it is gas, whatever the correlation chosen. With the density $\rho$,
the velocity $v$, the Moody friction factor $f$ and the diameter $d$,

$$\left(\frac{dp}{dL}\right)_{el} = \rho\,g \sin\theta, \qquad
  \left(\frac{dp}{dL}\right)_{f} = \frac{f\,\rho\,v^2}{2\,d} .$$

For liquid, $\rho$, $v$ and the viscosity are those of the liquid, and the acceleration
part is zero. For gas, the gas and the traces of liquid that it carries are one fluid
without slip: $\rho = \rho_n$ and $v = v_m$, so that the mass of the liquid is not lost,
with the viscosity of the gas. A gas expands as its pressure falls, and the acceleration
part comes from the kinetic-energy group $E_k$:

$$E_k = \frac{\rho_n\,v_m\,v_{sg}}{p}, \qquad
  -\frac{dp}{dL} = \frac{(dp/dL)_{el} + (dp/dL)_{f}}{1 - E_k} .$$

### Gas and liquid

Between those two limits the gradient is that of the chosen correlation. Each has its
own liquid holdup $H_L$, the fraction of the pipe that the liquid takes, which is larger
than $\lambda_L$ when the gas travels faster than the liquid; its own friction term; and
its own treatment of the acceleration. The methods, and the inclinations they were
developed for:

| Developed for | Methods |
|---|---|
| Upward flow in wells (45° to 90°) | `poettmann_carpenter`, `baxendell_thomas`, `fancher_brown`, `hagedorn_brown`, `hagedorn_brown_modified`, `orkiszewski`, `orkiszewski_modified`, `duns_ros`, `chierici`, `aziz_govier_fogarasi`, `hasan_kabir` |
| Upward flow, inclined and vertical (0° to 90°) | `pearson` |
| Any inclination (−90° to 90°) | `beggs_brill`, `beggs_brill_palmer`, `mukherjee_brill` |
| Pipelines (0° to 45°) | `dukler`, `dukler_eaton`, `dukler_hughmark`, `dukler_minami`, `eaton`, `lockhart_martinelli`, `olujic`, `yocum`, `oliemans` |
| Pipelines within 9° of the horizontal, not of wet gas | `guzhov` |

A traverse that uses a method at an inclination outside its range says so once, with a
`CorrelationRangeWarning`. The ranges are those of
[`correlation_limits`](../api/flow_correlations.md).

### Critical flow

As $E_k$ approaches 1 the gradient grows without bound: the mixture reaches the velocity
at which a pressure change no longer travels upstream, and such a flow cannot exist
along a pipe. $E_k$ is capped at 0.95, and a gradient computed at the cap is flagged
(`critical_flow`). It is not a prediction of the correlation, and a traverse stops there
with the status `"critical_flow"`.

### Friction factor

The Moody friction factor $f$ is a function of the Reynolds number $Re$ and the relative
roughness $\varepsilon/d$ ([`moody_friction_factor`](../api/flow_friction.md)):

- **Laminar flow**, up to $Re$ = 2100: $f = 64/Re$. In an annulus $f = 4F/Re$ with the
  Reynolds number on the hydraulic diameter, where $F$ follows from the exact solution
  of laminar flow between two cylinders, on one axis or not
  ([`annulus_friction_geometry`](../api/flow_friction.md)); $F$ = 16 for a pipe.
- **Turbulent flow**: Colebrook's (1939) equation,

    $$\frac{1}{\sqrt{f}} = -2 \log_{10}\!\left(\frac{\varepsilon/d}{3.7} +
                            \frac{2.51}{Re\,\sqrt{f}}\right) ,$$

    solved by Newton's method for $1/\sqrt{f}$ until the step is below $10^{-13}$ of the
    value.

- **Very rough walls**, $\varepsilon/d \ge 0.05$: the extension of Duns and Ros (1963),
  $f = 4\left[\left(4 \log_{10}(0.27\,\varepsilon/d)\right)^{-2} +
  0.067\,(\varepsilon/d)^{1.73}\right]$.

Some correlations prescribe a friction factor of their own, which their API pages give.

## Temperature

The fluid properties need a temperature at every point. There are three ways to give it.

**The surroundings.** By default the fluid is at the temperature of its surroundings,
which runs from the temperature given at the inlet to that at the outlet: linearly in
elevation in a well, a geothermal gradient (Brill and Mukherjee 1999, Eq. 2.104), and
linearly in the distance along a level pipe or a line over hills. A pipe is taken for a
well when its net rise is at least half of the height that it travels, up and down.

**A relaxation distance.** With `temperature_model="shiu_beggs"` the fluid of a well
enters at the temperature of the surroundings and then lags behind them. In each
straight section, with the distance $s$ from the inlet, the start of the section $s_0$,
the surrounding temperature $T_e$ and the rate $g_T$ at which it falls along the section
(the geothermal gradient times $\sin\theta$; Brill and Mukherjee 1999, Eq. 2.113),
Ramey's (1962) solution reads (Shiu and Beggs 1980, Eq. 2)

$$T(s) = T_e(s) + A\,g_T + \left[T(s_0) - T_e(s_0) - A\,g_T\right] e^{-(s - s_0)/A} .$$

The relaxation distance $A$ is the correlation of Shiu and Beggs (1980, Table 2), in ft
with the mass rate $w$ in lbm/s, the diameter $d$ in inches, the wellhead pressure
$p_{wh}$ in psig and the density of the stock-tank liquid $\rho_L$ in lbm/ft³:

$$A = 0.0063\,w^{0.4882}\,d^{-0.3476}\,p_{wh}^{0.2219}\,
      {}^\circ\mathrm{API}^{0.2519}\,\gamma_g^{4.7240}\,\rho_L^{2.9150} ,$$

or, without the wellhead pressure,
$A = 0.0149\,w^{0.5253}\,d^{-0.2904}\,{}^\circ\mathrm{API}^{0.2608}\,\gamma_g^{4.4146}\,
\rho_L^{2.9303}$. Each section has its own $A$, from its diameter.

**A profile of your own.** A function of the distance from the inlet, for example a
measured temperature log, replaces both.

In all three the temperature does not depend on the pressure being computed: the
traverse solves for the pressure alone. There is no energy balance of the fluid, and so
no cooling of an expanding gas.

## The traverse

### One segment

The pressure is known at one end of the pipe, and the march goes from there, with the
flow or against it. Over a segment of length $\Delta L$ the pressure change is the
gradient at the middle of the segment times its length, and the gradient depends on the
pressure there. With the pressure $p_0$ at the start of the segment and the temperature
$\bar{T}$ at its middle, the pressure change $\Delta p$ solves

$$\Delta p = g(\Delta p) = \left(-\frac{dp}{dL}\right)_{\,\bar{p},\,\bar{T}} \Delta L,
  \qquad \bar{p} = p_0 \mp \tfrac{1}{2}\,\Delta p ,$$

with the minus sign when marching with the flow. This is the iteration on a segment of
Brill and Mukherjee (1999, ch. 1), made safe against the cases in which plain
substitution fails:

1. The first guess is the gradient of the last segment (0.2 psi/ft at the start), and
   the first update is the substitution $\Delta p \leftarrow g(\Delta p)$.
2. Later updates are secant steps on $h(\Delta p) = g(\Delta p) - \Delta p$, limited to
   eight times $|h|$ beyond the last trial.
3. Once $h$ has been seen with both signs, the root is bracketed: a step that would
   leave the bracket, or that follows a trial which did not halve $|h|$, is a bisection.
4. A trial that did not reduce $|h|$ before there is a bracket is followed by the damped
   update $\Delta p \leftarrow \tfrac{1}{2}\left(g(\Delta p) + \Delta p\right)$.

The segment is solved when $|h| \le 10^{-6}\,|\Delta p|$ (`tolerance`); when the
traverse chooses its steps, to `error_tolerance` where that is smaller, down to
$10^{-8}$. If the bracket closes to that width while $|h|$ stays large, $g$ jumps across
the solution, as it can where the flow regime changes inside the segment, and there is
no pressure change that satisfies the equation. The segment then ends where the pressure
at its middle is that of the jump, and the jump of $h$ across the bracket, the jump of
the gradient times the length of the segment, is the error that this can cause in its
pressure change. With equal segments the segment is kept when that is within the error
allowed, `error_tolerance` of the pressure, and the result says where such segments are
in `diagnostics`; otherwise it is reported as `"not_converged"`. With chosen steps the
error estimate of the step judges it.

### The steps

The mid-point rule is of second order where the gradient is smooth: halving the
segments divides the error of the end pressure by four. Across a jump of the gradient,
at a change of flow regime, it is only of first order, wherever the jump falls inside a
segment, and with equal segments the end pressure then moves in small steps as the rate
or the starting pressure moves the jump from one segment to the next.

By default the traverse therefore chooses its steps. Each step is solved once whole, and
again as two halves, which are the result. Its error is estimated as

$$e = \frac{|p_{2} - p_{1}|}{3} +
    \frac{\Delta L}{4}\cdot\frac{3}{2}\left(\left|g_a - \left[g_0 + \tfrac{1}{3}(g_b - g_0)\right]\right| +
    \left|g_b - \left[g_a + \tfrac{2}{3}(g_1 - g_a)\right]\right|\right) + r_a + r_b ,$$

where $p_1$ and $p_2$ are the end pressures of the whole step and of the two halves;
$g_0$, $g_a$, $g_b$ and $g_1$ are the friction and elevation gradients at the start, at
the middles of the two halves and at the end of the step; and $r_a$, $r_b$ are what the
segment solver left of $|h|$ in the two halves. The first term is the usual estimate for
a method of second order. The second measures how far the four gradients are from lying
on a line: it is the size of a jump inside the step, wherever it lies, times a quarter
of the step. It is there because a long step can settle on the far side of a regime
change and agree with its halves all the same.

Where the gradient on each side of a jump takes the pressure back across it, the
pressure of the pipe stays at that of the jump, which moves along the pipe with the
temperature and the elevation: in one well of 400 m, from 68 to 337 m along the boundary
between the segregated and intermittent flow of Beggs and Brill. The whole step and its
halves then all end at the jump, their gradients alternate between its two sides, and
what the solver left of $|h|$ is the jump again: neither is an error of a pressure that
the jump itself sets. The error of such a step is the first term alone, which measures
how well the step follows the pressure of the jump, and the result says where in
`diagnostics`. The pressure stays at the jump while the jump moves along the pipe at a
rate between the gradients on its two sides, and leaves it where the rate leaves that
range. Each of the three segments sees that at its middle only, so a step is taken as
one that follows the jump only if the jump still holds the pressure at its end: a
parabola through the pressures of the jump at the middles of the three segments gives
the pressure of the jump there and the rate at which it moves, and the gradient is
evaluated on the two sides of that pressure. The error of a step at whose end the
pressure has left the jump is estimated by both terms, and the step is shortened until
it ends near where the pressure leaves.

A step is accepted when $e \le \epsilon\,\min(p_0, p_{end})$, with $\epsilon$ =
`error_tolerance` ($10^{-4}$ by default). The next step, and a step that is tried again,
has the length

$$\Delta L_{new} = 0.9 \left(\frac{\epsilon\,p}{e}\right)^{1/3} \Delta L ,$$

which grows by at most four times after an accepted step and shrinks to between a tenth
and a half after a refused one. The first step of a pipe section is a sixteenth of its
length, no step straddles two sections, and no step is shorter than $10^{-8}$ of the
pipe. The steps shrink to centimetres where the pipe crosses a change of flow regime and
grow again after it. `error_tolerance` is at least $10^{-12}$: below it the error of a
step nears the rounding of the pressure in double precision.

A traverse that chooses its steps evaluates the gradient at most 100,000 times and 1,000
more for each section of the pipe; a step costs three solutions of a segment, of a few
evaluations each. At that bound it marches the rest of the pipe in equal segments, of a
sixteenth of a section at most, without an estimate of their error, and says so with a
warning; the status is `"not_converged"` and `pressure_error` is NaN. In 5,643 random
traverses with chosen steps over all the correlations the most was 11,654 evaluations.

It does the same after 20 steps kept, at the smallest step, with an error estimate above
the one that `error_tolerance` allows. The result is `"not_converged"` from the first of
them, and where the smallest step is too long everywhere, as at a rate that no pipe
carries, thousands more change nothing of that. In 3,800 random traverses of ordinary
wells none kept more than two.

`segments=n` asks for equal segments instead, for nodes at fixed places: exactly `n`,
at least one in each section of the pipe, the rest shared by the sections in proportion
to their lengths (by the largest remainders), and equal within a section.

### Where a traverse stops

A step that cannot be solved is halved before the traverse gives up, so that it stops
where the pipe does not allow the flow and not where a long step overshot. The result
then holds the part computed so far and a status other than `"ok"`:

| Status | Meaning |
|---|---|
| `"below_atmospheric"` | the pressure would fall below one standard atmosphere before the end, or below the start pressure where that is lower |
| `"critical_flow"` | the kinetic-energy group reached its cap |
| `"out_of_correlation_domain"` | the correlation, or the fluid model, has no value at a state of the march |
| `"not_converged"` | a segment, or the error estimate at the smallest step, did not meet its tolerance; a jump inside an equal segment can cause more error than `error_tolerance` allows; or the traverse reached its bound of work |

### Accuracy

`pressure_error` of the result is the sum of the estimates of the steps. It is an
estimate and not a bound: in 887 random wells over all the correlations, the error of
the end pressure was 0.18 of it at the median and above it in two wells, by up to 18 %.
With the default tolerance the end pressure of a 2,000 m well is typically within 1 to
2 kPa of the converged value. Where the pressure follows a jump the errors of the steps
do not add up, since the jump sets the pressure again at each step, and the sum
overstates the error: in the well of 400 m above it is 1,469 Pa, and the end pressure is
32 Pa from that of a tolerance a thousand times smaller.

That is the error of the numerical method. The error of the result against a measured
pressure is that of the correlation and of the fluid properties, which is far larger,
and differs from one correlation to the next for the same well:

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
hb.end_pressure / 1e6            # MPa at the bottom (about 14.4)
bb.end_pressure / 1e6            # MPa (about 15.3)
hb.pressure_error / 1e3          # kPa, the estimate of the numerical error (about 5.4)
```

[Scope and limitations](../scope.md) compares ten of the methods with two published sets
of measured wells, under *The default method for wells*.

### A hilly pipeline

A pipeline that is level on average does not recover in its descents the liquid head
that it spends in its climbs. `flanigan_rise`, the sum of the climbs $\sum h$ of a line
of length $L$, adds Flanigan's (1958) term to the elevation gradient of every level
segment with gas and liquid:

$$\left(\frac{dp}{dL}\right)_{el} = F_E\,\rho_L\,g\,\frac{\sum h}{L}, \qquad
  F_E = \frac{1}{1 + 0.3264\,v_{sg}^{1.006}} \quad (v_{sg} \text{ in ft/s}) .$$

## What the model does not do

- The flow is steady. Slugging in time, start-up and shut-in are outside it.
- The temperature is given or follows the surroundings; there is no energy balance.
- The flow pattern of a correlation is its own map, drawn for pipes. In an annulus only
  the hydraulic diameter stands for the geometry.
- A correlation is a fit to the pipes, fluids and rates of its authors.
  [Scope and limitations](../scope.md) says more about the limits.

## References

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

The papers of the gradient correlations are listed in their
[API pages](../api/flow_correlations.md).
