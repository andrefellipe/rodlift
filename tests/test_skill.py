"""The skill for coding agents (``skills/rodlift``) says what this version of rodlift has.

A skill is a folder that an agent loads when a task calls for it: ``SKILL.md``, which says in
its first lines when that is, and files beside it that the agent opens when it needs them
(https://agentskills.io/specification). An agent follows it to the letter, so a function that
was renamed, or a command that does not exist, would fail in the hands of a user. Here every
name that it writes is looked up in the snapshots of the public API and of the command-line
program, and ``tests/test_docs_examples.py`` runs its examples as it runs those of the
documentation.
"""

from __future__ import annotations

import json
import re
import typing
from pathlib import Path

import pytest

from rodlift import exceptions, units
from rodlift._catalogue import KINDS
from rodlift.nodal import NodalStatus, OperatingPointStatus
from rodlift.rodpump import RodPumpStatus
from rodlift.traverse import TraverseStatus

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "rodlift"
FILES = sorted(SKILL.rglob("*.md"))
API = json.loads((ROOT / "tests" / "public_api.json").read_text(encoding="utf-8"))
COMMANDS = json.loads((ROOT / "tests" / "cli.json").read_text(encoding="utf-8"))["commands"]
STATUSES = {
    status
    for names in (NodalStatus, OperatingPointStatus, RodPumpStatus, TraverseStatus)
    for status in typing.get_args(names)
}
#: The fields of the format, and how long each may be.
FIELDS = {"name": 64, "description": 1024, "license": 100, "compatibility": 500}
of_each_file = pytest.mark.parametrize("path", FILES, ids=lambda path: path.name)


def _parts(text: str) -> tuple[str, str]:
    """The fields at the head of ``SKILL.md`` as they are written, and what follows them."""
    found = re.fullmatch(r"---\n(.*?\n)---\n(.*)", text, re.DOTALL)
    assert found is not None, "SKILL.md begins with its fields, between two lines of ---"
    return found[1], found[2]


def _fields(head: str) -> dict[str, str]:
    """The fields of the head: the few forms of YAML that this one uses."""
    fields: dict[str, str] = {}
    for key, value in re.findall(r"^([a-z-]+):(.*(?:\n .*)*)$", head, re.MULTILINE):
        fields[key] = " ".join(value.removeprefix(" >-").split())
    return fields


def _head() -> dict[str, str]:
    return _fields(_parts((SKILL / "SKILL.md").read_text(encoding="utf-8"))[0])


def test_the_head_is_that_of_the_format() -> None:
    fields = _head()
    assert set(fields) == {*FIELDS, "metadata"}
    for name, longest in FIELDS.items():
        assert 0 < len(fields[name]) <= longest, name
    assert fields["name"] == SKILL.name
    assert re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", fields["name"])
    assert not re.search(r"[<>]", "".join(fields.values()))


def test_the_head_is_yaml() -> None:
    yaml = pytest.importorskip("yaml")
    head, _ = _parts((SKILL / "SKILL.md").read_text(encoding="utf-8"))
    read = yaml.safe_load(head)
    fields = _head()
    assert {name: read[name] for name in FIELDS} == {name: fields[name] for name in FIELDS}
    assert all(isinstance(value, str) for value in read["metadata"].values())


def test_what_is_always_loaded_is_a_page() -> None:
    """The format advises under 500 lines, and details in files that are opened when needed."""
    _, body = _parts((SKILL / "SKILL.md").read_text(encoding="utf-8"))
    assert len(body.split()) < 1100
    assert all(len(path.read_text(encoding="utf-8").splitlines()) < 250 for path in FILES)


def test_each_file_is_linked_from_the_first_and_each_link_leads_to_a_file() -> None:
    first = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    linked = {SKILL / name for name in re.findall(r"\]\((?!https?:)([^)]+)\)", first)}
    assert linked == {path for path in FILES if path.name != "SKILL.md"}
    for path in FILES:
        if path.name != "SKILL.md":  # one level deep, as the format advises
            assert not re.search(r"\]\((?!https?:)", path.read_text(encoding="utf-8")), path


def _unknown_names(text: str) -> set[str]:
    """The names of the package in ``text`` that its public API does not have."""
    known = {"rodlift", *API, *(f"{module}.{name}" for module in API for name in API[module])}
    return set(re.findall(r"\brodlift(?:\.[A-Za-z_]\w*)+", text)) - known


def _unknown_commands(text: str) -> set[str]:
    """The commands and the options in ``text`` that the program does not have."""
    called = set(re.findall(r"(?:`|\$ )rodlift ((?:case )?[a-z]+)", text))
    options = set(re.findall(r"(?<![\w-])--[a-z][a-z-]+", text))
    known = set(re.findall(r"--[a-z][a-z-]+", json.dumps(COMMANDS))) | {"--version", "--help"}
    return (called - set(COMMANDS)) | (options - known)


@of_each_file
def test_every_name_is_one_of_this_version(path: Path) -> None:
    text = path.read_text(encoding="utf-8").replace("rodlift.andrefellipelabs.com", "")
    assert _unknown_names(text) == set()
    assert _unknown_commands(text) == set()


def test_a_name_that_does_not_exist_is_found() -> None:
    text = "`rodlift.pvt.BlackOil` `rodlift.pvt.Oil` `rodlift nodal --units` `rodlift flow --unit`"
    assert _unknown_names(text) == {"rodlift.pvt.Oil"}
    assert _unknown_commands(text) == {"flow", "--unit"}


def test_every_command_has_a_question() -> None:
    """The table of ``SKILL.md`` leaves out only what serves no question about a well."""
    first = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    asked = set(re.findall(r"^\|[^|]+\| `rodlift ([a-z]+)` \|", first, re.MULTILINE))
    assert set(COMMANDS) - asked == {"case check", "case schema"}


def test_each_status_and_each_warning_is_one_of_the_library() -> None:
    text = "".join(path.read_text(encoding="utf-8") for path in FILES)
    named = {"no_flow", "pump_tagging", "pumped_off", "flowing"}
    assert named <= STATUSES
    assert all(re.search(rf'[`"]{status}[`"]', text) for status in named)
    classes = set(re.findall(r"\b\w+(?:Warning|Error)\b", text))
    assert classes >= {"UnitsWarning", "CorrelationRangeWarning", "InvalidInputError"}
    assert all(hasattr(exceptions, name) for name in classes)


def test_the_methods_and_the_units_of_the_text_exist() -> None:
    first = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert "rodlift methods KIND METHOD" in first
    commands = (SKILL / "references" / "command-line.md").read_text(encoding="utf-8")
    for kind, method in re.findall(r"rodlift methods ([a-z_]+) (\w+)", commands):
        assert method in KINDS[kind].names
    for quantity in ("150 psi", "200 psig"):
        assert f'"{quantity}"' in first
        assert units.parse_quantity(quantity, kind="pressure") > 0.0
