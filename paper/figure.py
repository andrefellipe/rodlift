"""The figure of the paper: the cards of the Validation page, as a file for the journal.

The paper shows the worked example that the Validation page of the documentation shows:
Example 4.12 of the handbook as rodlift computes it, with the two loads that the handbook
gives. This script runs the code of that page and draws the figure with the function
that draws it for the site (``mkdocs_figures.py``), in the light colours and in English,
on a white page:

    uv run python paper/figure.py

writes ``paper/cards.png``. The journal builds the paper from the files of the
repository, so the figure is kept beside the paper, and ``tests/test_paper.py`` draws it
again and compares the two. Draw it again when that test says so, look at it, and commit
the new file.
"""

from __future__ import annotations

import importlib.util
import io
import sys
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parent.parent
FILE = Path(__file__).with_name("cards.png")

# The journal prints on A4 with a column of text 136 mm (5.36 in) wide, to which it fits
# a wider figure. At this width the name of each published load ends clear of the surface
# card, and the smallest letters, of 8 points, are printed at 7.
WIDTH, HEIGHT = 6.2, 3.9  # inches
DPI = 300
# The room for the legend and for the names of the axes, in inches as in the site's figure.
LEFT, RIGHT, BOTTOM, TOP = 0.80, 0.12, 0.52, 0.56


def _hook() -> ModuleType:
    """The module that draws the figures of the documentation."""
    name = "mkdocs_figures"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, ROOT / f"{name}.py")
        assert spec is not None
        assert spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module  # the dataclass of the module looks itself up
        spec.loader.exec_module(module)
    return sys.modules[name]


def png() -> bytes:
    """The figure as the bytes of a PNG file, which names the Matplotlib that drew it."""
    figures = _hook()
    page = (ROOT / "docs" / "validation.md").read_text(encoding="utf-8")
    variables = figures.run_page(page)["handbook"]
    buffer = io.BytesIO()
    with figures.plt.rc_context({"font.family": "sans-serif"}):
        figure = figures.handbook(variables, figures.WORDS["en"], figures.THEMES[0])
        figure.set_size_inches(WIDTH, HEIGHT)
        figure.subplots_adjust(
            left=LEFT / WIDTH, right=1.0 - RIGHT / WIDTH,
            bottom=BOTTOM / HEIGHT, top=1.0 - TOP / HEIGHT,
        )  # fmt: skip
        # The site draws on its own page, light or dark; the paper is printed on white.
        figure.patch.set_facecolor("white")
        figure.patch.set_alpha(1.0)
        figure.savefig(buffer, format="png", dpi=DPI)
    figures.plt.close(figure)
    return buffer.getvalue()


if __name__ == "__main__":
    FILE.write_bytes(png())
    print(f"{FILE.relative_to(ROOT)}: {FILE.stat().st_size} bytes")
