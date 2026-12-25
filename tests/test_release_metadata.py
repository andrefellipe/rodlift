"""The files that carry the version say the same thing.

The version is defined in ``pyproject.toml``. A release pull request also changes
``CITATION.cff``, ``uv.lock`` (checked by every ``--locked`` job of CI) and
``CHANGELOG.md``; the release workflow refuses a tag that does not match them. The guides
of the command-line program and of the server for AI assistants show the JSON of an
answer, which begins with the version. These tests catch a file left behind when the pull
request is opened, not when the release is published.

They also hold what is released beside the library: the distribution ``rodlift-mcp``
(``packages/rodlift-mcp``), which the extra ``mcp`` requires and which has the command
of the server and the SDK of the Model Context Protocol, and the bundle for desktop
assistants (``bundle/``). Each names the version of rodlift.
"""

from __future__ import annotations

import importlib.util
import json
import re
import tomllib
from pathlib import Path
from typing import Any

import pytest

from rodlift import mcp
from rodlift._tools import TOOLS

ROOT = Path(__file__).resolve().parent.parent
CITATION = ROOT / "CITATION.cff"
CHANGELOG = ROOT / "CHANGELOG.md"
GUIDES = [ROOT / "docs" / name for name in ("cli.md", "cli.pt-BR.md", "mcp.md", "mcp.pt-BR.md")]
SERVER = ROOT / "packages" / "rodlift-mcp"
"""The folder of the distribution of the server."""
BUNDLE = ROOT / "bundle"
"""The folder of the bundle for desktop assistants, which the build packs."""
REGISTRY_NAME = "io.github.andrefellipe/rodlift"
"""The name of the server in the official MCP registry (#187)."""
# A source distribution holds the tests without these files.
pytestmark = pytest.mark.skipif(
    not (CITATION.exists() and (ROOT / "uv.lock").exists()), reason="not a checkout"
)


def _toml(path: Path) -> dict[str, Any]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _pyproject() -> dict[str, Any]:
    return _toml(ROOT / "pyproject.toml")


def _manifest() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads((BUNDLE / "manifest.json").read_text(encoding="utf-8"))
    return loaded


def _version() -> str:
    return str(_pyproject()["project"]["version"])


def test_citation_file_has_the_package_version() -> None:
    text = CITATION.read_text(encoding="utf-8")
    assert re.findall(r"^version: (.+)$", text, re.MULTILINE) == [_version()]
    assert re.search(r'^date-released: "\d{4}-\d{2}-\d{2}"$', text, re.MULTILINE)


@pytest.mark.parametrize("name", ["rodlift", "rodlift-mcp"])
def test_lock_file_has_the_package_version(name: str) -> None:
    lock = _toml(ROOT / "uv.lock")
    (package,) = [p for p in lock["package"] if p["name"] == name]
    assert package["version"] == _version()


def test_changelog_has_a_dated_section_and_a_link_for_the_version() -> None:
    """The released version is in the changelog, below the section of unreleased changes."""
    text = CHANGELOG.read_text(encoding="utf-8")
    version = re.escape(_version())
    headings = re.findall(r"^## \[([^\]]+)\]", text, re.MULTILINE)
    assert headings[0] == "Unreleased" or headings[0] == _version()
    assert re.search(rf"^## \[{version}\] - \d{{4}}-\d{{2}}-\d{{2}}$", text, re.MULTILINE)
    assert re.search(rf"^\[{version}\]: https://", text, re.MULTILINE)
    assert re.search(r"^\[Unreleased\]: https://.+\.\.\.HEAD$", text, re.MULTILINE)


@pytest.mark.parametrize("guide", GUIDES, ids=lambda path: path.name)
def test_a_guide_that_shows_the_json_of_an_answer_shows_the_package_version(guide: Path) -> None:
    """The JSON that the guide shows is what this version writes: ``"rodlift": "X.Y.Z"``."""
    shown = re.findall(r'^\s*"rodlift": "([^"]+)",$', guide.read_text(encoding="utf-8"), re.M)
    assert shown, f"{guide.name} shows no JSON of an answer"
    assert set(shown) == {_version()}, f"set the version in the JSON that {guide.name} shows"


def test_the_package_and_the_distribution_of_the_server_install_a_command_each() -> None:
    assert _pyproject()["project"]["scripts"] == {"rodlift": "rodlift._cli:main"}
    server = _toml(SERVER / "pyproject.toml")["project"]
    assert server["scripts"] == {"rodlift-mcp": "rodlift.mcp:main"}


def test_the_extra_of_the_server_is_its_distribution_which_is_rodlift_and_the_sdk() -> None:
    """``pip install "rodlift[mcp]"`` and ``pip install rodlift-mcp`` install the same.

    The extra requires the distribution of the server of its own version, which requires
    rodlift of the same version and the SDK, and has no code of its own: a wheel of
    metadata alone. In the repository the two are one workspace of uv. The tests name the
    distribution, which brings the SDK in the words of its own requirement: every job of
    CI that runs the tests runs those of the server, and the job with the lowest versions
    runs them with the oldest SDK that it allows.
    """
    project, server, version = _pyproject(), _toml(SERVER / "pyproject.toml"), _version()
    assert server["project"]["name"] == "rodlift-mcp"
    assert server["project"]["version"] == version
    assert project["project"]["optional-dependencies"]["mcp"] == [f"rodlift-mcp=={version}"]
    rodlift_itself, sdk = server["project"]["dependencies"]
    assert rodlift_itself == f"rodlift=={version}"
    assert re.fullmatch(r"mcp>=2\.\d+,<3", sdk)
    assert server["tool"]["hatch"]["build"]["targets"]["wheel"] == {"bypass-selection": True}
    assert "rodlift-mcp" in project["dependency-groups"]["test"]
    assert not [each for each in project["dependency-groups"]["test"] if each.startswith("mcp")]
    (needed,) = project["project"]["dependencies"]  # the library alone needs NumPy
    assert needed.startswith("numpy>=")
    workspace = project["tool"]["uv"]["workspace"]
    assert workspace == {"members": ["packages/rodlift-mcp"], "exclude": ["bundle"]}
    assert project["tool"]["uv"]["sources"] == {"rodlift-mcp": {"workspace": True}}
    assert server["tool"]["uv"]["sources"] == {"rodlift": {"workspace": True}}


def test_the_extra_of_the_plots_is_matplotlib_as_the_tests_and_the_documentation_name_it() -> None:
    """``pip install "rodlift[plot]"`` adds Matplotlib, which nothing else of rodlift needs.

    ``rodlift.plot`` is the one module that imports Matplotlib. The group of the tests
    names it in the words of the extra: every job of CI that runs the tests runs those of
    the plots, and the job with the lowest versions runs them with the oldest Matplotlib
    that the extra allows. The group of the documentation, whose figures the plots draw,
    names the same, and the module says the same to a reader.
    """
    project = _pyproject()
    assert sorted(project["project"]["optional-dependencies"]) == ["mcp", "plot"]
    (plots,) = project["project"]["optional-dependencies"]["plot"]
    oldest = re.fullmatch(r"matplotlib>=(3\.\d+)", plots)
    assert oldest is not None
    assert plots in project["dependency-groups"]["test"]
    assert plots in project["dependency-groups"]["docs"]
    module = importlib.util.find_spec("rodlift.plot")  # found, and not imported
    assert module is not None
    assert module.origin is not None
    said = " ".join(Path(module.origin).read_text(encoding="utf-8").split())
    assert f"installs Matplotlib, {oldest[1]} or later" in said


def test_the_distribution_of_the_server_is_described_as_rodlift_is() -> None:
    """Its license files are those of rodlift, which a test holds to the letter: a file of
    a distribution comes from its own folder. So are its Python and its classifiers, but
    for the types that a distribution without code does not have."""
    project, server = _pyproject()["project"], _toml(SERVER / "pyproject.toml")["project"]
    for name in ("LICENSE", "NOTICE"):
        assert (SERVER / name).read_bytes() == (ROOT / name).read_bytes(), name
    for key in ("license", "license-files", "authors", "requires-python"):
        assert server[key] == project[key], key
    assert server["classifiers"] == [c for c in project["classifiers"] if c != "Typing :: Typed"]
    assert server["urls"] == {
        **project["urls"],
        "Documentation": f"{project['urls']['Documentation']}/latest/mcp/",
    }


def test_the_page_of_the_server_on_pypi_has_the_name_that_the_registry_checks() -> None:
    """The official MCP registry takes a package of PyPI as a server's where the description
    of the package has ``mcp-name:`` and the name of the server: this README (#187)."""
    text = (SERVER / "README.md").read_text(encoding="utf-8")
    assert _toml(SERVER / "pyproject.toml")["project"]["readme"] == "README.md"
    assert re.findall(r"mcp-name:\s*(\S+)", text) == [REGISTRY_NAME]
    assert text.endswith(f"\n<!-- mcp-name: {REGISTRY_NAME} -->\n")


def test_the_entry_of_the_registry_is_the_server_of_its_version() -> None:
    """``server.json``, which a release publishes with its bundle (release.yml). The registry
    refuses a longer description, and never takes a version twice."""
    entry = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    server = _toml(SERVER / "pyproject.toml")["project"]
    version = _version()
    assert (entry["name"], entry["title"], entry["version"]) == (REGISTRY_NAME, "rodlift", version)
    assert 1 <= len(entry["description"]) <= 100
    assert entry["websiteUrl"] == server["urls"]["Documentation"]
    assert entry["repository"] == {"url": server["urls"]["Repository"], "source": "github"}
    assert entry["packages"] == [
        {
            "registryType": "pypi",
            "registryBaseUrl": "https://pypi.org",
            "identifier": server["name"],
            "version": version,
            "runtimeHint": "uvx",
            "transport": {"type": "stdio"},
        }
    ]


def test_the_skill_says_the_version_that_it_describes() -> None:
    """An agent compares it with the installed one (``skills/rodlift/SKILL.md``)."""
    skill = (ROOT / "skills" / "rodlift" / "SKILL.md").read_text(encoding="utf-8")
    assert re.findall(r'^  rodlift: "(.+)"$', skill, re.MULTILINE) == [_version()]


def test_the_bundle_installs_the_server_of_its_version() -> None:
    """A host installs what ``pyproject.toml`` of the bundle asks for: the server of the
    version that the manifest has, which is that of rodlift, under the same Python."""
    manifest, bundled, project = _manifest(), _toml(BUNDLE / "pyproject.toml"), _pyproject()
    version = _version()
    assert manifest["version"] == bundled["project"]["version"] == version
    assert bundled["project"]["dependencies"] == [f"rodlift-mcp=={version}"]
    python = project["project"]["requires-python"]
    assert bundled["project"]["requires-python"] == python
    assert manifest["compatibility"] == {
        "platforms": ["darwin", "win32", "linux"],
        "runtimes": {"python": python},
    }


def test_the_bundle_starts_the_server_with_uv_and_lists_its_tools() -> None:
    """The manifest of a bundle of the server type ``uv`` (version 0.4 of the format), as the
    example of the format starts one; its tools and its description are the server's."""
    manifest = _manifest()
    started = manifest["server"]
    assert (manifest["manifest_version"], manifest["name"], started["type"]) == (
        "0.4",
        "rodlift",
        "uv",
    )
    assert started["mcp_config"] == {
        "command": "uv",
        "args": ["run", "--directory", "${__dirname}", started["entry_point"]],
    }
    entry = (BUNDLE / started["entry_point"]).read_text(encoding="utf-8")
    assert "\nfrom rodlift.mcp import main\n" in entry
    assert entry.endswith('\nif __name__ == "__main__":\n    sys.exit(main())\n')
    assert manifest["description"] == mcp._DESCRIPTION
    assert manifest["tools"] == [
        {"name": tool.name, "description": tool.title} for tool in TOOLS.values()
    ]
    assert (BUNDLE / ".mcpbignore").read_text(encoding="utf-8").splitlines()[1:] == [
        ".venv/",
        "__pycache__/",
        "uv.lock",
    ]
