# Design decisions

The decisions that shape rodlift: what each one is, why it was taken, and what it
costs. The rules that follow from them for a contribution are in
[CONTRIBUTING](https://github.com/andrefellipe/rodlift/blob/main/CONTRIBUTING.md), and
the limits of the methods in [Scope and limitations](scope.md).

## Methods as published

**What.** Every method comes from a paper, a standard or a textbook, and is implemented
as published. A printed typo is corrected only on evidence (a worked example, an
erratum, a second reproduction), given in the code and in its documentation. Nothing
proprietary goes in: no coefficients, data or code that cannot be published under the
Apache License 2.0.

**Why.** A user can then check any number against its source, and a result of rodlift
is a result of the method that it names. Where rodlift combines published pieces in its
own way, the API documentation says so, and the
[verification page](verification.md#modelling-choices) lists the notable cases.

**What it costs.** A method keeps the defects of its publication. Where a book has
modified a method, the modified one is a method of its own beside the original:
`hagedorn_brown_modified` and `orkiszewski_modified` take modifications that Brill &
Mukherjee (1999) give, and `hagedorn_brown` and `orkiszewski` stay as published, with a
`CorrelationRangeWarning` where they meet the defect that the modification removes
([Scope and limitations](scope.md)).

## SI at the boundary

**What.** Public functions take and return SI units: Pa (absolute), K, m, m³/s, kg/m³,
Pa·s. The quantities without a dimension keep their usual definitions: °API, and the
specific gravities of the gas and the water. Inside a function the equation is written
in the units of its paper, with its constants as printed.

**Why.** One system of units for every argument: a result of one function goes into
another as it is, and no function has an argument for its units. Inside, the equation
can be read line by line against the paper.

**What it costs.** A value in oilfield units is the most likely slip, and passes as a
number. A value that looks like the wrong units (°C for K, psi for Pa) gets a
`UnitsWarning`, and [`rodlift.units`](units.md) has the converters and the value of each
oilfield unit in SI.

## Evidence by method

**What.** The [verification page](verification.md) gives, method by method, the
strongest check that it has had: against the original publication, against a book or a
paper that reproduces it, or only against the reference implementation where the
original could not be obtained. It lists what could not yet be checked, with its
possible effect, and the differences that a check found and the code still has.

**Why.** Agreement with the reference implementation shows that the code does what it
is meant to do, not that each constant is the one of the paper. That implementation is
not independent evidence: it was corrected together with rodlift whenever a check
against a publication found an error ([Validation](validation.md)). Which source a
method was checked against is therefore said for each, so that a user can weigh it.

**What it costs.** A method checked against a reproduction carries the errors of the
reproduction, and says so by its level. A check finds only what it looks at: a
[mutation run](verification.md#constants-that-the-tests-hold) changes every constant in
turn and says which tests notice it.

## Work budgets, not timings

**What.** The speed of `simulate`, of the traverses and of the operating-point searches
is guarded by counting their work: evaluations of the fluid properties, iterations of a
solver, evaluations of an outflow curve (`tests/test_work_budgets.py`). Each budget is
the count measured when its test was written, plus a margin of about 25 %. Times are
measured apart, once a week, and fail nothing.

**Why.** A time varies from one machine to the next, and from one run to the next on the
same machine: a test of time fails at random, or has a margin too wide to see a
regression. A count is the same on every machine. It caught the regressions that
mattered: before the speed-ups of December 2026 the traverses needed 4.6 to 5.2 times
more iterations, and until 0.4.0 `simulate` evaluated the fluid properties at every time
step with the valves closed, 2,761 times in the run of the test against once now.

**What it costs.** A change that makes each unit of work slower, and not more numerous,
passes the budgets. The weekly times are there for it, and a claim about speed in a pull
request comes with a table of them. A change that needs more work raises its budget in
the same pull request and says why.

## The rod-string solver

**What.** `simulate` solves the damped wave equation of Gibbs (1963) by the explicit
central-difference scheme on a staggered grid: velocities at the nodes, loads in the
cells, all cells of one length. The time step comes first, from the points per cycle,
and the string gets the most cells that keep the Courant number at or below 1. A change
of rod diameter can fall inside a cell, whose compliance and node masses are integrals
over the sections that it holds ([Rod string and pump](theory/rod-pump.md#the-grid)).

**Why.** The scheme is stable at a Courant number up to 1, and near 1 it carries a stress
wave with hardly any numerical dispersion. With the integrals, a section of any length,
a few metres of sinker bars among them, has its exact mass and static stretch, and the
grid needs no node at each change of diameter. The scheme of 0.3 converged to the same
solution, but slowly and erratically: on a string of 1,500 m in two sections its peak
polished-rod load was 3.9 % low at its default of 200 steps per cycle and still 0.1 %
off at 4,000, and with 100 m of sinker bars at the bottom it was wrong by tens of
percent below about 800 steps. This one is within 0.07 % at 1,000 steps on the first
string (0.4.0, issue #61).

**What it costs.** The valves put sharp corners on the loads, where the error falls only
in proportion to the time step. With the default grid the peak and the minimum
polished-rod loads are within a few tenths of a percent of those of a much finer grid in
most wells, and less close above 10 strokes/min and in strings shorter than 750 m;
doubling the points per cycle checks a result
([Accuracy](theory/rod-pump.md#accuracy)). `diagnose`, which starts from a measured
surface card, solves the same equation downwards, by the finite differences of Everitt
& Jennings (1992) or by the Fourier series of Gibbs & Neely (1966).

## What is public

**What.** A name is public when it is in the `__all__` of a module whose name has no
leading underscore; the API reference shows exactly those. Every public name, with its
arguments, their kinds, types and defaults, and the fields of a class, is held by a
snapshot (`tests/public_api.json`). A public name is renamed or removed only after at
least one release in which the old form works and issues a `DeprecationWarning` that
names its replacement. From 1.0 on, rodlift follows semantic versioning.

**Why.** Python cannot hide a name, so what a user may rely on has to be said; the list
of `__all__` says it, and the snapshot makes every change of it a deliberate one, which
fails a test until the snapshot is written again. The warning gives a user a release in
which to change, pointed at the line of their code.

**What it costs.** The numbers are not frozen with the names: a result may change in any
release where a bug is fixed or an equation is corrected, and the changelog lists it
under *Fixed* ([Stability of the API](scope.md#stability-of-the-api)). A correct
number is worth more than the same number again.

## Refuse, warn or report, never clip

**What.** An input that cannot describe a well (a negative diameter, a water cut above
1, a value that is not a number) raises `InvalidInputError`. An input outside the range
of a method gets a warning: `CorrelationRangeWarning`, `UnitsWarning` or
`ConvergenceWarning`. A calculation that ran and did not succeed returns its result with
a `status` that says why, and NaN in each value that has no meaning then. No input is
clipped without a word.

**Why.** A clipped input gives the numbers of a well other than the one described, and
nothing in them shows it. A status keeps what the calculation reached, which an
exception would throw away: the part of the pipe that a traverse computed, the rate at
which a search ended ([Results that did not succeed](scope.md#results-that-did-not-succeed)).
A function that runs others many times collects their warnings and passes on, once,
what concerns its own result, so that a traverse of hundreds of states says a thing
once.

**What it costs.** A user has to read the status: `ok` is true for `"ok"` alone, and
`raise_for_status()` turns any other status into an exception for code that prefers
one.

## Numbers or arrays, and one dependency

**What.** A function takes numbers or arrays and returns the same shape, computed by
NumPy operations and not by a loop over the elements. NumPy is the only dependency. For
the fluid at one pressure and temperature, which a traverse asks for thousands of times,
`BlackOil.properties`, `liquid_viscosity` and `liquid_surface_tension` take a second
path that builds no arrays and returns the numbers of the path on arrays to the last
bit, with the same warnings and errors.

**Why.** A study over a range of inputs is one call. One dependency keeps rodlift easy to
install and to keep installed. The second path takes about a sixth of the time of the
path on arrays.

**What it costs.** Every equation of the fluid properties is written once, in a kernel
that both paths call, and a test compares the two paths, number by number and warning by
warning ([CONTRIBUTING](https://github.com/andrefellipe/rodlift/blob/main/CONTRIBUTING.md#fluid-properties-at-one-state)).

## The classes are the data format

**What.** A well as data has the keys that the classes have as fields. A
[case](case.md) is read by the constructors that Python code calls, and written from
the fields that the objects hold. A field that holds a number declares its kind of
quantity once, beside its type, and the reading of a value with its unit, the writing,
the JSON Schema and the check of the documented units all come from that declaration.
TOML and JSON are read with the standard library.

**Why.** A second description of the inputs, such as a schema written by hand or a set
of models beside the classes, would have to follow every change to a class, and would
differ from it sooner or later. With one description, the values of a case are checked
by the code that checks them in Python, with the same messages, and a new field is in
the format when it is in the class. A program that reads a file and a program that
receives a well from another program then get the numbers that Python code gets. No
dependency was added.

**What it costs.** The names of the format are the names of the API: a field that is
renamed breaks files as it breaks code, so the format is bound by the rule of the
public API. The format says no more than the classes do, and the arguments of a
calculation that are not fields of a class are not in a case. The schema says the form
of the data and not the ranges of the values, which the constructors check. The units
are a closed list.

## A command is a function that returns data

**What.** The [command-line program](cli.md) is in the package, written with `argparse`
of the standard library. Behind each command is one function that takes a case and
returns plain data: the status, the inputs, the methods, the result with the kind of each
quantity, and the warnings. The program reads the command line, calls the function and
writes what it returns, as a table or as JSON. Its commands, their arguments, the keys of
the JSON and the exit statuses are public, and a snapshot holds them (`tests/cli.json`);
its module is private.

**Why.** An engineer with a well in a file, a script in another language and an AI agent
with a shell get the numbers that Python code gets, because the command calls the code
that Python calls: the tests compare each result with the direct call, to the last
digit. The data are apart from the way they are written, so that another way in, such as
a server for the assistants that have no shell, calls the same functions and returns the
same data. No dependency was added, and so there is no extra whose absence a command
would have to explain.

**What it costs.** `argparse` writes no completion for a shell, and its help changes with
the version of Python, so the words of the help are not held as the arguments are. A
command gives one result of one calculation: a study over many wells is a loop in a
shell, or a few lines of Python. Every command is one more thing that is public: an
argument that is renamed breaks a script as it breaks code.

## A tool takes no unit for granted

**What.** The [server for AI assistants](mcp.md) is in the package, behind the extra
`mcp`: the SDK of the Model Context Protocol is installed for the server alone, and
`import rodlift` never imports it. A tool is the function behind a command of the
command-line program, and its answer is the JSON of that command. Its arguments are parts
of a [case](case.md) under their names, read by the reader of a case with one difference:
every quantity carries the name of its unit, and a number alone, which a case file takes
as SI, is refused. The schema that a model is given is written from the input classes, as
the schema of a case is, and a snapshot holds it with every description
(`tests/mcp.json`).

**Why.** A person who writes a case file chose its units and can read them again. A model
fills in an argument from a conversation in which the pressure was 2,175 psi, and a
number alone would be read as pascals without a word: the answer would be wrong and
would not look so. With the unit required, the schema says what a tool needs, a call
without a unit comes back with the place of what is missing, and the answer repeats the
inputs that it used. One format for a command and for a tool is one format to document
and to keep stable, and the tests compare the answer of a tool with the direct call, to
the last digit. A description is all that a model knows of a tool, so one changed word is
a change to review, which the snapshot shows.

**What it costs.** The extra brings the SDK and what the SDK needs, in versions that
rodlift does not choose, and a protocol that changes faster than a correlation does: the
tests of the server run with the oldest SDK that the extra allows and with that of the
lock file. A fluid copied from a case file, where a number alone is SI, has to be given
its units before a tool takes it: the same data have two forms. A range of states is as
many calls. Every tool is one more thing that is public, and its description is read by
a model that no test of rodlift runs.
