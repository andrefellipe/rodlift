# Cross-checks with a package under the GPL

rodlift is under the Apache License 2.0, and the comparisons of
[`tests/crosscheck`](../tests/crosscheck) use only packages under a permissive licence.
[pyResToolbox](https://github.com/mwburgoyne/pyResToolbox), the work of another author,
is under the GNU General Public License (GPL-3.0-or-later) and has some of the published
methods that rodlift has. It is compared here, apart from the rest:

- This directory is not in the distributions of rodlift: the wheel has `src/rodlift`
  alone, and the source distribution has `src/rodlift` and `tests`.
- pyResToolbox is not a dependency of rodlift, of its tests or of its development
  tools. It is not in `pyproject.toml` or in `uv.lock`.
- The workflow [`crosscheck-gpl.yml`](../.github/workflows/crosscheck-gpl.yml) installs
  it for the run alone: every week, on demand, and on a pull request that changes this
  directory. It is not one of the checks that a pull request needs.
- The comparisons call the public functions of pyResToolbox and compare numbers. None
  of its code is copied here, and none goes into rodlift: when a comparison disagrees,
  the publication settles it.

## Running them

```bash
uv sync
uv pip install -r crosscheck_gpl/requirements.txt
uv run --no-sync pytest crosscheck_gpl
```

`uv sync` takes pyResToolbox out of the environment again. Its compiled functions are
used where its wheel has them; `PYRESTOOLBOX_NO_RUST=1` selects the ones in Python, and
the workflow runs both.

## What is compared

`test_pyrestoolbox.py` says what each comparison leaves out and why, and
[*Public cross-checks*](../docs/verification.md#public-cross-checks) of the verification
page has the numbers.

## Not compared

[vkopey/PU](https://github.com/vkopey/PU) (GPL-3.0), models of sucker-rod pumping, was
read for this. It is a set of scripts for Python 2, not a package that can be installed.
Its simulation models the rod string with abstract automata, and its other formulas are
approximate peak loads: neither is a method of rodlift, so there is nothing in the same
form to compare.
