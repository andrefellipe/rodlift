"""Single-phase friction factors.

References
----------
.. [Colebrook1939] Colebrook, C.F. (1939). "Turbulent flow in pipes, with particular
   reference to the transition region between the smooth and rough pipe laws."
   *J. Inst. Civil Eng.*, 11(4), 133-156.
.. [DunsRos1963] Duns, H. Jr. and Ros, N.C.J. (1963). "Vertical flow of gas and liquid
   mixtures in wells." *Proc. 6th World Petroleum Congress*, Frankfurt, 451-465.
.. [DrewKooMcAdams1932] Drew, T.B., Koo, E.C. and McAdams, W.H. (1932). "The friction
   factor for clean round pipes." *Trans. AIChE*, 28, 56-72.
"""

from __future__ import annotations

import math
import warnings
from typing import Final

from rodlift.exceptions import ConvergenceWarning

__all__ = ["fanning_friction_factor", "moody_friction_factor", "smooth_pipe_fanning"]

_ROUGH_LIMIT: Final = 0.05


def _colebrook(re: float, ed: float) -> float:
    """Moody friction factor from Colebrook's equation (Newton on x = 1/sqrt(f))."""
    a = ed / 3.7
    b = 2.51 / re
    x = -2.0 * math.log10(a + 1.0e-12)
    for _ in range(100):
        y = x + 2.0 * math.log10(a + b * x)
        dy = 1.0 + 2.0 * b / (math.log(10.0) * (a + b * x))
        step = y / dy
        x -= step
        if abs(step) <= 1.0e-13 * abs(x):
            return 1.0 / x**2
    warnings.warn("Colebrook iteration did not converge", ConvergenceWarning, stacklevel=3)
    return 1.0 / x**2


def moody_friction_factor(
    reynolds: float, relative_roughness: float = 0.0, *, laminar_limit: float = 2100.0
) -> float:
    """Moody (Darcy-Weisbach) friction factor.

    * ``Re <= laminar_limit``: ``f = 64/Re``.
    * ``ε/D < 0.05``: Colebrook's equation [Colebrook1939]_, solved to machine precision.
    * ``ε/D >= 0.05``: Duns & Ros' extension for very rough walls [DunsRos1963]_,
      ``f = 4[1/(4 log₁₀(0.27 ε/D))² + 0.067 (ε/D)^1.73]``.

    Parameters
    ----------
    reynolds
        Reynolds number (> 0).
    relative_roughness
        Relative roughness ε/D (≥ 0).
    laminar_limit
        Reynolds number below which the flow is treated as laminar.
    """
    if reynolds <= 0:
        msg = "Reynolds number must be positive"
        raise ValueError(msg)
    if relative_roughness < 0:
        msg = "relative roughness must be non-negative"
        raise ValueError(msg)
    if reynolds <= laminar_limit:
        return 64.0 / reynolds
    if relative_roughness < _ROUGH_LIMIT:
        return _colebrook(reynolds, relative_roughness)
    ed = relative_roughness
    return float(4.0 * (1.0 / (4.0 * math.log10(0.27 * ed)) ** 2 + 0.067 * ed**1.73))


def fanning_friction_factor(
    reynolds: float, relative_roughness: float = 0.0, *, laminar_limit: float = 2300.0
) -> float:
    """Fanning friction factor, one quarter of :func:`moody_friction_factor`."""
    return moody_friction_factor(reynolds, relative_roughness, laminar_limit=laminar_limit) / 4


def smooth_pipe_fanning(reynolds: float, *, laminar_limit: float = 2300.0) -> float:
    """Fanning friction factor for smooth pipe, Drew, Koo & McAdams [DrewKooMcAdams1932]_.

    ``f = 0.0014 + 0.125 Re^-0.32`` in turbulent flow, ``16/Re`` in laminar flow.
    """
    if reynolds <= 0:
        msg = "Reynolds number must be positive"
        raise ValueError(msg)
    if reynolds <= laminar_limit:
        return 16.0 / reynolds
    return float(0.0014 + 0.125 * reynolds**-0.32)
