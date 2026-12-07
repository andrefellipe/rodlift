"""The checks of the repository say the same thing in every file that sets them up.

A job of the CI counts only when the required check waits for it, the workflows install
one version of uv, and the hooks of pre-commit run the ruff that the lock file names: the
``lint`` job and the hooks check the same files, and two versions of ruff can ask for two
forms of the same line. These tests fail when one of the files is left behind.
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
