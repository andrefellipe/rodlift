# Security policy

## Supported versions

Security fixes are made for the latest release of rodlift.

## Reporting a vulnerability

Please do not open a public issue. Report it privately through GitHub:
[Security → Report a vulnerability](https://github.com/andrefellipe/rodlift/security/advisories/new).
You should get a reply within a week; once a fix is released the advisory is published.

rodlift is a calculation library that opens no connection and reads no file by itself.
One part of it takes what others send: the server for AI assistants, `rodlift-mcp`, which
with `--http` listens at an address. A request that it should have refused, such as one of
a web page or without the token, is worth a report, and so is a call that takes far more
time or memory than [the guide](https://rodlift.andrefellipelabs.com/latest/mcp/) says.
Other reports will mostly concern dependencies or the release process.
