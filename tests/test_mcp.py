"""The server of rodlift for AI assistants, through a client of the protocol (#184, #185).

``rodlift.mcp`` publishes the tools of ``rodlift._tools`` over the Model Context Protocol
with the SDK of the protocol, which these tests need: without it they are skipped, and
``tests/test_release_metadata.py`` holds that the environments of the tests install it.
What a tool computes and what it refuses is tested without the SDK in
``tests/test_tools.py``. These tests hold what the server adds:

- what a client reads of the server: its name, its version, its instructions, and the
  tools as ``tests/mcp.json`` has them, in their order, in both forms of the protocol
  that the SDK speaks;
- the result of a call: the answer of the library to the last digit as the structured
  content, and the same JSON as the text;
- the errors: a refusal of the library is a result marked as an error with its message, a
  defect is one that does not have the text of the exception, a name that is no tool is
  an error of the protocol;
- two calls at once, each with its own warnings;
- the command ``rodlift-mcp``: its options, its exit statuses, what it says where the
  SDK is not installed, and the server as a process on its standard input and output.
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import gc
import importlib.metadata
import io
import json
import logging
import os
import runpy
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Final, TypeVar, cast

import numpy as np
import pytest

# The SDK comes with the extra: pip install "rodlift[mcp]". In CI a step of the jobs
# ``test`` imports it, so that these tests cannot skip themselves there unseen
# (tests/test_ci_configuration.py).
pytest.importorskip("mcp")

import anyio
from mcp import Client, MCPError, StdioServerParameters, types
from mcp.client.stdio import stdio_client
from mcp.shared.message import SessionMessage

import rodlift
from rodlift import _cli, _data, _tools
from rodlift import mcp as rodlift_mcp
from rodlift._calculations import Answer, fluid_properties
from rodlift._tools import INSTRUCTIONS, MOST_VALUES, TOOLS, call, text_of
from rodlift.case import FORMAT_VERSION, Case
from rodlift.exceptions import InvalidInputError
from rodlift.pvt import BlackOil
from tool_arguments import FLUID as FLOWING
from tool_arguments import (
    RATE,
    SHALLOW,
    SHALLOW_INFLOW,
    VALID_FLOW,
    VALID_ROD_PUMP,
    WELL,
)

Result = TypeVar("Result")

SNAPSHOT: Final = json.loads(Path(__file__).with_name("mcp.json").read_text(encoding="utf-8"))


def request(identifier: int | str, method: str, **params: Any) -> bytes:
    """One request of the protocol, as the line that a client writes."""
    message = {"jsonrpc": "2.0", "id": identifier, "method": method, "params": params}
    return json.dumps(message).encode("utf-8") + b"\n"


#: The first request of a client that starts with a handshake, for the tests that write
#: to the server themselves. What the SDK writes is in the tests that use its client.
INITIALIZE: Final = request(
    1,
    "initialize",
    protocolVersion="2025-11-25",
    capabilities={},
    clientInfo={"name": "the tests of rodlift", "version": "0"},
)
TOOLS_LIST: Final = request(2, "tools/list")
HANDSHAKE: Final = INITIALIZE + b'{"jsonrpc": "2.0", "method": "notifications/initialized"}\n'
#: What a request of the newest form of the protocol says of its client, without a handshake.
OF_THE_CLIENT: Final[dict[str, Any]] = {
    "_meta": {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientInfo": {"name": "the tests of rodlift", "version": "0"},
        "io.modelcontextprotocol/clientCapabilities": {},
    }
}
MODES: Final = ("auto", "legacy")
"""The forms of the protocol that the client of the SDK speaks: the newest, and the one
that starts with a handshake, of the clients of before."""

FLUID: Final = BlackOil(api=30.0, gas_sg=0.7, gor=60.0, water_cut=0.4)
FLUID_GIVEN: Final[dict[str, Any]] = {
    "api": 30.0,
    "gas_sg": 0.7,
    "gor": {"value": 60.0, "unit": "m3/m3"},
    "water_cut": 0.4,
}
PRESSURE, TEMPERATURE = 10.0e6, 350.0
ARGUMENTS: Final[dict[str, Any]] = {
    "fluid": FLUID_GIVEN,
    "pressure": {"value": 100.0, "unit": "bar"},
    "temperature": {"value": 350.0, "unit": "K"},
}
IN_OILFIELD_UNITS: Final[dict[str, Any]] = {**ARGUMENTS, "units": {"system": "field"}}
VERY_HIGH: Final = {"value": 2.0e9, "unit": "Pa"}  # beyond the data of two correlations
TOO_COLD: Final = {"value": 250.0, "unit": "K"}  # where one correlation has no value
#: A traverse up the well of *Getting started* from too little pressure at its bottom: it
#: stops where the pressure would fall below atmospheric.
OUT_OF_PRESSURE: Final[dict[str, Any]] = {
    "fluid": FLOWING,
    "well": WELL,
    "liquid_rate": RATE,
    "pressure": {"value": 0.5, "unit": "MPa"},
    "start": "inlet",
    "profile_points": 5,
}
CALLS: Final[tuple[tuple[str, dict[str, Any] | None], ...]] = (
    ("fluid_properties", ARGUMENTS),
    ("fluid_properties", IN_OILFIELD_UNITS),
    ("fluid_properties", {**ARGUMENTS, "pressure": VERY_HIGH}),
    ("fluid_properties", {**ARGUMENTS, "temperature": TOO_COLD}),
    ("methods", None),
    ("methods", {}),
    ("methods", {"kind": "dead_oil_viscosity"}),
    ("methods", {"kind": "pressure_gradient", "method": "beggs_brill", "units": {"angle": "deg"}}),
    # The tools of flow, each with and without what it gives on request.
    *((name, arguments) for name, each in VALID_FLOW.items() for arguments in each),
    *((name, arguments) for name, each in VALID_ROD_PUMP.items() for arguments in each),
    ("pressure_traverse", OUT_OF_PRESSURE),
)


def with_client(scenario: Callable[[Client], Awaitable[Result]], *, mode: str = "auto") -> Result:
    """Run ``scenario`` with a client that is connected to a new server, in this process."""

    async def session() -> Result:
        async with Client(rodlift_mcp.server(), mode=mode) as client:
            return await scenario(client)

    return asyncio.run(session())


def called(
    name: str, arguments: dict[str, Any] | None = None, *, mode: str = "auto"
) -> types.CallToolResult:
    """The result of one call of a tool, through the protocol."""

    async def scenario(client: Client) -> types.CallToolResult:
        return await client.call_tool(name, arguments)

    return with_client(scenario, mode=mode)


def raised(name: str, arguments: dict[str, Any] | None = None, *, mode: str = "auto") -> Exception:
    """The error with which the client answers one call of a tool, in place of a result.

    It is caught where the call is made: outside the session, it is inside the groups of
    the tasks that the session ran.
    """

    async def scenario(client: Client) -> Exception:
        try:
            await client.call_tool(name, arguments)
        except (MCPError, RuntimeError) as error:
            return error
        raise AssertionError(f"the call of {name} was answered")

    return with_client(scenario, mode=mode)


def text_alone(result: types.CallToolResult) -> str:
    """The text of a result, which is its only content."""
    (content,) = result.content
    assert isinstance(content, types.TextContent)
    return content.text


def as_published(tool: types.Tool) -> dict[str, Any]:
    """What a client read of a tool, in the names of the snapshot."""
    assert tool.annotations is not None
    hints = tool.annotations.model_dump(by_alias=True)
    assert hints.pop("title") is None  # the title of a tool is its own field
    return {
        "name": tool.name,
        "title": tool.title,
        "description": tool.description,
        "input_schema": tool.input_schema,
        "output_schema": tool.output_schema,
        "annotations": hints,
    }


def in_the_snapshot() -> list[dict[str, Any]]:
    """The tools as ``tests/mcp.json`` has them, in their order."""
    return [
        {
            "name": name,
            **{key: said[key] for key in ("title", "description", "input_schema", "output_schema")},
            "annotations": SNAPSHOT["annotations"],
        }
        for name, said in SNAPSHOT["tools"].items()
    ]


# --------------------------------------------------------------------------- #
# What a client reads of the server
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(("mode", "protocol"), [("auto", "2026-07-28"), ("legacy", "2025-11-25")])
def test_the_server_says_who_it_is_in_both_forms_of_the_protocol(mode: str, protocol: str) -> None:
    async def scenario(client: Client) -> tuple[Any, ...]:
        return (
            client.protocol_version,
            client.server_info,
            client.instructions,
            client.server_capabilities,
        )

    version, info, instructions, capabilities = with_client(scenario, mode=mode)
    assert version == protocol
    assert (info.name, info.title, info.version) == ("rodlift", "rodlift", rodlift.__version__)
    assert info.website_url == "https://rodlift.andrefellipelabs.com"
    assert info.description.startswith("Calculations of rodlift, a Python library of published")
    assert instructions == INSTRUCTIONS == SNAPSHOT["instructions"]
    # Tools, whose list does not change while the server runs, and nothing else.
    offered = capabilities.model_dump(exclude_none=True)
    assert offered == {"tools": {"list_changed": False}}


@pytest.mark.stored_output
@pytest.mark.parametrize("mode", MODES)
def test_the_tools_are_listed_as_the_snapshot_has_them_in_their_order(mode: str) -> None:
    async def scenario(client: Client) -> list[types.ListToolsResult]:
        return [await client.list_tools(), await client.list_tools()]

    first, second = with_client(scenario, mode=mode)
    assert [as_published(tool) for tool in first.tools] == in_the_snapshot()
    assert [tool.name for tool in first.tools] == list(TOOLS) == list(SNAPSHOT["tools"])
    assert second.tools == first.tools
    assert first.next_cursor is None  # one page
    for tool in first.tools:
        assert tool.title
        assert tool.annotations is not None
        assert tool.annotations.read_only_hint is True
        assert tool.annotations.open_world_hint is False
        assert tool.output_schema is not None
        assert tool.icons is None
        assert tool.execution is None


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("cursor", ["abc", "", "0", "x" * 5000])
def test_a_cursor_is_an_error_of_the_protocol_since_the_list_is_one_page(
    cursor: str, mode: str
) -> None:
    """The specification asks for this error where a cursor is not one that the server gave."""

    async def scenario(client: Client) -> tuple[Exception, types.ListToolsResult]:
        try:
            await client.list_tools(cursor=cursor)
        except MCPError as error:
            return error, await client.list_tools()  # and the server lists as before
        raise AssertionError("the page after the cursor was listed")

    error, listed = with_client(scenario, mode=mode)
    assert isinstance(error, MCPError)
    assert error.error.code == types.INVALID_PARAMS == -32602
    said = "(the tools are listed in one page, without a cursor)"
    assert error.error.message.startswith("Invalid cursor: ")
    assert error.error.message.endswith(said)
    assert len(error.error.message) < 200
    if len(cursor) < 100:
        assert error.error.message == f"Invalid cursor: {cursor!r} {said}"
    assert [tool.name for tool in listed.tools] == list(TOOLS)


def test_every_call_builds_a_server_of_its_own() -> None:
    first, second = rodlift_mcp.server(), rodlift_mcp.server()
    assert first is not second
    assert (first.name, first.version) == ("rodlift", rodlift.__version__)
    assert first.instructions == INSTRUCTIONS


# --------------------------------------------------------------------------- #
# The result of a call
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("mode", MODES)
def test_a_result_is_the_answer_of_the_tool_and_its_text_is_that_json(mode: str) -> None:
    async def scenario(client: Client) -> list[types.CallToolResult]:
        return [await client.call_tool(name, arguments) for name, arguments in CALLS]

    results = with_client(scenario, mode=mode)
    for (name, arguments), result in zip(CALLS, results, strict=True):
        expected = call(name, arguments)
        assert result.is_error is False, name
        assert result.structured_content == expected
        text = text_alone(result)
        assert text == text_of(expected)
        assert json.loads(text) == expected


def test_the_numbers_of_a_result_are_those_of_the_library_to_the_last_digit() -> None:
    direct = FLUID.properties(PRESSURE, TEMPERATURE)
    result = called("fluid_properties", ARGUMENTS)
    written = result.structured_content
    assert written is not None
    assert (written["rodlift"], written["status"]) == (rodlift.__version__, "ok")
    assert written["methods"] == FLUID.correlations.to_dict()
    assert written["result"]["bubble_point"] == {"value": direct.bubble_point, "unit": "Pa"}
    assert written["result"]["rs"] == {"value": direct.rs, "unit": "m3/m3"}
    assert written["result"]["bo"] == direct.bo
    assert written["result"]["z"] == direct.z
    assert written["result"]["oil_viscosity"] == {"value": direct.oil_viscosity, "unit": "Pa.s"}
    assert written["result"]["oil_compressibility"] == {"value": None, "unit": "1/Pa"}  # saturated
    in_text = json.loads(text_alone(result))["result"]
    assert in_text["bubble_point"]["value"] == direct.bubble_point
    assert in_text["bo"] == direct.bo


def test_a_result_is_what_the_command_writes_for_the_same_calculation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    case = tmp_path / "case.json"
    case.write_text(
        json.dumps({"format_version": FORMAT_VERSION, "fluid": FLUID.to_dict()}),
        encoding="utf-8",
    )
    options = ["--pressure", "100 bar", "--temperature", "350 K", "--units", "field", "--json"]
    assert _cli.main(["fluid", str(case), *options]) == _cli.OK
    of_the_command = json.loads(capsys.readouterr().out)
    assert called("fluid_properties", IN_OILFIELD_UNITS).structured_content == of_the_command
    assert _cli.main(["methods", "oil_fvf", "--json"]) == _cli.OK
    of_the_command = json.loads(capsys.readouterr().out)
    assert called("methods", {"kind": "oil_fvf"}).structured_content == of_the_command


def test_an_overflow_is_said_by_the_server_as_by_the_command(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """NumPy warns of it, and who reads an answer of the server sees no warning of NumPy."""

    def overflows(case: Case, *, pressure: float, temperature: float) -> Answer:
        np.float64(1e308) * np.float64(1e308)
        return fluid_properties(case, pressure=pressure, temperature=temperature)

    for module in (_cli, _tools):
        monkeypatch.setattr(module, "fluid_properties", overflows)
    case = json.dumps({"format_version": FORMAT_VERSION, "fluid": FLUID.to_dict()})
    monkeypatch.setattr(sys, "stdin", io.StringIO(case))
    options = ["--pressure", "100 bar", "--temperature", "350 K", "--units", "field", "--json"]
    assert _cli.main(["fluid", "-", *options]) == _cli.OK
    of_the_command = json.loads(capsys.readouterr().out)
    with pytest.warns(RuntimeWarning, match="^overflow encountered in the arithmetic"):
        of_the_server = called("fluid_properties", IN_OILFIELD_UNITS).structured_content
    assert [said["category"] for said in of_the_command["warnings"]] == ["RuntimeWarning"]
    assert of_the_server == of_the_command


def test_a_status_that_is_not_ok_is_an_answer_and_not_an_error() -> None:
    """The case that does not succeed: the model reads why in the status and the message."""
    result = called("fluid_properties", {**ARGUMENTS, "temperature": TOO_COLD})
    assert result.is_error is False
    written = result.structured_content
    assert written is not None
    assert (written["status"], written["result"]) == ("out_of_correlation_domain", None)
    assert written["message"].startswith("Beggs-Robinson dead-oil viscosity has no finite value")
    assert json.loads(text_alone(result)) == written


def test_a_traverse_that_stopped_is_an_answer_with_where_it_stopped() -> None:
    result = called("pressure_traverse", OUT_OF_PRESSURE)
    assert result.is_error is False
    written = result.structured_content
    assert written is not None
    assert (written["command"], written["status"]) == ("traverse", "below_atmospheric")
    assert written["message"] == (
        "the pressure would fall below atmospheric before the end of the pipe"
    )
    assert written["result"]["end_pressure"] == {"value": None, "unit": "Pa"}
    assert 200.0 < written["result"]["last_distance"]["value"] < 300.0
    assert len(written["result"]["profile"]["pressure"]["value"]) == 5
    assert [said["category"] for said in written["warnings"]] == ["RodliftWarning"]
    assert written == call("pressure_traverse", OUT_OF_PRESSURE)


def test_every_tool_of_the_server_is_among_the_calls_of_these_tests() -> None:
    assert {name for name, _ in CALLS} == set(TOOLS)


def test_the_warnings_of_the_library_are_in_the_result() -> None:
    result = called("fluid_properties", {**ARGUMENTS, "pressure": VERY_HIGH})
    written = result.structured_content
    assert written is not None
    assert [said["category"] for said in written["warnings"]] == [
        "UnitsWarning",
        "CorrelationRangeWarning",
        "ConvergenceWarning",
    ]
    assert written["warnings"][0]["message"].startswith("pressure = 2e+09 Pa is outside")


def test_the_client_checks_an_answer_against_the_schema_that_the_server_publishes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With a validator that is not the one of these tests: an answer that passes is valid."""
    valid = call("methods", {"kind": "oil_fvf"})
    without_its_status = {key: value for key, value in valid.items() if key != "status"}
    monkeypatch.setattr(rodlift_mcp, "call", lambda name, arguments: without_its_status)
    error = raised("methods", {"kind": "oil_fvf"})
    assert isinstance(error, RuntimeError)
    assert str(error).startswith("Invalid structured content returned by tool methods")


# --------------------------------------------------------------------------- #
# The errors
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("fluid_properties", {**ARGUMENTS, "pressure": 100.0}),
        ("fluid_properties", {**ARGUMENTS, "pressure": "100 bar"}),
        ("fluid_properties", {**ARGUMENTS, "pressure": {"value": 100.0, "unit": "m"}}),
        ("fluid_properties", {"fluid": FLUID_GIVEN}),
        ("fluid_properties", None),
        ("fluid_properties", {**ARGUMENTS, "case": {}}),
        ("fluid_properties", {**ARGUMENTS, "fluid": {**FLUID_GIVEN, "api": -5.0}}),
        ("fluid_properties", {**ARGUMENTS, "units": {"system": "metric"}}),
        ("fluid_properties", {**ARGUMENTS, "units": None}),
        ("methods", {"kind": "viscosity"}),
        ("methods", {"method": "standing"}),
        ("methods", {"units": {"system": [0] * MOST_VALUES}}),
        ("pressure_traverse", {**OUT_OF_PRESSURE, "start": "bottom"}),
        ("pressure_traverse", {**OUT_OF_PRESSURE, "liquid_rate": 54.0}),
        ("pressure_traverse", {**OUT_OF_PRESSURE, "method": "beggs"}),
        ("temperature_profile", {}),
        ("temperature_profile", {"well": SHALLOW, "liquid_rate": RATE}),
        ("inflow", {"inflow": SHALLOW_INFLOW, "curve_points": 1000}),
        ("inflow", {"inflow": {**SHALLOW_INFLOW, "type": "Vogel"}}),
        (
            "operating_point",
            {
                "fluid": FLOWING,
                "well": {k: v for k, v in SHALLOW.items() if k != "wellhead_pressure"},
                "inflow": SHALLOW_INFLOW,
            },
        ),
        (
            "operating_point",
            {"fluid": FLOWING, "well": SHALLOW, "inflow": SHALLOW_INFLOW, "curves": 1},
        ),
    ],
)
def test_what_the_library_refuses_is_an_error_with_its_message_and_nothing_else(
    name: str, arguments: dict[str, Any] | None, mode: str
) -> None:
    with pytest.raises(InvalidInputError) as refusal:
        call(name, arguments)
    result = called(name, arguments, mode=mode)
    assert result.is_error is True
    assert result.structured_content is None
    assert text_alone(result) == str(refusal.value)
    assert "Traceback" not in text_alone(result)


def test_a_number_that_json_does_not_have_reaches_no_calculation() -> None:
    """Infinity and NaN are not JSON: what the client sends of them is refused as a null."""
    for odd in (float("inf"), float("nan")):
        result = called("fluid_properties", {**ARGUMENTS, "pressure": {"value": odd, "unit": "Pa"}})
        assert result.is_error is True
        assert text_alone(result) == "pressure.value: must be one number, got null"


def test_a_long_message_of_the_library_is_cut_in_the_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The reader keeps its refusals short. A class or a parser writes what it likes."""

    def refusing(name: str, arguments: object) -> dict[str, Any]:
        raise InvalidInputError("begins " + "x" * 1_000_000 + " ends")

    monkeypatch.setattr(rodlift_mcp, "call", refusing)
    result = called("methods", {})
    assert result.is_error is True
    text = text_alone(result)
    assert len(text) <= 1000
    assert text.startswith("begins xxx")
    assert text.endswith("xxx ends")
    assert " ... " in text


def test_a_defect_of_rodlift_is_an_error_without_the_text_of_the_exception(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(name: str, arguments: object) -> dict[str, Any]:
        raise ZeroDivisionError("what is in /home/someone/private.json")

    monkeypatch.setattr(rodlift_mcp, "call", broken)
    with caplog.at_level(logging.ERROR, logger="rodlift.mcp"):
        result = called("methods", {"kind": "oil_fvf"})
    assert result.is_error is True
    assert result.structured_content is None
    assert text_alone(result) == (
        "rodlift failed in the tool methods: this is a defect of rodlift, and the same call "
        "fails again. A value of the arguments that is far from any well, as one given in "
        "another unit than the unit named, can be what the calculation failed on: check the "
        "values. The log of the server has the error. Please report it at "
        "https://github.com/andrefellipe/rodlift/issues, with the arguments of the call."
    )
    (record,) = [each for each in caplog.records if each.name == "rodlift.mcp"]
    assert record.levelno == logging.ERROR
    assert record.getMessage() == "the tool methods failed"
    assert record.exc_info
    assert isinstance(record.exc_info[1], ZeroDivisionError)
    assert "private.json" in caplog.text  # the log has the error, and the result does not


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("name", ["nothing", "fluid", "Methods", "", "x" * 5000])
def test_a_name_that_is_no_tool_is_an_error_of_the_protocol(name: str, mode: str) -> None:
    error = raised(name, {}, mode=mode)
    assert isinstance(error, MCPError)
    assert error.error.code == types.INVALID_PARAMS == -32602
    assert error.error.message.startswith("Unknown tool: ")
    assert len(error.error.message) < 200
    if len(name) < 100:
        assert error.error.message == f"Unknown tool: {name!r}"


# --------------------------------------------------------------------------- #
# Two calls at once
# --------------------------------------------------------------------------- #
def test_two_calls_at_once_have_each_their_own_warnings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Both are inside the calculation at the same time, each on a thread of its own."""
    together = threading.Barrier(2, timeout=60)
    threads: list[int] = []

    def when_both_are_here(case: Case, *, pressure: float, temperature: float) -> Answer:
        threads.append(threading.get_ident())
        together.wait()
        return fluid_properties(case, pressure=pressure, temperature=temperature)

    monkeypatch.setattr(_tools, "fluid_properties", when_both_are_here)
    loud = {**ARGUMENTS, "pressure": VERY_HIGH}

    async def scenario(client: Client) -> list[types.CallToolResult]:
        return list(
            await asyncio.gather(
                client.call_tool("fluid_properties", loud),
                client.call_tool("fluid_properties", ARGUMENTS),
                # While the two wait for each other, the server answers what else it is asked.
                client.call_tool("methods", {"kind": "oil_fvf"}),
            )
        )

    with_warnings, without, meanwhile = with_client(scenario)
    assert len(set(threads)) == 2
    assert threading.get_ident() not in threads
    assert without.structured_content is not None
    assert without.structured_content["warnings"] == []
    assert with_warnings.structured_content is not None
    assert [said["category"] for said in with_warnings.structured_content["warnings"]] == [
        "UnitsWarning",
        "CorrelationRangeWarning",
        "ConvergenceWarning",
    ]
    assert meanwhile.is_error is False
    monkeypatch.undo()
    assert with_warnings.structured_content == call("fluid_properties", loud)
    assert without.structured_content == call("fluid_properties", ARGUMENTS)


def test_of_two_calls_at_once_the_one_that_overflows_says_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The errors of the arithmetic are those of the thread that computes the answer."""
    together = threading.Barrier(2, timeout=60)
    far = {**ARGUMENTS, "temperature": {"value": 351.0, "unit": "K"}}

    def when_both_are_here(case: Case, *, pressure: float, temperature: float) -> Answer:
        together.wait()
        if temperature == 351.0:
            np.float64(1e308) * np.float64(1e308)
        together.wait()  # the other is still computing
        return fluid_properties(case, pressure=pressure, temperature=temperature)

    monkeypatch.setattr(_tools, "fluid_properties", when_both_are_here)

    async def scenario(client: Client) -> list[types.CallToolResult]:
        names = ["fluid_properties", "fluid_properties"]
        return list(await asyncio.gather(*map(client.call_tool, names, (far, ARGUMENTS))))

    with pytest.warns(RuntimeWarning, match="^overflow encountered in the arithmetic"):
        answers = [result.structured_content or {} for result in with_client(scenario)]
    assert [[said["category"] for said in each["warnings"]] for each in answers] == [
        ["RuntimeWarning"],
        [],
    ]


# --------------------------------------------------------------------------- #
# Without the SDK
# --------------------------------------------------------------------------- #
def test_rodlift_and_the_module_of_the_server_are_imported_without_the_sdk() -> None:
    """Nor does the command-line program, whose ``rodlift mcp`` imports the server."""
    code = (
        "import sys\n"
        "import rodlift\n"
        "from rodlift._cli import main as program\n"
        "assert 'rodlift.mcp' not in sys.modules\n"
        "import rodlift.mcp\n"
        "from rodlift.mcp import main, server\n"
        "print(sorted(name for name in ('mcp', 'pydantic', 'anyio', 'jsonschema', 'httpx2')\n"
        "             if name in sys.modules))\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert (done.returncode, done.stdout.strip(), done.stderr) == (0, "[]", "")


def test_without_the_sdk_the_server_says_how_to_install_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setitem(sys.modules, "mcp", None)  # as where the SDK is not installed
    said = (
        "the server needs the SDK of the Model Context Protocol, which rodlift installs with "
        'its extra "mcp": pip install "rodlift[mcp]" ('
    )
    with pytest.raises(ImportError) as error:
        rodlift_mcp.server()
    assert str(error.value).startswith(said)
    assert isinstance(error.value.__cause__, ImportError)
    assert rodlift_mcp.main([]) == 3
    out, err = capsys.readouterr()
    assert out == ""
    assert err.startswith(f"rodlift-mcp: error: {said}")
    assert err.count("\n") == 1
    assert "Traceback" not in err


# --------------------------------------------------------------------------- #
# The command
# --------------------------------------------------------------------------- #
def standard_streams(
    monkeypatch: pytest.MonkeyPatch, given: bytes = b"", *, terminal: bool = False
) -> io.BytesIO:
    """Put ``given`` on the standard input, and return what is written to the standard output.

    Streams that are not those of the process: the server reads and writes them in place.
    """

    class Input(io.TextIOWrapper):
        def isatty(self) -> bool:
            return terminal

    written = io.BytesIO()
    monkeypatch.setattr(sys, "stdin", Input(io.BytesIO(given), encoding="utf-8"))
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(written, encoding="utf-8", newline="\n"))
    return written


def ended_by_itself(command: Callable[[], int]) -> int:
    """The exit status of a command that could wait for ever, which fails the test."""
    statuses: list[int] = []
    thread = threading.Thread(target=lambda: statuses.append(command()), daemon=True)
    thread.start()
    thread.join(60)
    assert statuses, "the command has not ended"
    return statuses[0]


def answers_to(monkeypatch: pytest.MonkeyPatch, lines: bytes) -> list[dict[str, Any]]:
    """What the command writes for a client that writes these lines and closes the input."""
    written = standard_streams(monkeypatch, lines)
    assert ended_by_itself(lambda: rodlift_mcp.main([])) == 0
    return [json.loads(line) for line in written.getvalue().decode("utf-8").splitlines()]


@pytest.mark.parametrize("mode", MODES)
def test_what_was_read_is_answered_before_the_server_ends(
    mode: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A script writes its requests and closes the input, with more calls than run at once."""
    given: list[tuple[str, dict[str, Any]]] = [
        ("methods", {"kind": "oil_fvf"}),
        ("fluid_properties", ARGUMENTS),
        ("fluid_properties", {"fluid": FLUID_GIVEN}),  # refused
        ("nothing", {}),  # an error of the protocol
    ] * 6
    first, more = (HANDSHAKE, {}) if mode == "legacy" else (b"", OF_THE_CLIENT)
    lines = [
        request(k if k % 2 else f"call {k}", "tools/call", name=name, arguments=arguments, **more)
        for k, (name, arguments) in enumerate(given)
    ]
    answers = answers_to(monkeypatch, first + b"".join(lines))
    assert len(answers) == len(given) + (mode == "legacy")
    by_id = {answer["id"]: answer for answer in answers[mode == "legacy" :]}
    for k, (name, arguments) in enumerate(given):
        answer = by_id[k if k % 2 else f"call {k}"]
        if k % 4 == 3:
            assert answer["error"]["message"] == "Unknown tool: 'nothing'"
        elif k % 4 == 2:
            assert answer["result"]["isError"] is True
        else:
            assert answer["result"]["structuredContent"] == call(name, arguments)
    assert capsys.readouterr().err == ""


def test_requests_that_share_an_id_are_all_answered(monkeypatch: pytest.MonkeyPatch) -> None:
    """The protocol gives each its own, and a script of one line may not."""
    one = request(1, "tools/call", name="fluid_properties", arguments=ARGUMENTS)
    text = request("1", "tools/call", name="fluid_properties", arguments=ARGUMENTS)
    answers = answers_to(monkeypatch, HANDSHAKE + 6 * (one + text))
    assert [int(answer["id"]) for answer in answers] == 13 * [1]
    expected = call("fluid_properties", ARGUMENTS)
    assert all(each["result"]["structuredContent"] == expected for each in answers[1:])


@pytest.mark.parametrize("named", [7, "7"])
def test_the_end_of_the_input_waits_for_no_call_that_was_cancelled(
    named: int | str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It gets no answer, and the server ends when its calculation does."""
    began, told = threading.Event(), threading.Event()

    def until_told(case: Case, *, pressure: float, temperature: float) -> Answer:
        began.set()
        assert told.wait(60)
        return fluid_properties(case, pressure=pressure, temperature=temperature)

    monkeypatch.setattr(_tools, "fluid_properties", until_told)
    written = standard_streams(monkeypatch)
    read_end, write_end = os.pipe()
    monkeypatch.setattr(sys, "stdin", open(read_end, encoding="utf-8"))  # noqa: SIM115

    def client() -> None:
        long = request(7, "tools/call", name="fluid_properties", arguments=ARGUMENTS)
        os.write(write_end, HANDSHAKE + long)
        assert began.wait(60)
        cancelled = {"method": "notifications/cancelled", "params": {"requestId": named}}
        os.write(write_end, json.dumps({"jsonrpc": "2.0", **cancelled}).encode() + b"\n")
        os.write(write_end, TOOLS_LIST)
        while b'"id":2' not in written.getvalue():  # the server has read what came before
            time.sleep(0.001)
        os.close(write_end)
        told.set()

    thread = threading.Thread(target=client, daemon=True)
    thread.start()
    assert ended_by_itself(lambda: rodlift_mcp.main([])) == 0
    thread.join(60)
    sys.stdin.close()
    answers = [json.loads(line) for line in written.getvalue().decode("utf-8").splitlines()]
    assert [answer["id"] for answer in answers] == [1, 2]


def test_the_end_of_the_input_waits_for_no_request_that_lasts_as_long_as_the_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The server has no handler for it, and a later version of the SDK may bring one."""
    began: list[str] = []

    async def listens(*_: object) -> types.EmptyResult:
        began.append("listening")
        await asyncio.Event().wait()
        raise AssertionError("nothing ends it but the end of the connection")

    built = rodlift_mcp.server()
    asked = types.SubscriptionsListenRequestParams
    built.add_request_handler("subscriptions/listen", asked, listens)
    listen = request(1, "subscriptions/listen", notifications={}, **OF_THE_CLIENT)
    lines = listen + request(2, "tools/list", **OF_THE_CLIENT)
    written = standard_streams(monkeypatch, lines)
    assert ended_by_itself(lambda: rodlift_mcp._served(built, "rodlift-mcp")) == 0
    assert began == ["listening"]
    answers = [json.loads(line) for line in written.getvalue().decode("utf-8").splitlines()]
    assert [answer["id"] for answer in answers if "result" in answer] == [2]


def test_a_message_of_the_server_that_is_no_answer_settles_no_request() -> None:
    """Such as the progress of a call, which the protocol has and this server does not send."""
    asked = SessionMessage(types.JSONRPCRequest(jsonrpc="2.0", id=1, method="tools/list"))
    progress = SessionMessage(
        types.JSONRPCNotification(jsonrpc="2.0", method="notifications/progress")
    )
    answer = SessionMessage(types.JSONRPCResponse(jsonrpc="2.0", id=1, result={}))

    async def one_request() -> list[object]:
        client, read = anyio.create_memory_object_stream[Any](1)
        write, to_the_client = anyio.create_memory_object_stream[Any](2)
        seen: list[object] = []
        async with client, read, write, to_the_client:
            received, sent = rodlift_mcp._until_answered(read, write)
            await client.send(asked)
            await client.aclose()
            assert await received.receive() is asked

            async def to_the_end() -> None:
                with pytest.raises(anyio.EndOfStream):
                    await received.receive()
                seen.append("the end")

            async with anyio.create_task_group() as group:
                group.start_soon(to_the_end)
                for message in (progress, answer):
                    await anyio.wait_all_tasks_blocked()  # the end has come if it was to come
                    seen.append(message)
                    await sent.send(message)
            assert [to_the_client.receive_nowait() for _ in range(2)] == [progress, answer]
        return seen

    assert anyio.run(one_request) == [progress, answer, "the end"]


def test_a_client_that_has_gone_ends_the_calls_that_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    """At the first answer that cannot be written: nobody would read the others."""
    computed: list[int] = []

    def some_time(case: Case, *, pressure: float, temperature: float) -> Answer:
        computed.append(threading.get_ident())
        time.sleep(0.1)
        return fluid_properties(case, pressure=pressure, temperature=temperature)

    monkeypatch.setattr(_tools, "fluid_properties", some_time)
    calls = [
        request(k, "tools/call", name="fluid_properties", arguments=ARGUMENTS, **OF_THE_CLIENT)
        for k in range(40)
    ]
    standard_streams(monkeypatch, b"".join(calls))
    gone = Failing(BrokenPipeError(errno.EPIPE, os.strerror(errno.EPIPE)))
    in_place = io.TextIOWrapper(cast("io.BufferedWriter", gone), encoding="utf-8")
    monkeypatch.setattr(sys, "stdout", in_place)
    assert ended_by_itself(lambda: rodlift_mcp.main([])) == 0
    assert gone.attempted.is_set()
    assert 1 <= len(computed) < 40


def test_the_command_says_its_version_and_that_of_the_sdk(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert rodlift_mcp.main(["--version"]) == 0
    sdk = importlib.metadata.version("mcp")
    assert capsys.readouterr() == (f"rodlift-mcp {rodlift.__version__} (mcp {sdk})\n", "")

    def not_installed(name: str) -> str:
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(importlib.metadata, "version", not_installed)
    assert rodlift_mcp.main(["--version"]) == 0
    assert capsys.readouterr() == (
        f"rodlift-mcp {rodlift.__version__} (mcp is not installed)\n",
        "",
    )


def test_the_help_says_what_the_command_is_and_its_exit_statuses(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert rodlift_mcp.main(["--help"]) == 0
    out, err = capsys.readouterr()
    assert err == ""
    assert out.startswith(
        "usage: rodlift-mcp [-h] [--version] [--http] [--host HOST] [--port PORT]\n"
    )
    for said in (
        "The server of rodlift for AI assistants, over the Model Context Protocol",
        "https://rodlift.andrefellipelabs.com/latest/mcp/",
        "Without --http, the command speaks the protocol on its standard input and\noutput",
        'pip install "rodlift[mcp]"',
    ):
        assert said in out, said
    assert max(len(line) for line in out.splitlines()) <= 88


@pytest.mark.parametrize("argv", [["--nothing"], ["serve"], ["--vers"], ["--version=1"]])
def test_a_command_line_that_is_not_the_one_of_the_command_is_refused(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert rodlift_mcp.main(argv) == 2
    out, err = capsys.readouterr()
    assert out == ""
    assert err.startswith("usage: rodlift-mcp [-h] [--version] [--http]")
    assert "\nrodlift-mcp: error: " in err


@pytest.mark.parametrize("argv", [["--nothing"], ["serve"], ["--port", "8000"], ["--port", "x"]])
def test_a_refused_command_line_writes_nothing_on_the_output_of_the_protocol(
    argv: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Whatever the standard error is: argparse would write the usage on the output without one."""
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm")  # with colours, for which argparse asks the stream
    closed = io.StringIO()
    closed.close()
    for error in (None, closed):
        monkeypatch.setattr(sys, "stderr", error)
        assert rodlift_mcp.main(argv) == 2
        assert capsys.readouterr().out == ""


def test_a_command_line_that_is_refused_is_said_in_a_line_of_bounded_length(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert rodlift_mcp.main([f"--{'x' * 5000}\n"]) == 2
    usage, _, line = capsys.readouterr().err.rpartition("\nrodlift-mcp: error: ")
    assert usage.startswith("usage: rodlift-mcp [-h]")
    assert line.startswith("unrecognized arguments: --xxx")
    assert len(line) <= _data._LONGEST_MESSAGE + 1  # the end of the line
    assert line.count("\n") == 1


def test_the_command_serves_until_its_input_ends_and_writes_nothing_of_its_own(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    written = standard_streams(monkeypatch)
    collections = collections_of_the_command(monkeypatch)
    assert rodlift_mcp.main([]) == 0
    assert written.getvalue() == b""
    assert capsys.readouterr().err == ""
    assert collections == []  # no stream failed: nothing is left to be freed


def test_at_a_terminal_the_command_says_what_it_waits_for(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    written = standard_streams(monkeypatch, terminal=True)
    assert rodlift_mcp.main([]) == 0
    assert written.getvalue() == b""  # not on the standard output, which is of the protocol
    assert capsys.readouterr().err == (
        "rodlift-mcp: the server reads the messages of the Model Context Protocol on its "
        "standard input, where an assistant writes them: it is the assistant that starts "
        "this command (https://rodlift.andrefellipelabs.com/latest/mcp/). Ctrl-C stops it.\n"
    )


@pytest.mark.parametrize("missing", ["stdin", "stdout"])
def test_without_a_standard_stream_the_command_does_not_start(
    missing: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    standard_streams(monkeypatch)
    monkeypatch.setattr(sys, missing, None)
    assert rodlift_mcp.main([]) == 3
    assert capsys.readouterr().err == (
        "rodlift-mcp: error: the server speaks on the standard input and output, and this "
        "process has not both\n"
    )


@pytest.mark.parametrize("text_alone", ["stdin", "stdout"])
def test_with_a_stream_of_text_alone_the_command_does_not_start(
    text_alone: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A stream without bytes beneath it, as a program that calls the command can put in the
    place of a standard stream: the transport of the SDK reads and writes the bytes."""
    standard_streams(monkeypatch)
    monkeypatch.setattr(sys, text_alone, io.StringIO())
    error = (
        "error: the server reads and writes bytes on the standard input and output, and in "
        "this process one of them is a stream of text alone\n"
    )
    assert rodlift_mcp.main([]) == 3
    assert capsys.readouterr() == ("", f"rodlift-mcp: {error}")
    assert _cli.main(["mcp"]) == 3
    assert capsys.readouterr() == ("", f"rodlift mcp: {error}")


def test_without_a_standard_error_the_command_says_nothing_and_does_not_fail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    standard_streams(monkeypatch, terminal=True)
    monkeypatch.setattr(sys, "stderr", None)
    assert rodlift_mcp.main([]) == 0
    closed = io.StringIO()
    closed.close()
    monkeypatch.setattr(sys, "stderr", closed)
    assert rodlift_mcp.main([]) == 0


def test_while_it_serves_an_interrupt_has_the_action_of_the_system(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ctrl-C ends the process at once: the handler of Python would wait for the next line."""
    import anyio  # noqa: PLC0415 - which the SDK brings

    seen: list[Any] = []

    def serving(*_: object) -> None:
        seen.append(signal.getsignal(signal.SIGINT))

    def failing(*_: object) -> None:
        serving()
        raise ExceptionGroup("of the tasks", [ArithmeticError("a defect")])

    standard_streams(monkeypatch)
    before = signal.getsignal(signal.SIGINT)
    assert before is not signal.SIG_DFL
    monkeypatch.setattr(anyio, "run", serving)
    assert rodlift_mcp.main([]) == 0
    assert signal.getsignal(signal.SIGINT) is before
    monkeypatch.setattr(anyio, "run", failing)
    with pytest.raises(ExceptionGroup, match="of the tasks"):  # a defect is left as it is
        rodlift_mcp.main([])
    assert signal.getsignal(signal.SIGINT) is before
    assert seen == [signal.SIG_DFL, signal.SIG_DFL]


def test_outside_the_main_thread_the_command_serves_and_changes_no_signal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Where Python lets no handler be set, and no interrupt arrives."""
    written = standard_streams(monkeypatch)
    statuses: list[int] = []
    before = signal.getsignal(signal.SIGINT)
    thread = threading.Thread(target=lambda: statuses.append(rodlift_mcp.main([])))
    thread.start()
    thread.join(120)
    assert statuses == [0]
    assert written.getvalue() == b""
    assert signal.getsignal(signal.SIGINT) is before


class Failing(io.BufferedIOBase):
    """The buffer of a standard output whose first write fails, as that of a pipe may."""

    def __init__(self, error: OSError) -> None:
        super().__init__()
        self.error = error
        self.attempted = threading.Event()

    def writable(self) -> bool:
        return True

    def write(self, data: Any) -> int:
        if self.attempted.is_set():
            return len(data)
        self.attempted.set()
        raise self.error


def served_with_an_output_that_fails(
    monkeypatch: pytest.MonkeyPatch,
    error: OSError,
    command: Callable[[], int] = lambda: rodlift_mcp.main([]),
) -> int:
    """The exit status of the command when the answer to its first request cannot be written.

    The input is a pipe that stays open until the server has tried to write, as that of
    a client is: the server does not end before it has found the error. ``command`` is
    ``rodlift-mcp`` unless another is given.
    """
    output = Failing(error)
    read_end, write_end = os.pipe()
    monkeypatch.setattr(sys, "stdin", open(read_end, encoding="utf-8"))  # noqa: SIM115
    in_place = io.TextIOWrapper(cast("io.BufferedWriter", output), encoding="utf-8")
    monkeypatch.setattr(sys, "stdout", in_place)

    def client() -> None:
        os.write(write_end, INITIALIZE)
        output.attempted.wait(120)
        os.close(write_end)

    thread = threading.Thread(target=client)
    thread.start()
    try:
        status = command()
    finally:
        thread.join(120)
        sys.stdin.close()
    assert output.attempted.is_set()
    return status


def collections_of_the_command(monkeypatch: pytest.MonkeyPatch) -> list[None]:
    """One entry for each time that the command frees what a failed stream left."""
    collections: list[None] = []
    monkeypatch.setattr(
        rodlift_mcp, "_forget_what_could_not_be_written", lambda: collections.append(None)
    )
    return collections


def test_a_client_that_went_away_before_it_read_an_answer_is_no_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    collections = collections_of_the_command(monkeypatch)
    gone = BrokenPipeError(errno.EPIPE, os.strerror(errno.EPIPE))
    assert served_with_an_output_that_fails(monkeypatch, gone) == 0
    assert capsys.readouterr().err == ""
    assert collections == [None]


@pytest.mark.parametrize("name", ["rodlift-mcp", "rodlift mcp"])
def test_an_output_that_fails_is_said_in_one_line(
    name: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """In the name of the command that was run."""
    collections = collections_of_the_command(monkeypatch)
    full = OSError(errno.ENOSPC, "No space left on device")
    commands = {
        "rodlift-mcp": lambda: rodlift_mcp.main([]),
        "rodlift mcp": lambda: _cli.main(["mcp"]),
    }
    assert served_with_an_output_that_fails(monkeypatch, full, commands[name]) == 3
    assert capsys.readouterr().err == (
        f"{name}: error: the standard input or output failed: No space left on device\n"
    )
    assert collections == [None]


def test_the_errors_of_the_streams_are_said_once_each_wherever_the_group_has_them(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The tasks of the transport fail in groups, and a group may hold another."""
    import anyio  # noqa: PLC0415 - which the SDK brings

    full = OSError(errno.ENOSPC, "No space left on device")
    gone = BrokenPipeError(errno.EPIPE, "Broken pipe")
    groups = [
        ExceptionGroup("the tasks", [ExceptionGroup("the writer", [full]), OSError(), full]),
        ExceptionGroup("the tasks", [gone, ExceptionGroup("the writer", [full, gone])]),
    ]

    def failing(*_: object) -> None:
        raise groups.pop(0)

    standard_streams(monkeypatch)
    collections = collections_of_the_command(monkeypatch)
    monkeypatch.setattr(anyio, "run", failing)
    assert rodlift_mcp.main([]) == 3
    assert capsys.readouterr().err == (
        "rodlift-mcp: error: the standard input or output failed: No space left on device; "
        "OSError\n"
    )
    assert rodlift_mcp.main([]) == 3  # the client has gone, and the other error is said
    assert capsys.readouterr().err == (
        "rodlift-mcp: error: the standard input or output failed: No space left on device\n"
    )
    assert collections == [None, None]


def test_what_a_failed_stream_left_is_freed_without_a_word(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """From Python 3.14 on, the writer that the SDK leaves would say its error at the exit."""

    class Left:
        """Something that fails when it is freed, and that only the collector frees."""

        def __init__(self, error: Exception) -> None:
            self.error = error
            self.itself = self

        def __del__(self) -> None:
            raise self.error

    gone = BrokenPipeError(errno.EPIPE, "Broken pipe")
    full = OSError(errno.ENOSPC, "No space left on device")
    another = ZeroDivisionError("of a finalizer that is not of a stream")
    ours = (gone, full, another)
    told: list[BaseException | None] = []
    before = sys.unraisablehook

    def hook(unraisable: sys.UnraisableHookArgs, /) -> None:
        if any(unraisable.exc_value is error for error in ours):
            told.append(unraisable.exc_value)
        else:  # of another test: as it would have been told
            before(unraisable)

    monkeypatch.setattr(sys, "unraisablehook", hook)
    for error in ours:
        Left(error)
    rodlift_mcp._forget_what_could_not_be_written()
    assert told == [another]
    assert sys.unraisablehook is hook  # put back
    Left(gone)
    gc.collect()
    assert told == [another, gone]  # and told of everything again


def test_the_module_runs_as_the_command(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["rodlift-mcp", "--version"])
    monkeypatch.delitem(sys.modules, "rodlift.mcp")  # as in a process that has just started
    with pytest.raises(SystemExit) as stop:
        runpy.run_module("rodlift.mcp", run_name="__main__")
    assert stop.value.code == 0
    assert capsys.readouterr().out.startswith(f"rodlift-mcp {rodlift.__version__} (mcp ")


# --------------------------------------------------------------------------- #
# rodlift mcp: the same server, from the command-line program
# --------------------------------------------------------------------------- #
def test_rodlift_mcp_serves_until_its_input_ends_and_says_so_at_a_terminal(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    written = standard_streams(monkeypatch)
    assert _cli.main(["mcp"]) == 0
    assert written.getvalue() == b""
    assert capsys.readouterr().err == ""
    standard_streams(monkeypatch, terminal=True)
    assert _cli.main(["mcp"]) == 0
    assert capsys.readouterr().err == (
        "rodlift mcp: the server reads the messages of the Model Context Protocol on its "
        "standard input, where an assistant writes them: it is the assistant that starts "
        "this command (https://rodlift.andrefellipelabs.com/latest/mcp/). Ctrl-C stops it.\n"
    )


def test_rodlift_mcp_without_the_sdk_or_a_stream_says_why_in_its_own_name(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    standard_streams(monkeypatch)
    monkeypatch.setattr(sys, "stdout", None)
    assert _cli.main(["mcp"]) == 3
    assert capsys.readouterr() == (
        "",
        "rodlift mcp: error: the server speaks on the standard input and output, and this "
        "process has not both\n",
    )
    monkeypatch.setitem(sys.modules, "mcp", None)  # as where the SDK is not installed
    assert _cli.main(["mcp"]) == 3
    out, err = capsys.readouterr()
    assert out == ""
    assert err.startswith(
        "rodlift mcp: error: the server needs the SDK of the Model Context Protocol, which "
        'rodlift installs with its extra "mcp": pip install "rodlift[mcp]" ('
    )
    assert err.count("\n") == 1


def test_the_program_names_the_guide_of_the_server_that_the_server_names() -> None:
    assert _cli._SERVER_GUIDE == rodlift_mcp._GUIDE


# --------------------------------------------------------------------------- #
# The server as a process, on its standard input and output
# --------------------------------------------------------------------------- #
COMMAND: Final = [sys.executable, "-m", "rodlift.mcp"]
COMMANDS: Final = {"rodlift-mcp": COMMAND, "rodlift mcp": [sys.executable, "-m", "rodlift", "mcp"]}
"""The two commands that start the server: that of its own, and that of the program."""


def as_started(command: list[str]) -> StdioServerParameters:
    """What the client of the SDK needs to start ``command`` with the package of this process.

    That client gives a server a few variables of its own environment, and ``PYTHONPATH`` is
    not one of them. Where a run has the package from that variable, as the copies of
    ``tests/mutation.py`` have theirs, the server would be the installed package: a test that
    compares its answers with those of this process would compare two copies of the library.
    """
    here = {name: os.environ[name] for name in ("PYTHONPATH",) if name in os.environ}
    return StdioServerParameters(command=command[0], args=command[1:], env=here)


def test_a_server_of_the_client_has_the_package_path_of_this_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PYTHONPATH", "a/copy/src")
    server = as_started(COMMAND)
    assert (server.command, server.args) == (sys.executable, ["-m", "rodlift.mcp"])
    assert server.env == {"PYTHONPATH": "a/copy/src"}
    monkeypatch.delenv("PYTHONPATH")
    assert as_started(COMMAND).env == {}  # the variables that the client gives, and no other


def started() -> subprocess.Popen[bytes]:
    """The server as a process that has answered the first request of a client."""
    process = subprocess.Popen(
        COMMAND, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    assert process.stdin is not None
    assert process.stdout is not None
    process.stdin.write(INITIALIZE)
    process.stdin.flush()
    answer = json.loads(process.stdout.readline())
    assert answer["result"]["serverInfo"]["name"] == "rodlift"
    return process


def ended(process: subprocess.Popen[bytes]) -> tuple[int, bytes]:
    """The exit status of a process that ends by itself, and what it wrote for a person."""
    assert process.stderr is not None
    try:
        status = process.wait(timeout=120)
        return status, process.stderr.read()
    finally:
        process.kill()
        process.wait()
        for stream in (process.stdin, process.stdout, process.stderr):
            if stream is not None:
                with contextlib.suppress(OSError):
                    stream.close()


# The tools that the process lists are read against the snapshot, so for the record of
# tests/mutation.py this test compares with a stored output (*Tests* in CONTRIBUTING.md).
@pytest.mark.stored_output
@pytest.mark.parametrize("command", COMMANDS)
@pytest.mark.parametrize("mode", MODES)
def test_the_command_serves_a_client_over_its_standard_input_and_output(
    mode: str, command: str, tmp_path: Path
) -> None:
    """What the process answers is what this process computes, to the last digit."""
    log = tmp_path / "server.log"
    started = COMMANDS[command]

    async def session() -> tuple[types.ListToolsResult, list[types.CallToolResult], str]:
        with log.open("w", encoding="utf-8") as errors:
            process = stdio_client(as_started(started), errlog=errors)
            async with Client(process, mode=mode) as client:
                listed = await client.list_tools()
                results = [await client.call_tool(name, arguments) for name, arguments in CALLS]
                refused = await client.call_tool("fluid_properties", {"fluid": FLUID_GIVEN})
                assert client.server_info is not None
                assert client.server_info.version == rodlift.__version__
                assert client.instructions == INSTRUCTIONS
                return listed, results, text_alone(refused)

    listed, results, refused = asyncio.run(session())
    assert [as_published(tool) for tool in listed.tools] == in_the_snapshot()
    for (name, arguments), result in zip(CALLS, results, strict=True):
        expected = call(name, arguments)
        assert result.is_error is False
        assert result.structured_content == expected
        assert text_alone(result) == text_of(expected)
    assert refused == (
        "pressure and temperature are missing: fluid_properties needs fluid, pressure and "
        "temperature"
    )
    assert log.read_text(encoding="utf-8") == ""  # nothing to say: no error, no warning


def test_the_process_ends_quietly_when_its_client_goes_away_before_an_answer() -> None:
    process = started()
    assert process.stdin is not None
    assert process.stdout is not None
    process.stdout.close()  # the client reads no more
    process.stdin.write(TOOLS_LIST)
    process.stdin.flush()
    process.stdin.close()
    status, said = ended(process)
    assert b"Traceback" not in said
    # A pipe that its reader closed is a broken pipe, which is no error. Windows may say
    # of it another error of the system, which the command says in one line.
    assert status in ((0,) if sys.platform != "win32" else (0, 3))
    if status == 0:
        assert said == b""


@pytest.mark.skipif(sys.platform == "win32", reason="a signal of POSIX")
def test_an_interrupt_ends_the_process_at_once_and_says_nothing() -> None:
    """Without the end of the input, for which the handler of Python would wait."""
    process = started()
    process.send_signal(signal.SIGINT)
    assert ended(process) == (-signal.SIGINT, b"")


def test_the_process_ends_when_its_input_is_closed() -> None:
    done = subprocess.run(COMMAND, input=b"", capture_output=True, timeout=120, check=False)
    assert (done.returncode, done.stdout, done.stderr) == (0, b"", b"")


def test_the_process_answers_what_it_has_read_before_it_ends() -> None:
    """As a pipe of a shell leaves it: everything is written, and the input closed."""
    arguments = {"kind": "pump_card"}
    calls = [request(100 + k, "tools/call", name="methods", arguments=arguments) for k in range(50)]
    given = HANDSHAKE + b"".join(calls)
    done = subprocess.run(COMMAND, input=given, capture_output=True, timeout=120, check=False)
    assert (done.returncode, done.stderr) == (0, b"")
    answers = [json.loads(line) for line in done.stdout.splitlines()]
    assert sorted(answer["id"] for answer in answers) == [1, *range(100, 150)]
    expected = call("methods", arguments)
    for answer in answers:
        assert answer["id"] == 1 or answer["result"]["structuredContent"] == expected


def test_a_line_that_is_no_message_does_not_stop_the_process() -> None:
    """What is on the standard output is of the protocol, whatever came in."""
    given = b"this is no message of the protocol\n{}\n[1, 2]\n\xff\xfe\n"
    done = subprocess.run(COMMAND, input=given, capture_output=True, timeout=120, check=False)
    assert done.returncode == 0
    assert b"Traceback" not in done.stderr
    for line in done.stdout.decode("utf-8").splitlines():
        assert json.loads(line)["jsonrpc"] == "2.0"
