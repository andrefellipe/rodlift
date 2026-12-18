"""In-situ flow conditions of a black-oil stream at a point in a pipe."""

from __future__ import annotations

from dataclasses import dataclass, field

from rodlift._data import Input
from rodlift._kinds import of_kind
from rodlift._typing import FloatOrArray
from rodlift._validate import number_field, require_number, require_numbers
from rodlift.exceptions import InvalidInputError
from rodlift.flow.oil_water import LiquidDensityMethod, liquid_mixture_density
from rodlift.flow.state import FlowState
from rodlift.pvt import BlackOil, FluidProperties
from rodlift.pvt import liquid as _liquid
from rodlift.pvt.liquid import LiquidViscosityMethod, liquid_viscosity
from rodlift.traverse.geometry import PipeSection

__all__ = ["Rates", "flow_state"]


@dataclass(frozen=True, slots=True)
class Rates(Input):
    """Standard-condition volumetric rates, m³/s.

    Attributes
    ----------
    oil, water
        Stock-tank oil and water rates.
    """

    oil: float = field(metadata=of_kind("liquid_rate"))
    water: float = field(metadata=of_kind("liquid_rate"))

    def __post_init__(self) -> None:
        for attribute in ("oil", "water"):
            name = f"{attribute} rate"
            value = number_field(self, attribute, name)
            if value < 0.0:
                msg = f"{name} must be non-negative, got {value!r}"
                raise InvalidInputError(msg)

    @classmethod
    def from_liquid(cls, liquid_rate: float, water_cut: float) -> Rates:
        """Split a stock-tank liquid rate (m³/s) with the given water cut (0-1).

        Parameters
        ----------
        liquid_rate
            Stock-tank liquid rate (oil + water), m³/s.
        water_cut
            Water fraction of the stock-tank liquid, 0-1.

        Returns
        -------
        Rates
            Stock-tank oil and water rates, m³/s.
        """
        liquid_rate = require_number("liquid_rate", liquid_rate, finite=False)
        water_cut = require_number("water_cut", water_cut)
        if not 0.0 <= water_cut <= 1.0:
            msg = f"water_cut must be in [0, 1], got {water_cut!r}"
            raise InvalidInputError(msg)
        return cls(oil=liquid_rate * (1.0 - water_cut), water=liquid_rate * water_cut)


def _f(x: FloatOrArray) -> float:
    return float(x)


def _check_water_cut(rates: Rates, fluid: BlackOil) -> None:
    """Refuse rates of another water cut than the fluid's.

    The gas-liquid ratio and the gravity of the stock-tank liquid of the state are of the
    fluid, and the velocities of the rates: the two must be one stream.
    """
    liquid = rates.oil + rates.water
    if abs(rates.water - fluid.water_cut * liquid) > 1e-9 * liquid:
        msg = (
            f"the rates have a water cut of {rates.water / liquid!r} and the fluid one of "
            f"{fluid.water_cut!r}: the state would mix two streams. Give the rates of the "
            "fluid, Rates.from_liquid(liquid_rate, fluid.water_cut), or a fluid of their "
            "water cut, dataclasses.replace(fluid, water_cut=...)"
        )
        raise InvalidInputError(msg)


def flow_state(
    fluid: BlackOil,
    properties: FluidProperties,
    rates: Rates,
    section: PipeSection,
    pressure: float,
    temperature: float,
    *,
    liquid_viscosity_method: LiquidViscosityMethod = "volumetric",
    liquid_density_method: LiquidDensityMethod = "no_slip",
) -> FlowState:
    """Local two-phase :class:`FlowState` from fluid properties and standard rates.

    In-situ liquid rate ``q_L = q_o B_o + q_w B_w``; free-gas rate
    ``q_g = ((GOR − R_s) q_o − R_w q_w) B_g``. Liquid viscosity and surface tension
    are mixed with the in-situ water fraction; the liquid density can account for
    oil-water slip (:mod:`rodlift.flow.oil_water`).

    Parameters
    ----------
    fluid
        The black-oil fluid (its GOR and water cut describe the produced stream).
    properties
        ``fluid.properties(pressure, temperature)`` evaluated at this point (scalar).
    rates
        Standard-condition oil and water rates, m³/s, of the water cut of the fluid
        (:meth:`Rates.from_liquid`).
    section
        Pipe section at this point.
    pressure, temperature
        Absolute pressure (Pa) and temperature (K).
    liquid_viscosity_method, liquid_density_method
        Oil-water mixing options.

    Returns
    -------
    FlowState
        In-situ flow conditions in the section, SI units: superficial velocities (m/s),
        phase densities (kg/m³), viscosities (Pa·s), surface tension (N/m), the pipe
        diameter (the hydraulic diameter of an annulus, with its flow area), roughness
        (m) and inclination (rad from horizontal) and the stream
        data some correlations need. With no free gas, ``vsg`` is 0.

    Raises
    ------
    InvalidInputError
        If the water cut of ``rates`` is not that of the fluid, or the pressure or
        temperature is not a number.
    """
    if type(pressure) is not float or type(temperature) is not float:  # a traverse's are
        pressure, temperature = require_numbers(("pressure", "temperature"), pressure, temperature)
    _check_water_cut(rates, fluid)
    area = section.area
    annulus = section.inner_string_diameter > 0.0
    bo, bw, bg = _f(properties.bo), _f(properties.bw), _f(properties.bg)
    rs, rw = _f(properties.rs), _f(properties.rw)
    q_oil = rates.oil * bo
    q_water = rates.water * bw
    q_liq = q_oil + q_water
    # Free gas at standard conditions; none stays none whatever the gas volume factor is
    # (far outside the range of the z-factor it is NaN).
    free_gas = (fluid.gor - rs) * rates.oil - rw * rates.water
    q_gas = free_gas * bg if free_gas > 0.0 else 0.0
    fw = q_water / q_liq if q_liq > 0 else 0.0

    mu_l = _f(
        liquid_viscosity(
            properties.oil_viscosity, properties.water_viscosity, fw, method=liquid_viscosity_method
        )
    )
    sigma = _f(_liquid._liquid_surface_tension(pressure, temperature, fluid.api, fw))
    vsl = q_liq / area
    rho_l = liquid_mixture_density(
        fw,
        vsl,
        _f(properties.oil_density),
        _f(properties.water_density),
        diameter=section.hydraulic_diameter,
        inclination=section.inclination,
        mu_liquid=mu_l,
        method=liquid_density_method,
    )
    return FlowState(
        vsl=vsl,
        vsg=q_gas / area,
        rho_l=rho_l,
        rho_g=_f(properties.gas_density),
        mu_l=mu_l,
        mu_g=_f(properties.gas_viscosity),
        sigma=sigma,
        diameter=section.hydraulic_diameter,
        roughness=section.roughness,
        inclination=section.inclination,
        pressure=pressure,
        temperature=temperature,
        vso=q_oil / area,
        vsw=q_water / area,
        gas_sg=_f(properties.free_gas_sg),
        z=_f(properties.z),
        gas_liquid_ratio=fluid.gor * (1.0 - fluid.water_cut),
        liquid_sg_standard=fluid.oil_sg * (1.0 - fluid.water_cut)
        + fluid.water_sg * fluid.water_cut,
        flow_area=area if annulus else None,
        friction_geometry=section.friction_geometry,
    )
