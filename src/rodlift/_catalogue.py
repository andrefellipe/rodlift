"""The methods that are chosen by a name: their kinds, where each is chosen, their sources.

What ``rodlift methods`` writes, and what the tool of the same name of the MCP server
will return (internal). A *kind* of method is a choice, which a calculation leaves to its
caller, between methods for one quantity: the correlation of the pressure gradient, the
method of the dead-oil viscosity, the model of the plunger slippage. Its names are those
of the ``Literal`` alias of the public API, read here from the alias, so that a method
cannot be listed that no function takes. The default of each place where a method is
chosen is read from the function or from the class.

An argument that takes one of a few names is not always of a kind. The ``criterion`` of
:func:`rodlift.rodpump.optimum_counterbalance` says what a balanced unit is, and the
torque is computed in one way for both. ``tests/test_catalogue.py`` has the list of such
arguments, and fails where another public function or class takes a name and is not here.

The inflow relationships are classes of the public API, and not names that a function
takes: an object of the class has the reservoir of a well. The names of that kind are
those of the classes, as the ``type`` of the part ``inflow`` of a case writes them, and
where one is chosen there is no default.

The sources of a method are the publications that its documentation cites, by the keys
of the docstrings, in the order in which they are cited. :data:`CITATIONS` has each
reference as the docstrings of the package write it, with the marks of a docstring: a
title between asterisks, and another reference by its key, in square brackets with an
underscore after them. A reference that another one cites in this way is in
:data:`CITATIONS` too, and :func:`with_what_they_cite` adds such references to a list
of keys, so that no list names a reference that it does not have.
``tests/test_catalogue.py`` holds the sources and the references to the docstrings, so
that they are not written twice by hand: a reference that changes in a docstring, or a
method that cites another one, fails a test here.
"""

from __future__ import annotations

import dataclasses
import importlib
import inspect
import re
from collections.abc import Iterable, Mapping
from types import MappingProxyType
from typing import Any, Final, NamedTuple, get_args

from rodlift.flow.correlations import CorrelationName
from rodlift.flow.holdup import HoldupMethod
from rodlift.flow.oil_water import LiquidDensityMethod
from rodlift.inflow import CompositeIPR, FetkovichIPR, LinearIPR, VogelIPR, WigginsIPR
from rodlift.pvt.liquid import LiquidViscosityMethod
from rodlift.pvt.oil import (
    DeadOilViscosityMethod,
    LiveOilViscosityMethod,
    OilCompressibilityMethod,
    OilFVFMethod,
    SolutionGORMethod,
    UndersaturatedViscosityMethod,
)
from rodlift.rodpump.design import GoodmanMethod
from rodlift.rodpump.diagnose import DiagnosticMethod
from rodlift.rodpump.slippage import SlippageMethod
from rodlift.traverse.temperature import TemperatureModel

__all__ = ["CITATIONS", "KINDS", "Kind", "Use", "default_of", "with_what_they_cite"]

_CITED = re.compile(r"\[(\w+)\]_")
"""Another reference in the text of a reference, as a docstring writes it."""


class Use(NamedTuple):
    """One place where a method of a kind is chosen."""

    where: str
    """The function or the class, by its public name: ``rodlift.traverse.pressure_traverse``."""
    argument: str
    """The argument of the function, or the field of the class, that takes the name."""
    in_a_case: str | None = None
    """The place of the field in a case (:mod:`rodlift.case`), if it is part of one."""


class Kind(NamedTuple):
    """One kind of method: what it computes, its names, where it is chosen, its sources."""

    what: str
    names: tuple[str, ...]
    """The names, in the order of the documentation: those of the alias of the public API, or
    of the classes where the method is a class."""
    uses: tuple[Use, ...]
    sources: Mapping[str, tuple[str, ...]]
    """For each name, the keys in :data:`CITATIONS` of what its documentation cites."""
    are_classes: bool = False
    """Whether a method is a class, of which an object is given where the kind is chosen."""
    developed_for: Mapping[str, str] = MappingProxyType({})
    """For each name, what the method is for, where the kind says so here."""


def default_of(use: Use) -> str:
    """The method that the function or the class of ``use`` takes when none is named."""
    module, _, name = use.where.rpartition(".")
    owner: Any = getattr(importlib.import_module(module), name)
    if dataclasses.is_dataclass(owner):
        defaults = {field.name: field.default for field in dataclasses.fields(owner)}
        default: object = defaults[use.argument]
    else:
        default = inspect.signature(owner).parameters[use.argument].default
    if not isinstance(default, str):  # pragma: no cover - a use that names no method
        msg = f"{use.where} has no default method in {use.argument}"
        raise TypeError(msg)
    return default


def with_what_they_cite(keys: Iterable[str]) -> tuple[str, ...]:
    """``keys`` and, after them, the keys of the references that theirs cite, each once.

    The text of a reference can name another one by its key: that of ``Olujic1985``
    names ``Awad2007`` and ``MorenoQuiben2005``, where its equations are reproduced. A
    list of references that has the first has those too, and what they cite.
    """
    found = list(dict.fromkeys(keys))
    position = 0
    while position < len(found):
        cited = _CITED.findall(CITATIONS[found[position]])
        found.extend(dict.fromkeys(key for key in cited if key not in found))
        position += 1
    return tuple(found)


_INFLOWS: Final[Mapping[type, tuple[str, tuple[str, ...]]]] = MappingProxyType(
    {
        LinearIPR: ("a liquid of one phase: above the bubble point, or water", ("Takacs2015",)),
        VogelIPR: (
            "solution-gas drive below the bubble point, also in a damaged or a stimulated well",
            ("Vogel1968", "Standing1970"),
        ),
        FetkovichIPR: (
            "oil wells, with an exponent fitted to multi-rate tests",
            ("Fetkovich1973",),
        ),
        WigginsIPR: ("wells that produce oil, water and gas", ("Wiggins1994",)),
        CompositeIPR: (
            "oil and water, above and below the bubble point",
            ("Brown1984", "Takacs2015"),
        ),
    }
)
"""What each inflow relationship is for, and the keys of its sources."""


def _kind(
    what: str, alias: Any, uses: tuple[Use, ...], sources: dict[str, tuple[str, ...]]
) -> Kind:
    return Kind(what, get_args(alias), uses, MappingProxyType(sources))


KINDS: Final[Mapping[str, Kind]] = MappingProxyType(
    {
        "pressure_gradient": _kind(
            "pressure gradient of gas and liquid flowing together in a pipe",
            CorrelationName,
            (
                Use("rodlift.traverse.pressure_traverse", "method"),
                Use("rodlift.flow.pressure_gradient", "method"),
                Use("rodlift.nodal.tubing_outflow", "method"),
                Use("rodlift.rodpump.discharge_pressure", "method"),
                Use(
                    "rodlift.rodpump.SimulationOptions",
                    "tubing_correlation",
                    "options.tubing_correlation",
                ),
            ),
            {
                "poettmann_carpenter": ("PoettmannCarpenter1952",),
                "baxendell_thomas": ("BaxendellThomas1961", "BrownBeggs1977"),
                "fancher_brown": ("FancherBrown1963",),
                "hagedorn_brown": ("HagedornBrown1965", "BrillMukherjee1999"),
                "hagedorn_brown_modified": (
                    "BrillBeggs1991",
                    "BrillMukherjee1999",
                    "GriffithWallis1961",
                ),
                "beggs_brill": ("BeggsBrill1973", "BrillBeggs1991"),
                "beggs_brill_palmer": (
                    "BrillBeggs1991",
                    "Payne1979",
                    "BrillMukherjee1999",
                    "Palmer1975",
                ),
                "orkiszewski": (
                    "Orkiszewski1967",
                    "GriffithWallis1961",
                    "DunsRos1963",
                    "BrillMukherjee1999",
                ),
                "orkiszewski_modified": ("BrillMukherjee1999",),
                "duns_ros": ("DunsRos1963", "BrillMukherjee1999"),
                "chierici": (
                    "Chierici1974",
                    "Orkiszewski1967",
                    "GriffithWallis1961",
                    "DunsRos1963",
                ),
                "aziz_govier_fogarasi": (
                    "Aziz1972",
                    "GovierAziz1972",
                    "BrillMukherjee1999",
                    "DunsRos1963",
                ),
                "pearson": ("Griffith1973", "BrillBeggs1991"),
                "mukherjee_brill": (
                    "MukherjeeBrill1985a",
                    "MukherjeeBrill1985b",
                    "BrillMukherjee1999",
                    "MukherjeeBrill1983",
                    "BrillBeggs1991",
                ),
                "hasan_kabir": (
                    "HasanKabir1988",
                    "HasanKabir1989",
                    "HasanKabir1988b",
                    "Wallis1969",
                ),
                "dukler": ("Dukler1964b",),
                "dukler_eaton": ("Dukler1964b",),
                "dukler_hughmark": ("Dukler1964b",),
                "dukler_minami": ("Dukler1964b",),
                "eaton": ("Eaton1967",),
                "lockhart_martinelli": ("LockhartMartinelli1949",),
                "olujic": ("Olujic1985", "Awad2007", "MorenoQuiben2005", "Bankoff1960"),
                "guzhov": ("Guzhov1967", "BrillBeggs1991", "Carraretto2020"),
                "yocum": ("Yocum1973",),
                "oliemans": ("Oliemans1976",),
            },
        ),
        "liquid_holdup": _kind(
            "liquid holdup of gas and liquid flowing together, alone",
            HoldupMethod,
            (Use("rodlift.flow.holdup.liquid_holdup", "method"),),
            {
                "hughmark": ("Hughmark1962", "BrillBeggs1991"),
                "lockhart_martinelli": ("LockhartMartinelli1949",),
                "beggs_brill": ("BeggsBrill1973",),
                "chawla": ("Chawla1969", "Chawla1968"),
                "eaton": ("Eaton1967", "BrillMukherjee1999", "BrillBeggs1991"),
                "dukler": ("Dukler1964b", "BrillBeggs1991"),
                "minami_brill": ("MinamiBrill1987",),
            },
        ),
        "solution_gor": _kind(
            "solution gas-oil ratio and bubble-point pressure of an oil",
            SolutionGORMethod,
            (
                Use("rodlift.pvt.Correlations", "solution_gor", "fluid.correlations.solution_gor"),
                Use("rodlift.pvt.oil.solution_gor", "method"),
                Use("rodlift.pvt.oil.bubble_point_pressure", "method"),
            ),
            {
                "standing": ("Standing1947",),
                "lasater": ("Lasater1958",),
                "vazquez_beggs": ("VazquezBeggs1980",),
                "glaso": ("Glaso1980",),
                "kartoatmodjo_schmidt": ("Kartoatmodjo1994",),
            },
        ),
        "oil_fvf": _kind(
            "formation volume factor of an oil at or below its bubble point",
            OilFVFMethod,
            (
                Use("rodlift.pvt.Correlations", "oil_fvf", "fluid.correlations.oil_fvf"),
                Use("rodlift.pvt.oil.saturated_oil_fvf", "method"),
            ),
            {
                "standing": ("BrillMukherjee1999",),
                "vazquez_beggs": ("VazquezBeggs1980",),
                "glaso": ("Glaso1980",),
                "kartoatmodjo_schmidt": ("Kartoatmodjo1994",),
            },
        ),
        "oil_compressibility": _kind(
            "compressibility of an oil above its bubble point",
            OilCompressibilityMethod,
            (
                Use(
                    "rodlift.pvt.Correlations",
                    "oil_compressibility",
                    "fluid.correlations.oil_compressibility",
                ),
                Use("rodlift.pvt.oil.oil_compressibility", "method"),
            ),
            {
                "trube": ("Trube1957", "Katz1942"),
                "vazquez_beggs": ("VazquezBeggs1980",),
            },
        ),
        "dead_oil_viscosity": _kind(
            "viscosity of an oil without gas in solution",
            DeadOilViscosityMethod,
            (
                Use(
                    "rodlift.pvt.Correlations",
                    "dead_oil_viscosity",
                    "fluid.correlations.dead_oil_viscosity",
                ),
                Use("rodlift.pvt.oil.dead_oil_viscosity", "method"),
            ),
            {
                "astm_d341": ("ASTMD341",),
                "beal": ("Beal1946", "Standing1977"),
                "beggs_robinson": ("BeggsRobinson1975", "BrillMukherjee1999"),
                "egbogah_ng_pour_point": ("EgbogahNg1990",),
                "egbogah_ng": ("EgbogahNg1990",),
                "glaso": ("Glaso1980",),
                "singh": ("Puttagunta1992", "MiadonyeDOrsay2014", "Santos2021"),
            },
        ),
        "live_oil_viscosity": _kind(
            "viscosity of an oil saturated with gas",
            LiveOilViscosityMethod,
            (
                Use(
                    "rodlift.pvt.Correlations",
                    "live_oil_viscosity",
                    "fluid.correlations.live_oil_viscosity",
                ),
                Use("rodlift.pvt.oil.live_oil_viscosity", "method"),
            ),
            {
                "chew_connally": ("ChewConnally1959",),
                "beggs_robinson": ("BeggsRobinson1975",),
            },
        ),
        "undersaturated_oil_viscosity": _kind(
            "viscosity of an oil above its bubble point",
            UndersaturatedViscosityMethod,
            (
                Use(
                    "rodlift.pvt.Correlations",
                    "undersaturated_oil_viscosity",
                    "fluid.correlations.undersaturated_oil_viscosity",
                ),
                Use("rodlift.pvt.oil.undersaturated_oil_viscosity", "method"),
            ),
            {
                "beal": ("Beal1946", "Standing1977"),
                "vazquez_beggs": ("VazquezBeggs1980",),
            },
        ),
        "liquid_viscosity": _kind(
            "viscosity of oil and water flowing together",
            LiquidViscosityMethod,
            (
                Use("rodlift.traverse.pressure_traverse", "liquid_viscosity_method"),
                Use("rodlift.traverse.flow_state", "liquid_viscosity_method"),
                Use("rodlift.pvt.liquid.liquid_viscosity", "method"),
            ),
            {
                "volumetric": (),
                "woelflin": ("Woelflin1942", "Hall1992", "Silva2022"),
            },
        ),
        "liquid_density": _kind(
            "density of oil and water flowing together, with or without slip between them",
            LiquidDensityMethod,
            (
                Use("rodlift.traverse.pressure_traverse", "liquid_density_method"),
                Use("rodlift.traverse.flow_state", "liquid_density_method"),
                Use("rodlift.flow.oil_water.liquid_mixture_density", "method"),
                Use("rodlift.flow.oil_water.in_situ_water_holdup", "method"),
            ),
            {
                "no_slip": (),
                "guzhov_litvinov": ("GuzovLitvinov1979",),
                "mukhopadhyay": ("Mukhopadhyay1977", "MukherjeeBeggsBrill1981"),
            },
        ),
        "temperature_profile": _kind(
            "temperature of the fluid along a pipe",
            TemperatureModel,
            (Use("rodlift.traverse.pressure_traverse", "temperature_model"),),
            {
                "linear": (),
                "shiu_beggs": ("ShiuBeggs1980", "Ramey1962"),
            },
        ),
        "inflow_relationship": Kind(
            "rate that a reservoir delivers at a flowing bottomhole pressure, by a class of "
            "rodlift.inflow",
            tuple(each.__name__ for each in _INFLOWS),
            (
                Use("rodlift.case.Case", "inflow", "inflow.type"),
                Use("rodlift.nodal.operating_point", "inflow"),
                Use("rodlift.nodal.rod_pump_operating_point", "inflow"),
            ),
            MappingProxyType({each.__name__: keys for each, (_, keys) in _INFLOWS.items()}),
            are_classes=True,
            developed_for=MappingProxyType(
                {each.__name__: made_for for each, (made_for, _) in _INFLOWS.items()}
            ),
        ),
        "plunger_slippage": _kind(
            "liquid that leaks back past the plunger of a rod pump",
            SlippageMethod,
            (
                Use("rodlift.nodal.rod_pump_operating_point", "slippage_method"),
                Use("rodlift.rodpump.plunger_slippage", "method"),
                Use("rodlift.rodpump.plunger_clearance", "method"),
            ),
            {
                "patterson_2007": ("Patterson2007",),
                "patterson_2000": ("Patterson2000",),
                "robinson_reekstin": ("Patterson1998",),
                "laminar": ("Tao1955", "Rowlan2012", "Chambliss2004"),
            },
        ),
        "allowable_rod_stress": _kind(
            "allowable stress of a sucker rod on the modified Goodman diagram",
            GoodmanMethod,
            (
                Use("rodlift.rodpump.rod_string_loading", "method"),
                Use("rodlift.rodpump.goodman_allowable_stress", "method"),
            ),
            {
                "api": ("API11BR", "Takacs2015"),
                "high_strength": ("Takacs2015",),
                "premium_connection": ("Takacs2015",),
            },
        ),
        "pump_card": _kind(
            "pump card computed from a measured surface card",
            DiagnosticMethod,
            (Use("rodlift.rodpump.diagnose", "method"),),
            {
                "finite_difference": ("EverittJennings1992",),
                "fourier": ("GibbsNeely1966",),
            },
        ),
    }
)
"""The kinds of method, by the name that ``rodlift methods`` takes."""

CITATIONS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "API11BR": (
            "American Petroleum Institute (1989). *Recommended Practice for Care and Handling "
            "of Sucker Rods*, API RP 11BR, 8th ed., Section 4 and Fig. 4.1 (p. 10), with the "
            "worked example of paragraph 4.4. Takacs cites the 9th edition (2008), which was "
            "not read."
        ),
        "ASTMD341": (
            "ASTM D341-17. *Standard Practice for Viscosity-Temperature Charts for Liquid "
            "Petroleum Products*, Appendix X1 (Eq. X1.2). ASTM International."
        ),
        "Awad2007": (
            "Awad, M.M. (2007). *Two-Phase Flow Modeling in Circular Pipes*. PhD thesis, "
            "Memorial University of Newfoundland, §2.2.3, Eqs. 2.130-2.143."
        ),
        "Aziz1972": (
            'Aziz, K., Govier, G.W. and Fogarasi, M. (1972). "Pressure drop in wells '
            'producing oil and gas." *J. Can. Pet. Technol.*, 11(3), 38-48.'
        ),
        "Bankoff1960": (
            'Bankoff, S.G. (1960). "A variable density single-fluid model for two-phase flow '
            'with particular reference to steam-water flow." *J. Heat Transfer*, 82(4), '
            "265-272."
        ),
        "BaxendellThomas1961": (
            'Baxendell, P.B. and Thomas, R. (1961). "The calculation of pressure gradients in '
            'high-rate flowing wells." *J. Pet. Technol.*, 13(10), 1023-1028.'
        ),
        "Beal1946": (
            'Beal, C. (1946). "The viscosity of air, water, natural gas, crude oil and its '
            'associated gases at oil field temperatures and pressures." *Trans. AIME*, 165, '
            "94-115."
        ),
        "BeggsBrill1973": (
            'Beggs, H.D. and Brill, J.P. (1973). "A study of two-phase flow in inclined '
            'pipes." *J. Pet. Technol.*, 25(5), 607-617.'
        ),
        "BeggsRobinson1975": (
            'Beggs, H.D. and Robinson, J.R. (1975). "Estimating the viscosity of crude oil '
            'systems." *J. Pet. Technol.*, 27(9), 1140-1141.'
        ),
        "BrillBeggs1991": (
            "Brill, J.P. and Beggs, H.D. (1991). *Two-Phase Flow in Pipes*, 6th ed. "
            "University of Tulsa."
        ),
        "BrillMukherjee1999": (
            "Brill, J.P. and Mukherjee, H. (1999). *Multiphase Flow in Wells*. SPE Monograph "
            "Vol. 17, Richardson, TX."
        ),
        "Brown1984": (
            "Brown, K.E. (1984). *The Technology of Artificial Lift Methods*, Vol. 4. "
            "PennWell, Tulsa (composite IPR; apud Takacs 2015)."
        ),
        "BrownBeggs1977": (
            "Brown, K.E. and Beggs, H.D. (1977). *The Technology of Artificial Lift Methods*, "
            "vol. 1. PennWell, Tulsa."
        ),
        "Carraretto2020": (
            "Carraretto, I.M., Colombo, L.P.M., Fasani, D., Guilizzoni, M. and Lucchini, A. "
            '(2020). "Pressure drop and void fraction in horizontal air-water stratified '
            'flows with smooth interface at atmospheric pressure." *Fluids*, 5(3), 101. '
            "doi:10.3390/fluids5030101"
        ),
        "Chambliss2004": (
            'Chambliss, R.K., Cox, J.C., Lea, J.F. (2004). "Plunger slippage for rod-drawn '
            'plunger pumps." *J. Energy Resour. Technol.*, 126(3), 208-214.'
        ),
        "Chawla1968": (
            'Chawla, J.M. (1968). "Reibungsdruckabfall bei der Strömung von '
            'Flüssigkeits-Gas-Gemischen in waagerechten Rohren." *Forschung auf dem Gebiete '
            "des Ingenieurwesens*, 34(2), 47-54."
        ),
        "Chawla1969": (
            'Chawla, J.M. (1969). "Flüssigkeitsinhalt in Rohren für Flüssigkeits/Gas-Gemische '
            'bei der Zweiphasenströmung." *Chem.-Ing.-Tech.*, 41(5-6), 328-330. '
            "doi:10.1002/cite.330410520."
        ),
        "ChewConnally1959": (
            'Chew, J. and Connally, C.A. (1959). "A viscosity correlation for gas-saturated '
            'crude oils." *Trans. AIME*, 216, 23-25.'
        ),
        "Chierici1974": (
            'Chierici, G.L., Ciucci, G.M. and Sclocchi, G. (1974). "Two-phase vertical flow '
            'in oil wells - prediction of pressure drop." *J. Pet. Technol.*, 26(8), 927-938.'
        ),
        "DiazReina2012": (
            "Díaz Reina, C.A. and Pedraza Velandia, J.J. (2012). *Análisis de sensibilidades "
            "para correlaciones PVT: aplicación a aceites negros*. Undergraduate thesis, "
            "Universidad Industrial de Santander, eqs. 3.27-3.28, 3.52-3.53, 3.59."
        ),
        "Dukler1964b": (
            'Dukler, A.E., Wicks, M. and Cleveland, R.G. (1964). "Frictional pressure drop in '
            'two-phase flow: B. An approach through similarity analysis." *AIChE J.*, 10(1), '
            "44-51."
        ),
        "DunsRos1963": (
            'Duns, H. Jr. and Ros, N.C.J. (1963). "Vertical flow of gas and liquid mixtures '
            'in wells." *Proc. 6th World Petroleum Congress*, Frankfurt, 451-465.'
        ),
        "Eaton1967": (
            "Eaton, B.A., Andrews, D.E., Knowles, C.R., Silberberg, I.H. and Brown, K.E. "
            '(1967). "The prediction of flow patterns, liquid holdup and pressure losses '
            'occurring during continuous two-phase flow in horizontal pipelines." *J. Pet. '
            "Technol.*, 19(6), 815-828."
        ),
        "EgbogahNg1990": (
            'Egbogah, E.O. and Ng, J.T. (1990). "An improved temperature-viscosity '
            'correlation for crude oil systems." *J. Pet. Sci. Eng.*, 4(3), 197-200. Original '
            "not available: constants of the form without pour point as reproduced in two "
            "independent PVT references; those of the pour-point form in one. McCain (1990, "
            "*The Properties of Petroleum Fluids*, 2nd ed., Eq. B-53) prints the form without "
            "pour point with the same constants, and names for it Ng, J.T.H. and Egbogah, "
            "E.O. (1983), paper 83-34-32 of the Petroleum Society of CIM."
        ),
        "EverittJennings1992": (
            'Everitt, T.A. and Jennings, J.W. (1992). "An improved finite-difference '
            'calculation of downhole dynamometer cards for sucker-rod pumps." *SPE Production '
            "Engineering*, 7(1), 121-127."
        ),
        "FancherBrown1963": (
            'Fancher, G.H. Jr. and Brown, K.E. (1963). "Prediction of pressure gradients for '
            'multiphase flow in tubing." *Soc. Pet. Eng. J.*, 3(1), 59-69.'
        ),
        "Fetkovich1973": (
            'Fetkovich, M.J. (1973). "The isochronal testing of oil wells." Paper SPE 4529, '
            "48th SPE Annual Fall Meeting, Las Vegas."
        ),
        "Garcia2005": (
            'García, F., García, J.M. and Joseph, D.D. (2005). "Composite power law holdup '
            'correlations in horizontal pipes." *Int. J. Multiphase Flow*, 31, 1276-1303.'
        ),
        "GibbsNeely1966": (
            'Gibbs, S.G. and Neely, A.B. (1966). "Computer diagnosis of down-hole conditions '
            'in sucker rod pumping wells." *J. Pet. Technol.*, 18(1), 91-98.'
        ),
        "Glaso1980": (
            'Glasø, Ø. (1980). "Generalized pressure-volume-temperature correlations." *J. '
            "Pet. Technol.*, 32(5), 785-795. Bubble point, Rs and FVF constants as reproduced "
            "in [Paternina2017]_ and [DiazReina2012]_ (FVF: [Paternina2017]_ and [Ramli]_)."
        ),
        "GovierAziz1972": (
            "Govier, G.W. and Aziz, K. (1972). *The Flow of Complex Mixtures in Pipes*. Van "
            "Nostrand Reinhold, New York."
        ),
        "Griffith1973": (
            "Griffith, P., Lau, C.W., Hon, P.C. and Pearson, J.F. (1973). *Two Phase Pressure "
            "Drop in Inclined and Vertical Pipes*. Technical Report No. 81, Heat Transfer "
            "Laboratory, Massachusetts Institute of Technology, Cambridge, MA."
        ),
        "GriffithWallis1961": (
            'Griffith, P. and Wallis, G.B. (1961). "Two-phase slug flow." *J. Heat Transfer*, '
            "83(3), 307-318."
        ),
        "Guzhov1967": (
            'Guzhov, A.I., Mamayev, V.A. and Odishariya, G.E. (1967). "A study of '
            'transportation in gas-liquid systems." *10th International Gas Union '
            "Conference*, Hamburg."
        ),
        "GuzovLitvinov1979": (
            'Guzhov, A.I. and Litvinov, A.Ya. (1979). "True phase content during the movement '
            "of oil and water mixtures in wells.\" *Izv. Vyssh. Uchebn. Zaved., Neft' i Gaz*, "
            "No. 8, 29-34 (in Russian)."
        ),
        "HagedornBrown1965": (
            'Hagedorn, A.R. and Brown, K.E. (1965). "Experimental study of pressure gradients '
            'occurring during continuous two-phase flow in small-diameter vertical conduits." '
            "*J. Pet. Technol.*, 17(4), 475-484."
        ),
        "Hall1992": (
            "Hall, A.R.W. (1992). *Multiphase Flow of Oil, Water and Gas in Horizontal "
            "Pipes*. PhD thesis, Imperial College London, §3.3.2."
        ),
        "HasanKabir1988": (
            'Hasan, A.R. and Kabir, C.S. (1988). "A study of multiphase flow behavior in '
            'vertical wells." *SPE Prod. Eng.*, 3(2), 263-272.'
        ),
        "HasanKabir1988b": (
            'Hasan, A.R. and Kabir, C.S. (1988). "Predicting multiphase flow behavior in a '
            'deviated well." *SPE Prod. Eng.*, 3(4), 474-482.'
        ),
        "HasanKabir1989": (
            'Hasan, A.R. and Kabir, C.S. (1989). "Erratum." *SPE Prod. Eng.*, 4(2), 183.'
        ),
        "Hughmark1962": (
            'Hughmark, G.A. (1962). "Holdup in gas-liquid flow." *Chem. Eng. Prog.*, 58(4), 62-65.'
        ),
        "Kartoatmodjo1994": (
            'Kartoatmodjo, T. and Schmidt, Z. (1994). "Large data bank improves crude '
            'physical property correlations." *Oil & Gas J.*, 92(27), 51-55. Rs/bubble-point '
            "constants as reproduced in [DiazReina2012]_ and [Ramli]_; the separator "
            "correction in [Paternina2017]_ and the FVF in [Ramli]_ (one reproduction each)."
        ),
        "Katz1942": (
            'Katz, D.L. (1942). "Prediction of the shrinkage of crude oils." *Drilling and '
            "Production Practice*, API."
        ),
        "Lasater1958": (
            'Lasater, J.A. (1958). "Bubble point pressure correlation." *Trans. AIME*, 213, '
            "379-381."
        ),
        "LockhartMartinelli1949": (
            'Lockhart, R.W. and Martinelli, R.C. (1949). "Proposed correlation of data for '
            'isothermal two-phase, two-component flow in pipes." *Chem. Eng. Prog.*, 45(1), '
            "39-48."
        ),
        "Mathure2010": (
            "Mathure, N. (2010). *Study of Flow Patterns and Void Fraction in Horizontal "
            "Two-Phase Flow*. MS thesis, Oklahoma State University."
        ),
        "MiadonyeDOrsay2014": (
            "Miadonye, A. and D'Orsay, L. (2014). \"Erratum to: Correlation for estimating the "
            'effects of temperature on the viscosity of light hydrocarbon solvents." *J. '
            "Mater. Eng. Perform.*, 23(4). doi:10.1007/s11665-013-0692-y."
        ),
        "MinamiBrill1987": (
            'Minami, K. and Brill, J.P. (1987). "Liquid holdup in wet-gas pipelines." *SPE '
            'Prod. Eng.*, 2(1), 36-44. The general correlation (Eq. 5, "Correlation 2", 0 < '
            "H_L < 1) on the group of Eq. 1, with the holdups that Tables 1 and 2 print for "
            "the runs of the paper; also reproduced in [Garcia2005]_ (Eq. A.34) and "
            "[Mathure2010]_. The separate wet-gas correlation (Eqs. 2 and 3) is not "
            "implemented."
        ),
        "MorenoQuiben2005": (
            "Moreno Quibén, J. (2005). *Experimental and Analytical Study of Two-Phase "
            "Pressure Drops during Evaporation in Horizontal Tubes*. Thesis no. 3337, EPFL, "
            "Lausanne, §4.4.4. doi:10.5075/epfl-thesis-3337."
        ),
        "MukherjeeBeggsBrill1981": (
            'Mukherjee, H., Brill, J.P. and Beggs, H.D. (1981). "Experimental study of '
            'oil-water flow in inclined pipes." *J. Energy Resour. Technol.*, 103(1), 56-66 '
            "(the journal version of the thesis)."
        ),
        "MukherjeeBrill1983": (
            'Mukherjee, H. and Brill, J.P. (1983). "Liquid holdup correlations for inclined '
            'two-phase flow." *J. Pet. Technol.*, 35(5), 1003-1008.'
        ),
        "MukherjeeBrill1985a": (
            'Mukherjee, H. and Brill, J.P. (1985). "Pressure drop correlations for inclined '
            'two-phase flow." *J. Energy Resour. Technol.*, 107(4), 549-554.'
        ),
        "MukherjeeBrill1985b": (
            'Mukherjee, H. and Brill, J.P. (1985). "Empirical equations to predict flow '
            'patterns in two-phase inclined flow." *Int. J. Multiphase Flow*, 11(3), 299-315.'
        ),
        "Mukhopadhyay1977": (
            "Mukhopadhyay (Mukherjee), H. (1977). *An Experimental Study of Two-Phase "
            "Oil-Water Flow in Inclined Pipes*. M.S. thesis, University of Tulsa."
        ),
        "Oliemans1976": (
            'Oliemans, R.V.A. (1976). "Two-phase flow in gas-transmission pipelines." ASME '
            "paper 76-Pet-25, Petroleum Division Conference, Mexico City."
        ),
        "Olujic1985": (
            'Olujić, Ž. (1985). "Predicting two-phase-flow friction loss in horizontal '
            'pipes." *Chem. Eng.*, 92(13), 45-50. Not available to us; equations as '
            "reproduced in [Awad2007]_ and [MorenoQuiben2005]_."
        ),
        "Orkiszewski1967": (
            'Orkiszewski, J. (1967). "Predicting two-phase pressure drops in vertical pipe." '
            "*J. Pet. Technol.*, 19(6), 829-838."
        ),
        "Palmer1975": (
            "Palmer, C.M. (1975). *Evaluation of Inclined Pipe Two-Phase Liquid Holdup "
            "Correlations Using Experimental Data*. M.S. thesis, University of Tulsa."
        ),
        "Paternina2017": (
            "Paternina Vergara, A.P. and Sierra Pérez, J.D. (2017). Undergraduate thesis, "
            "Universidad Industrial de Santander, eqs. 29-30, 40-41, 46-47, 61."
        ),
        "Patterson1998": (
            "Patterson, J.C., Williams, B.J. (1998). \"A progress report on 'Fluid slippage in "
            "down-hole rod-drawn oil well pumps'.\" *Proc. 45th Southwestern Petroleum Short "
            "Course*, Lubbock, TX, 180-191."
        ),
        "Patterson2000": (
            "Patterson, J.C., Curfew, J., Brock, M., Braaten, D., Dittman, J., Williams, B. "
            "(2000). \"Progress report #3 on 'Fluid slippage in down-hole rod-drawn oil well "
            "pumps'.\" *Proc. 47th Southwestern Petroleum Short Course*, 117-136."
        ),
        "Patterson2007": (
            'Patterson, J.C., Chambliss, K., Rowlan, L., Curfew, J. (2007). "Progress report '
            "#4 on 'Fluid slippage in down-hole rod-drawn oil well pumps'.\" *Proc. 54th "
            "Southwestern Petroleum Short Course*, 45-59."
        ),
        "Payne1979": (
            'Payne, G.A., Palmer, C.M., Brill, J.P. and Beggs, H.D. (1979). "Evaluation of '
            "inclined-pipe, two-phase liquid holdup and pressure-loss correlation using "
            'experimental data." *J. Pet. Technol.*, 31(9), 1198-1208.'
        ),
        "PoettmannCarpenter1952": (
            'Poettmann, F.H. and Carpenter, P.G. (1952). "The multiphase flow of gas, oil, '
            "and water through vertical flow strings with application to the design of "
            'gas-lift installations." *Drilling and Production Practice*, API, 257-317.'
        ),
        "Puttagunta1992": (
            'Puttagunta, V.R., Miadonye, A. and Singh, B. (1992). "Viscosity-temperature '
            "correlation for prediction of kinematic viscosity of conventional petroleum "
            'liquids." *Chem. Eng. Res. Des.*, 70(A6), 627-631. Equation and constants as '
            "reproduced in [MiadonyeDOrsay2014]_ and [Santos2021]_."
        ),
        "Ramey1962": (
            'Ramey, H.J. Jr. (1962). "Wellbore heat transmission." *J. Pet. Technol.*, 14(4), '
            "427-435."
        ),
        "Ramli": (
            "Ramli, N. *Development of Fluid Properties Correlation for Malaysian Crude*. "
            "Final-year project report, UTP (Malaysia), eqs. 2.17-2.20, 2.30-2.32."
        ),
        "Rowlan2012": (
            'Rowlan, O.L., McCoy, J.N., Lea, J.F. (2012). "Use of the pump slippage equation '
            'to design pump clearances." *Proc. 59th Southwestern Petroleum Short Course*, '
            "155-168."
        ),
        "Santos2021": (
            'Santos, S.M., Maciel, M.R.W. and Fregolente, L.V. (2021). "Kinematic viscosity '
            "prediction guide: reviewing and evaluating empirical models for diesel "
            "fractions, and biodiesel-diesel blends according to the temperature and "
            'feedstock." Research Square preprint, doi:10.21203/rs.3.rs-312015/v1.'
        ),
        "ShiuBeggs1980": (
            'Shiu, K.C. and Beggs, H.D. (1980). "Predicting temperatures in flowing oil '
            'wells." *J. Energy Resour. Technol.*, 102(1), 2-11.'
        ),
        "Silva2022": (
            'Silva, Souza and Ahón (2022). "Predicting emulsion viscosity using artificial '
            'intelligence." SPE Brazil Flow Assurance Technology Congress, Table 2.'
        ),
        "Standing1947": (
            'Standing, M.B. (1947). "A pressure-volume-temperature correlation for mixtures '
            'of California oils and gases." *Drilling and Production Practice*, API, 275-287.'
        ),
        "Standing1970": (
            'Standing, M.B. (1970). "Inflow performance relationships for damaged wells '
            'producing by solution-gas drive." *J. Pet. Technol.*, 22(11), 1399-1400.'
        ),
        "Standing1977": (
            "Standing, M.B. (1977). *Volumetric and Phase Behavior of Oil Field Hydrocarbon "
            "Systems*. SPE, Dallas."
        ),
        "Takacs2015": (
            "Takacs, G. (2015). *Sucker-Rod Pumping Handbook*. Gulf Professional Publishing, "
            "Waltham, MA."
        ),
        "Tao1955": (
            'Tao, L.N., Donovan, W.F. (1955). "Through-flow in concentric and eccentric '
            'annuli of fine clearance with and without relative motion of the boundaries." '
            "*Trans. ASME*, 77, 1291-1301."
        ),
        "Trube1957": (
            'Trube, A.S. (1957). "Compressibility of undersaturated hydrocarbon reservoir '
            'fluids." *Trans. AIME*, 210, 341-344.'
        ),
        "VazquezBeggs1980": (
            'Vazquez, M. and Beggs, H.D. (1980). "Correlations for fluid physical property '
            'prediction." *J. Pet. Technol.*, 32(6), 968-970.'
        ),
        "Vogel1968": (
            'Vogel, J.V. (1968). "Inflow performance relationships for solution-gas drive '
            'wells." *J. Pet. Technol.*, 20(1), 83-92.'
        ),
        "Wallis1969": ("Wallis, G.B. (1969). *One-Dimensional Two-Phase Flow*. McGraw-Hill."),
        "Wiggins1994": (
            'Wiggins, M.L. (1994). "Generalized inflow performance relationships for '
            'three-phase flow." *SPE Reservoir Engineering*, 9(3), 181-182.'
        ),
        "Woelflin1942": (
            'Woelflin, W. (1942). "The viscosity of crude-oil emulsions." *Drilling and '
            "Production Practice*, API, 148-153."
        ),
        "Yocum1973": (
            'Yocum, B.T. (1973). "Offshore riser slug flow avoidance: mathematical models for '
            'design and optimization." SPE 4312, SPE European Meeting, London.'
        ),
    }
)
"""Each reference that a method cites, by its key, as a docstring of the package writes it."""
