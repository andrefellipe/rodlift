# Why rodlift

rodlift is a library of the published methods with which a rod-pumped oil well is
designed and analysed: the properties of the fluids, the flow in the tubing, the inflow
from the reservoir, and the rod string, the pump and the pumping unit. This page says
what need it answers, who it is for, how it stands beside other open-source tools, how
it is designed, where it stands today and what it does not do.

## The need

Sucker-rod pumping is the oldest way of lifting oil from a well and the one with the
most installations in the world (Takacs 2015, pp. 3 and 9). A rod-pumped well is designed
and analysed with a chain of published methods: the properties of the fluids, the
pressure along the tubing, the inflow from the reservoir, the wave equation of the rod
string, the kinematics of the pumping unit and the torque at its gearbox. The methods
are decades old and in the open literature. Their implementations mostly are not: they
are in commercial programs, in spreadsheets and in programs written inside companies
and universities, which cannot be read, tested or built upon by someone else.

For research and for teaching this has a cost. A study that compares a new correlation
with the published ones, or that needs the loads on a rod string, either runs a program
whose equations it cannot show, or writes the methods again from the papers. The papers
do not settle everything: some of these methods are printed with different constants or
different curves in one source and in another, and a method that is written again takes
one of them, often without saying which. What we found of this kind while checking each
method is on the [verification page](verification.md#differences-found).

Open-source software exists for parts of the chain: for fluid properties, for
pressure-gradient correlations, for the traverse of a well and its nodal analysis. For
the rod pump there is less. Of the projects that we found and read
([below](#other-open-source-tools)), three model the rod string or the pumping system:
one has the wave equation of the rod string, to compute a pump card from a measured
surface card; one is a set of scripts for Python 2 and Modelica; and one is the code of
a paper, published without a licence. In none of them, and in none of the other
repositories on rod pumping that the searches returned, did we find a package that a
program can install and import with a model that predicts: the pump with its valves and
its gas, moved by the kinematics of the unit, in the fluid and the flow of its well.

rodlift is that model and its chain, as a library:

- each method **as published**, with its source cited in the code and the known
  departures from a source stated ([Verification status](verification.md));
- **checked** against the worked examples of the publications, against a separately
  maintained reference implementation, against other open-source packages where they
  have the same method, and against physical identities ([Validation](validation.md));
- with **its limits written down**: what each model leaves out, and what happens outside
  the range of a correlation ([Scope and limitations](scope.md));
- as **plain functions and small objects** in SI units, typed, under the Apache License
  2.0, with NumPy as its only dependency.

## Who it is for

- **Researchers** who need a baseline that others can reproduce: a new correlation or a
  new model compared with the published ones, on the same fluid and the same well
  ([your own correlation](scope.md#your-own-correlation-and-temperature-profile));
  dynamometer cards computed for conditions that are known, on which to try a method of
  diagnosis; a study that someone else can run again, with the version that it used
  cited by its DOI ([How to cite](citing.md)).
- **Production engineers** who want to compute a traverse, an operating point or the
  loads of a rod-pumped well in a script or a notebook, and to see what was computed.
- **Students and teachers** of artificial lift and multiphase flow, who can read a
  method beside its publication and run the worked examples of the textbooks.
- **Developers** of engineering tools, who need the calculations as a tested dependency
  with a permissive licence.

## Other open-source tools

The tables are what we found and read on 2026-12-06 and 2026-12-09, and petrokit, which
is newer, on 2026-12-31:

- a scan of the names of the projects on PyPI by keyword;
- searches of the public repositories on GitHub, by words (sucker rod, rod pump, beam
  pump, dynamometer card, artificial lift, nodal analysis, multiphase flow, pressure
  traverse, the names of the best-known correlations, black-oil properties, petroleum
  and production engineering) and by the topics that repositories give themselves;
- a search of the papers of the *Journal of Open Source Software* by the same words;
- and the repositories, the published files and the documentation of each project.

They list the projects that can be installed as a package or an add-in, and the three
that have the most of the rod pump. The searches also return many notebooks, single
scripts and web applications for one calculation, and many repositories that classify
dynamometer cards by machine learning or compute a pump card from a surface card for
one well; they are not listed. A line describes the overlap with rodlift, not all that
a project does, and most of them do things that rodlift does not. *Tests* says whether
the public repository has a test suite, not what it covers. A search by words misses
what is named otherwise: if a line is wrong or a tool is missing, please
[open an issue](https://github.com/andrefellipe/rodlift/issues).

### Fluid properties and flow in pipes

| Project | What it has of rodlift's subject | Licence | Language | Tests |
|---|---|---|---|---|
| [fluids](https://github.com/CalebBell/fluids) 1.3.1 | Friction factors and two-phase pressure drop in pipes, among much else in fluid dynamics for chemical engineering | MIT | Python | Yes |
| [neftpy](https://github.com/unifloc/neftpy) 0.2 | Fluid-property correlations for oil, gas and water | BSD 3-Clause | Python | Yes |
| [petropt](https://pypi.org/project/petropt/) 1.0.1 | Fluid-property correlations, with decline curves, volumetrics and log analysis | MIT | Python | No public repository is linked from PyPI |
| [pvtlib](https://github.com/equinor/pvtlib) 1.17.0 | Gas viscosity; thermodynamics, fluid mechanics and metering | MIT | Python | Yes |
| [NeqSim](https://github.com/equinor/neqsim) | Fluid properties from equations of state and process simulation, with multiphase flow in pipes by Beggs & Brill and by a two-fluid model | Apache-2.0 | Java, with an interface for Python | Yes |

### Wells: traverses, inflow and nodal analysis

| Project | What it has of rodlift's subject | Licence | Language | Tests |
|---|---|---|---|---|
| [PressureDrop.jl](https://github.com/jnoynaert/PressureDrop.jl) 1.0.7 | Pressure and temperature traverses of a well by Beggs & Brill and by Hagedorn & Brown, with its own fluid-property correlations, for the analysis of gas lift (Noynaert 2019) | Apache-2.0 | Julia | Yes |
| [pyResToolbox](https://github.com/mwburgoyne/pyResToolbox) 3.10.2 | Fluid properties, and nodal analysis with four pressure-gradient correlations, within a toolbox for reservoir engineering | GPL-3.0-or-later | Python, with Rust sources | Yes |
| [ResX](https://github.com/shailesh2790/resx-engine) 0.1.0 | Fluid properties, traverses by Beggs & Brill and by Hagedorn & Brown, and nodal analysis, among much else in production engineering (gas networks, gas lift, decline curves, flow assurance); its rod-pump module is in the next table. Installed from its repository | Apache-2.0 | Python | Yes |
| [petrokit](https://github.com/MatinShahin/petrokit) 0.5.0 | Fluid properties, traverses by Beggs & Brill and by Hagedorn & Brown, inflow curves and nodal analysis, among much else in petroleum engineering (gas lift, submersible pumps, reservoir, drilling, well tests, logs, economics) | MIT | Python | Yes |
| [psapy](https://github.com/orkahub/production_systems_analysis) 0.5 | Fluid properties, two pressure-gradient correlations, Vogel's curve | MIT | Python | One test module |
| [nodanapy](https://github.com/EverJRamosI/nodanapy) 1.0.2 | Inflow curves (Vogel, Fetkovich, Darcy) and outflow curves by Hagedorn & Brown, Beggs & Brill and Gray | LGPL-3.0 | Python | None in the repository |
| [rNodal](https://github.com/f0nzie/rNodal) | Outflow curves by Hagedorn & Brown, Duns & Ros, Fancher & Brown and Poettmann & Carpenter. Installed from its repository, last changed in 2019 | GPL-2 | R | Yes |
| [Unifloc VBA](https://github.com/unifloc/unifloc_vba) 7.58 | Black-oil properties, multiphase flow in pipes and wells (Beggs & Brill, Ansari, a unified model), chokes, electric submersible pumps and gas lift | MIT | VBA, as an add-in for Excel | None found in the repository |
| [unifloc_py](https://github.com/unifloc/unifloc_py) | Fluid properties, the method of Beggs & Brill, and models of wells and of the reservoir. Installed from its repository, last changed in 2020 | MIT | Python | Yes |
| [ManyWells](https://github.com/solution-seeker-as/manywells) | A steady-state drift-flux model of a vertical well between an inflow model and a choke model, made to generate data sets (Grimstad et al. 2026). Installed from its repository | CC BY-NC 4.0 | Python | None found in the repository |

### Rod pumping

| Project | What it has of rodlift's subject | Licence | Language | Tests |
|---|---|---|---|---|
| [ResX](https://github.com/shailesh2790/resx-engine) 0.1.0 | The wave equation of the rod string by Fourier series, for diagnosis: the pump card from a measured surface card, and surface cards from pump cards that are drawn (a rectangle and its distortions) and moved in harmonic motion; a classifier of cards | Apache-2.0 | Python | Yes |
| [PU](https://github.com/vkopey/PU) | Models of rod pumping systems in Python, Modelica and MapleSim: a set of scripts, not a package that can be installed | GPL-3.0 | Python 2, Modelica | None in the repository |
| [USTAR-Artificial-Lift](https://github.com/BYU-PRISM/USTAR-Artificial-Lift) | The scripts of a study of the automatic control of a rod-pumped well (Hansen et al. 2019): the rod string, the linkage of the unit, the reservoir and the fluid level in the annulus as the equations of an optimiser | None | Python | None in the repository |
| **rodlift** 1.1.0 | The rod string, the pump and the unit as one model that predicts: surface and pump cards, loads, torque and rate. The pump card from a measured surface card, plunger slippage, and checks of the rods and of the unit against their ratings. Around them, black-oil fluid properties, 25 pressure-gradient correlations, traverses, inflow curves and the operating point of a flowing or a rod-pumped well | Apache-2.0 | Python | Yes: published examples, reference data, identities, property-based tests and comparisons with other packages |

Commercial programs for rod pumping and nodal analysis are the tools of the industry.
rodlift is not compared with them here: their methods and results cannot be read or run
without a licence.

### Why a new package

What the tables say to a user, and why rodlift was written and not added to one of
these projects:

- **For fluid properties and friction factors alone**, the packages of the first table
  are alternatives. Some have more correlations of a kind than rodlift, and NeqSim has
  equations of state, which rodlift does not. rodlift has the properties that the rest
  of its chain needs.
- **For a well that flows or is on gas lift**, PressureDrop.jl has the traverse and the
  analysis of gas-lift valves, and ResX, petrokit and, under the GPL, pyResToolbox have
  the traverse and the operating point, with chokes and more that rodlift does not have.
  rodlift has 25 pressure-gradient correlations, where the documentation of each of the
  four names two to four, and it has no gas lift.
- **For a rod-pumped well**, the three projects of the last table are what we found. PU
  is a set of scripts for Python 2 and Modelica under the GPL, and the scripts of Hansen
  et al. have no licence: neither could be the base of a library for Python 3 under a
  permissive licence. ResX is the nearest to rodlift in licence and in aim, and its
  repository is six weeks older. It is wider, and for the rod pump it starts from the
  measured card: it reads the card with the wave equation, and the pump cards that it
  sends up the rod string are drawn, not computed. We found in it no model of the pump
  or of the pumping unit. rodlift is narrower and starts from the well, to predict the
  card.
- **The pump needs its fluid and its well.** In rodlift the chamber of the pump
  compresses the oil and the gas of the same black-oil model that the traverse uses, the
  discharge pressure is a traverse of the annulus between the rods and the tubing, and
  the operating point sets the pump against the inflow curve. The parts were designed
  together, in one system of units.
- **The licence.** rodlift is meant to be a dependency of any program, the closed ones of
  the industry included, so it is under the Apache License 2.0. Code under the GPL, the
  LGPL or a non-commercial licence cannot become part of it, which is the case of
  pyResToolbox, rNodal, nodanapy, PU and ManyWells.
- **The record of the evidence.** For each method rodlift keeps which publication each
  constant was checked against, the differences that were found and what is still
  unchecked ([Verification status](verification.md)). That record is made while a
  method is written, and it sets rules for the code, such as the units of the paper
  inside a function and a chart kept as the points read from it, which are easier to
  keep in a package made for them than to bring into another.

rodlift uses the other packages where it can, as a check. Its tests compare its numbers
with those of fluids, neftpy and petropt, and with those of pyResToolbox and ResX in
jobs of their own; where two packages differ, the reason is written down
([Public cross-checks](verification.md#public-cross-checks)). For the rod pump, the one
method found that could be compared is the pump card from a measured surface card,
which ResX also computes. Given the same card, the two agree to nine digits once the
value of g in ResX's speed of sound is taken out, and their mean loads differ by the
pressures that rodlift puts on the rods. The rest of the rod pump and the pumping unit
have no such check yet.

## How it is designed

Each choice has a cost, which is named with it.

- **The units of the paper inside a function, SI at every public boundary.** An equation
  keeps the constants that its publication prints, so that the code can be held beside
  the page; the function converts at its edges. The cost is a conversion in every
  method, and [`rodlift.units`](units.md) for those who think in oilfield units.
- **Functions first.** A correlation is a function of numbers or arrays. The objects are
  small and frozen (a fluid, a rod string, a pumping unit, a result), and there is no
  model of a well that is changed step by step. It costs some convenience, and a
  calculation can be read from the arguments of its call.
- **One dependency.** rodlift needs NumPy and nothing else: the solvers that it uses, such
  as the traverse whose steps are chosen from an estimate of their error, are its own.
  That is more code to test, for an installation with little to break and for
  numerical methods that say how they ended.
- **Arrays where a method is one formula, one state at a time where it branches.** Fluid
  properties take arrays. A pressure-gradient correlation, which may have to choose a
  flow pattern, evaluates one state. A traverse asks for the fluid at one state
  thousands of times, so one state has a second path. That is two paths to keep the
  same: the tests hold the second to the numbers of the first for that state alone, bit
  for bit, and they guard the speed by counting the work, not by timing it.
- **A calculation that fails returns a result.** The rules are three. An input that
  cannot describe a well raises an error. A value outside the coded range of a
  correlation gets a warning and is not clipped in silence. A calculation that ran and
  did not succeed returns what it reached, with a `status` that says why and NaN where
  a number would have no meaning
  ([Results that did not succeed](scope.md#results-that-did-not-succeed)). The cost is
  that the caller has to read the status and the warnings. The rules are not kept
  everywhere yet: many correlations have no range check
  ([Scope and limitations](scope.md#fluid-properties)), and of what the review made
  before 0.7.0 found, some correlations still clip a result in silence and some functions
  still take an input that they should refuse ([below](#where-it-stands)).
- **As published, with the departures named.** Where an original method and a later
  form of it are both in use, both are there under their own names (`beggs_brill` and
  `beggs_brill_palmer`, `hagedorn_brown` and `hagedorn_brown_modified`). Where rodlift
  joins published pieces in a way of its own, the documentation says so
  ([Modelling choices](verification.md#modelling-choices)).

## Where it stands

- **It is young.** The repository has been public since 2026-11-29. The project has
  one maintainer, and [how decisions are made](https://github.com/andrefellipe/rodlift/blob/main/GOVERNANCE.md)
  is written down.
- **It is developed with AI assistance** (Claude, by Anthropic): much of the code, the
  tests and the documentation was drafted with it. The author makes the design
  decisions, checks the methods against their publications and reviews every change
  ([AI assistance](https://github.com/andrefellipe/rodlift/blob/main/CONTRIBUTING.md#ai-assistance)).
- **The API is stable, and the numbers are not frozen.** From 1.0 on, a public name is
  renamed or removed only in a new major version, with a deprecation first
  ([Stability of the API](scope.md#stability-of-the-api)). Results change when a defect
  is fixed, and the [changelog](changelog.md) says which.
- **Not every method is checked against its original.** Each has the strongest evidence
  that could be had, and the page says which: the original publication, a book that
  reproduces it, or the reference implementation alone
  ([Evidence by method](verification.md#evidence-by-method),
  [Open items](verification.md#open-items)).
- **Its known defects are open issues.** Before 0.7.0 the whole library was reviewed
  again, with AI assistance: what the methods return over random inputs and at their
  limits, the numerical methods, the checks of the inputs and the documentation. It
  was not a second check of the methods against their sources: sources were read
  again for a few of the findings only. It opened 50 issues. Version 1.0.0 closes 34 of
  them, among them those on the checks of the inputs, on the work of a traverse and on
  the statuses of the results; the other 16 were open
  [issues](https://github.com/andrefellipe/rodlift/issues) when it was released, and its
  release notes name those that a user is most likely to meet.
- **Use in research.** We know of no publication that has used rodlift yet. Every
  release is archived with a DOI ([How to cite](citing.md)). If you use rodlift in a
  paper, a thesis or a course, please tell us in the
  [Discussions](https://github.com/andrefellipe/rodlift/discussions).

## What rodlift does not do

- **No graphical interface**: a library, a program for the command line
  ([rodlift from the command line](cli.md)) and a server for AI assistants
  ([rodlift from an AI assistant](mcp.md)); no database of wells, no reading of the
  files of dynamometers or of other programs: a measured card comes to
  `rodlift diagnose` as a CSV file of positions and loads.
- **Black-oil fluids only**: no equation of state and no compositional model.
- **Steady state**: no transient flow in the tubing or in the reservoir.
- **Published correlations, not a mechanistic model** of multiphase flow.
- **Rod pumping of a vertical well**: no friction between rods and tubing, no deviated
  wells. No other lift method (gas lift, electric submersible pumps, progressing cavity
  pumps).
- **No optimisation and no automatic design**: it computes the well that it is given.

[Scope and limitations](scope.md) has the full list, model by model.

## References

- Grimstad, B., Lundby, E. and Andersson, H. (2026). "ManyWells: Simulation of
  multiphase flow in thousands of wells." *Geoenergy Science and Engineering*,
  257, 214226.
  [doi:10.1016/j.geoen.2025.214226](https://doi.org/10.1016/j.geoen.2025.214226)
- Hansen, B., Tolbert, B., Vernon, C. and Hedengren, J.D. (2019). "Model predictive
  automatic control of sucker rod pump system with simulation case study." *Computers &
  Chemical Engineering*, 121, 265-284.
  [doi:10.1016/j.compchemeng.2018.08.018](https://doi.org/10.1016/j.compchemeng.2018.08.018)
- Noynaert, J. (2019). "PressureDrop.jl: Pressure traverses and gas lift analysis for
  oil & gas wells." *Journal of Open Source Software*, 4(43), 1642.
  [doi:10.21105/joss.01642](https://doi.org/10.21105/joss.01642)
- Takacs, G. (2015). *Sucker-Rod Pumping Handbook*. Gulf Professional Publishing,
  Waltham, MA.
