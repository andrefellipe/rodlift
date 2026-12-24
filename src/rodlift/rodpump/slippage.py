"""Plunger slippage: liquid leaking back past the plunger of a sucker-rod pump.

On the upstroke the travelling valve is closed and the pressure difference across the
plunger (pump discharge pressure minus barrel pressure) drives liquid down through the
plunger-barrel clearance. The leaked liquid comes back into the barrel and fills part of
it in place of fluid from the well: the volume that the pump takes in from the well is
its displacement less the slippage (Takacs [Takacs2015]_, §4.5.2, Eq. 4.91), and the
liquid delivered is the liquid of that volume. With free gas at the intake a volume of
slippage therefore displaces that volume of gas and liquid together, and the liquid
delivered falls by less than the slippage (this is how
:func:`rodlift.nodal.rod_pump_operating_point` counts it). Every method returns the rate
averaged over the pumping cycle, in m³/s at pump conditions, to be set against
``RodPumpResult.pump_displacement`` or, with free gas in the pump, against the volume
taken in over ``RodPumpResult.effective_pump_stroke``; the numeric arguments may be
arrays, broadcast together.

The ``method`` is one of four:

- ``"patterson_2007"`` (default): the Patterson equation [Patterson2007]_, Eq. 1,
  fitted to water tests in a test well with 1.5, 1.75 and 2 in pumps, clearances
  0.004-0.02 in and 0.6-16.6 strokes per minute:
  ``q = 453 (1 + 0.14 N) D Δp C^1.52 / (μ L)`` in bbl/d with D, C, L in inches, Δp in
  psi, μ in cP and N in strokes/min. It is the only empirical method that includes the
  dynamic slippage caused by the plunger motion.
- ``"patterson_2000"``: the same authors' earlier fit to field tests of 1.75 in pumps
  at 6.6 strokes per minute [Patterson2000]_: ``q = 870 D Δp C^1.52 / (μ L)``.
- ``"robinson_reekstin"``: Robinson's field data as fitted by Reekstin, with the
  constant halved for the pumping cycle and multiplied by 2.5 for a fully eccentric
  plunger by Patterson & Williams [Patterson1998]_ (their recommended equation,
  p. 187): ``q = 7.0×10⁶ D^0.7 Δp C^3.3 / (μ L)``.
- ``"laminar"``: laminar flow through the thin annular gap, with no fitted constant: a
  pressure term, ``π D_m C³ Δp (1 + 1.5 e²) / (96 μ L)`` with the mean diameter
  ``D_m = D + C/2`` and the eccentricity ``e`` (0 concentric, 1 plunger touching the
  barrel; Tao & Donovan [Tao1955]_), plus, when the stroke is given, the drag of the
  barrel wall moving past the plunger at the mean upstroke speed ``U``,
  ``π D_m C U / 4`` [Rowlan2012]_ [Chambliss2004]_. Both act only on the upstroke, so
  the cycle average is half of that. With ``e = 0`` and no stroke it is the classical
  concentric formula, ``1.006×10⁶ D Δp C³ / (μ L)`` in field units (Takacs Eq. 4.85,
  from a pump manufacturer's 1978 catalogue); in Rowlan, McCoy & Lea's form,
  ``q = 0.11655 S N D C + 83745 D C³ Δp / (μ L_ft)``.

``C`` is the diametral clearance (barrel inside diameter minus plunger outside
diameter) and ``Δp`` the pressure difference across the plunger on the upstroke,
usually the pump discharge pressure minus the pump intake pressure. Slippage falls
with the viscosity, so ``μ`` should be the liquid viscosity at pump temperature.

The test-well and field data show slippage growing more slowly with clearance than
laminar theory (exponent 1.52 instead of 3): the formulas with an exponent of 3 or more
overestimate slippage for clearances above about 0.006 in, by a factor of three or more
at the largest clearances [Patterson1998]_ [Patterson2000]_.

References
----------
.. [Patterson1998] Patterson, J.C., Williams, B.J. (1998). "A progress report on
   'Fluid slippage in down-hole rod-drawn oil well pumps'." *Proc. 45th Southwestern
   Petroleum Short Course*, Lubbock, TX, 180-191.
.. [Patterson2000] Patterson, J.C., Curfew, J., Brock, M., Braaten, D., Dittman, J.,
   Williams, B. (2000). "Progress report #3 on 'Fluid slippage in down-hole rod-drawn
   oil well pumps'." *Proc. 47th Southwestern Petroleum Short Course*, 117-136.
.. [Patterson2007] Patterson, J.C., Chambliss, K., Rowlan, L., Curfew, J. (2007).
   "Progress report #4 on 'Fluid slippage in down-hole rod-drawn oil well pumps'."
   *Proc. 54th Southwestern Petroleum Short Course*, 45-59.
.. [Tao1955] Tao, L.N., Donovan, W.F. (1955). "Through-flow in concentric and eccentric
   annuli of fine clearance with and without relative motion of the boundaries."
   *Trans. ASME*, 77, 1291-1301.
.. [Chambliss2004] Chambliss, R.K., Cox, J.C., Lea, J.F. (2004). "Plunger slippage for
   rod-drawn plunger pumps." *J. Energy Resour. Technol.*, 126(3), 208-214.
.. [Rowlan2012] Rowlan, O.L., McCoy, J.N., Lea, J.F. (2012). "Use of the pump slippage
   equation to design pump clearances." *Proc. 59th Southwestern Petroleum Short
   Course*, 155-168.
.. [Takacs2015] Takacs, G. (2015). *Sucker-Rod Pumping Handbook*. Gulf Professional
   Publishing, Waltham, MA.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Final, Literal, TypeAlias, overload

import numpy as np

from rodlift import units
from rodlift._echo import short
from rodlift._report import collect, report
from rodlift._typing import ArrayLike, FloatArray, FloatOrArray, as_array
from rodlift._validate import require_finite
from rodlift.exceptions import CorrelationRangeWarning, InvalidInputError

__all__ = ["SlippageMethod", "plunger_clearance", "plunger_slippage"]

SlippageMethod: TypeAlias = Literal[
    "patterson_2007", "patterson_2000", "robinson_reekstin", "laminar"
]
"""Methods available for the plunger slippage (see the module description)."""

_BPD: Final = units.BBL_PER_DAY  # m³/s per bbl/d

# Leading constant K and exponents (diameter, clearance) of q = K D^a Δp C^b / (μ L), with
# q in bbl/d, D, C, L in inches, Δp in psi and μ in cP.
_POWER_LAWS: Final[dict[str, tuple[float, float, float]]] = {
    "patterson_2007": (453.0, 1.0, 1.52),
    "patterson_2000": (870.0, 1.0, 1.52),
    "robinson_reekstin": (7.0e6, 0.7, 3.3),
}

# Test conditions of Patterson et al. (2007): pump sizes, clearances and pumping speeds.
_PATTERSON_DIAMETER: Final = (1.5 * units.INCH, 2.0 * units.INCH)
_PATTERSON_CLEARANCE: Final = (0.00387 * units.INCH, 0.0205 * units.INCH)
_PATTERSON_SPEED: Final = (0.6, 16.6)


def _check(
    plunger_diameter: float,
    plunger_length: float,
    pressure_difference: float,
    viscosity: float,
    eccentricity: float,
    method: str,
    strokes_per_minute: float | None,
    stroke_length: float | None,
) -> None:
    require_finite("plunger_diameter", plunger_diameter, positive=True)
    require_finite("plunger_length", plunger_length, positive=True)
    require_finite("pressure_difference", pressure_difference)
    if pressure_difference < 0.0:
        msg = f"pressure_difference must be >= 0, got {pressure_difference!r}"
        raise InvalidInputError(msg)
    require_finite("viscosity", viscosity, positive=True)
    require_finite("eccentricity", eccentricity)
    if not 0.0 <= eccentricity <= 1.0:
        msg = f"eccentricity must be in [0, 1], got {eccentricity!r}"
        raise InvalidInputError(msg)
    if method not in (*_POWER_LAWS, "laminar"):
        msg = f"unknown slippage method {short(method)}"
        raise InvalidInputError(msg)
    if method != "laminar" and eccentricity != 0.0:
        msg = "eccentricity applies to the 'laminar' method only"
        raise InvalidInputError(msg)
    if strokes_per_minute is not None:
        require_finite("strokes_per_minute", strokes_per_minute)
        if strokes_per_minute < 0.0:
            msg = f"strokes_per_minute must be >= 0, got {strokes_per_minute!r}"
            raise InvalidInputError(msg)
    if stroke_length is not None:
        require_finite("stroke_length", stroke_length)
        if stroke_length < 0.0:
            msg = f"stroke_length must be >= 0, got {stroke_length!r}"
            raise InvalidInputError(msg)
        if method != "laminar":
            msg = "stroke_length applies to the 'laminar' method only"
            raise InvalidInputError(msg)
    if method == "patterson_2007" and strokes_per_minute is None:
        msg = "the 'patterson_2007' method needs strokes_per_minute"
        raise InvalidInputError(msg)
    if method == "laminar" and (stroke_length is None) != (strokes_per_minute is None):
        msg = "the 'laminar' method needs both stroke_length and strokes_per_minute, or neither"
        raise InvalidInputError(msg)


def _warn_range(
    diameter: float,
    clearance: float,
    strokes_per_minute: float,
) -> None:
    for name, value, (lo, hi), unit in (
        ("plunger_diameter", diameter / units.INCH, _PATTERSON_DIAMETER, units.INCH),
        ("clearance", clearance / units.INCH, _PATTERSON_CLEARANCE, units.INCH),
        ("strokes_per_minute", strokes_per_minute, _PATTERSON_SPEED, 1.0),
    ):
        if not lo / unit <= value <= hi / unit:
            report(
                f"{name} = {value:.4g} is outside the tested range {lo / unit:g}-{hi / unit:g}"
                f"{' in' if unit != 1.0 else ''} of the Patterson (2007) equation",
                CorrelationRangeWarning,
            )


def _laminar(
    mean_diameter: float,
    clearance: float,
    plunger_length: float,
    pressure_difference: float,
    viscosity: float,
    eccentricity: float,
    strokes_per_minute: float | None,
    stroke_length: float | None,
) -> float:
    """Cycle-averaged laminar slippage, m³/s (half of the upstroke leakage)."""
    pressure_flow = (
        math.pi
        * mean_diameter
        * clearance**3
        * pressure_difference
        * (1.0 + 1.5 * eccentricity**2)
        / (96.0 * viscosity * plunger_length)
    )
    drag_flow = 0.0
    if stroke_length is not None and strokes_per_minute is not None:
        upstroke_speed = 2.0 * stroke_length * strokes_per_minute / 60.0
        drag_flow = math.pi * mean_diameter * clearance * upstroke_speed / 4.0
    return 0.5 * (pressure_flow + drag_flow)


def _slippage_one(
    *,
    plunger_diameter: float,
    clearance: float,
    plunger_length: float,
    pressure_difference: float,
    viscosity: float,
    method: SlippageMethod = "patterson_2007",
    strokes_per_minute: float | None = None,
    stroke_length: float | None = None,
    eccentricity: float = 0.0,
) -> float:
    """Scalar :func:`plunger_slippage`."""
    _check(
        plunger_diameter,
        plunger_length,
        pressure_difference,
        viscosity,
        eccentricity,
        method,
        strokes_per_minute,
        stroke_length,
    )
    require_finite("clearance", clearance, positive=True)
    if clearance >= plunger_diameter:
        msg = "clearance must be smaller than plunger_diameter"
        raise InvalidInputError(msg)
    if method == "laminar":
        return _laminar(
            plunger_diameter + 0.5 * clearance,
            clearance,
            plunger_length,
            pressure_difference,
            viscosity,
            eccentricity,
            strokes_per_minute,
            stroke_length,
        )
    speed = 1.0
    if method == "patterson_2007":
        assert strokes_per_minute is not None  # checked above
        _warn_range(plunger_diameter, clearance, strokes_per_minute)
        speed = 1.0 + 0.14 * strokes_per_minute
    k, a_d, b_c = _POWER_LAWS[method]
    bpd = (
        k
        * speed
        * (plunger_diameter / units.INCH) ** a_d
        * (pressure_difference / units.PSI)
        * (clearance / units.INCH) ** b_c
        / ((viscosity / units.CP) * (plunger_length / units.INCH))
    )
    return float(bpd * _BPD)


def _clearance_one(
    slippage: float,
    *,
    plunger_diameter: float,
    plunger_length: float,
    pressure_difference: float,
    viscosity: float,
    method: SlippageMethod = "patterson_2007",
    strokes_per_minute: float | None = None,
    stroke_length: float | None = None,
    eccentricity: float = 0.0,
) -> float:
    """Scalar :func:`plunger_clearance`."""
    _check(
        plunger_diameter,
        plunger_length,
        pressure_difference,
        viscosity,
        eccentricity,
        method,
        strokes_per_minute,
        stroke_length,
    )
    require_finite("slippage", slippage, positive=True)
    if pressure_difference <= 0.0 and not (method == "laminar" and stroke_length):
        msg = "pressure_difference must be positive to find a clearance"
        raise InvalidInputError(msg)

    def residual(c: float) -> float:
        with collect():  # the trials of the search say nothing: the result is checked
            q = _slippage_one(
                plunger_diameter=plunger_diameter,
                clearance=c,
                plunger_length=plunger_length,
                pressure_difference=pressure_difference,
                viscosity=viscosity,
                method=method,
                strokes_per_minute=strokes_per_minute,
                stroke_length=stroke_length,
                eccentricity=eccentricity,
            )
        return q - slippage

    # Slippage increases monotonically with the clearance: bisection on a log scale
    # (60 halvings of a range of 20 in ln C leave a relative width of about 1e-17).
    lo, hi = 1e-9 * plunger_diameter, 0.5 * plunger_diameter
    if residual(hi) < 0.0:
        msg = "the slippage cannot be reached with a clearance below half the plunger diameter"
        raise InvalidInputError(msg)
    for _ in range(60):
        mid = math.sqrt(lo * hi)
        if residual(mid) < 0.0:
            lo = mid
        else:
            hi = mid
    c = math.sqrt(lo * hi)
    if method == "patterson_2007":
        assert strokes_per_minute is not None
        _warn_range(plunger_diameter, c, strokes_per_minute)
    return c


def _broadcast(
    fn: Callable[..., float], arrays: dict[str, ArrayLike | None], **fixed: object
) -> FloatOrArray:
    """Evaluate a scalar function over broadcast array arguments (None passed through)."""
    given = {k: as_array(v, k) for k, v in arrays.items() if v is not None}
    nones = {k: None for k, v in arrays.items() if v is None}
    shaped = dict(zip(given, np.broadcast_arrays(*given.values()), strict=True))
    shape = np.broadcast_shapes(*(a.shape for a in given.values()))
    if shape == ():
        return fn(**{k: float(a) for k, a in shaped.items()}, **nones, **fixed)
    out = np.empty(shape)
    for idx in np.ndindex(shape):
        out[idx] = fn(**{k: float(a[idx]) for k, a in shaped.items()}, **nones, **fixed)
    return out


@overload
def plunger_slippage(
    *,
    plunger_diameter: float,
    clearance: float,
    plunger_length: float,
    pressure_difference: float,
    viscosity: float,
    method: SlippageMethod = ...,
    strokes_per_minute: float | None = ...,
    stroke_length: float | None = ...,
    eccentricity: float = ...,
) -> float: ...
@overload
def plunger_slippage(
    *,
    plunger_diameter: ArrayLike,
    clearance: ArrayLike,
    plunger_length: ArrayLike,
    pressure_difference: ArrayLike,
    viscosity: ArrayLike,
    method: SlippageMethod = ...,
    strokes_per_minute: ArrayLike | None = ...,
    stroke_length: ArrayLike | None = ...,
    eccentricity: ArrayLike = ...,
) -> FloatArray: ...
def plunger_slippage(
    *,
    plunger_diameter: ArrayLike,
    clearance: ArrayLike,
    plunger_length: ArrayLike,
    pressure_difference: ArrayLike,
    viscosity: ArrayLike,
    method: SlippageMethod = "patterson_2007",
    strokes_per_minute: ArrayLike | None = None,
    stroke_length: ArrayLike | None = None,
    eccentricity: ArrayLike = 0.0,
) -> FloatOrArray:
    """Liquid slippage past the plunger, averaged over the pumping cycle, m³/s.

    Parameters
    ----------
    plunger_diameter
        Plunger outside diameter, m.
    clearance
        Diametral clearance between barrel and plunger, m.
    plunger_length
        Length of the plunger's sealing surface, m.
    pressure_difference
        Pressure difference across the plunger on the upstroke, Pa (pump discharge
        minus pump intake pressure).
    viscosity
        Viscosity of the leaking liquid at pump conditions, Pa·s.
    method
        ``"patterson_2007"`` (default), ``"patterson_2000"``, ``"robinson_reekstin"`` or
        ``"laminar"``; see the module documentation.
    strokes_per_minute
        Pumping speed, strokes/min; required by ``"patterson_2007"``, and by
        ``"laminar"`` together with ``stroke_length`` to add the drag of the moving
        plunger.
    stroke_length
        Plunger stroke, m (``"laminar"`` only).
    eccentricity
        Plunger offset from the barrel axis as a fraction of the radial clearance,
        0 (concentric) to 1 (touching the barrel); ``"laminar"`` only.

    Returns
    -------
    float or ndarray
        Slippage rate averaged over the pumping cycle, m³/s at pump conditions (an array
        when any argument is an array, broadcast together).

    Raises
    ------
    InvalidInputError
        If the plunger diameter or length, the viscosity or the clearance is not
        positive and finite, or the pressure difference, the speed or the stroke is
        negative; if the clearance is not smaller than the plunger diameter; if the
        method is unknown; if ``eccentricity`` is outside 0 to 1, or is not 0 with a
        method other than ``"laminar"``; if ``stroke_length`` is given to a method other
        than ``"laminar"``; if ``"patterson_2007"`` is not given ``strokes_per_minute``,
        or ``"laminar"`` only one of ``stroke_length`` and ``strokes_per_minute``.

    Warns
    -----
    CorrelationRangeWarning
        ``"patterson_2007"`` with a plunger diameter, clearance or pumping speed outside
        the tested range.

    Examples
    --------
    A 1.75 in plunger, 48 in long, with a 0.006 in clearance, 7 MPa across it and a
    10 mPa·s liquid at 8 strokes/min:

    >>> IN = 0.0254
    >>> q = plunger_slippage(
    ...     plunger_diameter=1.75 * IN, clearance=0.006 * IN, plunger_length=48 * IN,
    ...     pressure_difference=7.0e6, viscosity=0.01, strokes_per_minute=8.0,
    ... )
    >>> round(float(q) * 86400, 2)  # m³/d
    0.24
    """
    return _broadcast(
        _slippage_one,
        {
            "plunger_diameter": plunger_diameter,
            "clearance": clearance,
            "plunger_length": plunger_length,
            "pressure_difference": pressure_difference,
            "viscosity": viscosity,
            "strokes_per_minute": strokes_per_minute,
            "stroke_length": stroke_length,
            "eccentricity": eccentricity,
        },
        method=method,
    )


@overload
def plunger_clearance(
    slippage: float,
    *,
    plunger_diameter: float,
    plunger_length: float,
    pressure_difference: float,
    viscosity: float,
    method: SlippageMethod = ...,
    strokes_per_minute: float | None = ...,
    stroke_length: float | None = ...,
    eccentricity: float = ...,
) -> float: ...
@overload
def plunger_clearance(
    slippage: ArrayLike,
    *,
    plunger_diameter: ArrayLike,
    plunger_length: ArrayLike,
    pressure_difference: ArrayLike,
    viscosity: ArrayLike,
    method: SlippageMethod = ...,
    strokes_per_minute: ArrayLike | None = ...,
    stroke_length: ArrayLike | None = ...,
    eccentricity: ArrayLike = ...,
) -> FloatArray: ...
def plunger_clearance(
    slippage: ArrayLike,
    *,
    plunger_diameter: ArrayLike,
    plunger_length: ArrayLike,
    pressure_difference: ArrayLike,
    viscosity: ArrayLike,
    method: SlippageMethod = "patterson_2007",
    strokes_per_minute: ArrayLike | None = None,
    stroke_length: ArrayLike | None = None,
    eccentricity: ArrayLike = 0.0,
) -> FloatOrArray:
    """Diametral clearance that gives a slippage rate, m (the inverse of :func:`plunger_slippage`).

    Rowlan, McCoy & Lea [Rowlan2012]_ choose the clearance whose slippage is a small
    fraction (typically 5 %) of the pump displacement, enough to lubricate the plunger
    without wasting production: ``plunger_clearance(0.05 * displacement, ...)``.

    Parameters
    ----------
    slippage
        Target slippage, m³/s, averaged over the pumping cycle.
    plunger_diameter, plunger_length, pressure_difference, viscosity, method, \
strokes_per_minute, stroke_length, eccentricity
        As in :func:`plunger_slippage`.

    Returns
    -------
    float or ndarray
        Diametral clearance (barrel inside diameter minus plunger outside diameter), m
        (an array when any argument is an array, broadcast together).

    Raises
    ------
    InvalidInputError
        For the inputs that :func:`plunger_slippage` refuses; if ``slippage`` is not
        positive and finite, or the pressure difference is not positive (except with
        ``"laminar"`` and a ``stroke_length``); or if the slippage cannot be reached
        with a clearance below half the plunger diameter.

    Warns
    -----
    CorrelationRangeWarning
        ``"patterson_2007"`` with a plunger diameter, pumping speed or resulting
        clearance outside the tested range.
    """
    return _broadcast(
        _clearance_one,
        {
            "slippage": slippage,
            "plunger_diameter": plunger_diameter,
            "plunger_length": plunger_length,
            "pressure_difference": pressure_difference,
            "viscosity": viscosity,
            "strokes_per_minute": strokes_per_minute,
            "stroke_length": stroke_length,
            "eccentricity": eccentricity,
        },
        method=method,
    )
