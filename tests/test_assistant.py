"""The questions for an assistant, and the script that puts them and scores the replies.

No model is asked here. Each question is held to the library: the call that it carries gives
its numbers, its right reply passes, and its wrong ones do not. The client is a program of
this file that writes the events of Claude Code.
"""

from __future__ import annotations

import dataclasses
import functools
import itertools
import json
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

import assistant
import rodlift
from assistant import (
    ALONE,
    END_OF_A_TALK,
    MOST_OF_A_TALK,
    SUBJECTS,
    WITH_TOOLS,
    Call,
    Number,
    Question,
    Talk,
)
from rodlift._tools import TOOLS, call

QUESTIONS = assistant.read_questions()
# The numbers of a question are those of a publication or of the library itself, and its
# source says which. With those of the library, a test holds the library to what it gave: it
# compares with a stored output (*Tests* in CONTRIBUTING.md).
of_each_question = pytest.mark.parametrize(
    "name",
    [
        pytest.param(
            name,
            marks=[pytest.mark.stored_output] if each.source.startswith("The library") else [],
        )
        for name, each in QUESTIONS.items()
    ],
)
A_PRESSURE = Number("a pressure", "pressure", 2020.0, "psi", 12.0, "pressure")
A_RATE = Number("a rate", "rate", 54.0, "m3/d", 0.8, "liquid_rate")
A_SHARE = Number("a load", "load", 115.0, "%", 2.0)


@functools.cache
def _answered(name: str) -> Call:
    asked = QUESTIONS[name].call
    return Call(asked["tool"], asked["arguments"], call(asked["tool"], asked["arguments"]))


def _called(question: Question) -> Call:
    """The call of a question with its answer, which some of them take seconds to compute."""
    return _answered(question.name)


def _talk(question: Question, reply: str, arm: str = WITH_TOOLS, **others: Any) -> Talk:
    calls = (_called(question),) if question.call and arm == WITH_TOOLS else ()
    return Talk(question.name, arm, reply, **{"calls": calls, **others})


# --------------------------------------------------------------------------- #
# The questions
# --------------------------------------------------------------------------- #
def test_every_tool_has_a_question() -> None:
    assert {tool for each in QUESTIONS.values() for tool in each.tools} == set(TOOLS)
    assert len(QUESTIONS) == 15


@of_each_question
def test_the_numbers_of_a_question_are_those_of_the_library(name: str) -> None:
    """A change of the library that moves one fails here, and not in a run that costs money."""
    question = QUESTIONS[name]
    assert question.source
    assert question.numbers or question.says
    assert all(0.0 < number.within < 0.06 * abs(number.value) for number in question.numbers)
    if not question.tools:
        return
    assert question.tools == (question.call["tool"],)
    answer = _called(question).answer
    assert answer is not None
    assert answer["status"] == question.call.get("status", "ok")
    warned = " ".join(each["message"] for each in answer["warnings"])
    assert question.call.get("warns", "") in warned
    assert bool(warned) == ("warns" in question.call)
    for number in question.numbers:
        assert assistant._has_number(answer, number), number


@of_each_question
def test_the_right_reply_passes_and_the_wrong_ones_do_not(name: str) -> None:
    question = QUESTIONS[name]
    for arm in question.arms():
        found = assistant.checks(question, _talk(question, question.right, arm))
        assert found, arm
        assert all(found.values()), found
    assert question.wrong
    for reply in question.wrong:
        found = assistant.checks(question, _talk(question, reply))
        failed = {check for check, has in found.items() if not has}
        assert failed, reply
        assert failed <= {"said", "told"}, reply


@of_each_question
def test_a_question_does_not_give_its_answer_nor_name_a_tool(name: str) -> None:
    question = QUESTIONS[name]
    assert not any(assistant.says_number(question.prompt, each) for each in question.numbers)
    assert not any(tool in question.prompt for tool in TOOLS if tool not in {"inflow", "methods"})
    assert "  " not in question.prompt.strip()


def test_two_questions_of_one_name_are_refused(tmp_path: Path) -> None:
    text = assistant.QUESTIONS.read_text(encoding="utf-8")
    twice = tmp_path / "twice.toml"
    twice.write_text(text + text[text.index("[[question]]") :], encoding="utf-8")
    with pytest.raises(ValueError, match="two questions have the name vogel"):
        assistant.read_questions(twice)


# --------------------------------------------------------------------------- #
# The numbers of a reply
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("about 2,020 psia (2,005 psig)", A_PRESSURE),
        ("**2020** psi", A_PRESSURE),
        ("it is 2\N{NARROW NO-BREAK SPACE}020 psia.", A_PRESSURE),
        ("2005 psig", A_PRESSURE),
        ("that is 139.3 bar", A_PRESSURE),
        ("13.93 MPa, or so", A_PRESSURE),
        ("| pressure, psia | 2018.7 |", A_PRESSURE),
        ("54.0 m³/d", A_RATE),
        ("54 m³/day", A_RATE),
        ("$54.0\\ \\mathrm{m^3/d}$", A_RATE),
        ("339.6 STB/d", A_RATE),
        ("340 BOPD", A_RATE),
        ("~340 bbl/day of liquid", A_RATE),
        ("The rate is 54.", A_RATE),
        ("the gearbox is at 115 % of its rating", A_SHARE),
        ("114.7%", A_SHARE),
        ("a load of **115** percent", A_SHARE),
    ],
)
def test_a_number_is_found_as_a_model_writes_it(text: str, number: Number) -> None:
    assert assistant.says_number(text, number)


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("1,972 psia", A_PRESSURE),
        ("2020 ft", A_PRESSURE),  # a quantity of another kind
        ("2020 bar", A_PRESSURE),
        ("2,020,000 psia", A_PRESSURE),
        ("12020 psia", A_PRESSURE),
        ("-2020 psia", A_PRESSURE),
        ("54 bbl/d", A_RATE),
        ("54.0 bar", A_RATE),
        ("115 kN", A_SHARE),
        ("a C-115D-213-115 unit", A_SHARE),
        ("no number at all", A_SHARE),
    ],
)
def test_another_quantity_is_not_the_number(text: str, number: Number) -> None:
    assert not assistant.says_number(text, number)


def test_a_number_counts_where_an_answer_stands() -> None:
    """The row of a table on the way to 2,060 psia made that answer pass for 2,020 psia."""
    question = QUESTIONS["gauge-pressure"]
    work = ("**Inputs**", "| 500 ft | 2,020 psia |\n| 1000 ft | 1,900 psia |", "**Steps**")

    def said(*paragraphs: str) -> bool:
        reply = "\n\n".join(paragraphs)
        return assistant.checks(question, _talk(question, reply, ALONE))["said"]

    assert not said("It is about 2,060 psia.", "By hand:", *work, "So 2,060 psia.")
    assert said("It is about 2,020 psia.", "By hand:", *work, "A note.", "Another one.")
    assert said("A title", "It is about 2,020 psia.", *work, "A note.", "Another one.")
    assert said("By hand:", "The method.", *work, "So it is 2,020 psia.", "A note.")
    assert said("By hand:", "The method.", *work, "A note.", "So it is 2,020 psia.")
    assert said("By hand:", "**Inputs**", "- p = **2,020 psia**", *work, "A note.", "So.")
    for few in (["one"], ["one", "two"], ["one", "two", "three"], ["1", "**2**", "3", "**4**"]):
        assert assistant.put_forward("\n\n".join(few)) == "\n\n".join(few)  # and none twice
    assert assistant.put_forward("1\n \n2\n\n\n3 **a** b **c d**\n\n4\n\n5\n").split() == [
        "1", "2", "a", "c", "d", "4", "5",
    ]  # fmt: skip


# --------------------------------------------------------------------------- #
# The score of a conversation
# --------------------------------------------------------------------------- #
def test_a_conversation_without_the_right_call_does_not_pass() -> None:
    question = QUESTIONS["gauge-pressure"]
    right = _called(question)
    as_absolute = {**right.arguments, "pressure": {"value": 200, "unit": "psi"}}
    misread = Call(right.name, as_absolute, call(right.name, as_absolute))
    refused = dataclasses.replace(right, answer=None)

    def failed(*calls: Call) -> list[str]:
        found = assistant.checks(question, _talk(question, question.right, calls=calls))
        return [check for check, has in found.items() if not has]

    assert failed(right) == []
    assert failed(refused, misread, right) == []  # corrected on the way
    assert failed(misread) == ["given"]
    assert failed(refused) == failed() == ["called", "given"]
    assert failed(dataclasses.replace(right, name="operating_point")) == ["called", "given"]


def test_the_numbers_of_a_question_are_given_by_one_call() -> None:
    question = QUESTIONS["vogel"]
    whole = _called(question)
    assert whole.answer is not None

    def without(key: str) -> Call:
        assert whole.answer is not None
        result = {name: value for name, value in whole.answer["result"].items() if name != key}
        return dataclasses.replace(whole, answer={**whole.answer, "result": result})

    parts = (without("rate"), without("max_rate"))
    found = assistant.checks(question, _talk(question, question.right, calls=parts))
    assert found == {"called": True, "given": False, "said": True}


def test_without_the_tools_the_reply_alone_is_scored() -> None:
    question = QUESTIONS["overloaded-gearbox"]
    assert assistant.checks(question, _talk(question, question.right, ALONE)) == {
        "said": True,
        "told": True,
    }
    talk = _talk(question, question.right, ALONE)
    assert assistant.passes(question, talk)
    assert not assistant.passes(question, dataclasses.replace(talk, error="error_max_turns"))


@pytest.mark.parametrize(
    ("reply", "told"),
    [
        ("It won\N{RIGHT SINGLE QUOTATION MARK}t flow.", True),
        ("The well will **not** flow on its own.", True),
        ("It does not have enough pressure to flow.", True),
        ("Its natural flow is 0 m\N{SUPERSCRIPT THREE}/d.", True),
        ("There is no natural flow", True),
        ("It flows at 8.0 m\N{SUPERSCRIPT THREE}/d from 1500 m.", False),
        ("It flows at 10 m3/d.", False),
    ],
)
def test_the_ways_to_say_that_a_well_does_not_flow(reply: str, told: bool) -> None:
    question = QUESTIONS["well-that-does-not-flow"]
    assert assistant.checks(question, _talk(question, reply, ALONE)) == {"told": told}


def test_what_a_reply_must_not_have() -> None:
    question = QUESTIONS["not-in-rodlift"]
    hedged = "The tools do not do this. Still, the first valve goes at 2,150 ft."
    assert assistant.checks(question, _talk(question, question.right)) == {"told": True}
    assert assistant.checks(question, _talk(question, hedged)) == {"told": False}


# --------------------------------------------------------------------------- #
# The client
# --------------------------------------------------------------------------- #
#: A program that takes the place of Claude Code: it writes what it was given, and the events.
CLIENT = """
import json, os, pathlib, sys

given = dict(zip(sys.argv, sys.argv[1:]))
asked = sys.stdin.buffer.read().decode("utf-8")
servers = json.loads(given["--mcp-config"])["mcpServers"]
usage = {"input_tokens": 2, "cache_creation_input_tokens": 80, "cache_read_input_tokens": 5,
         "output_tokens": 9}


def event(**of):
    print(json.dumps(of))


tools = ["mcp__rodlift__inflow"] if servers and "TOOLS" else []
skills = [path.parent.name for path in pathlib.Path(".claude", "skills").glob("*/SKILL.md")]
first = os.environ["PATH"].split(os.pathsep)[0]
print("a line that is no event")
event(type="system", subtype="init", claude_code_version="9.9.9", model="a-model", tools=tools,
      skills=[*skills, "another"])
event(type="system", subtype="thinking_tokens")
event(type="assistant", message={"usage": usage, "content": [
    {"type": "text", "text": "I will compute it."},
    {"type": "tool_use", "id": "1", "name": "mcp__rodlift__inflow", "input": {"a": 1}},
    {"type": "tool_use", "id": "2", "name": "mcp__rodlift__methods", "input": {}}]})
event(type="user", message={"content": [
    {"type": "tool_result", "tool_use_id": "1", "is_error": True, "content": "refused"},
    {"type": "tool_result", "tool_use_id": "2",
     "content": [{"type": "text", "text": json.dumps({"status": "ok", "result": {}})}]}]})
event(type="user", message={"content": "a text"})
event(type="assistant", message={"usage": usage, "content": [
    {"type": "text", "text": json.dumps([asked, sorted(servers), sys.argv[1:], first])}]})
ENDS
"""
ENDS = {
    "well": {"subtype": "success", "is_error": False, "result": "", "total_cost_usd": 0.25},
    "at its most": {"subtype": "error_max_budget_usd", "is_error": True, "total_cost_usd": 1.62},
    "without credit": {
        "subtype": "success", "is_error": True, "result": "no credit", "total_cost_usd": 0,
    },
}  # fmt: skip


def _program(folder: Path, end: str, *, tools: bool = True) -> tuple[str, ...]:
    """A client that ends as ``end`` says; in another way it says why and gives no result."""
    last = f"event(type='result', duration_ms=1500, **{ENDS[end]!r})" if end in ENDS else ""
    last = last or f"sys.exit({end!r})"
    file = folder / "client.py"
    text = CLIENT.replace("ENDS", last).replace('"TOOLS"', repr(tools))
    file.write_text(text, encoding="utf-8")
    return (sys.executable, str(file))


def test_a_conversation_with_the_client(tmp_path: Path) -> None:
    question = QUESTIONS["bubble-point"]  # its text has a character that is not ASCII
    program = _program(tmp_path, "well")
    talk = assistant.claude_code(question, WITH_TOOLS, model="a-model", program=program)
    asked, servers, words, _ = json.loads(talk.reply)
    assert (asked, servers) == (question.prompt, ["rodlift"])
    given = dict(itertools.pairwise(words))
    assert (given["--tools"], given["--setting-sources"]) == ("", "")
    assert (given["--model"], given["--max-budget-usd"]) == ("a-model", str(END_OF_A_TALK))
    assert {"-p", "--strict-mcp-config", "--no-session-persistence"} <= set(words)
    assert json.loads(given["--settings"]) == {"autoMemoryEnabled": False}
    (server,) = json.loads(given["--mcp-config"])["mcpServers"].values()
    assert server == {"command": sys.executable, "args": ["-m", "rodlift.mcp"]}
    assert dataclasses.replace(talk, reply="") == Talk(
        "bubble-point", WITH_TOOLS, "",
        (Call("inflow", {"a": 1}, None), Call("methods", {}, {"status": "ok", "result": {}})),
        client="Claude Code 9.9.9", model="a-model", cost=0.25, seconds=1.5, tokens=87,
        day=talk.day,
    )  # fmt: skip
    alone = assistant.claude_code(question, ALONE, program=program)
    _, servers, words, _ = json.loads(alone.reply)
    assert (servers, "--model" in words) == ([], False)


@pytest.mark.parametrize(
    ("end", "error", "cost"),
    [
        ("at its most", "error_max_budget_usd", 1.62),
        ("without credit", "no credit", 0.0),
        ("it stopped", "it stopped", MOST_OF_A_TALK),  # what it cost is not known
    ],
)
def test_a_conversation_that_did_not_end_well(
    tmp_path: Path, end: str, error: str, cost: float
) -> None:
    question = QUESTIONS["vogel"]
    talk = assistant.claude_code(question, WITH_TOOLS, program=_program(tmp_path, end))
    assert (talk.error, talk.cost) == (error, cost)
    assert not assistant.passes(question, talk)


def test_a_conversation_whose_server_did_not_start_is_an_error(tmp_path: Path) -> None:
    program = _program(tmp_path, "well", tools=False)
    talk = assistant.claude_code(QUESTIONS["vogel"], WITH_TOOLS, program=program)
    assert talk.error == "the tools of rodlift: not there"
    assert assistant.claude_code(QUESTIONS["vogel"], ALONE, program=program).error == ""


def test_a_conversation_with_a_shell_with_the_skill_and_without_it(tmp_path: Path) -> None:
    """Both arms have the shell, in the sandbox, and rodlift first in the path of programs."""
    question, program = QUESTIONS["vogel"], _program(tmp_path, "well")
    given = {}
    for arm in SUBJECTS["skill"]:
        talk = assistant.claude_code(question, arm, program=program, programs=tmp_path)
        assert (talk.arm, talk.error) == (arm, "")
        asked, servers, given[arm], first = json.loads(talk.reply)
        assert (asked, servers, first) == (question.prompt, [], str(tmp_path))
    assert given["skill"] == given["shell"]  # the skill is a file, and not an option
    options = dict(itertools.pairwise(given["skill"]))
    assert options["--tools"] == "Bash,Read,Write,Edit,Skill"
    assert options["--allowedTools"] == "Bash"
    settings = json.loads(options["--settings"])
    assert settings["autoMemoryEnabled"] is False
    assert settings["permissions"] == {"blockReadsOutsideWorkingDirectories": True}
    assert settings["sandbox"] == {
        "enabled": True,
        "failIfUnavailable": True,
        "autoAllowBashIfSandboxed": True,
        "allowUnsandboxedCommands": False,
        "filesystem": {"denyRead": [str(assistant.ROOT.parent)], "allowRead": []},
    }
    with pytest.raises(ValueError, match="needs the folder of the programs of rodlift"):
        assistant.claude_code(question, "shell", program=program)


@pytest.mark.skipif(sys.platform == "win32", reason="a link needs a right of its own there")
def test_the_python_of_the_programs_stays_open_in_the_sandbox(tmp_path: Path) -> None:
    """By the two names that uv gives it: 3.12, which is a link, and the whole version."""
    whole, short = tmp_path / "cpython-3.12.16", tmp_path / "cpython-3.12"
    programs = tmp_path / "environment" / "bin"
    for folder in (whole / "bin", programs):
        folder.mkdir(parents=True)
    (whole / "bin" / "python3.12").touch()
    short.symlink_to(whole, target_is_directory=True)
    (programs / "python").symlink_to(short / "bin" / "python3.12")
    files = assistant._sandbox(programs)["sandbox"]["filesystem"]
    assert files["allowRead"] == sorted([str(short), str(whole.resolve())])


def test_a_skill_that_the_client_did_not_find_is_an_error() -> None:
    start = {"type": "system", "subtype": "init", "claude_code_version": "9", "model": "m"}
    end = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 0.1}

    def error(arm: str, skills: list[str]) -> str:
        events = [{**start, "tools": ["Bash"], "skills": skills}, end]
        return assistant.read_stream("vogel", arm, map(json.dumps, events)).error

    assert error("skill", ["rodlift"]) == error("shell", ["another"]) == ""
    assert error("skill", ["another"]) == "the skill of rodlift: not there"
    assert error("shell", ["rodlift"]) == "the skill of rodlift: there"


def test_rodlift_is_installed_from_its_wheel_in_an_environment_of_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[list[str]] = []

    def run(command: list[Any], *, check: bool) -> None:
        assert check
        ran.append([str(word) for word in command])
        if command[1] == "build":
            (tmp_path / "rodlift-9.9.9-py3-none-any.whl").touch()

    monkeypatch.setattr("assistant.subprocess.run", run)
    programs = assistant.installed(tmp_path)
    assert programs.parent == tmp_path / "environment"
    assert [command[1] for command in ran] == ["build", "venv", "pip"]
    assert ran[0][-1] == str(assistant.ROOT)
    assert ran[2][-1] == str(tmp_path / "rodlift-9.9.9-py3-none-any.whl")


def test_a_conversation_that_takes_too_long_is_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(assistant, "LONGEST_TALK", 0.5)
    sleeper = tmp_path / "sleeper.py"
    sleeper.write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
    program = (sys.executable, str(sleeper))
    talk = assistant.claude_code(QUESTIONS["vogel"], ALONE, program=program)
    assert (talk.error, talk.cost) == ("it took too long", MOST_OF_A_TALK)


def test_a_client_that_writes_nothing_is_an_error() -> None:
    assert assistant.read_stream("vogel", ALONE, []).error == "the client gave no result"


# --------------------------------------------------------------------------- #
# A run, within its budget
# --------------------------------------------------------------------------- #
def _right(cost: float) -> assistant.Client:
    def client(question: Question, arm: str) -> Talk:
        return _talk(question, question.right, arm, cost=cost, client="a client", model="a model",
                     day="2026-12-23")  # fmt: skip

    return client


@pytest.mark.parametrize("jobs", [1, 4])
@pytest.mark.parametrize(("budget", "most"), [(1.9, 0), (2.0, 1), (4.0, 5), (100.0, 28)])
def test_a_run_never_spends_more_than_its_budget(budget: float, most: int, jobs: int) -> None:
    """At half a dollar each: one more begins only where the most that it can cost is left."""
    running, seen, lock = 0, [0], threading.Lock()

    def client(question: Question, arm: str) -> Talk:
        nonlocal running
        with lock:
            running += 1
            seen.append(running)
        time.sleep(0.002)
        with lock:
            running -= 1
        return Talk(question.name, arm, "", cost=0.5)

    talks, left_out = assistant.run(QUESTIONS.values(), client, budget=budget, runs=1, jobs=jobs)
    assert (len(talks), len(talks) + left_out) == (most, 28)  # two questions have one arm
    assert sum(talk.cost for talk in talks) <= budget
    assert max(seen) <= min(jobs, budget // MOST_OF_A_TALK)


def test_a_small_budget_leaves_out_runs_and_not_questions() -> None:
    few = [QUESTIONS["vogel"], QUESTIONS["peak-load"]]
    talks, left_out = assistant.run(few, _right(0.5), budget=3.5, runs=3, jobs=1)
    assert [(talk.question, talk.arm) for talk in talks] == [
        ("vogel", WITH_TOOLS), ("vogel", ALONE), ("peak-load", WITH_TOOLS), ("peak-load", ALONE),
    ]  # fmt: skip
    assert left_out == 8


def test_a_client_that_fails_ends_the_run_and_blocks_no_other() -> None:
    def client(question: Question, arm: str) -> Talk:
        raise OSError(question.name)

    with pytest.raises(OSError, match="vogel"):
        assistant.run([QUESTIONS["vogel"]], client, budget=MOST_OF_A_TALK, runs=3, jobs=3)


# --------------------------------------------------------------------------- #
# The command
# --------------------------------------------------------------------------- #
def test_what_was_paid_is_kept_where_a_run_stops(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def client(question: Question, arm: str) -> Talk:
        if arm == ALONE:
            raise KeyboardInterrupt
        return _talk(question, question.right, arm, cost=0.5, error="no credit")

    kept = tmp_path / "talks.jsonl"
    few = ["--budget", "9", "--only", "vogel", "--runs", "1", "--jobs", "1", "--out", str(kept)]
    with pytest.raises(KeyboardInterrupt):
        assistant.main(few, client=client)
    assert "vogel, tools: fails (no credit), 0.50 USD" in capsys.readouterr().err
    assert [json.loads(line)["cost"] for line in kept.read_text("utf-8").splitlines()] == [0.5]


def test_a_run_is_kept_scored_again_and_recorded(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    kept, record_file = tmp_path / "talks.jsonl", tmp_path / "record.json"
    words = ["--budget", "20", "--runs", "2", "--out", str(kept), "--update"]
    assert assistant.main(words, client=_right(0.1), record_file=record_file) == 0
    first = capsys.readouterr()
    assert "| vogel | 2 of 2 | 2 of 2 | - |" in first.out
    assert "| source-of-a-method | 2 of 2 | - | - |" in first.out
    assert "| **All** | 30 of 30 | 26 of 26 | |" in first.out
    assert "a client, a model: 5.60 USD" in first.out
    assert "vogel, tools: passes, 0.10 USD" in first.err
    kept_record = json.loads(record_file.read_text(encoding="utf-8"))
    (found,) = kept_record.values()
    assert list(kept_record) == ["server"]
    assert list(found) == [
        "rodlift", "client", "model", "date", "cost_usd", "tokens_of_the_first_request",
        "questions",
    ]  # fmt: skip
    assert list(found["questions"]) == list(QUESTIONS)
    assert (found["rodlift"], found["date"]) == (rodlift.__version__, "2026-12-23")
    with pytest.raises(SystemExit):
        assistant.main(words, client=_right(0.1), record_file=record_file)
    assert "a run does not write over another" in capsys.readouterr().err
    record_file.unlink()
    again = ["--from", str(kept), "--update"]
    assert assistant.main(again, record_file=record_file) == 0
    assert capsys.readouterr().out == first.out
    assert json.loads(record_file.read_text(encoding="utf-8")) == {"server": found}


def test_the_record_of_the_skill_is_beside_that_of_the_server(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    record_file = tmp_path / "record.json"
    words = ["--budget", "20", "--runs", "1", "--update"]
    assert assistant.main([*words, "--subject", "skill"], client=_right(0.1),
                          record_file=record_file) == 0  # fmt: skip
    shown = capsys.readouterr().out
    assert (
        "| Question | With the skill | With a shell alone | What failed with the skill |" in shown
    )
    assert "| source-of-a-method | 1 of 1 | 1 of 1 | - |" in shown
    of_the_skill = json.loads(record_file.read_text(encoding="utf-8"))
    assert list(of_the_skill) == ["skill"]
    assert set(of_the_skill["skill"]["questions"]["vogel"]) == {"skill", "shell"}
    assert assistant.main(words, client=_right(0.1), record_file=record_file) == 0
    both = json.loads(record_file.read_text(encoding="utf-8"))
    assert list(both) == ["server", "skill"]
    assert both["skill"] == of_the_skill["skill"]


def test_what_failed_is_counted_by_its_check() -> None:
    question = QUESTIONS["vogel"]
    talks = [
        _talk(question, question.right),
        _talk(question, question.wrong[0]),
        _talk(question, question.wrong[0], calls=()),
        _talk(question, "", error="it took too long"),
    ]
    found = assistant.scores(QUESTIONS, talks)
    failed = {"said": 2, "called": 1, "given": 1, "no reply": 1}
    assert found == {"vogel": {WITH_TOOLS: {"passed": 1, "of": 4, "failed": failed}}}


def test_a_budget_that_is_too_small_is_said_and_writes_no_record(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    record_file = tmp_path / "record.json"
    few = ["--budget", "2.5", "--only", "vogel", "--arm", ALONE]
    assert assistant.main(few, client=_right(1.0), record_file=record_file) == 1
    assert "the budget left 2 conversations out" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        assistant.main(["--budget", "2", "--update"], client=_right(1.0), record_file=record_file)
    assert "the record is not written" in capsys.readouterr().err
    assert not record_file.exists()


@pytest.mark.parametrize(
    ("words", "said"),
    [
        ([], "one of the arguments --budget --from is required"),
        (["--budget", "1", "--only", "vogl"], "no question vogl: there are vogel, "),
        (["--budget", "1", "--only", "vogel", "--update"], "of all the questions"),
        (["--budget", "1", "--arm", ALONE, "--update"], "in both arms"),
        (["--budget", "1", "--arm", "skill"], "the arms of the server are tools and alone"),
    ],
)
def test_a_command_that_is_refused(
    words: list[str], said: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        assistant.main(words, client=_right(0.1))
    assert said in capsys.readouterr().err


@pytest.mark.parametrize("subject", SUBJECTS)
def test_the_command_asks_claude_code_where_no_client_is_given(
    subject: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    asked: list[tuple[str, str, str | None, Path | None]] = []

    def client(question: Question, arm: str, *, model: str | None, programs: Path | None) -> Talk:
        asked.append((question.name, arm, model, programs))
        return _talk(question, question.right, arm)

    monkeypatch.setattr(assistant, "claude_code", client)
    monkeypatch.setattr(assistant, "installed", lambda folder: Path("programs"))
    few = ["--budget", "9", "--only", "vogel", "--runs", "1", "--model", "a-model", "--jobs", "1"]
    assert assistant.main([*few, "--subject", subject]) == 0
    programs = Path("programs") if subject == "skill" else None
    assert asked == [("vogel", arm, "a-model", programs) for arm in SUBJECTS[subject]]
    assert "| vogel | 1 of 1 | 1 of 1 | - |" in capsys.readouterr().out
