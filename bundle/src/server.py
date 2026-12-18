"""The server of rodlift for AI assistants, started as the manifest of the bundle says.

A desktop assistant that installs the bundle runs this file with ``uv run``, in an
environment where uv has installed what ``pyproject.toml`` asks for: ``rodlift-mcp`` of
the version of the bundle. The server is that of the command ``rodlift-mcp``, on the
standard input and output.
"""

import sys

from rodlift.mcp import main

if __name__ == "__main__":
    sys.exit(main())
