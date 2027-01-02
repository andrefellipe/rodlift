"""The server of rodlift for AI assistants, over the Model Context Protocol (MCP).

An assistant that has this server calls the calculations of rodlift as tools: it fills in
the arguments, rodlift computes, and the answer carries the method, its status and its
warnings. ``pip install rodlift-mcp``, or ``pip install "rodlift[mcp]"``, adds the SDK of
the protocol, which this module needs when it runs and the rest of rodlift never
imports, and the command ``rodlift-mcp``: the distribution ``rodlift-mcp`` has no code of
its own, and its command is this module.

- The command ``rodlift-mcp``, or ``python -m rodlift.mcp``, is :func:`main`: the server
  on the standard input and output, which is how an assistant starts a server on the
  user's machine. ``rodlift mcp``, of the command-line program, starts the same. With
  ``--http`` the command serves over HTTP, for clients that call a server at an address.
- :func:`application` is the server over HTTP as an ASGI application, for a service that
  somebody else runs.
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
import hmac
import importlib.metadata
import ipaddress
import logging
import os
import re
import secrets
import signal
import socket
import sys
from collections import Counter
from collections.abc import Awaitable, Callable, Iterator, MutableMapping, Sequence
from typing import TYPE_CHECKING, Any, Final

from rodlift import __version__
from rodlift._data import bounded, short
from rodlift._parser import Parser
from rodlift._tools import ANNOTATIONS, INSTRUCTIONS, TOOLS, call, input_schema, output_schema
from rodlift._tools import text_of as _text_of
from rodlift.exceptions import InvalidInputError, RodliftError

if TYPE_CHECKING:
    from types import FrameType

    from mcp.server import Server, ServerRequestContext
    from mcp.types import (
        CallToolRequestParams,
        CallToolResult,
        ListToolsResult,
        PaginatedRequestParams,
    )
    from starlette.applications import Starlette

    _Message = MutableMapping[str, Any]
    _Receive = Callable[[], Awaitable[_Message]]
    _Send = Callable[[_Message], Awaitable[None]]
    _Asgi = Callable[[_Message, _Receive, _Send], Awaitable[None]]

__all__ = ["application", "main", "server"]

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

The library refuses a number far from any well, or answers with a status, and until 1.1 its
arithmetic failed on some (issue #429). Should a place be left where it does, the arguments
can be the reason, and the text says what to look at.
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

_AT_ONCE: Final = 4
"""The most calls that run at a time; another waits until one of them has ended.

Python runs one thread at a time, and NumPy hands the turn over at every operation. The
heaviest simulations then hold each other up: four at once took five times as long as one
after another, and eight seven times, where calls of the usual size lose next to nothing.
With four, a short call still finds a place beside a long one.
"""

_PATH: Final = "/mcp"
"""Where the server answers over HTTP: the endpoint of the protocol."""
_THIS_MACHINE: Final = ("127.0.0.1", "localhost", "[::1]")
"""The names of the machine to itself, as the header ``Host`` of a request has them."""
_HOST_NAME: Final = re.compile(r"(\[[0-9a-f:.]+\]|[a-z0-9_-]+(\.[a-z0-9_-]+)*)(:[0-9]{1,5})?")
_ORIGIN: Final = re.compile(rf"[a-z][a-z0-9+.-]*://{_HOST_NAME.pattern}")
_FINAL_DOT: Final = re.compile(rb"\.(?=(:[0-9]*)?\Z)")
"""The dot that can end the name of a host: that of the root of all names."""
_OWN_PORT: Final = {"http": ":80", "https": ":443"}
"""The port that each scheme of a web page has where none is given."""
_LISTEN: Final = "subscriptions/listen"
"""The one request of the protocol that stays open as long as the connection does."""
_ANY_NAME: Final = "*"
"""In the place of a name of the server: whatever name a request calls it by."""
_NAME_OR_ANY: Final = re.compile(rf"\*|{_HOST_NAME.pattern}")
_A_HOST: Final = "wells.example.com"
_AN_ORIGIN: Final = f"https://{_A_HOST}"
_MOST_BYTES: Final = 1024 * 1024
"""The length of a request, in bytes: four times what the most values of a call take."""
_TOKEN_VARIABLE: Final = "RODLIFT_MCP_TOKEN"
_TOKEN: Final = re.compile(r"[A-Za-z0-9._~+/-]{16,}=*")
"""A token of the scheme Bearer (RFC 6750, 2.1), too long to be found by trying."""
_WRONG_TOKEN: Final = (
    "a token has at least 16 characters, each a letter, a digit or one of - . _ ~ + /, "
    "and may end in ="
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
        A call runs on a worker thread, four at a time, and others wait for their turn.
        Its answer is the structured content, and the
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

    places = anyio.CapacityLimiter(_AT_ONCE)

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
            written = await anyio.to_thread.run_sync(call, name, asked.arguments, limiter=places)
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


def application(
    *,
    allowed_hosts: Sequence[str] = (),
    allowed_origins: Sequence[str] = (),
    token: str | None = None,
) -> Starlette:
    """The server of rodlift over HTTP, as an ASGI application.

    It answers at the path ``/mcp`` with the Streamable HTTP transport of the protocol,
    and keeps nothing between two requests: any number of processes can run it behind one
    address. ``uvicorn --factory rodlift.mcp:application`` serves it, and a service of
    your own can mount it, if it also runs the lifespan of the application.

    Parameters
    ----------
    allowed_hosts
        The names by which clients reach the server, such as ``"wells.example.com"``: with
        any port, or with the one that is given, and in capitals or not. A request for
        another name in its header ``Host`` is refused with status 421. The names of the
        machine to itself (``127.0.0.1``, ``localhost`` and ``[::1]``) are always taken.
        ``"*"`` takes every name: for a server that nobody reaches but through a gateway,
        where the gateway calls it by a name that is not known beforehand.
    allowed_origins
        The web pages that may call, such as ``"https://wells.example.com"``. A browser
        names the page in the header ``Origin``, and a request that has one which is not
        among these is refused with status 403, as the protocol requires. To one that is,
        the application gives the headers by which a browser lets a page of another origin
        call it and read the answer (CORS). None by default: an assistant that is not a web
        page sends no such header.
    token
        What a client must send in ``Authorization: Bearer …``; a request without it is
        refused with status 401. By default nothing is asked, and whatever runs the
        application is to ask who calls.

    Returns
    -------
    starlette.applications.Starlette
        The application, which one program runs once: each call builds a new one. A method
        that is not ``POST`` has status 405, and a request above 1 MiB status 413.

    Raises
    ------
    InvalidInputError
        If a name or an origin is not one, or the token is too short to protect anything.
    ImportError
        If the SDK is not installed. The message says how to install it.
    """
    hosts = _names("allowed_hosts", allowed_hosts, _NAME_OR_ANY, _A_HOST)
    origins = _pages("allowed_origins", allowed_origins)
    if token is not None and not _TOKEN.fullmatch(token):
        raise InvalidInputError(f"token: {_WRONG_TOKEN}")
    built = server()
    from mcp.server.transport_security import (  # noqa: PLC0415 - as in server()
        TransportSecuritySettings,
    )

    served = built.streamable_http_app(
        streamable_http_path=_PATH,
        stateless_http=True,
        max_request_body_size=_MOST_BYTES,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[
                form for name in (*_THIS_MACHINE, *hosts) for form in (name, f"{name}:*")
            ],
            allowed_origins=origins,
        ),
    )
    served.add_middleware(_Gate, token=token, any_name=_ANY_NAME in hosts)
    if origins:
        from starlette.middleware.cors import CORSMiddleware  # noqa: PLC0415 - of the SDK

        # Around the gate: a browser asks with OPTIONS, and without the token, whether a page
        # of another origin may send a request, and shows the page no answer, a refusal
        # included, without the header that names it. A client of the protocol also sends GET
        # and DELETE, and goes on without a stream or a session after the 405 of the gate.
        # The headers are those that the page asks for: the protocol has added some before.
        served.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_methods=["POST", "GET", "DELETE"],
            allow_headers=["*"],
        )
    return served


def _names(field: str, given: Sequence[str], form: re.Pattern[str], example: str) -> list[str]:
    """The names of ``given`` in lower case, as the headers have them; each must be one."""
    if isinstance(given, str):  # a sequence too, of its letters
        raise InvalidInputError(f"{field}: must be a list of names, got {short(given)}")
    names = [str(name).lower() for name in given]
    for name in names:
        if not form.fullmatch(name):
            raise InvalidInputError(f"{field}: must be as {example!r}, got {short(name)}")
    return names


def _pages(field: str, given: Sequence[str]) -> list[str]:
    """The web pages of ``given`` as a browser names them in the header ``Origin``.

    It leaves out the port that the scheme has by itself (RFC 6454, 6.2).
    """
    return [
        name.removesuffix(_OWN_PORT.get(name.partition(":")[0], ":"))
        for name in _names(field, given, _ORIGIN, _AN_ORIGIN)
    ]


class _Gate:
    """What is asked of a request before the SDK reads it: its method, and the token.

    The oldest SDK that is supported checks the name of the server and the web page
    together, or neither. Where any name will do, the request goes on under a name that the
    SDK knows, so that a web page is still refused. And it compares the two as they came,
    so they go on as its lists have them (:func:`_as_listed`).

    The SDK answers ``GET`` of a client of an older version of the protocol with a stream
    that this server, which has nothing to say by itself, would never write to or end.
    The specification lets a server refuse the method instead.
    """

    def __init__(self, app: _Asgi, token: str | None, any_name: bool) -> None:
        self._app = app
        self._any_name = any_name
        self._token = None if token is None else token.encode("ascii")

    async def __call__(self, scope: _Message, receive: _Receive, send: _Send) -> None:
        if scope["type"] != "http":  # the lifespan of the application
            await self._app(scope, receive, send)
        elif scope["method"] != "POST":
            await _refuse(send, 405, b"allow", b"POST")
        elif self._token is not None and not self._has_the_token(scope["headers"]):
            await _refuse(send, 401, b"www-authenticate", b'Bearer realm="rodlift"')
        else:
            headers = [_as_listed(*pair) for pair in scope["headers"]]
            if self._any_name:
                others = [pair for pair in headers if pair[0].lower() != b"host"]
                headers = [(b"host", b"localhost"), *others]
            await self._app({**scope, "headers": headers}, receive, send)

    def _has_the_token(self, headers: Sequence[tuple[bytes, bytes]]) -> bool:
        given = [value for name, value in headers if name.lower() == b"authorization"]
        if self._token is None or len(given) != 1:
            return False
        scheme, _, token = given[0].partition(b" ")
        # In a time that does not tell how much of the token was right.
        return hmac.compare_digest(token.strip(b" "), self._token) and scheme.lower() == b"bearer"


def _as_listed(name: bytes, value: bytes) -> tuple[bytes, bytes]:
    """A header, where it names the server or a web page in the one form that is listed.

    The name of a host has no case (RFC 9110, 4.2.3), and a dot can end it (RFC 3986,
    3.2.2). A client sends what its user typed.
    """
    match name.lower():
        case b"host":
            return name, _FINAL_DOT.sub(b"", value.lower())
        case b"origin":
            return name, value.lower()
    return name, value


async def _refuse(send: _Send, status: int, name: bytes, value: bytes) -> None:
    """Answer with a status, a header that says what is expected, and no body."""
    headers = [(name, value), (b"content-length", b"0")]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": b""})


async def _serve(built: Server[Any]) -> None:
    """Serve one client on the standard input and output, until it closes the input."""
    from mcp.server.stdio import stdio_server  # noqa: PLC0415 - as in server()

    async with stdio_server() as streams:
        read, write = _until_answered(*streams)
        await built.run(read, write, built.create_initialization_options())


def _until_answered(read: Any, write: Any) -> tuple[Any, Any]:
    """The streams of a client, of which the input ends once what was read is answered.

    The loop of the SDK ends with its input: it cancels what runs, and an answer that is
    not written by then is lost. A program that writes its requests and closes the input,
    as a pipe of a shell does, would get some of its answers.

    The end waits for no request that gets no answer: one that the client has cancelled,
    and one that listens for changes, which the SDK would answer when the connection ends.
    """
    import anyio  # noqa: PLC0415 - as in _served()
    from anyio.abc import ObjectReceiveStream, ObjectSendStream  # noqa: PLC0415
    from mcp import types  # noqa: PLC0415 - as in server()

    unanswered: Counter[int | str] = Counter()  # an id can come twice
    fewer = anyio.Event()

    def known_as(identifier: int | str) -> int | str:
        """The id by which the SDK knows a request: 5 and "5" are one."""
        with contextlib.suppress(ValueError):
            return int(identifier)
        return identifier

    def settled(identifier: int | str) -> None:
        unanswered[known_as(identifier)] -= 1
        if unanswered[known_as(identifier)] <= 0:
            del unanswered[known_as(identifier)]
        fewer.set()

    class Input(ObjectReceiveStream[Any]):
        async def receive(self) -> Any:
            nonlocal fewer
            try:
                item = await read.receive()
            except anyio.EndOfStream:
                while unanswered:
                    fewer = anyio.Event()
                    await fewer.wait()
                raise
            match getattr(item, "message", None):  # None of a line that is no message
                case types.JSONRPCRequest(id=given, method=method) if method != _LISTEN:
                    unanswered[known_as(given)] += 1
                case types.JSONRPCNotification(
                    method="notifications/cancelled", params={"requestId": int() | str() as given}
                ):
                    settled(given)
            return item

        async def aclose(self) -> None:
            await read.aclose()

    class Output(ObjectSendStream[Any]):
        async def send(self, item: Any) -> None:
            await write.send(item)
            match item.message:
                case (
                    types.JSONRPCResponse(id=given) | types.JSONRPCError(id=int() | str() as given)
                ):
                    settled(given)

        async def aclose(self) -> None:
            await write.aclose()

    return Input(), Output()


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


def _port(text: str) -> int:
    """A port of the command line; 0 is any that is free."""
    port = int(text) if re.fullmatch(r"[0-9]{1,5}", text) else -1
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError(f"must be a number from 0 to 65535, got {short(text)}")
    return port


def _parser() -> Parser:
    parser = Parser(
        prog="rodlift-mcp",
        description=(
            "The server of rodlift for AI assistants, over the Model Context Protocol:\n"
            "the calculations of rodlift as tools that an assistant calls.\n"
            f"{_GUIDE}"
        ),
        epilog=(
            "Without --http, the command speaks the protocol on its standard input and\n"
            "output, and writes what it has to say for a person to the standard error: an\n"
            "assistant starts it, and when the assistant closes its input, it answers the\n"
            "calls that it has read and ends. Ctrl-C ends the process at once.\n"
            "\n"
            f"With --http, it answers at http://HOST:PORT{_PATH} until Ctrl-C, which lets\n"
            "the calls that run end; a second one ends the process at once. A client sends\n"
            f"the token of the environment variable {_TOKEN_VARIABLE} or, where that is\n"
            "not set, one made for the run, which the standard error shows. The connection\n"
            "is not encrypted: beyond this machine, put the server behind a gateway.\n"
            "\n"
            "The exit status is 0 then, 2 for a command line that is refused, 3 where the\n"
            "server cannot serve: the SDK of the protocol is not installed (it comes with\n"
            'pip install "rodlift[mcp]"), the standard input or output is missing, is not a\n'
            "stream of bytes or fails, or the address cannot be taken."
        ),
    )
    parser.add_argument("--version", action="version", version=_versions())
    parser.add_argument("--http", action="store_true", help="serve over HTTP")
    http = parser.add_argument_group("with --http")
    http.add_argument(
        "--host", help="the address to listen at (default: 127.0.0.1, this machine alone)"
    )
    http.add_argument(
        "--port", type=_port, help="the port to listen at, 0 for any that is free (default: 8000)"
    )
    http.add_argument(
        "--allow-host", action="append", metavar="NAME",
        help="a name by which clients reach the server, such as wells.example.com; can "
        "repeat; '*' is any name, for a server behind a gateway",
    )  # fmt: skip
    http.add_argument(
        "--allow-origin", action="append", metavar="ORIGIN",
        help="a web page that may call from a browser, such as https://wells.example.com; "
        "can repeat",
    )  # fmt: skip
    http.add_argument(
        "--no-token", action="store_true",
        help="ask for no token: for a server behind a gateway that asks who calls",
    )  # fmt: skip
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command ``rodlift-mcp``: the server on the standard streams, or over HTTP.

    Parameters
    ----------
    argv
        The arguments, without the name of the program. Those of the process by default.
        Without any, the command serves on the standard input and output. With ``--http``
        it serves over HTTP, at the address of ``--host`` and ``--port``.

    Returns
    -------
    int
        0 when the client has closed the standard input and has the answers to all its
        requests, or has gone away, when an interrupt has stopped a server over HTTP, or
        after ``--help`` and ``--version``;
        2 for a command line that is refused; 3 if the server cannot serve, with one line
        on the standard error that says why: the SDK is not installed, the standard input
        or output is missing, is not a stream of bytes, or fails, or the address cannot be
        taken.

    Notes
    -----
    While it serves on the standard input and output, the interrupt signal has the action
    of the system: Ctrl-C ends the process at once, and raises no ``KeyboardInterrupt``.
    The server keeps nothing that an interruption could leave half done. Over HTTP, where
    other clients can be waiting for an answer, the first signal lets the calls that run
    end, and the second has the action of the system.

    An output that fails is found when an answer is written to it, and the command then
    ends when its input next moves, with a line or with its end. A client that has gone
    away has closed both, so the command ends at the first answer that is due, and at once
    where none is.
    """
    parser = _parser()
    try:
        asked = parser.parse_args(argv)
        given = [
            f"--{name.replace('_', '-')}"
            for name in ("host", "port", "allow_host", "allow_origin", "no_token")
            if getattr(asked, name) not in (None, False)
        ]
        if given and not asked.http:
            parser.error(f"{given[0]} is an option of --http, which is not given")
    except SystemExit as stop:  # of argparse: 0 after --help and --version, 2 for an error
        return stop.code if isinstance(stop.code, int) else _REFUSED
    if asked.http:
        return _start_http("rodlift-mcp", asked)
    return _start("rodlift-mcp")


def _start_http(program: str, asked: argparse.Namespace) -> int:
    """Serve over HTTP as the command line asks, until a signal: the exit status."""
    host = "127.0.0.1" if asked.host is None else asked.host
    port = 8000 if asked.port is None else asked.port
    names = list(asked.allow_host or [])
    if not names and _is_every_address(host):
        _say(
            f"{program}: error: --host {host} is every address of the machine: give the name "
            f"by which clients reach the server, as --allow-host {_A_HOST}"
        )
        return _REFUSED
    if not _is_every_address(host):
        names.append(_in_a_url(host).lower())
    token = os.environ.get(_TOKEN_VARIABLE) or None
    if token is not None and asked.no_token:
        _say(f"{program}: error: --no-token is given, and {_TOKEN_VARIABLE} is set")
        return _REFUSED
    if token is not None and not _TOKEN.fullmatch(token):
        _say(f"{program}: error: {_TOKEN_VARIABLE}: {_WRONG_TOKEN}")
        return _REFUSED
    made = secrets.token_urlsafe(32) if token is None and not asked.no_token else None
    try:
        # Under the names of the options, before the application checks them under its own.
        _names("--host", [_in_a_url(host)], _HOST_NAME, "127.0.0.1")
        _names("--allow-host", names, _NAME_OR_ANY, _A_HOST)
        origins = _pages("--allow-origin", asked.allow_origin or [])
        app = application(allowed_hosts=names, allowed_origins=origins, token=token or made)
    except InvalidInputError as error:
        _say(f"{program}: error: {error}")
        return _REFUSED
    except ImportError as error:
        _say(f"{program}: error: {error}")
        return _CANNOT_SERVE
    try:
        family = socket.AF_INET6 if ":" in host else socket.AF_INET
        listening = socket.create_server((host, port), family=family)
    except OSError as error:
        reason = _why(error).partition(" (while attempting ")[0]  # which names the address again
        _say(f"{program}: error: cannot listen at {_in_a_url(host)}:{port}: {reason}")
        return _CANNOT_SERVE
    with listening:
        at = f"http://{_in_a_url(host)}:{listening.getsockname()[1]}{_PATH}"
        _say(f"{program}: the server answers at {at}. Ctrl-C stops it, twice at once.")
        if made is not None:
            _say(
                f"{program}: a client sends the header Authorization: Bearer {made}\n"
                f"{program}: with the token of this run. {_TOKEN_VARIABLE} sets one that stays."
            )
        elif token is None:
            _say(f"{program}: it asks for no token: whoever reaches the address can call it.")
        _run_http(app, listening)
    return _OK


def _is_every_address(host: str) -> bool:
    """Whether an address stands for every one that the machine has, as ``0.0.0.0``."""
    try:
        return ipaddress.ip_address(host).is_unspecified
    except ValueError:  # a name, or the empty text, which the system takes for them all
        return not host


def _in_a_url(host: str) -> str:
    return f"[{host}]" if ":" in host else host


def _run_http(app: Starlette, listening: socket.socket) -> None:
    """Serve the application at a socket until the first signal, and end the calls that run."""
    # Both of which the SDK brings, and application() has imported.
    import uvicorn  # noqa: PLC0415
    from sse_starlette.sse import AppStatus  # noqa: PLC0415

    class Stoppable(uvicorn.Server):
        def handle_exit(self, sig: int, frame: FrameType | None) -> None:
            super().handle_exit(sig, frame)
            # A calculation that runs cannot be interrupted: the next signal ends the process.
            signal.signal(sig, signal.SIG_DFL)

    config = uvicorn.Config(
        app, log_config=None, access_log=False, server_header=False, proxy_headers=False,
        ws="none",
    )  # fmt: skip
    # The answer to a client of an older version of the protocol is a stream of events, which
    # by default ends when the server is told to stop, without the answer. A stream of this
    # server ends with the one answer that it is for, so nothing has to end it before that.
    # The SDK takes versions of sse-starlette without this switch, where such a client can
    # lose the answer to a call that runs as the server stops: no reason not to serve.
    switch = "enable_automatic_graceful_drain"
    before = getattr(AppStatus, switch, None)
    if before is not None:
        setattr(AppStatus, switch, False)
    try:
        # After an interrupt that it obeyed, the server of uvicorn raises it again.
        with contextlib.suppress(KeyboardInterrupt):
            Stoppable(config).run(sockets=[listening])
    finally:
        if before is not None:
            setattr(AppStatus, switch, before)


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
