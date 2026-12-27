"""The optional layers that do not come from Natural Earth: where each is
published, under what terms, and how to download it.

The installers carry all of them. The app downloads one only when its copy
of the map data lacks it; ``scripts/fetch_data.py`` runs before anything else
is set up, so this module needs nothing but the standard library.
"""

from __future__ import annotations

import http.client
import json
import shutil
import ssl
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable, NamedTuple

SHAPE_EXTS = {".shp", ".shx", ".dbf", ".prj", ".cpg"}

_AGENT = {"User-Agent": "PyMappr"}
_PART_PREFIX = "download-"


class ExtraLayer(NamedTuple):
    directory: str              # its folder and file name in data/shapes/
    source: tuple[str, str]     # ("direct", address) or ("zenodo", record)
    member: str | None          # the shapefile in the archive; None: the first
    credit: str
    megabytes: int              # to download


EXTRA_LAYERS = [
    ExtraLayer(
        "ecoregions_2017",
        ("direct", "https://storage.googleapis.com/teow2016/Ecoregions2017.zip"),
        "Ecoregions2017",
        "RESOLVE Ecoregions 2017 (Dinerstein et al. 2017), CC-BY 4.0", 149),
    ExtraLayer(
        "biodiversity_hotspots", ("zenodo", "3261807"), None,
        "Conservation International Biodiversity Hotspots (2016.1), "
        "CC-BY-SA 4.0", 14),
    # In place of the WWF/TNC marine ecoregions, whose terms forbid passing
    # them on.
    ExtraLayer(
        "marine_provinces", ("zenodo", "24752821"), "Longhurst_world_v4_2010",
        "Longhurst's marine provinces (Longhurst 2006; Flanders Marine "
        "Institute 2009), Duke University, EMODnet Ingestion, CC-BY 4.0", 3),
]


class Cancelled(Exception):
    """The user stopped the download."""


class IncompleteDownload(OSError):
    """The connection closed before the whole file was here."""


# What trying again, or a better connection, may mend.
NETWORK_ERRORS = (urllib.error.URLError, http.client.HTTPException,
                  ConnectionError, TimeoutError, ssl.SSLError,
                  IncompleteDownload)


def extra_layer(directory: str) -> ExtraLayer | None:
    """The optional layer kept in *directory*, or None if it is not one."""
    return next((layer for layer in EXTRA_LAYERS
                 if layer.directory == directory), None)


def ssl_context() -> ssl.SSLContext:
    """The system's certificates and, where it is installed, certifi's: an
    app packaged on another computer may look for the system's in a place
    that this one does not have."""
    context = ssl.create_default_context()
    try:
        import certifi

        context.load_verify_locations(certifi.where())
    except (ImportError, OSError):
        pass
    return context


def _open(url: str, timeout: float):
    return urllib.request.urlopen(
        urllib.request.Request(url, headers=_AGENT), timeout=timeout,
        context=ssl_context())


def _resolve_zenodo(record_id: str) -> str:
    """The download address of a Zenodo record's (first) .zip file.

    Looked up each time, so a renamed file does no harm. Needs no login:
    Zenodo serves records openly."""
    with _open(f"https://zenodo.org/api/records/{record_id}", 60) as resp:
        files = json.load(resp).get("files", [])
    zips = [f for f in files if str(f.get("key", "")).lower().endswith(".zip")]
    chosen = (zips or sorted(files, key=lambda f: f.get("size", 0),
                             reverse=True))
    if not chosen:
        raise RuntimeError(f"Zenodo record {record_id} has no downloadable files")
    links = chosen[0].get("links", {})
    url = links.get("self") or links.get("download")
    if not url:
        raise RuntimeError(f"Zenodo record {record_id}: no file link")
    return url


def _source_url(source: tuple[str, str]) -> str:
    kind, ref = source
    if kind == "direct":
        return ref
    if kind == "zenodo":
        return _resolve_zenodo(ref)
    raise RuntimeError(f"unknown source kind: {kind}")


# Time O(s), space O(1), as it goes in blocks: s bytes.
def _save(url: str, dest: Path, progress, cancelled) -> None:
    with _open(url, 60) as resp, open(dest, "wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while chunk := resp.read(1 << 18):
            if cancelled():
                raise Cancelled
            out.write(chunk)
            done += len(chunk)
            progress(done, total)
    # A connection that closes early ends the read quietly.
    if not zipfile.is_zipfile(dest):
        raise IncompleteDownload("incomplete download")


# Time O(n + m), space O(n), as files go in blocks: n files in the archive, m
# bytes unpacked.
def _extract(archive: Path, folder: Path, layer: ExtraLayer,
             cancelled) -> None:
    """Extract one shapefile (and its siblings) into *folder*, renamed after
    the layer, so that the layer store finds it."""
    with zipfile.ZipFile(archive) as zf:
        names = [n for n in zf.namelist() if not n.endswith("/")]
        shps = [n for n in names if n.lower().endswith(".shp")]
        if not shps:
            raise RuntimeError("no .shp inside archive")
        chosen = next((n for n in shps if layer.member
                       and Path(n).stem.lower() == layer.member.lower()),
                      shps[0])
        for name in names:
            path = Path(name)
            if (path.stem == Path(chosen).stem
                    and path.suffix.lower() in SHAPE_EXTS):
                target = folder / f"{layer.directory}{path.suffix.lower()}"
                with zf.open(name) as src, open(target, "wb") as out:
                    while chunk := src.read(1 << 20):
                        if cancelled():
                            raise Cancelled
                        out.write(chunk)


def _wait(seconds: float, cancelled) -> None:
    for _ in range(round(seconds * 10)):
        if cancelled():
            raise Cancelled
        time.sleep(0.1)


# Time O(d + f), space O(1): d entries in the folder, f files left over.
def _clear_leftovers(folder: Path) -> None:
    """Delete downloads that never finished because the app was closed. A
    day's grace keeps clear of one that is still running."""
    for old in folder.glob(f"{_PART_PREFIX}*"):
        try:
            if time.time() - old.stat().st_mtime > 24 * 60 * 60:
                shutil.rmtree(old, ignore_errors=True)
        except OSError:
            pass


def _put_in_place(whole: Path, folder: Path, cancelled) -> None:
    """Move the finished layer to its place. Windows refuses while a virus
    scanner reads the new files, so it is tried for two seconds."""
    for attempt in range(10):
        try:
            if folder.exists():
                shutil.rmtree(folder)
            whole.replace(folder)
            return
        except PermissionError:
            if attempt == 9:
                raise
        _wait(0.2, cancelled)


# Time O(s + m) with one download, each further try O(s); space O(n), as the
# bytes go in blocks; O(s + m) on the disk: s bytes in the archive of n files,
# m once unpacked.
def download_layer(layer: ExtraLayer, shapes_dir: Path,
                   progress: Callable[[int, int], None] = lambda *_: None,
                   cancelled: Callable[[], bool] = lambda: False,
                   retries: int = 3) -> None:
    """Download *layer* into *shapes_dir*. *progress* is told the bytes so
    far and the bytes in all (0 when unknown). The layer's folder appears
    only once it is whole. Raises :class:`Cancelled`, one of
    ``NETWORK_ERRORS`` once the *retries* are used up, or what else went
    wrong, which another download would not mend."""
    shapes_dir.mkdir(parents=True, exist_ok=True)
    _clear_leftovers(shapes_dir.parent)
    # Beside the shapes, not among them, where a package would take it for a
    # layer; and one of its own for each download.
    part = Path(tempfile.mkdtemp(prefix=_PART_PREFIX, dir=shapes_dir.parent))
    try:
        archive = part / "archive.zip"
        for attempt in range(1, retries + 1):
            try:
                _save(_source_url(layer.source), archive, progress, cancelled)
                break
            except NETWORK_ERRORS:
                if attempt == retries:
                    raise
            _wait(2 ** attempt, cancelled)
        whole = part / "layer"
        whole.mkdir()
        _extract(archive, whole, layer, cancelled)
        _put_in_place(whole, shapes_dir / layer.directory, cancelled)
    finally:
        shutil.rmtree(part, ignore_errors=True)
