"""Tests for downloading an optional layer, from the app and from
fetch_data.py. Nothing here goes online: the archives are local files."""

from __future__ import annotations

import os
import sys
import time
import tkinter as tk
import zipfile
from pathlib import Path
from types import SimpleNamespace
from urllib.error import URLError

import pytest

from pymappr.geo import downloads, layers
from pymappr.geo.downloads import (EXTRA_LAYERS, Cancelled, ExtraLayer,
                                   download_layer, extra_layer)
from pymappr.geo.layers import LAYER_SPECS, OPTIONAL_LAYERS, LayerStore
from pymappr.handlers import map_settings
from pymappr.handlers.map_settings import MapSettingsMixin
from pymappr.ui import layer_download, theme

SPEC = Path(__file__).resolve().parent.parent / "packaging" / "pymappr.spec"


@pytest.fixture
def layer(tmp_path):
    """A small layer, packed the way the real ones are."""
    archive = tmp_path / "source.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("inner/Other.shp", b"other")
        for ext in ("shp", "shx", "dbf", "prj", "xml"):
            zf.writestr(f"inner/World.{ext}", ext.encode())
    return ExtraLayer("marine_provinces", ("direct", archive.as_uri()),
                      "world", "credit", 1)


def test_a_layer_is_saved_under_its_own_name(tmp_path, layer):
    shapes = tmp_path / "data" / "shapes"
    seen = []
    download_layer(layer, shapes, lambda *at: seen.append(at))
    folder = shapes / "marine_provinces"
    assert sorted(f.name for f in folder.iterdir()) == [
        f"marine_provinces.{ext}" for ext in ("dbf", "prj", "shp", "shx")]
    assert (folder / "marine_provinces.shp").read_bytes() == b"shp"
    size = (tmp_path / "source.zip").stat().st_size
    assert seen[-1] == (size, size)
    assert LayerStore(tmp_path / "data").has_layer_data("marine_provinces")


def test_a_download_replaces_the_layer_that_was_there(tmp_path, layer):
    old = tmp_path / "shapes" / "marine_provinces"
    old.mkdir(parents=True)
    (old / "stale.txt").touch()
    download_layer(layer, tmp_path / "shapes")
    assert not (old / "stale.txt").exists()
    assert (old / "marine_provinces.shp").exists()


def test_a_cancelled_download_leaves_nothing(tmp_path, layer):
    shapes = tmp_path / "data" / "shapes"
    with pytest.raises(Cancelled):
        download_layer(layer, shapes, cancelled=lambda: True)
    assert list(shapes.iterdir()) == []
    assert list(shapes.parent.iterdir()) == [shapes]


def test_a_download_that_fails_is_tried_again_and_leaves_nothing(
        tmp_path, layer, monkeypatch):
    (tmp_path / "source.zip").write_bytes(b"PK\x03\x04half")
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    tries = []
    real = downloads._save
    monkeypatch.setattr(downloads, "_save",
                        lambda *a: (tries.append(1), real(*a)))
    shapes = tmp_path / "data" / "shapes"
    with pytest.raises(OSError, match="incomplete download"):
        download_layer(layer, shapes)
    assert len(tries) == 3
    assert list(shapes.parent.iterdir()) == [shapes]
    assert list(shapes.iterdir()) == []


@pytest.mark.parametrize("busy_for, moved", [(3, True), (99, False)])
def test_files_in_use_are_waited_for_not_downloaded_again(
        tmp_path, layer, monkeypatch, busy_for, moved):
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    saves, moves = [], []
    save, replace = downloads._save, Path.replace
    monkeypatch.setattr(downloads, "_save",
                        lambda *a: (saves.append(1), save(*a)))

    def busy(self, target):
        moves.append(1)
        if len(moves) <= busy_for:
            raise PermissionError("in use")
        return replace(self, target)

    monkeypatch.setattr(Path, "replace", busy)
    shapes = tmp_path / "data" / "shapes"
    if moved:
        download_layer(layer, shapes)
    else:
        with pytest.raises(PermissionError):
            download_layer(layer, shapes)
    assert len(saves) == 1
    assert (shapes / "marine_provinces").exists() == moved
    assert list(shapes.parent.iterdir()) == [shapes]


def test_what_a_closed_app_left_behind_is_cleared_later(tmp_path, layer):
    data = tmp_path / "data"
    for name in ("download-old", "download-new", "downloads"):
        (data / name).mkdir(parents=True)
        (data / name / "archive.zip").touch()
    long_ago = time.time() - 2 * 24 * 60 * 60
    for name in ("download-old", "downloads"):
        os.utime(data / name, (long_ago, long_ago))
    download_layer(layer, data / "shapes")
    assert sorted(f.name for f in data.iterdir()) == [
        "download-new", "downloads", "shapes"]


def test_every_optional_layer_can_be_downloaded():
    for key in OPTIONAL_LAYERS:
        assert extra_layer(LAYER_SPECS[key].directory) is not None
    assert extra_layer("ne_10m_land") is None


def test_no_package_is_built_without_the_optional_layers():
    spec = SPEC.read_text("utf-8")
    assert "for layer in EXTRA_LAYERS" in spec and "raise SystemExit" in spec
    assert len(EXTRA_LAYERS) == len(OPTIONAL_LAYERS)


# -------------------------------------------------------- where it is kept

def test_an_installed_app_keeps_a_download_in_the_users_folder(
        tmp_path, layer, monkeypatch):
    monkeypatch.setattr(layers, "user_cache_dir", lambda: tmp_path / "user")
    store = LayerStore(tmp_path / "installed")
    assert store.downloads_dir() == tmp_path / "installed" / "shapes"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert store.downloads_dir() == tmp_path / "user" / "shapes"
    assert not store.has_layer_data("marine_provinces")
    download_layer(layer, store.downloads_dir())
    assert store.has_layer_data("marine_provinces")
    assert store._shapefile_path("marine_provinces").is_relative_to(
        tmp_path / "user")


# ------------------------------------------------------------- in the app

@pytest.fixture(scope="module")
def tk_root():
    try:
        root = tk.Tk()
    except tk.TclError as exc:                      # pragma: no cover
        pytest.skip(f"no Tk display: {exc}")
    theme.apply(root, "light")
    yield root
    root.destroy()


class _App(MapSettingsMixin):
    """What ticking a layer's box reads."""

    def __init__(self, root, store):
        self.root, self.store = root, store
        self.drawn = []
        self.renderer = SimpleNamespace(redraw=lambda: None)
        self.status = ""

    def set_status(self, text):
        self.status = text

    def _busy(self, _on):
        pass

    def _apply_layer(self, setter, key, visible, var):
        if not self.store.has_layer_data(key):
            var.set(False)
            return "missing"
        setter(key, visible)
        return None

    def tick(self, var):
        self._toggle_layer("marine_provinces", var.get(),
                           lambda key, on: self.drawn.append((key, on)), var)


@pytest.fixture
def app(tk_root, tmp_path, layer, monkeypatch):
    monkeypatch.setattr(layers, "user_cache_dir", lambda: tmp_path / "user")
    monkeypatch.setattr(map_settings, "extra_layer", lambda _name: layer)
    return _App(tk_root, LayerStore(tmp_path / "data"))


def _answer(monkeypatch, yes):
    asked = []
    monkeypatch.setattr(map_settings.messagebox, "askyesno",
                        lambda title, text, **_k: asked.append(text) or yes)
    return asked


def test_ticking_a_missing_layer_downloads_and_draws_it(app, monkeypatch):
    asked = _answer(monkeypatch, True)
    var = tk.BooleanVar(app.root, value=True)
    app.tick(var)
    assert "1 MB" in asked[0] and "script" not in asked[0]
    assert app.drawn == [("marine_provinces", True)] and var.get()


def test_a_declined_download_leaves_the_box_unticked(app, monkeypatch):
    _answer(monkeypatch, False)
    var = tk.BooleanVar(app.root, value=True)
    app.tick(var)
    assert app.drawn == [] and not var.get()


@pytest.mark.parametrize("error, advice", [
    (URLError("no route to host"), "internet connection"),
    (OSError(28, "No space left on device"), "disk is not full")])
def test_a_failed_download_is_explained(app, monkeypatch, error, advice):
    _answer(monkeypatch, True)

    def fail(*_args):
        raise error

    monkeypatch.setattr(layer_download, "download_layer", fail)
    said = []
    monkeypatch.setattr(layer_download.messagebox, "showwarning",
                        lambda title, text, **_k: said.append(text))
    var = tk.BooleanVar(app.root, value=True)
    app.tick(var)
    assert advice in said[0] and str(error) in said[0]
    assert app.drawn == [] and not var.get()


def test_cancel_stops_the_download_quietly(app, monkeypatch):
    _answer(monkeypatch, True)
    stopped = []

    def slow(_layer, _folder, progress, cancelled):
        progress(1, 10)
        while not cancelled():
            time.sleep(0.01)
        stopped.append(True)
        raise Cancelled

    monkeypatch.setattr(layer_download, "download_layer", slow)
    monkeypatch.setattr(layer_download.messagebox, "showwarning",
                        lambda *_a, **_k: pytest.fail("said something"))
    app.root.after(300, lambda: next(
        w for w in app.root.winfo_children()
        if isinstance(w, layer_download.DownloadDialog))._cancel())
    var = tk.BooleanVar(app.root, value=True)
    app.tick(var)
    deadline = time.monotonic() + 5
    while not stopped and time.monotonic() < deadline:
        time.sleep(0.01)
    assert stopped and app.drawn == [] and not var.get()
