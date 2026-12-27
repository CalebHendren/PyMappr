"""Code export: the script draws the map the app drew - regional maps cut
open, a narrow map's own margins, a dragged legend, awkward labels."""

import types

import numpy as np
import pytest

from pymappr.export import codegen
from pymappr.geo.projections import get_projection

from codegen_helpers import (assert_parses_as_r, exec_python, make_state,
                             manual_entry, run_r_harness)

REGION = {"projection": "Lambert: Europe"}


def _script(state=None, entries=(), language="Python", **kwargs):
    return codegen.generate_code(state or make_state(), list(entries),
                                 language, **kwargs)


def _axes():
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    fig = Figure(figsize=(6, 4))
    FigureCanvasAgg(fig)
    return fig, fig.add_subplot(111)


# ---------------------------------------------------------- regional maps


@pytest.mark.parametrize("name, lon_0, lat_0", [
    ("Lambert: Europe", "", ""),
    ("Lambert Azimuthal (custom)", "-100", "40")])
def test_python_cuts_a_regional_map_open_like_the_app(name, lon_0, lat_0):
    import geopandas as gpd
    from shapely.geometry import box

    ns = exec_python(_script(make_state(map={
        "projection": name, "proj_lon0": lon_0, "proj_lat0": lat_0})))
    proj = get_projection(name, *(float(v) if v else None
                                  for v in (lon_0, lat_0)))
    assert ns["PROJ"]["cut"] == pytest.approx(proj.cut)
    world = gpd.GeoDataFrame(geometry=[box(-180, -90, 180, 90)],
                             crs="EPSG:4326")
    ours = ns["to_map_crs"](world).geometry.area.sum()
    app = (world.clip(proj.clip_shape()).geometry.segmentize(1.0)
           .to_crs(proj.crs).area.sum())
    assert ours == pytest.approx(app, rel=1e-3)


def test_r_cuts_a_regional_map_open(tmp_path):
    code = _script(make_state(map=REGION), language="R")
    # read_sf needs tibble, which installing sf and ggplot2 no longer brings.
    assert "read_sf(" not in code
    assert_parses_as_r(code)
    run_r_harness(tmp_path, code, """
ring <- cbind(c(-180, 180, 180, -180, -180), c(-90, -90, 90, 90, -90))
world <- sf::st_sf(geometry = sf::st_sfc(sf::st_polygon(list(ring)),
                                         crs = "EPSG:4326"))
drawn <- to_map_crs(world)
stopifnot(all(sf::st_is_valid(sf::st_make_valid(drawn))))
centre <- sf::st_transform(sf::st_sfc(sf::st_point(c(-30, 45)),
                                      crs = "EPSG:4326"), MAP_CRS)
stopifnot(lengths(sf::st_intersects(centre, sf::st_make_valid(drawn))) == 1)
stopifnot(length(wrap_offsets()) == 1)
""")


def test_a_regional_map_is_drawn_once_by_the_script():
    assert exec_python(_script(make_state(map=REGION)))["wrap_offsets"]() == (
        0.0,)
    assert len(exec_python(_script())["wrap_offsets"]()) >= 1


# ----------------------------------------------------- size and the legend


def test_the_scripts_margins_are_the_saved_images():
    state = dict(make_state(), export_margins=(0.12, 0.1, 0.97, 0.95))
    code = _script(state, figure_size=(3.35, 2.6))
    assert "MARGINS = (0.12, 0.1, 0.97, 0.95)" in code
    # Nonsense is ignored rather than written into the script.
    state["export_margins"] = (0.9, 0.1, 0.2, float("nan"))
    margins = next(line for line in _script(
        state, figure_size=(3.35, 2.6)).splitlines()
        if line.startswith("MARGINS = "))
    assert "nan" not in margins and "0.9, 0.1, 0.2" not in margins


def test_a_dragged_legend_stays_where_it_was_put():
    state = make_state(legend={"anchor": [0.25, 0.4]})
    ns = exec_python(_script(state, [manual_entry()]))
    _fig, ax = _axes()
    placed = ns["legend_placement"](ax)
    assert placed["bbox_to_anchor"] == (0.25, 0.4)
    assert placed["loc"] == "lower left"
    code = _script(state, [manual_entry()], "R")
    assert '"anchor" = c(0.25, 0.4)' in code
    assert_parses_as_r(code)


@pytest.mark.parametrize("anchor", [None, "here", [1], [float("nan"), 0]])
def test_an_unusable_legend_anchor_is_left_out(anchor):
    state = make_state(legend={"anchor": anchor})
    assert exec_python(_script(state))["LEGEND"]["anchor"] is None
    assert '"anchor" = NULL' in _script(state, language="R")


# --------------------------------------------------------- awkward labels


def test_the_script_survives_stray_dollar_signs():
    entry = manual_entry("5$ {x$")
    ns = exec_python(_script(entries=[entry]))
    fig, ax = _axes()
    ns["add_legend"](ax)
    fig.canvas.draw()
    assert "{x" in ax.get_legend().get_texts()[0].get_text()


def test_columns_that_differ_in_case_are_told_apart():
    import pandas as pd

    ns = exec_python(_script())
    frame = pd.DataFrame(columns=["species", "Species", "lon", "lat"])
    assert ns["find_column"](frame, "Species", (), "x") == "Species"
    assert ns["find_column"](frame, "species", (), "x") == "species"
    assert ns["find_column"](frame, "LON", (), "x") == "lon"


def test_r_tells_columns_that_differ_in_case_apart(tmp_path):
    run_r_harness(tmp_path, _script(language="R"), """
df <- data.frame(species = 1, Species = 2, lon = 3, check.names = FALSE)
stopifnot(identical(find_column(df, "Species", character(0), "x"), "Species"))
stopifnot(identical(find_column(df, "species", character(0), "x"), "species"))
stopifnot(identical(find_column(df, "LON", character(0), "x"), "lon"))
""")


# ----------------------------------------------------------------- dialog


def test_the_dialog_says_when_the_filter_hides_rows():
    from pymappr.ui.code_export import CodeExportDialog

    entry = manual_entry()
    renderer = types.SimpleNamespace(
        inset_export=lambda width: None,
        export_margins=lambda width: (0.1, 0.1, 0.9, 0.9),
        export_size_inches=lambda width: (width or 9.0, 6.5))
    app = types.SimpleNamespace(
        _collect_state=make_state, renderer=renderer,
        panel=types.SimpleNamespace(export_width_var=types.SimpleNamespace(
            get=lambda: "As on screen")),
        _active_entry=lambda: entry,
        _filtered_frame=lambda e: e.dataset.frame.iloc[:1])
    state, size = CodeExportDialog._drawn(types.SimpleNamespace(app=app))
    assert state["filtered"] is True
    assert size == (9.0, 6.5)
    app._filtered_frame = lambda e: e.dataset.frame
    state, _size = CodeExportDialog._drawn(types.SimpleNamespace(app=app))
    assert state["filtered"] is False


def test_the_app_and_script_grids_agree_on_a_narrow_map():
    # The labels thin out by the width of the axes; the script used the wide
    # map's margins, so its axes were wider and kept more of them.
    from renderer_helpers import _renderer

    r = _renderer()
    r.set_graticule(10)
    margins = r.export_margins(8.5)
    size = r.export_size_inches(8.5)
    state = dict(make_state(), export_margins=margins)
    ns = exec_python(_script(state, figure_size=tuple(map(float, size))))
    assert ns["MARGINS"] == pytest.approx(margins, abs=1e-6)
    wide = r.export_margins(None)
    assert not np.allclose(margins, wide)
