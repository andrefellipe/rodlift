"""Mutation testing of the constants of the fluid properties and of the flow correlations.

A published correlation is a formula and its constants, and a constant that is wrong by one
part in a hundred gives a result that still looks right. This tool asks of every constant
of ``rodlift.pvt`` and ``rodlift.flow.correlations`` whether a test would notice. It changes
one constant at a time, by 10 % and then by 1 %, runs the tests that can notice it, and
records which kind of test fails:

* ``a test``: a test that uses neither the reference data nor a stored output of the library
  (a published example, an identity, a property, a comparison with another package);
* ``reference data``: only a test that says that a number is what it was. That is a test
  against the files of ``tests/reference``, or one that compares what the library gives with
  what it gave before: the output that a page of the guide shows, a recorded conversation.
  Such a test has the marker ``stored_output``, or is an example of a docstring, and notices
  every constant that its output passes through, whether the value is the published one or
  not;
* ``none``: every test passes with the constant changed. The smaller change is then
  ``not tried``.

A test that counts the work of a calculation against a budget is not run on a change: it
has the marker ``work_budget``. A count says nothing of the value of a constant, and a
change moves it by chance: the same change took a traverse past its budget on macOS and
not on Linux.

The tests that can notice a constant are those that run it, those that use a value which
their file or a fixture computed with it, those of a file that reads it by its name and,
for a default, those of a file that reads signatures (``tests_of``). The first run of the
tool is one of all the tests with the plugin
``mutation_contexts``, which says what runs each line. ``--every-test`` runs every test on
every change, whatever the selection says: it is slow, and it is how the selection is checked.

The constants that are not held by ``a test`` at both sizes are listed in
``tests/mutation_record.json``, with the number of constants that each file had. ``--check``
fails when a constant is held less well than that file says, and ``--update`` writes the file
again::

    uv run --group crosscheck python tests/mutation.py --only pvt/gas.py --check
    uv run --group crosscheck python tests/mutation.py --only pvt/gas.py --update

A constant that the record lists cannot be held less well than "no test notices it", so a
run that only looks for what got worse can leave those changes out: ``--trust-record``.

A run can be made in parts, each on a machine of its own (``--part 2/4``), and their verdicts
are read together (``--details``, ``--from``). The first run is the same for all of them:
``--write-first-run`` makes it alone and writes what it found to a file, and ``--first-run``
reads that file in its place. The file says what it was made from, and is refused where the
project, Python, a package or the system is another. ``--parts-of 120`` prints the numbers of
the parts that a run needs for the tests of each to take about 120 minutes, one after the
other: the jobs of the workflow. It counts with the times of the first run and with what the
record says of each change, because a constant whose change no test notices takes all its
tests, and one that a test notices only a few (``work_of``). A constant that no run has
judged yet counts as one that takes them all.

The numbers of the package are never changed where they are: every change is made in a copy
of the project, in a temporary directory. *Tests* in ``CONTRIBUTING.md`` says when to run it.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import hashlib
import importlib.metadata
import importlib.util
import json
import math
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
from queue import Queue

import coverage

import mutation_contexts

ROOT = Path(__file__).resolve().parent.parent
SOURCE = "src"  # the directory of the package, relative to the root of the project
TARGETS = ("src/rodlift/pvt", "src/rodlift/flow/correlations")
RECORD = "tests/mutation_record.json"
REFERENCE_MODULE = "refdata"  # a test file that imports it is a test against the reference data

#: The sizes of the change, largest first: the name in the record and the factor.
CHANGES: tuple[tuple[str, float], ...] = (("10 %", 1.10), ("1 %", 1.01))

A_TEST = "a test"
REFERENCE_DATA = "reference data"
NONE = "none"
NOT_TRIED = "not tried"
NO_RESULT = "no result in"  # in place of the first failing test: the tests did not end
_RANK = {A_TEST: 0, REFERENCE_DATA: 1, NONE: 2, NOT_TRIED: 2}  # how well it is held, best first

Record = dict[str, dict[str, str]]  # file -> constant -> the outcome of each change
Lines = dict[str, dict[int, set[str]]]  # file -> line -> what runs it (see mutation_contexts)
#: What the first run finds (``tests_by_line``): what runs each line, the time of each test,
#: and the tests that compare with a stored output.
FirstRun = tuple[Lines, dict[str, float], set[str]]


# --------------------------------------------------------------------------- #
# The constants, and the statements that read them
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Literal:
    """One number written in the source, and where it is."""

    path: str  # the file, relative to the root of the project
    scope: str  # the function, or the name that a table is assigned to
    value: float
    occurrence: int  # 0 for the first literal of this value in the scope, 1 for the second
    line: int
    start: int  # of the literal in its line, in bytes of UTF-8
    end: int
    lines: tuple[int, ...]  # the lines that run it; empty when it runs at import
    names: tuple[str, ...] = ()  # at import: the names that its statement gives to the value
    attributes: tuple[str, ...] = ()  # ... and, in the body of a class, the attributes
    in_signature: bool = False  # a default of a function: its signature shows the value

    @property
    def name(self) -> str:
        """The name in the record: it does not change when lines are added above."""
        again = f" ({self.occurrence + 1})" if self.occurrence else ""
        return f"{self.scope}: {self.value!r}{again}"


@dataclass(frozen=True)
class Statement:
    """What one statement reads, and what it names when it runs at import."""

    lines: tuple[int, ...]  # its own lines; empty when it runs at import
    reads: frozenset[str]  # the names and the attributes in it
    binds: frozenset[str]  # at import: the names that it assigns, defines or imports
    in_class: bool = False  # at import, in the body of a class: the names are attributes
    through: frozenset[str] = frozenset()  # what it reads as an attribute: ``pipe.roughness``
    keeps: frozenset[str] = frozenset()  # in a function: the names that the function stores into


def _annotations(statement: ast.stmt) -> Iterator[ast.expr]:
    """The annotations of a statement: of its target, or of its arguments and its result."""
    if isinstance(statement, ast.AnnAssign):
        yield statement.annotation
    if isinstance(statement, ast.FunctionDef | ast.AsyncFunctionDef):
        given = statement.args
        named = (*given.posonlyargs, *given.args, *given.kwonlyargs, given.vararg, given.kwarg)
        for argument in named:
            if argument is not None and argument.annotation is not None:
                yield argument.annotation
        if statement.returns is not None:
            yield statement.returns


def _own(statement: ast.stmt) -> Iterator[ast.AST]:
    """The nodes of a statement that are not in a statement inside it, nor in an annotation.

    An annotation says a type and passes no value on: ``def rate(fluid: BlackOil)`` does not
    read what ``BlackOil`` holds, and neither do those who call ``rate``.
    """
    apart = {id(annotation) for annotation in _annotations(statement)}
    pending = list(ast.iter_child_nodes(statement))
    while pending:
        node = pending.pop()
        if not isinstance(node, ast.stmt) and id(node) not in apart:
            yield node
            pending.extend(ast.iter_child_nodes(node))


def _header(statement: ast.stmt, line: int) -> tuple[int, ...]:
    """The lines of a statement without those of the statements inside it."""
    last = statement.end_lineno or statement.lineno
    body = getattr(statement, "body", None)
    if isinstance(body, list) and body and isinstance(body[0], ast.stmt):
        last = body[0].lineno - 1
    return tuple(range(min(statement.lineno, line), max(last, line) + 1))


def _kept(function: ast.FunctionDef | ast.AsyncFunctionDef) -> frozenset[str]:
    """The names that a function stores into, or declares global: where it can keep a value.

    ``_ENTRIES[name] = entry`` and ``table.flags = ...`` put a value into ``_ENTRIES`` and
    ``table``, which are there for the next call when they are names of the module. A plain
    assignment to a name makes a variable of the function, unless the name is declared
    ``global``.
    """
    kept: set[str] = set()
    for node in ast.walk(function):
        if isinstance(node, ast.Global):
            kept |= set(node.names)
        elif isinstance(node, ast.Subscript | ast.Attribute) and isinstance(node.ctx, ast.Store):
            base: ast.expr = node
            while isinstance(base, ast.Subscript | ast.Attribute):
                base = base.value
            if isinstance(base, ast.Name):
                kept.add(base.id)
    return frozenset(kept)


def _bound(statement: ast.stmt) -> frozenset[str]:
    """The names that a statement assigns, defines or imports."""
    targets: list[ast.expr] = []
    if isinstance(statement, ast.Assign):
        targets = statement.targets
    elif isinstance(statement, ast.AnnAssign | ast.AugAssign | ast.For | ast.AsyncFor):
        targets = [statement.target]
    elif isinstance(statement, ast.With | ast.AsyncWith):
        targets = [item.optional_vars for item in statement.items if item.optional_vars]
    bound: set[str] = set()
    for target in targets:
        for node in ast.walk(target):
            # ``table[0] = ...`` and ``table.flags = ...`` put the value into ``table``.
            base = node
            while isinstance(base, ast.Subscript | ast.Attribute):
                base = base.value
            if isinstance(base, ast.Name):
                bound.add(base.id)
    if isinstance(statement, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
        bound.add(statement.name)
    if isinstance(statement, ast.ImportFrom):
        bound |= {alias.asname or alias.name for alias in statement.names}
    return frozenset(bound)


class _Module(ast.NodeVisitor):
    """The literals and the statements of one module."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.names: list[str] = []  # the classes and functions around the node
        self.classes: list[str] = []  # the classes around a statement that runs at import
        self.statements: list[ast.stmt] = []
        self.signatures: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
        self.bodies = 0  # how many function bodies are around the node
        self.kept: list[frozenset[str]] = []  # what each function around the node stores into
        self.whole: set[int] = set()  # the whole numbers that are numbers of a table
        self.literals: list[Literal] = []
        self.index: list[Statement] = []

    def visit(self, node: ast.AST) -> None:
        if not isinstance(node, ast.stmt):
            super().visit(node)
            return
        through = {inner.attr for inner in _own(node) if isinstance(inner, ast.Attribute)}
        reads = through | {inner.id for inner in _own(node) if isinstance(inner, ast.Name)}
        at_import = self.bodies == 0
        binds = _bound(node) if at_import else frozenset()
        lines = () if at_import else _header(node, node.lineno)
        in_class = at_import and bool(self.classes) and not isinstance(node, ast.ClassDef)
        if isinstance(node, ast.ImportFrom):
            # Each name of another module, under its name here: one name does not carry
            # the value of another that the same statement imports.
            for alias in node.names:
                here = frozenset({alias.asname or alias.name}) if at_import else frozenset()
                self.index.append(Statement(lines, frozenset({alias.name}), here, in_class))
        else:
            # In the body of a class, a bare name can be an attribute of that class.
            reads -= binds
            attributes = frozenset(reads if in_class else through)
            keeps = frozenset().union(*self.kept)
            self.index.append(
                Statement(lines, frozenset(reads), binds, in_class, attributes, keeps)
            )
        self.statements.append(node)
        super().visit(node)
        self.statements.pop()

    def _function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        # Decorators, defaults and annotations run where the function is defined.
        self.signatures.append(node)
        for part in (*node.decorator_list, node.args, node.returns):
            if part is not None:
                self.visit(part)
        self.signatures.pop()
        self.names.append(node.name)
        self.bodies += 1
        self.kept.append(_kept(node))
        for statement in node.body:
            self.visit(statement)
        self.kept.pop()
        self.bodies -= 1
        self.names.pop()

    visit_FunctionDef = _function
    visit_AsyncFunctionDef = _function

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.names.append(node.name)
        if self.bodies == 0:
            self.classes.append(node.name)
        self.generic_visit(node)
        if self.bodies == 0:
            self.classes.pop()
        self.names.pop()

    def _sequence(self, node: ast.List | ast.Tuple) -> None:
        # ``(810.2, 818.7, 828, 837.8)``: the third number is one of the table as well. At
        # import a sequence of whole numbers is a table too; in a function it is a shape or
        # a set of indices. In ``_BUBBLE, _SLUG = 1, 2`` each number has a name of its own:
        # the two are labels and not a table.
        numbers = [item.operand if isinstance(item, ast.UnaryOp) else item for item in node.elts]
        constants = [number for number in numbers if isinstance(number, ast.Constant)]
        whole = [constant for constant in constants if type(constant.value) is int]
        table = len(constants) > len(whole) or (self.bodies == 0 and len(whole) > 1)
        if table and not self._unpacked(node):
            self.whole |= {id(constant) for constant in whole}
        self.generic_visit(node)

    def _unpacked(self, node: ast.AST) -> bool:
        """Whether the node is the right side of ``a, b = 1, 2``: one number for each name."""
        statement = self.statements[-1] if self.statements else None
        return (
            isinstance(statement, ast.Assign)
            and statement.value is node
            and all(isinstance(target, ast.Tuple | ast.List) for target in statement.targets)
        )

    visit_List = _sequence
    visit_Tuple = _sequence

    def _scope(self) -> str:
        if self.signatures and self.bodies == 0:
            return ".".join([*self.names, self.signatures[-1].name])
        if self.names:
            return ".".join(self.names)
        bound = sorted(_bound(self.statements[0]))
        return ", ".join(bound) if bound else "<module>"

    def visit_Constant(self, node: ast.Constant) -> None:
        value = node.value
        if isinstance(value, int) and id(node) in self.whole:
            value = float(value)
        if not isinstance(value, float) or value == 0.0 or not math.isfinite(value):
            return
        assert node.end_col_offset is not None
        statement = self.statements[-1]
        names: tuple[str, ...] = ()
        attributes: tuple[str, ...] = ()
        in_signature = False
        if self.bodies:
            lines = _header(statement, node.lineno)
        elif self.signatures:
            # A default of a function defined at import: it is read where the function runs.
            function = self.signatures[-1]
            lines = tuple(range(function.body[0].lineno, (function.end_lineno or 0) + 1))
            in_signature = True
        else:
            lines = ()
            names = tuple(sorted(self.classes or _bound(statement)))
            attributes = tuple(sorted(_bound(statement))) if self.classes else ()
        self.literals.append(
            Literal(
                path=self.path,
                scope=self._scope(),
                value=value,
                occurrence=0,
                line=node.lineno,
                start=node.col_offset,
                end=node.end_col_offset,
                lines=lines,
                names=names,
                attributes=attributes,
                in_signature=in_signature,
            )
        )


def find_literals(source: str, path: str) -> list[Literal]:
    """The floating-point literals of a module, in the order of the source.

    Zero is left out (no factor changes it), and so are the integers: in these modules they
    are indices, counts and whole exponents, which a change by 1 % turns into an error and
    not into another number. A whole number is taken where it is a number of a table: among
    the floats of a list or a tuple, and in any list or tuple of numbers written at import.
    The numbers of ``a, b = 1, 2`` are not a table: each has a name of its own.
    """
    module = _Module(path)
    module.visit(ast.parse(source))
    seen: dict[tuple[str, float], int] = {}
    literals: list[Literal] = []
    for literal in sorted(module.literals, key=lambda literal: (literal.line, literal.start)):
        occurrence = seen.get((literal.scope, literal.value), 0)
        seen[literal.scope, literal.value] = occurrence + 1
        literals.append(replace(literal, occurrence=occurrence))
    return literals


def find_statements(source: str, path: str) -> list[Statement]:
    """Every statement of a module: what it reads and, at import, what it names."""
    module = _Module(path)
    module.visit(ast.parse(source))
    return module.index


def find_imports(source: str, path: str, modules: Mapping[str, str]) -> set[str]:
    """The files of the package that a module or a file of tests imports, or imports a name from.

    ``modules`` gives the file of each module of the package by its dotted name.
    """
    package: list[str] = []  # of a file of the package, for its relative imports
    if Path(path).is_relative_to(SOURCE):
        home = module_name(path).split(".")
        package = home if path.endswith("__init__.py") else home[:-1]
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else []
            module = ".".join([*base, *([node.module] if node.module else [])])
            names = [module, *(f"{module}.{alias.name}" for alias in node.names)]
        found |= {modules[name] for name in names if name in modules}
    return found


def readers(
    literal: Literal,
    statements: Mapping[str, Sequence[Statement]],
    imports: Mapping[str, set[str]],
    tests: Mapping[str, Sequence[Statement]] | None = None,
) -> Lines | None:
    """The lines, in any module, that read a constant which runs at import.

    The value has the names that its statement assigns. A statement at import that reads one
    of them passes the value on to the names that it assigns in turn: a table built from
    another, a function with the constant as a default, a name imported by another module.
    The readers are the statements inside functions that have one of those names in them. A
    name of a module is looked for in that module and in those that import it; an attribute
    of a class, which travels with its objects, in every module, where something is read
    through a dot (``pipe.roughness``: a variable that happens to be called ``roughness`` is
    not it). An annotation is not a reading. The result is None when a statement at import
    reads the value and gives it no name: its readers cannot be told. The sets of the result
    are empty: the caller fills in the tests of each line.

    A function can keep what it made of the value: ``_builtin`` reads ``_LIMITS`` once for
    each name and stores the entry in ``_ENTRIES``, a table of its module. The line that
    reads the value then runs in the first test that asks, whichever it is, and every later
    test has the value from the table. So a name of the module that a function stores into,
    when a statement of that function reads the value, carries the value too.

    ``tests`` has the statements of the files of tests. A file with one of the names in it,
    in a test or outside, reads the value without running a line of the package (as in
    ``assert module._LIMIT == 100.0``): it is in the result with no line.
    """
    homes: dict[str, set[str]] = {name: {literal.path} for name in literal.names}
    anywhere = set(literal.attributes)
    if not homes and not anywhere:
        return None

    def read_by(statement: Statement, path: str) -> bool:
        if statement.through & anywhere:
            return True
        near = imports.get(path, set()) | {path}
        return any(name in statement.reads and near & modules for name, modules in homes.items())

    of_module = {
        path: {name for statement in group if not statement.lines for name in statement.binds}
        for path, group in statements.items()
    }
    grown = True
    while grown:
        grown = False
        for path, group in statements.items():
            for statement in group:
                if not read_by(statement, path):
                    continue
                if statement.lines:
                    for name in statement.keeps & of_module[path]:
                        if path not in homes.setdefault(name, set()):
                            homes[name].add(path)
                            grown = True
                    continue
                if not statement.binds:
                    return None
                for name in statement.binds:
                    if statement.in_class and name not in anywhere:
                        anywhere.add(name)
                        grown = True
                    elif not statement.in_class and path not in homes.setdefault(name, set()):
                        homes[name].add(path)
                        grown = True
    found: Lines = {}
    for path, group in statements.items():
        for statement in group:
            if statement.lines and read_by(statement, path):
                for line in statement.lines:
                    found.setdefault(path, {})[line] = set()
    for path, group in (tests or {}).items():
        if any(read_by(statement, path) for statement in group):
            found[path] = {}
    return found


def mutate(source: bytes, literal: Literal, factor: float) -> bytes:
    """The source with one literal multiplied by ``factor``."""
    lines = source.split(b"\n")
    line = lines[literal.line - 1]
    written = line[literal.start : literal.end]
    if float(written.replace(b"_", b"")) != literal.value:
        raise ValueError(f"{literal.path}:{literal.line}: {written!r} is not {literal.value!r}")
    changed = repr(literal.value * factor).encode()
    lines[literal.line - 1] = line[: literal.start] + changed + line[literal.end :]
    return b"\n".join(lines)


def module_name(path: str) -> str:
    """The dotted name of a module of the package, from its file."""
    parts = Path(path).relative_to(SOURCE).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def python_files(root: Path, directories: Sequence[str]) -> list[str]:
    """The modules of some directories, relative to the root."""
    found: list[str] = []
    for directory in directories:
        found += [path.relative_to(root).as_posix() for path in (root / directory).rglob("*.py")]
    return sorted(found)


# --------------------------------------------------------------------------- #
# The tests of each line
# --------------------------------------------------------------------------- #


def _environment(tree: Path) -> dict[str, str]:
    """The package of ``tree`` before any installed one, and the same examples in every run."""
    # When this tool is itself run under coverage (its own tests are), the variables that
    # start a measurement in every new process are not passed on.
    inherited = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith(("COV_CORE_", "COVERAGE_"))
    }
    return {
        **inherited,
        "PYTHONPATH": str(tree / SOURCE),
        # Fixed examples, no database of old failures, no limit of time for an example.
        "HYPOTHESIS_PROFILE": "mutation",
        "PYTHONHASHSEED": "0",
    }


def _pytest(tree: Path, temporary: Path, *arguments: str) -> list[str]:
    """The command of a session of pytest in ``tree``, with its folder for temporary files.

    By default the sessions of one user share that folder, and each one cleans up after older
    ones when it ends. Of two that do so at the same moment, one can end with an error though
    its tests pass.
    """
    options = ("-q", "--no-header", "-p", "no:cacheprovider", "--rootdir", str(tree))
    return [sys.executable, "-m", "pytest", *options, "--basetemp", str(temporary), *arguments]


def _package(root: Path) -> str:
    """The name of the package: the one directory of the source directory that is a package."""
    (package,) = [path.parent.name for path in (root / SOURCE).glob("*/__init__.py")]
    return package


def _tracer() -> str:
    """The core of coverage that keeps, for a line, everything that runs it.

    From Python 3.14 on, coverage measures with ``sys.monitoring`` unless it is told
    otherwise, and that core reports a line when it first runs and not again: what runs the
    line later would be missing. Its tracers report every time: the one in C, or the one in
    Python where the first is not built.
    """
    return "ctrace" if importlib.util.find_spec("coverage.tracer") else "pytrace"


def tests_by_line(root: Path, scratch: Path) -> FirstRun:
    """Run every test once: what runs each line of the package, and the time of each test.

    Every test but those that count work: the plugin leaves them out, and none of them is
    then a test of a constant.

    What runs a line is a test, the collection of a file of tests, or a fixture that tests
    share: the plugin ``mutation_contexts`` tells them apart. The third result has the tests
    that compare with a stored output: those with the marker, and the examples of docstrings.
    """
    data_file, seconds_file = scratch / "coverage", scratch / "seconds.json"
    stored_file = scratch / "stored.json"
    command = _pytest(
        root,
        scratch / "temporary",
        "-p",
        mutation_contexts.__name__,
        f"--cov={_package(root)}",
        "--cov-report=",
        "--cov-fail-under=0",
    )
    environment = _environment(root)
    environment["PYTHONPATH"] += os.pathsep + str(Path(__file__).resolve().parent)  # the plugin
    environment["COVERAGE_FILE"] = str(data_file)
    environment["COVERAGE_CORE"] = _tracer()
    environment[mutation_contexts.SECONDS_FILE] = str(seconds_file)
    environment[mutation_contexts.STORED_FILE] = str(stored_file)
    done = subprocess.run(
        command, cwd=root, env=environment, capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise SystemExit(f"The tests fail before any change:\n{done.stdout[-3000:]}{done.stderr}")
    data = coverage.CoverageData(basename=str(data_file))
    data.read()
    lines: Lines = {}
    for name in data.measured_files():
        if not Path(name).resolve().is_relative_to(root.resolve()):
            continue
        by_line: dict[int, set[str]] = {}
        for line, contexts in data.contexts_by_lineno(name).items():
            named = {context for context in contexts if context}  # empty: before the collection
            if named:
                by_line[line] = named
        lines[Path(name).resolve().relative_to(root.resolve()).as_posix()] = by_line
    seconds: dict[str, float] = json.loads(seconds_file.read_text(encoding="utf-8"))
    stored: list[str] = json.loads(stored_file.read_text(encoding="utf-8"))
    return lines, seconds, set(stored)


#: What the tool writes, and what keeps the text that it prints.
_WRITTEN = frozenset({".json", ".md", ".txt", ".log", ".out"})


def made_from(root: Path) -> dict[str, str]:
    """What a first run depends on, by name: the files of the project, Python and the rest.

    The files are those that git knows and those that it would add: a copy of the project has
    both (``copy_project``), and a new ``conftest.py`` changes the tests as a new test does.
    Two kinds are left out, which no test reads. One is the record, which ``--update`` writes.
    The other is what an earlier run left beside the project, as with ``--details``: a new file
    with verdicts or a report, in none of the directories that git knows.

    A package that is not installed skips the tests that need it, and they would then be tests
    of no constant.
    """
    known = _git_files(root, "-c") or _all_files(root)
    directories = {file.parts[0] for file in known if len(file.parts) > 1}
    new = [
        file
        for file in _git_files(root, "-o", "--exclude-standard")
        if file.parts[0] in directories or file.suffix not in _WRITTEN
    ]
    return {
        "Python": f"{platform.python_implementation()} {platform.python_version()}",
        "the system": f"{platform.system()} {platform.machine()}",
        # Of a package that is on the path twice, Python imports the first.
        **{
            f"the package {one.name}": one.version
            for one in reversed([*importlib.metadata.distributions()])
        },
        **{
            file.as_posix(): hashlib.sha256((root / file).read_bytes()).hexdigest()
            for file in [*known, *new]
            if (root / file).is_file() and file != Path(RECORD)
        },
    }


def write_first_run(path: Path, first: FirstRun, origin: Mapping[str, str]) -> None:
    """What a first run found, as JSON, with what it was made from (``made_from``).

    Many lines are run by the same tests, so each name is written once and each set of names
    once: written out line by line, the names would make a file fifty times as large.
    """
    lines, seconds, stored = first
    runs = [ran for by_line in lines.values() for ran in by_line.values()]
    contexts = sorted(set().union(*runs))
    number = {context: index for index, context in enumerate(contexts)}
    sets: dict[tuple[int, ...], int] = {}  # the names of a set by their numbers, and its own
    by_file = {
        file: {
            line: sets.setdefault(tuple(sorted(number[context] for context in ran)), len(sets))
            for line, ran in sorted(by_line.items())
        }
        for file, by_line in sorted(lines.items())
    }
    kept = {
        "made from": dict(origin),
        "contexts": contexts,
        "sets": list(sets),
        "lines": by_file,
        "seconds": seconds,
        "stored": sorted(stored),
    }
    path.write_text(json.dumps(kept, separators=(",", ":")) + "\n", encoding="utf-8")


def read_first_run(path: Path, root: Path) -> FirstRun:
    """What ``write_first_run`` wrote, when it was made from what is here now."""
    kept = json.loads(path.read_text(encoding="utf-8"))
    then, now = kept["made from"], made_from(root)
    if path.resolve().is_relative_to(root.resolve()):
        # Written in the project, it is a file that was not there when its tests were run.
        for origin in (then, now):
            origin.pop(path.resolve().relative_to(root.resolve()).as_posix(), None)
    other = sorted(name for name in then.keys() | now.keys() if then.get(name) != now.get(name))
    if other:
        more = f" and {len(other) - 5} more" if len(other) > 5 else ""
        raise SystemExit(
            f"{path} was made from another state of the project. What differs:"
            f" {', '.join(other[:5])}{more}. Write it again, with --write-first-run."
        )
    contexts = kept["contexts"]
    sets = [{contexts[index] for index in members} for members in kept["sets"]]
    lines = {
        file: {int(line): sets[index] for line, index in by_line.items()}
        for file, by_line in kept["lines"].items()
    }
    return lines, kept["seconds"], set(kept["stored"])


_SAFE = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-.,=+/:[] ")


def _selectable(test: str) -> str:
    """A test as pytest takes it on the command line: all its cases when the case is unusual."""
    if set(test) <= _SAFE and "::" not in test.partition("[")[2]:
        return test
    return test.partition("[")[0]


def _costs(seconds: Mapping[str, float]) -> dict[str, float]:
    """The time of each test, by the name that pytest takes on the command line."""
    costs: dict[str, float] = {}
    for test, took in seconds.items():
        costs[_selectable(test)] = costs.get(_selectable(test), 0.0) + took
    return costs


def _quickest_first(tests: Iterable[str], seconds: Mapping[str, float]) -> list[str]:
    costs = _costs({test: seconds.get(test, 0.0) for test in tests})
    return sorted(costs, key=lambda test: (costs[test], test))


#: What a statement reads when it looks at a signature and not at what the function returns.
_SIGNATURE = frozenset({"signature", "getfullargspec", "__defaults__", "__kwdefaults__"})


def _under(test: str, where: str) -> bool:
    """Whether a test is in a file, a class or a directory: in any, when ``where`` is empty."""
    return not where or test.startswith((f"{where}::", f"{where}/"))


def tests_of(
    literal: Literal,
    lines: Lines,
    statements: Mapping[str, Sequence[Statement]],
    imports: Mapping[str, set[str]],
    seconds: Mapping[str, float],
    tests: Mapping[str, Sequence[Statement]],
) -> list[str]:
    """The tests that can notice a change of a literal.

    First the tests that run the literal themselves, the quickest first. For a literal that
    runs at import they are the tests of the lines that read it, or of every line of its
    module when its readers cannot be told.

    Then the tests that can use a value which they did not compute: all those of a file that
    runs the literal while it is collected, those that can ask for a fixture which runs it
    and which tests share, and all those of a file that reads the literal by its name (of a
    file that imports its module, when its readers cannot be told). A default of a function,
    or of a field of a class, is also in a signature, which a test can read without running
    a line of the function: all the tests of a file that reads signatures, whatever it
    imports. A value that tests pass to one another in a way that is not one of these is not
    seen: a name of their module that one test assigns and another reads.

    ``seconds`` has every test with its time, and ``tests`` the statements of their files.
    """
    places: Lines | None = {literal.path: {line: set() for line in literal.lines}}
    if not literal.lines:
        places = readers(literal, statements, imports, tests)
    if places is None:
        places = {literal.path: lines.get(literal.path, {})}
        places.update({path: {} for path in tests if literal.path in imports.get(path, ())})
    kinds: dict[str, set[str]] = {}
    for path, wanted in places.items():
        for line in wanted:
            for context in lines.get(path, {}).get(line, ()):
                kind, _, name = context.partition(":")
                kinds.setdefault(kind, set()).add(name)
    themselves = kinds.get("test", set())
    files = kinds.get("collect", set()) | {path for path in places if path in tests}
    if literal.in_signature or literal.attributes:
        files |= {
            path
            for path, group in tests.items()
            if any(statement.reads & _SIGNATURE for statement in group)
        }
    more = {test for test in seconds if test.partition("::")[0] in files}
    for where in kinds.get("shared", ()):
        more |= {test for test in seconds if _under(test, where)}
    first = _quickest_first(themselves, seconds)
    then = _quickest_first(more - themselves, seconds)
    already = set(first)
    return [*first, *(test for test in then if test not in already)]


def select(
    root: Path, literals: Sequence[Literal], first: FirstRun
) -> tuple[dict[Literal, list[str]], set[str]]:
    """The tests of each literal (``tests_of``), from what a first run found.

    The second result says which tests are of the reference data: files of tests, and single
    tests that compare with a stored output.
    """
    lines, seconds, stored = first
    sources = {
        path: (root / path).read_text(encoding="utf-8")
        for path in python_files(root, [f"{SOURCE}/{_package(root)}"])
    }
    modules = {module_name(path): path for path in sources}
    statements = {path: find_statements(source, path) for path, source in sources.items()}
    imports = {path: find_imports(source, path, modules) for path, source in sources.items()}
    files = sorted({test.partition("::")[0] for test in seconds} - set(sources))
    texts = {
        path: (root / path).read_text(encoding="utf-8") for path in files if (root / path).is_file()
    }
    tests = {path: find_statements(text, path) for path, text in texts.items()}
    imports.update({path: find_imports(text, path, modules) for path, text in texts.items()})
    selected = {
        literal: tests_of(literal, lines, statements, imports, seconds, tests)
        for literal in literals
    }
    # A test is named as it is run: by all its cases, when the name of a case is unusual.
    return selected, reference_files(root) | {_selectable(test) for test in stored}


def _of_reference(test: str, reference: set[str]) -> bool:
    """Whether a test is one of ``reference``, which has files of tests and single tests."""
    return test in reference or test.partition("::")[0] in reference


#: What a change that a test notices counts for in ``work_of``, in seconds: the start of pytest,
#: the collection of the tests and those that pass before the one that fails. It is about what
#: one took in the weekly run of 26 December 2026, on a machine of GitHub.
_NOTICED = 5.0


def work_of(
    tests: Sequence[str],
    reference: set[str],
    costs: Mapping[str, float],
    said: Sequence[str],
    *,
    trusted: bool = False,
) -> float:
    """About how long the tests of a literal take, in seconds, by what a record says of it.

    A change that no test notices takes all of them, and one that only the reference data
    notice all that are not of the reference data. The run on a change that a test notices ends
    at that test. Which one it is, is not known before, but the quickest come first: it counts
    as ``_NOTICED``. ``trusted`` is for a run that does not try again what the record says that
    no test notices (see ``judge``).
    """
    work = 0.0
    for outcome in said:
        if outcome in (A_TEST, REFERENCE_DATA):
            work += _NOTICED
        if outcome in (REFERENCE_DATA, NONE) and not trusted:
            work += sum(
                costs.get(test, 0.0)
                for test in tests
                if outcome == NONE or not _of_reference(test, reference)
            )
    return work


def reference_files(root: Path) -> set[str]:
    """The test files that read the reference data: those that import ``refdata``."""
    found: set[str] = set()
    for path in (root / "tests").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            modules = [alias.name for alias in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            if REFERENCE_MODULE in modules:
                found.add(path.relative_to(root).as_posix())
    return found


# --------------------------------------------------------------------------- #
# One change, and all of them
# --------------------------------------------------------------------------- #


def _git_files(root: Path, *which: str) -> list[Path]:
    """The files that ``git ls-files`` lists, or none where there is no repository."""
    try:
        listed = subprocess.run(
            ["git", "ls-files", "-z", *which], cwd=root, capture_output=True, check=True
        ).stdout.split(b"\0")
    except (OSError, subprocess.CalledProcessError):
        return []
    return [Path(os.fsdecode(name)) for name in listed if name]


def _all_files(root: Path) -> list[Path]:
    """The files of a project that is not a git repository."""
    hidden = ("__pycache__", "site", "dist", "build")
    return [
        path.relative_to(root)
        for path in root.rglob("*")
        if path.is_file()
        and not any(part.startswith(".") or part in hidden for part in path.relative_to(root).parts)
    ]


def copy_project(root: Path, destination: Path) -> Path:
    """A copy of the files of the project that git knows or would add."""
    for file in _git_files(root, "-co", "--exclude-standard") or _all_files(root):
        if (root / file).is_file():
            (destination / file).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root / file, destination / file)
    return destination


def fails(tree: Path, tests: Sequence[str], timeout: float) -> str | None:
    """The first of ``tests`` that fails in ``tree``, or None when all pass.

    pytest can end with an error after its tests have passed, and it then names none of them.
    That says nothing of a change, so the tests are run once more. If they end so again,
    RuntimeError has what pytest printed, as for an exit code that is not about a test.
    """
    if not tests:
        return None
    command = _pytest(tree, tree.with_name(f"{tree.name}-temporary"), "-x", *tests)
    said = ""
    for again in (True, False):
        try:
            done = subprocess.run(
                command,
                cwd=tree,
                env=_environment(tree),
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return f"{NO_RESULT} {timeout:.0f} s"
        if done.returncode == 0:
            return None
        printed = f"{done.stdout[-2000:]}{done.stderr}"
        if done.returncode not in (1, 2):  # 1: a test failed; 2: an error while collecting
            raise RuntimeError(f"pytest ended with {done.returncode}:\n{printed}")
        for line in done.stdout.splitlines():
            if line.startswith(("FAILED ", "ERROR ")):
                return line.split(" - ")[0].split(" ", 1)[1]
        said = f"pytest ended with {done.returncode} and named no test:\n{printed}"
        if again:
            print(f"The tests are run again, because {said}", file=sys.stderr)
    raise RuntimeError(f"Run again, {said}")


@dataclass(frozen=True)
class Verdict:
    """What the tests say of one constant: for each size of change, the outcome and the test."""

    file: str
    constant: str  # the name of the literal
    line: int
    outcomes: tuple[str, ...]  # in the order of CHANGES
    killers: tuple[str | None, ...] = (None,) * len(CHANGES)  # the first test that failed

    @property
    def held(self) -> bool:
        return all(outcome == A_TEST for outcome in self.outcomes)

    @property
    def text(self) -> str:
        pairs = zip(CHANGES, self.outcomes, strict=True)
        return ", ".join(f"{name}: {outcome}" for (name, _), outcome in pairs)

    @property
    def unfinished(self) -> bool:
        """Whether the tests of one of the changes gave no result in the time they had."""
        return any(killer is not None and killer.startswith(NO_RESULT) for killer in self.killers)


class _Tree:
    """A copy of the project in which one file at a time is changed."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.stamp = time.time_ns()

    def write(self, file: str, content: bytes) -> None:
        # A new time of modification for every version: Python reads the compiled module
        # again when the time or the size of the source differs, and two versions written
        # within one second can have the same size.
        self.stamp += 2_000_000_000
        target = self.path / file
        target.write_bytes(content)
        os.utime(target, ns=(self.stamp, self.stamp))


def judge(
    tree: _Tree,
    literal: Literal,
    tests: Sequence[str],
    reference: set[str],
    *,
    timeout: float,
    trusted: Sequence[str] = (),
) -> Verdict:
    """Change one constant in ``tree`` by each size, largest first, and run its tests.

    ``reference`` has the tests that say that a number is what it was: the files of those
    against the reference data, and each test that compares with a stored output. They are
    run when no other test fails.

    ``trusted`` is what a record says of each change, for a run that only looks for what got
    worse. A change that the record says no test notices is not tried: its outcome is that
    of the record. One that only the reference data notice is tried on those tests alone.
    """
    of_reference = [test for test in tests if _of_reference(test, reference)]
    others = [test for test in tests if not _of_reference(test, reference)]
    pristine = (tree.path / literal.path).read_bytes()
    outcomes: list[str] = []
    killers: list[str | None] = []
    try:
        for index, (_, factor) in enumerate(CHANGES):
            said = trusted[index] if trusted else A_TEST
            if NONE in outcomes or said in (NONE, NOT_TRIED):
                # What the larger change did not show, the smaller will not.
                outcomes.append(NOT_TRIED if NONE in outcomes else said)
                killers.append(None)
                continue
            tree.write(literal.path, mutate(pristine, literal, factor))
            # The test that saw the larger change goes first: it is the likeliest to see this.
            last = [killer for killer in killers if killer in others]
            killer = None if said == REFERENCE_DATA else fails(tree.path, [*last, *others], timeout)
            outcome = A_TEST
            if killer is None:
                killer = fails(tree.path, of_reference, timeout)
                outcome = NONE if killer is None else REFERENCE_DATA
            outcomes.append(outcome)
            killers.append(killer)
    except RuntimeError as error:
        size, _ = CHANGES[len(outcomes)]  # the one that has no outcome yet
        error.add_note(f"The change: {literal.path}: {literal.name}, {size}.")
        raise
    finally:
        tree.write(literal.path, pristine)
    return Verdict(literal.path, literal.name, literal.line, tuple(outcomes), tuple(killers))


@contextlib.contextmanager
def _stage(name: str, progress: bool = True) -> Iterator[None]:
    """Say on the error stream how long a stage of the tool took."""
    started = time.monotonic()
    yield
    if progress:
        print(f"{name}: {(time.monotonic() - started) / 60.0:.1f} min", file=sys.stderr)


def first_run(root: Path, scratch: Path, *, progress: bool = True) -> FirstRun:
    """Every test once, to see what runs each line (``tests_by_line``), and the time of it."""
    with _stage("First run, every test once", progress):
        return tests_by_line(root, scratch)


def run(
    root: Path,
    literals: Sequence[Literal],
    *,
    jobs: int,
    progress: bool = True,
    trusted: Record | None = None,
    every_test: bool = False,
    first: FirstRun | None = None,
) -> list[Verdict]:
    """The verdict on each literal, with ``jobs`` copies of the project at work.

    ``first`` is what the first run found, where it was made before (``read_first_run``).

    With a record in ``trusted``, a change that it says no test notices is not tried again
    (see ``judge``). A constant that the record does not list is one that it says is held.

    With ``every_test``, the tests that the selection leaves out are run as well, after the
    others: the verdicts are then those of the whole suite, at the price of running it for
    every change that no test notices. One of those tests can fail in a copy of the project
    before any change, because it needs what a copy is not (a checkout of git, say). It says
    nothing of a change: it is left out, and named on the error stream.
    """
    if not literals:
        return []
    package = _package(root)
    with tempfile.TemporaryDirectory(prefix="mutation-") as temporary:
        # The directory as the system names it: pytest names a test by its path from there.
        scratch = Path(temporary).resolve()
        found = first or first_run(root, scratch, progress=progress)
        selected, reference = select(root, literals, found)
        seconds = found[1]
        copies = [
            _Tree(copy_project(root, scratch / f"copy{number}"))
            for number in range(max(1, min(jobs, len(literals))))
        ]
        trees: Queue[_Tree] = Queue()
        for copy in copies:
            trees.put(copy)

        # The copies must be what Python imports, and the tests must pass in them unchanged:
        # otherwise every change would seem to be noticed, or none.
        unchanged = copies[0].path
        where = subprocess.run(
            [sys.executable, "-c", f"import {package}; print({package}.__file__)"],
            cwd=unchanged,
            env=_environment(unchanged),
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        if not Path(where).resolve().is_relative_to(unchanged.resolve()):
            raise SystemExit(f"Python imports {where}, not the copy in {unchanged}.")
        everything = sorted({test for tests in selected.values() for test in tests})
        started = time.monotonic()
        with _stage(f"The {len(everything)} tests selected, in an unchanged copy", progress):
            broken = fails(unchanged, everything, 3600.0)
        if broken is not None:
            raise SystemExit(f"In an unchanged copy of the project, this fails: {broken}")
        if every_test:
            # The tests that no selection has, after those of the selection of each literal.
            every = _quickest_first(seconds, seconds)
            selected_by_some = set(everything)
            rest = [test for test in every if test not in selected_by_some]
            unusable: set[str] = set()
            while (broken := fails(unchanged, rest, 3600.0)) is not None:
                named = [test for test in (broken, _selectable(broken)) if test in rest]
                if not named:
                    raise SystemExit(f"In an unchanged copy of the project, this fails: {broken}")
                rest.remove(named[0])
                unusable.add(named[0])
                print(f"Fails in an unchanged copy, and is left out: {named[0]}", file=sys.stderr)
            for literal, chosen in selected.items():
                skipped = unusable | set(chosen)
                selected[literal] = [*chosen, *(test for test in every if test not in skipped)]
        # A change can keep a loop from ending: no run of some of the tests is given more
        # than four times what all of them took.
        timeout = max(60.0, 4.0 * (time.monotonic() - started))

        # The constants whose tests take longest go first: with one of them at the end, the
        # other copies would wait for it.
        costs = _costs(seconds)
        longest_first = sorted(
            literals,
            key=lambda literal: sum(costs.get(test, 0.0) for test in selected[literal]),
            reverse=True,
        )
        started = time.monotonic()
        count = 0

        def judged(literal: Literal) -> Verdict:
            said: Sequence[str] = ()
            if trusted is not None:
                said = _outcomes(trusted.get(literal.path, {}).get(literal.name, _HELD))
            tree = trees.get()
            try:
                return judge(
                    tree, literal, selected[literal], reference, timeout=timeout, trusted=said
                )
            finally:
                trees.put(tree)

        def one(literal: Literal) -> Verdict:
            nonlocal count
            verdict = judged(literal)
            count += 1
            if progress and count % 100 == 0:
                minutes = (time.monotonic() - started) / 60.0
                print(f"{count} of {len(literals)} constants, {minutes:.1f} min", file=sys.stderr)
            return verdict

        with _stage(f"The changes of {len(literals)} constants", progress):
            with ThreadPoolExecutor(max_workers=len(copies)) as pool:
                by_literal = dict(zip(longest_first, pool.map(one, longest_first), strict=True))
            verdicts = [by_literal[literal] for literal in literals]
            # The limit comes from a run that had the machine to itself, and the copies work
            # together. Tests that gave no result may only have been slow, so their change is
            # tried again with nothing else at work: a loop that does not end does not end
            # twice.
            for index, verdict in enumerate(verdicts):
                if verdict.unfinished:
                    verdicts[index] = judged(literals[index])
        return verdicts


#: What a constant that no run has judged counts as in ``parts_of``: what takes longest.
_NOT_JUDGED = (REFERENCE_DATA, NONE)
#: The most jobs that GitHub starts for one matrix.
_MOST_PARTS = 256


def not_judged(
    literals: Iterable[Literal],
    record: Record,
    judged: Mapping[str, int],
    longest: Callable[[Literal], float],
) -> set[Literal]:
    """The constants that no run has judged yet, as far as a record can tell.

    A record lists the constants that are not held, and says how many each file had
    (``judged_by``): the difference were held. Where a file now has more constants that are not
    listed, the rest of them are new, or have another value. The record does not say which ones
    these are, and those with the largest value of ``longest`` are taken.
    """
    others: dict[str, list[Literal]] = {}
    for literal in literals:
        if literal.name not in record.get(literal.path, {}):
            others.setdefault(literal.path, []).append(literal)
    new: set[Literal] = set()
    for path, group in others.items():
        held = judged.get(path, 0) - len(record.get(path, {}))
        group.sort(key=longest, reverse=True)
        new.update(group[: max(0, len(group) - held)])
    return new


def parts_of(
    minutes: int,
    root: Path,
    literals: Sequence[Literal],
    first: FirstRun,
    record: Record,
    judged: Mapping[str, int],
    *,
    trusted: bool = False,
) -> int:
    """How many parts a run needs for the tests of each to take about so many minutes.

    ``literals`` are all those of their files, and ``judged`` is how many each file had when
    the record was written. The minutes are those of the first run, one test after the other
    (``work_of``). The parts take the literals in turn, so some have more work than others.
    """
    selected, reference = select(root, literals, first)
    costs = _costs(first[1])
    new = not_judged(
        literals, record, judged, lambda one: sum(costs.get(test, 0.0) for test in selected[one])
    )
    work = 0.0
    for literal, tests in selected.items():
        if literal in new:
            work += work_of(tests, reference, costs, _NOT_JUDGED)
        else:
            said = _outcomes(record.get(literal.path, {}).get(literal.name, _HELD))
            work += work_of(tests, reference, costs, said, trusted=trusted)
    parts = min(max(1, math.ceil(work / 60.0 / minutes)), _MOST_PARTS)
    unknown = f", {len(new)} of them not in the record yet" if new else ""
    print(
        f"The tests of {len(literals)} constants{unknown}: {work / 60.0:.0f} min, in {parts} parts",
        file=sys.stderr,
    )
    return parts


# --------------------------------------------------------------------------- #
# The record and the report
# --------------------------------------------------------------------------- #

_HELD = ", ".join(f"{name}: {A_TEST}" for name, _ in CHANGES)
_SIZES = [name for name, _ in CHANGES]


def write_verdicts(path: Path, verdicts: Iterable[Verdict]) -> None:
    """Every verdict of a run, with the first test that failed, as JSON."""
    rows = [
        {
            "file": verdict.file,
            "line": verdict.line,
            "constant": verdict.constant,
            "outcomes": dict(zip(_SIZES, verdict.outcomes, strict=True)),
            "first failing test": dict(zip(_SIZES, verdict.killers, strict=True)),
        }
        for verdict in verdicts
    ]
    path.write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")


def read_verdicts(paths: Iterable[Path]) -> list[Verdict]:
    """The verdicts of earlier runs, in the order of the files and of their lines."""
    verdicts = [
        Verdict(
            file=row["file"],
            constant=row["constant"],
            line=row["line"],
            outcomes=tuple(row["outcomes"][size] for size in _SIZES),
            killers=tuple(row["first failing test"][size] for size in _SIZES),
        )
        for path in paths
        for row in json.loads(path.read_text(encoding="utf-8"))
    ]
    return sorted(verdicts, key=lambda verdict: (verdict.file, verdict.line, verdict.constant))


def read_record(path: Path) -> Record:
    if not path.exists():
        return {}
    record: Record = json.loads(path.read_text(encoding="utf-8"))["constants"]
    return record


def read_judged(path: Path) -> dict[str, int]:
    """How many constants each file had when the record was written (``judged_by``)."""
    if not path.exists():
        return {}
    judged: dict[str, int] = json.loads(path.read_text(encoding="utf-8")).get("judged", {})
    return judged


def write_record(path: Path, record: Record, judged: Mapping[str, int]) -> None:
    """One constant on a line, files and constants in the order of their names."""
    lines = ["{", '  "format": 1,', '  "changes": ' + json.dumps(_SIZES) + ",", '  "judged": {']
    lines += [",\n".join(f"    {json.dumps(file)}: {judged[file]}" for file in sorted(judged))]
    lines += ["  },", '  "constants": {']
    files = sorted(record)
    for file in files:
        entries = record[file]
        rows = [
            f"      {json.dumps(name)}: {json.dumps(entries[name])}" for name in sorted(entries)
        ]
        body = "{\n" + ",\n".join(rows) + "\n    }" if rows else "{}"
        lines.append(f"    {json.dumps(file)}: {body}" + ("," if file != files[-1] else ""))
    lines += ["  }", "}", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def updated(
    recorded: Record, verdicts: Iterable[Verdict], existing: Mapping[str, Iterable[str]]
) -> Record:
    """The record after a run: the constants that no test holds at every size.

    ``existing`` gives the constants of every file as the source has them now. What the
    record says of a constant that this run did not judge is kept; a constant or a file
    that is no longer in the source is dropped.
    """
    record: Record = {}
    for file, names in existing.items():
        present = set(names)
        entries = recorded.get(file, {})
        record[file] = {name: text for name, text in entries.items() if name in present}
    for verdict in verdicts:
        entries = record.setdefault(verdict.file, {})
        entries.pop(verdict.constant, None)
        if not verdict.held:
            entries[verdict.constant] = verdict.text
    return record


def judged_by(
    before: Mapping[str, int], verdicts: Iterable[Verdict], existing: Mapping[str, Iterable[str]]
) -> dict[str, int]:
    """How many constants each file has, where a run has judged them all.

    A run of some of the constants of a file leaves the number of that file as it was.
    """
    judged: dict[str, set[str]] = {}
    for verdict in verdicts:
        judged.setdefault(verdict.file, set()).add(verdict.constant)
    counts = {file: before[file] for file in existing if file in before}
    for file, names in existing.items():
        if judged.get(file, set()).issuperset(names):
            counts[file] = len(set(names))
    return counts


def _outcomes(text: str) -> list[str]:
    """The outcome of each change, from the text of the record."""
    return [part.rpartition(": ")[2] for part in text.split(", ")]


def _ranks(text: str) -> list[int]:
    return [_RANK[outcome] for outcome in _outcomes(text)]


def compare(
    verdicts: Iterable[Verdict], recorded: Record, existing: Mapping[str, Iterable[str]]
) -> tuple[list[str], list[str]]:
    """The constants held less well than the record says, and those held better or gone."""
    worse: list[str] = []
    better: list[str] = []
    for verdict in verdicts:
        before = recorded.get(verdict.file, {}).get(verdict.constant, _HELD)
        pairs = list(zip(_ranks(verdict.text), _ranks(before), strict=True))
        line = f"{verdict.file}: {verdict.constant}: {verdict.text} (in the record: {before})"
        if any(now > then for now, then in pairs):
            worse.append(line)
        elif any(now < then for now, then in pairs):
            better.append(line)
    for file, entries in sorted(recorded.items()):
        gone = sorted(set(entries) - set(existing.get(file, ())))
        better += [f"{file}: {name}: no longer in the source" for name in gone]
    return worse, better


def report(verdicts: Sequence[Verdict]) -> Iterator[str]:
    """A table by file, in Markdown."""
    columns = (
        "Constants",
        "Held by a test",
        "Reference data only",
        "No test at 1 %",
        "No test at 10 %",
    )
    yield "| File | " + " | ".join(columns) + " |"
    yield "|---|" + "---:|" * len(columns)
    files = sorted({verdict.file for verdict in verdicts})
    rows = [(file, [verdict for verdict in verdicts if verdict.file == file]) for file in files]
    for file, group in [*rows, ("All", list(verdicts))]:
        none_at_10 = sum(verdict.outcomes[0] == NONE for verdict in group)
        none_at_1 = sum(NONE in verdict.outcomes for verdict in group) - none_at_10
        held = sum(verdict.held for verdict in group)
        by_reference = len(group) - held - none_at_1 - none_at_10
        yield f"| {file} | {len(group)} | {held} | {by_reference} | {none_at_1} | {none_at_10} |"


def _part(text: str) -> tuple[int, int]:
    number, _, of = text.partition("/")
    if not 1 <= int(number) <= int(of):
        raise argparse.ArgumentTypeError(f"{text!r} is not a part such as 2/4")
    return int(number), int(of)


def _minutes(text: str) -> int:
    if int(text) < 1:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number of minutes")
    return int(text)


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("--only", action="append", default=[], help="a part of the path of a file")
    parser.add_argument("--part", type=_part, default=(1, 1), help="K/N: the K-th of N parts")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    parser.add_argument("--details", type=Path, help="write every verdict to this file, as JSON")
    stages = parser.add_mutually_exclusive_group()
    stages.add_argument(
        "--from",
        dest="earlier",
        type=Path,
        nargs="+",
        help="run nothing: read the verdicts that --details wrote",
    )
    stages.add_argument(
        "--write-first-run",
        type=Path,
        metavar="FILE",
        help="run every test once, to see what runs each line, and write that to this file",
    )
    stages.add_argument(
        "--first-run",
        type=Path,
        metavar="FILE",
        help="read what --write-first-run wrote, in place of running every test once",
    )
    parser.add_argument(
        "--parts-of",
        type=_minutes,
        metavar="MINUTES",
        help="run nothing: print the numbers of the parts whose tests take about so many minutes"
        " each by the times of --first-run, as JSON",
    )
    parser.add_argument("--check", action="store_true", help="fail on a constant held less well")
    parser.add_argument("--update", action="store_true", help="write the record again")
    parser.add_argument(
        "--trust-record",
        action="store_true",
        help="do not try again a change that the record says no test notices",
    )
    parser.add_argument(
        "--every-test",
        action="store_true",
        help="run every test on every change, not only those that can notice it (slow)",
    )
    parser.add_argument("--summary", type=Path, help="append the report to this file")
    options = parser.parse_args(arguments)
    if options.parts_of and not options.first_run:
        parser.error("--parts-of counts with the times of a first run: name it with --first-run")
    if options.write_first_run or options.parts_of:
        stage = "--write-first-run" if options.write_first_run else "--parts-of"
        for name in ("check", "update", "details", "summary"):
            if getattr(options, name):
                parser.error(f"{stage} gives no verdict: it does not go with --{name}")
    for file in (options.write_first_run, options.details, options.summary):
        if file and not file.parent.is_dir():
            parser.error(f"there is no directory {file.parent} for {file.name}")
    literals = {
        file: find_literals((ROOT / file).read_text(encoding="utf-8"), file)
        for file in python_files(ROOT, TARGETS)
    }
    existing = {file: [literal.name for literal in found] for file, found in literals.items()}
    wanted = [
        literal
        for file, found in literals.items()
        if not options.only or any(part in file for part in options.only)
        for literal in found
    ]
    if options.only and not wanted:
        parser.error(f"no constant is in a file with {' or '.join(options.only)} in its path")
    if options.write_first_run:
        origin = made_from(ROOT)  # before the tests run: what changes meanwhile is then seen
        with tempfile.TemporaryDirectory(prefix="mutation-") as scratch:
            write_first_run(options.write_first_run, first_run(ROOT, Path(scratch)), origin)
        return 0
    recorded, judged = read_record(ROOT / RECORD), read_judged(ROOT / RECORD)
    first = read_first_run(options.first_run, ROOT) if options.first_run else None
    if first and options.parts_of:
        parts = parts_of(
            options.parts_of, ROOT, wanted, first, recorded, judged, trusted=options.trust_record
        )
        print(json.dumps(list(range(1, parts + 1))))
        return 0
    if options.earlier:
        verdicts = read_verdicts(options.earlier)
    else:
        number, of = options.part
        trusted = recorded if options.trust_record else None
        verdicts = run(
            ROOT,
            wanted[number - 1 :: of],
            jobs=options.jobs,
            trusted=trusted,
            every_test=options.every_test,
            first=first,
        )
    worse, better = compare(verdicts, recorded, existing)
    # Of the verdicts of several parts, whether they are those of every constant: a part that
    # is not there would otherwise say nothing.
    given = {(verdict.file, verdict.constant) for verdict in verdicts}
    missing = Counter(
        literal.path
        for literal in wanted
        if options.earlier and options.check and (literal.path, literal.name) not in given
    )

    text = ["## Mutation testing of the constants", "", *report(verdicts), ""]
    if options.trust_record:
        text += [
            "A change that the record says no test notices was not tried again: its outcome"
            " here is that of the record.",
            "",
        ]
    titles = ("Held less well than the record says", "Held better than the record says, or gone")
    for title, names in zip(titles, (worse, better), strict=True):
        text += [f"### {title}: {len(names)}", "", *(f"- `{name}`" for name in names), ""]
    unfinished = [
        f"{verdict.file}: {verdict.constant}" for verdict in verdicts if verdict.unfinished
    ]
    if unfinished:
        text += [
            f"### The tests did not end: {len(unfinished)}",
            "",
            "With these changes the tests gave no result in the time they had, in a run with"
            " the others and again alone. Such a change counts as one that a test notices.",
            "",
            *(f"- `{name}`" for name in unfinished),
            "",
        ]
    if missing:
        text += [
            f"### Constants without a verdict: {missing.total()}",
            "",
            *(f"- `{file}`: {count}" for file, count in sorted(missing.items())),
            "",
        ]
    counts = judged_by(judged, verdicts, existing)
    if options.check and counts != judged:
        text += [
            "### The record has another number of constants",
            "",
            "Write it again, with `--update`: the parts of a run are counted with it.",
            "",
            *(
                f"- `{file}`: {counts.get(file, 0)}, and {judged.get(file, 0)} in the record"
                for file in sorted(counts.keys() | judged.keys())
                if counts.get(file) != judged.get(file)
            ),
            "",
        ]
    print("\n".join(text))
    if options.summary:
        with options.summary.open("a", encoding="utf-8") as summary:
            summary.write("\n".join(text) + "\n")
    if options.details:
        write_verdicts(options.details, verdicts)
    if options.update:
        write_record(ROOT / RECORD, updated(recorded, verdicts, existing), counts)
    return 1 if options.check and (worse or missing) else 0


if __name__ == "__main__":
    sys.exit(main())
