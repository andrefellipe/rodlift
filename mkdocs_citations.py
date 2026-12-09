"""Citations of the API pages: each marker becomes a link to its reference.

The docstrings cite their sources as ``[Name2000]_`` and list them in a *References*
section as ``.. [Name2000] Author (2000). Title.`` The API pages render the docstrings as
Markdown, which knows neither form: an underscore between two punctuation marks opens or
closes emphasis, so two citations in one paragraph lost their underscores and set the
text between them in italics, and a list of references came out as one paragraph.

This Griffe extension, which ``mkdocstrings`` loads (``mkdocs.yml``), rewrites the
docstrings before they are rendered: a citation becomes a link to the entry of its
reference, and the entries become a list, each with an anchor. A citation is looked up
in the docstring that has it, then in those around it (the class, the module) and then
in the other docstrings of its module, which are on the same page. The docstrings in the
source stay as they are.

``mkdocs_hooks.py`` checks the pages that come out.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from typing import Any

import griffe

log = logging.getLogger("griffe.citations")  # mkdocstrings shows it with the build

CITATION = re.compile(r"\[(?P<key>[A-Za-z][A-Za-z0-9]*)\]_")
DEFINITION = re.compile(r"^(?P<indent>[ \t]*)\.\. \[(?P<key>[A-Za-z][A-Za-z0-9]*)\][ \t]+", re.M)


def anchor(path: str, key: str) -> str:
    """The anchor of a reference: the object whose docstring lists it, and its key."""
    return f"ref-{path}-{key}"


def defined(text: str) -> set[str]:
    """The keys of the references that a docstring lists."""
    return {match["key"] for match in DEFINITION.finditer(text)}


def link_citations(text: str, holder: Callable[[str], str | None]) -> tuple[str, list[str]]:
    """A docstring with its citations as links, and the keys that have no reference.

    ``holder`` gives the path of the object whose docstring lists a key, or None. A
    citation without a reference keeps its brackets and loses the underscore, so that it
    cannot open emphasis.
    """
    missing: list[str] = []

    def link(match: re.Match[str]) -> str:
        key = match["key"]
        path = holder(key)
        if path is None:
            missing.append(key)
            return f"\\[{key}\\]"
        # Written as HTML: mkdocstrings puts the name of the object in front of the target
        # of a Markdown link inside a docstring, and leaves the anchors of the entries alone.
        return f'<a href="#{anchor(path, key)}">[{key}]</a>'

    return CITATION.sub(link, text), missing


def list_references(text: str, path: str) -> str:
    """A docstring with its references as a list, each entry with an anchor.

    The lines of an entry after the first stay as they are: they are indented, which
    continues the item of the list.
    """

    def entry(match: re.Match[str]) -> str:
        key = match["key"]
        return f'{match["indent"]}- <a id="{anchor(path, key)}"></a>**\\[{key}\\]** '

    return DEFINITION.sub(entry, text)


def rewrite(obj: griffe.Object) -> list[tuple[str, str]]:
    """Rewrite the docstrings of an object and of everything in it.

    Returns the citations without a reference, as pairs of object path and key.
    """
    keys: dict[str, set[str]] = {}

    def collect(item: griffe.Object) -> None:
        if item.docstring is not None:
            found = defined(item.docstring.value)
            if found:
                keys[item.path] = found
        for member in item.members.values():
            if not member.is_alias:
                collect(member)  # type: ignore[arg-type]

    missing: list[tuple[str, str]] = []

    def apply(item: griffe.Object) -> None:
        if item.docstring is not None:

            def holder(key: str) -> str | None:
                scope: griffe.Object | None = item
                module = item.path
                while scope is not None:
                    if key in keys.get(scope.path, ()):
                        return scope.path
                    if scope.is_module:
                        module = scope.path
                        break
                    scope = scope.parent  # type: ignore[assignment]
                # Then another object of the same module, which is on the same page.
                for path in sorted(keys):
                    if path.startswith(module + ".") and key in keys[path]:
                        return path
                return None

            text, without = link_citations(item.docstring.value, holder)
            item.docstring.value = list_references(text, item.path)
            missing.extend((item.path, key) for key in without)
        for member in item.members.values():
            if not member.is_alias:
                apply(member)  # type: ignore[arg-type]

    collect(obj)
    apply(obj)
    return missing


class Citations(griffe.Extension):
    """Rewrite the citations and references of a package when it has been loaded."""

    def on_package(self, *, pkg: griffe.Module, **kwargs: Any) -> None:
        """Rewrite the docstrings of a package, and say which citations have no reference."""
        for path, key in rewrite(pkg):
            # A private object is not on a page; its citation is still worth a reference.
            log.warning("%s cites [%s]_, which no docstring around it lists", path, key)
