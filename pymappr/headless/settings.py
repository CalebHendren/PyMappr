"""Every map setting by name: its default, and what it can be set to.

A setting's name is its path in a project file, joined with dots:
``map.projection``, ``map.lines.rivers``, ``legend.order``, ``point_alpha``.
"""

from __future__ import annotations

import copy
import difflib
import math
import re
from dataclasses import dataclass

from pymappr.export.image import AS_ON_SCREEN, parse_print_width
from pymappr.geo.layers import CONTINENT_EXTENTS
from pymappr.geo.projections import PROJECTIONS
from pymappr.renderer.tables import (FILL_LAYERS, LABEL_STYLES, LINE_LAYERS,
                                     POINT_LAYERS)
from pymappr.styling.choices import (GRATICULE_CHOICES, INSET_REGION_LABELS,
                                     ORIENTATION_LABELS, legend_fields)
from pymappr.styling.decorations import (COMPASS_STYLES, CORNERS,
                                         INSET_OCEANS, INSET_PROJECTIONS,
                                         LENGTH_MODES, SCALE_STYLES,
                                         SCALE_UNITS, CompassOptions,
                                         InsetOptions, ScaleBarOptions)
from pymappr.styling.legend import LegendOptions
from pymappr.styling.styles import (DEFAULT_PALETTE_NAME, PALETTES,
                                    POINT_EDGE_COLOR, POINT_EDGE_WIDTH)

__all__ = ["MapError", "Setting", "SETTINGS", "default_state",
           "find_settings", "get_setting", "read_value", "put_setting"]


class MapError(ValueError):
    """Something the caller can put right: a setting, a value, a file or a
    column that is not there."""


def default_state() -> dict:
    """What a new project stores, less its data and its view."""
    return {
        "map": {
            "projection": "Equirectangular", "proj_lon0": "",
            "proj_lat0": "", "basemap": "simple", "continent": "World",
            "orientation": "Landscape", "compass": False,
            "compass_options": CompassOptions().to_dict(),
            "scale_bar": ScaleBarOptions().to_dict(),
            "inset": InsetOptions().to_dict(),
            "palette": DEFAULT_PALETTE_NAME, "graticule": "Off",
            "hide_grid_labels": False, "line_width": 1.0, "dpi": "200",
            "export_width": AS_ON_SCREEN, "ocean": "none",
            "lake_fill": "none", "bathymetry": False,
            "capitals_only": False,
            "lines": {key: key == "countries" for key in LINE_LAYERS
                      if key != "continents"},
            "fills": dict.fromkeys(FILL_LAYERS, False),
            # The app shows the capitals through capitals_only instead.
            "points": {key: False for key in POINT_LAYERS
                       if key != "capitals"},
            "labels": dict.fromkeys(LABEL_STYLES, False),
        },
        "legend": {**LegendOptions().to_dict(), "draggable": False,
                   "anchor": None},
        "point_alpha": 1.0,
        "point_edge": {"color": POINT_EDGE_COLOR, "width": POINT_EDGE_WIDTH},
    }


@dataclass(frozen=True)
class Setting:
    """One setting. *kind* is choice, yes/no, number, whole number, color
    or text; *optional* ones also take nothing, for automatic."""

    name: str
    kind: str
    default: object
    choices: tuple = ()
    low: float | None = None
    high: float | None = None
    optional: bool = False
    help: str = ""

    @property
    def path(self) -> list[str]:
        return self.name.split(".")

    def takes(self) -> str:
        """What it can be set to, in words."""
        if self.kind == "choice":
            text = " | ".join(str(choice) for choice in self.choices)
        elif self.low is not None:
            text = f"{self.kind} {self.low:g} to {self.high:g}"
        else:
            text = self.kind
        return text + (" | automatic" if self.optional else "")


_CHOICES = {
    "map.projection": PROJECTIONS,
    "map.basemap": ["simple", "relief", "relief_alt", "relief_grey",
                    "blue_marble"],
    "map.continent": list(CONTINENT_EXTENTS),
    "map.orientation": list(ORIENTATION_LABELS),
    "map.palette": list(PALETTES),
    "map.graticule": list(GRATICULE_CHOICES),
    "map.ocean": ["none", "grey", "blue"],
    "map.lake_fill": ["none", "grey", "blue"],
    "map.compass_options.position": CORNERS,
    "map.compass_options.style": COMPASS_STYLES,
    "map.scale_bar.position": CORNERS,
    "map.scale_bar.units": SCALE_UNITS,
    "map.scale_bar.style": SCALE_STYLES,
    "map.scale_bar.length_mode": LENGTH_MODES,
    "map.inset.position": CORNERS,
    "map.inset.region": list(INSET_REGION_LABELS.values()),
    "map.inset.projection": INSET_PROJECTIONS,
    "map.inset.ocean": INSET_OCEANS,
}
_RANGES = {
    "map.proj_lon0": (-180, 180), "map.proj_lat0": (-90, 90),
    "map.line_width": (0.25, 3), "map.dpi": (10, 2400),
    "map.compass_options.size": (0.5, 3),
    "map.scale_bar.fixed_length": (0.001, 1e6),
    "map.inset.size": (0.1, 0.6), "map.inset.zoom_out": (2, 50),
    "map.inset.lon_min": (-360, 360), "map.inset.lon_max": (-360, 360),
    "map.inset.lat_min": (-90, 90), "map.inset.lat_max": (-90, 90),
    "point_alpha": (0.1, 1), "point_edge.width": (0, 3),
}
_OPTIONAL = {"map.proj_lon0", "map.proj_lat0", "map.scale_bar.fixed_length",
             "map.inset.lon_min", "map.inset.lon_max", "map.inset.lat_min",
             "map.inset.lat_max", "legend.title", "legend.handle_text_pad"}
# Where the user last dragged something, how the window takes the mouse,
# and what the app itself has no control for: not settings to make.
_HIDDEN = {"map.compass", "map.scale_bar.anchor_x", "map.scale_bar.anchor_y",
           "map.scale_bar.draggable", "map.scale_bar.segments",
           "map.scale_bar.width", "map.scale_bar.fontsize",
           "map.scale_bar.color", "map.compass_options.color",
           "map.inset.anchor_x", "map.inset.anchor_y", "map.inset.draggable",
           "legend.draggable", "legend.anchor"}
_HELP = {
    "map.proj_lon0": "map centre (Globe and Lambert projections)",
    "map.proj_lat0": "map centre (Globe and Lambert projections)",
    "map.continent": "the area shown when the map is not framed on the data",
    "map.graticule": "grid lines and their spacing",
    "map.dpi": "for saved images",
    "map.export_width": f"\"{AS_ON_SCREEN}\", or a print width in cm",
    "map.inset.region": "state and country follow the map; custom needs "
                        "lon_min, lon_max, lat_min and lat_max",
    "map.inset.zoom_out": "for region around: times the map's area",
    "map.capitals_only": "of the cities layer",
    "legend.title": "automatic is the name of the Group by column",
}


# Time O(d s), space O(d): s settings, nested d deep.
def _leaves(tree: dict, prefix: str = ""):
    for key, value in tree.items():
        if isinstance(value, dict):
            yield from _leaves(value, f"{prefix}{key}.")
        else:
            yield prefix + key, value


# Time and space O(s): s settings and their choices.
def _build() -> dict[str, Setting]:
    choices, ranges = dict(_CHOICES), dict(_RANGES)
    for field, kind, extra in legend_fields():
        if kind == "combo":
            choices[f"legend.{field}"] = list(extra)
        elif kind == "choice":
            choices[f"legend.{field}"] = list(extra.values())
        elif kind == "number":
            ranges[f"legend.{field}"] = extra[:2]
    settings = {}
    for name, default in _leaves(default_state()):
        if name in _HIDDEN:
            continue
        low, high = ranges.get(name, (None, None))
        if name in choices:
            kind = "choice"
        elif isinstance(default, bool):
            kind = "yes/no"
        elif isinstance(default, int):
            kind = "whole number"
        elif low is not None:
            kind = "number"
        elif name.endswith("color"):
            kind = "color"
        else:
            kind = "text"
        settings[name] = Setting(
            name, kind, default, tuple(choices.get(name, ())), low, high,
            name in _OPTIONAL, _HELP.get(name, ""))
    return settings


SETTINGS = _build()

_YES = {"yes", "true", "on", "1"}
_NO = {"no", "false", "off", "0"}
_AUTOMATIC = {"", "none", "automatic", "auto", "null"}


# Time O(1) for a known name, else O(s l^2) to find near ones; space O(s): s
# settings with names of l characters.
def _named(name: str) -> Setting:
    setting = SETTINGS.get(name)
    if setting is None:
        near = difflib.get_close_matches(name, SETTINGS, 3, 0.5) or [
            known for known in SETTINGS
            if known.rsplit(".", 1)[-1] == name.rsplit(".", 1)[-1]][:3]
        raise MapError(f"no setting called {name!r}"
                           + (f"; did you mean {' or '.join(near)}?"
                              if near else ""))
    return setting


# Time O(c), space O(s): c characters in the names and choices of s settings.
def find_settings(text: str = "") -> list[Setting]:
    """The settings with *text* in their name or their choices."""
    wanted = text.lower()
    return [setting for setting in SETTINGS.values()
            if wanted in setting.name.lower()
            or any(wanted in str(c).lower() for c in setting.choices)]


def get_setting(state: dict, name: str):
    node = state
    for key in _named(name).path:
        node = node[key]
    return node


# Time and space O(c): c choices.
def _pick(setting: Setting, value):
    """The choice *value* names, in any case and with or without a degree
    sign ("10" for a 10 degree grid). "false" and "none" both name the Off
    choice, where one exists."""
    text = str(value).strip().lower()
    known = {str(choice).lower(): choice for choice in setting.choices}
    if text in ("false", "none") and "off" in known:
        text = "off"
    for candidate in (text, text + "\N{DEGREE SIGN}"):
        if candidate in known:
            return known[candidate]
    starts = [choice for low, choice in known.items()
              if text and low.startswith(text)]
    if len(starts) == 1:        # "Globe" for "Globe (Orthographic)"
        return starts[0]
    raise MapError(f"{setting.name} cannot be {value!r}; "
                       f"choose {setting.takes()}")


def read_value(name: str, value):
    """*value*, which may be text from a command line, as the setting
    *name* stores it. Raises MapError when it will not do."""
    setting = _named(name)
    text = "" if value is None else str(value).strip()
    if setting.optional and text.lower() in _AUTOMATIC:
        return "" if setting.default == "" else None
    if setting.kind == "choice":
        return _pick(setting, value)
    if setting.kind == "yes/no":
        if text.lower() in _YES:
            return True
        if text.lower() in _NO:
            return False
        raise MapError(f"{name} is yes or no, not {value!r}")
    if setting.kind == "color":
        from matplotlib.colors import is_color_like, to_hex

        if not is_color_like(text):
            raise MapError(f"{name} cannot be {value!r}; give a color "
                               "such as #d62728 or red")
        return to_hex(text)
    if name == "map.export_width":
        try:
            parse_print_width(text)
        except ValueError as exc:
            raise MapError(f"{name}: {exc}") from None
        return text
    if setting.low is None:
        return str(value) if value is not None else ""
    try:
        number = float(text)
    except ValueError:
        number = math.nan
    if not setting.low <= number <= setting.high or (
            setting.kind == "whole number" and number != int(number)):
        raise MapError(f"{name} cannot be {value!r}; "
                           f"give a {setting.takes()}")
    if isinstance(setting.default, str):    # kept as typed in the app
        return f"{number:g}"
    return int(number) if setting.kind == "whole number" else number


def put_setting(state: dict, name: str, value) -> None:
    """Change one setting of *state*, checked."""
    value = read_value(name, value)
    node = state
    *folders, last = _named(name).path
    for key in folders:
        node = node[key]
    node[last] = value
    if name == "map.compass_options.show":
        # An older project has only the bare flag, and it wins.
        state["map"]["compass"] = value
    elif name == "map.palette" and "#ffffff" in PALETTES[value]:
        # As in the app: white points vanish inside a white outline.
        if state["point_edge"]["color"].lower() in ("#ffffff", "white"):
            state["point_edge"]["color"] = "#000000"


# Time and space O(s): the size of the stored state.
def merged(state: dict) -> dict:
    """A stored *state* over the defaults, so nothing is missing from one
    saved by an older PyMappr."""
    result = default_state()
    _merge(result, state)
    stored = dict(state.get("map") or {})
    if result["map"]["basemap"] == "satellite":
        result["map"]["basemap"] = "relief"
    compass = result["map"]["compass_options"]
    if "compass" in stored:
        compass["show"] = bool(stored["compass"])
    result["map"]["compass"] = compass["show"]
    legend = LegendOptions.from_dict(result["legend"]).to_dict()
    for name, value in legend.items():
        result["legend"][name] = _within(SETTINGS[f"legend.{name}"], value)
    return result


# Time and space O(s): the size of the stored state.
def _merge(into: dict, stored: dict) -> None:
    for key, value in stored.items():
        if key not in into:
            continue
        if isinstance(into[key], dict):
            if isinstance(value, dict):
                _merge(into[key], value)
        else:
            into[key] = copy.deepcopy(value)


def _within(setting: Setting, value):
    """A stored value as the app's own controls would show it: clamped to
    the range, and the default for a choice that no longer exists."""
    if setting.kind == "choice" and value not in setting.choices:
        return setting.default
    if setting.low is not None and value is not None:
        return type(value)(min(max(value, setting.low), setting.high))
    return value


def parse_assignment(text: str) -> tuple[str, str]:
    """("map.basemap", "relief") from ``map.basemap=relief``."""
    match = re.match(r"\s*([\w.]+)\s*=(.*)$", text, re.S)
    if not match:
        raise MapError(f"expected NAME=VALUE, got {text!r}")
    return match.group(1), match.group(2).strip()
