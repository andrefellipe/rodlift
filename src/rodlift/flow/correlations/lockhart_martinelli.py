"""Lockhart & Martinelli (1949) two-phase friction multiplier for horizontal pipes.

The friction gradient is the superficial-liquid gradient times the two-phase
multiplier ``φ_L²(X)``, where ``X = sqrt((dp/dL)_L / (dp/dL)_g)`` is the Martinelli
parameter. The superficial single-phase gradients use the Moody friction factor at the
pipe's relative roughness. Each phase is classified as viscous (``Re <= 1000``) or
turbulent [BrillBeggs1991]_, and ``φ_L`` is taken from the curve-fits of DeGance &
Atherton to the four Lockhart-Martinelli curves (viscous-viscous, viscous-turbulent,
turbulent-viscous, turbulent-turbulent).

Holdup from the Lockhart & Martinelli curve (:func:`rodlift.flow.holdup.lockhart_martinelli`).
The method has no acceleration term. It was developed for horizontal pipes; the
elevation term is added from the slip mixture density, which is only meaningful for
small inclinations. No flow regime is identified.

References
----------
.. [LockhartMartinelli1949] Lockhart, R.W. and Martinelli, R.C. (1949). "Proposed
   correlation of data for isothermal two-phase, two-component flow in pipes."
   *Chem. Eng. Prog.*, 45(1), 39-48.
.. [DeGanceAtherton1970] DeGance, A.E. and Atherton, R.W. (1970). "Chemical
   engineering aspects of two-phase flow. Part 4: Horizontal flow correlations."
   *Chem. Eng.*, 77 (July 13, 1970), 95-103.
.. [BrillBeggs1991] Brill, J.P. and Beggs, H.D. (1991). *Two-Phase Flow in Pipes*,
   6th ed. University of Tulsa.
"""

from __future__ import annotations

import math
import warnings
from typing import Final

from rodlift.exceptions import CorrelationRangeWarning
from rodlift.flow._field import FieldGradient, to_field, to_result
from rodlift.flow.correlations._common import two_phase
from rodlift.flow.correlations.dukler import holdup_elevation
from rodlift.flow.holdup import FIELD_METHODS, martinelli_parameter
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["lockhart_martinelli"]

_RE_VISCOUS: Final = 1000.0
# ln(φ_L) = Σ c_k (ln X)^k for (liquid, gas) = (viscous|turbulent, viscous|turbulent)
_PHI_COEF: Final[dict[tuple[bool, bool], tuple[float, ...]]] = {
    (False, False): (0.97995, -0.42951, 0.09563, -0.00547, 0.00142, 0.00011),
    (False, True): (1.23807, -0.46844, 0.07189, -0.00444, -0.00070, 0.00012),
    (True, False): (1.24907, -0.44314, 0.06680, -0.00521, -0.00057, 0.00012),
    (True, True): (1.44065, -0.50445, 0.06212, -0.00106, -0.00101, 0.00003, 0.00002),
}
# Range of X over which each curve is drawn in the Lockhart & Martinelli chart
# (as reproduced by Brill & Beggs 1991, Fig. 4.7): 0.01-100 for turbulent-turbulent,
# 0.01-10 for the other three. The fits are evaluated within it.
_X_MIN: Final = 0.01
_X_MAX: Final[dict[tuple[bool, bool], float]] = {
    (False, False): 10.0,
    (False, True): 10.0,
    (True, False): 10.0,
    (True, True): 100.0,
}


@two_phase
def lockhart_martinelli(state: FlowState) -> GradientResult:
    """Lockhart & Martinelli method [LockhartMartinelli1949]_.

    See the module description. ``dp/dL = φ_L²(X) (dp/dL)_L``.

    Warns
    -----
    CorrelationRangeWarning
        If X lies outside the range of the published curve (0.01-100 for
        turbulent-turbulent flow, 0.01-10 otherwise); φ_L is then held at its value at
        the end of the curve.
    """
    s = to_field(state)
    hl = FIELD_METHODS["lockhart_martinelli"](s)
    x, dp_l, re_l, re_g = martinelli_parameter(s)
    key = (re_l > _RE_VISCOUS, re_g > _RE_VISCOUS)
    x_chart = min(max(x, _X_MIN), _X_MAX[key])
    if x_chart != x:
        warnings.warn(
            f"Martinelli parameter X = {x:.4g} is outside the Lockhart & Martinelli chart; "
            "using the end of the curve",
            CorrelationRangeWarning,
            stacklevel=2,
        )
    y = math.log(x_chart)
    coef = _PHI_COEF[key]
    phi_l2 = math.exp(2.0 * sum(c * y**k for k, c in enumerate(coef)))
    friction = phi_l2 * dp_l / 144.0
    elevation = holdup_elevation(s, hl)
    return to_result(FieldGradient(friction, elevation, 0.0, hl, FlowRegime.UNKNOWN))
