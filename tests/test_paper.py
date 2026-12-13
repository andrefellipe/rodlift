"""The paper for the Journal of Open Source Software (``paper/``).

The workflow *Paper* builds its PDF with the journal's action, which builds a paper that
cites a key missing from its bibliography and only warns. These tests hold what the build
does not: every citation has its entry and every entry is cited, every entry has a year,
the front matter has what the journal asks for, the sections are the journal's, in its
order, and the length is within the journal's limits.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

PAPER = Path(__file__).parent.parent / "paper"

# A source distribution holds the tests without the paper.
if not (PAPER / "paper.md").is_file():
    pytest.skip("no paper", allow_module_level=True)

TEXT = (PAPER / "paper.md").read_text(encoding="utf-8")
FRONT, BODY = TEXT.removeprefix("---\n").split("\n---\n", 1)
BIB = (PAPER / "paper.bib").read_text(encoding="utf-8")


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
