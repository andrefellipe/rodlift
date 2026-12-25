"""Test configuration: the profiles of Hypothesis, and more examples for the weekly run.

A property test runs with one of five profiles. Each is written out here: what it sets,
and the settings of Hypothesis itself for the rest. None takes a value from the settings
that Hypothesis loads by itself where it finds the variables of a CI server, which are
fixed examples and no limit of time for one.

``default``
    New random examples at every run, and 200 ms for one, as Hypothesis has them where
    there is no CI. It is the profile of a run on a contributor's machine.
``ci``
    Fixed examples: a run tests what the run before it tested, until the test, Hypothesis
    or Python changes. A run has this profile where the variable ``CI`` is set, as it is
    in every workflow of GitHub Actions, so a pull request fails for what it changes, and
    not for a case that it was the first to draw.
``release``
    The settings of ``ci``. The build of a release names it
    (``HYPOTHESIS_PROFILE=release``), on any machine: it repeats what the pull requests
    ran.
``mutation``
    The settings of ``ci``, for ``tests/mutation.py``: two runs give the same verdict on a
    constant.
``weekly``
    New random examples at every run. The weekly workflow names it, with fifty times the
    examples: it is where the CI meets the cases that a pull request does not draw.

Every profile prints the ``@reproduce_failure`` line of a failure, so that it can be
replayed. All but ``default`` have no limit of time for an example, because the machines
of the CI differ in speed and many tests run at once in ``tests/mutation.py``: the speed
of the library is held by counting work (``tests/test_work_budgets.py``).

``HYPOTHESIS_PROFILE`` names the profile of a run. Without it a run has ``ci`` where
``CI`` is set, and ``default`` elsewhere.

``HYPOTHESIS_EXAMPLES_FACTOR=50`` runs every property test with fifty times its
examples, whether the test sets ``max_examples`` itself or takes that of the profile. The
weekly workflow does it.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping
from typing import Any

from hypothesis import HealthCheck, settings

#: The settings of Hypothesis itself: the profile that it registers before it looks for a
#: CI server. Every profile starts from them, and not from the settings that are loaded.
HYPOTHESIS = settings.get_profile("default")
#: For a run that nobody watches. Its machine is of any speed, so an example has no limit
#: of time, and neither has the drawing of one (the health check ``too_slow``). It keeps
#: no examples for the run after it: what it found is in its log.
UNATTENDED: dict[str, Any] = {
    "database": None,
    "deadline": None,
    "print_blob": True,
    "suppress_health_check": [HealthCheck.too_slow],
}

settings.register_profile("default", HYPOTHESIS, print_blob=True)
settings.register_profile("ci", HYPOTHESIS, derandomize=True, **UNATTENDED)
settings.register_profile("release", settings.get_profile("ci"))
settings.register_profile("mutation", settings.get_profile("ci"))
settings.register_profile("weekly", HYPOTHESIS, derandomize=False, **UNATTENDED)


def profile_of(environment: Mapping[str, str]) -> str:
    """Name the profile of a run: the one that it names, or that of where it runs."""
    named = environment.get("HYPOTHESIS_PROFILE", "")
    if named:
        return named
    return "ci" if "CI" in environment else "default"


PROFILE = profile_of(os.environ)
settings.load_profile(PROFILE)

EXAMPLES_FACTOR = int(os.environ.get("HYPOTHESIS_EXAMPLES_FACTOR", "1"))


def multiply_examples(items: Iterable[Any], factor: int) -> int:
    """Give every property test among the items ``factor`` times its examples.

    A test that is collected several times, once for each of its parameters, is one
    function: it is multiplied once. Returns the number of property tests found.

    A property test is known by the mark that ``@given`` leaves on it, which is what
    ``hypothesis.is_hypothesis_test`` reads (the oldest Hypothesis that the project
    supports does not export that function). The settings of a test are where Hypothesis
    keeps them and where its own pytest plugin replaces them, an attribute that is not
    part of its documented interface. It is read without a default: if it goes away, the
    weekly run fails and says so.
    """
    if factor < 1:
        msg = f"HYPOTHESIS_EXAMPLES_FACTOR must be 1 or more, got {factor}"
        raise ValueError(msg)
    seen: set[int] = set()
    for item in items:
        test: Any = getattr(item, "obj", None)
        test = getattr(test, "__func__", test)  # a method of a test class
        if id(test) in seen or not getattr(test, "is_hypothesis_test", False):
            continue
        seen.add(id(test))
        own: settings = test._hypothesis_internal_use_settings
        test._hypothesis_internal_use_settings = settings(
            own, max_examples=own.max_examples * factor
        )
    return len(seen)


def pytest_collection_modifyitems(items: list[Any]) -> None:
    """More examples for every property test when the environment asks for them."""
    if EXAMPLES_FACTOR != 1:
        multiply_examples(items, EXAMPLES_FACTOR)
