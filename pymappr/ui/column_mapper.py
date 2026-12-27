"""Modal dialog shown on every data import.

The user must pick which column is Longitude and which is Latitude, and
choose any number of name columns (used for grouping and the legend).
The first row is not assumed to be headers: a checkbox controls whether
it is treated as column names or as data to plot (the initial state is
guessed from the file). Spreadsheets with several worksheets get a
worksheet selector. Name labels can either keep the original headers or
fall back to the generic "Name 1", "Name 2", ... numbering.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

import pandas as pd

from pymappr.files.data_loader import ColumnMapping, guess_mapping
from pymappr.ui import theme
from pymappr.ui.controls import form_row, group, hide_when_idle, note
from pymappr.ui.dialog import Dialog

_UNSET = "(choose\N{HORIZONTAL ELLIPSIS})"
PREVIEW_ROWS = 8

# reread(headers, sheet) -> DataFrame: re-reads the source file with the
# first row treated as headers (True) or data (False), from the given
# worksheet (None outside spreadsheets).
Reread = Callable[[bool, "str | None"], pd.DataFrame]


class ColumnMapperDialog(Dialog):
    """Returns the chosen mapping in ``self.result`` (None if cancelled)
    and the frame it applies to in ``self.frame`` (it changes when the
    header checkbox or worksheet selection is toggled)."""

    def __init__(self, master, frame: pd.DataFrame, guess: ColumnMapping,
                 reread: Reread | None = None, headers: bool = True,
                 sheets: list[str] | None = None):
        super().__init__(master, "Choose Columns")
        self.result: ColumnMapping | None = None
        self.frame = frame
        self._reread = reread
        self._columns: list[str] = []
        self._coord_vars: dict[str, tk.StringVar] = {}
        self._name_vars: dict[str, tk.BooleanVar] = {}

        def section(title: str) -> ttk.LabelFrame:
            return group(self.body, title, padx=0, pady=(0, theme.px(12)))

        source = section("File")
        if sheets and len(sheets) > 1:
            row = form_row(source, "Worksheet:")
            self._sheet_var = tk.StringVar(value=sheets[0])
            box = ttk.Combobox(row, textvariable=self._sheet_var,
                               values=list(sheets), state="readonly",
                               width=28)
            box.pack(side="right")
            box.bind("<<ComboboxSelected>>", lambda _e: self._reload())
        else:
            self._sheet_var = None

        self._headers_var = tk.BooleanVar(value=headers)
        # How self.frame was read; a failed re-read puts the controls back
        # to these, so the mapping never describes a read that did not happen.
        self._frame_headers = headers
        self._frame_sheet = self._sheet_var.get() if self._sheet_var else None
        check = ttk.Checkbutton(
            source, text="First row contains column headers",
            variable=self._headers_var, command=self._reload)
        check.pack(anchor="w")
        if reread is None:
            check.state(["disabled"])
        note(source, "Untick if the first row is data that should be "
                     "plotted.")

        self._picker = section("Coordinate columns (required)")
        names = section("Name columns, for grouping and the legend")
        self._names_frame = ttk.Frame(names)
        self._names_frame.pack(fill="x")

        self._use_headers_var = tk.BooleanVar(value=True)
        ttk.Separator(names, orient="horizontal").pack(fill="x",
                                                       pady=theme.px(6))
        self._use_headers_check = ttk.Checkbutton(
            names, text="Use the column headers as name labels",
            variable=self._use_headers_var)
        self._use_headers_check.pack(anchor="w")
        note(names, "Otherwise they are called Name 1, Name 2, Name 3, "
                    "\N{HORIZONTAL ELLIPSIS}")

        ttk.Label(self.body, text="Preview", style="Headline.TLabel").pack(
            anchor="w", padx=theme.px(4), pady=(0, theme.px(4)))
        self._preview = ttk.Frame(self.body)
        self._preview.pack(fill="both", expand=True)

        self._error = note(self.body, style="Error.TLabel",
                           pady=(theme.px(6), 0))
        self.buttons(default=("Import", self._accept),
                     cancel=("Cancel", self._cancel))

        self._populate(frame, guess)

        self.bind("<Return>", lambda _e: self._accept())
        self.present()
        self.hold()

    # ------------------------------------------------------------- internal

    def _reload(self) -> None:
        """Re-read the file after the header checkbox or sheet changed."""
        if self._reread is None:
            return
        headers = self._headers_var.get()
        sheet = self._sheet_var.get() if self._sheet_var else None
        try:
            frame = self._reread(headers, sheet)
            guess = guess_mapping(frame)
        except Exception as exc:  # noqa: BLE001 - show any read error
            self._error.config(text=str(exc))
            self._headers_var.set(self._frame_headers)
            if self._sheet_var:
                self._sheet_var.set(self._frame_sheet)
            return
        self._error.config(text="")
        self.frame = frame
        self._frame_headers, self._frame_sheet = headers, sheet
        self._populate(frame, guess)

    # Time and space O(c): c columns, with a preview of a fixed number of rows.
    def _populate(self, frame: pd.DataFrame, guess: ColumnMapping) -> None:
        """(Re)build the column pickers and preview for *frame*."""
        self._columns = list(frame.columns)

        for child in self._picker.winfo_children():
            child.destroy()
        self._coord_vars = {}
        for label, key, initial in (
                ("Latitude", "latitude", guess.latitude),
                ("Longitude", "longitude", guess.longitude)):
            line = form_row(self._picker, label + ":")
            var = tk.StringVar(value=initial or _UNSET)
            ttk.Combobox(line, textvariable=var, values=self._columns,
                         state="readonly", width=28).pack(side="right")
            self._coord_vars[key] = var

        for child in self._names_frame.winfo_children():
            child.destroy()
        self._name_vars = {}
        guessed_names = set(guess.names)
        for i, col in enumerate(self._columns):
            var = tk.BooleanVar(value=col in guessed_names)
            ttk.Checkbutton(self._names_frame, text=col, variable=var).grid(
                row=i // 2, column=i % 2, sticky="w",
                padx=(0, theme.px(24)))
            self._name_vars[col] = var

        # Generic "Column N" headers make poor labels; prefer Name 1, 2...
        headers_on = self._headers_var.get()
        self._use_headers_var.set(headers_on)
        self._use_headers_check.state(
            ["!disabled"] if headers_on else ["disabled"])

        for child in self._preview.winfo_children():
            child.destroy()
        tree = ttk.Treeview(self._preview, columns=self._columns,
                            show="headings",
                            height=max(min(PREVIEW_ROWS, len(frame)), 1))
        for col in self._columns:
            tree.heading(col, text=col, anchor="w")
            tree.column(col, width=theme.px(110), stretch=False)
        for _, row in frame.head(PREVIEW_ROWS).iterrows():
            tree.insert("", "end", values=[str(v) for v in row])
        xscroll = ttk.Scrollbar(self._preview, orient="horizontal",
                                command=tree.xview)
        tree.pack(fill="x")
        tree.configure(xscrollcommand=hide_when_idle(xscroll, fill="x"))
        # These widgets are new since the dialog was dressed.
        theme.dress(self.body)

    def _accept(self) -> None:
        lat = self._coord_vars["latitude"].get()
        lon = self._coord_vars["longitude"].get()
        if lat == _UNSET or lon == _UNSET:
            self._error.config(
                text="Select the latitude and longitude columns first.")
            return
        if lon == lat:
            self._error.config(
                text="Longitude and latitude must be different columns.")
            return
        names = [c for c in self._columns
                 if self._name_vars[c].get() and c not in (lon, lat)]
        self.result = ColumnMapping(
            longitude=lon, latitude=lat, names=names,
            use_headers=(self._frame_headers
                         and self._use_headers_var.get()),
            header_row=self._frame_headers)
        self.destroy()

    def _cancel(self) -> None:
        self.result = None
        self.destroy()
