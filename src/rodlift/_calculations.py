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
- ``inputs``: what was asked, beside the case. A quantity that is written in the unit in
  which it was given has the number that was given.
- ``methods``: the method used for each choice that the calculation made, by the kinds
  of ``rodlift._catalogue``.
- ``result``: the numbers. A quantity is a :class:`Quantity`, a number in the SI unit of
  its kind, until it is written.
- ``warnings``: what the library reported about the result, each text once, in order. Of
  the reports that differ only in their numbers, as those of the steps of a traverse that
  did not converge, the first is kept.
"""

from __future__ import annotations

import dataclasses
import inspect
import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Final, Literal, NamedTuple, cast

import numpy as np

from rodlift import __version__, nodal, rodpump, traverse, units
from rodlift._catalogue import CITATIONS, KINDS, Use, default_of, with_what_they_cite
from rodlift._data import Given, listed, nearest, short
from rodlift._kinds import kind_of
from rodlift._report import collect, distinct
from rodlift._results import Result
from rodlift._status import MEANINGS
from rodlift._validate import require_count, require_instance, require_number
from rodlift.case import FORMAT_VERSION, Case, SurfaceCard, schema
from rodlift.exceptions import CorrelationDomainError, Diagnostic, InvalidInputError
from rodlift.flow import correlation_limits
from rodlift.inflow import InflowPerformance
from rodlift.pvt import BlackOil
from rodlift.rodpump import (
    AirCounterbalance,
    CrankCounterbalance,
    PumpingUnit,
    RodPumpResult,
    RodPumpSystem,
    RodString,
    SimulationOptions,
    UnitRating,
)
from rodlift.traverse import TemperatureProfile, TraverseResult
from rodlift.traverse.march import _check_rate, _temperature_profile

__all__ = [
    "FIELD_UNITS",
    "FORMER_KEYS",
    "Answer",
    "Former",
    "Quantity",
    "Units",
    "case_check",
    "case_schema",
    "convert",
    "fluid_properties",
    "inflow",
    "methods",
    "operating_point",
    "pressure_traverse",
    "pumping_unit_kinematics",
    "rod_pump_design_checks",
    "rod_pump_diagnose",
    "rod_pump_operating_point",
    "rod_pump_simulate",
    "temperature_profile",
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


class Former(NamedTuple):
    """What a key of a result is called now, since which release, and which removes the old key."""

    now: str
    since: str
    removal: str


FORMER_KEYS: Final[Mapping[str, Mapping[str, Former]]] = MappingProxyType(
    {
        "diagnose": MappingProxyType(
            {"pump_stroke": Former("plunger_travel", since="1.2.0", removal="2.0")}
        )
    }
)
"""The keys of the result of a command that were given another name, by the command.

The keys of an answer are public, and a program reads them. One that is given another
name is written under both, with one number, from the release that renames it to the
major version that removes the old key. The table of the command leaves the old key
out, a table being for a person, and the schema of the tool says that it is deprecated.

``pump_stroke`` of a diagnosis is the travel of the plunger relative to the ground, and
not the stroke in the barrel that the key of that name is in the result of a simulation
(#511). It is ``plunger_travel``, the name that the result of the library has for it.
"""

_SYSTEMS: Final = ("si", "field")
_NO_UNIT: Final = "1"
_SCANNED: Final[int] = inspect.signature(nodal.operating_point).parameters["points"].default
"""How many rates the search of an operating point scans, up to the maximum of the inflow."""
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


def _with_its_unit(number: Any, unit: str) -> Any:
    """A number of an answer, or a list of them, with its unit; a fraction is a number alone."""
    return number if unit == _NO_UNIT else {"value": number, "unit": unit}


def _written(value: Any, shown: Units) -> Any:
    """Plain data for ``json.dumps``: every :class:`Quantity` in its unit, with the unit."""
    if isinstance(value, Quantity):
        unit = shown.of(value.kind)
        return _with_its_unit(_in_unit(value.value, value.kind, unit), unit)
    if isinstance(value, Mapping):
        return {str(key): _written(item, shown) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_written(item, shown) for item in value]
    return _number(value)


def _inputs(inputs: Mapping[str, Any], shown: Units, given: Mapping[str, Given]) -> dict[str, Any]:
    """The inputs as plain data, each quantity of ``given`` with the number that was given.

    The number of a conversion to SI and back can differ from it in the last digits, and
    158 °F was written as 158.00000000000006. A quantity that is written in another unit
    than its own is a conversion of its value in SI, with every digit.
    """
    written: dict[str, Any] = _written(inputs, shown)
    for name, each in given.items():
        asked = inputs.get(name)
        if isinstance(asked, Quantity):
            unit = shown.of(asked.kind)
            if units._find_unit(unit, asked.kind) is units._find_unit(each.unit, asked.kind):
                written[name] = _with_its_unit(each.value, unit)
    return written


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

    def written(
        self, shown: Units | None = None, *, given: Mapping[str, Given] | None = None
    ) -> dict[str, Any]:
        """The answer as plain data, ready for ``json.dumps(..., allow_nan=False)``.

        Parameters
        ----------
        shown
            The unit of each kind of quantity. SI by default.
        given
            The quantities of ``inputs`` as the caller gave them, by their names. One that
            is written in its own unit has the number that was given.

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
        written["inputs"] = _inputs(self.inputs, shown, given or {})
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
    """The method of each property of the oil: a correlation, or the table of the fluid.

    A table that has a temperature is moved from it with the correlations, whose names
    follow.
    """
    used = {
        each.name: str(getattr(fluid.correlations, each.name))
        for each in dataclasses.fields(fluid.correlations)
    }
    if fluid.pvt_table is not None:  # which is used instead of the Rs and Bo correlations
        for name in ("solution_gor", "oil_fvf"):
            moved_by = "" if fluid.pvt_table.temperature is None else f", {used[name]}"
            used[name] = f"pvt_table{moved_by}"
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


# --------------------------------------------------------------------------- #
# Flow: the traverse, the temperatures, the inflow and the operating point
# --------------------------------------------------------------------------- #
_TRAVERSE: Final = "rodlift.traverse.pressure_traverse"
_OUTFLOW: Final = "rodlift.nodal.tubing_outflow"
_CHOICES: Final[Mapping[str, str]] = MappingProxyType(
    {
        "method": "pressure_gradient",
        "temperature_model": "temperature_profile",
        "liquid_viscosity_method": "liquid_viscosity",
        "liquid_density_method": "liquid_density",
    }
)
"""The kind of method of each choice that a pressure traverse leaves, by its argument."""
_DEFAULTS: Final[Mapping[tuple[str, str], str]] = MappingProxyType(
    {
        **{(_TRAVERSE, argument): default_of(Use(_TRAVERSE, argument)) for argument in _CHOICES},
        (_OUTFLOW, "method"): default_of(Use(_OUTFLOW, "method")),
    }
)
"""The method that each function takes when none is named, by the function and its argument."""


def _chosen(named: Mapping[str, str | None], *, where: str = _TRAVERSE) -> dict[str, str]:
    """The method of each choice of a traverse, by its argument: the one named, or the default.

    ``where`` is the function whose default the correlation of the pressure gradient has.
    The other choices have the defaults of the traverse, which the outflow curve of a
    well uses too.
    """
    chosen: dict[str, str] = {}
    for argument, kind in _CHOICES.items():
        name = named.get(argument)
        if name is None:
            chosen[argument] = _DEFAULTS[where if argument == "method" else _TRAVERSE, argument]
        else:
            chosen[argument] = _one_of(f"a method of the kind {kind}", name, KINDS[kind].names)
    return chosen


def _flow_methods(chosen: Mapping[str, str], fluid: BlackOil) -> dict[str, str]:
    """The methods of a traverse by their kinds and, after them, those of its fluid."""
    of_the_traverse = {_CHOICES[argument]: name for argument, name in chosen.items()}
    return {**of_the_traverse, **_fluid_methods(fluid)}


def _inflow_method(relationship: InflowPerformance) -> dict[str, str]:
    """The inflow relationship by its kind: nothing for a class that is not of rodlift."""
    name = type(relationship).__name__
    known = name in KINDS["inflow_relationship"].names
    return {"inflow_relationship": name} if known else {}


_A_NUMBER: Final = re.compile(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?")


def _once_whatever_the_numbers(reports: Iterable[Diagnostic]) -> tuple[Diagnostic, ...]:
    """The reports without those that repeat an earlier one with other numbers.

    The library gives a number that was read at many states as one range. What names a
    place stays apart, as each segment of a traverse that did not converge, or where each
    traverse of a search stopped. These can be hundreds of reports that a reader needs
    once, and the first of them is kept, as it was made.
    """
    kept: dict[tuple[type[Warning], str], Diagnostic] = {}
    for each in reports:
        kept.setdefault((each.category, _A_NUMBER.sub("0", each.message)), each)
    return tuple(kept.values())


def _some(count: int, of: int) -> list[int]:
    """``count`` of ``of`` positions, evenly by their order, the first and the last among them.

    Every position where there are no more than ``count`` of them.
    """
    if of <= count:
        return list(range(of))
    return [round(position * (of - 1) / (count - 1)) for position in range(count)]


def _traverse_profile(found: TraverseResult, points: int) -> dict[str, Any]:
    """Some nodes of a traverse as columns of one length, from the inlet toward the outlet.

    The holdup and the regime of a node are those of the segment that starts there,
    toward the outlet; those of the last node are those of the segment that ends there.
    A traverse that stopped in its first segment has one node and neither.
    """
    chosen = _some(points, len(found.distance))
    last = len(found.holdup) - 1
    in_segments = [min(node, last) for node in chosen]
    return {
        "distance": Quantity([float(found.distance[node]) for node in chosen], "length"),
        "elevation": Quantity([float(found.elevation[node]) for node in chosen], "length"),
        "pressure": Quantity([float(found.pressure[node]) for node in chosen], "pressure"),
        "temperature": Quantity([float(found.temperature[node]) for node in chosen], "temperature"),
        "holdup": Quantity(
            [None if segment < 0 else float(found.holdup[segment]) for segment in in_segments],
            "fraction",
        ),
        "regime": [
            None if segment < 0 else str(found.regime[segment].value) for segment in in_segments
        ],
    }


def pressure_traverse(
    case: Case,
    *,
    liquid_rate: float,
    pressure: float,
    start: Literal["inlet", "outlet"],
    method: str | None = None,
    temperature_model: str | None = None,
    liquid_viscosity_method: str | None = None,
    liquid_density_method: str | None = None,
    profile_points: int | None = None,
) -> Answer:
    """The pressure at the other end of the pipe of a case, for a rate and a pressure at one end.

    :func:`rodlift.traverse.pressure_traverse` with the steps that it chooses, along the
    pipe of the well and between its two temperatures.

    Parameters
    ----------
    case
        A case with the parts ``fluid`` and ``well``. The wellhead pressure of the well
        is not used: the pressure of the traverse is ``pressure``.
    liquid_rate
        Stock-tank liquid rate (oil and water), m³/s.
    pressure
        Absolute pressure at the ``start`` end, Pa.
    start
        The end of the pipe where the pressure is known and the march starts:
        ``"inlet"``, the bottom of a well, or ``"outlet"``, its wellhead.
    method, temperature_model, liquid_viscosity_method, liquid_density_method
        The correlation of the pressure gradient, the model of the temperature of the
        fluid, and the two rules for oil and water flowing together: a method of its
        kind in ``rodlift._catalogue``. Without one, the default of the traverse.
    profile_points
        How many nodes of the march the result has as its profile, 2 at least. Without
        it, the result has no profile.

    Returns
    -------
    Answer
        With the status of the traverse. The result has ``end``, the end of the pipe that
        the march goes toward; ``end_pressure``, the pressure there, without a value for
        a traverse that stopped before it; ``pressure_error``, the estimate of the error
        that the steps leave in the last pressure; ``last_pressure`` and
        ``last_distance``, the pressure at the last node that was computed and its
        distance from the inlet; and ``nodes``, how many nodes the march has. With
        ``profile_points``, ``profile`` has that many of the nodes, evenly by their
        order and with the first and the last among them, or every node where there are
        no more: the distance from the inlet, the elevation above it, the pressure, the
        temperature, and the liquid holdup and the flow regime of the segment that
        starts at the node (at the last node, of the one that ends there).

        Of the warnings of the traverse, one that repeats an earlier one with other
        numbers is left out: a step says what the steps before it said.

    Raises
    ------
    InvalidInputError
        If ``case`` is not a case or lacks a part, if a method is not one of its kind,
        if ``profile_points`` is not a whole number of 2 at least, or if
        :func:`~rodlift.traverse.pressure_traverse` refuses the rate, the pressure or
        ``start``.
    """
    case = _a_case(case)
    fluid = case.need("fluid", by="a pressure traverse")
    well = case.need("well", by="a pressure traverse")
    chosen = _chosen(
        {
            "method": method,
            "temperature_model": temperature_model,
            "liquid_viscosity_method": liquid_viscosity_method,
            "liquid_density_method": liquid_density_method,
        }
    )
    if profile_points is not None:
        profile_points = require_count("profile_points", profile_points, minimum=2)
    with collect() as said:
        found = traverse.pressure_traverse(
            well.pipe,
            fluid,
            liquid_rate=liquid_rate,
            pressure=pressure,
            start=start,
            inlet_temperature=well.bottomhole_temperature,
            outlet_temperature=well.surface_temperature,
            **cast("Any", chosen),  # each one a name of its kind
        )
    asked = {
        "liquid_rate": Quantity(float(liquid_rate), "liquid_rate"),
        "pressure": Quantity(float(pressure), "pressure"),
        "start": found.start,
    }
    last = -1 if found.start == "inlet" else 0
    result: dict[str, Any] = {
        "end": found.end,
        "end_pressure": Quantity(found.end_pressure, "pressure"),
        "pressure_error": Quantity(found.pressure_error, "pressure_difference"),
        "last_pressure": Quantity(found.last_pressure, "pressure"),
        "last_distance": Quantity(float(found.distance[last]), "length"),
        "nodes": len(found.distance),
    }
    if profile_points is not None:
        result["profile"] = _traverse_profile(found, profile_points)
    return Answer(
        "traverse",
        result,
        status=found.status,
        inputs=asked,
        methods=_flow_methods(chosen, fluid),
        warnings=_once_whatever_the_numbers([*said, *found.diagnostics]),
    )


def temperature_profile(
    case: Case,
    *,
    liquid_rate: float | None = None,
    temperature_model: str | None = None,
    profile_points: int | None = None,
) -> Answer:
    """The temperature of the fluid along the pipe of a case, and that of its surroundings.

    The profile that :func:`rodlift.traverse.pressure_traverse` takes its temperatures
    from: a :class:`~rodlift.traverse.TemperatureProfile` between the two temperatures
    of the well.

    Parameters
    ----------
    case
        A case with the part ``well``, and with ``fluid`` for the model ``"shiu_beggs"``.
    liquid_rate
        Stock-tank liquid rate (oil and water), m³/s. For the model ``"shiu_beggs"``,
        whose relaxation distance depends on it, and for no other.
    temperature_model
        A method of the kind ``temperature_profile``. Without it, the default of the
        traverse: the fluid at the temperature of its surroundings.
    profile_points
        How many distances the result has as its profile, 2 at least: equally spaced
        from the inlet to the outlet. Without it, the result has no profile.

    Returns
    -------
    Answer
        The result has ``relaxation_distance``, the relaxation distance of each section
        of the pipe, an empty list for a model that has none; and
        ``outlet_temperature``, the temperature of the fluid at the outlet. With
        ``profile_points``, ``profile`` has the distance from the inlet, the temperature
        of the surroundings there and the temperature of the fluid.

    Raises
    ------
    InvalidInputError
        If ``case`` is not a case or lacks a part, if the model is not one of its kind,
        if ``liquid_rate`` is missing for the model ``"shiu_beggs"``, is not a positive
        number, or is given for a model that does not use it, or if ``profile_points``
        is not a whole number of 2 at least.
    """
    case = _a_case(case)
    well = case.need("well", by="a temperature profile")
    model = _chosen({"temperature_model": temperature_model})["temperature_model"]
    if profile_points is not None:
        profile_points = require_count("profile_points", profile_points, minimum=2)
    asked: dict[str, Any] = {}
    ends = (well.bottomhole_temperature, well.surface_temperature)
    with collect() as said:
        if model == "linear":
            if liquid_rate is not None:
                names = KINDS[_CHOICES["temperature_model"]].names
                others = " or ".join(name for name in names if name != model)
                msg = (
                    f"liquid_rate is given and the temperature model is {model}, which does "
                    "not use it: the fluid is at the temperature of its surroundings, "
                    f"whatever the rate. Name the model {others}, or leave liquid_rate out"
                )
                raise InvalidInputError(msg)
            profile = TemperatureProfile.for_pipe(
                well.pipe, inlet_temperature=ends[0], outlet_temperature=ends[1]
            )
        else:
            fluid = case.need("fluid", by=f"the temperature model {model}")
            if liquid_rate is None:
                msg = f"liquid_rate is missing: the temperature model {model} needs it"
                raise InvalidInputError(msg)
            liquid_rate = require_number("liquid_rate", liquid_rate, positive=True)
            _check_rate("liquid_rate", liquid_rate, well.pipe)
            profile = _temperature_profile(well.pipe, fluid, liquid_rate, model, *ends)
            asked["liquid_rate"] = Quantity(liquid_rate, "liquid_rate")
    relaxation = cast("tuple[float, ...] | None", profile.relaxation_distance)
    result: dict[str, Any] = {
        "relaxation_distance": Quantity([] if relaxation is None else list(relaxation), "length"),
        "outlet_temperature": Quantity(float(profile(profile.length)), "temperature"),
    }
    if profile_points is not None:
        distance = np.linspace(0.0, profile.length, profile_points)
        result["profile"] = {
            "distance": Quantity(distance.tolist(), "length"),
            "surrounding_temperature": Quantity(
                profile.surrounding(distance).tolist(), "temperature"
            ),
            "temperature": Quantity(profile(distance).tolist(), "temperature"),
        }
    return Answer(
        "temperature",
        result,
        inputs=asked,
        methods={_CHOICES["temperature_model"]: model},
        warnings=distinct(said),
    )


def inflow(
    case: Case,
    *,
    pressure: float | None = None,
    rate: float | None = None,
    curve_points: int | None = None,
) -> Answer:
    """What the inflow relationship of a case gives: its rate at a pressure, or the reverse.

    Parameters
    ----------
    case
        A case with the part ``inflow``.
    pressure
        Flowing bottomhole pressure, Pa (absolute), at which the rate is wanted.
    rate
        Stock-tank rate, m³/s, for which the flowing bottomhole pressure is wanted. One
        of the two, or neither.
    curve_points
        How many points the result has as the curve, 2 at least: at pressures equally
        spaced from the reservoir pressure down to zero. Without it, the result has no
        curve.

    Returns
    -------
    Answer
        The result has ``relationship``, the name of the class of the inflow
        relationship; ``reservoir_pressure`` and ``max_rate``, the rate at a flowing
        pressure of zero; and ``pressure`` and ``rate``, the point of the curve that was
        asked for, both without a value where neither was given. With ``curve_points``,
        ``curve`` has the pressures and the rates.

    Raises
    ------
    InvalidInputError
        If ``case`` is not a case or has no inflow, if ``pressure`` and ``rate`` are both
        given, if one of them is not a number or is outside the curve, or if
        ``curve_points`` is not a whole number of 2 at least.
    """
    relationship = _a_case(case).need("inflow", by="the inflow of a well")
    if pressure is not None and rate is not None:
        msg = "give pressure or rate: one of the two, not both"
        raise InvalidInputError(msg)
    if curve_points is not None:
        curve_points = require_count("curve_points", curve_points, minimum=2)
    asked: dict[str, Any] = {}
    curve: dict[str, Any] | None = None
    with collect() as said:
        if pressure is not None:
            pressure = require_number("pressure", pressure)
            rate = float(relationship.rate(pressure))
            asked["pressure"] = Quantity(pressure, "pressure")
        elif rate is not None:
            rate = require_number("rate", rate)
            pressure = float(relationship.pressure(rate))
            asked["rate"] = Quantity(rate, "liquid_rate")
        if curve_points is not None:
            pressures = np.linspace(relationship.reservoir_pressure, 0.0, curve_points)
            curve = {
                "pressure": Quantity(pressures.tolist(), "pressure"),
                "rate": Quantity(np.asarray(relationship.rate(pressures)).tolist(), "liquid_rate"),
            }
    result: dict[str, Any] = {
        "relationship": type(relationship).__name__,
        "reservoir_pressure": Quantity(float(relationship.reservoir_pressure), "pressure"),
        "max_rate": Quantity(float(relationship.max_rate), "liquid_rate"),
        "pressure": Quantity(pressure, "pressure"),
        "rate": Quantity(rate, "liquid_rate"),
    }
    if curve is not None:
        result["curve"] = curve
    return Answer(
        "inflow",
        result,
        inputs=asked,
        methods=_inflow_method(relationship),
        warnings=distinct(said),
    )


def operating_point(case: Case, *, method: str | None = None, curves: bool = False) -> Answer:
    """The rate and the bottomhole pressure at which the inflow of a case meets its tubing.

    :func:`rodlift.nodal.operating_point` of the inflow relationship of the case and of
    the outflow curve of its well (:func:`rodlift.nodal.tubing_outflow`), from its
    wellhead pressure.

    Parameters
    ----------
    case
        A case with the parts ``fluid``, ``well`` and ``inflow``. The well has its
        wellhead pressure.
    method
        The correlation of the pressure gradient, a method of the kind
        ``pressure_gradient``. Without it, the default of the outflow curve.
    curves
        Whether the result has the two curves, at the rates that the search scans: as
        many as :func:`~rodlift.nodal.operating_point` takes points, equally spaced up to
        the maximum rate of the inflow.

    Returns
    -------
    Answer
        With the status of the search. The result has ``relationship``, the name of the
        class of the inflow relationship; ``rate``, ``pressure`` and ``last_rate`` as in
        :class:`~rodlift.nodal.NodalResult`; ``outflow_pressure``, the pressure that the
        tubing needs at ``rate``, by one more traverse, without a value unless the
        status is ``"ok"``; and ``outflow_evaluations``, how many times the search
        computed the outflow curve, each time by one pressure traverse. With ``curves``,
        ``curves`` has the rates, the pressure of the inflow curve at each and that of
        the outflow curve, without a value where a traverse does not reach the bottom.

        The warnings are those of the well, then those of the traverse at the operating
        point, then those of the other traverses of the search
        (:attr:`~rodlift.nodal.NodalResult.diagnostics`). Of the traverses, a report that
        repeats an earlier one with other numbers is left out: they are of one well at
        many rates.

    Raises
    ------
    InvalidInputError
        If ``case`` is not a case or lacks a part, if its well has no wellhead pressure,
        if ``method`` is not a method of its kind, or if ``curves`` is not a boolean.
    """
    case = _a_case(case)
    fluid = case.need("fluid", by="an operating point")
    well = case.need("well", by="an operating point")
    relationship = case.need("inflow", by="an operating point")
    if well.wellhead_pressure is None:
        msg = "the well of the case has no wellhead_pressure, which an operating point needs"
        raise InvalidInputError(msg)
    wanted: object = curves  # checked at run time, whatever its type
    if not isinstance(wanted, bool):
        msg = f"curves must be true or false, got {short(wanted)}"
        raise InvalidInputError(msg)
    chosen = _chosen({"method": method}, where=_OUTFLOW)
    computed: dict[float, float] = {}
    with collect() as said:
        tubing = nodal.tubing_outflow(
            well.pipe,
            fluid,
            wellhead_pressure=well.wellhead_pressure,
            bottomhole_temperature=well.bottomhole_temperature,
            surface_temperature=well.surface_temperature,
            method=cast("Any", chosen["method"]),  # a name of its kind
        )

        def outflow(rate: float) -> float:
            if rate not in computed:
                computed[rate] = tubing(rate)
            return computed[rate]

        before = len(said)
        found = nodal.operating_point(relationship, outflow)
        evaluations = len(computed)
        result: dict[str, Any] = {
            "relationship": type(relationship).__name__,
            "rate": Quantity(found.rate, "liquid_rate"),
            "pressure": Quantity(found.pressure, "pressure"),
            "last_rate": Quantity(found.last_rate, "liquid_rate"),
            "outflow_pressure": Quantity(outflow(found.rate) if found.ok else math.nan, "pressure"),
            "outflow_evaluations": evaluations,
        }
        if curves:
            maximum = float(relationship.max_rate)
            rates = [maximum * (point + 1) / _SCANNED for point in range(_SCANNED)]
            rates[-1] = maximum
            result["curves"] = {
                "rate": Quantity(rates, "liquid_rate"),
                "inflow_pressure": Quantity(
                    [float(relationship.pressure(each)) for each in rates], "pressure"
                ),
                "outflow_pressure": Quantity([outflow(each) for each in rates], "pressure"),
            }
    return Answer(
        "nodal",
        result,
        status=found.status,
        methods={**_inflow_method(relationship), **_flow_methods(chosen, fluid)},
        warnings=distinct(
            [
                *said[:before],
                *_once_whatever_the_numbers(
                    [
                        *(
                            nodal._of_the_inflow(each, relationship.max_rate)
                            for each in said[before:]
                        ),
                        *found.diagnostics,
                    ]
                ),
            ]
        ),
    )


# --------------------------------------------------------------------------- #
# The rod pump: its simulation, its operating point, its checks, a card, the unit
# --------------------------------------------------------------------------- #
_SLIPPAGE: Final = Use("rodlift.nodal.rod_pump_operating_point", "slippage_method")
_GOODMAN: Final = Use("rodlift.rodpump.rod_string_loading", "method")
_PUMP_CARD: Final = Use("rodlift.rodpump.diagnose", "method")
_CARDS: Final = ("surface_position", "surface_load", "pump_position", "pump_load")
"""The columns of the two cards of a simulation: those of the surface, then those of the pump."""
_PUMP_NUMBERS: Final = (
    "stroke_length",
    "strokes_per_minute",
    "pump_stroke",
    "effective_pump_stroke",
    "pump_displacement",
    "liquid_rate",
    "discharge_pressure",
    "min_valve_spacing",
    "respaced_pump_stroke",
    "respaced_effective_pump_stroke",
    "respaced_liquid_rate",
    "fillage",
    "liquid_fraction",
)
"""The fields of a :class:`~rodlift.rodpump.RodPumpResult` that are one number of an answer."""
_OF_A_PUMP: Final[Mapping[str, str]] = MappingProxyType(
    {
        each.name: cast("str", kind_of(each))
        for each in dataclasses.fields(RodPumpResult)
        if each.name in (*_CARDS, *_PUMP_NUMBERS)
    }
)
"""The kind of quantity of each of these columns and numbers."""
_ROD_LOADING: Final[Mapping[str, float]] = MappingProxyType(
    {
        name: float(inspect.signature(rodpump.rod_string_loading).parameters[name].default)
        for name in ("tensile_strength", "service_factor", "derating")
    }
)
"""What the check of a rod string takes for each of these numbers when it is not given."""
_TORQUE: Final = ("rod", "counterbalance", "net")
"""The torques of a cycle that an answer has: the two parts of the net torque, then their sum."""


class _Pumped(NamedTuple):
    """The rod pump of a case, what a simulation takes of its well, and its options."""

    system: RodPumpSystem
    wellhead_pressure: float
    pump_temperature: float
    surface_temperature: float
    options: SimulationOptions | None


def _pumped(case: Case, by: str) -> _Pumped:
    """The rod pump of ``case`` with the wellhead pressure and the temperatures of its well.

    The temperature at the bottom of the well is that at the pump. ``by`` is what needs
    them, for the message of a case that lacks one.
    """
    system = case.need("rod_pump", by=by)
    well = case.need("well", by=by)
    if well.wellhead_pressure is None:
        msg = f"the well of the case has no wellhead_pressure, which {by} needs"
        raise InvalidInputError(msg)
    if case.options is not None:
        # The library reads the name only where it traverses the tubing, and its refusal
        # repeats the whole of it. Here the name is one of the catalogue, as the method of
        # a traverse is, whether the tubing is traversed or not, and is shown up to a length.
        kind, named = "pressure_gradient", case.options.tubing_correlation
        try:
            _one_of(f"a method of the kind {kind}", named, KINDS[kind].names)
        except InvalidInputError as error:
            msg = f"options.tubing_correlation: {error}"
            raise InvalidInputError(msg) from None
    return _Pumped(
        system,
        wellhead_pressure=well.wellhead_pressure,
        pump_temperature=well.bottomhole_temperature,
        surface_temperature=well.surface_temperature,
        options=case.options,
    )


def _named(name: str | None, use: Use, kind: str) -> str:
    """The method of ``kind`` that is named or, without a name, the default of ``use``."""
    if name is None:
        return default_of(use)
    return _one_of(f"a method of the kind {kind}", name, KINDS[kind].names)


def _those_given(**named: Any) -> dict[str, Any]:
    """The arguments that were given, by name: those that are not ``None``."""
    return {name: value for name, value in named.items() if value is not None}


def _is_or_are(names: list[str]) -> str:
    return f"{listed(names)} {'is' if len(names) == 1 else 'are'}"


def _asked(kinds: Mapping[str, str | None], given: Mapping[str, Any]) -> dict[str, Any]:
    """What was asked, as an answer writes it: each number a quantity of its kind, or alone."""
    asked: dict[str, Any] = {}
    for name, kind in kinds.items():
        if name in given:
            number = float(given[name])
            asked[name] = number if kind is None else Quantity(number, kind)
    return asked


def _pump_methods(pumped: _Pumped, *, tubing: bool, **more: str) -> dict[str, str]:
    """The methods of a simulation: the correlation of its tubing, ``more``, those of its fluid.

    ``tubing`` says whether the discharge pressure comes from a traverse of the tubing:
    it does not where the pressure is given. ``more`` are the other methods of the
    calculation, by their kinds.
    """
    used: dict[str, str] = {}
    if tubing:
        options = SimulationOptions() if pumped.options is None else pumped.options
        used["pressure_gradient"] = str(options.tubing_correlation)
    return {**used, **more, **_fluid_methods(pumped.system.fluid)}


def _pump_summary(found: RodPumpResult, card_points: int | None) -> dict[str, Any]:
    """What an answer has of a simulated pump and, with ``card_points``, its two cards.

    The cards have that many of the points of the cycle, evenly by their order, the first
    and the last among them.
    """
    summary: dict[str, Any] = {
        "peak_polished_rod_load": Quantity(float(found.peak_polished_rod_load), "force"),
        "minimum_polished_rod_load": Quantity(float(found.minimum_polished_rod_load), "force"),
    }
    for name in _PUMP_NUMBERS:
        summary[name] = Quantity(float(getattr(found, name)), _OF_A_PUMP[name])
    summary["points_per_cycle"] = len(found.surface_load)
    if card_points is not None:
        chosen = _some(card_points, len(found.surface_load))
        summary["cards"] = {
            name: Quantity([float(getattr(found, name)[point]) for point in chosen], kind)
            for name, kind in _OF_A_PUMP.items()
            if name in _CARDS
        }
    return summary


def _simulated(
    pumped: _Pumped,
    *,
    intake_pressure: float,
    damping_viscosity: float,
    discharge_pressure: float | None,
    fillage: float | None,
) -> tuple[RodPumpResult | None, str | None]:
    """The simulation of the pump of a case at an intake pressure.

    Without a ``fillage``, that of a pump that fills with the fluid of the well.
    Without a result where the fluid model has no value at a pressure of the pump
    chamber: the second item then says why.
    """
    try:
        found = rodpump.simulate(
            pumped.system,
            intake_pressure=intake_pressure,
            wellhead_pressure=pumped.wellhead_pressure,
            pump_temperature=pumped.pump_temperature,
            surface_temperature=pumped.surface_temperature,
            damping_viscosity=damping_viscosity,
            discharge_pressure=discharge_pressure,
            fillage=1.0 if fillage is None else fillage,
            options=pumped.options,
        )
    except CorrelationDomainError as error:
        return None, str(error)
    return found, None


_OF_A_SIMULATION: Final[Mapping[str, str | None]] = MappingProxyType(
    {
        "intake_pressure": "pressure",
        "damping_viscosity": "viscosity",
        "discharge_pressure": "pressure",
        "fillage": "fraction",
    }
)
"""The kind of quantity of each number that a simulation is asked with."""


def rod_pump_simulate(
    case: Case,
    *,
    intake_pressure: float,
    damping_viscosity: float,
    discharge_pressure: float | None = None,
    fillage: float | None = None,
    card_points: int | None = None,
) -> Answer:
    """The rod pump of a case at a pump intake pressure: its loads, its strokes and its rate.

    :func:`rodlift.rodpump.simulate` of the rod pump of the case, with the numerical
    choices of the case, and with the wellhead pressure and the two temperatures of its
    well: the temperature at the bottom of the well is that at the pump. The pipe of the
    well is not used. The pump is at the depth of the rod string, in a vertical tubing.

    Parameters
    ----------
    case
        A case with the parts ``rod_pump`` and ``well``, whose well has its wellhead
        pressure. ``options`` are the numerical choices of the simulation.
    intake_pressure
        Pump intake pressure, Pa (absolute).
    damping_viscosity
        Viscosity of the fluid around the rods, Pa·s.
    discharge_pressure
        Pump discharge pressure, Pa (absolute). Without it, the pressure that a traverse
        down the tubing gives, from the wellhead pressure.
    fillage
        The part of the volume that the pump takes in, at the intake pressure, that is
        the fluid of the well, as a fraction above 0 and up to 1: the rest is gas at
        that pressure, as in a pumped-off well. Without it, 1: the pump fills with the
        fluid of the well.
    card_points
        How many points of the cycle the result has as its two cards, 2 at least.
        Without it, the result has no cards.

    Returns
    -------
    Answer
        With the status of the simulation, or ``"out_of_correlation_domain"`` and no
        result where the fluid model has no value at a pressure of the pump chamber. The
        result has the peak and the minimum polished-rod load; the stroke and the speed
        of the motion; the fields of :class:`~rodlift.rodpump.RodPumpResult` that are
        one number of the pump, under their names; and ``points_per_cycle``, how many
        points each card of the simulation has. With
        ``card_points``, ``cards`` has that many of them, evenly by their order, the
        first and the last among them: the position and the load of the polished rod,
        and those of the plunger.

    Raises
    ------
    InvalidInputError
        If ``case`` is not a case or lacks a part, if its well has no wellhead pressure,
        if ``card_points`` is not a whole number of 2 at least, or if
        :func:`~rodlift.rodpump.simulate` refuses a value.
    """
    pumped = _pumped(_a_case(case), "the simulation of a rod pump")
    if card_points is not None:
        card_points = require_count("card_points", card_points, minimum=2)
    given = _those_given(
        intake_pressure=intake_pressure,
        damping_viscosity=damping_viscosity,
        discharge_pressure=discharge_pressure,
        fillage=fillage,
    )
    with collect() as said:
        found, message = _simulated(
            pumped,
            intake_pressure=intake_pressure,
            damping_viscosity=damping_viscosity,
            discharge_pressure=discharge_pressure,
            fillage=fillage,
        )
    asked = _asked(_OF_A_SIMULATION, given)
    used = _pump_methods(pumped, tubing=discharge_pressure is None)
    if found is None:
        return Answer(
            "simulate",
            status="out_of_correlation_domain",
            message=message,
            inputs=asked,
            methods=used,
            warnings=distinct(said),
        )
    return Answer(
        "simulate",
        _pump_summary(found, card_points),
        status=found.status,
        inputs=asked,
        methods=used,
        warnings=distinct(said),
    )


_OF_AN_OPERATING_POINT: Final[Mapping[str, str | None]] = MappingProxyType(
    {
        "damping_viscosity": "viscosity",
        "pressure_below_pump": "pressure_difference",
        "minimum_intake_pressure": "pressure",
        "plunger_clearance": "length",
        "plunger_length": "length",
        "slippage_viscosity": "viscosity",
    }
)
"""The kind of quantity of each number that the operating point of a rod pump is asked with."""


def rod_pump_operating_point(
    case: Case,
    *,
    damping_viscosity: float,
    pressure_below_pump: float | None = None,
    minimum_intake_pressure: float | None = None,
    plunger_clearance: float | None = None,
    plunger_length: float | None = None,
    slippage_method: str | None = None,
    slippage_viscosity: float | None = None,
    card_points: int | None = None,
) -> Answer:
    """The rate and the intake pressure at which the rod pump of a case balances its inflow.

    :func:`rodlift.nodal.rod_pump_operating_point` of the inflow relationship and of the
    rod pump of the case, with the well and the numerical choices of the case as
    :func:`rod_pump_simulate` takes them.

    Parameters
    ----------
    case
        A case with the parts ``rod_pump``, ``well`` and ``inflow``, whose well has its
        wellhead pressure. ``options`` are the numerical choices of every simulation of
        the search.
    damping_viscosity
        Viscosity of the fluid around the rods, Pa·s.
    pressure_below_pump
        Bottomhole pressure minus pump intake pressure, Pa. Without it, 0: the pump is
        at the perforations.
    minimum_intake_pressure
        Lowest pump intake pressure that the search considers, Pa (absolute). Without
        it, one standard atmosphere.
    plunger_clearance, plunger_length
        Diametral clearance between the plunger and the barrel, and the length of the
        plunger, m: both, for the slippage past the plunger, or neither.
    slippage_method
        A method of the kind ``plunger_slippage``. Without it, the default of the
        search. Only with the fit of the plunger.
    slippage_viscosity
        Viscosity of the liquid that slips, Pa·s. Without it, ``damping_viscosity``.
        Only with the fit of the plunger.
    card_points
        How many points of the cycle the result has as the two cards of the pump, 2 at
        least. Without it, the result has no cards.

    Returns
    -------
    Answer
        With the status of the search, or ``"out_of_correlation_domain"`` and no result
        where the fluid model has no value at a pressure of the pump chamber in a
        simulation of the pump that fills (at a fillage of a pumped-off pump the search
        passes such a simulation over). The result has ``relationship``, the name of
        the class of the inflow relationship; ``rate``, ``intake_pressure``,
        ``bottomhole_pressure``, ``slippage``, ``last_intake_pressure``, ``fillage`` and
        ``liquid_fraction`` as in :class:`~rodlift.nodal.RodPumpOperatingPoint`; and
        ``pump``, the simulation at ``last_intake_pressure`` as
        :func:`rod_pump_simulate` gives one, with its own ``status``.

        The warnings are those of the search and of the simulation that is returned.
        With them, for a pumped-off pump whose search ends next to a fillage that the
        simulator refuses, comes what it reported at that fillage, which says why. What
        the other simulations of the search reported
        (:attr:`~rodlift.nodal.RodPumpOperatingPoint.diagnostics`) is left out: they are
        of other intake pressures and fillages than those of the point, and say nothing
        of it.

    Raises
    ------
    InvalidInputError
        If ``case`` is not a case or lacks a part, if its well has no wellhead pressure,
        if ``slippage_method`` is not a method of its kind, if it or
        ``slippage_viscosity`` is given without the fit of the plunger, if
        ``card_points`` is not a whole number of 2 at least, or if
        :func:`~rodlift.nodal.rod_pump_operating_point` refuses a value.
    """
    case = _a_case(case)
    by = "the operating point of a rod pump"
    pumped = _pumped(case, by)
    relationship = case.need("inflow", by=by)
    if card_points is not None:
        card_points = require_count("card_points", card_points, minimum=2)
    of_the_slippage = list(
        _those_given(slippage_method=slippage_method, slippage_viscosity=slippage_viscosity)
    )
    if of_the_slippage and plunger_clearance is None and plunger_length is None:
        msg = (
            f"{_is_or_are(of_the_slippage)} given without plunger_clearance and "
            "plunger_length, which the slippage past the plunger needs"
        )
        raise InvalidInputError(msg)
    method = _named(slippage_method, _SLIPPAGE, "plunger_slippage")
    given = _those_given(
        damping_viscosity=damping_viscosity,
        pressure_below_pump=pressure_below_pump,
        minimum_intake_pressure=minimum_intake_pressure,
        plunger_clearance=plunger_clearance,
        plunger_length=plunger_length,
        slippage_viscosity=slippage_viscosity,
    )
    found = None
    message = None
    with collect() as said:
        try:
            found = nodal.rod_pump_operating_point(
                relationship,
                pumped.system,
                wellhead_pressure=pumped.wellhead_pressure,
                pump_temperature=pumped.pump_temperature,
                surface_temperature=pumped.surface_temperature,
                slippage_method=cast("Any", method),  # a name of its kind
                options=pumped.options,
                **given,
            )
        except CorrelationDomainError as error:
            message = str(error)
    asked = _asked(_OF_AN_OPERATING_POINT, given)
    slips = {} if plunger_clearance is None else {"plunger_slippage": method}
    used = {**_inflow_method(relationship), **_pump_methods(pumped, tubing=True, **slips)}
    if found is None:
        return Answer(
            "pump",
            status="out_of_correlation_domain",
            message=message,
            inputs=asked,
            methods=used,
            warnings=distinct(said),
        )
    result: dict[str, Any] = {
        "relationship": type(relationship).__name__,
        "rate": Quantity(found.rate, "liquid_rate"),
        "intake_pressure": Quantity(found.intake_pressure, "pressure"),
        "bottomhole_pressure": Quantity(found.bottomhole_pressure, "pressure"),
        "slippage": Quantity(found.slippage, "liquid_rate"),
        "last_intake_pressure": Quantity(found.last_intake_pressure, "pressure"),
        "fillage": Quantity(found.fillage, "fraction"),
        "liquid_fraction": Quantity(found.liquid_fraction, "fraction"),
        "pump": {"status": found.pump.status, **_pump_summary(found.pump, card_points)},
    }
    return Answer(
        "pump",
        result,
        status=found.status,
        inputs=asked,
        methods=used,
        warnings=distinct(said),
    )


_OF_THE_CHECKS: Final[Mapping[str, str | None]] = MappingProxyType(
    {
        **_OF_A_SIMULATION,
        "counterbalance_phase": "angle",
        "structural_unbalance": "force",
        "tensile_strength": "stress",
        "service_factor": None,
        "derating": None,
    }
)
"""The kind of quantity of each number that the checks of a design are asked with."""


def _columns(result: Result) -> dict[str, Any]:
    """The fields of a result of columns: each a list, of quantities of its kind or alone."""
    values: dict[str, Any] = {}
    for each in dataclasses.fields(result):  # type: ignore[arg-type]
        kind = kind_of(each)
        column = np.asarray(getattr(result, each.name)).tolist()
        values[each.name] = Quantity(column, kind) if isinstance(kind, str) else column
    return values


def rod_pump_design_checks(
    case: Case,
    *,
    intake_pressure: float,
    damping_viscosity: float,
    discharge_pressure: float | None = None,
    fillage: float | None = None,
    unit_rating: UnitRating | str | None = None,
    counterbalance: CrankCounterbalance | AirCounterbalance | None = None,
    counterbalance_phase: float | None = None,
    structural_unbalance: float | None = None,
    tensile_strength: float | None = None,
    service_factor: float | None = None,
    goodman_method: str | None = None,
    derating: float | None = None,
    torque_points: int | None = None,
) -> Answer:
    """The checks of a design: the rods, the gearbox torque and the ratings of the unit.

    The rod pump of a case is simulated at a pump intake pressure, as by
    :func:`rod_pump_simulate`, and the cycle is checked: the stresses of each section
    of the rod string on the modified Goodman diagram
    (:func:`~rodlift.rodpump.rod_string_loading`); the net torque of the gear reducer
    over the cycle (:func:`~rodlift.rodpump.torque_analysis`), with the counterbalance
    that is given or with the crank counterweights that make its two peaks equal
    (:func:`~rodlift.rodpump.optimum_counterbalance`); and, with ``unit_rating``, the
    torque, the peak polished-rod load, the stroke and the speed against the ratings of
    the unit (:func:`~rodlift.rodpump.check_pumping_unit`).

    Parameters
    ----------
    case
        A case with the parts ``rod_pump`` and ``well``, as :func:`rod_pump_simulate`
        takes it.
    intake_pressure, damping_viscosity, discharge_pressure, fillage
        As in :func:`rod_pump_simulate`.
    unit_rating
        The ratings of the pumping unit: its API Spec 11E designation, as
        ``"C-228D-213-86"``, or a :class:`~rodlift.rodpump.UnitRating`. Without it, the
        unit is not checked against ratings.
    counterbalance
        The counterbalance of the unit: a :class:`~rodlift.rodpump.CrankCounterbalance`
        or, for an air-balanced unit, an :class:`~rodlift.rodpump.AirCounterbalance`.
        Without it, crank counterweights whose moment makes the two peaks of the net
        torque equal. An air-balanced unit has no such optimum here: its torque is
        computed with ``counterbalance`` alone.
    counterbalance_phase
        Phase angle of the crank counterweights of that optimum, rad. Without it, 0.
        Not with ``counterbalance``, which has its own.
    structural_unbalance
        Structural unbalance of the unit, N, positive downward. Without it, 0. Not for
        an air-balanced unit, whose unbalance pressure plays its part.
    tensile_strength
        Minimum tensile strength of the rods, Pa: one value for the string. Without
        it, that of API Grade D rods.
    service_factor
        Service factor of the rods, positive. Without it, 1.
    goodman_method
        A method of the kind ``allowable_rod_stress``. Without it, the default of
        :func:`~rodlift.rodpump.rod_string_loading`.
    derating
        Factor on the allowable stress, above 0 and up to 1: one value for the string.
        Without it, 1.
    torque_points
        How many points of the cycle the result has as its torques, 2 at least.
        Without it, the result has no torque over the cycle.

    Returns
    -------
    Answer
        With the status of the simulation, or ``"out_of_correlation_domain"`` and no
        result, as :func:`rod_pump_simulate`. The result has the peak and the minimum
        polished-rod load, and the stroke and the speed of the motion; ``rod_string``,
        with the tensile strength, the service factor and the derating that were used,
        the fields of :class:`~rodlift.rodpump.RodStringLoading` as columns, one entry
        for each section from the top, and ``ok``; ``torque``, where the motion of the
        rod pump is a pumping unit that has its counterbalance, with ``counterbalance``
        (``"optimum"`` or ``"given"``), ``max_moment`` (the moment of the crank
        counterweights, without a value for an air counterbalance), ``peak``,
        ``minimum`` and ``cyclic_load_factor`` and, with ``torque_points``, ``cycle``:
        the crank angle from the bottom of the stroke, the torque of the rod load, that
        of the counterbalance and the net torque at that many points of the cycle,
        evenly by their order; and, with ``unit_rating``, ``pumping_unit``: the three
        ratings, the fields of :class:`~rodlift.rodpump.PumpingUnitCheck` and ``ok``.

    Raises
    ------
    InvalidInputError
        If ``case`` is not a case or lacks a part, or the simulation refuses a value, as
        in :func:`rod_pump_simulate`; if ``goodman_method`` is not a method of its kind;
        if ``tensile_strength``, ``service_factor`` or ``derating`` is not one positive
        number, or ``torque_points`` not a whole number of 2 at least; if
        ``unit_rating`` is neither a designation nor a rating; if ``counterbalance``,
        ``counterbalance_phase``, ``structural_unbalance`` or ``torque_points`` is given
        where the torque is not computed, for a motion that is not a pumping unit or an
        air-balanced unit without its counterbalance; if ``counterbalance_phase`` is
        given with ``counterbalance``, or ``structural_unbalance`` for an air-balanced
        unit; or if a check of the library refuses a value.
    """
    pumped = _pumped(_a_case(case), "the checks of a rod-pump design")
    motion = pumped.system.motion
    unit = motion if isinstance(motion, PumpingUnit) else None
    method = _named(goodman_method, _GOODMAN, "allowable_rod_stress")
    if torque_points is not None:
        torque_points = require_count("torque_points", torque_points, minimum=2)
    of_the_rods = {
        name: require_number(name, value, positive=True)
        for name, value in _those_given(
            tensile_strength=tensile_strength, service_factor=service_factor, derating=derating
        ).items()
    }
    rating = (
        rodpump.parse_unit_designation(unit_rating) if isinstance(unit_rating, str) else unit_rating
    )
    if rating is not None:
        require_instance("unit_rating", rating, UnitRating)
    air_balanced = unit is not None and unit.geometry == "air_balanced"
    of_the_torque = _those_given(
        counterbalance=counterbalance,
        counterbalance_phase=counterbalance_phase,
        structural_unbalance=structural_unbalance,
        torque_points=torque_points,
    )
    has_torque = unit is not None and (counterbalance is not None or not air_balanced)
    if of_the_torque and not has_torque:
        why = (
            "rod_pump.motion is not a pumping unit, and the torque needs its linkage"
            if unit is None
            else "the torque of an air-balanced unit needs counterbalance, an "
            "AirCounterbalance, and has no optimum here"
        )
        msg = (
            f"{_is_or_are(list(of_the_torque))} given and the gearbox torque is not computed: {why}"
        )
        raise InvalidInputError(msg)
    if counterbalance is not None and counterbalance_phase is not None:
        msg = (
            "counterbalance_phase is the phase of the optimum counterweights: not with "
            "counterbalance, which has its own"
        )
        raise InvalidInputError(msg)
    if air_balanced and structural_unbalance is not None:
        msg = (
            "structural_unbalance is given for an air-balanced unit, which does not use "
            "it: the unbalance_pressure of its counterbalance plays that part"
        )
        raise InvalidInputError(msg)
    given = _those_given(
        intake_pressure=intake_pressure,
        damping_viscosity=damping_viscosity,
        discharge_pressure=discharge_pressure,
        fillage=fillage,
        counterbalance_phase=counterbalance_phase,
        structural_unbalance=structural_unbalance,
        **of_the_rods,
    )
    # A designation without a geometry letter leaves the geometry to the unit of the
    # case. With a letter, the library compares it with that unit.
    geometry = None
    if unit is not None and rating is not None and not rating.geometry_letter:
        geometry = unit.geometry
    result = None
    with collect() as said:
        found, message = _simulated(
            pumped,
            intake_pressure=intake_pressure,
            damping_viscosity=damping_viscosity,
            discharge_pressure=discharge_pressure,
            fillage=fillage,
        )
        if found is not None:
            result = _checked(
                found,
                rods={**_ROD_LOADING, **of_the_rods, "method": method},
                unit=unit if has_torque else None,
                counterbalance=counterbalance,
                phase=0.0 if counterbalance_phase is None else counterbalance_phase,
                unbalance=0.0 if structural_unbalance is None else structural_unbalance,
                torque_points=torque_points,
                rating=rating,
                geometry=geometry,
            )
    return Answer(
        "checks",
        result,
        status="out_of_correlation_domain" if found is None else found.status,
        message=message,
        inputs=_asked(_OF_THE_CHECKS, given),
        methods=_pump_methods(
            pumped, tubing=discharge_pressure is None, allowable_rod_stress=method
        ),
        warnings=distinct(said),
    )


def _checked(
    found: RodPumpResult,
    *,
    rods: Mapping[str, Any],
    unit: PumpingUnit | None,
    counterbalance: CrankCounterbalance | AirCounterbalance | None,
    phase: float,
    unbalance: float,
    torque_points: int | None,
    rating: UnitRating | None,
    geometry: str | None,
) -> dict[str, Any]:
    """The checks of one simulated cycle, as the result of an answer.

    ``rods`` are the arguments of the check of the rod string. ``unit`` is the pumping
    unit whose torque is computed, or none: with ``counterbalance``, or with crank
    counterweights of the phase ``phase`` whose moment makes the two peaks of the net
    torque equal. ``rating`` are the ratings that the unit is checked against, or none,
    and ``geometry`` the geometry of the unit for its critical speed, where the rating
    does not name one.
    """
    loading = rodpump.rod_string_loading(found, **rods)
    result: dict[str, Any] = {
        "peak_polished_rod_load": Quantity(float(found.peak_polished_rod_load), "force"),
        "minimum_polished_rod_load": Quantity(float(found.minimum_polished_rod_load), "force"),
        "stroke_length": Quantity(float(found.stroke_length), "length"),
        "strokes_per_minute": Quantity(float(found.strokes_per_minute), "pumping_speed"),
        "rod_string": {
            "tensile_strength": Quantity(rods["tensile_strength"], "stress"),
            "service_factor": rods["service_factor"],
            "derating": rods["derating"],
            **_columns(loading),
            "ok": bool(loading.ok),
        },
    }
    torque = None
    if unit is not None:
        balanced_by = "given"
        if counterbalance is None:
            balanced_by = "optimum"
            moment = rodpump.optimum_counterbalance(
                found, unit, phase=phase, structural_unbalance=unbalance
            )
            counterbalance = CrankCounterbalance(max_moment=moment, phase=phase)
        torque = rodpump.torque_analysis(
            found, unit, counterbalance, structural_unbalance=unbalance
        )
        result["torque"] = {
            "counterbalance": balanced_by,
            "max_moment": Quantity(
                float(getattr(counterbalance, "max_moment", math.nan)), "torque"
            ),
            "peak": Quantity(float(torque.peak), "torque"),
            "minimum": Quantity(float(torque.minimum), "torque"),
            "cyclic_load_factor": float(torque.cyclic_load_factor),
        }
        if torque_points is not None:
            chosen = _some(torque_points, len(torque.theta))
            result["torque"]["cycle"] = {
                "crank_angle": Quantity([float(torque.theta[point]) for point in chosen], "angle"),
                **{
                    name: Quantity(
                        [float(getattr(torque, name)[point]) for point in chosen], "torque"
                    )
                    for name in _TORQUE
                },
            }
    if rating is not None:
        check = rodpump.check_pumping_unit(rating, found, torque, geometry=cast("Any", geometry))
        result["pumping_unit"] = {
            "torque_rating": Quantity(float(rating.torque_rating), "torque"),
            "structure_capacity": Quantity(float(rating.structure_capacity), "force"),
            "max_stroke": Quantity(float(rating.max_stroke), "length"),
            **_quantities(check),
            "ok": bool(check.ok),
        }
    return result


_OF_A_DIAGNOSIS: Final[Mapping[str, str | None]] = MappingProxyType(
    {
        "discharge_pressure": "pressure",
        "wellhead_pressure": "pressure",
        "damping_factor": None,
        "damping_coefficient": "damping_coefficient",
    }
)
"""The kind of quantity of each number that the diagnosis of a card is asked with."""


def rod_pump_diagnose(
    rods: RodString,
    card: SurfaceCard,
    *,
    discharge_pressure: float,
    wellhead_pressure: float | None = None,
    damping_factor: float | None = None,
    damping_coefficient: float | None = None,
    method: str | None = None,
    card_points: int | None = None,
) -> Answer:
    """The pump card that a measured surface card gives through a rod string.

    :func:`rodlift.rodpump.diagnose` of the card, with the position harmonics that it
    takes by itself.

    Parameters
    ----------
    rods
        The rod string of the well.
    card
        The measured card: the position and the load of the polished rod over one
        cycle, equally spaced in time, and the pumping speed.
    discharge_pressure
        Pressure in the tubing at the pump, Pa (absolute).
    wellhead_pressure
        Tubing-head pressure, Pa (absolute). Without it, one standard atmosphere.
    damping_factor
        Gibbs' dimensionless damping factor. Without it, the default of the diagnosis.
        One of the two, or neither.
    damping_coefficient
        Damping coefficient, 1/s, in place of ``damping_factor``.
    method
        A method of the kind ``pump_card``. Without it, the default of the diagnosis.
    card_points
        How many points of the cycle the result has as the pump card, 2 at least.
        Without it, the result has no card.

    Returns
    -------
    Answer
        The result has ``plunger_travel``, the travel of the plunger relative to the
        ground; ``peak_pump_load`` and ``minimum_pump_load``, the largest and the
        smallest load on the bottom rod in the cycle; ``damping_coefficient``, the one
        used; ``polished_rod_power`` and ``pump_power``; and ``points``, how many points
        the card has. With ``card_points``, ``card`` has the position of the plunger and
        the load on the bottom rod at that many of them, evenly by their order, the
        first and the last among them. The travel is also under ``pump_stroke``, its
        name up to rodlift 1.1 (``FORMER_KEYS``).

    Raises
    ------
    InvalidInputError
        If ``rods`` is not a rod string or ``card`` not a measured card, if ``method``
        is not a method of its kind, if ``damping_factor`` and ``damping_coefficient``
        are both given, if ``card_points`` is not a whole number of 2 at least, or if
        :func:`~rodlift.rodpump.diagnose` refuses a value.
    """
    require_instance("rods", rods, RodString)
    require_instance("card", card, SurfaceCard)
    chosen_method = _named(method, _PUMP_CARD, "pump_card")
    if card_points is not None:
        card_points = require_count("card_points", card_points, minimum=2)
    if damping_factor is not None and damping_coefficient is not None:
        msg = "give damping_factor or damping_coefficient: one of the two, not both"
        raise InvalidInputError(msg)
    given = _those_given(
        discharge_pressure=discharge_pressure,
        wellhead_pressure=wellhead_pressure,
        damping_factor=damping_factor,
        damping_coefficient=damping_coefficient,
    )
    with collect() as said:
        found = rodpump.diagnose(
            rods,
            card.position,
            card.load,
            strokes_per_minute=card.strokes_per_minute,
            method=cast("Any", chosen_method),  # a name of its kind
            **given,
        )
    travel = Quantity(float(found.plunger_travel), "length")
    result: dict[str, Any] = {
        "plunger_travel": travel,
        "pump_stroke": travel,  # its former name: FORMER_KEYS
        "peak_pump_load": Quantity(float(np.max(found.pump_load)), "force"),
        "minimum_pump_load": Quantity(float(np.min(found.pump_load)), "force"),
        "damping_coefficient": Quantity(float(found.damping_coefficient), "damping_coefficient"),
        "polished_rod_power": Quantity(float(found.polished_rod_power), "power"),
        "pump_power": Quantity(float(found.pump_power), "power"),
        "points": len(found.pump_load),
    }
    if card_points is not None:
        chosen = _some(card_points, len(found.pump_load))
        result["card"] = {
            "pump_position": Quantity(
                [float(found.pump_position[point]) for point in chosen], "length"
            ),
            "pump_load": Quantity([float(found.pump_load[point]) for point in chosen], "force"),
        }
    return Answer(
        "diagnose",
        result,
        inputs=_asked(_OF_A_DIAGNOSIS, given),
        methods={"pump_card": chosen_method},
        warnings=distinct(said),
    )


def pumping_unit_kinematics(unit: PumpingUnit, *, cycle_points: int | None = None) -> Answer:
    """The stroke of a pumping unit and, over one turn of its crank, its motion.

    The members of :class:`~rodlift.rodpump.PumpingUnit`, at its constant crank speed.

    Parameters
    ----------
    unit
        The pumping unit: its geometry, its API Spec 11E dimensions and its speed.
    cycle_points
        How many crank angles the result has as its cycle, 2 at least: equally spaced
        over one turn, from the bottom of the stroke and back to it. Without it, the
        result has no cycle.

    Returns
    -------
    Answer
        The result has ``stroke_length``; ``period``, the time of one cycle;
        ``upstroke_angle``, the turn of the crank during the upstroke; and
        ``bottom_crank_angle`` and ``top_crank_angle``, the API crank angles at the two
        ends of the stroke. With ``cycle_points``, ``cycle`` has ``crank_angle``, from
        the bottom of the stroke in the direction of rotation; ``api_crank_angle``, the
        same angles in the convention of API Spec 11E; and the ``position`` of the
        polished rod above the bottom of its stroke, its ``velocity`` and the
        ``torque_factor`` at each.

    Raises
    ------
    InvalidInputError
        If ``unit`` is not a pumping unit, or ``cycle_points`` not a whole number of 2
        at least.
    """
    require_instance("unit", unit, PumpingUnit)
    if cycle_points is not None:
        cycle_points = require_count("cycle_points", cycle_points, minimum=2)
    result: dict[str, Any] = {
        "stroke_length": Quantity(float(unit.stroke_length), "length"),
        "period": Quantity(float(unit.period), "time"),
        "upstroke_angle": Quantity(float(unit.upstroke_angle), "angle"),
        "bottom_crank_angle": Quantity(float(unit.bottom_crank_angle), "angle"),
        "top_crank_angle": Quantity(float(unit.top_crank_angle), "angle"),
    }
    if cycle_points is not None:
        angle = np.linspace(0.0, 2.0 * math.pi, cycle_points)
        result["cycle"] = {
            "crank_angle": Quantity(angle.tolist(), "angle"),
            "api_crank_angle": Quantity(np.asarray(unit.api_crank_angle(angle)).tolist(), "angle"),
            "position": Quantity(np.asarray(unit.position(angle)).tolist(), "length"),
            "velocity": Quantity(np.asarray(unit.velocity(angle)).tolist(), "velocity"),
            "torque_factor": Quantity(np.asarray(unit.torque_factor(angle)).tolist(), "length"),
        }
    return Answer("unit", result)


def _one_of(what: str, name: object, names: Mapping[str, object] | tuple[str, ...]) -> str:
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
    if name in KINDS[kind].developed_for:
        described["developed_for"] = KINDS[kind].developed_for[name]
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
        used without a warning (:func:`rodlift.flow.correlation_limits`), and the
        inflow relationships what each is for.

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
        if not entry.are_classes:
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
