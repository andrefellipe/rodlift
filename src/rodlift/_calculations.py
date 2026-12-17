"""One function for each calculation that a program asks of rodlift (internal).

The command-line program (``rodlift._cli``) calls the functions of this module, and the
tools of a server for AI assistants are to call them too, so that a command and a tool
of the same name cannot give two answers. Each function takes its arguments in SI units,
as the library does, and returns an :class:`Answer`. :meth:`Answer.written` gives the
answer as plain data, ready for ``json.dumps``, with every quantity in a unit of the
caller's choice (:class:`Units`).

What an answer has, whatever the calculation:

- ``status``: one of the statuses of the results of rodlift (``rodlift._status``).
  ``"ok"`` for a calculation that succeeded; another one for a calculation that ran and
  has something else to say, with a ``message``. An input that the library refuses is
  no answer: the :class:`~rodlift.exceptions.InvalidInputError` leaves the function.
- ``inputs``: what was asked, beside the case.
- ``methods``: the method used for each choice that the calculation made, by the kinds
  of ``rodlift._catalogue``.
- ``result``: the numbers. A quantity is a :class:`Quantity`, a number in the SI unit of
  its kind, until it is written.
- ``warnings``: what the library reported about the result, each text once, in order.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Final, Literal, NamedTuple, cast

import numpy as np

from rodlift import __version__, units
from rodlift._catalogue import CITATIONS, KINDS, default_of, with_what_they_cite
from rodlift._data import listed, nearest, short
from rodlift._kinds import kind_of
from rodlift._report import collect, distinct
from rodlift._results import Result
from rodlift._status import MEANINGS
from rodlift._validate import require_number
from rodlift.case import FORMAT_VERSION, Case, schema
from rodlift.exceptions import CorrelationDomainError, Diagnostic, InvalidInputError
from rodlift.flow import correlation_limits
from rodlift.pvt import BlackOil

__all__ = [
    "FIELD_UNITS",
    "Answer",
    "Quantity",
    "Units",
    "case_check",
    "case_schema",
    "convert",
    "fluid_properties",
    "methods",
]

FIELD_UNITS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "pressure": "psi",
        "pressure_difference": "psi",
        "temperature": "degF",
        "temperature_difference": "degF",
        "length": "ft",
        "area": "in2",
        "liquid_rate": "bbl/d",
        "gas_rate": "Mscf/d",
        "gas_oil_ratio": "scf/STB",
        "viscosity": "cP",
        "kinematic_viscosity": "cSt",
        "density": "lbm/ft3",
        "force": "lbf",
        "torque": "in.lbf",
        "stress": "psi",
        "pumping_speed": "1/min",
        "time": "s",
        "damping_coefficient": "1/s",
        "power": "hp",
        "angle": "deg",
        "fraction": "1",
        "compressibility": "1/psi",
        "surface_tension": "dyn/cm",
        "velocity": "ft/s",
        "pressure_gradient": "psi/ft",
        "productivity_index": "bbl/d/psi",
    }
)
"""The unit of each kind of quantity in oilfield units: a name of ``units.UNITS_BY_KIND``."""

_SYSTEMS: Final = ("si", "field")
_NO_UNIT: Final = "1"
"""The unit of a fraction in SI: a quantity in it is written as a number alone."""


class Quantity(NamedTuple):
    """A number of an answer, or a list of them, in the SI unit of its kind."""

    value: Any
    kind: str


@dataclass(frozen=True, slots=True)
class Units:
    """The unit in which each kind of quantity of an answer is written.

    ``system`` is ``"si"``, the units that the library works in, or ``"field"``, the
    oilfield units of :data:`FIELD_UNITS`. ``by_kind`` names another unit for some
    kinds, whatever the system.
    """

    system: Literal["si", "field"] = "si"
    by_kind: Mapping[str, str] = field(default_factory=dict)

    @classmethod
    def parse(cls, text: str) -> Units:
        """The units that a text names: ``"field"``, ``"si,pressure=MPa,liquid_rate=m3/d"``.

        Parameters
        ----------
        text
            Items between commas: at most one system, ``si`` or ``field``, and any
            number of ``kind=unit``, with a kind and a unit of
            ``rodlift.units.UNITS_BY_KIND``. Without a system it is ``si``.

        Raises
        ------
        InvalidInputError
            If an item is neither a system nor ``kind=unit``, if two systems are named
            or a kind twice, if a kind is not one of the list, or if a unit is not a
            unit of its kind.
        """
        items = text.split(",") if isinstance(text, str) else []
        if not items:  # not a text: a text has one item at least, were it an empty one
            msg = f"units must be text, as in 'field,pressure=bar', got {short(text)}"
            raise InvalidInputError(msg)
        system: str | None = None
        by_kind: dict[str, str] = {}
        for item in (part.strip() for part in items):
            kind, equals, unit = (part.strip() for part in item.partition("="))
            if not equals:
                if item not in _SYSTEMS:
                    msg = (
                        f"units must be si or field, or kind=unit for one kind of quantity, "
                        f"with commas between them, got {short(item)}"
                    )
                    raise InvalidInputError(msg)
                if system is not None:
                    msg = f"units name one system, got {system} and {item}"
                    raise InvalidInputError(msg)
                system = item
                continue
            if kind not in units.UNITS_BY_KIND:
                kinds = list(units.UNITS_BY_KIND)
                msg = (
                    f"{short(kind)} is not a kind of quantity: {nearest(kind, kinds)}the "
                    f"kinds are {', '.join(kinds)}"
                )
                raise InvalidInputError(msg)
            if kind in by_kind:
                msg = f"units name {kind} twice"
                raise InvalidInputError(msg)
            units.from_si(1.0, unit, kind=kind)  # which refuses a unit of another kind
            by_kind[kind] = unit
        return cls(cast("Literal['si', 'field']", system or "si"), MappingProxyType(by_kind))

    def of(self, kind: str) -> str:
        """The name of the unit in which a quantity of ``kind`` is written."""
        named = self.by_kind.get(kind)
        if named is not None:
            return named
        return FIELD_UNITS[kind] if self.system == "field" else units.UNITS_BY_KIND[kind][0]


def _number(value: object) -> Any:
    """A number as JSON has it: one that is NaN or infinite has no value, and is ``None``."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return value
    return value if math.isfinite(value) else None


def _in_unit(value: Any, kind: str, unit: str) -> Any:
    """A number in SI, or a list of them, in ``unit``; one without a value stays ``None``.

    A number that a float holds in SI and not in ``unit``, as 1e308 K in °F, has no value
    there either.
    """
    if isinstance(value, list | tuple):
        return [_in_unit(item, kind, unit) for item in value]
    if value is None or not math.isfinite(value):
        return None
    with np.errstate(over="ignore", invalid="ignore"):  # which _number then leaves out
        return _number(float(units.from_si(float(value), unit, kind=kind)))


def _written(value: Any, shown: Units) -> Any:
    """Plain data for ``json.dumps``: every :class:`Quantity` in its unit, with the unit."""
    if isinstance(value, Quantity):
        unit = shown.of(value.kind)
        number = _in_unit(value.value, value.kind, unit)
        return number if unit == _NO_UNIT else {"value": number, "unit": unit}
    if isinstance(value, Mapping):
        return {str(key): _written(item, shown) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_written(item, shown) for item in value]
    return _number(value)


@dataclass(frozen=True, slots=True)
class Answer:
    """What a calculation gives to the command or to the tool that asked for it."""

    command: str
    result: Any = None
    status: str = "ok"
    message: str | None = None
    inputs: Mapping[str, Any] = field(default_factory=dict)
    methods: Mapping[str, str] = field(default_factory=dict)
    warnings: tuple[Diagnostic, ...] = ()

    def written(self, shown: Units | None = None) -> dict[str, Any]:
        """The answer as plain data, ready for ``json.dumps(..., allow_nan=False)``.

        Parameters
        ----------
        shown
            The unit of each kind of quantity. SI by default.

        Returns
        -------
        dict
            ``rodlift`` (the version), ``format_version`` (that of the case format),
            ``command``, ``status``, ``message`` (only with a status that is not
            ``"ok"``), ``inputs``, ``methods``, ``result`` and ``warnings``, in this
            order. A quantity is ``{"value": number, "unit": name}``, or the number
            alone where it has no unit; a number without a value is ``None``. A warning
            is ``{"category": name, "message": text}``.
        """
        shown = Units() if shown is None else shown
        written: dict[str, Any] = {
            "rodlift": __version__,
            "format_version": FORMAT_VERSION,
            "command": self.command,
            "status": self.status,
        }
        if self.status != "ok":
            written["message"] = self.message if self.message else MEANINGS[self.status]
        written["inputs"] = _written(self.inputs, shown)
        written["methods"] = dict(self.methods)
        written["result"] = _written(self.result, shown)
        written["warnings"] = [
            {"category": said.category.__name__, "message": said.message} for said in self.warnings
        ]
        return written


def _a_case(case: object) -> Case:
    """``case``, which is a case, or the refusal of what is not one."""
    if not isinstance(case, Case):
        msg = f"case must be a Case, got {short(case)}"
        raise InvalidInputError(msg)
    return case


def _quantities(result: Result) -> dict[str, Any]:
    """The fields of a result of numbers: each one a quantity of its kind, or a number alone."""
    values: dict[str, Any] = {}
    for each in dataclasses.fields(result):  # type: ignore[arg-type]
        kind = kind_of(each)
        value = getattr(result, each.name)
        values[each.name] = Quantity(value, kind) if isinstance(kind, str) else value
    return values


def _fluid_methods(fluid: BlackOil) -> dict[str, str]:
    """The method of each property of the oil: a correlation, or the table of the fluid."""
    used = {
        each.name: str(getattr(fluid.correlations, each.name))
        for each in dataclasses.fields(fluid.correlations)
    }
    if fluid.pvt_table is not None:  # which is used instead of the Rs and Bo correlations
        used["solution_gor"] = used["oil_fvf"] = "pvt_table"
    return used


def fluid_properties(case: Case, *, pressure: float, temperature: float) -> Answer:
    """The properties of the fluid of a case at one pressure and temperature.

    Parameters
    ----------
    case
        A case with the part ``fluid``.
    pressure
        Absolute pressure, Pa.
    temperature
        Temperature, K.

    Returns
    -------
    Answer
        The fields of :class:`~rodlift.pvt.FluidProperties` as the result. With the
        status ``"out_of_correlation_domain"`` and no result where a correlation of the
        fluid has no finite value at the state.

    Raises
    ------
    InvalidInputError
        If ``case`` is not a case or has no fluid, if the pressure or the temperature is
        not one finite number, or if :meth:`~rodlift.pvt.BlackOil.properties` refuses the
        state.
    """
    fluid = _a_case(case).need("fluid", by="the properties of a fluid")
    pressure = require_number("pressure", pressure)
    temperature = require_number("temperature", temperature)
    asked = {
        "pressure": Quantity(pressure, "pressure"),
        "temperature": Quantity(temperature, "temperature"),
    }
    used = _fluid_methods(fluid)
    properties = None
    message = None
    with collect() as said:
        try:
            properties = fluid.properties(pressure, temperature)
        except CorrelationDomainError as error:
            message = str(error)
    if properties is None:
        return Answer(
            "fluid",
            status="out_of_correlation_domain",
            message=message,
            inputs=asked,
            methods=used,
            warnings=distinct(said),
        )
    return Answer(
        "fluid", _quantities(properties), inputs=asked, methods=used, warnings=distinct(said)
    )


def _one_of(what: str, name: str, names: Mapping[str, object] | tuple[str, ...]) -> str:
    """``name``, which is one of ``names``, or the refusal that lists them."""
    known = list(names)
    if not isinstance(name, str) or name not in known:
        meant = nearest(name, known) if isinstance(name, str) else ""
        msg = f"{short(name)} is not {what}: {meant}there are {', '.join(known)}"
        raise InvalidInputError(msg)
    return name


def _method(kind: str, name: str) -> dict[str, Any]:
    """One method of a kind: its sources, and for a flow correlation what it was made for."""
    described: dict[str, Any] = {}
    if kind == "pressure_gradient":
        limits = correlation_limits(name)
        described["developed_for"] = limits.developed_for
        described["inclination"] = Quantity(list(limits.inclination), "angle")
    described["sources"] = list(KINDS[kind].sources[name])
    return described


def methods(kind: str | None = None, method: str | None = None) -> Answer:
    """The methods that are chosen by a name: the kinds, those of one kind, or one method.

    Parameters
    ----------
    kind
        A kind of ``rodlift._catalogue.KINDS``. Without it, the result is the kinds:
        for each one what it computes, its methods by name, and where it is chosen,
        with the default of each place.
    method
        A method of ``kind``. Without it, the result is every method of the kind, each
        with the keys of its sources, and the references by key: those of the sources
        and, after them, those that the text of a reference cites. The methods of the
        pressure gradient also say what they were developed for and the pipe
        inclinations (from the horizontal, in the direction of flow) in which they are
        used without a warning (:func:`rodlift.flow.correlation_limits`).

    Raises
    ------
    InvalidInputError
        If ``kind`` is not a kind, or ``method`` not a method of it, or if ``method``
        is given without ``kind``.
    """
    asked: dict[str, Any] = {}
    if kind is None:
        if method is not None:
            msg = "a method is named with its kind"
            raise InvalidInputError(msg)
        return Answer("methods", {"kinds": {each: _kind(each) for each in KINDS}})
    asked["kind"] = _one_of("a kind of method", kind, KINDS)
    names = KINDS[kind].names
    if method is not None:
        asked["method"] = _one_of(f"a method of the kind {kind}", method, names)
        names = (method,)
    described = {each: _method(kind, each) for each in names}
    keys = with_what_they_cite(key for each in described.values() for key in each["sources"])
    result = {
        **_kind(kind),
        "methods": described,
        "references": {key: CITATIONS[key] for key in keys},
    }
    return Answer("methods", result, inputs=asked)


def _kind(kind: str) -> dict[str, Any]:
    """One kind of method: what it computes, its names, and where it is chosen."""
    entry = KINDS[kind]
    chosen = []
    for use in entry.uses:
        place: dict[str, Any] = {"where": use.where, "argument": use.argument}
        place["default"] = default_of(use)
        if use.in_a_case is not None:
            place["in_a_case"] = use.in_a_case
        chosen.append(place)
    return {"what": entry.what, "methods": list(entry.names), "chosen_in": chosen}


def _kinds_with(unit: str) -> list[str]:
    """The kinds of quantity that have ``unit``, by its name or by another spelling of it."""
    kinds = []
    for kind in units.UNITS_BY_KIND:
        try:
            units.to_si(1.0, unit, kind=kind)
        except InvalidInputError:
            continue
        kinds.append(kind)
    return kinds


def convert(value: float, unit: str, to: str, *, kind: str | None = None) -> Answer:
    """A value in one unit as a value in another unit of the same kind of quantity.

    Parameters
    ----------
    value
        The number.
    unit
        The name of its unit, one of ``rodlift.units.UNITS_BY_KIND``.
    to
        The name of the unit of the result.
    kind
        The kind of quantity. It is needed only where the two units are converted in
        more than one way, as ``degC`` to ``degF`` is for a temperature and for a
        difference of temperatures.

    Returns
    -------
    Answer
        The result is ``{"value": number, "unit": to}``.

    Raises
    ------
    InvalidInputError
        If a unit is not one of the list, if the two are not of one kind, if they are
        of several kinds that convert differently and ``kind`` is not given, or if the
        value or the result is not one finite number.
    """
    value = require_number("value", value)
    if kind is not None:
        _one_of("a kind of quantity", kind, units.UNITS_BY_KIND)
        kinds = [kind]
    else:
        of_each = [_kinds_with(name) for name in (unit, to)]
        for name, found in zip((unit, to), of_each, strict=True):
            if not found:
                units.to_si(1.0, name)  # which refuses a name that is no unit, with the list
        kinds = [each for each in of_each[0] if each in of_each[1]]
        if not kinds:
            msg = (
                f"{short(unit)} is a unit of {listed(of_each[0])} and {short(to)} is a unit "
                f"of {listed(of_each[1])}: no kind of quantity has both"
            )
            raise InvalidInputError(msg)
    with np.errstate(over="ignore", invalid="ignore"):  # refused below, in the words of a unit
        converted = [
            float(units.from_si(units.to_si(float(value), unit, kind=each), to, kind=each))
            for each in kinds
        ]
    if not all(math.isfinite(each) for each in converted):
        msg = f"{short(value)} {unit} is too large a number to be written in {to}"
        raise InvalidInputError(msg)
    others = zip(kinds[1:], converted[1:], strict=True)
    other = next((each for each, number in others if number != converted[0]), None)
    if other is not None:
        msg = (
            f"{short(unit)} to {short(to)} is converted in one way as a {kinds[0]} and in "
            f"another as a {other}: name the kind"
        )
        raise InvalidInputError(msg)
    asked = {"value": {"value": value, "unit": unit}, "kind": kind if kind else kinds[0]}
    return Answer("convert", {"value": converted[0], "unit": to}, inputs=asked)


def case_check(case: Case) -> Answer:
    """What a case that was read has: its parts, by name.

    Reading the case is the check: a case that the reader refuses never comes here.

    Raises
    ------
    InvalidInputError
        If ``case`` is not a case.
    """
    case = _a_case(case)
    parts = [each.name for each in dataclasses.fields(case) if getattr(case, each.name) is not None]
    return Answer("case check", {"parts": parts})


def case_schema() -> Answer:
    """The JSON Schema of a case (:func:`rodlift.case.schema`), as the result."""
    return Answer("case schema", schema())
