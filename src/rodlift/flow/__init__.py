"""Multiphase gas-liquid flow in pipes.

:class:`FlowState` describes the local flow conditions; each correlation turns it into
a :class:`GradientResult` (friction, elevation and acceleration components of the
pressure loss per unit length, plus liquid holdup and flow regime).

Examples
--------
>>> from rodlift.flow import FlowState, pressure_gradient
>>> state = FlowState(vsl=1.0, vsg=2.0, rho_l=850.0, rho_g=60.0, mu_l=2e-3,
...                   mu_g=1.5e-5, sigma=0.025, diameter=0.0762, pressure=8e6)
>>> g = pressure_gradient(state, method="beggs_brill")
>>> round(g.total)  # Pa/m
4622
"""

import math

from rodlift._report import report
from rodlift.exceptions import CorrelationRangeWarning, RodliftError
from rodlift.flow import friction, holdup, oil_water, patterns
from rodlift.flow._field import is_two_phase
from rodlift.flow.correlations import (
    CorrelationFunction,
    CorrelationLimits,
    CorrelationMethod,
    CorrelationName,
    _Entry,
    _entry,
    available_correlations,
    correlation_limits,
    get_correlation,
    register_correlation,
    required_inputs,
    unregister_correlation,
)
from rodlift.flow.single_phase import single_phase_gradient
from rodlift.flow.state import FlowRegime, FlowState, GradientResult, _no_number

__all__ = [
    "CorrelationLimits",
    "CorrelationMethod",
    "CorrelationName",
    "FlowRegime",
    "FlowState",
    "GradientResult",
    "available_correlations",
    "correlation_limits",
    "friction",
    "get_correlation",
    "holdup",
    "oil_water",
    "patterns",
    "pressure_gradient",
    "register_correlation",
    "required_inputs",
    "single_phase_gradient",
    "unregister_correlation",
]


def pressure_gradient(
    state: FlowState, *, method: CorrelationMethod = "beggs_brill"
) -> GradientResult:
    """Pressure gradient with the named correlation.

    When the no-slip liquid holdup is at least 0.999 or at most 0.001, the flow is
    that of the liquid alone, or of the gas with the liquid that it carries without
    slip (:func:`single_phase_gradient`), regardless of ``method``.

    Each correlation was developed for some pipe inclinations
    (:func:`correlation_limits`): vertical wells, horizontal pipelines, or any angle.
    Outside them the gradient is still computed, with a warning.

    Parameters
    ----------
    state
        Local flow conditions.
    method
        Correlation name (see :func:`available_correlations`), or a function
        ``f(state) -> GradientResult`` of your own (see :func:`register_correlation`).

    Returns
    -------
    GradientResult
        Friction, elevation and acceleration components of the pressure loss per unit
        length in the flow direction (Pa/m), liquid holdup and flow regime. Its
        ``critical_flow`` flag is True when the acceleration term was computed with
        the kinetic-energy group at its cap (flow at or beyond critical): the gradient
        is then not a prediction of the correlation, and
        :func:`rodlift.traverse.pressure_traverse` stops there.

    Raises
    ------
    InvalidInputError
        If ``method`` is not a registered correlation.
    CorrelationDomainError
        If the correlation cannot be evaluated at these conditions (see the
        correlation's own documentation).

    Warns
    -----
    CorrelationRangeWarning
        If the pipe inclination of a two-phase flow is outside the range that the
        correlation is used in (:func:`correlation_limits`): a method made for upward
        flow in wells in a descending or nearly level pipe, or a method made for
        horizontal pipelines in a descending or steep one. The text is the same for
        every such inclination. The correlation itself also warns where the flow is
        beyond the charts or the data that it was built from, as ``hagedorn_brown`` and
        ``yocum`` do in a slow flow: see its own documentation.
    ConvergenceWarning
        If an iteration of the correlation does not settle, such as the holdup of
        Hughmark in ``dukler_hughmark`` or the friction factor of Colebrook.

    Examples
    --------
    Upward vertical flow of oil and gas in a 76.2 mm pipe at 8 MPa:

    >>> from rodlift.flow import FlowState, pressure_gradient
    >>> state = FlowState(vsl=1.0, vsg=2.0, rho_l=850.0, rho_g=60.0, mu_l=2e-3,
    ...                   mu_g=1.5e-5, sigma=0.025, diameter=0.0762, pressure=8e6)
    >>> g = pressure_gradient(state, method="beggs_brill")
    >>> round(float(g.total))  # Pa/m
    4622
    >>> round(float(g.holdup), 3)
    0.457
    >>> g.regime.name
    'SLUG'
    """
    result, outside = _gradient(state, _entry(method))
    if outside is not None:
        report(outside, CorrelationRangeWarning)
    return result


def _gradient(state: FlowState, correlation: _Entry) -> tuple[GradientResult, str | None]:
    """Gradient, and what to say when the pipe inclination is outside the method's range.

    For :func:`pressure_gradient`, which warns, and for the march of a traverse, which
    says it once for the whole pipe. The correlation was looked up before, so that an
    unknown name is refused even for one phase.
    """
    if not is_two_phase(state.no_slip_holdup):
        return _with_a_number(
            single_phase_gradient, state, "the pressure gradient of one phase"
        ), None
    if correlation.builtin:
        result = _with_a_number(correlation.evaluate, state, correlation.name)
    else:  # what a function of the user's raises is theirs
        result = correlation.evaluate(state)
    return result, correlation.inclination_message(state.inclination)


def _with_a_number(function: CorrelationFunction, state: FlowState, name: str) -> GradientResult:
    """The gradient of a method of the package; a domain error where its arithmetic fails.

    The methods compute with the floats of Python, which raise on an overflow of a power, a
    division by zero and the logarithm of zero, and give infinity for that of a product. A
    state far from any pipe does that, and it is one at which the method has no value.
    """
    try:
        result = function(state)
    except RodliftError:
        raise
    except (ArithmeticError, ValueError) as error:
        raise _no_number(name, state) from error
    if not math.isfinite(result.friction + result.elevation + result.acceleration):
        raise _no_number(name, state)
    return result
