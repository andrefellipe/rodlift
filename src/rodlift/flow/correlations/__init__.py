"""Registry of multiphase pressure-gradient correlations.

Every correlation is a function ``f(state: FlowState) -> GradientResult``. Use
:func:`get_correlation` or :func:`rodlift.flow.pressure_gradient` to select one by name,
:func:`available_correlations` to list the implemented ones, and
:func:`correlation_limits` for the pipe inclinations in which each one is used without a
warning.

References
----------
.. [BrillBeggs1991] Brill, J.P. and Beggs, H.D. (1991). *Two-Phase Flow in Pipes*,
   6th ed. University of Tulsa.
"""

from __future__ import annotations

import dataclasses
import importlib
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Final, Literal, TypeAlias, get_args

import numpy as np

from rodlift._echo import short
from rodlift._kinds import of_kind
from rodlift._validate import ANGLE_SLACK, _one_number, require_number
from rodlift.exceptions import InvalidInputError
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = [
    "CorrelationFunction",
    "CorrelationLimits",
    "CorrelationMethod",
    "CorrelationName",
    "available_correlations",
    "correlation_limits",
    "get_correlation",
    "register_correlation",
    "required_inputs",
    "unregister_correlation",
]

CorrelationFunction = Callable[[FlowState], GradientResult]
"""A flow correlation: a function of a :class:`FlowState` that returns its
:class:`GradientResult`, as :func:`register_correlation` takes it and
:func:`get_correlation` returns it."""

CorrelationName: TypeAlias = Literal[
    "poettmann_carpenter",
    "baxendell_thomas",
    "fancher_brown",
    "hagedorn_brown",
    "hagedorn_brown_modified",
    "beggs_brill",
    "beggs_brill_palmer",
    "orkiszewski",
    "orkiszewski_modified",
    "duns_ros",
    "chierici",
    "aziz_govier_fogarasi",
    "pearson",
    "mukherjee_brill",
    "hasan_kabir",
    "dukler",
    "dukler_eaton",
    "dukler_hughmark",
    "dukler_minami",
    "eaton",
    "lockhart_martinelli",
    "olujic",
    "guzhov",
    "yocum",
    "oliemans",
]
"""Names of the correlations of the package."""

CorrelationMethod: TypeAlias = CorrelationName | str | CorrelationFunction
"""How a correlation is chosen: one of the names of the package, the name that a
correlation of yours was registered under (:func:`register_correlation`), or a function
``f(state: FlowState) -> GradientResult``."""

# name -> (module, function)
_REGISTRY: Final[dict[str, tuple[str, str]]] = {
    "poettmann_carpenter": ("poettmann_carpenter", "poettmann_carpenter"),
    "baxendell_thomas": ("poettmann_carpenter", "baxendell_thomas"),
    "fancher_brown": ("poettmann_carpenter", "fancher_brown"),
    "hagedorn_brown": ("hagedorn_brown", "hagedorn_brown"),
    "hagedorn_brown_modified": ("hagedorn_brown", "hagedorn_brown_modified"),
    "beggs_brill": ("beggs_brill", "beggs_brill"),
    "beggs_brill_palmer": ("beggs_brill", "beggs_brill_palmer"),
    "orkiszewski": ("orkiszewski", "orkiszewski"),
    "orkiszewski_modified": ("orkiszewski", "orkiszewski_modified"),
    "duns_ros": ("duns_ros", "duns_ros"),
    "chierici": ("chierici", "chierici"),
    "aziz_govier_fogarasi": ("aziz_govier_fogarasi", "aziz_govier_fogarasi"),
    "pearson": ("pearson", "pearson"),
    "mukherjee_brill": ("mukherjee_brill", "mukherjee_brill"),
    "hasan_kabir": ("hasan_kabir", "hasan_kabir"),
    "dukler": ("dukler", "dukler"),
    "dukler_eaton": ("dukler", "dukler_eaton"),
    "dukler_hughmark": ("dukler", "dukler_hughmark"),
    "dukler_minami": ("dukler", "dukler_minami"),
    "eaton": ("eaton", "eaton"),
    "lockhart_martinelli": ("lockhart_martinelli", "lockhart_martinelli"),
    "olujic": ("olujic", "olujic"),
    "guzhov": ("guzhov", "guzhov"),
    "yocum": ("yocum", "yocum"),
    "oliemans": ("oliemans", "oliemans"),
}

# What each correlation needs of the optional fields of a FlowState, next to the list of
# the correlations: a name that is not here needs none of them.
_REQUIRED_INPUTS: Final[Mapping[str, tuple[str, ...]]] = MappingProxyType(
    {
        # The band of its friction chart is chosen by the producing gas-liquid ratio.
        "fancher_brown": ("gas_liquid_ratio",),
        # The speed of sound in the gas, for the limit of accelerated flow.
        "olujic": ("temperature", "z", "gas_sg"),
    }
)
_END_STATE_METHODS: Final = frozenset(
    {"dukler", "dukler_eaton", "dukler_hughmark", "dukler_minami", "eaton"}
)
"""Correlations whose acceleration term is computed from the states at both segment ends."""
_HOW_TO_GIVE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "temperature": "temperature, K",
        "z": "z, the compressibility factor of the gas (rodlift.pvt.z_factor)",
        "gas_sg": "gas_sg, the specific gravity of the free gas (air = 1)",
        "gas_liquid_ratio": (
            "gas_liquid_ratio, the producing gas-liquid ratio in m³/m³ at standard conditions"
        ),
        "liquid_sg_standard": (
            "liquid_sg_standard, the specific gravity of the stock-tank liquid (water = 1)"
        ),
    }
)


@dataclass(frozen=True, slots=True)
class CorrelationLimits:
    """Conditions in which a correlation is used without a warning.

    Attributes
    ----------
    inclination
        Lowest and highest pipe inclination, rad from the horizontal in the direction of
        flow (``+π/2`` is vertical upward flow, ``−π/2`` vertical downward flow).
    developed_for
        The flow that the method was developed for, in a few words.
    """

    inclination: tuple[float, float] = field(metadata=of_kind("angle"))
    developed_for: str

    def covers_inclination(self, inclination: float) -> bool:
        """Whether a pipe inclination, rad in the direction of flow, is inside the range."""
        if type(inclination) is not float:
            inclination = require_number("inclination", inclination, finite=False)
        low, high = self.inclination
        return low - ANGLE_SLACK <= inclination <= high + ANGLE_SLACK


_DEG: Final = math.pi / 180.0
# Upward flow within 45° of the vertical: the methods made from tests in vertical pipes
# and wells. [BrillBeggs1991]_ (p. 5-3) take them to directional wells with the vertical
# distance in the elevation term, on the assumption that the holdup does not depend on
# the inclination, and find them very unlikely to apply to a well that is 64° from the
# vertical on average, where "horizontal correlations" are the more reasonable choice.
# None of them can be used for downward flow (p. 3-80).
_WELLS: Final = CorrelationLimits((45.0 * _DEG, 90.0 * _DEG), "upward flow in vertical wells")
_DEVIATED_WELLS: Final = CorrelationLimits(
    (45.0 * _DEG, 90.0 * _DEG), "upward flow in vertical and deviated wells"
)
_INCLINED_UPWARD: Final = CorrelationLimits(
    (0.0, 90.0 * _DEG), "upward flow in inclined and vertical pipes"
)
_ANY: Final = CorrelationLimits((-90.0 * _DEG, 90.0 * _DEG), "flow at any inclination")
# Level and rising pipes within 45° of the horizontal: the methods made from tests in
# horizontal pipes. They "can be used for pipelines with small deviations from
# horizontal", but "to achieve any reasonable accuracy, pressure recovery in the
# downhill sections must be ignored" ([BrillBeggs1991]_, p. 5-12): the holdup of
# horizontal flow does not apply to descending flow (p. 5-32).
_PIPELINES: Final = CorrelationLimits((0.0, 45.0 * _DEG), "horizontal flow in pipelines")
# Guzhov et al. tested pipes within 9° of the horizontal (p. 5-19). Their holdup for
# descending pipes is not implemented.
_SLIGHTLY_INCLINED: Final = CorrelationLimits(
    (0.0, 9.0 * _DEG), "pipelines within 9° of the horizontal"
)

_LIMITS: Final[dict[str, CorrelationLimits]] = {
    "poettmann_carpenter": _WELLS,
    "baxendell_thomas": _WELLS,
    "fancher_brown": _WELLS,
    "hagedorn_brown": _WELLS,
    "hagedorn_brown_modified": _WELLS,
    "beggs_brill": _ANY,
    "beggs_brill_palmer": _ANY,
    "orkiszewski": _WELLS,
    "orkiszewski_modified": _WELLS,
    "duns_ros": _WELLS,
    "chierici": _WELLS,
    "aziz_govier_fogarasi": _WELLS,
    "pearson": _INCLINED_UPWARD,
    "mukherjee_brill": _ANY,
    "hasan_kabir": _DEVIATED_WELLS,
    "dukler": _PIPELINES,
    "dukler_eaton": _PIPELINES,
    "dukler_hughmark": _PIPELINES,
    "dukler_minami": _PIPELINES,
    "eaton": _PIPELINES,
    "lockhart_martinelli": _PIPELINES,
    "olujic": _PIPELINES,
    "guzhov": _SLIGHTLY_INCLINED,
    "yocum": _PIPELINES,
    "oliemans": _PIPELINES,
}


@dataclass(frozen=True, slots=True)
class _Entry:
    """A correlation with what the package knows of it (internal)."""

    name: str
    function: CorrelationFunction
    limits: CorrelationLimits
    required_inputs: tuple[str, ...]
    segment_ends: bool
    outside: str  # what to say of it outside its inclinations
    builtin: bool

    def inclination_message(self, inclination: float) -> str | None:
        """What to say at a pipe inclination, or None inside the range.

        The text is the same for every inclination outside the range, so that a traverse
        says it once.
        """
        return None if self.limits.covers_inclination(inclination) else self.outside

    def check(self, state: FlowState) -> None:
        """Refuse a state that lacks what the correlation needs, by name."""
        _check_state(self.name, self.required_inputs, state, segment_ends=self.segment_ends)

    def evaluate(self, state: FlowState) -> GradientResult:
        """The gradient of a two-phase state.

        A correlation of the package checks the state itself (it can be called on its
        own); one of the user's is checked here, and so is what it returns.
        """
        if self.builtin:
            return self.function(state)
        self.check(state)
        result: object = self.function(state)  # of the user's: checked, whatever its type
        if not isinstance(result, GradientResult):
            msg = (
                f"the correlation {self.name} returned {type(result).__name__}, not a "
                "rodlift.flow.GradientResult"
            )
            raise InvalidInputError(msg)
        return self._checked(result)

    def _checked(self, result: GradientResult) -> GradientResult:
        """The result of a function of the user's, if a correlation could return it.

        Finite numbers, a friction loss that is not negative and a holdup from 0 to 1,
        as those of the package give; a number of NumPy is returned as a ``float``, and
        a boolean of NumPy as a ``bool``.
        """
        friction, elevation, acceleration, holdup = (
            self._number(result, field) for field in _RESULT_NUMBERS
        )
        if friction < 0.0:
            msg = (
                f"the correlation {self.name} returned a friction of {friction!r} Pa/m: "
                "friction is a loss of pressure in the direction of flow, not negative"
            )
            raise InvalidInputError(msg)
        if not 0.0 <= holdup <= 1.0:
            msg = (
                f"the correlation {self.name} returned a holdup of {holdup!r}: the holdup is "
                "the fraction of the pipe that the liquid fills, from 0 to 1"
            )
            raise InvalidInputError(msg)
        regime: object = result.regime
        if not isinstance(regime, FlowRegime):
            msg = (
                f"the correlation {self.name} returned a regime of {regime!r}: a "
                "GradientResult holds a rodlift.flow.FlowRegime"
            )
            raise InvalidInputError(msg)
        critical: object = result.critical_flow
        if not isinstance(critical, (bool, np.bool_)):
            msg = (
                f"the correlation {self.name} returned a critical_flow of {critical!r}: a "
                "GradientResult holds True or False"
            )
            raise InvalidInputError(msg)
        if type(critical) is not bool or any(
            type(getattr(result, field)) is not float for field in _RESULT_NUMBERS
        ):
            result = dataclasses.replace(
                result,
                friction=friction,
                elevation=elevation,
                acceleration=acceleration,
                holdup=holdup,
                critical_flow=bool(critical),
            )
        return result

    def _number(self, result: GradientResult, field: str) -> float:
        """A number of the result as a ``float``, refused unless it is one and finite."""
        given: object = getattr(result, field)
        if type(given) is float:
            number = given
        else:
            try:
                number = _one_number(field, given)
            except InvalidInputError:
                number = math.nan
        if not math.isfinite(number):
            unit = "" if field == "holdup" else " Pa/m"
            article = "an" if field[0] in "aeiou" else "a"
            msg = (
                f"the correlation {self.name} returned {article} {field} of {given!r}{unit}: a "
                "GradientResult holds one finite number in each of friction, elevation, "
                "acceleration and holdup"
            )
            raise InvalidInputError(msg)
        return number


# The numbers of a GradientResult, checked when a function of the user's returns one.
_RESULT_NUMBERS: Final = ("friction", "elevation", "acceleration", "holdup")


def _outside_text(name: str, limits: CorrelationLimits) -> str:
    low, high = (math.degrees(angle) for angle in limits.inclination)
    return (
        f"{name} was developed for {limits.developed_for} and is used here outside its "
        f"range of pipe inclinations, {low:g}° to {high:g}° from the horizontal in the "
        "direction of flow"
    )


# The correlations that a program registered, by name, and the entries of the package's
# own, made when first asked for (their modules are imported on demand).
_REGISTERED: Final[dict[str, _Entry]] = {}
_BUILTIN: Final[dict[str, _Entry]] = {}


def _valid_names() -> str:
    return ", ".join([*_REGISTRY, *_REGISTERED])


def _builtin(name: str) -> _Entry:
    entry = _BUILTIN.get(name)
    if entry is None:
        module_name, func_name = _REGISTRY[name]
        module = importlib.import_module(f"{__name__}.{module_name}")
        limits = _LIMITS[name]
        entry = _BUILTIN[name] = _Entry(
            name,
            getattr(module, func_name),
            limits,
            _REQUIRED_INPUTS.get(name, ()),
            name in _END_STATE_METHODS,
            _outside_text(name, limits),
            builtin=True,
        )
    return entry


def _entry(method: CorrelationMethod) -> _Entry:
    """The correlation that ``method`` names, or is (internal)."""
    if isinstance(method, str):
        if method in _REGISTRY:
            return _builtin(method)
        if method in _REGISTERED:
            return _REGISTERED[method]
        msg = f"unknown correlation {short(method)}; valid: {_valid_names()}"
        raise InvalidInputError(msg)
    given: object = method  # checked at run time, whatever its type
    if not callable(given):
        msg = (
            "method must be the name of a correlation or a function of a FlowState, got "
            f"{type(method).__name__}"
        )
        raise InvalidInputError(msg)
    for entry in _REGISTERED.values():
        if entry.function is method:
            return entry
    name = getattr(method, "__name__", None)
    if name in _REGISTRY and _builtin(name).function is method:
        return _builtin(name)
    # A function that was not registered: used at any inclination, with a complete state.
    label = name if isinstance(name, str) else type(method).__name__
    return _Entry(label, method, _ANY, (), False, "", builtin=False)


def _check_state(
    name: str, required: tuple[str, ...], state: FlowState, *, segment_ends: bool
) -> None:
    """Refuse a state that lacks what the correlation ``name`` needs, by name."""
    missing = [field for field in required if getattr(state, field) is None]
    if missing:
        msg = (
            f"{name} needs {' and '.join(missing)} of the FlowState, not given (None). "
            f"Build the state with {'; '.join(_HOW_TO_GIVE[field] for field in missing)}. "
            "pressure_traverse builds complete states from a BlackOil."
        )
        raise InvalidInputError(msg)
    if segment_ends:
        has_end = state.upstream is not None or state.downstream is not None
        if has_end != (state.segment_length is not None):
            msg = (
                f"the acceleration term of {name} is computed across a segment: give "
                "segment_length together with upstream or downstream (the states at its "
                "ends), or none of the three for an acceleration term of zero"
            )
            raise InvalidInputError(msg)


def _check_inputs(name: str, state: FlowState) -> None:
    """Refuse a state that lacks what the correlation ``name`` of the package needs.

    Called once for every evaluation of a correlation in two-phase flow, before the
    correlation itself: no correlation checks its own optional inputs.
    """
    _check_state(
        name, _REQUIRED_INPUTS.get(name, ()), state, segment_ends=name in _END_STATE_METHODS
    )


def register_correlation(
    name: str,
    function: CorrelationFunction,
    *,
    inclination: tuple[float, float] = (-math.pi / 2, math.pi / 2),
    developed_for: str = "flow at any inclination",
    required_inputs: Sequence[str] = (),
    segment_ends: bool = False,
    replace: bool = False,
) -> None:
    """Register a pressure-gradient correlation of your own under a name.

    The name is then accepted wherever a correlation is chosen: ``method=`` of
    :func:`rodlift.flow.pressure_gradient`, of
    :func:`rodlift.traverse.pressure_traverse`, of :func:`rodlift.nodal.tubing_outflow`
    and of :func:`rodlift.rodpump.discharge_pressure`, and ``tubing_correlation`` of
    :class:`rodlift.rodpump.SimulationOptions`. A function can also be passed there as
    it is, without a name: it is then used at any inclination and with whatever the
    state holds.

    The function is called for two-phase states only: a state of one phase, or nearly
    so, goes to :func:`rodlift.flow.single_phase_gradient`, as for every correlation.
    The registry belongs to the running program: register at start-up, in the process
    that computes.

    Parameters
    ----------
    name
        Name of the correlation: letters, digits and underscores. Not one of the
        package's own.
    function
        ``f(state: FlowState) -> GradientResult``: the friction, elevation and
        acceleration components of the pressure loss per unit length in the direction of
        flow (Pa/m), the liquid holdup and the flow regime, from a state in SI units.
        What it returns is checked at every call: finite numbers, a friction that is not
        negative and a holdup from 0 to 1. A function has one name, which it brings when
        it is passed itself as ``method=``: one that is registered already, or one of the
        package's, is refused here. To use it with other limits, register a wrapper,
        such as ``lambda state: f(state)``.
    inclination
        Lowest and highest pipe inclination in which the correlation is used without a
        :class:`~rodlift.exceptions.CorrelationRangeWarning`, rad from the horizontal in
        the direction of flow. Default: every inclination.
    developed_for
        The flow that the method was developed for, in a few words: part of that
        warning.
    required_inputs
        Tuple or list of the optional fields of :class:`~rodlift.flow.FlowState` that the
        function reads (``"temperature"``, ``"z"``, ``"gas_sg"``, ``"gas_liquid_ratio"``,
        ``"liquid_sg_standard"``): a state without one of them is refused by name before
        the function is called.
    segment_ends
        Whether the function reads ``upstream``, ``downstream`` and ``segment_length``
        of the state. A traverse then gives it the states at the two ends of every
        segment.
    replace
        Register over a name that was registered before. Without it, a name that is
        taken is refused.

    Raises
    ------
    InvalidInputError
        If the name is not an identifier, is one of the package's own, or is taken; if
        ``function`` is not callable, or has a name already; if the range of
        inclinations is not two angles from −π/2 to π/2, lowest first; if
        ``required_inputs`` is not a tuple or a list of the names above (a single name is
        a tuple of one, ``("temperature",)``); if ``developed_for`` is not text; or if
        ``segment_ends`` or ``replace`` is not True or False.

    Examples
    --------
    A homogeneous model with no slip between the phases and no friction:

    >>> import math
    >>> from rodlift.flow import (
    ...     FlowState, GradientResult, pressure_gradient, register_correlation,
    ...     unregister_correlation,
    ... )
    >>> def no_slip(state: FlowState) -> GradientResult:
    ...     elevation = state.rho_ns * 9.80665 * math.sin(state.inclination)
    ...     return GradientResult(
    ...         friction=0.0, elevation=elevation, acceleration=0.0,
    ...         holdup=state.no_slip_holdup,
    ...     )
    >>> register_correlation("no_slip", no_slip)
    >>> state = FlowState(vsl=1.0, vsg=2.0, rho_l=850.0, rho_g=60.0, mu_l=2e-3,
    ...                   mu_g=1.5e-5, sigma=0.025, diameter=0.0762, pressure=8e6)
    >>> round(pressure_gradient(state, method="no_slip").total)  # Pa/m
    3171
    >>> round(pressure_gradient(state, method=no_slip).total)  # the function itself
    3171
    >>> unregister_correlation("no_slip")
    """
    if not (isinstance(name, str) and name.isidentifier()):
        msg = f"the name of a correlation is letters, digits and underscores, got {short(name)}"
        raise InvalidInputError(msg)
    if name in _REGISTRY:
        msg = f"{name} is a correlation of rodlift: register yours under another name"
        raise InvalidInputError(msg)
    if name in _REGISTERED and not replace:
        msg = f"a correlation is already registered as {name!r}: pass replace=True to replace it"
        raise InvalidInputError(msg)
    given: object = function  # checked at run time, whatever its type
    if not callable(given):
        msg = f"function must be callable, got {type(function).__name__}"
        raise InvalidInputError(msg)
    _refuse_a_second_name(name, function)
    angles = tuple(inclination) if isinstance(inclination, (tuple, list)) else ()
    if len(angles) != 2:
        msg = f"inclination must be a lowest and a highest angle, got {short(inclination)}"
        raise InvalidInputError(msg)
    low, high = (require_number("inclination", angle, finite=False) for angle in angles)
    if not -math.pi / 2 - ANGLE_SLACK <= low <= high <= math.pi / 2 + ANGLE_SLACK:
        msg = (
            "inclination must be a lowest and a highest angle within [-pi/2, pi/2] rad, "
            f"got {short(inclination)}"
        )
        raise InvalidInputError(msg)
    names: object = required_inputs  # checked at run time, whatever its type
    if not isinstance(names, (tuple, list)):
        msg = (
            "required_inputs must be a tuple or a list of the names of fields, such as "
            f"('temperature',), got {short(required_inputs)}"
        )
        raise InvalidInputError(msg)
    required = tuple(names)
    unknown = [field for field in required if field not in _HOW_TO_GIVE]
    if unknown:
        msg = f"required_inputs must be among {', '.join(_HOW_TO_GIVE)}; got {short(unknown)[1:-1]}"
        raise InvalidInputError(msg)
    text: object = developed_for
    if not isinstance(text, str):
        msg = f"developed_for must be text, a few words on the flow, got {short(developed_for)}"
        raise InvalidInputError(msg)
    flags: tuple[tuple[str, object], ...] = (("segment_ends", segment_ends), ("replace", replace))
    for flag, value in flags:
        if not isinstance(value, (bool, np.bool_)):
            msg = f"{flag} must be True or False, got {short(value)}"
            raise InvalidInputError(msg)
    limits = CorrelationLimits((low, high), developed_for)
    _REGISTERED[name] = _Entry(
        name,
        function,
        limits,
        required,
        bool(segment_ends),
        _outside_text(name, limits),
        builtin=False,
    )


def _refuse_a_second_name(name: str, function: CorrelationFunction) -> None:
    """Refuse a function that has a name already, of the user's or of the package.

    A function passed itself as ``method=`` is found by identity, with the limits of its
    name, so it has one name.
    """
    label = getattr(function, "__name__", type(function).__name__)
    wrapper = f"register a wrapper, such as lambda state: {label}(state)"
    for entry in _REGISTERED.values():
        if entry.function is function and entry.name != name:
            msg = (
                f"{label} is registered as {entry.name!r} already, and passed itself as "
                f"method= it is that correlation, with its limits: for a second name, "
                f"{wrapper}"
            )
            raise InvalidInputError(msg)
    if label in _REGISTRY and _builtin(label).function is function:
        msg = (
            f"{label} is the correlation {label!r} of rodlift: choose it by that name, or "
            f"for other limits {wrapper}"
        )
        raise InvalidInputError(msg)


def unregister_correlation(name: str) -> None:
    """Remove a correlation that :func:`register_correlation` registered.

    Parameters
    ----------
    name
        The name it was registered under.

    Raises
    ------
    InvalidInputError
        If no correlation of yours is registered under that name (those of the package
        cannot be removed).
    """
    if name not in _REGISTERED:
        msg = f"no correlation was registered as {short(name)}"
        raise InvalidInputError(msg)
    del _REGISTERED[name]


def required_inputs(name: str) -> tuple[str, ...]:
    """Optional fields of :class:`~rodlift.flow.FlowState` that a correlation needs.

    Every correlation needs the fields of a state that have no default. A few need more:
    this function names them. :func:`~rodlift.traverse.pressure_traverse` builds complete
    states; the list matters for a state built by hand.

    Parameters
    ----------
    name
        Correlation name; see :func:`available_correlations`.

    Returns
    -------
    tuple of str
        Names of the fields, empty for most correlations.

    Raises
    ------
    InvalidInputError
        If the name is unknown (the message lists the valid names).

    Examples
    --------
    >>> from rodlift.flow import required_inputs
    >>> required_inputs("olujic")
    ('temperature', 'z', 'gas_sg')
    >>> required_inputs("beggs_brill")
    ()
    """
    return _entry(name).required_inputs


def correlation_limits(name: str) -> CorrelationLimits:
    """Pipe inclinations in which the correlation ``name`` is used without a warning.

    Each method was developed from tests at some inclinations: vertical pipes and wells,
    horizontal pipes, or pipes at many angles. Outside the range given here
    :func:`rodlift.flow.pressure_gradient` and
    :func:`rodlift.traverse.pressure_traverse` still compute the gradient, with a
    :class:`~rodlift.exceptions.CorrelationRangeWarning`.

    The ranges are a convention of this package, built on what [BrillBeggs1991]_ report:

    * the methods made for vertical wells are used in upward flow within 45° of the
      vertical. In a deviated well their holdup is that of a vertical pipe;
    * the methods made for horizontal pipelines are used in level and rising pipes
      within 45° of the horizontal, with a hydrostatic term from their holdup. In a
      descending pipe that holdup does not apply, and the pressure that the descent
      gives back is overestimated;
    * Beggs & Brill (both variants) and Mukherjee & Brill were made from tests at every
      inclination, upward and downward.

    Parameters
    ----------
    name
        Correlation name, one of :func:`available_correlations`.

    Returns
    -------
    CorrelationLimits
        The range of inclinations, rad from the horizontal in the direction of flow,
        and what the method was developed for.

    Raises
    ------
    InvalidInputError
        If the name is unknown (the message lists the valid names).

    Examples
    --------
    >>> import math
    >>> from rodlift.flow import correlation_limits
    >>> limits = correlation_limits("hagedorn_brown")
    >>> [round(math.degrees(angle)) for angle in limits.inclination]
    [45, 90]
    >>> limits.developed_for
    'upward flow in vertical wells'
    >>> limits.covers_inclination(-math.pi / 2)  # an injection well
    False
    """
    return _entry(name).limits


def get_correlation(name: str) -> CorrelationFunction:
    """Return the correlation function registered under ``name``.

    Parameters
    ----------
    name
        Correlation name, one of :func:`available_correlations`.

    Returns
    -------
    CorrelationFunction
        Function ``f(state: FlowState) -> GradientResult`` giving the pressure-gradient
        components (Pa/m), liquid holdup and flow regime at the local flow conditions.

    Raises
    ------
    InvalidInputError
        If the name is unknown (the message lists the valid names).
    """
    return _entry(name).function


def available_correlations() -> list[str]:
    """Names of all correlations.

    Those of the package, in the order of the documentation, then those that the program
    registered (:func:`register_correlation`).

    Returns
    -------
    list of str
        The names accepted by :func:`get_correlation` and by the ``method`` argument of
        :func:`rodlift.flow.pressure_gradient`.
    """
    return [*get_args(CorrelationName), *_REGISTERED]
