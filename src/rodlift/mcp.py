"""The server of rodlift for AI assistants, over the Model Context Protocol (MCP).

An assistant that has this server calls the calculations of rodlift as tools: it fills in
the arguments, rodlift computes, and the answer carries the method, its status and its
warnings. ``pip install rodlift-mcp``, or ``pip install "rodlift[mcp]"``, adds the SDK of
the protocol, which this module needs when it runs and the rest of rodlift never
imports, and the command ``rodlift-mcp``: the distribution ``rodlift-mcp`` has no code of
its own, and its command is this module.

- The command ``rodlift-mcp``, or ``python -m rodlift.mcp``, is :func:`main`: the server
  on the standard input and output, which is how an assistant starts a server on the
  user's machine. ``rodlift mcp``, of the command-line program, starts the same.
- :func:`server` gives the same server to a program that runs it some other way, over a
  transport of the SDK or in memory in a test.

The tools, the rules that each one follows and the form of an answer are those of the
guide *rodlift from an AI assistant*. An answer is the JSON that the command-line program
writes for the same calculation.
"""

from __future__ import annotations

import argparse
import contextlib
import gc
import importlib.metadata
import logging
import signal
import sys
from collections.abc import Iterator, Sequence
from typing import TYPE_CHECKING, Any, Final

from rodlift import __version__
from rodlift._data import bounded, short
from rodlift._tools import ANNOTATIONS, INSTRUCTIONS, TOOLS, call, input_schema, output_schema
from rodlift._tools import text_of as _text_of
from rodlift.exceptions import RodliftError

if TYPE_CHECKING:
    from mcp.server import Server, ServerRequestContext
    from mcp.types import (
        CallToolRequestParams,
        CallToolResult,
        ListToolsResult,
        PaginatedRequestParams,
    )

__all__ = ["main", "server"]

_NAME: Final = "rodlift"
_DESCRIPTION: Final = (
    "Calculations of rodlift, a Python library of published methods of production "
    "engineering: black-oil fluid properties, multiphase flow in wells, inflow and "
    "sucker-rod pumping."
)
_SITE: Final = "https://rodlift.andrefellipelabs.com"
_GUIDE: Final = f"{_SITE}/latest/mcp/"
_ISSUES: Final = "https://github.com/andrefellipe/rodlift/issues"
_SDK: Final = "mcp"
_NEEDS_THE_SDK: Final = (
    "the server needs the SDK of the Model Context Protocol, which rodlift installs with "
    'its extra "mcp": pip install "rodlift[mcp]"'
)
_DEFECT: Final = (
    "rodlift failed in the tool {name}: this is a defect of rodlift, and the same call "
    "fails again. A value of the arguments that is far from any well, as one given in "
    "another unit than the unit named, can be what the calculation failed on: check the "
    f"values. The log of the server has the error. Please report it at {_ISSUES}, with "
    "the arguments of the call."
)
"""What a model reads where a tool raised what is no refusal of the library.

The arithmetic of a flow correlation fails on a number far from any well, such as a rate
of 1e300 m³/d, where the library would refuse the number or answer with a status: the
arguments can be the reason, and the text says what to look at.
"""
_AT_A_TERMINAL: Final = (
    "the server reads the messages of the Model Context Protocol on its standard input, "
    "where an assistant writes them: it is the assistant that starts this command "
    f"({_GUIDE}). Ctrl-C stops it."
)

_NO_STREAMS: Final = (
    "the server speaks on the standard input and output, and this process has not both"
)
_TEXT_ALONE: Final = (
    "the server reads and writes bytes on the standard input and output, and in this "
    "process one of them is a stream of text alone"
)

_OK: Final = 0
_REFUSED: Final = 2
_CANNOT_SERVE: Final = 3

_LOG: Final = logging.getLogger(__name__)


def server() -> Server[Any]:
    """The server of rodlift: its tools, for a transport of the SDK to serve.

    Each call builds a new server. It keeps nothing between two requests.

    Returns
    -------
    mcp.server.Server
        The low-level server of the SDK, named ``rodlift``, with the version of rodlift
        and the instructions that a model reads. It lists the tools in the same order
        at every request and in one page, each with its title, its description, the JSON
        Schema of its arguments and of its answer, and the annotations of a tool that
        only computes. A request for the page after a cursor is an error of the protocol.
        A call runs on a worker thread. Its answer is the structured content, and the
        same JSON is the text. An argument that rodlift refuses is a result marked as
        an error, with the message of the library and nothing else; so is a defect of
        rodlift, with a message that does not have the text of the exception, which
        goes to the log ``rodlift.mcp``. A name that is not a tool is an error of the
        protocol.

    Raises
    ------
    ImportError
        If the SDK is not installed. The message says how to install it.
    """
    try:
        from mcp import MCPError, types  # noqa: PLC0415 - imported on demand
        from mcp.server import Server  # noqa: PLC0415
    except ImportError as error:  # not installed, or a version that rodlift does not work with
        raise ImportError(f"{_NEEDS_THE_SDK} ({error})") from error
    import anyio  # noqa: PLC0415 - which the SDK brings

    tools = [
        types.Tool(
            name=tool.name,
            title=tool.title,
            description=tool.description,
            input_schema=input_schema(tool),
            output_schema=output_schema(tool),
            annotations=types.ToolAnnotations.model_validate(dict(ANNOTATIONS)),
        )
        for tool in TOOLS.values()
    ]

    def failed(message: str) -> CallToolResult:
        """A result that says why the call has no answer, for the model to read."""
        text = types.TextContent(type="text", text=bounded(message))
        return types.CallToolResult(content=[text], is_error=True)

    async def list_tools(
        _: ServerRequestContext[Any], asked: PaginatedRequestParams | None
    ) -> ListToolsResult:
        if asked is not None and asked.cursor is not None:
            # The list is one page, so no cursor is one that this server gave out.
            reason = "the tools are listed in one page, without a cursor"
            message = f"Invalid cursor: {short(asked.cursor)} ({reason})"
            raise MCPError(types.INVALID_PARAMS, bounded(message))
        return types.ListToolsResult(tools=list(tools))

    async def call_tool(
        _: ServerRequestContext[Any], asked: CallToolRequestParams
    ) -> CallToolResult:
        name = asked.name
        if name not in TOOLS:
            raise MCPError(types.INVALID_PARAMS, bounded(f"Unknown tool: {short(name)}"))
        try:
            # On a thread, so that a long calculation does not keep the server from
            # answering. What the library reports is collected in the context of the
            # call (rodlift._report), which the thread gets a copy of: two calls at once
            # do not see each other's warnings.
            written = await anyio.to_thread.run_sync(call, name, asked.arguments)
        except RodliftError as error:
            return failed(str(error))
        except Exception:
            _LOG.exception("the tool %s failed", name)
            return failed(_DEFECT.format(name=name))
        text = types.TextContent(type="text", text=_text_of(written))
        return types.CallToolResult(content=[text], structured_content=written)

    return Server(
        _NAME,
        version=__version__,
        title=_NAME,
        description=_DESCRIPTION,
        instructions=INSTRUCTIONS,
        website_url=_SITE,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )


async def _serve(built: Server[Any]) -> None:
    """Serve one client on the standard input and output, until it closes the input."""
    from mcp.server.stdio import stdio_server  # noqa: PLC0415 - as in server()

    async with stdio_server() as (read, write):
        await built.run(read, write, built.create_initialization_options())


def _served(built: Server[Any], program: str) -> int:
    """Serve on the standard input and output, and return the exit status of the command.

    The errors of the two streams come out of the tasks that read and write them, in a
    group. A client that went away before it read an answer is no error, and has nobody
    to tell. Any other error of a stream is said in one line. What else comes out is a
    defect, and is left as Python shows it.

    An output that fails is found when an answer is written to it, and the transport of
    the SDK ends when its input next moves, with a line or with its end: the thread that
    waits there for a line cannot be interrupted.
    """
    import anyio  # noqa: PLC0415 - which the SDK brings: server() has imported it

    status = _OK
    a_stream_failed = False
    try:
        anyio.run(_serve, built)
    except* BrokenPipeError:
        a_stream_failed = True
    except* OSError as failed:
        reasons = dict.fromkeys(_why(error) for error in _leaves(failed))  # each once
        _say(f"{program}: error: the standard input or output failed: {'; '.join(reasons)}")
        status = _CANNOT_SERVE
        a_stream_failed = True
    if a_stream_failed:  # after the handlers, which keep the frames of the transport alive
        _forget_what_could_not_be_written()
    return status


def _forget_what_could_not_be_written() -> None:
    """Free the writer of the SDK now, without a word about what it could not write.

    After a stream has failed, the transport of the SDK leaves a writer that still holds
    the answer that could not be written. Python writes it once more when it frees the
    writer, which fails again, and from Python 3.14 on that failure is reported on the
    standard error, whenever the collector comes to the writer. The command has already
    said what happened to the stream, or has nobody to tell. So the writer is freed here,
    and an error of the system at a finalization is dropped during this one collection.
    Whatever else a finalizer raises goes to the hook of the process, which is put back.
    """
    before = sys.unraisablehook

    def hook(unraisable: sys.UnraisableHookArgs, /) -> None:
        if not issubclass(unraisable.exc_type, OSError):
            before(unraisable)

    sys.unraisablehook = hook
    try:
        gc.collect()
    finally:
        sys.unraisablehook = before


@contextlib.contextmanager
def _stopped_by_an_interrupt() -> Iterator[None]:
    """Give the interrupt signal the action of the system in this block: to end the process.

    With the handler of Python, Ctrl-C would stop the server only when the next line
    arrived on the standard input: the thread that waits for that line cannot be
    interrupted, and Python waits for it. Outside the main thread, where a handler
    cannot be set and the signal does not arrive, nothing is changed.
    """
    try:
        before = signal.signal(signal.SIGINT, signal.SIG_DFL)
    except ValueError:  # not the main thread
        yield
        return
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, before)


def _leaves(group: BaseExceptionGroup[Any]) -> Iterator[BaseException]:
    """The errors of a group, at any depth."""
    for error in group.exceptions:
        if isinstance(error, BaseExceptionGroup):
            yield from _leaves(error)
        else:
            yield error


def _why(error: BaseException) -> str:
    """The words of the system for an error of a stream, or the name of an error without any."""
    return str(getattr(error, "strerror", None) or error) or type(error).__name__


def _say(line: str) -> None:
    """Write a line for a person to the standard error, if there is one that takes it."""
    with contextlib.suppress(OSError, ValueError):
        if sys.stderr is not None:
            print(line, file=sys.stderr)


def _versions() -> str:
    """The versions of rodlift and of the SDK, for ``--version`` and for a report."""
    try:
        sdk = f"{_SDK} {importlib.metadata.version(_SDK)}"
    except importlib.metadata.PackageNotFoundError:
        sdk = f"{_SDK} is not installed"
    return f"rodlift-mcp {__version__} ({sdk})"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rodlift-mcp",
        allow_abbrev=False,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=(
            "The server of rodlift for AI assistants, over the Model Context Protocol:\n"
            "the calculations of rodlift as tools that an assistant calls.\n"
            f"{_GUIDE}"
        ),
        epilog=(
            "The command takes no argument. It speaks the protocol on its standard input\n"
            "and output, and writes what it has to say for a person to the standard\n"
            "error: an assistant starts it, and it runs until the assistant closes its\n"
            "input. The exit status is 0 then, 2 for a command line that is refused, 3\n"
            "where the server cannot serve (the SDK of the protocol is not installed:\n"
            'pip install "rodlift[mcp]"; or the standard input or output is missing, is\n'
            "not a stream of bytes, or fails). Ctrl-C ends the process at once."
        ),
    )
    parser.add_argument("--version", action="version", version=_versions())
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command ``rodlift-mcp``: the server on the standard input and output.

    Parameters
    ----------
    argv
        The arguments, without the name of the program. Those of the process by default.
        The command takes ``--help`` and ``--version`` and nothing else.

    Returns
    -------
    int
        0 when the client has closed the standard input or has gone away, or after
        ``--help`` and ``--version``; 2 for a command line that is refused; 3 if the
        server cannot serve, with one line on the standard error that says why: the SDK
        is not installed, or the standard input or output is missing, is not a stream
        of bytes, or fails.

    Notes
    -----
    While it serves, the interrupt signal has the action of the system: Ctrl-C ends the
    process at once, and raises no ``KeyboardInterrupt``. The server keeps nothing that
    an interruption could leave half done.

    An output that fails is found when an answer is written to it, and the command then
    ends when its input next moves, with a line or with its end. A client that has gone
    away has closed both, so the command ends at once.
    """
    try:
        _parser().parse_args(argv)
    except SystemExit as stop:  # of argparse: 0 after --help and --version, 2 for an error
        return stop.code if isinstance(stop.code, int) else _REFUSED
    return _start("rodlift-mcp")


def _start(program: str) -> int:
    """Serve on the standard input and output, as the command ``program``: its exit status.

    What :func:`main` does once its command line is read, and what ``rodlift mcp`` of the
    command-line program does: ``program`` begins each line that is written for a person.
    """
    try:
        built = server()
    except ImportError as error:
        _say(f"{program}: error: {error}")
        return _CANNOT_SERVE
    if sys.stdin is None or sys.stdout is None:
        _say(f"{program}: error: {_NO_STREAMS}")
        return _CANNOT_SERVE
    if not (hasattr(sys.stdin, "buffer") and hasattr(sys.stdout, "buffer")):
        _say(f"{program}: error: {_TEXT_ALONE}")  # the transport of the SDK takes the bytes
        return _CANNOT_SERVE
    if sys.stdin.isatty():
        _say(f"{program}: {_AT_A_TERMINAL}")
    with _stopped_by_an_interrupt():
        return _served(built, program)


if __name__ == "__main__":
    sys.exit(main())
