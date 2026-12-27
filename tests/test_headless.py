"""Maps made without the window: the same map as the app's, the command line
and the MCP server."""

from __future__ import annotations

import base64
import io
import json
import subprocess
import sys
import tkinter as tk
from pathlib import Path

import numpy as np
import pytest
from matplotlib.backend_bases import MouseEvent
from PIL import Image

from pymappr import __version__
from pymappr import app as app_module
from pymappr.files import presets, projects
from pymappr.files.data_loader import load_csv
from pymappr.geo.layers import LayerStore
from pymappr.handlers import datasets
from pymappr.headless import MapDocument, MapError, cli, mcp_server
from pymappr.headless.settings import default_state

REPO_ROOT = Path(__file__).resolve().parent.parent
BEETLES = str(REPO_ROOT / "sample_data" / "south_america_beetles.csv")
ORCHIDS = str(REPO_ROOT / "sample_data" / "europe_orchids.csv")


@pytest.fixture(scope="module")
def store():
    store = LayerStore()
    if store.check_data():
        pytest.skip("map data not downloaded")
    return store


@pytest.fixture(autouse=True)
def own_config(tmp_path_factory, monkeypatch):
    """No test sees, or adds to, the presets of whoever runs it."""
    folder = tmp_path_factory.mktemp("config")
    for module in (projects, presets):
        monkeypatch.setattr(module, "config_dir", lambda: folder)


@pytest.fixture(scope="module")
def app(store, tmp_path_factory):
    try:
        root = tk.Tk()
    except tk.TclError as exc:                      # pragma: no cover
        pytest.skip(f"no Tk display: {exc}")
    root.withdraw()
    folder = tmp_path_factory.mktemp("config")
    with pytest.MonkeyPatch.context() as patch:
        for module in (projects, presets):
            patch.setattr(module, "config_dir", lambda: folder)
        patch.setattr(app_module.PyMapprApp, "_auto_update_check",
                      lambda self: None)
        yield app_module.PyMapprApp(root, store, restore_session=False)
        root.destroy()


def _pixels(source) -> np.ndarray:
    return np.asarray(Image.open(source).convert("RGB"))


def _beetles(store, **options) -> MapDocument:
    document = MapDocument(store, **options)
    document.add_file(BEETLES, combine=["Genus", "Species"])
    return document


# ------------------------------------------------------- the app's own map

def _settings_of(state: dict) -> dict:
    return json.loads(json.dumps({
        key: value for key, value in state.items()
        if key not in ("datasets", "active", "view")}))


def _differences(ours, theirs, name="") -> list[str]:
    if isinstance(ours, dict) and isinstance(theirs, dict):
        return [line for key in {**ours, **theirs}
                for line in _differences(ours.get(key, "missing"),
                                         theirs.get(key, "missing"),
                                         f"{name}.{key}")]
    return [] if ours == theirs else [f"{name}: {ours!r}, app {theirs!r}"]


def test_an_empty_map_has_the_apps_defaults(app):
    assert not _differences(_settings_of(default_state()),
                            _settings_of(app._default_state))


def test_a_project_looks_the_same_in_the_app_and_without_it(app, store,
                                                            tmp_path):
    made = _beetles(store, size=tuple(app.renderer.fig.get_size_inches()))
    made.apply_preset(presets.BUILT_IN_PRESET)
    made.set_all({"map.projection": "Lambert: S. America",
                  "map.ocean": "blue", "map.lines.rivers": True,
                  "map.graticule": "10", "map.scale_bar.show": True,
                  "map.compass_options.show": True, "map.inset.show": True,
                  "legend.location": "lower left", "map.dpi": 100})
    entry = made.dataset()
    made.style_row(entry, made.legend_rows(entry)[0][1], label="Renamed",
                   color="#ff0000", marker="Star", size=90)
    project = made.save(tmp_path / "a.pymappr")
    _name, state = projects.load_project(project)
    app._apply_state(state)
    app.renderer.save_image(str(tmp_path / "app.png"), fmt="png", dpi=100)

    opened = MapDocument.open(project, store)
    opened.set("map.export_width", "")
    opened.save(tmp_path / "headless.png")
    assert np.array_equal(_pixels(tmp_path / "app.png"),
                          _pixels(tmp_path / "headless.png"))
    assert not _differences(_settings_of(made.state()),
                            _settings_of(app._collect_state()))


def test_the_standard_preset_is_the_apps(app, store):
    made = _beetles(store)
    app._apply_state(json.loads(json.dumps(made.state())))
    app._refresh_presets(presets.BUILT_IN_PRESET)
    app.on_apply_preset()
    made.apply_preset(presets.BUILT_IN_PRESET)
    theirs, ours = app._collect_state(), made.state()
    assert not _differences(_settings_of(ours), _settings_of(theirs))
    assert (json.loads(json.dumps(ours["datasets"]))
            == json.loads(json.dumps(theirs["datasets"])))


def test_a_project_opens_at_the_size_its_window_had(app, store, tmp_path):
    app._apply_state(json.loads(json.dumps(_beetles(store).state())))
    figure = app.renderer.fig
    figure.set_size_inches(12.0, 7.0, forward=False)
    app.renderer.restore_view(*app.renderer.get_view())
    path = tmp_path / "a.pymappr"
    projects.save_project(path, "a", app._collect_state())
    opened = MapDocument.open(path, store)
    assert opened.size == (12.0, 7.0)
    assert np.allclose(opened.draw().get_view(), app.renderer.get_view())


def _stretch(renderer) -> float:
    (x0, x1), (y0, y1) = renderer.get_view()
    return (x1 - x0) / (y1 - y0) / renderer._map_box_aspect()


def test_a_project_drawn_at_another_size_is_not_stretched(store, tmp_path):
    path = _beetles(store).save(tmp_path / "a.pymappr")
    made = MapDocument.open(path, store, size=(7.0, 7.0))
    assert _stretch(made.draw()) == pytest.approx(1.0, abs=0.002)
    assert not made.notes()


# ----------------------------------------------------------- the document

def test_a_wrong_setting_changes_nothing(store):
    made = MapDocument(store)
    before = json.dumps(made.settings)
    with pytest.raises(MapError, match="did you mean map.projection"):
        made.set_all({"map.ocean": "blue", "map.projction": "Robinson"})
    with pytest.raises(MapError, match="choose none"):
        made.set_all({"map.projection": "Robinson", "map.continent": "Europe",
                      "map.ocean": "purple"})
    assert json.dumps(made.settings) == before and made._area is None


def test_new_data_in_a_template_is_joined_and_styled_as_the_old(store):
    made = _beetles(store)
    made.apply_preset(presets.BUILT_IN_PRESET)
    old = made.dataset()
    made.clear_data()
    new, notes = made.add_file(ORCHIDS)
    assert not notes
    assert (new.group_by, new.color_by) == (old.group_by, old.color_by)
    assert "Ophrys apifera" in made.values(new, new.group_by)


def test_a_preset_saved_as_standard_is_the_one_used(store):
    assert cli.preset_names() == ["Standard"]
    presets.delete_built_in()
    assert cli.preset_names() == []
    made = _beetles(store)
    made.set("map.ocean", "blue")
    presets.save_preset(
        presets.preset_path("Standard"), "Standard",
        presets.settings_from_state(made.state(), made.dataset()))
    assert cli.preset_names() == ["Standard"]
    other = _beetles(store)
    other.apply_preset("standard")
    assert other.get("map.ocean") == "blue"


def test_a_save_that_fails_keeps_the_old_file(store, tmp_path, monkeypatch):
    made = _beetles(store)
    path = made.save(tmp_path / "a.png")
    before = path.read_bytes()

    def half(to, **_kwargs):
        Path(to).write_bytes(b"half")
        raise ValueError("Image size exceeds the limit")

    monkeypatch.setattr(made.draw(), "save_image", half)
    with pytest.raises(MapError, match="exceeds the limit"):
        made.save(path, overwrite=True)
    assert path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["a.png"]


def test_points_off_the_map_are_counted(store):
    made = _beetles(store)
    assert not made.notes()
    made.set_area("Europe")
    assert "50 of 50 points are outside" in " ".join(made.notes())
    made.set("map.projection", "Lambert: N. America")
    made.set_area("World")
    assert "beyond what this projection shows" in " ".join(made.notes())


@pytest.mark.parametrize("projection", ["Equirectangular", "Robinson",
                                        "Mollweide", "Winkel Tripel"])
def test_points_on_the_worlds_edge_are_on_the_map(store, projection):
    made = MapDocument(store)
    made.add_points("Edge", [(0, 180, "E"), (0, -180, "W")])
    made.set("map.projection", projection)
    made.set_area("World")
    assert not made.notes()


def test_an_area_may_start_with_a_minus(store, tmp_path):
    # Python 3.12 and older take "-80,..." for an option.
    given = ["render", BEETLES, "--area", "-80,-40,-30,10", "-o", "a.png"]
    assert cli._joined_area(given) == [
        "render", BEETLES, "--area=-80,-40,-30,10", "-o", "a.png"]
    for left_out in (["--area"], ["--area", "-o", "a.png"],
                     ["--area", "--overwrite"], ["--area", "Europe"]):
        assert cli._joined_area(left_out) == left_out
    assert cli.main(["render", BEETLES, "--area", "-80,-40,-30,10",
                     "-o", str(tmp_path / "a.png"), "-q"]) == 0


def test_points_all_around_the_world_have_an_area(store, tmp_path):
    data = tmp_path / "d.csv"
    data.write_text("who,lon,lat\n" + "".join(
        f"A,{lon},5\n" for lon in range(-170, 180, 20) if lon != 10),
        encoding="utf-8")
    made = MapDocument(store)
    made.add_file(data)
    made.set_area(made.data_area())
    assert not made.notes()


def test_only_the_rows_asked_for(store):
    made = MapDocument(store)
    entry, _notes = made.add_file(BEETLES, where={"Genus": "Eleusis"})
    assert made.values(entry, "Genus") == ["Eleusis"]
    with pytest.raises(MapError):
        made.add_file(BEETLES, where={"Genus": "Nothing"})


def test_coordinates_found_only_by_their_place_are_pointed_out(store,
                                                               tmp_path):
    data = tmp_path / "d.csv"
    data.write_text("who,first,second\nA,10,20\n", encoding="utf-8")
    made = MapDocument(store)
    _entry, notes = made.add_file(data)
    assert "took first for the longitude" in " ".join(notes)
    _entry, notes = made.add_file(data, longitude="second", latitude="first")
    assert not notes


# -------------------------------------------------------- the command line

def _run(*args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "pymappr", *args],
                          cwd=REPO_ROOT, capture_output=True, text=True,
                          encoding="utf-8", timeout=120)


def test_the_command_line_never_loads_tk(tmp_path):
    code = ("import sys; from pymappr.headless import cli, mcp_server; "
            "print([m for m in sys.modules if 'tkinter' in m.lower()])")
    done = subprocess.run([sys.executable, "-c", code], cwd=REPO_ROOT,
                          capture_output=True, text=True, timeout=120)
    assert done.stdout.strip() == "[]", done.stderr


def test_version_comes_from_the_command_line():
    done = _run("--version")
    assert (done.returncode, done.stdout.strip()) == (
        0, f"PyMappr {__version__}")


@pytest.mark.parametrize("argv, window", [
    ([], True), (["-psn_0_12345"], True), (["render"], False),
    (["mcp"], False), (["--help"], False)])
def test_only_a_command_keeps_the_window_shut(monkeypatch, argv, window):
    from pymappr import __main__

    monkeypatch.setattr(sys, "argv", ["pymappr", *argv])
    monkeypatch.setattr(app_module, "main", lambda: "window")
    monkeypatch.setattr(cli, "main", lambda: "command")
    assert __main__.main() == ("window" if window else "command")


def test_every_command_is_one_that_starts_the_command_line():
    from pymappr.__main__ import COMMANDS

    actions = cli._parser()._subparsers._group_actions
    assert set(COMMANDS) == set(actions[0].choices)


def test_render_makes_every_file_and_replaces_none(store, tmp_path, capsys):
    paths = [tmp_path / name for name in ("a.png", "a.svg", "a.py", "a.R",
                                          "a.pymappr")]
    argv = ["render", BEETLES, "--preset", "standard", "--dpi", "72"]
    for path in paths:
        argv += ["-o", str(path)]
    assert cli.main(argv) == 0
    assert all(path.stat().st_size for path in paths)
    before = paths[0].read_bytes()
    other = tmp_path / "new.png"
    assert cli.main(["render", BEETLES, "-o", str(other), "-o",
                     str(paths[0])]) == 2
    assert "--overwrite" in capsys.readouterr().err
    assert paths[0].read_bytes() == before and not other.exists()


def test_batch_makes_one_map_for_each_value(store, tmp_path):
    assert cli.main(["batch", BEETLES, "--by", "genus", "--same-area",
                     "--dpi", "50", "--out-dir", str(tmp_path)]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "Eleusis.png", "Plociopterus.png", "Xanthopygus.png"]


def test_an_area_left_out_does_not_take_the_next_option(tmp_path, capsys):
    with pytest.raises(SystemExit):
        cli.main(["render", BEETLES, "-o", str(tmp_path / "a.png"),
                  "--area", "--overwrite"])
    assert "--area: expected one argument" in capsys.readouterr().err


def test_batch_by_a_combined_column(store, tmp_path):
    data = tmp_path / "d.csv"
    data.write_text("Genus,Species,lon,lat\nA,x,1,2\n A ,x ,2,3\nA,y,3,4\n"
                    "B,,4,5\n", encoding="utf-8")
    out = tmp_path / "out"
    assert cli.main(["batch", str(data), "--combine", "Genus,Species", "--by",
                     "genus species", "--format", "pymappr", "--out-dir",
                     str(out)]) == 0
    points = {path.stem: len(MapDocument.open(path, store).dataset().dataset)
              for path in out.iterdir()}
    assert points == {"A x": 2, "A y": 1, "B": 1}


def test_where_takes_the_combined_column(store):
    made = MapDocument(store)
    entry, _notes = made.add_file(
        BEETLES, combine=["genus", "species"],
        where={"Genus Species": "Eleusis andina"})
    assert set(made.values(entry, "Genus Species")) == {"Eleusis andina"}
    with pytest.raises(MapError, match="no column called 'nope'"):
        made.add_file(BEETLES, combine=["Genus", "Species"],
                      where={"nope": "x"})


def test_batch_goes_on_after_a_file_it_cannot_use(store, tmp_path, capsys):
    bad = tmp_path / "bad.csv"
    bad.write_text("a,b\nx,y\n", encoding="utf-8")
    out = tmp_path / "out"
    assert cli.main(["batch", str(bad), ORCHIDS, "--dpi", "50", "--out-dir",
                     str(out)]) == 1
    assert [p.name for p in out.iterdir()] == ["europe_orchids.png"]
    assert "bad: " in capsys.readouterr().err


def test_batch_gives_every_map_a_name_of_its_own(store, tmp_path, capsys):
    data = tmp_path / "d.csv"
    data.write_text("kind,lon,lat\nA/b,1,2\na/B,3,4\nA_b (2),5,6\n,7,8\n",
                    encoding="utf-8")
    out = tmp_path / "out"
    assert cli.main(["batch", str(data), "--by", "kind", "--dpi", "50",
                     "--out-dir", str(out)]) == 0
    assert len({p.name.casefold() for p in out.iterdir()}) == 3
    assert "1 rows have no kind" in capsys.readouterr().err


def test_batch_by_goes_on_and_never_makes_nothing_in_silence(
        store, tmp_path, capsys):
    empty, blank = tmp_path / "empty.csv", tmp_path / "blank.csv"
    empty.write_text("", encoding="utf-8")
    blank.write_text("Genus,lon,lat\n,1,2\n", encoding="utf-8")
    out = tmp_path / "out"
    assert cli.main(["batch", str(empty), str(blank), ORCHIDS, "--by",
                     "Genus", "--dpi", "50", "--out-dir", str(out)]) == 1
    assert len(list(out.iterdir())) == 4
    said = capsys.readouterr().err
    assert "empty.csv: " in said and "blank in every row" in said


@pytest.mark.parametrize("option", [
    ["--where", "Genus=Eleusis"], ["--sheet", "x"], ["--lon", "x"],
    ["--no-headers"]])
def test_data_options_need_data(store, tmp_path, capsys, option):
    project = str(_beetles(store).save(tmp_path / "a.pymappr"))
    out = tmp_path / "a.png"
    assert cli.main(["render", project, "-o", str(out), *option]) == 2
    assert option[0] in capsys.readouterr().err and not out.exists()


def test_the_same_output_twice_is_refused(store, tmp_path):
    out = tmp_path / "a.png"
    assert cli.main(["render", BEETLES, "-o", str(out), "-o",
                     str(tmp_path / "." / "a.png")]) == 2
    assert not out.exists()


def test_inspect_and_options_can_be_read_by_programs(capsys):
    assert cli.main(["inspect", BEETLES, "--json"]) == 0
    found = json.loads(capsys.readouterr().out)
    assert found["usable_rows"] == 50 and found["longitude"] == "Longitude"
    assert cli.main(["options", "ocean", "--json"]) == 0
    assert "map.ocean" in [s["name"]
                           for s in json.loads(capsys.readouterr().out)]


# ---------------------------------------------------------- the MCP server

def _ask(server, method, params=None, number=1) -> dict:
    reply = server.answer(json.dumps({
        "jsonrpc": "2.0", "id": number, "method": method,
        **({"params": params} if params is not None else {})}))
    assert reply["jsonrpc"] == "2.0" and reply["id"] == number
    return reply


def _use(server, tool, **arguments) -> dict:
    return _ask(server, "tools/call",
                {"name": tool, "arguments": arguments})["result"]


def _modern(version="2026-07-28", **params) -> dict:
    return {**params, "_meta": {
        "io.modelcontextprotocol/protocolVersion": version,
        "io.modelcontextprotocol/clientCapabilities": {}}}


@pytest.mark.parametrize("asked, given", [
    ("2025-06-18", "2025-06-18"), ("2024-11-05", "2024-11-05"),
    ("1999-01-01", "2025-11-25")])
def test_the_handshake_settles_on_a_version_both_know(store, asked, given):
    server = mcp_server.Server(store)
    result = _ask(server, "initialize", {
        "protocolVersion": asked, "capabilities": {},
        "clientInfo": {"name": "t", "version": "0"}})["result"]
    assert result["protocolVersion"] == given
    assert result["serverInfo"]["version"] == __version__
    assert server.answer('{"jsonrpc":"2.0",'
                         '"method":"notifications/initialized"}') is None
    assert _ask(server, "ping")["result"] == {}


def test_the_protocol_without_a_handshake(store):
    server = mcp_server.Server(store)
    found = _ask(server, "server/discover", _modern())["result"]
    assert found["resultType"] == "complete"
    assert "2026-07-28" in found["supportedVersions"]
    listed = _ask(server, "tools/list", _modern())["result"]
    assert listed["ttlMs"] and listed["cacheScope"]
    old = _ask(server, "tools/list", _modern("1999-01-01"))["error"]
    assert old["code"] == -32022
    assert "2026-07-28" in old["data"]["supported"]
    assert _ask(server, "server/discover")["error"]["code"] == -32602
    assert _ask(server, "ping", _modern())["error"]["code"] == -32601


@pytest.mark.parametrize("line, code", [
    ("{oops", -32700), ("[]", -32600), ('{"id":1,"method":"ping"}', -32600),
    ('{"jsonrpc":"2.0","id":null,"method":"ping"}', -32600),
    ('{"jsonrpc":"2.0","id":1,"method":"nope"}', -32601),
    ('{"jsonrpc":"2.0","id":1,"method":"ping","params":[1]}', -32602),
    ('{"jsonrpc":"2.0","id":1,"method":"tools/call",'
     '"params":{"name":"nope"}}', -32602)])
def test_requests_that_cannot_be_answered(store, line, code):
    assert mcp_server.Server(store).answer(line)["error"]["code"] == code


def test_an_agent_makes_a_map(store, tmp_path):
    server = mcp_server.Server(store)
    assert not _use(server, "add_data", path=BEETLES,
                    combine_columns=["Genus", "Species"])["isError"]
    assert not _use(server, "apply_preset", preset="Standard")["isError"]
    assert not _use(server, "add_points", name="Type locality", points=[
        {"latitude": -10, "longitude": "60 30 W"}], color="red",
        marker="Star")["isError"]
    text, image = _use(server, "render_map", width=600)["content"]
    assert image["mimeType"] == "image/png"
    assert _pixels(io.BytesIO(base64.b64decode(image["data"]))
                   ).shape[1] == 600
    path = tmp_path / "m.pymappr"
    assert not _use(server, "save_map", paths=[str(path)])["isError"]
    again = _use(server, "save_map", paths=[str(path)])
    assert again["isError"] and "already there" in again["content"][0]["text"]
    described = json.loads(_use(server, "new_map", project=str(path))
                           ["content"][0]["text"])
    assert [d["points"] for d in described["datasets"]] == [50, 1]


@pytest.mark.parametrize("tool, arguments, says", [
    ("add_data", {}, "path is missing"),
    ("add_data", {"path": "/no/such.csv"}, "no such file"),
    ("add_data", {"path": 3}, "path has to be string"),
    ("set_area", {"area": {"west": 1}}, "south"),
    ("set_area", {"area": "Atlantis"}, "Atlantis"),
    ("change_settings", {"settings": {}}, "empty"),
    ("render_map", {"width": 1}, "200 to 3000"),
    ("new_map", {"projct": "a"}, "there is no projct")])
def test_a_mistake_is_explained_and_changes_nothing(store, tool, arguments,
                                                    says):
    server = mcp_server.Server(store)
    before = json.dumps(server.tools.map.settings)
    reply = _use(server, tool, **arguments)
    assert reply["isError"] and says in reply["content"][0]["text"]
    assert json.dumps(server.tools.map.settings) == before
    assert not server.tools.map.entries


def test_a_call_that_fails_half_way_is_undone(store, tmp_path):
    server = mcp_server.Server(store)
    _use(server, "add_data", path=BEETLES)
    before = _use(server, "get_map")
    first, second = tmp_path / "a.png", tmp_path / "b.exe"
    for tool, arguments in [
            ("style_data", {"color_by": "Species", "vary_symbols": True,
                            "legend_rows": [{"value": "Eleusis",
                                             "label": "E."},
                                            {"value": "nope"}]}),
            ("change_settings", {"settings": {"map.continent": "Europe",
                                              "map.ocean": "purple"}}),
            ("add_data", {"path": ORCHIDS, "group_by": "nope"}),
            ("save_map", {"paths": [str(first), str(second)], "dpi": 50})]:
        reply = _use(server, tool, **arguments)
        assert reply["isError"], tool
        assert _use(server, "get_map") == before, tool
    assert first.exists() and str(first) in reply["content"][0]["text"]


def test_points_with_decimal_commas_go_where_they_say(store):
    server = mcp_server.Server(store)
    assert not _use(server, "add_points", name="P", points=[
        {"latitude": "35,5", "longitude": "-80,2", "label": "a; b, c"}]
        )["isError"]
    entry = server.tools.map.dataset()
    assert entry.dataset.frame[["lat", "lon"]].values.tolist() == [
        [35.5, -80.2]]


def test_data_added_later_is_on_the_map(store):
    server = mcp_server.Server(store)
    _use(server, "add_data", path=BEETLES)
    _use(server, "set_area", area="South America")
    said = _use(server, "add_data", path=ORCHIDS)["content"][0]["text"]
    assert "outside" not in said
    said = _use(server, "set_area", area="Europe")["content"][0]["text"]
    assert "outside the area shown" in said


@pytest.mark.parametrize("line", [
    '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":'
    '"inspect_data","arguments":{"path":"/no/\\ud83d.csv"}}}',
    "[" * 200_000])
def test_nothing_sent_stops_the_server(line):
    ping = '{"jsonrpc":"2.0","id":2,"method":"ping"}'
    done = subprocess.run([sys.executable, "-m", "pymappr", "mcp"],
                          input=f"{line}\n{ping}\n", cwd=REPO_ROOT,
                          capture_output=True, text=True, encoding="utf-8",
                          timeout=120)
    replies = [json.loads(text) for text in done.stdout.splitlines()]
    assert len(replies) == 2 and replies[1] == {
        "jsonrpc": "2.0", "id": 2, "result": {}}


def test_a_batch_of_requests_is_answered_together(store):
    server = mcp_server.Server(store)
    replies = server.answer('[{"jsonrpc":"2.0","id":1,"method":"ping"},'
                            '{"jsonrpc":"2.0","method":"x"},'
                            '{"jsonrpc":"2.0","id":2,"method":"ping"}]')
    assert [reply["id"] for reply in replies] == [1, 2]


def test_data_that_cannot_be_styled_as_asked_is_not_left_on_the_map(store):
    server = mcp_server.Server(store)
    assert _use(server, "add_data", path=BEETLES, group_by="nope")["isError"]
    assert not server.tools.map.entries


def test_the_server_speaks_only_the_protocol_on_stdout():
    asked = "\n".join(json.dumps(m) for m in [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-11-25"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": "two", "method": "tools/list"}]) + "\n"
    done = subprocess.run([sys.executable, "-m", "pymappr", "mcp"],
                          input=asked, cwd=REPO_ROOT, capture_output=True,
                          text=True, encoding="utf-8", timeout=120)
    replies = [json.loads(line) for line in done.stdout.splitlines()]
    assert [r["id"] for r in replies] == [1, "two"]
    assert done.returncode == 0


@pytest.mark.parametrize("name", ["none", "None", "false", False])
def test_none_turns_off_a_setting_that_has_off(store, name):
    made = MapDocument(store)
    made.set_all({"map.graticule": "10"})
    made.set_all({"map.graticule": name})
    assert made.settings["map"]["graticule"] == "Off"


# --------------------------------------------------- clicking on a point

def _click(app, lon, lat, slip=0):
    """Press and let go over a place, *slip* pixels apart."""
    ax, canvas = app.renderer.ax, app.canvas
    x, y = ax.transData.transform(app.renderer.proj.forward(lon, lat))
    for name, dx in (("button_press_event", 0), ("button_release_event",
                                                 slip)):
        event = MouseEvent(name, canvas, x + dx, y, button=1)
        canvas.callbacks.process(name, event)


def test_a_click_on_a_point_shows_its_record(app, tmp_path, monkeypatch):
    path = tmp_path / "sites.csv"
    path.write_text("Species,Site,lon,lat\nA,one,-20.123456789,10\n\n"
                    "B,two,30,-10\nA,three,60,20\nB,top,60,20\n",
                    encoding="utf-8")
    shown = []
    monkeypatch.setattr(datasets.messagebox, "showinfo",
                        lambda _title, text, **_k: shown.append(text))
    monkeypatch.setattr(app, "entries", [projects.DatasetEntry(
        dataset=load_csv(str(path)), name="sites", group_by="Species")])
    monkeypatch.setattr(app, "active", 0)
    app.renderer.set_extent("World")
    app._sync_dataset_ui()
    app._push_points()
    _click(app, -20.123456789, 10)
    assert shown.pop() == ("sites\nRow 2 of the file\n\nSpecies: A\n"
                           "Site: one\nLongitude: -20.12345679\n"
                           "Latitude: 10")
    _click(app, 30, -10)
    assert "Row 4" in shown.pop()
    # The one on top, and one dialog, not one for each.
    _click(app, 60, 20)
    assert "Site: top" in shown.pop() and not shown
    # Not at sea, not after a drag, not with a tool in hand.
    _click(app, -60, -30)
    _click(app, 30, -10, slip=12)
    app.toolbar.zoom()
    _click(app, 30, -10)
    app.toolbar.zoom()
    assert not shown


def test_a_point_changed_in_place_shows_its_new_record(app, tmp_path,
                                                       monkeypatch):
    """Points at the same places in the same style are not drawn again, so
    the record must not be remembered with the drawing."""
    shown = []
    monkeypatch.setattr(datasets.messagebox, "showinfo",
                        lambda _title, text, **_k: shown.append(text))
    monkeypatch.setattr(app, "active", 0)
    for note in ("before", "after"):
        path = tmp_path / f"{note}.csv"
        path.write_text(f"Note,lon,lat\n{note},5,5\n", encoding="utf-8")
        monkeypatch.setattr(app, "entries", [projects.DatasetEntry(
            dataset=load_csv(str(path)), name=note)])
        app._sync_dataset_ui()
        app._push_points()
        _click(app, 5, 5)
        assert f"Note: {note}" in shown.pop()


def test_a_click_takes_the_point_under_it_not_a_close_neighbour(
        app, tmp_path, monkeypatch):
    """Their markers touch without covering each other's centre; matplotlib
    counts both as hit."""
    app.renderer.set_extent("World")
    ax = app.renderer.ax
    inverse = ax.transData.inverted()
    x, y = ax.transData.transform(app.renderer.proj.forward(0, 0))
    path = tmp_path / "close.csv"
    lines = ["Site,lon,lat"]
    for name, dx in (("left", 0), ("right", 7), ("far", 40), ("over", 41)):
        lon, lat = app.renderer.proj.inverse(*inverse.transform((x + dx, y)))
        lines.append(f"{name},{float(lon)},{float(lat)}")
    path.write_text("\n".join(lines), encoding="utf-8")
    monkeypatch.setattr(app, "active", 0)
    for group_by in ("", "Site"):
        monkeypatch.setattr(app, "entries", [projects.DatasetEntry(
            dataset=load_csv(str(path)), name="close", group_by=group_by)])
        app._push_points()
        for dx, wanted in ((0, 1), (7, 2), (40, 4)):
            event = MouseEvent("button_release_event", app.canvas, x + dx, y)
            group, row = app.renderer._point_under(event)
            assert app._drawn_rows[group][1][row] == wanted - 1


def test_a_project_keeps_the_rows_of_the_file(store, tmp_path):
    path = tmp_path / "a.csv"
    path.write_text("Site,lon,lat\nA,1,2\n\nB,3,4\n", encoding="utf-8")
    entry = projects.DatasetEntry(dataset=load_csv(str(path)), name="a")
    saved = json.loads(json.dumps(projects.entry_to_dict(entry)))
    assert projects.entry_from_dict(saved).dataset.source_rows == [2, 4]
    del saved["source_rows"]                            # an older project
    assert projects.entry_from_dict(saved).dataset.source_rows == []


def test_a_project_with_the_marine_ecoregions_opens_without_them(
        app, store, tmp_path):
    """The layer was taken out in 2.0.0."""
    project = MapDocument(store).save(tmp_path / "old.pymappr")
    saved = json.loads(Path(project).read_text("utf-8"))
    fills = saved["state"]["map"]["fills"]
    del fills["marine_provinces"]
    fills.update(marine_ecoregions=True, land=True)
    Path(project).write_text(json.dumps(saved), "utf-8")

    document = MapDocument.open(project, store)
    assert not document.notes()
    assert "marine" not in document.code("Python")
    app._apply_state(saved["state"])
    try:
        for state in (document.state(), app._collect_state()):
            fills = state["map"]["fills"]
            assert fills["land"] and not fills["marine_provinces"]
            assert "marine_ecoregions" not in fills
    finally:
        app._apply_state(app._default_state)
