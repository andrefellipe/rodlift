"""The paper for the Journal of Open Source Software (``paper/``).

The workflow *Paper* builds its PDF with the journal's action, which builds a paper that
cites a key missing from its bibliography and only warns. These tests hold what the build
does not: every citation has its entry and every entry is cited, every entry has a year,
the front matter has what the journal asks for, the sections are the journal's, in its
order, and the length is within the journal's limits.

They also hold the paper to the library. What the paper says of the rod pump is what
rodlift computes for the worked examples of the handbook, and the figure of the paper is
the one that ``paper/figure.py`` draws from the code of the Validation page.
"""

from __future__ import annotations

import importlib.util
import io
import re
import warnings
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from rodlift.exceptions import RodliftWarning
from rodlift.pvt import BlackOil
from rodlift.rodpump import Pump, RodSection, RodString, SurfaceMotion, Tubing, simulate

ROOT = Path(__file__).parent.parent
PAPER = ROOT / "paper"

# A source distribution holds the tests without the paper.
if not (PAPER / "paper.md").is_file():
    pytest.skip("no paper", allow_module_level=True)

TEXT = (PAPER / "paper.md").read_text(encoding="utf-8")
FRONT, BODY = TEXT.removeprefix("---\n").split("\n---\n", 1)
BIB = (PAPER / "paper.bib").read_text(encoding="utf-8")
PROSE = " ".join(BODY.split())  # a sentence is found whatever its lines are

IN, FT, LBF, HP, PSI, ATM = 0.0254, 0.3048, 4.4482216152605, 745.69987, 6894.757, 101_325.0


def test_every_citation_has_its_entry_and_every_entry_is_cited() -> None:
    entries = re.findall(r"^@\w+\{([^,\s]+),", BIB, flags=re.MULTILINE)
    assert len(entries) == len(set(entries))
    # A key follows "@" where a word cannot end: "[@key", "; @key" or "@key" in a sentence.
    cited = set(re.findall(r"(?<![\w.])@([A-Za-z][\w:-]*[A-Za-z0-9])", BODY))
    assert cited == set(entries)


def test_every_entry_has_a_year() -> None:
    """Without one, the journal's style prints "n.d." in the text."""
    entries = re.split(r"^@", BIB, flags=re.MULTILINE)[1:]
    assert entries
    for entry in entries:
        assert re.search(r"^\s+year\s*=\s*\{\d{4}\},?$", entry, flags=re.MULTILINE), entry


def test_the_front_matter_has_what_the_journal_asks_for() -> None:
    keys = re.findall(r"^(\w+):", FRONT, flags=re.MULTILINE)
    assert keys == ["title", "tags", "authors", "affiliations", "date", "bibliography"]
    assert "bibliography: paper.bib" in FRONT
    # The journal's format for the date, "%e %B %Y".
    assert re.search(r"^date: [1-3]?\d [A-Z][a-z]+ 20\d\d$", FRONT, flags=re.MULTILINE)
    assert re.search(r"orcid: \d{4}-\d{4}-\d{4}-\d{3}[\dX]$", FRONT, flags=re.MULTILINE)


def test_the_sections_are_those_of_the_journal() -> None:
    assert re.findall(r"^# (.+)$", BODY, flags=re.MULTILINE) == [
        "Summary",
        "Statement of need",
        "State of the field",
        "Software design",
        "Research impact statement",
        "AI usage disclosure",
        "Acknowledgements",
        "References",
    ]


def test_the_length_is_within_the_limits_of_the_journal() -> None:
    """The journal asks for 750 to 1,750 words.

    The count is of the whole file, with the front matter, the table and the marks of the
    citations: more than any count of the text alone.
    """
    assert 750 <= len(TEXT.split()) <= 1750


# --------------------------------------------------------------------------- #
# The rod pump: the numbers of the paper and its figure
# --------------------------------------------------------------------------- #
def _of_the_validation_page() -> dict[str, Any]:
    """The variables of the Validation page where it draws the figure that the paper shows."""
    page = (ROOT / "docs" / "validation.md").read_text(encoding="utf-8")
    above, marker, _ = page.partition("<!-- figure: handbook -->")
    assert marker
    blocks = re.findall(r"^```python\n(.*?)^```$", above, flags=re.MULTILINE | re.DOTALL)
    assert blocks
    variables: dict[str, Any] = {"__name__": "__paper__"}
    for block in blocks:
        exec(block, variables)
    return variables


def _polished_rod_power(result: Any) -> float:
    """The work of the closed surface card, times the strokes in a second (W)."""
    position = np.append(result.surface_position, result.surface_position[0])
    load = np.append(result.surface_load, result.surface_load[0])
    work = abs(float(np.sum(0.5 * (load[1:] + load[:-1]) * np.diff(position))))
    return work * float(result.strokes_per_minute) / 60.0


def test_the_example_of_the_figure_has_the_numbers_of_the_paper() -> None:
    """Example 4.12 of the handbook (pp. 297-298), as the Validation page computes it."""
    variables = _of_the_validation_page()
    example = variables["example"]
    assert example.status == "ok"
    assert "Example 4.12 of @takacs2015" in PROSE
    assert "0.3 % above the printed 18,263 lbf" in PROSE
    assert variables["published_peak"] == 18_263
    above = 100.0 * (example.peak_polished_rod_load / LBF / 18_263 - 1.0)
    assert above == pytest.approx(0.3, abs=0.05)
    assert "its polished-rod power 9.6 hp against about 9.7 hp" in PROSE
    assert _polished_rod_power(example) / HP == pytest.approx(9.6, abs=0.05)


# Examples 4.5 and 4.6 of the handbook (pp. 264-267), which it solves by API RP 11L, set up
# as tests/rodpump/test_rodpump_published_examples.py sets them up: depth and fluid level
# (ft), specific gravity of the liquid, wellhead pressure (psig), whether the tubing is
# anchored, plunger (in), rods (ft, in), and the peak and minimum polished-rod loads that
# the handbook prints (lbf). Both pump with a stroke of 120 in at 10 strokes per minute.
RP_11L: dict[str, tuple[Any, ...]] = {
    "4.5": (
        5000.0, 4800.0, 0.95, 0.0, False, 1.5,
        ((0.423 * 5000, 0.75), (0.404 * 5000, 0.625), (0.173 * 5000, 0.5)), 11_678, 3_443,
    ),
    "4.6": (7500.0, 7000.0, 1.0, 100.0, True, 1.25, ((2850, 0.75), (4650, 0.625)), 15_661, 5_834),
}  # fmt: skip


@pytest.mark.parametrize("case", sorted(RP_11L))
def test_the_examples_by_rp_11l_have_the_numbers_of_the_paper(case: str) -> None:
    """The examples give no damping, and the result follows the factor that is assumed.

    The factor is 0.1, as in the tests of the rod pump, and the paper says so. With 0.05
    the minimum load is 3 and 6 % lower than the printed one, and with 0.2, 26 and 17 %.
    """
    said = "at a factor of 0.1, rodlift's peak load is within 3 % and its minimum load 11 % lower"
    assert said in PROSE
    depth, level, sg, whp, anchored, plunger, rods, peak, minimum = RP_11L[case]
    if sg < 1.0:  # an oil: a water is never lighter than water
        liquid = BlackOil(api=141.5 / sg - 131.5, gas_sg=0.7, gor=0.0)
    else:
        liquid = BlackOil(api=30.0, gas_sg=0.7, gor=0.0, water_cut=0.99, water_sg=sg)
    gradient = 0.433 * sg * PSI / FT  # Pa/m
    wellhead = ATM + whp * PSI
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RodliftWarning)  # gas properties of a dead liquid
        result = simulate(
            RodString(
                tuple(RodSection(length=length * FT, diameter=size * IN) for length, size in rods),
                polished_rod_diameter=1.25 * IN,
            ),
            Tubing(inner_diameter=2.441 * IN, outer_diameter=2.875 * IN, anchored=anchored),
            Pump(plunger_diameter=plunger * IN, dead_space=0.5),
            SurfaceMotion(stroke_length=120 * IN, strokes_per_minute=10.0),
            liquid,
            intake_pressure=ATM + gradient * (depth - level) * FT,
            wellhead_pressure=wellhead,
            discharge_pressure=wellhead + gradient * depth * FT,
            pump_temperature=300.0, surface_temperature=300.0,
            damping_viscosity=0.0, damping_factor=0.1,
        )  # fmt: skip
    assert result.status == "ok"
    assert result.peak_polished_rod_load / LBF == pytest.approx(peak, rel=0.03), said
    lower = 100.0 * (1.0 - result.minimum_polished_rod_load / LBF / minimum)
    assert lower == pytest.approx(11.0, abs=0.5), said


def test_the_paper_has_the_files_of_its_figures() -> None:
    figures = re.findall(r"!\[.*?\]\(([^)\s]+)\)", BODY, flags=re.DOTALL)
    assert figures == ["cards.png"]
    assert (PAPER / "cards.png").is_file()


@pytest.mark.stored_output
def test_the_figure_is_the_one_that_the_code_draws() -> None:
    """``paper/cards.png`` is what ``paper/figure.py`` draws today, pixel by pixel.

    The same Matplotlib draws the same file again, and within the tolerance on another
    system: the file was drawn on macOS, and the test jobs on Linux and Windows compare
    with it. A load that moves by 0.1 %, or one digit of a name, changes the pixels by
    more than the tolerance: seven and two times it. So does another Matplotlib, which
    draws the letters in its own way (3.10 against 3.11: thirty times): the file says
    which one drew it, and the message gives both.
    """
    pytest.importorskip("matplotlib")
    pytest.importorskip("mkdocs")
    image = pytest.importorskip("PIL.Image")
    spec = importlib.util.spec_from_file_location("paper_figure", PAPER / "figure.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    drawn = image.open(io.BytesIO(module.png()))
    kept = image.open(PAPER / "cards.png")
    advice = (
        f"paper/cards.png is by {kept.info.get('Software')!r} and this drawing by "
        f"{drawn.info.get('Software')!r}. If the figure is to change, "
        "`uv run python paper/figure.py` draws it again: look at it, and commit it."
    )
    assert drawn.size == kept.size, advice
    difference = np.asarray(drawn.convert("RGB"), float) - np.asarray(kept.convert("RGB"), float)
    rms = float(np.sqrt(np.mean(difference**2)))  # of 255
    assert rms < 0.5, f"the pixels differ by {rms:.2f} of 255 (RMS). {advice}"
