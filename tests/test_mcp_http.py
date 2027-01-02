"""The server of rodlift for AI assistants over HTTP (#187).

``rodlift.mcp.application`` is the server as an ASGI application, and
``rodlift-mcp --http`` serves it. The tools and their answers are those of the server on
the standard streams, which ``tests/test_mcp.py`` tests. These tests hold what HTTP adds:

- the requests that are refused before a tool sees them: another method than ``POST``,
  a name of the server or a web page that is not allowed, no token, a request too long;
- the calls that run at once;
- the options of the command, what it says to the person who starts it, and its exit
  statuses;
- the command as a process, with a client in both forms of the protocol, and what a
  signal does to the calls that run.

The tests of a request drive the application as a server does, by the interface ASGI and
without a socket.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import errno
import http.client
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import AsyncIterator, Iterator, Sequence
from pathlib import Path
from typing import Any, Final, NamedTuple

import pytest

pytest.importorskip("mcp")  # as in tests/test_mcp.py

import httpx2
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from starlette.applications import Starlette
from starlette.routing import Mount

from rodlift import mcp as rodlift_mcp
from rodlift._tools import MOST_VALUES, TOOLS, call, text_of
from rodlift.exceptions import InvalidInputError
from rodlift.mcp import application
from tool_arguments import VALID_FLOW, VALID_ROD_PUMP

TOKEN: Final = "a-token-of-the-tests"
BEARER: Final = f"Bearer {TOKEN}"
HEADERS: Final = {
    "host": "127.0.0.1:8000",
    "content-type": "application/json",
    "accept": "application/json, text/event-stream",
    "mcp-protocol-version": "2025-11-25",
}


def message(method: str, **params: Any) -> bytes:
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    return json.dumps(body).encode()


LIST: Final = message("tools/list")
PAGE: Final = "https://wells.example.com"


class Reply(NamedTuple):
    status: int
    headers: dict[str, str]
    body: bytes

    @property
    def result(self) -> Any:
        """The answer of the protocol, which is an event of a stream or the body itself."""
        text = self.body.decode()
        if self.headers["content-type"].startswith("text/event-stream"):
            text = text.partition("data: ")[2]
        return json.loads(text)["result"]


async def reply(
    app: Any,
    body: bytes = LIST,
    *,
    method: str = "POST",
    path: str = "/mcp",
    more: Sequence[tuple[str, str]] = (),
    **changed: str,
) -> Reply:
    """The reply of a running application to one request.

    ``changed`` are headers in the place of those of ``HEADERS`` or beside them, and
    ``more`` those whose names are no names of Python, or that come twice.
    """
    names = [name for name, _ in more]
    headers = {**{k: v for k, v in HEADERS.items() if k not in names}, **changed}
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
        "scheme": "http", "path": path, "raw_path": path.encode(), "root_path": "",
        "query_string": b"", "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 8000),
        "headers": [(k.encode(), v.encode()) for k, v in [*headers.items(), *more]],
    }  # fmt: skip
    given = [{"type": "http.request", "body": body, "more_body": False}]
    sent: list[Any] = []

    async def receive() -> Any:
        if not given:
            await asyncio.Event().wait()  # the client stays, and says no more
        return given.pop()

    async def send(part: Any) -> None:
        sent.append(part)

    await app(scope, receive, send)
    found = {name.decode(): value.decode() for name, value in sent[0]["headers"]}
    return Reply(sent[0]["status"], found, b"".join(part.get("body", b"") for part in sent[1:]))


def asked(app: Any, body: bytes = LIST, **request: Any) -> Reply:
    """The reply to one request of an application that runs for it alone."""

    async def session() -> Reply:
        async with app.router.lifespan_context(app):
            return await reply(app, body, **request)

    return asyncio.run(session())


def test_a_request_is_answered_and_nothing_is_kept_of_it() -> None:
    answered = asked(application())
    assert answered.status == 200
    assert [tool["name"] for tool in answered.result["tools"]] == list(TOOLS)
    assert "mcp-session-id" not in answered.headers
    called = asked(application(), message("tools/call", name="methods", arguments={}))
    assert called.result["structuredContent"] == call("methods", {})


def test_what_runs_the_application_starts_and_stops_it() -> None:
    """By the messages of ASGI, for which no token is asked: as uvicorn, and as a process."""
    told = iter(["lifespan.startup", "lifespan.shutdown"])
    said: list[str] = []

    async def receive() -> dict[str, Any]:
        return {"type": next(told)}

    async def send(message: Any) -> None:
        said.append(message["type"])

    asyncio.run(application(token=TOKEN)({"type": "lifespan", "state": {}}, receive, send))
    assert said == ["lifespan.startup.complete", "lifespan.shutdown.complete"]


@pytest.mark.parametrize("method", ["GET", "DELETE", "HEAD", "OPTIONS", "PUT"])
@pytest.mark.parametrize("path", ["/mcp", "/", "/elsewhere"])
def test_a_method_that_is_not_post_is_refused(method: str, path: str) -> None:
    """``GET`` among them, which would open a stream that never says anything or ends."""
    refused = asked(application(token=TOKEN), b"", method=method, path=path)
    assert (refused.status, refused.headers["allow"], refused.body) == (405, "POST", b"")


def test_a_service_has_the_server_beside_its_own_pages() -> None:
    """As the guide mounts it: with the lifespan of the application in that of the service."""
    tools = application()

    @contextlib.asynccontextmanager
    async def lifespan(_: Starlette) -> AsyncIterator[None]:
        async with tools.router.lifespan_context(tools):
            yield

    service = Starlette(routes=[Mount("/rodlift", app=tools)], lifespan=lifespan)
    answered = asked(service, path="/rodlift/mcp")
    assert [tool["name"] for tool in answered.result["tools"]] == list(TOOLS)


def test_the_server_answers_at_one_path() -> None:
    assert asked(application(), path="/elsewhere").status == 404


@pytest.mark.parametrize(
    ("host", "status"),
    [
        ("127.0.0.1", 200), ("127.0.0.1:9000", 200), ("localhost:80", 200), ("[::1]:8000", 200),
        ("wells.example.com", 200), ("wells.example.com:8443", 200), ("at.example.com:81", 200),
        ("at.example.com", 421), ("at.example.com:82", 421), ("example.com", 421),
        ("xwells.example.com", 421), ("wells.example.com.evil.example", 421), ("", 421),
        # The same names, as a person can type them: no case, and the dot of the root.
        ("WELLS.EXAMPLE.COM", 200), ("Wells.Example.com:8443", 200), ("LocalHost:8000", 200),
        ("wells.example.com.", 200), ("Wells.example.com.:8443", 200), ("localhost.", 200),
        ("AT.example.com.:81", 200), ("AT.example.com.:82", 421), ("AT.example.com.", 421),
        ("wells.example.com..", 421), (".wells.example.com", 421), (".", 421), (".:80", 421),
        ("wells.example.com.evil.example.", 421),
    ],
)  # fmt: skip
def test_the_name_of_the_server_is_one_that_is_allowed(host: str, status: int) -> None:
    """A page of the web that gives its own name to this machine is not answered."""
    app = application(allowed_hosts=["Wells.example.com", "at.example.com:81"])
    assert asked(app, host=host).status == status


@pytest.mark.parametrize("host", ["10.0.0.7:8000", "Any.example", "localhost", "a_b", "x:y", ""])
def test_a_server_behind_a_gateway_can_take_any_name(host: str) -> None:
    """The token and the web page are asked for as before: the name alone is not."""
    signed: dict[str, Any] = {"authorization": BEARER}
    page: dict[str, Any] = {"origin": f"http://{host}"}
    for more, status in ((signed, 200), ({}, 401), ({**signed, **page}, 403)):
        app = application(allowed_hosts=["*"], token=TOKEN)
        assert asked(app, host=host, **more).status == status


def test_any_name_is_not_taken_unless_it_is_asked_for() -> None:
    assert asked(application(), host="any.example").status == 421
    assert asked(application(allowed_hosts=["wells.example.com"]), host="*").status == 421
    with pytest.raises(InvalidInputError, match=r"^allowed_hosts: must be a list of names"):
        application(allowed_hosts="*")


@pytest.mark.parametrize(
    ("origin", "status"),
    [
        ("https://wells.example.com", 200), ("http://wells.example.com", 403),
        ("https://wells.example.com:444", 403), ("https://evil.example", 403),
        ("http://localhost:3000", 403), ("http://127.0.0.1:8000", 403), ("null", 403),
        ("HTTPS://Wells.example.com", 200), ("https://wells.example.com.", 403),
    ],
)  # fmt: skip
def test_a_web_page_calls_only_if_it_is_allowed(origin: str, status: int) -> None:
    """The specification asks for 403; a page of this machine is a page like any other."""
    for version in ("2025-11-25", "2026-07-28"):  # which the SDK reads in two places
        app = application(allowed_origins=["https://wells.example.com"])
        more = [("origin", origin), ("mcp-protocol-version", version)]
        # The newer form refuses this request for another reason once the page is allowed.
        assert (asked(app, more=more).status == 403) is (status == 403)


def asked_by(
    page: str,
    allowed: Sequence[str],
    body: bytes = LIST,
    *,
    token: str | None = None,
    **request: Any,
) -> Reply:
    """The reply to a page; of the headers, only those on which a browser decides."""
    app = application(allowed_origins=allowed, token=token)
    more = [("origin", page), *request.pop("more", [])]
    found = asked(app, body, more=more, **request)
    said = {name: found.headers[name] for name in found.headers if name.startswith("access-")}
    return found._replace(headers=said)


@pytest.mark.parametrize("token", [None, TOKEN])
def test_a_browser_lets_a_page_that_is_allowed_call(token: str | None) -> None:
    """It asks before the call of a page of another origin, and the question has no token.

    Then it sends the request, and shows the page what the answer says that it may see.
    """
    allowed = ["http://localhost:3000", PAGE]
    # The headers of a client in JavaScript, of both forms of the protocol.
    wanted = "authorization,content-type,mcp-method,mcp-name,mcp-protocol-version"
    for method in ("POST", "GET", "DELETE"):
        question = [
            ("access-control-request-method", method),
            ("access-control-request-headers", wanted),
        ]
        may = asked_by(PAGE, allowed, b"", token=token, method="OPTIONS", more=question)
        assert may.status == 200
        assert may.headers["access-control-allow-origin"] == PAGE
        assert may.headers["access-control-allow-headers"] == wanted
        assert method in may.headers["access-control-allow-methods"].split(", ")
        assert "access-control-allow-credentials" not in may.headers  # no cookie is asked for

    answered = asked_by(PAGE, allowed, token=token, authorization=BEARER)
    assert answered.status == 200
    assert answered.headers == {"access-control-allow-origin": PAGE}


def test_a_page_that_is_allowed_reads_why_it_is_refused() -> None:
    """Without the header a browser says to the page that the call failed, and not why."""
    refusals: list[tuple[int, dict[str, Any]]] = [
        (401, {}),
        (405, {"method": "GET"}),  # a client then goes on without a stream,
        (405, {"method": "DELETE"}),  # and here without a session to end
        (404, {"path": "/elsewhere", "authorization": BEARER}),
        (413, {"body": b" " * (1024 * 1024 + 1), "authorization": BEARER}),
        (421, {"host": "another.example", "authorization": BEARER}),
    ]
    for status, request in refusals:
        refused = asked_by(PAGE, [PAGE], token=TOKEN, **request)
        assert (refused.status, refused.headers) == (status, {"access-control-allow-origin": PAGE})


@pytest.mark.parametrize("page", ["https://evil.example", "https://wells.example.com:444", "null"])
def test_a_browser_lets_no_other_page_call(page: str) -> None:
    question = [("access-control-request-method", "POST")]
    nobody: list[str] = []
    for allowed, status in (([PAGE], 400), (nobody, 405)):
        may = asked_by(page, allowed, b"", token=TOKEN, method="OPTIONS", more=question)
        assert (may.status, "access-control-allow-origin" in may.headers) == (status, False)
        refused = asked_by(page, allowed, token=TOKEN, authorization=BEARER)
        assert (refused.status, refused.headers) == (403, {})


def test_an_options_that_asks_for_no_page_is_refused_as_any_other_method() -> None:
    incomplete: list[list[tuple[str, str]]] = [
        [], [("origin", PAGE)], [("access-control-request-method", "POST")],
    ]  # fmt: skip
    for more in incomplete:
        app = application(allowed_origins=[PAGE], token=TOKEN)
        refused = asked(app, b"", method="OPTIONS", more=more)
        assert (refused.status, refused.headers["allow"]) == (405, "POST")


@pytest.mark.parametrize(
    ("given", "page"),
    [
        ("https://wells.example.com:443", "https://wells.example.com"),
        ("HTTP://Wells.example.com:80", "http://wells.example.com"),
        ("http://[::1]:80", "http://[::1]"),
        ("https://wells.example.com:80", "https://wells.example.com:80"),
        ("http://wells.example.com:443", "http://wells.example.com:443"),
        ("https://wells.example.com:8443", "https://wells.example.com:8443"),
        ("vscode-webview://a:80", "vscode-webview://a:80"),
    ],
)
def test_a_page_is_taken_as_a_browser_names_it(given: str, page: str) -> None:
    """Which leaves out the port that the scheme has by itself (RFC 6454, 6.2)."""
    answered = asked_by(page, [given])
    assert (answered.status, answered.headers) == (200, {"access-control-allow-origin": page})


@pytest.mark.parametrize(
    "given",
    [
        None, "", TOKEN, "Bearer", "Bearer ", f"Basic {TOKEN}", f"Bearer {TOKEN}x",
        f"Bearer {TOKEN[:-1]}", f"Bearer {TOKEN.upper()}", f"Bearer {TOKEN} {TOKEN}",
    ],
)  # fmt: skip
def test_a_request_without_the_token_is_refused(given: str | None) -> None:
    more = [] if given is None else [("authorization", given)]
    refused = asked(application(token=TOKEN), more=more)
    assert (refused.status, refused.body) == (401, b"")
    assert refused.headers["www-authenticate"] == 'Bearer realm="rodlift"'


def test_a_request_with_the_token_is_answered() -> None:
    for given in (BEARER, f"bearer {TOKEN}", f"BEARER  {TOKEN} "):
        assert asked(application(token=TOKEN), authorization=given).status == 200
    twice = [("authorization", BEARER), ("authorization", BEARER)]
    assert asked(application(token=TOKEN), more=twice).status == 401  # which of them?
    assert asked(application()).status == 200  # that asks for none


def test_a_request_too_long_is_refused_and_the_longest_call_is_not() -> None:
    assert asked(application(), b" " * (rodlift_mcp._MOST_BYTES + 1)).status == 413
    # As many values as a call can have, each with a long number and its unit.
    values = [{"value": 1234.5678901234567, "unit": "m3/m3"}] * (MOST_VALUES // 2)
    longest = message("tools/call", name="methods", arguments={"kind": values})
    assert 4 * len(longest) < rodlift_mcp._MOST_BYTES * 1.1
    assert asked(application(), longest).status == 200


@pytest.mark.parametrize(
    "wrong", ["", "https://wells.example.com", "wells.example.com/mcp", "a b", "*.x", "x:*", "x:"]
)
def test_a_name_that_is_not_one_is_refused(wrong: str) -> None:
    said = r"^allowed_hosts: must be as 'wells\.example\.com', got "
    with pytest.raises(InvalidInputError, match=said):
        application(allowed_hosts=["localhost", wrong])


@pytest.mark.parametrize("wrong", ["", "wells.example.com", "https://x/", "https://", "*", "null"])
def test_an_origin_that_is_not_one_is_refused(wrong: str) -> None:
    said = r"^allowed_origins: must be as 'https://wells\.example\.com', got "
    with pytest.raises(InvalidInputError, match=said):
        application(allowed_origins=[wrong])


def test_one_name_in_the_place_of_a_list_is_refused() -> None:
    """A text is a sequence too, of its letters, each of which could be a name."""
    with pytest.raises(InvalidInputError, match=r"^allowed_hosts: must be a list of names, got 'x"):
        application(allowed_hosts="xyz")


@pytest.mark.parametrize(
    "wrong", ["", "short", "fifteen-letters", "a token of the tests", "é" * 20]
)
def test_a_token_that_protects_nothing_is_refused_and_not_repeated(wrong: str) -> None:
    with pytest.raises(InvalidInputError, match=r"^token: a token has at least 16 ") as refused:
        application(token=wrong)
    assert wrong == "" or wrong not in str(refused.value)


def test_four_calls_run_at_once_and_the_others_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    """More at once end later, not sooner: Python runs one thread at a time."""
    lock, together = threading.Lock(), threading.Barrier(rodlift_mcp._AT_ONCE)
    running, most = 0, 0

    def slow(name: str, arguments: Any) -> dict[str, Any]:
        nonlocal running, most
        with lock:
            running += 1
            most = max(most, running)
        together.wait(60)  # until as many run as there are places
        time.sleep(0.02)
        with lock:
            running -= 1
        return call(name, arguments)

    monkeypatch.setattr(rodlift_mcp, "call", slow)
    app = application()

    async def session() -> list[Reply]:
        body = message("tools/call", name="methods", arguments={})
        async with app.router.lifespan_context(app):
            return await asyncio.gather(
                *(reply(app, body) for _ in range(3 * rodlift_mcp._AT_ONCE))
            )

    answers = asyncio.run(session())
    assert most == rodlift_mcp._AT_ONCE == 4
    assert all(each.result["structuredContent"]["status"] == "ok" for each in answers)


# The command -----------------------------------------------------------------------------


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, tuple[Any, ...]]]:
    """What the command would serve, with the address where it listens: it serves nothing."""
    runs: list[tuple[Any, tuple[Any, ...]]] = []
    monkeypatch.setattr(
        rodlift_mcp, "_run_http", lambda app, at: runs.append((app, at.getsockname()))
    )
    monkeypatch.delenv(rodlift_mcp._TOKEN_VARIABLE, raising=False)
    return runs


def test_the_command_listens_at_this_machine_and_makes_a_token(
    served: list[Any], capsys: pytest.CaptureFixture[str]
) -> None:
    tokens = set()
    for _ in range(2):
        assert rodlift_mcp.main(["--http", "--port", "0"]) == 0
        app, (address, port) = served.pop()
        assert address == "127.0.0.1"
        out, err = capsys.readouterr()
        said = re.fullmatch(
            rf"rodlift-mcp: the server answers at http://127\.0\.0\.1:{port}/mcp\. "
            r"Ctrl-C stops it, twice at once\.\n"
            r"rodlift-mcp: a client sends the header Authorization: (Bearer \S{43})\n"
            r"rodlift-mcp: with the token of this run\. RODLIFT_MCP_TOKEN sets one that stays\.\n",
            err,
        )
        assert said is not None, err
        assert out == ""
        tokens.add(said[1])
        assert asked(app, authorization=said[1]).status == 200
    assert len(tokens) == 2
    assert rodlift_mcp._parser().parse_args(["--http"]).port is None  # which is 8000


def test_the_port_by_default_is_8000(
    monkeypatch: pytest.MonkeyPatch, served: list[Any], capsys: pytest.CaptureFixture[str]
) -> None:
    asked_for: list[Any] = []

    def taken(address: Any, **_: Any) -> socket.socket:
        asked_for.append(address)
        raise OSError(errno.EADDRINUSE, "Address in use (while attempting to bind on address …)")

    monkeypatch.setattr(socket, "create_server", taken)
    assert rodlift_mcp.main(["--http"]) == 3
    assert asked_for == [("127.0.0.1", 8000)]
    assert capsys.readouterr() == (
        "",
        "rodlift-mcp: error: cannot listen at 127.0.0.1:8000: Address in use\n",
    )
    assert served == []


def test_an_address_that_is_taken_is_said_in_one_line(capsys: pytest.CaptureFixture[str]) -> None:
    with socket.create_server(("127.0.0.1", 0)) as other:
        port = other.getsockname()[1]
        assert rodlift_mcp.main(["--http", "--port", str(port)]) == 3
    err = capsys.readouterr().err
    assert err.startswith(f"rodlift-mcp: error: cannot listen at 127.0.0.1:{port}: ")
    assert err.count("\n") == 1
    assert "while attempting" not in err


def test_the_token_of_the_environment_is_asked_for_and_not_shown(
    monkeypatch: pytest.MonkeyPatch, served: list[Any], capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(rodlift_mcp._TOKEN_VARIABLE, TOKEN)
    assert rodlift_mcp.main(["--http", "--port", "0"]) == 0
    app, _ = served.pop()
    err = capsys.readouterr().err
    assert err.count("\n") == 1
    assert TOKEN not in err
    assert asked(app).status == 401
    # A new one: an application runs once.
    assert rodlift_mcp.main(["--http", "--port", "0"]) == 0
    assert asked(served.pop()[0], authorization=BEARER).status == 200


def test_without_a_token_the_command_says_who_can_call(
    served: list[Any], capsys: pytest.CaptureFixture[str]
) -> None:
    assert rodlift_mcp.main(["--http", "--port", "0", "--no-token"]) == 0
    assert asked(served.pop()[0]).status == 200
    assert capsys.readouterr().err.endswith(
        "\nrodlift-mcp: it asks for no token: whoever reaches the address can call it.\n"
    )


def test_the_command_takes_the_names_and_the_pages_that_it_is_given(served: list[Any]) -> None:
    line = ["--http", "--port", "0", "--no-token", "--host", "0.0.0.0", "--allow-host",
            "wells.example.com", "--allow-host", "at.example.com",
            "--allow-origin", "https://wells.example.com"]  # fmt: skip
    for host, origin, status in (
        ("wells.example.com", "https://wells.example.com", 200),
        ("at.example.com:81", "https://wells.example.com", 200),
        ("0.0.0.0:8000", "https://wells.example.com", 421),
        ("at.example.com", "https://at.example.com", 403),
    ):
        assert rodlift_mcp.main(line) == 0
        app, (address, _) = served.pop()
        assert address == "0.0.0.0"
        assert asked(app, host=host, origin=origin).status == status


def test_the_command_takes_any_name_behind_a_gateway(served: list[Any]) -> None:
    line = ["--http", "--port", "0", "--no-token", "--host", "0.0.0.0", "--allow-host", "*"]
    assert rodlift_mcp.main(line) == 0
    assert asked(served.pop()[0], host="10.0.0.7:8000").status == 200


def test_the_app_of_the_page_on_databricks_serves(served: list[Any]) -> None:
    """Its file for a platform that starts the command and calls it by a name of its own."""
    page = Path(__file__).resolve().parents[1] / "docs" / "databricks.md"
    if not page.is_file():
        pytest.skip("needs the documentation")
    [command] = re.findall(r"^command: (\[.*\])$", page.read_text(encoding="utf-8"), re.MULTILINE)
    program, *line = ast.literal_eval(command)
    assert program == "rodlift-mcp"
    assert rodlift_mcp.main([*line, "--port", "0"]) == 0
    app, (address, _) = served.pop()
    assert address == "0.0.0.0"
    assert asked(app, host="10.0.0.7:8000").status == 200


def test_the_address_of_the_command_is_a_name_of_the_server(
    served: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Beside those of the machine to itself, and beside the names that are given."""
    create = socket.create_server
    monkeypatch.setattr(socket, "create_server", lambda _, **more: create(("", 0), **more))
    at = "192.0.2.7"  # an address of the documentation, which no machine has
    argv = ["--http", "--no-token", "--host", at, "--allow-host", "wells.example.com"]
    for host, status in [(f"{at}:8000", 200), ("wells.example.com", 200), ("192.0.2.8", 421)]:
        assert rodlift_mcp.main(argv) == 0
        assert asked(served.pop()[0], host=host).status == status


def test_the_command_listens_at_an_address_of_ipv6(
    served: list[Any], capsys: pytest.CaptureFixture[str]
) -> None:
    try:
        socket.create_server(("::1", 0), family=socket.AF_INET6).close()
    except OSError:
        pytest.skip("a machine without an address of IPv6")
    assert rodlift_mcp.main(["--http", "--port", "0", "--no-token", "--host", "::1"]) == 0
    err = capsys.readouterr().err
    app, (address, port, *_) = served.pop()
    assert address == "::1"
    assert f" http://[::1]:{port}/mcp. " in err
    assert asked(app, host=f"[::1]:{port}").status == 200


@pytest.mark.parametrize(
    ("argv", "token", "said"),
    [
        (["--port", "1"], None, "--port is an option of --http, which is not given"),
        (["--no-token"], None, "--no-token is an option of --http, which is not given"),
        (["--allow-host", "x"], None, "--allow-host is an option of --http"),
        (["--http", "--port", "70000"], None, "must be a number from 0 to 65535, got '70000'"),
        (["--http", "--port", "http"], None, "must be a number from 0 to 65535, got 'http'"),
        (["--http", "--port", "-1"], None, "--port"),
        (["--http", "--host", "0.0.0.0"], None, "--host 0.0.0.0 is every address of the machine"),
        (["--http", "--host", "::"], None, "--host :: is every address of the machine"),
        (["--http", "--host", "a b"], None, "--host: must be as '127.0.0.1', got 'a b'"),
        (["--http", "--allow-host", "http://x"], None, "--allow-host: must be as 'wells."),
        (["--http", "--allow-origin", "x"], None, "--allow-origin: must be as 'https://wells."),
        (["--http"], "short", "RODLIFT_MCP_TOKEN: a token has at least 16 characters"),
        (["--http", "--no-token"], TOKEN, "--no-token is given, and RODLIFT_MCP_TOKEN is set"),
    ],
)
def test_a_command_line_that_cannot_be_served_is_refused(
    argv: list[str],
    token: str | None,
    said: str,
    monkeypatch: pytest.MonkeyPatch,
    served: list[Any],
    capsys: pytest.CaptureFixture[str],
) -> None:
    if token is not None:
        monkeypatch.setenv(rodlift_mcp._TOKEN_VARIABLE, token)
    assert rodlift_mcp.main(argv) == 2
    out, err = capsys.readouterr()
    assert out == ""
    assert "rodlift-mcp: error: " in err
    assert said in err
    assert token is None or token not in err
    assert served == []


def test_without_the_sdk_the_command_over_http_says_how_to_install_it(
    monkeypatch: pytest.MonkeyPatch, served: list[Any], capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setitem(sys.modules, "mcp", None)
    assert rodlift_mcp.main(["--http"]) == 3
    err = capsys.readouterr().err
    assert err.startswith("rodlift-mcp: error: the server needs the SDK")
    assert err.count("\n") == 1
    assert served == []


@pytest.mark.parametrize("has_the_switch", [True, False])
def test_a_first_signal_stops_the_server_and_a_second_has_the_action_of_the_system(
    has_the_switch: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """And a stream with the answer of a call is not ended before it, by a switch that not
    every version of sse-starlette has that the SDK takes: see _run_http."""
    switch = "enable_automatic_graceful_drain"
    status = type("AppStatus", (), {switch: True} if has_the_switch else {})
    monkeypatch.setattr("sse_starlette.sse.AppStatus", status)

    def told(self: Any, sig: int, frame: Any) -> None:  # which sse-starlette replaces
        self.should_exit = True

    monkeypatch.setattr(uvicorn.Server, "handle_exit", told)
    seen: list[Any] = []

    def stopped(self: Any, sockets: list[socket.socket]) -> None:
        assert not self.config.access_log  # who called is not written down
        before = signal.getsignal(signal.SIGINT)
        try:
            self.handle_exit(signal.SIGINT, None)
            seen.append((self.should_exit, signal.getsignal(signal.SIGINT), sockets,
                         getattr(status, switch, None)))  # fmt: skip
        finally:
            signal.signal(signal.SIGINT, before)
        raise KeyboardInterrupt  # as the server of uvicorn, once it has stopped

    monkeypatch.setattr(uvicorn.Server, "run", stopped)
    with socket.create_server(("127.0.0.1", 0)) as listening:
        rodlift_mcp._run_http(application(), listening)
    assert seen == [(True, signal.SIG_DFL, [listening], False if has_the_switch else None)]
    assert getattr(status, switch, None) is (True if has_the_switch else None)


# The command as a process ------------------------------------------------------------------

COMMAND: Final = [sys.executable, "-m", "rodlift.mcp", "--http", "--port", "0"]


@contextlib.contextmanager
def process() -> Iterator[tuple[subprocess.Popen[str], str]]:
    """The command with a token of the environment, and the address that it says."""
    environment = {**os.environ, rodlift_mcp._TOKEN_VARIABLE: TOKEN}
    with subprocess.Popen(
        COMMAND, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", env=environment,
    ) as started:  # fmt: skip
        try:
            assert started.stderr is not None
            address = re.search(r"http://\S+/mcp", started.stderr.readline())
            assert address is not None
            yield started, address[0]
        finally:
            started.kill()


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_the_command_serves_a_client_over_http(mode: str) -> None:
    """What the process answers is what this process computes, to the last digit."""
    calls = [(name, each[0]) for name, each in {**VALID_FLOW, **VALID_ROD_PUMP}.items()]

    async def session(address: str) -> None:
        headers = {"Authorization": BEARER}
        async with (
            httpx2.AsyncClient(headers=headers, timeout=120) as over,
            Client(streamable_http_client(address, http_client=over), mode=mode) as client,
        ):
            listed = await client.list_tools()
            assert [tool.name for tool in listed.tools] == list(TOOLS)
            results = await asyncio.gather(*(client.call_tool(*each) for each in calls))
            for (name, arguments), result in zip(calls, results, strict=True):
                expected = call(name, arguments)
                assert result.structured_content == expected
                assert [part.text for part in result.content if part.type == "text"] == [
                    text_of(expected)
                ]

    with process() as (_, address):
        asyncio.run(session(address))


def sent(address: str, name: str, arguments: dict[str, Any]) -> http.client.HTTPConnection:
    """A connection on which a call has been sent, and its answer not yet read."""
    host, port = re.findall(r"//(.*):(\d+)/", address)[0]
    connection = http.client.HTTPConnection(host, int(port), timeout=120)
    headers = {k: v for k, v in HEADERS.items() if k != "host"} | {"Authorization": BEARER}
    connection.request(
        "POST", "/mcp", message("tools/call", name=name, arguments=arguments), headers
    )
    return connection


def answer(connection: http.client.HTTPConnection) -> Reply:
    with contextlib.closing(connection):
        response = connection.getresponse()
        return Reply(response.status, dict(response.getheaders()), response.read())


def long_call(cycles: int) -> dict[str, Any]:
    """The simulation of the guide on the finest grid: about half a second for each cycle."""
    arguments = VALID_ROD_PUMP["rod_pump_simulate"][0]
    return {**arguments, "options": {"points_per_cycle": 25_000, "cycles": cycles}}


@pytest.mark.skipif(sys.platform == "win32", reason="a signal of POSIX")
@pytest.mark.parametrize(("sign", "status"), [(signal.SIGINT, 0), (signal.SIGTERM, -15)])
def test_a_signal_lets_the_calls_that_run_end(sign: signal.Signals, status: int) -> None:
    with process() as (started, address):
        waiting = sent(address, "rod_pump_simulate", long_call(2))
        # Answered beside the long call, which the server has begun by then.
        assert answer(sent(address, "methods", {})).status == 200
        started.send_signal(sign)
        answered = answer(waiting)
        assert answered.status == 200
        assert "server" not in {name.lower() for name in answered.headers}
        body = json.loads(answered.body.decode().partition("data: ")[2])
        assert body["result"]["structuredContent"]["command"] == "simulate"
        assert started.wait(120) == status
        assert started.stderr is not None
        assert started.stderr.read() == ""


@pytest.mark.skipif(sys.platform == "win32", reason="a signal of POSIX")
def test_a_second_interrupt_ends_the_process_at_once() -> None:
    with process() as (started, address), contextlib.ExitStack() as after:
        begun = sent(address, "rod_pump_simulate", long_call(100))
        after.callback(begun.close)
        assert answer(sent(address, "methods", {})).status == 200
        started.send_signal(signal.SIGINT)
        with pytest.raises(subprocess.TimeoutExpired):
            started.wait(1)  # for the call
        started.send_signal(signal.SIGINT)
        assert started.wait(10) == -signal.SIGINT
