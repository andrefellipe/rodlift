<!--
Title: the change and its sources, e.g. "Plunger slippage (Patterson et al. 2007)".
The checklist is a summary of CONTRIBUTING.md, which has the reasons and the details.
-->

## What and why

<!-- What does this pull request change, and why? Name the issue: "Closes #123". -->

## Sources

<!-- Full citation of every publication implemented or used to verify the change
(authors, year, title, journal, pages, DOI), with the evidence for any correction of a
printed typo. -->

## Verification

<!-- How you checked it: published examples reproduced (with tolerances and why),
exact identities, property-based tests, comparison with another package. Say what you
ran and what it printed, and what you did not run. -->

## AI assistance

<!-- The AI tools that you used, or "None". Whatever wrote a line, you are responsible for
it: check every equation and constant against its publication. -->

## Checklist

<!-- Delete what does not apply to the change. -->

- [ ] The five checks pass on my machine, after the last edit:
      `uv run pytest`,
      `uv run ruff format --check src tests .claude/hooks`,
      `uv run ruff check src tests .claude/hooks`,
      `uv run mypy` and
      `uv run mkdocs build --strict`
- [ ] Tests: published examples with the source of every number, exact identities and
      limits, and properties with Hypothesis; a test covers every line of the change
- [ ] A method that another open-source package has is compared with it in
      `tests/crosscheck`, and I ran those tests
- [ ] A new or changed constant of a fluid property or of a flow correlation is held by a
      test (`tests/mutation.py --only <module> --check`)
- [ ] The public API is typed, documented with the unit of every parameter, and exported;
      `tests/public_api.json`, `tests/cli.json` and `tests/mcp.json` follow the change
- [ ] `docs/verification.md`, `docs/scope.md`, `docs/upgrading.md` (what code written for
      the last release can notice) and the Portuguese version of every guide page that
      changed
- [ ] `CHANGELOG.md` has a line under *Unreleased*, written for a user of the library
- [ ] The reference data are as they were, or the change that they need is explained above
      (a maintainer regenerates them)
