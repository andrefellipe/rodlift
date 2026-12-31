"""The tool of ``tests/mutation.py``: what it finds, what it changes, and what it concludes.

The tool decides which constants of the package no test holds. A fault in it would say
that every constant is held, or that none is, so its parts are tested here on small sources
whose answers are known, and the whole of it on a project of a few functions.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import itertools
import json
import platform
import re
import shutil
import subprocess
import textwrap
from collections.abc import Callable, Sequence
from pathlib import Path
from types import SimpleNamespace

import pytest

import mutation
from mutation import A_TEST, NONE, NOT_TRIED, REFERENCE_DATA, Literal, Verdict

SOURCE = textwrap.dedent(
    '''\
    """A module with a table, a formula and a class."""

    _TABLE = (
        1.5, -2.5,
        1.5, 0.0,
    )
    _LOW, _HIGH = 0.25, 4.0


    def formula(x, exponent=0.83):
        if x > 10.0:
            return 0
        return (
            _TABLE[0] * x**exponent
            + 1e-3
        )


    class Pipe:
        roughness: float = 4.5e-05

        def area(self):
            return 0.785 * self.diameter**2
    '''
)


def _literals() -> dict[str, Literal]:
    return {literal.name: literal for literal in mutation.find_literals(SOURCE, "src/toy/a.py")}


# --------------------------------------------------------------------------- #
# The constants
# --------------------------------------------------------------------------- #


def test_literals_are_named_by_their_scope_and_their_value() -> None:
    # Zero and the integers are left out. A value written twice in a scope is numbered in
    # the order of the source.
    assert list(_literals()) == [
        "_TABLE: 1.5",
        "_TABLE: 2.5",
        "_TABLE: 1.5 (2)",
        "_HIGH, _LOW: 0.25",
        "_HIGH, _LOW: 4.0",
        "formula: 0.83",
        "formula: 10.0",
        "formula: 0.001",
        "Pipe: 4.5e-05",
        "Pipe.area: 0.785",
    ]


def test_a_literal_knows_what_runs_it() -> None:
    literals = _literals()
    # In a function: the lines of its statement, without the statements inside it.
    assert literals["formula: 10.0"].lines == (11,)
    assert literals["formula: 0.001"].lines == (13, 14, 15, 16)
    # A default: the lines of the function, where it is read. Its signature shows it too.
    assert literals["formula: 0.83"].lines == (11, 12, 13, 14, 15, 16)
    assert [name for name, literal in literals.items() if literal.in_signature] == ["formula: 0.83"]
    # At import: no line, and the names that the statement gives to the value.
    table = literals["_TABLE: 2.5"]
    assert (table.lines, table.names, table.attributes) == ((), ("_TABLE",), ())
    assert literals["_HIGH, _LOW: 4.0"].names == ("_HIGH", "_LOW")
    # In the body of a class: the class, and the attribute, which is read through objects.
    roughness = literals["Pipe: 4.5e-05"]
    assert (roughness.lines, roughness.names, roughness.attributes) == (
        (),
        ("Pipe",),
        ("roughness",),
    )


@pytest.mark.parametrize(
    ("name", "factor", "line", "expected"),
    [
        ("_TABLE: 2.5", 1.1, 4, "    1.5, -2.75,"),
        ("_TABLE: 1.5 (2)", 2.0, 5, "    3.0, 0.0,"),
        ("formula: 0.001", 10.0, 15, "        + 0.01"),
        ("Pipe: 4.5e-05", 2.0, 20, "    roughness: float = 9e-05"),
    ],
)
def test_a_change_is_made_in_one_literal_only(
    name: str, factor: float, line: int, expected: str
) -> None:
    changed = mutation.mutate(SOURCE.encode(), _literals()[name], factor).decode().split("\n")
    original = SOURCE.split("\n")
    assert changed[line - 1] == expected
    assert [n for n, (a, b) in enumerate(zip(changed, original, strict=True), 1) if a != b] == [
        line
    ]


def test_a_change_counts_the_columns_in_bytes() -> None:
    # The place of a literal is given in bytes of UTF-8, and names can have Greek letters.
    source = "def f(γ):\n    return γ * 0.5 + 1_000.0\n"
    half, thousand = mutation.find_literals(source, "src/toy/b.py")
    assert mutation.mutate(source.encode(), half, 3.0).decode() == source.replace("0.5", "1.5")
    assert mutation.mutate(source.encode(), thousand, 0.5).decode() == source.replace(
        "1_000.0", "500.0"
    )


def test_a_whole_number_of_a_table_is_one_of_its_numbers() -> None:
    source = (
        "_CURVE = [810.2, 828, -3, 0]\n"
        "_POINTS = (878, 728)\n"
        "_ONE = (5,)\n"
        "_BUBBLE, _SLUG = 1, 2\n"
        "_HALF, _TWICE = 0.5, 2\n\n"
        "def f(x):\n"
        "    return x[(1, 2)] ** 2 + sum([0.5, 4])\n"
    )
    literals = mutation.find_literals(source, "src/toy/b.py")
    # Not the single number of ``_ONE``, nor a whole number that has a name of its own (a
    # label, a count), nor the indices and the exponent in the function.
    assert [literal.name for literal in literals] == [
        "_CURVE: 810.2",
        "_CURVE: 828.0",
        "_CURVE: 3.0",
        "_POINTS: 878.0",
        "_POINTS: 728.0",
        "_HALF, _TWICE: 0.5",
        "f: 0.5",
        "f: 4.0",
    ]
    changed = mutation.mutate(source.encode(), literals[1], 1.5).decode()
    assert changed.startswith("_CURVE = [810.2, 1242.0, -3, 0]\n")


def test_a_change_is_refused_where_the_literal_is_not() -> None:
    literal = _literals()["formula: 10.0"]
    with pytest.raises(ValueError, match=r"is not 10\.0"):
        mutation.mutate(SOURCE.replace("10.0", "20.0").encode(), literal, 1.1)


# --------------------------------------------------------------------------- #
# The readers of a constant that runs at import
# --------------------------------------------------------------------------- #

PACKAGE = {
    "src/toy/__init__.py": "from toy.a import LIMIT\n",
    "src/toy/a.py": textwrap.dedent(
        """\
        _RAW = (1.0, 2.0)
        _TABLE = tuple(2.0 * value for value in _RAW)
        LIMIT = 30.0
        _LOOSE = 7.0
        print(_LOOSE)


        def first():
            return _TABLE[0]


        def other():
            return 3.0


        class Pipe:
            roughness: float = 4.5e-05
        """
    ),
    "src/toy/b.py": textwrap.dedent(
        """\
        from toy.a import _RAW as raw
        from toy import LIMIT


        def second():
            return raw[1]


        def allowed(x):
            return x < LIMIT
        """
    ),
    "src/toy/c.py": textwrap.dedent(
        """\
        _RAW = (5.0, 6.0)


        def third(pipe):
            return _RAW[0] * pipe.roughness
        """
    ),
    "src/toy/d.py": textwrap.dedent(
        """\
        from toy.a import LIMIT, Pipe


        def flow(pipe: Pipe) -> float:
            return 1.0


        def twice(pipe):
            return 2.0 * flow(pipe)


        def made():
            return Pipe()
        """
    ),
}


TESTS = {
    # Reads a table of ``a`` by its name, and runs no line that reads it.
    "tests/test_table.py": (
        "from toy import a\n\n\ndef test_table():\n    assert a._RAW[0] == 1.0\n"
    ),
    # The same name, of another module: this file does not import ``a``.
    "tests/test_other.py": (
        "from toy import c\n\n\ndef test_other():\n    assert c._RAW[0] == 5.0\n"
    ),
    # A name that ``b`` took from ``a`` under another name, read outside any test.
    "tests/test_alias.py": "from toy.b import raw\n\nFIRST = raw[0]\n",
    # An attribute of a class, read through an object that the file was given.
    "tests/test_pipe.py": "def test_pipe(pipe):\n    assert pipe.roughness > 0.0\n",
    # A variable that has the name of that attribute, in a file that knows no pipe.
    "tests/test_rough.py": "def test_rough():\n    roughness = 1.0\n    assert roughness > 0.0\n",
}


def _readers(name: str, tests: dict[str, str] | None = None) -> dict[str, list[int]] | None:
    modules = {mutation.module_name(path): path for path in PACKAGE}
    statements = {path: mutation.find_statements(source, path) for path, source in PACKAGE.items()}
    everything = {**PACKAGE, **(tests or {})}
    imports = {
        path: mutation.find_imports(source, path, modules) for path, source in everything.items()
    }
    (literal,) = [
        literal
        for literal in mutation.find_literals(PACKAGE["src/toy/a.py"], "src/toy/a.py")
        if literal.name == name
    ]
    in_tests = {
        path: mutation.find_statements(source, path) for path, source in (tests or {}).items()
    }
    found = mutation.readers(literal, statements, imports, in_tests)
    return None if found is None else {path: sorted(lines) for path, lines in found.items()}


def test_a_table_is_read_where_its_name_is_and_where_it_is_passed_on() -> None:
    # ``_RAW`` goes into ``_TABLE`` at import, and into ``b`` under another name. The ``_RAW``
    # of ``c``, which does not import ``a``, is another table.
    assert _readers("_RAW: 2.0") == {"src/toy/a.py": [9], "src/toy/b.py": [6]}
    # The factor of the second table is read through that table only.
    assert _readers("_TABLE: 2.0") == {"src/toy/a.py": [9]}


def test_a_name_that_a_package_passes_on_is_followed() -> None:
    # ``b`` takes ``LIMIT`` from the package, which took it from ``a``.
    assert _readers("LIMIT: 30.0") == {"src/toy/b.py": [10]}


def test_an_attribute_of_a_class_is_read_in_every_module() -> None:
    # ``c`` does not import ``a``: it is given a pipe, and reads its roughness. ``d`` makes a
    # pipe, which has the value. The annotation of ``flow`` in ``d`` is not a reading: it
    # does not make readers of ``flow`` and of those who call it.
    assert _readers("Pipe: 4.5e-05") == {"src/toy/c.py": [5], "src/toy/d.py": [13]}


def test_a_name_does_not_carry_the_value_of_another_of_the_same_import() -> None:
    # ``d`` imports ``LIMIT`` and ``Pipe`` in one statement and reads only the second.
    assert "src/toy/d.py" not in (_readers("LIMIT: 30.0") or {})


def test_a_file_of_tests_that_has_the_name_in_it_reads_the_constant() -> None:
    # With no line: such a file is tried whole.
    assert _readers("_RAW: 2.0", TESTS) == {
        "src/toy/a.py": [9],
        "src/toy/b.py": [6],
        "tests/test_table.py": [],
        "tests/test_alias.py": [],
    }
    # ``test_rough.py`` has a variable of the name of the attribute, and reads no pipe.
    assert _readers("Pipe: 4.5e-05", TESTS) == {
        "src/toy/c.py": [5],
        "src/toy/d.py": [13],
        "tests/test_pipe.py": [],
    }
    assert _readers("LIMIT: 30.0", TESTS) == {"src/toy/b.py": [10]}


def test_a_value_that_a_function_keeps_is_read_where_the_table_is_read() -> None:
    """A table that is filled on the first call: the next test has the value from it.

    The line that reads ``_LIMIT`` runs once, in whichever test asks first. The tests that
    can notice a change are those of the lines that read the table ``_ENTRIES``.
    """
    package = {
        "src/toy/keep.py": textwrap.dedent(
            """\
            _LIMIT = 45.0
            _ENTRIES = {}
            _OTHER = {}


            def entry(name):
                found = _ENTRIES.get(name)
                if found is None:
                    limit = _LIMIT
                    found = _ENTRIES[name] = (name, limit)
                return found


            def local(name):
                table = {}
                table[name] = _LIMIT
                return len(_OTHER)


            def count():
                global _COUNT
                _COUNT = _LIMIT
                return _COUNT
            """
        )
    }
    path = "src/toy/keep.py"
    statements = {path: mutation.find_statements(package[path], path)}
    (literal,) = mutation.find_literals(package[path], path)
    assert literal.name == "_LIMIT: 45.0"
    found = mutation.readers(literal, statements, {path: set()})
    # 7 and 10 read the table that ``entry`` fills, 9 reads the limit. In ``local`` the
    # table is a variable of the function: line 16 reads the limit and ``_OTHER`` does not
    # carry it (17). ``count`` keeps the value in a name that it declares global (21 to 23),
    # which is no name of the module at import.
    assert found is not None
    assert sorted(found[path]) == [7, 9, 10, 16, 22]


def test_the_readers_of_a_value_without_a_name_cannot_be_told() -> None:
    # ``print(_LOOSE)`` runs at import and assigns nothing: what it does with the value is
    # not followed, and the tool falls back on every test of the module.
    assert _readers("_LOOSE: 7.0") is None


def test_the_tests_of_a_literal_are_those_that_run_it_the_quickest_first() -> None:
    literal = _literals()["formula: 10.0"]
    lines = {
        "src/toy/a.py": {
            11: {"test:t.py::slow", "test:t.py::quick[a]", "test:t.py::quick[é]", "collect:u.py"},
            12: {"test:w.py::test_w"},
        }
    }
    seconds = {
        "t.py::slow": 2.0,
        "t.py::quick[a]": 0.1,
        "t.py::quick[é]": 0.2,
        "t.py::unaware": 0.01,
        "u.py::test_u": 1.0,
        "u.py::test_quick": 0.5,
        "w.py::test_w": 0.01,
    }
    assert mutation.tests_of(literal, lines, {}, {}, seconds, {}) == [
        # Those that run the line. A case that pytest might not take on the command line
        # stands for all the cases of its function.
        "t.py::quick[a]",
        "t.py::quick",
        "t.py::slow",
        # Those of a file that runs the line while it is collected: any of them can use a
        # value of the file. Not the test of ``t.py`` that does not run the line.
        "u.py::test_quick",
        "u.py::test_u",
    ]


@pytest.mark.parametrize(
    ("where", "expected"),
    [
        ("d/v.py", ["d/v.py::Group::test_g", "d/v.py::test_v"]),
        ("d/v.py::Group", ["d/v.py::Group::test_g"]),
        ("d", ["d/v.py::Group::test_g", "d/v.py::test_v", "d/x.py::test_x"]),
        ("", ["d/v.py::Group::test_g", "d/v.py::test_v", "d/x.py::test_x", "da/y.py::test_y"]),
    ],
)
def test_a_fixture_that_tests_share_selects_the_tests_that_can_ask_for_it(
    where: str, expected: list[str]
) -> None:
    # A fixture of a file, of a class, of a directory, and one that every test can ask for.
    # The line ran while the fixture was set up, for the first test that asked.
    literal = _literals()["formula: 10.0"]
    lines = {"src/toy/a.py": {11: {f"shared:{where}"}}}
    seconds = dict.fromkeys(
        ["d/v.py::Group::test_g", "d/v.py::test_v", "d/x.py::test_x", "da/y.py::test_y"], 0.1
    )
    assert mutation.tests_of(literal, lines, {}, {}, seconds, {}) == expected


def test_a_file_that_reads_a_constant_by_its_name_is_tried_whole() -> None:
    modules = {mutation.module_name(path): path for path in PACKAGE}
    statements = {path: mutation.find_statements(source, path) for path, source in PACKAGE.items()}
    tests = {path: mutation.find_statements(source, path) for path, source in TESTS.items()}
    imports = {
        path: mutation.find_imports(source, path, modules)
        for path, source in {**PACKAGE, **TESTS}.items()
    }
    literals = {
        literal.name: literal
        for literal in mutation.find_literals(PACKAGE["src/toy/a.py"], "src/toy/a.py")
    }
    lines = {"src/toy/a.py": {9: {"test:tests/test_first.py::test_first"}}}
    seconds = {
        "tests/test_first.py::test_first": 0.1,
        "tests/test_table.py::test_table": 0.2,
        "tests/test_table.py::test_more": 0.3,
        "tests/test_other.py::test_other": 0.1,
    }
    assert mutation.tests_of(literals["_RAW: 2.0"], lines, statements, imports, seconds, tests) == [
        "tests/test_first.py::test_first",
        "tests/test_table.py::test_table",
        "tests/test_table.py::test_more",
    ]
    # The readers of ``_LOOSE`` cannot be told: every test of a line of its module, and every
    # file of tests that imports the module.
    assert mutation.tests_of(
        literals["_LOOSE: 7.0"], lines, statements, imports, seconds, tests
    ) == [
        "tests/test_first.py::test_first",
        "tests/test_table.py::test_table",
        "tests/test_table.py::test_more",
    ]


def test_a_file_of_tests_that_reads_signatures_is_tried_whole_for_a_default() -> None:
    # A test can look at a default without running a line of its function: in the signature.
    # The default of a field of a class is in the signature of the class.
    sources = {
        "tests/test_api.py": (
            "import inspect\n\n\ndef test_api(thing):\n    assert inspect.signature(thing)\n"
        ),
        "tests/test_old.py": (
            "def test_old(thing):\n    assert thing.__defaults__\n\n\ndef test_more():\n    pass\n"
        ),
        "tests/test_values.py": "def test_values(thing):\n    assert thing(1.0) > 0.0\n",
    }
    tests = {path: mutation.find_statements(source, path) for path, source in sources.items()}
    statements = {"src/toy/a.py": mutation.find_statements(SOURCE, "src/toy/a.py")}
    seconds = {
        "tests/test_api.py::test_api": 0.3,
        "tests/test_old.py::test_old": 0.2,
        "tests/test_old.py::test_more": 0.1,
        "tests/test_values.py::test_values": 0.05,
    }
    runs = {"test:tests/test_values.py::test_values"}
    lines = {"src/toy/a.py": {11: runs, 13: runs}}
    literals = _literals()
    of_signatures = [
        "tests/test_old.py::test_more",
        "tests/test_old.py::test_old",
        "tests/test_api.py::test_api",
    ]
    assert mutation.tests_of(literals["formula: 0.83"], lines, statements, {}, seconds, tests) == [
        "tests/test_values.py::test_values",
        *of_signatures,
    ]
    assert (
        mutation.tests_of(literals["Pipe: 4.5e-05"], lines, statements, {}, seconds, tests)
        == of_signatures
    )
    # A number of the body of the function is in no signature.
    assert mutation.tests_of(literals["formula: 10.0"], lines, statements, {}, seconds, tests) == [
        "tests/test_values.py::test_values"
    ]


# --------------------------------------------------------------------------- #
# The record
# --------------------------------------------------------------------------- #

FILE = "src/toy/a.py"


def _verdict(name: str, *outcomes: str) -> Verdict:
    return Verdict(FILE, name, _literals()[name].line, outcomes)


def test_the_record_lists_what_no_test_holds_and_is_read_back(tmp_path: Path) -> None:
    verdicts = [
        _verdict("formula: 0.83", A_TEST, A_TEST),
        _verdict("formula: 10.0", A_TEST, NONE),
        _verdict("_TABLE: 1.5 (2)", REFERENCE_DATA, REFERENCE_DATA),
        _verdict("Pipe.area: 0.785", NONE, NOT_TRIED),
    ]
    record = mutation.updated({}, verdicts, {FILE: list(_literals()), "src/toy/held.py": []})
    assert record == {
        FILE: {
            "formula: 10.0": "10 %: a test, 1 %: none",
            "_TABLE: 1.5 (2)": "10 %: reference data, 1 %: reference data",
            "Pipe.area: 0.785": "10 %: none, 1 %: not tried",
        },
        "src/toy/held.py": {},
    }
    mutation.write_record(tmp_path / "record.json", record, {})
    assert mutation.read_record(tmp_path / "record.json") == record
    assert mutation.read_record(tmp_path / "absent.json") == {}


def test_the_record_says_how_many_constants_a_file_had_when_all_were_judged(
    tmp_path: Path,
) -> None:
    names = list(_literals())
    verdicts = [_verdict(name, A_TEST, NONE) for name in names]
    existing = {FILE: names, "src/toy/other.py": ["g: 2.0"], "src/toy/empty.py": []}
    before = {FILE: 3, "src/toy/other.py": 1, "src/toy/removed.py": 5}
    whole = mutation.judged_by(before, verdicts, existing)
    assert whole == {FILE: len(names), "src/toy/other.py": 1, "src/toy/empty.py": 0}
    # A run of some of them says nothing of the others, so the number stays.
    assert mutation.judged_by(before, verdicts[1:], existing) == {**whole, FILE: 3}
    assert mutation.judged_by({}, verdicts[1:], existing) == {"src/toy/empty.py": 0}

    kept = tmp_path / "record.json"
    mutation.write_record(kept, {FILE: {}}, whole)
    assert mutation.read_judged(kept) == whole
    assert mutation.read_judged(tmp_path / "absent.json") == {}
    # A record that was written without the numbers has none.
    kept.write_text(json.dumps({"constants": {FILE: {}}}), encoding="utf-8")
    assert mutation.read_judged(kept) == {}


def test_a_run_of_some_constants_keeps_what_the_record_says_of_the_others() -> None:
    recorded = {
        FILE: {
            "formula: 10.0": "10 %: a test, 1 %: none",  # judged again below: held now
            "_TABLE: 2.5": "10 %: none, 1 %: not tried",  # not judged in this run: kept
            "formula: 99.0": "10 %: none, 1 %: not tried",  # no longer in the source: dropped
        },
        "src/toy/removed.py": {"f: 1.0": "10 %: none, 1 %: not tried"},
    }
    verdicts = [
        _verdict("formula: 10.0", A_TEST, A_TEST),
        _verdict("formula: 0.83", NONE, NOT_TRIED),
    ]
    assert mutation.updated(recorded, verdicts, {FILE: list(_literals())}) == {
        FILE: {
            "_TABLE: 2.5": "10 %: none, 1 %: not tried",
            "formula: 0.83": "10 %: none, 1 %: not tried",
        }
    }


def test_a_constant_held_less_well_than_the_record_says_is_named() -> None:
    recorded = {
        FILE: {
            "formula: 10.0": "10 %: a test, 1 %: none",
            "_TABLE: 2.5": "10 %: none, 1 %: not tried",
            "formula: 99.0": "10 %: none, 1 %: not tried",
        }
    }
    verdicts = [
        _verdict("formula: 0.83", A_TEST, REFERENCE_DATA),  # was held: worse
        _verdict("formula: 10.0", NONE, NOT_TRIED),  # the larger change is no longer seen: worse
        _verdict("_TABLE: 2.5", A_TEST, NONE),  # better
        _verdict("formula: 0.001", A_TEST, A_TEST),  # held, as before: not named
    ]
    worse, better = mutation.compare(verdicts, recorded, {FILE: list(_literals())})
    assert [text.partition(" (in")[0] for text in worse] == [
        "src/toy/a.py: formula: 0.83: 10 %: a test, 1 %: reference data",
        "src/toy/a.py: formula: 10.0: 10 %: none, 1 %: not tried",
    ]
    assert better == [
        "src/toy/a.py: _TABLE: 2.5: 10 %: a test, 1 %: none"
        " (in the record: 10 %: none, 1 %: not tried)",
        "src/toy/a.py: formula: 99.0: no longer in the source",
    ]


def test_the_verdicts_of_a_run_are_written_and_read_back(tmp_path: Path) -> None:
    # A long run is made in parts, and the report from what each part wrote.
    first = [Verdict(FILE, "formula: 10.0", 11, (A_TEST, NONE), ("tests/t.py::test_a", None))]
    second = [Verdict(FILE, "_TABLE: 2.5", 4, (NONE, NOT_TRIED))]
    mutation.write_verdicts(tmp_path / "1.json", first)
    mutation.write_verdicts(tmp_path / "2.json", second)
    assert mutation.read_verdicts([tmp_path / "1.json", tmp_path / "2.json"]) == [*second, *first]


def test_the_report_counts_each_constant_once() -> None:
    verdicts = [
        _verdict("formula: 0.83", A_TEST, A_TEST),
        _verdict("formula: 10.0", A_TEST, NONE),
        _verdict("_TABLE: 1.5 (2)", A_TEST, REFERENCE_DATA),
        _verdict("Pipe.area: 0.785", NONE, NOT_TRIED),
    ]
    rows = list(mutation.report(verdicts))
    assert rows[2] == "| src/toy/a.py | 4 | 1 | 1 | 1 | 1 |"
    assert rows[-1] == "| All | 4 | 1 | 1 | 1 | 1 |"


def test_the_report_of_earlier_runs_checks_the_record_and_writes_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "src/toy").mkdir(parents=True)
    (tmp_path / "tests").mkdir()
    (tmp_path / FILE).write_text(SOURCE, encoding="utf-8")
    monkeypatch.setattr(mutation, "ROOT", tmp_path)
    monkeypatch.setattr(mutation, "TARGETS", ("src/toy",))
    details, summary = tmp_path / "details.json", tmp_path / "summary.md"
    names = list(_literals())
    said = {"formula: 10.0": (A_TEST, NONE)}
    verdicts = [_verdict(name, *said.get(name, (A_TEST, A_TEST))) for name in names]
    mutation.write_verdicts(details, verdicts)

    # No record yet: every constant counts as held, and one is not.
    assert mutation.main(["--from", str(details), "--check", "--summary", str(summary)]) == 1
    printed = capsys.readouterr().out
    assert "### Held less well than the record says: 1" in printed
    assert "- `src/toy/a.py: formula: 10.0: 10 %: a test, 1 %: none" in printed
    assert summary.read_text(encoding="utf-8") == printed
    # Without --check the same finding is a report and not a failure.
    assert mutation.main(["--from", str(details)]) == 0

    assert mutation.main(["--from", str(details), "--update"]) == 0
    record = mutation.read_record(tmp_path / mutation.RECORD)
    assert record == {FILE: {"formula: 10.0": "10 %: a test, 1 %: none"}}
    assert mutation.read_judged(tmp_path / mutation.RECORD) == {FILE: len(names)}
    capsys.readouterr()
    assert mutation.main(["--from", str(details), "--check"]) == 0
    printed = capsys.readouterr().out
    assert "was not tried again" not in printed
    assert "another number of constants" not in printed
    # The report of a run that trusted the record says so.
    assert mutation.main(["--from", str(details), "--check", "--trust-record"]) == 0
    assert "was not tried again" in capsys.readouterr().out


def test_a_constant_without_a_verdict_fails_the_check_of_the_parts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The verdicts of a run come from its parts: one that is not there must not go unseen."""
    (tmp_path / "src/toy").mkdir(parents=True)
    (tmp_path / FILE).write_text(SOURCE, encoding="utf-8")
    (tmp_path / "src/toy/b.py").write_text("RATIO = 0.5\n", encoding="utf-8")
    monkeypatch.setattr(mutation, "ROOT", tmp_path)
    monkeypatch.setattr(mutation, "TARGETS", ("src/toy",))
    names = list(_literals())
    parts = [tmp_path / f"part-{number}.json" for number in (1, 2, 3)]
    for number, part in enumerate(parts):
        held = [_verdict(name, A_TEST, A_TEST) for name in names[number::3]]
        mutation.write_verdicts(part, held)

    def said(*arguments: object) -> tuple[int, str]:
        code = mutation.main([str(argument) for argument in arguments])
        return code, capsys.readouterr().out

    code, printed = said("--from", *parts, "--check")
    assert code == 1
    assert "### Constants without a verdict: 1\n\n- `src/toy/b.py`: 1\n" in printed
    code, printed = said("--from", *parts, "--check", "--only", "a.py")
    assert code == 0
    assert "without a verdict" not in printed
    code, printed = said("--from", *parts[:2], "--check", "--only", "a.py")
    assert code == 1
    assert f"### Constants without a verdict: {len(names[2::3])}" in printed
    # Without --check it is a report on the verdicts that there are.
    code, printed = said("--from", *parts[:2])
    assert code == 0
    assert "without a verdict" not in printed


def test_the_check_says_that_a_file_has_other_constants_than_the_record_knows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """New constants that are held pass the check, and the record is to be written again."""
    (tmp_path / "src/toy").mkdir(parents=True)
    (tmp_path / "tests").mkdir()
    (tmp_path / FILE).write_text(SOURCE, encoding="utf-8")
    (tmp_path / "src/toy/same.py").write_text("SAME = 1.5\n", encoding="utf-8")
    monkeypatch.setattr(mutation, "ROOT", tmp_path)
    monkeypatch.setattr(mutation, "TARGETS", ("src/toy",))
    names = list(_literals())
    record, details = tmp_path / mutation.RECORD, tmp_path / "details.json"
    known = {FILE: len(names) - 2, "src/toy/gone.py": 7, "src/toy/same.py": 1}
    mutation.write_record(record, {FILE: {}}, known)
    mutation.write_verdicts(details, [_verdict(name, A_TEST, A_TEST) for name in names])

    command = ["--from", str(details), "--only", "a.py"]
    assert mutation.main([*command, "--check"]) == 0
    said = capsys.readouterr().out.partition("### The record has another number of constants\n")[2]
    assert [line for line in said.splitlines() if line.startswith("- ")] == [
        f"- `{FILE}`: {len(names)}, and {len(names) - 2} in the record",
        "- `src/toy/gone.py`: 0, and 7 in the record",
    ]
    assert mutation.main([*command, "--update"]) == 0
    assert mutation.read_judged(record) == {FILE: len(names), "src/toy/same.py": 1}
    capsys.readouterr()
    assert mutation.main([*command, "--check"]) == 0
    assert "another number of constants" not in capsys.readouterr().out


def test_a_part_of_a_run_is_given_as_a_number_of_a_number() -> None:
    assert mutation._part("2/4") == (2, 4)
    for wrong in ("0/4", "5/4"):
        with pytest.raises(argparse.ArgumentTypeError, match="is not a part"):
            mutation._part(wrong)


# --------------------------------------------------------------------------- #
# The whole of it, on a project of a few functions
# --------------------------------------------------------------------------- #

PROJECT = {
    "src/toy/__init__.py": "",
    "src/toy/formula.py": textwrap.dedent(
        """\
        _SCALE = 2.5
        _UNUSED = 9.0
        _PINNED = 1.25


        def area(x):
            return _SCALE * x + 0.5


        def volume(x):
            return 4.0 * x


        def never_run(x):
            return 7.0 * x


        def length(x):
            return 3.0 * x


        def weight(x):
            return 6.0 * x


        def height(x):
            return 8.0 * x


        def depth(x):
            return 5.0 * x


        def thickness(x):
            return 2.0 * x


        def width(x, factor=1.5):
            return factor * x


        def girth(x):
            return 11.0 * x


        def span(x):
            return 12.0 * x


        def reach(x):
            return 13.0 * x


        def effort(x):
            return 15.0 * x


        def breadth(x):
            \"\"\"Fourteen times ``x``.

            >>> breadth(1.0)
            14.0
            \"\"\"
            return 14.0 * x
        """
    ),
    # The examples of the docstrings are run with the tests, as in rodlift.
    "pytest.ini": textwrap.dedent(
        """\
        [pytest]
        addopts = --doctest-modules
        markers =
            stored_output: compares with a stored output
            work_budget: counts work against a budget
        """
    ),
    "tests/refdata.py": "AREA_OF_TWO = 5.5\n",
    "tests/conftest.py": textwrap.dedent(
        """\
        import pytest

        from toy.formula import depth


        @pytest.fixture(scope="session")
        def the_depth():
            return depth(1.0)
        """
    ),
    "tests/test_formula.py": textwrap.dedent(
        """\
        import pytest

        from toy.formula import area, volume


        def test_area_to_five_per_cent():
            assert area(2.0) == pytest.approx(5.5, rel=0.05)


        def test_volume_is_positive(the_depth):
            assert volume(2.0) > 0.0
        """
    ),
    "tests/test_reference.py": textwrap.dedent(
        """\
        import refdata

        from toy.formula import area


        def test_area_is_that_of_the_reference_data():
            assert area(2.0) == refdata.AREA_OF_TWO
        """
    ),
    # What a page shows: a test with the marker compares what the functions give with what
    # they gave, and says that a number is what it was. A test of the same file without the
    # marker is a test like any other.
    "tests/test_page.py": textwrap.dedent(
        """\
        import pytest

        from toy.formula import girth, span


        @pytest.mark.stored_output
        def test_the_page_shows_what_the_functions_give():
            assert (girth(1.0), span(1.0)) == (11.0, 12.0)


        def test_span_to_five_per_cent():
            assert span(1.0) == pytest.approx(12.0, rel=0.05)
        """
    ),
    # The marker on every test of a file, and a case whose name is not given to pytest on a
    # command line: the test is then run by all its cases.
    "tests/test_record.py": textwrap.dedent(
        """\
        import pytest

        from toy.formula import reach

        pytestmark = pytest.mark.stored_output


        @pytest.mark.parametrize("text", ["{}"])
        def test_a_record_has_the_answer_that_it_had(text):
            assert reach(1.0) == 13.0
        """
    ),
    # A count of work against a budget, which a change of 10 % would take past it. The
    # test is not run on a change. One of the same file without the marker is.
    "tests/test_budget.py": textwrap.dedent(
        """\
        import pytest

        from toy.formula import effort


        @pytest.mark.work_budget
        def test_the_work_is_within_its_budget():
            assert effort(1.0) <= 16.0


        def test_effort_is_positive():
            assert effort(1.0) > 0.0
        """
    ),
    # A constant that no function reads, and a test that looks at it.
    "tests/test_names.py": textwrap.dedent(
        """\
        import pytest

        from toy import formula


        def test_the_constant_itself():
            assert formula._PINNED == pytest.approx(1.25, rel=0.05)
        """
    ),
    # A default that no test uses, and a test that looks at it in the signature.
    "tests/test_signatures.py": textwrap.dedent(
        """\
        import inspect

        import pytest

        from toy.formula import width


        def test_the_default_of_width():
            default = inspect.signature(width).parameters["factor"].default
            assert default == pytest.approx(1.5, rel=0.05)
        """
    ),
    # A value that one test leaves in a name of the module for another: the selection does
    # not see it, and the run of every test does.
    "tests/test_state.py": textwrap.dedent(
        """\
        import pytest

        from toy.formula import thickness

        STATE = {}


        def test_a_fills():
            STATE["thickness"] = thickness(1.0)


        def test_b_reads():
            assert STATE.get("thickness", 2.0) == pytest.approx(2.0, rel=0.05)
        """
    ),
    # Four values that a test uses and does not compute: one of the collection of the file,
    # one of a fixture of the module, one of a cache, and one of a fixture of all the tests,
    # which a test of another file is the first to ask for.
    "tests/test_shared.py": textwrap.dedent(
        """\
        import functools

        import pytest

        from toy.formula import height, length, weight

        LENGTH = length(1.0)


        @pytest.fixture(scope="module")
        def the_weight():
            return weight(1.0)


        @functools.cache
        def the_height():
            return height(1.0)


        def test_the_first_to_ask(the_weight):
            assert the_height() > 0.0


        def test_length():
            assert LENGTH == pytest.approx(3.0, rel=0.05)


        def test_weight(the_weight):
            assert the_weight == pytest.approx(6.0, rel=0.05)


        def test_height():
            assert the_height() == pytest.approx(8.0, rel=0.05)


        def test_depth(the_depth):
            assert the_depth == pytest.approx(5.0, rel=0.05)
        """
    ),
}


# A test that passes in the project and fails in a copy of it. No constant is its business,
# and it is not in the directory of the fixture that all the other tests can ask for.
NOT_IN_A_COPY = "checks/test_place.py"
PROJECT[NOT_IN_A_COPY] = textwrap.dedent(
    """\
    from pathlib import Path


    def test_the_project_is_where_it_was_written():
        assert not Path(__file__).resolve().parent.parent.name.startswith("copy")
    """
)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    for name, content in PROJECT.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(content, encoding="utf-8")
    return tmp_path


TRUTH = {
    # 2.75 x 2 + 0.5 is 9 % above 5.5 and the first test sees it; 2.525 x 2 + 0.5 is 1 %
    # above, and only the exact comparison with the reference data does.
    "_SCALE: 2.5": "10 %: a test, 1 %: reference data",
    # No function reads this name, so no test is run.
    "_UNUSED: 9.0": "10 %: none, 1 %: not tried",
    # 0.55 and 0.505 move the area by less than 1 %.
    "area: 0.5": "10 %: reference data, 1 %: reference data",
    # A test runs the line and does not look at the number.
    "volume: 4.0": "10 %: none, 1 %: not tried",
    # No test runs the line.
    "never_run: 7.0": "10 %: none, 1 %: not tried",
    # The tests that look at these four numbers, to 5 %, do not run their lines: the file
    # does while it is collected, a fixture of the module does for the first test that asks
    # for it, that same test fills the cache, and a test of another file is the first to ask
    # for the fixture of all the tests.
    "length: 3.0": "10 %: a test, 1 %: none",
    "weight: 6.0": "10 %: a test, 1 %: none",
    "height: 8.0": "10 %: a test, 1 %: none",
    "depth: 5.0": "10 %: a test, 1 %: none",
    # No function reads this name, and a test looks at it, to 5 %.
    "_PINNED: 1.25": "10 %: a test, 1 %: none",
    # One test computes the value and leaves it in a name of its module, and another looks
    # at it: the selection does not see that (``test_every_test_...`` below).
    "thickness: 2.0": "10 %: none, 1 %: not tried",
    # No test runs the function, and a test looks at its default, to 5 %, in the signature.
    "width: 1.5": "10 %: a test, 1 %: none",
    # Only the test that compares with what a page shows sees this: a stored output, which
    # counts with the reference data.
    "girth: 11.0": "10 %: reference data, 1 %: reference data",
    # A test of that file without the marker sees the larger change, to 5 %.
    "span: 12.0": "10 %: a test, 1 %: reference data",
    # The marker is on the file of the test, and the name of its case is not one for pytest.
    "reach: 13.0": "10 %: reference data, 1 %: reference data",
    # Only the example of the docstring sees this, and what a docstring shows is an output.
    "breadth: 14.0": "10 %: reference data, 1 %: reference data",
    # 16.5 is above the budget of 16, and the test that counts is not run: the other test
    # of its file runs the line and does not look at the number.
    "effort: 15.0": "10 %: none, 1 %: not tried",
}


@pytest.mark.parametrize("kept", [False, True], ids=["its own first run", "one from a file"])
def test_the_verdicts_on_a_project_whose_answers_are_known(
    project: Path, tmp_path_factory: pytest.TempPathFactory, kept: bool
) -> None:
    first = None
    if kept:
        scratch = tmp_path_factory.mktemp("scratch")
        found = mutation.first_run(project, scratch, progress=False)
        mutation.write_first_run(scratch / "first.json", found, mutation.made_from(project))
        first = mutation.read_first_run(scratch / "first.json", project)
    literals = mutation.find_literals(PROJECT["src/toy/formula.py"], "src/toy/formula.py")
    verdicts = mutation.run(project, literals, jobs=3, progress=False, first=first)
    assert {verdict.constant: verdict.text for verdict in verdicts} == TRUTH
    killers = {verdict.constant: verdict.killers for verdict in verdicts}
    assert killers["_SCALE: 2.5"] == (
        "tests/test_formula.py::test_area_to_five_per_cent",
        "tests/test_reference.py::test_area_is_that_of_the_reference_data",
    )
    assert killers["span: 12.0"] == (
        "tests/test_page.py::test_span_to_five_per_cent",
        "tests/test_page.py::test_the_page_shows_what_the_functions_give",
    )
    assert (
        killers["girth: 11.0"]
        == ("tests/test_page.py::test_the_page_shows_what_the_functions_give",) * 2
    )
    assert (
        killers["reach: 13.0"]
        == ("tests/test_record.py::test_a_record_has_the_answer_that_it_had[{}]",) * 2
    )
    assert killers["breadth: 14.0"] == ("src/toy/formula.py::toy.formula.breadth",) * 2
    shared = (
        "length: 3.0",
        "weight: 6.0",
        "height: 8.0",
        "depth: 5.0",
        "_PINNED: 1.25",
        "width: 1.5",
    )
    assert [killers[name][0] for name in shared] == [
        "tests/test_shared.py::test_length",
        "tests/test_shared.py::test_weight",
        "tests/test_shared.py::test_height",
        "tests/test_shared.py::test_depth",
        "tests/test_names.py::test_the_constant_itself",
        "tests/test_signatures.py::test_the_default_of_width",
    ]
    # The project itself is as it was: the changes were made in copies.
    assert (project / "src/toy/formula.py").read_text(encoding="utf-8") == PROJECT[
        "src/toy/formula.py"
    ]


def test_the_first_run_is_made_once_for_the_parts_of_a_run(
    project: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """As the workflow does it: one command writes the first run, and each part reads it."""
    folder = tmp_path_factory.mktemp("kept")
    monkeypatch.setattr(mutation, "ROOT", project)
    monkeypatch.setattr(mutation, "TARGETS", ("src/toy",))
    assert mutation.main(["--write-first-run", str(folder / "first.json")]) == 0
    printed = capsys.readouterr()
    assert re.fullmatch(r"First run, every test once: \d+\.\d min\n", printed.err)
    assert printed.out == ""

    def another(root: Path, scratch: Path) -> mutation.FirstRun:
        raise AssertionError("the first run is made again")

    monkeypatch.setattr(mutation, "tests_by_line", another)
    command = ["--first-run", str(folder / "first.json"), "--jobs", "2"]
    for part in ("1/9", "2/9"):
        details = ["--part", part, "--details", str(folder / f"{part[0]}.json")]
        assert mutation.main([*command, *details]) == 0
        said = capsys.readouterr().err
        assert re.search(r"^The \d+ tests selected, in an unchanged copy: \d", said, re.MULTILINE)
        assert re.search(r"^The changes of 2 constants: \d+\.\d min$", said, re.MULTILINE)
    verdicts = mutation.read_verdicts([folder / "1.json", folder / "2.json"])
    names = [literal.name for literal in mutation.find_literals(*_the_formula())]
    assert {verdict.constant: verdict.text for verdict in verdicts} == {
        name: TRUTH[name] for name in (*names[0::9], *names[1::9])
    }


def _the_formula() -> tuple[str, str]:
    return PROJECT["src/toy/formula.py"], "src/toy/formula.py"


def _add_a_test(project: Path) -> None:
    (project / "tests/test_new.py").write_text("def test_new(): ...\n", encoding="utf-8")


def _change_a_test(project: Path) -> None:
    with (project / "tests/test_page.py").open("a", encoding="utf-8") as file:
        file.write("# one line more\n")


@pytest.mark.parametrize(
    ("change", "name"),
    [
        (_add_a_test, "tests/test_new.py"),
        (_change_a_test, "tests/test_page.py"),
        (lambda project: (project / "tests/test_state.py").unlink(), "tests/test_state.py"),
    ],
    ids=["a new file", "a file changed", "a file gone"],
)
def test_a_first_run_of_other_files_is_refused(
    project: Path,
    tmp_path_factory: pytest.TempPathFactory,
    change: Callable[[Path], None],
    name: str,
) -> None:
    kept = tmp_path_factory.mktemp("kept") / "first.json"
    first: mutation.FirstRun = ({}, {}, set())
    mutation.write_first_run(kept, first, mutation.made_from(project))
    assert mutation.read_first_run(kept, project) == first
    change(project)
    with pytest.raises(SystemExit, match=rf"What differs: {re.escape(name)}\. Write it again"):
        mutation.read_first_run(kept, project)


def test_a_file_that_changes_during_the_first_run_is_seen(
    project: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The run takes minutes, and what it found is of the files that it started with."""

    def meanwhile(root: Path, scratch: Path) -> mutation.FirstRun:
        _change_a_test(root)
        return {}, {}, set()

    kept = tmp_path_factory.mktemp("kept") / "first.json"
    monkeypatch.setattr(mutation, "ROOT", project)
    monkeypatch.setattr(mutation, "tests_by_line", meanwhile)
    assert mutation.main(["--write-first-run", str(kept)]) == 0
    with pytest.raises(SystemExit, match=r"What differs: tests/test_page\.py\. Write it again"):
        mutation.read_first_run(kept, project)


def test_a_first_run_of_another_installation_is_refused(
    project: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A package that is missing skips the tests that need it: they would hold nothing."""
    kept = tmp_path_factory.mktemp("kept") / "first.json"
    first: mutation.FirstRun = ({}, {}, set())
    mutation.write_first_run(kept, first, mutation.made_from(project))
    installed = list(importlib.metadata.distributions())
    old = SimpleNamespace(name="pytest", version="0.1")
    without = [one for one in installed if one.name not in ("pytest", "coverage")]
    for packages, differs in (
        (without, "the package coverage, the package pytest"),
        # Python imports the one that is first on its path.
        ([old, *installed], "the package pytest"),
        ([*installed, old], None),
    ):
        monkeypatch.setattr(importlib.metadata, "distributions", lambda found=packages: found)
        if differs is None:
            assert mutation.read_first_run(kept, project) == first
        else:
            with pytest.raises(SystemExit, match=rf"What differs: {differs}\. Write it again"):
                mutation.read_first_run(kept, project)
    monkeypatch.setattr(importlib.metadata, "distributions", lambda: installed)
    major, minor, patch = platform.python_version_tuple()
    another = f"{major}.{minor}.{patch}1"
    for name, value, differs in (
        ("python_version", another, "Python"),
        ("python_implementation", "another", "Python"),
        ("system", "another", "the system"),
        ("machine", "another", "the system"),
    ):
        with monkeypatch.context() as here:
            here.setattr(platform, name, lambda found=value: found)
            with pytest.raises(SystemExit, match=rf"What differs: {differs}\. Write it again"):
                mutation.read_first_run(kept, project)
    # Of many things that differ, five are named.
    monkeypatch.setattr(importlib.metadata, "distributions", lambda: [])
    with pytest.raises(SystemExit, match=rf"and {len({one.name for one in installed}) - 5} more"):
        mutation.read_first_run(kept, project)


def test_a_first_run_is_made_from_the_files_that_git_knows_and_the_new_ones(
    project: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """In a checkout, a report that the tool wrote beside the project is no part of it."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")

    def git(*arguments: str) -> None:
        subprocess.run(["git", *arguments], cwd=project, check=True, capture_output=True)

    def files() -> set[str]:
        return {name for name in mutation.made_from(project) if (project / name).is_file()}

    git("init", "-q")
    (project / ".gitignore").write_text("scratch/\n", encoding="utf-8")
    git("add", ".")
    known = {*PROJECT, ".gitignore"}
    assert files() == known
    new = {"conftest.py", "tests/test_new.py", "tests/new.json", "tools/plugin.py"}
    left = {"details.json", "report.md", "verdicts/1.json", "scratch/notes.py", mutation.RECORD}
    for name in new | left:
        (project / name).parent.mkdir(exist_ok=True)
        (project / name).write_text("", encoding="utf-8")
    assert files() == known | new
    git("add", mutation.RECORD)  # what ``--update`` writes is left out where git knows it too
    assert files() == known | new
    (project / "tests/test_state.py").unlink()  # git still knows it
    assert "tests/test_state.py" not in mutation.made_from(project)
    # What is copied for a change is all of it: the report is a file like any other there.
    copied = mutation.copy_project(project, tmp_path_factory.mktemp("copy"))
    assert (copied / "details.json").is_file()
    assert not (copied / "scratch").exists()


def test_one_first_run_serves_after_the_tool_has_written_in_the_project(project: Path) -> None:
    first: mutation.FirstRun = ({}, {}, set())
    kept = project / "tests/first.json"
    for _ in range(2):  # the second time over the first
        mutation.write_first_run(kept, first, mutation.made_from(project))
        assert mutation.read_first_run(kept, project) == first
    # ``--update`` for one file, and then a run for another.
    mutation.write_record(project / mutation.RECORD, {}, {"src/toy/formula.py": len(TRUTH)})
    assert mutation.read_first_run(kept, project) == first
    shutil.copy(kept, project / "tests/another.json")
    with pytest.raises(SystemExit, match=r"What differs: tests/another\.json\. Write it again"):
        mutation.read_first_run(kept, project)


def test_what_a_first_run_found_is_written_in_a_compact_form(
    tmp_path: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    ran = {f"test:tests/t.py::test_a[{case}]" for case in ("x", "\u00e9", "::", "")}
    lines: mutation.Lines = {
        "src/toy/a.py": {3: set(ran), 12: set(ran), 1: {"collect:tests/t.py", "shared:"}},
        "src/toy/empty.py": {},
    }
    first: mutation.FirstRun = (lines, {"tests/t.py::test_a[x]": 0.1 + 0.2}, {"tests/t.py::b"})
    kept = tmp_path_factory.mktemp("kept") / "first.json"
    mutation.write_first_run(kept, first, mutation.made_from(tmp_path))
    assert mutation.read_first_run(kept, tmp_path) == first
    # The two lines that the same tests run have one set between them.
    assert len(json.loads(kept.read_text(encoding="utf-8"))["sets"]) == 2


@pytest.mark.parametrize(
    ("said", "every", "trusted"),
    [
        # Two runs that end at the test that notices.
        ((A_TEST, A_TEST), 10.0, 10.0),
        # The larger change ends early. At the smaller one the two tests pass that are not of
        # the reference data (43 s), and one of the reference data ends the run.
        ((A_TEST, REFERENCE_DATA), 5.0 + 43.0 + 5.0, 10.0),
        ((REFERENCE_DATA, REFERENCE_DATA), 43.0 + 5.0 + 43.0 + 5.0, 10.0),
        # Every test passes (643 s), and a run that trusts the record does not try that again.
        ((A_TEST, NONE), 5.0 + 643.0, 5.0),
        ((REFERENCE_DATA, NONE), 43.0 + 5.0 + 643.0, 5.0),
        ((NONE, NOT_TRIED), 643.0, 0.0),
    ],
)
def test_the_work_of_a_constant_is_told_from_what_the_record_says_of_it(
    said: tuple[str, str], every: float, trusted: float
) -> None:
    seconds = {
        "tests/test_a.py::test_x": 3.0,
        "tests/test_a.py::test_y[\u00e9]": 15.0,
        "tests/test_a.py::test_y[\u00fc]": 25.0,
        "tests/test_reference.py::test_z": 100.0,
        "tests/test_page.py::test_shown": 500.0,
    }
    # As pytest is given a test with such cases: by its name, for all of them.
    tests = ["tests/test_a.py::test_x", "tests/test_a.py::test_y", *[*seconds][3:]]
    reference = {"tests/test_reference.py", "tests/test_page.py::test_shown"}
    costs = mutation._costs(seconds)
    assert mutation.work_of(tests, reference, costs, said) == every
    assert mutation.work_of(tests, reference, costs, said, trusted=True) == trusted


def _a_minute_for_each_test(project: Path, scratch: Path) -> mutation.FirstRun:
    lines, seconds, stored = mutation.first_run(project, scratch, progress=False)
    return lines, dict.fromkeys(seconds, 60.0), stored


#: Three constants of the project. ``_SCALE`` and ``area`` have two tests, one of them of the
#: reference data, and ``volume`` has one.
THREE = ("_SCALE: 2.5", "area: 0.5", "volume: 4.0")


def _the_three() -> list[Literal]:
    return [one for one in mutation.find_literals(*_the_formula()) if one.name in THREE]


def test_a_run_has_the_parts_that_the_time_of_its_tests_asks_for(
    project: Path, tmp_path_factory: pytest.TempPathFactory, capsys: pytest.CaptureFixture[str]
) -> None:
    file = "src/toy/formula.py"
    first = _a_minute_for_each_test(project, tmp_path_factory.mktemp("scratch"))
    record, judged = {file: TRUTH}, {file: len(TRUTH)}

    # Each change by what the record says of it: of ``area``, that its first test passes at
    # both sizes and the reference data fail, so 2 x (60 + 5) s; of ``_SCALE``, that the first
    # test fails at 10 % and passes at 1 %, so 5 + (60 + 5) s; of ``volume``, that its one test
    # passes, so 60 s. Together 260 s.
    for minutes, parts in ((1, 5), (2, 3), (4, 2), (5, 1), (1000, 1)):
        assert mutation.parts_of(minutes, project, _the_three(), first, record, judged) == parts
        assert capsys.readouterr().err == f"The tests of 3 constants: 4 min, in {parts} parts\n"
    # Where a run that trusts the record has no change to try, it has a part nevertheless.
    unseen = {file: dict.fromkeys(THREE, "10 %: none, 1 %: not tried")}
    nothing = mutation.parts_of(1, project, _the_three(), first, unseen, {file: 3}, trusted=True)
    assert nothing == 1
    # GitHub starts 256 jobs for one matrix, and no more.
    lines, seconds, stored = first
    slow = lines, dict.fromkeys(seconds, 6000.0), stored
    assert mutation.parts_of(1, project, _the_three(), slow, record, judged) == 256


@pytest.mark.parametrize("trusted", [False, True])
@pytest.mark.parametrize(
    ("listed", "judged", "new", "parts"),
    [
        # The record knows three, and lists none: they are held. Two runs that end early for
        # each, 30 s in all.
        ({}, {"src/toy/formula.py": 3}, 0, 1),
        # It does not know the file. Nothing says that a test notices a change of them: the
        # tests of ``_SCALE`` and ``area`` then take 60 + 5 s and 120 s, and that of ``volume``
        # 60 + 5 s and 60 s. Together 495 s.
        ({}, {}, 3, 9),
        # It knows two, and there are three. The new one is taken to be one of those whose
        # tests take longest: 185 s, and 10 s for each of the others.
        ({}, {"src/toy/formula.py": 2}, 1, 4),
        # It knows three, and one that it lists is no longer there: it has another value now.
        ({"area: 0.4": "10 %: none, 1 %: not tried"}, {"src/toy/formula.py": 3}, 1, 4),
        # It knows four, and one that was held is gone.
        ({}, {"src/toy/formula.py": 4}, 0, 1),
    ],
    ids=["held", "a new file", "a new constant", "another value", "one fewer"],
)
def test_a_constant_that_no_run_has_judged_counts_as_what_takes_longest(
    project: Path,
    tmp_path_factory: pytest.TempPathFactory,
    capsys: pytest.CaptureFixture[str],
    listed: dict[str, str],
    judged: dict[str, int],
    new: int,
    parts: int,
    trusted: bool,
) -> None:
    """The record lists what is not held: a constant that is not in it is held, or is new.

    Counted as held, a new file of charts had one part, which no job could end.
    """
    first = _a_minute_for_each_test(project, tmp_path_factory.mktemp("scratch"))
    record = {"src/toy/formula.py": listed}
    literals = _the_three()
    assert mutation.parts_of(1, project, literals, first, record, judged, trusted=trusted) == parts
    said = f", {new} of them not in the record yet:" if new else ":"
    assert capsys.readouterr().err.startswith(f"The tests of 3 constants{said}")


def test_the_parts_are_those_of_the_run_that_is_asked_for(
    project: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    file, more = "src/toy/formula.py", "src/toy/more.py"
    table = [number + 0.5 for number in range(100)]
    (project / more).write_text(f"TABLE = {table}\n", encoding="utf-8")
    scratch = tmp_path_factory.mktemp("scratch")
    kept = scratch / "first.json"
    monkeypatch.setattr(mutation, "ROOT", project)
    monkeypatch.setattr(mutation, "TARGETS", ("src/toy",))
    mutation.write_record(project / mutation.RECORD, {file: TRUTH}, {file: len(TRUTH)})
    first = _a_minute_for_each_test(project, scratch)
    mutation.write_first_run(kept, first, mutation.made_from(project))

    def parts(*options: str) -> int:
        assert mutation.main(["--first-run", str(kept), "--parts-of", "1", *options]) == 0
        numbers = json.loads(capsys.readouterr().out)
        assert numbers == [*range(1, len(numbers) + 1)]
        return len(numbers)

    # A run that trusts the record tries the 18 changes that it says a test or the reference
    # data notice, 5 s for each.
    assert parts("--only", "formula", "--trust-record") == 2
    every = parts("--only", "formula")
    assert every > 2
    # The other file has a hundred constants, which the record does not know and no test runs:
    # 5 s for each.
    assert parts() - every in (8, 9)
    # With a record that knows them, they are held: 10 s for each.
    known = {file: len(TRUTH), more: 100}
    mutation.write_record(project / mutation.RECORD, {file: TRUTH}, known)
    assert parts() - every in (16, 17)


def test_a_run_refuses_what_it_cannot_do_before_it_runs_a_test(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def started(root: Path, scratch: Path) -> mutation.FirstRun:
        raise AssertionError("the tests are run")

    monkeypatch.setattr(mutation, "ROOT", project)
    monkeypatch.setattr(mutation, "TARGETS", ("src/toy",))
    monkeypatch.setattr(mutation, "tests_by_line", started)
    for wrong, said in (
        (["--write-first-run", "a.json", "--only", "gas.py"], "no constant is in a file with gas"),
        (["--write-first-run", "a.json", "--first-run", "b.json"], "not allowed with argument"),
        (["--parts-of", "0", "--first-run", "b.json"], "'0' is not a number of minutes"),
        (["--parts-of", "120"], "name it with --first-run"),
        (["--write-first-run", "none/a.json"], "there is no directory none for a.json"),
        (["--details", "none/a.json"], "there is no directory none for a.json"),
        (["--summary", "none/a.md"], "there is no directory none for a.md"),
        (["--write-first-run", "a.json", "--check"], "it does not go with --check"),
        (["--write-first-run", "a.json", "--update"], "it does not go with --update"),
        (["--write-first-run", "a.json", "--details", "c.json"], "not go with --details"),
        (["--first-run", "b.json", "--parts-of", "9", "--summary", "c.md"], "--summary"),
    ):
        with pytest.raises(SystemExit) as refused:
            mutation.main(wrong)
        assert refused.value.code == 2
        assert said in capsys.readouterr().err


def test_the_constants_whose_tests_take_longest_go_first(
    project: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One of them at the end of a run would leave the other copies without work."""
    literals = mutation.find_literals(*_the_formula())
    scratch = tmp_path_factory.mktemp("scratch")
    lines, seconds, stored = mutation.first_run(project, scratch, progress=False)
    # As if one of the two tests of ``area`` took a minute, each of the two of the page 20 s,
    # and the others no time.
    slow = {"tests/test_formula.py::test_area_to_five_per_cent": 60.0}
    slow |= {test: 20.0 for test in seconds if test.startswith("tests/test_page.py")}
    tried: list[str] = []

    def judge(tree: object, literal: Literal, *_: object, **__: object) -> Verdict:
        tried.append(literal.name)
        return Verdict(literal.path, literal.name, literal.line, (A_TEST, A_TEST))

    monkeypatch.setattr(mutation, "judge", judge)
    first = lines, {test: slow.get(test, 0.0) for test in seconds}, stored
    verdicts = mutation.run(project, literals, jobs=1, progress=False, first=first)
    # Every test can ask for the fixture that runs ``depth``. The page shows ``girth`` once
    # and ``span`` in both its tests.
    names = [literal.name for literal in literals]
    longest = ["depth: 5.0", "_SCALE: 2.5", "area: 0.5", "span: 12.0", "girth: 11.0"]
    assert tried == [*longest, *(name for name in names if name not in longest)]
    assert [verdict.constant for verdict in verdicts] == names  # in the order of the source


def test_a_test_that_counts_work_is_not_a_test_of_a_change(
    project: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """The run that says what runs each line leaves it out, and keeps the rest of its file."""
    lines, seconds, _ = mutation.tests_by_line(project, tmp_path_factory.mktemp("scratch"))
    said = {
        context
        for by_line in lines.values()
        for contexts in by_line.values()
        for context in contexts
    }
    counting = "tests/test_budget.py::test_the_work_is_within_its_budget"
    other = "tests/test_budget.py::test_effort_is_positive"
    assert other in seconds
    assert f"test:{other}" in said
    assert counting not in seconds
    assert f"test:{counting}" not in said


def test_a_run_that_trusts_the_record_tries_only_what_can_have_got_worse(project: Path) -> None:
    file = "src/toy/formula.py"
    literals = mutation.find_literals(PROJECT[file], file)
    record = {
        file: {
            # Less than the tests do: what the record says no test notices is not tried, and
            # what it says only the reference data notice is tried on those tests alone.
            "_SCALE: 2.5": "10 %: reference data, 1 %: none",
            "length: 3.0": "10 %: none, 1 %: not tried",
            # As the tests do: the tests against the reference data are run, and no other.
            "area: 0.5": "10 %: reference data, 1 %: reference data",
            # As the tests do, where the test compares with a stored output.
            "girth: 11.0": "10 %: reference data, 1 %: reference data",
            "span: 12.0": "10 %: a test, 1 %: reference data",
            "reach: 13.0": "10 %: reference data, 1 %: reference data",
            "breadth: 14.0": "10 %: reference data, 1 %: reference data",
            # More than the tests do: found out.
            "never_run: 7.0": "10 %: reference data, 1 %: reference data",
            "weight: 6.0": "10 %: a test, 1 %: reference data",
            # The same, where the only test that would fail is one that counts work.
            "effort: 15.0": "10 %: a test, 1 %: none",
            "_UNUSED: 9.0": "10 %: none, 1 %: not tried",
            "height: 8.0": "10 %: a test, 1 %: none",
            "depth: 5.0": "10 %: a test, 1 %: none",
            "_PINNED: 1.25": "10 %: a test, 1 %: none",
            "thickness: 2.0": "10 %: none, 1 %: not tried",
            "width: 1.5": "10 %: a test, 1 %: none",
        }
        # "volume: 4.0" is not listed, which says that a test holds it at both sizes.
    }
    verdicts = mutation.run(project, literals, jobs=3, progress=False, trusted=record)
    assert {verdict.constant: verdict.text for verdict in verdicts} == {
        **TRUTH,
        "_SCALE: 2.5": "10 %: reference data, 1 %: none",
        "length: 3.0": "10 %: none, 1 %: not tried",
    }
    existing = {file: [literal.name for literal in literals]}
    worse, better = mutation.compare(verdicts, record, existing)
    assert [text.partition(": 10 %")[0] for text in worse] == [
        f"{file}: volume: 4.0",
        f"{file}: never_run: 7.0",
        f"{file}: weight: 6.0",
        f"{file}: effort: 15.0",
    ]
    assert better == []


def test_sessions_side_by_side_do_not_share_a_temporary_folder(tmp_path: Path) -> None:
    """Of two that clean up one folder at once, one can end with an error (pytest #15435)."""
    said = []
    for name in ("copy-0", "copy-1"):
        tree = tmp_path / name
        (tree / "src").mkdir(parents=True)
        (tree / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        (tree / "test_toy.py").write_text(
            "from pathlib import Path\n"
            "def test_toy(tmp_path_factory):\n"
            "    folder = tmp_path_factory.getbasetemp()\n"
            "    Path('said.txt').write_text(str(folder), encoding='utf-8')\n",
            encoding="utf-8",
        )
        assert mutation.fails(tree, ["test_toy.py"], 60.0) is None
        said.append(Path((tree / "said.txt").read_text(encoding="utf-8")))
    # Each is beside its copy: a test that looks through the project does not find it there.
    assert [folder.parent for folder in said] == [tmp_path.resolve()] * 2
    assert len(set(said)) == 2
    assert not any(folder.is_relative_to(tmp_path.resolve() / "copy-0") for folder in said)


def test_the_first_run_has_its_temporary_files_with_what_it_finds(
    project: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not beside the project, where they would stay."""
    commands: list[list[str]] = []
    run = subprocess.run

    def noted(command: list[str], **options: object) -> object:
        commands.append([str(part) for part in command])
        return run(command, **options)  # type: ignore[call-overload]

    monkeypatch.setattr(subprocess, "run", noted)
    scratch = tmp_path_factory.mktemp("scratch")
    mutation.tests_by_line(project, scratch)
    (command,) = [one for one in commands if "pytest" in one]
    assert command[command.index("--basetemp") + 1] == str(scratch / "temporary")


#: Ends a session of pytest with ``CODE`` and names no test, the first ``TIMES`` times that it
#: is asked to with one version of the module. In the project itself it does nothing.
ENDS_BADLY = textwrap.dedent(
    """\
    import hashlib
    from pathlib import Path

    import pytest


    def pytest_sessionfinish():
        if not Path.cwd().name.startswith("copy"):
            return
        module = Path("src/toy/formula.py").read_bytes()
        ends = Path(hashlib.sha256(module).hexdigest())  # a file with a byte for each of them
        ended = len(ends.read_bytes()) if ends.exists() else 0
        if ended < TIMES:
            ends.write_bytes(b"x" * (ended + 1))
            pytest.exit("said when the tests had ended", returncode=CODE)
    """
)


def _ends_badly(tree: Path, code: int, times: int, test: str = "pass") -> None:
    """One test in ``tree``, and a session that ends with an error after it."""
    for name, content in {
        "src/toy/formula.py": "",
        "pytest.ini": "[pytest]\n",
        "test_toy.py": f"def test_toy(): {test}\n",
        "conftest.py": ENDS_BADLY.replace("CODE", str(code)).replace("TIMES", str(times)),
    }.items():
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        (tree / name).write_text(content, encoding="utf-8")


@pytest.mark.parametrize("code", [1, 2])
@pytest.mark.parametrize(
    ("test", "first_to_fail"), [("pass", None), ("assert False", "test_toy.py::test_toy")]
)
def test_a_session_that_names_no_test_is_run_again(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    code: int,
    test: str,
    first_to_fail: str | None,
) -> None:
    """pytest ends with 1 after its tests have passed when its own code raises an error."""
    _ends_badly(tmp_path / "copy", code, 1, test)
    assert mutation.fails(tmp_path / "copy", ["test_toy.py"], 60.0) == first_to_fail
    said = capsys.readouterr().err
    assert said.count("The tests are run again, because") == 1
    assert f"because pytest ended with {code} and named no test:\n" in said
    assert "said when the tests had ended" in said


@pytest.mark.parametrize("code", [1, 2])
def test_a_session_that_names_no_test_twice_is_an_error_of_the_tool(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], code: int
) -> None:
    """Whether a test notices the change is not known, so nothing is said of it."""
    _ends_badly(tmp_path / "copy", code, 2)
    with pytest.raises(RuntimeError) as raised:
        mutation.fails(tmp_path / "copy", ["test_toy.py"], 60.0)
    said = str(raised.value)
    assert said.startswith(f"Run again, pytest ended with {code} and named no test:\n")
    assert "said when the tests had ended" in said
    assert capsys.readouterr().err.count("The tests are run again, because") == 1


def test_a_verdict_does_not_come_from_a_session_that_names_no_test(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every change is tried in a session that ends with an error, and then in one that does not."""
    file = "src/toy/formula.py"
    names = ("volume: 4.0", "height: 8.0", "girth: 11.0")
    literals = [one for one in mutation.find_literals(PROJECT[file], file) if one.name in names]
    ends_badly = ENDS_BADLY.replace("CODE", "1").replace("TIMES", "1")
    with (project / "tests/conftest.py").open("a", encoding="utf-8") as conftest:
        conftest.write(f"\n\n{ends_badly}")
    verdicts = mutation.run(project, literals, jobs=2, progress=False)
    assert {verdict.constant: verdict.text for verdict in verdicts} == {
        name: TRUTH[name] for name in names
    }
    # The unchanged copy, one change of ``volume`` and two of each of the others.
    assert capsys.readouterr().err.count("The tests are run again, because") == 6


@pytest.mark.parametrize(("size", "changed"), [("10 %", "8.8"), ("1 %", "8.08")])
def test_the_tool_says_with_which_change_pytest_names_no_test(
    project: Path, monkeypatch: pytest.MonkeyPatch, size: str, changed: str
) -> None:
    file = "src/toy/formula.py"
    literals = [
        one for one in mutation.find_literals(PROJECT[file], file) if one.name == "height: 8.0"
    ]
    really_fails = mutation.fails

    def fails_with_an_error(tree: Path, tests: Sequence[str], timeout: float) -> str | None:
        if f"return {changed} * x" in (tree / file).read_text(encoding="utf-8"):
            raise RuntimeError("Run again, pytest ended with 1 and named no test")
        return really_fails(tree, tests, timeout)

    monkeypatch.setattr(mutation, "fails", fails_with_an_error)
    with pytest.raises(RuntimeError, match="Run again") as raised:
        mutation.run(project, literals, jobs=1, progress=False)
    assert raised.value.__notes__ == [f"The change: {file}: height: 8.0, {size}."]


def test_tests_that_gave_no_result_are_run_again_alone(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The copies work together, and the limit comes from a run alone: slow is not a verdict."""
    file = "src/toy/formula.py"
    literals = mutation.find_literals(PROJECT[file], file)
    really_fails = mutation.fails
    slow = itertools.count()

    def fails_when_the_machine_is_busy(
        tree: Path, tests: Sequence[str], timeout: float
    ) -> str | None:
        changed = (tree / file).read_text(encoding="utf-8") != PROJECT[file]
        if tests and changed and next(slow) < 6:
            return f"{mutation.NO_RESULT} {timeout:.0f} s"
        return really_fails(tree, tests, timeout)

    monkeypatch.setattr(mutation, "fails", fails_when_the_machine_is_busy)
    verdicts = mutation.run(project, literals, jobs=3, progress=False)
    assert next(slow) > 6  # the first six runs of tests on a change gave no result
    assert {verdict.constant: verdict.text for verdict in verdicts} == TRUTH
    assert not any(verdict.unfinished for verdict in verdicts)


def test_tests_that_do_not_end_twice_count_as_a_test_that_notices(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = "src/toy/formula.py"
    literals = mutation.find_literals(PROJECT[file], file)
    really_fails = mutation.fails
    tried: list[float] = []

    def fails_unless_it_loops(tree: Path, tests: Sequence[str], timeout: float) -> str | None:
        # As if 4.4 in place of 4.0 kept ``volume`` from returning.
        if tests and "return 4.4 * x" in (tree / file).read_text(encoding="utf-8"):
            tried.append(timeout)
            return f"{mutation.NO_RESULT} {timeout:.0f} s"
        return really_fails(tree, tests, timeout)

    monkeypatch.setattr(mutation, "fails", fails_unless_it_loops)
    verdicts = mutation.run(project, literals, jobs=3, progress=False)
    assert len(tried) == 2  # with the other copies at work, and alone
    assert {verdict.constant: verdict.text for verdict in verdicts} == {
        **TRUTH,
        "volume: 4.0": "10 %: a test, 1 %: none",
    }
    assert [verdict.constant for verdict in verdicts if verdict.unfinished] == ["volume: 4.0"]


def test_the_report_names_the_changes_whose_tests_did_not_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "src/toy").mkdir(parents=True)
    (tmp_path / "tests").mkdir()
    (tmp_path / FILE).write_text(SOURCE, encoding="utf-8")
    monkeypatch.setattr(mutation, "ROOT", tmp_path)
    monkeypatch.setattr(mutation, "TARGETS", ("src/toy",))
    details = tmp_path / "details.json"
    line = _literals()["formula: 10.0"].line
    ended = Verdict(FILE, "formula: 0.83", line, (A_TEST, A_TEST), ("tests/t.py::test_a",) * 2)
    did_not = Verdict(FILE, "formula: 10.0", line, (A_TEST, NONE), ("no result in 60 s", None))
    assert (ended.unfinished, did_not.unfinished) == (False, True)

    mutation.write_verdicts(details, [ended])
    assert mutation.main(["--from", str(details)]) == 0
    assert "did not end" not in capsys.readouterr().out
    mutation.write_verdicts(details, [ended, did_not])
    assert mutation.main(["--from", str(details)]) == 0
    printed = capsys.readouterr().out
    assert "### The tests did not end: 1" in printed
    assert "- `src/toy/a.py: formula: 10.0`" in printed


def test_every_test_finds_what_the_selection_does_not_see(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    literals = mutation.find_literals(PROJECT["src/toy/formula.py"], "src/toy/formula.py")
    verdicts = mutation.run(project, literals, jobs=3, progress=False, every_test=True)
    assert {verdict.constant: verdict.text for verdict in verdicts} == {
        **TRUTH,
        "thickness: 2.0": "10 %: a test, 1 %: none",
    }
    # A test that cannot pass in a copy of the project is left out, and said to be.
    said = capsys.readouterr().err
    assert f"left out: {NOT_IN_A_COPY}::test_the_project_is_where_it_was_written" in said


VERIFICATION = Path(__file__).parents[1] / "docs" / "verification.md"


@pytest.mark.skipif(not VERIFICATION.is_file(), reason="no docs folder")
def test_the_table_of_the_verification_page_adds_up() -> None:
    """*Constants that the tests hold*: rows of modules, a subtotal of each group, and All.

    The four ways of being held share out the constants of a row, a subtotal is the sum of
    the modules above it, and All is the sum of the subtotals and the count of the text.
    """
    text = VERIFICATION.read_text(encoding="utf-8")
    section = text.split("## Constants that the tests hold", 1)[1]
    rows = [line for line in section.splitlines() if line.startswith("| ")][1:]
    assert rows, "the table is not where the test looks for it"
    modules: list[list[int]] = []
    subtotals: list[list[int]] = []
    for row in rows:
        name, *cells = [cell.strip() for cell in row.strip("|").split("|")]
        numbers = [int(cell.replace(",", "")) for cell in cells]
        assert len(numbers) == 5, row
        assert numbers[0] == sum(numbers[1:]), row
        if name == "**All**":
            assert numbers == [sum(column) for column in zip(*subtotals, strict=True)]
            assert f"{numbers[0]:,} in all" in section
            break
        if name.startswith("**"):
            assert modules, row
            assert numbers == [sum(column) for column in zip(*modules, strict=True)], row
            subtotals.append(numbers)
            modules = []
        else:
            modules.append(numbers)
    else:
        pytest.fail("the table has no row of All")
    assert len(subtotals) == 2
