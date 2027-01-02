"""A well as data: a case that is read from a file, kept, compared and sent.

A *case* describes one well for every calculation of rodlift: its fluid, its pipe with
the temperatures at the two ends, its inflow, its rod pump and the numerical options. It
is plain data, as TOML and JSON hold them, with the names that the classes have.
:func:`load` reads a case from a file, :func:`loads` from a text, and
:meth:`Case.from_dict` from a dictionary. The parts of the :class:`Case` are the objects
that Python code builds: a :class:`~rodlift.pvt.BlackOil`, a :class:`Well`, an inflow
relationship, a :class:`~rodlift.rodpump.RodPumpSystem` and a
:class:`~rodlift.rodpump.SimulationOptions`. Each of them, and every other input object
of rodlift, has ``to_dict()`` and ``from_dict()`` of its own.

The rules of the format are those of ``from_dict``: the keys are the fields of the
classes; a number is in the SI unit of its field, or a value with its unit, as text
(``"2.441 in"``) or as a mapping (``{value = 2.441, unit = "in"}``); ``type`` says which
class, or which of its class methods, the keys describe; a key that is not a field is
refused. :func:`schema` gives the same rules as a JSON Schema.

Every input class has the two methods. ``Class.from_dict(data)`` takes a mapping and
returns the object. It raises :class:`~rodlift.exceptions.InvalidInputError`, whose
message starts with the place in the data, for data of another form and for values that
the class refuses. The message has 1000 characters at most, whatever the data: a value
is written into it in a few words. ``to_dict()`` returns the data of an object, ready
for ``json.dumps``, with every field in its SI unit. It raises ``TypeError`` for an
object that holds what has no description as data, such as an object of a class of your
own or a correlation given as a function, and ``ValueError`` for a number that is NaN or
infinite, or a whole number that 64 bits do not hold.

The format has a version, :data:`FORMAT_VERSION`, which every case states. A release of
rodlift reads the versions that it knows and refuses the others by their number. A
field, a unit, a class or a class method that a later release adds does not change the
version: a case that is valid stays valid.

Examples
--------
A case in TOML, where a number alone is in the SI unit of its field:

>>> from rodlift.case import loads
>>> case = loads(
...     '''
...     format_version = 1
...
...     [fluid]
...     api = 30.0
...     gas_sg = 0.7
...     gor = 60.0
...     water_cut = "40 %"
...
...     [well]
...     bottomhole_temperature = "70 degC"
...     surface_temperature = "25 degC"
...     pipe = { type = "Pipe.vertical_well", depth = 1500.0, diameter = "2.441 in" }
...     ''',
...     "toml",
... )
>>> case.fluid.water_cut, case.well.bottomhole_temperature
(0.4, 343.15)
>>> round(case.well.pipe.sections[0].diameter, 6)  # m
0.062001
"""

from __future__ import annotations

import json
import os
import sys
import tomllib
from collections.abc import Callable, Mapping, Set
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Literal, Self, overload

from rodlift._data import (
    Input,
    SchemaBuilder,
    bounded,
    documented,
    listed,
    nearest,
    read,
    refuse,
    require_class,
    short,
    shown,
    whole,
    write,
)
from rodlift._kinds import of_kind
from rodlift._validate import (
    check_pressure,
    check_temperature,
    number_field,
    require_finite,
    require_instance,
    require_number,
)
from rodlift.exceptions import InvalidInputError
from rodlift.inflow import (
    CompositeIPR,
    FetkovichIPR,
    InflowPerformance,
    LinearIPR,
    VogelIPR,
    WigginsIPR,
)
from rodlift.nodal import _check_inflow
from rodlift.pvt import BlackOil
from rodlift.rodpump.diagnose import _MIN_CARD_POINTS
from rodlift.rodpump.simulate import _MAX_POINTS_PER_CYCLE
from rodlift.rodpump.system import RodPumpSystem, SimulationOptions
from rodlift.traverse.geometry import Pipe

__all__ = ["FORMAT_VERSION", "Case", "SurfaceCard", "Well", "load", "loads", "schema"]

FORMAT_VERSION: Final = 1
"""The version of the format that this release of rodlift writes, and the one it reads."""

_VERSION: Final = "format_version"
_SCHEMA: Final = "$schema"
_DIALECT: Final = "https://json-schema.org/draft/2020-12/schema"
_INFLOWS: Final = (LinearIPR, VogelIPR, FetkovichIPR, WigginsIPR, CompositeIPR)


@dataclass(frozen=True, slots=True, kw_only=True)
class Well(Input):
    """A well for the calculations of flow: its pipe, its temperatures and its wellhead pressure.

    What :func:`~rodlift.nodal.tubing_outflow` and
    :func:`~rodlift.traverse.pressure_traverse` take of a well beside its fluid, under
    the names that they have there.

    Attributes
    ----------
    pipe
        The flow path from the bottom of the well (the perforations, or the pump) to the
        wellhead: the sections of a :class:`~rodlift.traverse.Pipe` from its inlet to
        its outlet, each with its inclination in the direction of flow (+π/2 rad for a
        vertical well).
    bottomhole_temperature
        Temperature at the bottom of the well, K.
    surface_temperature
        Temperature at the wellhead, K.
    wellhead_pressure
        Flowing pressure at the wellhead, Pa (absolute). It may be left out of a well
        that is described for a calculation that does not need it.

    Raises
    ------
    InvalidInputError
        If ``pipe`` is not a :class:`~rodlift.traverse.Pipe`, or a temperature or the
        pressure is not a positive number.

    Warns
    -----
    UnitsWarning
        If a temperature looks like °C or °F (below 200 K or above 700 K), or the
        pressure like psi or bar (below 5 kPa or above 1 GPa).

    Examples
    --------
    >>> from rodlift import units
    >>> from rodlift.case import Well
    >>> from rodlift.traverse import Pipe
    >>> well = Well(
    ...     pipe=Pipe.vertical_well(depth=1500.0, diameter=2.441 * units.INCH),
    ...     bottomhole_temperature=units.degc_to_k(70.0),
    ...     surface_temperature=units.degc_to_k(25.0),
    ...     wellhead_pressure=0.5e6,
    ... )
    >>> well.to_dict()["pipe"]["sections"][0]["length"]
    1500.0

    The same well from data, with the units that the data name:

    >>> Well.from_dict(
    ...     {
    ...         "pipe": {"type": "Pipe.vertical_well", "depth": 1500.0, "diameter": "2.441 in"},
    ...         "bottomhole_temperature": "70 degC",
    ...         "surface_temperature": "25 degC",
    ...         "wellhead_pressure": {"value": 0.5, "unit": "MPa"},
    ...     }
    ... ) == well
    True
    """

    pipe: Pipe
    bottomhole_temperature: float = field(metadata=of_kind("temperature"))
    surface_temperature: float = field(metadata=of_kind("temperature"))
    wellhead_pressure: float | None = field(default=None, metadata=of_kind("pressure"))

    def __post_init__(self) -> None:
        require_instance("pipe", self.pipe, Pipe)
        number_field(self, "bottomhole_temperature", positive=True)
        number_field(self, "surface_temperature", positive=True)
        if self.wellhead_pressure is not None:
            number_field(self, "wellhead_pressure", positive=True)
        # Every refusal is above and every report below.
        check_temperature("bottomhole_temperature", self.bottomhole_temperature)
        check_temperature("surface_temperature", self.surface_temperature)
        if self.wellhead_pressure is not None:
            check_pressure("wellhead_pressure", self.wellhead_pressure)


_CARD_POINTS: Final = (_MIN_CARD_POINTS, _MAX_POINTS_PER_CYCLE)


@dataclass(frozen=True, slots=True, kw_only=True)
class SurfaceCard(Input):
    """A measured surface card: the position and the load of the polished rod over one cycle.

    What :func:`~rodlift.rodpump.diagnose` takes of a dynamometer measurement:
    ``diagnose(rods, card.position, card.load, strokes_per_minute=card.strokes_per_minute,
    ...)``. The two columns are kept as tuples of floats, whatever sequence of numbers
    they are given as.

    Attributes
    ----------
    position
        Polished-rod position at each point of the card, m, upward. The points are
        equally spaced in time over one cycle, the last one a step before the first.
    load
        Polished-rod load at each point, N.
    strokes_per_minute
        Pumping speed at which the card was measured, strokes per minute.

    Raises
    ------
    InvalidInputError
        If the two columns are not numbers, all finite, as many of one as of the other;
        if they have fewer than 8 points, which a diagnosis needs, or more than 25,000,
        the most that a card of :func:`~rodlift.rodpump.simulate` has; or if
        ``strokes_per_minute`` is not a positive number.

    Examples
    --------
    >>> import math
    >>> from rodlift.case import SurfaceCard
    >>> angle = [2.0 * math.pi * k / 16 for k in range(16)]
    >>> card = SurfaceCard(
    ...     position=[1.2 * (1.0 - math.cos(a)) for a in angle],
    ...     load=[30e3 + 12e3 * math.sin(a) for a in angle],
    ...     strokes_per_minute=8.0,
    ... )
    >>> len(card.position), round(max(card.position), 6)
    (16, 2.4)
    >>> SurfaceCard.from_dict(card.to_dict()) == card
    True
    """

    position: tuple[float, ...] = field(metadata=of_kind("length", count=_CARD_POINTS))
    load: tuple[float, ...] = field(metadata=of_kind("force", count=_CARD_POINTS))
    strokes_per_minute: float = field(metadata=of_kind("pumping_speed"))

    def __post_init__(self) -> None:
        for name in ("position", "load"):
            column = getattr(self, name)
            # A text, a mapping and a set can be iterated too, and none is a column.
            if isinstance(column, (str, bytes, Mapping, Set)) or not hasattr(column, "__iter__"):
                msg = f"{name} must be a sequence of numbers, got {short(column)}"
                raise InvalidInputError(msg)
            numbers = tuple(require_number(name, value, finite=False) for value in column)
            object.__setattr__(self, name, numbers)
        fewest, most = _CARD_POINTS
        points = len(self.position)
        if len(self.load) != points:
            msg = (
                "position and load must have one value for each point of the card, got "
                f"{points} positions and {len(self.load)} loads"
            )
            raise InvalidInputError(msg)
        if not fewest <= points <= most:
            msg = f"a surface card has between {fewest} and {most} points, got {points}"
            raise InvalidInputError(msg)
        require_finite("position", self.position)
        require_finite("load", self.load)
        number_field(self, "strokes_per_minute", positive=True)


# The parts of a case, in the order in which they are read: the rod pump after the fluid.
_PARTS: Final[Mapping[str, tuple[type, ...]]] = {
    "fluid": (BlackOil,),
    "well": (Well,),
    "inflow": _INFLOWS,
    "rod_pump": (RodPumpSystem,),
    "options": (SimulationOptions,),
}


def _check_version(data: Mapping[str, Any]) -> None:
    """Refuse data of another version of the format than :data:`FORMAT_VERSION`."""
    if _VERSION not in data:
        raise refuse(
            _VERSION,
            "is missing: a case states the version of its format, which is "
            f"{FORMAT_VERSION} for this release of rodlift",
        )
    version = whole(data[_VERSION])
    if version is None or version < 1:
        raise refuse(_VERSION, f"must be the integer {FORMAT_VERSION}, got {shown(data[_VERSION])}")
    if version != FORMAT_VERSION:
        raise refuse(
            _VERSION,
            f"is {short(version)}, and this release of rodlift reads the version {FORMAT_VERSION}: "
            "a later release wrote these data, and reads them",
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Case(Input):
    """One well for every calculation: the parts that describe it, each one optional.

    A calculation takes from the case the parts that it needs, with :meth:`need`, which
    says which one is missing.

    Attributes
    ----------
    fluid
        The produced fluid.
    well
        The pipe of the well, the temperatures at its two ends and the wellhead pressure.
    inflow
        The inflow performance relationship of the reservoir: a
        :class:`~rodlift.inflow.LinearIPR`, :class:`~rodlift.inflow.VogelIPR`,
        :class:`~rodlift.inflow.FetkovichIPR`, :class:`~rodlift.inflow.WigginsIPR` or
        :class:`~rodlift.inflow.CompositeIPR`.
    rod_pump
        The rod string, the tubing, the pump and the pumping unit or the motion of the
        polished rod. It pumps the fluid of the case: with no ``fluid`` given, the fluid
        of the case is that of the rod pump.
    options
        The numerical choices of the rod-pump simulation.

    Raises
    ------
    InvalidInputError
        If ``fluid``, ``well``, ``rod_pump`` or ``options`` is not an object of its
        class, if ``inflow`` lacks a member of an inflow relationship, or if the fluid
        of ``rod_pump`` is not the ``fluid`` of the case.

    Examples
    --------
    >>> from rodlift.case import Case
    >>> case = Case.from_dict(
    ...     {
    ...         "format_version": 1,
    ...         "fluid": {"api": 30.0, "gas_sg": 0.7, "gor": "337 scf/STB", "water_cut": "40 %"},
    ...         "inflow": {
    ...             "type": "VogelIPR.from_test",
    ...             "reservoir_pressure": "9 MPa",
    ...             "rate": "20 m3/d",
    ...             "pressure": "5 MPa",
    ...         },
    ...     }
    ... )
    >>> round(case.fluid.gor, 2), case.fluid.water_cut  # m³/m³, fraction
    (60.02, 0.4)
    >>> round(case.need("inflow").max_rate * 86400.0, 1)  # m³/d
    31.2
    >>> case.need("well", by="a pressure traverse")
    Traceback (most recent call last):
        ...
    rodlift.exceptions.InvalidInputError: the case has no well, which a pressure traverse needs
    """

    fluid: BlackOil | None = None
    well: Well | None = None
    inflow: InflowPerformance | None = None
    rod_pump: RodPumpSystem | None = None
    options: SimulationOptions | None = None

    def __post_init__(self) -> None:
        for name, classes in _PARTS.items():
            part = getattr(self, name)
            if part is None:
                continue
            if name == "inflow":  # which may be of a class of yours
                _check_inflow(part)
            else:
                require_instance(name, part, classes[0])
        if self.rod_pump is not None:
            if self.fluid is None:
                object.__setattr__(self, "fluid", self.rod_pump.fluid)
            elif self.rod_pump.fluid != self.fluid:
                msg = (
                    "the fluid of rod_pump is not the fluid of the case: build the "
                    "RodPumpSystem with the fluid of the case, or leave fluid out"
                )
                raise InvalidInputError(msg)

    @overload
    def need(self, part: Literal["fluid"], *, by: str | None = None) -> BlackOil: ...
    @overload
    def need(self, part: Literal["well"], *, by: str | None = None) -> Well: ...
    @overload
    def need(self, part: Literal["inflow"], *, by: str | None = None) -> InflowPerformance: ...
    @overload
    def need(self, part: Literal["rod_pump"], *, by: str | None = None) -> RodPumpSystem: ...
    @overload
    def need(self, part: Literal["options"], *, by: str | None = None) -> SimulationOptions: ...
    def need(self, part: str, *, by: str | None = None) -> Any:
        """The part ``part`` of the case, which a calculation cannot do without.

        Parameters
        ----------
        part
            The name of the part: ``"fluid"``, ``"well"``, ``"inflow"``, ``"rod_pump"``
            or ``"options"``.
        by
            What needs it, for the message: ``"a pressure traverse"``.

        Returns
        -------
        BlackOil, Well, InflowPerformance, RodPumpSystem or SimulationOptions
            The part.

        Raises
        ------
        InvalidInputError
            If the case does not have the part, or ``part`` is not the name of one.
        """
        if not isinstance(part, str) or part not in _PARTS:
            msg = f"part must be one of {listed(list(_PARTS))}, got {short(part)}"
            raise InvalidInputError(msg)
        found = getattr(self, part)
        if found is None:
            name = part.replace("_", " ")
            msg = f"the case has no {name}" + (f", which {by} needs" if by else "")
            raise InvalidInputError(msg)
        return found

    def to_dict(self) -> dict[str, Any]:
        """The case as plain data, ready for ``json.dumps``. SI units, as the fields.

        Returns
        -------
        dict
            ``"format_version"``, and one entry for each part that the case has, as
            the ``to_dict()`` of the part gives it. The rod pump is written without its
            fluid, which is the fluid of the case.

        Raises
        ------
        TypeError
            If a part holds something that has no description as data: an inflow
            relationship or a polished-rod motion of a class of your own, or a
            correlation given as a function and not by its name.
        ValueError
            If a number of a part is NaN or infinite, which JSON does not have, or a
            whole number that 64 bits do not hold.
        """
        data: dict[str, Any] = {_VERSION: FORMAT_VERSION}
        for name, classes in _PARTS.items():
            part = getattr(self, name)
            if part is None:
                continue
            require_class(part, classes, f"Case.{name}")
            data[name] = write(part)
            if name == "rod_pump":
                del data[name]["fluid"]
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """The case that plain data describe, each part built and checked by its class.

        Parameters
        ----------
        data
            A mapping with ``"format_version"`` and the parts of the case, each one a
            mapping of the fields of its class, as the ``from_dict`` of the class takes
            them. ``"inflow"`` says its class under ``"type"``. ``"rod_pump"`` has the
            fields of a :class:`~rodlift.rodpump.RodPumpSystem` but its fluid, which is
            the ``"fluid"`` of the case, and its ``"motion"`` says its class under
            ``"type"``. ``"$schema"`` may name the schema of the data, for an editor;
            it is not read.

        Returns
        -------
        Case
            The case, equal to the one that ``to_dict`` wrote if the data are its.

        Raises
        ------
        InvalidInputError
            If ``"format_version"`` is missing or is not :data:`FORMAT_VERSION`; if the
            data have a key that is not a part, or a rod pump and no fluid; or if a
            part is refused, as its ``from_dict`` refuses it. The message starts with
            the place: ``rod_pump.rods.sections[1].diameter: ...``.
        """
        if not isinstance(data, Mapping) or not all(isinstance(key, str) for key in data):
            raise refuse(
                "",
                f"a case must be a mapping with {_VERSION} and the parts of the case "
                f"({listed(list(_PARTS))}), got {shown(data)}",
            )
        _check_version(data)
        if not isinstance(data.get(_SCHEMA, ""), str):
            raise refuse(_SCHEMA, f"must be text, got {shown(data[_SCHEMA])}")
        parts = list(_PARTS)
        for key in data:
            if key not in _PARTS and key not in (_VERSION, _SCHEMA):
                raise refuse(
                    "",
                    f"a case has no part {short(key)}: {nearest(key, parts)}it has {listed(parts)}",
                )
        return cls(**_read_parts(data))


def _read_parts(data: Mapping[str, Any], *, units_required: bool = False) -> dict[str, Any]:
    """The parts of a case that ``data`` have, each one built by its class, by name.

    With ``units_required``, every quantity comes with its unit, as the arguments of a
    tool of a server for AI assistants have it (``rodlift._data.read``).
    """
    built: dict[str, Any] = {}
    for name, classes in _PARTS.items():
        if name not in data:
            continue
        if name != "rod_pump":
            built[name] = read(classes, data[name], name, units_required=units_required)
        elif "fluid" not in built:
            raise refuse(name, "a rod pump pumps the fluid of the case, which has no fluid")
        else:
            built[name] = read(
                classes,
                data[name],
                name,
                given={"fluid": built["fluid"]},
                units_required=units_required,
            )
    return built


def loads(text: str, syntax: Literal["toml", "json"]) -> Case:
    """The case that a text of TOML or of JSON describes.

    Parameters
    ----------
    text
        The text of a case, as :meth:`Case.from_dict` takes the data. A byte-order mark
        at its start, which some programs write, is not part of it.
    syntax
        ``"toml"`` or ``"json"``.

    Returns
    -------
    Case
        The case.

    Raises
    ------
    InvalidInputError
        If the text is not valid TOML or JSON, with the line of what is wrong; if a key
        is written twice, or a number of the JSON is ``NaN`` or ``Infinity``, which JSON
        does not have; if a whole number has more digits than Python converts (4300,
        unless it is told otherwise); or if the data are refused, as
        :meth:`Case.from_dict` refuses them.

    Examples
    --------
    >>> from rodlift.case import loads
    >>> case = loads('''
    ... format_version = 1
    ...
    ... [fluid]
    ... api = 30.0
    ... gas_sg = 0.7
    ... gor = 60.0
    ... ''', "toml")
    >>> case.fluid.api
    30.0
    """
    return Case.from_dict(_parsed(text, syntax))


def _parsed(text: object, syntax: object) -> Any:
    """The data that a text of TOML or of JSON holds."""
    if not isinstance(text, str):
        msg = f"text must be the text of a case, got {type(text).__name__}"
        raise InvalidInputError(msg)
    if not isinstance(syntax, str) or syntax not in _READERS:
        msg = f"syntax must be 'toml' or 'json', got {short(syntax)}"
        raise InvalidInputError(msg)
    # Some programs write a byte-order mark at the start of a file of UTF-8, and neither
    # parser of Python takes it.
    return _READERS[syntax](text.removeprefix("\ufeff"))


def _from_toml(text: str) -> Any:
    try:
        return tomllib.loads(text)
    except RecursionError:
        msg = "not valid TOML for a case: its arrays and tables are too deep, one inside the other"
        raise InvalidInputError(msg) from None
    except ValueError as error:  # which has the name that is declared twice whole, for one
        raise InvalidInputError(bounded(f"not valid TOML: {_why(error)}")) from None


def _from_json(text: str) -> Any:
    try:
        return json.loads(text, object_pairs_hook=_no_key_twice, parse_constant=_no_constant)
    except RecursionError:
        msg = "not valid JSON for a case: its lists and objects are too deep, one inside the other"
        raise InvalidInputError(msg) from None
    except InvalidInputError:  # of the two hooks below, which is a ValueError too
        raise
    except ValueError as error:
        raise InvalidInputError(bounded(f"not valid JSON: {_why(error)}")) from None


def _why(error: ValueError) -> str:
    """What a parser has against a text, in words for who wrote the text.

    Python converts no whole number of more than so many digits, and its message ends with
    the call that raises the limit, which is advice for who wrote the program.
    """
    if "set_int_max_str_digits" in str(error):
        return f"a whole number has more than {sys.get_int_max_str_digits():,} digits"
    return str(error)


def _no_key_twice(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """An object of JSON as a dictionary, refused if it has a key twice."""
    data: dict[str, Any] = {}
    for key, value in pairs:
        if key in data:
            msg = f"not valid JSON for a case: the key {short(key)} is written twice"
            raise InvalidInputError(msg)
        data[key] = value
    return data


def _no_constant(name: str) -> float:
    msg = f"not valid JSON: {name} is not a number of JSON"
    raise InvalidInputError(msg)


_READERS: Final[Mapping[str, Callable[[str], Any]]] = {"toml": _from_toml, "json": _from_json}


def load(path: str | os.PathLike[str]) -> Case:
    """Read a case from a file of TOML (``.toml``) or of JSON (``.json``).

    Parameters
    ----------
    path
        The file. Its text is UTF-8, with or without a byte-order mark at its start.

    Returns
    -------
    Case
        The case.

    Raises
    ------
    InvalidInputError
        If ``path`` is not a path; if the name of the file ends in neither ``.toml`` nor
        ``.json``, if its text is not UTF-8, or if :func:`loads` refuses it, with the
        name of the file at the start of the message.
    OSError
        If the file cannot be read.

    Examples
    --------
    >>> import json
    >>> import tempfile
    >>> from pathlib import Path
    >>> from rodlift.case import load
    >>> data = {"format_version": 1, "fluid": {"api": 30.0, "gas_sg": 0.7, "gor": "337 scf/STB"}}
    >>> with tempfile.TemporaryDirectory() as folder:
    ...     file = Path(folder, "well.json")
    ...     _ = file.write_text(json.dumps(data), encoding="utf-8")
    ...     case = load(file)
    >>> round(case.fluid.gor, 2)  # m³/m³
    60.02
    """
    try:
        file = Path(path)
    except TypeError:
        msg = f"path must be the path of a file, got {short(path)}"
        raise InvalidInputError(msg) from None
    syntax = file.suffix.lower().removeprefix(".")
    if syntax not in ("toml", "json"):
        msg = f"{file.name}: a case is read from a .toml or a .json file"
        raise InvalidInputError(msg)
    try:
        text = file.read_text(encoding="utf-8")
        return loads(text, "toml" if syntax == "toml" else "json")
    except UnicodeDecodeError:
        msg = f"{file.name}: the text of a case is UTF-8, and this file is not"
        raise InvalidInputError(msg) from None
    except InvalidInputError as error:
        msg = f"{file.name}: {error}"
        raise InvalidInputError(msg) from None


def _part_schema(builder: SchemaBuilder, name: str) -> dict[str, Any]:
    """The schema of the part ``name`` of a case, with what the case says of the part.

    The definitions that the part needs are those of ``builder`` afterwards.
    """
    _, parts = documented(Case.__doc__)
    part = (
        builder.own_form(RodPumpSystem, given=("fluid",))
        if name == "rod_pump"
        else builder.one_of(_PARTS[name])
    )
    described = {"description": parts[name]} if name in parts else {}
    return {**described, **{k: v for k, v in part.items() if k != "description"}}


def schema() -> dict[str, Any]:
    """The JSON Schema of a case: what :meth:`Case.from_dict` takes, for other programs.

    For an editor, which then completes the names and marks a key that no class has,
    for a check of a file before it is used, and for a program that fills a case in.
    The schema says the form of the data: the keys, the types, the units of each kind
    of quantity, the names of the methods. The ranges of the values stay with the
    classes, which check them when the case is read.

    Returns
    -------
    dict
        A schema of the draft 2020-12, as plain data: ``json.dumps`` writes it. Each
        class has a definition under ``"$defs"``, by its name, and each kind of quantity
        one too. The descriptions are the first sentences of the documentation of the
        classes and of their fields; they are left out when Python runs with ``-OO``,
        which removes that documentation.

    Examples
    --------
    >>> from rodlift.case import schema
    >>> data = schema()
    >>> sorted(data["properties"])
    ['$schema', 'fluid', 'format_version', 'inflow', 'options', 'rod_pump', 'well']
    >>> data["$defs"]["RodSection"]["required"]
    ['length', 'diameter']
    >>> data["$defs"]["length_unit"]["enum"]
    ['m', 'mm', 'cm', 'ft', 'in']
    """
    builder = SchemaBuilder()
    builder.define_all()
    summary, _ = documented(Case.__doc__)
    properties: dict[str, Any] = {
        _SCHEMA: {"description": "The address of this schema, for an editor.", "type": "string"},
        _VERSION: {
            "description": "The version of the format of these data.",
            "const": FORMAT_VERSION,
        },
    }
    for name in _PARTS:
        properties[name] = _part_schema(builder, name)
    return {
        "$schema": _DIALECT,
        "title": "A well as data for rodlift",
        **({"description": summary} if summary else {}),
        "type": "object",
        "properties": properties,
        "required": [_VERSION],
        "additionalProperties": False,
        "$defs": builder.definitions,
    }
