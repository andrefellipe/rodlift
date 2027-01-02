# Validation

rodlift is validated in five complementary ways, and its methods are compared with
measured wells.

## Reference data

The fluid properties, the flow correlations, the pressure traverses and the rod-pump
simulator are compared with golden data produced by a separately maintained,
single-precision reference implementation of the same published equations. That
implementation is not public, and it is not independent evidence: it was corrected
together with rodlift whenever a check against a publication found an error. Its data
guard against regressions and coding slips; that the equations are the published ones is
shown by the worked examples below and the source checks on the
[verification page](verification.md), which marks the methods that have no such data,
such as the inflow relationships and the gearbox torque. The data files live in
[`tests/reference/`](https://github.com/andrefellipe/rodlift/tree/main/tests/reference)
(inputs and outputs in oilfield units) and the per-dataset tolerances in
`tests/reference/tolerances.toml`. Because the reference runs in single precision,
agreement is expected to a few parts in 10⁵.

| Dataset | Cases |
|---|---|
| Solution GOR (5 correlations) | 600 |
| Bubble-point pressure (5 correlations) | 600 |
| Oil formation volume factor (4 correlations) | 480 |
| Oil compressibility (2 correlations) | 240 |
| Oil viscosity (7 dead-oil × 4 live/undersaturated combinations) | 840 |
| z-factor and gas FVF | 420 |
| Gas viscosity | 120 |
| Water solubility, FVF, viscosity | 240 |
| Liquid viscosity and surface tension | 360 |
| Black-oil model, end to end | 288 |
| Multiphase-flow correlations (25 correlations × ~300 states) | 7,495 |
| Flow-pattern maps (upward, near-horizontal, downward, rough wall) | 5,100 |
| Pressure traverses (wells and pipelines, all 25 correlations, both directions) | 150 |
| Pressure traverses of wet gas (a no-slip liquid fraction of 0.001 or less in all or part of the pipe, all 25 correlations) | 48 |
| Rod-pump simulations (1–4 tapers, anchored/unanchored, gas/gas-free, pump tagging, pumps that do not pump) | 69 |

Each file says in its first lines where it comes from:

- `source`: the reference implementation, and whether it ran in single precision;
- `generated`: the date on which the file was written;
- `generator`: the first 16 digits of a SHA-256 hash of everything the numbers come from,
  which is the reference implementation with the corrections applied to it and the
  program that draws the cases and runs it. Two files with the same hash come from the
  same state of the reference;
- `seed`: the seed of the random generator (NumPy's `default_rng`) that drew the input
  cases. The fluid-property files share one seed, because they are drawn one after
  another from one stream; each other file has a seed of its own.

The inputs of every case are in the file itself, so a comparison needs neither the hash
nor the seed. They say which state of the reference produced a file, and that its cases
were drawn and not chosen. The files are not edited by hand: a maintainer regenerates
them, and `tests/test_reference_provenance.py` checks that each has these fields.

The comparisons are tested themselves. `tests/test_reference_comparisons.py` gives each of
them the results of rodlift with one thing wrong, a result that ends early or a number
that is off by twice its tolerance, and the comparison has to fail.

## Published worked examples

Worked examples from the books and papers that reproduce the methods are part of the
test suite; the [verification page](verification.md) lists them method by method.

- Multiphase flow: Brill & Mukherjee (1999) and Brill & Beggs (1991)
  (`tests/flow/test_published_examples.py`).
- Fluid properties: Example B.1 of Brill & Mukherjee (1999) and Examples 2.1 to 2.7 of
  Brill & Beggs (1991). The correlations that the first works no example for (Glasø,
  Kartoatmodjo & Schmidt, Beal) are evaluated as it prints them, beside rodlift
  (`tests/pvt/test_pvt_published_examples.py`, and `test_pvt_properties.py` for
  Example 2.2).
- Rod pump: Takacs (2015), *Sucker-Rod Pumping Handbook*, Example 4.12 (predicted
  surface and pump cards) and the API RP 11L Examples 4.5 and 4.6
  (`tests/rodpump/test_rodpump_published_examples.py`).

Example 4.12 of the handbook is a well of 6,000 ft with three rod sizes, a 1.75 in
plunger and a stroke of 88 in at 8 strokes per minute, pumping water. It prints a peak
polished-rod load of 18,263 lbf, and its Fig. 4.11 shows a minimum load of about
6,200 lbf. The same well in rodlift:

```python
from rodlift.pvt import BlackOil
from rodlift.rodpump import Pump, RodSection, RodString, SurfaceMotion, Tubing, simulate

IN, FT, LBF = 0.0254, 0.3048, 4.4482216152605
rods = RodString(
    (
        RodSection(length=2268 * FT, diameter=0.875 * IN),
        RodSection(length=2226 * FT, diameter=0.75 * IN),
        RodSection(length=1506 * FT, diameter=0.625 * IN),
    ),
    polished_rod_diameter=1.25 * IN,
)
example = simulate(
    rods,
    Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=True),
    Pump(plunger_diameter=1.75 * IN, dead_space=0.5),
    SurfaceMotion(stroke_length=88 * IN, strokes_per_minute=8.0),
    BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.99, water_sg=1.0),  # water
    intake_pressure=101_325.0, wellhead_pressure=101_325.0,
    pump_temperature=300.0, surface_temperature=300.0,
    damping_viscosity=0.0, damping_factor=0.2,
)
published_peak, published_minimum = 18_263, 6_200  # lbf
example.peak_polished_rod_load / LBF / 1000      # thousands of lbf (about 18.3)
example.minimum_polished_rod_load / LBF / 1000   # thousands of lbf (about 6.2)
```

<!-- figure: handbook -->

The figure is drawn from `example` when the documentation is built, in the units of the
handbook, with its two loads as dashed lines.

## Other open-source packages

Where another open-source package has a method in the same form, rodlift is compared
with it: the friction factor and the method of Beggs & Brill with
[fluids](https://github.com/CalebBell/fluids), the z-factor and correlations of the
properties of gas and oil with [neftpy](https://github.com/unifloc/neftpy) and
[petropt](https://pypi.org/project/petropt/). Some of the same methods are compared
with [pyResToolbox](https://github.com/mwburgoyne/pyResToolbox), a package under the
GPL, and the pump card from a surface card with
[ResX](https://github.com/shailesh2790/resx-engine), each in a workflow of its own that
installs the package for the run. Unlike the reference data, these checks need nothing
that is not public, and anyone can run them:

```bash
uv run --group crosscheck pytest tests/crosscheck
```

Most of them agree to eight digits or more. Where two packages do not, the reason is
known and written down: a constant that one of them rounds, a limit that only one of
them applies. The [verification page](verification.md#public-cross-checks) has the
table, the reasons, and the methods that are not compared, with why.

## Physical invariants

Property-based tests (Hypothesis) check, among others, that

- bubble-point pressure is the exact inverse of solution GOR for every correlation, down
  to standard pressure, the lowest bubble point;
- solution GOR increases with pressure and the saturated oil FVF is never below 1;
- above the bubble point the oil FVF falls at exactly the reported compressibility,
  −d ln B_o/dp = c_o, and is the same whether the oil is compressed from its bubble
  point or from the last row of a PVT table of its own values;
- an oil without gas is the limit of one whose gas goes to zero: the same bubble point,
  formation volume factor, density and compressibility;
- the Dranchuk–Abou-Kassem root satisfies the equation of state to machine precision
  and z → 1 as pressure → 0;
- the black-oil model is continuous at the bubble point and never dissolves more gas
  than is produced;
- one pressure and temperature given as plain numbers, which are evaluated without
  arrays, have the values of the same state in an array, alone or among others, to the
  last bit, with the same warnings and the same errors, for every correlation of the
  black-oil model.

## Limits and jumps of the flow correlations

The published examples test each of the 25 pressure-gradient correlations at a few
operating points. Three sets of tests look at where the methods end and at what lies
between those points. What they found is in
[Scope and limitations](scope.md#multiphase-flow-and-traverses).

- **Single-phase limits.** Beyond the liquid fractions at which single-phase flow takes
  over, every method gives the Darcy–Weisbach gradient of the liquid alone, or of the
  gas with the liquid that it carries, whatever the pipe, the fluids and the
  inclination. Just before the liquid end, the friction and the total gradient of each
  method are compared with those of the liquid alone over a range of velocities, pipes
  and fluids (`tests/flow/test_liquid_end.py`, `tests/flow/test_gas_end.py`).
- **A column at rest.** As both rates go to zero at a fixed ratio, the gradient that is
  left is the weight of the liquid and the gas at the holdup of the method, for all 25
  methods, and friction and acceleration vanish in 22 of them
  (`tests/flow/test_column_at_rest.py`).
- **Jumps.** Each method is walked along lines of constant liquid or gas velocity in a
  vertical well, a level line and a descending line. The walk finds every boundary
  between two flow patterns and every jump of 1 % or more of the gradient inside a
  pattern: 178 boundaries, 45 jumps inside a pattern and 220 handovers to single-phase
  flow. Their positions and sizes are stored in
  [`tests/flow/pattern_jumps.json`](https://github.com/andrefellipe/rodlift/blob/main/tests/flow/pattern_jumps.json),
  and a test compares the file with the code, so that a change of a method that moves
  a jump, or changes its size, does not pass unseen
  (`tests/flow/test_pattern_jumps.py`).

## Measured wells

The checks above show that rodlift computes each method as it was published. How close a
method comes to real wells is another question, which a repository of its own answers:
[rodlift-well-study](https://github.com/andrefellipe/rodlift-well-study) runs the 25 pressure-gradient methods on the measured wells
of two papers, Aziz, Govier & Fogarasi (1972, 48 wells) and Chierici, Ciucci & Sclocchi
(1974, 31 cases), with rodlift installed as a user installs it. It holds the wells as
transcribed from the papers, with their sources and how they were checked, the
assumptions that the papers leave open and their variations, and the results of every
traverse, which its CI computes again. Anyone can run it:

```bash
git clone https://github.com/andrefellipe/rodlift-well-study
cd rodlift-well-study
uv run python -m study check
```

The two papers also print, for each well, the errors of the programs of their time, and
the study sets rodlift against them. `aziz_govier_fogarasi` gives the errors that Aziz
et al. print for their own method: 8.4 % in absolute value on average where the paper
has 8.9 %, and the two errors of a well differ by 1.0 point at the median, although the
paper gives no gas gravity and no temperature. Two programs of the time agree no better:
for the method of Orkiszewski, that of Aziz et al. and that of Espanol, Holmes & Brown
(1969) differ by a median of 2.8 points in 35 of these wells, where `orkiszewski` is 2.6
points from the first. `chierici` is not as close to the errors that Chierici et al.
print, 6.4 % against 4.4 % with a median difference of 3.4 points: the fluid of the study
is not fitted to the oils that the paper measured. These numbers are those of the
release 0.1.0 of the study, archived on Zenodo as
[10.5281/zenodo.25386603](https://doi.org/10.5281/zenodo.25386603).

The 27 wells of Chierici et al. that flow up tubing produce 7 to 1,092 m³/d of oil, and
the ten methods for wells do not rank the same in the slow ones and in the others. The
error of the computed pressure drop, on average and in absolute value, in %, from the
results of each well in that release (`results/chierici.csv`, with the smaller inside
diameters):

| Method | 15 wells with less than 150 m³/d of oil | 12 wells with 150 m³/d or more | the 7 of the 12 with mist flow | the 5 of the 12 without |
|---|---|---|---|---|
| `aziz_govier_fogarasi` | −0.6 / 3.7 | −8.7 / 11.2 | −16.3 / 16.3 | +2.0 / 4.1 |
| `chierici` | −1.1 / 4.0 | +7.4 / 9.3 | +11.4 / 13.1 | +1.8 / 4.1 |
| `hasan_kabir` | −1.4 / 4.1 | +13.9 / 19.8 | +22.7 / 31.0 | +1.5 / 4.1 |
| `duns_ros` | −2.5 / 4.3 | +6.5 / 8.9 | +10.0 / 13.1 | +1.6 / 3.0 |
| `mukherjee_brill` | −4.4 / 5.4 | +2.3 / 7.9 | +4.9 / 10.9 | −1.3 / 3.8 |
| `beggs_brill` | −3.9 / 5.5 | +5.1 / 10.1 | +9.5 / 14.4 | −0.9 / 4.0 |
| `orkiszewski_modified` | −5.2 / 7.0 | +0.8 / 9.0 | +3.1 / 11.8 | −2.4 / 5.1 |
| `orkiszewski` | −5.4 / 7.3 | −5.6 / 12.6 | −1.9 / 13.9 | −10.9 / 10.9 |
| `hagedorn_brown_modified` | −7.8 / 9.6 | +0.9 / 8.6 | +3.2 / 11.3 | −2.3 / 4.9 |
| `hagedorn_brown` | −26.9 / 26.9 | −7.7 / 14.8 | −2.8 / 14.9 | −14.6 / 14.6 |

The wells with mist flow are the seven in which `aziz_govier_fogarasi` has that flow
pattern on its map, and warns of it since 1.2.0 (wells 9, 11, 12, 13, 19, 20 and 21);
`mukherjee_brill` stops in one of the 15 slow wells, outside its domain. In the set of
Aziz et al., 40 of the 44 wells that the paper does not question produce less than
80 m³/d of oil, and the four others 175 to 294 m³/d: there `aziz_govier_fogarasi` is off
by −0.5 % on average and by 11.2 % in absolute value, the fourth of the ten (8.3 to
19.0 %).

What the study found for the methods for wells, and for the errors that the first paper
prints under the name of Hagedorn & Brown, is under *The default method for wells* in
[Scope and limitations](scope.md#multiphase-flow-and-traverses), and what the table
above says of the default, under *Mist flow of Aziz, Govier & Fogarasi* there.

Two of the ten methods have other numbers since 1.2.0, for what is there under *Annular
flow of Hasan & Kabir* and *A viscous liquid in Mukherjee & Brill*. `hasan_kabir` is at
+6.1 / 11.6 in the 12 faster wells and at +9.3 / 16.9 in the 7 with mist flow, and in
the four faster wells of Aziz et al., where it was the farthest of the ten, it is off by
13.1 % in absolute value. `mukherjee_brill` stops in six of the 15 slow wells, is at
−6.8 / 6.8 in the nine others, and stops in one of the four as well.
