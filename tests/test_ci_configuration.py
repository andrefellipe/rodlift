"""The checks of the repository say the same thing in every file that sets them up.

A job of the CI counts only when the required check waits for it, the workflows install
one version of uv, a ``uv run`` runs with what its job says, a job that runs the whole
suite has room in its time limit and shares the tests out among the processors of its
runner, one job measures the coverage, the Inspector reads the command that the package
installs, and the hooks of pre-commit run the ruff that the lock file names: the ``lint``
job and the hooks check the same files, and two versions of ruff can ask for two forms of
the same line. These tests fail when one of the files is left behind.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest
from hypothesis import settings

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
SERVER = ROOT / "packages" / "rodlift-mcp"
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
    assert found >= 25  # 32 today: the reading above still finds them


#: How a job shares the suite out: as many processes as its runner has processors, and the
#: tests of a file in one of them. The two options of pytest-xdist, each with its value.
SHARED_OUT = "-n logical --dist loadfile"


def runs_the_whole_suite(line: str) -> bool:
    """Whether a line of a workflow runs pytest on every test, and not on a part of them."""
    command = re.search(r"\bpytest\b\"?(?: (.*))?$", line)
    if command is None:
        return False
    words = (command[1] or "").split()
    named = [
        word
        for before, word in zip(["", *words], words, strict=False)
        # The value of an option that shares the tests out names none of them.
        if not word.startswith("-") and before not in ("-n", "--dist")
    ]
    return set(named) <= {"tests", "rodlift"}  # the folder, and the doctests of the package


def whole_suite_lines() -> dict[str, list[str]]:
    """The lines that run the whole suite, by workflow and job, without their comments."""
    found: dict[str, list[str]] = {}
    for workflow in sorted(WORKFLOWS.glob("*.yml")):
        text = workflow.read_text(encoding="utf-8")
        for job in re.split(r"\n  (?=[\w-]+:\n)", text.partition("\njobs:\n")[2]):
            lines = [
                line.partition("  #")[0].strip()
                for line in job.splitlines()
                if not line.lstrip().startswith("#")
            ]
            whole = [line for line in lines if runs_the_whole_suite(line)]
            if whole:
                found[f"{workflow.name}, {job.partition(':')[0].strip()}"] = whole
    return found


def test_a_job_that_runs_the_whole_suite_has_a_time_limit_with_room() -> None:
    """A limit stops a job that hangs, and not one that met a slow runner.

    The same job has taken almost twice as long on one runner as on another. With 15
    minutes, ``lowest-deps`` was cancelled as pytest wrote that its tests had passed, and
    with 45 ``test-macos``, which runs the suite five times, ended four seconds before
    its limit. So a job of any workflow that runs the whole suite has 45 minutes, and 90
    where it runs it on Windows, the slowest of the runners, or more than once. With
    fifty times the examples it has 240. Two jobs of *Mutation* have 150: one runs the suite
    in a single process that keeps what runs each line, and the others have two hours of
    tests each, for four processes. A job that is added later is held to the same rule.

    The job ``test`` has two lines that run the suite, with the coverage and without, and a
    job of its matrix runs one of them. The weekly job that runs the suite in one process
    has 90 minutes as well: the processors of its runner do not make it faster, and it
    grows with the suite.
    """
    limits = {}
    for workflow in sorted(WORKFLOWS.glob("*.yml")):
        text = workflow.read_text(encoding="utf-8")
        for job in re.split(r"\n  (?=[\w-]+:\n)", text.partition("\njobs:\n")[2]):
            lines = [
                line.partition("  #")[0].strip()
                for line in job.splitlines()
                if not line.lstrip().startswith("#")
            ]
            whole = [line for line in lines if runs_the_whole_suite(line)]
            runs = len(whole)
            in_one_process = any(" -n " not in line for line in whole)
            command = " ".join(lines)
            mutation = "python tests/mutation.py" in command and (
                "--write-first-run" in command or "--part " in command
            )
            if not runs and not mutation:
                continue
            name = f"{workflow.name}, {job.partition(':')[0].strip()}"
            (limit,) = re.findall(r"^    timeout-minutes: (\d+)\b", job, re.MULTILINE)
            if "HYPOTHESIS_EXAMPLES_FACTOR" in job:
                needed = 240
            elif mutation:
                needed = 150
            elif runs > 1 or "windows" in job or in_one_process:
                needed = 90
            else:
                needed = 45
            assert int(limit) >= needed, f"{name}: {limit} minutes, and the rule asks for {needed}"
            limits[name] = int(limit)
    assert set(limits) == {
        "ci.yml, test",
        "ci.yml, test-macos",
        "ci.yml, lowest-deps",
        "ci.yml, build",
        "mutation.yml, first-run",
        "mutation.yml, constants",
        "release.yml, build",
        "weekly.yml, numpy-prerelease",
        "weekly.yml, more-examples",
        "weekly.yml, one-process",
    }, "a job that runs the whole suite was added or removed: name it here"
    assert {name for name in limits if "mutation.yml" not in name} == set(whole_suite_lines())


def test_a_job_shares_the_suite_out_among_the_processors_of_its_runner() -> None:
    """The suite in one process had come to take 70 to 89 of the 90 minutes of ``test-macos``.

    So a job that runs the whole suite runs it with pytest-xdist, in as many processes as
    its runner has processors. ``logical`` and not ``auto``, which counts the cores
    without their threads where psutil is installed. The tests of a file stay in one
    process, in their order, so a fixture of a module is made once, as in one process: it
    is what ``--dist loadfile`` asks for.

    Which files share a process changes from run to run. So one job is left with one
    process, in the weekly workflow: a test that depends on what a test of another file
    left behind fails there every week, or never, and not in a pull request now and then.
    """
    found = whole_suite_lines()
    in_one_process = {
        name: lines for name, lines in found.items() if not any(" -n " in line for line in lines)
    }
    assert in_one_process == {"weekly.yml, one-process": ["- run: uv run pytest"]}
    shared_out = [line for name in found.keys() - in_one_process.keys() for line in found[name]]
    assert len(shared_out) == 12  # `test` has two, and `test-macos` five
    for line in shared_out:
        assert re.search(rf'\bpytest"? {SHARED_OUT}(?: |$)', line), line
        assert line.count(" -n ") == 1
        assert line.count(" --dist ") == 1
    # The processes are those of a plugin, which the group of the tests names: it is
    # installed wherever the tests are, also where the oldest versions are.
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    names = [re.match(r"[\w-]+", one) for one in project["dependency-groups"]["test"]]
    assert "pytest-xdist" in [name[0] for name in names if name is not None]
    # Nothing else passes the options on, or says how many processors there are: a test
    # that starts pytest itself starts one process, and so does `uv run pytest`.
    for workflow in sorted(WORKFLOWS.glob("*.yml")):
        for variable in ("PYTEST_ADDOPTS", "PYTEST_XDIST_AUTO_NUM_WORKERS"):
            assert variable not in workflow.read_text(encoding="utf-8"), workflow.name
    always = project["tool"]["pytest"]["ini_options"]["addopts"]
    assert not [one for one in always if one.startswith(("-n", "--numprocesses", "--dist"))]


def test_one_job_measures_the_coverage() -> None:
    """Ten jobs measured the coverage, and one of them sent it to Codecov.

    On Python 3.11 to 3.13 the measurement doubled the time of the tests (#536). The job
    that sent it still measures it, that of Linux with Python 3.12: the matrix of ``test``
    marks it, and it runs the tests with ``--cov``, fails below the threshold of
    ``pyproject.toml`` and sends what it measured. The other jobs run the same tests
    without the measurement, each with the step that the marked job leaves out.
    """
    ci = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    job = ci.partition("\n  test:\n")[2].partition("\n  test-macos:\n")[0]
    job = "\n".join(
        line.partition("  #")[0].rstrip()
        for line in job.splitlines()
        if not line.lstrip().startswith("#")
    )
    marked = (
        "        include:\n"
        "          - os: ubuntu-latest\n"
        '            python: "3.12"\n'
        "            coverage: true\n"
        "    steps:\n"
    )
    assert job.count(marked) == 1
    assert job.count("coverage:") == 1
    steps = job.partition("    steps:\n")[2].split("\n      - ")
    plain = f"run: uv run pytest {SHARED_OUT}"
    (without,) = [step for step in steps if step.startswith(f"{plain}\n")]
    assert without == plain + "\n        if: ${{ !matrix.coverage }}"
    (measured,) = [step for step in steps if " --cov" in step]
    assert measured == plain + " --cov --cov-report=xml\n        if: ${{ matrix.coverage }}"
    (sent,) = [step for step in steps if step.startswith("uses: codecov/codecov-action@")]
    assert "\n        if: ${{ matrix.coverage && env.CODECOV_TOKEN != '' }}\n" in sent
    assert "          files: coverage.xml\n" in sent
    assert steps.index(without) < steps.index(measured) < steps.index(sent)
    # No other line of a workflow measures it, and the threshold is where `--cov` reads it.
    for workflow in sorted(WORKFLOWS.glob("*.yml")):
        lines = [
            line
            for line in workflow.read_text(encoding="utf-8").splitlines()
            if "--cov" in line.partition("  #")[0] and not line.lstrip().startswith("#")
        ]
        assert len(lines) == (workflow.name == "ci.yml"), workflow.name
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["tool"]["coverage"]["report"]["fail_under"] == 97


def test_the_jobs_of_mutation_try_the_constants_that_were_counted() -> None:
    """The first job counts the parts of a run, the second tries them, and the third reads them.

    Each job asks ``tests/mutation.py`` for the constants again. Where one of them asked for
    another file, for another number of parts or without the record, there would be too few
    parts to end in time, or a constant that none of them has.
    """
    text = (WORKFLOWS / "mutation.yml").read_text(encoding="utf-8")
    steps = [
        " ".join(
            line.strip(" \\") for line in step.splitlines() if not line.lstrip().startswith("#")
        )
        for step in text.split("\n      - ")
    ]
    runs = [step for step in steps if "python tests/mutation.py" in step]
    first, count, part, record = runs
    assert all('${ONLY:+--only "$ONLY"}' in step for step in runs)
    assert all('${TRUST:+"$TRUST"}' in step for step in (count, part, record))
    kept = '"$RUNNER_TEMP/first-run.json"'
    assert f"--write-first-run {kept}" in first
    assert f"--first-run {kept} --parts-of " in count
    assert f'--first-run {kept} --part "$PART/$PARTS"' in part
    assert "PART: ${{ matrix.part }} PARTS: ${{ strategy.job-total }}" in part
    assert "part: ${{ fromJSON(needs.first-run.outputs.parts) }}" in text
    assert "--from parts/part-*.json --check" in record
    # A request takes hours, and the weekly run can start meanwhile: neither ends the other.
    (group,) = re.findall(r"^  group: (.+)$", text, re.MULTILINE)
    assert "github.event_name" in group


@pytest.mark.parametrize(
    ("line", "whole"),
    [
        ("- run: uv run pytest", True),
        ("- run: uv run pytest --cov --cov-report=xml", True),
        ("run: uv run --locked --python 3.15 --no-default-groups --group test pytest", True),
        ('"$RUNNER_TEMP/venv/bin/pytest" tests --pyargs rodlift', True),
        ("- run: uv run pytest -n logical --dist loadfile", True),
        ("- run: uv run pytest -n logical --dist loadfile --cov --cov-report=xml", True),
        ("run: uv run --locked --python 3.11 --group test pytest -n logical --dist loadfile", True),
        ('"$RUNNER_TEMP/venv/bin/pytest" -n logical --dist loadfile tests --pyargs rodlift', True),
        ("- run: uv run --no-sync pytest -n 4 --dist loadfile tests/crosscheck", False),
        ("- run: uv run pytest -n logical tests/test_inflow.py", False),
        ("- run: uv run pytest -k logical", False),
        ("- run: uv run --no-sync pytest tests/crosscheck", False),
        ("- run: uv run --no-sync pytest crosscheck_gpl", False),
        ("- run: uv run pytest tests/test_inflow.py -k vogel", False),
        ("- run: uv run mypy", False),
        ("- run: uv sync --locked --no-default-groups --group test", False),
    ],
)
def test_a_line_that_runs_a_part_of_the_tests_is_told_from_one_that_runs_them_all(
    line: str, whole: bool
) -> None:
    assert runs_the_whole_suite(line) is whole


def test_the_job_with_more_examples_is_the_one_that_draws_new_ones() -> None:
    """A workflow names a profile of Hypothesis in two places (``tests/conftest.py``).

    Without a name a run of the CI has fixed examples, so that a pull request fails for
    what it changes, and the build of a release names the profile that repeats them. The
    weekly job with fifty times the examples is where the CI draws new ones. Until #487
    it named no profile: it drew the same examples every week, and passed.
    """
    named = {}
    for workflow in sorted(WORKFLOWS.glob("*.yml")):
        before, _, jobs = workflow.read_text(encoding="utf-8").partition("\njobs:\n")
        # No workflow names one for all its jobs.
        assert not re.search(r"^ *HYPOTHESIS_", before, re.MULTILINE), workflow.name
        for job in re.split(r"\n  (?=[\w-]+:\n)", jobs):
            variables = dict(re.findall(r'^ +(HYPOTHESIS_\w+): "?(\w+)"?(?:  #.*)?$', job, re.M))
            # Each as a variable of a step: one that is set another way is not read here.
            assert len(variables) == len(re.findall(r"^[^#\n]*HYPOTHESIS_", job, re.M)), job
            if variables:
                named[f"{workflow.name}, {job.partition(':')[0].strip()}"] = variables
    assert named == {
        "release.yml, build": {"HYPOTHESIS_PROFILE": "release"},
        "weekly.yml, more-examples": {
            "HYPOTHESIS_PROFILE": "weekly",
            "HYPOTHESIS_EXAMPLES_FACTOR": "50",
        },
    }
    for job, variables in named.items():
        fixed = settings.get_profile(variables["HYPOTHESIS_PROFILE"]).derandomize
        assert fixed is ("HYPOTHESIS_EXAMPLES_FACTOR" not in variables), job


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
    ``tests/mcp.json`` holds, and when what installs the command does: the extra is the
    distribution ``rodlift-mcp``, which has the command.
    """
    workflow = (WORKFLOWS / "inspector.yml").read_text(encoding="utf-8")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    server = tomllib.loads((SERVER / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert "rodlift-mcp" in server["scripts"]
    assert project["optional-dependencies"]["mcp"] == [f"rodlift-mcp=={server['version']}"]
    assert "\n      - run: uv sync --locked --no-default-groups --extra mcp\n" in workflow
    (version,) = re.findall(r"npx --yes @modelcontextprotocol/inspector@(\S+)\n", workflow)
    assert re.fullmatch(r"\d+\.\d+\.\d+", version)
    assert "\n          --cli .venv/bin/rodlift-mcp --method tools/list --strict\n" in workflow
    paths = re.findall(r'^      - "([^"]+)"', workflow, re.MULTILINE)
    assert paths == [
        "tests/mcp.json",
        "src/rodlift/mcp.py",
        "pyproject.toml",
        "packages/rodlift-mcp/pyproject.toml",
        "uv.lock",
        ".github/workflows/inspector.yml",
    ]
    assert (ROOT / "tests" / "mcp.json").is_file()
    assert (ROOT / "src" / "rodlift" / "mcp.py").is_file()


def test_what_a_user_installs_is_checked_on_each_system_from_the_files_of_the_build() -> None:
    """The job ``install`` takes the wheels and the bundle that ``build`` made, on the three
    systems, and checks each with ``tests/installed.py``: the library alone, the server by
    its two commands, and the bundle. The bundle is packed apart from ``dist/``, whose files
    the release uploads to PyPI, by the same command in both workflows. So is the skill for
    coding agents, a zip of its folder, which the release adds beside the bundle."""
    ci = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    release = (WORKFLOWS / "release.yml").read_text(encoding="utf-8")
    build = ci.partition("\n  build:\n")[2].partition("\n  install:\n")[0]
    install = ci.partition("\n  install:\n")[2].partition("\n  pre-commit:\n")[0]
    assert "\n      - run: uv build --all-packages\n" in build
    assert "--no-emit-workspace" in build  # the test tools, without the two projects
    assert "    needs: build\n" in install
    assert "        os: [ubuntu-latest, windows-latest, macos-latest]\n" in install
    checks = re.findall(r"tests/installed\.py (\w+)", install)
    assert checks == ["library", "server", "server", "bundle"]
    assert re.findall(r"tests/installed\.py server (.+)$", install, re.MULTILINE) == [
        "rodlift-mcp",
        "rodlift mcp",
    ]
    pack = (
        "        run: >-\n"
        "          npx --yes @anthropic-ai/mcpb@2.1.2 pack bundle\n"
        '          "bundle-dist/rodlift-$(uv version --short).mcpb"\n'
    )
    assert build.count(pack) == 1
    assert release.count(pack) == 1
    skill = (
        "          git archive --format=zip\n"
        '          --output="bundle-dist/rodlift-skill-$(uv version --short).zip" HEAD:skills\n'
    )
    assert build.count(skill) == 1
    assert release.count(skill) == 1
    assert release.count("\n      - run: uv build --all-packages") == 1
    attach = release.partition("\n  bundle:\n")[2]
    assert "    needs: publish\n" in attach
    assert "      contents: write" in attach
    assert (
        "          for file in bundle-dist/*.mcpb bundle-dist/rodlift-skill-*.zip; do\n" in attach
    )
    assert (ROOT / "tests" / "installed.py").is_file()


def test_a_job_of_a_release_that_uploads_can_run_a_second_time() -> None:
    """A release is made once: its tag stays where it is, PyPI takes a file once and the
    registry a version once. So a job that failed with a part of its files uploaded ends
    when it is run again (#484). From its second attempt on, the upload to PyPI leaves
    the files that PyPI has; the first attempt fails on one, as the action advises for
    PyPI. The files of the release go up one at a time, those that the release does not
    have, and none is ever replaced or deleted: the registry has the SHA-256 of the
    bundle, which its job takes from the file of the release and not from that of the
    build. At a file whose upload did not end, the job stops."""
    release = (WORKFLOWS / "release.yml").read_text(encoding="utf-8")
    publish = release.partition("\n  publish:\n")[2].partition("\n  bundle:\n")[0]
    attach = release.partition("\n  bundle:\n")[2].partition("\n  registry:\n")[0]
    registry = release.partition("\n  registry:\n")[2]
    upload = publish.partition("      - uses: pypa/gh-action-pypi-publish@")[2]
    assert upload.partition("\n")[2].startswith(
        "        with:\n          skip-existing: ${{ github.run_attempt != '1' }}\n"
    )
    assert "--clobber" not in release
    assert "gh release delete" not in release
    for state, names in (("==", "whole"), ("!=", "unfinished")):
        listed = f"""{names}=$(jq -r '.assets[] | select(.state {state} "uploaded") | .name' <<<"""
        assert f"          {listed}" in attach, names
    there = attach.index('            if grep -qxF "$name" <<< "$whole"; then\n')
    cut_short = attach.index('            elif grep -qxF "$name" <<< "$unfinished"; then\n')
    stops = attach.index("              exit 1\n            else\n")
    assert attach.count("gh release upload") == 1
    added = attach.index('gh release upload "$TAG" "$file" --repo "$GITHUB_REPOSITORY"\n')
    assert there < cut_short < stops < added
    assert "download-artifact" not in registry
    fetched = registry.index('--output "$RUNNER_TEMP/$bundle" "$url"')
    hashed = registry.index('sha256=$(sha256sum "$RUNNER_TEMP/$bundle"')
    assert fetched < hashed < registry.index("fileSha256: $sha256")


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
