"""Checks that run MiniMappr's scripts, through Node (tests/run_minimappr.js).

Skipped where Node is not installed. Where PyMappr is there too, its own
reading of the same input is the expected answer.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

# Puts PyMappr on the path when there is one.
from test_minimappr import PYMAPPR  # noqa: F401

RUNNER = Path(__file__).with_name("run_minimappr.js")
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node not found")

# Imports a table, then styles the dataset it made with `setup`.
ADD = """
function add(csv, setup){
  const parsed=parseDelimited(csv);
  addFromMapping(parsed, guessMapping(parsed), "Data");
  const ds=selectedDataset(); setup(ds); syncStylePanel(); renderNow();
  return ds;
}
function legend(){
  return layers.legend.children.flatMap(g=>g.children)
    .filter(n=>n.tagName==="TEXT").map(n=>n.textContent);
}
// One kind of control from every row of the style panel, however it is laid out.
function rowInputs(type){
  const all=n=>[n, ...n.children.flatMap(all)];
  return all(element("groupList")).filter(n=>n.tagName==="INPUT" && n.type===type);
}
function centre(){
  const [[x0,y0],[x1,y1]]=frameRect;
  return currentProjection.invert([(x0+x1)/2, (y0+y1)/2]);
}
"""


def run(source: str, args=None, **request):
    """The value of *source*, evaluated in the started app's scope. *args* is
    there as ``args``; other keywords are run_minimappr.js's."""
    request["source"] = (f"{ADD}\nconst args={json.dumps(args)};\n"
                         f"(()=>{{{source}}})()")
    done = subprocess.run([NODE, str(RUNNER)], input=json.dumps(request),
                          capture_output=True, text=True, encoding="utf-8",
                          timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


# ------------------------------------------------------------- reading tables

def test_app_starts():
    assert run("return [opts.projection, layers.base.children.length]") == [
        "Equirectangular", 4]


@pytest.mark.parametrize("sample", ["beetles", "orchids", "seabirds"])
def test_samples_import(sample):
    kept, skipped = run("""
      const p=parseDelimited(SAMPLES[args].text);
      const r=pointsFromMapping(p, guessMapping(p));
      return [r.points.length, r.skipped];""", sample)
    assert kept > 0 and skipped == []


def _table(text):
    return run("const p=parseDelimited(args); return [p.columns, "
               "p.rows.map(r=>p.columns.map(c=>r[c])), p.lines]", text)


def test_seconds_mark_does_not_open_a_quoted_field():
    columns, rows, _ = _table(
        'Name,Lat,Lon\nA,40°26\'46"N,79°58\'56"W\n"B, ""b""",1,2')
    assert columns == ["Name", "Lat", "Lon"]
    assert rows == [["A", "40°26'46\"N", "79°58'56\"W"], ['B, "b"', "1", "2"]]


@pytest.mark.parametrize("text, columns", [
    ("\n\nName;Lat;Lon\nA;1;2", ["Name", "Lat", "Lon"]),
    ("Name\tLat, Lon\tY\tZ", ["Name", "Lat, Lon", "Y", "Z"]),
    ("A;12,5;45,2", ["A", "12,5", "45,2"]),
    ("A\t12,5\t45,2", ["A", "12,5", "45,2"]),
    ("One\nx", ["One"]),
    ('"Site ""a, b, c, d""";Lat;Lon', ['Site "a, b, c, d"', "Lat", "Lon"]),
])
def test_delimiter(text, columns):
    assert _table(text)[0] == columns


@pytest.mark.parametrize("end", ["\n", "\r\n", "\r"])
def test_line_endings_and_row_numbers(end):
    text = end.join(["Name,Lat,Lon", "A,1,2", "", '"B', 'b",3,4', "C,x,6"])
    columns, rows, lines = _table(text)
    assert [r[1] for r in rows] == ["1", "3", "x"]
    assert lines == [2, 4, 6]
    skipped = run("const p=parseDelimited(args); "
                  "return pointsFromMapping(p, guessMapping(p)).skipped", text)
    assert len(skipped) == 1 and skipped[0].startswith("row 6: ")


def test_pasted_table_keeps_a_blank_first_header():
    # Row names under an empty corner cell, as R and Excel copy them.
    assert run("""
      element("pText").value="\\tLat\\tLon\\nA\\t1\\t2\\n"; element("pOk").click();
      return [pendingParsed.columns, pendingParsed.rows[0].Lat];
    """) == [["Column 1", "Lat", "Lon"], "1"]


@pytest.mark.parametrize("codec", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
def test_file_encodings(codec):
    text = "Name,Lat,Lon\nCafé,40°N,3°W"
    data = list(text.encode(codec))
    got = run("return parseDelimited(decodeText(new Uint8Array(args).buffer))"
              ".rows[0]", data)
    assert got == {"Name": "Café", "Lat": "40°N", "Lon": "3°W"}


def test_a_bad_byte_does_not_make_utf8_windows_1252():
    data = list("Café Zoë São".encode() + b"\xff")
    assert run("return decodeText(new Uint8Array(args).buffer)",
               data) == "Café Zoë São\ufffd"


def test_edited_table_keeps_its_number_headers():
    # Two columns named like numbers look like data; a new table is guessed,
    # but one opened for editing brings its header along.
    assert run("""
      const p=parseDelimited("Lat,Lon,2019,2020\\n1,2,3,4", true);
      addFromMapping(p, guessMapping(p), "Counts");
      element("btnEdit").click(); element("pOk").click();
      return [pendingParsed.headers, pendingParsed.columns];
    """) == [True, ["Lat", "Lon", "2019", "2020"]]


def test_edited_table_keeps_delimiters_inside_its_headers():
    assert run("""
      const p=parseDelimited('"Site; plot; no",Lat,Lon\\nA,1,2');
      addFromMapping(p, guessMapping(p), "Sites");
      element("btnEdit").click(); element("pOk").click();
      return pendingParsed.columns;
    """) == ["Site; plot; no", "Lat", "Lon"]


# -------------------------------------------------------- the same as PyMappr

COORDINATES = [
    "45.5", "-45,5", "+12", " 7. ", ".5", "1e1", "", "abc", "45.30.15",
    "91", "181", "-180", "40°26'46\"N", "79°58'56\"W", "N 40 26 46",
    "45 30 15 S", "45 30 15s", "45d30m15s", "-122d30m15s", "122:30:15",
    "12 60 0", "-5 N", "5 E", "\u221245.3", "\u201345.3",
    "40\u00b026\u201946\u201dN", "40\u00ba26\u203246\u2033S", "40 deg 26 min",
    "45,30,15", "S45.5", "1 2 3 4", "0 W", "12\u00b0 30.5' W",
]


@pytest.mark.parametrize("kind", ["latitude", "longitude"])
def test_coordinates_read_as_pymappr_reads_them(kind):
    from pymappr.files.coords import CoordinateError, parse_coordinate

    def expected(text):
        try:
            return parse_coordinate(text, kind)
        except CoordinateError:
            return None

    got = run("return args[0].map(t=>{ try{ return parseCoordinate(t, args[1]); }"
              " catch(e){ return null; } })", [COORDINATES, kind])
    for text, value in zip(COORDINATES, got):
        assert value == pytest.approx(expected(text), abs=1e-12), text


MANUAL_LINES = [
    "38, -100", "38, -100, Site A", "38; -100; Site A", "38\t-100",
    "45,5; -120,3", "45,5; -120,3; Site, B", "38, -100; Site A",
    "45,120; 1", "38", "x, y", "38,,-100", "40\u00b026'46\"N, 79\u00b058'56\"W",
]


@pytest.mark.parametrize("order", ["latlon", "lonlat"])
def test_typed_points_read_as_pymappr_reads_them(order):
    from pymappr.files.data_loader import build_manual_dataset

    def expected(line):
        frame = build_manual_dataset(
            "Set", line, "lat,lon" if order == "latlon" else "lon,lat").frame
        if not len(frame):
            return None
        row = frame.iloc[0]
        return [row["lon"], row["lat"],
                row["name2"] if "name2" in frame.columns else None]

    got = run("""return args[0].map(t=>{
      const p=parseManualLines(t, args[1], "Set").points[0];
      return p ? [p.lon, p.lat, p.label] : null; })""", [MANUAL_LINES, order])
    for line, value in zip(MANUAL_LINES, got):
        assert value == expected(line), line


@pytest.mark.parametrize("columns", [
    ["Name", "Lat", "Lon"], ["Latin name", "Lat_dd", "Long_dd"],
    ["Longdec", "Latdec", "Taxon"], ["Family", "Locality", "Taxon"],
    ["decimalLongitude", "decimalLatitude"], ["Colony", "y", "x"],
])
def test_columns_guessed_as_pymappr_guesses_them(columns):
    import pandas as pd
    from pymappr.files.data_loader import guess_mapping

    mapping = guess_mapping(pd.DataFrame([["1"] * len(columns)],
                                         columns=columns))
    got = run("const m=guessMapping(parseDelimited(args)); "
              "const of=r=>Object.keys(m).find(c=>m[c]===r); "
              "return [of('lon'), of('lat')]",
              ",".join(columns) + "\n" + ",".join("1" * len(columns)))
    assert got == [mapping.longitude, mapping.latitude]


SPECIES = [("Aus", "b"), ("Aus", "a"), ("Bus", "c"), ("Cus", "d"),
           ("Dus", "e"), ("Dus", "f"), ("Aus", "b")]


@pytest.mark.parametrize("palette", ["Default", "Black & white"])
@pytest.mark.parametrize("hierarchy", ["auto", "always", "never"])
def test_attribute_styles_match_pymappr(palette, hierarchy):
    # Black & white has fewer shades than there are genera here, so two share
    # one and their species must still differ in shape.
    import pandas as pd
    from pymappr.styling.styles import (PALETTES, attribute_style_maps,
                                        marker_load)

    frame = pd.DataFrame(SPECIES, columns=["name1", "name2"])
    colors, markers = attribute_style_maps(frame, "name1", "name2", hierarchy,
                                           palette=PALETTES[palette])
    load = marker_load(frame, "name1", "name2", hierarchy, PALETTES[palette])
    got = run("""
      opts.palette=args.palette; opts.legHierarchy=args.hierarchy;
      const rows=args.rows.map(([G,S])=>({lon:0, lat:0, _attr:{G,S}}));
      const nested=resolveNesting(rows,"G","S",args.hierarchy);
      const m=attributeStyleMaps(rows,"G","S",nested,nested?ownerMap(rows,"S","G"):null);
      return [[...m.colorMap], [...m.symbolMap], markerLoad(rows,"G","S",args.hierarchy)];
    """, {"palette": palette, "hierarchy": hierarchy, "rows": SPECIES})
    assert got == [[list(i) for i in colors.items()],
                   [list(i) for i in markers.items()], load]


# --------------------------------------------------------- styles and legend

def test_group_mode_shapes_differ_within_a_shared_shade():
    styles = run("""
      opts.palette="Black & white";
      const ds=add("Genus,Species,Lat,Lon\\nA,a,1,2\\nB,b,3,4\\nC,c,5,6\\nD,d,7,8",
        ds=>{ ds.groupBy="Species"; ds.colorBy="Genus"; });
      return resolveGroups(ds).groups.map(g=>g.style.color+g.style.marker);""")
    assert len(set(styles)) == 4


def test_number_values_keep_the_order_of_the_data():
    assert run("""
      add("Year,Lat,Lon\\n2020,1,2\\n2019,3,4\\n2021,5,6", ds=>{ ds.symbolBy="Year"; });
      return legend();""") == ["Year", "2020", "2019", "2021"]


def test_values_named_like_object_members():
    assert run("""
      const ds=add("Genus,Species,Lat,Lon\\nA,constructor,1,2\\nA,toString,3,4\\nB,x,5,6",
        ds=>{ ds.colorBy="Genus"; ds.symbolBy="Species"; });
      const res=resolveGroups(ds);
      return [res.nested, res.groups.map(g=>g.style.marker)];
    """) == [True, ["Circle", "Square", "Circle"]]


def test_heading_colour_reaches_its_points_and_rows():
    points, rows = run("""
      const ds=add("Genus,Species,Lat,Lon\\nA,a,1,2\\nA,b,3,4\\nB,c,5,6", ds=>{
        ds.colorBy="Genus"; ds.symbolBy="Species";
        setOverride(ds, rowKey("color","A"), {color:"#123456"});
        setOverride(ds, rowKey("pair","A","b"), {color:"#654321"}); });
      return [resolveGroups(ds).groups.map(g=>g.style.color),
              legendItems([], [{ds, res:resolveGroups(ds)}])[0].rows.map(r=>r.style.color)];""")
    assert points[:2] == ["#123456", "#654321"]
    assert rows[:3] == ["#123456", "#123456", "#654321"]


def test_blank_group_takes_the_blank_values_text():
    assert run("""
      opts.legBlankLabel="unknown";
      add("Genus,Lat,Lon\\nA,1,2\\n,3,4", ()=>{}); return legend();
    """) == ["Genus", "A", "unknown"]


@pytest.mark.parametrize("control, value", [("colorBy", "Genus"),
                                            ("legHierarchy", "never")])
def test_style_rows_follow_a_change_of_columns(control, value):
    # The rows carry the keys their edits are stored under.
    setting, shown, expected = run("""
      const ds=add("Genus,Species,Lat,Lon\\nA,a,1,2\\nB,b,3,4", ds=>{
        ds.symbolBy="Species"; if(args[0]!=="colorBy") ds.colorBy="Genus"; });
      const node=element(args[0]); node.value=args[1]; node.fire("change");
      return [ds[args[0]] || opts[args[0]], rowInputs("text").map(n=>n.placeholder),
              legendRowsFor(ds).map(r=>r.value)];""", [control, value])
    assert setting == value
    assert shown == expected and len(shown) == 4


def test_heading_colour_shows_in_its_rows_pickers():
    assert run("""
      add("Genus,Species,Lat,Lon\\nA,a,1,2\\nA,b,3,4\\nB,c,5,6", ds=>{
        ds.colorBy="Genus"; ds.symbolBy="Species";
        setOverride(ds, rowKey("pair","A","b"), {color:"#654321"}); });
      const pickers=rowInputs("color");
      pickers[0].value="#123456"; pickers[0].fire("input");
      return pickers.map(p=>p.value);
    """)[:3] == ["#123456", "#123456", "#654321"]


# ----------------------------------------------------------- the map's view

ZOOMED = """
  opts.projection=args; syncOrigin();
  if(!currentProjDef().globe) opts.extent="World";
  renderNow(); zoomAbout(6, 700, 420); renderNow();
"""
FLAT = ["Equirectangular", "Mercator", "Robinson", "Winkel Tripel",
        "Lambert: Africa"]


@pytest.mark.parametrize("projection", FLAT)
def test_a_resize_keeps_the_place_in_the_middle(projection):
    before, after = run(ZOOMED + """
      const was=centre(); resize(620, 540); renderNow(); return [was, centre()];
    """, projection)
    assert after == pytest.approx(before, abs=1e-3)


@pytest.mark.parametrize("key, value", [("centerLat", 50), ("centerLat", 4)])
def test_a_conics_latitude_does_not_pan_a_zoomed_map(key, value):
    # It has no effect on the unzoomed map, so none on the zoomed one.
    before, after = run("""
      opts.projection="Lambert: N. America"; syncOrigin(); renderNow();
      zoomAbout(5, 500, 300); renderNow(); const was=centre();
      opts[args[0]]=args[1]; renderNow(); return [was, centre()];
    """, [key, value])
    assert after == pytest.approx(before, abs=1e-3)


def test_changes_are_saved_while_the_map_has_no_room():
    assert run("""
      clearTimeout(saveTimer); saveTimer=null; resize(300, 20); renderNow();
      return saveTimer!==null;""") is True


def test_a_zoom_restored_in_a_smaller_window_keeps_its_place():
    saved, before = run(ZOOMED + """
      saveState(); return [JSON.parse(localStorage.getItem(STORE_KEY)), centre()];
    """, "Robinson")
    after = run("return centre()", saved=saved, size=[620, 540])
    assert after == pytest.approx(before, abs=1e-3)


def test_a_map_without_a_size_leaves_a_saved_zoom_alone():
    saved, before = run(ZOOMED + """
      saveState(); return [JSON.parse(localStorage.getItem(STORE_KEY)), centre()];
    """, "Robinson")
    after = run("resize(1000, 700); renderNow(); return centre()",
                saved=saved, size=[0, 0])
    assert after == pytest.approx(before, abs=1e-3)


def test_every_projection_draws_every_region():
    # Land spans a fair part of the frame, instead of a dot or nothing.
    small = run("""
      const out=[];
      for(const name in PROJ_DEFS) for(const extent in CONTINENT_EXTENTS){
        opts.projection=name; syncOrigin(); opts.extent=extent; renderNow();
        const [[x0,y0],[x1,y1]]=d3.geoPath(currentProjection).bounds(LAND), [[a,b],[c,d]]=frameRect;
        if(!(Math.max((x1-x0)/(c-a), (y1-y0)/(d-b))>0.4 && currentProjection.scale()>10))
          out.push(name+" / "+extent);
      }
      return out;""")
    assert small == []


@pytest.mark.parametrize("projection", [
    "Robinson", "Mollweide", "Natural Earth", "Winkel Tripel",
    "Globe (Orthographic)", "Lambert Azimuthal (custom)"])
def test_points_are_placed_only_where_the_click_was(projection):
    placed, wrong = run("""
      opts.projection=args; syncOrigin(); renderNow();
      const [[x0,y0],[x1,y1]]=frameRect; let placed=0, wrong=0;
      for(let i=0;i<30;i++) for(let j=0;j<30;j++){
        const x=x0+(x1-x0)*(i+.5)/30, y=y0+(y1-y0)*(j+.5)/30;
        placeAt(x, y);
        const rows=datasets.length ? datasets[0].rows : [];
        if(rows.length===placed) continue;
        placed=rows.length;
        const xy=currentProjection([rows[placed-1].lon, rows[placed-1].lat]);
        if(Math.hypot(xy[0]-x, xy[1]-y)>1) wrong++;
      }
      return [placed, wrong];""", projection)
    assert placed > 300 and wrong == 0
