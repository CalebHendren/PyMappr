"""The image formats a map can be saved in, and its size in print."""

from __future__ import annotations

import re

# (label, short format key, default extension). The key is what the
# renderer dispatches on; the extension seeds the save dialog.
FORMATS = [
    ("PNG image", "png", ".png"),
    ("JPEG image", "jpg", ".jpg"),
    ("TIFF image", "tiff", ".tif"),
    ("PDF document", "pdf", ".pdf"),
    ("SVG vector", "svg", ".svg"),
    ("WebP image", "webp", ".webp"),
]
# Vector formats scale without pixels, so DPI only affects any embedded
# raster and there is no fixed output resolution to report.
VECTOR_FORMATS = {"pdf", "svg"}
DPI_CHOICES = ["100", "150", "200", "300", "600"]

# Print widths, label -> centimetres (None = the on-screen size). Zootaxa
# and Phytotaxa set figures within a 17 x 25 cm area; 8 cm is a common
# single column. A width can also be typed in centimetres.
AS_ON_SCREEN = "As on screen"
JOURNAL_PAGE_WIDTH = "17 cm (Zootaxa / Phytotaxa page)"
PRINT_WIDTHS = {AS_ON_SCREEN: None, JOURNAL_PAGE_WIDTH: 17.0,
                "8 cm (one column)": 8.0}
# The resolution and print width of the built-in "Standard" preset, a
# Zootaxa / Phytotaxa figure (its point and legend halves are
# pymappr.styling.styles.PUBLICATION_POINT_EDGE and
# pymappr.styling.legend.PUBLICATION_LEGEND).
PUBLICATION_DPI = "600"
PUBLICATION_WIDTH = JOURNAL_PAGE_WIDTH


def parse_print_width(text: str) -> float | None:
    """Centimetres for a print-width choice or a typed width ("12",
    "12.5 cm", "12,5"); None for the on-screen size. Raises ValueError
    for anything else, or a width outside 1-100 cm."""
    text = str(text).strip()
    if not text or text == AS_ON_SCREEN:
        return None
    if text in PRINT_WIDTHS:
        return PRINT_WIDTHS[text]
    match = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*(?:cm)?", text, re.I)
    if not match:
        raise ValueError(f"not a width in cm: {text!r}")
    value = float(match.group(1).replace(",", "."))
    if not 1.0 <= value <= 100.0:
        raise ValueError(f"width out of range: {text!r}")
    return value
