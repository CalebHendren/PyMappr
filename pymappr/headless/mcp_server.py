"""PyMappr as a Model Context Protocol server, for an AI agent to make maps
with: ``python -m pymappr mcp``.

It speaks the protocol over stdin and stdout, one JSON message a line, and
needs nothing beyond PyMappr itself. One map is open at a time, held in
memory: each tool changes it or looks at it, ``render_map`` shows it and
``save_map`` writes it to a file.
"""

from __future__ import annotations

import base64
import json
import sys
import traceback
from dataclasses import dataclass
from typing import Callable

from pymappr import __version__
from pymappr.geo.layers import CONTINENT_EXTENTS
from pymappr.headless.cli import describe_file, describe_settings
from pymappr.headless.document import (OUTPUT_EXTENSIONS, MapDocument,
                                       pin_style, preset_names)
from pymappr.headless.settings import MapError
from pymappr.styling.styles import MARKERS

__all__ = ["Server", "serve"]

# From 2026-07-28 on there is no handshake: each request names its version.
# The older ones start with "initialize".
MODERN = ("2026-07-28",)
LEGACY = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
_META = "io.modelcontextprotocol/"
_LIST_TTL_MS = 3_600_000        # the tools do not change while it runs

_PARSE, _INVALID, _NO_METHOD, _BAD_PARAMS, _INTERNAL = (
    -32700, -32600, -32601, -32602, -32603)
_BAD_VERSION = -32022

INSTRUCTIONS = """\
PyMappr plots point data (species records, sites, samples) on a map. One map \
is open at a time and stays open between calls. Usual order: inspect_data to \
see a file's columns, add_data, then apply_preset ("Standard" is a journal \
figure), style_data and change_settings as needed, render_map to look at the \
result, and save_map. A .pymappr project opened with new_map can serve as a \
template: pass keep_data false and add other data to it. list_settings finds \
the name and values of any setting. File paths are on this computer; give \
absolute ones."""


class ProtocolError(Exception):
    """A request that cannot be answered, as a JSON-RPC error."""

    def __init__(self, code: int, message: str, data=None):
        super().__init__(message)
        self.code, self.data = code, data


# ----------------------------------------------------------------- tools

@dataclass(frozen=True)
class Tool:
    name: str
    title: str
    about: str
    run: Callable
    properties: dict
    required: tuple = ()
    reads_only: bool = False
    overwrites: bool = False

    def listing(self) -> dict:
        return {
            "name": self.name, "title": self.title, "description": self.about,
            "inputSchema": {"type": "object", "properties": self.properties,
                            "required": list(self.required),
                            "additionalProperties": False},
            "annotations": {"readOnlyHint": self.reads_only,
                            "destructiveHint": self.overwrites,
                            "idempotentHint": self.reads_only,
                            "openWorldHint": False}}


def _text(about: str, **more) -> dict:
    return {"type": "string", "description": about, **more}


def _flag(about: str) -> dict:
    return {"type": "boolean", "description": about}


def _texts(about: str) -> dict:
    return {"type": "array", "items": {"type": "string"},
            "description": about}


_COLUMNS = {
    "group_by": _text("Column that makes the legend: a row and a color for "
                      "each value. \"none\" for no column."),
    "color_by": _text("Column that decides the color, to give related groups "
                      "one color (Genus)."),
    "symbol_by": _text("Column that decides the shape. With color_by, makes "
                       "a two-part legend."),
    "combine_columns": _texts("Join these columns into one and group by it, "
                              "such as [\"Genus\", \"Species\"]."),
    "vary_symbols": _flag("Give each group its own shape as well."),
    "open_by": _text("Column that picks points to draw as open symbols, such "
                     "as Type status."),
    "open_values": _texts("Its values to draw open, such as "
                          "[\"Holotype\"]."),
}
_DATASET = _text("Name or number (from 1) of the dataset; may be left out "
                 "when there is only one.")
_LOOK = {"color": _text("Such as #d62728 or red."),
         "marker": _text("The shape.", enum=list(MARKERS)),
         "size": {"type": "number", "description": "1 to 1000; 30 is usual."}}


def _style_of(given: dict) -> dict:
    """The arguments of MapDocument.style among a tool's."""
    names = {"combine_columns": "combine"}
    return {names.get(name, name): given[name]
            for name in (*_COLUMNS, "visible") if name in given}


class Tools:
    """The tools, over the one map they share. Each takes its arguments as
    a dict and returns the text of its answer, or (text, PNG bytes), or a
    dict."""

    def __init__(self, store=None):
        self.map = MapDocument(store)

    def _now(self, *lines: str) -> str:
        """An answer that ends with what the drawn map warns of."""
        notes = list(dict.fromkeys(self.map.notes()))
        return "\n".join([*(line for line in lines if line),
                          *(f"Note: {note}" for note in notes)])

    def new_map(self, given: dict):
        path = given.get("project")
        store = self.map.store
        if not path:
            self.map = MapDocument(store)
            return "Started an empty map."
        self.map = MapDocument.open(path, store)
        if not given.get("keep_data", True):
            self.map.clear_data()
        return self.map.describe()

    def inspect_data(self, given: dict):
        return describe_file(given["path"], given.get("sheet"))

    def add_data(self, given: dict):
        entry, notes = self.map.add_file(
            given["path"], sheet=given.get("sheet"),
            headers=given.get("has_headers"),
            longitude=given.get("longitude"), latitude=given.get("latitude"),
            names=given.get("columns"), where=given.get("where"),
            name=given.get("name"))
        style = _style_of(given)
        if style:
            self.map.style(entry, **style)
        self.map.set_area("data")
        return self._now(
            f"Added {entry.name}: {len(entry.dataset)} points, columns "
            f"{', '.join(entry.dataset.name_labels) or 'none'}, grouped by "
            f"{entry.group_by or 'nothing'}.",
            *(f"Note: {note}" for note in notes))

    # Time and space O(n) besides drawing the map for its notes: n points.
    def add_points(self, given: dict):
        entry, notes = self.map.add_points(given["name"], [
            (point["latitude"], point["longitude"], point.get("label"))
            for point in given["points"]])
        pin_style(entry, **{name: given[name] for name in _LOOK
                            if name in given})
        return self._now(f"Added {len(entry.dataset)} points as "
                         f"{entry.name}.",
                         *(f"Note: {note}" for note in notes))

    def remove_data(self, given: dict):
        entry = self.map.dataset(given.get("dataset"))
        self.map.remove(entry)
        return f"Took {entry.name} off the map."

    # Time O((r + 1) n log n) besides drawing the map for its notes, space
    # O(n): r legend rows to style, n rows over all datasets, laid out afresh
    # for each.
    def style_data(self, given: dict):
        entry = self.map.dataset(given.get("dataset"))
        style = _style_of(given)
        if style:
            self.map.style(entry, **style)
        for row in given.get("legend_rows") or []:
            row = dict(row)
            self.map.style_row(entry, row.pop("value"), **row)
        rows = [value for _key, value, *_look in self.map.legend_rows(entry)]
        return self._now(f"{entry.name} now has the legend rows: "
                         f"{', '.join(rows) or 'none'}.")

    def list_settings(self, given: dict):
        found = describe_settings(given.get("search", ""))
        if not found:
            raise MapError(f"no setting has {given.get('search')!r} in its "
                           "name or values")
        return {"settings": found}

    def change_settings(self, given: dict):
        self.map.set_all(given["settings"])
        return self._now("Set " + ", ".join(
            f"{name} to {self.map.get(name)!r}" for name in given["settings"])
            + ".")

    def set_area(self, given: dict):
        area = given["area"]
        if isinstance(area, dict):
            area = [area[side] for side in ("west", "south", "east", "north")]
        self.map.set_area(area)
        return self._now(f"The map shows {self.map.describe_area()}.")

    def list_presets(self, _given: dict):
        return {"presets": preset_names()}

    def apply_preset(self, given: dict):
        skipped = self.map.apply_preset(given["preset"])
        return self._now(f"Applied {given['preset']}.",
                         *(f"Note: {what}" for what in skipped))

    def get_map(self, _given: dict):
        return {**self.map.describe(), "notes": self.map.notes()}

    def render_map(self, given: dict):
        width = given.get("width", 1000)
        if not 200 <= width <= 3000:
            raise MapError("the width is 200 to 3000 pixels")
        image = self.map.preview(int(width))
        return self._now(f"The map, {int(width)} pixels wide, showing "
                         f"{self.map.describe_area()}."), image

    # Time O(k) images drawn and written, space O(p): k paths, p pixels in the
    # largest.
    def save_map(self, given: dict):
        settings = {name: given[key] for key, name in (
            ("dpi", "map.dpi"), ("width_cm", "map.export_width"))
            if key in given}
        if settings:
            self.map.set_all(settings)
        saved = []
        for path in given["paths"]:
            try:
                saved.append(str(self.map.save(path,
                                               given.get("overwrite", False))))
            except MapError as exc:
                if not saved:
                    raise
                raise MapError(f"{exc}. Already saved: {', '.join(saved)}"
                               ) from exc
        return self._now("Saved " + ", ".join(saved) + ".")


_TOOLS = [
    Tool("new_map", "New map",
         "Start again with an empty map, or open a PyMappr project (.pymappr) "
         "saved by the app or by save_map. The map that was open is dropped "
         "without being saved.", Tools.new_map,
         {"project": _text("Path of a .pymappr project to open."),
          "keep_data": _flag("false takes the project's data out and keeps "
                             "its settings and styles, for other data "
                             "(default true).")}, overwrites=True),
    Tool("inspect_data", "Look at a data file",
         "Show a data file's columns with examples, which ones hold the "
         "coordinates, how many rows are usable, and the extent. Reads CSV, "
         "TSV, text, Excel and OpenDocument. Does not change the map.",
         Tools.inspect_data,
         {"path": _text("Path of the file."),
          "sheet": _text("Worksheet, when it is a workbook (default: the "
                         "first).")}, ("path",), reads_only=True),
    Tool("add_data", "Add a data file",
         "Put the points of a data file on the map. The coordinate columns "
         "are found by name; every other column is kept for grouping. The "
         "map then shows the area around all the data.", Tools.add_data,
         {"path": _text("Path of the file."),
          "sheet": _text("Worksheet, when it is a workbook."),
          "has_headers": _flag("Whether the first row holds column names "
                               "(worked out when left out)."),
          "longitude": _text("Longitude column, when it is not found by its "
                             "name."),
          "latitude": _text("Latitude column, likewise."),
          "columns": _texts("Columns to keep besides the coordinates "
                            "(default: all)."),
          "where": {"type": "object", "additionalProperties": {
                        "anyOf": [{"type": "string"},
                                  {"type": "array",
                                   "items": {"type": "string"}}]},
                    "description": "Keep only rows with these values: "
                                   "{\"Genus\": \"Bison\"} or {\"Genus\": "
                                   "[\"Bison\", \"Bos\"]}."},
          "name": _text("Name for the dataset (default: the file's)."),
          **_COLUMNS}, ("path",)),
    Tool("add_points", "Add points",
         "Put points on the map from their coordinates, as one group with "
         "one legend row. An area chosen with set_area stays as it is.",
         Tools.add_points,
         {"name": _text("What they are; the legend row."),
          "points": {"type": "array", "minItems": 1, "items": {
              "type": "object", "properties": {
                  "latitude": {"type": ["number", "string"],
                               "description": "Decimal degrees, or text such "
                                              "as 35 02 45 N."},
                  "longitude": {"type": ["number", "string"]},
                  "label": {"type": "string"}},
              "required": ["latitude", "longitude"],
              "additionalProperties": False}},
          **_LOOK}, ("name", "points")),
    Tool("remove_data", "Remove a dataset",
         "Take a dataset off the map. Its file is not touched.",
         Tools.remove_data, {"dataset": _DATASET}, overwrites=True),
    Tool("style_data", "Style a dataset",
         "Change which columns decide the color, the shape and the legend of "
         "a dataset, and the look of single legend rows.", Tools.style_data,
         {"dataset": _DATASET, **_COLUMNS,
          "visible": _flag("Whether the dataset is drawn."),
          "legend_rows": {
              "type": "array",
              "description": "Changes to legend rows and their points.",
              "items": {"type": "object", "properties": {
                  "value": _text("The value the row is for, as in the data."),
                  "label": _text("What the legend says instead."),
                  "hidden": _flag("true leaves the row out of the legend."),
                  **_LOOK}, "required": ["value"],
                  "additionalProperties": False}}}),
    Tool("list_settings", "List the settings",
         "Find settings for change_settings: their names, defaults and what "
         "they can be. There are over 100, so search.", Tools.list_settings,
         {"search": _text("Part of a name or value, such as projection, "
                          "legend, inset, rivers.")}, reads_only=True),
    Tool("change_settings", "Change settings",
         "Change map and legend settings by name, for example "
         "{\"map.projection\": \"Robinson\", \"map.ocean\": \"blue\", "
         "\"map.lines.rivers\": true, \"map.scale_bar.show\": true, "
         "\"legend.location\": \"lower left\"}. If one is wrong, none is "
         "changed.", Tools.change_settings,
         {"settings": {"type": "object", "minProperties": 1,
                       "additionalProperties": {
                           "type": ["string", "number", "boolean", "null"]},
                       "description": "Name to value; null is automatic."}},
         ("settings",)),
    Tool("set_area", "Set the area shown",
         "Choose what part of the world the map shows.", Tools.set_area,
         {"area": {"anyOf": [
             {"type": "string", "enum": ["data", *CONTINENT_EXTENTS]},
             {"type": "object", "properties": {
                 side: {"type": "number"}
                 for side in ("west", "south", "east", "north")},
              "required": ["west", "south", "east", "north"],
              "additionalProperties": False}],
             "description": "\"data\" for the area around the points, a "
                            "region by name, or the sides in degrees."}},
         ("area",)),
    Tool("list_presets", "List the presets",
         "The presets apply_preset can use: the built-in Standard and those "
         "saved in the app.", Tools.list_presets, {}, reads_only=True),
    Tool("apply_preset", "Apply a preset",
         "Apply a whole look at once. \"Standard\" makes a journal figure: "
         "black and white, a different shape for each group, italic names, "
         "600 dpi, 17 cm wide. Add the data first.", Tools.apply_preset,
         {"preset": _text("Its name, or the path of a .pymappr-preset "
                          "file.")}, ("preset",)),
    Tool("get_map", "Describe the map",
         "The datasets on the map, their styles and legend rows, and every "
         "setting that is not at its default.", Tools.get_map, {},
         reads_only=True),
    Tool("render_map", "Show the map",
         "Draw the map and return it as an image, laid out as it will be "
         "saved.", Tools.render_map,
         {"width": {"type": "integer", "minimum": 200, "maximum": 3000,
                    "description": "Pixels (default 1000)."}},
         reads_only=True),
    Tool("save_map", "Save the map",
         "Write the map to files. The extension says what: an image ("
         + " ".join(ext for ext in OUTPUT_EXTENSIONS
                    if ext not in (".py", ".r", ".pymappr"))
         + "), a script that draws it (.py, .R), or a project to open in "
         "PyMappr (.pymappr). A file that is already there is left alone "
         "unless overwrite is true.", Tools.save_map,
         {"paths": {"type": "array", "minItems": 1,
                    "items": {"type": "string"},
                    "description": "Where to save it."},
          "dpi": {"type": "integer", "minimum": 10, "maximum": 2400,
                  "description": "Resolution of images."},
          "width_cm": {"type": "number", "minimum": 1, "maximum": 100,
                       "description": "Print width."},
          "overwrite": _flag("Replace files that are already there (default "
                             "false).")}, ("paths",), overwrites=True),
]
TOOLS = {tool.name: tool for tool in _TOOLS}


# --------------------------------------------------- checking arguments

_KINDS = {"string": str, "boolean": bool, "array": list, "object": dict,
          "null": type(None)}


def _is_kind(value, kind: str) -> bool:
    if kind in ("number", "integer"):
        return (isinstance(value, (int, float))
                and not isinstance(value, bool)
                and (kind == "number" or value == int(value)))
    return isinstance(value, _KINDS[kind])


# Time O(s a), space O(d): s values in the arguments, a alternatives a schema
# offers for one, nested d deep.
def check(value, schema: dict, name: str = "") -> None:
    """Raise MapError unless *value* fits *schema* (the parts of JSON Schema
    the tools above use)."""
    where = name or "the arguments"
    if "anyOf" in schema:
        problems = []
        for option in schema["anyOf"]:
            try:
                check(value, option, name)
                return
            except MapError as exc:
                problems.append(str(exc))
        raise MapError("; or ".join(dict.fromkeys(problems)))
    kinds = schema.get("type", [])
    kinds = [kinds] if isinstance(kinds, str) else kinds
    if kinds and not any(_is_kind(value, kind) for kind in kinds):
        raise MapError(f"{where} has to be {' or '.join(kinds)}, not "
                       f"{json.dumps(value)}")
    if "enum" in schema and value not in schema["enum"]:
        raise MapError(f"{where} cannot be {json.dumps(value)}; choose "
                       + ", ".join(map(str, schema["enum"])))
    if isinstance(value, dict):
        known = schema.get("properties", {})
        rest = schema.get("additionalProperties", True)
        for key in schema.get("required", []):
            if key not in value:
                raise MapError(f"{key} is missing"
                               + (f" from {name}" if name else ""))
        for key, item in value.items():
            path = f"{name}.{key}" if name else key
            if key in known:
                check(item, known[key], path)
            elif rest is False:
                raise MapError(f"there is no {path}"
                               + (f"; there is {', '.join(known)}"
                                  if known else ""))
            elif isinstance(rest, dict):
                check(item, rest, path)
    elif isinstance(value, list) and "items" in schema:
        for number, item in enumerate(value, start=1):
            check(item, schema["items"], f"{where} number {number}")
    for key, count in (("minItems", list), ("minProperties", dict)):
        if isinstance(value, count) and len(value) < schema.get(key, 0):
            raise MapError(f"{where} is empty")


# -------------------------------------------------------------- protocol

class Server:
    """Answers one message at a time; :func:`serve` does the reading and
    writing."""

    def __init__(self, store=None):
        self.tools = Tools(store)

    # Time O(l) besides the work asked for, space O(l): l bytes in the line.
    def answer(self, line: str | bytes) -> dict | list | None:
        """The reply to one line of input, or None when it wants none."""
        try:
            message = json.loads(line)
        except (ValueError, RecursionError) as exc:
            return self._error(None, ProtocolError(_PARSE,
                                                   f"not JSON: {exc}"))
        if isinstance(message, list) and message:   # 2025-03-26 has batches
            replies = [self._reply(item) for item in message]
            return [reply for reply in replies if reply is not None] or None
        return self._reply(message)

    def _reply(self, message) -> dict | None:
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return self._error(None, ProtocolError(
                _INVALID, "expected one JSON-RPC 2.0 message"))
        number, method = message.get("id"), message.get("method")
        if method is None and ("result" in message or "error" in message):
            return None             # a reply; nothing was asked
        if "id" not in message:
            return None             # a notification
        if (not isinstance(method, str) or isinstance(number, bool)
                or not isinstance(number, (str, int, float))):
            return self._error(None, ProtocolError(
                _INVALID, "a request has a method and an id"))
        try:
            params = message.get("params") or {}
            if not isinstance(params, dict):
                raise ProtocolError(_BAD_PARAMS, "params has to be an object")
            result = self._result(method, params)
        except ProtocolError as exc:
            return self._error(number, exc)
        except Exception as exc:  # noqa: BLE001 - the server outlives it
            traceback.print_exc(file=sys.stderr)
            return self._error(number, ProtocolError(
                _INTERNAL, f"{type(exc).__name__}: {exc}"))
        return {"jsonrpc": "2.0", "id": number, "result": result}

    @staticmethod
    def _error(number, problem: ProtocolError) -> dict:
        error = {"code": problem.code, "message": str(problem)}
        if problem.data is not None:
            error["data"] = problem.data
        return {"jsonrpc": "2.0", "id": number, "error": error}

    def _result(self, method: str, params: dict) -> dict:
        meta = params.get("_meta")
        meta = meta if isinstance(meta, dict) else {}
        version = meta.get(_META + "protocolVersion")
        if version is None and method != "server/discover":
            return self._legacy(method, params)
        if version is None or not isinstance(
                meta.get(_META + "clientCapabilities"), dict):
            raise ProtocolError(
                _BAD_PARAMS, f"_meta needs {_META}protocolVersion and "
                f"{_META}clientCapabilities")
        if version not in MODERN:
            raise ProtocolError(
                _BAD_VERSION, f"unsupported protocol version {version!r}",
                {"supported": [*MODERN, *LEGACY], "requested": version})
        if method == "server/discover":
            result = {"supportedVersions": [*MODERN, *LEGACY],
                      "capabilities": {"tools": {}},
                      "instructions": INSTRUCTIONS,
                      "ttlMs": _LIST_TTL_MS, "cacheScope": "public"}
        elif method == "tools/list":
            result = {**self._listing(), "ttlMs": _LIST_TTL_MS,
                      "cacheScope": "public"}
        elif method == "tools/call":
            result = self._call(params)
        else:
            raise ProtocolError(_NO_METHOD, f"no method {method!r}")
        return {"resultType": "complete", **result,
                "_meta": {_META + "serverInfo": self._info()}}

    def _legacy(self, method: str, params: dict) -> dict:
        if method == "initialize":
            wanted = params.get("protocolVersion")
            return {"protocolVersion": (wanted if wanted in LEGACY
                                        else LEGACY[0]),
                    "capabilities": {"tools": {}},
                    "serverInfo": self._info(), "instructions": INSTRUCTIONS}
        if method == "ping":
            return {}
        if method == "tools/list":
            return self._listing()
        if method == "tools/call":
            return self._call(params)
        raise ProtocolError(_NO_METHOD, f"no method {method!r}")

    @staticmethod
    def _info() -> dict:
        return {"name": "pymappr", "title": "PyMappr",
                "version": __version__}

    @staticmethod
    def _listing() -> dict:
        return {"tools": [tool.listing() for tool in _TOOLS]}

    def _call(self, params: dict) -> dict:
        tool = TOOLS.get(params.get("name"))
        if tool is None:
            raise ProtocolError(_BAD_PARAMS,
                                f"no tool called {params.get('name')!r}")
        given = params.get("arguments") or {}
        # A tool that fails leaves the map as it was.
        document, restore = self.tools.map, self.tools.map.snapshot()
        try:
            check(given, tool.listing()["inputSchema"])
            found = tool.run(self.tools, given)
        except MapError as exc:
            self.tools.map = document
            restore()
            return {"content": [{"type": "text", "text": str(exc)}],
                    "isError": True}
        except Exception as exc:  # noqa: BLE001 - told, not fatal
            self.tools.map = document
            restore()
            traceback.print_exc(file=sys.stderr)
            return {"content": [{"type": "text", "text":
                                 f"{tool.name} failed: "
                                 f"{type(exc).__name__}: {exc}"}],
                    "isError": True}
        text, image = found if isinstance(found, tuple) else (found, None)
        if isinstance(text, dict):
            text = json.dumps(text, ensure_ascii=False, indent=1)
        content = [{"type": "text", "text": text}]
        if image is not None:
            content.append({"type": "image", "mimeType": "image/png",
                            "data": base64.b64encode(image).decode("ascii")})
        return {"content": content, "isError": False}


# Time O(q) besides the work each asks for, space O(l): q requests, l bytes in
# the longest.
def serve() -> int:
    """Answer requests until stdin closes."""
    if sys.stdin is None or sys.stdout is None:
        return 1                    # PyMappr.exe; pymappr-cli.exe has them
    source, out = sys.stdin.buffer, sys.stdout.buffer
    # Only the protocol may go to stdout; whatever a library prints goes to
    # the log.
    sys.stdout = sys.stderr
    server = Server()
    for line in source:
        if not line.strip():
            continue
        reply = server.answer(line)
        if reply is None:
            continue
        try:
            # In ASCII: half of a surrogate pair in a file name could not be
            # written as UTF-8.
            out.write(json.dumps(reply).encode("ascii") + b"\n")
            out.flush()
        except BrokenPipeError:
            break
    return 0
