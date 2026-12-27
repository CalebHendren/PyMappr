from __future__ import annotations

import contextlib
import json
import os
import shutil
import uuid
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from pymappr import __version__
from pymappr.files.data_loader import PointDataset
from pymappr.styling.styles import PointStyle, row_key

__all__ = ["PROJECT_EXTENSION", "DatasetEntry", "config_dir",
           "load_settings", "save_settings", "projects_dir",
           "set_projects_dir", "kofi_dismissed", "set_kofi_dismissed",
           "session_path", "entry_to_dict",
           "entry_from_dict", "save_project", "load_project",
           "list_projects", "delete_project", "rename_project",
           "safe_filename", "write_whole", "RESERVED_FILENAMES"]

PROJECT_EXTENSION = ".pymappr"
_FORMAT = "pymappr-project"
_FORMAT_VERSION = 1

# Device names Windows will not create a file under, whatever the extension.
RESERVED_FILENAMES = {"con", "prn", "aux", "nul",
                      *(f"com{i}" for i in range(1, 10)),
                      *(f"lpt{i}" for i in range(1, 10))}


# ------------------------------------------------------------- directories

def config_dir() -> Path:
    """Per-user configuration directory (settings, session autosave)."""
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", str(Path.home())))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME",
                                   str(Path.home() / ".config")))
    return base / "PyMappr"


def write_whole(path: Path, text: str) -> None:
    """Write a text file so that it is either the new one or the old one: a
    full disk or a crash part-way leaves what was there untouched. Only where
    the system refuses to replace the file is it written over in place."""
    replace_whole(path, lambda to: to.write_text(text, encoding="utf-8"))


def replace_whole(path: Path, write) -> None:
    """:func:`write_whole` for any file: *write(path)* writes it."""
    path = path.resolve()       # replace a link's target, not the link
    if path.exists() and not os.access(path, os.W_OK):
        raise PermissionError(f"{path} is read-only")
    part = path.with_name(f".pymappr-{uuid.uuid4().hex[:12]}.part")
    try:
        write(part)
        if path.exists():
            with contextlib.suppress(OSError):
                shutil.copymode(path, part)
        os.replace(part, path)
    except PermissionError:
        # A folder that takes no new files, or on Windows a file that a sync
        # program has open: only writing over the old one is left.
        part.unlink(missing_ok=True)
        write(path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise


def _settings_path() -> Path:
    return config_dir() / "settings.json"


def session_path() -> Path:
    """Autosaved session, restored on the next launch."""
    return config_dir() / ("session" + PROJECT_EXTENSION)


def load_settings() -> dict:
    try:
        settings = json.loads(_settings_path().read_text(encoding="utf-8"))
        return settings if isinstance(settings, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(settings: dict) -> None:
    path = _settings_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_whole(path, json.dumps(settings, indent=2))
    except OSError:
        pass  # settings are conveniences; never block the app on them


def kofi_dismissed() -> bool:
    """True once the user has hidden the Ko-fi button in the panel footer."""
    return load_settings().get("kofi_dismissed") is True


def set_kofi_dismissed(dismissed: bool = True) -> None:
    settings = load_settings()
    settings["kofi_dismissed"] = bool(dismissed)
    save_settings(settings)


def inspector_side() -> str:
    """The side of the map the inspector is on: right until another is
    picked."""
    side = load_settings().get("inspector_side")
    return side if side in ("left", "bottom") else "right"


def set_inspector_side(side: str) -> None:
    settings = load_settings()
    settings["inspector_side"] = side
    save_settings(settings)


def _default_projects_dir() -> Path:
    documents = Path.home() / "Documents"
    base = documents if documents.is_dir() else Path.home()
    return base / "PyMappr Projects"


def projects_dir() -> Path:
    """The folder projects are saved in (user-selectable, created lazily)."""
    stored = load_settings().get("projects_dir")
    folder = Path(stored) if stored else _default_projects_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        folder = _default_projects_dir()
        folder.mkdir(parents=True, exist_ok=True)
    return folder


def set_projects_dir(folder: str | Path) -> None:
    settings = load_settings()
    settings["projects_dir"] = str(folder)
    save_settings(settings)


# ---------------------------------------------------------------- datasets

# eq=False: entries are compared by identity, never by value. The default
# dataclass __eq__ would compare the dataset field, whose DataFrame raises
# "Can only compare identically-labeled DataFrame objects" for differently
# shaped datasets - breaking list.remove(entry) / `entry in self.entries`.
@dataclass(eq=False)
class DatasetEntry:
    """One loaded dataset plus everything the user set up around it."""

    dataset: PointDataset
    name: str
    visible: bool = True
    group_by: str = ""       # display labels ("" = None)
    color_by: str = ""
    symbol_by: str = ""
    vary_symbols: bool = False
    # Rows whose open_by column holds one of open_values draw with the open
    # (outline) form of their group's symbol - the usual way to pick out
    # type localities (Type status = Holotype) on a distribution map.
    open_by: str = ""
    open_values: list[str] = field(default_factory=list)
    # Per-legend-row customization, keyed by pymappr.styling.styles.row_key: a
    # replacement label, a hidden flag, a manual position, and pinned
    # color/marker/size. Everything else about a row's look is worked out
    # from the palette each time, so it follows a palette change.
    legend_overrides: dict[str, dict] = field(default_factory=dict)
    # For typed-in datasets: {"text": ..., "order": ...} so they can be
    # re-opened in the manual entry dialog and edited.
    manual: dict | None = None


# Time and space O(n c + r): n rows, c columns, r customized legend rows.
def entry_to_dict(entry: DatasetEntry) -> dict:
    """Serialize a dataset entry, data included, to JSON-safe values."""
    frame = entry.dataset.frame
    return {
        "name": entry.name,
        "visible": entry.visible,
        "source_path": entry.dataset.source_path,
        "columns": [str(c) for c in frame.columns],
        "name_labels": entry.dataset.name_labels,
        "rows": [[value if isinstance(value, (int, float)) else str(value)
                  for value in row] for row in frame.itertuples(index=False)],
        "source_rows": [int(row) for row in entry.dataset.source_rows],
        "group_by": entry.group_by,
        "color_by": entry.color_by,
        "symbol_by": entry.symbol_by,
        "vary_symbols": entry.vary_symbols,
        "open_by": entry.open_by,
        "open_values": list(entry.open_values),
        # "styles" is still written so a project saved here keeps its pinned
        # group styles in an older PyMappr, which knows nothing about
        # legend_overrides.
        "styles": _legacy_styles(entry.legend_overrides),
        "legend_overrides": {key: dict(value) for key, value
                             in entry.legend_overrides.items()},
        "manual": entry.manual,
    }


# Time and space O(n c + r): n rows, c columns, r customized legend rows.
def entry_from_dict(data: dict) -> DatasetEntry:
    columns = [str(c) for c in data.get("columns", [])]
    frame = pd.DataFrame(data.get("rows", []), columns=columns)
    for column in ("lon", "lat"):
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    labels = [str(v) for v in data.get("name_labels", [])]
    frame.attrs["name_labels"] = labels
    dataset = PointDataset(frame=frame,
                           source_path=str(data.get("source_path", "")),
                           source_rows=[int(row) for row
                                        in data.get("source_rows") or []])
    manual = data.get("manual")
    return DatasetEntry(
        dataset=dataset,
        name=str(data.get("name", "Dataset")),
        visible=bool(data.get("visible", True)),
        group_by=str(data.get("group_by", "")),
        color_by=str(data.get("color_by", "")),
        symbol_by=str(data.get("symbol_by", "")),
        vary_symbols=bool(data.get("vary_symbols", False)),
        open_by=str(data.get("open_by", "") or ""),
        open_values=[str(v) for v in data.get("open_values") or []],
        legend_overrides=_overrides_from_dict(data),
        manual=dict(manual) if isinstance(manual, dict) else None,
    )


_OVERRIDE_FIELDS = ("label", "hidden", "order", "color", "marker", "size")


# Time and space O(r): r customized legend rows.
def _legacy_styles(overrides: dict[str, dict]) -> dict[str, dict]:
    """The pinned group styles, in the form older PyMappr builds read."""
    prefix = row_key("group", "")
    default = PointStyle()
    return {key[len(prefix):]: {"color": o.get("color") or default.color,
                                "marker": o.get("marker") or default.marker,
                                "size": float(o.get("size") or default.size)}
            for key, o in overrides.items()
            if key.startswith(prefix)
            and any(o.get(f) for f in ("color", "marker", "size"))}


# Time and space O(r): r customized legend rows.
def _overrides_from_dict(data: dict) -> dict[str, dict]:
    """Read the per-row legend customizations, migrating a project saved
    before they existed.

    Such a project carries only "styles", keyed by group label - the same
    thing said a different way - so it is folded into group rows. A newer
    project's "styles" is only a copy for older builds; reading it back too
    would pin every group's colour, and a palette change would then do
    nothing after the project was reopened.
    """
    overrides: dict[str, dict] = {}
    if "legend_overrides" not in data:
        for label, raw in dict(data.get("styles", {})).items():
            try:
                overrides[row_key("group", label)] = {
                    "color": str(raw.get("color", "#d62728")),
                    "marker": str(raw.get("marker", "Circle")),
                    "size": float(raw.get("size", 30.0))}
            except (TypeError, ValueError, AttributeError):
                continue
    for key, raw in dict(data.get("legend_overrides", {})).items():
        if not isinstance(raw, dict):
            continue
        kept = {k: raw[k] for k in _OVERRIDE_FIELDS if raw.get(k) is not None}
        if kept:
            overrides.setdefault(str(key), {}).update(kept)
    return overrides


# ---------------------------------------------------------------- projects

# Time and space O(s): s characters written.
def save_project(path: str | Path, name: str, state: dict) -> None:
    """Write *state* (the app's collected state dict) as a project file."""
    document = {
        "format": _FORMAT,
        "format_version": _FORMAT_VERSION,
        "app_version": __version__,
        "name": name,
        "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "state": state,
    }
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_whole(path, json.dumps(document))


# Time and space O(s): s characters read.
def load_project(path: str | Path) -> tuple[str, dict]:
    """Read a project file; returns (project name, state dict)."""
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"Not a PyMappr project file: {exc}") from exc
    if (not isinstance(document, dict)
            or document.get("format") != _FORMAT
            or not isinstance(document.get("state"), dict)):
        raise ValueError("Not a PyMappr project file.")
    if int(document.get("format_version", 1)) > _FORMAT_VERSION:
        raise ValueError(
            "This project was saved by a newer PyMappr "
            f"({document.get('app_version', '?')}). Update PyMappr to "
            "open it.")
    name = str(document.get("name") or Path(path).stem)
    return name, document["state"]


# Time O(p log p), space O(p): p files in the folder.
def list_projects(folder: str | Path | None = None) -> list[Path]:
    """Project files in the projects folder, most recently saved first."""
    folder = Path(folder) if folder else projects_dir()
    try:
        files = [p for p in folder.iterdir()
                 if p.suffix == PROJECT_EXTENSION and p.is_file()]
    except OSError:
        return []
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


def delete_project(path: str | Path) -> None:
    Path(path).unlink()


def rename_project(path: str | Path, new_name: str) -> Path:
    """Rename a project file; returns the new path."""
    path = Path(path)
    target = path.with_name(safe_filename(new_name) + PROJECT_EXTENSION)
    if target.exists() and target != path:
        raise FileExistsError(f"A project named {new_name!r} already exists.")
    path.rename(target)
    return target


# Time and space O(l): l characters.
def safe_filename(name: str) -> str:
    """A filesystem-safe version of a user-typed project name.

    If the part before the first dot (stripped and lowercased) is a reserved
    device name (CON, NUL, etc.), an underscore is inserted after it, so
    "NUL.tar" becomes "NUL_.tar".
    """
    cleaned = "".join("_" if ch in '<>:"/\\|?*' or ord(ch) < 32 else ch
                      for ch in name.strip())
    cleaned = cleaned.strip(". ") or "Untitled"

    first, dot, rest = cleaned.partition(".")
    if first.strip().lower() in RESERVED_FILENAMES:
        cleaned = f"{first.rstrip()}_{dot}{rest}"

    return cleaned
