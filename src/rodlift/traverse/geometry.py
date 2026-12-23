"""Pipe and well geometry for pressure traverses."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Final

from rodlift._data import Input
from rodlift._deprecate import keyword_only_after
from rodlift._kinds import of_kind
from rodlift._validate import as_sections, number_field, require_inclination, require_number
from rodlift.exceptions import InvalidInputError
from rodlift.flow.friction import annulus_friction_geometry

__all__ = ["COMMERCIAL_STEEL_ROUGHNESS", "Pipe", "PipeSection"]

COMMERCIAL_STEEL_ROUGHNESS: Final = 4.572e-5
"""Absolute roughness of the wall of a commercial steel pipe, m (0.00015 ft).

The default roughness of every pipe and every tubing of rodlift: :class:`PipeSection`,
:meth:`Pipe.vertical_well`, :meth:`Pipe.straight`,
:func:`~rodlift.rodpump.discharge_pressure` and
:class:`~rodlift.rodpump.SimulationOptions`.
"""


@lru_cache(maxsize=256)
def _friction_geometry(diameter_ratio: float, eccentricity: float) -> float:
    """:func:`annulus_friction_geometry` of one annulus, computed once."""
    return float(annulus_friction_geometry(diameter_ratio, eccentricity))


@dataclass(frozen=True, slots=True, kw_only=True)
class PipeSection(Input):
    """A straight pipe section, or a straight section of an annulus.

    Attributes
    ----------
    length
        Measured length, m.
    inclination
        Angle from horizontal **in the flow direction**, rad (+π/2 for a vertical
        producing well, flow upward).
    diameter
        Inside diameter, m.
    roughness
        Absolute wall roughness, m (default: commercial steel, 0.0457 mm,
        :data:`COMMERCIAL_STEEL_ROUGHNESS`).
    inner_string_diameter
        Outside diameter of a string that runs inside the pipe, m: the rods inside the
        tubing of a pumping well, or the tubing for flow up the casing-tubing annulus.
        Default 0: no string, the flow has the whole pipe. With a string the flow is in
        the annulus around it: the velocities are those over the annulus area (see
        ``area``), and the correlations are evaluated with the hydraulic diameter of
        the annulus (see ``hydraulic_diameter``) in the place of the pipe diameter.
    inner_string_eccentricity
        Where the inner string lies in the pipe, dimensionless: twice the distance
        between the two axes over the difference of the diameters. 0, the default, is a
        string on the axis of the pipe, and 1 one that lies on its wall. It changes the
        friction of laminar flow of one phase (see ``friction_geometry``) and nothing
        else.

    Notes
    -----
    The hydraulic diameter is the usual way to apply pipe correlations to an annulus.
    It leaves out what is particular to one. For the laminar flow of one phase that is
    put back: the friction factor in a concentric annulus is up to 1.5 times that of a
    pipe of the hydraulic diameter, and in an eccentric one it is lower (see
    ``friction_geometry``). Turbulent flow and the flow of gas and liquid together are
    computed with the hydraulic diameter alone; their transitions between flow patterns
    differ in an annulus too.
    """

    length: float = field(metadata=of_kind("length"))
    inclination: float = field(metadata=of_kind("angle"))
    diameter: float = field(metadata=of_kind("length"))
    roughness: float = field(default=COMMERCIAL_STEEL_ROUGHNESS, metadata=of_kind("length"))
    inner_string_diameter: float = field(default=0.0, metadata=of_kind("length"))
    inner_string_eccentricity: float = field(default=0.0, metadata=of_kind(None))

    def __post_init__(self) -> None:
        number_field(self, "length", "section length", positive=True, scaled=True)
        number_field(self, "diameter", "section diameter", positive=True, scaled=True)
        number_field(self, "inclination")
        number_field(self, "roughness")
        number_field(self, "inner_string_diameter")
        if not 0.0 <= self.inner_string_diameter < self.diameter:
            msg = (
                "inner_string_diameter is the outside diameter of a string inside the "
                "pipe, not negative and smaller than the pipe's inside diameter; got "
                f"{self.inner_string_diameter!r} in a pipe of {self.diameter!r}"
            )
            raise InvalidInputError(msg)
        number_field(self, "inner_string_eccentricity")
        if not 0.0 <= self.inner_string_eccentricity <= 1.0:
            msg = (
                "inner_string_eccentricity is 0 for a string on the axis of the pipe and 1 "
                f"for one that lies on its wall; got {self.inner_string_eccentricity!r}"
            )
            raise InvalidInputError(msg)
        if self.inner_string_eccentricity > 0.0 and self.inner_string_diameter == 0.0:
            msg = "inner_string_eccentricity needs an inner_string_diameter"
            raise InvalidInputError(msg)
        require_inclination("inclination", self.inclination)
        if not 0.0 <= self.roughness < self.hydraulic_diameter:
            msg = (
                "roughness is an absolute height in metres, not negative and smaller than "
                f"the diameter; got {self.roughness!r} for a diameter of "
                f"{self.hydraulic_diameter!r}"
            )
            raise InvalidInputError(msg)

    @property
    def area(self) -> float:
        """Cross-sectional area open to the flow, m²: π(D² − d²)/4 around an inner string."""
        return math.pi * (self.diameter**2 - self.inner_string_diameter**2) / 4.0

    @property
    def hydraulic_diameter(self) -> float:
        """Four times the flow area over the wetted perimeter, m: D − d around an inner string."""
        return self.diameter - self.inner_string_diameter

    @property
    def friction_geometry(self) -> float:
        """Friction-geometry parameter of laminar flow, dimensionless: 16 for a pipe.

        The Fanning friction factor of laminar flow is this over the Reynolds number on
        the hydraulic diameter. Around an inner string it is that of
        :func:`rodlift.flow.friction.annulus_friction_geometry`: 23.6 for ⅞ in rods on
        the axis of 2⅞ in tubing, 10.9 for rods that lie on its wall.
        """
        if self.inner_string_diameter == 0.0:
            return 16.0
        return _friction_geometry(
            self.inner_string_diameter / self.diameter, self.inner_string_eccentricity
        )

    @property
    def rise(self) -> float:
        """Elevation gain from inlet to outlet of the section, m."""
        return self.length * math.sin(self.inclination)


@dataclass(frozen=True, slots=True)
class Pipe(Input):
    """A flow path made of straight sections, ordered from **inlet** to **outlet**.

    For a producing well the inlet is the bottom (perforations or pump) and the outlet
    the wellhead; for a pipeline, inlet and outlet follow the flow.

    Attributes
    ----------
    sections
        The straight sections, from inlet to outlet (at least one). A list is taken and
        kept as a tuple.
    """

    sections: tuple[PipeSection, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "sections", as_sections("sections", self.sections, PipeSection))
        if not self.sections:
            msg = "a pipe needs at least one section"
            raise InvalidInputError(msg)

    @classmethod
    @keyword_only_after(3, "roughness", since="0.6.0", removal="2.0")
    def vertical_well(
        cls, depth: float, diameter: float, *, roughness: float = COMMERCIAL_STEEL_ROUGHNESS
    ) -> Pipe:
        """A vertical well of ``depth`` metres, flow upward.

        Parameters
        ----------
        depth
            Depth of the bottom of the well (length of the single vertical section), m.
        diameter
            Inside diameter of the flow conduit, m.
        roughness
            Absolute wall roughness, m (default: commercial steel, 0.0457 mm,
            :data:`COMMERCIAL_STEEL_ROUGHNESS`).

        Returns
        -------
        Pipe
            A pipe with one section inclined +π/2 rad from horizontal, whose inlet is
            the bottom of the well and whose outlet is the wellhead.

        Examples
        --------
        >>> from rodlift.traverse import Pipe
        >>> well = Pipe.vertical_well(depth=2000.0, diameter=0.062)
        >>> len(well.sections)
        1
        >>> well.length, well.rise  # m
        (2000.0, 2000.0)
        """
        depth = require_number("depth", depth, finite=False)
        return cls(
            (
                PipeSection(
                    length=depth, inclination=math.pi / 2, diameter=diameter, roughness=roughness
                ),
            )
        )

    @classmethod
    @keyword_only_after(4, "roughness", since="0.6.0", removal="2.0")
    def straight(
        cls,
        length: float,
        inclination: float,
        diameter: float,
        *,
        roughness: float = COMMERCIAL_STEEL_ROUGHNESS,
    ) -> Pipe:
        """A single straight section.

        Parameters
        ----------
        length
            Measured length, m.
        inclination
            Angle from horizontal in the flow direction, rad (positive for uphill flow,
            within ±π/2).
        diameter
            Inside diameter, m.
        roughness
            Absolute wall roughness, m (default: commercial steel, 0.0457 mm,
            :data:`COMMERCIAL_STEEL_ROUGHNESS`).

        Returns
        -------
        Pipe
            A pipe with one section of the given length, inclination and diameter.
        """
        return cls(
            (
                PipeSection(
                    length=length, inclination=inclination, diameter=diameter, roughness=roughness
                ),
            )
        )

    @property
    def length(self) -> float:
        """Total measured length, m."""
        return sum(s.length for s in self.sections)

    @property
    def rise(self) -> float:
        """Net elevation gain from inlet to outlet, m."""
        return sum(s.rise for s in self.sections)

    @property
    def uphill_rise(self) -> float:
        """Sum of the elevation gains of the uphill sections only, m."""
        return sum(s.rise for s in self.sections if s.rise > 0)
