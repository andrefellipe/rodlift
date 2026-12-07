"""The factor that gives every property test more examples (the weekly run of CI)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import conftest


def test_every_property_test_gets_more_examples_once() -> None:
    drawn: list[int] = []

    @settings(max_examples=7, deadline=None, database=None)
    @given(st.integers())
    def with_its_own_number(x: int) -> None:
        drawn.append(x)

    @given(st.integers())
    def with_the_number_of_the_profile(x: int) -> None:
        del x

    def plain() -> None:
        """Not a property test: left alone."""

    class Tests:
        @settings(max_examples=4)
        @given(st.integers())
        def method(self, x: int) -> None:
            del x

    profile = settings().max_examples
    items = [
        SimpleNamespace(obj=with_its_own_number),
        SimpleNamespace(obj=with_its_own_number),  # once more, for another parameter
        SimpleNamespace(obj=with_the_number_of_the_profile),
        SimpleNamespace(obj=plain),
        SimpleNamespace(obj=Tests().method),
        SimpleNamespace(),  # an item that is not a function, such as a doctest
    ]
    assert conftest.multiply_examples(items, 5) == 3

    own = with_its_own_number._hypothesis_internal_use_settings  # type: ignore[attr-defined]
    assert own.max_examples == 35  # not 175: one function, collected twice
    assert own.deadline is None  # what the test set besides is kept
    assert own.database is None
    of_profile = with_the_number_of_the_profile._hypothesis_internal_use_settings  # type: ignore[attr-defined]
    assert of_profile.max_examples == 5 * profile
    assert Tests.method._hypothesis_internal_use_settings.max_examples == 20  # type: ignore[attr-defined]
    assert not hasattr(plain, "_hypothesis_internal_use_settings")

    # And the examples are drawn: Hypothesis reads the settings when the test runs.
    with_its_own_number()
    assert len(drawn) == 35


def test_a_factor_below_one_is_refused() -> None:
    with pytest.raises(ValueError, match="must be 1 or more, got 0"):
        conftest.multiply_examples([], 0)


def test_the_suite_runs_with_the_factor_of_the_environment() -> None:
    """One, unless the weekly run asked for more: then every test here has it already."""
    assert conftest.EXAMPLES_FACTOR >= 1
