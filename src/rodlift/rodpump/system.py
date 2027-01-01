"""A rod-pumped well as one object, and the numerical options of its simulation.

:func:`~rodlift.rodpump.simulate` and :func:`~rodlift.nodal.rod_pump_operating_point`
take the five parts of the well one by one, or a :class:`RodPumpSystem` that holds them.
The numerical choices, which are the same from one run to the next of a study, go in a
:class:`SimulationOptions`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from rodlift._data import Input
from rodlift._kinds import of_kind
from rodlift._validate import number_field, require_integer
from rodlift.exceptions import InvalidInputError
from rodlift.flow import CorrelationMethod
from rodlift.pvt import BlackOil
from rodlift.rodpump.intake import WATER_COMPRESSIBILITY
from rodlift.rodpump.kinematics import PolishedRodMotion
from rodlift.rodpump.model import Pump, RodString, Tubing
from rodlift.traverse.geometry import COMMERCIAL_STEEL_ROUGHNESS

__all__ = ["RodPumpSystem", "SimulationOptions"]


@dataclass(frozen=True, slots=True, kw_only=True)
class RodPumpSystem(Input):
    """The parts of a rod-pumped well that a simulation needs.

    Attributes
    ----------
    rods
        Rod string, from the surface down to the pump.
    tubing
        Tubing string.
    pump
        Downhole pump.
    motion
        Polished-rod motion: a :class:`~rodlift.rodpump.PumpingUnit`, a
        :class:`~rodlift.rodpump.SurfaceMotion`, or an object of your own with the
        members of :class:`~rodlift.rodpump.PolishedRodMotion`.
    fluid
        Produced fluid.

    Examples
    --------
    ``dataclasses.replace`` gives the same well with one part changed, for a study:

    >>> import dataclasses
    >>> from rodlift import units
    >>> from rodlift.pvt import BlackOil
    >>> from rodlift.rodpump import (
    ...     Pump, RodPumpSystem, RodSection, RodString, SurfaceMotion, Tubing,
    ... )
    >>> inch = units.INCH
    >>> well = RodPumpSystem(
    ...     rods=RodString(
    ...         (RodSection(length=900.0, diameter=0.875 * inch),),
    ...         polished_rod_diameter=1.25 * inch,
    ...     ),
    ...     tubing=Tubing(inner_diameter=2.441 * inch, outer_diameter=2.875 * inch),
    ...     pump=Pump(plunger_diameter=1.5 * inch, dead_space=0.1),
    ...     motion=SurfaceMotion.harmonic(stroke_length=2.0, strokes_per_minute=8.0),
    ...     fluid=BlackOil(api=30.0, gas_sg=0.7, gor=20.0, water_cut=0.5),
    ... )
    >>> faster = dataclasses.replace(
    ...     well, motion=SurfaceMotion.harmonic(stroke_length=2.0, strokes_per_minute=10.0)
    ... )
    >>> faster.motion.strokes_per_minute
    10.0
    >>> faster.rods is well.rods
    True
    """

    rods: RodString
    tubing: Tubing
    pump: Pump
    motion: PolishedRodMotion
    fluid: BlackOil


@dataclass(frozen=True, slots=True, kw_only=True)
class SimulationOptions(Input):
    """Numerical choices of :func:`~rodlift.rodpump.simulate`.

    That each is a number, or an integer, is checked here; the values are checked by the
    function that uses them.

    Attributes
    ----------
    points_per_cycle
        Time steps in one pumping cycle. Default: chosen for the rod string and the
        pumping speed (:func:`~rodlift.rodpump.default_points_per_cycle`).
    cycles
        Number of cycles to simulate. Default: until the cycle repeats.
    damping_factor
        Dimensionless factor of the viscous damping of the rods.
    water_compressibility
        Compressibility of the water in the pump chamber, 1/Pa.
    tubing_correlation
        Pressure-gradient correlation of the tubing traverse that gives the discharge
        pressure, when it is not given (:func:`~rodlift.rodpump.discharge_pressure`).
        Default ``"aziz_govier_fogarasi"``, the closest of the methods for wells to
        measured slow wells. Its paper tests it in bubble and slug flow: where its map
        has mist flow, as in a fast well or in one with much gas at a low pressure, its
        pressure drop was too low in most of the measured wells that have it, and it
        warns (*Scope and limitations*, *Mist flow of Aziz, Govier & Fogarasi*).
    tubing_roughness
        Absolute roughness of the tubing in that traverse, m (default: commercial steel,
        0.0457 mm, :data:`~rodlift.traverse.geometry.COMMERCIAL_STEEL_ROUGHNESS`, as for any pipe).
    """

    points_per_cycle: int | None = field(default=None, metadata=of_kind(None))
    cycles: int | None = field(default=None, metadata=of_kind(None))
    damping_factor: float = field(default=0.05, metadata=of_kind(None))
    water_compressibility: float = field(
        default=WATER_COMPRESSIBILITY, metadata=of_kind("compressibility")
    )
    tubing_correlation: CorrelationMethod = "aziz_govier_fogarasi"
    tubing_roughness: float = field(default=COMMERCIAL_STEEL_ROUGHNESS, metadata=of_kind("length"))

    def __post_init__(self) -> None:
        for name in ("points_per_cycle", "cycles"):
            if getattr(self, name) is not None:
                require_integer(name, getattr(self, name))
        for name in ("damping_factor", "water_compressibility", "tubing_roughness"):
            number_field(self, name, finite=False)


def _as_system(
    rods: RodString | RodPumpSystem,
    tubing: Tubing | None,
    pump: Pump | None,
    motion: PolishedRodMotion | None,
    fluid: BlackOil | None,
) -> RodPumpSystem:
    """The well, given as one object or as its five parts (internal)."""
    rest = (tubing, pump, motion, fluid)
    if isinstance(rods, RodPumpSystem):
        if any(part is not None for part in rest):
            msg = (
                "give a RodPumpSystem alone, or rods, tubing, pump, motion and fluid: "
                "the system already holds the other four"
            )
            raise InvalidInputError(msg)
        return rods
    if tubing is None or pump is None or motion is None or fluid is None:
        msg = "give rods, tubing, pump, motion and fluid, or a RodPumpSystem that holds them"
        raise InvalidInputError(msg)
    return RodPumpSystem(rods=rods, tubing=tubing, pump=pump, motion=motion, fluid=fluid)


def _as_options(options: SimulationOptions | None, **given: object) -> SimulationOptions:
    """The options, given as one object or as the keywords of the function (internal).

    ``given`` holds the keywords of the function that are also fields of the options: with
    an options object, each of them must have been left at its default.
    """
    if options is None:
        return SimulationOptions(**given)  # type: ignore[arg-type]
    default = SimulationOptions()
    both = [name for name, value in given.items() if value != getattr(default, name)]
    if both:
        msg = (
            f"{', '.join(both)} given together with options: set "
            f"{'it' if len(both) == 1 else 'them'} in the SimulationOptions"
        )
        raise InvalidInputError(msg)
    return options
