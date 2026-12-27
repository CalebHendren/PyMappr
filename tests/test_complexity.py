"""The reworked hot paths: each gives what the plain version of it gives, and
does not do work that grows with what it should not depend on."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

matplotlib = pytest.importorskip("matplotlib")
gpd = pytest.importorskip("geopandas")

from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.collections import PathCollection  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
import shapely  # noqa: E402
from shapely.geometry import (GeometryCollection, LineString,  # noqa: E402
                              MultiPolygon, Polygon, box)

from pymappr.files.data_loader import ColumnMapping, build_dataset  # noqa: E402
from pymappr.geo.layers import BoundedCache, clip_to  # noqa: E402
from pymappr.geo.projections import get_projection  # noqa: E402
from pymappr.renderer.geometry_paths import (MapCollection,  # noqa: E402
                                             geometry_paths)
from pymappr.renderer.grid_labels import GridLocator, edge_ticks  # noqa: E402
from pymappr.styling.styles import group_points, split_rows  # noqa: E402
from renderer_helpers import _renderer  # noqa: E402


# ---------------------------------------------------------------- grouping

def test_split_rows_matches_picking_each_value_out_of_the_frame():
    rng = np.random.default_rng(3)
    frame = pd.DataFrame({"name1": [f"s{i}" for i in rng.integers(0, 40, 500)],
                          "lon": rng.uniform(-9, 9, 500)})
    frame = frame[frame["lon"] > -5]  # gaps in the index, as a filter leaves
    groups = split_rows(frame, frame["name1"])
    assert [value for value, _rows in groups] == list(
        dict.fromkeys(frame["name1"]))
    for value, rows in groups:
        pd.testing.assert_frame_equal(rows, frame[frame["name1"] == value])


def test_grouping_reads_the_column_once_however_many_groups(monkeypatch):
    frame = pd.DataFrame({"name1": [f"s{i}" for i in range(300)],
                          "lon": 0.0, "lat": 0.0})
    compared = []
    plain = pd.Series.__eq__
    monkeypatch.setattr(pd.Series, "__eq__", lambda self, other: (
        compared.append(1), plain(self, other))[1])
    assert len(group_points(frame, "name1")) == 300
    assert not compared


# -------------------------------------------------------------- coordinates

def test_degrees_minutes_seconds_land_on_their_own_rows():
    frame = pd.DataFrame({"n": list("abcd"),
                          "lon": ["10", "20 30 W", "junk", "5\N{DEGREE SIGN}E"],
                          "lat": ["1", "2", "3", "4 30 S"]},
                         index=[7, 3, 9, 1])
    dataset = build_dataset(frame, ColumnMapping("lon", "lat", ["n"]))
    assert dataset.frame["name1"].tolist() == ["a", "b", "d"]
    assert dataset.frame["lon"].tolist() == [10.0, -20.5, 5.0]
    assert dataset.frame["lat"].tolist() == [1.0, 2.0, -4.5]
    assert len(dataset.skipped) == 1 and dataset.skipped[0].startswith("row 4")


# ------------------------------------------------------------------- caches

def test_bounded_cache_keeps_within_its_budget_besides_the_largest():
    cache = BoundedCache(maxsize=10, budget=100, cost=len)
    cache["a"], cache["b"], cache["c"] = "x" * 40, "x" * 40, "x" * 40
    assert cache["a"]  # used, so "b" is now the oldest
    cache["d"] = "x" * 40
    assert list(cache) == ["c", "a", "d"]


def test_an_entry_over_the_budget_does_not_push_out_the_rest():
    cache = BoundedCache(maxsize=10, budget=100, cost=len)
    cache["a"], cache["huge"], cache["b"] = "x" * 40, "x" * 500, "x" * 40
    assert list(cache) == ["a", "huge", "b"]
    cache["huge too"] = "x" * 500  # only the largest is let off
    assert list(cache) == ["b", "huge too"]


# --------------------------------------------------------------- map layers

def _shapes() -> gpd.GeoSeries:
    """A grid of squares, some with a hole wound the same way as the square,
    plus the odd shapes a clip leaves."""
    squares = [box(x, y, x + 3, y + 3) for x in range(-50, 50, 5)
               for y in range(-50, 50, 5)]
    ring = [(0, 0), (4, 0), (4, 4), (0, 4)]
    hole = [(1, 1), (3, 1), (3, 3), (1, 3)]
    return gpd.GeoSeries(squares + [
        Polygon(ring, [hole]), MultiPolygon([box(-9, 9, -8, 10),
                                             box(9, 9, 12, 10)]),
        GeometryCollection([box(20, 20, 24, 21), box(30, 20, 31, 24)]),
        Polygon()])


def _pixels(draw, view) -> np.ndarray:
    fig = Figure(figsize=(4, 4), dpi=100)
    canvas = FigureCanvasAgg(fig)
    ax = fig.add_axes((0.1, 0.1, 0.8, 0.8))
    ax.set_autoscale_on(False)
    draw(ax)
    ax.set(xlim=view[:2], ylim=view[2:])
    canvas.draw()
    return np.asarray(canvas.buffer_rgba()).copy()


STYLE = {"facecolor": "#aaccee", "edgecolor": "#123456", "linewidth": 3.0}


# Before 1.1, geopandas drew a hole wound like its outline filled in.
@pytest.mark.skipif(gpd.__version__.startswith("1.0"),
                    reason="geopandas 1.0 draws some shapes differently")
@pytest.mark.parametrize("view", [(-50, 50, -50, 50), (-3, 7, -3, 7),
                                  (0.5, 2.5, 0.5, 2.5), (3.2, 4.8, 3.2, 4.8),
                                  (200, 210, 200, 210)])
@pytest.mark.parametrize("lines", [False, True])
def test_a_layer_draws_the_same_pixels_as_geopandas(view, lines):
    shapes = _shapes()
    if lines:
        shapes = shapes[shapes.geom_type == "Polygon"].boundary
    paths, bounds = geometry_paths(shapes.values)
    ours = _pixels(lambda ax: ax.add_collection(
        MapCollection(paths, bounds, **STYLE), autolim=False), view)
    theirs = _pixels(lambda ax: shapes.plot(ax=ax, aspect=None, **STYLE)
                     .set(xlabel="", ylabel=""), view)
    np.testing.assert_array_equal(ours, theirs)


def test_a_draw_hands_over_only_the_paths_in_view(monkeypatch):
    paths, bounds = geometry_paths(_shapes().values)
    drawn = []
    plain = PathCollection.draw
    monkeypatch.setattr(PathCollection, "draw", lambda self, renderer: (
        drawn.append(len(self.get_paths())), plain(self, renderer))[1])
    layer = MapCollection(paths, bounds, **STYLE)
    _pixels(lambda ax: ax.add_collection(layer, autolim=False),
            (-14, -6, -14, -6))
    assert 0 < drawn[0] < 12 < len(paths)
    assert len(layer.get_paths()) == len(paths)


def test_an_empty_part_of_a_line_is_left_out():
    lines = shapely.from_wkt("MULTILINESTRING ((0 0, 1 1), EMPTY)")
    paths, bounds = geometry_paths([lines])
    assert len(paths) == 1
    assert bounds.tolist() == [[0, 0, 1, 1]]


def test_slivers_of_line_beside_polygons_are_left_out():
    paths, bounds = geometry_paths([box(0, 0, 1, 1),
                                    LineString([(5, 5), (6, 6)])])
    assert len(paths) == 1
    assert bounds.tolist() == [[0, 0, 1, 1]]
    assert geometry_paths([Polygon(), None])[0] == []


def test_clipping_cuts_only_what_crosses_the_edge():
    frame = gpd.GeoDataFrame({"name": list("abc")}, geometry=[
        box(1, 1, 2, 2), box(9, 1, 11, 2), box(20, 20, 21, 21)],
        crs="EPSG:4326")
    region = box(0, 0, 10, 10).buffer(0.0)
    ours = clip_to(frame, region).sort_index()
    theirs = frame.clip(region).sort_index()
    assert ours["name"].tolist() == theirs["name"].tolist() == ["a", "b"]
    assert ours.crs == frame.crs
    assert ours.geometry.geom_equals(theirs.geometry).all()


# --------------------------------------------------------------------- grid

@pytest.mark.parametrize("name", ["Robinson", "Mollweide", "Mercator",
                                  "Lambert: Europe"])
@pytest.mark.parametrize("extent", ["World", "Europe", (150, 200, -50, 0)])
def test_parallels_are_ticked_where_every_line_is_searched(name, extent):
    r = _renderer()
    r.set_projection(name)
    r.set_extent(extent)
    r.set_graticule(10.0)
    proj = r.proj
    view = (tuple(r.ax.get_xlim()), tuple(r.ax.get_ylim()))
    lons = proj.lon_0 + np.linspace(-proj.lon_halfspan, proj.lon_halfspan, 721)
    expected = {}
    for lat in np.arange(np.ceil(proj.min_lat / 10) * 10,
                         proj.max_lat + 5, 10.0):
        if abs(lat) > 90:
            continue
        xs, ys = proj.forward(lons, np.full_like(lons, lat), clamp=False)
        for off in r._offsets():
            for tick in edge_ticks(xs + off, ys, view, "y"):
                expected[tick] = lat
    locator = GridLocator(r, "y")
    assert locator() == sorted(expected)
    assert locator.degrees == expected


def test_grid_lines_are_projected_once_and_searched_once_per_view(monkeypatch):
    r = _renderer()
    r.set_projection("Robinson")
    r.set_graticule(10.0)
    calls = {"forward": 0, "search": 0}
    projection = type(get_projection("Robinson"))
    forward, search = projection.forward, GridLocator._edge_ticks
    monkeypatch.setattr(projection, "forward", lambda *a, **k: (
        calls.__setitem__("forward", calls["forward"] + 1),
        forward(*a, **k))[1])
    monkeypatch.setattr(GridLocator, "_edge_ticks", lambda *a: (
        calls.__setitem__("search", calls["search"] + 1), search(*a))[1])
    locator = GridLocator(r, "y")
    first = locator()
    assert first and locator() == first
    r.ax.set_ylim(np.array(r.ax.get_ylim()) * 0.5)
    assert locator() != first
    assert calls == {"forward": 1, "search": 2}
