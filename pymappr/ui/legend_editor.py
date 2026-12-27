"""Per-row legend editor: rename, hide, reorder, and restyle each row.

The rows are whatever the legend is currently made of - groups in group-by
mode, or color values, symbol values and nested pairs in the two-attribute
modes. Editing works the same way in all of them, which it did not used to:
the dialog simply refused to open whenever Symbol by was set.

Changes apply to the map immediately via the *on_change* callback.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from pymappr.styling.styles import MARKERS, PointStyle
from pymappr.ui import theme
from pymappr.ui.control_panel import TYPING_PAUSE_MS
from pymappr.ui.controls import ColorWell, ScrollArea, note
from pymappr.ui.dialog import Dialog

# Blank means "leave it as the styling rules worked it out", so a row that
# was only renamed still follows a palette change.
_UNSET = ""


class LegendEditorDialog(Dialog):
    """*rows* is ``[(key, value, default PointStyle, depth), ...]`` and
    *overrides* is the dataset's ``legend_overrides`` dict, edited in
    place."""

    # Time O(m + b^2), space O(m): m rows, each a line of widgets, and b in the
    # longest block under one heading.
    def __init__(self, master, rows: list, overrides: dict, on_change,
                 on_reorder=None):
        super().__init__(master, "Customize Legend", resizable=(True, True))
        self.rows = list(rows)
        self.overrides = overrides
        self.on_change = on_change
        # Moving a row is meaningless unless the legend is set to order
        # manually, so the app switches it over rather than leaving the
        # button looking broken.
        self.on_reorder = on_reorder or on_change
        self._widgets: dict[str, dict] = {}
        self._pending_redraw: str | None = None

        note(self.body,
             "Untick a row to leave it out of the legend; its points stay on "
             "the map. A blank label uses the value from the data.",
             pady=(0, theme.px(10)))

        # The headings are the first row of the same grid as the rows, so
        # they line up with them.
        row_height = theme.px(31)
        area = ScrollArea(self.body, width=theme.px(680),
                          height=min(row_height * (len(self.rows) + 1),
                                     theme.px(460)))
        area.pack(fill="both", expand=True)
        for column, text in enumerate(("", "Row", "Label", "Color", "Symbol",
                                       "Size", "Move")):
            ttk.Label(area.body, text=text, style="Secondary.TLabel").grid(
                row=0, column=column, sticky="w", padx=theme.px(5))
        area.body.columnconfigure(1, weight=1)
        area.body.columnconfigure(2, weight=1)
        for index, (key, value, style, depth) in enumerate(self.rows):
            self._build_row(area.body, index, key, value, style, depth)

        self.buttons(default=("Done", self.destroy),
                     others=(("Reset All Rows", self._reset_all),))
        self.present()
        self.grab_set()

    # ----------------------------------------------------------- one row

    def _build_row(self, parent, index: int, key: str, value: str,
                   style: PointStyle, depth: int) -> None:
        override = self.overrides.get(key, {})

        shown = tk.BooleanVar(value=not override.get("hidden", False))
        ttk.Checkbutton(parent, variable=shown,
                        command=lambda k=key, v=shown: self._set(
                            k, "hidden", not v.get())).grid(
            row=index + 1, column=0, padx=theme.px(5), pady=theme.px(3))

        # Nested children sit under their parent, as they do in the legend.
        ttk.Label(parent, text=("      " * depth) + (value or "(blank)"),
                  width=22).grid(row=index + 1, column=1, sticky="ew",
                                 padx=theme.px(5))

        label = tk.StringVar(value=override.get("label") or _UNSET)
        entry = ttk.Entry(parent, textvariable=label, width=18)
        entry.grid(row=index + 1, column=2, sticky="ew", padx=theme.px(5))
        entry.bind("<KeyRelease>",
                   lambda _e, k=key, v=label: self._set(
                       k, "label", v.get().strip(), redraw=False))

        well = ColorWell(parent, override.get("color")
                         or self._heading_color(index) or style.color,
                         lambda chosen, k=key: self._set_color(k, chosen),
                         title="Color for This Row")
        well.grid(row=index + 1, column=3, padx=theme.px(5))

        marker = tk.StringVar(value=override.get("marker") or style.marker)
        marker_box = ttk.Combobox(parent, textvariable=marker,
                                  values=list(MARKERS), state="readonly",
                                  width=10)
        marker_box.grid(row=index + 1, column=4, padx=theme.px(5))
        marker_box.bind("<<ComboboxSelected>>",
                        lambda _e, k=key, v=marker: self._set(k, "marker",
                                                              v.get()))

        size = tk.StringVar(value=f"{override.get('size') or style.size:g}")
        spin = ttk.Spinbox(parent, from_=4, to=400, increment=4, width=6,
                           textvariable=size,
                           command=lambda k=key, v=size: self._set_size(k,
                                                                        v))
        spin.grid(row=index + 1, column=5, padx=theme.px(5))
        spin.bind("<KeyRelease>",
                  lambda _e, k=key, v=size: self._set_size(k, v,
                                                           redraw=False))

        move = ttk.Frame(parent)
        move.grid(row=index + 1, column=6, padx=theme.px(5))
        ttk.Button(move, text="\N{UPWARDS ARROW}", width=2, style="Toolbutton",
                   command=lambda i=index: self._move(i, -1)).pack(side="left")
        ttk.Button(move, text="\N{DOWNWARDS ARROW}", width=2, style="Toolbutton",
                   command=lambda i=index: self._move(i, 1)).pack(side="left")

        self._widgets[key] = {"color": well, "label": label,
                              "marker": marker, "size": size, "shown": shown}

    # ------------------------------------------------------------ edits

    def _set(self, key: str, field: str, value, redraw: bool = True) -> None:
        """Record one field of a row's customization, dropping it entirely
        when it goes back to the default so the project stays clean. Typing
        passes *redraw* False: the map redraws once typing pauses."""
        override = self.overrides.setdefault(key, {})
        if value in (None, "", False):
            override.pop(field, None)
        else:
            override[field] = value
        if not override:
            self.overrides.pop(key, None)
        if redraw:
            self.on_change()
        else:
            if self._pending_redraw:
                self.after_cancel(self._pending_redraw)
            self._pending_redraw = self.after(TYPING_PAUSE_MS,
                                              self._redraw_now)

    # Time and space O(m) besides on_change: m rows.
    def _set_color(self, key: str, color: str) -> None:
        """Color a row, and show it on the rows under a heading, which take
        its color unless they have their own."""
        self._set(key, "color", color)
        index = [row[0] for row in self.rows].index(key)
        if self.rows[index][3]:
            return
        for below, _value, _style, depth in self.rows[index + 1:]:
            if not depth:
                break
            if not self.overrides.get(below, {}).get("color"):
                self._widgets[below]["color"].color = color

    # Time O(b), space O(1): b rows up to the heading.
    def _heading_color(self, index: int) -> str | None:
        """The color chosen for the heading a row stands under."""
        if not self.rows[index][3]:
            return None
        for above in range(index - 1, -1, -1):
            key, _value, _style, depth = self.rows[above]
            if not depth:
                return self.overrides.get(key, {}).get("color")
        return None

    def _redraw_now(self) -> None:
        self._pending_redraw = None
        self.on_change()

    def _set_size(self, key: str, var: tk.StringVar,
                  redraw: bool = True) -> None:
        try:
            size = float(var.get())
        except ValueError:
            return  # mid-edit; the spinbox reports on every keystroke
        if 1 <= size <= 1000:
            self._set(key, "size", size, redraw)

    # Time and space O(m) besides on_reorder and building the dialog again: m
    # rows.
    def _move(self, index: int, step: int) -> None:
        """Move a row up or down, past the next one of its kind: a heading
        takes the rows under it along, and a row under a heading stays under
        it."""
        rows = self.rows
        if rows[index][3]:
            blocks = [[row] for row in rows]
            position, target = index, index + step
            if not 0 <= target < len(rows) or not rows[target][3]:
                return
        else:
            blocks = []
            for number, row in enumerate(rows):
                if row[3] and blocks:
                    blocks[-1].append(row)
                    continue
                if number == index:
                    position = len(blocks)
                blocks.append([row])
            target = position + step
            if not 0 <= target < len(blocks):
                return
        blocks[position], blocks[target] = blocks[target], blocks[position]
        self.rows = [row for block in blocks for row in block]
        # Write a position for *every* row, not just the two that swapped:
        # a partial ordering would let untouched rows fall to the end, which
        # is not what moving one row up should do.
        for position, (key, *_rest) in enumerate(self.rows):
            self.overrides.setdefault(key, {})["order"] = position
        self._refresh_rows(self.on_reorder)

    def _refresh_rows(self, callback) -> None:
        """Rebuild the dialog, so the list on screen keeps matching the
        order the legend will draw."""
        rows, overrides = self.rows, self.overrides
        on_change, on_reorder = self.on_change, self.on_reorder
        master = self.master
        self.destroy()
        callback()
        LegendEditorDialog(master, rows, overrides, on_change, on_reorder)

    def _reset_all(self) -> None:
        self.overrides.clear()
        self._refresh_rows(self.on_change)
