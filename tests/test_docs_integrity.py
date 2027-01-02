"""The files that the documentation takes from another site are the published ones.

Every page of the site loads the style sheet and the two scripts of KaTeX from another
site. ``mkdocs_hooks.py`` writes the integrity hash of each on the tag that loads it, and
a browser then refuses a file that is not the published one. These tests check that
every such file of ``mkdocs.yml`` has its hash, and what the hooks do with a page.
"""

from __future__ import annotations

import importlib.util
import logging
import re
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
HOOKS = ROOT / "mkdocs_hooks.py"
# A source distribution holds the tests without the documentation and its tools.
pytestmark = pytest.mark.skipif(not HOOKS.is_file(), reason="no documentation hooks")

SHEET = "https://files.example/katex.min.css"
SCRIPT = "https://files.example/katex.min.js"
HASHES = {SHEET: "sha384-of-the-sheet", SCRIPT: "sha384-of-the-script"}
PAGE = (
    f'<link rel="stylesheet" href="{SHEET}">'
    '<link rel="stylesheet" href="https://fonts.example/css?family=Roboto">'
    '<link rel="stylesheet" href="assets/main.css">'
    f'<p><a href="{SCRIPT}">the script</a>, at {SCRIPT}</p>'
    f'<script src="{SCRIPT}"></script>'
)


def _hooks() -> ModuleType:
    spec = importlib.util.spec_from_file_location("mkdocs_hooks", HOOKS)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _config(*, sheets: list[str], scripts: list[str]) -> SimpleNamespace:
    site = "https://docs.example/1.1"
    return SimpleNamespace(extra_css=sheets, extra_javascript=scripts, site_url=site)


def test_every_file_from_another_site_has_its_hash() -> None:
    """The table of the hooks has the files of ``mkdocs.yml``, and no other."""
    configuration = (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    listed = re.findall(r"^ +- (https?://\S+)$", configuration, re.MULTILINE)
    hashes = _hooks().INTEGRITY
    assert len(listed) == 3
    assert set(hashes) == set(listed)
    for digest in hashes.values():
        assert re.fullmatch(r"sha384-[A-Za-z0-9+/]{64}", digest), digest


def test_files_from_another_site_are_told_from_those_of_the_site() -> None:
    config = _config(sheets=["stylesheets/extra.css", SHEET], scripts=[SCRIPT, "js/own.js"])
    assert _hooks().external_files(config) == [SHEET, SCRIPT]


def test_a_tag_that_loads_a_file_gets_its_hash() -> None:
    hooks = _hooks()
    page = hooks.with_integrity(PAGE, HASHES)
    assert f'<link rel="stylesheet" href="{SHEET}" integrity="sha384-of-the-sheet"' in page
    assert f'<script src="{SCRIPT}" integrity="sha384-of-the-script" crossorigin=' in page
    assert page.count(' crossorigin="anonymous"') == 2
    # A link to the file and its address in the text are not tags that load it.
    assert f'<a href="{SCRIPT}">the script</a>, at {SCRIPT}</p>' in page
    # Files without a hash in the table, and those of the site itself, stay as they are.
    assert '<link rel="stylesheet" href="https://fonts.example/css?family=Roboto">' in page
    assert '<link rel="stylesheet" href="assets/main.css">' in page
    assert hooks.with_integrity(page, HASHES) == page
    assert hooks.with_integrity(PAGE, {}) == PAGE


def test_a_file_that_a_page_does_not_load_with_its_hash_is_found() -> None:
    hooks = _hooks()
    assert hooks.loaded_without_integrity(PAGE, HASHES) == [SHEET, SCRIPT]
    assert hooks.loaded_without_integrity(hooks.with_integrity(PAGE, HASHES), HASHES) == []
    # In single quotes, the tag is not one that the hooks know: the file has no hash.
    other_form = f"<script src='{SCRIPT}'></script>"
    assert hooks.with_integrity(other_form, HASHES) == other_form
    assert hooks.loaded_without_integrity(other_form, [SCRIPT]) == [SCRIPT]


def test_the_build_warns_of_a_file_without_a_hash(caplog: pytest.LogCaptureFixture) -> None:
    hooks = _hooks()
    known = next(iter(hooks.INTEGRITY))
    with caplog.at_level(logging.WARNING, logger="mkdocs"):
        config = _config(sheets=[known, "extra.css"], scripts=[])
        assert hooks.on_config(config) is config
        assert caplog.messages == []
        hooks.on_config(_config(sheets=[known], scripts=[SCRIPT]))
    (message,) = caplog.messages
    assert message.startswith(f"{SCRIPT} is loaded from another site without an integrity hash")


def test_the_build_gives_the_hashes_and_warns_where_a_tag_is_not_found(
    caplog: pytest.LogCaptureFixture,
) -> None:
    hooks = _hooks()
    sheet, script, _ = hooks.INTEGRITY
    config = _config(sheets=[sheet], scripts=[script, SCRIPT])
    # A guide page: it has none of the citations that the same hook links on an API page.
    source = SimpleNamespace(file=SimpleNamespace(src_uri="units.md"), markdown="# Units\n")
    whole = f'<link rel="stylesheet" href="{sheet}"><script src="{script}"></script>'
    with caplog.at_level(logging.WARNING, logger="mkdocs"):
        page = hooks.on_post_page(whole, page=source, config=config)
        assert page.count(' integrity="sha384-') == 2
        assert hooks.on_post_template(whole, template_name="404.html", config=config) == page
        # A template that is not a page of HTML is left as it is.
        sitemap = "<urlset></urlset>"
        assert hooks.on_post_template(sitemap, template_name="sitemap.xml", config=config) == (
            sitemap
        )
        assert caplog.messages == []
        without_the_script = f'<link rel="stylesheet" href="{sheet}">'
        hooks.on_post_page(without_the_script, page=source, config=config)
    assert caplog.messages == [
        f"units.md: no <link> or <script> loads {script} with its integrity hash."
    ]
