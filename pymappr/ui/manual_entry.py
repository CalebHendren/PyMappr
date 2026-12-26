"""Manual coordinate entry dialog.

Type or paste one point per line ("38, -100"), give the set a legend
name, and pick its marker shape, size, and color - the familiar
SimpleMappr workflow. An optional third field on a line becomes a
per-point label. The same dialog re-opens for editing an existing
manually entered dataset.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from pymappr.styling.styles import MARKERS, PointStyle
from pymappr.ui import theme
from pymappr.ui.controls import (ColorWell, form_row, group, hide_when_idle,
                                 note)
from pymappr.ui.dialog import Dialog

COORD_ORDERS = ["Latitude, Longitude", "Longitude, Latitude"]
SIZE_CHOICES = ["10", "20", "30", "45", "60", "90", "120"]


class ManualEntryDialog(Dialog):
    """Collects manual points; ``self.result`` is None when cancelled, else
    ``{"legend": str, "text": str, "order": "lat,lon"|"lon,lat",
    "style": PointStyle}``."""

    def __init__(self, master, legend: str = "", text: str = "",
                 order: str = "lat,lon", style: PointStyle | None = None):
        super().__init__(master, "Enter Points", resizable=(False, True))
        self.result: dict | None = None
        style = style or PointStyle()

        card = group(self.body, "Point set", padx=0,
                     pady=(0, theme.px(12)))
        row = form_row(card, "Legend name:")
        self._legend_var = tk.StringVar(value=legend)
        entry = ttk.Entry(row, textvariable=self._legend_var, width=28)
        entry.pack(side="right")

        row = form_row(card, "Coordinate order:")
        self._order_var = tk.StringVar(
            value=COORD_ORDERS[0 if order == "lat,lon" else 1])
        ttk.Combobox(row, textvariable=self._order_var, values=COORD_ORDERS,
                     state="readonly", width=20).pack(side="right")

        ttk.Label(self.body, text="Coordinates", style="Headline.TLabel").pack(
            anchor="w", padx=theme.px(4))
        note(self.body, "One point per line, e.g. 38, -100 (optionally add a "
                        "label: 38, -100, Site A). Decimal degrees or DMS.",
             padx=theme.px(4), pady=(theme.px(2), theme.px(6)))
        # Packed from the bottom up, so that making the dialog shorter
        # takes room from the coordinates and not from the rest.
        self._error = note(self.body, style="Error.TLabel", side="bottom",
                           pady=(theme.px(6), 0))
        style_card = group(self.body, "Points", padx=0, side="bottom",
                           pady=(theme.px(12), 0))
        text_frame = ttk.Frame(self.body)
        text_frame.pack(fill="both", expand=True)
        self._text = tk.Text(text_frame, width=52, height=10, undo=True,
                             wrap="none", font="TkFixedFont")
        scroll = ttk.Scrollbar(text_frame, orient="vertical",
                               command=self._text.yview)
        self._text.pack(side="left", fill="both", expand=True)
        self._text.configure(yscrollcommand=hide_when_idle(
            scroll, side="right", fill="y", before=self._text))
        if text:
            self._text.insert("1.0", text)

        row = form_row(style_card, "Shape:")
        self._color = style.color
        self._color_well = ColorWell(row, self._color, self._set_color,
                                     title="Point Color")
        self._color_well.pack(side="right")
        ttk.Label(row, text="Color:").pack(side="right",
                                           padx=(theme.px(12), theme.px(6)))
        self._marker_var = tk.StringVar(value=style.marker)
        ttk.Combobox(row, textvariable=self._marker_var,
                     values=list(MARKERS), state="readonly", width=12).pack(
            side="left", padx=(theme.px(6), theme.px(12)))
        ttk.Label(row, text="Size:").pack(side="left")
        self._size_var = tk.StringVar(value=f"{style.size:g}")
        ttk.Combobox(row, textvariable=self._size_var, values=SIZE_CHOICES,
                     width=5).pack(side="left", padx=(theme.px(6), 0))

        self.buttons(default=("OK", self._accept),
                     cancel=("Cancel", self._cancel),
                     others=(("Clear", self._clear),))
        self.present()
        self.hold(entry)

    def _set_color(self, color: str) -> None:
        self._color = color

    def _clear(self) -> None:
        self._text.delete("1.0", "end")

    def _accept(self) -> None:
        legend = self._legend_var.get().strip()
        if not legend:
            self._error.config(text="Give the point set a legend name.")
            return
        text = self._text.get("1.0", "end").strip()
        if not text:
            self._error.config(text="Enter at least one coordinate line.")
            return
        try:
            size = max(min(float(self._size_var.get()), 1000.0), 1.0)
        except ValueError:
            size = 30.0
        order = ("lat,lon" if self._order_var.get() == COORD_ORDERS[0]
                 else "lon,lat")
        self.result = {
            "legend": legend,
            "text": text,
            "order": order,
            "style": PointStyle(color=self._color,
                                marker=self._marker_var.get(), size=size),
        }
        self.destroy()

    def _cancel(self) -> None:
        self.result = None
        self.destroy()
