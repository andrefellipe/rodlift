"""Mechanistic gas-liquid flow-pattern prediction for any pipe inclination.

The map combines the classic mechanistic transition models of the Taitel-Dukler family:

* **Near-horizontal flow** (−10° ≤ θ ≤ 15°): Taitel & Dukler [TaitelDukler1976]_.
  Equilibrium stratified liquid level from the combined momentum balance,
  Kelvin-Helmholtz stratified/non-stratified transition, h_L/D = 0.5 for annular versus
  intermittent flow, wave-generation criterion (sheltering coefficient 0.01) for smooth
  versus wavy stratified flow and the turbulent-fluctuation criterion for dispersed
  bubbles. On downward slopes, as modified by [BarneaShohamTaitel1982a]_: waves also
  when the liquid Froude number u_L/√(g h_L) exceeds 1.5, and h_L/D = 0.35 for annular
  versus intermittent flow.
* **Upward flow** (θ > 15°): Taitel, Barnea & Dukler [TaitelBarneaDukler1980]_ with the
  inclination corrections and the unified dispersed-bubble and annular transitions of
  Barnea [Barnea1986]_, [Barnea1987]_. Bubble flow exists only for θ > 70° and pipes
  larger than the critical diameter; the bubble/slug boundary corresponds to a void
  fraction of 0.25; dispersed bubbles are limited by the maximum packing void fraction
  0.52; annular flow requires the gas core to sustain the film (minimum interfacial shear
  stress, with film bridging at a liquid holdup of 0.24) and v_SG above the
  Taitel-Barnea-Dukler droplet-lifting velocity.
* **Downward flow** (θ < −10°): Barnea, Shoham & Taitel [BarneaShohamTaitel1982a]_
  (inclined: turbulent-breakup dispersed-bubble line, droplet-atomisation
  stratified/annular boundary, liquid Froude number 1.5, h_L/D = 0.35) and
  [BarneaShohamTaitel1982b]_ (vertical, θ ≤ −89.9°: falling-film annular flow up to a
  film holdup of 0.35, dispersed bubbles above the breakup and maximum-packing lines with
  the bubble rise velocity, bubble flow in wide pipes above the void-fraction-0.25 line).
  In inclined downward flow the dispersed-bubble line is also capped by the
  maximum-packing void fraction 0.52 (without the rise velocity), a modelling choice
  taken from the vertical model.

Friction factors are Fanning factors; by default the smooth-pipe correlation of Drew,
Koo & McAdams is used (as in the original models, which use Blasius-type smooth-pipe
laws); ``rough_wall=True`` uses Colebrook with the pipe roughness instead.

References
----------
.. [TaitelDukler1976] Taitel, Y. and Dukler, A.E. (1976). "A model for predicting flow
   regime transitions in horizontal and near horizontal gas-liquid flow." *AIChE J.*,
   22(1), 47-55.
.. [TaitelBarneaDukler1980] Taitel, Y., Barnea, D. and Dukler, A.E. (1980). "Modelling
   flow pattern transitions for steady upward gas-liquid flow in vertical tubes."
   *AIChE J.*, 26(3), 345-354.
.. [BarneaShohamTaitel1982a] Barnea, D., Shoham, O. and Taitel, Y. (1982). "Flow
   pattern transition for downward inclined two phase flow; horizontal to vertical."
   *Chem. Eng. Sci.*, 37(5), 735-740.
.. [BarneaShohamTaitel1982b] Barnea, D., Shoham, O. and Taitel, Y. (1982). "Flow
   pattern transition for vertical downward two phase flow." *Chem. Eng. Sci.*, 37(5),
   741-744.
.. [Barnea1986] Barnea, D. (1986). "Transition from annular flow and from dispersed
   bubble flow - unified models for the whole range of pipe inclinations." *Int. J.
   Multiphase Flow*, 12(5), 733-744.
.. [Barnea1987] Barnea, D. (1987). "A unified model for predicting flow-pattern
   transitions for the whole range of pipe inclinations." *Int. J. Multiphase Flow*,
   13(1), 1-12.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import KW_ONLY, dataclass, field
from typing import Final, NamedTuple

from rodlift._deprecate import FormerIntEnum, keyword_only_fields
from rodlift._kinds import of_kind
from rodlift._results import Result
from rodlift.exceptions import InvalidInputError, RodliftError
from rodlift.flow.friction import fanning_friction_factor, smooth_pipe_fanning
from rodlift.flow.state import FlowState, _no_number

__all__ = [
    "FlowPattern",
    "UpwardTransitions",
    "flow_pattern",
    "stratified_liquid_level",
    "upward_transitions",
]

_G: Final = 9.80665
"""Standard gravity, m/s²."""
_SINGLE_PHASE_LIMIT: Final = 0.001
_MAX_PACKING: Final = 0.52
_BUBBLE_VOID: Final = 0.25
"""Gas void fraction of the bubble/slug boundary."""
_SLUG_HOLDUP: Final = 0.7
"""Liquid holdup of a slug near the annular transition (downward flow: annular below half of it)."""
_FROUDE_WAVY: Final = 1.5
"""Critical liquid Froude number for waves in downward stratified flow."""
_DOWNWARD_HORIZONTAL_LIMIT: Final = -10.0
"""Downward inclination (deg) down to which the near-horizontal model is used."""
_SHELTERING: Final = 0.01


class FlowPattern(FormerIntEnum, since="0.6.0", removal="2.0"):
    """Flow pattern predicted by the mechanistic map.

    The members have no order: the order in which the class lists them means nothing to
    rely on, and ``<``, ``sorted`` and ``max`` of two members raise ``TypeError``. Up to
    0.5.0, when the members were integers, they compared by number. To sort them in the
    order of the class, give its index as the key:

    >>> sorted([FlowPattern.SLUG, FlowPattern.ANNULAR], key=list(FlowPattern).index)
    [<FlowPattern.ANNULAR: 'annular'>, <FlowPattern.SLUG: 'slug'>]
    """

    SINGLE_PHASE = "single_phase"
    """Liquid or gas only (no-slip holdup ≤ 0.001 or ≥ 0.999)."""
    STRATIFIED_SMOOTH = "stratified_smooth"
    STRATIFIED_WAVY = "stratified_wavy"
    ANNULAR = "annular"
    """Annular or annular-mist flow."""
    SLUG = "slug"
    """Slug (intermittent) flow, including elongated bubbles and churn flow."""
    DISPERSED_BUBBLE = "dispersed_bubble"
    BUBBLE = "bubble"


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True)
class UpwardTransitions(Result):
    """Transition boundaries of the upward-flow map at the state's conditions.

    Attributes
    ----------
    vsg_annular
        Superficial gas velocity above which the flow is annular at the state's v_SL,
        m/s (never below ``vsg_annular_min``).
    vsg_annular_min
        Droplet-lifting velocity 3.1 [σ g sinθ (ρ_L − ρ_G)]^¼ / ρ_G^½, m/s.
    vsl_dispersed, vsg_dispersed
        Point where the dispersed-bubble boundary meets the maximum-packing line
        (void fraction 0.52), or the annular boundary if that comes first, m/s.
    vsg_bubble
        Superficial gas velocity of the bubble/slug boundary at the state's v_SL, m/s;
        NaN when bubble flow cannot exist (θ ≤ 70° or pipe too small).
    """

    _: KW_ONLY
    vsg_annular: float = field(metadata=of_kind("velocity"))
    vsg_annular_min: float = field(metadata=of_kind("velocity"))
    vsl_dispersed: float = field(metadata=of_kind("velocity"))
    vsg_dispersed: float = field(metadata=of_kind("velocity"))
    vsg_bubble: float = field(metadata=of_kind("velocity"))


@dataclass(frozen=True, slots=True)
class _Fluid:
    d: float
    eps: float
    rho_l: float
    rho_g: float
    mu_l: float
    mu_g: float
    sigma: float
    theta: float
    rough: bool

    @property
    def drho(self) -> float:
        return self.rho_l - self.rho_g

    @property
    def area(self) -> float:
        return math.pi * self.d**2 / 4.0

    @property
    def degrees(self) -> float:
        return round(math.degrees(self.theta), 9)

    def fanning(self, re: float) -> float:
        if self.rough:
            return fanning_friction_factor(re, self.eps / self.d)
        return smooth_pipe_fanning(re)


def _fluid(state: FlowState, rough_wall: bool) -> _Fluid:
    return _Fluid(
        d=state.diameter,
        eps=state.roughness,
        rho_l=state.rho_l,
        rho_g=state.rho_g,
        mu_l=state.mu_l,
        mu_g=state.mu_g,
        sigma=state.sigma,
        theta=state.inclination,
        rough=rough_wall,
    )


# --------------------------------------------------------------------------- #
# Root finding
# --------------------------------------------------------------------------- #
def _bisect(f: Callable[[float], float], a: float, fa: float, b: float, xtol: float) -> float:
    """Root of ``f`` in the bracket [a, b] (``f(a)`` = ``fa`` and ``f(b)`` of opposite sign)."""
    for _ in range(200):
        m = 0.5 * (a + b)
        if abs(b - a) <= xtol or m in (a, b):
            return m
        fm = f(m)
        if fm == 0.0:
            return m
        if (fm < 0.0) == (fa < 0.0):
            a, fa = m, fm
        else:
            b = m
    return 0.5 * (a + b)  # pragma: no cover


def _increasing_root(f: Callable[[float], float], lo: float, hi: float) -> float:
    """Root of an increasing function with ``f(lo) < 0``; ``hi`` is expanded as needed."""
    flo = f(lo)
    for _ in range(200):
        fhi = f(hi)
        if fhi > 0.0:
            break
        lo, flo = hi, fhi
        hi *= 2.0
    return _bisect(f, lo, flo, hi, 1e-14 * hi)


# --------------------------------------------------------------------------- #
# Dispersed-bubble transition (Barnea 1986)
# --------------------------------------------------------------------------- #
def _db_residual(fl: _Fluid, vm: float, hg: float) -> float:
    """Breakup criterion: d_crit (ρ_L/σ)^0.6 (2 f_m/D)^0.4 v_m^1.2 − (0.725 + 4.15 √α)."""
    c = (
        2.0
        * math.sqrt(0.4 * fl.sigma / (fl.drho * _G))
        * float((fl.rho_l / fl.sigma) ** 0.6)
        * float((2.0 / fl.d) ** 0.4)
    )
    rho_m = fl.rho_l * (1.0 - hg) + fl.rho_g * hg
    mu_m = fl.mu_l * (1.0 - hg) + fl.mu_g * hg
    re = fl.d * rho_m * vm / mu_m
    fm = fl.fanning(re)
    return float(c * fm**0.4 * vm**1.2) - (0.725 + 4.15 * math.sqrt(hg))


def _db_at_void(fl: _Fluid, hg: float) -> tuple[float, float]:
    """(v_SL, v_SG) on the dispersed-bubble boundary at gas void fraction ``hg``."""
    vm = _increasing_root(lambda v: _db_residual(fl, v, hg), 1e-9, 1.0)
    return vm * (1.0 - hg), vm * hg


def _db_vsl(fl: _Fluid, vsg: float) -> float:
    """v_SL on the dispersed-bubble boundary at the given v_SG (0 if none)."""
    if vsg <= 0.0:
        return _db_at_void(fl, 0.0)[0]

    def f(vm: float) -> float:
        return _db_residual(fl, vm, min(vsg / vm, 1.0))

    if f(vsg) >= 0.0:
        return 0.0
    return _increasing_root(f, vsg, 2.0 * vsg + 1.0) - vsg


def _packing_vsl(vsg: float) -> float:
    """v_SL on the maximum-packing line (gas void fraction 0.52)."""
    return vsg / _MAX_PACKING - vsg


# --------------------------------------------------------------------------- #
# Upward flow
# --------------------------------------------------------------------------- #
class _UpPoints(NamedTuple):
    bubble_exists: bool
    vsg3: float
    vsl2: float
    vsg2: float


def _drift_term(fl: _Fluid) -> float:
    """1.15 [g Δρ σ / ρ_L²]^¼ sinθ (bubble/slug boundary at void fraction 0.25)."""
    return float(1.15 * (_G * fl.drho * fl.sigma / fl.rho_l**2) ** 0.25 * math.sin(fl.theta))


def _upward_points(fl: _Fluid) -> _UpPoints:
    d_min = 19.01 * math.sqrt(fl.drho * fl.sigma / (fl.rho_l**2 * _G))
    bubble = fl.degrees > 70.0 and fl.d > d_min
    vsg3 = float(3.1 * (fl.sigma * _G * math.sin(fl.theta) * fl.drho) ** 0.25) / math.sqrt(fl.rho_g)
    vsl2, vsg2 = _db_at_void(fl, _MAX_PACKING)
    if vsg2 >= vsg3:
        vsg2 = vsg3
        vsl2 = _db_vsl(fl, vsg3)
    return _UpPoints(bubble, vsg3, vsl2, vsg2)


def _annular_vsg(fl: _Fluid, vsl: float, vsg_min: float) -> float:
    """Minimum v_SG for annular flow: minimum interfacial shear over the film thickness.

    The film momentum balance gives the interfacial shear needed to carry the film,
    τ_i(δ̃) = (1−2δ̃)[τ_L + Δρ g D δ̃(1−δ̃) sinθ]; its first minimum over δ̃ = δ/D (up to
    the bridging limit, liquid holdup 0.24) is converted to the superficial gas velocity
    with the Wallis interfacial friction factor f_i = f_SG (1 + 300 δ̃).
    """
    rho_l, rho_g, d = fl.rho_l, fl.rho_g, fl.d
    re_sl = rho_l * vsl * d / fl.mu_l
    cl, n = (16.0, 1.0) if re_sl <= 2100.0 else (0.046, 0.2)
    t2 = cl * rho_l * float((d * rho_l / fl.mu_l) ** -n) / 32.0
    t3c = float(vsl ** (2.0 - n))
    scale = fl.drho * d * _G
    best, delta = math.inf, 0.0
    for i in range(1, 65):
        dt = 0.06411 if i == 64 else i / 1000.0
        a1 = 1.0 - 2.0 * dt
        a2 = dt - dt * dt
        t1 = _G * math.sin(fl.theta) * fl.drho * d * a2 * a1
        tau = (t1 + t2 * t3c * a1 / (a2 * a2)) / scale
        if tau < best:
            best, delta = tau, dt
        else:
            break
    tau_i = best * scale
    a1 = 1.0 - 2.0 * delta
    u1 = 2.0 * tau_i * a1**4

    def vsg_for(cg: float, m: float) -> float:
        u2 = (1.0 + 300.0 * delta) * cg * float((d * rho_g / fl.mu_g) ** -m)
        return float((u1 / (u2 * rho_g)) ** (1.0 / (2.0 - m)))

    # Gas friction coefficients are not printed by Barnea (1986); the liquid values
    # (0.046, 0.2; Taitel & Dukler's for both phases) are used.
    vsg = vsg_for(0.046, 0.2)
    if rho_g * d * vsg / (fl.mu_g * a1**2) <= 2100.0:
        vsg = vsg_for(16.0, 1.0)
    return max(vsg, vsg_min)


def _upward(fl: _Fluid, vsl: float, vsg: float) -> FlowPattern:
    pts = _upward_points(fl)
    if vsg >= _annular_vsg(fl, vsl, pts.vsg3):
        return FlowPattern.ANNULAR
    if vsg > pts.vsg2:
        if vsl >= _packing_vsl(vsg):
            return FlowPattern.DISPERSED_BUBBLE
        return FlowPattern.SLUG
    if vsl >= _db_vsl(fl, vsg):
        return FlowPattern.DISPERSED_BUBBLE
    if not pts.bubble_exists:
        return FlowPattern.SLUG
    if vsg <= (vsl + _drift_term(fl)) / 3.0:
        return FlowPattern.BUBBLE
    return FlowPattern.SLUG


# --------------------------------------------------------------------------- #
# Stratified equilibrium (Taitel & Dukler 1976)
# --------------------------------------------------------------------------- #
class _Strat(NamedTuple):
    h: float  # h_L / D
    a_l: float
    a_g: float
    s_i: float
    v_l: float
    v_g: float
    f_l: float
    value: float


def _stratified(fl: _Fluid, vsl: float, vsg: float, x: float) -> _Strat:
    """Geometry, velocities and momentum-balance residual at x = 2 h_L/D."""
    d, ap = fl.d, fl.area
    c = x - 1.0
    gam = math.acos(c)
    sr = math.sqrt(max(1.0 - c * c, 0.0))
    a_l = (d / 2.0) ** 2 * (math.pi - gam + c * sr)
    a_g = ap - a_l
    s_l = d * (math.pi - gam)
    s_i = d * sr
    s_g = d * gam
    v_l = vsl * ap / a_l
    v_g = vsg * ap / a_g
    f_l = fl.fanning(fl.rho_l * v_l * (4.0 * a_l / s_l) / fl.mu_l)
    f_g = fl.fanning(fl.rho_g * v_g * (4.0 * a_g / (s_g + s_i)) / fl.mu_g)
    tau_l = f_l * fl.rho_l * v_l**2 / 2.0
    tau_g = f_g * fl.rho_g * v_g**2 / 2.0
    value = (
        tau_l * s_l / a_l
        - tau_g * s_g / a_g
        - tau_g * s_i * (1.0 / a_l + 1.0 / a_g)
        + fl.drho * _G * math.sin(fl.theta)
    )
    return _Strat(x / 2.0, a_l, a_g, s_i, v_l, v_g, f_l, value)


def _stratified_level(fl: _Fluid, vsl: float, vsg: float) -> _Strat:
    """Equilibrium stratified flow: first root of the momentum balance scanning up from 0."""

    def f(x: float) -> float:
        return _stratified(fl, vsl, vsg, x).value

    x, dx = 1.0e-3, 0.1
    fx = f(x)
    while True:
        xn = x + dx
        if xn >= 2.0:
            dx *= 0.1
            if dx < 1.0e-6:
                return _stratified(fl, vsl, vsg, x)
            continue
        fn = f(xn)
        if fx * fn < 0.0:
            return _stratified(fl, vsl, vsg, _bisect(f, x, fx, xn, 1e-13))
        x, fx = xn, fn


def _vgv(fl: _Fluid, st: _Strat) -> float:
    """Kelvin-Helmholtz in-situ gas velocity (stratified/non-stratified)."""
    return (1.0 - st.h) * math.sqrt(fl.drho / fl.rho_g * _G * math.cos(fl.theta) * st.a_g / st.s_i)


def _vgk(fl: _Fluid, st: _Strat) -> float:
    """Wave-generation in-situ gas velocity (smooth/wavy)."""
    return math.sqrt(
        4.0
        * fl.mu_l
        * fl.drho
        * _G
        * math.cos(fl.theta)
        / (fl.rho_l * _SHELTERING * fl.rho_g * st.v_l)
    )


def _near_horizontal(fl: _Fluid, vsl: float, vsg: float) -> FlowPattern:
    """Taitel & Dukler (1976), with the downward-slope modifications.

    On downward slopes, as modified by Barnea, Shoham & Taitel (1982a): waves also when the
    liquid Froude number u_L/√(g h_L) exceeds 1.5 (Eq. 1), and annular flow up to
    h_L/D = 0.35 (half a slug holdup of 0.7) instead of 0.5.
    """
    downward = fl.theta < 0.0
    st = _stratified_level(fl, vsl, vsg)
    if st.v_g <= _vgv(fl, st):
        smooth = st.v_g <= _vgk(fl, st)
        if downward and st.v_l > _FROUDE_WAVY * math.sqrt(_G * fl.d * st.h):
            smooth = False
        return FlowPattern.STRATIFIED_SMOOTH if smooth else FlowPattern.STRATIFIED_WAVY
    if st.h <= (_SLUG_HOLDUP / 2.0 if downward else 0.5):
        return FlowPattern.ANNULAR
    vld = math.sqrt(4.0 * st.a_g * _G * math.cos(fl.theta) / (st.s_i * st.f_l) * fl.drho / fl.rho_l)
    if st.v_l <= vld:
        return FlowPattern.SLUG
    return FlowPattern.DISPERSED_BUBBLE


# --------------------------------------------------------------------------- #
# Downward flow (Barnea, Shoham & Taitel 1982)
# --------------------------------------------------------------------------- #
def _dispersed_vsl(fl: _Fluid, vsg: float) -> float:
    """Dispersed-bubble boundary v_SL (breakup line, then maximum packing)."""
    _, vsg2 = _db_at_void(fl, _MAX_PACKING)
    return _packing_vsl(vsg) if vsg > vsg2 else _db_vsl(fl, vsg)


def _inclined_downward(fl: _Fluid, vsl: float, vsg: float) -> FlowPattern:
    vslb = _dispersed_vsl(fl, vsg)
    if vsl >= vslb:
        return FlowPattern.DISPERSED_BUBBLE
    st = _stratified_level(fl, vsl, vsg)
    ap = fl.area
    cos_t = math.cos(fl.theta)
    # Stratified/annular: droplet atomisation, u_L = [g D (1 − h_L/D) cosθ / f_L]^½;
    # smooth/wavy: liquid Froude number u_L / (g h_L)^½ = 1.5.
    vl_wavy = math.sqrt(_G * fl.d * cos_t * (1.0 - st.h) / st.f_l)
    vl_smooth = _FROUDE_WAVY * math.sqrt(_G * fl.d * st.h)
    vsl_wavy = min(vl_wavy * st.a_l / ap, vslb)
    vsg_wavy = _vgv(fl, st) * st.a_g / ap
    vsl_smooth = vl_smooth * st.a_l / ap
    vsg_smooth = _vgk(fl, st) * st.a_g / ap
    if vsl <= vsl_smooth and vsg <= vsg_smooth:
        return FlowPattern.STRATIFIED_SMOOTH
    if vsl <= vsl_wavy and vsg <= vsg_wavy:
        return FlowPattern.STRATIFIED_WAVY
    return FlowPattern.ANNULAR if st.h <= _SLUG_HOLDUP / 2.0 else FlowPattern.SLUG


def _film(fl: _Fluid, vsl: float, vsg: float, dd: float) -> float:
    """Annular-film momentum-balance residual for vertical downward flow at δ/D = dd."""
    d, ap = fl.d, fl.area
    s_l = math.pi * d
    s_i = math.pi * d * (1.0 - 2.0 * dd)
    a_l = math.pi * d**2 * (dd - dd * dd)
    a_g = ap - a_l
    v_l = vsl * ap / a_l
    v_g = vsg * ap / a_g
    f_l = fl.fanning(4.0 * a_l / s_l * fl.rho_l * v_l / fl.mu_l)
    f_g = fl.fanning(4.0 * a_g / s_i * fl.rho_g * v_g / fl.mu_g)
    tau_i = f_g * fl.rho_g * v_g**2 / 2.0
    tau_l = f_l * fl.rho_l * v_l**2 / 2.0
    return tau_i * s_i * (1.0 / a_l + 1.0 / a_g) + _G * fl.drho - tau_l * s_l / a_l


def _film_holdup(fl: _Fluid, vsl: float, vsg: float) -> float:
    """Liquid holdup of the equilibrium falling film (1 if no film solution exists)."""

    def f(dd: float) -> float:
        return _film(fl, vsl, vsg, dd)

    prev: tuple[float, float] | None = None
    for k in range(200):
        x = 0.00025 + 0.0025 * k
        fx = f(x)
        if prev is not None and prev[1] * fx < 0.0:
            dd = _bisect(f, prev[0], prev[1], x, 1e-13)
            return 4.0 * (dd - dd * dd)
        prev = (x, fx)
    return 1.0


def _harmathy(fl: _Fluid) -> float:
    """Small-bubble rise velocity u₀ = 1.53 [g Δρ σ / ρ_L²]^¼ (Harmathy)."""
    return float(1.53 * (_G * fl.drho * fl.sigma / fl.rho_l**2) ** 0.25)


def _downward_void_line(fl: _Fluid, vsg: float, hg: float) -> float:
    """v_SL at gas void fraction ``hg`` in vertical downward flow.

    Bubbles rise against the falling liquid: ``u_SL = u_SG (1 − α)/α + (1 − α) u₀``
    [BarneaShohamTaitel1982b]_ (Eq. 19).
    """
    return vsg * (1.0 - hg) / hg + (1.0 - hg) * _harmathy(fl)


def _vertical_downward(fl: _Fluid, vsl: float, vsg: float) -> FlowPattern:
    """Vertical downward flow [BarneaShohamTaitel1982b]_.

    Annular when the falling-film holdup is at most 0.35. Otherwise dispersed bubble above
    both the turbulent-breakup line (used up to a no-slip void fraction of 0.52) and the
    maximum-packing line (Eq. 19 at α = 0.52); below them, bubble flow in pipes wide
    enough for it (D > 19.01 [Δρ σ/(ρ_L² g)]^½, Eq. 21) above the α = 0.25 line, else slug.
    """
    if _film_holdup(fl, vsl, vsg) <= _SLUG_HOLDUP / 2.0:
        return FlowPattern.ANNULAR
    _, vsg2 = _db_at_void(fl, _MAX_PACKING)
    packing = _downward_void_line(fl, vsg, _MAX_PACKING)
    boundary = packing if vsg > vsg2 else max(_db_vsl(fl, vsg), packing)
    if vsl >= boundary:
        return FlowPattern.DISPERSED_BUBBLE
    d_min = 19.01 * math.sqrt(fl.drho * fl.sigma / (fl.rho_l**2 * _G))
    if fl.d > d_min and vsl >= _downward_void_line(fl, vsg, _BUBBLE_VOID):
        return FlowPattern.BUBBLE
    return FlowPattern.SLUG


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def _two_phase_pattern(fl: _Fluid, vsl: float, vsg: float) -> FlowPattern:
    deg = fl.degrees
    if _DOWNWARD_HORIZONTAL_LIMIT <= deg <= 15.0:
        return _near_horizontal(fl, vsl, vsg)
    if deg > 15.0:
        return _upward(fl, vsl, vsg)
    if deg > -89.9:
        return _inclined_downward(fl, vsl, vsg)
    return _vertical_downward(fl, vsl, vsg)


def flow_pattern(state: FlowState, *, rough_wall: bool = False) -> FlowPattern:
    """Mechanistic flow pattern at the given conditions.

    Selects the model by inclination: near-horizontal for −10° ≤ θ ≤ 15°
    [TaitelDukler1976]_ (with the downward-slope modifications of
    [BarneaShohamTaitel1982a]_), upward for θ > 15° [TaitelBarneaDukler1980]_,
    [Barnea1986]_, inclined downward for −89.9° < θ < −10° [BarneaShohamTaitel1982a]_
    and vertical downward otherwise [BarneaShohamTaitel1982b]_.

    Parameters
    ----------
    state
        Local flow conditions (SI).
    rough_wall
        Use Colebrook friction factors with the pipe roughness instead of the smooth-pipe
        correlation.

    Returns
    -------
    FlowPattern
        ``SINGLE_PHASE`` when the no-slip liquid holdup is ≤ 0.001 or ≥ 0.999.

    Raises
    ------
    CorrelationDomainError
        If a transition of the map has no value at these conditions, far from those of any
        pipe.
    """
    lam = state.no_slip_holdup
    if lam <= _SINGLE_PHASE_LIMIT or lam >= 1.0 - _SINGLE_PHASE_LIMIT:
        return FlowPattern.SINGLE_PHASE
    try:
        return _two_phase_pattern(_fluid(state, rough_wall), state.vsl, state.vsg)
    except (ArithmeticError, ValueError) as error:
        if isinstance(error, RodliftError):
            raise
        raise _no_number("the map of flow patterns", state) from error


def upward_transitions(state: FlowState, *, rough_wall: bool = False) -> UpwardTransitions:
    """Transition boundaries of the upward-flow map (used for θ > 15°).

    Raises
    ------
    InvalidInputError
        If the pipe is not inclined upward.
    """
    if state.inclination <= 0.0:
        msg = "upward_transitions requires an upward inclination"
        raise InvalidInputError(msg)
    fl = _fluid(state, rough_wall)
    pts = _upward_points(fl)
    vsgb = (state.vsl + _drift_term(fl)) / 3.0 if pts.bubble_exists else math.nan
    return UpwardTransitions(
        vsg_annular=_annular_vsg(fl, state.vsl, pts.vsg3),
        vsg_annular_min=pts.vsg3,
        vsl_dispersed=pts.vsl2,
        vsg_dispersed=pts.vsg2,
        vsg_bubble=vsgb,
    )


def stratified_liquid_level(state: FlowState, *, rough_wall: bool = False) -> float:
    """Dimensionless liquid level h_L/D of equilibrium stratified flow [TaitelDukler1976]_.

    Root of the combined gas/liquid momentum balance (interfacial friction factor equal
    to the gas wall factor). When several roots exist, the lowest level is returned.

    Raises
    ------
    InvalidInputError
        If either superficial velocity is zero, or the pipe is vertical.
    """
    if state.vsl <= 0.0 or state.vsg <= 0.0:
        msg = "stratified flow needs both phases"
        raise InvalidInputError(msg)
    if math.cos(state.inclination) <= 1e-12:
        msg = "stratified flow is undefined in a vertical pipe"
        raise InvalidInputError(msg)
    return _stratified_level(_fluid(state, rough_wall), state.vsl, state.vsg).h
