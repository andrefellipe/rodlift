"""Citations and cross-references of the API pages: each becomes a link.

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

The docstrings name other objects as Sphinx does, as ``:func:`simulate``` or
``:class:`~rodlift.pvt.BlackOil```, which Markdown shows as text. Each such
cross-reference becomes a link to the entry of its object. Its target is looked up as
Sphinx looks it up: in the object whose docstring has it, then in what holds that
object (the class, the module, the packages), and then as a full path. An object of
another package (``ValueError``, ``numpy.interp``) or of a private module is shown as
code without a link. A field of a class that is described in the *Attributes* section of
the class has no entry of its own, and its cross-reference goes to the class.

``mkdocs_hooks.py`` checks the pages that come out.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from typing import Any

import griffe

# A warning of a logger of mkdocs fails ``mkdocs build --strict``; one of Griffe's is only
# shown.
log = logging.getLogger("mkdocs.plugins.rodlift.citations")

CITATION = re.compile(r"\[(?P<key>[A-Za-z][A-Za-z0-9]*)\]_")
DEFINITION = re.compile(r"^(?P<indent>[ \t]*)\.\. \[(?P<key>[A-Za-z][A-Za-z0-9]*)\][ \t]+", re.M)
ROLE = re.compile(r":(?P<role>func|class|meth|attr|data|mod|exc|obj|const):`(?P<target>[^`\s]+)`")
"""A cross-reference of Sphinx, such as ``:func:`simulate```."""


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


def shown_name(target: str) -> str:
    """What a cross-reference shows: its target, or after a tilde the last part of it."""
    if target.startswith("~"):
        return target.rsplit(".", 1)[-1]
    return target


def link_roles(text: str, entry: Callable[[str], str | None]) -> str:
    """A docstring with its cross-references as links to the entries of their objects.

    ``entry`` gives the path of the entry that shows the object of a target (written
    without its tilde), or None. A cross-reference without an entry is shown as code.
    """

    def link(match: re.Match[str]) -> str:
        name = f"`{shown_name(match['target'])}`"
        path = entry(match["target"].removeprefix("~"))
        # A cross-reference of mkdocs-autorefs, which links to the page of the entry.
        return name if path is None else f"[{name}][{path}]"

    return ROLE.sub(link, text)


def _private(path: str) -> bool:
    """Whether a path has a private part, such as ``rodlift._report``; ``__version__`` is not."""
    return any(p.startswith("_") and not p.endswith("__") for p in path.split("."))


def shown(obj: griffe.Object) -> bool:
    """Whether a page has an entry for an object.

    ``mkdocs.yml`` shows what is public (``filters: public``) and has a docstring
    (``show_if_no_docstring`` is false), in every public module.
    """
    while not obj.is_module:
        if not obj.is_public or not obj.docstring:
            return False
        obj = obj.parent  # type: ignore[assignment]
    return not _private(obj.path)


def find(package: griffe.Module, path: str) -> griffe.Object | None:
    """The object of a full path in the package, where it is defined; None if there is none."""
    prefix = package.path + "."
    if path == package.path:
        return package
    if not path.startswith(prefix):
        return None
    try:
        found = package[path.removeprefix(prefix)]
        return found.final_target if found.is_alias else found  # type: ignore[no-any-return]
    except (KeyError, griffe.AliasResolutionError, griffe.CyclicAliasError):
        return None


def entry(obj: griffe.Object) -> str | None:
    """The path of the entry that shows an object: its own, or the one of its class."""
    if shown(obj):
        return obj.path
    holder = obj.parent
    if (
        obj.is_attribute
        and not obj.docstring
        and not obj.name.startswith("_")
        and holder is not None
        and holder.is_class
        and shown(holder)
    ):
        return holder.path  # a field described in the Attributes section of its class
    return None


def resolve(package: griffe.Module, item: griffe.Object, target: str) -> griffe.Object | None:
    """The object that a cross-reference in the docstring of ``item`` names, or None."""
    scope: griffe.Object | None = item
    while scope is not None:
        found = find(package, f"{scope.path}.{target}")
        if found is not None:
            return found
        scope = scope.parent
    return find(package, target)


def exports(package: griffe.Module) -> dict[str, str | None]:
    """Each name that a public module lists in its ``__all__``, and the path of its entry."""
    found: dict[str, str | None] = {}

    def read(module: griffe.Module) -> None:
        if _private(module.path):
            return
        for name in module.exports or ():
            target = find(package, f"{module.path}.{name}")
            found[f"{module.path}.{name}"] = None if target is None else entry(target)
        for member in module.modules.values():
            if not member.is_alias:
                read(member)

    read(package)
    return found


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


def link_cross_references(package: griffe.Module) -> list[tuple[str, str]]:
    """Rewrite the cross-references of the docstrings of a package as links.

    Returns those whose target is a path of the package that names nothing, as pairs of
    object path and target.
    """
    unknown: list[tuple[str, str]] = []

    def apply(item: griffe.Object) -> None:
        if item.docstring is not None:

            def target_entry(target: str) -> str | None:
                found = resolve(package, item, target)
                if found is None:
                    if target.startswith(package.path + "."):
                        unknown.append((item.path, target))
                    return None
                return entry(found)

            item.docstring.value = link_roles(item.docstring.value, target_entry)
        for member in item.members.values():
            if not member.is_alias:
                apply(member)  # type: ignore[arg-type]

    apply(package)
    return unknown


class Citations(griffe.Extension):
    """Rewrite the citations, references and cross-references of a loaded package."""

    def on_package(self, *, pkg: griffe.Module, **kwargs: Any) -> None:
        """Rewrite the docstrings of a package, and say what cannot become a link."""
        for path, key in rewrite(pkg):
            # A private object is not on a page; its citation is still worth a reference.
            log.warning("%s cites [%s]_, which no docstring around it lists", path, key)
        for path, target in link_cross_references(pkg):
            log.warning("%s names %s, which is not in the package", path, target)
