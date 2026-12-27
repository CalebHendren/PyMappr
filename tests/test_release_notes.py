"""The text of a GitHub release, written by scripts/release_notes.py."""

import importlib.util
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
FILES = [
    "PyMappr-Setup-1.36.0.exe", "PyMappr-1.36.0-macOS.dmg",
    "pymappr_1.36.0_amd64.deb", "pymappr-1.36.0-1.fc45.x86_64.rpm",
    "pymappr-1.36.0-1-x86_64.pkg.tar.zst",
    "PyMappr-1.36.0-linux-ubuntu-x86_64.tar.gz",
    "PyMappr-1.36.0-linux-fedora-x86_64.tar.gz",
    "PyMappr-1.36.0-linux-arch-x86_64.tar.gz",
    "PyMappr-1.36.0-source.zip", "PyMappr-1.36.0-source.tar.gz",
    "SHA256SUMS", "PyMappr-1.36.0-signatures.zip",
]
CHANGES = """## What's Changed
* Add a command line by @someone in https://github.com/o/r/pull/101


**Full Changelog**: https://github.com/o/r/compare/v1...v2
"""


@pytest.fixture
def notes():
    spec = importlib.util.spec_from_file_location(
        "release_notes", REPO_ROOT / "scripts" / "release_notes.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.release_notes


@pytest.fixture
def assets(tmp_path):
    for name in FILES:
        (tmp_path / name).write_bytes(b"x" * 2048)
    return tmp_path


def test_every_file_is_linked_once(notes, assets):
    text = notes("v1.36.0", assets)
    for name in FILES:
        assert text.count(f"/releases/download/v1.36.0/{name})") == 1


def test_installers_come_before_the_signatures(notes, assets):
    text = notes("v1.36.0", assets)
    assert text.index(".exe") < text.index("<details>")
    assert text.index("<details>") < text.index("signatures.zip")


def test_changes_link_the_pull_request_without_the_author(notes, assets):
    text = notes("v1.36.0", assets, CHANGES)
    assert ("* Add a command line ([#101](https://github.com/o/r/pull/101))"
            in text)
    assert "@someone" not in text
    assert "## What's new" in text


def test_a_missing_file_stops_the_release(notes, assets):
    (assets / "PyMappr-Setup-1.36.0.exe").unlink()
    with pytest.raises(SystemExit, match="Setup"):
        notes("v1.36.0", assets)
