"""Pipe and well geometry for pressure traverses."""

from __future__ import annotations

import math
from dataclasses import dataclass

from rodlift._validate import require_finite
from rodlift.exceptions import InvalidInputError

__all__ = ["Pipe", "PipeSection"]


@dataclass(frozen=True, slots=True, kw_only=True)
class PipeSection:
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
        Absolute wall roughness, m (default: commercial steel, 0.0457 mm).
    inner_string_diameter
        Outside diameter of a string that runs inside the pipe, m: the rods inside the
        tubing of a pumping well, or the tubing for flow up the casing-tubing annulus.
        Default 0: no string, the flow has the whole pipe. With a string the flow is in
        the annulus around it: the velocities are those over the annulus area (see
        ``area``), and the correlations are evaluated with the hydraulic diameter of
        the annulus (see ``hydraulic_diameter``) in the place of the pipe diameter.

    Notes
    -----
    The hydraulic diameter is the usual way to apply pipe correlations to an annulus.
    It leaves out what is particular to one: the friction factor of laminar flow in a
    concentric annulus is up to 1.5 times that of a pipe of the hydraulic diameter, and
    that of an eccentric one is lower; the transitions between flow patterns differ too.
    """

    length: float
    inclination: float
    diameter: float
    roughness: float = 4.572e-5
    inner_string_diameter: float = 0.0

    def __post_init__(self) -> None:
        require_finite("section length", self.length, positive=True)
        require_finite("section diameter", self.diameter, positive=True)
        require_finite("inclination", self.inclination)
        require_finite("roughness", self.roughness)
        require_finite("inner_string_diameter", self.inner_string_diameter)
        if not 0.0 <= self.inner_string_diameter < self.diameter:
            msg = (
                "inner_string_diameter is the outside diameter of a string inside the "
                "pipe, not negative and smaller than the pipe's inside diameter; got "
                f"{self.inner_string_diameter!r} in a pipe of {self.diameter!r}"
            )
            raise InvalidInputError(msg)
        if abs(self.inclination) > math.pi / 2 + 1e-9:
            msg = "inclination must be within [-pi/2, pi/2] rad"
            raise InvalidInputError(msg)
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
    def rise(self) -> float:
        """Elevation gain from inlet to outlet of the section, m."""
        return self.length * math.sin(self.inclination)


@dataclass(frozen=True, slots=True)
class Pipe:
    """A flow path made of straight sections, ordered from **inlet** to **outlet**.

    For a producing well the inlet is the bottom (perforations or pump) and the outlet
    the wellhead; for a pipeline, inlet and outlet follow the flow.

    Attributes
    ----------
    sections
        The straight sections, from inlet to outlet (at least one).
    """

    sections: tuple[PipeSection, ...]

    def __post_init__(self) -> None:
        if not self.sections:
            msg = "a pipe needs at least one section"
            raise InvalidInputError(msg)

    @classmethod
    def vertical_well(cls, depth: float, diameter: float, roughness: float = 4.572e-5) -> Pipe:
        """A vertical well of ``depth`` metres, flow upward.

        Parameters
        ----------
        depth
            Depth of the bottom of the well (length of the single vertical section), m.
        diameter
            Inside diameter of the flow conduit, m.
        roughness
            Absolute wall roughness, m (default: commercial steel, 0.0457 mm).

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
        return cls(
            (
                PipeSection(
                    length=depth, inclination=math.pi / 2, diameter=diameter, roughness=roughness
                ),
            )
        )

    @classmethod
    def straight(
        cls,
        length: float,
        inclination: float,
        diameter: float,
        roughness: float = 4.572e-5,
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
            Absolute wall roughness, m (default: commercial steel, 0.0457 mm).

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
