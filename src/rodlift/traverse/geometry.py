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
        if self.roughness < 0:
            msg = "roughness must be non-negative"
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
    """

    sections: tuple[PipeSection, ...]

    def __post_init__(self) -> None:
        if not self.sections:
            msg = "a pipe needs at least one section"
            raise InvalidInputError(msg)

    @classmethod
    def vertical_well(cls, depth: float, diameter: float, roughness: float = 4.572e-5) -> Pipe:
        """A vertical well of ``depth`` metres, flow upward."""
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
        """A single straight section."""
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
