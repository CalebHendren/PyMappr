"""Degree labels on the graticule.

On the plain lon/lat map the grid lines are the axis ticks. On a projected
map (Lambert, Robinson, Mercator) they are curves, so the ticks go where
each meridian meets the bottom of the frame and each parallel the left.
Either way, labels that would run into their neighbours are thinned to
every second, third, ... line. Both are worked out at draw time, so they
follow zooming, panning and the size a map is saved at.
"""

from __future__ import annotations

import math

import numpy as np
from matplotlib.ticker import Formatter, Locator

from pymappr.renderer.geometry import format_lat, format_lon

# Every n-th grid line keeps its label, n from this list: with 5-degree
# lines that is 5, 10, 15, 20, 30, 45 ... degrees, all round numbers.
_STRIDES = (1, 2, 3, 4, 6, 9, 12, 18, 36)
# A label's footprint along its axis, in ems of the tick-label font: up to
# five characters ("175°W") across, one line up the side, plus a gap.
_WIDTH_EMS = 5 * 0.62 + 1.0
_HEIGHT_EMS = 1.2 + 0.6


# Time and space O(s): s points on the line.
def edge_crossings(xs: np.ndarray, ys: np.ndarray, edge: float,
                   along: str) -> list[float]:
    """Where a projected polyline crosses a frame edge.

    *along* "x" finds crossings of the horizontal line y = *edge* and
    returns their x; "y" finds crossings of x = *edge* and returns their y.
    Gaps (NaN) in the line are never bridged."""
    cut, other = (ys, xs) if along == "x" else (xs, ys)
    d = cut - edge
    a, b = d[:-1], d[1:]
    start, stop = other[:-1], other[1:]
    with np.errstate(invalid="ignore"):
        across = (np.isfinite(a) & np.isfinite(b) & ~(a * b > 0) & (a != b)
                  & np.isfinite(start) & np.isfinite(stop))
    a, b, start, stop = a[across], b[across], start[across], stop[across]
    return (start + a / (a - b) * (stop - start)).tolist()


# Time and space O(s): s points on the line.
def edge_ticks(xs: np.ndarray, ys: np.ndarray, view, along: str
               ) -> list[float]:
    """Where a grid line meets the bottom (*along* "x") or left ("y") edge
    of *view* ``((x0, x1), (y0, y1))``, as tick positions on that axis.

    A line that stops short of the edge - a parallel ending at the rim of
    a Robinson world, a meridian at the southern limit of a Lambert region
    - is continued straight on from its end, and ticked where that meets
    the edge. A curved line (a conic parallel) heads off steeply and misses
    the edge or meets it far away; it goes unlabelled rather than labelled
    somewhere it is not."""
    (x0, x1), (y0, y1) = view
    if along == "x":
        ticks = [x for x in edge_crossings(xs, ys, y0, "x") if x0 <= x <= x1]
    else:
        ticks = [y for y in edge_crossings(xs, ys, x0, "y") if y0 <= y <= y1]
    if ticks:
        return ticks
    good = np.isfinite(xs) & np.isfinite(ys)
    if good.sum() < 4:
        return []
    xs, ys = xs[good], ys[good]
    end = int(np.argmin(ys if along == "x" else xs))
    if 0 < end < len(xs) - 1:
        return []  # the line turns back before the edge: no end to extend
    inner = 3 if end == 0 else len(xs) - 4
    x, y = float(xs[end]), float(ys[end])
    if not (x0 <= x <= x1 and y0 <= y <= y1):
        return []
    dx, dy = x - float(xs[inner]), y - float(ys[inner])
    if along == "x":
        if dy >= 0:
            return []
        t = (y0 - y) / dy
        tick, reach = x + t * dx, (x1 - x0)
        ok = x0 <= tick <= x1
    else:
        if dx >= 0:
            return []
        t = (x0 - x) / dx
        tick, reach = y + t * dy, (y1 - y0)
        ok = y0 <= tick <= y1
    # Off by more than a few percent of the frame: too far from the line
    # to read as its label.
    drift = abs(t * (dx if along == "x" else dy))
    return [tick] if ok and drift <= 0.03 * reach else []


def label_stride(spacing_pts: float, label_pts: float) -> int:
    """How many grid lines apart labels must be so that labels
    *label_pts* long, on lines *spacing_pts* apart, do not touch."""
    if spacing_pts <= 0:
        return _STRIDES[-1]
    need = label_pts / spacing_pts
    return next((s for s in _STRIDES if s >= need), _STRIDES[-1])


class GridLocator(Locator):
    """Ticks where the projected graticule meets the frame: meridians on
    the x axis (bottom edge), parallels on the y axis (left edge).

    matplotlib asks for the ticks half a dozen times a draw, so the answer
    is kept until the view changes, and the projected lines until the
    projection or the grid does."""

    def __init__(self, renderer, which: str):
        self.renderer = renderer
        self.which = which
        self.degrees: dict[float, float] = {}
        self._lines: tuple | None = None    # (proj, step), grid lines
        self._found_for: tuple | None = None  # what self.degrees answers

    # Time O(t log t) while the view stays, else that of _edge_ticks; space
    # O(t): t ticks.
    def __call__(self):
        r = self.renderer
        step = r._graticule
        proj = r.proj
        if not step:
            return []
        view = (tuple(sorted(r.ax.get_xlim())),
                tuple(sorted(r.ax.get_ylim())))
        asked = (proj, step, view)
        if self._found_for != asked:
            ticks = self._edge_ticks(proj, step, view)
            self.degrees = (
                self._meridian_ticks(ticks, view) if self.which == "x"
                else {tick: degree for tick, degree, _off in ticks})
            self._found_for = asked
        return sorted(self.degrees)

    # Time and space O(l s): l grid lines of s points. Only their bounds are
    # found for all of them; the search for crossings is O(k s) for the k lines
    # near the view.
    def _edge_ticks(self, proj, step: float, view) -> list[tuple]:
        """(position, degree, wrap offset) for every meeting of a grid line
        with this axis' edge of *view*."""
        (x0, x1), (y0, y1) = view
        degrees, xs, ys = self._grid_lines(proj, step)
        # Only a line whose bounding box touches the view can be ticked, and
        # zoomed in that is a handful. fmin and fmax pass over NaN, and a
        # line of nothing else compares False.
        west, east = np.fmin.reduce(xs, axis=1), np.fmax.reduce(xs, axis=1)
        south, north = np.fmin.reduce(ys, axis=1), np.fmax.reduce(ys, axis=1)
        slack = 1e-9 * (x1 - x0)
        level = (south <= y1) & (north >= y0)
        offsets = self.renderer._offsets()
        near = np.column_stack([
            level & (west + off <= x1 + slack) & (east + off >= x0 - slack)
            for off in offsets])
        return [(tick, float(degrees[line]), offsets[copy])
                for line, copy in np.argwhere(near).tolist()
                for tick in edge_ticks(xs[line] + offsets[copy], ys[line],
                                       view, self.which)]

    # Time and space O(l s) once per projection and grid, then O(1): l grid
    # lines of s points.
    def _grid_lines(self, proj, step: float) -> tuple:
        """The degree of each grid line of this axis, and the lines as
        projected x and y, one row each."""
        if self._lines is None or self._lines[0] != (proj, step):
            if self.which == "x":
                along = np.linspace(proj.min_lat, proj.max_lat, 361)
                degrees = np.arange(-180.0, 180.0, step)
                lons, lats = np.meshgrid(degrees, along, indexing="ij")
            else:
                span = proj.lon_halfspan
                along = proj.lon_0 + np.linspace(-span, span, 721)
                first = math.ceil(proj.min_lat / step) * step
                degrees = np.arange(first, proj.max_lat + step / 2, step)
                degrees = degrees[np.abs(degrees) <= 90]
                lats, lons = np.meshgrid(degrees, along, indexing="ij")
            xs, ys = proj.forward(lons.ravel(), lats.ravel(), clamp=False)
            self._lines = ((proj, step), (degrees,
                                          np.reshape(xs, lons.shape),
                                          np.reshape(ys, lons.shape)))
        return self._lines[1]

    # Time O(t log t), space O(t): t ticks.
    def _meridian_ticks(self, ticks, view) -> dict[float, float]:
        """Tick position -> longitude, from (x, lon, wrap offset) edge
        crossings.

        Meridians that meet the bottom edge at one point - at the pole of a
        Mollweide or other pointed-pole world - cannot be told apart there,
        so each of those is ticked below where it crosses the equator
        instead, the widest and most evenly spread its meridians get."""
        (x0, x1), (y0, y1) = view
        close = 0.005 * (x1 - x0)
        xs = sorted(x for x, _lon, _off in ticks)
        crowded = {x for a, b in zip(xs, xs[1:]) if b - a <= close
                   for x in (a, b)}
        found: dict[float, float] = {}
        proj = self.renderer.proj
        for x, lon, off in ticks:
            if x in crowded:
                ex, ey = proj.forward(np.array([lon]), np.array([0.0]),
                                      clamp=False)
                x, y = float(ex[0]) + off, float(ey[0])
                if not (np.isfinite(x) and x0 <= x <= x1 and y0 <= y <= y1):
                    continue
            found[x] = lon
        return found


class GridLabelFormatter(Formatter):
    """Degree labels, thinned so neighbours never run together. On the
    plain lon/lat map a tick's value is its degree; on a projected map the
    :class:`GridLocator` that placed it says which degree it is."""

    def __init__(self, renderer, which: str, locator: GridLocator | None):
        self.renderer = renderer
        self.which = which
        self.locator = locator

    def _degree(self, value: float) -> float:
        if self.locator is None:
            return float(value)
        return self.locator.degrees.get(value, float("nan"))

    def _text(self, degree: float) -> str:
        if not np.isfinite(degree):
            return ""
        return format_lon(degree) if self.which == "x" else format_lat(degree)

    def __call__(self, value, pos=None):
        return self._text(self._degree(value))

    # Time O(t log t), space O(t): t ticks.
    def format_ticks(self, values):
        values = list(values)
        degrees = [self._degree(v) for v in values]
        step = self.renderer._graticule
        stride = self._stride(values)
        labels = []
        for degree in degrees:
            keep = (step and np.isfinite(degree)
                    and round(degree / step) % stride == 0)
            labels.append(self._text(degree) if keep else "")
        return labels

    # Time O(t log t), space O(t): t ticks.
    def _stride(self, values: list[float]) -> int:
        """Labels a whole number of grid lines apart, enough that the
        closest pair on screen (or in the saved file) does not touch."""
        if len(values) < 2:
            return 1
        ax = self.renderer.ax
        if self.which == "x":
            px = ax.transData.transform(
                np.column_stack([values, np.zeros(len(values))]))[:, 0]
        else:
            px = ax.transData.transform(
                np.column_stack([np.zeros(len(values)), values]))[:, 1]
        gaps = np.diff(np.sort(px))
        gaps = gaps[gaps > 0]
        if not len(gaps):
            return 1
        points_per_px = 72.0 / ax.figure.dpi
        ticks = (ax.xaxis if self.which == "x" else ax.yaxis).get_major_ticks()
        size = ticks[0].label1.get_fontsize() if ticks else 7.0
        ems = _WIDTH_EMS if self.which == "x" else _HEIGHT_EMS
        return label_stride(float(gaps.min()) * points_per_px, ems * size)
