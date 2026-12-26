"""What is running, said to coverage: the plugin of the measuring run of ``tests/mutation.py``.

``tests/mutation.py`` runs the tests once with this plugin (``-p mutation_contexts``) to learn
which tests can notice a change of a line. Coverage keeps, for every line, the contexts in
which the line ran, and the plugin names them:

* ``test:<test>`` while a test runs, with the fixtures that are its own;
* ``collect:<file>`` while a file of tests is collected: a value that is computed when the
  file is imported belongs to all of its tests;
* ``shared:<where>`` while a fixture is set up that more than one test uses (a scope wider
  than the function). ``<where>`` is the file, the class or the directory whose tests can
  ask for it; it is empty for a fixture that every test can ask for.

Before every test it empties the caches of the project (``functools.cache`` and the like, in
the modules of the tests and of the package): a test that would have used a value which an
earlier test computed then computes it itself, and is seen to run its lines.

It also writes the time of every test to the file that ``MUTATION_SECONDS`` names, and to
the file that ``MUTATION_STORED`` names the tests that compare what the library gives with
what it gave before: those that have the marker ``stored_output``, such as the test of the
output that a page of the guide shows, and the examples of the docstrings, which show an
output too. pytest knows what a marker is on, whichever way it was put there.

A test that has the marker ``work_budget`` counts the work of a calculation against a
budget, and says nothing of the value of a constant. The plugin leaves it out of the run,
and ``tests/mutation.py`` then does not know of it.

Coverage must measure with one of its tracers (``COVERAGE_CORE=ctrace`` or ``pytrace``),
and ``tests/mutation.py`` sets that. The other core of coverage, for ``sys.monitoring``,
reports a line once: what runs the line afterwards would not be known.
"""

from __future__ import annotations

import inspect
import json
import os
import sys
from collections.abc import Callable, Generator
from pathlib import Path

import coverage
import pytest

SECONDS_FILE = "MUTATION_SECONDS"
STORED_FILE = "MUTATION_STORED"
#: The marker of a test that compares what the library gives with a stored output of it.
STORED_MARKER = "stored_output"
#: The marker of a test that counts the work of a calculation against a budget.
WORK_MARKER = "work_budget"

_contexts = [""]  # the one that is said now is the last
_seconds: dict[str, float] = {}
_stored: set[str] = set()
_caches: list[Callable[[], object]] = []  # what empties each cache of the project
_modules = [0]  # how many modules were imported when the caches were last looked for


def _say(context: str) -> None:
    measurement = coverage.Coverage.current()
    if measurement is not None:
        measurement.switch_context(context)


def _during(context: str) -> Generator[None, object, object]:
    """Say ``context`` while the rest of the hook runs, and then the one before it again."""
    _contexts.append(context)
    _say(context)
    try:
        return (yield)
    finally:
        _contexts.pop()
        _say(_contexts[-1])


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Leave out the tests that count work: a count is not a look at a constant."""
    counting = [item for item in items if item.get_closest_marker(WORK_MARKER)]
    if counting:
        items[:] = [item for item in items if not item.get_closest_marker(WORK_MARKER)]
        config.hook.pytest_deselected(items=counting)


@pytest.hookimpl(wrapper=True)
def pytest_make_collect_report(collector: pytest.Collector) -> Generator[None, object, object]:
    if isinstance(collector, pytest.Module):
        return (yield from _during(f"collect:{collector.nodeid}"))
    return (yield)


def _of_the_project(module: object, root: Path) -> bool:
    file = getattr(module, "__file__", None)
    if not file or not Path(file).is_relative_to(root):
        return False
    parts = Path(file).relative_to(root).parts  # not an environment inside the project
    return not any(part.startswith(".") or part == "site-packages" for part in parts)


def _forget(root: Path) -> None:
    """Empty the caches of the modules of the project, and of the classes in them."""
    if len(sys.modules) != _modules[0]:
        _modules[0] = len(sys.modules)
        _caches.clear()
        for module in list(sys.modules.values()):
            if not _of_the_project(module, root):
                continue
            for value in list(vars(module).values()):
                inside = list(vars(value).values()) if inspect.isclass(value) else []
                for candidate in (value, *inside):
                    clear = getattr(candidate, "cache_clear", None)
                    if callable(clear):
                        _caches.append(clear)
    for clear in _caches:
        clear()


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item: pytest.Item) -> Generator[None, object, object]:
    _forget(item.config.rootpath)
    if isinstance(item, pytest.DoctestItem) or item.get_closest_marker(STORED_MARKER):
        _stored.add(item.nodeid)
    return (yield from _during(f"test:{item.nodeid}"))


@pytest.hookimpl(wrapper=True)
def pytest_fixture_setup(fixturedef: pytest.FixtureDef[object]) -> Generator[None, object, object]:
    if fixturedef.scope != "function":
        return (yield from _during(f"shared:{fixturedef.baseid}"))
    return (yield)


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    _seconds[report.nodeid] = _seconds.get(report.nodeid, 0.0) + report.duration


def pytest_sessionfinish() -> None:
    if SECONDS_FILE in os.environ:
        Path(os.environ[SECONDS_FILE]).write_text(json.dumps(_seconds), encoding="utf-8")
    if STORED_FILE in os.environ:
        Path(os.environ[STORED_FILE]).write_text(json.dumps(sorted(_stored)), encoding="utf-8")
