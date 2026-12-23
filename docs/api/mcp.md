# Server for AI assistants

`pip install "rodlift[mcp]"`, or `pip install rodlift-mcp`, installs the command
`rodlift-mcp`: a server of the [Model Context Protocol](https://modelcontextprotocol.io)
that gives calculations of rodlift to an AI assistant as tools. Its guide is
[rodlift from an AI assistant](../mcp.md), which says how an assistant starts the server,
the rules that every tool follows, the form of an answer and what the server does not do.

This page lists the tools with their arguments. It is written from what the server
publishes when the documentation is built, so that it says what a model reads. The
server also gives an assistant the JSON Schema of the arguments and of the answer of each
tool, which the repository holds in `tests/mcp.json`.

The names of the tools, their arguments, the keys of an answer and the statuses are part
of the public API, whose stability [Scope and limitations](../scope.md) describes. The
words of a title and of a description are for a model, and may change in any release.

<!-- tools of rodlift -->

## The Python module

The command is `rodlift.mcp.main`. `rodlift.mcp.application` is the server over HTTP as an
ASGI application, and `rodlift.mcp.server` builds the same server for a program that runs
it in another way.

::: rodlift.mcp
    options:
      heading_level: 3
