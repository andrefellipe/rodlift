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
from rodlift._report import report
from rodlift.exceptions import CorrelationRangeWarning
from rodlift.flow._field import GC, RE_FIELD, FieldGradient, FieldState, to_field, to_result
from rodlift.flow.correlations._common import two_phase
from rodlift.flow.friction import moody_friction_factor
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["yocum"]

# Two-phase (Moody) friction factor versus the square of the mixture Froude number,
# for 8-in. and 6-in. lines, digitised from Yocum's Fig. 7 (the curves end near 60).
_DIAMETERS_IN: Final = (8.0, 6.0)
_FROUDE: Final = (
    0.02, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 15.0, 20.0,
    30.0, 40.0, 50.0, 60.0,
)  # fmt: skip
_F_8IN: Final = (
    0.66, 0.0276, 0.0198, 0.0168, 0.0159, 0.0156, 0.0156, 0.0159, 0.0169, 0.0179, 0.0191,
    0.0204, 0.0213, 0.0219, 0.0253, 0.0269, 0.0286, 0.0295, 0.0297, 0.0299,
)  # fmt: skip
_F_6IN: Final = (
    2.83, 0.0555, 0.0369, 0.0275, 0.0230, 0.0204, 0.0196, 0.0189, 0.0188, 0.0192, 0.0197,
    0.0204, 0.0213, 0.0219, 0.0253, 0.0269, 0.0286, 0.0295, 0.0297, 0.0299,
)  # fmt: skip
_FROUDE_REYNOLDS: Final = 4.0
"""Froude number squared above which the friction factor is Reynolds-number controlled."""
_LOG_FROUDE: Final = tuple(math.log10(x) for x in _FROUDE)
_LOG_F: Final = (tuple(math.log10(x) for x in _F_8IN), tuple(math.log10(x) for x in _F_6IN))
_BELOW_CHART: Final = (
    "Yocum's friction chart starts at a Froude number squared of 0.02 (Fig. 7 of the paper), "
    "and that of this flow is lower: the lines of the chart are extended, and the friction "
    "that they give falls little or not at all as the flow slows"
)


def _yocum(s: FieldState) -> FieldGradient:
    if s.froude >= _FROUDE_REYNOLDS:
        # Eq. 9: Reynolds number of the total mass flux with the liquid viscosity.
        f = moody_friction_factor(RE_FIELD * s.rho_ns * s.vm * s.d / s.mu_l, s.ed)
    else:
        if s.froude < _FROUDE[0]:
            # The same text for every state, so that a traverse says it once.
            report(_BELOW_CHART, CorrelationRangeWarning)
        curve = 6.0 if s.d * 12.0 <= 6.0 else 8.0
        log_froude = math.log10(s.froude)
        log_f = float(interp2(curve, log_froude, _DIAMETERS_IN, _LOG_FROUDE, _LOG_F))
        f = 10.0**log_f
    friction = f * s.rho_ns * s.vm**2 / (2.0 * GC * s.d) / 144.0
    elevation = s.rho_ns * math.sin(s.theta) / 144.0
    return FieldGradient(friction, elevation, 0.0, s.lam, FlowRegime.UNKNOWN)


@two_phase
def yocum(state: FlowState) -> GradientResult:
    """Yocum (1973) correlation [Yocum1973]_.

    Homogeneous (no-slip) model with friction ``f ρ_n v_m²/(2d)`` (Eq. 7). The Moody
    friction factor depends on the square of the mixture Froude number
    ``N_f² = v_m²/(g d)``:

    * below 4 (Froude-controlled and transition regions) it is read, in log-log
      coordinates, from the author's chart (Fig. 7), which has curves for 6-in. and 8-in.
      lines only: the 6-in. curve is used for ``d <= 6 in.`` and the 8-in. curve above;
    * from 4 up the Froude number "no longer influences the friction factor" and the
      Colebrook factor (Eq. 8A) is used with the Reynolds number of the total mass flux
      and the liquid viscosity, ``d G_m/μ_L`` (Eq. 9), and the pipe roughness.

    The correlation predicts neither holdup nor flow pattern: the no-slip holdup is
    reported, the elevation term uses the no-slip density and acceleration is neglected.

    Warns
    -----
    CorrelationRangeWarning
        If the square of the Froude number is below 0.02, where the lines of the chart
        start: they are extended as straight lines in log-log coordinates, the friction
        factor rises as the flow slows, and the friction gradient that results falls
        little (the 8-in. line) or not at all (the 6-in. line) with the velocity.
    """
    return to_result(_yocum(to_field(state)))
