"""Write the text of a GitHub release: a download table, then what changed.

GitHub lists a release's files in one long run, so the text above it links
each system's download directly. Run by the release workflow:

    python scripts/release_notes.py v1.36.0 release-assets --changes changes.md
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

REPO_URL = "https://github.com/CalebHendren/PyMappr"

# System, the file for it, and what to do with it.
INSTALLERS = [
    ("Windows", "PyMappr-Setup-*.exe", "Run it"),
    ("macOS (Apple silicon)", "PyMappr-*-macOS.dmg",
     "Open it and drag PyMappr to Applications"),
    ("Ubuntu, Debian", "pymappr_*_amd64.deb", "`sudo apt install ./{name}`"),
    ("Fedora", "pymappr-*.x86_64.rpm", "`sudo dnf install ./{name}`"),
    ("Arch", "pymappr-*-x86_64.pkg.tar.zst", "`sudo pacman -U {name}`"),
]
OTHER_FILES = [
    ("Ubuntu archive", "PyMappr-*-linux-ubuntu-*.tar.gz"),
    ("Fedora archive", "PyMappr-*-linux-fedora-*.tar.gz"),
    ("Arch archive", "PyMappr-*-linux-arch-*.tar.gz"),
    ("Source code (zip)", "PyMappr-*-source.zip"),
    ("Source code (tar.gz)", "PyMappr-*-source.tar.gz"),
]
CHECKS = [
    ("Checksums of the downloads", "SHA256SUMS"),
    ("Sigstore signatures", "PyMappr-*-signatures.zip"),
]


# Time O(f log f), space O(f): f files in the folder.
def _find(folder: Path, pattern: str) -> Path:
    """The one file that fits: a link to a missing file, or to one of two,
    should stop the release."""
    found = sorted(folder.glob(pattern))
    if len(found) != 1:
        raise SystemExit(f"expected one {pattern} in {folder}, found "
                         f"{[path.name for path in found]}")
    return found[0]


def _size(path: Path) -> str:
    size = path.stat().st_size
    if size < 1024 * 1024:
        return f"{max(1, round(size / 1024))} KB"
    return f"{round(size / 1024 / 1024)} MB"


# Time and space O(s): s characters.
def _changes(generated: str) -> str:
    """GitHub's list of merged pull requests, without the author on each."""
    lines = [re.sub(r" by @\S+ in (\S+/pull/(\d+))$", r" ([#\2](\1))", line)
             for line in generated.strip().splitlines()]
    return "\n".join(line.replace("## What's Changed", "## What's new")
                     for line in lines)


# Time O(k f log f + s), space O(f + s): k links, f files in the folder, s
# characters in the changes.
def release_notes(tag: str, folder: Path, changes: str = "") -> str:
    def link(path: Path, text: str) -> str:
        return f"[{text}]({REPO_URL}/releases/download/{tag}/{path.name})"

    def section(title: str, files: list[tuple[str, str]],
                after: str = "") -> list[str]:
        rows = []
        for label, pattern in files:
            path = _find(folder, pattern)
            rows.append(f"- {link(path, label)} ({_size(path)})")
        return ["<details>", f"<summary>{title}</summary>", "", *rows,
                *(["", after] if after else []), "", "</details>", ""]

    lines = ["## Download", "",
             "| System | Download | Install |", "|---|---|---|"]
    for system, pattern, install in INSTALLERS:
        path = _find(folder, pattern)
        lines.append(f"| **{system}** | {link(path, path.name)} "
                     f"({_size(path)}) | {install.format(name=path.name)} |")
    lines.append("")
    lines += section("Linux archives and source code", OTHER_FILES,
                     "To use a Linux archive, extract it and run "
                     "`PyMappr/PyMappr`.")
    lines += section("Checksums and signatures", CHECKS,
                     f"[How to check a download]({REPO_URL}/blob/main/"
                     "README.md#checking-a-download)")
    if changes.strip():
        lines.append(_changes(changes))
    return "\n".join(lines).rstrip() + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("tag")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--changes", type=Path)
    args = parser.parse_args()
    changes = (args.changes.read_text(encoding="utf-8") if args.changes
               else "")
    print(release_notes(args.tag, args.folder, changes), end="")


if __name__ == "__main__":
    main()
