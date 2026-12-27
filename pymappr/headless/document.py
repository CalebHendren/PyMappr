"""One map, made without the window: its data, its settings and its files."""

from __future__ import annotations

import copy
import io
import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import is_color_like, to_hex
from matplotlib.figure import Figure

from pymappr.export import codegen
from pymappr.export.config import DEFAULT_FIGSIZE
from pymappr.export.image import (FORMATS, PUBLICATION_DPI, PUBLICATION_WIDTH,
                                  parse_print_width)
from pymappr.files import presets, projects
from pymappr.files.coords import (CoordinateError, parse_latitude,
                                  parse_longitude)
from pymappr.files.data_loader import (ColumnMapping, PointDataset,
                                       build_dataset, build_manual_dataset,
                                       combine_name_columns, far_points,
                                       guess_mapping, has_coordinate_names,
                                       list_sheets, open_table,
                                       read_table)
from pymappr.files.projects import DatasetEntry
from pymappr.geo.layers import LayerStore
from pymappr.geo.projections import (default_origin, has_custom_origin,
                                     normalize_origin)
from pymappr.headless.settings import (SETTINGS, MapError, default_state,
                                       get_setting, merged, put_setting)
from pymappr.renderer import MapRenderer
from pymappr.renderer.geometry import points_extent
from pymappr.styling.choices import GRATICULE_CHOICES, ORIENTATION_LABELS
from pymappr.styling.decorations import (CompassOptions, InsetOptions,
                                         ScaleBarOptions)
from pymappr.styling.layout import (column_key, column_values, editor_rows,
                                    layout_points,
                                    legend_warning, publication_style,
                                    with_default_title)
from pymappr.styling.legend import LegendOptions
from pymappr.styling.styles import (BLACK_AND_WHITE_NAME, MARKERS,
                                    PUBLICATION_POINT_EDGE, palette_for,
                                    row_key)

__all__ = ["MapDocument", "MapError", "FileLook", "look_at_file",
           "OUTPUT_EXTENSIONS"]

# Extension -> renderer format key.
_IMAGES = {".jpeg": "jpg", ".tiff": "tiff",
           **{ext: key for _label, key, ext in FORMATS}}
_CODE = {ext.lower(): language
         for language, ext in codegen.CODE_EXTENSIONS.items()}
OUTPUT_EXTENSIONS = (*_IMAGES, *_CODE, projects.PROJECT_EXTENSION)

# Changing one of these moves the map's coordinates, so a stored view no
# longer means the same place.
_FRAMING = {"map.projection", "map.proj_lon0", "map.proj_lat0",
            "map.orientation"}
_MAX_PROBLEMS = 5


def _few(problems: list[str]) -> str:
    shown = "; ".join(problems[:_MAX_PROBLEMS])
    more = len(problems) - _MAX_PROBLEMS
    return shown + (f"; and {more} more" if more > 0 else "")


# Time and space O(k): k names.
def _pick_name(wanted: str, names, what: str) -> str:
    """The one of *names* that *wanted* is, in any case."""
    names = [str(name) for name in names]
    wanted = str(wanted).strip()
    if wanted in names:
        return wanted
    same = [name for name in names if name.lower() == wanted.lower()]
    if len(same) == 1:
        return same[0]
    raise MapError(f"no {what} called {wanted!r}; there is "
                   + (", ".join(names) if names else "none"))


# ------------------------------------------------------------- data files

@dataclass
class FileLook:
    """A data file as it would be read, before it is put on a map."""

    path: str
    sheets: list[str]
    sheet: str | None
    headers: bool
    frame: pd.DataFrame
    mapping: ColumnMapping | None       # None: no coordinates to be found
    dataset: PointDataset | None
    problem: str = ""


def _read(path: str | Path, sheet: str | None,
          headers: bool | None) -> tuple[pd.DataFrame, bool, list, str | None]:
    path = str(Path(path).expanduser())
    if not Path(path).is_file():
        raise MapError(f"no such file: {path}")
    try:
        sheets = list_sheets(path)
        if sheet and sheets:
            sheet = _pick_name(sheet, sheets, "sheet")
        elif sheet:
            raise MapError(f"{path} is not a workbook, so it has no sheets")
        elif sheets:
            sheet = sheets[0]
        if headers is None:
            frame, headers = open_table(path, sheet)
        else:
            frame = read_table(path, headers=headers, sheet=sheet)
    except MapError:
        raise
    except Exception as exc:  # noqa: BLE001 - whatever the reader dislikes
        raise MapError(f"could not read {path}: {exc}") from exc
    return frame, headers, sheets, sheet


def look_at_file(path: str | Path, sheet: str | None = None,
                 headers: bool | None = None) -> FileLook:
    """Read a data file and work out what its columns are."""
    frame, headers, sheets, sheet = _read(path, sheet, headers)
    look = FileLook(str(path), sheets, sheet, headers, frame, None, None)
    try:
        look.mapping = guess_mapping(frame)
        look.mapping.header_row = headers
        look.dataset = build_dataset(frame, look.mapping, str(path))
    except ValueError as exc:
        look.problem = str(exc)
    return look


# Time O(n k), space O(n): n rows, k columns joined.
def _joined(frame: pd.DataFrame, columns: list[str]) -> tuple[str, pd.Series]:
    """The column that combining *columns* makes, as combine_name_columns
    names and fills it."""
    columns = [_pick_name(column, frame.columns, "column")
               for column in columns]
    return " ".join(columns), pd.Series(
        [" ".join(part.strip() for part in row if part.strip())
         for row in frame[columns].itertuples(index=False)],
        index=frame.index, dtype=object)


# Time and space O(n c): n rows, c columns.
def _only(frame: pd.DataFrame, where: dict, headers: bool,
          combine: list[str] | None = None) -> pd.DataFrame:
    """The rows whose columns, or the one that *combine* makes, hold one of
    the wanted values, still knowing which line of the file each came from."""
    lines = frame.attrs.get("source_lines")
    if lines is None or len(lines) != len(frame):
        first = 2 if headers else 1
        lines = range(first, len(frame) + first)
    columns = {str(name): frame[name] for name in frame.columns}
    if combine:
        name, joined = _joined(frame, combine)
        columns.setdefault(name, joined)
    keep = pd.Series(True, index=frame.index)
    for column, values in where.items():
        column = _pick_name(column, columns, "column")
        values = [values] if isinstance(values, str) else values
        wanted = {str(value).strip() for value in values}
        keep &= columns[column].str.strip().isin(wanted)
    kept = frame[keep]
    kept.attrs = {**frame.attrs,
                  "source_lines": [line for line, good in zip(lines, keep)
                                   if good]}
    if not len(kept):
        raise MapError("no rows where " + " and ".join(
            f"{column} is " + (values if isinstance(values, str)
                               else " or ".join(map(str, values)))
            for column, values in where.items()))
    return kept


def preset_names() -> list[str]:
    """The presets there are to apply, as the app lists them."""
    saved = [name for name, _path in presets.list_presets()]
    built_in = [] if presets.built_in_deleted() else [presets.BUILT_IN_PRESET]
    return list(dict.fromkeys([*built_in, *saved]))


def _saved_size(view: dict) -> tuple[float, float] | None:
    """The size in inches a project was saved at, if it says."""
    size = view.get("size")
    if (isinstance(size, (list, tuple)) and len(size) == 2
            and all(isinstance(v, (int, float)) and 1 <= v <= 100
                    for v in size)):
        return float(size[0]), float(size[1])
    return None


# Time O(c^3 + n c), space O(n c): c name columns, n rows.
def _join_again(entry: DatasetEntry, wanted: str) -> None:
    """Make the column *wanted* if the one it replaces was made by joining
    columns this dataset has too: "Genus Species" from Genus and Species."""
    labels = entry.dataset.name_labels
    if not wanted or wanted in labels:
        return
    for first in range(len(labels)):
        for last in range(first + 2, len(labels) + 1):
            if " ".join(labels[first:last]) == wanted:
                entry.dataset, _label = combine_name_columns(
                    entry.dataset, labels[first:last])
                return


# -------------------------------------------------------------- the map

class MapDocument:
    """A map to be built up, drawn and saved.

    *size* is the figure in inches; the app's own starts out 9 by 6.5, and a
    project is drawn at the size it had there."""

    def __init__(self, store: LayerStore | None = None,
                 size: tuple[float, float] | None = None):
        self.store = store or LayerStore()
        self.size = size or DEFAULT_FIGSIZE
        self.name = "Untitled"
        self.entries: list[DatasetEntry] = []
        self.active: int | None = None
        self.settings = default_state()
        # ("view", xlim, ylim) in map units, ("region", name), ("box",
        # west, east, south, north), or None: around the data, or the
        # continent setting while there is none.
        self._area: tuple | None = None
        self._styles: list[dict] = []   # for data still to come
        self._drawn: MapRenderer | None = None
        self._notes: list[str] = []

    # ------------------------------------------------------------- projects

    # Time and space O(s): s characters in the file.
    @classmethod
    def open(cls, path: str | Path, store: LayerStore | None = None,
             size: tuple[float, float] | None = None) -> MapDocument:
        """The map in a project file, as the app would show it."""
        path = Path(path).expanduser()
        try:
            name, state = projects.load_project(path)
        except (OSError, ValueError) as exc:
            raise MapError(f"could not open {path}: {exc}") from exc
        view = dict(state.get("view") or {})
        document = cls(store, size or _saved_size(view))
        document.name = name
        document.entries = [projects.entry_from_dict(entry)
                            for entry in state.get("datasets", [])]
        active = state.get("active")
        if document.entries:
            document.active = (active if isinstance(active, int)
                               and 0 <= active < len(document.entries) else 0)
        document.settings = merged(state)
        limits = view.get("xlim"), view.get("ylim")
        if all(isinstance(limit, (list, tuple)) and len(limit) == 2
               for limit in limits):
            document._area = ("view", tuple(limits[0]), tuple(limits[1]))
        return document

    # Time and space O(r): r customized legend rows.
    def clear_data(self, keep_area: bool = False) -> None:
        """Take the data out, leaving a map to put other data in: the next
        datasets added are styled as these were, where they have the same
        columns."""
        self._styles = [presets.settings_from_state({}, entry)["dataset"]
                        for entry in self.entries]
        if not keep_area:
            self._area = None
        self.entries, self.active = [], None
        self._changed()

    # Time O(n c) once the map is drawn, space O(n c): n rows over all
    # datasets, c columns.
    def state(self) -> dict:
        """Everything a project file stores."""
        renderer = self.draw()
        xlim, ylim = renderer.get_view()
        return {"datasets": [projects.entry_to_dict(entry)
                             for entry in self.entries],
                "active": self.active, **self.settings,
                "view": {"xlim": [float(v) for v in xlim],
                         "ylim": [float(v) for v in ylim],
                         "size": [float(v) for v in self.size]}}

    # Time and space O(d + r): d datasets, whose rows are shared and not
    # copied, and r customized legend rows.
    def snapshot(self) -> Callable[[], None]:
        """A function that puts the map back as it is now."""
        fields = {name: value for name, value in vars(self).items()
                  if name != "entries"}
        entries = [(entry, copy.copy(vars(entry)),
                    copy.deepcopy(entry.legend_overrides))
                   for entry in self.entries]

        def restore() -> None:
            vars(self).update(fields)
            self.entries = [entry for entry, _values, _rows in entries]
            for entry, values, rows in entries:
                vars(entry).update(values, legend_overrides=rows)

        return restore

    # ----------------------------------------------------------------- data

    # Time O(n c), and O(n^2) in far_points up to 5,000 rows; space O(n c): n
    # rows, c columns.
    def add_file(self, path: str | Path, *, sheet: str | None = None,
                 headers: bool | None = None, longitude: str | None = None,
                 latitude: str | None = None, names: list[str] | None = None,
                 combine: list[str] | None = None,
                 where: dict | None = None, name: str | None = None
                 ) -> tuple[DatasetEntry, list[str]]:
        """Add a data file. Columns are found by their names, as in the app,
        unless they are given. *names* are the columns to keep besides the
        coordinates; *combine* joins some into one (Genus, Species) and
        groups by it; *where* is {column: value or values} to keep only some
        rows. Returns the dataset and what was wrong with its rows."""
        frame, headers, _sheets, _sheet = _read(path, sheet, headers)
        if where:
            frame = _only(frame, where, headers, combine)
        mapping = self._mapping(frame, longitude, latitude, names)
        mapping.header_row = headers
        dataset = build_dataset(frame, mapping, str(path))
        self._refuse_empty(dataset)
        entry = DatasetEntry(
            dataset=dataset, name=name or Path(path).name,
            group_by=dataset.name_labels[0] if dataset.name_labels else "")
        notes = self._add(entry)
        if not (longitude and latitude) and not has_coordinate_names(frame):
            notes.append(f"{entry.name}: no columns are named as coordinates;"
                         f" took {mapping.longitude} for the longitude and "
                         f"{mapping.latitude} for the latitude")
        if combine:
            self._combine(entry, combine)
        if dataset.skipped:
            notes.append(f"{entry.name}: skipped {len(dataset.skipped)} of "
                         f"{len(dataset.skipped) + len(dataset)} rows: "
                         + _few(dataset.skipped))
        far = far_points(dataset)
        if far:
            notes.append(f"{entry.name}: far from the other points, often a "
                         "missing minus sign: " + _few(far))
        return entry, notes

    # Time O((h + w) c + n), space O(c + n): h hints, w names asked for, c
    # columns, n rows.
    @staticmethod
    def _mapping(frame, longitude, latitude, names) -> ColumnMapping:
        def column(wanted):
            return _pick_name(wanted, frame.columns, "column")

        if longitude and latitude:
            mapping = ColumnMapping(column(longitude), column(latitude))
        else:
            try:
                mapping = guess_mapping(frame)
            except ValueError as exc:
                raise MapError(str(exc)) from exc
            if longitude:
                mapping.longitude = column(longitude)
            if latitude:
                mapping.latitude = column(latitude)
        taken = {mapping.longitude, mapping.latitude}
        if len(taken) == 1:
            raise MapError(f"{mapping.longitude!r} cannot be both the "
                           "longitude and the latitude; name both columns")
        mapping.names = ([column(wanted) for wanted in names]
                         if names is not None else
                         [c for c in frame.columns if c not in taken])
        return mapping

    # Time and space O(n): n points.
    def add_points(self, name: str, points: list[tuple]
                   ) -> tuple[DatasetEntry, list[str]]:
        """Add points from (latitude, longitude, label) values."""
        name = str(name).strip() or "Points"
        lines = []
        for number, (latitude, longitude, label) in enumerate(points, 1):
            try:
                place = (parse_latitude(str(latitude)),
                         parse_longitude(str(longitude)))
            except CoordinateError as exc:
                raise MapError(f"point {number}: {exc}") from exc
            label = " ".join(str(label or "").split())
            lines.append(", ".join([f"{value:.10g}" for value in place]
                                   + ([label] if label else [])))
        # As lines, which is how the app keeps typed points for editing.
        text, order = "\n".join(lines), "lat,lon"
        dataset = build_manual_dataset(name, text, order)
        self._refuse_empty(dataset)
        entry = DatasetEntry(dataset=dataset, name=name, group_by="Legend",
                             manual={"text": text, "order": order})
        notes = self._add(entry)
        if dataset.skipped:
            notes.append(f"{name}: skipped " + _few(dataset.skipped))
        return entry, notes

    @staticmethod
    def _refuse_empty(dataset: PointDataset) -> None:
        if not len(dataset):
            raise MapError("no rows had usable coordinates"
                           + (": " + _few(dataset.skipped)
                              if dataset.skipped else ""))

    # Time and space O(c + r), or the cost of _join_again where columns have to
    # be joined: c name columns, r customized legend rows.
    def _add(self, entry: DatasetEntry) -> list[str]:
        notes = []
        if self._styles:
            style = self._styles[min(len(self.entries),
                                     len(self._styles) - 1)]
            for field in ("group_by", "color_by", "symbol_by", "open_by"):
                _join_again(entry, style.get(field) or "")
            missing = presets.apply_dataset_style(entry, style)
            if missing:
                notes.append(f"{entry.name} has no column for "
                             + ", ".join(missing))
        self.entries.append(entry)
        self.active = len(self.entries) - 1
        if self._area is None or self._area[0] == "data":
            self._area = None
        self._changed()
        return notes

    def dataset(self, which: str | int | None = None) -> DatasetEntry:
        """A dataset by name or number (from 1); the only one when not
        said."""
        if not self.entries:
            raise MapError("the map has no data yet")
        names = [entry.name for entry in self.entries]
        if which is None or which == "":
            if len(self.entries) > 1:
                raise MapError("say which dataset: " + ", ".join(names))
            return self.entries[0]
        if str(which) not in names and str(which).isdigit():
            if not 1 <= int(which) <= len(names):
                raise MapError(f"there is no dataset {which}; there "
                               f"are {len(names)}")
            return self.entries[int(which) - 1]
        return self.entries[names.index(_pick_name(which, names, "dataset"))]

    def remove(self, entry: DatasetEntry) -> None:
        self.entries.remove(entry)
        self.active = len(self.entries) - 1 if self.entries else None
        self._changed()

    # -------------------------------------------------------------- styling

    # Time O(n c + u log u + o u), space O(n c): n rows, c columns, u values of
    # the open_by column, o of them asked for.
    def style(self, entry: DatasetEntry, *, group_by: str | None = None,
              color_by: str | None = None, symbol_by: str | None = None,
              vary_symbols: bool | None = None, combine: list | None = None,
              open_by: str | None = None, open_values: list | None = None,
              visible: bool | None = None) -> None:
        """How a dataset is drawn. Columns go by name; "" is none. A setting
        left out stays as it is."""
        # Everything is looked up before anything changes, so a wrong name
        # does not leave half of it done.
        columns = {field: self.column(entry, value) for field, value in (
            ("group_by", group_by), ("color_by", color_by),
            ("symbol_by", symbol_by), ("open_by", open_by))
            if value is not None}
        chosen = None
        column = columns.get("open_by", entry.open_by)
        if open_values and not column:
            raise MapError("open_values needs open_by, the column they are in")
        if column and (open_values or "open_by" in columns):
            values = column_values(entry, column)
            if open_values:
                chosen = [_pick_name(value, values, f"{column} value")
                          for value in open_values]
            else:       # as the app picks: the holotypes, when there are any
                chosen = [value for value in values
                          if value.lower() == "holotype"][:1] or values[:1]
        if combine:
            self._combine(entry, combine)
        for field, value in columns.items():
            setattr(entry, field, value)
        if chosen is not None or not entry.open_by:
            entry.open_values = chosen or []
        if vary_symbols is not None:
            entry.vary_symbols = bool(vary_symbols)
        if visible is not None:
            entry.visible = bool(visible)
        self._changed()

    @staticmethod
    def column(entry: DatasetEntry, label: str) -> str:
        """The dataset's name for a column, "" for none."""
        if str(label).strip().lower() in ("", "none"):
            return ""
        return _pick_name(label, entry.dataset.name_labels, "column")

    @staticmethod
    def values(entry: DatasetEntry, label: str) -> list[str]:
        """What is in a column, each value once and no blanks."""
        return column_values(entry, label)

    # Time and space O(n): n rows.
    @staticmethod
    def count(entry: DatasetEntry, label: str, value: str) -> int:
        """How many rows have *value* in a column."""
        column = entry.dataset.frame[column_key(entry, label)]
        return int((column.fillna("").astype(str).str.strip() == value).sum())

    # Time O(n log n), space O(n): n rows over all datasets.
    def data_area(self) -> tuple[float, float, float, float]:
        """West, south, east and north of a frame around all the points."""
        points = pd.concat([entry.dataset.frame[["lon", "lat"]]
                            for entry in self.entries])
        west, east, south, north = points_extent(points["lon"].to_numpy(),
                                                 points["lat"].to_numpy())
        return west, south, east, north

    def _combine(self, entry: DatasetEntry, labels: list[str]) -> None:
        labels = [self.column(entry, label) for label in labels]
        if len(labels) < 2 or "" in labels:
            raise MapError("combining takes two columns or more")
        joined = " ".join(labels)
        if joined not in entry.dataset.name_labels:
            entry.dataset, joined = combine_name_columns(entry.dataset,
                                                         labels)
        entry.group_by, entry.symbol_by = joined, ""
        self._changed()

    # Time O(n log n), space O(n): n rows over all datasets.
    def legend_rows(self, entry: DatasetEntry) -> list:
        """(key, value, PointStyle, depth) for each of its legend rows."""
        palette = palette_for(self.settings["map"]["palette"])
        options = self._legend()
        drawn = next((d for d in layout_points(self.entries, options,
                                               palette).datasets
                      if d.entry is entry), None)
        return editor_rows(entry, options, palette,
                           drawn.palette_offset if drawn else 0)

    # Time O(n log n), space O(n): n rows over all datasets.
    def style_row(self, entry: DatasetEntry, value: str, **fields) -> None:
        """Change one legend row and its points: *label*, *color*, *marker*,
        *size* or *hidden*. None puts one back to automatic."""
        rows = self.legend_rows(entry)
        value = _pick_name(value, [row[1] for row in rows], "legend row")
        fields = {name: self._row_value(name, given)
                  for name, given in fields.items()}
        for key, row, _style, _depth in rows:
            if row != value:
                continue
            override = entry.legend_overrides.setdefault(key, {})
            for name, given in fields.items():
                if given is None or given is False:
                    override.pop(name, None)
                else:
                    override[name] = given
            if not override:
                del entry.legend_overrides[key]
        self._changed()

    @staticmethod
    def _row_value(name: str, value):
        if value is None:
            return None
        if name == "label":
            return str(value) or None
        if name == "hidden":
            return bool(value)
        if name == "marker":
            return _pick_name(value, MARKERS, "marker")
        if name == "color":
            if not is_color_like(value):
                raise MapError(f"{value!r} is not a color; give one such as "
                               "#d62728 or red")
            return to_hex(value)
        if name == "size":
            try:
                size = float(value)
            except (TypeError, ValueError):
                size = math.nan
            if not 1 <= size <= 1000:
                raise MapError(f"a point size is 1 to 1000, not {value!r}")
            return size
        raise MapError(f"a legend row has no {name!r}; it has label, color, "
                       "marker, size and hidden")

    # ------------------------------------------------------------- settings

    def set(self, name: str, value) -> None:
        self.set_all({name: value})

    # Time O(s + k log k), space O(s): s settings, k of them given. A change of
    # the framing on a saved view draws the map as well.
    def set_all(self, values: dict) -> None:
        """Change settings by name, all of them or, if one is wrong, none."""
        kept = self.settings
        # A projection brings its own centre, so it goes before one given.
        names = sorted(values, key=lambda name: name != "map.projection")
        area = self._area
        if (area and area[0] == "view" and _FRAMING.intersection(names)):
            area = ("box", *self.draw().view_lonlat()[0])
        trial = merged(kept)
        for name in names:
            put_setting(trial, name, values[name])
            if name == "map.projection":
                projection = trial["map"]["projection"]
                if has_custom_origin(projection):
                    lon, lat = default_origin(projection)
                    trial["map"]["proj_lon0"] = f"{lon:g}"
                    trial["map"]["proj_lat0"] = f"{lat:g}"
            elif name == "map.continent":
                area = ("region", trial["map"]["continent"])
            # Choosing a corner sends back what had been dragged elsewhere.
            elif name == "legend.location":
                trial["legend"]["anchor"] = None
            elif name in ("map.scale_bar.position", "map.inset.position"):
                part = trial["map"][name.split(".")[1]]
                part["anchor_x"] = part["anchor_y"] = None
        self.settings, self._area = trial, area
        self._changed()

    def get(self, name: str):
        return get_setting(self.settings, name)

    # Time and space O(s): s settings.
    def changed_settings(self) -> dict:
        """The settings that are not at their defaults."""
        plain = default_state()
        return {name: get_setting(self.settings, name) for name in SETTINGS
                if get_setting(self.settings, name)
                != get_setting(plain, name)}

    def set_area(self, area) -> None:
        """What the map shows: "data", a region the app names ("Europe"),
        or (west, south, east, north) in degrees."""
        if isinstance(area, str):
            parts = area.replace(";", ",").split(",")
            if len(parts) != 4:
                if area.strip().lower() == "data":
                    self._area = ("data",)
                    self._changed()
                    return
                self.set("map.continent", area)
                return
            area = parts
        try:
            west, south, east, north = (float(value) for value in area)
        except (TypeError, ValueError):
            raise MapError("an area is \"data\", a region such as Europe, or "
                           "west,south,east,north in degrees") from None
        if east <= west:        # across the date line: 170 to -170
            east += 360.0
        if not (-360 <= west < east <= 540 and east - west <= 360
                and -90 <= south < north <= 90):
            raise MapError(f"not an area: west {west:g}, south {south:g}, "
                           f"east {east:g}, north {north:g}")
        self._area = ("box", west, east, south, north)
        self._changed()

    # Time O(p + s + d c), and O(n c + u log u) for Standard; space O(p + s +
    # n): p characters in the saved presets, s in the settings, d datasets of c
    # name columns, n rows, u distinct type statuses.
    def apply_preset(self, preset: str | Path) -> list[str]:
        """Apply the Standard preset, a saved one by name, or a preset file.
        Returns what the data has no column for."""
        text = str(preset)
        if Path(text).suffix == presets.PRESET_EXTENSION:
            path = Path(text).expanduser()
        else:
            # One saved as "Standard", once the built-in has been deleted in
            # the app, is the one meant.
            saved = dict(presets.list_presets())
            name = _pick_name(text, dict.fromkeys(
                [*saved, presets.BUILT_IN_PRESET]), "preset")
            if name not in saved:
                self._apply_standard()
                return []
            path = saved[name]
        try:
            _name, stored = presets.load_preset(path)
        except (OSError, ValueError) as exc:
            raise MapError(f"could not read the preset {path}: {exc}"
                           ) from exc
        style = dict(stored.get("dataset") or {})
        skipped = [f"{what} is not a column in {entry.name}"
                   for entry in self.entries
                   for what in presets.apply_dataset_style(entry, style)]
        settings = merged(stored)
        # The zoom belongs to this map, unless the preset moved it.
        if any(get_setting(settings, name) != get_setting(self.settings, name)
               for name in _FRAMING) and self._area \
                and self._area[0] == "view":
            self._area = None
        self.settings = settings
        self._changed()
        return skipped

    def _apply_standard(self) -> None:
        settings = merged(self.settings)
        options = publication_style(self.entries, LegendOptions.from_dict(
            settings["legend"]))
        settings["legend"].update(options.to_dict())
        settings["map"].update(palette=BLACK_AND_WHITE_NAME,
                               dpi=PUBLICATION_DPI,
                               export_width=PUBLICATION_WIDTH)
        color, width = PUBLICATION_POINT_EDGE
        settings["point_edge"] = {"color": color, "width": float(width)}
        settings["point_alpha"] = 1.0
        self.settings = settings
        self._changed()

    def _legend(self) -> LegendOptions:
        return with_default_title(self.entries, LegendOptions.from_dict(
            self.settings["legend"]))

    # -------------------------------------------------------------- drawing

    def _changed(self) -> None:
        self._drawn = None

    # Time O(1) until something changes, else O(v + n log n) plus the clip and
    # reprojection of layers not cached; space O(v + n): v vertices in the
    # visible layers, n rows over all datasets.
    def draw(self) -> MapRenderer:
        """The map as drawn; kept until something about it changes."""
        if self._drawn is None:
            problem = self.store.check_data()
            if problem:
                raise MapError(problem)
            try:
                self._drawn = self._draw()
            except Exception as exc:  # noqa: BLE001 - said, not a crash
                raise MapError("the map could not be drawn: "
                               f"{type(exc).__name__}: {exc}") from exc
        return self._drawn

    def _draw(self) -> MapRenderer:
        self._notes = []
        figure = Figure(figsize=self.size, dpi=100, facecolor="white")
        canvas = FigureCanvasAgg(figure)
        # Agg takes "draw when idle" to mean now, which would draw the
        # map again for every layer put on it.
        canvas.draw_idle = lambda *_args, **_kwargs: None
        renderer = MapRenderer(figure, self.store)
        self._apply_settings(renderer)
        self._frame(renderer)
        self._put_points(renderer)
        note = renderer.scale_bar_note()
        if note:
            self._notes.append(note)
        self._notes += self._off_the_map(renderer)
        return renderer

    # Time O(n), space O(n): n rows over all datasets.
    def _off_the_map(self, renderer: MapRenderer) -> list[str]:
        """Which datasets have points outside the area shown, or beyond what
        the projection can show, which are drawn at its edge."""
        notes = []
        (x0, x1), (y0, y1) = renderer.get_view()
        slack = max(abs(x1 - x0), abs(y1 - y0)) * 0.001
        proj = renderer.proj
        turns = (-1, 0, 1) if proj.repeats else (0,)
        for entry in self.entries:
            frame = entry.dataset.frame
            if not entry.visible or not len(frame):
                continue
            place = frame["lon"].to_numpy(), frame["lat"].to_numpy()
            xs, ys = proj.forward(*place)       # where it is drawn
            true_xs, true_ys = proj.forward(*place, clamp=False)
            shown = np.zeros(len(frame), dtype=bool)
            for turn in turns:
                at = xs + turn * proj.world_width
                shown |= ((at >= x0 - slack) & (at <= x1 + slack)
                          & (ys >= y0 - slack) & (ys <= y1 + slack))
            true = ((np.abs(true_xs - xs) <= slack)
                    & (np.abs(true_ys - ys) <= slack))
            hidden = int((~shown).sum())
            moved = int((shown & ~true).sum())
            if hidden:
                notes.append(f"{entry.name}: {hidden} of {len(frame)} points "
                             "are outside the area shown")
            if moved:
                notes.append(f"{entry.name}: {moved} of {len(frame)} points "
                             "are beyond what this projection shows, and are "
                             "drawn at its edge")
        return notes

    def notes(self) -> list[str]:
        """What the drawn map could not show, or its legend not explain."""
        self.draw()
        return list(self._notes)

    # Time O(v) plus the clip and reprojection of layers not cached, space
    # O(v): v vertices in the layers switched on.
    def _apply_settings(self, renderer: MapRenderer) -> None:
        """Every setting onto *renderer*, as StateMixin._apply_settings has
        the app do it."""
        settings, m = self.settings, self.settings["map"]
        renderer.set_legend_anchor(settings["legend"]["anchor"])
        renderer.set_projection(m["projection"], *self._origin())
        basemap = m["basemap"]
        if basemap != "simple" and not self.store.has_basemap(basemap):
            self._notes.append(f"the {basemap} basemap is not downloaded; "
                               "drawn on the simple one")
            basemap = "simple"
        renderer.set_basemap(basemap)
        renderer.set_orientation(ORIENTATION_LABELS[m["orientation"]])
        renderer.set_extent(m["continent"])
        for setter, group in ((renderer.set_layer, "lines"),
                              (renderer.set_fill_layer, "fills"),
                              (renderer.set_point_layer, "points")):
            for key, visible in m[group].items():
                if visible and not self.store.has_layer_data(key):
                    self._notes.append(f"the {key} layer is not downloaded; "
                                       "left out")
                    visible = False
                setter(key, bool(visible))
        renderer.set_bathymetry(m["bathymetry"])
        renderer.set_capitals_only(m["capitals_only"])
        renderer.set_ocean(m["ocean"])
        renderer.set_lake_fill(m["lake_fill"])
        for key, visible in m["labels"].items():
            renderer.set_labels(key, bool(visible))
        renderer.set_compass(CompassOptions.from_dict(m["compass_options"]))
        renderer.set_scale_bar(ScaleBarOptions.from_dict(m["scale_bar"]))
        renderer.set_inset(InsetOptions.from_dict(m["inset"]))
        renderer.set_graticule(GRATICULE_CHOICES[m["graticule"]],
                               show_labels=not m["hide_grid_labels"])
        renderer.set_line_width_scale(float(m["line_width"]))
        renderer.set_point_alpha(float(settings["point_alpha"]))
        renderer.set_point_edge(settings["point_edge"]["color"],
                                float(settings["point_edge"]["width"]))

    def _origin(self) -> tuple[float | None, float | None]:
        m = self.settings["map"]
        if not has_custom_origin(m["projection"]):
            return None, None

        def number(text):
            try:
                value = float(text)
            except (TypeError, ValueError):
                return None
            return value if math.isfinite(value) else None

        lon, lat = number(m["proj_lon0"]), number(m["proj_lat0"])
        return (None if lon is None else normalize_origin(lon, 0.0)[0],
                None if lat is None else normalize_origin(0.0, lat)[1])

    # Time O(n log n) besides a refresh of the view, space O(n): n rows over
    # all datasets.
    def _frame(self, renderer: MapRenderer) -> None:
        kind, *where = self._area or ("data",)
        if kind == "view":
            renderer.restore_view(*where)
        elif kind == "box":
            renderer.set_extent(tuple(where))
        elif kind == "region":
            renderer.set_extent(where[0])
        else:
            frames = [entry.dataset.frame for entry in self.entries
                      if entry.visible and len(entry.dataset)]
            if frames:
                points = pd.concat([frame[["lon", "lat"]]
                                    for frame in frames])
                renderer.set_extent(points_extent(points["lon"].to_numpy(),
                                                  points["lat"].to_numpy()))

    # Time O(n log n), space O(n): n rows over all datasets.
    def _put_points(self, renderer: MapRenderer) -> None:
        options = self._legend()
        palette = palette_for(self.settings["map"]["palette"])
        layout = layout_points(self.entries, options, palette)
        renderer.set_points(
            [(label, style, rows["lon"].to_numpy(), rows["lat"].to_numpy())
             for label, style, rows in layout.groups],
            layout.sections, layout.row_order, options,
            [layout.open_note] if layout.open_note else None)
        warning = legend_warning([drawn.entry for drawn in layout.datasets],
                                 options, palette)
        if warning:
            self._notes.append(warning)

    # --------------------------------------------------------------- saving

    def _width_cm(self) -> float | None:
        try:
            return parse_print_width(self.settings["map"]["export_width"])
        except ValueError:
            return None

    def preview(self, width: int = 1000) -> bytes:
        """The map as a PNG *width* pixels wide, laid out as it is saved."""
        renderer, width_cm = self.draw(), self._width_cm()
        dpi = width / renderer.export_size_inches(width_cm)[0]
        image = io.BytesIO()
        renderer.save_image(image, fmt="png", dpi=dpi, width_cm=width_cm)
        return image.getvalue()

    def code(self, language: str) -> str:
        """The Python or R script that draws this map."""
        state, size = codegen.drawn_state(self.state(), self.draw(),
                                          self._width_cm())
        return codegen.generate_code(state, self.entries, language,
                                     self.name, figure_size=size)

    def save(self, path: str | Path, overwrite: bool = False) -> Path:
        """Write the map to *path*: an image, a Python or R script that
        draws it, or a project for the app, whichever the extension says."""
        path = Path(path).expanduser()
        kind = path.suffix.lower()
        if kind not in OUTPUT_EXTENSIONS:
            raise MapError(f"cannot save {path.name!r}; the name has to end "
                           "in one of " + " ".join(OUTPUT_EXTENSIONS))
        if path.is_dir():
            raise MapError(f"{path} is a folder")
        if path.exists() and not overwrite:
            raise MapError(f"{path} is already there; choose another name, "
                           "or say to overwrite it")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if kind in _IMAGES:
                renderer = self.draw()
                projects.replace_whole(path, lambda to: renderer.save_image(
                    str(to), fmt=_IMAGES[kind],
                    dpi=int(float(self.settings["map"]["dpi"])),
                    width_cm=self._width_cm()))
            elif kind in _CODE:
                projects.write_whole(path, self.code(_CODE[kind]))
            else:
                name = path.stem if self.name == "Untitled" else self.name
                projects.save_project(path, name, self.state())
        except MapError:
            raise
        except MemoryError as exc:
            raise MapError(f"could not write {path}: the image is too big; "
                           "lower the dpi or the size") from exc
        except Exception as exc:  # noqa: BLE001 - a format's own limits
            raise MapError(f"could not write {path}: {exc}") from exc
        return path

    # ---------------------------------------------------------- description

    def describe_area(self) -> str:
        kind, *where = self._area or ("data",)
        if kind == "region":
            return where[0]
        if kind == "box":
            west, east, south, north = where
            return f"{west:g},{south:g},{east:g},{north:g}"
        if kind == "view":
            return "the area saved in the project"
        return ("the area around the data" if self.entries
                else self.settings["map"]["continent"])

    # Time O(d n log n), space O(n): d datasets, n rows over all of them.
    def describe(self) -> dict:
        """The map in plain values, for a person or an agent to read."""
        return {
            "name": self.name,
            "area": self.describe_area(),
            "datasets": [{
                "name": entry.name, "points": len(entry.dataset),
                "columns": entry.dataset.name_labels,
                "visible": entry.visible,
                "group_by": entry.group_by, "color_by": entry.color_by,
                "symbol_by": entry.symbol_by,
                "vary_symbols": entry.vary_symbols,
                "open_by": entry.open_by, "open_values": entry.open_values,
                "legend_rows": [value for _key, value, _style, _depth
                                in self.legend_rows(entry)],
            } for entry in self.entries],
            "settings": self.changed_settings(),
        }


def pin_style(entry: DatasetEntry, **fields) -> None:
    """Give points typed by hand the look they were asked for."""
    chosen = {name: MapDocument._row_value(name, value)
              for name, value in fields.items() if value is not None}
    if chosen:
        entry.legend_overrides[row_key("group", entry.name)] = chosen

