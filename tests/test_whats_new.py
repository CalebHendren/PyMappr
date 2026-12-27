"""Tests for the notes shown once after an update."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import pytest

from pymappr import __version__, whats_new
from pymappr.files import projects
from pymappr.ui import theme
from pymappr.ui.whats_new import WhatsNewDialog
from pymappr.updates import parse_version

NOTES = {"3.1.0": ("c",), "3.0.0": ("b",), "2.9.0": ("a",), "2.8.0": ("z",)}


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setattr(projects, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(whats_new, "NOTES", NOTES)
    monkeypatch.setattr(whats_new, "__version__", "3.1.0")
    return tmp_path


def _versions(notes):
    return [version for version, _lines in notes]


def test_this_version_has_notes_and_they_run_from_newest_to_oldest():
    assert next(iter(whats_new.NOTES)) == __version__
    order = [parse_version(version) for version in whats_new.NOTES]
    assert order == sorted(order, reverse=True)
    assert all(whats_new.NOTES.values())


def test_a_first_start_shows_nothing_and_neither_does_the_next(config):
    assert whats_new.after_update() == []
    assert projects.load_settings()["last_version"] == "3.1.0"
    assert whats_new.after_update() == []


def test_an_update_shows_the_versions_since_the_last_one_once(config):
    projects.save_settings({"last_version": "2.9.0", "theme": "dark"})
    assert _versions(whats_new.after_update()) == ["3.1.0", "3.0.0"]
    assert whats_new.after_update() == []
    assert projects.load_settings()["theme"] == "dark"


@pytest.mark.parametrize("left", ["update_check.json", "session.pymappr"])
def test_an_update_from_a_version_that_left_no_number_is_noticed(config, left):
    (config / left).write_text("{}", encoding="utf-8")
    assert _versions(whats_new.after_update()) == ["3.1.0", "3.0.0", "2.9.0"]


def test_going_back_to_an_older_version_shows_nothing(config):
    projects.save_settings({"last_version": "4.0.0"})
    assert whats_new.after_update() == []


def test_notes_that_cannot_be_remembered_are_not_shown(config, monkeypatch):
    projects.save_settings({"last_version": "3.0.0"})
    monkeypatch.setattr(projects, "save_settings", lambda _settings: None)
    assert whats_new.after_update() == []


def test_the_window_shows_each_version_and_its_lines():
    try:
        root = tk.Tk()
    except tk.TclError as exc:                      # pragma: no cover
        pytest.skip(f"no Tk display: {exc}")
    try:
        theme.apply(root, "light")
        dialog = WhatsNewDialog(root, whats_new.latest())
        texts, pending = [], [dialog]
        while pending:
            widget = pending.pop()
            pending += widget.winfo_children()
            if isinstance(widget, ttk.Label):
                texts.append(widget.cget("text"))
        for version, lines in whats_new.latest():
            assert f"PyMappr {version}" in texts
            assert set(lines) <= set(texts)
    finally:
        root.destroy()
