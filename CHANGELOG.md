# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- `rodlift.units`: SI/oilfield unit conversions and standard conditions.
- `rodlift.pvt.oil`: solution GOR and bubble point (Standing, Lasater, Vasquez–Beggs,
  Glasø, Kartoatmodjo–Schmidt), saturated oil FVF, undersaturated compressibility
  (Trube, Vasquez–Beggs), dead-oil viscosity (ASTM D341, Beal, Beggs–Robinson,
  Egbogah–Ng, Glasø, Singh), live-oil viscosity (Chew–Connally, Beggs–Robinson),
  undersaturated viscosity (Beal, Vasquez–Beggs), dissolved-gas gravity (Katz).
- `rodlift.pvt.gas`: pseudo-critical properties with Kay mixing and Wichert–Aziz
  correction, Dranchuk–Abou-Kassem z-factor, gas FVF, density and Lee viscosity.
- `rodlift.pvt.water`: gas solubility in brine, water FVF and viscosity.
- `rodlift.pvt.liquid`: oil–water viscosity (volumetric, Woelflin emulsion) and
  gas–liquid surface tension (Baker–Swerdloff, Hough et al.).
- `rodlift.pvt.BlackOil`: combined black-oil fluid model with optional laboratory PVT
  table.
