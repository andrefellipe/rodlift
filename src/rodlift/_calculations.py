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
  A pressure traverse says the same thing at each of its steps, and the search of an
  operating point at each of its rates, with the numbers of each: of the reports that
  differ only in their numbers, the first is kept.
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

from rodlift import __version__, nodal, traverse, units
from rodlift._catalogue import CITATIONS, KINDS, Use, default_of, with_what_they_cite
from rodlift._data import listed, nearest, short
from rodlift._kinds import kind_of
from rodlift._report import collect, distinct
from rodlift._results import Result
from rodlift._status import MEANINGS
from rodlift._validate import require_count, require_number
from rodlift.case import FORMAT_VERSION, Case, schema
from rodlift.exceptions import CorrelationDomainError, Diagnostic, InvalidInputError
from rodlift.flow import correlation_limits
from rodlift.pvt import BlackOil
from rodlift.traverse import TemperatureProfile, TraverseResult
from rodlift.traverse.march import _check_rate, _temperature_profile

__all__ = [
    "FIELD_UNITS",
    "Answer",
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


_A_NUMBER: Final = re.compile(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?")


def _once_whatever_the_numbers(reports: Iterable[Diagnostic]) -> tuple[Diagnostic, ...]:
    """The reports without those that repeat an earlier one with other numbers.

    A traverse reads one chart at each of its steps, and the traverses of one search are
    of one well at many rates: each step and each rate says what the others say, with its
    own numbers. These are hundreds of reports that a reader needs once, and the first of
    them is kept, as it was made.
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
    return Answer("inflow", result, inputs=asked, warnings=distinct(said))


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
        methods=_flow_methods(chosen, fluid),
        warnings=distinct(
            [
                *said[:before],
                *_once_whatever_the_numbers([*said[before:], *found.diagnostics]),
            ]
        ),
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
