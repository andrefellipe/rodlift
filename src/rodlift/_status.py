"""The status names of the results of rodlift, and what a result does with its status."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final, Protocol

from rodlift.exceptions import InvalidInputError, StatusError


class _HasStatus(Protocol):
    @property
    def status(self) -> str: ...


MEANINGS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "ok": "the calculation succeeded",
        # A pressure traverse.
        "below_atmospheric": (
            "the pressure would fall below atmospheric before the end of the pipe"
        ),
        "out_of_correlation_domain": (
            "the correlation or the fluid model cannot be evaluated at conditions that the "
            "calculation reaches"
        ),
        "critical_flow": "the flow is at or beyond critical (choked) flow",
        # Any iteration.
        "not_converged": "an iteration ended without reaching its tolerance",
        # The operating point of a flowing well.
        "no_flow": "the well does not flow",
        "inflow_above_outflow": (
            "the inflow curve lies above the outflow curve at the maximum rate of the inflow, "
            "which the well produces once it flows"
        ),
        "outflow_undefined": (
            "the outflow curve ends while it is still below the inflow curve, or has a value "
            "at no rate"
        ),
        "discontinuous": "one curve jumps past the other, so that they do not meet",
        # A rod pump and the operating point of a pumped well.
        "pump_tagging": ("the plunger reaches the standing valve: the pump lacks valve spacing"),
        "not_pumping": "no fluid goes through the valves of the pump",
        "pumped_off": (
            "the pump could lift more than the reservoir supplies at the lowest intake "
            "pressure allowed"
        ),
        "flowing": "the well flows through the pump, which the simulator does not model",
        # No longer returned; removed in 1.0.
        "plunger_not_converged": "no longer returned",
        "under_resolved": "no longer returned",
    }
)
"""Every status name that a result of rodlift can have, with what it means in one line.

A name means the same in every result that uses it. The documentation of each result says
what the status means there and which of its values have no meaning (NaN) with it.
"""


def require_status(result: _HasStatus, statuses: tuple[str, ...]) -> None:
    """Refuse a ``result`` whose status is not one of ``statuses``.

    :class:`~rodlift.exceptions.InvalidInputError` is raised. For the ``__post_init__``
    of a result, so that one made by hand or with :func:`dataclasses.replace` has a
    status whose meaning is known.
    """
    if result.status not in statuses:
        msg = (
            f"{type(result).__name__} has no status {result.status!r}; its statuses are "
            f"{', '.join(map(repr, statuses))}"
        )
        raise InvalidInputError(msg)


def raise_for_status(result: _HasStatus) -> None:
    """Raise :class:`~rodlift.exceptions.StatusError` unless the status is ``"ok"``."""
    status = result.status
    if status != "ok":
        msg = f"{type(result).__name__} has the status {status!r}: {MEANINGS[status]}"
        raise StatusError(msg, status=status)
