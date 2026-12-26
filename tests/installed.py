"""What a user installs, checked where it is installed: the wheels of the build alone.

The workflow *CI* runs this file with the Python of an environment that has the wheels
of its build and nothing of the checkout, on Linux, Windows and macOS. ``python -I``
keeps the folder of this file off the path, so that rodlift comes from the environment:

``python -I tests/installed.py library``
    The library alone, as ``pip install rodlift`` gives it: it has no SDK of the Model
    Context Protocol and no command ``rodlift-mcp``, and ``rodlift mcp`` says how to
    install the server. It has no Matplotlib either, and ``import rodlift.plot`` says
    how to install it.

``python -I tests/installed.py server COMMAND...``
    The server, as ``pip install rodlift-mcp`` gives it. COMMAND starts it on its standard
    input and output, as an assistant does. A client of the SDK lists its tools, which
    are those of ``tests/mcp.json``, and calls one, whose answer is what the library of
    this environment computes.

``python -I tests/installed.py bundle FILE WHEEL...``
    The bundle for desktop assistants, as ``local-bundle`` writes it: unpacked, and
    started as its manifest says that a host starts it, with ``uv run``, which installs
    what its ``pyproject.toml`` asks for. Then as for the server.

``python -I tests/installed.py local-bundle FILE WHEEL...``
    Writes, beside FILE, the same bundle whose ``pyproject.toml`` takes rodlift and
    rodlift-mcp from the wheels given, on this machine: the bundle of a release installs
    them from PyPI, which has the version of a release only once it is published. For
    the check by hand before a release (CONTRIBUTING.md, *Releases*): Claude Desktop
    installs this file as it installs the bundle of a release.

Each prints what it checked, and an ``AssertionError`` ends it at the first thing that is
not as it should be.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
LISTED = list(json.loads((HERE / "mcp.json").read_text(encoding="utf-8"))["tools"])
"""The tools that the server lists, in their order: the snapshot of the tests."""
COMMANDS = Path(sys.executable).parent
"""Where the environment of this Python has its commands (``bin``, or ``Scripts``)."""
CALL = (
    "fluid_properties",
    {
        "fluid": {"api": 30.0, "gas_sg": 0.7, "gor": {"value": 60.0, "unit": "m3/m3"}},
        "pressure": {"value": 15.0, "unit": "MPa"},
        "temperature": {"value": 70.0, "unit": "degC"},
    },
)
"""One call of a tool, whose answer the library of the environment computes too."""
TIME = 600
"""Seconds that a command may take: ``uv run`` of the bundle installs its packages first."""


def _command(name: str) -> str | None:
    return shutil.which(name, path=str(COMMANDS))


def library() -> None:
    """The library alone: no SDK, no server, no Matplotlib, and how to install each is said."""
    import rodlift  # noqa: PLC0415 - from the environment, after the checks of the path

    assert "site-packages" in str(rodlift.__file__), rodlift.__file__
    assert importlib.util.find_spec("mcp") is None, "the SDK came with the library alone"
    assert _command("rodlift-mcp") is None, "the command rodlift-mcp came with the library"
    program = _command("rodlift")
    assert program is not None, f"no command rodlift in {COMMANDS}"
    done = subprocess.run(
        [program, "mcp"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
        timeout=TIME, check=False,
    )  # fmt: skip
    print(f"rodlift {rodlift.__version__}: rodlift mcp exits {done.returncode}: {done.stderr}")
    assert (done.returncode, done.stdout) == (3, ""), done
    assert done.stderr.startswith("rodlift mcp: error: the server needs the SDK"), done.stderr
    assert 'pip install "rodlift[mcp]"' in done.stderr, done.stderr
    assert importlib.util.find_spec("matplotlib") is None, "Matplotlib came with the library"
    said = "rodlift.plot was imported without Matplotlib"
    try:
        importlib.import_module("rodlift.plot")
    except ImportError as error:
        said = str(error)
    print(f"import rodlift.plot: {said}")
    assert said.startswith("the plots need Matplotlib"), said
    assert 'pip install "rodlift[plot]"' in said, said


async def _session(command: list[str], log: Path) -> tuple[list[str], dict[str, Any] | None]:
    """The names of the tools that the command lists, and the answer of the call."""
    from mcp import Client, StdioServerParameters  # noqa: PLC0415 - the SDK of the server
    from mcp.client.stdio import stdio_client  # noqa: PLC0415

    with log.open("w", encoding="utf-8") as errors:
        process = stdio_client(
            StdioServerParameters(command=command[0], args=command[1:]), errlog=errors
        )
        async with Client(process) as client:
            listed = await client.list_tools()
            answered = await client.call_tool(*CALL)
    assert answered.is_error is False, answered
    return [tool.name for tool in listed.tools], answered.structured_content


def _serves(command: list[str], *, quiet: bool = True) -> None:
    """The command serves the tools of the snapshot, and answers as the library does."""
    from rodlift._tools import call  # noqa: PLC0415 - from the environment

    with tempfile.TemporaryDirectory() as folder:
        log = Path(folder) / "server.log"
        listed, answered = asyncio.run(asyncio.wait_for(_session(command, log), TIME))
        said = log.read_text(encoding="utf-8")
    print(f"{' '.join(command)}: {len(listed)} tools")
    if said:
        print(f"its standard error:\n{said}")
    assert listed == LISTED, listed
    assert answered == call(*CALL), answered
    assert not (quiet and said), said


def server(command: list[str]) -> None:
    """The server of an environment with ``rodlift-mcp``, started by ``command``."""
    import rodlift  # noqa: PLC0415

    assert "site-packages" in str(rodlift.__file__), rodlift.__file__
    found = shutil.which(command[0], path=str(COMMANDS))
    assert found is not None, f"no command {command[0]} in {COMMANDS}"
    version = subprocess.run(
        [found, "--version"], capture_output=True, text=True, timeout=TIME, check=False
    )  # of the program alone: ``rodlift mcp`` takes no option
    print(version.stdout.strip())
    assert version.returncode == 0, version
    assert f"{command[0]} {rodlift.__version__}" in version.stdout, version.stdout
    _serves([found, *command[1:]])


def local_bundle(file: Path, wheels: list[Path], written: Path) -> None:
    """Write the bundle ``file`` as ``written``, with the wheels in the place of PyPI's."""
    names = sorted(wheel.name.partition("-")[0].replace("_", "-") for wheel in wheels)
    assert names == ["rodlift", "rodlift-mcp"], names
    overrides = ", ".join(
        json.dumps(f"{wheel.name.partition('-')[0].replace('_', '-')} @ {wheel.as_uri()}")
        for wheel in wheels
    )
    with zipfile.ZipFile(file) as archive, zipfile.ZipFile(written, "w") as copy:
        assert "[tool.uv]" not in archive.read("pyproject.toml").decode("utf-8")
        for member in archive.infolist():
            content = archive.read(member)
            if member.filename == "pyproject.toml":
                added = f"\n[tool.uv]\noverride-dependencies = [{overrides}]\n"
                content += added.encode("utf-8")
            copy.writestr(member, content, compress_type=zipfile.ZIP_DEFLATED)
    print(f"{written}: the bundle of {file.name}, with {', '.join(names)} of the wheels given")


def bundle(file: Path, wheels: list[Path]) -> None:
    """The bundle, unpacked and started as its manifest says, from the wheels given."""
    import rodlift  # noqa: PLC0415

    with tempfile.TemporaryDirectory() as folder:
        written = Path(folder) / file.name
        local_bundle(file, wheels, written)  # the file of the check by hand
        unpacked = Path(folder) / "rodlift"
        with zipfile.ZipFile(written) as archive:
            archive.extractall(unpacked)  # of the build job of this run
        manifest = json.loads((unpacked / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["version"] == rodlift.__version__, manifest["version"]
        assert [tool["name"] for tool in manifest["tools"]] == LISTED
        started = manifest["server"]["mcp_config"]
        command = [started["command"], *started["args"]]
        command = [word.replace("${__dirname}", str(unpacked)) for word in command]
        _serves(command, quiet=False)  # uv says on the standard error what it installs


def main(arguments: list[str]) -> None:
    what, *rest = arguments
    if what == "library":
        library()
    elif what == "server":
        server(rest)
    elif what == "bundle":
        bundle(Path(rest[0]).resolve(), [Path(each).resolve() for each in rest[1:]])
    elif what == "local-bundle":
        file = Path(rest[0]).resolve()
        written = file.with_name(f"{file.stem}-local{file.suffix}")
        local_bundle(file, [Path(each).resolve() for each in rest[1:]], written)
    else:
        raise SystemExit(f"installed.py: no check named {what!r}")


if __name__ == "__main__":
    main(sys.argv[1:])
