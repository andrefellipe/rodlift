"""Yocum friction-factor correlation for two-phase flow in pipelines.

References
----------
.. [Yocum1973] Yocum, B.T. (1973). "Offshore riser slug flow avoidance: mathematical
   models for design and optimization." SPE 4312, SPE European Meeting, London.
"""

from __future__ import annotations

import math
from typing import Final

from rodlift._interp import interp2
from rodlift.flow._field import GC, FieldGradient, FieldState, to_field, to_result
from rodlift.flow.correlations._common import two_phase
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["yocum"]

# Two-phase (Moody) friction factor versus mixture Froude number, for 8-in. and 6-in. lines
_DIAMETERS_IN: Final = (8.0, 6.0)
_FROUDE: Final = (
    0.02, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 20.0, 30.0, 40.0, 50.0, 1000.0,
)  # fmt: skip
_F_8IN: Final = (
    0.65, 0.028, 0.017, 0.016, 0.017, 0.018, 0.019, 0.020, 0.020, 0.021, 0.022, 0.027,
    0.028, 0.029, 0.030, 0.030,
)  # fmt: skip
_F_6IN: Final = (
    3.0, 0.056, 0.028, 0.021, 0.020, 0.019, 0.020, 0.020, 0.020, 0.021, 0.022, 0.027,
    0.028, 0.029, 0.030, 0.030,
)  # fmt: skip
_LOG_FROUDE: Final = tuple(math.log10(x) for x in _FROUDE)
_LOG_F: Final = (tuple(math.log10(x) for x in _F_8IN), tuple(math.log10(x) for x in _F_6IN))


def _yocum(s: FieldState) -> FieldGradient:
    curve = 6.0 if s.d * 12.0 <= 6.0 else 8.0
    log_f = float(interp2(curve, math.log10(s.froude), _DIAMETERS_IN, _LOG_FROUDE, _LOG_F))
    f = 10.0**log_f
    friction = f * s.rho_ns * s.vm**2 / (2.0 * GC * s.d) / 144.0
    elevation = s.rho_ns * math.sin(s.theta) / 144.0
    return FieldGradient(friction, elevation, 0.0, s.lam, FlowRegime.UNKNOWN)


@two_phase
def yocum(state: FlowState) -> GradientResult:
    """Yocum (1973) correlation [Yocum1973]_.

    Homogeneous (no-slip) model whose Moody friction factor is read, in log-log
    coordinates, from a chart against the mixture Froude number ``v_m²/(g d)``. The chart
    has curves for 6-in. and 8-in. lines only: the 6-in. curve is used for
    ``d <= 6 in.`` and the 8-in. curve above. Friction ``f ρ_n v_m²/(2d)``.

    The correlation predicts neither holdup nor flow pattern: the no-slip holdup is
    reported, the elevation term uses the no-slip density and acceleration is neglected.
    """
    return to_result(_yocum(to_field(state)))
