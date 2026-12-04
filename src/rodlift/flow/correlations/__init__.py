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

import importlib
import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, Literal, TypeAlias, get_args

from rodlift.exceptions import InvalidInputError
from rodlift.flow.state import FlowState, GradientResult

__all__ = [
    "CorrelationFunction",
    "CorrelationLimits",
    "CorrelationName",
    "available_correlations",
    "correlation_limits",
    "get_correlation",
]

CorrelationFunction = Callable[[FlowState], GradientResult]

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
"""Names of the registered correlations."""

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

    inclination: tuple[float, float]
    developed_for: str

    def covers_inclination(self, inclination: float) -> bool:
        """Whether a pipe inclination, rad in the direction of flow, is inside the range."""
        low, high = self.inclination
        return low - _ANGLE_SLACK <= inclination <= high + _ANGLE_SLACK


_ANGLE_SLACK: Final = 1e-9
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
    if name not in _LIMITS:
        msg = f"unknown correlation {name!r}; valid: {', '.join(_REGISTRY)}"
        raise InvalidInputError(msg)
    return _LIMITS[name]


def _outside_text(name: str, limits: CorrelationLimits) -> str:
    low, high = (math.degrees(angle) for angle in limits.inclination)
    return (
        f"{name} was developed for {limits.developed_for} and is used here outside its "
        f"range of pipe inclinations, {low:g}° to {high:g}° from the horizontal in the "
        "direction of flow"
    )


_OUTSIDE: Final = {name: _outside_text(name, limits) for name, limits in _LIMITS.items()}


def _inclination_message(name: str, inclination: float) -> str | None:
    """What to say of a correlation used at a pipe inclination, or None inside its range.

    The text is the same for every inclination outside the range, so that a traverse
    says it once.
    """
    return None if _LIMITS[name].covers_inclination(inclination) else _OUTSIDE[name]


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
    if name not in _REGISTRY:
        msg = f"unknown correlation {name!r}; valid: {', '.join(_REGISTRY)}"
        raise InvalidInputError(msg)
    module_name, func_name = _REGISTRY[name]
    module = importlib.import_module(f"{__name__}.{module_name}")
    func: CorrelationFunction = getattr(module, func_name)
    return func


def available_correlations() -> list[CorrelationName]:
    """Names of all correlations, in the order of the documentation.

    Returns
    -------
    list of str
        The names accepted by :func:`get_correlation` and by the ``method`` argument of
        :func:`rodlift.flow.pressure_gradient`.
    """
    return list(get_args(CorrelationName))
