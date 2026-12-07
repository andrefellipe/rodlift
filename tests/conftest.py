"""Test configuration: Hypothesis profiles, and more examples for the weekly run.

The default profile draws new random examples on every run and prints the
``@reproduce_failure`` line of a failure, so that it can be replayed. The ``release``
profile (``HYPOTHESIS_PROFILE=release``) uses fixed examples, so that the release build
cannot fail on a case that the pull-request runs never saw. The ``mutation`` profile is
that of ``tests/mutation.py``: fixed examples, so that two runs give the same verdict on a
constant, and no limit of time for an example, because many tests run at once there.

``HYPOTHESIS_EXAMPLES_FACTOR=50`` runs every property test with fifty times its
examples, whether the test sets ``max_examples`` itself or takes that of the profile. The
weekly workflow does it, to meet the cases that a pull request seldom draws.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from typing import Any

from hypothesis import settings

settings.register_profile("default", print_blob=True)
settings.register_profile("release", print_blob=True, derandomize=True)
settings.register_profile("mutation", print_blob=True, derandomize=True, deadline=None)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "default"))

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
