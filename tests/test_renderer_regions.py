"""Renderer tests: regional maps, insets across the date line, and a saved
map laid out for its own size."""

from __future__ import annotations

import numpy as np
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.collections import PathCollection
from matplotlib.figure import Figure

from pymappr.geo.layers import LayerStore
from pymappr.geo.projections import get_projection
from pymappr.renderer import MapRenderer
from pymappr.styling.decorations import InsetOptions, ScaleBarOptions
from pymappr.styling.legend import LegendOptions
from pymappr.styling.styles import PointStyle
from renderer_helpers import _renderer


@pytest.fixture(scope="module")
def store():
    store = LayerStore()
    if store.check_data():
        pytest.skip("map data not downloaded")
    return store


def _on(store, width=9.0, height=6.5) -> MapRenderer:
    fig = Figure(figsize=(width, height), dpi=100)
    FigureCanvasAgg(fig)
    return MapRenderer(fig, store)


def _show(renderer, label="a", lons=(0.0,), lats=(0.0,)) -> None:
    renderer.set_points([(label, PointStyle(), list(lons), list(lats))],
                        None, None, LegendOptions(location="best"))


def _pixels(renderer) -> np.ndarray:
    renderer.fig.canvas.draw()
    return np.asarray(renderer.fig.canvas.buffer_rgba()).copy()


# ---------------------------------------------------------- regional maps


def test_a_regional_map_is_drawn_once():
    r = _renderer()
    r.set_projection("Lambert: Europe")
    assert r._offsets() == (0.0,)
    r.set_projection("Robinson")
    assert len(r._offsets()) == 3


def test_the_grid_runs_to_the_southern_edge_of_a_region():
    # Parallels were kept while they were nearer the equator than the
    # region's northern edge: South America's stopped at 10S.
    r = _renderer()
    r.set_projection("Lambert: S. America")
    r.set_graticule(10)
    parallels = r._artists["graticule"][0].get_segments()[37:]
    lats = [float(np.asarray(r.proj.inverse(*seg[len(seg) // 2][:, None])[1])
                  [0]) for seg in parallels]
    assert min(lats) == pytest.approx(
        np.ceil(r.proj.min_lat / 10) * 10, abs=0.01)


def test_changing_projection_with_the_grid_on_stays_drawable():
    # On the plain map the grid is a tick every ten units, degrees there and
    # metres on the next projection: millions of them.
    r = _renderer()
    r.set_graticule(10)
    r.fig.canvas.draw()
    counts = []
    real = r._refresh_labels

    def counting():
        counts.append(len(r.ax.xaxis.get_major_locator()()))
        real()

    r._refresh_labels = counting
    r.set_projection("Robinson")
    assert counts and max(counts) < 1000
    r.fig.canvas.draw()


def test_two_regions_with_one_crs_keep_their_own_shapes(store):
    first = get_projection("Lambert: Africa")
    second = get_projection("Lambert: Europe")
    one = store.frame_projected("countries", first.crs, first.max_lat,
                                clip_shape=first.clip_shape())
    other = store.frame_projected("countries", first.crs, first.max_lat,
                                  clip_shape=second.clip_shape())
    assert tuple(one.total_bounds) != tuple(other.total_bounds)


# ------------------------------------------------------------------ inset


def test_an_inset_across_the_date_line_shows_both_sides(store):
    r = _on(store)
    r.set_layer("countries", True)
    _show(r, lons=(179.0, -179.0), lats=(-17.0, -17.0))
    r.set_inset(InsetOptions(show=True, region="custom", lon_min=170.0,
                             lon_max=190.0, lat_min=-25.0, lat_max=-10.0))
    assert len(r._inset_offsets()) == 2
    x0, x1 = r._inset_limits[:2]
    seen = [xy for col in r._inset_ax.collections
            if isinstance(col, PathCollection)
            for xy in col.get_offsets() if x0 <= xy[0] <= x1]
    assert len(seen) == 2
    assert r.inset_export()["offsets"] == list(r._inset_offsets())


def test_the_best_legend_spot_is_not_under_the_inset(store):
    r = _on(store)
    _show(r)
    for corner in ("upper right", "lower left"):
        r.set_inset(InsetOptions(show=True, position=corner, size=0.35))
        r.fig.canvas.draw()
        legend = r.ax.get_legend().get_window_extent()
        assert not legend.overlaps(r._inset_ax.get_window_extent()), corner


# ------------------------------------------------------- legend and saving


@pytest.mark.parametrize("label, drawn_as_math", [
    ("5$ {x$", False), (r"$\it{Bison}$ sp.", True), ("$5", True)])
def test_stray_dollar_signs_do_not_stop_the_map(label, drawn_as_math):
    r = _renderer()
    _show(r, label)
    r.fig.canvas.draw()
    text = r.ax.get_legend().get_texts()[0]
    assert text.get_parse_math() is drawn_as_math


def test_saving_narrow_lays_the_lettering_out_again_and_puts_it_back(
        store, tmp_path):
    r = _on(store)
    r.set_layer("countries", True)
    r.set_labels("countries", True)
    r.set_scale_bar(ScaleBarOptions(show=True))
    r.set_inset(InsetOptions(show=True))
    before = _pixels(r)
    during = []
    real = r.fig.savefig

    def spy(*args, **kwargs):
        during.append(sum(t.get_visible() for t in r.ax.texts))
        return real(*args, **kwargs)

    r.fig.savefig = spy
    wide = sum(t.get_visible() for t in r.ax.texts)
    r.save_image(str(tmp_path / "narrow.png"), dpi=100, width_cm=8.5)
    assert during and during[0] < wide
    np.testing.assert_array_equal(_pixels(r), before)
