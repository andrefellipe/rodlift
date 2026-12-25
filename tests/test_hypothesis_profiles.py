"""The profiles of Hypothesis that the property tests run with (``tests/conftest.py``).

Where Hypothesis finds the variables of a CI server it loads settings of its own: fixed
examples, and no limit of time for one. A profile that is registered with one setting
takes every other from the settings that are loaded at that moment. So the profiles of
the project were one thing on a contributor's machine and another in CI: the weekly run,
with fifty times the examples, drew the same ones every week, and no test read a profile
where it mattered. These tests read every profile in a new process, with the variables of
a CI and without them, and say what each one sets.
"""

from __future__ import annotations

import inspect
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from hypothesis import settings

import conftest

TESTS = Path(__file__).resolve().parent

# What a CI server changes in the settings of Hypothesis, as the program below tells it:
# whether the examples are fixed, the milliseconds of one, whether there is a database of
# the examples that failed, whether a failure prints the line that replays it, and the
# health checks that are left out. The number of examples is that of Hypothesis.
NEW_EXAMPLES: dict[str, Any] = {
    "derandomize": False,
    "deadline": 200.0,
    "database": True,
    "print_blob": True,
    "suppress_health_check": [],
    "max_examples": 100,
}
FIXED_EXAMPLES: dict[str, Any] = {
    "derandomize": True,
    "deadline": None,
    "database": False,
    "print_blob": True,
    "suppress_health_check": ["too_slow"],
    "max_examples": 100,
}
PROFILES = {
    "default": NEW_EXAMPLES,
    "ci": FIXED_EXAMPLES,
    "release": FIXED_EXAMPLES,
    "mutation": FIXED_EXAMPLES,
    "weekly": {**FIXED_EXAMPLES, "derandomize": False},
}

# Reads the configuration as a run of the tests does, and runs one property twice.
READ = """
import json
import sys
import warnings

from hypothesis import given, settings
from hypothesis import strategies as st

with warnings.catch_warnings():
    warnings.simplefilter("error")  # as in the tests: a profile is registered without one
    sys.path.insert(0, sys.argv[1])
    import conftest


def told(profile):
    return {
        "derandomize": profile.derandomize,
        "deadline": profile.deadline and profile.deadline.total_seconds() * 1000,
        "database": profile.database is not None,
        "print_blob": profile.print_blob,
        "suppress_health_check": sorted(check.name for check in profile.suppress_health_check),
        "max_examples": profile.max_examples,
    }


drawn = []


@given(st.integers(), st.floats(allow_nan=False))
def a_property(number, other):
    drawn.append((number, other))


a_property()
first = list(drawn)
del drawn[:]
a_property()
print(
    json.dumps(
        {
            "profile": conftest.PROFILE,
            "run": told(settings()),
            "profiles": {name: told(settings.get_profile(name)) for name in sys.argv[2:]},
            "examples": len(first),
            "the same twice": first == drawn,
        }
    )
)
"""

A_CI = {"CI": "true", "GITHUB_ACTIONS": "true"}  # what a workflow of GitHub Actions has


def read(folder: Path, variables: dict[str, str]) -> dict[str, Any]:
    """What a new process reads in ``tests/conftest.py``, with these variables alone."""
    ours = {*A_CI, "HYPOTHESIS_PROFILE", "HYPOTHESIS_EXAMPLES_FACTOR"}
    environment = {name: value for name, value in os.environ.items() if name not in ours}
    done = subprocess.run(
        [sys.executable, "-B", "-c", READ, str(TESTS), *PROFILES],
        cwd=folder,  # where the profile with a database keeps it
        env={**environment, **variables},
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    told: dict[str, Any] = json.loads(done.stdout)
    return told


@pytest.mark.parametrize(
    ("variables", "profile"),
    [
        ({}, "default"),
        (A_CI, "ci"),
        ({"HYPOTHESIS_PROFILE": "weekly"}, "weekly"),
        ({**A_CI, "HYPOTHESIS_PROFILE": "weekly"}, "weekly"),
        ({"HYPOTHESIS_PROFILE": "release"}, "release"),
        ({**A_CI, "HYPOTHESIS_PROFILE": "release"}, "release"),
        ({"HYPOTHESIS_PROFILE": "mutation"}, "mutation"),
        ({**A_CI, "HYPOTHESIS_PROFILE": "default"}, "default"),
    ],
    ids=lambda value: value if isinstance(value, str) else ",".join(value) or "nothing",
)
def test_a_profile_is_the_same_with_the_variables_of_a_ci_and_without_them(
    tmp_path: Path, variables: dict[str, str], profile: str
) -> None:
    told = read(tmp_path, variables)
    assert told["profiles"] == PROFILES
    # The run has the profile that it names, or that of where it is.
    assert told["profile"] == profile
    assert told["run"] == PROFILES[profile]
    # And Hypothesis does what the profile says: a property that runs twice draws its
    # examples again where they are fixed, and others where they are new.
    assert told["examples"] > 50
    assert told["the same twice"] is PROFILES[profile]["derandomize"]


def test_a_run_names_its_profile_or_has_that_of_where_it_runs() -> None:
    assert conftest.profile_of({}) == "default"
    assert conftest.profile_of({"HYPOTHESIS_PROFILE": "weekly"}) == "weekly"
    assert conftest.profile_of({"CI": "true", "HYPOTHESIS_PROFILE": "weekly"}) == "weekly"
    # Named by nothing, as a variable of a workflow is when its expression is empty.
    assert conftest.profile_of({"CI": "true", "HYPOTHESIS_PROFILE": ""}) == "ci"
    # Any value, as for Hypothesis: to have new examples there, name the profile.
    for value in ("true", "1", "false", ""):
        assert conftest.profile_of({"CI": value}) == "ci"
    # The other variables by which Hypothesis knows a CI server are not read.
    assert conftest.profile_of({"GITHUB_ACTIONS": "true", "TF_BUILD": "True"}) == "default"


def test_the_build_of_a_release_repeats_what_a_pull_request_ran() -> None:
    """In every setting, and so does the tool that asks whether a constant is held."""
    names = [name for name in inspect.signature(settings).parameters if name != "parent"]
    assert {"derandomize", "max_examples", "phases", "deadline"} <= set(names)
    of_ci = settings.get_profile("ci")
    for profile in ("release", "mutation"):
        other = settings.get_profile(profile)
        for name in names:
            assert getattr(other, name) == getattr(of_ci, name), (profile, name)


def test_this_run_has_the_profile_that_it_asked_for(pytestconfig: pytest.Config) -> None:
    """Whichever it is: the weekly job reads here that its examples are new."""
    assert conftest.profile_of(os.environ) == conftest.PROFILE
    # The plugin of Hypothesis loads the profile that the command line names, after ours.
    asked = pytestconfig.getoption("--hypothesis-profile") or conftest.PROFILE
    of_profile, here = settings.get_profile(asked), settings()
    assert here.derandomize is of_profile.derandomize
    assert here.deadline == of_profile.deadline
    assert (here.database is None) is (of_profile.database is None)
    assert here.print_blob is of_profile.print_blob
    assert list(here.suppress_health_check) == list(of_profile.suppress_health_check)
