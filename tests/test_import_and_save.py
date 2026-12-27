"""Files as other programs write them, and files kept whole when a write or
a session goes wrong."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import pytest

from pymappr.files import projects
from pymappr.files.coords import parse_latitude, parse_longitude
from pymappr.files.data_loader import (build_manual_dataset, guess_mapping,
                                       list_sheets, load_csv, read_table)
from pymappr.handlers.project_files import ProjectFilesMixin

REPO_ROOT = Path(__file__).resolve().parent.parent


def _write(tmp_path, name: str, text: str, encoding: str = "utf-8") -> str:
    path = tmp_path / name
    path.write_bytes(text.encode(encoding))
    return str(path)


def _points(dataset) -> list[tuple]:
    return list(zip(dataset.frame["lon"], dataset.frame["lat"]))


# ---------------------------------------------------------------- importing

def test_a_delimiter_after_every_row_does_not_move_the_columns(tmp_path):
    dataset = load_csv(_write(tmp_path, "a.csv",
                              "name,lon,lat,count\nA,10,20,5,\nB,11,21,6,\n"))
    assert _points(dataset) == [(10, 20), (11, 21)]
    assert list(dataset.frame["name1"]) == ["A", "B"]


@pytest.mark.parametrize("encoding", ["cp1252", "utf-8", "utf-8-sig",
                                      "utf-16"])
def test_accents_survive_every_encoding_excel_writes(tmp_path, encoding):
    dataset = load_csv(_write(tmp_path, "a.csv",
                              "Finder,Lon,Lat\nMüller,10,20\n", encoding))
    assert dataset.name_labels == ["Finder"]
    assert list(dataset.frame["name1"]) == ["Müller"]


def test_one_bad_byte_does_not_garble_the_other_accents(tmp_path):
    path = tmp_path / "a.csv"
    path.write_bytes("Finder,Lon,Lat\nMüller,10,20\nPeña,11,21\n".encode()
                     + b"Caf\xe9,12,22\n")
    assert list(load_csv(str(path)).frame["name1"]) == [
        "Müller", "Peña", "Caf\N{REPLACEMENT CHARACTER}"]


def test_excels_unicode_text_is_read(tmp_path):
    dataset = load_csv(_write(tmp_path, "a.txt",
                              "Finder\tLon\tLat\nMüller\t10\t20\n", "utf-16"))
    assert _points(dataset) == [(10, 20)]


@pytest.mark.parametrize("text", [
    "name;lon;lat\nA;12,5;45,2\n", '"a, b";lon;lat\nA;12,5;45,2\n'])
def test_a_csv_with_semicolons_and_decimal_commas(tmp_path, text):
    assert _points(load_csv(_write(tmp_path, "a.csv", text))) == [(12.5, 45.2)]


def test_decimal_commas_in_a_csv_with_no_headers(tmp_path):
    frame = read_table(_write(tmp_path, "a.csv", "A;12,5;45,2\n"),
                       headers=False)
    assert frame.iloc[0].tolist() == ["A", "12,5", "45,2"]


def test_a_semicolon_inside_a_comma_file_is_text(tmp_path):
    dataset = load_csv(_write(tmp_path, "a.csv",
                              "name; note,lon,lat\nA; b,10,20\n"))
    assert list(dataset.frame["name1"]) == ["A; b"]


def test_a_latin_name_is_not_a_latitude(tmp_path):
    frame = read_table(_write(tmp_path, "a.csv",
                              "Latin name,Lat_dd,Lon_dd\nA,10,20\n"))
    mapping = guess_mapping(frame)
    assert (mapping.latitude, mapping.longitude) == ("Lat_dd", "Lon_dd")
    assert mapping.names == ["Latin name"]


def test_an_opendocument_spreadsheet_is_read(tmp_path):
    import pandas as pd

    path = str(tmp_path / "a.ods")
    pd.DataFrame({"name": ["A"], "lon": ["10"], "lat": ["20"]}).to_excel(
        path, index=False, engine="odf", sheet_name="Finds")
    assert list_sheets(path) == ["Finds"]
    assert _points(load_csv(path)) == [(10, 20)]


def test_the_old_excel_reader_is_installed():
    assert importlib.util.find_spec("xlrd")


@pytest.mark.parametrize("line, expected", [
    ("45,5; -120,3", (-120.3, 45.5, None)),
    ("45,5\t-120,3\tSite A", (-120.3, 45.5, "Site A")),
    ("38, -100; Site A", (-100, 38, "Site A")),
    ("38; -100", (-100, 38, None)),
    ("38, -100, Site A, north", (-100, 38, "Site A, north"))])
def test_typed_points_may_use_decimal_commas(line, expected):
    dataset = build_manual_dataset("L", line)
    lon, lat, label = expected
    assert _points(dataset) == [(lon, lat)]
    assert (dataset.frame["name2"][0] if label else None) == label


def test_a_typed_line_that_cannot_be_read_says_why():
    dataset = build_manual_dataset("L", "38\n95, 10")
    assert "line 1: expected two coordinates" in dataset.skipped[0]
    assert "out of range" in dataset.skipped[1]


@pytest.mark.parametrize("text, expected", [
    ("45°30\u201915\u201dN", 45.504167), ("\u221245.5", -45.5),
    ("\u201345.5", -45.5)])
def test_typeset_quotes_and_minus_signs(text, expected):
    assert parse_latitude(text) == pytest.approx(expected, abs=1e-5)
    if not text.endswith("N"):
        assert parse_longitude(text) == expected


# ------------------------------------------------------------------- saving

def test_a_failed_save_leaves_the_old_file(tmp_path, monkeypatch):
    path = tmp_path / "Survey.pymappr"
    projects.save_project(path, "Survey", {"entries": 1})
    before = path.read_text(encoding="utf-8")

    def full(*_args):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", full)
    with pytest.raises(OSError):
        projects.save_project(path, "Survey", {"entries": 2})
    assert path.read_text(encoding="utf-8") == before
    assert [p.name for p in tmp_path.iterdir()] == ["Survey.pymappr"]


class _App(ProjectFilesMixin):
    root = None

    def __init__(self):
        self.state = {"datasets": [], "view": {"xlim": [0, 1]}}
        self._default_state = json.loads(json.dumps(self.state))
        self.status = ""
        self._mark_clean()

    def _collect_state(self):
        return dict(self.state)

    def _apply_state(self, state):
        self.state = {"datasets": state["datasets"], "view": state["view"]}

    def set_status(self, text):
        self.status = text


def test_resizing_or_zooming_is_not_an_unsaved_change():
    app = _App()
    app.state["view"] = {"xlim": [0, 2]}
    assert app._confirm_discard()       # would ask, and fail with no window
    app.state["datasets"] = ["new"]
    assert app._snapshot() != app._clean_snapshot


@pytest.mark.parametrize("content", [
    "{ cut off", json.dumps({"format": "pymappr-project",
                             "format_version": 99, "state": {}})])
def test_a_session_that_does_not_open_is_kept(tmp_path, monkeypatch, content):
    session = tmp_path / "session.pymappr"
    session.write_text(content, encoding="utf-8")
    monkeypatch.setattr(projects, "session_path", lambda: session)
    app = _App()
    app._restore_session()
    kept = tmp_path / "session.pymappr.bad"
    assert kept.read_text(encoding="utf-8") == content
    assert not session.exists() and str(kept) in app.status


# -------------------------------------------------------------- downloading

def test_a_download_cut_short_is_not_kept(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "fetch_data", REPO_ROOT / "scripts" / "fetch_data.py")
    fetch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fetch)
    source = tmp_path / "half.zip"
    source.write_bytes(b"PK\x03\x04half")
    monkeypatch.setattr(fetch, "MIRRORS", [source.as_uri()])
    dest = tmp_path / "out" / "layer.zip"
    dest.parent.mkdir()
    dest.write_bytes(b"PK\x03\x04half")     # one kept by an older version
    with pytest.raises(RuntimeError, match="incomplete download"):
        fetch.download("10m", "physical", "layer", dest, retries=1)


# ------------------------------------------------- lines typed two ways

@pytest.mark.parametrize("line", ["45,120\t1", "38,100;5", "45,5; 120"])
def test_a_line_that_reads_two_ways_is_reported(line):
    dataset = build_manual_dataset("L", line)
    assert not len(dataset) and "two ways" in dataset.skipped[0]


@pytest.mark.parametrize("line, point", [
    ("45,5; -120,3", (-120.3, 45.5)), ("45,120\tSite A", (120, 45)),
    ("38.5,100\t5", (100, 38.5)), ("45,120,1", (120, 45)),
    ("45.5; 120; 1,5", (120, 45.5))])
def test_a_line_that_reads_one_way_is_taken(line, point):
    assert _points(build_manual_dataset("L", line)) == [point]


# ------------------------------------------------------ writing in place

@pytest.mark.skipif(os.name == "nt" or not hasattr(os, "geteuid")
                    or os.geteuid() == 0, reason="needs Unix permissions")
def test_saving_keeps_the_files_mode_and_needs_no_new_file(tmp_path):
    path = tmp_path / "a.pymappr"
    path.write_text("old", encoding="utf-8")
    path.chmod(0o664)
    projects.write_whole(path, "new")
    assert path.stat().st_mode & 0o777 == 0o664
    tmp_path.chmod(0o555)
    try:
        projects.write_whole(path, "newer")
    finally:
        tmp_path.chmod(0o755)
    assert path.read_text(encoding="utf-8") == "newer"
    path.chmod(0o444)
    with pytest.raises(PermissionError):
        projects.write_whole(path, "no")
    assert path.read_text(encoding="utf-8") == "newer"
    assert [p.name for p in tmp_path.iterdir()] == ["a.pymappr"]


def test_a_file_held_open_by_another_program_is_written_over(tmp_path,
                                                             monkeypatch):
    # As long a name as fits; Windows counts the folders in.
    path = tmp_path / ("n" * (100 if os.name == "nt" else 240) + ".pymappr")
    projects.write_whole(path, "old")

    def refuse(*_args):
        raise PermissionError("in use")

    monkeypatch.setattr(projects.os, "replace", refuse)
    projects.write_whole(path, "new")
    assert path.read_text(encoding="utf-8") == "new"
    assert len(list(tmp_path.iterdir())) == 1


def test_a_second_bad_session_does_not_replace_the_first(tmp_path,
                                                         monkeypatch):
    session = tmp_path / "session.pymappr"
    monkeypatch.setattr(projects, "session_path", lambda: session)
    for text in ("{ one", "{ two"):
        session.write_text(text, encoding="utf-8")
        _App()._restore_session()
    assert sorted(p.read_text(encoding="utf-8")
                  for p in tmp_path.iterdir()) == ["{ one", "{ two"]


def test_a_read_only_file_is_named_and_left_alone(tmp_path, monkeypatch):
    path = tmp_path / "a.pymappr"
    path.write_text("old", encoding="utf-8")
    monkeypatch.setattr(projects.os, "access", lambda *_args: False)
    with pytest.raises(PermissionError, match="a.pymappr is read-only"):
        projects.write_whole(path, "new")
    assert path.read_text(encoding="utf-8") == "old"
