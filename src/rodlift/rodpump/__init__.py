"""Sucker-rod pumping: dynamic rod-string simulation and dynamometer cards."""

from typing import TYPE_CHECKING

from rodlift._deprecate import deprecated_names
from rodlift.rodpump.annulus import (
    AnnulusPressure,
    annulus_void_fraction,
    gas_column_pressure,
    pump_intake_pressure,
)
from rodlift.rodpump.card import PumpCardReading, PumpCondition, read_pump_card
from rodlift.rodpump.damping import DampingCoefficients, damping_coefficients
from rodlift.rodpump.design import (
    ROD_GRADE_TENSILE_STRENGTH,
    SERVICE_FACTORS,
    GoodmanMethod,
    PumpingUnitCheck,
    RodStringLoading,
    UnitRating,
    check_pumping_unit,
    critical_pumping_speed,
    goodman_allowable_stress,
    parse_unit_designation,
    reducer_rating_speed,
    rod_string_loading,
)
from rodlift.rodpump.diagnose import (
    DiagnosticMethod,
    DiagnosticResult,
    diagnose,
    estimate_damping,
)
from rodlift.rodpump.intake import (
    free_gas_fraction,
    pump_fluid,
    surface_liquid_rate,
)
from rodlift.rodpump.kinematics import PolishedRodMotion, PumpingUnit, UnitGeometry
from rodlift.rodpump.model import (
    CONVENTIONAL_UNIT_AVERAGE,
    Pump,
    RodSection,
    RodString,
    SurfaceMotion,
    Tubing,
)
from rodlift.rodpump.simulate import (
    RodPumpResult,
    RodPumpStatus,
    default_points_per_cycle,
    discharge_pressure,
    simulate,
)
from rodlift.rodpump.slippage import SlippageMethod, plunger_clearance, plunger_slippage
from rodlift.rodpump.system import RodPumpSystem, SimulationOptions
from rodlift.rodpump.torque import (
    AirCounterbalance,
    Counterbalance,
    CrankCounterbalance,
    TorqueAnalysis,
    TorqueComponents,
    gearbox_torque,
    max_moment_from_cbe,
    optimum_counterbalance,
    permissible_load,
    torque_analysis,
)

__all__ = [
    "CONVENTIONAL_UNIT_AVERAGE",
    "ROD_GRADE_TENSILE_STRENGTH",
    "SERVICE_FACTORS",
    "AirCounterbalance",
    "AnnulusPressure",
    "Counterbalance",
    "CrankCounterbalance",
    "DampingCoefficients",
    "DiagnosticMethod",
    "DiagnosticResult",
    "GoodmanMethod",
    "PolishedRodMotion",
    "Pump",
    "PumpCardReading",
    "PumpCondition",
    "PumpingUnit",
    "PumpingUnitCheck",
    "RodPumpResult",
    "RodPumpStatus",
    "RodPumpSystem",
    "RodSection",
    "RodString",
    "RodStringLoading",
    "SimulationOptions",
    "SlippageMethod",
    "SurfaceMotion",
    "TorqueAnalysis",
    "TorqueComponents",
    "Tubing",
    "UnitGeometry",
    "UnitRating",
    "annulus_void_fraction",
    "check_pumping_unit",
    "critical_pumping_speed",
    "damping_coefficients",
    "default_points_per_cycle",
    "diagnose",
    "discharge_pressure",
    "estimate_damping",
    "free_gas_fraction",
    "gas_column_pressure",
    "gearbox_torque",
    "goodman_allowable_stress",
    "max_moment_from_cbe",
    "optimum_counterbalance",
    "parse_unit_designation",
    "permissible_load",
    "plunger_clearance",
    "plunger_slippage",
    "pump_fluid",
    "pump_intake_pressure",
    "read_pump_card",
    "reducer_rating_speed",
    "rod_string_loading",
    "simulate",
    "surface_liquid_rate",
    "torque_analysis",
]

if TYPE_CHECKING:
    from rodlift.rodpump.design import CriticalSpeedUnit as CriticalSpeedUnit
else:
    __getattr__ = deprecated_names(
        __name__, since="0.6.0", removal="2.0", renamed={"CriticalSpeedUnit": "UnitGeometry"}
    )
