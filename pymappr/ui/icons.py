"""The toolbar's line icons, in the manner of Apple's SF Symbols (which
may not be used outside Apple's platforms, so these are drawn here).

An icon is a list of strokes on a 24 x 24 grid. Windows and Linux get a
smooth picture of it; on macOS, whose canvas draws smooth lines by itself,
it is drawn straight on the canvas and so stays sharp on Retina screens.
"""

from __future__ import annotations

import tkinter as tk
from functools import lru_cache

from pymappr.ui.theme.images import Sketch

GRID = 24
STROKE = 1.6

_PLUS = ("line", [(18, 14.5), (18, 21.5)]), ("line", [(14.5, 18), (21.5, 18)])


def _magnifier(*inside) -> list:
    return [("ring", (3, 3, 17, 17)), ("line", [(15.2, 15.2), (21, 21)]),
            *inside]


ICONS: dict[str, list] = {
    # A sheet with rows, and a plus.
    "add-data": [
        ("line", [(11.5, 20.5), (4, 20.5), (4, 3.5), (20, 3.5), (20, 11.5)]),
        ("line", [(4, 9), (20, 9)]), ("line", [(4, 14.5), (11.5, 14.5)]),
        ("line", [(10, 9), (10, 20.5)]), *_PLUS],
    # A map pin, and a plus.
    "add-points": [
        ("line", [(10, 21), (6.2, 15.4), (4.4, 11.4), (4.2, 8.4),
                  (5.4, 5.4), (7.6, 3.6), (10, 3), (12.4, 3.6),
                  (14.6, 5.4), (15.8, 8.4), (15.6, 11.2)]),
        ("line", [(10, 21), (12.4, 17.6)]),
        ("ring", (7.6, 6.4, 12.4, 11.2)), *_PLUS],
    "home": [
        ("line", [(3, 11.5), (12, 3.5), (21, 11.5)]),
        ("line", [(5.5, 9.6), (5.5, 20.5), (18.5, 20.5), (18.5, 9.6)]),
        ("line", [(10, 20.5), (10, 14.5), (14, 14.5), (14, 20.5)])],
    "back": [("line", [(14.5, 5), (7.5, 12), (14.5, 19)])],
    "forward": [("line", [(9.5, 5), (16.5, 12), (9.5, 19)])],
    "pan": [
        ("line", [(12, 3), (12, 21)]), ("line", [(3, 12), (21, 12)]),
        ("line", [(9, 5.8), (12, 2.8), (15, 5.8)]),
        ("line", [(9, 18.2), (12, 21.2), (15, 18.2)]),
        ("line", [(5.8, 9), (2.8, 12), (5.8, 15)]),
        ("line", [(18.2, 9), (21.2, 12), (18.2, 15)])],
    # The corners of a frame around the area to zoom to.
    "zoom-area": [
        ("line", [(3.5, 8), (3.5, 3.5), (8, 3.5)]),
        ("line", [(16, 3.5), (20.5, 3.5), (20.5, 8)]),
        ("line", [(20.5, 16), (20.5, 20.5), (16, 20.5)]),
        ("line", [(8, 20.5), (3.5, 20.5), (3.5, 16)]),
        ("line", [(12, 8.5), (12, 15.5)]),
        ("line", [(8.5, 12), (15.5, 12)])],
    "zoom-out": _magnifier(("line", [(7, 10), (13, 10)])),
    "zoom-in": _magnifier(("line", [(7, 10), (13, 10)]),
                          ("line", [(10, 7), (10, 13)])),
    # The share symbol: an arrow leaving a box.
    "export": [
        ("line", [(8.5, 9.5), (5, 9.5), (5, 21), (19, 21), (19, 9.5),
                  (15.5, 9.5)]),
        ("line", [(12, 15), (12, 2.8)]),
        ("line", [(8.4, 6.2), (12, 2.6), (15.6, 6.2)])],
    # A window with its inspector on the left, at the bottom, and on the
    # right.
    "inspector-left": [
        ("line", [(3, 4.5), (21, 4.5), (21, 19.5), (3, 19.5), (3, 4.5)]),
        ("line", [(9.5, 4.5), (9.5, 19.5)]),
        ("line", [(5.4, 8), (7, 8)]), ("line", [(5.4, 11), (7, 11)])],
    "inspector-bottom": [
        ("line", [(3, 4.5), (21, 4.5), (21, 19.5), (3, 19.5), (3, 4.5)]),
        ("line", [(3, 13), (21, 13)]),
        ("line", [(5.4, 16.2), (7, 16.2)]),
        ("line", [(9.4, 16.2), (11, 16.2)])],
    "inspector": [
        ("line", [(3, 4.5), (21, 4.5), (21, 19.5), (3, 19.5), (3, 4.5)]),
        ("line", [(14.5, 4.5), (14.5, 19.5)]),
        ("line", [(17, 8), (18.6, 8)]), ("line", [(17, 11), (18.6, 11)])],
}


# Time and space O(s^2) once per picture, then O(1) while cached: s pixels a
# side.
@lru_cache(maxsize=256)
def _picture(name: str, color: str, size: int):
    """The finished picture, shared by every widget that shows it."""
    scale = size / GRID
    sketch = Sketch(size, size)
    for kind, shape in ICONS[name]:
        if kind == "ring":
            sketch.ring(*(v * scale for v in shape), color, STROKE * scale)
        else:
            sketch.line([(x * scale, y * scale) for x, y in shape], color,
                        STROKE * scale)
    return sketch


def draw(canvas: tk.Canvas, name: str, color: str, x: float, y: float,
         size: int, aqua: bool):
    """Draw icon *name* on *canvas* with its top left corner at (x, y).
    Returns the picture, which the caller must hold on to, or None."""
    if not aqua:
        photo = _picture(name, color, size).photo(canvas)
        canvas.create_image(x, y, image=photo, anchor="nw")
        return photo
    scale = size / GRID
    for kind, shape in ICONS[name]:
        if kind == "ring":
            box = [v * scale for v in shape]
            canvas.create_oval(x + box[0], y + box[1], x + box[2],
                               y + box[3], outline=color,
                               width=STROKE * scale)
        else:
            canvas.create_line(
                *(value for px, py in shape
                  for value in (x + px * scale, y + py * scale)),
                fill=color, width=STROKE * scale, capstyle="round",
                joinstyle="round")
    return None
