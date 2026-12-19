"""The reference of the tools for AI assistants, written when the documentation is built.

A line

    <!-- tools of rodlift -->

in a page stands for the reference of the tools that the server ``rodlift-mcp`` gives to
an assistant: each tool with its title, the description that a model reads, its
arguments and the statuses of its answer. The text is written from
``rodlift._tools``, which is what the server publishes, so the page cannot name an
argument that a tool does not have, or leave out one that it has (``hooks`` in
``mkdocs.yml``). Nothing here needs the SDK of the protocol, which the environment that
builds the documentation does not install.

What is written has headings, paragraphs, a quotation, tables and code, and no list: the
build compares the lists of a page with those of its Markdown (``mkdocs_hooks.py``).
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from rodlift._cli import reference as commands
from rodlift._status import MEANINGS
from rodlift._tools import (
    MOST_CARD_POINTS,
    MOST_CYCLES,
    MOST_POINTS,
    MOST_SECTIONS,
    MOST_VALUES,
    TOOLS,
    Tool,
    reference,
)
from rodlift.case import Case

if TYPE_CHECKING:
    from mkdocs.config.defaults import MkDocsConfig
    from mkdocs.structure.files import Files
    from mkdocs.structure.pages import Page

MARKER = re.compile(r"^<!-- tools of rodlift -->[ \t]*$", re.MULTILINE)
PAGE = "api/mcp.md"
"""The page that has the line. One without it would be an empty reference."""

PARTS = tuple(field.name for field in dataclasses.fields(Case))
"""The parts of a case, which a tool takes under their names and in their form."""
COMMANDS = frozenset(commands())
"""The commands that the program ``rodlift`` has. The calculation of a tool has the name of
a command, and the page names the command only where the program has it."""

_SPECIAL = re.compile(r"([\\`*_{}\[\]<>|])")


def plain(text: str) -> str:
    """A text as Markdown shows it to the letter, also in a cell of a table."""
    escaped = _SPECIAL.sub(r"\\\1", " ".join(text.split()))
    return escaped.replace("\\<", "&lt;").replace("\\>", "&gt;")


def _sentence(text: str) -> str:
    """A text as a sentence of a page: a capital letter first, and a full stop."""
    text = " ".join(text.split())
    return text[:1].upper() + text[1:] + ("" if text.endswith(".") else ".")


def _argument(argument: Mapping[str, Any]) -> str:
    """The row of one argument: its name, whether a call must have it, and what it is."""
    said = plain(_sentence(argument["description"]))
    if argument["name"] in PARTS:
        said += f" It has the form of the part `{argument['name']}` of a [case](../case.md)."
    required = "yes" if argument["required"] else "no"
    return f"| `{argument['name']}` | {required} | {said} |"


def tool(described: Tool, said: Mapping[str, Any]) -> list[str]:
    """The section of one tool."""
    if described.command in COMMANDS:
        statuses = (
            f"The answer is that of the command `rodlift {described.command}`. The statuses "
            "that it may have:"
        )
    else:
        statuses = "The statuses that its answer may have:"
    return [
        f"## `{described.name}`",
        "",
        f"**{plain(said['title'])}.** What a model reads of the tool:",
        "",
        "> " + plain(said["description"]),
        "",
        "| Argument | Required | What it is |",
        "|---|---|---|",
        *(_argument(each) for each in said["arguments"]),
        "",
        statuses,
        "",
        "| Status | Meaning |",
        "|---|---|",
        *(
            f"| `{status}` | {plain(_sentence(MEANINGS[status]))} |"
            for status in described.statuses
        ),
        "",
    ]


def written() -> str:
    """The reference of the tools as Markdown: the tools in their order, then the bounds."""
    lines: list[str] = []
    said = reference()
    for name, described in TOOLS.items():
        lines += tool(described, said[name])
    lines += [
        "## The size of a call",
        "",
        f"The arguments of one call hold {MOST_VALUES:,} values at most: every number, text, "
        f"list and object counts for one. The pipe of a well has {MOST_SECTIONS} sections at "
        f"most, and so does the rod string of a pump. A measured card has {MOST_CARD_POINTS:,} "
        f"points at most. A simulation of a rod pump runs {MOST_CYCLES} cycles at most, and the "
        "rod string of a simulation or of a diagnosis is one that a stress wave travels within "
        "a cycle of the pump. A profile, a curve, a card or a cycle of an answer has "
        f"{MOST_POINTS} points at most. A call beyond one of these is refused.",
    ]
    return "\n".join(lines)


def on_page_markdown(markdown: str, page: Page, config: MkDocsConfig, files: Files) -> str:
    """Put the reference in the place of its line."""
    found = len(MARKER.findall(markdown))
    if page.file.src_uri == PAGE and found != 1:
        msg = f"{PAGE} has the line of the tools {found} times, and it is written once"
        raise ValueError(msg)
    return MARKER.sub(lambda _: written(), markdown) if found else markdown
