"""The reference of the command-line program, written when the documentation is built.

A line

    <!-- commands of rodlift -->

in a page stands for the reference of the program ``rodlift``: each command with its
arguments and its example, and the exit statuses. The text is written from
``rodlift._cli.reference()``, which reads the parser of the program, and from
``rodlift._cli.EXIT_STATUSES``. So the page cannot name an option that the program does
not have, or leave out one that it has (``hooks`` in ``mkdocs.yml``).

What is written has headings, paragraphs, tables and code, and no list: the build
compares the lists of a page with those of its Markdown (``mkdocs_hooks.py``).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

from rodlift._cli import EXIT_STATUSES, reference

if TYPE_CHECKING:
    from mkdocs.config.defaults import MkDocsConfig
    from mkdocs.structure.files import Files
    from mkdocs.structure.pages import Page

MARKER = re.compile(r"^<!-- commands of rodlift -->[ \t]*$", re.MULTILINE)
PAGE = "api/cli.md"
"""The page that has the line. One without it would be an empty reference."""

_SPECIAL = re.compile(r"([\\`*_{}\[\]<>|])")


def plain(text: str) -> str:
    """A text as Markdown shows it to the letter, also in a cell of a table."""
    escaped = _SPECIAL.sub(r"\\\1", " ".join(text.split()))
    return escaped.replace("\\<", "&lt;").replace("\\>", "&gt;")


def _written(argument: Mapping[str, Any]) -> str:
    """An argument as a command line has it: ``CASE``, ``--pressure QUANTITY``, ``--json``."""
    name, value = argument["name"], argument["value"]
    return f"{name} {value}" if value else str(name)


def usage(name: str, arguments: Sequence[Mapping[str, Any]]) -> str:
    """The form of a command: what is given by its place first, an optional part in brackets."""
    by_place = [each for each in arguments if not each["name"].startswith("-")]
    by_name = [each for each in arguments if each["name"].startswith("-")]
    parts = [
        _written(each) if each["required"] else f"[{_written(each)}]"
        for each in (*by_place, *by_name)
    ]
    return " ".join(["rodlift", name, *parts])


def _sentence(text: str) -> str:
    """A help text of the parser as a sentence of a page."""
    text = " ".join(text.split())
    return text[:1].upper() + text[1:] + ("" if text.endswith(".") else ".")


def command(name: str, described: Mapping[str, Any]) -> list[str]:
    """The section of one command."""
    arguments = described["arguments"]
    lines = [
        f"## `rodlift {name}`",
        "",
        plain(described["summary"]),
        "",
        "```text",
        usage(name, arguments),
        "```",
        "",
        "| Argument | Required | What it is |",
        "|---|---|---|",
    ]
    lines += [
        f"| `{_written(each)}` | {'yes' if each['required'] else 'no'} "
        f"| {plain(_sentence(each['help']))} |"
        for each in arguments
    ]
    return [*lines, "", "Example:", "", "```bash", described["example"], "```", ""]


def written() -> str:
    """The reference of the program as Markdown: the commands, then the exit statuses."""
    lines: list[str] = []
    for name, described in reference().items():
        lines += command(name, described)
    lines += ["## Exit statuses", "", "| Status | Meaning |", "|---|---|"]
    lines += [f"| {status} | {plain(meaning)} |" for status, meaning in EXIT_STATUSES.items()]
    return "\n".join(lines)


def on_page_markdown(markdown: str, page: Page, config: MkDocsConfig, files: Files) -> str:
    """Put the reference in the place of its line."""
    found = len(MARKER.findall(markdown))
    if page.file.src_uri == PAGE and found != 1:
        msg = f"{PAGE} has the line of the commands {found} times, and it is written once"
        raise ValueError(msg)
    return MARKER.sub(lambda _: written(), markdown) if found else markdown
