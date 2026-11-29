# Verification status

Every correlation in rodlift cites its original publication, and is checked against an
independent reference implementation (see [Validation](validation.md)). Agreement with a
reference implementation shows that the code does what it is meant to do; it does not by
itself prove that each constant matches the printed paper. We are therefore checking the
constants, equation forms and chart digitisations below against the original
publications.

!!! warning "Alpha release"
    Until the items below are confirmed, treat results that depend on them with extra
    care. Corrections will be listed in the [changelog](changelog.md).

## Being checked

| Area | Item |
|---|---|
| Mist flow (Duns & Ros; used by Duns & Ros, Orkiszewski, Aziz et al., Chierici et al.) | Liquid-film roughness constants |
| Aziz, Govier & Fogarasi | Slug-flow friction term |
| Orkiszewski; Chierici et al. | Bubble-rise velocity charts, liquid-distribution coefficient bounds |
| Mukherjee & Brill | Holdup coefficient set for horizontal flow; upper bound of the holdup |
| Hasan & Kabir | Taylor-bubble and churn-flow constants; annular entrainment group |
| Barnea (unified flow-pattern model) | Annular-transition equations; downward-flow constants |
| Griffith et al. ("Pearson") | Flow-regime map and friction chart |
| Lockhart & Martinelli; Eaton et al.; Guzhov et al.; Olujić; Yocum; Chawla | Curve fits, chart coefficients and digitisations |
| Hagedorn & Brown; Poettmann & Carpenter; Baxendell & Thomas; Fancher & Brown | Chart digitisations |
| Oil properties | Temperature correction of oil specific gravity; Singh et al. one-point viscosity constants; Lasater, Chew & Connally and Trube chart values |
| Water properties | Brine salinity corrections; water formation volume factor attribution |
| Surface tension | Baker & Swerdloff and Hough et al. chart values |
| Temperature | Shiu & Beggs relaxation-distance coefficients |
| Rod pump | Source of the rod–fluid annulus damping factors; default polished-rod motion coefficients |
| All modules | Bibliographic details of every reference (authors, year, journal, volume, pages) |

## Confirmed

Items move here, with the source checked, as they are confirmed.
