# Why rodlift

## The need

A rod-pumped well is designed and analysed with a chain of published methods: the
properties of the fluids, the pressure along the tubing, the inflow from the reservoir,
the wave equation of the rod string, the kinematics of the pumping unit and the torque
at its gearbox. The methods are decades old and in the open literature. Their
implementations mostly are not: they are in commercial programs, in spreadsheets and in
programs written inside companies and universities, which cannot be read, tested or
built upon by someone else.

Open-source packages exist for parts of the chain, above all for fluid properties and
for some pressure-gradient correlations, and one project has models of the rod pumping
system itself, as a set of scripts ([below](#other-open-source-tools)). In the search
described there we found no package that can be installed, joins a predictive model of
the rod pump to the fluid, the tubing and the reservoir, and has tests that say where
each number comes from.

rodlift is that chain as a library:

- each method **as published**, with its source cited in the code, and every departure
  from a source stated ([Verification status](verification.md));
- **checked** against the worked examples of the publications, against a separately
  maintained reference implementation and against physical identities
  ([Validation](validation.md));
- with **its limits written down**: what each model leaves out, and what happens outside
  the range of a correlation ([Scope and limitations](scope.md));
- as **plain functions and small objects** in SI units, typed, under the Apache License
  2.0, with NumPy as its only dependency.

## Who it is for

- **Production engineers** who want to compute a traverse, an operating point or the
  loads of a rod-pumped well in a script or a notebook, and to see what was computed.
- **Students and teachers** of artificial lift and multiphase flow, who can read a
  method beside its publication and run the worked examples of the textbooks.
- **Researchers** who need a baseline that others can reproduce: a new correlation or a
  new model compared with the published ones, on the same fluid and the same well
  ([your own correlation](scope.md#your-own-correlation-and-temperature-profile)).
- **Developers** of engineering tools, who need the calculations as a tested dependency
  with a permissive licence.

## Other open-source tools

The table is what we found and read on 2026-12-06: a scan of the names of the projects
on PyPI by keyword, a search of public repositories on GitHub, and the published files
and repositories of the packages. It describes the overlap with rodlift, not all that
each package does, and several of them do things that rodlift does not. *Tests* says
whether the public repository has a test suite, not what it covers. If a line is wrong
or a tool is missing, please
[open an issue](https://github.com/andrefellipe/rodlift/issues).

| Package | What it has of rodlift's subject | Licence | Language | Tests |
|---|---|---|---|---|
| [fluids](https://github.com/CalebBell/fluids) 1.3.1 | Friction factors and two-phase pressure drop in pipes, among much else in fluid dynamics for chemical engineering | MIT | Python | Yes |
| [neftpy](https://github.com/unifloc/neftpy) 0.2 | Fluid-property correlations for oil, gas and water | BSD 3-Clause | Python | Yes |
| [petropt](https://pypi.org/project/petropt/) 1.0.1 | Fluid-property correlations, with decline curves, volumetrics and log analysis | MIT | Python | No public repository is linked from PyPI |
| [pvtlib](https://github.com/equinor/pvtlib) 1.17.0 | Gas viscosity; thermodynamics, fluid mechanics and metering | MIT | Python | Yes |
| [psapy](https://github.com/orkahub/production_systems_analysis) 0.5 | Fluid properties, two pressure-gradient correlations, Vogel's curve | MIT | Python | One test module |
| [pyResToolbox](https://github.com/mwburgoyne/pyResToolbox) | Fluid properties and nodal analysis, within a toolbox for reservoir engineering | GPL-3.0-or-later | Python, with Rust sources | Yes |
| [PU](https://github.com/vkopey/PU) | Models of rod pumping systems in Python, Modelica and MapleSim: a set of scripts, not a package that can be installed | GPL-3.0 | Python 2, Modelica | None in the repository |
| **rodlift** | Fluid properties, 25 pressure-gradient correlations, traverses, inflow and nodal analysis, the rod pump (predictive and diagnostic), pumping-unit kinematics, torque and design checks | Apache-2.0 | Python | Yes: published examples, reference data, identities and property-based tests |

Two things follow for a user:

- **For fluid properties and friction factors alone**, the packages above are
  alternatives, and some have more correlations of a kind than rodlift. rodlift has the
  ones that the rest of its chain needs.
- **For the well as a system** (traverse, inflow, pump, unit) we found no other open
  package under a permissive licence. Under the GPL, pyResToolbox has nodal analysis
  and PU has models of the pumping system.

Commercial programs for rod pumping and nodal analysis are the tools of the industry.
rodlift is not compared with them here: their methods and results cannot be read or run
without a licence.

## What rodlift does not do

- **It is a library, not a program**: no graphical interface, no database of wells, no
  reading of the files of dynamometers or of other programs.
- **Black-oil fluids only**: no equation of state and no compositional model.
- **Steady state**: no transient flow in the tubing or in the reservoir.
- **Published correlations, not a mechanistic model** of multiphase flow.
- **Rod pumping of a vertical well**: no friction between rods and tubing, no deviated
  wells. No other lift method (gas lift, electric submersible pumps, progressing cavity
  pumps).
- **No optimisation and no automatic design**: it computes the well that it is given.

[Scope and limitations](scope.md) has the full list, model by model.
