"""Whether a model uses the tools and the skill of rodlift well: questions, runs and scores.

The tests of the server for AI assistants show that a tool gives what the library computes.
They do not show that an assistant picks the right tool, gives it the quantities of the user
in their units, and says the number that came back, with its warnings. The name, the
description and the schema of a tool are instructions to a model, and this script tests them
as such: it puts the questions of ``tests/assistant_questions.toml``, which have known
answers, to a model that has the tools, and to the same model without them::

    uv run python tests/assistant.py --budget 20 --out talks.jsonl
    uv run python tests/assistant.py --budget 6 --only vogel --only peak-load --out few.jsonl
    uv run python tests/assistant.py --from talks.jsonl --update

**A run costs money**, on the account of the client, so ``--budget`` has no default: it is the
most that the run may spend, in US dollars at list prices, and the script begins no
conversation for which less is left than one can cost. Nothing of this is in the CI. It is run
by hand before a release of the server and when a description changes, and a description
changes only with a run that shows that the change helped.

One conversation passes when every check of its question passes:

* ``called``: the tools of the question were called, and each gave an answer;
* ``given``: the answer of a tool has the known numbers, so that what the model gave it is
  what the question says, in the right units;
* ``said``: the reply says those numbers where an answer stands, at its beginning, at its
  end or in bold, in the unit of the question or in another one;
* ``told``: the reply has what a right reply has besides (that the well does not flow, that
  the method is one for pipelines), and nothing of what it must not have.

Without the tools only the last two are asked, and that is the score that the tools have to
beat. A model answers differently each time, so a question is put several times (``--runs``)
and its score is how many of its conversations pass.

``--out`` keeps the conversations whole, each on a line of its own as soon as it ends, so
that what was paid for is not lost where a run stops. ``--from`` scores them again without a
model. ``--update`` writes their scores to ``tests/assistant_record.json``, with the version
of rodlift, the client and its model, what the run cost, and how many tokens the first
request of a conversation had, with the tools and without them.

The same questions are for the skill for coding agents (``skills/rodlift``)::

    uv run python tests/assistant.py --subject skill --budget 30 --out skill.jsonl

There both models have a shell, in which rodlift is installed as a user installs it, and one
of them has the skill. How they compute is left to them, so only ``said`` and ``told`` are
asked. Their commands run in the sandbox of the client: they write to the folder of the
conversation, reach no network, and read neither the home folder of the user nor the folder
that this checkout is in, where the answers are.

The client is Claude Code (``claude -p``), with no settings of the user, in a folder of its
own. Another client needs a function that gives a :class:`Talk`.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import tomllib
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Final

from rodlift import __version__, units
from rodlift.exceptions import InvalidInputError

HERE: Final = Path(__file__).resolve().parent
QUESTIONS: Final = HERE / "assistant_questions.toml"
SKILL: Final = HERE.parent / "skills" / "rodlift"
RECORD: Final = HERE / "assistant_record.json"
ROOT: Final = HERE.parent
WITH_TOOLS: Final = "tools"
ALONE: Final = "alone"
WITH_SKILL: Final = "skill"
WITH_SHELL: Final = "shell"
#: What is measured: the arm that has it, and the arm that it has to beat.
SUBJECTS: Final[Mapping[str, tuple[str, str]]] = {
    "server": (WITH_TOOLS, ALONE),
    "skill": (WITH_SKILL, WITH_SHELL),
}
HEADINGS: Final[Mapping[str, str]] = {
    WITH_TOOLS: "With the tools",
    ALONE: "Alone",
    WITH_SKILL: "With the skill",
    WITH_SHELL: "With a shell alone",
}
ARMS: Final = tuple(HEADINGS)
#: Where the client ends a conversation, in US dollars. It looks at the cost after each reply
#: of the model, so the last one can pass it.
END_OF_A_TALK: Final = 1.5
#: What is kept free for one conversation, which is more for that reason.
MOST_OF_A_TALK: Final = 2.0
#: The longest that one conversation may take, in seconds.
LONGEST_TALK: Final = 900.0


# --------------------------------------------------------------------------- #
# The questions
# --------------------------------------------------------------------------- #
@dataclasses.dataclass(frozen=True)
class Number:
    """One number that a right reply says."""

    what: str
    path: str  # its place in the result of the tool, with a point between two keys
    value: float
    unit: str
    within: float  # how far from it is allowed, in the same unit
    kind: str | None = None  # its kind of quantity; None for a plain number or a percentage

    def matches(self, value: float, unit: str | None = None) -> bool:
        """Whether ``value`` is this number: in ``unit``, or in the unit of the number."""
        if self.kind is None:
            return abs(value - self.value) <= self.within
        low, high = (self._si(self.value + step) for step in (-self.within, self.within))
        return low <= self._si(value, unit) <= high

    def _si(self, value: float, unit: str | None = None) -> float:
        return float(units.to_si(value, unit or self.unit, kind=self.kind))


@dataclasses.dataclass(frozen=True)
class Question:
    """What a model is asked, and what a right answer has."""

    name: str
    source: str
    prompt: str
    tools: tuple[str, ...]
    call: Mapping[str, Any]  # a call that gives the numbers, for the tests
    right: str
    wrong: tuple[str, ...]
    numbers: tuple[Number, ...] = ()
    says: tuple[str, ...] = ()
    never: tuple[str, ...] = ()
    alone: bool = True  # whether it means something without the tools

    def arms(self) -> tuple[str, ...]:
        return tuple(arm for arm in ARMS if self.alone or arm != ALONE)


def read_questions(path: Path = QUESTIONS) -> dict[str, Question]:
    """The questions of the file by their names, in its order."""
    found: dict[str, Question] = {}
    for each in tomllib.loads(path.read_text(encoding="utf-8"))["question"]:
        numbers = tuple(Number(**number) for number in each.pop("numbers", ()))
        lists = {key: tuple(value) for key, value in each.items() if isinstance(value, list)}
        question = Question(**{"call": {}, **each, **lists, "numbers": numbers})
        if question.name in found:
            msg = f"two questions have the name {question.name}"
            raise ValueError(msg)
        found[question.name] = question
    return found


# --------------------------------------------------------------------------- #
# A conversation, and its score
# --------------------------------------------------------------------------- #
@dataclasses.dataclass(frozen=True)
class Call:
    """One call of a tool, with its answer; None where the call was refused."""

    name: str
    arguments: Mapping[str, Any]
    answer: Mapping[str, Any] | None


@dataclasses.dataclass(frozen=True)
class Talk:
    """One conversation: the question by its name, the calls, and the last reply."""

    question: str
    arm: str
    reply: str
    calls: tuple[Call, ...] = ()
    client: str = ""
    model: str = ""
    cost: float = 0.0  # US dollars, at list prices
    seconds: float = 0.0
    tokens: int = 0  # of the first request: what the model reads before its first word
    error: str = ""  # why there is no reply
    rodlift: str = __version__
    day: str = ""  # in UTC

    @classmethod
    def read(cls, data: Mapping[str, Any]) -> Talk:
        return cls(**{**data, "calls": tuple(Call(**call) for call in data["calls"])})

    def said(self, pattern: str) -> bool:
        """Whether the reply has ``pattern``, whatever its marks of emphasis."""
        plain = re.sub(r"[*`]", "", self.reply).replace("\N{RIGHT SINGLE QUOTATION MARK}", "'")
        return re.search(pattern, plain, re.IGNORECASE) is not None


_NUMBER: Final = re.compile(
    r"(?<![\w.,])[-+\N{MINUS SIGN}]?"
    r"(?:\d{1,3}(?:[,\N{THIN SPACE}\N{NARROW NO-BREAK SPACE}\N{NO-BREAK SPACE}]\d{3})+|\d+)"
    r"(?:\.\d+)?(?![\d])"
)
_AFTER_A_NUMBER: Final = re.compile(r"[\s*_`~]*([^\s|,;:()\[\]*]*)")
#: The designation of a pumping unit, whose numbers are no quantities: C-228D-213-86.
_DESIGNATION: Final = re.compile(r"\b(?:[A-Z]{1,2}-)?\d+D?-\d+-\d+\b")
#: Other ways in which a model writes a unit; the library reads the rest.
_SPELLINGS: Final[Mapping[str, str]] = {
    **dict.fromkeys(
        ("bopd", "bfpd", "blpd", "bwpd", "b/d", "bbls/d", "stb/day", "bbl/day", "bbls/day"),
        "bbl/d",
    ),
    **dict.fromkeys(("m3/day", "m³/day", "sm3/d", "sm³/d", "stm3/d", "stm³/d"), "m3/d"),
    **dict.fromkeys(("lb", "lbs"), "lbf"),
    **dict.fromkeys(("inch", "inches", '"', "in."), "in"),
    **dict.fromkeys(("deg", "degrees", "degree", "°"), "deg"),
    **dict.fromkeys(("metres", "meters", "metre", "meter"), "m"),
}


def numbers_in(text: str) -> Iterator[tuple[float, str]]:
    """Every number of a text with the word that follows it, which can be its unit."""
    plain = _DESIGNATION.sub("", re.sub(r"[$^{}\\]", "", text))
    for found in _NUMBER.finditer(plain):
        value = float(re.sub(r"[^\d.+-]", "", found[0].replace("\N{MINUS SIGN}", "-")))
        after = _AFTER_A_NUMBER.match(plain, found.end())
        word = after[1] if after else ""
        yield value, word if word in {"in.", "°"} else word.rstrip(".!?")


def _is_a_unit(word: str) -> bool:
    for kind in units.UNITS_BY_KIND:
        try:
            units.to_si(1.0, word, kind=kind)
        except InvalidInputError:
            continue
        return True
    return False


def says_number(text: str, number: Number) -> bool:
    """Whether a text says ``number``, in its unit or in another one of its kind.

    A number without a unit after it, as in a column of a table, is taken in the unit of the
    question. One with a unit of another kind is another quantity.
    """
    for value, word in numbers_in(text):
        unit = _SPELLINGS.get(word.lower(), word)
        if number.kind is None:
            same = (not unit or unit == "%" or not _is_a_unit(unit)) and number.matches(value)
        else:
            try:
                same = number.matches(value, unit or None)
            except InvalidInputError:  # a word that is no unit, or a unit of another kind
                same = not _is_a_unit(unit) and number.matches(value)
        if same:
            return True
    return False


_BOLD: Final = re.compile(r"\*\*(?=\S)([^*\n]+)\*\*")


def put_forward(reply: str) -> str:
    """What a reply gives as its answer: its first two paragraphs, its last two, and its bold.

    What is between them is the work. A calculation by hand has so many numbers that one of
    them can be the right one by chance: a table of pressures along a well had it on the way
    to another answer.
    """
    paragraphs = re.split(r"\n\s*\n", reply.strip())
    work = "\n\n".join(paragraphs[2:-2])
    return "\n\n".join([*paragraphs[:2], *_BOLD.findall(work), *paragraphs[2:][-2:]])


def _has_number(answer: Mapping[str, Any] | None, number: Number) -> bool:
    found: Any = (answer or {}).get("result")
    for key in number.path.split("."):
        found = found.get(key) if isinstance(found, dict) else None
    value, unit = (found["value"], found["unit"]) if isinstance(found, dict) else (found, None)
    for each in value if isinstance(value, list) else [value]:
        if isinstance(each, int | float) and number.matches(float(each), unit):
            return True
    return False


def checks(question: Question, talk: Talk) -> dict[str, bool]:
    """What is asked of a conversation about ``question``, and whether it has it."""
    found: dict[str, bool] = {}
    if talk.arm == WITH_TOOLS and question.tools:
        answered = {call.name for call in talk.calls if call.answer is not None}
        found["called"] = set(question.tools) <= answered
        if question.numbers:
            answers = [call.answer for call in talk.calls if call.name in question.tools]
            found["given"] = any(
                all(_has_number(answer, number) for number in question.numbers)
                for answer in answers
            )
    if question.numbers:
        answer = put_forward(talk.reply)
        found["said"] = all(says_number(answer, number) for number in question.numbers)
    if question.says or question.never:
        found["told"] = all(map(talk.said, question.says)) and not any(
            map(talk.said, question.never)
        )
    return found


def passes(question: Question, talk: Talk) -> bool:
    return not talk.error and all(checks(question, talk).values())


# --------------------------------------------------------------------------- #
# The client
# --------------------------------------------------------------------------- #
Client = Callable[[Question, str], Talk]
"""Puts a question to a model, in one of the arms, and gives the conversation."""

#: The client keeps notes from one conversation to the next, which would tell the answers.
_NO_MEMORY: Final = {"autoMemoryEnabled": False}


def _sandbox(programs: Path) -> dict[str, Any]:
    """The settings with which a command runs in the sandbox of the client, or not at all.

    It does not see the answers, which are in every checkout of this repository, nor the files
    of the user: their home folder is closed, and so is the folder that this checkout is in.
    The Python that ``programs`` run on is often in the home folder, and stays open.
    """
    python = programs / "python"
    names = (Path(os.readlink(python)), python.resolve()) if python.is_symlink() else ()
    return {
        **_NO_MEMORY,
        "sandbox": {
            "enabled": True,
            "failIfUnavailable": True,
            "autoAllowBashIfSandboxed": True,
            "allowUnsandboxedCommands": False,
            "filesystem": {
                "denyRead": [str(ROOT.parent)],
                "allowRead": sorted({str(name.parents[1]) for name in names}),
            },
        },
        "permissions": {"blockReadsOutsideWorkingDirectories": True},
    }


def installed(folder: Path) -> Path:
    """Installs this rodlift in ``folder`` as a user has it, and gives where its programs are.

    An environment of its own, with the wheel: the one of the repository has rodlift as the
    folder ``src`` of a checkout, from which it is one step to the answers.
    """
    environment = folder / "environment"
    subprocess.run(["uv", "build", "--quiet", "--wheel", "--out-dir", folder, ROOT], check=True)
    (wheel,) = folder.glob("rodlift-*.whl")
    subprocess.run(["uv", "venv", "--quiet", environment], check=True)
    subprocess.run(["uv", "pip", "install", "--quiet", "--python", environment, wheel], check=True)
    return environment / ("Scripts" if os.name == "nt" else "bin")


def _what_it_has(arm: str, programs: Path | None) -> list[str]:
    """The options of the client that give a model what its arm has, and no more."""
    if arm in SUBJECTS["skill"]:
        if programs is None:
            raise ValueError("a model with a shell needs the folder of the programs of rodlift")
        return [
            "--setting-sources", "project", "--tools", "Bash,Read,Write,Edit,Skill",
            "--mcp-config", json.dumps({"mcpServers": {}}),
            "--settings", json.dumps(_sandbox(programs)), "--permission-mode", "acceptEdits",
            "--allowedTools", "Bash",  # any command: it is the sandbox that holds it
        ]  # fmt: skip
    server = {"command": sys.executable, "args": ["-m", "rodlift.mcp"]}
    servers = {"rodlift": server} if arm == WITH_TOOLS else {}
    return [
        "--setting-sources", "", "--tools", "",
        "--mcp-config", json.dumps({"mcpServers": servers}),
        "--settings", json.dumps(_NO_MEMORY), "--allowedTools", "mcp__rodlift__*",
    ]  # fmt: skip


def claude_code(
    question: Question,
    arm: str,
    *,
    model: str | None = None,
    program: Sequence[str] = ("claude",),
    programs: Path | None = None,
) -> Talk:
    """One conversation with Claude Code. ``programs`` is what :func:`installed` gives."""
    command = [
        *program, "-p", "--output-format", "stream-json", "--verbose",
        "--no-session-persistence", "--strict-mcp-config", *_what_it_has(arm, programs),
        "--max-budget-usd", str(END_OF_A_TALK), *(["--model", model] if model else []),
    ]  # fmt: skip
    path = os.environ.get("PATH", "")
    around = {**os.environ, "PATH": f"{programs}{os.pathsep}{path}" if programs else path}
    with tempfile.TemporaryDirectory() as folder:
        if arm == WITH_SKILL:
            shutil.copytree(SKILL, Path(folder, ".claude", "skills", SKILL.name))
        try:
            ran = subprocess.run(
                command, input=question.prompt, capture_output=True, encoding="utf-8",
                cwd=folder, env=around, timeout=LONGEST_TALK, check=False,
            )  # fmt: skip
        except subprocess.TimeoutExpired:
            # What it cost is not known: the most that it can have cost is counted.
            return Talk(question.name, arm, "", cost=MOST_OF_A_TALK, error="it took too long")
    return read_stream(question.name, arm, ran.stdout.splitlines(), ran.stderr)


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    return "".join(part.get("text", "") for part in content if isinstance(part, dict))


def _answer_of(content: Any) -> dict[str, Any] | None:
    try:
        answer = json.loads(_text_of(content))
    except ValueError:
        return None
    return answer if isinstance(answer, dict) and "status" in answer else None


def read_stream(question: str, arm: str, lines: Iterable[str], said: str = "") -> Talk:
    """The conversation that Claude Code writes as JSON, one event on each line."""
    asked: list[tuple[str, str, dict[str, Any]]] = []
    answers: dict[str, dict[str, Any] | None] = {}
    client = model = reply = ""
    tokens = 0
    end: dict[str, Any] = {}
    has: dict[str, bool] = {}
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:  # a line that is no event does not cost the conversation
            continue
        if event["type"] == "system" and event.get("subtype") == "init":
            client, model = f"Claude Code {event['claude_code_version']}", event["model"]
            has = {
                WITH_TOOLS: any(tool.startswith("mcp__rodlift__") for tool in event["tools"]),
                WITH_SKILL: SKILL.name in event.get("skills", ()),
            }
        elif event["type"] == "result":
            end = event
        elif event["type"] in {"assistant", "user"}:
            message = event["message"]
            if event["type"] == "assistant" and not tokens:
                tokens = sum(
                    count for name, count in message.get("usage", {}).items()
                    if name.endswith("input_tokens") and isinstance(count, int)
                )  # fmt: skip
            for part in message["content"] if isinstance(message["content"], list) else ():
                if part["type"] == "text" and event["type"] == "assistant":
                    reply = part["text"]
                elif part["type"] == "tool_use":
                    name = part["name"].removeprefix("mcp__rodlift__")
                    asked.append((part["id"], name, part["input"]))
                elif part["type"] == "tool_result":
                    refused = part.get("is_error", False)
                    content = None if refused else _answer_of(part["content"])
                    answers[part["tool_use_id"]] = content
    error = ""
    if not end:
        error = said.strip()[-300:] or "the client gave no result"
    elif end["subtype"] != "success":
        error = end["subtype"]
    elif end["is_error"]:  # the model did not answer: no credit, or no such model
        error = end["result"]
    else:
        for what, is_there in has.items():
            if is_there != (arm == what):
                error = f"the {what} of rodlift: {'there' if is_there else 'not there'}"
    return Talk(
        question,
        arm,
        reply,
        tuple(Call(name, given, answers.get(key)) for key, name, given in asked),
        client,
        model,
        # Without a last event what it cost is not known: the most is counted.
        cost=float(end["total_cost_usd"]) if "total_cost_usd" in end else MOST_OF_A_TALK,
        seconds=float(end.get("duration_ms", 0.0)) / 1000.0,
        tokens=tokens,
        error=error,
        day=datetime.datetime.now(tz=datetime.UTC).date().isoformat(),
    )


# --------------------------------------------------------------------------- #
# A run, within its budget
# --------------------------------------------------------------------------- #
class _Purse:
    """What may still be spent. A conversation takes the most that it can cost, and gives
    back what it did not spend."""

    def __init__(self, budget: float) -> None:
        self.left = budget
        self._change = threading.Condition()
        self._open = 0

    def take(self) -> bool:
        """Whether one more conversation fits: waits for those that run, if they may tell."""
        with self._change:
            while self.left < MOST_OF_A_TALK and self._open:
                self._change.wait()
            if self.left < MOST_OF_A_TALK:
                return False
            self.left -= MOST_OF_A_TALK
            self._open += 1
            return True

    def give_back(self, cost: float) -> None:
        with self._change:
            self.left += MOST_OF_A_TALK - cost
            self._open -= 1
            self._change.notify_all()


def run(
    questions: Iterable[Question],
    client: Client,
    *,
    budget: float,
    runs: int = 3,
    arms: Sequence[str] = SUBJECTS["server"],
    jobs: int = 4,
    heard: Callable[[Talk], None] = lambda _: None,
) -> tuple[list[Talk], int]:
    """The conversations, and how many the budget left out.

    Every question is put once before any is put again, so that a budget that is too small
    leaves out runs and not questions.
    """
    wanted = [
        (question, arm)
        for _ in range(runs)
        for question in questions
        for arm in arms
        if arm in question.arms()
    ]
    purse = _Purse(budget)

    def one(asked: tuple[Question, str]) -> Talk | None:
        if not purse.take():
            return None
        cost = MOST_OF_A_TALK
        try:
            talk = client(*asked)
            cost = talk.cost
        finally:
            purse.give_back(cost)
        heard(talk)
        return talk

    with ThreadPoolExecutor(jobs) as pool:
        talks = list(pool.map(one, wanted))
    kept = [talk for talk in talks if talk is not None]
    return kept, len(wanted) - len(kept)


# --------------------------------------------------------------------------- #
# The record
# --------------------------------------------------------------------------- #
def _one(names: Iterable[str]) -> str:
    return ", ".join(sorted({name for name in names if name}))


def scores(questions: Mapping[str, Question], talks: Sequence[Talk]) -> dict[str, Any]:
    """For each question and arm how many conversations pass, and which checks failed."""
    found: dict[str, Any] = {}
    for name, question in questions.items():
        for arm in question.arms():
            of_it = [talk for talk in talks if (talk.question, talk.arm) == (name, arm)]
            if not of_it:
                continue
            failed: dict[str, int] = {}
            for talk in of_it:
                missed = [check for check, has in checks(question, talk).items() if not has]
                for check in ["no reply"] if talk.error else missed:
                    failed[check] = failed.get(check, 0) + 1
            score: dict[str, Any] = {
                "passed": sum(passes(question, talk) for talk in of_it),
                "of": len(of_it),
            }
            found.setdefault(name, {})[arm] = {**score, **({"failed": failed} if failed else {})}
    return found


def record(questions: Mapping[str, Question], talks: Sequence[Talk]) -> dict[str, Any]:
    """What is kept of a run: with which rodlift, client and model, its cost and its scores."""
    return {
        "rodlift": _one(talk.rodlift for talk in talks),
        "client": _one(talk.client for talk in talks),
        "model": _one(talk.model for talk in talks),
        "date": _one(talk.day for talk in talks),
        "cost_usd": round(math.fsum(talk.cost for talk in talks), 2),
        "tokens_of_the_first_request": {
            arm: max(talk.tokens for talk in talks if talk.arm == arm)
            for arm in ARMS
            if any(talk.arm == arm for talk in talks)
        },
        "questions": scores(questions, talks),
    }


def table(found: Mapping[str, Any], arms: tuple[str, str]) -> str:
    """The scores of two arms as a table of Markdown, for a pull request."""
    first, second = (HEADINGS[arm] for arm in arms)
    rows = [f"| Question | {first} | {second} | What failed {first.lower()} |", "|:--|--:|--:|:--|"]
    totals = {arm: [0, 0] for arm in arms}
    for name, by_arm in found["questions"].items():
        cells = []
        for arm in arms:
            score = by_arm.get(arm)
            cells.append(f"{score['passed']} of {score['of']}" if score else "-")
            if score:
                totals[arm][0] += score["passed"]
                totals[arm][1] += score["of"]
        failed = by_arm.get(arms[0], {}).get("failed", {})
        rows.append(f"| {name} | {' | '.join(cells)} | {', '.join(failed) or '-'} |")
    ends = [f"{passed} of {of}" for passed, of in totals.values()]
    rows.append(f"| **All** | {' | '.join(ends)} | |")
    return "\n".join(rows)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Put the questions of tests/assistant_questions.toml to a model, and score it."
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--budget", type=float, metavar="USD", help="the most that this run may spend"
    )
    source.add_argument(
        "--from", dest="talks", type=Path, metavar="FILE",
        help="score the conversations of a file that --out wrote, and ask no model",
    )  # fmt: skip
    parser.add_argument(
        "--subject", choices=SUBJECTS, default="server",
        help="what is measured: the server, or the skill for coding agents",
    )  # fmt: skip
    parser.add_argument("--only", action="append", metavar="QUESTION", help="can repeat")
    parser.add_argument("--arm", action="append", choices=ARMS, help="can repeat; both without it")
    parser.add_argument("--runs", type=int, default=3, help="times each question is put")
    parser.add_argument("--jobs", type=int, default=4, help="conversations at a time")
    parser.add_argument("--model", help="the model of the client; its default without it")
    parser.add_argument("--out", type=Path, metavar="FILE", help="keep the conversations")
    parser.add_argument("--update", action="store_true", help=f"write tests/{RECORD.name}")
    return parser


def main(
    arguments: Sequence[str] | None = None,
    *,
    client: Client | None = None,
    record_file: Path = RECORD,
) -> int:
    parser = _parser()
    options = parser.parse_args(arguments)
    questions = read_questions()
    unknown = sorted(set(options.only or ()) - set(questions))
    if unknown:
        parser.error(f"no question {', '.join(unknown)}: there are {', '.join(questions)}")
    if options.only:
        questions = {name: each for name, each in questions.items() if name in options.only}
    arms = SUBJECTS[options.subject]
    if set(options.arm or ()) - set(arms):
        parser.error(f"the arms of the {options.subject} are {' and '.join(arms)}")
    if options.update and (options.only or options.arm):
        parser.error("--update writes the record of all the questions, in both arms")
    left_out = 0
    if options.talks is not None:
        lines = options.talks.read_text(encoding="utf-8").splitlines()
        read = [Talk.read(json.loads(line)) for line in lines]
        talks = [talk for talk in read if talk.question in questions and talk.arm in arms]
    else:
        if options.out is not None:
            try:
                options.out.touch(exist_ok=False)
            except FileExistsError:
                parser.error(f"{options.out} exists: a run does not write over another")

        one_at_a_time = threading.Lock()

        def heard(talk: Talk) -> None:
            said = "passes" if passes(questions[talk.question], talk) else "fails"
            why = f" ({talk.error})" if talk.error else ""
            with one_at_a_time:
                if options.out is not None:
                    with options.out.open("a", encoding="utf-8", newline="\n") as file:
                        file.write(json.dumps(dataclasses.asdict(talk), ensure_ascii=False) + "\n")
                print(f"{talk.question}, {talk.arm}: {said}{why}, {talk.cost:.2f} USD",
                      file=sys.stderr, flush=True)  # fmt: skip

        with tempfile.TemporaryDirectory() as folder:
            programs = None
            if client is None and options.subject == "skill":
                programs = installed(Path(folder))

            def ask(question: Question, arm: str) -> Talk:
                return claude_code(question, arm, model=options.model, programs=programs)

            talks, left_out = run(
                questions.values(), client or ask, budget=options.budget, runs=options.runs,
                arms=options.arm or arms, jobs=options.jobs, heard=heard,
            )  # fmt: skip
    found = record(questions, talks)
    print(table(found, arms))
    print(f"\n{found['client']}, {found['model']}: {found['cost_usd']:.2f} USD")
    if left_out:
        print(f"the budget left {left_out} conversations out")
    if options.update:
        if left_out:
            parser.error("the record is not written: the budget left conversations out")
        kept = json.loads(record_file.read_text("utf-8")) if record_file.exists() else {}
        both = {name: {**kept, options.subject: found}.get(name) for name in SUBJECTS}
        text = json.dumps({name: each for name, each in both.items() if each}, indent=1) + "\n"
        record_file.write_text(text, encoding="utf-8", newline="\n")
    return 1 if left_out else 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
