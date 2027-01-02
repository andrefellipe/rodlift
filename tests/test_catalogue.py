"""The methods of ``rodlift methods`` are those of the API, with the sources of its docstrings.

``rodlift._catalogue`` lists the methods that are chosen by a name, kind by kind, with
the references that each one cites. Nothing of it is kept by hand alone: the names are
those of the ``Literal`` aliases of the public API, the places where a method is chosen
are arguments and fields that take those names, and the sources are the references that
the documentation of each method cites, in the words of the docstrings that define them.
The methods of one kind, the inflow relationships, are classes: their names are those that
the reader of a case takes.
"""

from __future__ import annotations

import ast
import dataclasses
import importlib
import inspect
import json
import re
import textwrap
import types
import typing
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any, TypeAlias

import pytest

import rodlift
from rodlift import _catalogue, _data, inflow
from rodlift._catalogue import CITATIONS, KINDS, Use, default_of, with_what_they_cite
from rodlift.case import Case, schema
from rodlift.flow import available_correlations, get_correlation, holdup
from rodlift.flow.correlations import CorrelationName
from rodlift.flow.oil_water import LiquidDensityMethod
from rodlift.pvt.liquid import LiquidViscosityMethod
from rodlift.pvt.oil import (
    DeadOilViscosityMethod,
    LiveOilViscosityMethod,
    OilCompressibilityMethod,
    OilFVFMethod,
    SolutionGORMethod,
    UndersaturatedViscosityMethod,
)
from rodlift.rodpump.design import GoodmanMethod
from rodlift.rodpump.diagnose import DiagnosticMethod
from rodlift.rodpump.slippage import SlippageMethod
from rodlift.traverse.temperature import TemperatureModel

ALIASES: dict[str, Any] = {
    "pressure_gradient": CorrelationName,
    "liquid_holdup": holdup.HoldupMethod,
    "solution_gor": SolutionGORMethod,
    "oil_fvf": OilFVFMethod,
    "oil_compressibility": OilCompressibilityMethod,
    "dead_oil_viscosity": DeadOilViscosityMethod,
    "live_oil_viscosity": LiveOilViscosityMethod,
    "undersaturated_oil_viscosity": UndersaturatedViscosityMethod,
    "liquid_viscosity": LiquidViscosityMethod,
    "liquid_density": LiquidDensityMethod,
    "temperature_profile": TemperatureModel,
    "plunger_slippage": SlippageMethod,
    "allowable_rod_stress": GoodmanMethod,
    "pump_card": DiagnosticMethod,
}
"""The alias of the public API whose names are the methods of each kind."""

DESCRIBED_IN: dict[str, str] = {
    "solution_gor": "rodlift.pvt.oil:solution_gor",
    "oil_fvf": "rodlift.pvt.oil:saturated_oil_fvf",
    "oil_compressibility": "rodlift.pvt.oil:oil_compressibility",
    "dead_oil_viscosity": "rodlift.pvt.oil:dead_oil_viscosity",
    "live_oil_viscosity": "rodlift.pvt.oil:live_oil_viscosity",
    "undersaturated_oil_viscosity": "rodlift.pvt.oil:undersaturated_oil_viscosity",
    "liquid_viscosity": "rodlift.pvt.liquid:liquid_viscosity",
    "liquid_density": "rodlift.flow.oil_water:in_situ_water_holdup",
    "plunger_slippage": "rodlift.rodpump.slippage",
    "pump_card": "rodlift.rodpump.diagnose",
}
"""Where each method of a kind is said with its reference: ``module:function``, or a module."""

DEFINED_IN: dict[str, str] = {
    "temperature_profile": "rodlift.traverse.temperature",
    "allowable_rod_stress": "rodlift.rodpump.design",
}
"""The module of a kind whose docstring names the references before the methods, in prose."""

_DEFINITION = re.compile(
    r"^\.\. \[(?P<key>\w+)\] (?P<text>.*?)(?=^\.\. \[|^\S|\Z)", re.MULTILINE | re.DOTALL
)
_CITED = re.compile(r"\[(\w+)\]_")
_Texts: TypeAlias = dict[str, list[str]]
"""The texts of a reference, and the docstrings that have each."""
PUBLIC = json.loads(Path(__file__).with_name("public_api.json").read_text(encoding="utf-8"))


def _definitions(doc: str) -> dict[str, str]:
    """The references that a docstring defines, each in one line."""
    return {found["key"]: " ".join(found["text"].split()) for found in _DEFINITION.finditer(doc)}


def _defined(module: types.ModuleType) -> dict[str, str]:
    """The references that the docstring of a module defines."""
    return _definitions(module.__doc__ or "")


def _every_definition(sources: Iterable[tuple[str, str]] | None = None) -> dict[str, _Texts]:
    """Every text of a reference in the docstrings, by its key, with the places of each text.

    The docstrings are those of the modules, the classes and the functions of the package,
    read in its source so that no private one is left out, or those of ``sources``, as
    pairs of a name and the source of a module.
    """
    if sources is None:
        root = Path(rodlift.__path__[0])
        sources = [
            (str(path.relative_to(root)), path.read_text(encoding="utf-8"))
            for path in sorted(root.rglob("*.py"))
        ]
    texts: dict[str, _Texts] = {}
    for name, source in sources:
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
                place = name if isinstance(node, ast.Module) else f"{name}, {node.name}"
                for key, text in _definitions(ast.get_docstring(node) or "").items():
                    texts.setdefault(key, {}).setdefault(text, []).append(place)
    return texts


def _written_twice(definitions: dict[str, _Texts]) -> dict[str, _Texts]:
    """The references that have more than one text."""
    return {key: texts for key, texts in definitions.items() if len(texts) > 1}


def _cited(text: str) -> tuple[str, ...]:
    """The keys that a text cites, each once, in the order in which they come first."""
    return tuple(dict.fromkeys(_CITED.findall(text)))


def _named(path: str) -> Any:
    """What a public name is: ``rodlift.rodpump.diagnose`` is the function, not its module."""
    module, _, name = path.rpartition(".")
    return getattr(importlib.import_module(module), name)


def _text_of(place: str) -> tuple[str, types.ModuleType]:
    """The docstring of ``module:function`` or of a module, and the module."""
    name, _, function = place.partition(":")
    module = importlib.import_module(name)
    doc = inspect.getdoc(getattr(module, function)) if function else module.__doc__
    assert doc, place
    return doc, module


def _names_taken(hint: Any) -> set[str]:
    """Every name that a type hint takes: the values of the ``Literal`` inside it."""
    if typing.get_origin(hint) is typing.Literal:
        return {value for value in typing.get_args(hint) if isinstance(value, str)}
    return set().union(*(_names_taken(inner) for inner in typing.get_args(hint)))


NO_METHOD = {
    "condition": "what the card of a pump shows",
    "criterion": "what a balanced unit is",
    "geometry": "how a pumping unit is built",
    "part": "a part of a case",
    "start": "the end of the pipe that a traverse starts from",
    "status": "how a calculation ended",
    "syntax": "the language of a text",
}
"""The public arguments and fields that take one of a few names, and are of no kind of method."""


def _arguments(owner: Any) -> Iterator[tuple[str, Any]]:
    """The arguments of every form of a function, each with its hint; or the fields of a
    class, with the arguments of its public methods."""
    if inspect.isclass(owner):
        yield from typing.get_type_hints(owner).items()
        for name in vars(owner):
            method = getattr(owner, name)
            if not name.startswith("_") and callable(method):
                yield from _arguments(method)
        return
    for form in typing.get_overloads(owner) or [owner]:
        hints = typing.get_type_hints(form)
        yield from ((key, hint) for key, hint in hints.items() if key != "return")


def _public_arguments() -> list[tuple[str, Any, str, Any]]:
    """Each argument of the public functions and classes: the place, the object, its hint."""
    return [
        (f"{module}.{name}", owner, argument, hint)
        for module, names in PUBLIC.items()
        if module != "rodlift.mcp"  # the server, which takes no method
        for name in names
        for owner in [getattr(importlib.import_module(module), name)]
        if inspect.isclass(owner) or inspect.isfunction(owner)
        for argument, hint in _arguments(owner)
    ]


def _takes_an_inflow(hint: Any) -> bool:
    """Whether a type hint takes an inflow relationship: the protocol, or one of the classes."""
    return hint is inflow.InflowPerformance or any(
        _takes_an_inflow(inner) for inner in typing.get_args(hint)
    )


CLASSES = [kind for kind, entry in KINDS.items() if entry.are_classes]
USES = [(kind, use) for kind in KINDS if kind not in CLASSES for use in KINDS[kind].uses]
METHODS = [(kind, name) for kind, entry in KINDS.items() for name in entry.names]


def test_the_kinds_are_those_that_the_tests_know() -> None:
    assert CLASSES == ["inflow_relationship"]
    assert [kind for kind in KINDS if kind not in CLASSES] == list(ALIASES)
    assert set(DESCRIBED_IN) | set(DEFINED_IN) | {"pressure_gradient", "liquid_holdup"} == set(
        ALIASES
    )


@pytest.mark.parametrize("kind", ALIASES)
def test_the_methods_of_a_kind_are_the_names_of_its_alias(kind: str) -> None:
    names = typing.get_args(ALIASES[kind])
    assert KINDS[kind].names == names
    assert tuple(KINDS[kind].sources) == names
    assert KINDS[kind].what
    assert KINDS[kind].what[0].islower()
    assert not KINDS[kind].what.endswith(".")


def test_the_flow_correlations_are_those_of_the_package() -> None:
    assert list(KINDS["pressure_gradient"].names) == available_correlations()
    assert KINDS["liquid_holdup"].names == holdup.HOLDUP_METHODS


@pytest.mark.parametrize(("kind", "use"), USES, ids=lambda value: getattr(value, "where", value))
def test_a_method_is_chosen_where_the_catalogue_says(kind: str, use: Use) -> None:
    """The place is public, takes the names of the kind, and has one of them as its default."""
    module, _, name = use.where.rpartition(".")
    assert name in PUBLIC[module], f"{use.where} is not in the public API"
    owner = _named(use.where)
    hints = typing.get_type_hints(owner)
    assert _names_taken(hints[use.argument]) == set(KINDS[kind].names)
    assert default_of(use) in KINDS[kind].names
    if dataclasses.is_dataclass(owner):
        assert use.argument in {field.name for field in dataclasses.fields(owner)}
    else:
        assert use.argument in inspect.signature(owner).parameters


def test_every_public_place_that_takes_a_method_is_in_the_catalogue() -> None:
    """The other way round: no function or class takes a method and is left out."""
    kind_of = {frozenset(entry.names): kind for kind, entry in KINDS.items()}
    assert len(kind_of) == len(KINDS)
    listed = {(id(_named(use.where)), use.argument): kind for kind, use in USES}
    seen = set()
    for place, owner, argument, hint in _public_arguments():
        names = frozenset(_names_taken(hint))
        if names and argument in NO_METHOD:
            seen.add(argument)
            assert names not in kind_of, f"{argument} of {place} takes the methods of a kind"
        elif names:
            assert names in kind_of, f"{argument} of {place} takes {sorted(names)}: of which kind?"
            found = listed.get((id(owner), argument))
            assert found == kind_of[names], (
                f"{place} takes a method in {argument}, and is not listed"
            )
    assert seen == set(NO_METHOD)


def test_every_calculation_that_takes_an_inflow_is_in_the_catalogue() -> None:
    """A figure of the curves takes one too, and computes nothing with it."""
    uses = {(id(_named(use.where)), use.argument) for use in KINDS["inflow_relationship"].uses}
    others = {
        place
        for place, owner, argument, hint in _public_arguments()
        if _takes_an_inflow(hint) and (id(owner), argument) not in uses
    }
    assert others == {"rodlift.plot.nodal"}


def test_an_inflow_relationship_is_a_class_that_a_case_names_by_its_type() -> None:
    """Every name is a ``type`` that the reader takes, and every ``type`` is of one name."""
    entry = KINDS["inflow_relationship"]
    assert set(entry.names) <= set(PUBLIC["rodlift.inflow"])
    types_ = [
        each["$ref"].rpartition("/")[2] for each in schema()["$defs"]["InflowPerformance"]["oneOf"]
    ]
    assert set(entry.names) <= set(types_)
    assert {each.partition(".")[0] for each in types_} == set(entry.names)
    (family,) = [each for each in _data._formats().families if each.name == "InflowPerformance"]
    assert entry.names == tuple(each.__name__ for each in family.classes)
    assert tuple(entry.sources) == tuple(entry.developed_for) == entry.names
    assert not any(each.endswith(".") for each in entry.developed_for.values())


@pytest.mark.parametrize("use", KINDS["inflow_relationship"].uses, ids=lambda use: use.where)
def test_an_inflow_relationship_is_given_where_the_catalogue_says(use: Use) -> None:
    """The argument takes an object of any of the classes, and has no default among them."""
    module, _, name = use.where.rpartition(".")
    assert name in PUBLIC[module]
    hints = [
        typing.get_type_hints(each)[use.argument]
        for each in (typing.get_overloads(_named(use.where)) or [_named(use.where)])
    ]
    assert all(inflow.InflowPerformance in (hint, *typing.get_args(hint)) for hint in hints)
    with pytest.raises(TypeError, match="has no default method in inflow"):
        default_of(use)
    assert use.in_a_case in (None, "inflow.type")


@pytest.mark.parametrize("name", KINDS["inflow_relationship"].names)
def test_an_inflow_relationship_has_the_sources_that_its_documentation_cites(name: str) -> None:
    """In the list of the module: from its class to the next one, or to the end of the list."""
    (said,) = re.findall(
        rf"^\* :class:`{name}`(.*?)(?=^\* |^\S|^$)", inflow.__doc__ or "", re.MULTILINE | re.DOTALL
    )
    assert KINDS["inflow_relationship"].sources[name] == _cited(said)
    assert set(KINDS["inflow_relationship"].sources[name]) <= set(_defined(inflow))


def test_the_first_place_of_each_kind_is_the_one_that_a_calculation_uses() -> None:
    """A fluid takes its correlations from ``Correlations``, which a case has."""
    for kind in ("solution_gor", "oil_fvf", "oil_compressibility", "dead_oil_viscosity",
                 "live_oil_viscosity", "undersaturated_oil_viscosity"):  # fmt: skip
        first = KINDS[kind].uses[0]
        assert first == Use("rodlift.pvt.Correlations", kind, f"fluid.correlations.{kind}")


def _class_of(hint: Any) -> type:
    """The one class of a type hint of a part of a case: ``BlackOil | None`` is ``BlackOil``."""
    classes = [inner for inner in typing.get_args(hint) if inner is not type(None)] or [hint]
    assert len(classes) == 1, hint
    found: type = classes[0]
    return found


@pytest.mark.parametrize(
    "use", [use for _, use in USES if use.in_a_case], ids=lambda use: use.in_a_case
)
def test_a_place_in_a_case_is_the_field_of_that_class(use: Use) -> None:
    assert use.in_a_case is not None
    *parts, last = use.in_a_case.split(".")
    owner: type = Case
    for part in parts:
        owner = _class_of(typing.get_type_hints(owner)[part])
    assert owner is _named(use.where)
    assert last == use.argument


@pytest.mark.parametrize("name", available_correlations())
def test_a_flow_correlation_has_the_sources_that_its_documentation_cites(name: str) -> None:
    function = get_correlation(name)
    cited = _cited(inspect.getdoc(function) or "")
    assert cited, name
    assert KINDS["pressure_gradient"].sources[name] == cited
    assert set(cited) <= set(_defined(importlib.import_module(function.__module__)))


@pytest.mark.parametrize("name", holdup.HOLDUP_METHODS)
def test_a_holdup_method_has_the_sources_that_its_documentation_cites(name: str) -> None:
    cited = _cited(inspect.getdoc(getattr(holdup, name)) or "")
    assert cited, name
    assert KINDS["liquid_holdup"].sources[name] == cited
    assert set(cited) <= set(_defined(holdup))


def _said_of(name: str, names: tuple[str, ...], text: str) -> str:
    """What a text says of one method: from its name to the next method, or to a blank line."""

    def quoted(method: str) -> str:
        return f'``"{method}"``'

    start = text.index(quoted(name))
    ends = [text.find(quoted(other), start + 1) for other in names if other != name]
    ends.append(text.find("\n\n", start))
    return text[start : min((end for end in ends if end > start), default=len(text))]


@pytest.mark.parametrize(
    ("kind", "name"), [(kind, name) for kind, name in METHODS if kind in DESCRIBED_IN]
)
def test_a_method_has_the_sources_that_follow_its_name_in_the_documentation(
    kind: str, name: str
) -> None:
    text, module = _text_of(DESCRIBED_IN[kind])
    assert KINDS[kind].sources[name] == _cited(_said_of(name, KINDS[kind].names, text))
    assert set(KINDS[kind].sources[name]) <= set(_defined(module))


def test_what_is_said_of_a_method_ends_at_the_next_one() -> None:
    text = 'One of ``"a"`` [A1]_ (as [B2]_ gives it), ``"a_b"`` or\n``"c"`` [C3]_.\n\nSee [D4]_.'
    assert _cited(_said_of("a", ("a", "a_b", "c"), text)) == ("A1", "B2")
    assert _cited(_said_of("a_b", ("a", "a_b", "c"), text)) == ()
    assert _cited(_said_of("c", ("a", "a_b", "c"), text)) == ("C3",)


@pytest.mark.parametrize(
    ("kind", "name"), [(kind, name) for kind, name in METHODS if kind in DEFINED_IN]
)
def test_a_method_described_in_prose_cites_references_of_its_module(kind: str, name: str) -> None:
    """Two kinds name their references before their methods: the keys are held to the module."""
    module = importlib.import_module(DEFINED_IN[kind])
    assert set(KINDS[kind].sources[name]) <= set(_defined(module))


def test_the_two_kinds_described_in_prose_have_these_sources() -> None:
    """Read in the docstrings on 17 December 2026; a change here is made on purpose."""
    assert dict(KINDS["temperature_profile"].sources) == {
        "linear": (),
        "shiu_beggs": ("ShiuBeggs1980", "Ramey1962"),
    }
    assert dict(KINDS["allowable_rod_stress"].sources) == {
        "api": ("API11BR", "Takacs2015"),
        "high_strength": ("Takacs2015",),
        "premium_connection": ("Takacs2015",),
    }


def _cited_by_a_method() -> set[str]:
    return {key for entry in KINDS.values() for keys in entry.sources.values() for key in keys}


def test_a_reference_has_one_text_in_every_docstring() -> None:
    """The book or the paper; the section or the page is in the sentence that cites it."""
    definitions = _every_definition()
    assert _written_twice(definitions) == {}
    assert {"Takacs2015", "SnyderGoldstein1965"} <= set(definitions)  # of a module, a function


def test_a_reference_has_one_key_in_every_docstring() -> None:
    """The same paper under two keys is two references for who reads a list of them."""
    keys: dict[str, set[str]] = {}
    for key, texts in _every_definition().items():
        for text in texts:
            keys.setdefault(text, set()).add(key)
    assert [found for found in keys.values() if len(found) > 1] == []


def test_a_reference_with_two_texts_is_found_wherever_it_is() -> None:
    source = '''\
    """One [A1]_.

    .. [A1] Author (2001). *Book*.
       Publisher.
    .. [B2] Other (2002). *Paper*.
    """


    class Table:
        """Another.

        .. [A1] Author (2001). *Book*. Publisher.
        """

        def _read(self):
            """A third.

            .. [A1] Author (2001). *Book*, §3. Publisher.
            """
    '''
    assert _written_twice(_every_definition([("a.py", textwrap.dedent(source))])) == {
        "A1": {
            "Author (2001). *Book*. Publisher.": ["a.py", "a.py, Table"],
            "Author (2001). *Book*, §3. Publisher.": ["a.py, _read"],
        }
    }


def test_every_citation_is_written_as_the_docstrings_write_it() -> None:
    definitions = _every_definition()
    assert set(CITATIONS) == set(with_what_they_cite(sorted(_cited_by_a_method())))
    assert {key: [text] for key, text in CITATIONS.items()} == {
        key: list(definitions[key]) for key in CITATIONS
    }


def test_a_reference_that_another_one_cites_is_listed_too() -> None:
    for key, text in CITATIONS.items():
        assert set(_cited(text)) <= set(CITATIONS), key
    assert with_what_they_cite([]) == ()
    assert with_what_they_cite(["Standing1947"]) == ("Standing1947",)
    assert with_what_they_cite(["Olujic1985"]) == ("Olujic1985", "Awad2007", "MorenoQuiben2005")
    # each key once, where it comes first, and the keys that were given before the others
    assert with_what_they_cite(iter(["Awad2007", "Olujic1985", "Awad2007"])) == (
        "Awad2007",
        "Olujic1985",
        "MorenoQuiben2005",
    )
    assert with_what_they_cite(["Glaso1980", "Kartoatmodjo1994"]) == (
        "Glaso1980",
        "Kartoatmodjo1994",
        "Paternina2017",
        "DiazReina2012",
        "Ramli",
    )
    # Read in the docstrings on 17 December 2026: what only another reference cites.
    cited_by_a_reference = {key for text in CITATIONS.values() for key in _cited(text)}
    assert cited_by_a_reference - _cited_by_a_method() == {
        "DiazReina2012",
        "Garcia2005",
        "Mathure2010",
        "Paternina2017",
        "Ramli",
    }


def test_what_a_cited_reference_cites_is_listed_too(monkeypatch: pytest.MonkeyPatch) -> None:
    chain = {"A": "as in [B]_", "B": "from [C]_, also in [A]_ and [C]_", "C": "the source", "D": ""}
    monkeypatch.setattr(_catalogue, "CITATIONS", chain)
    assert with_what_they_cite(["A"]) == ("A", "B", "C")
    assert with_what_they_cite(["D", "B"]) == ("D", "B", "C", "A")
    assert with_what_they_cite(["C"]) == ("C",)


def test_the_catalogue_cannot_be_changed() -> None:
    with pytest.raises(TypeError):
        KINDS["pump_card"] = KINDS["pump_card"]  # type: ignore[index]
    with pytest.raises(TypeError):
        CITATIONS["Ramey1962"] = ""  # type: ignore[index]
    with pytest.raises(TypeError):
        KINDS["pump_card"].sources["fourier"] = ()  # type: ignore[index]
    assert _catalogue.__all__ == [
        "CITATIONS",
        "KINDS",
        "Kind",
        "Use",
        "default_of",
        "with_what_they_cite",
    ]
