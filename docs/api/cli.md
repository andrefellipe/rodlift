# Command-line program

`pip install rodlift` installs the program `rodlift` beside the library, and
`python -m rodlift` runs the same program. Its guide is
[rodlift from the command line](../cli.md), which has the rules that every command
follows, the form of the JSON and what the exit statuses mean for a script.

This page lists the commands with their arguments. It is written from the parser of the
program when the documentation is built, so that it says what the program takes.
`rodlift --help` lists the commands, `rodlift --version` writes the version of rodlift,
and every command has `--help`, with these arguments and this example.

The commands, their arguments, the keys of the JSON and the exit statuses are part of
the public API, whose stability [Scope and limitations](../scope.md) describes. The
Python module behind the program is private.

`rodlift mcp` is not listed below: it computes nothing itself, and starts the server for
AI assistants, the command `rodlift-mcp` of [its reference](mcp.md), on the standard
input and output. It takes no argument, and exits with the status 0 when the assistant
has closed the input, 2 for a command line that is refused, and 3 where the server
cannot serve: the SDK of the protocol is not installed (`pip install "rodlift[mcp]"`),
or the standard input or output is missing, is not a stream of bytes, or fails.

<!-- commands of rodlift -->
