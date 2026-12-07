"""Every reference file says where it comes from (the first lines of each file).

The files of ``tests/reference/`` are written by a private generator and are not edited by
hand. Each carries what a reader needs to judge it: its source, the date on which it was
generated, a hash of the generator, and the seed of the input cases (*Reference data* on
the Validation page).
"""

from __future__ import annotations

import datetime
import json
import re
from pathlib import Path
from typing import Any

import pytest

from refdata import REFERENCE_DIR

FILES = sorted(REFERENCE_DIR.rglob("*.json"))


def header(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def test_the_reference_files_are_all_here() -> None:
    assert len(FILES) == 44
    assert {path.parent.name for path in FILES} == {
        "flow", "flow_patterns", "pvt", "rodpump", "traverse",
    }  # fmt: skip


@pytest.mark.parametrize("path", FILES, ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_a_reference_file_says_where_it_comes_from(path: Path) -> None:
    data = header(path)
    # The header comes first and the cases last, so that the first lines of a file answer.
    names = list(data)
    assert names[:2] == ["units", "source"]
    assert names[2:5] == ["generated", "generator", "seed"]
    assert names[-2:] == ["n_cases", "cases"]

    assert data["source"].startswith("reference implementation")
    generated = datetime.date.fromisoformat(data["generated"])
    assert datetime.date(2026, 12, 7) <= generated
    assert re.fullmatch(r"[0-9a-f]{16}", data["generator"])
    assert type(data["seed"]) is int
    assert data["seed"] > 0
    assert data["n_cases"] == len(data["cases"]) > 0


def test_files_drawn_from_one_stream_have_one_seed() -> None:
    # The fluid-property files are drawn one after another from one stream; each other
    # file has a stream, and so a seed, of its own.
    seeds: dict[str, list[int]] = {}
    for path in FILES:
        seeds.setdefault(path.parent.name, []).append(header(path)["seed"])
    assert len(set(seeds["pvt"])) == 1
    others = [seed for layer, values in seeds.items() if layer != "pvt" for seed in values]
    assert len(set(others)) == len(others)
    assert seeds["pvt"][0] not in others
