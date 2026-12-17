"""The checks of the repository say the same thing in every file that sets them up.

A job of the CI counts only when the required check waits for it, the workflows install
one version of uv, a step that runs the tests runs them with what its job says, the
Inspector reads the command that the package installs, and the hooks of pre-commit run
the ruff that the lock file names: the ``lint`` job and the hooks check the same files,
and two versions of ruff can ask for two forms of the same line. These tests fail when
one of the files is left behind.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
# A source distribution holds the tests without the workflows and the lock file.
pytestmark = pytest.mark.skipif(not WORKFLOWS.is_dir(), reason="not a checkout")


def test_the_required_check_waits_for_every_job_of_the_ci() -> None:
    ci = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    jobs = re.findall(r"^  ([\w-]+):$", ci.partition("\njobs:\n")[2], re.MULTILINE)
    assert jobs[-1] == "all-green"
    assert len(jobs) >= 9
    (needs,) = re.findall(
        r"^  all-green:\n    if: always\(\)\n    needs: \[(.+)\]$", ci, re.MULTILINE
    )
    assert needs.split(", ") == jobs[:-1]


def test_every_workflow_installs_the_uv_that_its_action_knows() -> None:
    """Without a version, the action installs the newest uv of the day of the run."""
    steps = [
        step
        for workflow in sorted(WORKFLOWS.glob("*.yml"))
        for step in workflow.read_text(encoding="utf-8").split("\n      - ")
        if "astral-sh/setup-uv@" in step
    ]
    assert len(steps) >= 10
    for step in steps:
        assert '\n          version: "latest-known"' in step, step


def test_a_step_that_runs_the_tests_runs_them_with_what_its_job_installs() -> None:
    """``uv run`` installs the default groups before it runs, whatever was installed before.

    So a step of ``ci.yml`` that runs pytest does one of three things. It names its
    groups, as the steps of ``test-macos`` do. It passes ``--no-sync`` after a ``uv sync``
    of its job. Or it is the plain command of the guide, in a job whose ``uv sync`` is
    plain as well: both install the default groups. The jobs ``test`` did none of these:
    their first step installed the group of the tests alone, their second every
    development tool, and the file did not say that the tests ran with them.
    """
    ci = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    found = 0
    for job in re.split(r"\n  (?=[\w-]+:\n)", ci.partition("\njobs:\n")[2]):
        # The commands of the job, without the comments.
        lines = [
            line.partition("  #")[0].strip()
            for line in job.splitlines()
            if not line.lstrip().startswith("#")
        ]
        for number, line in enumerate(lines):
            if not re.search(r"\buv run\b.*\bpytest\b", line):
                continue
            found += 1
            installed = [before for before in lines[:number] if "uv sync" in before]
            if "--no-sync" in line:
                assert installed, line
            elif "--no-default-groups" not in line and "--only-group" not in line:
                assert installed == ["- run: uv sync --locked"], line
    assert found >= 8  # test, the five of test-macos, lowest-deps and crosscheck


def test_the_tests_that_skip_themselves_run_in_the_jobs_of_linux_and_windows() -> None:
    """A test skips itself where a package that it needs cannot be imported.

    The tests of the documentation need its tools. ``test-macos`` and ``lowest-deps``
    install the group of the tests alone, so the jobs ``test`` are where these tests
    run. The tests of the server for AI assistants need the SDK of its protocol, which
    the group of the tests names. The jobs ``test`` install the default groups, and a
    step of theirs imports every package that such a test looks for: there a missing
    package fails.
    """
    ci = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    job = ci.partition("\n  test:\n")[2].partition("\n  test-macos:\n")[0]
    assert "\n      - run: uv sync --locked\n" in job
    (imported,) = re.findall(r'- run: uv run python -c "import ([\w., ]+)"\n', job)
    looked_for = {
        name.partition(".")[0]
        for path in sorted((ROOT / "tests").glob("test_*.py"))
        for name in re.findall(r'importorskip\("([\w.]+)"\)', path.read_text(encoding="utf-8"))
    }
    assert len(looked_for) >= 6
    assert "mcp" in looked_for
    assert {name.partition(".")[0] for name in imported.split(", ")} == looked_for


def test_the_test_that_runs_node_runs_in_the_jobs_of_linux_and_windows() -> None:
    """A test of the schema of a case skips itself where Node.js is not installed.

    The runners have Node.js, and a step of the jobs ``test`` asks for its version before
    the tests run: there a missing Node.js fails.
    """
    ci = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    job = ci.partition("\n  test:\n")[2].partition("\n  test-macos:\n")[0]
    asks, runs = "\n      - run: node --version\n", "\n      - run: uv run pytest"
    assert job.count(asks) == 1
    assert job.index(asks) < job.index(runs)
    schema_tests = (ROOT / "tests" / "test_case_schema.py").read_text(encoding="utf-8")
    assert 'shutil.which("node")' in schema_tests  # the test that the step is for


def test_the_inspector_reads_the_command_that_the_package_installs() -> None:
    """The workflow *Inspector* starts the server as an assistant does, by its command.

    It installs the package with the extra of the server and nothing else, and it names
    the version of the Inspector that it runs: without one, npx installs the newest of
    the day of the run. It runs when what the server lists changes, which is what
    ``tests/mcp.json`` holds.
    """
    workflow = (WORKFLOWS / "inspector.yml").read_text(encoding="utf-8")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert "rodlift-mcp" in project["scripts"]
    assert "mcp" in project["optional-dependencies"]
    assert "\n      - run: uv sync --locked --no-default-groups --extra mcp\n" in workflow
    (version,) = re.findall(r"npx --yes @modelcontextprotocol/inspector@(\S+)\n", workflow)
    assert re.fullmatch(r"\d+\.\d+\.\d+", version)
    assert "\n          --cli .venv/bin/rodlift-mcp --method tools/list --strict\n" in workflow
    paths = re.findall(r'^      - "([^"]+)"', workflow, re.MULTILINE)
    assert paths == [
        "tests/mcp.json",
        "src/rodlift/mcp.py",
        "pyproject.toml",
        "uv.lock",
        ".github/workflows/inspector.yml",
    ]
    assert (ROOT / "tests" / "mcp.json").is_file()
    assert (ROOT / "src" / "rodlift" / "mcp.py").is_file()


def test_the_hooks_run_the_locked_ruff() -> None:
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    if "resolution-mode" in lock.get("options", {}):
        # The lowest-deps job resolves the lock file again, for the oldest versions.
        pytest.skip("the lock file was resolved again, in another mode")
    (ruff,) = [package for package in lock["package"] if package["name"] == "ruff"]
    hooks = (ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    revisions = re.findall(
        r"repo: https://github\.com/astral-sh/ruff-pre-commit\n +rev: (\S+)", hooks
    )
    assert revisions == [f"v{ruff['version']}"], (
        "set the rev of ruff-pre-commit in .pre-commit-config.yaml to the version of uv.lock"
    )
