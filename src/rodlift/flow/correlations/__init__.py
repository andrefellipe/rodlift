"""Registry of multiphase pressure-gradient correlations.

Every correlation is a function ``f(state: FlowState) -> GradientResult``. Use
:func:`get_correlation` or :func:`rodlift.flow.pressure_gradient` to select one by name,
and :func:`available_correlations` to list the implemented ones.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from typing import Final, Literal, TypeAlias, get_args

from rodlift.exceptions import InvalidInputError
from rodlift.flow.state import FlowState, GradientResult

__all__ = [
    "CorrelationFunction",
    "CorrelationName",
    "available_correlations",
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
