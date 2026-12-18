"""rodlift — sucker-rod pumping, multiphase well flow and black-oil fluid properties.

Public API uses SI units throughout; see :mod:`rodlift.units` for conversions.
"""

from importlib.metadata import PackageNotFoundError, version

from rodlift import case, exceptions, flow, inflow, nodal, pvt, rodpump, traverse, units

try:
    __version__ = version("rodlift")
    """The version of rodlift that is installed, such as ``"0.7.0"``: the one to give when
    you cite it."""
except PackageNotFoundError:  # pragma: no cover - running from a source tree
    __version__ = "0.0.0"

__all__ = [
    "__version__",
    "case",
    "exceptions",
    "flow",
    "inflow",
    "nodal",
    "pvt",
    "rodpump",
    "traverse",
    "units",
]
