"""What gets drawn: every visible dataset turned into styled point groups and
the legend rows that describe them.

The app draws from this and the code export writes its scripts from it, so
the two cannot disagree about a colour, a label or a legend row. It is pure
- no Tk, no matplotlib - which is also what lets the tests cover it directly.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field

from pymappr.files.projects import DatasetEntry
from pymappr.styling.legend import (PUBLICATION_LEGEND, LegendOptions,
                                    format_count, is_hidden, legend_counts,
                                    legend_sections, manual_order,
                                    order_labels, override_label)
from pymappr.styling.styles import (BLANK_GROUP, LEGIBLE_MARKER_LIMIT,
                                    PointStyle, apply_override,
                                    attribute_style_maps, default_styles,
                                    group_points, marker_load, open_form,
                                    owner_map,
                                    resolve_nesting, row_key,
                                    style_by_attributes)

__all__ = ["DatasetLayout", "MapLayout", "column_key", "group_styles",
           "layout_points", "with_default_title", "editor_rows",
           "parent_name_column", "organise_publication_legend",
           "publication_style", "legend_warning",
           "column_values", "holotype_marking", "open_mask",
           "OPEN_GROUP_PREFIX"]


@dataclass
class DatasetLayout:
    """One dataset as drawn."""

    entry: DatasetEntry
    # (label, style, rows) per drawn group, in draw order. Hidden legend rows
    # are still here: hiding a row keeps its points on the map.
    groups: list = field(default_factory=list)
    # Group-by mode: raw group value -> the label drawn for it.
    label_map: dict = field(default_factory=dict)
    # Group-by mode: the legend rows, in legend order, hidden ones left out.
    rows: list = field(default_factory=list)
    # Symbol-by mode: this dataset's legend sections.
    sections: list = field(default_factory=list)
    attribute: bool = False
    # Group-by mode: where this dataset's colours start in the palette, so
    # several datasets on one map get distinct default colours.
    palette_offset: int = 0
    # (label, style, rows) for the rows drawn with open symbols (see
    # DatasetEntry.open_by), each group's in the open form of its style.
    # Drawn over the groups; their rows are not in groups.
    open_groups: list = field(default_factory=list)


@dataclass
class MapLayout:
    datasets: list
    # The sectioned legend, when any dataset is styled by Symbol by ...
    sections: list | None
    # ... otherwise the plain legend's rows, in order.
    row_order: list | None
    # A last legend row saying what open symbols mark - (label, style) -
    # or None when no open symbols are drawn.
    open_note: tuple | None = None

    # Time and space O(g): g groups.
    @property
    def groups(self) -> list:
        """Everything to draw, in draw order: open symbols last, on top."""
        return [group for _entry, group in self.owned_groups]

    @property
    def owned_groups(self) -> list:
        """:attr:`groups`, each with the dataset it comes from."""
        return ([(dataset.entry, group) for dataset in self.datasets
                 for group in dataset.groups]
                + [(dataset.entry, group) for dataset in self.datasets
                   for group in dataset.open_groups])


# The label prefix of an open-symbol draw group, which no legend row uses.
OPEN_GROUP_PREFIX = "_open: "


# Time and space O(n + v): n rows, v open values.
def open_mask(entry: DatasetEntry, rows):
    """Which of *rows* draw with open symbols, or None when none can."""
    key = column_key(entry, entry.open_by)
    if key is None or key not in rows.columns or not entry.open_values:
        return None
    values = {str(v) for v in entry.open_values}
    return rows[key].fillna("").astype(str).isin(values).to_numpy()


# Time O(n + u log u), space O(n): n rows, u distinct values.
def column_values(entry: DatasetEntry, label: str) -> list[str]:
    """The distinct non-blank values of a name column, sorted."""
    key = column_key(entry, label)
    frame = entry.dataset.frame
    if key is None or key not in frame.columns:
        return []
    values = frame[key].fillna("").astype(str).str.strip()
    return sorted(v for v in values.unique() if v)


# Column names a type-status column goes by, compared in lower case.
_TYPE_STATUS_NAMES = ("type status", "typestatus", "type", "status",
                      "type material")


# Time O(n + u log u) for each type-status column, space O(n): n rows, u
# distinct values.
def holotype_marking(entry: DatasetEntry) -> tuple[str, str] | None:
    """(column, value) marking the holotypes, when the dataset has a
    type-status column with a "Holotype" value; None otherwise."""
    for label in entry.dataset.name_labels:
        if label.strip().lower() not in _TYPE_STATUS_NAMES:
            continue
        for value in column_values(entry, label):
            if value.lower() == "holotype":
                return label, value
    return None


# Time O(n c + g v), space O(n c): n rows of c columns in g groups, v open
# values.
def _split_open(layout: DatasetLayout) -> None:
    """Move the rows marked by the entry's open_by/open_values out of each
    group into an open-symbol group of the same style."""
    kept = []
    for label, style, rows in layout.groups:
        mask = open_mask(layout.entry, rows)
        if mask is None or not mask.any():
            kept.append((label, style, rows))
            continue
        kept.append((label, style, rows[~mask]))
        layout.open_groups.append((OPEN_GROUP_PREFIX + label,
                                   open_form(style), rows[mask]))
    layout.groups = kept


# Time O(v^2), space O(v): v open values over all datasets, rarely more than
# one or two.
def _open_note(datasets: list, options: LegendOptions) -> tuple | None:
    """The legend row explaining the open symbols: the marked values, with
    a neutral open circle."""
    values: list[str] = []
    for dataset in datasets:
        if dataset.open_groups:
            values += [v for v in dataset.entry.open_values
                       if v not in values]
    if not values:
        return None
    return (", ".join(values),
            open_form(PointStyle(color=options.symbol_swatch_color,
                                 marker="Circle", size=30.0)))


# Time and space O(c): c name columns.
def column_key(entry: DatasetEntry, label: str) -> str | None:
    """The frame column (name1, name2, ...) for a name-column label, or None
    for "" / "None"."""
    if not label or label == "None":
        return None
    keys = dict(zip(entry.dataset.name_labels, entry.dataset.name_keys))
    return keys.get(label)


# Time O(n c), space O(n): n rows, c name columns.
def parent_name_column(dataset, group_by: str) -> str:
    """The label of the name column that *group_by* is built on, or "".

    Genus is the parent of a combined "Genus Species" column: it has fewer
    distinct values, and each row's Genus is the start of that row's full
    name. Colouring the full-name groups by their parent puts the species of
    one genus in one shade and lets their shapes restart inside it. The
    species epithet is not a parent - it does not lead the name - and a
    column with a blank cell is not either, since a blank prefixes every
    name. With several candidates the one closest to *group_by* (the most
    distinct values) wins. Returns "" when nothing qualifies.
    """
    keys = dict(zip(dataset.name_labels, dataset.name_keys))
    group_key = keys.get(group_by)
    if group_key is None:
        return ""
    frame = dataset.frame

    def text(key):
        return frame[key].fillna("").astype(str).str.strip()

    names = text(group_key)
    best, best_count = "", 0
    for label, key in keys.items():
        if key == group_key:
            continue
        parts = text(key)
        count = parts.nunique()
        if (count >= names.nunique() or count <= best_count
                or (parts == "").any()
                or not all(name.startswith(part)
                           for name, part in zip(names, parts))):
            continue
        best, best_count = label, count
    return best


# Time O(n c), space O(n): n rows over all datasets, c name columns.
def organise_publication_legend(entries,
                                options: LegendOptions) -> LegendOptions:
    """Arrange the legend for a journal figure: species rows sorted A-Z, each
    genus a block in its own shade.

    Three shades alone cannot separate every species, but shade by genus plus
    a shape that restarts within each genus can, and sorting keeps a genus's
    rows together. A dataset already coloured by a column keeps that choice,
    and a manual order is the user's own arrangement, so neither is touched.
    Sets ``color_by`` on the entries and returns the adjusted *options*.
    """
    for entry in entries:
        if not entry.color_by:
            entry.color_by = parent_name_column(entry.dataset,
                                                entry.group_by)
    if options.order == "manual":
        return options
    return dataclasses.replace(options, order="az")


# Time O(n c + u log u), space O(n): n rows over all datasets, c name columns,
# u distinct type statuses.
def publication_style(entries, options: LegendOptions) -> LegendOptions:
    """The points and legend of the Standard preset, for a journal figure:
    varied shapes, holotypes as open symbols, and a plain boxed legend with
    italic names sorted A-Z and shaded by genus. Changes the *entries* and
    returns the adjusted legend *options*."""
    options = dataclasses.replace(options, **PUBLICATION_LEGEND)
    if not (options.title or "").strip():
        # No heading for a journal legend: the caption says what the symbols
        # are, and a column name ("Genus Species") reads oddly. A title the
        # user typed is kept.
        options = dataclasses.replace(options, show_title=False)
    options = organise_publication_legend(entries, options)
    for entry in entries:
        # Three shades alone cannot tell more than three groups apart.
        entry.vary_symbols = True
        # When a Type status column names the holotypes and the user has not
        # chosen open symbols already.
        marking = None if entry.open_by else holotype_marking(entry)
        if marking:
            entry.open_by, value = marking
            entry.open_values = [value]
    return options


# Time O(n log n), space O(n): n rows over all datasets.
def legend_warning(entries, options: LegendOptions,
                   palette: list[str]) -> str:
    """What the legend cannot make clear about these datasets, or "": columns
    nested by force although they cross, which hides rows, or more shapes
    than stay easy to tell apart."""
    if options.hierarchy == "always":
        for entry in entries:
            color_key = column_key(entry, entry.color_by)
            symbol_key = column_key(entry, entry.symbol_by)
            if (color_key is None or symbol_key is None
                    or resolve_nesting(entry.dataset.frame, color_key,
                                       symbol_key, "auto")):
                continue
            # Each symbol value then appears under several colours on the map
            # but only once in the legend.
            return (f"{entry.name}: \N{LEFT DOUBLE QUOTATION MARK}"
                    f"{entry.symbol_by}\N{RIGHT DOUBLE QUOTATION MARK} does "
                    f"not nest inside \N{LEFT DOUBLE QUOTATION MARK}"
                    f"{entry.color_by}\N{RIGHT DOUBLE QUOTATION MARK}, so "
                    "each shape is listed under the first color it appears "
                    "in. Set Hierarchy to Auto for two independent keys.")
    worst, worst_entry = 0, None
    for entry in entries:
        symbol_key = column_key(entry, entry.symbol_by)
        if symbol_key is None:
            continue
        load = marker_load(entry.dataset.frame,
                           column_key(entry, entry.color_by), symbol_key,
                           options.hierarchy, palette)
        if load > worst:
            worst, worst_entry = load, entry
    if worst <= LEGIBLE_MARKER_LIMIT or worst_entry is None:
        return ""
    return (f"{worst_entry.name}: \N{LEFT DOUBLE QUOTATION MARK}"
            f"{worst_entry.symbol_by}\N{RIGHT DOUBLE QUOTATION MARK} needs "
            f"{worst} shapes, more than the {LEGIBLE_MARKER_LIMIT} that stay "
            "easy to tell apart. Consider a Color by column that groups "
            "them, or filtering to fewer values.")


def _visible(entries) -> list[DatasetEntry]:
    return [e for e in entries if e.visible and len(e.dataset)]


def with_default_title(entries, options: LegendOptions) -> LegendOptions:
    """*options* with the title defaulted: a single dataset in group-by mode
    is titled by its group-by column. In Symbol-by mode the sections name the
    columns, and with several datasets no one column fits. With the title
    turned off there is none, typed or defaulted."""
    if not options.show_title:
        return dataclasses.replace(options, title=None)
    if options.title is not None:
        return options
    visible = _visible(entries)
    if len(visible) == 1 and column_key(visible[0],
                                        visible[0].symbol_by) is None:
        return dataclasses.replace(options,
                                   title=visible[0].group_by or None)
    return options


# Time O(n log n), space O(n): n rows. The sort in split_rows sets it.
def group_styles(entry: DatasetEntry, palette: list[str],
                 palette_offset: int = 0) -> dict[str, PointStyle]:
    """Group label -> style in group-by mode, from the whole dataset (so a
    group keeps its look while the filter hides others), with the user's
    per-row customizations applied."""
    frame = entry.dataset.frame
    groups = group_points(frame, column_key(entry, entry.group_by))
    labels = [label for label, _sub in groups]
    color_key = column_key(entry, entry.color_by)
    color_keys = None
    if color_key is not None and color_key in frame.columns:
        # One colour per group: its value in the Color by column, so every
        # cat group shares "Felines"' colour.
        color_keys = [str(sub[color_key].iloc[0]) if len(sub) else ""
                      for _label, sub in groups]
    fresh = default_styles(labels, color_keys=color_keys,
                           vary_symbols=entry.vary_symbols,
                           palette_offset=palette_offset, palette=palette)
    return {label: apply_override(fresh[label], entry.legend_overrides.get(
                row_key("group", label)))
            for label in labels}


# Time O(n log n + n c), space O(n c): n rows of c columns. The sort in
# split_rows sets it.
def _plain_layout(entry, shown, palette, palette_offset, multi, used,
                  options) -> tuple[DatasetLayout, int]:
    """The dataset's layout and where the next dataset's colours start."""
    styles = group_styles(entry, palette, palette_offset)
    layout = DatasetLayout(entry=entry, palette_offset=palette_offset)
    groups = group_points(shown, column_key(entry, entry.group_by))
    total = sum(len(sub) for _label, sub in groups)
    counts: dict[str, int] = {}
    placed: dict[str, int] = {}
    for label, sub in groups:
        override = entry.legend_overrides.get(row_key("group", label))
        display = override_label(override)
        if display is None:
            # With several datasets, a lone "All points" group takes its
            # dataset's name and a label another dataset already used gets
            # the name appended. A row the user named is left alone.
            display = (options.blank_label or label if label == BLANK_GROUP
                       else label)
            if multi and label == "All points":
                display = entry.name
            elif multi and display in used:
                display = f"{display} ({entry.name})"
        used.add(display)
        if options.counts:
            display = format_count(display, len(sub), total,
                                   options.count_format)
        style = styles.get(label, PointStyle())
        layout.label_map[label] = display
        layout.groups.append((display, style, sub))
        if is_hidden(override):
            continue
        layout.rows.append((display, style))
        counts[display] = len(sub)
        placed[display] = manual_order(override)
    if options.order == "manual":
        order = sorted(counts, key=lambda text: placed[text])
    else:
        order = order_labels(list(counts), options.order,
                             lambda text: counts.get(text, 0))
    rank = {text: i for i, text in enumerate(order)}
    layout.rows.sort(key=lambda row: rank[row[0]])
    return layout, palette_offset + len(styles)


# Time O(n log n + n c), space O(n c): n rows of c columns.
def _attribute_layout(entry, shown, palette, multi,
                      options) -> DatasetLayout:
    frame = entry.dataset.frame
    color_key = column_key(entry, entry.color_by)
    symbol_key = column_key(entry, entry.symbol_by)
    # Colours and shapes come from the whole dataset, so they stay put while
    # the filter hides values.
    color_map, symbol_map = attribute_style_maps(
        frame, color_key, symbol_key, options.hierarchy, palette=palette)
    nested = resolve_nesting(frame, color_key, symbol_key, options.hierarchy)
    groups = style_by_attributes(shown, color_key, symbol_key, color_map,
                                 symbol_map, entry.legend_overrides, nested,
                                 palette=palette)
    filtering = shown is not frame

    def shown_values(key):
        # None means "no filter", which the legend treats differently from
        # "every value happens to be shown".
        if not filtering or key is None or key not in shown.columns:
            return None
        return set(shown[key].fillna(""))

    counts = (legend_counts(shown, color_key, symbol_key)
              if (options.counts or options.orders_by_count) else {})
    sections = legend_sections(
        frame, color_key, symbol_key, color_map, symbol_map, entry.color_by,
        entry.symbol_by, shown_colors=shown_values(color_key),
        shown_symbols=shown_values(symbol_key), counts=counts,
        prefix=(f"{entry.name}: " if multi and options.dataset_prefix
                else ""),
        options=options, overrides=entry.legend_overrides)
    return DatasetLayout(entry=entry, groups=groups, sections=sections,
                         attribute=True)


# Time O(n log n + n c), space O(n c): n rows of c columns over all datasets,
# however many groups they fall into.
def layout_points(entries, options: LegendOptions, palette: list[str],
                  shown=None) -> MapLayout:
    """Every visible dataset's point groups and legend.

    *shown(entry)* returns the rows to draw - the filter bar's selection in
    the app; every row when omitted, as in the code export. A dataset with a
    Symbol by column gets the sectioned color + symbol key; when any dataset
    does, the rest join it as titled sections of their own.
    """
    visible = _visible(entries)
    multi = len(visible) > 1
    sectioned = any(column_key(e, e.symbol_by) for e in visible)
    datasets: list[DatasetLayout] = []
    sections: list = []
    row_order: list[str] = []
    palette_offset = 0
    used: set[str] = set()
    for entry in visible:
        rows = shown(entry) if shown else entry.dataset.frame
        if column_key(entry, entry.symbol_by):
            layout = _attribute_layout(entry, rows, palette, multi, options)
            sections += layout.sections
        else:
            layout, palette_offset = _plain_layout(
                entry, rows, palette, palette_offset, multi, used, options)
            row_order += [text for text, _style in layout.rows]
            if sectioned and layout.rows:
                sections.append((entry.name if options.section_titles
                                 else "", layout.rows))
        _split_open(layout)
        datasets.append(layout)
    return MapLayout(datasets=datasets,
                     sections=sections if sectioned else None,
                     row_order=None if sectioned else row_order,
                     open_note=_open_note(datasets, options))


# ------------------------------------------------------------ legend editor

# Time O(n log n), space O(n): n rows.
def editor_rows(entry: DatasetEntry, options: LegendOptions,
                palette: list[str], palette_offset: int = 0) -> list:
    """The dataset's legend rows for the row editor, as
    ``(key, value, PointStyle, depth)`` in the order the legend draws them.

    In group-by mode these are the groups; with Symbol by they are the colour
    values, the symbol values, or the nested pairs, whichever the key is made
    of - so the editor lists exactly what the legend shows.
    """
    frame = entry.dataset.frame
    color_key = column_key(entry, entry.color_by)
    symbol_key = column_key(entry, entry.symbol_by)
    if symbol_key is None:
        return _ordered(
            [(row_key("group", label), label, style, 0) for label, style
             in group_styles(entry, palette, palette_offset).items()], entry)

    color_map, symbol_map = attribute_style_maps(
        frame, color_key, symbol_key, options.hierarchy, palette=palette)
    if resolve_nesting(frame, color_key, symbol_key, options.hierarchy):
        owner = owner_map(frame, symbol_key, color_key)
        children: dict[str, list[str]] = {}
        for kid in symbol_map:
            children.setdefault(owner.get(kid, ""), []).append(kid)
        rows: list = []
        for value, color in color_map.items():
            rows.append((row_key("color", value), value,
                         PointStyle(color=color, marker="Circle"), 0))
            heading = entry.legend_overrides.get(row_key("color", value))
            color = (heading or {}).get("color") or color
            rows += _ordered(
                [(row_key("pair", value, kid), kid,
                  PointStyle(color=color, marker=symbol_map[kid]), 1)
                 for kid in children.get(value, [])],
                entry)
        return _ordered(rows, entry, blocks=True)
    return (_ordered([(row_key("color", value), value,
                       PointStyle(color=color, marker="Circle"), 0)
                      for value, color in color_map.items()], entry)
            + _ordered([(row_key("symbol", value), value,
                         PointStyle(color=options.symbol_swatch_color,
                                    marker=marker), 0)
                        for value, marker in symbol_map.items()], entry))


# Time O(m log m), space O(m): m rows.
def _ordered(rows: list, entry: DatasetEntry, blocks: bool = False) -> list:
    """Editor rows in manual order, rows never placed keeping the order the
    data gave them. With *blocks*, each depth-0 row carries the children that
    follow it, so moving a genus moves its species too."""
    def position(key):
        return manual_order(entry.legend_overrides.get(key))

    if not blocks:
        return [row for _i, row in sorted(
            enumerate(rows), key=lambda item: (position(item[1][0]),
                                               item[0]))]
    grouped: list = []
    for row in rows:
        if row[3] == 0:
            grouped.append([row])
        elif grouped:
            grouped[-1].append(row)
    ordered = sorted(enumerate(grouped),
                     key=lambda item: (position(item[1][0][0]), item[0]))
    return [row for _i, block in ordered for row in block]
