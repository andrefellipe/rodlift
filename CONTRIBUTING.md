# Contributing to rodlift

Thank you for considering a contribution. rodlift is a library of **published**
production-engineering methods, each checked against its original source, so a
contribution is as much about evidence as about code. This guide explains what we
accept, how to set up your environment, and what a pull request needs in order to be
merged.

The decisions behind its rules, each with its reasons and what it costs, are on the
[Design decisions](https://rodlift.andrefellipelabs.com/latest/design/) page.

Please follow the [code of conduct](CODE_OF_CONDUCT.md). Report security issues
privately, as described in [SECURITY.md](SECURITY.md), never in a public issue.

## Ways to contribute

| You want to… | Do this |
|---|---|
| Report a wrong result, a crash or a confusing message | Open a [bug report](https://github.com/andrefellipe/rodlift/issues/new?template=bug_report.yml) with a minimal script, the output you got and the output you expected (with its source, e.g. a worked example in a book). |
| Ask for a new correlation, model or option | Open a [feature request](https://github.com/andrefellipe/rodlift/issues/new?template=feature_request.yml) **with the published source**. |
| Fix a typo or improve the documentation | Open a pull request directly. |
| Implement a method or fix a bug | Comment on (or open) the issue first so we can agree on the approach, then open a pull request. |
| Check a method against a source we could not obtain | See the open items on the [verification page](https://rodlift.andrefellipelabs.com/latest/verification/#open-items); a page reference or a worked example is a valuable contribution in itself. |

## What belongs in rodlift

- **Published methods only.** Every correlation or model must come from a peer-reviewed
  paper, a recognised standard (API, ISO, ASTM) or a textbook, and must be implemented
  as published. If the publication has a typo, implement the corrected form, explain
  the correction in a comment and in the docstring, and show the evidence (a worked
  example, an erratum, a second reproduction).
- **No proprietary or unpublished material.** Do not contribute code, coefficients or
  data that you are not free to publish under the Apache License 2.0, and do not copy
  text, tables or figures from copyrighted books beyond short quotations with a
  citation.
- **Scope.** The current scope is described on the
  [scope page](https://rodlift.andrefellipelabs.com/latest/scope/). Discuss methods outside it
  (e.g. gas lift, electric submersible pumps) in an issue before writing code.

## Development setup

rodlift uses [uv](https://docs.astral.sh/uv/), version 0.7.0 or newer, and supports
Python 3.11 and newer.

```bash
# 1. Fork the repository on GitHub, then:
git clone https://github.com/<your-user>/rodlift
cd rodlift
uv sync                      # creates .venv with the package and all development tools

# 2. Check that everything passes before you change anything:
uv run pytest                # unit tests, reference-data tests and doctests
uv run ruff format --check src tests .claude/hooks
uv run ruff check src tests .claude/hooks
uv run mypy                  # strict type checking
uv run mkdocs build --strict # documentation
```

`uv run pytest` runs the tests in one process. `uv run pytest -n logical --dist loadfile`
runs them in as many processes as your machine has processors, as the jobs of the CI do
(see [Continuous integration](#continuous-integration)).

`uv run mkdocs serve` previews the documentation at <http://127.0.0.1:8000> while you
edit it.

The repository has [pre-commit](https://pre-commit.com/) hooks
(`.pre-commit-config.yaml`): no white space at the end of a line, a newline at the end of
every file, YAML and TOML that can be read, no file above 1,024 kB, and ruff on every
Python file. The CI runs them on every pull request. `uv run pre-commit install` makes
git run them at each commit, and `uv run pre-commit run --all-files` runs them once.

## Repository layout

| Path | Contents |
|---|---|
| `src/rodlift/pvt/` | Black-oil fluid properties (oil, gas, water, `BlackOil`) |
| `src/rodlift/flow/` | Multiphase-flow correlations, holdup, friction, flow patterns |
| `src/rodlift/traverse/` | Pressure and temperature traverses along pipes and wells |
| `src/rodlift/rodpump/` | Sucker-rod pumping: simulation, kinematics, torque, diagnostics, slippage |
| `src/rodlift/inflow.py`, `src/rodlift/nodal.py` | Inflow performance relationships and nodal analysis |
| `src/rodlift/units.py` | Unit conversions (the public API is SI) |
| `src/rodlift/plot.py` | The plots of the results, which need Matplotlib (the extra `plot`) and which nothing else in the package imports |
| `src/rodlift/_cli.py`, `src/rodlift/_calculations.py`, `src/rodlift/_catalogue.py` | The command-line program `rodlift`, the calculations that it writes as data, and the methods that are chosen by a name, with their sources |
| `src/rodlift/mcp.py`, `src/rodlift/_tools.py` | The server for AI assistants `rodlift-mcp`, which needs the SDK of the protocol, and its tools as data that need no SDK: their descriptions, their schemas and their calls |
| `packages/rodlift-mcp/` | The distribution `rodlift-mcp`, which the extra `mcp` installs: the command of the server, with rodlift and the SDK as its requirements and no code of its own |
| `server.json` | The entry of the server in the official registry of MCP servers, which the release publishes |
| `bundle/` | The server as a bundle for Claude Desktop (MCPB): its manifest, the version of `rodlift-mcp` that it installs with uv, and the script that starts it |
| `skills/rodlift/` | The skill for coding agents: how to use the library and the command, for an agent that has a shell |
| `tests/` | Tests, mirroring the package layout |
| `tests/reference/` | Golden reference data (JSON) and their tolerances (`tolerances.toml`) |
| `tests/crosscheck/` | Comparisons with other open-source packages, and with one installed from its repository by a workflow of its own (see [Tests](#tests)) |
| `crosscheck_gpl/` | Comparisons with a package under the GPL, kept out of the distributions (see [Tests](#tests)) |
| `tests/mutation.py`, `tests/mutation_contexts.py`, `tests/mutation_record.json` | The check that the tests notice a changed constant, its plugin for pytest, and the constants that the tests do not hold (see [Tests](#tests)) |
| `tests/assistant.py`, `tests/assistant_questions.toml` | The check that a model uses the tools of the server and the skill well, which is run by hand because it costs money, and its questions with their known answers (see [Tests](#tests)) |
| `tests/installed.py` | The check of what a user installs, from the files of a build (see [Continuous integration](#continuous-integration) and [Releases](#releases)) |
| `docs/` | Documentation (MkDocs Material; API pages are generated from docstrings) |
| `mkdocs.yml`, `mkdocs_hooks.py` | Configuration of the documentation, and the checks that run when it is built |
| `mkdocs_figures.py` | The figures of the guides, drawn from their examples with the plots of `rodlift.plot` when the documentation is built |
| `mkdocs_commands.py` | The reference page of the command-line program, written from its parser when the documentation is built |
| `mkdocs_tools.py` | The reference page of the tools of the server for AI assistants, written from what the server publishes when the documentation is built |
| `overrides/`, `.github/pages/` | The template of the tags that a link to a page shows; the files of the root of the site, and the program that names the canonical address of each page (see [What a search engine and a link show](#what-a-search-engine-and-a-link-show)) |
| `paper/` | The paper for the Journal of Open Source Software (`paper.md`), its bibliography (`paper.bib`), and its figure (`cards.png`) with the script that draws it (`figure.py`) |
| `AGENTS.md`, `CLAUDE.md` | Instructions for AI agents, a summary of this guide (see [AI assistance](#ai-assistance)) |
| `.claude/` | Settings shared by those who use Claude Code here, and the hook that they start |

## Making a change

1. **Branch** from an up-to-date `main`, named after the kind of change:
   `feat/<short-name>`, `fix/<short-name>`, `docs/<short-name>`, `test/<short-name>`,
   `refactor/<short-name>` or `ci/<short-name>`.
2. **Commit** with [Conventional Commits](https://www.conventionalcommits.org/):
   `feat: …`, `fix: …`, `docs: …`, `test: …`, `refactor: …`, `ci: …`, `chore: …`.
3. **Keep pull requests focused**: one method or one fix per pull request. A defect that
   you find on the way gets an issue of its own.
4. **Title the pull request** after the change and its sources, e.g.
   *"Plunger slippage (Patterson et al. 1998–2007, laminar gap flow)"* or
   *"Fix Mukhopadhyay downhill holdup exponent (Mukherjee, Beggs & Brill 1981)"*.
   Pull requests are merged with a merge commit, so the title of the pull request and
   every commit of the branch stay in the history of `main`: give each commit a message
   that can be read on its own.
5. **Add a line to `CHANGELOG.md`** under *Unreleased* (Added, Changed, Fixed or
   Breaking changes), written from a user's point of view. A change that code written for
   the last release can notice goes into the section of the coming release on the page
   *Upgrading* too (`docs/upgrading.md` and its Portuguese version): a number or a default
   that moves, an input that is refused or reported where it passed, a name that is
   deprecated.
6. **Fill in the pull-request template**, including how you verified the change.

## Implementing a method: checklist

- [ ] **Cite the source.** The module docstring has a numpydoc `References` section
      with the full citation (authors, year, title, journal, volume, pages, DOI if
      any); the function docstring names the equations it implements (e.g. "Eq. 12").
      An entry is written `.. [Name2000] Author (2000). Title.` and cited as
      `[Name2000]_`. On the API pages the citation becomes a link to the entry, and the
      build fails when a citation has no entry in its docstring, its class or its module.
      The entry of a publication has the same text and the same name in every docstring,
      which `tests/test_catalogue.py` checks: the section, the page or the equation goes
      into the sentence that cites it, as in `[Takacs2015]_, §4.5.2, Eq. 4.91`.
- [ ] **SI at the boundary.** Public functions take and return SI units (Pa absolute,
      K, m, m³/s, kg/m³, Pa·s). Convert with `rodlift.units`, and implement the
      equations in the units of the paper inside the function.
- [ ] **Vectorise.** Accept scalars or arrays (`ArrayLike`), use NumPy operations
      (`np.where` for branches), broadcast the inputs, and return a `float` for scalar
      input (see `rodlift._typing.to_output`).
- [ ] **Validate inputs.** Raise `InvalidInputError` for impossible inputs (negative
      diameters, a water cut above 1, NaN; see `rodlift._validate`). Warn with
      `CorrelationRangeWarning` outside the range the method was developed for,
      `UnitsWarning` for values that look like the wrong units, and
      `ConvergenceWarning` when an iteration stops early. Do not clip inputs silently.
      The warning is a call of `report` ([Warnings](#warnings)). An argument of type
      `float` is one number: compute with the float that `require_number` returns, and
      keep it in a field of an input class with `number_field`.
      `tests/test_input_types.py` finds each such argument by its annotation. A
      function of one correlation in `rodlift.pvt` calls `require_arguments`, which
      reads what each argument may be from its declaration, `ARGUMENTS`; an argument
      with a new name is declared there.
- [ ] **Type everything.** The package passes `mypy --strict`; avoid `Any` in public
      signatures. A function that takes a number or an array has two overloads: every
      array argument a `float`, which returns `float`, and its own signature, which
      returns `FloatArray` (see `FloatOrArray` in `rodlift.typing`). A function that
      returns a record of them returns the record of floats and the record of arrays,
      as `FluidProperties[float]` and `FluidProperties[FloatArray]`, and the record is
      generic in `ValueT_co` (`rodlift._typing`). `tests/test_typing_overloads.py`
      holds every public function to it.
- [ ] **Document.** Every public function and class has a numpydoc docstring with the
      unit of every parameter and return value. Export public names in the package
      `__init__.py` and its `__all__`; give a new module a page of its own in
      `docs/api/` (a heading and the line `::: rodlift.package.module`), a line in the
      navigation of `mkdocs.yml`, and a row in the overview of its package where there
      is one. A test holds all three. A page shows only what has a docstring, so a
      public constant or type alias has one on the line after it; the build fails when
      a name of an `__all__` has no entry on a page. Name another object as Sphinx does,
      as `` :func:`simulate` `` or `` :class:`~rodlift.pvt.BlackOil` ``: on the pages it
      becomes a link to the entry of the object, or code for an object of another
      package, and the build fails when a path of `rodlift` names nothing. Write a list
      with `*` or `-`: Markdown also reads a line that begins with `+`, or with a number
      and a full stop, as an item of a list.
- [ ] **List a method that is chosen by a name.** A method that a caller chooses by
      its name, such as a correlation of the pressure gradient or a method of the
      dead-oil viscosity, gets its line in `rodlift._catalogue`, with the keys of the
      references that its documentation cites and each new reference as the docstring
      writes it. `rodlift methods` lists it from there, and `tests/test_catalogue.py`
      fails until the catalogue and the docstrings agree.
- [ ] **Record the verification.** Add or update the method's row in
      `docs/verification.md` (what it was checked against) and, if it has limits, in
      `docs/scope.md`.
- [ ] **Keep the translation in step.** The guide pages have a Portuguese version
      (`docs/<page>.pt-BR.md`). When you change the code or the sections of a guide page,
      make the same change in its translation (the tests compare them); if you do not
      write Portuguese, copy the new English text there and say so in the pull request.

### Fluid properties at one state

A traverse asks for the fluid at one pressure and temperature at a time, thousands of
times in a nodal analysis. For such a state, given as plain numbers,
`BlackOil.properties`, `liquid_viscosity` and `liquid_surface_tension` take a second
path, which builds no arrays and takes about a sixth of the time. It must return the
numbers of the path on arrays to the last bit, with the same warnings and the same
errors: `tests/pvt/test_single_state.py` compares the two. When you add or change a
fluid-property correlation in `rodlift.pvt`:

- Write its equation once, in a private kernel (a function named `_..._field`) that
  both paths call, with arithmetic that works on a number and on an array alike. The
  branches (`np.where`, `np.clip`) stay outside the kernel, in each path.
- Keep the logarithms, exponentials and roots as calls of NumPy (`np.log`, `np.exp`,
  `np.sqrt`), which round alike for a number and for an array.
- Raise to a power with `np.power`, take a root with `np.sqrt` and write a square as a
  product. The operator `**` is the power of the C library on a number and NumPy's own on
  an array, and the two need not round alike on every machine.
- In an iteration, keep a state at the value of the pass in which it converged while the
  others go on. Otherwise its last digits depend on the other states of the array.
- Leave to the path on arrays what it reports from its own lines (a chart read beyond
  its end, a state outside the range of a method): the path for one state returns
  `None` there and `properties` goes on as before.

A new method of an existing property is compared without more ado (the tests take the
methods from their `Literal` types), also for a state among others in an array, and a
test of the same module fails if a function of `rodlift.pvt` uses `**`. The budget
`traverse_states_on_arrays` of `tests/test_work_budgets.py` fails if a traverse goes back
to the arrays.

## Tests

Every change needs tests, and a new method needs three kinds:

1. **Published examples.** Reproduce the worked examples or tables of the original
   paper, or of a book that reproduces it. Say where each number comes from (table,
   page, figure) in a comment, and justify the tolerance (e.g. "printed to three
   significant figures", "read from a chart").
2. **Exact identities and limits.** Cases with a known answer: an analytical solution,
   a limit in which the method reduces to a simpler one, an inverse function.
3. **Property-based tests** with [Hypothesis](https://hypothesis.readthedocs.io/) for
   invariants over the whole input range: finite and physical results, monotonicity,
   inverses, symmetry. `tests/flow/test_flow_properties.py` shows the style.

Some datasets in `tests/reference/` come from a reference implementation of the same
equations, maintained privately by the maintainers (it is not public). If your change alters those results on purpose
(e.g. a correction to a published equation), say so in the pull request and a
maintainer will regenerate the data. Do not edit the JSON files by hand. Each file says
in its first lines when it was generated, by which state of the generator (a hash) and
with which seed for its input cases; the [Validation page](docs/validation.md) explains
the fields.

The comparisons with those data are tested themselves. `tests/test_reference_comparisons.py`
gives each of them the results of rodlift with one thing wrong: a result that ends early,
or a number that is off by twice the tolerance of its comparison. The comparison has to
fail for each, and to pass with the same number off by half the tolerance. A comparison
that gains a quantity gets its wrong results there, and so does a new file of tests that
reads the reference data, which that file names.

**Cross-checks with other packages.** Where another open-source package has the method
in the same form, compare rodlift with it in `tests/crosscheck/`. Those packages are in
the dependency group `crosscheck`, which `uv sync` does not install: the tests are
skipped without them, and run with

```bash
uv run --group crosscheck pytest tests/crosscheck
```

A cross-check compares the two packages where they follow the same rules, names the
states that it leaves out, and explains every difference that is not rounding, in the
test and under *Public cross-checks* on the verification page. A new package joins the
group only under a permissive licence (MIT, BSD, Apache), and after its source has been
read: it runs on the machine of everyone who runs these tests.

A package under the GPL or another copyleft licence is compared apart, in
`crosscheck_gpl/`: that directory is not in the distributions of rodlift, the package
is not in `pyproject.toml` or `uv.lock`, and the workflow *Cross-checks (GPL)* installs
it for the run. A comparison there calls the public functions of the package and
compares numbers. Do not copy its code, there or into rodlift: where the two disagree,
the publication settles it. `crosscheck_gpl/README.md` says how to run them.

A package under a permissive licence that is not on PyPI is not in the group either: a
member of the group must resolve in `uv.lock`. Its test is in `tests/crosscheck/` and
skips itself where the package is not installed, and its requirement names the full
hash of a commit of the package's repository. A workflow of its own installs it for the
run, as *Cross-check (ResX)* does with `tests/crosscheck/requirements-resx.txt`.

**Mutation testing.** A test that runs a line does not always look at its numbers.
`tests/mutation.py` changes every constant of `rodlift.pvt` and of
`rodlift.flow.correlations`, one at a time, by 10 % and by 1 %, and runs the tests that
can notice it: those that run the constant, those that use a value which their file or a
shared fixture computed with it, and those of a file of tests that reads it by its name. A
constant is *held* when a test fails at both sizes, and that test says more than that a
number is what it was: it is not one against the reference data, and not one that compares
what the library gives with a stored copy of what it gave. The examples of the docstrings
are such tests. So is a test that reads what it expects from a page of the guide, from a
recorded conversation or from another file that is written from what the library gives
(a snapshot such as `tests/public_api.json`, the file of the jumps), and so is one that has
the numbers of an example of the guide written in it, to run that example another way
(through the command, through a tool of the server, from a case). Such
a test has the marker `stored_output`, and a new test of that kind gets it
(`@pytest.mark.stored_output`). It fails with every constant that its output passes
through, whether the value is the published one or not. A test that counts the work of a
calculation against a budget (`tests/test_work_budgets.py`) has the marker `work_budget`,
and the tool does not run it: a count is not a look at a number, and a changed constant
can take it past its budget on one system and not another. The constants that are not held
are listed in `tests/mutation_record.json`, each with what happened: `a test`,
`reference data` (only a test against `tests/reference/` or against a stored output fails)
or `none`. A change can keep a loop from ending: tests that give no result in four times
their usual time are run again with nothing else at work, and when they do not end then
either the change counts as one that a test notices, and the report names it. pytest can
also end with an error and name no test, though its tests pass. The tests are then run
once more, and if they end so again the tool stops with what pytest printed. The tool
gives a changed copy of the package to the tests through `PYTHONPATH`. A test that starts
the library in a process which would not get that variable passes it on (`as_started` in
`tests/test_mcp.py`): the process would otherwise be the installed package, and a
comparison with it would fail for every change. When you add a constant, or change the
tests of a correlation, run the tool on that module:

```bash
uv run --group crosscheck python tests/mutation.py --only pvt/gas.py --check
```

It fails when a constant is held less well than the record says, and names it. Add the
test that is missing: a published example that would be wrong with the constant 1 % off
holds it best. Where there is no such example, say so in the pull request and write the
record again, with `--update` in place of `--check`. Write it again as well when the check
says that it has another number of constants, as after you have added some that are held:
the number tells one that is held from one that no run has tried yet. The record is not
edited by hand.

The tool begins with a run of every test, in one process, to see what runs each line. In
December 2026 that took nineteen minutes on a machine of 15 cores. With fourteen processes
`pvt/gas.py` then took fourteen minutes, `pvt/oil.py` twenty-three, and `pvt/water.py` an
hour, though it has a fifth of the constants of `pvt/oil.py`. A change that no test
notices runs every test of its constant: most constants of `pvt/water.py` have thousands
of tests, and most of `pvt/oil.py` fewer than two hundred. What the first run found can
be kept, for another module or another try:

```bash
uv run --group crosscheck python tests/mutation.py --write-first-run ../first-run.json
uv run --group crosscheck python tests/mutation.py --first-run ../first-run.json \
    --only pvt/oil.py --check
```

The tool refuses it when a file of the project, Python or a package has changed since: a
test that you add needs a new first run. Every change of all the constants is work for
the *Mutation* workflow, which does it on request: in December 2026 that took six hours,
with sixteen machines of GitHub at a time. Once a week the workflow looks only for what
got worse, with `--trust-record`: a change that the record says no test notices is not
tried again (see [Continuous integration](#continuous-integration)).

**Questions for an assistant.** The tests of the server for AI assistants show that a tool
gives what the library computes, and not that a model picks the right tool, gives it the
quantities of the user in their units and says the number that came back, with its
warnings. `tests/assistant.py` asks a model: it puts the questions of
`tests/assistant_questions.toml`, whose answers are known, several times to a model that
has the tools and to the same model without them, and counts the conversations that pass.

```bash
uv run python tests/assistant.py --budget 20 --out talks.jsonl
uv run python tests/assistant.py --from talks.jsonl
```

A run costs money, on the account of the client, which is Claude Code. `--budget` is the
most that it may spend, in US dollars at list prices, and has no default. The second
command scores the same conversations again, without a model. The tool is run by hand,
before a release of the server and when the name, the description or the schema of a tool
changes: such a change is made for a model, so its pull request shows the table of a run
before it and of one after it. `--update` writes the scores to
`tests/assistant_record.json`, with the versions of rodlift, of the client and of its
model. An AI agent does not start a run without a budget that a maintainer gave for it.

The skill for coding agents is measured with the same questions, by `--subject skill`:
there both models have a shell with rodlift installed, and one of them has the skill. Their
commands run in the sandbox of the client, which needs macOS or Linux. A change of the
skill comes with the table of a run, as a change of a description does.

`tests/test_assistant.py` holds the questions to the library, in the CI and without a
model. A new tool needs a question. A question is written as an engineer would ask it,
names no tool, and has its source: a published example where there is one.

Warnings are errors in the test suite (`filterwarnings = error`): assert the warnings
you expect with `pytest.warns`, and silence only those you have checked.

A property test draws a few dozen or a few hundred examples at a run. On your machine
they are other examples at every run. In the CI and in the build of a release they are
fixed: a run tests what the run before it tested, until the test, Hypothesis or Python
changes, so a pull request fails for what it changes and not for a case that it was the
first to draw. A case that a test draws seldom can then pass for a long time. One job is
there for it: once a week the CI draws new examples, fifty times as many for every
property test, and what fails there gets an issue. A test that sets no limit of time for
an example has the 200 ms of Hypothesis on your machine, and none in the CI, where the
runners differ in speed. `tests/conftest.py` has these settings as profiles of
Hypothesis, and `HYPOTHESIS_PROFILE` names the one of a run. Do as the weekly job does
with a new property before you open the pull request:

```bash
HYPOTHESIS_PROFILE=weekly HYPOTHESIS_EXAMPLES_FACTOR=50 uv run pytest tests/test_inflow.py
```

Pull requests are expected to cover all the lines they change (the Codecov *patch*
check).

`tests/test_work_budgets.py` guards the speed of `simulate`, the pressure traverses and
the operating-point solvers by counting work (fluid-property evaluations, iterations,
simulations) rather than timing it, so it gives the same result on every machine. If
your change legitimately needs more work, raise the budget in the same pull request and
explain why; otherwise make the change cheaper.

The seconds are measured apart, and fail nothing. `uv run python tests/benchmarks.py`
times the same entry points and prints a table; the *Benchmarks* workflow runs it once a
week and shows each time beside that of the last run and the median of the runs kept
(the summary of the run, and its artifact `benchmarks`). To compare two versions on your
machine, run it on the first with `--output before.json` and on the second with
`--history before.json`. A claim about speed in a pull request comes with such a table.

Two tests do read a clock and can fail by it: that `parse_quantity` and
`parse_unit_designation` refuse a text with a long run of white space in a time that
grows with its length, and not with the square. Nothing counts the work of a regular
expression. So that what else the machine is doing does not decide them,
`tests/refusal_time.py` measures the two lengths in turn and keeps the fastest refusal of
each, the limit is eight times away from both answers, and a measurement above it is made
again, twice. A new test of this kind uses that module.

`tests/flow/pattern_jumps.json` holds the jumps of the pressure-gradient correlations:
the place and the size of every step of a method along lines of constant velocity, at
its flow-pattern boundaries and inside a pattern (`tests/flow/test_pattern_jumps.py`
says how they are found). A change that moves a jump, or changes its size, fails that
test. If your change does so on purpose, or adds a correlation, write the file again
with `UPDATE_JUMP_SNAPSHOT=1 uv run pytest tests/flow/test_pattern_jumps.py`, read the
difference, and say in the pull request which jumps changed and why. Do not edit the
file by hand.

## Code style

- `ruff format` formats the code and `ruff check` lints it; both run in CI. Lines are
  at most 100 characters.
- Prefer small, pure functions, and frozen dataclasses for inputs and results.
- Name things after the physics and the paper (`liquid_holdup`, `bubble_point`), not
  after implementation details.
- Spell argument names out (`tolerance`, not `tol`) and put the qualifier first
  (`wellhead_pressure`, `bottom_pressure`); textbook symbols (`rs`, `bo`, `vsg`,
  `gas_sg`, …) are the exception. The full list is under *Names of arguments and
  results* on the [Units page](docs/units.md).
- Optional and numeric arguments after the first one or two are keyword-only (`*`),
  so they cannot be passed in the wrong order.
- Invalid inputs raise `InvalidInputError` (from `rodlift.exceptions`); warnings derive
  from `RodliftWarning`.
- A message writes what the caller gave with `rodlift._echo.short`, and not with `!r`: it
  stays short for a long text or array, and Python itself refuses to write a whole
  number of over 4300 digits. A number that was checked is a float, and may use `!r`.
- Frozen dataclasses that hold NumPy arrays use `eq=False` (`==` on arrays is
  ambiguous).
- Comments explain *why* (a deviation from the paper, a numerical choice), not *what*.

### Lists in the documentation

The site is rendered by Python-Markdown, which is stricter about lists than GitHub is,
and the changelog is a page of the site. A nested list is indented by four spaces. It
follows the text of its item with no blank line, and the next item follows it with none:

```markdown
- **An item.** Its text
  goes on:
    - a nested item,
      which goes on;
    - another.
- **The next item.**
```

A paragraph or a second list of the same item, after the first list, is indented by four
spaces as well, with a blank line before and after each of them, the next item included:

```markdown
- **An item.** Its text:
    - a nested item;
    - another.

    A paragraph of the same item.

- **The next item.**
```

Do not let a wrapped line begin with a list marker, such as `1. ` after a sentence that
ends in "from 0 to", nor with `#`, as the number of an issue does: the rest of the
paragraph is then a heading. Begin every item on a line of its own. Other forms are
rendered too, as something else: the nested items one level up, or the following items
inside the nested list. `mkdocs build --strict` fails when the lists of a page do not
come out as they are written, or a wrapped line is a heading (`mkdocs_hooks.py`).

### Formulas in the documentation

The theory pages (`docs/theory/`) state the equations of the library. A formula is
written in LaTeX between dollar signs, `$R_s$` inside a sentence and `$$ ... $$` for one
on a line of its own, and KaTeX renders it in the browser (`docs/javascripts/katex.js`).

- A theory page says what the code computes. Take an equation from the code and its
  docstring, with the equation number that the docstring gives; if you take one from a
  publication, read it there. The rule on [sources](#what-belongs-in-rodlift) holds for a
  page as for a function.
- An equation that is dimensionally consistent is written without units. An empirical
  one names the units of its source, as the code keeps them.
- Where an equation can be checked against a result in a few lines, the page does so in
  a Python block, which the tests run (`tests/test_docs_examples.py`).
- KaTeX does not know all of LaTeX, and a formula that it cannot read is shown as its
  source, in red. Look at a new formula in the built page (`uv run mkdocs serve`).
- A formula of several lines is broken after a `+` or a `-`, not before it: a line that
  begins with one of them and a space is a list item to Markdown, and the build refuses
  the page ([Lists in the documentation](#lists-in-the-documentation)).

### Numbers in the documentation

A number that an example of a guide gives goes out of date when a method changes, and a
reader is the first to see it. `tests/test_docs_examples.py` compares it with the run
where the page says what gives it, and the top of that file has the rules:

- In a comment of an example, `(about 37.5)` is the value of the expression before it, to
  half a unit in its last digit. `"ok"` or `True` is the value itself.
- In the text, a comment of the page names the number as the text has it, with the
  expression that gives it. The comment comes after the example:

    ```html
    <!-- numbers:
    43 % = free_gas_fraction(fluid, pressure=last.intake_pressure, temperature=330.0)
    21.4 m³/d = shown("rate")
    -->
    ```

    `shown("rate")` is the number after that word in a session at a terminal or in an
    answer that the page shows.

- A translation has the numbers of its page, paragraph by paragraph and in the same order,
  in the notation of its language: 1,200.5 of the English page is 1.200,5 in Portuguese.
  Code, formulas and the numbers of equations stay as they are. The two pages are
  compared, and so a translation has no comment of this kind.

### Figures in the documentation

A figure of a guide is drawn when the documentation is built, from the variables of the
examples of its page (`mkdocs_figures.py`). No image of a result is committed: a figure
that is a file goes out of date without anyone noticing, and one that is drawn from the
example cannot show another well than the text beside it. A figure is a plot of
`rodlift.plot`, the one that a reader gets from the same call: the hook gives it the
colours of the site, writes the name of every line at the line, and passes the texts of
the Portuguese pages (`tests/test_docs_figures.py` holds that the lines are the same).

- A line `<!-- figure: name -->` in a page stands for the figure `name`. The Python
  blocks above it are run as the tests run them, and the function `name` of
  `mkdocs_figures.py` draws from their variables. The translation of the page has the
  same lines in the same order.
- A new figure is a function there, its entry in `FIGURES`, and its words in `WORDS`.
  The English pages show a plot with the texts of the package, so English has the words
  that the figure adds to its plot, and Portuguese has those and a text for every text
  of the plot. Both have the text that replaces the image for a reader who does not see
  it (`alt_name`).
- Every figure is drawn for the light and the dark colour scheme. The colours of the lines
  are a fixed list in a fixed order, checked for readers with a colour vision deficiency:
  take the next one of the list and do not choose another. A figure has one pair of axes,
  a legend, and the name of every line written at the line, in the colour of the text.
- Look at a figure in both schemes and both languages before you propose it
  (`uv run mkdocs serve`): the tests hold what a figure shows, and they do not see two
  labels that overlap.

### What a search engine and a link show

The result of a search and the card of a link show a description of the page: its first
sentence, and those after it up to 160 characters. Where the first sentences do not say
what the page is for, the front matter of the page has a `description`, and its
translation has one of its own. The build warns of a guide page whose description has
fewer than 60 characters or more than 300. The picture of the card is the figure of the
home page.

`mike` publishes each version of the documentation in a folder of its own. Every page of
every version names the page of the same path under `latest` as its canonical address, and
itself where `latest` has no such page. `.github/pages/canonical.py` writes that address
into the pages before each push of the branch `gh-pages`, and the sitemap at the root of
the site. `tests/test_docs_site.py` builds a small site as a version and follows every
address of its sitemap.

### Result classes

A result is a frozen dataclass with keyword-only fields that inherits from
`rodlift._results.Result`, which gives it `to_dict()`. One that holds arrays is made with
`repr=False`, for the short text of `Result`, and calls `read_only(self)` in its
`__post_init__`, so that its arrays cannot be written to. A result of a calculation that
can end without succeeding has a `status`, with `ok` and `raise_for_status()`
(`rodlift._status`). A result carries what a function that takes it would otherwise ask
for again, as `RodPumpResult` carries its motion and its rod string.

### Input classes

An input is a frozen dataclass with slots that inherits from `rodlift._data.Input`, which
gives it `to_dict()` and `from_dict()`: the object is written as plain data and read from
them ([A well as data](docs/case.md)). The data are the arguments of the constructor, so
a new field is in the format when it is in the class. Three declarations go with it:

- A field that holds numbers declares its kind of quantity, as in
  `field(metadata=of_kind("length"))` (`rodlift._kinds`): one of the kinds of
  `units.UNITS_BY_KIND`, whose units the field then takes in data, or `None` for a number
  that has no unit. A quantity that no kind covers gets its kind in `rodlift.units`, with
  the source of every factor.
- The docstring gives the unit after the description of the field, as in `Section
  length, m.` Its first sentences are the description of the field in the schema.
- A new class is listed in `rodlift._data._formats`, and a class method that builds an
  object, such as `Pipe.vertical_well`, in `_METHOD_KINDS` with the kinds of its
  arguments.

The constructor checks the values, as it does for Python code, and names the field that
it refuses (`number_field` does), so that the reader can say where in the data it is.
`tests/test_kinds.py` holds every public class to these rules.
`tests/input_strategies.py` has a Hypothesis strategy for each input class, from which
`tests/test_case_data.py` draws the objects that it writes and reads again.

`tests/test_case_schema.py` compares the schema of the format, `rodlift.case.schema()`,
with `tests/case_schema.json`. Update the snapshot with
`UPDATE_CASE_SCHEMA=1 uv run pytest tests/test_case_schema.py` and read the difference.
A JSON Schema writes its patterns for the regular expressions of JavaScript, so one of
the tests runs them in Node.js; it skips itself where Node.js is not installed.
One more field with a default, unit, class or class method leaves every case that exists
valid. A field that becomes required, a name that changes or goes away and a unit that
is removed do not: they are a breaking change of the public API
([Changing the public API](#changing-the-public-api)) and of the format, whose version
is `FORMAT_VERSION` in `rodlift.case`.

### Warnings

A function that has something to say about its result calls
`rodlift._report.report(message, category)`. It does not call `warnings.warn`, count a
`stacklevel` or change the warning filters: a test fails on any of them. The test names
one exception, the command-line program (`rodlift._cli`), which is a process of its own
and no function of the library: while a command runs it records every warning of Python,
to write those that the library did not report among the warnings of the result.

- `report` issues the warning at the first line outside rodlift, found by walking the
  stack. A helper or a wrapper more between your function and the user changes nothing.
- A function that runs other functions of rodlift many times wraps them in
  `with collect() as said:`. What they report then goes to the list `said` and is not a
  warning; the function passes on what concerns its own result, once, with `repeat`.
  `pressure_traverse` does this for the hundreds of states of a march, and
  `rod_pump_operating_point` for the simulations of its search, whose reports it also
  keeps in the `diagnostics` of the result.
- The list belongs to the context of the call (`contextvars`), so threads and tasks do
  not see each other's warnings. A filter of `warnings` is process-wide, which is why
  the package does not touch them.
- `collect()` is the manager of a `with` statement, in the function whose calls it
  collects, and the block has no `yield`. A call can be interrupted between two steps of
  the block (Ctrl-C raises between any two bytecodes), so a collector counts only while
  the function that entered it is running: what an interrupted block left behind is not
  used. Entered by a helper that returns before the block ends, such as
  `contextlib.ExitStack`, it would collect nothing. A test holds the package to this.
- Write one fixed text for a condition that many states of a calculation share, so that a
  traverse says it once. Where the value at the state is worth saying, as how far a flow
  is from a chart, use `report_reading(template, category, value)`: the reports of many
  states become one, with the range of the values. Say on which side of the chart the
  value is, so that a range is not of both sides.

A test of a warning checks its place too: `assert [w.filename for w in record] == [__file__]`.

### Changing the public API

A name is public when it is listed in the `__all__` of a module whose name has no leading
underscore, and every public name is shown in the API reference (`docs/api`). Everything
else is private, with or without a leading underscore, and may change in any release. A
helper that a public module needs for itself gets a leading underscore; a new public
module gets `__all__` and a page of `docs/api`.

`tests/test_public_api.py` holds this rule, and compares every public name with
`tests/public_api.json`: its arguments with their kinds, types and defaults, the type it
returns, and the fields of a class. No change to the API goes unnoticed. To rename or remove
something, keep the old form working with a `DeprecationWarning` for at least one
release, test it in `tests/test_deprecations.py`, list it under *Deprecated* in the
changelog, and update the snapshot with
`UPDATE_API_SNAPSHOT=1 uv run pytest tests/test_public_api.py`.

The command-line program is public too: its commands, their arguments, the keys and the
forms of the JSON that they write, and the exit statuses. `tests/test_cli.py` compares
them with `tests/cli.json`, and a deliberate change writes the snapshot again with
`UPDATE_CLI_SNAPSHOT=1 uv run pytest tests/test_cli.py`. The words of `--help` and of a
table are not held: they are for a person, and `argparse` writes the help in another way
in another version of Python. A new command gets one example in its `--help`, which the
tests run, and the reference page of the documentation lists it by itself. A key of a
result that is given another name is written under both names, with one number, until
the next major version: an entry of `FORMER_KEYS` in `rodlift._calculations`, which the
table of the command leaves out and the schema of the tool describes as deprecated. No
warning reaches a program that reads the JSON, so the changelog says it, under
*Deprecated*.

The tools of the server for AI assistants are public as well: their names, their
arguments, the keys of an answer and the statuses. What a model reads of them may change
in any release, and is held all the same, because a model takes a description as an
instruction: `tests/test_tools.py` compares the titles, the descriptions, the schemas of
the arguments and of the answer, and the instructions of the server with
`tests/mcp.json`, so that one changed word is seen in the review. A deliberate change
writes the snapshot again with `UPDATE_MCP_SNAPSHOT=1 uv run pytest tests/test_tools.py`.
A new tool is an entry of `TOOLS` in `rodlift._tools`, which calls a function of
`rodlift._calculations`: the server and the reference page of the documentation list it
by themselves. Every quantity of its arguments carries its unit, its answer is what that
function gives, which the command of the same calculation writes too, and it gets the
tests that each tool has: the direct call to the last digit, a case that does not
succeed, the refusals with their messages, and valid arguments in `VALID` of
`tests/test_tools.py`, from which the tests that compare the schema with the tool start.
The arguments that several test files use, such as the well of *Getting started* as a
model writes it, are in `tests/tool_arguments.py`. Where the work or the memory of a
calculation grows with a number that a call gives, the tool bounds what a call asks for
and refuses a call beyond it, in words that say what to change, and a test counts the
work that the bound leaves: the sections of a pipe, the cycles of a simulation, the points
of a card (`MOST_SECTIONS`, `MOST_CYCLES` and `MOST_CARD_POINTS` of `rodlift._tools`).
Where the library refuses the same input by itself, the tool calls the check of the
library and gives its refusal the place in the arguments (`_in_place`).

The skill for coding agents (`skills/rodlift`) names functions, commands and options.
`tests/test_skill.py` looks each of them up in the two snapshots, and
`tests/test_docs_examples.py` runs the examples of the skill, so a change that renames
one changes the skill as well. `SKILL.md` is read whole whenever a task calls for it:
keep it to a page, and put what serves one question alone in the files beside it.

The warning comes from a helper of `rodlift._deprecate`, never from a `warnings.warn` of
your own (a test fails on one). Each helper takes the release that deprecates the old form
(`since`) and the release that removes it (`removal`), writes the same text for all of
them, and points the warning at the user's line:

| The change | The helper |
|---|---|
| a keyword argument is renamed | `renamed_arguments` |
| arguments become keyword-only | `keyword_only_after` |
| fields of a dataclass become keyword-only | `keyword_only_fields` |
| a field of a dataclass is renamed | `renamed_field` |
| an attribute or a property is renamed | `renamed_attribute` |
| a method is renamed | `renamed_method` |
| a function or a class goes away | `deprecated` |
| a function, a class or a constant is renamed, moved or removed | `deprecated_names` |
| a value of an argument is renamed | `warn_deprecated` |

What 0.6.0 or a later 1.x release deprecates is removed in 2.0
(`since="1.2.0", removal="2.0"`); the forms deprecated before 0.6.0 were removed in 1.0.

## Continuous integration

Every pull request runs:

| Job | What it checks |
|---|---|
| `lint` | `ruff format --check`, `ruff check` and `mypy`, with the dependency groups `lint` and `test` alone |
| `test` | The test suite on Linux and Windows with Python 3.11–3.15, one job each, with every development tool installed. The job of Linux with Python 3.12 measures the coverage |
| `test-macos` | The test suite on macOS with Python 3.11–3.15, one after another in a single job, with the dependency group `test` alone |
| `lowest-deps` | The tests with the oldest supported dependency versions, with the dependency group `test` alone |
| `crosscheck` | The comparisons with other open-source packages (`tests/crosscheck`), with the versions of the lock file |
| `docs` | `mkdocs build --strict`, with the lists of each page compared with their source, with the dependency group `docs` alone |
| `build` | Building the sdists and the wheels of rodlift and of `rodlift-mcp`, the tests of the sdist of rodlift against the installed wheels, and the bundle of the server (`bundle/`), which the tool of the format checks as it packs it |
| `install` | The wheels and the bundle of `build` on Linux, Windows and macOS, each in an environment that has nothing else (`tests/installed.py`): the library alone, the server by `rodlift-mcp` and by `rodlift mcp`, and the bundle as its manifest says that an assistant starts it |
| `pre-commit` | The hooks of `.pre-commit-config.yaml`, on every file |
| `workflows` | The workflows themselves: zizmor, actionlint and, for the scripts of their steps, shellcheck |
| `codecov/patch` | Coverage of the changed lines |
| `all-green` | Passes only when all the jobs above passed; required to merge |

Some tests read the documentation with its own tools: tests of
`tests/test_docs_citations.py`, `tests/test_docs_figures.py` and
`tests/test_docs_lists.py`, and the comparison of the figure in `tests/test_paper.py`.
They skip themselves where griffe, Markdown, Matplotlib, MkDocs or Pillow is not
installed. The `test` jobs are where they run: those install every development tool, as
`uv sync` does on your machine, and fail where one of these packages is missing.
`test-macos` and `lowest-deps` install the dependency group `test` alone, and skip them.
The tests of the server for AI assistants (`tests/test_mcp.py`, and
`tests/test_mcp_http.py` for HTTP) skip themselves where the
SDK of the Model Context Protocol is not installed, as for someone who runs the tests of
a source distribution without the extra `mcp`. In CI they run in every job that runs the
tests: the group `test` names `rodlift-mcp`, the distribution of the server in the
workspace, which brings the SDK in the words of its own requirement
(`tests/test_release_metadata.py` holds both), and `lowest-deps` runs them with the
oldest SDK that it allows.
Matplotlib is a requirement of the tests, as Hypothesis is: the group `test` names it in
the words of the extra `plot` (`tests/test_release_metadata.py`), so every job that runs
the tests runs those of the plots, and `lowest-deps` runs them with the oldest Matplotlib
that the extra allows. That one calls pyparsing by names that pyparsing has deprecated
since, and the configuration of pytest ignores that warning where it comes from a module
of Matplotlib. Where Matplotlib is not installed, `tests/test_plot.py` skips itself, and
the tests that import every public module fail at `rodlift.plot` with its message, which
says how to install it.
A `uv run` installs the default groups before it runs, so a step of a workflow that
runs with less names its groups (`--no-default-groups --group test`), or keeps what its
job has installed (`--no-sync`); `tests/test_ci_configuration.py` holds this for every
`uv run` of every workflow. `lint` and `docs` keep what they install, so each shows that
its groups are enough for its checks; the *Docs* workflow publishes the site with the
group `docs` alone. The *Release* workflow and the second and third jobs of *Weekly*
install every development tool, as the `test` jobs do.

The *Mutation* workflow is not part of a pull request. It runs once a week, and in a pull
request that changes `tests/mutation.py`, its plugin, its record or the workflow. Its job
`first run` runs every test once, to see what runs each line. Its `constants` jobs read
what that job found, share out the constants of the fluid properties and of the flow
correlations, and change them. There are as many of these jobs as the tests of the
constants need, with about two hours of tests for each: the time of a test is that of the
first run, and the record says whether a change will take all the tests of its constant or
only the first few. A constant that the record does not know yet counts as one that takes
them all. Its `record` job fails when a constant is held less well than
`tests/mutation_record.json` says (see [Tests](#tests)), or has no verdict. The summary of
that job has the table by module, and its artifact the verdict on every constant. Those
runs trust the record for what no test notices.

A run on request (*Run workflow* on the page of the workflow) tries every change: those of
one file when you name it, as in `pvt/oil.py`, and otherwise all of them. The record is
written from its artifact when the tests have come to hold more:
`python tests/mutation.py --from mutation.json --update`.

The workflows *Cross-checks (GPL)* and *Cross-check (ResX)* are apart from these: they
run every week, on demand, and on a pull request that changes their files (for ResX,
also `src/rodlift/rodpump/`), and they are not required to merge.

So is the workflow *Inspector*. The tests call the server for AI assistants with the
client of the SDK that the server is written with. In this workflow another client, the
[Inspector](https://modelcontextprotocol.io/docs/2026-07-28/tools/inspector/cli) of the
Model Context Protocol, starts `rodlift-mcp`, lists its tools and checks their schemas
for what clients refuse, and does the same over HTTP. It is a program of Node.js, which the workflow installs for the
run at the version that it names. It runs on demand, and on a pull request that changes
what the server lists (`tests/mcp.json`), the server, its requirement or the workflow.

GitHub's macOS runners are scarce, so all macOS versions share one runner. If a job fails with *"The job was
not acquired by Runner"*, or is cancelled before any step runs, it is a capacity
problem, not your change. Such jobs are re-run automatically, up to twice (the *Retry
runner failures* workflow); jobs whose own steps failed are never re-run.

A job that runs the whole suite runs it in as many processes as its runner has
processors: `pytest -n logical --dist loadfile`, with pytest-xdist, which the dependency
group `test` names. The tests of a file stay in one process and in their order, so a
fixture of a module is made once, as in one process. Which files share a process changes
from run to run. A test that depends on what a test of another file left behind can then
fail in one run and pass in the next with nothing changed: look for that first when it
happens. One job of the weekly workflow runs the suite in one process, in the order of
collection, where such a test fails every week or never.
`tests/test_ci_configuration.py` holds the options of every job.

The coverage is measured in one job, that of Linux with Python 3.12: it fails below 97 %
of the lines and branches of the package, and sends what it measured to Codecov, which
answers with the `codecov/patch` check. The other jobs run the same tests without the
measurement.

In every workflow, a job that runs the whole suite has a time limit of 45 minutes, and of
90 where it runs the suite on Windows (`test`), more than once (`test-macos`) or in one
process (`one-process`, of the weekly workflow); the weekly run with fifty times the
examples has 240, and the jobs of *Mutation* that run tests have 150.
`tests/test_ci_configuration.py` holds it. The limit is there to stop a job that hangs,
and it has room for a slow runner, on which the same job has taken almost twice as long
as on a fast one. A job that reaches its limit is cancelled, and the *Retry
runner failures* workflow leaves it alone, and the run with it, as it does a job whose
own steps failed: read the log of the job before you run it again.

Three more workflows do not decide a merge:

- **Scorecard** computes the [OpenSSF Scorecard](https://scorecard.dev/) of the
  repository, on `main` and once a week.
- **Weekly** runs the tests in three ways that a pull request does not: with the newest
  NumPy, pre-releases included; with new examples, fifty times as many for every property
  test, where the other runs of the CI have fixed examples (see [Tests](#tests)); and in
  one process, where the other runs share the tests out among several. What it finds
  gets an issue.
- **Paper** builds the PDF of the paper with the journal's own action, on a pull request
  that changes `paper/` and on `main`. The PDF is the artifact of the run. A citation
  without its entry does not stop the build: `tests/test_paper.py` checks the citations,
  the front matter and the sections. It also holds the paper to the library: what the
  paper says of the rod pump is computed again, and its figure is drawn again and
  compared with the file, where Matplotlib is installed. The journal builds the paper
  from the files of the repository, so the figure is a file:
  `uv run python paper/figure.py` draws it from the code of the *Validation* page, when
  a change of the library or of Matplotlib has changed it.

CodeQL scans the Python code and the workflows on every pull request and once a week.
It has no workflow file: it is the default setup of code scanning, in the settings of
the repository.

Every workflow installs the uv that its pinned `setup-uv` action knows
(`version: "latest-known"`), so uv moves with the monthly update of the actions and not
on the day of a release. The hooks of pre-commit run the ruff of `uv.lock`: when ruff
moves there, set the `rev` of `ruff-pre-commit` in `.pre-commit-config.yaml` to the same
version. `tests/test_ci_configuration.py` fails while these disagree, and while a job of
`ci.yml` is missing from the `needs` of `all-green`.

## Review and merge

A maintainer reviews every pull request for correctness against the source, tests,
documentation and style. Expect questions about the source and the tolerances: they
are the heart of the review.

- **Who merges.** Only a maintainer merges, and nothing reaches `main` in another way:
  the branch is protected, and it takes a pull request with the `all-green` check
  passed. This holds for the maintainer's own changes.
- **How.** With a merge commit. The branch is not rebased or force-pushed once it is
  under review: new commits are added, so that a reviewer sees what changed since the
  last look. When `main` has moved, merge it into the branch.
- **When.** rodlift has one maintainer, who reviews in the time available
  ([SUPPORT.md](SUPPORT.md)). A pull request that is small, closes an agreed issue and
  says how it was verified is reviewed first.
- **Disagreement** is settled as [GOVERNANCE.md](GOVERNANCE.md) says: by the source and
  the tests, and by the maintainer where no agreement is reached.

## Releases

Releases are made by the maintainers, with a pull request and then a GitHub release.

The pull request:

1. sets the version in `pyproject.toml`, in its extra `mcp`, and in
   `packages/rodlift-mcp/pyproject.toml` with the rodlift that it requires, and runs
   `uv lock` so that `uv.lock` carries it too;
2. sets `version` and `date-released` in `CITATION.cff`;
3. in `CHANGELOG.md`, turns *Unreleased* into `## [X.Y.Z] - YYYY-MM-DD` under a new,
   empty *Unreleased* heading, and at the end of the file adds the link `[X.Y.Z]` and
   points `[Unreleased]` at `vX.Y.Z...HEAD`; and on the page *Upgrading*, in both
   languages, takes out the sentence that the release is not made yet;
4. sets the version in the JSON that the guides of the command-line program and of the
   server for AI assistants show (`docs/cli.md`, `docs/mcp.md` and their translations),
   which begins with the version of rodlift that wrote it;
5. sets the version in the bundle of the server: `version` in `bundle/manifest.json`,
   and the `rodlift-mcp` that `bundle/pyproject.toml` requires;
6. sets the version in `server.json`, the entry of the server in the official registry of
   MCP servers: that of the entry, and that of its package;
7. sets the version in `skills/rodlift/SKILL.md`, in its `metadata`.

Two tests (`tests/test_release_metadata.py` and `tests/test_docs_upgrading.py`) fail while
these files disagree.

The workflows that the schedule starts (*Weekly*, *Mutation*, *Benchmarks*, *Scorecard*
and the cross-checks) are no part of a pull request, and a run of theirs that fails stops
nothing. So before that pull request is merged, a maintainer reads their runs since the
release before:

```bash
gh run list --event schedule --limit 40
```

A run that failed has an issue with what it found, or gets one, before the release is
published.

Before the release is published, a maintainer tries the server by hand in Claude
Desktop, on macOS or on Windows, from the branch of that pull request:

```bash
uv build --all-packages
npx --yes @anthropic-ai/mcpb@2.1.2 pack bundle bundle-dist/rodlift-X.Y.Z.mcpb
uv run python -I tests/installed.py local-bundle bundle-dist/rodlift-X.Y.Z.mcpb \
  dist/rodlift-X.Y.Z-py3-none-any.whl dist/rodlift_mcp-X.Y.Z-py3-none-any.whl
```

The last command writes `bundle-dist/rodlift-X.Y.Z-local.mcpb`: the bundle of the
release, which installs rodlift and `rodlift-mcp` from the two wheels of this machine,
where the bundle of the release installs them from PyPI, which has the version only once
it is published. Claude Desktop installs it as it installs the bundle of a release. Its
settings then list the tools of the server, and a question that needs one, such as the
bubble point of a fluid, is answered by it. The same is done with the configuration
file of Claude Desktop and the command of Claude Code that the guide of the server gives
(`docs/mcp.md`), with the command installed from the two wheels:

```bash
uv tool install dist/rodlift_mcp-X.Y.Z-py3-none-any.whl \
  --with dist/rodlift-X.Y.Z-py3-none-any.whl
```

The bundle is removed first, and not only turned off: Claude Desktop 19.28495.1 took
the server `rodlift` of its configuration file for the bundle of the same name, and
could not start it. The guide and its translation then say the date on which each was
tried, with the versions of the assistants; `uv tool uninstall rodlift-mcp` removes the
command.

Publishing a GitHub release tagged `vX.Y.Z` on `main` then builds the two
distributions, checks the tag against those files, tests the built wheels and, after a
maintainer's approval, publishes both to PyPI with trusted publishing: each of the two
projects on PyPI names the workflow *Release* as its publisher. The bundle of the server
is then added to the files of the release, where GitHub shows its SHA-256, and so is the
skill for coding agents, as a zip of `skills/rodlift`. The entry of
the server in the official registry (`server.json`) follows, with the bundle and its
SHA-256: clients read the registry to find servers, and a version cannot be changed there
once it is published. The same
release publishes the versioned
documentation and is archived by Zenodo under the project's DOI. The alias `latest` of
the documentation moves to the release when it is the newest version, and stays where it
is for a patch of an older one.

A release is made once: its tag does not move, PyPI takes a file once, and the registry
a version once. So a job of that workflow that fails after a part of its files went up
is run again, with *Re-run failed jobs*. The second attempt of the upload to PyPI leaves
the files that PyPI has. The bundle and the skill are added to the release where they
are missing, and a file that is there is never replaced: at an empty file that an upload
left when it did not end, the job stops and says so, and a maintainer deletes that file
before the job is run again. The entry of the registry takes the SHA-256 of the bundle
from the file of the release.

The package of conda-forge follows from a repository of its own,
[conda-forge/rodlift-feedstock](https://github.com/conda-forge/rodlift-feedstock). A bot
of conda-forge opens a pull request there when PyPI has a new version, which can take
several hours, with the version and the hash of its source
([Updating packages](https://conda-forge.org/docs/maintainer/updating_pkgs/)). The rest
of the recipe is left to its maintainer, who compares `recipe/recipe.yaml` with
`pyproject.toml` before merging:

- the lowest Python, the requirement of NumPy and that of hatchling;
- the programs of `[project.scripts]`. The package is built once for every system
  (`noarch: python`), and such a recipe lists its programs under
  `build.python.entry_points`, from which the
  [command is made](https://rattler-build.prefix.dev/latest/reference/recipe_file/)
  when the package is installed. The tests of the recipe run each of them once.

## License

rodlift is distributed under the [Apache License 2.0](LICENSE). By submitting a
contribution you agree that it is licensed under the same terms (section 5 of the
license) and confirm that you have the right to contribute it.

## AI assistance

rodlift is developed with AI assistance, and contributions written with AI tools are
welcome on the same terms as any other: you are responsible for what you submit. Check
every equation and constant against its publication yourself, make sure you have the
right to contribute the code, and say in the pull request which tools you used.

The rules for an agent are in [AGENTS.md](AGENTS.md), a file that many tools read by
themselves; `CLAUDE.md` gives it to Claude Code. It is a summary of this guide, and a
test (`tests/test_agent_instructions.py`) fails when its commands or its links stop
matching the guide. The same file of tests holds the template of a pull request and the
forms of an issue.

Some actions are a maintainer's alone, whoever or whatever does the work: merging or
approving a pull request, pushing to `main`, pushing a tag, publishing or changing a
release, approving a deployment, changing the settings of the repository, and handling
credentials. An agent prepares them and stops. For Claude Code, the repository carries
shared settings (`.claude/settings.json`) that refuse the plain forms of those commands,
and a hook (`.claude/hooks/maintainer_only.py`, tested in `tests/test_agent_guard.py`)
that reads every shell command before it runs: it finds those commands where one command
holds another, and it refuses a push or a command of `gh` that leaves to the shell what it
does. It reads the usual ways of writing a command, not every one that a shell accepts. The
hook runs on `python3`; where no program has that name, Claude Code refuses every shell
command in the repository instead of running one unchecked. The settings grant nothing,
so accepting them gives an agent no right that it did not have. They catch slips and are
not what protects the project: that is the ruleset of `main` and the approval of each
release on GitHub, which hold for every contributor and every tool. Keep your own
settings in `.claude/settings.local.json` and your own notes in `CLAUDE.local.md`, which
git ignores.

## Getting help

Ask questions in [Discussions](https://github.com/andrefellipe/rodlift/discussions),
including when anything in this guide is unclear; improving it is a welcome contribution
too. Report bugs in [Issues](https://github.com/andrefellipe/rodlift/issues).
[SUPPORT.md](SUPPORT.md) says what to expect, and [GOVERNANCE.md](GOVERNANCE.md) how
decisions are made.
