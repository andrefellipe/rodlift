# Como citar

Se o rodlift contribuir para um trabalho publicado, cite o pacote e, principalmente, as
publicações originais dos métodos que você usou. A documentação de cada método as lista,
na sua função ou no seu módulo; uma função que não implementa uma publicação, como os
conversores de unidades de `rodlift.units` ou o registro de correlações, não lista
nenhuma.

**Citação do software**

> Fellipe, A. *rodlift: sucker-rod pumping, multiphase well flow and black-oil fluid
> properties in Python*. https://doi.org/10.5281/zenodo.24734404

Cada versão é arquivada no Zenodo. O DOI [10.5281/zenodo.24734404](https://doi.org/10.5281/zenodo.24734404)
representa todas as versões e leva à mais recente; cada versão também tem o seu próprio
DOI, listado nessa página.

O repositório contém um arquivo [`CITATION.cff`](https://github.com/andrefellipe/rodlift/blob/main/CITATION.cff);
o botão "Cite this repository" do GitHub gera, a partir dele, as entradas em APA e
BibTeX. Informe a versão que você usou (`rodlift.__version__`).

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
