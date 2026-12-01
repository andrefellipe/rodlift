<!--
Title: the change and its sources, e.g. "Plunger slippage (Patterson et al. 2007)".
See CONTRIBUTING.md for the full checklist.
-->

## What and why

<!-- What does this pull request change, and why? Link the issue: "Closes #123". -->

## Sources

<!-- Full citation of every publication implemented or used to verify the change
(authors, year, title, journal, pages, DOI). Note any correction of a printed typo. -->

## Verification

<!-- How you checked it: published examples reproduced (with tolerances and why),
exact identities, property-based tests, comparison with other methods. -->

## Checklist

- [ ] Tests added or updated (published examples, identities, Hypothesis properties)
- [ ] `uv run pytest`, `ruff format --check`, `ruff check` and `mypy` pass locally
- [ ] Public API documented (numpydoc, units of every parameter) and exported
- [ ] `docs/verification.md` / `docs/scope.md` updated if a method changed
- [ ] `CHANGELOG.md` updated under *Unreleased*
- [ ] Reference data affected? If yes, explained above (maintainers regenerate them)
