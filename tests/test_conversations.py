"""The two conversations of the page *Two conversations with an assistant* (#187).

``tests/conversations`` has them as they happened: the question, each call that the
assistant made with the answer of the server, and the reply. These tests make the calls
again, so that the numbers of the page stay those of the library, and hold the two forms of
the page (English and Portuguese) to the record.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any, Final

import pytest

from rodlift._tools import call

ROOT: Final = Path(__file__).parents[1]
RECORDS: Final = {
    path.stem: json.loads(path.read_text(encoding="utf-8"))
    for path in sorted((ROOT / "tests" / "conversations").glob("*.json"))
}
PAGES: Final = [ROOT / "docs" / name for name in ("conversations.md", "conversations.pt-BR.md")]
of_each_page = pytest.mark.parametrize("page", PAGES, ids=lambda page: page.name)
# A source distribution has the tests and no documentation.
with_the_pages = pytest.mark.skipif(not (ROOT / "docs").is_dir(), reason="no documentation")


def same(before: Any, now: Any) -> bool:
    """Whether an answer is the one of the record: the numbers to one part in a million, as
    a search ends a little elsewhere on another machine, and everything else exactly."""
    if isinstance(before, dict) and isinstance(now, dict):
        return before.keys() == now.keys() and all(same(before[k], now[k]) for k in before)
    if isinstance(before, list) and isinstance(now, list):
        return len(before) == len(now) and all(map(same, before, now))
    if isinstance(before, bool) or not isinstance(before, int | float):
        return bool(before == now)
    return isinstance(now, int | float) and math.isclose(before, now, rel_tol=1e-6, abs_tol=1e-9)


@pytest.mark.stored_output
@pytest.mark.parametrize(
    ("record", "number"),
    [(name, i) for name, record in RECORDS.items() for i in range(len(record["calls"]))],
)
def test_a_call_of_the_conversation_has_the_answer_that_it_had(record: str, number: int) -> None:
    asked = RECORDS[record]["calls"][number]
    answer = json.loads(json.dumps(call(asked["name"], asked["arguments"])))
    # The version of rodlift, and the count of what a search computed, are of the day.
    for each in (asked["answer"], answer):
        each.pop("rodlift")
        each["result"].pop("outflow_evaluations", None)
    # A kind of method that an answer names since, such as the inflow relationship (#430).
    had = asked["answer"]["methods"]
    answer["methods"] = {kind: name for kind, name in answer["methods"].items() if kind in had}
    # The fillage of the pump and the liquid part of what it takes in, which a result has
    # since (#110). In a record from before, the pump fills.
    before = asked["answer"]["result"]
    for result, recorded in (
        (answer["result"], before),
        (answer["result"].get("pump"), before.get("pump")),
    ):
        if isinstance(result, dict) and "fillage" in result and "fillage" not in recorded:
            assert result.pop("fillage") == 1.0
            assert 0.0 < result.pop("liquid_fraction") <= 1.0
    assert same(asked["answer"], answer)


def _quoted(text: str) -> str:
    """A text as the page quotes it, with the empty line that its Markdown needs before a list."""
    text = re.sub(r"^((?!- ).+)\n(?=- )", r"\1\n\n", text, flags=re.MULTILINE)
    return "\n".join(f"> {line}".rstrip() for line in text.splitlines()) + "\n"


@with_the_pages
@of_each_page
def test_the_page_has_the_words_of_the_conversations(page: Path) -> None:
    text = page.read_text(encoding="utf-8")
    assert set(RECORDS) == {"flowing-well", "rod-pumped-well"}
    for record in RECORDS.values():
        assert _quoted(record["question"]) in text
        assert _quoted(record["reply"]) in text
        assert f"{record['client']} " in text.replace("\n", " ")
        assert f"`{record['model']}`" in text
        assert record["date"] == "2026-12-23"
    (shown,) = re.findall(r'^```json title="flowing-well-call.json"\n(.*?)^```$', text, re.M | re.S)
    asked = RECORDS["flowing-well"]["calls"][1]
    assert json.loads(shown) == {"name": asked["name"], "arguments": asked["arguments"]}


def _value(answer: dict[str, Any], key: str) -> list[float]:
    result = answer["result"]
    found = result[key] if key in result else result["rod_string"][key]
    found = found["value"] if isinstance(found, dict) else found
    return found if isinstance(found, list) else [found]


@with_the_pages
@of_each_page
def test_the_tables_of_the_page_have_the_calls_with_their_answers(page: Path) -> None:
    rows = re.findall(
        r"^\| ([a-z]+(?:_[a-z]+)*) \| .* \| (.*) \|$",
        page.read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    calls = [asked for record in RECORDS.values() for asked in record["calls"]]
    for (name, shown), asked in zip(rows, calls, strict=True):
        assert name == asked["name"]
        if asked["answer"]["status"] != "ok":
            assert shown == f"`{asked['answer']['status']}`"
            continue
        numbers = re.findall(r"`(\w+)` ([\d.,]+\d)(?: (?:and|e) ([\d.,]+\d))?", shown)
        assert numbers
        for key, *values in numbers:
            given = [float(value.replace(",", ".")) for value in values if value]
            assert given == [round(value, 1) for value in _value(asked["answer"], key)], shown
