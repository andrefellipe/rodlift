"""The site as it is published: its addresses, and what a search engine or a link shows.

``mike`` builds each version of the documentation with the version in the address of the
site, and a build without one does not show what is wrong with those addresses (#561). Here
a small site is built with the configuration of the whole one and a version, and every
address of its sitemap is followed to a file. Then ``.github/pages/canonical.py`` runs over a
branch with several versions, as the workflow ``docs.yml`` runs it before the push.
"""

from __future__ import annotations

import html
import importlib.util
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGES = ROOT / ".github" / "pages"
# A source distribution holds the tests without the documentation and its workflow.
if not (ROOT / "mkdocs_hooks.py").is_file() or not PAGES.is_dir():
    pytest.skip("not a checkout", allow_module_level=True)

SITE = "https://docs.example"


def _load(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HOOKS = _load(ROOT / "mkdocs_hooks.py")
CANONICAL = _load(PAGES / "canonical.py")


# --------------------------------------------------------------------------- #
# A version of the site
# --------------------------------------------------------------------------- #
# With the home page, five pages. The last three have no Portuguese version: the site in that
# language shows the English page. The last one is a file at the root of the repository.
GUIDES = {
    "units.md": '# Units\n\n<p>A page that gives its own HTML, with R&amp;D & a "quotation".</p>\n'
    "\n## The foot\n\nIt has 12 in.\n",
    "units.pt-BR.md": "---\ndescription: Uma descrição no arquivo.\n---\n\n# Unidades\n\nTexto.\n\n"
    "## O pé { #the-foot }\n\nTem 12 in.\n",
    "theory/rod-pump.md": "# Rod string\n\nThe first sentence of the page. The second one.\n",
    "verification.md": "# Verification\n\nWhat each method is checked against.\n",
    "changelog.md": '--8<-- "CHANGELOG.md"\n',
}
CHANGELOG = "# Changelog\n\nWhat changed: see [the foot](docs/units.md#the-foot) in *Units*.\n"


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A site of a few pages, built as the version ``dev`` in a process of its own."""
    for module in ("mkdocs", "mkdocs_static_i18n", "mkdocstrings", "material", "mike"):
        pytest.importorskip(module)
    folder = tmp_path_factory.mktemp("project")
    for name in ("mkdocs_hooks.py", "mkdocs_figures.py", "mkdocs_commands.py", "mkdocs_tools.py"):
        shutil.copy(ROOT / name, folder)
    shutil.copy(ROOT / "mkdocs_citations.py", folder)
    shutil.copytree(ROOT / "overrides", folder / "overrides")
    shutil.copytree(ROOT / "src", folder / "src")
    docs = folder / "docs"
    (docs / "theory").mkdir(parents=True)
    for page in ("index.md", "index.pt-BR.md"):  # with the figure that a link shows
        shutil.copy(ROOT / "docs" / page, docs)
    for page, text in GUIDES.items():
        (docs / page).write_text(text, encoding="utf-8")
    (folder / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")
    configuration = (ROOT / "mkdocs.yml").read_text(encoding="utf-8").partition("\nnav:\n")[0]
    configuration = configuration.replace("https://rodlift.andrefellipelabs.com/", f"{SITE}/")
    (folder / "mkdocs.yml").write_text(configuration + "\n", encoding="utf-8")
    built = folder / "site"
    ended = subprocess.run(
        [sys.executable, "-m", "mkdocs", "build", "--quiet", "--site-dir", str(built)],
        cwd=folder,
        env={**os.environ, "MIKE_DOCS_VERSION": "dev", "PYTHONPATH": str(folder / "src")},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert ended.returncode == 0, ended.stderr[-2000:]
    assert ended.stdout == ""  # what the example of the home page prints is on the page
    return built


def _pages(folder: Path) -> dict[str, str]:
    """The pages of a built site, by their path."""
    return {
        path.parent.relative_to(folder).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(folder.rglob("index.html"))
    }


def _tags(page: str) -> dict[str, str]:
    """The tags ``meta`` of a page that have a name or a property."""
    found = re.findall(r'<meta (?:name|property)="([^"]+)" content="([^"]*)">', page)
    return {name: html.unescape(content) for name, content in found}


def test_the_addresses_of_the_sitemap_lead_to_pages_of_the_version(site: Path) -> None:
    text = (site / "sitemap.xml").read_text(encoding="utf-8")
    addresses = re.findall(r'(?:<loc>|href=")([^<"]+)', text)
    assert len(addresses) == 10 * 3  # five pages in two languages: each names the two
    assert f"{SITE}/dev/pt-BR/theory/rod-pump/" in addresses
    for address in addresses:
        assert address.startswith(f"{SITE}/dev/"), address
        assert (site / address.removeprefix(f"{SITE}/dev/") / "index.html").is_file(), address


def test_the_other_language_of_a_page_is_in_the_same_version(site: Path) -> None:
    """In the selector of the language, and in the head, where the theme had none in 9.5.0."""
    for path, page in _pages(site).items():
        found = re.findall(r'<(a|link) [^>]*href="([^"]+)" hreflang="[^"]+"', page)
        assert [tag for tag, _ in found].count("a") == 2, path
        for _, link in found:
            leads_to = site / link.removeprefix("/dev/") if link[0] == "/" else site / path / link
            assert (leads_to / "index.html").is_file(), (path, link)
            assert link.startswith(("/dev/", ".")), (path, link)


def test_the_changelog_leads_to_a_heading_in_the_language_of_the_site(site: Path) -> None:
    """Its link is written from the root of the repository, as GitHub follows it."""
    for language in (".", "pt-BR"):
        folder = site / language / "changelog"
        page = (folder / "index.html").read_text(encoding="utf-8")
        (link,) = re.findall(r'<a href="([^"]+)">the foot</a>', page)
        path, _, heading = link.partition("#")
        leads_to = (folder / path / "index.html").resolve()
        assert leads_to == (site / language / "units" / "index.html").resolve()
        assert f'<h2 id="{heading}">' in leads_to.read_text(encoding="utf-8")


def test_a_page_has_the_description_and_the_card_of_a_link(site: Path) -> None:
    pages = _pages(site)
    assert len(pages) == 10
    for path, page in pages.items():
        tags = _tags(page)
        assert tags["og:description"] == tags["description"] != "", path
        assert tags["og:url"] == f"{SITE}/dev/{'' if path == '.' else path + '/'}"
        assert tags["og:image"].startswith(f"{SITE}/dev/figures/preview-")
        picture = (site / tags["og:image"].removeprefix(f"{SITE}/dev/")).read_bytes()
        assert picture.startswith(b"\x89PNG\r\n")
        size = [int.from_bytes(picture[at : at + 4], "big") for at in (16, 20)]
        assert size == [int(tags["og:image:width"]), int(tags["og:image:height"])] == [1200, 630]
        assert tags["twitter:card"] == "summary_large_image"
    assert _tags(pages["."])["og:title"] == _tags(pages["pt-BR"])["og:title"] == "rodlift"
    units, unidades = _tags(pages["units"]), _tags(pages["pt-BR/units"])
    assert units["og:title"] == "Units"
    assert units["description"] == 'A page that gives its own HTML, with R&D & a "quotation".'
    assert unidades["description"] == "Uma descrição no arquivo."
    assert unidades["og:image"].endswith("preview-pt.png")
    assert unidades["og:image:alt"].startswith("Cartas dinamométricas")
    english = _tags(pages["pt-BR/verification"])  # the English page, where there is no other
    assert english["og:image"].endswith("preview-en.png")
    assert "og:title" not in _tags((site / "404.html").read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("text", "description"),
    [
        ("<h1>T</h1><p>One. Two.</p><p>Three.</p>", "One. Two."),
        ("<p>" + "A" * 99 + ". " + "B" * 99 + ".</p>", "A" * 99 + "."),
        ("<p>" + "A" * 400 + ".</p>", "A" * 400 + "."),
        ("<p>Eaton <em>et\nal.</em> (1967), Eq. 4, e.g. here. " + "B" * 150 + "</p>",
         "Eaton et al. (1967), Eq. 4, e.g. here."),
        ("<p>Aziz &amp; Govier</p>", "Aziz & Govier"),
        ("<h1>No paragraph</h1>", ""),
    ],
)  # fmt: skip
def test_the_first_sentences_of_a_page(text: str, description: str) -> None:
    assert HOOKS.first_sentences(text) == description


# --------------------------------------------------------------------------- #
# The branch with every version
# --------------------------------------------------------------------------- #
PAGE = (
    '<link rel="canonical" href="{address}">\n'
    '<link rel="alternate" href="{address}" hreflang="en">\n'
    '<meta property="og:url" content="{address}">\n<p>{address}</p>\n'
)


@pytest.fixture
def branch(tmp_path: Path) -> Path:
    """Three versions: 1.0 has a page that 1.1 dropped, and ``dev`` one that is new."""
    (tmp_path / "CNAME").write_text("docs.example\n", encoding="utf-8")
    pages = {"1.0": ["", "units", "old"], "1.1": ["", "units", "pt-BR/units"], "dev": ["", "new"]}
    for version, paths in pages.items():
        for path in paths:
            page = tmp_path / version / path / "index.html"
            page.parent.mkdir(parents=True, exist_ok=True)
            address = "/".join([SITE, version, *filter(None, [path]), ""])
            page.write_text(PAGE.format(address=address), encoding="utf-8")
    sitemap = (  # without the slash after the version, as that of 1.1 is
        f'<loc>{SITE}/1.1/units/</loc><xhtml:link hreflang="en" href="{SITE}/1.1/units/"/>'
        f'<xhtml:link hreflang="pt-BR" href="{SITE}/1.1pt-BR/units/"/>'
    )
    (tmp_path / "1.1" / "sitemap.xml").write_text(sitemap, encoding="utf-8")
    try:
        (tmp_path / "latest").symlink_to("1.1", target_is_directory=True)
    except OSError:
        pytest.skip("this system makes no symbolic link here")
    return tmp_path


def test_a_page_names_the_one_of_the_newest_release(
    branch: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    CANONICAL.main(branch)
    assert capsys.readouterr().out == "6 pages have a new canonical address\n"
    expected = {
        "1.0": f"{SITE}/latest/",
        "1.0/units": f"{SITE}/latest/units/",
        "1.0/old": f"{SITE}/1.0/old/",  # dropped since: it names itself
        "1.1": f"{SITE}/latest/",
        "1.1/units": f"{SITE}/latest/units/",
        "1.1/pt-BR/units": f"{SITE}/latest/pt-BR/units/",
        "dev": f"{SITE}/latest/",
        "dev/new": f"{SITE}/dev/new/",  # not released yet
    }
    for path, address in expected.items():
        canonical, alternate, card, text = (
            (branch / path / "index.html").read_text(encoding="utf-8").splitlines()
        )
        own = f"{SITE}/{path}/"
        assert canonical == f'<link rel="canonical" href="{address}">'
        assert card == f'<meta property="og:url" content="{address}">'
        assert alternate == f'<link rel="alternate" href="{own}" hreflang="en">'
        assert text == f"<p>{own}</p>"
    assert (branch / "sitemap.xml").read_text(encoding="utf-8") == (
        f'<loc>{SITE}/latest/units/</loc><xhtml:link hreflang="en" href="{SITE}/latest/units/"/>'
        f'<xhtml:link hreflang="pt-BR" href="{SITE}/latest/pt-BR/units/"/>'
    )
    CANONICAL.main(branch)
    assert capsys.readouterr().out == "0 pages have a new canonical address\n"


def test_a_sitemap_with_an_address_that_leads_nowhere_is_not_published(branch: Path) -> None:
    sitemap = branch / "1.1" / "sitemap.xml"
    sitemap.write_text(f"<loc>{SITE}/1.1/gone/</loc>", encoding="utf-8")
    with pytest.raises(SystemExit, match="1 addresses of the sitemap lead to no page"):
        CANONICAL.main(branch)
    assert not (branch / "sitemap.xml").exists()


def test_the_pages_name_themselves_before_the_first_release(branch: Path) -> None:
    (branch / "latest").unlink()
    CANONICAL.main(branch)
    assert f'href="{SITE}/dev/new/"' in (branch / "dev/new/index.html").read_text(encoding="utf-8")
    assert not (branch / "sitemap.xml").exists()


def test_the_workflow_puts_the_files_of_the_root_in_place() -> None:
    workflow = (ROOT / ".github" / "workflows" / "docs.yml").read_text(encoding="utf-8")
    for path in PAGES.iterdir():
        if path.is_file():
            assert f".github/pages/{path.name} " in workflow, path.name
    site = f"https://{(PAGES / 'CNAME').read_text(encoding='utf-8').strip()}"
    robots = (PAGES / "robots.txt").read_text(encoding="utf-8").splitlines()
    assert f"Sitemap: {site}/sitemap.xml" in robots
    assert f"site_url: {site}/\n" in (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
