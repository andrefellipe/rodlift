"""Lockhart & Martinelli (1949) two-phase friction multiplier for horizontal pipes.

The friction gradient is the superficial-liquid gradient times the two-phase
multiplier ``φ_L²(X)``, where ``X = sqrt((dp/dL)_L / (dp/dL)_g)`` is the Martinelli
parameter. The superficial single-phase gradients use the Moody friction factor at the
pipe's relative roughness. Each phase is classified as viscous (``Re <= 1000``) or
turbulent [BrillBeggs1991]_, and ``φ_L`` is taken from the curve-fits of DeGance &
Atherton to the four Lockhart-Martinelli curves (viscous-viscous, viscous-turbulent,
turbulent-viscous, turbulent-turbulent), over the range of the chart, ``X`` from 0.01
to 100.

The fourth-order coefficient of the viscous-viscous fit is −0.00142, negative as in
the other three fits. With +0.00142, which rodlift had up to version 0.4.0, the fit
agrees with the chart near ``X = 1`` only: it gives 377 at ``X = 0.01`` and 3.9 at
``X = 100``, where the chart ([BrillBeggs1991]_, Fig. 4.7) has about 105 and 1.1 and
the negative sign gives 105 and 1.09. A multiplier cannot rise again as its own phase
is left alone in the pipe, as that one did. (DeGance & Atherton's article was not
available to see which sign it prints.)

Beyond the chart the multiplier is continued with the form that Chisholm
[Chisholm1967]_ derived for these curves, ``φ_L² = 1 + C/X + 1/X²``, with the constant
``C`` that makes it meet the fit at the end of the chart (18 to 30 at ``X = 100``, 10
to 66 at ``X = 0.01``; Chisholm's own constants for the whole curves are 5 to 20). The
friction gradient is then ``(dp/dL)_L + C sqrt[(dp/dL)_L (dp/dL)_g] + (dp/dL)_g``,
which is that of the liquid alone as the gas vanishes and that of the gas alone as the
liquid vanishes. Held at its value at the end of the chart, the multiplier would leave
the friction gradient 1.2 to 1.3 times that of the liquid alone at the bubble point,
and would let it vanish with the liquid at the other end, where it is that of the gas.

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
.. [Chisholm1967] Chisholm, D. (1967). "A theoretical basis for the Lockhart-Martinelli
   correlation for two-phase flow." *Int. J. Heat Mass Transfer*, 10(12), 1767-1778.
   Not available to us; the form and its constants (5, 10, 12 and 20 for the four
   curves) as reproduced in the open literature.
.. [BrillBeggs1991] Brill, J.P. and Beggs, H.D. (1991). *Two-Phase Flow in Pipes*,
   6th ed. University of Tulsa.
"""

from __future__ import annotations

import math
from typing import Final

from rodlift._report import report_reading
from rodlift.exceptions import CorrelationRangeWarning
from rodlift.flow._field import FieldGradient, to_field, to_result
from rodlift.flow.correlations._common import two_phase
from rodlift.flow.correlations.dukler import _holdup_elevation
from rodlift.flow.holdup import _FIELD_METHODS, _superficial_gradients
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["lockhart_martinelli"]

_RE_VISCOUS: Final = 1000.0
# ln(φ_L) = Σ c_k (ln X)^k for (liquid, gas) = (viscous|turbulent, viscous|turbulent)
_PHI_COEF: Final[dict[tuple[bool, bool], tuple[float, ...]]] = {
    (False, False): (0.97995, -0.42951, 0.09563, -0.00547, -0.00142, 0.00011),
    (False, True): (1.23807, -0.46844, 0.07189, -0.00444, -0.00070, 0.00012),
    (True, False): (1.24907, -0.44314, 0.06680, -0.00521, -0.00057, 0.00012),
    (True, True): (1.44065, -0.50445, 0.06212, -0.00106, -0.00101, 0.00003, 0.00002),
}
# Range of X over which the four curves are drawn in the Lockhart & Martinelli chart
# (as reproduced by Brill & Beggs 1991, Fig. 4.7); above about 20 they run together. The
# fits are evaluated within it.
_X_MIN: Final = 0.01
_X_MAX: Final = 100.0


def _phi_l2(curve: tuple[bool, bool], x: float) -> float:
    """φ_L² of one of the four curves, inside the chart."""
    y = math.log(x)
    return math.exp(2.0 * sum(c * y**k for k, c in enumerate(_PHI_COEF[curve])))


def _chisholm_constant(curve: tuple[bool, bool], x_end: float) -> float:
    """``C`` of ``φ_L² = 1 + C/X + 1/X²`` that meets the fit at an end of the chart."""
    return (_phi_l2(curve, x_end) - 1.0) * x_end - 1.0 / x_end


@two_phase
def lockhart_martinelli(state: FlowState) -> GradientResult:
    """Lockhart & Martinelli method [LockhartMartinelli1949]_.

    See the module description. ``dp/dL = φ_L²(X) (dp/dL)_L``.

    Warns
    -----
    CorrelationRangeWarning
        If X lies outside the range of the published curves, 0.01 to 100. The
        multiplier is then continued from the end of the curve towards 1 (see the
        module description), so that the friction gradient tends to that of the phase
        that is left.
    """
    s = to_field(state)
    hl = _FIELD_METHODS["lockhart_martinelli"](s)
    dp_l, dp_g, re_l, re_g = _superficial_gradients(s)
    x = math.sqrt(dp_l / dp_g)
    curve = (re_l > _RE_VISCOUS, re_g > _RE_VISCOUS)
    if _X_MIN <= x <= _X_MAX:
        friction = _phi_l2(curve, x) * dp_l
    else:
        side = "above" if x > _X_MAX else "below"
        report_reading(
            f"Martinelli parameter X = {{:.4g}} is {side} the Lockhart & Martinelli chart "
            "(0.01 to 100); the multiplier is continued from the end of the curve towards 1",
            CorrelationRangeWarning,
            x,
        )
        # φ_L² (dp/dL)_L with φ_L² = 1 + C/X + 1/X², which is the same at both ends.
        c = _chisholm_constant(curve, _X_MAX if x > _X_MAX else _X_MIN)
        friction = dp_l + c * math.sqrt(dp_l * dp_g) + dp_g
    friction /= 144.0
    elevation = _holdup_elevation(s, hl)
    return to_result(FieldGradient(friction, elevation, 0.0, hl, FlowRegime.UNKNOWN))
