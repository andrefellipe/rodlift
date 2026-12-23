"""Local two-phase flow conditions and pressure-gradient results.

Sign convention
---------------
Pressure gradients are reported as **pressure loss per unit length in the flow
direction**, ``-dp/dL`` (Pa/m). A positive elevation term means the flow goes uphill;
a positive friction term always opposes the flow.
"""

from __future__ import annotations

import math
from dataclasses import KW_ONLY, dataclass, field

from rodlift._data import Input
from rodlift._deprecate import FormerIntEnum, keyword_only_fields
from rodlift._kinds import of_kind
from rodlift._results import Result
from rodlift._validate import number_field, require_inclination, require_instance
from rodlift.exceptions import CorrelationDomainError, InvalidInputError

__all__ = ["FlowRegime", "FlowState", "GradientResult"]

# The numbers of a state: those always given, and those that may be None.
_GIVEN = (
    "vsl", "vsg", "rho_l", "rho_g", "mu_l", "mu_g", "sigma", "diameter", "roughness",
    "inclination", "pressure", "friction_geometry",
)  # fmt: skip
_MAY_BE_NONE = (
    "temperature", "vso", "vsw", "gas_sg", "z", "gas_liquid_ratio", "liquid_sg_standard",
    "segment_length", "flow_area",
)  # fmt: skip


class FlowRegime(FormerIntEnum, since="0.6.0", removal="2.0"):
    """Flow regime reported by a correlation.

    The members have no order: the order in which the class lists them means nothing to
    rely on, and ``<``, ``sorted`` and ``max`` of two members raise ``TypeError``. Up to
    0.5.0, when the members were integers, they compared by number. To sort them in the
    order of the class, give its index as the key:

    >>> sorted([FlowRegime.SLUG, FlowRegime.LIQUID], key=list(FlowRegime).index)
    [<FlowRegime.LIQUID: 'liquid'>, <FlowRegime.SLUG: 'slug'>]
    """

    UNKNOWN = "unknown"
    """The correlation does not identify a regime."""
    LIQUID = "liquid"
    """Single-phase liquid."""
    BUBBLE = "bubble"
    """Bubble or distributed flow."""
    SLUG = "slug"
    """Slug or intermittent flow."""
    TRANSITION = "transition"
    """Transition between slug and mist/annular."""
    ANNULAR = "annular"
    """Mist, segregated or annular flow."""
    STRATIFIED = "stratified"
    """Stratified flow."""
    GAS = "gas"
    """Gas, alone or carrying traces of liquid without slip."""
    DISPERSED = "dispersed"
    """Dispersed bubble flow."""
    CHURN = "churn"
    """Churn flow."""


@dataclass(frozen=True, slots=True, kw_only=True)
class FlowState(Input):
    """Gas-liquid flow conditions at one point (or segment mid-point) of a pipe. SI units.

    Attributes
    ----------
    vsl, vsg
        Superficial liquid and gas velocities, m/s.
    rho_l, rho_g
        In-situ liquid and gas densities, kg/m³.
    mu_l, mu_g
        Liquid and gas viscosities, Pa·s.
    sigma
        Gas-liquid surface tension, N/m.
    diameter
        Pipe inside diameter, m. For a conduit that is not a circular pipe (an annulus),
        its hydraulic diameter, with ``flow_area`` given.
    roughness
        Absolute pipe roughness, m.
    inclination
        Angle from horizontal in the flow direction, rad (+π/2 = vertical upward flow,
        −π/2 = vertical downward flow).
    pressure
        Absolute pressure, Pa.
    temperature
        Temperature, K. Optional, as every field from here on: ``None`` when not given.
        :func:`rodlift.flow.required_inputs` says which of them a correlation needs,
        and a correlation that lacks one says so by name.
    vso, vsw
        Superficial oil and water velocities, m/s, given together and adding up to
        ``vsl``. Default (neither given): all liquid is oil.
    gas_sg
        Free-gas specific gravity (air = 1), for correlations that use the gas law.
    z
        Gas compressibility factor, for correlations that use the gas law.
    gas_liquid_ratio
        Producing gas-liquid ratio at standard conditions, m³/m³ (correlations based on
        the total mass per stock-tank barrel).
    liquid_sg_standard
        Specific gravity of the stock-tank liquid (oil/water mix, water = 1). No
        correlation needs it.
    upstream, downstream
        States at the two ends of the segment, used by the correlations that compute the
        acceleration term from the change in kinetic energy across a segment (those of
        Dukler and of Eaton). One of the two may be left out: the state itself then
        stands for it, over half the segment. With neither and no ``segment_length``
        those correlations give an acceleration term of zero.
    segment_length
        Length of that segment, m. Given together with ``upstream`` or ``downstream``.
    flow_area
        Cross-sectional area open to the flow, m², when it is not that of a circular
        pipe of ``diameter`` (an annulus): the superficial velocities refer to it, and
        the correlations that use mass rates get them from it. Positive and finite.
        Default: π·diameter²/4.
    friction_geometry
        Friction-geometry parameter ``F`` of laminar flow in the conduit, dimensionless:
        the Fanning friction factor is ``F/Re`` on ``diameter``. 16 for a circular pipe;
        for an annulus the value of
        :func:`rodlift.flow.friction.annulus_friction_geometry`. It is used for the flow
        of one phase (:func:`rodlift.flow.single_phase_gradient`).
    """

    vsl: float = field(metadata=of_kind("velocity"))
    vsg: float = field(metadata=of_kind("velocity"))
    rho_l: float = field(metadata=of_kind("density"))
    rho_g: float = field(metadata=of_kind("density"))
    mu_l: float = field(metadata=of_kind("viscosity"))
    mu_g: float = field(metadata=of_kind("viscosity"))
    sigma: float = field(metadata=of_kind("surface_tension"))
    diameter: float = field(metadata=of_kind("length"))
    roughness: float = field(default=0.0, metadata=of_kind("length"))
    inclination: float = field(default=math.pi / 2, metadata=of_kind("angle"))
    pressure: float = field(default=101_325.0, metadata=of_kind("pressure"))
    temperature: float | None = field(default=None, metadata=of_kind("temperature"))
    vso: float | None = field(default=None, metadata=of_kind("velocity"))
    vsw: float | None = field(default=None, metadata=of_kind("velocity"))
    gas_sg: float | None = field(default=None, metadata=of_kind(None))
    z: float | None = field(default=None, metadata=of_kind(None))
    gas_liquid_ratio: float | None = field(default=None, metadata=of_kind("gas_oil_ratio"))
    liquid_sg_standard: float | None = field(default=None, metadata=of_kind(None))
    upstream: FlowState | None = field(default=None, repr=False, compare=False)
    downstream: FlowState | None = field(default=None, repr=False, compare=False)
    segment_length: float | None = field(default=None, metadata=of_kind("length"))
    flow_area: float | None = field(default=None, metadata=of_kind("area"))
    friction_geometry: float = field(default=16.0, metadata=of_kind(None))

    def __post_init__(self) -> None:
        self._check_types()
        for name in ("vsl", "vsg", "roughness"):
            if not math.isfinite(getattr(self, name)):
                msg = f"{name} must be finite"
                raise InvalidInputError(msg)
        for name in (
            "rho_l", "rho_g", "mu_l", "mu_g", "sigma", "diameter", "pressure", "friction_geometry"
        ):  # fmt: skip
            value = getattr(self, name)
            if not (math.isfinite(value) and value > 0.0):
                msg = f"{name} must be positive and finite, got {value!r}"
                raise InvalidInputError(msg)
        if self.roughness < 0.0:
            msg = "roughness must be non-negative"
            raise InvalidInputError(msg)
        if self.vsl < 0 or self.vsg < 0:
            msg = "superficial velocities must be non-negative"
            raise InvalidInputError(msg)
        if self.vsl + self.vsg <= 0:
            msg = "at least one superficial velocity must be positive"
            raise InvalidInputError(msg)
        for name in (
            "temperature", "gas_sg", "z", "liquid_sg_standard", "segment_length", "flow_area"
        ):  # fmt: skip
            value = getattr(self, name)
            if value is not None and not (math.isfinite(value) and value > 0.0):
                msg = f"{name} must be positive and finite, or None when not given; got {value!r}"
                raise InvalidInputError(msg)
        glr = self.gas_liquid_ratio
        if glr is not None and not (math.isfinite(glr) and glr >= 0.0):
            msg = (
                "gas_liquid_ratio must be finite and not negative, or None when not given; "
                f"got {glr!r}"
            )
            raise InvalidInputError(msg)
        self._check_liquid_split()
        require_inclination("inclination", self.inclination)
        for name in ("upstream", "downstream"):
            end = getattr(self, name)
            if end is not None:
                require_instance(name, end, FlowState)

    def _check_types(self) -> None:
        """Refuse a field that is not a number (or ``None``, where it may be left out)."""
        for name in _GIVEN:
            if type(getattr(self, name)) is not float:  # what a traverse gives passes at once
                number_field(self, name, finite=False)
        for name in _MAY_BE_NONE:
            value = getattr(self, name)
            if type(value) is not float and value is not None:
                number_field(self, name, finite=False)

    def _check_liquid_split(self) -> None:
        """Refuse oil and water velocities given apart, negative or not adding up to vsl."""
        if self.vso is None and self.vsw is None:
            return  # all the liquid is oil
        if self.vso is None or self.vsw is None:
            alone, other = ("vso", "vsw") if self.vsw is None else ("vsw", "vso")
            msg = (
                "vso and vsw are given together, or neither for a liquid that is all oil; "
                f"got {alone} = {getattr(self, alone)!r} alone. Give {other} too, with "
                f"vso + vsw = vsl = {self.vsl!r}"
            )
            raise InvalidInputError(msg)
        given = [self.vso, self.vsw]
        if not all(math.isfinite(v) and v >= 0.0 for v in given):
            msg = "vso and vsw must be finite and non-negative"
            raise InvalidInputError(msg)
        total = sum(given)
        slack = 1e-6 * self.vsl
        if not self.vsl - slack <= total <= self.vsl + slack:
            msg = (
                f"vso and vsw must add up to vsl: vso = {self.vso!r}, vsw = {self.vsw!r}, "
                f"vsl = {self.vsl!r}"
            )
            raise InvalidInputError(msg)

    # ------------------------------------------------------------------ #
    # Derived quantities
    # ------------------------------------------------------------------ #
    @property
    def area(self) -> float:
        """Cross-sectional area open to the flow, m²."""
        if self.flow_area is not None:
            return self.flow_area
        return math.pi * self.diameter**2 / 4.0

    @property
    def vm(self) -> float:
        """Mixture velocity, m/s."""
        return self.vsl + self.vsg

    @property
    def no_slip_holdup(self) -> float:
        """No-slip liquid holdup (input liquid fraction) λ_L."""
        return self.vsl / self.vm

    @property
    def rho_ns(self) -> float:
        """No-slip mixture density, kg/m³."""
        lam = self.no_slip_holdup
        return self.rho_l * lam + self.rho_g * (1.0 - lam)

    @property
    def mu_ns(self) -> float:
        """No-slip mixture viscosity, Pa·s."""
        lam = self.no_slip_holdup
        return self.mu_l * lam + self.mu_g * (1.0 - lam)

    @property
    def relative_roughness(self) -> float:
        """Relative roughness ε/D."""
        return self.roughness / self.diameter

    @property
    def mass_flow_liquid(self) -> float:
        """In-situ liquid mass flow rate, kg/s."""
        return self.rho_l * self.vsl * self.area

    @property
    def mass_flow_gas(self) -> float:
        """In-situ gas mass flow rate, kg/s."""
        return self.rho_g * self.vsg * self.area


@keyword_only_fields(since="0.6.0", removal="2.0")
@dataclass(frozen=True, slots=True)
class GradientResult(Result):
    """Pressure gradient and holdup returned by a flow correlation.

    Attributes
    ----------
    friction, elevation, acceleration
        Components of the pressure loss per unit length in the flow direction, Pa/m.
    holdup
        In-situ (slip) liquid volume fraction.
    regime
        Flow regime identified by the correlation.
    critical_flow
        True when the kinetic-energy group ``E_k`` of the acceleration term,
        ``dp/dL = (elevation + friction)/(1 − E_k)``, reached its cap of 0.95: the flow
        is at or beyond critical (choked) flow, which cannot exist in a pipe. The
        gradient is then the capped value, not a prediction of the correlation. Always
        False for correlations that neglect the acceleration term or compute it from
        the segment ends.
    """

    _: KW_ONLY
    friction: float = field(metadata=of_kind("pressure_gradient"))
    elevation: float = field(metadata=of_kind("pressure_gradient"))
    acceleration: float = field(metadata=of_kind("pressure_gradient"))
    holdup: float = field(metadata=of_kind("fraction"))
    regime: FlowRegime = FlowRegime.UNKNOWN
    critical_flow: bool = False

    @property
    def total(self) -> float:
        """Total pressure loss per unit length, Pa/m."""
        return self.friction + self.elevation + self.acceleration


def _no_number(name: str, state: FlowState) -> CorrelationDomainError:
    """The error of a method, ``name``, whose arithmetic has no number at a state (internal)."""
    return CorrelationDomainError(
        f"{name} has no value at superficial velocities of {state.vsl:.4g} m/s of a liquid of "
        f"{state.rho_l:.4g} kg/m³ and {state.vsg:.4g} m/s of a gas of {state.rho_g:.4g} kg/m³, in "
        f"a diameter of {state.diameter:.4g} m at {state.pressure:.4g} Pa: its arithmetic fails "
        "there. Check the rate, the fluid and the diameter, with their units"
    )
