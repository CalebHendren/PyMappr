"""Map geometry as matplotlib paths, and the collection that draws them.

A detailed layer holds tens of thousands of shapes, nearly all of them off
screen once the map is zoomed in. Two things keep that affordable: the paths
are cut out of one coordinate array rather than built ring by ring, and a
draw hands matplotlib only the shapes whose bounding box reaches the view, so
its cost follows what is on screen and not the size of the layer.
"""

from __future__ import annotations

import numpy as np
from matplotlib.collections import PathCollection
from matplotlib.path import Path

__all__ = ["MapCollection", "geometry_paths"]

_LINES = (1, 2, 5)      # shapely type ids: LineString, LinearRing, Multi...
_POLYGONS = (3, 6)      # Polygon, MultiPolygon
_COLLECTION = 7         # GeometryCollection


# Time O(v + p log p), space O(v): p parts and rings of v vertices. The sort is
# the one in normalize.
def geometry_paths(shapes) -> tuple[list[Path], np.ndarray]:
    """The polygons among *shapes* (an array of shapely geometries) as one
    path each, holes included - or, when there are none, the lines, one path
    per part - with each path's bounds as a row of (x0, y0, x1, y1).

    A clip can leave slivers of line where a polygon only touched the edge;
    those are dropped with the rest of what is not a polygon."""
    import shapely

    # Winds holes the opposite way to their outlines, which is how matplotlib
    # tells them apart; a data file need not.
    shapes = shapely.normalize(np.asarray(shapes, dtype=object))
    kinds = shapely.get_type_id(shapes)
    if (kinds == _COLLECTION).any():
        # In place, so the drawing order stays that of the layer.
        shapes = np.concatenate([
            shapely.get_parts(shape) if kind == _COLLECTION else [shape]
            for shape, kind in zip(shapes, kinds)])
        kinds = shapely.get_type_id(shapes)
    filled = ~(shapely.is_empty(shapes) | shapely.is_missing(shapes))
    areas = np.isin(kinds, _POLYGONS) & filled
    if areas.any():
        parts, shape_of = shapely.get_parts(shapes[areas], return_index=True)
        rings, part_of = shapely.get_rings(parts, return_index=True)
        xy = shapely.get_coordinates(rings)
        sizes = shapely.get_num_coordinates(rings)
        ends = np.cumsum(sizes)
        codes = np.full(len(xy), Path.LINETO, dtype=Path.code_type)
        codes[ends - sizes] = Path.MOVETO
        codes[ends - 1] = Path.CLOSEPOLY
        sizes = np.bincount(shape_of[part_of], weights=sizes).astype(int)
    else:
        lines = shapely.get_parts(shapes[np.isin(kinds, _LINES) & filled])
        lines = lines[~shapely.is_empty(lines)]
        if not len(lines):
            return [], np.empty((0, 4))
        xy = shapely.get_coordinates(lines)
        sizes = shapely.get_num_coordinates(lines)
        codes = None
    ends = np.cumsum(sizes)
    starts = ends - sizes
    paths = [Path(xy[start:end], None if codes is None else codes[start:end])
             for start, end in zip(starts.tolist(), ends.tolist())]
    # fmin and fmax pass over the odd vertex a projection cannot place.
    return paths, np.column_stack([np.fmin.reduceat(xy, starts),
                                   np.fmax.reduceat(xy, starts)])


class MapCollection(PathCollection):
    """Paths in one style that draws only those reaching into the axes.

    *bounds* are the paths' own, as :func:`geometry_paths` gives them."""

    def __init__(self, paths, bounds: np.ndarray, **style):
        super().__init__(paths, **style)
        self._bounds = bounds

    # Time and space O(p): p paths.
    def _in_view(self, renderer) -> np.ndarray:
        """Indices of the paths that can leave a mark inside the axes."""
        # A stroke reaches half its width past the path; the rest is slack
        # for anti-aliasing and pixel snapping.
        reach = 2.0 + renderer.points_to_pixels(
            max(self.get_linewidth(), default=0.0))
        box = self.axes.bbox.padded(reach)
        corners = self.get_transform().inverted().transform(box.get_points())
        (x0, y0), (x1, y1) = np.sort(corners, axis=0)
        bounds = self._bounds
        return np.flatnonzero((bounds[:, 0] <= x1) & (bounds[:, 2] >= x0)
                              & (bounds[:, 1] <= y1) & (bounds[:, 3] >= y0))

    # Time O(p + s), space O(p): p paths, s vertices in those that reach the
    # view.
    def draw(self, renderer) -> None:
        paths = self._paths
        if not self.get_visible() or len(paths) < 2:
            super().draw(renderer)
            return
        shown = self._in_view(renderer)
        if len(shown) == len(paths):
            super().draw(renderer)
            return
        if not len(shown):
            self.stale = False
            return
        if len(shown) == 1:
            # matplotlib stamps a lone path as a marker, which rounds its
            # position; a second one, off screen, keeps it a plain path.
            shown = np.append(shown, (shown[0] + 1) % len(paths))
        self._paths = [paths[index] for index in shown]
        try:
            super().draw(renderer)
        finally:
            self._paths = paths
