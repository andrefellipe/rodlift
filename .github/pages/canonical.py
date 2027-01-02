"""Name the canonical address of every page of the published documentation.

    python .github/pages/canonical.py FOLDER

``FOLDER`` is a checkout of the branch ``gh-pages``: a folder for each version (``1.1``,
``dev``) and the link ``latest`` to that of the newest release. The workflow ``docs.yml`` runs
this program after ``mike`` has built a version, and before the branch is pushed.

Each version is built with its own addresses, and a search engine that reads them all may
then show a page of an old release, or of the version that is not released. Here every page
names the page of the same path under ``latest`` as its canonical address, and itself where
``latest`` has no such page: one that is new in ``dev``, or one that a later release dropped.
The sitemap of ``latest`` is written at the root of the site with the same addresses.

``mike`` has an option for the first part, ``canonical_version``. It is not used: it changes
the address of the whole build, so the choice of the language on the home page of a version
leads to ``latest``, and it does not know which pages ``latest`` has.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

LATEST = "latest"
# The two places in which a page has its address: the link for a search engine, and the tag
# for the preview of a link.
_ADDRESS = re.compile(
    r'(?P<tag><link rel="canonical" href="|<meta property="og:url" content=")[^"]*'
)
_IN_SITEMAP = re.compile(r'(?:<loc>|href=")(?P<address>[^<"]+)')


def canonical(folder: Path, page: Path, site: str) -> str:
    """The canonical address of a page (the path of its ``index.html``)."""
    version, *path = page.parent.relative_to(folder).parts
    shown = LATEST if folder.joinpath(LATEST, *path, page.name).is_file() else version
    return "/".join([site, shown, *path, ""])


def name_addresses(folder: Path, site: str) -> int:
    """Write the canonical address into every page that has another one; return their number."""
    changed = 0
    for version in sorted(folder.iterdir()):
        if version.is_symlink() or not version.is_dir():
            continue  # ``latest`` is one of the other folders
        for page in sorted(version.rglob("index.html")):
            before = page.read_bytes()
            address = canonical(folder, page, site)
            after = _ADDRESS.sub(lambda m, to=address: m["tag"] + to, before.decode("utf-8"))
            if after.encode("utf-8") != before:
                page.write_bytes(after.encode("utf-8"))
                changed += 1
    return changed


def sitemap(folder: Path, site: str) -> str:
    """The sitemap of ``latest`` with the addresses under ``latest``.

    Up to 1.1 a sitemap has no slash between the version and the page of another language.
    """
    version = (folder / LATEST).resolve().name
    text = (folder / LATEST / "sitemap.xml").read_text(encoding="utf-8")
    return re.sub(rf"{re.escape(site)}/{re.escape(version)}/?", f"{site}/{LATEST}/", text)


def without_page(text: str, folder: Path, site: str) -> list[str]:
    """The addresses of a sitemap that lead to no page of the site."""
    addresses = [found["address"] for found in _IN_SITEMAP.finditer(text)]
    return [
        address
        for address in addresses
        if not address.startswith(f"{site}/")
        or not (folder / address.removeprefix(f"{site}/") / "index.html").is_file()
    ]


def main(folder: Path) -> None:
    """Write the addresses of every page, and the sitemap at the root."""
    site = f"https://{(folder / 'CNAME').read_text(encoding='utf-8').strip()}"
    print(f"{name_addresses(folder, site)} pages have a new canonical address")
    if not (folder / LATEST).exists():
        return  # before the first release
    text = sitemap(folder, site)
    if missing := without_page(text, folder, site):
        sys.exit(f"{len(missing)} addresses of the sitemap lead to no page: {missing[:3]}")
    (folder / "sitemap.xml").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
