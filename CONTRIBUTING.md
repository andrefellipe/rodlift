# Contributing to rodlift

Thanks for your interest! Bug reports, discussions and pull requests are welcome.
Please follow the [code of conduct](CODE_OF_CONDUCT.md), and report security issues
privately as described in [SECURITY.md](SECURITY.md).

## Development setup

rodlift uses [uv](https://docs.astral.sh/uv/):

```bash
git clone https://github.com/andrefellipe/rodlift
cd rodlift
uv sync              # creates .venv with all development tools
uv run pytest        # tests + doctests
uv run ruff check src tests && uv run ruff format src tests
uv run mypy          # strict type checking
uv run mkdocs serve  # documentation preview
```

## Guidelines

- **Cite the source.** Every correlation must reference its original publication in the
  module docstring and in the function docstring. Implement the published equations; if
  you deviate (e.g. to fix a typo in a paper), explain why in a comment.
- **SI at the boundary.** Public functions take and return SI units (see
  `rodlift.units`). Implement each correlation in the units of its paper inside the
  function and convert at the edges.
- **Vectorise.** Accept scalars or arrays (`ArrayLike`), use NumPy operations and
  `np.where` for branches, and return `float` for scalar input.
- **Test.** Add property-based tests (Hypothesis) for invariants such as monotonicity
  and inverse relationships, and comparisons against published tables or reference data
  where available. Reference datasets live in `tests/reference/` with per-dataset
  tolerances in `tests/reference/tolerances.toml`.
- **Type everything.** The code base passes `mypy --strict`.

## Commit messages

Use [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`,
`docs:`, `test:`, `refactor:`, `chore:`).
