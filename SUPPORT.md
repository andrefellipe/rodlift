# Getting support

rodlift is maintained by one person, in the time that is left for it. Help is given on a
best-effort basis: there is no guaranteed time for an answer and no paid support.

## Where to ask

| You have | Go to |
|---|---|
| A question on how to use rodlift, or on what a method does | [Discussions](https://github.com/andrefellipe/rodlift/discussions) |
| A result that looks wrong, an error that should not happen, a mistake in the documentation | [Issues](https://github.com/andrefellipe/rodlift/issues), with the bug form |
| A method that you would like to see | [Issues](https://github.com/andrefellipe/rodlift/issues), with the feature form, and the publication that defines it |
| A security problem | A private report, as [SECURITY.md](SECURITY.md) says. Not a public issue |
| Behaviour that breaks the code of conduct | The e-mail address in the [code of conduct](CODE_OF_CONDUCT.md). Not a public issue |

Before you ask, look at [Scope and limitations](https://rodlift.andrefellipelabs.com/latest/scope/)
and at [Verification status](https://rodlift.andrefellipelabs.com/latest/verification/): many
questions on a number are answered by what a model leaves out or by the range of a
correlation.

## What helps us to help you

- The version of rodlift, of Python and of NumPy
  (`python -c "import rodlift, numpy, sys; print(rodlift.__version__, numpy.__version__, sys.version)"`).
- A few lines that run and show the problem, with the numbers in them, and what you
  expected instead. If you expected another number, say where it comes from: a
  publication with its page, a measurement, another program.
- No data that you may not publish. Issues and discussions are public; a well can be
  described with rounded or invented numbers that show the same problem.

## What to expect

- A report with an example that runs is looked at first.
- A defect in a result is fixed in the next release, and the change is listed under
  *Fixed* in the [changelog](CHANGELOG.md). Fixes are made on the latest release only
  ([supported versions](https://rodlift.andrefellipelabs.com/latest/scope/#supported-versions)).
- A request for a method is weighed against the
  [roadmap](https://github.com/andrefellipe/rodlift/issues/119) and against
  [what belongs in rodlift](CONTRIBUTING.md#what-belongs-in-rodlift). A method with a
  published source and a worked example to test it against is the easiest to accept,
  and a pull request is welcome.
- rodlift is distributed without warranty. An engineering decision made with its results
  is the responsibility of the engineer who makes it
  ([use of results](https://rodlift.andrefellipelabs.com/latest/scope/#use-of-results)).
