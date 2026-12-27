"""Point styling: per-group color / marker / size used for map and legend."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from matplotlib.colors import to_rgb

__all__ = ["PointStyle", "MARKERS", "OPEN_SUFFIX", "open_form", "DEFAULT_PALETTE",
           "OKABE_ITO", "BLACK_AND_WHITE", "BLACK_AND_WHITE_NAME", "PALETTES",
           "DEFAULT_PALETTE_NAME", "palette_for", "POINT_EDGE_COLOR",
           "POINT_EDGE_WIDTH", "group_points", "default_styles",
           "attribute_style_maps", "style_by_attributes",
           "LEGIBLE_MARKER_LIMIT", "nests_within", "resolve_nesting",
           "owner_map", "marker_load", "apply_override", "ROW_SEP",
           "row_key", "PUBLICATION_POINT_EDGE"]

# How many distinct shapes stay tellable apart at map point sizes. MARKER_CYCLE
# runs much longer, but past roughly this many the tail (triangle down, thin
# diamond, octagon...) is guesswork in a crowded cluster, so the app says so
# rather than quietly drawing an unreadable map.
LEGIBLE_MARKER_LIMIT = 6

# Display name -> matplotlib marker. Every shape comes in a solid and an
# open (outline-only) version; openness is a fill style, not a different
# matplotlib marker, so both names map to the same marker code.
OPEN_SUFFIX = " (open)"

_BASE_MARKERS = {
    "Circle": "o",
    "Square": "s",
    "Triangle": "^",
    "Triangle down": "v",
    "Triangle left": "<",
    "Triangle right": ">",
    "Diamond": "D",
    "Thin diamond": "d",
    "Star": "*",
    "Plus": "P",
    "X": "X",
    "Pentagon": "p",
    "Hexagon": "h",
    "Octagon": "8",
    "Dot": ".",
}

MARKERS = dict(_BASE_MARKERS)
MARKERS.update({name + OPEN_SUFFIX: marker
                for name, marker in _BASE_MARKERS.items()})

# Marker cycle used when symbols vary per group (color-by grouping or the
# "vary symbols" option): visually distinct shapes first.
MARKER_CYCLE = ["Circle", "Square", "Triangle", "Diamond", "Star", "Plus",
                "X", "Pentagon", "Triangle down", "Hexagon", "Thin diamond",
                "Triangle left", "Octagon", "Triangle right"]

DEFAULT_PALETTE = [
    "#d62728", "#1f77b4", "#2ca02c", "#ff7f0e", "#9467bd",
    "#8c564b", "#e377c2", "#17becf", "#bcbd22", "#7f7f7f",
]

# Okabe-Ito: eight hues chosen to stay distinguishable under the common forms
# of colour-vision deficiency (about 1 in 12 men), which the default palette's
# adjacent red and green do not. Ordered so the first few stay far apart, since
# most maps use only a handful of groups.
OKABE_ITO = [
    "#0072b2", "#d55e00", "#009e73", "#cc79a7", "#e69f00",
    "#56b4e9", "#f0e442", "#000000",
]

# Black, white and grey: the look of a printed journal figure. White points
# only show with a dark outline, so pick this with a black Point outline.
BLACK_AND_WHITE = ["#000000", "#ffffff", "#808080"]

# Display name -> palette. The key is what projects and exported scripts
# store, so renaming one would orphan saved maps.
BLACK_AND_WHITE_NAME = "Black & white"
PALETTES = {
    "Default": DEFAULT_PALETTE,
    "Colourblind safe (Okabe-Ito)": OKABE_ITO,
    BLACK_AND_WHITE_NAME: BLACK_AND_WHITE,
}
DEFAULT_PALETTE_NAME = "Default"

# The outline drawn around filled markers (open markers outline in their own
# colour instead). White keeps overlapping points apart on a light map.
POINT_EDGE_COLOR = "#ffffff"
POINT_EDGE_WIDTH = 0.5
# The point half of the built-in "Standard" preset: a thin black outline, so
# the white points of the black & white palette still show (the legend half
# is pymappr.styling.legend.PUBLICATION_LEGEND).
PUBLICATION_POINT_EDGE = ("#000000", 0.6)


def palette_for(name: str | None) -> list[str]:
    """The palette *name* refers to, falling back to the default."""
    return PALETTES.get(name or "", DEFAULT_PALETTE)


@dataclass
class PointStyle:
    color: str = "#d62728"
    marker: str = "Circle"  # key into MARKERS
    size: float = 30.0      # matplotlib scatter area (points^2)
    # The inside of an open marker; None leaves it see-through. Type
    # localities are open and white, so they show over the filled symbols
    # of paratypes at the same spot instead of vanishing into them.
    fill: str | None = None

    @property
    def mpl_marker(self) -> str:
        return MARKERS.get(self.marker, "o")

    @property
    def is_open(self) -> bool:
        """Open markers draw only the outline in the style's color."""
        return self.marker.endswith(OPEN_SUFFIX)


# The inside of the open symbols that mark rows (see open_form).
OPEN_FILL = "#ffffff"
# The outline an open symbol takes instead of its own colour when that colour
# would vanish against OPEN_FILL - the white of the black & white palette.
OPEN_LIGHT_OUTLINE = "#000000"
# Relative luminance (0 black - 1 white) above which a colour is too light to
# outline a white-filled symbol.
OPEN_LIGHT_LUMINANCE = 0.85


def luminance(color: str) -> float:
    """The relative luminance of *color* (any matplotlib colour)."""
    r, g, b = to_rgb(color)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def open_form(style: PointStyle) -> PointStyle:
    """*style* as an open symbol marking a row: the outline of its symbol,
    in its colour and size, filled white so it shows on top of the filled
    symbols at the same place. A colour too light to see on white is
    outlined in black instead."""
    marker = style.marker if style.is_open else style.marker + OPEN_SUFFIX
    color = style.color
    try:
        if luminance(color) > OPEN_LIGHT_LUMINANCE:
            color = OPEN_LIGHT_OUTLINE
    except ValueError:
        pass  # not a colour matplotlib knows; draw it as given
    return PointStyle(color=color, marker=marker, size=style.size,
                      fill=OPEN_FILL)


# Legend rows are identified by a tagged key, so a value that appears in both
# the color and the symbol column cannot have one row's customization land on
# the other. NUL separates the parts because it cannot occur in a data value,
# unlike "/" or ":" which routinely do.
ROW_SEP = "\x00"


def row_key(kind: str, *parts: str) -> str:
    """A legend row's identity: ``row_key("pair", genus, species)``.

    *kind* is ``"group"`` (a group-by row), ``"color"``, ``"symbol"``, or
    ``"pair"`` (a nested key's leaf).
    """
    return ROW_SEP.join((kind,) + tuple(str(p) for p in parts))


def apply_override(style: PointStyle | None,
                   override: dict | None) -> PointStyle | None:
    """*style* with any color/marker/size the user pinned for that legend row.

    Absent fields mean "whatever the styling rules worked out", which is what
    keeps a row the user only renamed following a palette change it never
    asked to opt out of.
    """
    if not override or style is None:
        return style
    return PointStyle(
        color=override.get("color") or style.color,
        marker=override.get("marker") or style.marker,
        size=float(override.get("size") or style.size))


# What group_points calls the rows whose name column is empty.
BLANK_GROUP = "(blank)"


# Time O(n log n + n c), space O(n c): n rows of c columns, however many
# values.
def split_rows(frame: pd.DataFrame, values) -> list:
    """(value, rows) for each distinct one of *values*, which has one entry
    per row of *frame*: values in order of first appearance, and each one's
    rows in file order.

    The rows are numbered by value and sorted once, so the cost is that of
    one sort however many values there are. Picking each value's rows out of
    the whole frame in turn costs rows x values, which takes minutes for a
    few thousand species."""
    number: dict = {}
    owner = np.fromiter((number.setdefault(value, len(number))
                         for value in values), dtype=np.intp,
                        count=len(frame))
    ordered = frame.iloc[np.argsort(owner, kind="stable")]
    ends = np.cumsum(np.bincount(owner, minlength=len(number))).tolist()
    return [(value, ordered.iloc[start:end])
            for value, start, end in zip(number, [0, *ends], ends)]


# Time O(n log n + n c), space O(n c): n rows of c columns, however many
# groups.
def group_points(frame: pd.DataFrame, group_by: str | None):
    """Split a point frame into ordered (label, sub_frame) pairs.

    *group_by* is a name column key (``"name1"``, ``"name2"``, ``"name3"``,
    ...) or ``None`` (single group). Groups are ordered by first appearance
    in the file.
    """
    if frame.empty:
        return []
    if group_by is None or group_by not in frame.columns:
        return [("All points", frame)]
    return [(label if label else BLANK_GROUP, sub) for label, sub
            in split_rows(frame, frame[group_by].fillna(""))]


# Time and space O(g): g labels.
def default_styles(labels: list[str],
                   color_keys: list[str] | None = None,
                   vary_symbols: bool = False,
                   palette_offset: int = 0,
                   palette: list[str] | None = None) -> dict[str, PointStyle]:
    """Assign default styles to the given group labels.

    Without *color_keys*, palette colors are assigned round-robin and every
    group uses a circle (symbols also cycle if *vary_symbols* is set).

    With *color_keys* (one value per label, e.g. the "Color by" column),
    groups sharing a color key share a color - Felines one color, Canines
    another - while the symbol cycles within each color, so domestic cats,
    lions and cheetahs each get their own shape.

    *palette_offset* starts the color rotation further into the palette,
    so several datasets shown on one map get distinct default colors.
    *palette* overrides the colors themselves (see :data:`PALETTES`).
    """
    palette = palette or DEFAULT_PALETTE
    if color_keys is None:
        return {
            label: PointStyle(
                color=palette[(i + palette_offset) % len(palette)],
                marker=(MARKER_CYCLE[i % len(MARKER_CYCLE)]
                        if vary_symbols else "Circle"))
            for i, label in enumerate(labels)
        }

    color_order = {key: index for index, key
                   in enumerate(dict.fromkeys(color_keys))}
    seen_in_color: dict[str, int] = {}
    styles: dict[str, PointStyle] = {}
    for label, key in zip(labels, color_keys):
        # Shapes start again with each palette colour, not with each colour
        # group: with more groups than colours, two groups share one, and
        # their members must not look alike.
        color = palette[(color_order[key] + palette_offset)
                        % len(palette)]
        shape_idx = seen_in_color.get(color, 0)
        seen_in_color[color] = shape_idx + 1
        styles[label] = PointStyle(
            color=color,
            marker=MARKER_CYCLE[shape_idx % len(MARKER_CYCLE)])
    return styles


# Time O(n log n), space O(n): n rows.
def nests_within(frame: pd.DataFrame, outer_key: str | None,
                 inner_key: str | None) -> bool:
    """True when every value of *inner_key* occurs under exactly one value of
    *outer_key* - a hierarchy (genus/species), not a cross-product.

    Nesting is what makes it safe to reuse shapes across color groups and to
    draw the legend as one nested list instead of two independent keys.
    """
    if not outer_key or not inner_key or frame.empty:
        return False
    if outer_key not in frame.columns or inner_key not in frame.columns:
        return False
    outer = frame[outer_key].fillna("")
    inner = frame[inner_key].fillna("")
    return bool(outer.groupby(inner.values).nunique().max() <= 1)


# Time O(n log n), space O(n) in "auto", else O(1): n rows.
def resolve_nesting(frame: pd.DataFrame, color_key: str | None,
                    symbol_key: str | None, mode: str = "auto") -> bool:
    """Whether to treat the two columns as a hierarchy, honouring the user's
    choice: ``"auto"`` detects it, ``"always"`` forces it, ``"never"`` refuses.

    Every caller that cares about nesting goes through here, so the map's
    shape assignment and the legend's layout can never disagree about it.
    Forcing it on genuinely crossed data is allowed - the reader is warned
    elsewhere - but it still needs two columns to nest.
    """
    if not color_key or not symbol_key or frame.empty:
        return False
    if color_key not in frame.columns or symbol_key not in frame.columns:
        return False
    if mode == "never":
        return False
    if mode == "always":
        return True
    return nests_within(frame, color_key, symbol_key)


# Time O(n), space O(n): n rows.
def owner_map(frame: pd.DataFrame, symbol_key: str, color_key: str) -> dict:
    """Symbol value -> the color group it belongs to, first occurrence wins.

    Under real nesting each symbol value has exactly one color, so the rule
    never bites. It only matters when nesting is forced onto crossed data,
    where taking the first occurrence makes the result depend on file order
    rather than on which row happened to be read last.
    """
    owner: dict = {}
    for symbol, color in zip(frame[symbol_key].fillna(""),
                             frame[color_key].fillna("")):
        owner.setdefault(symbol, color)
    return owner


# Time O(n log n), space O(n): n rows.
def marker_load(frame: pd.DataFrame, color_key: str | None,
                symbol_key: str | None, hierarchy: str = "auto",
                palette: list[str] | None = None) -> int:
    """How many shapes the reader has to tell apart on the map.

    Under nesting that is the largest number of symbol values drawn in any
    one color (shapes restart per palette color); otherwise every symbol
    value needs its own shape. Compare against :data:`LEGIBLE_MARKER_LIMIT`.
    """
    if not symbol_key or symbol_key not in frame.columns or frame.empty:
        return 0
    symbols = frame[symbol_key].fillna("")
    if not resolve_nesting(frame, color_key, symbol_key, hierarchy):
        return int(symbols.nunique())
    size = len(palette or DEFAULT_PALETTE)
    shade = {value: index % size for index, value
             in enumerate(dict.fromkeys(frame[color_key].fillna("")))}
    owner = owner_map(frame, symbol_key, color_key)
    load: dict[int, int] = {}
    for value in symbols.unique():
        color = shade[owner[value]]
        load[color] = load.get(color, 0) + 1
    return max(load.values())


# Time O(n log n), space O(n): n rows.
def attribute_style_maps(frame: pd.DataFrame, color_key: str | None,
                         symbol_key: str | None, hierarchy: str = "auto",
                         palette: list[str] | None = None):
    """Value -> color and value -> marker maps for two-attribute styling.

    Colors are assigned to the *color_key* column's values (round-robin
    through the palette) and markers to the *symbol_key* column's values,
    both ordered by first appearance. Deriving these from the full dataset
    keeps the legend and colors stable while points are filtered. Either
    key may be None, giving an empty map for that channel.

    When the symbol column nests inside the color column the marker cycle
    restarts for each color group, exactly as :func:`default_styles` does for
    group-by mode: three genera of three species each then need three shapes
    rather than nine, and the colors keep the pairs apart. A flat map still
    describes that, because nesting means each symbol value has exactly one
    color - so the render path needs no notion of the hierarchy at all.
    """
    palette = palette or DEFAULT_PALETTE
    color_map: dict[str, str] = {}
    if color_key and color_key in frame.columns:
        for value in dict.fromkeys(frame[color_key].fillna("")):
            color_map[value] = palette[len(color_map) % len(palette)]
    symbol_map: dict[str, str] = {}
    if symbol_key and symbol_key in frame.columns:
        nested = resolve_nesting(frame, color_key, symbol_key, hierarchy)
        # Shapes may only repeat when a color tells the repeats apart.
        owner = (owner_map(frame, symbol_key, color_key)
                 if nested else {})
        seen_in_color: dict[str, int] = {}
        for value in dict.fromkeys(frame[symbol_key].fillna("")):
            # By colour rather than by group, as in default_styles.
            color = color_map.get(owner.get(value), "")
            index = seen_in_color.get(color, 0)
            seen_in_color[color] = index + 1
            symbol_map[value] = MARKER_CYCLE[index % len(MARKER_CYCLE)]
    return color_map, symbol_map


# Time O(n log n + n c), space O(n c): n rows of c columns, however many
# combinations.
def style_by_attributes(frame: pd.DataFrame, color_key: str | None,
                        symbol_key: str | None,
                        color_map: dict[str, str],
                        symbol_map: dict[str, str],
                        overrides: dict | None = None,
                        nested: bool = False,
                        palette: list[str] | None = None):
    """Split *frame* into render groups by (color value, symbol value).

    Returns ``(label, PointStyle, sub_frame)`` for each distinct
    combination present, colored/marked from *color_map*/*symbol_map*. One
    scatter call per combination keeps rendering fast even with hundreds of
    species, while the legend is built separately from the two maps so it
    stays compact.

    *overrides* are the per-legend-row customizations, applied here as well
    as in the legend so a restyled row still describes its points. Which row
    governs a combination depends on the shape of the key: under a nested
    key the leaf row owns the whole combination, while a crossed key takes
    the color from its color row and the shape from its symbol row.
    """
    if frame.empty:
        return []
    overrides = overrides or {}
    ckey = color_key if (color_key and color_key in frame.columns) else None
    skey = symbol_key if (symbol_key and symbol_key in frame.columns) else None
    blank = [""] * len(frame)
    cvals = frame[ckey].fillna("") if ckey else blank
    svals = frame[skey].fillna("") if skey else blank
    default_color = (next(iter(color_map.values()), None)
                     or (palette or DEFAULT_PALETTE)[0])
    groups = []
    for (cval, sval), sub in split_rows(frame, zip(cvals, svals)):
        label = " / ".join(p for p in (cval, sval) if p) or "All points"
        style = PointStyle(color=color_map.get(cval, default_color),
                           marker=symbol_map.get(sval, "Circle"))
        if overrides:
            style = _override_for(style, overrides, cval, sval, nested,
                                  has_color_key=ckey is not None)
        groups.append((label, style, sub))
    return groups


def _override_for(style: PointStyle, overrides: dict, cval: str, sval: str,
                  nested: bool, has_color_key: bool = True) -> PointStyle:
    """Apply whichever legend row's customization governs this combination."""
    if nested:
        # The row heading a block names its colour, so its children wear it
        # unless one was given a colour of its own.
        heading = overrides.get(row_key("color", cval)) or {}
        style = PointStyle(color=heading.get("color") or style.color,
                           marker=style.marker, size=style.size)
        return apply_override(style, overrides.get(row_key("pair", cval,
                                                           sval)))
    # Crossed: color comes from the color row, shape and size from the
    # symbol row, exactly as the two independent keys show them. A color
    # set on the symbol row only reaches the points when no color key
    # exists to defer to.
    base = style
    style = apply_override(style, overrides.get(row_key("symbol", sval)))
    if has_color_key:
        style = PointStyle(color=base.color, marker=style.marker,
                           size=style.size)
    color = (overrides.get(row_key("color", cval)) or {}).get("color")
    return PointStyle(color=color or style.color, marker=style.marker,
                      size=style.size)
