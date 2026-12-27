"""PyMappr from the command line: ``python -m pymappr render points.csv -o
map.png``. ``pymappr/__main__.py`` starts this rather than the window when
the first argument is one of these commands."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from pymappr import __version__
from pymappr.files import projects
from pymappr.headless.document import (OUTPUT_EXTENSIONS, MapDocument,
                                       look_at_file, preset_names)
from pymappr.headless.settings import (MapError, find_settings,
                                       parse_assignment)
from pymappr.styling.styles import MARKERS

__all__ = ["main", "describe_file", "describe_settings"]

_EXAMPLES = """\
examples:
  pymappr render points.csv -o map.png
  pymappr render points.csv --preset Standard --combine Genus,Species -o fig1.pdf
  pymappr render old.pymappr --data new.csv -o new.png     (the same map, new data)
  pymappr render points.csv --set map.projection=Robinson --set map.ocean=blue -o map.svg
  pymappr batch points.csv --by Species --preset Standard --out-dir maps
  pymappr options projection                    (settings for --set, and their values)
"""


def _list(text: str) -> list[str]:
    return [part.strip() for part in text.split(",") if part.strip()]


def _size(text: str) -> tuple[float, float]:
    try:
        width, height = (float(part) for part in text.lower().split("x"))
    except ValueError:
        width = height = 0.0
    if not (1 <= width <= 60 and 1 <= height <= 60):
        raise argparse.ArgumentTypeError(
            f"{text!r} is not a size in inches such as 9x6.5")
    return width, height


def _add_data_options(parser) -> None:
    data = parser.add_argument_group("reading the data")
    data.add_argument("--sheet", help="worksheet of a workbook")
    data.add_argument("--lon", metavar="COLUMN", help="longitude column "
                      "(found by its name when not given)")
    data.add_argument("--lat", metavar="COLUMN", help="latitude column")
    data.add_argument("--no-headers", action="store_true",
                      help="the first row is data already")
    data.add_argument("--where", action="append", default=[],
                      metavar="COLUMN=VALUE",
                      help="keep only these rows; repeat it for more values "
                      "or more columns")


def _add_map_options(parser) -> None:
    style = parser.add_argument_group("the map")
    style.add_argument("--preset", help="Standard, a preset saved in the app, "
                       "or a .pymappr-preset file")
    style.add_argument("--set", action="append", default=[], dest="settings",
                       metavar="NAME=VALUE",
                       help="any setting; `pymappr options` lists them")
    style.add_argument("--area", help="data, a region such as Europe, or "
                       "WEST,SOUTH,EAST,NORTH in degrees")
    style.add_argument("--group-by", metavar="COLUMN",
                       help="one legend row for each value")
    style.add_argument("--color-by", metavar="COLUMN")
    style.add_argument("--symbol-by", metavar="COLUMN")
    style.add_argument("--open-by", metavar="COLUMN=VALUE",
                       help="draw these points as open symbols")
    style.add_argument("--combine", type=_list, metavar="COLUMN,COLUMN",
                       help="join columns into one and group by it: "
                       "Genus,Species")
    style.add_argument("--vary-symbols", action="store_true",
                       help="a shape as well as a color for each group")
    style.add_argument("--size", type=_size, metavar="WxH",
                       help="figure in inches (9x6.5)")
    style.add_argument("--dpi", help="resolution of images (200)")
    style.add_argument("--width", metavar="CM", help="print width")
    parser.add_argument("--overwrite", action="store_true",
                        help="replace files that are already there")
    parser.add_argument("-q", "--quiet", action="store_true",
                        help="say nothing but errors")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pymappr", description="Make maps without opening the window. "
        "With no arguments, PyMappr opens as usual.",
        epilog=_EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version",
                        version=f"PyMappr {__version__}")
    commands = parser.add_subparsers(dest="command", required=True,
                                     metavar="COMMAND")

    render = commands.add_parser(
        "render", help="make one map",
        description="Make one map from a project or from data files. A "
        "project with --data is a template: its settings and styles, with "
        "the new data in place of its own.")
    render.add_argument("source", nargs="?", metavar="PROJECT_OR_DATA",
                        help="a .pymappr project, or a data file")
    render.add_argument("--data", action="append", default=[], metavar="FILE",
                        help="CSV, TSV, text, Excel or OpenDocument; repeat "
                        "it for more datasets")
    render.add_argument("-o", "--output", action="append", required=True,
                        metavar="FILE", help="what to write, by extension: "
                        + " ".join(OUTPUT_EXTENSIONS)
                        + "; repeat it for more files")
    _add_data_options(render)
    _add_map_options(render)

    batch = commands.add_parser(
        "batch", help="make many maps the same way",
        description="Make the same map again and again: one for each data "
        "file, or with --by one for each value of a column.")
    batch.add_argument("data", nargs="+", metavar="FILE")
    batch.add_argument("--by", metavar="COLUMN",
                       help="one map for each value of this column")
    batch.add_argument("--template", metavar="PROJECT",
                       help="a .pymappr project whose settings and styles "
                       "the maps take")
    batch.add_argument("--same-area", action="store_true",
                       help="with --by, every map shows the area of all the "
                       "points")
    batch.add_argument("--out-dir", default=".", metavar="FOLDER")
    batch.add_argument("--format", type=_list, default=["png"], metavar="EXT",
                       help="png, pdf, py ... or several: png,pymappr")
    _add_data_options(batch)
    _add_map_options(batch)

    inspect = commands.add_parser(
        "inspect", help="show what a data file or a project holds")
    inspect.add_argument("file")
    inspect.add_argument("--sheet")
    inspect.add_argument("--json", action="store_true")

    options = commands.add_parser(
        "options", help="list the settings --set takes",
        description="List the settings --set takes, their defaults and what "
        "they can be.")
    options.add_argument("search", nargs="?", default="",
                         help="only those with this in the name or values")
    options.add_argument("--json", action="store_true")

    listing = commands.add_parser("presets", help="list the presets")
    listing.add_argument("--json", action="store_true")

    commands.add_parser(
        "mcp", help="serve PyMappr to an AI agent (Model Context Protocol, "
        "over stdin and stdout)")
    return parser


# --------------------------------------------------------------- the maps

def _where(pairs: list[str]) -> dict[str, list[str]]:
    wanted: dict[str, list[str]] = {}
    for pair in pairs:
        column, found, value = pair.partition("=")
        if not found or not column.strip():
            raise MapError(f"expected COLUMN=VALUE, got {pair!r}")
        wanted.setdefault(column.strip(), []).append(value.strip())
    return wanted


def _add_file(document, args, path: str, where: dict | None = None) -> list:
    _entry, notes = document.add_file(
        path, sheet=args.sheet, headers=False if args.no_headers else None,
        longitude=args.lon, latitude=args.lat, combine=args.combine,
        where={**_where(args.where), **(where or {})})
    return notes


def _data_only(args) -> None:
    """Refuse the options about reading a data file when there is none."""
    given = [option for option, value in (
        ("--where", args.where), ("--sheet", args.sheet), ("--lon", args.lon),
        ("--lat", args.lat), ("--no-headers", args.no_headers)) if value]
    if given:
        raise MapError(f"{', '.join(given)}: only for a data file, and there "
                       "is none; add it with --data")


# Time O(n c + n log n), space O(n c): n rows over all datasets, c columns,
# plus the settings.
def _dress(document: MapDocument, args) -> list[str]:
    """Everything the options say about the look of the map: the preset
    first, so that the rest can change it."""
    notes = document.apply_preset(args.preset) if args.preset else []
    open_by, _found, open_value = (args.open_by or "").partition("=")
    chosen = {"group_by": args.group_by, "color_by": args.color_by,
              "symbol_by": args.symbol_by, "open_by": open_by or None,
              "open_values": [open_value] if open_value else None,
              "vary_symbols": args.vary_symbols or None}
    if any(value is not None for value in chosen.values()):
        if not document.entries:
            raise MapError("there is no data to style")
        for entry in document.entries:
            document.style(entry, **chosen)
    settings = dict(parse_assignment(text) for text in args.settings)
    if args.dpi:
        settings["map.dpi"] = args.dpi
    if args.width:
        settings["map.export_width"] = args.width
    if settings:
        document.set_all(settings)
    if args.area:
        document.set_area(args.area)
    return notes


def _say(args, *lines: str) -> None:
    if not args.quiet:
        for line in lines:
            print(line)


def _warn(args, notes, about: str = "") -> None:
    if not args.quiet:
        for note in dict.fromkeys(notes):
            print(f"pymappr: {about}{note}", file=sys.stderr)


def _new(args, project: str | None = None, store=None) -> MapDocument:
    if project:
        return MapDocument.open(project, store, args.size)
    return MapDocument(store, args.size)


def _is_project(path: str | None) -> bool:
    return (Path(path).suffix.lower() == projects.PROJECT_EXTENSION
            if path else False)


# Time O(k) images drawn and written besides reading the data, space O(n c +
# p): k outputs, n rows, c columns, p pixels in the largest.
def _render(args) -> int:
    data = list(args.data)
    project = args.source if _is_project(args.source) else None
    if args.source and not project:
        data.insert(0, args.source)
    if not data:
        _data_only(args)
    outputs = [_writable(path, args.overwrite) for path in args.output]
    if len({path.resolve() for path in outputs}) < len(outputs):
        raise MapError("the same output file is given twice")
    document = _new(args, project)
    notes = []
    if data:
        document.clear_data()
        for path in data:
            notes += _add_file(document, args, path)
    elif args.combine:
        for entry in document.entries:
            document.style(entry, combine=args.combine)
    notes += _dress(document, args)
    for path in outputs:
        _say(args, f"wrote {document.save(path, args.overwrite)}")
    _warn(args, notes + document.notes())
    return 0


def _writable(path: str | Path, overwrite: bool) -> Path:
    path = Path(path).expanduser()
    if path.suffix.lower() not in OUTPUT_EXTENSIONS:
        raise MapError(f"cannot save {path.name!r}; the name has to end in "
                       "one of " + " ".join(OUTPUT_EXTENSIONS))
    if path.exists() and not overwrite:
        raise MapError(f"{path} is already there; --overwrite replaces it")
    return path


# Time O(n c + n log n) besides far_points, space O(n c): n rows, c columns.
def _jobs_by(args, path: str) -> list[tuple]:
    """(name, file, which rows, the area of all of them) for each value of
    the --by column."""
    whole = _new(args)
    entry, _notes = whole.add_file(
        path, sheet=args.sheet, where=_where(args.where),
        headers=False if args.no_headers else None,
        longitude=args.lon, latitude=args.lat, combine=args.combine)
    label = whole.column(entry, args.by)
    if not label:
        raise MapError("--by needs a column: "
                       + ", ".join(entry.dataset.name_labels))
    values = whole.values(entry, label)
    if not values:
        raise MapError(f"{label} is blank in every row")
    blank = whole.count(entry, label, "")
    if blank:
        _warn(args, [f"{Path(path).name}: {blank} rows have no {label} and "
                     "are on no map"])
    area = whole.data_area() if args.same_area else None
    stem = Path(path).stem
    return [(f"{stem} {value}" if len(args.data) > 1 else value, path,
             {label: [value]}, area) for value in values]


# Time O(j (n c + d) + k^2), space O(j + n c): j maps, each reading its file of
# n rows and c columns and drawing in d; k of the maps share one name.
def _batch(args) -> int:
    kinds = list(dict.fromkeys("." + kind.lstrip(".").lower()
                               for kind in args.format))
    jobs, failed = [], 0
    for path in args.data:
        try:
            jobs += (_jobs_by(args, path) if args.by
                     else [(Path(path).stem, path, None, None)])
        except MapError as exc:
            failed += 1
            print(f"pymappr: {Path(path).name}: {exc}", file=sys.stderr)
    folder = Path(args.out_dir).expanduser()
    # Without regard to case: some disks take "A" and "a" for one file.
    taken: set[str] = set()
    paths = []
    for job in jobs:
        plain = name = projects.safe_filename(job[0])
        count = 1
        while name.casefold() in taken:
            count += 1
            name = f"{plain} ({count})"
        taken.add(name.casefold())
        paths.append([_writable(folder / (name + kind), args.overwrite)
                      for kind in kinds])

    from pymappr.geo.layers import LayerStore

    store = LayerStore()            # the base map is read only once
    for (name, path, where, area), outputs in zip(jobs, paths):
        try:
            document = _new(args, args.template, store)
            document.clear_data()
            document.name = name
            notes = _add_file(document, args, path, where)
            notes += _dress(document, args)
            if area and not args.area:
                document.set_area(area)
            for output in outputs:
                _say(args, f"wrote {document.save(output, args.overwrite)}")
            _warn(args, notes + document.notes(), f"{name}: ")
        except MapError as exc:
            failed += 1
            print(f"pymappr: {name}: {exc}", file=sys.stderr)
    if failed:
        print(f"pymappr: {failed} could not be made", file=sys.stderr)
    return 1 if failed else 0


# --------------------------------------------------------------- listings

# Time and space O(n c): n rows, c columns.
def describe_file(path: str, sheet: str | None = None) -> dict:
    """A data file in plain values: its columns, what is in them, and which
    hold the coordinates."""
    look = look_at_file(path, sheet)
    columns = []
    for name in look.frame.columns:
        values = look.frame[name]
        kinds = list(dict.fromkeys(v for v in values.str.strip() if v))
        columns.append({"name": name, "different_values": len(kinds),
                        "examples": kinds[:5]})
    found = {"file": look.path, "rows": len(look.frame),
             "has_headers": look.headers, "columns": columns}
    if look.sheets:
        found.update(sheets=look.sheets, sheet=look.sheet)
    if look.problem:
        found["problem"] = look.problem
    if look.mapping is not None:
        found.update(longitude=look.mapping.longitude,
                     latitude=look.mapping.latitude)
    if look.dataset is not None:
        frame = look.dataset.frame
        found["usable_rows"] = len(frame)
        found["skipped"] = look.dataset.skipped[:10]
        if len(frame):
            found["extent"] = {
                "west": float(frame["lon"].min()),
                "south": float(frame["lat"].min()),
                "east": float(frame["lon"].max()),
                "north": float(frame["lat"].max())}
    return found


# Time and space O(n c) for a table of n rows and c columns; for a project,
# that of MapDocument.describe.
def _inspect(args) -> int:
    if _is_project(args.file):
        found = MapDocument.open(args.file).describe()
        if not args.json:
            print(f"{found['name']} (project)")
            for data in found["datasets"]:
                print(f"  {data['name']}: {data['points']} points; columns "
                      + ", ".join(data["columns"]))
            print("settings changed from the defaults:")
            for name, value in found["settings"].items():
                print(f"  {name}={value}")
            return 0
    else:
        found = describe_file(args.file, args.sheet)
        if not args.json:
            print(f"{found['file']}: {found['rows']} rows"
                  + (f", sheet {found['sheet']} of "
                     f"{', '.join(found['sheets'])}"
                     if "sheets" in found else ""))
            for column in found["columns"]:
                role = ("longitude" if column["name"] == found.get("longitude")
                        else "latitude" if column["name"]
                        == found.get("latitude") else "")
                print(f"  {column['name']}" + (f" [{role}]" if role else "")
                      + f": {column['different_values']} different, such as "
                      + ", ".join(column["examples"][:3]))
            if "usable_rows" in found:
                print(f"{found['usable_rows']} rows have usable coordinates")
            for problem in [*found.get("skipped", []),
                            *([found["problem"]] if "problem" in found
                              else [])]:
                print(f"  {problem}")
            return 0
    print(json.dumps(found, indent=2))
    return 0


def describe_settings(search: str = "") -> list[dict]:
    return [{"name": setting.name, "default": setting.default,
             "takes": setting.takes(),
             **({"about": setting.help} if setting.help else {})}
            for setting in find_settings(search)]


def _options(args) -> int:
    found = describe_settings(args.search)
    if args.json:
        print(json.dumps(found, indent=2))
        return 0
    if not found:
        raise MapError(f"no setting has {args.search!r} in it")
    for setting in found:
        default = setting["default"]
        shown = ("automatic" if default in (None, "") else
                 {True: "yes", False: "no"}.get(default, default)
                 if isinstance(default, bool) else default)
        print(f"{setting['name']}={shown}")
        print(f"    {setting['takes']}"
              + (f"  ({setting['about']})" if "about" in setting else ""))
    if not args.search:
        print(f"\nmarkers: {', '.join(MARKERS)}")
    return 0


def _presets(args) -> int:
    names = preset_names()
    print(json.dumps(names) if args.json
          else "\n".join(names))
    return 0


def _joined_area(argv: list[str]) -> list[str]:
    """``--area -80,-40,-30,10`` as one argument: before Python 3.13,
    argparse takes a value that starts with a minus for an option."""
    joined: list[str] = []
    for word in argv:
        if joined and joined[-1] == "--area" and re.match(r"-[\d.]", word):
            joined[-1] += f"={word}"
        else:
            joined.append(word)
    return joined


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(
        _joined_area(sys.argv[1:] if argv is None else argv))
    if args.command == "mcp":
        from pymappr.headless.mcp_server import serve

        return serve()
    run = {"render": _render, "batch": _batch, "inspect": _inspect,
           "options": _options, "presets": _presets}[args.command]
    # A redirected Windows console may use a code page without a degree sign.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    try:
        return run(args)
    except MapError as exc:
        print(f"pymappr: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
