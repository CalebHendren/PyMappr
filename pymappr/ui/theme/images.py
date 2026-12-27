"""Smooth shapes for Tk, which draws none itself on Windows and Linux:
everything is painted large with Pillow and scaled down."""

from __future__ import annotations

import base64
import io
import tkinter as tk

from PIL import Image, ImageColor, ImageDraw

OVERSAMPLE = 6


def rgba(color: str, alpha: float = 1.0) -> tuple[int, int, int, int]:
    return (*ImageColor.getrgb(color)[:3], round(255 * alpha))


def to_photo(root, image: Image.Image) -> tk.PhotoImage:
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return tk.PhotoImage(master=root,
                         data=base64.b64encode(buffer.getvalue()))


class Sketch:
    """A transparent canvas of *width* x *height* pixels, drawn on in those
    units and read back smooth."""

    def __init__(self, width: int, height: int):
        self.size = (max(int(width), 1), max(int(height), 1))
        self._image = Image.new("RGBA", (self.size[0] * OVERSAMPLE,
                                         self.size[1] * OVERSAMPLE))
        self._draw = ImageDraw.Draw(self._image)

    @staticmethod
    def _up(values):
        return [value * OVERSAMPLE for value in values]

    def rounded(self, x0, y0, x1, y1, radius, fill) -> "Sketch":
        box = self._up((x0, y0, x1, y1))
        self._draw.rounded_rectangle(
            (box[0], box[1], box[2] - 1, box[3] - 1),
            radius=radius * OVERSAMPLE, fill=fill)
        return self

    def framed(self, x0, y0, x1, y1, radius, fill, border,
               width=1.0) -> "Sketch":
        """A rounded box with a border inside its edge."""
        self.rounded(x0, y0, x1, y1, radius, border)
        return self.rounded(x0 + width, y0 + width, x1 - width, y1 - width,
                            max(radius - width, 0), fill)

    def oval(self, x0, y0, x1, y1, fill) -> "Sketch":
        box = self._up((x0, y0, x1, y1))
        self._draw.ellipse((box[0], box[1], box[2] - 1, box[3] - 1),
                           fill=fill)
        return self

    def ring(self, x0, y0, x1, y1, color, width) -> "Sketch":
        self._draw.ellipse(self._up((x0, y0, x1, y1)), outline=color,
                           width=max(round(width * OVERSAMPLE), 1))
        return self

    # Time O(k + p), space O(k): k points, p pixels covered.
    def line(self, points, color, width) -> "Sketch":
        """A stroke with round ends and corners."""
        flat = [(x * OVERSAMPLE, y * OVERSAMPLE) for x, y in points]
        thick = max(round(width * OVERSAMPLE), 1)
        self._draw.line(flat, fill=color, width=thick, joint="curve")
        half = thick / 2
        for x, y in flat:
            self._draw.ellipse((x - half, y - half, x + half, y + half),
                               fill=color)
        return self

    # Time O(k + p), space O(k): k points, p pixels covered.
    def polygon(self, points, fill) -> "Sketch":
        self._draw.polygon([(x * OVERSAMPLE, y * OVERSAMPLE)
                            for x, y in points], fill=fill)
        return self

    def image(self) -> Image.Image:
        return self._image.resize(self.size, Image.Resampling.LANCZOS)

    def photo(self, root) -> tk.PhotoImage:
        return to_photo(root, self.image())
