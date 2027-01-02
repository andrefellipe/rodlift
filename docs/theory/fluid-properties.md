# Fluid properties

This page states the equations of the black-oil model of `rodlift.pvt`: what
[`BlackOil.properties`](../api/black_oil.md) computes at a pressure and a temperature, and
how. The correlations themselves, each with the equation of its paper, are in the API
pages of [oil](../api/oil.md), [gas](../api/gas.md), [water](../api/water.md) and the
[liquid mixture](../api/liquid.md); what each was checked against is in the
[verification status](../verification.md).

Inside the library every correlation keeps the units of its paper. On this page an
equation that is dimensionally consistent is written without units, and an empirical one
names the units of its source.

## The model

A black-oil fluid is made of three components, each defined at standard conditions
($p_{sc}$ = 101,325 Pa and $T_{sc}$ = 60 °F): stock-tank oil, gas and water. At a
pressure $p$ and a temperature $T$ the oil holds part of the gas in solution, the water
holds a little, and the rest is free gas. The state is described by volume ratios to
standard conditions:

| Symbol | Meaning | Field of the result |
|---|---|---|
| $R_s$ | gas in solution in the oil, per volume of stock-tank oil | `rs` |
| $B_o$ | volume of the oil with its gas, per volume of stock-tank oil | `bo` |
| $R_w$ | gas in solution in the water, per volume of water at the surface | `rw` |
| $B_w$ | volume of the water, per volume at the surface | `bw` |
| $B_g$ | volume of the free gas, per volume at standard conditions | `bg` |
| $z$ | compressibility factor of the free gas | `z` |

The fluid is given by the gravity of its oil (°API), the gravity of its gas $\gamma_g$
(air = 1), the producing gas-oil ratio $R_p$ (`gor`, per volume of stock-tank oil), the
water cut $f_w$ of the stock-tank liquid, the gravity of its water $\gamma_w$ and,
optionally, the mole fractions of N₂, CO₂ and H₂S in the gas. The specific gravity of the
oil is

$$\gamma_o = \frac{141.5}{131.5 + {}^\circ\mathrm{API}} .$$

## Gas

### Pseudo-critical properties

The pseudo-critical pressure and temperature of the hydrocarbon part of the gas are
Standing's (1977) for natural gases, in psia and °R:

$$p_{pc} = 677 + 15\,\gamma_{hc} - 37.5\,\gamma_{hc}^2, \qquad
  T_{pc} = 168 + 325\,\gamma_{hc} - 12.5\,\gamma_{hc}^2 ,$$

with the gravity of the hydrocarbons alone,

$$\gamma_{hc} = \frac{\gamma_g - 0.967\,y_{N_2} - 1.52\,y_{CO_2} - 1.18\,y_{H_2S}}
                     {1 - y_{N_2} - y_{CO_2} - y_{H_2S}} .$$

The non-hydrocarbon components enter by Kay's (1936) rule, a mole-fraction average with
their critical properties (N₂: 493.1 psia, 227.3 °R; CO₂: 1071 psia, 547.6 °R; H₂S:
1306 psia, 672.4 °R), and the result is corrected for the acid gases after Wichert and
Aziz (1972). With $A = y_{CO_2} + y_{H_2S}$ and $B = y_{H_2S}$,

$$\varepsilon = 120\,(A^{0.9} - A^{1.6}) + 15\,(B^{0.5} - B^{4}), \qquad
  T'_{pc} = T_{pc} - \varepsilon, \qquad
  p'_{pc} = \frac{p_{pc}\,T'_{pc}}{T_{pc} + B\,(1 - B)\,\varepsilon} .$$

A gas whose hydrocarbons would be lighter than methane ($\gamma_{hc}$ < 0.55) is reported
with a `CorrelationRangeWarning`.

### Compressibility factor

The factor $z$ is that of Dranchuk and Abou-Kassem (1975), an equation of state with
eleven constants fitted to the chart of Standing and Katz. With the pseudo-reduced
pressure $p_r = p/p'_{pc}$ and temperature $T_r = T/T'_{pc}$, and the reduced density

$$\rho_r = \frac{0.27\,p_r}{z\,T_r} ,$$

it reads

$$z = 1 + C_1\,\rho_r + C_2\,\rho_r^2 - C_3\,\rho_r^5 +
      C_4\,\rho_r^2\,(1 + A_{11}\rho_r^2)\,e^{-A_{11}\rho_r^2} ,$$

$$C_1 = A_1 + \frac{A_2}{T_r} + \frac{A_3}{T_r^3} + \frac{A_4}{T_r^4} + \frac{A_5}{T_r^5},
  \quad C_2 = A_6 + \frac{A_7}{T_r} + \frac{A_8}{T_r^2},
  \quad C_3 = A_9 \left(\frac{A_7}{T_r} + \frac{A_8}{T_r^2}\right),
  \quad C_4 = \frac{A_{10}}{T_r^3} ,$$

with $A_1 \ldots A_{11}$ = 0.3265, −1.0700, −0.5339, 0.01569, −0.05165, 0.5475, −0.7361,
0.1844, 0.1056, 0.6134, 0.7210.

**Numerical method.** The equation is implicit in $z$. rodlift solves

$$f(\rho_r) = \rho_r\,T_r\,z(\rho_r) - 0.27\,p_r = 0$$

for the reduced density. Below $T_r$ = 1.0217, computed from the constants, an isotherm
of the equation has a stretch in which the pressure falls as the density rises, so that
$f$ has three roots at some pressures; the gas is the smallest one. Where it ends, $z$
falls to the dense root between neighbouring pressures (by 0.17 just above $T_r$ = 1.0
and 0.06 at 1.02); above 1.0217 $f$ has one root. The function is therefore first evaluated at 600 densities in
$(0, 3]$, the first change of sign gives a bracket, and Newton's method is run inside
it: a step that leaves the bracket, or that meets a slope that is not positive, is
replaced by a bisection. The iteration stops when the density moves by less than
$10^{-12}$. Without a change of sign there is no root, $z$ is NaN and a
`ConvergenceWarning` says so.

**Range.** The authors give 1.0 < $T_r$ ≤ 3.0 and 0.2 ≤ $p_r$ < 30. Outside it, and up
to $T_r$ = 1.022 (the limit of one root, rounded up), the value is returned with a
`CorrelationRangeWarning`, except below $p_r$ = 0.2: every term
beyond 1 carries a power of the density, so $z \to 1$ as the pressure falls.

### Volume, density and viscosity

The gas law gives the volume factor and the density of the free gas, with the molar mass
of air $M_{air}$ = 28.97 g/mol and the gravity of the free gas $\gamma_{gf}$
([below](#the-gravity-of-the-free-and-of-the-dissolved-gas)):

$$B_g = \frac{p_{sc}}{T_{sc}}\,\frac{z\,T}{p}, \qquad
  \rho_g = \frac{p\,M_{air}\,\gamma_{gf}}{z\,R\,T} .$$

The viscosity is that of Lee, Gonzalez and Eakin (1966), in cP with $T$ in °R, the
density in g/cm³ and the molar mass $M = 28.97\,\gamma_{gf}$:

$$\mu_g = 10^{-4}\,K \exp\!\left(X \rho_g^{\,Y}\right), \quad
  K = \frac{(9.4 + 0.02\,M)\,T^{1.5}}{209 + 19\,M + T}, \quad
  X = 3.5 + \frac{986}{T} + 0.01\,M, \quad Y = 2.4 - 0.2\,X .$$

## Oil

### Saturated oil

The bubble point $p_b(T)$ is the pressure at which the oil holds all of the produced
gas: the chosen correlation of the solution gas-oil ratio, solved for the pressure at
$R_s = R_p$. It is not taken below standard pressure, which is also the bubble point of
an oil without gas.

Below the bubble point, $R_s$ is the correlation's value at $p$ and $T$, kept between 0
and $R_p$, and $B_o$ is the correlation's value at that $R_s$. The choices are those of
[`Correlations`](../api/black_oil.md):

| Property | Methods (the first is the default) |
|---|---|
| $R_s$ and $p_b$ | Standing, Lasater, Vazquez and Beggs, Glasø, Kartoatmodjo and Schmidt |
| $B_o$, saturated | Standing, Vazquez and Beggs, Glasø, Kartoatmodjo and Schmidt |
| $c_o$ above the bubble point | Vazquez and Beggs, Trube |
| Dead-oil viscosity | Beggs and Robinson, Beal, Glasø, Egbogah and Ng (with and without pour point), Puttagunta, Miadonye and Singh, ASTM D341 through two measured points |
| Viscosity with gas in solution | Beggs and Robinson, Chew and Connally |
| Viscosity above the bubble point | Vazquez and Beggs, Beal |

Laboratory data replace the correlations of $R_s$ and $B_o$ when a
[`PVTTable`](../api/black_oil.md) is given: both are then interpolated in the table, at
the temperature of its sample as at others
([below](#a-laboratory-table-at-another-temperature)).

### Undersaturated oil

Above the bubble point $R_s = R_p$ and the oil is compressed. Its isothermal
compressibility is $c_o = -(1/B_o)\,\partial B_o/\partial p$ (Trube 1957, Eq. 1), so

$$B_o(p) = B_{ob}\,\exp\!\left(-\int_{p_b}^{p} c_o\,dp\right) ,$$

where $B_{ob}$ is the saturated value at the bubble point. With Vazquez and Beggs'
$c_o = A/p$ the integral is closed, $B_o = B_{ob}\,(p_b/p)^A$; Trube's chart is
integrated exactly, cell by cell. Brill and Beggs (1991) and Brill and Mukherjee (1999,
Eqs. B-16 and B-19) write $B_{ob}\exp[c_o\,(p_b - p)]$ with $c_o$ at the pressure
itself, which holds for a compressibility that does not change with pressure; for
$c_o = A/p$ its exponent is $(1 - p_b/p)/\ln(p/p_b)$ of the integral, 0.82 at
$p = 1.5\,p_b$.

Both correlations were fitted to oils with gas, above a lowest pressure $p_{low}$
(126 psig for Vazquez and Beggs; the pseudo-critical pressure for Trube). Two rules keep
them physical outside their data:

- the value $c$ of the correlation is not taken below the compressibility of the
  gas-free oil, $c_{dead}$ ([`dead_oil_compressibility`](../api/oil.md)), because gas
  in solution makes an oil more compressible, not less;
- an oil with little gas, whose bubble point is near atmospheric pressure $p_{atm}$, is
  joined to the gas-free oil linearly in its bubble point:

$$c_o = (1 - w)\,c_{dead} + w\,\max(c,\,c_{dead}), \qquad
  w = \frac{p_b - p_{atm}}{p_{low} - p_{atm}} \ \text{ kept between 0 and 1.}$$

The integral is exact across the pressure at which $c$ falls to $c_{dead}$.

### A laboratory table at another temperature

A table is the oil at one temperature, that of its sample, and the oil of a well goes
through many: as it cools it shrinks and takes up gas. Where the table has its
temperature $T_t$ (`PVTTable(..., temperature=...)`), the chosen correlations say what
changes between $T_t$ and the temperature $T$ of the state, and the table says the rest.
In what follows the index $t$ marks a value of the table and $c$ one of a correlation.

The gas in solution is that of the table at the pressure $p'$ where the correlation has
the same $R_s$ at $T_t$, and the bubble point moves in the same way:

$$R_s(p, T) = R_{s,t}(p') , \quad R_{s,c}(p', T_t) = R_{s,c}(p, T) ; \qquad
  R_{s,c}(p_b, T) = R_{s,c}(p_{b,t}, T_t) .$$

The rows above the bubble point stay as far above it, $p' = p_{b,t} + p - p_b$. The
volume factor is that of the table times the ratio of the correlation's at the two
temperatures, for the same gas in solution:

$$B_o(p, T) = B_{o,t}(p')\,\frac{B_{o,c}(R_s, T)}{B_{o,c}(R_s, T_t)}
  \left(\frac{B_{o,t}(p')}{B_{ob,t}}\right)^{k - 1} , \qquad
  k = \frac{c_{dead}(T)}{c_{dead}(T_t)} .$$

The last factor is 1 up to the bubble point. Above it the rows hold the compression that
was measured at $T_t$, and the exponent makes their compressibility $k$ times as large:
a warmer oil is compressed more. Beyond the last row the integral of the section above
goes on, at $T$.

At $T_t$ the oil is the table, and a table that was made from the correlations is the
correlations at every temperature. The correlations are asked how an oil changes with
the temperature and not what it is, which they can answer for an oil that they do not
fit. The gas that one oil of 60.8 °API holds at 140 and at 200 °F is an example (Sage
1931): each of the five correlations of $R_s$ gives it at 140 °F at least 35 % too much
on average, and each takes the table of 140 °F to within 9 % of the gas at 200 °F on
average, where the table as it is has 16 % too much.

A table without a temperature is used as it is at every one. In a well this makes the
oil too light and too poor in gas where it is colder than its sample;
[`pressure_traverse`](../api/traverse.md) reports it where the temperature changes by
more than 10 K along the pipe.

### Viscosity

The viscosity is built in three steps, each with its own choice of correlation: the
dead-oil viscosity at the temperature, $\mu_{od}(T)$; the effect of the gas in solution,
$\mu_{os}(\mu_{od}, R_s)$; and, above the bubble point, the effect of the pressure,
$\mu_o(\mu_{os}, p, p_b)$.

Gas in solution makes an oil less viscous. Above the bubble point $\mu_o$ is therefore
not taken above the viscosity that the same oil has without its gas at that pressure,

$$\mu_{dead} = \mu_{od}\, e^{\alpha (p - p_{atm})} , \qquad
\alpha = 5.50318\times10^{-5} + 3.77163\times10^{-5}\, \mu_{od}^{0.278} ,$$

with $\mu_{od}$ in cP, the pressures in psi and $p_{atm}$ = 14.696 psia: the law of
Kouzel (1965), as Fotias et al. (2022) reproduce it. The correlations for $\mu_o$ were
fitted to oils with gas, and that of Vazquez and Beggs, a power of $p/p_b$, grows
without limit as the gas goes to zero and $p_b$ to atmospheric pressure. Where the
correlation for the gas in solution gives more than $\mu_{od}$, as it does for a very
thin oil, the limit is $\mu_{os}$.

### Density

The density of the oil follows from a mass balance over one volume of stock-tank oil:
its own mass and that of the gas dissolved in it, in the volume $B_o$ (Brill and
Mukherjee 1999, Eqs. B-30 and B-31),

$$\rho_o = \frac{\rho_{w,sc}\,\gamma_o + \rho_{air,sc}\,R_s\,\gamma_{gd}}{B_o} ,$$

with the density of water at standard conditions, $\rho_{w,sc}$ = 999.016 kg/m³, that of
air as an ideal gas, $\rho_{air,sc} = p_{sc} M_{air}/(R\,T_{sc})$ = 1.2229 kg/m³, and the
gravity of the dissolved gas $\gamma_{gd}$.

## The gravity of the free and of the dissolved gas

The free gas is lighter than the produced gas, and the gas still in solution is heavier
(Brill and Mukherjee 1999, Sec. B.3.4; Brill and Beggs 1991, pp. 2-28 to 2-29). Per unit of produced liquid, the
total gas is $G = (1 - f_w)\,R_p$, the gas in solution is
$G_d = (1 - f_w)\,R_s + f_w\,R_w$ and the free gas is $G_f = G - G_d$. The gravity of the
dissolved gas is read from Katz's (1942) chart and the gravity of the free gas follows
from the balance of mass (Eq. B-35, here with the gas that the water holds):

$$\gamma_{gf} = \frac{G\,\gamma_g - G_d\,\gamma_{gd}}{G_f} .$$

The books bound both gravities: $\gamma_{gd} \ge \gamma_g$ (Eq. B-33) and
$\gamma_g \ge \gamma_{gf} \ge \gamma_{min}$ (Eq. B-34), where $\gamma_{min}$ is the
gravity of methane, 0.56, with the non-hydrocarbon components of the gas:
$\gamma_{min} = 0.56\,(1 - \sum y) + 0.967\,y_{N_2} + 1.52\,y_{CO_2} + 1.18\,y_{H_2S}$.
A produced gas lighter than $\gamma_{min}$ is its own bound: the free and the dissolved
gas then both have its gravity.

Neither book bounds $\gamma_{gd}$ from above, and the value of the chart can ask for a
free gas lighter than $\gamma_{min}$. Raising $\gamma_{gf}$ to the bound alone would
create mass. rodlift therefore limits the dissolved gas to the largest gravity for which
the balance gives $\gamma_{gf} \ge \gamma_{min}$,

$$\gamma_{gd} \le \frac{G\,\gamma_g - \gamma_{min}\,G_f}{G_d} ,$$

so that the three conditions hold together and the mass of the gas is that of the
produced gas at every pressure. This limit tends to $\gamma_g$ as $R_s \to R_p$: the
density of the oil is continuous at the bubble point. Where there is no free gas, both
gravities are $\gamma_g$. As the free gas goes to none, its gravity is $\gamma_{min}$
where the gravity of the chart is above $\gamma_g$, and $\gamma_g$ where it is not:
the gravity of the gas of
[a pump that fills partly](rod-pump.md#the-pump-that-fills-partly), where no gas is free
at its intake.

## Water

- **Gas in solution.** $R_w$ is the solubility of methane in pure water of Culberson
  and McKetta (1951), corrected for salinity with the chart of Dodson and Standing
  (1944); both charts are interpolated bilinearly. The water does not hold more gas than
  the oil leaves: $R_w \le (1 - f_w)(R_p - R_s)/f_w$.
- **Volume factor**, after Gould (1974), with $\Delta T = T - 60$ in °F and $p$ in
  psia: $B_w = 1 + 1.2\times10^{-4}\,\Delta T + 10^{-6}\,\Delta T^2 - 3.33\times10^{-6}\,p$.
- **Viscosity**, the fit of Brill and Beggs (1991) to the chart of Van Wingen (1950),
  in cP with $T$ in °F, times a factor for the dissolved solids $S$ (weight percent):
  $\mu_w = \exp(1.003 - 1.479\times10^{-2}\,T + 1.982\times10^{-5}\,T^2)\,(1 + 0.5\,S/24)$.
  The fit is held at its minimum above 373 °F.
- **Salinity** from the gravity of the water: $S = 100\,(\gamma_w - 1)/(0.66\,\gamma_w)$.
- **Density**, as for the oil:
  $\rho_w = (\rho_{w,sc}\,\gamma_w + \rho_{air,sc}\,R_w\,\gamma_{gd})/B_w$.

## The liquid of oil and water

Where a flow calculation needs one liquid, its viscosity and surface tension are mixed
with the water fraction $\lambda_w$ of the liquid at the pressure and temperature:

- **Viscosity.** By default the average by volume,
  $\mu_L = \mu_o (1 - \lambda_w) + \mu_w \lambda_w$. The option `"woelflin"` is an
  emulsion of water in oil, $\mu_L = \mu_o\,v_r(\lambda_w)$ with the relative viscosity
  $v_r$ of Woelflin's (1942) curve for a medium emulsion up to $\lambda_w$ = 0.6, the end
  of his data, and a straight line from there to the viscosity of the water.
- **Surface tension.** That of the oil against the gas after Baker and Swerdloff (1956)
  and that of the water after Hough, Rzasa and Wood (1951), averaged by volume.

## The equations in code

The balances of this page can be checked against a result. Each line below is the
difference between a field of the result and its equation:

```python
from rodlift.pvt import BlackOil

fluid = BlackOil(api=30.0, gas_sg=0.75, gor=90.0, water_cut=0.3)
p, T = 8.0e6, 350.0                       # Pa, K
s = fluid.properties(p, T)

R, M_AIR = 8.314462618, 28.97e-3          # J/(mol K), kg/mol
P_SC, T_SC = 101_325.0, (60.0 + 459.67) / 1.8
RHO_W, RHO_AIR = 999.016, P_SC * M_AIR / (R * T_SC)

s.gas_density - p * M_AIR * s.free_gas_sg / (s.z * R * T)        # kg/m³ (about 0.0)
s.bg - P_SC / T_SC * s.z * T / p                                 # (about 0.0)
s.oil_density - (RHO_W * fluid.oil_sg + RHO_AIR * s.rs * s.dissolved_gas_sg) / s.bo  # (about 0.0)

# The mass of the gas, free and dissolved, is that of the produced gas.
fw = fluid.water_cut
total = (1 - fw) * fluid.gor
dissolved = (1 - fw) * s.rs + fw * s.rw
free = total - dissolved
(free * s.free_gas_sg + dissolved * s.dissolved_gas_sg) / (total * fluid.gas_sg)  # (about 1.000000)
```

## What the model does not do

- It is a black-oil model: the composition of each phase does not change with pressure
  beyond the gravity of the gas. Volatile oils and gas condensates need a compositional
  model, which rodlift does not have.
- The gas in solution in the water has the gravity of the gas in solution in the oil.
- $c_{dead}$ does not change with pressure, as in the standard it comes from; the
  [API page](../api/black_oil.md) of `BlackOil.properties` says by how much that is off
  at high pressures.
- A correlation is a fit to the oils of its authors. rodlift reproduces each as
  published. Where the published range of a correlation is coded, a state outside it is
  reported (`CorrelationRangeWarning`); many correlations have no such check
  ([Scope and limitations](../scope.md#fluid-properties)), and rodlift cannot say how
  well a correlation fits your oil. Measured data (`PVTTable`, the measured viscosities
  of `BlackOil`) take precedence where you have them.

## References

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
  March 1965 (as reproduced in Fotias et al. 2022).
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

The papers of the oil correlations are listed in the [API page of the oil](../api/oil.md).
