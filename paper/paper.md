---
title: 'rodlift: sucker-rod pumping, multiphase well flow and black-oil fluid properties in Python'
tags:
  - Python
  - petroleum engineering
  - artificial lift
  - sucker-rod pumping
  - multiphase flow
  - fluid properties
authors:
  - name: Andre Fellipe
    orcid: 0009-0003-1938-3435
    affiliation: 1
affiliations:
  - name: Caylent
    index: 1
date: 12 December 2026
bibliography: paper.bib
---

# Summary

rodlift is a Python library of the published methods with which a rod-pumped oil well is
designed and analysed. Sucker-rod pumping is the oldest way of lifting oil from a well and
the one with the most installations [@takacs2015, pp. 3 and 9]. The library covers the
chain from the reservoir to the surface: black-oil fluid properties; 25 pressure-gradient
correlations for multiphase flow in pipes; pressure and temperature traverses of wells
and pipelines; inflow curves and the operating point of a flowing or a rod-pumped well;
and the rod string, the pump and the pumping unit. For these, it predicts surface and
pump cards from the damped wave equation of the rod string [@gibbs1963], computes the
pump card from a measured surface card [@gibbsneely1966], and gives the kinematics of
the unit and the torque at its gearbox.

Each method is implemented as published and checked against its source. The
documentation records, method by method, the publication that each part was checked
against, the differences found between sources, and what is still unchecked. Public
functions take and return SI units. The library needs NumPy [@harris2020] and nothing
else, and is released under the Apache License 2.0 [@rodlift].

# Statement of need

The methods of rod pumping and of multiphase flow in wells are decades old and in the
open literature. Their implementations mostly are not: they are in commercial programs,
in spreadsheets, and in programs written inside companies and universities, which
cannot be read, tested or built upon by someone else. A study that compares a new
correlation with the published ones, or that needs the loads on a rod string, either
runs a program whose equations it cannot show or writes the methods again from the
papers. The papers do not settle everything. Some methods are printed with different
constants or curves in one source and in another, and a method that is written again
takes one of them, often without saying which. Hagedorn and Brown's correlation
[@hagedorn1965], for example, is used in its original form and in a modified one
[@brill1999]. In the wells of the study described below, the first gives bottom-hole
pressures 40 % low on average, and the second 15 % low [@wellstudy].

rodlift is for researchers who need a baseline that others can reproduce: a new
correlation compared with the published ones on the same fluid and the same well, or
dynamometer cards computed for known conditions, on which to try a method of diagnosis.
It is also for production engineers who want a traverse, an operating point or the loads
of a rod-pumped well in a script; for students and teachers, who can read a method
beside its publication and run the worked examples of the textbooks; and for developers
of engineering tools, who need these calculations as a tested dependency under a
permissive licence.

# State of the field

Open-source software exists for parts of the chain. For fluid properties and pressure
drop in pipes there are fluids [@fluids], neftpy [@neftpy] and petropt [@petropt], among
others. For the traverse of a well and its nodal analysis there are PressureDrop.jl
[@noynaert2019], which also analyses gas lift, pyResToolbox [@pyrestoolbox], under the
GPL, and ResX [@resx]. For the rod pump there is less. Of the projects that we found,
three model the rod string or the pumping system. ResX solves the wave equation of the
rod string to compute a pump card from a measured surface card. PU is a set of scripts
for Python 2 and Modelica under the GPL. The scripts of @hansen2019 study the control of
a rod-pumped well and have no licence. In none of them did we find a package that a
program can install and import with a model that predicts: the pump with its valves and
its gas, moved by the kinematics of the unit, in the fluid and the flow of its well.
The searches (December 2026: PyPI by name, GitHub by words and topics, and the papers of
this journal) and tables of the projects found are in the documentation.

rodlift was written, and not added to one of these projects, for three reasons. First,
the pump needs its fluid and its well. In rodlift the chamber of the pump compresses the
oil and the gas of the same black-oil model that the traverse uses, the discharge
pressure is a traverse of the annulus between the rods and the tubing, and the operating
point sets the pump against the inflow curve. These parts were designed together, in one
system of units. ResX, the project nearest to rodlift in licence and aim, starts from
the measured card; rodlift starts from the well, to predict the card. Second, the
licence: rodlift is meant to be a dependency of any program, closed ones included. Code
under the GPL, the LGPL or a non-commercial licence, such as that of ManyWells
[@grimstad2026], cannot become part of it. Third, the record of the evidence: for each method, rodlift
keeps the publication that each constant was checked against. That record sets rules for
the code, such as the units of the paper inside a function and a chart kept as the
points read from it, which are easier to keep in a package made for them than to bring
into another.

rodlift uses the other packages as checks. Its tests compare its numbers with those of
fluids, neftpy and petropt, and with those of pyResToolbox and ResX in jobs of their
own, and where two packages differ the documentation gives the reason.

# Software design

Each choice has a cost, which the documentation names with it.

- **The units of the paper inside a function, SI at every public boundary.** An equation
  keeps the constants that its publication prints, so the code can be held beside the
  page. The cost is a conversion in every method.
- **Functions first.** A correlation is a function of numbers or arrays. The objects are
  small and immutable (a fluid, a rod string, a pumping unit, a result), and there is no
  model of a well that is changed step by step, so a calculation can be read from the
  arguments of its call.
- **One dependency.** The numerical methods, such as the traverse whose steps are chosen
  from an estimate of their error, are rodlift's own. That is more code to test, for an
  installation with little to break and solvers that say how they ended.
- **Arrays where a method is one formula, one state at a time where it branches.** Fluid
  properties take arrays; a pressure-gradient correlation, which may have to choose a
  flow pattern, takes one state. A traverse asks for the fluid at one state thousands of
  times, so that state has a second path, which the tests hold to the numbers of the
  array path bit for bit. Speed is guarded by counting the work, not by timing it.
- **A calculation that fails returns a result.** An input that cannot describe a well
  raises an error; a value outside the range of a correlation gets a warning and is not
  clipped in silence; a calculation that ran and did not succeed returns what it
  reached, with a status that says why. The caller has to read the status.
- **As published, with the departures named.** Where an original method and a later form
  of it are both in use, both are there under their own names, such as `beggs_brill`
  [@beggs1973] and `beggs_brill_palmer`.

The tests check each method against the worked examples of its publications, against
data from a separately maintained reference implementation (which guards against
regressions, but is not independent evidence), against the other packages, and against
physical identities and limits, with property-based tests [@maciver2019]. A mutation
check changes the constants of the fluid properties and of the correlations one at a
time, and records those that no test notices.

# Research impact statement

rodlift has been public since 29 November 2026. Its releases are on PyPI, and each is
archived on Zenodo with a DOI. We know of no publication by others that uses it yet.

Its first use in research is a study [@wellstudy] that compares its 25 pressure-gradient
correlations with the measured pressures of 71 flowing oil wells from two published sets
[@aziz1972; @chierici1974]. The study installs rodlift as a user would, publishes the
transcribed data with their sources, varies what the papers do not give, and checks in
continuous integration that every number is recomputed. In the 44 wells of
@aziz1972, their own method is among the closest, at 8.4 % mean absolute error in the
bottom-hole pressure (the paper prints 8.9 % for it), while the original and modified
Hagedorn and Brown methods are low by 40.2 % and 15.4 % on average. In the 27 wells of
@chierici1974, the closest are four methods at 5.1 to 5.5 %, three of them developed
for pipelines. Both papers tested their own methods on these wells, and 71 vertical wells
say nothing of deviated wells, gas wells or high rates. The study changed rodlift: a
first version of it set the default method for the tubing of a well, and it found that
the documentation had taken the pressures of the 1972 wells as gauge pressures, where
the paper gives them as absolute.

# AI usage disclosure

rodlift is developed with AI assistance. Claude Code (Anthropic), with the models Claude
Fable 5.2 and Claude Opus 5.5, was used to draft much of the code, the tests and the
documentation; to compare the code with the publications; to review the whole library
before release 0.7.0; and to draft this paper. Commits written with it name the model.
The author framed the problem, made the design decisions, and reviewed and validated
every AI-assisted change before it was merged. Merging, releases and the settings of the
repository are the author's alone, and the instructions for AI agents in the repository
say so.

# Acknowledgements

The comparisons of rodlift rest on the work of the authors of fluids, neftpy, petropt,
pyResToolbox and ResX, and on the measured wells published by Aziz, Govier and Fogarasi
and by Chierici, Ciucci and Sclocchi.

# References
