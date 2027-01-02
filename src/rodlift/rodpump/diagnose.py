"""Diagnostic analysis: the downhole (pump) card from a measured surface card.

The measured polished-rod position and load over one pumping cycle are the two boundary
conditions at the top of Gibbs' damped wave equation [Gibbs1963]_

``ρ A (∂²u/∂t² + c ∂u/∂t) = ∂/∂x (E A ∂u/∂x)``,

which is solved downward to the pump. Two methods are provided:

* ``"finite_difference"`` (default): Everitt and Jennings' space-marching finite
  differences [EverittJennings1992]_ (their Eq. 3), with the time series treated as
  periodic, a central difference for the damping term, half-cell (second-order) start
  and load formulas, and lumped node masses at taper junctions. The grid spacing of
  each section satisfies their stability limit ``Δx ≤ a Δt`` (their Eq. 9), and taper
  junctions are grid nodes.
* ``"fourier"``: Gibbs and Neely's Fourier-series solution [GibbsNeely1966]_, written as
  a transfer of the harmonic amplitudes of displacement and load through each section
  (exact for the continuous equation). ``fourier_terms`` truncates the series, which
  filters noise but rounds the corners of the card.

Both methods amplify the short waves of the polished-rod position: a harmonic of the
position enters the pump load multiplied by its frequency, and by a factor that grows
with the damping and the depth. In a measured card those short waves are noise, since
the motion that a pumping unit gives the polished rod is smooth: 10 harmonics describe
it within a millionth of the stroke for a beam unit. So only the first
``position_harmonics`` of the position are used, 20 by default; the load keeps all of
its harmonics, which carry the corners of the pump card and whose noise is not
amplified.

Loads are split into a static part in equilibrium with gravity and the fluid pressure and
a dynamic part that obeys the wave equation. The static part is that of
:func:`~rodlift.rodpump.simulate`: the rod weight in air (times the string's weight
factor), the pressure of a linear tubing-pressure profile on the pump end and on each
change of rod area, and the wellhead pressure on the polished-rod shoulder. The pump
load is therefore the true load on the bottom rod (tension positive, buoyancy
included), directly comparable with a predicted card. The damping coefficient is
constant over the cycle.

References
----------
.. [Gibbs1963] Gibbs, S.G. (1963). "Predicting the behavior of sucker-rod pumping
   systems." *J. Pet. Technol.*, 15(7), 769-778.
.. [GibbsNeely1966] Gibbs, S.G. and Neely, A.B. (1966). "Computer diagnosis of down-hole
   conditions in sucker rod pumping wells." *J. Pet. Technol.*, 18(1), 91-98.
.. [EverittJennings1992] Everitt, T.A. and Jennings, J.W. (1992). "An improved
   finite-difference calculation of downhole dynamometer cards for sucker-rod pumps."
   *SPE Production Engineering*, 7(1), 121-127.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator
from dataclasses import KW_ONLY, dataclass, field
from functools import lru_cache
from typing import Final, Literal, TypeAlias

import numpy as np
from numpy.typing import ArrayLike, NDArray

from rodlift import units
from rodlift._deprecate import keyword_only_fields, renamed_attribute
from rodlift._echo import short
from rodlift._kinds import of_kind
from rodlift._report import once, report
from rodlift._results import Result, frozen, read_only
from rodlift._typing import FloatArray, as_array
from rodlift._validate import (
    check_pressure,
    require_count,
    require_finite,
    require_number,
    require_scale,
)
from rodlift.exceptions import InvalidInputError, SimulationWarning, UnitsWarning
from rodlift.rodpump.model import RodString, _check_travel

__all__ = ["DiagnosticMethod", "DiagnosticResult", "diagnose", "estimate_damping"]

DiagnosticMethod: TypeAlias = Literal["finite_difference", "fourier"]
"""Methods of :func:`diagnose` (see the module description)."""
_METHODS: Final[tuple[str, ...]] = ("finite_difference", "fourier")
_G: float = 9.80665
_P_ATM: float = units.P_STANDARD
_MIN_CARD_POINTS = 8
"""Fewest points of a surface card that :func:`diagnose` takes."""
_CLOSING_POINTS = 24
"""Fewest points of a card whose closing is checked. With fewer, a parabola through three
of them does not follow the motion, and a whole card can read as an open one."""
_OPEN_PART = 0.01
"""Part of a cycle, missing or repeated where the card closes, from which it is reported:
1 % puts an error of 1 to 7 % of the fluid load (rms) into the pump card."""
_OPEN_FACTOR = 3.0
"""How many times the reading where the card closes has to exceed the largest reading
between two neighbours inside it, which holds the noise of the position and the corners
of the motion."""


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True, eq=False, repr=False)
class DiagnosticResult(Result):
    """Result of :func:`diagnose`. SI units; arrays over one cycle at the input times.

    Attributes
    ----------
    pump_position
        Plunger position, m (upward; relative, its lowest point at 0).
    pump_load
        Load on the bottom rod, N (tension positive, buoyancy included).
    depth
        Depth of the points of the load envelope, m, from the surface (0) down to the
        pump: the nodes of the grid. The end of a rod section appears twice, with the
        loads just above and just below it (they differ by the fluid pressure on the
        shoulder), as in :class:`~rodlift.rodpump.RodPumpResult`.
    min_load, max_load
        Smallest and largest axial load at each depth over the cycle, N. At the surface
        that of the top rod: the polished-rod load plus the force of the wellhead
        pressure on the shoulder of the polished rod.
    min_stress, max_stress
        Corresponding stresses, Pa (each load over the cross-section of its rod).
    min_effective_load
        Minimum effective load at each depth, N: ``min_load`` plus the tubing fluid
        pressure there (gauge, the linear profile of the static loads) times the
        cross-section of the rod. A rod tends to buckle where it is negative; the true
        load also holds the hydrostatic pressure on the rod's lower end, which cannot
        buckle it. ``None`` for a result built without it.
    damping_coefficient
        Damping coefficient used, 1/s.
    polished_rod_power, pump_power
        Mean power of the surface and pump cards (card area over the period), W.
    """

    _: KW_ONLY
    pump_position: FloatArray = field(metadata=of_kind("length"))
    pump_load: FloatArray = field(metadata=of_kind("force"))
    depth: FloatArray = field(metadata=of_kind("length"))
    min_load: FloatArray = field(metadata=of_kind("force"))
    max_load: FloatArray = field(metadata=of_kind("force"))
    min_stress: FloatArray = field(metadata=of_kind("stress"))
    max_stress: FloatArray = field(metadata=of_kind("stress"))
    damping_coefficient: float = field(metadata=of_kind("damping_coefficient"))
    polished_rod_power: float = field(metadata=of_kind("power"))
    pump_power: float = field(metadata=of_kind("power"))
    min_effective_load: FloatArray | None = field(default=None, metadata=of_kind("force"))

    def __post_init__(self) -> None:
        read_only(self)

    @property
    def plunger_travel(self) -> float:
        """Travel of the plunger in the cycle, relative to the ground, m.

        The range of ``pump_position``, which :func:`~rodlift.rodpump.read_pump_card`
        gives under the same name. :func:`diagnose` is not given the tubing, so this is
        not the stroke relative to the pump barrel that ``RodPumpResult.pump_stroke``
        is, the ``gross_stroke`` of that reading. With anchored tubing the two agree.
        With unanchored tubing the barrel moves with the tubing, and they differ: in a
        well of 1,300 m with unanchored 2⅞-in. tubing at 8 strokes/min, the plunger
        travels 2.04 m and its stroke in the barrel is 1.95 m.

        Up to rodlift 1.1 its name was ``pump_stroke``, that of the stroke in the barrel
        in a simulation result. That name still gives the travel, with a
        ``DeprecationWarning``, until rodlift 2.0.
        """
        return float(np.ptp(self.pump_position))


# One name for one quantity (#511): ``pump_stroke`` is the stroke in the barrel, which a
# diagnosis does not have.
renamed_attribute(DiagnosticResult, "pump_stroke", "plunger_travel", since="1.2.0", removal="2.0")


def _ddt(v: FloatArray, dt: float) -> FloatArray:
    """Periodic central first derivative along the last axis."""
    return (np.roll(v, -1, -1) - np.roll(v, 1, -1)) / (2.0 * dt)


def _operator(v: FloatArray, dt: float, c: float) -> FloatArray:
    """``∂²v/∂t² + c ∂v/∂t`` with periodic central differences."""
    d2 = (np.roll(v, -1, -1) - 2.0 * v + np.roll(v, 1, -1)) / dt**2
    return d2 + c * _ddt(v, dt)


def _first_harmonics(v: FloatArray, harmonics: int | None) -> FloatArray:
    """The periodic series ``v`` with only its mean and its first ``harmonics`` harmonics."""
    spec = np.fft.rfft(v)
    if harmonics is None or harmonics >= spec.size - 1:
        return v
    spec[harmonics + 1 :] = 0.0
    return np.asarray(np.fft.irfft(spec, v.size), dtype=float)


def _resample(v: FloatArray, n_new: int) -> FloatArray:
    """Band-limited periodic resampling (exact for trigonometric polynomials)."""
    n = v.size
    if n_new == n:
        return v.copy()
    spec = np.fft.rfft(v)
    out = np.zeros(n_new // 2 + 1, dtype=complex)
    k = min(spec.size, out.size)
    out[:k] = spec[:k]
    if n % 2 == 0 and k == spec.size and n_new > n:
        out[k - 1] *= 0.5  # the old Nyquist term becomes a pair of ± frequencies
    return np.asarray(np.fft.irfft(out, n_new) * (n_new / n), dtype=float)


@dataclass(frozen=True, slots=True)
class _Grid:
    dx: FloatArray  # segment lengths, surface first
    area: FloatArray  # segment cross sections
    depth: FloatArray  # node depths (one more than segments)
    junctions: list[int]  # nodes where one section ends and the next begins


def _grid(rods: RodString, dt: float) -> _Grid:
    step = rods.sound_speed * dt
    dx: list[float] = []
    area: list[float] = []
    depth = [np.zeros(1)]
    junctions: list[int] = []
    top = 0.0
    for sec in rods.sections:
        m = max(math.ceil(sec.length / step - 1e-9), 1)
        dx += [sec.length / m] * m
        area += [sec.area] * m
        # The ends of the sections at the sums of their lengths, as in ``rods.length``.
        depth.append(top + sec.length * (np.arange(1, m + 1) / m))
        top += sec.length
        junctions.append(len(dx))
    return _Grid(np.asarray(dx), np.asarray(area), np.concatenate(depth), junctions[:-1])


def _static_loads(
    rods: RodString, grid: _Grid, gauge: FloatArray, wellhead_pressure: float
) -> tuple[float, FloatArray]:
    """Force of the wellhead pressure on the polished rod, and static load above each node, N.

    ``gauge`` is the gauge pressure in the tubing at each node, Pa. The load at the
    surface node is that of the top rod. The wellhead pressure pushes up on the shoulder
    between the polished rod and the top rod, so the polished-rod load is the load of
    the top rod plus the first value returned, which is negative under pressure.
    """
    # Pressure forces on the pump end and on each change of area, at their nodes.
    step = np.zeros(grid.depth.size)
    step[-1] = -gauge[-1] * rods.sections[-1].area
    for j, upper, lower in zip(grid.junctions, rods.sections[:-1], rods.sections[1:], strict=True):
        step[j] = -gauge[j] * (upper.area - lower.area)
    weight = rods.density * rods.weight_factor * _G * grid.area * grid.dx  # per segment
    below = np.concatenate((np.cumsum(weight[::-1])[::-1], [0.0]))  # rods below each node
    profile = below + np.cumsum(step[::-1])[::-1]  # forces at the node and below it
    a_pr = math.pi * rods.polished_rod_diameter**2 / 4.0
    shoulder = -(wellhead_pressure - _P_ATM) * (a_pr - rods.sections[0].area)
    return shoulder, profile


def _march(
    grid: _Grid, rods: RodString, u0: FloatArray, d0: FloatArray, dt: float, c: float
) -> Iterator[tuple[FloatArray, FloatArray]]:
    """Displacement (down) and dynamic load at each node below the surface, from the top.

    Everitt-Jennings marching, which needs the node above the next one and the load
    between them: the others are not kept, and the memory does not grow with their number
    (issue #448). The load is carried down, and not taken from the stretch of the segment
    above, which is the same number: the stretch of a short segment is the difference of
    two displacements that agree in most of their digits (issue #437).
    """
    k = rods.elastic_modulus * grid.area / grid.dx
    mass = rods.density * grid.area * grid.dx
    n_seg = grid.dx.size
    force = d0 + 0.5 * mass[0] * _operator(u0, dt, c)  # in the middle of the segment
    u = u0 + force / k[0]
    for i in range(1, n_seg + 1):
        inertia = _operator(u, dt, c)
        yield u, force + 0.5 * mass[i - 1] * inertia
        if i < n_seg:
            force = force + 0.5 * (mass[i - 1] + mass[i]) * inertia
            u = u + force / k[i]


def _product(a: NDArray[np.complex128], b: NDArray[np.complex128]) -> NDArray[np.complex128]:
    """``a * b``, in real arithmetic, whose rounding does not depend on a place in memory.

    NumPy 1.26 rounds the product of two complex arrays in one way where it lies right
    against one of its factors, and in another way elsewhere, so that two runs of one
    diagnosis could differ in a last bit (issue #436).
    """
    product = np.empty(a.shape, dtype=np.complex128)
    product.real = a.real * b.real - a.imag * b.imag
    product.imag = a.real * b.imag + a.imag * b.real
    return product


def _transfer(
    rods: RodString,
    u0: FloatArray,
    d0: FloatArray,
    period: float,
    c: float,
    terms: int | None,
    grid: _Grid,
) -> Iterator[tuple[FloatArray, FloatArray]]:
    """Displacement (down) and dynamic load at each node below the surface, from the top.

    Gibbs-Neely solution: harmonic amplitudes carried down section by section.
    """
    n = u0.size
    uh, fh = np.fft.rfft(u0), np.fft.rfft(d0)
    harmonic = np.arange(uh.size)
    if terms is not None:
        uh[harmonic > terms] = 0.0
        fh[harmonic > terms] = 0.0
    omega = 2.0 * math.pi * harmonic / period
    a2 = rods.elastic_modulus / rods.density
    lam: NDArray[np.complex128] = np.sqrt((omega**2 - 1j * c * omega) / a2)
    lam[0] = 1.0  # n = 0 is handled separately below
    tops = np.concatenate(([0.0], np.cumsum([s.length for s in rods.sections])))
    ends = [0, *grid.junctions, grid.dx.size]  # the nodes at the ends of the sections
    for sec, top, first, last in zip(rods.sections, tops[:-1], ends[:-1], ends[1:], strict=True):
        ea = rods.elastic_modulus * sec.area
        u_x, f_x = uh, fh  # a section has a node of its own at least
        for x in grid.depth[first + 1 : last + 1] - top:
            cs, sn = np.cos(lam * x), np.sin(lam * x)
            u_x = _product(uh, cs) + _product(fh, sn) / (ea * lam)
            f_x = _product(_product(-ea * lam, sn), uh) + _product(fh, cs)
            u_x[0] = uh[0] + fh[0] * x / ea
            f_x[0] = fh[0]
            yield np.fft.irfft(u_x, n), np.fft.irfft(f_x, n)
        uh, fh = u_x, f_x  # the last point is the bottom of the section


def _reduce(
    nodes: Iterable[tuple[FloatArray, FloatArray]], static: FloatArray, every: int
) -> tuple[FloatArray, FloatArray, FloatArray, FloatArray]:
    """The displacement and the load of the last node, and the extremes of the load of each.

    ``nodes`` gives the displacement and the dynamic load at each node below the surface,
    ``static`` is the static load at each node with the surface, and one point of time in
    ``every`` is a point of the card. The loads of a node over the cycle are let go once
    their extremes are taken: all of them would be an array of nodes by points, which for
    a card of 25,000 points took up to 2.3 GB (issue #448).
    """
    low, high = np.empty(static.size - 1), np.empty(static.size - 1)
    for i, ((displacement, dynamic), at_rest) in enumerate(zip(nodes, static[1:], strict=True)):
        u, load = displacement[::every], dynamic[::every] + at_rest
        low[i], high[i] = load.min(), load.max()
    return u, load, low, high


def _envelope(
    grid: _Grid,
    gauge: FloatArray,
    lowest: FloatArray,
    highest: FloatArray,
    surface: tuple[float, float],
) -> tuple[FloatArray, FloatArray, FloatArray, FloatArray, FloatArray]:
    """Depth, smallest and largest load, rod area and gauge pressure of each envelope point.

    ``lowest`` and ``highest`` are the smallest and largest load over the cycle in the rod
    above each node below the surface, and ``surface`` those of the top rod at the surface
    (larger than the polished-rod load by the wellhead pressure on the polished-rod
    shoulder).
    The end of a section is a second point, with the load in the rod below it: the
    dynamic load is the same on both sides, and the static load differs by the force of
    the fluid pressure on the shoulder between them.
    """
    low = np.concatenate(([surface[0]], lowest))
    high = np.concatenate(([surface[1]], highest))
    area = np.concatenate(([grid.area[0]], grid.area))
    ends = np.asarray(grid.junctions, dtype=np.intp)
    shift = gauge[ends] * (area[ends] - grid.area[ends])
    return (
        np.insert(grid.depth, ends + 1, grid.depth[ends]),
        np.insert(low, ends + 1, low[ends] + shift),
        np.insert(high, ends + 1, high[ends] + shift),
        np.insert(area, ends + 1, grid.area[ends]),
        np.insert(gauge, ends + 1, gauge[ends]),
    )


@lru_cache(maxsize=64)
def _extrapolation(points: int) -> tuple[FloatArray, FloatArray]:
    """Weights of the position and of the speed half a step past the end of a window.

    Those of the parabola that fits the ``points`` positions of the window by least
    squares. The positions are counted from that end of the window inwards, and the speed
    is per step, positive along the count. Computed once for a length of window, and
    read-only.
    """
    t = np.arange(points, dtype=float) / points
    fit = np.linalg.pinv(np.stack([np.ones(points), t, t * t], axis=1))
    x = -0.5 / points
    value = np.array([1.0, x, x * x]) @ fit
    slope = np.array([0.0, 1.0, 2.0 * x]) @ fit / points
    return frozen(value), frozen(slope)


def _phase_gaps(y: FloatArray, points: int) -> tuple[float, float]:
    """Part of a cycle between the two sides of a gap: where the card closes, and inside it.

    Half-way between two neighbours the position and the speed are extrapolated twice,
    from the ``points`` positions before the gap and from those after it. In the units
    of a harmonic motion of the same stroke the pair is a point of a circle, and the
    distance between the two extrapolations is the phase that separates them. Inside a
    card that phase is the noise of the position and what a parabola does not follow of
    the motion; the largest is returned, of gaps a quarter of a window apart from the
    first point of the card to the last.
    """
    n = y.size
    amplitude = float(np.ptp(y)) / 2.0
    value, slope = _extrapolation(points)

    def phase(before: FloatArray, after: FloatArray) -> FloatArray:
        # The window before the gap is counted backwards in time, so its speed changes sign.
        position = (after - before) @ value / amplitude
        speed = (after + before) @ slope / (amplitude * 2.0 * math.pi / n)
        chord = np.minimum(np.hypot(position, speed), 2.0)
        return np.asarray(np.arcsin(chord / 2.0) / math.pi, dtype=float)

    windows = np.lib.stride_tricks.sliding_window_view(y, points)
    last = n - 2 * points  # the gap whose second window ends at the last point
    starts = np.append(np.arange(0, last, max(1, points // 4)), last)
    inside = phase(windows[starts][:, ::-1], windows[starts + points])
    closing = phase(y[: -points - 1 : -1], y[:points])
    return float(closing), float(np.max(inside))


def _open_part(y: FloatArray) -> float | None:
    """Part of a cycle that is missing or repeated where the card closes, or None.

    Read with windows of 3 points, 6, 12 and so on, and of an eighth of the card: the
    short ones resolve a clean card, the long ones average the noise of a measured one.
    A reading counts when it is above the floor and well above the readings inside the
    card; the smallest that counts is returned.
    """
    n = y.size
    if n < _CLOSING_POINTS or float(np.ptp(y)) == 0.0:
        return None
    longest = n // 8
    windows = [3]
    points = 6
    while 2 * points <= longest:
        windows.append(points)
        points *= 2
    if longest > 3:
        windows.append(longest)
    found: list[float] = []
    for points in windows:
        closing, inside = _phase_gaps(y, points)
        if closing > max(_OPEN_PART, _OPEN_FACTOR * inside):
            found.append(closing)
    return min(found, default=None)


def _strokes(y: FloatArray) -> int:
    """How many times the polished rod rises and falls in the card: its largest harmonic."""
    spectrum = np.abs(np.fft.rfft(y - np.mean(y)))
    return int(np.argmax(spectrum[1:])) + 1


def _check_one_cycle(y: FloatArray, period: float) -> None:
    """Report a surface position that is not one whole cycle (issue #276).

    Only the position is read. The motion of the polished rod is smooth, so a jump in it
    is a part of the cycle that is missing or repeated, while the load has corners of its
    own; and a part of a cycle that is missing shows in the position wherever the card
    was cut.
    """
    strokes = _strokes(y)
    if strokes != 1:
        report(
            "the surface card holds more than one pumping cycle: the polished rod rises and "
            f"falls about {strokes} times in it, and the card is taken as one cycle of "
            f"{period:.3g} s (60 / strokes_per_minute). Give one cycle of it",
            SimulationWarning,
        )
    part = _open_part(y)
    if part is not None:
        report(
            "the surface card is not one whole cycle: its last point does not lead back to "
            "its first. The position and the speed of the polished rod jump between them by "
            "what a harmonic motion of the same stroke covers in about "
            f"{100.0 * part:.2g} % of a cycle. The card is taken as periodic, so a part of a "
            "cycle that is missing or repeated can put an error of a large part of the fluid "
            "load into the pump card. Give one whole cycle, without its first point repeated "
            "at the end",
            SimulationWarning,
        )


_LEAST_LOAD: Final = 0.5
"""The mean load of a card is above this part of the weight of the rods in the fluid."""
_BACKWARDS: Final = 0.01
"""The polished rod gives back no more than this part of its load range times its travel."""


def _check_quantities(
    position: FloatArray, load: FloatArray, *, period: float, at_rest: float, power: float
) -> None:
    """Report a surface card that is probably in another unit, or not in the order of time.

    ``at_rest`` is the load on the polished rod of the string at rest with nothing on its
    lower end, the weight of the rods in the fluid, and ``power`` the mean power of the
    polished rod (issue #434).

    Over a whole cycle the forces of inertia and of the damping have no mean, so the mean
    load of the card is that weight and the mean load of the plunger, which hangs on the
    rods where a well is pumped. Of the cards of 6,548 random simulated wells, a quarter of
    them flowing by themselves, none is reported; with their loads in lbf, kgf or kN more
    than 99 of 100 are. The power of the pump is no such sign: it is negative in many sound
    cards of wells that hardly pump, by the damping that was assumed.
    """
    stroke = float(np.ptp(position))
    if stroke == 0.0:
        report(
            "the polished rod does not move in the surface card: the pump card is the stretch "
            "of the rods under the loads alone. Check surface_position",
            SimulationWarning,
        )
    fastest = 0.5 * stroke * (2.0 * math.pi / period) ** 2
    if fastest > _G:
        report(
            f"a stroke of {stroke:.4g} m in the surface card, at {60.0 / period:.4g} strokes a "
            f"minute, takes an acceleration of {fastest:.3g} m/s², above that of gravity, which "
            "the rods do not follow downward; rodlift expects the position in metres (did you "
            "pass inches or feet?)",
            UnitsWarning,
        )
    mean = float(np.mean(load))
    if at_rest > 0.0 and mean < _LEAST_LOAD * at_rest:
        report(
            f"the mean load of the surface card, {mean:.4g} N, is less than half of the weight "
            f"of the rods in the fluid, {at_rest:.4g} N, which hangs on the polished rod; "
            "rodlift expects loads in newtons (did you pass kN, lbf or kgf?)",
            UnitsWarning,
        )
    if power < -_BACKWARDS * float(np.ptp(load)) * stroke / period:
        report(
            f"the polished rod takes {-power:.4g} W out of the well in the surface card, and in "
            "a pumped well it brings power in: the points are not in their order in time, or "
            "the position is not positive upward",
            SimulationWarning,
        )


def diagnose(
    rods: RodString,
    surface_position: ArrayLike,
    surface_load: ArrayLike,
    *,
    strokes_per_minute: float,
    discharge_pressure: float,
    wellhead_pressure: float = _P_ATM,
    damping_factor: float = 0.05,
    damping_coefficient: float | None = None,
    method: DiagnosticMethod = "finite_difference",
    fourier_terms: int | None = None,
    resample: int = 1,
    position_harmonics: int | None = 20,
) -> DiagnosticResult:
    """Pump card and rod-load profile from a surface dynamometer card.

    Parameters
    ----------
    rods
        Rod string (sections from the surface down).
    surface_position, surface_load
        Polished-rod position (m, upward) and load (N) over exactly one pumping cycle,
        equally spaced in time (e.g. ``surface_position`` and ``surface_load`` of
        :class:`~rodlift.rodpump.RodPumpResult`). The point that follows the last one is
        the first: a card whose first point is repeated at the end has one point too
        many.
    strokes_per_minute
        Pumping speed of the measurement, strokes/min.
    discharge_pressure
        Pressure in the tubing at the pump, Pa (absolute); with ``wellhead_pressure`` it
        sets the pressure forces on the pump end and at taper junctions.
    wellhead_pressure
        Tubing-head pressure, Pa (absolute).
    damping_factor
        Gibbs' dimensionless damping factor ``ν``; ``c = π a ν / (2 L)``.
    damping_coefficient
        Damping coefficient ``c``, 1/s (overrides ``damping_factor``); see
        :func:`estimate_damping`.
    method
        ``"finite_difference"`` or ``"fourier"`` (see the module description).
    fourier_terms
        Number of harmonics of position and load kept by the Fourier method (default:
        all). Cutting the load rounds the corners of the pump card; to keep noise in
        the position out, ``position_harmonics`` is enough.
    resample
        Refine the time grid by this factor (band-limited interpolation) before the
        finite-difference march; refines the depth grid too. Results are returned at the
        input times.
    position_harmonics
        Number of harmonics of the polished-rod position that are used, with either
        method; the rest is taken for measurement noise, which the calculation would
        amplify (2 mm of noise on a 1,500-point card otherwise puts an error of 20 to
        40 % of the fluid load into the pump card). The default of 20 keeps the motion
        of a beam pumping unit within a billionth of the stroke. Raise it for a motion
        with sharp reversals, such as that of a long-stroke unit (which 20 harmonics
        describe within about 0.01 % of the stroke); ``None`` uses the position as
        given. The load always keeps all its harmonics.

    Returns
    -------
    DiagnosticResult
        Pump card (plunger position in m, load on the bottom rod in N) at the input
        times, the load and stress envelopes along the rod string (N, Pa), the damping
        coefficient used (1/s) and the mean polished-rod and pump powers (W).

    Raises
    ------
    InvalidInputError
        If the card is not two finite arrays of the same length, of 8 points or more; if
        another input is not physical, or not one that its description takes; or if a
        stress wave takes longer than the cycle of the card to travel the rod string
        (38 km of steel rods at 8 strokes/min).

    Warns
    -----
    SimulationWarning
        If the card is not one whole cycle: the polished rod rises and falls more than
        once in it, or its last point does not lead back to its first, with 1 % of a
        cycle or more missing or repeated between them (see the Notes). Also if the
        polished rod does not move in it, or takes power out of the well, as it does with
        the points in the reverse order of time.
    UnitsWarning
        For numbers that are probably in another unit: a pressure outside 5000 Pa to
        1 GPa, a mean load below half of the weight of the rods in the fluid, and a
        stroke whose acceleration at the pumping speed is above that of gravity.

    See Also
    --------
    estimate_damping : Damping coefficient from the hydraulic power.

    Notes
    -----
    The Getting started page of the documentation has a worked example that computes
    the pump card from a simulated surface card.

    Both methods take the card as periodic, so a card that is not one whole cycle has a
    jump where it closes, which is read as motion. In the card of one simulated well,
    the last 2 % of the cycle missing put an error of 3 % of the fluid load (root mean
    square) into the pump load, and of 16 % at its worst point; the last 10 % missing,
    16 % and 79 %.

    The warning reads the position alone, whose motion is smooth. It extrapolates the
    position and the speed of the polished rod to the place where the card closes, from
    the last points and from the first, and reports the card when the two differ by more
    than a harmonic motion of the same stroke covers in 1 % of its cycle, and by more
    than three times what the same reading finds between neighbours inside the card.
    So it does not see

    - a smaller jump, such as the first point repeated at the end of a card of 200
      points: 0.5 % of a cycle, which put an error of 0.7 to 3.4 % of the fluid load
      (root mean square) into the pump load of five simulated wells. In a card of 50
      points that point is 2 % of a cycle;
    - a jump that the noise of the position hides, or the corners of the motion of a
      long-stroke unit in a card of fewer than about 300 points: both raise the reading
      inside the card;
    - a card of fewer than 24 points, which is not checked;
    - a load that does not close when the position does, or a card that is whole and
      not equally spaced in time.

    And it takes for a jump the start of a whole card at a reversal that is several
    times sharper than the other one, as a long-stroke unit with unequal reversals has.

    The number of points limits the result by itself. Whole cards of five simulated
    wells gave the pump load with an error of up to 1.2 % of the fluid load (root mean
    square) with 200 points, 2.7 % with 100, 4.4 % with 50 and 15 % with 24 by finite
    differences, and of up to 0.5 %, 2 %, 3.6 % and 13 % by the Fourier method.
    """
    y, load = _card(surface_position, surface_load)
    strokes_per_minute, discharge_pressure, wellhead_pressure = _speed_and_pressures(
        strokes_per_minute, discharge_pressure, wellhead_pressure
    )
    if method not in _METHODS:
        msg = f"unknown method {short(method)}"
        raise InvalidInputError(msg)
    require_count("resample", resample)
    for name, count in (
        ("fourier_terms", fourier_terms),
        ("position_harmonics", position_harmonics),
    ):
        if count is not None:
            require_count(name, count)
    damping_factor = require_number("damping_factor", damping_factor, finite=False)
    if damping_coefficient is None:
        require_finite("damping_factor", damping_factor)
        c = math.pi * rods.sound_speed * damping_factor / (2.0 * rods.length)
    else:
        c = require_number("damping_coefficient", damping_coefficient)
    if c < 0.0:
        msg = "damping must be non-negative"
        raise InvalidInputError(msg)
    require_scale("the damping coefficient", c, zero=True)

    period = 60.0 / strokes_per_minute
    _check_travel(rods, period, "the card")
    n = y.size
    given = y
    y = _first_harmonics(y, position_harmonics)
    q = resample if method == "finite_difference" else 1
    dt = period / (n * q)
    grid = _grid(rods, dt)
    # Gauge pressure of the linear tubing-pressure profile at each node.
    gauge = (
        wellhead_pressure
        + (discharge_pressure - wellhead_pressure) * grid.depth / rods.length
        - _P_ATM
    )
    shoulder, static = _static_loads(rods, grid, gauge, wellhead_pressure)
    surface_static = float(static[0] + shoulder)  # polished-rod load at rest
    u0 = _resample(-y, n * q)
    d0 = _resample(load - surface_static, n * q)
    if method == "finite_difference":
        nodes = _march(grid, rods, u0, d0, dt, c)
    else:
        nodes = _transfer(rods, u0, d0, period, c, fourier_terms, grid)

    u, pump_load, lowest, highest = _reduce(nodes, static, q)
    pump_position = -u - float(np.min(-u))
    surface = (float(np.min(load)) - shoulder, float(np.max(load)) - shoulder)  # the top rod
    depth, low, high, area, pressure = _envelope(grid, gauge, lowest, highest, surface)
    dt_out = period / n
    _check_numbers(c, pump_position, pump_load, low, high)
    power = float(np.mean(load * _ddt(y, dt_out)))
    # What is reported comes after every refusal.
    check_pressure("discharge_pressure", discharge_pressure)
    check_pressure("wellhead_pressure", wellhead_pressure)
    _check_quantities(given, load, period=period, at_rest=surface_static, power=power)
    _check_one_cycle(given, period)
    return DiagnosticResult(
        pump_position=pump_position,
        pump_load=pump_load,
        depth=depth,
        min_load=low,
        max_load=high,
        min_stress=low / area,
        max_stress=high / area,
        damping_coefficient=c,
        polished_rod_power=power,
        pump_power=float(np.mean(pump_load * _ddt(pump_position, dt_out))),
        min_effective_load=low + pressure * area,
    )


def _check_numbers(damping: float, *results: FloatArray) -> None:
    """Refuse the diagnosis whose numbers a float does not hold: a wave that grows too much.

    Down the string a diagnosis undoes the damping, so that the wave grows with it.
    """
    if all(bool(np.all(np.isfinite(values))) for values in results):
        return
    msg = (
        f"with a damping coefficient of {damping:.4g} 1/s this card and this rod string give no "
        "finite numbers at the pump: check the damping, the card and the sections of the "
        "string, with their units"
    )
    raise InvalidInputError(msg)


def _card(surface_position: ArrayLike, surface_load: ArrayLike) -> tuple[FloatArray, FloatArray]:
    """The positions and the loads of a surface card as arrays, checked."""
    y = as_array(surface_position, "surface_position")
    load = as_array(surface_load, "surface_load")
    if y.ndim != 1 or y.shape != load.shape or y.size < _MIN_CARD_POINTS:
        msg = "surface_position and surface_load must be 1-D arrays of equal length (>= 8)"
        raise InvalidInputError(msg)
    if not (np.all(np.isfinite(y)) and np.all(np.isfinite(load))):
        msg = "the surface card must be finite (no NaN)"
        raise InvalidInputError(msg)
    for name, values in (("surface_position", y), ("surface_load", load)):
        require_scale(f"the largest {name}", float(np.max(np.abs(values))), zero=True)
    return y, load


def _speed_and_pressures(
    strokes_per_minute: float, discharge_pressure: float, wellhead_pressure: float
) -> tuple[float, float, float]:
    """The pumping speed and the two pressures of a diagnosis, as floats, each positive."""
    numbers = (
        require_number("strokes_per_minute", strokes_per_minute, positive=True),
        require_number("discharge_pressure", discharge_pressure, positive=True),
        require_number("wellhead_pressure", wellhead_pressure, positive=True),
    )
    names = ("strokes_per_minute", "discharge_pressure", "wellhead_pressure")
    for name, value in zip(names, numbers, strict=True):
        require_scale(name, value)
    return numbers


@once  # the card is diagnosed at every damping that is tried, and it is one card
def estimate_damping(
    rods: RodString,
    surface_position: ArrayLike,
    surface_load: ArrayLike,
    *,
    strokes_per_minute: float,
    hydraulic_power: float,
    discharge_pressure: float,
    wellhead_pressure: float = _P_ATM,
    tolerance: float = 1e-3,
    max_iterations: int = 30,
    position_harmonics: int | None = 20,
) -> float:
    """Damping coefficient (1/s) at which the pump-card power equals the hydraulic power.

    The energy balance of Everitt and Jennings [EverittJennings1992]_ (their Eq. 10 and
    Fig. 12): the power lost along the rods is the polished-rod power less the hydraulic
    power ``hydraulic_power`` (W) of the lifted liquid. The pump-card power decreases with
    the damping coefficient; it is matched with a secant iteration (relative
    ``tolerance`` on the power), started from the loss of a string in simple harmonic
    motion, ``c = 2 (P_PR − P_H) T² / (π² M S²)``.

    Parameters
    ----------
    rods
        Rod string (sections from the surface down).
    surface_position, surface_load
        Polished-rod position (m, upward) and load (N) over exactly one pumping cycle,
        equally spaced in time, as in :func:`diagnose`.
    strokes_per_minute
        Pumping speed of the measurement, strokes/min.
    hydraulic_power
        Power delivered to the lifted liquid, W (positive); it must be less than the
        power of the pump card computed without damping.
    discharge_pressure
        Pressure in the tubing at the pump, Pa (absolute).
    wellhead_pressure
        Tubing-head pressure, Pa (absolute).
    tolerance
        Relative tolerance on the match of the pump-card power to ``hydraulic_power``.
    max_iterations
        Largest number of secant iterations.
    position_harmonics
        Number of harmonics of the polished-rod position that are used, as in
        :func:`diagnose` (``None``: all).

    Returns
    -------
    float
        Damping coefficient ``c``, 1/s, to pass to :func:`diagnose` as
        ``damping_coefficient``.

    Raises
    ------
    InvalidInputError
        If ``tolerance`` is not a positive finite number, if the pump card without
        damping carries no more power than ``hydraulic_power``, if the iteration does
        not converge, or for what :func:`diagnose` refuses.

    Warns
    -----
    SimulationWarning
        If the card is not one whole cycle, does not move or takes power out of the well,
        as in :func:`diagnose`, once for the card.
    UnitsWarning
        For numbers that are probably in another unit, as in :func:`diagnose`.

    Notes
    -----
    The surface card is used as in :func:`diagnose` (finite-difference method); see the
    Getting started page of the documentation for a worked example of that function.
    """
    strokes_per_minute, discharge_pressure, wellhead_pressure = _speed_and_pressures(
        strokes_per_minute, discharge_pressure, wellhead_pressure
    )
    hydraulic_power = require_number("hydraulic_power", hydraulic_power, positive=True)
    tolerance = require_number("tolerance", tolerance, positive=True)
    max_iterations = require_count("max_iterations", max_iterations, minimum=0)
    y = as_array(surface_position, "surface_position")
    surface_load = as_array(surface_load, "surface_load")

    def power(c: float) -> float:
        return diagnose(
            rods,
            y,
            surface_load,
            strokes_per_minute=strokes_per_minute,
            discharge_pressure=discharge_pressure,
            wellhead_pressure=wellhead_pressure,
            damping_coefficient=c,
            position_harmonics=position_harmonics,
        ).pump_power

    undamped = power(0.0)
    if undamped <= hydraulic_power:
        msg = "the surface card does not carry more power than the hydraulic power"
        raise InvalidInputError(msg)
    period = 60.0 / strokes_per_minute
    mass = rods.density * sum(s.area * s.length for s in rods.sections)
    stroke = float(np.ptp(_first_harmonics(y, position_harmonics)))
    moved = math.pi**2 * mass * stroke**2
    if moved == 0.0:
        msg = "the polished rod does not move in the surface card: check surface_position"
        raise InvalidInputError(msg)
    c1 = 2.0 * (undamped - hydraulic_power) * period**2 / moved
    c0, p0 = 0.0, undamped - hydraulic_power
    p1 = power(c1) - hydraulic_power
    for _ in range(max_iterations):
        if abs(p1) <= tolerance * hydraulic_power:
            return c1
        if p1 == p0:  # the power does not answer to the damping: no secant
            break
        c0, c1 = c1, max(c1 - p1 * (c1 - c0) / (p1 - p0), 0.5 * c1)
        p0, p1 = p1, power(c1) - hydraulic_power
    msg = "damping estimate did not converge"
    raise InvalidInputError(msg)
