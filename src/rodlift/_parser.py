"""The parser of a command line, of the two programs: ``rodlift`` and ``rodlift-mcp``."""

from __future__ import annotations

import argparse
import contextlib
import sys
from typing import Any, NoReturn

from rodlift._data import one_line


class Parser(argparse.ArgumentParser):
    """A parser whose words are whole, and that writes a refusal for a person or not at all.

    An option is not found by the start of its name: ``--pres`` is not ``--pressure``,
    so that an option added later cannot change what a command line means. The standard
    output is for a result, or belongs to the protocol of the server: of a command line
    that is refused it gets nothing, whatever became of the standard error.
    """

    def __init__(self, **keywords: Any) -> None:
        keywords.setdefault("allow_abbrev", False)
        keywords.setdefault("formatter_class", argparse.RawDescriptionHelpFormatter)
        super().__init__(**keywords)

    def error(self, message: str) -> NoReturn:
        """Refuse the command line: the usage and one line, however long what was typed.

        Where the process has no standard error, only the exit status says it: argparse
        would write the usage on the standard output then. A closed file counts as none:
        from Python 3.15 on argparse asks it for its colours, which raises an error.
        """
        if sys.stderr is None or getattr(sys.stderr, "closed", False):
            self.exit(2)
        super().error(one_line(message))

    def _print_message(self, message: str, file: Any = None) -> None:
        """Write the help, the version or a refusal, also to a stream that is a closed file.

        argparse writes nothing to a stream that is not there or that takes no more, and
        goes on. A closed file raises another error, which is taken in the same way
        here: the status is still that of the command line.
        """
        with contextlib.suppress(ValueError):
            super()._print_message(message, file)
