"""Design checks of the rod string and the pumping unit.

**Rod string: modified Goodman diagram.** The allowable stress of steel sucker rods under
pulsating tension, after API RP 11BR [API11BR]_ (Section 4 and Fig. 4.1) and Takacs
[Takacs2015]_ (§3.5.5.3):

``S_a = SF (T/4 + 0.5625 S_min)``  (formula 2 of Fig. 4.1; Takacs Eq. 3.21;
``method="api"``)

with the service factor ``SF``, the minimum tensile strength ``T`` of the rod material and
the minimum rod stress ``S_min``. Takacs also gives the variants recommended for
high-strength non-API rod materials (``T/2.8 + 0.375 S_min``, Eq. 3.22,
``"high_strength"``, used with T = 140,000 psi) and for rods with premium (tapered,
interference-fit) connections (``T/2.3 + 0.375 S_min``, Eq. 3.23,
``"premium_connection"``, used with T = 125,000 psi). The minimum tensile strengths of
the API grades (API Spec 11B, as given by Takacs §3.5.2.3) are in
:data:`ROD_GRADE_TENSILE_STRENGTH`, and Brown's service factors (Takacs Table 3.14, after
[Brown1980]_) in :data:`SERVICE_FACTORS`. A rod is safely loaded when its maximum stress
does not exceed ``S_a``. The stresses of the diagram are the true axial stresses of the
rods (load over cross-section). The diagram does not admit compression, which
:class:`RodStringLoading` reports separately and judges on the *effective* load: the
true load plus the local fluid pressure times the rod cross-section. The true load of
the bottom rod is negative on every downstroke (the tubing pressure acts on its lower
end), a hydrostatic load that cannot buckle a rod; it is the effective load that
measures the tendency to buckle, as for any slender member immersed in a fluid.

**Pumping unit.** API Spec 11E [API11E]_ unit designations (e.g. ``"C-228D-213-86"``:
geometry letter, gear-reducer peak torque rating in thousands of in·lbf with a letter for
the gear reduction, structure capacity in hundreds of lbf, maximum stroke in inches;
Takacs §3.7.4) are parsed by :func:`parse_unit_designation`. The critical pumping speed,
above which the rods no longer follow the falling horsehead on the downstroke, is
``N_cr = C sqrt(60,000/S)`` (Takacs Eq. 5.4, from a manufacturer's catalogue; ``S`` in
inches) with ``C`` = 0.7 for conventional (Class I), 0.63 for air-balanced and 0.56 for
front-mounted Class III units with crank counterbalance. API Spec 11E §4.4.3 bases the
reducer torque ratings on a nominal pumping speed that depends on the reducer size
(:func:`reducer_rating_speed`).
:func:`check_pumping_unit` compares a simulated card and its torque analysis with the
ratings of a unit.

References
----------
.. [Takacs2015] Takacs, G. (2015). *Sucker-Rod Pumping Handbook*. Gulf Professional
   Publishing, Waltham, MA.
.. [API11BR] American Petroleum Institute (1989). *Recommended Practice for Care and
   Handling of Sucker Rods*, API RP 11BR, 8th ed., Section 4 and Fig. 4.1 (p. 10), with
   the worked example of paragraph 4.4. Takacs cites the 9th edition (2008), which was
   not read.
.. [Brown1980] Brown, K.E. (1980). *The Technology of Artificial Lift Methods*, Vol. 2a.
   PennWell (Petroleum Publishing Co.), Tulsa, ch. 2.
.. [API11E] American Petroleum Institute (1994). *Specification for Pumping Units*,
   API Spec 11E, 17th ed., §3.1, Table 2 and §4.4.3.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import KW_ONLY, dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Final, Literal, TypeAlias, overload

import numpy as np
from numpy.typing import NDArray

from rodlift import units
from rodlift._data import Input
from rodlift._deprecate import (
    deprecated_names,
    keyword_only_fields,
    renamed_arguments,
    renamed_attribute,
    renamed_field,
)
from rodlift._echo import short
from rodlift._kinds import of_kind
from rodlift._results import Result, read_only
from rodlift._typing import ArrayLike, FloatArray, FloatOrArray, as_array, to_output
from rodlift._validate import number_field, require_number
from rodlift.exceptions import InvalidInputError
from rodlift.rodpump.diagnose import DiagnosticResult
from rodlift.rodpump.kinematics import PumpingUnit, UnitGeometry
from rodlift.rodpump.model import RodString
from rodlift.rodpump.simulate import RodPumpResult
from rodlift.rodpump.torque import TorqueAnalysis, _require_simulated

__all__ = [
    "ROD_GRADE_TENSILE_STRENGTH",
    "SERVICE_FACTORS",
    "GoodmanMethod",
    "PumpingUnitCheck",
    "RodStringLoading",
    "UnitRating",
    "check_pumping_unit",
    "critical_pumping_speed",
    "goodman_allowable_stress",
    "parse_unit_designation",
    "reducer_rating_speed",
    "rod_string_loading",
]

_PSI: Final = units.PSI
_LBF: Final = units.LBF
_INLBF: Final = units.IN_LBF

GoodmanMethod: TypeAlias = Literal["api", "high_strength", "premium_connection"]
"""Form of the allowable-stress line (see the module description)."""

# (1/divisor of T, slope on S_min): Takacs Eqs. 3.21, 3.22 and 3.23.
_GOODMAN: Final[Mapping[str, tuple[float, float]]] = MappingProxyType(
    {
        "api": (4.0, 0.5625),
        "high_strength": (2.8, 0.375),
        "premium_connection": (2.3, 0.375),
    }
)

ROD_GRADE_TENSILE_STRENGTH: Final[Mapping[str, float]] = MappingProxyType(
    {"K": 90_000.0 * _PSI, "C": 90_000.0 * _PSI, "D": 115_000.0 * _PSI}
)
"""Minimum tensile strength of the API steel rod grades, Pa (API Spec 11B, as given by
Takacs 2015, §3.5.2.3: 90,000 psi for Grades K and C, 115,000 psi for Grade D)."""

SERVICE_FACTORS: Final[Mapping[str, Mapping[str, float]]] = MappingProxyType(
    {
        "C": MappingProxyType({"noncorrosive": 1.00, "salt_water": 0.65, "hydrogen_sulfide": 0.50}),
        "D": MappingProxyType({"noncorrosive": 1.00, "salt_water": 0.90, "hydrogen_sulfide": 0.70}),
    }
)
"""Generally accepted service factors by rod grade and environment (Takacs 2015,
Table 3.14, after Brown 1980). Field records of the well are a better guide."""


@overload
def goodman_allowable_stress(
    min_stress: float,
    tensile_strength: float,
    *,
    service_factor: float = ...,
    method: GoodmanMethod = ...,
) -> float: ...
@overload
def goodman_allowable_stress(
    min_stress: ArrayLike,
    tensile_strength: ArrayLike,
    *,
    service_factor: ArrayLike = ...,
    method: GoodmanMethod = ...,
) -> FloatArray: ...
def goodman_allowable_stress(
    min_stress: ArrayLike,
    tensile_strength: ArrayLike,
    *,
    service_factor: ArrayLike = 1.0,
    method: GoodmanMethod = "api",
) -> FloatOrArray:
    """Allowable (maximum) rod stress of the modified Goodman diagram, Pa.

    ``S_a = SF (T/k + m S_min)`` with ``(k, m)`` = (4, 0.5625) for ``"api"`` (API RP 11BR,
    Fig. 4.1; Takacs Eq. 3.21), (2.8, 0.375) for ``"high_strength"`` (Takacs Eq. 3.22) and
    (2.3, 0.375) for ``"premium_connection"`` (Eq. 3.23). Reduce the result by a derating
    factor for slimhole couplings (Takacs Table 3.15, after Bradley) where they apply.

    Parameters
    ----------
    min_stress
        Minimum rod stress ``S_min`` over the pumping cycle, Pa (tension positive).
    tensile_strength
        Minimum tensile strength ``T`` of the rod material, Pa (see
        :data:`ROD_GRADE_TENSILE_STRENGTH`).
    service_factor
        ``SF`` (see :data:`SERVICE_FACTORS`), dimensionless, positive.
    method
        ``"api"``, ``"high_strength"`` or ``"premium_connection"``.

    Returns
    -------
    float or ndarray
        Allowable maximum rod stress ``S_a``, Pa (tension positive); an array when any
        of the inputs is one (broadcast together).

    Examples
    --------
    Takacs (2015) Example 3.8: Grade D rods in salt water (SF = 0.9), S_min = 20,000 psi:

    >>> from rodlift import units
    >>> sa = goodman_allowable_stress(
    ...     20_000 * units.PSI, ROD_GRADE_TENSILE_STRENGTH["D"], service_factor=0.9
    ... )
    >>> round(sa / units.PSI)
    36000
    """
    if method not in _GOODMAN:
        msg = f"unknown method {short(method)}; valid: {', '.join(_GOODMAN)}"
        raise InvalidInputError(msg)
    k, m = _GOODMAN[method]
    s_min, t, sf = (
        as_array(min_stress, "min_stress"),
        as_array(tensile_strength, "tensile_strength"),
        as_array(service_factor, "service_factor"),
    )
    if np.any(~(t > 0.0)) or np.any(~(sf > 0.0)):
        msg = "tensile_strength and service_factor must be positive"
        raise InvalidInputError(msg)
    return to_output(sf * (t / k + m * s_min))


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True, eq=False, repr=False)
class RodStringLoading(Result):
    """Goodman check of a rod string, one entry per section (**top first**). SI units.

    Attributes
    ----------
    top_depth
        Depth of the top of each section, m.
    max_stress, min_stress
        Maximum and minimum stress at the most heavily loaded point of the section
        (the point of highest ``loading_percent``, usually its top), Pa.
    allowable_stress
        ``S_a`` at that point, derating included, Pa.
    loading_percent
        ``100 S_max/S_a`` at that point: the stress loading, percent of allowable.
    actual_service_factor
        Service factor at which the section would be fully loaded, ``S_max/(S_a/SF)``
        (Takacs Eq. 3.43, the "SF" column of his design exhibits).
    in_compression
        Whether the minimum **effective** load anywhere in the section is negative: the
        true load plus the local fluid pressure times the rod cross-section, i.e. a
        tendency to buckle (compression is outside the modified Goodman diagram). For a
        diagnosed card, more negative than 3 % of its fluid load, an allowance for its
        error (see :func:`rod_string_loading`). The stresses above are true stresses; a
        negative ``min_stress`` at the bottom of the string is the hydrostatic pressure
        on the rod end and does not count.
    """

    _: KW_ONLY
    top_depth: FloatArray = field(metadata=of_kind("length"))
    max_stress: FloatArray = field(metadata=of_kind("stress"))
    min_stress: FloatArray = field(metadata=of_kind("stress"))
    allowable_stress: FloatArray = field(metadata=of_kind("stress"))
    loading_percent: FloatArray = field(metadata=of_kind(None))
    actual_service_factor: FloatArray = field(metadata=of_kind(None))
    in_compression: tuple[bool, ...]

    def __post_init__(self) -> None:
        read_only(self)

    @property
    def passed(self) -> tuple[bool, ...]:
        """Whether each section is within its allowable stress (``loading_percent ≤ 100``)."""
        return tuple(bool(x <= 100.0) for x in self.loading_percent)

    @property
    def ok(self) -> bool:
        """Whether every section passes and none is in compression."""
        return all(self.passed) and not any(self.in_compression)


def _per_section(
    value: float | Sequence[float] | FloatArray, n: int, name: str, *, positive: bool = False
) -> list[float]:
    """One finite number for each of ``n`` sections.

    Given as one number for all of them, or as ``n`` numbers in a sequence or in an array
    of one dimension.
    """
    if isinstance(value, np.ndarray) and not np.ma.isMaskedArray(value) and value.ndim == 1:
        value = list(value)
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        items = [require_number(name, v, positive=positive) for v in value]
        if len(items) != n:
            msg = f"{name} needs one value per rod section ({n}), got {len(items)}"
            raise InvalidInputError(msg)
        return items
    return [require_number(name, value, positive=positive)] * n


def _section_of_each_point(depth: FloatArray, sections: int) -> NDArray[np.intp] | None:
    """Section (0 = top) of each envelope point, from the repeated depths at the shoulders.

    The envelope of :func:`simulate` runs along the string and repeats the depth of
    every change of diameter. ``None`` if the depths do not have that form (the nodes of
    :func:`diagnose`, an envelope built by hand): the points are then assigned by depth
    alone.
    """
    repeats = np.flatnonzero(np.diff(depth) == 0.0)
    if len(repeats) != sections - 1 or len(depth) < 2:
        return None
    upward = depth[0] > depth[-1]  # pump end first: an envelope in the order of 0.5.0
    owner = np.zeros(len(depth), dtype=np.intp)
    for i in repeats:
        owner[i + 1 :] += 1
    return sections - 1 - owner if upward else owner


def _rods_of(result: RodPumpResult | DiagnosticResult, rods: RodString | None) -> RodString:
    """The rod string of a result: its own, which the one given must be equal to."""
    simulated: RodString | None = getattr(result, "rods", None)
    if rods is None:
        if simulated is None:
            msg = (
                "the result does not say which rod string it was computed for (a result "
                "of diagnose, or one built by hand): give rods"
            )
            raise InvalidInputError(msg)
        return simulated
    if simulated is not None and rods != simulated:
        msg = (
            "the rod string given is not the one that the result was computed for "
            "(result.rods): its loads belong to other rods"
        )
        raise InvalidInputError(msg)
    return rods


_DIAGNOSED_CARD_ALLOWANCE: Final = 0.03
"""Allowance of the compression check of a diagnosed card, as a fraction of its fluid load
(the range of its pump load). The effective load at the pump end of a sound design falls
to zero when the travelling valve opens, and :func:`~rodlift.rodpump.diagnose` reaches
that node with the error of its solution of the wave equation: up to 2.4 % of the fluid
load in random wells diagnosed from cards with a time step of 5 ms or less (issue #266).
It is no limit of that error, which grows with the loads of the rods and not of the pump
alone: a search for the largest found 7.7 % of the fluid load (issue #438). An allowance
that follows the loads of the rods would hide more compression than the false flags that
it would spare."""


def rod_string_loading(
    result: RodPumpResult | DiagnosticResult,
    rods: RodString | None = None,
    *,
    tensile_strength: float | Sequence[float] | FloatArray = ROD_GRADE_TENSILE_STRENGTH["D"],
    service_factor: float = 1.0,
    method: GoodmanMethod = "api",
    derating: float | Sequence[float] | FloatArray = 1.0,
) -> RodStringLoading:
    """Stress loading of each rod section on the modified Goodman diagram.

    The minimum and maximum loads along the string of a :func:`~rodlift.rodpump.simulate`
    or :func:`~rodlift.rodpump.diagnose` result are divided by the area of the section
    they belong to, and ``S_max/S_a`` is evaluated at every point with
    :func:`goodman_allowable_stress`; each section reports its most heavily loaded point.
    Where the rod diameter changes, a ``simulate`` or ``diagnose`` result has two points,
    with the loads just below and just above the shoulder (they differ by the fluid
    pressure on it): each section takes the point on its own side. A single point there,
    as in an envelope built by hand, counts for both sections.

    The two checks use different loads. The Goodman check uses the **true** load (axial
    force in the rod, ``min_load`` and ``max_load``), as the published examples do.
    Compression is judged on the **effective** load, the true load plus the local fluid
    pressure times the rod cross-section (``min_effective_load`` of the result): the
    true load at the bottom of the string is negative on every downstroke by the
    tubing pressure on the rod end, which cannot buckle a rod, whereas a negative
    effective load can. A result without ``min_effective_load`` (built by hand, with
    loads that hold no fluid pressure) is judged on ``min_load``.

    A diagnosed card is judged with an allowance for its error: its effective load counts
    as compression only below minus 3 % of its fluid load (the range of its
    ``pump_load``). The effective load at the pump end of a sound design falls to zero
    when the travelling valve opens, and :func:`~rodlift.rodpump.diagnose` reaches that
    node with the error of its solution of the wave equation: up to 2.4 % of the fluid
    load in random wells simulated on the default grid, or on a finer one, and diagnosed
    from cards with a time step of 5 ms or less. Compression shallower than the
    allowance is not reported for a diagnosed card, and the error can hide some that is
    deeper. A flag on the bottom section can also come from the error alone: on a card
    with a longer time step (10 % of the fluid load at 10 ms, in the same wells), and
    where the fluid load is a small part of the loads of the rods. A search for the
    largest error found 7.7 %, in a well whose fluid load is a ninth of the range of its
    surface load.

    Parameters
    ----------
    result
        Load envelopes along the rod string (``depth``, ``min_load``, ``max_load`` and,
        for the compression check, ``min_effective_load``).
    rods
        The rod string the result was computed for. By default that of the result
        (``result.rods``, which :func:`~rodlift.rodpump.simulate` sets); needed for a
        result that has none (one of :func:`~rodlift.rodpump.diagnose`, or built by
        hand). A string that is not the one of the result is refused.
    tensile_strength
        Minimum tensile strength, Pa: one value, or one per section (top first) in a
        sequence or an array.
    service_factor
        ``SF``, dimensionless, positive.
    method
        Form of the allowable-stress line (see :func:`goodman_allowable_stress`).
    derating
        Factor on the allowable stress, e.g. for slimhole couplings (Takacs Table 3.15),
        dimensionless, in (0, 1]: one value, or one per section in a sequence or an
        array.

    Returns
    -------
    RodStringLoading
        True stresses (Pa, tension positive), stress loading (percent of allowable) and
        actual service factor of each section, top first, and whether its effective
        load becomes negative.

    Raises
    ------
    InvalidInputError
        If the result has no rod string and none is given, or if the string given is
        not the one that the result was computed for; if a tensile strength is not a
        positive finite number, a derating is not within (0, 1], or there is not one of
        either per section.
    """
    rods = _rods_of(result, rods)
    n = len(rods.sections)
    strengths = _per_section(tensile_strength, n, "tensile_strength", positive=True)
    deratings = _per_section(derating, n, "derating")
    service_factor = require_number("service_factor", service_factor, positive=True)
    for d in deratings:
        if not 0.0 < d <= 1.0:
            msg = "derating factors must be in (0, 1]"
            raise InvalidInputError(msg)
    depth = np.asarray(result.depth, dtype=float)
    lo, hi = np.asarray(result.min_load, dtype=float), np.asarray(result.max_load, dtype=float)
    effective = (
        lo
        if result.min_effective_load is None
        else np.asarray(result.min_effective_load, dtype=float)
    )
    if effective.shape != lo.shape:
        msg = "min_effective_load must have one value per node, like min_load"
        raise InvalidInputError(msg)
    # Zero effective load (e.g. at the pump end on the downstroke) is not compression:
    # allow for rounding in the sum of the load and the pressure force, and for the
    # error with which a diagnosed card reaches it.
    allowance = 1e-9 * float(np.nanmax(np.abs(hi), initial=0.0))
    if isinstance(result, DiagnosticResult):
        fluid_load = float(np.ptp(np.asarray(result.pump_load, dtype=float)))
        allowance = max(allowance, _DIAGNOSED_CARD_ALLOWANCE * fluid_load)
    if abs(float(np.nanmax(depth)) - rods.length) > 1e-6 * rods.length + 1e-6:
        msg = "the result was not computed for this rod string (lengths differ)"
        raise InvalidInputError(msg)
    tol = 1e-6 * rods.length + 1e-9
    fields: dict[str, list[float]] = {
        k: [] for k in ("top", "smax", "smin", "sa", "load", "sf_act")
    }
    compression: list[bool] = []
    # A change of rod diameter appears twice in the envelope, with the loads just below
    # and just above the shoulder: each section takes the point on its own side.
    owner = _section_of_each_point(depth, len(rods.sections))
    top = 0.0
    for k, (sec, t, der) in enumerate(zip(rods.sections, strengths, deratings, strict=True)):
        bottom = top + sec.length
        inside = (depth >= top - tol) & (depth <= bottom + tol) & np.isfinite(lo + hi)
        if owner is not None:
            inside &= owner == k
        if not np.any(inside):
            msg = "the result has no nodes in a rod section"
            raise InvalidInputError(msg)
        smin, smax = lo[inside] / sec.area, hi[inside] / sec.area
        base = np.asarray(
            goodman_allowable_stress(smin, t, service_factor=service_factor, method=method)
        )
        sa = base * der
        ratio = np.where(sa > 0.0, smax / np.where(sa > 0.0, sa, 1.0), np.inf)
        j = int(np.argmax(ratio))
        fields["top"].append(top)
        fields["smax"].append(float(smax[j]))
        fields["smin"].append(float(smin[j]))
        fields["sa"].append(float(sa[j]))
        fields["load"].append(100.0 * float(ratio[j]))
        fields["sf_act"].append(float(ratio[j]) * service_factor)
        compression.append(bool(np.any(effective[inside] < -allowance)))
        top = bottom
    arr = {k: np.asarray(v, dtype=float) for k, v in fields.items()}
    return RodStringLoading(
        top_depth=arr["top"],
        max_stress=arr["smax"],
        min_stress=arr["smin"],
        allowable_stress=arr["sa"],
        loading_percent=arr["load"],
        actual_service_factor=arr["sf_act"],
        in_compression=tuple(compression),
    )


# --------------------------------------------------------------------------- #
# Pumping unit
# --------------------------------------------------------------------------- #
_CRITICAL_C: Final[Mapping[str, float]] = MappingProxyType(
    {"class_i": 0.7, "air_balanced": 0.63, "class_iii": 0.56}
)

# Geometry letters of the designation (Takacs §3.7.4) and their Eq. 5.4 unit type.
_GEOMETRY_LETTERS: Final[Mapping[str, UnitGeometry | None]] = MappingProxyType(
    {"B": "class_i", "C": "class_i", "A": "air_balanced", "M": "class_iii", "RM": None}
)
# The linkage of each letter, as PumpingUnit names it: a phased crank (RM) on the Class I
# linkage has no critical-speed constant of its own, but its linkage is that of Class I.
_LETTER_LINKAGE: Final[Mapping[str, UnitGeometry]] = MappingProxyType(
    {"B": "class_i", "C": "class_i", "RM": "class_i", "A": "air_balanced", "M": "class_iii"}
)


def _require_geometry(geometry: object) -> None:
    """Refuse what is not the name of a unit geometry, with one message wherever it is given."""
    if not isinstance(geometry, str) or geometry not in _CRITICAL_C:
        msg = f"unknown geometry {short(geometry)}; valid: {', '.join(_CRITICAL_C)}"
        raise InvalidInputError(msg)


@overload
def critical_pumping_speed(
    stroke_length: float,
    geometry: UnitGeometry = ...,
    *,
    constant: float | None = ...,
) -> float: ...
@overload
def critical_pumping_speed(
    stroke_length: ArrayLike,
    geometry: UnitGeometry = ...,
    *,
    constant: float | None = ...,
) -> FloatArray: ...
@renamed_arguments(since="0.6.0", removal="2.0", unit="geometry")
def critical_pumping_speed(
    stroke_length: ArrayLike,
    geometry: UnitGeometry = "class_i",
    *,
    constant: float | None = None,
) -> FloatOrArray:
    """Critical (maximum) pumping speed of a beam pumping unit, strokes/min.

    ``N_cr = C sqrt(60,000/S)`` with the polished-rod stroke ``S`` in inches (Takacs Eq.
    5.4) and ``C`` = 0.7 (Class I, conventional), 0.63 (air-balanced) or 0.56 (front-mounted
    Class III with crank counterbalance). Above it
    the horsehead falls faster than the rods on the downstroke. The constant 0.7 reflects
    a rod fall at about 70 % of free fall; viscous fluids or friction lower it, and
    ``constant`` replaces it.

    Parameters
    ----------
    stroke_length
        Polished-rod stroke, m.
    geometry
        Geometry of the unit: ``"class_i"``, ``"air_balanced"`` or ``"class_iii"`` (as
        in :class:`~rodlift.rodpump.PumpingUnit`).
    constant
        ``C`` to use instead of the value of the geometry (for a stroke in inches and a speed
        in strokes/min, as in the formula above).

    Returns
    -------
    float or ndarray
        Critical pumping speed, strokes/min (an array for an array of stroke lengths).

    Raises
    ------
    InvalidInputError
        If a stroke length is not a positive finite number, or the geometry is unknown.

    Examples
    --------
    >>> round(critical_pumping_speed(120 * 0.0254), 2)  # 120 in, conventional
    15.65
    """
    if constant is None:
        _require_geometry(geometry)
        c = _CRITICAL_C[geometry]
    else:
        c = require_number("constant", constant, positive=True)
    s = as_array(stroke_length, "stroke_length")
    if not np.all((s > 0.0) & np.isfinite(s)):
        msg = "stroke_length must be positive and finite"
        raise InvalidInputError(msg)
    return to_output(c * np.sqrt(60_000.0 / (s / units.INCH)))


# API Spec 11E §4.4.3: nominal pumping speeds of the reducer ratings (in·lbf, SPM).
# The 1994 edition prints the 1824 size as "1,842,000" in this list; its Table 2 and
# reducer size table give 1,824,000 in·lbf, which is used here.
_RATING_SPEEDS: Final = (
    (2_560_000.0, 11.0),
    (1_824_000.0, 13.0),
    (1_280_000.0, 14.0),
    (912_000.0, 15.0),
    (640_000.0, 16.0),
    (456_000.0, 16.0),
)


@overload
def reducer_rating_speed(torque_rating: float) -> float: ...
@overload
def reducer_rating_speed(torque_rating: ArrayLike) -> FloatArray: ...
def reducer_rating_speed(torque_rating: ArrayLike) -> FloatOrArray:
    """Nominal pumping speed on which a reducer's torque rating is based, strokes/min.

    API Spec 11E §4.4.3: 20 strokes/min up to and including the 320,000 in·lbf size; for
    larger reducers 16 (456,000 and 640,000 in·lbf), 15 (912,000), 14 (1,280,000), 13
    (1,824,000) and 11 strokes/min (2,560,000 in·lbf and larger). A rating between two
    standard sizes takes the speed of the largest standard size it reaches; one above
    320,000 in·lbf but below 456,000 takes 16.

    Parameters
    ----------
    torque_rating
        Peak torque rating of the gear reducer, N·m.

    Returns
    -------
    float or ndarray
        Nominal pumping speed of the rating, strokes/min (an array for an array of
        ratings).

    Raises
    ------
    InvalidInputError
        If a rating is not a positive finite number.
    """
    t = as_array(torque_rating, "torque_rating") / _INLBF
    if not np.all((t > 0.0) & np.isfinite(t)):
        msg = "torque_rating must be positive and finite"
        raise InvalidInputError(msg)
    # Relative tolerance so that a rating converted from in·lbf falls on its size.
    eps = 1e-9
    speed = np.where(t <= 320_000.0 * (1.0 + eps), 20.0, 16.0)
    for size, spm in reversed(_RATING_SPEEDS):  # ascending sizes: larger ones override
        speed = np.where(t >= size * (1.0 - eps), spm, speed)
    return to_output(speed)


@dataclass(frozen=True, slots=True)
class UnitRating(Input):
    """Ratings of a beam pumping unit (API Spec 11E designation). SI units.

    Attributes
    ----------
    torque_rating
        Peak torque rating of the gear reducer, N·m.
    structure_capacity
        Maximum polished-rod load allowed on the structure, N.
    max_stroke
        Longest polished-rod stroke available, m.
    geometry_letter
        Geometry letter(s) of the designation (``"C"``, ``"B"``, ``"A"``, ``"M"``,
        ``"RM"``), or ``""`` when absent. The geometry that the letter stands for is
        :attr:`unit_geometry`.
    reduction_letter
        Letter for the gear reduction (``"D"`` for double reduction), or ``""``.
    """

    torque_rating: float = field(metadata=of_kind("torque"))
    structure_capacity: float = field(metadata=of_kind("force"))
    max_stroke: float = field(metadata=of_kind("length"))
    geometry_letter: str = ""
    reduction_letter: str = ""

    def __post_init__(self) -> None:
        number_field(self, "torque_rating", positive=True)
        number_field(self, "structure_capacity", positive=True)
        number_field(self, "max_stroke", positive=True)

    @property
    def unit_geometry(self) -> UnitGeometry | None:
        """Geometry of the unit, as :class:`~rodlift.rodpump.PumpingUnit` names it.

        ``"class_i"``, ``"class_iii"`` or ``"air_balanced"``, for
        :func:`critical_pumping_speed`; ``None`` if the designation has no geometry
        letter or one without a critical-speed constant (``"RM"``).
        """
        return _GEOMETRY_LETTERS.get(self.geometry_letter)


renamed_field(UnitRating, "geometry", "geometry_letter", since="0.6.0", removal="2.0")
renamed_field(UnitRating, "reduction", "reduction_letter", since="0.6.0", removal="2.0")
renamed_attribute(UnitRating, "critical_speed_unit", "unit_geometry", since="0.6.0", removal="2.0")


# White space around the first hyphen is one run and a second one after a hyphen only: as
# two runs with nothing between them, a long run was divided between them in every way
# before a text was refused, in a time that grew with the square of its length (#432).
_DESIGNATION = re.compile(
    r"^(?:(?P<geo>RM|[A-Z])\s*(?:-\s*)?)?(?P<torque>\d+(?:\.\d+)?)(?P<red>[A-Z]?)"
    r"\s*-\s*(?P<structure>\d+)\s*-\s*(?P<stroke>\d+)$"
)


def parse_unit_designation(designation: str) -> UnitRating:
    """Ratings from an API Spec 11E pumping-unit designation such as ``"C-228D-213-86"``.

    The groups are the geometry letter(s) (B beam-balanced and C crank-balanced
    conventional, A air-balanced, M front-mounted Class III with crank counterbalance, RM
    Class I with a phased crank; optional, API Spec 11E
    Table 2 omits it), the reducer peak torque rating in thousands of in·lbf with a
    letter for the gear reduction (optional), the structure capacity in hundreds of lbf,
    and the maximum stroke in inches (Takacs 2015, §3.7.4).

    Parameters
    ----------
    designation
        Unit designation, e.g. ``"C-228D-213-86"`` (case and surrounding spaces are
        ignored; the geometry and reduction letters are optional).

    Returns
    -------
    UnitRating
        Peak torque rating (N·m), structure capacity (N) and maximum stroke (m),
        converted to SI, with the geometry and reduction letters.

    Raises
    ------
    InvalidInputError
        If ``designation`` is not text, cannot be read, or has an unknown geometry
        letter.

    Examples
    --------
    >>> from rodlift import units
    >>> r = parse_unit_designation("M-320D-213-120")  # Takacs Example 3.15
    >>> round(r.torque_rating / units.IN_LBF), round(r.structure_capacity / units.LBF)
    (320000, 21300)
    >>> round(r.max_stroke / units.INCH), r.geometry_letter, r.reduction_letter
    (120, 'M', 'D')
    """
    text: object = designation  # typed as text, but given by a user
    if not isinstance(text, str):
        msg = f"designation must be text such as 'C-228D-213-86', got {short(text)}"
        raise InvalidInputError(msg)
    m = _DESIGNATION.match(text.strip().upper().replace("–", "-"))
    if m is None:
        given = short(text)
        if given != repr(text):  # without its middle
            given += f", of {len(text)} characters"
        msg = f"cannot read pumping-unit designation {given} (e.g. 'C-228D-213-86')"
        raise InvalidInputError(msg)
    geometry = m.group("geo") or ""
    if geometry and geometry not in _GEOMETRY_LETTERS:
        msg = f"unknown geometry letter {geometry!r}; valid: {', '.join(_GEOMETRY_LETTERS)}"
        raise InvalidInputError(msg)
    return UnitRating(
        torque_rating=float(m.group("torque")) * 1000.0 * _INLBF,
        structure_capacity=float(m.group("structure")) * 100.0 * _LBF,
        max_stroke=float(m.group("stroke")) * units.INCH,
        geometry_letter=geometry,
        reduction_letter=m.group("red"),
    )


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True)
class PumpingUnitCheck(Result):
    """Loading of a pumping unit relative to its ratings (percent where stated).

    Attributes
    ----------
    torque_loading_percent
        Largest absolute net gearbox torque over the cycle, percent of the torque
        rating (NaN without a torque analysis).
    structure_loading_percent
        Peak polished-rod load, percent of the structure capacity.
    stroke_loading_percent
        Polished-rod stroke of the card, percent of the maximum stroke.
    critical_speed
        Critical pumping speed for the stroke (Takacs Eq. 5.4), strokes/min (NaN when
        the unit type is unknown).
    rating_speed
        Nominal speed of the reducer rating (API Spec 11E §4.4.3), strokes/min.
    speed_loading_percent
        Pumping speed, percent of the lower of the two speeds (NaN without a speed).
    """

    _: KW_ONLY
    torque_loading_percent: float = field(metadata=of_kind(None))
    structure_loading_percent: float = field(metadata=of_kind(None))
    stroke_loading_percent: float = field(metadata=of_kind(None))
    critical_speed: float = field(metadata=of_kind("pumping_speed"))
    rating_speed: float = field(metadata=of_kind("pumping_speed"))
    speed_loading_percent: float = field(metadata=of_kind(None))

    @property
    def ok(self) -> bool:
        """Whether no available loading exceeds 100 %.

        The stroke may exceed the designation's by up to 5 %: that figure is nominal, and
        the exact stroke of the longest crank hole differs from it by a few percent (88 in
        for the C-228D-213-86 unit of Takacs' Example 4.12).
        """
        within = [
            self.torque_loading_percent <= 100.0,
            self.structure_loading_percent <= 100.0,
            self.stroke_loading_percent <= 105.0,
            self.speed_loading_percent <= 100.0,
        ]
        values = (
            self.torque_loading_percent,
            self.structure_loading_percent,
            self.stroke_loading_percent,
            self.speed_loading_percent,
        )
        return all(w for w, v in zip(within, values, strict=True) if not math.isnan(v))


def _check_linkage(
    rating: UnitRating, geometry: UnitGeometry | None, result: RodPumpResult
) -> None:
    """Refuse a geometry that is not that of the unit the card was simulated with."""
    if not isinstance(result.motion, PumpingUnit):
        return  # a card of a measured motion, or one built by hand, carries no unit
    simulated = result.motion.geometry
    named = geometry if geometry is not None else _LETTER_LINKAGE.get(rating.geometry_letter)
    if named is None or named == simulated:
        return
    given = (
        f"geometry = {geometry!r}"
        if geometry is not None
        else f"the geometry letter {rating.geometry_letter!r} of the designation"
    )
    msg = (
        f"{given} names the geometry {named!r}, but the card was simulated with a unit of "
        f"geometry {simulated!r}: the critical speed and the loads of one unit say nothing "
        "of the other"
    )
    raise InvalidInputError(msg)


@renamed_arguments(since="0.6.0", removal="2.0", unit="geometry")
def check_pumping_unit(
    rating: UnitRating | str,
    result: RodPumpResult,
    torque: TorqueAnalysis | None = None,
    *,
    strokes_per_minute: float | None = None,
    geometry: UnitGeometry | None = None,
) -> PumpingUnitCheck:
    """Compare a simulated card (and its torque analysis) with a pumping unit's ratings.

    Parameters
    ----------
    rating
        :class:`UnitRating` or an API Spec 11E designation string.
    result
        Result of :func:`~rodlift.rodpump.simulate` (peak polished-rod load and stroke).
        A result of :func:`~rodlift.rodpump.diagnose` is refused: it does not keep the
        surface card and the speed that it was diagnosed from.
    torque
        Result of :func:`~rodlift.rodpump.torque_analysis` for the card, if available.
    strokes_per_minute
        Pumping speed, strokes/min, for the speed check. By default that of the result
        (``result.strokes_per_minute``, which :func:`~rodlift.rodpump.simulate` sets);
        another speed than the one the card was simulated at is refused.
    geometry
        Geometry of the unit for the critical speed (``"class_i"``, ``"class_iii"`` or
        ``"air_balanced"``); by default from the geometry letter of the designation.

    Returns
    -------
    PumpingUnitCheck
        Torque, structure, stroke and speed loadings, percent of the ratings, with the
        critical and rating speeds, strokes/min. Loadings that cannot be evaluated (no
        torque analysis; no speed, for a result built by hand without one) are NaN.

    Raises
    ------
    InvalidInputError
        If the designation cannot be read or has an unknown geometry letter (see
        :func:`parse_unit_designation`), or ``geometry`` is unknown; if
        ``strokes_per_minute`` is not positive, or is not the speed that the result was
        simulated at; or if the geometry letter of the designation, or ``geometry``, is
        not the geometry of the pumping unit that the result was simulated with. If
        ``result`` is not a result of :func:`~rodlift.rodpump.simulate`: a card of
        :func:`~rodlift.rodpump.diagnose` cannot be checked against a unit.

    Examples
    --------
    The guide "Designing a rod-pumped well" checks each candidate design against a
    C-228D-213-86 unit:
    ``check_pumping_unit("C-228D-213-86", result, torque, strokes_per_minute=speed)``.
    """
    if isinstance(rating, str):
        rating = parse_unit_designation(rating)
    _require_simulated(
        result,
        keeps="the surface card and the pumping speed that the check of a unit reads",
        instead="A measured card cannot be checked against a unit yet",
    )
    if geometry is not None:
        # Before the comparison with the unit of the card, which would call an unknown
        # name the geometry of another unit (issue #357).
        _require_geometry(geometry)
    _check_linkage(rating, geometry, result)
    kind = geometry if geometry is not None else rating.unit_geometry
    stroke = float(np.nanmax(result.surface_position) - np.nanmin(result.surface_position))
    if torque is None:
        torque_pct = math.nan
    else:
        peak = max(abs(torque.peak), abs(torque.minimum))
        torque_pct = 100.0 * peak / rating.torque_rating
    critical = float(critical_pumping_speed(stroke, kind)) if kind is not None else math.nan
    rating_speed = float(reducer_rating_speed(rating.torque_rating))
    simulated = result.strokes_per_minute
    if strokes_per_minute is None and math.isfinite(simulated):
        strokes_per_minute = simulated
    if strokes_per_minute is None:
        speed_pct = math.nan
    else:
        strokes_per_minute = require_number("strokes_per_minute", strokes_per_minute, positive=True)
        if math.isfinite(simulated) and not math.isclose(strokes_per_minute, simulated):
            msg = (
                f"strokes_per_minute = {strokes_per_minute!r} is not the speed that the "
                f"result was simulated at, {simulated!r} strokes/min: the card of one "
                "speed says nothing of the loads at another"
            )
            raise InvalidInputError(msg)
        limit = np.nanmin([critical, rating_speed])
        speed_pct = 100.0 * strokes_per_minute / float(limit)
    return PumpingUnitCheck(
        torque_loading_percent=torque_pct,
        structure_loading_percent=100.0 * result.peak_polished_rod_load / rating.structure_capacity,
        stroke_loading_percent=100.0 * stroke / rating.max_stroke,
        critical_speed=critical,
        rating_speed=rating_speed,
        speed_loading_percent=speed_pct,
    )


if TYPE_CHECKING:
    CriticalSpeedUnit: TypeAlias = UnitGeometry
else:
    __getattr__ = deprecated_names(
        __name__,
        since="0.6.0",
        removal="2.0",
        renamed={"CriticalSpeedUnit": "rodlift.rodpump.UnitGeometry"},
    )
