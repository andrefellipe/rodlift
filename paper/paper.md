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
  - name: Independent researcher, Brazil
    index: 1
date: 13 December 2026
bibliography: paper.bib
---

# Summary

Where the pressure of a reservoir cannot lift the oil to the surface, the well needs
artificial lift. The oldest and most common kind is sucker-rod pumping
[@takacs2015, pp. 3, 9]: a pump at the bottom of the well, worked from the surface
through a long string of steel rods. To design such a well, or to tell how it is
working, an engineer has to know how the oil, its gas and the water change with
pressure and temperature; how the pressure changes along a pipe in which gas and liquid
flow together; how much the reservoir gives at a given pressure; and how the rods,
which stretch like a spring, carry the motion of the surface machine down to the pump.

rodlift is a Python library of the published methods for each of these steps, among them
25 correlations for gas and liquid flowing in a pipe. From the description of a well it
predicts the load on the rods through a stroke, by solving the wave equation of the rod
string [@gibbs1963]: the dynamometer card that is measured on pumped wells. From a card
measured at the surface it computes that of the pump [@gibbsneely1966].

Each method is implemented as published and checked against its source, and the
documentation says what each was checked against and what is still unchecked. Functions
take and return SI units, NumPy [@harris2020] is the only dependency, and the licence is
Apache-2.0 [@rodlift].

# Statement of need

These methods are decades old and in the open literature. Their implementations mostly
are not: they are in commercial programs, in spreadsheets, and in programs written
inside companies and universities, which nobody else can read, test or build upon. A
study that proposes a new flow correlation, or that needs the loads on a rod string to
try a method of diagnosis, either runs a program whose equations it cannot show or
writes the old methods again from the papers.

Writing them again is where results stop being comparable. A paper gives a method as
charts, which each program turns into numbers in its own way, and a later, modified form
of a method can go by the name of the original. The study described below has a case:
errors printed in 1972 under the name of Hagedorn and Brown [@hagedorn1965] are those of
a modified form [@espanol1969].

rodlift is for researchers who need a baseline that others can reproduce: a new
correlation compared with the published ones on the same fluid and well, or cards
computed for known conditions. It is also for production engineers who want these
calculations in a script, for students and teachers, and for developers who need a
tested dependency under a permissive licence.

# State of the field

Open-source software exists for some of these steps. For fluid properties and pressure
drop in pipes there are fluids [@fluids], neftpy [@neftpy] and petropt [@petropt]. For
the pressure along a well, its traverse, and nodal analysis there are PressureDrop.jl
[@noynaert2019], pyResToolbox [@pyrestoolbox], under the GPL, and ResX [@resx]. Of the
projects that we found, three model the rod string or the pumping system: ResX, which
computes a pump card from a measured surface card; PU [@pu; @kopei2017; @kopeietal2017],
scripts for Python 2 and Modelica under the GPL; and the scripts of @hansen2019, which
have no licence. In none of them did we find a package that a program can install and
import with a model that predicts: the pump with its valves and its gas, moved by the
kinematics of the unit, in the fluid and the flow of its well. The searches of December
2026 (PyPI, GitHub and this journal) and tables of what they found are in the
documentation.

rodlift was written, and not added to one of these projects, for three reasons. First,
the pump needs its fluid and its well: in rodlift the pump compresses the oil and the
gas of the fluid model that the traverse uses, and its discharge pressure is a traverse
of the annulus between the rods and the tubing. ResX, the nearest project in licence and
aim, starts from the measured card; rodlift starts from the well, to predict the card.
Second, the licence: rodlift is meant to be a dependency of any program, closed ones
included, and code under the GPL, the LGPL or a non-commercial licence, such as that of
ManyWells [@grimstad2026], cannot become part of it. Third, the record of the evidence:
rodlift keeps, for each method, the publication that it was checked against, which is
easier to keep in a package made for it than to bring into another.

# Software design

The design follows from one aim: a number from rodlift is the number of the method that
it names, and a reader can check it against the publication.

- **As published, with the departures named.** A method keeps the defects of its
  publication. Where a book has modified a method, both forms are there under their own
  names, and the original warns where it meets the defect. One best form of each method
  would be simpler to use, and would hide which form gave a result.
- **The units of the paper inside, SI outside.** An equation keeps the constants that
  its publication prints, so the code can be held beside the page. The cost is a
  conversion in every method.
- **Refuse, warn or report, never clip.** An input that cannot describe a well raises an
  error, a value outside the range of a correlation gets a warning, and a calculation
  that did not succeed returns what it reached, with a status that says why. A clipped
  input would give the numbers of another well, with nothing to show it; the caller, in
  return, has to read the status.
- **Functions, and one dependency.** A method is a function and the objects are
  immutable: no model of a well is changed step by step, so a calculation can be read
  from the arguments of its call. With NumPy alone, the numerical methods are rodlift's
  own: more code to test, for an installation with little to break.

The tests check each method against the worked examples of its publications; against
data from a separately maintained reference implementation, which guards against
regressions but is not independent evidence; against fluids, neftpy, petropt,
pyResToolbox and ResX; and against physical identities and limits, with property-based
tests [@maciver2019]. A mutation check changes the constants one at a time, and records
those that no test notices.

\autoref{fig:cards} shows one of these examples, which the handbook of @takacs2015
[pp. 297-298] solves with the wave equation: rodlift's peak polished-rod load is 0.3 %
above the printed 18,263 lbf, and its polished-rod power 9.6 hp against about 9.7 hp.
Two examples that the handbook solves by the charts of API RP 11L are a looser check,
since their damping is assumed: at a factor of 0.1, rodlift's peak load is within 3 %
and its minimum load 11 % lower [@takacs2015, pp. 264-267].

![Surface and pump cards of Example 4.12 of @takacs2015 as rodlift computes them, with
the handbook's printed peak load and the minimum load of its
figure.\label{fig:cards}](cards.png){width=100%}

# Research impact statement

rodlift has been public since 29 November 2026, with its releases on PyPI and archived
on Zenodo. We know of no publication by others that uses it yet.

What it offers is a benchmark that anyone can run again: a study [@wellstudy] of the 25
pressure-gradient correlations against the measured pressures of 71 flowing oil wells
from two published tables [@aziz1972; @chierici1974]. It installs rodlift as a user
would, publishes the transcribed data, and computes every number again in continuous
integration. @aziz1972 also print, well by well, the errors of four methods as programs
of their time computed them, which the study compares with rodlift's:

| Method | Wells | Printed, % | rodlift, % | Median difference |
|:--|--:|--:|--:|--:|
| @aziz1972 | 44 | 8.9 | 8.4 | 1.0 |
| @orkiszewski1967 | 43 | 8.9 | 10.6 | 2.3 |
| @dunsros1963 | 35 | 11.1 | 10.5 | 4.2 |
| @hagedorn1965, modified | 35 | 20.5 | 19.9 | 4.9 |
| @hagedorn1965, original | 35 | 20.5 | 44.6 | 23.2 |

: Mean absolute error of the bottom-hole pressure in the wells of @aziz1972, as printed
and as rodlift computes it, and the median difference between the two errors of a well,
in percentage points.

For the method of @aziz1972, rodlift is within 2 points of the authors' own program in
28 of the 44 wells, although the paper gives neither gas gravity nor temperature. In the
last two rows, the printed errors are, on average, those of the modified form
[@brill1999], not of the original. The study has limits: both papers tested their own
methods on these wells, and 71 vertical wells say nothing of deviated wells, gas wells
or high rates. Its first version has already changed rodlift: it chose the default
method for the tubing of a pumped well.

rodlift is tested on Linux, macOS and Windows with Python 3.11 to 3.15, and documented
in English and Portuguese.

# AI usage disclosure

rodlift is developed with AI assistance. Claude Code (Anthropic), with the models Claude
Opus 5.5 and Claude Fable 5.2, was used to draft much of the code, the tests and the
documentation; to compare the code with the publications; to review the whole library
before release 0.7.0; and to draft the study of measured wells and this paper. Commits
written with it name the model. Correctness does not rest on the assistant: the rules of
the repository forbid an equation, a constant or an expected value written from memory,
and every change passes the tests, the type checker and the build of the documentation
before it can be merged. The author framed the problem, made the design decisions, and
reviewed and validated every AI-assisted change before it was merged.

# Acknowledgements

We thank the authors of fluids, neftpy, petropt, pyResToolbox and ResX, and of the two
papers of measured wells: the comparisons of rodlift rest on their work.

# References
