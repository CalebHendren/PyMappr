"""Tests for the layer catalog: resolution switching and data wiring."""

from __future__ import annotations

import importlib.util
import struct
from pathlib import Path

import geopandas
import numpy
import pytest
import shapely

from pymappr.geo.layers import (BATHYMETRY_STEPS, DERIVED, LAYER_SPECS,
                                OPTIONAL_LAYERS, BoundedCache, LayerStore)
from pymappr.geo.projections import get_projection

REPO_ROOT = Path(__file__).resolve().parent.parent


def _fetch_data_module():
    spec = importlib.util.spec_from_file_location(
        "fetch_data", REPO_ROOT / "scripts" / "fetch_data.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_resolution_switching_picks_finer_data_when_zoomed():
    countries = LAYER_SPECS["countries"]
    assert countries.directory_for_zoom(0.0) == "ne_110m_admin_0_countries"
    assert countries.directory_for_zoom(2.0) == "ne_50m_admin_0_countries"
    assert countries.directory_for_zoom(6.0) == "ne_10m_admin_0_countries"
    # No zoom given: the default (mid) resolution, so label anchors and
    # non-interactive callers stay stable.
    assert countries.directory_for_zoom(None) == countries.directory


def test_single_resolution_layers_ignore_zoom():
    states = LAYER_SPECS["states"]
    for zoom in (None, 0.0, 5.0):
        assert states.directory_for_zoom(zoom) == states.directory


def test_every_spec_directory_is_downloaded_by_fetch_data():
    fetch_data = _fetch_data_module()
    ne_archives = {entry[2] for entry in fetch_data.VECTOR_LAYERS}
    extra_dirs = {entry[0] for entry in fetch_data.EXTRA_LAYERS}
    for key, spec in LAYER_SPECS.items():
        for directory in spec.directories():
            if key in OPTIONAL_LAYERS:
                assert directory in extra_dirs, (
                    f"{spec.key} needs {directory}, which fetch_data.py "
                    "does not download as an optional layer")
            else:
                assert directory in ne_archives, (
                    f"{spec.key} needs {directory}, which fetch_data.py "
                    "does not download")
    assert "ne_10m_bathymetry_all" in ne_archives


def test_optional_layers_have_specs_and_downloads():
    fetch_data = _fetch_data_module()
    extra_dirs = {entry[0] for entry in fetch_data.EXTRA_LAYERS}
    for key in OPTIONAL_LAYERS:
        assert key in LAYER_SPECS, f"optional layer {key} has no spec"
        assert LAYER_SPECS[key].directory in extra_dirs


def test_derived_layers_reference_real_sources():
    for key, (source, _filt) in DERIVED.items():
        assert source in LAYER_SPECS, f"{key} derives from unknown {source}"


def test_bathymetry_steps_are_sorted_shallow_to_deep():
    depths = [depth for _letter, depth in BATHYMETRY_STEPS]
    assert depths == sorted(depths)
    assert depths[0] == 0 and depths[-1] == 10000


def test_bounded_cache_forgets_the_least_recently_used_entry():
    # Projection-keyed caches use this: every globe spin step is a new
    # projection, and an unbounded cache kept every one of them.
    cache = BoundedCache(maxsize=2)
    cache["a"], cache["b"] = 1, 2
    assert cache["a"] == 1          # "a" is now the most recently used
    cache["c"] = 3
    assert list(cache) == ["a", "c"]


def test_an_open_ring_in_a_shapefile_is_closed(tmp_path):
    """The biodiversity hotspots have one; it used to stop the layer."""
    corners = [(0, 0), (0, 10), (10, 10), (10, 0)]     # not back to (0, 0)
    points = b"".join(struct.pack("<2d", *corner) for corner in corners)
    box = struct.pack("<4d", 0, 0, 10, 10)
    record = (struct.pack("<i", 5) + box
              + struct.pack("<3i", 1, len(corners), 0) + points)

    def header(content: int) -> bytes:
        return (struct.pack(">7i", 9994, 0, 0, 0, 0, 0, (100 + content) // 2)
                + struct.pack("<2i", 1000, 5) + box + bytes(32))

    folder = tmp_path / "shapes" / "open"
    folder.mkdir(parents=True)
    words = len(record) // 2
    (folder / "open.shp").write_bytes(
        header(8 + len(record)) + struct.pack(">2i", 1, words) + record)
    (folder / "open.shx").write_bytes(
        header(8) + struct.pack(">2i", 50, words))
    with pytest.raises(Exception, match="closed linestring"):
        geopandas.read_file(folder / "open.shp")
    frame = LayerStore(tmp_path)._read_shapefile(folder / "open.shp")
    assert frame.geometry[0].area == 100


def test_the_marine_layer_is_one_that_may_be_passed_on():
    fetch = _fetch_data_module()
    credits = {target: credit for target, _src, _member, credit
               in fetch.EXTRA_LAYERS}
    assert "marine_ecoregions" not in credits
    assert "marine_ecoregions" not in LAYER_SPECS
    assert all("CC-BY" in credit for credit in credits.values())


@pytest.mark.parametrize("name", ["Robinson", "Mollweide", "Natural Earth",
                                  "Winkel Tripel", "Mercator"])
def test_the_marine_provinces_reach_the_edge_of_every_world_map(name):
    """Two of their corners lie a hair north of the pole, where there is
    nothing to project, and some of their edges run around the world."""
    store = LayerStore()
    if not store.has_layer_data("marine_provinces"):
        pytest.skip("marine provinces not downloaded")
    projection = get_projection(name)
    frame = store.frame_projected("marine_provinces", projection.crs,
                                  max_lat=projection.max_lat)
    points = shapely.get_coordinates(frame.geometry.values)
    assert numpy.isfinite(points).all()
    if name != "Mercator":      # its edges are straight
        assert len(points) > 1.01 * len(shapely.get_coordinates(
            store.frame("marine_provinces").geometry.values))


def test_packages_leave_out_the_layer_that_may_not_be_passed_on():
    spec = (REPO_ROOT / "packaging" / "pymappr.spec").read_text("utf-8")
    assert 'NOT_REDISTRIBUTED = {"marine_ecoregions"}' in spec
    assert 'str(DATA_DIR / "shapes"), ' not in spec     # not all of them
