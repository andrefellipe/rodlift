# Governance

rodlift is a small project with one maintainer. This page says how decisions are made,
so that a contributor knows what to expect.

## Roles

- **Users** ask questions, report problems and propose methods
  ([SUPPORT.md](SUPPORT.md)).
- **Contributors** are all who have had a pull request merged. A contribution keeps its
  author in the history of the repository and is licensed under the Apache License 2.0
  ([CONTRIBUTING.md](CONTRIBUTING.md#license)).
- **The maintainer** ([@andrefellipe](https://github.com/andrefellipe)) reviews and
  merges pull requests, makes the releases, keeps the settings of the repository and
  answers reports under the security policy and the code of conduct.

AI tools take part as tools of a contributor or of the maintainer. They prepare, and a
person decides: what only a maintainer does is listed in [AGENTS.md](AGENTS.md), and a
pull request names the tools that were used
([AI assistance](CONTRIBUTING.md#ai-assistance)).

## How decisions are made

- **In the open.** A method or a fix starts from an issue, where the approach is agreed
  before the work. The [roadmap](https://github.com/andrefellipe/rodlift/issues/119) and
  the [milestones](https://github.com/andrefellipe/rodlift/milestones) say what is
  planned for each release.
- **By the source.** A question of physics is settled by the publication that defines
  the method, by its worked examples and by tests, not by opinion or by seniority. A
  departure from a source needs evidence, and is stated in the documentation
  ([CONTRIBUTING.md](CONTRIBUTING.md#what-belongs-in-rodlift)).
- **By agreement where it can be reached.** The maintainer looks for agreement in the
  issue or the pull request. Where there is none, the maintainer decides and gives the
  reason there.
- **Through a pull request.** Nothing reaches `main` without a pull request that passes
  the checks ([Review and merge](CONTRIBUTING.md#review-and-merge)). This holds for the
  maintainer too.

A decision can be reopened with new evidence: a source, a worked example, a measurement.

## Changes of the public API and of results

The rules are in [Stability of the API](https://rodlift.andrefellipelabs.com/latest/scope/#stability-of-the-api):
deprecation before removal, semantic versioning from 1.0 on, and results that change
only to fix a defect, listed under *Fixed*.

## More maintainers

The project would be safer with more than one maintainer. A contributor who has made
several reviewed contributions and wants to share the work of review and release can be
invited by the maintainer. This page will then say how the maintainers decide together.

## Changes to this page

By a pull request, as for everything else.
