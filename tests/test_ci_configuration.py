"""The checks of the repository say the same thing in every file that sets them up.

A job of the CI counts only when the required check waits for it, the workflows install
one version of uv, a ``uv run`` runs with what its job says, and the hooks of pre-commit
run the ruff that the lock file names: the ``lint`` job and the hooks check the same
files, and two versions of ruff can ask for two forms of the same line.
These tests fail when one of the files is left behind.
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


def test_a_uv_run_of_a_workflow_runs_with_what_its_job_installs() -> None:
    """``uv run`` installs the default groups before it runs, whatever was installed before.

    So a ``uv run`` of a workflow does one of four things. It names its groups, as the
    steps of ``test-macos`` do. It passes ``--no-sync`` after a ``uv sync`` of its job. It
    is the plain command of the guide, in a job whose ``uv sync`` is plain as well: both
    install the default groups. Or it runs outside the project (``--no-project``). Six
    jobs did none of these: their first step installed one or two groups, their second
    every development tool, and no file said that they ran with them.
    """
    found = 0
    for workflow in sorted(WORKFLOWS.glob("*.yml")):
        jobs = workflow.read_text(encoding="utf-8").partition("\njobs:\n")[2]
        for job in re.split(r"\n  (?=[\w-]+:\n)", jobs):
            # The commands of the job, without the comments.
            lines = [
                line.partition("  #")[0].strip()
                for line in job.splitlines()
                if not line.lstrip().startswith("#")
            ]
            for number, line in enumerate(lines):
                if not re.search(r"\buv run\b", line) or "--no-project" in line:
                    continue
                found += 1
                where = f"{workflow.name}: {line}"
                installed = [before for before in lines[:number] if "uv sync" in before]
                if "--no-sync" in line:
                    assert installed, where
                elif "--no-default-groups" not in line and "--only-group" not in line:
                    assert installed == ["- run: uv sync --locked"], where
    assert found >= 25  # 30 today: the reading above still finds them


def test_the_tests_of_the_documentation_run_in_the_jobs_of_linux_and_windows() -> None:
    """They skip themselves where a tool of the documentation cannot be imported.

    ``test-macos`` and ``lowest-deps`` install the group of the tests alone, so the jobs
    ``test`` are where these tests run. Those install the default groups, and a step of
    theirs imports every package that such a test looks for: there a missing tool fails.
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
    assert len(looked_for) >= 5
    assert {name.partition(".")[0] for name in imported.split(", ")} == looked_for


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
