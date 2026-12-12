# How to cite

If rodlift contributes to published work, please cite the package and, above all, the
original publications of the methods you used. The documentation of each method lists
them, on its function or on its module; a function that implements no publication, such
as the unit converters of `rodlift.units` or the registry of correlations, lists none.

**Software citation**

> Fellipe, A. *rodlift: sucker-rod pumping, multiphase well flow and black-oil fluid
> properties in Python*. https://doi.org/10.5281/zenodo.24734404

Every release is archived on Zenodo. The DOI [10.5281/zenodo.24734404](https://doi.org/10.5281/zenodo.24734404)
stands for all versions and resolves to the latest one; each release also has its own DOI,
listed on that page.

The repository contains a [`CITATION.cff`](https://github.com/andrefellipe/rodlift/blob/main/CITATION.cff)
file; GitHub's "Cite this repository" button produces APA and BibTeX entries from it.
Please give the version you used (`rodlift.__version__`).

```bibtex
@software{rodlift,
  author = {Fellipe, Andre},
  title  = {rodlift: sucker-rod pumping, multiphase well flow and black-oil
            fluid properties in Python},
  doi    = {10.5281/zenodo.24734404},
  url    = {https://github.com/andrefellipe/rodlift},
  note   = {Version X.Y.Z}
}
```
