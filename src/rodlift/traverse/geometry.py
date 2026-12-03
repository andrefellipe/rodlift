"""Pipe and well geometry for pressure traverses."""

from __future__ import annotations

import math
from dataclasses import dataclass

from rodlift._validate import require_finite
from rodlift.exceptions import InvalidInputError

__all__ = ["Pipe", "PipeSection"]


@dataclass(frozen=True, slots=True, kw_only=True)
class PipeSection:
    """A straight pipe section.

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
    """

    length: float
    inclination: float
    diameter: float
    roughness: float = 4.572e-5

    def __post_init__(self) -> None:
        require_finite("section length", self.length, positive=True)
        require_finite("section diameter", self.diameter, positive=True)
        require_finite("inclination", self.inclination)
        require_finite("roughness", self.roughness)
        if abs(self.inclination) > math.pi / 2 + 1e-9:
            msg = "inclination must be within [-pi/2, pi/2] rad"
            raise InvalidInputError(msg)
        if not 0.0 <= self.roughness < self.diameter:
            msg = (
                "roughness is an absolute height in metres, not negative and smaller than "
                f"the diameter; got {self.roughness!r} for a diameter of {self.diameter!r}"
            )
            raise InvalidInputError(msg)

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
