"""Dukler, Wicks & Cleveland (1964) constant-slip method for horizontal pipes.

The friction loss follows Dukler's similarity analysis (Case II, constant slip); the
liquid holdup can come from Dukler's own chart or from the Eaton, Hughmark or
Minami & Brill correlations (:mod:`rodlift.flow.holdup`). The acceleration loss is the
change in momentum flux of the two phases between the segment ends.

Friction (Case II, constant slip) [Dukler1964b]_:
``dp/dL = 2 f_tp ρ_k v_m² / (g_c d)`` with
``ρ_k = ρ_L λ_L²/H_L + ρ_g (1-λ_L)²/(1-H_L)``,
``f_tp = f_o [1 + y / (1.281 - 0.478 y + 0.444 y² - 0.094 y³ + 0.00843 y⁴)]``,
``y = -ln λ_L``, and ``f_o`` the smooth-pipe Fanning factor
``0.0014 + 0.125 Re_k^-0.32`` (Eq. 27; :func:`rodlift.flow.friction.smooth_pipe_fanning`)
at ``Re_k = d v_m ρ_k / μ_ns``. For laminar ``Re_k`` the function uses ``16/Re``, a
modelling choice: the paper gives Eq. 27 only.

Acceleration: ``Δ[ρ_g v_sg²/(1-H_L) + ρ_L v_sL²/H_L] / (g_c ΔL)`` between
``state.upstream`` and ``state.downstream`` over ``state.segment_length``, with the
holdup at each end from the same holdup correlation. A missing end is replaced by
the mid-segment state (over half the length); without either end or a segment
length the acceleration term is zero.

The method was developed for horizontal pipes. The elevation term is added from
the slip mixture density, ``(ρ_L H_L + ρ_g (1-H_L)) g sin θ``, which is only
meaningful for small inclinations. No flow regime is identified.

References
----------
.. [Dukler1964a] Dukler, A.E., Wicks, M. and Cleveland, R.G. (1964). "Frictional
   pressure drop in two-phase flow: A. A comparison of existing correlations for
   pressure loss and holdup." *AIChE J.*, 10(1), 38-43.
.. [Dukler1964b] Dukler, A.E., Wicks, M. and Cleveland, R.G. (1964). "Frictional
   pressure drop in two-phase flow: B. An approach through similarity analysis."
   *AIChE J.*, 10(1), 44-51.
.. [BrillMukherjee1999] Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in
   Wells*. SPE Monograph Vol. 17, Richardson, TX.
"""

from __future__ import annotations

import math

from rodlift import units
from rodlift._report import once
from rodlift.exceptions import CorrelationDomainError
from rodlift.flow._field import (
    GC,
    RE_FIELD,
    FieldGradient,
    FieldState,
    is_two_phase,
    to_field,
    to_result,
)
from rodlift.flow.correlations._common import two_phase
from rodlift.flow.friction import smooth_pipe_fanning
from rodlift.flow.holdup import _FIELD_METHODS
from rodlift.flow.state import FlowRegime, FlowState, GradientResult

__all__ = ["dukler", "dukler_eaton", "dukler_hughmark", "dukler_minami"]


def _segment_ends(state: FlowState) -> tuple[FieldState, FieldState, float] | None:
    """Upstream and downstream end states (field units) and segment length, ft (internal).

    A missing end is replaced by the mid-segment state over half the segment length.
    Returns ``None`` when the state has no segment (neither a length nor an end): the
    acceleration term is then zero. A state with a length and no end, or the reverse,
    was refused before it got here (:func:`rodlift.flow.correlations._check_inputs`).
    """
    length = state.segment_length
    up, down = state.upstream, state.downstream
    if length is None or (up is None and down is None):
        return None
    if up is None or down is None:
        length /= 2.0
    up_f = to_field(state if up is None else up)
    down_f = to_field(state if down is None else down)
    return up_f, down_f, length / units.FT


def _holdup_elevation(s: FieldState, hl: float) -> float:
    """Hydrostatic gradient, psi/ft, from the slip mixture density (internal)."""
    return (s.rho_l * hl + s.rho_g * (1.0 - hl)) * math.sin(s.theta) / 144.0


def _two_phase_holdup(s: FieldState, method: str) -> float:
    """Holdup from the named correlation; a domain error if it leaves a single phase.

    The slip density and the momentum flux divide by ``H_L`` and ``1 - H_L``.
    """
    hl = _FIELD_METHODS[method](s)
    if not 0.0 < hl < 1.0:
        msg = (
            f"Dukler method cannot be evaluated: the {method} holdup correlation gives "
            f"H_L = {hl:.3g} (no-slip holdup {s.lam:.3g}), a single phase"
        )
        raise CorrelationDomainError(msg)
    return hl


def _momentum_flux(s: FieldState, method: str) -> float:
    """``ρ_g v_sg²/(1-H_L) + ρ_L v_sL²/H_L``, lbm/(ft s²).

    At a single-phase segment end (e.g. above the bubble point) the phases move together,
    and the flux is the no-slip value ``G v_m``.
    """
    if not is_two_phase(s.lam):
        return (s.rho_l * s.vsl + s.rho_g * s.vsg) * s.vm
    hl = _two_phase_holdup(s, method)
    return s.rho_g * s.vsg**2 / (1.0 - hl) + s.rho_l * s.vsl**2 / hl


def _acceleration(state: FlowState, method: str) -> float:
    """Dukler's acceleration gradient, psi/ft (zero without segment-end states)."""
    ends = _segment_ends(state)
    if ends is None:
        return 0.0
    up, down, length = ends
    return (_momentum_flux(down, method) - _momentum_flux(up, method)) / (144.0 * GC * length)


@once  # the holdup is read at the state and at the two ends of its segment
def _dukler(state: FlowState, method: str) -> GradientResult:
    s = to_field(state)
    lam = s.lam
    hl = _two_phase_holdup(s, method)

    # Two-phase / single-phase friction-factor ratio (Case II)
    y = -math.log(lam)
    ratio = 1.0 + y / (1.281 - 0.478 * y + 0.444 * y**2 - 0.094 * y**3 + 0.00843 * y**4)

    rho_k = s.rho_l * lam**2 / hl + s.rho_g * (1.0 - lam) ** 2 / (1.0 - hl)
    re = RE_FIELD * s.d * s.vm * rho_k / s.mu_ns
    f_tp = ratio * smooth_pipe_fanning(re)
    friction = 2.0 * f_tp * s.vm**2 * rho_k / (GC * s.d * 144.0)

    elevation = _holdup_elevation(s, hl)
    accel = _acceleration(state, method)
    return to_result(FieldGradient(friction, elevation, accel, hl, FlowRegime.UNKNOWN))


@two_phase
def dukler(state: FlowState) -> GradientResult:
    """Dukler et al. Case II friction [Dukler1964b]_ with the Dukler holdup chart.

    The chart (see :func:`rodlift.flow.holdup.dukler`) comes from the later pipeline
    design work, as reproduced by Brill & Beggs (1991); the 1964 paper itself pairs Case
    II with Hughmark's holdup, which is :func:`dukler_hughmark`.

    See the module description for the friction and acceleration terms. Holdup:
    :func:`rodlift.flow.holdup.dukler`.

    Raises
    ------
    CorrelationDomainError
        If the holdup correlation gives 0 or 1 at the state or at a segment end that is
        not single phase (the slip density divides by ``H_L`` and ``1 − H_L``).

    Warns
    -----
    CorrelationRangeWarning
        If the flow is beyond an end of Dukler's holdup chart, at the state or at an end of
        its segment (see :func:`rodlift.flow.holdup.dukler`).
    """
    return _dukler(state, "dukler")


@two_phase
def dukler_eaton(state: FlowState) -> GradientResult:
    """Dukler et al. friction with the Eaton et al. holdup [Dukler1964b]_.

    See the module description for the friction and acceleration terms. Holdup:
    :func:`rodlift.flow.holdup.eaton`.

    Raises
    ------
    CorrelationDomainError
        If the holdup correlation gives 0 or 1 at the state or at a segment end that is
        not single phase (the slip density divides by ``H_L`` and ``1 − H_L``).

    Warns
    -----
    CorrelationRangeWarning
        If the flow is beyond an end of Eaton's holdup chart, at the state or at an end of
        its segment (see :func:`rodlift.flow.holdup.eaton`).
    """
    return _dukler(state, "eaton")


@two_phase
def dukler_hughmark(state: FlowState) -> GradientResult:
    """Dukler et al. friction with Hughmark's holdup [Dukler1964b]_.

    See the module description for the friction and acceleration terms. Holdup:
    :func:`rodlift.flow.holdup.hughmark`.

    Raises
    ------
    CorrelationDomainError
        If the holdup correlation gives 0 or 1 at the state or at a segment end that is
        not single phase (the slip density divides by ``H_L`` and ``1 − H_L``).

    Warns
    -----
    CorrelationRangeWarning
        If the flow is beyond an end of Hughmark's curve, at the state or at an end of
        its segment (see :func:`rodlift.flow.holdup.hughmark`).
    """
    return _dukler(state, "hughmark")


@two_phase
def dukler_minami(state: FlowState) -> GradientResult:
    """Dukler et al. friction with the Minami & Brill holdup [Dukler1964b]_.

    See the module description for the friction and acceleration terms. Holdup:
    :func:`rodlift.flow.holdup.minami_brill`.

    Raises
    ------
    CorrelationDomainError
        If the holdup correlation gives 0 or 1 at the state or at a segment end that is
        not single phase (the slip density divides by ``H_L`` and ``1 − H_L``).

    Warns
    -----
    CorrelationRangeWarning
        If the gas velocity number is below 1.85, the lowest of the data of the holdup.
        Next to the liquid end of a slow flow the holdup is then so close to 1 that the
        gas term of ``ρ_k`` takes over, and the friction is several times that of the
        liquid alone.
    """
    return _dukler(state, "minami_brill")
