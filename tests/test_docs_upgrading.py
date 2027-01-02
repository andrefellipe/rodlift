"""The page *Upgrading* has a section for every step from one release to the next.

What a user has to know before an upgrade stands once in each language, on that page, and
the section of a release in the changelog links to it (#562). The step to the coming release
is written as its changes arrive, and says that the release is not made yet.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHANGELOG = ROOT / "CHANGELOG.md"
# A source distribution holds the tests without the documentation.
if not (ROOT / "docs" / "upgrading.md").is_file() or not CHANGELOG.is_file():
    pytest.skip("not a checkout", allow_module_level=True)

FIRST = "0.6.0"
"""The first release whose step has a section."""
PAGES = {
    "upgrading.md": (r"From (\S+) to (\S+)", "{} is not released yet"),
    "upgrading.pt-BR.md": (r"Da (\S+) para a (\S+) \{ #(\S+) \}", "A {} ainda não foi lançada"),
}
"""The heading of a step in each language, and what the coming release says of itself."""


def _sections(text: str) -> list[tuple[str, str]]:
    """The sections of the second level: the heading and the text of each."""
    _, *parts = re.split(r"^## ", text, flags=re.MULTILINE)
    return [(part.partition("\n")[0], part.partition("\n")[2]) for part in parts]


def _steps(page: str) -> dict[tuple[str, str], str]:
    """The steps of the page in their order, from one release to the next, with their texts."""
    heading, _ = PAGES[page]
    found = {}
    for title, text in _sections((ROOT / "docs" / page).read_text(encoding="utf-8"))[1:]:
        match = re.fullmatch(heading, title)
        assert match, f"{title!r} is no step"
        found[match[1], match[2]] = text
    return found


def _released() -> list[tuple[str, str]]:
    """The steps that the changelog has: every release from ``FIRST`` on, the newest first."""
    titles = [title for title, _ in _sections(CHANGELOG.read_text(encoding="utf-8"))]
    versions = [match[1] for t in titles if (match := re.match(r"\[(\d\S*)\] - ", t))]
    last = versions.index(FIRST)
    return list(zip(versions[1 : last + 2], versions[: last + 1], strict=True))


@pytest.mark.parametrize("page", PAGES)
def test_every_release_has_its_step_and_the_newest_is_first(page: str) -> None:
    steps, released = list(_steps(page)), _released()
    coming = steps[: len(steps) - len(released)]
    assert steps[len(coming) :] == released
    assert [before for before, _ in coming] in ([], [released[0][1]])


@pytest.mark.parametrize("page", PAGES)
def test_only_the_step_to_the_coming_release_says_that_it_is_not_made(page: str) -> None:
    _, sentence = PAGES[page]
    released = _released()
    for step, text in _steps(page).items():
        assert (sentence.format(step[1]) in text) == (step not in released), step


def test_the_translation_has_the_steps_and_the_anchors_of_the_page() -> None:
    """A link of the changelog leads to the same step in the two languages."""
    page = (ROOT / "docs" / "upgrading.pt-BR.md").read_text(encoding="utf-8")
    assert list(_steps("upgrading.pt-BR.md")) == list(_steps("upgrading.md"))
    steps = re.findall(r"^## Da (\S+) para a (\S+) \{ #(\S+) \}$", page, re.MULTILINE)
    for before, after, anchor in steps:
        assert anchor == _anchor(before, after)


def _anchor(before: str, after: str) -> str:
    """The anchor that the site and GitHub give to the heading of a step."""
    return f"from-{before}-to-{after}".replace(".", "")


def test_the_changelog_links_to_the_step_of_each_release() -> None:
    """And it has no text of its own on the upgrade, which would have to be kept twice."""
    steps = {after: before for before, after in _steps("upgrading.md")}
    coming = [after for _, after in _steps("upgrading.md") if (_, after) not in _released()]
    for title, text in _sections(CHANGELOG.read_text(encoding="utf-8")):
        name = title.partition("]")[0].strip("[")
        after = coming[0] if name == "Unreleased" and coming else name
        found = re.findall(r"^\*\*Upgrading from.*?(?=\n\n)", text, re.MULTILINE | re.DOTALL)
        if after not in steps:
            assert found == [], title
            continue
        before = steps[after]
        link = f"[From {before} to {after}](docs/upgrading.md#{_anchor(before, after)})"
        assert [" ".join(line.split()) for line in found] == [
            f"**Upgrading from {before}:** see {link} on the page *Upgrading*."
        ], title
